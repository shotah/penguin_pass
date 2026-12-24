use super::*;

fn check(field: &FishField, grade_at: impl Fn(f64) -> f32) {
    assert_margins(field);
    assert_partition(field);
    assert_shapes(field, &grade_at);
    assert_gaps(field, &grade_at);
    assert_lane_changes(field);
}

fn assert_margins(field: &FishField) {
    let end = field.length_m() - END_CLEAR_M;
    for fish in field.fish() {
        assert!(
            fish.distance_m >= START_CLEAR_M && fish.distance_m <= end,
            "fish at {} m",
            fish.distance_m
        );
        assert!(fish.slot < field.slots());
    }
    let mut previous = f64::NEG_INFINITY;
    for fish in field.fish() {
        assert!(fish.distance_m > previous, "fish must be in order");
        previous = fish.distance_m;
    }
}

fn assert_partition(field: &FishField) {
    let mut cursor = 0;
    for group in field.groups() {
        assert_eq!(group.first, cursor);
        assert!(group.count > 0);
        cursor += group.count;
    }
    assert_eq!(cursor, field.len());
}

fn assert_shapes(field: &FishField, grade_at: &impl Fn(f64) -> f32) {
    for (index, group) in field.groups().iter().enumerate() {
        let grade = finite_grade(grade_at(field.fish()[group.first].distance_m));
        assert!(
            pattern_allowed(group.pattern, grade, field.slots()),
            "{grade}% produced {}",
            group.pattern
        );
        assert!(count_allowed(group, grade, field.slots()));
        let slice = &field.fish()[group.first..group.first + group.count];
        match group.pattern {
            Pattern::Line => assert_line(slice),
            Pattern::Diagonal => assert_diagonal(slice, field.slots()),
            Pattern::Zigzag => assert_zigzag(slice),
            Pattern::Golden => assert_golden(field, index),
        }
        if slice.len() >= 2 {
            let gap = slice[1].distance_m - slice[0].distance_m;
            assert!((FISH_SPACING_MIN_M..=FISH_SPACING_MAX_M).contains(&gap));
            for window in slice.windows(2) {
                let step = window[1].distance_m - window[0].distance_m;
                assert!(
                    (step - gap).abs() < 1e-9,
                    "spacing inside a group is constant"
                );
            }
        }
    }
}

fn pattern_allowed(pattern: Pattern, grade: f32, slots: u8) -> bool {
    if grade >= STEEP_GRADE_PCT || slots < 2 {
        return pattern == Pattern::Line;
    }
    if grade >= MODERATE_GRADE_PCT {
        return matches!(pattern, Pattern::Line | Pattern::Diagonal);
    }
    pattern != Pattern::Golden || slots >= 3
}

fn count_allowed(group: &FishGroup, grade: f32, slots: u8) -> bool {
    match group.pattern {
        Pattern::Golden => group.count == 1,
        Pattern::Diagonal => group.count == usize::from(slots).min(LINE_MAX),
        Pattern::Line | Pattern::Zigzag => {
            let (lo, hi) = if grade >= STEEP_GRADE_PCT {
                (LINE_MIN, LINE_MIN)
            } else if grade >= MODERATE_GRADE_PCT {
                (LINE_MIN, LINE_MIN + 1)
            } else {
                (LINE_MIN, LINE_MAX)
            };
            (lo..=hi).contains(&group.count)
        }
    }
}

fn assert_line(slice: &[Fish]) {
    assert!(
        slice
            .iter()
            .all(|fish| !fish.golden && fish.slot == slice[0].slot)
    );
}

fn assert_diagonal(slice: &[Fish], slots: u8) {
    assert!(slice.iter().all(|fish| !fish.golden));
    let rising: Vec<u8> = (0..slice.len())
        .map(|i| u8::try_from(i).unwrap_or(0))
        .collect();
    let falling: Vec<u8> = (0..slice.len())
        .map(|i| slots - 1 - u8::try_from(i).unwrap_or(0))
        .collect();
    let got: Vec<u8> = slice.iter().map(|fish| fish.slot).collect();
    assert!(got == rising || got == falling, "{got:?}");
}

