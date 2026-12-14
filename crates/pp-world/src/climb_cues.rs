//! Deterministic climb micro-goal cues: numbered hairpin signs, summit
//! distance countdowns, and high-value climb cheering spots.
//!
//! This module does not depend on Godot or `pp-segments`. Callers pass
//! travel-direction climb spans `(start_m, end_m)` (or derive them with
//! [`sustained_climb_spans`]) and [`plan_climb_cues`] returns sorted,
//! deduplicated roadside cues along the course.

use std::f64::consts::PI;

use pp_course::{Course, NamedSegmentKind};

/// Minimum climb span length for any climb micro-goal cue, in metres.
const MIN_CLIMB_SPAN_M: f64 = 800.0;
/// Minimum climb span length for summit countdown markers, in metres.
const MIN_COUNTDOWN_CLIMB_M: f64 = 1_200.0;
/// Minimum climb span length for the final 250 m summit approach cheer pocket.
const MIN_SUMMIT_APPROACH_CLIMB_M: f64 = 2_000.0;

/// Spacing between heading samples for hairpin detection, in metres.
const HAIRPIN_STEP_M: f64 = 5.0;
/// Sliding window length over which heading change is integrated, in metres.
const HAIRPIN_WINDOW_M: f64 = 150.0;
/// Minimum integrated heading change to qualify as a numbered hairpin (85 deg).
const HAIRPIN_MIN_RAD: f64 = 85.0 * PI / 180.0;
/// Minimum separation between consecutive hairpin apexes along a climb, in metres.
const HAIRPIN_MIN_SEP_M: f64 = 180.0;
/// Lead distance before a hairpin apex where the sign stands, in metres.
const HAIRPIN_LEAD_M: f64 = 25.0;

/// Remaining distances before the crest where summit countdowns are placed.
const COUNTDOWN_MARKS_M: [u32; 3] = [2_000, 1_000, 500];
/// Minimum distance after climb start for a summit countdown sign, in metres.
const COUNTDOWN_START_MARGIN_M: f64 = 200.0;
/// Minimum distance before climb end for a summit countdown sign, in metres.
const COUNTDOWN_END_MARGIN_M: f64 = 150.0;

/// Window length for locating the steepest sustained kick, in metres.
const KICK_WINDOW_M: f64 = 120.0;
/// Step between sustained kick windows, in metres.
const KICK_STEP_M: f64 = 10.0;
/// Minimum mean grade over [`KICK_WINDOW_M`] to place a steep-kick cheer marker.
const KICK_MIN_GRADE_PCT: f64 = 8.0;
/// Distance before the crest for the final summit approach cheer marker, in metres.
const SUMMIT_APPROACH_OFFSET_M: f64 = 250.0;

/// Minimum separation between any two emitted climb cues, in metres.
const DEDUP_DISTANCE_M: f64 = 45.0;

/// Threshold above which a local right turn moves a non-hairpin sign to the left
/// shoulder (outside of the bend).
const OUTSIDE_BEND_THRESHOLD_RAD: f64 = 30.0 * PI / 180.0;

/// Kind of roadside micro-goal cue along a sustained climb.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ClimbCueKind {
    /// Numbered sharp hairpin sign placed ahead of the apex on the outside of the bend.
    Hairpin {
        /// 1-based sequence number along this climb.
        number: u32,
        /// Total number of hairpins detected on this climb.
        total: u32,
        /// Rounded elevation at the hairpin apex, in metres.
        elevation_m: i32,
    },
    /// Distance-to-summit countdown marker before the crest of a long climb.
    SummitCountdown {
        /// Remaining distance to the climb finish, in metres.
        remaining_m: u32,
    },
    /// High-value climb cheering location (steepest sustained kick or final summit approach).
    KickCheer,
}

/// One planned roadside climb cue in the active direction of travel.
#[derive(Debug, Clone, PartialEq)]
pub struct ClimbCue {
    /// Distance along the 3D centerline in metres.
    pub distance_m: f64,
    /// Micro-goal cue category and metadata.
    pub kind: ClimbCueKind,
    /// Crisp uppercase rider-facing sign label.
    pub label: String,
    /// `true` for the rider's right shoulder (`+right`), `false` for the left (`-right`).
    pub outside_right: bool,
}

