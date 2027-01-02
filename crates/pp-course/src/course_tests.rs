use std::str::FromStr;

use super::*;
use crate::parse::{GradeSpan, smoothstep_integral};

fn pos_dist(a: [f32; 3], b: [f32; 3]) -> f32 {
    let dx = a[0] - b[0];
    let dy = a[1] - b[1];
    let dz = a[2] - b[2];
    (dx * dx + dy * dy + dz * dz).sqrt()
}

fn heading_of(tangent: [f32; 3]) -> f64 {
    f64::from(tangent[2]).atan2(f64::from(tangent[0]))
}

#[test]
fn left_quarter_circle_ends_north_of_east() {
    let (x, z, h) = sample_arc(
        0.0,
        0.0,
        0.0,
        10.0,
        std::f64::consts::FRAC_PI_2,
        10.0 * std::f64::consts::FRAC_PI_2,
    );
    assert!((x - 10.0).abs() < 1e-9, "{x}");
    assert!((z - 10.0).abs() < 1e-9, "{z}");
    assert!((h - std::f64::consts::FRAC_PI_2).abs() < 1e-9, "{h}");
}

#[test]
fn right_hairpin_from_west_offsets_north() {
    let r = 36.0;
    let (x, z, h) = sample_arc(
        0.0,
        0.0,
        std::f64::consts::PI,
        r,
        -std::f64::consts::PI,
        r * std::f64::consts::PI,
    );
    assert!(x.abs() < 1e-8, "{x}");
    assert!((z - 2.0 * r).abs() < 1e-8, "{z}");
    assert!(angle_diff(h, 0.0).abs() < 1e-8, "{h}");
}

#[test]
fn smoothstep_full_integral_is_half() {
    assert!((smoothstep_integral(1.0) - 0.5).abs() < 1e-12);
}

#[test]
fn wave_ascent_matches_the_closed_form() {
    let length = 800.0;
    let span = GradeSpan::Wave {
        length,
        amplitude_pct: 5.0,
        cycles: 2,
    };
    let (up, down) = span.ascent_descent();
    let expected = 0.05 * length / std::f64::consts::PI;
    assert!((up - expected).abs() < 1e-9, "{up} vs {expected}");
    assert!((down - expected).abs() < 1e-9);
    assert!(span.elev_gain(length).abs() < 1e-9);
}

#[test]
fn lonely_road_loads_closes_and_reverses() {
    let course = Course::lonely_road();
    assert_eq!(course.name(), "Lonely Road");
    let length = course.length_m();
    assert!((length - 18_000.0).abs() <= 100.0, "lap length {length} m");

    let p0 = course.position_at(0.0);
    let p_end = course.position_at(length);
    assert!(pos_dist(p0, p_end) < 1e-2, "seam {p0:?} vs {p_end:?}");
    assert!(course.elevation_at(0.0).abs() < 1e-2);
    assert!(course.elevation_at(length).abs() < 1e-2);

    let mut min_g = f32::MAX;
    let mut max_g = f32::MIN;
    let mut d = 0.0;
    while d <= length {
        let g = course.grade_pct_at(d);
        min_g = min_g.min(g);
        max_g = max_g.max(g);
        d += 10.0;
    }
    assert!(max_g <= 3.8, "max grade {max_g}%");
    assert!(min_g >= -3.5, "min grade {min_g}%");
    assert!(f64::from(course.total_ascent_m()) >= 100.0);
    assert!(f64::from(course.total_ascent_m()) <= 150.0);

    let mut longest_straight = 0.0_f64;
    let mut run = 0.0_f64;
    let mut prev = heading_of(course.tangent_at(0.0));
    let step = 5.0;
    let mut dist = 0.0;
    while dist < length {
        dist += step;
        let h = heading_of(course.tangent_at(dist));
        let dh = angle_diff(h, prev).abs();
        if dh < 1.0e-4 {
            run += step;
        } else {
            longest_straight = longest_straight.max(run);
            run = 0.0;
        }
        prev = h;
    }
    longest_straight = longest_straight.max(run);
    assert!(
        (800.0..=1_850.0).contains(&longest_straight),
        "longest near-straight run {longest_straight} m"
    );

    let backward = course.reversed();
    assert!(backward.is_reversed());
    let mirrored = (length - length * 0.42).rem_euclid(length);
    let gap = (backward.elevation_at(length * 0.42) - course.elevation_at(mirrored)).abs();
    assert!(gap < 1.0e-2_f32, "{gap}");
    let back = backward.reversed();
    assert!(!back.is_reversed());
    assert!((back.length_m() - length).abs() < 1e-6);
}

#[test]
fn penguin_pass_is_closed_by_default() {
    let course = Course::penguin_pass();
    assert!(course.is_closed());
}

#[test]
fn open_course_json_parses_without_closing() {
    let json = r#"{
        "name": "Open stub",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 1200.0}],
        "grade": [
            {"type": "hold", "length_m": 600.0, "grade_pct": 2.0},
            {"type": "hold", "length_m": 600.0, "grade_pct": -1.0}
        ]
    }"#;
    let course = Course::from_str(json).expect("open course");
    assert!(!course.is_closed());
    assert!((course.length_m() - 1200.0).abs() < 0.5);
    assert!((course.position_at(0.0)[0] - 0.0).abs() < 1e-3);
    let end = course.position_at(course.length_m());
    assert!((end[0] - 1200.0).abs() < 1.0, "end {end:?}");
}

#[test]
fn open_course_clamps_distance_past_the_end() {
    let json = r#"{
        "name": "Open",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 400.0}],
        "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 0.0}]
    }"#;
    let course = Course::from_str(json).unwrap();
    let at_end = course.position_at(400.0);
    let past = course.position_at(900.0);
    assert_eq!(at_end, past);
}

#[test]
fn closed_course_still_rejects_an_open_polyline() {
    let json = r#"{
        "name": "Broken",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 500.0}],
        "grade": [{"type": "hold", "length_m": 500.0, "grade_pct": 0.0}]
    }"#;
    let err = Course::from_str(json).unwrap_err();
    assert!(err.to_string().contains("path does not close"), "{}", err);
}

#[test]
fn penguin_pass_length_seam_and_tangent() {
    let course = Course::penguin_pass();
    assert_eq!(course.name(), "Penguin Pass");
    let length = course.length_m();
    assert!(
        (length - 16_500.0).abs() <= 10.0,
        "lap length {length} m is outside 16500 ± 10"
    );

    let p0 = course.position_at(0.0);
    let p_end = course.position_at(length);
    let p_neg = course.position_at(-length);
    assert!(
        pos_dist(p0, p_end) < 1e-2,
        "seam position {p0:?} vs {p_end:?}"
    );
    assert!(pos_dist(p0, p_neg) < 1e-2, "negative wrap {p_neg:?}");

    let t0 = course.tangent_at(0.0);
    let t_end = course.tangent_at(length);
    let dot = t0[0] * t_end[0] + t0[1] * t_end[1] + t0[2] * t_end[2];
    assert!(
        dot > 0.9999,
        "seam heading dot {dot}, t0 {t0:?} t_end {t_end:?}"
    );

    // 1 m of parameter is 1 m of road, including across the start line.
    let steps = length.floor() as usize;
    for i in 0..steps {
        let d0 = i as f64;
        let d1 = d0 + 1.0;
        let dist = pos_dist(course.position_at(d0), course.position_at(d1));
        assert!((dist - 1.0).abs() < 0.01, "3D step at {d0} m was {dist} m");
    }
}

#[test]
fn penguin_pass_grade_ascent_and_datum() {
    let course = Course::penguin_pass();
    let length = course.length_m();
    let mut min_g = f32::MAX;
    let mut max_g = f32::MIN;
    let mut max_jump = 0.0f32;
    let mut up = 0.0f64;
    let mut down = 0.0f64;
    let mut min_elev = f32::MAX;
    let mut d = 0.0;
    let mut prev_g = course.grade_pct_at(0.0);
    while d < length {
        let g = course.grade_pct_at(d);
        assert!(
            (-12.0..=12.0).contains(&g),
            "grade {g}% at {d} m is outside ±12%"
        );
        min_g = min_g.min(g);
        max_g = max_g.max(g);
        let elev = course.elevation_at(d);
        min_elev = min_elev.min(elev);
        let d2 = (d + 1.0).min(length);
        let g2 = course.grade_pct_at(d2);
        let jump = (g2 - prev_g).abs();
        max_jump = max_jump.max(jump);
        let dy = f64::from(course.elevation_at(d2) - elev);
        if dy >= 0.0 {
            up += dy;
        } else {
            down -= dy;
        }
        prev_g = g2;
        if d2 <= d {
            break;
        }
        d = d2;
    }
    assert!(
        max_jump <= 1.5,
        "grade jump {max_jump}% exceeds 1.5% per meter (range {min_g}..{max_g})"
    );
    // Samples telescope around a closed loop, so the positive and
    // negative elevation changes differ only by rounding.
    assert!(
        (up - down).abs() < 0.05,
        "ascent {up} m vs descent {down} m"
    );
    let ascent = f64::from(course.total_ascent_m());
    assert!(
        (620.0..=680.0).contains(&ascent),
        "total ascent {ascent} m is outside 620..=680"
    );
    assert!(
        (ascent - up).abs() < 0.5,
        "analytic ascent {ascent} vs sampled {up}"
    );
    assert!(
        min_elev >= -0.05,
        "road drops below the start datum: {min_elev} m"
    );
    assert!(course.elevation_at(0.0).abs() < 1e-3);
}

#[test]
fn penguin_pass_turn_radius_is_at_least_12m() {
    let course = Course::penguin_pass();
    let steps = course.length_m().floor() as usize;
    let mut min_radius = f64::MAX;
    for i in 0..steps {
        let d0 = i as f64;
        let d1 = d0 + 1.0;
        let p0 = course.position_at(d0);
        let p1 = course.position_at(d1);
        let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
        let dh = angle_diff(
            heading_of(course.tangent_at(d1)),
            heading_of(course.tangent_at(d0)),
        )
        .abs();
        if horiz < 1e-3 || dh < 1e-6 {
            continue;
        }
        let radius = horiz / dh;
        min_radius = min_radius.min(radius);
    }
    assert!(
        min_radius >= 36.0,
        "minimum horizontal radius {min_radius} m is under 36 m"
    );
}

#[test]
fn penguin_pass_clearance_and_footprint() {
    let course = Course::penguin_pass();
    let length = course.length_m();
    // Points farther than this along the centerline (the short way
    // around the loop) are not a consecutive stretch. 220 m exceeds one
    // 180-degree R=60 m hairpin arc (~188.5 m) so points along the same
    // turn are not flagged, while parallel switchback legs (120 m apart)
    // are checked rather than exempted.
    let consecutive_m = 220.0;
    let n = length.round() as usize;
    let step = length / n as f64;
    let points: Vec<(f64, f64)> = (0..n)
        .map(|i| {
            let p = course.position_at(i as f64 * step);
            (f64::from(p[0]), f64::from(p[2]))
        })
        .collect();
    let mut min_sq = f64::MAX;
    let mut min_pair = (0usize, 0usize);
    for i in 0..n {
        for j in (i + 1)..n {
            let along = (j - i) as f64 * step;
            let short = along.min(length - along);
            if short <= consecutive_m {
                continue;
            }
            let dx = points[j].0 - points[i].0;
            let dz = points[j].1 - points[i].1;
            let dsq = dx * dx + dz * dz;
            if dsq < min_sq {
                min_sq = dsq;
                min_pair = (i, j);
            }
        }
    }
    let min_clear = min_sq.sqrt();
    let (i, j) = min_pair;
    assert!(
        min_clear >= 110.0,
        "plan clearance {min_clear} m between {i} m and {j} m (limit 110 m, ignoring stretches within {consecutive_m} m)"
    );

    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for (x, z) in points {
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
    }
    let dx = max_x - min_x;
    let dz = max_z - min_z;
    assert!(dx <= 8_200.0 && dz <= 8_200.0, "footprint {dx} m by {dz} m");
    let cx = 0.5 * (min_x + max_x);
    let cz = 0.5 * (min_z + max_z);
    assert!(
        cx.abs() < 15.0 && cz.abs() < 15.0,
        "footprint center ({cx}, {cz}) is far from the origin"
    );
}

