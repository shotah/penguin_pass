//! Pure-Rust world mesh buffers for async course loading.
//!
//! Zero Godot types: safe to run on a worker thread. Godot uploads via `pp-godot`.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};

use pp_core::RoadSurface;
use pp_course::{
    Course, CourseZone, Crossing, CrossingStyle, CutSide, GalleryKind, LandmarkSide, RiverPoint,
    RoadFurniture, ZoneEnclosure,
};
use pp_ground::{ROAD_BED_CLEARANCE_M, snapped_edge_height};
use pp_routegen::EndlessRoute;
use pp_scatter::instance_hash;
use pp_theme::{ScatterLayer, Theme};
use pp_view::camera::road_bank_rad;
use pp_world::ScatterSite;
use pp_world::{
    BranchRoadPolyline, ChunkCoord, ChunkGrid, ChunkPlanner, Field, GalleryMound, GroundPlan,
    PlacedLandmark, PlannedChunk, PlannedFar, PlannerConfig, SKIRT_M, Skirt, horizon_anchor,
    horizon_in_view, plan,
};

use crate::road::{
    BRANCH_CROSS_SECTION, BRANCH_EDGE_START_M, BRANCH_FLARE_SIDE_M, BRANCH_FLARE_SPAN_M,
    BRANCH_MAIN_EDGE_MIN_M, BRANCH_TAIL_DROP_M, BRANCH_TAIL_TAPER_M, BRANCH_TERRAIN_LIFT_M,
    RIBBON_WIDTH_M, SAMPLE_GAP_M, TRAIL_CROSS, TRAIL_CROSS_DROPS, TRAIL_STRIP_WIDTH_M,
    TRAIL_WIDTH_M, trail_ground_sink_m,
};
use crate::scenery::{self, CourseScatterRules, ScatterReport};
use crate::terrain::{
    CenterSample, closed_course_field, crossing_over_authored_river, crossing_span,
    crossing_travel_spans, crossing_water_landmarks, crossing_water_pieces, detail_noise,
    field_from_samples_streaming, ground_color_rgba, is_viaduct_crossing, sample_centerline,
    sample_path_window,
};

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

#[derive(Clone, Debug)]
pub struct PreparedRiver {
    pub id: String,
    pub mesh: MeshData,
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

fn check_cancel(cancel: &AtomicBool) -> Result<(), LoadError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(LoadError::Cancelled);
    }
    Ok(())
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn peak_hash(angle: f32, radial: f32) -> f32 {
    let n =
        angle.to_bits().wrapping_mul(1_597_334_677) ^ radial.to_bits().wrapping_mul(3_812_015_801);
    (n >> 8) as f32 / 16_777_216.0 * 2.0 - 1.0
}

fn lerp_rgb(a: [f32; 3], b: [f32; 3], t: f32) -> [f32; 4] {
    let t = t.clamp(0.0, 1.0);
    [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
        1.0,
    ]
}

fn push_flat_triangle(mesh: &mut MeshData, a: [f32; 3], b: [f32; 3], c: [f32; 3], color: [f32; 4]) {
    let normal = vec3_normalize(vec3_cross(vec3_sub(b, a), vec3_sub(c, a)), [0.0, 1.0, 0.0]);
    for p in [a, b, c] {
        mesh.positions.push(p);
        mesh.normals.push(normal);
        mesh.colors.push(color);
    }
}

fn course_center_xz(course: &Course) -> (f32, f32) {
    const SAMPLES: i32 = 12;
    let mut sx = 0.0_f32;
    let mut sz = 0.0_f32;
    for index in 0..SAMPLES {
        let distance = course.length_m() * f64::from(index) / f64::from(SAMPLES);
        let at = course.position_at(distance);
        sx += at[0];
        sz += at[2];
    }
    (sx / SAMPLES as f32, sz / SAMPLES as f32)
}

fn course_bounding_radius(course: &Course, center_x: f32, center_z: f32) -> f32 {
    let mut radius = 420.0_f32;
    let mut distance = 0.0_f64;
    while distance < course.length_m() {
        let at = course.position_at(distance);
        let dx = at[0] - center_x;
        let dz = at[2] - center_z;
        radius = radius.max((dx * dx + dz * dz).sqrt());
        distance += 80.0;
    }
    radius
}

const ALPINE_HORIZON_PEAKS: i32 = 10;
const ALPINE_HORIZON_INNER_PAD_M: f32 = 520.0;
const ALPINE_HORIZON_OUTER_PAD_M: f32 = 2_250.0;

fn wrap_angle_delta(angle: f32, target: f32) -> f32 {
    let mut delta = angle - target;
    while delta > std::f32::consts::PI {
        delta -= std::f32::consts::TAU;
    }
    while delta < -std::f32::consts::PI {
        delta += std::f32::consts::TAU;
    }
    delta
}

fn alpine_peak_angle(index: i32) -> f32 {
    index as f32 / ALPINE_HORIZON_PEAKS as f32 * std::f32::consts::TAU
        + peak_hash(index as f32, 0.7) * 0.38
}

fn alpine_horizon_radius(bound_r: f32, angle: f32, radial: f32) -> f32 {
    let inner_r = bound_r + ALPINE_HORIZON_INNER_PAD_M;
    let outer_r = bound_r + ALPINE_HORIZON_OUTER_PAD_M;
    let shoulder = (angle * 3.0).sin() * 0.16 + (angle * 5.0).cos() * 0.07;
    let noise = peak_hash(angle, radial) * 0.08;
    let ring_bulge = (1.0 + shoulder * 0.24 + noise * 0.1).max(0.75);
    inner_r + (outer_r - inner_r) * radial * ring_bulge
}

fn alpine_mount_penguin_angle(course: &Course, center_x: f32, center_z: f32, bound_r: f32) -> f32 {
    if let Some(bearing) = course.horizon_bearing_rad() {
        return bearing;
    }
    let start = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(0.001);
    let tx = tangent[0] / tlen;
    let tz = tangent[2] / tlen;
    // Intersect the Km 0 forward sightline ray with Mount Penguin's target
    // horizon ring so Mount Penguin towers dead-center at the end of the
    // village straight without snapping off-axis onto a procedural peak.
    let target_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + 240.15 * 4.4;
    let ox = start[0] - center_x;
    let oz = start[2] - center_z;
    let b = ox * tx + oz * tz;
    let c = ox * ox + oz * oz - target_r * target_r;
    let disc = (b * b - c).max(0.0);
    let hit_t = (-b + disc.sqrt()).max(1.0);
    let hit_x = start[0] + tx * hit_t;
    let hit_z = start[2] + tz * hit_t;
    (hit_z - center_z).atan2(hit_x - center_x)
}

fn alpine_peak_envelope(angle: f32, radial: f32, mount_angle: Option<f32>) -> f32 {
    let mut ridge = 0.0_f32;
    for index in 0..ALPINE_HORIZON_PEAKS {
        let peak_angle = alpine_peak_angle(index);
        let peak_top = 560.0 + peak_hash(index as f32, 1.9) * 210.0;
        let shoulder = 0.24 + peak_hash(index as f32, 2.6) * 0.28;
        let delta = wrap_angle_delta(angle, peak_angle);
        let ang = delta.abs() / shoulder;
        // Sharp concave pyramidal arête profile instead of smooth parabolic tents.
        let spike = (1.0 - ang).clamp(0.0, 1.0).powf(1.55);
        ridge = ridge.max(peak_top * spike);
    }
    // Multi-frequency ridged crease folds and radial spurs for cleaved alpine facets.
    let arete_a = (1.0 - (angle * 9.0 + radial * 3.6 + 0.4).sin().abs()).powf(1.65);
    let arete_b = (1.0 - (angle * 19.0 - radial * 5.1 + 1.7).sin().abs()).powf(1.85);
    let arete_c = (1.0 - (angle * 31.0 + radial * 2.5 - 0.9).sin().abs()).powf(2.0);
    let crease = arete_a * 0.54 + arete_b * 0.30 + arete_c * 0.16;
    let continuous_base = 210.0 + 170.0 * crease;
    let shaped = ridge.max(continuous_base) * (0.72 + 0.42 * crease);
    let rim = smoothstep(0.0, 0.38, radial) * (1.0 - smoothstep(0.78, 1.0, radial));
    let mut height = shaped * rim;

    // Dip the procedural horizon ridge into a low alpine saddle cradle
    // (~165..235 m) within `±0.22 rad` of Mount Penguin so his chiseled-granite
    // face, eye, and beak tower unobstructed in the Km 0 sightline while
    // flanking alpine peaks rise tall on his left and right.
    if let Some(target) = mount_angle {
        let delta = wrap_angle_delta(angle, target).abs();
        let cradle = smoothstep(0.36, 0.22, delta);
        let saddle_rim = smoothstep(0.0, 0.34, radial) * (1.0 - smoothstep(0.76, 1.0, radial));
        let saddle_h = (165.0 + 70.0 * crease) * saddle_rim;
        let dipped = height.min(saddle_h);
        height = height + (dipped - height) * cradle;
    }
    height
}

fn alpine_horizon_color(height_above_ground: f32, flatness: f32) -> [f32; 4] {
    let steepness = (1.0 - flatness.clamp(0.0, 1.0)).clamp(0.0, 1.0);
    let slate_dark = [0.27, 0.32, 0.39];
    let granite_mid = [0.43, 0.47, 0.53];
    let foothill_pine = [0.24, 0.33, 0.31];
    let rock = lerp_rgb(granite_mid, slate_dark, smoothstep(0.18, 0.62, steepness));
    let rock_rgb = [rock[0], rock[1], rock[2]];
    let base_blend = smoothstep(60.0, 240.0, height_above_ground);
    let grounded = lerp_rgb(foothill_pine, rock_rgb, base_blend);
    let grounded_rgb = [grounded[0], grounded[1], grounded[2]];
    let snow_alt = smoothstep(290.0, 620.0, height_above_ground);
    let snow_slope = smoothstep(0.46, 0.82, flatness);
    let snow = (snow_alt * snow_slope).clamp(0.0, 1.0);
    lerp_rgb(grounded_rgb, [0.89, 0.93, 0.97], snow)
}

/// Distant backdrop mesh: mesa, amphitheatre, or the ridge fallthrough.
#[must_use]
pub fn build_horizon_mesh(course: &Course, field: &Field, theme: &Theme) -> MeshData {
    let mesa = theme.horizon.kind == "mesa_volcano";
    let amphitheatre = theme.horizon.kind == "amphitheatre";
    let (center_x, center_z) = if amphitheatre {
        course_center_xz(course)
    } else if course.horizon_bearing_rad().is_some() {
        horizon_anchor(course, theme, 4_000.0)
    } else {
        horizon_in_view(course)
    };
    let bound_r = if amphitheatre {
        course_bounding_radius(course, center_x, center_z)
    } else {
        0.0
    };
    let mount_angle =
        amphitheatre.then(|| alpine_mount_penguin_angle(course, center_x, center_z, bound_r));
    let peak_h = if mesa { 620.0 } else { 1_650.0 };
    let base_r = if mesa { 1_600.0 } else { 720.0 };
    let rings = if amphitheatre { 24_i32 } else { 26_i32 };
    let sectors = if amphitheatre { 128_i32 } else { 40_i32 };
    let mut grid: Vec<[f32; 3]> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    let mut above_ground: Vec<f32> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let shoulder = (angle * 3.0).sin() * 0.16 + (angle * 5.0).cos() * 0.07;
            let noise = peak_hash(angle, radial) * 0.08;
            let (r, h) = if mesa {
                let drop = smoothstep(0.64, 0.90, radial);
                (
                    base_r * radial * (1.0 + shoulder * 0.08),
                    peak_h * (1.0 - drop),
                )
            } else if amphitheatre {
                // Strictly exterior annular ring: zero triangles ever overlap the course.
                (
                    alpine_horizon_radius(bound_r, angle, radial),
                    alpine_peak_envelope(angle, radial, mount_angle),
                )
            } else {
                let cone = (1.0 - radial).powf(1.28);
                (
                    base_r * radial.powf(0.82) * (1.0 + shoulder * (0.35 + radial)),
                    peak_h * cone * (1.0 + noise + shoulder * 0.12 * radial),
                )
            };
            let x = center_x + angle.cos() * r;
            let z = center_z + angle.sin() * r;
            let ground = field.height(x, z);
            let y = if amphitheatre {
                let seam_drop = -28.0 * (1.0 - smoothstep(0.0, 0.14, radial));
                ground + h + seam_drop
            } else {
                let skirt = smoothstep(0.82, 1.0, radial);
                (ground + h * (1.0 - skirt)).max(ground)
            };
            grid.push([x, y, z]);
            above_ground.push(y - ground);
        }
    }
    let cols = sectors + 1;
    let mut mesh = MeshData::default();
    for ir in 0..rings {
        for ia in 0..sectors {
            let i00 = (ir * cols + ia) as usize;
            let i10 = i00 + 1;
            let i01 = i00 + cols as usize;
            let i11 = i01 + 1;
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                let pa = grid[a];
                let pb = grid[b];
                let pc = grid[c];
                let color = if mesa {
                    let height = above_ground[i00];
                    let band = ((height / peak_h) * 6.0).floor() as i32;
                    if band % 2 == 0 {
                        [0.40, 0.28, 0.18, 1.0]
                    } else {
                        [0.62, 0.45, 0.28, 1.0]
                    }
                } else if amphitheatre {
                    let tri_height = (above_ground[a] + above_ground[b] + above_ground[c]) / 3.0;
                    let normal = vec3_normalize(
                        vec3_cross(vec3_sub(pb, pa), vec3_sub(pc, pa)),
                        [0.0, 1.0, 0.0],
                    );
                    alpine_horizon_color(tri_height, normal[1].abs())
                } else {
                    let height = above_ground[i00];
                    let snow = smoothstep(peak_h * 0.58, peak_h * 0.78, height);
                    lerp_rgb([0.40, 0.36, 0.32], [0.94, 0.96, 0.98], snow)
                };
                push_flat_triangle(&mut mesh, pa, pb, pc, color);
            }
        }
    }
    mesh
}

/// Depth of `pp_mount_penguin`'s buried concave bedrock apron below local `Y = 0`, metres.
const MOUNT_PENGUIN_APRON_DEPTH_M: f32 = 100.0;
/// Minimum depth the scaled bedrock apron stays buried below `field.height(px, pz)`, metres.
const MOUNT_PENGUIN_BURY_MARGIN_M: f32 = 40.0;

#[must_use]
pub fn plan_mount_penguin(
    course: &Course,
    field: &Field,
    theme: &Theme,
) -> Option<PreparedMountPenguin> {
    if theme.horizon.hero_id.is_empty() {
        return None;
    }
    let hero_id = theme.horizon.hero_id.clone();
    Some(if hero_id == "pp_mount_penguin" {
        plan_mount_penguin_placement(course, field, theme, hero_id)
    } else {
        plan_catalog_horizon_hero(course, field, theme, hero_id)
    })
}

/// Seat Pass 2 Mount Penguin (`aabb_min_m = [-326.8, -100.0, -240.15]`, …) on the
/// dipped horizon saddle. Other catalogue heroes use [`plan_catalog_horizon_hero`].
fn plan_mount_penguin_placement(
    course: &Course,
    field: &Field,
    theme: &Theme,
    hero_id: String,
) -> PreparedMountPenguin {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let start = course.position_at(0.0);
    let best_angle = alpine_mount_penguin_angle(course, center_x, center_z, bound_r);

    // `scale = 4.2..4.6` so the front apron stays outside the inner horizon rim,
    // the `-100 m * scale` apron embeds >= 40 m below ground, and the crown reads at Km 0.
    let hero_scale = theme.horizon.hero_scale;
    let scale = (hero_scale + peak_hash(best_angle, bound_r) * 0.2)
        .clamp(hero_scale - 0.2, hero_scale + 0.2);
    let radial = 0.56_f32;
    let min_rim_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + 240.15 * scale;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial).max(min_rim_r);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M);
    // Local `-Z` aims toward the Km 0 / course-center midpoint for the penguin portrait.
    let face_x = start[0] * 0.5 + center_x * 0.5 - px;
    let face_z = start[2] * 0.5 + center_z * 0.5 - pz;
    let yaw = (-face_x).atan2(-face_z);
    PreparedMountPenguin {
        hero_id,
        position: [px, py, pz],
        yaw,
        scale,
        massifs: Vec::new(),
    }
}

/// Generic catalogue hero on the amphitheatre rim (`theme.horizon.bearing_rad`).
fn plan_catalog_horizon_hero(
    course: &Course,
    field: &Field,
    theme: &Theme,
    hero_id: String,
) -> PreparedMountPenguin {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let best_angle = course
        .horizon_bearing_rad()
        .unwrap_or(theme.horizon.bearing_rad);
    let hero_scale = theme.horizon.hero_scale;
    let scale = (hero_scale + peak_hash(best_angle, bound_r) * 0.2)
        .clamp(hero_scale - 0.2, hero_scale + 0.2);
    let radial = 0.56_f32;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M);
    let face_x = center_x - px;
    let face_z = center_z - pz;
    let yaw = (-face_x).atan2(-face_z);
    PreparedMountPenguin {
        hero_id,
        position: [px, py, pz],
        yaw,
        scale,
        massifs: Vec::new(),
    }
}

#[must_use]
pub fn plan_horizon_catalog(
    course: &Course,
    field: &Field,
    theme: &Theme,
) -> Option<PreparedMountPenguin> {
    let hero = plan_mount_penguin(course, field, theme);
    let massifs = plan_alpine_massifs(course, field, theme, hero.as_ref());
    match (hero, massifs.is_empty()) {
        (None, true) => None,
        (Some(mut mount), _) => {
            mount.massifs = massifs;
            Some(mount)
        }
        (None, false) => Some(PreparedMountPenguin {
            hero_id: String::new(),
            position: [0.0; 3],
            yaw: 0.0,
            scale: 1.0,
            massifs,
        }),
    }
}

const HORIZON_HERO_CLEAR_RAD: f32 = 0.24;

/// Plan two overlapping exterior depth rings of sculpted Blender alpine massifs
/// (`pp_massif_*`) framing `pp_mount_penguin` without ever encroaching inside
/// `bound_r + 480 m`.
#[must_use]
pub fn plan_alpine_massifs(
    course: &Course,
    field: &Field,
    theme: &Theme,
    mount_penguin: Option<&PreparedMountPenguin>,
) -> Vec<PreparedMassif> {
    if theme.horizon.massif_ids.is_empty()
        || (theme.horizon.inner_ring == 0 && theme.horizon.outer_ring == 0)
    {
        return Vec::new();
    }
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let mount_bearing =
        mount_penguin.map(|m| (m.position[2] - center_z).atan2(m.position[0] - center_x));
    let base_bearing = mount_bearing.unwrap_or(0.0);
    let massif_ids = &theme.horizon.massif_ids;
    let inner_ring = theme.horizon.inner_ring as usize;
    let outer_ring = theme.horizon.outer_ring as usize;

    let mut massifs = Vec::with_capacity(inner_ring + outer_ring);
    let mut push_massif = |prop_id: String, angle: f32, r: f32, scale: f32, yaw_salt: f32| {
        let x = center_x + angle.cos() * r;
        let z = center_z + angle.sin() * r;
        let ground = field.height(x, z);
        // Hero front faces of `pp_massif_*` point along local `-Z`; aim broadly inward.
        let face_x = center_x - x;
        let face_z = center_z - z;
        let inward_yaw = (-face_x).atan2(-face_z);
        let yaw = inward_yaw + peak_hash(yaw_salt, angle) * 0.42;
        massifs.push(PreparedMassif {
            prop_id,
            position: [x, ground, z],
            yaw,
            scale,
        });
    };

    // Inner/mid foothill & wall ring (r = bound_r + 680..1,150 m, scale 1.35..2.12).
    // Two lower cathedral flanking peaks frame Mount Penguin on either side while leaving
    // `±0.24 rad` strictly clear around its bearing.
    let flank_left_id = massif_ids
        .iter()
        .find(|id| id.as_str() == "pp_massif_horn")
        .cloned()
        .or_else(|| massif_ids.first().cloned());
    let flank_right_id = massif_ids
        .iter()
        .find(|id| id.as_str() == "pp_massif_ridge")
        .cloned()
        .or_else(|| {
            massif_ids
                .get(1)
                .cloned()
                .or_else(|| massif_ids.first().cloned())
        });
    let flank_left = base_bearing - 0.38;
    let flank_right = base_bearing + 0.38;
    if inner_ring >= 1
        && let Some(prop_id) = flank_left_id
    {
        push_massif(prop_id, flank_left, bound_r + 960.0, 1.48, 11.3);
    }
    if inner_ring >= 2
        && let Some(prop_id) = flank_right_id
    {
        push_massif(prop_id, flank_right, bound_r + 1_020.0, 1.56, 13.7);
    }

    let inner_arc_count = inner_ring.saturating_sub(2);
    let arc_start = base_bearing + 0.88;
    let arc_span = std::f32::consts::TAU - 1.76;
    for index in 0..inner_arc_count {
        let frac = (index as f32 + 0.5) / inner_arc_count as f32;
        let jitter = peak_hash(index as f32 + 1.0, 3.7) * 0.11;
        let angle = arc_start + frac * arc_span + jitter;
        if let Some(mb) = mount_bearing
            && wrap_angle_delta(angle, mb).abs() < HORIZON_HERO_CLEAR_RAD
        {
            continue;
        }
        let scale_t = (peak_hash(index as f32 + 1.0, 4.3) * 0.5 + 0.5).clamp(0.0, 1.0);
        let scale = 1.38 + scale_t * 0.74;
        let r = (bound_r + 740.0 + scale_t * 380.0 + peak_hash(index as f32 + 1.0, 5.1) * 35.0)
            .clamp(bound_r + 680.0, bound_r + 1_150.0);
        let prop_id = massif_ids[index % massif_ids.len()].clone();
        push_massif(prop_id, angle, r, scale, 21.0 + index as f32);
    }

    // Outer high alpine spire ring (r = bound_r + 1,450..2,350 m, scale 2.15..3.15).
    // Half-sector stagger from `base_bearing` frames Mount Penguin's silhouette against open sky
    // while rising dramatically in the saddles between inner-ring walls and cirques with clean
    // sky headroom across 1280x800 framing.
    if outer_ring > 0 {
        let outer_step = std::f32::consts::TAU / outer_ring as f32;
        for index in 0..outer_ring {
            let jitter = peak_hash(index as f32 + 20.0, 6.7) * 0.05;
            let angle = base_bearing + (index as f32 + 0.5) * outer_step + jitter;
            if let Some(mb) = mount_bearing
                && wrap_angle_delta(angle, mb).abs() < HORIZON_HERO_CLEAR_RAD
            {
                continue;
            }
            let scale_t = (peak_hash(index as f32 + 20.0, 7.1) * 0.5 + 0.5).clamp(0.0, 1.0);
            let scale = 2.15 + scale_t * 1.00;
            let r =
                (bound_r + 1_620.0 + scale_t * 680.0 + peak_hash(index as f32 + 20.0, 8.3) * 55.0)
                    .clamp(bound_r + 1_450.0, bound_r + 2_350.0);
            let prop_id = massif_ids[index % massif_ids.len()].clone();
            push_massif(prop_id, angle, r, scale, 41.0 + index as f32);
        }
    }

    massifs
}

#[must_use]
pub fn build_volcano_mesh(course: &Course, field: &Field) -> (MeshData, [f32; 3]) {
    let at = course.position_at(40.0);
    let tangent = course.tangent_at(40.0);
    let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(0.001);
    let tx = tangent[0] / tlen;
    let tz = tangent[2] / tlen;
    let rx = -tz;
    let rz = tx;
    let range = 4_600.0;
    let x0 = at[0] + tx * range + rx * 700.0;
    let z0 = at[2] + tz * range + rz * 700.0;
    let peak_h = 980.0;
    let base_r = 780.0;
    let rings = 22_i32;
    let sectors = 32_i32;
    let mut grid = Vec::new();
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let crater = if radial < 0.14 {
                (1.0 - radial / 0.14) * 0.16
            } else {
                0.0
            };
            let cone = (1.0 - radial).powf(1.15);
            let r = base_r * radial.powf(0.9);
            let h = peak_h * (cone - crater).max(0.0);
            let x = x0 + angle.cos() * r;
            let z = z0 + angle.sin() * r;
            let ground = field.height(x, z);
            let skirt = smoothstep(0.84, 1.0, radial);
            grid.push([x, ground + h * (1.0 - skirt), z]);
        }
    }
    let cols = sectors + 1;
    let mut mesh = MeshData::default();
    for ir in 0..rings {
        for ia in 0..sectors {
            let i00 = (ir * cols + ia) as usize;
            let i10 = i00 + 1;
            let i01 = i00 + cols as usize;
            let i11 = i01 + 1;
            let height = grid[i00][1] - field.height(grid[i00][0], grid[i00][2]);
            let hot = smoothstep(peak_h * 0.72, peak_h * 0.84, height);
            let color = lerp_rgb([0.22, 0.16, 0.13], [0.45, 0.22, 0.12], hot);
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                push_flat_triangle(&mut mesh, grid[a], grid[b], grid[c], color);
            }
        }
    }
    let ground = field.height(x0, z0);
    let origin = [x0, ground + peak_h * 0.82, z0];
    (mesh, origin)
}

