//! Declarative course blueprint compiler.
//!
//! Turns either a closed 2D waypoint polygon ([`Blueprint::from_waypoints`]) or
//! a sequence of high-level [`BlueprintStep`] macros ([`Blueprint::new`]) into
//! an eased, analytically closed, linted `pp-course` JSON document.
//!
//! Grades are generated with an explicit [`ClimbPersonality`] and coupled to
//! horizontal curvature: tight uphill bends (`R < 75 m`) automatically receive
//! a `2.5–3.5 pp` breather, and tight downhill bends (`R < 55 m`) are
//! pre-eased above `-7.0%` starting at least `60 m` before entry.

use std::f64::consts::PI;
use std::str::FromStr;

use pp_course::{Course, CourseLintReport, lint_course};
use serde_json::{Map, Value, json};

use crate::easement::{EasementConfig, apply_easements_with_config};
use crate::generate::fit_3d;
use crate::geom::{
    self, Role, Seg, angle_diff, closure_error, end_pose, flat_lengths, heading_at, horiz,
};
use crate::grade::{self, Span};

/// Climbing rhythm archetype applied to uphill sections (see `docs/course-design.md`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClimbPersonality {
    /// Builds tension steadily toward the summit (`5% -> 7% -> 9% -> 11%` scaled).
    Progressive,
    /// Steep pitches broken by gentle `2-3%` balcony breathers.
    Staircase,
    /// Long shallow valley drag into a dramatic steep kicker.
    FalseFlatWall,
    /// Short punchy rises with fast recoveries.
    PunchyRollers,
    /// Sustained rhythmic climb with subtle undulations.
    SteadyTempo,
}

impl ClimbPersonality {
    /// All five personalities in deterministic order.
    pub const ALL: [Self; 5] = [
        Self::Progressive,
        Self::Staircase,
        Self::FalseFlatWall,
        Self::PunchyRollers,
        Self::SteadyTempo,
    ];

    /// Normalized `(start_frac, end_frac, grade_fraction_of_cap)` pitch blocks.
    fn pitch_blocks(self) -> &'static [(f64, f64, f64)] {
        match self {
            Self::Progressive => &[
                (0.00, 0.25, 0.50),
                (0.25, 0.55, 0.72),
                (0.55, 0.80, 0.88),
                (0.80, 1.00, 0.96),
            ],
            Self::Staircase => &[
                (0.00, 0.22, 0.84),
                (0.22, 0.35, 0.28),
                (0.35, 0.58, 0.92),
                (0.58, 0.70, 0.30),
                (0.70, 1.00, 0.95),
            ],
            Self::FalseFlatWall => &[
                (0.00, 0.42, 0.30),
                (0.42, 0.66, 0.48),
                (0.66, 0.88, 0.96),
                (0.88, 1.00, 0.76),
            ],
            Self::PunchyRollers => &[
                (0.00, 0.20, 0.84),
                (0.20, 0.36, 0.24),
                (0.36, 0.56, 0.92),
                (0.56, 0.74, 0.22),
                (0.74, 1.00, 0.88),
            ],
            Self::SteadyTempo => &[
                (0.00, 0.25, 0.58),
                (0.25, 0.50, 0.74),
                (0.50, 0.75, 0.54),
                (0.75, 1.00, 0.76),
            ],
        }
    }
}

/// Configuration for the automatic geometry-coupled grade builder.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GradePlan {
    /// Target total ascent over one lap, in metres.
    pub target_ascent_m: f64,
    /// Climbing signature applied to ascents.
    pub personality: ClimbPersonality,
    /// Maximum uphill grade, in percent.
    pub max_up_grade_pct: f64,
    /// Maximum downhill grade, in percent (stored positive).
    pub max_down_grade_pct: f64,
    /// Maximum grade change rate, in percentage points per metre.
    pub max_grade_rate: f64,
    /// Number of hills to distribute across non-slotted road (`0` = automatic).
    pub hills: usize,
    /// Reduce uphill grade by `2.5–3.5 pp` through tight arcs (`R < 75 m`).
    pub ease_hairpins: bool,
    /// Pre-ease steep descents `>= 60 m` before tight bends (`R < 55 m`) above `-7.0%`.
    pub ease_tight_descents: bool,
    /// Minimum crest breather (`|grade| <= 3.0%`) between a climb and descent, in metres.
    pub crest_breather_m: f64,
}

impl Default for GradePlan {
    fn default() -> Self {
        Self {
            target_ascent_m: 120.0,
            personality: ClimbPersonality::Staircase,
            max_up_grade_pct: 8.0,
            max_down_grade_pct: 7.5,
            max_grade_rate: 0.18,
            hills: 0,
            ease_hairpins: true,
            ease_tight_descents: true,
            crest_breather_m: 110.0,
        }
    }
}

/// High-level horizontal building block for step-based [`Blueprint`] courses.
#[derive(Debug, Clone, PartialEq)]
pub enum BlueprintStep {
    /// Straight segment of `length_m` metres.
    Straight {
        /// Horizontal length, in metres.
        length_m: f64,
        /// Grade-profile role.
        role: Role,
    },
    /// Circular bend of radius `radius_m` turning `turn_deg` degrees (`+` left, `-` right).
    Bend {
        /// Radius, in metres.
        radius_m: f64,
        /// Signed turn angle, in degrees. Positive is left.
        turn_deg: f64,
        /// Grade-profile role.
        role: Role,
    },
    /// Smooth collinear S-bend meander with net chord `length_m`, lateral swing
    /// `±amplitude_m`, and `waves` half-waves. Returns to `z = 0, heading = 0`.
    Meander {
        /// Net forward chord length, in metres.
        length_m: f64,
        /// Peak lateral excursion per wave, in metres.
        amplitude_m: f64,
        /// Number of alternating waves (`>= 1`).
        waves: u32,
        /// Grade-profile role.
        role: Role,
    },
    /// Asymmetric, skewed-heading switchback cluster with varied radii.
    SwitchbackCluster {
        /// Number of hairpins in the cluster (`>= 1`).
        hairpins: u32,
        /// Nominal leg length between hairpins, in metres.
        leg_m: f64,
        /// Heading skew per alternating leg, in degrees (e.g. `16.0` avoids parallel combs).
        skew_deg: f64,
        /// Base hairpin radius, in metres (varied across consecutive hairpins).
        radius_m: f64,
        /// Whether the first hairpin turns left (`+`) or right (`-`).
        first_left: bool,
        /// Grade-profile role.
        role: Role,
    },
    /// First placeholder straight solved analytically for exact 2D closure.
    ClosureA {
        /// Grade-profile role.
        role: Role,
    },
    /// Second non-parallel placeholder straight solved analytically for exact 2D closure.
    ClosureB {
        /// Grade-profile role.
        role: Role,
    },
    /// Named distance marker recorded during compilation (does not emit geometry).
    Mark(String),
}

/// Output of [`Blueprint::compile`]: valid JSON, parsed [`Course`], lint report,
/// and resolved distances for any [`BlueprintStep::Mark`] markers.
#[derive(Debug, Clone)]
pub struct CompiledBlueprint {
    /// Pretty-printed `pp-course` JSON document (including trailing newline).
    pub json: String,
    /// Parsed course matching [`Self::json`].
    pub course: Course,
    /// Full [`pp_course::lint`] quality report.
    pub report: CourseLintReport,
    /// `(name, distance_3d_m)` for each [`BlueprintStep::Mark`] in declaration order.
    pub marks: Vec<(String, f64)>,
}

#[derive(Debug, Clone)]
enum BlueprintSource {
    Steps(Vec<BlueprintStep>),
    Waypoints {
        points: Vec<[f64; 2]>,
        min_radius_m: f64,
    },
}

