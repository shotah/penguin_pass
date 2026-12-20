//! Linux BlueZ session for OpenBikeControl remotes.
//!
//! The game thread never waits on D-Bus. A background thread owns a Tokio
//! runtime and the btleplug adapters. Shutdown follows [`crate::ble`]: stop the
//! links, drop the adapter event stream, wait for BlueZ to remove the D-Bus
//! match, then stop the scan and drop the adapter. Dropping the stream after
//! the adapter is gone panics inside bluez-async (`No match with that id found`).
//!
//! Tests in this module stay on pure helpers. They do not call [`spawn`] and
//! they do not open BlueZ.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, mpsc};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use btleplug::api::{
    Central, CentralEvent, CharPropFlags, Manager as _, Peripheral as _, PeripheralProperties,
    ScanFilter, WriteType,
};
use btleplug::platform::{Adapter, Manager, Peripheral};
use futures_util::StreamExt;
use tokio::sync::{Notify, mpsc::UnboundedReceiver, oneshot};
use tokio::task::JoinHandle as TokioJoin;
use uuid::Uuid;

use crate::LinkState;
use crate::obc_edges::ButtonTracker;
use crate::obc_protocol::{
    HapticCommand, OBC_APP_INFO_CHAR, OBC_BUTTON_STATE_CHAR, OBC_HAPTIC_CHAR, OBC_SERVICE,
    encode_haptic, encode_penguin_pass_app_info,
};
use crate::obc_sim::{
    DiscoveredOpenBike, MAX_QUEUED_EVENTS, OpenBikeEvent, OpenBikeLink, OpenBikeTransport,
};

const RECONNECT_AFTER: Duration = Duration::from_secs(1);
/// Battery Service level, Bluetooth SIG `0x2A19`.
const BATTERY_LEVEL_CHAR: Uuid = Uuid::from_u128(0x0000_2a19_0000_1000_8000_0080_5f9b_34fb);

struct Shared {
    state: Mutex<LinkState>,
    discovered: Mutex<Vec<DiscoveredOpenBike>>,
    events: Mutex<VecDeque<OpenBikeEvent>>,
    connected: AtomicUsize,
    inflight: AtomicUsize,
    want: AtomicBool,
}

impl Shared {
    fn new() -> Self {
        Self {
            state: Mutex::new(LinkState::Scanning),
            discovered: Mutex::new(Vec::new()),
            events: Mutex::new(VecDeque::new()),
            connected: AtomicUsize::new(0),
            inflight: AtomicUsize::new(0),
            want: AtomicBool::new(false),
        }
    }

    fn state(&self) -> LinkState {
        lock(&self.state).clone()
    }

    fn set_state(&self, state: LinkState) {
        *lock(&self.state) = state;
    }

    fn discovered(&self) -> Vec<DiscoveredOpenBike> {
        lock(&self.discovered).clone()
    }

    fn set_discovered(&self, found: Vec<DiscoveredOpenBike>) {
        *lock(&self.discovered) = found;
    }

    fn push(&self, event: OpenBikeEvent) {
        enqueue(&mut lock(&self.events), event);
    }

    fn drain(&self) -> Vec<OpenBikeEvent> {
        lock(&self.events).drain(..).collect()
    }

    fn set_want(&self, want: bool) {
        self.want.store(want, Ordering::SeqCst);
    }

    fn wants(&self) -> bool {
        self.want.load(Ordering::SeqCst)
    }

    fn fail(&self, reason: &str) {
        let mut state = lock(&self.state);
        if !matches!(*state, LinkState::Unavailable) {
            *state = LinkState::Failed(reason.to_string());
        }
    }

