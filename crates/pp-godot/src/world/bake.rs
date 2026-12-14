//! Pure-Rust world mesh buffers for async course loading (Slice 3).
//!
//! Zero Godot types: safe to run on a worker thread. Main thread uploads via
//! [`crate::mesh_util::upload_mesh`].

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};

use pp_core::RoadSurface;
use pp_course::{Course, GalleryKind, LandmarkSide};
use pp_session::EndlessRoute;
use pp_view::camera::road_bank_rad;
use pp_view::relief::ROAD_BED_CLEARANCE_M;
use pp_view::relief::snapped_edge_height;
use pp_world::ScatterSite;
use pp_world::{
    ChunkCoord, ChunkPlanner, Field, GalleryMound, GroundPlan, PlacedLandmark, PlannedChunk,
    PlannedFar, PlannerConfig, SKIRT_M, Skirt, horizon_anchor, horizon_in_view, plan,
};

use crate::road::{
    RIBBON_WIDTH_M, SAMPLE_GAP_M, TRAIL_CROSS, TRAIL_CROSS_DROPS, TRAIL_STRIP_WIDTH_M,
    TRAIL_WIDTH_M,
};
use crate::theme::{ScatterLayer, Theme};
use crate::world::landmarks;
use crate::world::scenery::{self, CourseScatterRules, ScatterReport};
use crate::world::terrain::{
    closed_course_field, crossing_span, crossing_travel_spans, crossing_water_landmarks,
    crossing_water_pieces, detail_noise, field_from_samples_streaming, ground_color_rgba,
    is_viaduct_crossing, penguin_pass_hut_landmark, penguin_pass_km0_village_landmark,
    sample_centerline, sample_path_window,
};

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
}

#[derive(Clone, Debug)]
pub struct PreparedMountPenguin {
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
    /// Layered exterior alpine massif amphitheatre uploaded alongside Mount Penguin.
    pub massifs: Vec<PreparedMassif>,
}