fn assert_zigzag(slice: &[Fish]) {
    assert!(slice.iter().all(|fish| !fish.golden));
    assert!(
        slice
            .windows(2)
            .all(|pair| pair[0].slot.abs_diff(pair[1].slot) == 1)
    );
    let slots: Vec<u8> = slice.iter().map(|fish| fish.slot).collect();
    assert!(slots.iter().any(|slot| *slot != slots[0]), "zigzag moves");
}

fn assert_golden(field: &FishField, index: usize) {
    let group = field.groups()[index];
    let fish = field.fish()[group.first];
    assert!(fish.golden);
    let anchor = if index == 0 {
        field.slots() / 2
    } else {
        let prev = field.groups()[index - 1];
        field.fish()[prev.first + prev.count - 1].slot
    };
    assert_eq!(fish.slot.abs_diff(anchor), 2);
}

fn assert_gaps(field: &FishField, grade_at: &impl Fn(f64) -> f32) {
    let groups = field.groups();
    for pair in groups.windows(2) {
        let origin = field.fish()[pair[0].first];
        let left = field.fish()[pair[0].first + pair[0].count - 1];
        let right = field.fish()[pair[1].first];
        let gap = right.distance_m - left.distance_m;
        let grade = finite_grade(grade_at(origin.distance_m));
        let (lo, hi) = gap_bounds(grade);
        assert!(
            gap >= lo && gap <= hi,
            "gap {gap} m after grade {grade}%, expected {lo}..={hi}"
        );
        assert!((GROUP_GAP_MIN_M..=GROUP_GAP_MAX_M).contains(&gap));
    }
}

fn assert_lane_changes(field: &FishField) {
    let fish = field.fish();
    if fish.len() < 2 {
        return;
    }
    for window in fish.windows(2) {
        let distance = window[1].distance_m - window[0].distance_m;
        assert_change(window[0], window[1], distance);
    }
    let wrap = (field.length_m() - fish.last().expect("len").distance_m) + fish[0].distance_m;
    assert_change(*fish.last().expect("len"), fish[0], wrap);
}

fn assert_change(from: Fish, to: Fish, distance: f64) {
    let need = f64::from(from.slot.abs_diff(to.slot)) * METERS_PER_SLOT;
    assert!(
        distance + 1e-6 >= need,
        "slot {} to {} in {distance} m needs {need} m",
        from.slot,
        to.slot
    );
}

#[test]
fn flat_and_steep_roads_follow_the_layout_rules() {
    for seed in 0..12 {
        let flat = FishField::generate(10_000.0, |_| 0.0, seed, 5);
        let steep = FishField::generate(10_000.0, |_| 8.0, seed, 5);
        let moderate = FishField::generate(10_000.0, |_| 3.0, seed, 5);
        check(&flat, |_| 0.0);
        check(&steep, |_| 8.0);
        check(&moderate, |_| 3.0);
        assert!(flat.groups().len() > steep.groups().len(), "seed {seed}");
        assert!(
            steep
                .groups()
                .iter()
                .all(|group| group.pattern == Pattern::Line)
        );
        assert!(steep.fish().iter().all(|fish| !fish.golden));
        assert!(
            moderate
                .groups()
                .iter()
                .all(|group| { matches!(group.pattern, Pattern::Line | Pattern::Diagonal) })
        );
    }
}

#[test]
fn easy_roads_use_every_pattern_and_steep_roads_do_not() {
    let mut saw_golden = false;
    let mut saw_zigzag = false;
    let mut saw_diagonal = false;
    for seed in 0..30 {
        let field = FishField::generate(10_000.0, |_| -4.0, seed, 5);
        for group in field.groups() {
            match group.pattern {
                Pattern::Golden => saw_golden = true,
                Pattern::Zigzag => saw_zigzag = true,
                Pattern::Diagonal => saw_diagonal = true,
                Pattern::Line => {}
            }
        }
    }
    assert!(saw_golden && saw_zigzag && saw_diagonal);
}

