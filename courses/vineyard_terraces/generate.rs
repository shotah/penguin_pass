//! Generate `godot/routes/vineyard_terraces/route.json`.
//!
//! A 14.5 km hillside wine-country loop: village launch, terrace staircase
//! climb, ridge traverse over vine rows, chapel descent, and a mill-race
//! return. The horizontal PLAN, elevation knots, zones, pins, crossing,
//! river, named segments, and pack metadata are copied from
//! `docs/courses/vineyard-terraces.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 14_510.738;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;
const HORIZON_BEARING_RAD: f64 = 1.571;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Vineyard Terraces planning doc. Arc angles are
/// degrees; positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(420.000),
    Step::Arc(250.0, 20.0),
    Step::Line(136.978),
    Step::Arc(250.0, -20.0),
    Step::Line(136.978),
    Step::Arc(250.0, -20.0),
    Step::Line(136.978),
    Step::Arc(250.0, 20.0),
    Step::Arc(210.0, 42.0),
    Step::Arc(220.0, 26.0),
    Step::Line(233.556),
    Step::Arc(220.0, -26.0),
    Step::Line(233.556),
    Step::Arc(220.0, -26.0),
    Step::Line(233.556),
    Step::Arc(220.0, 26.0),
    Step::Arc(185.0, 48.0),
    Step::Line(180.000),
    Step::Arc(200.0, 18.0),
    Step::Line(129.558),
    Step::Arc(200.0, -18.0),
    Step::Line(129.558),
    Step::Arc(200.0, -18.0),
    Step::Line(129.558),
    Step::Arc(200.0, 18.0),
    Step::Arc(150.0, 38.0),
    Step::Arc(68.0, 104.0),
    Step::Arc(150.0, 36.0),
    Step::Line(340.000),
    Step::Arc(210.0, 20.0),
    Step::Line(62.262),
    Step::Arc(210.0, -20.0),
    Step::Line(62.262),
    Step::Arc(210.0, -20.0),
    Step::Line(62.262),
    Step::Arc(210.0, 20.0),
    Step::Arc(165.0, -34.0),
    Step::Arc(74.0, -98.0),
    Step::Arc(165.0, -32.0),
    Step::Line(360.000),
    Step::Arc(215.0, 22.0),
    Step::Line(423.261),
    Step::Arc(215.0, -22.0),
    Step::Line(423.261),
    Step::Arc(215.0, -22.0),
    Step::Line(423.261),
    Step::Arc(215.0, 22.0),
    Step::Arc(220.0, 76.0),
    Step::Arc(240.0, 28.0),
    Step::Line(343.618),
    Step::Arc(240.0, -28.0),
    Step::Line(343.618),
    Step::Arc(240.0, -28.0),
    Step::Line(343.618),
    Step::Arc(240.0, 28.0),
    Step::Line(300.000),
    Step::Arc(230.0, 24.0),
    Step::Line(104.877),
    Step::Arc(230.0, -24.0),
    Step::Line(104.877),
    Step::Arc(230.0, -24.0),
    Step::Line(104.877),
    Step::Arc(230.0, 24.0),
    Step::Arc(205.0, 90.0),
    Step::Arc(200.0, 26.0),
    Step::Line(345.657),
    Step::Arc(200.0, -26.0),
    Step::Line(345.657),
    Step::Arc(200.0, -26.0),
    Step::Line(345.657),
    Step::Arc(200.0, 26.0),
    Step::Arc(160.0, -18.0),
    Step::Arc(88.0, -44.0),
    Step::Arc(160.0, -16.0),
    Step::Arc(190.0, 78.0),
    Step::Arc(205.0, 24.0),
    Step::Line(152.173),
    Step::Arc(205.0, -24.0),
    Step::Line(152.173),
    Step::Arc(205.0, -24.0),
    Step::Line(152.173),
    Step::Arc(205.0, 24.0),
    Step::Line(70.396),
    Step::Arc(210.0, 90.0),
    Step::Line(340.000),
    Step::Arc(250.0, 16.0),
    Step::Line(160.249),
    Step::Arc(250.0, -16.0),
    Step::Line(160.249),
    Step::Arc(250.0, -16.0),
    Step::Line(160.249),
    Step::Arc(250.0, 16.0),
    // Plan lists 452.739 m. That finish leaves a 1.14 mm close gap, over the
    // 1.0 mm parser tolerance, so the last straight is 452.738 m.
    Step::Line(452.738),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (180.0, 0.06),
    (420.0, 0.86),
    (760.0, 4.24),
    (1_180.0, 11.00),
    (1_560.0, 20.10),
    (1_980.0, 32.76),
    (2_360.0, 40.84),
    (2_590.0, 48.27),
    (2_920.0, 61.59),
    (3_280.0, 89.79),
    (3_409.0, 97.25),
    (3_488.0, 101.99),
    (3_508.0, 102.81),
    (3_548.0, 104.45),
    (3_570.0, 104.93),
    (3_632.0, 106.29),
    (3_726.0, 108.55),
    (3_980.0, 127.60),
    (4_280.0, 152.44),
    (4_546.0, 168.59),
    (4_624.0, 173.43),
    (4_644.0, 174.26),
    (4_684.0, 175.92),
    (4_707.0, 176.40),
    (4_771.0, 177.74),
    (4_863.0, 179.86),
    (5_220.0, 205.89),
    (5_480.0, 214.91),
    (5_860.0, 246.55),
    (6_120.0, 255.93),
    (6_480.0, 283.19),
    (6_740.0, 290.43),
    (7_115.0, 296.51),
    (7_579.0, 302.08),
    (7_600.0, 301.89),
    (8_040.0, 296.73),
    (8_480.0, 300.37),
    (8_915.0, 299.09),
    (9_400.0, 301.16),
    (9_937.0, 298.59),
    (10_320.0, 285.17),
    (11_280.0, 206.21),
    (11_337.0, 202.91),
    (11_420.0, 199.77),
    (11_454.0, 198.41),
    (11_758.0, 184.44),
    (12_400.0, 131.31),
    (12_880.0, 91.97),
    (12_958.0, 88.60),
    (13_048.0, 86.64),
    (13_062.0, 86.39),
    // Hold the mill-deck shelf past the 14 m crossing. The plan's −1.80%
    // span ends at 13 062 m; the 20 m ride-grade window then sees the
    // −7.91% drop and fails crossing-deck (±3.5%).
    (13_100.0, 85.71),
    (13_160.0, 80.96),
    (13_298.0, 70.05),
    (13_680.0, 38.70),
    (14_080.0, 7.78),
    (14_240.0, 1.08),
    (14_320.0, 0.08),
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

