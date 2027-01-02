//! Linux BlueZ trainer.
//!
//! The game thread never waits on D-Bus. A background thread owns a Tokio
//! runtime and the btleplug connection. [`BleTrainer`] sends it commands and
//! reads the latest sample out of shared state.

use std::collections::BTreeSet;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use btleplug::api::{CharPropFlags, Peripheral as _, ValueNotification, WriteType};
use btleplug::platform::Peripheral;
use futures_util::StreamExt;
use pp_core::{RoadSurface, TrainerCommand, TrainerSample};
use pp_ftms::{
    CSC_MEASUREMENT_UUID, CYCLING_POWER_MEASUREMENT_UUID, CYCLING_POWER_SERVICE_UUID,
    FEC_NOTIFY_UUID, FEC_SERVICE_UUID, FEC_WRITE_UUID, FITNESS_MACHINE_CONTROL_POINT_UUID,
    FTMS_SERVICE_UUID, HEART_RATE_MEASUREMENT_UUID, INDOOR_BIKE_DATA_UUID,
    WAHOO_TRAINER_CONTROL_UUID, ZWIFT_TRAINER_NOTIFY_UUID, ZWIFT_TRAINER_RESPONSE_UUID,
    ZWIFT_TRAINER_WRITE_UUID,
};
use tokio::sync::{Notify, mpsc::UnboundedReceiver};
use uuid::Uuid;

use crate::ble_radio::{join_timeout, run_bluetooth_worker};
use crate::ble_scan::{
    Advertisement, BleScanner, ScanPauseGuard, ScannerAdapterWait, advertisement_matches_query,
    is_scan_collision_error,
};
use crate::config::TrainerConfig;
use crate::error::TrainerError;
use crate::session::{DeviceProfile, Engine, FieldClocks, InEvent, OutAction};
use crate::{ConnectionState, SessionMode, Trainer, lock, sample_is_fresh};

/// A trainer seen while scanning.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiscoveredTrainer {
    /// Stable device key: a real MAC such as `AA:BB:CC:DD:EE:FF`, or the
    /// platform PeripheralId when the OS hides the MAC.
    pub id: String,
    /// Advertised name, or the device key when the peripheral has none.
    pub name: String,
    /// Received signal strength, in dBm, when the adapter reported it.
    pub rssi_dbm: Option<i16>,
    /// Advertises the Fitness Machine Service (0x1826).
    pub ftms: bool,
    /// Advertises the Cycling Power Service (0x1818).
    pub cycling_power: bool,
    /// Advertises the Tacx FE-C service (`6e40fec1-…`).
    pub fec: bool,
}

struct Timed<T> {
    value: T,
    at: Instant,
}

struct LiveFields {
    speed_kph: Option<Timed<f32>>,
    cadence_rpm: Option<Timed<f32>>,
    power_w: Option<Timed<u16>>,
    heart_rate_bpm: Option<Timed<u8>>,
    distance_m: Option<Timed<f64>>,
}

impl LiveFields {
    fn sample(&self, staleness: Duration) -> Option<TrainerSample> {
        let sample = TrainerSample {
            power_w: fresh_timed(&self.power_w, staleness),
            cadence_rpm: fresh_timed(&self.cadence_rpm, staleness),
            speed_kph: fresh_timed(&self.speed_kph, staleness),
            heart_rate_bpm: fresh_timed(&self.heart_rate_bpm, staleness),
            distance_m: fresh_timed(&self.distance_m, staleness),
        };
        if sample.power_w.is_none()
            && sample.cadence_rpm.is_none()
            && sample.speed_kph.is_none()
            && sample.heart_rate_bpm.is_none()
            && sample.distance_m.is_none()
        {
            None
        } else {
            Some(sample)
        }
    }
}

fn fresh_timed<T: Copy>(slot: &Option<Timed<T>>, staleness: Duration) -> Option<T> {
    let timed = slot.as_ref()?;
    if sample_is_fresh(timed.at.elapsed(), staleness) {
        Some(timed.value)
    } else {
        None
    }
}

struct Shared {
    state: Mutex<ConnectionState>,
    name: Mutex<String>,
    live: Mutex<LiveFields>,
    warning: Mutex<Option<String>>,
    settled: Mutex<bool>,
    pending: Mutex<Option<TrainerCommand>>,
    pending_gear: Mutex<Option<u8>>,
    pending_surface: Mutex<Option<RoadSurface>>,
    pending_masses: Mutex<Option<(Option<f32>, Option<f32>)>>,
    pending_wheel_circumference_m: Mutex<Option<f32>>,
    virtual_shifting: AtomicBool,
    staleness: Duration,
    /// Short service ids from the last GATT discovery, for the connect log line.
    services: Mutex<String>,
}

impl Shared {
    fn new(staleness: Duration) -> Self {
        Self {
            state: Mutex::new(ConnectionState::Scanning),
            name: Mutex::new(String::from("FTMS")),
            live: Mutex::new(LiveFields {
                speed_kph: None,
                cadence_rpm: None,
                power_w: None,
                heart_rate_bpm: None,
                distance_m: None,
            }),
            warning: Mutex::new(None),
            settled: Mutex::new(true),
            pending: Mutex::new(None),
            pending_gear: Mutex::new(None),
            pending_surface: Mutex::new(None),
            pending_masses: Mutex::new(None),
            pending_wheel_circumference_m: Mutex::new(None),
            virtual_shifting: AtomicBool::new(false),
            staleness,
            services: Mutex::new(String::new()),
        }
    }

