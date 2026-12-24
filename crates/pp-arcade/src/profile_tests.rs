use std::fs;
use std::path::{Path, PathBuf};

use super::*;

fn date(year: i32, month: u8, day: u8) -> LocalDate {
    LocalDate { year, month, day }
}

fn ride(seconds: f64) -> RideOutcome {
    RideOutcome {
        duration_s: seconds,
        ..RideOutcome::default()
    }
}

fn badge(id: &str) -> &'static Badge {
    Badge::get(id).unwrap_or_else(|| panic!("missing badge {id}"))
}

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "pp-arcade-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("clock")
                .as_nanos()
        ));
        fs::create_dir_all(&path).expect("temp dir");
        Self(path)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn the_catalog_is_stable_and_every_badge_has_a_target() {
    assert_eq!(Badge::catalog().len(), 20);
    let mut ids = Vec::new();
    for badge in Badge::catalog() {
        assert!(!badge.id.is_empty());
        assert!(!badge.name.is_empty());
        assert!(!badge.description.is_empty());
        assert!(badge.target() > 0.0);
        assert!(ids.iter().all(|id| *id != badge.id));
        ids.push(badge.id);
        if let Some(kit) = badge.kit {
            assert_eq!(kit, KIT_KOM_DOTS);
        }
    }
    assert_eq!(COURSES.len(), 8);
    assert_eq!(badge("every-course").target(), 8.0);
    assert_eq!(badge("hour-ride").target(), HOUR_RIDE_S);
    assert_eq!(badge("climb-8849").target(), 8_849.0);
    assert_eq!(badge("first-ride").kit, None);
    assert_eq!(badge("climb-1000").kit, None);
    assert_eq!(badge("climb-8849").kit, Some(KIT_KOM_DOTS));
}

#[test]
fn a_ride_under_one_minute_changes_nothing() {
    let mut profile = Profile::default();
    let earned = profile.apply_ride(
        &RideOutcome {
            duration_s: 59.9,
            distance_m: 100_000.0,
            ascent_m: 5_000.0,
            fish: 500,
            golden_fish: 4,
            best_combo: 40,
            course_id: "penguin_pass".to_owned(),
            penguin_pass_laps: 3,
            segment_record: true,
        },
        date(2026, 1, 1),
    );
    assert!(earned.is_empty());
    assert_eq!(profile, Profile::default());
    assert!(
        profile
            .apply_ride(&ride(f64::NAN), date(2026, 1, 1))
            .is_empty()
    );
    assert_eq!(profile.rides(), 0);
}

#[test]
fn one_long_ride_earns_every_total_badge_once_and_in_order() {
    let mut profile = Profile::default();
    let outcome = RideOutcome {
        duration_s: HOUR_RIDE_S,
        distance_m: 1_000_000.0,
        ascent_m: 8_849.0,
        fish: 10_000,
        golden_fish: 3,
        best_combo: 25,
        course_id: "penguin_pass".to_owned(),
        penguin_pass_laps: 1,
        segment_record: true,
    };
    let earned = profile.apply_ride(&outcome, date(2026, 1, 1));
    let expect: Vec<&str> = Badge::catalog()
        .iter()
        .map(|item| item.id)
        .filter(|id| !id.starts_with("streak") && *id != "every-course")
        .collect();
    let got: Vec<&str> = earned.iter().map(BadgeId::as_str).collect();
    assert_eq!(got, expect);
    assert_eq!(profile.kits(), vec![KIT_KOM_DOTS]);
    let again = profile.apply_ride(&outcome, date(2026, 1, 2));
    assert!(again.is_empty(), "{again:?}");
    assert_eq!(profile.rides(), 2);
    assert_eq!(profile.distance_m(), 2_000_000.0);
    assert_eq!(profile.streak_days(), 2);
    assert!(!profile.has_badge("streak-3"));
    assert!(!profile.has_badge("every-course"));
}