#[test]
fn a_tiny_loop_and_a_flat_course_are_deterministic() {
    let course = pp_course::test_fixture::tiny_loop();
    let length = course.length_m();
    let once = FishField::generate(length, |d| course.grade_pct_at(d), 1, 5);
    let twice = FishField::generate(length, |d| course.grade_pct_at(d), 1, 5);
    assert_eq!(once, twice);
    check(&once, |d| course.grade_pct_at(d));
    assert!(!once.is_empty());

    let flat = FishField::generate(10_000.0, |_| 0.0, 1, 5);
    let again = FishField::generate(10_000.0, |_| 0.0, 1, 5);
    let other = FishField::generate(10_000.0, |_| 0.0, 2, 5);
    assert_eq!(flat, again);
    assert_ne!(flat.fish(), other.fish());
    check(&flat, |_| 0.0);
}

#[test]
fn a_non_finite_grade_still_places_fish_and_a_short_lap_does_not() {
    let field = FishField::generate(2_000.0, |_| f32::NAN, 1, 5);
    check(&field, |_| 0.0);
    assert!(!field.is_empty());
    assert!(FishField::generate(120.0, |_| 0.0, 1, 5).is_empty());
    assert!(FishField::generate(f64::NAN, |_| 0.0, 1, 5).is_empty());
    assert!(FishField::generate(10_000.0, |_| 0.0, 1, 0).is_empty());
}

fn handmade(length: f64, fish: Vec<Fish>) -> FishField {
    FishField {
        length_m: length,
        slots: 5,
        fish,
        groups: Vec::new(),
    }
}

fn sample_field() -> FishField {
    handmade(
        1_000.0,
        vec![
            Fish {
                distance_m: 200.0,
                slot: 2,
                golden: false,
            },
            Fish {
                distance_m: 208.0,
                slot: 2,
                golden: false,
            },
            Fish {
                distance_m: 216.0,
                slot: 3,
                golden: false,
            },
            Fish {
                distance_m: 400.0,
                slot: 2,
                golden: true,
            },
        ],
    )
}

fn ride(
    field: &FishField,
    end: f64,
    speed: f64,
    hz: f64,
    slot_at: impl Fn(f64) -> f32,
) -> (FishRun, Vec<FishEvent>) {
    let mut run = FishRun::new(field);
    let mut events = Vec::new();
    let mut dist = 0.0;
    let step = speed / hz;
    while dist < end {
        let next = (dist + step).min(end);
        if next <= dist {
            break;
        }
        events.extend(run.tick(dist, next, slot_at(next)));
        dist = next;
    }
    (run, events)
}

#[test]
fn collection_matches_across_sample_rates_and_speeds() {
    let field = sample_field();
    let end = field.length_m() * 2.0;
    let (_run, reference) = ride(&field, end, 60.0 / 3.6, 60.0, |_| 2.0);
    let combos: Vec<u32> = reference
        .iter()
        .filter_map(|event| match event {
            FishEvent::Collected { combo, .. } => Some(*combo),
            FishEvent::Missed { .. } => None,
        })
        .collect();
    assert_eq!(combos, vec![1, 2, 1, 2, 3, 1]);
    assert_eq!(
        reference
            .iter()
            .filter(|event| matches!(event, FishEvent::Collected { golden: true, .. }))
            .count(),
        2
    );
    for hz in [30.0, 60.0, 144.0] {
        for kph in [5.0, 80.0] {
            let (_run, events) = ride(&field, end, kph / 3.6, hz, |_| 2.0);
            assert_eq!(events, reference, "{kph} km/h at {hz} Hz");
        }
    }
    let mut jumped = FishRun::new(&field);
    let events = jumped.tick(0.0, end, 2.0);
    assert_eq!(events, reference);
    assert_eq!(jumped.count(), 6);
    assert_eq!(jumped.golden_count(), 2);
    assert_eq!(jumped.best_combo(), 3);
    assert_eq!(jumped.combo(), 1);
}

#[test]
fn a_lane_change_between_fish_collects_the_same_way_at_every_rate() {
    let field = handmade(
        1_000.0,
        vec![
            Fish {
                distance_m: 180.0,
                slot: 0,
                golden: false,
            },
            Fish {
                distance_m: 500.0,
                slot: 4,
                golden: false,
            },
            Fish {
                distance_m: 520.0,
                slot: 0,
                golden: false,
            },
        ],
    );
    let slot_at = |distance: f64| if distance < 350.0 { 0.0 } else { 4.0 };
    let (_run, reference) = ride(&field, 1_000.0, 60.0 / 3.6, 60.0, slot_at);
    assert!(matches!(
        reference.as_slice(),
        [
            FishEvent::Collected {
                index: 0,
                combo: 1,
                ..
            },
            FishEvent::Collected {
                index: 1,
                combo: 2,
                ..
            },
            FishEvent::Missed { index: 2 },
        ]
    ));
    for hz in [30.0, 60.0, 144.0] {
        for kph in [5.0, 80.0] {
            let (_run, events) = ride(&field, 1_000.0, kph / 3.6, hz, slot_at);
            assert_eq!(events, reference, "{kph} km/h at {hz} Hz");
        }
    }
}

