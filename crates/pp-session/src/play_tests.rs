use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use pp_course::{Course, CourseMeta};
use pp_routegen::TerrainPreset;

use super::*;
use crate::{CourseChoice, PowerupKind, RideEvent, Session, Settings};

struct Temp(PathBuf);

impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "pp-play-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .expect("clock")
                .as_nanos()
        ));
        fs::create_dir_all(&path).expect("temp");
        Self(path)
    }

    fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn quiet() -> Settings {
    Settings {
        dashboard_enabled: false,
        ..Settings::default()
    }
}

fn track_sim(session: &mut Session) {
    session.set_track_simulated(true);
}

fn flat(seed: u64) -> CourseChoice {
    CourseChoice::generated_v1(TerrainPreset::Flat, 2, seed)
}

fn mountain(seed: u64) -> CourseChoice {
    CourseChoice::generated_v1(TerrainPreset::Mountain, 5, seed)
}

#[test]
fn mid_ride_segment_record_persists_after_async_flush() {
    let dir = Temp::new();
    let (time_s, record) = {
        let mut session = Session::new(quiet());
        session.set_rides_dir(Some(dir.path().to_path_buf()));
        track_sim(&mut session);
        session.set_sim_power(1_200);
        let (time_s, _, record, _) =
            finish_record_with_capture(&mut session, "Col du Pingouin", 3_600.0);
        (time_s, record)
    };
    assert!(record, "climb should store a segment record");
    let path = dir.path().join("records.toml");
    assert!(path.is_file(), "records.toml missing after drop flush");
    let length_m = Course::penguin_pass().length_m();
    let efforts = Records::load(&path).efforts("route:penguin_pass", length_m);
    assert!(
        efforts
            .iter()
            .any(|effort| (effort.time_s - time_s).abs() < 0.05),
        "expected climb time {time_s} in {efforts:?}"
    );
}

#[test]
fn records_key_keeps_a_reversed_course_separate() {
    let pass = CourseChoice::json_route("penguin_pass");
    let course = Course::penguin_pass();
    let meta = course.meta();
    assert_eq!(records_key(&pass, meta, false), "route:penguin_pass");
    assert_eq!(records_key(&pass, meta, true), "route:penguin_pass:rev");
    let desert = CourseChoice::generated_v1(TerrainPreset::Desert, 20, 7);
    let generated = CourseMeta::default();
    assert_eq!(records_key(&desert, &generated, false), "desert-20-7");
    assert_eq!(records_key(&desert, &generated, true), "desert-20-7:rev");
}

#[test]
fn epoch_is_the_civil_origin() {
    assert_eq!(civil_ymd(0), (1970, 1, 1));
    let _ = local_date(0);
}

#[test]
fn climb_and_sprint_finishes_alternate_capture_and_a_lap_does_not() {
    let dir = Temp::new();
    let mut session = Session::new(quiet());
    session.set_rides_dir(Some(dir.path().join("rides")));
    session.set_sim_power(1_200);
    let mut climb_capture = None;
    let mut sprint_capture = None;
    let mut lap_capture = None;
    let mut elapsed = 0.0;
    while elapsed < 4_500.0 {
        session.tick(0.5);
        elapsed += 0.5;
        for event in session.drain_events() {
            if let RideEvent::SegmentFinished { name, capture, .. } = event {
                match name.as_str() {
                    "Col du Pingouin" if climb_capture.is_none() => {
                        climb_capture = Some(capture);
                    }
                    "Village Creek Sprint" if sprint_capture.is_none() => {
                        sprint_capture = Some(capture);
                    }
                    "Lap" if lap_capture.is_none() => lap_capture = Some(capture),
                    _ => {}
                }
            }
        }
        if climb_capture.is_some() && sprint_capture.is_some() && lap_capture.is_some() {
            break;
        }
    }
    assert_eq!(
        sprint_capture,
        Some(true),
        "valley sprint at the line asks for a shot on the first pass"
    );
    assert!(
        climb_capture.is_some(),
        "main climb should finish on a full lap"
    );
    assert_eq!(lap_capture, Some(false), "lap finish never captures");
    let capture_count = [sprint_capture, climb_capture, lap_capture]
        .into_iter()
        .flatten()
        .filter(|captured| *captured)
        .count();
    assert!(
        capture_count >= 1,
        "at least one segment finish requests a capture"
    );
}

