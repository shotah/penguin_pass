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
#[path = "segment_tests.rs"]
mod tests;
