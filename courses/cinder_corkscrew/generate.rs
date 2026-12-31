//! Generate `godot/routes/cinder_corkscrew/route.json`.
//!
//! A 6.7 km volcanic loop: cinder-field approach, corkscrew climb around a
//! cone, crater-rim traverse, and a fast outer-flank descent. The horizontal
//! PLAN, elevation knots, zones, pins, crossing, river, gallery, cliffs, and
//! pack metadata are copied from `docs/courses/cinder-corkscrew.md`.

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const PLAN_LENGTH_M: f64 = 6_724.544;
const CENTERLINE_DRAFT_STEP_M: f64 = 5.0;
const START_X: f64 = 0.0;
const START_Z: f64 = 0.0;
const START_HEADING_RAD: f64 = 0.0;
const HORIZON_BEARING_RAD: f64 = 0.224;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    Arc(f64, f64),
}

/// Horizontal PLAN from the Cinder Corkscrew planning doc. Arc angles are
/// degrees; positive is left. Distances are horizontal metres from the start.
const PLAN: &[Step] = &[
    Step::Line(400.000),
    Step::Arc(320.000, 14.0000),
    Step::Line(228.400),
    Step::Arc(290.000, -18.0000),
    Step::Line(196.800),
    Step::Arc(275.000, 16.0000),
    Step::Line(214.200),
    Step::Arc(305.000, -12.0000),
    Step::Line(188.600),
    Step::Arc(260.000, 18.0000),
    Step::Line(172.400),
    Step::Arc(285.000, -16.0000),
    Step::Line(42.215),
    Step::Arc(268.000, -20.2279),
    Step::Line(152.771),
    Step::Arc(312.000, 18.2279),
    Step::Line(55.870),
    Step::Arc(390.879, 20.4573),
    Step::Arc(252.433, 31.4709),
    Step::Arc(678.542, 11.1308),
    Step::Arc(290.838, 25.0011),
    Step::Arc(482.489, 14.4902),
    Step::Arc(210.140, 32.4437),
    Step::Arc(508.711, 12.5483),
    Step::Arc(292.714, 20.4054),
    Step::Arc(924.645, 6.1984),
    Step::Arc(185.665, 31.1586),
    Step::Arc(289.215, 19.6398),
    Step::Arc(179.663, 30.7390),
    Step::Arc(532.854, -7.7664),
    Step::Arc(140.690, 29.4817),
    Step::Arc(180.000, -95.3988),
    Step::Line(420.000),
    Step::Line(220.000),
    Step::Arc(260.000, -16.0000),
    Step::Line(240.000),
    Step::Arc(230.000, 18.0000),
    Step::Line(260.000),
    Step::Arc(250.000, -14.0000),
    Step::Line(280.000),
    Step::Arc(220.000, 16.0000),
    Step::Line(240.000),
    Step::Arc(200.000, 88.0000),
    Step::Line(36.924),
    Step::Arc(127.411, 86.0000),
    Step::Line(110.980),
];