#[test]
fn the_penguin_pass_climb_starts_near_1519_m_and_a_faster_ride_keeps_the_record() {
    let dir = Temp::new();
    let mut slow = Session::new(quiet());
    slow.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut slow);
    slow.set_sim_power(500);
    let entered = ride_for_event(
        &mut slow,
        1_200.0,
        |event| matches!(event, RideEvent::SegmentEntered { name } if name == "Col du Pingouin"),
    );
    assert!(
        (3_900.0..4_050.0).contains(&entered),
        "climb entry at {entered}"
    );

    let slow_time = finish_named(&mut slow, "Col du Pingouin", 3_600.0);
    slow.end_ride();

    let mut fast = Session::new(quiet());
    fast.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut fast);
    fast.set_sim_power(1_200);
    let (fast_time, previous, record) = finish_record(&mut fast, "Col du Pingouin", 3_600.0);
    assert!(record, "faster ride should set the record");
    let previous = previous.expect("the slow ride stored a best");
    assert!(
        (previous - slow_time).abs() < 0.05,
        "stored {previous}, slow {slow_time}"
    );
    assert!(fast_time < previous, "{fast_time} vs {previous}");
    fast.end_ride();

    let mut again = Session::new(quiet());
    again.set_rides_dir(Some(dir.path().to_path_buf()));
    let best = again
        .play()
        .segments
        .into_iter()
        .find(|segment| segment.name == "Col du Pingouin")
        .and_then(|segment| segment.best_s);
    let best = best.expect("record persisted");
    assert!((best - fast_time).abs() < 0.05, "{best} vs {fast_time}");
}

#[test]
fn the_second_ride_shows_a_ghost_ahead_when_the_rider_is_faster() {
    let dir = Temp::new();
    let mut first = Session::new(quiet());
    first.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut first);
    first.set_course(flat(4)).expect("flat");
    first.set_sim_power(180);
    complete_lap(&mut first, 0.25, 500.0);
    assert!(first.play().ghost.is_none(), "no ghost on the first ride");
    first.end_ride();

    let mut second = Session::new(quiet());
    second.set_rides_dir(Some(dir.path().to_path_buf()));
    second.set_course(flat(4)).expect("flat");
    second.set_sim_power(800);
    let mut saw = None;
    let mut elapsed = 0.0;
    while elapsed < 40.0 {
        second.tick(0.25);
        elapsed += 0.25;
        if let Some(ghost) = second.play().ghost {
            let ahead = ghost.gap_m > 1.0;
            saw = Some(ghost);
            if ahead {
                break;
            }
        }
    }
    let ghost = saw.expect("ghost on the second ride");
    assert!(
        ghost.gap_m > 0.0 && ghost.gap_s > 0.0,
        "rider ahead should be positive: {ghost:?}"
    );
    assert!(ghost.total_distance_m > 0.0);
}

#[test]
fn fish_collect_in_their_slot_and_return_next_lap() {
    let mut session = Session::new(quiet());
    session.set_course(flat(2)).expect("flat");
    session.set_sim_power(700);
    let length = session.course_facts().length_m;
    let fish = nearest_fish(&session).expect("a fish ahead");
    let wrong = if fish.slot == 0 { 7.0 } else { 0.0 };
    let events = cross_fish(&mut session, wrong, fish.total_distance_m);
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::FishMissed)),
        "wrong slot should miss: {events:?}"
    );
    assert!(
        !events
            .iter()
            .any(|event| matches!(event, RideEvent::FishCollected { .. })),
        "wrong slot collected: {events:?}"
    );

    let mut returned = None;
    let mut guard = 0.0;
    while guard < 600.0 {
        session.tick(0.2);
        guard += 0.2;
        if let Some(next) = session
            .play()
            .fish_ahead
            .into_iter()
            .find(|ahead| ahead.index == fish.index && ahead.total_distance_m > length)
        {
            returned = Some(next);
            break;
        }
    }
    let next = returned.expect("the fish comes back on the next lap");
    let count_before = session.play().fish_count;
    let events = cross_fish(&mut session, f32::from(next.slot), next.total_distance_m);
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::FishCollected { .. })),
        "matching slot should collect: {events:?}"
    );
    assert!(session.play().fish_count > count_before);
}

