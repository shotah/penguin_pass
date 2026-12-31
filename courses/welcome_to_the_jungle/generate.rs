//! Generate `godot/routes/welcome_to_the_jungle/route.json`.
//!
//! A 12 km asymmetric karst river-valley ring starting in the Stilt Village
//! valley floor (+18 m elevation): flat riverside launch along `karst_river`
//! past `jungle_stilt_village` and `jungle_dock`, twin stone-arch bridge
//! crossing, lush canopy corridor through `jungle_arch`, Cat 2 **Karst Stair**
//! climb (+250 m total ascent with 6–9% ramps, 2% open karst-balcony breathers,
//! and a mid-climb rock-cut waterfall bend), **Lookout Crest** summit reward
//! (~+268 m), fast **Grove Descent** into the cobble-paved **Lost Temple City**
//! (**Temple Run** timed sprint weaving through twin `jungle_arch` gates,
//! colonnaded `jungle_temple_avenue` streets, `jungle_temple_courtyard`,
//! `jungle_temple_sanctuary`, and `jungle_ruin`), and riverside valley return
//! into the Stilt Village finish.

mod features;

use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

use features::{WATER_TABLE_Y, build_crossings, build_rivers};

const VALLEY_DATUM_Y: f64 = 18.0;
const TARGET_LENGTH_M: f64 = 12_000.0;
const TARGET_LENGTH_TOL_M: f64 = 20.0;
const TARGET_ASCENT_MIN: f64 = 235.0;
const TARGET_ASCENT_MAX: f64 = 270.0;
const DESIGN_MAX_STRAIGHT_M: f64 = 850.0;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    FixedLine(f64),
    ClosureA,
    ClosureB,
    Arc(f64, f64),
    Mark(&'static str),
}