#[test]
fn partial_totals_do_not_earn_the_next_badge() {
    let mut profile = Profile::default();
    let _ = profile.apply_ride(
        &RideOutcome {
            duration_s: 120.0,
            distance_m: 5_000.0,
            ascent_m: 250.0,
            fish: 40,
            best_combo: 10,
            ..RideOutcome::default()
        },
        date(2026, 3, 1),
    );
    assert_eq!(profile.progress(badge("distance-10")), (5_000.0, 10_000.0));
    assert_eq!(profile.progress(badge("climb-1000")), (250.0, 1_000.0));
    assert_eq!(profile.progress(badge("fish-100")), (40.0, 100.0));
    assert_eq!(profile.progress(badge("combo-25")), (10.0, 25.0));
    assert_eq!(profile.progress(badge("first-ride")), (1.0, 1.0));
    assert_eq!(profile.progress(badge("hour-ride")), (120.0, HOUR_RIDE_S));
    assert!(!profile.has_badge("distance-10"));
    assert!(!profile.has_badge("hour-ride"));
    let _ = profile.apply_ride(
        &RideOutcome {
            duration_s: 3_599.0,
            distance_m: 4_999.0,
            ascent_m: 749.0,
            fish: 59,
            best_combo: 14,
            ..RideOutcome::default()
        },
        date(2026, 3, 1),
    );
    assert!(!profile.has_badge("distance-10"));
    assert!(!profile.has_badge("climb-1000"));
    assert!(!profile.has_badge("fish-100"));
    assert!(!profile.has_badge("combo-25"));
    assert!(!profile.has_badge("hour-ride"));
}

#[test]
fn every_course_needs_every_shipped_road() {
    let mut profile = Profile::default();
    for (index, course) in COURSES.iter().enumerate() {
        let earned = profile.apply_ride(
            &RideOutcome {
                duration_s: 60.0,
                course_id: (*course).to_owned(),
                ..RideOutcome::default()
            },
            date(2026, 6, 1),
        );
        if index == 0 {
            assert_eq!(earned, vec![BadgeId::from("first-ride")]);
        } else if index + 1 == COURSES.len() {
            assert_eq!(earned, vec![BadgeId::from("every-course")]);
        } else {
            assert!(earned.is_empty(), "{earned:?}");
        }
    }
    assert_eq!(profile.progress(badge("every-course")), (8.0, 8.0));
    let mut other = Profile::default();
    for course in ["penguin_pass", "flat", "rolling", "mountain", "volcano"] {
        let _ = other.apply_ride(
            &RideOutcome {
                duration_s: 60.0,
                course_id: course.to_owned(),
                ..RideOutcome::default()
            },
            date(2026, 6, 2),
        );
    }
    assert!(!other.has_badge("every-course"));
    assert_eq!(other.progress(badge("every-course")), (4.0, 8.0));
}

#[test]
fn streaks_cross_month_ends_year_ends_and_a_skipped_day() {
    let mut profile = Profile::default();
    let _ = profile.apply_ride(&ride(600.0), date(2026, 1, 31));
    let earned = profile.apply_ride(&ride(600.0), date(2026, 2, 1));
    assert!(earned.is_empty());
    assert_eq!(profile.streak_days(), 2);

    let mut year = Profile::default();
    let _ = year.apply_ride(&ride(600.0), date(2025, 12, 31));
    let _ = year.apply_ride(&ride(600.0), date(2026, 1, 1));
    assert_eq!(year.streak_days(), 2);

    let mut leap = Profile::default();
    let _ = leap.apply_ride(&ride(600.0), date(2024, 2, 28));
    let _ = leap.apply_ride(&ride(600.0), date(2024, 2, 29));
    let earned = leap.apply_ride(&ride(600.0), date(2024, 3, 1));
    assert!(earned.iter().any(|id| id.as_str() == "streak-3"));
    assert_eq!(leap.streak_days(), 3);

    let mut plain = Profile::default();
    let _ = plain.apply_ride(&ride(600.0), date(2025, 2, 28));
    let _ = plain.apply_ride(&ride(600.0), date(2025, 3, 1));
    assert_eq!(plain.streak_days(), 2);
    assert!(LocalDate::new(2025, 2, 29).is_none());
    assert!(LocalDate::new(2024, 2, 29).is_some());

    let mut skipped = Profile::default();
    let _ = skipped.apply_ride(&ride(600.0), date(2026, 4, 1));
    let _ = skipped.apply_ride(&ride(600.0), date(2026, 4, 2));
    let _ = skipped.apply_ride(&ride(600.0), date(2026, 4, 3));
    assert!(skipped.has_badge("streak-3"));
    let _ = skipped.apply_ride(&ride(600.0), date(2026, 4, 5));
    assert_eq!(skipped.streak_days(), 1);
    assert!(skipped.has_badge("streak-3"));
    assert_eq!(skipped.streak_last(), Some(date(2026, 4, 5)));
}

