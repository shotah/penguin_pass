use super::*;

const RECT: MapRect = MapRect {
    left: 0.0,
    top: 0.0,
    width: 100.0,
    height: 100.0,
};

struct SegmentPath {
    length_m: f64,
    wraps: bool,
    sample: Box<dyn Fn(f64) -> [f32; 3] + Send + Sync>,
    tangent: Box<dyn Fn(f64) -> [f32; 3] + Send + Sync>,
    grade: Box<dyn Fn(f64) -> f64 + Send + Sync>,
}

impl PathSample for SegmentPath {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        (self.sample)(distance_m)
    }

    fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
        (self.tangent)(distance_m)
    }

    fn elevation_at(&self, _distance_m: f64) -> f64 {
        0.0
    }

    fn grade_pct_at(&self, distance_m: f64) -> f64 {
        (self.grade)(distance_m)
    }

    fn length_m(&self) -> Option<f64> {
        Some(self.length_m)
    }

    fn wraps(&self) -> bool {
        self.wraps
    }
}

fn open_line_along_x(length_m: f64) -> SegmentPath {
    SegmentPath {
        length_m,
        wraps: false,
        sample: Box::new(move |distance_m| {
            let t = (distance_m / length_m).clamp(0.0, 1.0) as f32;
            [t * 1000.0, 0.0, 0.0]
        }),
        tangent: Box::new(|_| [1.0, 0.0, 0.0]),
        grade: Box::new(|_| 0.0),
    }
}

fn closed_square_loop(length_m: f64) -> SegmentPath {
    SegmentPath {
        length_m,
        wraps: true,
        sample: Box::new(move |distance_m| {
            let t = (distance_m / length_m).rem_euclid(1.0);
            let side = (t * 4.0).floor() as i32;
            let u = ((t * 4.0) - side as f64) as f32;
            match side {
                0 => [u * 100.0, 0.0, 0.0],
                1 => [100.0, 0.0, u * 100.0],
                2 => [100.0 - u * 100.0, 0.0, 100.0],
                _ => [0.0, 0.0, 100.0 - u * 100.0],
            }
        }),
        tangent: Box::new(|_| [0.0, 0.0, -1.0]),
        grade: Box::new(|_| 0.0),
    }
}

/// Lemniscate-style loop: `x = 80*sin(t)`, `z = 80*sin(2t)`, one period closed.
fn figure_eight_path() -> SegmentPath {
    const SCALE: f32 = 80.0;
    const LENGTH_M: f64 = 800.0;
    SegmentPath {
        length_m: LENGTH_M,
        wraps: true,
        sample: Box::new(move |distance_m| {
            let t = (distance_m / LENGTH_M).rem_euclid(1.0) * std::f64::consts::TAU;
            let x = (SCALE as f64 * t.sin()) as f32;
            let z = (SCALE as f64 * (2.0 * t).sin()) as f32;
            [x, 0.0, z]
        }),
        tangent: Box::new(|_| [0.0, 0.0, -1.0]),
        grade: Box::new(|_| 0.0),
    }
}

struct ReversibleTangent {
    inner: SegmentPath,
    reverse: bool,
}

impl PathSample for ReversibleTangent {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        self.inner.position_at(distance_m)
    }

    fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
        let mut t = self.inner.tangent_at(distance_m);
        if self.reverse {
            t[0] = -t[0];
            t[1] = -t[1];
            t[2] = -t[2];
        }
        t
    }

    fn elevation_at(&self, distance_m: f64) -> f64 {
        self.inner.elevation_at(distance_m)
    }

    fn grade_pct_at(&self, distance_m: f64) -> f64 {
        self.inner.grade_pct_at(distance_m)
    }

    fn length_m(&self) -> Option<f64> {
        self.inner.length_m()
    }

    fn wraps(&self) -> bool {
        self.inner.wraps()
    }
}

fn px_dist(a: Pt, b: Pt) -> f32 {
    let dx = a.x - b.x;
    let dy = a.y - b.y;
    (dx * dx + dy * dy).sqrt()
}

