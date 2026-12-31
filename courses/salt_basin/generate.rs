//! Generate `godot/routes/salt_basin/route.json`.
//!
//! A 19.2 km desert playa tempo loop: luminous salt flats, a dry lake,
//! distant mesas, one mesa-shelf kicker, and a sweeping return. The
//! horizontal PLAN, elevation knots, zones, pins, cliffs, named segments,
//! and pack metadata are copied from `docs/courses/salt-basin.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 19_240.0;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Salt Basin planning doc. Arc angles are degrees;
/// positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(400.000),
    Step::Arc(320.0, 14.0),
    Step::Line(912.221),
    Step::Arc(340.0, -16.0),
    Step::Line(349.836),
    Step::Arc(300.0, 18.0),
    Step::Line(1_025.474),
    Step::Arc(310.0, -14.0),
    Step::Line(347.390),
    Step::Arc(380.0, 110.0),
    Step::Line(1_820.000),
    Step::Arc(330.0, -20.0),
    Step::Line(432.185),
    Step::Arc(300.0, 24.0),
    Step::Line(547.973),
    Step::Arc(320.0, -18.0),
    Step::Line(607.587),
    Step::Arc(290.0, 16.0),
    Step::Line(666.838),
    Step::Arc(400.0, 112.0),
    Step::Line(593.031),
    Step::Arc(260.0, -28.0),
    Step::Line(437.815),
    Step::Arc(240.0, 34.0),
    Step::Line(378.108),
    Step::Arc(250.0, -26.0),
    Step::Line(447.448),
    Step::Arc(230.0, 32.0),
    Step::Line(358.684),
    Step::Arc(270.0, -20.0),
    Step::Line(417.124),
    Step::Arc(300.0, -32.0),
    Step::Line(474.927),
    Step::Arc(200.0, 16.0),
    Step::Arc(108.0, 38.0),
    Step::Arc(200.0, 16.0),
    Step::Line(408.917),
    Step::Arc(280.0, -22.0),
    Step::Line(468.055),
    Step::Arc(260.0, 18.0),
    Step::Line(527.596),
    Step::Arc(250.0, -20.0),
    Step::Line(462.688),
    Step::Arc(270.0, 16.0),
    Step::Line(403.995),
    Step::Arc(360.0, 108.0),
    Step::Line(498.668),
    Step::Arc(300.0, -18.0),
    Step::Line(384.861),
    Step::Arc(310.0, 20.0),
    Step::Line(444.196),
    Step::Arc(290.0, -16.0),
    Step::Line(362.785),
    Step::Arc(300.0, 18.0),
    Step::Line(420.000),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (200.0, 0.00),
    (420.0, 0.00),
    (700.0, 1.10),
    (980.0, 2.20),
    (1_340.0, 3.70),
    (1_720.0, 5.40),
    (2_100.0, 7.10),
    (2_480.0, 8.80),
    (2_860.0, 10.40),
    (3_120.0, 9.20),
    (3_378.1, 8.10),
    (3_740.0, 6.70),
    (4_107.6, 5.40),
    (4_520.0, 7.00),
    (4_940.0, 8.60),
    (5_330.0, 10.50),
    (5_720.0, 12.40),
    (6_120.0, 10.80),
    (6_475.0, 9.20),
    (6_850.0, 11.00),
    (7_249.1, 12.90),
    (7_550.0, 14.00),
    (7_937.7, 15.10),
    (8_270.0, 15.95),
    (8_604.6, 16.80),
    (9_000.0, 17.60),
    (9_386.5, 18.40),
    (9_780.0, 17.05),
    (10_106.6, 15.70),
    (10_544.4, 17.15),
    (11_064.9, 18.60),
    (11_350.0, 17.40),
    (11_754.2, 16.20),
    (12_112.9, 15.30),
    (12_207.2, 14.40),
    (12_624.3, 13.20),
    (12_791.9, 12.00),
    (13_080.0, 24.00),
    (13_322.6, 41.20),
    (13_450.1, 50.00),
    (13_859.0, 78.40),
    (13_966.5, 85.60),
    (14_434.6, 112.00),
    (14_516.3, 116.40),
    (14_640.0, 121.20),
    (14_720.0, 125.00),
    (14_800.0, 128.40),
    (14_880.0, 131.20),
    (14_940.0, 133.60),
    (15_000.0, 135.40),
    (15_040.0, 136.00),
    (15_131.1, 135.70),
    (15_280.0, 134.60),
    (15_440.0, 132.80),
    (15_669.2, 129.40),
    (15_870.0, 124.20),
    (16_073.2, 118.40),
    (16_410.0, 107.20),
    (16_751.8, 96.20),
    (17_000.0, 84.60),
    (17_250.5, 72.40),
    (17_500.0, 61.00),
    (17_729.6, 50.10),
    (18_000.0, 39.40),
    (18_282.0, 28.60),
    (18_500.0, 20.20),
    (18_725.8, 12.40),
    (18_820.0, 8.60),
    (18_920.0, 4.80),
    (19_000.0, 2.20),
    (19_070.0, 0.40),
    (19_100.0, 0.00),
    (19_240.0, 0.00),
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
    // Right-handed Y-up sides: starting at (0, 0) heading +X places the
    // interior dry salt pan (+Z) on the rider's RIGHT (`open-right`) and the
    // outer desert mesa rim / Mesa Shelf wall on the rider's LEFT (`cut_side: "left"`).
    let specs: &[(&str, f64, f64, &str, &str, f64, &str)] = &[
        ("pan_launch", 0.0, 420.0, "open", "none", 0.40, "none"),
        (
            "south_shore",
            420.0,
            3_378.1,
            "open-right",
            "left",
            0.45,
            "none",
        ),
        (
            "east_tempo",
            3_378.1,
            8_604.6,
            "open-right",
            "left",
            0.40,
            "none",
        ),
        (
            "north_shore",
            8_604.6,
            12_791.9,
            "open-right",
            "left",
            0.45,
            "none",
        ),
        (
            "mesa_toe",
            12_791.9,
            13_266.8,
            "open-right",
            "left",
            0.55,
            "none",
        ),
        (
            "mesa_climb",
            13_266.8,
            14_516.3,
            "open-right",
            "left",
            0.50,
            "none",
        ),
        (
            "crest_lead",
            14_516.3,
            14_960.0,
            "open",
            "none",
            0.40,
            "none",
        ),
        (
            "crest_balcony",
            14_960.0,
            15_160.0,
            "open-right",
            "left",
            0.35,
            "parapet",
        ),
        (
            "crest_release",
            15_160.0,
            15_669.2,
            "open",
            "none",
            0.40,
            "none",
        ),
        (
            "shelf_descent",
            15_669.2,
            16_751.8,
            "open-right",
            "left",
            0.50,
            "none",
        ),
        (
            "south_return",
            16_751.8,
            18_820.0,
            "open-right",
            "left",
            0.50,
            "none",
        ),
        (
            "pan_finish",
            18_820.0,
            19_240.000,
            "open",
            "none",
            0.40,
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
    // Right-handed Y-up sides: `right` is the interior dry salt pan shore;
    // `left` is the outer desert mesa rim / Mesa Shelf wall.
    let specs: &[(&str, f64, &str, f64, f64)] = &[
        ("desert_watertower", 180.0, "left", 22.0, 16.0),
        ("playa_cairn", 1_200.0, "right", 16.0, 8.0),
        ("playa_cairn", 1_800.0, "right", 16.0, 8.0),
        ("cactus_b", 2_400.0, "left", 18.0, 10.0),
        // SE corner pan-edge survey cairn keeps the east-tempo launch inside
        // the 120 s ride-time pacing target.
        ("playa_cairn", 3_850.0, "right", 16.0, 8.0),
        ("cactus", 4_420.0, "left", 16.0, 10.0),
        ("desert_windmill", 5_000.0, "right", 22.0, 14.0),
        ("cactus", 5_500.0, "left", 16.0, 10.0),
        ("playa_cairn", 6_450.0, "right", 16.0, 8.0),
        ("cactus_b", 7_400.0, "left", 18.0, 10.0),
        ("playa_cairn", 8_020.0, "right", 16.0, 8.0),
        ("cactus", 9_180.0, "left", 16.0, 10.0),
        ("salt_works", 9_800.0, "right", 22.0, 16.0),
        ("abandoned_well", 10_900.0, "right", 16.0, 8.0),
        ("temple", 11_800.0, "vista", 48.0, 22.0),
        ("cactus", 12_500.0, "left", 16.0, 10.0),
        ("playa_cairn", 13_600.0, "right", 16.0, 8.0),
        // Mid-wall overlook survey cairn keeps the +7% Mesa Shelf climb inside
        // the 120 s ride-time pacing target.
        ("playa_cairn", 13_840.0, "right", 16.0, 8.0),
        ("cactus", 14_080.0, "left", 16.0, 10.0),
        ("playa_cairn", 14_420.0, "right", 16.0, 8.0),
        ("ruin", 15_080.0, "left", 28.0, 18.0),
        ("playa_cairn", 17_600.0, "right", 16.0, 8.0),
        ("cactus_b", 18_400.0, "left", 18.0, 10.0),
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
            "id": "playa_launch_sprint",
            "name": "Playa Launch Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 40.0)),
            "end_m": round_1(map_h(course, 360.0)),
        }),
        json!({
            "id": "mesa_shelf",
            "name": "Mesa Shelf",
            "kind": "climb",
            "start_m": round_1(map_h(course, 12_791.9)),
            "end_m": round_1(map_h(course, 15_040.0)),
            "category": "Cat 3",
        }),
        json!({
            "id": "basin_finish_sprint",
            "name": "Basin Finish Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 18_820.0)),
            "end_m": round_1(map_h(course, 19_200.0)),
        }),
    ]
}

