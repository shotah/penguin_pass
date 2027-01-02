//! A road cut into flowing ground.
//!
//! The asphalt, the verge, and a short shoulder stay at the road's own
//! height. From the shoulder the ground becomes the natural surface: a
//! smooth blend of the nearby road elevations, plus a low-frequency
//! sidehill, plus the big range further out. The bank leaving the shoulder
//! is capped at a slope grass can hold, so it cannot stand up as a wall.

use crate::roadbed::RoadIndex;

pub use pp_theme::Relief;

/// Half-width of the flat bed: asphalt, verge, and about a metre of shoulder.
pub const FLAT_M: f32 = 5.2;
/// Ground under the ribbon sample sits this far below the sample height.
pub const ROAD_BED_CLEARANCE_M: f32 = 0.22;
/// Past the trail tread, ground sink fades out over this span.
const TRAIL_SINK_FADE_M: f32 = 2.4;
/// The rut sits this far under the ribbon so the mesh stays on top.
const TRAIL_SINK_CLEARANCE_M: f32 = 0.12;
/// Steepest bank, about 32 degrees. `tan` of the angle.
pub const BANK_TAN: f32 = 0.62;

/// Vertical zero for the procedural **base map** (`base_map_height`).
///
/// Live [`crate::heightfield::Field::height`] still beds the road from centreline
/// sample Y until M5. The base map does not read JSON `grade` or [`Field`]'s
/// per-course `datum_y` (mid-sample ribbon height).
pub const BASE_MAP_DATUM_M: f32 = 0.0;

/// Distance used only to evaluate bowl and far-mix ramps for a pure `(x, z)` base
/// map, independent of any road index.
const BASE_MAP_REFERENCE_DIST_M: f32 = 2_000.0;

/// Procedural land height at `(x, z)` from theme relief and seed only.
///
/// No road index, no course grade, no earth operators (rivers, pads, notches).
/// Live [`crate::heightfield::Field::height`] keeps the road-carved stack.
#[must_use]
pub fn base_map_height(x: f32, z: f32, relief: &Relief, seed: u32) -> f32 {
    base_map_height_directed(x, z, relief, seed, 0.0)
}

/// Like [`base_map_height`], with local directed [`directed_sidehill_m`] bias.
#[must_use]
pub fn base_map_height_directed(x: f32, z: f32, relief: &Relief, seed: u32, cut_bias: f32) -> f32 {
    relief_natural_y(
        x,
        z,
        BASE_MAP_REFERENCE_DIST_M,
        BASE_MAP_DATUM_M,
        relief,
        seed,
        cut_bias,
        true,
    )
}

/// Ground height at `(x, z)`.
///
/// Inside [`FLAT_M`] of a road this is that road's height. Further out it is
/// the natural surface, pulled back so the slope away from the nearest road
/// stays under [`BANK_TAN`].
#[must_use]
pub fn land_height(x: f32, z: f32, roads: &RoadIndex, relief: &Relief, seed: u32) -> f32 {
    let (dist, road_y, field_y) = road_field(roads, x, z);
    compose(x, z, dist, road_y, field_y, relief, seed)
}

/// Directed sidehill height offset in metres for a local cut bias (`-1.0..=1.0`).
///
/// Positive `cut_bias` builds a rising hillside wall (`+side_m * 1.15` at full
/// ramp), negative drops into an open valley (`-side_m * 1.15`), and `0.0`
/// leaves the ground undirected. Smoothly blended from [`FLAT_M`] to
/// `FLAT_M + 110.0`.
#[must_use]
pub fn directed_sidehill_m(cut_bias: f32, dist_m: f32, relief: &Relief) -> f32 {
    if !cut_bias.is_finite() || cut_bias == 0.0 || dist_m <= FLAT_M {
        return 0.0;
    }
    let bias = cut_bias.clamp(-1.0, 1.0);
    let ramp = smoothstep(FLAT_M, FLAT_M + 110.0, dist_m);
    bias * relief.side_m * 1.15 * ramp
}