#[test]
fn a_short_ride_does_not_consume_or_reset_the_streak_day() {
    let mut profile = Profile::default();
    let _ = profile.apply_ride(&ride(600.0), date(2026, 5, 1));
    let _ = profile.apply_ride(
        &RideOutcome {
            duration_s: 540.0,
            distance_m: 1_000.0,
            ..RideOutcome::default()
        },
        date(2026, 5, 2),
    );
    assert_eq!(profile.streak_days(), 1);
    assert_eq!(profile.streak_last(), Some(date(2026, 5, 1)));
    assert_eq!(profile.rides(), 2);
    assert_eq!(profile.distance_m(), 1_000.0);
    let _ = profile.apply_ride(&ride(600.0), date(2026, 5, 2));
    assert_eq!(profile.streak_days(), 2);

    let mut blocked = Profile::default();
    let _ = blocked.apply_ride(&ride(600.0), date(2026, 6, 1));
    let _ = blocked.apply_ride(
        &RideOutcome {
            duration_s: 30.0,
            distance_m: 9_000.0,
            ..RideOutcome::default()
        },
        date(2026, 6, 2),
    );
    assert_eq!(blocked.rides(), 1);
    assert_eq!(blocked.distance_m(), 0.0);
    let _ = blocked.apply_ride(&ride(600.0), date(2026, 6, 2));
    assert_eq!(blocked.streak_days(), 2);

    let mut backwards = Profile::default();
    let _ = backwards.apply_ride(&ride(600.0), date(2026, 7, 5));
    let _ = backwards.apply_ride(&ride(600.0), date(2026, 7, 4));
    assert_eq!(backwards.streak_days(), 1);
    assert_eq!(backwards.streak_last(), Some(date(2026, 7, 5)));
    assert_eq!(backwards.rides(), 2);

    let mut impossible = Profile::default();
    let _ = impossible.apply_ride(&ride(600.0), date(2026, 8, 1));
    let _ = impossible.apply_ride(&ride(600.0), date(2026, 2, 30));
    assert_eq!(impossible.rides(), 2);
    assert_eq!(impossible.streak_days(), 1);
    assert_eq!(impossible.streak_last(), Some(date(2026, 8, 1)));
}

#[test]
fn thirty_days_earn_the_streak_badges_on_the_day() {
    let mut profile = Profile::default();
    for day in 1..=30 {
        let earned = profile.apply_ride(&ride(600.0), date(2026, 1, day));
        match day {
            1 => assert_eq!(earned, vec![BadgeId::from("first-ride")]),
            3 => assert_eq!(earned, vec![BadgeId::from("streak-3")]),
            7 => assert_eq!(earned, vec![BadgeId::from("streak-7")]),
            30 => assert_eq!(earned, vec![BadgeId::from("streak-30")]),
            _ => assert!(earned.is_empty(), "day {day}: {earned:?}"),
        }
    }
    assert_eq!(profile.streak_days(), 30);
    assert_eq!(profile.progress(badge("streak-3")), (30.0, 3.0));
    let again = profile.apply_ride(&ride(600.0), date(2026, 1, 30));
    assert!(again.is_empty());
    assert_eq!(profile.streak_days(), 30);
}

#[test]
fn calendar_steps_match_the_civil_day() {
    let step = |from: LocalDate, to: LocalDate| to.epoch_day().unwrap() - from.epoch_day().unwrap();
    assert_eq!(step(date(2026, 1, 31), date(2026, 2, 1)), 1);
    assert_eq!(step(date(2025, 12, 31), date(2026, 1, 1)), 1);
    assert_eq!(step(date(2024, 2, 28), date(2024, 2, 29)), 1);
    assert_eq!(step(date(2024, 2, 29), date(2024, 3, 1)), 1);
    assert_eq!(step(date(2025, 2, 28), date(2025, 3, 1)), 1);
    assert_eq!(step(date(2026, 1, 1), date(2026, 1, 3)), 2);
    assert_eq!(date(1970, 1, 1).epoch_day(), Some(0));
    assert!(date(2026, 2, 30).epoch_day().is_none());
}

