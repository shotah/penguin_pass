//! Climb, sprint, and lap segments along one course.

use std::collections::BTreeSet;

use pp_course::{Course, NamedSegment, NamedSegmentKind};

/// What a segment is for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SegmentKind {
    /// A sustained uphill.
    Climb,
    /// The flattest short stretch that is not on a climb.
    Sprint,
    /// The whole lap, from the start line back to itself.
    Lap,
}

/// One timed stretch of a lap, in metres along the 3D centerline.
///
/// `start_m` and `end_m` are metres from the start line. A climb or sprint
/// with `end_m` greater than `start_m` stays inside one lap. One with
/// `end_m` less than `start_m` crosses the start line. The lap itself runs
/// from `0` to the lap length.
#[derive(Debug, Clone, PartialEq)]
pub struct Segment {
    /// Stable id for this course. Records are keyed by it.
    ///
    /// The lap is `lap`. The sprint is `sprint`. A climb is `climb-` plus
    /// the start metre, rounded. The same course always produces the same ids.
    pub id: String,
    /// Rider-facing name.
    pub name: String,
    /// Climb, sprint, or lap.
    pub kind: SegmentKind,
    /// Start line, in metres along the lap.
    pub start_m: f64,
    /// Finish line, in metres along the lap.
    pub end_m: f64,
    /// Optional climb category label (for example `"HC"`, `"Cat 1"`, `"Cat 2"`).
    pub category: Option<String>,
}

/// Grade at or above which a metre counts as the body of a climb, in percent.
const CLIMB_GRADE_PCT: f64 = 2.5;
/// Downhill metres that still belong to the climb.
const MAX_DIP_M: isize = 80;
/// Non-downhill metres below [`CLIMB_GRADE_PCT`] that still belong to the climb.
const MAX_BREATHER_M: isize = 150;
/// How far the start may walk back down the ramp, in metres.
const RAMP_M: isize = 150;
/// Minimum grade of that ramp, in percent.
const RAMP_GRADE_PCT: f64 = 0.5;
/// Shortest climb, in metres.
const MIN_CLIMB_M: isize = 400;
/// Lowest mean grade of a climb, in percent.
const MIN_AVG_GRADE_PCT: f64 = 3.0;
/// Smallest net rise that still counts, in metres of elevation.
const MIN_GAIN_M: f64 = 5.0;
const SPRINT_MIN_M: usize = 200;
const SPRINT_MAX_M: usize = 300;
const MAX_SAMPLES: usize = 200_000;

impl Segment {
    /// Length of this segment, in metres.
    ///
    /// `lap_m` is the course length. It is used when the segment crosses the
    /// start line.
    #[must_use]
    pub fn length_m(&self, lap_m: f64) -> f64 {
        if self.kind == SegmentKind::Lap {
            return if self.end_m >= self.start_m {
                self.end_m - self.start_m
            } else {
                0.0
            };
        }
        span_len(self.start_m, self.end_m, lap_m)
    }

    /// Mean of [`Course::grade_pct_at`](pp_course::Course::grade_pct_at) along
    /// this segment, in percent.
    ///
    /// Samples are one metre apart, starting at [`Self::start_m`]. A closed
    /// lap averages near zero.
    #[must_use]
    pub fn average_grade_pct(&self, course: &Course) -> f64 {
        let lap = course.length_m();
        let len = self.length_m(lap);
        if !len.is_finite() || len < 1.0 || !lap.is_finite() || lap <= 0.0 || len > 1.0e7 {
            return 0.0;
        }
        let steps = len.floor() as usize;
        if steps == 0 {
            return 0.0;
        }
        let mut sum = 0.0;
        for i in 0..steps {
            let distance = (self.start_m + i as f64).rem_euclid(lap);
            sum += f64::from(course.grade_pct_at(distance));
        }
        sum / steps as f64
    }
}

/// Climbs, one sprint, and the lap on `course`.
///
/// The result is deterministic. Order is the lap, then climbs from the start
/// line, then the sprint. Climbs do not overlap each other or the sprint.
/// The lap overlaps everything.
///
/// When `course` provides authored [`NamedSegment`] entries via
/// [`Course::named_segments`], those segments are used directly (preserving
/// their ids, names, and optional [`Segment::category`]). Authored climbs are
/// included only when their net elevation change along the current direction
/// of travel exceeds 5 m; on a reversed course where authored climbs become
/// descents, climbs are auto-detected for the reverse direction instead.
///
/// When `course` has no authored `named_segments`, climbs and a sprint are
/// auto-detected:
///
/// A climb is at least 400 m with a mean grade of at least 3%. The body is
/// where the grade stays at or above 2.5%. A downhill nick of up to 80 m, or
/// a gentler breather of up to 150 m, stays inside the climb. The start walks
/// back up to 150 m while the grade is still at least 0.5%, so the ramp is
/// included and the flat before it is not. The finish is the crest. If the
/// whole span averages under 3%, metres are dropped from the weaker end until
/// it qualifies or it gets shorter than 400 m.
///
/// The longest climb is named after the course with any trailing route distance
/// stripped (`Rolling climb`, `Penguin Pass climb`). Any other climb is numbered
/// in lap order (`Climb 2`, `Climb 3`, …).
///
/// The sprint is the flattest stretch between 200 and 300 m that does not
/// overlap a climb. Flatness is the mean of the absolute grade. Ties go to
/// the longer stretch, then the one that starts earlier. A course with no
/// 3% climb, such as a flat preset, is a sprint and the lap.
#[must_use]
pub fn detect(course: &Course) -> Vec<Segment> {
    let lap = course.length_m();
    if !lap.is_finite() || lap < 1.0 {
        return Vec::new();
    }
    let mut segments = vec![Segment {
        id: "lap".to_owned(),
        name: "Lap".to_owned(),
        kind: SegmentKind::Lap,
        start_m: 0.0,
        end_m: lap,
        category: None,
    }];
    if !course.named_segments().is_empty() {
        segments.extend(detect_named(course, lap));
        return segments;
    }
    let profile = sample_grade(course);
    let climbs = find_climbs(course, &profile, lap);
    let named = name_climbs(course.name(), &climbs, lap);
    let sprint_blocked: Vec<(f64, f64)> =
        named.iter().map(|seg| (seg.start_m, seg.end_m)).collect();
    segments.extend(named);
    if let Some(sprint) = find_sprint(&profile, &sprint_blocked, lap) {
        segments.push(sprint);
    }
    segments
}

