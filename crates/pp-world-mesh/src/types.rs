//! Shared mesh bake types (Godot-free).

use std::sync::Arc;

use pp_course::Course;
use pp_routegen::EndlessRoute;
use pp_theme::{ScatterLayer, Theme};
use pp_world::{ChunkCoord, Field, GroundPlan, PlacedLandmark};

use crate::scenery::ScatterReport;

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
    pub index: usize,
    pub is_branch: bool,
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
pub struct PreparedHut {
    pub position: [f32; 3],
    pub yaw: f32,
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
}

#[derive(Clone, Debug)]
pub struct PreparedFurniture {
    pub prop_id: &'static str,
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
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
    pub chunks: Vec<PreparedChunkMesh>,
    pub far: Option<(MeshData, i32)>,
    pub horizon: Option<MeshData>,
    pub mount_penguin: Option<PreparedMountPenguin>,
    pub volcano_mesh: Option<MeshData>,
    pub volcano_plume: Option<(MeshData, [f32; 3])>,
    pub road_runs: Vec<PreparedRoadRun>,
    pub rivers: Vec<PreparedRiver>,
    pub bridges: Vec<PreparedBridge>,
    pub galleries: Vec<PreparedGalleryPiece>,
    pub hut: Option<PreparedHut>,
    pub guard_rails: Option<MeshData>,
    pub arch: Option<PreparedArch>,
    pub posts: Vec<PreparedPost>,
    pub furniture: Vec<PreparedFurniture>,
    pub scatter_layers: Vec<ScatterLayer>,
    pub scatter_chunks: Vec<PreparedScatterChunk>,
    pub scatter_report: ScatterReport,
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
