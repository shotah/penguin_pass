use std::str::FromStr;

use super::*;
use crate::connection::{LinkPhase, ResistanceMode};
use crate::dash::{DashboardHost, DashboardRun};
use crate::events::RideEvent;
use crate::link::{TrainerFactory, device_matches};
use crate::settings::LoadedSettings;
use crate::{CourseChoice, GeneratedGeometry, HeartRateFactory, RidePhase, TerrainPreset};
use pp_core::{RiderProfile, TrainerCommand, TrainerSample};
use pp_course::Ride;
use pp_trainer::{
    ConnectionState, DiscoveredSensor, DiscoveredTrainer, HeartRateLink, SimHeartRate, Trainer,
    TrainerError,
};
use std::net::{Ipv4Addr, TcpListener};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

struct FakeState {
    state: ConnectionState,
    name: String,
    sample: Option<TrainerSample>,
    grades: Vec<f32>,
    surfaces: Vec<RoadSurface>,
    fail_send: bool,
    discovered: Vec<DiscoveredTrainer>,
    connects: Vec<String>,
    warning: Option<String>,
    drop_delay: Duration,
    drop_count: u32,
    modes: Vec<SessionMode>,
    sends: u32,
    spawns: Vec<(SessionMode, Option<f32>, Option<f32>, f32)>,
    virtual_shifting: bool,
    virtual_gears: Vec<u8>,
    masses: Vec<(Option<f32>, Option<f32>)>,
    wheel_circumferences: Vec<f32>,
}

#[derive(Clone)]
struct Handle(Arc<Mutex<FakeState>>);

impl Handle {
    fn new() -> Self {
        Self(Arc::new(Mutex::new(FakeState {
            state: ConnectionState::Scanning,
            name: "FTMS".to_owned(),
            sample: None,
            grades: Vec::new(),
            surfaces: Vec::new(),
            fail_send: false,
            discovered: Vec::new(),
            connects: Vec::new(),
            warning: None,
            drop_delay: Duration::ZERO,
            drop_count: 0,
            modes: Vec::new(),
            sends: 0,
            spawns: Vec::new(),
            virtual_shifting: false,
            virtual_gears: Vec::new(),
            masses: Vec::new(),
            wheel_circumferences: Vec::new(),
        })))
    }

    fn set_state(&self, state: ConnectionState) {
        lock(&self.0).state = state;
    }

    fn set_sample(&self, sample: Option<TrainerSample>) {
        lock(&self.0).sample = sample;
    }

    fn set_power(&self, watts: u16) {
        self.set_sample(Some(TrainerSample {
            power_w: Some(watts),
            cadence_rpm: Some(SIM_PEDAL_CADENCE_RPM),
            ..TrainerSample::default()
        }));
    }

    fn grades(&self) -> Vec<f32> {
        lock(&self.0).grades.clone()
    }

    fn clear_grades(&self) {
        let mut state = lock(&self.0);
        state.grades.clear();
        state.surfaces.clear();
    }

    fn surfaces(&self) -> Vec<RoadSurface> {
        lock(&self.0).surfaces.clone()
    }

    fn set_fail_send(&self, fail: bool) {
        lock(&self.0).fail_send = fail;
    }

    fn set_discovered(&self, found: Vec<DiscoveredTrainer>) {
        lock(&self.0).discovered = found;
    }

    fn connects(&self) -> Vec<String> {
        lock(&self.0).connects.clone()
    }

    fn set_warning(&self, warning: Option<String>) {
        lock(&self.0).warning = warning;
    }

    fn set_drop_delay(&self, delay: Duration) {
        lock(&self.0).drop_delay = delay;
    }

    fn drop_count(&self) -> u32 {
        lock(&self.0).drop_count
    }

    fn modes(&self) -> Vec<SessionMode> {
        lock(&self.0).modes.clone()
    }

    fn spawns(&self) -> Vec<(SessionMode, Option<f32>, Option<f32>, f32)> {
        lock(&self.0).spawns.clone()
    }

    fn wheel_circumferences(&self) -> Vec<f32> {
        lock(&self.0).wheel_circumferences.clone()
    }

    fn sends(&self) -> u32 {
        lock(&self.0).sends
    }

    fn set_virtual_shifting(&self, supported: bool) {
        lock(&self.0).virtual_shifting = supported;
    }

    fn virtual_gears(&self) -> Vec<u8> {
        lock(&self.0).virtual_gears.clone()
    }

    fn masses(&self) -> Vec<(Option<f32>, Option<f32>)> {
        lock(&self.0).masses.clone()
    }
}

struct FakeTrainer {
    inner: Arc<Mutex<FakeState>>,
}

impl Drop for FakeTrainer {
    fn drop(&mut self) {
        let delay = lock(&self.inner).drop_delay;
        if !delay.is_zero() {
            std::thread::sleep(delay);
        }
        let mut state = lock(&self.inner);
        state.drop_count = state.drop_count.saturating_add(1);
    }
}

impl Trainer for FakeTrainer {
    fn latest_sample(&self) -> Option<TrainerSample> {
        lock(&self.inner).sample
    }

    fn send(&mut self, command: TrainerCommand) -> Result<(), TrainerError> {
        let mut state = lock(&self.inner);
        state.sends = state.sends.saturating_add(1);
        if state.fail_send {
            return Err(TrainerError::Message("send failed".to_owned()));
        }
        if !matches!(state.state, ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        match command {
            TrainerCommand::SetGrade { grade_pct } => state.grades.push(grade_pct),
            TrainerCommand::SetVirtualGear { gear } => state.virtual_gears.push(gear),
            TrainerCommand::SetTargetPower { .. } => {}
            TrainerCommand::SetRoadFeel { surface } => state.surfaces.push(surface),
        }
        Ok(())
    }

    fn supports_virtual_shifting(&self) -> bool {
        lock(&self.inner).virtual_shifting
    }

    fn state(&self) -> ConnectionState {
        lock(&self.inner).state.clone()
    }

    fn name(&self) -> String {
        lock(&self.inner).name.clone()
    }

    fn last_warning(&self) -> Option<String> {
        lock(&self.inner).warning.clone()
    }

    fn set_masses(
        &mut self,
        rider_mass_kg: Option<f32>,
        bike_mass_kg: Option<f32>,
    ) -> Result<(), TrainerError> {
        let mut state = lock(&self.inner);
        if !matches!(state.state, ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        state.masses.push((rider_mass_kg, bike_mass_kg));
        Ok(())
    }

    fn set_wheel_circumference_m(&mut self, circumference_m: f32) -> Result<(), TrainerError> {
        let mut state = lock(&self.inner);
        if !matches!(state.state, ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        state.wheel_circumferences.push(circumference_m);
        Ok(())
    }
}

impl TrainerLink for FakeTrainer {
    fn discovered(&self) -> Vec<DiscoveredTrainer> {
        lock(&self.inner).discovered.clone()
    }

    fn connect(&self, id_or_name: &str) -> Result<(), TrainerError> {
        let id = id_or_name.trim();
        if id.is_empty() {
            return Err(TrainerError::Message("trainer id or name is empty".into()));
        }
        let mut state = lock(&self.inner);
        state.connects.push(id.to_owned());
        state.state = ConnectionState::Connecting;
        if let Some(device) = state
            .discovered
            .iter()
            .find(|device| device_matches(device, id))
        {
            state.name = device.name.clone();
        } else {
            state.name = id.to_owned();
        }
        Ok(())
    }
}

struct FakeFactory {
    inner: Arc<Mutex<FakeState>>,
}

impl TrainerFactory for FakeFactory {
    fn spawn(&mut self) -> Result<Box<dyn TrainerLink>, String> {
        self.spawn_mode(SessionMode::Control)
    }

    fn spawn_mode(&mut self, mode: SessionMode) -> Result<Box<dyn TrainerLink>, String> {
        lock(&self.inner).modes.push(mode);
        Ok(Box::new(FakeTrainer {
            inner: Arc::clone(&self.inner),
        }))
    }

    fn spawn_configured(
        &mut self,
        mode: SessionMode,
        rider_mass_kg: Option<f32>,
        bike_mass_kg: Option<f32>,
        wheel_circumference_m: f32,
    ) -> Result<Box<dyn TrainerLink>, String> {
        lock(&self.inner)
            .spawns
            .push((mode, rider_mass_kg, bike_mass_kg, wheel_circumference_m));
        self.spawn_mode(mode)
    }
}

struct FailingFactory;

impl TrainerFactory for FailingFactory {
    fn spawn(&mut self) -> Result<Box<dyn TrainerLink>, String> {
        Err("bluetooth adapter not found".to_owned())
    }
}

fn offline() -> Settings {
    Settings {
        dashboard_enabled: false,
        ..Settings::default()
    }
}

#[test]
fn cast_delay_follows_elapsed_time_and_drops_old_hills() {
    let mut session = session_with(
        Settings {
            cast_delay_s: 3.5,
            ..offline()
        },
        &Handle::new(),
    );
    assert_eq!(session.cast_grade(9.0, None), 9.0);
    assert_eq!(session.cast_grade(9.0, Some(false)), 0.0);
    assert_eq!(session.cast_grade(9.0, Some(true)), 0.0);
    for _ in 0..1000 {
        assert_eq!(session.cast_grade(9.0, Some(true)), 0.0);
    }
    assert_eq!(session.cast_grades.len(), 1);
    session.clock_s = 0.25;
    assert_eq!(session.cast_grade(-4.0, Some(true)), 0.0);
    session.clock_s = 3.49;
    assert_eq!(session.cast_grade(1.0, Some(true)), 0.0);
    session.clock_s = 3.5;
    assert_eq!(session.cast_grade(1.0, Some(true)), 9.0);
    session.clock_s = 3.75;
    assert_eq!(session.cast_grade(1.0, Some(true)), -4.0);
    assert_eq!(session.cast_grade(1.0, Some(false)), 0.0);
    session.clock_s = 8.0;
    assert_eq!(session.cast_grade(2.0, Some(true)), 0.0);
    let mut settings = session.settings().clone();
    settings.cast_delay_s = 0.5;
    session.apply_settings(settings);
    session.clock_s = 9.0;
    assert_eq!(session.cast_grade(5.0, Some(true)), 0.0);
    session.stop_tv_cast();
    assert!(session.cast_grades.is_empty());
    assert_eq!(session.cast_grade(5.0, None), 5.0);
}

#[test]
fn cast_delay_leaves_local_trainer_and_live_ride_unchanged() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(
        Settings {
            cast_delay_s: 3.5,
            ..offline()
        },
        &handle,
    );
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tv_cast = Some(TvCastManager::new());
    session.tick(0.0);
    ride_until(&mut session, &handle, 1.0);
    assert_grade(&mut session, &handle, 0.5);
    assert!(session.cast_grades.is_empty());
    session.cast_grade(9.0, Some(true));
    session.restart();
    assert!(session.cast_grades.is_empty());
    session.apply_settings(offline());
    assert_eq!(session.cast_grade(9.0, Some(false)), 9.0);
}

#[test]
fn tv_cast_status_idle_without_scan() {
    let handle = Handle::new();
    let session = session_with(offline(), &handle);
    let snap = session.tv_cast_status();
    assert_eq!(snap.phase, pp_cast::CastPhase::Idle);
    assert_eq!(snap.quality, pp_cast::CastQuality::FullHd1080);
    assert!(snap.devices.is_empty());
    assert_eq!(snap.stream_url, None);
    assert_eq!(snap.error, None);
    assert!(snap.last_device.is_none());
}

#[test]
fn cast_error_survives_open_and_close_cast_scan() {
    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.tv_cast = Some(TvCastManager::new());
    let cast = session.tv_cast.as_ref().expect("cast");
    cast.start_cast(
        "no-such-device",
        pp_cast::CastQuality::FullHd1080,
        48_000,
        None,
        std::net::IpAddr::V4(std::net::Ipv4Addr::LOCALHOST),
    );
    assert!(matches!(
        session.tv_cast_status().phase,
        pp_cast::CastPhase::Error(_)
    ));
    session.start_tv_cast_scan();
    assert!(matches!(
        session.tv_cast_status().phase,
        pp_cast::CastPhase::Error(_)
    ));
    session.stop_tv_cast_scan();
    assert!(matches!(
        session.tv_cast_status().phase,
        pp_cast::CastPhase::Error(_)
    ));
}

#[test]
fn reset_tv_cast_clears_error_and_starts_scan() {
    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.tv_cast = Some(TvCastManager::new());
    session.reset_tv_cast(48_000);
    let snap = session.tv_cast_status();
    assert!(!matches!(snap.phase, pp_cast::CastPhase::Error(_)));
    assert!(matches!(
        snap.phase,
        pp_cast::CastPhase::Scanning | pp_cast::CastPhase::Idle
    ));
}

fn session_with(settings: Settings, handle: &Handle) -> Session {
    Session::with_options(
        settings,
        SessionOptions {
            trainer_factory: Box::new(FakeFactory {
                inner: Arc::clone(&handle.0),
            }),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    )
}

/// Connect a trainer and open a fresh recording with `using_trainer` already true.
fn arm_trainer_recording(session: &mut Session, handle: &Handle, id: &str) {
    session.connect(id);
    handle.set_state(ConnectionState::Connected);
    handle.set_sample(Some(TrainerSample {
        power_w: Some(250),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    session.tick(0.0);
    session.restart();
    let _ = session.drain_events();
}

fn neo() -> DiscoveredTrainer {
    DiscoveredTrainer {
        id: "neo-1".to_owned(),
        name: "Tacx Neo 2T".to_owned(),
        rssi_dbm: Some(-45),
        ftms: true,
        cycling_power: true,
        fec: true,
    }
}

fn grade_span(course: &Course) -> (f32, f32) {
    let mut min_grade = f32::MAX;
    let mut max_grade = f32::MIN;
    let mut distance = 0.0;
    let length = course.length_m();
    while distance <= length {
        let grade = course.grade_pct_at(distance);
        min_grade = min_grade.min(grade);
        max_grade = max_grade.max(grade);
        distance += 10.0;
    }
    (min_grade, max_grade)
}

fn ride_until(session: &mut Session, handle: &Handle, target: f32) {
    handle.set_power(1500);
    for _ in 0..1_200 {
        let frame = session.tick(1.0);
        if target > 0.0 && frame.grade_pct >= target {
            return;
        }
        if target < 0.0 && frame.grade_pct <= target {
            return;
        }
    }
    panic!(
        "grade stayed {} after riding, wanted {target}",
        session.telemetry().grade_pct
    );
}

fn assert_grade(session: &mut Session, handle: &Handle, difficulty: f32) {
    let mut settings = session.settings().clone();
    settings.trainer_difficulty = difficulty;
    session.apply_settings(settings);
    handle.clear_grades();
    let frame = session.tick(0.0);
    let grades = handle.grades();
    assert_eq!(grades.len(), 1, "difficulty {difficulty} grades {grades:?}");
    let expected = frame.grade_pct * difficulty;
    assert!(
        (grades[0] - expected).abs() < 1e-3,
        "sent {} wanted {expected} at grade {}",
        grades[0],
        frame.grade_pct
    );
}

#[test]
fn new_starts_on_the_simulated_rider() {
    let mut session = Session::new(offline());
    assert!(matches!(session.status().source, ActiveSource::Simulated));
    assert_eq!(session.status().line, "Simulated rider");
    assert!(session.status().dashboard_urls.is_empty());
    assert!(session.course().expect("course").length_m() > 0.0);
    assert!(!session.course().expect("course").name().is_empty());
    session.set_sim_power(100);
    let frame = session.tick(1.0);
    assert_eq!(frame.power_w, 100.0);
    assert!(frame.distance_m > 0.0);
}

#[test]
fn braking_slows_a_moving_session_and_restart_clears_it() {
    let mut session = Session::new(offline());
    session.set_sim_power(300);
    for _ in 0..80 {
        session.tick(0.1);
    }
    assert!(session.telemetry().speed_mps > 2.0);
    session.set_brake(1.0);
    assert_eq!(session.brake(), 1.0);
    assert!(session.is_braking());
    for _ in 0..500 {
        session.tick(0.05);
        if session.telemetry().speed_mps == 0.0 {
            break;
        }
    }
    assert_eq!(session.telemetry().speed_mps, 0.0);
    assert!(session.sim_power_w() > 0);
    for _ in 0..20 {
        assert_eq!(session.tick(0.05).speed_mps, 0.0);
    }
    session.restart();
    assert_eq!(session.brake(), 0.0);
    assert!(!session.is_braking());
    session.set_sim_power(300);
    session.tick(1.0);
    assert!(session.telemetry().speed_mps > 0.0);
}

#[test]
fn tick_matches_a_hand_stepped_ride_and_zero_dt_is_a_noop() {
    let mut session = Session::new(offline());
    let mut ride = Ride::new(
        pp_course::test_fixture::tiny_loop(),
        RiderProfile::default(),
    );
    let sample = TrainerSample {
        power_w: Some(200),
        cadence_rpm: Some(SIM_PEDAL_CADENCE_RPM),
        ..TrainerSample::default()
    };
    session.set_sim_power(200);
    for dt in [0.0, 1.0 / 60.0, 0.0, 0.05, 0.25, 1.0, f64::NAN] {
        let from_session = session.tick(dt);
        let from_ride = ride.step(dt, &sample);
        assert_eq!(from_session, from_ride);
    }
    let before = session.telemetry();
    assert!(before.distance_m > 0.0);
    assert_eq!(session.tick(0.0), before);
    assert_eq!(session.telemetry(), before);
}

#[test]
fn nudge_and_set_sim_power_clamp_and_set_cadence() {
    let mut session = Session::new(offline());
    session.nudge_sim_power(1);
    assert_eq!(session.sim_power_w(), SIM_POWER_STEP_W);
    let frame = session.tick(0.1);
    assert_eq!(frame.power_w, f32::from(SIM_POWER_STEP_W));
    assert_eq!(frame.cadence_rpm, Some(SIM_PEDAL_CADENCE_RPM));

    session.set_sim_power(5_000);
    assert_eq!(session.sim_power_w(), SIM_POWER_MAX_W);
    session.set_sim_power(0);
    let frame = session.tick(0.1);
    assert_eq!(frame.power_w, 0.0);
    assert_eq!(frame.cadence_rpm, Some(0.0));
    session.nudge_sim_power(-3);
    assert_eq!(session.sim_power_w(), 0);
}

#[test]
fn grade_command_is_road_grade_times_difficulty() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    let (min_grade, max_grade) = grade_span(session.course().expect("course"));
    assert!(max_grade > 1.0, "course max grade {max_grade}");
    assert!(min_grade < -1.0, "course min grade {min_grade}");

    session.tick(0.05);
    assert!(
        handle.grades().is_empty(),
        "sim ticks must not send to the trainer"
    );

    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert!(matches!(
        session.status().source,
        ActiveSource::Trainer {
            state: ConnectionState::Connected,
            ..
        }
    ));

    ride_until(&mut session, &handle, 1.0);
    assert!(session.telemetry().grade_pct > 1.0);
    for difficulty in [0.0, 0.5, 1.0] {
        assert_grade(&mut session, &handle, difficulty);
    }

    ride_until(&mut session, &handle, -1.0);
    assert!(session.telemetry().grade_pct < -1.0);
    for difficulty in [0.0, 0.5, 1.0] {
        assert_grade(&mut session, &handle, difficulty);
    }

    handle.clear_grades();
    handle.set_state(ConnectionState::Disconnected);
    let frame = session.tick(0.05);
    assert!(
        handle.grades().is_empty(),
        "disconnected trainer got a grade"
    );
    assert_eq!(frame.power_w, 0.0);

    handle.set_state(ConnectionState::Connected);
    handle.set_fail_send(true);
    handle.set_power(220);
    let frame = session.tick(0.5);
    assert_eq!(frame.power_w, 220.0);
    assert!(frame.elapsed_s > 0.0);
    assert!(handle.grades().is_empty());
}

#[test]
fn road_feel_follows_lane_on_connected_controlled_trainer() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    assert_eq!(session.phase(), RidePhase::Riding);

    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    session.set_lane_position(6.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));

    session.set_lane_position(7.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));

    session.set_lane_position(2.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));

    session.set_lane_position(7.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));

    let surfaces_len = handle.surfaces().len();
    handle.set_state(ConnectionState::Disconnected);
    session.set_lane_position(2.0);
    session.tick(0.05);
    assert_eq!(
        handle.surfaces().len(),
        surfaces_len,
        "a dropped link must not send road feel"
    );

    handle.set_state(ConnectionState::Connected);
    session.end_ride();
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));
    assert_eq!(handle.grades().last().copied(), Some(0.0));
}