#[test]
fn sampling_wraps_and_grade_matches_elevation() {
    let course = Course::penguin_pass();
    let length = course.length_m();
    let mut d = 0.0;
    while d <= length {
        let p = course.position_at(d);
        let wrapped = course.position_at(d + 2.0 * length);
        let negative = course.position_at(d - length);
        assert!(pos_dist(p, wrapped) < 1e-2, "wrap at {d}");
        assert!(pos_dist(p, negative) < 1e-2, "negative at {d}");
        assert!((p[1] - course.elevation_at(d)).abs() < 1e-4);

        let t = course.tangent_at(d);
        let mag = (t[0] * t[0] + t[1] * t[1] + t[2] * t[2]).sqrt();
        assert!((mag - 1.0).abs() < 1e-5, "tangent mag {mag} at {d}");

        let ahead = course.position_at(d + 1.0);
        let dx = ahead[0] - p[0];
        let dy = ahead[1] - p[1];
        let dz = ahead[2] - p[2];
        let step = (dx * dx + dy * dy + dz * dz).sqrt();
        let dot = t[0] * dx + t[1] * dy + t[2] * dz;
        assert!(step > 0.5 && dot / step > 0.99, "tangent diverges at {d}");

        // Derived grade uses a sliding window, so compare against the
        // same windowed rise over run.
        let half = crate::centerline::GRADE_WINDOW_M * 0.5;
        let y0 = course.elevation_at(d - half);
        let y1 = course.elevation_at(d + half);
        let p0 = course.position_at(d - half);
        let p1 = course.position_at(d + half);
        let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
        assert!(horiz > 0.2, "horizontal step collapsed at {d}");
        let finite = 100.0 * f64::from(y1 - y0) / horiz;
        let grade = f64::from(course.grade_pct_at(d));
        assert!(
            (grade - finite).abs() < 0.35,
            "grade {grade}% vs windowed rise/run {finite}% at {d} m"
        );

        d += 100.0;
    }

    let profile = course.profile(250.0);
    assert!(profile.len() > 10);
    assert!(profile[0].distance_m.abs() < 1e-9);
    let last = profile.last().expect("profile has a point");
    assert!((last.distance_m - length).abs() < 1e-6);
    for window in profile.windows(2) {
        assert!(window[1].distance_m > window[0].distance_m);
        // The last segment closes the lap, so it can be a hair longer
        // than the requested step when the length is not a multiple.
        assert!(window[1].distance_m - window[0].distance_m <= 250.0 + 1e-3);
        let elev = course.elevation_at(window[0].distance_m);
        assert!((elev - window[0].elevation_m).abs() < 1e-4);
    }
    assert!(course.profile(0.0).is_empty());
    assert!(course.profile(f64::NAN).is_empty());
}

#[test]
fn invalid_descriptions_are_errors() {
    let err = Course::from_str("{").unwrap_err();
    assert!(err.to_string().contains("invalid JSON"), "{err}");

    let err = Course::from_str(
        r#"{"name":"  ","start":{"x":0,"z":0,"heading_rad":0},"segments":[{"type":"line","length_m":10}],"grade":[{"type":"hold","length_m":10,"grade_pct":0}]}"#,
    )
    .unwrap_err();
    assert!(err.to_string().contains("name"), "{err}");

    let open = serde_json::json!({
        "name": "Open",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 100.0}],
        "grade": [{"type": "hold", "length_m": 100.0, "grade_pct": 0.0}]
    });
    let err = Course::from_str(&open.to_string()).unwrap_err();
    assert!(err.to_string().contains("does not close"), "{err}");

    let angle = std::f64::consts::TAU;
    let radius = 40.0;
    let length = radius * angle;
    let jumped = serde_json::json!({
        "name": "Jump",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": angle}],
        "grade": [
            {"type": "hold", "length_m": length / 2.0, "grade_pct": 0.0},
            {"type": "hold", "length_m": length / 2.0, "grade_pct": 5.0}
        ]
    });
    let err = Course::from_str(&jumped.to_string()).unwrap_err();
    assert!(err.to_string().contains("grade jump"), "{err}");

    let climbed = serde_json::json!({
        "name": "Net climb",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": angle}],
        "grade": [
            {"type": "smooth", "length_m": length / 2.0, "to_grade_pct": 4.0},
            {"type": "smooth", "length_m": length / 2.0, "to_grade_pct": 0.0}
        ]
    });
    let err = Course::from_str(&climbed.to_string()).unwrap_err();
    assert!(err.to_string().contains("net elevation"), "{err}");
}

fn grade_samples(course: &Course) -> Vec<(f64, f32)> {
    let steps = course.length_m().floor() as usize;
    (0..steps)
        .map(|i| {
            let distance = i as f64;
            (distance, course.grade_pct_at(distance))
        })
        .collect()
}

/// Climb from the first sustained rise through the kick, stopping where
/// the grade falls away onto the ridge.
fn climb_bounds(samples: &[(f64, f32)]) -> (f64, f64) {
    let start = samples
        .iter()
        .find(|(_, grade)| *grade > 2.0)
        .map(|(distance, _)| *distance)
        .expect("climb starts");
    let mut seen_kick = false;
    let mut end = start;
    for (distance, grade) in samples.iter().copied().filter(|(d, _)| *d >= start) {
        if grade >= 9.0 {
            seen_kick = true;
        }
        if seen_kick && grade < 1.0 {
            end = distance;
            break;
        }
    }
    (start, end)
}

fn descent_bounds(samples: &[(f64, f32)], climb_end: f64) -> (f64, f64) {
    // The ridge wave also dips below -2%. The descent is the first stretch
    // that stays steeper than -8% for 40 m.
    let start = samples
        .windows(40)
        .find(|window| window[0].0 >= climb_end && window.iter().all(|(_, grade)| *grade < -8.0))
        .map(|window| window[0].0)
        .expect("descent starts");
    let mut end = samples
        .last()
        .map(|(distance, _)| *distance)
        .unwrap_or(start);
    for (distance, grade) in samples.iter().copied().filter(|(d, _)| *d >= start) {
        if grade > -1.0 {
            end = distance;
            break;
        }
    }
    (start, end)
}

fn stddev(values: &[f32]) -> f64 {
    let n = values.len() as f64;
    let mean = values.iter().map(|value| f64::from(*value)).sum::<f64>() / n;
    let variance = values
        .iter()
        .map(|value| {
            let delta = f64::from(*value) - mean;
            delta * delta
        })
        .sum::<f64>()
        / n;
    variance.sqrt()
}

/// Runs where the grade stays inside a 0.3 point band for at least `min_len` meters.
fn plateaus(samples: &[(f64, f32)], min_len: f64) -> Vec<(f64, f64, f32)> {
    let mut found = Vec::new();
    let mut index = 0;
    while index < samples.len() {
        let origin = samples[index].1;
        let mut end = index;
        while end + 1 < samples.len()
            && (samples[end + 1].1 - origin).abs() <= 0.3
            && samples[end + 1].0 - samples[index].0 <= 5_000.0
        {
            end += 1;
        }
        let length = samples[end].0 - samples[index].0;
        if length >= min_len {
            let mean = samples[index..=end]
                .iter()
                .map(|(_, grade)| f64::from(*grade))
                .sum::<f64>()
                / (end - index + 1) as f64;
            found.push((samples[index].0, samples[end].0, mean as f32));
            index = end + 1;
        } else {
            index += 1;
        }
    }
    found
}

fn distinct_pitches(means: &[f32], gap: f32) -> usize {
    let mut ordered = means.to_vec();
    ordered.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mut count = 1usize;
    let mut last = ordered[0];
    for value in ordered.iter().skip(1).copied() {
        if value - last >= gap {
            count += 1;
            last = value;
        }
    }
    count
}

fn longest_in_band(samples: &[(f64, f32)], lo: f32, hi: f32) -> Option<(f64, f64)> {
    let mut best: Option<(f64, f64)> = None;
    let mut run_start: Option<f64> = None;
    for (distance, grade) in samples {
        if (lo..=hi).contains(grade) {
            if run_start.is_none() {
                run_start = Some(*distance);
            }
        } else if let Some(start) = run_start.take() {
            best = longer_run(best, start, *distance);
        }
    }
    if let Some(start) = run_start
        && let Some((last, _)) = samples.last()
    {
        best = longer_run(best, start, *last);
    }
    best
}

fn longer_run(best: Option<(f64, f64)>, start: f64, end: f64) -> Option<(f64, f64)> {
    match best {
        Some((open, close)) if close - open >= end - start => best,
        _ => Some((start, end)),
    }
}

#[test]
fn penguin_pass_climb_is_not_one_pitch() {
    let course = Course::penguin_pass();
    let samples = grade_samples(&course);
    let (start, end) = climb_bounds(&samples);
    let climb: Vec<(f64, f32)> = samples
        .iter()
        .copied()
        .filter(|(distance, _)| *distance >= start && *distance < end)
        .collect();
    let pitches: Vec<f32> = plateaus(&climb, 80.0)
        .into_iter()
        .map(|(_, _, mean)| mean)
        .filter(|mean| *mean > 2.0)
        .collect();
    let distinct = distinct_pitches(&pitches, 1.5);
    assert!(
        distinct >= 4,
        "climb plateaus {pitches:?} collapse to {distinct} pitches; a constant ramp would be 1"
    );
    let values: Vec<f32> = climb.iter().map(|(_, grade)| *grade).collect();
    let spread = stddev(&values);
    // A single 8% ramp stays near 0.5 once the opening transition is
    // excluded by the plateau count; the spread here is the whole climb,
    // including transitions, and a flat ramp still lands well under 1.2.
    assert!(
        spread > 1.2,
        "climb grade standard deviation {spread:.2} is too small for a varied pitch (bounds {start:.0}..{end:.0})"
    );
}

#[test]
fn penguin_pass_climb_has_a_breather_and_a_kick() {
    let course = Course::penguin_pass();
    let samples = grade_samples(&course);
    let (start, end) = climb_bounds(&samples);
    let span = end - start;
    let climb: Vec<(f64, f32)> = samples
        .iter()
        .copied()
        .filter(|(distance, _)| *distance >= start && *distance < end)
        .collect();
    let breather = longest_in_band(&climb, 1.5, 2.5).expect("breather run");
    let breather_len = breather.1 - breather.0;
    let breather_mid = (breather.0 + breather.1) * 0.5;
    assert!(
        (400.0..=850.0).contains(&breather_len),
        "breather length {breather_len:.0} m ({breather:?})"
    );
    let breather_fraction = (breather_mid - start) / span;
    assert!(
        (0.25..=0.60).contains(&breather_fraction),
        "breather sits at {breather_fraction:.2} of the climb, not around the middle"
    );
    let kick = longest_in_band(&climb, 10.2, 11.0).expect("kick run");
    let kick_len = kick.1 - kick.0;
    let kick_mid = (kick.0 + kick.1) * 0.5;
    assert!(
        (450.0..=1_600.0).contains(&kick_len),
        "kick length {kick_len:.0} m ({kick:?})"
    );
    let kick_fraction = (kick_mid - start) / span;
    assert!(
        kick_fraction >= 0.66,
        "kick midpoint is at {kick_fraction:.2} of the climb, not in the upper third"
    );
}

#[test]
fn penguin_pass_descent_changes_pitch() {
    let course = Course::penguin_pass();
    let samples = grade_samples(&course);
    let (climb_start, climb_end) = climb_bounds(&samples);
    let (descent_start, descent_end) = descent_bounds(&samples, climb_end);
    let descent: Vec<(f64, f32)> = samples
        .iter()
        .copied()
        .filter(|(distance, _)| *distance >= descent_start && *distance < descent_end)
        .collect();
    let values: Vec<f32> = descent.iter().map(|(_, grade)| *grade).collect();
    let spread = stddev(&values);
    assert!(
        spread > 1.0,
        "descent grade standard deviation {spread:.2} still looks like one ramp"
    );
    let easing = longest_in_band(&descent, -7.5, -4.5).expect("descent easing");
    assert!(
        easing.1 - easing.0 >= 80.0,
        "descent easing is only {:.0} m",
        easing.1 - easing.0
    );
    let steep = longest_in_band(&descent, -12.0, -9.0).expect("steep descent");
    assert!(
        steep.1 - steep.0 >= 100.0,
        "steep descent run is only {:.0} m",
        steep.1 - steep.0
    );
    let ridge: Vec<f32> = samples
        .iter()
        .filter(|(distance, _)| *distance >= climb_end && *distance < descent_start)
        .map(|(_, grade)| *grade)
        .collect();
    let ridge_max = ridge.iter().copied().fold(f32::MIN, f32::max);
    let ridge_min = ridge.iter().copied().fold(f32::MAX, f32::min);
    assert!(
        ridge_max > 2.0 && ridge_min < -3.0,
        "ridge between {climb_end:.0} and {descent_start:.0} spans {ridge_min:.1}..{ridge_max:.1}, climb started at {climb_start:.0}"
    );
}