fn detect_named(course: &Course, lap: f64) -> Vec<Segment> {
    let reversed = course.is_reversed();
    let mut climbs = Vec::new();
    let mut sprints = Vec::new();
    let mut used_ids = BTreeSet::new();
    used_ids.insert("lap".to_owned());

    for named in course.named_segments() {
        let (start_m, end_m) = travel_span(named, lap, reversed);
        let len = span_len(start_m, end_m, lap);
        if len < 1.0 || len >= lap - 1.0 {
            continue;
        }
        match named.kind {
            NamedSegmentKind::Climb => {
                let gain =
                    f64::from(course.elevation_at(end_m)) - f64::from(course.elevation_at(start_m));
                if gain <= MIN_GAIN_M {
                    continue;
                }
                let id = unique_segment_id(&named.id, &mut used_ids);
                climbs.push(Segment {
                    id,
                    name: named.name.clone(),
                    kind: SegmentKind::Climb,
                    start_m,
                    end_m,
                    category: named.category.clone(),
                });
            }
            NamedSegmentKind::Sprint => {
                let id = unique_segment_id(&named.id, &mut used_ids);
                sprints.push(Segment {
                    id,
                    name: named.name.clone(),
                    kind: SegmentKind::Sprint,
                    start_m,
                    end_m,
                    category: named.category.clone(),
                });
            }
        }
    }

    if reversed && climbs.is_empty() {
        let profile = sample_grade(course);
        let auto_climbs = find_climbs(course, &profile, lap);
        let mut auto_named = name_climbs(course.name(), &auto_climbs, lap);
        for seg in &mut auto_named {
            seg.id = unique_segment_id(&seg.id, &mut used_ids);
        }
        climbs = auto_named;
        let climb_spans: Vec<(f64, f64)> =
            climbs.iter().map(|seg| (seg.start_m, seg.end_m)).collect();
        sprints.retain(|sprint| {
            !climb_spans
                .iter()
                .any(|&(cs, ce)| ranges_overlap(sprint.start_m, sprint.end_m, cs, ce, lap))
        });
        if sprints.is_empty()
            && let Some(mut sprint) = find_sprint(&profile, &climb_spans, lap)
        {
            sprint.id = unique_segment_id(&sprint.id, &mut used_ids);
            sprints.push(sprint);
        }
    }

    climbs.sort_by(|a, b| a.start_m.total_cmp(&b.start_m));
    sprints.sort_by(|a, b| a.start_m.total_cmp(&b.start_m));
    climbs.extend(sprints);
    climbs
}

fn travel_span(named: &NamedSegment, lap: f64, reversed: bool) -> (f64, f64) {
    if !reversed {
        return (named.start_m, named.end_m);
    }
    if named.start_m < named.end_m {
        (
            (lap - named.end_m).clamp(0.0, lap),
            (lap - named.start_m).clamp(0.0, lap),
        )
    } else {
        (
            (lap - named.end_m).rem_euclid(lap),
            (lap - named.start_m).rem_euclid(lap),
        )
    }
}

fn unique_segment_id(base: &str, used: &mut BTreeSet<String>) -> String {
    let mut id = base.to_owned();
    let mut suffix = 2u32;
    while !used.insert(id.clone()) {
        id = format!("{base}-{suffix}");
        suffix += 1;
    }
    id
}

fn sample_grade(course: &Course) -> Vec<f64> {
    let n_f = course.length_m().floor();
    if !n_f.is_finite() || n_f < 1.0 {
        return Vec::new();
    }
    let n = if n_f > MAX_SAMPLES as f64 {
        MAX_SAMPLES
    } else {
        n_f as usize
    };
    let mut grade = Vec::with_capacity(n);
    for i in 0..n {
        grade.push(f64::from(course.grade_pct_at(i as f64)));
    }
    grade
}

fn grade_at(grade: &[f64], index: isize) -> f64 {
    let n = grade.len() as isize;
    if n <= 0 {
        return 0.0;
    }
    grade[index.rem_euclid(n) as usize]
}

#[derive(Clone, Copy)]
struct RawClimb {
    start_m: f64,
    end_m: f64,
}

