//! Generate `godot/routes/double_crossover/route.json`.
//!
//! A 17.1 km limestone gorge pretzel: mill launch, two seated climbs, a
//! river-viaduct overpass, a rock-tunnel underpass, and a far return. The
//! horizontal PLAN, elevation knots, zones, pins, crossings, gallery, river,
//! cliffs, branch road, named segments, and pack metadata are copied from
//! `docs/courses/double-crossover.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

/// Horizontal PLAN length after the millimetre close on steps 108 and 110.
/// The planning table walked to `17 101.728 m` with a `0.00169 m` gap, which
/// sits outside the `1 mm` parse close. Step 108 (`133.338 m`, eastbound) and
/// step 110 (`10.308 m`, northbound) take the leftover `dx`/`dz`.
const PLAN_LENGTH_M: f64 = 17_101.728_701;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;
const HORIZON_BEARING_RAD: f64 = 0.124;
/// Past-water deck margin (`lint_span::DECK_PAST_WATER_M`).
const DECK_PAST_WATER_M: f64 = 0.5;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Double Crossover planning doc. Arc angles are
/// degrees; positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(360.000),
    Step::Line(120.000),
    Step::Arc(250.0, 18.0),
    Step::Line(130.000),
    Step::Arc(250.0, -18.0),
    Step::Line(90.000),
    Step::Line(110.000),
    Step::Arc(240.0, -16.0),
    Step::Line(124.000),
    Step::Arc(240.0, 16.0),
    Step::Line(80.000),
    Step::Arc(230.0, 90.0),
    Step::Arc(240.0, -20.0),
    Step::Line(426.514),
    Step::Arc(240.0, 20.0),
    Step::Line(110.000),
    Step::Arc(230.0, -14.0),
    Step::Line(118.000),
    Step::Arc(230.0, 14.0),
    Step::Line(217.387),
    Step::Arc(220.0, 90.0),
    Step::Line(436.684),
    Step::Line(360.000),
    Step::Line(110.000),
    Step::Arc(240.0, 14.0),
    Step::Line(120.000),
    Step::Arc(240.0, -14.0),
    Step::Line(70.000),
    Step::Line(100.000),
    Step::Arc(230.0, -16.0),
    Step::Line(116.000),
    Step::Arc(230.0, 16.0),
    Step::Line(169.142),
    Step::Arc(220.0, 90.0),
    Step::Line(100.000),
    Step::Arc(230.0, -12.0),
    Step::Line(110.000),
    Step::Arc(230.0, 12.0),
    Step::Line(50.000),
    Step::Line(113.269),
    Step::Line(360.000),
    Step::Line(90.000),
    Step::Arc(210.0, -90.0),
    Step::Line(337.076),
    Step::Arc(210.0, -90.0),
    Step::Line(60.000),
    Step::Arc(210.0, -90.0),
    Step::Line(780.000),
    Step::Line(100.000),
    Step::Arc(250.0, 12.0),
    Step::Line(110.000),
    Step::Arc(250.0, -12.0),
    Step::Line(70.000),
    Step::Line(96.000),
    Step::Arc(240.0, -14.0),
    Step::Line(108.000),
    Step::Arc(240.0, 14.0),
    Step::Line(201.533),
    Step::Arc(220.0, 90.0),
    Step::Line(846.588),
    Step::Arc(220.0, 90.0),
    Step::Line(120.000),
    Step::Arc(250.0, -14.0),
    Step::Line(130.000),
    Step::Arc(250.0, 14.0),
    Step::Line(80.000),
    Step::Line(110.000),
    Step::Arc(240.0, 16.0),
    Step::Line(124.000),
    Step::Arc(240.0, -16.0),
    Step::Line(70.000),
    Step::Line(100.000),
    Step::Arc(230.0, -12.0),
    Step::Line(114.000),
    Step::Arc(230.0, 12.0),
    Step::Line(794.249),
    Step::Arc(220.0, 90.0),
    Step::Line(110.000),
    Step::Arc(240.0, 14.0),
    Step::Line(120.000),
    Step::Arc(240.0, -14.0),
    Step::Line(80.000),
    Step::Line(100.000),
    Step::Arc(230.0, -16.0),
    Step::Line(118.000),
    Step::Arc(230.0, 16.0),
    Step::Line(70.000),
    Step::Line(96.000),
    Step::Arc(250.0, 12.0),
    Step::Line(112.000),
    Step::Arc(250.0, -12.0),
    Step::Line(60.000),
    Step::Line(90.000),
    Step::Arc(220.0, -14.0),
    Step::Line(108.000),
    Step::Arc(220.0, 14.0),
    Step::Line(543.756),
    Step::Arc(220.0, 90.0),
    Step::Line(110.000),
    Step::Arc(250.0, 14.0),
    Step::Line(120.000),
    Step::Arc(250.0, -14.0),
    Step::Line(80.000),
    Step::Line(100.000),
    Step::Arc(240.0, -12.0),
    Step::Line(114.000),
    Step::Arc(240.0, 12.0),
    Step::Line(133.336_891),
    Step::Arc(220.0, 90.0),
    Step::Line(10.310_371),
    Step::Arc(220.0, -90.0),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (220.0, 0.00),
    (400.0, 0.00),
    (700.0, 1.20),
    (1_100.0, 4.40),
    (1_400.0, 8.10),
    (1_700.0, 16.40),
    (2_000.0, 27.60),
    (2_300.0, 38.40),
    (2_600.0, 46.60),
    (2_900.0, 51.50),
    (3_164.0, 53.60),
    (3_400.0, 54.10),
    (3_600.0, 54.35),
    (3_780.5, 54.50),
    (3_960.0, 54.70),
    (4_300.0, 61.50),
    (4_600.0, 74.80),
    (4_900.0, 91.20),
    (5_200.0, 108.60),
    (5_419.0, 118.40),
    (5_600.0, 122.10),
    (5_750.0, 123.40),
    (5_886.6, 123.13),
    (6_067.0, 121.40),
    (6_300.0, 112.80),
    (6_600.0, 98.40),
    (6_900.0, 84.10),
    (7_200.0, 70.60),
    (7_543.0, 58.20),
    (7_800.0, 50.40),
    (8_090.3, 42.59),
    (8_323.0, 38.10),
    (8_700.0, 32.40),
    (9_100.0, 27.80),
    (9_576.0, 23.40),
    (9_900.0, 21.10),
    (10_223.1, 19.40),
    (10_423.0, 18.60),
    (10_769.0, 17.20),
    (11_400.0, 14.10),
    (12_200.0, 11.40),
    (13_109.0, 8.60),
    (14_000.0, 6.20),
    (15_175.0, 3.80),
    (15_800.0, 2.40),
    (16_400.0, 1.10),
    (16_746.0, 0.40),
    (16_920.0, 0.08),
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
    galleries: &'a [Value],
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

