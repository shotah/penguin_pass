//! Background closed-course chunk bakes (Godot-free).

use std::collections::{HashMap, VecDeque};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};

use pp_theme::Theme;
use pp_world::ChunkCoord;

use crate::types::{PreparedChunkMesh, PreparedClosedWorld, PreparedScatterChunk};

const WORKER_COUNT: usize = 2;
const MAX_IN_FLIGHT: usize = 4;
const CHUNK_M: f32 = 128.0;
const WORKER_NAME: &str = "pp-chunk-bake";

const _: () = {
    const fn assert_send_sync<T: Send + Sync>() {}
    assert_send_sync::<PreparedClosedWorld>();
    assert_send_sync::<Theme>();
    assert_send_sync::<BakedChunk>();
};

/// Terrain and scatter for one closed-course chunk, ready to upload.
pub struct BakedChunk {
    pub coord: ChunkCoord,
    pub terrain: Option<PreparedChunkMesh>,
    pub scatter: Vec<PreparedScatterChunk>,
}

impl PreparedClosedWorld {
    /// Mesh and scatter for one streamed chunk, matching `upload_closed_coord`.
    #[must_use]
    pub fn bake_chunk(&self, theme: &Theme, coord: ChunkCoord) -> BakedChunk {
        let terrain = if self.trough.is_some() {
            None
        } else {
            Some(self.terrain_chunk_at(theme, coord))
        };
        let baked: Vec<PreparedScatterChunk> = self
            .scatter_chunks
            .iter()
            .filter(|c| c.cx == coord.x && c.cz == coord.z)
            .cloned()
            .collect();
        let scatter = if baked.is_empty() {
            self.scatter_chunks_at(theme, coord)
        } else {
            baked
        };
        BakedChunk {
            coord,
            terrain,
            scatter,
        }
    }
}

type BakeFn = Arc<dyn Fn(ChunkCoord) -> BakedChunk + Send + Sync>;

#[derive(Clone, Copy)]
struct Job {
    coord: ChunkCoord,
    generation: u64,
}

struct Shared {
    bake: BakeFn,
    state: Mutex<State>,
    cv: Condvar,
    running: AtomicBool,
}

struct State {
    queue: VecDeque<Job>,
    live: HashMap<ChunkCoord, u64>,
    next_gen: u64,
    ready: VecDeque<Job>,
    in_flight: Vec<Job>,
    finished: HashMap<ChunkCoord, BakedChunk>,
    failed: Vec<ChunkCoord>,
    closed: bool,
}

impl State {
    fn new() -> Self {
        Self {
            queue: VecDeque::new(),
            live: HashMap::new(),
            next_gen: 1,
            ready: VecDeque::new(),
            in_flight: Vec::new(),
            finished: HashMap::new(),
            failed: Vec::new(),
            closed: false,
        }
    }

    fn pending_count(&self) -> usize {
        self.live.len()
    }

    fn is_pending(&self, coord: ChunkCoord) -> bool {
        self.live.contains_key(&coord)
    }

    fn dispatch(&mut self) {
        if self.closed {
            return;
        }
        while self.in_flight.len() < MAX_IN_FLIGHT {
            let Some(job) = self.queue.pop_front() else {
                break;
            };
            if self.live.get(&job.coord).copied() != Some(job.generation) {
                continue;
            }
            self.in_flight.push(job);
            self.ready.push_back(job);
        }
    }

    fn take_job(&mut self) -> Option<Job> {
        self.ready.pop_front()
    }

    fn finish_job(&mut self, job: Job, outcome: Result<BakedChunk, ()>) {
        self.in_flight
            .retain(|handed| !(handed.coord == job.coord && handed.generation == job.generation));
        let Some(&generation) = self.live.get(&job.coord) else {
            return;
        };
        if generation != job.generation {
            return;
        }
        match outcome {
            Ok(chunk) => {
                self.finished.insert(job.coord, chunk);
            }
            Err(()) => {
                self.live.remove(&job.coord);
                self.failed.push(job.coord);
            }
        }
    }

    fn cancel(&mut self, coord: ChunkCoord) {
        if self.live.remove(&coord).is_none() {
            self.failed.retain(|failed| *failed != coord);
            return;
        }
        self.queue.retain(|job| job.coord != coord);
        self.finished.remove(&coord);
        self.failed.retain(|failed| *failed != coord);
    }

    fn drain_pending(&mut self) -> Vec<ChunkCoord> {
        let mut coords: Vec<ChunkCoord> = self.live.keys().copied().collect();
        coords.extend(self.failed.iter().copied());
        coords.sort_unstable();
        coords.dedup();
        let live: Vec<ChunkCoord> = self.live.keys().copied().collect();
        for coord in live {
            self.cancel(coord);
        }
        self.failed.clear();
        coords
    }
}

fn lock_state(shared: &Shared) -> MutexGuard<'_, State> {
    shared
        .state
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

fn worker_loop(shared: Arc<Shared>) {
    loop {
        let job = {
            let mut state = lock_state(&shared);
            loop {
                if let Some(job) = state.take_job() {
                    break job;
                }
                if state.closed {
                    return;
                }
                state = shared
                    .cv
                    .wait(state)
                    .unwrap_or_else(std::sync::PoisonError::into_inner);
            }
        };
        let bake = Arc::clone(&shared.bake);
        let outcome = catch_unwind(AssertUnwindSafe(|| bake(job.coord))).map_err(|_| ());
        let mut state = lock_state(&shared);
        state.finish_job(job, outcome);
        state.dispatch();
        drop(state);
        shared.cv.notify_all();
        if lock_state(&shared).closed {
            return;
        }
    }
}

