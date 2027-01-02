use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8};

use pp_course::Course;
use pp_theme::Theme;
use pp_world::{
    LandmarkRequest, SIGHTLINE_EYE_M, SIGHTLINE_GRID_M, SIGHTLINE_ROAD_TARGET_M,
    SIGHTLINE_VIEW_STEP_M, SightlineGrid, SightlineTarget, SiteKind, place_landmarks,
};

use super::*;
use crate::bake::prepare_closed_world;
use crate::course_theme::theme_for_course;
use crate::types::LoadError;

fn flat_grid(extent_m: f32) -> SightlineGrid {
    let n = (extent_m / SIGHTLINE_GRID_M).ceil() as usize + 1;
    SightlineGrid::new([0.0, 0.0], SIGHTLINE_GRID_M, n, n, vec![0.0; n * n])
}

fn raise_band(grid: &mut SightlineGrid, x_lo: f32, x_hi: f32, height: f32) {
    for z in 0..grid.depth {
        for x in 0..grid.width {
            let wx = grid.origin[0] + x as f32 * grid.cell_m;
            if wx >= x_lo && wx <= x_hi {
                grid.heights[z * grid.width + x] = height;
            }
        }
    }
}

fn bake_line(
    grid: &SightlineGrid,
    viewpoint_x: &[f32],
    samples: &[SightlineBakeSample],
    targets: Vec<SightlineTarget>,
    tunnel_spans: &[(f32, f32)],
    road_mids: &[f32],
    cancel: &AtomicBool,
) -> SightlineTable {
    let eyes: Vec<[f32; 3]> = viewpoint_x
        .iter()
        .map(|&x| [x, SIGHTLINE_EYE_M, 8.0])
        .collect();
    bake_sightline_table(
        &SightlineBakeInput {
            grid,
            lap_m: viewpoint_x.last().copied().unwrap_or(0.0) + SIGHTLINE_VIEW_STEP_M,
            closed: false,
            viewpoint_m: viewpoint_x,
            viewpoint_eye: &eyes,
            targets,
            samples,
            tunnel_spans,
            road_mids,
        },
        cancel,
    )
    .expect("bake synthetic sightlines")
}

