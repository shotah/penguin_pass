use std::str::FromStr;

use pp_course::Course;
use pp_world::street::{STREET_INNER_EDGE_M, StreetFrame, StreetLayout};
use serde_json::json;

use super::*;
use crate::road::gutter_cover::RoadGutterBand;
use crate::road::{center_points_from_samples, plan_road_runs};
use crate::terrain::{crossing_travel_spans, sample_centerline};
use crate::types::MeshData;

fn synthetic_samples(step_m: f64, to_m: f64) -> Vec<CenterPoint> {
    let mut points = Vec::new();
    let mut distance_m = 0.0_f64;
    while distance_m <= to_m + 1.0e-6 {
        points.push(CenterPoint {
            distance_m,
            position: [distance_m as f32, 0.0, 0.0],
            tangent: [1.0, 0.0, 0.0],
        });
        distance_m += step_m;
    }
    points
}

fn cobble_course(length_m: f64) -> Course {
    let spec = json!({
        "name": "Slice cobble",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": length_m}],
        "grade": [{"type": "hold", "length_m": length_m, "grade_pct": 0.0}],
        "surfaces": [{"start_m": 0.0, "length_m": length_m, "surface": "cobblestones-hard"}]
    });
    Course::from_str(&spec.to_string()).expect("cobble course")
}

fn trail_course(length_m: f64) -> Course {
    let spec = json!({
        "name": "Slice trail",
        "kind": "trail",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": length_m}],
        "grade": [{"type": "hold", "length_m": length_m, "grade_pct": 0.0}],
        "surfaces": [{"start_m": 0.0, "length_m": length_m, "surface": "gravel"}]
    });
    Course::from_str(&spec.to_string()).expect("trail course")
}

fn asphalt_course(length_m: f64) -> Course {
    let spec = json!({
        "name": "Slice asphalt",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": length_m}],
        "grade": [{"type": "hold", "length_m": length_m, "grade_pct": 0.0}]
    });
    Course::from_str(&spec.to_string()).expect("asphalt course")
}

fn hairpin_course() -> Course {
    let spec = json!({
        "name": "Slice hairpin",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 20.0},
            {"type": "arc", "radius_m": 12.0, "angle_rad": std::f64::consts::PI},
            {"type": "line", "length_m": 20.0}
        ],
        "grade": [
            {"type": "hold", "length_m": 20.0, "grade_pct": 0.0},
            {"type": "hold", "length_m": 12.0 * std::f64::consts::PI, "grade_pct": 0.0},
            {"type": "hold", "length_m": 20.0, "grade_pct": 0.0}
        ]
    });
    Course::from_str(&spec.to_string()).expect("hairpin course")
}

fn gutter_coverage(course: &Course) -> RoadGutterCoverage {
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
    let d = 0.0;
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-6);
    let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);
    let (right_x, right_z) = (-tz, tx);
    let site = pp_world::PlacedLandmark {
        id: "street_kit".to_owned(),
        x: pos[0] + right_x * 12.0,
        z: pos[2] + right_z * 12.0,
        ground_y: pos[1],
        yaw: right_x.atan2(right_z),
        distance_m: d,
        site: pp_world::SiteKind::Roadside,
        pad: None,
        footprint_m: 30.0,
        reveal_x: pos[0],
        reveal_z: pos[2],
        reveal_m: d,
    };
    RoadGutterCoverage::from_bands(vec![RoadGutterBand {
        frame: StreetFrame::new(course, &site),
        band: layout.paving[0].clone(),
    }])
}

fn concat_meshes(runs: &[PreparedRoadRun]) -> MeshData {
    let mut out = MeshData::default();
    for run in runs {
        out.positions.extend_from_slice(&run.mesh.positions);
        out.normals.extend_from_slice(&run.mesh.normals);
        out.colors.extend_from_slice(&run.mesh.colors);
        out.uvs.extend_from_slice(&run.mesh.uvs);
        out.tangents.extend_from_slice(&run.mesh.tangents);
        out.indices.extend_from_slice(&run.mesh.indices);
    }
    out
}

fn mesh_eq(a: &MeshData, b: &MeshData) -> bool {
    a.positions == b.positions
        && a.normals == b.normals
        && a.colors == b.colors
        && a.uvs == b.uvs
        && a.tangents == b.tangents
        && a.indices == b.indices
}

fn slice_ring_vertex(mesh: &MeshData, end: bool, point: usize, kind: RoadRunKind) -> [f32; 3] {
    let strips = if is_trail_kind(kind) {
        TRAIL_STRIPS
    } else {
        ROAD_STRIPS
    };
    let verts = verts_per_seg(kind);
    let ring_count = mesh.positions.len() / verts + 1;
    let ring = if end { ring_count - 1 } else { 0 };
    mesh.positions[ring_vertex_index(ring, point, ring_count, strips, verts)]
}

fn far_endpoint(far: &MeshData, end: bool, col: usize) -> [f32; 3] {
    if end {
        far.positions[far.positions.len() - 4 + col]
    } else {
        far.positions[col]
    }
}

