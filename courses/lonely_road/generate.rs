//! Generate `godot/routes/lonely_road/route.json`.
//!
//! An 18 km solitary farmland highway wandering across sunlit wheatfields,
//! creek windbreaks, gentle prairie ridge overlooks, red barns, and vast
//! golden horizons — zero bots, zero crossings, organic sweeping S-bends,
//! and gentle rolling prairie swells.
//!
//! Two orthogonal closure straights (`ClosureA` heading North, `ClosureB`
//! heading West) close the loop analytically to sub-millimetre accuracy while
//! the scale factor `k` fits the 3D centerline to `18_000` m.

use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const TARGET_LENGTH_M: f64 = 18_000.0;
const TARGET_ASCENT_MIN: f64 = 105.0;
const TARGET_ASCENT_MAX: f64 = 145.0;
const MIN_DISTINCT_LEG_CLEARANCE_M: f64 = 350.0;

#[derive(Clone, Copy)]
enum Step {
    /// Straight segment scaled by `k`.
    Line(f64),
    /// Straight segment whose length stays fixed (unscaled by `k`).
    FixedLine(f64),
    /// First closure straight (heading +90 deg, North).
    ClosureA,
    /// Second closure straight (heading +180 deg, West — orthogonal to ClosureA).
    ClosureB,
    /// Circular arc with sweeping farmland radius (metres) and signed turn (degrees).
    Arc(f64, f64),
    /// Named horizontal distance marker.
    Mark(&'static str),
}

/// Organic 18 km wandering solitary farmland highway.
///
/// Heading starts at 0 deg (+X, East) and turns a net +360 deg counter-clockwise
/// in `(x, z)` back to 0 deg.
///   Left (+) turns:  35 + 65 + 85 + 75 + 55 + 95 + 95 + 125 = 630 deg
///   Right (-) turns: 50 + 45 + 40 + 45 + 55 + 35            = 270 deg
///   Net turn:        630 - 270                              = +360 deg
///   Minority share:  270 / 900                              = 30.0% (>= 25% target)
const PLAN: &[Step] = &[
    // --- Act 1: Homestead Launch & Golden Wheat Flats ---
    Step::FixedLine(540.0), // Flat start straight, hosts 0..300 m Prairie Flats Sprint
    Step::Mark("start_flat_end"),
    Step::Arc(520.0, 35.0),
    Step::Line(380.0),
    Step::Arc(480.0, -50.0),
    Step::Line(1_040.0), // Long open wheatfield highway straight
    Step::Mark("east_flats_end"),
    Step::Arc(380.0, 65.0),
    // --- Act 2: Creek Windbreak & East Pasture Sweepers ---
    Step::Line(320.0),
    Step::Mark("windbreak_start"),
    Step::Arc(440.0, -45.0),
    Step::Line(680.0),
    Step::Mark("windbreak_end"),
    Step::Arc(340.0, 85.0), // Heading reaches +90 deg (North)
    // --- Act 3: North Ridge Overlook & Wheatfield Rise ---
    Step::Mark("north_rise_start"),
    Step::ClosureA, // Exact Z closure heading North (+90 deg)
    Step::Mark("north_rise_crest"),
    Step::Arc(460.0, -40.0),
    Step::Line(440.0),
    Step::Arc(340.0, 75.0),
    Step::Line(1_340.0), // High prairie horizon straight
    Step::Mark("north_ridge_end"),
    Step::Arc(360.0, 55.0), // Heading reaches +180 deg (West)
    // --- Act 4: Back-Forty Silos & West Rolling Bend ---
    Step::ClosureB, // Exact X closure heading West (+180 deg, orthogonal to ClosureA)
    Step::Mark("west_bend_start"),
    Step::Arc(500.0, -45.0),
    Step::Line(360.0),
    Step::Arc(360.0, 95.0),
    Step::Line(1_260.0),
    Step::Mark("west_meadow_end"),
    // --- Act 5: South Creek S-Curves & Sunset Return ---
    Step::Arc(420.0, -55.0),
    Step::Line(290.0),
    Step::Arc(340.0, 95.0), // Heading reaches +270 deg (South)
    Step::Line(1_460.0),
    Step::Mark("south_straight_end"),
    Step::Arc(440.0, -35.0),
    Step::Line(520.0),
    Step::Arc(340.0, 125.0), // Heading returns to +360 deg (East)
    Step::Mark("finish_flat_start"),
    // --- Act 6: Homestead Return Straight ---
    // Wraps seamlessly into 540 m launch straight (480 + 540 = 1,020 m <= 1,800 m).
    Step::FixedLine(480.0),
    Step::Mark("end"),
];

struct Built {
    segments: Vec<Value>,
    marks: Vec<(&'static str, f64)>,
    total_h: f64,
    end_x: f64,
    end_z: f64,
    end_heading: f64,
    heading_a: f64,
    heading_b: f64,
}

impl Built {
    fn mark(&self, name: &str) -> Result<f64, String> {
        self.marks
            .iter()
            .find(|(n, _)| *n == name)
            .map(|(_, s)| *s)
            .ok_or_else(|| format!("missing plan mark '{name}'"))
    }
}

enum Span {
    Hold { length: f64, grade: f64 },
    Smooth { length: f64, to: f64 },
}

impl Span {
    fn length(&self) -> f64 {
        match *self {
            Self::Hold { length, .. } | Self::Smooth { length, .. } => length,
        }
    }

