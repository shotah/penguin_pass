use serde_json::{Value, json};

use crate::{BridgeSlot, CourseLayout, ZoneContribution};

const RIVER_DEPTH_M: f64 = 3.4;
const RIVER_SAMPLE_STEP_M: f64 = 18.0;
const BRIDGE_GUARD_M: f64 = 52.0;

/// Central caldera river confluence inside Lobe 1 where `canyon_wash` feeds both
/// `oasis_west` and `oasis_east` on the shared `water_table_y` oasis table.
const CALDERA_CONFLUENCE: (f64, f64) = (-600.0, -490.0);

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

/// Evaluate a uniform Catmull-Rom spline through `ctrl` and arc-length resample at
/// roughly `step_m`, always keeping both endpoints exact.
fn resample_spline(ctrl: &[(f64, f64)], step_m: f64) -> Vec<(f64, f64)> {
    assert!(
        ctrl.len() >= 2,
        "river spline needs at least 2 control points"
    );
    let first = ctrl[0];
    let second = ctrl[1];
    let last = ctrl[ctrl.len() - 1];
    let prev_last = ctrl[ctrl.len() - 2];

    let mut ext = Vec::with_capacity(ctrl.len() + 2);
    ext.push((2.0 * first.0 - second.0, 2.0 * first.1 - second.1));
    ext.extend_from_slice(ctrl);
    ext.push((2.0 * last.0 - prev_last.0, 2.0 * last.1 - prev_last.1));

    let mut dense = Vec::new();
    for i in 1..(ext.len() - 2) {
        let p0 = ext[i - 1];
        let p1 = ext[i];
        let p2 = ext[i + 1];
        let p3 = ext[i + 2];
        let seg_len = (p2.0 - p1.0).hypot(p2.1 - p1.1);
        let sub = ((seg_len / 2.0).ceil() as usize).max(4);
        for j in 0..sub {
            let t = j as f64 / sub as f64;
            let t2 = t * t;
            let t3 = t2 * t;
            let x = 0.5
                * ((2.0 * p1.0)
                    + (-p0.0 + p2.0) * t
                    + (2.0 * p0.0 - 5.0 * p1.0 + 4.0 * p2.0 - p3.0) * t2
                    + (-p0.0 + 3.0 * p1.0 - 3.0 * p2.0 + p3.0) * t3);
            let z = 0.5
                * ((2.0 * p1.1)
                    + (-p0.1 + p2.1) * t
                    + (2.0 * p0.1 - 5.0 * p1.1 + 4.0 * p2.1 - p3.1) * t2
                    + (-p0.1 + 3.0 * p1.1 - 3.0 * p2.1 + p3.1) * t3);
            dense.push((x, z));
        }
    }
    dense.push(last);

    let mut arc = Vec::with_capacity(dense.len());
    arc.push(0.0);
    for w in dense.windows(2) {
        let d = (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1);
        arc.push(arc[arc.len() - 1] + d);
    }
    let total = arc[arc.len() - 1];
    let n_steps = ((total / step_m).round() as usize).max(1);

    let mut out = Vec::with_capacity(n_steps + 1);
    out.push(first);
    let mut cursor = 0usize;
    for k in 1..n_steps {
        let target = total * (k as f64) / (n_steps as f64);
        while cursor + 2 < dense.len() && arc[cursor + 1] < target {
            cursor += 1;
        }
        let s0 = arc[cursor];
        let s1 = arc[cursor + 1];
        let frac = if s1 > s0 + 1.0e-9 {
            (target - s0) / (s1 - s0)
        } else {
            0.0
        };
        let a = dense[cursor];
        let b = dense[cursor + 1];
        out.push((a.0 + (b.0 - a.0) * frac, a.1 + (b.1 - a.1) * frac));
    }
    out.push(last);
    out
}

struct ChannelPlan<'a> {
    id: &'a str,
    slot: BridgeSlot,
    width_m: f64,
    water_y: f64,
    flow: (f64, f64),
    upstream_way: &'a [(f64, f64)],
    downstream_way: &'a [(f64, f64)],
}

