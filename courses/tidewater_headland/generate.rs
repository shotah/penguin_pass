//! Generate `godot/routes/tidewater_headland/route.json`.
//!
//! An 11.4 km coastal lollipop: harbour quay, tidewater strand rollers, one
//! headland climb to a lighthouse crest, and a cliff descent back to the
//! finish. The horizontal PLAN, elevation knots, zones, pins, crossing,
//! rivers, cliffs, named segments, and pack metadata are copied from
//! `docs/courses/tidewater-headland.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 11_407.235;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;
const WATER_TABLE_Y: f64 = -3.60;
const HORIZON_BEARING_RAD: f64 = -0.113;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Tidewater Headland planning doc. Arc angles are
/// degrees; positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(400.000),
    Step::Arc(260.0, 32.0),
    Step::Line(151.200),
    Step::Arc(195.0, -34.0),
    Step::Line(141.120),
    Step::Arc(182.0, 34.0),
    Step::Line(127.008),
    Step::Arc(188.0, 30.0),
    Step::Line(134.400),
    Step::Arc(198.0, -30.0),
    Step::Line(120.960),
    Step::Arc(215.0, -38.0),
    Step::Line(149.520),
    Step::Arc(196.0, 38.0),
    Step::Line(134.568),
    Step::Arc(180.0, 28.0),
    Step::Line(129.360),
    Step::Arc(202.0, -28.0),
    Step::Line(116.424),
    Step::Arc(220.0, -34.0),
    Step::Line(142.800),
    Step::Arc(188.0, 34.0),
    Step::Line(128.520),
    Step::Arc(190.0, 26.0),
    Step::Line(126.000),
    Step::Arc(206.0, -26.0),
    Step::Line(113.400),
    Step::Arc(230.0, -28.0),
    Step::Line(117.600),
    Step::Arc(210.0, -40.0),
    Step::Line(100.800),
    Step::Arc(188.0, -38.0),
    Step::Line(94.080),
    Step::Arc(160.0, -24.0),
    Step::Arc(78.0, -48.0),
    Step::Arc(160.0, -24.0),
    Step::Line(102.480),
    Step::Arc(185.0, 20.0),
    Step::Line(92.400),
    Step::Arc(180.0, 30.0),
    Step::Arc(198.0, 30.0),
    Step::Line(184.800),
    Step::Arc(190.0, -22.0),
    Step::Line(126.000),
    Step::Arc(175.0, 22.0),
    Step::Line(117.600),
    Step::Arc(200.0, 18.0),
    Step::Line(122.640),
    Step::Arc(180.0, -18.0),
    Step::Line(401.520),
    Step::Arc(200.0, -36.0),
    Step::Line(99.120),
    Step::Arc(175.0, 14.0),
    Step::Line(94.080),
    Step::Arc(215.0, -44.0),
    Step::Line(105.840),
    Step::Arc(200.0, -24.0),
    Step::Line(114.240),
    Step::Arc(200.0, -30.0),
    Step::Line(139.440),
    Step::Arc(186.0, 30.0),
    Step::Line(125.496),
    Step::Arc(184.0, 28.0),
    Step::Line(132.720),
    Step::Arc(196.0, -28.0),
    Step::Line(119.448),
    Step::Arc(218.0, -36.0),
    Step::Line(147.840),
    Step::Arc(200.0, 36.0),
    Step::Line(133.056),
    Step::Arc(178.0, 26.0),
    Step::Line(127.680),
    Step::Arc(194.0, -26.0),
    Step::Line(114.912),
    Step::Arc(208.0, -32.0),
    Step::Line(142.800),
    Step::Arc(188.0, 32.0),
    Step::Line(128.520),
    Step::Arc(186.0, 24.0),
    Step::Line(124.320),
    Step::Arc(198.0, -24.0),
    Step::Line(219.408),
    Step::Arc(208.0, -46.0),
    Step::Line(112.560),
    Step::Arc(182.0, 16.0),
    Step::Line(102.480),
    Step::Arc(218.0, -48.0),
    Step::Line(176.700),
    Step::Arc(200.0, -102.0),
    Step::Line(439.075),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (200.0, 0.00),
    (400.0, 0.00),
    (700.0, 1.40),
    (1_100.0, 4.60),
    (1_280.0, 13.60),
    (1_480.0, 23.80),
    (1_680.0, 15.40),
    (1_900.0, 13.40),
    (2_100.0, 23.20),
    (2_300.0, 32.00),
    (2_520.0, 19.80),
    (2_760.0, 17.20),
    (2_980.0, 28.00),
    (3_180.0, 36.80),
    (3_400.0, 23.40),
    (3_620.0, 20.40),
    (3_800.0, 25.20),
    (4_000.0, 30.40),
    (4_180.0, 35.60),
    (4_280.0, 39.20),
    (4_460.0, 46.00),
    (4_680.0, 60.60),
    (4_920.0, 77.00),
    (5_160.0, 93.20),
    (5_400.0, 107.00),
    (5_640.0, 117.20),
    (5_880.0, 123.80),
    (6_040.0, 126.40),
    (6_120.0, 127.40),
    (6_280.0, 126.10),
    (6_400.0, 124.80),
    (6_560.0, 116.40),
    (6_760.0, 102.80),
    (6_960.0, 89.20),
    (7_160.0, 75.60),
    (7_360.0, 63.20),
    (7_560.0, 52.00),
    (7_780.0, 41.20),
    (8_000.0, 32.40),
    (8_220.0, 39.00),
    (8_440.0, 30.60),
    (8_680.0, 22.60),
    (8_960.0, 15.80),
    (9_280.0, 10.30),
    (9_600.0, 6.50),
    (9_920.0, 3.90),
    (10_240.0, 2.20),
    (10_560.0, 1.10),
    (10_840.0, 0.44),
    (11_080.0, 0.12),
    (11_240.0, 0.00),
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

