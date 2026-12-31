//! Generate `godot/routes/crater_bore/route.json`.
//!
//! A 14.5 km through-cone ride: outer ash slope, west bore into the crater,
//! inner bench beside the lake, east bore, and a far-flank descent. The
//! horizontal PLAN, elevation knots, zones, pins, galleries, rivers, cliffs,
//! named segments, and pack metadata are copied from
//! `docs/courses/crater-bore.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 14_547.121;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = std::f64::consts::FRAC_PI_2;
const WATER_TABLE_Y: f64 = -4.80;
const HORIZON_BEARING_RAD: f64 = 1.687;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Crater Bore planning doc. Arc angles are degrees;
/// positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(380.000),
    Step::Arc(280.0, -16.0),
    Step::Line(154.000),
    Step::Arc(280.0, 16.0),
    Step::Line(142.000),
    Step::Arc(260.0, 22.0),
    Step::Line(130.000),
    Step::Arc(260.0, -22.0),
    Step::Line(124.000),
    Step::Arc(240.0, -28.0),
    Step::Line(118.000),
    Step::Arc(240.0, 28.0),
    Step::Line(112.000),
    Step::Arc(180.0, 20.0),
    Step::Arc(100.0, 50.0),
    Step::Arc(180.0, 20.0),
    Step::Line(168.000),
    Step::Arc(230.0, -16.0),
    Step::Line(132.000),
    Step::Arc(230.0, 16.0),
    Step::Line(148.000),
    Step::Arc(210.0, -18.0),
    Step::Line(120.000),
    Step::Arc(210.0, 18.0),
    Step::Line(156.000),
    Step::Arc(200.0, -14.0),
    Step::Line(126.000),
    Step::Arc(200.0, 14.0),
    Step::Line(140.000),
    Step::Arc(220.0, -16.0),
    Step::Line(118.000),
    Step::Arc(220.0, 16.0),
    Step::Line(134.000),
    Step::Arc(168.0, -20.0),
    Step::Arc(92.0, -50.0),
    Step::Arc(168.0, -20.0),
    Step::Line(126.000),
    Step::Arc(200.0, -18.0),
    Step::Line(108.000),
    Step::Arc(200.0, 18.0),
    Step::Line(114.000),
    Step::Arc(190.0, -16.0),
    Step::Line(102.000),
    Step::Arc(190.0, 16.0),
    Step::Line(98.000),
    Step::Arc(210.0, -20.0),
    Step::Line(110.000),
    Step::Arc(210.0, 20.0),
    Step::Line(104.000),
    Step::Arc(168.0, -20.0),
    Step::Arc(92.0, -50.0),
    Step::Arc(168.0, -20.0),
    Step::Line(176.000),
    Step::Line(256.000),
    Step::Line(72.000),
    Step::Arc(162.0, 20.0),
    Step::Arc(90.0, 50.0),
    Step::Arc(162.0, 20.0),
    Step::Line(64.000),
    Step::Arc(190.0, -16.0),
    Step::Line(56.000),
    Step::Arc(190.0, 16.0),
    Step::Line(60.000),
    Step::Arc(180.0, -18.0),
    Step::Line(52.000),
    Step::Arc(180.0, 18.0),
    Step::Line(58.000),
    Step::Line(48.000),
    Step::Arc(162.0, -20.0),
    Step::Arc(90.0, -50.0),
    Step::Arc(162.0, -20.0),
    Step::Line(70.000),
    Step::Arc(190.0, 14.0),
    Step::Line(54.000),
    Step::Arc(190.0, -14.0),
    Step::Line(60.000),
    Step::Arc(180.0, 16.0),
    Step::Line(52.000),
    Step::Arc(180.0, -16.0),
    Step::Line(58.000),
    Step::Arc(175.0, 12.0),
    Step::Line(50.000),
    Step::Arc(175.0, -12.0),
    Step::Line(56.000),
    Step::Arc(170.0, 14.0),
    Step::Line(48.000),
    Step::Arc(170.0, -14.0),
    Step::Line(64.000),
    Step::Line(128.000),
    Step::Line(192.000),
    Step::Line(88.000),
    Step::Arc(168.0, -20.0),
    Step::Arc(92.0, -50.0),
    Step::Arc(168.0, -20.0),
    Step::Line(150.000),
    Step::Arc(210.0, 18.0),
    Step::Line(128.000),
    Step::Arc(210.0, -18.0),
    Step::Line(120.000),
    Step::Arc(200.0, 22.0),
    Step::Line(112.000),
    Step::Arc(200.0, -22.0),
    Step::Line(136.000),
    Step::Arc(190.0, 16.0),
    Step::Line(122.000),
    Step::Arc(190.0, -16.0),
    Step::Line(130.000),
    Step::Arc(200.0, 20.0),
    Step::Line(116.000),
    Step::Arc(200.0, -20.0),
    Step::Line(148.000),
    Step::Arc(210.0, 18.0),
    Step::Line(138.000),
    Step::Arc(210.0, -18.0),
    Step::Line(130.000),
    Step::Arc(190.0, 20.0),
    Step::Line(116.000),
    Step::Arc(190.0, -20.0),
    Step::Line(124.000),
    Step::Arc(200.0, 16.0),
    Step::Line(110.000),
    Step::Arc(200.0, -16.0),
    Step::Line(134.000),
    Step::Arc(180.0, 22.0),
    Step::Line(104.000),
    Step::Arc(180.0, -22.0),
    Step::Line(120.000),
    Step::Arc(210.0, 18.0),
    Step::Line(126.000),
    Step::Arc(210.0, -18.0),
    Step::Line(118.000),
    Step::Arc(190.0, 16.0),
    Step::Line(108.000),
    Step::Arc(190.0, -16.0),
    Step::Line(122.000),
    Step::Line(720.000),
    Step::Arc(168.0, -20.0),
    Step::Arc(92.0, -50.0),
    Step::Arc(168.0, -20.0),
    Step::Line(132.000),
    Step::Arc(230.0, 14.0),
    Step::Line(98.000),
    Step::Arc(230.0, -14.0),
    Step::Line(144.000),
    Step::Arc(210.0, 16.0),
    Step::Line(90.000),
    Step::Arc(210.0, -16.0),
    Step::Line(261.079),
    Step::Arc(168.0, -20.0),
    Step::Arc(92.0, -50.0),
    Step::Arc(168.0, -20.0),
    Step::Line(447.435),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (200.0, 0.00),
    (380.0, 0.00),
    (800.0, 1.68),
    (1_200.0, 4.48),
    (1_600.0, 8.08),
    (1_963.6, 11.35),
    (2_400.0, 16.15),
    (2_900.0, 23.15),
    (3_400.0, 32.15),
    (3_884.1, 40.86),
    (4_100.1, 54.68),
    (4_240.1, 59.16),
    (4_520.1, 82.12),
    (4_660.1, 86.32),
    (4_960.1, 111.52),
    (5_100.1, 116.28),
    (5_222.1, 121.16),
    (5_318.1, 124.04),
    (5_398.1, 125.32),
    (5_654.1, 129.42),
    (5_726.1, 130.50),
    (6_000.1, 132.70),
    (6_400.1, 135.10),
    (6_800.1, 137.10),
    (7_200.1, 138.70),
    (7_528.3, 139.68),
    (7_656.3, 139.42),
    (7_848.3, 135.96),
    (7_936.3, 134.64),
    (8_200.0, 123.80),
    (8_600.0, 102.40),
    (9_000.0, 79.20),
    (9_400.0, 56.40),
    (9_800.0, 35.20),
    (10_200.0, 18.80),
    (10_600.0, 8.40),
    (11_000.0, 3.20),
    (11_400.0, 1.00),
    (11_800.0, 0.30),
    (12_200.0, 0.08),
    (12_749.8, 0.00),
    (13_739.7, 0.00),
    (14_099.7, 0.00),
    (PLAN_LENGTH_M, 0.00),
];