fn well_center(rect: MapRect) -> Pt {
    well_center_pt(rect)
}

fn nearest_line_distance(map: &MiniMap, point: Pt) -> f32 {
    let mut best = f32::INFINITY;
    for window in map.line.windows(2) {
        let a = window[0];
        let b = window[1];
        let ab_x = b.x - a.x;
        let ab_y = b.y - a.y;
        let len_sq = ab_x * ab_x + ab_y * ab_y;
        let t = if len_sq < 1e-9 {
            0.0
        } else {
            ((point.x - a.x) * ab_x + (point.y - a.y) * ab_y) / len_sq
        };
        let t = t.clamp(0.0, 1.0);
        let close = Pt {
            x: a.x + ab_x * t,
            y: a.y + ab_y * t,
        };
        best = best.min(px_dist(point, close));
    }
    best
}

#[test]
fn fit_keeps_aspect_for_a_long_thin_route() {
    let path = open_line_along_x(10_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    assert!(map.line.len() >= 2);
    let ys: Vec<f32> = map.line.iter().map(|point| point.y).collect();
    let y_span = ys.iter().copied().fold(f32::NEG_INFINITY, f32::max)
        - ys.iter().copied().fold(f32::INFINITY, f32::min);
    assert!(
        y_span < 5.0,
        "a route along +X should not stretch vertically to fill the rect"
    );
    let xs: Vec<f32> = map.line.iter().map(|point| point.x).collect();
    let x_span = xs.iter().copied().fold(f32::NEG_INFINITY, f32::max)
        - xs.iter().copied().fold(f32::INFINITY, f32::min);
    assert!(x_span > 80.0, "the long axis should use most of the width");
}

#[test]
fn closed_sample_list_ends_where_it_starts() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    assert!(map.line.len() >= 3);
    assert_eq!(map.line.first(), map.line.last());
    assert_eq!(
        map.samples.first().map(|s| (s.x, s.z)),
        map.samples.last().map(|s| (s.x, s.z))
    );
}

#[test]
fn open_sample_list_does_not_invent_a_closing_chord() {
    let path = open_line_along_x(500.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let first = map.samples.first().unwrap();
    let last = map.samples.last().unwrap();
    assert!((first.x - 0.0).abs() < 0.1);
    assert!((last.x - 1000.0).abs() < 1.0);
    assert_ne!(map.line.first(), map.line.last());
}

#[test]
fn figure_eight_nearby_distances_stay_apart_on_the_map() {
    const SAMPLE_GAP_M: f64 = 3.0 * 16.0;
    const MIN_WORLD_M: f32 = 25.0;
    const MIN_PIXEL: f32 = 12.0;

    let path = figure_eight_path();
    let map = MiniMap::build_closed_or_open(&path, RECT);
    assert!(map.samples.len() >= 4);

    let mut pair = None;
    'outer: for i in 0..map.samples.len().saturating_sub(1) {
        for j in (i + 1)..map.samples.len() {
            if (map.line_m[i] - map.line_m[j]).abs() > SAMPLE_GAP_M {
                continue;
            }
            let si = &map.samples[i];
            let sj = &map.samples[j];
            let wx = si.x - sj.x;
            let wz = si.z - sj.z;
            if (wx * wx + wz * wz).sqrt() < MIN_WORLD_M {
                continue;
            }
            pair = Some((map.line[i], map.line[j]));
            break 'outer;
        }
    }
    let (a, b) = pair.expect("figure-8 should yield nearby-distance samples on different (x,z)");
    let dx = a.x - b.x;
    let dy = a.y - b.y;
    assert!(
        (dx * dx + dy * dy).sqrt() > MIN_PIXEL,
        "lobes with different (x,z) at nearby distances must not collapse on the map"
    );
}