/// Extract sustained uphill climb spans `(start_m, end_m)` in the active
/// direction of travel for callers without a precomputed segment list.
///
/// Uses authored `named_segments` climbs when present and uphill in the active
/// direction (`gain > 5 m`, length `>= 800 m`), otherwise scans the grade
/// profile for sustained `>= 2.5%` climbs (`>= 800 m`, mean grade `>= 3.0%`).
#[must_use]
pub fn sustained_climb_spans(course: &Course) -> Vec<(f64, f64)> {
    let lap = course.length_m();
    if !lap.is_finite() || lap < MIN_CLIMB_SPAN_M {
        return Vec::new();
    }
    let reversed = course.is_reversed();
    if !course.named_segments().is_empty() {
        let mut authored = Vec::new();
        for seg in course.named_segments() {
            if seg.kind != NamedSegmentKind::Climb {
                continue;
            }
            let (start_m, end_m) = if !reversed {
                (seg.start_m, seg.end_m)
            } else if seg.start_m < seg.end_m {
                (
                    (lap - seg.end_m).clamp(0.0, lap),
                    (lap - seg.start_m).clamp(0.0, lap),
                )
            } else {
                (
                    (lap - seg.end_m).rem_euclid(lap),
                    (lap - seg.start_m).rem_euclid(lap),
                )
            };
            let len = span_len(start_m, end_m, lap, course.is_closed());
            let gain =
                f64::from(course.elevation_at(end_m)) - f64::from(course.elevation_at(start_m));
            if len >= MIN_CLIMB_SPAN_M && gain > 5.0 {
                authored.push((start_m, end_m));
            }
        }
        if !authored.is_empty() || !reversed {
            authored.sort_by(|a, b| a.0.total_cmp(&b.0));
            return authored;
        }
    }

    scan_sustained_climbs(course, lap)
}

/// Plan deterministic climb micro-goal cues along `climb_spans` on `course`.
///
/// For each climb span `(start_m, end_m)` at least 800 m long:
/// - **Numbered hairpin signs** mark bends with `>= 85°` heading change over a
///   150 m window (separated by `>= 180 m`), placed 25 m before each apex on the
///   outside of the bend.
/// - **Summit countdown markers** mark 2 km, 1 km, and 500 m remaining on climbs
///   at least 1,200 m long when strictly inside `(start_m + 200 m)..(end_m - 150 m)`.
/// - **Climb kick cheer markers** mark the steepest sustained `>= 8.0%` kick and
///   the final 250 m summit approach on climbs at least 2,000 m long.
///
/// Returned cues are sorted by [`ClimbCue::distance_m`] and deduplicated when
/// two cues land within 45 m (keeping higher-priority cues: hairpins first,
/// then summit countdowns, then kick cheers).
#[must_use]
pub fn plan_climb_cues(course: &Course, climb_spans: &[(f64, f64)]) -> Vec<ClimbCue> {
    let lap = course.length_m();
    if !lap.is_finite() || lap < MIN_CLIMB_SPAN_M || climb_spans.is_empty() {
        return Vec::new();
    }
    let closed = course.is_closed();
    let mut raw = Vec::new();

    for &(start_m, end_m) in climb_spans {
        if !start_m.is_finite() || !end_m.is_finite() {
            continue;
        }
        let len = span_len(start_m, end_m, lap, closed);
        if len < MIN_CLIMB_SPAN_M {
            continue;
        }
        plan_hairpins(course, start_m, len, lap, closed, &mut raw);
        plan_countdowns(course, start_m, len, lap, closed, &mut raw);
        plan_kick_cheers(course, start_m, len, lap, closed, &mut raw);
    }

    dedup_and_sort(raw, lap, closed)
}