#[test]
fn a_profile_round_trips_and_an_older_file_still_loads() {
    let dir = TempDir::new();
    let path = dir.0.join("nested").join("arcade.toml");
    let mut profile = Profile::default();
    let _ = profile.apply_ride(
        &RideOutcome {
            duration_s: 600.0,
            distance_m: 12_000.0,
            ascent_m: 400.0,
            fish: 30,
            golden_fish: 2,
            best_combo: 8,
            course_id: "desert".to_owned(),
            penguin_pass_laps: 0,
            segment_record: false,
        },
        date(2026, 11, 20),
    );
    profile.save(&path).expect("save");
    let text = fs::read_to_string(&path).expect("read");
    assert!(text.starts_with('#'), "{text}");
    assert!(text.contains("ten minutes"), "{text}");
    assert!(tmp_files(path.parent().expect("parent")).is_empty());
    let loaded = Profile::load(&path);
    assert_eq!(loaded, profile);

    let old = dir.0.join("old.toml");
    fs::write(
        &old,
        "\
rides = 4
distance_m = 1500
fish = 9
best_combo = 6
future = true

[[badges]]
id = \"first-ride\"
earned = { year = 2020, month = 5, day = 2 }
",
    )
    .expect("old file");
    let loaded = Profile::load(&old);
    assert_eq!(loaded.rides(), 4);
    assert_eq!(loaded.distance_m(), 1_500.0);
    assert_eq!(loaded.fish(), 9);
    assert_eq!(loaded.best_combo(), 6);
    assert_eq!(loaded.golden_fish(), 0);
    assert_eq!(loaded.streak_days(), 0);
    assert!(loaded.has_badge("first-ride"));
    assert_eq!(loaded.kits(), Vec::<&str>::new());
}

#[test]
fn an_older_file_does_not_award_a_badge_twice_and_keeps_unknown_ids() {
    let dir = TempDir::new();
    let path = dir.0.join("partial.toml");
    fs::write(
        &path,
        "\
rides = 1
time_s = 90

[[badges]]
id = \"first-ride\"
earned = { year = 2020, month = 5, day = 2 }

[[badges]]
id = \"future-badge\"
earned = { year = 2024, month = 1, day = 1 }
",
    )
    .expect("partial");
    let mut loaded = Profile::load(&path);
    assert!(loaded.has_badge("future-badge"));
    let earned = loaded.apply_ride(&ride(90.0), date(2026, 1, 2));
    assert!(!earned.iter().any(|id| id.as_str() == "first-ride"));
    assert!(loaded.has_badge("future-badge"));
    loaded.save(&path).expect("save");
    let again = Profile::load(&path);
    assert!(again.has_badge("future-badge"));
    assert!(again.has_badge("first-ride"));
    assert_eq!(again.rides(), 2);
}

#[test]
fn a_missing_file_is_fresh_and_a_corrupt_file_is_set_aside() {
    let dir = TempDir::new();
    let missing = dir.0.join("missing.toml");
    assert_eq!(Profile::load(&missing), Profile::default());
    assert!(!missing.exists());

    let empty = dir.0.join("empty.toml");
    fs::write(&empty, "  \n# only a comment\n").expect("empty");
    assert_eq!(Profile::load(&empty), Profile::default());
    assert!(!dir.0.join("empty.toml.bad").exists());
    assert!(
        fs::read_to_string(&empty)
            .expect("kept")
            .contains("comment")
    );

    let broken = dir.0.join("arcade.toml");
    let text = "rides = [1, 2\n";
    fs::write(&broken, text).expect("broken");
    assert_eq!(Profile::load(&broken), Profile::default());
    let bad = dir.0.join("arcade.toml.bad");
    assert_eq!(fs::read_to_string(&bad).expect("bad copy"), text);
    let fresh = fs::read_to_string(&broken).expect("replaced");
    assert!(fresh.contains("rides"), "{fresh}");
    assert_eq!(Profile::load(&broken), Profile::default());
    assert_eq!(fs::read_to_string(&bad).expect("still aside"), text);
    assert!(tmp_files(&dir.0).is_empty());
}

#[test]
fn save_creates_the_parent_and_removes_a_failed_temp_file() {
    let dir = TempDir::new();
    let path = dir.0.join("a").join("b").join("arcade.toml");
    Profile::default().save(&path).expect("save");
    assert!(path.is_file());
    assert!(tmp_files(path.parent().expect("parent")).is_empty());

    let blocked = dir.0.join("blocked.toml");
    fs::create_dir(&blocked).expect("dir");
    assert!(Profile::default().save(&blocked).is_err());
    assert!(tmp_files(&dir.0).is_empty());
}

fn tmp_files(dir: &Path) -> Vec<String> {
    fs::read_dir(dir)
        .expect("read dir")
        .filter_map(|entry| entry.ok())
        .map(|entry| entry.file_name().to_string_lossy().into_owned())
        .filter(|name| name.contains(".tmp"))
        .collect()
}