#[test]
fn missing_or_tiny_path_yields_empty_polyline() {
    let zero = SegmentPath {
        length_m: 0.0,
        wraps: false,
        sample: Box::new(|_| [0.0, 0.0, 0.0]),
        tangent: Box::new(|_| [0.0, 0.0, -1.0]),
        grade: Box::new(|_| 0.0),
    };
    let map = MiniMap::build_closed_or_open(&zero, RECT);
    assert!(map.line.is_empty());

    struct Endless;
    impl PathSample for Endless {
        fn position_at(&self, _: f64) -> [f32; 3] {
            [0.0; 3]
        }
        fn tangent_at(&self, _: f64) -> [f32; 3] {
            [0.0, 0.0, -1.0]
        }
        fn elevation_at(&self, _: f64) -> f64 {
            0.0
        }
        fn grade_pct_at(&self, _: f64) -> f64 {
            0.0
        }
        fn length_m(&self) -> Option<f64> {
            None
        }
        fn wraps(&self) -> bool {
            false
        }
    }
    let endless = MiniMap::build_closed_or_open(&Endless, RECT);
    assert!(endless.line.is_empty());
}

#[test]
fn north_up_places_larger_z_higher_on_the_screen() {
    let path = SegmentPath {
        length_m: 100.0,
        wraps: false,
        sample: Box::new(|distance_m| {
            if distance_m < 50.0 {
                [0.0, 0.0, 0.0]
            } else {
                [0.0, 0.0, 200.0]
            }
        }),
        tangent: Box::new(|_| [0.0, 0.0, 1.0]),
        grade: Box::new(|_| 0.0),
    };
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let south = map.line[0];
    let north = map.line[map.line.len() - 1];
    assert!(
        north.y < south.y,
        "larger world Z (north) must have smaller screen Y"
    );
}

#[test]
fn marker_at_zero_sits_on_start() {
    let path = open_line_along_x(800.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let start = map.line[0];
    let mark = map
        .project(&path, 0.0)
        .expect("marker should project on a built map");
    assert!(px_dist(mark.at, start) < 0.5);
    let start_mark = map.start_mark(&path).expect("start mark");
    assert!(px_dist(start_mark.at, start) < 0.5);
}

#[test]
fn marker_at_mid_lap_lies_on_the_polyline() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let mid = map.length_m * 0.5;
    let mark = map
        .project(&path, mid)
        .expect("mid-lap marker should project");
    assert!(
        nearest_line_distance(&map, mark.at) < 1.5,
        "marker should sit on the fitted polyline"
    );
}