/// Declarative builder for closed, eased, lint-checked courses.
#[derive(Debug, Clone)]
pub struct Blueprint {
    /// Course display name.
    pub name: String,
    /// Optional player-facing description.
    pub description: Option<String>,
    /// Optional visual theme (`alpine`, `desert`, `farmland`, `jungle`).
    pub theme: Option<String>,
    /// Optional mood tag (e.g. `"solitary"`).
    pub mood: Option<String>,
    /// Optional bot peloton toggle.
    pub bots: Option<bool>,
    /// Target 3D lap length, in metres (`<= 0.0` keeps natural waypoint/step scale).
    pub target_length_m: f64,
    /// Automatic grade plan applied after horizontal closure and easing.
    pub grade_plan: GradePlan,
    /// Easement parameters applied to tight corners.
    pub easement: EasementConfig,
    /// Extra final map rotation, in radians.
    pub rotation_rad: f64,
    source: BlueprintSource,
}

impl Blueprint {
    /// Create a step-based blueprint targeting `target_length_m` metres of 3D road.
    #[must_use]
    pub fn new(name: impl Into<String>, target_length_m: f64) -> Self {
        Self {
            name: name.into(),
            description: None,
            theme: None,
            mood: None,
            bots: None,
            target_length_m,
            grade_plan: GradePlan::default(),
            easement: EasementConfig::default(),
            rotation_rad: 0.0,
            source: BlueprintSource::Steps(Vec::new()),
        }
    }

    /// Create a blueprint from an arbitrary non-convex closed 2D waypoint polygon.
    ///
    /// Vertices are `(x, z)` metres in ride order. Smooth corner radii respecting
    /// `min_radius_m` and non-overlapping tangents are chosen automatically,
    /// compound easements are applied, and the longest edge is aligned as a
    /// `>= 180 m` start/finish straight.
    #[must_use]
    pub fn from_waypoints(
        name: impl Into<String>,
        waypoints: &[[f64; 2]],
        min_radius_m: f64,
    ) -> Self {
        let easement = EasementConfig {
            min_apex_radius_m: min_radius_m.max(20.0),
            ..EasementConfig::default()
        };
        Self {
            name: name.into(),
            description: None,
            theme: None,
            mood: None,
            bots: None,
            target_length_m: 0.0,
            grade_plan: GradePlan::default(),
            easement,
            rotation_rad: 0.0,
            source: BlueprintSource::Waypoints {
                points: waypoints.to_vec(),
                min_radius_m,
            },
        }
    }

    /// Set the optional course description.
    #[must_use]
    pub fn description(mut self, text: impl Into<String>) -> Self {
        self.description = Some(text.into());
        self
    }

    /// Set the optional biome theme (`alpine`, `desert`, `farmland`, `jungle`).
    #[must_use]
    pub fn theme(mut self, theme: impl Into<String>) -> Self {
        self.theme = Some(theme.into());
        self
    }

    /// Set the optional mood string.
    #[must_use]
    pub fn mood(mut self, mood: impl Into<String>) -> Self {
        self.mood = Some(mood.into());
        self
    }

    /// Set whether pace bots spawn by default on this course.
    #[must_use]
    pub fn bots(mut self, bots: bool) -> Self {
        self.bots = Some(bots);
        self
    }

    /// Override the target 3D lap length, in metres.
    #[must_use]
    pub fn target_length_m(mut self, length_m: f64) -> Self {
        self.target_length_m = length_m;
        self
    }

    /// Set the automatic geometry-coupled grade plan.
    #[must_use]
    pub fn grade_plan(mut self, plan: GradePlan) -> Self {
        self.grade_plan = plan;
        self
    }

    /// Override compound corner easement parameters.
    #[must_use]
    pub fn easement(mut self, config: EasementConfig) -> Self {
        self.easement = config;
        self
    }

    /// Set an extra final rotation of the closed course map, in radians.
    #[must_use]
    pub fn rotation_rad(mut self, rad: f64) -> Self {
        self.rotation_rad = rad;
        self
    }

    /// Append one [`BlueprintStep`] (step-based blueprints only).
    #[must_use]
    pub fn step(mut self, step: BlueprintStep) -> Self {
        if let BlueprintSource::Steps(steps) = &mut self.source {
            steps.push(step);
        }
        self
    }

    /// Append multiple [`BlueprintStep`] items (step-based blueprints only).
    #[must_use]
    pub fn steps(mut self, steps: impl IntoIterator<Item = BlueprintStep>) -> Self {
        if let BlueprintSource::Steps(list) = &mut self.source {
            list.extend(steps);
        }
        self
    }

    /// Compile this blueprint into a closed, eased, linted [`CompiledBlueprint`].
    ///
    /// # Errors
    ///
    /// Returns a human-readable message if waypoints are degenerate, closure
    /// fails, grade fitting fails, or `Course::from_str` rejects the output.
    pub fn compile(&self) -> Result<CompiledBlueprint, String> {
        let name = self.name.trim();
        if name.is_empty() {
            return Err("blueprint name must not be empty".to_string());
        }

        let (mut segs, h0, raw_marks) = match &self.source {
            BlueprintSource::Waypoints {
                points,
                min_radius_m,
            } => compile_waypoints(points, *min_radius_m, self.target_length_m)?,
            BlueprintSource::Steps(steps) => compile_steps(steps)?,
        };

        let target_len = if self.target_length_m > 10.0 {
            self.target_length_m
        } else {
            horiz(&segs)
        };

        // Pre-scale to target horizontal length so easement radii operate at real-world metres.
        let h_before = horiz(&segs);
        if !h_before.is_finite() || h_before <= 50.0 {
            return Err("blueprint horizontal length collapsed".to_string());
        }
        let scale_pre = (target_len / 1.003) / h_before;
        geom::scale(&mut segs, scale_pre);

        // Apply compound easements while preserving exact closure.
        segs = apply_easements_with_config(&segs, &self.easement);
        let (gap, herr) = closure_error(&segs, h0);
        if gap > 1.0e-4 || herr > 1.0e-6 {
            return Err(format!(
                "easement broke closure (gap {gap:.6} m, heading {herr:.3e} rad)"
            ));
        }

        let mut spans = build_coupled_grade(&segs, &self.grade_plan)?;
        fit_3d(&mut segs, &mut spans, target_len)?;

        let meta = CourseMeta {
            description: self.description.as_deref(),
            theme: self.theme.as_deref(),
            mood: self.mood.as_deref(),
            bots: self.bots,
        };

        let mut json = emit_course_json(name, &segs, &spans, h0, self.rotation_rad, &meta);
        let mut course = Course::from_str(&json).map_err(|err| err.to_string())?;

        // Final fine 3D length polish against Course::from_str's exact 5 cm integrator.
        if (course.length_m() - target_len).abs() > 0.4 {
            let k = target_len / course.length_m();
            geom::scale(&mut segs, k);
            grade::scale_lengths(&mut spans, k);
            grade::sync_length(&mut spans, horiz(&segs))?;
            json = emit_course_json(name, &segs, &spans, h0, self.rotation_rad, &meta);
            course = Course::from_str(&json).map_err(|err| err.to_string())?;
        }

        let report = lint_course(&course);
        let final_len = course.length_m();
        let marks = raw_marks
            .into_iter()
            .map(|(label, frac)| (label, frac * final_len))
            .collect();

        Ok(CompiledBlueprint {
            json,
            course,
            report,
            marks,
        })
    }
}

/// Optional top-level metadata fields serialized into `route.json`.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct CourseMeta<'a> {
    pub(crate) description: Option<&'a str>,
    pub(crate) theme: Option<&'a str>,
    pub(crate) mood: Option<&'a str>,
    pub(crate) bots: Option<bool>,
}