/// The bank, given the nearest road and the blended hillside already found.
#[must_use]
pub fn compose(
    x: f32,
    z: f32,
    dist: f32,
    road_y: f32,
    field_y: f32,
    relief: &Relief,
    seed: u32,
) -> f32 {
    compose_directed(x, z, dist, road_y, field_y, relief, seed, 0.0)
}

/// Like [`compose`], with an optional local directed `cut_bias` in `-1.0..=1.0`.
///
/// Positive `cut_bias` raises a hillside wall (left of `CutSide::Left`, right
/// of `CutSide::Right`, or both sides of `CutSide::Both`); negative lowers an
/// open valley drop-off. The bank slope remains capped by [`BANK_TAN`].
#[must_use]
#[allow(clippy::too_many_arguments)]
pub fn compose_directed(
    x: f32,
    z: f32,
    dist: f32,
    road_y: f32,
    field_y: f32,
    relief: &Relief,
    seed: u32,
    cut_bias: f32,
) -> f32 {
    if dist <= FLAT_M {
        return road_y;
    }
    let natural = relief_natural_y(x, z, dist, field_y, relief, seed, cut_bias, true);
    let delta = natural - road_y;
    let run = FLAT_M + 48.0 + delta.abs() / BANK_TAN;
    let t = smoothstep(FLAT_M, run, dist);
    road_y + delta * t
}

/// Theme sidehill, bowl, ridged far relief, terrace, and detail at `anchor_y`.
///
/// Shared by [`compose_directed`] (road-distance-dependent ramps) and
/// [`base_map_height_directed`] (fixed reference distance).
#[must_use]
#[allow(clippy::too_many_arguments)]
pub(crate) fn relief_natural_y(
    x: f32,
    z: f32,
    dist: f32,
    anchor_y: f32,
    relief: &Relief,
    seed: u32,
    cut_bias: f32,
    include_detail: bool,
) -> f32 {
    let (wx, wz) = warp(x, z, seed);
    let bias = if cut_bias.is_finite() {
        cut_bias.clamp(-1.0, 1.0)
    } else {
        0.0
    };
    let noise_keep = 1.0 - 0.75 * bias.abs();
    let side = sidehill(wx, wz, seed) * relief.side_m * noise_keep
        + directed_sidehill_m(bias, dist, relief);
    let far_mix = smoothstep(120.0, relief.rise_far_m.max(400.0), dist);
    // Gentle enclosing hillside lift beyond the shoulder (45..260 m), modulated
    // by broad low-frequency noise so rolling forested slopes frame the road
    // with occasional open valley windows instead of dropping off on both sides.
    // Suppressed on negative-bias valley drop sides so open panoramas stay clear.
    let bowl_window = smoothstep(45.0, 260.0, dist) * (1.0 - far_mix * 0.65);
    let bowl_noise = 0.5 + 0.5 * value_noise(wx / 460.0, wz / 460.0, seed.wrapping_add(29));
    let bowl_mod = smoothstep(0.18, 0.78, bowl_noise);
    let bowl_keep = 1.0 - (-bias).max(0.0);
    let bowl = bowl_window * bowl_mod * bowl_keep * relief.side_m * 0.55;
    // Soften the ridged valley baseline near the road so troughs do not sag
    // downward like a raised causeway, restoring full 0.38 depth out in the range.
    let ridge_base = 0.22 + 0.16 * far_mix;
    let mut far = (ridged(
        wx,
        wz,
        relief.wavelength_m.max(400.0),
        relief.octaves.clamp(1, 4),
        seed,
    ) - ridge_base)
        * relief.amplitude_m
        * far_mix;
    if relief.terraced {
        let stepped = terrace(anchor_y + side + bowl + far, relief.terrace_m.max(8.0));
        let mesa = smoothstep(80.0, 240.0, dist);
        far =
            (anchor_y + side + bowl + far) * (1.0 - mesa) + stepped * mesa - anchor_y - side - bowl;
    }
    let detail = if include_detail {
        value_noise(x / 55.0, z / 55.0, seed.wrapping_add(41)) * 2.2
    } else {
        0.0
    };
    let Some(floor_y) = relief.valley_floor_m else {
        return anchor_y + side + bowl + far + detail;
    };
    let mtn_t = smoothstep(
        0.0,
        relief.foothill_rise_m.max(20.0),
        (anchor_y - floor_y).max(0.0),
    );
    let side_scale = if side < 0.0 {
        0.06 + 0.94 * mtn_t
    } else {
        0.22 + 0.78 * mtn_t
    };
    let side = side * side_scale;
    let bowl = bowl * (0.20 + 0.80 * mtn_t);
    if far < 0.0 {
        far *= mtn_t;
    }
    let detail = detail * (0.35 + 0.65 * mtn_t);
    let raw_y = anchor_y + side + bowl + far + detail;
    smooth_max(raw_y, floor_y, 4.0)
}