#[test]
fn ten_fish_in_a_row_awards_a_powerup() {
    let mut session = Session::new(quiet());
    session.set_course(flat(6)).expect("flat");
    session.set_sim_power(650);
    let mut awarded_at = None;
    let mut elapsed = 0.0;
    while elapsed < 400.0 {
        if let Some(fish) = nearest_fish(&session) {
            let away = fish.total_distance_m - session.telemetry().distance_m;
            if away < 30.0 {
                session.set_lane_position(f32::from(fish.slot));
            }
        }
        if session.play().powerup_held.is_some() && awarded_at.is_none() {
            session.activate_powerup();
        }
        session.tick(0.1);
        elapsed += 0.1;
        for event in session.drain_events() {
            if let RideEvent::FishCollected { combo, .. } = event
                && combo > 0
                && combo % 10 == 0
            {
                awarded_at = Some(combo);
            }
            if matches!(event, RideEvent::PowerupAwarded { .. }) && awarded_at.is_some() {
                return;
            }
        }
        if awarded_at.is_some() && session.play().powerup_held.is_some() {
            return;
        }
    }
    panic!("no powerup at a combo of ten, last combo {awarded_at:?}");
}

#[test]
fn an_active_feather_is_faster_on_the_climb_and_identical_before_it() {
    let seed = (1..24)
        .find(|seed| holds_feather(*seed))
        .expect("a feather seed");
    let mut plain = open_mountain(seed);
    let mut feather = open_mountain(seed);
    assert!(ride_to_feather(&mut plain, 400.0));
    assert!(ride_to_feather(&mut feather, 400.0));
    let before_plain = plain.telemetry().distance_m;
    let before_feather = feather.telemetry().distance_m;
    assert!(
        (before_plain - before_feather).abs() < 1.0e-3,
        "{before_plain} vs {before_feather}"
    );
    assert_eq!(feather.play().powerup_held, Some(PowerupKind::Feather));
    feather.activate_powerup();
    assert_eq!(
        feather.play().powerup_active.map(|active| active.kind),
        Some(PowerupKind::Feather)
    );

    let mut climbed = false;
    for _ in 0..80 {
        plain.tick(0.25);
        feather.tick(0.25);
        if feather.telemetry().grade_pct >= 4.0 {
            climbed = true;
        }
    }
    assert!(climbed, "the comparison never reached the climb");
    assert!(
        feather.telemetry().distance_m > plain.telemetry().distance_m + 0.5,
        "feather {} plain {}",
        feather.telemetry().distance_m,
        plain.telemetry().distance_m
    );
    assert_eq!(feather.readout().power_w, plain.readout().power_w);
}

#[test]
fn arcade_off_hides_fish_and_ghost_off_hides_the_ghost_but_still_records() {
    let mut settings = quiet();
    settings.arcade = false;
    let mut session = Session::new(settings);
    session.set_course(flat(3)).expect("flat");
    session.set_sim_power(600);
    let mut saw_segment = false;
    let mut elapsed = 0.0;
    while elapsed < 90.0 {
        session.tick(0.25);
        elapsed += 0.25;
        let view = session.play();
        assert!(view.fish_ahead.is_empty());
        assert_eq!(view.fish_count, 0);
        assert_eq!(view.combo, 0);
        assert!(view.powerup_held.is_none());
        assert!(view.powerup_active.is_none());
        for event in session.drain_events() {
            assert!(
                !matches!(
                    event,
                    RideEvent::FishCollected { .. }
                        | RideEvent::FishMissed
                        | RideEvent::PowerupAwarded { .. }
                        | RideEvent::PowerupActivated { .. }
                        | RideEvent::PowerupExpired { .. }
                ),
                "{event:?}"
            );
            if matches!(event, RideEvent::SegmentEntered { .. }) {
                saw_segment = true;
            }
        }
    }
    assert!(saw_segment, "segments still run with arcade off");

    let dir = Temp::new();
    let mut recorded = Session::new(quiet());
    recorded.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut recorded);
    recorded.set_course(flat(8)).expect("flat");
    recorded.set_sim_power(160);
    complete_lap(&mut recorded, 0.25, 500.0);
    recorded.end_ride();
    let before = fs::read_to_string(dir.path().join("records.toml")).expect("records");

    let mut hidden = quiet();
    hidden.ghost = false;
    let mut second = Session::new(hidden);
    second.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut second);
    second.set_course(flat(8)).expect("flat");
    second.set_sim_power(800);
    let mut elapsed = 0.0;
    while elapsed < 20.0 {
        second.tick(0.25);
        elapsed += 0.25;
        assert!(second.play().ghost.is_none());
    }
    complete_lap(&mut second, 0.25, 400.0);
    second.end_ride();
    let after = fs::read_to_string(dir.path().join("records.toml")).expect("records");
    assert_ne!(before, after, "a hidden ghost is still recorded");
}