fn assert_slice_invariants(original: &[PreparedRoadRun], sliced: &[PreparedRoadRun]) {
    assert!(!sliced.is_empty());
    assert!(mesh_eq(&concat_meshes(original), &concat_meshes(sliced)));
    for (offset, run) in sliced.iter().enumerate() {
        assert_eq!(run.index, offset + 1);
        assert!(!run.is_branch);
        let span = run.travel_end_m - run.travel_start_m;
        assert!(
            span <= 170.0 + 1.0e-6,
            "slice {} span {span} m exceeds 170 m",
            run.index
        );
        assert!(
            run.far_mesh.triangle_count() * 4 < run.mesh.triangle_count()
                || run.mesh.triangle_count() < 40,
            "far_mesh should have far fewer triangles ({} vs {})",
            run.far_mesh.triangle_count(),
            run.mesh.triangle_count()
        );
        let (_, edge_l, edge_r, _) = far_cross_points(run.kind);
        assert_eq!(
            far_endpoint(&run.far_mesh, false, 1),
            slice_ring_vertex(&run.mesh, false, edge_l, run.kind)
        );
        assert_eq!(
            far_endpoint(&run.far_mesh, false, 2),
            slice_ring_vertex(&run.mesh, false, edge_r, run.kind)
        );
        assert_eq!(
            far_endpoint(&run.far_mesh, true, 1),
            slice_ring_vertex(&run.mesh, true, edge_l, run.kind)
        );
        assert_eq!(
            far_endpoint(&run.far_mesh, true, 2),
            slice_ring_vertex(&run.mesh, true, edge_r, run.kind)
        );
        assert!(!run.far_mesh.indices.is_empty());
        assert_eq!(
            run.far_mesh.tangents.len(),
            run.far_mesh.positions.len() * 4
        );
    }
    for pair in sliced.windows(2) {
        if (pair[0].travel_end_m - pair[1].travel_start_m).abs() < 1.0e-6 {
            continue;
        }
        assert!(
            pair[1].travel_start_m + 1.0e-6 >= pair[0].travel_end_m,
            "slice spans must stay ordered"
        );
    }
}

#[test]
fn sliced_gutter_cobble_concatenates_to_original() {
    let course = cobble_course(400.0);
    let samples = synthetic_samples(2.0, 400.0);
    let gutters = gutter_coverage(&course);
    let original = plan_road_runs(&course, &samples, &[], &gutters);
    assert_eq!(original.len(), 1);
    assert_eq!(
        original[0].mesh.colors.len(),
        original[0].mesh.positions.len()
    );
    let sliced = slice_road_runs(&course, &samples, &[], &gutters);
    assert!(sliced.len() > 1, "400 m cobble run should split");
    for pair in sliced.windows(2) {
        assert!((pair[0].travel_end_m - pair[1].travel_start_m).abs() < 1.0e-9);
    }
    assert_slice_invariants(&original, &sliced);
}

#[test]
fn sliced_trail_concatenates_to_original() {
    let course = trail_course(400.0);
    let samples = synthetic_samples(2.0, 400.0);
    let original = plan_road_runs(&course, &samples, &[], &Default::default());
    assert_eq!(original.len(), 1);
    assert!(is_trail_kind(original[0].kind));
    let sliced = slice_road_runs(&course, &samples, &[], &Default::default());
    assert!(sliced.len() > 1, "400 m trail run should split");
    for pair in sliced.windows(2) {
        assert!((pair[0].travel_end_m - pair[1].travel_start_m).abs() < 1.0e-9);
    }
    assert_slice_invariants(&original, &sliced);
}

#[test]
fn short_tail_joins_previous_slice() {
    let course = asphalt_course(140.0);
    let samples = synthetic_samples(2.0, 140.0);
    let sliced = slice_road_runs(&course, &samples, &[], &Default::default());
    assert_eq!(
        sliced.len(),
        1,
        "12 m tail under 32 m joins the first piece"
    );
}

#[test]
fn hairpin_far_mesh_inserts_heading_rings() {
    let course = hairpin_course();
    let samples = center_points_from_samples(&sample_centerline(&course));
    let sliced = slice_road_runs(&course, &samples, &[], &Default::default());
    let far_rings: usize = sliced
        .iter()
        .map(|run| run.far_mesh.positions.len() / 4)
        .sum();
    let span = course.length_m();
    let even = (span / FAR_RING_M).ceil() as usize + sliced.len();
    assert!(
        far_rings > even,
        "tight bend should keep extra far rings ({far_rings} vs even {even})"
    );
}

#[test]
fn penguin_pass_slices_stay_within_span_and_index() {
    let course: Course = include_str!("../../../../godot/routes/penguin_pass/route.json")
        .parse()
        .expect("penguin pass");
    let samples = center_points_from_samples(&sample_centerline(&course));
    let spans = crossing_travel_spans(&course);
    let original = plan_road_runs(&course, &samples, &spans, &Default::default());
    let sliced = slice_road_runs(&course, &samples, &spans, &Default::default());
    assert!(sliced.len() > original.len());
    assert_slice_invariants(&original, &sliced);
    let far_tris: i32 = sliced.iter().map(|run| run.far_mesh.triangle_count()).sum();
    let full_tris: i32 = sliced.iter().map(|run| run.mesh.triangle_count()).sum();
    assert!(far_tris > 0);
    assert!(
        far_tris * 8 < full_tris,
        "penguin_pass far-road triangles {far_tris} vs full {full_tris}"
    );
}