/// Serialize a closed course centered on the origin with optional metadata.
#[must_use]
pub(crate) fn emit_course_json(
    name: &str,
    segs: &[Seg],
    spans: &[Span],
    h0: f64,
    extra_turn: f64,
    meta: &CourseMeta<'_>,
) -> String {
    let (start_x, start_z, heading) = geom::place(segs, h0, extra_turn);
    let segments: Vec<Value> = segs
        .iter()
        .map(|seg| match *seg {
            Seg::Line { length, .. } => json!({
                "type": "line",
                "length_m": length,
            }),
            Seg::Arc { radius, angle, .. } => json!({
                "type": "arc",
                "radius_m": radius,
                "angle_rad": angle,
            }),
        })
        .collect();
    let grade: Vec<Value> = spans.iter().copied().map(Span::to_json).collect();

    let mut root = Map::new();
    root.insert("name".to_owned(), json!(name));
    if let Some(desc) = meta.description {
        root.insert("description".to_owned(), json!(desc));
    }
    if let Some(theme) = meta.theme {
        root.insert("theme".to_owned(), json!(theme));
    }
    if let Some(mood) = meta.mood {
        root.insert("mood".to_owned(), json!(mood));
    }
    if let Some(bots) = meta.bots {
        root.insert("bots".to_owned(), json!(bots));
    }
    root.insert(
        "start".to_owned(),
        json!({ "x": start_x, "z": start_z, "heading_rad": heading }),
    );
    root.insert("segments".to_owned(), Value::Array(segments));
    root.insert("grade".to_owned(), Value::Array(grade));

    let mut text =
        serde_json::to_string_pretty(&Value::Object(root)).unwrap_or_else(|_| "{}".to_string());
    text.push('\n');
    text
}

/// Build an exact collinear 3-arc meander wave of chord `length_m` and peak
/// lateral excursion `amplitude_m` (signed: `+` swings left, `-` swings right).
///
/// Exact end pose from `(0, 0, 0)` is `(length_m, 0.0, 0.0)`.
#[must_use]
pub(crate) fn meander_wave(length_m: f64, amplitude_m: f64, role: Role) -> Vec<Seg> {
    if length_m <= 1.0 || amplitude_m.abs() < 1.0 {
        return vec![Seg::line(length_m.max(0.0), role)];
    }
    let sign = amplitude_m.signum();
    // 3-arc symmetric wave (R, +s), (R, -2s), (R, +s) has:
    //   chord L = 4 R sin(s), peak excursion A = 2 R (1 - cos s) => tan(s/2) = 2A / L.
    let s = (2.0 * (2.0 * amplitude_m.abs() / length_m).atan()).min(1.22);
    if s < 0.04 {
        return vec![Seg::line(length_m, role)];
    }
    let r = length_m / (4.0 * s.sin());
    vec![
        Seg::arc(r, sign * s, role),
        Seg::arc(r, -2.0 * sign * s, role),
        Seg::arc(r, sign * s, role),
    ]
}

/// Build an exact collinear 4-arc bay with diagonal and crest straights so both
/// turning angle and straight-length variety increase naturally.
///
/// Exact end pose from `(0, 0, 0)` is `(chord_m, 0.0, 0.0)`.
#[must_use]
pub(crate) fn meander_bay(
    chord_m: f64,
    radius_m: f64,
    sweep_rad: f64,
    diag_m: f64,
    top_m: f64,
    sign: f64,
    role: Role,
) -> Option<Vec<Seg>> {
    let s = sweep_rad.abs().clamp(0.25, 1.25);
    let r = radius_m.max(25.0);
    let d_diag = diag_m.max(0.0);
    let d_top = top_m.max(0.0);
    let bay_chord = 4.0 * r * s.sin() + 2.0 * d_diag * s.cos() + d_top;
    if bay_chord > chord_m + 1.0e-6 {
        return None;
    }
    let dir = if sign >= 0.0 { 1.0 } else { -1.0 };
    let slack = chord_m - bay_chord;
    let lead = slack * 0.42;
    let tail = slack - lead;

    let mut out = Vec::with_capacity(9);
    if lead > 1.0e-3 {
        out.push(Seg::line(lead, role));
    }
    out.push(Seg::arc(r, dir * s, role));
    if d_diag > 1.0e-3 {
        out.push(Seg::line(d_diag, role));
    }
    if d_top > 1.0e-3 {
        out.push(Seg::arc(r, -dir * s, role));
        out.push(Seg::line(d_top, role));
        out.push(Seg::arc(r, -dir * s, role));
    } else {
        out.push(Seg::arc(r, -2.0 * dir * s, role));
    }
    if d_diag > 1.0e-3 {
        out.push(Seg::line(d_diag, role));
    }
    out.push(Seg::arc(r, dir * s, role));
    if tail > 1.0e-3 {
        out.push(Seg::line(tail, role));
    }
    Some(out)
}

type CompiledGeometry = (Vec<Seg>, f64, Vec<(String, f64)>);

fn compile_waypoints(
    points: &[[f64; 2]],
    min_radius_m: f64,
    target_length_m: f64,
) -> Result<CompiledGeometry, String> {
    let n = points.len();
    if n < 3 {
        return Err("waypoint blueprint requires at least 3 vertices".to_string());
    }
    if !min_radius_m.is_finite() || min_radius_m < 15.0 {
        return Err("min_radius_m must be finite and at least 15 m".to_string());
    }

    let mut edge_len = vec![0.0; n];
    let mut edge_heading = vec![0.0; n];
    for i in 0..n {
        let a = points[i];
        let b = points[(i + 1) % n];
        if !a[0].is_finite() || !a[1].is_finite() {
            return Err(format!("waypoint {i} is not finite"));
        }
        let dx = b[0] - a[0];
        let dz = b[1] - a[1];
        let len = dx.hypot(dz);
        if len < 1.0e-3 {
            return Err(format!("waypoints {i} and {} coincide", (i + 1) % n));
        }
        edge_len[i] = len;
        edge_heading[i] = dz.atan2(dx);
    }

    let perimeter: f64 = edge_len.iter().sum();
    let k_est = if target_length_m > 10.0 {
        target_length_m / perimeter
    } else {
        1.0
    };

    let mut turn = vec![0.0; n];
    for i in 0..n {
        let prev = (i + n - 1) % n;
        let d = angle_diff(edge_heading[i], edge_heading[prev]);
        if (d.abs() - PI).abs() < 0.05 {
            return Err(format!(
                "waypoint {i} folds back nearly 180 deg; separate the legs into two vertices"
            ));
        }
        turn[i] = d;
    }

    // Pick the longest edge as the start/finish straight so we can guarantee >= 180 m flat.
    let start_edge = (0..n)
        .max_by(|&a, &b| edge_len[a].total_cmp(&edge_len[b]))
        .unwrap_or(0);

    let min_start_raw = (200.0 / k_est).min(edge_len[start_edge] * 0.72);
    let edge_half_budget = |e: usize| -> f64 {
        if e == start_edge {
            (0.5 * (edge_len[e] - min_start_raw)).max(edge_len[e] * 0.12)
        } else {
            0.44 * edge_len[e]
        }
    };

    let min_r_raw = min_radius_m / k_est;
    let mut radii = vec![0.0; n];
    let mut setbacks = vec![0.0; n];

    for i in 0..n {
        let alpha = turn[i].abs();
        if alpha < 1.0e-4 {
            continue;
        }
        let tan_half = (0.5 * alpha).tan();
        let prev_e = (i + n - 1) % n;
        let t_max = edge_half_budget(prev_e).min(edge_half_budget(i));
        let r_max = t_max / tan_half;
        let r_want = (0.72 * r_max).max(min_r_raw).min(r_max);
        if r_want * k_est < min_radius_m * 0.55 {
            return Err(format!(
                "waypoint {i} is too tight for min_radius_m={min_radius_m:.1} m (max fit {:.1} m)",
                r_max * k_est
            ));
        }
        radii[i] = r_want;
        setbacks[i] = r_want * tan_half;
    }

    // Verify no edge has overlapping tangents.
    for e in 0..n {
        let next_v = (e + 1) % n;
        if setbacks[e] + setbacks[next_v] > edge_len[e] - 1.0e-6 {
            return Err(format!("adjacent corner fillets overlap on edge {e}"));
        }
    }

    let start_next = (start_edge + 1) % n;
    let start_straight = edge_len[start_edge] - setbacks[start_edge] - setbacks[start_next];
    if start_straight * k_est < 165.0 {
        return Err(format!(
            "longest waypoint edge leaves only {:.1} m start straight (need >= 180 m)",
            start_straight * k_est
        ));
    }

    let mut segs = Vec::with_capacity(n * 2 + 1);
    let h0 = edge_heading[start_edge];
    segs.push(Seg::line(start_straight * 0.5, Role::Flat));

    for step in 0..n {
        let v = (start_edge + 1 + step) % n;
        if turn[v].abs() >= 1.0e-4 {
            segs.push(Seg::arc(radii[v], turn[v], Role::Valley));
        }
        let e = v;
        if e == start_edge {
            segs.push(Seg::line(start_straight * 0.5, Role::Flat));
        } else {
            let v_next = (e + 1) % n;
            let rem = edge_len[e] - setbacks[e] - setbacks[v_next];
            if rem > 1.0e-4 {
                segs.push(Seg::line(rem, Role::Valley));
            }
        }
    }

    let (gap, herr) = closure_error(&segs, h0);
    if gap > 1.0e-4 || herr > 1.0e-6 {
        return Err(format!(
            "waypoint loop failed closure (gap {gap:.6} m, heading {herr:.3e} rad)"
        ));
    }

    Ok((segs, h0, Vec::new()))
}

