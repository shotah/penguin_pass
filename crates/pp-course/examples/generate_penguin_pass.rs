//! Generate `godot/routes/penguin_pass/route.json`.
//!
//! The flagship 25 km alpine grand tour closed loop:
//!   Act 1: Valley village, wooden creek bridge, and flowing meadow S-bends
//!   Act 2: Winding forest gorge, scenic bends, and mid-climb viaduct balcony
//!   Act 3: Upper alpine ascent with two wide-spaced signature pass hairpins,
//!          a high stone viaduct, and the 10.9% summit kick
//!   Act 4: Panoramic curved high alpine ridge traverse (~800 m crest)
//!   Act 5: Fast, flowing canyon descent (zero switchback ladder) with a bold
//!          mountain-shoulder horseshoe and gorge viaduct
//!   Act 6: Sweeping valley return straightening onto the flat finish straight
//!
//! Straights and circular arcs keep radii exact; the two orthogonal closure
//! straights close the loop analytically to sub-millimetre accuracy while the
//! scale factor `k` fits the 3D centerline to `25_000` m. The arc sampler
//! matches `sample_arc` in `src/course.rs`.

use std::env;
use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, MAX_SPEED_MPS, Ride, acceleration_mps2, lint_course};
use serde_json::{Value, json};

const MIN_PLAN_CLEARANCE_220_M: f64 = 155.0;
const MIN_DISTINCT_LEG_CLEARANCE_M: f64 = 240.0;
const TARGET_LENGTH_M: f64 = 25_000.0;
const TARGET_ASCENT_MIN: f64 = 780.0;
const TARGET_ASCENT_MAX: f64 = 850.0;
const RIDGE_AMPLITUDE_PCT: f64 = 4.5;
const VIADUCT_LENGTH_M: f64 = 44.0;
const VIADUCT_DROP_M: f64 = 26.0;
const VALLEY_BRIDGE_START_M: f64 = 120.0;
const VALLEY_BRIDGE_LEN_M: f64 = 11.6;
const VALLEY_BRIDGE_DROP_M: f64 = 2.15;
const AVALANCHE_GALLERY_LENGTH_M: f64 = 72.0;
const ROCK_TUNNEL_LENGTH_M: f64 = 64.0;
const GALLERY_FEATURE_CLEARANCE_M: f64 = 60.0;
const GALLERY_MIN_RADIUS_AVALANCHE_M: f64 = 80.0;
const GALLERY_MIN_RADIUS_TUNNEL_M: f64 = 100.0;