#[test]
fn reversed_toggles_and_round_trips() {
    let course = Course::penguin_pass();
    assert!(!course.is_reversed());
    assert_eq!(course.name(), "Penguin Pass");
    let backward = course.reversed();
    assert!(backward.is_reversed());
    assert_eq!(backward.name(), course.name());
    assert_eq!(backward.length_m(), course.length_m());
    assert_eq!(backward.total_ascent_m(), course.total_ascent_m());
    let restored = backward.reversed();
    assert!(!restored.is_reversed());
    let length = course.length_m();
    for i in 0..500 {
        let d = length * i as f64 / 500.0;
        assert_eq!(
            course.position_at(d),
            restored.position_at(d),
            "position at {d}"
        );
        assert_eq!(course.elevation_at(d), restored.elevation_at(d));
        assert_eq!(course.tangent_at(d), restored.tangent_at(d));
        assert_eq!(course.grade_pct_at(d), restored.grade_pct_at(d));
    }
}

#[test]
fn reversed_start_line_is_the_datum() {
    let course = Course::penguin_pass().reversed();
    let length = course.length_m();
    assert_eq!(course.position_at(0.0), course.position_at(length));
    assert_eq!(course.elevation_at(0.0), 0.0);
    assert_eq!(course.elevation_at(length), 0.0);
}

#[test]
fn reversed_tangent_matches_the_chord() {
    let course = Course::penguin_pass().reversed();
    let length = course.length_m();
    let n = 200;
    for i in 0..n {
        let d = length * i as f64 / n as f64;
        let t = course.tangent_at(d);
        let mag = (t[0] * t[0] + t[1] * t[1] + t[2] * t[2]).sqrt();
        assert!((mag - 1.0).abs() < 1e-5, "tangent mag {mag} at {d}");
        let behind = course.position_at(d - 0.5);
        let ahead = course.position_at(d + 0.5);
        let dx = ahead[0] - behind[0];
        let dy = ahead[1] - behind[1];
        let dz = ahead[2] - behind[2];
        let chord = (dx * dx + dy * dy + dz * dz).sqrt();
        assert!(chord > 0.5, "chord {chord} at {d}");
        let dot = (t[0] * dx + t[1] * dy + t[2] * dz) / chord;
        assert!(dot > 0.999, "tangent dot {dot} at {d} m, tangent {t:?}");
    }
}

#[test]
fn reversed_grade_matches_elevation_slope() {
    let forward = Course::penguin_pass();
    let course = forward.reversed();
    let length = course.length_m();
    let steps = length.floor() as usize;
    for i in 0..steps {
        let d = i as f64;
        let wrapped = d.rem_euclid(length);
        let d_fwd = (length - wrapped).rem_euclid(length);
        let stored = -forward.grade_pct_at(d_fwd);
        assert_eq!(course.grade_pct_at(d), stored, "grade sign at {d}");

        let half = crate::centerline::GRADE_WINDOW_M * 0.5;
        let y0 = course.elevation_at(d - half);
        let y1 = course.elevation_at(d + half);
        let p0 = course.position_at(d - half);
        let p1 = course.position_at(d + half);
        let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
        assert!(horiz > 0.4, "horizontal step collapsed at {d}");
        let slope = f64::from(y1 - y0) / horiz;
        let grade = f64::from(course.grade_pct_at(d)) / 100.0;
        assert!(
            (grade - slope).abs() < 4.0e-3,
            "grade {grade} vs slope {slope} at {d} m"
        );
    }
}

#[test]
fn reversed_profile_mirrors_forward() {
    let course = Course::penguin_pass();
    let forward = course.profile(64.0);
    let backward = course.reversed().profile(64.0);
    assert_eq!(forward.len(), backward.len());
    assert!(forward.len() > 2);
    let length = course.length_m();
    for (fwd, rev) in forward.iter().zip(&backward) {
        assert!((fwd.distance_m - rev.distance_m).abs() < 1e-9);
        let wrapped = fwd.distance_m.rem_euclid(length);
        let d_fwd = (length - wrapped).rem_euclid(length);
        assert_eq!(
            rev.elevation_m,
            course.elevation_at(d_fwd),
            "profile at {} m",
            fwd.distance_m
        );
    }
}

#[test]
fn reversed_ascent_matches_integrated_climbs() {
    let forward = Course::penguin_pass();
    let course = forward.reversed();
    let length = course.length_m();
    let mut up = 0.0_f64;
    let mut down = 0.0_f64;
    let mut d = 0.0;
    while d < length {
        let d2 = (d + 1.0).min(length);
        let dy = f64::from(course.elevation_at(d2) - course.elevation_at(d));
        if dy >= 0.0 {
            up += dy;
        } else {
            down -= dy;
        }
        if d2 <= d {
            break;
        }
        d = d2;
    }
    assert!(
        (up - down).abs() < 0.05,
        "ascent {up} m vs descent {down} m"
    );
    let ascent = f64::from(course.total_ascent_m());
    assert_eq!(course.total_ascent_m(), forward.total_ascent_m());
    assert!(
        (ascent - up).abs() < 0.5,
        "analytic ascent {ascent} vs sampled {up}"
    );
}

#[test]
fn route_metadata_defaults_and_validation() {
    let radius = 40.0;
    let length = radius * std::f64::consts::TAU;
    let minimal = serde_json::json!({
        "name": "Tiny",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&minimal.to_string()).expect("minimal");
    assert_eq!(course.theme(), "alpine");
    assert_eq!(course.mood(), "energetic");
    assert_eq!(course.description(), "");
    assert!(course.bots());
    assert!(course.arcade());

    let full = serde_json::json!({
        "name": "Custom",
        "description": " A desert loop ",
        "theme": "desert",
        "mood": "solitary",
        "bots": false,
        "arcade": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&full.to_string()).expect("full");
    assert_eq!(course.theme(), "desert");
    assert_eq!(course.mood(), "solitary");
    assert_eq!(course.description(), "A desert loop");
    assert!(!course.bots());
    assert!(!course.arcade());
    let reversed = course.reversed();
    assert_eq!(reversed.theme(), "desert");
    assert_eq!(reversed.mood(), "solitary");
    assert_eq!(reversed.description(), "A desert loop");
    assert!(!reversed.bots());
    assert!(!reversed.arcade());

    let mut bad_mood = minimal.clone();
    bad_mood.as_object_mut().unwrap().insert(
        "mood".to_owned(),
        serde_json::Value::String("jazz".to_owned()),
    );
    assert!(Course::from_str(&bad_mood.to_string()).is_err());

    let mut bad_theme = minimal.clone();
    let bad = bad_theme.as_object_mut().unwrap();
    bad.insert(
        "theme".to_owned(),
        serde_json::Value::String("../bad".to_owned()),
    );
    assert!(Course::from_str(&bad_theme.to_string()).is_err());
}

#[test]
fn zone_music_parses_validates_and_zone_at_preserves() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("measure")
        .length_m();
    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([
            {
                "id": "village",
                "start_m": 0.0,
                "end_m": lap * 0.5,
                "music": "Village"
            },
            {
                "id": "climb",
                "start_m": lap * 0.5,
                "end_m": lap,
                "music": "Drive,Heroic"
            }
        ]),
    );
    let course = Course::from_str(&json.to_string()).expect("zones with music");
    assert_eq!(course.zones()[0].music.as_deref(), Some("village"));
    assert_eq!(course.zones()[1].music.as_deref(), Some("drive,heroic"));

    let mut track_json = tiny_loop_json();
    track_json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([{
            "id": "town",
            "start_m": 0.0,
            "end_m": lap,
            "music": "track:town-theme-rpg.mp3"
        }]),
    );
    let track_course = Course::from_str(&track_json.to_string()).expect("track zone");
    assert_eq!(
        track_course.zones()[0].music.as_deref(),
        Some("track:town-theme-rpg.mp3")
    );
    assert_eq!(
        track_course.zone_at(lap * 0.25).unwrap().music.as_deref(),
        Some("track:town-theme-rpg.mp3")
    );

    let mut silent_json = tiny_loop_json();
    silent_json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([{
            "id": "quiet",
            "start_m": 0.0,
            "end_m": lap,
            "music": "silent"
        }]),
    );
    let silent_course = Course::from_str(&silent_json.to_string()).expect("silent zone");
    assert_eq!(
        silent_course.zone_at(1.0).unwrap().music.as_deref(),
        Some("silent")
    );

    let mut bad_json = tiny_loop_json();
    bad_json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([{
            "id": "bad",
            "start_m": 0.0,
            "end_m": lap,
            "music": "jazzercise"
        }]),
    );
    let bad_err = Course::from_str(&bad_json.to_string()).expect_err("invalid zone music");
    assert!(
        bad_err.to_string().contains("zone 0 music"),
        "unexpected error: {bad_err}"
    );

    let mut mirror_json = tiny_loop_json();
    mirror_json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([{
            "id": "balcony",
            "start_m": lap * 0.4,
            "end_m": lap * 0.6,
            "music": "bright,cruise",
            "enclosure": "open-right",
            "cut_side": "left"
        }]),
    );
    let mirror_course = Course::from_str(&mirror_json.to_string()).expect("mirror zone");
    let forward_mid = lap * 0.5;
    assert_eq!(
        mirror_course.zone_at(forward_mid).unwrap().music.as_deref(),
        Some("bright,cruise")
    );
    let rev = mirror_course.reversed();
    let rev_mid = lap - forward_mid;
    assert_eq!(
        rev.zone_at(rev_mid).unwrap().music.as_deref(),
        Some("bright,cruise")
    );
}

#[test]
fn named_segment_music_parses_and_named_segment_lookup() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("measure")
        .length_m();
    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "named_segments".to_owned(),
        serde_json::json!([
            {
                "id": "col_test",
                "name": "Test Climb",
                "kind": "climb",
                "start_m": 10.0,
                "end_m": lap * 0.5,
                "music": "heroic"
            },
            {
                "id": "boss_battle",
                "name": "Boss Sprint",
                "kind": "sprint",
                "start_m": lap * 0.6,
                "end_m": lap * 0.9,
                "music": "track:battle-theme-a.mp3"
            }
        ]),
    );
    let course = Course::from_str(&json.to_string()).expect("named segments");
    let climb = course.named_segment("col_test").expect("climb segment");
    assert_eq!(climb.music.as_deref(), Some("heroic"));
    let sprint = course.named_segment("boss_battle").expect("sprint segment");
    assert_eq!(sprint.music.as_deref(), Some("track:battle-theme-a.mp3"));
    assert!(course.named_segment("missing").is_none());

    let mut bad_json = tiny_loop_json();
    bad_json.as_object_mut().unwrap().insert(
        "named_segments".to_owned(),
        serde_json::json!([{
            "id": "bad_music",
            "name": "Bad",
            "kind": "climb",
            "start_m": 0.0,
            "end_m": lap * 0.5,
            "music": "unknown"
        }]),
    );
    let bad_err = Course::from_str(&bad_json.to_string()).expect_err("invalid segment music");
    assert!(
        bad_err.to_string().contains("named_segment 0 music"),
        "unexpected error: {bad_err}"
    );
}