struct Built {
    segments: Vec<Value>,
    total_h: f64,
    end_x: f64,
    end_z: f64,
    end_heading: f64,
}

struct Walker {
    x: f64,
    z: f64,
    heading: f64,
    s: f64,
}

struct CourseParts<'a> {
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    cliffs: &'a [Value],
    galleries: &'a [Value],
    rivers: &'a [Value],
    crossings: &'a [Value],
}

impl Walker {
    fn start() -> Self {
        Self {
            x: START_X,
            z: START_Z,
            heading: START_HEADING_RAD,
            s: 0.0,
        }
    }

    fn line(&mut self, length: f64) {
        self.x += length * self.heading.cos();
        self.z += length * self.heading.sin();
        self.s += length;
    }

    fn arc(&mut self, radius: f64, angle: f64) {
        let (x, z, heading) = sample_arc(
            self.x,
            self.z,
            self.heading,
            radius,
            angle,
            radius * angle.abs(),
        );
        self.x = x;
        self.z = z;
        self.heading = heading;
        self.s += radius * angle.abs();
    }
}

fn sample_arc(
    x: f64,
    z: f64,
    heading: f64,
    radius: f64,
    angle: f64,
    distance: f64,
) -> (f64, f64, f64) {
    let dir = if angle >= 0.0 { 1.0 } else { -1.0 };
    let travelled = dir * distance / radius;
    let normal = heading + dir * std::f64::consts::FRAC_PI_2;
    let cx = x + radius * normal.cos();
    let cz = z + radius * normal.sin();
    let start_from_center = heading - dir * std::f64::consts::FRAC_PI_2;
    let a = start_from_center + travelled;
    (
        cx + radius * a.cos(),
        cz + radius * a.sin(),
        heading + travelled,
    )
}

