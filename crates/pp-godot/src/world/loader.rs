//! Non-blocking course load: background bake plus budgeted Godot upload.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use std::sync::mpsc;
use std::thread;

use godot::classes::{MeshInstance3D, Node3D, Time};
use godot::obj::Gd;
use godot::prelude::*;

use pp_course::Course;
use pp_session::{CourseChoice, PreparedRoad, RouteEntry, prepare_road};
use pp_view::camera::ScenicSpot;
use pp_view::shell::CourseLoadStage;
use pp_world::ChunkPlanner;

use crate::assets::Catalog;
use crate::theme::Theme;

use super::bake::{
    LoadError, LoadStage, PreparedClosedWorld, PreparedEndlessWorld, PreparedWorld,
    prepare_closed_world, prepare_endless_world,
};
use super::landmarks;
use super::scenery::ScatterMeshCache;
use super::stream::EndlessWorld;
use super::upload::{self, TerrainUploadStats};
use super::{build_environment, stream};

pub const UPLOAD_BUDGET_US: u64 = 5_000;

const STAGE_UPLOADING: u8 = 4;

#[derive(Clone, Debug, PartialEq)]
pub enum CourseLoadSource {
    LocalPick {
        choice: CourseChoice,
        reversed: bool,
    },
    RoomCourse,
}

pub struct CompletedWorld {
    pub staging_world: Gd<Node3D>,
    pub source: CourseLoadSource,
    pub prepared_road: Option<PreparedRoad>,
    pub theme: Theme,
    pub theme_name: String,
    pub theme_fallback: bool,
    pub scatter_count: i32,
    pub scatter_checksum: i64,
    pub scatter_violations: i32,
    pub endless_world: Option<EndlessWorld>,
    pub scene_course: Option<Arc<Course>>,
    pub scenic_spots: Vec<ScenicSpot>,
    /// Heightfield kept for ride-time queries (river proximity, and similar).
    pub scene_field: Option<pp_world::Field>,
}

pub enum PollResult {
    Idle,
    InProgress(CourseLoadStage, u8),
    Ready(Box<CompletedWorld>),
    Failed(String),
    Cancelled,
}

enum JobPhase {
    Computing {
        rx: mpsc::Receiver<Result<(Option<PreparedRoad>, PreparedWorld), LoadError>>,
    },
    Uploading(Box<WorldUploader>),
    Done,
}

pub struct CourseLoadJob {
    pub generation: u64,
    pub label: String,
    pub theme_name: String,
    pub theme: Theme,
    pub theme_fallback: bool,
    pub source: CourseLoadSource,
    started_ms: u64,
    cancel: Arc<AtomicBool>,
    stage: Arc<AtomicU8>,
    upload_frames: u32,
    upload_started_ms: u64,
    pending_road: Option<PreparedRoad>,
    rider_distance_m: f64,
    phase: JobPhase,
}

impl CourseLoadJob {
    pub fn generation(&self) -> u64 {
        self.generation
    }

    pub fn label(&self) -> &str {
        &self.label
    }

    pub fn current_progress(&self) -> (CourseLoadStage, u8) {
        match &self.phase {
            JobPhase::Uploading(uploader) => {
                (CourseLoadStage::Uploading, uploader.progress_percent())
            }
            JobPhase::Computing { .. } | JobPhase::Done => (self.stage_atomic(), 0),
        }
    }