#[derive(Clone, Copy, Debug)]
pub struct PreparedMassif {
    pub prop_id: &'static str,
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
pub struct PreparedGalleryPiece {
    pub prop_id: &'static str,
    pub position: [f32; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub scale_z: f32,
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
    pub bridges: Vec<PreparedBridge>,
    pub galleries: Vec<PreparedGalleryPiece>,
    pub hut: Option<PreparedHut>,
    pub guard_rails: Option<MeshData>,
    pub arch: Option<PreparedArch>,
    pub posts: Vec<PreparedPost>,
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
    let start = course.position_at(0.0);
    let sightline = course.horizon_bearing_rad().unwrap_or_else(|| {
        let tangent = course.tangent_at(0.0);
        let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(0.001);
        let look_dist = bound_r + ALPINE_HORIZON_INNER_PAD_M + 600.0;
        let look_x = start[0] + (tangent[0] / tlen) * look_dist;
        let look_z = start[2] + (tangent[2] / tlen) * look_dist;
        (look_z - center_z).atan2(look_x - center_x)
    });

    let mut best_angle = alpine_peak_angle(0);
    let mut best_delta = wrap_angle_delta(best_angle, sightline).abs();
    for index in 1..ALPINE_HORIZON_PEAKS {
        let candidate = alpine_peak_angle(index);
        let delta = wrap_angle_delta(candidate, sightline).abs();
        if delta < best_delta {
            best_delta = delta;
            best_angle = candidate;
        }
    }
    best_angle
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

    // Dedicated host mountain shoulder directly beneath Mount Penguin so its
    // -180 m bedrock skirt stays buried in solid rock while its snow-covered
    // penguin face rises unobstructed above the crest from Km 0.
    if let Some(target) = mount_angle {
        let delta = wrap_angle_delta(angle, target).abs();
        let host_ang = (1.0 - delta / 0.34).clamp(0.0, 1.0).powf(1.35);
        let host_rim = smoothstep(0.0, 0.28, radial) * (1.0 - smoothstep(0.74, 1.0, radial));
        let host_h = 680.0 * host_ang * host_rim * (0.88 + 0.18 * crease);
        height = height.max(host_h);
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

/// Distant backdrop mesh: desert mesa, or an alpine multi-peak amphitheatre.
#[must_use]
pub fn build_horizon_mesh(course: &Course, field: &Field, theme: &Theme) -> MeshData {
    let desert = theme.name == "desert";
    let alpine = theme.name == "alpine";
    let (center_x, center_z) = if alpine {
        course_center_xz(course)
    } else if course.horizon_bearing_rad().is_some() {
        horizon_anchor(course, &theme.name, 4_000.0)
    } else {
        horizon_in_view(course)
    };
    let bound_r = if alpine {
        course_bounding_radius(course, center_x, center_z)
    } else {
        0.0
    };
    let mount_angle =
        alpine.then(|| alpine_mount_penguin_angle(course, center_x, center_z, bound_r));
    let peak_h = if desert { 620.0 } else { 1_650.0 };
    let base_r = if desert { 1_600.0 } else { 720.0 };
    let rings = if alpine { 24_i32 } else { 26_i32 };
    let sectors = if alpine { 128_i32 } else { 40_i32 };
    let mut grid: Vec<[f32; 3]> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    let mut above_ground: Vec<f32> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let shoulder = (angle * 3.0).sin() * 0.16 + (angle * 5.0).cos() * 0.07;
            let noise = peak_hash(angle, radial) * 0.08;
            let (r, h) = if desert {
                let drop = smoothstep(0.64, 0.90, radial);
                (
                    base_r * radial * (1.0 + shoulder * 0.08),
                    peak_h * (1.0 - drop),
                )
            } else if alpine {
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
            let y = if alpine {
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
                let color = if desert {
                    let height = above_ground[i00];
                    let band = ((height / peak_h) * 6.0).floor() as i32;
                    if band % 2 == 0 {
                        [0.40, 0.28, 0.18, 1.0]
                    } else {
                        [0.62, 0.45, 0.28, 1.0]
                    }
                } else if alpine {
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

#[must_use]
pub fn plan_mount_penguin(
    course: &Course,
    field: &Field,
    theme: &Theme,
) -> Option<PreparedMountPenguin> {
    if theme.name != "alpine" {
        return None;
    }
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let start = course.position_at(0.0);
    let best_angle = alpine_mount_penguin_angle(course, center_x, center_z, bound_r);

    // Seat Mount Penguin squarely on the upper crest of its host mountain peak
    // (`radial = 0.42`) so its entire -180 m buried skirt stays locked inside rock.
    let radial = 0.42_f32;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let scale = (3.8 + peak_hash(px, pz) * 0.2).clamp(3.6, 4.4);
    let peak_h = alpine_peak_envelope(best_angle, radial, Some(best_angle));
    let py = ground + (peak_h * 0.80).max(520.0);
    let face_x = start[0] * 0.5 + center_x * 0.5 - px;
    let face_z = start[2] * 0.5 + center_z * 0.5 - pz;
    let yaw = (-face_x).atan2(-face_z);
    let mut mount = PreparedMountPenguin {
        position: [px, py, pz],
        yaw,
        scale,
        massifs: Vec::new(),
    };
    mount.massifs = plan_alpine_massifs(course, field, theme, Some(&mount));
    Some(mount)
}

const ALPINE_MASSIF_INNER_IDS: [&str; 4] = [
    "pp_massif_wall",
    "pp_massif_cirque",
    "pp_massif_ridge",
    "pp_massif_horn",
];
const ALPINE_MASSIF_OUTER_IDS: [&str; 4] = [
    "pp_massif_horn",
    "pp_massif_ridge",
    "pp_massif_wall",
    "pp_massif_cirque",
];
const MOUNT_PENGUIN_CLEAR_RAD: f32 = 0.24;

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
    if theme.name != "alpine" {
        return Vec::new();
    }
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let mount_bearing =
        mount_penguin.map(|m| (m.position[2] - center_z).atan2(m.position[0] - center_x));
    let base_bearing = mount_bearing.unwrap_or(0.0);

    let mut massifs = Vec::with_capacity(19);
    let mut push_massif = |prop_id: &'static str, angle: f32, r: f32, scale: f32, yaw_salt: f32| {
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

    // Inner/mid foothill & wall ring (9 massifs, r = bound_r + 680..1,150 m, scale 1.35..2.12).
    // Two lower cathedral flanking peaks frame Mount Penguin on either side while leaving
    // `±0.24 rad` strictly clear around its bearing.
    let flank_left = base_bearing - 0.38;
    let flank_right = base_bearing + 0.38;
    push_massif("pp_massif_horn", flank_left, bound_r + 960.0, 1.48, 11.3);
    push_massif(
        "pp_massif_ridge",
        flank_right,
        bound_r + 1_020.0,
        1.56,
        13.7,
    );

    const INNER_ARC_COUNT: usize = 7;
    let arc_start = base_bearing + 0.88;
    let arc_span = std::f32::consts::TAU - 1.76;
    for index in 0..INNER_ARC_COUNT {
        let frac = (index as f32 + 0.5) / INNER_ARC_COUNT as f32;
        let jitter = peak_hash(index as f32 + 1.0, 3.7) * 0.11;
        let angle = arc_start + frac * arc_span + jitter;
        if let Some(mb) = mount_bearing
            && wrap_angle_delta(angle, mb).abs() < MOUNT_PENGUIN_CLEAR_RAD
        {
            continue;
        }
        let scale_t = (peak_hash(index as f32 + 1.0, 4.3) * 0.5 + 0.5).clamp(0.0, 1.0);
        let scale = 1.38 + scale_t * 0.74;
        let r = (bound_r + 740.0 + scale_t * 380.0 + peak_hash(index as f32 + 1.0, 5.1) * 35.0)
            .clamp(bound_r + 680.0, bound_r + 1_150.0);
        let prop_id = ALPINE_MASSIF_INNER_IDS[index % ALPINE_MASSIF_INNER_IDS.len()];
        push_massif(prop_id, angle, r, scale, 21.0 + index as f32);
    }

    // Outer high alpine spire ring (10 massifs, r = bound_r + 1,450..2,350 m, scale 2.15..3.15).
    // Half-sector stagger from `base_bearing` frames Mount Penguin's silhouette against open sky
    // while rising dramatically in the saddles between inner-ring walls and cirques with clean
    // sky headroom across 1280x800 framing.
    const OUTER_COUNT: usize = 10;
    let outer_step = std::f32::consts::TAU / OUTER_COUNT as f32;
    for index in 0..OUTER_COUNT {
        let jitter = peak_hash(index as f32 + 20.0, 6.7) * 0.05;
        let angle = base_bearing + (index as f32 + 0.5) * outer_step + jitter;
        if let Some(mb) = mount_bearing
            && wrap_angle_delta(angle, mb).abs() < MOUNT_PENGUIN_CLEAR_RAD
        {
            continue;
        }
        let scale_t = (peak_hash(index as f32 + 20.0, 7.1) * 0.5 + 0.5).clamp(0.0, 1.0);
        let scale = 2.15 + scale_t * 1.00;
        let r = (bound_r + 1_620.0 + scale_t * 680.0 + peak_hash(index as f32 + 20.0, 8.3) * 55.0)
            .clamp(bound_r + 1_450.0, bound_r + 2_350.0);
        let prop_id = ALPINE_MASSIF_OUTER_IDS[index % ALPINE_MASSIF_OUTER_IDS.len()];
        push_massif(prop_id, angle, r, scale, 41.0 + index as f32);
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

pub(crate) fn road_surface_kind(course: &Course, distance_m: f64) -> RoadRunKind {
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

pub fn plan_bridges(course: &Course, field: &Field) -> Vec<PreparedBridge> {
    let mut bridges = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let yaw = (-span.dir_x).atan2(-span.dir_z);
        let water = crossing_water_pieces(&span)
            .into_iter()
            .map(|(prop_id, position, piece_yaw)| PreparedWaterPiece {
                prop_id,
                position,
                yaw: piece_yaw,
            })
            .collect();
        let viaduct = is_viaduct_crossing(span.length_m, span.drop_m);
        let (prop_id, scale_z, scale_y) = if viaduct {
            (
                "pp_viaduct",
                (span.length_m / 44.0).clamp(0.75, 1.45),
                (span.drop_m / 26.0).clamp(0.75, 1.45),
            )
        } else {
            ("pp_bridge", 1.0, 1.0)
        };
        // Pivot around the roadway deck centre so sloped viaducts stay flush with the road at both ends.
        let deck_h = if viaduct {
            26.0 * scale_y
        } else {
            2.15 * scale_y
        };
        let pitch = span.pitch_rad;
        let base_x = span.pos[0] + span.dir_x * deck_h * pitch.sin();
        let base_y = span.pos[1] + 0.08 - deck_h * pitch.cos();
        let base_z = span.pos[2] + span.dir_z * deck_h * pitch.sin();
        bridges.push(PreparedBridge {
            position: [base_x, base_y, base_z],
            yaw,
            pitch,
            prop_id,
            scale_y,
            scale_z,
            water,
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

pub fn plan_posts(course: &Course) -> Vec<PreparedPost> {
    let mut posts = Vec::new();
    let length = course.length_m();
    let mut distance = 20.0;
    while distance < length - 10.0 {
        if in_gallery_road_corridor(course, distance, 4.0) {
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
    let mut next_vertex = n * n;
    for iz in 0..chunk.steps {
        for ix in 0..chunk.steps {
            let subdivide = trail && subdivided[(iz * chunk.steps + ix) as usize];
            if subdivide {
                let i00 = iz * n + ix;
                let i10 = i00 + 1;
                let i01 = i00 + n;
                let i11 = i01 + 1;
                let h00 = chunk.heights[i00 as usize];
                let h10 = chunk.heights[i10 as usize];
                let h01 = chunk.heights[i01 as usize];
                let h11 = chunk.heights[i11 as usize];
                let c00 = mesh.uvs[i00 as usize][1];
                let c10 = mesh.uvs[i10 as usize][1];
                let c01 = mesh.uvs[i01 as usize][1];
                let c11 = mesh.uvs[i11 as usize][1];
                let x0 = origin_x + ix as f32 * chunk.cell;
                let z0 = origin_z + iz as f32 * chunk.cell;
                let cell = chunk.cell;
                let west_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0, z0 + cell) >= 5.2;
                let east_far = field.road_segment_distance(x0 + cell, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let south_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0) >= 5.2;
                let north_far = field.road_segment_distance(x0, z0 + cell) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let snap = TrailFineSnap {
                    h00,
                    h10,
                    h01,
                    h11,
                    c00,
                    c10,
                    c01,
                    c11,
                    snap_west: (ix > 0 && !subdivided[(iz * chunk.steps + (ix - 1)) as usize])
                        || (ix == 0 && west_far),
                    snap_east: (ix + 1 < chunk.steps
                        && !subdivided[(iz * chunk.steps + (ix + 1)) as usize])
                        || (ix + 1 == chunk.steps && east_far),
                    snap_south: (iz > 0 && !subdivided[((iz - 1) * chunk.steps + ix) as usize])
                        || (iz == 0 && south_far),
                    snap_north: (iz + 1 < chunk.steps
                        && !subdivided[((iz + 1) * chunk.steps + ix) as usize])
                        || (iz + 1 == chunk.steps && north_far),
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
                let i00 = iz * n + ix;
                let i10 = i00 + 1;
                let i01 = i00 + n;
                let i11 = i01 + 1;
                mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
            }
        }
    }
    let mut cursor = next_vertex;
    for skirt in &chunk.skirts {
        push_skirt(theme, textured, skirt, snow, cursor, &mut mesh);
        cursor += 4;
    }
    let tris = chunk.steps * chunk.steps * 2 + chunk.skirts.len() as i32 * 4;
    (mesh, tris)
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
            heights[idx] = field.height(x, z) - crate::road::trail_ground_sink_m(dist);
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
    super::terrain::sample_centerline(course)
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
                (cliff_side, gallery.length_m as f32 * 0.5 + 4.0, 13.5_f32)
            }
            GalleryKind::RockTunnel => {
                (0, (gallery.length_m as f32 * 0.5 - 3.5).max(8.0), 15.0_f32)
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

pub fn center_points_from_samples(samples: &[crate::road::CenterSample]) -> Vec<CenterPoint> {
    samples
        .iter()
        .map(|s| CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect()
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
    let sites: Vec<ScatterSite> = placed
        .iter()
        .map(|site| ScatterSite {
            x: site.x,
            z: site.z,
            footprint_m: site.footprint_m,
            reveal_x: site.reveal_x,
            reveal_z: site.reveal_z,
        })
        .collect();
    let rules = CourseScatterRules::from_course(course);
    let layers = scenery::scatter_layers(theme, trail);
    let mut chunks = Vec::new();
    let mut count = 0_i32;
    let mut checksum = 0_i64;
    let mut violations = 0_i32;
    for (layer_index, layer) in layers.iter().enumerate() {
        check_cancel(cancel)?;
        scenery::visit_chunks_public(field, layer.max_road_m, |cx, cz| {
            let instances = scenery::plan_chunk(field, theme, layer, cx, cz, &sites, Some(&rules));
            if instances.is_empty() {
                return;
            }
            for inst in &instances {
                count += 1;
                checksum = checksum.wrapping_add(pp_view::scatter::instance_hash(
                    &layer.kind,
                    inst.position.x,
                    inst.position.y,
                    inst.position.z,
                ));
                if field.road(inst.position.x, inst.position.z).0 < layer.min_road_m {
                    violations += 1;
                }
            }
            chunks.push(PreparedScatterChunk {
                cx,
                cz,
                layer_index,
                instances: instances
                    .iter()
                    .map(|i| ScatterInstance {
                        position: [i.position.x, i.position.y, i.position.z],
                        yaw: i.yaw,
                        scale: i.scale,
                        slope: i.slope,
                    })
                    .collect(),
            });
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

pub fn prepare_closed_world(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedClosedWorld, LoadError> {
    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let samples_godot = sample_centerline(&course);
    let samples = center_points_from_samples(&samples_godot);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(&course, &raw, &theme);
    let mut placed = landmarks::prepare(&course, &mut field, &theme);
    if let Some(village) = penguin_pass_km0_village_landmark(&course, &field) {
        placed.push(village);
    }
    if let Some(hut) = penguin_pass_hut_landmark(&course, &field) {
        placed.push(hut);
    }
    placed.extend(crossing_water_landmarks(&course, &field));
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    let ground = plan(&field);
    check_cancel(cancel)?;
    progress.store(LoadStage::Meshes as u8, Ordering::Relaxed);
    let trail = course.is_trail();
    let mut chunks = Vec::new();
    for chunk in &ground.chunks {
        check_cancel(cancel)?;
        let (mesh, tris) = build_chunk_mesh(&field, &theme, chunk, textured, trail);
        chunks.push(PreparedChunkMesh {
            cx: chunk.cx,
            cz: chunk.cz,
            mesh,
            triangle_count: tris,
        });
    }
    let far = if ground.far.triangles.is_empty() {
        None
    } else {
        Some(build_far_mesh(&field, &theme, &ground.far, textured))
    };
    let (horizon, mount_penguin, volcano_mesh, volcano_plume) = if theme.name == "farmland" {
        (None, None, None, None)
    } else {
        check_cancel(cancel)?;
        let horizon = Some(build_horizon_mesh(&course, &field, &theme));
        let mount_penguin = plan_mount_penguin(&course, &field, &theme);
        if theme.name == "desert" {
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
    let road_runs = plan_road_runs(&course, &samples, &crossing_spans);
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
        plan_posts(&course)
    };
    check_cancel(cancel)?;
    progress.store(LoadStage::Scenery as u8, Ordering::Relaxed);
    let (scatter_layers, scatter_chunks, scatter_report) =
        plan_closed_scatter(&course, &field, &theme, &placed, trail, cancel)?;
    Ok(PreparedClosedWorld {
        course,
        field,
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
        bridges,
        galleries,
        hut,
        guard_rails,
        arch,
        posts,
        scatter_layers,
        scatter_chunks,
        scatter_report,
    })
}

pub fn prepare_endless_world(
    route: Arc<EndlessRoute>,
    theme: Theme,
    textured: bool,
    rider_distance_m: f64,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedEndlessWorld, LoadError> {
    const STREAM_BAKE_REACH_M: f32 = 1_024.0;
    const FIELD_PAD_M: f64 = 192.0;
    const ENDLESS_PROFILE_M: f64 = 10_000.0;

    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let cfg = PlannerConfig::default();
    let dist = rider_distance_m.max(0.0);
    let from_m = (dist - cfg.lookbehind_m - cfg.unload_margin_m - FIELD_PAD_M).max(0.0);
    let to_m = dist + cfg.lookahead_m + cfg.unload_margin_m + FIELD_PAD_M;
    let samples_godot = sample_path_window(route.as_ref(), from_m, to_m);
    let field = field_from_samples_streaming(&samples_godot, &theme, STREAM_BAKE_REACH_M);
    let ground_plan = plan(&field);
    let primed_coords = ChunkPlanner::default().prime(route.as_ref(), dist);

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
                        position: [i.position.x, i.position.y, i.position.z],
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
        if turn >= 0.0 {
            outward = vec3_scale(outward, -1.0);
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
                    pos[1] < -pp_view::relief::ROAD_BED_CLEARANCE_M - 0.04,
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
    use pp_view::relief::snapped_edge_height;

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
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/alpine.json"))
                .expect("alpine theme");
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
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/alpine.json"))
                .expect("alpine theme");
        let desert =
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/desert.json"))
                .expect("desert theme");
        assert!(plan_mount_penguin(&course, &field, &desert).is_none());

        let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let r = (mount.position[0] - cx).hypot(mount.position[2] - cz);
        assert!(
            r >= bound_r + ALPINE_HORIZON_INNER_PAD_M,
            "mount penguin at r={r:.1} is inside horizon inner ring"
        );
        assert!(
            (3.6..=4.4).contains(&mount.scale),
            "scale {} out of heroic range",
            mount.scale
        );
        let ground = field.height(mount.position[0], mount.position[2]);
        assert!(
            mount.position[1] > ground + 500.0,
            "mount penguin y={} should sit high on the mountain flank above ground {ground}",
            mount.position[1]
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
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/alpine.json"))
                .expect("alpine theme");
        let desert =
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/desert.json"))
                .expect("desert theme");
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
                wrap_angle_delta(bearing, mount_bearing).abs() >= MOUNT_PENGUIN_CLEAR_RAD,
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
    fn chunk_mesh_encodes_finite_road_dist_and_concavity_uvs() {
        use super::*;
        let raw: Vec<[f32; 3]> = (0..64).map(|i| [i as f32 * 4.0, 10.0, 24.0]).collect();
        let mut field = Field::new(&raw, 7);
        let theme =
            crate::theme::Theme::parse(include_str!("../../../../godot/themes/alpine.json"))
                .expect("alpine theme");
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