fn build_cliffs(course: &Course) -> Vec<Value> {
    let specs: &[(f64, f64, f64, f64, f64)] = &[
        (13_080.0, 1_360.0, 8.2, 14.5, 15.0),
        (15_669.2, 404.0, 8.0, 13.0, 13.0),
    ];
    specs
        .iter()
        .map(|&(start_h, length_h, toe_m, crest_m, crest_height_m)| {
            let start_m = map_h(course, start_h);
            let end_m = map_h(course, start_h + length_h);
            json!({
                "start_m": round_1(start_m),
                "length_m": round_1((end_m - start_m).max(8.0)),
                "side": "left",
                "toe_m": toe_m,
                "crest_m": crest_m,
                "crest_height_m": crest_height_m,
                "slope_limit": 20.0,
                "fade_m": 36.0,
            })
        })
        .collect()
}

fn build_surfaces(course: &Course) -> Vec<Value> {
    // Tire-tracked salt-flats surface only where the route rides out over the
    // dry salt pan (launch, south shore, east tempo, north shore, and pan finish).
    // The Mesa Shelf climb, 136 m crest, and sweeping descent (12 791.9..18 820 m)
    // stay weathered desert asphalt.
    let pan_end = round_1(map_h(course, 12_791.9));
    let finish_start = round_1(map_h(course, 18_820.0));
    let lap_end = (course.length_m() * 100.0).floor() / 100.0;
    vec![
        json!({
            "start_m": 0.0,
            "length_m": pan_end,
            "surface": "salt-flat",
        }),
        json!({
            "start_m": finish_start,
            "length_m": round_1((lap_end - finish_start).max(1.0)),
            "surface": "salt-flat",
        }),
    ]
}