    fn publish(&self) {
        let have_devices = !lock(&self.discovered).is_empty();
        let connected = self.connected.load(Ordering::SeqCst);
        let inflight = self.inflight.load(Ordering::SeqCst);
        let want = self.wants();
        let mut state = lock(&self.state);
        if matches!(*state, LinkState::Failed(_) | LinkState::Unavailable) {
            return;
        }
        *state = if connected > 0 {
            LinkState::Connected(connected)
        } else if want && (inflight > 0 || have_devices) {
            LinkState::Connecting
        } else {
            LinkState::Scanning
        };
    }
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

fn enqueue(events: &mut VecDeque<OpenBikeEvent>, event: OpenBikeEvent) {
    if events.len() >= MAX_QUEUED_EVENTS {
        events.pop_front();
    }
    events.push_back(event);
}

enum Cmd {
    ConnectAll,
    Disconnect,
    Haptic { id: String, command: HapticCommand },
    Shutdown,
}

struct Live {
    stop: Option<oneshot::Sender<()>>,
    haptic: Option<tokio::sync::mpsc::UnboundedSender<HapticCommand>>,
    task: TokioJoin<()>,
    stopping: bool,
}

struct BleOpenBike {
    shared: Arc<Shared>,
    cmd_tx: Option<tokio::sync::mpsc::UnboundedSender<Cmd>>,
    notify: Arc<Notify>,
    thread: Option<JoinHandle<()>>,
}

impl BleOpenBike {
    fn spawn() -> Result<Self, String> {
        let shared = Arc::new(Shared::new());
        let notify = Arc::new(Notify::new());
        let (cmd_tx, cmd_rx) = tokio::sync::mpsc::unbounded_channel();
        let shared_thread = Arc::clone(&shared);
        let notify_thread = Arc::clone(&notify);
        let thread = std::thread::Builder::new()
            .name("pp-openbike".into())
            .spawn(move || worker_main(shared_thread, notify_thread, cmd_rx))
            .map_err(|err| err.to_string())?;
        Ok(Self {
            shared,
            cmd_tx: Some(cmd_tx),
            notify,
            thread: Some(thread),
        })
    }

    fn send(&self, command: Cmd) -> Result<(), ()> {
        let Some(tx) = &self.cmd_tx else {
            return Err(());
        };
        tx.send(command).map_err(|_| ())?;
        self.notify.notify_one();
        Ok(())
    }
}

impl OpenBikeLink for BleOpenBike {
    fn state(&self) -> LinkState {
        self.shared.state()
    }

    fn discovered(&self) -> Vec<DiscoveredOpenBike> {
        self.shared.discovered()
    }

    fn connect_all(&mut self) {
        self.shared.set_want(true);
        if self.send(Cmd::ConnectAll).is_err() {
            self.shared.fail("bluetooth stopped");
        }
    }

    fn disconnect(&mut self) {
        self.shared.set_want(false);
        if self.send(Cmd::Disconnect).is_err() {
            self.shared.fail("bluetooth stopped");
        }
    }

    fn drain_events(&mut self) -> Vec<OpenBikeEvent> {
        self.shared.drain()
    }

    fn send_haptic(&mut self, id: &str, command: HapticCommand) {
        if self
            .send(Cmd::Haptic {
                id: id.to_string(),
                command,
            })
            .is_err()
        {
            self.shared.fail("bluetooth stopped");
        }
    }
}

impl Drop for BleOpenBike {
    fn drop(&mut self) {
        if let Some(tx) = self.cmd_tx.take() {
            let _ = tx.send(Cmd::Shutdown);
        }
        self.notify.notify_one();
        if let Some(handle) = self.thread.take() {
            join_timeout(handle, Duration::from_secs(3));
        }
    }
}

pub(crate) fn spawn() -> Result<Box<dyn OpenBikeLink>, String> {
    Ok(Box::new(BleOpenBike::spawn()?))
}

fn join_timeout(handle: JoinHandle<()>, timeout: Duration) {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let _ = handle.join();
        let _ = tx.send(());
    });
    let _ = rx.recv_timeout(timeout);
}

fn worker_main(shared: Arc<Shared>, notify: Arc<Notify>, cmd_rx: UnboundedReceiver<Cmd>) {
    let runtime = match tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .thread_name("pp-openbike-rt")
        .build()
    {
        Ok(runtime) => runtime,
        Err(err) => {
            shared.set_state(LinkState::Failed(err.to_string()));
            return;
        }
    };
    let shared_run = Arc::clone(&shared);
    let panicked = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        runtime.block_on(run(shared_run, notify, cmd_rx));
    }));
    if panicked.is_err() {
        shared.fail("bluetooth thread panicked");
    }
}