    fn set_state(&self, state: ConnectionState) {
        *lock(&self.state) = state;
    }

    fn state(&self) -> ConnectionState {
        lock(&self.state).clone()
    }

    fn set_name(&self, name: String) {
        *lock(&self.name) = name;
    }

    fn name(&self) -> String {
        lock(&self.name).clone()
    }

    fn sample(&self) -> Option<TrainerSample> {
        lock(&self.live).sample(self.staleness)
    }

    fn set_warning(&self, warning: Option<String>) {
        *lock(&self.warning) = warning;
    }

    fn warning(&self) -> Option<String> {
        lock(&self.warning).clone()
    }

    fn set_settled(&self, settled: bool) {
        *lock(&self.settled) = settled;
    }

    fn settled(&self) -> bool {
        *lock(&self.settled)
    }

    fn has_pending(&self) -> bool {
        lock(&self.pending).is_some()
            || lock(&self.pending_gear).is_some()
            || lock(&self.pending_surface).is_some()
            || lock(&self.pending_masses).is_some()
            || lock(&self.pending_wheel_circumference_m).is_some()
    }

    fn set_pending_masses(&self, rider_mass_kg: Option<f32>, bike_mass_kg: Option<f32>) {
        *lock(&self.pending_masses) = Some((rider_mass_kg, bike_mass_kg));
    }

    fn take_pending_masses(&self) -> Option<(Option<f32>, Option<f32>)> {
        lock(&self.pending_masses).take()
    }

    fn set_pending_wheel_circumference_m(&self, circumference_m: f32) {
        *lock(&self.pending_wheel_circumference_m) = Some(circumference_m);
    }

    fn take_pending_wheel_circumference_m(&self) -> Option<f32> {
        lock(&self.pending_wheel_circumference_m).take()
    }

    fn set_pending(&self, command: TrainerCommand) {
        *lock(&self.pending) = Some(command);
    }

    fn take_pending(&self) -> Option<TrainerCommand> {
        lock(&self.pending).take()
    }

    fn set_pending_gear(&self, gear: u8) {
        *lock(&self.pending_gear) = Some(gear);
    }

    fn take_pending_gear(&self) -> Option<u8> {
        lock(&self.pending_gear).take()
    }

    fn set_pending_surface(&self, surface: RoadSurface) {
        *lock(&self.pending_surface) = Some(surface);
    }

    fn take_pending_surface(&self) -> Option<RoadSurface> {
        lock(&self.pending_surface).take()
    }

    fn set_virtual_shifting(&self, supported: bool) {
        self.virtual_shifting.store(supported, Ordering::Release);
    }

    fn virtual_shifting(&self) -> bool {
        self.virtual_shifting.load(Ordering::Acquire)
    }

    fn set_services(&self, services: String) {
        *lock(&self.services) = services;
    }

    fn services(&self) -> String {
        lock(&self.services).clone()
    }
}

enum ControlCmd {
    Connect(String),
    Shutdown,
}

enum OnceStop {
    Shutdown,
    Switch(String),
    Lost { scan_collision: bool },
}

/// A Bluetooth FTMS trainer on BlueZ.
///
/// [`BleTrainer::spawn`] starts scanning immediately. [`BleTrainer::connect`]
/// queues a connection and returns. The background thread performs service
/// discovery, subscriptions, and the control-point handshake. Drop the value
/// to unsubscribe, disconnect, and join that thread.
pub struct BleTrainer {
    shared: Arc<Shared>,
    cmd_tx: Option<tokio::sync::mpsc::UnboundedSender<ControlCmd>>,
    notify: Arc<Notify>,
    thread: Option<JoinHandle<()>>,
    mode: SessionMode,
}

impl BleTrainer {
    /// Scan for FTMS trainers and accept control commands once connected.
    ///
    /// # Errors
    ///
    /// Returns an error when the background thread cannot be started. A missing
    /// adapter shows up later as [`ConnectionState::Failed`].
    pub fn spawn() -> Result<Self, TrainerError> {
        Self::spawn_with(TrainerConfig::default())
    }

    /// [`BleTrainer::spawn`] with explicit timing and a [`SessionMode`].
    ///
    /// # Errors
    ///
    /// Returns an error when the background thread cannot be started.
    pub fn spawn_with(config: TrainerConfig) -> Result<Self, TrainerError> {
        let mode = config.mode;
        let trace = crate::trace::BleTrace::from_env();
        let shared = Arc::new(Shared::new(config.staleness));
        let notify = Arc::new(Notify::new());
        let (cmd_tx, cmd_rx) = tokio::sync::mpsc::unbounded_channel();
        let shared_thread = Arc::clone(&shared);
        let notify_thread = Arc::clone(&notify);
        let thread = std::thread::Builder::new()
            .name("pp-trainer".into())
            .spawn(move || worker_main(config, trace, shared_thread, notify_thread, cmd_rx))
            .map_err(|err| TrainerError::Message(err.to_string()))?;
        Ok(Self {
            shared,
            cmd_tx: Some(cmd_tx),
            notify,
            thread: Some(thread),
            mode,
        })
    }

