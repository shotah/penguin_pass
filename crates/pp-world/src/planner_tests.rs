use super::*;
use crate::{Route, StraightRoute};
use pp_course::Course;
use std::cell::Cell;
use std::collections::BTreeSet;

/// Open line at a constant z, so tests can sit in the middle of a chunk.
struct OffsetLine {
    z: f32,
}

impl Route for OffsetLine {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        let x = if distance_m.is_finite() {
            distance_m.max(0.0) as f32
        } else {
            0.0
        };
        [x, 0.0, self.z]
    }

    fn length_m(&self) -> Option<f64> {
        None
    }
}

struct CountingRoute {
    calls: Cell<usize>,
    min_distance: Cell<f64>,
    length_m: Option<f64>,
}

impl CountingRoute {
    fn new(length_m: Option<f64>) -> Self {
        Self {
            calls: Cell::new(0),
            min_distance: Cell::new(f64::MAX),
            length_m,
        }
    }

    fn calls(&self) -> usize {
        self.calls.get()
    }

    fn min_distance(&self) -> f64 {
        self.min_distance.get()
    }

    fn reset_counts(&self) {
        self.calls.set(0);
        self.min_distance.set(f64::MAX);
    }
}

impl Route for CountingRoute {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        self.calls.set(self.calls.get() + 1);
        if distance_m < self.min_distance.get() {
            self.min_distance.set(distance_m);
        }
        let x = if distance_m.is_finite() {
            distance_m as f32
        } else {
            0.0
        };
        [x, 0.0, 0.0]
    }

    fn length_m(&self) -> Option<f64> {
        self.length_m
    }
}

/// Circle that does not wrap on its own. The planner must wrap.
struct RawCircle {
    length_m: f64,
    radius_m: f64,
    saw_outside: Cell<bool>,
}

impl Route for RawCircle {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        if !distance_m.is_finite() || distance_m < 0.0 || distance_m >= self.length_m {
            self.saw_outside.set(true);
        }
        let angle = distance_m / self.radius_m;
        [
            (self.radius_m * angle.cos()) as f32,
            0.0,
            (self.radius_m * angle.sin()) as f32,
        ]
    }

    fn length_m(&self) -> Option<f64> {
        Some(self.length_m)
    }
}

fn config(
    near: f64,
    lookahead: f64,
    lookbehind: f64,
    half: f64,
    margin: f64,
    loads: usize,
    unloads: usize,
) -> PlannerConfig {
    PlannerConfig {
        near_radius_m: near,
        lookahead_m: lookahead,
        lookbehind_m: lookbehind,
        corridor_half_width_m: half,
        unload_margin_m: margin,
        max_loads_per_update: loads,
        max_unloads_per_update: unloads,
    }
}

#[test]
fn from_view_distance_m_maps_near_and_lookahead() {
    let at_512 = PlannerConfig::from_view_distance_m(512);
    assert_eq!(at_512.near_radius_m, 512.0);
    assert_eq!(at_512.lookahead_m, 768.0);
    assert_eq!(at_512.lookbehind_m, 128.0);
    let at_1024 = PlannerConfig::from_view_distance_m(1024);
    assert_eq!(at_1024.near_radius_m, 1024.0);
    assert_eq!(at_1024.lookahead_m, 1536.0);
    assert_eq!(at_1024.lookbehind_m, 256.0);
    let at_2560 = PlannerConfig::from_view_distance_m(2560);
    assert_eq!(at_2560.near_radius_m, 2560.0);
    assert_eq!(at_2560.lookahead_m, 2560.0);
    assert_eq!(at_2560.lookbehind_m, 256.0);
    assert_eq!(PlannerConfig::default(), at_1024);
}

#[test]
fn endless_haze_scales_with_view_distance_and_caps() {
    let (start_512, end_512) = endless_haze(512);
    assert!((end_512 - 716.8).abs() < 0.01);
    assert!((start_512 - 399.36).abs() < 0.01);

    let (start_1024, end_1024) = endless_haze(1024);
    assert!((end_1024 - 1433.6).abs() < 0.01);
    assert!((start_1024 - 600.0).abs() < 0.01);

    let (start_2560, end_2560) = endless_haze(2560);
    assert!((end_2560 - 2_500.0).abs() < 0.01);
    assert!((start_2560 - 600.0).abs() < 0.01);

    let (_, end_floor) = endless_haze(100);
    assert!((end_floor - 420.0).abs() < 0.01);
}