#[test]
fn music_altitude_parses_validates_and_reverses() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("measure")
        .length_m();
    assert!(
        Course::from_str(&tiny_loop_json().to_string())
            .unwrap()
            .music_altitude()
            .is_empty()
    );

    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "music_altitude".to_owned(),
        serde_json::json!([
            {"max_m": 500.0, "music": "village"},
            {"min_m": 500.0, "max_m": 1500.0, "music": "drive,heroic"},
            {"min_m": 1500.0, "music": "void"}
        ]),
    );
    let course = Course::from_str(&json.to_string()).expect("music_altitude");
    let bands = course.music_altitude();
    assert_eq!(bands.len(), 3);
    assert_eq!(bands[0].max_m, Some(500.0));
    assert_eq!(bands[0].music, "village");
    assert_eq!(bands[1].min_m, Some(500.0));
    assert_eq!(bands[1].max_m, Some(1500.0));
    assert_eq!(bands[1].music, "drive,heroic");
    assert_eq!(bands[2].min_m, Some(1500.0));
    assert_eq!(bands[2].max_m, None);
    assert_eq!(bands[2].music, "void");
    assert_eq!(course.reversed().music_altitude(), bands);

    let mut bad_bounds = tiny_loop_json();
    bad_bounds.as_object_mut().unwrap().insert(
        "music_altitude".to_owned(),
        serde_json::json!([{"min_m": 800.0, "max_m": 400.0, "music": "cruise"}]),
    );
    let bounds_err = Course::from_str(&bad_bounds.to_string()).expect_err("inverted band");
    assert!(
        bounds_err
            .to_string()
            .contains("min_m must be less than max_m"),
        "unexpected error: {bounds_err}"
    );

    let mut bad_music = tiny_loop_json();
    bad_music.as_object_mut().unwrap().insert(
        "music_altitude".to_owned(),
        serde_json::json!([{"max_m": lap, "music": "not_a_mood"}]),
    );
    let music_err = Course::from_str(&bad_music.to_string()).expect_err("invalid band music");
    assert!(
        music_err.to_string().contains("music spec is invalid"),
        "unexpected error: {music_err}"
    );
    let _ = lap;
}

#[test]
fn pack_metadata_omitted_fields_use_generic_defaults() {
    let user = Course::from_str(&tiny_loop_json().to_string()).expect("user loop");
    let meta = user.meta();
    assert_eq!(meta.records_key, None);
    assert_eq!(meta.badge_id, None);
    assert_eq!(meta.layout_seed, None);
    assert_eq!(
        records_key_for("valley_loop", meta, false),
        "route:valley_loop"
    );
    assert_eq!(
        records_key_for("valley_loop", meta, true),
        "route:valley_loop:rev"
    );
    assert_eq!(badge_id_for("valley_loop", meta), "valley_loop");
    assert_eq!(layout_seed_for("valley_loop", meta), 0x3b27_e264_661b_d5ad);
    assert!(!catalog_builtin_for("valley_loop", meta));
    assert_eq!(catalog_order_for("valley_loop", meta), None);

    assert_eq!(
        records_key_for("penguin_pass", meta, false),
        "route:penguin_pass"
    );
    assert_eq!(
        records_key_for("penguin_pass", meta, true),
        "route:penguin_pass:rev"
    );
    assert_eq!(badge_id_for("penguin_pass", meta), "penguin_pass");
    assert_eq!(layout_seed_for("penguin_pass", meta), fnv1a("penguin_pass"));
    assert!(!catalog_builtin_for("penguin_pass", meta));
    assert_eq!(catalog_order_for("penguin_pass", meta), None);
}

#[test]
fn pack_metadata_shipped_json_sets_records_badge_seed_and_order() {
    let shipped = [
        (
            "penguin_pass",
            Course::penguin_pass(),
            "route:penguin_pass",
            "penguin_pass",
            1_u64,
            0_i32,
        ),
        (
            "millbrook_crossing",
            Course::millbrook_crossing(),
            "route:millbrook_crossing",
            "millbrook_crossing",
            3,
            1,
        ),
        (
            "redrock_caldera",
            Course::redrock_caldera(),
            "route:redrock_caldera",
            "redrock_caldera",
            4,
            2,
        ),
        (
            "lonely_road",
            Course::lonely_road(),
            "route:lonely_road",
            "lonely_road",
            2,
            13,
        ),
        (
            "welcome_to_the_jungle",
            Course::welcome_to_the_jungle(),
            "route:welcome_to_the_jungle",
            "welcome_to_the_jungle",
            5,
            14,
        ),
    ];
    for (id, course, records, badge, seed, order) in shipped {
        let meta = course.meta();
        assert_eq!(
            meta.records_key.as_deref(),
            Some(records),
            "{id} records_key"
        );
        assert_eq!(meta.badge_id.as_deref(), Some(badge), "{id} badge_id");
        assert_eq!(meta.layout_seed, Some(seed), "{id} layout_seed");
        assert_eq!(meta.catalog.builtin, Some(true), "{id} catalog.builtin");
        assert_eq!(meta.catalog.order, Some(order), "{id} catalog.order");
        assert_eq!(records_key_for(id, meta, false), records, "{id} records");
        assert_eq!(
            records_key_for(id, meta, true),
            format!("{records}:rev"),
            "{id} reverse"
        );
        assert_eq!(badge_id_for(id, meta), badge, "{id} badge");
        assert_eq!(layout_seed_for(id, meta), seed, "{id} seed");
        assert!(catalog_builtin_for(id, meta), "{id} builtin");
        assert_eq!(catalog_order_for(id, meta), Some(order), "{id} order");
    }

    let pass = Course::penguin_pass();
    let meta = pass.meta();
    assert_eq!(
        records_key_for("penguin_pass", meta, false),
        "route:penguin_pass"
    );
    assert_eq!(badge_id_for("penguin_pass", meta), "penguin_pass");
    assert_eq!(layout_seed_for("penguin_pass", meta), 1);
    assert!(catalog_builtin_for("penguin_pass", meta));
    assert_eq!(catalog_order_for("penguin_pass", meta), Some(0));
}

#[test]
fn pack_metadata_explicit_json_overrides_win() {
    let mut json = tiny_loop_json();
    let object = json.as_object_mut().unwrap();
    object.insert(
        "catalog".to_owned(),
        serde_json::json!({ "builtin": true, "order": 7 }),
    );
    object.insert(
        "records_key".to_owned(),
        serde_json::Value::String("custom-records".to_owned()),
    );
    object.insert(
        "badge_id".to_owned(),
        serde_json::Value::String("custom-badge".to_owned()),
    );
    object.insert("layout_seed".to_owned(), serde_json::json!(99));
    let course = Course::from_str(&json.to_string()).expect("overrides");
    let meta = course.meta();
    assert_eq!(meta.catalog.builtin, Some(true));
    assert_eq!(meta.catalog.order, Some(7));
    assert_eq!(meta.records_key.as_deref(), Some("custom-records"));
    assert_eq!(meta.badge_id.as_deref(), Some("custom-badge"));
    assert_eq!(meta.layout_seed, Some(99));

    assert_eq!(
        records_key_for("penguin_pass", meta, false),
        "custom-records"
    );
    assert_eq!(
        records_key_for("penguin_pass", meta, true),
        "custom-records:rev"
    );
    assert_eq!(badge_id_for("lonely_road", meta), "custom-badge");
    assert_eq!(layout_seed_for("valley_loop", meta), 99);
    assert!(catalog_builtin_for("valley_loop", meta));
    assert_eq!(catalog_order_for("penguin_pass", meta), Some(7));

    let mut user_builtin = tiny_loop_json();
    user_builtin.as_object_mut().unwrap().insert(
        "catalog".to_owned(),
        serde_json::json!({ "builtin": false }),
    );
    let course = Course::from_str(&user_builtin.to_string()).expect("builtin false");
    assert!(!catalog_builtin_for("penguin_pass", course.meta()));
}

#[test]
fn built_in_routes_expose_json_metadata() {
    let pass = Course::penguin_pass();
    assert_eq!(pass.theme(), "alpine");
    assert_eq!(pass.mood(), "energetic");
    assert!(!pass.description().is_empty());
    assert!(pass.bots());

    let lonely = Course::lonely_road();
    assert_eq!(lonely.theme(), "farmland");
    assert_eq!(lonely.mood(), "solitary");
    assert!(!lonely.description().is_empty());
    assert!(!lonely.bots());

    if let Ok(text) = std::fs::read_to_string(
        std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../godot/routes/tuning_loop/route.json"),
    ) {
        let tuning = Course::from_str(&text).expect("tuning loop");
        assert!(!tuning.bots());
        assert!(!tuning.arcade());
    }
}

#[test]
fn is_route_id_rejects_bad_slugs() {
    assert!(is_route_id("valley_loop"));
    assert!(is_route_id("route-2"));
    assert!(!is_route_id(""));
    assert!(!is_route_id("-bad"));
    assert!(!is_route_id("../bad"));
    assert!(!is_route_id("UPPER"));
}

fn tiny_loop_json() -> serde_json::Value {
    let radius = 40.0;
    let length = radius * std::f64::consts::TAU;
    serde_json::json!({
        "name": "Tiny",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
    })
}

fn tiny_trail_json(lap_m: f64) -> serde_json::Value {
    let radius = 40.0;
    let half = radius * std::f64::consts::PI;
    let half_lap = lap_m / 2.0;
    serde_json::json!({
        "name": "Tiny trail",
        "kind": "trail",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI},
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI}
        ],
        "grade": [
            {"type": "hold", "length_m": half, "grade_pct": 0.0},
            {"type": "hold", "length_m": half, "grade_pct": 0.0}
        ],
        "surfaces": [
            {"start_m": 0.0, "length_m": half_lap, "surface": "gravel"},
            {"start_m": half_lap, "length_m": half_lap, "surface": "off-road"}
        ]
    })
}

fn tiny_trail_lap_m() -> f64 {
    let radius = 40.0;
    let half = radius * std::f64::consts::PI;
    let closed_arc = serde_json::json!({
        "name": "Measure",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI},
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI}
        ],
        "grade": [
            {"type": "hold", "length_m": half, "grade_pct": 0.0},
            {"type": "hold", "length_m": half, "grade_pct": 0.0}
        ]
    });
    Course::from_str(&closed_arc.to_string())
        .expect("measure lap")
        .length_m()
}

#[test]
fn built_in_routes_are_roads_without_surface_spans() {
    let pass = Course::penguin_pass();
    assert_eq!(pass.kind(), CourseKind::Road);
    assert!(!pass.is_trail());
    assert!(pass.surfaces().is_empty());

    let lonely = Course::lonely_road();
    assert_eq!(lonely.kind(), CourseKind::Road);
    assert!(!lonely.is_trail());
    assert!(lonely.surfaces().is_empty());

    let millbrook = Course::millbrook_crossing();
    assert_eq!(millbrook.kind(), CourseKind::Road);
    assert!(!millbrook.is_trail());
    assert!(!millbrook.surfaces().is_empty());

    let redrock = Course::redrock_caldera();
    assert_eq!(redrock.kind(), CourseKind::Road);
    assert!(!redrock.is_trail());
    assert!(!redrock.surfaces().is_empty());
}

#[test]
fn trail_surface_spans_cover_the_lap() {
    use pp_core::RoadSurface;

    let lap_m = tiny_trail_lap_m();
    let course = Course::from_str(&tiny_trail_json(lap_m).to_string()).expect("trail");
    assert!(course.is_trail());
    assert_eq!(course.surfaces().len(), 2);

    let lap = course.length_m();
    let half = lap / 2.0;
    assert_eq!(course.surface_at(10.0), Some(RoadSurface::Gravel));
    assert_eq!(course.surface_at(half - 1.0), Some(RoadSurface::Gravel));
    assert_eq!(course.surface_at(half + 1.0), Some(RoadSurface::OffRoad));
    assert_eq!(course.surface_at(lap - 1.0), Some(RoadSurface::OffRoad));
}

#[test]
fn reversed_trail_mirrors_surface_spans() {
    use pp_core::RoadSurface;

    let lap_m = tiny_trail_lap_m();
    let forward = Course::from_str(&tiny_trail_json(lap_m).to_string()).expect("trail");
    let lap = forward.length_m();
    let near_end = lap - 5.0;
    assert_eq!(forward.surface_at(near_end), Some(RoadSurface::OffRoad));

    let backward = forward.reversed();
    assert_eq!(backward.surface_at(5.0), Some(RoadSurface::OffRoad));
}

