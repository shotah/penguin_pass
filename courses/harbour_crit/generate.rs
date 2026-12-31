//! Generate `godot/routes/harbour_crit/route.json`.
//!
//! A 6.6 km harbour-town criterium: quay sprints, cobble sectors, the
//! Harbour Steps kicker, and a flat finish on the Inner Quay. The
//! horizontal PLAN, elevation knots, zones, pins, surfaces, crossing,
//! rivers, named segments, and pack metadata are copied from
//! `docs/courses/harbour-crit.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 6_640.005;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;
const WATER_TABLE_Y: f64 = -2.20;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Harbour Crit planning doc. Arc angles are the
/// authored radians (positive is left). Distances are horizontal metres
/// from the start. The rounded degree column does not close the loop.
const PLAN: &[Step] = &[
    Step::Line(176.000),
    Step::Arc(169.2, 0.044664586),
    Step::Arc(94.0, 0.070187206),
    Step::Arc(169.2, 0.044664586),
    Step::Line(206.662),
    Step::Arc(138.0, 0.329418581),
    Step::Line(262.493),
    Step::Arc(154.8, 0.209439510),
    Step::Arc(86.0, 0.322931009),
    Step::Arc(154.8, 0.209439510),
    Step::Line(289.305),
    Step::Arc(133.2, 0.256301192),
    Step::Arc(74.0, 0.512602383),
    Step::Arc(133.2, 0.256301192),
    Step::Line(235.928),
    Step::Arc(122.4, -0.331230802),
    Step::Arc(68.0, -0.662461605),
    Step::Arc(122.4, -0.331230802),
    Step::Line(161.160),
    Step::Arc(162.0, 0.349065850),
    Step::Arc(90.0, 0.832912851),
    Step::Arc(162.0, 0.349065850),
    Step::Line(239.604),
    Step::Arc(147.6, 0.303006414),
    Step::Arc(82.0, 0.606012828),
    Step::Arc(147.6, 0.303006414),
    Step::Line(326.807),
    Step::Arc(115.2, -0.349065850),
    Step::Arc(64.0, -0.748309631),
    Step::Arc(115.2, -0.349065850),
    Step::Line(293.856),
    Step::Arc(198.0, 0.209439510),
    Step::Arc(110.0, 0.827878427),
    Step::Arc(198.0, 0.209439510),
    Step::Line(214.339),
    Step::Arc(136.8, 0.349065850),
    Step::Arc(76.0, 1.098658229),
    Step::Arc(136.8, 0.349065850),
    Step::Line(85.986),
    Step::Arc(111.6, -0.349065850),
    Step::Arc(62.0, -1.581290898),
    Step::Arc(111.6, -0.349065850),
    Step::Line(278.188),
    Step::Arc(158.4, 0.262547056),
    Step::Arc(88.0, 0.525094113),
    Step::Arc(158.4, 0.262547056),
    Step::Line(398.532),
    Step::Arc(144.0, 0.289375344),
    Step::Arc(80.0, 0.578750688),
    Step::Arc(144.0, 0.289375344),
    Step::Line(303.924),
    Step::Arc(129.6, -0.209439510),
    Step::Arc(72.0, -0.400574108),
    Step::Arc(129.6, -0.209439510),
    Step::Line(170.882),
    Step::Arc(176.4, 0.349065850),
    Step::Arc(98.0, 0.976712595),
    Step::Arc(176.4, 0.349065850),
    Step::Line(228.826),
    Step::Arc(162.0, 0.116148760),
    Step::Arc(90.0, 0.182519480),
    Step::Arc(162.0, 0.116148760),
    Step::Line(187.183),
    Step::Arc(194.4, -0.036232094),
    Step::Arc(108.0, -0.056936147),
    Step::Arc(194.4, -0.036232094),
    Step::Line(405.908),
    Step::Arc(180.0, -0.017453293),
    Step::Arc(100.0, -0.022185741),
    Step::Arc(180.0, -0.017453293),
    Step::Line(154.000),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (180.0, 0.00),
    (560.0, 0.95),
    (900.0, 2.82),
    (932.0, 2.92),
    (980.0, 3.30),
    (1_280.0, 6.60),
    (1_580.0, 10.80),
    (1_780.0, 9.00),
    (1_980.0, 11.20),
    (2_100.0, 17.92),
    (2_210.0, 26.50),
    (2_300.0, 35.86),
    (2_400.0, 36.96),
    (2_520.0, 33.12),
    (2_660.0, 23.60),
    (2_780.0, 18.68),
    (3_060.0, 22.60),
    (3_360.0, 17.20),
    (3_560.0, 25.60),
    (3_760.0, 24.80),
    (4_180.0, 26.69),
    (4_560.0, 20.99),
    (4_900.0, 27.11),
    (5_280.0, 17.99),
    (5_680.0, 10.39),
    (6_120.0, 2.03),
    (6_360.0, 0.00),
    (6_490.0, 0.00),
    (6_640.005, 0.00),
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
            Step::Arc(radius, angle) => {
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
            Step::Arc(radius, angle) => {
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

fn lap_end_m(course: &Course) -> f64 {
    (course.length_m() * 100.0).floor() / 100.0
}

type ZoneSpec = (
    &'static str,
    f64,
    f64,
    &'static str,
    &'static str,
    f64,
    &'static str,
    &'static str,
);

fn zone_json(spec: ZoneSpec, start_m: f64, end_m: f64) -> Value {
    let (id, _, _, enclosure, cut_side, scatter_density, crowds, furniture) = spec;
    json!({
        "id": id,
        "start_m": round_1(start_m),
        "end_m": round_1(end_m),
        "enclosure": enclosure,
        "cut_side": cut_side,
        "scatter_density": scatter_density,
        "crowds": crowds,
        "furniture": furniture,
    })
}

fn build_zones(course: &Course) -> Vec<Value> {
    let specs: &[ZoneSpec] = &[
        (
            "inner_quay_launch",
            0.0,
            404.4,
            "village-lane",
            "none",
            0.50,
            "high",
            "town-lamps",
        ),
        (
            "inner_quay_open",
            404.4,
            450.0,
            "open-right",
            "left",
            0.55,
            "high",
            "none",
        ),
        (
            "inner_quay_wall",
            450.0,
            700.0,
            "open-right",
            "left",
            0.55,
            "high",
            "quay-wall",
        ),
        (
            "mole_approach",
            700.0,
            804.9,
            "open-right",
            "left",
            0.55,
            "low",
            "none",
        ),
        (
            "east_mole",
            804.9,
            1_200.5,
            "open-right",
            "left",
            0.60,
            "low",
            "none",
        ),
        (
            "warehouse_terrace",
            1_200.5,
            1_980.0,
            "village-lane",
            "none",
            0.55,
            "normal",
            "none",
        ),
        (
            "harbour_steps",
            1_980.0,
            2_400.0,
            "open-right",
            "left",
            0.55,
            "high",
            "town-lamps",
        ),
        (
            "crest_terrace",
            2_400.0,
            2_780.0,
            "open-right",
            "left",
            0.40,
            "normal",
            "none",
        ),
        (
            "church_terrace",
            2_780.0,
            3_213.5,
            "village-lane",
            "none",
            0.50,
            "high",
            "town-lamps",
        ),
        (
            "old_town",
            3_213.5,
            4_146.9,
            "village-lane",
            "none",
            0.50,
            "high",
            "town-lamps",
        ),
        (
            "brick_sector",
            4_146.9,
            4_674.8,
            "village-lane",
            "none",
            0.55,
            "normal",
            "none",
        ),
        (
            "west_market",
            4_674.8,
            5_191.5,
            "village-lane",
            "none",
            0.50,
            "high",
            "town-lamps",
        ),
        (
            "fish_quay_open",
            5_191.5,
            5_360.0,
            "open-right",
            "left",
            0.55,
            "normal",
            "none",
        ),
        (
            "fish_quay_wall",
            5_360.0,
            5_600.0,
            "open-right",
            "left",
            0.55,
            "normal",
            "quay-wall",
        ),
        (
            "fish_quay_exit",
            5_600.0,
            5_820.0,
            "open-right",
            "left",
            0.55,
            "high",
            "none",
        ),
        (
            "outer_quay_wall",
            5_820.0,
            6_060.0,
            "open-right",
            "left",
            0.55,
            "high",
            "quay-wall",
        ),
        (
            "outer_quay_open",
            6_060.0,
            6_360.0,
            "open-right",
            "left",
            0.55,
            "high",
            "none",
        ),
        (
            "finish_corridor",
            6_360.0,
            6_640.005,
            "village-lane",
            "none",
            0.50,
            "high",
            "town-lamps",
        ),
    ];
    let mut zones: Vec<Value> = specs
        .iter()
        .map(|&spec| {
            let start_h = spec.1;
            let end_h = spec.2;
            zone_json(spec, map_h(course, start_h), map_h(course, end_h))
        })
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
        // Act 1: Inner Quay launch, bustling waterfront shops, warehouse, crane weenie & East Mole
        ("harbour_crane", 40.0, "vista", 48.0, 16.0),
        ("bunting", 90.0, "span", 0.0, 8.0),
        ("shop_row", 200.0, "left", 12.0, 22.0),
        ("harbour_crane", 320.0, "left", 20.0, 18.0),
        ("harbour_warehouse", 480.0, "left", 20.0, 18.0),
        ("river_dock", 580.0, "right", 14.0, 14.0),
        ("harbour_beacon", 760.0, "right", 12.0, 10.0),
        ("bridge", 916.0, "span", 0.0, 10.0),
        ("harbour_crane", 980.0, "left", 22.0, 18.0),
        // Act 2: Warehouse Terrace, Harbour Steps cobbled kicker & Church Crest payoff
        ("harbour_warehouse", 1_360.0, "left", 20.0, 18.0),
        ("shop_row", 1_560.0, "right", 13.0, 20.0),
        ("harbour_warehouse", 1_720.0, "left", 18.0, 16.0),
        ("shop_row", 2_040.0, "left", 13.0, 22.0),
        ("bunting", 2_150.0, "span", 0.0, 8.0),
        ("shop_row", 2_250.0, "left", 13.0, 22.0),
        ("town_church", 2_400.0, "left", 24.0, 20.0),
        ("sign", 2_420.0, "right", 12.0, 4.0),
        // Act 3: Church Terrace, Old Town cobbles, Brick Sector & West Market
        ("shop_row", 2_860.0, "left", 13.0, 22.0),
        ("town_square", 3_280.0, "left", 16.0, 22.0),
        ("shop_row", 3_520.0, "left", 12.0, 22.0),
        ("bunting", 3_640.0, "span", 0.0, 8.0),
        ("shop_row", 3_980.0, "right", 12.0, 20.0),
        ("harbour_warehouse", 4_340.0, "left", 20.0, 18.0),
        ("shop_row", 4_680.0, "left", 13.0, 22.0),
        ("fish_market", 5_040.0, "right", 18.0, 20.0),
        // Act 4: Fish Quay, Outer Quay Sprint & flat Inner Quay finish
        ("harbour_warehouse", 5_360.0, "left", 20.0, 18.0),
        ("shop_row", 5_760.0, "left", 12.0, 20.0),
        ("river_dock", 6_120.0, "right", 14.0, 14.0),
        ("harbour_beacon", 6_280.0, "right", 12.0, 10.0),
        ("bunting", 6_400.0, "span", 0.0, 8.0),
        ("sign", 6_520.0, "left", 12.0, 4.0),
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
            "id": "inner_quay_sprint",
            "name": "Inner Quay Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 30.0)),
            "end_m": round_1(map_h(course, 330.0)),
        }),
        json!({
            "id": "harbour_steps",
            "name": "Harbour Steps",
            "kind": "climb",
            "start_m": round_1(map_h(course, 1_980.0)),
            "end_m": round_1(map_h(course, 2_400.0)),
            "category": "Cat 4",
        }),
        json!({
            "id": "old_town_cobbles",
            "name": "Old Town Cobbles",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 3_600.0)),
            "end_m": round_1(map_h(course, 4_000.0)),
        }),
        json!({
            "id": "outer_quay_sprint",
            "name": "Outer Quay Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 5_680.0)),
            "end_m": round_1(map_h(course, 6_120.0)),
        }),
    ]
}

