//! Generate `godot/routes/fjord_shelf/route.json`.
//!
//! A 14.4 km cold fjord ring: ferry quay, cliff-shelf traverse, Shelf Stair
//! to a turf balcony, rock-tunnel descent, and a quay return. The horizontal
//! PLAN, elevation knots, zones, pins, crossings, rivers, gallery, cliffs,
//! branch roads, named segments, and pack metadata are copied from
//! `docs/courses/fjord-shelf.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 14_415.968;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = std::f64::consts::FRAC_PI_2;
const WATER_TABLE_Y: f64 = -2.20;
const HORIZON_BEARING_RAD: f64 = 1.800028;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Fjord Shelf planning doc. Arc angles are degrees;
/// positive is left. Distances are horizontal metres from the start.
///
/// The plan's south-quay `406.768 m` and finish `400.000 m` lines close
/// `6.5 mm` off the origin, past the `1 mm` parse gate. Those two fitted
/// return lengths are `406.773 m` and `399.996 m` so the loop closes.
const PLAN: &[Step] = &[
    Step::Line(420.000),
    Step::Arc(240.0, -18.0),
    Step::Line(168.000),
    Step::Arc(240.0, 18.0),
    Step::Line(146.000),
    Step::Arc(260.0, -26.0),
    Step::Line(188.000),
    Step::Arc(260.0, 26.0),
    Step::Line(176.000),
    Step::Arc(220.0, -30.0),
    Step::Line(154.000),
    Step::Arc(220.0, 30.0),
    Step::Line(210.000),
    Step::Arc(200.0, -28.0),
    Step::Line(132.000),
    Step::Arc(200.0, 28.0),
    Step::Line(148.000),
    Step::Arc(240.0, -32.0),
    Step::Line(166.000),
    Step::Arc(240.0, 32.0),
    Step::Line(124.000),
    Step::Arc(215.0, -24.0),
    Step::Line(158.000),
    Step::Arc(215.0, 24.0),
    Step::Line(172.000),
    Step::Arc(180.0, -16.0),
    Step::Line(118.000),
    Step::Arc(180.0, 16.0),
    Step::Line(96.000),
    Step::Arc(150.0, -40.0),
    Step::Arc(72.0, -100.0),
    Step::Arc(150.0, -40.0),
    Step::Line(84.000),
    Step::Arc(165.0, 20.0),
    Step::Line(110.000),
    Step::Arc(165.0, -20.0),
    Step::Line(128.000),
    Step::Arc(160.0, 18.0),
    Step::Line(102.000),
    Step::Arc(160.0, -18.0),
    Step::Line(96.000),
    Step::Arc(190.0, 36.0),
    Step::Arc(210.0, 38.0),
    Step::Arc(200.0, 34.0),
    Step::Arc(185.0, 36.0),
    Step::Arc(195.0, 36.0),
    Step::Line(140.000),
    Step::Arc(220.0, -18.0),
    Step::Line(156.000),
    Step::Arc(220.0, 18.0),
    Step::Line(188.000),
    Step::Arc(260.0, 42.0),
    Step::Line(96.000),
    Step::Arc(280.0, 48.0),
    Step::Line(420.000),
    Step::Arc(300.0, -12.0),
    Step::Line(180.000),
    Step::Arc(300.0, 12.0),
    Step::Line(210.000),
    Step::Line(220.000),
    Step::Arc(250.0, 44.0),
    Step::Line(112.000),
    Step::Arc(230.0, 46.0),
    Step::Arc(140.0, -24.0),
    Step::Line(168.000),
    Step::Arc(140.0, 24.0),
    Step::Line(134.000),
    Step::Arc(160.0, -22.0),
    Step::Line(210.000),
    Step::Arc(160.0, 22.0),
    Step::Line(126.000),
    Step::Arc(145.0, -28.0),
    Step::Line(118.000),
    Step::Arc(145.0, 28.0),
    Step::Line(152.000),
    Step::Arc(135.0, -20.0),
    Step::Line(144.000),
    Step::Arc(135.0, 20.0),
    Step::Line(176.000),
    Step::Arc(165.0, -26.0),
    Step::Line(128.000),
    Step::Arc(165.0, 26.0),
    Step::Line(138.000),
    Step::Arc(148.0, -24.0),
    Step::Line(160.000),
    Step::Arc(148.0, 24.0),
    Step::Line(122.000),
    Step::Arc(155.0, -22.0),
    Step::Line(146.000),
    Step::Arc(155.0, 22.0),
    Step::Line(132.000),
    Step::Arc(150.0, -18.0),
    Step::Line(142.000),
    Step::Arc(150.0, 18.0),
    Step::Line(128.000),
    Step::Arc(154.0, -16.0),
    Step::Line(110.000),
    Step::Arc(154.0, 16.0),
    Step::Line(790.394),
    Step::Arc(230.0, 46.0),
    Step::Line(96.000),
    Step::Arc(240.0, 44.0),
    Step::Line(406.773),
    Step::Arc(220.0, 42.0),
    Step::Line(88.000),
    Step::Arc(250.0, 48.0),
    Step::Line(399.996),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (220.0, 0.00),
    (420.0, 0.00),
    (980.0, 8.96),
    (1_869.0, 48.08),
    (1_960.0, 49.71),
    (2_079.0, 51.62),
    (3_623.0, 131.91),
    (3_937.0, 155.14),
    // Hold +7.40% until the 72 m hairpin so the 80 m approach still reads
    // as the stair pitch. Ease through the hairpin, then rejoin the plan
    // elevation at 4 168 m.
    (4_000.0, 159.80),
    (4_168.0, 165.77),
    (4_272.0, 170.55),
    (4_582.0, 193.49),
    (4_862.0, 202.45),
    (5_624.0, 258.84),
    (5_764.0, 263.60),
    (6_246.0, 299.27),
    (6_437.0, 307.67),
    (6_768.0, 316.28),
    (7_188.0, 317.96),
    (7_923.0, 316.49),
    (8_227.0, 307.98),
    (8_412.0, 297.99),
    (8_893.0, 263.35),
    (8_973.0, 259.35),
    (9_053.0, 256.79),
    (9_164.0, 251.02),
    (10_116.0, 176.77),
    (10_256.0, 169.77),
    (11_335.0, 98.55),
    (12_686.0, 39.11),
    (13_557.0, 6.23),
    (14_016.0, 0.72),
    (14_196.0, 0.00),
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
    galleries: &'a [Value],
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

fn mapped_span(course: &Course, start_h: f64, length_h: f64) -> (f64, f64) {
    let start_m = map_h(course, start_h);
    let end_m = map_h(course, start_h + length_h);
    (start_m, (end_m - start_m).max(8.0))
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
            id: "ferry_launch",
            start_h: 0.0,
            end_h: 420.0,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.55,
            crowds: "high",
            furniture: "town-lamps",
        },
        ZoneSpec {
            id: "ferry_quay",
            start_h: 420.0,
            end_h: 670.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.70,
            crowds: "normal",
            furniture: "quay-wall",
        },
        ZoneSpec {
            id: "ferry_quay_open",
            start_h: 670.0,
            end_h: 980.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.80,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "east_shelf",
            start_h: 980.0,
            end_h: 3_623.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.90,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "stair_lower",
            start_h: 3_623.0,
            end_h: 3_937.4,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "stair_hairpin",
            start_h: 3_937.4,
            end_h: 4_272.5,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.55,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "stair_upper",
            start_h: 4_272.5,
            end_h: 6_246.5,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.65,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_lead",
            start_h: 6_246.5,
            end_h: 6_767.7,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.50,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_rim",
            start_h: 6_767.7,
            end_h: 6_964.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.40,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "crest_overlook",
            start_h: 6_964.0,
            end_h: 7_188.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.40,
            crowds: "normal",
            furniture: "parapet",
        },
        ZoneSpec {
            id: "crest_runout",
            start_h: 7_188.0,
            end_h: 7_923.3,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.45,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "west_descent",
            start_h: 7_923.3,
            end_h: 8_892.7,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.60,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "headland_tunnel",
            start_h: 8_892.7,
            end_h: 9_164.1,
            enclosure: "canyon-cut",
            cut_side: "both",
            scatter_density: 0.35,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "west_wall",
            start_h: 9_164.1,
            end_h: 12_685.5,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "south_quay",
            start_h: 12_685.5,
            end_h: 14_016.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.75,
            crowds: "normal",
            furniture: "none",
        },
        ZoneSpec {
            id: "ferry_finish",
            start_h: 14_016.0,
            end_h: PLAN_LENGTH_M,
            enclosure: "village-lane",
            cut_side: "none",
            scatter_density: 0.50,
            crowds: "high",
            furniture: "town-lamps",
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
    // In right-handed Y-up space, this ring encloses the drowned fjord on the
    // rider's RIGHT (`side: "right"`) and climbs the inland mountain wall on
    // the rider's LEFT (`side: "left"`).
    let specs: &[(&str, f64, &str, f64, f64)] = &[
        ("ferry_village", 90.0, "left", 18.0, 28.0),
        ("harbour_light", 95.0, "right", 17.0, 8.0),
        ("bunting", 160.0, "span", 0.0, 8.0),
        ("bridge", 203.0, "span", 0.0, 10.0),
        ("fjord_boathouse", 265.0, "right", 18.0, 18.0),
        ("sign", 520.0, "left", 12.0, 4.0),
        ("fjord_boathouse", 640.0, "right", 18.0, 18.0),
        ("fjord_stacks", 1_480.0, "right", 36.0, 16.0),
        ("sign", 1_977.0, "left", 12.0, 4.0),
        ("fjord_stacks", 2_360.0, "right", 34.0, 16.0),
        ("turf_hamlet", 2_760.0, "left", 22.0, 20.0),
        ("fjord_stacks", 3_180.0, "right", 36.0, 16.0),
        ("fjord_stacks", 3_560.0, "right", 36.0, 16.0),
        ("turf_hamlet", 4_860.0, "left", 22.0, 20.0),
        ("harbour_light", 5_450.0, "right", 26.0, 8.0),
        ("fjord_stacks", 6_120.0, "right", 36.0, 16.0),
        ("turf_bothy", 7_120.0, "left", 20.0, 12.0),
        ("sign", 7_140.0, "left", 12.0, 4.0),
        ("fjord_stacks", 8_640.0, "right", 34.0, 16.0),
        ("turf_hamlet", 11_200.0, "left", 22.0, 18.0),
        ("fjord_boathouse", 13_180.0, "right", 18.0, 18.0),
        ("ferry_village", 13_480.0, "left", 18.0, 26.0),
        ("sign", 14_080.0, "left", 12.0, 4.0),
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
            "id": "ferry_quay_sprint",
            "name": "Ferry Quay Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 360.0)),
        }),
        json!({
            "id": "shelf_stair",
            "name": "Shelf Stair",
            "kind": "climb",
            "start_m": round_1(map_h(course, 3_623.0)),
            "end_m": round_1(map_h(course, 7_188.0)),
            "category": "Cat 2",
        }),
        json!({
            "id": "quay_return_sprint",
            "name": "Quay Return Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 14_120.0)),
            "end_m": round_1(map_h(course, 14_340.0)),
        }),
    ]
}