/// Winding karst river-valley ring. Heading starts east (`+X`); `ClosureA` runs
/// south (`+Z`) and `ClosureB` runs west (`-X`) so the 2×2 solver closes the
/// loop cleanly while keeping every straight <= 750 m. Six scenic/technical bends
/// (`R = 86 m`, `82 m`, `92 m` plus three Temple Run cobble bends `R = 78 m`,
/// the `R = 22 m` 90° 4-way Temple Crossroads, and `R = 82 m`) are each flanked
/// by wider compound entry/exit easements (`R_ease >= 1.8 × R`). Consecutive
/// `Line` steps are never stacked.
const PLAN: &[Step] = &[
    // Act 1: stilt-village flat launch, riverside bench + dock, twin stone-arch crossing
    Step::FixedLine(250.0),
    Step::Mark("start_flat_end"),
    Step::Arc(210.0, 18.0),
    Step::Line(195.0),
    Step::Mark("river_dock"),
    Step::Arc(195.0, -30.0),
    Step::Mark("bridge_start"),
    Step::Line(275.0),
    Step::Mark("bridge_end"),
    Step::Arc(185.0, 48.0),
    Step::Line(215.0),
    Step::Arc(160.0, -28.0),
    Step::Line(225.0),
    // Act 2: canopy corridor, jungle_arch gateway, canyon approach turning south
    Step::Mark("canopy_start"),
    Step::Arc(175.0, 62.0),
    Step::Line(285.0),
    Step::Mark("arch"),
    Step::Arc(155.0, -26.0),
    Step::Line(235.0),
    Step::Mark("approach_shrine"),
    Step::Arc(190.0, 49.0),
    Step::Line(170.0),
    Step::Mark("approach_grove"),
    Step::Arc(195.0, -22.0),
    Step::Line(185.0),
    Step::Arc(195.0, 22.0),
    Step::Mark("closure_a_start"),
    Step::ClosureA,
    Step::Mark("closure_a_end"),
    // Act 3: Karst Stair climb (~3.4 km with two compound-eased scenic karst bends)
    Step::Arc(175.0, -28.0),
    Step::Line(215.0),
    Step::Mark("climb_start"),
    Step::Arc(165.0, 38.0),
    Step::Line(235.0),
    Step::Mark("climb_grove_1"),
    // Compound-eased karst bend #1 (Waterfall rock-cut bend: 170 -> 86 -> 170 m)
    Step::Arc(170.0, 19.0),
    Step::Mark("waterfall"),
    Step::Arc(86.0, 58.0),
    Step::Arc(170.0, 19.0),
    Step::Line(235.0),
    Step::Mark("stair_mid"),
    Step::Arc(180.0, -56.0),
    Step::Line(240.0),
    Step::Mark("stair_balcony_1"),
    Step::Arc(170.0, 45.0),
    Step::Line(220.0),
    Step::Mark("stair_upper"),
    // Compound-eased karst bend #2 (Upper karst terrace: 165 -> 82 -> 165 m)
    Step::Arc(165.0, -17.0),
    Step::Arc(82.0, -50.0),
    Step::Arc(165.0, -17.0),
    Step::Line(245.0),
    Step::Mark("climb_shrine_2"),
    Step::Arc(175.0, 84.0),
    Step::Mark("climb_grove_2"),
    // Act 4: Lookout Crest westbound ridge (split with panoramic bends so ClosureB stays lively)
    Step::Mark("closure_b_start"),
    Step::ClosureB,
    Step::Mark("crest_balcony"),
    Step::Arc(195.0, -24.0),
    Step::Line(325.0),
    Step::Mark("crest"),
    Step::Arc(205.0, 28.0),
    Step::Line(315.0),
    Step::Mark("crest_end"),
    // Act 5: Grove Descent (compound-eased bend #3: 175 -> 92 -> 175 m) into the Lost Temple City
    Step::Arc(175.0, 56.0),
    Step::Line(230.0),
    Step::Arc(185.0, -32.0),
    Step::Line(245.0),
    Step::Mark("grove"),
    Step::Arc(175.0, 17.0),
    Step::Arc(92.0, 50.0),
    Step::Arc(175.0, 17.0),
    Step::Line(280.0),
    Step::Arc(180.0, -48.0),
    Step::Line(285.0),
    // Act 5B: Lost Temple City / cobble "Temple Run" (~840 m, 3 compound-eased technical turns
    // centered on a real 90° 4-way ancient temple crossroads)
    Step::Mark("temple_entry"),
    // Temple Turn 1: Courtyard Sweep right (150 -> 78 -> 150 m, +70 deg) -> jungle_temple_courtyard dead-ahead on open-left
    Step::Arc(150.0, 14.0),
    Step::Mark("temple_t1_apex"),
    Step::Arc(78.0, 42.0),
    Step::Arc(150.0, 14.0),
    Step::Mark("temple_s1_start"),
    Step::Line(155.0),
    Step::Mark("temple_s1_end"),
    // Temple Turn 2: 90° 4-Way Ancient Temple Crossroads left (52 -> 22 -> 52 m, -90 deg)
    // with two cobblestones-soft continuing arms and stepped pyramid dead-ahead in the far corner
    Step::Arc(52.0, -15.0),
    Step::Mark("temple_t2_apex"),
    Step::Arc(22.0, -60.0),
    Step::Arc(52.0, -15.0),
    Step::Mark("temple_s2_start"),
    Step::Line(150.0),
    Step::Mark("temple_s2_end"),
    // Temple Turn 3: Exit Arch Sweep right (155 -> 82 -> 155 m, +64 deg) -> jungle_shrine on open-left
    Step::Arc(155.0, 12.0),
    Step::Mark("temple_t3_apex"),
    Step::Arc(82.0, 40.0),
    Step::Arc(155.0, 12.0),
    Step::Mark("temple_s3_start"),
    Step::Line(140.0),
    Step::Mark("temple_exit"),
    // Act 6: Riverside valley return into the Stilt Village finish
    Step::Arc(210.0, 20.0),
    Step::Line(250.0),
    Step::Arc(155.0, -28.0),
    Step::Line(245.0),
    Step::Arc(190.0, 40.0),
    Step::Line(175.0),
    Step::Arc(165.0, -24.0),
    Step::Line(160.0),
    Step::Arc(185.0, 56.0),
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
    let mut geom: Vec<Option<(f64, f64)>> = Vec::new();
    for step in PLAN {
        match *step {
            Step::Line(_) | Step::FixedLine(_) | Step::ClosureA | Step::ClosureB => {
                if prev_line {
                    return Err("PLAN stacks consecutive Line steps".to_owned());
                }
                prev_line = true;
                geom.push(None);
            }
            Step::Arc(radius, deg) => {
                prev_line = false;
                if !(22.0..=240.0).contains(&radius) {
                    return Err(format!(
                        "PLAN arc radius {radius:.1} m leaves the 22–240 m band"
                    ));
                }
                geom.push(Some((radius, deg)));
            }
            Step::Mark(_) => {}
        }
    }
    let n = geom.len();
    for (i, item) in geom.iter().enumerate() {
        let Some((r, deg)) = *item else {
            continue;
        };
        if r >= 100.0 || deg.abs() < 35.0 {
            continue;
        }
        let sign = deg.signum();
        let prev = geom[(i + n - 1) % n];
        let next = geom[(i + 1) % n];
        let ok = |adj: Option<(f64, f64)>| -> bool {
            adj.is_some_and(|(ar, ad)| ad.signum() * sign > 0.0 && ar >= r * 1.8 && ar <= 400.0)
        };
        if !ok(prev) || !ok(next) {
            return Err(format!(
                "tight arc R={r:.1} m ({deg:.0} deg) lacks >=1.8x same-sign entry/exit easements"
            ));
        }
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
    let trans = (delta.abs() * 28.0).clamp(45.0, 110.0).min(length * 0.42);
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
    let s_b0 = built.mark("bridge_start")?;
    let s_b1 = built.mark("bridge_end")?;
    let s_canopy = built.mark("canopy_start")?;
    let s_arch = built.mark("arch")?;
    let s_ag = built.mark("approach_grove")?;
    let s_a0 = built.mark("closure_a_start")?;
    let s_climb = built.mark("climb_start")?;
    let s_wf = built.mark("waterfall")?;
    let s_mid = built.mark("stair_mid")?;
    let s_bal1 = built.mark("stair_balcony_1")?;
    let s_up = built.mark("stair_upper")?;
    let s_sh2 = built.mark("climb_shrine_2")?;
    let s_crest0 = built.mark("closure_b_start")?;
    let s_cbal = built.mark("crest_balcony")?;
    let s_crest = built.mark("crest")?;
    let s_cend = built.mark("crest_end")?;
    let s_grove = built.mark("grove")?;
    let s_t_entry = built.mark("temple_entry")?;
    let s_s1_start = built.mark("temple_s1_start")?;
    let s_s1_end = built.mark("temple_s1_end")?;
    let s_s2_start = built.mark("temple_s2_start")?;
    let s_s2_end = built.mark("temple_s2_end")?;
    let s_t_exit = built.mark("temple_exit")?;
    let s_fin = built.mark("finish_flat_start")?;

    let mut out = Vec::new();
    let mut prev = 0.0;

    // Act 1: 0% flat Stilt Village launch -> gentle riverside rise across the twin stone-arch bridge
    push_hold(&mut out, &mut prev, 0.0, s0);
    push_swell(&mut out, &mut prev, 0.5, s_b0 - s0);
    push_swell(&mut out, &mut prev, 0.8, s_b1 - s_b0);
    push_swell(&mut out, &mut prev, 1.0, s_canopy - s_b1);

    // Act 2: rising canopy approach through jungle_arch & undulating canyon foothills
    push_swell(&mut out, &mut prev, 1.8, s_arch - s_canopy);
    push_swell(&mut out, &mut prev, 3.2, s_ag - s_arch);
    push_swell(&mut out, &mut prev, 1.6, s_a0 - s_ag);
    push_swell(&mut out, &mut prev, 4.2, s_climb - s_a0);

    // Act 3: Karst Stair climb — 6–9% staircase pitches punctuated by ~2.2% open karst balconies
    let approach_rise = rise_of(&out);
    let stair_gain = (summit_gain - approach_rise).max(120.0);
    let b_len = (s_cbal - s_crest0).max(200.0);
    let legs: [(f64, f64); 8] = [
        (s_wf - s_climb, 7.0),
        (s_mid - s_wf, 5.8),
        (s_bal1 - s_mid, 2.2),
        (s_up - s_bal1, 8.2),
        (s_sh2 - s_up, 2.4),
        (s_crest0 - s_sh2, 8.8),
        (b_len * 0.36, 2.2),
        (b_len * 0.64, 7.6),
    ];
    let planned_rise: f64 = legs.iter().map(|&(len, g)| len * g / 100.0).sum();
    let scale = if planned_rise > 1.0 {
        stair_gain / planned_rise
    } else {
        1.0
    };
    for &(len, g) in &legs {
        let grade = if g < 3.0 {
            g.clamp(1.8, 2.8)
        } else {
            (g * scale).clamp(5.2, 9.4)
        };
        push_swell(&mut out, &mut prev, grade, len);
    }

    // Act 4: Lookout Crest summit reward plateau (+0.5% summit terrace -> gentle -3.5% rollout)
    push_swell(&mut out, &mut prev, 0.5, s_crest - s_cbal);
    push_swell(&mut out, &mut prev, -3.5, s_cend - s_crest);

    // Act 5: fast Grove Descent (eased to -6.4% through the R=92 m compound bend,
    // then braking smoothly to -3.4% before the Lost Temple City entry arch)
    push_swell(&mut out, &mut prev, -8.2, (s_grove - s_cend) * 0.50);
    push_swell(&mut out, &mut prev, -9.2, (s_grove - s_cend) * 0.50);
    push_swell(&mut out, &mut prev, -6.4, (s_t_entry - s_grove) * 0.40);
    push_swell(&mut out, &mut prev, -9.2, (s_t_entry - s_grove) * 0.45);
    push_swell(&mut out, &mut prev, -3.4, (s_t_entry - s_grove) * 0.15);

    // Act 5B: Lost Temple City / cobble "Temple Run" — mild +0.6%..+1.5% across the
    // 90° 4-way ancient temple crossroads so both cobble cross-streets meet cleanly.
    push_swell(&mut out, &mut prev, -3.0, s_s1_start - s_t_entry);
    push_swell(&mut out, &mut prev, 0.6, s_s1_end - s_s1_start);
    push_hold(&mut out, &mut prev, 0.6, s_s2_start - s_s1_end);
    push_swell(&mut out, &mut prev, 1.5, s_s2_end - s_s2_start);
    push_swell(&mut out, &mut prev, -3.0, s_t_exit - s_s2_end);

    // Act 6: smooth valley return solving exact net-zero elevation back to the Stilt Village finish
    let close_len = s_fin - s_t_exit;
    let elev_left = rise_of(&out);
    let t_in = 120.0;
    let t_out = 120.0;
    let hold_len = close_len - t_in - t_out;
    if hold_len < 280.0 {
        return Err(format!("valley return too short: {hold_len:.1} m"));
    }
    let coeff = (t_in * 0.5 + hold_len + t_out * 0.5) / 100.0;
    let g_close = (-elev_left - t_in * prev / 200.0) / coeff;
    if !(-6.8..=-1.2).contains(&g_close) {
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
    let s_b1 = m3d("bridge_end")?;
    let s_canopy = m3d("canopy_start")?;
    let s_arch = m3d("arch")?;
    let s_ag = m3d("approach_grove")?;
    let s_a0 = m3d("closure_a_start")?;
    let s_a1 = m3d("closure_a_end")?;
    let s_climb = m3d("climb_start")?;
    let s_cg1 = m3d("climb_grove_1")?;
    let s_wf = m3d("waterfall")?;
    let s_mid = m3d("stair_mid")?;
    let s_bal1 = m3d("stair_balcony_1")?;
    let s_up = m3d("stair_upper")?;
    let s_sh2 = m3d("climb_shrine_2")?;
    let s_crest0 = m3d("closure_b_start")?;
    let s_cbal = m3d("crest_balcony")?;
    let s_crest = m3d("crest")?;
    let s_cend = m3d("crest_end")?;
    let s_t_entry = m3d("temple_entry")?;
    let s_s1_end = m3d("temple_s1_end")?;
    let s_s2_end = m3d("temple_s2_end")?;
    let s_t_exit = m3d("temple_exit")?;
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

    // Act 1: Stilt Village launch & open-left riverside corridor along karst_river
    // Mountain rises on rider-right (`cut_side = "right"`), sloping strictly R -> L into the valley river.
    push(
        "stilt-village-launch",
        s0,
        "open-left",
        "right",
        0.25,
        "none",
        "high",
    );
    push(
        "river-sprint-corridor",
        s_b1 + 160.0,
        "open-left",
        "right",
        0.75,
        "none",
        "normal",
    );
    push(
        "river-bank-meadow",
        s_canopy,
        "open",
        "none",
        0.95,
        "none",
        "normal",
    );

    // Act 2: Canopy tunnel through jungle_arch & canyon foothills
    push(
        "canopy-corridor",
        s_arch,
        "forest-tunnel",
        "none",
        1.55,
        "none",
        "none",
    );
    push(
        "ruin-arch-approach",
        s_ag,
        "forest-tunnel",
        "none",
        1.35,
        "none",
        "low",
    );
    push(
        "canyon-bend-approach",
        s_a0,
        "open-left",
        "right",
        1.05,
        "none",
        "none",
    );
    push(
        "canyon-foothills-corridor",
        s_a1,
        "forest-tunnel",
        "none",
        1.40,
        "none",
        "none",
    );
    push(
        "lower-karst-foothills",
        s_climb,
        "open-right",
        "left",
        1.00,
        "none",
        "none",
    );

    // Act 3: Karst Stair climb — alternating rock-cut compression and open outside karst balconies
    push(
        "karst-stair-lower",
        (s_cg1 - 120.0).max(s_climb + 120.0),
        "open-left",
        "right",
        0.95,
        "none",
        "none",
    );
    push(
        "waterfall-rock-cut",
        (s_wf - 50.0).max(s_cg1),
        "canyon-cut",
        "right",
        1.15,
        "none",
        "none",
    );
    push(
        "waterfall-exit-terrace",
        s_mid,
        "open-left",
        "right",
        0.85,
        "none",
        "none",
    );
    push(
        "karst-balcony-one",
        s_bal1,
        "open-right",
        "left",
        0.72,
        "none",
        "low",
    );
    push(
        "karst-mid-wall",
        0.5 * (s_bal1 + s_up),
        "open-left",
        "right",
        0.90,
        "none",
        "none",
    );
    push(
        "karst-upper-stair",
        s_up,
        "open-left",
        "right",
        0.85,
        "none",
        "none",
    );
    push(
        "upper-karst-bend",
        s_sh2,
        "open-right",
        "left",
        0.75,
        "none",
        "none",
    );
    push(
        "karst-summit-pitch",
        s_crest0,
        "open-left",
        "right",
        0.85,
        "none",
        "none",
    );
    let b_span = s_cbal - s_crest0;
    push(
        "high-karst-balcony",
        s_crest0 + b_span * 0.36,
        "open-left",
        "right",
        0.68,
        "none",
        "low",
    );
    push(
        "summit-kicker",
        s_crest0 + b_span * 0.68,
        "open-left",
        "right",
        0.78,
        "none",
        "none",
    );
    push(
        "lookout-balcony",
        s_cbal,
        "open-right",
        "left",
        0.65,
        "parapet",
        "none",
    );

    // Act 4: Lookout Crest summit reward
    push(
        "lookout-crest",
        s_crest,
        "open-right",
        "left",
        0.65,
        "none",
        "normal",
    );
    push(
        "crest-overlook",
        s_cend,
        "open-left",
        "right",
        0.50,
        "none",
        "none",
    );

    // Act 5: Grove Descent opening dramatically into the cobble Lost Temple City precinct
    push(
        "grove-descent",
        (s_t_entry - 75.0).max(s_cend + 200.0),
        "forest-tunnel",
        "none",
        1.45,
        "none",
        "none",
    );
    push(
        "temple-courtyard-vista",
        s_s1_end - 25.0,
        "open-left",
        "right",
        0.38,
        "none",
        "low",
    );
    push(
        "temple-ruin-chicane",
        s_s2_end - 20.0,
        "open",
        "none",
        0.30,
        "none",
        "low",
    );
    push(
        "temple-exit-avenue",
        s_t_exit + 30.0,
        "open-left",
        "right",
        0.42,
        "none",
        "normal",
    );

    // Act 6: Valley return & open-left riverside finish into Stilt Village (sloping R -> L)
    push(
        "valley-return",
        s_fin,
        "open",
        "none",
        0.95,
        "none",
        "normal",
    );
    push(
        "village-finish",
        total,
        "open-left",
        "right",
        0.65,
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

    let s_b0 = m3d("bridge_start")?;
    let s_b1 = m3d("bridge_end")?;
    let s_canopy = m3d("canopy_start")?;
    let s_arch = m3d("arch")?;
    let s_ash = m3d("approach_shrine")?;
    let s_ag = m3d("approach_grove")?;
    let s_a0 = m3d("closure_a_start")?;
    let s_a1 = m3d("closure_a_end")?;
    let s_climb = m3d("climb_start")?;
    let s_wf = m3d("waterfall")?;
    let s_mid = m3d("stair_mid")?;
    let s_bal1 = m3d("stair_balcony_1")?;
    let s_up = m3d("stair_upper")?;
    let s_sh2 = m3d("climb_shrine_2")?;
    let s_crest0 = m3d("closure_b_start")?;
    let s_cbal = m3d("crest_balcony")?;
    let s_crest = m3d("crest")?;
    let s_grove = m3d("grove")?;
    let s_t_entry = m3d("temple_entry")?;
    let s_t1_apex = m3d("temple_t1_apex")?;
    let s_s1_start = m3d("temple_s1_start")?;
    let s_s1_end = m3d("temple_s1_end")?;
    let s_t2_apex = m3d("temple_t2_apex")?;
    let s_s2_start = m3d("temple_s2_start")?;
    let s_s2_end = m3d("temple_s2_end")?;
    let s_t3_apex = m3d("temple_t3_apex")?;
    let s_s3_start = m3d("temple_s3_start")?;
    let s_t_exit = m3d("temple_exit")?;
    let s_fin = m3d("finish_flat_start")?;

    let b_span = s_cbal - s_crest0;

    let mut out = vec![
        // Act 1: Stilt Village framing Km 0 forward cone (houses ~11 m off right, river ~17 m left)
        landmark("jungle_stilt_village", 130.0, "right", 24.0, 38.0, true),
        // River dock seated on the closer near bank (~4 m road-side of karst_river centerline)
        landmark("jungle_dock", s_b0 - 110.0, "left", 15.5, 14.0, false),
        landmark(
            "jungle_grove",
            0.5 * (s_b1 + s_canopy),
            "right",
            18.0,
            14.0,
            false,
        ),
        // Act 2: Canopy gateway arch & canyon approach beats
        landmark(
            "jungle_grove",
            0.5 * (s_canopy + s_arch),
            "left",
            18.0,
            14.0,
            false,
        ),
        landmark("jungle_arch", s_arch, "span", 10.0, 10.0, false),
        landmark("jungle_shrine", s_ash, "right", 18.0, 10.0, false),
        landmark("jungle_grove", s_ag, "left", 18.0, 14.0, false),
        landmark(
            "jungle_shrine",
            0.5 * (s_a0 + s_a1),
            "right",
            18.0,
            10.0,
            false,
        ),
        landmark(
            "jungle_grove",
            0.5 * (s_a1 + s_climb),
            "left",
            18.0,
            14.0,
            false,
        ),
        // Act 3: Karst Stair climb paced every ~45–65 s at 200 W (waterfall ~2.1 km past arch)
        landmark("jungle_grove", s_climb + 120.0, "left", 18.0, 14.0, false),
        landmark("jungle_waterfall", s_wf, "right", 24.0, 14.0, false),
        landmark("jungle_shrine", s_mid - 100.0, "left", 18.0, 10.0, false),
        landmark("jungle_grove", s_bal1 + 60.0, "right", 18.0, 14.0, false),
        landmark("jungle_shrine", s_up - 60.0, "left", 18.0, 10.0, false),
        landmark("jungle_shrine", s_sh2, "right", 18.0, 10.0, false),
        landmark(
            "jungle_grove",
            s_crest0 + b_span * 0.36,
            "right",
            18.0,
            14.0,
            false,
        ),
        landmark(
            "jungle_shrine",
            s_crest0 + b_span * 0.72,
            "right",
            18.0,
            10.0,
            false,
        ),
        // Act 4: Lookout Crest summit reward (~62 m ahead of the 7330 m peak, dead-ahead on open-left bend)
        landmark("jungle_lookout", s_crest + 75.0, "left", 20.0, 14.0, false),
        // Act 5: Grove Descent
        landmark("jungle_grove", s_grove, "left", 18.0, 14.0, false),
        // Act 5B: Lost Temple City (~825 m cobble precinct framed by twin jungle_arch gateways)
        // Entry Gate spanning the approach straight
        landmark("jungle_arch", s_t_entry - 20.0, "span", 10.0, 10.0, false),
        // Avenue #1 (right) welcoming the rider into the ruined stone city
        landmark(
            "jungle_temple_avenue",
            s_t_entry + 25.0,
            "right",
            14.5,
            10.0,
            true,
        ),
        // Hero Plaza #1: stepped pyramid courtyard dead-ahead on the open-left outside of Turn 1
        landmark(
            "jungle_temple_courtyard",
            s_t1_apex + 30.0,
            "left",
            21.5,
            18.0,
            false,
        ),
        // Alternating stone avenue colonnades along Avenue Straight 1 approaching the crossroads
        landmark(
            "jungle_temple_avenue",
            s_s1_start + 40.0,
            "left",
            14.0,
            10.0,
            true,
        ),
        landmark(
            "jungle_temple_avenue",
            s_s1_start + 95.0,
            "right",
            14.0,
            10.0,
            true,
        ),
        // 4-Way Ancient Temple Crossroads Corner 1 (inside-left): monumental Hall of Columns sanctuary
        landmark(
            "jungle_temple_sanctuary",
            s_s1_end - 22.0,
            "left",
            20.0,
            15.0,
            false,
        ),
        // Corner 2 (near-right): carved ruin avenue walls framing the approach before East Sanctuary Way
        landmark(
            "jungle_temple_avenue",
            s_s1_end - 8.0,
            "right",
            13.5,
            10.0,
            true,
        ),
        // Corner 3 (far-right hero vista): stepped Mayan pyramid at the 45° apex between both cross-streets
        landmark("jungle_ruin", s_t2_apex + 11.5, "right", 27.0, 26.0, false),
        // Corner 4 (far-left / exit-right): ruin colonnade framing the exit corner past Temple Plaza Causeway
        landmark(
            "jungle_temple_avenue",
            s_s2_start + 10.0,
            "right",
            13.5,
            10.0,
            true,
        ),
        // Paired exit colonnade on inside-left leaving the 4-way crossroads
        landmark(
            "jungle_temple_avenue",
            s_s2_start + 18.0,
            "left",
            13.5,
            10.0,
            true,
        ),
        // Alternating stone avenue colonnades along Avenue Straight 2 (+1.5% cobble avenue)
        landmark(
            "jungle_temple_avenue",
            s_s2_start + 75.0,
            "left",
            14.0,
            10.0,
            true,
        ),
        landmark(
            "jungle_temple_avenue",
            s_s2_end - 35.0,
            "right",
            14.0,
            10.0,
            true,
        ),
        // Overlook shrine framing the open-left outside of Turn 3
        landmark("jungle_shrine", s_t3_apex + 28.0, "left", 18.0, 10.0, false),
        // Paired colonnade lining the final cobble sprint to the Exit Gate
        landmark(
            "jungle_temple_avenue",
            s_s3_start + 35.0,
            "left",
            14.0,
            10.0,
            true,
        ),
        landmark(
            "jungle_temple_avenue",
            s_s3_start + 95.0,
            "right",
            14.0,
            10.0,
            true,
        ),
        // Exit Gate spanning the Exit Gate Straight as the rider launches into Act 6
        landmark("jungle_arch", s_t_exit - 25.0, "span", 10.0, 10.0, false),
        // Act 6: Valley return beats into Stilt Village finish
        landmark(
            "jungle_shrine",
            s_t_exit + 220.0,
            "right",
            18.0,
            10.0,
            false,
        ),
        landmark(
            "jungle_grove",
            0.5 * (s_t_exit + 220.0 + s_fin),
            "left",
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

fn build_surfaces(built: &Built, spans: &[Span], course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };
    let s_t_entry = m3d("temple_entry")?;
    let s_t_exit = m3d("temple_exit")?;

    let start_m = (s_t_entry - 30.0).max(0.0).round();
    let end_m = (s_t_exit - 10.0).min(total).round();
    Ok(vec![json!({
        "start_m": start_m,
        "length_m": (end_m - start_m).max(1.0),
        "surface": "cobblestones-soft",
    })])
}

/// Two continuing `cobblestones-soft` flagstone arms radiating from the 90° left
/// Temple Crossroads (`52 -> 22 -> 52 m`) so it renders as a real 4-way ancient
/// intersection without overlapping ribbons:
/// - `East Sanctuary Way` at θ = -28° (`angle_deg = 118°` → world heading `+90°`,
///   extending perpendicular right opposite the exit leg),
/// - `Temple Plaza Causeway` at θ = -62° (`angle_deg = 62°` → world heading `0°`,
///   continuing dead straight ahead from the incoming approach).
fn build_branch_roads(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let h_s1_end = built.mark("temple_s1_end")?;
    let ease_len = 52.0 * 15.0_f64.to_radians();
    let at_east = h_to_3d(
        spans,
        total,
        h_s1_end + ease_len + 22.0 * 13.0_f64.to_radians(),
    );
    let at_causeway = h_to_3d(
        spans,
        total,
        h_s1_end + ease_len + 22.0 * 47.0_f64.to_radians(),
    );
    Ok(vec![
        json!({
            "at_m": (at_east * 10.0).round() / 10.0,
            "side": "right",
            "angle_deg": 118.0,
            "length_m": 65.0,
            "width_m": 6.4,
            "surface": "cobblestones-soft",
            "grade_pct": 0.5,
            "closed_gate": false,
            "label": "East Sanctuary Way",
        }),
        json!({
            "at_m": (at_causeway * 10.0).round() / 10.0,
            "side": "right",
            "angle_deg": 62.0,
            "length_m": 65.0,
            "width_m": 6.4,
            "surface": "cobblestones-soft",
            "grade_pct": 0.5,
            "closed_gate": false,
            "label": "Temple Plaza Causeway",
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
    let s_cbal = m3d("crest_balcony")?;
    let s_cend = m3d("crest_end")?;
    let s_t_entry = m3d("temple_entry")?;
    let s_t_exit = m3d("temple_exit")?;

    let climb_end = (s_cbal - 20.0).max(s_climb + 400.0);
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
            "end_m": 450.0,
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
            "start_m": (s_cend + 60.0).round(),
            "end_m": (s_t_entry - 50.0).round(),
        }),
        json!({
            "id": "temple-run",
            "name": "Temple Run",
            "kind": "sprint",
            "start_m": (s_t_entry - 20.0).round(),
            "end_m": (s_t_exit - 25.0).round(),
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
        "A {length_phrase} tropical karst river-valley loop launching from the riverside Stilt Village along Karst River past the dock and twin stone-arch bridge, threading the jungle ruin arch and climbing the Karst Stair past a rock-cut waterfall to Lookout Crest before sweeping down the Grove Descent and carving through the cobble-paved Lost Temple City on Temple Run back to the valley finish."
    )
}

#[derive(Default)]
struct CourseExtras<'a> {
    surfaces: &'a [Value],
    zones: &'a [Value],
    landmarks: &'a [Value],
    named_segments: &'a [Value],
    crossings: &'a [Value],
    branch_roads: &'a [Value],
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
        "closed": true,
        "kind": "road",
        "start": {"x": start_x, "z": start_z, "heading_rad": heading_rad},
        "segments": built.segments,
        "grade": spans.iter().map(Span::json).collect::<Vec<_>>(),
    });
    if !extras.surfaces.is_empty() {
        obj["surfaces"] = json!(extras.surfaces);
    }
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
    if !extras.branch_roads.is_empty() {
        obj["branch_roads"] = json!(extras.branch_roads);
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
    for summit in (235..=252).rev() {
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
    const K_MIN: f64 = 0.90;
    const K_MAX: f64 = 1.35;
    const FIT_LENGTH_TOL_M: f64 = 5.0;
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
        if len_err <= FIT_LENGTH_TOL_M && ascent_ok {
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

fn shift_centerline_y(value: &mut Value, dy: f64) -> Result<(), String> {
    let Some(points) = value.get_mut("centerline").and_then(Value::as_array_mut) else {
        return Err("baked route JSON missing centerline array".to_owned());
    };
    for point in points {
        let Some(coords) = point.as_array_mut() else {
            return Err("centerline point is not an array".to_owned());
        };
        if coords.len() != 3 {
            return Err("centerline point does not have 3 coordinates".to_owned());
        }
        let y = coords[1]
            .as_f64()
            .ok_or_else(|| "centerline y coordinate is not a number".to_owned())?;
        let shifted = ((y + dy) * 1000.0).round() / 1000.0;
        coords[1] = json!(shifted);
    }
    Ok(())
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
        0.5 * (built.mark("bridge_start")? + built.mark("bridge_end")?),
    );
    let crossings = build_crossings(&rough_course, bridge_target)?;
    let bridge_start = crossings[0]["start_m"]
        .as_f64()
        .ok_or("missing bridge crossing start_m")?;

    let surfaces = build_surfaces(&built, &spans, &rough_course)?;
    let zones = build_zones(&built, &spans, &rough_course)?;
    let landmarks = build_landmarks(&built, &spans, &rough_course)?;
    let named_segments = build_named_segments(&built, &spans, &rough_course)?;
    let branch_roads = build_branch_roads(&built, &spans, &rough_course)?;

    let length_m = rough_course.length_m();
    let value = course_json(
        &built,
        &spans,
        offset_x,
        offset_z,
        0.0,
        &CourseExtras {
            surfaces: &surfaces,
            zones: &zones,
            landmarks: &landmarks,
            named_segments: &named_segments,
            crossings: &crossings,
            branch_roads: &branch_roads,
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
    shift_centerline_y(&mut baked, VALLEY_DATUM_Y)?;
    baked["water_table_y"] = json!(WATER_TABLE_Y);

    let baked_preview = Course::from_str(&route_json_text(&baked)?)?;
    let rivers = build_rivers(&baked_preview, bridge_start);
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
    println!("start flat {flat_total:.0} m ({flat_bwd:.0} m approach + {flat_fwd:.0} m launch)");
    println!("crossings {crossings:?}");
    println!("branch_roads {branch_roads:?}");
    println!("surfaces {surfaces:?}");
    println!("named_segments {named_segments:?}");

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
    for seg in &built.segments {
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