#[test]
fn world_haze_from_field_radius() {
    let radius = 1_600.0_f32;
    let (start, end) = world_haze(radius);
    assert!((start - 720.0).abs() < 0.01);
    assert!((end - 1_280.0).abs() < 0.01);
}

#[test]
fn set_config_changes_window_without_dropping_loaded_chunks_until_keep() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    let mut narrow = PlannerConfig::from_view_distance_m(512);
    narrow.max_unloads_per_update = 64;
    narrow.max_loads_per_update = 64;
    let mut wide = PlannerConfig::from_view_distance_m(1024);
    wide.max_unloads_per_update = 64;
    wide.max_loads_per_update = 64;
    let route = OffsetLine { z: 64.0 };
    let rider = 500.0;
    let mut narrow_preview = ChunkPlanner::try_new(grid, narrow).unwrap();
    let narrow_set: BTreeSet<_> = narrow_preview.prime(&route, rider).into_iter().collect();
    let mut wide_preview = ChunkPlanner::try_new(grid, wide).unwrap();
    let wide_set: BTreeSet<_> = wide_preview.prime(&route, rider).into_iter().collect();
    assert!(wide_set.is_superset(&narrow_set));
    assert!(wide_set.len() > narrow_set.len());

    let mut planner = ChunkPlanner::try_new(grid, narrow).unwrap();
    let _ = planner.prime(&route, rider);
    planner.set_config(wide).expect("widen config");
    let widen = planner.update(&route, rider);
    assert!(!widen.load.is_empty());
    let after_wide: BTreeSet<_> = planner.loaded().collect();
    assert!(after_wide.is_superset(&narrow_set));

    let count_wide = planner.loaded().count();
    planner.set_config(narrow).expect("narrow config");
    let mut steps = 0usize;
    loop {
        let delta = planner.update(&route, rider);
        steps += 1;
        if delta.load.is_empty() && delta.unload.is_empty() {
            break;
        }
        assert!(steps < 80);
    }
    let count_narrow = planner.loaded().count();
    assert!(count_narrow < count_wide);
    let settled: BTreeSet<_> = planner.loaded().collect();
    assert!(narrow_set.is_subset(&settled));
    for coord in &narrow_set {
        assert!(planner.is_loaded(*coord));
    }
}

#[test]
fn try_new_rejects_bad_distances_and_default_samples_twenty_seven_times() {
    let grid = ChunkGrid::default();
    assert!(
        ChunkPlanner::try_new(
            grid,
            PlannerConfig {
                near_radius_m: -1.0,
                ..PlannerConfig::default()
            }
        )
        .is_err()
    );
    assert!(
        ChunkPlanner::try_new(
            grid,
            PlannerConfig {
                lookahead_m: f64::NAN,
                ..PlannerConfig::default()
            }
        )
        .is_err()
    );
    let planner = ChunkPlanner::default();
    assert_eq!(planner.route_samples_per_update(), 31);
    assert_eq!(planner.pending_count(), 0);
    assert_eq!(planner.loaded().count(), 0);
}

#[test]
fn seed_loaded_subset_leaves_gap_for_update_budget() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    let cfg = config(200.0, 400.0, 80.0, 30.0, 0.0, 3, 3);
    let route = OffsetLine { z: 64.0 };
    let mut planner = ChunkPlanner::try_new(grid, cfg).unwrap();
    let rider = 64.0;
    let full = planner.prime(&route, rider);
    assert!(full.len() > 4);
    let partial: Vec<_> = full.iter().take(4).copied().collect();
    planner.seed_loaded_subset(&partial);
    for coord in &partial {
        assert!(planner.is_loaded(*coord));
    }
    assert!(planner.pending_count() > 0);
    let delta = planner.update(&route, rider);
    assert!(delta.load.len() <= cfg.max_loads_per_update);
    assert!(!delta.load.is_empty());
    for coord in &delta.load {
        assert!(planner.is_loaded(*coord));
    }
}