#[must_use]
pub fn build_volcano_plume_mesh() -> MeshData {
    let width = 80.0;
    let tall = 420.0;
    let mut mesh = MeshData::default();
    for (a, b, c, uv_a, uv_b, uv_c) in [
        (
            [-width, 0.0, 0.0],
            [width, tall, 40.0],
            [width, 0.0, 0.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [1.0, 1.0],
        ),
        (
            [-width, 0.0, 0.0],
            [-width, tall, 40.0],
            [width, tall, 40.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [1.0, 1.0],
        ),
    ] {
        let normal = vec3_normalize(vec3_cross(vec3_sub(b, a), vec3_sub(c, a)), [0.0, 1.0, 0.0]);
        for (p, uv) in [(a, uv_a), (b, uv_b), (c, uv_c)] {
            mesh.positions.push(p);
            mesh.normals.push(normal);
            mesh.uvs.push(uv);
        }
    }
    mesh
}

fn samples_gap(left: &CenterPoint, right: &CenterPoint) -> bool {
    vec3_len(vec3_sub(left.position, right.position)) > SAMPLE_GAP_M
}

const CROSSING_TUCK_M: f64 = 0.28;
const CROSSING_TUCK_DROP_M: f32 = -0.025;
const CROSSING_BOUNDARY_EPS_M: f64 = 0.02;

fn crossing_containing(distance_m: f64, spans: &[(f64, f64)]) -> Option<(f64, f64)> {
    spans
        .iter()
        .copied()
        .find(|&(start, end)| distance_m > start && distance_m < end)
}

fn crossing_between(from_m: f64, to_m: f64, spans: &[(f64, f64)]) -> Option<(f64, f64)> {
    spans
        .iter()
        .copied()
        .filter(|&(start, end)| from_m <= start && to_m >= end)
        .min_by(|a, b| a.0.total_cmp(&b.0))
}

fn center_point_at(course: &Course, distance_m: f64, y_offset_m: f32) -> CenterPoint {
    let position = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    CenterPoint {
        distance_m,
        position: [position[0], position[1] + 0.08 + y_offset_m, position[2]],
        tangent,
    }
}

fn flush_road_run(
    runs: &mut Vec<PreparedRoadRun>,
    run_points: &mut Vec<CenterPoint>,
    run_kind: RoadRunKind,
    road_index: &mut usize,
    course: &Course,
) {
    if run_points.len() >= 2 {
        let bank_course = if matches!(run_kind, RoadRunKind::Asphalt) {
            Some(course)
        } else {
            None
        };
        runs.push(PreparedRoadRun {
            kind: run_kind,
            mesh: build_road_ribbon_data(run_points, RIBBON_WIDTH_M, bank_course),
            index: *road_index,
            is_branch: false,
        });
        *road_index += 1;
    }
    run_points.clear();
}

fn append_crossing_entry_cap(course: &Course, run_points: &mut Vec<CenterPoint>, span: (f64, f64)) {
    let Some(last) = run_points.last() else {
        return;
    };
    let (span_start, span_end) = span;
    let tuck = CROSSING_TUCK_M.min((span_end - span_start) * 0.25);
    if (span_start - last.distance_m).abs() <= CROSSING_BOUNDARY_EPS_M {
        *run_points.last_mut().expect("non-empty run") = center_point_at(course, span_start, 0.0);
    } else if last.distance_m < span_start {
        run_points.push(center_point_at(course, span_start, 0.0));
    }
    if tuck > 1.0e-4 {
        run_points.push(center_point_at(
            course,
            span_start + tuck,
            CROSSING_TUCK_DROP_M,
        ));
    }
}

fn start_after_crossing(
    course: &Course,
    run_points: &mut Vec<CenterPoint>,
    span: (f64, f64),
    sample: CenterPoint,
) {
    let (span_start, span_end) = span;
    let tuck = CROSSING_TUCK_M.min((span_end - span_start) * 0.25);
    if tuck > 1.0e-4 {
        run_points.push(center_point_at(
            course,
            span_end - tuck,
            CROSSING_TUCK_DROP_M,
        ));
    }
    let flush = center_point_at(course, span_end, 0.0);
    run_points.push(flush);
    if (sample.distance_m - span_end).abs() > CROSSING_BOUNDARY_EPS_M
        && !samples_gap(&flush, &sample)
    {
        run_points.push(sample);
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum TrailBed {
    Gravel,
    Dirt,
    Plank,
}

fn trail_bed(course: &Course, distance_m: f64) -> TrailBed {
    match course.surface_at(distance_m) {
        Some(RoadSurface::Gravel) => TrailBed::Gravel,
        Some(RoadSurface::OffRoad) => TrailBed::Dirt,
        Some(_) => TrailBed::Plank,
        None => TrailBed::Dirt,
    }
}

fn trail_bed_kind(bed: TrailBed) -> RoadRunKind {
    match bed {
        TrailBed::Gravel => RoadRunKind::TrailGravel,
        TrailBed::Dirt => RoadRunKind::TrailDirt,
        TrailBed::Plank => RoadRunKind::TrailPlank,
    }
}

pub fn road_surface_kind(course: &Course, distance_m: f64) -> RoadRunKind {
    match course.surface_at(distance_m) {
        Some(RoadSurface::CobblestonesHard) | Some(RoadSurface::CobblestonesSoft) => {
            RoadRunKind::Cobble
        }
        Some(RoadSurface::BrickRoad) => RoadRunKind::Brick,
        Some(RoadSurface::Gravel) => RoadRunKind::RoadGravel,
        Some(RoadSurface::OffRoad) => RoadRunKind::RoadDirt,
        _ => RoadRunKind::Asphalt,
    }
}

pub fn plan_road_runs(
    course: &Course,
    samples: &[CenterPoint],
    crossing_spans: &[(f64, f64)],
) -> Vec<PreparedRoadRun> {
    if samples.len() < 2 {
        return Vec::new();
    }
    let mut runs = Vec::new();
    if course.is_trail() {
        let mut run_start = 0usize;
        let mut run_bed = trail_bed(course, samples[0].distance_m);
        let mut trail_index = 1usize;
        for index in 1..samples.len() {
            let gap = samples_gap(&samples[index - 1], &samples[index]);
            let bed = trail_bed(course, samples[index].distance_m);
            if gap || bed != run_bed {
                let end = if gap { index } else { index + 1 };
                if end - run_start >= 2 {
                    let slice = &samples[run_start..end];
                    runs.push(PreparedRoadRun {
                        kind: trail_bed_kind(run_bed),
                        mesh: build_trail_ribbon_data(slice, TRAIL_WIDTH_M),
                        index: trail_index,
                        is_branch: false,
                    });
                    trail_index += 1;
                }
                run_start = index;
                run_bed = bed;
            }
        }
        if samples.len() - run_start >= 2 {
            let slice = &samples[run_start..];
            runs.push(PreparedRoadRun {
                kind: trail_bed_kind(run_bed),
                mesh: build_trail_ribbon_data(slice, TRAIL_WIDTH_M),
                index: trail_index,
                is_branch: false,
            });
        }
        return runs;
    }
    let mut run_points: Vec<CenterPoint> = Vec::new();
    let mut run_kind = RoadRunKind::Asphalt;
    let mut road_index = 1usize;
    let mut active_crossing: Option<(f64, f64)> = None;
    for &sample in samples {
        if let Some(span) = crossing_containing(sample.distance_m, crossing_spans) {
            if !run_points.is_empty() {
                append_crossing_entry_cap(course, &mut run_points, span);
                flush_road_run(
                    &mut runs,
                    &mut run_points,
                    run_kind,
                    &mut road_index,
                    course,
                );
            }
            active_crossing = Some(span);
            continue;
        }
        if active_crossing.is_none()
            && let Some(last) = run_points.last()
            && let Some(span) = crossing_between(last.distance_m, sample.distance_m, crossing_spans)
        {
            append_crossing_entry_cap(course, &mut run_points, span);
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            active_crossing = Some(span);
        }
        if let Some(span) = active_crossing.take() {
            run_kind = road_surface_kind(course, sample.distance_m);
            start_after_crossing(course, &mut run_points, span, sample);
            continue;
        }
        if let Some(last) = run_points.last()
            && samples_gap(last, &sample)
        {
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            run_points.push(sample);
            run_kind = road_surface_kind(course, sample.distance_m);
            continue;
        }
        let kind = road_surface_kind(course, sample.distance_m);
        if run_points.is_empty() {
            run_points.push(sample);
            run_kind = kind;
        } else if kind != run_kind {
            run_points.push(sample);
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            run_points.push(sample);
            run_kind = kind;
        } else {
            run_points.push(sample);
        }
    }
    flush_road_run(
        &mut runs,
        &mut run_points,
        run_kind,
        &mut road_index,
        course,
    );
    runs
}

fn branch_road_run_kind(surface: RoadSurface) -> RoadRunKind {
    match surface {
        RoadSurface::CobblestonesHard | RoadSurface::CobblestonesSoft => RoadRunKind::Cobble,
        RoadSurface::BrickRoad => RoadRunKind::Brick,
        RoadSurface::Gravel => RoadRunKind::RoadGravel,
        RoadSurface::OffRoad => RoadRunKind::RoadDirt,
        RoadSurface::WoodenBoards => RoadRunKind::TrailPlank,
        RoadSurface::Smooth
        | RoadSurface::ConcretePlates
        | RoadSurface::CattleGrid
        | RoadSurface::Ice => RoadRunKind::Asphalt,
    }
}

/// Build flared spur ribbon runs for every fake connecting branch road on `field`.
#[must_use]
pub fn plan_branch_road_runs(
    field: &Field,
    course: Option<&Course>,
    start_index: usize,
) -> Vec<PreparedRoadRun> {
    let mut runs = Vec::new();
    let mut index = start_index.max(1);
    for polyline in field.branch_roads() {
        let mesh = build_branch_road_ribbon_data(polyline, field, course);
        if mesh.positions.len() < 3 {
            continue;
        }
        runs.push(PreparedRoadRun {
            kind: branch_road_run_kind(polyline.branch.surface),
            mesh,
            index,
            is_branch: true,
        });
        index += 1;
    }
    runs
}

const RIVER_RIBBON_SAMPLE_M: f32 = 3.0;
const RIVER_BANK_TUCK_M: f32 = 1.5;

fn catmull_rom_scalar(p0: f32, p1: f32, p2: f32, p3: f32, t: f32) -> f32 {
    let t2 = t * t;
    let t3 = t2 * t;
    0.5 * ((2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
}

fn catmull_rom_river(
    p0: RiverPoint,
    p1: RiverPoint,
    p2: RiverPoint,
    p3: RiverPoint,
    t: f32,
) -> [f32; 3] {
    [
        catmull_rom_scalar(p0.x, p1.x, p2.x, p3.x, t),
        catmull_rom_scalar(p0.water_y, p1.water_y, p2.water_y, p3.water_y, t),
        catmull_rom_scalar(p0.z, p1.z, p2.z, p3.z, t),
    ]
}

fn resample_river_centerline(points: &[RiverPoint]) -> Vec<[f32; 3]> {
    let count = points.len();
    if count < 2 {
        return Vec::new();
    }
    let mut samples = Vec::new();
    for seg in 0..(count - 1) {
        let p0 = points[seg.saturating_sub(1)];
        let p1 = points[seg];
        let p2 = points[seg + 1];
        let p3 = points[(seg + 2).min(count - 1)];
        let dx = p2.x - p1.x;
        let dz = p2.z - p1.z;
        let seg_len = (dx * dx + dz * dz).sqrt();
        let steps = ((seg_len / RIVER_RIBBON_SAMPLE_M).ceil() as u32).max(1);
        let last_seg = seg + 1 == count - 1;
        let end = if last_seg {
            steps
        } else {
            steps.saturating_sub(1)
        };
        for step in 0..=end {
            let t = step as f32 / steps as f32;
            samples.push(catmull_rom_river(p0, p1, p2, p3, t));
        }
    }
    samples
}

fn build_river_ribbon_mesh(id: &str, width_m: f32, centerline: &[[f32; 3]]) -> PreparedRiver {
    let half_w = width_m * 0.5 + RIVER_BANK_TUCK_M;
    let mut mesh = MeshData::default();
    if centerline.len() < 2 {
        return PreparedRiver {
            id: id.to_owned(),
            mesh,
        };
    }
    let mut chain_m = 0.0_f32;
    for index in 0..centerline.len() {
        let pos = centerline[index];
        let (tan_x, tan_z) = if index == 0 {
            let next = centerline[index + 1];
            let dx = next[0] - pos[0];
            let dz = next[2] - pos[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        } else if index + 1 == centerline.len() {
            let prev = centerline[index - 1];
            let dx = pos[0] - prev[0];
            let dz = pos[2] - prev[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        } else {
            let prev = centerline[index - 1];
            let next = centerline[index + 1];
            let dx = next[0] - prev[0];
            let dz = next[2] - prev[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        };
        if index > 0 {
            let prev = centerline[index - 1];
            let dx = pos[0] - prev[0];
            let dy = pos[1] - prev[1];
            let dz = pos[2] - prev[2];
            chain_m += (dx * dx + dy * dy + dz * dz).sqrt();
        }
        let left_x = -tan_z;
        let left_z = tan_x;
        let y = pos[1];
        let base = mesh.positions.len() as i32;
        mesh.positions
            .push([pos[0] - left_x * half_w, y, pos[2] - left_z * half_w]);
        mesh.positions
            .push([pos[0] + left_x * half_w, y, pos[2] + left_z * half_w]);
        mesh.normals.push([0.0, 1.0, 0.0]);
        mesh.normals.push([0.0, 1.0, 0.0]);
        mesh.uvs.push([0.0, chain_m]);
        mesh.uvs.push([1.0, chain_m]);
        mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
        mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
        mesh.tangents
            .extend_from_slice(&[1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0]);
        if index > 0 {
            mesh.indices
                .extend_from_slice(&[base - 2, base, base - 1, base - 1, base, base + 1]);
        }
    }
    PreparedRiver {
        id: id.to_owned(),
        mesh,
    }
}

/// Horizontal padding beyond the union of course and river bounds for a flat water table, metres.
const WATER_TABLE_PAD_M: f32 = 180.0;
/// Target grid cell size for subdividing a flat valley water-table plane, metres.
const WATER_TABLE_CELL_M: f32 = 24.0;

fn build_water_table_mesh(course: &Course, water_y: f32) -> Option<PreparedRiver> {
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    let mut flow_dir: Option<(f32, f32)> = None;

    let length = course.length_m();
    if length > 0.0 {
        let mut d = 0.0_f64;
        while d < length {
            let at = course.position_at(d);
            min_x = min_x.min(at[0]);
            max_x = max_x.max(at[0]);
            min_z = min_z.min(at[2]);
            max_z = max_z.max(at[2]);
            d += 8.0;
        }
        let end = course.position_at(length);
        min_x = min_x.min(end[0]);
        max_x = max_x.max(end[0]);
        min_z = min_z.min(end[2]);
        max_z = max_z.max(end[2]);
    }

    for river in course.rivers() {
        if river.points.len() >= 2 && flow_dir.is_none() {
            let first = river.points[0];
            let last = river.points[river.points.len() - 1];
            let dx = last.x - first.x;
            let dz = last.z - first.z;
            let len = dx.hypot(dz);
            if len > 1.0e-3 {
                flow_dir = Some((dx / len, dz / len));
            }
        }
        for pt in &river.points {
            min_x = min_x.min(pt.x);
            max_x = max_x.max(pt.x);
            min_z = min_z.min(pt.z);
            max_z = max_z.max(pt.z);
        }
    }
    if !min_x.is_finite() || !max_x.is_finite() || !min_z.is_finite() || !max_z.is_finite() {
        return None;
    }

    min_x -= WATER_TABLE_PAD_M;
    max_x += WATER_TABLE_PAD_M;
    min_z -= WATER_TABLE_PAD_M;
    max_z += WATER_TABLE_PAD_M;

    let nx = ((max_x - min_x) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let nz = ((max_z - min_z) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let cols = nx + 1;
    let rows = nz + 1;
    let (flow_x, flow_z) = flow_dir.unwrap_or((0.0, 1.0));

    let mut mesh = MeshData::default();
    mesh.positions.reserve(cols * rows);
    mesh.normals.reserve(cols * rows);
    mesh.uvs.reserve(cols * rows);
    mesh.colors.reserve(cols * rows);
    mesh.tangents.reserve(cols * rows * 4);
    mesh.indices.reserve(nx * nz * 6);

    for iz in 0..rows {
        let tz = iz as f32 / nz as f32;
        let z = min_z + (max_z - min_z) * tz;
        for ix in 0..cols {
            let tx = ix as f32 / nx as f32;
            let x = min_x + (max_x - min_x) * tx;
            let along_m = x * flow_x + z * flow_z;
            mesh.positions.push([x, water_y, z]);
            mesh.normals.push([0.0, 1.0, 0.0]);
            mesh.uvs.push([0.5, along_m]);
            mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
            mesh.tangents.extend_from_slice(&[1.0, 0.0, 0.0, 1.0]);
        }
    }

    for iz in 0..nz {
        for ix in 0..nx {
            let a = (iz * cols + ix) as i32;
            let b = a + 1;
            let c = ((iz + 1) * cols + ix) as i32;
            let d = c + 1;
            mesh.indices.extend_from_slice(&[a, b, d, a, d, c]);
        }
    }

    Some(PreparedRiver {
        id: "water_table".to_owned(),
        mesh,
    })
}

/// Continuous water ribbons for authored [`Course::rivers`], or one flat
/// subdivided valley water-table plane when [`Course::water_table_y`] is set.
pub fn plan_rivers(course: &Course) -> Vec<PreparedRiver> {
    if let Some(water_y) = course.water_table_y() {
        return build_water_table_mesh(course, water_y)
            .into_iter()
            .collect();
    }
    course
        .rivers()
        .iter()
        .filter(|river| river.points.len() >= 2)
        .map(|river| {
            let centerline = resample_river_centerline(&river.points);
            build_river_ribbon_mesh(&river.id, river.width_m, &centerline)
        })
        .collect()
}

fn bridge_placement(
    crossing: &Crossing,
    span: &crate::terrain::CrossingSpan,
) -> (&'static str, f32, f32, f32) {
    match crossing.style {
        CrossingStyle::StoneArch => {
            let viaduct = is_viaduct_crossing(span.length_m, span.drop_m);
            if viaduct {
                let scale_z = (span.length_m / 44.0).clamp(0.75, 1.45);
                let scale_y = (span.drop_m / 26.0).clamp(0.75, 1.45);
                ("pp_viaduct", scale_z, scale_y, 26.0 * scale_y)
            } else {
                ("pp_bridge", 1.0, 1.0, 2.15)
            }
        }
        CrossingStyle::Viaduct => {
            let scale_z = (span.length_m / 44.0).clamp(0.75, 1.45);
            let scale_y = (span.drop_m / 26.0).clamp(0.75, 1.45);
            ("pp_viaduct", scale_z, scale_y, 26.0 * scale_y)
        }
        CrossingStyle::CoveredWood => (
            "pp_bridge_covered",
            (span.length_m / 18.0).clamp(0.75, 1.45),
            1.0,
            3.0,
        ),
        CrossingStyle::IronTruss => (
            "pp_bridge_truss",
            (span.length_m / 32.0).clamp(0.75, 1.45),
            1.0,
            4.0,
        ),
    }
}

pub fn plan_bridges(course: &Course, field: &Field) -> Vec<PreparedBridge> {
    let mut bridges = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let yaw = (-span.dir_x).atan2(-span.dir_z);
        let water = if course
            .water_table_y()
            .is_some_and(|wy| span.pos[1] - span.drop_m <= wy + 2.0)
            || crossing_over_authored_river(field, &span)
        {
            Vec::new()
        } else {
            crossing_water_pieces(&span)
                .into_iter()
                .map(|(prop_id, position, piece_yaw)| PreparedWaterPiece {
                    prop_id,
                    position,
                    yaw: piece_yaw,
                })
                .collect()
        };
        let (prop_id, scale_z, scale_y, deck_h) = bridge_placement(crossing, &span);
        let pitch = span.pitch_rad;
        let base_x = span.pos[0] + span.dir_x * deck_h * pitch.sin();
        let base_y = span.pos[1] + 0.08 - deck_h * pitch.cos();
        let base_z = span.pos[2] + span.dir_z * deck_h * pitch.sin();
        let travel_start_m = course.crossing_travel_start(crossing);
        bridges.push(PreparedBridge {
            position: [base_x, base_y, base_z],
            yaw,
            pitch,
            prop_id,
            scale_y,
            scale_z,
            water,
            travel_start_m,
            travel_end_m: travel_start_m + crossing.length_m,
        });
    }
    bridges
}

pub fn plan_arch(course: &Course) -> PreparedArch {
    let at = course.position_at(18.0);
    let tangent = course.tangent_at(18.0);
    let origin = [at[0], at[1] + 0.08, at[2]];
    let forward = [tangent[0], 0.0, tangent[2]];
    let len_sq = forward[0] * forward[0] + forward[2] * forward[2];
    let aim = if len_sq < 1.0e-6 {
        [origin[0], origin[1], origin[2] - 1.0]
    } else {
        let len = len_sq.sqrt();
        [
            origin[0] + forward[0] / len,
            origin[1],
            origin[2] + forward[2] / len,
        ]
    };
    PreparedArch { origin, aim }
}

fn landmark_spans_road(id: &str) -> bool {
    matches!(id, "arch" | "bunting" | "sandstone_arch")
}

fn furniture_lateral_sides(zone: &CourseZone) -> (bool, bool) {
    match zone.furniture {
        RoadFurniture::Guardrail | RoadFurniture::None => (false, false),
        RoadFurniture::TownLamps | RoadFurniture::QuayWall => (true, true),
        RoadFurniture::SnowPoles => match zone.enclosure {
            ZoneEnclosure::OpenLeft => (true, false),
            ZoneEnclosure::OpenRight => (false, true),
            ZoneEnclosure::Open
            | ZoneEnclosure::VillageLane
            | ZoneEnclosure::ForestTunnel
            | ZoneEnclosure::CanyonCut => match zone.cut_side {
                CutSide::Right => (true, false),
                CutSide::Left | CutSide::None | CutSide::Both => (false, true),
            },
        },
        RoadFurniture::SnowFence => match zone.cut_side {
            CutSide::Left => (true, false),
            CutSide::Right => (false, true),
            CutSide::None | CutSide::Both => match zone.enclosure {
                ZoneEnclosure::OpenLeft => (false, true),
                ZoneEnclosure::OpenRight => (true, false),
                ZoneEnclosure::Open
                | ZoneEnclosure::VillageLane
                | ZoneEnclosure::ForestTunnel
                | ZoneEnclosure::CanyonCut => (false, true),
            },
        },
        RoadFurniture::StoneWall | RoadFurniture::WoodFence | RoadFurniture::Parapet => {
            match zone.enclosure {
                ZoneEnclosure::OpenLeft => (false, true),
                ZoneEnclosure::OpenRight => (true, false),
                ZoneEnclosure::Open
                | ZoneEnclosure::VillageLane
                | ZoneEnclosure::ForestTunnel
                | ZoneEnclosure::CanyonCut => (true, true),
            }
        }
    }
}

/// Returns `true` when the authored zone at `distance_m` places a solid roadside
/// barrier (`StoneWall`, `Parapet`, `WoodFence`, `QuayWall`, or `SnowFence`) on `side`.
///
/// Reused by both [`build_guard_rails_data`] (so guardrails never double-stack in front
/// of walls or fences) and roadside fan crowds (so spectators never spawn inside walls).
#[must_use]
pub fn zone_has_barrier_on_side(course: &Course, distance_m: f64, side: LandmarkSide) -> bool {
    let Some(zone) = course.zone_at(distance_m) else {
        return false;
    };
    if !matches!(
        zone.furniture,
        RoadFurniture::StoneWall
            | RoadFurniture::Parapet
            | RoadFurniture::WoodFence
            | RoadFurniture::QuayWall
            | RoadFurniture::SnowFence
    ) {
        return false;
    }
    let (left, right) = furniture_lateral_sides(&zone);
    match side {
        LandmarkSide::Left => left,
        LandmarkSide::Right => right,
        LandmarkSide::Vista | LandmarkSide::Span => left || right,
    }
}

struct FurnitureRun {
    prop_id: &'static str,
    step_m: f64,
    lateral_m: f32,
    scale: f32,
}

fn furniture_run(furniture: RoadFurniture) -> Option<FurnitureRun> {
    match furniture {
        RoadFurniture::None | RoadFurniture::Guardrail => None,
        RoadFurniture::StoneWall => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 6.0,
            lateral_m: 4.8,
            scale: 1.0,
        }),
        RoadFurniture::WoodFence => Some(FurnitureRun {
            prop_id: "pp_fence",
            step_m: 4.0,
            lateral_m: 4.9,
            scale: 1.0,
        }),
        RoadFurniture::Parapet => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 6.0,
            lateral_m: 4.7,
            scale: 1.0,
        }),
        RoadFurniture::QuayWall => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 8.0,
            lateral_m: 5.0,
            scale: 1.0,
        }),
        RoadFurniture::TownLamps => Some(FurnitureRun {
            prop_id: "pp_street_lamp",
            step_m: 20.0,
            lateral_m: 4.3,
            scale: 1.0,
        }),
        RoadFurniture::SnowFence => Some(FurnitureRun {
            prop_id: "pp_snow_fence",
            step_m: 6.0,
            lateral_m: 7.8,
            scale: 1.0,
        }),
        RoadFurniture::SnowPoles => Some(FurnitureRun {
            prop_id: "pp_snow_pole_marker",
            step_m: 42.0,
            lateral_m: 3.95,
            scale: 0.65,
        }),
    }
}

fn inside_crossing_span(distance_m: f64, crossing_spans: &[(f64, f64)], margin_m: f64) -> bool {
    crossing_spans
        .iter()
        .any(|&(start, end)| distance_m >= start - margin_m && distance_m <= end + margin_m)
}

fn near_landmark_door(wx: f32, wz: f32, landmarks: &[PlacedLandmark]) -> bool {
    landmarks.iter().any(|site| {
        !landmark_spans_road(&site.id) && {
            let dx = wx - site.x;
            let dz = wz - site.z;
            dx * dx + dz * dz < 5.0_f32 * 5.0_f32
        }
    })
}

fn river_favors_right(field: &Field, at_x: f32, at_z: f32, right_x: f32, right_z: f32) -> bool {
    const RIVER_NEAR_M: f32 = 30.0;
    let probe = 8.0_f32;
    let dist_right = field.river_edge_distance_m(at_x + right_x * probe, at_z + right_z * probe);
    let dist_left = field.river_edge_distance_m(at_x - right_x * probe, at_z - right_z * probe);
    let near_river = match (dist_left, dist_right) {
        (Some(dl), Some(dr)) => dr.min(dl) <= RIVER_NEAR_M,
        (Some(d), None) | (None, Some(d)) => d <= RIVER_NEAR_M,
        (None, None) => false,
    };
    if !near_river && field.water_table_y().is_some() {
        let h_right = 0.5
            * (field.height(at_x + right_x * 24.0, at_z + right_z * 24.0)
                + field.height(at_x + right_x * 44.0, at_z + right_z * 44.0));
        let h_left = 0.5
            * (field.height(at_x - right_x * 24.0, at_z - right_z * 24.0)
                + field.height(at_x - right_x * 44.0, at_z - right_z * 44.0));
        return h_right <= h_left;
    }
    match (dist_left, dist_right) {
        (Some(dl), Some(dr)) => dr <= dl,
        (None, Some(_)) => true,
        (Some(_), None) => false,
        (None, None) => true,
    }
}

pub fn plan_zone_furniture(
    course: &Course,
    field: &Field,
    crossing_spans: &[(f64, f64)],
    landmarks: &[PlacedLandmark],
) -> Vec<PreparedFurniture> {
    let mut out = Vec::new();
    for zone in course.zones() {
        let Some(run) = furniture_run(zone.furniture) else {
            continue;
        };
        let (mut place_left, mut place_right) = furniture_lateral_sides(zone);
        if zone.furniture == RoadFurniture::QuayWall {
            place_left = true;
            place_right = true;
        }
        let mut distance = zone.start_m;
        let mut lamp_on_right = false;
        while distance < zone.end_m - 0.5 {
            if inside_crossing_span(distance, crossing_spans, 4.0)
                || in_gallery_road_corridor(course, distance, 4.0)
            {
                distance += run.step_m;
                continue;
            }
            let at = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            let tx = tangent[0] / horiz;
            let tz = tangent[2] / horiz;
            let right_x = -tz;
            let right_z = tx;
            let default_yaw = (-right_x).atan2(-right_z);
            let mut sides = Vec::new();
            if zone.furniture == RoadFurniture::TownLamps {
                let sign = if lamp_on_right { 1.0_f32 } else { -1.0_f32 };
                lamp_on_right = !lamp_on_right;
                sides.push(sign);
            } else if zone.furniture == RoadFurniture::QuayWall {
                let on_right = river_favors_right(field, at[0], at[2], right_x, right_z);
                sides.push(if on_right { 1.0 } else { -1.0 });
            } else {
                if place_left {
                    sides.push(-1.0);
                }
                if place_right {
                    sides.push(1.0);
                }
            }
            for side in sides {
                let landmark_side = if side < 0.0 {
                    LandmarkSide::Left
                } else {
                    LandmarkSide::Right
                };
                if !field.branch_road_clear_at_s(course, distance, landmark_side) {
                    continue;
                }
                let wx = at[0] + right_x * run.lateral_m * side;
                let wz = at[2] + right_z * run.lateral_m * side;
                if near_landmark_door(wx, wz, landmarks) {
                    continue;
                }
                let in_water = field.is_in_river(wx, wz, 0.2);
                if in_water && zone.furniture != RoadFurniture::QuayWall {
                    continue;
                }
                if zone.furniture == RoadFurniture::QuayWall && field.is_in_river(wx, wz, -0.5) {
                    continue;
                }
                let yaw = match zone.furniture {
                    RoadFurniture::SnowFence => {
                        // `pp_snow_fence` chains its 6.0 m tile along local Z, with its
                        // slatted front face on local -X leaning 18 deg toward local +X.
                        // Point local +X away from the road (`side * right`) so the slats
                        // run parallel to the road and tilt cleanly outward from the verge.
                        if side >= 0.0 {
                            (-tx).atan2(-tz)
                        } else {
                            tx.atan2(tz)
                        }
                    }
                    RoadFurniture::SnowPoles => {
                        // `pp_snow_pole_marker` has its hero reflector plaque on local -Z
                        // (and reverse reflector on +Z); aim local -Z into oncoming riders.
                        tx.atan2(tz)
                    }
                    _ => default_yaw,
                };
                let wy = field.height(wx, wz);
                out.push(PreparedFurniture {
                    prop_id: run.prop_id,
                    position: [wx, wy, wz],
                    yaw,
                    scale: run.scale,
                });
            }
            distance += run.step_m;
        }
    }
    out
}

/// Auto-stage a junction signpost (`pp_road_junction_sign`) and optional winter-closed
/// barrier gate (`pp_road_barrier_gate`) for every fake connecting branch road on `field`.
#[must_use]
pub fn plan_branch_road_furniture(course: &Course, field: &Field) -> Vec<PreparedFurniture> {
    const SIGN_MIN_MAIN_ROAD_M: f32 = 4.6;
    const SIGN_SIDE_MARGIN_M: f32 = 1.35;
    const SIGN_DEFAULT_S_M: f32 = 5.5;
    const GATE_TARGET_S_M: f32 = 16.0;

    let mut out = Vec::new();
    let course_len = course.length_m();
    let closed = course.is_closed();

    for polyline in field.branch_roads() {
        let half_w = polyline.branch.width_m * 0.5;
        let lateral_offset = half_w + SIGN_SIDE_MARGIN_M;
        let main_tan = course.tangent_at(polyline.branch.at_m);
        let main_h = main_tan[0].hypot(main_tan[2]).max(1.0e-5);
        let mtx = main_tan[0] / main_h;
        let mtz = main_tan[2] / main_h;

        let base_s = SIGN_DEFAULT_S_M.min((polyline.branch.length_m * 0.5).max(1.0));
        let base_sample = polyline.sample_at(base_s);
        // Prefer the near shoulder corner facing oncoming riders approaching from `-main_tan`.
        let near_dot = -(base_sample.right_xz[0] * mtx + base_sample.right_xz[1] * mtz);
        let near_sign = if near_dot >= 0.0 { 1.0_f32 } else { -1.0_f32 };

        let mut sign_xz: Option<(f32, f32)> = None;
        'find_sign: for corner_sign in [near_sign, -near_sign] {
            let mut s_try = base_s;
            let max_s = (polyline.branch.length_m - 2.0).max(base_s).min(14.5);
            for _ in 0..8 {
                let sample = polyline.sample_at(s_try);
                let sx = sample.position[0] + sample.right_xz[0] * lateral_offset * corner_sign;
                let sz = sample.position[2] + sample.right_xz[1] * lateral_offset * corner_sign;
                if field.road(sx, sz).0 >= SIGN_MIN_MAIN_ROAD_M {
                    sign_xz = Some((sx, sz));
                    break 'find_sign;
                }
                if s_try >= max_s {
                    break;
                }
                s_try = (s_try + 1.5).min(max_s);
            }
        }

        if let Some((sx, sz)) = sign_xz {
            let sy = field.height(sx, sz);
            let approach_s = if closed && course_len > 0.0 {
                (polyline.branch.at_m - 18.0).rem_euclid(course_len)
            } else {
                (polyline.branch.at_m - 18.0).max(0.0)
            };
            let approach = course.position_at(approach_s);
            let face_x = approach[0] - sx;
            let face_z = approach[2] - sz;
            let yaw = if face_x.hypot(face_z) > 1.0e-3 {
                (-face_x).atan2(-face_z)
            } else {
                mtx.atan2(mtz)
            };
            out.push(PreparedFurniture {
                prop_id: "pp_road_junction_sign",
                position: [sx, sy, sz],
                yaw,
                scale: 1.0,
            });
        }

        if polyline.branch.closed_gate {
            let gate_s = GATE_TARGET_S_M.min((polyline.branch.length_m - 2.0).max(4.0));
            let sample = polyline.sample_at(gate_s);
            // `pp_road_barrier_gate` spans across local X and its front diamond sign faces local -Z.
            // Rotating local -Z to `(-tx, -tz)` (back toward the main road) aligns the boom cleanly
            // perpendicular to the spur tangent: `yaw = (-(-tx)).atan2(-(-tz)) = tx.atan2(tz)`.
            let yaw = sample.tangent[0].atan2(sample.tangent[2]);
            out.push(PreparedFurniture {
                prop_id: "pp_road_barrier_gate",
                position: sample.position,
                yaw,
                scale: 1.0,
            });
        }
    }
    out
}

pub fn plan_posts(course: &Course, field: &Field) -> Vec<PreparedPost> {
    let mut posts = Vec::new();
    let length = course.length_m();
    let mut distance = 20.0;
    while distance < length - 10.0 {
        if in_gallery_road_corridor(course, distance, 4.0)
            || !field.branch_road_clear_at_s(course, distance, LandmarkSide::Right)
        {
            distance += 24.0;
            continue;
        }
        let at = course.position_at(distance);
        let tangent = course.tangent_at(distance);
        let len = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / len;
        let right_z = tangent[0] / len;
        let marker = (distance % 500.0) < 20.0;
        let height = if marker { 1.5 } else { 0.7 };
        posts.push(PreparedPost {
            position: [
                at[0] + right_x * 4.6,
                at[1] + 0.08 + height * 0.5,
                at[2] + right_z * 4.6,
            ],
            kind: if marker { "marker" } else { "reflector" },
        });
        distance += if marker { 480.0 } else { 24.0 };
    }
    posts
}

fn vec3(x: f32, y: f32, z: f32) -> [f32; 3] {
    [x, y, z]
}

fn vec3_sub(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn vec3_add(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

fn vec3_scale(a: [f32; 3], s: f32) -> [f32; 3] {
    [a[0] * s, a[1] * s, a[2] * s]
}

fn vec3_len_sq(a: [f32; 3]) -> f32 {
    a[0] * a[0] + a[1] * a[1] + a[2] * a[2]
}

fn vec3_len(a: [f32; 3]) -> f32 {
    vec3_len_sq(a).sqrt()
}

fn vec3_normalize(a: [f32; 3], fallback: [f32; 3]) -> [f32; 3] {
    let len = vec3_len(a);
    if len < 1.0e-8 {
        fallback
    } else {
        vec3_scale(a, 1.0 / len)
    }
}

fn vec3_cross(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn vec3_dot(a: [f32; 3], b: [f32; 3]) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn grid_slope(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> f32 {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let dx = (h(ix + 1, iz) - h(ix - 1, iz)) / (2.0 * cell);
    let dz = (h(ix, iz + 1) - h(ix, iz - 1)) / (2.0 * cell);
    (dx * dx + dz * dz).sqrt()
}

fn grid_normal_f32(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> [f32; 3] {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let dx = h(ix + 1, iz) - h(ix - 1, iz);
    let dz = h(ix, iz + 1) - h(ix, iz - 1);
    vec3_normalize([-dx, 2.0 * cell, -dz], [0.0, 1.0, 0.0])
}

fn grid_concavity(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> f32 {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let center = h(ix, iz);
    let avg = (h(ix - 1, iz) + h(ix + 1, iz) + h(ix, iz - 1) + h(ix, iz + 1)) * 0.25;
    let denom = (cell * 0.18).max(1.0e-4);
    ((avg - center) / denom).clamp(-1.0, 1.0)
}

fn slope_at_field(field: &Field, x: f32, z: f32) -> ([f32; 3], f32) {
    let step = 16.0;
    let dx = field.height(x + step, z) - field.height(x - step, z);
    let dz = field.height(x, z + step) - field.height(x, z - step);
    let normal = vec3_normalize([-dx, 2.0 * step, -dz], [0.0, 1.0, 0.0]);
    let slope = (dx * dx + dz * dz).sqrt() / (2.0 * step);
    (normal, slope)
}

const TERRAIN_ROAD_DIST_MAX_M: f32 = 64.0;

/// Terrain chunk mesh matching [`super::terrain::emit_chunk`].
#[must_use]
pub fn build_chunk_mesh(
    field: &Field,
    theme: &Theme,
    chunk: &PlannedChunk,
    textured: bool,
    trail: bool,
) -> (MeshData, i32) {
    let n = chunk.steps + 1;
    let origin_x = chunk.cx as f32 * 128.0;
    let origin_z = chunk.cz as f32 * 128.0;
    let mut mesh = MeshData::default();
    let snow = field.snow_line();
    let fine_chunk = chunk.cell <= 8.0;
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * chunk.cell;
            let z = origin_z + iz as f32 * chunk.cell;
            let h = chunk.heights[(iz * n + ix) as usize];
            let slope = grid_slope(&chunk.heights, n, ix, iz, chunk.cell);
            let concavity = grid_concavity(&chunk.heights, n, ix, iz, chunk.cell);
            let road_dist = if fine_chunk {
                field
                    .road_segment_distance(x, z)
                    .clamp(0.0, TERRAIN_ROAD_DIST_MAX_M)
            } else {
                TERRAIN_ROAD_DIST_MAX_M
            };
            mesh.normals
                .push(grid_normal_f32(&chunk.heights, n, ix, iz, chunk.cell));
            mesh.colors.push(ground_color_rgba(
                theme,
                h,
                slope,
                detail_noise(x, z),
                textured,
                snow,
            ));
            mesh.uvs.push([road_dist, concavity]);
            mesh.positions.push(vec3(x, h, z));
        }
    }
    let road_near_m = (5.5_f32 + chunk.cell).max(chunk.cell * 0.8);
    let steps = chunk.steps as usize;
    let mut subdivided = vec![false; steps * steps];
    if trail {
        for iz in 0..chunk.steps {
            for ix in 0..chunk.steps {
                let corners = [(ix, iz), (ix + 1, iz), (ix, iz + 1), (ix + 1, iz + 1)];
                subdivided[(iz * chunk.steps + ix) as usize] = corners.iter().any(|&(cx, cz)| {
                    let x = origin_x + cx as f32 * chunk.cell;
                    let z = origin_z + cz as f32 * chunk.cell;
                    field.road_segment_distance(x, z) < road_near_m
                });
            }
        }
    }
    let chunk_span = chunk.steps as f32 * chunk.cell;
    let check_tunnel_holes = field.box_intersects_tunnel_portal_hole(
        origin_x,
        origin_x + chunk_span,
        origin_z,
        origin_z + chunk_span,
    );
    let mut portal_subdivided = if check_tunnel_holes && chunk.cell > 1.25 {
        vec![false; steps * steps]
    } else {
        Vec::new()
    };
    if !portal_subdivided.is_empty() {
        for iz in 0..chunk.steps {
            for ix in 0..chunk.steps {
                let x0 = origin_x + ix as f32 * chunk.cell;
                let z0 = origin_z + iz as f32 * chunk.cell;
                portal_subdivided[(iz * chunk.steps + ix) as usize] =
                    quad_in_portal_subdivide_zone(field, x0, z0, chunk.cell);
            }
        }
    }
    let neighbor_fine = |nix: i32, niz: i32| -> bool {
        let idx = (niz * chunk.steps + nix) as usize;
        (trail && subdivided[idx]) || (!portal_subdivided.is_empty() && portal_subdivided[idx])
    };
    let mut next_vertex = n * n;
    for iz in 0..chunk.steps {
        for ix in 0..chunk.steps {
            let i00 = iz * n + ix;
            let i10 = i00 + 1;
            let i01 = i00 + n;
            let i11 = i01 + 1;
            let x0 = origin_x + ix as f32 * chunk.cell;
            let z0 = origin_z + iz as f32 * chunk.cell;
            let h00 = chunk.heights[i00 as usize];
            let h10 = chunk.heights[i10 as usize];
            let h01 = chunk.heights[i01 as usize];
            let h11 = chunk.heights[i11 as usize];
            if check_tunnel_holes && chunk.cell <= 1.25 {
                let qx = x0 + chunk.cell * 0.5;
                let qz = z0 + chunk.cell * 0.5;
                if field.in_tunnel_portal_hole(qx, qz) {
                    continue;
                }
            }
            let q_idx = (iz * chunk.steps + ix) as usize;
            let trail_fine = trail && subdivided[q_idx];
            let portal_fine = !portal_subdivided.is_empty() && portal_subdivided[q_idx];
            if trail_fine || portal_fine {
                let c00 = mesh.uvs[i00 as usize][1];
                let c10 = mesh.uvs[i10 as usize][1];
                let c01 = mesh.uvs[i01 as usize][1];
                let c11 = mesh.uvs[i11 as usize][1];
                let cell = chunk.cell;
                let west_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0, z0 + cell) >= 5.2;
                let east_far = field.road_segment_distance(x0 + cell, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let south_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0) >= 5.2;
                let north_far = field.road_segment_distance(x0, z0 + cell) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let west_border_fine = (trail && !west_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0 - cell, z0, cell));
                let east_border_fine = (trail && !east_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0 + cell, z0, cell));
                let south_border_fine = (trail && !south_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0, z0 - cell, cell));
                let north_border_fine = (trail && !north_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0, z0 + cell, cell));
                let snap = TrailFineSnap {
                    h00,
                    h10,
                    h01,
                    h11,
                    c00,
                    c10,
                    c01,
                    c11,
                    snap_west: if ix > 0 {
                        !neighbor_fine(ix - 1, iz)
                    } else {
                        !west_border_fine
                    },
                    snap_east: if ix + 1 < chunk.steps {
                        !neighbor_fine(ix + 1, iz)
                    } else {
                        !east_border_fine
                    },
                    snap_south: if iz > 0 {
                        !neighbor_fine(ix, iz - 1)
                    } else {
                        !south_border_fine
                    },
                    snap_north: if iz + 1 < chunk.steps {
                        !neighbor_fine(ix, iz + 1)
                    } else {
                        !north_border_fine
                    },
                    apply_trail_sink: trail_fine,
                    skip_tunnel_holes: portal_fine,
                };
                next_vertex = push_trail_fine_quad(
                    field,
                    theme,
                    textured,
                    origin_x,
                    origin_z,
                    ix,
                    iz,
                    chunk.cell,
                    next_vertex,
                    &mut mesh,
                    snow,
                    &snap,
                );
            } else {
                mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
            }
        }
    }
    let mut cursor = next_vertex;
    for skirt in &chunk.skirts {
        push_skirt(theme, textured, skirt, snow, cursor, &mut mesh);
        cursor += 4;
    }
    let tris = (mesh.indices.len() / 3) as i32;
    (mesh, tris)
}

fn quad_in_portal_subdivide_zone(field: &Field, x0: f32, z0: f32, cell: f32) -> bool {
    let qx = x0 + cell * 0.5;
    let qz = z0 + cell * 0.5;
    field.in_tunnel_portal_subdivide_zone(qx, qz)
        || field.in_tunnel_portal_subdivide_zone(x0, z0)
        || field.in_tunnel_portal_subdivide_zone(x0 + cell, z0)
        || field.in_tunnel_portal_subdivide_zone(x0, z0 + cell)
        || field.in_tunnel_portal_subdivide_zone(x0 + cell, z0 + cell)
}

struct TrailFineSnap {
    h00: f32,
    h10: f32,
    h01: f32,
    h11: f32,
    c00: f32,
    c10: f32,
    c01: f32,
    c11: f32,
    snap_west: bool,
    snap_east: bool,
    snap_south: bool,
    snap_north: bool,
    apply_trail_sink: bool,
    skip_tunnel_holes: bool,
}

#[allow(clippy::too_many_arguments)]
fn push_trail_fine_quad(
    field: &Field,
    theme: &Theme,
    textured: bool,
    origin_x: f32,
    origin_z: f32,
    ix: i32,
    iz: i32,
    cell: f32,
    base: i32,
    mesh: &mut MeshData,
    snow_line: f32,
    snap: &TrailFineSnap,
) -> i32 {
    let div = (cell / 1.0).round().max(1.0) as i32;
    let fine_cell = cell / div as f32;
    let x0 = origin_x + ix as f32 * cell;
    let z0 = origin_z + iz as f32 * cell;
    if snap.skip_tunnel_holes {
        let mut any_visible = false;
        for fz in 0..div {
            for fx in 0..div {
                let sub_qx = x0 + (fx as f32 + 0.5) * fine_cell;
                let sub_qz = z0 + (fz as f32 + 0.5) * fine_cell;
                if !field.in_tunnel_portal_hole(sub_qx, sub_qz) {
                    any_visible = true;
                    break;
                }
            }
            if any_visible {
                break;
            }
        }
        if !any_visible {
            return base;
        }
    }
    let fine_n = div + 1;
    let mut heights = vec![0.0_f32; (fine_n * fine_n) as usize];
    let mut dists = vec![TERRAIN_ROAD_DIST_MAX_M; (fine_n * fine_n) as usize];
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let dist = field.road_segment_distance(x, z);
            let idx = (fz * fine_n + fx) as usize;
            dists[idx] = dist.clamp(0.0, TERRAIN_ROAD_DIST_MAX_M);
            let sink = if snap.apply_trail_sink {
                trail_ground_sink_m(dist)
            } else {
                0.0
            };
            heights[idx] = field.height(x, z) - sink;
        }
    }
    if snap.snap_west {
        for fz in 0..fine_n {
            heights[(fz * fine_n) as usize] =
                snapped_edge_height(snap.h00, snap.h01, fz as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_east {
        for fz in 0..fine_n {
            heights[(fz * fine_n + div) as usize] =
                snapped_edge_height(snap.h10, snap.h11, fz as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_south {
        for fx in 0..fine_n {
            heights[fx as usize] =
                snapped_edge_height(snap.h00, snap.h10, fx as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_north {
        for fx in 0..fine_n {
            heights[(div * fine_n + fx) as usize] =
                snapped_edge_height(snap.h01, snap.h11, fx as f32 * fine_cell, 0.0, cell);
        }
    }
    let mut concavities = vec![0.0_f32; (fine_n * fine_n) as usize];
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            concavities[(fz * fine_n + fx) as usize] =
                grid_concavity(&heights, fine_n, fx, fz, fine_cell);
        }
    }
    let inv_div = 1.0 / div as f32;
    if snap.snap_west {
        for fz in 0..fine_n {
            let t = fz as f32 * inv_div;
            concavities[(fz * fine_n) as usize] = snap.c00 + (snap.c01 - snap.c00) * t;
        }
    }
    if snap.snap_east {
        for fz in 0..fine_n {
            let t = fz as f32 * inv_div;
            concavities[(fz * fine_n + div) as usize] = snap.c10 + (snap.c11 - snap.c10) * t;
        }
    }
    if snap.snap_south {
        for fx in 0..fine_n {
            let t = fx as f32 * inv_div;
            concavities[fx as usize] = snap.c00 + (snap.c10 - snap.c00) * t;
        }
    }
    if snap.snap_north {
        for fx in 0..fine_n {
            let t = fx as f32 * inv_div;
            concavities[(div * fine_n + fx) as usize] = snap.c01 + (snap.c11 - snap.c01) * t;
        }
    }
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let idx = (fz * fine_n + fx) as usize;
            let h = heights[idx];
            let slope = grid_slope(&heights, fine_n, fx, fz, fine_cell);
            mesh.normals
                .push(grid_normal_f32(&heights, fine_n, fx, fz, fine_cell));
            mesh.colors.push(ground_color_rgba(
                theme,
                h,
                slope,
                detail_noise(x, z),
                textured,
                snow_line,
            ));
            mesh.uvs.push([dists[idx], concavities[idx]]);
            mesh.positions.push(vec3(x, h, z));
        }
    }
    for fz in 0..div {
        for fx in 0..div {
            if snap.skip_tunnel_holes {
                let sub_qx = x0 + (fx as f32 + 0.5) * fine_cell;
                let sub_qz = z0 + (fz as f32 + 0.5) * fine_cell;
                if field.in_tunnel_portal_hole(sub_qx, sub_qz) {
                    continue;
                }
            }
            let i00 = base + fz * fine_n + fx;
            let i10 = i00 + 1;
            let i01 = i00 + fine_n;
            let i11 = i01 + 1;
            mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
        }
    }
    base + fine_n * fine_n
}

fn push_skirt(
    theme: &Theme,
    textured: bool,
    skirt: &Skirt,
    snow_line: f32,
    base: i32,
    mesh: &mut MeshData,
) {
    let positions = [
        vec3(skirt.x0, skirt.y0, skirt.z0),
        vec3(skirt.x1, skirt.y1, skirt.z1),
        vec3(skirt.x1, skirt.y1 - SKIRT_M, skirt.z1),
        vec3(skirt.x0, skirt.y0 - SKIRT_M, skirt.z0),
    ];
    let colors: Vec<_> = [
        (skirt.x0, skirt.y0, skirt.z0),
        (skirt.x1, skirt.y1, skirt.z1),
        (skirt.x1, skirt.y1, skirt.z1),
        (skirt.x0, skirt.y0, skirt.z0),
    ]
    .into_iter()
    .map(|(x, y, z)| ground_color_rgba(theme, y, 0.2, detail_noise(x, z), textured, snow_line))
    .collect();
    let edge = vec3_sub(positions[1], positions[0]);
    let down = vec3_sub(positions[3], positions[0]);
    let normal = vec3_normalize(vec3_cross(edge, down), [0.0, 1.0, 0.0]);
    for (position, color) in positions.iter().zip(colors) {
        mesh.positions.push(*position);
        mesh.normals.push(normal);
        mesh.colors.push(color);
        mesh.uvs.push([TERRAIN_ROAD_DIST_MAX_M, 0.0]);
    }
    let b = base;
    mesh.indices.extend([
        b,
        b + 1,
        b + 2,
        b,
        b + 2,
        b + 3,
        b,
        b + 2,
        b + 1,
        b,
        b + 3,
        b + 2,
    ]);
}

#[must_use]
pub fn build_far_mesh(
    field: &Field,
    theme: &Theme,
    far: &PlannedFar,
    textured: bool,
) -> (MeshData, i32) {
    if far.triangles.is_empty() {
        return (MeshData::default(), 0);
    }
    let snow = field.snow_line();
    let mut mesh = MeshData::default();
    for vertex in &far.vertices {
        let (normal, slope) = slope_at_field(field, vertex.x, vertex.z);
        mesh.positions.push([vertex.x, vertex.y, vertex.z]);
        mesh.normals.push(normal);
        mesh.colors.push(ground_color_rgba(
            theme,
            vertex.y,
            slope,
            detail_noise(vertex.x, vertex.z),
            textured,
            snow,
        ));
        mesh.uvs.push([TERRAIN_ROAD_DIST_MAX_M, 0.0]);
    }
    for tri in &far.triangles {
        mesh.indices.extend(tri.iter().map(|&v| v as i32));
    }
    let mut cursor = far.vertices.len() as i32;
    for skirt in &far.skirts {
        push_skirt(theme, textured, skirt, snow, cursor, &mut mesh);
        cursor += 4;
    }
    (
        mesh,
        far.triangles.len() as i32 + far.skirts.len() as i32 * 4,
    )
}

#[must_use]
pub fn build_field_chunk_mesh(
    field: &Field,
    theme: &Theme,
    cx: i32,
    cz: i32,
    textured: bool,
) -> (MeshData, i32) {
    let cell = 8.0_f32;
    let steps = 16_i32;
    let n = steps + 1;
    let origin_x = cx as f32 * 128.0;
    let origin_z = cz as f32 * 128.0;
    let mut heights = vec![0.0_f32; (n * n) as usize];
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * cell;
            let z = origin_z + iz as f32 * cell;
            heights[(iz * n + ix) as usize] = field.height(x, z);
        }
    }
    let chunk = PlannedChunk {
        cx,
        cz,
        cell,
        steps,
        heights,
        sampled: vec![true; (n * n) as usize],
        skirts: Vec::new(),
    };
    build_chunk_mesh(field, theme, &chunk, textured, false)
}

const FORWARD: [f32; 3] = [0.0, 0.0, -1.0];

fn flat_right(tangent: [f32; 3]) -> [f32; 3] {
    let flat = [tangent[0], 0.0, tangent[2]];
    let forward = vec3_normalize(flat, FORWARD);
    [-forward[2], 0.0, forward[0]]
}

fn ribbon_up(tangent: [f32; 3], side: [f32; 3]) -> [f32; 3] {
    let mut up = vec3_cross(side, tangent);
    if vec3_len_sq(up) < 1.0e-8 {
        return [0.0, 1.0, 0.0];
    }
    up = vec3_normalize(up, [0.0, 1.0, 0.0]);
    if up[1] < 0.0 {
        up = vec3_scale(up, -1.0);
    }
    up
}

const BANK_SAMPLE_OFFSETS_M: [f64; 5] = [-16.0, -8.0, 0.0, 8.0, 16.0];
const BANK_CROSSING_FADE_M: f64 = 16.0;
const BANK_GALLERY_FADE_M: f64 = 12.0;

fn sample_distance_m(course: &Course, distance_m: f64, offset_m: f64) -> f64 {
    let d = distance_m + offset_m;
    if !d.is_finite() {
        return distance_m;
    }
    if course.is_closed() {
        let len = course.length_m();
        if len > 1.0e-6 { d.rem_euclid(len) } else { 0.0 }
    } else {
        d.clamp(0.0, course.length_m())
    }
}

fn road_surface_banks(course: &Course, distance_m: f64) -> bool {
    if course.is_trail() {
        return false;
    }
    !matches!(
        course.surface_at(distance_m),
        Some(RoadSurface::Gravel)
            | Some(RoadSurface::OffRoad)
            | Some(RoadSurface::CobblestonesHard)
            | Some(RoadSurface::CobblestonesSoft)
            | Some(RoadSurface::BrickRoad)
    )
}

fn bank_crossing_fade(course: &Course, distance_m: f64) -> f32 {
    let mut fade = 1.0_f32;
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        let end = start + crossing.length_m;
        let edge = |boundary: f64| {
            let gap = (distance_m - boundary).abs();
            if gap >= BANK_CROSSING_FADE_M {
                1.0
            } else {
                (gap / BANK_CROSSING_FADE_M).clamp(0.0, 1.0) as f32
            }
        };
        fade = fade.min(edge(start).min(edge(end)));
        if distance_m > start && distance_m < end {
            fade = 0.0;
        }
    }
    fade
}

fn bank_gallery_fade(course: &Course, distance_m: f64) -> f32 {
    let mut fade = 1.0_f32;
    for gallery in course.galleries() {
        let start = gallery.start_m;
        let end = gallery.start_m + gallery.length_m;
        let edge = |boundary: f64| {
            let gap = (distance_m - boundary).abs();
            if gap >= BANK_GALLERY_FADE_M {
                1.0
            } else {
                (gap / BANK_GALLERY_FADE_M).clamp(0.0, 1.0) as f32
            }
        };
        fade = fade.min(edge(start).min(edge(end)));
        if distance_m >= start && distance_m <= end {
            fade = 0.0;
        }
    }
    fade
}

/// Signed camber in radians at every [`super::terrain::sample_centerline`] point.
#[must_use]
pub fn road_bank_rad_per_centerline_sample(course: &Course) -> Vec<f32> {
    crate::terrain::sample_centerline(course)
        .iter()
        .map(|sample| smoothed_road_bank_rad(course, sample.distance_m))
        .collect()
}

/// Signed road camber in radians at `distance_m`, box-smoothed and faded near crossings/galleries.
#[must_use]
pub fn smoothed_road_bank_rad(course: &Course, distance_m: f64) -> f32 {
    if !distance_m.is_finite() || !road_surface_banks(course, distance_m) {
        return 0.0;
    }
    let mut sum = 0.0_f32;
    for offset in BANK_SAMPLE_OFFSETS_M {
        let sample_d = sample_distance_m(course, distance_m, offset);
        if road_surface_banks(course, sample_d) {
            sum += course.signed_curvature_at(sample_d);
        }
    }
    let averaged = sum / BANK_SAMPLE_OFFSETS_M.len() as f32;
    let bank = road_bank_rad(averaged);
    bank * bank_crossing_fade(course, distance_m) * bank_gallery_fade(course, distance_m)
}

/// Vertical tyre contact correction for banked asphalt (`+side` = rider's right).
#[must_use]
pub fn road_bank_tyre_dy(lateral_m: f32, bank_rad: f32) -> f32 {
    if !lateral_m.is_finite() || !bank_rad.is_finite() {
        return 0.0;
    }
    -lateral_m * bank_rad.sin()
}

/// Whether guardrails, posts, or scatter should skip this centreline distance inside a gallery.
#[must_use]
pub fn in_gallery_road_corridor(course: &Course, distance_m: f64, margin_m: f64) -> bool {
    if !distance_m.is_finite() || margin_m <= 0.0 {
        return false;
    }
    course.galleries().iter().any(|gallery| {
        distance_m >= gallery.start_m - margin_m
            && distance_m <= gallery.start_m + gallery.length_m + margin_m
    })
}

fn road_deck_frame(course: &Course, distance_m: f64) -> ([f32; 3], f32, f32) {
    let at = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let dir_x = tangent[0] / horiz;
    let dir_z = tangent[2] / horiz;
    let yaw = (-dir_x).atan2(-dir_z);
    let pitch = tangent[1].atan2(horiz);
    let position = [at[0], at[1] + 0.08, at[2]];
    (position, yaw, pitch)
}

fn push_gallery_bay(
    out: &mut Vec<PreparedGalleryPiece>,
    course: &Course,
    centre_m: f64,
    step_m: f32,
    open_side: LandmarkSide,
    prop_id: &'static str,
) {
    let (position, mut yaw, mut pitch) = road_deck_frame(course, centre_m);
    if open_side == LandmarkSide::Left {
        yaw += std::f32::consts::PI;
        pitch = -pitch;
    }
    let scale_z = (step_m / 8.0).max(0.5);
    out.push(PreparedGalleryPiece {
        prop_id,
        position,
        yaw,
        pitch,
        scale_z,
        distance_m: centre_m,
    });
}

fn push_tunnel_portal(
    out: &mut Vec<PreparedGalleryPiece>,
    course: &Course,
    distance_m: f64,
    face_forward: bool,
) {
    let (position, mut yaw, mut pitch) = road_deck_frame(course, distance_m);
    if face_forward {
        // Carved facade points along travel (+forward / local +Z).
    } else {
        // Entrance: carved facade faces backward toward the approaching rider.
        yaw += std::f32::consts::PI;
        pitch = -pitch;
    }
    out.push(PreparedGalleryPiece {
        prop_id: "pp_rock_tunnel_portal",
        position,
        yaw,
        pitch,
        scale_z: 1.0,
        distance_m,
    });
}

/// Tile avalanche galleries and rock tunnels along authored `course.galleries()`.
#[must_use]
pub fn plan_gallery_placements(course: &Course) -> Vec<PreparedGalleryPiece> {
    let mut pieces = Vec::new();
    for gallery in course.galleries() {
        match gallery.kind {
            GalleryKind::AvalancheGallery => {
                let n = ((gallery.length_m / 8.0).round().max(1.0)) as usize;
                let step = (gallery.length_m / n as f64) as f32;
                for i in 0..n {
                    let centre = gallery.start_m + (i as f64 + 0.5) * step as f64;
                    push_gallery_bay(
                        &mut pieces,
                        course,
                        centre,
                        step,
                        gallery.open_side,
                        "pp_avalanche_gallery_bay",
                    );
                }
            }
            GalleryKind::RockTunnel => {
                push_tunnel_portal(&mut pieces, course, gallery.start_m + 2.0, false);
                let inner_start = gallery.start_m + 4.0;
                let inner_end = gallery.start_m + gallery.length_m - 4.0;
                let inner_len = (inner_end - inner_start).max(0.0);
                if inner_len > 0.5 {
                    let n = ((inner_len / 8.0).round().max(1.0)) as usize;
                    let step = (inner_len / n as f64) as f32;
                    for i in 0..n {
                        let centre = inner_start + (i as f64 + 0.5) * step as f64;
                        push_gallery_bay(
                            &mut pieces,
                            course,
                            centre,
                            step,
                            gallery.open_side,
                            "pp_rock_tunnel_bay",
                        );
                    }
                }
                push_tunnel_portal(
                    &mut pieces,
                    course,
                    gallery.start_m + gallery.length_m - 2.0,
                    true,
                );
            }
        }
    }
    pieces
}

/// Mountainside spurs anchoring authored galleries and rock tunnels into terrain.
#[must_use]
pub fn gallery_mounds_for_course(course: &Course) -> Vec<GalleryMound> {
    let mut mounds = Vec::new();
    for gallery in course.galleries() {
        let mid_m = gallery.start_m + gallery.length_m * 0.5;
        let at = course.position_at(mid_m);
        let tangent = course.tangent_at(mid_m);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let dir_x = tangent[0] / horiz;
        let dir_z = tangent[2] / horiz;
        let slope_y = tangent[1] / horiz;
        let base_y = at[1] - ROAD_BED_CLEARANCE_M;
        let (cliff_side, half_length_m, peak_height_m) = match gallery.kind {
            GalleryKind::AvalancheGallery => {
                let cliff_side = if gallery.open_side == LandmarkSide::Right {
                    -1
                } else {
                    1
                };
                (cliff_side, gallery.length_m as f32 * 0.5, 16.5_f32)
            }
            GalleryKind::RockTunnel => {
                (0, (gallery.length_m as f32 * 0.5 - 3.5).max(8.0), 13.5_f32)
            }
        };
        mounds.push(GalleryMound {
            x: at[0],
            z: at[2],
            dir_x,
            dir_z,
            base_y,
            slope_y,
            half_length_m,
            cliff_side,
            peak_height_m,
        });
    }
    mounds
}

/// 6-vertex road cross-section: `(u, drop_m)` across `width_m` (`7.2 m` default ribbon).
///
/// The middle `4.8 m` carriageway (`u = 1/6 .. 5/6`, `±2.40 m`; outer ribbon edge
/// `±3.60 m`) stays 100% flat (`drop = 0.0 m`) so tyre contact, paint lines, and
/// bike physics are unchanged. Normalized `u` fractions match the historic
/// `9.0 m` layout (`1.5/9.0`, `7.5/9.0`) and keep the exact `2/3` carriageway ratio.
/// Beyond `±2.40 m` the gravel shoulders slope smoothly down (`~10°–12°`) to
/// intersect and bury `6 cm` below the `-0.22 m` sunk terrain bed (`drop = 0.28 m`),
/// eliminating floating edges and broken rider shadows.
const ROAD_CROSS_SECTION: [(f32, f32); 6] = [
    (0.0, 0.28),        // -3.60 m: buried 6 cm below the -0.22 m terrain bed
    (0.95 / 9.0, 0.12), // -2.84 m: gentle sloped gravel shoulder
    (1.5 / 9.0, 0.0),   // -2.40 m: left edge of flat 4.8 m carriageway
    (7.5 / 9.0, 0.0),   // +2.40 m: right edge of flat 4.8 m carriageway
    (8.05 / 9.0, 0.12), // +2.84 m: gentle sloped gravel shoulder
    (1.0, 0.28),        // +3.60 m: buried 6 cm below the -0.22 m terrain bed
];

/// Asphalt ribbon matching [`crate::road::build_ribbon`].
#[must_use]
pub fn build_road_ribbon_data(
    samples: &[CenterPoint],
    width_m: f32,
    course: Option<&Course>,
) -> MeshData {
    if samples.len() < 2 {
        return MeshData::default();
    }
    let cross_count = ROAD_CROSS_SECTION.len();
    let mut ring_pos: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_nrm: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_uv: Vec<[f32; 2]> = Vec::with_capacity(samples.len() * cross_count);
    let mut travelled = 0.0_f32;
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            let prev = samples[index - 1].position;
            let cur = sample.position;
            let d = vec3_sub(cur, prev);
            travelled += vec3_len(d);
        }
        let tangent = vec3_normalize(sample.tangent, FORWARD);
        let side = flat_right(tangent);
        let up = ribbon_up(tangent, side);
        let bank_rad = course
            .map(|course| smoothed_road_bank_rad(course, sample.distance_m))
            .unwrap_or(0.0);
        let sin_b = bank_rad.sin();
        let cos_b = bank_rad.cos();
        for (point, &(u, drop)) in ROAD_CROSS_SECTION.iter().enumerate() {
            let lateral = (u - 0.5) * width_m;
            let bank_dy = -lateral * sin_b;
            let total_drop = drop;
            let mut position = vec3_sub(
                vec3_add(sample.position, vec3_scale(side, lateral)),
                vec3_scale(up, total_drop),
            );
            position[1] += bank_dy;
            // Keep the flat 4.8 m carriageway vertices strictly `up`, and tilt the
            // sloped embankment vertices gently outward along the shoulder slope.
            let slope = if point == 2 || point == 3 {
                0.0
            } else {
                let (prev_u, prev_drop) = ROAD_CROSS_SECTION[point.saturating_sub(1)];
                let (next_u, next_drop) = ROAD_CROSS_SECTION[(point + 1).min(cross_count - 1)];
                let span = (next_u - prev_u) * width_m;
                if span.abs() < 1.0e-4 {
                    0.0
                } else {
                    (next_drop - prev_drop) / span
                }
            };
            let banked_up =
                vec3_normalize(vec3_add(vec3_scale(up, cos_b), vec3_scale(side, sin_b)), up);
            let mut normal = vec3_normalize(
                vec3_add(banked_up, vec3_scale(side, slope)),
                [0.0, 1.0, 0.0],
            );
            if normal[1] < 0.0 {
                normal = vec3_scale(normal, -1.0);
            }
            ring_pos.push(position);
            ring_nrm.push(normal);
            ring_uv.push([u, travelled]);
        }
    }
    let strips = cross_count - 1;
    let mut mesh = MeshData::default();
    let vert_count = (samples.len() - 1) * strips * 6;
    mesh.positions.reserve(vert_count);
    mesh.normals.reserve(vert_count);
    mesh.uvs.reserve(vert_count);
    for index in 0..samples.len() - 1 {
        let next = index + 1;
        let base = index * cross_count;
        let base_next = next * cross_count;
        for col in 0..strips {
            let corners = [
                (
                    ring_pos[base + col],
                    ring_nrm[base + col],
                    ring_uv[base + col],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base_next + col + 1],
                    ring_nrm[base_next + col + 1],
                    ring_uv[base_next + col + 1],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
            ];
            for (position, nrm, uv) in corners {
                mesh.positions.push(position);
                mesh.normals.push(nrm);
                mesh.uvs.push(uv);
            }
        }
    }
    populate_tangents(&mut mesh);
    mesh
}

