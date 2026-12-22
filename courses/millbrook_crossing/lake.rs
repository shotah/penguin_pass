use serde_json::{Value, json};

use crate::{BridgeSlot, CourseLayout, ZoneContribution};

const RIVER_DEPTH_M: f64 = 3.4;
const RIVER_SAMPLE_STEP_M: f64 = 20.0;
const BRIDGE_INNER_APPROACH_M: f64 = 35.0;
const BRIDGE_OUTER_APPROACH_M: f64 = 90.0;

/// Valley confluence in eastern Lobe 1 where the southern mountain inlet meets
/// the eastern mill stream in natural low ground east of the central highland.
const CONFLUENCE_XZ: (f64, f64) = (175.0, -540.0);

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

/// Unit horizontal vectors perpendicular to a bridge deck:
/// `(into_lobe_right, lakeward_left)` in right-handed Y-up coordinates
/// (`right = (-tz, tx)`, `left = (tz, -tx)`).
fn bridge_normals(slot: BridgeSlot) -> ((f64, f64), (f64, f64)) {
    let right = (-slot.tz, slot.tx);
    let left = (slot.tz, -slot.tx);
    (right, left)
}

fn offset_from_bridge(slot: BridgeSlot, dir: (f64, f64), dist_m: f64) -> (f64, f64) {
    (slot.cx + dir.0 * dist_m, slot.cz + dir.1 * dist_m)
}

fn lerp2(a: (f64, f64), b: (f64, f64), t: f64) -> (f64, f64) {
    (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)
}

/// Resample authored valley control waypoints along a centripetal Catmull-Rom
/// spline (`alpha = 0.5`) so every bend is smooth and free of cusps or overshoot.
fn sample_valley_spline(ctrl: &[(f64, f64)], step_m: f64) -> Vec<(f64, f64)> {
    let n = ctrl.len();
    if n < 2 {
        return ctrl.to_vec();
    }
    let mut ext = Vec::with_capacity(n + 2);
    ext.push((2.0 * ctrl[0].0 - ctrl[1].0, 2.0 * ctrl[0].1 - ctrl[1].1));
    ext.extend_from_slice(ctrl);
    ext.push((
        2.0 * ctrl[n - 1].0 - ctrl[n - 2].0,
        2.0 * ctrl[n - 1].1 - ctrl[n - 2].1,
    ));

    let knot = |ti: f64, a: (f64, f64), b: (f64, f64)| -> f64 {
        ti + (b.0 - a.0).hypot(b.1 - a.1).max(1.0e-4).sqrt()
    };

    let mut out = Vec::new();
    for i in 0..(n - 1) {
        let (p0, p1, p2, p3) = (ext[i], ext[i + 1], ext[i + 2], ext[i + 3]);
        let t0 = 0.0;
        let t1 = knot(t0, p0, p1);
        let t2 = knot(t1, p1, p2);
        let t3 = knot(t2, p2, p3);
        let seg_len = (p2.0 - p1.0).hypot(p2.1 - p1.1);
        let steps = ((seg_len / step_m).round() as usize).max(1);
        let last = if i + 2 == n { steps } else { steps - 1 };
        for k in 0..=last {
            let t = t1 + (t2 - t1) * (k as f64 / steps as f64);
            let a1 = lerp2(p0, p1, (t - t0) / (t1 - t0));
            let a2 = lerp2(p1, p2, (t - t1) / (t2 - t1));
            let a3 = lerp2(p2, p3, (t - t2) / (t3 - t2));
            let b1 = lerp2(a1, a2, (t - t0) / (t2 - t0));
            let b2 = lerp2(a2, a3, (t - t1) / (t3 - t1));
            out.push(lerp2(b1, b2, (t - t1) / (t2 - t1)));
        }
    }
    out
}

