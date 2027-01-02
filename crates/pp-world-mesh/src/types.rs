//! Shared mesh bake types (Godot-free).

use std::sync::Arc;

use pp_course::Course;
use pp_routegen::EndlessRoute;
use pp_theme::{ScatterLayer, Theme};
use pp_world::{ChunkCoord, Field, GroundPlan, PlacedLandmark, ScatterSite};

use crate::scenery::{CourseScatterRules, ScatterReport};

/// Landmark pads and `field.set_pads` before the ground mesh is built (Godot `landmarks::prepare`).
pub type PrepareLandmarksFn = fn(&Course, &mut Field, &Theme) -> Vec<PlacedLandmark>;

/// Interleaved mesh surface for `ArrayMesh::add_surface_from_arrays`.
#[derive(Clone, Debug, Default)]
pub struct MeshData {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub colors: Vec<[f32; 4]>,
    pub uvs: Vec<[f32; 2]>,
    pub tangents: Vec<f32>,
    pub indices: Vec<i32>,
}

impl MeshData {
    /// Triangle count: indexed meshes use `indices.len() / 3`, else `positions.len() / 3`.
    #[must_use]
    pub fn triangle_count(&self) -> i32 {
        if !self.indices.is_empty() {
            (self.indices.len() / 3) as i32
        } else {
            (self.positions.len() / 3) as i32
        }
    }
}

/// Wall-time per closed-course bake stage, in milliseconds.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct BakeTimings {
    /// [`prepare_closed_world_prefix`] through the ground plan.
    pub ground_ms: u64,
    /// Far mesh, horizon, and volcano planning.
    pub backdrop_ms: u64,
    /// Main and branch road ribbon meshes.
    pub road_ms: u64,
    /// Rivers, bridges, galleries, guard rails, arch, posts, and furniture.
    pub scenery_ms: u64,
    /// Start-window scatter only.
    pub scatter_ms: u64,
    /// Sightline table bake.
    pub sightline_ms: u64,
    /// Fitted 8 m corridor-proxy heights.
    pub proxy_fit_ms: u64,
    /// Sum of the stage fields above.
    pub total_ms: u64,
}

impl BakeTimings {
    #[must_use]
    pub fn from_stages(
        ground_ms: u64,
        backdrop_ms: u64,
        road_ms: u64,
        scenery_ms: u64,
        scatter_ms: u64,
        sightline_ms: u64,
        proxy_fit_ms: u64,
    ) -> Self {
        let total_ms = ground_ms
            .saturating_add(backdrop_ms)
            .saturating_add(road_ms)
            .saturating_add(scenery_ms)
            .saturating_add(scatter_ms)
            .saturating_add(sightline_ms)
            .saturating_add(proxy_fit_ms);
        Self {
            ground_ms,
            backdrop_ms,
            road_ms,
            scenery_ms,
            scatter_ms,
            sightline_ms,
            proxy_fit_ms,
            total_ms,
        }
    }

    /// `PENGUIN_PASS_BAKE total_ms=… ground_ms=… backdrop_ms=… road_ms=… scenery_ms=… scatter_ms=… sightline_ms=… proxy_fit_ms=…`
    #[must_use]
    pub fn log_line(&self) -> String {
        format!(
            "PENGUIN_PASS_BAKE total_ms={} ground_ms={} backdrop_ms={} road_ms={} scenery_ms={} scatter_ms={} sightline_ms={} proxy_fit_ms={}",
            self.total_ms,
            self.ground_ms,
            self.backdrop_ms,
            self.road_ms,
            self.scenery_ms,
            self.scatter_ms,
            self.sightline_ms,
            self.proxy_fit_ms,
        )
    }
}

/// Centreline sample without Godot vectors.
#[derive(Clone, Copy, Debug)]
pub struct CenterPoint {
    pub distance_m: f64,
    pub position: [f32; 3],
    pub tangent: [f32; 3],
}

#[derive(Clone, Copy, Debug)]
pub struct ScatterInstance {
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
    pub slope: f32,
}

#[derive(Clone, Debug)]
pub struct PreparedScatterChunk {
    pub cx: i32,
    pub cz: i32,
    pub layer_index: usize,
    pub instances: Vec<ScatterInstance>,
}