/// Outer shoulder distance by which a branch spur has smoothly transitioned from
/// the main-road edge seam (`BRANCH_EDGE_START_M`) onto terrain-hugging height
/// (`field.height(x, z) + BRANCH_TERRAIN_LIFT_M`), matching `relief::FLAT_M`, metres.
const BRANCH_SEAM_BLEND_END_M: f32 = 5.20;
/// Vertical tuck below the banked main-road carriageway edge at `BRANCH_EDGE_START_M`
/// (`2.32 m`, underneath the outer white edge line `2.16..2.34 m`), metres.
const BRANCH_SEAM_TUCK_M: f32 = 0.025;
/// Extra safety clearance above the exact interpolated 4 m terrain chunk triangle
/// across the branch junction mouth and shoulder so grass never pokes through gravel, metres.
const BRANCH_CHUNK_CLEARANCE_M: f32 = 0.03;

/// Exact interpolated height of the terrain chunk triangle at `(x, z)` using the chunk's
/// actual [`Field::chunk_cell`] spacing and [`build_chunk_mesh`]'s `[i00, i10, i01, i10, i11, i01]`
/// triangulation.
fn chunk_grid_y(field: &Field, x: f32, z: f32) -> f32 {
    const CHUNK_M: f32 = 128.0;
    let cx = (x / CHUNK_M).floor() as i32;
    let cz = (z / CHUNK_M).floor() as i32;
    let cell = field.chunk_cell(cx, cz);
    let gx = (x / cell).floor();
    let gz = (z / cell).floor();
    let x0 = gx * cell;
    let z0 = gz * cell;
    let fx = ((x - x0) / cell).clamp(0.0, 1.0);
    let fz = ((z - z0) / cell).clamp(0.0, 1.0);
    let h10 = field.height(x0 + cell, z0);
    let h01 = field.height(x0, z0 + cell);
    if fx + fz <= 1.0 {
        let h00 = field.height(x0, z0);
        h00 + (h10 - h00) * fx + (h01 - h00) * fz
    } else {
        let h11 = field.height(x0 + cell, z0 + cell);
        h11 + (h01 - h11) * (1.0 - fx) + (h10 - h11) * (1.0 - fz)
    }
}

