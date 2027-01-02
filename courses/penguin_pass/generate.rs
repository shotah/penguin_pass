//! Generate `godot/routes/penguin_pass/route.json`.
//!
//! The flagship 16.5 km high-density alpine grand tour closed loop:
//!   Act 1: Bilateral Swiss Alpine Resort Village, Wooden Creek Bridge over a real creek,
//!          flowing green meadow S-bends, and Swiss hay barn
//!   Act 2: Winding pine forest gorge climb opening onto Stone Viaduct 1 breather balcony
//!   Act 3: Stacked pass climb with two varied compound-eased signature hairpins, cliffside
//!          chapel, gondola terminal, snowline transition (`snow-fence` / `snow-poles`),
//!          72 m Avalanche Gallery, Stone Viaduct 2, and steep 10.6% summit kick
//!   Act 4: Snowy "Col du Pingouin" high-alpine summit ridge (~635 m, >= 180 m saddle breather,
//!          pass obelisk plaza, alpine refuge hut, and winter-closed glacier spur)
//!   Act 5: Fast carving canyon descent, 64 m Carved Stone Rock Tunnel, eased canyon horseshoe,
//!          and Gorge Stone Viaduct 3
//!   Act 6: Valley meadow sweep past a second hay barn into the bilateral Resort Village finish
//!
//! Straights and circular arcs keep radii exact; two orthogonal split closure straights
//! close the loop analytically to sub-millimetre precision while keeping every contiguous
//! straight under 380 m and fitting the 3D centerline to `16_500` m.

mod branches;
mod elevation;
mod features;
mod landmarks;
mod signs;
mod zones;

use std::env;
use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{
    Course, MAX_SPEED_MPS, Ride, acceleration_mps2, bake_centerline_into_route, lint_course,
    route_json_text,
};
use serde_json::{Value, json};

use crate::elevation::{Span, balance, print_spans};
use crate::features::{
    build_cliffs, build_crossings, build_galleries, build_named_segments, build_rivers,
    report_crossings, report_galleries,
};

const MIN_PLAN_CLEARANCE_220_M: f64 = 115.0;
const MIN_DISTINCT_LEG_CLEARANCE_M: f64 = 130.0;
const TARGET_LENGTH_M: f64 = 16_500.0;
const TARGET_ASCENT_MIN: f64 = 620.0;
const TARGET_ASCENT_MAX: f64 = 680.0;
const MAX_STRAIGHT_CAP_M: f64 = 400.0;