fn plan_hairpins(
    course: &Course,
    start_m: f64,
    len_m: f64,
    lap: f64,
    closed: bool,
    out: &mut Vec<ClimbCue>,
) {
    let half_steps = (HAIRPIN_WINDOW_M * 0.5 / HAIRPIN_STEP_M).round() as usize;
    let window_steps = half_steps * 2;
    let span_steps = (len_m / HAIRPIN_STEP_M).floor() as usize;
    if span_steps < 4 {
        return;
    }

    // Sample unit horizontal tangents from -half_window to len_m + half_window.
    let sample_count = span_steps + window_steps + 1;
    let mut tangents = Vec::with_capacity(sample_count);
    for idx in 0..sample_count {
        let rel_m = (idx as f64 - half_steps as f64) * HAIRPIN_STEP_M;
        let dist = wrap_or_clamp(start_m + rel_m, lap, closed);
        tangents.push(horizontal_unit_tangent(course, dist));
    }

    // Cumulative signed turning angle between adjacent samples (+ = right, - = left).
    let mut prefix = Vec::with_capacity(sample_count);
    prefix.push(0.0_f64);
    for pair in tangents.windows(2) {
        let prev = *prefix.last().expect("seeded with zero");
        prefix.push(prev + signed_turn_rad(pair[0], pair[1]));
    }

    // Integrated turning angle over the 150 m window centered at each span sample.
    let mut turns = Vec::with_capacity(span_steps + 1);
    for s in 0..=span_steps {
        turns.push(prefix[s + window_steps] - prefix[s]);
    }

    let min_idx = (30.0 / HAIRPIN_STEP_M).ceil() as usize;
    let max_idx = ((len_m - 40.0).max(0.0) / HAIRPIN_STEP_M).floor() as usize;
    if max_idx <= min_idx {
        return;
    }

    // Collect local peaks of |turn| >= HAIRPIN_MIN_RAD.
    let mut candidates: Vec<(usize, f64)> = Vec::new();
    let mut idx = min_idx;
    while idx <= max_idx {
        let val = turns[idx].abs();
        if val < HAIRPIN_MIN_RAD {
            idx += 1;
            continue;
        }
        // Collapse flat plateaus into their midpoint.
        let mut end = idx;
        while end < max_idx && (turns[end + 1].abs() - val).abs() <= 1.0e-9 {
            end += 1;
        }
        let left_ok = idx == min_idx || val >= turns[idx - 1].abs() - 1.0e-9;
        let right_ok = end == max_idx || val >= turns[end + 1].abs() - 1.0e-9;
        if left_ok && right_ok {
            let mid = (idx + end) / 2;
            candidates.push((mid, turns[mid]));
        }
        idx = end + 1;
    }

    // Greedy sharpest-first suppression with HAIRPIN_MIN_SEP_M separation.
    candidates.sort_by(|a, b| b.1.abs().total_cmp(&a.1.abs()).then_with(|| a.0.cmp(&b.0)));
    let mut accepted: Vec<(f64, f64)> = Vec::new();
    for (sample_idx, signed_rad) in candidates {
        let apex_offset = sample_idx as f64 * HAIRPIN_STEP_M;
        if accepted
            .iter()
            .all(|&(other_offset, _)| (apex_offset - other_offset).abs() >= HAIRPIN_MIN_SEP_M)
        {
            accepted.push((apex_offset, signed_rad));
        }
    }

    accepted.sort_by(|a, b| a.0.total_cmp(&b.0));
    let total = accepted.len() as u32;
    for (i, &(apex_offset, signed_rad)) in accepted.iter().enumerate() {
        let number = (i + 1) as u32;
        let cue_offset = (apex_offset - HAIRPIN_LEAD_M).max(30.0);
        let distance_m = wrap_or_clamp(start_m + cue_offset, lap, closed);
        let apex_dist = wrap_or_clamp(start_m + apex_offset, lap, closed);
        let elevation_m = course.elevation_at(apex_dist).round() as i32;
        // signed_rad > 0 turns right (outside is left => false);
        // signed_rad < 0 turns left (outside is right => true).
        let outside_right = signed_rad < 0.0;
        let label = format!("HAIRPIN {number}/{total}\n{elevation_m} M");
        out.push(ClimbCue {
            distance_m,
            kind: ClimbCueKind::Hairpin {
                number,
                total,
                elevation_m,
            },
            label,
            outside_right,
        });
    }
}

