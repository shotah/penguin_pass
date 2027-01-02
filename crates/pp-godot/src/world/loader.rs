//! Non-blocking course load: background bake plus budgeted Godot upload.

use std::collections::VecDeque;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use std::sync::mpsc;
use std::thread;

use godot::classes::{MeshInstance3D, Node, Node3D, Time, WorldEnvironment};
use godot::obj::Gd;
use godot::prelude::*;

use pp_course::Course;
use pp_session::{CourseChoice, PreparedRoad, RouteEntry, prepare_road};
use pp_view::camera::ScenicSpot;
use pp_view::shell::CourseLoadStage;
use pp_world::{ChunkPlanner, PlannerConfig};

use crate::assets::Catalog;
use crate::theme::Theme;

use super::bake::{
    LoadError, LoadStage, PreparedClosedWorld, PreparedEndlessWorld, PreparedWorld,
    closed_course_sync_ready_coords, endless_sync_ready_coords, prepare_closed_world,
    prepare_endless_world, sync_ready_planner_config,
};
use super::landmarks::stream::LandmarkStream;
use super::scenery::ScatterMeshCache;
use super::stream::EndlessWorld;
use super::upload::ClosedSceneryTask;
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
    pub parked_world_environment: Option<Gd<WorldEnvironment>>,
    pub source: CourseLoadSource,
    pub prepared_road: Option<PreparedRoad>,
    pub theme: Theme,
    pub theme_name: String,
    pub theme_fallback: bool,
    pub scatter_count: i32,
    pub scatter_checksum: i64,
    pub scatter_violations: i32,
    pub endless_world: Option<EndlessWorld>,
    pub closed_world: Option<stream::ClosedWorld>,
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

type LoadWorkerResult = Result<
    (
        Option<PreparedRoad>,
        PreparedWorld,
        Option<upload::ClosedSceneryMeta>,
    ),
    LoadError,
>;

enum JobPhase {
    Computing {
        rx: mpsc::Receiver<LoadWorkerResult>,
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
    view_distance_m: u16,
    phase: JobPhase,
}

impl CourseLoadJob {
    pub fn generation(&self) -> u64 {
        self.generation
    }

    pub fn staging_world(&self) -> Option<Gd<Node3D>> {
        match &self.phase {
            JobPhase::Uploading(uploader) => Some(uploader.staging_world.clone()),
            JobPhase::Computing { .. } | JobPhase::Done => None,
        }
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
        view_distance_m: u16,
    ) -> Self {
        super::landmarks::prewarm_kits();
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
                    view_distance_m,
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
            view_distance_m,
            phase: JobPhase::Computing { rx },
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn start_room(
        generation: u64,
        label: String,
        theme_name: String,
        theme: Theme,
        theme_fallback: bool,
        textured: bool,
        course: Arc<Course>,
        view_distance_m: u16,
    ) -> Self {
        super::landmarks::prewarm_kits();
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
            view_distance_m,
            phase: JobPhase::Computing { rx },
        }
    }

