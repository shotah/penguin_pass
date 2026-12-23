//! Generate `godot/routes/redrock_caldera/route.json`.
//!
//! Redrock Caldera — a closed ~9.5 km grade-separated Figure-8 desert oasis and
//! canyon circuit with two distinct lobes:
//!   - Lobe 1 (Oasis Lagoon & Red-Dirt Badlands Lobe, CCW / left turns):
//!     Start/Finish straight -> Arroyo Oasis Town -> Bridge #1 (stone-arch over
//!     `oasis_east`) -> Oasis Shore Gravel -> Natural Sandstone Arch straight
//!     framing the horizon volcano -> Rolling Red-Dirt Badlands Mining Sector ->
//!     Bridge #2 (iron-truss over `canyon_wash`) -> 76 m RockTunnel under the
//!     Figure-8 mesa neck.
//!   - Lobe 2 (El Mirador Canyon Climb & Mesa Overpass Lobe, CW / right turns):
//!     Exits RockTunnel -> El Mirador 2-switchback canyon climb -> flat >= 120 m
//!     Caldera Lookout crest breather -> Fast eased mesa descent (<= -6.0%) ->
//!     Over-Tunnel Mesa Crossing (~85 deg directly over the RockTunnel) -> gentle
//!     descent to Bridge #3 (covered-wood over `oasis_west`) -> Oasis Promenade
//!     Sprint -> Arroyo Oasis Finish.
//!
//! Two independent orthogonal 2×2 analytical closures close Lobe 2 back onto the
//! exact Figure-8 crossing point `C` and close Lobe 1 back onto `(0, 0)` to
//! sub-millimetre precision, while scale `k` fits the 3D lap length to ~9,500 m.

#[path = "mod.rs"]
mod redrock_caldera;