#[test]
fn mid_move_slots_use_a_half_slot_window() {
    let field = handmade(
        1_000.0,
        vec![
            Fish {
                distance_m: 100.0,
                slot: 2,
                golden: false,
            },
            Fish {
                distance_m: 110.0,
                slot: 3,
                golden: false,
            },
        ],
    );
    let collect = |slot: f32| FishRun::new(&field).tick(0.0, 200.0, slot);
    assert!(matches!(
        collect(2.0).as_slice(),
        [
            FishEvent::Collected { index: 0, .. },
            FishEvent::Missed { index: 1 }
        ]
    ));
    assert!(matches!(
        collect(2.5).as_slice(),
        [
            FishEvent::Collected {
                index: 0,
                combo: 1,
                ..
            },
            FishEvent::Collected {
                index: 1,
                combo: 2,
                ..
            },
        ]
    ));
    assert!(matches!(
        collect(2.51).as_slice(),
        [
            FishEvent::Missed { index: 0 },
            FishEvent::Collected { index: 1, .. }
        ]
    ));
    assert!(matches!(
        collect(1.5).as_slice(),
        [
            FishEvent::Collected { index: 0, .. },
            FishEvent::Missed { index: 1 }
        ]
    ));
    assert!(
        collect(f32::NAN)
            .iter()
            .all(|event| matches!(event, FishEvent::Missed { .. }))
    );
}

#[test]
fn fish_return_on_the_next_lap_and_a_repeated_interval_does_not() {
    let field = handmade(
        1_000.0,
        vec![
            Fish {
                distance_m: 120.0,
                slot: 1,
                golden: false,
            },
            Fish {
                distance_m: 980.0,
                slot: 1,
                golden: true,
            },
        ],
    );
    let mut run = FishRun::new(&field);
    let events = run.tick(900.0, 1_200.0, 1.0);
    assert_eq!(
        events,
        vec![
            FishEvent::Collected {
                index: 1,
                golden: true,
                combo: 1
            },
            FishEvent::Collected {
                index: 0,
                golden: false,
                combo: 2
            },
        ]
    );
    assert!(run.tick(900.0, 1_200.0, 1.0).is_empty());
    assert!(run.tick(1_200.0, 900.0, 1.0).is_empty());
    let again = run.tick(1_900.0, 2_200.0, 1.0);
    assert_eq!(
        again,
        vec![
            FishEvent::Collected {
                index: 1,
                golden: true,
                combo: 3
            },
            FishEvent::Collected {
                index: 0,
                golden: false,
                combo: 4
            },
        ]
    );
    assert_eq!(run.count(), 4);
    assert_eq!(run.golden_count(), 2);
    assert_eq!(run.best_combo(), 4);
}

#[test]
fn ahead_lists_only_the_window_and_wraps_the_lap() {
    let field = sample_field();
    let run = FishRun::new(&field);
    let near = run.ahead(0.0, 205.0);
    assert_eq!(near.len(), 1);
    assert_eq!(near[0].index, 0);
    assert!((near[0].ahead_m - 200.0).abs() < 1e-9);
    let window = run.ahead(190.0, 30.0);
    assert_eq!(window.len(), 3);
    assert!(window[0].ahead_m < window[1].ahead_m);
    assert!(run.ahead(0.0, 0.0).is_empty());

    let mut run = FishRun::new(&field);
    let _ = run.tick(0.0, 210.0, 2.0);
    let after = run.ahead(210.0, 20.0);
    assert_eq!(after.len(), 1);
    assert_eq!(after[0].index, 2);

    let wrapped = run.ahead(950.0, 300.0);
    assert!(
        wrapped
            .iter()
            .any(|fish| fish.index == 0 && fish.ahead_m < 300.0)
    );
}