/// Build one authored watercourse that crosses squarely under `plan.slot` along
/// `plan.flow`. Upstream and downstream spline halves are resampled separately
/// so the exact bridge center `(slot.cx, slot.cz)` is preserved.
fn build_authored_channel(plan: &ChannelPlan<'_>) -> Value {
    let center = (plan.slot.cx, plan.slot.cz);
    let (flow_x, flow_z) = plan.flow;
    let guard_up = (
        plan.slot.cx - flow_x * BRIDGE_GUARD_M,
        plan.slot.cz - flow_z * BRIDGE_GUARD_M,
    );
    let guard_dn = (
        plan.slot.cx + flow_x * BRIDGE_GUARD_M,
        plan.slot.cz + flow_z * BRIDGE_GUARD_M,
    );

    // Include guard_dn past center when fitting the upstream spline (and guard_up
    // before center on the downstream spline) so tangents match C1 across the deck.
    let mut full_ctrl = Vec::with_capacity(plan.upstream_way.len() + plan.downstream_way.len() + 3);
    full_ctrl.extend_from_slice(plan.upstream_way);
    full_ctrl.push(guard_up);
    full_ctrl.push(center);
    full_ctrl.push(guard_dn);
    full_ctrl.extend_from_slice(plan.downstream_way);

    let center_idx = plan.upstream_way.len() + 1;
    let up_pts = resample_spline(&full_ctrl[..=center_idx], RIVER_SAMPLE_STEP_M);
    let dn_pts = resample_spline(&full_ctrl[center_idx..], RIVER_SAMPLE_STEP_M);

    let mut points = Vec::with_capacity(up_pts.len() + dn_pts.len());
    for (x, z) in up_pts.into_iter().chain(dn_pts.into_iter().skip(1)) {
        points.push(json!({
            "x": round3(x),
            "z": round3(z),
            "water_y": plan.water_y,
        }));
    }

    json!({
        "id": plan.id,
        "width_m": plan.width_m,
        "depth_m": RIVER_DEPTH_M,
        "points": points,
    })
}