async fn run(shared: Arc<Shared>, notify: Arc<Notify>, mut cmd_rx: UnboundedReceiver<Cmd>) {
    let manager = match Manager::new().await {
        Ok(manager) => manager,
        Err(err) => {
            shared.fail(&err.to_string());
            return;
        }
    };
    let adapter = match first_adapter(&manager).await {
        Ok(adapter) => adapter,
        Err(err) => {
            if err == "no bluetooth adapter" {
                shared.set_state(LinkState::Unavailable);
            } else {
                shared.fail(&err);
            }
            return;
        }
    };
    // Empty filter, then match OBC_SERVICE. A UUID-only ScanFilter can hide a
    // device that puts the service in the scan response. Same approach as the
    // scan binary.
    if let Err(err) = adapter.start_scan(ScanFilter::default()).await {
        shared.fail(&err.to_string());
        return;
    }
    shared.set_state(LinkState::Scanning);
    let mut events = match adapter.events().await {
        Ok(events) => events,
        Err(err) => {
            let _ = adapter.stop_scan().await;
            shared.fail(&err.to_string());
            return;
        }
    };

    let mut live: HashMap<String, Live> = HashMap::new();
    let mut retries: HashMap<String, Instant> = HashMap::new();

    loop {
        if take_commands(&mut cmd_rx, &shared, &mut live, &mut retries) {
            break;
        }
        tokio::select! {
            cmd = cmd_rx.recv() => {
                if apply_command(cmd, &shared, &mut live, &mut retries) {
                    break;
                }
            }
            event = events.next() => {
                if let Some(event) = event
                    && advertisement_matters(&event)
                {
                    refresh_discovered(&adapter, &shared).await;
                }
            }
            () = notify.notified() => {}
            () = tokio::time::sleep(Duration::from_millis(250)) => {
                refresh_discovered(&adapter, &shared).await;
            }
        }
        if take_commands(&mut cmd_rx, &shared, &mut live, &mut retries) {
            break;
        }
        reap(&mut live, &mut retries, shared.wants());
        if shared.wants() {
            connect_new(&adapter, &shared, &mut live, &mut retries).await;
        } else {
            stop_sessions(&mut live);
        }
        shared.publish();
    }

    stop_sessions(&mut live);
    finish_tasks(&mut live).await;
    // Drop the event stream before the adapter. See the module note.
    drop(events);
    tokio::time::sleep(Duration::from_millis(250)).await;
    let _ = adapter.stop_scan().await;
    let mut state = lock(&shared.state);
    if !matches!(*state, LinkState::Failed(_) | LinkState::Unavailable) {
        *state = LinkState::Idle;
    }
}

fn take_commands(
    cmd_rx: &mut UnboundedReceiver<Cmd>,
    shared: &Shared,
    live: &mut HashMap<String, Live>,
    retries: &mut HashMap<String, Instant>,
) -> bool {
    while let Ok(cmd) = cmd_rx.try_recv() {
        if apply_command(Some(cmd), shared, live, retries) {
            return true;
        }
    }
    false
}

fn apply_command(
    cmd: Option<Cmd>,
    shared: &Shared,
    live: &mut HashMap<String, Live>,
    retries: &mut HashMap<String, Instant>,
) -> bool {
    match cmd {
        Some(Cmd::ConnectAll) => shared.set_want(true),
        Some(Cmd::Disconnect) => {
            shared.set_want(false);
            retries.clear();
            stop_sessions(live);
        }
        Some(Cmd::Haptic { id, command }) => {
            if let Some(slot) = live.get(&id)
                && let Some(tx) = &slot.haptic
            {
                let _ = tx.send(command);
            }
        }
        Some(Cmd::Shutdown) | None => return true,
    }
    false
}

fn stop_sessions(live: &mut HashMap<String, Live>) {
    for slot in live.values_mut() {
        signal_stop(slot);
    }
}

fn signal_stop(slot: &mut Live) {
    slot.stopping = true;
    if let Some(tx) = slot.stop.take() {
        let _ = tx.send(());
    }
}

