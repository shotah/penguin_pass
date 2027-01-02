use std::collections::HashSet;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use pp_course::Course;
use pp_theme::Theme;
use pp_world::ChunkCoord;

use super::{BakedChunk, ChunkBaker};
use crate::bake::prepare_closed_world;
use crate::types::{MeshData, PreparedChunkMesh, PreparedClosedWorld, PreparedScatterChunk};

const HANG: Duration = Duration::from_secs(15);

fn coord(x: i32, z: i32) -> ChunkCoord {
    ChunkCoord::new(x, z)
}

fn stub(coord: ChunkCoord) -> BakedChunk {
    BakedChunk {
        coord,
        terrain: None,
        scatter: Vec::new(),
    }
}

fn stub_mark(coord: ChunkCoord, mark: i32) -> BakedChunk {
    BakedChunk {
        coord,
        terrain: Some(PreparedChunkMesh {
            cx: coord.x,
            cz: coord.z,
            mesh: MeshData::default(),
            triangle_count: mark,
        }),
        scatter: Vec::new(),
    }
}

struct Gate {
    started: Mutex<Vec<ChunkCoord>>,
    released: Mutex<HashSet<ChunkCoord>>,
    start_cv: Condvar,
    release_cv: Condvar,
    done: Mutex<()>,
    done_cv: Condvar,
    finished: AtomicUsize,
    panic_on: Mutex<Option<ChunkCoord>>,
    calls: AtomicUsize,
}

impl Gate {
    fn new() -> Arc<Self> {
        Arc::new(Self {
            started: Mutex::new(Vec::new()),
            released: Mutex::new(HashSet::new()),
            start_cv: Condvar::new(),
            release_cv: Condvar::new(),
            done: Mutex::new(()),
            done_cv: Condvar::new(),
            finished: AtomicUsize::new(0),
            panic_on: Mutex::new(None),
            calls: AtomicUsize::new(0),
        })
    }

    fn bake(&self, coord: ChunkCoord) -> BakedChunk {
        let mark = i32::try_from(self.calls.fetch_add(1, Ordering::SeqCst) + 1).unwrap_or(i32::MAX);
        {
            let mut started = self
                .started
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            started.push(coord);
        }
        self.start_cv.notify_all();
        if *self
            .panic_on
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            == Some(coord)
        {
            panic!("chunk bake test panic");
        }
        let mut released = self
            .released
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        let deadline = Instant::now() + HANG;
        while !released.contains(&coord) {
            let now = Instant::now();
            if now >= deadline {
                panic!("hang waiting to release {coord:?}");
            }
            let (guard, timeout) = self
                .release_cv
                .wait_timeout(released, deadline.saturating_duration_since(now))
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            released = guard;
            if timeout.timed_out() && !released.contains(&coord) {
                panic!("hang waiting to release {coord:?}");
            }
        }
        drop(released);
        {
            let _done = self
                .done
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            self.finished.fetch_add(1, Ordering::SeqCst);
        }
        self.done_cv.notify_all();
        stub_mark(coord, mark)
    }

    fn wait_started(&self, n: usize) {
        let mut started = self
            .started
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        let deadline = Instant::now() + HANG;
        while started.len() < n {
            let now = Instant::now();
            if now >= deadline {
                panic!("hang waiting for {n} started bakes, have {}", started.len());
            }
            let (guard, timeout) = self
                .start_cv
                .wait_timeout(started, deadline.saturating_duration_since(now))
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            started = guard;
            if timeout.timed_out() && started.len() < n {
                panic!("hang waiting for {n} started bakes, have {}", started.len());
            }
        }
    }

    fn started_coords(&self) -> Vec<ChunkCoord> {
        self.started
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .clone()
    }

    fn release(&self, coord: ChunkCoord) {
        self.released
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .insert(coord);
        self.release_cv.notify_all();
    }

    fn wait_finished(&self, n: usize) {
        let deadline = Instant::now() + HANG;
        let mut guard = self
            .done
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        while self.finished.load(Ordering::SeqCst) < n {
            let now = Instant::now();
            if now >= deadline {
                panic!(
                    "hang waiting for {n} finished bakes, have {}",
                    self.finished.load(Ordering::SeqCst)
                );
            }
            let (next, timeout) = self
                .done_cv
                .wait_timeout(guard, deadline.saturating_duration_since(now))
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            guard = next;
            if timeout.timed_out() && self.finished.load(Ordering::SeqCst) < n {
                panic!(
                    "hang waiting for {n} finished bakes, have {}",
                    self.finished.load(Ordering::SeqCst)
                );
            }
        }
    }
}