#[derive(Clone, Debug)]
pub struct PreparedChunkMesh {
    pub cx: i32,
    pub cz: i32,
    pub mesh: MeshData,
    pub triangle_count: i32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RoadRunKind {
    Asphalt,
    Cobble,
    Brick,
    RoadGravel,
    RoadDirt,
    RoadSalt,
    TrailGravel,
    TrailDirt,
    TrailPlank,
}

#[derive(Clone, Debug)]
pub struct PreparedRoadRun {
    pub kind: RoadRunKind,
    pub mesh: MeshData,
    /// Distant ribbon for this slice. Empty for branch, endless, and trough runs.
    pub far_mesh: MeshData,
    pub index: usize,
    pub is_branch: bool,
    pub travel_start_m: f64,
    pub travel_end_m: f64,
}

#[derive(Clone, Debug)]
pub struct PreparedWaterPiece {
    pub prop_id: &'static str,
    pub position: [f32; 3],
    pub yaw: f32,
}

#[derive(Clone, Debug)]
pub struct PreparedBridge {
    pub position: [f32; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub prop_id: &'static str,
    pub scale_y: f32,
    pub scale_z: f32,
    pub water: Vec<PreparedWaterPiece>,
    /// Travel distance along the course centerline where the crossing deck begins.
    pub travel_start_m: f64,
    /// Travel distance along the course centerline where the crossing deck ends.
    pub travel_end_m: f64,
}

/// Plain-data water surface description passed from the worker to Godot.
///
/// Godot builds the visible water `ArrayMesh` and shades it with `river_water.gdshader`
/// on the budgeted main-thread upload; `pp-world-mesh` bakes no water triangles.
#[derive(Clone, Debug, PartialEq)]
pub enum PreparedWaterKind {
    /// Flat valley water-table plane spanning `[min_x, max_x, min_z, max_z]` at `water_y`.
    WaterTable {
        water_y: f32,
        bounds_xz: [f32; 4],
        flow_dir: [f32; 2],
    },
    /// Ground-resolved continuous river ribbon with water surface width and `[x, water_y, z]` points.
    Ribbon {
        width_m: f32,
        centerline: Vec<[f32; 3]>,
    },
}

#[derive(Clone, Debug, PartialEq)]
pub struct PreparedRiver {
    pub id: String,
    pub kind: PreparedWaterKind,
}

#[derive(Clone, Debug)]
pub struct PreparedMountPenguin {
    /// Catalogue mesh id for the horizon hero. Empty when only massifs are planned.
    pub hero_id: String,
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
    /// Layered exterior massif amphitheatre uploaded alongside the hero mesh.
    pub massifs: Vec<PreparedMassif>,
}

#[derive(Clone, Debug)]
pub struct PreparedMassif {
    pub prop_id: String,
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
}

#[derive(Clone, Debug)]
pub struct PreparedArch {
    pub origin: [f32; 3],
    pub aim: [f32; 3],
}

#[derive(Clone, Debug)]
pub struct PreparedPost {
    pub position: [f32; 3],
    pub kind: &'static str,
    pub distance_m: f64,
}

#[derive(Clone, Debug)]
pub struct PreparedFurniture {
    pub prop_id: &'static str,
    pub position: [f32; 3],
    pub yaw: f32,
    pub roll: f32,
    pub scale: f32,
    pub distance_m: f64,
}

#[derive(Clone, Debug)]
pub struct PreparedGuardRail {
    pub mesh: MeshData,
    pub travel_start_m: f64,
    pub travel_end_m: f64,
}

#[derive(Clone, Debug)]
pub struct PreparedGalleryPiece {
    pub prop_id: &'static str,
    pub position: [f32; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub scale_y: f32,
    pub scale_z: f32,
    /// Authored travel distance used when the piece was placed (gallery centre or portal).
    pub distance_m: f64,
    /// True only for cliff-crease rocks from [`crate::gallery::plan_cliff_crease_placements`].
    pub is_cliff: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LoadStage {
    Route,
    Terrain,
    Meshes,
    Scenery,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum LoadError {
    Cancelled,
    Failed(String),
}

pub struct PreparedClosedWorld {
    pub course: Arc<Course>,
    pub field: Field,
    pub ground_plan: GroundPlan,
    pub samples: Vec<CenterPoint>,
    pub placed: Vec<PlacedLandmark>,
    pub textured: bool,
    pub trail: bool,
    pub far: Option<(MeshData, i32)>,
    /// Resident scenery when the course is built on an authored trough.
    pub trough: Option<Box<crate::trough::PreparedTrough>>,
    pub horizon: Option<MeshData>,
    pub mount_penguin: Option<PreparedMountPenguin>,
    pub volcano_mesh: Option<MeshData>,
    pub volcano_plume: Option<(MeshData, [f32; 3])>,
    pub road_runs: Vec<PreparedRoadRun>,
    pub rivers: Vec<PreparedRiver>,
    pub bridges: Vec<PreparedBridge>,
    pub galleries: Vec<PreparedGalleryPiece>,
    pub guard_rails: Vec<PreparedGuardRail>,
    pub crowds: Vec<crate::scenery::PreparedCrowd>,
    pub arch: Option<PreparedArch>,
    pub posts: Vec<PreparedPost>,
    pub furniture: Vec<PreparedFurniture>,
    /// Streaming groups for [`Self::galleries`]. Non-cliff pieces stay single.
    pub gallery_groups: Vec<crate::batching::RouteGroup>,
    /// Streaming groups for [`Self::posts`], keyed by post kind.
    pub post_groups: Vec<crate::batching::RouteGroup>,
    /// Streaming groups for [`Self::furniture`], keyed by `prop_id`.
    pub furniture_groups: Vec<crate::batching::RouteGroup>,
    pub scatter_layers: Vec<ScatterLayer>,
    pub scatter_sites: Vec<ScatterSite>,
    pub scatter_rules: CourseScatterRules,
    pub scatter_chunks: Vec<PreparedScatterChunk>,
    pub scatter_report: ScatterReport,
    /// Terrain sightlines baked after scenery. Empty on trough courses.
    pub sightlines: pp_world::SightlineTable,
    /// Fitted 8 m corridor-proxy heights. Empty on trough courses.
    pub proxy_fits: Vec<crate::terrain::ProxyFit>,
    pub bake_timings: BakeTimings,
}

impl PreparedClosedWorld {
    /// Sum of [`MeshData::triangle_count`] over all [`PreparedRoadRun`] meshes.
    #[must_use]
    pub fn road_triangle_count(&self) -> i32 {
        self.road_runs
            .iter()
            .map(|run| run.mesh.triangle_count())
            .sum()
    }
}

pub struct PreparedEndlessWorld {
    pub route: Arc<EndlessRoute>,
    pub field: Field,
    pub ground_plan: GroundPlan,
    pub textured: bool,
    pub primed_chunks: Vec<PreparedChunkMesh>,
    pub scatter_layers: Vec<ScatterLayer>,
    pub scatter_chunks: Vec<PreparedScatterChunk>,
    pub road_runs: Vec<PreparedRoadRun>,
    pub profile_points: Vec<CenterPoint>,
    pub primed_coords: Vec<ChunkCoord>,
}

pub enum PreparedWorld {
    Closed(Box<PreparedClosedWorld>),
    Endless(Box<PreparedEndlessWorld>),
}

const _: () = {
    const fn assert_send<T: Send + 'static>() {}
    let _ = assert_send::<PreparedWorld>;
};

#[cfg(test)]
mod mesh_data_tests {
    use super::MeshData;

    #[test]
    fn triangle_count_indexed() {
        let mesh = MeshData {
            positions: vec![[0.0, 0.0, 0.0]; 6],
            indices: vec![0, 1, 2, 3, 4, 5],
            ..MeshData::default()
        };
        assert_eq!(mesh.triangle_count(), 2);
    }

    #[test]
    fn triangle_count_unindexed() {
        let mesh = MeshData {
            positions: vec![[0.0, 0.0, 0.0]; 9],
            ..MeshData::default()
        };
        assert_eq!(mesh.triangle_count(), 3);
    }
}
