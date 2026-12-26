//! Generate `godot/routes/welcome_to_the_jungle/route.json`.
//!
//! A 12 km asymmetric karst river-valley ring. The plan is authored from the
//! stilt village, then rotated so distance 0 sits on the lookout crest: flat
//! crest launch, grove descent and ruin vista, stilt village, river sprint and
//! twin stone-arch crossing, canopy ruin arch, waterfall bend, and the
//! staircase karst climb back to the lookout. Sweeping 148–218 m radii and
//! mixed left/right turns keep the planform distinct from Lonely Road, the
//! Figure-8 circuits, and Penguin Pass.

mod features;

use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

use features::{build_crossings, build_rivers};

const TARGET_LENGTH_M: f64 = 12_000.0;
const TARGET_LENGTH_TOL_M: f64 = 20.0;
const TARGET_ASCENT_MIN: f64 = 170.0;
const TARGET_ASCENT_MAX: f64 = 210.0;
const DESIGN_MAX_STRAIGHT_M: f64 = 1_400.0;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    FixedLine(f64),
    ClosureA,
    ClosureB,
    Arc(f64, f64),
    Mark(&'static str),
}

/// Winding karst river-valley ring. Heading starts east; ClosureA runs north
/// and ClosureB runs west so the 2×2 solver can close the loop. Radii stay in
/// the 148–218 m sweeper band. Consecutive `Line` steps are never stacked.
///
/// Designed turns (last arc closes heading): L 839° / R 479°, minority 36.3%.
const PLAN: &[Step] = &[
    // Act 1: stilt-village launch, river sprint, twin stone-arch crossing
    Step::FixedLine(250.0),
    Step::Mark("start_flat_end"),
    Step::Arc(210.0, 48.0),
    Step::Line(168.0),
    Step::Mark("river_bend"),
    Step::Arc(165.0, -62.0),
    Step::Mark("bridge_start"),
    Step::Line(310.0),
    Step::Mark("bridge"),
    Step::Arc(188.0, 55.0),
    Step::Line(188.0),
    Step::Arc(152.0, -41.0),
    Step::Line(230.0),
    // Act 2: canopy corridor, ruin arch, waterfall bend, turn north
    Step::Mark("canopy_start"),
    Step::Arc(176.0, 52.0),
    Step::Line(270.0),
    Step::Mark("arch"),
    Step::Arc(148.0, -28.0),
    Step::Mark("waterfall"),
    Step::Line(190.0),
    Step::Arc(205.0, 66.0),
    Step::Mark("closure_a_start"),
    Step::ClosureA,
    Step::Mark("closure_a_end"),
    // Act 3: staircase karst climb
    Step::Arc(182.0, -45.0),
    Step::Line(210.0),
    Step::Mark("climb_start"),
    Step::Arc(158.0, 78.0),
    Step::Line(176.0),
    Step::Arc(170.0, -62.0),
    Step::Mark("stair_mid"),
    Step::Line(158.0),
    Step::Arc(194.0, 70.0),
    Step::Line(240.0),
    Step::Arc(150.0, -51.0),
    Step::Line(188.0),
    Step::Arc(200.0, 100.0),
    // Act 4: lookout crest on the westbound ridge
    Step::Mark("closure_b_start"),
    Step::ClosureB,
    Step::Mark("crest"),
    Step::Arc(175.0, -18.0),
    Step::Mark("crest_straight"),
    Step::Line(340.0),
    Step::Mark("closure_b_end"),
    // Act 5: grove descent and ruin vista
    Step::Arc(168.0, 76.0),
    Step::Line(188.0),
    Step::Arc(186.0, -34.0),
    Step::Line(210.0),
    Step::Mark("grove"),
    Step::Arc(155.0, 52.0),
    Step::Line(480.0),
    Step::Arc(192.0, -46.0),
    Step::Line(360.0),
    Step::Arc(160.0, 58.0),
    Step::Line(196.0),
    Step::Mark("ruin"),
    Step::Arc(174.0, -40.0),
    Step::Line(220.0),
    // Act 6: valley return to the village
    Step::Mark("valley_return"),
    Step::Arc(218.0, 70.0),
    Step::Line(280.0),
    Step::Arc(148.0, -28.0),
    Step::Line(164.0),
    Step::Arc(198.0, 42.0),
    Step::Line(176.0),
    Step::Arc(166.0, -24.0),
    Step::Line(148.0),
    Step::Arc(184.0, 72.0),
    Step::Mark("finish_flat_start"),
    Step::FixedLine(220.0),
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

fn assert_plan_shape() -> Result<(), String> {
    let mut prev_line = false;
    let mut radii = Vec::new();
    for step in PLAN {
        match *step {
            Step::Line(_) | Step::FixedLine(_) | Step::ClosureA | Step::ClosureB => {
                if prev_line {
                    return Err("PLAN stacks consecutive Line steps".to_owned());
                }
                prev_line = true;
            }
            Step::Arc(radius, _) => {
                prev_line = false;
                radii.push(radius);
            }
            Step::Mark(_) => {}
        }
    }
    if radii.iter().any(|r| *r < 145.0 || *r > 240.0) {
        return Err(format!(
            "PLAN radii {:?} leave the 145–240 m sweeper band",
            radii
        ));
    }
    Ok(())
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
    const CLOSURE_MIN_M: f64 = 220.0;
    if len_a < CLOSURE_MIN_M
        || len_b < CLOSURE_MIN_M
        || len_a > DESIGN_MAX_STRAIGHT_M
        || len_b > DESIGN_MAX_STRAIGHT_M
    {
        return Err(format!(
            "closure straights out of range at k={k:.4}: len_a={len_a:.1} m, len_b={len_b:.1} m (end_x={:.1} end_z={:.1} ha={:.3} hb={:.3})",
            probe.end_x, probe.end_z, probe.heading_a, probe.heading_b,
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

fn push_hold(out: &mut Vec<Span>, prev: &mut f64, grade: f64, length: f64) {
    if length <= 0.5 {
        return;
    }
    out.push(Span::Hold { length, grade });
    *prev = grade;
}

fn push_swell(out: &mut Vec<Span>, prev: &mut f64, target_grade: f64, length: f64) {
    if length <= 1.0 {
        return;
    }
    let delta = target_grade - *prev;
    if delta.abs() < 0.02 {
        push_hold(out, prev, *prev, length);
        return;
    }
    let trans = (delta.abs() * 32.0).clamp(50.0, 120.0).min(length * 0.42);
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

fn build_grade_spans(built: &Built, summit_gain: f64) -> Result<Vec<Span>, String> {
    let total = built.total_h;
    let s0 = built.mark("start_flat_end")?;
    let s_bridge = built.mark("bridge")?;
    let s_canopy = built.mark("canopy_start")?;
    let s_arch = built.mark("arch")?;
    let s_a0 = built.mark("closure_a_start")?;
    let s_climb = built.mark("climb_start")?;
    let s_stair = built.mark("stair_mid")?;
    let s_crest0 = built.mark("closure_b_start")?;
    let s_crest = built.mark("crest")?;
    let s_straight = built.mark("crest_straight")?;
    let s_b1 = built.mark("closure_b_end")?;
    let s_grove = built.mark("grove")?;
    let s_ruin = built.mark("ruin")?;
    let s_valley = built.mark("valley_return")?;
    let s_fin = built.mark("finish_flat_start")?;

    let mut out = Vec::new();
    let mut prev = 0.0;

    push_hold(&mut out, &mut prev, 0.0, s0);
    push_swell(&mut out, &mut prev, 0.6, (s_bridge - s0) * 0.45);
    push_swell(&mut out, &mut prev, 1.2, (s_bridge - s0) * 0.55);
    push_swell(&mut out, &mut prev, 0.8, s_canopy - s_bridge);
    push_swell(&mut out, &mut prev, 1.6, s_arch - s_canopy);
    push_swell(&mut out, &mut prev, 2.0, s_a0 - s_arch);
    push_swell(&mut out, &mut prev, 2.4, s_climb - s_a0);

    const CREST_BREATHER_M: f64 = 96.0;
    let stair_span = (s_crest0 - s_climb).max(400.0);
    let approach_rise = rise_of(&out);
    let stair_gain = (summit_gain - approach_rise).max(80.0);
    let lead = (s_stair - s_climb).max(80.0);
    let rest = (stair_span - lead).max(240.0);
    let leg1 = lead * 0.55;
    let leg2 = lead * 0.45;
    let leg3 = rest * 0.22;
    let leg4 = rest * 0.16;
    let leg5 = rest * 0.24;
    let leg6 = rest * 0.18;
    let leg7 = rest * 0.20;
    let planned_rise = leg1 * 5.2 / 100.0
        + leg2 * 2.8 / 100.0
        + leg3 * 7.4 / 100.0
        + leg4 * 3.0 / 100.0
        + leg5 * 8.6 / 100.0
        + leg6 * 3.2 / 100.0
        + leg7 * 6.4 / 100.0;
    let scale = if planned_rise > 1.0 {
        stair_gain / planned_rise
    } else {
        1.0
    };
    let g52 = (5.2 * scale).clamp(4.0, 8.0);
    let g28 = (2.8 * scale).clamp(2.0, 4.0);
    let g74 = (7.4 * scale).clamp(5.5, 9.2);
    let g30 = (3.0 * scale).clamp(2.0, 4.0);
    let g86 = (8.6 * scale).clamp(6.5, 9.5);
    let g32 = (3.2 * scale).clamp(2.0, 4.2);
    let g64 = (6.4 * scale).clamp(4.5, 8.5);

    push_swell(&mut out, &mut prev, g52, leg1);
    push_swell(&mut out, &mut prev, g28, leg2);
    push_swell(&mut out, &mut prev, g74, leg3);
    push_swell(&mut out, &mut prev, g30, leg4);
    push_swell(&mut out, &mut prev, g86, leg5);
    push_swell(&mut out, &mut prev, g32, leg6);
    push_swell(&mut out, &mut prev, g64, leg7);

    let used = s_climb + leg1 + leg2 + leg3 + leg4 + leg5 + leg6 + leg7;
    if s_crest0 > used + 1.0 {
        push_swell(&mut out, &mut prev, 2.2, s_crest0 - used);
    }

    // Keep a mild ridge climb on ClosureB, then hold a real 0% lookout
    // plateau through the westbound crest straight so the rotated start
    // has >= 150 m of |grade| <= 0.5% for the arch.
    const CREST_FLAT_LEAD_M: f64 = 180.0;
    let plateau0 = (s_straight - CREST_FLAT_LEAD_M).max(s_crest0 + 40.0);
    if plateau0 > s_crest0 + 1.0 {
        push_swell(&mut out, &mut prev, 1.1, plateau0 - s_crest0);
    } else {
        let crest_len = (s_crest - s_crest0).max(CREST_BREATHER_M);
        push_swell(&mut out, &mut prev, 1.1, crest_len.min(s_crest - s_crest0));
    }
    if s_b1 > plateau0 + 1.0 {
        push_swell(&mut out, &mut prev, 0.0, s_b1 - plateau0);
    }

    push_swell(&mut out, &mut prev, -3.4, s_grove - s_b1);
    push_swell(&mut out, &mut prev, -5.6, (s_ruin - s_grove) * 0.55);
    push_swell(&mut out, &mut prev, -4.8, (s_ruin - s_grove) * 0.45);
    push_swell(&mut out, &mut prev, -5.2, s_valley - s_ruin);

    let close_len = s_fin - s_valley;
    let elev_left = rise_of(&out);
    let t_in = 120.0;
    let t_out = 120.0;
    let hold_len = close_len - t_in - t_out;
    if hold_len < 280.0 {
        return Err(format!("valley return too short: {hold_len:.1} m"));
    }
    let coeff = (t_in * 0.5 + hold_len + t_out * 0.5) / 100.0;
    let g_close = (-elev_left - t_in * prev / 200.0) / coeff;
    if !(-6.6..=-1.2).contains(&g_close) {
        return Err(format!(
            "valley return grade {g_close:.2}% (elev {elev_left:.1} m over {close_len:.1} m)"
        ));
    }
    out.push(Span::Smooth {
        length: t_in,
        to: g_close,
    });
    out.push(Span::Hold {
        length: hold_len,
        grade: g_close,
    });
    out.push(Span::Smooth {
        length: t_out,
        to: 0.0,
    });
    prev = 0.0;
    push_hold(&mut out, &mut prev, 0.0, total - s_fin);

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - total).abs() > 1.0e-3 {
        return Err(format!("grade spans sum to {sum}, expected {total}"));
    }
    if rise_of(&out).abs() > 0.05 {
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

struct ZoneStyle {
    enclosure: &'static str,
    cut_side: &'static str,
    scatter_density: f64,
    furniture: &'static str,
    crowds: &'static str,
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

fn build_zones(built: &Built, spans: &[Span], course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s0 = m3d("start_flat_end")?;
    let s_canopy = m3d("canopy_start")?;
    let s_arch = m3d("arch")?;
    let s_climb = m3d("climb_start")?;
    let s_crest0 = m3d("closure_b_start")?;
    let s_crest = m3d("crest")?;
    let s_ruin = m3d("ruin")?;
    let s_valley = m3d("valley_return")?;
    let s_fin = m3d("finish_flat_start")?;

    let mut zones = Vec::new();
    let mut cursor = 0.0_f64;

    let mut push = |id: &str,
                    end_m: f64,
                    enclosure: &'static str,
                    cut_side: &'static str,
                    scatter_density: f64,
                    furniture: &'static str,
                    crowds: &'static str| {
        let clamped = end_m.min(total);
        if clamped > cursor + 1.0 {
            zones.push(zone_json(
                id,
                cursor,
                clamped,
                &ZoneStyle {
                    enclosure,
                    cut_side,
                    scatter_density,
                    furniture,
                    crowds,
                },
            ));
            cursor = clamped;
        }
    };

    push(
        "stilt-village-launch",
        s0,
        "village-lane",
        "none",
        0.85,
        "none",
        "high",
    );
    push(
        "river-sprint-corridor",
        s_canopy,
        "open-left",
        "right",
        1.05,
        "none",
        "normal",
    );
    push(
        "canopy-corridor",
        s_arch,
        "forest-tunnel",
        "none",
        1.70,
        "none",
        "none",
    );
    push(
        "ruin-arch-straight",
        s_climb,
        "forest-tunnel",
        "none",
        1.45,
        "none",
        "low",
    );
    push(
        "staircase-climb",
        s_crest0,
        "open-left",
        "right",
        0.95,
        "none",
        "none",
    );
    let balcony_end = (s_crest0 + 180.0).min(s_crest);
    push(
        "lookout-balcony",
        balcony_end,
        "open-right",
        "left",
        0.70,
        "parapet",
        "none",
    );
    push(
        "lookout-crest",
        s_crest,
        "open-right",
        "left",
        0.72,
        "none",
        "none",
    );
    push(
        "grove-descent",
        s_ruin,
        "forest-tunnel",
        "none",
        1.50,
        "none",
        "none",
    );
    push(
        "ruin-temple-vista",
        s_valley,
        "open-left",
        "right",
        0.90,
        "none",
        "low",
    );
    push(
        "valley-return",
        s_fin,
        "open",
        "none",
        1.05,
        "none",
        "normal",
    );
    push(
        "village-finish",
        total,
        "village-lane",
        "none",
        0.85,
        "none",
        "high",
    );

    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((total * 100.0).floor() / 100.0);
    }
    Ok(zones)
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
        "distance_m": (distance_m * 10.0).round() / 10.0,
        "side": side,
        "road_m": road_m,
        "footprint_m": footprint_m,
        "parallel_to_road": parallel_to_road,
    })
}

fn build_landmarks(built: &Built, spans: &[Span], course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s0 = m3d("start_flat_end")?;
    let s_river = m3d("river_bend")?;
    let s_canopy = m3d("canopy_start")?;
    let s_arch = m3d("arch")?;
    let s_fall = m3d("waterfall")?;
    let s_climb = m3d("climb_start")?;
    let s_stair = m3d("stair_mid")?;
    let s_crest = m3d("crest")?;
    let s_grove = m3d("grove")?;
    let s_ruin = m3d("ruin")?;
    let s_valley = m3d("valley_return")?;
    let s_fin = m3d("finish_flat_start")?;

    let mut out = vec![
        landmark(
            "jungle_stilt_village",
            (s0 * 0.48).max(80.0),
            "right",
            44.0,
            38.0,
            false,
        ),
        landmark("jungle_dock", s_river + 70.0, "left", 34.0, 14.0, false),
        landmark("jungle_arch", s_arch, "span", 10.0, 10.0, false),
        landmark("jungle_waterfall", s_fall, "right", 34.0, 14.0, false),
        landmark(
            "jungle_grove",
            0.5 * (s_canopy + s_arch),
            "left",
            18.0,
            14.0,
            false,
        ),
        landmark("jungle_shrine", s_stair, "right", 16.0, 10.0, false),
        landmark("jungle_grove", s_climb + 90.0, "left", 18.0, 14.0, false),
        landmark(
            "jungle_lookout",
            (s_crest - 40.0).max(s_crest * 0.0 + 40.0),
            "right",
            24.0,
            14.0,
            false,
        ),
        landmark("jungle_grove", s_grove, "left", 18.0, 14.0, false),
        landmark("jungle_ruin", s_ruin, "vista", 58.0, 26.0, false),
        landmark("jungle_shrine", s_valley + 80.0, "left", 16.0, 10.0, false),
        landmark(
            "jungle_grove",
            0.5 * (s_valley + s_fin),
            "right",
            18.0,
            14.0,
            false,
        ),
    ];
    out.retain(|lm| {
        let d = lm["distance_m"].as_f64().unwrap_or(0.0);
        d > 20.0 && d < total - 40.0
    });
    Ok(out)
}

fn build_named_segments(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };
    let s_climb = m3d("climb_start")?;
    let s_crest0 = m3d("closure_b_start")?;
    let s_crest = m3d("crest")?;
    let s_valley = m3d("valley_return")?;

    let climb_end = (s_crest0 - 40.0).max(s_climb + 400.0);
    let climb_len = climb_end - s_climb;
    let category = if climb_len >= 2_800.0 {
        "Cat 2"
    } else {
        "Cat 3"
    };

    Ok(vec![
        json!({
            "id": "village-river-sprint",
            "name": "Village River Sprint",
            "kind": "sprint",
            "start_m": 0.0,
            "end_m": 300.0,
        }),
        json!({
            "id": "karst-stair",
            "name": "Karst Stair",
            "kind": "climb",
            "start_m": s_climb.round(),
            "end_m": climb_end.round(),
            "category": category,
        }),
        json!({
            "id": "grove-descent",
            "name": "Grove Descent",
            "kind": "sprint",
            "start_m": (s_crest + 80.0).round(),
            "end_m": (s_valley - 40.0).round(),
        }),
    ])
}

fn lap_description(length_m: f64) -> String {
    let km = length_m / 1000.0;
    let length_phrase = if (length_m - TARGET_LENGTH_M).abs() <= TARGET_LENGTH_TOL_M {
        format!("{km:.1} km")
    } else {
        format!("{length_m:.0} m")
    };
    format!(
        "A {length_phrase} tropical karst loop that starts at the lookout crest and descends first through the grove and ruin vista into the stilt village, river sprint, canopy ruins, and waterfall bend, then climbs the Karst Stair back to the lookout."
    )
}

#[derive(Default)]
struct CourseExtras<'a> {
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    crossings: &'a [Value],
    rivers: &'a [Value],
}

fn course_json(
    built: &Built,
    spans: &[Span],
    start_x: f64,
    start_z: f64,
    heading_rad: f64,
    extras: &CourseExtras<'_>,
    length_m: f64,
) -> Value {
    let mut obj = json!({
        "name": "Welcome to the Jungle",
        "description": lap_description(length_m),
        "theme": "jungle",
        "mood": "energetic",
        "bots": true,
        "badge_id": "welcome_to_the_jungle",
        "records_key": "route:welcome_to_the_jungle",
        "layout_seed": 5,
        "catalog": {"builtin": true, "order": 14},
        "horizon_bearing_rad": 1.2,
        "closed": true,
        "kind": "road",
        "start": {"x": start_x, "z": start_z, "heading_rad": heading_rad},
        "segments": built.segments,
        "grade": spans.iter().map(Span::json).collect::<Vec<_>>(),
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
    if !extras.crossings.is_empty() {
        obj["crossings"] = json!(extras.crossings);
    }
    if !extras.rivers.is_empty() {
        obj["rivers"] = json!(extras.rivers);
    }
    obj
}

fn bbox(course: &Course) -> (f64, f64, f64, f64) {
    let n = course.length_m().round() as usize;
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for i in 0..n.max(1) {
        let p = course.position_at(course.length_m() * i as f64 / n.max(1) as f64);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
    }
    (min_x, max_x, min_z, max_z)
}

fn best_summit(built: &Built) -> Result<f64, String> {
    let mut last_err = String::from("unknown");
    for summit in (120..=220).rev() {
        let s = f64::from(summit);
        match build_grade_spans(built, s) {
            Ok(spans) => {
                let rise = rise_of(&spans);
                if rise.abs() <= 0.05 {
                    return Ok(s);
                }
            }
            Err(err) => last_err = err,
        }
    }
    Err(format!(
        "no summit gain satisfies grade closure: {last_err}"
    ))
}

fn fit() -> Result<(f64, f64, f64, f64), String> {
    const K_MIN: f64 = 0.95;
    const K_MAX: f64 = 1.35;
    let mut k_lo = K_MIN;
    let mut k_hi = K_MAX;
    let mut best: Option<(f64, f64, f64, f64, f64, f64)> = None;

    for iter in 0..48 {
        let k = 0.5 * (k_lo + k_hi);
        let (len_a, len_b) = match solve_closure(k) {
            Ok(v) => v,
            Err(_) => {
                k_lo = k + (k_hi - k_lo) * 0.20;
                continue;
            }
        };
        let built = build_plan(k, len_a, len_b);
        let summit = match best_summit(&built) {
            Ok(s) => s,
            Err(_) => {
                k_lo = k + (k_hi - k_lo) * 0.10;
                continue;
            }
        };
        let spans = build_grade_spans(&built, summit)?;
        let rough_len = built.total_h;
        let value = course_json(
            &built,
            &spans,
            0.0,
            0.0,
            0.0,
            &CourseExtras::default(),
            rough_len,
        );
        let course = Course::from_str(&value.to_string()).map_err(|e| e.to_string())?;
        let length = course.length_m();
        let ascent = f64::from(course.total_ascent_m());
        println!(
            "fit iter={iter} k={k:.6} len_a={len_a:.1} len_b={len_b:.1} length={length:.2} ascent={ascent:.2} summit={summit:.1}"
        );
        let len_err = (length - TARGET_LENGTH_M).abs();
        let ascent_ok = (TARGET_ASCENT_MIN..=TARGET_ASCENT_MAX).contains(&ascent);
        if len_err <= TARGET_LENGTH_TOL_M && ascent_ok {
            return Ok((k, len_a, len_b, summit));
        }
        if ascent_ok {
            let score = len_err;
            if best.map(|(_, _, _, _, _, s)| score < s).unwrap_or(true) {
                best = Some((k, len_a, len_b, summit, length, score));
            }
        }
        if length < TARGET_LENGTH_M {
            k_lo = k;
        } else {
            k_hi = k;
        }
    }

    if let Some((k, len_a, len_b, summit, length, _)) = best {
        return Err(format!(
            "could not hit {TARGET_LENGTH_M}±{TARGET_LENGTH_TOL_M} m within k={K_MIN}..{K_MAX}; best length {length:.2} m at k={k:.6} (len_a={len_a:.1}, len_b={len_b:.1}, summit={summit:.1})"
        ));
    }
    Err(format!(
        "no feasible k in {K_MIN}..{K_MAX} with ascent {TARGET_ASCENT_MIN}..{TARGET_ASCENT_MAX} m and closure <= {DESIGN_MAX_STRAIGHT_M} m"
    ))
}

fn shift_lap(distance_m: f64, origin_m: f64, lap_m: f64) -> f64 {
    (distance_m - origin_m).rem_euclid(lap_m)
}

fn round_1(value: f64) -> f64 {
    (value * 10.0).round() / 10.0
}

fn pose_along_segments(
    segments: &[Value],
    mut x: f64,
    mut z: f64,
    mut heading: f64,
    target_h: f64,
) -> (f64, f64, f64) {
    let mut s = 0.0;
    for seg in segments {
        if seg["type"] == "line" {
            let len = seg["length_m"].as_f64().unwrap_or(0.0);
            if s + len >= target_h - 1.0e-9 {
                let d = (target_h - s).clamp(0.0, len);
                return (x + d * heading.cos(), z + d * heading.sin(), heading);
            }
            x += len * heading.cos();
            z += len * heading.sin();
            s += len;
        } else {
            let radius = seg["radius_m"].as_f64().unwrap_or(1.0);
            let angle = seg["angle_rad"].as_f64().unwrap_or(0.0);
            let len = radius * angle.abs();
            if s + len >= target_h - 1.0e-9 {
                let d = (target_h - s).clamp(0.0, len);
                return sample_arc(x, z, heading, radius, angle, d);
            }
            let (nx, nz, nh) = sample_arc(x, z, heading, radius, angle, len);
            x = nx;
            z = nz;
            heading = nh;
            s += len;
        }
    }
    (x, z, heading)
}

fn nearest_distance(course: &Course, x: f64, z: f64) -> f64 {
    let length = course.length_m();
    let mut best_d = 0.0;
    let mut best = f64::MAX;
    let mut d = 0.0;
    while d < length {
        let p = course.position_at(d);
        let err = (f64::from(p[0]) - x).hypot(f64::from(p[2]) - z);
        if err < best {
            best = err;
            best_d = d;
        }
        d += 2.0;
    }
    let mut refined = best_d;
    let mut step = 1.0;
    while step >= 0.05 {
        for dir in [-1.0, 1.0] {
            let cand = (best_d + dir * step).rem_euclid(length);
            let p = course.position_at(cand);
            let err = (f64::from(p[0]) - x).hypot(f64::from(p[2]) - z);
            if err < best {
                best = err;
                refined = cand;
            }
        }
        best_d = refined;
        step *= 0.5;
    }
    refined
}

fn split_line(length: f64, local: f64) -> (Option<Value>, Option<Value>) {
    let prefix = local;
    let rest = length - local;
    let prefix_seg = (prefix > 0.05).then(|| json!({"type": "line", "length_m": prefix}));
    let rest_seg = (rest > 0.05).then(|| json!({"type": "line", "length_m": rest}));
    (prefix_seg, rest_seg)
}

fn split_arc(radius: f64, angle: f64, local: f64) -> (Option<Value>, Option<Value>) {
    let len = radius * angle.abs();
    let frac = if len > 0.0 {
        (local / len).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let prefix_angle = angle * frac;
    let rest_angle = angle * (1.0 - frac);
    let prefix_seg = (local > 0.05).then(|| {
        json!({
            "type": "arc",
            "radius_m": radius,
            "angle_rad": prefix_angle,
        })
    });
    let rest_seg = ((len - local) > 0.05).then(|| {
        json!({
            "type": "arc",
            "radius_m": radius,
            "angle_rad": rest_angle,
        })
    });
    (prefix_seg, rest_seg)
}

fn rotate_segments(segments: &[Value], origin_h: f64) -> Result<Vec<Value>, String> {
    let mut prefix = Vec::new();
    let mut rest = Vec::new();
    let mut s = 0.0;
    let mut split = false;
    for seg in segments {
        let len = if seg["type"] == "line" {
            seg["length_m"].as_f64().unwrap_or(0.0)
        } else {
            let radius = seg["radius_m"].as_f64().unwrap_or(1.0);
            let angle = seg["angle_rad"].as_f64().unwrap_or(0.0);
            radius * angle.abs()
        };
        if !split && s + len >= origin_h - 1.0e-9 {
            let local = (origin_h - s).clamp(0.0, len);
            if local <= 0.05 {
                rest.push(seg.clone());
            } else if (len - local) <= 0.05 {
                prefix.push(seg.clone());
            } else if seg["type"] == "line" {
                let (head, tail) = split_line(len, local);
                if let Some(head) = head {
                    prefix.push(head);
                }
                if let Some(tail) = tail {
                    rest.push(tail);
                }
            } else {
                let radius = seg["radius_m"].as_f64().unwrap_or(1.0);
                let angle = seg["angle_rad"].as_f64().unwrap_or(0.0);
                let (head, tail) = split_arc(radius, angle, local);
                if let Some(head) = head {
                    prefix.push(head);
                }
                if let Some(tail) = tail {
                    rest.push(tail);
                }
            }
            split = true;
        } else if split {
            rest.push(seg.clone());
        } else {
            prefix.push(seg.clone());
        }
        s += len;
    }
    if !split {
        return Err(format!("crest origin {origin_h:.3} m is past the plan"));
    }
    rest.extend(prefix);
    if rest.is_empty() {
        return Err("rotated plan has no segments".to_owned());
    }
    Ok(rest)
}

fn rotate_zones(zones: &[Value], origin_m: f64, lap_m: f64) -> Vec<Value> {
    let mut out = Vec::new();
    for zone in zones {
        let start = zone["start_m"].as_f64().unwrap_or(0.0);
        let end = zone["end_m"].as_f64().unwrap_or(0.0);
        let new_start = shift_lap(start, origin_m, lap_m);
        let mut new_end = shift_lap(end, origin_m, lap_m);
        if (end - lap_m).abs() < 0.05 || (new_end <= 1.0e-6 && end > start) {
            new_end = lap_m;
        }
        if new_end > new_start + 1.0 {
            let mut piece = zone.clone();
            piece["start_m"] = json!(round_1(new_start));
            piece["end_m"] = json!(round_1(new_end.min(lap_m)));
            out.push(piece);
        } else {
            if lap_m - new_start > 1.0 {
                let mut finish = zone.clone();
                let id = zone["id"].as_str().unwrap_or("zone");
                finish["id"] = json!(format!("{id}-finish"));
                finish["start_m"] = json!(round_1(new_start));
                finish["end_m"] = json!(round_1(lap_m));
                out.push(finish);
            }
            if new_end > 1.0 {
                let mut launch = zone.clone();
                launch["start_m"] = json!(0.0);
                launch["end_m"] = json!(round_1(new_end));
                out.push(launch);
            }
        }
    }
    out.sort_by(|a, b| {
        a["start_m"]
            .as_f64()
            .unwrap_or(0.0)
            .total_cmp(&b["start_m"].as_f64().unwrap_or(0.0))
    });
    if let Some(first) = out.first_mut() {
        first["start_m"] = json!(0.0);
    }
    if let Some(last) = out.last_mut() {
        last["end_m"] = json!((lap_m * 100.0).floor() / 100.0);
    }
    out
}

fn rotate_landmarks(landmarks: &[Value], origin_m: f64, lap_m: f64) -> Vec<Value> {
    let mut out = Vec::new();
    for landmark in landmarks {
        let mut pin = landmark.clone();
        let d = landmark["distance_m"].as_f64().unwrap_or(0.0);
        let mut shifted = shift_lap(d, origin_m, lap_m);
        if landmark["id"] == "jungle_lookout" {
            if shifted < 40.0 {
                shifted = 80.0;
            } else if shifted > lap_m - 40.0 {
                shifted = lap_m - 80.0;
            }
        } else if shifted < 20.0 || shifted > lap_m - 40.0 {
            continue;
        }
        pin["distance_m"] = json!(round_1(shifted));
        out.push(pin);
    }
    out
}

fn rotate_crossings(crossings: &[Value], origin_m: f64, lap_m: f64) -> Result<Vec<Value>, String> {
    let mut out = Vec::new();
    for crossing in crossings {
        let mut deck = crossing.clone();
        let start = crossing["start_m"].as_f64().unwrap_or(0.0);
        let length = crossing["length_m"].as_f64().unwrap_or(0.0);
        let shifted = shift_lap(start, origin_m, lap_m);
        if shifted + length > lap_m - 1.0 {
            return Err(format!(
                "crossing at {shifted:.1} m wraps past the rotated start"
            ));
        }
        deck["start_m"] = json!(round_1(shifted));
        out.push(deck);
    }
    Ok(out)
}

fn rotated_named_segments(
    built: &Built,
    spans: &[Span],
    course: &Course,
    origin_m: f64,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };
    let s_climb = shift_lap(m3d("climb_start")?, origin_m, total);
    let s_crest0 = shift_lap(m3d("closure_b_start")?, origin_m, total);
    let s_valley = shift_lap(m3d("valley_return")?, origin_m, total);
    let s_village = shift_lap(0.0, origin_m, total);
    let s_bridge = shift_lap(m3d("bridge")?, origin_m, total);

    let climb_end = (s_crest0 - 40.0).max(s_climb + 400.0);
    if climb_end <= s_climb {
        return Err("Karst Stair would wrap the rotated start".to_owned());
    }
    let climb_len = climb_end - s_climb;
    let category = if climb_len >= 2_800.0 {
        "Cat 2"
    } else {
        "Cat 3"
    };

    let grove_end = (s_valley - 40.0).max(400.0);
    let village_start = s_village.max(s_bridge - 420.0).max(grove_end + 40.0);
    let village_end = (village_start + 300.0).min(s_bridge + 80.0);
    if village_end <= village_start + 80.0 {
        return Err("village sprint is too short after rotation".to_owned());
    }

    Ok(vec![
        json!({
            "id": "grove-descent",
            "name": "Grove Descent",
            "kind": "sprint",
            "start_m": 80.0,
            "end_m": grove_end.round(),
        }),
        json!({
            "id": "village-river-sprint",
            "name": "Village River Sprint",
            "kind": "sprint",
            "start_m": village_start.round(),
            "end_m": village_end.round(),
        }),
        json!({
            "id": "karst-stair",
            "name": "Karst Stair",
            "kind": "climb",
            "start_m": s_climb.round(),
            "end_m": climb_end.round(),
            "category": category,
        }),
    ])
}

fn sample_rotated_centerline(course: &Course, origin_m: f64, y0: f64) -> Vec<[f64; 3]> {
    let length = course.length_m();
    let step = 10.0;
    let mut points = Vec::new();
    let mut d = 0.0;
    while d < length - 1.0e-6 {
        let p = course.position_at(origin_m + d);
        points.push([f64::from(p[0]), f64::from(p[1]) - y0, f64::from(p[2])]);
        d += step;
    }
    points
}

fn bbox_points(points: &[[f64; 3]]) -> (f64, f64, f64, f64) {
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for p in points {
        min_x = min_x.min(p[0]);
        max_x = max_x.max(p[0]);
        min_z = min_z.min(p[2]);
        max_z = max_z.max(p[2]);
    }
    (min_x, max_x, min_z, max_z)
}

fn start_flat_span(course: &Course) -> (f64, f64, f64) {
    const MAX_GRADE_PCT: f32 = 0.5;
    let length = course.length_m();
    let mut fwd = 0.0;
    while fwd + 1.0 <= length {
        if course.grade_pct_at(fwd + 1.0).abs() <= MAX_GRADE_PCT {
            fwd += 1.0;
        } else {
            break;
        }
    }
    let mut bwd = 0.0;
    let remaining = (length - fwd).max(0.0);
    while bwd + 1.0 <= remaining {
        if course.grade_pct_at(-(bwd + 1.0)).abs() <= MAX_GRADE_PCT {
            bwd += 1.0;
        } else {
            break;
        }
    }
    (bwd, fwd, (fwd + bwd).min(length))
}

fn elevation_range(course: &Course) -> (f64, f64, f64) {
    let length = course.length_m();
    let mut min_y = f64::MAX;
    let mut max_y = f64::MIN;
    let mut d = 0.0;
    while d < length {
        let y = f64::from(course.elevation_at(d));
        min_y = min_y.min(y);
        max_y = max_y.max(y);
        d += 2.0;
    }
    (f64::from(course.elevation_at(0.0)), min_y, max_y)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    assert_plan_shape()?;
    let (k, len_a, len_b, summit) = fit()?;
    println!("solved k={k:.6} len_a={len_a:.3} len_b={len_b:.3} summit_gain={summit:.1}");

    let built = build_plan(k, len_a, len_b);
    let spans = build_grade_spans(&built, summit)?;
    let rough_len = built.total_h;
    let rough = course_json(
        &built,
        &spans,
        0.0,
        0.0,
        0.0,
        &CourseExtras::default(),
        rough_len,
    );
    let rough_course = Course::from_str(&rough.to_string())?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let offset_x = -0.5 * (min_x + max_x);
    let offset_z = -0.5 * (min_z + max_z);

    let total = rough_course.length_m();
    let bridge_target = h_to_3d(
        &spans,
        total,
        0.5 * (built.mark("bridge_start")? + built.mark("bridge")?),
    );
    let crossings = build_crossings(&rough_course, bridge_target)?;

    let zones = build_zones(&built, &spans, &rough_course)?;
    let landmarks = build_landmarks(&built, &spans, &rough_course)?;
    let named_segments = build_named_segments(&built, &spans, &rough_course)?;

    let length_m = rough_course.length_m();
    let value = course_json(
        &built,
        &spans,
        offset_x,
        offset_z,
        0.0,
        &CourseExtras {
            zones: &zones,
            landmarks: &landmarks,
            named_segments: &named_segments,
            crossings: &crossings,
            rivers: &[],
        },
        length_m,
    );
    let text = serde_json::to_string_pretty(&value)? + "\n";
    let course = Course::from_str(&text)?;

    let report = lint_course(&course);
    println!("{}", report.format_summary());
    if report.error_count() > 0 {
        return Err(format!("{} errors before bake", report.error_count()).into());
    }

    let mut baked = value;
    bake_centerline_into_route(&course, &mut baked)?;
    let baked_preview = Course::from_str(&route_json_text(&baked)?)?;

    let origin_h = built.mark("crest_straight")?;
    let (origin_x, origin_z, origin_heading) =
        pose_along_segments(&built.segments, offset_x, offset_z, 0.0, origin_h);
    let origin_3d = nearest_distance(&baked_preview, origin_x, origin_z);
    let y0 = f64::from(baked_preview.elevation_at(origin_3d));
    let lap = baked_preview.length_m();
    println!(
        "rotate origin_h={origin_h:.2} origin_3d={origin_3d:.2} y0={y0:.3} heading={origin_heading:.6}"
    );

    let rotated_segments = rotate_segments(&built.segments, origin_h)?;
    let mut centerline = sample_rotated_centerline(&baked_preview, origin_3d, y0);
    let (min_x, max_x, min_z, max_z) = bbox_points(&centerline);
    let recenter_x = -0.5 * (min_x + max_x);
    let recenter_z = -0.5 * (min_z + max_z);
    for point in &mut centerline {
        point[0] += recenter_x;
        point[2] += recenter_z;
    }
    let start_x = origin_x + recenter_x;
    let start_z = origin_z + recenter_z;

    let mut zones = rotate_zones(&zones, origin_3d, lap);
    if let Some(first_line) = rotated_segments.first()
        && first_line["type"] == "line"
        && let Some(launch_m) = first_line["length_m"].as_f64()
        && launch_m > 150.0
        && let Some(first) = zones.first_mut()
        && first["start_m"].as_f64().unwrap_or(1.0) <= 0.05
        && first["end_m"].as_f64().unwrap_or(0.0) > launch_m + 40.0
    {
        let rest_end = first["end_m"].clone();
        first["end_m"] = json!(round_1(launch_m));
        first["id"] = json!("lookout-crest-launch");
        first["enclosure"] = json!("open-right");
        first["cut_side"] = json!("left");
        first["scatter_density"] = json!(0.72);
        first["furniture"] = json!("none");
        first["crowds"] = json!("none");
        zones.insert(
            1,
            json!({
                "id": "grove-descent",
                "start_m": round_1(launch_m),
                "end_m": rest_end,
                "enclosure": "forest-tunnel",
                "cut_side": "none",
                "scatter_density": 1.50,
                "furniture": "none",
                "crowds": "none",
            }),
        );
    }
    let landmarks = rotate_landmarks(&landmarks, origin_3d, lap);
    let crossings = rotate_crossings(&crossings, origin_3d, lap)?;
    let named_segments = rotated_named_segments(&built, &spans, &baked_preview, origin_3d)?;
    let bridge_start = crossings[0]["start_m"].as_f64().unwrap();

    let mut rotated = baked;
    rotated["start"] = json!({
        "x": start_x,
        "z": start_z,
        "heading_rad": origin_heading,
    });
    rotated["segments"] = json!(rotated_segments);
    rotated["centerline"] = json!(centerline);
    rotated["zones"] = json!(zones);
    rotated["landmarks"] = json!(landmarks);
    rotated["crossings"] = json!(crossings);
    rotated["named_segments"] = json!(named_segments);
    rotated["description"] = json!(lap_description(lap));
    rotated.as_object_mut().unwrap().remove("grade");
    rotated.as_object_mut().unwrap().remove("rivers");

    let rotated_course = Course::from_str(&route_json_text(&rotated)?)?;
    let mut baked = rotated;
    bake_centerline_into_route(&rotated_course, &mut baked)?;
    let baked_preview = Course::from_str(&route_json_text(&baked)?)?;
    let rivers = build_rivers(&baked_preview, bridge_start, 0.0, 0.0, -y0);
    baked["rivers"] = json!(rivers);
    let baked_text = route_json_text(&baked)?;
    let baked_course = Course::from_str(&baked_text)?;
    let baked_report = lint_course(&baked_course);
    println!("baked: {}", baked_report.format_summary());
    if baked_report.error_count() > 0 {
        for finding in &baked_report.findings {
            println!(
                "  {} {} @ {:?}: {}",
                finding.severity.tag(),
                finding.rule,
                finding.distance_m,
                finding.message
            );
        }
        return Err(format!("{} errors after bake", baked_report.error_count()).into());
    }

    let (elev0, min_elev, max_elev) = elevation_range(&baked_course);
    let (flat_bwd, flat_fwd, flat_total) = start_flat_span(&baked_course);
    let start = &baked["start"];
    println!(
        "start x={:.3} z={:.3} heading={:.6}",
        start["x"].as_f64().unwrap_or(0.0),
        start["z"].as_f64().unwrap_or(0.0),
        start["heading_rad"].as_f64().unwrap_or(0.0)
    );
    println!("elevation start={elev0:.3} min={min_elev:.3} max={max_elev:.3}");
    println!("crest flat {flat_total:.0} m ({flat_bwd:.0} m approach + {flat_fwd:.0} m launch)");
    println!("crossings {crossings:?}");
    println!("named_segments {named_segments:?}");
    if let Some(lookout) = landmarks.iter().find(|lm| lm["id"] == "jungle_lookout") {
        println!("lookout pin {} m", lookout["distance_m"]);
    }

    let dest = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../godot/routes/welcome_to_the_jungle/route.json");
    fs::create_dir_all(dest.parent().unwrap())?;
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, &baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("wrote {}", dest.display());
    let baked_len = baked_course.length_m();
    let baked_asc = f64::from(baked_course.total_ascent_m());
    println!("lap length {baked_len:.1} m  ascent {baked_asc:.1} m");
    if (baked_len - TARGET_LENGTH_M).abs() > TARGET_LENGTH_TOL_M {
        return Err(format!(
            "baked length {baked_len:.2} m outside {TARGET_LENGTH_M}±{TARGET_LENGTH_TOL_M} m"
        )
        .into());
    }
    if !(TARGET_ASCENT_MIN..=TARGET_ASCENT_MAX).contains(&baked_asc) {
        return Err(format!(
            "baked ascent {baked_asc:.2} m outside {TARGET_ASCENT_MIN}..{TARGET_ASCENT_MAX} m"
        )
        .into());
    }

    let mut left = 0.0;
    let mut right = 0.0;
    for seg in built.segments.iter() {
        if seg["type"] == "arc" {
            let deg = seg["angle_rad"].as_f64().unwrap_or(0.0).to_degrees();
            if deg >= 0.0 {
                left += deg;
            } else {
                right += -deg;
            }
        }
    }
    let minority = left.min(right) / (left + right);
    println!(
        "k={k:.6} len_a={len_a:.1} len_b={len_b:.1} turns L={left:.1} R={right:.1} minority={:.1}%",
        minority * 100.0
    );

    let mut ride = Ride::new(baked_course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };
    let lap = baked_course.length_m();
    let mut guard = 0;
    while ride.telemetry().distance_m < lap {
        ride.step(0.05, &sample);
        guard += 1;
        if guard > 300_000 {
            break;
        }
    }
    println!("lap 200 W: {:.1} min", ride.telemetry().elapsed_s / 60.0);
    Ok(())
}