/// Main road ribbon cross-section drop at `abs_lat_m` from centreline, matching
/// [`ROAD_CROSS_SECTION`] across `RIBBON_WIDTH_M` (`7.2 m`).
fn main_ribbon_cross_drop(abs_lat_m: f32) -> f32 {
    if abs_lat_m <= 2.40 {
        0.0
    } else if abs_lat_m <= 2.84 {
        0.12 * ((abs_lat_m - 2.40) / (2.84 - 2.40))
    } else if abs_lat_m <= 3.60 {
        0.12 + (0.28 - 0.12) * ((abs_lat_m - 2.84) / (3.60 - 2.84))
    } else {
        0.28
    }
}

/// Find the nearest centreline distance along `course` to horizontal world `(x, z)`.
fn nearest_course_distance_m(course: &Course, x: f32, z: f32) -> f64 {
    let length = course.length_m();
    if length <= 1.0e-6 {
        return 0.0;
    }
    let closed = course.is_closed();
    let coarse_step = 8.0_f64;
    let mut best_s = 0.0_f64;
    let mut best_d2 = f32::MAX;
    let mut s = 0.0_f64;
    while s <= length {
        let p = course.position_at(s);
        let d2 = (p[0] - x) * (p[0] - x) + (p[2] - z) * (p[2] - z);
        if d2 < best_d2 {
            best_d2 = d2;
            best_s = s;
        }
        s += coarse_step;
    }
    for &step in &[1.0_f64, 0.25_f64] {
        let span = step * 8.0;
        let center = best_s;
        let mut off = -span;
        while off <= span + 1.0e-6 {
            let cand = if closed {
                (center + off).rem_euclid(length)
            } else {
                (center + off).clamp(0.0, length)
            };
            let p = course.position_at(cand);
            let d2 = (p[0] - x) * (p[0] - x) + (p[2] - z) * (p[2] - z);
            if d2 < best_d2 {
                best_d2 = d2;
                best_s = cand;
            }
            off += step;
        }
    }
    best_s
}

/// Exact main-road surface elevation at world `(x, z)`: `(main_dist_m, banked_deck_y, has_exact_bank)`.
///
/// `banked_deck_y` matches [`build_road_ribbon_data`] (`course_y + 0.08 - lateral * sin(bank_rad) -
/// shoulder_drop`) using the interpolated centreline segment from `field` (`bed_y +
/// ROAD_BED_CLEARANCE_M`, which already includes the `+0.08 m` ribbon lift from
/// `sample_centerline`). On the outside of a banked curve it conservatively caps at the unbanked
/// deck so tucked junctions never rise above the carriageway edge.
#[must_use]
pub fn main_road_deck_y_at(
    course: Option<&Course>,
    field: &Field,
    x: f32,
    z: f32,
) -> (f32, f32, bool) {
    if let Some((dist, bed_y, signed_lateral, field_bank_sin)) = field.road_segment_deck(x, z) {
        let unbanked_deck_y = bed_y + ROAD_BED_CLEARANCE_M;
        let ribbon_drop = main_ribbon_cross_drop(signed_lateral.abs());
        let unbanked_surface_y = unbanked_deck_y - ribbon_drop;
        let bank_sin = field_bank_sin.or_else(|| {
            course.filter(|_| dist < 5.0).map(|course| {
                let s = nearest_course_distance_m(course, x, z);
                smoothed_road_bank_rad(course, s).sin()
            })
        });
        if let Some(sin_b) = bank_sin {
            let bank_dy = -signed_lateral.clamp(-3.60, 3.60) * sin_b;
            let banked_surface_y = unbanked_surface_y + bank_dy;
            return (dist, banked_surface_y.min(unbanked_surface_y), true);
        }
        return (dist, unbanked_surface_y, false);
    }
    let (dist, bed_y) = field.road(x, z);
    (dist, bed_y + ROAD_BED_CLEARANCE_M, false)
}

/// Exact banked main-road flat carriageway height at `(x, z)` (without shoulder drop),
/// matching the outer paved edge (`|lat| <= 2.40 m`) of [`build_road_ribbon_data`].
fn main_road_carriageway_y_at(
    course: Option<&Course>,
    field: &Field,
    x: f32,
    z: f32,
) -> (f32, f32) {
    if let Some((dist, bed_y, signed_lateral, field_bank_sin)) = field.road_segment_deck(x, z) {
        let unbanked_deck_y = bed_y + ROAD_BED_CLEARANCE_M;
        let bank_sin = field_bank_sin.or_else(|| {
            course.filter(|_| dist < 8.0).map(|course| {
                let s = nearest_course_distance_m(course, x, z);
                smoothed_road_bank_rad(course, s).sin()
            })
        });
        if let Some(sin_b) = bank_sin {
            let bank_dy = -signed_lateral.clamp(-2.40, 2.40) * sin_b;
            return (dist, unbanked_deck_y + bank_dy);
        }
        return (dist, unbanked_deck_y);
    }
    let (dist, bed_y) = field.road(x, z);
    (dist, bed_y + ROAD_BED_CLEARANCE_M)
}

/// Build a flared, terrain-hugging spur ribbon mesh from a deterministic [`BranchRoadPolyline`].
///
/// Zero geometry is emitted inside the main black asphalt carriageway (`main_dist < 2.25 m`).
/// Every cross-section column starts cleanly along the main road's outer paved edge
/// (`main_dist = 2.32 m`, tucked `2.5 cm` underneath the outer half of the white edge stripe
/// `2.16..2.34 m`), transitions smoothly onto perpendicular spur rings with a curved T/Y apron
/// flare, emerges flush across the main road's sloped gravel shoulder (`2.32..5.20 m`) above
/// the 4 m terrain chunk mesh so zero grass gap appears, and hugs `field.height(x, z) + 0.06 m`
/// out to the gently buried far tip.
#[must_use]
pub fn build_branch_road_ribbon_data(
    polyline: &BranchRoadPolyline,
    field: &Field,
    course: Option<&Course>,
) -> MeshData {
    if polyline.samples.len() < 2 {
        return MeshData::default();
    }
    let length_m = polyline.branch.length_m.max(1.0);
    let base_w = polyline.branch.width_m.max(1.0);
    let first = polyline.samples[0];

    let (d0x, d0z) = {
        let len = first.tangent[0].hypot(first.tangent[2]);
        if len > 1.0e-5 {
            (first.tangent[0] / len, first.tangent[2] / len)
        } else {
            (0.0, -1.0)
        }
    };
    let [r0x, r0z] = first.right_xz;
    let side_sign = match polyline.branch.side {
        LandmarkSide::Left => -1.0_f32,
        LandmarkSide::Right | LandmarkSide::Vista | LandmarkSide::Span => 1.0_f32,
    };
    let angle_rad = polyline.branch.angle_deg.to_radians();
    let (cos_a, sin_a) = (angle_rad.cos(), angle_rad.sin());
    let sx_raw = sin_a * d0x + (side_sign * cos_a) * r0x;
    let sz_raw = sin_a * d0z + (side_sign * cos_a) * r0z;
    let s_len = sx_raw.hypot(sz_raw).max(1.0e-5);
    let (side_world_x, side_world_z) = (sx_raw / s_len, sz_raw / s_len);

    let width_at_s = |s_m: f32| -> f32 {
        let flare_t = 1.0
            - smoothstep(
                BRANCH_EDGE_START_M,
                BRANCH_EDGE_START_M + BRANCH_FLARE_SPAN_M,
                s_m.max(BRANCH_EDGE_START_M),
            );
        base_w + 2.0 * BRANCH_FLARE_SIDE_M * flare_t
    };

    let sample_frame = |s_m: f32| -> ([f32; 3], [f32; 3], [f32; 3]) {
        if s_m < 0.0 {
            let tan = vec3_normalize(first.tangent, FORWARD);
            let pos = vec3_add(first.position, vec3_scale(tan, s_m));
            let side = [first.right_xz[0], 0.0, first.right_xz[1]];
            (pos, tan, side)
        } else {
            let sample = polyline.sample_at(s_m);
            let tan = vec3_normalize(sample.tangent, FORWARD);
            let side = [sample.right_xz[0], 0.0, sample.right_xz[1]];
            (sample.position, tan, side)
        }
    };

    let column_xz = |s_m: f32, u: f32| -> (f32, f32) {
        let (center_pos, _, side) = sample_frame(s_m);
        let lateral = (u - 0.5) * width_at_s(s_m);
        (
            center_pos[0] + side[0] * lateral,
            center_pos[2] + side[2] * lateral,
        )
    };

    let signed_main_edge_dist = |wx: f32, wz: f32| -> f32 {
        if let Some((_, _, signed_lateral, _)) = field.road_segment_deck(wx, wz) {
            side_sign * signed_lateral
        } else {
            (wx - first.position[0]) * side_world_x + (wz - first.position[2]) * side_world_z
        }
    };

    // Find the exact spur distance `s_start[col]` where each cross-section column crosses
    // `BRANCH_EDGE_START_M` (`2.32 m`) on the branch side of the main road.
    let cross_count = BRANCH_CROSS_SECTION.len();
    let mut s_start = vec![BRANCH_EDGE_START_M; cross_count];
    let search_hi = length_m.min(18.0);
    for (col, &(u, _)) in BRANCH_CROSS_SECTION.iter().enumerate() {
        let mut lo = -6.0_f32;
        let mut hi = search_hi;
        let mut found = false;
        let mut prev_s = lo;
        let (px0, pz0) = column_xz(prev_s, u);
        let mut prev_d = signed_main_edge_dist(px0, pz0);
        let step = 0.25_f32;
        let mut s = lo + step;
        while s <= search_hi + 1.0e-4 {
            let cur_s = s.min(search_hi);
            let (wx, wz) = column_xz(cur_s, u);
            let cur_d = signed_main_edge_dist(wx, wz);
            if prev_d < BRANCH_EDGE_START_M && cur_d >= BRANCH_EDGE_START_M {
                lo = prev_s;
                hi = cur_s;
                found = true;
                break;
            }
            if cur_d >= BRANCH_EDGE_START_M && prev_d >= BRANCH_EDGE_START_M {
                lo = prev_s;
                hi = prev_s;
                found = true;
                break;
            }
            prev_s = cur_s;
            prev_d = cur_d;
            s += step;
        }
        let mut resolved = if found {
            for _ in 0..14 {
                let mid = 0.5 * (lo + hi);
                let (wx, wz) = column_xz(mid, u);
                if signed_main_edge_dist(wx, wz) < BRANCH_EDGE_START_M {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
            hi
        } else {
            BRANCH_EDGE_START_M
        };
        // Safety guard: guarantee every leading-edge vertex sits strictly >= BRANCH_MAIN_EDGE_MIN_M
        // and aligned with BRANCH_EDGE_START_M.
        let min_edge_dist = (BRANCH_EDGE_START_M - 0.005).max(BRANCH_MAIN_EDGE_MIN_M);
        let mut guard = 0;
        while guard < 40 && resolved < length_m - 0.5 {
            let (wx, wz) = column_xz(resolved, u);
            let (main_dist, _) = main_road_carriageway_y_at(course, field, wx, wz);
            if main_dist >= min_edge_dist && signed_main_edge_dist(wx, wz) > 0.0 {
                break;
            }
            resolved += 0.05;
            guard += 1;
        }
        s_start[col] = resolved.min((length_m - 1.0).max(0.0));
    }

    let s_max_start = s_start.iter().copied().fold(f32::NEG_INFINITY, f32::max);
    let s_merge = (s_max_start + 2.5).min(length_m);
    let tail_start = (length_m - BRANCH_TAIL_TAPER_M).max(0.0);

    // Build ring schedule: 6 smooth transition rings from `s_start[col]` to `s_merge`,
    // then regular perpendicular rings out to `length_m`.
    const TRANSITION_STEPS: usize = 5;
    let mut ring_s_per_col: Vec<Vec<f32>> = Vec::with_capacity(polyline.samples.len() + 24);
    for step in 0..=TRANSITION_STEPS {
        let t = step as f32 / TRANSITION_STEPS as f32;
        let row: Vec<f32> = s_start.iter().map(|&s0| s0 + (s_merge - s0) * t).collect();
        ring_s_per_col.push(row);
    }

    let mut post_distances: Vec<f32> = Vec::with_capacity(polyline.samples.len() + 16);
    let dense_end = (s_merge + BRANCH_FLARE_SPAN_M).min(length_m);
    let mut d = s_merge + 0.5;
    while d < dense_end - 1.0e-3 {
        post_distances.push(d);
        d += 0.5;
    }
    if dense_end > s_merge + 1.0e-3 {
        post_distances.push(dense_end);
    }
    if tail_start > s_merge + 1.0e-3 {
        post_distances.push(tail_start);
    }
    for sample in &polyline.samples {
        if sample.s_m > s_merge + 1.0e-3 {
            post_distances.push(sample.s_m);
        }
    }
    if length_m > s_merge + 1.0e-3 {
        post_distances.push(length_m);
    }
    post_distances.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    post_distances.dedup_by(|a, b| (*a - *b).abs() < 1.0e-3);
    for s_m in post_distances {
        ring_s_per_col.push(vec![s_m; cross_count]);
    }

    let ring_count = ring_s_per_col.len();
    let mut ring_pos: Vec<[f32; 3]> = Vec::with_capacity(ring_count * cross_count);
    let mut ring_nrm: Vec<[f32; 3]> = Vec::with_capacity(ring_count * cross_count);
    let mut ring_uv: Vec<[f32; 2]> = Vec::with_capacity(ring_count * cross_count);

    for row in &ring_s_per_col {
        for (point, (&(u, drop), &s_m)) in BRANCH_CROSS_SECTION.iter().zip(row).enumerate() {
            let (center_pos, tangent, side) = sample_frame(s_m);
            let up = ribbon_up(tangent, side);
            let width_m = width_at_s(s_m);
            let tail_drop = smoothstep(tail_start, length_m, s_m) * BRANCH_TAIL_DROP_M;
            let lateral = (u - 0.5) * width_m;
            let raw_pos = vec3_add(center_pos, vec3_scale(side, lateral));
            let wx = raw_pos[0];
            let wz = raw_pos[2];

            // Sample both exact field height and the 4 m terrain chunk triangle height so the
            // carriageway hugs hillside cross-slopes without ever being clipped by a 4 m chord.
            let ground_y = field.height(wx, wz);
            let chunk_y = chunk_grid_y(field, wx, wz);
            let mut hug_y = ground_y + BRANCH_TERRAIN_LIFT_M - drop - tail_drop;
            if drop == 0.0 && s_m <= tail_start {
                hug_y = hug_y.max(chunk_y + BRANCH_CHUNK_CLEARANCE_M);
            }

            let (main_dist, exact_banked_carriageway_y) =
                main_road_carriageway_y_at(course, field, wx, wz);
            let mut y = hug_y;
            if main_dist < BRANCH_SEAM_BLEND_END_M {
                let seam_y = exact_banked_carriageway_y - BRANCH_SEAM_TUCK_M - drop - tail_drop;
                let blend_t = smoothstep(BRANCH_EDGE_START_M, BRANCH_SEAM_BLEND_END_M, main_dist);
                y = seam_y * (1.0 - blend_t) + hug_y * blend_t;
                if drop == 0.0 && main_dist > 2.42 {
                    y = y.max(chunk_y + BRANCH_CHUNK_CLEARANCE_M);
                }
                if main_dist <= 2.42 {
                    y = y.min(exact_banked_carriageway_y - BRANCH_SEAM_TUCK_M - drop * 0.5);
                }
            }
            let position = [wx, y, wz];

            let slope = if drop == 0.0 {
                0.0
            } else {
                let (prev_u, prev_drop) = BRANCH_CROSS_SECTION[point.saturating_sub(1)];
                let (next_u, next_drop) = BRANCH_CROSS_SECTION[(point + 1).min(cross_count - 1)];
                let span = (next_u - prev_u) * width_m;
                if span.abs() < 1.0e-4 {
                    0.0
                } else {
                    (next_drop - prev_drop) / span
                }
            };
            let mut normal = vec3_normalize(vec3_add(up, vec3_scale(side, slope)), [0.0, 1.0, 0.0]);
            if normal[1] < 0.0 {
                normal = vec3_scale(normal, -1.0);
            }
            ring_pos.push(position);
            ring_nrm.push(normal);
            ring_uv.push([u, s_m]);
        }
    }

    let strips = cross_count - 1;
    let mut mesh = MeshData::default();
    let vert_count = ring_count.saturating_sub(1) * strips * 6;
    mesh.positions.reserve(vert_count);
    mesh.normals.reserve(vert_count);
    mesh.uvs.reserve(vert_count);
    for index in 0..ring_count.saturating_sub(1) {
        let next = index + 1;
        let base = index * cross_count;
        let base_next = next * cross_count;
        for col in 0..strips {
            let corners = [
                (
                    ring_pos[base + col],
                    ring_nrm[base + col],
                    ring_uv[base + col],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base_next + col + 1],
                    ring_nrm[base_next + col + 1],
                    ring_uv[base_next + col + 1],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
            ];
            for (position, nrm, uv) in corners {
                mesh.positions.push(position);
                mesh.normals.push(nrm);
                mesh.uvs.push(uv);
            }
        }
    }
    populate_tangents(&mut mesh);
    mesh
}

fn populate_tangents(mesh: &mut MeshData) {
    let count = mesh.positions.len();
    if count == 0 || mesh.uvs.len() != count {
        return;
    }
    let mut tan1 = vec![[0.0_f32; 3]; count];
    let mut tan2 = vec![[0.0_f32; 3]; count];
    let indices: Vec<i32> = if mesh.indices.is_empty() {
        (0..count as i32).collect()
    } else {
        mesh.indices.clone()
    };
    for tri in indices.as_chunks::<3>().0 {
        let i0 = tri[0] as usize;
        let i1 = tri[1] as usize;
        let i2 = tri[2] as usize;
        let p0 = mesh.positions[i0];
        let p1 = mesh.positions[i1];
        let p2 = mesh.positions[i2];
        let uv0 = mesh.uvs[i0];
        let uv1 = mesh.uvs[i1];
        let uv2 = mesh.uvs[i2];
        let edge1 = vec3_sub(p1, p0);
        let edge2 = vec3_sub(p2, p0);
        let duv1 = [uv1[0] - uv0[0], uv1[1] - uv0[1]];
        let duv2 = [uv2[0] - uv0[0], uv2[1] - uv0[1]];
        let det = duv1[0] * duv2[1] - duv1[1] * duv2[0];
        if det.abs() < 1.0e-8 {
            continue;
        }
        let r = 1.0 / det;
        let tangent = vec3_normalize(
            vec3_sub(vec3_scale(edge1, duv2[1]), vec3_scale(edge2, duv1[1])),
            [1.0, 0.0, 0.0],
        );
        let bitangent = vec3_normalize(
            vec3_sub(vec3_scale(edge2, duv1[0]), vec3_scale(edge1, duv2[0])),
            [0.0, 0.0, 1.0],
        );
        for &i in tri {
            let i = i as usize;
            tan1[i] = vec3_add(tan1[i], vec3_scale(tangent, r));
            tan2[i] = vec3_add(tan2[i], vec3_scale(bitangent, r));
        }
    }
    mesh.tangents = Vec::with_capacity(count * 4);
    for i in 0..count {
        let n = mesh.normals[i];
        let t_raw = tan1[i];
        let t = vec3_normalize(
            vec3_sub(t_raw, vec3_scale(n, vec3_dot(n, t_raw))),
            [1.0, 0.0, 0.0],
        );
        let sign = if vec3_dot(vec3_cross(n, t), tan2[i]) < 0.0 {
            -1.0
        } else {
            1.0
        };
        mesh.tangents.extend_from_slice(&[t[0], t[1], t[2], sign]);
    }
}

fn trail_vertex_color(point: usize) -> [f32; 4] {
    let tread_weight = match point {
        0 | 8 => 0.0,
        1 | 7 => 0.45,
        2..=6 => 1.0,
        _ => 1.0,
    };
    let side_sign = if point < 4 {
        0.0
    } else if point == 4 {
        0.5
    } else {
        1.0
    };
    [tread_weight, side_sign, 0.0, 1.0]
}

/// Trail ribbon with analytic tangents for `NORMAL_MAP` shaders.
#[must_use]
pub fn build_trail_ribbon_data(samples: &[CenterPoint], width_m: f32) -> MeshData {
    debug_assert!((width_m - TRAIL_WIDTH_M).abs() < f32::EPSILON);
    if samples.len() < 2 {
        return MeshData::default();
    }
    let edges = smoothed_trail_edges(samples);
    let cross_count = TRAIL_CROSS.len();
    let mut ring_pos: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_nrm: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_uv: Vec<[f32; 2]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_clr: Vec<[f32; 4]> = Vec::with_capacity(samples.len() * cross_count);
    let mut travelled = 0.0_f32;
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            travelled += vec3_len(vec3_sub(sample.position, samples[index - 1].position));
        }
        let tangent = vec3_normalize(sample.tangent, FORWARD);
        let side = flat_right(tangent);
        let up = ribbon_up(tangent, side);
        let profile = trail_profile(edges[index].0, edges[index].1);
        for (point, &(lateral, drop)) in profile.iter().enumerate() {
            let position = vec3_sub(
                vec3_add(sample.position, vec3_scale(side, lateral)),
                vec3_scale(up, drop),
            );
            let (prev_lat, prev_drop) = if point == 0 {
                profile[0]
            } else {
                profile[point - 1]
            };
            let (next_lat, next_drop) = if point + 1 == cross_count {
                profile[cross_count - 1]
            } else {
                profile[point + 1]
            };
            let span = next_lat - prev_lat;
            let slope = if span.abs() < 1.0e-4 {
                0.0
            } else {
                (next_drop - prev_drop) / span
            };
            let mut normal = vec3_normalize(vec3_sub(up, vec3_scale(side, slope)), [0.0, 1.0, 0.0]);
            if normal[1] < 0.0 {
                normal = vec3_scale(normal, -1.0);
            }
            let uv_x = lateral / TRAIL_STRIP_WIDTH_M + 0.5;
            ring_pos.push(position);
            ring_nrm.push(normal);
            ring_uv.push([uv_x, travelled]);
            ring_clr.push(trail_vertex_color(point));
        }
    }
    let mut mesh = MeshData::default();
    for index in 0..samples.len() - 1 {
        let next = index + 1;
        let cross = cross_count;
        let base = index * cross;
        let base_next = next * cross;
        for col in 0..cross - 1 {
            let corners = [
                (
                    ring_pos[base + col],
                    ring_nrm[base + col],
                    ring_uv[base + col],
                    ring_clr[base + col],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                    ring_clr[base_next + col],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                    ring_clr[base + col + 1],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                    ring_clr[base_next + col],
                ),
                (
                    ring_pos[base_next + col + 1],
                    ring_nrm[base_next + col + 1],
                    ring_uv[base_next + col + 1],
                    ring_clr[base_next + col + 1],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                    ring_clr[base + col + 1],
                ),
            ];
            for (position, nrm, uv, color) in corners {
                mesh.positions.push(position);
                mesh.normals.push(nrm);
                mesh.uvs.push(uv);
                mesh.colors.push(color);
            }
        }
    }
    populate_tangents(&mut mesh);
    mesh
}