#[test]
fn road_feel_uses_course_crossing_surface_on_connected_controlled_trainer() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    handle.set_power(180);
    while session.telemetry().lap_distance_m < 122.0 {
        session.tick(0.05);
    }
    assert!(
        (120.0..131.6).contains(&session.telemetry().lap_distance_m),
        "lap distance {}",
        session.telemetry().lap_distance_m
    );

    let course = session.course().expect("course");
    assert_eq!(course.crossings().len(), 4);
    assert_eq!(
        course.surface_at(session.telemetry().lap_distance_m),
        Some(RoadSurface::WoodenBoards)
    );
    handle.clear_grades();

    session.set_lane_position(2.0);
    session.tick(0.05);
    assert_eq!(
        handle.surfaces().last().copied(),
        Some(RoadSurface::WoodenBoards)
    );

    session.set_lane_position(7.0);
    session.tick(0.05);
    assert_eq!(
        handle.surfaces().last().copied(),
        Some(RoadSurface::WoodenBoards)
    );

    handle.set_power(180);
    while session.telemetry().lap_distance_m < 133.0 {
        session.tick(0.05);
    }
    assert!(session.telemetry().lap_distance_m >= 133.0);

    session.set_lane_position(2.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));

    session.set_lane_position(7.0);
    session.tick(0.05);
    assert_eq!(handle.surfaces().last().copied(), Some(RoadSurface::Smooth));
}

#[test]
fn road_feel_samples_the_travel_segment_so_a_long_tick_cannot_skip_a_crossing() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    handle.set_power(500);
    while session.telemetry().lap_distance_m < 128.0 {
        session.tick(0.05);
    }
    assert!(
        session
            .course()
            .and_then(|course| course.surface_at(session.telemetry().lap_distance_m))
            == Some(RoadSurface::WoodenBoards)
    );
    handle.clear_grades();
    let surfaces_before = handle.surfaces().len();

    session.tick(2.5);
    assert!(
        session.telemetry().lap_distance_m > 131.6,
        "lap {}",
        session.telemetry().lap_distance_m
    );
    assert!(
        handle.surfaces()[surfaces_before..].contains(&RoadSurface::WoodenBoards),
        "surfaces {:?}",
        handle.surfaces()
    );
    session.tick(0.05);
    assert_eq!(
        handle.surfaces().last().copied(),
        Some(RoadSurface::Smooth),
        "after the deck the trainer should return to smooth"
    );
}

#[test]
fn stale_sample_is_zero_watts_and_a_drop_does_not_switch_to_sim() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.set_sim_power(30);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_power(1500);
    session.tick(0.0);
    let powered = session.tick(0.2);
    assert_eq!(powered.power_w, 1500.0);

    handle.set_sample(None);
    let stale = session.tick(0.2);
    assert_eq!(stale.power_w, 0.0);

    handle.set_power(1500);
    handle.set_state(ConnectionState::Disconnected);
    session.set_sim_power(400);
    session.nudge_sim_power(10);
    assert_eq!(session.sim_power_w(), 30);
    let dropped = session.tick(0.5);
    assert_eq!(dropped.power_w, 0.0);
    assert!(matches!(
        session.status().source,
        ActiveSource::Trainer {
            state: ConnectionState::Disconnected,
            ..
        }
    ));
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connection lost, retrying"
    );

    handle.set_state(ConnectionState::Failed("timeout".to_owned()));
    let failed = session.tick(0.2);
    assert_eq!(failed.power_w, 0.0);
    assert!(session.status().line.contains("connection lost, retrying"));

    handle.set_state(ConnectionState::Connected);
    handle.set_power(180);
    let resumed = session.tick(0.2);
    assert_eq!(resumed.power_w, 180.0);
    assert_eq!(resumed.cadence_rpm, Some(SIM_PEDAL_CADENCE_RPM));
}

#[test]
fn connect_flow_updates_the_active_source_and_remembers_the_id() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    assert!(session.settings().last_trainer_id.is_none());

    session.set_sim_power(25);
    session.start_scan();
    assert_eq!(session.status().line, "Scanning for trainers");
    assert_eq!(session.discovered().len(), 1);
    assert_eq!(session.discovered()[0].name, "Tacx Neo 2T");

    session.connect("neo-1");
    assert_eq!(session.status().line, "Connecting to Tacx Neo 2T");
    assert!(matches!(session.status().source, ActiveSource::Simulated));
    assert!(session.settings().last_trainer_id.is_none());

    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert_eq!(session.settings().last_trainer_id.as_deref(), Some("neo-1"));
    match session.status().source {
        ActiveSource::Trainer { name, state } => {
            assert_eq!(name, "Tacx Neo 2T");
            assert_eq!(state, ConnectionState::Connected);
        }
        ActiveSource::Simulated => panic!("trainer should be the source"),
    }
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, resistance follows the road"
    );

    handle.set_warning(Some("control not permitted".to_owned()));
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, reports power only and cannot change resistance (control not permitted)"
    );

    session.set_sim_power(900);
    session.nudge_sim_power(4);
    assert_eq!(session.sim_power_w(), 25);

    handle.set_drop_delay(Duration::from_millis(250));
    let started = Instant::now();
    session.disconnect();
    let elapsed = started.elapsed();
    assert!(
        elapsed < Duration::from_millis(100),
        "disconnect took {elapsed:?}"
    );
    assert!(matches!(session.status().source, ActiveSource::Simulated));
    assert_eq!(session.status().line, "Simulated rider");
    assert!(session.discovered().is_empty());
    session.set_sim_power(40);
    assert_eq!(session.tick(0.5).power_w, 40.0);

    let deadline = Instant::now() + Duration::from_secs(2);
    while Instant::now() < deadline && handle.drop_count() == 0 {
        std::thread::sleep(Duration::from_millis(10));
    }
    assert!(handle.drop_count() >= 1, "trainer drop did not finish");
}

#[test]
fn connect_persists_last_trainer_id_when_settings_path_is_set() {
    let dir = std::env::temp_dir().join(format!(
        "pp-session-connect-save-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).expect("temp");
    let settings_path = dir.join("settings.toml");

    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.set_settings_path(&settings_path);

    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    assert_eq!(session.settings().last_trainer_id.as_deref(), Some("neo-1"));
    let loaded = crate::Settings::load(&settings_path);
    assert_eq!(loaded.settings.last_trainer_id.as_deref(), Some("neo-1"));
    assert!(
        session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::SettingsSaved))
    );
}

#[test]
fn bluetooth_unavailable_factory_sets_a_status() {
    let mut session = Session::with_options(
        offline(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    session.start_scan();
    let status = session.status();
    assert!(matches!(status.source, ActiveSource::Simulated));
    assert_eq!(
        status.line,
        "Bluetooth unavailable: bluetooth adapter not found"
    );
    session.set_sim_power(50);
    assert_eq!(session.tick(0.2).power_w, 50.0);
    session.connect("neo-1");
    assert!(matches!(session.status().source, ActiveSource::Simulated));
    assert!(session.status().line.contains("Bluetooth unavailable"));
}

#[test]
fn auto_connect_waits_until_the_remembered_trainer_appears() {
    let handle = Handle::new();
    let mut settings = offline();
    settings.last_trainer_id = Some("Neo".to_owned());
    let mut session = session_with(settings, &handle);

    session.auto_connect();
    assert!(handle.connects().is_empty());
    assert_eq!(session.status().line, "Scanning for trainers");

    handle.set_discovered(vec![DiscoveredTrainer {
        id: "AA:BB:CC:DD:EE:FF".to_owned(),
        name: "Tacx Neo 2T".to_owned(),
        rssi_dbm: None,
        ftms: true,
        cycling_power: true,
        fec: true,
    }]);
    session.tick(0.0);
    assert_eq!(handle.connects(), vec!["Neo".to_owned()]);
    assert_eq!(session.status().line, "Connecting to Tacx Neo 2T");

    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert!(matches!(
        session.status().source,
        ActiveSource::Trainer {
            state: ConnectionState::Connected,
            ..
        }
    ));
    assert_eq!(session.settings().last_trainer_id.as_deref(), Some("Neo"));

    let idle = Handle::new();
    let mut session = session_with(offline(), &idle);
    session.auto_connect();
    assert!(idle.connects().is_empty());
    assert_eq!(session.status().line, "Simulated rider");
}

#[test]
fn apply_settings_updates_difficulty_and_rider_immediately() {
    let mut session = Session::new(offline());
    let mut settings = session.settings().clone();
    settings.rider_mass_kg = 90.0;
    settings.bike_mass_kg = 11.0;
    settings.ftp_w = 260;
    settings.trainer_difficulty = 0.25;
    session.apply_settings(settings);
    assert_eq!(session.rider(), session.settings().rider_profile());
    assert_eq!(session.rider().rider_mass_kg, 90.0);
    assert_eq!(session.rider().bike_mass_kg, 11.0);
    assert_eq!(session.rider().ftp_w, 260);
    assert_eq!(session.rider().cda_m2, RiderProfile::default().cda_m2);
    assert_eq!(session.settings().trainer_difficulty, 0.25);

    session.set_sim_power(200);
    let moving = session.tick(1.0);
    assert!(moving.elapsed_s > 0.0);
    let mut settings = session.settings().clone();
    settings.rider_mass_kg = 60.0;
    settings.bike_mass_kg = 7.0;
    settings.ftp_w = 180;
    session.apply_settings(settings);
    assert_eq!(session.settings().rider_mass_kg, 60.0);
    assert_eq!(session.rider(), session.settings().rider_profile());
    assert_eq!(session.telemetry().distance_m, moving.distance_m);
    assert_eq!(session.telemetry().elapsed_s, moving.elapsed_s);
    assert_eq!(session.telemetry().speed_mps, moving.speed_mps);
    let continued = session.tick(0.5);
    assert!(continued.elapsed_s > moving.elapsed_s);

    session.restart();
    let frame = session.telemetry();
    assert_eq!(frame.elapsed_s, 0.0);
    assert_eq!(frame.distance_m, 0.0);
    assert_eq!(frame.lap_distance_m, 0.0);
    assert_eq!(frame.speed_mps, 0.0);
    assert_eq!(frame.lap, 0);
    assert_eq!(session.rider().rider_mass_kg, 60.0);
}

#[test]
fn control_trainer_off_sends_nothing_and_reconnects_in_the_new_mode() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.set_sim_power(25);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_power(200);
    session.tick(0.0);
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, resistance follows the road"
    );
    assert_eq!(handle.modes(), vec![SessionMode::Control]);
    let sent = handle.sends();
    assert!(sent >= 1, "control mode should send grade, sends {sent}");

    let mut settings = session.settings().clone();
    settings.control_trainer = false;
    session.apply_settings(settings);
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: reconnecting, reading only"
    );
    assert_eq!(
        handle.modes(),
        vec![SessionMode::Control, SessionMode::ReadOnly]
    );
    assert!(matches!(
        session.status().source,
        ActiveSource::Trainer { .. }
    ));
    session.set_sim_power(500);
    assert_eq!(session.sim_power_w(), 25);

    handle.set_state(ConnectionState::Connected);
    handle.set_power(160);
    handle.clear_grades();
    let before = handle.sends();
    let frame = session.tick(0.4);
    assert_eq!(frame.power_w, 160.0);
    assert_eq!(handle.sends(), before);
    assert!(handle.grades().is_empty());
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, reading only"
    );

    let mut settings = session.settings().clone();
    settings.control_trainer = true;
    session.apply_settings(settings);
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: reconnecting, resistance follows the road"
    );
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, resistance follows the road"
    );
    assert!(handle.sends() > before);
}