/// Two worker threads that bake closed-course chunks off the frame.
pub struct ChunkBaker {
    shared: Arc<Shared>,
    workers: Vec<JoinHandle<()>>,
}

impl ChunkBaker {
    /// Start two `pp-chunk-bake` threads over `world`.
    #[must_use]
    pub fn new(world: Arc<PreparedClosedWorld>, theme: Theme) -> Self {
        Self::start(Arc::new(move |coord| world.bake_chunk(&theme, coord)))
    }

    fn start(bake: BakeFn) -> Self {
        let shared = Arc::new(Shared {
            bake,
            state: Mutex::new(State::new()),
            cv: Condvar::new(),
            running: AtomicBool::new(false),
        });
        let mut workers = Vec::with_capacity(WORKER_COUNT);
        for _ in 0..WORKER_COUNT {
            let worker_shared = Arc::clone(&shared);
            match thread::Builder::new()
                .name(WORKER_NAME.to_owned())
                .spawn(move || worker_loop(worker_shared))
            {
                Ok(handle) => workers.push(handle),
                Err(_) => {
                    {
                        let mut state = lock_state(&shared);
                        state.closed = true;
                    }
                    shared.cv.notify_all();
                    for handle in workers {
                        let _ = handle.join();
                    }
                    return Self {
                        shared,
                        workers: Vec::new(),
                    };
                }
            }
        }
        shared.running.store(true, Ordering::Release);
        Self { shared, workers }
    }

    #[cfg(test)]
    fn with_bake<F>(bake: F) -> Self
    where
        F: Fn(ChunkCoord) -> BakedChunk + Send + Sync + 'static,
    {
        Self::start(Arc::new(bake))
    }

    /// Queue `coord` in call order. A coord already pending is ignored.
    pub fn request(&self, coord: ChunkCoord) {
        let mut state = lock_state(&self.shared);
        if state.closed || state.is_pending(coord) {
            return;
        }
        let generation = state.next_gen;
        state.next_gen = state.next_gen.wrapping_add(1);
        state.live.insert(coord, generation);
        state.queue.push_back(Job { coord, generation });
        state.dispatch();
        drop(state);
        self.shared.cv.notify_all();
    }

    /// Drop `coord` wherever it is. A late result is discarded.
    pub fn cancel(&self, coord: ChunkCoord) {
        let mut state = lock_state(&self.shared);
        state.cancel(coord);
        state.dispatch();
        drop(state);
        self.shared.cv.notify_all();
    }

    /// True when `coord` is queued, in flight, or finished and not taken.
    #[must_use]
    pub fn is_pending(&self, coord: ChunkCoord) -> bool {
        lock_state(&self.shared).is_pending(coord)
    }

    /// Queued, in flight, and finished-untaken jobs.
    #[must_use]
    pub fn pending_count(&self) -> usize {
        lock_state(&self.shared).pending_count()
    }

    /// Finished chunk whose 128 m centre is nearest the rider, if any.
    #[must_use]
    pub fn take_nearest(&self, rider_x: f32, rider_z: f32) -> Option<BakedChunk> {
        let mut state = lock_state(&self.shared);
        let mut best: Option<(ChunkCoord, f32)> = None;
        for coord in state.finished.keys().copied() {
            let dist = chunk_dist2(coord, rider_x, rider_z);
            let better = match best {
                None => true,
                Some((best_coord, best_dist)) => {
                    dist < best_dist || (dist == best_dist && coord < best_coord)
                }
            };
            if better {
                best = Some((coord, dist));
            }
        }
        let (coord, _) = best?;
        let chunk = state.finished.remove(&coord)?;
        state.live.remove(&coord);
        Some(chunk)
    }

    /// Cancel outstanding coords, including failed bakes, for an inline rebuild.
    #[must_use]
    pub fn drain_all(&self) -> Vec<ChunkCoord> {
        let mut state = lock_state(&self.shared);
        let coords = state.drain_pending();
        state.dispatch();
        coords
    }

    /// Coords whose bake panicked. The caller can rebuild those inline.
    #[must_use]
    pub fn take_failed(&self) -> Vec<ChunkCoord> {
        let mut state = lock_state(&self.shared);
        std::mem::take(&mut state.failed)
    }

    /// False when the worker threads could not be started.
    #[must_use]
    pub fn is_running(&self) -> bool {
        self.shared.running.load(Ordering::Acquire)
    }

    #[cfg(test)]
    fn in_flight_count(&self) -> usize {
        lock_state(&self.shared).in_flight.len()
    }
}

impl Drop for ChunkBaker {
    fn drop(&mut self) {
        {
            let mut state = lock_state(&self.shared);
            state.closed = true;
        }
        self.shared.cv.notify_all();
        self.workers.clear();
    }
}

fn chunk_dist2(coord: ChunkCoord, rider_x: f32, rider_z: f32) -> f32 {
    let cx = (coord.x as f32 + 0.5) * CHUNK_M;
    let cz = (coord.z as f32 + 0.5) * CHUNK_M;
    let dx = cx - rider_x;
    let dz = cz - rider_z;
    dx * dx + dz * dz
}

#[cfg(test)]
#[path = "chunk_baker_tests.rs"]
mod chunk_baker_tests;