fn build_plan() -> Built {
    let mut walker = Walker::start();
    let mut segments = Vec::new();
    for &step in PLAN {
        match step {
            Step::Line(length) => {
                segments.push(json!({
                    "type": "line",
                    "length_m": length,
                }));
                walker.line(length);
            }
            Step::Arc(radius, deg) => {
                let angle = deg.to_radians();
                segments.push(json!({
                    "type": "arc",
                    "radius_m": radius,
                    "angle_rad": angle,
                }));
                walker.arc(radius, angle);
            }
        }
    }
    Built {
        segments,
        total_h: walker.s,
        end_x: walker.x,
        end_z: walker.z,
        end_heading: walker.heading,
    }
}

fn elevation_at_h(s_h: f64) -> f64 {
    let s = s_h.clamp(0.0, PLAN_LENGTH_M);
    let last = ELEVATION_KNOTS.len() - 1;
    if s <= ELEVATION_KNOTS[0].0 {
        return ELEVATION_KNOTS[0].1;
    }
    if s >= ELEVATION_KNOTS[last].0 {
        return ELEVATION_KNOTS[last].1;
    }
    let mut lo = 0;
    let mut hi = last;
    while hi - lo > 1 {
        let mid = (lo + hi) / 2;
        if ELEVATION_KNOTS[mid].0 <= s {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let (s0, y0) = ELEVATION_KNOTS[lo];
    let (s1, y1) = ELEVATION_KNOTS[hi];
    let span = (s1 - s0).max(1.0e-9);
    y0 + (y1 - y0) * ((s - s0) / span)
}

fn pose_at_h(target_h: f64) -> (f64, f64) {
    let mut walker = Walker::start();
    let mut remaining = target_h.clamp(0.0, PLAN_LENGTH_M);
    for &step in PLAN {
        match step {
            Step::Line(length) => {
                if remaining <= length {
                    return (
                        walker.x + remaining * walker.heading.cos(),
                        walker.z + remaining * walker.heading.sin(),
                    );
                }
                walker.line(length);
                remaining -= length;
            }
            Step::Arc(radius, deg) => {
                let angle = deg.to_radians();
                let length = radius * angle.abs();
                if remaining <= length {
                    let (x, z, _) =
                        sample_arc(walker.x, walker.z, walker.heading, radius, angle, remaining);
                    return (x, z);
                }
                walker.arc(radius, angle);
                remaining -= length;
            }
        }
    }
    (walker.x, walker.z)
}

fn draft_centerline() -> Vec<[f64; 3]> {
    let mut points = Vec::new();
    let mut s = 0.0;
    while s < PLAN_LENGTH_M - 1.0e-9 {
        let (x, z) = pose_at_h(s);
        points.push([x, elevation_at_h(s), z]);
        s += CENTERLINE_DRAFT_STEP_M;
    }
    points
}

fn round_1(value: f64) -> f64 {
    (value * 10.0).round() / 10.0
}

fn map_h(course: &Course, horizontal_m: f64) -> f64 {
    course
        .travel_distance_at_horizontal_m(horizontal_m)
        .clamp(0.0, course.length_m())
}

fn zone_json(
    id: &str,
    start_m: f64,
    end_m: f64,
    enclosure: &str,
    cut_side: &str,
    scatter_density: f64,
    furniture: &str,
) -> Value {
    json!({
        "id": id,
        "start_m": round_1(start_m),
        "end_m": round_1(end_m),
        "enclosure": enclosure,
        "cut_side": cut_side,
        "scatter_density": scatter_density,
        "crowds": "none",
        "furniture": furniture,
    })
}

fn build_zones(course: &Course) -> Vec<Value> {
    let specs: &[(&str, f64, f64, &str, &str, f64, &str)] = &[
        ("ash_launch", 0.0, 380.0, "open", "none", 0.45, "none"),
        ("ash_north", 380.0, 1_963.6, "open", "none", 0.55, "none"),
        (
            "west_ash",
            1_963.6,
            3_884.1,
            "open-left",
            "right",
            0.55,
            "none",
        ),
        (
            "ash_slope",
            3_884.1,
            5_222.1,
            "open-left",
            "right",
            0.50,
            "none",
        ),
        (
            "west_portal",
            5_222.1,
            5_398.1,
            "canyon-cut",
            "both",
            0.30,
            "none",
        ),
        (
            "west_bore",
            5_398.1,
            5_654.1,
            "canyon-cut",
            "both",
            0.10,
            "none",
        ),
        (
            "inner_release",
            5_654.1,
            5_917.7,
            "open-right",
            "left",
            0.40,
            "none",
        ),
        (
            "west_bench",
            5_917.7,
            6_666.6,
            "open-right",
            "left",
            0.40,
            "none",
        ),
        (
            "north_bench",
            6_666.6,
            7_400.0,
            "open-right",
            "left",
            0.35,
            "none",
        ),
        (
            "crest_overlook",
            7_400.0,
            7_620.0,
            "open-right",
            "left",
            0.30,
            "parapet",
        ),
        (
            "east_portal",
            7_620.0,
            7_656.3,
            "canyon-cut",
            "both",
            0.30,
            "none",
        ),
        (
            "east_bore",
            7_656.3,
            7_848.3,
            "canyon-cut",
            "both",
            0.10,
            "none",
        ),
        (
            "far_flank",
            7_848.3,
            12_749.8,
            "open-left",
            "right",
            0.50,
            "none",
        ),
        (
            "south_ash",
            12_749.8,
            14_099.7,
            "open",
            "none",
            0.50,
            "none",
        ),
        (
            "ash_finish",
            14_099.7,
            PLAN_LENGTH_M,
            "open",
            "none",
            0.45,
            "none",
        ),
    ];
    let mut zones: Vec<Value> = specs
        .iter()
        .map(
            |&(id, start_h, end_h, enclosure, cut_side, scatter, furniture)| {
                zone_json(
                    id,
                    map_h(course, start_h),
                    map_h(course, end_h),
                    enclosure,
                    cut_side,
                    scatter,
                    furniture,
                )
            },
        )
        .collect();
    if let Some(first) = zones.first_mut() {
        first["start_m"] = json!(0.0);
    }
    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((course.length_m() * 100.0).floor() / 100.0);
    }
    zones
}

fn landmark(
    id: &str,
    distance_m: f64,
    side: &str,
    road_m: f64,
    footprint_m: f64,
    parallel_to_road: bool,
) -> Value {
    json!({
        "id": id,
        "distance_m": round_1(distance_m),
        "side": side,
        "road_m": road_m,
        "footprint_m": footprint_m,
        "parallel_to_road": parallel_to_road,
    })
}

fn build_landmarks(course: &Course) -> Vec<Value> {
    let specs: &[(&str, f64, &str, f64, f64)] = &[
        ("cinder_cone", 160.0, "vista", 48.0, 28.0),
        ("rim_cairn", 340.0, "left", 14.0, 8.0),
        ("cinder_field", 1_050.0, "left", 22.0, 16.0),
        ("cinder_blocks", 1_750.0, "right", 18.0, 12.0),
        ("cinder_field", 2_550.0, "left", 22.0, 16.0),
        ("cinder_blocks", 3_350.0, "right", 18.0, 12.0),
        ("crater_rim", 4_180.0, "right", 22.0, 22.0),
        ("crater_rim", 4_660.0, "right", 22.0, 22.0),
        ("rim_cairn", 5_120.0, "left", 14.0, 8.0),
        ("crater_rim", 5_800.0, "left", 20.0, 22.0),
        ("crater_observatory", 6_480.0, "left", 24.0, 16.0),
        ("rim_cairn", 7_528.0, "left", 14.0, 8.0),
        ("crater_rim", 8_180.0, "right", 22.0, 22.0),
        ("cinder_blocks", 9_350.0, "right", 18.0, 12.0),
        ("cinder_field", 10_750.0, "left", 22.0, 16.0),
        ("cinder_blocks", 11_600.0, "right", 18.0, 12.0),
        ("rim_cairn", 12_350.0, "left", 14.0, 8.0),
        ("cinder_field", 13_450.0, "right", 22.0, 16.0),
        ("cinder_cone", 14_220.0, "vista", 48.0, 28.0),
        ("sign", 14_360.0, "left", 12.0, 4.0),
    ];
    specs
        .iter()
        .map(|&(id, distance_h, side, road_m, footprint_m)| {
            landmark(
                id,
                map_h(course, distance_h),
                side,
                road_m,
                footprint_m,
                false,
            )
        })
        .collect()
}

fn build_named_segments(course: &Course) -> Vec<Value> {
    vec![
        json!({
            "id": "ash_plain_sprint",
            "name": "Ash Plain Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 340.0)),
        }),
        json!({
            "id": "ash_slope_climb",
            "name": "Ash Slope",
            "kind": "climb",
            "start_m": round_1(map_h(course, 2_900.0)),
            "end_m": round_1(map_h(course, 7_528.3)),
            "category": "Cat 3",
        }),
        json!({
            "id": "ash_return_sprint",
            "name": "Ash Return Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 14_100.0)),
            "end_m": round_1(map_h(course, 14_480.0)),
        }),
    ]
}

fn build_cliffs(course: &Course) -> Vec<Value> {
    let specs: &[(&str, f64, f64, f64, f64, f64)] = &[
        ("right", 3_884.1, 1_338.0, 7.2, 10.5, 22.0),
        ("left", 5_917.7, 1_482.3, 7.2, 10.2, 26.0),
        // Start 44 m past the East Bore exit (7 848.3 m) so the 36 m along-road
        // cliff taper clears the exit portal wing-walls.
        ("right", 7_892.0, 2_356.0, 7.2, 10.0, 20.0),
    ];
    specs
        .iter()
        .map(
            |&(side, start_h, length_h, toe_m, crest_m, crest_height_m)| {
                let start_m = map_h(course, start_h);
                let end_m = map_h(course, start_h + length_h);
                json!({
                    "start_m": round_1(start_m),
                    "length_m": round_1((end_m - start_m).max(8.0)),
                    "side": side,
                    "toe_m": toe_m,
                    "crest_m": crest_m,
                    "crest_height_m": crest_height_m,
                    "slope_limit": 20.0,
                    "fade_m": 36.0,
                })
            },
        )
        .collect()
}

fn build_galleries(course: &Course) -> Vec<Value> {
    let specs: &[(f64, f64)] = &[(5_398.092, 256.000), (7_656.344, 192.000)];
    specs
        .iter()
        .map(|&(start_h, length_h)| {
            let start_m = map_h(course, start_h);
            let end_m = map_h(course, start_h + length_h);
            json!({
                "start_m": round_1(start_m),
                "length_m": round_1((end_m - start_m).max(8.0)),
                "kind": "rock-tunnel",
                "open_side": "right",
            })
        })
        .collect()
}

fn river_point(x: f64, z: f64, water_y: f64) -> Value {
    json!({
        "x": x,
        "z": z,
        "water_y": water_y,
    })
}

/// Stone-arch decks over `crater_outlet` on the west ash climb and over
/// `crater_inlet` on the inner-west bench straight. `start_m` is ride distance
/// on the baked lap; lengths tile native `11.6 m` / `5.8 m` spans at scale
/// `1.0`.
fn build_crossings(course: &Course) -> Vec<Value> {
    let _ = course;
    vec![
        json!({
            "start_m": 3224.5,
            "length_m": 11.6,
            "drop_m": 3.2,
            "style": "stone-arch",
            "surface": "smooth",
        }),
        json!({
            "start_m": 7002.5,
            "length_m": 11.6,
            "drop_m": 3.2,
            "style": "stone-arch",
            "surface": "smooth",
        }),
    ]
}

fn build_rivers() -> Vec<Value> {
    vec![
        json!({
            "id": "crater_inlet",
            "width_m": 6.0,
            "depth_m": 1.4,
            "points": [
                river_point(-440.0, 4_520.0, 48.00),
                river_point(-440.0, 4_380.0, 28.00),
                river_point(-440.0, 4_240.0, 12.00),
                river_point(-440.0, 4_140.0, 2.00),
                river_point(-440.0, 4_080.0, -4.80),
            ],
        }),
        json!({
            "id": "crater_outlet",
            "width_m": 7.0,
            "depth_m": 1.6,
            "points": [
                river_point(-450.0, 3_620.0, -4.80),
                river_point(-620.0, 3_280.0, -5.20),
                river_point(-860.0, 2_840.0, -5.70),
                river_point(-1_140.0, 2_280.0, -6.20),
                river_point(-1_480.0, 1_620.0, -6.70),
                river_point(-1_860.0, 860.0, -7.20),
                river_point(-2_280.0, 40.0, -7.70),
            ],
        }),
    ]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Crater Bore",
        "description": "A 14.5 km through-cone ride: outer ash slope, west bore into the crater, inner bench beside the lake, east bore, and a far-flank descent.",
        "closed": true,
        "kind": "road",
        "theme": "volcanic",
        "mood": "cruising",
        "bots": false,
        "arcade": false,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "water_table_y": WATER_TABLE_Y,
        "catalog": {"builtin": true, "order": 23},
        "records_key": "route:crater_bore",
        "badge_id": "crater_bore",
        "layout_seed": 61,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": parts.zones,
        "landmarks": parts.landmarks,
        "named_segments": parts.named_segments,
        "cliffs": parts.cliffs,
        "galleries": parts.galleries,
        "rivers": parts.rivers,
        "crossings": parts.crossings,
    })
}