#[derive(Clone, Copy)]
enum Step {
    /// Straight segment scaled by `k`.
    Line(f64),
    /// Straight segment whose length stays fixed (unscaled by `k`).
    FixedLine(f64),
    /// Half of the first closure straight (two halves flank a gentle ridge S-bend
    /// so every alpine straight stays well below the 950 m biome cap).
    ClosureAHalf,
    /// Second closure straight (oriented roughly South on the lower descent).
    ClosureB,
    /// Circular arc with fixed alpine radius (metres) and signed turn (degrees).
    Arc(f64, f64),
    /// Named horizontal distance marker.
    Mark(&'static str),
}

/// Organic 25 km alpine grand-tour plan.
///
/// Heading starts at 180 deg (-X, west) and turns a net -360 deg clockwise in
/// `(x, z)` back to 180 deg. The sum of all arc angles is exactly -360 deg:
///   Act 1: -35 + 25 - 50 - 30 = -90 deg                      (180 -> 90, North)
///   Act 2: -40 + 55 - 50 - 110 + 75 + 35 = -35 deg           (90 -> 55, NE)
///   Act 3: -35 + (18+94+18) - 30 + (-18-94-18) + 25 - 20 = -60 deg (55 -> -5, East)
///   Act 4: 12 - 12 + 14 - 14 - 35 + 30 - 55 = -60 deg        (-5 -> -65, SSE)
///   Act 5: -45 + 50 - 65 - 110 + 95 + 45 - 55 - 45 + 22 - 22 + 15 = -115 deg (-65 -> -180, West)
///   Total: -90 - 35 - 60 - 60 - 115 = -360 deg.
const PLAN: &[Step] = &[
    // --- Act 1: Valley village & flowing meadow river approach (~0 - 2.7 km) ---
    Step::FixedLine(600.0), // Village start straight, wooden creek bridge at 120 m, 0-300 m sprint
    Step::Arc(480.0, -35.0),
    Step::Line(340.0),
    Step::Mark("flat1_end"),
    Step::Arc(360.0, 25.0),
    Step::Line(360.0),
    Step::Arc(340.0, -50.0),
    Step::Line(400.0),
    Step::Arc(380.0, -30.0),
    Step::Line(283.0),
    Step::Mark("climb_start"),
    // --- Act 2: Winding forest gorge & mid-climb viaduct balcony (~2.7 - 7.1 km) ---
    Step::Arc(260.0, -40.0),
    Step::Line(510.0),
    Step::Mark("pitch1_end"),
    Step::Arc(200.0, 55.0),
    Step::Line(560.0),
    Step::Mark("pitch2_end"),
    Step::Arc(220.0, -50.0),
    Step::Line(580.0),
    Step::Arc(120.0, -110.0), // Big scenic sweeping mountain bend
    Step::Line(560.0),
    Step::Mark("breather_start"),
    Step::Arc(240.0, 75.0),
    Step::Mark("viaduct1_start"),
    Step::FixedLine(860.0), // Panoramic mid-climb balcony & Stone Viaduct 1 (<= 950 m cap)
    Step::Mark("viaduct1_end"),
    Step::Arc(300.0, 35.0),
    Step::Mark("breather_end"),
    // --- Act 3: Upper alpine ascent & compound-eased signature hairpin pair (~7.1 - 12.1 km) ---
    Step::Line(740.0),
    Step::Arc(240.0, -35.0),
    Step::Line(420.0),
    Step::Mark("hairpin1_start"),
    // Signature Pass Hairpin 1: smooth 3-arc compound easement (205 -> 92 -> 205 m, total +130 deg)
    Step::Arc(205.0, 18.0),
    Step::Arc(92.0, 94.0),
    Step::Arc(205.0, 18.0),
    Step::Mark("hairpin1_end"),
    Step::Line(760.0),
    Step::Arc(260.0, -30.0),
    Step::Line(440.0),
    Step::Mark("hairpin2_start"),
    // Signature Pass Hairpin 2: smooth 3-arc compound easement (210 -> 95 -> 210 m, total -130 deg)
    Step::Arc(210.0, -18.0),
    Step::Arc(95.0, -94.0),
    Step::Arc(210.0, -18.0),
    Step::Mark("hairpin2_end"),
    Step::Mark("viaduct2_start"),
    Step::FixedLine(380.0), // High alpine gorge balcony & Stone Viaduct 2
    Step::Mark("viaduct2_end"),
    Step::Mark("kick_start"),
    Step::Arc(260.0, 25.0),
    Step::FixedLine(500.0),
    Step::Arc(460.0, -20.0),
    Step::FixedLine(560.0), // 10.9% summit kick up to the Pass Saddle
    Step::Mark("ridge_start"),
    // --- Act 4: Panoramic high alpine ridge traverse (~12.1 - 15.1 km) ---
    Step::Arc(380.0, 12.0), // Gentle saddle S-sweep breaking summit kick from ridge straight
    Step::Arc(380.0, -12.0), // Net 0 deg: preserves East (-5 deg) heading for ClosureA
    Step::ClosureAHalf,     // Heading -5 deg (East) — first half of exact X closure
    Step::Arc(420.0, 14.0), // Gentle panoramic ridge S-bend (net 0 deg)
    Step::Arc(420.0, -14.0),
    Step::ClosureAHalf, // Heading -5 deg (East) — second half of exact X closure
    Step::Arc(520.0, -35.0),
    Step::Line(440.0),
    Step::Arc(420.0, 30.0),
    Step::Line(420.0),
    Step::Arc(360.0, -55.0),
    Step::Line(240.0),
    Step::Mark("descent_start"),
    // --- Act 5: Thrilling, fast, flowing alpine canyon descent (~15.1 - 24.5 km) ---
    Step::Line(620.0), // Combined with 240 m ridge lead-out = 860*k <= 950 m alpine cap
    Step::Arc(320.0, -45.0),
    Step::Line(720.0),
    Step::Mark("desc_chute1_end"),
    Step::Arc(280.0, 50.0),
    Step::Line(680.0),
    Step::Arc(240.0, -65.0),
    Step::Line(620.0),
    Step::Mark("desc_ease_start"),
    Step::Arc(165.0, -110.0), // Bold mountain-shoulder canyon horseshoe
    Step::Line(620.0),
    Step::Arc(200.0, 95.0),
    Step::Mark("desc_ease_end"),
    Step::Mark("viaduct3_start"),
    Step::FixedLine(680.0), // Descent gorge shelf & Stone Viaduct 3
    Step::Mark("viaduct3_end"),
    Step::Arc(320.0, 45.0),
    Step::ClosureB, // Heading -95 deg (South) — exact Z closure (orthogonal to ClosureA)
    Step::Arc(340.0, -55.0),
    Step::Line(800.0),
    Step::Mark("desc_chute2_end"),
    Step::Arc(380.0, -45.0),
    Step::Line(520.0),
    Step::Arc(420.0, 22.0), // Gentle sweeping valley-exit S-bend (keeps every straight <= 950 m)
    Step::Line(520.0),
    Step::Arc(420.0, -22.0),
    Step::Line(380.0),
    Step::Arc(440.0, 15.0),
    Step::Mark("flat2_start"),
    // --- Act 6: Valley meadow return & flat finish straight (~24.6 - 25.0 km) ---
    // Wraps seamlessly into the 600 m launch straight (340 + 600 = 940 m <= 950 m alpine cap).
    Step::FixedLine(340.0),
    Step::Mark("end"),
];

struct Built {
    segments: Vec<Value>,
    pieces: Vec<Piece>,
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

struct Piece {
    is_arc: bool,
    s0: f64,
    length: f64,
}

enum Span {
    Hold {
        length: f64,
        grade: f64,
    },
    Smooth {
        length: f64,
        to: f64,
    },
    Wave {
        length: f64,
        amplitude: f64,
        cycles: u32,
    },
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
            Step::ClosureAHalf => {
                heading_a = b.heading;
                b.line(len_a * 0.5);
            }
            Step::ClosureB => {
                heading_b = b.heading;
                b.line(len_b);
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
    if len_a < 180.0 || len_b < 180.0 {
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

fn angle_diff(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(TAU);
    if d > PI { d - TAU } else { d }
}

fn transition_len(delta: f64) -> f64 {
    // Keep the grade slope near 0.22 percentage points per meter.
    (delta.abs() * 1.5 / 0.22).clamp(36.0, 90.0)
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
            Span::Wave { .. } => grade = 0.0,
        }
    }
    rise
}

fn push_grade(out: &mut Vec<Span>, prev: &mut f64, grade: f64, length: f64) {
    if length <= 0.5 {
        return;
    }
    let delta = grade - *prev;
    if delta.abs() < 0.05 {
        out.push(Span::Hold {
            length,
            grade: *prev,
        });
        return;
    }
    let trans = transition_len(delta).min(length * 0.45);
    if let Some(Span::Hold {
        length: previous, ..
    }) = out.last_mut()
        && *previous > trans + 60.0
    {
        *previous -= trans;
        out.push(Span::Smooth {
            length: trans,
            to: grade,
        });
        out.push(Span::Hold { length, grade });
    } else {
        let steal = trans.min(length * 0.45);
        out.push(Span::Smooth {
            length: steal,
            to: grade,
        });
        if length - steal > 0.5 {
            out.push(Span::Hold {
                length: length - steal,
                grade,
            });
        }
    }
    *prev = grade;
}

fn scale_grades(spans: &mut [Span], alpha: f64) {
    for span in spans {
        match span {
            Span::Hold { grade, .. } => *grade *= alpha,
            Span::Smooth { to, .. } => *to *= alpha,
            Span::Wave { amplitude, .. } => *amplitude *= alpha,
        }
    }
}

fn build_climb_spans(built: &Built) -> Result<Vec<Span>, String> {
    let s_flat1 = built.mark("flat1_end")?;
    let s_climb = built.mark("climb_start")?;
    let s_p1 = built.mark("pitch1_end")?;
    let s_p2 = built.mark("pitch2_end")?;
    let s_b0 = built.mark("breather_start")?;
    let s_b1 = built.mark("breather_end")?;
    let s_h1_0 = built.mark("hairpin1_start")?;
    let s_h1_1 = built.mark("hairpin1_end")?;
    let s_h2_0 = built.mark("hairpin2_start")?;
    let s_h2_1 = built.mark("hairpin2_end")?;
    let s_v2_0 = built.mark("viaduct2_start")?;
    let s_v2_1 = built.mark("viaduct2_end")?;
    let s_ridge = built.mark("ridge_start")?;

    let mut out = Vec::new();
    let mut prev = 0.0;

    // Act 1: flat village straight, then gentle meadow approach (<= 1.7%, below climb_bounds threshold).
    out.push(Span::Hold {
        length: s_flat1,
        grade: 0.0,
    });
    push_grade(&mut out, &mut prev, 1.7, s_climb - s_flat1);

    // Act 2: progressive forest gorge climb -> mid-climb 2.0% breather & Stone Viaduct 1.
    push_grade(&mut out, &mut prev, 6.2, s_p1 - s_climb);
    push_grade(&mut out, &mut prev, 8.1, s_p2 - s_p1);
    push_grade(&mut out, &mut prev, 9.7, s_b0 - s_p2);

    // Protected ~1,380 m breather at 2.0% across the mid-climb balcony (including Stone Viaduct 1).
    let breather_len = s_b1 - s_b0;
    let b_in = transition_len(2.0 - prev).min(70.0);
    out.push(Span::Smooth {
        length: b_in,
        to: 2.0,
    });
    out.push(Span::Hold {
        length: breather_len - b_in,
        grade: 2.0,
    });
    prev = 2.0;

    // Act 3: upper alpine ascent, two wide-spaced signature hairpins, Stone Viaduct 2 balcony, and summit kick.
    push_grade(&mut out, &mut prev, 9.5, s_h1_0 - s_b1);
    push_grade(&mut out, &mut prev, 7.4, s_h1_1 - s_h1_0);
    push_grade(&mut out, &mut prev, 10.1, s_h2_0 - s_h1_1);
    push_grade(&mut out, &mut prev, 7.6, s_h2_1 - s_h2_0);

    // High Stone Viaduct 2 straight: 2.6% shelf (>= 2.5% so pp-segments keeps the upper climb unbroken,
    // <= 3.0% so crossing_on_straight places the viaduct cleanly on the straight).
    let v2_len = s_v2_1 - s_v2_0;
    let v2_in = transition_len(2.6 - prev).min(60.0);
    let v2_out = 55.0;
    let v2_hold = v2_len - v2_in - v2_out;
    if v2_hold < 140.0 {
        return Err(format!("viaduct 2 straight too short: hold {v2_hold:.1} m"));
    }
    out.push(Span::Smooth {
        length: v2_in,
        to: 2.6,
    });
    out.push(Span::Hold {
        length: v2_hold,
        grade: 2.6,
    });
    let kick_grade = 10.9;
    out.push(Span::Smooth {
        length: v2_out,
        to: kick_grade,
    });

    // Summit kick (~1,280 m at 10.9%) smoothly cresting to 0.0% at the Pass Saddle.
    let kick_total = s_ridge - s_v2_1;
    let crest_ramp = 85.0;
    let kick_hold = kick_total - crest_ramp;
    if kick_hold < 1_050.0 {
        return Err(format!("summit kick too short: {kick_hold:.1} m"));
    }
    out.push(Span::Hold {
        length: kick_hold,
        grade: kick_grade,
    });
    out.push(Span::Smooth {
        length: crest_ramp,
        to: 0.0,
    });

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - s_ridge).abs() > 1.0e-4 {
        return Err(format!("climb spans sum to {sum}, expected {s_ridge}"));
    }
    Ok(out)
}

fn build_descent_spans(built: &Built) -> Result<Vec<Span>, String> {
    let s_d0 = built.mark("descent_start")?;
    let s_c1 = built.mark("desc_chute1_end")?;
    let s_e0 = built.mark("desc_ease_start")?;
    let s_e1 = built.mark("desc_ease_end")?;
    let s_v3_0 = built.mark("viaduct3_start")?;
    let s_v3_1 = built.mark("viaduct3_end")?;
    let s_c2 = built.mark("desc_chute2_end")?;
    let s_flat2 = built.mark("flat2_start")?;

    let mut out = Vec::new();

    // Upper steep descent chute (-9.6%).
    let entry_ramp = 65.0;
    out.push(Span::Smooth {
        length: entry_ramp,
        to: -9.6,
    });
    out.push(Span::Hold {
        length: (s_c1 - s_d0) - entry_ramp,
        grade: -9.6,
    });
    let mut prev = -9.6;

    // Fast canyon S-bends (-9.2%).
    push_grade(&mut out, &mut prev, -9.2, s_e0 - s_c1);

    // Bold mountain-shoulder horseshoe & panoramic easing (-6.8%).
    push_grade(&mut out, &mut prev, -6.8, s_e1 - s_e0);

    // Descent gorge Stone Viaduct 3 shelf (-2.1%, stays < -1.0% and |grade| <= 3.0%).
    let v3_len = s_v3_1 - s_v3_0;
    let v3_in = 55.0;
    let v3_hold = 220.0;
    let v3_out = 55.0;
    let v3_side = (v3_len - v3_in - v3_hold - v3_out) / 2.0;
    if v3_side < 80.0 {
        return Err(format!("viaduct 3 straight too short: side {v3_side:.1} m"));
    }
    push_grade(&mut out, &mut prev, -8.8, v3_side);
    out.push(Span::Smooth {
        length: v3_in,
        to: -2.1,
    });
    out.push(Span::Hold {
        length: v3_hold,
        grade: -2.1,
    });
    out.push(Span::Smooth {
        length: v3_out,
        to: -9.6,
    });
    out.push(Span::Hold {
        length: v3_side,
        grade: -9.6,
    });
    prev = -9.6;

    // Fast lower canyon sweepers (-9.6%) into sweeping valley exit (-8.5% -> 0.0%).
    push_grade(&mut out, &mut prev, -9.6, s_c2 - s_v3_1);

    let exit_len = s_flat2 - s_c2;
    let exit_ramp = 85.0;
    push_grade(&mut out, &mut prev, -8.5, exit_len - exit_ramp);
    out.push(Span::Smooth {
        length: exit_ramp,
        to: 0.0,
    });

    let sum: f64 = out.iter().map(Span::length).sum();
    let expected = s_flat2 - s_d0;
    if (sum - expected).abs() > 1.0e-4 {
        return Err(format!("descent spans sum to {sum}, expected {expected}"));
    }
    Ok(out)
}

fn balance(built: &Built) -> Result<Vec<Span>, String> {
    let s_ridge = built.mark("ridge_start")?;
    let s_descent = built.mark("descent_start")?;
    let s_flat2 = built.mark("flat2_start")?;

    let climb = build_climb_spans(built)?;
    let mut descent = build_descent_spans(built)?;

    let climb_rise = rise_of(&climb);
    let descent_drop = -rise_of(&descent);
    if descent_drop < 1.0 || climb_rise < 1.0 {
        return Err(format!(
            "grade areas are not a climb and a descent ({climb_rise} / {descent_drop})"
        ));
    }
    let alpha = climb_rise / descent_drop;
    scale_grades(&mut descent, alpha);

    let steepest = descent.iter().fold(0.0_f64, |steep, span| {
        let grade = match *span {
            Span::Hold { grade, .. } => grade,
            Span::Smooth { to, .. } => to,
            Span::Wave { amplitude, .. } => -amplitude.abs(),
        };
        steep.min(grade)
    });
    if steepest < -10.5 {
        return Err(format!(
            "balanced descent reaches {steepest:.2}%, steeper than -10.5% (scale {alpha:.3})"
        ));
    }

    let ridge_len = s_descent - s_ridge;
    let cycles = if ridge_len >= 1_200.0 { 2 } else { 1 };
    let mut spans = Vec::new();
    spans.extend(climb);
    spans.push(Span::Wave {
        length: ridge_len,
        amplitude: RIDGE_AMPLITUDE_PCT,
        cycles,
    });
    spans.extend(descent);
    spans.push(Span::Hold {
        length: built.total_h - s_flat2,
        grade: 0.0,
    });

    let sum: f64 = spans.iter().map(Span::length).sum();
    if (sum - built.total_h).abs() > 1.0e-4 {
        return Err(format!("grade profile covers {sum} m of {}", built.total_h));
    }
    if rise_of(&spans).abs() > 1.0e-6 {
        return Err(format!("net elevation {} m", rise_of(&spans)));
    }
    Ok(spans)
}

impl Span {
    fn length(&self) -> f64 {
        match *self {
            Self::Hold { length, .. } | Self::Smooth { length, .. } | Self::Wave { length, .. } => {
                length
            }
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
            Self::Wave {
                length,
                amplitude,
                cycles,
            } => json!({
                "type": "wave",
                "length_m": length,
                "amplitude_pct": amplitude,
                "cycles": cycles,
            }),
        }
    }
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
                Span::Wave {
                    amplitude, cycles, ..
                } => amplitude * (TAU * f64::from(cycles) * t).sin(),
            };
        }
        prev = match *span {
            Span::Hold { grade, .. } => grade,
            Span::Smooth { to, .. } => to,
            Span::Wave { .. } => 0.0,
        };
        cursor = next_cursor;
    }
    prev
}

