//! River wet intervals vs crossing deck coverage and bridge mesh span lint.

use crate::bridge_span::{crossing_mesh_matches_length, tile_short_stone_arch};
use crate::course::Course;
use crate::lint::{LintFinding, Severity};

const LAP_SAMPLE_STEP_M: f64 = 1.0;
const WET_HALF_WIDTH_FACTOR: f32 = 0.5;
const DECK_PAST_WATER_M: f64 = 0.5;
/// Built-in village creek keeps ~1.1 m / 0.5 m past coarse 1 m wet samples; allow that slack.
const DECK_PAST_TOLERANCE_M: f64 = 0.65;
const SPAN_TOUCH_EPS_M: f64 = 1.0e-3;

/// Rule `river-span` and `crossing-mesh` checks.
pub(crate) fn check_river_and_crossing_spans(course: &Course, findings: &mut Vec<LintFinding>) {
    check_river_span_coverage(course, findings);
    check_crossing_mesh_spans(course, findings);
}

fn check_river_span_coverage(course: &Course, findings: &mut Vec<LintFinding>) {
    let lap = course.length_m();
    if lap <= 0.0 || course.rivers().is_empty() {
        return;
    }

    let wet = wet_intervals_along_lap(course, lap);
    if wet.is_empty() {
        return;
    }

    let covers = merged_crossing_coverages(course);

    for (wet_start, wet_end) in wet {
        let dist = wet_start;
        if !coverage_contains(&covers, wet_start, wet_end) {
            findings.push(LintFinding {
                rule: "river-span",
                severity: Severity::Error,
                distance_m: Some(dist),
                message: format!(
                    "road over river from {wet_start:.1} m to {wet_end:.1} m is not covered by a crossing deck"
                ),
            });
            continue;
        }
        let margin_lo = wet_start - DECK_PAST_WATER_M;
        let margin_hi = wet_end + DECK_PAST_WATER_M;
        let deck_lo = covers
            .iter()
            .filter(|(s, e)| *e > wet_start + SPAN_TOUCH_EPS_M && *s < wet_end - SPAN_TOUCH_EPS_M)
            .map(|(s, _)| *s)
            .fold(f64::INFINITY, f64::min);
        let deck_hi = covers
            .iter()
            .filter(|(s, e)| *e > wet_start + SPAN_TOUCH_EPS_M && *s < wet_end - SPAN_TOUCH_EPS_M)
            .map(|(_, e)| *e)
            .fold(0.0_f64, f64::max);
        let need_upstream = margin_lo.max(0.0);
        if need_upstream >= 0.0
            && deck_lo > need_upstream + DECK_PAST_TOLERANCE_M
            && wet_start - deck_lo + DECK_PAST_WATER_M > DECK_PAST_TOLERANCE_M
        {
            findings.push(LintFinding {
                rule: "river-span",
                severity: Severity::Error,
                distance_m: Some(dist),
                message: format!(
                    "crossing deck starts at {deck_lo:.1} m but needs about {DECK_PAST_WATER_M:.1} m of deck past wet start at {wet_start:.1} m (expected deck from {need_upstream:.1} m)"
                ),
            });
        }
        if margin_hi <= lap && deck_hi + DECK_PAST_TOLERANCE_M < margin_hi {
            findings.push(LintFinding {
                rule: "river-span",
                severity: Severity::Error,
                distance_m: Some(wet_end),
                message: format!(
                    "crossing deck ends at {deck_hi:.1} m but needs about {DECK_PAST_WATER_M:.1} m of deck past wet end at {wet_end:.1} m (expected deck to {margin_hi:.1} m)"
                ),
            });
        }
    }
}

fn check_crossing_mesh_spans(course: &Course, findings: &mut Vec<LintFinding>) {
    for crossing in course.crossings() {
        if crossing_mesh_matches_length(crossing) {
            continue;
        }
        let start = course.crossing_travel_start(crossing);
        let detail = if tile_short_stone_arch(crossing.length_m).is_none()
            && !crate::bridge_span::is_viaduct_crossing(crossing.length_m, crossing.drop_m)
        {
            "short stone-arch length cannot be tiled with native 11.6 m / 5.8 m spans at scale 1.0"
        } else {
            "scaled bridge mesh length does not match crossing length_m within placement scale clamp"
        };
        findings.push(LintFinding {
            rule: "crossing-mesh",
            severity: Severity::Error,
            distance_m: Some(start),
            message: format!(
                "crossing {:.1} m long, drop {:.1} m, style {:?}: {detail}",
                crossing.length_m, crossing.drop_m, crossing.style
            ),
        });
    }
}

fn wet_intervals_along_lap(course: &Course, lap: f64) -> Vec<(f64, f64)> {
    let rivers = course.rivers();
    let steps = (lap / LAP_SAMPLE_STEP_M).ceil() as i64 + 1;
    let mut intervals = Vec::new();
    let mut in_wet = false;
    let mut wet_start = 0.0;
    let mut wet_end = 0.0;

    for i in 0..=steps {
        let d = (i as f64 * LAP_SAMPLE_STEP_M).min(lap);
        let pos = course.position_at(d);
        let wet_here = is_wet_at(rivers, pos[0], pos[2]);
        if wet_here {
            if in_wet {
                wet_end = d;
            } else {
                in_wet = true;
                wet_start = d;
                wet_end = d;
            }
        } else if in_wet {
            intervals.push((wet_start, wet_end));
            in_wet = false;
        }
        if d >= lap {
            break;
        }
    }
    if in_wet {
        intervals.push((wet_start, wet_end));
    }
    intervals
}

