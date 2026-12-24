//! Crossings, real alpine creek river, avalanche gallery, rock tunnel, and named segments
//! for the 16.5 km Penguin Pass Grand Tour.

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

pub const VALLEY_BRIDGE_START_M: f64 = 120.0;
pub const VALLEY_BRIDGE_LEN_M: f64 = 11.6;
pub const VALLEY_BRIDGE_DROP_M: f64 = 2.15;
pub const BRIDGE_WATER_Y: f64 = -7.5;
pub const VIADUCT_LENGTH_M: f64 = 44.0;
pub const VIADUCT_DROP_M: f64 = 26.0;
pub const AVALANCHE_GALLERY_LENGTH_M: f64 = 72.0;
pub const ROCK_TUNNEL_LENGTH_M: f64 = 64.0;
const GALLERY_FEATURE_CLEARANCE_M: f64 = 55.0;
const GALLERY_MIN_RADIUS_AVALANCHE_M: f64 = 90.0;
const GALLERY_MIN_RADIUS_TUNNEL_M: f64 = 110.0;

fn deck_on_line_piece(built: &Built, start_m: f64, deck_m: f64, arc_margin_m: f64) -> bool {
    let end_m = start_m + deck_m;
    for piece in &built.pieces {
        if !piece.is_arc {
            continue;
        }
        let p0 = piece.s0;
        let p1 = piece.s0 + piece.length;
        if p1 <= start_m + arc_margin_m || p0 >= end_m - arc_margin_m {
            continue;
        }
        return false;
    }
    built.pieces.iter().any(|piece| {
        !piece.is_arc
            && piece.s0 + arc_margin_m <= start_m
            && end_m <= piece.s0 + piece.length - arc_margin_m
    })
}