/// Convert a horizontal distance `s_h` along `spans` to exact 3D centerline metres.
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

struct ZoneStyle {
    enclosure: &'static str,
    cut_side: &'static str,
    scatter_density: f64,
    crowds: &'static str,
    furniture: &'static str,
}

fn zone_json(id: &str, start_m: f64, end_m: f64, style: &ZoneStyle) -> Value {
    json!({
        "id": id,
        "start_m": (start_m * 10.0).round() / 10.0,
        "end_m": (end_m * 10.0).round() / 10.0,
        "enclosure": style.enclosure,
        "cut_side": style.cut_side,
        "scatter_density": style.scatter_density,
        "crowds": style.crowds,
        "furniture": style.furniture,
    })
}

fn build_zones(
    built: &Built,
    spans: &[Span],
    course: &Course,
    crest_m: f64,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_flat1 = m3d("flat1_end")?;
    let s_climb = m3d("climb_start")?;
    let s_p1 = m3d("pitch1_end")?;
    let s_p2 = m3d("pitch2_end")?;
    let s_b0 = m3d("breather_start")?;
    let s_b1 = m3d("breather_end")?;
    let s_h1_0 = m3d("hairpin1_start")?;
    let s_h1_1 = m3d("hairpin1_end")?;
    let s_h2_0 = m3d("hairpin2_start")?;
    let s_h2_1 = m3d("hairpin2_end")?;
    let s_v2_1 = m3d("viaduct2_end")?;
    let s_ridge = m3d("ridge_start")?;
    let s_descent = m3d("descent_start")?;
    let s_c1 = m3d("desc_chute1_end")?;
    let s_e0 = m3d("desc_ease_start")?;
    let s_v3_0 = m3d("viaduct3_start")?;
    let s_v3_1 = m3d("viaduct3_end")?;
    let s_flat2 = m3d("flat2_start")?;

    // Build contiguous, strictly non-overlapping 6-act compression -> release zones.
    let mut zones: Vec<Value> = Vec::new();
    let mut cursor = 0.0_f64;
    let mut push = |id: &str,
                    end_m: f64,
                    enclosure: &'static str,
                    cut_side: &'static str,
                    scatter_density: f64,
                    crowds: &'static str,
                    furniture: &'static str| {
        let clamped = end_m.min(total);
        if clamped > cursor + 1.0 {
            let style = ZoneStyle {
                enclosure,
                cut_side,
                scatter_density,
                crowds,
                furniture,
            };
            zones.push(zone_json(id, cursor, clamped, &style));
            cursor = clamped;
        }
    };

    // Act 1: Valley Village & Meadow River Bends
    push(
        "valley-village",
        520.0,
        "village-lane",
        "none",
        0.35,
        "high",
        "stone-wall",
    );
    push(
        "meadow-river-bends",
        s_flat1 + 320.0,
        "open",
        "none",
        0.85,
        "low",
        "wood-fence",
    );
    push(
        "river-bench-approach",
        s_climb,
        "open-left",
        "right",
        0.95,
        "low",
        "wood-fence",
    );

    // Act 2: Lower Forest Gorge Climb & Mid-Climb Viaduct 1 Balcony
    let p1_span = s_p1 - s_climb;
    push(
        "lower-pine-gorge",
        s_climb + p1_span * 0.48,
        "forest-tunnel",
        "left",
        1.25,
        "normal",
        "none",
    );
    push(
        "gorge-granite-cut",
        s_p1,
        "canyon-cut",
        "right",
        1.15,
        "normal",
        "stone-wall",
    );

    let p2_span = s_p2 - s_p1;
    push(
        "spruce-corridor",
        s_p1 + p2_span * 0.35,
        "forest-tunnel",
        "left",
        1.25,
        "normal",
        "none",
    );
    push(
        "gorge-meadow-clearing",
        s_p1 + p2_span * 0.70,
        "open-right",
        "left",
        0.75,
        "normal",
        "wood-fence",
    );
    push(
        "upper-spruce-entry",
        s_p2,
        "forest-tunnel",
        "right",
        1.25,
        "normal",
        "none",
    );

    // Upper Act 2 steep 9.7% ramp (~1.6 km): ~230 m compression/release beats (~85-95 s at 200 W)
    let g_span = s_b0 - s_p2;
    let g_n = (g_span / 230.0).ceil().max(1.0) as usize;
    let g_styles = [
        (
            "deep-forest-tunnel",
            "forest-tunnel",
            "right",
            1.30,
            "normal",
            "none",
        ),
        (
            "gorge-ledge-view",
            "open-left",
            "right",
            0.65,
            "high",
            "stone-wall",
        ),
        (
            "rock-chimney-climb",
            "canyon-cut",
            "both",
            1.10,
            "normal",
            "stone-wall",
        ),
        (
            "spruce-balcony",
            "open-right",
            "left",
            0.70,
            "high",
            "stone-wall",
        ),
        (
            "canyon-shadow-wall",
            "forest-tunnel",
            "left",
            1.25,
            "normal",
            "none",
        ),
        (
            "gorge-overlook",
            "open-left",
            "right",
            0.65,
            "high",
            "parapet",
        ),
        (
            "balcony-entry",
            "open-right",
            "left",
            0.70,
            "high",
            "parapet",
        ),
    ];
    for i in 0..g_n {
        let end = s_p2 + g_span * (i + 1) as f64 / g_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = g_styles[i % g_styles.len()];
        let id = if i < g_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn);
    }

    // Mid-climb panoramic breather & Stone Viaduct 1 (~2.0% grade, ~6.2 m/s -> ~450 m beats)
    push(
        "viaduct1-balcony-west",
        s_b0 + (s_b1 - s_b0) * 0.35,
        "open-right",
        "left",
        0.55,
        "high",
        "parapet",
    );
    push(
        "viaduct1-balcony",
        s_b0 + (s_b1 - s_b0) * 0.70,
        "open-right",
        "left",
        0.55,
        "high",
        "parapet",
    );
    push(
        "viaduct1-terrace",
        s_b1,
        "open-right",
        "left",
        0.55,
        "high",
        "parapet",
    );

    // Act 3: Upper Alpine Ascent & Signature Compound Hairpins (9.5% - 10.9%)
    // At 200 W (~2.3-2.6 m/s), ~240 m sub-zones give true compression -> release every ~85-100 s.
    let r1_span = s_h1_0 - s_b1;
    let r1_n = (r1_span / 230.0).ceil().max(1.0) as usize;
    let r1_styles = [
        (
            "alpine-ramp-tunnel",
            "forest-tunnel",
            "left",
            1.15,
            "normal",
            "stone-wall",
        ),
        (
            "alpine-ramp-balcony",
            "open-right",
            "left",
            0.60,
            "high",
            "parapet",
        ),
        (
            "alpine-ramp-cut",
            "canyon-cut",
            "both",
            0.90,
            "normal",
            "stone-wall",
        ),
        (
            "alpine-ramp-ledge",
            "open-left",
            "right",
            0.60,
            "high",
            "parapet",
        ),
        (
            "hairpin1-approach",
            "open-left",
            "right",
            0.55,
            "high",
            "parapet",
        ),
    ];
    for i in 0..r1_n {
        let end = s_b1 + r1_span * (i + 1) as f64 / r1_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = r1_styles[i % r1_styles.len()];
        let id = if i < r1_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn);
    }

    // Hairpin 1 turns RIGHT (+130 deg): inside wall on right, open valley drop on left.
    push(
        "hairpin1-terrace",
        s_h1_1,
        "open-left",
        "right",
        0.50,
        "high",
        "parapet",
    );

    // Traverse between Hairpin 1 and Hairpin 2 (10.1%)
    let t_span = s_h2_0 - s_h1_1;
    let t_n = (t_span / 220.0).ceil().max(1.0) as usize;
    let t_styles = [
        (
            "traverse-wall-a",
            "canyon-cut",
            "right",
            0.85,
            "normal",
            "stone-wall",
        ),
        (
            "traverse-balcony-a",
            "open-left",
            "right",
            0.55,
            "high",
            "parapet",
        ),
        (
            "traverse-pasture",
            "open",
            "none",
            0.65,
            "high",
            "wood-fence",
        ),
        (
            "traverse-wall-b",
            "canyon-cut",
            "left",
            0.80,
            "normal",
            "stone-wall",
        ),
        (
            "hairpin2-approach",
            "open-right",
            "left",
            0.55,
            "high",
            "parapet",
        ),
    ];
    for i in 0..t_n {
        let end = s_h1_1 + t_span * (i + 1) as f64 / t_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = t_styles[i % t_styles.len()];
        let id = if i < t_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn);
    }

    // Hairpin 2 turns LEFT (-130 deg): inside wall on left, open valley drop on right.
    push(
        "hairpin2-terrace",
        s_h2_1,
        "open-right",
        "left",
        0.50,
        "high",
        "parapet",
    );

    // High Viaduct 2 Gorge Balcony
    push(
        "viaduct2-gorge",
        s_v2_1,
        "canyon-cut",
        "both",
        0.55,
        "high",
        "parapet",
    );

    // Final 10.9% Summit Kick (~1.25 km -> ~210 m compression/release beats)
    let k_span = s_ridge - s_v2_1;
    let k_n = (k_span / 210.0).ceil().max(1.0) as usize;
    let k_styles = [
        (
            "summit-kick-wall",
            "canyon-cut",
            "left",
            0.70,
            "high",
            "stone-wall",
        ),
        (
            "summit-kick-balcony",
            "open-right",
            "left",
            0.50,
            "high",
            "parapet",
        ),
        (
            "summit-kick-cut",
            "canyon-cut",
            "both",
            0.65,
            "high",
            "stone-wall",
        ),
        (
            "summit-kick-ramp",
            "open-left",
            "right",
            0.45,
            "high",
            "parapet",
        ),
        (
            "summit-kick-shelf",
            "open-right",
            "left",
            0.45,
            "high",
            "parapet",
        ),
        (
            "summit-crest-gate",
            "open",
            "none",
            0.45,
            "high",
            "stone-wall",
        ),
    ];
    for i in 0..k_n {
        let end = s_v2_1 + k_span * (i + 1) as f64 / k_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = k_styles[i % k_styles.len()];
        let id = if i < k_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn);
    }

    // Act 4: Pass Saddle & High Alpine Ridge Traverse
    let saddle_end = (crest_m + 350.0).min(s_descent - 900.0);
    push(
        "pass-saddle",
        saddle_end,
        "open",
        "none",
        0.55,
        "high",
        "stone-wall",
    );
    let ridge_span = s_descent - saddle_end;
    push(
        "high-ridge-traverse",
        saddle_end + ridge_span * 0.34,
        "open-right",
        "left",
        0.65,
        "normal",
        "stone-wall",
    );
    push(
        "high-ridge-balcony",
        saddle_end + ridge_span * 0.68,
        "open-left",
        "right",
        0.60,
        "normal",
        "parapet",
    );
    push(
        "high-ridge-overlook",
        s_descent,
        "open",
        "none",
        0.60,
        "normal",
        "parapet",
    );

    // Act 5: Fast Sweeping Canyon Descent
    push(
        "upper-descent-gorge",
        s_c1,
        "canyon-cut",
        "both",
        0.85,
        "low",
        "guardrail",
    );
    push(
        "canyon-chute-overlook",
        s_e0,
        "open-left",
        "right",
        0.70,
        "low",
        "guardrail",
    );
    push(
        "horseshoe-overlook",
        s_v3_0,
        "open-right",
        "left",
        0.65,
        "normal",
        "parapet",
    );
    push(
        "viaduct3-canyon",
        s_v3_1 + 550.0,
        "canyon-cut",
        "both",
        0.80,
        "low",
        "guardrail",
    );
    let lower_mid = 0.5 * (s_v3_1 + 550.0 + s_flat2);
    push(
        "lower-canyon-sweepers",
        lower_mid,
        "open-left",
        "right",
        0.90,
        "low",
        "guardrail",
    );
    push(
        "valley-return-meadow",
        s_flat2,
        "open",
        "none",
        0.80,
        "normal",
        "wood-fence",
    );

    // Act 6: Village Finish Straight
    push(
        "village-finish",
        total,
        "village-lane",
        "none",
        0.35,
        "high",
        "stone-wall",
    );

    // Guarantee final zone ends exactly within course length (rounded down slightly if needed).
    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((total * 100.0).floor() / 100.0);
    }

    Ok(zones)
}

