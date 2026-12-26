//! Karst river and stone-arch crossing helpers for Welcome to the Jungle.

use pp_course::Course;
use serde_json::{Value, json};

/// Native `pp_bridge` span is 11.7 m; Penguin Pass creek deck is 11.6 m.
pub const BRIDGE_LEN_M: f64 = 11.6;
pub const BRIDGE_SPAN_COUNT: usize = 2;
pub const COMBINED_BRIDGE_LEN_M: f64 = BRIDGE_LEN_M * BRIDGE_SPAN_COUNT as f64;
pub const BRIDGE_DROP_M: f64 = 3.2;
pub const BRIDGE_WATER_Y: f64 = -8.5;
pub const RIVER_WIDTH_M: f64 = 22.0;

const RIVER_SAMPLE_STEP_M: f64 = 16.0;

/// Bridge-local `(along_m, across_m, water_y_ceiling_m)` for `karst_river`.
/// `+along` is forward along the road; `-across` is upstream (high valley interior).
const KARST_RIVER_WAYPOINTS: &[(f64, f64, f64)] = &[
    (-1180.0, -1680.0, 118.0),
    (-980.0, -1460.0, 102.0),
    (-780.0, -1240.0, 84.0),
    (-580.0, -1020.0, 64.0),
    (-380.0, -800.0, 42.0),
    (-220.0, -580.0, 22.0),
    (-110.0, -360.0, 8.0),
    (-48.0, -180.0, -1.5),
    (-16.0, -70.0, -6.2),
    (0.0, 0.0, BRIDGE_WATER_Y),
    (18.0, 80.0, -9.0),
    (42.0, 200.0, -10.2),
    (80.0, 380.0, -11.4),
    (140.0, 600.0, -12.2),
    (210.0, 860.0, -12.9),
    (290.0, 1140.0, -13.5),
    (370.0, 1440.0, -14.1),
    (450.0, 1760.0, -14.6),
];

fn push_point(points: &mut Vec<Value>, x: f64, z: f64, water_y: f64) {
    points.push(json!({
        "x": (x * 100.0).round() / 100.0,
        "z": (z * 100.0).round() / 100.0,
        "water_y": (water_y * 100.0).round() / 100.0,
    }));
}

fn lerp_2d(a: (f64, f64), b: (f64, f64), t: f64, ta: f64, tb: f64) -> (f64, f64) {
    let w = (t - ta) / (tb - ta);
    (a.0 + (b.0 - a.0) * w, a.1 + (b.1 - a.1) * w)
}

fn sample_centripetal_spline(ctrl: &[(f64, f64, f64)], step_m: f64) -> Vec<(f64, f64, f64)> {
    if ctrl.len() < 2 {
        return ctrl.to_vec();
    }
    let first = ctrl[0];
    let second = ctrl[1];
    let penult = ctrl[ctrl.len() - 2];
    let last = ctrl[ctrl.len() - 1];

    let mut ext = Vec::with_capacity(ctrl.len() + 2);
    ext.push((
        2.0 * first.0 - second.0,
        2.0 * first.1 - second.1,
        2.0 * first.2 - second.2,
    ));
    ext.extend_from_slice(ctrl);
    ext.push((
        2.0 * last.0 - penult.0,
        2.0 * last.1 - penult.1,
        2.0 * last.2 - penult.2,
    ));

    let mut out = vec![first];
    for i in 0..(ctrl.len() - 1) {
        let p0 = (ext[i].0, ext[i].1);
        let p1 = (ext[i + 1].0, ext[i + 1].1);
        let p2 = (ext[i + 2].0, ext[i + 2].1);
        let p3 = (ext[i + 3].0, ext[i + 3].1);
        let y1 = ext[i + 1].2;
        let y2 = ext[i + 2].2;
        let dt = |a: (f64, f64), b: (f64, f64)| -> f64 {
            (b.0 - a.0).hypot(b.1 - a.1).max(1.0e-3).sqrt()
        };
        let t0 = 0.0;
        let t1 = t0 + dt(p0, p1);
        let t2 = t1 + dt(p1, p2);
        let t3 = t2 + dt(p2, p3);
        let chord = (p2.0 - p1.0).hypot(p2.1 - p1.1);
        let samples = ((chord / step_m).round() as usize).max(1);
        for k in 1..=samples {
            let frac = k as f64 / samples as f64;
            let t = t1 + (t2 - t1) * frac;
            let a1 = lerp_2d(p0, p1, t, t0, t1);
            let a2 = lerp_2d(p1, p2, t, t1, t2);
            let a3 = lerp_2d(p2, p3, t, t2, t3);
            let b1 = lerp_2d(a1, a2, t, t0, t2);
            let b2 = lerp_2d(a2, a3, t, t1, t3);
            let xy = lerp_2d(b1, b2, t, t1, t2);
            out.push((xy.0, xy.1, y1 + (y2 - y1) * frac));
        }
    }
    out
}