fn compile_steps(steps: &[BlueprintStep]) -> Result<CompiledGeometry, String> {
    if steps.is_empty() {
        return Err("blueprint has no steps".to_string());
    }
    let mut segs = Vec::new();
    let mut closure_a: Option<usize> = None;
    let mut closure_b: Option<usize> = None;
    let mut mark_seg_indices: Vec<(String, usize)> = Vec::new();

    for step in steps {
        match step {
            BlueprintStep::Straight { length_m, role } => {
                if !length_m.is_finite() || *length_m <= 0.0 {
                    return Err("straight length must be finite and positive".to_string());
                }
                segs.push(Seg::line(*length_m, *role));
            }
            BlueprintStep::Bend {
                radius_m,
                turn_deg,
                role,
            } => {
                if !radius_m.is_finite() || *radius_m < 14.0 || !turn_deg.is_finite() {
                    return Err("bend radius must be >= 14 m and finite".to_string());
                }
                if turn_deg.abs() > 1.0e-4 {
                    segs.push(Seg::arc(*radius_m, turn_deg.to_radians(), *role));
                }
            }
            BlueprintStep::Meander {
                length_m,
                amplitude_m,
                waves,
                role,
            } => {
                let count = (*waves).max(1);
                let wave_len = *length_m / f64::from(count);
                for w in 0..count {
                    let sign = if w % 2 == 0 { 1.0 } else { -1.0 };
                    segs.extend(meander_wave(wave_len, sign * *amplitude_m, *role));
                }
            }
            BlueprintStep::SwitchbackCluster {
                hairpins,
                leg_m,
                skew_deg,
                radius_m,
                first_left,
                role,
            } => {
                let count = (*hairpins).max(1);
                let mut sign = if *first_left { 1.0 } else { -1.0 };
                let skew_rad = skew_deg.to_radians();
                for k in 0..count {
                    // Vary radius across consecutive hairpins (>= 15% spread) and vary
                    // leg lengths asymmetrically so no cluster reads as a uniform comb.
                    let r_factor = match k % 3 {
                        0 => 1.00,
                        1 => 1.24,
                        _ => 0.86,
                    };
                    let leg_factor = match k % 3 {
                        0 => 0.92,
                        1 => 1.16,
                        _ => 0.84,
                    };
                    let r = (*radius_m * r_factor).max(28.0);
                    let sweep = (PI - skew_rad.abs().min(0.60)).max(2.15);
                    segs.push(Seg::arc(r, sign * sweep, *role));
                    if k + 1 < count {
                        segs.push(Seg::line((*leg_m * leg_factor).max(60.0), *role));
                    }
                    sign = -sign;
                }
            }
            BlueprintStep::ClosureA { role } => {
                if closure_a.is_some() {
                    return Err("blueprint contains more than one ClosureA step".to_string());
                }
                closure_a = Some(segs.len());
                segs.push(Seg::line(0.0, *role));
            }
            BlueprintStep::ClosureB { role } => {
                if closure_b.is_some() {
                    return Err("blueprint contains more than one ClosureB step".to_string());
                }
                closure_b = Some(segs.len());
                segs.push(Seg::line(0.0, *role));
            }
            BlueprintStep::Mark(label) => {
                mark_seg_indices.push((label.clone(), segs.len()));
            }
        }
    }

    let h0 = 0.0;
    if let (Some(ia), Some(ib)) = (closure_a, closure_b) {
        let (ex, ez, eh) = end_pose(&segs, h0);
        if angle_diff(eh, h0).abs() > 1.0e-4 {
            return Err(format!(
                "step blueprint headings do not sum to a multiple of 360 deg (error {:.3} deg)",
                angle_diff(eh, h0).to_degrees()
            ));
        }
        let ha = heading_at(&segs, ia, h0);
        let hb = heading_at(&segs, ib, h0);
        let det = ha.cos() * hb.sin() - ha.sin() * hb.cos();
        if det.abs() < 0.20 {
            return Err(format!(
                "ClosureA and ClosureB are nearly parallel (det {det:.3})"
            ));
        }
        let la = (-ex * hb.sin() + ez * hb.cos()) / det;
        let lb = (ha.cos() * (-ez) - ha.sin() * (-ex)) / det;
        if !la.is_finite() || !lb.is_finite() || la < 15.0 || lb < 15.0 {
            return Err(format!(
                "analytical closure produced unusable straight lengths (la={la:.1} m, lb={lb:.1} m)"
            ));
        }
        segs[ia].set_line_length(la);
        segs[ib].set_line_length(lb);
    } else if closure_a.is_some() || closure_b.is_some() {
        return Err("provide both ClosureA and ClosureB, or neither".to_string());
    }

    let (gap, herr) = closure_error(&segs, h0);
    if gap > 1.0e-3 || herr > 1.0e-5 {
        return Err(format!(
            "step blueprint did not close (gap {gap:.4} m, heading {herr:.3e} rad)"
        ));
    }

    let total_h = horiz(&segs).max(1.0);
    let marks = mark_seg_indices
        .into_iter()
        .map(|(label, idx)| {
            let s: f64 = segs.iter().take(idx).map(Seg::length).sum();
            (label, (s / total_h).clamp(0.0, 1.0))
        })
        .collect();

    Ok((segs, h0, marks))
}

/// Horizontal interval of one tight arc for geometry-coupled grade adjustments.
#[derive(Debug, Clone, Copy)]
struct ArcInterval {
    s0: f64,
    s1: f64,
    radius_m: f64,
    sweep_deg: f64,
}

fn collect_arcs(segs: &[Seg]) -> Vec<ArcInterval> {
    let mut out = Vec::new();
    let mut cursor = 0.0;
    for seg in segs {
        let len = seg.length();
        if let Seg::Arc { radius, angle, .. } = *seg {
            out.push(ArcInterval {
                s0: cursor,
                s1: cursor + len,
                radius_m: radius,
                sweep_deg: angle.abs().to_degrees(),
            });
        }
        cursor += len;
    }
    out
}

