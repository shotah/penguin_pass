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
        .filter(|segment| segment.kind == SegmentKind::Climb && segment.name.ends_with(" climb"))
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
        lower.length_m(lap) > 2_000.0,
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
        (upper.start_m - 3_959.0).abs() < 20.0,
        "{}",
        report(&course, &segments)
    );
    assert!(
        (upper.end_m - 8_357.0).abs() < 20.0,
        "{}",
        report(&course, &segments)
    );
    assert!(
        upper.length_m(lap) > 4_000.0,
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
            let expected: Vec<String> = (2..=climbs.len()).map(|n| format!("Climb {n}")).collect();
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