    pub fn poll(&mut self, catalog: &Catalog, budget_us: u64) -> PollResult {
        catalog.prefetch_g4_spike();
        if self.cancel.load(Ordering::Relaxed) {
            return PollResult::Cancelled;
        }
        if matches!(self.phase, JobPhase::Done) {
            return PollResult::Idle;
        }
        match &mut self.phase {
            JobPhase::Computing { rx } => match rx.try_recv() {
                Ok(Ok((road, prepared, scenery_meta))) => {
                    if let PreparedWorld::Closed(closed) = &prepared
                        && let Some(wear) = closed.course.road_wear()
                    {
                        self.theme.road_wear = wear;
                    }
                    self.pending_road = road;
                    self.stage.store(STAGE_UPLOADING, Ordering::Relaxed);
                    self.upload_started_ms = Time::singleton().get_ticks_msec();
                    let mut uploader = WorldUploader::new(
                        prepared,
                        scenery_meta,
                        &self.theme,
                        catalog,
                        self.rider_distance_m,
                        self.view_distance_m,
                    );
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

    /// Block until the worker finishes and `WorldUploader` exists. Does not upload.
    pub fn block_until_uploading(&mut self, catalog: &Catalog) -> Result<(), String> {
        catalog.prefetch_g4_spike();
        match &mut self.phase {
            JobPhase::Computing { rx, .. } => {
                let msg = rx
                    .recv()
                    .map_err(|_| "World load worker stopped.".to_owned())?;
                match msg {
                    Ok((road, prepared, scenery_meta)) => {
                        if let PreparedWorld::Closed(closed) = &prepared
                            && let Some(wear) = closed.course.road_wear()
                        {
                            self.theme.road_wear = wear;
                        }
                        self.pending_road = road;
                        self.stage.store(STAGE_UPLOADING, Ordering::Relaxed);
                        self.upload_started_ms = Time::singleton().get_ticks_msec();
                        let mut uploader = WorldUploader::new(
                            prepared,
                            scenery_meta,
                            &self.theme,
                            catalog,
                            self.rider_distance_m,
                            self.view_distance_m,
                        );
                        uploader.prepared_road = self.pending_road.clone();
                        self.phase = JobPhase::Uploading(Box::new(uploader));
                        Ok(())
                    }
                    Err(LoadError::Cancelled) => Err("Course load cancelled.".to_owned()),
                    Err(LoadError::Failed(s)) => Err(s),
                }
            }
            JobPhase::Uploading(_) => Ok(()),
            JobPhase::Done => Err("World load already finished.".to_owned()),
        }
    }

    pub fn flush_sync(mut self, catalog: &Catalog) -> Result<CompletedWorld, String> {
        if let Err(err) = self.block_until_uploading(catalog) {
            self.cancel_and_cleanup();
            return Err(err);
        }
        if !matches!(self.phase, JobPhase::Uploading(_)) {
            self.cancel_and_cleanup();
            return Err("World upload lost.".to_owned());
        }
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
        let JobPhase::Uploading(mut uploader) = std::mem::replace(&mut self.phase, JobPhase::Done)
        else {
            self.cancel_and_cleanup();
            return Err("World upload lost.".to_owned());
        };
        uploader.prepared_road = self.pending_road.take();
        Ok(uploader.finish(
            self.source.clone(),
            self.theme.clone(),
            self.theme_name.clone(),
            self.theme_fallback,
            self.started_ms,
            bake_ms,
            upload_ms,
            total_ms,
            self.upload_frames,
        ))
    }

    pub fn cancel_and_cleanup(self) {
        self.cancel.store(true, Ordering::Relaxed);
        if let JobPhase::Uploading(mut uploader) = self.phase {
            uploader.free_pending_tree_adds();
            free_load_nodes(
                uploader.staging_world,
                uploader.parked_world_environment.take(),
            );
        }
    }
}

pub(crate) fn free_load_nodes(
    staging_world: Gd<Node3D>,
    parked_world_environment: Option<Gd<WorldEnvironment>>,
) {
    if let Some(world_env) = parked_world_environment {
        free_maybe_in_tree(world_env.upcast());
    }
    free_maybe_in_tree(staging_world.upcast());
}

fn free_maybe_in_tree(node: Gd<godot::classes::Node>) {
    if node.is_inside_tree()
        && let Some(mut parent) = node.get_parent()
    {
        parent.remove_child(&node);
    }
    node.free();
}

#[allow(clippy::too_many_arguments)]
fn worker_local(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
    theme: Theme,
    textured: bool,
    rider_distance_m: f64,
    view_distance_m: u16,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> LoadWorkerResult {
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    let road = prepare_road(choice, reversed, custom).map_err(LoadError::Failed)?;
    if cancel.load(Ordering::Relaxed) {
        return Err(LoadError::Cancelled);
    }
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let (world, scenery_meta) = if let Some(route) = road.endless_route() {
        let prepared = prepare_endless_world(
            route,
            theme,
            textured,
            rider_distance_m,
            view_distance_m,
            cancel,
            progress,
        )?;
        (PreparedWorld::Endless(Box::new(prepared)), None)
    } else {
        let course = Arc::new(road.course().expect("closed course").clone());
        let prepared = prepare_closed_world(course, theme, textured, cancel, progress)?;
        let scenery_meta = upload::build_closed_scenery_meta(&prepared);
        (
            PreparedWorld::Closed(Box::new(prepared)),
            Some(scenery_meta),
        )
    };
    Ok((Some(road), world, scenery_meta))
}

fn worker_room(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> LoadWorkerResult {
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let prepared = prepare_closed_world(course, theme, textured, cancel, progress)?;
    let scenery_meta = upload::build_closed_scenery_meta(&prepared);
    Ok((
        None,
        PreparedWorld::Closed(Box::new(prepared)),
        Some(scenery_meta),
    ))
}

enum ClosedStep {
    PrimedCoord,
    Backdrop,
    SceneryTask,
    LandmarkTask,
    Finish,
}

enum EndlessStep {
    PrimedCoord,
    Road,
    Finish,
}

struct WorldUploader {
    staging_world: Gd<Node3D>,
    parked_world_environment: Option<Gd<WorldEnvironment>>,
    pending_tree_adds: VecDeque<(Gd<Node>, Gd<Node>)>,
    theme: Theme,
    terrain_group: Gd<Node3D>,
    landmark_stream: Option<LandmarkStream>,
    terrain_material: Gd<godot::classes::ShaderMaterial>,
    horizon_material: Gd<godot::classes::ShaderMaterial>,
    scatter_cache: ScatterMeshCache,
    closed: Option<ClosedUpload>,
    endless_upload: Option<EndlessUpload>,
    finished_endless: Option<EndlessWorld>,
    finished_closed: Option<stream::ClosedWorld>,
    total_steps: u32,
    done_steps: u32,
    stats: TerrainUploadStats,
    prepared_road: Option<PreparedRoad>,
    rider_distance_m: f64,
    view_distance_m: u16,
}

struct ClosedUpload {
    prepared: Box<PreparedClosedWorld>,
    primed_coords: Vec<pp_world::ChunkCoord>,
    coord_i: usize,
    chunks: std::collections::HashMap<(i32, i32), Gd<Node3D>>,
    planner: ChunkPlanner,
    step: ClosedStep,
    backdrop_static_done: bool,
    backdrop_mount_uploaded: bool,
    scenery_meta: upload::ClosedSceneryMeta,
    scenery_loaded: upload::ClosedSceneryLoaded,
    scenery_tasks: Vec<upload::ClosedSceneryTask>,
    scenery_task_i: usize,
    landmark_meta: super::landmarks::stream::LandmarkStreamMeta,
    landmark_tasks: Vec<usize>,
    landmark_task_i: usize,
    steps_done: u32,
    defer_backdrop: bool,
}

struct EndlessUpload {
    prepared: Box<PreparedEndlessWorld>,
    upload_coords: Vec<pp_world::ChunkCoord>,
    chunk_root: Gd<Node3D>,
    chunks: std::collections::HashMap<(i32, i32), Gd<Node3D>>,
    coord_i: usize,
    road_i: usize,
    step: EndlessStep,
    material: Gd<godot::classes::ShaderMaterial>,
    road_materials: upload::RoadMaterials,
    planner: ChunkPlanner,
    steps_done: u32,
}

impl WorldUploader {
    fn new(
        prepared: PreparedWorld,
        scenery_meta: Option<upload::ClosedSceneryMeta>,
        theme: &Theme,
        catalog: &Catalog,
        rider_distance_m: f64,
        view_distance_m: u16,
    ) -> Self {
        let mut staging_world = Node3D::new_alloc();
        staging_world.set_name("WorldStaging");
        build_environment(&mut staging_world, theme, catalog);
        let parked_world_environment = park_staging_world_environment(&mut staging_world);
        attach_pipeline_warmup(&mut staging_world, theme);
        staging_world.set_visible(false);

        let mut uploader = match prepared {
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
                let horizon_material =
                    upload::horizon_peak_material(closed.field.haze_radius(), &terrain_material);
                let mut terrain_group = Node3D::new_alloc();
                terrain_group.set_name("Terrain");
                staging_world.add_child(&terrain_group);
                let landmark_stream = LandmarkStream::new(&mut staging_world);

                let prime_at = rider_distance_m.max(0.0);
                let ride_cfg = PlannerConfig::from_view_distance_m(view_distance_m);
                let title_cfg = sync_ready_planner_config(ride_cfg);
                let primed_coords =
                    closed_course_sync_ready_coords(closed.course.as_ref(), prime_at);
                let mut planner = ChunkPlanner::try_new(pp_world::ChunkGrid::default(), ride_cfg)
                    .expect("ride planner config");
                planner.seed_loaded_subset(&primed_coords);
                let landmark_meta = LandmarkStream::build_meta(&closed);
                let landmark_tasks = Vec::new();
                let scenery_meta = scenery_meta.expect("closed scenery meta");
                let scenery_tasks = upload::closed_scenery_tasks_for_window(
                    &closed,
                    &scenery_meta,
                    prime_at,
                    &title_cfg,
                )
                .into_iter()
                .filter(|task| matches!(task, ClosedSceneryTask::Road(_)))
                .collect::<Vec<_>>();
                let total_steps = primed_coords.len() as u32 + scenery_tasks.len() as u32 + 1;
                let sample_count = closed.samples.len();
                Self {
                    staging_world,
                    parked_world_environment,
                    pending_tree_adds: VecDeque::new(),
                    theme: theme.clone(),
                    terrain_group,
                    landmark_stream: Some(landmark_stream),
                    terrain_material,
                    horizon_material,
                    scatter_cache: ScatterMeshCache::new(),
                    closed: Some(ClosedUpload {
                        prepared: closed,
                        primed_coords,
                        coord_i: 0,
                        chunks: std::collections::HashMap::new(),
                        planner,
                        step: ClosedStep::PrimedCoord,
                        backdrop_static_done: false,
                        backdrop_mount_uploaded: false,
                        scenery_meta,
                        scenery_loaded: upload::ClosedSceneryLoaded::default(),
                        scenery_tasks,
                        scenery_task_i: 0,
                        landmark_meta,
                        landmark_tasks,
                        landmark_task_i: 0,
                        steps_done: 0,
                        defer_backdrop: true,
                    }),
                    endless_upload: None,
                    finished_endless: None,
                    finished_closed: None,
                    total_steps: total_steps.max(1),
                    done_steps: 0,
                    stats: TerrainUploadStats {
                        sample_count,
                        ..TerrainUploadStats::default()
                    },
                    prepared_road: None,
                    rider_distance_m,
                    view_distance_m,
                }
            }
            PreparedWorld::Endless(endless) => {
                let (mut material, _) =
                    upload::terrain_shader_material(catalog, theme, &endless.field);
                upload::apply_endless_haze(&mut material, view_distance_m);
                material.set_shader_parameter(
                    "textured",
                    &(if endless.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
                );
                let mut chunk_root = Node3D::new_alloc();
                chunk_root.set_name("Terrain");
                staging_world.add_child(&chunk_root);
                let ride_cfg = PlannerConfig::from_view_distance_m(view_distance_m);
                let mut planner = ChunkPlanner::try_new(pp_world::ChunkGrid::default(), ride_cfg)
                    .expect("ride planner config");
                let prime_at = rider_distance_m.max(0.0);
                let upload_coords = endless_sync_ready_coords(endless.route.as_ref(), prime_at);
                planner.seed_loaded_subset(&upload_coords);
                let total_steps = upload_coords.len() as u32 + endless.road_runs.len() as u32 + 1;

                Self {
                    staging_world,
                    parked_world_environment,
                    pending_tree_adds: VecDeque::new(),
                    theme: theme.clone(),
                    terrain_group: chunk_root.clone(),
                    landmark_stream: None,
                    terrain_material: material.clone(),
                    horizon_material: material.clone(),
                    scatter_cache: ScatterMeshCache::new(),
                    closed: None,
                    endless_upload: Some(EndlessUpload {
                        prepared: endless,
                        upload_coords,
                        chunk_root,
                        chunks: std::collections::HashMap::new(),
                        coord_i: 0,
                        road_i: 0,
                        step: EndlessStep::PrimedCoord,
                        material,
                        road_materials: upload::RoadMaterials::default(),
                        planner,
                        steps_done: 0,
                    }),
                    finished_endless: None,
                    finished_closed: None,
                    total_steps: total_steps.max(1),
                    done_steps: 0,
                    stats: TerrainUploadStats::default(),
                    prepared_road: None,
                    rider_distance_m,
                    view_distance_m,
                }
            }
        };
        uploader.pending_tree_adds = stash_incremental_attach(&mut uploader.staging_world);
        uploader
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

    fn free_pending_tree_adds(&mut self) {
        for (child, _) in self.pending_tree_adds.drain(..) {
            free_maybe_in_tree(child);
        }
    }

    fn attach_one_pending_child(&mut self) -> bool {
        let Some((child, mut parent)) = self.pending_tree_adds.pop_front() else {
            return false;
        };
        parent.add_child(&child);
        true
    }

    fn step(&mut self, catalog: &Catalog, budget_us: u64) -> bool {
        if budget_us == u64::MAX {
            catalog.begin_upload_step_unlimited();
        } else {
            catalog.begin_upload_step(1);
        }
        if self.attach_one_pending_child() {
            if self.pending_tree_adds.is_empty()
                && let Some(mut atmosphere) = self
                    .staging_world
                    .try_get_node_as::<super::atmosphere::Atmosphere>("Atmosphere")
            {
                atmosphere.bind_mut().warm_hidden_precip();
            }
            return false;
        }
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
            ClosedStep::PrimedCoord => {
                if state.coord_i < state.primed_coords.len() {
                    let coord = state.primed_coords[state.coord_i];
                    let scatter_for_coord: Vec<_> = prepared
                        .scatter_chunks
                        .iter()
                        .filter(|c| c.cx == coord.x && c.cz == coord.z)
                        .collect();
                    for sc in &scatter_for_coord {
                        if let Some(layer) = prepared.scatter_layers.get(sc.layer_index)
                            && !catalog.scatter_layer_meshes_ready(layer)
                        {
                            let _ = catalog.props_for(layer);
                            return true;
                        }
                    }
                    let (group, tris) = upload::upload_closed_coord(
                        &mut self.terrain_group,
                        prepared,
                        coord,
                        &self.terrain_material,
                        &self.theme,
                        catalog,
                        &mut self.scatter_cache,
                    );
                    self.stats.terrain_tris += tris;
                    self.stats.chunks += 1;
                    state.chunks.insert((coord.x, coord.z), group);
                    state.coord_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = if state.defer_backdrop {
                    ClosedStep::SceneryTask
                } else {
                    ClosedStep::Backdrop
                };
            }
            ClosedStep::Backdrop => {
                if !state.backdrop_static_done {
                    if let Some((ref far_mesh, tris)) = prepared.far {
                        self.stats.backdrop_tris = upload::upload_far_mesh(
                            &mut self.terrain_group,
                            far_mesh,
                            tris,
                            &self.terrain_material,
                        );
                    }
                    if self.theme.ground_style != "farmland_crops" {
                        if let Some(ref horizon) = prepared.horizon {
                            upload::upload_horizon_peak(
                                &mut self.terrain_group,
                                horizon,
                                &self.horizon_material,
                            );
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
                    state.backdrop_static_done = true;
                    return true;
                }
                if self.theme.ground_style != "farmland_crops"
                    && let Some(ref mount) = prepared.mount_penguin
                    && !state.backdrop_mount_uploaded
                {
                    if !mount.hero_id.is_empty() && catalog.mesh_pending(&mount.hero_id) {
                        let _ = catalog.prop(&mount.hero_id);
                        return true;
                    }
                    for massif in &mount.massifs {
                        if catalog.mesh_pending(&massif.prop_id) {
                            let _ = catalog.prop(&massif.prop_id);
                            return true;
                        }
                    }
                    upload::upload_mount_penguin(&mut self.terrain_group, mount, catalog);
                    state.backdrop_mount_uploaded = true;
                    return true;
                }
                state.step = ClosedStep::SceneryTask;
                state.steps_done += 1;
                return true;
            }
            ClosedStep::SceneryTask => {
                if state.scenery_task_i < state.scenery_tasks.len() {
                    let task = state.scenery_tasks[state.scenery_task_i];
                    if !upload::closed_scenery_task_ready(catalog, prepared, &self.theme, &task) {
                        upload::touch_closed_scenery_task(catalog, prepared, &self.theme, &task);
                        return true;
                    }
                    let mut scenery_upload = upload::ClosedSceneryUpload {
                        scenery_parent: &mut self.staging_world,
                        terrain_group: &mut self.terrain_group,
                        prepared,
                        loaded: &mut state.scenery_loaded,
                        theme: &self.theme,
                        catalog,
                    };
                    if scenery_upload.run_task(&task) {
                        state.scenery_task_i += 1;
                        state.steps_done += 1;
                    } else if upload::closed_scenery_task_ready(
                        catalog,
                        prepared,
                        &self.theme,
                        &task,
                    ) {
                        // Meshes settled (loaded or cached failure) but spawn failed — do not spin.
                        state.scenery_task_i += 1;
                        state.steps_done += 1;
                    } else {
                        upload::touch_closed_scenery_task(catalog, prepared, &self.theme, &task);
                    }
                    return true;
                }
                state.step = ClosedStep::LandmarkTask;
                return true;
            }
            ClosedStep::LandmarkTask => {
                if state.landmark_task_i < state.landmark_tasks.len() {
                    let index = state.landmark_tasks[state.landmark_task_i];
                    let landmark_stream = self.landmark_stream.as_mut().expect("landmark stream");
                    landmark_stream.spawn_index(prepared, index, &self.theme, catalog);
                    state.landmark_task_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                self.stats.road_tris = prepared.road_triangle_count();
                state.step = ClosedStep::Finish;
                godot_print!(
                    "PENGUIN_PASS_SCATTER count={} trees={}",
                    prepared.scatter_report.count,
                    count_trees(&prepared.scatter_layers, &prepared.scatter_chunks)
                );
                return true;
            }
            ClosedStep::Finish => {
                catalog.begin_upload_step_unlimited();
                let Some(closed) = self.closed.take() else {
                    return false;
                };
                let prepared = *closed.prepared;
                let course = prepared.course.clone();
                let scatter = std::mem::replace(&mut self.scatter_cache, ScatterMeshCache::new());
                let material = self.terrain_material.clone();
                let chunk_root = self.terrain_group.clone();
                let landmark_stream = self.landmark_stream.take().expect("landmark stream");
                let landmark_meta = closed.landmark_meta;
                let scenery_meta = closed.scenery_meta;
                let scenery_loaded = closed.scenery_loaded;
                self.done_steps = closed.steps_done.saturating_add(1).min(self.total_steps);
                self.finished_closed = Some(stream::ClosedWorld::from_staged(
                    self.staging_world.clone(),
                    landmark_stream,
                    landmark_meta,
                    course,
                    prepared,
                    chunk_root,
                    closed.chunks,
                    closed.planner,
                    material,
                    scatter,
                    scenery_meta,
                    scenery_loaded,
                    catalog,
                    closed.defer_backdrop,
                ));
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
                if state.coord_i < state.upload_coords.len() {
                    let coord = state.upload_coords[state.coord_i];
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
                    let scatter_for_coord: Vec<_> = state
                        .prepared
                        .scatter_chunks
                        .iter()
                        .filter(|c| c.cx == coord.x && c.cz == coord.z)
                        .collect();
                    for sc in &scatter_for_coord {
                        if let Some(layer) = state.prepared.scatter_layers.get(sc.layer_index)
                            && !catalog.scatter_layer_meshes_ready(layer)
                        {
                            let _ = catalog.props_for(layer);
                            return true;
                        }
                    }
                    for sc in scatter_for_coord {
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
                        &self.theme,
                        false,
                        &mut state.road_materials,
                    );
                    state.road_i += 1;
                    state.steps_done += 1;
                    return true;
                }
                state.step = EndlessStep::Finish;
            }
            EndlessStep::Finish => {
                catalog.begin_upload_step_unlimited();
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
                    upload.road_materials,
                    self.rider_distance_m,
                    self.view_distance_m,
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
            closed_world,
        ) = if let Some(cw) = self.finished_closed.take() {
            let prepared = &cw.prepared;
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
                Some(prepared.course.clone()),
                None,
                scenic_spots,
                None,
                Some(cw),
            )
        } else {
            let ew = self.finished_endless.take().expect("endless world");
            (0, 0, 0, None, Some(ew), Vec::new(), None, None)
        };

        CompletedWorld {
            staging_world: self.staging_world,
            parked_world_environment: self.parked_world_environment,
            source,
            prepared_road: self.prepared_road,
            theme,
            theme_name,
            theme_fallback,
            scatter_count,
            scatter_checksum,
            scatter_violations,
            endless_world,
            closed_world,
            scene_course,
            scenic_spots,
            scene_field,
        }
    }
}

fn park_staging_world_environment(staging: &mut Gd<Node3D>) -> Option<Gd<WorldEnvironment>> {
    let world_env = staging.try_get_node_as::<WorldEnvironment>("WorldEnvironment")?;
    staging.remove_child(&world_env);
    Some(world_env)
}

fn attach_pipeline_warmup(staging: &mut Gd<Node3D>, theme: &Theme) {
    let spray = super::water::build_waterfall_spray_warmup(theme);
    staging.add_child(&spray);
    upload::attach_tunnel_lantern_warmup(staging);
}

fn stash_incremental_attach(staging: &mut Gd<Node3D>) -> VecDeque<(Gd<Node>, Gd<Node>)> {
    let mut pending = VecDeque::new();
    let staging_node = staging.clone().upcast::<Node>();
    if let Some(mut atmosphere) = staging.try_get_node_as::<Node>("Atmosphere") {
        stash_children(&mut atmosphere, &mut pending);
    }
    if let Some(mut spray) = staging.try_get_node_as::<Node>("WaterfallSprayWarmup") {
        stash_children(&mut spray, &mut pending);
    }
    let mut roots = Vec::new();
    for index in 0..staging.get_child_count() {
        if let Some(child) = staging.get_child(index) {
            roots.push(child);
        }
    }
    let mut staged = VecDeque::new();
    for child in roots {
        staging.remove_child(&child);
        staged.push_back((child, staging_node.clone()));
    }
    staged.append(&mut pending);
    staged
}

fn stash_children(parent: &mut Gd<Node>, pending: &mut VecDeque<(Gd<Node>, Gd<Node>)>) {
    let mut kids = Vec::new();
    for index in 0..parent.get_child_count() {
        if let Some(child) = parent.get_child(index) {
            kids.push(child);
        }
    }
    for child in kids {
        parent.remove_child(&child);
        pending.push_back((child, parent.clone()));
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