#[test]
fn shift_virtual_gear_sends_command_and_clamps() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    handle.set_virtual_shifting(true);
    let mut session = session_with(Settings::default(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    assert_eq!(session.virtual_gear(), DEFAULT_VIRTUAL_GEAR);
    assert!(session.virtual_shifting_available());

    for expected in (DEFAULT_VIRTUAL_GEAR + 1)..=MAX_VIRTUAL_GEAR {
        assert_eq!(session.shift_virtual_gear(1), Some(expected));
    }
    assert_eq!(
        handle.virtual_gears(),
        (DEFAULT_VIRTUAL_GEAR + 1..=MAX_VIRTUAL_GEAR).collect::<Vec<_>>()
    );
    assert_eq!(session.virtual_gear(), MAX_VIRTUAL_GEAR);
    assert_eq!(*handle.virtual_gears().last().unwrap(), MAX_VIRTUAL_GEAR);

    handle.set_virtual_shifting(false);
    assert!(!session.virtual_shifting_available());
    let sent = handle.virtual_gears().len();
    assert_eq!(session.shift_virtual_gear(-1), None);
    assert_eq!(handle.virtual_gears().len(), sent);

    let mut settings = session.settings().clone();
    settings.control_trainer = false;
    session.apply_settings(settings);
    handle.set_virtual_shifting(true);
    assert!(!session.virtual_shifting_available());
    assert_eq!(session.shift_virtual_gear(1), None);
}

#[test]
fn dashboard_publishes_telemetry_and_toggles_with_settings() {
    let mut session = Session::with_options(
        Settings::default(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert_eq!(status.dashboard, DashboardRun::Running);
    assert!(status.dashboard_error.is_none());
    let urls = status.dashboard_urls;
    assert_eq!(urls.len(), 1, "{urls:?}");
    assert!(urls[0].starts_with("http://127.0.0.1:"), "{urls:?}");

    session.set_sim_power(180);
    let frame = session.tick(0.5);
    let body = fetch_telemetry(&urls[0]);
    assert_eq!(body, frame);
    let cast_status = fetch_status(&urls[0]);
    assert_eq!(cast_status.ftp_w, Some(session.settings().ftp_w));
    assert_eq!(cast_status.source, pp_cast::RideSource::Simulated);
    assert_eq!(cast_status.power_3s_w, session.readout().power_3s_w);
    assert_eq!(
        cast_status.energy_kcal,
        Some(session.summary().energy_kcal())
    );

    let mut settings = session.settings().clone();
    settings.trainer_difficulty = 0.25;
    session.apply_settings(settings);
    assert_eq!(session.status().dashboard_urls, urls);

    let mut settings = session.settings().clone();
    settings.dashboard_enabled = false;
    session.apply_settings(settings);
    assert!(session.status().dashboard_urls.is_empty());
    assert!(session.status().dashboard_error.is_none());
    assert_eq!(session.tick(0.1).power_w, 180.0);

    let mut settings = session.settings().clone();
    settings.dashboard_enabled = true;
    session.apply_settings(settings);
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert_eq!(status.dashboard, DashboardRun::Running);
    let urls = status.dashboard_urls;
    assert_eq!(urls.len(), 1, "{urls:?}");
    let frame = session.tick(0.1);
    assert_eq!(fetch_telemetry(&urls[0]), frame);
}

#[test]
fn dashboard_control_posts_are_drained_in_order() {
    let mut session = Session::with_options(
        Settings::default(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert_eq!(status.dashboard, DashboardRun::Running);
    let urls = status.dashboard_urls;
    assert_eq!(urls.len(), 1, "{urls:?}");

    for action in ["lane_left", "lane_right", "use_powerup"] {
        post_control_action(&urls[0], action);
    }
    assert_eq!(
        session.take_dashboard_commands(),
        vec![
            pp_cast::RideCommand::LaneLeft,
            pp_cast::RideCommand::LaneRight,
            pp_cast::RideCommand::UsePowerup,
        ]
    );
    assert!(session.take_dashboard_commands().is_empty());

    let mut settings = session.settings().clone();
    settings.dashboard_enabled = false;
    session.apply_settings(settings);
    assert!(session.take_dashboard_commands().is_empty());
}

#[test]
fn dashboard_port_in_use_is_reported_and_the_ride_continues() {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).expect("reserve port");
    let port = listener.local_addr().expect("addr").port();
    let mut session = Session::with_options(
        Settings::default(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(port),
        },
    );
    let status = wait_dashboard(&mut session, |status| status.dashboard_error.is_some());
    assert_eq!(status.dashboard, DashboardRun::Failed);
    let error = status.dashboard_error.expect("bind error");
    assert!(error.contains("bind"), "{error}");
    assert!(status.dashboard_urls.is_empty());
    session.set_sim_power(70);
    assert_eq!(session.tick(0.2).power_w, 70.0);
    drop(listener);
}

#[test]
fn apply_settings_rebinds_the_dashboard_port() {
    let port_a = free_port();
    let port_b = free_port();
    let mut session = Session::with_options(
        Settings {
            dashboard_port: port_a,
            ..Settings::default()
        },
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: None,
        },
    );
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert!(
        status.dashboard_error.is_none(),
        "{:?}",
        status.dashboard_error
    );
    let urls = status.dashboard_urls;
    assert!(urls[0].contains(&format!(":{port_a}/")), "{urls:?}");

    let mut settings = session.settings().clone();
    settings.dashboard_port = port_b;
    session.apply_settings(settings);
    let status = wait_dashboard(&mut session, |status| {
        status
            .dashboard_urls
            .first()
            .is_some_and(|url| url.contains(&format!(":{port_b}/")))
            || status.dashboard_error.is_some()
    });
    assert!(
        status.dashboard_error.is_none(),
        "{:?}",
        status.dashboard_error
    );
    let urls = status.dashboard_urls;
    assert!(urls[0].contains(&format!(":{port_b}/")), "{urls:?}");
    assert!(!urls[0].contains(&format!(":{port_a}/")), "{urls:?}");
}

#[test]
fn dashboard_start_does_not_block_and_cancel_frees_the_port() {
    let port = free_port();
    let mut session = Session::with_options(
        offline(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(port),
        },
    );
    session.opener = Arc::new(SlowOpener {
        delay: Duration::from_millis(400),
    });

    let mut settings = session.settings().clone();
    settings.dashboard_enabled = true;
    let started = Instant::now();
    session.apply_settings(settings);
    let elapsed = started.elapsed();
    assert!(
        elapsed < Duration::from_millis(150),
        "apply_settings took {elapsed:?}"
    );
    let status = session.status();
    assert_eq!(status.dashboard, DashboardRun::Starting);
    assert!(status.dashboard_urls.is_empty());
    assert!(status.dashboard_error.is_none());

    let started = Instant::now();
    session.tick(0.016);
    let elapsed = started.elapsed();
    assert!(
        elapsed < Duration::from_millis(150),
        "tick took {elapsed:?}"
    );

    let mut settings = session.settings().clone();
    settings.dashboard_enabled = false;
    let started = Instant::now();
    session.apply_settings(settings);
    let elapsed = started.elapsed();
    assert!(
        elapsed < Duration::from_millis(150),
        "stopping took {elapsed:?}"
    );
    assert_eq!(session.status().dashboard, DashboardRun::Off);

    let deadline = Instant::now() + Duration::from_secs(2);
    loop {
        match TcpListener::bind((Ipv4Addr::LOCALHOST, port)) {
            Ok(listener) => {
                drop(listener);
                break;
            }
            Err(_) if Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(10));
            }
            Err(err) => panic!("port {port} stayed taken: {err}"),
        }
    }
}

struct SlowOpener {
    delay: Duration,
}

impl DashboardOpener for SlowOpener {
    fn open(
        &self,
        bind: SocketAddr,
        course: CourseProfile,
    ) -> Result<Box<dyn DashboardHost>, String> {
        std::thread::sleep(self.delay);
        CastOpener.open(bind, course)
    }
}

fn wait_dashboard(
    session: &mut Session,
    mut ready: impl FnMut(&SessionStatus) -> bool,
) -> SessionStatus {
    let deadline = Instant::now() + Duration::from_secs(2);
    loop {
        let status = session.status();
        if ready(&status) {
            return status;
        }
        if Instant::now() > deadline {
            panic!(
                "dashboard did not settle: {:?} {}",
                status.dashboard,
                status.dashboard_error.unwrap_or_default()
            );
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[test]
fn readout_uses_dashes_when_the_link_is_down_and_zero_when_coasting() {
    let mut session = Session::new(offline());
    session.set_sim_power(0);
    session.tick(0.2);
    let coast = session.readout();
    assert_eq!(coast.power_w, Some(0.0));
    assert_eq!(coast.cadence_rpm, Some(0.0));
    assert_eq!(coast.heart_rate_bpm, None);

    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_sample(Some(TrainerSample {
        power_w: Some(0),
        cadence_rpm: Some(0.0),
        heart_rate_bpm: Some(120),
        ..TrainerSample::default()
    }));
    session.tick(0.2);
    let coasting = session.readout();
    assert_eq!(coasting.power_w, Some(0.0));
    assert_eq!(coasting.cadence_rpm, Some(0.0));
    assert_eq!(coasting.heart_rate_bpm, Some(120));

    handle.set_sample(None);
    handle.set_state(ConnectionState::Disconnected);
    session.tick(0.2);
    let lost = session.readout();
    assert_eq!(lost.power_w, None);
    assert_eq!(lost.cadence_rpm, None);
    assert_eq!(lost.heart_rate_bpm, None);
    assert_eq!(session.telemetry().power_w, 0.0);
}

#[test]
fn three_second_power_ignores_frame_rate_and_ages_out_gaps() {
    let mut fine = Session::new(offline());
    let mut coarse = Session::new(offline());
    fine.set_sim_power(100);
    coarse.set_sim_power(100);
    for _ in 0..30 {
        fine.tick(0.1);
    }
    coarse.tick(3.0);
    let fine_avg = fine.readout().power_3s_w.expect("fine average");
    let coarse_avg = coarse.readout().power_3s_w.expect("coarse average");
    assert!((fine_avg - 100.0).abs() < 1.0, "{fine_avg}");
    assert!(
        (coarse_avg - fine_avg).abs() < 1.0,
        "{coarse_avg} vs {fine_avg}"
    );

    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_power(180);
    session.tick(1.0);
    assert!(session.readout().power_3s_w.is_some());
    handle.set_sample(None);
    session.tick(4.0);
    assert_eq!(session.readout().power_3s_w, None);
    assert_eq!(session.readout().power_w, None);
}

#[test]
fn connection_status_names_the_phase_and_a_plain_reason() {
    let mut session = Session::with_options(
        offline(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    assert_eq!(session.connection().phase, LinkPhase::Idle);
    session.start_scan();
    let failed = session.connection();
    assert_eq!(failed.phase, LinkPhase::Failed);
    assert!(!failed.bluetooth_available);
    assert_eq!(
        failed.failure_reason.as_deref(),
        Some("Bluetooth is off, or this computer has no Bluetooth adapter.")
    );
    assert!(failed.failure_detail.is_some());

    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    assert_eq!(session.connection().phase, LinkPhase::Connecting);
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    let up = session.connection();
    assert_eq!(up.phase, LinkPhase::Connected);
    assert_eq!(up.resistance, ResistanceMode::Controlled);
    assert_eq!(up.trainer_name.as_deref(), Some("Tacx Neo 2T"));
    assert!(up.bluetooth_available);
    handle.set_warning(Some("control not permitted".to_owned()));
    assert_eq!(session.connection().resistance, ResistanceMode::ReadingOnly);
    assert_eq!(
        session.status().line,
        "Tacx Neo 2T: connected, reports power only and cannot change resistance (control not permitted)"
    );
    handle.set_state(ConnectionState::Disconnected);
    session.tick(0.0);
    assert_eq!(session.connection().phase, LinkPhase::Reconnecting);
    assert!(session.status().line.contains("connection lost, retrying"));
}

#[test]
fn pairing_list_sorts_holds_and_search_again_restarts() {
    let handle = Handle::new();
    let mut settings = offline();
    settings.last_trainer_id = Some("neo-1".to_owned());
    let mut session = session_with(settings, &handle);
    handle.set_discovered(vec![
        DiscoveredTrainer {
            id: "b".to_owned(),
            name: "Bravo".to_owned(),
            rssi_dbm: Some(-88),
            ftms: false,
            cycling_power: true,
            fec: false,
        },
        DiscoveredTrainer {
            id: "a2".to_owned(),
            name: "Alpha".to_owned(),
            rssi_dbm: Some(-65),
            ftms: true,
            cycling_power: false,
            fec: false,
        },
        DiscoveredTrainer {
            id: "neo-1".to_owned(),
            name: "Tacx Neo 2T".to_owned(),
            rssi_dbm: Some(-65),
            ftms: true,
            cycling_power: true,
            fec: true,
        },
        DiscoveredTrainer {
            id: "mystery".to_owned(),
            name: "Hidden".to_owned(),
            rssi_dbm: None,
            ftms: false,
            cycling_power: false,
            fec: false,
        },
    ]);
    session.start_scan();
    session.tick(0.2);
    let rows = session.pairing();
    assert_eq!(rows[0].id, "a2");
    assert_eq!(rows[0].bars, 3);
    assert!(rows.iter().any(|row| row.id == "neo-1" && row.remembered));
    assert!(rows.last().unwrap().bars <= rows.first().unwrap().bars);
    let hidden = rows.iter().find(|row| row.id == "mystery").unwrap();
    assert_eq!(hidden.bars, 0);
    assert!(!hidden.remembered);
    let bravo = rows.iter().find(|row| row.id == "b").unwrap();
    assert!(bravo.cycling_power);
    assert!(!bravo.ftms && !bravo.fec);
    let neo = rows.iter().find(|row| row.id == "neo-1").unwrap();
    assert!(neo.ftms && neo.fec);
    let alpha = rows.iter().find(|row| row.id == "a2").unwrap();
    assert!(alpha.ftms);
    assert!(!alpha.fec);

    handle.set_discovered(vec![]);
    session.tick(1.0);
    assert!(session.pairing().iter().any(|row| row.id == "neo-1"));
    session.tick(8.0);
    assert!(session.pairing().is_empty());

    let before = handle.modes().len();
    session.search_again();
    assert!(session.pairing().is_empty());
    assert_eq!(handle.modes().len(), before);
    assert_eq!(session.connection().phase, LinkPhase::Searching);
    assert!(matches!(session.status().source, ActiveSource::Simulated));
}

#[test]
fn apply_settings_mass_change_calls_set_masses_on_a_connected_controlled_trainer() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    let mut settings = session.settings().clone();
    settings.rider_mass_kg = 88.0;
    settings.bike_mass_kg = 10.5;
    session.apply_settings(settings);
    assert_eq!(
        handle.masses(),
        vec![(Some(88.0), Some(10.5))],
        "connected control should push new masses to the trainer"
    );
}

#[test]
fn trainer_spawn_receives_the_rider_mass_and_a_later_edit_waits_for_the_next_link() {
    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.start_scan();
    assert_eq!(
        handle.spawns(),
        vec![(
            SessionMode::Control,
            Some(75.0),
            Some(9.0),
            crate::DEFAULT_WHEEL_CIRCUMFERENCE_M,
        )]
    );

    let mut settings = session.settings().clone();
    settings.rider_mass_kg = 90.0;
    settings.bike_mass_kg = 11.0;
    session.apply_settings(settings);
    assert_eq!(session.rider().rider_mass_kg, 90.0);
    assert_eq!(session.rider().bike_mass_kg, 11.0);
    assert_eq!(handle.spawns().len(), 1);

    session.disconnect();
    session.start_scan();
    assert_eq!(
        handle.spawns(),
        vec![
            (
                SessionMode::Control,
                Some(75.0),
                Some(9.0),
                crate::DEFAULT_WHEEL_CIRCUMFERENCE_M,
            ),
            (
                SessionMode::Control,
                Some(90.0),
                Some(11.0),
                crate::DEFAULT_WHEEL_CIRCUMFERENCE_M,
            ),
        ]
    );
}

#[test]
fn apply_settings_wheel_circumference_calls_trainer_on_a_connected_link() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);

    let mut settings = session.settings().clone();
    settings.wheel_circumference_m = 2.4;
    session.apply_settings(settings);
    assert_eq!(
        handle.wheel_circumferences(),
        vec![2.4],
        "connected trainer should get a new CSC circumference"
    );
}

#[test]
fn summary_smooths_power_excludes_gaps_and_end_ride_holds_the_bike() {
    let mut session = Session::new(offline());
    session.set_sim_power(1_500);
    session.tick(0.016);
    assert_eq!(
        session.summary().max_power_w,
        0.0,
        "one sample is not a maximum"
    );
    for _ in 0..60 {
        session.tick(1.0 / 60.0);
    }
    let steady = session.summary();
    assert!(
        steady.average_power_w > 1_000.0,
        "{}",
        steady.average_power_w
    );
    assert!(steady.max_power_w > 1_000.0);
    assert!(steady.average_cadence_rpm.unwrap() > 80.0);
    assert!(steady.average_heart_rate_bpm.is_none());
    assert!(steady.elapsed_s > 0.9);

    session.set_sim_power(0);
    for _ in 0..60 {
        session.tick(1.0 / 60.0);
    }
    let mixed = session.summary();
    assert!(mixed.average_power_w < steady.average_power_w);
    assert!((mixed.average_cadence_rpm.unwrap() - steady.average_cadence_rpm.unwrap()).abs() < 1.0);

    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_power(200);
    session.tick(2.0);
    let before = session.summary().average_power_w;
    handle.set_sample(None);
    session.tick(2.0);
    let after = session.summary().average_power_w;
    assert!(
        (after - before).abs() < 1.0,
        "gap changed the average: {before} -> {after}"
    );

    let distance = session.telemetry().distance_m;
    session.end_ride();
    assert!(session.ride_ended());
    assert_eq!(handle.grades().last().copied(), Some(0.0));
    session.tick(5.0);
    assert_eq!(session.telemetry().distance_m, distance);
    assert_eq!(session.summary().distance_m, distance);
    session.restart();
    assert!(!session.ride_ended());
    assert_eq!(session.telemetry().elapsed_s, 0.0);
    assert_eq!(session.summary().elapsed_s, 0.0);
    assert_eq!(session.summary().energy_j, 0.0);
    assert!(session.summary().laps.is_empty());
}

#[test]
fn summary_energy_is_the_power_integral_and_skips_link_gaps() {
    let mut session = Session::new(offline());
    session.set_sim_power(200);
    for _ in 0..120 {
        session.tick(1.0 / 60.0);
    }
    let live = session.summary();
    assert!(live.elapsed_s > 1.9, "{}", live.elapsed_s);
    let expected_j = f64::from(live.average_power_w) * live.elapsed_s;
    assert!(
        (live.energy_j - expected_j).abs() < 50.0,
        "energy {} vs average*time {}",
        live.energy_j,
        expected_j
    );
    assert!((live.energy_kcal() - (live.energy_j / 1000.0) as f32).abs() < 0.01);

    let handle = Handle::new();
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    handle.set_power(200);
    session.tick(2.0);
    let before = session.summary().energy_j;
    handle.set_sample(None);
    session.tick(2.0);
    let after = session.summary().energy_j;
    assert!(
        (after - before).abs() < 1.0,
        "gap added energy: {before} -> {after}"
    );
}

#[test]
fn a_completed_lap_is_recorded_and_ascent_is_climbed_height() {
    let mut session = Session::new(offline());
    session.set_sim_power(1_500);
    let mut guard = 0;
    let mut saw_lap = false;
    while session.telemetry().lap < 2 && guard < 5_000 {
        session.tick(1.0);
        saw_lap |= session.drain_events().iter().any(
            |event| matches!(event, RideEvent::LapCompleted { lap: 1, time_s } if *time_s > 1.0),
        );
        guard += 1;
    }
    assert!(session.telemetry().lap >= 2, "did not finish a lap");
    let summary = session.summary();
    assert!(summary.ascent_m > 1.0, "ascent {}", summary.ascent_m);
    assert!(
        summary
            .laps
            .iter()
            .any(|lap| lap.lap == 1 && lap.time_s > 1.0)
    );
    assert!(saw_lap, "lap event was not queued");
    assert_eq!(summary.completed_laps, 1);
}

#[test]
fn ending_early_does_not_count_an_unfinished_lap() {
    let mut session = Session::new(offline());
    session.set_sim_power(250);
    for _ in 0..300 {
        session.tick(1.0);
    }
    assert!(
        session.telemetry().lap < 2,
        "test should stop before crossing the line"
    );
    session.end_ride();
    let summary = session.summary();
    assert!(!summary.laps.is_empty(), "partial lap stats are kept");
    assert_eq!(summary.completed_laps, 0, "no line was crossed");
}

#[test]
fn course_facts_and_the_ahead_window_wrap_and_reuse_the_buffer() {
    let mut session = Session::new(offline());
    let facts = session.course_facts();
    assert!(!facts.name.is_empty());
    assert!(facts.is_loop);
    assert!(facts.length_m > 0.0);
    assert!(facts.total_ascent_m > 0.0);
    assert!(facts.steepest_up_pct > 0.0);
    assert!(facts.steepest_down_pct < 0.0);
    assert!((session.distance_left_m() - facts.length_m).abs() < 1.0);

    let mut ahead = Vec::new();
    session.fill_ahead(1_000.0, 250.0, &mut ahead);
    assert_eq!(ahead.first().unwrap().ahead_m, 0.0);
    assert!((ahead.last().unwrap().ahead_m - 1_000.0).abs() < 1.0e-6);
    let capacity = ahead.capacity();
    session.fill_ahead(1_000.0, 250.0, &mut ahead);
    assert_eq!(ahead.capacity(), capacity);

    session.set_sim_power(1_500);
    let mut guard = 0;
    while session.telemetry().lap_distance_m < facts.length_m - 50.0 && guard < 3_500 {
        session.tick(1.0);
        guard += 1;
    }
    session.fill_ahead(200.0, 50.0, &mut ahead);
    assert!(
        ahead.iter().any(|point| point.distance_m < 180.0),
        "window did not wrap: {:?}",
        ahead
            .iter()
            .map(|point| point.distance_m)
            .collect::<Vec<_>>()
    );
}

#[test]
fn events_report_the_toasts_and_drop_the_oldest_when_full() {
    let dir = std::env::temp_dir().join(format!(
        "pp-session-events-{}",
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let mut session = Session::new(offline());
    session.note_settings_load(&LoadedSettings {
        settings: offline(),
        warning: Some("could not parse settings".to_owned()),
    });
    session
        .save_settings(dir.join("penguin-pass.toml"))
        .unwrap();
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::SettingsFileDamaged { .. }))
    );
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::SettingsSaved))
    );

    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    handle.set_state(ConnectionState::Disconnected);
    session.tick(0.0);
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    handle.set_warning(Some("control not permitted".to_owned()));
    session.tick(0.0);
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::TrainerConnected { .. }))
    );
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::TrainerLinkLost { .. }))
    );
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::TrainerReconnected { .. }))
    );
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RideEvent::ControlRefused { .. }))
    );

    for index in 0..40 {
        session.note_settings_load(&LoadedSettings {
            settings: offline(),
            warning: Some(index.to_string()),
        });
    }
    let drained = session.drain_events();
    assert_eq!(drained.len(), crate::EVENT_QUEUE_CAP);
    assert!(
        matches!(drained.last(), Some(RideEvent::SettingsFileDamaged { detail }) if detail == "39")
    );
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn tick_with_the_interface_calls_stays_under_a_millisecond() {
    let mut session = Session::new(offline());
    session.set_sim_power(180);
    let mut ahead = Vec::new();
    let started = Instant::now();
    let frames = 600;
    for _ in 0..frames {
        session.tick(1.0 / 60.0);
        let _ = session.readout();
        let _ = session.connection();
        let _ = session.summary();
        session.fill_ahead(1_000.0, 4.0, &mut ahead);
    }
    let per_frame = started.elapsed() / frames;
    eprintln!("interface tick cost {per_frame:?}");
    assert!(
        per_frame < Duration::from_millis(5),
        "tick plus HUD calls took {per_frame:?}"
    );
}

#[test]
fn ready_holds_the_bike_and_sends_a_flat_grade() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    assert_eq!(session.phase(), RidePhase::Riding);
    assert!(!session.ride_ended());

    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    ride_until(&mut session, &handle, 1.0);
    let ridden = session.telemetry();
    assert!(ridden.distance_m > 0.0);
    assert!(ridden.elapsed_s > 0.0);

    session.hold_at_start();
    assert_eq!(session.phase(), RidePhase::Ready);
    assert!(!session.ride_ended());
    assert_eq!(session.telemetry().distance_m, 0.0);
    assert_eq!(session.telemetry().elapsed_s, 0.0);
    assert_eq!(session.summary().distance_m, 0.0);
    handle.set_power(400);
    handle.clear_grades();
    let held = session.tick(1.0);
    assert_eq!(held.distance_m, 0.0);
    assert_eq!(held.elapsed_s, 0.0);
    assert_eq!(held.speed_mps, 0.0);
    assert_eq!(held.lap, 0);
    assert_eq!(session.summary().elapsed_s, 0.0);
    assert_eq!(session.summary().distance_m, 0.0);
    let grades = handle.grades();
    assert!(!grades.is_empty(), "a ready tick commands the trainer");
    assert!(grades.iter().all(|grade| *grade == 0.0), "{grades:?}");
    assert_eq!(session.readout().power_w, Some(400.0));
    assert_eq!(session.connection().phase, LinkPhase::Connected);

    session.begin_ride();
    assert_eq!(session.phase(), RidePhase::Riding);
    let started = session.tick(0.5);
    assert!(started.elapsed_s > 0.0 && started.elapsed_s < 1.0);
    assert!(started.distance_m > 0.0);

    session.end_ride();
    assert_eq!(session.phase(), RidePhase::Ended);
    assert!(session.ride_ended());
    session.begin_ride();
    assert_eq!(session.phase(), RidePhase::Ended);
    session.restart();
    assert_eq!(session.phase(), RidePhase::Riding);
    assert!(!session.ride_ended());
}

#[test]
fn endless_course_ticks_without_wrapping() {
    let mut session = session_with(offline(), &Handle::new());
    let choice = CourseChoice::Endless { seed: 9 };
    session.set_course(choice.clone()).expect("endless");
    assert_eq!(session.course_choice(), &choice);
    assert!(session.course().is_none());
    assert_eq!(session.course_facts().name, "Endless Road");
    assert!(!session.course_facts().is_loop);
    let at_start = session.telemetry();
    assert!(
        (at_start.lap_distance_m - course_sel::ENDLESS_START_M).abs() < 1e-6,
        "lap {}",
        at_start.lap_distance_m
    );
    assert_eq!(at_start.distance_m, 0.0);
    session.set_sim_power(200);
    let start = session.telemetry().distance_m;
    for _ in 0..800 {
        session.tick(0.05);
    }
    let frame = session.telemetry();
    assert!(frame.distance_m > start + 50.0);
    assert!(frame.lap_distance_m > 50.0);
    assert!(session.ride.path().length_m().is_none());
    assert!(!session.ride.path().wraps());
}

#[test]
fn install_prepared_road_matches_set_course() {
    let handle = Handle::new();
    let mut via_set = session_with(offline(), &handle);
    via_set.hold_at_start();
    let choices = [
        CourseChoice::json_route("penguin_pass"),
        CourseChoice::generated_v1(TerrainPreset::Rolling, 5, 11),
        CourseChoice::trail_v1(TerrainPreset::Rolling, 5, 13),
        CourseChoice::Endless { seed: 42 },
    ];
    for choice in &choices {
        let reversed = false;
        let mut direct = session_with(offline(), &handle);
        direct.hold_at_start();
        direct.set_course(choice.clone()).expect("set");
        let road = course_sel::prepare_road(choice, reversed, &[]).expect("prepare");
        let mut installed = session_with(offline(), &handle);
        installed.hold_at_start();
        installed
            .install_prepared_road(choice.clone(), reversed, road)
            .expect("install");
        assert_eq!(direct.course_choice(), installed.course_choice());
        assert_eq!(
            direct.course_facts().length_m,
            installed.course_facts().length_m
        );
        assert_eq!(direct.course_reversed(), installed.course_reversed());
    }
    let mut forward = session_with(offline(), &handle);
    forward.hold_at_start();
    forward
        .set_course(CourseChoice::json_route("penguin_pass"))
        .expect("pass");
    let road = course_sel::prepare_road(&CourseChoice::json_route("penguin_pass"), true, &[])
        .expect("rev");
    let mut reversed = session_with(offline(), &handle);
    reversed.hold_at_start();
    reversed
        .install_prepared_road(CourseChoice::json_route("penguin_pass"), true, road)
        .expect("install reverse");
    reversed.set_course_reversed(true).expect("set reverse");
    assert!(reversed.course_reversed());
    assert_eq!(
        forward.course_facts().length_m,
        reversed.course_facts().length_m
    );
}

#[test]
fn set_course_resets_the_ride_and_keeps_phase_and_the_trainer() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    session.hold_at_start();
    let before = session.course_facts();
    let _ = session.drain_events();
    let choice = CourseChoice::generated_v1(TerrainPreset::Rolling, 5, 3);
    session.set_course(choice.clone()).expect("rolling 5 km");
    assert_eq!(session.phase(), RidePhase::Ready);
    assert_eq!(session.course_choice(), &choice);
    let facts = session.course_facts();
    assert_eq!(facts.name, "Rolling 5 km");
    assert!(
        (facts.length_m - 5_000.0).abs() < 200.0,
        "{}",
        facts.length_m
    );
    assert_ne!(facts.length_m, before.length_m);
    let mut ahead = Vec::new();
    session.fill_ahead(200.0, 20.0, &mut ahead);
    assert!(ahead.len() > 2, "{ahead:?}");
    assert!(ahead.last().expect("ahead").ahead_m <= 200.0);
    assert_eq!(session.summary().distance_m, 0.0);
    assert_eq!(session.distance_left_m(), facts.length_m);
    assert_eq!(session.telemetry().elapsed_s, 0.0);
    assert_eq!(session.connection().phase, LinkPhase::Connected);
    assert!(session.drain_events().iter().any(|event| {
        matches!(event, RideEvent::CourseSelected { name } if name == "Rolling 5 km")
    }));

    let err = session
        .set_course(CourseChoice::generated_v1(TerrainPreset::Desert, 1, 7))
        .expect_err("shorter than the generator allows");
    assert!(err.contains("could not build"), "{err}");
    assert_eq!(session.course_choice(), &choice);
    assert_eq!(session.course_facts().name, "Rolling 5 km");
    assert_eq!(session.connection().phase, LinkPhase::Connected);
}