fn trail_profile(left_half: f32, right_half: f32) -> [(f32, f32); 9] {
    let shoulder = 0.14;
    let skirt = 0.30;
    [
        (-(left_half + skirt), TRAIL_CROSS_DROPS[0]),
        (-(left_half + shoulder), TRAIL_CROSS_DROPS[1]),
        (-left_half, TRAIL_CROSS_DROPS[2]),
        (-left_half * 0.5, TRAIL_CROSS_DROPS[3]),
        (0.0, TRAIL_CROSS_DROPS[4]),
        (right_half * 0.5, TRAIL_CROSS_DROPS[5]),
        (right_half, TRAIL_CROSS_DROPS[6]),
        (right_half + shoulder, TRAIL_CROSS_DROPS[7]),
        (right_half + skirt, TRAIL_CROSS_DROPS[8]),
    ]
}

fn smoothed_trail_edges(samples: &[CenterPoint]) -> Vec<(f32, f32)> {
    let mut distance = 0.0_f32;
    let mut raw = Vec::with_capacity(samples.len());
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            distance += vec3_len(vec3_sub(sample.position, samples[index - 1].position));
        }
        raw.push(raw_trail_edges(signed_curvature(samples, index), distance));
    }
    if raw.len() < 3 {
        return raw;
    }
    let source = raw.clone();
    for (index, edge) in raw.iter_mut().enumerate() {
        let mut left = 0.0;
        let mut right = 0.0;
        let mut weight = 0.0;
        let start = index.saturating_sub(2);
        let end = (index + 2).min(source.len() - 1);
        for (cursor, sample) in source.iter().enumerate().take(end + 1).skip(start) {
            let tap = 3.0 - (cursor as isize - index as isize).unsigned_abs() as f32;
            left += sample.0 * tap;
            right += sample.1 * tap;
            weight += tap;
        }
        *edge = (
            (left / weight).clamp(0.56, 0.82),
            (right / weight).clamp(0.56, 0.82),
        );
    }
    raw
}

fn raw_trail_edges(curvature: f32, distance_m: f32) -> (f32, f32) {
    let corner = (curvature.abs() / 0.035).clamp(0.0, 1.0);
    let base = 0.62 + corner * 0.02;
    let outside = corner * 0.14;
    let inside = corner * 0.02;
    let (mut left, mut right) = if curvature > 0.0 {
        (base - inside, base + outside)
    } else {
        (base + outside, base - inside)
    };
    let wander = 0.08 + corner * 0.02;
    left += wander * edge_wander(distance_m, 1.3);
    right += wander * edge_wander(distance_m, 4.9);
    (left.clamp(0.56, 0.82), right.clamp(0.56, 0.82))
}

fn edge_wander(distance_m: f32, seed: f32) -> f32 {
    let along = distance_m;
    let a = (along * 0.37 + seed).sin();
    let b = (along * 0.13 + seed * 1.7).sin();
    let c = (along * 0.71 + seed * 0.41).sin();
    a * b * 0.65 + c * 0.35
}

fn signed_curvature(samples: &[CenterPoint], index: usize) -> f32 {
    let prev = index.saturating_sub(1);
    let next = (index + 1).min(samples.len() - 1);
    if prev == next {
        return 0.0;
    }
    let before = flat_heading(samples[prev].tangent);
    let after = flat_heading(samples[next].tangent);
    let turn = before[0] * after[2] - before[2] * after[0];
    let run = vec3_len(vec3_sub(samples[prev].position, samples[next].position)).max(0.5);
    turn / run
}

fn flat_heading(tangent: [f32; 3]) -> [f32; 3] {
    vec3_normalize([tangent[0], 0.0, tangent[2]], FORWARD)
}

pub fn center_points_from_samples(samples: &[CenterSample]) -> Vec<CenterPoint> {
    samples
        .iter()
        .map(|s| CenterPoint {
            distance_m: s.distance_m,
            position: s.position,
            tangent: s.tangent,
        })
        .collect()
}

const BRANCH_SCATTER_CLEARANCE_M: f32 = 2.8;

fn keep_scatter_clear_of_branch_roads(field: &Field, x: f32, z: f32) -> bool {
    let branches = field.branch_roads();
    if branches.is_empty() {
        return true;
    }
    let max_half_w = branches
        .iter()
        .map(|branch| branch.branch.width_m * 0.5)
        .fold(0.0_f32, f32::max);
    if field.branch_road_distance(x, z) >= max_half_w + BRANCH_SCATTER_CLEARANCE_M {
        return true;
    }
    !branches.iter().any(|branch| {
        branch.distance_to_centerline(x, z)
            < branch.branch.width_m * 0.5 + BRANCH_SCATTER_CLEARANCE_M
    })
}

struct ClosedScatterBake<'a> {
    course: &'a Course,
    field: &'a Field,
    theme: &'a Theme,
    placed: &'a [PlacedLandmark],
}

impl ClosedScatterBake<'_> {
    fn layer_at_coord(
        &self,
        layer: &ScatterLayer,
        layer_index: usize,
        cx: i32,
        cz: i32,
    ) -> Option<PreparedScatterChunk> {
        let sites: Vec<ScatterSite> = self
            .placed
            .iter()
            .map(|site| ScatterSite {
                x: site.x,
                z: site.z,
                footprint_m: site.footprint_m,
                reveal_x: site.reveal_x,
                reveal_z: site.reveal_z,
            })
            .collect();
        let rules = CourseScatterRules::from_course(self.course);
        let mut instances =
            scenery::plan_chunk(self.field, self.theme, layer, cx, cz, &sites, Some(&rules));
        if !self.field.branch_roads().is_empty() {
            instances.retain(|inst| {
                keep_scatter_clear_of_branch_roads(self.field, inst.position[0], inst.position[2])
            });
        }
        if instances.is_empty() {
            return None;
        }
        Some(PreparedScatterChunk {
            cx,
            cz,
            layer_index,
            instances: instances
                .iter()
                .map(|i| ScatterInstance {
                    position: i.position,
                    yaw: i.yaw,
                    scale: i.scale,
                    slope: i.slope,
                })
                .collect(),
        })
    }

    fn scatter_at_coord(
        &self,
        cx: i32,
        cz: i32,
        layers: &[ScatterLayer],
    ) -> Vec<PreparedScatterChunk> {
        layers
            .iter()
            .enumerate()
            .filter_map(|(layer_index, layer)| self.layer_at_coord(layer, layer_index, cx, cz))
            .collect()
    }
}

/// Start-window chunk coords for a closed loop (`ChunkPlanner::prime` with lap wrap).
#[must_use]
pub fn closed_course_start_window_coords(
    course: &Course,
    rider_distance_m: f64,
    view_distance_m: u16,
) -> Vec<ChunkCoord> {
    let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("ride window planner config");
    planner.prime(course, rider_distance_m)
}

/// Meters for the synchronous title-ready terrain upload (smaller than ride lookahead).
///
/// Matches the pre–1280 m-lookahead startup window on Penguin Pass while the
/// live ride planner keeps the default corridor.
const SYNC_READY_RADIUS_M: f64 = 400.0;

/// Terrain/scatter uploaded synchronously at title ready (smaller than the ride window).
///
/// Chunks beyond this disk along the corridor stream in on the first ride
/// frames via [`ChunkPlanner::update`]. The live ride planner uses
/// [`PlannerConfig::from_view_distance_m`] from Settings → View distance.
#[must_use]
pub fn sync_ready_planner_config(ride_cfg: PlannerConfig) -> PlannerConfig {
    PlannerConfig {
        near_radius_m: SYNC_READY_RADIUS_M,
        lookahead_m: SYNC_READY_RADIUS_M,
        lookbehind_m: SYNC_READY_RADIUS_M * 0.5,
        ..ride_cfg
    }
}

pub fn closed_course_sync_ready_coords(course: &Course, rider_distance_m: f64) -> Vec<ChunkCoord> {
    let cfg = sync_ready_planner_config(PlannerConfig::default());
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("sync ready planner config");
    planner.prime(course, rider_distance_m)
}

/// Start-window terrain chunks for endless rides (same 400 m disk as closed title ready).
#[must_use]
pub fn endless_sync_ready_coords(
    route: &impl pp_world::Route,
    rider_distance_m: f64,
) -> Vec<ChunkCoord> {
    let cfg = sync_ready_planner_config(PlannerConfig::default());
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("sync ready planner config");
    planner.prime(route, rider_distance_m.max(0.0))
}

impl PreparedClosedWorld {
    /// Terrain mesh for one chunk from the prepared closed `Field` and `ground_plan`.
    #[must_use]
    pub fn terrain_chunk_at(&self, theme: &Theme, coord: ChunkCoord) -> PreparedChunkMesh {
        let (mesh, tris) = if let Some(chunk) = self
            .ground_plan
            .chunks
            .iter()
            .find(|c| c.cx == coord.x && c.cz == coord.z)
        {
            build_chunk_mesh(&self.field, theme, chunk, self.textured, self.trail)
        } else {
            build_field_chunk_mesh(&self.field, theme, coord.x, coord.z, self.textured)
        };
        PreparedChunkMesh {
            cx: coord.x,
            cz: coord.z,
            mesh,
            triangle_count: tris,
        }
    }

    /// Scatter plan for one chunk; matches entries in [`PreparedClosedWorld::scatter_chunks`].
    #[must_use]
    pub fn scatter_chunks_at(&self, theme: &Theme, coord: ChunkCoord) -> Vec<PreparedScatterChunk> {
        let bake = ClosedScatterBake {
            course: &self.course,
            field: &self.field,
            theme,
            placed: &self.placed,
        };
        bake.scatter_at_coord(coord.x, coord.z, &self.scatter_layers)
    }

    /// Corridor terrain chunks from [`pp_world::plan`] for the closed field.
    #[must_use]
    pub fn corridor_chunk_coords(&self) -> Vec<ChunkCoord> {
        self.ground_plan
            .chunks
            .iter()
            .map(|chunk| ChunkCoord {
                x: chunk.cx,
                z: chunk.cz,
            })
            .collect()
    }
}

pub fn plan_closed_scatter(
    course: &Course,
    field: &Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
    trail: bool,
    cancel: &AtomicBool,
) -> Result<(Vec<ScatterLayer>, Vec<PreparedScatterChunk>, ScatterReport), LoadError> {
    check_cancel(cancel)?;
    let layers = scenery::scatter_layers(theme, trail);
    let bake = ClosedScatterBake {
        course,
        field,
        theme,
        placed,
    };
    let mut chunks = Vec::new();
    let mut count = 0_i32;
    let mut checksum = 0_i64;
    let mut violations = 0_i32;
    for (layer_index, layer) in layers.iter().enumerate() {
        check_cancel(cancel)?;
        scenery::visit_chunks_public(field, layer.max_road_m, |cx, cz| {
            let Some(prepared) = bake.layer_at_coord(layer, layer_index, cx, cz) else {
                return;
            };
            for inst in &prepared.instances {
                count += 1;
                checksum = checksum.wrapping_add(instance_hash(
                    &layer.kind,
                    inst.position[0],
                    inst.position[1],
                    inst.position[2],
                ));
                if field.road(inst.position[0], inst.position[2]).0 < layer.min_road_m {
                    violations += 1;
                }
            }
            chunks.push(prepared);
        });
    }
    Ok((
        layers,
        chunks,
        ScatterReport {
            count,
            checksum,
            violations,
        },
    ))
}

/// Godot-free prefix through the ground plan; safe to finish on a worker thread.
pub struct ClosedPreparePrefix {
    pub course: Arc<Course>,
    pub theme: Theme,
    pub textured: bool,
    pub samples: Vec<CenterPoint>,
    pub field: Field,
    pub placed: Vec<PlacedLandmark>,
    pub ground: GroundPlan,
    pub trail: bool,
}

pub fn prepare_closed_world_prefix(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    prepare_landmarks: PrepareLandmarksFn,
) -> Result<ClosedPreparePrefix, LoadError> {
    let samples_godot = sample_centerline(&course);
    let samples = center_points_from_samples(&samples_godot);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(&course, &raw, &theme);
    field.set_branch_roads(&course);
    let mut placed = prepare_landmarks(&course, &mut field, &theme);
    placed.extend(crossing_water_landmarks(&course, &field));
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    let ground = plan(&field);
    let trail = course.is_trail();
    Ok(ClosedPreparePrefix {
        course,
        theme,
        textured,
        samples,
        field,
        placed,
        ground,
        trail,
    })
}