fn build_surfaces(course: &Course) -> Vec<Value> {
    let specs: &[(f64, f64, &str)] = &[
        (0.0, 560.0, "cobblestones-hard"),
        (560.0, 900.0, "concrete-plates"),
        (900.0, 932.0, "smooth"),
        (932.0, 1_280.0, "concrete-plates"),
        (1_280.0, 1_780.0, "brick-road"),
        (1_780.0, 2_400.0, "cobblestones-soft"),
        (2_400.0, 2_780.0, "smooth"),
        (2_780.0, 3_360.0, "brick-road"),
        (3_360.0, 3_760.0, "cobblestones-hard"),
        (3_760.0, 4_560.0, "brick-road"),
        (4_560.0, 4_900.0, "cobblestones-soft"),
        (4_900.0, 5_680.0, "concrete-plates"),
        (5_680.0, 6_640.005, "cobblestones-hard"),
    ];
    let last = specs.len() - 1;
    specs
        .iter()
        .enumerate()
        .map(|(index, &(start_h, end_h, surface))| {
            let start_m = if index == 0 {
                0.0
            } else {
                round_1(map_h(course, start_h))
            };
            let end_m = if index == last {
                lap_end_m(course)
            } else {
                round_1(map_h(course, end_h))
            };
            json!({
                "start_m": start_m,
                "length_m": round_1((end_m - start_m).max(0.1)),
                "surface": surface,
            })
        })
        .collect()
}

