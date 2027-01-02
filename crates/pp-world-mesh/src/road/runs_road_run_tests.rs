use std::str::FromStr;

use super::*;
use pp_course::Course;
use pp_ground::ROAD_BED_CLEARANCE_M;

use crate::gallery::gallery_mounds_for_course;
use crate::road::center_points_from_samples;
use crate::road::ribbon::{ROAD_CROSS_SECTION, build_road_ribbon_data, smoothed_road_bank_rad};
use crate::terrain::{crossing_travel_spans, sample_centerline};
use crate::types::{MeshData, PreparedRoadRun};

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

const ROAD_VERTS_PER_SEG: usize = (ROAD_CROSS_SECTION.len() - 1) * 6;

fn ribbon_boundary_left(mesh: &MeshData, end: bool) -> [f32; 3] {
    if end {
        let base = mesh.positions.len() - ROAD_VERTS_PER_SEG;
        mesh.positions[base + 1]
    } else {
        mesh.positions[0]
    }
}

fn ribbon_boundary_right(mesh: &MeshData, end: bool) -> [f32; 3] {
    if end {
        let base = mesh.positions.len() - 6;
        mesh.positions[base + 4]
    } else {
        mesh.positions[ROAD_VERTS_PER_SEG - 1]
    }
}

fn positions_close(left: [f32; 3], right: [f32; 3]) -> bool {
    (0..3).all(|axis| (left[axis] - right[axis]).abs() < 1.0e-4)
}

fn circle_course(radius_m: f64) -> Course {
    let lap = radius_m * std::f64::consts::TAU;
    let json = serde_json::json!({
        "name": "Bank test loop",
        "kind": "road",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius_m, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": lap, "grade_pct": 0.0}],
    });
    Course::from_str(&json.to_string()).expect("loop")
}

fn tiny_loop_json() -> serde_json::Value {
    let radius = 40.0;
    let length = radius * std::f64::consts::TAU;
    serde_json::json!({
        "name": "Tiny",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
    })
}

#[test]
fn smoothed_road_bank_is_flat_on_gravel_and_corners_on_smooth() {
    let lap = {
        let course = Course::from_str(&tiny_loop_json().to_string()).expect("tiny loop");
        course.length_m()
    };
    let mut gravel = tiny_loop_json();
    gravel.as_object_mut().unwrap().insert(
        "surfaces".to_owned(),
        serde_json::json!([{
            "start_m": 0.0,
            "length_m": lap,
            "surface": "gravel"
        }]),
    );
    let gravel_course = Course::from_str(&gravel.to_string()).expect("gravel loop");
    assert_eq!(smoothed_road_bank_rad(&gravel_course, lap * 0.25), 0.0);
    let course = circle_course(200.0);
    let loop_len = course.length_m();
    let forward = smoothed_road_bank_rad(&course, loop_len * 0.25);
    assert!(
        forward.abs() > 0.02,
        "smooth asphalt banks on curve {forward}"
    );
    let reversed = course.reversed();
    let mirrored = smoothed_road_bank_rad(&reversed, loop_len * 0.25);
    assert!(
        forward * mirrored < 0.0,
        "reversed course flips bank sign ({forward} vs {mirrored})"
    );
}

#[test]
fn smoothed_road_bank_fades_at_crossing_and_gallery() {
    let radius = 40.0_f64;
    let lap = radius * std::f64::consts::TAU;
    let json = serde_json::json!({
        "name": "Bank fade",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": lap, "grade_pct": 0.0}],
        "crossings": [{
            "start_m": 80.0,
            "length_m": 20.0,
            "drop_m": 4.0,
            "surface": "wooden-boards"
        }],
        "galleries": [{"start_m": 150.0, "length_m": 40.0, "kind": "rock-tunnel"}],
    });
    let course = Course::from_str(&json.to_string()).expect("fade course");
    assert_eq!(smoothed_road_bank_rad(&course, 90.0), 0.0);
    assert_eq!(smoothed_road_bank_rad(&course, 170.0), 0.0);
}