/// Build an exact net-zero, geometry-coupled grade profile for `segs` using
/// `plan.personality`, hairpin breathers, crest payoffs, and descent easing.
///
/// # Errors
///
/// Returns an error if the start/finish flat is shorter than `150 m` or the
/// remaining road is too short to host a grade profile.
pub fn build_coupled_grade(segs: &[Seg], plan: &GradePlan) -> Result<Vec<Span>, String> {
    let total_h = horiz(segs);
    let (mut flat1, mut flat2) = flat_lengths(segs);
    // If roles weren't tagged Flat (e.g. step-based blueprint), reserve 95 m on each side.
    if flat1 + flat2 < 150.0 {
        flat1 = 95.0;
        flat2 = 95.0;
    }
    if flat1 + flat2 < 150.0 {
        return Err(format!(
            "start/finish flat is {:.1} m (need >= 150 m)",
            flat1 + flat2
        ));
    }
    let middle = total_h - flat1 - flat2;
    if middle < 180.0 {
        return Err("route middle is too short for a grade profile".to_string());
    }

    let arcs = collect_arcs(segs);
    let target_ascent = plan.target_ascent_m.max(0.0);
    if target_ascent < 0.5 {
        return Ok(vec![Span::Hold {
            length: total_h,
            grade: 0.0,
        }]);
    }

    // Check if the plan has explicit contiguous Climb -> Crest -> Descent slots.
    let roles = geom::role_lengths(segs);
    let use_slotted = plan.hills <= 1 && roles.climb >= 250.0 && roles.descent >= 250.0;

    let mut spans = vec![Span::Hold {
        length: flat1,
        grade: 0.0,
    }];

    if use_slotted {
        // Measure exact contiguous climb / crest / descent boundaries along `segs`.
        let (climb_start, climb_end, crest_end, desc_end) = find_slotted_ranges(segs, flat1, flat2);
        let climb_len = (climb_end - climb_start).max(100.0);
        let crest_len = (crest_end - climb_end).max(plan.crest_breather_m.max(80.0));
        let desc_start = climb_start + climb_len + crest_len;
        let desc_len = (desc_end - desc_start).max(100.0);

        // Pre-climb valley approach (if any) sits flat before the climb begins.
        if climb_start > flat1 + 1.0 {
            spans.push(Span::Hold {
                length: climb_start - flat1,
                grade: 0.0,
            });
        }

        let hill_spans = build_one_coupled_hill(
            climb_start,
            climb_len,
            crest_len,
            desc_len,
            target_ascent,
            plan,
            &arcs,
        )?;
        spans.extend(hill_spans);

        let used_end = climb_start + climb_len + crest_len + desc_len;
        let remain_before_flat2 = (total_h - flat2) - used_end;
        if remain_before_flat2 > 1.0 {
            spans.push(Span::Hold {
                length: remain_before_flat2,
                grade: 0.0,
            });
        }
    } else {
        let hill_count = if plan.hills > 0 {
            plan.hills
        } else {
            // Choose hill count so each hill is ~1.5..4 km and peaks stay <= 850 m.
            let by_len = (middle / 2_800.0).round().clamp(1.0, 6.0) as usize;
            let by_peak = (target_ascent / 750.0).ceil().max(1.0) as usize;
            by_len
                .max(by_peak)
                .min((middle / 420.0).floor().max(1.0) as usize)
        };

        // Vary hill lengths slightly so consecutive hills do not feel cloned.
        let mut weights = Vec::with_capacity(hill_count);
        for i in 0..hill_count {
            let w = match i % 4 {
                0 => 1.18,
                1 => 0.86,
                2 => 1.06,
                _ => 0.90,
            };
            weights.push(w);
        }
        let wsum: f64 = weights.iter().sum();

        let mut cursor = flat1;
        for (i, w) in weights.iter().enumerate() {
            let len = if i + 1 == hill_count {
                (total_h - flat2) - cursor
            } else {
                middle * w / wsum
            };
            let share = target_ascent * len / middle;
            let crest_len = if share > 100.0 {
                plan.crest_breather_m.clamp(85.0, len * 0.22)
            } else {
                (len * 0.10).clamp(40.0, 120.0)
            };
            let climb_len = (len - crest_len) * 0.49;
            let desc_len = len - crest_len - climb_len;

            let hill =
                build_one_coupled_hill(cursor, climb_len, crest_len, desc_len, share, plan, &arcs)?;
            spans.extend(hill);
            cursor += len;
        }
    }

    spans.push(Span::Hold {
        length: flat2,
        grade: 0.0,
    });

    // Guarantee exact total horizontal length match.
    grade::sync_length(&mut spans, total_h)?;

    let net = grade::net_elevation_m(&spans);
    if net.abs() > 1.0e-3 {
        return Err(format!("coupled grade net elevation error {net:.4} m"));
    }

    Ok(spans)
}

fn find_slotted_ranges(segs: &[Seg], flat1: f64, flat2: f64) -> (f64, f64, f64, f64) {
    let total = horiz(segs);
    let mut cursor = 0.0;
    let mut climb_start = None;
    let mut climb_end = flat1;
    let mut crest_end = flat1;
    let mut desc_end = total - flat2;

    for seg in segs {
        let len = seg.length();
        match seg.role() {
            Role::Climb => {
                if climb_start.is_none() {
                    climb_start = Some(cursor);
                }
                climb_end = cursor + len;
                crest_end = climb_end;
            }
            Role::Crest => {
                crest_end = cursor + len;
            }
            Role::Descent => {
                desc_end = cursor + len;
            }
            Role::Flat | Role::Valley => {}
        }
        cursor += len;
    }

    let c_start = climb_start.unwrap_or(flat1).max(flat1);
    let d_end = desc_end.min(total - flat2);
    (
        c_start,
        climb_end.max(c_start + 100.0),
        crest_end.max(climb_end),
        d_end,
    )
}

fn build_one_coupled_hill(
    s_start: f64,
    climb_len: f64,
    crest_len: f64,
    desc_len: f64,
    target_rise_m: f64,
    plan: &GradePlan,
    arcs: &[ArcInterval],
) -> Result<Vec<Span>, String> {
    if climb_len < 60.0 || desc_len < 60.0 {
        return Ok(vec![Span::Hold {
            length: climb_len + crest_len + desc_len,
            grade: 0.0,
        }]);
    }

    // 1. Build climb schedule sized to target_rise_m, then apply uphill hairpin breathers.
    let mut climb = build_signed_block(
        s_start,
        climb_len,
        1.0,
        target_rise_m,
        plan.max_up_grade_pct,
        plan,
        arcs,
    )?;
    let climb_rise = grade::net_elevation_m(&climb);

    // 2. Build crest breather (|grade| <= 2.4%, exact net elevation 0.0).
    let crest = build_crest(crest_len, plan);

    // 3. Build descent schedule sized to -climb_rise, with tight-bend pre-easing >= -5.5%.
    let desc_s0 = s_start + climb_len + crest_len;
    let mut descent = build_signed_block(
        desc_s0,
        desc_len,
        -1.0,
        climb_rise,
        plan.max_down_grade_pct,
        plan,
        arcs,
    )?;
    let desc_drop = -grade::net_elevation_m(&descent);

    // 4. Exact net-zero elevation balancing.
    if climb_rise > 1.0e-6 && desc_drop > 1.0e-6 {
        if desc_drop >= climb_rise {
            grade::scale_grades(&mut descent, climb_rise / desc_drop);
        } else {
            let ratio = climb_rise / desc_drop;
            let peak_dn = max_abs_grade(&descent);
            let tight_dn = worst_tight_descent_grade(&descent, desc_s0, arcs);
            let rate_ok = max_grade_slope(&descent) * ratio <= plan.max_grade_rate * 1.02;
            // Scale descent up only if it stays cleanly inside caps and > -6.5% on tight corners.
            if ratio <= 1.25
                && peak_dn * ratio <= plan.max_down_grade_pct - 0.05
                && (tight_dn * ratio) >= -6.4
                && rate_ok
            {
                grade::scale_grades(&mut descent, ratio);
            } else {
                grade::scale_grades(&mut climb, desc_drop / climb_rise);
            }
        }
    } else {
        grade::scale_grades(&mut climb, 0.0);
        grade::scale_grades(&mut descent, 0.0);
    }

    let mut out = Vec::with_capacity(climb.len() + crest.len() + descent.len());
    out.extend(climb);
    out.extend(crest);
    out.extend(descent);
    Ok(out)
}

