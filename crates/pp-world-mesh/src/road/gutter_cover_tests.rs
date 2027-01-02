use std::str::FromStr;

use pp_course::{Course, LandmarkSide};
use pp_world::street::{STREET_INNER_EDGE_M, StreetFrame, StreetLayout};
use pp_world::{PlacedLandmark, SiteKind};
use serde_json::json;

use crate::road::gutter_cover::{
    RoadGutterBand, RoadGutterCoverage, fill_cobble_brick_gutter_kerb_colors,
};
use crate::road::ribbon::ROAD_CROSS_SECTION;
use crate::road::ribbon::build_road_ribbon_data;
use crate::road::{RIBBON_WIDTH_M, plan_road_runs};
use crate::types::CenterPoint;
use crate::types::RoadRunKind;

fn straight_course(length_m: f64) -> Course {
    let spec = json!({
        "name": "Gutter test",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": length_m}],
        "grade": [{"type": "hold", "length_m": length_m, "grade_pct": 0.0}],
        "surfaces": [{"start_m": 0.0, "length_m": length_m, "surface": "cobblestones-hard"}]
    });
    Course::from_str(&spec.to_string()).expect("straight course")
}

fn roadside_site(course: &Course, distance_m: f64, side: LandmarkSide) -> PlacedLandmark {
    let d = distance_m.clamp(0.0, course.length_m());
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-6);
    let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);
    let (right_x, right_z) = (-tz, tx);
    let road_m = 12.0_f32;
    let (x, z, yaw) = match side {
        LandmarkSide::Right => {
            let x = pos[0] + right_x * road_m;
            let z = pos[2] + right_z * road_m;
            (x, z, right_x.atan2(right_z))
        }
        LandmarkSide::Left => {
            let x = pos[0] - right_x * road_m;
            let z = pos[2] - right_z * road_m;
            (x, z, (-right_x).atan2(-right_z))
        }
        _ => (pos[0], pos[2], (-tx).atan2(-tz)),
    };
    PlacedLandmark {
        id: "street_kit".to_owned(),
        x,
        z,
        ground_y: pos[1],
        yaw,
        distance_m: d,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 30.0,
        reveal_x: pos[0],
        reveal_z: pos[2],
        reveal_m: d,
    }
}

fn synthetic_samples(step_m: f64, to_m: f64) -> Vec<CenterPoint> {
    let mut points = Vec::new();
    let mut distance_m = 0.0_f64;
    while distance_m <= to_m + 1.0e-6 {
        points.push(CenterPoint {
            distance_m,
            position: [distance_m as f32, 0.08, 0.0],
            tangent: [1.0, 0.0, 0.0],
        });
        distance_m += step_m;
    }
    points
}

const ROAD_VERTS_PER_SEG: usize = (ROAD_CROSS_SECTION.len() - 1) * 6;

fn kerb_r_at_uv(mesh: &crate::types::MeshData, seg: usize, u: f32) -> f32 {
    let strip_base = seg * ROAD_VERTS_PER_SEG;
    for col in 0..ROAD_CROSS_SECTION.len() - 1 {
        let u0 = ROAD_CROSS_SECTION[col].0;
        let u1 = ROAD_CROSS_SECTION[col + 1].0;
        if u + 1.0e-3 < u0 || u - 1.0e-3 > u1 {
            continue;
        }
        let idx = strip_base + col * 6;
        return mesh.colors[idx][0];
    }
    mesh.colors[strip_base][0]
}

