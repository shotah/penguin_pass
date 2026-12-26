//! Strava upload latch on [`super::Group`] and clearing it when recording restarts.

use std::fs;
use std::net::IpAddr;
use std::net::Ipv4Addr;
use std::path::PathBuf;
use std::sync::atomic::AtomicU64;
use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Duration;

use pp_core::{TrainerCommand, TrainerSample};
use pp_trainer::{ConnectionState, DiscoveredTrainer, Trainer, TrainerError};

use crate::events::RideEvent;
use crate::group::Group;
use crate::link::{TrainerFactory, TrainerLink, device_matches};
use crate::{Session, SessionOptions, Settings};

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

struct FakeState {
    state: ConnectionState,
    name: String,
    sample: Option<TrainerSample>,
    discovered: Vec<DiscoveredTrainer>,
}

#[derive(Clone)]
struct Handle(Arc<Mutex<FakeState>>);

impl Handle {
    fn new() -> Self {
        Self(Arc::new(Mutex::new(FakeState {
            state: ConnectionState::Scanning,
            name: "FTMS".to_owned(),
            sample: None,
            discovered: Vec::new(),
        })))
    }

    fn set_state(&self, state: ConnectionState) {
        lock(&self.0).state = state;
    }

    fn set_sample(&self, sample: Option<TrainerSample>) {
        lock(&self.0).sample = sample;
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
        lock(&self.inner).sample
    }

    fn send(&mut self, command: TrainerCommand) -> Result<(), TrainerError> {
        if !matches!(lock(&self.inner).state, ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        let _ = command;
        Ok(())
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
        let id = id_or_name.trim();
        if id.is_empty() {
            return Err(TrainerError::Message("trainer id or name is empty".into()));
        }
        let mut state = lock(&self.inner);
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
        Ok(Box::new(FakeTrainer {
            inner: Arc::clone(&self.inner),
        }))
    }
}

struct StravaMock {
    base: String,
    stop: Arc<std::sync::atomic::AtomicBool>,
    worker: Option<std::thread::JoinHandle<()>>,
}

impl StravaMock {
    fn new() -> Self {
        use std::sync::atomic::{AtomicBool, Ordering as AtomicOrdering};
        let stop = Arc::new(AtomicBool::new(false));
        let stop_worker = Arc::clone(&stop);
        let server = tiny_http::Server::http("127.0.0.1:0").expect("mock");
        let port = server.server_addr().to_ip().expect("mock ip").port();
        let base = format!("http://127.0.0.1:{port}");
        let worker = std::thread::spawn(move || {
            while !stop_worker.load(AtomicOrdering::SeqCst) {
                let request = match server.recv_timeout(Duration::from_millis(50)) {
                    Ok(Some(request)) => request,
                    Ok(None) => continue,
                    Err(_) => break,
                };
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
            base,
            stop,
            worker: Some(worker),
        }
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

struct Temp(PathBuf);

impl Temp {
    fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(0);
        let n = N.fetch_add(1, Ordering::Relaxed);
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("pp-strava-flag-{}-{nanos}-{n}", std::process::id()));
        fs::create_dir_all(&path).expect("temp");
        Self(path)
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

fn write_strava_store(dir: &std::path::Path) {
    fs::write(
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
fn clear_uploaded_clears_the_group_latch_after_an_upload_event() {
    let mock = StravaMock::new();
    let dir = Temp::new();
    write_strava_store(&dir.0);
    let mut group = Group::new();
    group.set_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    group.ensure_strava(&dir.0);
    let fit = dir.0.join("ride.fit");
    fs::write(&fit, b"fit").expect("fit");
    group.upload_file(&fit, "Flat", false);
    let mut saw = false;
    for _ in 0..100 {
        for event in group.drain_strava() {
            if matches!(event, RideEvent::StravaUploaded { .. }) {
                saw = true;
            }
        }
        if saw {
            break;
        }
        std::thread::sleep(Duration::from_millis(30));
    }
    assert!(saw, "mock upload did not finish");
    assert!(group.strava_uploaded());
    group.clear_uploaded();
    assert!(!group.strava_uploaded());
    assert!(
        group
            .drain_strava()
            .iter()
            .all(|event| !matches!(event, RideEvent::StravaUploaded { .. }))
    );
}

#[test]
fn strava_uploaded_on_summary_clears_when_the_next_ride_records() {
    let mock = StravaMock::new();
    let dir = Temp::new();
    write_strava_store(&dir.0);
    let trainer = Handle::new();
    trainer.set_discovered(vec![neo()]);
    let mut session = session_with(quiet(), &trainer);
    session.set_strava_endpoints(pp_strava::Endpoints {
        oauth_base: mock.base.clone(),
        api_base: mock.base.clone(),
    });
    session.set_rides_dir(Some(dir.0.clone()));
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
        "first ride upload did not finish"
    );
    assert!(session.summary().strava_uploaded);

    session.restart();
    assert!(
        !session.summary().strava_uploaded,
        "summary latch should reset when the next recording opens"
    );
}