#[test]
fn trail_crossing_wins_over_bed_surface() {
    use pp_core::RoadSurface;

    let lap_m = tiny_trail_lap_m();
    let mut json = tiny_trail_json(lap_m);
    json.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([{
            "start_m": lap_m / 2.0 + 2.0,
            "length_m": 6.0,
            "drop_m": 1.0,
            "surface": "wooden-boards"
        }]),
    );
    let course = Course::from_str(&json.to_string()).expect("trail");
    let sample = lap_m / 2.0 + 4.0;
    assert_eq!(course.surface_at(sample), Some(RoadSurface::WoodenBoards));
    assert_eq!(course.surface_at(sample - 3.0), Some(RoadSurface::OffRoad));
}

#[test]
fn surface_span_validation_errors() {
    let lap = tiny_trail_lap_m();
    let half = lap / 2.0;

    let mut unknown_kind = tiny_loop_json();
    unknown_kind.as_object_mut().unwrap().insert(
        "kind".to_owned(),
        serde_json::Value::String("singletrack".to_owned()),
    );
    let err = Course::from_str(&unknown_kind.to_string()).unwrap_err();
    assert!(err.to_string().contains("kind"), "{err}");

    let mut trail_gap = tiny_trail_json(lap);
    trail_gap.as_object_mut().unwrap()["surfaces"] = serde_json::json!([
        {"start_m": 0.0, "length_m": half - 5.0, "surface": "gravel"},
        {"start_m": half + 5.0, "length_m": half - 5.0, "surface": "off-road"}
    ]);
    let err = Course::from_str(&trail_gap.to_string()).unwrap_err();
    assert!(err.to_string().contains("gap"), "{err}");

    let mut overlap = tiny_loop_json();
    overlap.as_object_mut().unwrap().insert(
        "surfaces".to_owned(),
        serde_json::json!([
            {"start_m": 10.0, "length_m": 20.0, "surface": "gravel"},
            {"start_m": 25.0, "length_m": 5.0, "surface": "off-road"}
        ]),
    );
    let err = Course::from_str(&overlap.to_string()).unwrap_err();
    assert!(err.to_string().contains("overlap"), "{err}");

    let mut smooth_trail = tiny_trail_json(lap);
    smooth_trail.as_object_mut().unwrap()["surfaces"] = serde_json::json!([
        {"start_m": 0.0, "length_m": lap, "surface": "smooth"}
    ]);
    let err = Course::from_str(&smooth_trail.to_string()).unwrap_err();
    assert!(err.to_string().contains("trail"), "{err}");

    let mut past_end = tiny_loop_json();
    past_end.as_object_mut().unwrap().insert(
        "surfaces".to_owned(),
        serde_json::json!([{
            "start_m": lap - 5.0,
            "length_m": 20.0,
            "surface": "gravel"
        }]),
    );
    let err = Course::from_str(&past_end.to_string()).unwrap_err();
    assert!(err.to_string().contains("past"), "{err}");
}

#[test]
fn penguin_pass_crossing_surface_and_travel_start() {
    use pp_core::RoadSurface;

    let course = Course::penguin_pass();
    assert_eq!(course.crossings().len(), 4);
    let valley = course
        .crossings()
        .iter()
        .find(|crossing| crossing.length_m < 20.0)
        .expect("valley creek bridge");
    assert!((valley.start_m - 120.0).abs() < 1.0e-6);
    assert!((valley.length_m - 11.6).abs() < 1.0e-6);
    assert!((valley.drop_m - 2.4).abs() < 1.0e-9);
    assert_eq!(valley.surface, RoadSurface::WoodenBoards);
    assert_eq!(
        course.surface_at(valley.start_m + 1.0),
        Some(RoadSurface::WoodenBoards)
    );
    assert_eq!(course.surface_at(125.0), Some(RoadSurface::WoodenBoards));

    for viaduct in course
        .crossings()
        .iter()
        .filter(|crossing| crossing.length_m > 20.0)
    {
        assert!((viaduct.length_m - 44.0).abs() < 1.0e-9);
        assert!((viaduct.drop_m - 26.0).abs() < 1.0e-9);
        assert_eq!(viaduct.surface, RoadSurface::Smooth);
        let mid = viaduct.start_m + viaduct.length_m * 0.5;
        assert!(
            course.grade_pct_at(mid).abs() <= 3.5,
            "viaduct grade at {mid} m"
        );
    }

    let reversed = course.reversed();
    let travel_start = reversed.crossing_travel_start(valley);
    assert_eq!(
        reversed.surface_at(travel_start + 1.0),
        Some(RoadSurface::WoodenBoards)
    );

    let deck_start = valley.start_m;
    let deck_end = deck_start + valley.length_m;
    assert_eq!(
        course.surface_over_travel(deck_start - 5.0, deck_start - 1.0),
        course.surface_at(deck_start - 1.0)
    );
    assert_eq!(
        course.surface_over_travel(deck_start - 5.0, deck_start + 1.0),
        Some(RoadSurface::WoodenBoards)
    );
    assert_eq!(
        course.surface_over_travel(deck_end - 1.0, deck_end + 10.0),
        Some(RoadSurface::WoodenBoards)
    );
    assert_eq!(
        course.surface_over_travel(deck_end + 1.0, deck_end + 10.0),
        course.surface_at(deck_end + 5.0)
    );
    assert_eq!(
        course.surface_over_travel(deck_start - 10.0, deck_end + 10.0),
        Some(RoadSurface::WoodenBoards)
    );
}

#[test]
fn lonely_road_has_no_crossings() {
    assert!(Course::lonely_road().crossings().is_empty());
}

#[test]
fn crossing_style_defaults_to_stone_arch() {
    let course = Course::from_str(&tiny_loop_json().to_string()).expect("loop");
    assert!(course.crossings().is_empty());
    for crossing in Course::penguin_pass().crossings() {
        assert_eq!(crossing.style, CrossingStyle::StoneArch);
    }
}

#[test]
fn crossing_style_parses_from_json() {
    let mut base = tiny_loop_json();
    base.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([{
            "start_m": 10.0,
            "length_m": 5.0,
            "drop_m": 1.0,
            "surface": "wooden-boards",
            "style": "covered-wood"
        }]),
    );
    let course = Course::from_str(&base.to_string()).expect("crossing style");
    assert_eq!(course.crossings().len(), 1);
    assert_eq!(course.crossings()[0].style, CrossingStyle::CoveredWood);
}

#[test]
fn road_furniture_parses_quay_and_lamps() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("loop")
        .length_m();
    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([
            {
                "id": "promenade",
                "start_m": 0.0,
                "end_m": lap / 2.0,
                "furniture": "quay-wall"
            },
            {
                "id": "old_town",
                "start_m": lap / 2.0,
                "end_m": lap,
                "furniture": "town-lamps"
            }
        ]),
    );
    let course = Course::from_str(&json.to_string()).expect("furniture");
    assert_eq!(course.zones()[0].furniture, RoadFurniture::QuayWall);
    assert_eq!(course.zones()[1].furniture, RoadFurniture::TownLamps);
}

#[test]
fn road_furniture_alpine_snow_fence_and_poles_round_trip() {
    for (furniture, variant) in [
        ("snow-fence", RoadFurniture::SnowFence),
        ("snow-poles", RoadFurniture::SnowPoles),
        ("pass-bollards", RoadFurniture::PassBollards),
        ("timber-rail", RoadFurniture::TimberRail),
        ("paved-street", RoadFurniture::PavedStreet),
    ] {
        let zone: CourseZone = serde_json::from_value(serde_json::json!({
            "id": "high_alpine",
            "start_m": 0.0,
            "end_m": 500.0,
            "furniture": furniture,
        }))
        .unwrap_or_else(|_| panic!("deserialize {furniture}"));
        assert_eq!(zone.furniture, variant);
        let encoded = serde_json::to_string(&zone).expect("serialize zone");
        assert!(
            encoded.contains(furniture),
            "serialized zone should contain {furniture}: {encoded}"
        );
        let again: CourseZone =
            serde_json::from_str(&encoded).expect("round-trip deserialize zone");
        assert_eq!(again, zone);
    }
}

#[test]
fn rivers_parse_validate_and_query() {
    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "rivers".to_owned(),
        serde_json::json!([{
            "id": "millbrook",
            "width_m": 12.0,
            "depth_m": 2.5,
            "points": [
                {"x": 0.0, "z": 0.0, "water_y": 10.0},
                {"x": 100.0, "z": 0.0, "water_y": 10.0},
                {"x": 100.0, "z": 50.0, "water_y": 11.0}
            ]
        }]),
    );
    let course = Course::from_str(&json.to_string()).expect("rivers");
    assert_eq!(course.rivers().len(), 1);
    let river = &course.rivers()[0];
    assert_eq!(river.id, "millbrook");
    let sample = river.closest_sample(50.0, 5.0).expect("on segment");
    assert!((sample.lateral_distance_m - 5.0).abs() < 1.0e-4);
    assert!((sample.signed_offset_m - 5.0).abs() < 1.0e-4);
    assert!((sample.water_y - 10.0).abs() < 1.0e-4);
    assert!((sample.flow_tangent_xz.0 - 1.0).abs() < 1.0e-4);

    let mut empty_id = json.clone();
    empty_id["rivers"][0]["id"] = serde_json::json!("  ");
    assert!(Course::from_str(&empty_id.to_string()).is_err());

    let mut one_point = json.clone();
    one_point["rivers"][0]["points"] = serde_json::json!([{"x": 0.0, "z": 0.0, "water_y": 1.0}]);
    assert!(Course::from_str(&one_point.to_string()).is_err());
}

#[test]
fn reversed_preserves_rivers() {
    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "rivers".to_owned(),
        serde_json::json!([{
            "id": "brook",
            "width_m": 8.0,
            "depth_m": 1.5,
            "points": [
                {"x": -10.0, "z": 0.0, "water_y": 5.0},
                {"x": 10.0, "z": 0.0, "water_y": 5.0}
            ]
        }]),
    );
    let forward = Course::from_str(&json.to_string()).expect("rivers");
    let reversed = forward.reversed();
    assert_eq!(forward.rivers(), reversed.rivers());
}

#[test]
fn river_valley_width_m_defaults_validates_and_survives_reverse() {
    use crate::parse::{CourseRiverFile, parse_rivers};

    let mut json = tiny_loop_json();
    json.as_object_mut().unwrap().insert(
        "rivers".to_owned(),
        serde_json::json!([{
            "id": "alpine_gorge",
            "width_m": 12.0,
            "depth_m": 2.5,
            "points": [
                {"x": 0.0, "z": 0.0, "water_y": 20.0},
                {"x": 100.0, "z": 0.0, "water_y": 14.0}
            ]
        }]),
    );

    // Omitted valley_width_m defaults to 0.0.
    let default_course = Course::from_str(&json.to_string()).expect("default valley_width_m");
    assert_eq!(default_course.rivers()[0].valley_width_m, 0.0);

    // Positive valley_width_m parses and survives reversal.
    let mut with_valley = json.clone();
    with_valley["rivers"][0]["valley_width_m"] = serde_json::json!(65.0);
    let forward = Course::from_str(&with_valley.to_string()).expect("positive valley_width_m");
    assert!((forward.rivers()[0].valley_width_m - 65.0).abs() < 1.0e-6);
    assert_eq!(forward.reversed().rivers()[0].valley_width_m, 65.0);

    // Negative valley_width_m is rejected.
    let mut negative = json.clone();
    negative["rivers"][0]["valley_width_m"] = serde_json::json!(-5.0);
    let err = Course::from_str(&negative.to_string()).unwrap_err();
    assert!(err.to_string().contains("valley_width_m"), "{err}");

    // Infinite valley_width_m (f32 overflow) is rejected.
    let mut overflow = json.clone();
    overflow["rivers"][0]["valley_width_m"] = serde_json::json!(1.0e50);
    let err = Course::from_str(&overflow.to_string()).unwrap_err();
    assert!(err.to_string().contains("valley_width_m"), "{err}");

    // NaN valley_width_m is rejected.
    let nan_file = vec![CourseRiverFile {
        id: "nan_river".to_owned(),
        width_m: 10.0,
        depth_m: 2.0,
        valley_width_m: f32::NAN,
        points: vec![
            RiverPoint {
                x: 0.0,
                z: 0.0,
                water_y: 10.0,
            },
            RiverPoint {
                x: 50.0,
                z: 0.0,
                water_y: 8.0,
            },
        ],
    }];
    let err = parse_rivers(&nan_file).unwrap_err();
    assert!(err.to_string().contains("valley_width_m"), "{err}");
}