#[test]
fn a_badge_is_earned_once_and_nothing_is_written_without_a_path() {
    let dir = Temp::new();
    let mut session = Session::new(quiet());
    session.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut session);
    session.set_sim_power(200);
    for _ in 0..70 {
        session.tick(1.0);
    }
    session.end_ride();
    let earned: Vec<_> = session
        .drain_events()
        .into_iter()
        .filter_map(|event| match event {
            RideEvent::BadgeEarned { name, kit } => Some((name, kit)),
            _ => None,
        })
        .collect();
    assert!(
        earned.iter().any(|(name, _)| name == "First splash"),
        "{earned:?}"
    );
    assert!(dir.path().join("arcade.toml").is_file());
    assert_eq!(session.profile().rides, 1);

    let mut again = Session::new(quiet());
    again.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut again);
    again.set_sim_power(200);
    for _ in 0..70 {
        again.tick(1.0);
    }
    again.end_ride();
    let repeat = again.drain_events().into_iter().any(
        |event| matches!(event, RideEvent::BadgeEarned { name, .. } if name == "First splash"),
    );
    assert!(!repeat, "the same badge fired twice");
    assert_eq!(again.profile().rides, 2);

    let mut loose = Session::new(quiet());
    loose.set_sim_power(200);
    for _ in 0..5 {
        loose.tick(1.0);
    }
    loose.end_ride();
    assert!(!Path::new("records.toml").exists());
    assert!(!Path::new("arcade.toml").exists());
    assert!(!dir.path().join("not-used").exists());
}

#[test]
fn virtual_short_ride_summary_omits_suggested_ftp() {
    let mut session = Session::new(quiet());
    session.set_course(flat(1)).expect("flat");
    session.set_sim_power(400);
    for _ in 0..90 {
        session.tick(1.0);
    }
    session.end_ride();
    assert!(
        session.summary().suggested_ftp_w.is_none(),
        "virtual rides must not offer FTP from unsaved efforts"
    );
}

#[test]
fn untracked_simulated_ride_does_not_persist_progress() {
    let dir = Temp::new();
    let mut session = Session::new(quiet());
    session.set_rides_dir(Some(dir.path().to_path_buf()));
    session.set_sim_power(1_200);
    let (_, _, record, _) = finish_record_with_capture(&mut session, "Col du Pingouin", 3_600.0);
    assert!(!record, "untracked climb should not store a record");
    for _ in 0..70 {
        session.tick(1.0);
    }
    session.end_ride();
    assert!(!dir.path().join("records.toml").exists());
    assert!(!dir.path().join("arcade.toml").exists());
    assert!(!dir.path().join("coach.toml").exists());
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RideSaved { .. }))
    );
    assert!(fit_files_in(dir.path()).is_empty());

    let mut tracked = Session::new(quiet());
    tracked.set_rides_dir(Some(dir.path().to_path_buf()));
    track_sim(&mut tracked);
    tracked.set_sim_power(1_200);
    let (_, _, record, _) = finish_record_with_capture(&mut tracked, "Col du Pingouin", 3_600.0);
    assert!(record, "tracked climb should store");
    for _ in 0..70 {
        tracked.tick(1.0);
    }
    tracked.end_ride();
    assert!(dir.path().join("records.toml").is_file());
}

fn fit_files_in(dir: &Path) -> Vec<PathBuf> {
    std::fs::read_dir(dir)
        .into_iter()
        .flatten()
        .filter_map(Result::ok)
        .filter(|entry| entry.path().extension().is_some_and(|ext| ext == "fit"))
        .map(|entry| entry.path())
        .collect()
}

#[test]
fn corrupt_record_files_do_not_stop_the_ride() {
    let dir = Temp::new();
    fs::write(dir.path().join("records.toml"), b"records = [[[").expect("write");
    fs::write(dir.path().join("arcade.toml"), b"profile = [").expect("write");
    let mut session = Session::new(quiet());
    session.set_rides_dir(Some(dir.path().to_path_buf()));
    session.set_sim_power(250);
    let frame = session.tick(0.5);
    assert!(frame.elapsed_s > 0.0);
    assert!(!session.play().segments.is_empty());
    session.end_ride();
    assert!(session.ride_ended());
}