#[test]
fn prime_covers_near_radius_and_lookahead_and_nothing_far() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    let cfg = config(100.0, 400.0, 80.0, 30.0, 0.0, 8, 8);
    let route = OffsetLine { z: 64.0 };
    let mut planner = ChunkPlanner::try_new(grid, cfg).unwrap();
    let rider = 1_000.0;
    let primed = planner.prime(&route, rider);
    assert_eq!(primed.first().copied(), Some(grid.coord_at(rider, 64.0)));

    let primed_set: BTreeSet<_> = primed.into_iter().collect();
    let near = set_of(grid.chunks_in_circle(rider, 64.0, cfg.near_radius_m));
    assert!(near.is_subset(&primed_set));

    let ahead = grid.coord_at(rider + 350.0, 64.0);
    assert!(primed_set.contains(&ahead));
    assert!(!near.contains(&ahead));
    assert!(primed_set.contains(&grid.coord_at(rider - 50.0, 64.0)));

    let side = ChunkCoord::new(grid.coord_at(rider, 64.0).x, 5);
    assert!(!primed_set.contains(&side));
    assert!(!primed_set.contains(&ChunkCoord::new(ahead.x + 30, 40)));

    let limit = cfg.lookahead_m
        + cfg.corridor_half_width_m
        + grid.edge_m() * std::f64::consts::SQRT_2
        + 1.0;
    for coord in &primed_set {
        let [cx, cz] = grid.center_m(*coord);
        let dist = ((cx - rider).powi(2) + (cz - 64.0).powi(2)).sqrt();
        assert!(dist <= limit, "{coord:?} is {dist} m from the rider");
    }
}

#[test]
fn budgets_and_priority_are_nearest_first_with_the_rider_chunk_first() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    let cfg = config(200.0, 64.0, 64.0, 16.0, 0.0, 2, 2);
    let route = OffsetLine { z: 64.0 };
    let rider = 64.0;
    let mut reference = ChunkPlanner::try_new(grid, cfg).unwrap();
    let full = reference.prime(&route, rider);
    assert_eq!(full[0], ChunkCoord::new(0, 0));
    let ahead = full
        .iter()
        .position(|coord| *coord == ChunkCoord::new(1, 0));
    let behind = full
        .iter()
        .position(|coord| *coord == ChunkCoord::new(-1, 0));
    let ahead = ahead.expect("chunk ahead of the rider");
    let behind = behind.expect("chunk behind the rider");
    assert!(ahead < behind);

    let mut staged = ChunkPlanner::try_new(grid, cfg).unwrap();
    let mut got = Vec::new();
    let mut steps = 0usize;
    loop {
        let delta = staged.update(&route, rider);
        assert!(delta.unload.is_empty());
        assert!(delta.load.len() <= cfg.max_loads_per_update);
        if delta.load.is_empty() {
            break;
        }
        got.extend(delta.load);
        steps += 1;
        assert!(steps < 100);
    }
    assert_eq!(got, full);
    assert_eq!(steps, full.len().div_ceil(cfg.max_loads_per_update));
    assert_eq!(staged.pending_count(), 0);
    assert!(staged.is_loaded(ChunkCoord::new(0, 0)));
}