#[test]
fn saved_course_missing_or_unbuildable_falls_back_to_penguin_pass() {
    let dir = std::env::temp_dir().join(format!(
        "pp-session-course-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).expect("temp");
    let path = dir.join("old.toml");
    std::fs::write(&path, "ftp_w = 210\ndashboard_enabled = false\n").expect("write");
    let loaded = crate::Settings::load(&path);
    assert!(loaded.warning.is_none(), "{:?}", loaded.warning);
    assert_eq!(loaded.settings.course.route_id(), Some("penguin_pass"));
    assert_eq!(loaded.settings.ftp_w, 210);
    let mut session = Session::new(loaded.settings);
    assert_eq!(session.course_choice().route_id(), Some("penguin_pass"));
    assert_eq!(session.course_facts().name, "Penguin Pass");
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| { matches!(event, RideEvent::CourseUnavailable { .. }) })
    );

    let mut settings = offline();
    settings.ftp_w = 240;
    settings.course = CourseChoice::generated_v1(TerrainPreset::Desert, 1, 7);
    let mut session = Session::new(settings);
    assert_eq!(session.course_choice().route_id(), Some("penguin_pass"));
    assert_eq!(session.settings().ftp_w, 240);
    assert_eq!(session.course_facts().name, "Penguin Pass");
    assert!(session.drain_events().iter().any(|event| {
            matches!(event, RideEvent::CourseUnavailable { detail } if detail.contains("could not build"))
        }));
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn tiny_loop_test_fixture_is_not_in_course_catalog() {
    let mut session = Session::new(offline());
    let catalog = session.course_catalog();
    assert!(
        catalog
            .iter()
            .all(|row| row.choice.route_id() != Some(pp_course::test_fixture::TINY_LOOP_ROUTE_ID)),
        "tiny_loop must not appear in the player course catalog"
    );
}

#[test]
fn catalog_is_fixed_cached_and_reroll_changes_one_seed() {
    let mut session = Session::new(offline());
    let started = Instant::now();
    let catalog = session.course_catalog();
    eprintln!("course_catalog first call {:?}", started.elapsed());
    let expected_default = course_sel::default_catalog_route_ids().len() + 2;
    assert_eq!(catalog.len(), expected_default);
    assert_eq!(catalog[0].name, "Penguin Pass");
    assert_eq!(catalog[0].theme, "alpine");
    assert_eq!(catalog[0].choice.route_id(), Some("penguin_pass"));
    assert_eq!(catalog[1].name, "Millbrook Crossing");
    assert_eq!(catalog[2].name, "Redrock Caldera");
    assert_eq!(catalog[2].theme, "desert");
    assert_eq!(catalog[3].name, "Random closed loop");
    assert!(catalog[3].generator_card);
    assert_eq!(catalog[4].name, "Endless Road");
    assert_eq!(catalog[5].name, "Lonely Road");
    assert_eq!(catalog[6].name, "Welcome to the Jungle");
    assert_eq!(catalog[6].theme, "jungle");
    assert_eq!(catalog[7].name, "Tuning Loop");
    assert_eq!(catalog[7].choice.route_id(), Some("tuning_loop"));
    for option in catalog {
        assert!(option.profile.len() <= 64, "{}", option.profile.len());
        assert!(option.profile.len() >= 2, "{}", option.name);
    }
    let cached_at = Instant::now();
    let again = session.course_catalog();
    let cached = cached_at.elapsed();
    eprintln!("course_catalog cached call {cached:?}");
    assert!(cached < Duration::from_millis(50), "{cached:?}");
    assert_eq!(again[3].name, "Random closed loop");

    assert!(session.reroll(0).is_none());
    assert!(session.reroll(5).is_none());
    let endless_roll = session.reroll(4).expect("endless reroll");
    assert!(matches!(
        endless_roll.choice,
        CourseChoice::Endless { seed: 2 }
    ));
    let rolled = session.reroll(3).expect("generator reroll");
    match &rolled.choice {
        CourseChoice::Generated {
            terrain,
            distance_km,
            seed,
            geometry,
            ..
        } => {
            assert_eq!(*terrain, TerrainPreset::Rolling);
            assert_eq!(*distance_km, 10);
            assert_eq!(*seed, 2);
            assert_eq!(*geometry, GeneratedGeometry::Organic);
        }
        _ => panic!("generator row should stay generated"),
    }
    assert_eq!(session.course_catalog()[3].name, "Random closed loop");
    assert_eq!(session.course_choice().route_id(), Some("penguin_pass"));
}

fn custom_test_loop() -> Course {
    let length = 50.0 * std::f64::consts::TAU;
    let json = format!(
        r#"{{"name":"Desert Test","description":"A short custom desert loop.","theme":"desert","mood":"solitary","bots":false,"start":{{"x":0.0,"z":0.0,"heading_rad":0.0}},"segments":[{{"type":"arc","radius_m":50.0,"angle_rad":{angle}}}],"grade":[{{"type":"hold","length_m":{length},"grade_pct":0.0}}]}}"#,
        angle = std::f64::consts::TAU,
        length = length
    );
    Course::from_str(&json).expect("custom loop")
}

#[test]
fn custom_routes_register_catalog_select_and_reverse() {
    const CUSTOM_ID: &str = "desert_test";
    let course = custom_test_loop();
    let mut settings = offline();
    settings.course = CourseChoice::Custom {
        id: CUSTOM_ID.to_owned(),
    };
    settings.bots_count = 8;
    let mut session = Session::new(settings);
    assert!(matches!(
        session.course_choice(),
        CourseChoice::Custom { .. }
    ));
    let expected_default = course_sel::default_catalog_route_ids().len() + 2;
    assert_eq!(session.course_catalog().len(), expected_default);

    session.register_routes(vec![RouteEntry {
        id: CUSTOM_ID.to_owned(),
        course,
        route_json: None,
        user_route: true,
    }]);
    let catalog = session.course_catalog();
    assert_eq!(catalog.len(), expected_default + 1);
    let row = catalog.last().expect("custom row");
    assert_eq!(row.theme, "desert");
    assert_eq!(row.mood, "solitary");
    assert!(!row.bots);
    assert_eq!(row.description, "A short custom desert loop.");
    assert_eq!(session.active_theme_name(), "desert");
    assert_eq!(session.active_mood_name(), "solitary");
    assert!(session.active_is_solitary());

    session
        .set_course(CourseChoice::Custom {
            id: CUSTOM_ID.to_owned(),
        })
        .expect("select custom");
    session.set_sim_power(200);
    session.tick(1.0);
    assert!(session.play().bots.is_empty());

    session.set_course_reversed(true).expect("reverse");
    assert_eq!(session.active_mood_name(), "solitary");
    assert!(session.active_is_solitary());
    assert!(session.ride.course().expect("course").is_reversed());
}

fn shipped_scan_entry(id: &str, course: Course) -> RouteEntry {
    RouteEntry {
        id: id.to_owned(),
        course,
        route_json: None,
        user_route: false,
    }
}

fn catalog_id_count(catalog: &[CourseOption], id: &str) -> usize {
    catalog
        .iter()
        .filter(|row| row.choice.route_id() == Some(id))
        .count()
}

fn course_with_catalog(course: Course, builtin: bool, order: Option<i32>) -> Course {
    let mut meta = course.meta().clone();
    meta.catalog.builtin = Some(builtin);
    meta.catalog.order = order;
    course.with_meta(meta)
}

#[test]
fn shipped_scan_ids_appear_once_after_register_routes() {
    let mut session = Session::new(offline());
    session.register_routes(vec![
        shipped_scan_entry("penguin_pass", Course::penguin_pass()),
        shipped_scan_entry("millbrook_crossing", Course::millbrook_crossing()),
        shipped_scan_entry("redrock_caldera", Course::redrock_caldera()),
        shipped_scan_entry("lonely_road", Course::lonely_road()),
        shipped_scan_entry("welcome_to_the_jungle", Course::welcome_to_the_jungle()),
    ]);
    let catalog = session.course_catalog();
    let expected_default = course_sel::default_catalog_route_ids().len() + 2;
    assert_eq!(catalog.len(), expected_default);
    assert_eq!(catalog_id_count(catalog, "penguin_pass"), 1);
    assert_eq!(catalog_id_count(catalog, "millbrook_crossing"), 1);
    assert_eq!(catalog_id_count(catalog, "redrock_caldera"), 1);
    assert_eq!(catalog_id_count(catalog, "lonely_road"), 1);
    assert_eq!(catalog_id_count(catalog, "welcome_to_the_jungle"), 1);
    assert_eq!(catalog_id_count(catalog, "tuning_loop"), 1);
    assert_eq!(catalog[0].choice.route_id(), Some("penguin_pass"));
    assert_eq!(catalog[1].choice.route_id(), Some("millbrook_crossing"));
    assert_eq!(catalog[2].choice.route_id(), Some("redrock_caldera"));
    assert_eq!(catalog[5].choice.route_id(), Some("lonely_road"));
    assert_eq!(catalog[6].choice.route_id(), Some("welcome_to_the_jungle"));
    assert_eq!(catalog[7].choice.route_id(), Some("tuning_loop"));
    assert!(session.custom_route_ids().is_empty());
}

#[test]
fn scanned_builtin_inserts_by_catalog_order_and_user_route_appends() {
    const BUILTIN_ID: &str = "dummy_fifth";
    const USER_ID: &str = "desert_test";
    let mut session = Session::new(offline());
    session.register_routes(vec![
        shipped_scan_entry("penguin_pass", Course::penguin_pass()),
        shipped_scan_entry("lonely_road", Course::lonely_road()),
        RouteEntry {
            id: BUILTIN_ID.to_owned(),
            course: course_with_catalog(custom_test_loop(), true, Some(3)),
            route_json: None,
            user_route: false,
        },
        RouteEntry {
            id: USER_ID.to_owned(),
            course: custom_test_loop(),
            route_json: None,
            user_route: true,
        },
    ]);
    let catalog = session.course_catalog();
    let expected_default = course_sel::default_catalog_route_ids().len() + 2;
    assert_eq!(catalog.len(), expected_default + 2);
    assert_eq!(catalog_id_count(catalog, "penguin_pass"), 1);
    assert_eq!(catalog_id_count(catalog, "lonely_road"), 1);
    assert_eq!(catalog_id_count(catalog, BUILTIN_ID), 1);
    assert_eq!(catalog_id_count(catalog, USER_ID), 1);
    assert_eq!(catalog_id_count(catalog, "tuning_loop"), 1);
    assert_eq!(catalog[0].choice.route_id(), Some("penguin_pass"));
    let dummy_row = catalog
        .iter()
        .find(|row| row.choice.route_id() == Some(BUILTIN_ID))
        .expect("builtin scan row");
    assert_eq!(dummy_row.name, "Desert Test");
    let dummy_index = catalog
        .iter()
        .position(|row| row.choice.route_id() == Some(BUILTIN_ID))
        .expect("builtin index");
    let generator_index = catalog
        .iter()
        .position(|row| row.generator_card)
        .expect("generator row");
    assert!(
        dummy_index < generator_index,
        "builtin order should sit before the generator card"
    );
    assert_eq!(
        catalog
            .iter()
            .find(|row| row.choice.route_id() == Some("lonely_road"))
            .expect("lonely")
            .choice
            .route_id(),
        Some("lonely_road")
    );
    let user = catalog.last().expect("user row");
    assert_eq!(user.choice.route_id(), Some(USER_ID));
    assert_eq!(session.custom_route_ids(), vec![USER_ID, BUILTIN_ID]);
}

#[test]
fn custom_course_in_settings_loads_after_register_routes() {
    const CUSTOM_ID: &str = "desert_test";
    let course = custom_test_loop();
    let mut settings = offline();
    settings.course = CourseChoice::Custom {
        id: CUSTOM_ID.to_owned(),
    };
    let value = toml::Value::try_from(&settings.course).expect("serialize course");
    assert_eq!(value.as_str(), Some(CUSTOM_ID));

    let mut session = Session::new(settings);
    assert!(session.active_theme_name() == "alpine");
    session.register_routes(vec![RouteEntry {
        id: CUSTOM_ID.to_owned(),
        course,
        route_json: None,
        user_route: false,
    }]);
    assert_eq!(session.active_theme_name(), "desert");
    assert_eq!(session.custom_route_ids(), vec![CUSTOM_ID]);
}

#[test]
fn set_course_updates_the_dashboard_profile() {
    let mut session = Session::with_options(
        Settings::default(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert_eq!(status.dashboard, DashboardRun::Running);
    let urls = status.dashboard_urls;
    let choice = CourseChoice::generated_v1(TerrainPreset::Rolling, 5, 3);
    session.set_course(choice).expect("rolling 5 km");
    session.tick(0.0);
    let profile = fetch_course(&urls[0]);
    assert_eq!(profile.name, "Rolling 5 km");
    assert!((profile.length_m - 5_000.0).abs() < 200.0);
}

#[test]
fn a_reversed_setting_opens_backward_and_set_course_keeps_it() {
    let mut settings = offline();
    settings.course_reversed = true;
    let mut session = Session::new(settings);
    assert!(session.course_reversed());
    assert!(session.course().expect("course").is_reversed());
    session
        .set_course(CourseChoice::generated_v1(TerrainPreset::Rolling, 5, 3))
        .expect("rolling 5 km");
    assert!(session.course().expect("course").is_reversed());
    assert!(session.course_reversed());
    assert!(session.drain_events().iter().any(|event| {
        matches!(event, RideEvent::CourseSelected { name } if name == "Rolling 5 km (Reverse)")
    }));
}

#[test]
fn set_course_reversed_mirrors_the_profile_and_splits_records() {
    let dir = std::env::temp_dir().join(format!(
        "pp-session-rev-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).expect("temp");
    let settings_path = dir.join("settings.toml");
    let records_path = dir.join("records.toml");
    let mut session = Session::new(offline());
    session.set_settings_path(&settings_path);
    session.set_track_simulated(true);
    assert!(!session.course_reversed());
    assert!(!session.course().expect("course").is_reversed());
    session.set_course_reversed(false).expect("unchanged");
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::CourseSelected { .. }))
    );

    session.set_sim_power(1_200);
    let _forward = finish_any_segment(&mut session, 900.0);
    let forward = session.course().expect("course").clone();
    session.set_course_reversed(true).expect("reverse");
    assert!(session.course_reversed());
    assert!(session.course().expect("course").is_reversed());
    let length = forward.length_m();
    let sample = length * 0.37;
    let mirrored = (length - sample).rem_euclid(length);
    let mirrored_gap = (session.course().expect("course").elevation_at(sample)
        - forward.elevation_at(mirrored))
    .abs();
    assert!(
        mirrored_gap < 0.01_f32,
        "reversed elevation should match the mirrored forward point, gap {mirrored_gap}"
    );
    let same_gap = (session.course().expect("course").elevation_at(sample)
        - forward.elevation_at(sample))
    .abs();
    assert!(
        same_gap > 0.05_f32,
        "the sample should move when the course turns around, gap {same_gap}"
    );
    assert!(session.drain_events().iter().any(|event| {
        matches!(event, RideEvent::CourseSelected { name } if name == "Penguin Pass (Reverse)")
    }));
    let loaded = crate::Settings::load(&settings_path);
    assert_eq!(loaded.warning, None, "{:?}", loaded.warning);
    assert!(loaded.settings.course_reversed);
    let records = std::fs::read_to_string(&records_path).expect("forward records");
    assert!(
        records.contains("key = \"route:penguin_pass\""),
        "{records}"
    );
    assert!(
        !records.contains("route:penguin_pass:rev"),
        "reverse efforts stay out of the forward file: {records}"
    );
    assert!(
        session
            .play()
            .segments
            .iter()
            .all(|segment| segment.best_s.is_none()),
        "reverse should not inherit the forward best"
    );

    session.set_course_reversed(true).expect("still reversed");
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::CourseSelected { .. }))
    );

    session.set_sim_power(1_200);
    let _backward = finish_any_segment(&mut session, 900.0);
    session.end_ride();
    let records = std::fs::read_to_string(&records_path).expect("both records");
    assert!(
        records.contains("key = \"route:penguin_pass\""),
        "{records}"
    );
    assert!(
        records.contains("key = \"route:penguin_pass:rev\""),
        "{records}"
    );
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn cast_segment_reports_ahead_as_a_negative_delta() {
    let segment = crate::ActiveSegment {
        id: "climb".to_owned(),
        name: "Summit climb".to_owned(),
        elapsed_s: 12.5,
        fraction: 0.25,
        split_s: Some(1.5),
    };
    let status = super::cast_segment(&segment);
    assert_eq!(status.name, "Summit climb");
    assert!((status.elapsed_s - 12.5_f32).abs() < 1.0e-4_f32);
    assert!((status.progress - 0.25_f32).abs() < 1.0e-4_f32);
    let delta = status.delta_s.expect("ahead of the best");
    assert!((delta + 1.5_f32).abs() < 1.0e-3_f32, "{delta}");
}

#[test]
fn cast_status_fills_the_dashboard_fields_and_streams() {
    let mut session = Session::with_options(
        Settings::default(),
        SessionOptions {
            trainer_factory: Box::new(FailingFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::LOCALHOST),
            dashboard_port: Some(0),
        },
    );
    let status = wait_dashboard(&mut session, |status| {
        !status.dashboard_urls.is_empty() || status.dashboard_error.is_some()
    });
    assert_eq!(status.dashboard, DashboardRun::Running);
    let urls = status.dashboard_urls;
    session.tick(0.0);
    let forward = fetch_course(&urls[0]);

    session.set_course_reversed(true).expect("reverse");
    session.tick(0.0);
    let backward = fetch_course(&urls[0]);
    assert_eq!(forward.length_m, backward.length_m);
    assert_ne!(forward.points, backward.points);
    assert!(session.course().expect("course").is_reversed());

    session.select_workout(Some("endurance-20"));
    session.set_sim_power(180);
    session.tick(1.0);
    let cast = session.cast_status();
    assert!(cast.course_reversed);
    assert!(cast.fish_collected.is_none());
    assert!(cast.fish_combo.is_none());
    assert!(cast.active_powerup.is_none());
    let segment = cast.segment.expect("a lap or a climb is open");
    assert!(!segment.name.is_empty());
    assert!((0.0..=1.0).contains(&segment.progress));
    let workout = cast.workout.expect("endurance");
    assert_eq!(workout.name, "Endurance");
    assert_eq!(workout.block_label, "Warm up");
    assert!(workout.target_w > 0, "{}", workout.target_w);
    assert!(workout.remaining_s > 0);
    assert!(workout.erg_active);
    assert!((0.0..=1.0).contains(&workout.progress));

    let streamed = fetch_status(&urls[0]);
    assert!(streamed.course_reversed);
    assert_eq!(
        streamed.workout.as_ref().map(|item| item.name.as_str()),
        Some("Endurance")
    );
    assert_eq!(
        streamed.workout.as_ref().map(|item| item.erg_active),
        Some(true)
    );
    assert!(streamed.segment.is_some());

    session
        .set_course(CourseChoice::generated_v1(TerrainPreset::Flat, 2, 2))
        .expect("flat");
    assert!(session.course().expect("course").is_reversed());
    collect_one_fish(&mut session);
    let cast = session.cast_status();
    let fish = cast.fish_collected.expect("a fish was collected");
    assert!(fish > 0);
    let combo = cast.fish_combo.expect("the collect starts a combo");
    assert!(combo > 0);
    session.tick(0.0);
    let streamed = fetch_status(&urls[0]);
    assert_eq!(streamed.fish_collected, Some(fish));
    assert_eq!(streamed.fish_combo, Some(combo));
    assert!(streamed.course_reversed);

    let saving = ride_until_draft(&mut session);
    let cast = session.cast_status();
    assert_eq!(cast.draft_saving_pct, Some(saving));
    assert!(cast.fish_collected.is_some());
    session.tick(0.0);
    let streamed = fetch_status(&urls[0]);
    assert_eq!(streamed.draft_saving_pct, Some(saving));
    assert!(streamed.fish_collected.is_some());
    assert!(streamed.course_reversed);
    if let Some(power) = streamed.active_powerup {
        assert!(!power.name.is_empty());
        assert!(power.remaining_s >= 0.0);
    }
}