#[test]
fn water_table_y_round_trips_and_survives_reverse() {
    let base = Course::from_str(&tiny_loop_json().to_string()).expect("base");
    assert_eq!(base.water_table_y(), None);

    let mut json = tiny_loop_json();
    json.as_object_mut()
        .unwrap()
        .insert("water_table_y".to_owned(), serde_json::json!(-2.4));
    let serialized = serde_json::to_string(&json).expect("serialize");
    let forward = Course::from_str(&serialized).expect("water table course");
    assert_eq!(forward.water_table_y(), Some(-2.4));
    let reversed = forward.reversed();
    assert_eq!(reversed.water_table_y(), Some(-2.4));
}

#[test]
fn crossings_json_validation() {
    let mut base = tiny_loop_json();
    base.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([{
            "start_m": 10.0,
            "length_m": 5.0,
            "drop_m": 1.0,
            "surface": "not-a-surface"
        }]),
    );
    assert!(Course::from_str(&base.to_string()).is_err());

    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("tiny loop")
        .length_m();
    let mut overlap = tiny_loop_json();
    overlap.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([
            {"start_m": 10.0, "length_m": 20.0, "drop_m": 1.0, "surface": "wooden-boards"},
            {"start_m": 25.0, "length_m": 5.0, "drop_m": 1.0, "surface": "wooden-boards"}
        ]),
    );
    assert!(Course::from_str(&overlap.to_string()).is_err());

    let mut past_end = tiny_loop_json();
    past_end.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([{
            "start_m": lap - 5.0,
            "length_m": 20.0,
            "drop_m": 1.0,
            "surface": "wooden-boards"
        }]),
    );
    assert!(Course::from_str(&past_end.to_string()).is_err());

    assert!(Course::from_str(&tiny_loop_json().to_string()).is_ok());
}

#[test]
fn authored_course_logic_defaults_when_omitted() {
    let course = Course::from_str(&tiny_loop_json().to_string()).expect("tiny loop");
    assert_eq!(course.horizon_bearing_rad(), None);
    assert_eq!(course.meta().horizon_bearing_rad, None);
    assert!(course.zones().is_empty());
    assert!(course.zone_at(10.0).is_none());
    assert!(course.landmarks().is_empty());
    assert!(course.landmarks_in_travel_order().is_empty());
    assert!(course.named_segments().is_empty());
}

#[test]
fn authored_zones_landmarks_segments_and_horizon_parse_and_reverse() {
    let mut doc = tiny_loop_json();
    let lap = Course::from_str(&doc.to_string())
        .expect("measure")
        .length_m();
    let obj = doc.as_object_mut().unwrap();
    obj.insert("horizon_bearing_rad".to_owned(), serde_json::json!(1.25));
    obj.insert(
        "zones".to_owned(),
        serde_json::json!([
            {
                "id": "balcony",
                "start_m": 100.0,
                "end_m": 200.0,
                "enclosure": "open-right",
                "cut_side": "left",
                "scatter_density": 0.4,
                "crowds": "high",
                "furniture": "parapet"
            },
            {
                "id": "village",
                "start_m": 0.0,
                "end_m": 80.0
            }
        ]),
    );
    obj.insert(
        "landmarks".to_owned(),
        serde_json::json!([
            {
                "id": "hut",
                "distance_m": 180.0,
                "side": "left",
                "road_m": 30.0,
                "footprint_m": 18.0,
                "parallel_to_road": true
            },
            {
                "id": "village",
                "distance_m": 20.0
            }
        ]),
    );
    obj.insert(
        "named_segments".to_owned(),
        serde_json::json!([
            {
                "id": "col_du_pingouin",
                "name": "Col du Pingouin",
                "kind": "climb",
                "start_m": 50.0,
                "end_m": 210.0,
                "category": "Cat 2"
            },
            {
                "id": "village_sprint",
                "name": "Village Sprint",
                "kind": "sprint",
                "start_m": 0.0,
                "end_m": 45.0
            }
        ]),
    );

    let course = Course::from_str(&doc.to_string()).expect("authored course");
    assert_eq!(course.horizon_bearing_rad(), Some(1.25));

    // Zones sorted by start_m, defaults filled on minimal entry.
    assert_eq!(course.zones().len(), 2);
    let z0 = &course.zones()[0];
    assert_eq!(z0.id, "village");
    assert_eq!(z0.enclosure, ZoneEnclosure::Open);
    assert_eq!(z0.cut_side, CutSide::None);
    assert_eq!(z0.scatter_density, 1.0);
    assert_eq!(z0.crowds, CrowdDensity::Normal);
    assert_eq!(z0.furniture, RoadFurniture::None);

    let z1 = &course.zones()[1];
    assert_eq!(z1.id, "balcony");
    assert_eq!(z1.enclosure, ZoneEnclosure::OpenRight);
    assert_eq!(z1.cut_side, CutSide::Left);
    assert!((z1.scatter_density - 0.4).abs() < 1e-6);
    assert_eq!(z1.crowds, CrowdDensity::High);
    assert_eq!(z1.furniture, RoadFurniture::Parapet);

    assert_eq!(course.zone_at(10.0).unwrap().id, "village");
    assert!(course.zone_at(90.0).is_none());
    let hit = course.zone_at(150.0).unwrap();
    assert_eq!(hit.id, "balcony");
    assert_eq!(hit.cut_side, CutSide::Left);
    assert_eq!(hit.enclosure, ZoneEnclosure::OpenRight);

    // Landmarks sorted by distance_m with defaults filled.
    assert_eq!(course.landmarks().len(), 2);
    assert_eq!(course.landmarks()[0].id, "village");
    assert_eq!(course.landmarks()[0].side, LandmarkSide::Right);
    assert_eq!(course.landmarks()[0].road_m, 24.0);
    assert_eq!(course.landmarks()[0].footprint_m, 14.0);
    assert!(!course.landmarks()[0].parallel_to_road);
    assert_eq!(course.landmarks()[1].id, "hut");
    assert_eq!(course.landmarks()[1].side, LandmarkSide::Left);
    assert!(course.landmarks()[1].parallel_to_road);

    // Named segments parsed.
    assert_eq!(course.named_segments().len(), 2);
    assert_eq!(course.named_segments()[0].kind, NamedSegmentKind::Climb);
    assert_eq!(
        course.named_segments()[0].category.as_deref(),
        Some("Cat 2")
    );
    assert_eq!(course.named_segments()[1].kind, NamedSegmentKind::Sprint);
    assert_eq!(course.named_segments()[1].category, None);

    // Reversed course mirrors distances and flips Left <-> Right.
    let rev = course.reversed();
    let rev_balcony_mid = lap - 150.0;
    let rev_hit = rev.zone_at(rev_balcony_mid).expect("reversed balcony");
    assert_eq!(rev_hit.id, "balcony");
    assert_eq!(rev_hit.cut_side, CutSide::Right);
    assert_eq!(rev_hit.enclosure, ZoneEnclosure::OpenLeft);
    assert!((rev_hit.start_m - (lap - 200.0)).abs() < 1e-6);
    assert!((rev_hit.end_m - (lap - 100.0)).abs() < 1e-6);
    assert!(rev.zone_at(lap - 90.0).is_none());

    let rev_lms = rev.landmarks_in_travel_order();
    assert_eq!(rev_lms.len(), 2);
    assert_eq!(rev_lms[0].id, "hut");
    assert!((rev_lms[0].distance_m - (lap - 180.0)).abs() < 1e-6);
    assert_eq!(rev_lms[0].side, LandmarkSide::Right);
    assert_eq!(rev_lms[1].id, "village");
    assert!((rev_lms[1].distance_m - (lap - 20.0)).abs() < 1e-6);
    assert_eq!(rev_lms[1].side, LandmarkSide::Left);
}

#[test]
fn authored_course_logic_validation_errors() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("measure")
        .length_m();

    // Non-finite horizon_bearing_rad (overflows f32 to inf).
    let mut bad_horizon = tiny_loop_json();
    bad_horizon
        .as_object_mut()
        .unwrap()
        .insert("horizon_bearing_rad".to_owned(), serde_json::json!(1.0e50));
    assert!(Course::from_str(&bad_horizon.to_string()).is_err());

    // Valid and out-of-range road_wear overrides.
    let mut good_wear = tiny_loop_json();
    good_wear
        .as_object_mut()
        .unwrap()
        .insert("road_wear".to_owned(), serde_json::json!(9));
    assert_eq!(
        Course::from_str(&good_wear.to_string())
            .expect("road_wear 9")
            .road_wear(),
        Some(9)
    );
    for invalid in [0, 11] {
        let mut bad_wear = tiny_loop_json();
        bad_wear
            .as_object_mut()
            .unwrap()
            .insert("road_wear".to_owned(), serde_json::json!(invalid));
        assert!(Course::from_str(&bad_wear.to_string()).is_err());
    }

    // Overlapping zones.
    let mut overlap = tiny_loop_json();
    overlap.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([
            {"id": "a", "start_m": 10.0, "end_m": 60.0},
            {"id": "b", "start_m": 50.0, "end_m": 90.0}
        ]),
    );
    let err = Course::from_str(&overlap.to_string()).unwrap_err();
    assert!(err.to_string().contains("overlaps"), "{err}");

    // Out-of-range scatter_density.
    let mut bad_density = tiny_loop_json();
    bad_density.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([
            {"id": "a", "start_m": 10.0, "end_m": 60.0, "scatter_density": 3.5}
        ]),
    );
    let err = Course::from_str(&bad_density.to_string()).unwrap_err();
    assert!(err.to_string().contains("scatter_density"), "{err}");

    // Empty zone id.
    let mut empty_zone_id = tiny_loop_json();
    empty_zone_id.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        serde_json::json!([{"id": "  ", "start_m": 0.0, "end_m": 20.0}]),
    );
    assert!(Course::from_str(&empty_zone_id.to_string()).is_err());

    // Landmark past end of lap.
    let mut bad_lm = tiny_loop_json();
    bad_lm.as_object_mut().unwrap().insert(
        "landmarks".to_owned(),
        serde_json::json!([{"id": "hut", "distance_m": lap + 5.0}]),
    );
    assert!(Course::from_str(&bad_lm.to_string()).is_err());

    // Landmark road_m out of range.
    let mut bad_lm_road = tiny_loop_json();
    bad_lm_road.as_object_mut().unwrap().insert(
        "landmarks".to_owned(),
        serde_json::json!([{"id": "hut", "distance_m": 20.0, "road_m": 200.0}]),
    );
    assert!(Course::from_str(&bad_lm_road.to_string()).is_err());

    // Landmark footprint_m out of range.
    let mut bad_lm_fp = tiny_loop_json();
    bad_lm_fp.as_object_mut().unwrap().insert(
        "landmarks".to_owned(),
        serde_json::json!([{"id": "hut", "distance_m": 20.0, "footprint_m": 0.5}]),
    );
    assert!(Course::from_str(&bad_lm_fp.to_string()).is_err());

    // Named segment with start == end.
    let mut bad_seg = tiny_loop_json();
    bad_seg.as_object_mut().unwrap().insert(
        "named_segments".to_owned(),
        serde_json::json!([{
            "id": "s1",
            "name": "Zero",
            "kind": "sprint",
            "start_m": 50.0,
            "end_m": 50.0
        }]),
    );
    assert!(Course::from_str(&bad_seg.to_string()).is_err());

    // Named segment past lap length.
    let mut past_seg = tiny_loop_json();
    past_seg.as_object_mut().unwrap().insert(
        "named_segments".to_owned(),
        serde_json::json!([{
            "id": "s1",
            "name": "Far",
            "kind": "climb",
            "start_m": 10.0,
            "end_m": lap + 10.0
        }]),
    );
    assert!(Course::from_str(&past_seg.to_string()).is_err());
}