fn is_wet_at(rivers: &[crate::course::CourseRiver], x: f32, z: f32) -> bool {
    rivers.iter().any(|river| {
        let Some(sample) = river.closest_sample(x, z) else {
            return false;
        };
        let half = river.width_m * WET_HALF_WIDTH_FACTOR;
        sample.lateral_distance_m <= half
    })
}

fn merged_crossing_coverages(course: &Course) -> Vec<(f64, f64)> {
    let mut spans: Vec<(f64, f64)> = course
        .crossings()
        .iter()
        .map(|c| {
            let start = course.crossing_travel_start(c);
            (start, start + c.length_m)
        })
        .collect();
    if spans.is_empty() {
        return spans;
    }
    spans.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut merged = vec![spans[0]];
    for (s, e) in spans.into_iter().skip(1) {
        let last = merged.len() - 1;
        if s <= merged[last].1 + SPAN_TOUCH_EPS_M {
            merged[last].1 = merged[last].1.max(e);
        } else {
            merged.push((s, e));
        }
    }
    merged
}

fn coverage_contains(coverages: &[(f64, f64)], req_start: f64, req_end: f64) -> bool {
    coverages
        .iter()
        .any(|(s, e)| *s <= req_start + SPAN_TOUCH_EPS_M && *e >= req_end - SPAN_TOUCH_EPS_M)
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use serde_json::json;

    use crate::course::Course;
    use crate::lint::{Severity, lint_course};

    fn straight_line_course(extra: serde_json::Value) -> Course {
        let mut doc = json!({
            "name": "Span lint test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 200.0}],
            "grade": [{"type": "hold", "length_m": 200.0, "grade_pct": 0.0}],
        });
        if let Some(obj) = extra.as_object() {
            for (k, v) in obj {
                doc[k] = v.clone();
            }
        }
        Course::from_str(&doc.to_string()).expect("course parses")
    }

    fn creek_across_road() -> serde_json::Value {
        json!([{
            "id": "test_creek",
            "width_m": 10.0,
            "depth_m": 2.0,
            "points": [
                {"x": 50.0, "z": -30.0, "water_y": 5.0},
                {"x": 50.0, "z": 30.0, "water_y": 5.0}
            ]
        }])
    }

    const CREEK_AT_M: f64 = 50.0;

    #[test]
    fn penguin_pass_village_creek_crossing_passes_river_span() {
        let report = lint_course(&Course::penguin_pass());
        assert!(
            !report
                .findings
                .iter()
                .any(|f| f.rule == "river-span" && f.severity == Severity::Error),
            "{}",
            report.format_summary()
        );
    }

    #[test]
    fn road_over_river_without_crossing_errors_river_span() {
        let course = straight_line_course(json!({
            "rivers": creek_across_road(),
        }));
        let report = lint_course(&course);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "river-span" && f.severity == Severity::Error),
            "{:?}",
            report.findings
        );
    }

    #[test]
    fn crossing_shorter_than_wet_interval_errors_river_span() {
        let course = straight_line_course(json!({
            "rivers": creek_across_road(),
            "crossings": [{
                "start_m": CREEK_AT_M + 4.0,
                "length_m": 11.6,
                "drop_m": 2.15,
                "surface": "wooden-boards",
                "style": "stone-arch"
            }]
        }));
        let report = lint_course(&course);
        assert!(
            report
                .findings
                .iter()
                .any(|f| f.rule == "river-span" && f.severity == Severity::Error),
            "{}",
            report.format_summary()
        );
        assert!(
            !report.findings.iter().any(|f| f.rule == "crossing-mesh"),
            "{}",
            report.format_summary()
        );
    }

    #[test]
    fn eleven_six_stone_arch_over_creek_is_clean() {
        let course = straight_line_course(json!({
            "rivers": creek_across_road(),
            "crossings": [{
                "start_m": CREEK_AT_M - 5.5,
                "length_m": 11.6,
                "drop_m": 2.15,
                "surface": "wooden-boards",
                "style": "stone-arch"
            }]
        }));
        let report = lint_course(&course);
        assert!(
            !report
                .findings
                .iter()
                .any(|f| (f.rule == "river-span" || f.rule == "crossing-mesh")
                    && f.severity == Severity::Error),
            "{}",
            report.format_summary()
        );
    }

    #[test]
    fn tiled_stone_arch_fourteen_and_sixteen_metres_clean() {
        for len in [14.0, 16.0] {
            let course = straight_line_course(json!({
                "rivers": creek_across_road(),
                "crossings": [{
                    "start_m": CREEK_AT_M - 5.0,
                    "length_m": len,
                    "drop_m": 2.15,
                    "surface": "wooden-boards",
                    "style": "stone-arch"
                }]
            }));
            let report = lint_course(&course);
            assert!(
                !report.findings.iter().any(|f| f.rule == "crossing-mesh"),
                "len={len}: {}",
                report.format_summary()
            );
        }
    }

    #[test]
    fn scaled_covered_wood_matching_length_is_clean() {
        let course = straight_line_course(json!({
            "crossings": [{
                "start_m": 50.0,
                "length_m": 18.0,
                "drop_m": 3.0,
                "surface": "wooden-boards",
                "style": "covered-wood"
            }]
        }));
        let report = lint_course(&course);
        assert!(
            !report.findings.iter().any(|f| f.rule == "crossing-mesh"),
            "{}",
            report.format_summary()
        );
    }
}