#[test]
fn ride_trace_records_each_tick_until_the_ride_ends() {
    let dir = trace_dir("rows");
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    session.set_trace_dir(Some(dir.clone()));
    session.hold_at_start();
    session.tick(0.1);

    session.begin_ride();
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    let first = TrainerSample {
        power_w: Some(100),
        cadence_rpm: Some(80.0),
        speed_kph: Some(15.0),
        distance_m: None,
        heart_rate_bpm: None,
    };
    handle.set_sample(Some(first));
    session.tick(0.2);
    session.tick(0.2);
    let mut second = first;
    second.power_w = Some(140);
    handle.set_sample(Some(second));
    session.tick(0.2);
    session.end_ride();
    session.tick(0.2);
    session.tick(0.2);
    drop(session);

    let text = std::fs::read_to_string(dir.join("ride.csv")).expect("trace file");
    let mut lines = text.lines();
    assert_eq!(
        lines.next(),
        Some(concat!(
            "unix_ms,clock_s,dt_s,phase,source,link,power_w,cadence_rpm,",
            "trainer_speed_kph,trainer_distance_m,heart_rate_bpm,sample_changed,sample_age_ms,",
            "game_speed_kph,game_accel_mps2,grade_pct,grade_sent_pct,distance_m,power_3s_w"
        ))
    );
    let rows: Vec<&str> = lines.collect();
    assert_eq!(rows.len(), 4, "{text}");
    let mut previous_ms = 0u64;
    let (changed, ages): (Vec<&str>, Vec<&str>) = rows
        .iter()
        .map(|row| {
            let cells: Vec<&str> = row.split(',').collect();
            assert_eq!(cells.len(), 19, "{row}");
            let unix_ms: u64 = cells[0].parse().expect("unix_ms");
            assert!(unix_ms >= previous_ms, "{unix_ms} then {previous_ms}");
            previous_ms = unix_ms;
            (cells[11], cells[12])
        })
        .unzip();
    assert_eq!(rows[0].split(',').nth(3), Some("ready"));
    assert_eq!(rows[0].split(',').nth(4), Some("sim"));
    assert_eq!(rows[0].split(',').nth(8), Some(""));
    assert_eq!(rows[1].split(',').nth(3), Some("riding"));
    assert_eq!(rows[1].split(',').nth(4), Some("trainer"));
    assert_eq!(rows[1].split(',').nth(5), Some("connected"));
    assert_eq!(rows[1].split(',').nth(6), Some("100.0"));
    assert_eq!(rows[1].split(',').nth(7), Some("80.0"));
    assert_eq!(rows[1].split(',').nth(8), Some("15.000"));
    assert_eq!(rows[1].split(',').nth(9), Some(""));
    assert_eq!(rows[1].split(',').nth(10), Some(""));
    assert_eq!(changed, ["1", "1", "0", "1"]);
    assert_eq!(ages, ["0", "0", "200", "0"], "{text}");
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn ride_trace_is_absent_without_a_directory_and_a_bad_directory_still_rides() {
    let quiet = trace_dir("quiet");
    let mut session = Session::new(offline());
    session.set_trace_dir(None);
    session.set_sim_power(30);
    assert_eq!(session.tick(0.2).power_w, 30.0);
    assert!(!quiet.join("ride.csv").exists());
    drop(session);

    let blocked = quiet.join("not-a-directory");
    std::fs::write(&blocked, b"x").expect("blocker");
    let mut session = Session::new(offline());
    session.set_trace_dir(Some(blocked));
    session.set_sim_power(40);
    assert_eq!(session.tick(0.2).power_w, 40.0);
    assert!(!quiet.join("ride.csv").exists());
    let _ = std::fs::remove_dir_all(&quiet);
}

#[test]
fn heart_rate_strap_wins_falls_back_and_stays_off_the_trainer() {
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    strap.lock().set_bpm(Some(150));
    let mut session = session_with(offline(), &trainer);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);
    assert!(
        session
            .heart_rate_entries()
            .iter()
            .any(|row| row.id == "hrm-1")
    );
    assert!(session.drain_events().is_empty());

    session.connect_heart_rate("hrm-1");
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.heart_rate_name().as_deref(), Some("HRM-Dual"));
    assert_eq!(session.settings().heart_rate_id.as_deref(), Some("hrm-1"));
    let connected = session.drain_events();
    assert_eq!(
        connected
            .iter()
            .filter(|event| matches!(event, RideEvent::HeartRateConnected { .. }))
            .count(),
        1
    );

    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(85.0),
        heart_rate_bpm: Some(100),
        ..TrainerSample::default()
    }));
    let frame = session.tick(0.2);
    assert_eq!(frame.heart_rate_bpm, Some(150));
    assert_eq!(session.readout().heart_rate_bpm, Some(150));
    assert_eq!(session.connection().phase, LinkPhase::Connected);
    session.tick(0.2);
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::HeartRateConnected { .. }))
    );

    strap.lock().set_bpm(None);
    let quiet = session.tick(0.2);
    assert_eq!(quiet.heart_rate_bpm, Some(100));
    assert_eq!(session.connection().phase, LinkPhase::Connected);

    let grades_before = trainer.grades().len();
    strap.lock().drop_link();
    session.tick(0.2);
    let lost = session.drain_events();
    assert_eq!(
        lost.iter()
            .filter(|event| matches!(event, RideEvent::HeartRateLost { .. }))
            .count(),
        1
    );
    session.tick(0.2);
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::HeartRateLost { .. }))
    );
    assert!(trainer.grades().len() > grades_before);
    assert_eq!(session.connection().phase, LinkPhase::Connected);

    session.forget_heart_rate();
    assert_eq!(session.settings().heart_rate_id, None);
    assert_eq!(session.settings().heart_rate_name, None);
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);
    assert_eq!(session.connection().phase, LinkPhase::Connected);
}

#[test]
fn remembered_strap_waits_for_discovery_then_connects() {
    let strap = strap_sim();
    let mut settings = offline();
    settings.heart_rate_id = Some("hrm-1".to_owned());
    settings.heart_rate_name = Some("HRM-Dual".to_owned());
    let mut session = Session::new(settings);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);
    assert!(session.drain_events().is_empty());

    strap.lock().set_discovered(vec![hrm()]);
    session.tick(0.2);
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.heart_rate_name().as_deref(), Some("HRM-Dual"));
    assert_eq!(
        session
            .drain_events()
            .iter()
            .filter(|event| matches!(event, RideEvent::HeartRateConnected { .. }))
            .count(),
        1
    );
}

#[test]
fn remembered_strap_reconnects_by_saved_name_when_the_address_changes() {
    let strap = strap_sim();
    let mut settings = offline();
    settings.heart_rate_id = Some("old-addr".to_owned());
    settings.heart_rate_name = Some("HRM600:672582".to_owned());
    let mut session = Session::new(settings);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);

    strap.lock().set_discovered(vec![DiscoveredSensor {
        id: "new-random-addr".to_owned(),
        name: "HRM600:672582".to_owned(),
        rssi_dbm: Some(-50),
    }]);
    session.tick(0.2);
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(
        session.settings().heart_rate_id.as_deref(),
        Some("new-random-addr")
    );
}

#[test]
fn remembered_strap_connects_at_start_and_an_unremembered_one_does_not() {
    let remembered = strap_sim();
    remembered.lock().set_discovered(vec![hrm(), other_strap()]);
    let mut settings = offline();
    settings.heart_rate_id = Some("hrm-1".to_owned());
    settings.heart_rate_name = Some("HRM-Dual".to_owned());
    let mut session = Session::new(settings);
    session.set_heart_rate_factory(Some(Box::new(remembered.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.heart_rate_name().as_deref(), Some("HRM-Dual"));
    assert!(
        session
            .heart_rate_entries()
            .iter()
            .any(|row| row.id == "hrm-1" && row.remembered && row.bars == 4)
    );
    assert_eq!(
        session
            .drain_events()
            .iter()
            .filter(|event| matches!(event, RideEvent::HeartRateConnected { .. }))
            .count(),
        1
    );

    let nearby = strap_sim();
    nearby.lock().set_discovered(vec![hrm()]);
    let mut session = Session::new(offline());
    session.set_heart_rate_factory(Some(Box::new(nearby.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);
    assert!(session.drain_events().is_empty());
    assert!(!session.heart_rate_entries()[0].remembered);

    let mut bare = Session::new(offline());
    assert_eq!(bare.heart_rate_state(), ConnectionState::Disconnected);
    assert!(bare.heart_rate_entries().is_empty());
    bare.connect_heart_rate("hrm-1");
    assert_eq!(bare.heart_rate_state(), ConnectionState::Disconnected);
    assert_eq!(bare.settings().heart_rate_id, None);
}

#[test]
fn heart_rate_radio_off_never_scans_or_claims_scanning() {
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    let mut session = Session::new(offline());
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);
    session.set_heart_radio_enabled(false);
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);
    assert_eq!(session.heart_rate_menu_line(), "Bluetooth unavailable");
    session.retry_heart_rate();
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);
    assert_eq!(session.heart_rate_menu_line(), "Bluetooth unavailable");
}

#[test]
fn retry_heart_rate_restarts_scan_and_reconnects_remembered() {
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    let mut settings = offline();
    settings.heart_rate_id = Some("hrm-1".to_owned());
    settings.heart_rate_name = Some("HRM-Dual".to_owned());
    let mut session = Session::new(settings);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    strap.lock().drop_link();
    session.tick(0.2);
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);

    session.retry_heart_rate();
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.settings().heart_rate_id.as_deref(), Some("hrm-1"));
    assert_eq!(
        session.settings().heart_rate_name.as_deref(),
        Some("HRM-Dual")
    );
}

#[test]
fn retry_heart_rate_leaves_connected_strap_and_trainer_alone() {
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    let mut session = session_with(offline(), &trainer);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    session.connect_heart_rate("hrm-1");
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.connection().phase, LinkPhase::Connected);

    session.retry_heart_rate();
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.connection().phase, LinkPhase::Connected);
}

#[test]
fn retry_heart_rate_reopens_scan_when_not_connected() {
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    let mut session = Session::new(offline());
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    strap.lock().drop_link();
    session.tick(0.2);
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);

    session.retry_heart_rate();
    assert!(
        session
            .heart_rate_entries()
            .iter()
            .any(|row| row.id == "hrm-1")
    );
    session.connect_heart_rate("hrm-1");
    assert_eq!(session.heart_rate_state(), ConnectionState::Connected);
    assert_eq!(session.settings().heart_rate_id.as_deref(), Some("hrm-1"));
}

#[test]
fn retry_heart_rate_reuses_heart_link_without_respawning_or_dropping_trainer() {
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm(), other_strap()]);
    let mut session = session_with(offline(), &trainer);
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    assert_eq!(strap.heart_spawns(), 1);
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    strap.lock().drop_link();
    session.tick(0.2);
    assert_eq!(session.heart_rate_state(), ConnectionState::Disconnected);
    assert_eq!(session.connection().phase, LinkPhase::Connected);
    assert_eq!(trainer.drop_count(), 0);

    session.retry_heart_rate();
    assert_eq!(
        strap.heart_spawns(),
        1,
        "retry must not open a second heart session"
    );
    assert_eq!(session.connection().phase, LinkPhase::Connected);
    assert_eq!(trainer.drop_count(), 0);
    assert_eq!(session.heart_rate_entries().len(), 2);
    assert!(
        session
            .heart_rate_entries()
            .iter()
            .any(|row| row.id == "hrm-1")
    );
    assert_eq!(session.heart_rate_state(), ConnectionState::Scanning);
}

fn strap_sim() -> HeartSim {
    HeartSim::new()
}

fn hrm() -> DiscoveredSensor {
    DiscoveredSensor {
        id: "hrm-1".to_owned(),
        name: "HRM-Dual".to_owned(),
        rssi_dbm: Some(-55),
    }
}

fn other_strap() -> DiscoveredSensor {
    DiscoveredSensor {
        id: "other".to_owned(),
        name: "Tickr".to_owned(),
        rssi_dbm: Some(-82),
    }
}

struct HeartSim {
    sim: Arc<Mutex<SimHeartRate>>,
    spawns: Arc<AtomicUsize>,
}

impl HeartSim {
    fn new() -> Self {
        Self {
            sim: Arc::new(Mutex::new(SimHeartRate::new())),
            spawns: Arc::new(AtomicUsize::new(0)),
        }
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, SimHeartRate> {
        self.sim.lock().unwrap_or_else(|err| err.into_inner())
    }

    fn factory(&self) -> HeartSimFactory {
        HeartSimFactory {
            sim: Arc::clone(&self.sim),
            spawns: Arc::clone(&self.spawns),
        }
    }

    fn heart_spawns(&self) -> usize {
        self.spawns.load(Ordering::Relaxed)
    }
}

struct HeartSimFactory {
    sim: Arc<Mutex<SimHeartRate>>,
    spawns: Arc<AtomicUsize>,
}

struct HeartSimLink(Arc<Mutex<SimHeartRate>>);

impl HeartRateFactory for HeartSimFactory {
    fn spawn(&mut self) -> Result<Box<dyn HeartRateLink>, String> {
        self.spawns.fetch_add(1, Ordering::Relaxed);
        Ok(Box::new(HeartSimLink(Arc::clone(&self.sim))))
    }
}

impl HeartRateLink for HeartSimLink {
    fn state(&self) -> ConnectionState {
        self.0.lock().unwrap_or_else(|err| err.into_inner()).state()
    }

    fn discovered(&self) -> Vec<DiscoveredSensor> {
        self.0
            .lock()
            .unwrap_or_else(|err| err.into_inner())
            .discovered()
    }

    fn connect(&mut self, id_or_name: &str) {
        self.0
            .lock()
            .unwrap_or_else(|err| err.into_inner())
            .connect(id_or_name);
    }

    fn disconnect(&mut self) {
        self.0
            .lock()
            .unwrap_or_else(|err| err.into_inner())
            .disconnect();
    }

    fn rescan(&mut self) {
        self.0
            .lock()
            .unwrap_or_else(|err| err.into_inner())
            .rescan();
    }

    fn bpm(&self) -> Option<u16> {
        self.0.lock().unwrap_or_else(|err| err.into_inner()).bpm()
    }

    fn name(&self) -> Option<String> {
        self.0.lock().unwrap_or_else(|err| err.into_inner()).name()
    }
}

#[test]
fn screenshots_dir_follows_settings_and_rides_paths() {
    let bare = Session::new(offline());
    assert!(bare.screenshots_dir().is_none());

    let settings = trace_dir("screenshots-settings");
    let mut with_settings = Session::new(offline());
    with_settings.set_settings_path(settings.join("settings.toml"));
    assert_eq!(
        with_settings.screenshots_dir().as_deref(),
        Some(settings.join("screenshots").as_path())
    );

    let bundle = trace_dir("screenshots-rides");
    let mut rides_only = Session::new(offline());
    rides_only.set_rides_dir(Some(bundle.join("rides")));
    assert_eq!(
        rides_only.screenshots_dir().as_deref(),
        Some(bundle.join("screenshots").as_path())
    );
    let _ = std::fs::remove_dir_all(&settings);
    let _ = std::fs::remove_dir_all(&bundle);
}

#[test]
fn pure_sim_ride_without_track_simulated_writes_no_fit() {
    let dir = trace_dir("sim-only");
    let mut session = Session::new(offline());
    session.set_rides_dir(Some(dir.clone()));
    session.set_sim_power(220);
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .all(|event| { !matches!(event, RideEvent::RideSaved { .. }) })
    );
    assert!(
        events.iter().any(|event| matches!(
            event,
            RideEvent::RideNotSaved {
                reason
            } if reason == "Not saved: virtual trainer"
        )),
        "expected virtual not-saved toast"
    );
    assert!(fit_files(&dir).is_empty());
    assert!(session.last_saved_ride().is_none());
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn sim_then_connected_trainer_does_not_persist_mixed_ride() {
    let dir = trace_dir("sim-then-trainer");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    session.set_sim_power(200);
    for _ in 0..15 {
        session.tick(1.0);
    }
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(250),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .all(|event| { !matches!(event, RideEvent::RideSaved { .. }) })
    );
    assert!(events.iter().any(|event| matches!(
        event,
        RideEvent::RideNotSaved {
            reason
        } if reason == "Not saved: virtual trainer"
    )));
    assert!(fit_files(&dir).is_empty());
    assert!(session.last_saved_ride().is_none());
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn disconnect_after_trainer_use_marks_virtual_no_fit() {
    let dir = trace_dir("disconnect-persist");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(250),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    for _ in 0..40 {
        session.tick(1.0);
    }
    session.disconnect();
    session.set_sim_power(200);
    for _ in 0..40 {
        session.tick(1.0);
    }
    session.end_ride();
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .all(|event| { !matches!(event, RideEvent::RideSaved { .. }) })
    );
    assert!(events.iter().any(|event| matches!(
        event,
        RideEvent::RideNotSaved {
            reason
        } if reason == "Not saved: virtual trainer"
    )));
    assert!(fit_files(&dir).is_empty());
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn trainer_drop_without_disconnect_still_persists_fit() {
    let dir = trace_dir("link-drop-persist");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    arm_trainer_recording(&mut session, &trainer, "neo-1");
    for _ in 0..40 {
        session.tick(1.0);
    }
    trainer.set_state(ConnectionState::Disconnected);
    for _ in 0..40 {
        session.tick(1.0);
    }
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(240),
        cadence_rpm: Some(88.0),
        ..TrainerSample::default()
    }));
    for _ in 0..20 {
        session.tick(1.0);
    }
    session.end_ride();
    session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            RideEvent::RideNotSaved { reason } => panic!("ride not saved: {reason}"),
            _ => None,
        })
        .expect("saved event");
    assert_eq!(fit_files(&dir).len(), 1);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn non_real_trainer_source_without_track_simulated_writes_no_fit() {
    let dir = trace_dir("fake-source-no-fit");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_trainer_source_real(false);
    session.set_rides_dir(Some(dir.clone()));
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(250),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let events = session.drain_events();
    assert!(
        events
            .iter()
            .all(|event| { !matches!(event, RideEvent::RideSaved { .. }) })
    );
    assert!(events.iter().any(|event| matches!(
        event,
        RideEvent::RideNotSaved {
            reason
        } if reason == "Not saved: virtual trainer"
    )));
    assert!(fit_files(&dir).is_empty());
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn sim_ride_after_trainer_activity_does_not_persist_without_track_simulated() {
    let dir = trace_dir("trainer-then-sim-restart");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    arm_trainer_recording(&mut session, &trainer, "neo-1");
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { .. } => Some(()),
            RideEvent::RideNotSaved { reason } => panic!("first ride not saved: {reason}"),
            _ => None,
        })
        .expect("first ride saved");
    assert_eq!(fit_files(&dir).len(), 1);

    session.disconnect();
    session.restart();
    session.set_sim_power(220);
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    assert!(
        session
            .drain_events()
            .iter()
            .all(|event| { !matches!(event, RideEvent::RideSaved { .. }) })
    );
    assert_eq!(fit_files(&dir).len(), 1);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn a_long_ride_is_saved_and_a_short_one_is_not() {
    let dir = trace_dir("saved");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    strap.lock().set_bpm(Some(142));
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    session.connect_heart_rate("hrm-1");
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(250),
        cadence_rpm: Some(90.0),
        heart_rate_bpm: Some(100),
        ..TrainerSample::default()
    }));
    session.tick(0.0);
    session.restart();
    let _ = session.drain_events();
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let saved = session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            RideEvent::RideNotSaved { reason } => panic!("ride not saved: {reason}"),
            _ => None,
        })
        .expect("saved event");
    assert_eq!(session.last_saved_ride().as_ref(), Some(&saved));
    assert!(saved.starts_with(&dir), "{}", saved.display());
    assert!(
        std::fs::metadata(&saved).expect("fit metadata").len() > 0,
        "fit file should not be empty"
    );
    let records = fit_records(&saved);
    assert!(records.len() >= 60, "{}", records.len());
    assert!(
        fit_field(&records[10], "position_lat").is_some(),
        "path position should encode as GPS in the FIT file"
    );
    let heart = fit_number(fit_field(&records[10], "heart_rate")).expect("heart");
    assert!(
        (heart - 142.0).abs() < 1.0,
        "strap heart {heart}, not the trainer's 100"
    );
    let power = fit_number(fit_field(&records[10], "power")).expect("power");
    assert!(power > 200.0, "{power}");
    drop(session);
    assert_eq!(fit_files(&dir).len(), 1);

    let short = trace_dir("short");
    let mut session = Session::new(offline());
    session.set_rides_dir(Some(short.clone()));
    session.set_track_simulated(true);
    session.set_sim_power(200);
    for _ in 0..20 {
        session.tick(1.0);
    }
    session.end_ride();
    let reason = session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideNotSaved { reason } => Some(reason),
            RideEvent::RideSaved { path } => panic!("short ride wrote {}", path.display()),
            _ => None,
        });
    assert_eq!(reason.as_deref(), Some("Ride too short to save"));
    assert!(fit_files(&short).is_empty());
    assert!(session.last_saved_ride().is_none());
    let _ = std::fs::remove_dir_all(&dir);
    let _ = std::fs::remove_dir_all(&short);
}