struct CliffSpec {
    side: &'static str,
    start_h: f64,
    length_h: f64,
    toe_m: f64,
    crest_m: f64,
    crest_height_m: f64,
    slope_limit: f64,
    fade_m: f64,
}

fn build_cliffs(course: &Course) -> Vec<Value> {
    let specs = [
        CliffSpec {
            side: "left",
            start_h: 1_100.0,
            length_h: 2_400.0,
            toe_m: 7.2,
            crest_m: 9.6,
            crest_height_m: 26.0,
            slope_limit: 20.0,
            fade_m: 36.0,
        },
        CliffSpec {
            side: "left",
            start_h: 3_623.0,
            length_h: 2_620.0,
            toe_m: 7.2,
            crest_m: 10.2,
            crest_height_m: 32.0,
            slope_limit: 20.0,
            fade_m: 36.0,
        },
        CliffSpec {
            side: "left",
            start_h: 6_246.5,
            length_h: 1_680.0,
            toe_m: 7.2,
            crest_m: 9.8,
            crest_height_m: 26.0,
            slope_limit: 20.0,
            fade_m: 36.0,
        },
        CliffSpec {
            side: "left",
            start_h: 8_412.0,
            length_h: 4_200.0,
            toe_m: 7.2,
            crest_m: 10.0,
            crest_height_m: 30.0,
            slope_limit: 20.0,
            fade_m: 36.0,
        },
    ];
    specs
        .iter()
        .map(|spec| {
            let (start_m, length_m) = mapped_span(course, spec.start_h, spec.length_h);
            json!({
                "start_m": round_1(start_m),
                "length_m": round_1(length_m),
                "side": spec.side,
                "toe_m": spec.toe_m,
                "crest_m": spec.crest_m,
                "crest_height_m": spec.crest_height_m,
                "slope_limit": spec.slope_limit,
                "fade_m": spec.fade_m,
            })
        })
        .collect()
}