    /// Trainers advertising FTMS, Cycling Power, or Tacx FE-C. Does not block.
    #[must_use]
    pub fn discovered(&self) -> Vec<DiscoveredTrainer> {
        BleScanner::shared()
            .snapshot_trainers()
            .into_iter()
            .map(discovered_trainer_from_ad)
            .collect()
    }

    /// Queue a connection to a device key or a case-insensitive name substring.
    ///
    /// Returns when the request is queued. Poll [`Trainer::state`] for
    /// [`ConnectionState::Connected`] or [`ConnectionState::Failed`].
    ///
    /// # Errors
    ///
    /// Returns an error when `id_or_name` is empty or the background thread
    /// has stopped.
    pub fn connect(&self, id_or_name: &str) -> Result<(), TrainerError> {
        let query = id_or_name.trim();
        if query.is_empty() {
            return Err(TrainerError::Message("trainer id or name is empty".into()));
        }
        self.send_control(ControlCmd::Connect(query.to_string()))
    }

    /// True when no control-point write is in flight and no command is queued.
    #[must_use]
    pub fn control_idle(&self) -> bool {
        self.shared.settled()
    }

    fn send_control(&self, command: ControlCmd) -> Result<(), TrainerError> {
        let Some(tx) = &self.cmd_tx else {
            return Err(TrainerError::Stopped);
        };
        tx.send(command).map_err(|_| TrainerError::Stopped)?;
        self.notify.notify_one();
        Ok(())
    }
}

impl Trainer for BleTrainer {
    fn latest_sample(&self) -> Option<TrainerSample> {
        self.shared.sample()
    }