/// Extra vertical offset on a paved pose so tyres meet the concave trail tread.
#[must_use]
pub fn trail_contact_lift_m(tread_drop_m: f32) -> f32 {
    -(ROAD_BED_CLEARANCE_M + tread_drop_m)
}

/// How far to lower terrain under the trail tread (metres).
#[must_use]
pub fn trail_ground_sink_m(distance_m: f32, tread_drop_m: f32, edge_m: f32) -> f32 {
    if distance_m <= edge_m {
        return tread_drop_m + TRAIL_SINK_CLEARANCE_M;
    }
    let fade_end = edge_m + TRAIL_SINK_FADE_M;
    if distance_m >= fade_end {
        return 0.0;
    }
    let at_edge = tread_drop_m + TRAIL_SINK_CLEARANCE_M;
    at_edge * (1.0 - smoothstep(edge_m, fade_end, distance_m))
}

/// A fine vertex on a coarse edge takes the coarse edge's straight height.
#[must_use]
pub fn snapped_edge_height(height_a: f32, height_b: f32, along: f32, a: f32, b: f32) -> f32 {
    let span = b - a;
    let u = if span.abs() < 1.0e-4 {
        0.0
    } else {
        ((along - a) / span).clamp(0.0, 1.0)
    };
    height_a + (height_b - height_a) * u
}

/// Nearest-road height for the bed, and a wider blend for the hillside.
///
/// Both heights are Gaussians over every sample, so the ground between two
/// hairpin legs is the slope between them and does not jump.
fn road_field(roads: &RoadIndex, x: f32, z: f32) -> (f32, f32, f32) {
    let Some((dist, tight, wide)) = roads.blend_heights(x, z) else {
        return (3_000.0, 0.0, 0.0);
    };
    let mix = smoothstep(6.0, 30.0, dist);
    let road_y = tight * (1.0 - mix) + wide * mix;
    (dist, road_y, wide)
}

fn sidehill(x: f32, z: f32, seed: u32) -> f32 {
    // Two long octaves. A road crossing this is a sidehill: up one side, down
    // the other, and the high side changes over a few hundred metres.
    let broad = value_noise(x / 520.0, z / 520.0, seed.wrapping_add(5));
    let mid = value_noise(x / 210.0, z / 210.0, seed.wrapping_add(19));
    broad * 0.62 + mid * 0.38
}

fn warp(x: f32, z: f32, seed: u32) -> (f32, f32) {
    let scale = 1.0 / 900.0;
    let wx = value_noise(x * scale, z * scale, seed.wrapping_add(3)) * 260.0;
    let wz = value_noise(x * scale + 30.0, z * scale, seed.wrapping_add(11)) * 260.0;
    (x + wx, z + wz)
}

fn smooth_max(a: f32, b: f32, k: f32) -> f32 {
    let h = (k - (a - b).abs()).max(0.0) / k;
    a.max(b) + h * h * k * 0.25
}