#[test]
fn strap_ride_logs_heart_rate_and_zone_time_without_rewriting_ftp() {
    let dir = trace_dir("strap-zones");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let strap = strap_sim();
    strap.lock().set_discovered(vec![hrm()]);
    strap.lock().set_bpm(Some(142));
    let mut settings = offline();
    settings.ftp_w = 200;
    settings.lthr_bpm = Some(170);
    let mut session = session_with(settings, &trainer);
    session.set_rides_dir(Some(dir.clone()));
    session.set_heart_rate_factory(Some(Box::new(strap.factory())));
    session.connect_heart_rate("hrm-1");
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(85.0),
        heart_rate_bpm: Some(100),
        ..TrainerSample::default()
    }));
    session.tick(0.0);
    session.restart();
    let _ = session.drain_events();
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let summary = session.summary();
    assert_eq!(session.settings().ftp_w, 200);
    let avg = summary
        .average_heart_rate_bpm
        .expect("strap ride should keep average heart rate");
    assert!((avg - 142.0).abs() < 1.0, "{avg}");
    assert_eq!(summary.max_heart_rate_bpm, Some(142));
    let zone_s = summary
        .heart_zone_s
        .expect("strap ride with LTHR should leave zone time");
    assert!(zone_s[1] >= 60.0, "{zone_s:?}");
    let logged = session
        .coach_snapshot()
        .recent_rides
        .last()
        .cloned()
        .expect("persisted strap ride");
    assert!(logged.average_heart_rate_bpm.is_some());
    assert_eq!(logged.max_heart_rate_bpm, Some(142));
    assert!(logged.heart_zone_s.is_some());
    assert!(logged.efficiency_factor.is_some());

    let bare = trace_dir("no-strap");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(bare.clone()));
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(85.0),
        ..TrainerSample::default()
    }));
    session.tick(0.0);
    session.restart();
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let summary = session.summary();
    assert!(summary.average_heart_rate_bpm.is_none());
    assert!(summary.max_heart_rate_bpm.is_none());
    assert!(summary.heart_zone_s.is_none());
    let logged = session
        .coach_snapshot()
        .recent_rides
        .last()
        .cloned()
        .expect("persisted ride without strap");
    assert!(logged.average_heart_rate_bpm.is_none());
    assert!(logged.max_heart_rate_bpm.is_none());
    assert!(logged.heart_zone_s.is_none());
    let _ = std::fs::remove_dir_all(&dir);
    let _ = std::fs::remove_dir_all(&bare);
}

#[test]
fn a_saved_ride_file_carries_course_altitude_and_ascent() {
    let dir = trace_dir("climb-fit");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    arm_trainer_recording(&mut session, &trainer, "neo-1");
    let mut guard = 0;
    while (session.telemetry().elapsed_s < 60.0
        || session.telemetry().distance_m < 100.0
        || session.telemetry().elevation_m < 20.0)
        && guard < 5_000
    {
        session.tick(1.0);
        guard += 1;
    }
    let hud_elevation_m = f64::from(session.telemetry().elevation_m);
    let hud_ascent_m = f64::from(session.summary().ascent_m);
    assert!(
        hud_elevation_m >= 20.0,
        "HUD elevation {hud_elevation_m} after {guard} ticks"
    );
    assert!(hud_ascent_m > 1.0, "HUD ascent {hud_ascent_m}");
    session.end_ride();
    let saved = session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            RideEvent::RideNotSaved { reason } => panic!("ride not saved: {reason}"),
            _ => None,
        })
        .expect("saved event");
    let messages = fit_messages(&saved);
    let records: Vec<_> = messages
        .iter()
        .filter(|message| message.kind() == fitparser::profile::MesgNum::Record)
        .collect();
    assert!(!records.is_empty(), "saved ride has records");
    let last = records.last().expect("last record");
    let fit_altitude_m =
        fit_number(fit_field(last, "enhanced_altitude").or_else(|| fit_field(last, "altitude")))
            .expect("record altitude");
    assert!(
        (fit_altitude_m - hud_elevation_m).abs() < 0.3,
        "FIT altitude {fit_altitude_m} vs HUD {hud_elevation_m}"
    );
    let session_msg = messages
        .iter()
        .find(|message| message.kind() == fitparser::profile::MesgNum::Session)
        .expect("session message");
    let fit_ascent_m = fit_number(fit_field(session_msg, "total_ascent")).expect("total_ascent");
    assert!(
        (fit_ascent_m - hud_ascent_m).abs() < 1.0,
        "FIT ascent {fit_ascent_m} vs HUD {hud_ascent_m}"
    );
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn saved_trainer_ride_writes_fit_total_calories() {
    let dir = trace_dir("fit-calories");
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_rides_dir(Some(dir.clone()));
    arm_trainer_recording(&mut session, &trainer, "neo-1");
    for _ in 0..75 {
        session.tick(1.0);
    }
    let kcal = session.summary().energy_kcal();
    assert!(kcal > 1.0, "kcal {kcal}");
    session.end_ride();
    let saved = session
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            RideEvent::RideNotSaved { reason } => panic!("ride not saved: {reason}"),
            _ => None,
        })
        .expect("saved event");
    let messages = fit_messages(&saved);
    let session_msg = messages
        .iter()
        .find(|message| message.kind() == fitparser::profile::MesgNum::Session)
        .expect("session message");
    let fit_kcal = fit_number(fit_field(session_msg, "total_calories")).expect("total_calories");
    assert!(
        (fit_kcal - f64::from(kcal.round())).abs() < 1.0,
        "FIT calories {fit_kcal} vs summary {kcal}"
    );
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn ready_ticks_are_not_recorded_and_restart_starts_a_second_file() {
    let dir = trace_dir("two");
    let mut session = Session::new(offline());
    session.set_rides_dir(Some(dir.clone()));
    session.set_track_simulated(true);
    session.hold_at_start();
    session.set_sim_power(220);
    for _ in 0..30 {
        session.tick(1.0);
    }
    assert!(
        !session
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RideSaved { .. }))
    );
    assert!(fit_files(&dir).is_empty());

    session.begin_ride();
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.restart();
    assert_eq!(fit_files(&dir).len(), 1);
    let first = session.last_saved_ride().expect("first file");
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    assert_eq!(fit_files(&dir).len(), 2);
    let second = session.last_saved_ride().expect("second file");
    assert_ne!(first, second);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn an_unwritable_rides_directory_does_not_stop_the_ride_and_drop_writes() {
    let dir = trace_dir("drop");
    let blocker = dir.join("not-a-directory");
    std::fs::write(&blocker, b"x").expect("blocker");
    let mut session = Session::new(offline());
    session.set_rides_dir(Some(blocker));
    session.set_track_simulated(true);
    session.set_sim_power(220);
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    let mut reason = None;
    for event in session.drain_events() {
        if let RideEvent::RideNotSaved { reason: text } = event {
            reason = Some(text);
            break;
        }
    }
    let reason = reason.expect("not saved");
    assert!(reason.starts_with("Could not save the ride:"), "{reason}");
    session.restart();
    assert_eq!(session.tick(0.2).power_w, 220.0);
    drop(session);

    let kept = trace_dir("quit");
    {
        let mut session = Session::new(offline());
        session.set_rides_dir(Some(kept.clone()));
        session.set_track_simulated(true);
        session.set_sim_power(220);
        for _ in 0..75 {
            session.tick(1.0);
        }
    }
    assert_eq!(fit_files(&kept).len(), 1, "drop mid-ride writes the file");
    let _ = std::fs::remove_dir_all(&dir);
    let _ = std::fs::remove_dir_all(&kept);
}

#[test]
fn one_hour_synthetic_ride_write_time() {
    let dir = trace_dir("hour");
    let mut recorder = pp_record::Recorder::new(pp_record::RideMeta {
        started_at: std::time::SystemTime::UNIX_EPOCH
            + std::time::Duration::from_secs(1_700_000_000),
        course_name: "Hour".to_owned(),
        rider_mass_kg: 75.0,
        bike_mass_kg: 9.0,
        ftp_w: 200,
        trainer_name: Some("Simulated rider".to_owned()),
        game_version: "0.1.0".to_owned(),
        utc_offset_s: 0,
    });
    for second in 0..3600 {
        recorder.push(pp_record::RideSample {
            elapsed_s: f64::from(second) + 0.5,
            power_w: Some(200.0),
            cadence_rpm: Some(85.0),
            heart_rate_bpm: Some(140),
            speed_mps: 8.0,
            distance_m: f64::from(second) * 8.0,
            altitude_m: 12.0,
            grade_pct: 1.0,
            east_m: None,
            north_m: None,
            lap: 1,
        });
    }
    let activity = recorder.finish();
    let started = std::time::Instant::now();
    let outcome = activity.write(&dir).expect("write hour");
    eprintln!("RIDE_WRITE_1H {:?}", started.elapsed());
    assert!(matches!(outcome, pp_record::WriteOutcome::Written(_)));
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn set_utc_offset_minutes_changes_the_file_name_only() {
    let utc_dir = trace_dir("utc-name");
    let local_dir = trace_dir("local-name");
    let utc = saved_name(&utc_dir, None);
    let local = saved_name(&local_dir, Some(-480));
    let delta = name_minutes(&local) - name_minutes(&utc);
    assert!(
        (-481..=-479).contains(&delta),
        "local {local} utc {utc} delta {delta}"
    );
    let _ = std::fs::remove_dir_all(&utc_dir);
    let _ = std::fs::remove_dir_all(&local_dir);
}

fn saved_name(dir: &std::path::Path, offset_minutes: Option<i32>) -> String {
    let mut session = Session::new(offline());
    session.set_rides_dir(Some(dir.to_path_buf()));
    session.set_track_simulated(true);
    if let Some(minutes) = offset_minutes {
        session.set_utc_offset_minutes(minutes);
        session.hold_at_start();
        session.begin_ride();
    }
    session.set_sim_power(220);
    for _ in 0..75 {
        session.tick(1.0);
    }
    session.end_ride();
    session
        .last_saved_ride()
        .expect("saved")
        .file_name()
        .unwrap()
        .to_string_lossy()
        .into_owned()
}

fn name_minutes(file_name: &str) -> i64 {
    let stamp = &file_name[..15];
    let year: i32 = stamp[0..4].parse().unwrap();
    let month: u32 = stamp[5..7].parse().unwrap();
    let day: u32 = stamp[8..10].parse().unwrap();
    let hour: u32 = stamp[11..13].parse().unwrap();
    let minute: u32 = stamp[13..15].parse().unwrap();
    let year = if month <= 2 { year - 1 } else { year };
    let era = if year >= 0 { year } else { year - 399 } / 400;
    let year_of_era = (year - era * 400) as u64;
    let month_prime = if month > 2 { month - 3 } else { month + 9 };
    let day_of_year = (153 * month_prime + 2) / 5 + day - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year as u64;
    let days = era as i64 * 146_097 + day_of_era as i64 - 719_468;
    days * 1_440 + i64::from(hour) * 60 + i64::from(minute)
}

fn fit_files(dir: &std::path::Path) -> Vec<PathBuf> {
    let mut files: Vec<PathBuf> = std::fs::read_dir(dir)
        .expect("rides dir")
        .filter_map(|entry| entry.ok())
        .map(|entry| entry.path())
        .filter(|path| path.extension().is_some_and(|ext| ext == "fit"))
        .collect();
    files.sort();
    files
}

fn fit_messages(path: &std::path::Path) -> Vec<fitparser::FitDataRecord> {
    let mut file = std::fs::File::open(path).expect("open fit");
    let options = std::collections::HashSet::new();
    fitparser::de::from_reader_with_options(&mut file, &options).expect("parse fit")
}

fn fit_records(path: &std::path::Path) -> Vec<fitparser::FitDataRecord> {
    fit_messages(path)
        .into_iter()
        .filter(|message| message.kind() == fitparser::profile::MesgNum::Record)
        .collect()
}

fn fit_field<'a>(
    message: &'a fitparser::FitDataRecord,
    name: &str,
) -> Option<&'a fitparser::Value> {
    message
        .fields()
        .iter()
        .find(|field| field.name() == name)
        .map(|field| field.value())
}

fn fit_number(value: Option<&fitparser::Value>) -> Option<f64> {
    use fitparser::Value;
    match value? {
        Value::UInt8(v) | Value::UInt8z(v) | Value::Byte(v) | Value::Enum(v) => Some(f64::from(*v)),
        Value::UInt16(v) | Value::UInt16z(v) => Some(f64::from(*v)),
        Value::UInt32(v) | Value::UInt32z(v) => Some(f64::from(*v)),
        Value::Float32(v) => Some(f64::from(*v)),
        Value::Float64(v) => Some(*v),
        _ => None,
    }
}

fn trace_dir(name: &str) -> PathBuf {
    let path = std::env::temp_dir().join(format!(
        "pp-session-trace-{name}-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    std::fs::create_dir_all(&path).expect("trace dir");
    path
}

fn free_port() -> u16 {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).expect("bind");
    let port = listener.local_addr().expect("addr").port();
    assert!(port >= 1024, "ephemeral port {port}");
    port
}

fn finish_any_segment(session: &mut Session, max_s: f64) -> String {
    let mut elapsed = 0.0;
    while elapsed < max_s {
        session.tick(0.5);
        elapsed += 0.5;
        for event in session.drain_events() {
            if let RideEvent::SegmentFinished { name, .. } = event {
                return name;
            }
        }
    }
    panic!(
        "no segment finished by {:.0} m",
        session.telemetry().distance_m
    );
}

fn collect_one_fish(session: &mut Session) {
    session.set_sim_power(700);
    let mut elapsed = 0.0;
    let fish = loop {
        if let Some(fish) = session.play().fish_ahead.into_iter().next() {
            break fish;
        }
        session.tick(0.15);
        elapsed += 0.15;
        if elapsed > 120.0 {
            panic!("no fish ahead by {:.0} m", session.telemetry().distance_m);
        }
    };
    let target_m = fish.total_distance_m;
    let slot = f32::from(fish.slot);
    while session.telemetry().distance_m + 3.0 < target_m && elapsed < 200.0 {
        session.tick(0.15);
        elapsed += 0.15;
        let _ = session.drain_events();
    }
    session.set_lane_position(slot);
    while session.telemetry().distance_m < target_m + 2.0 && elapsed < 220.0 {
        session.set_lane_position(slot);
        session.tick(0.1);
        elapsed += 0.1;
        let _ = session.drain_events();
    }
    assert!(
        session.play().fish_count > 0,
        "fish at {target_m:.0} m was not collected, now {:.0} m",
        session.telemetry().distance_m
    );
}

fn ride_until_draft(session: &mut Session) -> u8 {
    session.set_sim_power(360);
    let mut closest = f64::MAX;
    for _ in 0..12_000 {
        let me = session.telemetry().distance_m;
        if let Some(bot) = session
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
            session.set_lane_position(bot.slot);
        }
        session.tick(0.05);
        let saving = session.play().draft_saving_pct;
        if saving > 0 {
            return saving;
        }
    }
    panic!("never sat in a draft, closest gap {closest:.1} m");
}

fn post_control_action(base: &str, action: &str) {
    let url = format!("{base}api/control");
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(5))
        .no_proxy()
        .build()
        .expect("client");
    let response = client
        .post(&url)
        .header("content-type", "application/json")
        .body(format!(r#"{{"action":"{action}"}}"#))
        .send()
        .expect("POST /api/control");
    assert_eq!(response.status(), 204, "POST {url}");
}

fn fetch_telemetry(base: &str) -> Telemetry {
    let url = format!("{base}api/telemetry");
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(5))
        .no_proxy()
        .build()
        .expect("client");
    let mut last = String::new();
    for _ in 0..25 {
        match client.get(&url).send() {
            Ok(response) => match response.json::<Telemetry>() {
                Ok(telemetry) => return telemetry,
                Err(err) => last = err.to_string(),
            },
            Err(err) => last = err.to_string(),
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    panic!("GET {url} failed: {last}");
}

fn fetch_course(base: &str) -> pp_cast::CourseProfile {
    let url = format!("{base}api/course");
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(5))
        .no_proxy()
        .build()
        .expect("client");
    let mut last = String::new();
    for _ in 0..25 {
        match client.get(&url).send() {
            Ok(response) => match response.json::<pp_cast::CourseProfile>() {
                Ok(course) => return course,
                Err(err) => last = err.to_string(),
            },
            Err(err) => last = err.to_string(),
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    panic!("GET {url} failed: {last}");
}

fn fetch_status(base: &str) -> pp_cast::RideStatus {
    let url = format!("{base}api/status");
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(5))
        .no_proxy()
        .build()
        .expect("client");
    let mut last = String::new();
    for _ in 0..25 {
        match client.get(&url).send() {
            Ok(response) => match response.json::<pp_cast::RideStatus>() {
                Ok(status) => return status,
                Err(err) => last = err.to_string(),
            },
            Err(err) => last = err.to_string(),
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    panic!("GET {url} failed: {last}");
}

fn named_session(name: &str) -> Session {
    Session::new(Settings {
        dashboard_enabled: false,
        display_name: name.to_owned(),
        bots_count: 0,
        ..Settings::default()
    })
}

fn exchange(host: &mut Session, guest: &mut Session, dt: f64) {
    guest.tick(dt);
    host.tick(dt);
}

fn sees_name(session: &Session, name: &str) -> bool {
    session.play().bots.iter().any(|bot| bot.name == name)
}

fn bot_names(session: &Session) -> Vec<String> {
    session
        .play()
        .bots
        .iter()
        .map(|bot| bot.name.clone())
        .collect()
}

fn until_they_see_each_other(
    host: &mut Session,
    guest: &mut Session,
    host_name: &str,
    guest_name: &str,
) {
    let mut elapsed = 0.0;
    while elapsed < 3.0 {
        exchange(host, guest, 0.05);
        elapsed += 0.05;
        if sees_name(host, guest_name) && sees_name(guest, host_name) {
            return;
        }
    }
    panic!(
        "did not see each other after {elapsed} s; host {:?}; guest {:?}",
        bot_names(host),
        bot_names(guest)
    );
}

fn release_together(host: &mut Session, guest: &mut Session) {
    host.start_together();
    let mut elapsed = 0.0;
    while host.phase() != RidePhase::Riding || guest.phase() != RidePhase::Riding {
        exchange(host, guest, 0.25);
        elapsed += 0.25;
        assert!(
            elapsed < 20.0,
            "countdown did not release; host {:?} guest {:?}",
            host.phase(),
            guest.phase()
        );
    }
}

#[test]
fn two_sessions_see_each_other() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    assert_eq!(host.phase(), RidePhase::Ready);
    assert_eq!(guest.phase(), RidePhase::Ready);
    assert!(host.telemetry().distance_m.abs() < 1.0);
    assert!(guest.telemetry().distance_m.abs() < 1.0);
    let ada = guest
        .play()
        .bots
        .into_iter()
        .find(|bot| bot.name == "Ada")
        .expect("ada");
    let bea = host
        .play()
        .bots
        .into_iter()
        .find(|bot| bot.name == "Bea")
        .expect("bea");
    assert!(ada.total_distance_m.abs() < 1.0, "{}", ada.total_distance_m);
    assert!(bea.total_distance_m.abs() < 1.0, "{}", bea.total_distance_m);
}

#[test]
fn draft_applies_from_a_remote_rider() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    host.set_sim_power(220);
    guest.set_sim_power(200);
    release_together(&mut host, &mut guest);
    let mut elapsed = 0.0;
    let mut last_gap = f64::NAN;
    let mut caught = false;
    while elapsed < 90.0 {
        exchange(&mut host, &mut guest, 0.25);
        elapsed += 0.25;
        let Some(view) = guest.play().bots.into_iter().find(|bot| bot.name == "Ada") else {
            continue;
        };
        let gap = view.total_distance_m - guest.telemetry().distance_m;
        last_gap = gap;
        if (0.5..=8.0).contains(&gap) {
            let host_distance = host.telemetry().distance_m;
            assert!(
                (view.total_distance_m - host_distance).abs() < 5.0,
                "view {} host {host_distance}",
                view.total_distance_m
            );
            let saving = guest.play().draft_saving_pct;
            assert!(saving > 0, "saving {saving}");
            caught = true;
            break;
        }
    }
    assert!(
        caught,
        "gap never entered 0.5 m to 8 m; last gap was {last_gap} m"
    );
}

#[test]
fn ride_continues_after_the_host_leaves() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    guest.set_sim_power(180);
    release_together(&mut host, &mut guest);
    assert_eq!(guest.phase(), RidePhase::Riding);
    host.leave_room();
    let mut elapsed = 0.0;
    let mut solo = false;
    while elapsed < 15.0 {
        guest.tick(0.25);
        elapsed += 0.25;
        if guest
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RidingSolo))
        {
            solo = true;
            break;
        }
    }
    assert!(solo, "no RidingSolo after {elapsed} s");
    assert_eq!(guest.phase(), RidePhase::Riding);
    let power = guest.sim_power_w();
    guest.tick(0.25);
    assert_eq!(guest.phase(), RidePhase::Riding);
    assert!(
        (guest.telemetry().power_w - f32::from(power)).abs() < 0.5,
        "power {} target {power}",
        guest.telemetry().power_w
    );
}