#[test]
fn synthetic_flat_ground_sees_targets_in_range() {
    let grid = flat_grid(512.0);
    let viewpoints = [0.0, 128.0, 256.0];
    let targets = vec![
        SightlineTarget::Road { cell: 0 },
        SightlineTarget::Road { cell: 1 },
        SightlineTarget::Landmark(0),
    ];
    let samples = [
        SightlineBakeSample {
            target: 0,
            position: [32.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
        SightlineBakeSample {
            target: 1,
            position: [400.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
        SightlineBakeSample {
            target: 2,
            position: [200.0, 4.0, 40.0],
        },
    ];
    let table = bake_line(
        &grid,
        &viewpoints,
        &samples,
        targets,
        &[],
        &[32.0, 96.0],
        &AtomicBool::new(false),
    );
    let vp = table.viewpoint(0).expect("viewpoint 0");
    assert!(vp.bits.get(0) && vp.bits.get(1) && vp.bits.get(2));
    assert!(vp.reach_m >= 390.0);
}

#[test]
fn synthetic_ridge_hides_the_far_target() {
    let mut grid = flat_grid(512.0);
    raise_band(&mut grid, 180.0, 220.0, 40.0);
    let viewpoints = [0.0];
    let targets = vec![
        SightlineTarget::Road { cell: 0 },
        SightlineTarget::Road { cell: 1 },
    ];
    let samples = [
        SightlineBakeSample {
            target: 0,
            position: [32.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
        SightlineBakeSample {
            target: 1,
            position: [400.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
    ];
    let table = bake_line(
        &grid,
        &viewpoints,
        &samples,
        targets,
        &[],
        &[32.0, 96.0],
        &AtomicBool::new(false),
    );
    let vp = table.viewpoint(0).expect("viewpoint 0");
    assert!(vp.bits.get(0));
    assert!(!vp.bits.get(1));
}

#[test]
fn synthetic_tunnel_viewpoint_unions_portal_neighbours() {
    let mut grid = flat_grid(1_100.0);
    raise_band(&mut grid, 380.0, 420.0, 40.0);
    let viewpoints: Vec<f32> = (0..8).map(|i| i as f32 * 128.0).collect();
    let targets = vec![
        SightlineTarget::Road { cell: 0 },
        SightlineTarget::Road { cell: 1 },
        SightlineTarget::Landmark(0),
        SightlineTarget::Landmark(1),
    ];
    let samples = [
        SightlineBakeSample {
            target: 0,
            position: [32.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
        SightlineBakeSample {
            target: 1,
            position: [480.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
        },
        SightlineBakeSample {
            target: 2,
            position: [40.0, 4.0, 40.0],
        },
        SightlineBakeSample {
            target: 3,
            position: [980.0, 4.0, 40.0],
        },
    ];
    let road_mids = [32.0, 480.0];
    let table = bake_line(
        &grid,
        &viewpoints,
        &samples,
        targets,
        &[(200.0, 700.0)],
        &road_mids,
        &AtomicBool::new(false),
    );
    let entrance = table.viewpoint(1).expect("viewpoint before tunnel");
    let exit = table.viewpoint(6).expect("viewpoint after tunnel");
    let inside = table.viewpoint(3).expect("viewpoint inside tunnel");
    assert!(entrance.bits.get(2));
    assert!(!entrance.bits.get(3));
    assert!(exit.bits.get(3));
    assert!(!inside.bits.get(1), "road inside the tunnel stays unset");
    for bit in entrance.bits.iter().chain(exit.bits.iter()) {
        assert!(
            inside.bits.get(bit),
            "tunnel viewpoint missing union bit {bit}"
        );
    }
}

#[test]
fn synthetic_bake_honours_cancellation() {
    let grid = flat_grid(128.0);
    let cancel = AtomicBool::new(true);
    let err = bake_sightline_table(
        &SightlineBakeInput {
            grid: &grid,
            lap_m: 128.0,
            closed: false,
            viewpoint_m: &[0.0],
            viewpoint_eye: &[[0.0, SIGHTLINE_EYE_M, 8.0]],
            targets: vec![SightlineTarget::Road { cell: 0 }],
            samples: &[SightlineBakeSample {
                target: 0,
                position: [32.0, SIGHTLINE_ROAD_TARGET_M, 8.0],
            }],
            tunnel_spans: &[],
            road_mids: &[32.0],
        },
        &cancel,
    )
    .expect_err("cancelled bake");
    assert_eq!(err, LoadError::Cancelled);
}

fn parse_site_kind(site: &str) -> SiteKind {
    match site {
        "bend" => SiteKind::Bend,
        "vista" => SiteKind::Vista,
        "roadside" => SiteKind::Roadside,
        "crest" => SiteKind::Crest,
        "summit" => SiteKind::Summit,
        "valley" => SiteKind::Valley,
        _ => SiteKind::Straight,
    }
}

fn landmark_requests(theme: &Theme) -> Vec<LandmarkRequest> {
    theme
        .landmarks
        .iter()
        .filter(|entry| entry.enabled)
        .map(|entry| LandmarkRequest {
            id: entry.id.clone(),
            footprint_m: entry.footprint_m,
            road_m: entry.road_m,
            site: parse_site_kind(&entry.site),
            rarity: entry.rarity,
            spans_road: entry.spans_road,
        })
        .collect()
}

fn prepare_course(course: Course) -> crate::types::PreparedClosedWorld {
    let theme = theme_for_course(&course);
    prepare_closed_world(
        Arc::new(course),
        theme,
        false,
        &AtomicBool::new(false),
        &AtomicU8::new(0),
        |course, field, theme| {
            place_landmarks(course, theme.seed, &landmark_requests(theme), field)
        },
    )
    .expect("prepare closed world")
}

fn load_route(json: &str) -> Course {
    json.parse().expect("route json")
}

fn heading_rad(course: &Course, distance_m: f64) -> f32 {
    let t = course.tangent_at(distance_m);
    t[0].atan2(t[2])
}

fn angle_delta(a: f32, b: f32) -> f32 {
    let mut d = (a - b).abs();
    while d > std::f32::consts::PI {
        d -= std::f32::consts::TAU;
    }
    d.abs()
}

fn longest_straight_start(course: &Course) -> (f64, f64) {
    let lap = course.length_m();
    let step = 8.0;
    let limit = 5.0_f32.to_radians();
    let mut best_start = 0.0;
    let mut best_len = 0.0;
    let mut run_start = 0.0;
    let mut run_heading = heading_rad(course, 0.0);
    let mut d = step;
    while d <= lap {
        let h = heading_rad(course, d.min(lap - 1.0e-3));
        if angle_delta(h, run_heading) > limit {
            let len = d - step - run_start;
            if len > best_len {
                best_len = len;
                best_start = run_start;
            }
            run_start = d - step;
            run_heading = heading_rad(course, run_start);
        }
        d += step;
    }
    let len = lap - run_start;
    if len > best_len {
        best_len = len;
        best_start = run_start;
    }
    (best_start, best_len)
}

fn road_visible_ahead(
    table: &SightlineTable,
    viewpoint: usize,
    start_m: f32,
    ahead_m: f32,
) -> bool {
    let vp = table.viewpoint(viewpoint).expect("viewpoint");
    let mut d = start_m;
    let end = start_m + ahead_m;
    while d < end {
        let Some(cell) = table.road_target(d + 1.0) else {
            return false;
        };
        if !vp.bits.get(cell) {
            return false;
        }
        d += 64.0;
    }
    true
}

fn assert_straight_sees_1200(course: Course, label: &str) {
    let (start, len) = longest_straight_start(&course);
    assert!(
        len >= 1_200.0,
        "{label} longest straight is only {len:.0} m"
    );
    let prepared = prepare_course(course);
    let start_m = start as f32;
    let viewpoint = ((start_m / SIGHTLINE_VIEW_STEP_M).floor() as usize)
        .min(prepared.sightlines.viewpoint_count().saturating_sub(1));
    assert!(
        road_visible_ahead(&prepared.sightlines, viewpoint, start_m, 1_200.0),
        "{label} start {start:.0} m viewpoint {viewpoint} cannot see 1200 m of road"
    );
}

#[test]
fn lonely_road_longest_straight_sees_1200m() {
    assert_straight_sees_1200(
        load_route(include_str!("../../../godot/routes/lonely_road/route.json")),
        "lonely_road",
    );
}

#[test]
fn salt_basin_longest_straight_sees_1200m() {
    assert_straight_sees_1200(
        load_route(include_str!("../../../godot/routes/salt_basin/route.json")),
        "salt_basin",
    );
}

fn travel_delta(from_m: f64, to_m: f64, lap_m: f64) -> f64 {
    let mut d = (to_m - from_m).abs();
    if d > lap_m * 0.5 {
        d = lap_m - d;
    }
    d
}

fn horiz(a: [f32; 3], b: [f32; 3]) -> f32 {
    let dx = b[0] - a[0];
    let dz = b[2] - a[2];
    (dx * dx + dz * dz).sqrt()
}

#[test]
fn harbour_crit_sees_distant_landmark_across_water() {
    // Viewpoint 0 at 0 m; harbour_warehouse is ~1360 m along the lap and
    // ~1044 m away in space, across the harbour water.
    let course = load_route(include_str!(
        "../../../godot/routes/harbour_crit/route.json"
    ));
    let prepared = prepare_course(course.clone());
    let site = prepared
        .placed
        .iter()
        .enumerate()
        .find(|(_, site)| {
            site.id == "harbour_warehouse"
                && travel_delta(0.0, site.distance_m, course.length_m()) > 1_000.0
        })
        .expect("distant harbour_warehouse");
    let along = travel_delta(0.0, site.1.distance_m, course.length_m());
    let space = horiz(
        course.position_at(0.0),
        [site.1.x, site.1.ground_y, site.1.z],
    );
    assert!(along > 1_000.0, "along {along:.0} m");
    assert!(space > 600.0, "space {space:.0} m");
    let target = prepared
        .sightlines
        .target_of(SightlineTarget::Landmark(site.0))
        .expect("landmark target");
    assert!(
        prepared
            .sightlines
            .viewpoint(0)
            .expect("viewpoint 0")
            .bits
            .get(target),
        "viewpoint 0 should see harbour_warehouse across the water"
    );
}

#[test]
fn penguin_pass_hides_nearby_road_behind_terrain() {
    // Viewpoint 0 at 0 m; road cell 18 (mid 1184 m) sits ~1035 m away in
    // space and is hidden by terrain.
    let course = Course::penguin_pass();
    let prepared = prepare_course(course.clone());
    let eye = course.position_at(0.0);
    let mid = 18.5 * 64.0;
    let space = horiz(eye, course.position_at(mid));
    assert!(space <= 1_500.0, "space {space:.0} m");
    assert!(
        !prepared
            .sightlines
            .viewpoint(0)
            .expect("viewpoint 0")
            .bits
            .get(18),
        "road cell 18 should stay hidden from the start"
    );
}