fn find_climbs(course: &Course, grade: &[f64], lap: f64) -> Vec<RawClimb> {
    let n = grade.len() as isize;
    if n < MIN_CLIMB_M {
        return Vec::new();
    }
    let mut found = Vec::new();
    let mut index = 0isize;
    while index < n {
        if grade_at(grade, index) < CLIMB_GRADE_PCT {
            index += 1;
            continue;
        }
        let body = index;
        let mut start = body;
        let mut back = 0isize;
        while back < RAMP_M {
            let prev = start - 1;
            if grade_at(grade, prev) < RAMP_GRADE_PCT {
                break;
            }
            if found
                .last()
                .is_some_and(|climb: &RawClimb| unwrapped_contains(climb, prev, lap))
            {
                break;
            }
            start = prev;
            back += 1;
        }
        let (last, next_index) = scan_forward(grade, body, start, n);
        if let Some(climb) = trim_climb(course, grade, start, last, lap) {
            found.push(climb);
        }
        index = next_index.max(body + 1);
        if index >= n {
            break;
        }
    }
    dedup_climbs(found, lap)
}

fn unwrapped_contains(climb: &RawClimb, index: isize, lap: f64) -> bool {
    let point = (index as f64).rem_euclid(lap);
    contains_point(climb.start_m, climb.end_m, point)
}

fn contains_point(start: f64, end: f64, point: f64) -> bool {
    if end > start {
        point >= start && point < end
    } else if end < start {
        point >= start || point < end
    } else {
        false
    }
}

/// Returns the last included index and where the scan should resume.
fn scan_forward(grade: &[f64], body: isize, start: isize, n: isize) -> (isize, isize) {
    let mut last = body;
    let mut cursor = body;
    let mut dip = 0isize;
    let mut soft = 0isize;
    let limit = start + n;
    while cursor + 1 < limit {
        cursor += 1;
        let sample = grade_at(grade, cursor);
        if sample >= CLIMB_GRADE_PCT {
            dip = 0;
            soft = 0;
            last = cursor;
        } else if sample >= 0.0 {
            soft += 1;
            dip = 0;
            if soft > MAX_BREATHER_M {
                break;
            }
            last = cursor;
        } else {
            dip += 1;
            soft += 1;
            if dip > MAX_DIP_M {
                break;
            }
            last = cursor;
        }
    }
    (last, last + 1)
}

fn trim_climb(
    course: &Course,
    grade: &[f64],
    start: isize,
    last: isize,
    lap: f64,
) -> Option<RawClimb> {
    if last < start {
        return None;
    }
    let crest = crest_index(course, start, last);
    let valley = valley_index(course, start, crest);
    let mut span_start = valley;
    let mut span_end = crest;
    if span_end <= span_start {
        return None;
    }
    let (sum, count) = shrink_to_grade(grade, &mut span_start, &mut span_end);
    if count < MIN_CLIMB_M || sum / (count as f64) < MIN_AVG_GRADE_PCT {
        return None;
    }
    let gain = f64::from(course.elevation_at(span_end as f64))
        - f64::from(course.elevation_at(span_start as f64));
    if gain < MIN_GAIN_M {
        return None;
    }
    let (start_m, end_m) = normalize(span_start, span_end, lap)?;
    Some(RawClimb { start_m, end_m })
}

fn crest_index(course: &Course, start: isize, last: isize) -> isize {
    let mut best = start;
    let mut best_elev = f64::from(course.elevation_at(start as f64));
    let mut index = start;
    while index <= last {
        let elev = f64::from(course.elevation_at(index as f64));
        if elev >= best_elev {
            best_elev = elev;
            best = index;
        }
        index += 1;
    }
    best
}

fn valley_index(course: &Course, start: isize, crest: isize) -> isize {
    let search_end = crest.min(start + RAMP_M);
    let mut best = start;
    let mut best_elev = f64::from(course.elevation_at(start as f64));
    let mut index = start;
    while index <= search_end {
        let elev = f64::from(course.elevation_at(index as f64));
        if elev < best_elev {
            best_elev = elev;
            best = index;
        }
        index += 1;
    }
    best
}

fn shrink_to_grade(grade: &[f64], start: &mut isize, end: &mut isize) -> (f64, isize) {
    let mut sum = 0.0;
    let mut index = *start;
    while index < *end {
        sum += grade_at(grade, index);
        index += 1;
    }
    let mut count = *end - *start;
    while count >= MIN_CLIMB_M && sum / (count as f64) < MIN_AVG_GRADE_PCT {
        let left = grade_at(grade, *start);
        let right = grade_at(grade, *end - 1);
        if left <= right {
            sum -= left;
            *start += 1;
        } else {
            sum -= right;
            *end -= 1;
        }
        count -= 1;
    }
    (sum, count)
}

fn normalize(start: isize, end: isize, lap: f64) -> Option<(f64, f64)> {
    let len = (end - start) as f64;
    if len < MIN_CLIMB_M as f64 || len >= lap - 1.0 || lap <= 0.0 {
        return None;
    }
    let start_m = (start as f64).rem_euclid(lap);
    let end_unwrapped = start_m + len;
    if end_unwrapped <= lap {
        Some((start_m, end_unwrapped))
    } else if end_unwrapped - lap < start_m {
        Some((start_m, end_unwrapped - lap))
    } else {
        None
    }
}

fn dedup_climbs(climbs: Vec<RawClimb>, lap: f64) -> Vec<RawClimb> {
    let mut ordered = climbs;
    ordered.sort_by(|a, b| a.start_m.total_cmp(&b.start_m));
    let mut kept: Vec<RawClimb> = Vec::new();
    for climb in ordered {
        if let Some(prev) = kept.last()
            && ranges_overlap(prev.start_m, prev.end_m, climb.start_m, climb.end_m, lap)
        {
            let prev_len = span_len(prev.start_m, prev.end_m, lap);
            let len = span_len(climb.start_m, climb.end_m, lap);
            if len > prev_len {
                kept.pop();
                kept.push(climb);
            }
            continue;
        }
        kept.push(climb);
    }
    kept
}

