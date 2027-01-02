//! Sliding terrain window for endless roads.

use std::collections::HashMap;
use std::sync::Arc;
use std::time::Instant;

use godot::classes::{MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, PathSample};
use pp_session::EndlessRoute;
use pp_world::{
    ChunkCoord, ChunkDelta, ChunkPlanner, GroundPlan, HazeEase, PlannerConfig, StreamCounts,
    StreamMeter, StreamSelector, distant_range, plan,
};

use super::bake::{BakedChunk, ChunkBaker, PreparedClosedWorld};

use crate::assets::Catalog;
use crate::theme::Theme;

use super::add_road;
use super::bake;
use super::far_road::{
    FAR_ROAD_UPLOAD_BUDGET, apply_distant_range, apply_far_road_ranges, ensure_far_road_parent,
    upload_far_road_slices, visible_far_road_count,
};
use super::scenery::{
    ChunkScatterPlan, ScatterMeshCache, apply_chunk_scatter_view_distance, spawn_chunk_props,
};
use super::shadows::{self, NearShadowState, ShadowAudit};
use super::terrain::{
    emit_chunk, emit_field_chunk, field_from_samples_streaming, find_planned_chunk,
    sample_path_window, terrain_material_for,
};
use super::upload;

static NEXT_CLOSED_WORLD_REVISION: std::sync::atomic::AtomicU64 =
    std::sync::atomic::AtomicU64::new(0);

/// Road ribbon mesh window slides at this interval (two chunks).
const ROAD_REFRESH_M: f64 = 256.0;
/// Field window slides at this interval (six chunks) as a backstop.
const FIELD_REFRESH_M: f64 = 768.0;
const FIELD_PAD_M: f64 = 192.0;
/// Rebuild when the rider window is within one chunk of the sampled field span.
const FIELD_COVERAGE_SAFETY_M: f64 = 128.0;
/// Extra metres baked past the coverage window so a rest pose is not stale
/// and a moving rider is not rebuilding every frame.
const FIELD_COVERAGE_HYSTERESIS_M: f64 = 256.0;
/// Mid-ride field slides mark loaded chunks dirty; remesh a few per frame.
const REMESH_BUDGET: usize = 2;
const REMESH_BUDGET_WITH_LOADS: usize = 1;
const LOAD_FRAME_UNLOAD_CAP: usize = 2;
const ENDLESS_PROFILE_M: f64 = 10_000.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct EndlessStreamActivity {
    chunks: usize,
    pending_remesh: usize,
    pending_unload: usize,
}

fn closed_scenery_loaded_count(loaded: &upload::ClosedSceneryLoaded) -> usize {
    loaded.roads.len()
        + loaded.bridges.len()
        + loaded.galleries.len()
        + loaded.posts.len()
        + loaded.furniture.len()
        + loaded.rivers.len()
        + loaded.guard_rails.len()
        + usize::from(loaded.start_arch)
        + loaded.crowds.len()
}

/// Streaming terrain and road ribbon for one endless ride.
pub(crate) struct EndlessWorld {
    route: Arc<EndlessRoute>,
    planner: ChunkPlanner,
    chunk_root: Gd<Node3D>,
    chunks: HashMap<(i32, i32), Gd<Node3D>>,
    road: Option<Gd<MeshInstance3D>>,
    last_road_at_m: f64,
    field: pp_world::Field,
    ground_plan: GroundPlan,
    material: Gd<godot::classes::ShaderMaterial>,
    textured: bool,
    field_anchor_m: f64,
    field_from_m: f64,
    field_to_m: f64,
    scatter_meshes: ScatterMeshCache,
    shadows: NearShadowState,
    /// Chunk coords that need a terrain remesh after a mid-ride field slide.
    pending_remesh: Vec<ChunkCoord>,
    /// Chunk coords waiting for `queue_free`; keeps load and unload off the same frame.
    pending_unload: Vec<ChunkCoord>,
    /// Previous road mesh; freed at the start of the next tick (never same frame as a rebuild).
    pending_road_free: Option<Gd<MeshInstance3D>>,
    road_materials: upload::RoadMaterials,
    applied_view_distance_m: u16,
    stream_meter: StreamMeter,
}

impl EndlessWorld {
    pub(crate) fn install(
        parent: &mut Gd<Node3D>,
        route: Arc<EndlessRoute>,
        theme: &Theme,
        catalog: &Catalog,
        rider_distance_m: f64,
        view_distance_m: u16,
    ) -> Self {
        use std::sync::atomic::{AtomicBool, AtomicU8};

        let (_, textured) = terrain_material_for(catalog, theme);
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        let prepared = bake::prepare_endless_world(
            route,
            theme.clone(),
            textured,
            rider_distance_m,
            view_distance_m,
            &cancel,
            &progress,
        )
        .expect("prepare endless world");
        Self::from_prepared(
            parent,
            prepared,
            catalog,
            theme,
            rider_distance_m,
            view_distance_m,
        )
    }