fn map_span(course: &Course, start_h: f64, length_h: f64) -> (f64, f64) {
    let start_m = map_h(course, start_h);
    let end_m = map_h(course, start_h + length_h);
    (start_m, (end_m - start_m).max(8.0))
}

fn lap_end_m(course: &Course) -> f64 {
    (course.length_m() * 100.0).floor() / 100.0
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
            id: "mill_launch",
            start_h: 0.0,
            end_h: 400.0,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "north_bench",
            start_h: 400.0,
            end_h: 1_305.1,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.90,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "east_wall",
            start_h: 1_305.1,
            end_h: 3_163.8,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.75,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "first_shelf",
            start_h: 3_163.8,
            end_h: 3_720.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "viaduct_overlook",
            start_h: 3_720.0,
            end_h: 3_940.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.40,
            crowds: "low",
            furniture: "parapet",
        },
        ZoneSpec {
            id: "west_shelf",
            start_h: 3_940.0,
            end_h: 4_891.4,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "spur_climb",
            start_h: 4_891.4,
            end_h: 5_421.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_balcony",
            start_h: 5_421.0,
            end_h: 5_640.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.40,
            crowds: "low",
            furniture: "parapet",
        },
        ZoneSpec {
            id: "crest_release",
            start_h: 5_640.0,
            end_h: 6_067.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.45,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "west_lobe",
            start_h: 6_067.0,
            end_h: 7_543.3,
            enclosure: "canyon-cut",
            cut_side: "both",
            scatter_density: 0.50,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "tunnel_gallery",
            start_h: 7_543.3,
            end_h: 8_323.3,
            enclosure: "canyon-cut",
            cut_side: "both",
            scatter_density: 0.30,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "valley_floor",
            start_h: 8_323.3,
            end_h: 9_576.4,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.85,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "underpass",
            start_h: 9_576.4,
            end_h: 10_423.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "far_north_bench",
            start_h: 10_423.0,
            end_h: 11_760.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.85,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "far_north_rim",
            start_h: 11_760.0,
            end_h: 13_108.9,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.72,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "far_west",
            start_h: 13_108.9,
            end_h: 14_325.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.75,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "west_meadow_drop",
            start_h: 14_325.0,
            end_h: 15_174.7,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.78,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "south_return",
            start_h: 15_174.7,
            end_h: 16_050.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.82,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "mill_approach",
            start_h: 16_050.0,
            end_h: 16_746.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "mill_finish",
            start_h: 16_746.0,
            end_h: PLAN_LENGTH_M,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.50,
            crowds: "normal",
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
        last["end_m"] = json!(lap_end_m(course));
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
        // Vista `road_m` 48 m matches other weenie pins. The plan's `0.0`
        // seats a vista site on the centreline and fails `road-model`.
        ("gorge_pinnacle", 40.0, "vista", 48.0, 16.0),
        ("gorge_mill", 90.0, "right", 20.0, 22.0),
        ("bunting", 160.0, "span", 0.0, 8.0),
        ("sign", 520.0, "left", 12.0, 4.0),
        ("gorge_oak", 1_180.0, "left", 16.0, 12.0),
        // East Wall Climb: anchor outcrops on the uphill right cut so the
        // downhill left valley vista stays open, paced every ~400 m (~72 s at 200 W).
        ("gorge_oak", 1_680.0, "right", 18.0, 12.0),
        ("sign", 2_080.0, "right", 12.0, 4.0),
        ("gorge_spur", 2_480.0, "right", 22.0, 16.0),
        ("gorge_pinnacle", 2_880.0, "vista", 48.0, 16.0),
        ("sign", 3_220.0, "right", 12.0, 4.0),
        // Crossing 1 viaduct is built by `crossings[]`; do not pin a duplicate
        // `gorge_viaduct` landmark on top of the deck or beside the underpass.
        ("gorge_pinnacle", 4_220.0, "vista", 48.0, 16.0),
        ("gorge_oak", 4_560.0, "left", 18.0, 12.0),
        ("gorge_spur", 5_200.0, "left", 24.0, 16.0),
        ("sign", 5_750.0, "right", 12.0, 4.0),
        ("gorge_spur", 6_400.0, "right", 22.0, 16.0),
        ("gorge_oak", 7_000.0, "left", 16.0, 12.0),
        // Tunnel milestone sits on the portal approach. At `8 090 m` the
        // left verge of the eastbound lower road lies under the southbound
        // high deck.
        ("sign", 8_020.0, "left", 12.0, 4.0),
        ("gorge_oak", 8_950.0, "right", 16.0, 12.0),
        ("sign", 10_050.0, "left", 12.0, 4.0),
        ("gorge_oak", 11_080.0, "right", 18.0, 12.0),
        ("gorge_spur", 12_400.0, "right", 22.0, 16.0),
        ("gorge_oak", 13_700.0, "left", 18.0, 12.0),
        ("gorge_spur", 14_700.0, "left", 22.0, 14.0),
        ("gorge_oak", 15_650.0, "right", 18.0, 12.0),
        ("sign", 16_400.0, "left", 12.0, 4.0),
        ("gorge_mill", 16_820.0, "right", 20.0, 20.0),
        ("sign", 16_960.0, "left", 12.0, 4.0),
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
            "id": "mill_launch_sprint",
            "name": "Mill Launch Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 340.0)),
        }),
        json!({
            "id": "east_wall_climb",
            "name": "East Wall Climb",
            "kind": "climb",
            "start_m": round_1(map_h(course, 1_400.0)),
            "end_m": round_1(map_h(course, 3_164.0)),
            "category": "Cat 4",
        }),
        json!({
            "id": "spur_climb",
            "name": "Spur Climb",
            "kind": "climb",
            "start_m": round_1(map_h(course, 3_960.0)),
            "end_m": round_1(map_h(course, 5_750.0)),
            "category": "Cat 4",
        }),
        json!({
            "id": "gorge_return_sprint",
            "name": "Gorge Return Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 16_400.0)),
            "end_m": round_1(map_h(course, 16_900.0)),
        }),
    ]
}