fn build_crossings(course: &Course) -> Vec<Value> {
    let start_m = round_1(map_h(course, 900.0));
    let end_m = round_1(map_h(course, 932.0));
    vec![json!({
        "start_m": start_m,
        "length_m": round_1((end_m - start_m).max(8.0)),
        "drop_m": 3.4,
        "style": "iron-truss",
        "surface": "smooth",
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
    vec![
        json!({
            "id": "harbour_cut",
            "width_m": 8.0,
            "depth_m": 1.8,
            // Flows downhill from inland east of the East Mole, under the lock-cut iron
            // truss deck at (772.1, 345.1), and joins the sheltered harbour basin at -2.20 m.
            "points": [
                river_point(960.6, 278.4, 1.40),
                river_point(885.0, 305.0, 0.70),
                river_point(847.5, 318.4, 0.15),
                river_point(809.8, 331.8, -0.25),
                river_point(772.1, 345.1, -0.60),
                river_point(734.4, 358.4, -1.20),
                river_point(696.7, 371.8, -1.80),
                river_point(640.1, 391.8, -2.20),
                river_point(583.5, 411.8, -2.20),
                river_point(480.0, 448.0, -2.20),
            ],
        }),
        json!({
            "id": "harbour_mouth",
            "width_m": 14.0,
            "depth_m": 2.4,
            "points": [
                river_point(400.0, -80.0, -2.20),
                river_point(390.0, -220.0, -2.35),
                river_point(372.0, -400.0, -2.55),
                river_point(350.0, -640.0, -2.80),
                river_point(328.0, -920.0, -3.05),
            ],
        }),
    ]
}

struct CourseExtras<'a> {
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    surfaces: &'a [Value],
    crossings: &'a [Value],
    rivers: &'a [Value],
}

fn course_json(built: &Built, centerline: &[[f64; 3]], extras: &CourseExtras<'_>) -> Value {
    json!({
        "name": "Harbour Crit",
        "description": "A 6.6 km harbour-town criterium: quay sprints, cobble sectors, the Harbour Steps kicker, and a flat finish on the Inner Quay.",
        "closed": true,
        "kind": "road",
        "theme": "harbour",
        "mood": "energetic",
        "bots": true,
        "arcade": true,
        "horizon_bearing_rad": 0.472,
        "water_table_y": WATER_TABLE_Y,
        "catalog": {"builtin": true, "order": 20},
        "records_key": "route:harbour_crit",
        "badge_id": "harbour_crit",
        "layout_seed": 20,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": extras.zones,
        "landmarks": extras.landmarks,
        "named_segments": extras.named_segments,
        "surfaces": extras.surfaces,
        "crossings": extras.crossings,
        "rivers": extras.rivers,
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
    let empty = CourseExtras {
        zones: &[],
        landmarks: &[],
        named_segments: &[],
        surfaces: &[],
        crossings: &[],
        rivers: &[],
    };
    let draft_json = course_json(&built, &draft, &empty);
    let draft_course = Course::from_str(&draft_json.to_string())?;
    let zones = build_zones(&draft_course);
    let landmarks = build_landmarks(&draft_course);
    let named_segments = build_named_segments(&draft_course);
    let surfaces = build_surfaces(&draft_course);
    let crossings = build_crossings(&draft_course);
    let rivers = build_rivers();
    let value = course_json(
        &built,
        &draft,
        &CourseExtras {
            zones: &zones,
            landmarks: &landmarks,
            named_segments: &named_segments,
            surfaces: &surfaces,
            crossings: &crossings,
            rivers: &rivers,
        },
    );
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
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/harbour_crit/route.json");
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