/// Course label for the primary climb: trim a trailing `" N km"` / `"Nkm"` and
/// optional `" (Reverse)"`.
fn course_climb_base_name(course_name: &str) -> &str {
    let mut end = course_name.trim_end().len();
    let bytes = course_name.as_bytes();
    if end > 0
        && bytes[end - 1] == b')'
        && let Some(open) = course_name[..end].rfind('(')
    {
        let inner = &course_name[open + 1..end - 1];
        if inner.eq_ignore_ascii_case("reverse") {
            end = open;
            while end > 0 && bytes[end - 1] == b' ' {
                end -= 1;
            }
        }
    }
    if end >= 2 {
        let mut km_end = end;
        if bytes[km_end - 2..km_end].eq_ignore_ascii_case(b"km") {
            km_end -= 2;
            while km_end > 0 && bytes[km_end - 1] == b' ' {
                km_end -= 1;
            }
            let digit_end = km_end;
            while km_end > 0 && bytes[km_end - 1].is_ascii_digit() {
                km_end -= 1;
            }
            if km_end < digit_end && (km_end == 0 || bytes[km_end - 1] == b' ') {
                end = km_end;
                while end > 0 && bytes[end - 1] == b' ' {
                    end -= 1;
                }
            }
        }
    }
    &course_name[..end]
}

fn name_climbs(course_name: &str, climbs: &[RawClimb], lap: f64) -> Vec<Segment> {
    if climbs.is_empty() {
        return Vec::new();
    }
    let Some(best) = climbs.iter().max_by(|a, b| {
        let len_a = span_len(a.start_m, a.end_m, lap);
        let len_b = span_len(b.start_m, b.end_m, lap);
        len_a
            .total_cmp(&len_b)
            .then_with(|| b.start_m.total_cmp(&a.start_m))
    }) else {
        return Vec::new();
    };
    let best_start = best.start_m;
    let primary_name = format!("{} climb", course_climb_base_name(course_name));
    let mut order: Vec<usize> = (0..climbs.len()).collect();
    order.sort_by(|&a, &b| climbs[a].start_m.total_cmp(&climbs[b].start_m));
    let mut names = vec![String::new(); climbs.len()];
    let mut secondary_num = 2u32;
    for index in order {
        if (climbs[index].start_m - best_start).abs() <= 1.0e-6 {
            names[index] = primary_name.clone();
        } else {
            names[index] = format!("Climb {secondary_num}");
            secondary_num += 1;
        }
    }
    let mut used = BTreeSet::new();
    let mut named = Vec::with_capacity(climbs.len());
    for (index, climb) in climbs.iter().enumerate() {
        let metres = round_metre(climb.start_m);
        let base = format!("climb-{metres}");
        let mut id = base.clone();
        let mut suffix = 2u32;
        while !used.insert(id.clone()) {
            id = format!("{base}-{suffix}");
            suffix += 1;
        }
        named.push(Segment {
            id,
            name: names[index].clone(),
            kind: SegmentKind::Climb,
            start_m: climb.start_m,
            end_m: climb.end_m,
            category: None,
        });
    }
    named
}

fn round_metre(distance_m: f64) -> i64 {
    if !distance_m.is_finite() || distance_m <= 0.0 {
        return 0;
    }
    let rounded = distance_m.round();
    if rounded >= i64::MAX as f64 {
        return i64::MAX;
    }
    rounded as i64
}

struct SprintCand {
    score: f64,
    len: f64,
    start: f64,
    end: f64,
}

impl SprintCand {
    fn is_better(&self, other: &Self) -> bool {
        if self.score < other.score - 1.0e-6 {
            return true;
        }
        if (self.score - other.score).abs() > 1.0e-6 {
            return false;
        }
        if self.len > other.len + 1.0e-9 {
            return true;
        }
        (self.len - other.len).abs() <= 1.0e-9 && self.start < other.start
    }
}

fn find_sprint(grade: &[f64], climbs: &[(f64, f64)], lap: f64) -> Option<Segment> {
    let n = grade.len();
    if n < SPRINT_MIN_M || lap <= 0.0 {
        return None;
    }
    let mut prefix = vec![0.0; 2 * n + 1];
    for i in 0..2 * n {
        prefix[i + 1] = prefix[i] + grade[i % n].abs();
    }
    let max_len = SPRINT_MAX_M.min(n);
    let mut best: Option<SprintCand> = None;
    for len in SPRINT_MIN_M..=max_len {
        for start in 0..n {
            let start_m = start as f64;
            let end_unwrapped = start_m + len as f64;
            let end_m = if end_unwrapped <= lap {
                end_unwrapped
            } else {
                end_unwrapped - lap
            };
            let blocked = climbs.iter().any(|(climb_start, climb_end)| {
                ranges_overlap(start_m, end_m, *climb_start, *climb_end, lap)
            });
            if blocked {
                continue;
            }
            let sum = prefix[start + len] - prefix[start];
            let cand = SprintCand {
                score: sum / len as f64,
                len: len as f64,
                start: start_m,
                end: end_m,
            };
            let replace = match &best {
                None => true,
                Some(current) => cand.is_better(current),
            };
            if replace {
                best = Some(cand);
            }
        }
    }
    best.map(|cand| Segment {
        id: "sprint".to_owned(),
        name: "Sprint".to_owned(),
        kind: SegmentKind::Sprint,
        start_m: cand.start,
        end_m: cand.end,
        category: None,
    })
}