#[allow(clippy::too_many_arguments)]
fn cliff_json(
    course: &Course,
    start_h: f64,
    length_h: f64,
    side: &str,
    toe_m: f64,
    crest_m: f64,
    crest_height_m: f64,
    fade_m: f64,
) -> Value {
    let (start_m, length_m) = map_span(course, start_h, length_h);
    json!({
        "start_m": round_1(start_m),
        "length_m": round_1(length_m),
        "side": side,
        "toe_m": toe_m,
        "crest_m": crest_m,
        "crest_height_m": crest_height_m,
        "slope_limit": 20.0,
        "fade_m": fade_m,
    })
}

fn build_cliffs(course: &Course) -> Vec<Value> {
    // Staggered, irregular limestone gorge buttresses with wooded talus coves
    // between outcrops (varying toe setback, face run, and crest height) instead
    // of unbroken extruded concrete walls.
    vec![
        // East Wall Climb (right): three stepped limestone buttresses separated by talus coves.
        cliff_json(course, 1_420.0, 390.0, "right", 7.8, 12.6, 15.0, 42.0),
        cliff_json(course, 1_890.0, 470.0, "right", 7.3, 13.4, 22.5, 48.0),
        cliff_json(course, 2_450.0, 430.0, "right", 8.6, 15.0, 17.5, 44.0),
        // Spur Climb (left): dramatic lower headwall, brief balcony saddle, upper rim crag.
        cliff_json(course, 4_905.0, 440.0, "left", 7.5, 13.8, 24.0, 50.0),
        cliff_json(course, 5_460.0, 360.0, "left", 8.4, 14.2, 17.5, 44.0),
        // West Lobe Gorge: asymmetric left/right limestone bastions with pinched narrows
        // alternating with single-sided scree alcoves.
        cliff_json(course, 6_090.0, 430.0, "left", 7.6, 13.0, 19.0, 46.0),
        cliff_json(course, 6_180.0, 320.0, "right", 8.8, 14.8, 14.5, 40.0),
        cliff_json(course, 6_610.0, 360.0, "right", 7.4, 12.8, 20.5, 46.0),
        cliff_json(course, 6_840.0, 480.0, "left", 8.2, 14.4, 16.5, 44.0),
        cliff_json(course, 7_050.0, 410.0, "right", 7.8, 13.6, 18.0, 42.0),
    ]
}