#[test]
fn the_summary_lists_fish_combo_and_segment_results() {
    let mut session = Session::new(quiet());
    session.set_course(flat(9)).expect("flat");
    session.set_sim_power(700);
    let fish = nearest_fish(&session).expect("fish");
    let _ = cross_fish(&mut session, f32::from(fish.slot), fish.total_distance_m);
    let summary = session.summary();
    assert!(summary.fish >= 1, "fish {}", summary.fish);
    assert!(summary.best_combo >= 1);
}

fn holds_feather(seed: u64) -> bool {
    let mut session = open_mountain(seed);
    ride_to_feather(&mut session, 250.0)
}

fn open_mountain(seed: u64) -> Session {
    let mut session = Session::new(quiet());
    session.set_course(mountain(seed)).expect("mountain");
    session.set_sim_power(600);
    session
}

fn ride_to_feather(session: &mut Session, max_s: f64) -> bool {
    let mut elapsed = 0.0;
    while elapsed < max_s {
        steer_on_climb(session);
        session.tick(0.15);
        elapsed += 0.15;
        match session.play().powerup_held {
            Some(PowerupKind::Feather) => return true,
            Some(_) => return false,
            None => {}
        }
    }
    false
}

fn steer_on_climb(session: &mut Session) {
    let grade = session.telemetry().grade_pct;
    if grade >= 4.0
        && let Some(fish) = nearest_fish(session)
    {
        let away = fish.total_distance_m - session.telemetry().distance_m;
        if away < 25.0 {
            session.set_lane_position(f32::from(fish.slot));
            return;
        }
    }
    session.set_lane_position(0.0);
}

fn nearest_fish(session: &Session) -> Option<FishView> {
    session.play().fish_ahead.into_iter().next()
}

fn cross_fish(session: &mut Session, slot: f32, target_m: f64) -> Vec<RideEvent> {
    let mut events = Vec::new();
    let mut guard = 0.0;
    while session.telemetry().distance_m + 3.0 < target_m && guard < 300.0 {
        session.tick(0.15);
        guard += 0.15;
        events.extend(session.drain_events());
    }
    events.clear();
    session.set_lane_position(slot);
    while session.telemetry().distance_m < target_m + 2.0 && guard < 320.0 {
        session.set_lane_position(slot);
        session.tick(0.1);
        guard += 0.1;
        events.extend(session.drain_events());
    }
    events
}

fn ride_for_event(session: &mut Session, max_s: f64, pred: impl Fn(&RideEvent) -> bool) -> f64 {
    let mut elapsed = 0.0;
    while elapsed < max_s {
        session.tick(0.2);
        elapsed += 0.2;
        if session.drain_events().iter().any(&pred) {
            return session.telemetry().distance_m;
        }
    }
    panic!("event not seen by {:.0} m", session.telemetry().distance_m);
}

fn finish_named(session: &mut Session, name: &str, max_s: f64) -> f64 {
    let (time_s, _, _) = finish_record(session, name, max_s);
    time_s
}

fn finish_record(session: &mut Session, name: &str, max_s: f64) -> (f64, Option<f64>, bool) {
    let (time_s, previous_best_s, record, _) = finish_record_with_capture(session, name, max_s);
    (time_s, previous_best_s, record)
}

fn finish_record_with_capture(
    session: &mut Session,
    name: &str,
    max_s: f64,
) -> (f64, Option<f64>, bool, bool) {
    let mut elapsed = 0.0;
    while elapsed < max_s {
        session.tick(0.5);
        elapsed += 0.5;
        for event in session.drain_events() {
            if let RideEvent::SegmentFinished {
                name: finished,
                time_s,
                previous_best_s,
                record,
                capture,
            } = event
                && finished == name
            {
                return (time_s, previous_best_s, record, capture);
            }
        }
    }
    panic!(
        "{name} not finished by {:.0} m",
        session.telemetry().distance_m
    );
}

fn complete_lap(session: &mut Session, dt: f64, max_s: f64) {
    let length = session.course_facts().length_m;
    let mut elapsed = 0.0;
    while session.telemetry().distance_m < length && elapsed < max_s {
        session.tick(dt);
        elapsed += dt;
        let _ = session.drain_events();
    }
    assert!(
        session.telemetry().distance_m >= length,
        "stopped at {}",
        session.telemetry().distance_m
    );
}