#[test]
fn heading_follows_reverse() {
    let path = open_line_along_x(500.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let forward = ReversibleTangent {
        inner: path,
        reverse: false,
    };
    let reverse = ReversibleTangent {
        inner: open_line_along_x(500.0),
        reverse: true,
    };
    let fwd = map.project(&forward, 100.0).expect("forward heading");
    let rev = map.project(&reverse, 100.0).expect("reverse heading");
    assert!((fwd.heading_x - 1.0).abs() < 0.01);
    assert!((rev.heading_x + 1.0).abs() < 0.01);
    assert!((fwd.heading_y - rev.heading_y).abs() < 0.01);
}

#[test]
fn open_route_has_finish_mark_closed_loop_does_not() {
    let open_path = open_line_along_x(600.0);
    let open_map = MiniMap::build_closed_or_open(&open_path, RECT);
    let finish = open_map
        .finish_mark(&open_path)
        .expect("open route should have a finish mark");
    let end = *open_map.line.last().unwrap();
    assert!(px_dist(finish.at, end) < 1.0);

    let closed_path = closed_square_loop(400.0);
    let closed_map = MiniMap::build_closed_or_open(&closed_path, RECT);
    assert!(closed_map.finish_mark(&closed_path).is_none());
    let start_only = closed_map.start_mark(&closed_path).expect("start on loop");
    assert!(px_dist(start_only.at, closed_map.line[0]) < 0.5);
}

#[test]
fn ridden_ahead_split_at_mid_lap_is_non_empty_both_sides() {
    let path = open_line_along_x(2_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let split = map.split_ridden_ahead(&path, map.length_m * 0.5);
    assert!(split.ridden.len() >= 2);
    assert!(split.ahead.len() >= 2);
}

#[test]
fn empty_map_project_returns_none() {
    let map = MiniMap::default();
    struct Dummy;
    impl PathSample for Dummy {
        fn position_at(&self, _: f64) -> [f32; 3] {
            [0.0; 3]
        }
        fn tangent_at(&self, _: f64) -> [f32; 3] {
            [1.0, 0.0, 0.0]
        }
        fn elevation_at(&self, _: f64) -> f64 {
            0.0
        }
        fn grade_pct_at(&self, _: f64) -> f64 {
            0.0
        }
        fn length_m(&self) -> Option<f64> {
            Some(100.0)
        }
        fn wraps(&self) -> bool {
            false
        }
    }
    let dummy = Dummy;
    assert!(map.project(&dummy, 0.0).is_none());
    assert!(map.start_mark(&dummy).is_none());
}

struct EndlessAlongX;

impl PathSample for EndlessAlongX {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        [distance_m as f32, 0.0, 0.0]
    }

    fn tangent_at(&self, _: f64) -> [f32; 3] {
        [1.0, 0.0, 0.0]
    }

    fn elevation_at(&self, _: f64) -> f64 {
        0.0
    }

    fn grade_pct_at(&self, _: f64) -> f64 {
        0.0
    }

    fn length_m(&self) -> Option<f64> {
        None
    }

    fn wraps(&self) -> bool {
        false
    }
}

struct EndlessGentleCurve;

impl PathSample for EndlessGentleCurve {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        let t = distance_m * 0.01;
        [(t.cos() * 200.0) as f32, 0.0, (t.sin() * 200.0) as f32]
    }

    fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
        let t = distance_m * 0.01;
        [(-t.sin() * 2.0) as f32, 0.0, (t.cos() * 2.0) as f32]
    }

    fn elevation_at(&self, _: f64) -> f64 {
        0.0
    }

    fn grade_pct_at(&self, _: f64) -> f64 {
        0.0
    }

    fn length_m(&self) -> Option<f64> {
        None
    }

    fn wraps(&self) -> bool {
        false
    }
}

#[test]
fn endless_window_contains_rider_mark() {
    let path = EndlessAlongX;
    let rider = 2_000.0;
    let map = MiniMap::build_window(&path, RECT, rider);
    assert!(map.line.len() >= 2);
    assert!(!map.wraps);
    assert!(map.windowed);
    let mark = map
        .project(&path, rider)
        .expect("rider should project inside the window");
    assert!(
        nearest_line_distance(&map, mark.at) < 1.5,
        "rider mark should sit on the polyline"
    );
    assert!(
        px_dist(mark.at, well_center(RECT)) < 2.0,
        "rider mark should sit near the well centre"
    );
    assert!(map.finish_mark(&path).is_none());
    assert!(map.start_mark(&path).is_none());

    let map_at_start = MiniMap::build_window(&path, RECT, 100.0);
    assert!(map_at_start.start_mark(&path).is_some());
}

#[test]
fn endless_needs_rebuild_when_rider_leaves_centre() {
    let path = EndlessAlongX;
    let rider = 5_000.0;
    let map = MiniMap::build_window(&path, RECT, rider);
    assert!(!map.needs_rebuild(rider));
    let from_m = map.samples.first().unwrap().distance_m;
    let to_m = map.samples.last().unwrap().distance_m;
    assert!((from_m - (rider - WINDOW_BEHIND_M)).abs() < 1.0);
    assert!((to_m - (rider + WINDOW_AHEAD_M)).abs() < 1.0);

    assert!(!map.needs_rebuild(rider + WINDOW_REBUILD_CENTER_M - 0.5));
    assert!(
        map.needs_rebuild(rider + WINDOW_REBUILD_CENTER_M + 0.5),
        "moved past rebuild centre tolerance"
    );
}