fn build_crossings(course: &Course) -> Vec<Value> {
    // `gorge_river` at x = 915.0 m crosses the north-bench weave (eastbound at z = 64.63 m,
    // wet interval ~919.9–927.9 m along the baked lap). Native `11.6 m` stone-arch centered
    // on the river leaves ~1.8 m of deck past both wet banks.
    const BENCH_WET_CENTER_H: f64 = 923.9;
    const BENCH_BRIDGE_LEN_M: f64 = 11.6;
    const BENCH_BRIDGE_DROP_M: f64 = 3.2;
    let bench_start_m =
        (map_h(course, BENCH_WET_CENTER_H) - BENCH_BRIDGE_LEN_M * 0.5).max(DECK_PAST_WATER_M);

    // Crossing 1 viaduct (`length_m = 63.8 m`, `scale_z = 1.45`):
    // `pp_viaduct` has a central stone pier at local Z = 0 and open 13.34 m arches at ±7.83 m.
    // Centering the viaduct at x = 906.5 m (`start_h = 3742.1 m`, `end_h = 3805.9 m`) places:
    // - Arch #2 (`x = 892.0..905.3 m`) cleanly over the lower valley road (`x = 900.0 m`)
    // - Central pier (`x = 905.3..907.7 m`) on dry ground between lower road and river
    // - Arch #1 (`x = 907.7..921.0 m`) cleanly over `gorge_river` (`x = 915.0 m`, width 8 m)
    // - West abutment at `x = 874.6 m` (`25.4 m` past `x = 900 m`) covering the full `< 25 m` pinch
    // `drop_m = 36.2` (`scale_y = 1.392`) grounds the pier plinths at `y = 18.4 m` into the
    // `19.4 m` valley floor while keeping `22.6 m` headroom to the arch springing line.
    let (viaduct_start_m, viaduct_length_m) = map_span(course, 3_742.1, 63.8);

    vec![
        json!({
            "start_m": round_1(bench_start_m),
            "length_m": BENCH_BRIDGE_LEN_M,
            "drop_m": BENCH_BRIDGE_DROP_M,
            "style": "stone-arch",
            "surface": "smooth",
        }),
        json!({
            "start_m": round_1(viaduct_start_m),
            "length_m": round_1(viaduct_length_m),
            "drop_m": 36.2,
            "style": "viaduct",
            "surface": "smooth",
        }),
    ]
}