/// Oasis lagoon channels, lakeside gravel shore, palms, dock, QuayWall promenade, and sprint.
pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let water_y = layout.water_table_y;

    // Right-handed Y-up frame: rider-left = (tz, -tx), rider-right = (-tz, tx).
    // On Lobe 1, rider-left faces the outer turquoise oasis lagoon and the NE canyon
    // corridor; rider-right faces the central Redrock Caldera basin.
    let (b1_lx, b1_lz) = (layout.b1.tz, -layout.b1.tx);
    let (b2_rx, b2_rz) = (-layout.b2.tz, layout.b2.tx);
    let (b3_lx, b3_lz) = (layout.b3.tz, -layout.b3.tx);

    // 1. `oasis_east` (Bridge #1, stone-arch): meanders from the central caldera
    //    confluence across the southern caldera floor, passes squarely under Bridge #1
    //    (right -> left), and opens directly into the Southern/Eastern Oasis Lagoon.
    let oasis_east = build_authored_channel(&ChannelPlan {
        id: "oasis_east",
        slot: layout.b1,
        width_m: 18.0,
        water_y,
        flow: (b1_lx, b1_lz),
        upstream_way: &[
            CALDERA_CONFLUENCE,
            (-430.0, -540.0),
            (-200.0, -555.0),
            (55.0, -535.0),
            (270.0, -575.0),
            (405.0, -670.0),
            (462.0, -770.0),
        ],
        downstream_way: &[
            (layout.b1.cx + b1_lx * 145.0, layout.b1.cz + b1_lz * 145.0),
            (layout.b1.cx + b1_lx * 245.0, layout.b1.cz + b1_lz * 245.0),
        ],
    });

    // 2. `canyon_wash` (Bridge #2, iron-truss): world-length desert canyon drainage
    //    starting deep in the NE canyon beyond rider sight (> 1,700 m from all roads),
    //    sweeping SW down the broad valley between El Mirador Mesa and the Badlands,
    //    passing squarely under Bridge #2 (left -> right), and continuing south across
    //    the central caldera floor into the caldera confluence.
    let canyon_wash = build_authored_channel(&ChannelPlan {
        id: "canyon_wash",
        slot: layout.b2,
        width_m: 24.0,
        water_y,
        flow: (b2_rx, b2_rz),
        upstream_way: &[
            (1280.0, 2050.0),
            (1020.0, 1680.0),
            (760.0, 1300.0),
            (520.0, 940.0),
            (260.0, 620.0),
            (-20.0, 360.0),
            (-305.0, 210.0),
            (-455.0, 130.0),
            (-522.0, 62.0),
        ],
        downstream_way: &[(-616.0, -180.0), (-630.0, -340.0), CALDERA_CONFLUENCE],
    });

    // 3. `oasis_west` (Bridge #3, covered-wood): leaves the central caldera confluence,
    //    sweeps SW -> WNW across the western caldera floor, passes squarely under
    //    Bridge #3 (right -> left), and opens directly into the Western Oasis Lagoon.
    let oasis_west = build_authored_channel(&ChannelPlan {
        id: "oasis_west",
        slot: layout.b3,
        width_m: 22.0,
        water_y,
        flow: (b3_lx, b3_lz),
        upstream_way: &[
            CALDERA_CONFLUENCE,
            (-645.0, -610.0),
            (-735.0, -720.0),
            (-855.0, -775.0),
        ],
        downstream_way: &[
            (layout.b3.cx + b3_lx * 150.0, layout.b3.cz + b3_lz * 150.0),
            (layout.b3.cx + b3_lx * 260.0, layout.b3.cz + b3_lz * 260.0),
        ],
    });

    let rivers = vec![oasis_east, canyon_wash, oasis_west];

    let b1_end_m = layout.b1.start_m + layout.b1.length_m;
    let b3_end_m = layout.b3.start_m + layout.b3.length_m;

    let zones = vec![
        json!({
            "id": "oasis-east-crossing",
            "start_m": layout.s_town_end,
            "end_m": layout.b1.mid_m + 140.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "stone-wall",
            "crowds": "low",
            "scatter_density": 0.70,
        }),
        json!({
            "id": "oasis-shore-gravel",
            "start_m": layout.b1.mid_m + 140.0,
            "end_m": layout.s_badlands_start,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "none",
            "scatter_density": 0.75,
        }),
        json!({
            "id": "oasis-promenade",
            "start_m": layout.b3.mid_m - 120.0,
            "end_m": layout.s_finish_town_start,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "quay-wall",
            "crowds": "high",
            "scatter_density": 0.45,
        }),
    ];

    let surfaces = vec![
        json!({
            "start_m": b1_end_m,
            "length_m": layout.s_badlands_start - b1_end_m,
            "surface": "gravel",
        }),
        json!({
            "start_m": b3_end_m,
            "length_m": layout.s_finish_town_start - b3_end_m,
            "surface": "concrete-plates",
        }),
    ];

    let landmarks = vec![
        json!({
            "id": "river_dock",
            "distance_m": layout.b1.mid_m + 105.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 12.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "oasis_palms",
            "distance_m": layout.b1.mid_m + 260.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": true,
        }),
        json!({
            "id": "oasis_palms",
            "distance_m": layout.b1.mid_m + 580.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": true,
        }),
        json!({
            "id": "oasis_palms",
            "distance_m": layout.b3.mid_m + 140.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": true,
        }),
        json!({
            "id": "oasis_palms",
            "distance_m": layout.b3.mid_m + 360.0,
            "side": "left",
            "road_m": 16.0,
            "footprint_m": 14.0,
            "parallel_to_road": true,
        }),
    ];

    let named_segments = vec![json!({
        "id": "oasis-promenade-sprint",
        "name": "Oasis Promenade Sprint",
        "kind": "sprint",
        "start_m": layout.b3.mid_m + 40.0,
        "end_m": layout.lap_m - 10.0,
    })];

    ZoneContribution {
        rivers,
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}

#[cfg(test)]
mod tests {
    use pp_course::Course;

    fn max_turn_deg(pts: &[(f64, f64)]) -> f64 {
        let mut worst = 0.0_f64;
        for w in pts.windows(3) {
            let v1 = (w[1].0 - w[0].0, w[1].1 - w[0].1);
            let v2 = (w[2].0 - w[1].0, w[2].1 - w[1].1);
            let n1 = v1.0.hypot(v1.1);
            let n2 = v2.0.hypot(v2.1);
            if n1 > 1.0e-6 && n2 > 1.0e-6 {
                let c = ((v1.0 * v2.0 + v1.1 * v2.1) / (n1 * n2)).clamp(-1.0, 1.0);
                worst = worst.max(c.acos().to_degrees());
            }
        }
        worst
    }