fn baker_with(gate: &Arc<Gate>) -> ChunkBaker {
    let gate = Arc::clone(gate);
    ChunkBaker::with_bake(move |c| gate.bake(c))
}

fn wait_until(hang: Duration, mut pred: impl FnMut() -> bool, msg: &str) {
    let pair = (Mutex::new(()), Condvar::new());
    let deadline = Instant::now() + hang;
    while !pred() {
        let now = Instant::now();
        if now >= deadline {
            panic!("{msg}");
        }
        let guard = pair
            .0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        let slice = Duration::from_millis(10).min(deadline.saturating_duration_since(now));
        let _ = pair
            .1
            .wait_timeout(guard, slice)
            .unwrap_or_else(std::sync::PoisonError::into_inner);
    }
}

fn take_ready(baker: &ChunkBaker, rider_x: f32, rider_z: f32, n: usize) -> Vec<BakedChunk> {
    let mut out = Vec::new();
    wait_until(
        HANG,
        || {
            while let Some(chunk) = baker.take_nearest(rider_x, rider_z) {
                out.push(chunk);
            }
            out.len() >= n
        },
        "hang waiting for baked chunks",
    );
    out
}

#[test]
fn fifo_order_starts_in_request_order() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    assert!(baker.is_running());
    let coords: Vec<_> = (0..6).map(|x| coord(x, 0)).collect();
    for c in &coords {
        baker.request(*c);
    }
    baker.request(coords[0]);
    assert_eq!(baker.pending_count(), 6);
    gate.wait_started(2);
    let first: HashSet<_> = gate.started_coords().into_iter().collect();
    assert_eq!(first, HashSet::from([coords[0], coords[1]]));
    assert_eq!(baker.in_flight_count(), 4);

    gate.release(coords[0]);
    gate.wait_started(3);
    assert_eq!(gate.started_coords()[2], coords[2]);
    gate.release(coords[1]);
    gate.wait_started(4);
    assert_eq!(gate.started_coords()[3], coords[3]);
    gate.release(coords[2]);
    gate.wait_started(5);
    assert_eq!(gate.started_coords()[4], coords[4]);
    gate.release(coords[3]);
    gate.wait_started(6);
    assert_eq!(gate.started_coords()[5], coords[5]);
    for c in &coords {
        gate.release(*c);
    }

    let taken = take_ready(&baker, 0.0, 0.0, 6);
    let mut got: Vec<_> = taken.iter().map(|c| c.coord).collect();
    got.sort_unstable();
    let mut expect = coords;
    expect.sort_unstable();
    assert_eq!(got, expect);
}

#[test]
fn in_flight_cap_is_four() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    for x in 0..8 {
        baker.request(coord(x, 0));
    }
    gate.wait_started(2);
    assert_eq!(baker.pending_count(), 8);
    assert_eq!(baker.in_flight_count(), 4);
    assert_eq!(gate.started_coords().len(), 2);

    gate.release(coord(0, 0));
    gate.wait_started(3);
    assert_eq!(baker.in_flight_count(), 4);
    for x in 0..8 {
        gate.release(coord(x, 0));
    }
    let taken = take_ready(&baker, 0.0, 0.0, 8);
    assert_eq!(taken.len(), 8);
}

#[test]
fn cancel_while_queued() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    for x in 0..6 {
        baker.request(coord(x, 0));
    }
    gate.wait_started(2);
    baker.cancel(coord(5, 0));
    assert!(!baker.is_pending(coord(5, 0)));
    assert_eq!(baker.pending_count(), 5);
    for x in 0..6 {
        gate.release(coord(x, 0));
    }
    let taken = take_ready(&baker, 0.0, 0.0, 5);
    let got: HashSet<_> = taken.iter().map(|c| c.coord).collect();
    assert!(!got.contains(&coord(5, 0)));
    assert_eq!(got.len(), 5);
}

#[test]
fn cancel_while_running() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    baker.request(coord(1, 2));
    gate.wait_started(1);
    baker.cancel(coord(1, 2));
    assert!(!baker.is_pending(coord(1, 2)));
    assert_eq!(baker.pending_count(), 0);
    gate.release(coord(1, 2));
    gate.wait_finished(1);
    wait_until(
        HANG,
        || baker.in_flight_count() == 0,
        "hang waiting for cancelled bake to finish",
    );
    assert!(baker.take_nearest(0.0, 0.0).is_none());
}