#[test]
fn endless_gentle_curve_projects_on_window() {
    let path = EndlessGentleCurve;
    let rider = 3_000.0;
    let map = MiniMap::build(&path, RECT, rider);
    assert!(map.windowed);
    let mark = map.project(&path, rider).expect("curve rider projects");
    assert!(nearest_line_distance(&map, mark.at) < 1.5);
    assert!(px_dist(mark.at, well_center(RECT)) < 2.0);
}

#[test]
fn build_uses_local_window_not_full_lap() {
    let path = closed_square_loop(10_000.0);
    let windowed = MiniMap::build(&path, RECT, 500.0);
    let direct = MiniMap::build_closed_or_open(&path, RECT);
    assert!(windowed.windowed);
    assert!(windowed.wraps);
    assert!(direct.line.len() > windowed.line.len());
    let span =
        windowed.samples.last().unwrap().distance_m - windowed.samples.first().unwrap().distance_m;
    assert!(
        (span - (WINDOW_BEHIND_M + WINDOW_AHEAD_M)).abs() < 32.0,
        "window span should be about 1600 m, not the full lap"
    );
}

#[test]
fn rider_mark_near_well_centre_when_window_symmetric() {
    let path = open_line_along_x(10_000.0);
    let rider = 5_000.0;
    let map = MiniMap::build(&path, RECT, rider);
    let mark = map.project(&path, rider).expect("rider projects");
    assert!(
        px_dist(mark.at, well_center(RECT)) < 2.0,
        "symmetric open window should centre the rider"
    );
}

#[test]
fn closed_loop_window_omits_far_side_of_long_loop() {
    let path = closed_square_loop(10_000.0);
    let rider = 100.0;
    let map = MiniMap::build(&path, RECT, rider);
    let far = map.project(&path, rider + 5_000.0);
    assert!(
        far.is_none(),
        "opposite side of a long loop should fall outside the local window"
    );
}

#[test]
fn open_route_near_start_still_centres_rider() {
    let path = open_line_along_x(10_000.0);
    let rider = 100.0;
    let map = MiniMap::build(&path, RECT, rider);
    let mark = map.project(&path, rider).expect("rider at start stub");
    assert!(px_dist(mark.at, well_center(RECT)) < 2.0);
    assert!(
        map.samples.first().unwrap().distance_m < 1e-3,
        "window clamps at the travel start"
    );
}

#[test]
fn finite_closed_loop_window_rebuilds_after_centre_moves() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build(&path, RECT, 50.0);
    assert!(map.windowed);
    assert!(!map.needs_rebuild(50.0));
    assert!(!map.needs_rebuild(50.0 + WINDOW_REBUILD_CENTER_M));
    assert!(map.needs_rebuild(50.0 + WINDOW_REBUILD_CENTER_M + 1.0));
}

#[test]
fn full_route_map_does_not_rebuild_for_finite_loop() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    assert!(!map.windowed);
    assert!(!map.needs_rebuild(50.0));
    assert!(!map.needs_rebuild(399.0));
}

#[test]
fn climb_start_tick_projects_onto_polyline() {
    let path = open_line_along_x(2_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let spans = [MapSegmentSpan {
        id: Some("climb-a".into()),
        kind: SegmentKind::Climb,
        start_m: 800.0,
        end_m: 1_200.0,
    }];
    let ticks = map.segment_ticks(&spans, false);
    assert_eq!(ticks.len(), 1);
    assert_eq!(ticks[0].end, MapSegmentTickEnd::Start);
    assert!((ticks[0].distance_m - 800.0).abs() < 1e-6);
    assert!(
        nearest_line_distance(&map, ticks[0].at) < 1.5,
        "climb start should sit on the polyline"
    );
}

#[test]
fn wrap_sprint_start_still_projects() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let spans = [MapSegmentSpan {
        id: Some("sprint".into()),
        kind: SegmentKind::Sprint,
        start_m: 350.0,
        end_m: 50.0,
    }];
    let ticks = map.segment_ticks(&spans, false);
    assert_eq!(ticks.len(), 1);
    let mark = map.project(&path, 350.0).expect("sprint start projects");
    assert!(px_dist(ticks[0].at, mark.at) < 1.0);
}

