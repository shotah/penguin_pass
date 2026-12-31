//! Sliding terrain window for endless roads.

use std::collections::HashMap;
use std::sync::Arc;

use godot::classes::{MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, PathSample};
use pp_session::EndlessRoute;
use pp_world::{ChunkCoord, ChunkDelta, ChunkPlanner, GroundPlan, PlannerConfig, plan};

use super::bake::PreparedClosedWorld;

use crate::assets::Catalog;
use crate::theme::Theme;

use super::add_road;
use super::bake;
use super::scenery::{ChunkScatterPlan, NearTreeShadowState, ScatterMeshCache, spawn_chunk_props};
use super::terrain::{
    emit_chunk, emit_field_chunk, field_from_samples_streaming, find_planned_chunk,
    sample_path_window, terrain_material_for,
};
use super::upload;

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
pub(crate) const ENDLESS_HAZE_START: f32 = 600.0;
pub(crate) const ENDLESS_HAZE_END: f32 = 2_500.0;
const ENDLESS_PROFILE_M: f64 = 10_000.0;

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
    tree_shadows: NearTreeShadowState,
    /// Chunk coords that need a terrain remesh after a mid-ride field slide.
    pending_remesh: Vec<ChunkCoord>,
    /// Chunk coords waiting for `queue_free`; keeps load and unload off the same frame.
    pending_unload: Vec<ChunkCoord>,
    /// Previous road mesh; freed at the start of the next tick (never same frame as a rebuild).
    pending_road_free: Option<Gd<MeshInstance3D>>,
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
        let chunks = upload::upload_endless_primeds(
            parent,
            &prepared,
            catalog,
            theme,
            &mut chunk_root,
            &coords,
        );
        let (mut material, _) = upload::terrain_shader_material(catalog, theme, &prepared.field);
        material.set_shader_parameter("haze_start", &ENDLESS_HAZE_START.to_variant());
        material.set_shader_parameter("haze_end", &ENDLESS_HAZE_END.to_variant());
        material.set_shader_parameter(
            "textured",
            &(if prepared.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
        );

        let mut planner = ChunkPlanner::try_new(pp_world::ChunkGrid::default(), cfg)
            .expect("endless ride planner config");
        let _ = planner.prime(prepared.route.as_ref(), dist);
        let _profile = prepared.profile_points.as_slice();
        let road = parent.try_get_node_as::<MeshInstance3D>("Road");

        let mut world = Self {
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
            tree_shadows: NearTreeShadowState::new(),
            pending_unload: Vec::new(),
            pending_remesh: Vec::new(),
            pending_road_free: None,
        };
        world.tree_shadows.register_loaded(&world.chunks);
        world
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
        rider_distance_m: f64,
        view_distance_m: u16,
    ) -> Self {
        let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
        let dist = rider_distance_m.max(0.0);
        let (from_m, to_m) = field_sample_window(dist, &cfg);
        let mut world = Self {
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
            tree_shadows: NearTreeShadowState::new(),
            pending_unload: Vec::new(),
            pending_remesh: Vec::new(),
            pending_road_free: None,
        };
        world.tree_shadows.register_loaded(&world.chunks);
        world
    }

    #[must_use]
    pub(crate) fn terrain_field(&self) -> &pp_world::Field {
        &self.field
    }

    pub(crate) fn tick(
        &mut self,
        parent: &mut Gd<Node3D>,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        catalog.begin_upload_step_unlimited();
        let _ = self
            .planner
            .set_config(PlannerConfig::from_view_distance_m(view_distance_m));
        let cfg = *self.planner.config();
        let dist = dist_m.max(0.0);
        if field_window_stale(
            dist,
            self.field_from_m,
            self.field_to_m,
            self.field_anchor_m,
            &cfg,
        ) {
            self.rebuild_field(dist, theme, catalog, false, &cfg);
            self.refresh_tree_shadows(dist);
            return;
        }
        if let Some(mut old) = self.pending_road_free.take() {
            old.queue_free();
        }
        let delta = self.planner.update(self.route.as_ref(), dist);
        let load_this_frame = !delta.load.is_empty();
        self.apply_stream_delta(&delta, theme, catalog);
        let remesh_cap = if load_this_frame {
            REMESH_BUDGET_WITH_LOADS
        } else {
            REMESH_BUDGET
        };
        self.drain_pending_remesh(remesh_cap, theme, catalog);
        if (dist - self.last_road_at_m).abs() > ROAD_REFRESH_M {
            self.refresh_road(parent, dist, catalog, theme, &cfg);
        }
        self.refresh_tree_shadows(dist);
    }

    fn refresh_tree_shadows(&mut self, dist_m: f64) {
        let p = self.route.position_at(dist_m);
        self.tree_shadows.refresh(Vector3::new(p[0], p[1], p[2]));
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
        self.material
            .set_shader_parameter("haze_start", &ENDLESS_HAZE_START.to_variant());
        self.material
            .set_shader_parameter("haze_end", &ENDLESS_HAZE_END.to_variant());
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
                self.tree_shadows.drop_chunk(coord.x, coord.z);
                node.queue_free();
            }
            self.spawn_chunk(coord, theme, catalog);
            remeshed += 1;
        }
    }

    fn remesh_loaded_chunks(&mut self, dist_m: f64, theme: &Theme, catalog: &Catalog) {
        for (_, mut node) in self.chunks.drain() {
            node.queue_free();
        }
        self.pending_unload.clear();
        self.tree_shadows.clear();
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
            self.tree_shadows.drop_chunk(coord.x, coord.z);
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
        self.tree_shadows.register_chunk(&group, coord.x, coord.z);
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
        let old = self.road.take();
        let from_m = (dist_m - cfg.lookbehind_m - FIELD_PAD_M).max(0.0);
        let to_m = dist_m + cfg.lookahead_m + FIELD_PAD_M;
        let samples = sample_path_window(self.route.as_ref(), from_m, to_m);
        let mut road_parent = parent.clone();
        add_road(&mut road_parent, None, &samples, catalog, &[], theme);
        self.road = parent.try_get_node_as::<MeshInstance3D>("Road");
        self.pending_road_free = old;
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

/// Streaming terrain and scatter for a closed loop course.
pub(crate) struct ClosedWorld {
    scenery_parent: Gd<Node3D>,
    landmark_stream: super::landmarks::stream::LandmarkStream,
    landmark_meta: super::landmarks::stream::LandmarkStreamMeta,
    course: Arc<Course>,
    pub(crate) prepared: PreparedClosedWorld,
    planner: ChunkPlanner,
    chunk_root: Gd<Node3D>,
    chunks: HashMap<(i32, i32), Gd<Node3D>>,
    corridor_proxies: HashMap<(i32, i32), Gd<MeshInstance3D>>,
    material: Gd<godot::classes::ShaderMaterial>,
    scatter_meshes: ScatterMeshCache,
    scenery_meta: upload::ClosedSceneryMeta,
    scenery_loaded: upload::ClosedSceneryLoaded,
    pending_unload: Vec<ChunkCoord>,
    backdrop_pending: bool,
    tree_shadows: NearTreeShadowState,
}

impl ClosedWorld {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn from_staged(
        scenery_parent: Gd<Node3D>,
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
        backdrop_pending: bool,
    ) -> Self {
        let mut world = Self {
            scenery_parent,
            landmark_stream,
            landmark_meta,
            course,
            prepared,
            planner,
            chunk_root,
            chunks,
            corridor_proxies: HashMap::new(),
            material,
            scatter_meshes,
            scenery_meta,
            scenery_loaded,
            pending_unload: Vec::new(),
            backdrop_pending,
            tree_shadows: NearTreeShadowState::new(),
        };
        world.tree_shadows.register_loaded(&world.chunks);
        world
    }

    #[must_use]
    pub(crate) fn terrain_field(&self) -> &pp_world::Field {
        &self.prepared.field
    }

    pub(crate) fn tick(
        &mut self,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        catalog.begin_upload_step_unlimited();
        let _ = self
            .planner
            .set_config(PlannerConfig::from_view_distance_m(view_distance_m));
        let cfg = *self.planner.config();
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
        }
        if self.corridor_proxies.is_empty() {
            self.populate_corridor_proxies(theme);
        }
        let dist = dist_m.max(0.0);
        let delta = self.planner.update(self.course.as_ref(), dist);
        let load_this_frame = !delta.load.is_empty();
        self.apply_stream_delta(&delta, theme, catalog);
        let load_cap = if load_this_frame {
            1
        } else {
            CLOSED_SCENERY_LOAD_BUDGET
        };
        let mut scenery_parent = self.scenery_parent.clone();
        upload::sync_closed_scenery_window(
            &mut scenery_parent,
            &mut self.chunk_root,
            &self.prepared,
            &self.scenery_meta,
            &mut self.scenery_loaded,
            dist,
            theme,
            catalog,
            load_cap,
            CLOSED_SCENERY_UNLOAD_BUDGET,
            &cfg,
        );
        self.scenery_parent = scenery_parent;
        self.landmark_stream.sync_window(
            &self.prepared,
            &self.landmark_meta,
            dist,
            theme,
            catalog,
            load_cap,
            CLOSED_SCENERY_UNLOAD_BUDGET,
            &cfg,
        );
        let p = self.course.position_at(dist);
        self.tree_shadows.refresh(Vector3::new(p[0], p[1], p[2]));
    }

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

    fn populate_corridor_proxies(&mut self, theme: &Theme) {
        if !self.corridor_proxies.is_empty() {
            return;
        }
        let mut group = Node3D::new_alloc();
        group.set_name("CorridorProxies");
        let textured = self.prepared.textured;
        for chunk in &self.prepared.ground_plan.chunks {
            let key = (chunk.cx, chunk.cz);
            let data = pp_world_mesh::terrain::build_corridor_proxy_mesh(
                &self.prepared.field,
                theme,
                chunk.cx,
                chunk.cz,
                textured,
            );
            if data.indices.is_empty() {
                continue;
            }
            let mesh = crate::mesh_util::upload_mesh(&data);
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(&format!("Proxy{}_{}", chunk.cx, chunk.cz));
            node.set_mesh(&mesh);
            node.set_surface_override_material(0, &self.material);
            node.set_visible(!self.chunks.contains_key(&key));
            group.add_child(&node);
            self.corridor_proxies.insert(key, node);
        }
        self.chunk_root.add_child(&group);
    }

    /// Synchronously finish loading the active streaming window after a teleport (`debug_seek`).
    pub(crate) fn flush_window(
        &mut self,
        dist_m: f64,
        view_distance_m: u16,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        for _ in 0..64 {
            let before = self.chunks.len();
            let had_backdrop = self.backdrop_pending;
            self.tick(dist_m, view_distance_m, theme, catalog);
            if !had_backdrop && self.chunks.len() == before && self.pending_unload.is_empty() {
                break;
            }
        }
    }

    fn free_chunk(&mut self, coord: ChunkCoord) -> bool {
        if let Some(mut node) = self.chunks.remove(&(coord.x, coord.z)) {
            self.tree_shadows.drop_chunk(coord.x, coord.z);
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
        self.tree_shadows.register_chunk(&group, coord.x, coord.z);
        self.chunks.insert((coord.x, coord.z), group);
        if let Some(proxy) = self.corridor_proxies.get_mut(&(coord.x, coord.z)) {
            proxy.set_visible(false);
        }
    }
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