fn build_crossings(course: &Course) -> Vec<Value> {
    let specs: &[(&str, f64, f64, f64, &str)] = &[
        ("stone-arch", 196.0, 14.0, 2.4, "wooden-boards"),
        ("stone-arch", 1_968.0, 18.0, 8.5, "smooth"),
        ("viaduct", 6_920.0, 44.0, 18.0, "smooth"),
    ];
    specs
        .iter()
        .map(|&(style, start_h, length_h, drop_m, surface)| {
            let (start_m, length_m) = mapped_span(course, start_h, length_h);
            json!({
                "start_m": round_1(start_m),
                "length_m": round_1(length_m),
                "drop_m": drop_m,
                "style": style,
                "surface": surface,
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

fn build_rivers() -> Vec<Value> {
    vec![
        json!({
            "id": "ferry_brook",
            "width_m": 6.5,
            "depth_m": 1.4,
            "points": [
                river_point(180.0, 203.0, 4.80),
                river_point(80.0, 203.0, 2.40),
                river_point(0.0, 203.0, 0.40),
                river_point(-40.0, 203.0, -0.80),
                river_point(-90.0, 203.0, -2.20),
            ],
        }),
        json!({
            "id": "shelf_beck",
            "width_m": 5.5,
            "depth_m": 1.3,
            "points": [
                river_point(520.0, 1_908.3, 62.00),
                river_point(466.4, 1_908.3, 48.00),
                river_point(400.0, 1_908.3, 36.00),
                river_point(346.4, 1_908.3, 28.00),
                river_point(300.0, 1_908.3, 16.00),
                river_point(266.4, 1_908.3, 4.00),
                river_point(220.0, 1_908.3, -2.20),
            ],
        }),
        json!({
            "id": "crest_gill",
            "width_m": 7.0,
            "depth_m": 1.8,
            "points": [
                river_point(1_000.5, 4_220.0, 340.00),
                river_point(1_000.5, 4_145.7, 280.00),
                river_point(1_000.5, 4_080.0, 200.00),
                river_point(1_000.5, 4_005.7, 160.00),
                river_point(1_000.5, 3_960.0, 80.00),
                river_point(1_000.5, 3_905.7, 20.00),
                river_point(1_000.5, 3_820.0, -2.20),
            ],
        }),
    ]
}

fn build_galleries(course: &Course) -> Vec<Value> {
    let (start_m, length_m) = mapped_span(course, 8_973.0, 80.0);
    vec![json!({
        "start_m": round_1(start_m),
        "length_m": round_1(length_m),
        "kind": "rock-tunnel",
        "open_side": "right",
    })]
}

fn build_branch_roads(course: &Course) -> Vec<Value> {
    vec![
        json!({
            "at_m": round_1(map_h(course, 280.0)),
            "side": "left",
            "angle_deg": 68.0,
            "length_m": 48.0,
            "width_m": 4.2,
            "surface": "smooth",
            "grade_pct": 0.4,
            "closed_gate": false,
            "label": "Ferry Holding Lane",
        }),
        json!({
            "at_m": round_1(map_h(course, 580.0)),
            "side": "right",
            "angle_deg": 72.0,
            "length_m": 32.0,
            "width_m": 3.8,
            "surface": "gravel",
            "grade_pct": -1.2,
            "closed_gate": false,
            "label": "Boathouse Slip",
        }),
        json!({
            "at_m": round_1(map_h(course, 5_480.0)),
            "side": "left",
            "angle_deg": 64.0,
            "length_m": 70.0,
            "width_m": 4.4,
            "surface": "gravel",
            "grade_pct": 6.0,
            "closed_gate": true,
            "label": "Upper Shelf Track — Weather Closed",
        }),
    ]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Fjord Shelf",
        "description": "A 14.4 km cold fjord ring: ferry quay, cliff-shelf traverse, Shelf Stair to a turf balcony, rock-tunnel descent, and a quay return.",
        "closed": true,
        "kind": "road",
        "theme": "fjord",
        "mood": "energetic",
        "bots": true,
        "arcade": true,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "water_table_y": WATER_TABLE_Y,
        "catalog": {"builtin": true, "order": 19},
        "records_key": "route:fjord_shelf",
        "badge_id": "fjord_shelf",
        "layout_seed": 41,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": parts.zones,
        "landmarks": parts.landmarks,
        "named_segments": parts.named_segments,
        "cliffs": parts.cliffs,
        "crossings": parts.crossings,
        "rivers": parts.rivers,
        "galleries": parts.galleries,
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
        galleries: &[],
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
    let galleries = build_galleries(&baked_preview);
    let branch_roads = build_branch_roads(&baked_preview);
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        cliffs: &cliffs,
        crossings: &crossings,
        rivers: &rivers,
        galleries: &galleries,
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
    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/fjord_shelf/route.json");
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
