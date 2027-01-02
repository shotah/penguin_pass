//! Road-run planning along the course centerline.

use pp_core::RoadSurface;
use pp_course::Course;
use pp_world::Field;

use crate::geom::{vec3_len, vec3_sub};
use crate::road::gutter_cover::{RoadGutterCoverage, fill_cobble_brick_gutter_kerb_colors};
use crate::road::ribbon::{
    build_branch_road_ribbon_data, build_road_ribbon_data, build_trail_ribbon_data,
    densify_banked_samples,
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
    rings: &mut Vec<Vec<CenterPoint>>,
    run_points: &mut Vec<CenterPoint>,
    run_kind: RoadRunKind,
    road_index: &mut usize,
    course: &Course,
    gutters: &RoadGutterCoverage,
) {
    if run_points.len() >= 2 {
        let bank_course = if matches!(run_kind, RoadRunKind::Asphalt) {
            Some(course)
        } else {
            None
        };
        let mut mesh = build_road_ribbon_data(run_points, RIBBON_WIDTH_M, bank_course);
        if matches!(run_kind, RoadRunKind::Cobble | RoadRunKind::Brick) {
            fill_cobble_brick_gutter_kerb_colors(&mut mesh, run_points, course, gutters);
        }
        let travel_start_m = run_points.first().expect("len >= 2").distance_m;
        let travel_end_m = run_points.last().expect("len >= 2").distance_m;
        let ring_samples = if bank_course.is_some() {
            densify_banked_samples(run_points, course)
        } else {
            run_points.clone()
        };
        runs.push(PreparedRoadRun {
            kind: run_kind,
            mesh,
            far_mesh: crate::types::MeshData::default(),
            index: *road_index,
            is_branch: false,
            travel_start_m,
            travel_end_m,
        });
        rings.push(ring_samples);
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
        Some(RoadSurface::SaltFlat) => RoadRunKind::RoadSalt,
        _ => RoadRunKind::Asphalt,
    }
}

pub fn plan_road_runs(
    course: &Course,
    samples: &[CenterPoint],
    crossing_spans: &[(f64, f64)],
    gutters: &RoadGutterCoverage,
) -> Vec<PreparedRoadRun> {
    plan_road_runs_with_rings(course, samples, crossing_spans, gutters)
        .into_iter()
        .map(|(run, _)| run)
        .collect()
}

/// Main-road runs plus the densified ring samples the ribbon builder used.
pub(crate) fn plan_road_runs_with_rings(
    course: &Course,
    samples: &[CenterPoint],
    crossing_spans: &[(f64, f64)],
    gutters: &RoadGutterCoverage,
) -> Vec<(PreparedRoadRun, Vec<CenterPoint>)> {
    if samples.len() < 2 {
        return Vec::new();
    }
    let mut runs = Vec::new();
    let mut rings = Vec::new();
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
                        far_mesh: crate::types::MeshData::default(),
                        index: trail_index,
                        is_branch: false,
                        travel_start_m: slice.first().expect("len >= 2").distance_m,
                        travel_end_m: slice.last().expect("len >= 2").distance_m,
                    });
                    rings.push(slice.to_vec());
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
                far_mesh: crate::types::MeshData::default(),
                index: trail_index,
                is_branch: false,
                travel_start_m: slice.first().expect("len >= 2").distance_m,
                travel_end_m: slice.last().expect("len >= 2").distance_m,
            });
            rings.push(slice.to_vec());
        }
        return runs.into_iter().zip(rings).collect();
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
                    &mut rings,
                    &mut run_points,
                    run_kind,
                    &mut road_index,
                    course,
                    gutters,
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
                &mut rings,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
                gutters,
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
                &mut rings,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
                gutters,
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
                &mut rings,
                &mut run_points,
                run_kind,
                &mut road_index,
                course,
                gutters,
            );
            run_points.push(sample);
            run_kind = kind;
        } else {
            run_points.push(sample);
        }
    }
    flush_road_run(
        &mut runs,
        &mut rings,
        &mut run_points,
        run_kind,
        &mut road_index,
        course,
        gutters,
    );
    runs.into_iter().zip(rings).collect()
}

pub(crate) fn branch_road_run_kind(surface: RoadSurface) -> RoadRunKind {
    match surface {
        RoadSurface::CobblestonesHard | RoadSurface::CobblestonesSoft => RoadRunKind::Cobble,
        RoadSurface::BrickRoad => RoadRunKind::Brick,
        RoadSurface::Gravel => RoadRunKind::RoadGravel,
        RoadSurface::OffRoad => RoadRunKind::RoadDirt,
        RoadSurface::SaltFlat => RoadRunKind::RoadSalt,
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
        let at_m = polyline.branch.at_m;
        runs.push(PreparedRoadRun {
            kind: branch_road_run_kind(polyline.branch.surface),
            mesh,
            far_mesh: crate::types::MeshData::default(),
            index,
            is_branch: true,
            travel_start_m: at_m,
            travel_end_m: at_m,
        });
        index += 1;
    }
    runs
}

#[cfg(test)]
#[allow(unused_imports)]
#[path = "runs_road_run_tests.rs"]
mod road_run_tests;

#[cfg(test)]
#[allow(unused_imports)]
#[path = "runs_branch_junction_tests.rs"]
mod branch_junction_tests;