fn course_json(
    built: &Built,
    centerline: &[[f64; 3]],
    zones: &[Value],
    landmarks: &[Value],
    named_segments: &[Value],
    cliffs: &[Value],
    surfaces: &[Value],
) -> Value {
    json!({
        "name": "Salt Basin",
        "description": "A 19.2 km desert playa tempo loop: luminous salt flats, a dry lake, distant mesas, one mesa-shelf kicker, and a sweeping return.",
        "closed": true,
        "kind": "road",
        "theme": "salt",
        "mood": "cruising",
        "bots": false,
        "arcade": true,
        "horizon_bearing_rad": 0.285,
        "catalog": {"builtin": true, "order": 17},
        "records_key": "route:salt_basin",
        "badge_id": "salt_basin",
        "layout_seed": 53,
        "start": {"x": START_X, "z": START_Z, "heading_rad": START_HEADING_RAD},
        "segments": built.segments,
        "centerline": centerline,
        "zones": zones,
        "landmarks": landmarks,
        "named_segments": named_segments,
        "cliffs": cliffs,
        "surfaces": surfaces,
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
    let draft_json = course_json(&built, &draft, &[], &[], &[], &[], &[]);
    let draft_course = Course::from_str(&draft_json.to_string())?;
    let zones = build_zones(&draft_course);
    let landmarks = build_landmarks(&draft_course);
    let named_segments = build_named_segments(&draft_course);
    let cliffs = build_cliffs(&draft_course);
    let surfaces = build_surfaces(&draft_course);
    let value = course_json(
        &built,
        &draft,
        &zones,
        &landmarks,
        &named_segments,
        &cliffs,
        &surfaces,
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
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/salt_basin/route.json");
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