#[test]
fn smoothed_road_bank_slew_limits_s_bend_joints() {
    let json = serde_json::json!({
        "name": "S-bend",
        "kind": "road",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 40.0},
            {"type": "arc", "radius_m": 40.0, "angle_rad": -1.2},
            {"type": "arc", "radius_m": 40.0, "angle_rad": 1.2},
            {"type": "line", "length_m": 40.0}
        ],
        "grade": [{"type": "hold", "length_m": 176.0, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&json.to_string()).expect("s-bend");
    let mut peak = 0.0_f32;
    let mut prev = smoothed_road_bank_rad(&course, 0.0);
    let mut max_delta = 0.0_f32;
    let mut distance_m = 0.5;
    while distance_m <= course.length_m() + 1.0e-6 {
        let bank = smoothed_road_bank_rad(&course, distance_m);
        peak = peak.max(bank.abs());
        max_delta = max_delta.max((bank - prev).abs());
        prev = bank;
        distance_m += 0.5;
    }
    assert!(
        peak > 0.02,
        "s-bend still banks through the arcs, peak {peak}"
    );
    assert!(
        max_delta <= 0.55_f32.to_radians() * 0.5,
        "bank slew {max_delta} rad over 0.5 m"
    );
}

#[test]
fn banked_ribbon_inserts_quarter_metre_rings() {
    let course = circle_course(200.0);
    let d = course.length_m() * 0.25;
    let samples = vec![
        CenterPoint {
            distance_m: d,
            position: {
                let p = course.position_at(d);
                [p[0], p[1] + 0.08, p[2]]
            },
            tangent: {
                let t = course.tangent_at(d);
                [t[0], t[1], t[2]]
            },
        },
        CenterPoint {
            distance_m: d + 2.0,
            position: {
                let p = course.position_at(d + 2.0);
                [p[0], p[1] + 0.08, p[2]]
            },
            tangent: {
                let t = course.tangent_at(d + 2.0);
                [t[0], t[1], t[2]]
            },
        },
    ];
    let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, Some(&course));
    assert_eq!(mesh.positions.len(), 8 * ROAD_VERTS_PER_SEG);
}

#[test]
fn gallery_mounds_for_avalanche_gallery_match_exact_span_and_alpine_peak() {
    let json = serde_json::json!({
        "name": "Avalanche gallery mound",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 400.0}],
        "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 8.0}],
        "galleries": [
            {"start_m": 60.0, "length_m": 72.0, "kind": "avalanche-gallery", "open_side": "right"},
            {"start_m": 220.0, "length_m": 48.0, "kind": "avalanche-gallery", "open_side": "left"}
        ]
    });
    let course = Course::from_str(&json.to_string()).expect("gallery course");
    let mounds = gallery_mounds_for_course(&course);
    assert_eq!(mounds.len(), 2);
    assert_eq!(mounds[0].cliff_side, -1);
    assert!((mounds[0].half_length_m - 36.0).abs() < 1.0e-4);
    assert!((mounds[0].peak_height_m - 16.5).abs() < 1.0e-4);
    assert_eq!(mounds[1].cliff_side, 1);
    assert!((mounds[1].half_length_m - 24.0).abs() < 1.0e-4);
    assert!((mounds[1].peak_height_m - 16.5).abs() < 1.0e-4);
}

#[test]
fn plan_road_runs_splits_road_surfaces_with_shared_boundaries() {
    let radius = 40.0;
    let lap_m = radius * std::f64::consts::TAU;
    let seg = 20.0_f64;
    let json = serde_json::json!({
        "name": "Surface mix",
        "kind": "road",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": lap_m, "grade_pct": 0.0}],
        "surfaces": [
            {"start_m": 0.0, "length_m": seg, "surface": "smooth"},
            {"start_m": seg, "length_m": seg, "surface": "cobblestones-hard"},
            {"start_m": 2.0 * seg, "length_m": seg, "surface": "cobblestones-soft"},
            {"start_m": 3.0 * seg, "length_m": seg, "surface": "brick-road"},
            {"start_m": 4.0 * seg, "length_m": seg, "surface": "gravel"},
            {"start_m": 5.0 * seg, "length_m": seg, "surface": "off-road"}
        ]
    });
    let course = Course::from_str(&json.to_string()).expect("road course");
    assert!(course.length_m() + 1.0e-6 >= 6.0 * seg);
    assert_eq!(course.surface_at(10.0), Some(RoadSurface::Smooth));
    assert_eq!(course.surface_at(25.0), Some(RoadSurface::CobblestonesHard));
    assert_eq!(course.surface_at(110.0), Some(RoadSurface::OffRoad));
    // Spacing must stay below `SAMPLE_GAP_M` so successive samples are not treated as gaps.
    let samples = synthetic_samples(2.0, 6.0 * seg);
    let runs = plan_road_runs(&course, &samples, &[], &Default::default());
    let kinds: Vec<_> = runs.iter().map(|run| run.kind).collect();
    assert_eq!(
        kinds,
        vec![
            RoadRunKind::Asphalt,
            RoadRunKind::Cobble,
            RoadRunKind::Brick,
            RoadRunKind::RoadGravel,
            RoadRunKind::RoadDirt,
        ]
    );
    for pair in runs.windows(2) {
        let left_end = ribbon_boundary_left(&pair[0].mesh, true);
        let right_start = ribbon_boundary_left(&pair[1].mesh, false);
        assert!(
            positions_close(left_end, right_start),
            "shared left boundary {:?} vs {:?}",
            left_end,
            right_start
        );
        let left_end_r = ribbon_boundary_right(&pair[0].mesh, true);
        let right_start_r = ribbon_boundary_right(&pair[1].mesh, false);
        assert!(
            positions_close(left_end_r, right_start_r),
            "shared right boundary {:?} vs {:?}",
            left_end_r,
            right_start_r
        );
    }
}

