//! Automated quality linter for Penguin Pass courses.
//!
//! Checks track geometry, grade-curvature coupling, crossing decks, river span
//! coverage, crossing mesh spans, simulated
//! 200 W ride-time pacing, visual stacking / plan clearance, and summit crest
//! payoffs against the rules in `docs/course-design.md`.

use std::collections::{HashMap, HashSet};
use std::env;
use std::f64::consts::PI;
use std::fmt::Write as _;
use std::fs;
use std::path::PathBuf;
use std::sync::OnceLock;

use pp_core::{RiderProfile, TrainerSample};
use serde::Serialize;

use crate::course::{Course, GalleryKind, RawSegment, angle_diff};
use crate::ride::Ride;

/// Severity of a [`LintFinding`].
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Severity {
    /// Hard rule violation that should be fixed before shipping.
    Error,
    /// Advisory quality issue that should be fixed or explicitly justified.
    Warning,
    /// Informational note.
    Info,
}

impl Severity {
    /// Short label for CLI output (`ERROR`, `WARN`, `INFO`).
    pub fn tag(self) -> &'static str {
        match self {
            Self::Error => "ERROR",
            Self::Warning => "WARN",
            Self::Info => "INFO",
        }
    }
}

/// One diagnostic emitted by [`lint_course`].
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LintFinding {
    /// Stable kebab-case rule identifier (e.g. `"turn-balance"`).
    pub rule: &'static str,
    /// Finding severity.
    pub severity: Severity,
    /// Optional 3D distance along the course where the finding occurs, in metres.
    pub distance_m: Option<f64>,
    /// Human-readable description of the issue.
    pub message: String,
}

/// Summary metrics computed while linting a [`Course`].
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct CourseMetrics {
    /// Total 3D centerline length, in metres.
    pub length_m: f64,
    /// Total vertical ascent over one lap, in metres.
    pub total_ascent_m: f32,
    /// Simulated single-lap ride time for a default 200 W rider, in seconds.
    pub sim_lap_time_s: f64,
    /// Total left (positive-angle) turning along the course, in degrees.
    pub left_turn_deg: f64,
    /// Total right (negative-angle) turning along the course, in degrees.
    pub right_turn_deg: f64,
    /// Share of total turning in the minority turn sign (`0.0..=0.5`).
    pub minority_turn_fraction: f64,
    /// Longest contiguous straight run along the course, in metres.
    pub max_straight_m: f64,
    /// Coefficient of variation (`stddev / mean`) across contiguous straight runs.
    pub straight_length_cv: f64,
    /// Tightest horizontal arc radius on the course, in metres (`f64::INFINITY` if none).
    pub min_radius_m: f64,
    /// Longest simulated 200 W ride-time gap between visual beats, in seconds.
    pub max_dead_stretch_s: f64,
    /// Minimum horizontal clearance between points more than 200 m apart along the centerline, in metres (`f64::INFINITY` if none).
    pub min_clearance_m: f64,
    /// Number of bridge/viaduct crossings defined on the course.
    pub crossings_count: usize,
}

/// Full quality report returned by [`lint_course`].
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct CourseLintReport {
    /// Display name of the checked course.
    pub course_name: String,
    /// Summary geometry and pacing metrics.
    pub metrics: CourseMetrics,
    /// Ordered list of lint findings.
    pub findings: Vec<LintFinding>,
}

impl CourseLintReport {
    /// Number of [`Severity::Error`] findings in this report.
    #[must_use]
    pub fn error_count(&self) -> usize {
        self.findings
            .iter()
            .filter(|finding| finding.severity == Severity::Error)
            .count()
    }

    /// Number of [`Severity::Warning`] findings in this report.
    #[must_use]
    pub fn warning_count(&self) -> usize {
        self.findings
            .iter()
            .filter(|finding| finding.severity == Severity::Warning)
            .count()
    }

    /// Whether the course passed with zero errors.
    #[must_use]
    pub fn is_ok(&self) -> bool {
        self.error_count() == 0
    }

    /// Render a human-readable metrics table and findings list.
    #[must_use]
    pub fn format_summary(&self) -> String {
        let mut out = String::new();
        let status = if self.is_ok() { "PASS" } else { "FAIL" };
        let errors = self.error_count();
        let warnings = self.warning_count();
        let m = &self.metrics;

        let _ = writeln!(
            out,
            "=== {} [{}] ({} error{}, {} warning{}) ===",
            self.course_name,
            status,
            errors,
            if errors == 1 { "" } else { "s" },
            warnings,
            if warnings == 1 { "" } else { "s" },
        );
        let _ = writeln!(
            out,
            "  length:         {:>8.1} m ({:.2} km)   ascent: {:>6.1} m   200W lap: {}",
            m.length_m,
            m.length_m / 1000.0,
            m.total_ascent_m,
            format_duration(m.sim_lap_time_s),
        );
        let _ = writeln!(
            out,
            "  turns:          L {:>6.1} deg / R {:>6.1} deg   minority: {:>5.1}%",
            m.left_turn_deg,
            m.right_turn_deg,
            m.minority_turn_fraction * 100.0,
        );
        let min_r = if m.min_radius_m.is_finite() {
            format!("{:>6.1} m", m.min_radius_m)
        } else {
            "   n/a  ".to_owned()
        };
        let min_c = if m.min_clearance_m.is_finite() {
            format!("{:>6.1} m", m.min_clearance_m)
        } else {
            "   n/a  ".to_owned()
        };
        let _ = writeln!(
            out,
            "  straights:      max {:>7.1} m   CV: {:>4.2}   min radius: {}",
            m.max_straight_m, m.straight_length_cv, min_r,
        );
        let _ = writeln!(
            out,
            "  pacing/clear:   max dead {:>5.1} s   min clearance: {}   crossings: {}",
            m.max_dead_stretch_s, min_c, m.crossings_count,
        );

        if self.findings.is_empty() {
            let _ = writeln!(out, "  findings:       none");
        } else {
            let _ = writeln!(out, "  findings:");
            for finding in &self.findings {
                let loc = match finding.distance_m {
                    Some(d) => format!(" @ {d:.0} m"),
                    None => String::new(),
                };
                let _ = writeln!(
                    out,
                    "    [{:<5}] {}{}: {}",
                    finding.severity.tag(),
                    finding.rule,
                    loc,
                    finding.message,
                );
            }
        }
        out
    }
}

pub(crate) fn format_duration(seconds: f64) -> String {
    let total = seconds.max(0.0).round() as u64;
    let h = total / 3600;
    let m = (total % 3600) / 60;
    let s = total % 60;
    if h > 0 {
        format!("{h}:{m:02}:{s:02}")
    } else {
        format!("{m}:{s:02}")
    }
}

/// Run all course design quality checks on `course`.
#[must_use]
pub fn lint_course(course: &Course) -> CourseLintReport {
    let segments = course.raw_segments();
    let mut findings = Vec::new();

    check_start_flat(course, &mut findings);
    let (left_turn_deg, right_turn_deg, minority_turn_fraction, min_radius_m) =
        check_turn_balance(course, &segments, &mut findings);
    let (max_straight_m, straight_length_cv) =
        check_straight_diversity(course, &segments, &mut findings);
    check_anti_comb(course, &segments, &mut findings);
    check_corner_easement(course, &segments, &mut findings);
    check_grade_curvature(course, &segments, &mut findings);
    check_crossing_decks(course, &mut findings);
    crate::lint_span::check_river_and_crossing_spans(course, &mut findings);
    let (sim_lap_time_s, max_dead_stretch_s) = check_ride_time_pacing(course, &mut findings);
    let min_clearance_m = check_visual_stacking(course, &mut findings);
    check_climb_crest_payoff(course, &mut findings);
    check_pinned_landmark_ids(course, &mut findings);

    CourseLintReport {
        course_name: course.name().to_owned(),
        metrics: CourseMetrics {
            length_m: course.length_m(),
            total_ascent_m: course.total_ascent_m(),
            sim_lap_time_s,
            left_turn_deg,
            right_turn_deg,
            minority_turn_fraction,
            max_straight_m,
            straight_length_cv,
            min_radius_m,
            max_dead_stretch_s,
            min_clearance_m,
            crossings_count: course.crossings().len(),
        },
        findings,
    }
}

#[derive(serde::Deserialize)]
struct KitIdDoc {
    id: String,
    #[serde(default)]
    aliases: Vec<String>,
}

fn discover_godot_kits_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("kits");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

fn landmark_kit_ids() -> &'static HashSet<String> {
    static KITS: OnceLock<HashSet<String>> = OnceLock::new();
    KITS.get_or_init(|| {
        let mut ids = HashSet::new();
        let Some(kits_dir) = discover_godot_kits_dir() else {
            return ids;
        };
        let entries = match fs::read_dir(&kits_dir) {
            Ok(entries) => entries,
            Err(_) => return ids,
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.extension().is_some_and(|ext| ext == "json") {
                let Ok(text) = fs::read_to_string(&path) else {
                    continue;
                };
                let Ok(doc) = serde_json::from_str::<KitIdDoc>(&text) else {
                    continue;
                };
                if !doc.id.is_empty() {
                    ids.insert(doc.id);
                }
                for alias in doc.aliases {
                    if !alias.is_empty() {
                        ids.insert(alias);
                    }
                }
            }
        }
        ids
    })
}