    pub(crate) fn from_prepared(
        parent: &mut Gd<Node3D>,
        prepared: bake::PreparedEndlessWorld,
        catalog: &Catalog,
        theme: &Theme,
        rider_distance_m: f64,
        view_distance_m: u16,
    ) -> Self {
        let mut chunk_root = Node3D::new_alloc();
        chunk_root.set_name("Terrain");
        parent.add_child(&chunk_root);

        let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
        let dist = rider_distance_m.max(0.0);
        let (from_m, to_m) = field_sample_window(dist, &cfg);
        let coords = prepared.primed_coords.clone();
        let (mut material, _) = upload::terrain_shader_material(catalog, theme, &prepared.field);
        upload::apply_endless_haze(&mut material, view_distance_m);
        material.set_shader_parameter(
            "textured",
            &(if prepared.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
        );
        let (chunks, road_materials) = upload::upload_endless_primeds(
            parent,
            &prepared,
            catalog,
            theme,
            &mut chunk_root,
            &material,
            &coords,
        );

        let mut planner = ChunkPlanner::try_new(pp_world::ChunkGrid::default(), cfg)
            .expect("endless ride planner config");
        let _ = planner.prime(prepared.route.as_ref(), dist);
        let _profile = prepared.profile_points.as_slice();
        let road = parent.try_get_node_as::<MeshInstance3D>("Road");

        Self {
            route: prepared.route,
            planner,
            chunk_root,
            chunks,
            road,
            last_road_at_m: dist,
            field: prepared.field,
            ground_plan: prepared.ground_plan,
            material,
            textured: prepared.textured,
            field_anchor_m: dist,
            field_from_m: from_m,
            field_to_m: to_m,
            scatter_meshes: ScatterMeshCache::new(),
            shadows: NearShadowState::new(parent.clone()),
            pending_unload: Vec::new(),
            pending_remesh: Vec::new(),
            pending_road_free: None,
            road_materials,
            applied_view_distance_m: 0,
            stream_meter: StreamMeter::new(),
        }
    }

    #[must_use]
    pub(crate) fn stream_debug_stats(&self) -> (StreamCounts, f64) {
        (
            StreamCounts {
                chunks: self.chunks.len(),
                scenery: 0,
                landmarks: 0,
                pending: self.planner.pending_count() + self.pending_unload.len(),
            },
            self.stream_meter.lifetime_worst_ms(),
        )
    }

    fn record_stream_tick(
        &mut self,
        started: Instant,
        before: EndlessStreamActivity,
        planner_work: bool,
    ) {
        let after = self.endless_stream_activity();
        let did_work = before != after || planner_work;
        let tick_ms = started.elapsed().as_secs_f64() * 1_000.0;
        let counts = StreamCounts {
            chunks: self.chunks.len(),
            scenery: 0,
            landmarks: 0,
            pending: self.planner.pending_count() + self.pending_unload.len(),
        };
        self.stream_meter.record_tick(tick_ms, counts, did_work);
        if let Some(report) = self.stream_meter.finish_window_if_due() {
            godot_print!("{}", report.log_line());
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn from_staged(
        route: Arc<EndlessRoute>,
        chunk_root: Gd<Node3D>,
        chunks: HashMap<(i32, i32), Gd<Node3D>>,
        road: Option<Gd<MeshInstance3D>>,
        planner: ChunkPlanner,
        field: pp_world::Field,
        ground_plan: GroundPlan,
        material: Gd<godot::classes::ShaderMaterial>,
        textured: bool,
        scatter_meshes: ScatterMeshCache,
        road_materials: upload::RoadMaterials,
        rider_distance_m: f64,
        view_distance_m: u16,
    ) -> Self {
        let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
        let dist = rider_distance_m.max(0.0);
        let (from_m, to_m) = field_sample_window(dist, &cfg);
        let world_root = world_root_from_chunk_root(&chunk_root);
        Self {
            route,
            planner,
            chunk_root,
            chunks,
            road,
            last_road_at_m: dist,
            field,
            ground_plan,
            material,
            textured,
            field_anchor_m: dist,
            field_from_m: from_m,
            field_to_m: to_m,
            scatter_meshes,
            shadows: NearShadowState::new(world_root),
            pending_unload: Vec::new(),
            pending_remesh: Vec::new(),
            pending_road_free: None,
            road_materials,
            applied_view_distance_m: 0,
            stream_meter: StreamMeter::new(),
        }
    }

    #[must_use]
    pub(crate) fn terrain_field(&self) -> &pp_world::Field {
        &self.field
    }

    fn endless_stream_activity(&self) -> EndlessStreamActivity {
        EndlessStreamActivity {
            chunks: self.chunks.len(),
            pending_remesh: self.pending_remesh.len(),
            pending_unload: self.pending_unload.len(),
        }
    }

    fn apply_live_view_distance(&mut self, view_distance_m: u16) {
        if self.applied_view_distance_m == view_distance_m {
            return;
        }
        self.applied_view_distance_m = view_distance_m;
        for group in self.chunks.values() {
            apply_chunk_scatter_view_distance(group, view_distance_m);
        }
        upload::apply_endless_haze(&mut self.material, view_distance_m);
    }

    pub(crate) fn tick(
        &mut self,
        parent: &mut Gd<Node3D>,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        let tick_started = Instant::now();
        let activity_before = self.endless_stream_activity();
        catalog.begin_upload_step_unlimited();
        let _ = self
            .planner
            .set_config(PlannerConfig::from_view_distance_m(view_distance_m));
        let cfg = *self.planner.config();
        self.apply_live_view_distance(view_distance_m);
        let dist = dist_m.max(0.0);
        if field_window_stale(
            dist,
            self.field_from_m,
            self.field_to_m,
            self.field_anchor_m,
            &cfg,
        ) {
            self.rebuild_field(dist, theme, catalog, false, &cfg);
            self.refresh_shadows(dist);
            self.record_stream_tick(tick_started, activity_before, true);
            return;
        }
        if let Some(mut old) = self.pending_road_free.take()
            && old.is_instance_valid()
        {
            old.queue_free();
        }
        let delta = self.planner.update(self.route.as_ref(), dist);
        let planner_work = !delta.load.is_empty() || !delta.unload.is_empty();
        let load_this_frame = !delta.load.is_empty();
        self.apply_stream_delta(&delta, theme, catalog);
        let remesh_cap = if load_this_frame {
            REMESH_BUDGET_WITH_LOADS
        } else {
            REMESH_BUDGET
        };
        self.drain_pending_remesh(remesh_cap, theme, catalog);
        let road_before = self.last_road_at_m;
        if (dist - self.last_road_at_m).abs() > ROAD_REFRESH_M {
            self.refresh_road(parent, dist, catalog, theme, &cfg);
        }
        let road_refreshed = self.last_road_at_m != road_before;
        self.refresh_shadows(dist);
        self.record_stream_tick(
            tick_started,
            activity_before,
            planner_work || road_refreshed,
        );
    }

    fn refresh_shadows(&mut self, dist_m: f64) {
        let p = self.route.position_at(dist_m);
        self.shadows.refresh(Vector3::new(p[0], p[1], p[2]));
    }

    #[must_use]
    pub(crate) fn shadow_audit(&self) -> ShadowAudit {
        self.shadows.audit()
    }

    fn rebuild_field(
        &mut self,
        dist_m: f64,
        theme: &Theme,
        catalog: &Catalog,
        prime: bool,
        cfg: &PlannerConfig,
    ) {
        let (from_m, to_m) = field_sample_window(dist_m, cfg);
        let samples = sample_path_window(self.route.as_ref(), from_m, to_m);
        let stream_bake_reach_m = cfg.lookahead_m as f32;
        self.field = field_from_samples_streaming(&samples, theme, stream_bake_reach_m);
        self.ground_plan = plan(&self.field);
        self.field_anchor_m = dist_m;
        self.field_from_m = from_m;
        self.field_to_m = to_m;
        if prime {
            self.remesh_loaded_chunks(dist_m, theme, catalog);
        } else {
            self.pending_remesh.clear();
            self.pending_remesh
                .extend(self.chunks.keys().map(|&(x, z)| ChunkCoord { x, z }));
        }
    }

    fn drain_pending_remesh(&mut self, budget: usize, theme: &Theme, catalog: &Catalog) {
        if budget == 0 || self.pending_remesh.is_empty() {
            return;
        }
        let pending = std::mem::take(&mut self.pending_remesh);
        let mut remeshed = 0usize;
        for coord in pending {
            if remeshed >= budget {
                self.pending_remesh.push(coord);
                continue;
            }
            if !self.chunks.contains_key(&(coord.x, coord.z)) {
                continue;
            }
            if let Some(mut node) = self.chunks.remove(&(coord.x, coord.z)) {
                if let Some(mut parent) = node.get_parent() {
                    parent.remove_child(&node);
                }
                node.queue_free();
            }
            self.spawn_chunk(coord, theme, catalog);
            remeshed += 1;
        }
    }

    fn remesh_loaded_chunks(&mut self, dist_m: f64, theme: &Theme, catalog: &Catalog) {
        for (_, mut node) in self.chunks.drain() {
            if let Some(mut parent) = node.get_parent() {
                parent.remove_child(&node);
            }
            node.queue_free();
        }
        self.pending_unload.clear();
        self.planner.reset();
        let dist = dist_m.max(0.0);
        let coords = self.planner.prime(self.route.as_ref(), dist);
        for coord in coords {
            self.spawn_chunk(coord, theme, catalog);
        }
    }

    /// Chunk streaming prefers loads: new terrain spawns this frame, unloads queue for later.
    /// With nothing to load, pending and fresh unloads share one `max_unloads_per_update` budget.
    fn apply_stream_delta(&mut self, delta: &ChunkDelta, theme: &Theme, catalog: &Catalog) {
        let cap = self.planner.config().max_unloads_per_update;
        if !delta.load.is_empty() {
            for coord in &delta.unload {
                self.push_pending_unload(*coord);
            }
            for coord in &delta.load {
                self.drop_pending_unload(coord.x, coord.z);
                if self.chunks.contains_key(&(coord.x, coord.z)) {
                    continue;
                }
                self.spawn_chunk(*coord, theme, catalog);
            }
            self.drain_pending_unload(LOAD_FRAME_UNLOAD_CAP);
            return;
        }
        let mut budget = cap;
        let pending = std::mem::take(&mut self.pending_unload);
        for coord in pending {
            if budget == 0 {
                self.push_pending_unload(coord);
                continue;
            }
            if self.free_chunk(coord) {
                budget -= 1;
            }
        }
        for coord in &delta.unload {
            if budget == 0 {
                self.push_pending_unload(*coord);
                continue;
            }
            if self.free_chunk(*coord) {
                budget -= 1;
            }
        }
    }

    fn drain_pending_unload(&mut self, budget: usize) {
        let mut remaining = budget;
        let pending = std::mem::take(&mut self.pending_unload);
        for coord in pending {
            if remaining == 0 {
                self.push_pending_unload(coord);
                continue;
            }
            if self.free_chunk(coord) {
                remaining -= 1;
            }
        }
    }

    fn push_pending_unload(&mut self, coord: ChunkCoord) {
        if !self.chunks.contains_key(&(coord.x, coord.z)) {
            return;
        }
        if self
            .pending_unload
            .iter()
            .any(|c| c.x == coord.x && c.z == coord.z)
        {
            return;
        }
        self.pending_unload.push(coord);
    }

    fn drop_pending_unload(&mut self, x: i32, z: i32) {
        self.pending_unload.retain(|c| c.x != x || c.z != z);
    }

    fn free_chunk(&mut self, coord: ChunkCoord) -> bool {
        if let Some(mut node) = self.chunks.remove(&(coord.x, coord.z)) {
            if let Some(mut parent) = node.get_parent() {
                parent.remove_child(&node);
            }
            node.queue_free();
            return true;
        }
        false
    }

    fn spawn_chunk(&mut self, coord: ChunkCoord, theme: &Theme, catalog: &Catalog) {
        let name = format!("Chunk{}_{}", coord.x, coord.z);
        let mut group = Node3D::new_alloc();
        group.set_name(&name);
        self.chunk_root.add_child(&group);
        if let Some(chunk) = find_planned_chunk(&self.ground_plan, coord.x, coord.z).cloned() {
            emit_chunk(
                &mut group,
                &self.field,
                theme,
                &self.material,
                &chunk,
                self.textured,
                false,
            );
        } else {
            emit_field_chunk(
                &mut group,
                &self.field,
                theme,
                &self.material,
                coord.x,
                coord.z,
                self.textured,
            );
        }
        let scatter = ChunkScatterPlan {
            field: &self.field,
            theme,
            sites: &[],
        };
        spawn_chunk_props(
            &mut group,
            &scatter,
            catalog,
            &self.scatter_meshes,
            coord.x,
            coord.z,
        );
        if self.applied_view_distance_m > 0 {
            apply_chunk_scatter_view_distance(&group, self.applied_view_distance_m);
        }
        self.chunks.insert((coord.x, coord.z), group);
    }

    fn refresh_road(
        &mut self,
        parent: &mut Gd<Node3D>,
        dist_m: f64,
        catalog: &Catalog,
        theme: &Theme,
        cfg: &PlannerConfig,
    ) {
        if let Some(mut old) = self.road.take()
            && old.is_instance_valid()
        {
            old.set_name("RoadPendingFree");
            if let Some(mut p) = old.get_parent() {
                p.remove_child(&old);
            }
            self.pending_road_free = Some(old);
        }
        let from_m = (dist_m - cfg.lookbehind_m - FIELD_PAD_M).max(0.0);
        let to_m = dist_m + cfg.lookahead_m + FIELD_PAD_M;
        let samples = sample_path_window(self.route.as_ref(), from_m, to_m);
        let mut road_parent = parent.clone();
        add_road(
            &mut road_parent,
            None,
            &samples,
            catalog,
            &[],
            theme,
            &mut self.road_materials,
        );
        self.road = parent.try_get_node_as::<MeshInstance3D>("Road");
        self.last_road_at_m = dist_m;
    }
}

/// Path-span the field must cover for the rider window at `dist_m`.
fn field_coverage_window(dist_m: f64, cfg: &PlannerConfig) -> (f64, f64) {
    let need_from = (dist_m - cfg.lookbehind_m - cfg.unload_margin_m - FIELD_PAD_M).max(0.0);
    let need_to = dist_m + cfg.lookahead_m + cfg.unload_margin_m + FIELD_PAD_M;
    (need_from, need_to)
}

/// Sample span baked into the sliding `Field`: coverage plus slack and travel hysteresis.
fn field_sample_window(dist_m: f64, cfg: &PlannerConfig) -> (f64, f64) {
    let (need_from, need_to) = field_coverage_window(dist_m, cfg);
    let pad = FIELD_COVERAGE_SAFETY_M + FIELD_COVERAGE_HYSTERESIS_M;
    ((need_from - pad).max(0.0), need_to + pad)
}

/// Whether the baked field sample no longer covers the streaming window.
///
/// Triggers on lookahead/lookbehind outrunning the last sample span, on
/// backward coverage, or on the `FIELD_REFRESH_M` interval backstop.
#[must_use]
fn field_window_stale(
    dist_m: f64,
    field_from_m: f64,
    field_to_m: f64,
    field_anchor_m: f64,
    cfg: &PlannerConfig,
) -> bool {
    if field_from_m.is_nan() || field_to_m.is_nan() {
        return true;
    }
    if (dist_m - field_anchor_m).abs() > FIELD_REFRESH_M {
        return true;
    }
    let (need_from, need_to) = field_coverage_window(dist_m, cfg);
    if need_to > field_to_m - FIELD_COVERAGE_SAFETY_M {
        return true;
    }
    need_from < field_from_m && field_from_m > 0.0
}

const CLOSED_SCENERY_LOAD_BUDGET: usize = 2;
const CLOSED_SCENERY_UNLOAD_BUDGET: usize = 2;
const CLOSED_RIDE_UPLOAD_COLD_CAP: u32 = 2;
const CLOSED_CORRIDOR_PROXY_BUDGET: usize = 16;
const CLOSED_BAKER_UPLOAD_CAP: usize = 2;
const CLOSED_BAKER_UPLOAD_BUDGET_MS: f64 = 3.0;

/// Streaming terrain and scatter for a closed loop course.
pub(crate) struct ClosedWorld {
    scenery_parent: Gd<Node3D>,
    landmark_stream: super::landmarks::stream::LandmarkStream,
    landmark_meta: super::landmarks::stream::LandmarkStreamMeta,
    course: Arc<Course>,
    pub(crate) prepared: Arc<PreparedClosedWorld>,
    baker: Option<ChunkBaker>,
    planner: ChunkPlanner,
    chunk_root: Gd<Node3D>,
    chunks: HashMap<(i32, i32), Gd<Node3D>>,
    corridor_proxies: HashMap<(i32, i32), Gd<MeshInstance3D>>,
    corridor_proxy_group: Option<Gd<Node3D>>,
    corridor_proxy_cursor: usize,
    far_road_cursor: usize,
    material: Gd<godot::classes::ShaderMaterial>,
    scatter_meshes: ScatterMeshCache,
    scenery_meta: upload::ClosedSceneryMeta,
    scenery_loaded: upload::ClosedSceneryLoaded,
    scenery_selector: StreamSelector,
    stream_clock: Instant,
    haze_ease: HazeEase,
    last_haze_step: Instant,
    distant_range_m: f32,
    pending_unload: Vec<ChunkCoord>,
    backdrop_pending: bool,
    shadows: NearShadowState,
    applied_view_distance_m: u16,
    crowd_revision_reconciled: u64,
    crowd_seat_pending: bool,
    world_revision: u64,
    stream_meter: StreamMeter,
}

impl ClosedWorld {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn from_staged(
        mut scenery_parent: Gd<Node3D>,
        landmark_stream: super::landmarks::stream::LandmarkStream,
        landmark_meta: super::landmarks::stream::LandmarkStreamMeta,
        course: Arc<Course>,
        prepared: PreparedClosedWorld,
        chunk_root: Gd<Node3D>,
        chunks: HashMap<(i32, i32), Gd<Node3D>>,
        planner: ChunkPlanner,
        material: Gd<godot::classes::ShaderMaterial>,
        scatter_meshes: ScatterMeshCache,
        scenery_meta: upload::ClosedSceneryMeta,
        scenery_loaded: upload::ClosedSceneryLoaded,
        catalog: &Catalog,
        backdrop_pending: bool,
    ) -> Self {
        godot_print!("{}", prepared.bake_timings.log_line());
        let world_revision = NEXT_CLOSED_WORLD_REVISION
            .fetch_add(1, std::sync::atomic::Ordering::Relaxed)
            .wrapping_add(1);
        let mut pockets = 0usize;
        let mut total_fans = 0usize;
        for crowd in &prepared.crowds {
            if crowd.fans.is_empty() {
                continue;
            }
            pockets += 1;
            total_fans += crowd.fans.len();
        }
        godot_print!("PENGUIN_PASS_CROWDS pockets={pockets} fans={total_fans}");
        let crowd_revision_reconciled = scenery_loaded.crowd_revision;
        ensure_far_road_parent(&mut scenery_parent);
        let mut scenery_meta = scenery_meta;
        super::stream_items::fill_scenery_stream_reach(
            &mut scenery_meta.stream,
            &prepared,
            catalog,
        );
        let mut scenery_selector = StreamSelector::new(
            scenery_meta.stream.items.clone(),
            prepared.course.length_m(),
            prepared.course.is_closed(),
        );
        mark_startup_scenery_loaded(&mut scenery_selector, &scenery_meta, &scenery_loaded);
        let haze_radius_m = prepared.field.haze_radius();
        let world_root = scenery_parent.clone();
        let mut world = Self {
            scenery_parent,
            landmark_stream,
            landmark_meta,
            course,
            prepared: Arc::new(prepared),
            baker: None,
            planner,
            chunk_root,
            chunks,
            corridor_proxies: HashMap::new(),
            corridor_proxy_group: None,
            corridor_proxy_cursor: 0,
            far_road_cursor: 0,
            material,
            scatter_meshes,
            scenery_meta,
            scenery_loaded,
            scenery_selector,
            stream_clock: Instant::now(),
            haze_ease: HazeEase::new(haze_radius_m),
            last_haze_step: Instant::now(),
            distant_range_m: distant_range(0.0),
            pending_unload: Vec::new(),
            backdrop_pending,
            shadows: NearShadowState::new(world_root),
            applied_view_distance_m: 0,
            crowd_revision_reconciled,
            crowd_seat_pending: false,
            world_revision,
            stream_meter: StreamMeter::new(),
        };
        world.landmark_stream.install_selector(
            world.landmark_meta.items.clone(),
            world.prepared.course.length_m(),
            world.prepared.course.is_closed(),
        );
        world.reconcile_crowd_paving();
        world
    }

    fn now_s(&self) -> f64 {
        self.stream_clock.elapsed().as_secs_f64()
    }

    fn current_distant_range_m(&self) -> f32 {
        if self.haze_ease.current_h() > 0.0 {
            self.distant_range_m
        } else {
            distant_range(f32::from(self.applied_view_distance_m.max(1)))
        }
    }

    #[must_use]
    pub(crate) fn stream_debug_stats(&self) -> (StreamCounts, f64, Vec<String>) {
        (
            StreamCounts {
                chunks: self.chunks.len(),
                scenery: closed_scenery_loaded_count(&self.scenery_loaded),
                landmarks: self.landmark_stream.loaded_count(),
                pending: self.stream_pending(),
            },
            self.stream_meter.lifetime_worst_ms(),
            self.landmark_stream.loaded_landmark_ids(&self.prepared),
        )
    }

    #[must_use]
    pub(crate) fn far_road_visible_count(&self) -> usize {
        visible_far_road_count(&self.scenery_loaded)
    }

    #[must_use]
    pub(crate) fn sightline_landmark_count(&self) -> usize {
        self.landmark_stream.sightline_loaded_count()
    }

    #[must_use]
    pub(crate) fn haze_h(&self) -> f32 {
        self.haze_ease.current_h()
    }

    #[must_use]
    pub(crate) fn haze_end(&self) -> f32 {
        self.haze_ease.haze().1
    }

    #[must_use]
    pub(crate) fn terrain_field(&self) -> &pp_world::Field {
        &self.prepared.field
    }

    #[must_use]
    pub(crate) fn paving(&self) -> &pp_world::PavingSurfaces {
        self.landmark_stream.paving()
    }

    #[must_use]
    pub(crate) fn world_revision(&self) -> u64 {
        self.world_revision
    }

    #[must_use]
    pub(crate) fn crowd_revision(&self) -> u64 {
        self.scenery_loaded.crowd_revision
    }

    #[must_use]
    pub(crate) fn loaded_crowd_names(&self) -> Vec<String> {
        let mut names: Vec<String> = self
            .scenery_loaded
            .crowds
            .iter()
            .filter_map(|&index| {
                self.prepared
                    .crowds
                    .get(index)
                    .map(|crowd| crowd.name.clone())
            })
            .collect();
        names.sort();
        names
    }

    pub(crate) fn take_crowd_seat_pending(&mut self) -> bool {
        let pending = self.crowd_seat_pending;
        self.crowd_seat_pending = false;
        pending
    }

    fn reconcile_crowd_paving(&mut self) {
        let dirty = self.landmark_stream.take_paving_dirty();
        let crowd_rev = self.scenery_loaded.crowd_revision;
        if !dirty && crowd_rev == self.crowd_revision_reconciled {
            return;
        }
        self.crowd_revision_reconciled = crowd_rev;
        self.crowd_seat_pending = true;
        let paving = self.landmark_stream.paving();
        let ancestor = self.scenery_parent.clone();
        if let Some(mut crowds) = self.scenery_parent.try_get_node_as::<Node3D>("Crowds") {
            super::crowds::seat_crowd_groups_under(&mut crowds, paving, &ancestor);
        }
        if let Some(mut landmarks) = self.scenery_parent.try_get_node_as::<Node3D>("Landmarks") {
            super::crowds::seat_crowd_groups_under(&mut landmarks, paving, &ancestor);
        }
    }

    fn apply_live_view_distance(&mut self, view_distance_m: u16) {
        if self.applied_view_distance_m == view_distance_m {
            return;
        }
        self.applied_view_distance_m = view_distance_m;
        for group in self.chunks.values() {
            apply_chunk_scatter_view_distance(group, view_distance_m);
        }
    }

    fn apply_closed_haze(&mut self, view_distance_m: u16, flush: bool) {
        let reach_m = self.scenery_selector.view().reach_m();
        self.haze_ease
            .set_target(f32::from(view_distance_m), reach_m);
        if flush {
            self.haze_ease.snap();
        } else {
            let dt = self.last_haze_step.elapsed().as_secs_f32().min(0.25);
            self.haze_ease.step(dt);
        }
        self.last_haze_step = Instant::now();
        if self.haze_ease.should_write_uniforms() {
            let (haze_start, haze_end) = self.haze_ease.haze();
            upload::set_shader_haze(&mut self.material, haze_start, haze_end);
            if self.prepared.trough.is_none() {
                self.scenery_loaded
                    .road_materials
                    .set_haze_range(haze_start, haze_end);
            }
            self.haze_ease.mark_uniforms_written();
        }
        if self.haze_ease.should_update_range() {
            let range_m = self.haze_ease.pending_range();
            for proxy in self.corridor_proxies.values_mut() {
                apply_distant_range(proxy, range_m);
            }
            apply_far_road_ranges(&mut self.scenery_loaded.far_road, range_m);
            self.distant_range_m = range_m;
            self.haze_ease.mark_range_applied();
        }
    }

    pub(crate) fn tick(
        &mut self,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        self.stream_frame(
            dist_m,
            view_distance_m,
            theme,
            catalog,
            false,
            CLOSED_CORRIDOR_PROXY_BUDGET,
        );
    }

    fn stream_frame(
        &mut self,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
        flush: bool,
        corridor_proxy_budget: usize,
    ) {
        let meter_started = if flush { None } else { Some(Instant::now()) };
        let chunks_before = self.chunks.len();
        let scenery_before = closed_scenery_loaded_count(&self.scenery_loaded);
        let landmarks_before = self.landmark_stream.loaded_count();
        let proxies_before = self.corridor_proxies.len();
        let backdrop_before = self.backdrop_pending;
        catalog.begin_upload_step_unlimited();
        if !flush {
            self.ensure_baker(theme);
        }
        let baker_active = !flush && self.baker_is_running();
        let mut cfg = PlannerConfig::from_view_distance_m(view_distance_m);
        if !flush && !baker_active {
            cfg.max_loads_per_update = cfg.max_loads_per_update.min(2);
        }
        let _ = self.planner.set_config(cfg);
        let cfg = *self.planner.config();
        self.apply_live_view_distance(view_distance_m);
        if self.backdrop_pending {
            let mut stats = upload::TerrainUploadStats::default();
            upload::upload_closed_backdrop(
                &mut self.chunk_root,
                &self.prepared,
                catalog,
                theme,
                &self.material,
                &mut stats,
            );
            self.backdrop_pending = false;
        } else {
            let far_budget = if flush {
                usize::MAX
            } else {
                FAR_ROAD_UPLOAD_BUDGET
            };
            self.step_far_road(theme, catalog, far_budget);
            self.step_corridor_proxies(theme, corridor_proxy_budget);
        }
        let dist = dist_m.max(0.0);
        let delta = self.planner.update(self.course.as_ref(), dist);
        if flush {
            self.flush_baker_inline(&delta, theme, catalog);
        }
        self.apply_stream_delta(&delta, theme, catalog, baker_active);
        if baker_active {
            self.collect_baker_uploads(dist, theme, catalog);
        }
        let load_this_frame = self.chunks.len() > chunks_before;
        let load_cap = if flush {
            usize::MAX
        } else if load_this_frame {
            1
        } else {
            CLOSED_SCENERY_LOAD_BUDGET
        };
        let unload_cap = if flush {
            usize::MAX
        } else {
            CLOSED_SCENERY_UNLOAD_BUDGET
        };
        let rider = self.course.position_at(dist);
        let rider_pos = [rider[0], rider[2]];
        let now_s = self.now_s();
        let mut scenery_parent = self.scenery_parent.clone();
        if !flush {
            catalog.begin_upload_step(CLOSED_RIDE_UPLOAD_COLD_CAP);
        }
        upload::sync_closed_scenery_window(
            &mut scenery_parent,
            &mut self.chunk_root,
            &self.prepared,
            &self.scenery_meta,
            &mut self.scenery_loaded,
            &mut self.scenery_selector,
            dist,
            rider_pos,
            now_s,
            theme,
            catalog,
            load_cap,
            unload_cap,
            &cfg,
            flush,
        );
        self.scenery_parent = scenery_parent;
        self.apply_closed_haze(view_distance_m, flush);
        catalog.begin_upload_step_unlimited();
        self.landmark_stream.sync_window(
            &self.prepared,
            &self.landmark_meta,
            dist,
            rider_pos,
            now_s,
            theme,
            catalog,
            load_cap,
            unload_cap,
            &cfg,
            flush,
        );
        let p = rider;
        self.shadows.refresh(Vector3::new(p[0], p[1], p[2]));
        self.reconcile_crowd_paving();
        if let Some(started) = meter_started {
            let did_work = chunks_before != self.chunks.len()
                || scenery_before != closed_scenery_loaded_count(&self.scenery_loaded)
                || landmarks_before != self.landmark_stream.loaded_count()
                || proxies_before != self.corridor_proxies.len()
                || backdrop_before != self.backdrop_pending;
            let tick_ms = started.elapsed().as_secs_f64() * 1_000.0;
            let counts = StreamCounts {
                chunks: self.chunks.len(),
                scenery: closed_scenery_loaded_count(&self.scenery_loaded),
                landmarks: self.landmark_stream.loaded_count(),
                pending: self.stream_pending(),
            };
            self.stream_meter.record_tick(tick_ms, counts, did_work);
            if let Some(report) = self.stream_meter.finish_window_if_due() {
                godot_print!("{}", report.log_line());
            }
        }
    }

    fn corridor_proxies_complete(&self) -> bool {
        self.corridor_proxy_cursor >= self.prepared.ground_plan.chunks.len()
    }

    fn far_road_complete(&self) -> bool {
        self.far_road_cursor >= self.prepared.road_runs.len()
    }

    fn step_far_road(&mut self, theme: &Theme, catalog: &Catalog, budget: usize) {
        let range_m = self.current_distant_range_m();
        upload_far_road_slices(
            &mut self.scenery_parent,
            &self.prepared,
            &mut self.scenery_loaded,
            catalog,
            theme,
            range_m,
            &mut self.far_road_cursor,
            budget,
        );
    }

    fn apply_stream_delta(
        &mut self,
        delta: &ChunkDelta,
        theme: &Theme,
        catalog: &Catalog,
        baker_active: bool,
    ) {
        if baker_active {
            for coord in &delta.unload {
                self.cancel_baker_pending(*coord);
            }
        }
        let cap = self.planner.config().max_unloads_per_update;
        if !delta.load.is_empty() {
            for coord in &delta.unload {
                self.push_pending_unload(*coord);
            }
            for coord in &delta.load {
                self.drop_pending_unload(coord.x, coord.z);
                if self.chunks.contains_key(&(coord.x, coord.z)) {
                    continue;
                }
                if baker_active {
                    if let Some(baker) = self.baker.as_ref() {
                        baker.request(*coord);
                    }
                } else {
                    self.spawn_chunk(*coord, theme, catalog);
                }
            }
            self.drain_pending_unload(LOAD_FRAME_UNLOAD_CAP);
            return;
        }
        let mut budget = cap;
        let pending = std::mem::take(&mut self.pending_unload);
        for coord in pending {
            if budget == 0 {
                self.push_pending_unload(coord);
                continue;
            }
            if self.free_chunk(coord) {
                budget -= 1;
            }
        }
        for coord in &delta.unload {
            if budget == 0 {
                self.push_pending_unload(*coord);
                continue;
            }
            if self.free_chunk(*coord) {
                budget -= 1;
            }
        }
    }

    fn drain_pending_unload(&mut self, budget: usize) {
        let mut remaining = budget;
        let pending = std::mem::take(&mut self.pending_unload);
        for coord in pending {
            if remaining == 0 {
                self.push_pending_unload(coord);
                continue;
            }
            if self.free_chunk(coord) {
                remaining -= 1;
            }
        }
    }

    fn push_pending_unload(&mut self, coord: ChunkCoord) {
        if !self.chunks.contains_key(&(coord.x, coord.z)) {
            return;
        }
        if self
            .pending_unload
            .iter()
            .any(|c| c.x == coord.x && c.z == coord.z)
        {
            return;
        }
        self.pending_unload.push(coord);
    }

    fn drop_pending_unload(&mut self, x: i32, z: i32) {
        self.pending_unload.retain(|c| c.x != x || c.z != z);
    }

    fn step_corridor_proxies(&mut self, theme: &Theme, budget: usize) {
        if self.corridor_proxies_complete() || budget == 0 {
            return;
        }
        let textured = self.prepared.textured;
        let chunks = &self.prepared.ground_plan.chunks;
        let mut built = 0usize;
        while self.corridor_proxy_cursor < chunks.len() && built < budget {
            let chunk = &chunks[self.corridor_proxy_cursor];
            self.corridor_proxy_cursor += 1;
            let key = (chunk.cx, chunk.cz);
            if self.corridor_proxies.contains_key(&key) {
                continue;
            }
            let data = pp_world_mesh::terrain::build_fitted_corridor_proxy_mesh(
                &self.prepared.field,
                chunk,
                &self.prepared.proxy_fits,
                theme,
                textured,
            );
            if data.indices.is_empty() {
                continue;
            }
            if self.corridor_proxy_group.is_none() {
                let mut group = Node3D::new_alloc();
                group.set_name("CorridorProxies");
                self.chunk_root.add_child(&group);
                self.corridor_proxy_group = Some(group);
            }
            let mesh = crate::mesh_util::upload_mesh(&data);
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(&format!("Proxy{}_{}", chunk.cx, chunk.cz));
            node.set_mesh(&mesh);
            node.set_surface_override_material(0, &self.material);
            shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
            node.set_visible(!self.chunks.contains_key(&key));
            apply_distant_range(&mut node, self.current_distant_range_m());
            if let Some(group) = self.corridor_proxy_group.as_mut() {
                group.add_child(&node);
            }
            self.corridor_proxies.insert(key, node);
            built += 1;
        }
    }

    /// Synchronously finish loading the active streaming window after a teleport (`debug_seek`).
    pub(crate) fn flush_window(
        &mut self,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        self.scenery_selector.set_flush(true);
        self.landmark_stream.set_flush(true);
        for _ in 0..64 {
            let before = self.chunks.len();
            let had_backdrop = self.backdrop_pending;
            self.stream_frame(dist_m, view_distance_m, theme, catalog, true, usize::MAX);
            if !had_backdrop
                && self.chunks.len() == before
                && self.pending_unload.is_empty()
                && self.corridor_proxies_complete()
                && self.far_road_complete()
                && self.scenery_selector.pending_count() == 0
                && self.landmark_stream.pending_count() == 0
            {
                break;
            }
        }
        self.scenery_selector.set_flush(false);
        self.landmark_stream.set_flush(false);
    }

    fn free_chunk(&mut self, coord: ChunkCoord) -> bool {
        if let Some(mut node) = self.chunks.remove(&(coord.x, coord.z)) {
            if let Some(mut parent) = node.get_parent() {
                parent.remove_child(&node);
            }
            node.queue_free();
            if let Some(proxy) = self.corridor_proxies.get_mut(&(coord.x, coord.z)) {
                proxy.set_visible(true);
            }
            return true;
        }
        false
    }

    fn spawn_chunk(&mut self, coord: ChunkCoord, theme: &Theme, catalog: &Catalog) {
        let (group, _) = upload::upload_closed_coord(
            &mut self.chunk_root,
            &self.prepared,
            coord,
            &self.material,
            theme,
            catalog,
            &mut self.scatter_meshes,
        );
        self.finish_spawned_chunk(coord, group);
    }

    fn spawn_baked_chunk(&mut self, baked: &BakedChunk, theme: &Theme, catalog: &Catalog) {
        let coord = baked.coord;
        if self.chunks.contains_key(&(coord.x, coord.z)) {
            return;
        }
        let (group, _) = upload::upload_baked_closed_chunk(
            &mut self.chunk_root,
            &self.prepared,
            baked,
            &self.material,
            theme,
            catalog,
            &mut self.scatter_meshes,
        );
        self.finish_spawned_chunk(coord, group);
    }

    fn finish_spawned_chunk(&mut self, coord: ChunkCoord, group: Gd<Node3D>) {
        if self.applied_view_distance_m > 0 {
            apply_chunk_scatter_view_distance(&group, self.applied_view_distance_m);
        }
        self.chunks.insert((coord.x, coord.z), group);
        if let Some(proxy) = self.corridor_proxies.get_mut(&(coord.x, coord.z)) {
            proxy.set_visible(false);
        }
    }

    fn stream_pending(&self) -> usize {
        let baker = self
            .baker
            .as_ref()
            .map(ChunkBaker::pending_count)
            .unwrap_or(0);
        self.planner.pending_count()
            + self.pending_unload.len()
            + baker
            + self.scenery_selector.pending_count()
            + self.landmark_stream.pending_count()
    }

    fn baker_is_running(&self) -> bool {
        self.baker.as_ref().is_some_and(ChunkBaker::is_running)
    }

    fn ensure_baker(&mut self, theme: &Theme) {
        if self.baker.is_none() {
            self.baker = Some(ChunkBaker::new(Arc::clone(&self.prepared), theme.clone()));
        }
    }

    fn cancel_baker_pending(&self, coord: ChunkCoord) {
        if let Some(baker) = self.baker.as_ref()
            && baker.is_pending(coord)
        {
            baker.cancel(coord);
        }
    }

    fn flush_baker_inline(&mut self, delta: &ChunkDelta, theme: &Theme, catalog: &Catalog) {
        let drained = {
            let Some(baker) = self.baker.as_ref() else {
                return;
            };
            baker.drain_all()
        };
        for coord in drained {
            if delta
                .unload
                .iter()
                .any(|unload| unload.x == coord.x && unload.z == coord.z)
            {
                continue;
            }
            if self.chunks.contains_key(&(coord.x, coord.z)) {
                continue;
            }
            self.spawn_chunk(coord, theme, catalog);
        }
    }

    fn collect_baker_uploads(&mut self, dist: f64, theme: &Theme, catalog: &Catalog) {
        let failed = self
            .baker
            .as_ref()
            .map(ChunkBaker::take_failed)
            .unwrap_or_default();
        for coord in failed {
            if self.chunks.contains_key(&(coord.x, coord.z)) {
                continue;
            }
            self.spawn_chunk(coord, theme, catalog);
        }
        let rider = self.course.position_at(dist);
        let started = Instant::now();
        let mut uploaded = 0usize;
        while uploaded < CLOSED_BAKER_UPLOAD_CAP {
            if uploaded > 0
                && started.elapsed().as_secs_f64() * 1_000.0 >= CLOSED_BAKER_UPLOAD_BUDGET_MS
            {
                break;
            }
            let Some(baked) = self
                .baker
                .as_ref()
                .and_then(|baker| baker.take_nearest(rider[0], rider[2]))
            else {
                break;
            };
            self.spawn_baked_chunk(&baked, theme, catalog);
            uploaded += 1;
        }
    }

    #[must_use]
    pub(crate) fn shadow_audit(&self) -> ShadowAudit {
        self.shadows.audit()
    }
}

fn mark_startup_scenery_loaded(
    selector: &mut StreamSelector,
    meta: &upload::ClosedSceneryMeta,
    loaded: &upload::ClosedSceneryLoaded,
) {
    for (item, task) in meta.stream.tasks.iter().enumerate() {
        let is_loaded = match task {
            upload::ClosedSceneryTask::Road(index) => loaded.roads.contains(index),
            upload::ClosedSceneryTask::River(index) => loaded.rivers.contains(index),
            upload::ClosedSceneryTask::Bridge(index) => loaded.bridges.contains(index),
            upload::ClosedSceneryTask::Gallery(index) => loaded.galleries.contains(index),
            upload::ClosedSceneryTask::GuardRails(index) => loaded.guard_rails.contains(index),
            upload::ClosedSceneryTask::StartArch => loaded.start_arch,
            upload::ClosedSceneryTask::Crowd(index) => loaded.crowds.contains(index),
            upload::ClosedSceneryTask::Post(index) => loaded.posts.contains(index),
            upload::ClosedSceneryTask::Furniture(index) => loaded.furniture.contains(index),
        };
        if is_loaded {
            selector.mark_loaded(item);
        } else if matches!(task, upload::ClosedSceneryTask::Crowd(index) if loaded.crowds_abandoned.contains(index))
        {
            selector.abandon(item);
        }
    }
}

fn world_root_from_chunk_root(chunk_root: &Gd<Node3D>) -> Gd<Node3D> {
    chunk_root
        .get_parent()
        .and_then(|parent| parent.try_cast::<Node3D>().ok())
        .unwrap_or_else(|| chunk_root.clone())
}

/// Elevation-strip points for the HUD on endless roads.
#[must_use]
pub(crate) fn endless_profile_points(path: &dyn PathSample) -> Vec<(f64, f32)> {
    let step = 20.0;
    let mut points = Vec::new();
    let mut distance = 0.0;
    while distance <= ENDLESS_PROFILE_M {
        points.push((distance, path.elevation_at(distance) as f32));
        distance += step;
    }
    points
}