fn plan_countdowns(
    course: &Course,
    start_m: f64,
    len_m: f64,
    lap: f64,
    closed: bool,
    out: &mut Vec<ClimbCue>,
) {
    if len_m < MIN_COUNTDOWN_CLIMB_M {
        return;
    }
    let max_offset = len_m - COUNTDOWN_END_MARGIN_M;
    for &remaining_m in &COUNTDOWN_MARKS_M {
        let offset = len_m - f64::from(remaining_m);
        if offset > COUNTDOWN_START_MARGIN_M && offset < max_offset {
            let distance_m = wrap_or_clamp(start_m + offset, lap, closed);
            let label = match remaining_m {
                2_000 => "2 KM TO SUMMIT".to_owned(),
                1_000 => "1 KM TO SUMMIT".to_owned(),
                500 => "500 M TO SUMMIT".to_owned(),
                other => format!("{other} M TO SUMMIT"),
            };
            let outside_right = default_outside_right(course, distance_m, lap, closed);
            out.push(ClimbCue {
                distance_m,
                kind: ClimbCueKind::SummitCountdown { remaining_m },
                label,
                outside_right,
            });
        }
    }
}

fn plan_kick_cheers(
    course: &Course,
    start_m: f64,
    len_m: f64,
    lap: f64,
    closed: bool,
    out: &mut Vec<ClimbCue>,
) {
    // 1. Steepest sustained kick (>= 8.0% mean grade over KICK_WINDOW_M).
    let half = KICK_WINDOW_M * 0.5;
    let scan_start = 100.0_f64.max(half);
    let scan_end = (len_m - 150.0).min(len_m - half);
    if scan_end > scan_start {
        let mut best: Option<(f64, f64)> = None;
        let mut offset = scan_start;
        while offset <= scan_end {
            let mean_grade =
                window_mean_grade(course, start_m + offset, KICK_WINDOW_M, lap, closed);
            let better = match best {
                None => true,
                Some((_, prev_grade)) => mean_grade > prev_grade + 1.0e-6,
            };
            if better {
                best = Some((offset, mean_grade));
            }
            offset += KICK_STEP_M;
        }
        if let Some((kick_offset, kick_grade)) = best
            && kick_grade >= KICK_MIN_GRADE_PCT
        {
            let distance_m = wrap_or_clamp(start_m + kick_offset, lap, closed);
            out.push(ClimbCue {
                distance_m,
                kind: ClimbCueKind::KickCheer,
                label: "STEEP KICK".to_owned(),
                outside_right: default_outside_right(course, distance_m, lap, closed),
            });
        }
    }

    // 2. Final 250 m summit approach on long climbs (>= 2,000 m).
    if len_m >= MIN_SUMMIT_APPROACH_CLIMB_M {
        let approach_offset = len_m - SUMMIT_APPROACH_OFFSET_M;
        let distance_m = wrap_or_clamp(start_m + approach_offset, lap, closed);
        out.push(ClimbCue {
            distance_m,
            kind: ClimbCueKind::KickCheer,
            label: "SUMMIT APPROACH".to_owned(),
            outside_right: default_outside_right(course, distance_m, lap, closed),
        });
    }
}

fn cue_priority(kind: &ClimbCueKind) -> u8 {
    match kind {
        ClimbCueKind::Hairpin { .. } => 3,
        ClimbCueKind::SummitCountdown { .. } => 2,
        ClimbCueKind::KickCheer => 1,
    }
}

fn dedup_and_sort(mut cues: Vec<ClimbCue>, lap: f64, closed: bool) -> Vec<ClimbCue> {
    cues.sort_by(|a, b| {
        cue_priority(&b.kind)
            .cmp(&cue_priority(&a.kind))
            .then_with(|| a.distance_m.total_cmp(&b.distance_m))
    });
    let mut kept: Vec<ClimbCue> = Vec::with_capacity(cues.len());
    for cue in cues {
        let too_close = kept.iter().any(|existing| {
            along_distance(cue.distance_m, existing.distance_m, lap, closed) < DEDUP_DISTANCE_M
        });
        if !too_close {
            kept.push(cue);
        }
    }
    kept.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
    kept
}