#[test]
fn road_ribbon_banked_carriageway_on_tilted_plane_no_v_crown() {
    let course = circle_course(200.0);
    let loop_len = course.length_m();
    let d = loop_len * 0.25;
    let at = course.position_at(d);
    let tangent = course.tangent_at(d);
    let samples = vec![
        CenterPoint {
            distance_m: d,
            position: [at[0], at[1] + 0.08, at[2]],
            tangent: [tangent[0], tangent[1], tangent[2]],
        },
        CenterPoint {
            distance_m: d + 2.0,
            position: {
                let p = course.position_at(d + 2.0);
                [p[0], p[1] + 0.08, p[2]]
            },
            tangent: {
                let t = course.tangent_at(d + 2.0);
                [t[0], t[1], t[2]]
            },
        },
    ];
    let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, Some(&course));
    let bank = smoothed_road_bank_rad(&course, d);
    assert!(bank.abs() > 0.02, "expect non-zero bank on curve {bank}");
    let sin_b = bank.sin();
    let center_y = samples[0].position[1];
    for (pos, uv) in mesh.positions.iter().zip(&mesh.uvs) {
        let u = uv[0];
        if (u - 1.5 / 9.0).abs() > 1.0e-4 && (u - 7.5 / 9.0).abs() > 1.0e-4 {
            continue;
        }
        let lateral = (u - 0.5) * RIBBON_WIDTH_M;
        let expect_y = center_y - lateral * sin_b;
        assert!(
            (pos[1] - expect_y).abs() < 1.0e-3,
            "u={u}: y={} expect {expect_y} (bank {bank})",
            pos[1]
        );
    }
}

#[test]
fn road_ribbon_carriageway_flat_and_outer_skirts_buried() {
    let samples = synthetic_samples(2.0, 10.0);
    let mesh = build_road_ribbon_data(&samples, RIBBON_WIDTH_M, None);
    assert_eq!(mesh.positions.len(), 5 * ROAD_VERTS_PER_SEG);
    assert_eq!(mesh.tangents.len(), mesh.positions.len() * 4);
    let mut saw_carriageway = false;
    let mut saw_skirt = false;
    for ((pos, nrm), uv) in mesh.positions.iter().zip(&mesh.normals).zip(&mesh.uvs) {
        let from_center = (uv[0] - 0.5).abs();
        if from_center <= 1.0 / 3.0 + 1.0e-4 {
            saw_carriageway = true;
            assert!(
                pos[1].abs() < 1.0e-5,
                "carriageway drop at u={}: {}",
                uv[0],
                pos[1]
            );
            assert!(
                (nrm[1] - 1.0).abs() < 1.0e-5,
                "carriageway normal not flat up at u={}: {:?}",
                uv[0],
                nrm
            );
        }
        if from_center >= 0.499 {
            saw_skirt = true;
            assert!(
                pos[1] < -ROAD_BED_CLEARANCE_M - 0.04,
                "outer skirt should bury below terrain bed: y={}",
                pos[1]
            );
        }
    }
    assert!(saw_carriageway && saw_skirt);
}

fn ribbon_carriageway_center(mesh: &MeshData, seg_index: usize, end_of_seg: bool) -> [f32; 3] {
    // Strip index 2 is the flat carriageway connecting cross-section verts 2 (-3 m) and 3 (+3 m).
    let strip_base = seg_index * ROAD_VERTS_PER_SEG + 2 * 6;
    let (left, right) = if end_of_seg {
        (
            mesh.positions[strip_base + 1],
            mesh.positions[strip_base + 4],
        )
    } else {
        (mesh.positions[strip_base], mesh.positions[strip_base + 2])
    };
    [
        (left[0] + right[0]) * 0.5,
        (left[1] + right[1]) * 0.5,
        (left[2] + right[2]) * 0.5,
    ]
}

fn ribbon_has_carriageway_at(mesh: &MeshData, expected: [f32; 3]) -> bool {
    let segs = mesh.positions.len() / ROAD_VERTS_PER_SEG;
    for seg in 0..segs {
        if positions_close(ribbon_carriageway_center(mesh, seg, false), expected)
            || positions_close(ribbon_carriageway_center(mesh, seg, true), expected)
        {
            return true;
        }
    }
    false
}

