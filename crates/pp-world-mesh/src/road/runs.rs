//! Road-run planning along the course centerline.

use pp_core::RoadSurface;
use pp_course::Course;
use pp_world::Field;

use crate::geom::{vec3_len, vec3_sub};
use crate::road::ribbon::{
    build_branch_road_ribbon_data, build_road_ribbon_data, build_trail_ribbon_data,
};
use crate::road::{RIBBON_WIDTH_M, SAMPLE_GAP_M, TRAIL_WIDTH_M};
use crate::types::{CenterPoint, PreparedRoadRun, RoadRunKind};

const CROSSING_TUCK_M: f64 = 0.28;
const CROSSING_TUCK_DROP_M: f32 = -0.025;
const CROSSING_BOUNDARY_EPS_M: f64 = 0.02;

fn samples_gap(left: &CenterPoint, right: &CenterPoint) -> bool {
    vec3_len(vec3_sub(left.position, right.position)) > SAMPLE_GAP_M
}

fn crossing_containing(distance_m: f64, spans: &[(f64, f64)]) -> Option<(f64, f64)> {
    spans
        .iter()
        .copied()
        .find(|&(start, end)| distance_m > start && distance_m < end)
}

fn crossing_between(from_m: f64, to_m: f64, spans: &[(f64, f64)]) -> Option<(f64, f64)> {
    spans
        .iter()
        .copied()
        .filter(|&(start, end)| from_m <= start && to_m >= end)
        .min_by(|a, b| a.0.total_cmp(&b.0))
}

fn center_point_at(course: &Course, distance_m: f64, y_offset_m: f32) -> CenterPoint {
    let position = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    CenterPoint {
        distance_m,
        position: [position[0], position[1] + 0.08 + y_offset_m, position[2]],
        tangent,
    }
}

fn flush_road_run(
    runs: &mut Vec<PreparedRoadRun>,
    run_points: &mut Vec<CenterPoint>,
    run_kind: RoadRunKind,
    road_index: &mut usize,
    course: &Course,
) {
    if run_points.len() >= 2 {
        let bank_course = if matches!(run_kind, RoadRunKind::Asphalt) {
            Some(course)
        } else {
            None
        };
        runs.push(PreparedRoadRun {
            kind: run_kind,
            mesh: build_road_ribbon_data(run_points, RIBBON_WIDTH_M, bank_course),
            index: *road_index,
            is_branch: false,
        });
        *road_index += 1;
    }
    run_points.clear();
}

fn append_crossing_entry_cap(course: &Course, run_points: &mut Vec<CenterPoint>, span: (f64, f64)) {
    let Some(last) = run_points.last() else {
        return;
    };
    let (span_start, span_end) = span;
    let tuck = CROSSING_TUCK_M.min((span_end - span_start) * 0.25);
    if (span_start - last.distance_m).abs() <= CROSSING_BOUNDARY_EPS_M {
        *run_points.last_mut().expect("non-empty run") = center_point_at(course, span_start, 0.0);
    } else if last.distance_m < span_start {
        run_points.push(center_point_at(course, span_start, 0.0));
    }
    if tuck > 1.0e-4 {
        run_points.push(center_point_at(
            course,
            span_start + tuck,
            CROSSING_TUCK_DROP_M,
        ));
    }
}