    fn stage_atomic(&self) -> CourseLoadStage {
        match self.stage.load(Ordering::Relaxed) {
            v if v == STAGE_UPLOADING => CourseLoadStage::Uploading,
            v if v == LoadStage::Route as u8 => CourseLoadStage::Route,
            v if v == LoadStage::Terrain as u8 => CourseLoadStage::Terrain,
            v if v == LoadStage::Meshes as u8 => CourseLoadStage::Meshes,
            v if v == LoadStage::Scenery as u8 => CourseLoadStage::Scenery,
            _ => CourseLoadStage::Uploading,
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn start_local(
        generation: u64,
        label: String,
        theme_name: String,
        theme: Theme,
        theme_fallback: bool,
        choice: CourseChoice,
        reversed: bool,
        textured: bool,
        custom: Vec<RouteEntry>,
        rider_distance_m: f64,
    ) -> Self {
        let cancel = Arc::new(AtomicBool::new(false));
        let stage = Arc::new(AtomicU8::new(LoadStage::Route as u8));
        let (tx, rx) = mpsc::channel();
        let cancel_worker = Arc::clone(&cancel);
        let stage_worker = Arc::clone(&stage);
        let theme_worker = theme.clone();
        let choice_worker = choice.clone();
        thread::Builder::new()
            .name("pp-world-load".to_owned())
            .spawn(move || {
                let result = worker_local(
                    &choice_worker,
                    reversed,
                    &custom,
                    theme_worker,
                    textured,
                    rider_distance_m,
                    &cancel_worker,
                    &stage_worker,
                );
                let _ = tx.send(result);
            })
            .expect("spawn pp-world-load");
        let started_ms = Time::singleton().get_ticks_msec();
        Self {
            generation,
            label,
            theme_name,
            theme,
            theme_fallback,
            source: CourseLoadSource::LocalPick { choice, reversed },
            started_ms,
            cancel,
            stage,
            upload_frames: 0,
            upload_started_ms: 0,
            pending_road: None,
            rider_distance_m,
            phase: JobPhase::Computing { rx },
        }
    }

    pub fn start_room(
        generation: u64,
        label: String,
        theme_name: String,
        theme: Theme,
        theme_fallback: bool,
        textured: bool,
        course: Arc<Course>,
    ) -> Self {
        let cancel = Arc::new(AtomicBool::new(false));
        let stage = Arc::new(AtomicU8::new(LoadStage::Terrain as u8));
        let (tx, rx) = mpsc::channel();
        let cancel_worker = Arc::clone(&cancel);
        let stage_worker = Arc::clone(&stage);
        let theme_worker = theme.clone();
        thread::Builder::new()
            .name("pp-world-load".to_owned())
            .spawn(move || {
                let result = worker_room(
                    course,
                    theme_worker,
                    textured,
                    &cancel_worker,
                    &stage_worker,
                );
                let _ = tx.send(result);
            })
            .expect("spawn pp-world-load");
        let started_ms = Time::singleton().get_ticks_msec();
        Self {
            generation,
            label,
            theme_name,
            theme,
            theme_fallback,
            source: CourseLoadSource::RoomCourse,
            started_ms,
            cancel,
            stage,
            upload_frames: 0,
            upload_started_ms: 0,
            pending_road: None,
            rider_distance_m: 0.0,
            phase: JobPhase::Computing { rx },
        }
    }

    pub fn poll(&mut self, catalog: &Catalog, budget_us: u64) -> PollResult {
        if self.cancel.load(Ordering::Relaxed) {
            return PollResult::Cancelled;
        }
        if matches!(self.phase, JobPhase::Done) {
            return PollResult::Idle;
        }
        match &mut self.phase {
            JobPhase::Computing { rx } => match rx.try_recv() {
                Ok(Ok((road, prepared))) => {
                    self.pending_road = road;
                    self.stage.store(STAGE_UPLOADING, Ordering::Relaxed);
                    self.upload_started_ms = Time::singleton().get_ticks_msec();
                    let mut uploader =
                        WorldUploader::new(prepared, &self.theme, catalog, self.rider_distance_m);
                    uploader.prepared_road = self.pending_road.clone();
                    self.phase = JobPhase::Uploading(Box::new(uploader));
                    self.upload_frames += 1;
                    let pct = match &self.phase {
                        JobPhase::Uploading(u) => u.progress_percent(),
                        _ => 0,
                    };
                    PollResult::InProgress(CourseLoadStage::Uploading, pct)
                }
                Ok(Err(LoadError::Cancelled)) => PollResult::Cancelled,
                Ok(Err(LoadError::Failed(msg))) => PollResult::Failed(msg),
                Err(mpsc::TryRecvError::Empty) => PollResult::InProgress(self.stage_atomic(), 0),
                Err(mpsc::TryRecvError::Disconnected) => {
                    PollResult::Failed("World load worker stopped.".to_owned())
                }
            },
            JobPhase::Uploading(_) => {
                let done = match &mut self.phase {
                    JobPhase::Uploading(uploader) => uploader.step(catalog, budget_us),
                    _ => false,
                };
                self.upload_frames += 1;
                let pct = match &self.phase {
                    JobPhase::Uploading(uploader) => uploader.progress_percent(),
                    _ => 0,
                };
                if done {
                    let upload_ms = Time::singleton()
                        .get_ticks_msec()
                        .saturating_sub(self.upload_started_ms);
                    let total_ms = Time::singleton()
                        .get_ticks_msec()
                        .saturating_sub(self.started_ms);
                    let bake_ms = self.upload_started_ms.saturating_sub(self.started_ms);
                    let JobPhase::Uploading(mut uploader) =
                        std::mem::replace(&mut self.phase, JobPhase::Done)
                    else {
                        return PollResult::Idle;
                    };
                    uploader.prepared_road = self.pending_road.take();
                    PollResult::Ready(Box::new(uploader.finish(
                        self.source.clone(),
                        self.theme.clone(),
                        self.theme_name.clone(),
                        self.theme_fallback,
                        self.started_ms,
                        bake_ms,
                        upload_ms,
                        total_ms,
                        self.upload_frames,
                    )))
                } else {
                    PollResult::InProgress(CourseLoadStage::Uploading, pct)
                }
            }
            JobPhase::Done => PollResult::Idle,
        }
    }

    pub fn flush_sync(mut self, catalog: &Catalog) -> Result<CompletedWorld, String> {
        loop {
            match &mut self.phase {
                JobPhase::Computing { rx, .. } => {
                    let msg = rx
                        .recv()
                        .map_err(|_| "World load worker stopped.".to_owned())?;
                    match msg {
                        Ok((road, prepared)) => {
                            self.pending_road = road;
                            self.stage.store(STAGE_UPLOADING, Ordering::Relaxed);
                            self.upload_started_ms = Time::singleton().get_ticks_msec();
                            let mut uploader = WorldUploader::new(
                                prepared,
                                &self.theme,
                                catalog,
                                self.rider_distance_m,
                            );
                            uploader.prepared_road = self.pending_road.clone();
                            self.phase = JobPhase::Uploading(Box::new(uploader));
                        }
                        Err(LoadError::Cancelled) => {
                            return Err("Course load cancelled.".to_owned());
                        }
                        Err(LoadError::Failed(s)) => return Err(s),
                    }
                }
                JobPhase::Uploading(_) => {
                    while let JobPhase::Uploading(uploader) = &mut self.phase {
                        let done = uploader.step(catalog, u64::MAX);
                        self.upload_frames += 1;
                        if done {
                            break;
                        }
                    }
                    let upload_ms = Time::singleton()
                        .get_ticks_msec()
                        .saturating_sub(self.upload_started_ms);
                    let total_ms = Time::singleton()
                        .get_ticks_msec()
                        .saturating_sub(self.started_ms);
                    let bake_ms = self.upload_started_ms.saturating_sub(self.started_ms);
                    let JobPhase::Uploading(mut uploader) =
                        std::mem::replace(&mut self.phase, JobPhase::Done)
                    else {
                        return Err("World upload lost.".to_owned());
                    };
                    uploader.prepared_road = self.pending_road.take();
                    return Ok(uploader.finish(
                        self.source.clone(),
                        self.theme.clone(),
                        self.theme_name.clone(),
                        self.theme_fallback,
                        self.started_ms,
                        bake_ms,
                        upload_ms,
                        total_ms,
                        self.upload_frames,
                    ));
                }
                JobPhase::Done => {
                    return Err("World load already finished.".to_owned());
                }
            }
        }
    }

    pub fn cancel_and_cleanup(self) {
        self.cancel.store(true, Ordering::Relaxed);
        if let JobPhase::Uploading(uploader) = self.phase {
            uploader.staging_world.free();
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn worker_local(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
    theme: Theme,
    textured: bool,
    rider_distance_m: f64,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<(Option<PreparedRoad>, PreparedWorld), LoadError> {
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    let road = prepare_road(choice, reversed, custom).map_err(LoadError::Failed)?;
    if cancel.load(Ordering::Relaxed) {
        return Err(LoadError::Cancelled);
    }
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let world = if let Some(route) = road.endless_route() {
        let prepared =
            prepare_endless_world(route, theme, textured, rider_distance_m, cancel, progress)?;
        PreparedWorld::Endless(Box::new(prepared))
    } else {
        let course = Arc::new(road.course().expect("closed course").clone());
        let prepared = prepare_closed_world(course, theme, textured, cancel, progress)?;
        PreparedWorld::Closed(Box::new(prepared))
    };
    Ok((Some(road), world))
}

fn worker_room(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<(Option<PreparedRoad>, PreparedWorld), LoadError> {
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let prepared = prepare_closed_world(course, theme, textured, cancel, progress)?;
    Ok((None, PreparedWorld::Closed(Box::new(prepared))))
}

enum ClosedStep {
    TerrainChunk,
    Backdrop,
    Road,
    Bridges,
    Galleries,
    Hut,
    GuardRails,
    Arch,
    Posts,
    Furniture,
    Scatter,
    Landmark,
}

enum EndlessStep {
    PrimedCoord,
    Road,
    Finish,
}

struct WorldUploader {
    staging_world: Gd<Node3D>,
    theme: Theme,
    terrain_group: Gd<Node3D>,
    landmarks_group: Option<Gd<Node3D>>,
    terrain_material: Gd<godot::classes::ShaderMaterial>,
    horizon_material: Gd<godot::classes::ShaderMaterial>,
    scatter_cache: ScatterMeshCache,
    closed: Option<ClosedUpload>,
    endless_upload: Option<EndlessUpload>,
    finished_endless: Option<EndlessWorld>,
    total_steps: u32,
    done_steps: u32,
    stats: TerrainUploadStats,
    prepared_road: Option<PreparedRoad>,
    rider_distance_m: f64,
}

struct ClosedUpload {
    prepared: Box<PreparedClosedWorld>,
    terrain_i: usize,
    road_i: usize,
    scatter_i: usize,
    landmark_i: usize,
    step: ClosedStep,
    bridges_done: bool,
    rivers_done: bool,
    galleries_done: bool,
    hut_done: bool,
    guard_done: bool,
    arch_done: bool,
    posts_done: bool,
    furniture_done: bool,
    steps_done: u32,
}

struct EndlessUpload {
    prepared: Box<PreparedEndlessWorld>,
    chunk_root: Gd<Node3D>,
    chunks: std::collections::HashMap<(i32, i32), Gd<Node3D>>,
    coord_i: usize,
    road_i: usize,
    step: EndlessStep,
    material: Gd<godot::classes::ShaderMaterial>,
    planner: ChunkPlanner,
    steps_done: u32,
}

impl WorldUploader {
    fn new(
        prepared: PreparedWorld,
        theme: &Theme,
        catalog: &Catalog,
        rider_distance_m: f64,
    ) -> Self {
        let mut staging_world = Node3D::new_alloc();
        staging_world.set_name("WorldStaging");
        build_environment(&mut staging_world, theme, catalog);

        match prepared {
            PreparedWorld::Closed(closed) => {
                if let Some(mut atmosphere) =
                    staging_world.try_get_node_as::<super::atmosphere::Atmosphere>("Atmosphere")
                {
                    atmosphere
                        .bind_mut()
                        .configure_valley_clouds_for_course(closed.course.as_ref());
                }
                let (mut terrain_material, _) =
                    upload::terrain_shader_material(catalog, theme, &closed.field);
                terrain_material.set_shader_parameter(
                    "textured",
                    &(if closed.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
                );
                let horizon_material = upload::horizon_peak_material(&terrain_material);
                let mut terrain_group = Node3D::new_alloc();
                terrain_group.set_name("Terrain");
                staging_world.add_child(&terrain_group);
                let mut landmarks_group = Node3D::new_alloc();
                landmarks_group.set_name("Landmarks");
                staging_world.add_child(&landmarks_group);

                let mut extra = 7u32; // bridges, galleries, hut, guard, arch, posts, furniture
                if closed.trail {
                    extra = 0;
                }
                let total_steps = closed.chunks.len() as u32
                    + 1
                    + closed.road_runs.len() as u32
                    + extra
                    + closed.scatter_chunks.len() as u32
                    + closed.placed.len() as u32;
                let sample_count = closed.samples.len();
                Self {
                    staging_world,
                    theme: theme.clone(),
                    terrain_group,
                    landmarks_group: Some(landmarks_group),
                    terrain_material,
                    horizon_material,
                    scatter_cache: ScatterMeshCache::new(),
                    closed: Some(ClosedUpload {
                        prepared: closed,
                        terrain_i: 0,
                        road_i: 0,
                        scatter_i: 0,
                        landmark_i: 0,
                        step: ClosedStep::TerrainChunk,
                        bridges_done: false,
                        rivers_done: false,
                        galleries_done: false,
                        hut_done: false,
                        guard_done: false,
                        arch_done: false,
                        posts_done: false,
                        furniture_done: false,
                        steps_done: 0,
                    }),
                    endless_upload: None,
                    finished_endless: None,
                    total_steps: total_steps.max(1),
                    done_steps: 0,
                    stats: TerrainUploadStats {
                        sample_count,
                        ..TerrainUploadStats::default()
                    },
                    prepared_road: None,
                    rider_distance_m,
                }
            }
            PreparedWorld::Endless(endless) => {
                let (mut material, _) =
                    upload::terrain_shader_material(catalog, theme, &endless.field);
                material
                    .set_shader_parameter("haze_start", &stream::ENDLESS_HAZE_START.to_variant());
                material.set_shader_parameter("haze_end", &stream::ENDLESS_HAZE_END.to_variant());
                material.set_shader_parameter(
                    "textured",
                    &(if endless.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
                );
                let mut chunk_root = Node3D::new_alloc();
                chunk_root.set_name("Terrain");
                staging_world.add_child(&chunk_root);
                let mut planner = ChunkPlanner::default();
                let prime_at = rider_distance_m.max(0.0);
                let _ = planner.prime(endless.route.as_ref(), prime_at);
                let total_steps =
                    endless.primed_coords.len() as u32 + endless.road_runs.len() as u32 + 1;

                Self {
                    staging_world,
                    theme: theme.clone(),
                    terrain_group: chunk_root.clone(),
                    landmarks_group: None,
                    terrain_material: material.clone(),
                    horizon_material: material.clone(),
                    scatter_cache: ScatterMeshCache::new(),
                    closed: None,
                    endless_upload: Some(EndlessUpload {
                        prepared: endless,
                        chunk_root,
                        chunks: std::collections::HashMap::new(),
                        coord_i: 0,
                        road_i: 0,
                        step: EndlessStep::PrimedCoord,
                        material,
                        planner,
                        steps_done: 0,
                    }),
                    finished_endless: None,
                    total_steps: total_steps.max(1),
                    done_steps: 0,
                    stats: TerrainUploadStats::default(),
                    prepared_road: None,
                    rider_distance_m,
                }
            }
        }
    }

    fn progress_percent(&self) -> u8 {
        ((self.done_steps as u64 * 100) / self.total_steps as u64).min(100) as u8
    }

    fn sync_progress_from_state(&mut self) {
        self.done_steps = if let Some(c) = &self.closed {
            c.steps_done
        } else if let Some(e) = &self.endless_upload {
            e.steps_done
        } else {
            self.done_steps
        }
        .min(self.total_steps);
    }

    fn step(&mut self, catalog: &Catalog, budget_us: u64) -> bool {
        let start = Time::singleton().get_ticks_usec();
        loop {
            let more = if self.closed.is_some() {
                self.step_closed(catalog)
            } else {
                self.step_endless(catalog)
            };
            self.sync_progress_from_state();
            if !more {
                return true;
            }
            if Time::singleton().get_ticks_usec().saturating_sub(start) >= budget_us {
                return false;
            }
        }
    }

    fn step_closed(&mut self, catalog: &Catalog) -> bool {
        let Some(state) = self.closed.as_mut() else {
            return false;
        };
        let prepared = &state.prepared;
        match state.step {
            ClosedStep::TerrainChunk => {
                if state.terrain_i < prepared.chunks.len() {
                    let chunk = &prepared.chunks[state.terrain_i];
                    self.stats.terrain_tris += upload::upload_terrain_chunk(
                        &mut self.terrain_group,
                        chunk,
                        &self.terrain_material,
                    );
                    self.stats.chunks += 1;
                    state.terrain_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = ClosedStep::Backdrop;
            }
            ClosedStep::Backdrop => {
                if let Some((ref far_mesh, tris)) = prepared.far {
                    self.stats.backdrop_tris = upload::upload_far_mesh(
                        &mut self.terrain_group,
                        far_mesh,
                        tris,
                        &self.terrain_material,
                    );
                }
                if self.theme.name != "farmland" {
                    if let Some(ref horizon) = prepared.horizon {
                        upload::upload_horizon_peak(
                            &mut self.terrain_group,
                            horizon,
                            &self.horizon_material,
                        );
                    }
                    if let Some(ref mount) = prepared.mount_penguin {
                        upload::upload_mount_penguin(&mut self.terrain_group, mount, catalog);
                    }
                    if let Some(ref volcano) = prepared.volcano_mesh {
                        upload::upload_volcano(
                            &mut self.terrain_group,
                            volcano,
                            &self.horizon_material,
                        );
                    }
                    if let Some((ref plume, origin)) = prepared.volcano_plume {
                        upload::upload_volcano_plume(&mut self.terrain_group, plume, origin);
                    }
                }
                state.step = ClosedStep::Road;
                state.steps_done += 1;
                return true;
            }
            ClosedStep::Road => {
                if state.road_i < prepared.road_runs.len() {
                    let run = &prepared.road_runs[state.road_i];
                    upload::upload_road_run(
                        &mut self.staging_world,
                        run,
                        catalog,
                        &self.theme.name,
                        prepared.trail,
                    );
                    state.road_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = ClosedStep::Bridges;
            }
            ClosedStep::Bridges => {
                if !state.rivers_done {
                    upload::upload_rivers(&mut self.terrain_group, &prepared.rivers);
                    state.rivers_done = true;
                }
                if !state.bridges_done {
                    for bridge in &prepared.bridges {
                        upload::upload_bridge(&mut self.staging_world, bridge, catalog);
                    }
                    state.bridges_done = true;
                    if !prepared.trail {
                        state.steps_done += 1;
                    }
                }
                state.step = ClosedStep::Galleries;
                return true;
            }
            ClosedStep::Galleries => {
                if !state.galleries_done {
                    upload::upload_galleries(&mut self.staging_world, &prepared.galleries, catalog);
                    state.galleries_done = true;
                    if !prepared.trail {
                        state.steps_done += 1;
                    }
                }
                state.step = ClosedStep::Hut;
                return true;
            }
            ClosedStep::Hut => {
                if !state.hut_done {
                    if let Some(ref hut) = prepared.hut {
                        upload::upload_hut(&mut self.staging_world, hut, catalog);
                    }
                    state.hut_done = true;
                    if !prepared.trail {
                        state.steps_done += 1;
                    }
                }
                state.step = ClosedStep::GuardRails;
                return true;
            }
            ClosedStep::GuardRails => {
                if !state.guard_done {
                    if let Some(ref rails) = prepared.guard_rails {
                        upload::upload_guard_rails(&mut self.staging_world, rails);
                    }
                    state.guard_done = true;
                    if !prepared.trail {
                        state.steps_done += 1;
                    }
                }
                state.step = ClosedStep::Arch;
                return true;
            }
            ClosedStep::Arch => {
                if !state.arch_done {
                    if let Some(ref arch) = prepared.arch {
                        upload::upload_start_arch(&mut self.staging_world, arch, catalog);
                    }
                    super::crowds::spawn_course_crowds(
                        &mut self.staging_world,
                        &prepared.course,
                        &prepared.field,
                        &self.theme,
                        catalog,
                    );
                    state.arch_done = true;
                    if !prepared.trail {
                        state.steps_done += 1;
                    }
                }
                state.step = ClosedStep::Posts;
                return true;
            }
            ClosedStep::Posts => {
                if !state.posts_done {
                    if !prepared.trail {
                        upload::upload_posts(&mut self.staging_world, &prepared.posts, catalog);
                        state.steps_done += 1;
                    }
                    state.posts_done = true;
                }
                state.step = ClosedStep::Furniture;
                return true;
            }
            ClosedStep::Furniture => {
                if !state.furniture_done {
                    if !prepared.trail {
                        upload::upload_zone_furniture(
                            &mut self.staging_world,
                            &prepared.furniture,
                            catalog,
                        );
                        state.steps_done += 1;
                    }
                    state.furniture_done = true;
                }
                state.step = ClosedStep::Scatter;
                return true;
            }
            ClosedStep::Scatter => {
                if state.scatter_i < prepared.scatter_chunks.len() {
                    let chunk = &prepared.scatter_chunks[state.scatter_i];
                    if let Some(layer) = prepared.scatter_layers.get(chunk.layer_index) {
                        upload::upload_scatter_chunk(
                            &mut self.terrain_group,
                            &prepared.field,
                            &self.theme,
                            catalog,
                            layer,
                            chunk,
                            &self.scatter_cache,
                        );
                    }
                    state.scatter_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = ClosedStep::Landmark;
            }
            ClosedStep::Landmark => {
                if state.landmark_i < prepared.placed.len() {
                    let site = &prepared.placed[state.landmark_i];
                    if let Some(group) = self.landmarks_group.as_mut() {
                        landmarks::spawn_site(
                            group,
                            &prepared.course,
                            site,
                            state.landmark_i,
                            &prepared.field,
                            &self.theme,
                            catalog,
                        );
                    }
                    state.landmark_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                self.stats.road_tris = prepared.samples.len().saturating_sub(1) as i32 * 2;
                godot_print!(
                    "PENGUIN_PASS_SCATTER count={} trees={}",
                    prepared.scatter_report.count,
                    count_trees(&prepared.scatter_layers, &prepared.scatter_chunks)
                );
                return false;
            }
        }
        true
    }

    fn step_endless(&mut self, catalog: &Catalog) -> bool {
        let Some(state) = self.endless_upload.as_mut() else {
            return false;
        };
        match state.step {
            EndlessStep::PrimedCoord => {
                if state.coord_i < state.prepared.primed_coords.len() {
                    let coord = state.prepared.primed_coords[state.coord_i];
                    let mut group = Node3D::new_alloc();
                    group.set_name(&format!("Chunk{}_{}", coord.x, coord.z));
                    state.chunk_root.add_child(&group);
                    if let Some(chunk) = state
                        .prepared
                        .primed_chunks
                        .iter()
                        .find(|c| c.cx == coord.x && c.cz == coord.z)
                    {
                        upload::upload_terrain_chunk(&mut group, chunk, &state.material);
                    }
                    for sc in state
                        .prepared
                        .scatter_chunks
                        .iter()
                        .filter(|c| c.cx == coord.x && c.cz == coord.z)
                    {
                        if let Some(layer) = state.prepared.scatter_layers.get(sc.layer_index) {
                            upload::upload_scatter_chunk(
                                &mut group,
                                &state.prepared.field,
                                &self.theme,
                                catalog,
                                layer,
                                sc,
                                &self.scatter_cache,
                            );
                        }
                    }
                    state.chunks.insert((coord.x, coord.z), group);
                    state.coord_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = EndlessStep::Road;
            }
            EndlessStep::Road => {
                if state.road_i < state.prepared.road_runs.len() {
                    let run = &state.prepared.road_runs[state.road_i];
                    upload::upload_road_run(
                        &mut self.staging_world,
                        run,
                        catalog,
                        &self.theme.name,
                        false,
                    );
                    state.road_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = EndlessStep::Finish;
            }
            EndlessStep::Finish => {
                let road = self.staging_world.try_get_node_as::<MeshInstance3D>("Road");
                let Some(upload) = self.endless_upload.take() else {
                    return false;
                };
                let scatter = std::mem::replace(&mut self.scatter_cache, ScatterMeshCache::new());
                let route = upload.prepared.route.clone();
                let textured = upload.prepared.textured;
                let field = upload.prepared.field;
                let ground_plan = upload.prepared.ground_plan;
                self.finished_endless = Some(EndlessWorld::from_staged(
                    route,
                    upload.chunk_root,
                    upload.chunks,
                    road,
                    upload.planner,
                    field,
                    ground_plan,
                    upload.material,
                    textured,
                    scatter,
                    self.rider_distance_m,
                ));
                self.done_steps = self.total_steps;
                return false;
            }
        }
        true
    }

    #[allow(clippy::too_many_arguments)]
    fn finish(
        mut self,
        source: CourseLoadSource,
        theme: Theme,
        theme_name: String,
        theme_fallback: bool,
        _started_ms: u64,
        bake_ms: u64,
        upload_ms: u64,
        total_ms: u64,
        upload_frames: u32,
    ) -> CompletedWorld {
        godot_print!(
            "PENGUIN_PASS_WORLD_LOAD total_ms={total_ms} bake_ms={bake_ms} upload_ms={upload_ms} frames={upload_frames}"
        );
        let (
            scatter_count,
            scatter_checksum,
            scatter_violations,
            scene_course,
            endless_world,
            scenic_spots,
            scene_field,
        ) = if let Some(closed) = self.closed.take() {
            let prepared = closed.prepared;
            godot_print!(
                "PENGUIN_PASS_WORLD chunks={} terrain_tris={} fill_tris={} backdrop_tris={} road_tris={} samples={}",
                self.stats.chunks,
                self.stats.terrain_tris,
                self.stats.fill_tris,
                self.stats.backdrop_tris,
                self.stats.road_tris,
                self.stats.sample_count,
            );
            let scenic_spots = super::scenic_spots_from_placed(&prepared.placed);
            (
                prepared.scatter_report.count,
                prepared.scatter_report.checksum,
                prepared.scatter_report.violations,
                Some(prepared.course),
                None,
                scenic_spots,
                Some(prepared.field),
            )
        } else {
            let ew = self.finished_endless.take().expect("endless world");
            (0, 0, 0, None, Some(ew), Vec::new(), None)
        };

        CompletedWorld {
            staging_world: self.staging_world,
            source,
            prepared_road: self.prepared_road,
            theme,
            theme_name,
            theme_fallback,
            scatter_count,
            scatter_checksum,
            scatter_violations,
            endless_world,
            scene_course,
            scenic_spots,
            scene_field,
        }
    }
}

fn count_trees(
    layers: &[crate::theme::ScatterLayer],
    chunks: &[super::bake::PreparedScatterChunk],
) -> i32 {
    let mut trees = 0;
    for chunk in chunks {
        if layers
            .get(chunk.layer_index)
            .is_some_and(|l| l.kind == "tree")
        {
            trees += chunk.instances.len() as i32;
        }
    }
    trees
}