fn reap(live: &mut HashMap<String, Live>, retries: &mut HashMap<String, Instant>, want: bool) {
    let finished: Vec<String> = live
        .iter()
        .filter(|(_, slot)| slot.task.is_finished())
        .map(|(id, _)| id.clone())
        .collect();
    for id in finished {
        let Some(slot) = live.remove(&id) else {
            continue;
        };
        if want && !slot.stopping {
            retries.insert(id, Instant::now() + RECONNECT_AFTER);
        }
    }
}

async fn finish_tasks(live: &mut HashMap<String, Live>) {
    stop_sessions(live);
    let mut pending: Vec<TokioJoin<()>> = live.drain().map(|(_, slot)| slot.task).collect();
    let deadline = Instant::now() + Duration::from_secs(2);
    loop {
        pending.retain(|task| !task.is_finished());
        if pending.is_empty() {
            return;
        }
        if Instant::now() >= deadline {
            for task in pending {
                task.abort();
            }
            return;
        }
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
}

async fn connect_new(
    adapter: &Adapter,
    shared: &Arc<Shared>,
    live: &mut HashMap<String, Live>,
    retries: &mut HashMap<String, Instant>,
) {
    let found = shared.discovered();
    if found.is_empty() {
        return;
    }
    let Ok(mut peripherals) = adapter.peripherals().await else {
        return;
    };
    for device in found {
        if live.contains_key(&device.id) {
            continue;
        }
        if retries
            .get(&device.id)
            .is_some_and(|when| Instant::now() < *when)
        {
            continue;
        }
        let Some(index) = index_of(&peripherals, &device.id).await else {
            continue;
        };
        retries.remove(&device.id);
        let peripheral = peripherals.swap_remove(index);
        let (stop_tx, stop_rx) = oneshot::channel();
        let (haptic_tx, haptic_rx) = tokio::sync::mpsc::unbounded_channel();
        let task = tokio::spawn(run_session(
            peripheral,
            device.id.clone(),
            device.name.clone(),
            Arc::clone(shared),
            stop_rx,
            haptic_rx,
        ));
        live.insert(
            device.id,
            Live {
                stop: Some(stop_tx),
                haptic: Some(haptic_tx),
                task,
                stopping: false,
            },
        );
    }
}

async fn index_of(peripherals: &[Peripheral], id: &str) -> Option<usize> {
    for (index, peripheral) in peripherals.iter().enumerate() {
        let Ok(Some(props)) = peripheral.properties().await else {
            continue;
        };
        if props.address.to_string() == id {
            return Some(index);
        }
    }
    None
}

async fn run_session(
    peripheral: Peripheral,
    id: String,
    name: String,
    shared: Arc<Shared>,
    mut stop: oneshot::Receiver<()>,
    haptic_rx: tokio::sync::mpsc::UnboundedReceiver<HapticCommand>,
) {
    let mut guard = FlightGuard::begin(Arc::clone(&shared), id, name);
    tokio::select! {
        result = session_body(&peripheral, &mut guard, haptic_rx) => {
            if let Err(err) = result {
                eprintln!(
                    "pp-openbike: connect failed \"{}\": {err}",
                    guard.name
                );
            }
        }
        _ = &mut stop => {}
    }
    cleanup(&peripheral).await;
}

async fn session_body(
    peripheral: &Peripheral,
    guard: &mut FlightGuard,
    mut haptic_rx: tokio::sync::mpsc::UnboundedReceiver<HapticCommand>,
) -> Result<(), String> {
    let (mut notes, haptic_char, battery_char) = open_link(peripheral).await?;
    guard.mark_connected();
    if let Some(characteristic) = battery_char.as_ref() {
        read_battery(peripheral, characteristic, guard).await;
    }
    let mut tracker = ButtonTracker::new();
    let mut haptic_open = true;
    loop {
        tokio::select! {
            note = notes.next() => {
                let Some(note) = note else {
                    break;
                };
                if note.uuid == BATTERY_LEVEL_CHAR {
                    push_battery(guard, &note.value);
                    continue;
                }
                if note.uuid != OBC_BUTTON_STATE_CHAR {
                    continue;
                }
                for event in tracker.apply(&guard.id, &note.value) {
                    guard.shared.push(event);
                }
            }
            command = haptic_rx.recv(), if haptic_open => {
                let Some(command) = command else {
                    haptic_open = false;
                    continue;
                };
                if let Some(characteristic) = haptic_char.as_ref() {
                    write_haptic(peripheral, characteristic, command).await;
                }
            }
        }
    }
    drop(notes);
    Ok(())
}

async fn open_link(
    peripheral: &Peripheral,
) -> Result<
    (
        impl futures_util::Stream<Item = btleplug::api::ValueNotification> + use<>,
        Option<btleplug::api::Characteristic>,
        Option<btleplug::api::Characteristic>,
    ),
    String,
> {
    if !peripheral
        .is_connected()
        .await
        .map_err(|err| err.to_string())?
    {
        match tokio::time::timeout(Duration::from_secs(10), peripheral.connect()).await {
            Ok(Ok(())) => {}
            Ok(Err(err)) => return Err(err.to_string()),
            Err(_) => return Err("connection timed out".to_string()),
        }
    }
    peripheral
        .discover_services()
        .await
        .map_err(|err| err.to_string())?;
    let chars = peripheral.characteristics();
    let button_char = chars
        .iter()
        .find(|characteristic| characteristic.uuid == OBC_BUTTON_STATE_CHAR)
        .cloned()
        .ok_or_else(|| "missing OpenBikeControl button-state characteristic".to_string())?;
    peripheral
        .subscribe(&button_char)
        .await
        .map_err(|err| err.to_string())?;
    if let Some(app_info) = chars
        .iter()
        .find(|characteristic| characteristic.uuid == OBC_APP_INFO_CHAR)
        .cloned()
    {
        write_app_info(peripheral, &app_info).await;
    }
    let haptic_char = chars
        .iter()
        .find(|characteristic| characteristic.uuid == OBC_HAPTIC_CHAR)
        .cloned();
    let battery_char = chars
        .iter()
        .find(|characteristic| characteristic.uuid == BATTERY_LEVEL_CHAR)
        .cloned();
    if let Some(characteristic) = battery_char.as_ref()
        && characteristic.properties.contains(CharPropFlags::NOTIFY)
    {
        let _ = peripheral.subscribe(characteristic).await;
    }
    let notes = peripheral
        .notifications()
        .await
        .map_err(|err| err.to_string())?;
    Ok((notes, haptic_char, battery_char))
}

fn battery_percent(raw: &[u8]) -> Option<u8> {
    raw.first().copied().filter(|percent| *percent <= 100)
}

fn push_battery(guard: &FlightGuard, raw: &[u8]) {
    let Some(percent) = battery_percent(raw) else {
        return;
    };
    guard.shared.push(OpenBikeEvent::Battery {
        id: guard.id.clone(),
        name: guard.name.clone(),
        percent,
    });
}

async fn read_battery(
    peripheral: &Peripheral,
    characteristic: &btleplug::api::Characteristic,
    guard: &FlightGuard,
) {
    if !characteristic.properties.contains(CharPropFlags::READ) {
        return;
    }
    let Ok(Ok(value)) =
        tokio::time::timeout(Duration::from_secs(2), peripheral.read(characteristic)).await
    else {
        return;
    };
    push_battery(guard, &value);
}

async fn write_app_info(peripheral: &Peripheral, characteristic: &btleplug::api::Characteristic) {
    let payload = encode_penguin_pass_app_info(env!("CARGO_PKG_VERSION"));
    let write_type = if characteristic
        .properties
        .contains(CharPropFlags::WRITE_WITHOUT_RESPONSE)
    {
        WriteType::WithoutResponse
    } else {
        WriteType::WithResponse
    };
    if peripheral
        .write(characteristic, &payload, write_type)
        .await
        .is_ok()
    {
        return;
    }
    // Spec: retry after the connection settles. A failed write must not drop
    // the button-state subscription.
    tokio::time::sleep(Duration::from_millis(250)).await;
    if let Err(err) = peripheral.write(characteristic, &payload, write_type).await {
        eprintln!("pp-openbike: app-info write failed: {err}");
    }
}

async fn write_haptic(
    peripheral: &Peripheral,
    characteristic: &btleplug::api::Characteristic,
    command: HapticCommand,
) {
    let payload = encode_haptic(command);
    let write_type = if characteristic
        .properties
        .contains(CharPropFlags::WRITE_WITHOUT_RESPONSE)
    {
        WriteType::WithoutResponse
    } else {
        WriteType::WithResponse
    };
    if let Err(err) = peripheral.write(characteristic, &payload, write_type).await {
        eprintln!("pp-openbike: haptic write failed: {err}");
    }
}

async fn cleanup(peripheral: &Peripheral) {
    let _ = tokio::time::timeout(Duration::from_secs(2), async {
        for characteristic in peripheral.characteristics() {
            let _ = peripheral.unsubscribe(&characteristic).await;
        }
        let _ = peripheral.disconnect().await;
    })
    .await;
}

struct FlightGuard {
    shared: Arc<Shared>,
    id: String,
    name: String,
    connected: bool,
}

impl FlightGuard {
    fn begin(shared: Arc<Shared>, id: String, name: String) -> Self {
        shared.inflight.fetch_add(1, Ordering::SeqCst);
        shared.publish();
        Self {
            shared,
            id,
            name,
            connected: false,
        }
    }

    fn mark_connected(&mut self) {
        if self.connected {
            return;
        }
        self.connected = true;
        self.shared.connected.fetch_add(1, Ordering::SeqCst);
        eprintln!("pp-openbike: connected \"{}\" id={}", self.name, self.id);
        self.shared.push(OpenBikeEvent::Connected {
            id: self.id.clone(),
            name: self.name.clone(),
        });
        self.shared.publish();
    }
}

impl Drop for FlightGuard {
    fn drop(&mut self) {
        self.shared.inflight.fetch_sub(1, Ordering::SeqCst);
        if self.connected {
            self.shared.connected.fetch_sub(1, Ordering::SeqCst);
            eprintln!("pp-openbike: disconnected \"{}\" id={}", self.name, self.id);
            self.shared.push(OpenBikeEvent::Disconnected {
                id: self.id.clone(),
                name: self.name.clone(),
            });
        }
        self.shared.publish();
    }
}

async fn first_adapter(manager: &Manager) -> Result<Adapter, String> {
    let mut adapters = manager.adapters().await.map_err(|err| err.to_string())?;
    adapters.pop().ok_or_else(|| "no bluetooth adapter".into())
}

async fn refresh_discovered(adapter: &Adapter, shared: &Shared) {
    let Ok(peripherals) = adapter.peripherals().await else {
        return;
    };
    let mut found = Vec::new();
    for peripheral in peripherals {
        let Ok(Some(props)) = peripheral.properties().await else {
            continue;
        };
        if !advertises_obc(&props) {
            continue;
        }
        let id = props.address.to_string();
        found.push(DiscoveredOpenBike {
            name: device_name(&props, &id),
            id,
            rssi_dbm: props.rssi,
            manufacturer: None,
            model: None,
            transport: OpenBikeTransport::Ble,
        });
    }
    sort_discovered(&mut found);
    shared.set_discovered(found);
}

fn advertises_obc(props: &PeripheralProperties) -> bool {
    advertises_obc_ids(&props.services, props.service_data.keys().copied())
}

fn advertises_obc_ids(services: &[Uuid], service_data: impl IntoIterator<Item = Uuid>) -> bool {
    services.contains(&OBC_SERVICE) || service_data.into_iter().any(|uuid| uuid == OBC_SERVICE)
}

fn device_name(props: &PeripheralProperties, id: &str) -> String {
    props
        .local_name
        .clone()
        .filter(|name| !name.is_empty())
        .or_else(|| {
            props
                .advertisement_name
                .clone()
                .filter(|name| !name.is_empty())
        })
        .unwrap_or_else(|| id.to_string())
}

pub(crate) fn sort_discovered(found: &mut [DiscoveredOpenBike]) {
    found.sort_by(|left, right| {
        let rssi = right
            .rssi_dbm
            .unwrap_or(i16::MIN)
            .cmp(&left.rssi_dbm.unwrap_or(i16::MIN));
        rssi.then_with(|| left.id.cmp(&right.id))
    });
}

fn advertisement_matters(event: &CentralEvent) -> bool {
    matches!(
        event,
        CentralEvent::DeviceDiscovered(_)
            | CentralEvent::DeviceUpdated(_)
            | CentralEvent::ManufacturerDataAdvertisement { .. }
            | CentralEvent::ServiceDataAdvertisement { .. }
            | CentralEvent::ServicesAdvertisement { .. }
            | CentralEvent::RssiUpdate { .. }
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ID_SHIFT_UP;
    use crate::obc_protocol::STATE_PRESSED;

    fn device(id: &str, rssi: Option<i16>) -> DiscoveredOpenBike {
        DiscoveredOpenBike {
            id: id.to_string(),
            name: id.to_string(),
            rssi_dbm: rssi,
            manufacturer: None,
            model: None,
            transport: OpenBikeTransport::Ble,
        }
    }

    fn props(local_name: Option<&str>, advertisement_name: Option<&str>) -> PeripheralProperties {
        PeripheralProperties {
            address: btleplug::api::BDAddr::from([0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff]),
            address_type: None,
            local_name: local_name.map(str::to_string),
            advertisement_name: advertisement_name.map(str::to_string),
            appearance: None,
            tx_power_level: None,
            rssi: Some(-40),
            manufacturer_data: HashMap::new(),
            service_data: HashMap::new(),
            services: Vec::new(),
            class: None,
        }
    }

    #[test]
    fn strongest_signal_is_listed_first() {
        let mut found = vec![
            device("BB", Some(-80)),
            device("AA", None),
            device("CC", Some(-40)),
            device("DD", Some(-40)),
        ];
        sort_discovered(&mut found);
        let ids: Vec<_> = found.into_iter().map(|device| device.id).collect();
        assert_eq!(ids, ["CC", "DD", "BB", "AA"]);
    }

    #[test]
    fn service_uuid_in_advertisement_or_service_data_matches() {
        assert!(advertises_obc_ids(&[OBC_SERVICE], []));
        assert!(advertises_obc_ids(&[], [OBC_SERVICE]));
        assert!(!advertises_obc_ids(&[], []));
        assert!(!advertises_obc_ids(
            &[Uuid::from_u128(0x0000_180f_0000_1000_8000_0080_5f9b_34fb)],
            []
        ));
    }

    #[test]
    fn nameless_advertisement_falls_back_to_the_address() {
        let named = props(Some("SB200"), Some("other"));
        assert_eq!(device_name(&named, "AA:BB"), "SB200");
        let advertised = props(Some(""), Some("BikeControl"));
        assert_eq!(device_name(&advertised, "AA:BB"), "BikeControl");
        let empty = props(None, Some(""));
        assert_eq!(
            device_name(&empty, "AA:BB:CC:DD:EE:FF"),
            "AA:BB:CC:DD:EE:FF"
        );
    }

    #[test]
    fn battery_level_byte_is_a_percent() {
        assert_eq!(battery_percent(&[85]), Some(85));
        assert_eq!(battery_percent(&[0]), Some(0));
        assert_eq!(battery_percent(&[100]), Some(100));
        assert_eq!(battery_percent(&[]), None);
        assert_eq!(battery_percent(&[101]), None);
    }

    #[test]
    fn queue_drops_the_oldest_past_the_cap() {
        let shared = Shared::new();
        for i in 0..=MAX_QUEUED_EVENTS {
            shared.push(OpenBikeEvent::Press {
                id: format!("{i}"),
                button_id: ID_SHIFT_UP,
                state: STATE_PRESSED,
            });
        }
        let events = shared.drain();
        assert_eq!(events.len(), MAX_QUEUED_EVENTS);
        assert!(matches!(
            &events[0],
            OpenBikeEvent::Press { id, .. } if id == "1"
        ));
        assert!(matches!(
            events.last(),
            Some(OpenBikeEvent::Press { id, .. }) if id == &MAX_QUEUED_EVENTS.to_string()
        ));
        assert!(shared.drain().is_empty());
    }
}
