//! Read-only Bluetooth heart-rate strap.
//!
//! Discovery reads the process-wide [`BleScanner`] table. This link still has
//! its own thread, Tokio runtime, and GATT session so a dropped strap does not
//! take the trainer with it.
//!
//! The only write is enabling notifications on Heart Rate Measurement.

use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use btleplug::api::Peripheral as _;
use btleplug::platform::Peripheral;
use futures_util::StreamExt;
use pp_ftms::{HEART_RATE_MEASUREMENT_UUID, HEART_RATE_SERVICE_UUID};
use tokio::sync::{Notify, mpsc::UnboundedReceiver};
use uuid::Uuid;

use crate::ble_scan::{
    Advertisement, BleScanner, ScanPauseGuard, ScannerAdapterWait, advertisement_matches_query,
    is_scan_collision_error,
};
use crate::heart::{Engine, InEvent, OutAction};
use crate::{ConnectionState, DiscoveredSensor, HeartRateLink, lock, sample_is_fresh};

struct TimedBpm {
    bpm: u16,
    at: Instant,
    engine_at: u64,
}

struct Shared {
    state: Mutex<ConnectionState>,
    name: Mutex<Option<String>>,
    bpm: Mutex<Option<TimedBpm>>,
    staleness: Duration,
}

impl Shared {
    fn new() -> Self {
        Self {
            state: Mutex::new(ConnectionState::Scanning),
            name: Mutex::new(None),
            bpm: Mutex::new(None),
            staleness: crate::SAMPLE_STALENESS,
        }
    }

    fn state(&self) -> ConnectionState {
        lock(&self.state).clone()
    }

    fn set_state(&self, state: ConnectionState) {
        *lock(&self.state) = state;
    }

    fn name(&self) -> Option<String> {
        lock(&self.name).clone()
    }

    fn set_name(&self, name: Option<String>) {
        *lock(&self.name) = name;
    }

    fn bpm(&self) -> Option<u16> {
        let slot = lock(&self.bpm);
        let timed = slot.as_ref()?;
        if sample_is_fresh(timed.at.elapsed(), self.staleness) {
            Some(timed.bpm)
        } else {
            None
        }
    }

    fn set_sample(&self, bpm: Option<u16>, engine_at: Option<u64>) {
        let mut slot = lock(&self.bpm);
        match (bpm, engine_at) {
            (Some(bpm), Some(engine_at)) => {
                let same = slot
                    .as_ref()
                    .is_some_and(|timed| timed.engine_at == engine_at && timed.bpm == bpm);
                if !same {
                    *slot = Some(TimedBpm {
                        bpm,
                        at: Instant::now(),
                        engine_at,
                    });
                }
            }
            _ => *slot = None,
        }
    }
}

enum Cmd {
    Connect(String),
    Disconnect,
    Rescan,
    Shutdown,
}

enum Stop {
    Shutdown,
    Disconnected,
    Lost { scan_collision: bool },
    Switch(String),
}

/// A Bluetooth heart-rate strap on BlueZ.
///
/// [`BleHeartRate::spawn`] starts scanning immediately. Drop the value to
/// disconnect and join the background thread.
pub struct BleHeartRate {
    shared: Arc<Shared>,
    cmd_tx: Option<tokio::sync::mpsc::UnboundedSender<Cmd>>,
    notify: Arc<Notify>,
    thread: Option<JoinHandle<()>>,
}

impl BleHeartRate {
    /// Scan for straps that advertise the Heart Rate Service.
    ///
    /// # Errors
    ///
    /// Returns an error when the background thread cannot be started. A missing
    /// adapter shows up later as [`ConnectionState::Failed`].
    pub fn spawn() -> Result<Self, String> {
        let shared = Arc::new(Shared::new());
        let notify = Arc::new(Notify::new());
        let (cmd_tx, cmd_rx) = tokio::sync::mpsc::unbounded_channel();
        let shared_thread = Arc::clone(&shared);
        let notify_thread = Arc::clone(&notify);
        let thread = std::thread::Builder::new()
            .name("pp-heart".into())
            .spawn(move || worker_main(shared_thread, notify_thread, cmd_rx))
            .map_err(|err| err.to_string())?;
        Ok(Self {
            shared,
            cmd_tx: Some(cmd_tx),
            notify,
            thread: Some(thread),
        })
    }
}