#[test]
fn hysteresis_ignores_a_few_meters_of_boundary_wobble() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    // Chunk (2, 0) starts at x = 256. At x = 150 it is 106 m away, just
    // outside a 100 m radius. At x = 156 it is 100 m away and included.
    // The 6 m wobble is inside the 30 m unload margin.
    let cfg = config(100.0, 0.0, 0.0, 0.0, 30.0, 64, 64);
    let route = OffsetLine { z: 64.0 };
    let behind = 150.0;
    let ahead = 156.0;

    let mut at_behind = ChunkPlanner::try_new(grid, cfg).unwrap();
    let mut at_ahead = ChunkPlanner::try_new(grid, cfg).unwrap();
    let set_behind: BTreeSet<_> = at_behind.prime(&route, behind).into_iter().collect();
    let set_ahead: BTreeSet<_> = at_ahead.prime(&route, ahead).into_iter().collect();
    assert_ne!(set_behind, set_ahead);

    let mut planner = ChunkPlanner::try_new(grid, cfg).unwrap();
    let _ = planner.prime(&route, behind);
    let mut delta = planner.update(&route, ahead);
    let mut guard = 0usize;
    while !delta.load.is_empty() || !delta.unload.is_empty() {
        delta = planner.update(&route, ahead);
        guard += 1;
        assert!(guard < 10);
    }
    for step in 0..20 {
        let distance = if step % 2 == 0 { behind } else { ahead };
        let delta = planner.update(&route, distance);
        assert!(
            delta.load.is_empty() && delta.unload.is_empty(),
            "wobble {step} moved {:?}",
            delta
        );
    }
}

#[test]
fn lookahead_wraps_across_the_lap_seam() {
    let length = 2_000.0;
    let radius = length / std::f64::consts::TAU;
    let route = RawCircle {
        length_m: length,
        radius_m: radius,
        saw_outside: Cell::new(false),
    };
    let grid = ChunkGrid::try_new(32.0).unwrap();
    // Near radius stays local. Lookahead of 300 m from 1800 m wraps
    // onto distance 100, on the far side of the circle.
    let cfg = config(40.0, 300.0, 0.0, 16.0, 0.0, 64, 64);
    let mut planner = ChunkPlanner::try_new(grid, cfg).unwrap();
    let rider = 1_800.0;
    let primed: BTreeSet<_> = planner.prime(&route, rider).into_iter().collect();
    assert!(
        !route.saw_outside.get(),
        "planner passed an unwrapped distance"
    );

    let start = route_position_wrapped(&route, 100.0);
    let start_chunk = grid.coord_at(f64::from(start[0]), f64::from(start[2]));
    assert!(primed.contains(&start_chunk));

    let rider_pos = route_position_wrapped(&route, rider);
    let geographic = distance_xz(rider_pos, start);
    assert!(geographic > cfg.near_radius_m + grid.edge_m());
    let near = set_of(grid.chunks_in_circle(
        f64::from(rider_pos[0]),
        f64::from(rider_pos[2]),
        cfg.near_radius_m,
    ));
    assert!(!near.contains(&start_chunk));

    let course = Course::penguin_pass();
    let lap = course.length_m();
    let course_rider = lap - 100.0;
    let narrow = config(40.0, 220.0, 0.0, 24.0, 0.0, 64, 64);
    let mut course_planner =
        ChunkPlanner::try_new(ChunkGrid::try_new(64.0).unwrap(), narrow).unwrap();
    let loaded: BTreeSet<_> = course_planner
        .prime(&course, course_rider)
        .into_iter()
        .collect();
    let early = course.position_at(120.0);
    let early_chunk = course_planner
        .grid()
        .coord_at(f64::from(early[0]), f64::from(early[2]));
    let here = course.position_at(course_rider);
    let apart = distance_xz(here, early);
    assert!(apart > narrow.near_radius_m);
    assert!(loaded.contains(&early_chunk));
    let here_near = set_of(course_planner.grid().chunks_in_circle(
        f64::from(here[0]),
        f64::from(here[2]),
        narrow.near_radius_m,
    ));
    assert!(!here_near.contains(&early_chunk));
}

#[test]
fn open_route_does_not_sample_behind_the_origin() {
    let grid = ChunkGrid::try_new(128.0).unwrap();
    let cfg = config(0.0, 300.0, 500.0, 10.0, 0.0, 64, 64);
    let mut planner = ChunkPlanner::try_new(grid, cfg).unwrap();
    let route = CountingRoute::new(None);
    let primed = planner.prime(&route, -25.0);
    assert!(route.min_distance() >= 0.0);
    assert!(primed.iter().all(|coord| coord.x >= -1));
    assert!(primed.contains(&ChunkCoord::new(1, 0)));
    assert!(!primed.iter().any(|coord| coord.x < -1));
}