struct LandmarkSpec {
    id: &'static str,
    distance_h: f64,
    side: &'static str,
    road_m: f64,
    footprint_m: f64,
    parallel_to_road: bool,
}

struct CourseParts<'a> {
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    crossings: &'a [Value],
    rivers: &'a [Value],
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
            id: "village_launch",
            start_h: 0.0,
            end_h: 420.0,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "high",
            furniture: "none",
        },
        ZoneSpec {
            id: "village_edge",
            start_h: 420.0,
            end_h: 1_180.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.80,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "vineyard_contour",
            start_h: 1_180.0,
            end_h: 2_588.9,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 1.00,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "stair_toe",
            start_h: 2_588.9,
            end_h: 3_408.9,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.85,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "hairpin1_approach",
            start_h: 3_408.9,
            end_h: 3_510.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "hairpin1_wall",
            start_h: 3_510.0,
            end_h: 3_660.0,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.55,
            crowds: "low",
            furniture: "stone-wall",
        },
        ZoneSpec {
            id: "hairpin1_exit",
            start_h: 3_660.0,
            end_h: 3_726.1,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "mid_stair",
            start_h: 3_726.1,
            end_h: 4_546.1,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.80,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "hairpin2_terrace",
            start_h: 4_546.1,
            end_h: 4_862.7,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "upper_stair",
            start_h: 4_862.7,
            end_h: 7_114.5,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.75,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "ridge_traverse",
            start_h: 7_114.5,
            end_h: 9_936.6,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "upper_descent",
            start_h: 9_936.6,
            end_h: 11_336.6,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "chapel_approach",
            start_h: 11_336.6,
            end_h: 11_380.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.55,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "chapel_wall",
            start_h: 11_380.0,
            end_h: 11_520.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.50,
            crowds: "low",
            furniture: "stone-wall",
        },
        ZoneSpec {
            id: "chapel_exit",
            start_h: 11_520.0,
            end_h: 11_757.7,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "lower_descent",
            start_h: 11_757.7,
            end_h: 12_958.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.75,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "mill_approach",
            start_h: 12_958.0,
            end_h: 13_020.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.65,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "mill_wall",
            start_h: 13_020.0,
            end_h: 13_180.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.60,
            crowds: "normal",
            furniture: "stone-wall",
        },
        ZoneSpec {
            id: "mill_exit",
            start_h: 13_180.0,
            end_h: 13_298.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.65,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "valley_return",
            start_h: 13_298.0,
            end_h: 14_058.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.80,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "village_finish",
            start_h: 14_058.0,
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
    let specs = [
        LandmarkSpec {
            id: "vineyard_church",
            distance_h: 40.0,
            side: "vista",
            // Plan lists road_m 0.0; vista pins use road_m as lateral offset, so
            // 24.0 keeps the 19.5 m campanile church cleanly beside the carriageway.
            road_m: 24.0,
            footprint_m: 16.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "vineyard_village",
            distance_h: 90.0,
            side: "right",
            road_m: 18.0,
            footprint_m: 28.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "bunting",
            distance_h: 160.0,
            side: "span",
            road_m: 0.0,
            footprint_m: 8.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 520.0,
            side: "left",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "vineyard_winery",
            distance_h: 980.0,
            side: "right",
            road_m: 26.0,
            footprint_m: 16.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "cypress_allee",
            distance_h: 1_820.0,
            side: "left",
            road_m: 16.0,
            footprint_m: 14.0,
            parallel_to_road: true,
        },
        LandmarkSpec {
            id: "vineyard_winery",
            distance_h: 3_280.0,
            side: "right",
            road_m: 26.0,
            footprint_m: 16.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 3_570.0,
            side: "left",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        // Mid-stair beat: planned 3 570 m and 4 707 m signs leave a 245 s
        // dead stretch at 200 W (error above 180 s). The ±20° kinks do not
        // count as 35° bends.
        LandmarkSpec {
            id: "sign",
            distance_h: 4_050.0,
            side: "left",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 4_350.0,
            side: "right",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 4_707.0,
            side: "right",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "vineyard_winery",
            distance_h: 5_480.0,
            side: "right",
            road_m: 26.0,
            footprint_m: 16.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "cypress_allee",
            distance_h: 7_900.0,
            side: "left",
            road_m: 16.0,
            footprint_m: 14.0,
            parallel_to_road: true,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 8_400.0,
            side: "right",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 8_915.0,
            side: "left",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "vineyard_chapel",
            distance_h: 11_420.0,
            side: "left",
            road_m: 18.0,
            footprint_m: 14.0,
            parallel_to_road: false,
        },
        // Crossing already spans the mill race. The `bridge` kit is a noop
        // composer without `spans_road`, so a pin plants a 4 m occupancy probe
        // on the deck.
        LandmarkSpec {
            id: "vineyard_winery",
            distance_h: 13_120.0,
            side: "right",
            road_m: 26.0,
            footprint_m: 16.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "cypress_allee",
            distance_h: 13_780.0,
            side: "left",
            road_m: 16.0,
            footprint_m: 14.0,
            parallel_to_road: true,
        },
        LandmarkSpec {
            id: "vineyard_village",
            distance_h: 14_280.0,
            side: "right",
            road_m: 18.0,
            footprint_m: 26.0,
            parallel_to_road: false,
        },
        LandmarkSpec {
            id: "sign",
            distance_h: 14_360.0,
            side: "left",
            road_m: 12.0,
            footprint_m: 4.0,
            parallel_to_road: false,
        },
    ];
    specs
        .iter()
        .map(|spec| {
            landmark(
                spec.id,
                map_h(course, spec.distance_h),
                spec.side,
                spec.road_m,
                spec.footprint_m,
                spec.parallel_to_road,
            )
        })
        .collect()
}

fn build_named_segments(course: &Course) -> Vec<Value> {
    vec![
        json!({
            "id": "village_terrace_sprint",
            "name": "Village Terrace Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 320.0)),
        }),
        json!({
            "id": "terrace_stair",
            "name": "Terrace Stair",
            "kind": "climb",
            "start_m": round_1(map_h(course, 2_589.0)),
            "end_m": round_1(map_h(course, 7_115.0)),
            "category": "Cat 2",
        }),
        json!({
            "id": "mill_race_sprint",
            "name": "Mill Race Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 13_020.0)),
            "end_m": round_1(map_h(course, 13_280.0)),
        }),
    ]
}

fn build_crossings(course: &Course) -> Vec<Value> {
    vec![json!({
        "start_m": round_1(map_h(course, 13_044.0)),
        "length_m": 14.0,
        "drop_m": 2.4,
        "style": "stone-arch",
        "surface": "wooden-boards",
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
    vec![json!({
        "id": "mill_race",
        "width_m": 6.5,
        "depth_m": 1.4,
        "points": [
            river_point(-1_320.0, 520.0, 128.00),
            river_point(-1_360.0, 360.0, 112.00),
            river_point(-1_400.0, 220.0, 98.00),
            river_point(-1_430.0, 80.0, 88.00),
            river_point(-1_446.7, 0.0, 84.20),
            river_point(-1_480.0, -180.0, 78.00),
            river_point(-1_520.0, -420.0, 70.00),
            river_point(-1_560.0, -720.0, 61.00),
            river_point(-1_600.0, -1_100.0, 52.00),
        ],
    })]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Vineyard Terraces",
        "description": "A 14.5 km hillside wine-country loop: village launch, terrace staircase climb, ridge traverse over vine rows, chapel descent, and a mill-race return.",
        "closed": true,
        "kind": "road",
        "theme": "vineyard",
        "mood": "cruising",
        "bots": false,
        "arcade": false,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "catalog": {"builtin": true, "order": 18},
        "records_key": "route:vineyard_terraces",
        "badge_id": "vineyard_terraces",
        "layout_seed": 47,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": parts.zones,
        "landmarks": parts.landmarks,
        "named_segments": parts.named_segments,
        "crossings": parts.crossings,
        "rivers": parts.rivers,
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
        crossings: &[],
        rivers: &[],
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
    let crossings = build_crossings(&baked_preview);
    let rivers = build_rivers();
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        crossings: &crossings,
        rivers: &rivers,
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
        .join("../godot/routes/vineyard_terraces/route.json");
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