#[test]
fn endless_segment_tick_outside_window_is_omitted() {
    let path = EndlessAlongX;
    let rider = 5_000.0;
    let map = MiniMap::build_window(&path, RECT, rider);
    let outside = [MapSegmentSpan {
        id: None,
        kind: SegmentKind::Climb,
        start_m: 100.0,
        end_m: 300.0,
    }];
    assert!(map.segment_ticks(&outside, false).is_empty());

    let inside = [MapSegmentSpan {
        id: None,
        kind: SegmentKind::Sprint,
        start_m: rider,
        end_m: rider + 200.0,
    }];
    let ticks = map.segment_ticks(&inside, false);
    assert_eq!(ticks.len(), 1);
    assert!(
        nearest_line_distance(&map, ticks[0].at) < 1.5,
        "in-window sprint start should project"
    );
}

#[test]
fn empty_map_segment_ticks_is_empty() {
    let map = MiniMap::default();
    let spans = [MapSegmentSpan {
        id: None,
        kind: SegmentKind::Climb,
        start_m: 0.0,
        end_m: 100.0,
    }];
    assert!(map.segment_ticks(&spans, true).is_empty());
}

#[test]
fn lap_segment_span_is_skipped() {
    let path = open_line_along_x(1_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let spans = [MapSegmentSpan {
        id: Some("lap".into()),
        kind: SegmentKind::Lap,
        start_m: 0.0,
        end_m: 1_000.0,
    }];
    assert!(map.segment_ticks(&spans, true).is_empty());
}

#[test]
fn endless_empty_rect_or_negative_rider_does_not_panic() {
    let path = EndlessAlongX;
    let tiny = MapRect {
        width: 0.0,
        height: 100.0,
        ..RECT
    };
    let map = MiniMap::build_window(&path, tiny, 100.0);
    assert!(map.line.is_empty());
    let map = MiniMap::build_window(&path, RECT, -50.0);
    assert!(map.line.len() >= 2);
    assert!(map.samples.first().unwrap().distance_m < 1e-6);
}

#[test]
fn rider_dots_two_lap_distances_on_closed_square_differ() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let dots = map.rider_dots(&path, &[50.0, 200.0]);
    assert_eq!(dots.len(), 2);
    assert!(
        px_dist(dots[0].at, dots[1].at) > 5.0,
        "bots at different lap distances should land on different pixels"
    );
}

#[test]
fn rider_dots_odometer_one_lap_ahead_matches_lap_distance_on_loop() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let lap = 100.0;
    let ahead = lap + map.length_m;
    let near = map.rider_dots(&path, &[lap]);
    let wrapped = map.rider_dots(&path, &[ahead]);
    assert_eq!(near.len(), 1);
    assert_eq!(wrapped.len(), 1);
    assert!(
        px_dist(near[0].at, wrapped[0].at) < 0.5,
        "odometer one lap ahead should wrap to the same pixel"
    );
}

#[test]
fn rider_dots_endless_omits_rider_far_ahead_of_window() {
    let path = EndlessAlongX;
    let rider = 5_000.0;
    let map = MiniMap::build_window(&path, RECT, rider);
    let to_m = map.samples.last().unwrap().distance_m;
    let far_ahead = to_m + 500.0;
    let dots = map.rider_dots(&path, &[rider, far_ahead]);
    assert_eq!(dots.len(), 1);
    assert!((dots[0].distance_m - rider).abs() < 1e-6);
}