pub fn prepare_closed_world_continue(
    prefix: ClosedPreparePrefix,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedClosedWorld, LoadError> {
    check_cancel(cancel)?;
    progress.store(LoadStage::Meshes as u8, Ordering::Relaxed);
    let ClosedPreparePrefix {
        course,
        theme,
        textured,
        samples,
        field,
        placed,
        ground,
        trail,
    } = prefix;
    // Corridor terrain beyond [`closed_course_sync_ready_coords`] is built on demand.
    let far = if ground.far.triangles.is_empty() {
        None
    } else {
        Some(build_far_mesh(&field, &theme, &ground.far, textured))
    };
    let (horizon, mount_penguin, volcano_mesh, volcano_plume) = if theme.horizon.kind == "none" {
        (None, None, None, None)
    } else {
        check_cancel(cancel)?;
        let horizon = Some(build_horizon_mesh(&course, &field, &theme));
        let mount_penguin = plan_horizon_catalog(&course, &field, &theme);
        if theme.horizon.has_volcano {
            let (volcano, origin) = build_volcano_mesh(&course, &field);
            (
                horizon,
                None,
                Some(volcano),
                Some((build_volcano_plume_mesh(), origin)),
            )
        } else {
            (horizon, mount_penguin, None, None)
        }
    };
    let crossing_spans = crossing_travel_spans(&course);
    let mut road_runs = plan_road_runs(&course, &samples, &crossing_spans);
    let next_road_index = road_runs.iter().map(|run| run.index).max().unwrap_or(0) + 1;
    road_runs.extend(plan_branch_road_runs(
        &field,
        Some(&course),
        next_road_index,
    ));
    let rivers = plan_rivers(&course);
    let bridges = plan_bridges(&course, &field);
    let galleries = plan_gallery_placements(&course);
    // Huts (both authored pinned huts and the Penguin Pass fallback) now spawn via `landmarks::spawn`.
    let hut = None;
    let guard_rails = if trail {
        None
    } else {
        build_guard_rails_data(&course, &field)
    };
    let arch = if trail {
        None
    } else {
        Some(plan_arch(&course))
    };
    let posts = if trail {
        Vec::new()
    } else {
        plan_posts(&course, &field)
    };
    let mut furniture = if trail {
        Vec::new()
    } else {
        plan_zone_furniture(&course, &field, &crossing_spans, &placed)
    };
    if !trail {
        furniture.extend(plan_branch_road_furniture(&course, &field));
    }
    check_cancel(cancel)?;
    progress.store(LoadStage::Scenery as u8, Ordering::Relaxed);
    let scatter_layers = scenery::scatter_layers(&theme, trail);
    let window = closed_course_sync_ready_coords(&course, 0.0);
    let scatter_bake = ClosedScatterBake {
        course: &course,
        field: &field,
        theme: &theme,
        placed: &placed,
    };
    let mut scatter_chunks = Vec::new();
    for coord in &window {
        scatter_chunks.extend(scatter_bake.scatter_at_coord(coord.x, coord.z, &scatter_layers));
    }
    let chunks = Vec::new();
    let (count, checksum, violations) =
        scenery::recompute_checksum(&course, &field, &theme, &placed, trail);
    let scatter_report = ScatterReport {
        count,
        checksum,
        violations,
    };
    Ok(PreparedClosedWorld {
        course,
        field,
        ground_plan: ground,
        samples,
        placed,
        textured,
        trail,
        chunks,
        far,
        horizon,
        mount_penguin,
        volcano_mesh,
        volcano_plume,
        road_runs,
        rivers,
        bridges,
        galleries,
        hut,
        guard_rails,
        arch,
        posts,
        furniture,
        scatter_layers,
        scatter_chunks,
        scatter_report,
    })
}

pub fn prepare_closed_world(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
    prepare_landmarks: PrepareLandmarksFn,
) -> Result<PreparedClosedWorld, LoadError> {
    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let prefix = prepare_closed_world_prefix(course, theme, textured, prepare_landmarks)?;
    prepare_closed_world_continue(prefix, cancel, progress)
}

pub fn prepare_endless_world(
    route: Arc<EndlessRoute>,
    theme: Theme,
    textured: bool,
    rider_distance_m: f64,
    view_distance_m: u16,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedEndlessWorld, LoadError> {
    const FIELD_PAD_M: f64 = 192.0;
    const ENDLESS_PROFILE_M: f64 = 10_000.0;

    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
    let stream_bake_reach_m = cfg.lookahead_m as f32;
    let dist = rider_distance_m.max(0.0);
    let from_m = (dist - cfg.lookbehind_m - cfg.unload_margin_m - FIELD_PAD_M).max(0.0);
    let to_m = dist + cfg.lookahead_m + cfg.unload_margin_m + FIELD_PAD_M;
    let samples_godot = sample_path_window(route.as_ref(), from_m, to_m);
    let field = field_from_samples_streaming(&samples_godot, &theme, stream_bake_reach_m);
    let ground_plan = plan(&field);
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("endless ride planner config");
    let primed_coords = planner.prime(route.as_ref(), dist);

    check_cancel(cancel)?;
    progress.store(LoadStage::Meshes as u8, Ordering::Relaxed);
    let mut primed_chunks = Vec::new();
    for coord in &primed_coords {
        check_cancel(cancel)?;
        let (mesh, tris) = if let Some(chunk) = ground_plan
            .chunks
            .iter()
            .find(|c| c.cx == coord.x && c.cz == coord.z)
        {
            build_chunk_mesh(&field, &theme, chunk, textured, false)
        } else {
            build_field_chunk_mesh(&field, &theme, coord.x, coord.z, textured)
        };
        primed_chunks.push(PreparedChunkMesh {
            cx: coord.x,
            cz: coord.z,
            mesh,
            triangle_count: tris,
        });
    }

    let profile_godot = sample_path_window(route.as_ref(), 0.0, ENDLESS_PROFILE_M);
    let profile_points = center_points_from_samples(&profile_godot);

    let road_from = (dist - cfg.lookbehind_m - FIELD_PAD_M).max(0.0);
    let road_to = dist + cfg.lookahead_m + FIELD_PAD_M;
    let road_samples =
        center_points_from_samples(&sample_path_window(route.as_ref(), road_from, road_to));
    let road_runs = if road_samples.len() >= 2 {
        vec![PreparedRoadRun {
            kind: RoadRunKind::Asphalt,
            mesh: build_road_ribbon_data(&road_samples, RIBBON_WIDTH_M, None),
            index: 1,
            is_branch: false,
        }]
    } else {
        Vec::new()
    };

    check_cancel(cancel)?;
    progress.store(LoadStage::Scenery as u8, Ordering::Relaxed);
    let scatter_layers = theme.scatter.clone();
    let mut scatter_chunks = Vec::new();
    for coord in &primed_coords {
        check_cancel(cancel)?;
        for (layer_index, layer) in scatter_layers.iter().enumerate() {
            let instances = scenery::plan_chunk(&field, &theme, layer, coord.x, coord.z, &[], None);
            if instances.is_empty() {
                continue;
            }
            scatter_chunks.push(PreparedScatterChunk {
                cx: coord.x,
                cz: coord.z,
                layer_index,
                instances: instances
                    .iter()
                    .map(|i| ScatterInstance {
                        position: i.position,
                        yaw: i.yaw,
                        scale: i.scale,
                        slope: i.slope,
                    })
                    .collect(),
            });
        }
    }

    Ok(PreparedEndlessWorld {
        route,
        field,
        ground_plan,
        textured,
        primed_chunks,
        scatter_layers,
        scatter_chunks,
        road_runs,
        profile_points,
        primed_coords,
    })
}

#[must_use]
pub fn build_guard_rails_data(course: &Course, field: &Field) -> Option<MeshData> {
    struct RailPost {
        pos: [f32; 3],
        inward: [f32; 3],
    }

    let length = course.length_m();
    let mut posts: Vec<RailPost> = Vec::new();
    let mut distance = 0.0;
    while distance < length {
        if in_gallery_road_corridor(course, distance, 4.0) {
            distance += 4.0;
            continue;
        }
        let here = course.tangent_at(distance);
        let ahead = course.tangent_at(distance + 10.0);
        let turn = here[0] * ahead[2] - here[2] * ahead[0];
        let at = course.position_at(distance);
        let mut outward = [-here[2], 0.0, here[0]];
        let span = (outward[0] * outward[0] + outward[2] * outward[2]).sqrt();
        if span < 1.0e-4 {
            distance += 4.0;
            continue;
        }
        outward = vec3_scale(outward, 1.0 / span);
        let rail_side = if turn >= 0.0 {
            outward = vec3_scale(outward, -1.0);
            LandmarkSide::Left
        } else {
            LandmarkSide::Right
        };
        if !field.branch_road_clear_at_s(course, distance, rail_side)
            || zone_has_barrier_on_side(course, distance, rail_side)
        {
            distance += 4.0;
            continue;
        }
        let place = vec3_add([at[0], 0.0, at[2]], vec3_scale(outward, 3.85));
        let ground = field.height(place[0], place[2]);
        let drop = at[1] - ground;
        if turn.abs() > 0.045 || drop > 1.3 {
            posts.push(RailPost {
                pos: [place[0], ground, place[2]],
                inward: vec3_scale(outward, -1.0),
            });
        }
        distance += 4.0;
    }
    if posts.len() < 2 {
        return None;
    }

    // Matte alpine timber-and-steel curve barrier palette (sRGB, matching docs/art-direction.md).
    let post_colour = rail_hex_srgb(0x3F_46_52);
    let post_cap_colour = rail_hex_srgb(0x9A_76_54);
    let timber_colour = rail_hex_srgb(0x8C_6A_4A);
    let channel_colour = rail_hex_srgb(0x4A_52_5E);
    let rub_rail_colour = rail_hex_srgb(0x58_62_70);
    let reflector_backing = rail_hex_srgb(0x0B_12_20);
    let reflector_gold = rail_hex_srgb(0xFF_D1_66);

    let mut mesh = MeshData::default();
    let mut previous: Option<&RailPost> = None;
    for (index, post) in posts.iter().enumerate() {
        push_rail_post(
            &mut mesh,
            post.pos,
            post.inward,
            post_colour,
            post_cap_colour,
            index % 3 == 0,
            reflector_backing,
            reflector_gold,
        );
        if let Some(before) = previous {
            let gap = vec3_len(vec3_sub(before.pos, post.pos));
            let same_side = vec3_dot(before.inward, post.inward) > 0.3;
            if gap < 6.5 && same_side {
                let mid_inward = vec3_normalize(vec3_add(before.inward, post.inward), post.inward);
                push_rail_beam(
                    &mut mesh,
                    before.pos,
                    post.pos,
                    mid_inward,
                    timber_colour,
                    channel_colour,
                    rub_rail_colour,
                );
            }
        }
        previous = Some(post);
    }
    Some(mesh)
}

const fn rail_hex_srgb(hex: u32) -> [f32; 4] {
    [
        ((hex >> 16) & 0xFF) as f32 / 255.0,
        ((hex >> 8) & 0xFF) as f32 / 255.0,
        (hex & 0xFF) as f32 / 255.0,
        1.0,
    ]
}

fn push_rail_quad(
    mesh: &mut MeshData,
    p0: [f32; 3],
    p1: [f32; 3],
    p2: [f32; 3],
    p3: [f32; 3],
    color: [f32; 4],
) {
    // CW front faces when viewed from outside => (p2 - p0) x (p1 - p0) is outward.
    let normal = vec3_normalize(
        vec3_cross(vec3_sub(p2, p0), vec3_sub(p1, p0)),
        [0.0, 1.0, 0.0],
    );
    for vertex in [p0, p1, p2, p0, p2, p3] {
        mesh.positions.push(vertex);
        mesh.normals.push(normal);
        mesh.colors.push(color);
    }
}

/// Oriented box in right-handed basis `(u, [0,1,0], w)` where `u x up = w`.
#[allow(clippy::too_many_arguments)]
fn push_oriented_box(
    mesh: &mut MeshData,
    origin: [f32; 3],
    u: [f32; 3],
    w: [f32; 3],
    u_range: [f32; 2],
    y_range: [f32; 2],
    w_range: [f32; 2],
    color: [f32; 4],
) {
    let pt = |du: f32, dy: f32, dw: f32| -> [f32; 3] {
        [
            origin[0] + u[0] * du + w[0] * dw,
            origin[1] + dy,
            origin[2] + u[2] * du + w[2] * dw,
        ]
    };
    let [u0, u1] = u_range;
    let [y0, y1] = y_range;
    let [w0, w1] = w_range;

    let f0 = pt(u0, y0, w1);
    let f1 = pt(u0, y1, w1);
    let f2 = pt(u1, y1, w1);
    let f3 = pt(u1, y0, w1);
    let b0 = pt(u0, y0, w0);
    let b1 = pt(u0, y1, w0);
    let b2 = pt(u1, y1, w0);
    let b3 = pt(u1, y0, w0);

    push_rail_quad(mesh, f0, f1, f2, f3, color); // +w
    push_rail_quad(mesh, b3, b2, b1, b0, color); // -w
    push_rail_quad(mesh, f1, b1, b2, f2, color); // +y
    push_rail_quad(mesh, b0, f0, f3, b3, color); // -y
    push_rail_quad(mesh, f3, f2, b2, b3, color); // +u
    push_rail_quad(mesh, b0, b1, f1, f0, color); // -u
}

#[allow(clippy::too_many_arguments)]
fn push_rail_post(
    mesh: &mut MeshData,
    base: [f32; 3],
    inward: [f32; 3],
    post_color: [f32; 4],
    cap_color: [f32; 4],
    has_reflector: bool,
    reflector_backing: [f32; 4],
    reflector_gold: [f32; 4],
) {
    // Right-handed basis: u = inward (toward road), up = +Y, w = u x up.
    let u = vec3_normalize([inward[0], 0.0, inward[2]], [1.0, 0.0, 0.0]);
    let w = vec3_cross(u, [0.0, 1.0, 0.0]);

    // Deep-rooted sturdy dark iron/slate post: -0.75 m into the slope up to +0.82 m.
    push_oriented_box(
        mesh,
        base,
        u,
        w,
        [-0.065, 0.065],
        [-0.75, 0.82],
        [-0.065, 0.065],
        post_color,
    );
    // Warm timber cap block topping the post.
    push_oriented_box(
        mesh,
        base,
        u,
        w,
        [-0.082, 0.082],
        [0.82, 0.875],
        [-0.082, 0.082],
        cap_color,
    );

    if has_reflector {
        // Road-facing reflector tab mounted proud of the upper guard beam channel.
        push_oriented_box(
            mesh,
            base,
            u,
            w,
            [0.128, 0.148],
            [0.605, 0.715],
            [-0.065, 0.065],
            reflector_backing,
        );
        push_oriented_box(
            mesh,
            base,
            u,
            w,
            [0.148, 0.162],
            [0.625, 0.695],
            [-0.048, 0.048],
            reflector_gold,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn push_rail_strip(
    mesh: &mut MeshData,
    from: [f32; 3],
    to: [f32; 3],
    side: [f32; 3],
    d_min: f32,
    d_max: f32,
    y0: f32,
    y1: f32,
    color: [f32; 4],
) {
    let pt = |base: [f32; 3], d: f32, y: f32| -> [f32; 3] {
        [base[0] + side[0] * d, base[1] + y, base[2] + side[2] * d]
    };

    // Basis (u = side, v = +Y, w = -along) is right-handed because side = along x up.
    // `from` sits at +w and `to` sits at -w.
    let f0 = pt(from, d_min, y0);
    let f1 = pt(from, d_min, y1);
    let f2 = pt(from, d_max, y1);
    let f3 = pt(from, d_max, y0);
    let t0 = pt(to, d_min, y0);
    let t1 = pt(to, d_min, y1);
    let t2 = pt(to, d_max, y1);
    let t3 = pt(to, d_max, y0);

    push_rail_quad(mesh, f0, f1, f2, f3, color); // from cap (+w)
    push_rail_quad(mesh, t3, t2, t1, t0, color); // to cap (-w)
    push_rail_quad(mesh, f1, t1, t2, f2, color); // top (+y)
    push_rail_quad(mesh, t0, f0, f3, t3, color); // bottom (-y)
    push_rail_quad(mesh, f3, f2, t2, t3, color); // +side
    push_rail_quad(mesh, t0, t1, f1, f0, color); // -side
}

fn push_rail_beam(
    mesh: &mut MeshData,
    from: [f32; 3],
    to: [f32; 3],
    inward: [f32; 3],
    timber_color: [f32; 4],
    channel_color: [f32; 4],
    rub_rail_color: [f32; 4],
) {
    let mut along = vec3_sub(to, from);
    along[1] = 0.0;
    let length = vec3_len(along);
    if length < 0.2 {
        return;
    }
    along = vec3_scale(along, 1.0 / length);
    // side = along x up; (side, up, -along) is right-handed.
    let side = [-along[2], 0.0, along[0]];
    let in_sign = if vec3_dot(inward, side) >= 0.0 {
        1.0_f32
    } else {
        -1.0_f32
    };
    let span = |near_in: f32, far_in: f32| -> (f32, f32) {
        let a = near_in * in_sign;
        let b = far_in * in_sign;
        if a <= b { (a, b) } else { (b, a) }
    };

    // Upper timber flange (y = 0.70..0.78 m, 0.11 m thick on the road-facing side).
    let (d0, d1) = span(0.02, 0.13);
    push_rail_strip(mesh, from, to, side, d0, d1, 0.70, 0.78, timber_color);
    // Recessed middle dark steel shadow channel (y = 0.62..0.70 m, 2.5 cm recessed).
    let (c0, c1) = span(0.02, 0.105);
    push_rail_strip(mesh, from, to, side, c0, c1, 0.62, 0.70, channel_color);
    // Lower timber flange (y = 0.54..0.62 m, 0.11 m thick).
    push_rail_strip(mesh, from, to, side, d0, d1, 0.54, 0.62, timber_color);
    // Slim lower steel rub-rail bar centred at y = 0.34 m.
    let (r0, r1) = span(0.04, 0.10);
    push_rail_strip(mesh, from, to, side, r0, r1, 0.30, 0.38, rub_rail_color);
}

#[cfg(test)]
mod road_run_tests {
    use std::str::FromStr;

    use super::*;
    use pp_course::Course;

    fn synthetic_samples(step_m: f64, to_m: f64) -> Vec<CenterPoint> {
        let mut points = Vec::new();
        let mut distance_m = 0.0_f64;
        while distance_m <= to_m + 1.0e-6 {
            points.push(CenterPoint {
                distance_m,
                position: [distance_m as f32, 0.0, 0.0],
                tangent: [1.0, 0.0, 0.0],
            });
            distance_m += step_m;
        }
        points
    }

    const ROAD_VERTS_PER_SEG: usize = (ROAD_CROSS_SECTION.len() - 1) * 6;

    fn ribbon_boundary_left(mesh: &MeshData, end: bool) -> [f32; 3] {
        if end {
            let base = mesh.positions.len() - ROAD_VERTS_PER_SEG;
            mesh.positions[base + 1]
        } else {
            mesh.positions[0]
        }
    }

    fn ribbon_boundary_right(mesh: &MeshData, end: bool) -> [f32; 3] {
        if end {
            let base = mesh.positions.len() - 6;
            mesh.positions[base + 4]
        } else {
            mesh.positions[ROAD_VERTS_PER_SEG - 1]
        }
    }

    fn positions_close(left: [f32; 3], right: [f32; 3]) -> bool {
        (0..3).all(|axis| (left[axis] - right[axis]).abs() < 1.0e-4)
    }

    fn circle_course(radius_m: f64) -> Course {
        let lap = radius_m * std::f64::consts::TAU;
        let json = serde_json::json!({
            "name": "Bank test loop",
            "kind": "road",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius_m, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": lap, "grade_pct": 0.0}],
        });
        Course::from_str(&json.to_string()).expect("loop")
    }

    fn tiny_loop_json() -> serde_json::Value {
        let radius = 40.0;
        let length = radius * std::f64::consts::TAU;
        serde_json::json!({
            "name": "Tiny",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
        })
    }

    #[test]
    fn smoothed_road_bank_is_flat_on_gravel_and_corners_on_smooth() {
        let lap = {
            let course = Course::from_str(&tiny_loop_json().to_string()).expect("tiny loop");
            course.length_m()
        };
        let mut gravel = tiny_loop_json();
        gravel.as_object_mut().unwrap().insert(
            "surfaces".to_owned(),
            serde_json::json!([{
                "start_m": 0.0,
                "length_m": lap,
                "surface": "gravel"
            }]),
        );
        let gravel_course = Course::from_str(&gravel.to_string()).expect("gravel loop");
        assert_eq!(smoothed_road_bank_rad(&gravel_course, lap * 0.25), 0.0);
        let course = circle_course(200.0);
        let loop_len = course.length_m();
        let forward = smoothed_road_bank_rad(&course, loop_len * 0.25);
        assert!(
            forward.abs() > 0.02,
            "smooth asphalt banks on curve {forward}"
        );
        let reversed = course.reversed();
        let mirrored = smoothed_road_bank_rad(&reversed, loop_len * 0.25);
        assert!(
            forward * mirrored < 0.0,
            "reversed course flips bank sign ({forward} vs {mirrored})"
        );
    }

    #[test]
    fn smoothed_road_bank_fades_at_crossing_and_gallery() {
        let radius = 40.0_f64;
        let lap = radius * std::f64::consts::TAU;
        let json = serde_json::json!({
            "name": "Bank fade",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": lap, "grade_pct": 0.0}],
            "crossings": [{
                "start_m": 80.0,
                "length_m": 20.0,
                "drop_m": 4.0,
                "surface": "wooden-boards"
            }],
            "galleries": [{"start_m": 150.0, "length_m": 40.0, "kind": "rock-tunnel"}],
        });
        let course = Course::from_str(&json.to_string()).expect("fade course");
        assert_eq!(smoothed_road_bank_rad(&course, 90.0), 0.0);
        assert_eq!(smoothed_road_bank_rad(&course, 170.0), 0.0);
    }

    #[test]
    fn gallery_mounds_for_avalanche_gallery_match_exact_span_and_alpine_peak() {
        let json = serde_json::json!({
            "name": "Avalanche gallery mound",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 400.0}],
            "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 8.0}],
            "galleries": [
                {"start_m": 60.0, "length_m": 72.0, "kind": "avalanche-gallery", "open_side": "right"},
                {"start_m": 220.0, "length_m": 48.0, "kind": "avalanche-gallery", "open_side": "left"}
            ]
        });
        let course = Course::from_str(&json.to_string()).expect("gallery course");
        let mounds = gallery_mounds_for_course(&course);
        assert_eq!(mounds.len(), 2);
        assert_eq!(mounds[0].cliff_side, -1);
        assert!((mounds[0].half_length_m - 36.0).abs() < 1.0e-4);
        assert!((mounds[0].peak_height_m - 16.5).abs() < 1.0e-4);
        assert_eq!(mounds[1].cliff_side, 1);
        assert!((mounds[1].half_length_m - 24.0).abs() < 1.0e-4);
        assert!((mounds[1].peak_height_m - 16.5).abs() < 1.0e-4);
    }

    #[test]
    fn plan_road_runs_splits_road_surfaces_with_shared_boundaries() {
        let radius = 40.0;
        let lap_m = radius * std::f64::consts::TAU;
        let seg = 20.0_f64;
        let json = serde_json::json!({
            "name": "Surface mix",
            "kind": "road",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": lap_m, "grade_pct": 0.0}],
            "surfaces": [
                {"start_m": 0.0, "length_m": seg, "surface": "smooth"},
                {"start_m": seg, "length_m": seg, "surface": "cobblestones-hard"},
                {"start_m": 2.0 * seg, "length_m": seg, "surface": "cobblestones-soft"},
                {"start_m": 3.0 * seg, "length_m": seg, "surface": "brick-road"},
                {"start_m": 4.0 * seg, "length_m": seg, "surface": "gravel"},
                {"start_m": 5.0 * seg, "length_m": seg, "surface": "off-road"}
            ]
        });
        let course = Course::from_str(&json.to_string()).expect("road course");
        assert!(course.length_m() + 1.0e-6 >= 6.0 * seg);
        assert_eq!(course.surface_at(10.0), Some(RoadSurface::Smooth));
        assert_eq!(course.surface_at(25.0), Some(RoadSurface::CobblestonesHard));
        assert_eq!(course.surface_at(110.0), Some(RoadSurface::OffRoad));
        // Spacing must stay below `SAMPLE_GAP_M` so successive samples are not treated as gaps.
        let samples = synthetic_samples(2.0, 6.0 * seg);
        let runs = plan_road_runs(&course, &samples, &[]);
        let kinds: Vec<_> = runs.iter().map(|run| run.kind).collect();
        assert_eq!(
            kinds,
            vec![
                RoadRunKind::Asphalt,
                RoadRunKind::Cobble,
                RoadRunKind::Brick,
                RoadRunKind::RoadGravel,
                RoadRunKind::RoadDirt,
            ]
        );
        for pair in runs.windows(2) {
            let left_end = ribbon_boundary_left(&pair[0].mesh, true);
            let right_start = ribbon_boundary_left(&pair[1].mesh, false);
            assert!(
                positions_close(left_end, right_start),
                "shared left boundary {:?} vs {:?}",
                left_end,
                right_start
            );
            let left_end_r = ribbon_boundary_right(&pair[0].mesh, true);
            let right_start_r = ribbon_boundary_right(&pair[1].mesh, false);
            assert!(
                positions_close(left_end_r, right_start_r),
                "shared right boundary {:?} vs {:?}",
                left_end_r,
                right_start_r
            );
        }
    }

    #[test]
    fn road_ribbon_banked_carriageway_on_tilted_plane_no_v_crown() {
        let course = circle_course(200.0);
        let loop_len = course.length_m();
        let d = loop_len * 0.25;
        let at = course.position_at(d);
        let tangent = course.tangent_at(d);
        let samples = vec![
            CenterPoint {
                distance_m: d,
                position: [at[0], at[1] + 0.08, at[2]],
                tangent: [tangent[0], tangent[1], tangent[2]],
            },
            CenterPoint {
                distance_m: d + 2.0,
                position: {
                    let p = course.position_at(d + 2.0);
                    [p[0], p[1] + 0.08, p[2]]
                },
                tangent: {
                    let t = course.tangent_at(d + 2.0);
                    [t[0], t[1], t[2]]
                },
            },
        ];
        let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, Some(&course));
        let bank = smoothed_road_bank_rad(&course, d);
        assert!(bank.abs() > 0.02, "expect non-zero bank on curve {bank}");
        let sin_b = bank.sin();
        let center_y = samples[0].position[1];
        for (pos, uv) in mesh.positions.iter().zip(&mesh.uvs) {
            let u = uv[0];
            if (u - 1.5 / 9.0).abs() > 1.0e-4 && (u - 7.5 / 9.0).abs() > 1.0e-4 {
                continue;
            }
            let lateral = (u - 0.5) * RIBBON_WIDTH_M;
            let expect_y = center_y - lateral * sin_b;
            assert!(
                (pos[1] - expect_y).abs() < 1.0e-3,
                "u={u}: y={} expect {expect_y} (bank {bank})",
                pos[1]
            );
        }
    }

    #[test]
    fn road_ribbon_carriageway_flat_and_outer_skirts_buried() {
        let samples = synthetic_samples(2.0, 10.0);
        let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, None);
        assert_eq!(mesh.positions.len(), 5 * ROAD_VERTS_PER_SEG);
        assert_eq!(mesh.tangents.len(), mesh.positions.len() * 4);
        let mut saw_carriageway = false;
        let mut saw_skirt = false;
        for ((pos, nrm), uv) in mesh.positions.iter().zip(&mesh.normals).zip(&mesh.uvs) {
            let from_center = (uv[0] - 0.5).abs();
            if from_center <= 1.0 / 3.0 + 1.0e-4 {
                saw_carriageway = true;
                assert!(
                    pos[1].abs() < 1.0e-5,
                    "carriageway drop at u={}: {}",
                    uv[0],
                    pos[1]
                );
                assert!(
                    (nrm[1] - 1.0).abs() < 1.0e-5,
                    "carriageway normal not flat up at u={}: {:?}",
                    uv[0],
                    nrm
                );
            }
            if from_center >= 0.499 {
                saw_skirt = true;
                assert!(
                    pos[1] < -ROAD_BED_CLEARANCE_M - 0.04,
                    "outer skirt should bury below terrain bed: y={}",
                    pos[1]
                );
            }
        }
        assert!(saw_carriageway && saw_skirt);
    }

    fn ribbon_carriageway_center(mesh: &MeshData, seg_index: usize, end_of_seg: bool) -> [f32; 3] {
        // Strip index 2 is the flat carriageway connecting cross-section verts 2 (-3 m) and 3 (+3 m).
        let strip_base = seg_index * ROAD_VERTS_PER_SEG + 2 * 6;
        let (left, right) = if end_of_seg {
            (
                mesh.positions[strip_base + 1],
                mesh.positions[strip_base + 4],
            )
        } else {
            (mesh.positions[strip_base], mesh.positions[strip_base + 2])
        };
        [
            (left[0] + right[0]) * 0.5,
            (left[1] + right[1]) * 0.5,
            (left[2] + right[2]) * 0.5,
        ]
    }

    #[test]
    fn plan_road_runs_seals_penguin_pass_crossings_with_under_deck_tuck() {
        let course = Course::penguin_pass();
        let spans = crossing_travel_spans(&course);
        assert_eq!(spans.len(), 4);

        // Test both exact centerline sampling and uniform 2 m sampling without crossing endpoints.
        let exact_samples = center_points_from_samples(&sample_centerline(&course));
        let mut uniform_samples = Vec::new();
        let mut d = 0.0;
        while d < course.length_m() {
            uniform_samples.push(center_point_at(&course, d, 0.0));
            d += 2.0;
        }
        uniform_samples.push(center_point_at(&course, course.length_m(), 0.0));

        for samples in [exact_samples, uniform_samples] {
            let runs = plan_road_runs(&course, &samples, &spans);
            for &(start, end) in &spans {
                let expected_entry_flush = center_point_at(&course, start, 0.0).position;
                let expected_entry_tuck =
                    center_point_at(&course, start + CROSSING_TUCK_M, CROSSING_TUCK_DROP_M)
                        .position;
                let expected_exit_tuck =
                    center_point_at(&course, end - CROSSING_TUCK_M, CROSSING_TUCK_DROP_M).position;
                let expected_exit_flush = center_point_at(&course, end, 0.0).position;

                let has_entry = runs.iter().any(|run| {
                    let segs = run.mesh.positions.len() / ROAD_VERTS_PER_SEG;
                    if segs == 0 {
                        return false;
                    }
                    let tip = ribbon_carriageway_center(&run.mesh, segs - 1, true);
                    let flush = ribbon_carriageway_center(&run.mesh, segs - 1, false);
                    positions_close(tip, expected_entry_tuck)
                        && positions_close(flush, expected_entry_flush)
                });
                assert!(
                    has_entry,
                    "missing sealed pre-crossing run at start={start:.2}"
                );

                let has_exit = runs.iter().any(|run| {
                    let segs = run.mesh.positions.len() / ROAD_VERTS_PER_SEG;
                    if segs == 0 {
                        return false;
                    }
                    let tip = ribbon_carriageway_center(&run.mesh, 0, false);
                    let flush = ribbon_carriageway_center(&run.mesh, 0, true);
                    positions_close(tip, expected_exit_tuck)
                        && positions_close(flush, expected_exit_flush)
                });
                assert!(has_exit, "missing sealed post-crossing run at end={end:.2}");
            }
        }
    }
}

#[cfg(test)]
mod trail_mesh_tests {
    use pp_ground::snapped_edge_height;

    #[test]
    fn trail_ribbon_emits_tread_vertex_colors() {
        use super::*;
        let samples = [
            CenterPoint {
                distance_m: 0.0,
                position: [0.0, 1.0, 0.0],
                tangent: [0.0, 0.0, -1.0],
            },
            CenterPoint {
                distance_m: 4.0,
                position: [0.0, 1.0, -4.0],
                tangent: [0.0, 0.0, -1.0],
            },
        ];
        let mesh = build_trail_ribbon_data(&samples, TRAIL_WIDTH_M);
        assert_eq!(mesh.colors.len(), mesh.positions.len());
        assert!(
            mesh.colors.iter().any(|c| c[0] == 1.0),
            "expected rideable tread vertices with tread_weight 1.0"
        );
        assert!(
            mesh.colors.iter().any(|c| c[0] == 0.0),
            "expected outer skirt vertices with tread_weight 0.0"
        );
    }

    #[test]
    fn snapped_trail_border_follows_the_coarse_edge() {
        let cell = 4.0_f32;
        let h0 = 18.0_f32;
        let h1 = 22.0_f32;
        let div = 4_i32;
        let fine_cell = cell / div as f32;
        for fz in 0..=div {
            let snapped = snapped_edge_height(h0, h1, fz as f32 * fine_cell, 0.0, cell);
            let chord = h0 + (h1 - h0) * (fz as f32 / div as f32);
            assert!(
                (snapped - chord).abs() < 1.0e-4,
                "fz {fz}: snapped {snapped} vs chord {chord}"
            );
        }
    }

    #[test]
    fn alpine_horizon_stays_strictly_outside_course_radius() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let theme =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let mesh = build_horizon_mesh(&course, &field, &theme);
        assert!(!mesh.positions.is_empty());
        for pos in &mesh.positions {
            let r = (pos[0] - cx).hypot(pos[2] - cz);
            assert!(
                r >= bound_r + 480.0,
                "horizon vertex at r={r:.1} encroaches inside course radius {bound_r:.1}"
            );
        }
    }

    #[test]
    fn mount_penguin_embeds_into_alpine_mountain_flank() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let desert =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        assert!(plan_mount_penguin(&course, &field, &desert).is_none());

        let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
        assert_eq!(mount.hero_id, "pp_mount_penguin");
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let r = (mount.position[0] - cx).hypot(mount.position[2] - cz);
        assert!(
            r >= bound_r + ALPINE_HORIZON_INNER_PAD_M,
            "mount penguin at r={r:.1} is inside horizon inner ring"
        );
        // Front apron (`-240.15 m` local Z) must stay outside the inner horizon rim.
        assert!(
            r - 240.15 * mount.scale >= bound_r + ALPINE_HORIZON_INNER_PAD_M - 15.0,
            "mount penguin front apron encroaches inside horizon inner rim (r={r:.1}, scale={:.2})",
            mount.scale
        );
        assert!(
            (4.2..=4.6).contains(&mount.scale),
            "scale {} out of heroic range",
            mount.scale
        );
        let ground = field.height(mount.position[0], mount.position[2]);
        // Buried `-100 m` concave bedrock apron must extend well below ground (zero floating gap).
        let apron_bottom = mount.position[1] - MOUNT_PENGUIN_APRON_DEPTH_M * mount.scale;
        assert!(
            apron_bottom <= ground - MOUNT_PENGUIN_BURY_MARGIN_M + 0.01,
            "mount penguin apron bottom {apron_bottom:.1} should stay buried >= 40 m below ground {ground:.1}"
        );
        // Crown (`+226 m` local Y) rises commandingly above the alpine range.
        let summit_y = mount.position[1] + 226.0 * mount.scale;
        assert!(
            summit_y >= ground + 1_300.0,
            "mount penguin summit {summit_y:.1} should tower above ground {ground:.1}"
        );
        // Procedural horizon ridge dips into a low (~160..240 m) saddle cradle directly
        // in front of Mount Penguin (`±0.22 rad`) while flanking alpine peaks rise tall.
        let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
        let mut cradle_max = 0.0_f32;
        for step in 0..=24 {
            let radial = step as f32 / 24.0;
            for offset in [-0.20_f32, 0.0, 0.20] {
                cradle_max = cradle_max.max(alpine_peak_envelope(
                    mount_bearing + offset,
                    radial,
                    Some(mount_bearing),
                ));
            }
        }
        assert!(
            (150.0..=245.0).contains(&cradle_max),
            "mount penguin saddle cradle max height {cradle_max:.1} should stay within 150..=245 m"
        );
        let mut flank_max = 0.0_f32;
        for index in 0..ALPINE_HORIZON_PEAKS {
            let peak_a = alpine_peak_angle(index);
            if wrap_angle_delta(peak_a, mount_bearing).abs() >= 0.40 {
                flank_max = flank_max.max(alpine_peak_envelope(peak_a, 0.50, Some(mount_bearing)));
            }
        }
        assert!(
            flank_max >= 420.0,
            "flanking alpine peaks should stay tall ({flank_max:.1} m)"
        );
        // Mount Penguin sits squarely down the Km 0 forward sightline.
        let start = course.position_at(0.0);
        let tangent = course.tangent_at(0.0);
        let tlen = tangent[0].hypot(tangent[2]).max(1.0e-5);
        let to_mp_x = mount.position[0] - start[0];
        let to_mp_z = mount.position[2] - start[2];
        let to_mp_len = to_mp_x.hypot(to_mp_z).max(1.0e-5);
        let sight_dot = (tangent[0] * to_mp_x + tangent[2] * to_mp_z) / (tlen * to_mp_len);
        assert!(
            sight_dot > 0.999,
            "mount penguin should frame straight down Km 0 village sightline (dot={sight_dot:.4})"
        );
        // Local `-Z` (hero 3/4 penguin portrait) aims cleanly toward the Km 0 / course-center midpoint.
        let target_x = start[0] * 0.5 + cx * 0.5 - mount.position[0];
        let target_z = start[2] * 0.5 + cz * 0.5 - mount.position[2];
        let target_len = target_x.hypot(target_z).max(1.0e-5);
        let (sin_y, cos_y) = mount.yaw.sin_cos();
        let face_dot = ((-sin_y) * target_x + (-cos_y) * target_z) / target_len;
        assert!(
            face_dot > 0.999,
            "mount penguin local -Z should face valley/viaduct midpoint (dot={face_dot:.4})"
        );
    }

    #[test]
    fn alpine_massifs_ring_the_course_in_two_depth_bands_and_clear_mount_penguin() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let desert =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        assert!(plan_alpine_massifs(&course, &field, &desert, None).is_empty());

        let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
        let massifs = plan_alpine_massifs(&course, &field, &alpine, Some(&mount));
        assert!(
            (16..=20).contains(&massifs.len()),
            "expected 16..=20 alpine massifs, got {}",
            massifs.len()
        );
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
        let mut inner = 0usize;
        let mut outer = 0usize;
        for massif in &massifs {
            let r = (massif.position[0] - cx).hypot(massif.position[2] - cz);
            assert!(
                r >= bound_r + 650.0,
                "massif {} at r={r:.1} encroaches too close to course radius {bound_r:.1}",
                massif.prop_id
            );
            let bearing = (massif.position[2] - cz).atan2(massif.position[0] - cx);
            assert!(
                wrap_angle_delta(bearing, mount_bearing).abs() >= HORIZON_HERO_CLEAR_RAD,
                "massif {} at bearing {bearing:.2} blocks Mount Penguin bearing {mount_bearing:.2}",
                massif.prop_id
            );
            if r <= bound_r + 1_200.0 {
                inner += 1;
                assert!(
                    (1.35..=2.15).contains(&massif.scale),
                    "inner massif scale {} out of range",
                    massif.scale
                );
            } else {
                outer += 1;
                assert!(
                    (2.10..=3.60).contains(&massif.scale),
                    "outer massif scale {} out of range",
                    massif.scale
                );
            }
        }
        assert!((8..=10).contains(&inner), "inner ring count {inner}");
        assert!((8..=10).contains(&outer), "outer ring count {outer}");
    }

    #[test]
    fn horizon_catalog_plans_generic_hero_id_and_massifs_without_hero() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let mut alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");

        alpine.horizon.hero_id = "pp_jungle_hero_peak".to_string();
        alpine.horizon.hero_scale = 3.8;
        alpine.horizon.bearing_rad = 1.2;
        let generic = plan_mount_penguin(&course, &field, &alpine).expect("generic hero");
        assert_eq!(generic.hero_id, "pp_jungle_hero_peak");
        assert!(
            (3.6..=4.0).contains(&generic.scale),
            "generic hero scale {}",
            generic.scale
        );

        alpine.horizon.hero_id = String::new();
        assert!(plan_mount_penguin(&course, &field, &alpine).is_none());
        let massifs_only = plan_horizon_catalog(&course, &field, &alpine).expect("massifs only");
        assert!(massifs_only.hero_id.is_empty());
        assert!(
            !massifs_only.massifs.is_empty(),
            "massif rings should plan without a hero mesh"
        );
    }

    #[test]
    fn chunk_mesh_encodes_finite_road_dist_and_concavity_uvs() {
        use super::*;
        let raw: Vec<[f32; 3]> = (0..64).map(|i| [i as f32 * 4.0, 10.0, 24.0]).collect();
        let mut field = Field::new(&raw, 7);
        let theme =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        field.use_relief(theme.relief.clone(), theme.seed);
        field.set_snow_line(theme.relief.snow_line_m);

        let make_chunk = |cell: f32, steps: i32, with_skirt: bool| {
            let n = steps + 1;
            let mut heights = vec![0.0_f32; (n * n) as usize];
            for iz in 0..n {
                for ix in 0..n {
                    let x = ix as f32 * cell;
                    let z = iz as f32 * cell;
                    heights[(iz * n + ix) as usize] = field.height(x, z);
                }
            }
            let skirts = if with_skirt {
                vec![Skirt {
                    x0: 0.0,
                    y0: heights[0],
                    z0: 0.0,
                    x1: cell,
                    y1: heights[1],
                    z1: 0.0,
                }]
            } else {
                Vec::new()
            };
            PlannedChunk {
                cx: 0,
                cz: 0,
                cell,
                steps,
                heights,
                sampled: vec![true; (n * n) as usize],
                skirts,
            }
        };

        // Coarse far chunk: O(1) road distance = 64.0
        let coarse = make_chunk(16.0, 8, false);
        let (coarse_mesh, _) = build_chunk_mesh(&field, &theme, &coarse, true, false);
        assert_eq!(coarse_mesh.uvs.len(), coarse_mesh.positions.len());
        for &[dist, conc] in &coarse_mesh.uvs {
            assert_eq!(dist, TERRAIN_ROAD_DIST_MAX_M);
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }

        // Fine near-road chunk: accurate road distance and concavity
        let fine = make_chunk(4.0, 32, false);
        let (fine_mesh, _) = build_chunk_mesh(&field, &theme, &fine, true, false);
        assert_eq!(fine_mesh.uvs.len(), fine_mesh.positions.len());
        assert!(
            fine_mesh.uvs.iter().any(|&[dist, _]| dist < 5.0),
            "expected near-road vertices with road_dist < 5 m"
        );
        for &[dist, conc] in &fine_mesh.uvs {
            assert!(dist.is_finite() && (0.0..=TERRAIN_ROAD_DIST_MAX_M).contains(&dist));
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }

        // Subdivided trail chunk with skirt: UVs stay aligned across base, fine quads, and skirts
        let trail_chunk = make_chunk(4.0, 32, true);
        let (trail_mesh, _) = build_chunk_mesh(&field, &theme, &trail_chunk, true, true);
        assert_eq!(trail_mesh.uvs.len(), trail_mesh.positions.len());
        assert!(
            trail_mesh.positions.len() > 33 * 33 + 4,
            "expected subdivided trail vertices to be emitted"
        );
        for &[dist, conc] in &trail_mesh.uvs {
            assert!(dist.is_finite() && (0.0..=TERRAIN_ROAD_DIST_MAX_M).contains(&dist));
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }
    }
}