fn build_landmarks(
    built: &Built,
    spans: &[Span],
    course: &Course,
    crest_m: f64,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_flat1 = m3d("flat1_end")?;
    let s_climb = m3d("climb_start")?;
    let s_p1 = m3d("pitch1_end")?;
    let s_p2 = m3d("pitch2_end")?;
    let s_v1_0 = m3d("viaduct1_start")?;
    let s_h1_1 = m3d("hairpin1_end")?;
    let s_h2_0 = m3d("hairpin2_start")?;
    let s_v2_1 = m3d("viaduct2_end")?;
    let s_ridge = m3d("ridge_start")?;

    // Place "meadow" on the straight leading into pitch2_end so it sits cleanly inside the forward cone.
    let meadow_m = ((s_p1 + s_p2) * 0.55).round();
    let mill_m = ((s_flat1 + s_climb) * 0.52).round();
    let herd_m = (s_v1_0 + 180.0).round();
    let animals_m = ((s_h1_1 + s_h2_0) * 0.50).round();
    let sign_m = ((s_v2_1 + s_ridge) * 0.55).round();

    Ok(vec![
        json!({
            "id": "village",
            "distance_m": 45.0,
            "side": "left",
            "road_m": 42.0,
            "footprint_m": 42.0,
            "parallel_to_road": true,
        }),
        json!({
            "id": "mill",
            "distance_m": mill_m,
            "side": "right",
            "road_m": 28.0,
            "footprint_m": 12.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "meadow",
            "distance_m": meadow_m,
            "side": "right",
            "road_m": 22.0,
            "footprint_m": 15.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "herd",
            "distance_m": herd_m,
            "side": "right",
            "road_m": 24.0,
            "footprint_m": 15.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "animals",
            "distance_m": animals_m,
            "side": "right",
            "road_m": 24.0,
            "footprint_m": 12.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "sign",
            "distance_m": sign_m,
            "side": "right",
            "road_m": 15.0,
            "footprint_m": 4.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "hut",
            "distance_m": crest_m.round(),
            "side": "left",
            "road_m": 15.0,
            "footprint_m": 5.5,
            "parallel_to_road": false,
        }),
    ])
}

