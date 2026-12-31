//! Karst river and stone-arch crossing helpers for Welcome to the Jungle.

use pp_course::Course;
use serde_json::{Value, json};

/// Native `pp_bridge` span is 11.7 m; Penguin Pass creek deck is 11.6 m.
pub const BRIDGE_LEN_M: f64 = 11.6;
pub const BRIDGE_SPAN_COUNT: usize = 2;
pub const COMBINED_BRIDGE_LEN_M: f64 = BRIDGE_LEN_M * BRIDGE_SPAN_COUNT as f64;
/// Flat valley water-table elevation (`m`), strictly below the `+18.0 m` valley road
/// so natural low valley basins fill cleanly at the valley bottom with zero viaduct levees.
pub const WATER_TABLE_Y: f64 = 15.0;
/// Honest vertical clearance between the stone-arch deck (`~20.9 m`) and `WATER_TABLE_Y`.
pub const BRIDGE_DROP_M: f64 = 5.9;
pub const RIVER_WIDTH_M: f64 = 20.0;

const RIVER_SAMPLE_STEP_M: f64 = 16.0;

/// `(along_m, across_m, water_y_above_table_m)` relative to the bridge midpoint.
/// `+along` follows the road tangent; `+across` is rider-right (high interior karst basin,
/// matching `cut_side = "right"`), `-across` is rider-left (open valley floor water table).
/// Flows strictly downhill R → L from the karst interior, passes orthogonally under the
/// twin stone-arch deck at `WATER_TABLE_Y`, and opens straight into the flat valley basin
/// (never running a narrow elevated canal parallel to a hillside road).
const BRIDGE_INLET_WAYPOINTS: &[(f64, f64, f64)] = &[
    (70.0, 1240.0, 44.0),
    (52.0, 960.0, 34.0),
    (32.0, 700.0, 24.0),
    (16.0, 460.0, 15.0),
    (4.0, 260.0, 7.5),
    (-2.0, 120.0, 2.5),
    (0.0, 40.0, 0.4),
    (0.0, 16.0, 0.0),
    (0.0, 0.0, 0.0),
    (0.0, -20.0, 0.0),
    (-4.0, -60.0, 0.0),
    (-12.0, -120.0, 0.0),
    (-26.0, -210.0, 0.0),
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

/// Pick a straight, mild-grade stone-arch span near `target_m` on the course.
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

fn unit_tangent_xz(course: &Course, distance_m: f64) -> (f64, f64) {
    let t = course.tangent_at(distance_m);
    let len = f64::hypot(f64::from(t[0]), f64::from(t[2])).max(1.0e-6);
    (f64::from(t[0]) / len, f64::from(t[2]) / len)
}

/// Author `karst_river` from the baked ride centreline (`course` already carries
/// the centred start, positive valley elevation datum, and `WATER_TABLE_Y`).
///
/// The inlet river descends strictly downhill from rider-RIGHT (`+across`, high interior
/// karst canyon matching `cut_side = "right"`), passes orthogonally under the twin
/// stone-arch bridge at `WATER_TABLE_Y`, and opens straight out into the flat rider-LEFT
/// valley water-table basin (zero parallel hillside viaduct channel).
pub fn build_rivers(course: &Course, bridge_start_m: f64) -> Vec<Value> {
    let mid_m = bridge_start_m + COMBINED_BRIDGE_LEN_M * 0.5;
    let p_bridge = course.position_at(mid_m);
    let (tx, tz) = unit_tangent_xz(course, mid_m);
    let rx = -tz;
    let rz = tx;
    let cx = f64::from(p_bridge[0]);
    let cz = f64::from(p_bridge[2]);

    let mut ctrl = Vec::with_capacity(BRIDGE_INLET_WAYPOINTS.len());
    for &(along, across, dy) in BRIDGE_INLET_WAYPOINTS {
        let x = cx + along * tx + across * rx;
        let z = cz + along * tz + across * rz;
        ctrl.push((x, z, WATER_TABLE_Y + dy));
    }

    let sampled = sample_centripetal_spline(&ctrl, RIVER_SAMPLE_STEP_M);
    let mut points = Vec::with_capacity(sampled.len());
    let mut max_y = f64::INFINITY;
    for (x, z, raw_y) in sampled {
        let wy = raw_y.max(WATER_TABLE_Y).min(max_y);
        max_y = wy;
        push_point(&mut points, x, z, wy);
    }

    vec![json!({
        "id": "karst_river",
        "width_m": RIVER_WIDTH_M,
        "depth_m": 3.6,
        "points": points,
    })]
}