    fn json(&self) -> Value {
        match *self {
            Self::Hold { length, grade } => json!({
                "type": "hold",
                "length_m": length,
                "grade_pct": grade,
            }),
            Self::Smooth { length, to } => json!({
                "type": "smooth",
                "length_m": length,
                "to_grade_pct": to,
            }),
        }
    }
}

struct Builder {
    x: f64,
    z: f64,
    heading: f64,
    s: f64,
    segments: Vec<Value>,
    marks: Vec<(&'static str, f64)>,
}

impl Builder {
    fn start_east() -> Self {
        Self {
            x: 0.0,
            z: 0.0,
            heading: 0.0,
            s: 0.0,
            segments: Vec::new(),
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

fn angle_diff(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(TAU);
    if d > PI { d - TAU } else { d }
}

fn build_plan(k: f64, len_a: f64, len_b: f64) -> Built {
    let mut b = Builder::start_east();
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
            Step::ClosureA => {
                heading_a = b.heading;
                b.line(len_a);
            }
            Step::ClosureB => {
                heading_b = b.heading;
                b.line(len_b);
            }
            Step::Arc(radius, deg) => {
                seen_arcs += 1;
                let angle = if seen_arcs == total_arcs {
                    TAU - angle_sum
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
        marks: b.marks,
        total_h: b.s,
        end_x: b.x,
        end_z: b.z,
        end_heading: b.heading,
        heading_a,
        heading_b,
    }
}

fn solve_closure(k: f64) -> Result<(f64, f64), String> {
    let probe = build_plan(k, 0.0, 0.0);
    let heading_err = angle_diff(probe.end_heading, 0.0).abs();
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
    if len_a < 220.0 || len_b < 220.0 || len_a > 1_750.0 || len_b > 1_750.0 {
        return Err(format!(
            "closure straights out of range at k={k:.4}: len_a={len_a:.1} m, len_b={len_b:.1} m"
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

fn rise_of(spans: &[Span]) -> f64 {
    let mut grade = 0.0;
    let mut rise = 0.0;
    for span in spans {
        match *span {
            Span::Hold {
                length,
                grade: next,
            } => {
                rise += next / 100.0 * length;
                grade = next;
            }
            Span::Smooth { length, to } => {
                rise += length / 100.0 * (grade + to) / 2.0;
                grade = to;
            }
        }
    }
    rise
}

fn push_swell(out: &mut Vec<Span>, prev: &mut f64, target_grade: f64, length: f64) {
    if length <= 1.0 {
        return;
    }
    let delta = target_grade - *prev;
    if delta.abs() < 0.02 {
        out.push(Span::Hold {
            length,
            grade: *prev,
        });
        return;
    }
    let trans = (delta.abs() * 35.0).clamp(60.0, 140.0).min(length * 0.45);
    out.push(Span::Smooth {
        length: trans,
        to: target_grade,
    });
    if length - trans > 0.5 {
        out.push(Span::Hold {
            length: length - trans,
            grade: target_grade,
        });
    }
    *prev = target_grade;
}

/// Build a gentle, lyrical prairie grade profile (-3.3%..+3.4%, ~120-135 m ascent)
/// that stays dead flat across the start/finish straight and balances net elevation
/// back to 0.000 m.
fn build_grade_spans(built: &Built) -> Result<Vec<Span>, String> {
    let total = built.total_h;
    let s_start_flat = built.mark("start_flat_end")?;
    let s_east = built.mark("east_flats_end")?;
    let s_wb0 = built.mark("windbreak_start")?;
    let s_wb1 = built.mark("windbreak_end")?;
    let s_rise0 = built.mark("north_rise_start")?;
    let s_rise1 = built.mark("north_rise_crest")?;
    let s_nridge = built.mark("north_ridge_end")?;
    let s_wbend = built.mark("west_bend_start")?;
    let s_wmeadow = built.mark("west_meadow_end")?;
    let s_south = built.mark("south_straight_end")?;
    let s_fin_flat = built.mark("finish_flat_start")?;

    // Build all swells up to `s_south`, then balance the closing drop across `s_south..s_fin_flat`.
    let mut out = Vec::new();
    let mut prev = 0.0;

    // Flat launch straight (>= 500 m at 0.0%, hosting the 0..300 m Prairie Flats Sprint).
    out.push(Span::Hold {
        length: s_start_flat,
        grade: 0.0,
    });

    // Act 1: Broad gentle prairie roll (+1.5% -> -1.0%) across golden wheatfields.
    let e_span = s_east - s_start_flat;
    push_swell(&mut out, &mut prev, 1.5, e_span * 0.52);
    push_swell(&mut out, &mut prev, -1.0, e_span * 0.48);

    // Act 2: Shallow creek dip (-1.3%) into shaded windbreak, then rising pasture (+1.7%).
    push_swell(&mut out, &mut prev, -1.3, s_wb0 - s_east);
    let wb_span = s_wb1 - s_wb0;
    push_swell(&mut out, &mut prev, 0.2, wb_span * 0.35);
    push_swell(&mut out, &mut prev, 1.7, wb_span * 0.65);
    push_swell(&mut out, &mut prev, -0.7, s_rise0 - s_wb1);

    // Act 3: Signature "Wheatfield Rise" (+3.2% prairie roller), gentle saddle, then broad swell.
    let rise_span = s_rise1 - s_rise0;
    push_swell(&mut out, &mut prev, 3.2, rise_span * 0.80);
    push_swell(&mut out, &mut prev, 0.4, rise_span * 0.20);
    let nr_span = s_nridge - s_rise1;
    push_swell(&mut out, &mut prev, -2.1, nr_span * 0.36);
    push_swell(&mut out, &mut prev, 1.5, nr_span * 0.34);
    push_swell(&mut out, &mut prev, -1.2, nr_span * 0.30);

    // Act 4: Back-forty silos (+1.9% rise -> -1.9% roll -> +1.3% rise).
    push_swell(&mut out, &mut prev, 1.9, s_wbend - s_nridge);
    let wm_span = s_wmeadow - s_wbend;
    push_swell(&mut out, &mut prev, -1.9, wm_span * 0.55);
    push_swell(&mut out, &mut prev, 1.3, wm_span * 0.45);

    // Act 5: South creek dip (-1.8%) and sunset roll (+1.8%).
    let south_span = s_south - s_wmeadow;
    push_swell(&mut out, &mut prev, -1.8, south_span * 0.52);
    push_swell(&mut out, &mut prev, 1.8, south_span * 0.48);

    // Balance closing return across `s_south..s_fin_flat` back to exact 0.000 m datum and 0.0% grade.
    let close_len = s_fin_flat - s_south;
    let t_in = 120.0;
    let t_out = 120.0;
    let hold_len = close_len - t_in - t_out;
    if hold_len < 200.0 {
        return Err(format!("closing balance span too short: {hold_len:.1} m"));
    }
    let current_elev = rise_of(&out);
    // rise(t_in: prev -> g) + rise(hold_len: g) + rise(t_out: g -> 0) = -current_elev
    // t_in*(prev + g)/200 + hold_len*g/100 + t_out*g/200 = -current_elev
    // g * (t_in/2 + hold_len + t_out/2) / 100 = -current_elev - t_in*prev/200
    let coeff = (t_in * 0.5 + hold_len + t_out * 0.5) / 100.0;
    let close_grade = (-current_elev - t_in * prev / 200.0) / coeff;
    if !(-3.5..=3.5).contains(&close_grade) {
        return Err(format!(
            "closing balance grade {close_grade:.2}% outside ±3.5% (elev {current_elev:.1} m over {close_len:.1} m)"
        ));
    }
    out.push(Span::Smooth {
        length: t_in,
        to: close_grade,
    });
    out.push(Span::Hold {
        length: hold_len,
        grade: close_grade,
    });
    out.push(Span::Smooth {
        length: t_out,
        to: 0.0,
    });

    // Act 6: Flat return into the start/finish arch.
    out.push(Span::Hold {
        length: total - s_fin_flat,
        grade: 0.0,
    });

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - total).abs() > 1.0e-4 {
        return Err(format!("grade spans sum to {sum}, expected {total}"));
    }
    if rise_of(&out).abs() > 1.0e-6 {
        return Err(format!("net elevation {} m", rise_of(&out)));
    }
    Ok(out)
}

fn span_grade_at(spans: &[Span], target_h: f64) -> f64 {
    let mut cursor = 0.0;
    let mut prev = 0.0;
    for span in spans {
        let len = span.length();
        let next_cursor = cursor + len;
        if target_h <= next_cursor || len <= 0.0 {
            let local = (target_h - cursor).clamp(0.0, len);
            let t = if len > 0.0 { local / len } else { 0.0 };
            return match *span {
                Span::Hold { grade, .. } => grade,
                Span::Smooth { to, .. } => {
                    let s = t * t * (3.0 - 2.0 * t);
                    prev + (to - prev) * s
                }
            };
        }
        prev = match *span {
            Span::Hold { grade, .. } => grade,
            Span::Smooth { to, .. } => to,
        };
        cursor = next_cursor;
    }
    prev
}

fn h_to_3d(spans: &[Span], total_3d: f64, s_h: f64) -> f64 {
    if s_h <= 0.0 {
        return 0.0;
    }
    let step = 1.0_f64;
    let mut h = 0.0;
    let mut s3d = 0.0;
    while h < s_h {
        let dh = (s_h - h).min(step);
        let mid_g = span_grade_at(spans, h + dh * 0.5) / 100.0;
        s3d += dh * (1.0 + mid_g * mid_g).sqrt();
        h += dh;
    }
    s3d.min(total_3d)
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
        "start_m": (start_m * 10.0).round() / 10.0,
        "end_m": (end_m * 10.0).round() / 10.0,
        "enclosure": enclosure,
        "cut_side": cut_side,
        "scatter_density": scatter_density,
        "crowds": "none",
        "furniture": furniture,
    })
}

fn build_zones(built: &Built, spans: &[Span], course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_start_flat = m3d("start_flat_end")?;
    let s_east = m3d("east_flats_end")?;
    let s_wb0 = m3d("windbreak_start")?;
    let s_wb1 = m3d("windbreak_end")?;
    let s_rise0 = m3d("north_rise_start")?;
    let s_rise1 = m3d("north_rise_crest")?;
    let s_nridge = m3d("north_ridge_end")?;
    let s_wbend = m3d("west_bend_start")?;
    let s_wmeadow = m3d("west_meadow_end")?;
    let s_south = m3d("south_straight_end")?;
    let s_fin_flat = m3d("finish_flat_start")?;

    let mut zones = Vec::new();
    let mut cursor = 0.0_f64;
    let mut push = |id: &str,
                    end_m: f64,
                    enclosure: &str,
                    cut_side: &str,
                    scatter_density: f64,
                    furniture: &str| {
        let clamped = end_m.min(total);
        if clamped > cursor + 1.0 {
            zones.push(zone_json(
                id,
                cursor,
                clamped,
                enclosure,
                cut_side,
                scatter_density,
                furniture,
            ));
            cursor = clamped;
        }
    };

    // All zones set crowds: "none" — Lonely Road is a solitary highway ride.
    // Default open wheatfields, meadows, and shelterbelts to furniture: "none" so the prairie
    // meets the gravel shoulder; keep wood-fence to four brief (180-200 m) single-sided pastoral
    // accents beside farmsteads/homesteads (open-left -> right side only, open-right -> left only).
    push(
        "homestead-launch",
        s_start_flat,
        "open",
        "none",
        0.85,
        "none",
    );
    push(
        "homestead-pasture-fence",
        s_start_flat + 200.0,
        "open-left",
        "none",
        0.85,
        "wood-fence",
    );
    push("golden-wheat-flats", s_east, "open", "none", 1.0, "none");
    push(
        "east-pasture-fence",
        s_east + 200.0,
        "open-right",
        "none",
        0.80,
        "wood-fence",
    );
    push(
        "east-pasture-bend",
        s_wb0,
        "open-right",
        "none",
        0.80,
        "none",
    );
    push(
        "creek-windbreak",
        s_wb1,
        "forest-tunnel",
        "none",
        1.60,
        "none",
    );
    push("meadow-turnout", s_rise0, "open", "none", 0.85, "none");
    push(
        "wheatfield-rise",
        s_rise1,
        "open-left",
        "right",
        0.75,
        "none",
    );
    push(
        "north-ridge-overlook",
        0.5 * (s_rise1 + s_nridge),
        "open-right",
        "left",
        0.70,
        "none",
    );
    push(
        "high-prairie-horizon",
        s_nridge,
        "open",
        "none",
        0.95,
        "none",
    );
    push("back-forty-approach", 8_960.0, "open", "none", 0.90, "none");
    push(
        "back-forty-pasture-fence",
        9_160.0,
        "open-right",
        "none",
        0.90,
        "wood-fence",
    );
    push("back-forty-silos", s_wbend, "open", "none", 0.90, "none");
    push(
        "west-shelterbelt",
        s_wbend + 0.48 * (s_wmeadow - s_wbend),
        "forest-tunnel",
        "none",
        1.50,
        "none",
    );
    push("west-hay-meadows", s_wmeadow, "open", "none", 0.80, "none");
    push(
        "south-creek-pasture-fence",
        s_wmeadow + 180.0,
        "open-left",
        "right",
        0.85,
        "wood-fence",
    );
    push(
        "south-creek-bends",
        s_wmeadow + 0.50 * (s_south - s_wmeadow),
        "open-left",
        "right",
        0.85,
        "none",
    );
    push(
        "sunset-grain-straight",
        s_south,
        "open",
        "none",
        1.0,
        "none",
    );
    push(
        "old-orchard-curve",
        s_fin_flat,
        "open-right",
        "left",
        0.90,
        "none",
    );
    push("homestead-finish", total, "open", "none", 0.85, "none");

    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((total * 100.0).floor() / 100.0);
    }

    Ok(zones)
}

fn build_landmarks(course: &Course) -> Vec<Value> {
    let total = course.length_m();
    // Curated desolate farmland landmarks paced roughly every ~60-80 s at 200 W (~600-750 m)
    // using the abandoned homestead kit (`abandoned_farmstead`, `abandoned_barn`,
    // `abandoned_house`, `abandoned_wooden_house`, `abandoned_shed`).
    let specs: &[(&str, f64, &str, f64, f64)] = &[
        ("abandoned_farmstead", 620.0, "right", 42.0, 24.0),
        ("abandoned_barn", 1_380.0, "left", 27.0, 16.0),
        ("abandoned_house", 2_120.0, "right", 25.0, 16.0),
        ("abandoned_wooden_house", 2_880.0, "left", 27.0, 16.0),
        ("abandoned_shed", 3_680.0, "right", 21.0, 10.0),
        ("abandoned_barn", 4_480.0, "left", 27.0, 16.0),
        ("abandoned_farmstead", 5_240.0, "right", 41.0, 24.0),
        ("abandoned_house", 5_980.0, "left", 25.0, 16.0),
        ("abandoned_wooden_house", 6_740.0, "right", 27.0, 16.0),
        ("abandoned_shed", 7_520.0, "left", 21.0, 10.0),
        ("abandoned_barn", 8_280.0, "right", 27.0, 16.0),
        ("abandoned_farmstead", 9_060.0, "left", 44.0, 24.0),
        ("abandoned_house", 9_840.0, "right", 25.0, 16.0),
        ("abandoned_wooden_house", 10_620.0, "left", 27.0, 16.0),
        ("abandoned_shed", 11_400.0, "right", 21.0, 10.0),
        ("abandoned_barn", 12_180.0, "left", 27.0, 16.0),
        ("abandoned_farmstead", 12_980.0, "right", 40.0, 24.0),
        ("abandoned_house", 13_780.0, "left", 25.0, 16.0),
        ("abandoned_wooden_house", 14_580.0, "right", 27.0, 16.0),
        ("abandoned_shed", 15_380.0, "left", 21.0, 10.0),
        ("abandoned_barn", 16_200.0, "right", 27.0, 16.0),
        ("abandoned_house", 17_020.0, "left", 25.0, 16.0),
        ("abandoned_wooden_house", 17_560.0, "right", 27.0, 16.0),
    ];

    specs
        .iter()
        .filter(|&&(_, d, _, _, _)| d < total - 60.0)
        .map(|&(id, distance_m, side, road_m, footprint_m)| {
            json!({
                "id": id,
                "distance_m": distance_m,
                "side": side,
                "road_m": road_m,
                "footprint_m": footprint_m,
                "parallel_to_road": false,
            })
        })
        .collect()
}

fn build_named_segments(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_rise0 = m3d("north_rise_start")?;
    let s_rise1 = m3d("north_rise_crest")?;
    let rise_end = (s_rise0 + (s_rise1 - s_rise0) * 0.82).round();

    Ok(vec![
        json!({
            "id": "sprint",
            "name": "Prairie Flats Sprint",
            "kind": "sprint",
            "start_m": 0.0,
            "end_m": 300.0,
        }),
        json!({
            "id": "wheatfield-rise",
            "name": "Wheatfield Rise",
            "kind": "climb",
            "start_m": s_rise0.round(),
            "end_m": rise_end,
            "category": "Cat 4",
        }),
    ])
}

fn course_json(
    built: &Built,
    spans: &[Span],
    start_x: f64,
    start_z: f64,
    zones: &[Value],
    landmarks: &[Value],
    named_segments: &[Value],
) -> Value {
    let mut obj = json!({
        "name": "Lonely Road",
        "description": "An 18 km solitary highway wandering across open wheatfields, abandoned red barns, boarded-up farmhouses, run-down wooden homesteads, creek windbreaks, and vast golden horizons — no bots, just you and the road.",
        "theme": "farmland",
        "mood": "solitary",
        "bots": false,
        "badge_id": "lonely_road",
        "records_key": "route:lonely_road",
        "layout_seed": 2,
        "catalog": {"builtin": true, "order": 13},
        "horizon_bearing_rad": 0.85,
        "start": {"x": start_x, "z": start_z, "heading_rad": 0.0},
        "segments": built.segments,
        "grade": spans.iter().map(Span::json).collect::<Vec<_>>(),
    });
    if !zones.is_empty() {
        obj["zones"] = json!(zones);
    }
    if !landmarks.is_empty() {
        obj["landmarks"] = json!(landmarks);
    }
    if !named_segments.is_empty() {
        obj["named_segments"] = json!(named_segments);
    }
    obj
}

fn fit() -> Result<(f64, f64, f64), String> {
    let mut k = 1.00;
    for _ in 0..20 {
        let (len_a, len_b) = solve_closure(k)?;
        let built = build_plan(k, len_a, len_b);
        let spans = build_grade_spans(&built)?;
        let value = course_json(&built, &spans, 0.0, 0.0, &[], &[], &[]);
        let text = serde_json::to_string(&value).map_err(|err| err.to_string())?;
        let course = Course::from_str(&text).map_err(|err| err.to_string())?;
        let length = course.length_m();
        let ascent = f64::from(course.total_ascent_m());
        println!(
            "fit k={k:.6} len_a={len_a:.1} len_b={len_b:.1} length={length:.3} ascent={ascent:.3}"
        );
        if (length - TARGET_LENGTH_M).abs() < 2.0
            && (TARGET_ASCENT_MIN..=TARGET_ASCENT_MAX).contains(&ascent)
        {
            return Ok((k, len_a, len_b));
        }
        k *= 1.0 + (TARGET_LENGTH_M - length) / length * 1.15;
        if !k.is_finite() || !(0.55..1.55).contains(&k) {
            return Err(format!("scale factor diverged to {k}"));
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

fn ascii_map(course: &Course) -> String {
    let n = 500;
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
    let rows = 28;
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

fn min_distinct_leg_clearance(course: &Course, consecutive_m: f64) -> f64 {
    let length = course.length_m();
    let stride = 10.0;
    let m = (length / stride).floor() as usize;
    let pts: Vec<(f64, f64)> = (0..m)
        .map(|i| {
            let p = course.position_at(i as f64 * stride);
            (f64::from(p[0]), f64::from(p[2]))
        })
        .collect();
    let mut min_sq = f64::MAX;
    for i in 0..m {
        for j in (i + 1)..m {
            let along = (j - i) as f64 * stride;
            if along.min(length - along) <= consecutive_m {
                continue;
            }
            let dx = pts[j].0 - pts[i].0;
            let dz = pts[j].1 - pts[i].1;
            min_sq = min_sq.min(dx * dx + dz * dz);
        }
    }
    min_sq.sqrt()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (k, len_a, len_b) = fit()?;
    println!("solved len_a = {len_a:.3} m len_b = {len_b:.3} m at k = {k:.6}");
    let built = build_plan(k, len_a, len_b);
    let spans = build_grade_spans(&built)?;
    let rough = course_json(&built, &spans, 0.0, 0.0, &[], &[], &[]);
    let rough_course = Course::from_str(&rough.to_string())?;
    let zones = build_zones(&built, &spans, &rough_course)?;
    let landmarks = build_landmarks(&rough_course);
    let named_segments = build_named_segments(&built, &spans, &rough_course)?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let value = course_json(
        &built,
        &spans,
        -0.5 * (min_x + max_x),
        -0.5 * (min_z + max_z),
        &zones,
        &landmarks,
        &named_segments,
    );
    let text = serde_json::to_string_pretty(&value)? + "\n";

    let scratch = PathBuf::from("/tmp/lonely_road.json");
    fs::write(&scratch, &text)?;
    let loaded = fs::read_to_string(&scratch)?;
    let course = Course::from_str(&loaded)?;
    println!("{}", ascii_map(&course));

    let report = lint_course(&course);
    println!("{}", report.format_summary());
    if report.error_count() > 0 || report.warning_count() > 0 {
        return Err(format!(
            "course-check failed: {} errors, {} warnings",
            report.error_count(),
            report.warning_count()
        )
        .into());
    }
    if report.metrics.minority_turn_fraction < 0.30 {
        return Err(format!(
            "minority turn fraction {:.1}% < 30%",
            report.metrics.minority_turn_fraction * 100.0
        )
        .into());
    }
    if report.metrics.straight_length_cv < 0.35 {
        return Err(format!(
            "straight CV {:.2} < 0.35",
            report.metrics.straight_length_cv
        )
        .into());
    }
    if report.metrics.max_straight_m > 1_800.0 {
        return Err(format!(
            "max straight {:.1} m > 1800 m",
            report.metrics.max_straight_m
        )
        .into());
    }
    let distinct_clear = min_distinct_leg_clearance(&course, 400.0);
    println!("distinct-leg clearance (>400 m along-track): {distinct_clear:.1} m");
    if distinct_clear < MIN_DISTINCT_LEG_CLEARANCE_M {
        return Err(format!(
            "distinct-leg clearance {distinct_clear:.1} m < {MIN_DISTINCT_LEG_CLEARANCE_M} m"
        )
        .into());
    }
    lap_report(&course);

    let mut baked = value;
    bake_centerline_into_route(&course, &mut baked)?;
    let baked_text = route_json_text(&baked)?;
    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/lonely_road/route.json");
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, &baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("replaced {}", dest.display());
    Ok(())
}