fn start_after_crossing(
    course: &Course,
    run_points: &mut Vec<CenterPoint>,
    span: (f64, f64),
    sample: CenterPoint,
) {
    let (span_start, span_end) = span;
    let tuck = CROSSING_TUCK_M.min((span_end - span_start) * 0.25);
    if tuck > 1.0e-4 {
        run_points.push(center_point_at(
            course,
            span_end - tuck,
            CROSSING_TUCK_DROP_M,
        ));
    }
    let flush = center_point_at(course, span_end, 0.0);
    run_points.push(flush);
    if (sample.distance_m - span_end).abs() > CROSSING_BOUNDARY_EPS_M
        && !samples_gap(&flush, &sample)
    {
        run_points.push(sample);
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum TrailBed {
    Gravel,
    Dirt,
    Plank,
}

fn trail_bed(course: &Course, distance_m: f64) -> TrailBed {
    match course.surface_at(distance_m) {
        Some(RoadSurface::Gravel) => TrailBed::Gravel,
        Some(RoadSurface::OffRoad) => TrailBed::Dirt,
        Some(_) => TrailBed::Plank,
        None => TrailBed::Dirt,
    }
}

fn trail_bed_kind(bed: TrailBed) -> RoadRunKind {
    match bed {
        TrailBed::Gravel => RoadRunKind::TrailGravel,
        TrailBed::Dirt => RoadRunKind::TrailDirt,
        TrailBed::Plank => RoadRunKind::TrailPlank,
    }
}

pub fn road_surface_kind(course: &Course, distance_m: f64) -> RoadRunKind {
    match course.surface_at(distance_m) {
        Some(RoadSurface::CobblestonesHard) | Some(RoadSurface::CobblestonesSoft) => {
            RoadRunKind::Cobble
        }
        Some(RoadSurface::BrickRoad) => RoadRunKind::Brick,
        Some(RoadSurface::Gravel) => RoadRunKind::RoadGravel,
        Some(RoadSurface::OffRoad) => RoadRunKind::RoadDirt,
        _ => RoadRunKind::Asphalt,
    }
}

pub fn plan_road_runs(
    course: &Course,
    samples: &[CenterPoint],
    crossing_spans: &[(f64, f64)],
) -> Vec<PreparedRoadRun> {
    if samples.len() < 2 {
        return Vec::new();
    }
    let mut runs = Vec::new();
    if course.is_trail() {
        let mut run_start = 0usize;
        let mut run_bed = trail_bed(course, samples[0].distance_m);
        let mut trail_index = 1usize;
        for index in 1..samples.len() {
            let gap = samples_gap(&samples[index - 1], &samples[index]);
            let bed = trail_bed(course, samples[index].distance_m);
            if gap || bed != run_bed {
                let end = if gap { index } else { index + 1 };
                if end - run_start >= 2 {
                    let slice = &samples[run_start..end];
                    runs.push(PreparedRoadRun {
                        kind: trail_bed_kind(run_bed),
                        mesh: build_trail_ribbon_data(slice, TRAIL_WIDTH_M),
                        index: trail_index,
                        is_branch: false,
                    });
                    trail_index += 1;
                }
                run_start = index;
                run_bed = bed;
            }
        }
        if samples.len() - run_start >= 2 {
            let slice = &samples[run_start..];
            runs.push(PreparedRoadRun {
                kind: trail_bed_kind(run_bed),
                mesh: build_trail_ribbon_data(slice, TRAIL_WIDTH_M),
                index: trail_index,
                is_branch: false,
            });
        }
        return runs;
    }
    let mut run_points: Vec<CenterPoint> = Vec::new();
    let mut run_kind = RoadRunKind::Asphalt;
    let mut road_index = 1usize;
    let mut active_crossing: Option<(f64, f64)> = None;
    for &sample in samples {
        if let Some(span) = crossing_containing(sample.distance_m, crossing_spans) {
            if !run_points.is_empty() {
                append_crossing_entry_cap(course, &mut run_points, span);
                flush_road_run(
                    &mut runs,
                    &mut run_points,
                    run_kind,
                    &mut road_index,
                    course,
                );
            }
            active_crossing = Some(span);
            continue;
        }
        if active_crossing.is_none()
            && let Some(last) = run_points.last()
            && let Some(span) = crossing_between(last.distance_m, sample.distance_m, crossing_spans)
        {
            append_crossing_entry_cap(course, &mut run_points, span);
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            active_crossing = Some(span);
        }
        if let Some(span) = active_crossing.take() {
            run_kind = road_surface_kind(course, sample.distance_m);
            start_after_crossing(course, &mut run_points, span, sample);
            continue;
        }
        if let Some(last) = run_points.last()
            && samples_gap(last, &sample)
        {
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            run_points.push(sample);
            run_kind = road_surface_kind(course, sample.distance_m);
            continue;
        }
        let kind = road_surface_kind(course, sample.distance_m);
        if run_points.is_empty() {
            run_points.push(sample);
            run_kind = kind;
        } else if kind != run_kind {
            run_points.push(sample);
            flush_road_run(
                &mut runs,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
            );
            run_points.push(sample);
            run_kind = kind;
        } else {
            run_points.push(sample);
        }
    }
    flush_road_run(
        &mut runs,
        &mut run_points,
        run_kind,
        &mut road_index,
        course,
    );
    runs
}

pub(crate) fn branch_road_run_kind(surface: RoadSurface) -> RoadRunKind {
    match surface {
        RoadSurface::CobblestonesHard | RoadSurface::CobblestonesSoft => RoadRunKind::Cobble,
        RoadSurface::BrickRoad => RoadRunKind::Brick,
        RoadSurface::Gravel => RoadRunKind::RoadGravel,
        RoadSurface::OffRoad => RoadRunKind::RoadDirt,
        RoadSurface::WoodenBoards => RoadRunKind::TrailPlank,
        RoadSurface::Smooth
        | RoadSurface::ConcretePlates
        | RoadSurface::CattleGrid
        | RoadSurface::Ice => RoadRunKind::Asphalt,
    }
}

/// Build flared spur ribbon runs for every fake connecting branch road on `field`.
#[must_use]
pub fn plan_branch_road_runs(
    field: &Field,
    course: Option<&Course>,
    start_index: usize,
) -> Vec<PreparedRoadRun> {
    let mut runs = Vec::new();
    let mut index = start_index.max(1);
    for polyline in field.branch_roads() {
        let mesh = build_branch_road_ribbon_data(polyline, field, course);
        if mesh.positions.len() < 3 {
            continue;
        }
        runs.push(PreparedRoadRun {
            kind: branch_road_run_kind(polyline.branch.surface),
            mesh,
            index,
            is_branch: true,
        });
        index += 1;
    }
    runs
}

#[cfg(test)]
#[allow(unused_imports)]
mod road_run_tests {
    use std::str::FromStr;

    use super::*;
    use pp_course::Course;
    use pp_ground::ROAD_BED_CLEARANCE_M;

    use crate::gallery::gallery_mounds_for_course;
    use crate::road::center_points_from_samples;
    use crate::road::ribbon::{ROAD_CROSS_SECTION, build_road_ribbon_data, smoothed_road_bank_rad};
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
        let runs = plan_road_runs(&course, &samples, &[]);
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
            let runs = plan_road_runs(&course, &samples, &spans);
            for &(start, end) in &spans {
                let expected_entry_flush = center_point_at(&course, start, 0.0).position;
                let expected_entry_tuck =
                    center_point_at(&course, start + CROSSING_TUCK_M, CROSSING_TUCK_DROP_M)
                        .position;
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
}

#[cfg(test)]
#[allow(unused_imports)]
mod branch_junction_tests {
    use std::str::FromStr;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU8};

    use pp_core::RoadSurface;
    use pp_course::{Course, LandmarkSide};
    use pp_theme::Theme;
    use pp_world::{Field, PlacedLandmark};

    use crate::bake::{PrepareLandmarksFn, prepare_closed_world};
    use crate::bridges::plan_bridges;
    use crate::furniture::{plan_branch_road_furniture, plan_zone_furniture};
    use crate::geom::TERRAIN_ROAD_DIST_MAX_M;
    use crate::road::ribbon::flat_right;
    use crate::road::{
        BRANCH_EDGE_START_M, BRANCH_MAIN_EDGE_MIN_M, BRANCH_SEAM_BLEND_END_M, BRANCH_TAIL_TAPER_M,
        BRANCH_TERRAIN_LIFT_M, RIBBON_WIDTH_M, branch_road_run_kind, build_branch_road_ribbon_data,
        center_points_from_samples, keep_scatter_clear_of_branch_roads, main_road_carriageway_y_at,
        main_road_deck_y_at, plan_branch_road_runs, plan_road_runs, smoothed_road_bank_rad,
    };
    use crate::terrain::build_chunk_mesh;
    use crate::terrain::{closed_course_field, crossing_travel_spans, sample_centerline};
    use crate::types::{CenterPoint, MeshData, RoadRunKind};

    fn line_course_json(extra: &str) -> String {
        format!(
            r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
        )
    }

    fn field_for(course: &Course) -> Field {
        let samples = sample_centerline(course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(course, &raw, &Theme::builtin());
        field.set_branch_roads(course);
        field
    }

    fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
        let v0x = b[0] - a[0];
        let v0z = b[2] - a[2];
        let v1x = c[0] - a[0];
        let v1z = c[2] - a[2];
        let denom = v0x * v1z - v1x * v0z;
        if denom.abs() < 1.0e-7 {
            return None;
        }
        let v2x = x - a[0];
        let v2z = z - a[2];
        let u = (v2x * v1z - v1x * v2z) / denom;
        let v = (v0x * v2z - v2x * v0z) / denom;
        let w = 1.0 - u - v;
        if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
            Some(a[1] * w + b[1] * u + c[1] * v)
        } else {
            None
        }
    }

    #[test]
    fn branch_roads_build_flared_ribbons_stage_sign_and_gate_and_clear_junction() {
        let json = line_course_json(
            r#",
            "zones": [{
                "id": "village_walls",
                "start_m": 0.0,
                "end_m": 240.0,
                "enclosure": "village-lane",
                "furniture": "stone-wall"
            }],
            "branch_roads": [
                {
                    "at_m": 90.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 55.0,
                    "width_m": 5.8,
                    "surface": "smooth",
                    "grade_pct": 2.0,
                    "closed_gate": true
                },
                {
                    "at_m": 165.0,
                    "side": "left",
                    "angle_deg": 65.0,
                    "length_m": 45.0,
                    "width_m": 4.8,
                    "surface": "gravel",
                    "grade_pct": -1.5,
                    "closed_gate": false
                }
            ]"#,
        );
        let course = Course::from_str(&json).expect("branch road course");
        let field = field_for(&course);
        assert_eq!(field.branch_roads().len(), 2);

        // 1. Flared spur ribbons: one per branch, matching surface kind, tucked under main deck,
        //    wider at the junction mouth (0..7 m), terrain-hugging past the shoulder, and softly
        //    tapered below ground over the last 5 m.
        let runs = plan_branch_road_runs(&field, Some(&course), 10);
        assert_eq!(runs.len(), 2);
        assert_eq!(runs[0].kind, RoadRunKind::Asphalt);
        assert_eq!(runs[0].index, 10);
        assert_eq!(runs[1].kind, RoadRunKind::RoadGravel);
        assert_eq!(runs[1].index, 11);
        for run in &runs {
            assert!(
                !run.mesh.positions.is_empty(),
                "branch run should emit triangles"
            );
            assert_eq!(run.mesh.positions.len(), run.mesh.normals.len());
            assert_eq!(run.mesh.positions.len(), run.mesh.uvs.len());
            assert_eq!(run.mesh.tangents.len(), run.mesh.positions.len() * 4);
        }

        // Verify flared apron width, starting tuck below main asphalt, terrain-hugging lift,
        // and far-end soft taper below ground on the 90° right-hand spur.
        let spur0 = &field.branch_roads()[0];
        let mesh0 = &runs[0].mesh;
        let p0 = spur0.samples[0].position;
        let (_, main_deck_y, _) = main_road_deck_y_at(Some(&course), &field, p0[0], p0[2]);

        let span_at_s = |target_s: f32| -> (f32, f32, [f32; 3]) {
            let mut min_lat = f32::INFINITY;
            let mut max_lat = f32::NEG_INFINITY;
            let mut carriage_pos = [f32::NAN; 3];
            let sample = if target_s < 0.0 {
                spur0.samples[0]
            } else {
                spur0.sample_at(target_s)
            };
            let [rx, rz] = sample.right_xz;
            for (pos, uv) in mesh0.positions.iter().zip(&mesh0.uvs) {
                if (uv[1] - target_s).abs() < 0.05 {
                    let lat =
                        (pos[0] - sample.position[0]) * rx + (pos[2] - sample.position[2]) * rz;
                    min_lat = min_lat.min(lat);
                    max_lat = max_lat.max(lat);
                    if (uv[0] - 1.5 / 9.0).abs() < 0.02 {
                        carriage_pos = *pos;
                    }
                }
            }
            (max_lat - min_lat, carriage_pos[1], carriage_pos)
        };

        let mid_s = spur0
            .samples
            .iter()
            .find(|sample| sample.s_m >= 10.0)
            .expect("mid spur sample")
            .s_m;
        let (mouth_w, seam_y, _) = span_at_s(BRANCH_EDGE_START_M);
        let (mid_w, clear_y, mid_pos) = span_at_s(mid_s);
        let (_, tip_y, tip_pos) = span_at_s(spur0.branch.length_m);
        let mid_ground_y = field.height(mid_pos[0], mid_pos[2]);
        let tip_ground_y = field.height(tip_pos[0], tip_pos[2]);

        assert!(
            (mouth_w - (5.8 + 3.6)).abs() < 0.15,
            "junction mouth should flare by +1.8 m per side: got {mouth_w:.2}"
        );
        assert!(
            (mid_w - 5.8).abs() < 0.15,
            "spur width past flare span should settle to nominal 5.8 m: got {mid_w:.2}"
        );
        assert!(
            seam_y <= main_deck_y - 0.02 && seam_y >= main_deck_y - 0.05,
            "leading edge at main_dist=2.32 m should tuck cleanly under outer white edge stripe: got {seam_y:.4} vs {main_deck_y:.4}"
        );
        assert!(
            (clear_y - (mid_ground_y + BRANCH_TERRAIN_LIFT_M)).abs() < 0.05,
            "clear spur carriageway should hug field.height + 0.06: got {clear_y:.4} vs {:.4}",
            mid_ground_y + BRANCH_TERRAIN_LIFT_M
        );
        // Zero branch vertices inside the black asphalt carriageway (`main_dist < 2.25 m`),
        // and any edge vertex inside `<= 2.42 m` stays strictly tucked below the main deck.
        for run in &runs {
            assert!(run.is_branch, "branch road run must be flagged is_branch");
            for pos in &run.mesh.positions {
                let (main_dist, local_main_deck_y) =
                    main_road_carriageway_y_at(Some(&course), &field, pos[0], pos[2]);
                assert!(
                    main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                    "branch vertex must never enter main black asphalt (< 2.25 m): got main_dist={main_dist:.3}"
                );
                if main_dist <= 2.42 {
                    assert!(
                        pos[1] <= local_main_deck_y - 0.02,
                        "branch edge vertex at main_dist={main_dist:.2} must stay under white edge line ({:.4} vs {:.4})",
                        pos[1],
                        local_main_deck_y
                    );
                }
            }
        }
        assert!(
            tip_y < tip_ground_y - 0.15,
            "far end should taper cleanly below ground: got {tip_y:.4} vs ground {tip_ground_y:.4}"
        );

        // 2. Auto-staged junction signs (2) and barrier gate (1, only where closed_gate: true).
        let staged = plan_branch_road_furniture(&course, &field);
        let signs: Vec<_> = staged
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_junction_sign")
            .collect();
        let gates: Vec<_> = staged
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
            .collect();
        assert_eq!(signs.len(), 2, "every branch road gets one junction sign");
        assert_eq!(gates.len(), 1, "only closed_gate: true gets a barrier gate");
        for sign in &signs {
            let main_dist = field.road(sign.position[0], sign.position[2]).0;
            assert!(
                main_dist >= 4.6,
                "junction sign must sit >= 4.6 m from main road centerline: got {main_dist:.2}"
            );
            let ground = field.height(sign.position[0], sign.position[2]);
            assert!(
                (sign.position[1] - ground).abs() < 1.0e-3,
                "junction sign should be seated on field.height(x, z)"
            );
        }
        let gate = gates[0];
        let gate_sample = spur0.sample_at(16.0);
        assert!(
            (gate.position[0] - gate_sample.position[0]).abs() < 1.0e-3
                && (gate.position[1] - gate_sample.position[1]).abs() < 1.0e-3
                && (gate.position[2] - gate_sample.position[2]).abs() < 1.0e-3,
            "barrier gate should sit on spur centerline at s = 16 m"
        );
        // Verify local X (boom axis) is perpendicular to spur tangent and local -Z faces back toward main road.
        let (sin_y, cos_y) = gate.yaw.sin_cos();
        let boom_x = [cos_y, -sin_y];
        let front_neg_z = [-sin_y, -cos_y];
        let tan_h = spur0.sample_at(16.0).tangent;
        let tan_len = tan_h[0].hypot(tan_h[2]).max(1.0e-5);
        let tx = tan_h[0] / tan_len;
        let tz = tan_h[2] / tan_len;
        assert!(
            (boom_x[0] * tx + boom_x[1] * tz).abs() < 1.0e-3,
            "barrier gate boom must be perpendicular to spur tangent"
        );
        assert!(
            front_neg_z[0] * (-tx) + front_neg_z[1] * (-tz) > 0.999,
            "barrier gate front face (-Z) must face back toward the main road"
        );

        // 3. Roadside furniture opens cleanly across the right-hand junction mouth at s = 90 m
        //    while keeping the opposite (left) side wall intact.
        let zone_furniture = plan_zone_furniture(&course, &field, &[], &[]);
        let at90 = course.position_at(90.0);
        let tan90 = course.tangent_at(90.0);
        let h90 = tan90[0].hypot(tan90[2]).max(1.0e-5);
        let (fx90, fz90) = (tan90[0] / h90, tan90[2] / h90);
        let (rx90, rz90) = (-fz90, fx90);
        let right_mouth_blocks = zone_furniture
            .iter()
            .filter(|piece| {
                let dx = piece.position[0] - at90[0];
                let dz = piece.position[2] - at90[2];
                let along = dx * fx90 + dz * fz90;
                let lateral = dx * rx90 + dz * rz90;
                along.abs() <= 5.5 && lateral > 0.0
            })
            .count();
        let left_opposite_walls = zone_furniture
            .iter()
            .filter(|piece| {
                let dx = piece.position[0] - at90[0];
                let dz = piece.position[2] - at90[2];
                let along = dx * fx90 + dz * fz90;
                let lateral = dx * rx90 + dz * rz90;
                along.abs() <= 6.0 && lateral < 0.0
            })
            .count();
        assert_eq!(
            right_mouth_blocks, 0,
            "stone wall must open cleanly across the right-hand branch road mouth"
        );
        assert!(
            left_opposite_walls > 0,
            "opposite-side stone wall should remain intact across the junction"
        );

        // 4. Scatter clearance rejects every point within half_width + 2.8 m of a branch road.
        let mid_spur = spur0.sample_at(24.0);
        assert!(
            !keep_scatter_clear_of_branch_roads(&field, mid_spur.position[0], mid_spur.position[2]),
            "scatter on branch centerline must be rejected"
        );
        let edge_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 1.5);
        let edge_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 1.5);
        assert!(
            !keep_scatter_clear_of_branch_roads(&field, edge_x, edge_z),
            "scatter inside half_width + 2.8 m must be rejected"
        );
        let far_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 4.0);
        let far_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 4.0);
        assert!(
            keep_scatter_clear_of_branch_roads(&field, far_x, far_z),
            "scatter outside half_width + 2.8 m should be kept"
        );

        // 5. Full prepare_closed_world wires set_branch_roads, branch ribbons, and staged props.
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<PlacedLandmark> {
            Vec::new()
        }
        let prepared = prepare_closed_world(
            Arc::new(course),
            Theme::builtin(),
            false,
            &cancel,
            &progress,
            noop_landmarks,
        )
        .expect("prepare closed world with branch roads");
        assert_eq!(prepared.field.branch_roads().len(), 2);
        assert!(
            prepared.road_runs.len() >= 3,
            "main road + 2 branch road ribbons should be present, got {}",
            prepared.road_runs.len()
        );
        assert_eq!(
            prepared
                .furniture
                .iter()
                .filter(|piece| piece.prop_id == "pp_road_junction_sign")
                .count(),
            2
        );
        assert_eq!(
            prepared
                .furniture
                .iter()
                .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
                .count(),
            1
        );
        for chunk in &prepared.scatter_chunks {
            for inst in &chunk.instances {
                assert!(
                    keep_scatter_clear_of_branch_roads(
                        &prepared.field,
                        inst.position[0],
                        inst.position[2]
                    ),
                    "prepared scatter instance landed inside branch road clearance zone"
                );
            }
        }
    }

    #[test]
    fn branch_road_surface_kind_maps_all_surfaces() {
        assert_eq!(
            branch_road_run_kind(RoadSurface::Smooth),
            RoadRunKind::Asphalt
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::CobblestonesHard),
            RoadRunKind::Cobble
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::CobblestonesSoft),
            RoadRunKind::Cobble
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::BrickRoad),
            RoadRunKind::Brick
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::Gravel),
            RoadRunKind::RoadGravel
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::OffRoad),
            RoadRunKind::RoadDirt
        );
        assert_eq!(
            branch_road_run_kind(RoadSurface::WoodenBoards),
            RoadRunKind::TrailPlank
        );
    }

    #[test]
    fn penguin_pass_all_seven_branch_junctions_clear_banked_asphalt_and_hug_terrain() {
        let course = Course::penguin_pass();
        let samples_godot = sample_centerline(&course);
        let samples = center_points_from_samples(&samples_godot);
        let crossing_spans = crossing_travel_spans(&course);
        let main_runs = plan_road_runs(&course, &samples, &crossing_spans);
        assert!(
            main_runs.iter().all(|run| !run.is_branch),
            "main road runs must have is_branch = false so they draw ahead of branch spurs"
        );
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let theme = Theme::builtin();
        let mut field = closed_course_field(&course, &raw, &theme);
        field.set_branch_roads(&course);
        field.set_pads(Vec::new());
        let ground = pp_world::plan(&field);

        let branch_runs = plan_branch_road_runs(&field, Some(&course), 100);
        assert_eq!(
            branch_runs.len(),
            7,
            "Penguin Pass should emit all 7 branch road ribbons"
        );
        assert_eq!(field.branch_roads().len(), 7);

        let sample_max_y =
            |tris: &[([f32; 3], [f32; 3], [f32; 3])], x: f32, z: f32| -> Option<f32> {
                let mut hit: Option<f32> = None;
                for &(a, b, c) in tris {
                    if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                        hit = Some(hit.map_or(y, |prev| prev.max(y)));
                    }
                }
                hit
            };

        let mut saw_banked_junction = false;
        for (idx, (run, polyline)) in branch_runs.iter().zip(field.branch_roads()).enumerate() {
            assert!(run.is_branch, "branch #{idx} run must be flagged is_branch");
            let label = polyline.branch.label.as_deref().unwrap_or("branch");
            let at_m = polyline.branch.at_m;
            let length_m = polyline.branch.length_m;
            let side_sign = match polyline.branch.side {
                LandmarkSide::Left => -1.0_f32,
                _ => 1.0_f32,
            };
            let bank_deg = smoothed_road_bank_rad(&course, at_m).to_degrees().abs();
            if bank_deg > 1.5 {
                saw_banked_junction = true;
            }

            // Collect actual `build_road_ribbon_data` AND `build_chunk_mesh` triangles
            // overlapping this junction's XZ box.
            let p_at = course.position_at(at_m);
            let mut min_x = p_at[0] - 20.0;
            let mut max_x = p_at[0] + 20.0;
            let mut min_z = p_at[2] - 20.0;
            let mut max_z = p_at[2] + 20.0;
            for pos in &run.mesh.positions {
                min_x = min_x.min(pos[0]);
                max_x = max_x.max(pos[0]);
                min_z = min_z.min(pos[2]);
                max_z = max_z.max(pos[2]);
            }
            min_x -= 8.0;
            max_x += 8.0;
            min_z -= 8.0;
            max_z += 8.0;

            let mut local_main_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
            for main_run in &main_runs {
                for tri in main_run.mesh.positions.as_chunks::<3>().0 {
                    let t_min_x = tri[0][0].min(tri[1][0]).min(tri[2][0]);
                    let t_max_x = tri[0][0].max(tri[1][0]).max(tri[2][0]);
                    let t_min_z = tri[0][2].min(tri[1][2]).min(tri[2][2]);
                    let t_max_z = tri[0][2].max(tri[1][2]).max(tri[2][2]);
                    if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z
                    {
                        local_main_tris.push((tri[0], tri[1], tri[2]));
                    }
                }
            }
            assert!(
                !local_main_tris.is_empty(),
                "branch #{idx} ({label} @ {at_m}m) should overlap main road ribbon"
            );

            let mut local_terrain_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
            for chunk in &ground.chunks {
                let ox = chunk.cx as f32 * 128.0;
                let oz = chunk.cz as f32 * 128.0;
                let span = chunk.steps as f32 * chunk.cell;
                if ox + span < min_x || ox > max_x || oz + span < min_z || oz > max_z {
                    continue;
                }
                let (cmesh, _) = build_chunk_mesh(&field, &theme, chunk, true, false);
                for tri in cmesh.indices.as_chunks::<3>().0 {
                    let a = cmesh.positions[tri[0] as usize];
                    let b = cmesh.positions[tri[1] as usize];
                    let c = cmesh.positions[tri[2] as usize];
                    let t_min_x = a[0].min(b[0]).min(c[0]);
                    let t_max_x = a[0].max(b[0]).max(c[0]);
                    let t_min_z = a[2].min(b[2]).min(c[2]);
                    let t_max_z = a[2].max(b[2]).max(c[2]);
                    if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z
                    {
                        local_terrain_tris.push((a, b, c));
                    }
                }
            }
            assert!(
                !local_terrain_tris.is_empty(),
                "branch #{idx} ({label} @ {at_m}m) should overlap terrain chunk mesh"
            );

            let branch_all_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
                .mesh
                .positions
                .as_chunks::<3>()
                .0
                .iter()
                .map(|t| (t[0], t[1], t[2]))
                .collect();
            let branch_carriage_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
                .mesh
                .positions
                .as_chunks::<3>()
                .0
                .iter()
                .zip(run.mesh.uvs.as_chunks::<3>().0.iter())
                .filter(|(_, u)| {
                    let u_min = u[0][0].min(u[1][0]).min(u[2][0]);
                    let u_max = u[0][0].max(u[1][0]).max(u[2][0]);
                    u_min >= 1.5 / 9.0 - 0.01 && u_max <= 7.5 / 9.0 + 0.01
                })
                .map(|(p, _)| (p[0], p[1], p[2]))
                .collect();

            let actual_main_y = |x: f32, z: f32| -> Option<f32> {
                let mut hit: Option<f32> = None;
                for &(a, b, c) in &local_main_tris {
                    if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                        hit = Some(hit.map_or(y, |prev| prev.min(y)));
                    }
                }
                hit
            };

            let mut edge_verts_checked = 0_usize;
            let mut away_carriage_checked = 0_usize;
            let mut tip_verts_checked = 0_usize;
            let mut shoulder_seam_checked = 0_usize;
            let mut lane_terrain_checked = 0_usize;

            // 1. Check every branch vertex: NEVER inside black asphalt (< 2.25 m), tucked cleanly
            //    under the outer white edge line (2.25..2.42 m), and hugging terrain beyond.
            for (pos, uv) in run.mesh.positions.iter().zip(&run.mesh.uvs) {
                let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, pos[0], pos[2]);
                assert!(
                    main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                    "branch #{idx} ({label} @ {at_m}m) emitted vertex inside main black asphalt: main_dist={main_dist:.3}m"
                );
                if main_dist <= 2.42
                    && let Some(main_y) = actual_main_y(pos[0], pos[2])
                {
                    edge_verts_checked += 1;
                    assert!(
                        pos[1] <= main_y - 0.02,
                        "branch #{idx} ({label} @ {at_m}m, bank={bank_deg:.2}°) edge vertex at main_dist={main_dist:.2}m poked above white edge line: branch_y={:.4} vs actual_main_y={:.4}",
                        pos[1],
                        main_y
                    );
                }

                let ground_y = field.height(pos[0], pos[2]);
                let visible_ground_y = sample_max_y(&local_terrain_tris, pos[0], pos[2])
                    .map_or(ground_y, |ty| ground_y.max(ty));
                let u = uv[0];
                let s_m = uv[1];
                if main_dist >= BRANCH_SEAM_BLEND_END_M {
                    if (1.5 / 9.0 - 0.01..=7.5 / 9.0 + 0.01).contains(&u)
                        && s_m <= length_m - BRANCH_TAIL_TAPER_M
                    {
                        away_carriage_checked += 1;
                        let delta = (pos[1] - visible_ground_y).abs();
                        assert!(
                            delta <= 0.12,
                            "branch #{idx} ({label}) carriageway at s={s_m:.1}m u={u:.2} hovered from visible ground: y={:.4} vs visible_ground={:.4} (delta={delta:.4}m)",
                            pos[1],
                            visible_ground_y
                        );
                    }
                    if u <= 0.01 || u >= 0.99 {
                        assert!(
                            pos[1] <= ground_y - 0.10,
                            "branch #{idx} ({label}) outer skirt at s={s_m:.1}m must bury below ground: y={:.4} vs ground={:.4}",
                            pos[1],
                            ground_y
                        );
                    }
                }
                if (s_m - length_m).abs() < 0.05 {
                    tip_verts_checked += 1;
                    assert!(
                        pos[1] < ground_y - 0.10,
                        "branch #{idx} ({label}) far tip must bury cleanly below ground: y={:.4} vs ground={:.4}",
                        pos[1],
                        ground_y
                    );
                }
            }

            // 2. Check triangle edges & centroids so ZERO branch triangles cross into `< 2.25 m`.
            for &(a, b, c) in &branch_all_tris {
                let probes = [
                    [
                        (a[0] + b[0]) * 0.5,
                        (a[1] + b[1]) * 0.5,
                        (a[2] + b[2]) * 0.5,
                    ],
                    [
                        (b[0] + c[0]) * 0.5,
                        (b[1] + c[1]) * 0.5,
                        (b[2] + c[2]) * 0.5,
                    ],
                    [
                        (c[0] + a[0]) * 0.5,
                        (c[1] + a[1]) * 0.5,
                        (c[2] + a[2]) * 0.5,
                    ],
                    [
                        (a[0] + b[0] + c[0]) / 3.0,
                        (a[1] + b[1] + c[1]) / 3.0,
                        (a[2] + b[2] + c[2]) / 3.0,
                    ],
                ];
                for p in probes {
                    let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, p[0], p[2]);
                    assert!(
                        main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                        "branch #{idx} ({label} @ {at_m}m) triangle probe entered main black asphalt: main_dist={main_dist:.3}m"
                    );
                }
            }

            // 3. 3-Mesh verification across the junction (`at_m - 12..=at_m + 12`):
            //    (a) ZERO terrain chunk triangles poke above banked main asphalt inside `|lat| <= 2.40 m`.
            //    (b) ZERO branch triangles overlap the main black asphalt inside `|lat| <= 2.24 m`.
            //    (c) Across the outer shoulder (`2.5..7.0 m`), the branch carriageway stays strictly
            //        above `build_chunk_mesh` terrain triangles so ZERO green-grass gap appears.
            for ds in -12..=12 {
                let s = at_m + ds as f64;
                let p = course.position_at(s);
                let t = course.tangent_at(s);
                let side = flat_right(t);
                for &d_lat in &[-2.4_f32, -2.2, -1.5, -0.5, 0.0, 0.5, 1.5, 2.2, 2.4] {
                    let wx = p[0] + side[0] * d_lat;
                    let wz = p[2] + side[2] * d_lat;
                    if let Some(main_y) = actual_main_y(wx, wz) {
                        if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz) {
                            lane_terrain_checked += 1;
                            assert!(
                                terr_y <= main_y - 0.03,
                                "branch #{idx} ({label} @ {at_m}m) terrain chunk triangle poked into banked main asphalt at s={s:.0} lat={d_lat:+.1}: terr_y={terr_y:.4} vs main_y={main_y:.4}"
                            );
                        }
                        if d_lat.abs() <= 2.24 {
                            assert!(
                                sample_max_y(&branch_all_tris, wx, wz).is_none(),
                                "branch #{idx} ({label} @ {at_m}m) emitted triangle inside main black asphalt at s={s:.0} lat={d_lat:+.1}"
                            );
                        }
                    }
                }
                for &out_lat in &[2.5_f32, 2.8, 3.2, 3.6, 4.0, 4.5, 5.5, 7.0] {
                    let lat = side_sign * out_lat;
                    let wx = p[0] + side[0] * lat;
                    let wz = p[2] + side[2] * lat;
                    if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz)
                        && let Some(branch_y) = sample_max_y(&branch_carriage_tris, wx, wz)
                    {
                        shoulder_seam_checked += 1;
                        assert!(
                            branch_y >= terr_y + 0.01,
                            "branch #{idx} ({label} @ {at_m}m) green-grass gap at s={s:.0} out_lat={out_lat:.1}m: branch_y={branch_y:.4} < terr_y={terr_y:.4}"
                        );
                    }
                }
            }

            assert!(
                edge_verts_checked > 0 && lane_terrain_checked > 0 && shoulder_seam_checked > 0,
                "branch #{idx} ({label}) should verify edge verts ({edge_verts_checked}), lane terrain ({lane_terrain_checked}), and shoulder seam ({shoulder_seam_checked})"
            );
            assert!(
                away_carriage_checked > 0 && tip_verts_checked > 0,
                "branch #{idx} ({label}) should have away-from-road carriageway & tip vertices"
            );
        }

        assert!(
            saw_banked_junction,
            "Penguin Pass regression test must cover at least one banked curve junction"
        );
    }
}