pub fn min_radius_along(course: &Course, start_m: f64, length_m: f64) -> f64 {
    if length_m <= 0.0 {
        return f64::MAX;
    }
    let mut min_radius = f64::MAX;
    let mut d = start_m;
    let end = start_m + length_m;
    while d <= end {
        let curvature = f64::from(course.signed_curvature_at(d)).abs();
        if curvature > 1.0e-6 {
            min_radius = min_radius.min(1.0 / curvature);
        }
        d += 4.0;
    }
    min_radius
}

/// Pick a straight, mild-grade stone-arch span near `target_m` on the baked course.
pub fn crossing_on_straight(course: &Course, target_m: f64, deck_m: f64) -> Result<f64, String> {
    const WINDOW_M: f64 = 120.0;
    const GRADE_LIMIT: f64 = 3.5;
    const MIN_RADIUS_M: f64 = 280.0;
    const ARC_MARGIN_M: f64 = 40.0;

    let length = course.length_m();
    let mut best: Option<(f64, f64)> = None;
    let mut start = (target_m - WINDOW_M).max(deck_m);
    let limit = (target_m + WINDOW_M).min(length - deck_m);
    while start <= limit {
        let radius = min_radius_along(
            course,
            (start - ARC_MARGIN_M).max(0.0),
            deck_m + 2.0 * ARC_MARGIN_M,
        );
        if radius >= MIN_RADIUS_M {
            let g0 = f64::from(course.grade_pct_at(start));
            let g1 = f64::from(course.grade_pct_at(start + deck_m));
            let gm = f64::from(course.grade_pct_at(start + deck_m * 0.5));
            let peak = g0.abs().max(g1.abs()).max(gm.abs());
            if peak <= GRADE_LIMIT {
                let window = (start + deck_m * 0.5 - target_m).abs();
                let score = window + peak * 6.0;
                if best.is_none_or(|(_, s)| score < s) {
                    best = Some((start, score));
                }
            }
        }
        start += 2.0;
    }
    best.map(|(s, _)| (s * 10.0).round() / 10.0).ok_or_else(|| {
        format!("no stone-arch deck near {target_m:.0} m (±{WINDOW_M:.0} m, grade ≤{GRADE_LIMIT}%)")
    })
}

fn stone_arch_deck(start_m: f64) -> Value {
    json!({
        "start_m": start_m,
        "length_m": BRIDGE_LEN_M,
        "drop_m": BRIDGE_DROP_M,
        "style": "stone-arch",
        "surface": "wooden-boards",
    })
}

/// Two native-length stone-arch decks butted end-to-end on the bridge straight.
pub fn build_crossings(course: &Course, bridge_target_m: f64) -> Result<Vec<Value>, String> {
    let start_m = crossing_on_straight(course, bridge_target_m, COMBINED_BRIDGE_LEN_M)?;
    Ok(vec![
        stone_arch_deck(start_m),
        stone_arch_deck(start_m + BRIDGE_LEN_M),
    ])
}

/// Author `karst_river` from the baked ride centreline at the combined deck mid.
/// `offset_*` is zero when `course` already carries the centred start.
/// `water_y_offset` shifts every authored water height with the elevation datum.
pub fn build_rivers(
    course: &Course,
    bridge_start_m: f64,
    offset_x: f64,
    offset_z: f64,
    water_y_offset: f64,
) -> Vec<Value> {
    let mid_m = bridge_start_m + COMBINED_BRIDGE_LEN_M * 0.5;
    let p = course.position_at(mid_m);
    let t = course.tangent_at(mid_m);
    let len = f64::hypot(f64::from(t[0]), f64::from(t[2])).max(1.0e-6);
    let tx = f64::from(t[0]) / len;
    let tz = f64::from(t[2]) / len;
    let rx = -tz;
    let rz = tx;
    let cx = f64::from(p[0]) + offset_x;
    let cz = f64::from(p[2]) + offset_z;

    let local_pts = sample_centripetal_spline(KARST_RIVER_WAYPOINTS, RIVER_SAMPLE_STEP_M);
    let mut points = Vec::with_capacity(local_pts.len());
    for (along, across, water_y) in local_pts {
        let x = cx + along * tx + across * rx;
        let z = cz + along * tz + across * rz;
        push_point(&mut points, x, z, water_y + water_y_offset);
    }

    vec![json!({
        "id": "karst_river",
        "width_m": RIVER_WIDTH_M,
        "depth_m": 3.6,
        "points": points,
    })]
}