impl HeartRateLink for BleHeartRate {
    fn state(&self) -> ConnectionState {
        self.shared.state()
    }

    fn discovered(&self) -> Vec<DiscoveredSensor> {
        let mut found: Vec<_> = BleScanner::shared()
            .snapshot_straps()
            .into_iter()
            .map(discovered_sensor_from_ad)
            .collect();
        found.sort_by_key(|device| std::cmp::Reverse(device.rssi_dbm.unwrap_or(i16::MIN)));
        found
    }

    fn connect(&mut self, id_or_name: &str) {
        let query = id_or_name.trim();
        if query.is_empty() {
            self.shared.set_state(ConnectionState::Failed(
                "heart-rate strap id or name is empty".into(),
            ));
            return;
        }
        self.shared.set_state(ConnectionState::Connecting);
        if let Some(tx) = &self.cmd_tx {
            let _ = tx.send(Cmd::Connect(query.to_string()));
        }
        self.notify.notify_one();
    }

    fn disconnect(&mut self) {
        if let Some(tx) = &self.cmd_tx {
            let _ = tx.send(Cmd::Disconnect);
        }
        self.notify.notify_one();
    }

    fn rescan(&mut self) {
        if let Some(tx) = &self.cmd_tx {
            let _ = tx.send(Cmd::Rescan);
        }
        self.notify.notify_one();
    }

    fn bpm(&self) -> Option<u16> {
        self.shared.bpm()
    }

    fn name(&self) -> Option<String> {
        self.shared.name()
    }
}

impl Drop for BleHeartRate {
    fn drop(&mut self) {
        if let Some(tx) = self.cmd_tx.take() {
            let _ = tx.send(Cmd::Shutdown);
        }
        self.notify.notify_one();
        if let Some(handle) = self.thread.take() {
            crate::ble_radio::join_timeout(handle, Duration::from_secs(3));
        }
    }
}

fn worker_main(shared: Arc<Shared>, notify: Arc<Notify>, cmd_rx: UnboundedReceiver<Cmd>) {
    let shared_run = Arc::clone(&shared);
    crate::ble_radio::run_bluetooth_worker(
        "pp-heart-rt",
        |err| shared.set_state(ConnectionState::Failed(err)),
        || {
            shared.set_state(ConnectionState::Failed(
                "heart-rate thread panicked".to_string(),
            ));
        },
        move |runtime| {
            runtime.block_on(run(shared_run, notify, cmd_rx));
        },
    );
}

async fn run(shared: Arc<Shared>, notify: Arc<Notify>, mut cmd_rx: UnboundedReceiver<Cmd>) {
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

    let mut engine = Engine::new();
    let started = Instant::now();
    let mut pending_connect: Option<String> = None;
    let mut pending: Option<Cmd> = None;

    loop {
        if take_shutdown(&mut cmd_rx, &mut pending) {
            break;
        }
        if let Some(cmd) = pending.take() {
            match cmd {
                Cmd::Connect(query) => pending_connect = Some(query),
                Cmd::Disconnect => {
                    pending_connect = None;
                    let actions = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                    let _ = actions;
                    publish(&engine, &shared, elapsed_ms(started));
                }
                Cmd::Rescan => {
                    pending_connect = None;
                    let actions = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                    let _ = actions;
                    publish(&engine, &shared, elapsed_ms(started));
                    if !matches!(shared.state(), ConnectionState::Connected) {
                        shared.set_state(ConnectionState::Scanning);
                    }
                }
                Cmd::Shutdown => break,
            }
        }
        if let Some(query) = pending_connect.as_deref() {
            match resolve(&scanner, query).await {
                Some((peripheral, name)) => {
                    let stop = maintain(
                        peripheral,
                        name,
                        &mut engine,
                        &shared,
                        &notify,
                        &mut cmd_rx,
                        started,
                        &scanner,
                    )
                    .await;
                    match stop {
                        Stop::Shutdown => break,
                        Stop::Switch(query) => pending_connect = Some(query),
                        Stop::Disconnected => pending_connect = None,
                        Stop::Lost { .. } => {}
                    }
                    if matches!(engine.state(), ConnectionState::Connected) {
                        pending_connect = None;
                    }
                    if !matches!(shared.state(), ConnectionState::Failed(_)) {
                        if matches!(engine.state(), ConnectionState::Disconnected) {
                            shared.set_state(ConnectionState::Disconnected);
                        } else if !matches!(engine.state(), ConnectionState::Connected) {
                            shared.set_state(ConnectionState::Scanning);
                        }
                    }
                }
                None => {
                    if pending_connect.is_some() {
                        shared.set_state(ConnectionState::Scanning);
                    }
                }
            }
        }

        tokio::select! {
            cmd = cmd_rx.recv() => match cmd {
                Some(Cmd::Connect(query)) => pending_connect = Some(query),
                Some(Cmd::Disconnect) => pending = Some(Cmd::Disconnect),
                Some(Cmd::Rescan) => pending = Some(Cmd::Rescan),
                Some(Cmd::Shutdown) | None => break,
            },
            () = notify.notified() => {}
            () = tokio::time::sleep(Duration::from_millis(250)) => {}
        }
        if drain_connect_cmds(&mut cmd_rx, &mut pending_connect, &mut pending) {
            break;
        }
    }

    shared.set_state(ConnectionState::Disconnected);
}