#[derive(Clone, Copy)]
enum Step {
    /// Straight segment scaled by `k`.
    Line(f64),
    /// Straight segment whose length stays fixed (unscaled by `k`).
    FixedLine(f64),
    /// Split first closure straight (heading 0 deg East) so no straight exceeds ~380 m.
    ClosureA(f64),
    /// Split second closure straight (heading -90 deg South, orthogonal to ClosureA).
    ClosureB(f64),
    /// Circular arc with fixed alpine radius (metres) and signed turn (degrees).
    Arc(f64, f64),
    /// Named horizontal distance marker.
    Mark(&'static str),
}

/// Organic 16.5 km high-density alpine grand-tour plan.
///
/// Heading starts at 180 deg (-X, West) framing Mount Penguin dead-ahead and turns a net
/// -360 deg back to 180 deg:
///   Act 1: -35 + 32 - 70 - 22 = -95 deg                                 (180 -> 85)
///   Act 2: +38 - 80 + 68 - 76 - 35 + 55 - 20 = -50 deg                  (85 -> 35)
///   Act 3: +28 + 122 - 40 + 20 - 140 - 25 + 26 - 26 - 28 + 28 = -35 deg (35 -> 0)
///   Act 4: +24 - 24 - 34 + 34 - 35 - 30 = -65 deg                       (0 -> -65)
///   Act 5: +30 - 55 + 28 - 28 - 104 + 88 - 48 + 38 - 49 = -100 deg      (-65 -> -165)
///   Act 6: +34 - 58 + 32 - 23 = -15 deg                                 (-165 -> -180)
///   Total: -95 - 50 - 35 - 65 - 100 - 15 = -360 deg.
const PLAN: &[Step] = &[
    // --- Act 1: Bilateral Resort Village & Meadow Creek (~0.0 - 1.35 km) ---
    Step::FixedLine(275.0), // Village start straight (wraps with 95 m finish = 370 m)
    Step::Arc(240.0, -35.0),
    Step::Line(75.0),
    Step::Mark("flat1_end"),
    Step::Arc(200.0, 32.0),
    Step::Line(180.0),
    Step::Arc(210.0, -18.0),
    Step::Arc(105.0, -34.0),
    Step::Arc(210.0, -18.0),
    Step::Line(125.0),
    Step::Mark("climb_start"),
    Step::Arc(250.0, -22.0),
    Step::Line(145.0),
    // --- Act 2: Pine Forest Gorge & Mid-Climb Stone Viaduct 1 (~1.35 - 4.4 km) ---
    Step::Arc(210.0, 38.0),
    Step::Line(270.0),
    Step::Arc(190.0, -18.0),
    Step::Arc(92.0, -44.0),
    Step::Arc(190.0, -18.0),
    Step::Line(300.0),
    Step::Mark("pitch1_end"),
    Step::Arc(210.0, 16.0),
    Step::Arc(100.0, 36.0),
    Step::Arc(210.0, 16.0),
    Step::Line(215.0),
    Step::Arc(200.0, -18.0),
    Step::Arc(95.0, -40.0),
    Step::Arc(200.0, -18.0),
    Step::Line(310.0),
    Step::Arc(210.0, -35.0),
    Step::Line(185.0),
    Step::Mark("breather_start"),
    Step::Arc(215.0, 55.0),
    Step::Mark("viaduct1_start"),
    Step::FixedLine(235.0), // Mid-climb balcony & Stone Viaduct 1
    Step::Mark("viaduct1_end"),
    Step::Arc(230.0, -20.0),
    Step::Line(115.0),
    Step::Mark("breather_end"),
    // --- Act 3: Stacked Pass Climb, Hairpins, Chapel, Gondola, Avalanche Gallery & Viaduct 2 ---
    Step::Line(255.0),
    Step::Arc(205.0, 28.0),
    Step::Line(295.0),
    Step::Mark("hairpin1_start"),
    // Signature Pass Hairpin 1: smooth 3-arc compound easement (165 -> 68 -> 165 m, +122 deg)
    Step::Arc(165.0, 16.0),
    Step::Arc(68.0, 90.0),
    Step::Arc(165.0, 16.0),
    Step::Mark("hairpin1_end"),
    Step::Line(295.0), // Cliffside alpine chapel bluff
    Step::Arc(220.0, -40.0),
    Step::Line(265.0),
    Step::Arc(250.0, 20.0),
    Step::Line(300.0), // Gondola terminal & winter-closed lift access spur
    Step::Mark("hairpin2_start"),
    // Signature Pass Hairpin 2: varied radius & angle (185 -> 74 -> 185 m, -140 deg)
    Step::Arc(185.0, -19.0),
    Step::Arc(74.0, -102.0),
    Step::Arc(185.0, -19.0),
    Step::Mark("hairpin2_end"),
    Step::Line(245.0), // Snowline transition
    Step::Arc(220.0, 28.0),
    Step::Line(190.0),
    Step::Arc(220.0, -53.0), // Heading 0 deg East onto snowy Avalanche Gallery shelf!
    Step::Mark("avalanche_straight_start"),
    Step::FixedLine(275.0), // 72 m Avalanche Gallery shelf (~7.4 km, in alpine snow!)
    Step::Mark("avalanche_straight_end"),
    Step::Arc(210.0, 26.0),
    Step::Line(175.0),
    Step::Arc(230.0, -26.0),
    Step::Mark("viaduct2_start"),
    Step::FixedLine(215.0), // High gorge balcony & Stone Viaduct 2 (~8.0 km)
    Step::Mark("viaduct2_end"),
    Step::Mark("kick_start"),
    Step::Arc(205.0, -28.0),
    Step::Line(205.0),
    Step::Arc(205.0, 28.0),
    Step::FixedLine(190.0), // Steep 10.8% summit kick up to Col du Pingouin Saddle (~8.6 km)
    Step::Mark("ridge_start"),
    // --- Act 4: Snowy "Col du Pingouin" High-Alpine Summit Ridge ---
    Step::Arc(220.0, 24.0), // Curved saddle breather (no straight ruler!)
    Step::Arc(220.0, -24.0),
    Step::ClosureA(0.42), // Heading 0 deg East — first piece of analytical X closure
    Step::Arc(210.0, -34.0),
    Step::Line(90.0), // Closed Glacier Road spur
    Step::Arc(210.0, 34.0),
    Step::ClosureA(0.58), // Heading 0 deg East — second piece of analytical X closure
    Step::Arc(210.0, -35.0),
    Step::Line(85.0),
    Step::Arc(215.0, -30.0),
    Step::Mark("descent_start"),
    // --- Act 5: Fast Carving Canyon Descent, Rock Tunnel & Gorge Viaduct 3 ---
    Step::Line(215.0),
    Step::Arc(220.0, 62.0), // Sweeps E (-3 deg) for canyon vista & longer descent
    Step::Line(265.0),
    Step::Arc(220.0, -28.0),
    Step::Line(210.0),
    Step::Mark("desc_chute1_end"),
    Step::Arc(210.0, -59.0), // Heading -90 deg South
    Step::ClosureB(0.30),    // Heading -90 deg South — first third of analytical Z closure
    Step::Arc(240.0, 28.0),
    Step::Mark("tunnel_straight_start"),
    Step::FixedLine(265.0), // 64 m Carved Stone Rock Tunnel
    Step::Mark("tunnel_straight_end"),
    Step::Arc(240.0, -28.0),
    Step::ClosureB(0.36), // Heading -90 deg South — second third of analytical Z closure
    Step::Arc(250.0, -22.0),
    Step::Arc(250.0, 22.0),
    Step::ClosureB(0.34), // Heading -90 deg South — final third of analytical Z closure
    Step::Mark("desc_ease_start"),
    // Sweeping canyon horseshoe (200 -> 88 -> 200 m, -104 deg)
    Step::Arc(200.0, -18.0),
    Step::Arc(88.0, -68.0),
    Step::Arc(200.0, -18.0),
    Step::Line(190.0),
    Step::Arc(210.0, 18.0),
    Step::Arc(98.0, 52.0),
    Step::Arc(210.0, 18.0),
    Step::Mark("desc_ease_end"),
    Step::Mark("viaduct3_start"),
    Step::FixedLine(285.0), // Gorge Stone Viaduct 3 shelf
    Step::Mark("viaduct3_end"),
    Step::Arc(240.0, -56.0),
    Step::Line(195.0),
    // Carving lower-canyon S-loop arching North (net 0 deg: -64 + 128 - 64 = 0 deg, compound eased!)
    Step::Arc(200.0, -64.0),
    Step::Line(155.0),
    Step::Arc(200.0, 20.0),
    Step::Arc(96.0, 88.0),
    Step::Arc(200.0, 20.0),
    Step::Line(145.0),
    Step::Arc(200.0, -64.0),
    Step::Line(185.0), // Side-Valley Road spur
    Step::Arc(230.0, 26.0),
    Step::Line(205.0),
    Step::Arc(220.0, -29.0),
    Step::Line(215.0),
    Step::Mark("desc_chute2_end"),
    // --- Act 6: Valley Meadow Sweep & Bilateral Resort Village Finish ---
    Step::Arc(250.0, 8.0),
    Step::Line(235.0), // Second hay barn meadow
    Step::Arc(220.0, -32.0),
    Step::Line(245.0), // Village Bypass spur
    Step::Arc(240.0, 32.0),
    Step::Line(210.0),
    Step::Arc(260.0, -23.0),
    Step::Mark("flat2_start"),
    Step::FixedLine(95.0), // Wraps into 275 m launch straight = 370 m total
    Step::Mark("end"),
];

pub struct Built {
    pub segments: Vec<Value>,
    pub pieces: Vec<Piece>,
    pub marks: Vec<(&'static str, f64)>,
    pub total_h: f64,
    pub end_x: f64,
    pub end_z: f64,
    pub end_heading: f64,
    pub heading_a: f64,
    pub heading_b: f64,
}

impl Built {
    pub fn mark(&self, name: &str) -> Result<f64, String> {
        self.marks
            .iter()
            .find(|(n, _)| *n == name)
            .map(|(_, s)| *s)
            .ok_or_else(|| format!("missing plan mark '{name}'"))
    }
}

pub struct Piece {
    pub is_arc: bool,
    pub s0: f64,
    pub length: f64,
}

struct Builder {
    x: f64,
    z: f64,
    heading: f64,
    s: f64,
    segments: Vec<Value>,
    pieces: Vec<Piece>,
    marks: Vec<(&'static str, f64)>,
}

impl Builder {
    fn start_west() -> Self {
        Self {
            x: 0.0,
            z: 0.0,
            heading: PI,
            s: 0.0,
            segments: Vec::new(),
            pieces: Vec::new(),
            marks: Vec::new(),
        }
    }

