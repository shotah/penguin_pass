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

use crate::course::{Course, GalleryKind, RawSegment, RoadFurniture, angle_diff};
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
    check_furniture_runs(course, &mut findings);
    check_signs(course, &mut findings);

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

/// Rule (`furniture-run`): prevent kilometre-long continuous roadside walls or fences.
///
/// Merges contiguous zones that share the same modular barrier furniture (`stone-wall`,
/// `wood-fence`, `parapet`, `pass-bollards`, `timber-rail`, `snow-fence`, or `quay-wall`).
fn check_furniture_runs(course: &Course, findings: &mut Vec<LintFinding>) {
    fn limits(furniture: RoadFurniture) -> Option<(&'static str, f64, f64)> {
        match furniture {
            RoadFurniture::StoneWall => Some(("stone-wall", 350.0, 650.0)),
            RoadFurniture::WoodFence => Some(("wood-fence", 350.0, 650.0)),
            RoadFurniture::Parapet => Some(("parapet", 350.0, 650.0)),
            RoadFurniture::PassBollards => Some(("pass-bollards", 350.0, 650.0)),
            RoadFurniture::TimberRail => Some(("timber-rail", 350.0, 650.0)),
            RoadFurniture::SnowFence => Some(("snow-fence", 350.0, 650.0)),
            RoadFurniture::QuayWall => Some(("quay-wall", 550.0, 900.0)),
            RoadFurniture::None
            | RoadFurniture::Guardrail
            | RoadFurniture::TownLamps
            | RoadFurniture::SnowPoles
            | RoadFurniture::PavedStreet => None,
        }
    }

    let mut runs: Vec<(RoadFurniture, f64, f64)> = Vec::new();
    for zone in course.zones() {
        if limits(zone.furniture).is_none() {
            continue;
        }
        if let Some(last) = runs.last_mut()
            && last.0 == zone.furniture
            && (zone.start_m - last.2).abs() <= 1.0
        {
            last.2 = last.2.max(zone.end_m);
        } else {
            runs.push((zone.furniture, zone.start_m, zone.end_m));
        }
    }

    for (furniture, start_m, end_m) in runs {
        let Some((label, warn_m, err_m)) = limits(furniture) else {
            continue;
        };
        let len_m = (end_m - start_m).max(0.0);
        if len_m > err_m {
            findings.push(LintFinding {
                rule: "furniture-run",
                severity: Severity::Error,
                distance_m: Some(start_m),
                message: format!(
                    "continuous {label} run is {len_m:.0} m ({start_m:.0}..{end_m:.0} m); keep runs <= {warn_m:.0} m (hard limit {err_m:.0} m) so the road stays open"
                ),
            });
        } else if len_m > warn_m {
            findings.push(LintFinding {
                rule: "furniture-run",
                severity: Severity::Warning,
                distance_m: Some(start_m),
                message: format!(
                    "continuous {label} run is {len_m:.0} m ({start_m:.0}..{end_m:.0} m); target <= {warn_m:.0} m to avoid a walled-in corridor"
                ),
            });
        }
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

/// Read `lint.max_straight_m` from the shipped or on-disk theme pack when
/// [`pp_theme::Theme::from_stem`] succeeds; otherwise [`MISSING_THEME_MAX_STRAIGHT_M`].
fn biome_max_straight_m(theme: &str) -> f64 {
    pp_theme::Theme::from_stem(theme)
        .map(|parsed| f64::from(parsed.lint.max_straight_m))
        .unwrap_or(MISSING_THEME_MAX_STRAIGHT_M)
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

fn effective_sign_road_m(course: &Course, road_m: Option<f32>) -> f32 {
    road_m.unwrap_or(if course.is_trail() { 4.2 } else { 4.5 })
}

fn check_signs(course: &Course, findings: &mut Vec<LintFinding>) {
    let signs = course.signs();
    if signs.is_empty() {
        return;
    }

    for sign in signs {
        let road_m = effective_sign_road_m(course, sign.road_m);
        if road_m - 1.2 < 2.4 {
            findings.push(LintFinding {
                rule: "sign-road-clearance",
                severity: Severity::Error,
                distance_m: Some(sign.distance_m),
                message: format!(
                    "sign at {0:.1} m has road_m {road_m:.1} m; footprint encroaches on the 2.4 m carriageway (need road_m >= 3.6)",
                    sign.distance_m
                ),
            });
        }

        for crossing in course.crossings() {
            let start = course.crossing_travel_start(crossing);
            if distance_in_travel_span(course, sign.distance_m, start, crossing.length_m, 15.0) {
                findings.push(LintFinding {
                    rule: "sign-crossing",
                    severity: Severity::Warning,
                    distance_m: Some(sign.distance_m),
                    message: format!(
                        "sign at {0:.1} m is within 15.0 m of a bridge crossing and will be skipped at runtime",
                        sign.distance_m
                    ),
                });
                break;
            }
        }

        let title_len = sign.title.chars().count();
        let subtitle_len = sign.subtitle.as_deref().map_or(0, |s| s.chars().count());
        if title_len + subtitle_len > 48 {
            findings.push(LintFinding {
                rule: "sign-copy-length",
                severity: Severity::Warning,
                distance_m: Some(sign.distance_m),
                message: format!(
                    "sign at {0:.1} m title+subtitle is {combined} characters (limit 48 for glanceable copy)",
                    sign.distance_m,
                    combined = title_len + subtitle_len
                ),
            });
        }
    }

    for i in 0..signs.len() {
        for j in (i + 1)..signs.len() {
            if signs[i].side != signs[j].side {
                continue;
            }
            let gap = along_track_gap(course, signs[i].distance_m, signs[j].distance_m);
            if gap < 25.0 {
                findings.push(LintFinding {
                    rule: "sign-crowding",
                    severity: Severity::Warning,
                    distance_m: Some(signs[i].distance_m),
                    message: format!(
                        "signs on the {:?} side at {:.1} m and {:.1} m are {:.1} m apart (limit 25.0 m)",
                        signs[i].side, signs[i].distance_m, signs[j].distance_m, gap
                    ),
                });
            }
        }
    }
}

#[cfg(test)]
#[path = "lint_tests.rs"]
mod tests;