fn scan_sustained_climbs(course: &Course, lap: f64) -> Vec<(f64, f64)> {
    const STEP_M: f64 = 10.0;
    const BODY_GRADE_PCT: f64 = 2.5;
    const MAX_DIP_STEPS: usize = 8;
    const MAX_BREATHER_STEPS: usize = 15;

    let n = (lap / STEP_M).floor() as usize;
    if n == 0 {
        return Vec::new();
    }
    let grades: Vec<f64> = (0..n)
        .map(|i| f64::from(course.grade_pct_at(i as f64 * STEP_M)))
        .collect();

    let mut spans = Vec::new();
    let mut i = 0usize;
    while i < n {
        if grades[i] < BODY_GRADE_PCT {
            i += 1;
            continue;
        }
        let start_idx = i;
        let mut last_idx = i;
        let mut dip = 0usize;
        let mut breather = 0usize;
        let mut cursor = i + 1;
        while cursor < n {
            let g = grades[cursor];
            if g >= BODY_GRADE_PCT {
                dip = 0;
                breather = 0;
                last_idx = cursor;
            } else if g >= 0.0 {
                breather += 1;
                dip = 0;
                if breather > MAX_BREATHER_STEPS {
                    break;
                }
            } else {
                dip += 1;
                breather += 1;
                if dip > MAX_DIP_STEPS {
                    break;
                }
            }
            cursor += 1;
        }
        let start_m = start_idx as f64 * STEP_M;
        let end_m = ((last_idx + 1) as f64 * STEP_M).min(lap);
        let len = end_m - start_m;
        if len >= MIN_CLIMB_SPAN_M {
            let count = (last_idx - start_idx + 1) as f64;
            let mean: f64 = grades[start_idx..=last_idx].iter().sum::<f64>() / count;
            if mean >= 3.0 {
                spans.push((start_m, end_m));
            }
        }
        i = cursor.max(start_idx + 1);
    }
    spans
}

fn horizontal_unit_tangent(course: &Course, distance_m: f64) -> [f64; 2] {
    let t = course.tangent_at(distance_m);
    let x = f64::from(t[0]);
    let z = f64::from(t[2]);
    let len = (x * x + z * z).sqrt();
    if len > 1.0e-8 {
        [x / len, z / len]
    } else {
        [0.0, -1.0]
    }
}

/// Signed horizontal turning angle from `a` to `b` in radians (`+` right, `-` left).
fn signed_turn_rad(a: [f64; 2], b: [f64; 2]) -> f64 {
    let dot = (a[0] * b[0] + a[1] * b[1]).clamp(-1.0, 1.0);
    // flat_right(a) = (-a.z, a.x); dot(flat_right(a), b) = a.x * b.z - a.z * b.x.
    let cross_right = a[0] * b[1] - a[1] * b[0];
    cross_right.atan2(dot)
}

fn default_outside_right(course: &Course, distance_m: f64, lap: f64, closed: bool) -> bool {
    let t0 = horizontal_unit_tangent(course, wrap_or_clamp(distance_m - 30.0, lap, closed));
    let t1 = horizontal_unit_tangent(course, wrap_or_clamp(distance_m + 30.0, lap, closed));
    signed_turn_rad(t0, t1) <= OUTSIDE_BEND_THRESHOLD_RAD
}

fn window_mean_grade(course: &Course, center_m: f64, window_m: f64, lap: f64, closed: bool) -> f64 {
    const SAMPLES: usize = 13;
    let half = window_m * 0.5;
    let mut sum = 0.0;
    for i in 0..SAMPLES {
        let frac = i as f64 / (SAMPLES - 1) as f64;
        let d = wrap_or_clamp(center_m - half + frac * window_m, lap, closed);
        sum += f64::from(course.grade_pct_at(d));
    }
    sum / SAMPLES as f64
}

fn span_len(start_m: f64, end_m: f64, lap: f64, closed: bool) -> f64 {
    if end_m >= start_m {
        end_m - start_m
    } else if closed {
        (end_m + lap - start_m).max(0.0)
    } else {
        0.0
    }
}

fn wrap_or_clamp(distance_m: f64, lap: f64, closed: bool) -> f64 {
    if closed {
        distance_m.rem_euclid(lap)
    } else {
        distance_m.clamp(0.0, lap)
    }
}

fn along_distance(a: f64, b: f64, lap: f64, closed: bool) -> f64 {
    let raw = (a - b).abs();
    if closed {
        raw.min((lap - raw).abs())
    } else {
        raw
    }
}