fn build_named_segments(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_climb = m3d("climb_start")?;
    let s_b0 = m3d("breather_start")?;
    let s_b1 = m3d("breather_end")?;
    let s_ridge = m3d("ridge_start")?;

    Ok(vec![
        json!({
            "id": "sprint",
            "name": "Village Creek Sprint",
            "kind": "sprint",
            "start_m": 0.0,
            "end_m": 300.0,
        }),
        json!({
            "id": "forest-gorge",
            "name": "Forest Gorge Climb",
            "kind": "climb",
            "start_m": (s_climb - 100.0).round(),
            "end_m": s_b0.round(),
            "category": "Cat 2",
        }),
        json!({
            "id": "col-du-pingouin",
            "name": "Col du Pingouin",
            "kind": "climb",
            "start_m": (s_b1 - 80.0).round(),
            "end_m": s_ridge.round(),
            "category": "Cat 1",
        }),
    ])
}

#[derive(Default)]
struct CourseExtras<'a> {
    crossings: &'a [Value],
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    galleries: &'a [Value],
}

fn course_json(
    built: &Built,
    spans: &[Span],
    start_x: f64,
    start_z: f64,
    extras: &CourseExtras<'_>,
) -> Value {
    let mut obj = json!({
        "name": "Penguin Pass",
        "description": "25 km flagship alpine grand tour: valley village, winding forest gorge, mid-climb viaduct, upper pass hairpins, panoramic alpine ridge, and a fast flowing descent back to the start arch.",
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
    if !extras.named_segments.is_empty() {
        obj["named_segments"] = json!(extras.named_segments);
    }
    if !extras.galleries.is_empty() {
        obj["galleries"] = json!(extras.galleries);
    }
    obj
}

fn deck_on_line_piece(built: &Built, start_m: f64, deck_m: f64, arc_margin_m: f64) -> bool {
    let end_m = start_m + deck_m;
    for piece in &built.pieces {
        if !piece.is_arc {
            continue;
        }
        let p0 = piece.s0;
        let p1 = piece.s0 + piece.length;
        if p1 <= start_m + arc_margin_m || p0 >= end_m - arc_margin_m {
            continue;
        }
        return false;
    }
    built.pieces.iter().any(|piece| {
        !piece.is_arc
            && piece.s0 + arc_margin_m <= start_m
            && end_m <= piece.s0 + piece.length - arc_margin_m
    })
}

/// Picks a deck start on a straight segment near `target_m`, with arc margin and mild grade.
fn crossing_on_straight(
    built: &Built,
    course: &Course,
    target_m: f64,
    deck_m: f64,
) -> Result<f64, String> {
    const ARC_MARGIN_M: f64 = 40.0;
    const GRADE_LIMIT: f64 = 3.0;
    const WINDOW_M: f64 = 500.0;
    let length = course.length_m();
    let mut best: Option<(f64, f64)> = None;
    let mut start = (target_m - WINDOW_M).max(ARC_MARGIN_M);
    let limit = (target_m + WINDOW_M).min(length - deck_m - ARC_MARGIN_M);
    while start <= limit {
        if deck_on_line_piece(built, start, deck_m, ARC_MARGIN_M) {
            let g0 = f64::from(course.grade_pct_at(start));
            let g1 = f64::from(course.grade_pct_at(start + deck_m));
            let peak = g0.abs().max(g1.abs());
            if peak <= GRADE_LIMIT {
                let window = (start + deck_m * 0.5 - target_m).abs();
                let score = window + peak * 8.0;
                if best.is_none_or(|(_, best_score)| score < best_score) {
                    best = Some((start, score));
                }
            }
        }
        start += 2.0;
    }
    best.map(|(start, _)| start).ok_or_else(|| {
        format!("no straight deck near {target_m:.0} m (±{WINDOW_M:.0} m, grade ≤{GRADE_LIMIT}%)")
    })
}

fn min_radius_along(course: &Course, start_m: f64, length_m: f64) -> f64 {
    if length_m <= 0.0 {
        return f64::MAX;
    }
    let mut min_radius = f64::MAX;
    let mut d = start_m;
    let end = start_m + length_m;
    while d <= end {
        let curvature = f64::from(course.signed_curvature_at(d)).abs();
        if curvature > 1.0e-6 {
            min_radius = min_radius.min(1.0 / curvature);
        }
        d += 4.0;
    }
    min_radius
}

/// Picks a gallery start on a straight near `target_m` with a minimum bend radius.
fn gallery_on_straight(
    built: &Built,
    course: &Course,
    target_m: f64,
    length_m: f64,
    min_radius_m: f64,
) -> Result<f64, String> {
    const ARC_MARGIN_M: f64 = 12.0;
    const WINDOW_M: f64 = 450.0;
    let lap = course.length_m();
    let mut best: Option<(f64, f64)> = None;
    let mut start = (target_m - WINDOW_M).max(ARC_MARGIN_M);
    let limit = (target_m + WINDOW_M).min(lap - length_m - ARC_MARGIN_M);
    while start <= limit {
        if deck_on_line_piece(built, start, length_m, ARC_MARGIN_M) {
            let radius = min_radius_along(course, start, length_m);
            if radius >= min_radius_m {
                let window = (start + length_m * 0.5 - target_m).abs();
                if best.is_none_or(|(_, best_score)| window < best_score) {
                    best = Some((start, window));
                }
            }
        }
        start += 2.0;
    }
    best.map(|(start, _)| start).ok_or_else(|| {
        format!(
            "no straight gallery slot near {target_m:.0} m (±{WINDOW_M:.0} m, radius ≥{min_radius_m:.0} m)"
        )
    })
}

fn interval_clearance_m(start_a: f64, end_a: f64, start_b: f64, end_b: f64) -> f64 {
    if end_a < start_b {
        start_b - end_a
    } else if end_b < start_a {
        start_a - end_b
    } else {
        0.0
    }
}

fn build_galleries(
    built: &Built,
    spans: &[Span],
    course: &Course,
    plan_scale_k: f64,
    crossings: &[Value],
    landmarks: &[Value],
    named_segments: &[Value],
) -> Result<Vec<Value>, String> {
    let total = course.length_m();

    // --- Alpine Avalanche Gallery (Act 3 summit-kick cliff shelf) ---
    // Final unscaled 560 m straight at 10.9% between the last summit easement and Pass Saddle.
    let h_ridge = built.mark("ridge_start")?;
    let summit_kick_straight_h = 560.0;
    let summit_kick_start_h = h_ridge - summit_kick_straight_h;
    let avalanche_target_h =
        summit_kick_start_h + (summit_kick_straight_h - AVALANCHE_GALLERY_LENGTH_M) * 0.5;
    let avalanche_target = h_to_3d(spans, total, avalanche_target_h);
    let avalanche_start = gallery_on_straight(
        built,
        course,
        avalanche_target,
        AVALANCHE_GALLERY_LENGTH_M,
        GALLERY_MIN_RADIUS_AVALANCHE_M,
    )?;

    // Summit-kick shelf zones (`summit-kick-shelf`, `summit-kick-balcony`) open to the right
    // with the rock cut on the rider's left — colonnade faces the valley below.
    let avalanche_open_side = "right";

    // --- Alpine Rock Tunnel (Act 5 lower-canyon sweeper straight) ---
    let h_chute2 = built.mark("desc_chute2_end")?;
    let lower_sweeper_straight_h = 800.0 * plan_scale_k;
    let tunnel_target_h = h_chute2 - lower_sweeper_straight_h
        + (lower_sweeper_straight_h - ROCK_TUNNEL_LENGTH_M) * 0.5;
    let tunnel_target = h_to_3d(spans, total, tunnel_target_h);
    let tunnel_start = gallery_on_straight(
        built,
        course,
        tunnel_target,
        ROCK_TUNNEL_LENGTH_M,
        GALLERY_MIN_RADIUS_TUNNEL_M,
    )?;

    let mut obstacles: Vec<(f64, f64)> = crossings
        .iter()
        .map(|entry| {
            let start = entry["start_m"].as_f64().unwrap_or(0.0);
            let len = entry["length_m"].as_f64().unwrap_or(0.0);
            (start, len)
        })
        .collect();
    for landmark in landmarks {
        let center = landmark["distance_m"].as_f64().unwrap_or(0.0);
        let road = landmark["footprint_m"].as_f64().unwrap_or(12.0);
        obstacles.push((center - road * 0.5, road));
    }
    for segment in named_segments {
        let start = segment["start_m"].as_f64().unwrap_or(0.0);
        let end = segment["end_m"].as_f64().unwrap_or(start);
        obstacles.push((start - 8.0, 16.0));
        obstacles.push((end - 8.0, 16.0));
    }

    for (label, start, len) in [
        (
            "avalanche gallery",
            avalanche_start,
            AVALANCHE_GALLERY_LENGTH_M,
        ),
        ("rock tunnel", tunnel_start, ROCK_TUNNEL_LENGTH_M),
    ] {
        let g0 = start;
        let g1 = start + len;
        for (obs_start, obs_len) in &obstacles {
            let gap = interval_clearance_m(g0, g1, *obs_start, obs_start + obs_len);
            if gap < GALLERY_FEATURE_CLEARANCE_M {
                return Err(format!(
                    "{label} at {start:.1}..{:.1} m has only {gap:.1} m clearance to feature at {obs_start:.1} m (need {GALLERY_FEATURE_CLEARANCE_M} m)",
                    start + len
                ));
            }
        }
    }

    Ok(vec![
        json!({
            "start_m": (avalanche_start * 10.0).round() / 10.0,
            "length_m": AVALANCHE_GALLERY_LENGTH_M,
            "kind": "avalanche-gallery",
            "open_side": avalanche_open_side,
        }),
        json!({
            "start_m": (tunnel_start * 10.0).round() / 10.0,
            "length_m": ROCK_TUNNEL_LENGTH_M,
            "kind": "rock-tunnel",
        }),
    ])
}

fn report_galleries(course: &Course, galleries: &[Value]) {
    println!("galleries:");
    for entry in galleries {
        let start = entry["start_m"].as_f64().unwrap_or(0.0);
        let len = entry["length_m"].as_f64().unwrap_or(0.0);
        let kind = entry["kind"].as_str().unwrap_or("?");
        let open = entry["open_side"].as_str().unwrap_or("—");
        let mid = start + len * 0.5;
        let grade = course.grade_pct_at(mid);
        let radius = min_radius_along(course, start, len);
        let radius_label = if radius.is_finite() && radius < 1.0e12 {
            format!("{radius:>6.1} m")
        } else {
            "straight".to_owned()
        };
        println!(
            "  {start:>9.1}..{end:>9.1} m  {kind:<17} open={open:<5} grade {grade:>6.2}%  min_radius {radius_label}",
            end = start + len,
        );
    }
}

fn build_crossings(built: &Built, course: &Course) -> Result<Vec<Value>, String> {
    let v1_mid = 0.5 * (built.mark("viaduct1_start")? + built.mark("viaduct1_end")?);
    let v2_mid = 0.5 * (built.mark("viaduct2_start")? + built.mark("viaduct2_end")?);
    let v3_mid = 0.5 * (built.mark("viaduct3_start")? + built.mark("viaduct3_end")?);

    let v1 = crossing_on_straight(built, course, v1_mid, VIADUCT_LENGTH_M)?;
    let v2 = crossing_on_straight(built, course, v2_mid, VIADUCT_LENGTH_M)?;
    let v3 = crossing_on_straight(built, course, v3_mid, VIADUCT_LENGTH_M)?;
    Ok(vec![
        json!({
            "start_m": VALLEY_BRIDGE_START_M,
            "length_m": VALLEY_BRIDGE_LEN_M,
            "drop_m": VALLEY_BRIDGE_DROP_M,
            "surface": "wooden-boards",
        }),
        json!({
            "start_m": v1,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
        json!({
            "start_m": v2,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
        json!({
            "start_m": v3,
            "length_m": VIADUCT_LENGTH_M,
            "drop_m": VIADUCT_DROP_M,
            "surface": "smooth",
        }),
    ])
}

fn report_crossings(course: &Course, crossings: &[Value]) {
    println!("crossings:");
    for entry in crossings {
        let start = entry["start_m"].as_f64().unwrap_or(0.0);
        let len = entry["length_m"].as_f64().unwrap_or(0.0);
        let mid = start + len * 0.5;
        let elev = course.elevation_at(mid);
        let grade = course.grade_pct_at(mid);
        let surface = entry["surface"].as_str().unwrap_or("?");
        println!(
            "  {start:>9.1}..{end:>9.1} m  elev {elev:>7.2} m  grade {grade:>6.2}%  {surface}",
            end = start + len,
        );
    }
}

fn print_spans(spans: &[Span]) {
    println!("horizontal_m length_m kind grade_pct");
    let mut cursor = 0.0;
    for span in spans {
        let (kind, grade) = match *span {
            Span::Hold { grade, .. } => ("hold", grade),
            Span::Smooth { to, .. } => ("smooth_to", to),
            Span::Wave {
                amplitude, cycles, ..
            } => {
                println!(
                    "{cursor:>12.1} {length:>8.1} wave ±{amplitude:.2} x{cycles}",
                    length = span.length()
                );
                cursor += span.length();
                continue;
            }
        };
        println!(
            "{cursor:>12.1} {length:>8.1} {kind:<10} {grade:>7.2}",
            length = span.length()
        );
        cursor += span.length();
    }
}

fn fit() -> Result<(f64, f64, f64), String> {
    let mut k = 1.00;
    for _ in 0..16 {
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
        if length_err < 2.0 && (TARGET_ASCENT_MIN..=TARGET_ASCENT_MAX).contains(&ascent) {
            return Ok((k, len_a, len_b));
        }
        // Adjust k toward TARGET_LENGTH_M (damped because fixed straights/arcs don't scale).
        k *= 1.0 + (TARGET_LENGTH_M - length) / length * 1.15;
        let bounds = 0.65..1.45;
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
    for i in 0..n {
        let d = i as f64 * step;
        let g = course.grade_pct_at(d);
        min_g = min_g.min(g);
        max_g = max_g.max(g);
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
        "spec length={length:.3} ascent={ascent:.3} grade={min_g:.2}..{max_g:.2} jump={max_jump:.3} radius={min_radius:.2} clear@220m={clear_220:.2}({a220}..{b220}) clear@400m={clear_400:.2}({a400}..{b400}) box={dx:.1}x{dz:.1} center=({cx:.2},{cz:.2})"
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
    let dest = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../godot/routes/penguin_pass/route.json");
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, text)?;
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
    let crossings = build_crossings(&built, &rough_course)?;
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
    let zones = build_zones(&built, &spans, &rough_course, crest_at)?;
    let landmarks = build_landmarks(&built, &spans, &rough_course, crest_at)?;
    let named_segments = build_named_segments(&built, &spans, &rough_course)?;
    let galleries = build_galleries(
        &built,
        &spans,
        &rough_course,
        k,
        &crossings,
        &landmarks,
        &named_segments,
    )?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let value = course_json(
        &built,
        &spans,
        -0.5 * (min_x + max_x),
        -0.5 * (min_z + max_z),
        &CourseExtras {
            crossings: &crossings,
            zones: &zones,
            landmarks: &landmarks,
            named_segments: &named_segments,
            galleries: &galleries,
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
