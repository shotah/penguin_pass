//! Terrain field building and centerline sampling for mesh baking.

use pp_course::{Course, Crossing, CrossingStyle, GalleryKind, PathSample};
use pp_theme::Theme;
use pp_world::{Field, GroundNotch, GroundPlan, PlacedLandmark, PlannedChunk, SiteKind};

const ROCK_TUNNEL_PORTAL_MARGIN_M: f64 = 3.0;

/// One centerline sample without Godot vectors.
#[derive(Clone, Copy, Debug)]
pub struct CenterSample {
    pub distance_m: f64,
    pub position: [f32; 3],
    pub tangent: [f32; 3],
}

fn vec3_sub(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn vec3_len(v: [f32; 3]) -> f32 {
    (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()
}

pub fn ground_color_rgba(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> [f32; 4] {
    ground_color_rgba_inner(theme, height, slope, breakup, textured, snow_line)
}

fn ground_color_rgba_inner(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> [f32; 4] {
    let mut weight_sum = 0.0_f32;
    let mut rgb_sum = [0.0_f32; 3];
    let mut weights = [0.0_f32; 4];
    for (index, layer) in theme.ground.iter().enumerate() {
        let altitude_window = if layer.name == "snow" {
            [snow_line, snow_line + 800.0]
        } else {
            layer.altitude
        };
        let altitude = window_weight(height, altitude_window, layer.blend.max(1.0));
        let slope_w = window_weight(slope, layer.slope, layer.blend.max(0.05));
        let mut weight = altitude * slope_w;
        if layer.name == "snow" {
            weight *= smoothstep(0.25, 0.75, breakup * 0.5 + 0.5);
        }
        weight_sum += weight;
        for (channel, sum) in rgb_sum.iter_mut().enumerate() {
            *sum += layer.color[channel] * weight;
        }
        if index < 4 {
            weights[index] = weight;
        }
    }
    if weight_sum < 1.0e-4 {
        let c = theme.ground[0].color;
        return [c[0], c[1], c[2], 1.0];
    }
    if textured {
        return [
            weights[0] / weight_sum,
            weights[1] / weight_sum,
            weights[2] / weight_sum,
            weights[3] / weight_sum,
        ];
    }
    [
        rgb_sum[0] / weight_sum,
        rgb_sum[1] / weight_sum,
        rgb_sum[2] / weight_sum,
        1.0,
    ]
}

fn window_weight(value: f32, window: [f32; 2], blend: f32) -> f32 {
    let enter = smoothstep(window[0] - blend, window[0] + blend * 0.25, value);
    let leave = 1.0 - smoothstep(window[1] - blend * 0.25, window[1] + blend, value);
    enter * leave
}

/// Ribbon samples along a path window, without wrap. `from_m` is clamped to 0.
#[must_use]
pub fn sample_path_window(path: &dyn PathSample, from_m: f64, to_m: f64) -> Vec<CenterSample> {
    let from_m = from_m.max(0.0);
    if !to_m.is_finite() || to_m <= from_m {
        return Vec::new();
    }
    let mut samples = Vec::new();
    let mut distance = from_m;
    while distance < to_m {
        samples.push(sample_at_path(path, distance));
        let here = path.tangent_at(distance);
        let next = path.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    let tail = samples.last().map(|s| s.position);
    let end = sample_at_path(path, to_m);
    if tail.is_none_or(|tail| vec3_len(vec3_sub(tail, end.position)) > 0.5) {
        samples.push(end);
    }
    samples
}

pub(crate) fn sample_at_path(path: &dyn PathSample, distance_m: f64) -> CenterSample {
    let position = path.position_at(distance_m);
    let tangent = path.tangent_at(distance_m);
    CenterSample {
        distance_m,
        position: [position[0], position[1] + 0.08, position[2]],
        tangent: [tangent[0], tangent[1], tangent[2]],
    }
}

/// Shared geometry for a bridge crossing: road frame, deck height, and downhill flow.
#[derive(Clone, Copy, Debug)]
pub struct CrossingSpan {
    pub mid_m: f64,
    pub pos: [f32; 3],
    pub dir_x: f32,
    pub dir_z: f32,
    pub pitch_rad: f32,
    pub floor_y: f32,
    pub flow_x: f32,
    pub flow_z: f32,
    pub flow_yaw: f32,
    pub half_length_m: f32,
    pub length_m: f32,
    pub drop_m: f32,
}

/// Tall multi-arch viaduct vs low valley [`pp_bridge`].
#[must_use]
pub fn is_viaduct_crossing(length_m: f32, drop_m: f32) -> bool {
    length_m >= 26.0 || drop_m >= 12.0
}

/// Road centre, deck floor, and terrain-driven flow direction for one crossing.
#[must_use]
pub fn crossing_span(course: &Course, crossing: &Crossing, field: &Field) -> Option<CrossingSpan> {
    let start = course.crossing_travel_start(crossing);
    let end = start + crossing.length_m;
    let mid = start + crossing.length_m * 0.5;
    let start_pos = course.position_at(start);
    let end_pos = course.position_at(end);
    let pos = [
        (start_pos[0] + end_pos[0]) * 0.5,
        (start_pos[1] + end_pos[1]) * 0.5,
        (start_pos[2] + end_pos[2]) * 0.5,
    ];
    let mut dir_x = end_pos[0] - start_pos[0];
    let mut dir_z = end_pos[2] - start_pos[2];
    let horiz = (dir_x * dir_x + dir_z * dir_z).sqrt();
    if horiz < 1.0e-4 {
        return None;
    }
    dir_x /= horiz;
    dir_z /= horiz;
    let pitch_rad = (end_pos[1] - start_pos[1]).atan2(horiz);
    let floor_y = pos[1] + 0.08 - crossing.drop_m as f32;
    let left_x = dir_z;
    let left_z = -dir_x;
    let right_x = -dir_z;
    let right_z = dir_x;
    // Sample far enough off-road to stay outside crossing notches and tarn pads.
    let h_left = field.height(pos[0] + left_x * 42.0, pos[2] + left_z * 42.0);
    let h_right = field.height(pos[0] + right_x * 42.0, pos[2] + right_z * 42.0);
    let (flow_x, flow_z) = if h_left >= h_right {
        (right_x, right_z)
    } else {
        (left_x, left_z)
    };
    let flow_yaw = (-flow_x).atan2(-flow_z);
    Some(CrossingSpan {
        mid_m: mid,
        pos,
        dir_x,
        dir_z,
        pitch_rad,
        floor_y,
        flow_x,
        flow_z,
        flow_yaw,
        half_length_m: (crossing.length_m * 0.5) as f32,
        length_m: crossing.length_m as f32,
        drop_m: crossing.drop_m as f32,
    })
}

fn flow_offset(span: &CrossingSpan, along_m: f32, lift_y: f32) -> [f32; 3] {
    [
        span.pos[0] + span.flow_x * along_m,
        span.floor_y + lift_y,
        span.pos[2] + span.flow_z * along_m,
    ]
}

/// Ground cuts under bridge spans, shared by the live build and scatter checksum.
pub fn apply_crossing_notches(course: &Course, field: &mut Field) {
    field.set_notches(notches_for_crossings(course, field));
}

fn crossing_uses_viaduct_notch(crossing: &Crossing, span: &CrossingSpan) -> bool {
    match crossing.style {
        CrossingStyle::Viaduct => true,
        CrossingStyle::StoneArch => is_viaduct_crossing(span.length_m, span.drop_m),
        CrossingStyle::CoveredWood | CrossingStyle::IronTruss => false,
    }
}

/// True when a crossing sits on an authored river ribbon (skip modular creek kits).
#[must_use]
pub fn crossing_over_authored_river(field: &Field, span: &CrossingSpan) -> bool {
    field.is_in_river(span.pos[0], span.pos[2], 6.0)
}

pub fn notches_for_crossings(course: &Course, field: &Field) -> Vec<GroundNotch> {
    let mut notches = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let viaduct = crossing_uses_viaduct_notch(crossing, &span);
        // Inset the terrain cut cleanly inside the solid stone abutments / end piers
        // so the 4 m terrain grid does not slope down into a pit outside the bridge.
        let half_length_m = if viaduct {
            (span.half_length_m - 1.15).max(8.0)
        } else {
            match crossing.style {
                CrossingStyle::CoveredWood => (span.half_length_m - 1.85).max(4.0),
                CrossingStyle::IronTruss => (span.half_length_m - 2.25).max(8.0),
                CrossingStyle::StoneArch | CrossingStyle::Viaduct => {
                    (span.half_length_m - 1.35).max(2.0)
                }
            }
        };
        let overpass_floor = overpass_viaduct_lower_y(course, crossing)
            .map(|lower_y| lower_y - pp_ground::ROAD_BED_CLEARANCE_M);
        let floor_y = if let Some(underpass_bed_y) = overpass_floor {
            underpass_bed_y
        } else if viaduct {
            span.floor_y - 1.5 - span.half_length_m * span.pitch_rad.sin().abs()
        } else {
            span.floor_y - 0.04
        };
        notches.push(GroundNotch {
            x: span.pos[0],
            z: span.pos[2],
            dir_x: span.dir_x,
            dir_z: span.dir_z,
            half_length_m,
            half_width_m: if viaduct { 28.0 } else { 8.4 },
            floor_y,
            side_blend_m: if viaduct { 14.0 } else { 3.8 },
        });
    }
    notches
}

/// Scatter exclusions for modular water beside each bridge (no terrain pads).
#[must_use]
pub fn crossing_water_landmarks(course: &Course, field: &Field) -> Vec<PlacedLandmark> {
    let mut placed = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        if is_viaduct_crossing(span.length_m, span.drop_m)
            || crossing_over_authored_river(field, &span)
        {
            continue;
        }
        let reveal = course.position_at(span.mid_m);
        let reveal_x = reveal[0];
        let reveal_z = reveal[2];
        let upstream = flow_offset(&span, -8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_inlet_tunnel".to_owned(),
            x: upstream[0],
            z: upstream[2],
            ground_y: field.height(upstream[0], upstream[2]),
            yaw: span.flow_yaw,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
        let downstream = flow_offset(&span, 8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_outlet_tunnel".to_owned(),
            x: downstream[0],
            z: downstream[2],
            ground_y: field.height(downstream[0], downstream[2]),
            yaw: span.flow_yaw + std::f32::consts::PI,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
    }
    placed
}

/// Snapped modular water props along the downhill flow under one bridge:
/// `pp_creek_tunnel` (hillside inlet) -> `pp_creek` (bridge) -> `pp_creek_tunnel` (meadow outlet).
#[must_use]
pub fn crossing_water_pieces(span: &CrossingSpan) -> Vec<(&'static str, [f32; 3], f32)> {
    if is_viaduct_crossing(span.length_m, span.drop_m) {
        return [-16.0_f32, -8.0, 0.0, 8.0, 16.0]
            .into_iter()
            .map(|along_m| ("pp_creek", flow_offset(span, along_m, 0.0), span.flow_yaw))
            .collect();
    }
    vec![
        (
            "pp_creek_tunnel",
            flow_offset(span, -8.0, 0.0),
            span.flow_yaw,
        ),
        ("pp_creek", flow_offset(span, 0.0, 0.0), span.flow_yaw),
        (
            "pp_creek_tunnel",
            flow_offset(span, 8.0, 0.0),
            span.flow_yaw + std::f32::consts::PI,
        ),
    ]
}

const VIADUCT_OVERPASS_ABUTMENT_MARGIN_M: f64 = 3.0;
const VIADUCT_OVERPASS_ALONG_GAP_M: f64 = 120.0;
const VIADUCT_OVERPASS_PLAN_REACH_M: f32 = 25.0;
const VIADUCT_OVERPASS_MIN_CLEARANCE_M: f32 = 10.0;

fn along_track_gap(course: &Course, a: f64, b: f64) -> f64 {
    let diff = (a - b).abs();
    if course.is_closed() {
        diff.min((course.length_m() - diff).abs())
    } else {
        diff
    }
}

/// If `crossing` is a viaduct span passing at least `10 m` vertically above
/// another distinct road leg, returns the lowest underpass elevation (`y`, metres).
fn overpass_viaduct_lower_y(course: &Course, crossing: &Crossing) -> Option<f32> {
    let is_viaduct = matches!(crossing.style, CrossingStyle::Viaduct)
        || is_viaduct_crossing(crossing.length_m as f32, crossing.drop_m as f32);
    if !is_viaduct {
        return None;
    }
    let start = course.crossing_travel_start(crossing);
    let end = start + crossing.length_m;
    let length = course.length_m();
    if length < VIADUCT_OVERPASS_ALONG_GAP_M * 2.0 {
        return None;
    }
    let mut span_pts = Vec::new();
    let mut s = start + VIADUCT_OVERPASS_ABUTMENT_MARGIN_M;
    let s_end = (end - VIADUCT_OVERPASS_ABUTMENT_MARGIN_M).max(s);
    while s <= s_end {
        span_pts.push((s, course.position_at(s)));
        s += 4.0;
    }
    if span_pts.is_empty() {
        return None;
    }
    let reach_sq = VIADUCT_OVERPASS_PLAN_REACH_M * VIADUCT_OVERPASS_PLAN_REACH_M;
    let mut lowest_under: Option<f32> = None;
    let mut probe = 0.0_f64;
    while probe < length {
        let p = course.position_at(probe);
        for &(span_s, sp) in &span_pts {
            if along_track_gap(course, probe, span_s) < VIADUCT_OVERPASS_ALONG_GAP_M {
                continue;
            }
            let dx = p[0] - sp[0];
            let dz = p[2] - sp[2];
            if dx * dx + dz * dz <= reach_sq && sp[1] - p[1] >= VIADUCT_OVERPASS_MIN_CLEARANCE_M {
                lowest_under = Some(lowest_under.map_or(p[1], |prev| prev.min(p[1])));
            }
        }
        probe += 8.0;
    }
    lowest_under
}

fn overpass_viaduct_spans(course: &Course) -> Vec<(f64, f64)> {
    course
        .crossings()
        .iter()
        .filter(|crossing| overpass_viaduct_lower_y(course, crossing).is_some())
        .map(|crossing| {
            let start = course.crossing_travel_start(crossing);
            (start, start + crossing.length_m)
        })
        .collect()
}

fn in_rock_tunnel_interior(course: &Course, distance_m: f64) -> bool {
    course.galleries().iter().any(|gallery| {
        if gallery.kind != GalleryKind::RockTunnel {
            return false;
        }
        let interior_start = gallery.start_m + ROCK_TUNNEL_PORTAL_MARGIN_M;
        let interior_end = gallery.start_m + gallery.length_m - ROCK_TUNNEL_PORTAL_MARGIN_M;
        distance_m > interior_start && distance_m < interior_end
    })
}

fn in_overpass_viaduct_interior(spans: &[(f64, f64)], distance_m: f64) -> bool {
    spans.iter().any(|&(start, end)| {
        let interior_start = start + VIADUCT_OVERPASS_ABUTMENT_MARGIN_M;
        let interior_end = end - VIADUCT_OVERPASS_ABUTMENT_MARGIN_M;
        distance_m > interior_start && distance_m < interior_end
    })
}

fn roadbed_keep_mask(
    course: &Course,
    overpass_spans: &[(f64, f64)],
    sample_count: usize,
) -> Vec<bool> {
    let centerline = sample_centerline(course);
    if sample_count == centerline.len() {
        return centerline
            .iter()
            .map(|sample| {
                !in_rock_tunnel_interior(course, sample.distance_m)
                    && !in_overpass_viaduct_interior(overpass_spans, sample.distance_m)
            })
            .collect();
    }
    let denom = sample_count.saturating_sub(1).max(1) as f64;
    let length = course.length_m();
    (0..sample_count)
        .map(|i| {
            let d = length * (i as f64) / denom;
            !in_rock_tunnel_interior(course, d) && !in_overpass_viaduct_interior(overpass_spans, d)
        })
        .collect()
}

/// Closed-course [`Field`] with directed authored zones, theme relief, and bridge notches.
#[must_use]
pub fn closed_course_field(course: &Course, raw: &[[f32; 3]], theme: &Theme) -> Field {
    let has_rock_tunnel = course
        .galleries()
        .iter()
        .any(|gallery| gallery.kind == GalleryKind::RockTunnel);
    let overpass_spans = overpass_viaduct_spans(course);
    let banks = crate::road::road_bank_rad_per_centerline_sample(course);
    let (mut field, field_banks) = if has_rock_tunnel || !overpass_spans.is_empty() {
        let keep_mask = roadbed_keep_mask(course, &overpass_spans, raw.len());
        let filtered_raw: Vec<[f32; 3]> = raw
            .iter()
            .zip(&keep_mask)
            .filter_map(|(&sample, &keep)| keep.then_some(sample))
            .collect();
        let filtered_banks: Vec<f32> = if banks.len() == keep_mask.len() {
            banks
                .iter()
                .zip(&keep_mask)
                .filter_map(|(&bank, &keep)| keep.then_some(bank))
                .collect()
        } else {
            Vec::new()
        };
        (Field::new(&filtered_raw, theme.seed as i32), filtered_banks)
    } else {
        (Field::new(raw, theme.seed as i32), banks)
    };
    field.set_course_zones(course);
    field.set_trough(course);
    if field.trough().is_none()
        && theme.horizon.kind == "fjord"
        && let Some(wy) = course.water_table_y()
    {
        field.set_fjord_basin(course, wy);
    }
    if theme.ground_style == "salt_playa" {
        field.set_playa_basin(course, -2.2);
    }
    if theme.ground_style == "harbour_quay"
        && let Some(wy) = course.water_table_y()
    {
        field.set_harbour_basin(course, wy);
    }
    field.use_relief(theme.relief.clone(), theme.seed);
    field.set_snow_line(theme.relief.snow_line_m);
    if field.trough().is_none() {
        apply_crossing_notches(course, &mut field);
    }
    field.set_rivers(course.rivers().to_vec());
    field.set_water_table_y(course.water_table_y());
    field.set_gallery_mounds(crate::bake::gallery_mounds_for_course(course));
    field.set_cliffs(crate::bake::cliffs_for_course(course));
    field.set_road_banks(&field_banks);
    field
}

/// Sliding window for endless rides: short bake reach and theme snow line.
pub fn field_from_samples_streaming(
    samples: &[CenterSample],
    theme: &Theme,
    reach_m: f32,
) -> Field {
    let raw: Vec<[f32; 3]> = samples.iter().map(|sample| sample.position).collect();
    let mut field = Field::new(&raw, theme.seed as i32);
    field.use_relief_reach(theme.relief.clone(), theme.seed, reach_m);
    field.set_snow_line(theme.relief.snow_line_m);
    field
}

pub fn find_planned_chunk(plan: &GroundPlan, cx: i32, cz: i32) -> Option<&PlannedChunk> {
    plan.chunks
        .iter()
        .find(|chunk| chunk.cx == cx && chunk.cz == cz)
}

pub fn sample_centerline(course: &Course) -> Vec<CenterSample> {
    let length = course.length_m();
    let mut distances = Vec::new();
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        distances.push(start);
        distances.push(start + crossing.length_m);
    }
    let mut distance = 0.0;
    while distance < length {
        distances.push(distance);
        let here = course.tangent_at(distance);
        let next = course.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    distances.sort_by(|left, right| left.partial_cmp(right).unwrap_or(std::cmp::Ordering::Equal));
    distances.dedup_by(|left, right| (*left - *right).abs() < 1.0e-6);
    let mut samples: Vec<CenterSample> = distances
        .into_iter()
        .filter(|&d| d < length)
        .map(|d| sample_at(course, d))
        .collect();
    samples.push(sample_loop_close(course));
    samples
}

/// Travel-direction `(start_m, end_m)` for each crossing. Used to omit ribbon quads.
#[must_use]
pub fn crossing_travel_spans(course: &Course) -> Vec<(f64, f64)> {
    course
        .crossings()
        .iter()
        .map(|crossing| {
            let start = course.crossing_travel_start(crossing);
            (start, start + crossing.length_m)
        })
        .collect()
}

fn sample_at(course: &Course, distance: f64) -> CenterSample {
    let position = course.position_at(distance);
    let tangent = course.tangent_at(distance);
    CenterSample {
        distance_m: distance,
        position: [position[0], position[1] + 0.08, position[2]],
        tangent: [tangent[0], tangent[1], tangent[2]],
    }
}

fn sample_loop_close(course: &Course) -> CenterSample {
    let position = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    CenterSample {
        distance_m: course.length_m(),
        position: [position[0], position[1] + 0.08, position[2]],
        tangent: [tangent[0], tangent[1], tangent[2]],
    }
}

pub fn detail_noise(x: f32, z: f32) -> f32 {
    let ix = (x * 0.17).floor();
    let iz = (z * 0.17).floor();
    let fx = (x * 0.17).fract();
    let fz = (z * 0.17).fract();
    let h = |a: f32, b: f32| {
        let n = a.to_bits().wrapping_mul(374761393) ^ b.to_bits().wrapping_mul(668265263);
        (n >> 8) as f32 / 16_777_216.0
    };
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uz = fz * fz * (3.0 - 2.0 * fz);
    let a = h(ix, iz);
    let b = h(ix + 1.0, iz);
    let c = h(ix, iz + 1.0);
    let d = h(ix + 1.0, iz + 1.0);
    (a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz) * 2.0 - 1.0
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}
#[cfg(test)]
mod crossing_tests {
    use std::str::FromStr;

    use super::*;
    use pp_course::Course;
    use pp_theme::Theme;

    #[test]
    fn viaduct_thresholds() {
        assert!(!is_viaduct_crossing(11.6, 2.15));
        assert!(!is_viaduct_crossing(25.9, 11.9));
        assert!(is_viaduct_crossing(26.0, 2.0));
        assert!(is_viaduct_crossing(11.6, 12.0));
        assert!(is_viaduct_crossing(44.0, 28.0));
    }

    #[test]
    fn bridge_notch_stays_narrow() {
        let course = Course::penguin_pass();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position[0], s.position[1], s.position[2]])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.use_relief(pp_theme::Theme::builtin().relief.clone(), 0);
        let notches = notches_for_crossings(&course, &field);
        assert_eq!(notches.len(), 4);
        assert!(
            notches[0].half_length_m > 4.35 && notches[0].half_length_m < 5.0,
            "bridge notch should clear the 4.35 m arch while staying inside the 5.80 m abutments: {}",
            notches[0].half_length_m
        );
        assert!((notches[0].half_width_m - 8.4).abs() < 0.01);
        assert!((notches[0].side_blend_m - 3.8).abs() < 0.01);
        for viaduct in &notches[1..] {
            assert!(
                viaduct.half_length_m > 20.8 && viaduct.half_length_m < 21.5,
                "viaduct notch should clear the outer arches while staying inside end piers: {}",
                viaduct.half_length_m
            );
            assert!((viaduct.half_width_m - 28.0).abs() < 0.01);
            assert!((viaduct.side_blend_m - 14.0).abs() < 0.01);
        }
    }

    #[test]
    fn covered_wood_notch_insets_inside_abutments() {
        let json = r#"{
            "name": "Wood",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 120.0}],
            "grade": [{"type": "hold", "length_m": 120.0, "grade_pct": 0.0}],
            "crossings": [{
                "start_m": 30.0,
                "length_m": 12.0,
                "drop_m": 2.0,
                "surface": "wooden-boards",
                "style": "covered-wood"
            }]
        }"#;
        let course = Course::from_str(json).expect("covered");
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position[0], s.position[1], s.position[2]])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.use_relief(pp_theme::Theme::builtin().relief.clone(), 0);
        let notches = notches_for_crossings(&course, &field);
        assert_eq!(notches.len(), 1);
        let half_span = (course.crossings()[0].length_m * 0.5) as f32;
        assert!((notches[0].half_length_m - (half_span - 1.85).max(4.0)).abs() < 0.01);
    }

    #[test]
    fn viaduct_water_chain_along_gorge_floor() {
        let span = CrossingSpan {
            mid_m: 100.0,
            pos: [0.0, 50.0, 0.0],
            dir_x: 0.0,
            dir_z: 1.0,
            floor_y: 20.0,
            flow_x: 1.0,
            flow_z: 0.0,
            flow_yaw: 0.0,
            half_length_m: 22.0,
            length_m: 44.0,
            drop_m: 26.0,
            pitch_rad: 0.0,
        };
        let water = crossing_water_pieces(&span);
        assert_eq!(water.len(), 5);
        assert!(water.iter().all(|(id, _, _)| *id == "pp_creek"));
        let creek = crossing_water_pieces(&CrossingSpan {
            length_m: 11.6,
            drop_m: 2.15,
            ..span
        });
        assert_eq!(creek.len(), 3);
        assert_eq!(creek[0].0, "pp_creek_tunnel");
    }

    #[test]
    fn closed_course_field_excludes_rock_tunnel_interior_under_overpass() {
        let arc_angle = 1.5 * std::f64::consts::PI;
        let arc_len = 100.0 * arc_angle;
        let climb_len = 280.0;
        let upper_flat_len = arc_len - climb_len + 200.0;
        let json = format!(
            r#"{{
                "name": "OverpassTunnel",
                "closed": false,
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": 200.0}},
                    {{"type": "arc", "radius_m": 100.0, "angle_rad": {arc_angle:.15}}},
                    {{"type": "line", "length_m": 200.0}}
                ],
                "grade": [
                    {{"type": "hold", "length_m": 200.0, "grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {climb_len:.1}, "grade_pct": 5.0}},
                    {{"type": "hold", "length_m": {upper_flat_len:.15}, "grade_pct": 0.0}}
                ],
                "galleries": [
                    {{"start_m": 10.0, "length_m": 20.0, "kind": "avalanche-gallery", "open_side": "right"}},
                    {{"start_m": 65.0, "length_m": 70.0, "kind": "rock-tunnel"}}
                ]
            }}"#
        );
        let course = Course::from_str(&json).expect("self-crossing tunnel course");
        let theme = Theme::builtin();

        assert!(!in_rock_tunnel_interior(&course, 20.0));
        assert!(!in_rock_tunnel_interior(&course, 65.0));
        assert!(!in_rock_tunnel_interior(&course, 68.0));
        assert!(in_rock_tunnel_interior(&course, 68.1));
        assert!(in_rock_tunnel_interior(&course, 100.0));
        assert!(in_rock_tunnel_interior(&course, 131.9));
        assert!(!in_rock_tunnel_interior(&course, 132.0));
        assert!(!in_rock_tunnel_interior(&course, 135.0));

        for variant in [course.clone(), course.reversed()] {
            let samples = sample_centerline(&variant);
            let raw: Vec<[f32; 3]> = samples
                .iter()
                .map(|s| [s.position[0], s.position[1], s.position[2]])
                .collect();
            let keep_mask = roadbed_keep_mask(&variant, &[], raw.len());
            let banks = crate::road::road_bank_rad_per_centerline_sample(&variant);
            assert_eq!(keep_mask.len(), raw.len());
            assert_eq!(keep_mask.len(), banks.len());
            assert!(
                keep_mask.iter().filter(|&&k| !k).count() >= 25,
                "expected ~64 m tunnel interior to omit samples"
            );

            let field = closed_course_field(&variant, &raw, &theme);

            let crossing_h = field.height(100.0, 0.0);
            assert!(
                (13.7..=14.1).contains(&crossing_h),
                "expected overpass crossing height near upper road (~13.86 m), got {crossing_h} (reversed={})",
                variant.is_reversed()
            );
            let (crossing_road_dist, crossing_road_y) = field.road(100.0, 0.0);
            assert!(
                crossing_road_dist < 1.5 && (13.7..=14.1).contains(&crossing_road_y),
                "expected roadbed at crossing to match upper road, got dist={crossing_road_dist}, y={crossing_road_y}"
            );

            for approach_x in [55.0_f32, 145.0_f32] {
                let approach_h = field.height(approach_x, 0.0);
                assert!(
                    (-0.4..=0.2).contains(&approach_h),
                    "expected approach at x={approach_x} near 0 m, got {approach_h} (reversed={})",
                    variant.is_reversed()
                );
            }

            for portal_x in [66.0_f32, 134.0_f32] {
                let (dist, road_y) = field.road(portal_x, 0.0);
                assert!(
                    dist < 1.5 && (-0.4..=0.2).contains(&road_y),
                    "expected portal threshold at x={portal_x} kept in roadbed, got dist={dist}, y={road_y}"
                );
            }
        }
    }

    #[test]
    fn penguin_pass_distant_slope_does_not_lift_finish_approach() {
        let course = Course::penguin_pass();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position[0], s.position[1], s.position[2]])
            .collect();
        let theme = Theme::builtin();
        let field = closed_course_field(&course, &raw, &theme);

        let finish_m = 16000.0_f64;
        let at = course.position_at(finish_m);
        let tangent = course.tangent_at(finish_m);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / horiz;
        let right_z = tangent[0] / horiz;
        let probe_x = at[0] + right_x * 60.0;
        let probe_z = at[2] + right_z * 60.0;
        let probe_h = field.height(probe_x, probe_z);
        let road_h = field.height(at[0], at[2]);
        assert!(
            probe_h < 80.0,
            "finish approach 60 m right should stay low (probe {probe_h:.2}, road {road_h:.2})"
        );
        assert!(
            probe_h < road_h + 25.0,
            "probe should hug local road height ({probe_h:.2} vs road {road_h:.2})"
        );

        let cliff = &course.cliffs()[0];
        let face_m = cliff.start_m + cliff.length_m * 0.5;
        let face_at = course.position_at(face_m);
        let face_tangent = course.tangent_at(face_m);
        let face_horiz = (face_tangent[0] * face_tangent[0] + face_tangent[2] * face_tangent[2])
            .sqrt()
            .max(1.0e-6);
        let face_right_x = -face_tangent[2] / face_horiz;
        let face_right_z = face_tangent[0] / face_horiz;
        let crest_x = face_at[0] + face_right_x * cliff.crest_m;
        let crest_z = face_at[2] + face_right_z * cliff.crest_m;

        let mut field_plain = closed_course_field(&course, &raw, &theme);
        field_plain.set_cliffs(vec![]);
        let plain_crest = field_plain.height(crest_x, crest_z);
        let authored_crest = field.height(crest_x, crest_z);
        assert!(
            authored_crest > plain_crest + 2.0,
            "authored face near {face_m:.0} m must still raise the crest ({authored_crest:.2} vs {plain_crest:.2})"
        );
    }

    #[test]
    fn double_crossover_viaduct_overpass_keeps_lower_road_and_river_clear() {
        let course = Course::from_str(include_str!(
            "../../../../godot/routes/double_crossover/route.json"
        ))
        .expect("double_crossover route");
        let theme =
            Theme::parse(include_str!("../../../../godot/themes/gorge.json")).expect("gorge theme");
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);

        // Crossing 1 underpass at (900, 1580): lower road sits near y = 19.4 m while
        // the upper viaduct spans overhead near y = 54.5 m. Terrain must hug the lower road.
        let lower_pos = course.position_at(10_226.0);
        let underpass_ground = field.height(lower_pos[0], lower_pos[2]);
        assert!(
            (underpass_ground - (lower_pos[1] - pp_ground::ROAD_BED_CLEARANCE_M)).abs() < 0.25,
            "lower underpass road at ({:.1}, {:.1}) must sit on valley floor (ground={underpass_ground:.2} vs road={:.2})",
            lower_pos[0],
            lower_pos[2],
            lower_pos[1]
        );

        // Viaduct crossing sits over authored `gorge_river` so no floating modular creek spawns.
        let viaduct = course
            .crossings()
            .iter()
            .find(|c| matches!(c.style, CrossingStyle::Viaduct))
            .expect("viaduct crossing");
        let span = crossing_span(&course, viaduct, &field).expect("viaduct span");
        assert!(
            crossing_over_authored_river(&field, &span),
            "viaduct at ({:.1}, {:.1}) must detect authored gorge_river",
            span.pos[0],
            span.pos[2]
        );

        // Crossing 2 upper high deck (~5888 m, y = 123.1 m) sits solidly on crest terrain
        // above the lower rock tunnel (~8093 m, y = 42.6 m).
        let crest_pos = course.position_at(5_888.0);
        let crest_ground = field.height(crest_pos[0], crest_pos[2]);
        assert!(
            (crest_ground - (crest_pos[1] - pp_ground::ROAD_BED_CLEARANCE_M)).abs() < 0.25,
            "upper crest road over rock tunnel must stay supported (ground={crest_ground:.2} vs road={:.2})",
            crest_pos[1]
        );

        // Resolved gorge_river stays monotonically non-increasing downstream.
        let resolved = field.resolved_rivers();
        assert_eq!(resolved.len(), 1);
        for pair in resolved[0].points.windows(2) {
            assert!(
                pair[1].water_y <= pair[0].water_y + 1.0e-4,
                "gorge_river climbed downstream: {:.3} -> {:.3}",
                pair[0].water_y,
                pair[1].water_y
            );
        }
    }
}

mod drawn_y;
mod mesh;
mod proxy_fit;
pub use drawn_y::{drawn_terrain_ramp, drawn_terrain_y};
pub use mesh::*;
pub use proxy_fit::*;