#[test]
fn galleries_parse_wrap_reverse_and_keep_v1_compat() {
    // Without "galleries" field: backwards-compatible empty slice.
    let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
    assert!(plain.galleries().is_empty());
    assert!(plain.gallery_at(25.0).is_none());

    let lap = plain.length_m();

    // Valid galleries (unsorted input gets sorted ascending by start_m; default open_side = Right).
    let mut with_galleries = tiny_loop_json();
    with_galleries.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([
            {
                "start_m": 120.0,
                "length_m": 30.0,
                "kind": "rock-tunnel",
                "open_side": "left"
            },
            {
                "start_m": 20.0,
                "length_m": 40.0,
                "kind": "avalanche-gallery"
            }
        ]),
    );
    let course = Course::from_str(&with_galleries.to_string()).expect("galleries parse");
    assert_eq!(course.galleries().len(), 2);
    assert_eq!(course.galleries()[0].kind, GalleryKind::AvalancheGallery);
    assert_eq!(course.galleries()[0].open_side, LandmarkSide::Right);
    assert!((course.galleries()[0].start_m - 20.0).abs() < 1e-9);
    assert_eq!(course.galleries()[1].kind, GalleryKind::RockTunnel);
    assert_eq!(course.galleries()[1].open_side, LandmarkSide::Left);

    // gallery_at covers inclusive [start_m, start_m + length_m] and wraps on closed loops.
    assert!(course.gallery_at(19.9).is_none());
    assert_eq!(
        course.gallery_at(20.0).map(|g| g.kind),
        Some(GalleryKind::AvalancheGallery)
    );
    assert_eq!(
        course.gallery_at(60.0).map(|g| g.kind),
        Some(GalleryKind::AvalancheGallery)
    );
    assert_eq!(
        course.gallery_at(20.0 + lap).map(|g| g.kind),
        Some(GalleryKind::AvalancheGallery)
    );
    assert_eq!(
        course.gallery_at(135.0 - lap).map(|g| g.kind),
        Some(GalleryKind::RockTunnel)
    );
    assert!(course.gallery_at(f64::NAN).is_none());

    // Reversed course mirrors start_m, flips Left <-> Right, and sorts ascending.
    let rev = course.reversed();
    assert_eq!(rev.galleries().len(), 2);
    assert_eq!(rev.galleries()[0].kind, GalleryKind::RockTunnel);
    assert_eq!(rev.galleries()[0].open_side, LandmarkSide::Right);
    assert!((rev.galleries()[0].start_m - (lap - 150.0)).abs() < 1e-9);
    assert_eq!(rev.galleries()[1].kind, GalleryKind::AvalancheGallery);
    assert_eq!(rev.galleries()[1].open_side, LandmarkSide::Left);
    assert!((rev.galleries()[1].start_m - (lap - 60.0)).abs() < 1e-9);
    assert_eq!(
        rev.gallery_at(lap - 40.0).map(|g| g.open_side),
        Some(LandmarkSide::Left)
    );

    // Double reversal restores forward galleries identically.
    let back = rev.reversed();
    assert_eq!(back.galleries().len(), 2);
    assert_eq!(back.galleries()[0].kind, GalleryKind::AvalancheGallery);
    assert_eq!(back.galleries()[0].open_side, LandmarkSide::Right);
    assert!((back.galleries()[0].start_m - 20.0).abs() < 1e-9);
    assert_eq!(back.galleries()[1].kind, GalleryKind::RockTunnel);
    assert_eq!(back.galleries()[1].open_side, LandmarkSide::Left);
    assert!((back.galleries()[1].start_m - 120.0).abs() < 1e-9);

    // Validation errors: length_m < 8.0, negative start_m, past lap, overlapping.
    let mut short_gal = tiny_loop_json();
    short_gal.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([{"start_m": 10.0, "length_m": 6.0, "kind": "rock-tunnel"}]),
    );
    assert!(Course::from_str(&short_gal.to_string()).is_err());

    let mut neg_gal = tiny_loop_json();
    neg_gal.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([{"start_m": -5.0, "length_m": 20.0, "kind": "rock-tunnel"}]),
    );
    assert!(Course::from_str(&neg_gal.to_string()).is_err());

    let mut past_gal = tiny_loop_json();
    past_gal.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([{"start_m": lap - 10.0, "length_m": 20.0, "kind": "rock-tunnel"}]),
    );
    assert!(Course::from_str(&past_gal.to_string()).is_err());

    let mut overlap_gal = tiny_loop_json();
    overlap_gal.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([
            {"start_m": 10.0, "length_m": 30.0, "kind": "avalanche-gallery"},
            {"start_m": 35.0, "length_m": 20.0, "kind": "rock-tunnel"}
        ]),
    );
    assert!(Course::from_str(&overlap_gal.to_string()).is_err());
}

#[test]
fn covered_at_galleries_crossings_wrap_and_reverse() {
    let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
    assert!(!plain.covered_at(25.0));

    let lap = plain.length_m();
    let mut with_galleries = tiny_loop_json();
    with_galleries.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        serde_json::json!([{
            "start_m": 20.0,
            "length_m": 40.0,
            "kind": "avalanche-gallery"
        }]),
    );
    let course = Course::from_str(&with_galleries.to_string()).expect("gallery loop");
    assert!(!course.covered_at(19.9));
    assert!(course.covered_at(20.0));
    assert!(course.covered_at(60.0));
    assert!(course.covered_at(20.0 + lap));
    assert!(course.covered_at(60.0 - lap));
    assert!(!course.covered_at(f64::NAN));

    let mut with_bridges = tiny_loop_json();
    with_bridges.as_object_mut().unwrap().insert(
        "crossings".to_owned(),
        serde_json::json!([
            {
                "start_m": 30.0,
                "length_m": 12.0,
                "drop_m": 2.0,
                "surface": "wooden-boards",
                "style": "covered-wood"
            },
            {
                "start_m": 60.0,
                "length_m": 14.0,
                "drop_m": 3.0,
                "surface": "smooth",
                "style": "iron-truss"
            }
        ]),
    );
    let bridges = Course::from_str(&with_bridges.to_string()).expect("bridges");
    let wood = bridges
        .crossings()
        .iter()
        .find(|c| c.style == CrossingStyle::CoveredWood)
        .expect("wood");
    let truss = bridges
        .crossings()
        .iter()
        .find(|c| c.style == CrossingStyle::IronTruss)
        .expect("truss");
    let wood_start = bridges.crossing_travel_start(wood);
    let truss_start = bridges.crossing_travel_start(truss);
    assert!(bridges.covered_at(wood_start + 1.0));
    assert!(!bridges.covered_at(wood_start - 1.0));
    assert!(!bridges.covered_at(truss_start + 1.0));

    let reversed = bridges.reversed();
    let rev_wood_start = reversed.crossing_travel_start(wood);
    assert!(reversed.covered_at(rev_wood_start + 1.0));
}

#[test]
fn cliffs_parse_reverse_and_validate() {
    let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
    assert!(plain.cliffs().is_empty());

    let lap = plain.length_m();

    let mut with_cliff = tiny_loop_json();
    with_cliff.as_object_mut().unwrap().insert(
        "cliffs".to_owned(),
        serde_json::json!([
            {"start_m": 80.0, "length_m": 30.0, "side": "right"},
            {"start_m": 20.0, "length_m": 24.0, "side": "left"}
        ]),
    );
    let course = Course::from_str(&with_cliff.to_string()).expect("cliffs parse");
    assert_eq!(course.cliffs().len(), 2);
    assert!((course.cliffs()[0].start_m - 20.0).abs() < 1e-9);
    assert_eq!(course.cliffs()[0].side, LandmarkSide::Left);
    assert!((course.cliffs()[0].toe_m - 7.2).abs() < 1e-6);
    assert!((course.cliffs()[0].crest_m - 9.0).abs() < 1e-6);
    assert!((course.cliffs()[0].crest_height_m - 16.0).abs() < 1e-6);
    assert!((course.cliffs()[0].slope_limit - 20.0).abs() < 1e-6);
    assert!((course.cliffs()[0].fade_m - 36.0).abs() < 1e-6);
    assert!((course.cliffs()[1].start_m - 80.0).abs() < 1e-9);
    assert_eq!(course.cliffs()[1].side, LandmarkSide::Right);

    let rev = course.reversed();
    assert_eq!(rev.cliffs().len(), 2);
    assert_eq!(rev.cliffs()[0].side, LandmarkSide::Left);
    assert!((rev.cliffs()[0].start_m - (lap - 110.0)).abs() < 1e-9);
    assert_eq!(rev.cliffs()[1].side, LandmarkSide::Right);
    assert!((rev.cliffs()[1].start_m - (lap - 44.0)).abs() < 1e-9);

    let back = rev.reversed();
    assert_eq!(back.cliffs(), course.cliffs());

    let mut bad_side = tiny_loop_json();
    bad_side.as_object_mut().unwrap().insert(
        "cliffs".to_owned(),
        serde_json::json!([{"start_m": 10.0, "length_m": 20.0, "side": "vista"}]),
    );
    assert!(Course::from_str(&bad_side.to_string()).is_err());

    let mut short = tiny_loop_json();
    short.as_object_mut().unwrap().insert(
        "cliffs".to_owned(),
        serde_json::json!([{"start_m": 10.0, "length_m": 6.0, "side": "left"}]),
    );
    assert!(Course::from_str(&short.to_string()).is_err());

    let mut toe_flat = tiny_loop_json();
    toe_flat.as_object_mut().unwrap().insert(
        "cliffs".to_owned(),
        serde_json::json!([{
            "start_m": 10.0,
            "length_m": 20.0,
            "side": "left",
            "toe_m": 5.2
        }]),
    );
    assert!(Course::from_str(&toe_flat.to_string()).is_err());

    let mut crest_low = tiny_loop_json();
    crest_low.as_object_mut().unwrap().insert(
        "cliffs".to_owned(),
        serde_json::json!([{
            "start_m": 10.0,
            "length_m": 20.0,
            "side": "left",
            "toe_m": 10.0,
            "crest_m": 9.0
        }]),
    );
    assert!(Course::from_str(&crest_low.to_string()).is_err());
}

#[test]
fn branch_roads_parse_defaults_compat_reverse_and_validate() {
    use pp_core::RoadSurface;

    let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
    assert!(plain.branch_roads().is_empty());

    let lap = plain.length_m();

    let mut with_branches = tiny_loop_json();
    with_branches.as_object_mut().unwrap().insert(
        "branch_roads".to_owned(),
        serde_json::json!([
            {
                "at_m": 120.0,
                "side": "left",
                "angle_deg": 55.0,
                "grade_pct": 4.0,
                "surface": "gravel",
                "closed_gate": true,
                "label": " Col du Neige "
            },
            {
                "at_m": 30.0,
                "side": "right"
            }
        ]),
    );
    let course = Course::from_str(&with_branches.to_string()).expect("branch roads parse");
    assert_eq!(course.branch_roads().len(), 2);

    let minimal = &course.branch_roads()[0];
    assert!((minimal.at_m - 30.0).abs() < 1e-9);
    assert_eq!(minimal.side, LandmarkSide::Right);
    assert!((minimal.angle_deg - 65.0).abs() < 1e-6);
    assert!((minimal.length_m - 70.0).abs() < 1e-6);
    assert!((minimal.width_m - 5.8).abs() < 1e-6);
    assert_eq!(minimal.surface, RoadSurface::Smooth);
    assert!((minimal.grade_pct).abs() < 1e-6);
    assert!(!minimal.closed_gate);
    assert_eq!(minimal.label, None);

    let full = &course.branch_roads()[1];
    assert!((full.at_m - 120.0).abs() < 1e-9);
    assert_eq!(full.side, LandmarkSide::Left);
    assert!((full.angle_deg - 55.0).abs() < 1e-6);
    assert_eq!(full.surface, RoadSurface::Gravel);
    assert!((full.grade_pct - 4.0).abs() < 1e-6);
    assert!(full.closed_gate);
    assert_eq!(full.label.as_deref(), Some("Col du Neige"));

    let rev = course.reversed();
    assert_eq!(rev.branch_roads().len(), 2);
    assert!((rev.branch_roads()[0].at_m - (lap - 120.0)).abs() < 1e-9);
    assert_eq!(rev.branch_roads()[0].side, LandmarkSide::Right);
    assert!((rev.branch_roads()[0].angle_deg - 125.0).abs() < 1e-6);
    assert_eq!(rev.branch_roads()[0].surface, RoadSurface::Gravel);
    assert!(rev.branch_roads()[0].closed_gate);
    assert_eq!(rev.branch_roads()[0].label.as_deref(), Some("Col du Neige"));
    assert!((rev.branch_roads()[1].at_m - (lap - 30.0)).abs() < 1e-9);
    assert_eq!(rev.branch_roads()[1].side, LandmarkSide::Left);
    assert!((rev.branch_roads()[1].angle_deg - 115.0).abs() < 1e-6);

    let back = rev.reversed();
    assert_eq!(back.branch_roads(), course.branch_roads());

    let err_cases: &[(&str, serde_json::Value)] = &[
        (
            "at_m past lap",
            serde_json::json!([{"at_m": lap, "side": "left"}]),
        ),
        (
            "negative at_m",
            serde_json::json!([{"at_m": -1.0, "side": "left"}]),
        ),
        (
            "vista side",
            serde_json::json!([{"at_m": 20.0, "side": "vista"}]),
        ),
        (
            "span side",
            serde_json::json!([{"at_m": 20.0, "side": "span"}]),
        ),
        (
            "angle_deg low",
            serde_json::json!([{"at_m": 20.0, "side": "left", "angle_deg": 19.0}]),
        ),
        (
            "angle_deg high",
            serde_json::json!([{"at_m": 20.0, "side": "left", "angle_deg": 160.1}]),
        ),
        (
            "length_m low",
            serde_json::json!([{"at_m": 20.0, "side": "left", "length_m": 14.0}]),
        ),
        (
            "width_m high",
            serde_json::json!([{"at_m": 20.0, "side": "left", "width_m": 9.5}]),
        ),
        (
            "grade_pct high",
            serde_json::json!([{"at_m": 20.0, "side": "left", "grade_pct": 19.0}]),
        ),
        (
            "empty label",
            serde_json::json!([{"at_m": 20.0, "side": "left", "label": "   "}]),
        ),
    ];
    for (name, branches) in err_cases {
        let mut doc = tiny_loop_json();
        doc.as_object_mut()
            .unwrap()
            .insert("branch_roads".to_owned(), branches.clone());
        assert!(
            Course::from_str(&doc.to_string()).is_err(),
            "expected err for {name}"
        );
    }
}

