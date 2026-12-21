//! Crossings, real alpine creek river, avalanche gallery, rock tunnel, and named segments
//! for the 16.5 km Penguin Pass Grand Tour.

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

pub const VALLEY_BRIDGE_START_M: f64 = 120.0;
pub const VALLEY_BRIDGE_LEN_M: f64 = 11.6;
pub const VALLEY_BRIDGE_DROP_M: f64 = 2.15;
pub const WATER_TABLE_Y: f64 = -1.55;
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

/// Build the clean perpendicular alpine creek channel spanning underneath the Wooden Creek Bridge
/// (`u = -70..+70 m`) into the valley water table (`WATER_TABLE_Y = -1.55 m`).
/// Points are shifted by `(offset_x, offset_z)` to match the centered course start coordinates.
pub fn build_rivers(course: &Course, offset_x: f64, offset_z: f64) -> Vec<Value> {
    let mid_m = VALLEY_BRIDGE_START_M + VALLEY_BRIDGE_LEN_M * 0.5;
    let p = course.position_at(mid_m);
    let t = course.tangent_at(mid_m);
    let len = f64::hypot(f64::from(t[0]), f64::from(t[2])).max(1.0e-6);
    let tx = f64::from(t[0]) / len;
    let tz = f64::from(t[2]) / len;
    // Perpendicular to the bridge deck: right = (-tz, tx).
    let rx = -tz;
    let rz = tx;
    let cx = f64::from(p[0]) + offset_x;
    let cz = f64::from(p[2]) + offset_z;

    let mut points = Vec::new();
    // Run cleanly perpendicular from -70 m through bridge center to +70 m into the valley water table.
    let samples = 14_i32;
    for i in 0..=samples {
        let u = -70.0 + 140.0 * f64::from(i) / f64::from(samples);
        let x = cx + rx * u;
        let z = cz + rz * u;
        points.push(json!({
            "x": (x * 100.0).round() / 100.0,
            "z": (z * 100.0).round() / 100.0,
            "water_y": WATER_TABLE_Y,
        }));
    }

    vec![json!({
        "id": "village_creek",
        "width_m": 10.5,
        "depth_m": 2.25,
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