#[test]
fn heading_up_orient_puts_ahead_point_above_well_center() {
    let path = open_line_along_x(10_000.0);
    let rider = 5_000.0;
    let map = MiniMap::build(&path, RECT, rider);
    let rider_mark = map.project(&path, rider).expect("rider projects");
    assert!((rider_mark.heading_x - 1.0).abs() < 0.05);
    let ahead_m = rider + 600.0;
    let ahead_mark = map.project(&path, ahead_m).expect("ahead projects");
    let center = well_center_pt(RECT);
    assert!(
        ahead_mark.at.x > center.x + 1.0,
        "eastbound ahead should sit to the right in north-up"
    );
    let mut frame = MinimapFrame {
        line: map.line.clone(),
        split: map.split_ridden_ahead(&path, rider),
        rider: Some(rider_mark),
        start: None,
        finish: None,
        segment_ticks: Vec::new(),
        rider_dots: vec![MapRiderDot {
            at: ahead_mark.at,
            distance_m: ahead_m,
        }],
    };
    frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
    let oriented = &frame.rider_dots[0];
    assert!(
        oriented.at.y < center.y - 1.0,
        "ahead should sit above the well centre in heading-up mode"
    );
    assert!(
        (oriented.at.x - center.x).abs() < 4.0,
        "ahead should stay centred horizontally when directly ahead"
    );
    let mark = frame.rider.expect("rider mark");
    assert!((mark.heading_x).abs() < 0.02);
    assert!((mark.heading_y + 1.0).abs() < 0.02);
}

#[test]
fn heading_up_keeps_a_right_turn_on_the_right() {
    // Facing +X, the ride camera's right is +Z. A turn onto +Z is a right turn.
    let path = SegmentPath {
        length_m: 1_000.0,
        wraps: false,
        sample: Box::new(|distance_m| {
            if distance_m <= 500.0 {
                [distance_m as f32, 0.0, 0.0]
            } else {
                [500.0, 0.0, (distance_m - 500.0) as f32]
            }
        }),
        tangent: Box::new(|distance_m| {
            if distance_m <= 500.0 {
                [1.0, 0.0, 0.0]
            } else {
                [0.0, 0.0, 1.0]
            }
        }),
        grade: Box::new(|_| 0.0),
    };
    let rider = 250.0;
    let map = MiniMap::build(&path, RECT, rider);
    let rider_mark = map.project(&path, rider).expect("rider");
    let after_turn = map.project(&path, 700.0).expect("after turn");
    let mut frame = MinimapFrame {
        line: map.line.clone(),
        split: map.split_ridden_ahead(&path, rider),
        rider: Some(rider_mark),
        rider_dots: vec![MapRiderDot {
            at: after_turn.at,
            distance_m: 700.0,
        }],
        ..MinimapFrame::default()
    };
    frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
    let center = well_center_pt(RECT);
    let turned = frame.rider_dots[0].at;
    assert!(
        turned.y < center.y - 1.0,
        "road after the turn should stay ahead of the rider"
    );
    assert!(
        turned.x > center.x + 1.0,
        "a right turn should stay on the rider's right in heading-up mode"
    );
}

