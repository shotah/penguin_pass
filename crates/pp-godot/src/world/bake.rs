//! Pure-Rust world mesh buffers for async course loading (Slice 3).
//!
//! Zero Godot types: safe to run on a worker thread. Main thread uploads via
//! [`crate::mesh_util::upload_mesh`].

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};

use pp_core::RoadSurface;
use pp_course::Course;
use pp_session::EndlessRoute;
use pp_view::relief::snapped_edge_height;
use pp_world::ScatterSite;
use pp_world::{
    ChunkCoord, ChunkPlanner, Field, GroundPlan, PlacedLandmark, PlannedChunk, PlannedFar,
    PlannerConfig, SKIRT_M, Skirt, horizon_in_view, plan,
};

use crate::road::{
    RIBBON_WIDTH_M, SAMPLE_GAP_M, TRAIL_CROSS, TRAIL_CROSS_DROPS, TRAIL_STRIP_WIDTH_M,
    TRAIL_WIDTH_M,
};
use crate::theme::{ScatterLayer, Theme};
use crate::world::landmarks;
use crate::world::scenery::{self, ScatterReport};
use crate::world::terrain::{
    apply_crossing_notches, crossing_span, crossing_travel_spans, crossing_water_landmarks,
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

#[derive(Clone, Copy, Debug)]
pub struct PreparedMountPenguin {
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

fn alpine_peak_envelope(angle: f32, radial: f32) -> f32 {
    let mut ridge = 0.0_f32;
    for index in 0..ALPINE_HORIZON_PEAKS {
        let peak_angle = alpine_peak_angle(index);
        let peak_top = 1_250.0 + peak_hash(index as f32, 1.9) * 550.0;
        let shoulder = 0.22 + peak_hash(index as f32, 2.6) * 0.34;
        let delta = wrap_angle_delta(angle, peak_angle);
        let ang = delta.abs() / shoulder;
        let spike = (1.0 - ang * ang).clamp(0.0, 1.0).powf(1.35);
        let crest = spike.powf(1.15);
        ridge = ridge.max(peak_top * crest);
    }
    let rim = smoothstep(0.0, 0.42, radial) * (1.0 - smoothstep(0.76, 1.0, radial));
    ridge * rim
}

fn alpine_horizon_color(height_above_ground: f32) -> [f32; 4] {
    let band = (height_above_ground / 180.0).floor() as i32;
    let granite = match band.rem_euclid(3) {
        0 => [0.38, 0.34, 0.30],
        1 => [0.42, 0.38, 0.34],
        _ => [0.36, 0.33, 0.30],
    };
    let snow = smoothstep(760.0, 1_180.0, height_above_ground);
    lerp_rgb(granite, [0.94, 0.96, 0.98], snow)
}

/// Distant backdrop mesh: desert mesa, or an alpine multi-peak amphitheatre.
#[must_use]
pub fn build_horizon_mesh(course: &Course, field: &Field, theme: &Theme) -> MeshData {
    let desert = theme.name == "desert";
    let alpine = theme.name == "alpine";
    let (center_x, center_z) = if alpine {
        course_center_xz(course)
    } else {
        horizon_in_view(course)
    };
    let bound_r = if alpine {
        course_bounding_radius(course, center_x, center_z)
    } else {
        0.0
    };
    let peak_h = if desert { 620.0 } else { 1_650.0 };
    let base_r = if desert { 1_600.0 } else { 720.0 };
    let rings = if alpine { 24_i32 } else { 26_i32 };
    let sectors = if alpine { 72_i32 } else { 40_i32 };
    let mut grid: Vec<[f32; 3]> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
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
                    alpine_peak_envelope(angle, radial),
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
            let color = if desert {
                let band = ((height / peak_h) * 6.0).floor() as i32;
                if band % 2 == 0 {
                    [0.40, 0.28, 0.18, 1.0]
                } else {
                    [0.62, 0.45, 0.28, 1.0]
                }
            } else if alpine {
                alpine_horizon_color(height)
            } else {
                let snow = smoothstep(peak_h * 0.58, peak_h * 0.78, height);
                lerp_rgb([0.40, 0.36, 0.32], [0.94, 0.96, 0.98], snow)
            };
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                push_flat_triangle(&mut mesh, grid[a], grid[b], grid[c], color);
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
    let tangent = course.tangent_at(0.0);
    let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(0.001);
    let look_dist = bound_r + ALPINE_HORIZON_INNER_PAD_M + 600.0;
    let look_x = start[0] + (tangent[0] / tlen) * look_dist;
    let look_z = start[2] + (tangent[2] / tlen) * look_dist;
    let sightline = (look_z - center_z).atan2(look_x - center_x);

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

    let radial = 0.30_f32;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let scale = (3.8 + peak_hash(px, pz) * 0.2).clamp(3.6, 4.4);
    let peak_h = alpine_peak_envelope(best_angle, radial);
    let py = ground + (peak_h * 0.52).max(520.0);
    let face_x = start[0] * 0.5 + center_x * 0.5 - px;
    let face_z = start[2] * 0.5 + center_z * 0.5 - pz;
    let yaw = (-face_x).atan2(-face_z);
    Some(PreparedMountPenguin {
        position: [px, py, pz],
        yaw,
        scale,
    })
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

fn inside_crossing_span(distance_m: f64, spans: &[(f64, f64)]) -> bool {
    spans
        .iter()
        .any(|&(start, end)| distance_m > start && distance_m < end)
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
    let mut run_start: Option<usize> = None;
    let mut road_index = 1usize;
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 && samples_gap(&samples[index - 1], sample) {
            if let Some(start) = run_start.take()
                && index - start >= 2
            {
                runs.push(PreparedRoadRun {
                    kind: RoadRunKind::Asphalt,
                    mesh: build_road_ribbon_data(&samples[start..index], RIBBON_WIDTH_M),
                    index: road_index,
                });
                road_index += 1;
            }
            run_start = Some(index);
            continue;
        }
        if inside_crossing_span(sample.distance_m, crossing_spans) {
            if let Some(start) = run_start.take()
                && index - start >= 2
            {
                runs.push(PreparedRoadRun {
                    kind: RoadRunKind::Asphalt,
                    mesh: build_road_ribbon_data(&samples[start..index], RIBBON_WIDTH_M),
                    index: road_index,
                });
                road_index += 1;
            }
            continue;
        }
        if run_start.is_none() {
            run_start = Some(index);
        }
    }
    if let Some(start) = run_start
        && samples.len() - start >= 2
    {
        runs.push(PreparedRoadRun {
            kind: RoadRunKind::Asphalt,
            mesh: build_road_ribbon_data(&samples[start..], RIBBON_WIDTH_M),
            index: road_index,
        });
    }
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

pub fn plan_hut(course: &Course, field: &Field) -> Option<PreparedHut> {
    let site = penguin_pass_hut_landmark(course, field)?;
    Some(PreparedHut {
        position: [site.x, site.ground_y, site.z],
        yaw: site.yaw,
    })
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

fn slope_at_field(field: &Field, x: f32, z: f32) -> ([f32; 3], f32) {
    let step = 16.0;
    let dx = field.height(x + step, z) - field.height(x - step, z);
    let dz = field.height(x, z + step) - field.height(x, z - step);
    let normal = vec3_normalize([-dx, 2.0 * step, -dz], [0.0, 1.0, 0.0]);
    let slope = (dx * dx + dz * dz).sqrt() / (2.0 * step);
    (normal, slope)
}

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
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * chunk.cell;
            let z = origin_z + iz as f32 * chunk.cell;
            let h = chunk.heights[(iz * n + ix) as usize];
            let slope = grid_slope(&chunk.heights, n, ix, iz, chunk.cell);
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
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let dist = field.road_segment_distance(x, z);
            heights[(fz * fine_n + fx) as usize] =
                field.height(x, z) - crate::road::trail_ground_sink_m(dist);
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
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let h = heights[(fz * fine_n + fx) as usize];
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

/// Asphalt ribbon matching [`crate::road::build_ribbon`].
#[must_use]
pub fn build_road_ribbon_data(samples: &[CenterPoint], width_m: f32) -> MeshData {
    if samples.len() < 2 {
        return MeshData::default();
    }
    let half = width_m * 0.5;
    let mut left = Vec::with_capacity(samples.len());
    let mut right = Vec::with_capacity(samples.len());
    let mut normal = Vec::with_capacity(samples.len());
    let mut distance = Vec::with_capacity(samples.len());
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
        left.push(vec3_sub(sample.position, vec3_scale(side, half)));
        right.push(vec3_add(sample.position, vec3_scale(side, half)));
        normal.push(up);
        distance.push(travelled);
    }
    let mut mesh = MeshData::default();
    for index in 0..samples.len() - 1 {
        let next = index + 1;
        let corners = [
            (left[index], normal[index], 0.0, distance[index]),
            (left[next], normal[next], 0.0, distance[next]),
            (right[index], normal[index], 1.0, distance[index]),
            (left[next], normal[next], 0.0, distance[next]),
            (right[next], normal[next], 1.0, distance[next]),
            (right[index], normal[index], 1.0, distance[index]),
        ];
        for (position, nrm, u, v) in corners {
            mesh.positions.push(position);
            mesh.normals.push(nrm);
            mesh.uvs.push([u, v]);
        }
    }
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
    let layers = scenery::scatter_layers(theme, trail);
    let mut chunks = Vec::new();
    let mut count = 0_i32;
    let mut checksum = 0_i64;
    let mut violations = 0_i32;
    for (layer_index, layer) in layers.iter().enumerate() {
        check_cancel(cancel)?;
        scenery::visit_chunks_public(field, layer.max_road_m, |cx, cz| {
            let instances = scenery::plan_chunk(field, theme, layer, cx, cz, &sites);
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
    let mut field = Field::new(&raw, theme.seed as i32);
    field.use_relief(theme.relief.clone(), theme.seed);
    apply_crossing_notches(&course, &mut field);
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
    let hut = plan_hut(&course, &field);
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
        plan_closed_scatter(&field, &theme, &placed, trail, cancel)?;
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
            mesh: build_road_ribbon_data(&road_samples, RIBBON_WIDTH_M),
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
            let instances = scenery::plan_chunk(&field, &theme, layer, coord.x, coord.z, &[]);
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
        let place = vec3_add([at[0], 0.0, at[2]], vec3_scale(outward, 4.65));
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
mod trail_mesh_tests {
    use pp_view::relief::snapped_edge_height;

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
}