#[allow(clippy::too_many_arguments)]
async fn maintain(
    mut peripheral: Peripheral,
    name: String,
    engine: &mut Engine,
    shared: &Shared,
    notify: &Notify,
    cmd_rx: &mut UnboundedReceiver<Cmd>,
    started: Instant,
    scanner: &Arc<BleScanner>,
) -> Stop {
    let mut pause_scan_next = false;
    loop {
        let _ = engine.handle(
            elapsed_ms(started),
            InEvent::Resolved { name: name.clone() },
        );
        publish(engine, shared, elapsed_ms(started));
        let use_pause = pause_scan_next;
        match run_once(
            &mut peripheral,
            engine,
            shared,
            notify,
            cmd_rx,
            started,
            scanner,
            use_pause,
            &name,
        )
        .await
        {
            Stop::Shutdown => return Stop::Shutdown,
            Stop::Disconnected => return Stop::Disconnected,
            Stop::Switch(query) => return Stop::Switch(query),
            Stop::Lost { scan_collision } => {
                pause_scan_next = scan_collision && !use_pause;
            }
        }
        loop {
            let now = elapsed_ms(started);
            let actions = engine.poll(now);
            publish(engine, shared, now);
            if actions
                .iter()
                .any(|action| matches!(action, OutAction::Reconnect))
            {
                break;
            }
            tokio::select! {
                cmd = cmd_rx.recv() => match cmd {
                    Some(Cmd::Shutdown) | None => return Stop::Shutdown,
                    Some(Cmd::Disconnect) => {
                        let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                        publish(engine, shared, elapsed_ms(started));
                        return Stop::Disconnected;
                    }
                    Some(Cmd::Rescan) => {
                        let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                        publish(engine, shared, elapsed_ms(started));
                        return Stop::Disconnected;
                    }
                    Some(Cmd::Connect(query)) => {
                        let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                        publish(engine, shared, elapsed_ms(started));
                        return Stop::Switch(query);
                    }
                },
                () = notify.notified() => {}
                () = tokio::time::sleep(Duration::from_millis(50)) => {}
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn run_once(
    peripheral: &mut Peripheral,
    engine: &mut Engine,
    shared: &Shared,
    notify: &Notify,
    cmd_rx: &mut UnboundedReceiver<Cmd>,
    started: Instant,
    scanner: &Arc<BleScanner>,
    use_pause: bool,
    name: &str,
) -> Stop {
    let pause_guard = if use_pause {
        eprintln!("pp-trainer: pausing discovery for heart-rate connect retry \"{name}\"");
        Some(scanner.pause_discovery_for_connect().await)
    } else {
        None
    };
    if let Err(err) = peripheral.connect().await {
        let reason = err.to_string();
        let scan_collision = is_scan_collision_error(&reason);
        let _ = engine.handle(elapsed_ms(started), InEvent::ConnectFailed { reason });
        publish(engine, shared, elapsed_ms(started));
        return Stop::Lost { scan_collision };
    }
    let notifications = match peripheral.notifications().await {
        Ok(stream) => stream,
        Err(err) => {
            let _ = peripheral.disconnect().await;
            let _ = engine.handle(
                elapsed_ms(started),
                InEvent::ConnectFailed {
                    reason: err.to_string(),
                },
            );
            publish(engine, shared, elapsed_ms(started));
            return Stop::Lost {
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
        shared,
        notify,
        cmd_rx,
        &mut rx,
        started,
        pause_guard,
    )
    .await;
    forward.abort();
    let _ = peripheral.disconnect().await;
    stop
}

#[allow(clippy::too_many_arguments)]
async fn session_loop(
    peripheral: &mut Peripheral,
    engine: &mut Engine,
    shared: &Shared,
    notify: &Notify,
    cmd_rx: &mut UnboundedReceiver<Cmd>,
    rx: &mut tokio::sync::mpsc::UnboundedReceiver<btleplug::api::ValueNotification>,
    started: Instant,
    pause_guard: Option<ScanPauseGuard>,
) -> Stop {
    let discover_res = peripheral.discover_services().await;
    drop(pause_guard);
    if let Err(err) = discover_res {
        let reason = err.to_string();
        let scan_collision = is_scan_collision_error(&reason);
        let _ = engine.handle(elapsed_ms(started), InEvent::ConnectFailed { reason });
        publish(engine, shared, elapsed_ms(started));
        return Stop::Lost { scan_collision };
    }
    let measurement = peripheral
        .characteristics()
        .into_iter()
        .any(|characteristic| characteristic.uuid == HEART_RATE_MEASUREMENT_UUID);
    let actions = engine.handle(elapsed_ms(started), InEvent::Ready { measurement });
    if let Err(err) = perform(peripheral, &actions).await {
        let _ = engine.handle(elapsed_ms(started), InEvent::ConnectFailed { reason: err });
        publish(engine, shared, elapsed_ms(started));
        return Stop::Lost {
            scan_collision: false,
        };
    }
    publish(engine, shared, elapsed_ms(started));
    if actions
        .iter()
        .any(|action| matches!(action, OutAction::Disconnect))
    {
        return Stop::Lost {
            scan_collision: false,
        };
    }

    loop {
        tokio::select! {
            cmd = cmd_rx.recv() => match cmd {
                Some(Cmd::Shutdown) | None => return Stop::Shutdown,
                Some(Cmd::Disconnect) => {
                    let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                    publish(engine, shared, elapsed_ms(started));
                    return Stop::Disconnected;
                }
                Some(Cmd::Rescan) => {
                    let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                    publish(engine, shared, elapsed_ms(started));
                    return Stop::Disconnected;
                }
                Some(Cmd::Connect(query)) => {
                    let _ = engine.handle(elapsed_ms(started), InEvent::Disconnect);
                    publish(engine, shared, elapsed_ms(started));
                    return Stop::Switch(query);
                }
            },
            note = rx.recv() => {
                match note {
                    Some(note) if note.uuid == HEART_RATE_MEASUREMENT_UUID => {
                        let _ = engine.handle(elapsed_ms(started), InEvent::Value(note.value));
                        publish(engine, shared, elapsed_ms(started));
                    }
                    Some(_) => {}
                    None => {
                        let _ = engine.handle(elapsed_ms(started), InEvent::LinkLost);
                        publish(engine, shared, elapsed_ms(started));
                        return Stop::Lost {
                            scan_collision: false,
                        };
                    }
                }
            }
            () = notify.notified() => {}
            () = tokio::time::sleep(Duration::from_millis(250)) => {
                if peripheral.is_connected().await.ok() == Some(false) {
                    let _ = engine.handle(elapsed_ms(started), InEvent::LinkLost);
                    publish(engine, shared, elapsed_ms(started));
                    return Stop::Lost {
                        scan_collision: false,
                    };
                }
                publish(engine, shared, elapsed_ms(started));
            }
        }
    }
}

async fn perform(peripheral: &Peripheral, actions: &[OutAction]) -> Result<(), String> {
    for action in actions {
        match action {
            OutAction::Subscribe => {
                let characteristic = peripheral
                    .characteristics()
                    .into_iter()
                    .find(|characteristic| characteristic.uuid == HEART_RATE_MEASUREMENT_UUID)
                    .ok_or_else(|| "missing heart rate measurement".to_string())?;
                peripheral
                    .subscribe(&characteristic)
                    .await
                    .map_err(|err| err.to_string())?;
            }
            OutAction::Disconnect | OutAction::Reconnect => {}
        }
    }
    Ok(())
}

fn publish(engine: &Engine, shared: &Shared, now_ms: u64) {
    let previous = shared.state();
    let next = engine.state();
    note_transition(&previous, &next, engine.label());
    shared.set_state(next);
    shared.set_name(engine.connected_name().map(str::to_string));
    shared.set_sample(engine.bpm(now_ms), engine.sample_at_ms(now_ms));
}

fn note_transition(previous: &ConnectionState, next: &ConnectionState, name: &str) {
    match (previous, next) {
        (ConnectionState::Connected, ConnectionState::Connected) => {}
        (_, ConnectionState::Connected) => {
            eprintln!("pp-trainer: heart-rate connected \"{name}\"");
        }
        (ConnectionState::Failed(before), ConnectionState::Failed(after)) if before == after => {}
        (_, ConnectionState::Failed(reason)) => {
            eprintln!("pp-trainer: heart-rate connect failed \"{name}\": {reason}");
        }
        _ => {}
    }
}

async fn resolve(scanner: &Arc<BleScanner>, query: &str) -> Option<(Peripheral, String)> {
    let row = scanner
        .snapshot_straps()
        .into_iter()
        .find(|row| advertisement_matches_query(query, row))?;
    let peripheral = scanner.peripheral_for_address(&row.address).await?;
    Some((peripheral, row.name))
}

fn discovered_sensor_from_ad(row: Advertisement) -> DiscoveredSensor {
    DiscoveredSensor {
        name: row.name,
        id: row.address,
        rssi_dbm: row.rssi_dbm,
    }
}

pub(crate) fn advertises_heart_rate(services: &[Uuid], service_data: &[Uuid]) -> bool {
    services.contains(&HEART_RATE_SERVICE_UUID) || service_data.contains(&HEART_RATE_SERVICE_UUID)
}

fn elapsed_ms(started: Instant) -> u64 {
    u64::try_from(started.elapsed().as_millis()).unwrap_or(u64::MAX)
}

fn take_shutdown(cmd_rx: &mut UnboundedReceiver<Cmd>, pending: &mut Option<Cmd>) -> bool {
    while let Ok(cmd) = cmd_rx.try_recv() {
        match cmd {
            Cmd::Shutdown => return true,
            other => *pending = Some(other),
        }
    }
    false
}

fn drain_connect_cmds(
    cmd_rx: &mut UnboundedReceiver<Cmd>,
    pending_connect: &mut Option<String>,
    pending: &mut Option<Cmd>,
) -> bool {
    while let Ok(cmd) = cmd_rx.try_recv() {
        match cmd {
            Cmd::Shutdown => return true,
            Cmd::Connect(query) => *pending_connect = Some(query),
            Cmd::Disconnect => *pending = Some(Cmd::Disconnect),
            Cmd::Rescan => *pending = Some(Cmd::Rescan),
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn discovered_sensor_rows_map_from_advertisement() {
        use std::collections::HashMap;

        let row = Advertisement {
            address: "AA:BB:CC:DD:EE:FF".into(),
            name: "HRM600:123".into(),
            rssi_dbm: Some(-55),
            services: vec![HEART_RATE_SERVICE_UUID],
            service_data: vec![],
            manufacturer_ids: vec![],
            manufacturer_data: HashMap::new(),
            last_seen: Instant::now(),
        };
        let listed = discovered_sensor_from_ad(row);
        assert_eq!(listed.id, "AA:BB:CC:DD:EE:FF");
        assert_eq!(listed.name, "HRM600:123");
        assert_eq!(listed.rssi_dbm, Some(-55));
    }

    #[test]
    fn only_the_heart_rate_service_is_listed() {
        assert!(advertises_heart_rate(&[HEART_RATE_SERVICE_UUID], &[]));
        assert!(advertises_heart_rate(&[], &[HEART_RATE_SERVICE_UUID]));
        assert!(!advertises_heart_rate(
            &[pp_ftms::FTMS_SERVICE_UUID, pp_ftms::uuid16(0x180A)],
            &[]
        ));
        let dishwasher = Uuid::from_u128(0x6e40_0001_b5a3_f393_e0a9_e50e_24dc_ca9e);
        assert!(!advertises_heart_rate(&[dishwasher], &[]));
    }
}
