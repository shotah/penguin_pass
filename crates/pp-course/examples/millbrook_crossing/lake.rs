use std::f64::consts::FRAC_PI_2;

use serde_json::{Value, json};

use crate::{BridgeSlot, CourseLayout, ZoneContribution};

const RIVER_DEPTH_M: f64 = 3.4;
const RIVER_SAMPLE_STEP_M: f64 = 14.0;
const BRIDGE_PERP_GUARD_M: f64 = 32.0;
const ROAD_SAMPLE_STEP_M: f64 = 10.0;
const MIN_ROAD_CLEARANCE_M: f64 = 16.0;
const TARGET_ROAD_CLEARANCE_M: f64 = 20.0;
const MAX_BEND_NUDGE_M: f64 = 12.0;

struct ChannelSpec<'a> {
    id: &'a str,
    slot: BridgeSlot,
    width_m: f64,
    /// `true` flows rider-left -> rider-right (`right = (-tz, tx)`),
    /// `false` flows rider-right -> rider-left (`left = (tz, -tx)`).
    flow_left_to_right: bool,
    upstream_m: f64,
    downstream_m: f64,
    meander_m: f64,
}

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

fn smoothstep(edge0: f64, edge1: f64, x: f64) -> f64 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn sample_road_xz(layout: &CourseLayout) -> Vec<(f64, f64)> {
    let mut pts = Vec::new();
    let mut s = 0.0;
    while s < layout.lap_m {
        let p = layout.course.position_at(s);
        pts.push((f64::from(p[0]), f64::from(p[2])));
        s += ROAD_SAMPLE_STEP_M;
    }
    pts
}

fn closest_road_point(road_pts: &[(f64, f64)], x: f64, z: f64) -> (f64, f64, f64) {
    let mut best_d2 = f64::INFINITY;
    let mut best_rx = 0.0;
    let mut best_rz = 0.0;
    for &(rx, rz) in road_pts {
        let dx = x - rx;
        let dz = z - rz;
        let d2 = dx * dx + dz * dz;
        if d2 < best_d2 {
            best_d2 = d2;
            best_rx = rx;
            best_rz = rz;
        }
    }
    (best_d2.sqrt(), best_rx, best_rz)
}

fn trace_branch(
    spec: &ChannelSpec<'_>,
    flow_x: f64,
    flow_z: f64,
    reach_m: f64,
    sign: f64,
    road_pts: &[(f64, f64)],
) -> Vec<(f64, f64)> {
    let steps = (reach_m / RIVER_SAMPLE_STEP_M).round().max(1.0) as usize;
    let step_m = reach_m / steps as f64;
    let mut out = Vec::with_capacity(steps);
    let mut prev = (spec.slot.cx, spec.slot.cz);

    for i in 1..=steps {
        let u = sign * step_m * i as f64;
        let abs_u = u.abs();
        let bend_w = smoothstep(BRIDGE_PERP_GUARD_M, BRIDGE_PERP_GUARD_M + 40.0, abs_u);
        let along = spec.meander_m * bend_w * ((u / 80.0) * FRAC_PI_2).sin();
        let mut x = spec.slot.cx + flow_x * u + spec.slot.tx * along;
        let mut z = spec.slot.cz + flow_z * u + spec.slot.tz * along;

        if abs_u > BRIDGE_PERP_GUARD_M {
            let (dist, rx, rz) = closest_road_point(road_pts, x, z);
            if dist < TARGET_ROAD_CLEARANCE_M && dist > 1.0e-6 {
                let push = (TARGET_ROAD_CLEARANCE_M - dist).min(MAX_BEND_NUDGE_M);
                x += (x - rx) / dist * push;
                z += (z - rz) / dist * push;
            }
            let (final_dist, _, _) = closest_road_point(road_pts, x, z);
            let (mid_dist, _, _) =
                closest_road_point(road_pts, 0.5 * (prev.0 + x), 0.5 * (prev.1 + z));
            if final_dist < MIN_ROAD_CLEARANCE_M || mid_dist < MIN_ROAD_CLEARANCE_M {
                break;
            }
        }

        out.push((x, z));
        prev = (x, z);
    }

    out
}

fn build_channel(spec: &ChannelSpec<'_>, water_y: f64, road_pts: &[(f64, f64)]) -> Value {
    // Right-handed Y-up frame: right = (-tz, tx), left = (tz, -tx).
    let (flow_x, flow_z) = if spec.flow_left_to_right {
        (-spec.slot.tz, spec.slot.tx)
    } else {
        (spec.slot.tz, -spec.slot.tx)
    };

    let mut upstream = trace_branch(spec, flow_x, flow_z, spec.upstream_m, -1.0, road_pts);
    upstream.reverse();
    let downstream = trace_branch(spec, flow_x, flow_z, spec.downstream_m, 1.0, road_pts);

    let mut points = Vec::with_capacity(upstream.len() + 1 + downstream.len());
    for (x, z) in upstream
        .into_iter()
        .chain(std::iter::once((spec.slot.cx, spec.slot.cz)))
        .chain(downstream)
    {
        points.push(json!({
            "x": round3(x),
            "z": round3(z),
            "water_y": water_y,
        }));
    }

    json!({
        "id": spec.id,
        "width_m": spec.width_m,
        "depth_m": RIVER_DEPTH_M,
        "points": points,
    })
}

pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let road_pts = sample_road_xz(layout);
    let water_y = layout.water_table_y;

    let channels = [
        ChannelSpec {
            id: "mill_outlet",
            slot: layout.b1,
            width_m: 18.0,
            flow_left_to_right: false,
            upstream_m: 70.0,
            downstream_m: 110.0,
            meander_m: 6.0,
        },
        ChannelSpec {
            id: "north_inlet",
            slot: layout.b2,
            width_m: 20.0,
            flow_left_to_right: false,
            upstream_m: 80.0,
            downstream_m: 100.0,
            meander_m: -6.0,
        },
        ChannelSpec {
            id: "west_outlet",
            slot: layout.b3,
            width_m: 28.0,
            flow_left_to_right: true,
            upstream_m: 110.0,
            downstream_m: 90.0,
            meander_m: 7.0,
        },
    ];

    let rivers = channels
        .iter()
        .map(|spec| build_channel(spec, water_y, &road_pts))
        .collect();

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
            "furniture": "wood-fence",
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