/// 0 at and below `edge0`, 1 at and above `edge1`.
#[must_use]
pub fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    if edge1 <= edge0 {
        return if x >= edge1 { 1.0 } else { 0.0 };
    }
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn ridged(x: f32, z: f32, wavelength: f32, octaves: u32, seed: u32) -> f32 {
    let mut amplitude = 1.0_f32;
    let mut frequency = 1.0 / wavelength;
    let mut sum = 0.0_f32;
    let mut norm = 0.0_f32;
    for octave in 0..octaves {
        let n = value_noise(
            x * frequency,
            z * frequency,
            seed.wrapping_add(octave.wrapping_mul(17)),
        );
        let ridge = 1.0 - n.abs();
        sum += ridge * amplitude;
        norm += amplitude;
        amplitude *= 0.45;
        frequency *= 2.0;
    }
    if norm <= 0.0 {
        0.0
    } else {
        (sum / norm).clamp(0.0, 1.0)
    }
}

fn value_noise(x: f32, z: f32, seed: u32) -> f32 {
    let x0 = x.floor() as i32;
    let z0 = z.floor() as i32;
    let fx = x - x0 as f32;
    let fz = z - z0 as f32;
    let ux = smoothstep(0.0, 1.0, fx);
    let uz = smoothstep(0.0, 1.0, fz);
    let a = hash2(x0, z0, seed);
    let b = hash2(x0 + 1, z0, seed);
    let c = hash2(x0, z0 + 1, seed);
    let d = hash2(x0 + 1, z0 + 1, seed);
    let ab = a + (b - a) * ux;
    let cd = c + (d - c) * ux;
    ab + (cd - ab) * uz
}

fn hash2(ix: i32, iz: i32, seed: u32) -> f32 {
    let mut n = seed
        .wrapping_mul(374_761_393)
        .wrapping_add((ix as u32).wrapping_mul(668_265_263))
        .wrapping_add((iz as u32).wrapping_mul(2_146_121_005));
    n = (n ^ (n >> 13)).wrapping_mul(1_274_126_177);
    n ^= n >> 16;
    (n as f32) / (u32::MAX as f32) * 2.0 - 1.0
}