    fn mark(&mut self, name: &'static str) {
        self.marks.push((name, self.s));
    }

    fn line(&mut self, length: f64) {
        if length <= 0.0 {
            return;
        }
        self.segments.push(json!({
            "type": "line",
            "length_m": length,
        }));
        self.pieces.push(Piece {
            is_arc: false,
            s0: self.s,
            length,
        });
        self.x += length * self.heading.cos();
        self.z += length * self.heading.sin();
        self.s += length;
    }

    fn arc(&mut self, radius: f64, angle: f64) {
        self.segments.push(json!({
            "type": "arc",
            "radius_m": radius,
            "angle_rad": angle,
        }));
        self.pieces.push(Piece {
            is_arc: true,
            s0: self.s,
            length: radius * angle.abs(),
        });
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

fn build_plan(k: f64, len_a: f64, len_b: f64) -> Built {
    let mut b = Builder::start_west();
    let mut heading_a = 0.0;
    let mut heading_b = 0.0;
    let total_arcs = PLAN
        .iter()
        .filter(|step| matches!(step, Step::Arc(_, _)))
        .count();
    let mut seen_arcs = 0usize;
    let mut angle_sum = 0.0;

    for &step in PLAN {
        match step {
            Step::Line(len) => b.line(len * k),
            Step::FixedLine(len) => b.line(len),
            Step::ClosureA(frac) => {
                heading_a = b.heading;
                b.line(len_a * frac);
            }
            Step::ClosureB(frac) => {
                heading_b = b.heading;
                b.line(len_b * frac);
            }
            Step::Arc(radius, deg) => {
                seen_arcs += 1;
                let angle = if seen_arcs == total_arcs {
                    // Close heading to -TAU to machine precision.
                    -TAU - angle_sum
                } else {
                    deg.to_radians()
                };
                angle_sum += angle;
                b.arc(radius, angle);
            }
            Step::Mark(name) => b.mark(name),
        }
    }

    Built {
        segments: b.segments,
        pieces: b.pieces,
        marks: b.marks,
        total_h: b.s,
        end_x: b.x,
        end_z: b.z,
        end_heading: b.heading,
        heading_a,
        heading_b,
    }
}

fn angle_diff(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(TAU);
    if d > PI { d - TAU } else { d }
}

fn solve_closure(k: f64) -> Result<(f64, f64), String> {
    let probe = build_plan(k, 0.0, 0.0);
    let heading_err = angle_diff(probe.end_heading, PI).abs();
    if heading_err > 1e-9 {
        return Err(format!(
            "plan heading does not close: err {heading_err} rad"
        ));
    }
    let ca = probe.heading_a.cos();
    let sa = probe.heading_a.sin();
    let cb = probe.heading_b.cos();
    let sb = probe.heading_b.sin();
    let det = ca * sb - sa * cb;
    if det.abs() < 0.2 {
        return Err(format!("ill-conditioned closure system: det {det}"));
    }
    let len_a = (-probe.end_x * sb + probe.end_z * cb) / det;
    let len_b = (ca * (-probe.end_z) - sa * (-probe.end_x)) / det;
    if len_a < 150.0 || len_b < 150.0 {
        return Err(format!(
            "closure straights too short at k={k:.4}: len_a={len_a:.1} m, len_b={len_b:.1} m"
        ));
    }
    let closed = build_plan(k, len_a, len_b);
    let gap = closed.end_x.hypot(closed.end_z);
    if gap > 1e-6 {
        return Err(format!(
            "plan failed to close at k={k:.4}: gap {gap} m (len_a={len_a:.1}, len_b={len_b:.1})"
        ));
    }
    Ok((len_a, len_b))
}

#[derive(Default)]
struct CourseExtras<'a> {
    crossings: &'a [Value],
    zones: &'a [Value],
    landmarks: &'a [Value],
    signs: &'a [Value],
    named_segments: &'a [Value],
    galleries: &'a [Value],
    cliffs: &'a [Value],
    branch_roads: &'a [Value],
    rivers: &'a [Value],
}

fn course_json(
    built: &Built,
    spans: &[Span],
    start_x: f64,
    start_z: f64,
    extras: &CourseExtras<'_>,
) -> Value {
    let mut obj = json!({
        "badge_id": "penguin_pass",
        "catalog": {
            "builtin": true,
            "order": 0,
        },
        "name": "Penguin Pass",
        "description": "16.5 km flagship alpine grand tour: bilateral Swiss resort village, creek bridge, winding pine gorge, stone viaducts, compound pass hairpins, snowline avalanche gallery, snowy Col du Pingouin summit ridge, rock tunnel, and a fast carving canyon descent back to the finish arch.",
        "layout_seed": 1,
        "records_key": "route:penguin_pass",
        "start": {"x": start_x, "z": start_z, "heading_rad": PI},
        "segments": built.segments,
        "grade": spans.iter().map(Span::json).collect::<Vec<_>>(),
        "crossings": extras.crossings,
    });
    if !extras.zones.is_empty() {
        obj["zones"] = json!(extras.zones);
    }
    if !extras.landmarks.is_empty() {
        obj["landmarks"] = json!(extras.landmarks);
    }
    if !extras.signs.is_empty() {
        obj["signs"] = json!(extras.signs);
    }
    if !extras.named_segments.is_empty() {
        obj["named_segments"] = json!(extras.named_segments);
    }
    if !extras.galleries.is_empty() {
        obj["galleries"] = json!(extras.galleries);
    }
    if !extras.cliffs.is_empty() {
        obj["cliffs"] = json!(extras.cliffs);
    }
    if !extras.branch_roads.is_empty() {
        obj["branch_roads"] = json!(extras.branch_roads);
    }
    if !extras.rivers.is_empty() {
        obj["rivers"] = json!(extras.rivers);
    }
    obj
}

fn fit() -> Result<(f64, f64, f64), String> {
    let mut k = 1.00;
    for _ in 0..24 {
        let (len_a, len_b) = solve_closure(k)?;
        let built = build_plan(k, len_a, len_b);
        let spans = balance(&built)?;
        let value = course_json(&built, &spans, 0.0, 0.0, &CourseExtras::default());
        let text = serde_json::to_string(&value).map_err(|err| err.to_string())?;
        let course = Course::from_str(&text).map_err(|err| err.to_string())?;
        let length = course.length_m();
        let ascent = f64::from(course.total_ascent_m());
        println!(
            "fit k={k:.6} len_a={len_a:.1} len_b={len_b:.1} length={length:.3} ascent={ascent:.3}"
        );
        let length_err = (length - TARGET_LENGTH_M).abs();
        if length_err < 2.0 {
            return Ok((k, len_a, len_b));
        }
        k *= 1.0 + (TARGET_LENGTH_M - length) / length * 1.10;
        let bounds = 0.55..1.65;
        if !k.is_finite() || !bounds.contains(&k) {
            return Err(format!(
                "scale factor diverged to {k} (expected {bounds:?})"
            ));
        }
    }
    Err(format!("fit did not reach {TARGET_LENGTH_M} m"))
}

fn bbox(course: &Course) -> (f64, f64, f64, f64) {
    let n = course.length_m().round() as usize;
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for i in 0..n {
        let p = course.position_at(course.length_m() * i as f64 / n as f64);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
    }
    (min_x, max_x, min_z, max_z)
}

fn min_plan_clearance(course: &Course, consecutive_m: f64) -> (f64, usize, usize) {
    let length = course.length_m();
    let stride = 2.0;
    let m = (length / stride).round() as usize;
    let mut pts = Vec::with_capacity(m);
    for i in 0..m {
        let p = course.position_at(i as f64 * stride);
        pts.push((f64::from(p[0]), f64::from(p[2])));
    }
    let mut min_sq = f64::MAX;
    let mut pair = (0usize, 0usize);
    for i in 0..m {
        for j in (i + 1)..m {
            let along = (j - i) as f64 * stride;
            if along.min(length - along) <= consecutive_m {
                continue;
            }
            let dx = pts[j].0 - pts[i].0;
            let dz = pts[j].1 - pts[i].1;
            let dsq = dx * dx + dz * dz;
            if dsq < min_sq {
                min_sq = dsq;
                pair = (i * 2, j * 2);
            }
        }
    }
    (min_sq.sqrt(), pair.0, pair.1)
}

fn spec_failures(course: &Course) -> Vec<String> {
    let mut failures = Vec::new();
    let length = course.length_m();
    if (length - TARGET_LENGTH_M).abs() > 10.0 {
        failures.push(format!("length {length}"));
    }
    let ascent = f64::from(course.total_ascent_m());
    if !(TARGET_ASCENT_MIN..=TARGET_ASCENT_MAX).contains(&ascent) {
        failures.push(format!("ascent {ascent}"));
    }
    let (min_x, max_x, min_z, max_z) = bbox(course);
    let dx = max_x - min_x;
    let dz = max_z - min_z;
    if dx > 8_200.0 || dz > 8_200.0 {
        failures.push(format!("footprint {dx:.1} by {dz:.1}"));
    }
    let cx = 0.5 * (min_x + max_x);
    let cz = 0.5 * (min_z + max_z);
    if cx.abs() > 5.0 || cz.abs() > 5.0 {
        failures.push(format!("center {cx:.2}, {cz:.2}"));
    }

    let n = length.round() as usize;
    let step = length / n as f64;
    let mut min_g = f32::MAX;
    let mut max_g = f32::MIN;
    let mut max_jump = 0.0f32;
    let mut prev = course.grade_pct_at(0.0);
    let mut min_radius = f64::MAX;
    let mut max_elev = f32::MIN;
    for i in 0..n {
        let d = i as f64 * step;
        let g = course.grade_pct_at(d);
        min_g = min_g.min(g);
        max_g = max_g.max(g);
        max_elev = max_elev.max(course.elevation_at(d));
        let d2 = if i + 1 == n {
            length
        } else {
            (i + 1) as f64 * step
        };
        let g2 = course.grade_pct_at(d2);
        max_jump = max_jump.max((g2 - prev).abs());
        prev = g2;

        let p0 = course.position_at(d);
        let p1 = course.position_at(d2);
        let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
        let h0 = f64::from(course.tangent_at(d)[2]).atan2(f64::from(course.tangent_at(d)[0]));
        let h1 = f64::from(course.tangent_at(d2)[2]).atan2(f64::from(course.tangent_at(d2)[0]));
        let dh = angle_diff(h1, h0).abs();
        if horiz > 1e-3 && dh > 1e-6 {
            min_radius = min_radius.min(horiz / dh);
        }
    }
    if max_elev < 620.0 {
        failures.push(format!("max elevation {max_elev:.1} m < 620 m snow target"));
    }
    if min_g < -10.5 || max_g > 11.1 {
        failures.push(format!("grade {min_g}..{max_g}"));
    }
    if max_jump > 1.01 {
        failures.push(format!("grade jump {max_jump}"));
    }
    if min_radius < 60.0 {
        failures.push(format!("radius {min_radius}"));
    }

    let (clear_220, a220, b220) = min_plan_clearance(course, 220.0);
    if clear_220 < MIN_PLAN_CLEARANCE_220_M {
        failures.push(format!(
            "clearance@220m {clear_220:.2} m between {a220} m and {b220} m (min {MIN_PLAN_CLEARANCE_220_M})"
        ));
    }
    let (clear_400, a400, b400) = min_plan_clearance(course, 400.0);
    if clear_400 < MIN_DISTINCT_LEG_CLEARANCE_M {
        failures.push(format!(
            "distinct-leg clearance@400m {clear_400:.2} m between {a400} m and {b400} m (min {MIN_DISTINCT_LEG_CLEARANCE_M})"
        ));
    }
    println!(
        "spec length={length:.3} ascent={ascent:.3} max_elev={max_elev:.2} grade={min_g:.2}..{max_g:.2} jump={max_jump:.3} radius={min_radius:.2} clear@220m={clear_220:.2}({a220}..{b220}) clear@400m={clear_400:.2}({a400}..{b400}) box={dx:.1}x{dz:.1} center=({cx:.2},{cz:.2})"
    );
    failures
}

fn ascii_map(course: &Course) -> String {
    let n = 600;
    let mut pts = Vec::with_capacity(n);
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for i in 0..n {
        let p = course.position_at(course.length_m() * i as f64 / n as f64);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
        pts.push((x, z));
    }
    let cols = 72;
    let rows = 30;
    let mut grid = vec![vec![' '; cols]; rows];
    for (i, (x, z)) in pts.iter().enumerate() {
        let c = ((*x - min_x) / (max_x - min_x).max(1.0) * (cols - 1) as f64).round() as usize;
        let r = ((max_z - *z) / (max_z - min_z).max(1.0) * (rows - 1) as f64).round() as usize;
        let ch = if i == 0 { 'S' } else { '#' };
        if grid[r][c] == ' ' || ch == 'S' {
            grid[r][c] = ch;
        }
    }
    grid.into_iter()
        .map(|row| row.into_iter().collect())
        .collect::<Vec<String>>()
        .join("\n")
}

fn elevation_table(course: &Course, step_m: f64) -> String {
    let profile = course.profile(step_m);
    let max_e = profile.iter().fold(0.0f32, |acc, p| acc.max(p.elevation_m));
    let mut lines = Vec::new();
    for point in &profile {
        let g = course.grade_pct_at(point.distance_m);
        let bars = if max_e > 0.0 {
            (point.elevation_m / max_e * 36.0).round() as usize
        } else {
            0
        };
        lines.push(format!(
            "{distance:>7.0} {elev:>7.2} {grade:>7.2}  {bar}",
            distance = point.distance_m,
            elev = point.elevation_m,
            grade = g,
            bar = "#".repeat(bars),
        ));
    }
    lines.join("\n")
}

fn equilibrium_kph(power_w: f32, grade_pct: f32) -> f32 {
    let rider = RiderProfile::default();
    let mut lo = 1.0f32;
    let mut hi = 40.0f32;
    for _ in 0..60 {
        let mid = 0.5 * (lo + hi);
        if acceleration_mps2(mid, power_w, grade_pct, &rider) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    0.5 * (lo + hi) * 3.6
}

fn region_bounds(course: &Course) -> (f64, f64, f64, f64) {
    let length = course.length_m();
    let mut climb_start = 0.0;
    let mut d = 0.0;
    while d < length {
        if f64::from(course.grade_pct_at(d)) > 2.0 {
            climb_start = d;
            break;
        }
        d += 1.0;
    }
    let mut seen_kick = false;
    let mut climb_end = climb_start;
    d = climb_start;
    while d < length {
        let grade = f64::from(course.grade_pct_at(d));
        if grade >= 9.0 {
            seen_kick = true;
        }
        if seen_kick && grade < 1.0 {
            climb_end = d;
            break;
        }
        d += 1.0;
    }
    let mut descent_start = climb_end;
    d = climb_end;
    while d < length {
        if f64::from(course.grade_pct_at(d)) < -8.0 {
            descent_start = d;
            break;
        }
        d += 1.0;
    }
    let mut seen_steep = false;
    let mut descent_end = length;
    d = descent_start;
    while d < length {
        let grade = f64::from(course.grade_pct_at(d));
        if grade < -8.0 {
            seen_steep = true;
        }
        if seen_steep && grade > -1.0 {
            descent_end = d;
            break;
        }
        d += 1.0;
    }
    (climb_start, climb_end, descent_start, descent_end)
}

fn mean_grade(course: &Course, start: f64, end: f64) -> f64 {
    let mut sum = 0.0;
    let mut n = 0.0;
    let mut d = start;
    while d < end {
        sum += f64::from(course.grade_pct_at(d));
        n += 1.0;
        d += 1.0;
    }
    if n == 0.0 { 0.0 } else { sum / n }
}

fn lap_report(course: &Course, climb_start: f64, climb_end: f64) {
    let mut ride = Ride::new(course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };
    let lap = course.length_m();
    let mut climb_s = 0.0;
    let mut guard = 0;
    while ride.telemetry().distance_m < lap {
        let at = ride.telemetry().lap_distance_m;
        ride.step(0.05, &sample);
        if at >= climb_start && at < climb_end {
            climb_s += 0.05;
        }
        guard += 1;
        if guard > 400_000 {
            break;
        }
    }
    let frame = ride.telemetry();
    println!(
        "lap 200 W: {:.1} s ({:.1} min), climbing {:.1} s ({:.1} min), distance {:.1} m, lap {}",
        frame.elapsed_s,
        frame.elapsed_s / 60.0,
        climb_s,
        climb_s / 60.0,
        frame.distance_m,
        frame.lap
    );
}

fn publish(text: &str, crossings: &[Value]) -> Result<(), Box<dyn std::error::Error>> {
    let scratch = PathBuf::from("/tmp/penguin_pass.json");
    fs::write(&scratch, text)?;
    let loaded = fs::read_to_string(&scratch)?;
    let course = Course::from_str(&loaded)?;
    println!("{}", ascii_map(&course));
    println!("distance_m elevation_m grade_pct");
    println!("{}", elevation_table(&course, 500.0));
    let mut crest = 0.0f32;
    let mut crest_at = 0.0;
    let mut d = 0.0;
    while d <= course.length_m() {
        let elev = course.elevation_at(d);
        if elev > crest {
            crest = elev;
            crest_at = d;
        }
        d += 1.0;
    }
    println!("crest {crest:.2} m at {crest_at:.0} m");
    report_crossings(&course, crossings);
    if let Some(galleries) = serde_json::from_str::<Value>(text)
        .ok()
        .and_then(|v| v.get("galleries").cloned())
        .and_then(|g| g.as_array().cloned())
    {
        report_galleries(&course, &galleries);
    }
    let failures = spec_failures(&course);
    if !failures.is_empty() {
        return Err(format!("spec failed: {}", failures.join("; ")).into());
    }
    let report = lint_course(&course);
    println!("{}", report.format_summary());
    if report.metrics.max_straight_m > MAX_STRAIGHT_CAP_M {
        return Err(format!(
            "max straight {:.1} m exceeds high-density cap {MAX_STRAIGHT_CAP_M:.1} m",
            report.metrics.max_straight_m
        )
        .into());
    }
    if report.error_count() > 0 || report.warning_count() > 0 {
        return Err(format!(
            "course-check failed: {} errors, {} warnings",
            report.error_count(),
            report.warning_count()
        )
        .into());
    }
    let (climb_start, climb_end, descent_start, descent_end) = region_bounds(&course);
    let average = mean_grade(&course, climb_start, climb_end);
    println!(
        "climb {:.0}..{:.0} m average grade {average:.2}%, descent {:.0}..{:.0} m",
        climb_start, climb_end, descent_start, descent_end
    );
    lap_report(&course, climb_start, climb_end);
    let mut baked: Value = serde_json::from_str(text)?;
    bake_centerline_into_route(&course, &mut baked)?;
    let baked_text = route_json_text(&baked)?;
    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/penguin_pass/route.json");
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("replaced {}", dest.display());
    Ok(())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (k, len_a, len_b) = fit()?;
    println!("solved len_a = {len_a:.3} m len_b = {len_b:.3} m at k = {k:.6}");
    let built = build_plan(k, len_a, len_b);
    let spans = balance(&built)?;
    print_spans(&spans);
    let rough = course_json(&built, &spans, 0.0, 0.0, &CourseExtras::default());
    let rough_course = Course::from_str(&rough.to_string())?;
    let crossings = build_crossings(&built, &spans, &rough_course)?;
    let mut crest = 0.0f32;
    let mut crest_at = 0.0;
    let mut d = 0.0;
    while d <= rough_course.length_m() {
        let elev = rough_course.elevation_at(d);
        if elev > crest {
            crest = elev;
            crest_at = d;
        }
        d += 1.0;
    }
    let zones = zones::build_zones(&built, &spans, &rough_course, crest_at)?;
    let landmarks = landmarks::build_landmarks(&built, &spans, &rough_course, crest_at)?;
    let signs = signs::build_signs(&built, &spans, &rough_course)?;
    let named_segments = build_named_segments(&built, &spans, &rough_course)?;
    let galleries = build_galleries(
        &built,
        &spans,
        &rough_course,
        &crossings,
        &landmarks,
        &named_segments,
    )?;
    let cliffs = build_cliffs(&zones)?;
    let branch_roads = branches::build_branch_roads(&built, &spans, &rough_course)?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let offset_x = -0.5 * (min_x + max_x);
    let offset_z = -0.5 * (min_z + max_z);
    let rivers = build_rivers(&rough_course, offset_x, offset_z);
    let value = course_json(
        &built,
        &spans,
        offset_x,
        offset_z,
        &CourseExtras {
            crossings: &crossings,
            zones: &zones,
            landmarks: &landmarks,
            signs: &signs,
            named_segments: &named_segments,
            galleries: &galleries,
            cliffs: &cliffs,
            branch_roads: &branch_roads,
            rivers: &rivers,
        },
    );
    let text = serde_json::to_string_pretty(&value)? + "\n";
    println!(
        "physics flat 200 W = {:.2} km/h, 8% 250 W = {:.2} km/h, cap = {:.2} km/h",
        equilibrium_kph(200.0, 0.0),
        equilibrium_kph(250.0, 8.0),
        MAX_SPEED_MPS * 3.6
    );
    publish(&text, &crossings)?;
    Ok(())
}