use std::f64::consts::{FRAC_PI_2, PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, Severity, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const TARGET_LENGTH_M: f64 = 9_500.0;
const WATER_TABLE_Y: f64 = -2.40;
const MIN_ROAD_ELEV_M: f64 = -0.30;

const BRIDGE1_LEN_M: f64 = 16.0;
const BRIDGE1_DROP_M: f64 = 2.6;
const BRIDGE2_LEN_M: f64 = 26.0;
const BRIDGE2_DROP_M: f64 = 3.4;
const BRIDGE3_LEN_M: f64 = 20.0;
const BRIDGE3_DROP_M: f64 = 3.0;
const ROCK_TUNNEL_LEN_M: f64 = 76.0;

const B1_TARGET_Y: f64 = 0.50;
const ARCH_CREST_Y: f64 = 38.00;
const BADLANDS_DIP_Y: f64 = 14.00;
const BADLANDS_RIDGE_Y: f64 = 47.00;
const B2_TARGET_Y: f64 = 1.00;
const TUNNEL_TARGET_Y: f64 = 2.00;
const SUMMIT_TARGET_Y: f64 = 113.00;
const OVERPASS_TARGET_Y: f64 = 22.50;
const B3_TARGET_Y: f64 = 1.50;

const CROSS_LOW_HEADING_DEG: f64 = 140.0;
const CROSS_HIGH_HEADING_DEG: f64 = 225.0; // 85 deg crossing angle with lower leg
const ARCH_HEADING_DEG: f64 = 75.0; // Sandstone Arch straightaway frames the horizon volcano

#[allow(dead_code)]
#[derive(Clone, Copy, Debug)]
pub struct BridgeSlot {
    pub start_m: f64,
    pub length_m: f64,
    pub mid_m: f64,
    pub cx: f64,
    pub cz: f64,
    pub tx: f64,
    pub tz: f64,
    pub deck_y: f64,
}

#[allow(dead_code)]
pub struct CourseLayout {
    pub course: Course,
    pub lap_m: f64,
    pub water_table_y: f64,
    pub b1: BridgeSlot,
    pub b2: BridgeSlot,
    pub b3: BridgeSlot,
    pub tunnel_start_m: f64,
    pub tunnel_len_m: f64,
    pub tunnel_mid_m: f64,
    pub overpass_m: f64,
    pub summit_m: f64,
    pub s_town_end: f64,
    pub s_badlands_start: f64,
    pub s_sandstone_arch: f64,
    pub s_badlands_end: f64,
    pub s_el_mirador_start: f64,
    pub s_switchback_mid: f64,
    pub s_el_mirador_end: f64,
    pub s_finish_town_start: f64,
}

#[derive(Default)]
pub struct ZoneContribution {
    pub rivers: Vec<Value>,
    pub landmarks: Vec<Value>,
    pub zones: Vec<Value>,
    pub surfaces: Vec<Value>,
    pub named_segments: Vec<Value>,
}

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    FixedLine(f64),
    Closure1A,
    Closure1B,
    Closure2A,
    Closure2B,
    Arc(f64, f64), // radius_m, signed_deg (+ left/CCW, - right/CW)
    Mark(&'static str),
}

/// Part 1a: Start (0 deg) -> Arroyo Oasis Town -> Bridge #1 -> Oasis Shore ->
/// Sandstone Arch (+75 deg, framing volcano) -> Rolling Badlands -> Bridge #2 ->
/// Lower RockTunnel Crossing C (+140 deg).
/// Sum of angles: +20 - 15 + 70 - 25 + 25 + 105 + 45 - 45 - 20 - 20 = +140 deg.
const PLAN_1A: &[Step] = &[
    Step::FixedLine(130.0),
    Step::Mark("start_flat_end"),
    // Arroyo Oasis Town gentle left sweep (+20 deg -> +20 deg)
    Step::Arc(250.0, 20.0),
    Step::Line(360.0),
    // Gentle right sweep through eastern Arroyo (-15 deg -> +5 deg)
    Step::Arc(260.0, -15.0),
    Step::Line(310.0),
    Step::Mark("town_end"),
    // Bridge #1 straight (180 m at +5 deg)
    Step::FixedLine(90.0),
    Step::Mark("b1_mid"),
    Step::FixedLine(90.0),
    // Oasis Shore sweeping left curve onto Sandstone Arch bearing (+70 deg -> +75 deg)
    Step::Arc(230.0, 16.0),
    Step::Arc(112.0, 38.0),
    Step::Arc(230.0, 16.0),
    Step::Line(290.0),
    // Shore S-kink before Sandstone Arch straight (-25 deg -> +50 deg, +25 deg -> +75 deg)
    Step::Arc(220.0, -25.0),
    Step::Line(185.0),
    Step::Arc(220.0, 25.0),
    Step::Mark("badlands_start"),
    // Sandstone Arch straightaway (+75 deg, framing horizon volcano dead-ahead)
    Step::FixedLine(260.0),
    Step::Mark("sandstone_arch"),
    Step::FixedLine(140.0),
    // Badlands compound left bend swinging West (+105 deg -> +180 deg)
    Step::Arc(220.0, 20.0),
    Step::Arc(102.0, 65.0),
    Step::Arc(220.0, 20.0),
    Step::Line(180.0),
    Step::Mark("badlands_dip"),
    Step::Line(210.0),
    // Red-rock mesa sweep South-West (+45 deg -> +225 deg)
    Step::Arc(210.0, 45.0),
    Step::Line(310.0),
    Step::Mark("badlands_ridge"),
    Step::Line(160.0),
    // Right sweep back to West onto northern closure straight (-45 deg -> +180 deg, West)
    Step::Arc(220.0, -45.0),
    Step::Closure1A, // North badlands straight (+180 deg, West)
    Step::Mark("badlands_end"),
    // Gentle right curve onto Bridge #2 straight (-20 deg -> +160 deg)
    Step::Arc(230.0, -20.0),
    // Bridge #2 straight (190 m at +160 deg)
    Step::FixedLine(95.0),
    Step::Mark("b2_mid"),
    Step::FixedLine(95.0),
    // Curve into Lower RockTunnel approach (-20 deg -> +140 deg = CROSS_LOW_HEADING_DEG)
    Step::Arc(230.0, -20.0),
    Step::Mark("lower_cross_start"),
    Step::FixedLine(130.0),
    Step::Mark("cross_low"),
];

/// Part 2: Lobe 2 (El Mirador Canyon Climb & Mesa Descent Lobe), starting at C (+140 deg)
/// and returning analytically to C (+225 deg == -135 deg).
/// Sum of angles: -50 - 110 + 120 - 100 - 55 - 110 + 50 - 20 = -275 deg (+140 - 275 = -135 == +225 deg).
const PLAN_2: &[Step] = &[
    // Straight exit from RockTunnel (+130 m past C so lower leg stays flat within 120 m disc)
    Step::FixedLine(130.0),
    Step::Mark("el_mirador_start"),
    // Lower canyon curve to North (-50 deg -> +90 deg, North)
    Step::Arc(220.0, -50.0),
    Step::Closure2A, // El Mirador lower ramp (+90 deg, North)
    // Switchback #1: varied compound RIGHT sweep (-110 deg -> -20 deg, R=200->94->200)
    Step::Arc(200.0, -18.0),
    Step::Arc(94.0, -74.0),
    Step::Arc(200.0, -18.0),
    Step::Line(130.0),
    Step::Mark("switchback_mid"),
    // Switchback #2: varied compound LEFT sweep (+120 deg -> +100 deg, R=215->106->215)
    Step::Arc(215.0, 20.0),
    Step::Arc(106.0, 80.0),
    Step::Arc(215.0, 20.0),
    Step::Line(85.0),
    // Upper climb compound RIGHT sweep onto Caldera Summit Crest (-100 deg -> 0 deg, East)
    Step::Arc(210.0, -18.0),
    Step::Arc(98.0, -64.0),
    Step::Arc(210.0, -18.0),
    Step::Mark("el_mirador_end"),
    Step::Closure2B, // Caldera Summit Crest straight (0 deg, East — orthogonal to Closure2A!)
    // Fast sweeping mesa descent off summit (-55 deg -> -55 deg, SE)
    Step::Arc(210.0, -15.0),
    Step::Arc(102.0, -25.0),
    Step::Arc(210.0, -15.0),
    Step::Line(230.0),
    // Panoramic outer canyon right sweep (-110 deg -> -165 deg, WSW)
    Step::Arc(220.0, -20.0),
    Step::Arc(98.0, -70.0),
    Step::Arc(220.0, -20.0),
    Step::Line(560.0),
    // Scenic left canyon S-bend (+50 deg -> -115 deg, SSW)
    Step::Arc(220.0, 50.0),
    Step::Line(155.0),
    // Final descent curve aligning onto Upper Mesa Overpass (-20 deg -> -135 == +225 deg, SW)
    Step::Arc(230.0, -20.0),
    Step::Mark("upper_cross_start"),
    Step::FixedLine(130.0),
    Step::Mark("cross_high"),
];

/// Part 1b: Overpass C (+225 deg) -> Bridge #3 -> Oasis Promenade Sprint -> Finish (0 deg).
/// Sum of angles: +45 - 20 + 85 + 25 = +135 deg (+225 + 135 = +360 == 0 deg).
const PLAN_1B: &[Step] = &[
    // Straight mesa shelf past C (125 m flat so upper leg stays >= 20 m above lower leg)
    Step::FixedLine(125.0),
    Step::Mark("overpass_exit"),
    // Gentle descent curve to South (+45 deg -> +270 deg, South)
    Step::Arc(230.0, 45.0),
    Step::Closure1B, // Post-overpass valley descent straight (+270 deg, South — orthogonal to Closure1A!)
    // Gentle right bend onto Bridge #3 straight (-20 deg -> +250 deg)
    Step::Arc(220.0, -20.0),
    // Bridge #3 straight (180 m at +250 deg)
    Step::FixedLine(90.0),
    Step::Mark("b3_mid"),
    Step::FixedLine(90.0),
    // Oasis Promenade Sprint compound left bend (+85 deg -> +335 == -25 deg)
    Step::Arc(220.0, 17.0),
    Step::Arc(100.0, 51.0),
    Step::Arc(220.0, 17.0),
    Step::Line(100.0),
    Step::Mark("finish_town_start"),
    // Final sweep aligning onto Arroyo Finish Straight (+25 deg -> 0 deg)
    Step::Arc(230.0, 25.0),
    Step::Line(340.0),
    Step::Mark("finish_flat_start"),
    Step::FixedLine(130.0),
    Step::Mark("end"),
];

#[derive(Clone, Copy)]
struct ClosureLens {
    l1a: f64,
    l1b: f64,
    l2a: f64,
    l2b: f64,
}

struct PlanMark {
    name: &'static str,
    s_h: f64,
    x: f64,
    z: f64,
    heading: f64,
}

struct Built {
    segments: Vec<Value>,
    marks: Vec<PlanMark>,
    total_h: f64,
    end_x: f64,
    end_z: f64,
    end_heading: f64,
    h1a: f64,
    h1b: f64,
    h2a: f64,
    h2b: f64,
}

impl Built {
    fn mark(&self, name: &str) -> Result<(f64, f64, f64, f64), String> {
        self.marks
            .iter()
            .find(|m| m.name == name)
            .map(|m| (m.s_h, m.x, m.z, m.heading))
            .ok_or_else(|| format!("missing plan mark '{name}'"))
    }

    fn mark_s(&self, name: &str) -> Result<f64, String> {
        Ok(self.mark(name)?.0)
    }
}

struct Builder {
    x: f64,
    z: f64,
    heading: f64,
    s: f64,
    segments: Vec<Value>,
    pending_line: f64,
    marks: Vec<PlanMark>,
}

impl Builder {
    fn new(x: f64, z: f64, heading: f64) -> Self {
        Self {
            x,
            z,
            heading,
            s: 0.0,
            segments: Vec::new(),
            pending_line: 0.0,
            marks: Vec::new(),
        }
    }

    fn flush_line(&mut self) {
        if self.pending_line > 1e-9 {
            self.segments.push(json!({
                "type": "line",
                "length_m": self.pending_line,
            }));
            self.pending_line = 0.0;
        }
    }

    fn mark(&mut self, name: &'static str) {
        self.marks.push(PlanMark {
            name,
            s_h: self.s,
            x: self.x,
            z: self.z,
            heading: self.heading,
        });
    }

    fn line(&mut self, length: f64) {
        if length <= 0.0 {
            return;
        }
        self.pending_line += length;
        self.x += length * self.heading.cos();
        self.z += length * self.heading.sin();
        self.s += length;
    }

    fn arc(&mut self, radius: f64, angle: f64) {
        self.flush_line();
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

    fn finish(mut self, h1a: f64, h1b: f64, h2a: f64, h2b: f64) -> Built {
        self.flush_line();
        Built {
            segments: self.segments,
            marks: self.marks,
            total_h: self.s,
            end_x: self.x,
            end_z: self.z,
            end_heading: self.heading,
            h1a,
            h1b,
            h2a,
            h2b,
        }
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
    let normal = heading + dir * FRAC_PI_2;
    let cx = x + radius * normal.cos();
    let cz = z + radius * normal.sin();
    let start_from_center = heading - dir * FRAC_PI_2;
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

fn trace_steps(
    steps: &[Step],
    start_x: f64,
    start_z: f64,
    start_h: f64,
    k: f64,
    lens: ClosureLens,
) -> Built {
    let mut b = Builder::new(start_x, start_z, start_h);
    let (mut h1a, mut h1b, mut h2a, mut h2b) = (0.0, 0.0, 0.0, 0.0);

    for &step in steps {
        match step {
            Step::Line(len) => b.line(len * k),
            Step::FixedLine(len) => b.line(len),
            Step::Closure1A => {
                h1a = b.heading;
                b.line(lens.l1a);
            }
            Step::Closure1B => {
                h1b = b.heading;
                b.line(lens.l1b);
            }
            Step::Closure2A => {
                h2a = b.heading;
                b.line(lens.l2a);
            }
            Step::Closure2B => {
                h2b = b.heading;
                b.line(lens.l2b);
            }
            Step::Arc(radius, deg) => b.arc(radius, deg.to_radians()),
            Step::Mark(name) => b.mark(name),
        }
    }

    b.finish(h1a, h1b, h2a, h2b)
}

fn build_full_plan(k: f64, lens: ClosureLens) -> Built {
    let mut combined = Vec::with_capacity(PLAN_1A.len() + PLAN_2.len() + PLAN_1B.len());
    combined.extend_from_slice(PLAN_1A);
    combined.extend_from_slice(PLAN_2);
    combined.extend_from_slice(PLAN_1B);
    trace_steps(&combined, 0.0, 0.0, 0.0, k, lens)
}

fn solve_2x2(ex: f64, ez: f64, ha: f64, hb: f64) -> Result<(f64, f64), String> {
    let ca = ha.cos();
    let sa = ha.sin();
    let cb = hb.cos();
    let sb = hb.sin();
    let det = ca * sb - sa * cb;
    if det.abs() < 0.3 {
        return Err(format!("ill-conditioned closure system: det {det:.4}"));
    }
    let la = (-ex * sb + ez * cb) / det;
    let lb = (ca * (-ez) - sa * (-ex)) / det;
    Ok((la, lb))
}

fn solve_figure8_closures(k: f64) -> Result<ClosureLens, String> {
    let zero = ClosureLens {
        l1a: 0.0,
        l1b: 0.0,
        l2a: 0.0,
        l2b: 0.0,
    };
    let probe2 = trace_steps(
        PLAN_2,
        0.0,
        0.0,
        CROSS_LOW_HEADING_DEG.to_radians(),
        k,
        zero,
    );
    let h2_err = angle_diff(probe2.end_heading, CROSS_HIGH_HEADING_DEG.to_radians()).abs();
    if h2_err > 1e-9 {
        return Err(format!("Lobe 2 heading mismatch: err {h2_err} rad"));
    }
    let (l2a, l2b) = solve_2x2(probe2.end_x, probe2.end_z, probe2.h2a, probe2.h2b)?;
    if !(60.0..=720.0).contains(&l2a) || !(120.0..=720.0).contains(&l2b) {
        return Err(format!(
            "Lobe 2 closure lengths out of bounds at k={k:.4}: l2a={l2a:.1} m, l2b={l2b:.1} m"
        ));
    }

    let half = ClosureLens {
        l1a: 0.0,
        l1b: 0.0,
        l2a,
        l2b,
    };
    let probe1 = build_full_plan(k, half);
    let h1_err = angle_diff(probe1.end_heading, 0.0).abs();
    if h1_err > 1e-9 {
        return Err(format!("Full Figure-8 heading mismatch: err {h1_err} rad"));
    }
    let (l1a, l1b) = solve_2x2(probe1.end_x, probe1.end_z, probe1.h1a, probe1.h1b)?;
    if !(60.0..=720.0).contains(&l1a) || !(60.0..=720.0).contains(&l1b) {
        return Err(format!(
            "Lobe 1 closure lengths out of bounds at k={k:.4}: l1a={l1a:.1} m, l1b={l1b:.1} m"
        ));
    }

    let lens = ClosureLens { l1a, l1b, l2a, l2b };
    let closed = build_full_plan(k, lens);
    let lap_gap = closed.end_x.hypot(closed.end_z);
    if lap_gap > 1e-6 {
        return Err(format!("Figure-8 lap gap {lap_gap} m > 1e-6 m"));
    }
    let (_, cx_low, cz_low, _) = closed.mark("cross_low")?;
    let (_, cx_high, cz_high, _) = closed.mark("cross_high")?;
    let cross_gap = (cx_high - cx_low).hypot(cz_high - cz_low);
    if cross_gap > 1e-6 {
        return Err(format!("Figure-8 crossing gap {cross_gap} m > 1e-6 m"));
    }
    Ok(lens)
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

fn push_exact_zero_to_zero(
    out: &mut Vec<Span>,
    length: f64,
    delta_y: f64,
    t_in: f64,
    t_out: f64,
) -> Result<f64, String> {
    let hold_len = length - t_in - t_out;
    if hold_len < 10.0 {
        return Err(format!(
            "exact rise span too short: len={length:.1}, t_in={t_in:.1}, t_out={t_out:.1}"
        ));
    }
    let eff = hold_len + 0.5 * (t_in + t_out);
    let grade = delta_y * 100.0 / eff;
    out.push(Span::Smooth {
        length: t_in,
        to: grade,
    });
    out.push(Span::Hold {
        length: hold_len,
        grade,
    });
    out.push(Span::Smooth {
        length: t_out,
        to: 0.0,
    });
    Ok(grade)
}

struct TwoStageSpec {
    length: f64,
    delta_y: f64,
    t_in: f64,
    t_mid: f64,
    t_out: f64,
    frac1: f64,
    r1: f64,
    r2: f64,
}

fn push_two_stage_zero_to_zero(
    out: &mut Vec<Span>,
    spec: TwoStageSpec,
) -> Result<(f64, f64), String> {
    let avail = spec.length - spec.t_in - spec.t_mid - spec.t_out;
    if avail < 40.0 {
        return Err(format!("two-stage span too short: avail={avail:.1} m"));
    }
    let h1 = avail * spec.frac1;
    let h2 = avail - h1;
    let eff = 0.5 * spec.t_in * spec.r1
        + h1 * spec.r1
        + 0.5 * spec.t_mid * (spec.r1 + spec.r2)
        + h2 * spec.r2
        + 0.5 * spec.t_out * spec.r2;
    let base = spec.delta_y * 100.0 / eff;
    let g1 = base * spec.r1;
    let g2 = base * spec.r2;
    out.push(Span::Smooth {
        length: spec.t_in,
        to: g1,
    });
    out.push(Span::Hold {
        length: h1,
        grade: g1,
    });
    out.push(Span::Smooth {
        length: spec.t_mid,
        to: g2,
    });
    out.push(Span::Hold {
        length: h2,
        grade: g2,
    });
    out.push(Span::Smooth {
        length: spec.t_out,
        to: 0.0,
    });
    Ok((g1, g2))
}

struct GradeSummary {
    spans: Vec<Span>,
    summit_mid_h: f64,
    climb_grades: (f64, f64),
    descent_grades: (f64, f64),
    post_overpass_grade: f64,
    promenade_grade: f64,
    badlands_grades: (f64, f64, f64, f64),
}

fn build_grade_spans(built: &Built) -> Result<GradeSummary, String> {
    let total = built.total_h;
    let s_start_flat = built.mark_s("start_flat_end")?;
    let s_b1 = built.mark_s("b1_mid")?;
    let s_arch = built.mark_s("sandstone_arch")?;
    let s_dip = built.mark_s("badlands_dip")?;
    let s_ridge = built.mark_s("badlands_ridge")?;
    let s_b2 = built.mark_s("b2_mid")?;
    let s_low = built.mark_s("cross_low")?;
    let s_mirador_start = built.mark_s("el_mirador_start")?;
    let s_mirador_end = built.mark_s("el_mirador_end")?;
    let s_high = built.mark_s("cross_high")?;
    let s_over_exit = built.mark_s("overpass_exit")?;
    let s_b3 = built.mark_s("b3_mid")?;
    let s_fin_flat = built.mark_s("finish_flat_start")?;

    let mut out = Vec::new();
    let mut cursor = 0.0;

    let push_hold = |out: &mut Vec<Span>, cursor: &mut f64, end_h: f64, grade: f64| {
        let len = end_h - *cursor;
        if len > 1e-6 {
            out.push(Span::Hold { length: len, grade });
            *cursor = end_h;
        }
    };

    // 1. Start flat straight (0 .. start_flat_end, y = 0.0 m).
    push_hold(&mut out, &mut cursor, s_start_flat, 0.0);

    // 2. Arroyo Oasis Town gentle rise to Bridge #1 deck (y = +0.50 m, flat ±24 m around b1_mid).
    let b1_flat_lo = s_b1 - 24.0;
    let b1_flat_hi = s_b1 + 24.0;
    push_exact_zero_to_zero(&mut out, b1_flat_lo - cursor, B1_TARGET_Y, 55.0, 55.0)?;
    cursor = b1_flat_lo;
    push_hold(&mut out, &mut cursor, b1_flat_hi, 0.0);

    // 3. Oasis Shore & Sandstone Arch climb (+0.50 m -> +34.00 m), with flat crest through arch.
    let arch_flat_lo = s_arch - 45.0;
    let arch_flat_hi = s_arch + 45.0;
    let g_b1 = push_exact_zero_to_zero(
        &mut out,
        arch_flat_lo - cursor,
        ARCH_CREST_Y - B1_TARGET_Y,
        65.0,
        65.0,
    )?;
    cursor = arch_flat_lo;
    push_hold(&mut out, &mut cursor, arch_flat_hi, 0.0);

    // 4. Rolling Badlands dip (+34.00 m -> +16.00 m) into red-dirt mining basin.
    let dip_lo = s_dip - 20.0;
    let dip_hi = s_dip + 20.0;
    let g_b2 = push_exact_zero_to_zero(
        &mut out,
        dip_lo - cursor,
        BADLANDS_DIP_Y - ARCH_CREST_Y,
        55.0,
        55.0,
    )?;
    cursor = dip_lo;
    push_hold(&mut out, &mut cursor, dip_hi, 0.0);

    // 5. Rolling Badlands ridge (+16.00 m -> +48.00 m) past watertower & windmill.
    let ridge_lo = s_ridge - 25.0;
    let ridge_hi = s_ridge + 25.0;
    let g_b3 = push_exact_zero_to_zero(
        &mut out,
        ridge_lo - cursor,
        BADLANDS_RIDGE_Y - BADLANDS_DIP_Y,
        55.0,
        55.0,
    )?;
    cursor = ridge_lo;
    push_hold(&mut out, &mut cursor, ridge_hi, 0.0);

    // 6. Badlands descent down to Bridge #2 deck (+48.00 m -> +1.00 m, flat ±30 m around b2_mid).
    let b2_flat_lo = s_b2 - 30.0;
    let b2_flat_hi = s_b2 + 30.0;
    let g_b4 = push_exact_zero_to_zero(
        &mut out,
        b2_flat_lo - cursor,
        B2_TARGET_Y - BADLANDS_RIDGE_Y,
        65.0,
        65.0,
    )?;
    cursor = b2_flat_lo;
    push_hold(&mut out, &mut cursor, b2_flat_hi, 0.0);

    // 7. Canyon approach to RockTunnel (+1.00 m -> +2.00 m), flat through tunnel and exit clearing
    //    (up to el_mirador_start = cross_low + 130 m) so y_low <= +2.00 m across the 120 m crossing disc.
    let tun_flat_lo = s_low - 46.0;
    push_exact_zero_to_zero(
        &mut out,
        tun_flat_lo - cursor,
        TUNNEL_TARGET_Y - B2_TARGET_Y,
        35.0,
        35.0,
    )?;
    cursor = tun_flat_lo;
    push_hold(&mut out, &mut cursor, s_mirador_start, 0.0);

    // 8. El Mirador Cat 3 canyon climb (+2.00 m -> +123.00 m) + >= 130 m flat summit crest breather.
    let summit_lo = s_mirador_end;
    let summit_hi = s_mirador_end + 135.0;
    let climb_grades = push_two_stage_zero_to_zero(
        &mut out,
        TwoStageSpec {
            length: summit_lo - cursor,
            delta_y: SUMMIT_TARGET_Y - TUNNEL_TARGET_Y,
            t_in: 55.0,
            t_mid: 55.0,
            t_out: 55.0,
            frac1: 0.48,
            r1: 0.92,
            r2: 1.08,
        },
    )?;
    cursor = summit_lo;
    push_hold(&mut out, &mut cursor, summit_hi, 0.0);
    let summit_mid_h = 0.5 * (summit_lo + summit_hi);

    // 9. Fast sweeping mesa descent (+123.00 m -> +22.50 m at Over-Tunnel Crossing).
    //    Hold flat across the mesa overpass shelf (cross_high - 46 m .. overpass_exit = cross_high + 125 m)
    //    so Δy >= 20.5 m everywhere within 120 m horizontally of the crossing!
    let over_flat_lo = s_high - 46.0;
    let descent_grades = push_two_stage_zero_to_zero(
        &mut out,
        TwoStageSpec {
            length: over_flat_lo - cursor,
            delta_y: OVERPASS_TARGET_Y - SUMMIT_TARGET_Y,
            t_in: 60.0,
            t_mid: 55.0,
            t_out: 60.0,
            frac1: 0.52,
            r1: 1.02,
            r2: 0.98,
        },
    )?;
    cursor = over_flat_lo;
    push_hold(&mut out, &mut cursor, s_over_exit, 0.0);

    // 10. Gentle post-overpass descent (+22.50 m -> +1.50 m) to Bridge #3 deck (flat ±28 m).
    let b3_flat_lo = s_b3 - 28.0;
    let b3_flat_hi = s_b3 + 28.0;
    let post_overpass_grade = push_exact_zero_to_zero(
        &mut out,
        b3_flat_lo - cursor,
        B3_TARGET_Y - OVERPASS_TARGET_Y,
        55.0,
        55.0,
    )?;
    cursor = b3_flat_lo;
    push_hold(&mut out, &mut cursor, b3_flat_hi, 0.0);

    // 11. Oasis Promenade Sprint gentle drop (+1.50 m -> 0.00 m) to finish_flat_start.
    let current_y = rise_of(&out);
    let promenade_grade =
        push_exact_zero_to_zero(&mut out, s_fin_flat - cursor, -current_y, 50.0, 50.0)?;
    cursor = s_fin_flat;

    // 12. Finish flat straight (finish_flat_start .. total, 130 m at 0.0%).
    push_hold(&mut out, &mut cursor, total, 0.0);

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - total).abs() > 1e-4 {
        return Err(format!("grade spans sum to {sum:.4}, expected {total:.4}"));
    }
    let net_y = rise_of(&out);
    if net_y.abs() > 1e-6 {
        return Err(format!("net elevation closure error {net_y:.8} m"));
    }

    Ok(GradeSummary {
        spans: out,
        summit_mid_h,
        climb_grades,
        descent_grades,
        post_overpass_grade,
        promenade_grade,
        badlands_grades: (g_b1, g_b2, g_b3, g_b4),
    })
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
    let step = 0.5_f64;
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

fn refine_3d_to_xz(course: &Course, guess_m: f64, target_x: f64, target_z: f64) -> f64 {
    let lap = course.length_m();
    let mut best_s = guess_m.clamp(0.0, lap);
    let mut best_d2 = f64::MAX;
    for step in [1.0, 0.1, 0.01, 0.001] {
        let center = best_s;
        for i in -12..=12 {
            let s = (center + i as f64 * step).clamp(0.0, lap);
            let p = course.position_at(s);
            let dx = f64::from(p[0]) - target_x;
            let dz = f64::from(p[2]) - target_z;
            let d2 = dx * dx + dz * dz;
            if d2 < best_d2 {
                best_d2 = d2;
                best_s = s;
            }
        }
    }
    best_s
}

struct CourseExtras<'a> {
    crossings: &'a [Value],
    galleries: &'a [Value],
    rivers: &'a [Value],
    landmarks: &'a [Value],
    zones: &'a [Value],
    surfaces: &'a [Value],
    named_segments: &'a [Value],
}

fn course_json(
    built: &Built,
    spans: &[Span],
    start_x: f64,
    start_z: f64,
    extras: &CourseExtras<'_>,
) -> Value {
    let mut obj = json!({
        "badge_id": "redrock_caldera",
        "bots": true,
        "catalog": {
            "builtin": true,
            "order": 2,
        },
        "name": "Redrock Caldera",
        "description": "A 9.5 km desert Figure-8 circuit: Arroyo Oasis Town, a natural sandstone arch framing the horizon volcano, red-dirt badlands, a rock tunnel under a mesa overpass, the El Mirador canyon climb, and an oasis promenade sprint.",
        "layout_seed": 4,
        "records_key": "route:redrock_caldera",
        "theme": "desert",
        "mood": "energetic",
        "horizon_bearing_rad": (ARCH_HEADING_DEG.to_radians() * 10000.0).round() / 10000.0,
        "water_table_y": WATER_TABLE_Y,
        "start": {"x": start_x, "z": start_z, "heading_rad": 0.0},
        "segments": built.segments,
        "grade": spans.iter().map(Span::json).collect::<Vec<_>>(),
        "crossings": extras.crossings,
        "galleries": extras.galleries,
    });
    if !extras.surfaces.is_empty() {
        obj["surfaces"] = json!(extras.surfaces);
    }
    if !extras.rivers.is_empty() {
        obj["rivers"] = json!(extras.rivers);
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
    obj
}

fn fit() -> Result<(f64, ClosureLens), String> {
    let mut k = 1.00;
    for _ in 0..30 {
        let lens = solve_figure8_closures(k)?;
        let built = build_full_plan(k, lens);
        let grade_summary = build_grade_spans(&built)?;
        let empty: [Value; 0] = [];
        let extras = CourseExtras {
            crossings: &empty,
            galleries: &empty,
            rivers: &empty,
            landmarks: &empty,
            zones: &empty,
            surfaces: &empty,
            named_segments: &empty,
        };
        let value = course_json(&built, &grade_summary.spans, 0.0, 0.0, &extras);
        let course = Course::from_str(&value.to_string()).map_err(|e| e.to_string())?;
        let length = course.length_m();
        let ascent = f64::from(course.total_ascent_m());
        println!(
            "fit k={k:.6} l1a={:.1} l1b={:.1} l2a={:.1} l2b={:.1} length={length:.2} ascent={ascent:.2}",
            lens.l1a, lens.l1b, lens.l2a, lens.l2b
        );
        if (length - TARGET_LENGTH_M).abs() < 2.0 {
            return Ok((k, lens));
        }
        k *= 1.0 + (TARGET_LENGTH_M - length) / length * 1.1;
        if !k.is_finite() || !(0.60..=1.50).contains(&k) {
            return Err(format!("scale factor k diverged to {k}"));
        }
    }
    Err(format!("fit did not converge to {TARGET_LENGTH_M} m"))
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

fn bridge_slot(course: &Course, start_m: f64, length_m: f64) -> BridgeSlot {
    let mid_m = start_m + length_m * 0.5;
    let pos = course.position_at(mid_m);
    let tan = course.tangent_at(mid_m);
    let tx = f64::from(tan[0]);
    let tz = f64::from(tan[2]);
    let horiz = tx.hypot(tz).max(1e-9);
    BridgeSlot {
        start_m,
        length_m,
        mid_m,
        cx: f64::from(pos[0]),
        cz: f64::from(pos[2]),
        tx: tx / horiz,
        tz: tz / horiz,
        deck_y: f64::from(pos[1]),
    }
}

fn along_lap_gap(a: f64, b: f64, lap: f64) -> f64 {
    let d = (a - b).abs();
    d.min(lap - d)
}

fn min_non_crossing_clearance(course: &Course, tunnel_mid_m: f64, overpass_m: f64) -> f64 {
    let lap = course.length_m();
    let stride = 4.0;
    let n = (lap / stride).floor() as usize;
    let pts: Vec<(f64, f64, f64)> = (0..n)
        .map(|i| {
            let d = i as f64 * stride;
            let p = course.position_at(d);
            (d, f64::from(p[0]), f64::from(p[2]))
        })
        .collect();
    let mut min_sq = f64::MAX;
    for (i, &(da, xa, za)) in pts.iter().enumerate() {
        let a_in_cross = along_lap_gap(da, tunnel_mid_m, lap) <= 60.0
            || along_lap_gap(da, overpass_m, lap) <= 60.0;
        for &(db, xb, zb) in &pts[(i + 1)..] {
            if along_lap_gap(da, db, lap) <= 200.0 {
                continue;
            }
            let b_in_cross = along_lap_gap(db, tunnel_mid_m, lap) <= 60.0
                || along_lap_gap(db, overpass_m, lap) <= 60.0;
            if a_in_cross && b_in_cross {
                continue;
            }
            let dx = xb - xa;
            let dz = zb - za;
            min_sq = min_sq.min(dx * dx + dz * dz);
        }
    }
    min_sq.sqrt()
}

fn ascii_map(course: &Course, tunnel_mid_m: f64) -> String {
    let n = 800;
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
    let rows = 32;
    let mut grid = vec![vec![' '; cols]; rows];
    let to_rc = |x: f64, z: f64| {
        let c = ((x - min_x) / (max_x - min_x).max(1.0) * (cols - 1) as f64).round() as usize;
        let r = ((max_z - z) / (max_z - min_z).max(1.0) * (rows - 1) as f64).round() as usize;
        (r.min(rows - 1), c.min(cols - 1))
    };
    for (i, &(x, z)) in pts.iter().enumerate() {
        let (r, c) = to_rc(x, z);
        if grid[r][c] == ' ' {
            grid[r][c] = if i == 0 { 'S' } else { '#' };
        }
    }
    let cp = course.position_at(tunnel_mid_m);
    let (cr, cc) = to_rc(f64::from(cp[0]), f64::from(cp[2]));
    grid[cr][cc] = 'X';
    let sp = course.position_at(0.0);
    let (sr, sc) = to_rc(f64::from(sp[0]), f64::from(sp[2]));
    grid[sr][sc] = 'S';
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

fn sort_by_start_m(items: &mut [Value]) {
    items.sort_by(|a, b| {
        let sa = a["start_m"].as_f64().unwrap_or(0.0);
        let sb = b["start_m"].as_f64().unwrap_or(0.0);
        sa.total_cmp(&sb)
    });
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (k, lens) = fit()?;
    println!(
        "solved closures at k={k:.6}: l1a={:.2} m, l1b={:.2} m, l2a={:.2} m, l2b={:.2} m",
        lens.l1a, lens.l1b, lens.l2a, lens.l2b
    );

    let built = build_full_plan(k, lens);
    let grade_summary = build_grade_spans(&built)?;

    let empty: [Value; 0] = [];
    let bare_extras = CourseExtras {
        crossings: &empty,
        galleries: &empty,
        rivers: &empty,
        landmarks: &empty,
        zones: &empty,
        surfaces: &empty,
        named_segments: &empty,
    };
    let rough_val = course_json(&built, &grade_summary.spans, 0.0, 0.0, &bare_extras);
    let rough_course = Course::from_str(&rough_val.to_string())?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let origin_x = -0.5 * (min_x + max_x);
    let origin_z = -0.5 * (min_z + max_z);

    let centered_val = course_json(
        &built,
        &grade_summary.spans,
        origin_x,
        origin_z,
        &bare_extras,
    );
    let centered_course = Course::from_str(&centered_val.to_string())?;
    let lap_m = centered_course.length_m();

    let m3d = |name: &str| -> Result<f64, String> {
        Ok(h_to_3d(&grade_summary.spans, lap_m, built.mark_s(name)?))
    };

    let (_, raw_cx, raw_cz, _) = built.mark("cross_low")?;
    let target_cx = raw_cx + origin_x;
    let target_cz = raw_cz + origin_z;

    let tunnel_mid_exact =
        refine_3d_to_xz(&centered_course, m3d("cross_low")?, target_cx, target_cz);
    let overpass_exact =
        refine_3d_to_xz(&centered_course, m3d("cross_high")?, target_cx, target_cz);
    let tunnel_start_m = ((tunnel_mid_exact - ROCK_TUNNEL_LEN_M * 0.5) * 10.0).round() / 10.0;
    let tunnel_mid_m = tunnel_start_m + ROCK_TUNNEL_LEN_M * 0.5;

    let b1_start_m = ((m3d("b1_mid")? - BRIDGE1_LEN_M * 0.5) * 10.0).round() / 10.0;
    let b2_start_m = ((m3d("b2_mid")? - BRIDGE2_LEN_M * 0.5) * 10.0).round() / 10.0;
    let b3_start_m = ((m3d("b3_mid")? - BRIDGE3_LEN_M * 0.5) * 10.0).round() / 10.0;

    let crossings = vec![
        json!({
            "start_m": b1_start_m,
            "length_m": BRIDGE1_LEN_M,
            "drop_m": BRIDGE1_DROP_M,
            "surface": "wooden-boards",
            "style": "stone-arch",
        }),
        json!({
            "start_m": b2_start_m,
            "length_m": BRIDGE2_LEN_M,
            "drop_m": BRIDGE2_DROP_M,
            "surface": "concrete-plates",
            "style": "iron-truss",
        }),
        json!({
            "start_m": b3_start_m,
            "length_m": BRIDGE3_LEN_M,
            "drop_m": BRIDGE3_DROP_M,
            "surface": "wooden-boards",
            "style": "covered-wood",
        }),
    ];

    let galleries = vec![json!({
        "start_m": tunnel_start_m,
        "length_m": ROCK_TUNNEL_LEN_M,
        "kind": "rock-tunnel",
    })];

    let skel_extras = CourseExtras {
        crossings: &crossings,
        galleries: &galleries,
        rivers: &empty,
        landmarks: &empty,
        zones: &empty,
        surfaces: &empty,
        named_segments: &empty,
    };
    let skel_val = course_json(
        &built,
        &grade_summary.spans,
        origin_x,
        origin_z,
        &skel_extras,
    );
    let skel_course = Course::from_str(&skel_val.to_string())?;

    // Rivers must pass under the ridden centreline, not the pre-bake skeleton curve.
    let mut skel_baked = skel_val.clone();
    bake_centerline_into_route(&skel_course, &mut skel_baked)?;
    let ride_course = Course::from_str(&serde_json::to_string(&skel_baked)?)?;

    let b1 = bridge_slot(&ride_course, b1_start_m, BRIDGE1_LEN_M);
    let b2 = bridge_slot(&ride_course, b2_start_m, BRIDGE2_LEN_M);
    let b3 = bridge_slot(&ride_course, b3_start_m, BRIDGE3_LEN_M);
    let summit_m = h_to_3d(&grade_summary.spans, lap_m, grade_summary.summit_mid_h);

    let layout = CourseLayout {
        course: ride_course,
        lap_m,
        water_table_y: WATER_TABLE_Y,
        b1,
        b2,
        b3,
        tunnel_start_m,
        tunnel_len_m: ROCK_TUNNEL_LEN_M,
        tunnel_mid_m,
        overpass_m: overpass_exact,
        summit_m,
        s_town_end: m3d("town_end")?,
        s_badlands_start: m3d("badlands_start")?,
        s_sandstone_arch: m3d("sandstone_arch")?,
        s_badlands_end: m3d("badlands_end")?,
        s_el_mirador_start: m3d("el_mirador_start")?,
        s_switchback_mid: m3d("switchback_mid")?,
        s_el_mirador_end: m3d("el_mirador_end")?,
        s_finish_town_start: m3d("finish_town_start")?,
    };

    let mut contrib = redrock_caldera::collect(&layout);
    sort_by_start_m(&mut contrib.zones);
    sort_by_start_m(&mut contrib.surfaces);

    let final_extras = CourseExtras {
        crossings: &crossings,
        galleries: &galleries,
        rivers: &contrib.rivers,
        landmarks: &contrib.landmarks,
        zones: &contrib.zones,
        surfaces: &contrib.surfaces,
        named_segments: &contrib.named_segments,
    };
    let value = course_json(
        &built,
        &grade_summary.spans,
        origin_x,
        origin_z,
        &final_extras,
    );
    let text = serde_json::to_string_pretty(&value)? + "\n";

    let course = Course::from_str(&text)?;

    // === Figure-8 Skeleton & Quality Verification ===
    assert!(
        (9_400.0..=9_600.0).contains(&course.length_m()),
        "lap length {:.2} m outside 9400..9600 m",
        course.length_m()
    );
    assert_eq!(course.water_table_y(), Some(WATER_TABLE_Y as f32));

    let p_start = course.position_at(0.0);
    let p_end = course.position_at(course.length_m());
    let dx_close = (f64::from(p_end[0]) - f64::from(p_start[0])).abs();
    let dy_close = (f64::from(p_end[1]) - f64::from(p_start[1])).abs();
    let dz_close = (f64::from(p_end[2]) - f64::from(p_start[2])).abs();
    let t_start = course.tangent_at(0.0);
    let t_end = course.tangent_at(course.length_m());
    let h_start = f64::from(t_start[2]).atan2(f64::from(t_start[0]));
    let h_end = f64::from(t_end[2]).atan2(f64::from(t_end[0]));
    let heading_err = angle_diff(h_end, h_start).abs();
    assert!(dx_close < 1e-4, "dx_close={dx_close}");
    assert!(dz_close < 1e-4, "dz_close={dz_close}");
    assert!(dy_close < 1e-4, "dy_close={dy_close}");
    assert!(heading_err < 1e-6, "heading_err={heading_err}");

    let mut min_road_y = f64::MAX;
    let mut max_road_y = f64::MIN;
    let mut min_grade = f64::MAX;
    let mut max_grade = f64::MIN;
    let mut d = 0.0;
    while d < course.length_m() {
        let y = f64::from(course.position_at(d)[1]);
        let g = f64::from(course.grade_pct_at(d));
        min_road_y = min_road_y.min(y);
        max_road_y = max_road_y.max(y);
        min_grade = min_grade.min(g);
        max_grade = max_grade.max(g);
        d += 1.0;
    }
    let p_low = course.position_at(layout.tunnel_mid_m);
    let p_high = course.position_at(layout.overpass_m);
    let cross_horiz_err = (f64::from(p_high[0]) - f64::from(p_low[0]))
        .hypot(f64::from(p_high[2]) - f64::from(p_low[2]));
    let lower_y = f64::from(p_low[1]);
    let upper_y = f64::from(p_high[1]);
    let delta_y = upper_y - lower_y;
    let t_low = course.tangent_at(layout.tunnel_mid_m);
    let t_high = course.tangent_at(layout.overpass_m);
    let dot = (f64::from(t_low[0]) * f64::from(t_high[0])
        + f64::from(t_low[2]) * f64::from(t_high[2]))
    .clamp(-1.0, 1.0);
    let cross_angle_deg = dot.abs().acos().to_degrees();
    let non_cross_clear =
        min_non_crossing_clearance(&course, layout.tunnel_mid_m, layout.overpass_m);

    let report = lint_course(&course);
    println!("{}", ascii_map(&course, layout.tunnel_mid_m));
    println!(
        "Redrock Caldera Figure-8 stats:\n  lap_m: {:.2} m   ascent: {:.2} m   min_y: {:+.2} m   max_y: {:+.2} m   grade: [{:+.2}%, {:+.2}%]   water_table_y: {:+.2} m",
        course.length_m(),
        course.total_ascent_m(),
        min_road_y,
        max_road_y,
        min_grade,
        max_grade,
        WATER_TABLE_Y,
    );
    println!(
        "  closure: dx={dx_close:.2e} m  dz={dz_close:.2e} m  dy={dy_close:.2e} m  heading_err={heading_err:.2e} rad"
    );
    println!(
        "  crossing: tunnel_start={:.1} m (len {:.1} m, mid {:.1} m, y={:+.2} m)  overpass={:.1} m (y={:+.2} m)  dy={:.2} m  horiz_err={:.4} m  angle={:.2} deg",
        layout.tunnel_start_m,
        layout.tunnel_len_m,
        layout.tunnel_mid_m,
        lower_y,
        layout.overpass_m,
        upper_y,
        delta_y,
        cross_horiz_err,
        cross_angle_deg,
    );
    println!(
        "  bridges:  B1(stone-arch)={:.1} m y={:+.2} m | B2(iron-truss)={:.1} m y={:+.2} m | B3(covered-wood)={:.1} m y={:+.2} m",
        layout.b1.start_m,
        layout.b1.deck_y,
        layout.b2.start_m,
        layout.b2.deck_y,
        layout.b3.start_m,
        layout.b3.deck_y,
    );
    let (c1, c2) = grade_summary.climb_grades;
    let (d1, d2) = grade_summary.descent_grades;
    let (gb1, gb2, gb3, gb4) = grade_summary.badlands_grades;
    println!(
        "  grades:   Badlands=({gb1:+.2}%, {gb2:+.2}%, {gb3:+.2}%, {gb4:+.2}%)  ElMirador=({c1:+.2}%, {c2:+.2}%)  Descent=({d1:+.2}%, {d2:+.2}%)  PostOver={:+.2}%  Promenade={:+.2}%",
        grade_summary.post_overpass_grade, grade_summary.promenade_grade,
    );
    println!(
        "  acts:     town_end={:.1} m  arch={:.1} m  badlands_end={:.1} m  mirador={:.1}..{:.1} m  summit={:.1} m  finish_town={:.1} m",
        layout.s_town_end,
        layout.s_sandstone_arch,
        layout.s_badlands_end,
        layout.s_el_mirador_start,
        layout.s_el_mirador_end,
        layout.summit_m,
        layout.s_finish_town_start,
    );
    println!(
        "  clearance: non-crossing (>200 m apart, outside ±60 m of C) = {non_cross_clear:.2} m"
    );
    println!("{}", report.format_summary());

    assert!(
        min_road_y >= MIN_ROAD_ELEV_M,
        "min_road_y={min_road_y:+.3} m < {MIN_ROAD_ELEV_M:+.2} m"
    );
    assert!(
        min_grade >= -6.0,
        "steepest descent {min_grade:.2}% steeper than -6.0%"
    );
    assert!(
        cross_horiz_err <= 0.1,
        "crossing horiz err {cross_horiz_err:.4} m > 0.1 m"
    );
    assert!(
        (80.0..=90.0).contains(&cross_angle_deg),
        "crossing angle {cross_angle_deg:.2} deg outside 80..90 deg"
    );
    assert!(delta_y >= 10.0, "crossing delta_y={delta_y:.2} m < 10.0 m");

    assert!(
        report.metrics.straight_length_cv >= 0.25,
        "straight CV {:.3} < 0.25",
        report.metrics.straight_length_cv
    );
    assert!(
        report.metrics.max_straight_m <= 750.0,
        "max_straight_m {:.1} m > 750 m",
        report.metrics.max_straight_m
    );
    assert!(
        report.metrics.min_radius_m >= 90.0,
        "min_radius_m {:.1} m < 90 m",
        report.metrics.min_radius_m
    );
    assert!(
        report.metrics.minority_turn_fraction >= 0.35,
        "minority_turn_fraction {:.1}% < 35%",
        report.metrics.minority_turn_fraction * 100.0
    );

    let hard_findings: Vec<_> = report
        .findings
        .iter()
        .filter(|f| f.severity == Severity::Error || f.severity == Severity::Warning)
        .collect();
    if !hard_findings.is_empty() {
        return Err(format!("geometry/linter check failed: {hard_findings:?}").into());
    }

    lap_report(&course);

    let mut baked = value;
    bake_centerline_into_route(&course, &mut baked)?;
    let baked_text = route_json_text(&baked)?;
    let dest_dir =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/redrock_caldera");
    fs::create_dir_all(&dest_dir)?;
    let dest = dest_dir.join("route.json");
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, &baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("wrote {}", dest.display());
    Ok(())
}