#[cfg(test)]
mod tests {
    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};

    use super::*;

    #[test]
    fn penguin_pass_plans_hairpins_countdowns_and_kick_cheers_deterministically() {
        let course = Course::penguin_pass();
        // Penguin Pass sustained climbs (lower and upper climbs from segment detection).
        let climb_spans = [(2_599.0, 5_965.0), (6_996.0, 12_192.0)];
        let cues = plan_climb_cues(&course, &climb_spans);
        assert_eq!(plan_climb_cues(&course, &climb_spans), cues);
        assert!(!cues.is_empty(), "Penguin Pass climbs should produce cues");

        // Verify sorted order and minimum 45 m deduplication spacing.
        for pair in cues.windows(2) {
            assert!(
                pair[1].distance_m >= pair[0].distance_m + DEDUP_DISTANCE_M - 1.0e-6,
                "cues must be sorted and >= 45 m apart: {:?} vs {:?}",
                pair[0],
                pair[1]
            );
        }

        let hairpins: Vec<_> = cues
            .iter()
            .filter(|c| matches!(c.kind, ClimbCueKind::Hairpin { .. }))
            .collect();
        let countdowns: Vec<_> = cues
            .iter()
            .filter(|c| matches!(c.kind, ClimbCueKind::SummitCountdown { .. }))
            .collect();
        let kicks: Vec<_> = cues
            .iter()
            .filter(|c| matches!(c.kind, ClimbCueKind::KickCheer))
            .collect();

        assert_eq!(
            hairpins.len(),
            2,
            "Penguin Pass upper climb should detect both 130° hairpins: {cues:#?}"
        );
        assert!(
            !hairpins[0].outside_right,
            "hairpin 1 curves right => outside left"
        );
        assert!(
            hairpins[1].outside_right,
            "hairpin 2 curves left => outside right"
        );
        for hp in &hairpins {
            if let ClimbCueKind::Hairpin {
                number,
                total,
                elevation_m,
            } = hp.kind
            {
                assert!((1..=total).contains(&number));
                assert!(elevation_m > 0);
                assert!(hp.label.contains(&format!("HAIRPIN {number}/{total}")));
            }
        }

        // Both climbs are > 3 km, so expect 2 km, 1 km, and 500 m countdowns
        // (unless a hairpin sits within 45 m of one of them).
        assert!(
            countdowns.len() >= 4,
            "expected summit countdowns on both Penguin Pass climbs: {countdowns:#?}"
        );
        assert!(
            countdowns
                .iter()
                .any(|c| c.label == "1 KM TO SUMMIT" || c.label == "500 M TO SUMMIT"),
            "expected crisp uppercase countdown labels: {countdowns:#?}"
        );

        assert!(
            !kicks.is_empty(),
            "long steep Penguin Pass climbs should emit KickCheer cues: {cues:#?}"
        );
    }

    #[test]
    fn sustained_climb_spans_finds_penguin_pass_climbs() {
        let course = Course::penguin_pass();
        let spans = sustained_climb_spans(&course);
        assert!(
            spans.len() >= 2,
            "expected at least lower and upper climbs on Penguin Pass: {spans:?}"
        );
        for &(start, end) in &spans {
            assert!(end - start >= MIN_CLIMB_SPAN_M);
        }
    }

    #[test]
    fn flat_loop_produces_zero_cues() {
        let spec = RouteSpec::new(
            "Flat 2 km",
            1,
            2_000.0,
            Terrain::Preset(TerrainPreset::Flat),
        );
        let route = generate(&spec).expect("flat route");
        let course = route.course();
        let spans = sustained_climb_spans(course);
        assert!(spans.is_empty(), "flat loop has no climbs: {spans:?}");
        let cues = plan_climb_cues(course, &spans);
        assert!(cues.is_empty());

        // Even a short span under 800 m produces zero cues.
        assert!(plan_climb_cues(course, &[(100.0, 700.0)]).is_empty());
    }

    #[test]
    fn hairpin_outside_side_matches_turn_direction() {
        // Right turn: tangent rotates from -Z toward +X => outside is rider's left (false).
        let right = signed_turn_rad([0.0, -1.0], [1.0, 0.0]);
        assert!(right > 0.0);
        // Left turn: tangent rotates from -Z toward -X => outside is rider's right (true).
        let left = signed_turn_rad([0.0, -1.0], [-1.0, 0.0]);
        assert!(left < 0.0);
    }
}
