//! Title **Start** gating until a real trainer is connected ([`Session::ready_to_begin_recorded_ride`]).

use std::net::{IpAddr, Ipv4Addr};
use std::sync::{Arc, Mutex, MutexGuard};

use pp_core::{TrainerCommand, TrainerSample};
use pp_trainer::{ConnectionState, DiscoveredTrainer, SessionMode, Trainer, TrainerError};

use crate::connection::LinkPhase;
use crate::link::{TrainerFactory, TrainerLink, device_matches};
use crate::settings::Settings;
use crate::{ActiveSource, REMEMBERED_TRAINER_WAIT_S, Session, SessionOptions};

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

struct FakeState {
    state: ConnectionState,
    name: String,
    discovered: Vec<DiscoveredTrainer>,
}

#[derive(Clone)]
struct Handle(Arc<Mutex<FakeState>>);

impl Handle {
    fn new() -> Self {
        Self(Arc::new(Mutex::new(FakeState {
            state: ConnectionState::Scanning,
            name: "FTMS".to_owned(),
            discovered: Vec::new(),
        })))
    }

    fn set_state(&self, state: ConnectionState) {
        lock(&self.0).state = state;
    }

    fn set_discovered(&self, found: Vec<DiscoveredTrainer>) {
        lock(&self.0).discovered = found;
    }
}

struct FakeTrainer {
    inner: Arc<Mutex<FakeState>>,
}

impl Trainer for FakeTrainer {
    fn latest_sample(&self) -> Option<TrainerSample> {
        None
    }

    fn send(&mut self, _command: TrainerCommand) -> Result<(), TrainerError> {
        Err(TrainerError::NotConnected)
    }

    fn state(&self) -> ConnectionState {
        lock(&self.inner).state.clone()
    }

    fn name(&self) -> String {
        lock(&self.inner).name.clone()
    }
}

impl TrainerLink for FakeTrainer {
    fn discovered(&self) -> Vec<DiscoveredTrainer> {
        lock(&self.inner).discovered.clone()
    }

    fn connect(&self, id_or_name: &str) -> Result<(), TrainerError> {
        let mut state = lock(&self.inner);
        state.state = ConnectionState::Connecting;
        if let Some(device) = state
            .discovered
            .iter()
            .find(|device| device_matches(device, id_or_name))
        {
            state.name = device.name.clone();
        } else {
            state.name = id_or_name.to_owned();
        }
        Ok(())
    }
}

struct FakeFactory {
    inner: Arc<Mutex<FakeState>>,
}

impl TrainerFactory for FakeFactory {
    fn spawn(&mut self) -> Result<Box<dyn TrainerLink>, String> {
        Ok(Box::new(FakeTrainer {
            inner: Arc::clone(&self.inner),
        }))
    }

    fn spawn_configured(
        &mut self,
        _mode: SessionMode,
        _rider_mass_kg: Option<f32>,
        _bike_mass_kg: Option<f32>,
        _wheel_circumference_m: f32,
    ) -> Result<Box<dyn TrainerLink>, String> {
        self.spawn()
    }
}

fn offline() -> Settings {
    Settings {
        dashboard_enabled: false,
        ..Settings::default()
    }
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

#[test]
fn non_real_trainer_source_is_always_ready() {
    let mut session = Session::new(offline());
    session.set_trainer_source_real(false);
    session.connect("neo-1");
    assert!(session.ready_to_begin_recorded_ride());
}

#[test]
fn remembered_trainer_scanning_blocks_start_until_connected() {
    let handle = Handle::new();
    let settings = Settings {
        last_trainer_id: Some("neo-1".to_owned()),
        dashboard_enabled: false,
        ..Settings::default()
    };
    let mut session = session_with(settings, &handle);
    session.hold_at_start();
    session.auto_connect();
    assert_eq!(session.connection().phase, LinkPhase::Searching);
    assert!(!session.ready_to_begin_recorded_ride());

    handle.set_discovered(vec![neo()]);
    session.tick(0.0);
    assert_eq!(session.connection().phase, LinkPhase::Connecting);
    assert!(!session.ready_to_begin_recorded_ride());

    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert!(session.ready_to_begin_recorded_ride());
}

#[test]
fn disconnect_to_simulated_rider_allows_start() {
    let handle = Handle::new();
    handle.set_discovered(vec![neo()]);
    let settings = Settings {
        last_trainer_id: Some("neo-1".to_owned()),
        dashboard_enabled: false,
        ..Settings::default()
    };
    let mut session = session_with(settings, &handle);
    session.hold_at_start();
    session.connect("neo-1");
    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert!(session.ready_to_begin_recorded_ride());

    session.disconnect();
    assert_eq!(session.connection().phase, LinkPhase::Idle);
    assert!(session.ready_to_begin_recorded_ride());
}

#[test]
fn idle_sim_without_remembered_trainer_is_ready() {
    let session = Session::new(offline());
    assert!(session.ready_to_begin_recorded_ride());
}

#[test]
fn missing_remembered_trainer_opens_pairing_after_timeout() {
    let handle = Handle::new();
    let settings = Settings {
        last_trainer_id: Some("neo-1".to_owned()),
        dashboard_enabled: false,
        ..Settings::default()
    };
    let mut session = session_with(settings, &handle);
    session.hold_at_start();
    session.auto_connect();
    assert!(!session.ready_to_begin_recorded_ride());
    assert!(!session.remembered_trainer_needs_pairing());

    session.tick(REMEMBERED_TRAINER_WAIT_S - 0.1);
    assert!(!session.ready_to_begin_recorded_ride());
    assert!(!session.remembered_trainer_needs_pairing());

    session.tick(0.1);
    assert!(!session.ready_to_begin_recorded_ride());
    assert!(session.remembered_trainer_needs_pairing());
    assert_eq!(session.settings().last_trainer_id.as_deref(), Some("neo-1"));
    assert!(matches!(session.status().source, ActiveSource::Simulated));
}

#[test]
fn remembered_trainer_that_appears_after_timeout_still_connects() {
    let handle = Handle::new();
    let settings = Settings {
        last_trainer_id: Some("neo-1".to_owned()),
        dashboard_enabled: false,
        ..Settings::default()
    };
    let mut session = session_with(settings, &handle);
    session.hold_at_start();
    session.auto_connect();
    session.tick(REMEMBERED_TRAINER_WAIT_S);
    assert!(session.remembered_trainer_needs_pairing());

    handle.set_discovered(vec![neo()]);
    session.tick(0.0);
    assert_eq!(session.connection().phase, LinkPhase::Connecting);
    assert!(!session.ready_to_begin_recorded_ride());

    handle.set_state(ConnectionState::Connected);
    session.tick(0.0);
    assert!(session.ready_to_begin_recorded_ride());
    assert!(!session.remembered_trainer_needs_pairing());
}

#[test]
fn fake_trainer_source_does_not_need_pairing_after_wait() {
    let mut session = Session::new(offline());
    session.set_trainer_source_real(false);
    session.hold_at_start();
    session.tick(REMEMBERED_TRAINER_WAIT_S);
    assert!(session.ready_to_begin_recorded_ride());
    assert!(!session.remembered_trainer_needs_pairing());
}