fn lap_report(course: &Course) {
    let mut ride = Ride::new(course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };
    let lap = course.length_m();
    let mut guard = 0;
    while ride.telemetry().distance_m < lap {
        ride.step(0.05, &sample);
        guard += 1;
        if guard > 400_000 {
            break;
        }
    }
    let frame = ride.telemetry();
    println!(
        "lap 200 W: {:.1} s ({:.1} min), distance {:.1} m, lap {}",
        frame.elapsed_s,
        frame.elapsed_s / 60.0,
        frame.distance_m,
        frame.lap
    );
}

fn print_findings(report: &pp_course::CourseLintReport) {
    for finding in &report.findings {
        println!(
            "  {} {} @ {:?}: {}",
            finding.severity.tag(),
            finding.rule,
            finding.distance_m,
            finding.message
        );
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let built = build_plan();
    let gap = (built.end_x - START_X).hypot(built.end_z - START_Z);
    let heading_err = (built.end_heading - START_HEADING_RAD)
        .rem_euclid(std::f64::consts::TAU)
        .min((START_HEADING_RAD - built.end_heading).rem_euclid(std::f64::consts::TAU));
    println!(
        "PLAN length {:.3} m, close gap {:.6} m, heading err {:.6} rad",
        built.total_h, gap, heading_err
    );
    if gap > 1.0e-3 {
        return Err(format!("PLAN does not close: gap {gap} m").into());
    }
    if heading_err > 1.0e-5 {
        return Err(format!("PLAN heading does not close: err {heading_err} rad").into());
    }
    if (built.total_h - PLAN_LENGTH_M).abs() > 0.01 {
        return Err(format!(
            "PLAN length {:.3} m, expected {PLAN_LENGTH_M} m",
            built.total_h
        )
        .into());
    }

    let draft = draft_centerline();
    let empty = CourseParts {
        zones: &[],
        landmarks: &[],
        named_segments: &[],
        cliffs: &[],
        galleries: &[],
        rivers: &[],
        crossings: &[],
    };
    let draft_json = course_json(&built, &draft, &empty);
    let draft_course = Course::from_str(&draft_json.to_string())?;
    let mut baked = draft_json;
    bake_centerline_into_route(&draft_course, &mut baked)?;
    baked.as_object_mut().unwrap().remove("grade");
    let baked_preview = Course::from_str(&route_json_text(&baked)?)?;

    let zones = build_zones(&baked_preview);
    let landmarks = build_landmarks(&baked_preview);
    let named_segments = build_named_segments(&baked_preview);
    let cliffs = build_cliffs(&baked_preview);
    let galleries = build_galleries(&baked_preview);
    let rivers = build_rivers();
    let crossings = build_crossings(&baked_preview);
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        cliffs: &cliffs,
        galleries: &galleries,
        rivers: &rivers,
        crossings: &crossings,
    };
    let value = course_json(&built, &draft, &parts);
    let course = Course::from_str(&value.to_string())?;
    let report = lint_course(&course);
    println!("{}", report.format_summary());
    print_findings(&report);

    let mut baked = value;
    bake_centerline_into_route(&course, &mut baked)?;
    baked.as_object_mut().unwrap().remove("grade");
    let baked_text = route_json_text(&baked)?;
    let baked_course = Course::from_str(&baked_text)?;
    let baked_report = lint_course(&baked_course);
    println!("baked: {}", baked_report.format_summary());
    print_findings(&baked_report);
    if baked.get("grade").is_some() {
        return Err("baked route still stores grade".into());
    }

    lap_report(&baked_course);
    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/crater_bore/route.json");
    fs::create_dir_all(dest.parent().unwrap())?;
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, &baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("wrote {}", dest.display());
    println!(
        "lap length {:.1} m  ascent {:.1} m",
        baked_course.length_m(),
        baked_course.total_ascent_m()
    );
    Ok(())
}