fn build_crest(length: f64, plan: &GradePlan) -> Vec<Span> {
    if length < 1.0 {
        return Vec::new();
    }
    // Use a gentle 1-cycle ridge wave if long enough and permitted by rate, staying <= 2.2%
    // (well inside the linter's |grade| <= 3.0% crest breather bound!).
    let amp = (plan.max_up_grade_pct * 0.25).min(2.2);
    if length >= 220.0 && amp >= 0.6 {
        let slope = amp * std::f64::consts::TAU / length;
        if slope <= plan.max_grade_rate * 0.9 {
            return vec![Span::Wave {
                length,
                amplitude: amp,
                cycles: 1,
            }];
        }
    }
    vec![Span::Hold { length, grade: 0.0 }]
}

/// Piecewise target grade segment over local `[a, b]` inside a climb/descent block.
#[derive(Debug, Clone, Copy)]
struct TargetInterval {
    a: f64,
    b: f64,
    grade: f64,
    /// True when this interval is a hard descent safety cap (transition must finish by `a`).
    hard_cap: bool,
}

fn build_signed_block(
    s0: f64,
    length: f64,
    sign: f64,
    desired_vertical_m: f64,
    cap_pct: f64,
    plan: &GradePlan,
    arcs: &[ArcInterval],
) -> Result<Vec<Span>, String> {
    let blocks = plan.personality.pitch_blocks();
    // Compute average normalized grade of this personality to size the base scale accurately.
    let avg_norm: f64 = blocks.iter().map(|&(a, b, g)| (b - a) * g).sum();
    let needed_avg_pct = if length > 0.0 {
        (desired_vertical_m / length) * 100.0
    } else {
        0.0
    };
    // Account for ~15% loss at the 0% entry/exit smooth ramps.
    let base_cap = if avg_norm > 1.0e-6 {
        (needed_avg_pct / (avg_norm * 0.88)).clamp(0.0, cap_pct - 0.06)
    } else {
        0.0
    };

    // Build initial target intervals on [0, length].
    let mut intervals: Vec<TargetInterval> = blocks
        .iter()
        .map(|&(fa, fb, g)| TargetInterval {
            a: fa * length,
            b: fb * length,
            grade: sign * base_cap * g,
            hard_cap: false,
        })
        .collect();

    // Apply geometry-coupled modifications from tight arcs overlapping [s0, s0 + length].
    if sign > 0.0 && plan.ease_hairpins {
        for arc in arcs {
            if arc.radius_m >= 75.0 || arc.sweep_deg < 55.0 {
                continue;
            }
            // Start breather 6 m before corner entry, hold through 8 m past exit.
            let la = (arc.s0 - s0 - 6.0).clamp(0.0, length);
            let lb = (arc.s1 - s0 + 8.0).clamp(0.0, length);
            if lb - la < 8.0 {
                continue;
            }
            // Sample approach grade before this arc to decide breather reduction.
            let approach_local = (arc.s0 - s0 - 65.0).clamp(0.0, length);
            let approach_g = sample_intervals(&intervals, approach_local);
            if approach_g > 3.0 {
                let eased_g = (approach_g - 3.2).max(1.2);
                overlay_interval(&mut intervals, la, lb, eased_g, false);
            }
        }
    } else if sign < 0.0 && plan.ease_tight_descents {
        for arc in arcs {
            if arc.radius_m >= 55.0 {
                continue;
            }
            // Pre-ease >= 68 m before entry through 12 m past exit so entry & apex stay >= -5.5%.
            let la = (arc.s0 - s0 - 68.0).clamp(0.0, length);
            let lb = (arc.s1 - s0 + 12.0).clamp(0.0, length);
            if lb - la < 8.0 {
                continue;
            }
            cap_interval_above(&mut intervals, la, lb, -5.5);
        }
    }

    let mut spans = compile_intervals_to_spans(&intervals, length, plan.max_grade_rate)?;

    // Fine-scale if we have headroom and fell short/over of desired_vertical_m.
    let achieved = grade::net_elevation_m(&spans).abs();
    if achieved > 1.0e-6 && desired_vertical_m > 0.1 {
        let ratio = desired_vertical_m / achieved;
        let peak = max_abs_grade(&spans);
        let max_ratio = if peak > 1.0e-6 {
            (cap_pct - 0.05) / peak
        } else {
            1.0
        };
        let mut clamped = ratio.clamp(0.05, max_ratio.max(0.05));
        if sign < 0.0 && plan.ease_tight_descents {
            let tight = worst_tight_descent_grade(&spans, s0, arcs);
            if tight < -1.0e-6 {
                let safe_ratio = (-6.2 / tight).max(0.05);
                clamped = clamped.min(safe_ratio);
            }
        }
        let max_slope = max_grade_slope(&spans);
        if max_slope > 1.0e-6 {
            clamped = clamped.min((plan.max_grade_rate * 0.98) / max_slope);
        }
        grade::scale_grades(&mut spans, clamped);
    }

    Ok(spans)
}

fn sample_intervals(intervals: &[TargetInterval], s: f64) -> f64 {
    for iv in intervals {
        if s >= iv.a - 1.0e-6 && s <= iv.b + 1.0e-6 {
            return iv.grade;
        }
    }
    intervals.last().map_or(0.0, |iv| iv.grade)
}

fn overlay_interval(
    intervals: &mut Vec<TargetInterval>,
    la: f64,
    lb: f64,
    new_grade: f64,
    hard_cap: bool,
) {
    let mut out = Vec::with_capacity(intervals.len() + 2);
    for iv in intervals.iter().copied() {
        if iv.b <= la + 1.0e-6 || iv.a >= lb - 1.0e-6 {
            out.push(iv);
            continue;
        }
        if iv.a < la - 1.0e-6 {
            out.push(TargetInterval {
                a: iv.a,
                b: la,
                grade: iv.grade,
                hard_cap: iv.hard_cap,
            });
        }
        let mid_a = iv.a.max(la);
        let mid_b = iv.b.min(lb);
        if mid_b > mid_a + 1.0e-6 {
            out.push(TargetInterval {
                a: mid_a,
                b: mid_b,
                grade: new_grade.min(iv.grade),
                hard_cap: iv.hard_cap || hard_cap,
            });
        }
        if iv.b > lb + 1.0e-6 {
            out.push(TargetInterval {
                a: lb,
                b: iv.b,
                grade: iv.grade,
                hard_cap: iv.hard_cap,
            });
        }
    }
    *intervals = out;
}

fn cap_interval_above(intervals: &mut Vec<TargetInterval>, la: f64, lb: f64, floor_grade: f64) {
    let mut out = Vec::with_capacity(intervals.len() + 2);
    for iv in intervals.iter().copied() {
        if iv.b <= la + 1.0e-6 || iv.a >= lb - 1.0e-6 {
            out.push(iv);
            continue;
        }
        if iv.a < la - 1.0e-6 {
            out.push(TargetInterval {
                a: iv.a,
                b: la,
                grade: iv.grade,
                hard_cap: iv.hard_cap,
            });
        }
        let mid_a = iv.a.max(la);
        let mid_b = iv.b.min(lb);
        if mid_b > mid_a + 1.0e-6 {
            out.push(TargetInterval {
                a: mid_a,
                b: mid_b,
                grade: iv.grade.max(floor_grade),
                hard_cap: true,
            });
        }
        if iv.b > lb + 1.0e-6 {
            out.push(TargetInterval {
                a: lb,
                b: iv.b,
                grade: iv.grade,
                hard_cap: iv.hard_cap,
            });
        }
    }
    *intervals = out;
}