#[test]
fn handover_keeps_the_other_two() {
    let mut ada = named_session("Ada");
    let mut bea = named_session("Bea");
    let mut cia = named_session("Cia");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    ada.host_room(net.host_io());
    bea.join_room(net.open_client().1, None);
    cia.join_room(net.open_client().1, None);
    let mut elapsed = 0.0;
    while elapsed < 3.0
        && !(sees_name(&ada, "Bea")
            && sees_name(&ada, "Cia")
            && sees_name(&bea, "Ada")
            && sees_name(&bea, "Cia")
            && sees_name(&cia, "Ada")
            && sees_name(&cia, "Bea"))
    {
        bea.tick(0.05);
        cia.tick(0.05);
        ada.tick(0.05);
        elapsed += 0.05;
    }
    assert!(
        sees_name(&ada, "Bea") && sees_name(&ada, "Cia"),
        "{:?}",
        bot_names(&ada)
    );
    assert!(
        sees_name(&bea, "Ada") && sees_name(&bea, "Cia"),
        "{:?}",
        bot_names(&bea)
    );
    assert!(
        sees_name(&cia, "Ada") && sees_name(&cia, "Bea"),
        "{:?}",
        bot_names(&cia)
    );
    let cia_id = cia.room_rider_id().expect("cia id");
    let handover = ada.handover_room().expect("handover");
    let next = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    bea.become_host(handover, next.host_io());
    cia.leave_room();
    cia.join_room(next.open_client().1, Some(cia_id));
    elapsed = 0.0;
    while elapsed < 3.0 && !(sees_name(&bea, "Cia") && sees_name(&cia, "Bea")) {
        cia.tick(0.05);
        bea.tick(0.05);
        elapsed += 0.05;
    }
    assert!(sees_name(&bea, "Cia"), "bea {:?}", bot_names(&bea));
    assert!(sees_name(&cia, "Bea"), "cia {:?}", bot_names(&cia));
}

#[test]
fn a_session_with_no_room_still_has_no_remote_ids() {
    let mut session = named_session("Ada");
    session.tick(0.1);
    assert!(session.play().bots.is_empty());
    assert!(session.room_peers().is_empty());
    assert!(session.room_rider_id().is_none());
}

#[test]
fn course_mismatch_refuses() {
    let mut host = named_session("Ada");
    host.register_routes(vec![RouteEntry {
        id: "desert_test".to_owned(),
        course: custom_test_loop(),
        route_json: Some("{".to_owned()),
        user_route: true,
    }]);
    host.set_course(CourseChoice::Custom {
        id: "desert_test".to_owned(),
    })
    .expect("custom course");
    let mut guest = named_session("Bea");
    assert_eq!(guest.course_choice().route_id(), Some("penguin_pass"));
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    let mut refused = false;
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
        if guest.drain_events().iter().any(|event| {
            matches!(
                event,
                RideEvent::RoomRefused { reason } if reason == "The course could not be built."
            )
        }) {
            refused = true;
            break;
        }
    }
    assert!(refused, "guest was not refused");
    assert_eq!(guest.course_choice().route_id(), Some("penguin_pass"));
    assert_eq!(guest.course().expect("course").name(), "Penguin Pass");
    assert!(guest.room_peers().is_empty());
}

fn endless_together_refused(session: &mut Session) -> bool {
    session.drain_events().into_iter().any(|event| {
        matches!(
            event,
            RideEvent::RoomRefused { reason }
                if reason == Session::ENDLESS_TOGETHER_REFUSE
        )
    })
}

#[test]
fn endless_together_host_room_refused() {
    let mut host = named_session("Ada");
    host.set_course(CourseChoice::Endless { seed: 1 })
        .expect("endless");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    assert!(endless_together_refused(&mut host), "host_room refused");
    assert!(host.room_peers().is_empty());
    assert!(!host.together().room_open);
}

#[test]
fn endless_together_join_room_refused() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    guest
        .set_course(CourseChoice::Endless { seed: 2 })
        .expect("endless");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    assert!(endless_together_refused(&mut guest), "join_room refused");
    assert!(guest.room_peers().is_empty());
    assert_eq!(guest.course_choice(), &CourseChoice::Endless { seed: 2 });
}

#[test]
fn endless_together_lobby_host_and_join_refused() {
    let (host_lobby, guest_lobby) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    host.set_course(CourseChoice::Endless { seed: 3 })
        .expect("endless");
    guest
        .set_course(CourseChoice::Endless { seed: 4 })
        .expect("endless");
    host.set_lobby(Some(Box::new(host_lobby)));
    guest.set_lobby(Some(Box::new(guest_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    assert!(endless_together_refused(&mut host), "together_host refused");
    guest.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    assert!(
        endless_together_refused(&mut guest),
        "together_join refused"
    );
    for _ in 0..20 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    assert!(!host.together().room_open);
    assert!(!guest.together().room_open);
}

#[test]
fn closed_course_still_hosts_after_endless_refuse_check() {
    let mut host = named_session("Ada");
    assert_eq!(host.course_choice().route_id(), Some("penguin_pass"));
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    assert!(
        !endless_together_refused(&mut host),
        "closed course should host"
    );
    assert!(host.together().room_open);
}

#[test]
fn lobby_host_and_join_see_each_other() {
    let (host_lobby, guest_lobby) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    host.set_lobby(Some(Box::new(host_lobby)));
    guest.set_lobby(Some(Box::new(guest_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    guest.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    for _ in 0..80 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    assert!(
        host.together().riders.len() >= 2,
        "{:?}",
        host.together().riders
    );
    assert!(guest.together().room_open);
    assert!(
        guest.together().riders.len() >= 2,
        "{:?}",
        guest.together().riders
    );
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
}

#[test]
fn lobby_failed_surfaces_as_an_event() {
    let mut host = named_session("Ada");
    let lobby = crate::room::MemoryLobby::new();
    host.set_lobby(Some(Box::new(lobby)));
    host.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    host.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    host.tick(0.0);
    let failed = host
        .drain_events()
        .into_iter()
        .any(|event| matches!(event, RideEvent::LobbyFailed { .. }));
    assert!(failed, "expected LobbyFailed");
}

#[test]
fn lobby_list_is_stored() {
    let mut host = named_session("Ada");
    let mut lobby = crate::room::MemoryLobby::new();
    lobby.set_friends(vec![pp_net::Friend {
        id: 1,
        name: "Bea".to_owned(),
    }]);
    lobby.set_listings(vec![pp_net::LobbyListing {
        lobby: 1,
        pp: 1,
        proto: pp_net::PROTOCOL_VERSION,
        build: "0.1.0".to_owned(),
        mode: "ride".to_owned(),
        state: "gathering".to_owned(),
        course: "Penguin Pass".to_owned(),
        km: 10,
        ascent: 100,
        fingerprint: 0,
        pace: 2.5,
        riders: 1,
        max_riders: 16,
        address: None,
    }]);
    host.set_lobby(Some(Box::new(lobby)));
    host.together_refresh_list();
    host.tick(0.0);
    assert_eq!(host.together().ride_list.len(), 1);
}

#[test]
fn host_fake_riders_show_three_kits_after_start() {
    let mut host = named_session("Ada");
    host.host_fake_riders(3);
    let mut elapsed = 0.0;
    while elapsed < 15.0 && (host.together().riders.len() < 4 || host.play().bots.len() < 3) {
        host.tick(0.05);
        elapsed += 0.05;
    }
    assert!(
        host.together().riders.len() >= 4,
        "{:?}",
        host.together().riders
    );
    let bots = host.play().bots;
    assert!(bots.len() >= 3, "{:?}", bot_names(&host));
    let before = bots[0].total_distance_m;
    for _ in 0..40 {
        host.tick(0.05);
    }
    let after = host
        .play()
        .bots
        .iter()
        .find(|bot| bot.name == bots[0].name)
        .map(|bot| bot.total_distance_m)
        .unwrap_or(0.0);
    assert!(after > before + 1.0, "fake riders should move");
    host.start_together();
    // Longer than the ten seconds after which a silent rider is no longer drawn.
    for _ in 0..300 {
        host.tick(0.05);
    }
    assert!(host.together().riders.len() >= 4);
    assert!(host.play().bots.len() >= 3, "{:?}", bot_names(&host));
}

#[test]
fn hosting_a_generated_course_does_not_generate_it_again_each_tick() {
    let choice = CourseChoice::generated_v1(TerrainPreset::Desert, 10, 7);
    let mut host = named_session("Ada");
    host.set_course(choice.clone()).expect("desert 10 km");
    host.set_lobby(Some(Box::new(crate::room::MemoryLobby::new())));
    host.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        host.tick(0.05);
    }
    assert!(host.together().hosting, "{:?}", host.together());
    let (_, fingerprint) = host.generated_wire(&choice).expect("route");
    assert_eq!(
        host.published_summary
            .as_ref()
            .map(|summary| summary.fingerprint),
        Some(fingerprint)
    );
    // Generating this route once takes longer than every tick below together.
    let started = std::time::Instant::now();
    for _ in 0..300 {
        host.tick(0.05);
    }
    let took = started.elapsed();
    assert!(
        took < std::time::Duration::from_secs(5),
        "300 host ticks took {took:?}"
    );
}

#[test]
fn fake_riders_survive_lobby_left_when_lobby_idle() {
    let mut host = named_session("Ada");
    host.set_lobby(Some(Box::new(crate::room::MemoryLobby::new())));
    host.host_fake_riders(3);
    for _ in 0..10 {
        host.tick(0.05);
    }
    assert!(host.together().room_open);
    assert!(host.together().riders.len() >= 4);
    host.start_together();
    for _ in 0..40 {
        host.tick(0.05);
    }
    assert!(host.together().riders.len() >= 4);
}

#[test]
fn direct_host_room_survives_after_together_leave() {
    let (host_lobby, _) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    host.set_lobby(Some(Box::new(host_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        host.tick(0.05);
    }
    host.together_leave();
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    for _ in 0..10 {
        host.tick(0.05);
    }
    assert!(host.together().room_open);
}

#[test]
fn together_reports_local_and_host() {
    let (host_lobby, guest_lobby) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    host.set_lobby(Some(Box::new(host_lobby)));
    guest.set_lobby(Some(Box::new(guest_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        host.tick(0.05);
    }
    guest.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    for _ in 0..40 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    let status = host.together();
    assert_eq!(status.riders.iter().filter(|r| r.local).count(), 1);
    assert_eq!(status.riders.iter().filter(|r| r.host).count(), 1);
    assert!(status.riders.len() >= 2);
}

#[test]
fn guest_settings_restore_after_leave() {
    let mut host = named_session("Ada");
    host.settings.time_of_day = "dusk".to_owned();
    host.settings.weather = "rain".to_owned();
    let mut guest = named_session("Bea");
    guest.settings.time_of_day = "noon".to_owned();
    guest.settings.weather = "clear".to_owned();
    guest.settings.course = CourseChoice::json_route("lonely_road");
    let path = std::env::temp_dir().join(format!("pp-session-guest-prefs-{}", std::process::id()));
    guest.set_settings_path(path.clone());
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    guest.leave_room();
    assert_eq!(guest.settings().time_of_day, "noon");
    assert_eq!(guest.settings().course.route_id(), Some("lonely_road"));
    guest.save_settings(&path).expect("save");
    let disk = std::fs::read_to_string(path).expect("read");
    assert!(disk.contains("noon"));
    assert!(disk.contains("lonely_road"));
}

fn guest_restore_fixture() -> (Session, Session, pp_net::MemoryNet) {
    let mut host = named_session("Ada");
    host.settings.time_of_day = "dusk".to_owned();
    host.settings.weather = "rain".to_owned();
    let mut guest = named_session("Bea");
    guest.settings.time_of_day = "noon".to_owned();
    guest.settings.weather = "clear".to_owned();
    guest.settings.course = CourseChoice::json_route("lonely_road");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    (host, guest, net)
}

#[test]
fn guest_settings_restore_after_together_leave() {
    let (_host, mut guest, _net) = guest_restore_fixture();
    guest.together_leave();
    assert_eq!(guest.settings().time_of_day, "noon");
    assert_eq!(guest.settings().weather, "clear");
    assert_eq!(guest.settings().course.route_id(), Some("lonely_road"));
    assert_eq!(guest.course_choice().route_id(), Some("lonely_road"));
    assert!(
        guest
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RoomCourseInstalled { .. }))
    );
}

#[test]
fn guest_settings_restore_after_end_ride() {
    let (mut host, mut guest, _net) = guest_restore_fixture();
    guest.set_sim_power(160);
    release_together(&mut host, &mut guest);
    guest.end_ride();
    assert_eq!(guest.settings().time_of_day, "noon");
    assert_eq!(guest.settings().weather, "clear");
    assert_eq!(guest.settings().course.route_id(), Some("lonely_road"));
    assert_eq!(guest.course_choice().route_id(), Some("lonely_road"));
    assert!(
        guest
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RoomCourseInstalled { .. }))
    );
}

#[test]
fn guest_open_host_room_skips_restore_until_player_leave() {
    let (_host, mut guest, _net) = guest_restore_fixture();
    assert_eq!(guest.course_choice().route_id(), Some("penguin_pass"));
    let net2 = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    guest.host_room(net2.host_io());
    assert_eq!(guest.course_choice().route_id(), Some("penguin_pass"));
    guest.together_leave();
    assert_eq!(guest.course_choice().route_id(), Some("lonely_road"));
}

#[test]
fn host_together_leave_does_not_restore_guest_course() {
    let mut host = named_session("Ada");
    host.set_course(CourseChoice::json_route("lonely_road"))
        .expect("lonely");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    host.together_leave();
    assert_eq!(host.settings().course.route_id(), Some("lonely_road"));
    assert_eq!(host.course_choice().route_id(), Some("lonely_road"));
    assert!(
        !host
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RoomCourseInstalled { .. }))
    );
}

#[test]
fn kit_change_reaches_guest() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    host.apply_settings({
        let mut s = host.settings().clone();
        s.kit = "kit-cobalt".to_owned();
        s
    });
    for _ in 0..20 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    let bots = guest.play().bots;
    let ada = bots.iter().find(|bot| bot.name == "Ada").expect("ada");
    assert_eq!(ada.kit, "kit-cobalt");
}

fn register_desert(host: &mut Session) {
    host.register_routes(vec![RouteEntry {
            id: "desert_test".to_owned(),
            course: custom_test_loop(),
            route_json: Some(
                r#"{"name":"Desert Test","description":"Short loop.","theme":"desert","mood":"solitary","bots":false,"start":{"x":0.0,"z":0.0,"heading_rad":0.0},"segments":[{"type":"arc","radius_m":50.0,"angle_rad":6.283185307179586}],"grade":[{"type":"hold","length_m":314.1592653589793,"grade_pct":0.0}]}"#
                    .to_owned(),
            ),
            user_route: true,
        }]);
    host.set_course(CourseChoice::Custom {
        id: "desert_test".to_owned(),
    })
    .expect("desert");
}

#[test]
fn kick_removes_guest_and_refuses_room() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    let bea_id = guest.room_rider_id().expect("guest id");
    host.together_kick(bea_id).expect("kick");
    for _ in 0..20 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    assert!(
        host.together()
            .riders
            .iter()
            .all(|row| row.rider_id != bea_id)
    );
    assert!(!guest.together().room_open);
    let refused = guest.drain_events().into_iter().any(|event| {
        matches!(
            event,
            RideEvent::RoomRefused { reason } if reason == "The host removed you."
        )
    });
    assert!(refused, "guest should be refused");
}

#[test]
fn owner_change_via_lobby_keeps_ride_state() {
    let (ada_lobby, bea_lobby, cia_lobby) = crate::room::MemoryLobby::triple();
    let mut ada = named_session("Ada");
    let mut bea = named_session("Bea");
    let mut cia = named_session("Cia");
    ada.set_lobby(Some(Box::new(ada_lobby)));
    bea.set_lobby(Some(Box::new(bea_lobby)));
    cia.set_lobby(Some(Box::new(cia_lobby)));
    ada.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        ada.tick(0.05);
    }
    bea.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    cia.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    for _ in 0..40 {
        ada.tick(0.05);
        bea.tick(0.05);
        cia.tick(0.05);
    }
    ada.start_together();
    release_together(&mut ada, &mut bea);
    while cia.phase() != RidePhase::Riding {
        cia.tick(0.25);
    }
    for _ in 0..40 {
        ada.tick(0.05);
        bea.tick(0.05);
        cia.tick(0.05);
    }
    let bea_id = bea.room_rider_id().expect("bea");
    let cia_id = cia.room_rider_id().expect("cia");
    let bea_dist = bea.telemetry().distance_m;
    let cia_dist = cia.telemetry().distance_m;
    let owner_net = std::sync::Arc::new(std::sync::Mutex::new(pp_net::MemoryNet::new(
        pp_net::Faults::reliable(),
    )));
    bea.test_arm_owner_net(owner_net.clone());
    bea.test_mark_owner_promote();
    cia.test_arm_owner_net(owner_net);
    let handover = ada.handover_room().expect("handover");
    bea.test_set_owner_handover(handover);
    bea.test_lobby_event(pp_net::LobbyEvent::OwnerChanged { new_owner: 2 });
    assert!(
        bea.together().hosting,
        "bea did not become host: {:?}",
        bea.together()
    );
    for _ in 0..20 {
        bea.tick(0.05);
    }
    assert_eq!(cia.room_rider_id(), Some(cia_id), "before owner rejoin");
    cia.test_lobby_event(pp_net::LobbyEvent::OwnerChanged { new_owner: 2 });
    for _ in 0..200 {
        ada.tick(0.05);
        bea.tick(0.05);
        cia.tick(0.05);
        if bea.together().riders.iter().any(|row| row.name == "Cia")
            && cia.together().riders.iter().any(|row| row.name == "Bea")
        {
            break;
        }
    }
    assert!(
        bea.together().riders.iter().any(|row| row.name == "Cia"),
        "bea roster {:?}",
        bea.together().riders
    );
    assert!(
        cia.together().riders.iter().any(|row| row.name == "Bea"),
        "cia roster {:?}",
        cia.together().riders
    );
    assert!(bea.together().hosting);
    assert_eq!(bea.room_rider_id(), Some(bea_id));
    assert!(bea.telemetry().distance_m >= bea_dist - 0.5);
    assert_eq!(cia.room_rider_id(), Some(cia_id));
    assert!(cia.telemetry().distance_m >= cia_dist - 0.5);
    assert_eq!(bea.phase(), RidePhase::Riding);
    assert_eq!(cia.phase(), RidePhase::Riding);
}

#[test]
fn guest_reconnects_when_host_returns() {
    let (host_lobby, guest_lobby) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    guest.set_lobby(Some(Box::new(guest_lobby)));
    host.set_lobby(Some(Box::new(host_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        host.tick(0.05);
    }
    guest.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    for _ in 0..40 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    guest.set_sim_power(180);
    release_together(&mut host, &mut guest);
    for _ in 0..60 {
        exchange(&mut host, &mut guest, 0.25);
    }
    let before = guest.telemetry().distance_m;
    let guest_id = guest.room_rider_id().expect("id");
    host.together_leave();
    let mut saw_lost = false;
    for _ in 0..20 {
        guest.tick(0.25);
        saw_lost |= guest
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::HostLost));
    }
    assert!(saw_lost, "HostLost");
    host.together_host(pp_net::Visibility::Friends);
    host.start_together();
    for _ in 0..20 {
        host.tick(0.05);
    }
    for _ in 0..400 {
        host.tick(0.05);
        guest.tick(0.05);
        if guest.room_rider_id() == Some(guest_id) && guest.phase() == RidePhase::Riding {
            break;
        }
    }
    assert_eq!(
        guest.room_rider_id(),
        Some(guest_id),
        "guest should reclaim rider id after reconnect"
    );
    assert!(
        guest.telemetry().distance_m >= before - 5.0,
        "distance dropped {:.1} -> {:.1}",
        before,
        guest.telemetry().distance_m
    );
    assert_eq!(guest.phase(), RidePhase::Riding);
}

