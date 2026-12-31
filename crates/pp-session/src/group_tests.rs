use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use pp_routegen::TerrainPreset;

use crate::{CourseChoice, RideEvent, Session, Settings};

fn quiet() -> Settings {
    Settings {
        dashboard_enabled: false,
        ..Settings::default()
    }
}

fn flat() -> CourseChoice {
    CourseChoice::generated_v1(TerrainPreset::Flat, 5, 1)
}

struct Temp(PathBuf);

impl Temp {
    fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(0);
        let n = N.fetch_add(1, Ordering::Relaxed);
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("pp-group-{}-{nanos}-{n}", std::process::id()));
        fs::create_dir_all(&path).expect("temp");
        Self(path)
    }
}

impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn drafting_is_faster_than_an_empty_road_and_zero_bots_stay_empty() {
    let mut with_bots = Session::new(quiet());
    with_bots.set_course(flat()).expect("flat");
    with_bots.set_sim_power(360);
    let mut alone = quiet();
    alone.bots_count = 0;
    let mut alone = Session::new(alone);
    alone.set_course(flat()).expect("flat");
    alone.set_sim_power(220);

    let mut drafted = false;
    let mut faster = false;
    let mut closest = f64::MAX;
    for _ in 0..12_000 {
        let me = with_bots.telemetry().distance_m;
        if let Some(bot) = with_bots
            .play()
            .bots
            .iter()
            .filter(|bot| bot.total_distance_m > me)
            .min_by(|left, right| {
                left.total_distance_m
                    .partial_cmp(&right.total_distance_m)
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
        {
            closest = closest.min(bot.total_distance_m - me);
            with_bots.set_lane_position(bot.slot);
        }
        with_bots.tick(0.05);
        alone.tick(0.05);
        assert!(alone.play().bots.is_empty());
        assert_eq!(alone.play().draft_saving_pct, 0);
        if with_bots.play().draft_saving_pct > 0 {
            drafted = true;
            if with_bots.telemetry().speed_mps > alone.telemetry().speed_mps + 0.05 {
                faster = true;
                break;
            }
        }
    }
    assert!(drafted, "never sat in a draft, closest gap {closest:.1} m");
    assert!(faster, "draft did not raise speed");
    assert!(!with_bots.play().bots.is_empty());
}

#[test]
fn a_workout_sends_target_power_then_releases_to_grade() {
    let mut session = Session::new(quiet());
    session.select_workout(Some("endurance-20"));
    session.set_sim_power(160);
    session.tick(1.0);
    let (grade, target) = session.sim_grade_and_target();
    assert!(grade.is_none(), "grade {grade:?} while ERG holds");
    assert!(target.is_some(), "expected a target power");
    assert!(
        session
            .drain_events()
            .iter()
            .any(|event| { matches!(event, RideEvent::WorkoutStepStarted { .. }) })
    );
    let before = session
        .play()
        .workout
        .as_ref()
        .and_then(|view| view.target_w)
        .expect("target");
    session.set_workout_bias(25);
    let after = session
        .play()
        .workout
        .as_ref()
        .and_then(|view| view.target_w)
        .expect("biased target");
    assert!(after > before, "{after} vs {before}");

    session.set_sim_power(0);
    session.tick(1.2);
    let (grade, _) = session.sim_grade_and_target();
    assert!(grade.is_some(), "grade should resume after the rider stops");

    let dir = Temp::new();
    fs::create_dir_all(dir.0.join("workouts")).expect("workouts");
    fs::write(
            dir.0.join("workouts").join("open.zwo"),
            r#"<workout_file><name>Open</name><workout><FreeRide Duration="30"/></workout></workout_file>"#,
        )
        .expect("zwo");
    let mut open = Session::new(quiet());
    open.set_rides_dir(Some(dir.0.clone()));
    assert!(open.workouts().iter().any(|workout| workout.id == "open"));
    open.select_workout(Some("open"));
    open.set_sim_power(140);
    open.tick(1.0);
    let (grade, target) = open.sim_grade_and_target();
    assert!(target.is_none(), "free ride holds no target");
    assert!(grade.is_some(), "free ride sends grade");

    open.skip_workout_step();
    assert!(
        open.drain_events()
            .iter()
            .any(|event| { matches!(event, RideEvent::WorkoutFinished { .. }) })
    );
}

#[test]
fn a_ramp_test_offers_an_ftp_and_accepting_it_saves_settings() {
    let dir = Temp::new();
    let mut session = Session::new(quiet());
    session.set_settings_path(dir.0.join("settings.toml"));
    session.select_workout(Some("ramp-test"));
    session.set_sim_power(200);
    let mut offered = None;
    for _ in 0..2_000 {
        session.tick(1.0);
        for event in session.drain_events() {
            if let RideEvent::WorkoutFinished { ramp_test_ftp_w } = event {
                offered = ramp_test_ftp_w;
            }
        }
        if offered.is_some() {
            break;
        }
    }
    let ftp = offered.expect("ramp test ftp");
    assert_ne!(ftp, session.settings().ftp_w);
    session.accept_ramp_ftp(ftp);
    assert_eq!(session.settings().ftp_w, ftp);
    let text = fs::read_to_string(dir.0.join("settings.toml")).expect("saved settings");
    assert!(text.contains(&format!("ftp_w = {ftp}")), "{text}");
    assert!(session.summary().workout_result.is_some());
}

#[test]
fn start_ftp_test_pairs_ramp_test_with_tuning_loop() {
    let mut session = Session::new(quiet());
    session.start_ftp_test();
    assert_eq!(
        session.selected_workout_id(),
        Some(crate::FTP_TEST_WORKOUT_ID)
    );
    assert_eq!(
        session.course_choice().route_id(),
        Some(crate::FTP_TEST_ROUTE_ID)
    );
    assert!(crate::ftp_test_selected(
        session.selected_workout_id(),
        session.course_choice().route_id()
    ));
    session.set_sim_power(200);
    let mut offered = None;
    for _ in 0..2_000 {
        session.tick(1.0);
        for event in session.drain_events() {
            if let RideEvent::WorkoutFinished { ramp_test_ftp_w } = event {
                offered = ramp_test_ftp_w;
            }
        }
        if offered.is_some() {
            break;
        }
    }
    let ftp = offered.expect("ramp test ftp");
    session.end_ride();
    let summary = session.summary();
    let result = summary.workout_result.expect("workout result");
    assert_eq!(
        result.ramp_test_ftp_w.map(|watts| watts.round() as u16),
        Some(ftp)
    );
    assert!(
        summary.suggested_ftp_w.is_none(),
        "unsaved virtual rides still hide the generic FTP suggestion"
    );
}

const SIGNE_AUTHORED_FLAT_WKG: f32 = 3.6;

fn signe_pace(session: &Session) -> f32 {
    session
        .play()
        .bots
        .iter()
        .find(|bot| bot.name == "Signe")
        .and_then(|bot| bot.pace_wkg)
        .expect("Signe on the road")
}

fn start_penguin_pass(session: &mut Session) {
    session
        .set_course(CourseChoice::json_route("penguin_pass"))
        .expect("penguin pass");
    session.set_sim_power(200);
    session.tick(1.0);
}

#[test]
fn bot_pace_wkg_halved_at_default_bot_power_trim() {
    let mut session = Session::new(quiet());
    start_penguin_pass(&mut session);
    let tag = signe_pace(&session);
    assert!(
        (tag - SIGNE_AUTHORED_FLAT_WKG * 0.5).abs() < 1.0e-4,
        "default 50% tag {tag} vs {}",
        SIGNE_AUTHORED_FLAT_WKG * 0.5
    );
}

#[test]
fn bot_pace_wkg_matches_authored_cast_at_full_trim() {
    let mut session = Session::new(Settings {
        bot_power_pct: 100,
        dashboard_enabled: false,
        ..Settings::default()
    });
    start_penguin_pass(&mut session);
    let tag = signe_pace(&session);
    assert!(
        (tag - SIGNE_AUTHORED_FLAT_WKG).abs() < 1.0e-4,
        "100% tag {tag} vs {SIGNE_AUTHORED_FLAT_WKG}"
    );
}

#[test]
fn bot_pace_wkg_scales_with_ftp_and_bot_power_pct() {
    let mut session = Session::new(Settings {
        ftp_w: 300,
        bot_power_pct: 100,
        dashboard_enabled: false,
        ..Settings::default()
    });
    start_penguin_pass(&mut session);
    let tag = signe_pace(&session);
    assert!(
        (tag - SIGNE_AUTHORED_FLAT_WKG * 1.5).abs() < 0.01,
        "FTP 300 at 100% tag {tag}"
    );

    let mut default_trim = Session::new(Settings {
        ftp_w: 300,
        dashboard_enabled: false,
        ..Settings::default()
    });
    start_penguin_pass(&mut default_trim);
    let at_fifty = signe_pace(&default_trim);
    assert!(
        (at_fifty - SIGNE_AUTHORED_FLAT_WKG * 0.75).abs() < 0.01,
        "FTP 300 at default 50% tag {at_fifty}"
    );
}

#[test]
fn bot_power_pct_mid_ride_rescales_without_resetting_positions() {
    let mut session = Session::new(quiet());
    start_penguin_pass(&mut session);
    for _ in 0..40 {
        session.tick(0.05);
    }
    let before_tag = signe_pace(&session);
    let before_ids: Vec<u32> = session.play().bots.iter().map(|bot| bot.id).collect();
    let before_dist: Vec<f64> = session
        .play()
        .bots
        .iter()
        .map(|bot| bot.total_distance_m)
        .collect();

    let mut updated = session.settings().clone();
    updated.bot_power_pct = 25;
    session.apply_settings(updated);
    session.tick(0.05);

    let after_tag = signe_pace(&session);
    assert!(
        (after_tag - before_tag * 0.5).abs() < 0.02,
        "50% -> 25% tag {before_tag} -> {after_tag}"
    );
    let after_ids: Vec<u32> = session.play().bots.iter().map(|bot| bot.id).collect();
    let after_dist: Vec<f64> = session
        .play()
        .bots
        .iter()
        .map(|bot| bot.total_distance_m)
        .collect();
    assert_eq!(before_ids, after_ids);
    for (before, after) in before_dist.iter().zip(after_dist.iter()) {
        assert!(
            *after >= *before - 0.01,
            "distance rewound from {before} to {after}"
        );
        assert!(
            *after - *before < 2.0,
            "distance jumped from {before} to {after}"
        );
    }
}

#[test]
fn bot_riders_all_swaps_peloton_presets() {
    let mut session = Session::new(Settings {
        bots_count: 12,
        dashboard_enabled: false,
        ..Settings::default()
    });
    session
        .set_course(CourseChoice::json_route("penguin_pass"))
        .expect("penguin pass");
    session.set_sim_power(200);
    session.tick(1.0);
    assert_eq!(session.play().bots[2].preset, "maya");

    let mut updated = session.settings().clone();
    updated.bot_riders = "all".to_owned();
    session.apply_settings(updated);
    session.tick(1.0);
    assert_eq!(session.play().bots[2].preset, "penguin");
    assert_eq!(session.play().bots[5].preset, "goblin");
}

#[test]
fn course_arcade_false_gates_fish_and_powerups() {
    let mut tuning = Session::new(Settings {
        arcade: true,
        dashboard_enabled: false,
        ..Settings::default()
    });
    tuning
        .set_course(CourseChoice::json_route("tuning_loop"))
        .expect("tuning loop");
    assert!(!tuning.effective_fish());
    assert!(!tuning.effective_powerups());
    assert!(!tuning.effective_arcade());

    let mut pass = Session::new(Settings {
        arcade: true,
        dashboard_enabled: false,
        ..Settings::default()
    });
    pass.set_course(CourseChoice::json_route("penguin_pass"))
        .expect("penguin pass");
    assert!(pass.effective_fish());
    assert!(pass.effective_powerups());

    let mut pass_off = Session::new(Settings {
        arcade: false,
        dashboard_enabled: false,
        ..Settings::default()
    });
    pass_off
        .set_course(CourseChoice::json_route("penguin_pass"))
        .expect("penguin pass");
    assert!(!pass_off.effective_fish());
    assert!(!pass_off.effective_powerups());
}

#[test]
fn lonely_road_spawns_no_bots_penguin_pass_keeps_bots() {
    let mut lonely = Session::new(Settings {
        bots_count: 8,
        dashboard_enabled: false,
        ..Settings::default()
    });
    lonely
        .set_course(CourseChoice::json_route("lonely_road"))
        .expect("lonely road");
    lonely.set_sim_power(200);
    lonely.tick(1.0);
    assert!(lonely.play().bots.is_empty());

    let mut pass = Session::new(Settings {
        bots_count: 8,
        dashboard_enabled: false,
        ..Settings::default()
    });
    pass.set_course(CourseChoice::json_route("penguin_pass"))
        .expect("penguin pass");
    pass.set_sim_power(200);
    pass.tick(1.0);
    assert!(!pass.play().bots.is_empty());
}

#[test]
fn peak_curve_personalizes_sprints_and_leaves_ramp_tests_unchanged() {
    use crate::coach::{CoachProfile, PeakPowerCurve};

    fn sprint_target(session: &mut Session) -> f32 {
        session.skip_workout_step();
        session
            .play()
            .workout
            .as_ref()
            .and_then(|view| view.target_w)
            .expect("sprint target after warmup")
    }

    let mut baseline = Session::new(quiet());
    baseline.select_workout(Some("sprints"));
    let stock = sprint_target(&mut baseline);

    let dir = Temp::new();
    let mut settings = quiet();
    settings.ftp_w = 250;
    CoachProfile {
        peaks: PeakPowerCurve {
            peak_5s_w: Some(1_200),
            ..PeakPowerCurve::default()
        },
        ..CoachProfile::default()
    }
    .save(dir.0.join("coach.toml"))
    .expect("coach");
    settings
        .save(dir.0.join("settings.toml"))
        .expect("settings");
    let mut tailored = Session::new(settings);
    tailored.set_settings_path(dir.0.join("settings.toml"));
    tailored.select_workout(Some("sprints"));
    let scaled = sprint_target(&mut tailored);

    assert!(
        scaled > stock + 50.0,
        "personalized sprint {scaled} W vs stock {stock} W"
    );

    let ramp_profile = |session: &mut Session| -> Vec<crate::play::WorkoutBar> {
        session.select_workout(Some("ramp-test"));
        session.play().workout_profile
    };
    let mut no_peaks = Session::new(quiet());
    let stock_ramp = ramp_profile(&mut no_peaks);
    let mut with_peaks = Session::new(quiet());
    with_peaks.set_settings_path(dir.0.join("settings.toml"));
    let peak_ramp = ramp_profile(&mut with_peaks);
    assert_eq!(stock_ramp, peak_ramp, "ramp profile should stay canonical");
}

#[test]
fn finishing_the_next_plan_workout_marks_that_session_complete() {
    let mut session = Session::new(quiet());
    session.select_training_plan(Some("sprint-punch"));
    session.select_workout(Some("easy-spin"));
    let mut finished = false;
    for _ in 0..12 {
        session.skip_workout_step();
        finished = session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::WorkoutFinished { .. }));
        if finished {
            break;
        }
    }
    assert!(finished, "easy spin should finish");
    assert!(
        session
            .coach_snapshot()
            .completed_plan_sessions
            .contains(&0),
        "first sprint-punch session should be marked done"
    );
}