struct ZoneSpec {
    id: &'static str,
    start_h: f64,
    end_h: f64,
    enclosure: &'static str,
    cut_side: &'static str,
    scatter_density: f64,
    crowds: &'static str,
    furniture: &'static str,
}

struct CourseParts<'a> {
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    cliffs: &'a [Value],
    crossings: &'a [Value],
    rivers: &'a [Value],
    branch_roads: &'a [Value],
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

fn zone_json(spec: &ZoneSpec, start_m: f64, end_m: f64) -> Value {
    json!({
        "id": spec.id,
        "start_m": round_1(start_m),
        "end_m": round_1(end_m),
        "enclosure": spec.enclosure,
        "cut_side": spec.cut_side,
        "scatter_density": spec.scatter_density,
        "crowds": spec.crowds,
        "furniture": spec.furniture,
    })
}

fn build_zones(course: &Course) -> Vec<Value> {
    let specs = [
        ZoneSpec {
            id: "harbour_launch",
            start_h: 0.0,
            end_h: 220.0,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "high",
            furniture: "quay-wall",
        },
        ZoneSpec {
            id: "harbour_launch_lane",
            start_h: 220.0,
            end_h: 420.0,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "high",
            furniture: "none",
        },
        ZoneSpec {
            id: "north_quay",
            start_h: 420.0,
            end_h: 1_100.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.85,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "north_strand",
            start_h: 1_100.0,
            end_h: 3_200.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 1.00,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "north_dune",
            start_h: 3_200.0,
            end_h: 3_797.4,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.90,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "headland_neck",
            start_h: 3_797.4,
            end_h: 4_263.6,
            enclosure: "canyon-cut",
            cut_side: "both",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "headland_climb",
            start_h: 4_263.6,
            end_h: 5_730.9,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.65,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_saddle",
            start_h: 5_730.9,
            end_h: 6_080.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.40,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_overlook",
            start_h: 6_080.0,
            end_h: 6_290.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.40,
            crowds: "normal",
            furniture: "parapet",
        },
        ZoneSpec {
            id: "crest_release",
            start_h: 6_290.0,
            end_h: 6_360.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.40,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "cliff_descent",
            start_h: 6_360.0,
            end_h: 6_963.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "south_strand",
            start_h: 6_963.0,
            end_h: 9_200.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 1.00,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "south_harbour_wall",
            start_h: 9_200.0,
            end_h: 9_819.9,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.80,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "harbour_return_quay",
            start_h: 9_819.9,
            end_h: 10_069.9,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "high",
            furniture: "quay-wall",
        },
        ZoneSpec {
            id: "harbour_finish",
            start_h: 10_069.9,
            end_h: PLAN_LENGTH_M,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.50,
            crowds: "high",
            furniture: "none",
        },
    ];
    let mut zones: Vec<Value> = specs
        .iter()
        .map(|spec| zone_json(spec, map_h(course, spec.start_h), map_h(course, spec.end_h)))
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
        // Breakwater sea-stack cluster off the launch quay; keeps ONE iconic lighthouse on the crest.
        ("headland_rocks", 40.0, "left", 36.0, 16.0),
        ("harbour_front", 90.0, "right", 16.0, 28.0),
        ("bunting", 160.0, "span", 0.0, 8.0),
        ("bridge", 210.0, "span", 0.0, 10.0),
        ("sign", 520.0, "left", 12.0, 4.0),
        ("beach_huts", 1_680.0, "left", 22.0, 18.0),
        ("headland_rocks", 2_080.0, "left", 24.0, 16.0),
        ("headland_rocks", 2_480.0, "left", 26.0, 16.0),
        ("sign", 2_880.0, "right", 12.0, 4.0),
        ("beach_huts", 3_320.0, "left", 20.0, 16.0),
        ("headland_rocks", 4_480.0, "left", 24.0, 18.0),
        ("sign", 4_740.0, "right", 12.0, 4.0),
        ("headland_rocks", 5_000.0, "left", 24.0, 18.0),
        ("sign", 5_260.0, "right", 12.0, 4.0),
        ("headland_rocks", 5_520.0, "left", 24.0, 16.0),
        ("lighthouse", 6_180.0, "left", 28.0, 22.0),
        ("sign", 6_200.0, "right", 12.0, 4.0),
        ("headland_rocks", 6_720.0, "left", 22.0, 16.0),
        ("headland_rocks", 7_800.0, "left", 24.0, 16.0),
        ("beach_huts", 8_600.0, "left", 22.0, 16.0),
        ("harbour_front", 10_480.0, "right", 16.0, 26.0),
        ("sign", 11_040.0, "right", 12.0, 4.0),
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
            "id": "harbour_quay_sprint",
            "name": "Harbour Quay Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 380.0)),
        }),
        json!({
            "id": "headland_climb",
            "name": "Headland Climb",
            "kind": "climb",
            "start_m": round_1(map_h(course, 4_280.0)),
            "end_m": round_1(map_h(course, 6_120.0)),
            "category": "Cat 3",
        }),
        json!({
            "id": "south_strand_dash",
            "name": "South Strand Dash",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 8_440.0)),
            "end_m": round_1(map_h(course, 8_960.0)),
        }),
    ]
}