#[test]
fn gutter_coverage_hides_kerbs_on_one_side_only() {
    let course = straight_course(120.0);
    let layout: StreetLayout = serde_json::from_value(json!({
        "paving": [{
            "from": 20.0,
            "to": 80.0,
            "inner": STREET_INNER_EDGE_M,
            "outer": 3.0,
            "lift": 0.0,
            "surface": "road_cobble"
        }]
    }))
    .expect("layout json");
    let site = roadside_site(&course, 0.0, LandmarkSide::Right);
    let gutters = RoadGutterCoverage::from_bands(vec![RoadGutterBand {
        frame: StreetFrame::new(&course, &site),
        band: layout.paving[0].clone(),
    }]);
    let samples = synthetic_samples(2.0, 100.0);
    let runs = plan_road_runs(&course, &samples, &[], &gutters);
    assert_eq!(runs.len(), 1);
    assert_eq!(runs[0].kind, RoadRunKind::Cobble);
    let mesh = &runs[0].mesh;
    assert_eq!(mesh.colors.len(), mesh.positions.len());
    let mid_seg = 25;
    assert!(
        kerb_r_at_uv(mesh, mid_seg, 0.9) < 0.05,
        "right shoulder drops kerb under full gutter"
    );
    assert!(
        kerb_r_at_uv(mesh, mid_seg, 0.1) > 0.95,
        "left shoulder keeps kerb without a gutter band"
    );
}

#[test]
fn gutter_coverage_tapers_to_full_kerb_outside_band() {
    let course = straight_course(120.0);
    let layout: StreetLayout = serde_json::from_value(json!({
        "paving": [{
            "from": 0.0,
            "to": 40.0,
            "inner": STREET_INNER_EDGE_M,
            "outer": 3.0,
            "taper": 20.0,
            "lift": 0.0,
            "surface": "road_cobble"
        }]
    }))
    .expect("tapered layout");
    let site = roadside_site(&course, 10.0, LandmarkSide::Right);
    let gutters = RoadGutterCoverage::from_bands(vec![RoadGutterBand {
        frame: StreetFrame::new(&course, &site),
        band: layout.paving[0].clone(),
    }]);
    let samples = synthetic_samples(2.0, 60.0);
    let runs = plan_road_runs(&course, &samples, &[], &gutters);
    let mesh = &runs[0].mesh;
    assert_eq!(mesh.colors.len(), mesh.positions.len());
    let segs = mesh.positions.len() / ROAD_VERTS_PER_SEG;
    let start_r = kerb_r_at_uv(mesh, 0, 0.9);
    let mid_r = kerb_r_at_uv(mesh, 15, 0.9);
    let end_r = kerb_r_at_uv(mesh, segs - 1, 0.9);
    assert!(
        start_r > mid_r,
        "taper start keeps more kerb ({start_r} vs {mid_r})"
    );
    assert!(
        end_r > mid_r,
        "far end outside band keeps kerb ({end_r} vs {mid_r})"
    );
    assert!(mid_r < 0.05, "mid-band full gutter drops kerb");
}

#[test]
fn cobble_run_without_gutter_coverage_keeps_empty_colors() {
    let course = straight_course(40.0);
    let samples = synthetic_samples(2.0, 40.0);
    let runs = plan_road_runs(&course, &samples, &[], &RoadGutterCoverage::default());
    assert!(runs[0].mesh.colors.is_empty());
}

#[test]
fn fill_skips_mesh_when_no_gutter_overlaps_run() {
    let course = straight_course(40.0);
    let samples = synthetic_samples(2.0, 40.0);
    let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, None);
    let mut mesh = mesh;
    let layout: StreetLayout = serde_json::from_value(json!({
        "paving": [{
            "from": 80.0,
            "to": 120.0,
            "inner": STREET_INNER_EDGE_M,
            "outer": 3.0,
            "lift": 0.0
        }]
    }))
    .expect("far layout");
    let site = roadside_site(&course, 0.0, LandmarkSide::Right);
    let gutters = RoadGutterCoverage::from_bands(vec![RoadGutterBand {
        frame: StreetFrame::new(&course, &site),
        band: layout.paving[0].clone(),
    }]);
    fill_cobble_brick_gutter_kerb_colors(&mut mesh, &samples, &course, &gutters);
    assert!(mesh.colors.is_empty());
}