#[test]
fn north_up_line_unchanged_when_orient_is_not_applied() {
    let path = open_line_along_x(2_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let expected = map.line.clone();
    let frame = MinimapFrame {
        line: map.line,
        ..MinimapFrame::default()
    };
    assert_eq!(frame.line, expected);
}

#[test]
fn rider_dots_empty_input_is_empty() {
    let path = closed_square_loop(400.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    assert!(map.rider_dots(&path, &[]).is_empty());
    assert!(MiniMap::default().rider_dots(&path, &[100.0]).is_empty());
}

#[test]
fn local_window_keeps_uniform_scale_on_a_straight() {
    let path = open_line_along_x(10_000.0);
    let rider = 5_000.0;
    let map = MiniMap::build(&path, RECT, rider);
    let rider_at = map.project(&path, rider).expect("rider").at;
    assert!(px_dist(rider_at, well_center_pt(RECT)) < 2.0);
    let reaches_side = map.line.iter().any(|point| {
        (point.x - RECT.left).abs() < 5.0 || (RECT.left + RECT.width - point.x).abs() < 5.0
    });
    let reaches_vert = map.line.iter().any(|point| {
        (point.y - RECT.top).abs() < 5.0 || (RECT.top + RECT.height - point.y).abs() < 5.0
    });
    assert!(reaches_side, "long straight should reach a side edge");
    assert!(
        !reaches_vert,
        "uniform scale must not stretch a straight onto the vertical edges"
    );
    let start = map.line.first().copied().expect("start");
    let end = map.line.last().copied().expect("end");
    assert!(
        (start.y - end.y).abs() < 0.5,
        "a straight must stay straight under uniform scale"
    );
}

fn flatten_grade_runs(runs: &[MapGradeRun]) -> Vec<Pt> {
    let mut out = Vec::new();
    for run in runs {
        for (index, point) in run.points.iter().enumerate() {
            if index == 0 && out.last() == Some(point) {
                continue;
            }
            out.push(*point);
        }
    }
    out
}

fn open_line_flat_then_climb(length_m: f64, switch_m: f64) -> SegmentPath {
    SegmentPath {
        length_m,
        wraps: false,
        sample: Box::new(move |distance_m| {
            let t = (distance_m / length_m).clamp(0.0, 1.0) as f32;
            [t * 1000.0, 0.0, 0.0]
        }),
        tangent: Box::new(|_| [1.0, 0.0, 0.0]),
        grade: Box::new(
            move |distance_m| {
                if distance_m < switch_m { 0.0 } else { 5.0 }
            },
        ),
    }
}

#[test]
fn ahead_grade_runs_split_on_grade_change() {
    let path = open_line_flat_then_climb(2_000.0, 1_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let rider = 400.0;
    let split = map.split_ridden_ahead(&path, rider);
    let ramps: Vec<u8> = split.ahead_grade_runs.iter().map(|run| run.ramp).collect();
    assert!(
        ramps.len() >= 2,
        "flat then climb ahead should yield at least two grade runs, got {ramps:?}"
    );
    assert!(ramps.iter().any(|r| *r != ramps[0]));
}

#[test]
fn flat_ahead_grade_runs_use_ramp_zero() {
    let path = open_line_along_x(2_000.0);
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let split = map.split_ridden_ahead(&path, 500.0);
    assert!(!split.ahead_grade_runs.is_empty());
    assert!(
        split.ahead_grade_runs.iter().all(|run| run.ramp == 0),
        "flat road ahead should stay on ramp 0"
    );
}

#[test]
fn downhill_below_minus_one_percent_uses_ramp_one() {
    let path = SegmentPath {
        length_m: 1_000.0,
        wraps: false,
        sample: Box::new(|distance_m| {
            let t = (distance_m / 1_000.0).clamp(0.0, 1.0) as f32;
            [t * 500.0, 0.0, 0.0]
        }),
        tangent: Box::new(|_| [1.0, 0.0, 0.0]),
        grade: Box::new(|_| -2.0),
    };
    let map = MiniMap::build_closed_or_open(&path, RECT);
    let split = map.split_ridden_ahead(&path, 0.0);
    assert!(!split.ahead_grade_runs.is_empty());
    assert!(
        split.ahead_grade_runs.iter().all(|run| run.ramp == 1),
        "downhill under -1 % should paint ramp 1"
    );
}

#[test]
fn orient_keeps_grade_runs_aligned_with_ahead() {
    let path = open_line_flat_then_climb(4_000.0, 2_000.0);
    let rider = 1_500.0;
    let map = MiniMap::build(&path, RECT, rider);
    let rider_mark = map.project(&path, rider).expect("rider");
    let split_before = map.split_ridden_ahead(&path, rider);
    let mut frame = MinimapFrame {
        line: map.line.clone(),
        split: split_before.clone(),
        rider: Some(rider_mark),
        ..MinimapFrame::default()
    };
    frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
    let flattened = flatten_grade_runs(&frame.split.ahead_grade_runs);
    assert_eq!(
        flattened.len(),
        frame.split.ahead.len(),
        "grade runs should cover every ahead vertex"
    );
    for (left, right) in flattened.iter().zip(&frame.split.ahead) {
        assert!(
            px_dist(*left, *right) < 0.01,
            "grade-run point should match the ahead polyline after transform"
        );
    }
    assert_eq!(flattened.first(), frame.split.ahead.first());
    assert_eq!(flattened.last(), frame.split.ahead.last());
}