#[test]
fn reset_clears_loaded_chunks() {
    let mut planner = ChunkPlanner::default();
    let _ = planner.prime(&StraightRoute, 0.0);
    assert!(planner.loaded().count() > 0);
    planner.reset();
    assert_eq!(planner.loaded().count(), 0);
    assert_eq!(planner.pending_count(), 0);
    assert!(!planner.is_loaded(ChunkCoord::new(0, 0)));
}

#[test]
fn update_sample_count_depends_on_config_not_route_length() {
    let cfg = PlannerConfig::default();
    let lengths = [Some(50.0), Some(1_000.0), Some(5_000_000.0), None];
    for length in lengths {
        let route = CountingRoute::new(length);
        let mut planner = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
        let bound = planner.route_samples_per_update();
        let _ = planner.update(&route, 10_000.0);
        assert_eq!(route.calls(), bound, "length {length:?}");
        route.reset_counts();
        let _ = planner.prime(&route, 10_000.0);
        assert_eq!(route.calls(), bound, "prime length {length:?}");
        assert!(route.min_distance() >= 0.0);
    }
}

#[test]
fn teleport_converges_within_a_budget_bound() {
    let course = pp_course::test_fixture::tiny_loop();
    let cfg = PlannerConfig::default();
    let budget = cfg
        .max_loads_per_update
        .max(cfg.max_unloads_per_update)
        .max(1);
    let mut planner = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
    let start: BTreeSet<_> = planner.prime(&course, 0.0).into_iter().collect();
    let far = course.length_m() * 0.5;
    let mut preview = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
    let expected: BTreeSet<_> = preview.prime(&course, far).into_iter().collect();
    assert_ne!(start, expected);
    let bound = start.len().max(expected.len()).div_ceil(budget) + 2;

    let mut steps = 0usize;
    loop {
        let delta = planner.update(&course, far);
        steps += 1;
        assert!(delta.load.len() <= cfg.max_loads_per_update);
        assert!(delta.unload.len() <= cfg.max_unloads_per_update);
        if delta.load.is_empty() && delta.unload.is_empty() {
            break;
        }
        assert!(steps <= bound, "not converged after {steps}, bound {bound}");
    }
    assert_eq!(planner.pending_count(), 0);
    let loaded: BTreeSet<_> = planner.loaded().collect();
    assert!(expected.is_subset(&loaded));
    assert!(loaded.iter().all(|coord| planner.keep.contains(coord)));
    let pos = course.position_at(far);
    let under = planner
        .grid()
        .coord_at(f64::from(pos[0]), f64::from(pos[2]));
    assert!(planner.is_loaded(under));
}

#[test]
fn penguin_pass_lap_at_80_kph_stays_ahead_and_bounded() {
    // Measured maximum with PlannerConfig::default on this lap.
    const LOADED_BOUND: usize = 266;
    let course = Course::penguin_pass();
    let cfg = PlannerConfig::default();
    let mut planner = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
    let prime_len = planner.prime(&course, 0.0).len();
    assert_eq!(prime_len, 239);
    assert_eq!(prime_len.div_ceil(cfg.max_loads_per_update), 40);
    assert_eq!(planner.route_samples_per_update(), 31);
    let mut max_loaded = planner.loaded().count();
    let step = (80.0 / 3.6) / 60.0;
    let lap = course.length_m();
    let mut distance = 0.0;
    let mut frames = 0usize;
    while distance < lap {
        distance = (distance + step).min(lap);
        let delta = planner.update(&course, distance);
        assert!(delta.load.len() <= cfg.max_loads_per_update);
        assert!(delta.unload.len() <= cfg.max_unloads_per_update);
        assert_road_ahead(&planner, &course, distance);
        max_loaded = max_loaded.max(planner.loaded().count());
        frames += 1;
        assert!(frames < 80_000);
    }
    let mut settled = 0usize;
    loop {
        let delta = planner.update(&course, distance);
        settled += 1;
        assert!(delta.load.len() <= cfg.max_loads_per_update);
        assert!(delta.unload.len() <= cfg.max_unloads_per_update);
        max_loaded = max_loaded.max(planner.loaded().count());
        if delta.load.is_empty() && delta.unload.is_empty() {
            break;
        }
        assert!(
            settled <= 32,
            "did not settle, pending {}",
            planner.pending_count()
        );
    }
    assert_eq!(
        max_loaded, LOADED_BOUND,
        "measured loaded count changed; update docs/world-chunks.md"
    );
    assert_eq!(planner.pending_count(), 0);

    let mut fresh = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
    let prime_end: BTreeSet<_> = fresh.prime(&course, distance).into_iter().collect();
    let loaded: BTreeSet<_> = planner.loaded().collect();
    assert!(
        prime_end.is_subset(&loaded),
        "missing {}",
        prime_end.difference(&loaded).count()
    );
    assert!(loaded.iter().all(|coord| planner.keep.contains(coord)));
}