#[test]
fn cancel_while_finished() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    baker.request(coord(4, 1));
    gate.wait_started(1);
    gate.release(coord(4, 1));
    gate.wait_finished(1);
    wait_until(
        HANG,
        || baker.in_flight_count() == 0 && baker.is_pending(coord(4, 1)),
        "hang waiting for finished chunk",
    );
    baker.cancel(coord(4, 1));
    assert!(!baker.is_pending(coord(4, 1)));
    assert!(baker.take_nearest(0.0, 0.0).is_none());
}

#[test]
fn cancel_then_rerequest_yields_one_fresh_result() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    let c = coord(2, 2);
    baker.request(c);
    gate.wait_started(1);
    baker.cancel(c);
    baker.request(c);
    assert!(baker.is_pending(c));
    gate.wait_started(2);
    gate.release(c);
    gate.wait_finished(2);
    let taken = take_ready(&baker, 0.0, 0.0, 1);
    assert_eq!(taken.len(), 1);
    assert_eq!(taken[0].coord, c);
    let mark = taken[0].terrain.as_ref().expect("mark").triangle_count;
    assert_eq!(mark, 2, "late cancelled bake must not be the taken result");
    assert!(baker.take_nearest(0.0, 0.0).is_none());
    assert_eq!(baker.pending_count(), 0);
}

#[test]
fn take_nearest_returns_closest_finished_chunk() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    let near = coord(2, 0);
    let mid = coord(0, 2);
    let far = coord(0, 0);
    baker.request(far);
    baker.request(mid);
    baker.request(near);
    gate.wait_started(2);
    gate.release(far);
    gate.release(mid);
    gate.wait_started(3);
    gate.release(near);
    gate.wait_finished(3);
    wait_until(
        HANG,
        || baker.in_flight_count() == 0 && baker.pending_count() == 3,
        "hang waiting for three finished chunks",
    );
    let rider_x = (2.0 + 0.5) * 128.0;
    let rider_z = 0.5 * 128.0;
    let first = baker.take_nearest(rider_x, rider_z).expect("near");
    assert_eq!(first.coord, near);
    let second = baker.take_nearest(rider_x, rider_z).expect("far");
    assert_eq!(second.coord, far);
    let third = baker.take_nearest(rider_x, rider_z).expect("mid");
    assert_eq!(third.coord, mid);
}

#[test]
fn drain_all_cancels_outstanding() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    for x in 0..5 {
        baker.request(coord(x, 1));
    }
    gate.wait_started(2);
    gate.release(coord(0, 1));
    gate.wait_finished(1);
    let mut drained = baker.drain_all();
    drained.sort_unstable();
    assert_eq!(
        drained,
        vec![
            coord(0, 1),
            coord(1, 1),
            coord(2, 1),
            coord(3, 1),
            coord(4, 1)
        ]
    );
    assert_eq!(baker.pending_count(), 0);
    for x in 0..5 {
        gate.release(coord(x, 1));
    }
    wait_until(
        HANG,
        || baker.in_flight_count() == 0,
        "hang waiting for drained in-flight bakes",
    );
    assert!(baker.take_nearest(0.0, 0.0).is_none());
}

#[test]
fn drop_does_not_block_while_job_running() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    baker.request(coord(0, 0));
    baker.request(coord(1, 0));
    gate.wait_started(1);
    let dropped = Arc::new(AtomicBool::new(false));
    let flag = Arc::clone(&dropped);
    let join = thread::spawn(move || {
        drop(baker);
        flag.store(true, Ordering::SeqCst);
    });
    wait_until(
        HANG,
        || dropped.load(Ordering::SeqCst),
        "hang: drop blocked while a bake was running",
    );
    join.join().expect("drop thread");
    gate.release(coord(0, 0));
    gate.release(coord(1, 0));
    gate.wait_finished(1);
}

#[test]
fn workers_exit_after_drop() {
    let gate = Gate::new();
    let baker = baker_with(&gate);
    baker.request(coord(0, 0));
    gate.wait_started(1);
    drop(baker);
    gate.release(coord(0, 0));
    gate.wait_finished(1);
}