fn build_galleries(course: &Course) -> Vec<Value> {
    let (start_m, length_m) = map_span(course, 8_050.3, 80.0);
    vec![json!({
        "start_m": round_1(start_m),
        "length_m": round_1(length_m),
        "kind": "rock-tunnel",
        "open_side": "right",
    })]
}

fn river_point(x: f64, z: f64, water_y: f64) -> Value {
    json!({
        "x": x,
        "z": z,
        "water_y": water_y,
    })
}

fn build_rivers() -> Vec<Value> {
    // World-length meandering gorge river, strictly downhill north-to-south,
    // aligned perpendicular at x = 915.0 m through Crossing 1 viaduct Arch #1
    // (z = 1580 m) and the north-bench stone-arch bridge (z = 64.6 m).
    vec![json!({
        "id": "gorge_river",
        "width_m": 8.0,
        "depth_m": 1.8,
        "points": [
            river_point(980.0, 2_240.0, 28.00),
            river_point(952.0, 2_040.0, 24.40),
            river_point(930.0, 1_840.0, 20.80),
            river_point(918.0, 1_680.0, 18.00),
            river_point(915.0, 1_610.0, 16.90),
            river_point(915.0, 1_580.0, 16.40),
            river_point(915.0, 1_540.0, 15.80),
            river_point(938.0, 1_340.0, 13.00),
            river_point(975.0, 1_080.0, 9.80),
            river_point(955.0, 740.0, 6.20),
            river_point(932.0, 400.0, 3.40),
            river_point(915.0, 110.0, 1.40),
            river_point(915.0, 64.6, 1.00),
            river_point(915.0, 20.0, 0.60),
            river_point(945.0, -240.0, -1.20),
            river_point(995.0, -620.0, -3.20),
            river_point(1_055.0, -1_040.0, -5.20),
        ],
    })]
}

fn build_branch_roads(course: &Course) -> Vec<Value> {
    // Plan pose `(96.0, -18.0)` heading south off the eastbound mill straight.
    vec![json!({
        "at_m": round_1(map_h(course, 96.0)),
        "side": "right",
        "angle_deg": 90.0,
        "length_m": 36.0,
        "width_m": 3.6,
        "surface": "smooth",
        "grade_pct": 0.0,
        "closed_gate": false,
        "label": "Mill Slip",
    })]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Double Crossover",
        "description": "A 17.1 km limestone gorge pretzel: mill launch, two seated climbs, a river-viaduct overpass, a rock-tunnel underpass, and a far return.",
        "closed": true,
        "kind": "road",
        "theme": "gorge",
        "mood": "cruising",
        "bots": false,
        "arcade": true,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "catalog": {"builtin": true, "order": 22},
        "records_key": "route:double_crossover",
        "badge_id": "double_crossover",
        "layout_seed": 61,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": parts.zones,
        "landmarks": parts.landmarks,
        "named_segments": parts.named_segments,
        "cliffs": parts.cliffs,
        "crossings": parts.crossings,
        "galleries": parts.galleries,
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
        galleries: &[],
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
    let galleries = build_galleries(&baked_preview);
    let rivers = build_rivers();
    let branch_roads = build_branch_roads(&baked_preview);
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        cliffs: &cliffs,
        crossings: &crossings,
        galleries: &galleries,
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
        .join("../godot/routes/double_crossover/route.json");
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