#[test]
fn signed_curvature_sign_convention_matches_right_handed_world() {
    // Open S-curve: straight -> right arc (R=100 m) -> straight -> left arc (R=80 m).
    // Heading starts along -Z (-PI/2) so rider's right is +X (flat_right(0, 0, -1) = (+1, 0, 0)).
    let r_right = 100.0;
    let r_left = 80.0;
    let arc_right = r_right * std::f64::consts::FRAC_PI_2;
    let arc_left = r_left * std::f64::consts::FRAC_PI_2;
    let total = 50.0 + arc_right + 50.0 + arc_left;
    let doc = serde_json::json!({
        "name": "S-Bend",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": -std::f64::consts::FRAC_PI_2},
        "segments": [
            {"type": "line", "length_m": 50.0},
            {"type": "arc", "radius_m": r_right, "angle_rad": std::f64::consts::FRAC_PI_2},
            {"type": "line", "length_m": 50.0},
            {"type": "arc", "radius_m": r_left, "angle_rad": -std::f64::consts::FRAC_PI_2}
        ],
        "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&doc.to_string()).expect("s-bend");

    // Straight segment has zero curvature.
    assert!(course.signed_curvature_at(25.0).abs() < 1e-6);

    // First arc turns from -Z toward +X (rider's right, +side): curvature must be +1 / 100.
    let t_entry = course.tangent_at(50.0);
    let t_mid = course.tangent_at(50.0 + arc_right * 0.5);
    let flat_right_entry = [-t_entry[2], 0.0, t_entry[0]];
    let dot_right = flat_right_entry[0] * t_mid[0] + flat_right_entry[2] * t_mid[2];
    assert!(dot_right > 0.5, "first arc must turn toward rider's right");
    let k_right = course.signed_curvature_at(50.0 + arc_right * 0.5);
    assert!(
        (k_right - (1.0 / r_right as f32)).abs() < 1e-4,
        "expected +{}, got {k_right}",
        1.0 / r_right
    );

    // Second arc turns toward rider's left (-side): curvature must be -1 / 80.
    let k_left = course.signed_curvature_at(50.0 + arc_right + 50.0 + arc_left * 0.5);
    assert!(
        (k_left - (-1.0 / r_left as f32)).abs() < 1e-4,
        "expected -{}, got {k_left}",
        1.0 / r_left
    );

    // Reversing flips the sign of curvature at the mirrored position.
    let rev = course.reversed();
    let mirrored_first_mid = course.length_m() - (50.0 + arc_right * 0.5);
    let k_rev = rev.signed_curvature_at(mirrored_first_mid);
    assert!(
        (k_rev + k_right).abs() < 1e-4,
        "reversed curvature {k_rev} should negate forward {k_right}"
    );

    // Non-finite distances return 0.0.
    assert_eq!(course.signed_curvature_at(f64::NAN), 0.0);
}

fn signs_loop_json(signs: serde_json::Value) -> serde_json::Value {
    let mut doc = tiny_loop_json();
    doc.as_object_mut()
        .unwrap()
        .insert("signs".to_owned(), signs);
    doc
}

#[test]
fn signs_parse_defaults_and_sort() {
    let doc = signs_loop_json(serde_json::json!([
        {
            "distance_m": 180.0,
            "title": "Summit",
            "style": "rock"
        },
        {
            "distance_m": 40.0,
            "side": "left",
            "title": "Village",
            "subtitle": "Elev 640 m"
        }
    ]));
    let course = Course::from_str(&doc.to_string()).expect("signs parse");
    assert_eq!(course.signs().len(), 2);
    assert_eq!(course.signs()[0].title, "Village");
    assert_eq!(course.signs()[0].side, LandmarkSide::Left);
    assert_eq!(course.signs()[0].style, None);
    assert_eq!(course.signs()[1].title, "Summit");
    assert_eq!(course.signs()[1].style, Some(SignStyle::Rock));
    assert!((course.signs()[1].yaw_deg - 12.0).abs() < 1e-6);
    assert!(!course.signs()[1].one_way);
}

#[test]
fn signs_parse_rejects_bad_fields() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("lap")
        .length_m();

    let vista = signs_loop_json(serde_json::json!([{
        "distance_m": 10.0,
        "side": "vista",
        "title": "Nope"
    }]));
    let err = Course::from_str(&vista.to_string()).unwrap_err();
    assert!(err.to_string().contains("side"), "{err}");

    let blank_title = signs_loop_json(serde_json::json!([{
        "distance_m": 10.0,
        "title": "   "
    }]));
    let err = Course::from_str(&blank_title.to_string()).unwrap_err();
    assert!(err.to_string().contains("title"), "{err}");

    let long_title = "X".repeat(29);
    let too_long = signs_loop_json(serde_json::json!([{
        "distance_m": 10.0,
        "title": long_title
    }]));
    let err = Course::from_str(&too_long.to_string()).unwrap_err();
    assert!(err.to_string().contains("28"), "{err}");

    let past_lap = signs_loop_json(serde_json::json!([{
        "distance_m": lap + 50.0,
        "title": "Far"
    }]));
    let err = Course::from_str(&past_lap.to_string()).unwrap_err();
    assert!(err.to_string().contains("distance_m"), "{err}");

    let road_bad = signs_loop_json(serde_json::json!([{
        "distance_m": 10.0,
        "title": "Near",
        "road_m": 3.0
    }]));
    let err = Course::from_str(&road_bad.to_string()).unwrap_err();
    assert!(err.to_string().contains("road_m"), "{err}");

    let yaw_bad = signs_loop_json(serde_json::json!([{
        "distance_m": 10.0,
        "title": "Yaw",
        "yaw_deg": 40.0
    }]));
    let err = Course::from_str(&yaw_bad.to_string()).unwrap_err();
    assert!(err.to_string().contains("yaw_deg"), "{err}");
}

#[test]
fn signs_in_travel_order_forward_and_reverse() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("lap")
        .length_m();
    let doc = signs_loop_json(serde_json::json!([
        {
            "distance_m": 50.0,
            "side": "right",
            "title": "Welcome",
            "back_title": "Leaving",
            "back_subtitle": "Careful"
        },
        {
            "distance_m": 100.0,
            "side": "left",
            "title": "One way",
            "one_way": true
        },
        {
            "distance_m": 120.0,
            "side": "right",
            "title": "Countdown",
            "target_distance_m": 200.0
        }
    ]));
    let course = Course::from_str(&doc.to_string()).expect("signs");
    let forward = course.signs_in_travel_order();
    assert_eq!(forward.len(), 3);
    assert_eq!(forward[0].title, "Welcome");

    let rev = course.reversed();
    let travel = rev.signs_in_travel_order();
    assert_eq!(travel.len(), 1, "drops one_way and forward-only countdown");
    let welcome = travel
        .iter()
        .find(|s| s.title == "Leaving")
        .expect("back copy swapped");
    assert_eq!(welcome.subtitle.as_deref(), Some("Careful"));
    assert_eq!(welcome.back_title.as_deref(), Some("Welcome"));
    assert!(welcome.target_distance_m.is_none());
    assert_eq!(welcome.side, LandmarkSide::Left);
    assert!((welcome.distance_m - (lap - 50.0)).abs() < 1e-6);
    assert!(
        !rev.reversed().signs().is_empty(),
        "signs preserved on toggle"
    );
}

#[test]
fn resolve_sign_copy_distance_formats() {
    let lap = Course::from_str(&tiny_loop_json().to_string())
        .expect("lap")
        .length_m();
    let long_doc = serde_json::json!({
        "name": "Open east",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 3000.0}],
        "grade": [{"type": "hold", "length_m": 3000.0, "grade_pct": 0.0}],
        "signs": [{
            "distance_m": 100.0,
            "title": "Col",
            "target_distance_m": 2500.0
        }]
    });
    let course = Course::from_str(&long_doc.to_string()).expect("sign");
    let sign = course.signs()[0].clone();
    let (title, sub) = resolve_sign_copy(&sign, &course).expect("copy");
    assert_eq!(title, "Col");
    assert_eq!(sub.as_deref(), Some("2.4 KM"));

    let token_doc = serde_json::json!({
        "name": "Open token",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 1000.0}],
        "grade": [{"type": "hold", "length_m": 1000.0, "grade_pct": 0.0}],
        "signs": [{
            "distance_m": 100.0,
            "title": "Summit",
            "subtitle": "{dist} to top",
            "target_distance_m": 750.0
        }]
    });
    let token = Course::from_str(&token_doc.to_string()).expect("token");
    let sign = token.signs()[0].clone();
    let (_, sub) = resolve_sign_copy(&sign, &token).expect("token sub");
    assert_eq!(sub.as_deref(), Some("650 M to top"));

    let static_copy = resolve_sign_copy(
        &RoadSign {
            distance_m: 0.0,
            side: LandmarkSide::Right,
            style: None,
            title: "Hi".to_owned(),
            subtitle: None,
            back_title: None,
            back_subtitle: None,
            target_distance_m: None,
            road_m: None,
            yaw_deg: 12.0,
            one_way: false,
        },
        &course,
    )
    .expect("static");
    assert_eq!(static_copy.0, "Hi");

    let behind = RoadSign {
        distance_m: 200.0,
        side: LandmarkSide::Right,
        style: None,
        title: "Bad".to_owned(),
        subtitle: None,
        back_title: None,
        back_subtitle: None,
        target_distance_m: Some(100.0),
        road_m: None,
        yaw_deg: 12.0,
        one_way: false,
    };
    assert!(resolve_sign_copy(&behind, &course).is_none());

    let wrap_near = RoadSign {
        distance_m: lap - 5.0,
        side: LandmarkSide::Right,
        style: None,
        title: "Wrap".to_owned(),
        subtitle: None,
        back_title: None,
        back_subtitle: None,
        target_distance_m: Some(lap - 4.5),
        road_m: None,
        yaw_deg: 12.0,
        one_way: false,
    };
    let loop_course = Course::from_str(&tiny_loop_json().to_string()).expect("loop");
    assert!(resolve_sign_copy(&wrap_near, &loop_course).is_none());
}

#[test]
fn sign_style_from_str_opt() {
    assert_eq!(SignStyle::from_str_opt("wood"), Some(SignStyle::Wood));
    assert_eq!(
        SignStyle::from_str_opt("wayfinder"),
        Some(SignStyle::Wayfinder)
    );
    assert!(SignStyle::from_str_opt("iron").is_none());
    assert_eq!(SignStyle::Wood.as_str(), "wood");
}