fn crossing_on_straight(
    built: &Built,
    spans: &[Span],
    course: &Course,
    target_h: f64,
    deck_m: f64,
) -> Result<f64, String> {
    const ARC_MARGIN_M: f64 = 35.0;
    const GRADE_LIMIT: f64 = 3.0;
    const WINDOW_M: f64 = 300.0;
    let length = course.length_m();
    let target_3d = h_to_3d(spans, length, target_h);

    let mut best: Option<(f64, f64)> = None;
    let mut start_h = (target_h - WINDOW_M).max(ARC_MARGIN_M);
    let limit_h = (target_h + WINDOW_M).min(built.total_h - deck_m - ARC_MARGIN_M);
    while start_h <= limit_h {
        if deck_on_line_piece(built, start_h, deck_m, ARC_MARGIN_M) {
            let start_3d = h_to_3d(spans, length, start_h);
            let g0 = f64::from(course.grade_pct_at(start_3d));
            let g1 = f64::from(course.grade_pct_at(start_3d + deck_m));
            let gm = f64::from(course.grade_pct_at(start_3d + deck_m * 0.5));
            let peak = g0.abs().max(g1.abs()).max(gm.abs());
            if peak <= GRADE_LIMIT {
                let window = (start_3d + deck_m * 0.5 - target_3d).abs();
                let score = window + peak * 8.0;
                if best.is_none_or(|(_, best_score)| score < best_score) {
                    best = Some((start_3d, score));
                }
            }
        }
        start_h += 2.0;
    }
    best.map(|(start, _)| (start * 10.0).round() / 10.0)
        .ok_or_else(|| {
            format!(
                "no straight deck near {target_3d:.0} m (±{WINDOW_M:.0} m, grade ≤{GRADE_LIMIT}%)"
            )
        })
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

fn gallery_on_straight(
    built: &Built,
    spans: &[Span],
    course: &Course,
    target_h: f64,
    length_m: f64,
    min_radius_m: f64,
) -> Result<f64, String> {
    const ARC_MARGIN_M: f64 = 18.0;
    const WINDOW_M: f64 = 250.0;
    let total = course.length_m();
    let target_3d = h_to_3d(spans, total, target_h);

    let mut best: Option<(f64, f64)> = None;
    let mut start_h = (target_h - WINDOW_M).max(ARC_MARGIN_M);
    let limit_h = (target_h + WINDOW_M).min(built.total_h - length_m - ARC_MARGIN_M);
    while start_h <= limit_h {
        if deck_on_line_piece(built, start_h, length_m, ARC_MARGIN_M) {
            let start_3d = h_to_3d(spans, total, start_h);
            let radius = min_radius_along(course, start_3d, length_m);
            if radius >= min_radius_m {
                let window = (start_3d + length_m * 0.5 - target_3d).abs();
                if best.is_none_or(|(_, best_score)| window < best_score) {
                    best = Some((start_3d, window));
                }
            }
        }
        start_h += 2.0;
    }
    best.map(|(start, _)| (start * 10.0).round() / 10.0)
        .ok_or_else(|| {
            format!(
                "no straight gallery slot near {target_3d:.0} m (±{WINDOW_M:.0} m, radius ≥{min_radius_m:.0} m)"
            )
        })
}

pub fn build_crossings(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let v1_mid = 0.5 * (built.mark("viaduct1_start")? + built.mark("viaduct1_end")?);
    let v2_mid = 0.5 * (built.mark("viaduct2_start")? + built.mark("viaduct2_end")?);
    let v3_mid = 0.5 * (built.mark("viaduct3_start")? + built.mark("viaduct3_end")?);

    let v1 = crossing_on_straight(built, spans, course, v1_mid, VIADUCT_LENGTH_M)?;
    let v2 = crossing_on_straight(built, spans, course, v2_mid, VIADUCT_LENGTH_M)?;
    let v3 = crossing_on_straight(built, spans, course, v3_mid, VIADUCT_LENGTH_M)?;

    Ok(vec![
        json!({
            "start_m": VALLEY_BRIDGE_START_M,
            "length_m": VALLEY_BRIDGE_LEN_M,
            "drop_m": VALLEY_BRIDGE_DROP_M,
            "surface": "wooden-boards",
        }),
        json!({
            "start_m": v1,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
        json!({
            "start_m": v2,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
        json!({
            "start_m": v3,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
    ])
}

const CREEK_SAMPLE_STEP_M: f64 = 18.0;

/// Authored world-length alpine watercourse plan for `village_creek` in the
/// Wooden Creek Bridge frame: `(along_m, across_m, water_y_ceiling_m)` where
/// `(0, 0)` is the bridge deck centre, `+along_m` points forward along the
/// road (West, `-X`), `-across_m` points upstream into the central alpine
/// interior valley (`+Z`, rider-left), and `+across_m` points downstream
/// across the southern alpine valley (`-Z`, rider-right).
///
/// The corridor stays out of the deepest `-16 m` north pit (`x ≈ -1200`) and
/// `-24 m` south pit (`x ≈ -1480`), skirting their shallower shoulders so the
/// monotonic downhill water surface (`pp-ground` `resolve_river`) stays as
/// shallow as the uncut alpine relief allows without any uphill rise.
/// Both upstream and downstream ends continue well past `1024 m` rider sight.
const VILLAGE_CREEK_WAYPOINTS: &[(f64, f64, f64)] = &[
    // Upstream: central alpine interior valley (+Z, > 1024 m from all road legs)
    (-1020.0, -1500.0, 110.0),
    (-760.0, -1340.0, 90.0),
    (-560.0, -1140.0, 72.0),
    (-320.0, -940.0, 55.0),
    (-160.0, -740.0, 38.0),
    (-225.0, -550.0, 22.0),
    (-105.0, -370.0, 10.0),
    (15.0, -220.0, 2.5),
    (88.0, -120.0, -0.5),
    (74.0, -54.0, -5.0),
    (6.0, -16.0, -7.2),
    // Exact Wooden Creek Bridge midpoint
    (0.0, 0.0, BRIDGE_WATER_Y),
    // Downstream: skirt the shallower east shoulder of the south basin, then follow
    // the lowest natural southern valley saddle past 1024 m rider sight (-Z).
    (-6.0, 16.0, -7.8),
    (-78.0, 82.0, -9.0),
    (-125.0, 185.0, -11.5),
    (-45.0, 295.0, -12.0),
    (115.0, 440.0, -12.5),
    (225.0, 610.0, -12.8),
    (255.0, 795.0, -13.0),
    (145.0, 985.0, -13.2),
    (285.0, 1165.0, -13.5),
    (220.0, 1310.0, -13.8),
];

fn push_creek_point(points: &mut Vec<Value>, x: f64, z: f64, water_y: f64) {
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

/// Evaluate a centripetal Catmull-Rom spline in horizontal `(along, across)`
/// with linear `water_y` interpolation so vertical ceilings never overshoot.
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

/// Build the alpine creek under the Wooden Creek Bridge as a natural,
/// meandering world-length watercourse. Both the upstream (North) and
/// downstream (South) arms continue well past rider sight (`> 1024 m`).
/// Points are shifted by `(offset_x, offset_z)` to match the centered course start coordinates.
pub fn build_rivers(course: &Course, offset_x: f64, offset_z: f64) -> Vec<Value> {
    let mid_m = VALLEY_BRIDGE_START_M + VALLEY_BRIDGE_LEN_M * 0.5;
    let p = course.position_at(mid_m);
    let t = course.tangent_at(mid_m);
    let len = f64::hypot(f64::from(t[0]), f64::from(t[2])).max(1.0e-6);
    let tx = f64::from(t[0]) / len;
    let tz = f64::from(t[2]) / len;
    // Perpendicular to the bridge deck: right = (-tz, tx). Heading west, right is south (-Z).
    let rx = -tz;
    let rz = tx;
    let cx = f64::from(p[0]) + offset_x;
    let cz = f64::from(p[2]) + offset_z;

    let local_pts = sample_centripetal_spline(VILLAGE_CREEK_WAYPOINTS, CREEK_SAMPLE_STEP_M);
    let mut points = Vec::with_capacity(local_pts.len());
    for (along, across, water_y) in local_pts {
        let x = cx + along * tx + across * rx;
        let z = cz + along * tz + across * rz;
        push_creek_point(&mut points, x, z, water_y);
    }

    vec![json!({
        "id": "village_creek",
        "width_m": 11.4,
        "depth_m": 3.2,
        "points": points,
    })]
}

fn interval_clearance_m(start_a: f64, end_a: f64, start_b: f64, end_b: f64) -> f64 {
    if end_a < start_b {
        start_b - end_a
    } else if end_b < start_a {
        start_a - end_b
    } else {
        0.0
    }
}

/// One review cliff on the existing `cliff-cut-traverse` canyon cut.
pub fn build_cliffs(zones: &[Value]) -> Result<Vec<Value>, String> {
    let zone = zones
        .iter()
        .find(|zone| zone["id"].as_str() == Some("cliff-cut-traverse"))
        .ok_or_else(|| "missing cliff-cut-traverse zone for review cliff".to_owned())?;
    let start_m = zone["start_m"]
        .as_f64()
        .ok_or_else(|| "cliff-cut-traverse start_m missing".to_owned())?;
    let end_m = zone["end_m"]
        .as_f64()
        .ok_or_else(|| "cliff-cut-traverse end_m missing".to_owned())?;
    let side = zone["cut_side"]
        .as_str()
        .ok_or_else(|| "cliff-cut-traverse cut_side missing".to_owned())?;
    if side != "left" && side != "right" {
        return Err(format!(
            "cliff-cut-traverse cut_side must be left or right, got {side}"
        ));
    }
    let length_m = ((end_m - start_m) * 10.0).round() / 10.0;
    if length_m < 8.0 {
        return Err(format!(
            "cliff-cut-traverse length {length_m:.1} m is shorter than 8.0 m"
        ));
    }
    Ok(vec![json!({
        "start_m": start_m,
        "length_m": length_m,
        "side": side,
        "toe_m": 7.2,
        "crest_m": 9.0,
        "crest_height_m": 16.0,
        "slope_limit": 20.0,
        "fade_m": 36.0,
    })])
}

pub fn build_galleries(
    built: &Built,
    spans: &[Span],
    course: &Course,
    crossings: &[Value],
    landmarks: &[Value],
    named_segments: &[Value],
) -> Result<Vec<Value>, String> {
    // Anchor the Avalanche Gallery on the high-snow Summit Kick straight (`kick_start..ridge_start`,
    // elev ~599..607 m >= `snow_full_m = 589 m`) rather than the lower green-meadow straight.
    let kick_start_h = built.mark("kick_start")?;
    let ridge_start_h = built.mark("ridge_start")?;
    let kick_straight = built
        .pieces
        .iter()
        .find(|p| !p.is_arc && p.s0 >= kick_start_h && p.s0 + p.length <= ridge_start_h)
        .ok_or_else(|| "missing high-snow summit-kick straight for avalanche gallery".to_owned())?;
    let av_mid_h = kick_straight.s0 + kick_straight.length * 0.5;
    let avalanche_start = gallery_on_straight(
        built,
        spans,
        course,
        av_mid_h,
        AVALANCHE_GALLERY_LENGTH_M,
        GALLERY_MIN_RADIUS_AVALANCHE_M,
    )?;

    let tun_mid_h =
        0.5 * (built.mark("tunnel_straight_start")? + built.mark("tunnel_straight_end")?);
    let tunnel_start = gallery_on_straight(
        built,
        spans,
        course,
        tun_mid_h,
        ROCK_TUNNEL_LENGTH_M,
        GALLERY_MIN_RADIUS_TUNNEL_M,
    )?;

    // In `avalanche-gallery-shelf` on the snowy summit kick, mountain cut rises on the right
    // (+Z outer massif) and the open colonnade faces left (-Z sunlit valley vista).
    let avalanche_open_side = "left";

    let mut obstacles: Vec<(f64, f64)> = crossings
        .iter()
        .map(|entry| {
            let start = entry["start_m"].as_f64().unwrap_or(0.0);
            let len = entry["length_m"].as_f64().unwrap_or(0.0);
            (start, len)
        })
        .collect();
    for landmark in landmarks {
        let center = landmark["distance_m"].as_f64().unwrap_or(0.0);
        let road = landmark["footprint_m"].as_f64().unwrap_or(12.0);
        obstacles.push((center - road * 0.5, road));
    }
    for segment in named_segments {
        let start = segment["start_m"].as_f64().unwrap_or(0.0);
        let end = segment["end_m"].as_f64().unwrap_or(start);
        obstacles.push((start - 8.0, 16.0));
        obstacles.push((end - 8.0, 16.0));
    }

    for (label, start, len) in [
        (
            "avalanche gallery",
            avalanche_start,
            AVALANCHE_GALLERY_LENGTH_M,
        ),
        ("rock tunnel", tunnel_start, ROCK_TUNNEL_LENGTH_M),
    ] {
        let g0 = start;
        let g1 = start + len;
        for (obs_start, obs_len) in &obstacles {
            let gap = interval_clearance_m(g0, g1, *obs_start, obs_start + obs_len);
            if gap < GALLERY_FEATURE_CLEARANCE_M {
                return Err(format!(
                    "{label} at {start:.1}..{:.1} m has only {gap:.1} m clearance to feature at {obs_start:.1} m (need {GALLERY_FEATURE_CLEARANCE_M} m)",
                    start + len
                ));
            }
        }
    }

    Ok(vec![
        json!({
            "start_m": avalanche_start,
            "length_m": AVALANCHE_GALLERY_LENGTH_M,
            "kind": "avalanche-gallery",
            "open_side": avalanche_open_side,
        }),
        json!({
            "start_m": tunnel_start,
            "length_m": ROCK_TUNNEL_LENGTH_M,
            "kind": "rock-tunnel",
        }),
    ])
}

pub fn build_named_segments(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_climb = m3d("climb_start")?;
    let s_b0 = m3d("breather_start")?;
    let s_b1 = m3d("breather_end")?;
    let s_ridge = m3d("ridge_start")?;

    Ok(vec![
        json!({
            "id": "sprint",
            "name": "Village Creek Sprint",
            "kind": "sprint",
            "start_m": 0.0,
            "end_m": 300.0,
        }),
        json!({
            "id": "forest-gorge",
            "name": "Forest Gorge Climb",
            "kind": "climb",
            "start_m": (s_climb - 60.0).round(),
            "end_m": s_b0.round(),
            "category": "Cat 2",
        }),
        json!({
            "id": "col-du-pingouin",
            "name": "Col du Pingouin",
            "kind": "climb",
            "start_m": (s_b1 - 60.0).round(),
            "end_m": s_ridge.round(),
            "category": "Cat 1",
        }),
    ])
}

pub fn report_crossings(course: &Course, crossings: &[Value]) {
    println!("crossings:");
    for entry in crossings {
        let start = entry["start_m"].as_f64().unwrap_or(0.0);
        let len = entry["length_m"].as_f64().unwrap_or(0.0);
        let mid = start + len * 0.5;
        let elev = course.elevation_at(mid);
        let grade = course.grade_pct_at(mid);
        let surface = entry["surface"].as_str().unwrap_or("?");
        println!(
            "  {start:>9.1}..{end:>9.1} m  elev {elev:>7.2} m  grade {grade:>6.2}%  {surface}",
            end = start + len,
        );
    }
}

pub fn report_galleries(course: &Course, galleries: &[Value]) {
    println!("galleries:");
    for entry in galleries {
        let start = entry["start_m"].as_f64().unwrap_or(0.0);
        let len = entry["length_m"].as_f64().unwrap_or(0.0);
        let kind = entry["kind"].as_str().unwrap_or("?");
        let open = entry["open_side"].as_str().unwrap_or("—");
        let mid = start + len * 0.5;
        let grade = course.grade_pct_at(mid);
        let radius = min_radius_along(course, start, len);
        let radius_label = if radius.is_finite() && radius < 1.0e12 {
            format!("{radius:>6.1} m")
        } else {
            "straight".to_owned()
        };
        println!(
            "  {start:>9.1}..{end:>9.1} m  {kind:<17} open={open:<5} grade {grade:>6.2}%  min_radius {radius_label}",
            end = start + len,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn min_road_distance(course: &Course, x: f64, z: f64) -> f64 {
        let mut best = f64::INFINITY;
        let mut s = 0.0;
        let lap = course.length_m();
        while s < lap {
            let p = course.position_at(s);
            let d = (x - f64::from(p[0])).hypot(z - f64::from(p[2]));
            best = best.min(d);
            s += 10.0;
        }
        best
    }

    #[test]
    fn village_creek_meanders_across_bridge_and_past_sight() {
        let course = Course::penguin_pass();
        let rivers = build_rivers(&course, 0.0, 0.0);
        assert_eq!(rivers.len(), 1);
        let river = &rivers[0];
        assert_eq!(river["id"], "village_creek");
        let pts = river["points"].as_array().expect("points array");
        assert!(
            pts.len() >= 80,
            "expected smooth polyline, got {}",
            pts.len()
        );

        let coords: Vec<(f64, f64, f64)> = pts
            .iter()
            .map(|pt| {
                (
                    pt["x"].as_f64().unwrap(),
                    pt["z"].as_f64().unwrap(),
                    pt["water_y"].as_f64().unwrap(),
                )
            })
            .collect();

        // Passes right through the Wooden Creek Bridge centre at BRIDGE_WATER_Y.
        let bridge_mid = course.position_at(VALLEY_BRIDGE_START_M + VALLEY_BRIDGE_LEN_M * 0.5);
        let bx = f64::from(bridge_mid[0]);
        let bz = f64::from(bridge_mid[2]);
        let (bridge_err, bridge_wy) = coords
            .iter()
            .map(|&(x, z, wy)| ((x - bx).hypot(z - bz), wy))
            .min_by(|a, b| a.0.total_cmp(&b.0))
            .unwrap();
        assert!(
            bridge_err < 0.05,
            "creek should cross bridge centre, got err {bridge_err:.3} m"
        );
        assert!(
            (bridge_wy - BRIDGE_WATER_Y).abs() < 1.0e-3,
            "bridge water_y should be {BRIDGE_WATER_Y}, got {bridge_wy}"
        );

        // Monotonic non-increasing water_y ceiling from upstream source to downstream outlet.
        for w in coords.windows(2) {
            assert!(
                w[1].2 <= w[0].2 + 1.0e-3,
                "water_y should flow downhill: {} -> {}",
                w[0].2,
                w[1].2
            );
        }

        // Natural alpine meanders: wide heading spread, no ruler-straight canal.
        let mut min_h = f64::INFINITY;
        let mut max_h = f64::NEG_INFINITY;
        for w in coords.windows(2) {
            let h = (w[1].1 - w[0].1).atan2(w[1].0 - w[0].0).to_degrees();
            min_h = min_h.min(h);
            max_h = max_h.max(h);
        }
        assert!(
            max_h - min_h >= 45.0,
            "expected natural meandering heading spread, got {:.1} deg",
            max_h - min_h
        );

        // Both upstream and downstream ends leave rider sight (>= 1024 m from the road).
        let (start_x, start_z, _) = coords[0];
        let start_road_d = min_road_distance(&course, start_x, start_z);
        assert!(
            start_road_d >= 1024.0,
            "upstream end must leave sight (>= 1024 m), got {start_road_d:.1} m"
        );
        let (end_x, end_z, _) = *coords.last().unwrap();
        let end_road_d = min_road_distance(&course, end_x, end_z);
        assert!(
            end_road_d >= 1024.0,
            "downstream end must leave sight (>= 1024 m), got {end_road_d:.1} m"
        );

        // Outside the bridge corridor, never encroaches on the road.
        for &(x, z, _) in &coords {
            if (x - bx).hypot(z - bz) > 30.0 {
                let d = min_road_distance(&course, x, z);
                assert!(
                    d >= 20.0,
                    "creek encroached on road at ({x:.1}, {z:.1}): dist {d:.1} m"
                );
            }
        }
    }
}