#[must_use]
fn is_known_pinned_landmark_id(id: &str) -> bool {
    landmark_kit_ids().contains(id)
}

/// Rule (`landmark-id`): pinned `landmarks[].id` must resolve to a composer or kit id.
fn check_pinned_landmark_ids(course: &Course, findings: &mut Vec<LintFinding>) {
    for landmark in course.landmarks() {
        let id = landmark.id.as_str();
        if is_known_pinned_landmark_id(id) {
            continue;
        }
        findings.push(LintFinding {
            rule: "landmark-id",
            severity: Severity::Warning,
            distance_m: Some(course.landmark_distance(landmark)),
            message: format!("pinned landmark id '{id}' is not a known kit id (see godot/kits/)"),
        });
    }
}

/// Rule 1 (`start-flat`): >= 150 m flat (`|grade| <= 0.5%`) straddling 0 m on closed loops.
fn check_start_flat(course: &Course, findings: &mut Vec<LintFinding>) {
    if !course.is_closed() {
        return;
    }
    const MAX_GRADE_PCT: f32 = 0.5;
    const MIN_FLAT_M: f64 = 150.0;
    let length = course.length_m();

    if course.grade_pct_at(0.0).abs() > MAX_GRADE_PCT {
        findings.push(LintFinding {
            rule: "start-flat",
            severity: Severity::Error,
            distance_m: Some(0.0),
            message: format!(
                "start/finish line grade is {:.2}% (must be within ±{MAX_GRADE_PCT:.1}% for >= {MIN_FLAT_M:.0} m)",
                course.grade_pct_at(0.0),
            ),
        });
        return;
    }

    let step = 1.0;
    let mut fwd = 0.0;
    while fwd + step <= length {
        if course.grade_pct_at(fwd + step).abs() <= MAX_GRADE_PCT {
            fwd += step;
        } else {
            break;
        }
    }

    let mut bwd = 0.0;
    let remaining = (length - fwd).max(0.0);
    while bwd + step <= remaining {
        if course.grade_pct_at(-(bwd + step)).abs() <= MAX_GRADE_PCT {
            bwd += step;
        } else {
            break;
        }
    }

    let total_flat = (fwd + bwd).min(length);
    if total_flat < MIN_FLAT_M {
        findings.push(LintFinding {
            rule: "start-flat",
            severity: Severity::Error,
            distance_m: Some(0.0),
            message: format!(
                "only {total_flat:.0} m flat (|grade| <= {MAX_GRADE_PCT:.1}%) straddles the start/finish line ({bwd:.0} m approach + {fwd:.0} m launch; need >= {MIN_FLAT_M:.0} m)",
            ),
        });
    }
}

/// Rule 2 (`turn-balance`): mixed left and right turns.
fn check_turn_balance(
    course: &Course,
    segments: &[RawSegment],
    findings: &mut Vec<LintFinding>,
) -> (f64, f64, f64, f64) {
    let mut left_deg = 0.0;
    let mut right_deg = 0.0;
    let mut min_radius = f64::INFINITY;

    for seg in segments {
        if let Some((radius, angle)) = seg.arc {
            min_radius = min_radius.min(radius);
            let deg = angle.to_degrees();
            if deg > 0.0 {
                left_deg += deg;
            } else {
                right_deg += -deg;
            }
        }
    }

    let total = left_deg + right_deg;
    let minority = if total > 1.0e-6 {
        left_deg.min(right_deg) / total
    } else {
        0.0
    };

    if course.is_closed() || total >= 180.0 {
        if minority < 0.10 {
            findings.push(LintFinding {
                rule: "turn-balance",
                severity: Severity::Error,
                distance_m: None,
                message: format!(
                    "single-sign loop: minority turn share is {:.1}% (L {:.0} deg, R {:.0} deg; need >= 10%, target >= 25%)",
                    minority * 100.0,
                    left_deg,
                    right_deg,
                ),
            });
        } else if minority < 0.22 {
            findings.push(LintFinding {
                rule: "turn-balance",
                severity: Severity::Warning,
                distance_m: None,
                message: format!(
                    "low turn-sign balance: minority turn share is {:.1}% (L {:.0} deg, R {:.0} deg; target >= 25%)",
                    minority * 100.0,
                    left_deg,
                    right_deg,
                ),
            });
        }
    }

    (left_deg, right_deg, minority, min_radius)
}