#[cfg(test)]
mod river_and_bridge_tests {
    use std::str::FromStr;

    use super::*;
    use crate::terrain::crossing_travel_spans;
    use pp_course::Course;
    use pp_theme::Theme;

    fn line_course_json(extra: &str) -> String {
        format!(
            r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
        )
    }

    fn field_for(course: &Course) -> Field {
        let samples = sample_centerline(course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(course, &raw, &Theme::builtin());
        field.set_branch_roads(course);
        field
    }

    #[test]
    fn plan_rivers_builds_upward_ribbon_at_water_y() {
        let json = line_course_json(
            r#",
            "rivers": [{
                "id": "mill",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 40.0, "water_y": 8.0},
                    {"x": 120.0, "z": 40.0, "water_y": 8.5},
                    {"x": 240.0, "z": 40.0, "water_y": 9.0}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("river course");
        let rivers = plan_rivers(&course);
        assert_eq!(rivers.len(), 1);
        let mesh = &rivers[0].mesh;
        assert!(mesh.positions.len() >= 4, "expected a quad strip");
        assert_eq!(mesh.indices.len(), (mesh.positions.len() / 2 - 1) * 6);
        assert!(mesh.normals.iter().all(|n| n[1] > 0.99));
        let mid_index = mesh.positions.len() / 4;
        let y = mesh.positions[mid_index * 2][1];
        assert!((y - 8.25).abs() < 0.6, "water surface y={y}");
    }

    #[test]
    fn plan_rivers_emits_flat_water_table_when_water_table_y_is_set() {
        let json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "rivers": [{
                "id": "mill",
                "width_m": 16.0,
                "depth_m": 3.4,
                "points": [
                    {"x": 10.0, "z": 20.0, "water_y": -2.4},
                    {"x": 110.0, "z": 80.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("water table course");
        let rivers = plan_rivers(&course);
        assert_eq!(rivers.len(), 1);
        assert_eq!(rivers[0].id, "water_table");
        let mesh = &rivers[0].mesh;
        assert!(!mesh.positions.is_empty());
        assert!(!mesh.indices.is_empty());
        assert!(
            mesh.positions
                .iter()
                .all(|p| (p[1] - (-2.4)).abs() < 1.0e-5)
        );
        assert!(mesh.normals.iter().all(|n| n[1] > 0.99));
        let min_x = mesh
            .positions
            .iter()
            .map(|p| p[0])
            .fold(f32::INFINITY, f32::min);
        let max_x = mesh
            .positions
            .iter()
            .map(|p| p[0])
            .fold(f32::NEG_INFINITY, f32::max);
        let min_z = mesh
            .positions
            .iter()
            .map(|p| p[2])
            .fold(f32::INFINITY, f32::min);
        let max_z = mesh
            .positions
            .iter()
            .map(|p| p[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!((min_x - (-180.0)).abs() < 1.0e-3, "min_x={min_x}");
        assert!((max_x - 420.0).abs() < 1.0e-3, "max_x={max_x}");
        assert!((min_z - (-180.0)).abs() < 1.0e-3, "min_z={min_z}");
        assert!((max_z - 260.0).abs() < 1.0e-3, "max_z={max_z}");
    }

    #[test]
    fn build_chunk_mesh_skips_rock_tunnel_portal_hole_and_keeps_center_mountain() {
        let json = line_course_json(
            r#",
            "galleries": [{
                "kind": "rock-tunnel",
                "start_m": 28.0,
                "length_m": 72.0
            }]"#,
        );
        let course = Course::from_str(&json).expect("tunnel course");
        let theme = Theme::builtin();
        let field = field_for(&course);
        // Chunk (0, 0) spans x = 0..128 m, z = 0..128 m (road lies along +X at z = 0).
        // Tunnel spans x = 28..100 m, midpoint at x = 64 m, portals at x ≈ 31.5 m and 96.5 m.
        let cell = 4.0_f32;
        let steps = 32_i32;
        let n = steps + 1;
        let mut heights = Vec::with_capacity((n * n) as usize);
        for iz in 0..n {
            for ix in 0..n {
                heights.push(field.height(ix as f32 * cell, iz as f32 * cell));
            }
        }
        let chunk = PlannedChunk {
            cx: 0,
            cz: 0,
            cell,
            steps,
            heights,
            sampled: vec![true; (n * n) as usize],
            skirts: Vec::new(),
        };
        let (mesh, tris) = build_chunk_mesh(&field, &theme, &chunk, true, false);
        let full_tris = steps * steps * 2;
        assert!(
            tris > full_tris,
            "expected portal zone coarse quads to subdivide at 1 m resolution ({tris} vs coarse {full_tris})"
        );
        assert_eq!(tris as usize * 3, mesh.indices.len());
        assert!(
            field.in_tunnel_portal_hole(31.5, 1.5),
            "expected west tunnel doorway to lie inside portal hole"
        );

        // No emitted triangle centroid should land inside a tunnel portal hole,
        // while solid terrain triangles stay intact right beside the doorway
        // (behind the ±8.2 m stone wing-walls), right behind the headwall, and
        // over the tunnel center.
        let half_length_m = 72.0_f32 * 0.5 - 3.5;
        let mut saw_beside_doorway = false;
        let mut saw_behind_headwall = false;
        let mut saw_center_mountain = false;
        let (_, road_y) = field.road(64.0, 0.0);
        for tri in mesh.indices.as_chunks::<3>().0 {
            let p0 = mesh.positions[tri[0] as usize];
            let p1 = mesh.positions[tri[1] as usize];
            let p2 = mesh.positions[tri[2] as usize];
            let cx = (p0[0] + p1[0] + p2[0]) / 3.0;
            let cy = (p0[1] + p1[1] + p2[1]) / 3.0;
            let cz = (p0[2] + p1[2] + p2[2]) / 3.0;
            assert!(
                !field.in_tunnel_portal_hole(cx, cz),
                "triangle centroid ({cx:.1}, {cz:.1}) emitted inside portal hole"
            );
            let abs_along = (cx - 64.0).abs();
            if (abs_along - half_length_m).abs() <= 2.5
                && (5.5..=7.5).contains(&cz.abs())
                && cy >= road_y + 3.0
            {
                saw_beside_doorway = true;
            }
            if (abs_along - (half_length_m - 3.5)).abs() <= 1.0
                && cz.abs() <= 2.0
                && cy >= road_y + 7.0
            {
                saw_behind_headwall = true;
            }
            if (cx - 64.0).abs() <= 4.0 && cz.abs() <= 4.0 && cy >= road_y + 11.5 {
                saw_center_mountain = true;
            }
        }
        assert!(
            saw_beside_doorway,
            "expected solid terrain right beside doorway (|across| = 5.5..7.5 m behind ±8.2 m wing-walls)"
        );
        assert!(
            saw_behind_headwall,
            "expected solid terrain right behind headwall (abs_along ≈ half_length_m - 3.5 m, |across| <= 2 m)"
        );
        assert!(
            saw_center_mountain,
            "expected continuous real mountain terrain over tunnel center (x=64, z=0)"
        );
    }

    #[test]
    fn plan_bridges_uses_covered_and_truss_meshes_with_deck_heights() {
        for (style, prop, deck_h) in [
            ("covered-wood", "pp_bridge_covered", 3.0_f32),
            ("iron-truss", "pp_bridge_truss", 4.0_f32),
        ] {
            let json = line_course_json(&format!(
                r#",
            "crossings": [{{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.0,
                "surface": "wooden-boards",
                "style": "{style}"
            }}]"#
            ));
            let course = Course::from_str(&json).expect("crossing course");
            let field = field_for(&course);
            let bridges = plan_bridges(&course, &field);
            assert_eq!(bridges.len(), 1, "{style}");
            assert_eq!(bridges[0].prop_id, prop);
            let crossing = &course.crossings()[0];
            let span = crossing_span(&course, crossing, &field).expect("span");
            let pitch = span.pitch_rad;
            let expect_y = span.pos[1] + 0.08 - deck_h * pitch.cos();
            assert!(
                (bridges[0].position[1] - expect_y).abs() < 1.0e-3,
                "{prop} deck pivot y"
            );
        }
    }

    #[test]
    fn millbrook_rock_tunnel_gallery_distances_stay_on_tunnel_path() {
        let course = Course::millbrook_crossing();
        let pieces = plan_gallery_placements(&course);
        let rock_tunnel: Vec<_> = pieces
            .iter()
            .filter(|piece| {
                piece.prop_id == "pp_rock_tunnel_bay" || piece.prop_id == "pp_rock_tunnel_portal"
            })
            .collect();
        assert!(
            !rock_tunnel.is_empty(),
            "Millbrook should place rock tunnel galleries"
        );
        for piece in rock_tunnel {
            assert!(
                piece.distance_m > 2_100.0 && piece.distance_m < 2_220.0,
                "tunnel piece should map near ~2127–2199 m, got {}",
                piece.distance_m
            );
            assert!(
                (piece.distance_m - 4_512.0).abs() > 100.0,
                "XZ-nearest overpass snap would land near ~4512 m"
            );
        }
    }

    #[test]
    fn millbrook_bridge_travel_spans_match_crossings() {
        let course = Course::millbrook_crossing();
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        let crossings = course.crossings();
        assert_eq!(
            bridges.len(),
            crossings.len(),
            "one prepared bridge per crossing"
        );
        for (bridge, crossing) in bridges.iter().zip(crossings.iter()) {
            let start = course.crossing_travel_start(crossing);
            assert!((bridge.travel_start_m - start).abs() < 1.0e-6);
            assert!((bridge.travel_end_m - start - crossing.length_m).abs() < 1.0e-6);
        }
    }

    #[test]
    fn plan_bridges_skips_creek_pieces_on_authored_river() {
        let crossing_only = line_course_json(
            r#",
            "crossings": [{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }]"#,
        );
        let probe = Course::from_str(&crossing_only).expect("crossing layout");
        let probe_field = field_for(&probe);
        let span = crossing_span(&probe, &probe.crossings()[0], &probe_field).expect("span");
        let water_y = span.pos[1] - 0.5;
        let json = line_course_json(&format!(
            r#",
            "crossings": [{{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }}],
            "rivers": [{{
                "id": "brook",
                "width_m": 24.0,
                "depth_m": 2.0,
                "points": [
                    {{"x": {}, "z": {}, "water_y": {water_y}}},
                    {{"x": {}, "z": {}, "water_y": {water_y}}}
                ]
            }}]"#,
            span.pos[0] - 50.0,
            span.pos[2],
            span.pos[0] + 50.0,
            span.pos[2],
        ));
        let course = Course::from_str(&json).expect("river crossing");
        let field = field_for(&course);
        let crossing = &course.crossings()[0];
        let span = crossing_span(&course, crossing, &field).expect("span");
        assert!(crossing_over_authored_river(&field, &span));
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 1);
        assert!(bridges[0].water.is_empty());
    }

    #[test]
    fn plan_bridges_skips_creek_pieces_on_water_table_course() {
        let json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "crossings": [{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }]"#,
        );
        let course = Course::from_str(&json).expect("water table crossing");
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 1);
        assert!(bridges[0].water.is_empty());
    }

    #[test]
    fn plan_bridges_keeps_high_viaduct_gorge_water_on_water_table_course() {
        let json = r#"{
            "name": "Alpine water table + high viaduct",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1400.0}],
            "grade": [
                {"type": "hold", "length_m": 120.0, "grade_pct": 0.0},
                {"type": "hold", "length_m": 1000.0, "grade_pct": 10.0},
                {"type": "hold", "length_m": 280.0, "grade_pct": 0.0}
            ],
            "water_table_y": -1.55,
            "crossings": [
                {
                    "start_m": 40.0,
                    "length_m": 14.0,
                    "drop_m": 2.15,
                    "surface": "wooden-boards",
                    "style": "stone-arch"
                },
                {
                    "start_m": 1200.0,
                    "length_m": 44.0,
                    "drop_m": 26.0,
                    "surface": "smooth",
                    "style": "stone-arch"
                }
            ]
        }"#;
        let course = Course::from_str(json).expect("alpine water table course");
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 2);

        // Valley bridge sits at the water table (gorge floor ≈ -2.15 <= -1.55 + 2.0):
        // skip legacy modular creek props.
        assert!(
            bridges[0].water.is_empty(),
            "valley bridge near water_table_y should omit legacy creek water"
        );

        // Elevated mountain viaduct sits far above the valley water table
        // (deck ≈ +100 m, gorge floor ≈ +74 m >> -1.55 + 2.0): keep gorge stream pieces.
        assert_eq!(bridges[1].prop_id, "pp_viaduct");
        assert_eq!(
            bridges[1].water.len(),
            5,
            "elevated mountain viaduct must keep all 5 gorge stream pieces"
        );
        assert!(bridges[1].water.iter().all(|w| w.prop_id == "pp_creek"));
    }

    #[test]
    fn plan_zone_furniture_places_stone_walls_and_town_lamps() {
        let json = line_course_json(
            r#",
            "zones": [
                {
                    "id": "wall_lane",
                    "start_m": 20.0,
                    "end_m": 80.0,
                    "enclosure": "village-lane",
                    "furniture": "stone-wall"
                },
                {
                    "id": "lamps",
                    "start_m": 100.0,
                    "end_m": 160.0,
                    "furniture": "town-lamps"
                }
            ]"#,
        );
        let course = Course::from_str(&json).expect("zoned course");
        let field = field_for(&course);
        let spans = crossing_travel_spans(&course);
        let furniture = plan_zone_furniture(&course, &field, &spans, &[]);
        assert!(
            furniture.iter().any(|item| item.prop_id == "pp_stone_wall"),
            "expected stone wall segments"
        );
        let lamps: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_street_lamp")
            .collect();
        assert!(!lamps.is_empty(), "expected street lamps");
        assert!(
            lamps.len() <= furniture.len() / 2 + 2,
            "lamps should alternate one side at a time"
        );
    }

    #[test]
    fn plan_zone_furniture_open_right_puts_walls_on_left_only() {
        let json = line_course_json(
            r#",
            "zones": [{
                "id": "balcony",
                "start_m": 30.0,
                "end_m": 90.0,
                "enclosure": "open-right",
                "furniture": "parapet"
            }]"#,
        );
        let course = Course::from_str(&json).expect("open-right zone");
        let field = field_for(&course);
        let furniture = plan_zone_furniture(&course, &field, &[], &[]);
        assert!(!furniture.is_empty());
        for piece in &furniture {
            let dist = (piece.position[0] as f64).clamp(30.0, 89.0);
            let at = course.position_at(dist);
            let tangent = course.tangent_at(dist);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            let right_x = -tangent[2] / horiz;
            let right_z = tangent[0] / horiz;
            let side =
                (piece.position[0] - at[0]) * right_x + (piece.position[2] - at[2]) * right_z;
            assert!(
                side < 0.0,
                "parapet should sit on rider's left when open-right (side={side:.2})"
            );
        }
    }

    #[test]
    fn plan_zone_furniture_places_snow_fence_and_snow_poles_and_skips_hazards() {
        let json = line_course_json(
            r#",
            "zones": [
                {
                    "id": "windward_ridge",
                    "start_m": 10.0,
                    "end_m": 70.0,
                    "enclosure": "open",
                    "cut_side": "left",
                    "furniture": "snow-fence"
                },
                {
                    "id": "snow_bends",
                    "start_m": 80.0,
                    "end_m": 236.0,
                    "enclosure": "open-left",
                    "furniture": "snow-poles"
                }
            ],
            "crossings": [
                {"start_m": 30.0, "length_m": 16.0, "drop_m": 6.0, "surface": "wooden-boards", "style": "stone-arch"}
            ],
            "galleries": [
                {"start_m": 154.0, "length_m": 20.0, "open_side": "right", "kind": "avalanche-gallery"}
            ],
            "branch_roads": [
                {"at_m": 206.0, "side": "left", "angle_deg": 45.0, "length_m": 40.0, "width_m": 5.0}
            ]"#,
        );
        let course = Course::from_str(&json).expect("alpine furniture course");
        let field = field_for(&course);
        let spans = crossing_travel_spans(&course);
        let furniture = plan_zone_furniture(&course, &field, &spans, &[]);

        let fences: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_snow_fence")
            .collect();
        let poles: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_snow_pole_marker")
            .collect();
        assert!(!fences.is_empty(), "expected pp_snow_fence segments");
        assert!(!poles.is_empty(), "expected pp_snow_pole_marker poles");

        // `line_course_json` runs along +X (`tx = 1, tz = 0`, so `right = (0, 1)` = +Z).
        // With `cut_side: "left"`, snow fence sits strictly single-sided up on the left (-Z)
        // uphill bank at 7.8 m offset, chains at 6.0 m intervals, keeps scale 1.0, aligns
        // local Z parallel to +X, and leans local +X outward away from the road (-Z).
        for fence in &fences {
            let x = f64::from(fence.position[0]);
            assert!(
                !(26.0..=50.0).contains(&x),
                "snow fence at x={x:.1} should skip bridge crossing span"
            );
            assert!(
                (fence.position[2] - (-7.8)).abs() < 0.05,
                "snow fence should sit on left uphill bank at z=-7.8, got {:.2}",
                fence.position[2]
            );
            assert!(
                (fence.scale - 1.0).abs() < 1.0e-5,
                "snow fence scale should remain 1.0, got {}",
                fence.scale
            );
            let (sin_y, cos_y) = fence.yaw.sin_cos();
            // Local Z = (sin_y, cos_y) parallel to road tangent (+X = (1, 0)).
            assert!(
                sin_y.abs() > 0.999 && cos_y.abs() < 1.0e-3,
                "snow fence 6m Z-tile must run parallel to road (sin={sin_y:.3}, cos={cos_y:.3})"
            );
            // Local +X = (cos_y, -sin_y) leans away from road toward -Z (left verge outward).
            assert!(
                -sin_y < -0.999,
                "snow fence local +X lean must tilt away from road (-Z), got ({cos_y:.3}, {:.3})",
                -sin_y
            );
        }
        // Adjacent uninterrupted snow fence tiles space cleanly by 6.0 m.
        assert!(
            fences
                .windows(2)
                .any(|w| (w[1].position[0] - w[0].position[0] - 6.0).abs() < 0.05),
            "expected 6.0 m snow fence tile spacing"
        );

        // With `enclosure: "open-left"`, snow poles sit strictly single-sided on the outer/valley
        // left verge (-3.95 m) at slender 0.65 scale and airy 42.0 m spacing, skipping the
        // avalanche gallery (150..178 m) and the left branch road mouth (~206 m).
        let left_poles: Vec<_> = poles.iter().filter(|p| p.position[2] < 0.0).collect();
        let right_poles: Vec<_> = poles.iter().filter(|p| p.position[2] > 0.0).collect();
        assert!(
            !left_poles.is_empty(),
            "expected left valley-verge snow poles"
        );
        assert!(
            right_poles.is_empty(),
            "open-left snow poles must stay strictly single-sided on the valley verge"
        );
        for pole in &poles {
            let x = f64::from(pole.position[0]);
            assert!(
                !(150.0..=178.0).contains(&x),
                "snow pole at x={x:.1} should skip avalanche gallery corridor"
            );
            assert!(
                (pole.position[2] - (-3.95)).abs() < 0.05,
                "snow pole should sit at -3.95 m valley verge offset, got {:.2}",
                pole.position[2]
            );
            assert!(
                (pole.scale - 0.65).abs() < 1.0e-5,
                "snow pole scale should be slender 0.65, got {}",
                pole.scale
            );
            // Local -Z reflector plaque = (-sin_y, -cos_y) faces oncoming riders (-X).
            let (sin_y, cos_y) = pole.yaw.sin_cos();
            assert!(
                -sin_y < -0.999 && cos_y.abs() < 1.0e-3,
                "snow pole reflector (-Z) should face oncoming riders (-X)"
            );
        }
        // Left branch road at 206 m clears the left-side snow pole at 206 m.
        assert!(
            !left_poles
                .iter()
                .any(|p| (p.position[0] - 206.0).abs() < 3.0),
            "left snow pole should clear branch road mouth at 206 m"
        );
        assert!(
            left_poles
                .windows(2)
                .any(|w| (w[1].position[0] - w[0].position[0] - 42.0).abs() < 0.05),
            "expected 42.0 m snow pole spacing"
        );

        // Open-right and fully open zones also place snow poles on ONE outer verge only.
        let sample_zone = |enclosure, cut_side, furniture| CourseZone {
            id: "check".to_owned(),
            start_m: 0.0,
            end_m: 100.0,
            enclosure,
            cut_side,
            furniture,
            scatter_density: 1.0,
            crowds: pp_course::CrowdDensity::Low,
        };
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::OpenRight,
                CutSide::Left,
                RoadFurniture::SnowPoles,
            )),
            (false, true)
        );
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::Open,
                CutSide::None,
                RoadFurniture::SnowPoles,
            )),
            (false, true)
        );
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::CanyonCut,
                CutSide::Right,
                RoadFurniture::SnowFence,
            )),
            (false, true)
        );
    }

    #[test]
    fn river_favors_right_picks_lower_water_table_shore_when_no_river_within_30m() {
        // Distant river on the dry right hillside (> 30 m away) while cut_side "right"
        // drops the left side into the valley lake (water_table_y).
        let left_lake_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 120.0, "water_y": -2.4},
                    {"x": 240.0, "z": 120.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let left_course = Course::from_str(&left_lake_json).expect("left lake course");
        let left_field = field_for(&left_course);
        let at = left_course.position_at(120.0);
        let tangent = left_course.tangent_at(120.0);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / horiz;
        let right_z = tangent[0] / horiz;
        assert!(
            left_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0)
                < left_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0),
            "expected left lake shore to sit lower than right hillside"
        );
        assert!(
            !river_favors_right(&left_field, at[0], at[2], right_x, right_z),
            "quay wall should pick lower left water-table shore over distant right river"
        );

        // Mirror: cut_side "left" drops the right side into the valley lake while
        // a distant river sits on the dry left hillside.
        let right_lake_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "left",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_left",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": -120.0, "water_y": -2.4},
                    {"x": 240.0, "z": -120.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let right_course = Course::from_str(&right_lake_json).expect("right lake course");
        let right_field = field_for(&right_course);
        assert!(
            right_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0)
                < right_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0),
            "expected right lake shore to sit lower than left hillside"
        );
        assert!(
            river_favors_right(&right_field, at[0], at[2], right_x, right_z),
            "quay wall should pick lower right water-table shore over distant left river"
        );

        // Nearby river (<= 30 m) still takes precedence over terrain slope.
        let near_river_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "near_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 22.0, "water_y": -2.4},
                    {"x": 240.0, "z": 22.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let near_course = Course::from_str(&near_river_json).expect("near river course");
        let near_field = field_for(&near_course);
        assert!(
            river_favors_right(&near_field, at[0], at[2], right_x, right_z),
            "river within 30 m on the right should still favor the right side"
        );
    }

    #[test]
    fn branch_roads_build_flared_ribbons_stage_sign_and_gate_and_clear_junction() {
        let json = line_course_json(
            r#",
            "zones": [{
                "id": "village_walls",
                "start_m": 0.0,
                "end_m": 240.0,
                "enclosure": "village-lane",
                "furniture": "stone-wall"
            }],
            "branch_roads": [
                {
                    "at_m": 90.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 55.0,
                    "width_m": 5.8,
                    "surface": "smooth",
                    "grade_pct": 2.0,
                    "closed_gate": true
                },
                {
                    "at_m": 165.0,
                    "side": "left",
                    "angle_deg": 65.0,
                    "length_m": 45.0,
                    "width_m": 4.8,
                    "surface": "gravel",
                    "grade_pct": -1.5,
                    "closed_gate": false
                }
            ]"#,
        );
        let course = Course::from_str(&json).expect("branch road course");
        let field = field_for(&course);
        assert_eq!(field.branch_roads().len(), 2);

        // 1. Flared spur ribbons: one per branch, matching surface kind, tucked under main deck,
        //    wider at the junction mouth (0..7 m), terrain-hugging past the shoulder, and softly
        //    tapered below ground over the last 5 m.
        let runs = plan_branch_road_runs(&field, Some(&course), 10);
        assert_eq!(runs.len(), 2);
        assert_eq!(runs[0].kind, RoadRunKind::Asphalt);
        assert_eq!(runs[0].index, 10);
        assert_eq!(runs[1].kind, RoadRunKind::RoadGravel);
        assert_eq!(runs[1].index, 11);
        for run in &runs {
            assert!(
                !run.mesh.positions.is_empty(),
                "branch run should emit triangles"
            );
            assert_eq!(run.mesh.positions.len(), run.mesh.normals.len());
            assert_eq!(run.mesh.positions.len(), run.mesh.uvs.len());
            assert_eq!(run.mesh.tangents.len(), run.mesh.positions.len() * 4);
        }

        // Verify flared apron width, starting tuck below main asphalt, terrain-hugging lift,
        // and far-end soft taper below ground on the 90° right-hand spur.
        let spur0 = &field.branch_roads()[0];
        let mesh0 = &runs[0].mesh;
        let p0 = spur0.samples[0].position;
        let (_, main_deck_y, _) = main_road_deck_y_at(Some(&course), &field, p0[0], p0[2]);

        let span_at_s = |target_s: f32| -> (f32, f32, [f32; 3]) {
            let mut min_lat = f32::INFINITY;
            let mut max_lat = f32::NEG_INFINITY;
            let mut carriage_pos = [f32::NAN; 3];
            let sample = if target_s < 0.0 {
                spur0.samples[0]
            } else {
                spur0.sample_at(target_s)
            };
            let [rx, rz] = sample.right_xz;
            for (pos, uv) in mesh0.positions.iter().zip(&mesh0.uvs) {
                if (uv[1] - target_s).abs() < 0.05 {
                    let lat =
                        (pos[0] - sample.position[0]) * rx + (pos[2] - sample.position[2]) * rz;
                    min_lat = min_lat.min(lat);
                    max_lat = max_lat.max(lat);
                    if (uv[0] - 1.5 / 9.0).abs() < 0.02 {
                        carriage_pos = *pos;
                    }
                }
            }
            (max_lat - min_lat, carriage_pos[1], carriage_pos)
        };

        let mid_s = spur0
            .samples
            .iter()
            .find(|sample| sample.s_m >= 10.0)
            .expect("mid spur sample")
            .s_m;
        let (mouth_w, seam_y, _) = span_at_s(BRANCH_EDGE_START_M);
        let (mid_w, clear_y, mid_pos) = span_at_s(mid_s);
        let (_, tip_y, tip_pos) = span_at_s(spur0.branch.length_m);
        let mid_ground_y = field.height(mid_pos[0], mid_pos[2]);
        let tip_ground_y = field.height(tip_pos[0], tip_pos[2]);

        assert!(
            (mouth_w - (5.8 + 3.6)).abs() < 0.15,
            "junction mouth should flare by +1.8 m per side: got {mouth_w:.2}"
        );
        assert!(
            (mid_w - 5.8).abs() < 0.15,
            "spur width past flare span should settle to nominal 5.8 m: got {mid_w:.2}"
        );
        assert!(
            seam_y <= main_deck_y - 0.02 && seam_y >= main_deck_y - 0.05,
            "leading edge at main_dist=2.32 m should tuck cleanly under outer white edge stripe: got {seam_y:.4} vs {main_deck_y:.4}"
        );
        assert!(
            (clear_y - (mid_ground_y + BRANCH_TERRAIN_LIFT_M)).abs() < 0.05,
            "clear spur carriageway should hug field.height + 0.06: got {clear_y:.4} vs {:.4}",
            mid_ground_y + BRANCH_TERRAIN_LIFT_M
        );
        // Zero branch vertices inside the black asphalt carriageway (`main_dist < 2.25 m`),
        // and any edge vertex inside `<= 2.42 m` stays strictly tucked below the main deck.
        for run in &runs {
            assert!(run.is_branch, "branch road run must be flagged is_branch");
            for pos in &run.mesh.positions {
                let (main_dist, local_main_deck_y) =
                    main_road_carriageway_y_at(Some(&course), &field, pos[0], pos[2]);
                assert!(
                    main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                    "branch vertex must never enter main black asphalt (< 2.25 m): got main_dist={main_dist:.3}"
                );
                if main_dist <= 2.42 {
                    assert!(
                        pos[1] <= local_main_deck_y - 0.02,
                        "branch edge vertex at main_dist={main_dist:.2} must stay under white edge line ({:.4} vs {:.4})",
                        pos[1],
                        local_main_deck_y
                    );
                }
            }
        }
        assert!(
            tip_y < tip_ground_y - 0.15,
            "far end should taper cleanly below ground: got {tip_y:.4} vs ground {tip_ground_y:.4}"
        );

        // 2. Auto-staged junction signs (2) and barrier gate (1, only where closed_gate: true).
        let staged = plan_branch_road_furniture(&course, &field);
        let signs: Vec<_> = staged
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_junction_sign")
            .collect();
        let gates: Vec<_> = staged
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
            .collect();
        assert_eq!(signs.len(), 2, "every branch road gets one junction sign");
        assert_eq!(gates.len(), 1, "only closed_gate: true gets a barrier gate");
        for sign in &signs {
            let main_dist = field.road(sign.position[0], sign.position[2]).0;
            assert!(
                main_dist >= 4.6,
                "junction sign must sit >= 4.6 m from main road centerline: got {main_dist:.2}"
            );
            let ground = field.height(sign.position[0], sign.position[2]);
            assert!(
                (sign.position[1] - ground).abs() < 1.0e-3,
                "junction sign should be seated on field.height(x, z)"
            );
        }
        let gate = gates[0];
        let gate_sample = spur0.sample_at(16.0);
        assert!(
            (gate.position[0] - gate_sample.position[0]).abs() < 1.0e-3
                && (gate.position[1] - gate_sample.position[1]).abs() < 1.0e-3
                && (gate.position[2] - gate_sample.position[2]).abs() < 1.0e-3,
            "barrier gate should sit on spur centerline at s = 16 m"
        );
        // Verify local X (boom axis) is perpendicular to spur tangent and local -Z faces back toward main road.
        let (sin_y, cos_y) = gate.yaw.sin_cos();
        let boom_x = [cos_y, -sin_y];
        let front_neg_z = [-sin_y, -cos_y];
        let tan_h = spur0.sample_at(16.0).tangent;
        let tan_len = tan_h[0].hypot(tan_h[2]).max(1.0e-5);
        let tx = tan_h[0] / tan_len;
        let tz = tan_h[2] / tan_len;
        assert!(
            (boom_x[0] * tx + boom_x[1] * tz).abs() < 1.0e-3,
            "barrier gate boom must be perpendicular to spur tangent"
        );
        assert!(
            front_neg_z[0] * (-tx) + front_neg_z[1] * (-tz) > 0.999,
            "barrier gate front face (-Z) must face back toward the main road"
        );

        // 3. Roadside furniture opens cleanly across the right-hand junction mouth at s = 90 m
        //    while keeping the opposite (left) side wall intact.
        let zone_furniture = plan_zone_furniture(&course, &field, &[], &[]);
        let at90 = course.position_at(90.0);
        let tan90 = course.tangent_at(90.0);
        let h90 = tan90[0].hypot(tan90[2]).max(1.0e-5);
        let (fx90, fz90) = (tan90[0] / h90, tan90[2] / h90);
        let (rx90, rz90) = (-fz90, fx90);
        let right_mouth_blocks = zone_furniture
            .iter()
            .filter(|piece| {
                let dx = piece.position[0] - at90[0];
                let dz = piece.position[2] - at90[2];
                let along = dx * fx90 + dz * fz90;
                let lateral = dx * rx90 + dz * rz90;
                along.abs() <= 5.5 && lateral > 0.0
            })
            .count();
        let left_opposite_walls = zone_furniture
            .iter()
            .filter(|piece| {
                let dx = piece.position[0] - at90[0];
                let dz = piece.position[2] - at90[2];
                let along = dx * fx90 + dz * fz90;
                let lateral = dx * rx90 + dz * rz90;
                along.abs() <= 6.0 && lateral < 0.0
            })
            .count();
        assert_eq!(
            right_mouth_blocks, 0,
            "stone wall must open cleanly across the right-hand branch road mouth"
        );
        assert!(
            left_opposite_walls > 0,
            "opposite-side stone wall should remain intact across the junction"
        );

        // 4. Scatter clearance rejects every point within half_width + 2.8 m of a branch road.
        let mid_spur = spur0.sample_at(24.0);
        assert!(
            !keep_scatter_clear_of_branch_roads(&field, mid_spur.position[0], mid_spur.position[2]),
            "scatter on branch centerline must be rejected"
        );
        let edge_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 1.5);
        let edge_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 1.5);
        assert!(
            !keep_scatter_clear_of_branch_roads(&field, edge_x, edge_z),
            "scatter inside half_width + 2.8 m must be rejected"
        );
        let far_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 4.0);
        let far_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 4.0);
        assert!(
            keep_scatter_clear_of_branch_roads(&field, far_x, far_z),
            "scatter outside half_width + 2.8 m should be kept"
        );

        // 5. Full prepare_closed_world wires set_branch_roads, branch ribbons, and staged props.
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<PlacedLandmark> {
            Vec::new()
        }
        let prepared = prepare_closed_world(
            Arc::new(course),
            Theme::builtin(),
            false,
            &cancel,
            &progress,
            noop_landmarks,
        )
        .expect("prepare closed world with branch roads");
        assert_eq!(prepared.field.branch_roads().len(), 2);
        assert!(
            prepared.road_runs.len() >= 3,
            "main road + 2 branch road ribbons should be present, got {}",
            prepared.road_runs.len()
        );
        assert_eq!(
            prepared
                .furniture
                .iter()
                .filter(|piece| piece.prop_id == "pp_road_junction_sign")
                .count(),
            2
        );
        assert_eq!(
            prepared
                .furniture
                .iter()
                .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
                .count(),
            1
        );
        for chunk in &prepared.scatter_chunks {
            for inst in &chunk.instances {
                assert!(
                    keep_scatter_clear_of_branch_roads(
                        &prepared.field,
                        inst.position[0],
                        inst.position[2]
                    ),
                    "prepared scatter instance landed inside branch road clearance zone"
                );
            }
        }
    }

    #[test]
    fn branch_road_surface_kind_maps_all_surfaces() {
        assert_eq!(
            branch_road_run_kind(RoadSurface::Smooth),
            RoadRunKind::Asphalt
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::CobblestonesHard),
            RoadRunKind::Cobble
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::CobblestonesSoft),
            RoadRunKind::Cobble
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::BrickRoad),
            RoadRunKind::Brick
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::Gravel),
            RoadRunKind::RoadGravel
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::OffRoad),
            RoadRunKind::RoadDirt
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::WoodenBoards),
            RoadRunKind::TrailPlank
        );
    }

    fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
        let v0x = b[0] - a[0];
        let v0z = b[2] - a[2];
        let v1x = c[0] - a[0];
        let v1z = c[2] - a[2];
        let denom = v0x * v1z - v1x * v0z;
        if denom.abs() < 1.0e-7 {
            return None;
        }
        let v2x = x - a[0];
        let v2z = z - a[2];
        let u = (v2x * v1z - v1x * v2z) / denom;
        let v = (v0x * v2z - v2x * v0z) / denom;
        let w = 1.0 - u - v;
        if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
            Some(a[1] * w + b[1] * u + c[1] * v)
        } else {
            None
        }
    }

    #[test]
    fn penguin_pass_all_seven_branch_junctions_clear_banked_asphalt_and_hug_terrain() {
        let course = Course::penguin_pass();
        let samples_godot = sample_centerline(&course);
        let samples = center_points_from_samples(&samples_godot);
        let crossing_spans = crossing_travel_spans(&course);
        let main_runs = plan_road_runs(&course, &samples, &crossing_spans);
        assert!(
            main_runs.iter().all(|run| !run.is_branch),
            "main road runs must have is_branch = false so they draw ahead of branch spurs"
        );
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let theme = Theme::builtin();
        let mut field = closed_course_field(&course, &raw, &theme);
        field.set_branch_roads(&course);
        field.set_pads(Vec::new());
        let ground = pp_world::plan(&field);

        let branch_runs = plan_branch_road_runs(&field, Some(&course), 100);
        assert_eq!(
            branch_runs.len(),
            7,
            "Penguin Pass should emit all 7 branch road ribbons"
        );
        assert_eq!(field.branch_roads().len(), 7);

        let sample_max_y =
            |tris: &[([f32; 3], [f32; 3], [f32; 3])], x: f32, z: f32| -> Option<f32> {
                let mut hit: Option<f32> = None;
                for &(a, b, c) in tris {
                    if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                        hit = Some(hit.map_or(y, |prev| prev.max(y)));
                    }
                }
                hit
            };

        let mut saw_banked_junction = false;
        for (idx, (run, polyline)) in branch_runs.iter().zip(field.branch_roads()).enumerate() {
            assert!(run.is_branch, "branch #{idx} run must be flagged is_branch");
            let label = polyline.branch.label.as_deref().unwrap_or("branch");
            let at_m = polyline.branch.at_m;
            let length_m = polyline.branch.length_m;
            let side_sign = match polyline.branch.side {
                LandmarkSide::Left => -1.0_f32,
                _ => 1.0_f32,
            };
            let bank_deg = smoothed_road_bank_rad(&course, at_m).to_degrees().abs();
            if bank_deg > 1.5 {
                saw_banked_junction = true;
            }

            // Collect actual `build_road_ribbon_data` AND `build_chunk_mesh` triangles
            // overlapping this junction's XZ box.
            let p_at = course.position_at(at_m);
            let mut min_x = p_at[0] - 20.0;
            let mut max_x = p_at[0] + 20.0;
            let mut min_z = p_at[2] - 20.0;
            let mut max_z = p_at[2] + 20.0;
            for pos in &run.mesh.positions {
                min_x = min_x.min(pos[0]);
                max_x = max_x.max(pos[0]);
                min_z = min_z.min(pos[2]);
                max_z = max_z.max(pos[2]);
            }
            min_x -= 8.0;
            max_x += 8.0;
            min_z -= 8.0;
            max_z += 8.0;

            let mut local_main_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
            for main_run in &main_runs {
                for tri in main_run.mesh.positions.as_chunks::<3>().0 {
                    let t_min_x = tri[0][0].min(tri[1][0]).min(tri[2][0]);
                    let t_max_x = tri[0][0].max(tri[1][0]).max(tri[2][0]);
                    let t_min_z = tri[0][2].min(tri[1][2]).min(tri[2][2]);
                    let t_max_z = tri[0][2].max(tri[1][2]).max(tri[2][2]);
                    if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z
                    {
                        local_main_tris.push((tri[0], tri[1], tri[2]));
                    }
                }
            }
            assert!(
                !local_main_tris.is_empty(),
                "branch #{idx} ({label} @ {at_m}m) should overlap main road ribbon"
            );

            let mut local_terrain_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
            for chunk in &ground.chunks {
                let ox = chunk.cx as f32 * 128.0;
                let oz = chunk.cz as f32 * 128.0;
                let span = chunk.steps as f32 * chunk.cell;
                if ox + span < min_x || ox > max_x || oz + span < min_z || oz > max_z {
                    continue;
                }
                let (cmesh, _) = build_chunk_mesh(&field, &theme, chunk, true, false);
                for tri in cmesh.indices.as_chunks::<3>().0 {
                    let a = cmesh.positions[tri[0] as usize];
                    let b = cmesh.positions[tri[1] as usize];
                    let c = cmesh.positions[tri[2] as usize];
                    let t_min_x = a[0].min(b[0]).min(c[0]);
                    let t_max_x = a[0].max(b[0]).max(c[0]);
                    let t_min_z = a[2].min(b[2]).min(c[2]);
                    let t_max_z = a[2].max(b[2]).max(c[2]);
                    if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z
                    {
                        local_terrain_tris.push((a, b, c));
                    }
                }
            }
            assert!(
                !local_terrain_tris.is_empty(),
                "branch #{idx} ({label} @ {at_m}m) should overlap terrain chunk mesh"
            );

            let branch_all_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
                .mesh
                .positions
                .as_chunks::<3>()
                .0
                .iter()
                .map(|t| (t[0], t[1], t[2]))
                .collect();
            let branch_carriage_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
                .mesh
                .positions
                .as_chunks::<3>()
                .0
                .iter()
                .zip(run.mesh.uvs.as_chunks::<3>().0.iter())
                .filter(|(_, u)| {
                    let u_min = u[0][0].min(u[1][0]).min(u[2][0]);
                    let u_max = u[0][0].max(u[1][0]).max(u[2][0]);
                    u_min >= 1.5 / 9.0 - 0.01 && u_max <= 7.5 / 9.0 + 0.01
                })
                .map(|(p, _)| (p[0], p[1], p[2]))
                .collect();

            let actual_main_y = |x: f32, z: f32| -> Option<f32> {
                let mut hit: Option<f32> = None;
                for &(a, b, c) in &local_main_tris {
                    if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                        hit = Some(hit.map_or(y, |prev| prev.min(y)));
                    }
                }
                hit
            };

            let mut edge_verts_checked = 0_usize;
            let mut away_carriage_checked = 0_usize;
            let mut tip_verts_checked = 0_usize;
            let mut shoulder_seam_checked = 0_usize;
            let mut lane_terrain_checked = 0_usize;

            // 1. Check every branch vertex: NEVER inside black asphalt (< 2.25 m), tucked cleanly
            //    under the outer white edge line (2.25..2.42 m), and hugging terrain beyond.
            for (pos, uv) in run.mesh.positions.iter().zip(&run.mesh.uvs) {
                let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, pos[0], pos[2]);
                assert!(
                    main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                    "branch #{idx} ({label} @ {at_m}m) emitted vertex inside main black asphalt: main_dist={main_dist:.3}m"
                );
                if main_dist <= 2.42
                    && let Some(main_y) = actual_main_y(pos[0], pos[2])
                {
                    edge_verts_checked += 1;
                    assert!(
                        pos[1] <= main_y - 0.02,
                        "branch #{idx} ({label} @ {at_m}m, bank={bank_deg:.2}°) edge vertex at main_dist={main_dist:.2}m poked above white edge line: branch_y={:.4} vs actual_main_y={:.4}",
                        pos[1],
                        main_y
                    );
                }

                let ground_y = field.height(pos[0], pos[2]);
                let visible_ground_y = sample_max_y(&local_terrain_tris, pos[0], pos[2])
                    .map_or(ground_y, |ty| ground_y.max(ty));
                let u = uv[0];
                let s_m = uv[1];
                if main_dist >= BRANCH_SEAM_BLEND_END_M {
                    if (1.5 / 9.0 - 0.01..=7.5 / 9.0 + 0.01).contains(&u)
                        && s_m <= length_m - BRANCH_TAIL_TAPER_M
                    {
                        away_carriage_checked += 1;
                        let delta = (pos[1] - visible_ground_y).abs();
                        assert!(
                            delta <= 0.12,
                            "branch #{idx} ({label}) carriageway at s={s_m:.1}m u={u:.2} hovered from visible ground: y={:.4} vs visible_ground={:.4} (delta={delta:.4}m)",
                            pos[1],
                            visible_ground_y
                        );
                    }
                    if u <= 0.01 || u >= 0.99 {
                        assert!(
                            pos[1] <= ground_y - 0.10,
                            "branch #{idx} ({label}) outer skirt at s={s_m:.1}m must bury below ground: y={:.4} vs ground={:.4}",
                            pos[1],
                            ground_y
                        );
                    }
                }
                if (s_m - length_m).abs() < 0.05 {
                    tip_verts_checked += 1;
                    assert!(
                        pos[1] < ground_y - 0.10,
                        "branch #{idx} ({label}) far tip must bury cleanly below ground: y={:.4} vs ground={:.4}",
                        pos[1],
                        ground_y
                    );
                }
            }

            // 2. Check triangle edges & centroids so ZERO branch triangles cross into `< 2.25 m`.
            for &(a, b, c) in &branch_all_tris {
                let probes = [
                    [
                        (a[0] + b[0]) * 0.5,
                        (a[1] + b[1]) * 0.5,
                        (a[2] + b[2]) * 0.5,
                    ],
                    [
                        (b[0] + c[0]) * 0.5,
                        (b[1] + c[1]) * 0.5,
                        (b[2] + c[2]) * 0.5,
                    ],
                    [
                        (c[0] + a[0]) * 0.5,
                        (c[1] + a[1]) * 0.5,
                        (c[2] + a[2]) * 0.5,
                    ],
                    [
                        (a[0] + b[0] + c[0]) / 3.0,
                        (a[1] + b[1] + c[1]) / 3.0,
                        (a[2] + b[2] + c[2]) / 3.0,
                    ],
                ];
                for p in probes {
                    let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, p[0], p[2]);
                    assert!(
                        main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                        "branch #{idx} ({label} @ {at_m}m) triangle probe entered main black asphalt: main_dist={main_dist:.3}m"
                    );
                }
            }

            // 3. 3-Mesh verification across the junction (`at_m - 12..=at_m + 12`):
            //    (a) ZERO terrain chunk triangles poke above banked main asphalt inside `|lat| <= 2.40 m`.
            //    (b) ZERO branch triangles overlap the main black asphalt inside `|lat| <= 2.24 m`.
            //    (c) Across the outer shoulder (`2.5..7.0 m`), the branch carriageway stays strictly
            //        above `build_chunk_mesh` terrain triangles so ZERO green-grass gap appears.
            for ds in -12..=12 {
                let s = at_m + ds as f64;
                let p = course.position_at(s);
                let t = course.tangent_at(s);
                let side = flat_right(t);
                for &d_lat in &[-2.4_f32, -2.2, -1.5, -0.5, 0.0, 0.5, 1.5, 2.2, 2.4] {
                    let wx = p[0] + side[0] * d_lat;
                    let wz = p[2] + side[2] * d_lat;
                    if let Some(main_y) = actual_main_y(wx, wz) {
                        if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz) {
                            lane_terrain_checked += 1;
                            assert!(
                                terr_y <= main_y - 0.03,
                                "branch #{idx} ({label} @ {at_m}m) terrain chunk triangle poked into banked main asphalt at s={s:.0} lat={d_lat:+.1}: terr_y={terr_y:.4} vs main_y={main_y:.4}"
                            );
                        }
                        if d_lat.abs() <= 2.24 {
                            assert!(
                                sample_max_y(&branch_all_tris, wx, wz).is_none(),
                                "branch #{idx} ({label} @ {at_m}m) emitted triangle inside main black asphalt at s={s:.0} lat={d_lat:+.1}"
                            );
                        }
                    }
                }
                for &out_lat in &[2.5_f32, 2.8, 3.2, 3.6, 4.0, 4.5, 5.5, 7.0] {
                    let lat = side_sign * out_lat;
                    let wx = p[0] + side[0] * lat;
                    let wz = p[2] + side[2] * lat;
                    if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz)
                        && let Some(branch_y) = sample_max_y(&branch_carriage_tris, wx, wz)
                    {
                        shoulder_seam_checked += 1;
                        assert!(
                            branch_y >= terr_y + 0.01,
                            "branch #{idx} ({label} @ {at_m}m) green-grass gap at s={s:.0} out_lat={out_lat:.1}m: branch_y={branch_y:.4} < terr_y={terr_y:.4}"
                        );
                    }
                }
            }

            assert!(
                edge_verts_checked > 0 && lane_terrain_checked > 0 && shoulder_seam_checked > 0,
                "branch #{idx} ({label}) should verify edge verts ({edge_verts_checked}), lane terrain ({lane_terrain_checked}), and shoulder seam ({shoulder_seam_checked})"
            );
            assert!(
                away_carriage_checked > 0 && tip_verts_checked > 0,
                "branch #{idx} ({label}) should have away-from-road carriageway & tip vertices"
            );
        }

        assert!(
            saw_banked_junction,
            "Penguin Pass regression test must cover at least one banked curve junction"
        );
    }
}