fn sample_sloped_valley_spline(ctrl: &[(f64, f64, f64)], step_m: f64) -> Vec<(f64, f64, f64)> {
    let n = ctrl.len();
    if n < 2 {
        return ctrl.to_vec();
    }
    let mut ext = Vec::with_capacity(n + 2);
    ext.push((
        2.0 * ctrl[0].0 - ctrl[1].0,
        2.0 * ctrl[0].1 - ctrl[1].1,
        2.0 * ctrl[0].2 - ctrl[1].2,
    ));
    ext.extend_from_slice(ctrl);
    ext.push((
        2.0 * ctrl[n - 1].0 - ctrl[n - 2].0,
        2.0 * ctrl[n - 1].1 - ctrl[n - 2].1,
        2.0 * ctrl[n - 1].2 - ctrl[n - 2].2,
    ));

    let knot = |ti: f64, a: (f64, f64), b: (f64, f64)| -> f64 {
        ti + (b.0 - a.0).hypot(b.1 - a.1).max(1.0e-4).sqrt()
    };

    let mut out = Vec::new();
    for i in 0..(n - 1) {
        let p0 = (ext[i].0, ext[i].1);
        let p1 = (ext[i + 1].0, ext[i + 1].1);
        let p2 = (ext[i + 2].0, ext[i + 2].1);
        let p3 = (ext[i + 3].0, ext[i + 3].1);
        let y1 = ext[i + 1].2;
        let y2 = ext[i + 2].2;
        let t0 = 0.0;
        let t1 = knot(t0, p0, p1);
        let t2 = knot(t1, p1, p2);
        let t3 = knot(t2, p2, p3);
        let seg_len = (p2.0 - p1.0).hypot(p2.1 - p1.1);
        let steps = ((seg_len / step_m).round() as usize).max(1);
        let last = if i + 2 == n { steps } else { steps - 1 };
        for k in 0..=last {
            let frac = k as f64 / steps as f64;
            let t = t1 + (t2 - t1) * frac;
            let a1 = lerp2(p0, p1, (t - t0) / (t1 - t0));
            let a2 = lerp2(p1, p2, (t - t1) / (t2 - t1));
            let a3 = lerp2(p2, p3, (t - t2) / (t3 - t2));
            let b1 = lerp2(a1, a2, (t - t0) / (t2 - t0));
            let b2 = lerp2(a2, a3, (t - t1) / (t3 - t1));
            let (x, z) = lerp2(b1, b2, (t - t1) / (t2 - t1));
            let wy = y1 + (y2 - y1) * frac;
            out.push((x, z, wy));
        }
    }
    out
}

fn river_json(id: &str, width_m: f64, water_y: f64, ctrl: &[(f64, f64)]) -> Value {
    let points: Vec<Value> = sample_valley_spline(ctrl, RIVER_SAMPLE_STEP_M)
        .into_iter()
        .map(|(x, z)| {
            json!({
                "x": round3(x),
                "z": round3(z),
                "water_y": water_y,
            })
        })
        .collect();

    json!({
        "id": id,
        "width_m": width_m,
        "depth_m": RIVER_DEPTH_M,
        "points": points,
    })
}

fn sloped_river_json(id: &str, width_m: f64, ctrl: &[(f64, f64, f64)]) -> Value {
    let points: Vec<Value> = sample_sloped_valley_spline(ctrl, RIVER_SAMPLE_STEP_M)
        .into_iter()
        .map(|(x, z, wy)| {
            json!({
                "x": round3(x),
                "z": round3(z),
                "water_y": round3(wy),
            })
        })
        .collect();

    json!({
        "id": id,
        "width_m": width_m,
        "depth_m": RIVER_DEPTH_M,
        "points": points,
    })
}

pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let water_y = layout.water_table_y;

    let (b1_in, b1_lake) = bridge_normals(layout.b1);
    let (b2_in, b2_lake) = bridge_normals(layout.b2);
    let (b3_in, b3_lake) = bridge_normals(layout.b3);

    // 1. mill_outlet (18 m): flows from the eastern Lobe 1 valley confluence
    //    past the watermill, straight under Stone Arch Bridge #1, out across
    //    the northeast alpine lake bay, and into the far NE valley beyond the
    //    world edge.
    let mill_outlet_ctrl = [
        CONFLUENCE_XZ,
        (235.0, -575.0),
        offset_from_bridge(layout.b1, b1_in, BRIDGE_OUTER_APPROACH_M),
        offset_from_bridge(layout.b1, b1_in, BRIDGE_INNER_APPROACH_M),
        (layout.b1.cx, layout.b1.cz),
        offset_from_bridge(layout.b1, b1_lake, BRIDGE_INNER_APPROACH_M),
        offset_from_bridge(layout.b1, b1_lake, BRIDGE_OUTER_APPROACH_M),
        (515.0, -895.0),
        (735.0, -1085.0),
        (1015.0, -1255.0),
        (1335.0, -1470.0),
        (1680.0, -1665.0),
        (2040.0, -1890.0),
    ];

    // 2. north_inlet (20 m): enters from the far southeastern mountain valley
    //    beyond the world edge, meanders down the broad basin east of
    //    Koppenberg into the southern lake bay, crosses squarely under
    //    Covered Wood Bridge #2, and curves along the eastern valley floor to
    //    join mill_outlet at the confluence.
    let north_inlet_ctrl = [
        (960.0, 2420.0),
        (730.0, 1980.0),
        (590.0, 1520.0),
        (415.0, 1080.0),
        (295.0, 660.0),
        (120.0, 315.0),
        offset_from_bridge(layout.b2, b2_lake, BRIDGE_OUTER_APPROACH_M),
        offset_from_bridge(layout.b2, b2_lake, BRIDGE_INNER_APPROACH_M),
        (layout.b2.cx, layout.b2.cz),
        offset_from_bridge(layout.b2, b2_in, BRIDGE_INNER_APPROACH_M),
        offset_from_bridge(layout.b2, b2_in, BRIDGE_OUTER_APPROACH_M),
        (-35.0, -205.0),
        (55.0, -330.0),
        (125.0, -445.0),
        CONFLUENCE_XZ,
    ];

    // 3. west_outlet (24 m): sloped alpine valley river rising in the deepest
    //    central Lobe 1 highland bowl (~407 m from every road, fully screened
    //    behind the +35..+51 m encircling ridge ring), flowing straight inland-
    //    to-lake away from the carriageway, easing monotonically downhill to
    //    lake elevation (-2.40 m) under Iron Truss Bridge #3, and opening
    //    seamlessly into the deep western alpine lake bay.
    let b3_in_45 = offset_from_bridge(layout.b3, b3_in, 45.0);
    let b3_in_18 = offset_from_bridge(layout.b3, b3_in, 18.0);
    let b3_lake_25 = offset_from_bridge(layout.b3, b3_lake, 25.0);
    let b3_lake_58 = offset_from_bridge(layout.b3, b3_lake, 58.0);
    let west_outlet_ctrl = [
        (-10.0, -468.0, 30.0),
        (-95.0, -482.0, 27.0),
        (-185.0, -510.0, 24.0),
        (-270.0, -552.0, 21.5),
        (-345.0, -598.0, 17.0),
        (-405.0, -624.0, 8.5),
        (b3_in_45.0, b3_in_45.1, 2.0),
        (b3_in_18.0, b3_in_18.1, -1.6),
        (layout.b3.cx, layout.b3.cz, water_y),
        (b3_lake_25.0, b3_lake_25.1, water_y),
        (b3_lake_58.0, b3_lake_58.1, water_y),
    ];

    let rivers = vec![
        river_json("mill_outlet", 18.0, water_y, &mill_outlet_ctrl),
        river_json("north_inlet", 20.0, water_y, &north_inlet_ctrl),
        sloped_river_json("west_outlet", 24.0, &west_outlet_ctrl),
    ];

    let zones = vec![
        json!({
            "id": "watermill-crossing",
            "start_m": layout.s_town_end,
            "end_m": layout.b1.mid_m + 140.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "wood-fence",
            "crowds": "low",
            "scatter_density": 0.75,
        }),
        json!({
            "id": "willow-bank",
            "start_m": 1300.0,
            "end_m": layout.b2.mid_m + 140.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "none",
            "scatter_density": 0.85,
        }),
        json!({
            "id": "waterfront-promenade",
            "start_m": layout.b3.mid_m - 120.0,
            "end_m": layout.s_finish_town_start,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "quay-wall",
            "crowds": "high",
            "scatter_density": 0.45,
        }),
    ];

    let b3_end_m = layout.b3.start_m + layout.b3.length_m;
    // Map compact dirt ("fine-dirt") -> "off-road" and weathered promenade paving
    // ("worn-asphalt") -> "concrete-plates", matching pp_core::RoadSurface labels.
    let surfaces = vec![
        json!({
            "start_m": 1300.0,
            "length_m": layout.b2.start_m - 1300.0,
            "surface": "off-road",
        }),
        json!({
            "start_m": b3_end_m,
            "length_m": layout.s_finish_town_start - b3_end_m,
            "surface": "concrete-plates",
        }),
    ];

    let landmarks = vec![
        json!({
            "id": "watermill",
            "distance_m": layout.b1.mid_m - 22.0,
            "side": "right",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "river_dock",
            "distance_m": layout.b1.mid_m + 290.0,
            "side": "left",
            "road_m": 18.0,
            "footprint_m": 12.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "willow_grove",
            "distance_m": layout.b1.mid_m + 410.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": true,
        }),
    ];

    let named_segments = vec![json!({
        "id": "waterfront-sprint",
        "name": "Waterfront Sprint",
        "kind": "sprint",
        "start_m": layout.b3.mid_m + 30.0,
        "end_m": layout.s_finish_town_start,
    })];

    ZoneContribution {
        rivers,
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}
