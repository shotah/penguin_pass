//! Asphalt, trail, and branch road ribbon meshes.

use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

use pp_core::RoadSurface;
use pp_course::{Course, LandmarkSide};
use pp_ground::ROAD_BED_CLEARANCE_M;
use pp_view::camera::road_bank_rad;
use pp_world::{BranchRoadPolyline, Field};

use crate::geom::{
    smoothstep, vec3_add, vec3_cross, vec3_dot, vec3_len, vec3_len_sq, vec3_normalize, vec3_scale,
    vec3_sub,
};
use crate::road::{
    BRANCH_CROSS_SECTION, BRANCH_EDGE_START_M, BRANCH_FLARE_SIDE_M, BRANCH_FLARE_SPAN_M,
    BRANCH_MAIN_EDGE_MIN_M, BRANCH_TAIL_DROP_M, BRANCH_TAIL_TAPER_M, BRANCH_TERRAIN_LIFT_M,
    TRAIL_CROSS, TRAIL_CROSS_DROPS, TRAIL_STRIP_WIDTH_M, TRAIL_WIDTH_M,
};
use crate::terrain::CenterSample;
use crate::types::{CenterPoint, MeshData};

const FORWARD: [f32; 3] = [0.0, 0.0, -1.0];

pub(crate) fn flat_right(tangent: [f32; 3]) -> [f32; 3] {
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
const BANK_PROFILE_STEP_M: f64 = 0.25;
const BANKED_RIBBON_STEP_M: f64 = 0.25;
/// Banked asphalt may change camber by at most this many radians per metre.
const BANK_SLEW_RAD_PER_M: f32 = 0.5_f32.to_radians();

struct BankProfile {
    step_m: f64,
    length_m: f64,
    closed: bool,
    banks: Vec<f32>,
}

fn bank_profile_cache() -> &'static Mutex<HashMap<u64, Arc<BankProfile>>> {
    static CACHE: OnceLock<Mutex<HashMap<u64, Arc<BankProfile>>>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

fn mix_u64(hash: &mut u64, value: u64) {
    *hash ^= value;
    *hash = hash.wrapping_mul(0x100000001b3);
}

fn bank_cache_key(course: &Course) -> u64 {
    let mut hash = 0xcbf29ce484222325_u64;
    mix_u64(&mut hash, course.length_m().to_bits());
    mix_u64(&mut hash, u64::from(course.is_closed()));
    mix_u64(&mut hash, u64::from(course.is_reversed()));
    mix_u64(&mut hash, u64::from(course.is_trail()));
    mix_u64(&mut hash, course.crossings().len() as u64);
    mix_u64(&mut hash, course.galleries().len() as u64);
    let length = course.length_m();
    for distance_m in [0.0, length * 0.37, length * 0.73] {
        let position = course.position_at(distance_m);
        mix_u64(&mut hash, u64::from(position[0].to_bits()));
        mix_u64(&mut hash, u64::from(position[2].to_bits()));
        mix_u64(
            &mut hash,
            course
                .surface_at(distance_m)
                .map_or(0, |surface| surface as u64 + 1),
        );
    }
    hash
}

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
            | Some(RoadSurface::SaltFlat)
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

/// Box-smoothed camber before the along-road slew limit.
fn unslewed_road_bank_rad(course: &Course, distance_m: f64) -> f32 {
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

fn slew_limit_banks_one_pass(banks: &mut [f32], max_delta: f32, closed: bool) -> bool {
    let mut changed = false;
    for i in 1..banks.len() {
        let limited = banks[i].clamp(banks[i - 1] - max_delta, banks[i - 1] + max_delta);
        if (limited - banks[i]).abs() > 1.0e-7 {
            banks[i] = limited;
            changed = true;
        }
    }
    if closed {
        let last = banks.len() - 1;
        let limited = banks[0].clamp(banks[last] - max_delta, banks[last] + max_delta);
        if (limited - banks[0]).abs() > 1.0e-7 {
            banks[0] = limited;
            changed = true;
        }
    }
    for i in (0..banks.len() - 1).rev() {
        let limited = banks[i].clamp(banks[i + 1] - max_delta, banks[i + 1] + max_delta);
        if (limited - banks[i]).abs() > 1.0e-7 {
            banks[i] = limited;
            changed = true;
        }
    }
    if closed {
        let last = banks.len() - 1;
        let limited = banks[last].clamp(banks[0] - max_delta, banks[0] + max_delta);
        if (limited - banks[last]).abs() > 1.0e-7 {
            banks[last] = limited;
            changed = true;
        }
    }
    changed
}

fn slew_limit_banks_envelope(banks: &mut [f32], max_delta: f32) {
    let len = banks.len();
    let mut lower = banks.to_vec();
    let mut upper = banks.to_vec();
    for _ in 0..2 {
        for i in 1..len {
            lower[i] = lower[i].min(lower[i - 1] + max_delta);
        }
        lower[0] = lower[0].min(lower[len - 1] + max_delta);
        for i in (0..len - 1).rev() {
            lower[i] = lower[i].min(lower[i + 1] + max_delta);
        }
        lower[len - 1] = lower[len - 1].min(lower[0] + max_delta);

        for i in 1..len {
            upper[i] = upper[i].max(upper[i - 1] - max_delta);
        }
        upper[0] = upper[0].max(upper[len - 1] - max_delta);
        for i in (0..len - 1).rev() {
            upper[i] = upper[i].max(upper[i + 1] - max_delta);
        }
        upper[len - 1] = upper[len - 1].max(upper[0] - max_delta);
    }
    for (index, bank) in banks.iter_mut().enumerate() {
        *bank = 0.5 * (lower[index] + upper[index]);
    }
}

fn slew_limit_banks(banks: &mut [f32], step_m: f32, closed: bool) {
    if banks.len() < 2 || !step_m.is_finite() || step_m <= 0.0 {
        return;
    }
    let max_delta = BANK_SLEW_RAD_PER_M * step_m;
    let max_passes = if closed { 4 } else { 1 };
    let mut need_envelope = false;
    for pass_index in 0..max_passes {
        let changed = slew_limit_banks_one_pass(banks, max_delta, closed);
        if !changed {
            break;
        }
        if closed && pass_index == max_passes - 1 {
            need_envelope = true;
        }
    }
    if need_envelope {
        slew_limit_banks_envelope(banks, max_delta);
    }
}

fn build_bank_profile(course: &Course) -> BankProfile {
    let length_m = course.length_m().max(0.0);
    let closed = course.is_closed();
    if length_m <= 1.0e-6 {
        return BankProfile {
            step_m: BANK_PROFILE_STEP_M,
            length_m,
            closed,
            banks: vec![0.0],
        };
    }
    let intervals = ((length_m / BANK_PROFILE_STEP_M).ceil() as usize).max(2);
    let sample_count = if closed { intervals } else { intervals + 1 };
    let step_m = if closed {
        length_m / sample_count as f64
    } else {
        length_m / (sample_count - 1) as f64
    };
    let mut banks = Vec::with_capacity(sample_count);
    for index in 0..sample_count {
        let distance_m = if closed {
            step_m * index as f64
        } else {
            (step_m * index as f64).min(length_m)
        };
        banks.push(unslewed_road_bank_rad(course, distance_m));
    }
    slew_limit_banks(&mut banks, step_m as f32, closed);
    BankProfile {
        step_m,
        length_m,
        closed,
        banks,
    }
}

fn bank_profile(course: &Course) -> Arc<BankProfile> {
    let key = bank_cache_key(course);
    if let Ok(cache) = bank_profile_cache().lock()
        && let Some(profile) = cache.get(&key)
    {
        return Arc::clone(profile);
    }
    let profile = Arc::new(build_bank_profile(course));
    if let Ok(mut cache) = bank_profile_cache().lock() {
        cache.insert(key, Arc::clone(&profile));
    }
    profile
}

fn bank_from_profile(profile: &BankProfile, distance_m: f64) -> f32 {
    if profile.banks.is_empty() || !distance_m.is_finite() {
        return 0.0;
    }
    let mut distance = distance_m;
    if profile.closed {
        if profile.length_m > 1.0e-6 {
            distance = distance.rem_euclid(profile.length_m);
        } else {
            return profile.banks[0];
        }
    } else {
        distance = distance.clamp(0.0, profile.length_m);
    }
    let x = if profile.step_m > 1.0e-9 {
        distance / profile.step_m
    } else {
        0.0
    };
    let i0 = (x.floor() as usize).min(profile.banks.len() - 1);
    let t = (x - i0 as f64).clamp(0.0, 1.0) as f32;
    let i1 = if profile.closed {
        (i0 + 1) % profile.banks.len()
    } else {
        (i0 + 1).min(profile.banks.len() - 1)
    };
    profile.banks[i0] + (profile.banks[i1] - profile.banks[i0]) * t
}

/// Signed road camber in radians at `distance_m`, box-smoothed, slew-limited, and faded near crossings/galleries.
#[must_use]
pub fn smoothed_road_bank_rad(course: &Course, distance_m: f64) -> f32 {
    if !distance_m.is_finite() || !road_surface_banks(course, distance_m) {
        return 0.0;
    }
    bank_from_profile(&bank_profile(course), distance_m)
}

/// Vertical tyre contact correction for banked asphalt (`+side` = rider's right).
#[must_use]
pub fn road_bank_tyre_dy(lateral_m: f32, bank_rad: f32) -> f32 {
    if !lateral_m.is_finite() || !bank_rad.is_finite() {
        return 0.0;
    }
    -lateral_m * bank_rad.sin()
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
pub(crate) const ROAD_CROSS_SECTION: [(f32, f32); 6] = [
    (0.0, 0.28),        // -3.60 m: buried 6 cm below the -0.22 m terrain bed
    (0.95 / 9.0, 0.12), // -2.84 m: gentle sloped gravel shoulder
    (1.5 / 9.0, 0.0),   // -2.40 m: left edge of flat 4.8 m carriageway
    (7.5 / 9.0, 0.0),   // +2.40 m: right edge of flat 4.8 m carriageway
    (8.05 / 9.0, 0.12), // +2.84 m: gentle sloped gravel shoulder
    (1.0, 0.28),        // +3.60 m: buried 6 cm below the -0.22 m terrain bed
];

pub(crate) fn densify_banked_samples(samples: &[CenterPoint], course: &Course) -> Vec<CenterPoint> {
    if samples.len() < 2 {
        return samples.to_vec();
    }
    let mut dense = Vec::with_capacity(samples.len() * 4);
    dense.push(samples[0]);
    for pair in samples.windows(2) {
        let start = pair[0];
        let end = pair[1];
        let span = end.distance_m - start.distance_m;
        if span > BANKED_RIBBON_STEP_M + 1.0e-4 {
            let steps = (span / BANKED_RIBBON_STEP_M).ceil() as usize;
            for index in 1..steps {
                let t = index as f64 / steps as f64;
                let distance_m = start.distance_m + span * t;
                let course_pos = course.position_at(distance_m);
                let tangent = course.tangent_at(distance_m);
                let y = start.position[1] + (end.position[1] - start.position[1]) * t as f32;
                dense.push(CenterPoint {
                    distance_m,
                    position: [course_pos[0], y, course_pos[2]],
                    tangent: [tangent[0], tangent[1], tangent[2]],
                });
            }
        }
        dense.push(end);
    }
    dense
}

fn ring_geometry_normal(
    ring_pos: &[[f32; 3]],
    ring: usize,
    point: usize,
    ring_count: usize,
    cross_count: usize,
    fallback: [f32; 3],
) -> [f32; 3] {
    let prev_ring = ring.saturating_sub(1);
    let next_ring = (ring + 1).min(ring_count - 1);
    let prev_point = point.saturating_sub(1);
    let next_point = (point + 1).min(cross_count - 1);
    let along = vec3_sub(
        ring_pos[next_ring * cross_count + point],
        ring_pos[prev_ring * cross_count + point],
    );
    let across = vec3_sub(
        ring_pos[ring * cross_count + next_point],
        ring_pos[ring * cross_count + prev_point],
    );
    let mut normal = vec3_cross(across, along);
    if vec3_len_sq(normal) < 1.0e-10 {
        return fallback;
    }
    normal = vec3_normalize(normal, fallback);
    if normal[1] < 0.0 {
        normal = vec3_scale(normal, -1.0);
    }
    normal
}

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
    let owned_samples;
    let samples = if let Some(course) = course {
        owned_samples = densify_banked_samples(samples, course);
        owned_samples.as_slice()
    } else {
        samples
    };
    let cross_count = ROAD_CROSS_SECTION.len();
    let mut ring_pos: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_fallback_nrm: Vec<[f32; 3]> = Vec::with_capacity(samples.len() * cross_count);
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
            ring_fallback_nrm.push(normal);
            ring_uv.push([u, travelled]);
        }
    }
    let mut ring_nrm = Vec::with_capacity(ring_pos.len());
    for ring in 0..samples.len() {
        for point in 0..cross_count {
            let fallback = ring_fallback_nrm[ring * cross_count + point];
            ring_nrm.push(if point == 2 || point == 3 {
                // Flat carriageway keeps analytic normals; shoulder slope skews
                // the cross-ring difference and would lift lighting off vertical.
                if course.is_some() {
                    let prev = ring.saturating_sub(1);
                    let next = (ring + 1).min(samples.len() - 1);
                    let blended = vec3_add(
                        vec3_add(ring_fallback_nrm[prev * cross_count + point], fallback),
                        ring_fallback_nrm[next * cross_count + point],
                    );
                    let mut normal = vec3_normalize(blended, fallback);
                    if normal[1] < 0.0 {
                        normal = vec3_scale(normal, -1.0);
                    }
                    normal
                } else {
                    fallback
                }
            } else {
                ring_geometry_normal(&ring_pos, ring, point, samples.len(), cross_count, fallback)
            });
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
pub(crate) const BRANCH_SEAM_BLEND_END_M: f32 = 5.20;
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
pub(crate) fn main_road_carriageway_y_at(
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

/// MikkTSpace-style tangent buffer (`tangents` is four floats per vertex).
pub(crate) fn populate_tangents(mesh: &mut MeshData) {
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

pub(crate) fn keep_scatter_clear_of_branch_roads(field: &Field, x: f32, z: f32) -> bool {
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

#[cfg(test)]
#[path = "ribbon_bank_tests.rs"]
mod bank_slew_tests;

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
}