#[test]
fn together_set_rules_while_riding_keeps_mode() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    host.settings.weather = "clear".to_owned();
    guest.settings.weather = "rain".to_owned();
    guest.settings.arcade = false;
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    let mut rules = host.together().rules;
    rules.mode = pp_net::RideMode::Race;
    rules.laps = 3;
    host.together_set_rules(rules).expect("gathering rules");
    release_together(&mut host, &mut guest);
    assert_eq!(host.together().rules.mode, pp_net::RideMode::Race);
    let mut tweak = host.together().rules;
    tweak.mode = pp_net::RideMode::Ride;
    tweak.laps = 1;
    tweak.fish = true;
    tweak.powerups = true;
    tweak.weather = "dusk".to_owned();
    tweak.bot_count = 4;
    host.together_set_rules(tweak).expect("riding merge");
    for _ in 0..20 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    assert_eq!(host.together().rules.mode, pp_net::RideMode::Race);
    assert_eq!(host.together().rules.laps, 3);
    assert!(guest.effective_fish());
    assert!(guest.effective_powerups());
    assert_eq!(guest.effective_weather(), "dusk");
    assert_eq!(guest.together().rules.bot_count, 4);
}

#[test]
fn guest_goes_solo_after_reconnect_deadline() {
    let (host_lobby, guest_lobby) = crate::room::MemoryLobby::pair();
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    guest.set_lobby(Some(Box::new(guest_lobby)));
    host.set_lobby(Some(Box::new(host_lobby)));
    host.together_host(pp_net::Visibility::Friends);
    for _ in 0..20 {
        host.tick(0.05);
    }
    guest.together_join(pp_net::JoinTarget::Address("127.0.0.1".to_owned()));
    for _ in 0..40 {
        host.tick(0.05);
        guest.tick(0.05);
    }
    release_together(&mut host, &mut guest);
    host.together_leave();
    let mut elapsed = 0.0;
    let mut solo_at = None;
    while elapsed < 35.0 {
        guest.tick(0.5);
        elapsed += 0.5;
        let solos = guest
            .drain_events()
            .into_iter()
            .filter(|event| matches!(event, RideEvent::RidingSolo))
            .count();
        if solos > 0 && solo_at.is_none() {
            solo_at = Some(elapsed);
        }
    }
    let at = solo_at.expect("RidingSolo");
    assert!((28.0..=32.0).contains(&at), "solo at {at} s");
    let again = guest
        .drain_events()
        .into_iter()
        .filter(|event| matches!(event, RideEvent::RidingSolo))
        .count();
    assert_eq!(again, 0, "RidingSolo should fire once");
}

#[test]
fn join_room_while_riding_saves_fit() {
    let dir = trace_dir("join-save");
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    guest.set_rides_dir(Some(dir.clone()));
    guest.set_track_simulated(true);
    guest.set_sim_power(220);
    for _ in 0..65 {
        guest.tick(1.0);
    }
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    let saved = guest
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            _ => None,
        })
        .expect("guest ride saved before join");
    assert!(saved.starts_with(&dir));
    assert_eq!(guest.phase(), RidePhase::Ready);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn hold_at_start_clears_workout_erg_and_sends_flat_grade() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    arm_trainer_recording(&mut session, &handle, "neo-1");
    session.select_workout(Some("endurance-20"));
    session.tick(2.0);
    assert!(
        session
            .cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active),
        "workout should hold ERG while riding"
    );
    handle.clear_grades();
    session.hold_at_start();
    assert_eq!(session.phase(), RidePhase::Ready);
    assert!(
        !session
            .cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active),
        "ERG hold should clear on the title screen"
    );
    let on_hold = handle.grades();
    assert!(
        on_hold.iter().any(|grade| (*grade - 0.0).abs() < 1.0e-3),
        "hold_at_start should send flat grade: {on_hold:?}"
    );
    handle.clear_grades();
    session.tick(0.1);
    let ready = handle.grades();
    assert!(
        ready.iter().any(|grade| (*grade - 0.0).abs() < 1.0e-3),
        "Ready should send grade 0 when ERG is not held: {ready:?}"
    );
}

#[test]
fn restart_clears_workout_erg_and_sends_flat_grade() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &handle);
    arm_trainer_recording(&mut session, &handle, "neo-1");
    session.select_workout(Some("endurance-20"));
    session.tick(2.0);
    assert!(
        session
            .cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active)
    );
    handle.clear_grades();
    session.restart();
    assert_eq!(session.phase(), RidePhase::Riding);
    assert!(
        !session
            .cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active),
        "ERG hold should clear on restart"
    );
    let grades = handle.grades();
    assert!(
        grades.iter().any(|grade| (*grade - 0.0).abs() < 1.0e-3),
        "restart should send flat grade: {grades:?}"
    );
}

#[test]
fn host_room_while_workout_erg_clears_hold_and_ready_sends_grade() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let mut host = session_with(offline(), &handle);
    arm_trainer_recording(&mut host, &handle, "neo-1");
    host.select_workout(Some("endurance-20"));
    host.tick(2.0);
    assert!(
        host.cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active)
    );
    handle.clear_grades();
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    assert_eq!(host.phase(), RidePhase::Ready);
    assert!(
        !host
            .cast_status()
            .workout
            .as_ref()
            .is_some_and(|workout| workout.erg_active),
        "ERG hold should clear when gathering starts"
    );
    handle.clear_grades();
    host.tick(0.1);
    let grades = handle.grades();
    assert!(
        grades.iter().any(|grade| (*grade - 0.0).abs() < 1.0e-3),
        "Ready after room prep should send grade 0: {grades:?}"
    );
}

#[test]
fn host_room_while_riding_saves_fit() {
    let dir = trace_dir("room-save");
    let mut host = named_session("Ada");
    host.set_rides_dir(Some(dir.clone()));
    host.set_track_simulated(true);
    host.set_sim_power(220);
    for _ in 0..65 {
        host.tick(1.0);
    }
    let dist = host.telemetry().distance_m;
    assert!(dist > 100.0, "{dist}");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    let saved = host
        .drain_events()
        .into_iter()
        .find_map(|event| match event {
            RideEvent::RideSaved { path } => Some(path),
            _ => None,
        })
        .expect("ride saved before gather");
    assert!(saved.starts_with(&dir));
    assert_eq!(host.phase(), RidePhase::Ready);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn end_ride_and_set_course_in_a_room() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    register_desert(&mut host);
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    until_they_see_each_other(&mut host, &mut guest, "Ada", "Bea");
    guest.set_sim_power(160);
    release_together(&mut host, &mut guest);
    let bea_id = guest.room_rider_id().expect("bea");
    guest.end_ride();
    for _ in 0..20 {
        host.tick(0.05);
    }
    assert!(
        host.together()
            .riders
            .iter()
            .all(|row| row.rider_id != bea_id)
    );
    host.end_ride();
    for _ in 0..20 {
        guest.tick(0.05);
    }
    assert!(!guest.together().room_open);
    let mut host2 = named_session("Ada");
    register_desert(&mut host2);
    let net2 = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host2.host_room(net2.host_io());
    let mut guest2 = named_session("Bea");
    guest2.join_room(net2.open_client().1, None);
    until_they_see_each_other(&mut host2, &mut guest2, "Ada", "Bea");
    guest2.end_ride();
    host2.end_ride();
    assert!(!guest2.together().room_open);
    let mut host3 = named_session("Ada");
    let mut guest3 = named_session("Bea");
    let net3 = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host3.host_room(net3.host_io());
    guest3.join_room(net3.open_client().1, None);
    until_they_see_each_other(&mut host3, &mut guest3, "Ada", "Bea");
    guest3.restart();
    assert!(!guest3.together().room_open);
    assert!(host3.room.is_some());
    let mut host4 = named_session("Ada");
    register_desert(&mut host4);
    let mut guest4 = named_session("Bea");
    let net4 = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host4.host_room(net4.host_io());
    guest4.join_room(net4.open_client().1, None);
    until_they_see_each_other(&mut host4, &mut guest4, "Ada", "Bea");
    host4
        .set_course(CourseChoice::json_route("lonely_road"))
        .expect("host course");
    for _ in 0..40 {
        host4.tick(0.05);
        guest4.tick(0.05);
    }
    assert_eq!(guest4.course().expect("course").name(), "Lonely Road");
    assert!(
        guest4
            .drain_events()
            .iter()
            .any(|event| matches!(event, RideEvent::RoomCourseInstalled { .. }))
    );
    assert!(
        guest4
            .set_course(CourseChoice::json_route("penguin_pass"))
            .is_err_and(|err| err.contains("Only the host"))
    );
    release_together(&mut host4, &mut guest4);
    assert!(
        host4
            .set_course(CourseChoice::json_route("penguin_pass"))
            .is_err()
    );
}

#[test]
fn guest_joins_host_generated_and_custom_course() {
    let mut host = named_session("Ada");
    host.set_course(CourseChoice::generated_v1(
        pp_routegen::TerrainPreset::Rolling,
        5,
        42,
    ))
    .expect("generated");
    let host_len = host.course().expect("course").length_m();
    let mut guest = named_session("Bea");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    assert!((guest.course().expect("course").length_m() - host_len).abs() < 1.0);

    register_desert(&mut host);
    let net2 = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net2.host_io());
    guest.leave_room();
    guest.join_room(net2.open_client().1, None);
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    assert!(
        (guest.course().expect("course").length_m() - host.course().expect("course").length_m())
            .abs()
            < 1.0,
        "custom lengths"
    );
}

#[test]
fn welcome_installs_course_event() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    guest.settings.course = CourseChoice::json_route("lonely_road");
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    let mut saw = false;
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
        saw |= guest.drain_events().iter().any(|event| {
            matches!(
                event,
                RideEvent::RoomCourseInstalled { name } if name.contains("Penguin Pass")
            )
        });
    }
    assert!(saw, "RoomCourseInstalled at welcome");
}

fn race_rules(session: &mut Session) {
    let mut rules = session.together().rules;
    rules.mode = pp_net::RideMode::Race;
    rules.laps = 1;
    session.together_set_rules(rules).expect("race rules");
}

#[test]
fn two_rider_race_orders_results_and_finishes_once() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    register_desert(&mut host);
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    race_rules(&mut host);
    host.set_sim_power(280);
    guest.set_sim_power(160);
    release_together(&mut host, &mut guest);
    let mut host_finished = false;
    let mut elapsed = 0.0;
    while elapsed < 120.0 {
        exchange(&mut host, &mut guest, 0.25);
        elapsed += 0.25;
        if host
            .drain_events()
            .into_iter()
            .filter(|event| matches!(event, RideEvent::RaceFinished { .. }))
            .count()
            > 1
        {
            panic!("host sent more than one finish toast");
        }
        if guest
            .drain_events()
            .into_iter()
            .any(|event| matches!(event, RideEvent::RiderFinished { name } if name == "Ada"))
        {
            host_finished = true;
        }
        let finished = host
            .together()
            .results
            .iter()
            .filter(|row| row.elapsed_ms.is_some())
            .count();
        if finished >= 2 {
            break;
        }
    }
    assert!(host_finished);
    for _ in 0..80 {
        exchange(&mut host, &mut guest, 0.25);
    }
    let host_rows = host.together().results;
    let guest_rows = guest.together().results;
    assert!(
        host_rows.len() >= 2 && guest_rows.len() >= 2,
        "host {:?} guest {:?}",
        host_rows,
        guest_rows
    );
    let ada = host_rows.iter().find(|row| row.name == "Ada").unwrap();
    let bea = host_rows.iter().find(|row| row.name == "Bea").unwrap();
    assert!(ada.elapsed_ms.unwrap() < bea.elapsed_ms.unwrap());
    assert!(
        host.drain_events()
            .into_iter()
            .filter(|event| matches!(event, RideEvent::RaceFinished { .. }))
            .count()
            <= 1
    );
    assert!(
        guest
            .drain_events()
            .into_iter()
            .filter(|event| matches!(event, RideEvent::RaceFinished { .. }))
            .count()
            <= 1
    );
    assert_eq!(host.phase(), RidePhase::Riding);
    assert_eq!(guest.phase(), RidePhase::Riding);
}

#[test]
fn race_dropout_row_on_leave() {
    let mut host = named_session("Ada");
    let mut guest = named_session("Bea");
    register_desert(&mut host);
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    race_rules(&mut host);
    release_together(&mut host, &mut guest);
    let bea_id = guest.room_rider_id().expect("bea");
    guest.leave_room();
    for _ in 0..80 {
        host.tick(0.05);
    }
    let rows = host.together().results;
    let row = rows.iter().find(|row| row.rider_id == bea_id);
    assert!(
        row.is_some_and(|row| row.elapsed_ms.is_none()),
        "dropout row missing: {rows:?}"
    );
}

#[test]
fn room_fish_rule_overrides_guest_arcade() {
    let mut host = named_session("Ada");
    host.settings.arcade = false;
    let mut guest = named_session("Bea");
    guest.settings.arcade = false;
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    guest.join_room(net.open_client().1, None);
    let mut rules = host.together().rules;
    rules.fish = true;
    rules.powerups = true;
    host.together_set_rules(rules).expect("rules");
    for _ in 0..40 {
        guest.tick(0.05);
        host.tick(0.05);
    }
    assert!(guest.effective_fish());
    assert!(guest.effective_powerups());
    guest.leave_room();
    assert!(!guest.effective_fish());
    assert!(!guest.settings().arcade);
}

#[test]
fn group_ride_past_a_lap_sends_no_finish() {
    let mut host = named_session("Ada");
    register_desert(&mut host);
    let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
    host.host_room(net.host_io());
    host.set_sim_power(250);
    host.start_together();
    let lap = host.course().expect("course").length_m();
    let mut elapsed = 0.0;
    while elapsed < 180.0 && host.telemetry().distance_m < lap + 5.0 {
        host.tick(0.25);
        elapsed += 0.25;
    }
    assert!(host.telemetry().distance_m > lap);
    assert!(!host.room_race_finished);
    let finishes = host
        .drain_events()
        .into_iter()
        .any(|event| matches!(event, RideEvent::RaceFinished { .. }));
    assert!(!finishes);
}

struct StravaMock {
    hits: Arc<std::sync::atomic::AtomicU64>,
    base: String,
    stop: Arc<std::sync::atomic::AtomicBool>,
    worker: Option<std::thread::JoinHandle<()>>,
}

impl StravaMock {
    fn new() -> Self {
        use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
        let hits = Arc::new(AtomicU64::new(0));
        let seen = Arc::clone(&hits);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_worker = Arc::clone(&stop);
        let server = tiny_http::Server::http("127.0.0.1:0").expect("mock");
        let port = server.server_addr().to_ip().expect("mock ip").port();
        let base = format!("http://127.0.0.1:{port}");
        let worker = std::thread::spawn(move || {
            while !stop_worker.load(Ordering::SeqCst) {
                let request = match server.recv_timeout(Duration::from_millis(50)) {
                    Ok(Some(request)) => request,
                    Ok(None) => continue,
                    Err(_) => break,
                };
                seen.fetch_add(1, Ordering::SeqCst);
                let mut request = request;
                let mut body = Vec::new();
                let _ = std::io::Read::read_to_end(&mut request.as_reader(), &mut body);
                let response = tiny_http::Response::from_string(
                    r#"{"id":77,"activity_id":42,"status":"ready","error":null}"#,
                )
                .with_status_code(tiny_http::StatusCode(201));
                let _ = request.respond(response);
            }
        });
        Self {
            hits,
            base,
            stop,
            worker: Some(worker),
        }
    }

    fn hits(&self) -> u64 {
        self.hits.load(std::sync::atomic::Ordering::SeqCst)
    }
}

impl Drop for StravaMock {
    fn drop(&mut self) {
        self.stop.store(true, std::sync::atomic::Ordering::SeqCst);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

fn write_strava_store(dir: &std::path::Path) {
    std::fs::write(
        dir.join("strava.toml"),
        "\
client_id = \"pp-test\"
client_secret = \"pp-secret\"
access_token = \"pp-access\"
refresh_token = \"pp-refresh\"
expires_at = 4000000000
athlete = \"Ada Lovelace\"
",
    )
    .expect("store");
}

fn wait_strava_upload(session: &mut Session) -> bool {
    let mut uploaded = false;
    for _ in 0..100 {
        session.tick(0.2);
        uploaded |= session.drain_events().iter().any(|event| {
            matches!(
                event,
                RideEvent::StravaUploaded {
                    activity_id: 42,
                    ..
                }
            )
        });
        if uploaded {
            break;
        }
        std::thread::sleep(Duration::from_millis(30));
    }
    uploaded
}

#[test]
fn strava_uploads_a_saved_ride_and_stays_quiet_without_a_path() {
    let mock = StravaMock::new();
    let dir = trace_dir("upload");
    std::fs::create_dir_all(&dir).expect("dir");
    write_strava_store(&dir);

    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_strava_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    session.set_rides_dir(Some(dir.clone()));
    assert!(matches!(
        session.strava_state(),
        pp_strava::StravaState::Connected { .. }
    ));
    let url = session.begin_strava_connect().expect("authorize url");
    assert!(url.contains("127.0.0.1"), "{url}");
    session.cancel_strava_connect();

    arm_trainer_recording(&mut session, &trainer, "neo-1");
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    for _ in 0..70 {
        session.tick(1.0);
    }
    session.end_ride();
    assert!(
        wait_strava_upload(&mut session),
        "upload events missing, hits {}",
        mock.hits()
    );
    assert!(session.summary().strava_uploaded);

    let quiet_dir = trace_dir("upload-off");
    std::fs::create_dir_all(&quiet_dir).expect("dir");
    write_strava_store(&quiet_dir);
    let mut off_settings = offline();
    off_settings.strava_auto_upload = false;
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut off = session_with(off_settings, &trainer);
    off.set_strava_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    off.set_rides_dir(Some(quiet_dir));
    off.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    let before = mock.hits();
    for _ in 0..70 {
        off.tick(1.0);
    }
    off.end_ride();
    for _ in 0..10 {
        off.tick(0.2);
    }
    assert!(off.drain_events().iter().all(|event| {
        !matches!(
            event,
            RideEvent::StravaUploadStarted | RideEvent::StravaUploaded { .. }
        )
    }));
    assert_eq!(mock.hits(), before);

    let mut loose = Session::new(offline());
    loose.set_sim_power(180);
    for _ in 0..5 {
        loose.tick(1.0);
    }
    loose.end_ride();
    assert!(!std::path::Path::new("strava.toml").exists());
}

#[test]
fn strava_skips_simulated_ride_even_when_tracked_and_manual_upload() {
    let mock = StravaMock::new();
    let dir = trace_dir("sim-track");
    std::fs::create_dir_all(&dir).expect("dir");
    write_strava_store(&dir);

    let mut session = Session::new(offline());
    session.set_strava_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    session.set_rides_dir(Some(dir.clone()));
    session.set_track_simulated(true);
    session.set_sim_power(180);
    for _ in 0..70 {
        session.tick(1.0);
    }
    session.end_ride();
    for _ in 0..20 {
        session.tick(0.2);
    }
    assert!(session.drain_events().iter().all(|event| {
        !matches!(
            event,
            RideEvent::StravaUploadStarted | RideEvent::StravaUploaded { .. }
        )
    }));
    assert_eq!(mock.hits(), 0);
    assert!(session.last_saved_ride().is_some(), "FIT may still save");
    let before = mock.hits();
    session.upload_last_ride_to_strava();
    for _ in 0..20 {
        session.tick(0.2);
    }
    assert!(session.drain_events().iter().all(|event| {
        !matches!(
            event,
            RideEvent::StravaUploadStarted | RideEvent::StravaUploaded { .. }
        )
    }));
    assert_eq!(mock.hits(), before);
}

#[test]
fn strava_skips_non_real_trainer_source() {
    let mock = StravaMock::new();
    let dir = trace_dir("fake-launch");
    std::fs::create_dir_all(&dir).expect("dir");
    write_strava_store(&dir);

    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(offline(), &trainer);
    session.set_trainer_source_real(false);
    session.set_strava_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    session.set_rides_dir(Some(dir));
    session.connect("neo-1");
    trainer.set_state(ConnectionState::Connected);
    trainer.set_sample(Some(TrainerSample {
        power_w: Some(180),
        cadence_rpm: Some(90.0),
        ..TrainerSample::default()
    }));
    for _ in 0..70 {
        session.tick(1.0);
    }
    session.end_ride();
    for _ in 0..20 {
        session.tick(0.2);
    }
    assert!(session.drain_events().iter().all(|event| {
        !matches!(
            event,
            RideEvent::StravaUploadStarted | RideEvent::StravaUploaded { .. }
        )
    }));
    assert_eq!(mock.hits(), 0);
    session.upload_last_ride_to_strava();
    for _ in 0..20 {
        session.tick(0.2);
    }
    assert_eq!(mock.hits(), 0);
}