/// Straight-cap default when `godot/themes/<stem>.json` is missing or unreadable
/// (same value as `pp-theme` unknown-name omission defaults).
const MISSING_THEME_MAX_STRAIGHT_M: f64 = 1_500.0;

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/themes` directory that exists.
fn discover_themes_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("themes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

/// Read `lint.max_straight_m` from `godot/themes/<stem>.json` when the pack is
/// reachable; otherwise [`MISSING_THEME_MAX_STRAIGHT_M`].
fn biome_max_straight_m(theme: &str) -> f64 {
    if pp_theme::is_theme_name(theme)
        && let Some(themes_dir) = discover_themes_dir()
    {
        let path = themes_dir.join(format!("{theme}.json"));
        if let Ok(text) = fs::read_to_string(&path)
            && let Ok(parsed) = pp_theme::Theme::parse(&text)
        {
            return f64::from(parsed.lint.max_straight_m);
        }
    }
    MISSING_THEME_MAX_STRAIGHT_M
}

/// Rule 3 (`straight-diversity`): straight-run CV and biome max-straight cap.
fn check_straight_diversity(
    course: &Course,
    segments: &[RawSegment],
    findings: &mut Vec<LintFinding>,
) -> (f64, f64) {
    let mut runs: Vec<(f64, f64)> = Vec::new();
    let mut current: Option<(f64, f64)> = None;

    for seg in segments {
        if seg.arc.is_none() {
            match &mut current {
                Some((_, len)) => *len += seg.length_3d,
                None => current = Some((seg.s_3d0, seg.length_3d)),
            }
        } else if let Some(run) = current.take() {
            runs.push(run);
        }
    }
    if let Some(run) = current.take() {
        runs.push(run);
    }

    // On closed loops, a trailing straight wraps seamlessly into a leading straight.
    if course.is_closed()
        && runs.len() >= 2
        && segments.first().is_some_and(|s| s.arc.is_none())
        && segments.last().is_some_and(|s| s.arc.is_none())
        && let Some((last_start, last_len)) = runs.pop()
    {
        runs[0].0 = last_start;
        runs[0].1 += last_len;
    }

    if runs.is_empty() {
        return (0.0, 0.0);
    }

    let (max_start, max_len) = runs
        .iter()
        .copied()
        .max_by(|a, b| a.1.total_cmp(&b.1))
        .unwrap_or((0.0, 0.0));

    let n = runs.len() as f64;
    let mean = runs.iter().map(|(_, len)| *len).sum::<f64>() / n;
    let variance = runs
        .iter()
        .map(|(_, len)| {
            let d = *len - mean;
            d * d
        })
        .sum::<f64>()
        / n;
    let cv = if mean > 1.0e-6 {
        variance.sqrt() / mean
    } else {
        0.0
    };

    let cap = biome_max_straight_m(course.theme());
    let solitary = course.mood() == "solitary";
    if max_len > cap {
        let severity = if !solitary && max_len > cap * 2.5 {
            Severity::Error
        } else {
            Severity::Warning
        };
        let note = if solitary {
            " (solitary mood relaxes cap to advisory warning)"
        } else {
            ""
        };
        findings.push(LintFinding {
            rule: "straight-diversity",
            severity,
            distance_m: Some(max_start),
            message: format!(
                "longest straight is {max_len:.0} m, exceeding the {cap:.0} m '{}' cap{note}",
                course.theme(),
            ),
        });
    }

    if runs.len() >= 4 && cv < 0.20 {
        findings.push(LintFinding {
            rule: "straight-diversity",
            severity: Severity::Warning,
            distance_m: None,
            message: format!(
                "uniform straight lengths: CV is {cv:.2} across {} straights (want >= 0.20, target >= 0.25)",
                runs.len(),
            ),
        });
    }

    (max_len, cv)
}

#[derive(Clone, Copy, Debug)]
struct LogicalTurn {
    sign: f64,
    angle_deg: f64,
    min_radius_m: f64,
    start_s3d: f64,
    entry_heading: f64,
    exit_heading: f64,
}

fn group_logical_turns(course: &Course, segments: &[RawSegment]) -> Vec<LogicalTurn> {
    let mut turns: Vec<LogicalTurn> = Vec::new();
    let mut current: Option<LogicalTurn> = None;

    for seg in segments {
        if let Some((radius, angle)) = seg.arc {
            let sign = if angle >= 0.0 { 1.0 } else { -1.0 };
            let deg = angle.abs().to_degrees();
            match &mut current {
                Some(turn) if turn.sign * sign > 0.0 => {
                    turn.angle_deg += deg;
                    turn.min_radius_m = turn.min_radius_m.min(radius);
                    turn.exit_heading = seg.end_heading;
                }
                _ => {
                    if let Some(prev) = current.take() {
                        turns.push(prev);
                    }
                    current = Some(LogicalTurn {
                        sign,
                        angle_deg: deg,
                        min_radius_m: radius,
                        start_s3d: seg.s_3d0,
                        entry_heading: seg.start_heading,
                        exit_heading: seg.end_heading,
                    });
                }
            }
        } else if let Some(prev) = current.take() {
            turns.push(prev);
        }
    }
    if let Some(prev) = current.take() {
        turns.push(prev);
    }

    if course.is_closed()
        && turns.len() >= 2
        && segments.first().and_then(|s| s.arc).is_some()
        && segments.last().and_then(|s| s.arc).is_some()
        && turns
            .first()
            .zip(turns.last())
            .is_some_and(|(a, b)| a.sign * b.sign > 0.0)
        && let Some(last) = turns.pop()
    {
        let first = &mut turns[0];
        first.angle_deg += last.angle_deg;
        first.min_radius_m = first.min_radius_m.min(last.min_radius_m);
        first.start_s3d = last.start_s3d;
        first.entry_heading = last.entry_heading;
    }

    turns
}

/// Angle difference modulo 180 degrees (`0..=PI/2`), measuring parallelism of two lines.
fn parallel_angle_diff(a: f64, b: f64) -> f64 {
    angle_diff(a, b).abs().min(angle_diff(a, b + PI).abs())
}

/// Rule 4 (`anti-comb`): >= 4 consecutive alternating >= 135 deg reversals with parallel
/// intervening legs (within +-6 deg) and radii within < 10%.
fn check_anti_comb(course: &Course, segments: &[RawSegment], findings: &mut Vec<LintFinding>) {
    let turns = group_logical_turns(course, segments);
    let n = turns.len();
    if n < 3 {
        return;
    }

    const MIN_REVERSAL_DEG: f64 = 135.0;
    let max_parallel_rad = 6.0_f64.to_radians();
    const MAX_RADIUS_SPREAD: f64 = 0.10;

    let mut i = 0;
    while i < n {
        if turns[i].angle_deg < MIN_REVERSAL_DEG {
            i += 1;
            continue;
        }
        let ref_leg_heading = turns[i].exit_heading;
        let mut min_r = turns[i].min_radius_m;
        let mut max_r = turns[i].min_radius_m;
        let mut end = i;

        while end + 1 < n {
            let prev = turns[end];
            let next = turns[end + 1];
            if next.angle_deg < MIN_REVERSAL_DEG {
                break;
            }
            if prev.sign * next.sign >= 0.0 {
                break;
            }
            // Intervening leg must stay straight (no large hidden heading drift) and parallel
            // modulo 180 deg to the cluster's reference leg heading.
            if angle_diff(prev.exit_heading, next.entry_heading).abs() > max_parallel_rad {
                break;
            }
            if parallel_angle_diff(prev.exit_heading, ref_leg_heading) > max_parallel_rad {
                break;
            }
            // For the second-and-later reversals, also check its exit leg stays parallel if it's
            // an intervening leg; checking all turns' exit legs keeps the comb genuinely parallel.
            if parallel_angle_diff(next.exit_heading, ref_leg_heading) > max_parallel_rad {
                break;
            }
            let cand_min = min_r.min(next.min_radius_m);
            let cand_max = max_r.max(next.min_radius_m);
            if cand_max > 0.0 && (cand_max - cand_min) / cand_max >= MAX_RADIUS_SPREAD {
                break;
            }
            min_r = cand_min;
            max_r = cand_max;
            end += 1;
        }

        let count = end - i + 1;
        if count >= 4 {
            findings.push(LintFinding {
                rule: "anti-comb",
                severity: Severity::Error,
                distance_m: Some(turns[i].start_s3d),
                message: format!(
                    "parallel switchback comb: {count} consecutive alternating >=135 deg hairpins with parallel legs and uniform radii ({min_r:.1}..{max_r:.1} m)"
                ),
            });
            i = end + 1;
        } else if count == 3 {
            findings.push(LintFinding {
                rule: "anti-comb",
                severity: Severity::Warning,
                distance_m: Some(turns[i].start_s3d),
                message: format!(
                    "near-comb switchback cluster: 3 consecutive parallel hairpins with uniform radii ({min_r:.1}..{max_r:.1} m); vary radii or insert a scenic traverse"
                ),
            });
            i = end + 1;
        } else {
            i += 1;
        }
    }
}

/// Rule 5 (`corner-easement`): tight arc (`R < 100 m`, sweep `>= 35 deg`) jumping directly
/// from a straight or `R > 400 m` without an intermediate same-sign easement arc.
fn check_corner_easement(
    course: &Course,
    segments: &[RawSegment],
    findings: &mut Vec<LintFinding>,
) {
    let n = segments.len();
    if n == 0 {
        return;
    }

    let is_easement = |adj: Option<RawSegment>, radius: f64, sign: f64| -> bool {
        let Some(other) = adj else {
            return true; // open course endpoint
        };
        let Some((other_r, other_a)) = other.arc else {
            return false; // straight line
        };
        let other_sign = if other_a >= 0.0 { 1.0 } else { -1.0 };
        other_sign * sign > 0.0 && other_r > radius && other_r <= 400.0
    };

    for (i, seg) in segments.iter().enumerate() {
        let Some((radius, angle)) = seg.arc else {
            continue;
        };
        let deg = angle.abs().to_degrees();
        if radius >= 100.0 || deg < 35.0 {
            continue;
        }
        let sign = if angle >= 0.0 { 1.0 } else { -1.0 };
        let prev = if i > 0 {
            Some(segments[i - 1])
        } else if course.is_closed() {
            Some(segments[n - 1])
        } else {
            None
        };
        let next = if i + 1 < n {
            Some(segments[i + 1])
        } else if course.is_closed() {
            Some(segments[0])
        } else {
            None
        };

        let missing_entry = !is_easement(prev, radius, sign);
        let missing_exit = !is_easement(next, radius, sign);

        if missing_entry || missing_exit {
            let sides = match (missing_entry, missing_exit) {
                (true, true) => "entry and exit",
                (true, false) => "entry",
                (false, true) => "exit",
                (false, false) => unreachable!(),
            };
            findings.push(LintFinding {
                rule: "corner-easement",
                severity: Severity::Warning,
                distance_m: Some(seg.s_3d0),
                message: format!(
                    "tight corner (R={radius:.0} m, {deg:.0} deg) lacks an intermediate easement arc on {sides}"
                ),
            });
        }
    }
}

/// Rule 6 (`grade-curvature`):
/// - Descent steeper than `-7.0%` entering a corner with `R < 55 m` without easing (`Error`).
/// - Tight uphill bend (`R < 75 m`, sweep `>= 90 deg`) whose apex is not at least 1.0 pp
///   gentler than its 80 m approach (`Warning`).
fn check_grade_curvature(
    course: &Course,
    segments: &[RawSegment],
    findings: &mut Vec<LintFinding>,
) {
    let length = course.length_m();

    for seg in segments {
        let Some((radius, angle)) = seg.arc else {
            continue;
        };
        let deg = angle.abs().to_degrees();
        if seg.length_h < 5.0 {
            continue;
        }

        let entry_d = seg.s_3d0;
        let apex_d = seg.s_3d0 + seg.length_3d * 0.5;
        let entry_grade = course.grade_pct_at(entry_d);
        let apex_grade = course.grade_pct_at(apex_d);

        // Sub-check A: fast steep descent into tight bend without easing.
        if radius < 55.0 && (entry_grade < -7.0 || apex_grade < -7.0) {
            let worst = entry_grade.min(apex_grade);
            findings.push(LintFinding {
                rule: "grade-curvature",
                severity: Severity::Error,
                distance_m: Some(entry_d),
                message: format!(
                    "steep descent ({worst:.1}%) into tight corner (R={radius:.0} m, {deg:.0} deg) without >= 60 m easing above -7.0%"
                ),
            });
        }

        // Sub-check B: tight uphill bend breather.
        if radius < 75.0 && deg >= 90.0 {
            // Sample approach grade 50..80 m before corner entry (before typical 36 m smoothstep).
            let mut sum = 0.0_f64;
            let mut count = 0.0_f64;
            for offset in [80.0, 70.0, 60.0, 50.0] {
                let sample_d = entry_d - offset;
                if !course.is_closed() && sample_d < 0.0 {
                    continue;
                }
                if length > 0.0 {
                    sum += f64::from(course.grade_pct_at(sample_d));
                    count += 1.0;
                }
            }
            if count > 0.0 {
                let approach = sum / count;
                if approach > 3.0 && f64::from(apex_grade) > approach - 1.0 {
                    findings.push(LintFinding {
                        rule: "grade-curvature",
                        severity: Severity::Warning,
                        distance_m: Some(entry_d),
                        message: format!(
                            "tight uphill bend (R={radius:.0} m, {deg:.0} deg) does not ease enough: approach {approach:.1}%, apex {apex_grade:.1}% (want >= 1.0 pp breather)"
                        ),
                    });
                }
            }
        }
    }
}

/// Rule 7 (`crossing-deck`): every crossing must have `|grade| <= 3.5%` and not sit on `R < 200 m`.
fn check_crossing_decks(course: &Course, findings: &mut Vec<LintFinding>) {
    const MAX_DECK_GRADE: f32 = 3.5;
    const MIN_DECK_RADIUS: f64 = 200.0;

    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        let len = crossing.length_m;
        let samples = ((len / 2.0).ceil() as usize).max(2);
        let mut max_abs_grade = 0.0_f32;
        let mut min_radius = f64::INFINITY;

        for i in 0..=samples {
            // Inset endpoints by 1 cm to avoid sampling an adjacent segment right on the seam.
            let t = i as f64 / samples as f64;
            let d = if len > 0.04 {
                start + 0.01 + t * (len - 0.02)
            } else {
                start + t * len
            };
            max_abs_grade = max_abs_grade.max(course.grade_pct_at(d).abs());
            if let Some(r) = course.radius_at(d) {
                min_radius = min_radius.min(r);
            }
        }

        if max_abs_grade > MAX_DECK_GRADE {
            findings.push(LintFinding {
                rule: "crossing-deck",
                severity: Severity::Error,
                distance_m: Some(start),
                message: format!(
                    "crossing deck grade reaches {max_abs_grade:.2}% (limit ±{MAX_DECK_GRADE:.1}%)"
                ),
            });
        }
        if min_radius < MIN_DECK_RADIUS {
            findings.push(LintFinding {
                rule: "crossing-deck",
                severity: Severity::Error,
                distance_m: Some(start),
                message: format!(
                    "crossing sits on tight curve R={min_radius:.1} m (must be straight or R >= {MIN_DECK_RADIUS:.0} m)"
                ),
            });
        }
    }
}

/// Simulate one lap of `course` at a steady 200 W for the default [`RiderProfile`].
///
/// Returns monotonically increasing `(distance_m, elapsed_s)` pairs starting at `(0.0, 0.0)`.
pub(crate) fn simulate_200w_trace(course: &Course) -> Vec<(f64, f64)> {
    let length = course.length_m();
    if length <= 0.0 {
        return Vec::new();
    }

    const DT_S: f64 = 0.25;
    const MAX_STEPS: usize = 120_000;
    let mut ride = Ride::new(course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };

    let mut trace: Vec<(f64, f64)> = Vec::with_capacity(2048);
    trace.push((0.0, 0.0));
    let mut last_recorded_d = 0.0;
    let mut stalled_steps = 0usize;

    for _ in 0..MAX_STEPS {
        let frame = ride.step(DT_S, &sample);
        if frame.speed_mps < 0.05 {
            stalled_steps += 1;
            if stalled_steps > 40 {
                break;
            }
        } else {
            stalled_steps = 0;
        }
        if frame.distance_m >= length {
            // Interpolate exact lap completion time across the final step.
            let prev = *trace.last().unwrap_or(&(0.0, 0.0));
            let frac = if frame.distance_m > prev.0 {
                ((length - prev.0) / (frame.distance_m - prev.0)).clamp(0.0, 1.0)
            } else {
                1.0
            };
            let lap_t = prev.1 + (frame.elapsed_s - prev.1) * frac;
            trace.push((length, lap_t));
            break;
        }
        if frame.distance_m - last_recorded_d >= 10.0 {
            trace.push((frame.distance_m, frame.elapsed_s));
            last_recorded_d = frame.distance_m;
        }
    }

    trace
}

/// Interpolate elapsed time (seconds) at `dist_m` along a trace from [`simulate_200w_trace`].
pub(crate) fn interpolate_trace_time(trace: &[(f64, f64)], dist_m: f64) -> f64 {
    let Some(&(max_d, total_t)) = trace.last() else {
        return 0.0;
    };
    let clamped = dist_m.clamp(0.0, max_d);
    let idx = trace.partition_point(|&(d, _)| d < clamped);
    if idx == 0 {
        return trace[0].1;
    }
    if idx >= trace.len() {
        return total_t;
    }
    let (d0, t0) = trace[idx - 1];
    let (d1, t1) = trace[idx];
    let f = if d1 > d0 {
        ((clamped - d0) / (d1 - d0)).clamp(0.0, 1.0)
    } else {
        0.0
    };
    t0 + (t1 - t0) * f
}

/// Sorted visual-beat distances along `course` in `[0.0, course.length_m()]`.
pub(crate) fn collect_pacing_beats(course: &Course) -> Vec<f64> {
    let length = course.length_m();
    if length <= 0.0 {
        return Vec::new();
    }

    let mut beat_dists: Vec<f64> = vec![0.0, length];

    // Crossings.
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        beat_dists.push(start.clamp(0.0, length));
        beat_dists.push((start + crossing.length_m).clamp(0.0, length));
    }

    // Authored zone boundaries.
    for zone in course.zones() {
        let (start, end) = if !course.is_reversed() {
            (zone.start_m, zone.end_m)
        } else {
            (
                (length - zone.end_m).max(0.0),
                (length - zone.start_m).min(length),
            )
        };
        beat_dists.push(start.clamp(0.0, length));
        beat_dists.push(end.clamp(0.0, length));
    }

    // Pinned landmarks.
    for landmark in course.landmarks() {
        beat_dists.push(course.landmark_distance(landmark).clamp(0.0, length));
    }

    // Overhead alpine galleries and rock tunnels (entrance and exit portals).
    for gallery in course.galleries() {
        beat_dists.push(gallery.start_m.clamp(0.0, length));
        beat_dists.push((gallery.start_m + gallery.length_m).clamp(0.0, length));
    }

    // Surface changes.
    let step_m = 10.0;
    let steps = (length / step_m).ceil() as usize;
    let mut headings = Vec::with_capacity(steps + 1);
    let mut grades = Vec::with_capacity(steps + 1);
    let mut prev_surface = course.surface_at(0.0);

    for i in 0..=steps {
        let d = (i as f64 * step_m).min(length);
        let t = course.tangent_at(d);
        headings.push(f64::from(t[2]).atan2(f64::from(t[0])));
        grades.push(course.grade_pct_at(d));
        if i > 0 {
            let surf = course.surface_at(d);
            if surf != prev_surface {
                beat_dists.push(d);
                prev_surface = surf;
            }
        }
    }

    // Prefix sum of unsigned heading changes per 10 m step.
    let mut turn_prefix = vec![0.0_f64; steps + 1];
    for i in 0..steps {
        turn_prefix[i + 1] = turn_prefix[i] + angle_diff(headings[i + 1], headings[i]).abs();
    }

    // Grade shifts >= 2.5 pp over 120 m (12 steps), and bends >= 35 deg over 150 m (15 steps).
    let grade_win = 12usize;
    let bend_win = 15usize;
    let min_bend_rad = 35.0_f64.to_radians();

    for i in 0..=steps {
        let g_end = (i + grade_win).min(steps);
        if g_end > i && (grades[g_end] - grades[i]).abs() >= 2.5 {
            beat_dists.push(((i + g_end) as f64 * 0.5 * step_m).min(length));
        }
        let b_end = (i + bend_win).min(steps);
        if b_end > i && (turn_prefix[b_end] - turn_prefix[i]) >= min_bend_rad {
            beat_dists.push(((i + b_end) as f64 * 0.5 * step_m).min(length));
        }
    }

    beat_dists.sort_by(f64::total_cmp);
    beat_dists
}

/// Rule 8 (`ride-time-pacing`): simulate a 200 W default rider and measure longest dead stretch
/// between visual beats (grade shifts, bends, crossings, surface changes).
fn check_ride_time_pacing(course: &Course, findings: &mut Vec<LintFinding>) -> (f64, f64) {
    let trace = simulate_200w_trace(course);
    let sim_lap_time_s = trace.last().map_or(0.0, |&(_, t)| t);
    if sim_lap_time_s <= 0.0 {
        return (0.0, 0.0);
    }

    let beat_dists = collect_pacing_beats(course);
    let mut max_dead_s = 0.0_f64;
    let mut dead_mid_m = 0.0_f64;

    for pair in beat_dists.windows(2) {
        let d0 = pair[0];
        let d1 = pair[1];
        if d1 - d0 < 1.0 {
            continue;
        }
        let gap_s = interpolate_trace_time(&trace, d1) - interpolate_trace_time(&trace, d0);
        if gap_s > max_dead_s {
            max_dead_s = gap_s;
            dead_mid_m = 0.5 * (d0 + d1);
        }
    }

    let (warn_s, err_s) = if course.mood() == "solitary" {
        (150.0, 240.0)
    } else {
        (120.0, 180.0)
    };

    if max_dead_s > err_s {
        findings.push(LintFinding {
            rule: "ride-time-pacing",
            severity: Severity::Error,
            distance_m: Some(dead_mid_m),
            message: format!(
                "longest dead stretch at 200 W is {max_dead_s:.0} s without a grade shift, bend, crossing, gallery, zone, landmark, or surface change (limit {err_s:.0} s; target <= 90 s)"
            ),
        });
    } else if max_dead_s > warn_s {
        findings.push(LintFinding {
            rule: "ride-time-pacing",
            severity: Severity::Warning,
            distance_m: Some(dead_mid_m),
            message: format!(
                "long dead stretch at 200 W: {max_dead_s:.0} s between visual beats (warn > {warn_s:.0} s; target <= 90 s)"
            ),
        });
    }

    (sim_lap_time_s, max_dead_s)
}

fn along_track_gap(course: &Course, d_a: f64, d_b: f64) -> f64 {
    let diff = (d_b - d_a).abs();
    if course.is_closed() {
        diff.min(course.length_m() - diff)
    } else {
        diff
    }
}

/// Whether `d` lies in a travel-distance span `[start, start + len]`, expanded by `margin_m`.
fn distance_in_travel_span(course: &Course, d: f64, start: f64, len: f64, margin_m: f64) -> bool {
    let lap = course.length_m();
    if lap <= 0.0 || !d.is_finite() || !start.is_finite() || len < 0.0 {
        return false;
    }
    let along = if course.is_closed() {
        d.rem_euclid(lap)
    } else {
        d.clamp(0.0, lap)
    };
    let lo = start - margin_m;
    let hi = start + len + margin_m;
    if !course.is_closed() {
        return along >= lo.max(0.0) && along <= hi.min(lap);
    }
    if lo >= 0.0 && hi <= lap {
        return along >= lo && along <= hi;
    }
    if lo < 0.0 {
        return along >= lo.rem_euclid(lap) || along <= hi.min(lap);
    }
    along >= lo || along <= hi.rem_euclid(lap)
}

/// Intentional grade-separated crossing: `>= 10 m` vertical separation with the lower leg in a
/// rock tunnel or the upper leg on a bridge/viaduct crossing span.
fn is_grade_separated_crossing(course: &Course, d_a: f64, d_b: f64) -> bool {
    let pa = course.position_at(d_a);
    let pb = course.position_at(d_b);
    let dy = (f64::from(pa[1]) - f64::from(pb[1])).abs();
    if dy < 10.0 {
        return false;
    }
    let (d_low, d_high) = if pa[1] <= pb[1] {
        (d_a, d_b)
    } else {
        (d_b, d_a)
    };

    const TUNNEL_MARGIN_M: f64 = 6.0;
    const CROSSING_MARGIN_M: f64 = 4.0;

    for gallery in course.galleries() {
        if gallery.kind != GalleryKind::RockTunnel {
            continue;
        }
        if distance_in_travel_span(
            course,
            d_low,
            gallery.start_m,
            gallery.length_m,
            TUNNEL_MARGIN_M,
        ) {
            return true;
        }
    }
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        if distance_in_travel_span(course, d_high, start, crossing.length_m, CROSSING_MARGIN_M) {
            return true;
        }
    }
    false
}

/// Rule 9 (`visual-stacking`): minimum plan clearance (< 25 m Error) and terraced vertical
/// separation when distinct legs (> 400 m apart) pass within 120 m horizontally on climbing
/// courses (`total_ascent_m > 150 m`).
fn check_visual_stacking(course: &Course, findings: &mut Vec<LintFinding>) -> f64 {
    let length = course.length_m();
    if length <= 200.0 {
        return f64::INFINITY;
    }

    // Coarse pass for exact global minimum horizontal clearance (<= 2000 samples -> fast).
    let coarse_step = (length / 2000.0).clamp(2.0, 15.0);
    let n = (length / coarse_step).floor() as usize;
    let pts: Vec<(f64, f64, f64)> = (0..n)
        .map(|i| {
            let d = i as f64 * coarse_step;
            let p = course.position_at(d);
            (d, f64::from(p[0]), f64::from(p[2]))
        })
        .collect();

    let mut min_sq = f64::INFINITY;
    let mut best_pair: Option<(f64, f64)> = None;

    for i in 0..n {
        for j in (i + 1)..n {
            let da = pts[i].0;
            let db = pts[j].0;
            if along_track_gap(course, da, db) <= 200.0 {
                continue;
            }
            if is_grade_separated_crossing(course, da, db) {
                continue;
            }
            let dx = pts[j].1 - pts[i].1;
            let dz = pts[j].2 - pts[i].2;
            let dsq = dx * dx + dz * dz;
            if dsq < min_sq {
                min_sq = dsq;
                best_pair = Some((da, db));
            }
        }
    }

    // Local 1 m refinement around the closest coarse pair.
    if let Some((a0, b0)) = best_pair {
        let win = (coarse_step * 2.0).ceil() as i32;
        for da in -win..=win {
            let a = a0 + f64::from(da);
            if !course.is_closed() && !(0.0..=length).contains(&a) {
                continue;
            }
            let pa = course.position_at(a);
            for db in -win..=win {
                let b = b0 + f64::from(db);
                if !course.is_closed() && !(0.0..=length).contains(&b) {
                    continue;
                }
                let a_w = if course.is_closed() {
                    a.rem_euclid(length)
                } else {
                    a
                };
                let b_w = if course.is_closed() {
                    b.rem_euclid(length)
                } else {
                    b
                };
                if along_track_gap(course, a_w, b_w) <= 200.0 {
                    continue;
                }
                if is_grade_separated_crossing(course, a_w, b_w) {
                    continue;
                }
                let pb = course.position_at(b);
                let dx = f64::from(pb[0] - pa[0]);
                let dz = f64::from(pb[2] - pa[2]);
                let dsq = dx * dx + dz * dz;
                if dsq < min_sq {
                    min_sq = dsq;
                    best_pair = Some((a_w, b_w));
                }
            }
        }
    }

    let min_clearance = if min_sq.is_finite() {
        min_sq.sqrt()
    } else {
        f64::INFINITY
    };
    if let Some((a, b)) = best_pair
        && min_clearance < 25.0
        && !is_grade_separated_crossing(course, a, b)
    {
        findings.push(LintFinding {
            rule: "visual-stacking",
            severity: Severity::Error,
            distance_m: Some(a),
            message: format!(
                "plan clearance drops to {min_clearance:.1} m between {a:.0} m and {b:.0} m (minimum 25 m)"
            ),
        });
    }

    // Spatial hash check for flat close passes (< 120 m horizontal, < 20 m vertical) on climbs.
    if course.total_ascent_m() > 150.0 {
        const CELL_M: f64 = 120.0;
        const HORIZ_LIMIT_SQ: f64 = 120.0 * 120.0;
        const MIN_VERTICAL_M: f64 = 20.0;
        const FINE_STEP_M: f64 = 5.0;

        let fine_n = (length / FINE_STEP_M).floor() as usize;
        let mut fine_pts = Vec::with_capacity(fine_n);
        let mut grid: HashMap<(i32, i32), Vec<usize>> = HashMap::new();

        for i in 0..fine_n {
            let d = i as f64 * FINE_STEP_M;
            let p = course.position_at(d);
            let x = f64::from(p[0]);
            let y = f64::from(p[1]);
            let z = f64::from(p[2]);
            let cx = (x / CELL_M).floor() as i32;
            let cz = (z / CELL_M).floor() as i32;
            fine_pts.push((d, x, y, z, cx, cz));
            grid.entry((cx, cz)).or_default().push(i);
        }

        let mut worst: Option<(f64, f64, f64, f64)> = None; // (dy, horiz, d_i, d_j)
        for (i, &(di, xi, yi, zi, cx, cz)) in fine_pts.iter().enumerate() {
            for ox in -1..=1 {
                for oz in -1..=1 {
                    let Some(bucket) = grid.get(&(cx + ox, cz + oz)) else {
                        continue;
                    };
                    for &j in bucket {
                        if j <= i {
                            continue;
                        }
                        let (dj, xj, yj, zj, _, _) = fine_pts[j];
                        if along_track_gap(course, di, dj) <= 400.0 {
                            continue;
                        }
                        if is_grade_separated_crossing(course, di, dj) {
                            continue;
                        }
                        let dx = xj - xi;
                        let dz = zj - zi;
                        let dsq = dx * dx + dz * dz;
                        if dsq < HORIZ_LIMIT_SQ {
                            let dy = (yj - yi).abs();
                            if dy < MIN_VERTICAL_M
                                && worst.is_none_or(|(best_dy, _, _, _)| dy < best_dy)
                            {
                                worst = Some((dy, dsq.sqrt(), di, dj));
                            }
                        }
                    }
                }
            }
        }

        if let Some((dy, horiz, di, dj)) = worst {
            findings.push(LintFinding {
                rule: "visual-stacking",
                severity: Severity::Warning,
                distance_m: Some(di),
                message: format!(
                    "flat close pass between {di:.0} m and {dj:.0} m ({horiz:.0} m horizontal, only {dy:.1} m vertical; want >= 20 m terracing on climbs)"
                ),
            });
        }
    }

    min_clearance
}

/// Rule 10 (`climb-crest-payoff`): sustained climbs (> 120 m net gain) should have at least 60 m
/// of crest/breather (`|grade| <= 3.0%`) before dropping steeper than `-4.0%`.
fn check_climb_crest_payoff(course: &Course, findings: &mut Vec<LintFinding>) {
    let length = course.length_m();
    if length < 200.0 || course.total_ascent_m() <= 120.0 {
        return;
    }

    const STEP_M: f64 = 5.0;
    let steps = (length / STEP_M).ceil() as usize;

    // On closed loops, start scanning from the lowest elevation so a climb wrapping across 0 m
    // is not split in two.
    let mut start_offset_m = 0.0;
    if course.is_closed() {
        let mut min_y = f32::INFINITY;
        for i in 0..steps {
            let d = i as f64 * STEP_M;
            let y = course.elevation_at(d);
            if y < min_y {
                min_y = y;
                start_offset_m = d;
            }
        }
    }

    let mut low_y = f64::from(course.elevation_at(start_offset_m));
    let mut peak_y = low_y;
    let mut peak_d = start_offset_m;
    let mut checked_peaks: Vec<f64> = Vec::new();

    for i in 1..=steps {
        let raw_d = start_offset_m + i as f64 * STEP_M;
        let d = if course.is_closed() {
            raw_d.rem_euclid(length)
        } else {
            raw_d.min(length)
        };
        let y = f64::from(course.elevation_at(d));

        if y > peak_y {
            peak_y = y;
            peak_d = d;
        } else if peak_y - y >= 25.0 {
            let gain = peak_y - low_y;
            if gain > 120.0
                && !checked_peaks
                    .iter()
                    .any(|&prev| along_track_gap(course, prev, peak_d) < 300.0)
            {
                checked_peaks.push(peak_d);
                check_summit_breather(course, peak_d, gain, findings);
            }
            low_y = y;
            peak_y = y;
            peak_d = d;
        }
        if y < low_y {
            low_y = y;
            peak_y = y;
            peak_d = d;
        }
    }
}

fn check_summit_breather(
    course: &Course,
    peak_d: f64,
    gain_m: f64,
    findings: &mut Vec<LintFinding>,
) {
    const CREST_GRADE_PCT: f32 = 3.0;
    const DROP_GRADE_PCT: f32 = -4.0;
    const MIN_BREATHER_M: f64 = 60.0;
    let length = course.length_m();

    // Measure contiguous |grade| <= 3.0% crest straddling the summit before grade drops < -4.0%.
    let mut bwd = 0.0;
    while bwd < 250.0 {
        let d = peak_d - (bwd + 1.0);
        if !course.is_closed() && d < 0.0 {
            break;
        }
        if course.grade_pct_at(d).abs() <= CREST_GRADE_PCT {
            bwd += 1.0;
        } else {
            break;
        }
    }

    let mut fwd_crest = 0.0;
    let mut saw_drop = false;
    let mut walk = 0.0;
    while walk < 500.0 {
        walk += 1.0;
        let d = peak_d + walk;
        if !course.is_closed() && d > length {
            break;
        }
        let g = course.grade_pct_at(d);
        if g < DROP_GRADE_PCT {
            saw_drop = true;
            break;
        }
        if g.abs() <= CREST_GRADE_PCT {
            fwd_crest += 1.0;
        }
    }

    let total_crest = bwd + fwd_crest;
    let has_summit_landmark = course
        .landmarks()
        .iter()
        .any(|lm| along_track_gap(course, course.landmark_distance(lm), peak_d) <= 120.0);
    if saw_drop && total_crest < MIN_BREATHER_M && !has_summit_landmark {
        findings.push(LintFinding {
            rule: "climb-crest-payoff",
            severity: Severity::Warning,
            distance_m: Some(peak_d),
            message: format!(
                "sustained climb (+{gain_m:.0} m) crests with only {total_crest:.0} m of |grade| <= 3% breather before dropping below -4% (want >= {MIN_BREATHER_M:.0} m)"
            ),
        });
    }
}

#[cfg(test)]
mod tests {
    use std::f64::consts::{FRAC_PI_2, PI, TAU};
    use std::str::FromStr;

    use serde_json::{Value, json};

    use super::*;

    fn sample_arc_end(x: f64, z: f64, heading: f64, radius: f64, angle: f64) -> (f64, f64, f64) {
        let dir = if angle >= 0.0 { 1.0 } else { -1.0 };
        let normal = heading + dir * FRAC_PI_2;
        let cx = x + radius * normal.cos();
        let cz = z + radius * normal.sin();
        let a = heading - dir * FRAC_PI_2 + angle;
        (
            cx + radius * a.cos(),
            cz + radius * a.sin(),
            heading + angle,
        )
    }

    #[derive(Clone, Copy)]
    enum TestStep {
        Line(f64),
        Arc(f64, f64), // radius_m, angle_deg
        ClosureA,
        ClosureB,
    }

    fn build_closed_course(
        name: &str,
        theme: &str,
        steps: &[TestStep],
        wave_amp_pct: f64,
        wave_cycles: u32,
        flat_start_m: f64,
    ) -> Course {
        let trace = |la: f64, lb: f64| -> (Vec<Value>, f64, f64, f64, f64, f64, f64) {
            let mut x: f64 = 0.0;
            let mut z: f64 = 0.0;
            let mut h: f64 = 0.0;
            let mut s: f64 = 0.0;
            let mut ha: f64 = 0.0;
            let mut hb: f64 = 0.0;
            let mut segs = Vec::new();
            for &step in steps {
                match step {
                    TestStep::Line(len) => {
                        segs.push(json!({"type": "line", "length_m": len}));
                        x += len * h.cos();
                        z += len * h.sin();
                        s += len;
                    }
                    TestStep::ClosureA => {
                        ha = h;
                        segs.push(json!({"type": "line", "length_m": la}));
                        x += la * h.cos();
                        z += la * h.sin();
                        s += la;
                    }
                    TestStep::ClosureB => {
                        hb = h;
                        segs.push(json!({"type": "line", "length_m": lb}));
                        x += lb * h.cos();
                        z += lb * h.sin();
                        s += lb;
                    }
                    TestStep::Arc(radius, deg) => {
                        let angle = deg.to_radians();
                        segs.push(json!({"type": "arc", "radius_m": radius, "angle_rad": angle}));
                        let (nx, nz, nh) = sample_arc_end(x, z, h, radius, angle);
                        x = nx;
                        z = nz;
                        h = nh;
                        s += radius * angle.abs();
                    }
                }
            }
            (segs, s, x, z, h, ha, hb)
        };

        let (_, _, ex, ez, eh, ha, hb) = trace(0.0, 0.0);
        assert!(angle_diff(eh, 0.0).abs() < 1e-6, "heading err {eh}");
        let det = ha.cos() * hb.sin() - ha.sin() * hb.cos();
        assert!(det.abs() > 0.2, "ill-conditioned det {det}");
        let la = (-ex * hb.sin() + ez * hb.cos()) / det;
        let lb = (ha.cos() * (-ez) - ha.sin() * (-ex)) / det;
        assert!(la > 20.0 && lb > 20.0, "closure lengths la={la}, lb={lb}");

        let (segs, total_h, fx, fz, _, _, _) = trace(la, lb);
        assert!(fx.hypot(fz) < 1e-5, "gap {}", fx.hypot(fz));

        let grade = if wave_amp_pct.abs() < 1e-6 {
            vec![json!({"type": "hold", "length_m": total_h, "grade_pct": 0.0})]
        } else {
            let flat = flat_start_m.min(total_h * 0.25);
            vec![
                json!({"type": "hold", "length_m": flat, "grade_pct": 0.0}),
                json!({
                    "type": "wave",
                    "length_m": total_h - flat,
                    "amplitude_pct": wave_amp_pct,
                    "cycles": wave_cycles,
                }),
            ]
        };

        let doc = json!({
            "name": name,
            "theme": theme,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": segs,
            "grade": grade,
        });
        Course::from_str(&doc.to_string()).expect("synthetic course parses")
    }

    #[test]
    fn single_sign_convex_polygon_triggers_turn_balance_error() {
        let r = 100.0;
        let arc_len = r * FRAC_PI_2;
        let total = 2.0 * (600.0 + 400.0) + 4.0 * arc_len;
        let doc = json!({
            "name": "Convex Box",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 600.0},
                {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
                {"type": "line", "length_m": 600.0},
                {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2}
            ],
            "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&doc.to_string()).expect("convex box");
        let report = lint_course(&course);
        assert!(!report.is_ok());
        assert_eq!(report.metrics.minority_turn_fraction, 0.0);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "turn-balance" && f.severity == Severity::Error),
            "expected turn-balance error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn parallel_comb_ladder_triggers_anti_comb_error() {
        // 4 alternating 180-deg R=60 m hairpins separated by 300 m parallel straights,
        // closed cleanly on the left side.
        let r_hp = 60.0;
        let segs = vec![
            json!({"type": "line", "length_m": 300.0}),
            json!({"type": "arc", "radius_m": r_hp, "angle_rad": PI}),
            json!({"type": "line", "length_m": 300.0}),
            json!({"type": "arc", "radius_m": r_hp, "angle_rad": -PI}),
            json!({"type": "line", "length_m": 300.0}),
            json!({"type": "arc", "radius_m": r_hp, "angle_rad": PI}),
            json!({"type": "line", "length_m": 300.0}),
            json!({"type": "arc", "radius_m": r_hp, "angle_rad": -PI}),
            json!({"type": "arc", "radius_m": 120.0, "angle_rad": FRAC_PI_2}),
            json!({"type": "arc", "radius_m": 120.0, "angle_rad": FRAC_PI_2}),
            json!({"type": "line", "length_m": 200.0}),
            json!({"type": "arc", "radius_m": 360.0, "angle_rad": PI}),
            json!({"type": "line", "length_m": 200.0}),
        ];
        let total_h = 4.0 * 300.0 + 4.0 * r_hp * PI + 2.0 * 120.0 * FRAC_PI_2 + 400.0 + 360.0 * PI;
        let doc = json!({
            "name": "Switchback Comb",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": segs,
            "grade": [{"type": "hold", "length_m": total_h, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&doc.to_string()).expect("comb loop");
        let report = lint_course(&course);
        assert!(!report.is_ok());
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "anti-comb" && f.severity == Severity::Error),
            "expected anti-comb error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn steep_descent_into_tight_corner_triggers_grade_curvature_error() {
        let arc_len = 40.0 * FRAC_PI_2;
        let doc = json!({
            "name": "Blind Plunge",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 300.0},
                {"type": "arc", "radius_m": 40.0, "angle_rad": FRAC_PI_2},
                {"type": "line", "length_m": 200.0}
            ],
            "grade": [
                {"type": "hold", "length_m": 300.0, "grade_pct": -8.5},
                {"type": "hold", "length_m": arc_len, "grade_pct": -8.5},
                {"type": "hold", "length_m": 200.0, "grade_pct": -2.0}
            ]
        });
        let course = Course::from_str(&doc.to_string()).expect("blind plunge");
        let report = lint_course(&course);
        assert!(!report.is_ok());
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "grade-curvature" && f.severity == Severity::Error),
            "expected grade-curvature error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn compound_eased_organic_loop_passes_cleanly() {
        // Total turn sum = +360 deg:
        //   +45 - 60 + 35 + (25 + 80 + 25) - 55 + 90 + 75 - 40 + 140 = +360 deg
        //   Left = 45 + 35 + 130 + 90 + 75 + 140 = 515 deg; Right = 60 + 55 + 40 = 155 deg
        //   Minority = 155 / 670 = 23.1% (>= 22%)
        //   Tight R=80 m corner is flanked by R=200 m easement arcs on both entry and exit!
        //   Heading at ClosureA: 0 + 45 - 60 + 35 + 130 - 55 = +95 deg (nearly North)
        //   Heading at ClosureB: 95 + 90 = +185 deg (nearly West, orthogonal to ClosureA!)
        let steps = [
            TestStep::Line(240.0),
            TestStep::Arc(220.0, 45.0),
            TestStep::Line(180.0),
            TestStep::Arc(190.0, -60.0),
            TestStep::Line(360.0),
            TestStep::Arc(240.0, 35.0),
            TestStep::Line(140.0),
            // Compound-eased tight corner: 200 m -> 80 m -> 200 m (same sign)
            TestStep::Arc(200.0, 25.0),
            TestStep::Arc(80.0, 80.0),
            TestStep::Arc(200.0, 25.0),
            TestStep::Line(280.0),
            TestStep::Arc(210.0, -55.0),
            TestStep::ClosureA,
            TestStep::Arc(240.0, 90.0),
            TestStep::ClosureB,
            TestStep::Arc(230.0, 75.0),
            TestStep::Line(210.0),
            TestStep::Arc(260.0, -40.0),
            TestStep::Line(420.0),
            TestStep::Arc(220.0, 140.0),
            TestStep::Line(160.0),
        ];
        let course = build_closed_course("Organic Loop", "alpine", &steps, 3.0, 12, 220.0);
        let report = lint_course(&course);
        assert!(
            report.is_ok(),
            "expected zero errors, got:\n{}",
            report.format_summary()
        );
        assert!(
            !report.findings.iter().any(|f| f.rule == "corner-easement"),
            "expected zero corner-easement warnings, got {:?}",
            report.findings
        );
        assert!(report.metrics.min_radius_m <= 80.1);
        assert!(report.metrics.minority_turn_fraction >= 0.22);
    }

    #[test]
    fn shipped_theme_straight_caps_match_theme_pack() {
        assert_eq!(biome_max_straight_m("alpine"), 950.0);
        assert_eq!(biome_max_straight_m("desert"), 2_500.0);
        assert_eq!(biome_max_straight_m("farmland"), 2_500.0);
        assert_eq!(biome_max_straight_m("jungle"), 1_500.0);
        assert_eq!(biome_max_straight_m("missing_biome"), 1_500.0);
        assert_eq!(MISSING_THEME_MAX_STRAIGHT_M, 1_500.0);
    }

    #[test]
    fn built_in_courses_lint_and_report_expected_metrics() {
        let pass = lint_course(&Course::penguin_pass());
        assert_eq!(pass.course_name, "Penguin Pass");
        assert!((pass.metrics.length_m - 16_500.0).abs() < 20.0);
        assert!(pass.metrics.total_ascent_m > 300.0);
        assert!(pass.metrics.sim_lap_time_s > 3_000.0);
        assert!(pass.metrics.minority_turn_fraction > 0.30);
        assert!(pass.metrics.max_straight_m <= 400.0);
        assert!((pass.metrics.min_radius_m - 68.0).abs() < 0.5);
        assert!(pass.metrics.min_clearance_m > 120.0);
        assert!(pass.is_ok(), "{}", pass.format_summary());
        assert_eq!(pass.warning_count(), 0, "{}", pass.format_summary());
        assert_eq!(pass.metrics.crossings_count, 4);
        assert!(!pass.format_summary().is_empty());
        assert!(serde_json::to_string(&pass).is_ok());

        let lonely = lint_course(&Course::lonely_road());
        assert_eq!(lonely.course_name, "Lonely Road");
        assert!(lonely.is_ok(), "{}", lonely.format_summary());
        assert_eq!(lonely.warning_count(), 0, "{}", lonely.format_summary());
        assert!((lonely.metrics.length_m - 18_000.0).abs() < 120.0);
        assert!(lonely.metrics.minority_turn_fraction >= 0.25);
        assert!(lonely.metrics.max_straight_m <= 1_800.0);
        assert_eq!(lonely.metrics.crossings_count, 0);
        assert!(lonely.metrics.sim_lap_time_s > 1_500.0);
        assert!(!lonely.format_summary().is_empty());
        assert!(serde_json::to_string(&lonely).is_ok());
    }

    #[test]
    fn crossing_on_steep_or_curved_deck_triggers_error() {
        let r = 80.0;
        let len = r * TAU;
        let doc = json!({
            "name": "Bad Bridge",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
            "grade": [{"type": "hold", "length_m": len, "grade_pct": 0.0}],
            "crossings": [{
                "start_m": 20.0,
                "length_m": 30.0,
                "drop_m": 4.0,
                "surface": "wooden-boards"
            }]
        });
        let course = Course::from_str(&doc.to_string()).expect("bad bridge");
        let report = lint_course(&course);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "crossing-deck" && f.severity == Severity::Error),
            "expected crossing-deck error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn steep_start_line_triggers_start_flat_error() {
        let r = 80.0;
        let len = r * TAU;
        let doc = json!({
            "name": "Sloped Start",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
            "grade": [{
                "type": "wave",
                "length_m": len,
                "amplitude_pct": 6.0,
                "cycles": 1
            }]
        });
        let course = Course::from_str(&doc.to_string()).expect("sloped start");
        let report = lint_course(&course);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "start-flat" && f.severity == Severity::Error),
            "expected start-flat error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn knife_edge_summit_triggers_climb_crest_payoff_warning() {
        let doc = json!({
            "name": "Knife Edge",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 3_636.0}],
            "grade": [
                {"type": "hold", "length_m": 1_800.0, "grade_pct": 8.0},
                {"type": "smooth", "length_m": 36.0, "to_grade_pct": -8.0},
                {"type": "hold", "length_m": 1_800.0, "grade_pct": -8.0}
            ]
        });
        let course = Course::from_str(&doc.to_string()).expect("knife edge");
        let report = lint_course(&course);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "climb-crest-payoff" && f.severity == Severity::Warning),
            "expected climb-crest-payoff warning, got {:?}",
            report.findings
        );
    }

    fn figure_eight_crossing_json(peak_grade_pct: f64, rock_tunnel: bool) -> Value {
        let r = 80.0_f64;
        let arc_len = 1.5 * PI * r;
        let half_lap = 2.0 * r + arc_len;
        // Symmetric smooth ramp up over the first half-lap to peak elevation at the
        // upper crossing (`s = half_lap`), then mirrored descent back to 0 m.
        let ramp = 40.0_f64;
        let climb_hold = half_lap - 2.0 * ramp;
        let mut doc = json!({
            "name": "Figure Eight Test",
            "start": {"x": -r, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 2.0 * r},
                {"type": "arc", "radius_m": r, "angle_rad": 1.5 * PI},
                {"type": "line", "length_m": 2.0 * r},
                {"type": "arc", "radius_m": r, "angle_rad": -1.5 * PI}
            ],
            "grade": [
                {"type": "hold", "length_m": r, "grade_pct": 0.0},
                {"type": "smooth", "length_m": ramp, "to_grade_pct": peak_grade_pct},
                {"type": "hold", "length_m": climb_hold - r, "grade_pct": peak_grade_pct},
                {"type": "smooth", "length_m": ramp, "to_grade_pct": 0.0},
                {"type": "hold", "length_m": r, "grade_pct": 0.0},
                {"type": "smooth", "length_m": ramp, "to_grade_pct": -peak_grade_pct},
                {"type": "hold", "length_m": climb_hold - r, "grade_pct": -peak_grade_pct},
                {"type": "smooth", "length_m": ramp, "to_grade_pct": 0.0}
            ]
        });
        if rock_tunnel {
            doc.as_object_mut().unwrap().insert(
                "galleries".to_owned(),
                json!([{
                    "kind": "rock-tunnel",
                    "start_m": r - 35.0,
                    "length_m": 70.0
                }]),
            );
        }
        doc
    }

    #[test]
    fn grade_separated_rock_tunnel_crossing_passes_visual_stacking() {
        let doc = figure_eight_crossing_json(3.5, true);
        let course = Course::from_str(&doc.to_string()).expect("figure-eight rock tunnel");
        let report = lint_course(&course);
        assert!(
            !report
                .findings
                .iter()
                .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
            "expected no visual-stacking error for grade-separated rock tunnel, got {:?}",
            report.findings
        );
    }

    #[test]
    fn flat_pinch_without_rock_tunnel_still_triggers_visual_stacking_error() {
        let doc = figure_eight_crossing_json(0.5, false);
        let course = Course::from_str(&doc.to_string()).expect("flat figure-eight");
        let report = lint_course(&course);
        assert!(report.metrics.min_clearance_m < 25.0);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
            "expected visual-stacking error without grade-separated tunnel, got {:?}",
            report.findings
        );
    }

    #[test]
    fn narrow_hairpin_pinch_triggers_visual_stacking_error() {
        // Two parallel legs 16 m apart (R = 8 m U-turn) violate the 25 m clearance floor.
        let r = 8.0;
        let total = 2.0 * 400.0 + 2.0 * r * PI;
        let doc = json!({
            "name": "Pinched Paperclip",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": r, "angle_rad": PI},
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": r, "angle_rad": PI}
            ],
            "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&doc.to_string()).expect("pinched");
        let report = lint_course(&course);
        assert!(report.metrics.min_clearance_m < 25.0);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
            "expected visual-stacking error, got {:?}",
            report.findings
        );
    }

    #[test]
    fn authored_zones_and_landmarks_register_as_pacing_beats() {
        let base_doc = json!({
            "name": "Flat Straight",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 2_400.0}],
            "grade": [{"type": "hold", "length_m": 2_400.0, "grade_pct": 0.0}]
        });
        let plain = Course::from_str(&base_doc.to_string()).expect("plain straight");
        let plain_report = lint_course(&plain);
        assert!(
            plain_report.metrics.max_dead_stretch_s > 180.0,
            "expected long dead stretch without beats, got {:.1} s",
            plain_report.metrics.max_dead_stretch_s
        );

        let mut with_beats = base_doc.clone();
        with_beats.as_object_mut().unwrap().insert(
            "zones".to_owned(),
            json!([
                {"id": "village", "start_m": 0.0, "end_m": 600.0},
                {"id": "forest", "start_m": 600.0, "end_m": 1_200.0}
            ]),
        );
        with_beats.as_object_mut().unwrap().insert(
            "landmarks".to_owned(),
            json!([
                {"id": "hut", "distance_m": 1_800.0}
            ]),
        );
        let beat_course = Course::from_str(&with_beats.to_string()).expect("beats course");
        let beat_report = lint_course(&beat_course);
        assert!(
            beat_report.metrics.max_dead_stretch_s < 90.0,
            "expected zone & landmark beats to drop dead stretch below 90 s, got {:.1} s",
            beat_report.metrics.max_dead_stretch_s
        );
        assert!(
            !beat_report
                .findings
                .iter()
                .any(|f| f.rule == "ride-time-pacing"),
            "unexpected ride-time-pacing finding: {:?}",
            beat_report.findings
        );
    }

    #[test]
    fn summit_landmark_satisfies_climb_crest_payoff() {
        let doc = json!({
            "name": "Summit Hut",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 3_636.0}],
            "grade": [
                {"type": "hold", "length_m": 1_800.0, "grade_pct": 8.0},
                {"type": "smooth", "length_m": 36.0, "to_grade_pct": -8.0},
                {"type": "hold", "length_m": 1_800.0, "grade_pct": -8.0}
            ],
            "landmarks": [
                {"id": "hut", "distance_m": 1_820.0}
            ]
        });
        let course = Course::from_str(&doc.to_string()).expect("summit hut");
        let report = lint_course(&course);
        assert!(
            !report
                .findings
                .iter()
                .any(|f| f.rule == "climb-crest-payoff"),
            "summit landmark should satisfy climb-crest-payoff, got {:?}",
            report.findings
        );
    }

    #[test]
    fn authored_galleries_register_as_pacing_beats() {
        let base_doc = json!({
            "name": "Gallery Straight",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 2_400.0}],
            "grade": [{"type": "hold", "length_m": 2_400.0, "grade_pct": 0.0}]
        });
        let plain = Course::from_str(&base_doc.to_string()).expect("plain straight");
        let plain_report = lint_course(&plain);
        assert!(plain_report.metrics.max_dead_stretch_s > 180.0);

        let mut with_galleries = base_doc.clone();
        with_galleries.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            json!([
                {"start_m": 600.0, "length_m": 60.0, "kind": "avalanche-gallery", "open_side": "right"},
                {"start_m": 1_260.0, "length_m": 80.0, "kind": "rock-tunnel"},
                {"start_m": 1_850.0, "length_m": 50.0, "kind": "avalanche-gallery", "open_side": "left"}
            ]),
        );
        let gallery_course =
            Course::from_str(&with_galleries.to_string()).expect("gallery straight");
        let report = lint_course(&gallery_course);
        assert!(
            report.metrics.max_dead_stretch_s < 90.0,
            "expected gallery entrance/exit beats to drop dead stretch below 90 s, got {:.1} s",
            report.metrics.max_dead_stretch_s
        );
        assert!(
            !report.findings.iter().any(|f| f.rule == "ride-time-pacing"),
            "unexpected ride-time-pacing finding: {:?}",
            report.findings
        );
    }

    #[test]
    fn unknown_pinned_landmark_id_warns() {
        let r = 80.0;
        let len = r * TAU;
        let doc = json!({
            "name": "Bad Landmark",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
            "grade": [{"type": "hold", "length_m": len, "grade_pct": 0.0}],
            "landmarks": [{
                "id": "unknown_placeholder_id",
                "distance_m": 120.0,
                "side": "right",
                "road_m": 12.0,
                "footprint_m": 10.0,
                "parallel_to_road": false
            }]
        });
        let course = Course::from_str(&doc.to_string()).expect("bad landmark");
        let report = lint_course(&course);
        let finding = report
            .findings
            .iter()
            .find(|f| f.rule == "landmark-id")
            .expect("expected landmark-id finding");
        assert_eq!(finding.severity, Severity::Warning);
        assert!(finding.message.contains("unknown_placeholder_id"));
    }

    #[test]
    fn known_pinned_landmark_composer_and_kit_ids_pass_landmark_id() {
        assert!(is_known_pinned_landmark_id("village"));
        assert!(is_known_pinned_landmark_id("hut"));
        assert!(is_known_pinned_landmark_id("winery"));
        assert!(!is_known_pinned_landmark_id("unknown_placeholder_id"));
    }
}