#[test]
fn plan_road_runs_seals_penguin_pass_crossings_with_under_deck_tuck() {
    let course = Course::penguin_pass();
    let spans = crossing_travel_spans(&course);
    assert_eq!(spans.len(), 4);

    // Test both exact centerline sampling and uniform 2 m sampling without crossing endpoints.
    let exact_samples = center_points_from_samples(&sample_centerline(&course));
    let mut uniform_samples = Vec::new();
    let mut d = 0.0;
    while d < course.length_m() {
        uniform_samples.push(center_point_at(&course, d, 0.0));
        d += 2.0;
    }
    uniform_samples.push(center_point_at(&course, course.length_m(), 0.0));

    for samples in [exact_samples, uniform_samples] {
        let runs = plan_road_runs(&course, &samples, &spans, &Default::default());
        for &(start, end) in &spans {
            let expected_entry_flush = center_point_at(&course, start, 0.0).position;
            let expected_entry_tuck =
                center_point_at(&course, start + CROSSING_TUCK_M, CROSSING_TUCK_DROP_M).position;
            let expected_exit_tuck =
                center_point_at(&course, end - CROSSING_TUCK_M, CROSSING_TUCK_DROP_M).position;
            let expected_exit_flush = center_point_at(&course, end, 0.0).position;

            let has_entry = runs.iter().any(|run| {
                let segs = run.mesh.positions.len() / ROAD_VERTS_PER_SEG;
                if segs == 0 {
                    return false;
                }
                let tip = ribbon_carriageway_center(&run.mesh, segs - 1, true);
                positions_close(tip, expected_entry_tuck)
                    && ribbon_has_carriageway_at(&run.mesh, expected_entry_flush)
            });
            assert!(
                has_entry,
                "missing sealed pre-crossing run at start={start:.2}"
            );

            let has_exit = runs.iter().any(|run| {
                let segs = run.mesh.positions.len() / ROAD_VERTS_PER_SEG;
                if segs == 0 {
                    return false;
                }
                let tip = ribbon_carriageway_center(&run.mesh, 0, false);
                positions_close(tip, expected_exit_tuck)
                    && ribbon_has_carriageway_at(&run.mesh, expected_exit_flush)
            });
            assert!(has_exit, "missing sealed post-crossing run at end={end:.2}");
        }
    }
}

fn main_road_runs(runs: &[PreparedRoadRun]) -> Vec<&PreparedRoadRun> {
    runs.iter().filter(|run| !run.is_branch).collect()
}

#[test]
fn road_run_travel_spans_match_centerline_samples() {
    let course = Course::penguin_pass();
    let samples = center_points_from_samples(&sample_centerline(&course));
    let spans = crossing_travel_spans(&course);
    let runs = plan_road_runs(&course, &samples, &spans, &Default::default());
    let main = main_road_runs(&runs);
    assert!(!main.is_empty());
    for run in &main {
        assert!(
            run.travel_start_m < run.travel_end_m + 1.0e-6,
            "run {} span should be forward",
            run.index
        );
    }
    for pair in main.windows(2) {
        assert!(
            pair[0].travel_end_m <= pair[1].travel_start_m + 0.5,
            "runs should be ordered along the course"
        );
    }
    assert!((main[0].travel_start_m - samples[0].distance_m).abs() < 1.0e-3);
    let last_sample = samples.last().expect("samples").distance_m;
    assert!((main.last().expect("main").travel_end_m - last_sample).abs() < 2.0);
}

#[test]
fn road_run_span_ends_at_crossing_start_when_split() {
    let course = Course::penguin_pass();
    let spans = crossing_travel_spans(&course);
    let samples = center_points_from_samples(&sample_centerline(&course));
    let runs = plan_road_runs(&course, &samples, &spans, &Default::default());
    let main = main_road_runs(&runs);
    const ENTRY_TUCK_M: f64 = 0.28;
    for &(start, _end) in &spans {
        assert!(
            main.iter().any(|run| {
                run.travel_end_m >= start - 0.05 && run.travel_end_m <= start + ENTRY_TUCK_M + 0.05
            }),
            "expected a run ending at crossing start {start:.2}"
        );
    }
}

#[test]
fn road_run_before_lap_seam_keeps_short_travel_span() {
    let course = circle_course(40.0);
    let lap = course.length_m();
    let crossing_start = lap - 30.0;
    let crossing_end = lap - 8.0;
    let spans = [(crossing_start, crossing_end)];
    let samples = center_points_from_samples(&sample_centerline(&course));
    let runs = plan_road_runs(&course, &samples, &spans, &Default::default());
    let main = main_road_runs(&runs);
    let seam_run = main.iter().find(|run| (run.travel_end_m - lap).abs() < 2.0);
    let span = seam_run.map(|run| run.travel_end_m - run.travel_start_m);
    assert!(
        span.is_some_and(|s| s < 40.0),
        "run ending at the lap seam should stay short, got {span:?} (lap={lap})"
    );
    assert!(
        seam_run.is_some_and(|run| run.travel_start_m > crossing_end - 1.0),
        "seam-ending run should start after the late-lap crossing"
    );
}