#[cfg(test)]
mod closed_window_tests {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU8};

    use super::*;
    use pp_course::Course;
    use pp_theme::Theme;

    fn mesh_data_eq(a: &MeshData, b: &MeshData) -> bool {
        a.positions == b.positions
            && a.normals == b.normals
            && a.colors == b.colors
            && a.uvs == b.uvs
            && a.tangents == b.tangents
            && a.indices == b.indices
    }

    fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<PlacedLandmark> {
        Vec::new()
    }

    fn prepare_lonely() -> PreparedClosedWorld {
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        let prepared = prepare_closed_world(
            Arc::new(Course::lonely_road()),
            Theme::builtin(),
            false,
            &cancel,
            &progress,
            noop_landmarks,
        )
        .expect("prepare closed lonely road");
        assert!(
            prepared.chunks.is_empty(),
            "streaming prepare defers corridor terrain meshes to terrain_chunk_at"
        );
        prepared
    }

    #[test]
    fn closed_start_window_is_subset_of_corridor_chunks() {
        let prepared = prepare_lonely();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        assert!(!corridor.is_empty());
        let window = closed_course_start_window_coords(prepared.course.as_ref(), 0.0, 1024);
        assert!(!window.is_empty());
        let baked_in_window = window
            .iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
            .count();
        assert!(
            baked_in_window > 0,
            "start window must overlap the install corridor"
        );
    }

    #[test]
    fn rebake_primed_terrain_chunk_matches_full_prepare() {
        let prepared = prepare_lonely();
        let theme = Theme::builtin();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        let window = closed_course_start_window_coords(prepared.course.as_ref(), 0.0, 1024);
        for coord in window
            .into_iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
        {
            let first = prepared.terrain_chunk_at(&theme, coord);
            let second = prepared.terrain_chunk_at(&theme, coord);
            assert_eq!(first.triangle_count, second.triangle_count);
            assert!(
                mesh_data_eq(&first.mesh, &second.mesh),
                "terrain rebake for ({}, {}) must be stable",
                coord.x,
                coord.z
            );
            assert!(first.triangle_count > 0);
        }
    }

    #[test]
    fn rebake_primed_scatter_chunks_match_full_prepare() {
        let prepared = prepare_lonely();
        let theme = Theme::builtin();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        // Prepare pre-bakes scatter only for the sync-ready disk. The larger
        // start window streams the rest through `scatter_chunks_at`.
        let window = closed_course_sync_ready_coords(prepared.course.as_ref(), 0.0);
        for coord in window
            .into_iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
        {
            let stored: Vec<&PreparedScatterChunk> = prepared
                .scatter_chunks
                .iter()
                .filter(|c| c.cx == coord.x && c.cz == coord.z)
                .collect();
            let rebaked = prepared.scatter_chunks_at(&theme, coord);
            assert_eq!(
                stored.len(),
                rebaked.len(),
                "scatter layer count for ({}, {})",
                coord.x,
                coord.z
            );
            for (left, right) in stored.iter().zip(rebaked.iter()) {
                assert_eq!(left.layer_index, right.layer_index);
                assert_eq!(left.instances.len(), right.instances.len());
                for (a, b) in left.instances.iter().zip(right.instances.iter()) {
                    assert_eq!(a.position, b.position);
                    assert_eq!(a.yaw, b.yaw);
                    assert_eq!(a.scale, b.scale);
                    assert_eq!(a.slope, b.slope);
                }
            }
        }
    }
}