fn terrace(height: f32, step: f32) -> f32 {
    let u = height / step;
    let q = u.floor();
    let along = u - q;
    let climb = smoothstep(0.82, 1.0, along);
    (q + climb) * step
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};

    fn samples_of(course: &Course) -> Vec<[f32; 3]> {
        let mut out = Vec::new();
        let mut distance = 0.0;
        let length = course.length_m();
        while distance < length {
            let p = course.position_at(distance);
            out.push([p[0], p[1], p[2]]);
            distance += 2.0;
        }
        out
    }

    fn assert_bed_and_bank(course: &Course, relief: &Relief) {
        let samples = samples_of(course);
        let roads = RoadIndex::build(&samples);
        let mut distance = 0.0;
        let length = course.length_m();
        while distance < length {
            let p = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let mut right_x = -tangent[2];
            let mut right_z = tangent[0];
            let span = (right_x * right_x + right_z * right_z).sqrt();
            if span > 1.0e-4 {
                right_x /= span;
                right_z /= span;
            }
            for offset in [-4.0_f32, -2.0, 0.0, 2.0, 4.0] {
                let x = p[0] + right_x * offset;
                let z = p[2] + right_z * offset;
                let h = land_height(x, z, &roads, relief, 7);
                let (dist, road_y, _) = road_field(&roads, x, z);
                if dist <= 4.5 {
                    assert!(
                        (h - road_y).abs() < 0.04,
                        "bed at {distance:.0} m offset {offset} is {h}, road {road_y}"
                    );
                }
            }
            for step in 0..=16 {
                let offset = FLAT_M + step as f32 * 2.5;
                let x = p[0] + right_x * offset;
                let z = p[2] + right_z * offset;
                let h = land_height(x, z, &roads, relief, 7);
                let (dist, road_y, _) = road_field(&roads, x, z);
                let allowance = (dist - FLAT_M).max(0.0) * BANK_TAN + 0.05;
                assert!(
                    (h - road_y).abs() <= allowance,
                    "bank at {distance:.0} m offset {offset} rises {} over {dist:.1} m (cap {allowance:.1})",
                    (h - road_y).abs()
                );
            }
            distance += 40.0;
        }
    }

    #[test]
    fn the_built_in_loop_keeps_its_bed_and_its_bank() {
        assert_bed_and_bank(&Course::penguin_pass(), &Relief::default());
    }

    #[test]
    fn a_generated_mountain_keeps_its_bed_and_its_bank() {
        let spec = RouteSpec::new(
            "mountain",
            11,
            10_000.0,
            Terrain::Preset(TerrainPreset::Mountain),
        );
        let course = generate(&spec).expect("mountain").course().clone();
        assert_bed_and_bank(&course, &Relief::default());
    }

    fn assert_no_steps(course: &Course, relief: &Relief) {
        let samples = samples_of(course);
        let roads = RoadIndex::build(&samples);
        let origin = course.position_at(course.length_m() * 0.25);
        let lines = [
            (origin[0], origin[2], 1.0_f32, 0.0_f32),
            (origin[0], origin[2], 0.0, 1.0),
            (origin[0] - 400.0, origin[2] - 400.0, 0.7, 0.7),
        ];
        for (x0, z0, dx, dz) in lines {
            let (_, mut prev_road_y, _) = road_field(&roads, x0, z0);
            let mut previous = land_height(x0, z0, &roads, relief, 7);
            for step in 1..700 {
                let x = x0 + dx * step as f32;
                let z = z0 + dz * step as f32;
                let (_, road_y, _) = road_field(&roads, x, z);
                let h = land_height(x, z, &roads, relief, 7);
                let jump = (h - previous).abs();
                // Grade-separated viaduct crossings switch nearest `road_y`
                // instantaneously in a raw unfiltered `RoadIndex` (in-game
                // `terrain.rs` excludes the elevated deck from `Field`).
                if (road_y - prev_road_y).abs() <= 2.5 {
                    assert!(jump <= 2.5, "step of {jump:.2} m at ({x:.0}, {z:.0})");
                }
                previous = h;
                prev_road_y = road_y;
            }
        }
    }

    #[test]
    fn the_surface_has_no_steps_across_either_course() {
        assert_no_steps(&Course::penguin_pass(), &Relief::default());
        let spec = RouteSpec::new(
            "mountain",
            11,
            10_000.0,
            Terrain::Preset(TerrainPreset::Mountain),
        );
        let course = generate(&spec).expect("mountain").course().clone();
        assert_no_steps(&course, &Relief::default());
    }

    #[test]
    fn trail_contact_lift_matches_bed_and_tread() {
        assert!((trail_contact_lift_m(0.15) - (-0.37)).abs() < 1.0e-5);
        assert!((trail_contact_lift_m(0.0) - (-0.22)).abs() < 1.0e-5);
    }

    #[test]
    fn trail_ground_sink_matches_rut_and_fade() {
        let edge = 1.65_f32;
        assert!((trail_ground_sink_m(0.0, 0.15, edge) - 0.27).abs() < 1.0e-5);
        assert!((trail_ground_sink_m(edge, 0.0, edge) - 0.12).abs() < 1.0e-5);
        assert!(trail_ground_sink_m(edge + 2.4, 0.0, edge).abs() < 1.0e-5);
        assert!(trail_ground_sink_m(edge + 3.2, 0.0, edge).abs() < 1.0e-5);
        let mid = trail_ground_sink_m(edge + 1.2, 0.0, edge);
        assert!(mid > 0.0 && mid < 0.12);
    }

    #[test]
    fn a_fine_border_vertex_lies_on_the_coarse_edge() {
        let coarse = 64.0_f32;
        let h0 = 12.0_f32;
        let h1 = 28.0_f32;
        for step in 0..=8 {
            let along = step as f32 * 8.0;
            let snapped = snapped_edge_height(h0, h1, along, 0.0, coarse);
            let u = along / coarse;
            let on_edge = h0 + (h1 - h0) * u;
            assert!((snapped - on_edge).abs() < 0.01);
        }
    }

    #[test]
    fn opposite_shoulders_are_not_the_same_flat_apron() {
        let course = Course::penguin_pass();
        let samples = samples_of(&course);
        let roads = RoadIndex::build(&samples);
        let relief = Relief::default();
        let mut differ = 0;
        let mut distance = 200.0;
        while distance < course.length_m() {
            let p = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let rx = -tangent[2];
            let rz = tangent[0];
            let span = (rx * rx + rz * rz).sqrt().max(1.0e-4);
            let left = land_height(
                p[0] - rx / span * 28.0,
                p[2] - rz / span * 28.0,
                &roads,
                &relief,
                7,
            );
            let right = land_height(
                p[0] + rx / span * 28.0,
                p[2] + rz / span * 28.0,
                &roads,
                &relief,
                7,
            );
            if (left - right).abs() > 1.5 {
                differ += 1;
            }
            distance += 80.0;
        }
        assert!(differ > 8, "shoulders stayed level, only {differ} differed");
    }

    #[test]
    fn directed_cut_bias_builds_walls_valleys_and_canyons_under_bank_cap() {
        let relief = Relief::default();
        assert_eq!(directed_sidehill_m(0.0, 80.0, &relief), 0.0);
        assert_eq!(directed_sidehill_m(1.0, FLAT_M, &relief), 0.0);
        let full = directed_sidehill_m(1.0, FLAT_M + 110.0, &relief);
        assert!((full - relief.side_m * 1.15).abs() < 1.0e-4);
        let drop = directed_sidehill_m(-1.0, FLAT_M + 110.0, &relief);
        assert!((drop + relief.side_m * 1.15).abs() < 1.0e-4);

        // Zero cut_bias matches compose bit-for-bit.
        let base = compose(120.0, -45.0, 65.0, 100.0, 100.0, &relief, 7);
        let directed_zero = compose_directed(120.0, -45.0, 65.0, 100.0, 100.0, &relief, 7, 0.0);
        assert_eq!(base.to_bits(), directed_zero.to_bits());

        // Positive bias reliably raises wall above negative valley drop,
        // while staying within BANK_TAN at every distance.
        for seed in 1..=12_u32 {
            let x = seed as f32 * 97.0;
            let z = seed as f32 * -61.0;
            let wall = compose_directed(x, z, 80.0, 100.0, 100.0, &relief, seed, 1.0);
            let valley = compose_directed(x, z, 80.0, 100.0, 100.0, &relief, seed, -1.0);
            assert!(
                wall > 100.0 + 4.0,
                "seed {seed}: wall {wall:.2} did not rise cleanly above road"
            );
            assert!(
                valley < 100.0 - 4.0,
                "seed {seed}: valley {valley:.2} did not drop cleanly below road"
            );
            assert!(
                wall - valley > 20.0,
                "seed {seed}: wall-valley spread {:.2} too small",
                wall - valley
            );
            for step in 0..=24 {
                let dist = FLAT_M + step as f32 * 3.5;
                let allowance = (dist - FLAT_M) * BANK_TAN + 0.05;
                for bias in [-1.0_f32, 0.5, 1.0] {
                    let h = compose_directed(x, z, dist, 100.0, 100.0, &relief, seed, bias);
                    assert!(
                        (h - 100.0).abs() <= allowance,
                        "bank cap violated at dist {dist:.1} bias {bias}: delta {:.2} > {allowance:.2}",
                        (h - 100.0).abs()
                    );
                }
            }
        }
    }

    #[test]
    fn valley_floor_none_matches_legacy_relief_natural_y() {
        let legacy = Relief::default();
        let mut ignored_foothill = legacy.clone();
        ignored_foothill.foothill_rise_m = 22.0;
        ignored_foothill.valley_floor_m = None;
        for iz in -6..=6 {
            for ix in -6..=6 {
                let x = ix as f32 * 137.0;
                let z = iz as f32 * -93.0;
                for dist in [65.0_f32, 150.0, 800.0, BASE_MAP_REFERENCE_DIST_M] {
                    for anchor in [0.0_f32, 42.0, 180.0, 300.0] {
                        for bias in [-0.65_f32, 0.0, 0.55] {
                            let a = relief_natural_y(x, z, dist, anchor, &legacy, 7, bias, true);
                            let b = relief_natural_y(
                                x,
                                z,
                                dist,
                                anchor,
                                &ignored_foothill,
                                7,
                                bias,
                                true,
                            );
                            assert_eq!(a.to_bits(), b.to_bits());
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn alluvial_valley_floor_clamps_plain_and_preserves_mountain_relief() {
        let valley = Relief {
            valley_floor_m: Some(-1.5),
            foothill_rise_m: 140.0,
            ..Default::default()
        };
        let dist = BASE_MAP_REFERENCE_DIST_M;
        let floor = -1.5_f32;
        let mut min_y = f32::MAX;
        let mut peak = f32::MIN;
        for iz in -10..=10 {
            for ix in -10..=10 {
                let x = ix as f32 * 160.0;
                let z = iz as f32 * 160.0;
                for cut_bias in [0.0_f32, -0.65] {
                    let y = relief_natural_y(x, z, dist, 0.0, &valley, 7, cut_bias, true);
                    min_y = min_y.min(y);
                    peak = peak.max(y);
                }
            }
        }
        assert!(
            min_y >= floor - 1.0e-3,
            "valley plain sank to {min_y:.3} m, below floor {floor}"
        );
        assert!(
            peak > 8.0,
            "distant positive ridges should frame the plain, peak was {peak:.2} m"
        );

        let x = 120.0_f32;
        let z = -45.0_f32;
        let dist_shoulder = 65.0_f32;
        let anchor_high = 300.0_f32;
        let with_floor = relief_natural_y(x, z, dist_shoulder, anchor_high, &valley, 7, 0.0, true);
        let legacy = relief_natural_y(
            x,
            z,
            dist_shoulder,
            anchor_high,
            &Relief::default(),
            7,
            0.0,
            true,
        );
        assert!(
            (with_floor - legacy).abs() < 0.25,
            "mountain sidehill should stay full strength at high anchor: {with_floor:.2} vs {legacy:.2}"
        );
    }

    #[test]
    fn alluvial_valley_floor_keeps_bed_and_bank() {
        let relief = Relief {
            valley_floor_m: Some(-1.5),
            ..Default::default()
        };
        assert_bed_and_bank(&Course::penguin_pass(), &relief);
    }

    #[test]
    fn valley_bowl_frames_undirected_hillsides_without_blocking_open_drops() {
        let relief = Relief::default();
        let mut mean_undirected = 0.0_f32;
        let mut mean_open_drop = 0.0_f32;
        let mut count = 0_usize;
        for iz in -4..=4 {
            for ix in -4..=4 {
                let x = ix as f32 * 240.0;
                let z = iz as f32 * 240.0;
                mean_undirected += compose_directed(x, z, 150.0, 100.0, 100.0, &relief, 7, 0.0);
                mean_open_drop += compose_directed(x, z, 150.0, 100.0, 100.0, &relief, 7, -1.0);
                count += 1;
            }
        }
        mean_undirected /= count as f32;
        mean_open_drop /= count as f32;
        // Undirected midground averages gently above road level instead of
        // sagging like a raised causeway on both sides.
        assert!(
            mean_undirected > 102.0,
            "expected gentle valley-bowl lift above road (100 m), got mean {mean_undirected:.2}"
        );
        // Explicit open-valley drop still falls cleanly below road level.
        assert!(
            mean_open_drop < 88.0,
            "expected open valley drop below road, got mean {mean_open_drop:.2}"
        );
    }
}