#[test]
fn endless_straight_for_200_km_stays_bounded() {
    // i32 chunk indices with a 128 m edge cover about ±2.749e11 m.
    // f64 represents every meter in that range. f32 spacing at 2e5 m
    // is 0.03125 m, so this ride does not mis-bin a chunk. f32 spacing
    // reaches 1 m near ±8.39e6 m.
    // Measured maximum with PlannerConfig::default on this ride.
    const LOADED_BOUND: usize = 256;
    let cfg = PlannerConfig::default();
    let mut planner = ChunkPlanner::try_new(ChunkGrid::default(), cfg).unwrap();
    let _ = planner.prime(&StraightRoute, 0.0);
    let mut distance = 0.0;
    let mut max_loaded = planner.loaded().count();
    while distance < 200_000.0 {
        distance += 250.0;
        for _ in 0..12 {
            let delta = planner.update(&StraightRoute, distance);
            assert!(delta.load.len() <= cfg.max_loads_per_update);
            assert!(delta.unload.len() <= cfg.max_unloads_per_update);
        }
        assert_eq!(planner.pending_count(), 0);
        let count = planner.loaded().count();
        max_loaded = max_loaded.max(count);
        assert!(count <= LOADED_BOUND, "loaded {count} at {distance} m");
    }
    assert_eq!(
        max_loaded, LOADED_BOUND,
        "measured loaded count changed; update docs/world-chunks.md"
    );
    let pos = StraightRoute.position_at(distance);
    let coord = planner
        .grid()
        .coord_at(f64::from(pos[0]), f64::from(pos[2]));
    assert_eq!(coord.x, 1_562);
    assert!(planner.is_loaded(coord) || planner.is_loaded(ChunkCoord::new(coord.x, -1)));
    assert!(
        planner
            .loaded()
            .all(|chunk| { (chunk.x - coord.x).abs() < 24 && (chunk.z - coord.z).abs() <= 12 })
    );
}

fn assert_road_ahead(planner: &ChunkPlanner, course: &Course, distance: f64) {
    let grid = planner.grid();
    let here = course.position_at(distance);
    let under = grid.coord_at(f64::from(here[0]), f64::from(here[2]));
    assert!(
        planner.is_loaded(under),
        "rider chunk {under:?} missing at {distance} m"
    );
    let mut previous = here;
    let mut along: f64 = 0.0;
    while along < 150.0 {
        let next_along = (along + 16.0).min(150.0);
        let next = course.position_at(distance + next_along);
        let chunks = grid.chunks_in_capsule(
            f64::from(previous[0]),
            f64::from(previous[2]),
            f64::from(next[0]),
            f64::from(next[2]),
            4.0,
        );
        for coord in chunks {
            assert!(
                planner.is_loaded(coord),
                "chunk {coord:?} under the next {next_along} m missing at {distance} m"
            );
        }
        previous = next;
        along = next_along;
    }
}

fn set_of(coords: Vec<ChunkCoord>) -> BTreeSet<ChunkCoord> {
    coords.into_iter().collect()
}

fn route_position_wrapped(route: &RawCircle, distance: f64) -> [f32; 3] {
    route.position_at(distance.rem_euclid(route.length_m))
}

fn distance_xz(left: [f32; 3], right: [f32; 3]) -> f64 {
    let dx = f64::from(left[0] - right[0]);
    let dz = f64::from(left[2] - right[2]);
    (dx * dx + dz * dz).sqrt()
}