fn span_len(start: f64, end: f64, lap: f64) -> f64 {
    if !start.is_finite() || !end.is_finite() || !lap.is_finite() || lap <= 0.0 {
        return 0.0;
    }
    if end > start {
        end - start
    } else {
        (end + lap - start).max(0.0)
    }
}

fn ranges_overlap(a0: f64, a1: f64, b0: f64, b1: f64, lap: f64) -> bool {
    let mut a_parts = [(0.0, 0.0); 2];
    let mut b_parts = [(0.0, 0.0); 2];
    let a_n = pieces(a0, a1, lap, &mut a_parts);
    let b_n = pieces(b0, b1, lap, &mut b_parts);
    for a in a_parts.iter().take(a_n) {
        for b in b_parts.iter().take(b_n) {
            if a.0 < b.1 && b.0 < a.1 {
                return true;
            }
        }
    }
    false
}

fn pieces(start: f64, end: f64, lap: f64, out: &mut [(f64, f64); 2]) -> usize {
    if end > start {
        out[0] = (start, end.min(lap));
        1
    } else if end < start && lap > start {
        out[0] = (start, lap);
        out[1] = (0.0, end.max(0.0));
        2
    } else {
        0
    }
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};

    use super::*;

    fn assert_invariants(course: &Course, segments: &[Segment]) {
        let lap = course.length_m();
        let laps: Vec<_> = segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Lap)
            .collect();
        assert_eq!(laps.len(), 1, "{}", course.name());
        assert_eq!(laps[0].id, "lap");
        assert!((laps[0].start_m).abs() < 1e-9);
        assert!((laps[0].end_m - lap).abs() < 1e-6);
        let sprints: Vec<_> = segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Sprint)
            .collect();
        assert!(sprints.len() <= 1, "{}", course.name());
        for sprint in &sprints {
            let len = sprint.length_m(lap);
            assert!(
                (200.0..=300.0).contains(&len),
                "{} sprint {len}",
                course.name()
            );
            assert_eq!(sprint.id, "sprint");
        }
        for climb in segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Climb)
        {
            let len = climb.length_m(lap);
            let grade = climb.average_grade_pct(course);
            assert!(len >= 400.0 - 1e-6, "{} {climb:?}", course.name());
            assert!(
                grade >= MIN_AVG_GRADE_PCT - 1e-6,
                "{} {} grade {grade}",
                course.name(),
                climb.name
            );
            assert!(climb.id.starts_with("climb-"), "{}", climb.id);
        }
        let named = segments
            .iter()
            .filter(|segment| {
                segment.kind == SegmentKind::Climb && segment.name.ends_with(" climb")
            })
            .count();
        let climb_count = segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Climb)
            .count();
        if climb_count == 0 {
            assert_eq!(named, 0);
        } else {
            assert_eq!(named, 1, "{}", course.name());
        }
        for (i, a) in segments.iter().enumerate() {
            if a.kind == SegmentKind::Lap {
                continue;
            }
            for b in segments.iter().skip(i + 1) {
                if b.kind == SegmentKind::Lap {
                    continue;
                }
                assert!(
                    !ranges_overlap(a.start_m, a.end_m, b.start_m, b.end_m, lap),
                    "{} overlap {a:?} {b:?}",
                    course.name()
                );
            }
        }
    }

    fn report(course: &Course, segments: &[Segment]) -> String {
        let mut lines = Vec::new();
        for segment in segments {
            let len = segment.length_m(course.length_m());
            let grade = segment.average_grade_pct(course);
            lines.push(format!(
                "{:16} {:7} {:8.1}–{:8.1}  len {:7.1}  grade {:+6.2}%  {}",
                course.name(),
                match segment.kind {
                    SegmentKind::Lap => "lap",
                    SegmentKind::Climb => "climb",
                    SegmentKind::Sprint => "sprint",
                },
                segment.start_m,
                segment.end_m,
                len,
                grade,
                segment.name
            ));
        }
        lines.join("\n")
    }

    #[test]
    fn penguin_pass_has_authored_climbs_and_a_sprint() {
        let course = Course::penguin_pass();
        let segments = detect(&course);
        assert_eq!(detect(&course), segments);
        let lap = course.length_m();

        let laps: Vec<_> = segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Lap)
            .collect();
        assert_eq!(laps.len(), 1, "{}", report(&course, &segments));

        let lower = segments
            .iter()
            .find(|segment| segment.id == "forest-gorge")
            .expect("lower Forest Gorge Climb");
        assert_eq!(lower.name, "Forest Gorge Climb");
        assert_eq!(lower.kind, SegmentKind::Climb);
        assert_eq!(lower.category.as_deref(), Some("Cat 2"));
        assert!(
            lower.length_m(lap) > 2_500.0,
            "{}",
            report(&course, &segments)
        );
        assert!(lower.average_grade_pct(&course) > 6.5);

        let upper = segments
            .iter()
            .find(|segment| segment.id == "col-du-pingouin")
            .expect("upper Col du Pingouin");
        assert_eq!(upper.name, "Col du Pingouin");
        assert_eq!(upper.kind, SegmentKind::Climb);
        assert_eq!(upper.category.as_deref(), Some("Cat 1"));
        assert!(
            (upper.start_m - 7_150.0).abs() < 20.0,
            "{}",
            report(&course, &segments)
        );
        assert!(
            (upper.end_m - 12_128.0).abs() < 20.0,
            "{}",
            report(&course, &segments)
        );
        assert!(
            upper.length_m(lap) > 4_800.0,
            "{}",
            report(&course, &segments)
        );
        assert!(upper.average_grade_pct(&course) > 6.5);

        let sprint = segments
            .iter()
            .find(|segment| segment.kind == SegmentKind::Sprint)
            .expect("sprint");
        assert_eq!(sprint.id, "sprint");
        assert_eq!(sprint.name, "Village Creek Sprint");
        assert!((sprint.start_m - 0.0).abs() < 1.0);
        assert!((sprint.end_m - 300.0).abs() < 5.0);
        assert!((sprint.length_m(lap) - 300.0).abs() < 5.0);
        assert!(sprint.average_grade_pct(&course).abs() < 0.05);

        // Non-lap segments must not overlap.
        for (i, a) in segments.iter().enumerate() {
            if a.kind == SegmentKind::Lap {
                continue;
            }
            for b in segments.iter().skip(i + 1) {
                if b.kind == SegmentKind::Lap {
                    continue;
                }
                assert!(
                    !ranges_overlap(a.start_m, a.end_m, b.start_m, b.end_m, lap),
                    "overlap {a:?} {b:?}"
                );
            }
        }
    }

    #[test]
    fn course_climb_names_drop_distance_and_number_secondaries() {
        assert_eq!(course_climb_base_name("Desert 10 km"), "Desert");
        assert_eq!(course_climb_base_name("Rolling 10 km"), "Rolling");
        assert_eq!(course_climb_base_name("Mountain 10 km"), "Mountain");
        assert_eq!(course_climb_base_name("Rolling 20 km"), "Rolling");
        assert_eq!(course_climb_base_name("Penguin Pass"), "Penguin Pass");
        assert_eq!(course_climb_base_name("Rolling 10 km (Reverse)"), "Rolling");

        let check_course =
            |name: &str, seed: u64, distance_m: f64, terrain: TerrainPreset, primary: &str| {
                let spec = RouteSpec::new(name, seed, distance_m, Terrain::Preset(terrain));
                let route = generate(&spec).expect(name);
                let course = route.course();
                let segments = detect(course);
                assert_invariants(course, &segments);
                let climbs: Vec<_> = segments
                    .iter()
                    .filter(|segment| segment.kind == SegmentKind::Climb)
                    .collect();
                assert!(
                    climbs.iter().any(|climb| climb.name == primary),
                    "{name}\n{}",
                    report(course, &segments)
                );
                for climb in &climbs {
                    assert!(
                        !climb.name.contains("10 km") && !climb.name.contains("20 km"),
                        "{name} {climb:?}"
                    );
                    assert!(!climb.name.contains("at "), "{name} {climb:?}");
                }
                let mut secondary: Vec<_> = climbs
                    .iter()
                    .filter(|climb| !climb.name.ends_with(" climb"))
                    .map(|climb| climb.name.as_str())
                    .collect();
                secondary.sort_by(|a, b| {
                    let na: u32 = a.strip_prefix("Climb ").unwrap_or("0").parse().unwrap_or(0);
                    let nb: u32 = b.strip_prefix("Climb ").unwrap_or("0").parse().unwrap_or(0);
                    na.cmp(&nb)
                });
                let expected: Vec<String> =
                    (2..=climbs.len()).map(|n| format!("Climb {n}")).collect();
                assert_eq!(
                    secondary,
                    expected.iter().map(String::as_str).collect::<Vec<_>>(),
                    "{name}"
                );
            };

        check_course(
            "Desert 10 km",
            7,
            10_000.0,
            TerrainPreset::Desert,
            "Desert climb",
        );
        check_course(
            "Rolling 10 km",
            3,
            10_000.0,
            TerrainPreset::Rolling,
            "Rolling climb",
        );
        check_course(
            "Mountain 10 km",
            11,
            10_000.0,
            TerrainPreset::Mountain,
            "Mountain climb",
        );
        check_course(
            "Rolling 20 km",
            3,
            20_000.0,
            TerrainPreset::Rolling,
            "Rolling climb",
        );
    }

    #[test]
    fn generated_presets_follow_the_rules() {
        let presets = [
            ("Flat 2 km", 1u64, 2_000.0, TerrainPreset::Flat),
            ("Flat 10 km", 1, 10_000.0, TerrainPreset::Flat),
            ("Rolling 5 km", 3, 5_000.0, TerrainPreset::Rolling),
            ("Rolling 10 km", 3, 10_000.0, TerrainPreset::Rolling),
            ("Mountain 10 km", 11, 10_000.0, TerrainPreset::Mountain),
            ("Desert 10 km", 7, 10_000.0, TerrainPreset::Desert),
        ];
        let mut text = String::new();
        for (name, seed, distance_m, terrain) in presets {
            let spec = RouteSpec::new(name, seed, distance_m, Terrain::Preset(terrain));
            let route = generate(&spec).expect(name);
            let course = route.course();
            let segments = detect(course);
            assert_eq!(detect(course), segments);
            assert_invariants(course, &segments);
            if terrain == TerrainPreset::Flat {
                assert!(
                    segments
                        .iter()
                        .all(|segment| segment.kind != SegmentKind::Climb),
                    "{name} should not climb\n{}",
                    report(course, &segments)
                );
            }
            let climbs = segments
                .iter()
                .filter(|segment| segment.kind == SegmentKind::Climb)
                .count();
            let expected = match name {
                "Flat 2 km" | "Flat 10 km" => 0,
                "Rolling 5 km" => 4,
                "Rolling 10 km" => 8,
                "Mountain 10 km" | "Desert 10 km" => 1,
                _ => climbs,
            };
            assert_eq!(climbs, expected, "{name}\n{}", report(course, &segments));
            text.push_str(&report(course, &segments));
            text.push('\n');
        }
        assert!(text.contains("Sprint"), "{text}");
    }

    #[test]
    fn a_short_dip_stays_one_climb_and_a_long_gap_splits() {
        let dipped = circle_course("Dip", &with_return(dip_spans(), -6.0));
        let dipped_segments = detect(&dipped);
        assert_invariants(&dipped, &dipped_segments);
        let dips = dipped_segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Climb)
            .count();
        assert_eq!(dips, 1, "{}", report(&dipped, &dipped_segments));
        assert!(
            dipped_segments
                .iter()
                .any(|segment| segment.kind == SegmentKind::Climb
                    && segment.length_m(dipped.length_m()) > 900.0)
        );

        let split = circle_course("Split", &with_return(split_spans(), -5.0));
        let split_segments = detect(&split);
        assert_invariants(&split, &split_segments);
        let climbs: Vec<_> = split_segments
            .iter()
            .filter(|segment| segment.kind == SegmentKind::Climb)
            .collect();
        assert_eq!(climbs.len(), 2, "{}", report(&split, &split_segments));
        assert!(
            climbs
                .iter()
                .all(|climb| climb.average_grade_pct(&split) >= 3.0)
        );
    }

    #[test]
    fn a_flat_circle_is_a_sprint_and_the_lap() {
        let course = circle_course(
            "Flat circle",
            &[Span {
                smooth: false,
                len: 2_000.0,
                grade: 0.0,
            }],
        );
        let segments = detect(&course);
        assert_invariants(&course, &segments);
        assert_eq!(segments.len(), 2);
        assert_eq!(segments[1].kind, SegmentKind::Sprint);
        assert!((segments[1].length_m(course.length_m()) - 300.0).abs() < 1e-6);
        assert!(segments[1].average_grade_pct(&course).abs() < 1e-6);
    }

    #[test]
    fn authored_named_segments_override_detection_and_handle_reverse() {
        let spans = with_return(
            vec![
                hold(300.0, 0.0),
                smooth(40.0, 6.0),
                hold(900.0, 6.0),
                smooth(40.0, 0.0),
            ],
            -6.0,
        );
        let horizontal: f64 = spans.iter().map(|span| span.len).sum();
        let radius = horizontal / std::f64::consts::TAU;
        let mut grade_json = String::new();
        for (index, span) in spans.iter().enumerate() {
            if index > 0 {
                grade_json.push(',');
            }
            if span.smooth {
                grade_json.push_str(&format!(
                    r#"{{"type":"smooth","length_m":{:.10},"to_grade_pct":{:.10}}}"#,
                    span.len, span.grade
                ));
            } else {
                grade_json.push_str(&format!(
                    r#"{{"type":"hold","length_m":{:.10},"grade_pct":{:.10}}}"#,
                    span.len, span.grade
                ));
            }
        }
        let json = format!(
            r#"{{
                "name":"Named Loop",
                "start":{{"x":0.0,"z":0.0,"heading_rad":0.0}},
                "segments":[{{"type":"arc","radius_m":{radius:.10},"angle_rad":{angle:.10}}}],
                "grade":[{grade_json}],
                "named_segments":[
                    {{"id":"col-du-test","name":"Col du Test","kind":"climb","start_m":300.0,"end_m":1260.0,"category":"Cat 1"}},
                    {{"id":"downhill-bogus","name":"Not a Climb","kind":"climb","start_m":1400.0,"end_m":2100.0,"category":"Cat 4"}},
                    {{"id":"village-sprint","name":"Village Sprint","kind":"sprint","start_m":20.0,"end_m":260.0}}
                ]
            }}"#,
            angle = std::f64::consts::TAU,
        );
        let course = Course::from_str(&json).expect("named course");
        let segments = detect(&course);
        assert_eq!(segments.len(), 3, "{segments:?}");
        assert_eq!(segments[0].id, "lap");
        assert_eq!(segments[0].kind, SegmentKind::Lap);
        assert_eq!(segments[0].category, None);

        assert_eq!(segments[1].id, "col-du-test");
        assert_eq!(segments[1].name, "Col du Test");
        assert_eq!(segments[1].kind, SegmentKind::Climb);
        assert_eq!(segments[1].category.as_deref(), Some("Cat 1"));
        assert!((segments[1].start_m - 300.0).abs() < 1e-6);
        assert!((segments[1].end_m - 1260.0).abs() < 1e-6);

        assert_eq!(segments[2].id, "village-sprint");
        assert_eq!(segments[2].name, "Village Sprint");
        assert_eq!(segments[2].kind, SegmentKind::Sprint);
        assert_eq!(segments[2].category, None);

        // Reversing turns `col-du-test` into a descent (skipped), while
        // `downhill-bogus` becomes a real uphill climb and `village-sprint`
        // mirrors cleanly to travel distance.
        let reversed = course.reversed();
        let rev_segments = detect(&reversed);
        assert!(
            rev_segments.iter().any(|s| s.id == "lap"),
            "reversed course keeps lap"
        );
        assert!(
            rev_segments.iter().all(|s| s.id != "col-du-test"),
            "authored forward climb becomes a descent in reverse and must be skipped: {rev_segments:?}"
        );
        let rev_climb = rev_segments
            .iter()
            .find(|s| s.id == "downhill-bogus")
            .expect("authored segment uphill in reverse is kept");
        assert_eq!(rev_climb.category.as_deref(), Some("Cat 4"));
        let rev_sprint = rev_segments
            .iter()
            .find(|s| s.id == "village-sprint")
            .expect("sprint mirrored in reverse");
        let lap = reversed.length_m();
        assert!((rev_sprint.start_m - (lap - 260.0)).abs() < 1e-6);
        assert!((rev_sprint.end_m - (lap - 20.0)).abs() < 1e-6);

        // When ALL authored climbs are forward-only, reversing falls back to
        // auto-detecting the uphill climbs in the reverse direction.
        let forward_only_json = format!(
            r#"{{
                "name":"Forward Only",
                "start":{{"x":0.0,"z":0.0,"heading_rad":0.0}},
                "segments":[{{"type":"arc","radius_m":{radius:.10},"angle_rad":{angle:.10}}}],
                "grade":[{grade_json}],
                "named_segments":[
                    {{"id":"col-du-test","name":"Col du Test","kind":"climb","start_m":300.0,"end_m":1260.0,"category":"Cat 1"}},
                    {{"id":"village-sprint","name":"Village Sprint","kind":"sprint","start_m":20.0,"end_m":260.0}}
                ]
            }}"#,
            angle = std::f64::consts::TAU,
        );
        let forward_only = Course::from_str(&forward_only_json).expect("forward-only course");
        let rev_fallback = detect(&forward_only.reversed());
        assert!(
            rev_fallback.iter().any(|s| s.kind == SegmentKind::Climb),
            "reversed course without uphill authored climbs falls back to auto-detected climbs: {rev_fallback:?}"
        );
        assert!(
            rev_fallback.iter().all(|s| s.id != "col-du-test"),
            "downhill authored climb not included"
        );
        assert!(
            rev_fallback.iter().any(|s| s.id == "village-sprint"),
            "mirrored authored sprint still preserved when non-overlapping"
        );
    }

    struct Span {
        smooth: bool,
        len: f64,
        grade: f64,
    }

    fn hold(len: f64, grade: f64) -> Span {
        Span {
            smooth: false,
            len,
            grade,
        }
    }

    fn smooth(len: f64, grade: f64) -> Span {
        Span {
            smooth: true,
            len,
            grade,
        }
    }

    fn dip_spans() -> Vec<Span> {
        vec![
            hold(300.0, 0.0),
            smooth(40.0, 6.0),
            hold(450.0, 6.0),
            smooth(40.0, -1.0),
            hold(50.0, -1.0),
            smooth(40.0, 6.0),
            hold(450.0, 6.0),
            smooth(40.0, 0.0),
        ]
    }

    fn split_spans() -> Vec<Span> {
        vec![
            hold(250.0, 0.0),
            smooth(40.0, 6.0),
            hold(500.0, 6.0),
            smooth(40.0, 0.0),
            smooth(40.0, -4.0),
            hold(200.0, -4.0),
            smooth(40.0, 0.0),
            smooth(40.0, 6.0),
            hold(500.0, 6.0),
            smooth(40.0, 0.0),
        ]
    }

    fn net_gain(spans: &[Span]) -> f64 {
        let mut grade = 0.0;
        let mut gain = 0.0;
        for span in spans {
            if span.smooth {
                gain += span.len / 100.0 * (grade + span.grade) / 2.0;
                grade = span.grade;
            } else {
                gain += span.grade / 100.0 * span.len;
                grade = span.grade;
            }
        }
        gain
    }

    fn with_return(mut spans: Vec<Span>, descent_pct: f64) -> Vec<Span> {
        let smooth_len = 40.0;
        let into = smooth_len / 100.0 * descent_pct / 2.0;
        let out = smooth_len / 100.0 * descent_pct / 2.0;
        let so_far = net_gain(&spans) + into + out;
        let hold_len = -so_far / (descent_pct / 100.0);
        assert!(hold_len > 1.0, "descent {hold_len}");
        spans.push(smooth(smooth_len, descent_pct));
        spans.push(hold(hold_len, descent_pct));
        spans.push(smooth(smooth_len, 0.0));
        spans
    }

    fn circle_course(name: &str, spans: &[Span]) -> Course {
        let horizontal: f64 = spans.iter().map(|span| span.len).sum();
        let radius = horizontal / std::f64::consts::TAU;
        let mut grade_json = String::new();
        for (index, span) in spans.iter().enumerate() {
            if index > 0 {
                grade_json.push(',');
            }
            if span.smooth {
                grade_json.push_str(&format!(
                    r#"{{"type":"smooth","length_m":{:.10},"to_grade_pct":{:.10}}}"#,
                    span.len, span.grade
                ));
            } else {
                grade_json.push_str(&format!(
                    r#"{{"type":"hold","length_m":{:.10},"grade_pct":{:.10}}}"#,
                    span.len, span.grade
                ));
            }
        }
        let json = format!(
            r#"{{"name":{name:?},"start":{{"x":0.0,"z":0.0,"heading_rad":0.0}},"segments":[{{"type":"arc","radius_m":{radius:.10},"angle_rad":{angle:.10}}}],"grade":[{grade_json}]}}"#,
            name = name,
            radius = radius,
            angle = std::f64::consts::TAU,
        );
        Course::from_str(&json).unwrap_or_else(|err| panic!("build {name}: {err}\n{json}"))
    }
}