    #[test]
    fn redrock_watercourses_are_smooth_perpendicular_and_connected() {
        let course = Course::redrock_caldera();
        assert_eq!(course.water_table_y(), Some(-2.40));
        let rivers = course.rivers();
        assert_eq!(rivers.len(), 3);

        let crossings = course.crossings();
        assert_eq!(crossings.len(), 3);

        let mut road_xz = Vec::new();
        let mut s = 0.0;
        while s < course.length_m() {
            let p = course.position_at(s);
            road_xz.push((f64::from(p[0]), f64::from(p[2])));
            s += 8.0;
        }
        let road_dist = |x: f64, z: f64| -> f64 {
            road_xz
                .iter()
                .map(|&(rx, rz)| (x - rx).hypot(z - rz))
                .fold(f64::INFINITY, f64::min)
        };

        for (river, crossing) in rivers.iter().zip(crossings) {
            let pts: Vec<(f64, f64)> = river
                .points
                .iter()
                .map(|p| (f64::from(p.x), f64::from(p.z)))
                .collect();
            assert!(pts.len() >= 40, "{} too coarse", river.id);
            assert!(
                river
                    .points
                    .iter()
                    .all(|p| (f64::from(p.water_y) - (-2.40)).abs() < 1.0e-3),
                "{} left water_table_y",
                river.id
            );

            let len: f64 = pts
                .windows(2)
                .map(|w| (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1))
                .sum();
            let e2e = (pts[pts.len() - 1].0 - pts[0].0).hypot(pts[pts.len() - 1].1 - pts[0].1);
            assert!(
                e2e / len >= 0.75,
                "{} folded: straightness {:.3}",
                river.id,
                e2e / len
            );
            let turn = max_turn_deg(&pts);
            assert!(turn <= 15.0, "{} sharp bend: {turn:.1} deg", river.id);

            let mid_m = crossing.start_m + crossing.length_m * 0.5;
            let bp = course.position_at(mid_m);
            let bt = course.tangent_at(mid_m);
            let (bx, bz) = (f64::from(bp[0]), f64::from(bp[2]));
            let (bi, bdist) = pts
                .iter()
                .enumerate()
                .map(|(i, &(x, z))| (i, (x - bx).hypot(z - bz)))
                .min_by(|a, b| a.1.total_cmp(&b.1))
                .expect("bridge point");
            assert!(bdist < 0.05, "{} missed bridge by {bdist:.3} m", river.id);

            let prev = pts[bi.saturating_sub(1)];
            let next = pts[(bi + 1).min(pts.len() - 1)];
            let vx = next.0 - prev.0;
            let vz = next.1 - prev.1;
            let vn = vx.hypot(vz);
            let tx = f64::from(bt[0]);
            let tz = f64::from(bt[2]);
            let tn = tx.hypot(tz);
            let cross_deg = ((vx * tx + vz * tz).abs() / (vn * tn))
                .clamp(0.0, 1.0)
                .acos()
                .to_degrees();
            assert!(
                cross_deg >= 85.0,
                "{} crossed bridge at {cross_deg:.1} deg",
                river.id
            );
        }

        // Canyon wash upstream leaves rider sight (> 1024 m from road) and meets the
        // caldera confluence shared by both oasis outlets.
        let wash = &rivers[1].points;
        let wash_start = (f64::from(wash[0].x), f64::from(wash[0].z));
        assert!(
            road_dist(wash_start.0, wash_start.1) >= 1024.0,
            "canyon_wash upstream still within sight of road"
        );
        let wash_end = wash[wash.len() - 1];
        let east_start = rivers[0].points[0];
        let west_start = rivers[2].points[0];
        assert!((wash_end.x - east_start.x).hypot(wash_end.z - east_start.z) < 0.01);
        assert!((wash_end.x - west_start.x).hypot(wash_end.z - west_start.z) < 0.01);
    }
}