#[test]
fn panic_is_reported_and_coord_is_not_left_pending() {
    let gate = Gate::new();
    *gate
        .panic_on
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner) = Some(coord(9, 9));
    let baker = baker_with(&gate);
    baker.request(coord(9, 9));
    baker.request(coord(1, 0));
    gate.wait_started(2);
    gate.release(coord(1, 0));
    wait_until(
        HANG,
        || !baker.is_pending(coord(9, 9)),
        "hang waiting for panic to clear pending",
    );
    assert_eq!(baker.take_failed(), vec![coord(9, 9)]);
    let taken = take_ready(&baker, 0.0, 0.0, 1);
    assert_eq!(taken[0].coord, coord(1, 0));
}

#[test]
fn drain_all_includes_failed_coords() {
    let gate = Gate::new();
    *gate
        .panic_on
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner) = Some(coord(9, 9));
    let baker = baker_with(&gate);
    baker.request(coord(9, 9));
    wait_until(
        HANG,
        || !baker.is_pending(coord(9, 9)),
        "hang waiting for panic to clear pending",
    );
    let mut drained = baker.drain_all();
    drained.sort_unstable();
    assert_eq!(drained, vec![coord(9, 9)]);
    assert!(baker.take_failed().is_empty());
}

fn mesh_eq(a: &MeshData, b: &MeshData) -> bool {
    a.positions == b.positions
        && a.normals == b.normals
        && a.colors == b.colors
        && a.uvs == b.uvs
        && a.tangents == b.tangents
        && a.indices == b.indices
}

fn scatter_eq(a: &[PreparedScatterChunk], b: &[PreparedScatterChunk]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b.iter()).all(|(left, right)| {
        left.cx == right.cx
            && left.cz == right.cz
            && left.layer_index == right.layer_index
            && left.instances.len() == right.instances.len()
            && left
                .instances
                .iter()
                .zip(right.instances.iter())
                .all(|(ia, ib)| {
                    ia.position == ib.position
                        && ia.yaw == ib.yaw
                        && ia.scale == ib.scale
                        && ia.slope == ib.slope
                })
    })
}

fn baked_eq(a: &BakedChunk, b: &BakedChunk) -> bool {
    if a.coord != b.coord {
        return false;
    }
    match (&a.terrain, &b.terrain) {
        (None, None) => {}
        (Some(left), Some(right)) => {
            if left.cx != right.cx
                || left.cz != right.cz
                || left.triangle_count != right.triangle_count
                || !mesh_eq(&left.mesh, &right.mesh)
            {
                return false;
            }
        }
        _ => return false,
    }
    scatter_eq(&a.scatter, &b.scatter)
}

fn prepare_lonely() -> PreparedClosedWorld {
    let cancel = AtomicBool::new(false);
    let progress = std::sync::atomic::AtomicU8::new(0);
    prepare_closed_world(
        Arc::new(Course::lonely_road()),
        Theme::builtin(),
        false,
        &cancel,
        &progress,
        |_, _, _| Vec::new(),
    )
    .expect("prepare closed lonely road")
}

#[test]
fn worker_output_matches_inline_bake() {
    let prepared = Arc::new(prepare_lonely());
    let theme = Theme::builtin();
    let window =
        crate::bake::closed_course_start_window_coords(prepared.course.as_ref(), 0.0, 1024);
    assert!(window.len() >= 2, "need two coords to compare");
    let coords = [window[0], window[1]];
    let inline: Vec<_> = coords
        .iter()
        .map(|c| prepared.bake_chunk(&theme, *c))
        .collect();

    let baker = ChunkBaker::new(Arc::clone(&prepared), theme);
    assert!(baker.is_running());
    for c in coords {
        baker.request(c);
    }
    let worker = take_ready(&baker, 0.0, 0.0, 2);
    for expect in &inline {
        let got = worker
            .iter()
            .find(|chunk| chunk.coord == expect.coord)
            .expect("worker coord");
        assert!(
            baked_eq(expect, got),
            "worker bake must match inline for {:?}",
            expect.coord
        );
    }
}

#[test]
fn duplicate_request_is_ignored() {
    let baker = ChunkBaker::with_bake(stub);
    baker.request(coord(0, 0));
    baker.request(coord(0, 0));
    assert_eq!(baker.pending_count(), 1);
    let taken = take_ready(&baker, 0.0, 0.0, 1);
    assert_eq!(taken.len(), 1);
}