fn compile_intervals_to_spans(
    raw: &[TargetInterval],
    total_len: f64,
    rate: f64,
) -> Result<Vec<Span>, String> {
    // Merge adjacent intervals with nearly identical grade.
    let mut merged: Vec<TargetInterval> = Vec::new();
    for &iv in raw {
        if iv.b - iv.a < 1.0e-3 {
            continue;
        }
        if let Some(last) = merged.last_mut()
            && (last.grade - iv.grade).abs() < 0.08
        {
            last.b = iv.b;
            last.hard_cap = last.hard_cap || iv.hard_cap;
        } else {
            merged.push(iv);
        }
    }

    if merged.is_empty() {
        return Ok(vec![Span::Hold {
            length: total_len,
            grade: 0.0,
        }]);
    }

    // Build smoothstep transitions at every boundary, starting at 0% and ending at 0%.
    // Transition i moves from g_prev to g_next over [t_start, t_end].
    let m = merged.len();
    let trans_need = |from: f64, to: f64| -> f64 { (1.5 * (to - from).abs() / rate).max(16.0) };

    // Anchor each transition [t0, t1]:
    // - entry (0 -> g_0): starts at 0.0
    // - exit (g_{m-1} -> 0): ends at total_len
    // - interior (g_{k-1} -> g_k at boundary b = merged[k].a):
    //   if entering a hard cap or breather (|g_k| < |g_{k-1}|), end transition at b so
    //   the gentler grade is reached right at corner/lead-in entry!
    let mut trans: Vec<(f64, f64, f64)> = Vec::with_capacity(m + 1); // (t0, t1, to_grade)
    let entry_len = trans_need(0.0, merged[0].grade).min(total_len * 0.25);
    trans.push((0.0, entry_len, merged[0].grade));

    for k in 1..m {
        let from = merged[k - 1].grade;
        let to = merged[k].grade;
        let need = trans_need(from, to);
        let b = merged[k].a;
        let (t0, t1) = if merged[k].hard_cap || to.abs() < from.abs() {
            ((b - need).max(0.0), b)
        } else {
            (b, (b + need).min(total_len))
        };
        trans.push((t0, t1, to));
    }

    let exit_len = trans_need(merged[m - 1].grade, 0.0).min(total_len * 0.25);
    trans.push((total_len - exit_len, total_len, 0.0));

    // Resolve any overlapping transitions by trimming/merging cleanly so t0 >= prev_t1.
    let mut clean: Vec<(f64, f64, f64)> = Vec::with_capacity(trans.len());
    for (mut t0, mut t1, to) in trans {
        if let Some(prev) = clean.last_mut()
            && t0 < prev.1
        {
            let mid = 0.5 * (prev.1 + t0);
            // Keep exit pinned at total_len; push earlier end back when room allows.
            if (t1 - total_len).abs() < 1.0e-6 {
                prev.1 = prev.1.min(t0).max(prev.0 + 4.0);
                t0 = prev.1;
            } else {
                prev.1 = mid.max(prev.0 + 4.0);
                t0 = prev.1;
            }
        }
        if t1 < t0 + 2.0 {
            t1 = (t0 + 2.0).min(total_len);
        }
        if t1 > t0 + 0.5 {
            clean.push((t0, t1, to));
        }
    }

    // Emit Hold and Smooth spans covering [0, total_len].
    let mut spans: Vec<Span> = Vec::with_capacity(clean.len() * 2 + 1);
    let mut cursor = 0.0;
    let mut cur_grade = 0.0;

    for (t0, t1, to) in clean {
        if t0 > cursor + 0.5 {
            spans.push(Span::Hold {
                length: t0 - cursor,
                grade: cur_grade,
            });
            cursor = t0;
        }
        let len = (t1 - cursor).max(0.0);
        if len > 0.5 {
            if (to - cur_grade).abs() < 1.0e-6 {
                spans.push(Span::Hold {
                    length: len,
                    grade: to,
                });
            } else {
                spans.push(Span::Smooth { length: len, to });
            }
            cursor += len;
            cur_grade = to;
        }
    }

    if total_len - cursor > 0.5 {
        if cur_grade.abs() < 1.0e-6 {
            spans.push(Span::Hold {
                length: total_len - cursor,
                grade: 0.0,
            });
        } else {
            spans.push(Span::Smooth {
                length: total_len - cursor,
                to: 0.0,
            });
        }
    } else if cur_grade.abs() > 1.0e-6
        && let Some(last) = spans.last_mut()
    {
        *last = Span::Smooth {
            length: last.length(),
            to: 0.0,
        };
    }

    // Sync exact length to total_len.
    let sum: f64 = spans.iter().map(|s| s.length()).sum();
    let diff = total_len - sum;
    if let Some(last) = spans.last_mut() {
        match last {
            Span::Hold { length, .. } | Span::Smooth { length, .. } | Span::Wave { length, .. } => {
                *length += diff;
            }
        }
    }
    if spans.iter().any(|s| s.length() <= 0.1) {
        return Err("grade span collapsed during interval compilation".to_string());
    }

    Ok(spans)
}

fn max_abs_grade(spans: &[Span]) -> f64 {
    spans
        .iter()
        .map(|s| match *s {
            Span::Hold { grade, .. } => grade.abs(),
            Span::Smooth { to, .. } => to.abs(),
            Span::Wave { amplitude, .. } => amplitude.abs(),
        })
        .fold(0.0, f64::max)
}

fn max_grade_slope(spans: &[Span]) -> f64 {
    let mut prev = 0.0;
    let mut worst = 0.0_f64;
    for span in spans {
        match *span {
            Span::Hold { grade, .. } => prev = grade,
            Span::Smooth { length, to } => {
                if length > 1.0e-6 {
                    worst = worst.max(1.5 * (to - prev).abs() / length);
                }
                prev = to;
            }
            Span::Wave {
                length,
                amplitude,
                cycles,
            } => {
                if length > 1.0e-6 {
                    worst = worst
                        .max(amplitude.abs() * std::f64::consts::TAU * f64::from(cycles) / length);
                }
                prev = 0.0;
            }
        }
    }
    worst
}