fn build_cliffs(course: &Course) -> Vec<Value> {
    let specs: &[(&str, f64, f64, f64, f64, f64)] = &[
        ("left", 4_280.0, 920.0, 7.2, 10.5, 18.0),
        ("left", 6_360.0, 580.0, 7.2, 10.0, 16.0),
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

fn build_crossings(course: &Course) -> Vec<Value> {
    // Harbour creek on the launch straight (PLAN step 1).
    let harbour_start = round_1(map_h(course, 203.0));
    // `dune_runnel` wet interval is ~6285–6291 m travel on the crest-release straight
    // (PLAN step 52). Travel and plan horizontal diverge slightly after the climb;
    // anchor the deck on travel so `river-span` coverage holds on the baked lap.
    const RUNNEL_DECK_START_TRAVEL_M: f64 = 6284.0;
    let runnel_start = round_1(RUNNEL_DECK_START_TRAVEL_M);
    vec![
        json!({
            "start_m": harbour_start,
            "length_m": 14.0,
            "drop_m": 2.4,
            "style": "stone-arch",
            "surface": "wooden-boards",
        }),
        json!({
            "start_m": runnel_start,
            "length_m": 14.0,
            "drop_m": 2.0,
            "style": "stone-arch",
            "surface": "wooden-boards",
        }),
    ]
}

fn river_point(x: f64, z: f64, water_y: f64) -> Value {
    json!({
        "x": x,
        "z": z,
        "water_y": water_y,
    })
}

fn build_rivers() -> Vec<Value> {
    vec![
        json!({
            "id": "harbour_creek",
            "width_m": 7.5,
            "depth_m": 1.6,
            "points": [
                river_point(208.0, -520.0, -0.80),
                river_point(209.0, -360.0, -1.20),
                river_point(210.0, -180.0, -1.70),
                river_point(210.0, -40.0, -2.20),
                river_point(210.0, 0.0, -2.40),
                river_point(214.0, 180.0, -2.70),
                river_point(222.0, 420.0, -3.05),
                river_point(230.0, 720.0, -3.35),
                river_point(236.0, 1_080.0, -3.60),
            ],
        }),
        json!({
            "id": "dune_runnel",
            "width_m": 5.5,
            "depth_m": 1.2,
            "points": [
                river_point(2_980.0, -180.0, 42.00),
                river_point(3_020.0, -360.0, 28.00),
                river_point(3_060.0, -560.0, 16.00),
                river_point(3_100.0, -760.0, 6.00),
                river_point(3_130.0, -940.0, -1.20),
                river_point(3_150.0, -1_120.0, -2.80),
                river_point(3_165.0, -1_340.0, -3.60),
            ],
        }),
    ]
}

fn build_branch_roads(course: &Course) -> Vec<Value> {
    // Inland quay spur set past the 90 m harbour_front warehouse yard so
    // branch-road clearance never clips pp_harbour_warehouse, well short of the 210 m creek.
    vec![json!({
        "at_m": round_1(map_h(course, 138.0)),
        "side": "right",
        "angle_deg": 90.0,
        "length_m": 42.0,
        "width_m": 3.6,
        "surface": "smooth",
        "grade_pct": 0.0,
        "closed_gate": false,
        "label": "Harbour Slip",
    })]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Tidewater Headland",
        "description": "An 11.4 km coastal lollipop: harbour quay, tidewater strand rollers, one headland climb to a lighthouse crest, and a cliff descent back to the finish.",
        "closed": true,
        "kind": "road",
        "theme": "coast",
        "mood": "cruising",
        "bots": true,
        "arcade": true,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "water_table_y": WATER_TABLE_Y,
        "catalog": {"builtin": true, "order": 16},
        "records_key": "route:tidewater_headland",
        "badge_id": "tidewater_headland",
        "layout_seed": 7,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": parts.zones,
        "landmarks": parts.landmarks,
        "named_segments": parts.named_segments,
        "cliffs": parts.cliffs,
        "crossings": parts.crossings,
        "rivers": parts.rivers,
        "branch_roads": parts.branch_roads,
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
        crossings: &[],
        rivers: &[],
        branch_roads: &[],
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
    let crossings = build_crossings(&baked_preview);
    let rivers = build_rivers();
    let branch_roads = build_branch_roads(&baked_preview);
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        cliffs: &cliffs,
        crossings: &crossings,
        rivers: &rivers,
        branch_roads: &branch_roads,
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
    let dest = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../godot/routes/tidewater_headland/route.json");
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