/// Elevation knots: horizontal PLAN metres and metres above the start line.
const ELEVATION_KNOTS: &[(f64, f64)] = &[
    (0.0, 0.00),
    (200.0, 0.00),
    (400.0, 0.00),
    (800.0, 1.60),
    (1_200.0, 3.80),
    (1_600.0, 6.20),
    (2_000.0, 8.60),
    (2_316.4, 11.20),
    (2_500.0, 20.40),
    (2_700.0, 33.60),
    (2_900.0, 48.20),
    (3_100.0, 63.40),
    (3_300.0, 79.00),
    (3_500.0, 94.80),
    (3_706.5, 111.20),
    (3_778.7, 117.40),
    (3_851.1, 122.80),
    (3_930.0, 127.60),
    (4_010.0, 130.40),
    (4_090.0, 131.80),
    (4_150.8, 132.20),
    (4_230.0, 132.00),
    (4_310.0, 130.80),
    (4_390.0, 128.40),
    (4_570.8, 118.60),
    (4_790.8, 104.20),
    (5_000.0, 90.40),
    (5_200.0, 77.20),
    (5_435.7, 62.40),
    (5_650.0, 49.60),
    (5_850.0, 38.20),
    (6_078.2, 26.40),
    (6_180.0, 20.80),
    (6_280.0, 14.60),
    (6_360.0, 9.20),
    (6_420.0, 5.00),
    (6_470.0, 2.20),
    (6_510.0, 0.80),
    (6_540.0, 0.20),
    (6_574.0, 0.00),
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
            id: "cinder_launch",
            start_h: 0.0,
            end_h: 400.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.45,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "cinder_approach",
            start_h: 400.0,
            end_h: 2_316.4,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.70,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "corkscrew_coil",
            start_h: 2_316.4,
            end_h: 3_706.5,
            enclosure: "open-left",
            cut_side: "right",
            scatter_density: 0.55,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "crater_rim",
            start_h: 3_706.5,
            end_h: 3_851.1,
            enclosure: "canyon-cut",
            cut_side: "both",
            scatter_density: 0.35,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "rim_release",
            start_h: 3_851.1,
            end_h: 4_010.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.40,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "rim_crest",
            start_h: 4_010.0,
            end_h: 4_180.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.35,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "rim_overlook",
            start_h: 4_180.0,
            end_h: 4_310.0,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.35,
            crowds: "low",
            furniture: "parapet",
        },
        ZoneSpec {
            id: "flank_descent",
            start_h: 4_310.0,
            end_h: 6_078.2,
            enclosure: "open-right",
            cut_side: "left",
            scatter_density: 0.60,
            crowds: "none",
            furniture: "none",
        },
        ZoneSpec {
            id: "field_return",
            start_h: 6_078.2,
            end_h: 6_574.0,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.65,
            crowds: "low",
            furniture: "none",
        },
        ZoneSpec {
            id: "cinder_finish",
            start_h: 6_574.0,
            end_h: PLAN_LENGTH_M,
            enclosure: "open",
            cut_side: "none",
            scatter_density: 0.45,
            crowds: "low",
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
        // Act 1 launch: volcanic cone flank weenie in the forward sightline and trailhead cairn.
        ("cinder_cone", 160.0, "right", 44.0, 28.0),
        ("rim_cairn", 360.0, "right", 12.0, 8.0),
        // Act 2 approach across the cinder ash field toward the cone toe.
        ("cinder_field", 1_200.0, "left", 22.0, 16.0),
        ("cinder_blocks", 1_860.0, "left", 16.0, 12.0),
        // Act 3 corkscrew coil: cone-toe hero on rider-right, saddle-level scoria outcrops
        // and survey cairns along the open outer rim on rider-left (never hidden +18 m atop cliffs).
        ("cinder_cone", 2_400.0, "right", 42.0, 28.0),
        ("rim_cairn", 2_650.0, "left", 12.0, 8.0),
        ("cinder_blocks", 2_900.0, "left", 15.0, 12.0),
        ("rim_cairn", 3_230.0, "left", 12.0, 8.0),
        ("cinder_blocks", 3_460.0, "left", 15.0, 12.0),
        // Act 4 crater rim release (past the 3 712–3 776 m tunnel and post-tunnel cliff taper)
        // and summit crest reward at saddle level.
        ("crater_rim", 3_920.0, "right", 18.0, 18.0),
        ("crater_rim", 4_155.0, "left", 20.0, 22.0),
        ("rim_cairn", 4_205.0, "right", 12.0, 8.0),
        // Act 5–6 flank descent (saddle-level scoria outcrop on right shoulder, open ash-field
        // hero past the descent cliff taper) and finish milestone.
        ("cinder_blocks", 4_800.0, "right", 15.0, 12.0),
        ("cinder_field", 5_850.0, "left", 22.0, 16.0),
        ("sign", 6_500.0, "right", 12.0, 4.0),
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
            "id": "cinder_launch_sprint",
            "name": "Cinder Launch Sprint",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 80.0)),
            "end_m": round_1(map_h(course, 380.0)),
        }),
        json!({
            "id": "cinder_corkscrew",
            "name": "Cinder Corkscrew",
            "kind": "climb",
            "start_m": round_1(map_h(course, 2_316.4)),
            "end_m": round_1(map_h(course, 4_150.8)),
            "category": "Cat 3",
        }),
        json!({
            "id": "flank_dash",
            "name": "Flank Dash",
            "kind": "sprint",
            "start_m": round_1(map_h(course, 5_200.0)),
            "end_m": round_1(map_h(course, 5_650.0)),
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
        // Corkscrew coil (rider-right cone flank): broken into three varied volcanic
        // escarpment buttresses with wider natural slope runs (`9–12 m` instead of a sheer
        // 3 m wall) and recessed scoria chutes between them, stopping cleanly before the
        // 3 712 m rock-tunnel portal + 16 m along-road taper.
        CliffSpec {
            side: "right",
            start_h: 2_325.0,
            length_h: 475.0,
            toe_m: 7.8,
            crest_m: 19.5,
            crest_height_m: 16.5,
            slope_limit: 20.0,
            fade_m: 44.0,
        },
        CliffSpec {
            side: "right",
            start_h: 2_860.0,
            length_h: 495.0,
            toe_m: 7.4,
            crest_m: 16.5,
            crest_height_m: 22.0,
            slope_limit: 20.0,
            fade_m: 50.0,
        },
        CliffSpec {
            side: "right",
            start_h: 3_415.0,
            length_h: 273.0,
            toe_m: 7.6,
            crest_m: 18.0,
            crest_height_m: 19.0,
            slope_limit: 20.0,
            fade_m: 46.0,
        },
        // Crater rim wall right after the 3 776 m tunnel exit portal, before the open crest.
        CliffSpec {
            side: "right",
            start_h: 3_796.0,
            length_h: 94.0,
            toe_m: 7.6,
            crest_m: 17.5,
            crest_height_m: 16.0,
            slope_limit: 20.0,
            fade_m: 42.0,
        },
        // Outer-flank descent (north volcanic wall on rider-left): two varied escarpment
        // ridges separated by a weathered ash draw, starting past the upper wash bridge
        // and fading before the 5 850 m cinder_field.
        CliffSpec {
            side: "left",
            start_h: 4_375.0,
            length_h: 575.0,
            toe_m: 7.8,
            crest_m: 19.0,
            crest_height_m: 17.0,
            slope_limit: 20.0,
            fade_m: 46.0,
        },
        CliffSpec {
            side: "left",
            start_h: 5_040.0,
            length_h: 670.0,
            toe_m: 8.2,
            crest_m: 21.5,
            crest_height_m: 13.5,
            slope_limit: 20.0,
            fade_m: 48.0,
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
    // Native single-span 11.6 m `pp_bridge` stone-arch decks (`DECK_H = 2.15 m`) over
    // `cinder_wash` on the upper descent and lower approach, with `drop_m = 2.3 m` so
    // the stone abutments seat cleanly into the wash banks without floating.
    let specs: &[(f64, f64, f64)] = &[(1_690.2, 11.6, 2.3), (4_320.2, 11.6, 2.3)];
    specs
        .iter()
        .map(|&(start_h, length_h, drop_m)| {
            let (start_m, length_m) = mapped_span(course, start_h, length_h);
            json!({
                "start_m": round_1(start_m),
                "length_m": round_1(length_m),
                "drop_m": drop_m,
                "style": "stone-arch",
                "surface": "smooth",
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

fn build_rivers(course: &Course) -> Vec<Value> {
    let lower_mid = map_h(course, 1_690.2 + 11.6 * 0.5);
    let upper_mid = map_h(course, 4_320.2 + 11.6 * 0.5);
    let lp = course.position_at(lower_mid);
    let up = course.position_at(upper_mid);
    let ux = round_1(f64::from(up[0]));
    let uz = round_1(f64::from(up[2]));
    let lx = round_1(f64::from(lp[0]));
    let lz = round_1(f64::from(lp[2]));
    vec![json!({
        "id": "cinder_wash",
        "width_m": 6.0,
        "depth_m": 1.2,
        "points": [
            // Starts high on the north volcanic flank, crosses dead-centre under the upper
            // descent bridge across a gentle apron so river smoothing keeps water flush with
            // the stone-arch piers (`DECK_H = 2.15 m`), cascades down the flank under the
            // lower approach bridge, and leaves south across the cinder plain.
            river_point(ux + 72.0, uz + 128.0, 136.00),
            river_point(ux + 34.0, uz + 64.0, 131.50),
            river_point(ux, uz + 12.0, 128.60),
            river_point(ux, uz, 128.15),
            river_point(ux + 0.3, uz - 16.0, 127.40),
            river_point(0.5 * (ux + lx), uz - 68.0, 68.00),
            river_point(lx, lz, 4.50),
            river_point(lx + 3.0, lz - 81.5, 2.20),
            river_point(lx + 7.0, lz - 171.5, 1.20),
            river_point(lx + 11.0, lz - 291.5, 0.60),
            river_point(lx + 15.0, lz - 431.5, 0.20),
            river_point(lx + 19.0, lz - 591.5, 0.00),
        ],
    })]
}

fn build_galleries(course: &Course) -> Vec<Value> {
    // Sit the full 64 m rock-tunnel cleanly inside Step 30 (`3 706.5..3 778.7 m`,
    // gentle `R = 532.9 m` arc) instead of spilling onto the sharper `R = 140.7 m` bend.
    let (start_m, length_m) = mapped_span(course, 3_712.0, 64.0);
    vec![json!({
        "start_m": round_1(start_m),
        "length_m": round_1(length_m),
        "kind": "rock-tunnel",
        "open_side": "right",
    })]
}

fn course_json(built: &Built, centerline: &[[f64; 3]], parts: &CourseParts<'_>) -> Value {
    json!({
        "name": "Cinder Corkscrew",
        "description": "A 6.7 km volcanic loop: cinder-field approach, corkscrew climb around a cone, crater-rim traverse, and a fast outer-flank descent.",
        "closed": true,
        "kind": "road",
        "theme": "volcanic",
        "mood": "energetic",
        "bots": false,
        "arcade": true,
        "horizon_bearing_rad": HORIZON_BEARING_RAD,
        "catalog": {"builtin": true, "order": 21},
        "records_key": "route:cinder_corkscrew",
        "badge_id": "cinder_corkscrew",
        "layout_seed": 61,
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
    let rivers = build_rivers(&baked_preview);
    let galleries = build_galleries(&baked_preview);
    let parts = CourseParts {
        zones: &zones,
        landmarks: &landmarks,
        named_segments: &named_segments,
        cliffs: &cliffs,
        crossings: &crossings,
        rivers: &rivers,
        galleries: &galleries,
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
        .join("../godot/routes/cinder_corkscrew/route.json");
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