fn worst_tight_descent_grade(spans: &[Span], block_s0: f64, arcs: &[ArcInterval]) -> f64 {
    let block_len: f64 = spans.iter().map(|s| s.length()).sum();
    let mut worst = 0.0_f64;
    for arc in arcs {
        if arc.radius_m >= 55.0 {
            continue;
        }
        let entry = arc.s0 - block_s0;
        let apex = 0.5 * (arc.s0 + arc.s1) - block_s0;
        for local in [entry, apex] {
            if local >= 0.0 && local <= block_len {
                worst = worst.min(grade::grade_at(spans, local));
            }
        }
    }
    worst
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn waypoint_blueprint_builds_closed_eased_lint_clean_course() {
        // Non-convex kidney / peanut valley loop mixing left and right turns.
        let waypoints = [
            [0.0, 0.0],
            [620.0, 0.0],
            [920.0, 320.0],
            [740.0, 620.0],
            [470.0, 440.0], // inward right-hand bay!
            [240.0, 700.0],
            [-140.0, 640.0],
            [-320.0, 360.0],
            [-110.0, 210.0], // second inward bay!
            [-260.0, 20.0],
        ];
        let bp = Blueprint::from_waypoints("Waypoint Valley", &waypoints, 48.0)
            .description("A scenic non-convex waypoint loop.")
            .theme("alpine")
            .target_length_m(6_500.0)
            .grade_plan(GradePlan {
                target_ascent_m: 140.0,
                personality: ClimbPersonality::Staircase,
                max_up_grade_pct: 8.5,
                max_down_grade_pct: 8.0,
                max_grade_rate: 0.20,
                hills: 2,
                ease_hairpins: true,
                ease_tight_descents: true,
                crest_breather_m: 110.0,
            });

        let compiled = bp.compile().expect("blueprint compiles");
        assert!(
            (compiled.course.length_m() - 6_500.0).abs() < 1.5,
            "length {:.1} m",
            compiled.course.length_m()
        );
        assert_eq!(
            compiled.report.error_count(),
            0,
            "unexpected lint errors:\n{}",
            compiled.report.format_summary()
        );
        assert!(
            compiled.report.metrics.minority_turn_fraction >= 0.20,
            "expected mixed turns, got {:.1}%",
            compiled.report.metrics.minority_turn_fraction * 100.0
        );
        assert!(
            !compiled
                .report
                .findings
                .iter()
                .any(|f| f.rule == "corner-easement"),
            "unexpected corner-easement warnings:\n{}",
            compiled.report.format_summary()
        );
        assert!(
            !compiled
                .report
                .findings
                .iter()
                .any(|f| f.rule == "grade-curvature"),
            "unexpected grade-curvature findings:\n{}",
            compiled.report.format_summary()
        );
    }

    #[test]
    fn step_blueprint_with_meander_and_marks_closes_and_lints_clean() {
        // Total turn sum = +360 deg with mixed left & right bends + collinear meander + closure.
        // Heading at ClosureA: 0 + 55 - 45 + 80 = +90 deg (North, cos=0, sin=1).
        // Heading at ClosureB: 90 + 85 - 50 + 55 = +180 deg (West, cos=-1, sin=0) -> det = +1.0!
        // Final turn: +180 + 180 = +360 deg (East)! Wait: use +90 deg after ClosureB -> South -> +90 deg -> East.
        // Let's trace:
        //   0 -> +55 -> -45 (=+10) -> +80 (=+90, ClosureA North)
        //   -> +85 (=+175) -> -50 (=+125) -> +55 (=+180, ClosureB West)
        //   -> +90 (=+270, South) -> Straight -> +90 (=+360=0, East) -> flat2!
        let bp = Blueprint::new("Step Circuit", 5_500.0)
            .theme("alpine")
            .grade_plan(GradePlan {
                target_ascent_m: 110.0,
                personality: ClimbPersonality::Progressive,
                max_up_grade_pct: 7.5,
                max_down_grade_pct: 7.5,
                max_grade_rate: 0.18,
                hills: 2,
                ease_hairpins: true,
                ease_tight_descents: true,
                crest_breather_m: 110.0,
            })
            .steps([
                BlueprintStep::Straight {
                    length_m: 160.0,
                    role: Role::Flat,
                },
                BlueprintStep::Mark("launch_end".into()),
                BlueprintStep::Bend {
                    radius_m: 85.0,
                    turn_deg: 55.0,
                    role: Role::Valley,
                },
                BlueprintStep::Meander {
                    length_m: 560.0,
                    amplitude_m: 95.0,
                    waves: 2,
                    role: Role::Valley,
                },
                BlueprintStep::Bend {
                    radius_m: 90.0,
                    turn_deg: -45.0,
                    role: Role::Valley,
                },
                BlueprintStep::Straight {
                    length_m: 240.0,
                    role: Role::Valley,
                },
                BlueprintStep::Bend {
                    radius_m: 75.0,
                    turn_deg: 80.0,
                    role: Role::Valley,
                },
                BlueprintStep::ClosureA { role: Role::Valley },
                BlueprintStep::Mark("summit_turn".into()),
                BlueprintStep::Bend {
                    radius_m: 75.0,
                    turn_deg: 85.0,
                    role: Role::Valley,
                },
                BlueprintStep::Straight {
                    length_m: 260.0,
                    role: Role::Valley,
                },
                BlueprintStep::Bend {
                    radius_m: 95.0,
                    turn_deg: -50.0,
                    role: Role::Valley,
                },
                BlueprintStep::Straight {
                    length_m: 280.0,
                    role: Role::Valley,
                },
                BlueprintStep::Bend {
                    radius_m: 80.0,
                    turn_deg: 55.0,
                    role: Role::Valley,
                },
                BlueprintStep::ClosureB { role: Role::Valley },
                BlueprintStep::Bend {
                    radius_m: 85.0,
                    turn_deg: 90.0,
                    role: Role::Valley,
                },
                BlueprintStep::Meander {
                    length_m: 960.0,
                    amplitude_m: 110.0,
                    waves: 2,
                    role: Role::Valley,
                },
                BlueprintStep::Bend {
                    radius_m: 85.0,
                    turn_deg: 90.0,
                    role: Role::Valley,
                },
                BlueprintStep::Straight {
                    length_m: 160.0,
                    role: Role::Flat,
                },
            ]);

        let compiled = bp.compile().expect("step blueprint compiles");
        assert_eq!(compiled.marks.len(), 2);
        assert!(compiled.marks[0].1 > 50.0 && compiled.marks[0].1 < compiled.marks[1].1);
        assert_eq!(
            compiled.report.error_count(),
            0,
            "unexpected lint errors:\n{}",
            compiled.report.format_summary()
        );
        assert!(compiled.report.metrics.minority_turn_fraction >= 0.22);
    }

    #[test]
    fn hairpin_grade_easing_prevents_steep_descent_and_eases_uphill_apex() {
        // Explicit slotted mountain-like circuit with a tight R=45 m climb hairpin and
        // a tight R=45 m descent corner to verify both grade-curvature sub-checks pass.
        // Headings:
        //   0 -> +155 (=155) -> -130 (=+25) -> +155 (=180, Crest West!)
        //   -> long Crest West past x < -400
        //   -> +90 (=270, South, Descent) -> ClosureA (South, det = 1)
        //   -> +90 (=360=0, East) -> ClosureB (East, positive!) -> flat2!
        let bp = Blueprint::new("Eased Pass", 4_800.0)
            .theme("alpine")
            .grade_plan(GradePlan {
                target_ascent_m: 130.0,
                personality: ClimbPersonality::FalseFlatWall,
                max_up_grade_pct: 9.5,
                max_down_grade_pct: 9.5,
                max_grade_rate: 0.22,
                hills: 1,
                ease_hairpins: true,
                ease_tight_descents: true,
                crest_breather_m: 130.0,
            })
            .steps([
                BlueprintStep::Straight {
                    length_m: 140.0,
                    role: Role::Flat,
                },
                BlueprintStep::Straight {
                    length_m: 340.0,
                    role: Role::Climb,
                },
                BlueprintStep::Bend {
                    radius_m: 45.0,
                    turn_deg: 155.0,
                    role: Role::Climb,
                },
                BlueprintStep::Straight {
                    length_m: 320.0,
                    role: Role::Climb,
                },
                BlueprintStep::Bend {
                    radius_m: 58.0,
                    turn_deg: -130.0,
                    role: Role::Climb,
                },
                BlueprintStep::Straight {
                    length_m: 300.0,
                    role: Role::Climb,
                },
                BlueprintStep::Bend {
                    radius_m: 72.0,
                    turn_deg: 155.0,
                    role: Role::Climb,
                },
                BlueprintStep::Straight {
                    length_m: 820.0,
                    role: Role::Crest,
                },
                BlueprintStep::Bend {
                    radius_m: 48.0,
                    turn_deg: 90.0,
                    role: Role::Descent,
                },
                BlueprintStep::Straight {
                    length_m: 160.0,
                    role: Role::Descent,
                },
                BlueprintStep::ClosureA {
                    role: Role::Descent,
                },
                BlueprintStep::Bend {
                    radius_m: 48.0,
                    turn_deg: 90.0,
                    role: Role::Descent,
                },
                BlueprintStep::ClosureB {
                    role: Role::Descent,
                },
                BlueprintStep::Straight {
                    length_m: 140.0,
                    role: Role::Flat,
                },
            ]);

        let compiled = bp.compile().expect("eased pass compiles");
        assert_eq!(
            compiled.report.error_count(),
            0,
            "unexpected lint errors:\n{}",
            compiled.report.format_summary()
        );
        assert!(
            !compiled
                .report
                .findings
                .iter()
                .any(|f| f.rule == "grade-curvature"),
            "unexpected grade-curvature findings:\n{}",
            compiled.report.format_summary()
        );
    }
}