    fn send(&mut self, command: TrainerCommand) -> Result<(), TrainerError> {
        if self.mode == SessionMode::ReadOnly {
            return Err(TrainerError::ReadOnly);
        }
        if self.cmd_tx.as_ref().is_none_or(|tx| tx.is_closed()) {
            return Err(TrainerError::Stopped);
        }
        if !matches!(self.state(), ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        match command {
            TrainerCommand::SetVirtualGear { gear } => self.shared.set_pending_gear(gear),
            TrainerCommand::SetRoadFeel { surface } => self.shared.set_pending_surface(surface),
            _ => self.shared.set_pending(command),
        }
        self.shared.set_settled(false);
        self.notify.notify_one();
        Ok(())
    }

    fn supports_virtual_shifting(&self) -> bool {
        self.shared.virtual_shifting()
    }

    fn state(&self) -> ConnectionState {
        self.shared.state()
    }

    fn name(&self) -> String {
        self.shared.name()
    }

    fn last_warning(&self) -> Option<String> {
        self.shared.warning()
    }

    fn set_masses(
        &mut self,
        rider_mass_kg: Option<f32>,
        bike_mass_kg: Option<f32>,
    ) -> Result<(), TrainerError> {
        if self.mode == SessionMode::ReadOnly {
            return Err(TrainerError::ReadOnly);
        }
        if self.cmd_tx.as_ref().is_none_or(|tx| tx.is_closed()) {
            return Err(TrainerError::Stopped);
        }
        if !matches!(self.state(), ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        self.shared.set_pending_masses(rider_mass_kg, bike_mass_kg);
        self.shared.set_settled(false);
        self.notify.notify_one();
        Ok(())
    }

    fn set_wheel_circumference_m(&mut self, circumference_m: f32) -> Result<(), TrainerError> {
        if self.cmd_tx.as_ref().is_none_or(|tx| tx.is_closed()) {
            return Err(TrainerError::Stopped);
        }
        if !matches!(self.state(), ConnectionState::Connected) {
            return Err(TrainerError::NotConnected);
        }
        self.shared
            .set_pending_wheel_circumference_m(circumference_m);
        self.shared.set_settled(false);
        self.notify.notify_one();
        Ok(())
    }
}

impl Drop for BleTrainer {
    fn drop(&mut self) {
        if let Some(tx) = self.cmd_tx.take() {
            let _ = tx.send(ControlCmd::Shutdown);
        }
        self.notify.notify_one();
        if let Some(handle) = self.thread.take() {
            join_timeout(handle, Duration::from_secs(3));
        }
    }
}

fn worker_main(
    config: TrainerConfig,
    trace: crate::trace::BleTrace,
    shared: Arc<Shared>,
    notify: Arc<Notify>,
    cmd_rx: UnboundedReceiver<ControlCmd>,
) {
    let shared_run = Arc::clone(&shared);
    run_bluetooth_worker(
        "pp-trainer-rt",
        |err| shared.set_state(ConnectionState::Failed(err)),
        || {
            shared.set_state(ConnectionState::Failed(
                "bluetooth thread panicked".to_string(),
            ));
        },
        move |runtime| {
            runtime.block_on(run(config, trace, shared_run, notify, cmd_rx));
        },
    );
}

async fn run(
    config: TrainerConfig,
    trace: crate::trace::BleTrace,
    shared: Arc<Shared>,
    notify: Arc<Notify>,
    mut cmd_rx: UnboundedReceiver<ControlCmd>,
) {
    let scanner = BleScanner::shared();
    let _scan_guard = scanner.need_scan();
    match scanner.wait_for_adapter().await {
        ScannerAdapterWait::Ready => {}
        ScannerAdapterWait::Unavailable => {
            shared.set_state(ConnectionState::Failed("no bluetooth adapter".into()));
            return;
        }
        ScannerAdapterWait::Failed(err) => {
            shared.set_state(ConnectionState::Failed(err));
            return;
        }
    }
    shared.set_state(ConnectionState::Scanning);

    let mut engine = Engine::new(config);
    engine.set_trace_log(trace);
    let started = Instant::now();
    let mut pending_query: Option<String> = None;

    loop {
        if take_shutdown(&mut cmd_rx, &mut pending_query) {
            break;
        }
        if let Some(query) = pending_query.take() {
            match resolve(&scanner, &query).await {
                Some((peripheral, name)) => {
                    let ctx = SessionCtx {
                        shared: shared.as_ref(),
                        notify: notify.as_ref(),
                        started,
                    };
                    let stop =
                        maintain(peripheral, name, &mut engine, &ctx, &mut cmd_rx, &scanner).await;
                    match stop {
                        OnceStop::Shutdown => break,
                        OnceStop::Switch(query) => pending_query = Some(query),
                        OnceStop::Lost { .. } => {}
                    }
                }
                None => {
                    let reason = format!("no trainer matches {query}");
                    eprintln!("pp-trainer: connect failed \"{query}\": {reason}");
                    shared.set_state(ConnectionState::Failed(reason));
                }
            }
            if pending_query.is_none() && !matches!(shared.state(), ConnectionState::Failed(_)) {
                shared.set_state(ConnectionState::Scanning);
            }
            continue;
        }

        tokio::select! {
            cmd = cmd_rx.recv() => match cmd {
                Some(ControlCmd::Connect(query)) => pending_query = Some(query),
                Some(ControlCmd::Shutdown) | None => break,
            },
            _ = notify.notified() => {}
            _ = tokio::time::sleep(Duration::from_millis(250)) => {}
        }
        match drain_control(&mut cmd_rx) {
            Drained::Shutdown => break,
            Drained::Connect(query) => pending_query = Some(query),
            Drained::Quiet => {}
        }
    }
    let _ = engine.stop();
    shared.set_state(ConnectionState::Disconnected);
}

struct SessionCtx<'a> {
    shared: &'a Shared,
    notify: &'a Notify,
    started: Instant,
}

async fn maintain(
    mut peripheral: Peripheral,
    name: String,
    engine: &mut Engine,
    ctx: &SessionCtx<'_>,
    cmd_rx: &mut UnboundedReceiver<ControlCmd>,
    scanner: &Arc<BleScanner>,
) -> OnceStop {
    let mut published = FieldClocks::default();
    let mut pause_scan_next = false;
    loop {
        engine.start_connect(elapsed_ms(ctx.started), name.clone());
        publish(engine, ctx.shared, &mut published);
        let use_pause = pause_scan_next;
        match run_once(
            &mut peripheral,
            engine,
            ctx,
            cmd_rx,
            &mut published,
            scanner,
            use_pause,
        )
        .await
        {
            OnceStop::Shutdown => return OnceStop::Shutdown,
            OnceStop::Switch(query) => return OnceStop::Switch(query),
            OnceStop::Lost { scan_collision } => {
                pause_scan_next = scan_collision && !use_pause;
            }
        }
        loop {
            let actions = engine.poll(elapsed_ms(ctx.started));
            let reconnect = actions
                .iter()
                .any(|action| matches!(action, OutAction::Reconnect));
            publish(engine, ctx.shared, &mut published);
            if reconnect {
                break;
            }
            tokio::select! {
                cmd = cmd_rx.recv() => match cmd {
                    Some(ControlCmd::Shutdown) | None => {
                        let _ = engine.stop();
                        return OnceStop::Shutdown;
                    }
                    Some(ControlCmd::Connect(query)) => {
                        let _ = engine.stop();
                        return OnceStop::Switch(query);
                    }
                },
                _ = tokio::time::sleep(Duration::from_millis(50)) => {}
            }
        }
    }
}

async fn run_once(
    peripheral: &mut Peripheral,
    engine: &mut Engine,
    ctx: &SessionCtx<'_>,
    cmd_rx: &mut UnboundedReceiver<ControlCmd>,
    published: &mut FieldClocks,
    scanner: &Arc<BleScanner>,
    use_pause: bool,
) -> OnceStop {
    ctx.shared.set_state(ConnectionState::Connecting);
    let pause_guard = if use_pause {
        eprintln!(
            "pp-trainer: pausing discovery for connect retry \"{}\"",
            ctx.shared.name()
        );
        Some(scanner.pause_discovery_for_connect().await)
    } else {
        None
    };
    if let Err(err) = peripheral.connect().await {
        let reason = err.to_string();
        let scan_collision = is_scan_collision_error(&reason);
        let _ = engine.handle(elapsed_ms(ctx.started), InEvent::ConnectFailed { reason });
        publish(engine, ctx.shared, published);
        return OnceStop::Lost { scan_collision };
    }

    let notifications = match peripheral.notifications().await {
        Ok(stream) => stream,
        Err(err) => {
            let _ = peripheral.disconnect().await;
            fail_connect(engine, ctx, published, err.to_string());
            return OnceStop::Lost {
                scan_collision: false,
            };
        }
    };
    let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel();
    let forward = tokio::spawn(async move {
        let mut notifications = notifications;
        while let Some(note) = notifications.next().await {
            if tx.send(note).is_err() {
                break;
            }
        }
    });

    let stop = session_loop(
        peripheral,
        engine,
        ctx,
        cmd_rx,
        published,
        &mut rx,
        pause_guard,
    )
    .await;
    if matches!(stop, OnceStop::Lost { .. }) {
        let actions = engine.release_flat();
        if !actions.is_empty() {
            let _ = tokio::time::timeout(Duration::from_millis(500), perform(peripheral, &actions))
                .await;
        }
    }
    forward.abort();
    let _ = tokio::time::timeout(Duration::from_secs(2), async {
        let chars = peripheral.characteristics();
        for characteristic in &chars {
            let _ = peripheral.unsubscribe(characteristic).await;
        }
        let _ = peripheral.disconnect().await;
    })
    .await;
    stop
}

async fn session_loop(
    peripheral: &mut Peripheral,
    engine: &mut Engine,
    ctx: &SessionCtx<'_>,
    cmd_rx: &mut UnboundedReceiver<ControlCmd>,
    published: &mut FieldClocks,
    rx: &mut UnboundedReceiver<ValueNotification>,
    pause_guard: Option<ScanPauseGuard>,
) -> OnceStop {
    let discover_res = peripheral.discover_services().await;
    drop(pause_guard);
    if let Err(err) = discover_res {
        let reason = err.to_string();
        let scan_collision = is_scan_collision_error(&reason);
        fail_connect(engine, ctx, published, reason);
        return OnceStop::Lost { scan_collision };
    }
    let characteristics = peripheral.characteristics();
    let services = short_services(&characteristics);
    ctx.shared.set_services(services.clone());
    engine.set_services(&services);
    let profile = profile_from(&characteristics);
    let actions = engine.handle(elapsed_ms(ctx.started), InEvent::Ready(profile));
    if let Err(err) = perform(peripheral, &actions).await {
        fail_connect(engine, ctx, published, err);
        return OnceStop::Lost {
            scan_collision: false,
        };
    }
    publish(engine, ctx.shared, published);
    if actions
        .iter()
        .any(|action| matches!(action, OutAction::Disconnect))
    {
        return OnceStop::Lost {
            scan_collision: false,
        };
    }

    loop {
        tokio::select! {
            cmd = cmd_rx.recv() => match cmd {
                Some(ControlCmd::Shutdown) | None => {
                    let actions = engine.stop();
                    let _ = perform(peripheral, &actions).await;
                    return OnceStop::Shutdown;
                }
                Some(ControlCmd::Connect(query)) => {
                    let actions = engine.stop();
                    let _ = perform(peripheral, &actions).await;
                    return OnceStop::Switch(query);
                }
            },
            note = rx.recv() => {
                match note {
                    Some(note) => {
                        let actions = engine.handle(elapsed_ms(ctx.started), InEvent::Value {
                            uuid: note.uuid,
                            bytes: note.value,
                        });
                        if let Err(err) = perform(peripheral, &actions).await {
                            fail_connect(engine, ctx, published, err);
                            return OnceStop::Lost {
            scan_collision: false,
        };
                        }
                        publish(engine, ctx.shared, published);
                        if actions.iter().any(|action| matches!(action, OutAction::Disconnect)) {
                            return OnceStop::Lost {
            scan_collision: false,
        };
                        }
                    }
                    None => {
                        let _ = engine.handle(elapsed_ms(ctx.started), InEvent::LinkLost);
                        publish(engine, ctx.shared, published);
                        return OnceStop::Lost {
            scan_collision: false,
        };
                    }
                }
            }
            _ = ctx.notify.notified() => {
                if let Some(stop) = apply_pending(peripheral, engine, ctx, published).await {
                    return stop;
                }
            }
            _ = tokio::time::sleep(Duration::from_millis(50)) => {
                let actions = engine.poll(elapsed_ms(ctx.started));
                if let Err(err) = perform(peripheral, &actions).await {
                    fail_connect(engine, ctx, published, err);
                    return OnceStop::Lost {
            scan_collision: false,
        };
                }
                publish(engine, ctx.shared, published);
                if actions.iter().any(|action| matches!(action, OutAction::Disconnect)) {
                    return OnceStop::Lost {
            scan_collision: false,
        };
                }
                if peripheral.is_connected().await.ok() == Some(false) {
                    let _ = engine.handle(elapsed_ms(ctx.started), InEvent::LinkLost);
                    publish(engine, ctx.shared, published);
                    return OnceStop::Lost {
            scan_collision: false,
        };
                }
            }
        }
    }
}

async fn apply_pending(
    peripheral: &Peripheral,
    engine: &mut Engine,
    ctx: &SessionCtx<'_>,
    published: &mut FieldClocks,
) -> Option<OnceStop> {
    if let Some(command) = ctx.shared.take_pending() {
        let actions = engine.handle(elapsed_ms(ctx.started), InEvent::Command(command));
        if let Err(err) = perform(peripheral, &actions).await {
            fail_connect(engine, ctx, published, err);
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
        publish(engine, ctx.shared, published);
        if actions
            .iter()
            .any(|action| matches!(action, OutAction::Disconnect))
        {
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
    }
    if let Some(gear) = ctx.shared.take_pending_gear() {
        let actions = engine.handle(
            elapsed_ms(ctx.started),
            InEvent::Command(TrainerCommand::SetVirtualGear { gear }),
        );
        if let Err(err) = perform(peripheral, &actions).await {
            fail_connect(engine, ctx, published, err);
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
        publish(engine, ctx.shared, published);
        if actions
            .iter()
            .any(|action| matches!(action, OutAction::Disconnect))
        {
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
    }
    if let Some(surface) = ctx.shared.take_pending_surface() {
        let actions = engine.handle(
            elapsed_ms(ctx.started),
            InEvent::Command(TrainerCommand::SetRoadFeel { surface }),
        );
        if let Err(err) = perform(peripheral, &actions).await {
            fail_connect(engine, ctx, published, err);
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
        publish(engine, ctx.shared, published);
        if actions
            .iter()
            .any(|action| matches!(action, OutAction::Disconnect))
        {
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
    }
    if let Some((rider_mass_kg, bike_mass_kg)) = ctx.shared.take_pending_masses() {
        let actions = engine.handle(
            elapsed_ms(ctx.started),
            InEvent::SetMasses {
                rider_mass_kg,
                bike_mass_kg,
            },
        );
        if let Err(err) = perform(peripheral, &actions).await {
            fail_connect(engine, ctx, published, err);
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
        publish(engine, ctx.shared, published);
        if actions
            .iter()
            .any(|action| matches!(action, OutAction::Disconnect))
        {
            return Some(OnceStop::Lost {
                scan_collision: false,
            });
        }
    }
    if let Some(circumference_m) = ctx.shared.take_pending_wheel_circumference_m() {
        engine.handle(
            elapsed_ms(ctx.started),
            InEvent::SetWheelCircumference(circumference_m),
        );
        publish(engine, ctx.shared, published);
    }
    None
}

fn fail_connect(
    engine: &mut Engine,
    ctx: &SessionCtx<'_>,
    published: &mut FieldClocks,
    reason: String,
) {
    let _ = engine.handle(elapsed_ms(ctx.started), InEvent::ConnectFailed { reason });
    publish(engine, ctx.shared, published);
}

async fn perform(peripheral: &Peripheral, actions: &[OutAction]) -> Result<(), String> {
    for action in actions {
        match action {
            OutAction::Subscribe(uuid) => {
                let characteristic = find_char(peripheral, *uuid)
                    .ok_or_else(|| format!("missing characteristic {uuid}"))?;
                peripheral
                    .subscribe(&characteristic)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::WriteControl(bytes) => {
                let characteristic = find_char(peripheral, FITNESS_MACHINE_CONTROL_POINT_UUID)
                    .ok_or_else(|| "missing fitness machine control point".to_string())?;
                peripheral
                    .write(&characteristic, bytes, WriteType::WithResponse)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::WriteFec(bytes) => {
                let characteristic = find_char(peripheral, FEC_WRITE_UUID)
                    .ok_or_else(|| "missing tacx fe-c control characteristic".to_string())?;
                let write_type = if characteristic
                    .properties
                    .contains(CharPropFlags::WRITE_WITHOUT_RESPONSE)
                {
                    WriteType::WithoutResponse
                } else {
                    WriteType::WithResponse
                };
                peripheral
                    .write(&characteristic, bytes, write_type)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::WriteWahoo(bytes) => {
                let characteristic = find_char(peripheral, WAHOO_TRAINER_CONTROL_UUID)
                    .ok_or_else(|| "missing wahoo trainer control".to_string())?;
                let write_type = if characteristic.properties.contains(CharPropFlags::WRITE) {
                    WriteType::WithResponse
                } else {
                    WriteType::WithoutResponse
                };
                peripheral
                    .write(&characteristic, bytes, write_type)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::WriteZwift(bytes) => {
                let characteristic = find_char(peripheral, ZWIFT_TRAINER_WRITE_UUID)
                    .ok_or_else(|| "missing zwift trainer write".to_string())?;
                let write_type = if characteristic
                    .properties
                    .contains(CharPropFlags::WRITE_WITHOUT_RESPONSE)
                {
                    WriteType::WithoutResponse
                } else {
                    WriteType::WithResponse
                };
                peripheral
                    .write(&characteristic, bytes, write_type)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::Disconnect | OutAction::Reconnect => {}
        }
    }
    Ok(())
}

fn find_char(peripheral: &Peripheral, uuid: Uuid) -> Option<btleplug::api::Characteristic> {
    peripheral
        .characteristics()
        .into_iter()
        .find(|characteristic| characteristic.uuid == uuid)
}

fn profile_from(chars: &BTreeSet<btleplug::api::Characteristic>) -> DeviceProfile {
    let has = |uuid: Uuid| {
        chars
            .iter()
            .any(|characteristic| characteristic.uuid == uuid)
    };
    DeviceProfile {
        indoor_bike: has(INDOOR_BIKE_DATA_UUID),
        cycling_power: has(CYCLING_POWER_MEASUREMENT_UUID),
        heart_rate: has(HEART_RATE_MEASUREMENT_UUID),
        control_point: has(FITNESS_MACHINE_CONTROL_POINT_UUID),
        fec_notify: has(FEC_NOTIFY_UUID),
        fec_write: has(FEC_WRITE_UUID),
        csc: has(CSC_MEASUREMENT_UUID),
        wahoo_control: has(WAHOO_TRAINER_CONTROL_UUID),
        zwift_notify: has(ZWIFT_TRAINER_NOTIFY_UUID),
        zwift_write: has(ZWIFT_TRAINER_WRITE_UUID),
        zwift_response: has(ZWIFT_TRAINER_RESPONSE_UUID),
    }
}

fn publish(engine: &Engine, shared: &Shared, published: &mut FieldClocks) {
    let previous = shared.state();
    note_transition(&previous, engine, &shared.services());
    shared.set_state(engine.state());
    let name = engine.name();
    if !name.is_empty() {
        shared.set_name(name.to_string());
    }
    shared.set_warning(engine.warning().map(ToString::to_string));
    shared.set_virtual_shifting(engine.supports_virtual_shifting());
    shared.set_settled(engine.control_settled() && !shared.has_pending());
    let fields = engine.fields();
    let mut live = lock(&shared.live);
    sync_field(&mut live.speed_kph, published.speed_kph, fields.speed_kph);
    sync_field(
        &mut live.cadence_rpm,
        published.cadence_rpm,
        fields.cadence_rpm,
    );
    sync_field(&mut live.power_w, published.power_w, fields.power_w);
    sync_field(
        &mut live.heart_rate_bpm,
        published.heart_rate_bpm,
        fields.heart_rate_bpm,
    );
    sync_field(
        &mut live.distance_m,
        published.distance_m,
        fields.distance_m,
    );
    drop(live);
    *published = fields;
}

fn sync_field<T: Copy + PartialEq>(
    slot: &mut Option<Timed<T>>,
    previous: Option<crate::session::FieldClock<T>>,
    next: Option<crate::session::FieldClock<T>>,
) {
    let same = match (previous, next) {
        (Some(before), Some(after)) => before.at_ms == after.at_ms && before.value == after.value,
        (None, None) => true,
        _ => false,
    };
    if same {
        return;
    }
    *slot = next.map(|field| Timed {
        value: field.value,
        at: Instant::now(),
    });
}

async fn resolve(scanner: &Arc<BleScanner>, query: &str) -> Option<(Peripheral, String)> {
    let row = scanner
        .snapshot_trainers()
        .into_iter()
        .find(|row| advertisement_matches_query(query, row))?;
    let flags = advertised_ids(&row.services, &row.service_data);
    if !is_trainer(&flags) {
        return None;
    }
    let peripheral = scanner.peripheral_for_address(&row.address).await?;
    Some((peripheral, row.name))
}

fn discovered_trainer_from_ad(row: Advertisement) -> DiscoveredTrainer {
    let flags = advertised_ids(&row.services, &row.service_data);
    DiscoveredTrainer {
        id: row.address,
        name: row.name,
        rssi_dbm: row.rssi_dbm,
        ftms: flags.ftms,
        cycling_power: flags.cycling_power,
        fec: flags.fec,
    }
}

struct Advertised {
    ftms: bool,
    cycling_power: bool,
    fec: bool,
}

fn advertised_ids(services: &[Uuid], service_data: &[Uuid]) -> Advertised {
    let has = |uuid: Uuid| services.contains(&uuid) || service_data.contains(&uuid);
    Advertised {
        ftms: has(FTMS_SERVICE_UUID),
        cycling_power: has(CYCLING_POWER_SERVICE_UUID),
        fec: has(FEC_SERVICE_UUID),
    }
}

/// A trainer advertises FTMS, Cycling Power, or Tacx FE-C.
///
/// Zwift Play, Click, and Ride controllers advertise `0xFC82` and none of
/// those. They stay off the trainer list.
fn is_trainer(flags: &Advertised) -> bool {
    flags.ftms || flags.cycling_power || flags.fec
}

pub(crate) fn advertises_trainer(services: &[Uuid], service_data: &[Uuid]) -> bool {
    is_trainer(&advertised_ids(services, service_data))
}

fn note_transition(previous: &ConnectionState, engine: &Engine, services: &str) {
    let next = engine.state();
    match (previous, &next) {
        (ConnectionState::Connected, ConnectionState::Connected) => {}
        (_, ConnectionState::Connected) => {
            eprintln!(
                "pp-trainer: connected \"{}\" services=[{services}] telemetry={} control={}",
                engine.name(),
                engine.telemetry_label(),
                engine.control_label()
            );
        }
        (ConnectionState::Failed(before), ConnectionState::Failed(after)) if before == after => {}
        (_, ConnectionState::Failed(reason)) => {
            eprintln!("pp-trainer: connect failed \"{}\": {reason}", engine.name());
        }
        _ => {}
    }
}

fn short_services(chars: &BTreeSet<btleplug::api::Characteristic>) -> String {
    let mut ids: Vec<String> = chars
        .iter()
        .map(|characteristic| short_uuid(characteristic.service_uuid))
        .collect();
    ids.sort();
    ids.dedup();
    ids.join(",")
}

fn short_uuid(uuid: Uuid) -> String {
    let value = uuid.as_u128();
    let high = u32::try_from(value >> 96).unwrap_or(u32::MAX);
    let bluetooth_base = 0x0000_1000_8000_0080_5f9b_34fb_u128;
    let rest = value & ((1_u128 << 96) - 1);
    if high <= u32::from(u16::MAX) && rest == bluetooth_base {
        format!("{high:04x}")
    } else {
        format!("{high:08x}")
    }
}

fn elapsed_ms(started: Instant) -> u64 {
    u64::try_from(started.elapsed().as_millis()).unwrap_or(u64::MAX)
}

fn take_shutdown(
    cmd_rx: &mut UnboundedReceiver<ControlCmd>,
    pending_query: &mut Option<String>,
) -> bool {
    while let Ok(cmd) = cmd_rx.try_recv() {
        match cmd {
            ControlCmd::Shutdown => return true,
            ControlCmd::Connect(query) => *pending_query = Some(query),
        }
    }
    false
}

enum Drained {
    Shutdown,
    Connect(String),
    Quiet,
}

fn drain_control(cmd_rx: &mut UnboundedReceiver<ControlCmd>) -> Drained {
    let mut query = None;
    while let Ok(cmd) = cmd_rx.try_recv() {
        match cmd {
            ControlCmd::Shutdown => return Drained::Shutdown,
            ControlCmd::Connect(next) => query = Some(next),
        }
    }
    match query {
        Some(query) => Drained::Connect(query),
        None => Drained::Quiet,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_trainer_services_are_listed() {
        let tacx = advertised_ids(
            &[
                pp_ftms::uuid16(0x180A),
                CYCLING_POWER_SERVICE_UUID,
                pp_ftms::uuid16(0x1816),
                FEC_SERVICE_UUID,
            ],
            &[],
        );
        assert!(is_trainer(&tacx));
        assert!(!tacx.ftms);
        assert!(tacx.cycling_power);
        assert!(tacx.fec);

        let ftms = advertised_ids(&[], &[FTMS_SERVICE_UUID]);
        assert!(is_trainer(&ftms));
        assert!(ftms.ftms);

        let dishwasher = advertised_ids(&[pp_ftms::uuid16(0x180A), Uuid::from_u128(0x1234)], &[]);
        assert!(!is_trainer(&dishwasher));
        let headphones = advertised_ids(&[pp_ftms::uuid16(0x180F), pp_ftms::uuid16(0x1812)], &[]);
        assert!(!is_trainer(&headphones));
    }

    #[test]
    fn zwift_controller_service_alone_is_not_a_trainer() {
        let play = advertised_ids(&[pp_ftms::ZWIFT_TRAINER_SERVICE_UUID], &[]);
        assert!(!is_trainer(&play));
        assert!(!play.ftms);
        assert!(!play.cycling_power);
        assert!(!play.fec);

        let click = advertised_ids(&[], &[pp_ftms::ZWIFT_TRAINER_SERVICE_UUID]);
        assert!(!is_trainer(&click));

        let ride = advertised_ids(
            &[pp_ftms::ZWIFT_TRAINER_SERVICE_UUID, FTMS_SERVICE_UUID],
            &[],
        );
        assert!(is_trainer(&ride));
        assert!(ride.ftms);
    }

    #[test]
    fn profile_from_marks_csc_wahoo_and_zwift() {
        let chars = BTreeSet::from([
            characteristic(CYCLING_POWER_MEASUREMENT_UUID),
            characteristic(WAHOO_TRAINER_CONTROL_UUID),
            characteristic(CSC_MEASUREMENT_UUID),
            characteristic(ZWIFT_TRAINER_NOTIFY_UUID),
            characteristic(ZWIFT_TRAINER_WRITE_UUID),
            characteristic(ZWIFT_TRAINER_RESPONSE_UUID),
        ]);
        let profile = profile_from(&chars);
        assert!(profile.cycling_power);
        assert!(profile.wahoo_control);
        assert!(profile.csc);
        assert!(profile.zwift_notify);
        assert!(profile.zwift_write);
        assert!(profile.zwift_response);
        assert!(!profile.indoor_bike);
        assert!(!profile.control_point);
        assert!(!profile.fec_notify);
        assert!(!profile.fec_write);
        assert!(!profile.heart_rate);
    }

    fn characteristic(uuid: Uuid) -> btleplug::api::Characteristic {
        btleplug::api::Characteristic {
            uuid,
            service_uuid: uuid,
            properties: CharPropFlags::empty(),
            descriptors: BTreeSet::new(),
        }
    }

    #[test]
    fn discovered_trainer_rows_map_from_advertisement() {
        use crate::ble_scan::Advertisement;
        use std::collections::HashMap;
        use std::time::Instant;

        let row = Advertisement {
            address: String::from("AA:BB:CC:DD:EE:FF"),
            name: String::from("Neo 2T"),
            rssi_dbm: Some(-62),
            services: vec![CYCLING_POWER_SERVICE_UUID, FEC_SERVICE_UUID],
            service_data: vec![],
            manufacturer_ids: vec![],
            manufacturer_data: HashMap::new(),
            last_seen: Instant::now(),
        };
        let listed = discovered_trainer_from_ad(row);
        assert_eq!(listed.id, "AA:BB:CC:DD:EE:FF");
        assert_eq!(listed.name, "Neo 2T");
        assert_eq!(listed.rssi_dbm, Some(-62));
        assert!(!listed.ftms);
        assert!(listed.cycling_power);
        assert!(listed.fec);
    }

    #[test]
    fn short_uuids_keep_the_sig_number_or_the_vendor_prefix() {
        assert_eq!(short_uuid(FTMS_SERVICE_UUID), "1826");
        assert_eq!(short_uuid(CYCLING_POWER_SERVICE_UUID), "1818");
        assert_eq!(short_uuid(FEC_SERVICE_UUID), "6e40fec1");
        assert_eq!(short_uuid(FEC_NOTIFY_UUID), "6e40fec2");
    }
}
