//! Process-wide BlueZ discovery and a live advertisement table.
//!
//! Trainer, heart-rate, and controller GATT links read this table for pairing
//! lists and connect lookup. Each link still owns its own GATT session.

use std::collections::{BTreeSet, HashMap};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use btleplug::api::{Central, CentralEvent, Peripheral as _, ScanFilter};
use btleplug::platform::{Adapter, Manager, Peripheral};
use futures_util::StreamExt;
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender, unbounded_channel};
use uuid::Uuid;

use crate::ble::advertises_trainer;
use crate::ble_radio::{device_name, first_adapter, join_timeout, run_bluetooth_worker};
use crate::heart_ble::advertises_heart_rate;
use crate::{enter_bluetooth_setup, lock};

static SCANNER: OnceLock<Arc<BleScanner>> = OnceLock::new();

/// Outcome of [`BleScanner::wait_for_adapter`]. GATT links map this to their own states.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ScannerAdapterWait {
    /// The scanner worker opened the process adapter.
    Ready,
    /// No adapter is present (BlueZ reported none).
    Unavailable,
    /// Manager or adapter setup failed for another reason.
    Failed(String),
}

/// True when the OS exposed a real Bluetooth MAC.
///
/// Empty and `00:00:00:00:00:00` mean the stack hid the address (Core Bluetooth
/// on macOS and iOS).
fn os_address_is_mac(address: &str) -> bool {
    let address = address.trim();
    !address.is_empty() && !address.eq_ignore_ascii_case("00:00:00:00:00:00")
}

/// Stable table and pairing key for one peripheral.
///
/// A real OS MAC stays the key so existing Linux and Windows `last_trainer_id`
/// and `heart_rate_id` values keep matching. When the OS hides the MAC, the
/// key is the btleplug platform PeripheralId string (a UUID on Apple
/// platforms). Returns `None` when the MAC is hidden and `platform_id` is empty.
pub fn advertisement_device_key(os_address: &str, platform_id: &str) -> Option<String> {
    if os_address_is_mac(os_address) {
        Some(os_address.trim().to_string())
    } else {
        let platform_id = platform_id.trim();
        if platform_id.is_empty() {
            None
        } else {
            Some(platform_id.to_string())
        }
    }
}

/// True when `query` matches `address` (the stable device key, ignore ASCII
/// case) or is a case-insensitive substring of `name`.
pub fn advertisement_matches_query_parts(query: &str, address: &str, name: &str) -> bool {
    let needle = query.to_ascii_lowercase();
    address.eq_ignore_ascii_case(query) || name.to_ascii_lowercase().contains(&needle)
}

/// Same match rule trainer and heart `resolve` use on an advertisement row.
pub fn advertisement_matches_query(query: &str, row: &Advertisement) -> bool {
    advertisement_matches_query_parts(query, &row.address, &row.name)
}

/// True when a connect or service-discovery failure likely collided with BLE scan.
pub fn is_scan_collision_error(reason: &str) -> bool {
    let lower = reason.to_ascii_lowercase();
    if lower.contains("connection timed out") {
        return false;
    }
    lower.contains("le-connection-abort")
        || lower.contains("service discovery timed out")
        || lower.contains("operation already in progress")
        || lower.contains("in progress")
}

/// Sorts rows strongest RSSI first. Missing RSSI sorts below any measured value.
pub fn sort_advertisements_by_rssi(rows: &mut [Advertisement]) {
    rows.sort_by_key(|row| std::cmp::Reverse(row.rssi_dbm.unwrap_or(i16::MIN)));
}

/// One BLE advertisement row, keyed by [`Self::address`] in the table.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Advertisement {
    /// Stable device key: a real MAC such as `AA:BB:CC:DD:EE:FF`, or the
    /// platform PeripheralId when the OS hides the MAC.
    pub address: String,
    /// Advertised name, or the device key when the peripheral has none.
    pub name: String,
    /// Received signal strength, in dBm, when the adapter reported it.
    pub rssi_dbm: Option<i16>,
    /// GATT service UUIDs from the advertisement and scan response.
    pub services: Vec<Uuid>,
    /// Service UUIDs that arrived with service data in the advertisement.
    pub service_data: Vec<Uuid>,
    /// Manufacturer company identifiers when BlueZ reported them.
    pub manufacturer_ids: Vec<u16>,
    /// Manufacturer-specific payload bytes keyed by company id.
    pub manufacturer_data: HashMap<u16, Vec<u8>>,
    /// When this row last changed.
    pub last_seen: Instant,
}

/// Snapshot of every advertisement the scanner has seen on this process.
#[derive(Debug, Default, Clone)]
pub struct AdvertisementTable {
    rows: HashMap<String, Row>,
}

#[derive(Debug, Clone)]
struct Row {
    address: String,
    name: String,
    rssi_dbm: Option<i16>,
    services: BTreeSet<Uuid>,
    service_data: BTreeSet<Uuid>,
    manufacturer_ids: BTreeSet<u16>,
    manufacturer_data: HashMap<u16, Vec<u8>>,
    last_seen: Instant,
}

enum ScanPatch {
    None,
    Services(Vec<Uuid>),
    ServiceData(HashMap<Uuid, Vec<u8>>),
    Manufacturer(HashMap<u16, Vec<u8>>),
    Rssi(i16),
}

/// Process-wide discovery owner. Snapshots do not wait on the radio.
pub struct BleScanner {
    inner: Arc<Inner>,
}

struct Inner {
    table: Mutex<AdvertisementTable>,
    scan_need: AtomicUsize,
    scan_pause: AtomicUsize,
    cmd_tx: Mutex<Option<UnboundedSender<WorkerCmd>>>,
    worker: Mutex<Option<JoinHandle<()>>>,
    shutting_down: AtomicBool,
    scan_running: AtomicBool,
    adapter_ready: AtomicBool,
    adapter_error: Mutex<Option<String>>,
}

enum WorkerCmd {
    Shutdown,
    ScanNeedChanged,
    PauseScan {
        reply: tokio::sync::oneshot::Sender<()>,
    },
    LookupPeripheral {
        address: String,
        reply: tokio::sync::oneshot::Sender<Option<Peripheral>>,
    },
}

/// Holds one client interest in keeping discovery active.
pub struct ScanNeedGuard {
    scanner: Arc<BleScanner>,
}

impl Drop for ScanNeedGuard {
    fn drop(&mut self) {
        self.scanner.release_scan_need();
    }
}

/// Temporarily pauses discovery for a GATT connect attempt. Drops resume scanning.
pub struct ScanPauseGuard {
    scanner: Arc<BleScanner>,
}

impl Drop for ScanPauseGuard {
    fn drop(&mut self) {
        self.scanner.release_scan_pause();
    }
}

impl BleScanner {
    /// Returns the process-wide scanner, starting the background worker on first use.
    pub fn shared() -> Arc<Self> {
        SCANNER.get_or_init(|| Arc::new(BleScanner::new())).clone()
    }

    /// Increments discovery need. Discovery restarts if it had stopped.
    pub fn need_scan(self: &Arc<Self>) -> ScanNeedGuard {
        self.inner.ensure_worker();
        self.inner.bump_scan_need();
        ScanNeedGuard {
            scanner: Arc::clone(self),
        }
    }

    /// Copies every known advertisement.
    pub fn snapshot_advertisements(&self) -> Vec<Advertisement> {
        lock(&self.inner.table).snapshot_all()
    }

    /// Copies advertisements that match the trainer software filter (FTMS, Cycling Power, or FE-C).
    pub fn snapshot_trainers(&self) -> Vec<Advertisement> {
        lock(&self.inner.table)
            .snapshot_all()
            .into_iter()
            .filter(|row| advertises_trainer(&row.services, &row.service_data))
            .collect()
    }

    /// True after the scanner worker has opened the process adapter.
    pub fn adapter_ready(&self) -> bool {
        self.inner.adapter_ready.load(Ordering::Acquire)
    }

    /// Set when the scanner worker could not open BlueZ or the adapter.
    pub fn adapter_error(&self) -> Option<String> {
        lock(&self.inner.adapter_error).clone()
    }

    /// Waits until the scanner adapter is ready or setup failed. Does not open BlueZ itself.
    pub async fn wait_for_adapter(&self) -> ScannerAdapterWait {
        const POLL_MS: u64 = 50;
        const MAX_POLLS: u32 = 40;
        for _ in 0..MAX_POLLS {
            if let Some(err) = self.adapter_error() {
                return if err == "no bluetooth adapter" {
                    ScannerAdapterWait::Unavailable
                } else {
                    ScannerAdapterWait::Failed(err)
                };
            }
            if self.adapter_ready() {
                return ScannerAdapterWait::Ready;
            }
            tokio::time::sleep(Duration::from_millis(POLL_MS)).await;
        }
        if self.adapter_ready() {
            return ScannerAdapterWait::Ready;
        }
        match self.adapter_error() {
            Some(err) if err == "no bluetooth adapter" => ScannerAdapterWait::Unavailable,
            Some(err) => ScannerAdapterWait::Failed(err),
            None => ScannerAdapterWait::Unavailable,
        }
    }

    /// Returns a peripheral from the scanner adapter for a table device key.
    pub async fn peripheral_for_address(self: &Arc<Self>, address: &str) -> Option<Peripheral> {
        self.inner.ensure_worker();
        let (reply_tx, reply_rx) = tokio::sync::oneshot::channel();
        let cmd = WorkerCmd::LookupPeripheral {
            address: address.to_string(),
            reply: reply_tx,
        };
        let tx = lock(&self.inner.cmd_tx).clone()?;
        if tx.send(cmd).is_err() {
            return None;
        }
        reply_rx.await.ok().flatten()
    }

    /// Copies advertisements for the Heart Rate service (`0x180D`).
    pub fn snapshot_straps(&self) -> Vec<Advertisement> {
        lock(&self.inner.table)
            .snapshot_all()
            .into_iter()
            .filter(|row| advertises_heart_rate(&row.services, &row.service_data))
            .collect()
    }

    /// Stops discovery and tears down the BlueZ worker. For process exit only.
    pub fn shutdown(&self) {
        self.inner.shutdown();
    }

    pub(crate) fn release_scan_need(self: &Arc<Self>) {
        self.inner.release_scan_need();
    }

    /// Pauses discovery across `connect` and `discover_services`. Does not start the worker.
    pub async fn pause_discovery_for_connect(self: &Arc<Self>) -> ScanPauseGuard {
        self.inner.scan_pause.fetch_add(1, Ordering::AcqRel);
        let guard = ScanPauseGuard {
            scanner: Arc::clone(self),
        };
        let tx = lock(&self.inner.cmd_tx).clone();
        if let Some(tx) = tx {
            let (reply_tx, reply_rx) = tokio::sync::oneshot::channel();
            let cmd = WorkerCmd::PauseScan { reply: reply_tx };
            if tx.send(cmd).is_ok() {
                let _ = tokio::time::timeout(Duration::from_secs(2), reply_rx).await;
            }
        }
        guard
    }

    pub(crate) fn release_scan_pause(self: &Arc<Self>) {
        self.inner.release_scan_pause();
    }

    #[cfg(test)]
    pub(crate) fn scan_wanted_for_test(&self) -> bool {
        self.inner.scan_wanted()
    }

    #[cfg(test)]
    pub(crate) fn bump_scan_need_for_test(self: &Arc<Self>) {
        self.inner.scan_need.fetch_add(1, Ordering::AcqRel);
    }

    #[cfg(test)]
    pub(crate) fn acquire_scan_pause_for_test(self: &Arc<Self>) -> ScanPauseGuard {
        self.inner.scan_pause.fetch_add(1, Ordering::AcqRel);
        ScanPauseGuard {
            scanner: Arc::clone(self),
        }
    }

    #[cfg(test)]
    pub(crate) fn table_for_test(&self) -> std::sync::MutexGuard<'_, AdvertisementTable> {
        lock(&self.inner.table)
    }

    pub(crate) fn new() -> Self {
        Self {
            inner: Arc::new(Inner {
                table: Mutex::new(AdvertisementTable::default()),
                scan_need: AtomicUsize::new(0),
                scan_pause: AtomicUsize::new(0),
                cmd_tx: Mutex::new(None),
                worker: Mutex::new(None),
                shutting_down: AtomicBool::new(false),
                scan_running: AtomicBool::new(false),
                adapter_ready: AtomicBool::new(false),
                adapter_error: Mutex::new(None),
            }),
        }
    }
}

impl AdvertisementTable {
    /// Merges a full property snapshot into the row for the stable device key.
    pub fn upsert_from_properties(
        &mut self,
        props: &btleplug::api::PeripheralProperties,
        platform_id: &str,
        now: Instant,
    ) {
        let Some(address) = advertisement_device_key(&props.address.to_string(), platform_id)
        else {
            return;
        };
        let name = device_name(props, &address);
        let row = self.rows.entry(address.clone()).or_insert_with(|| Row {
            address,
            name: name.clone(),
            rssi_dbm: None,
            services: BTreeSet::new(),
            service_data: BTreeSet::new(),
            manufacturer_ids: BTreeSet::new(),
            manufacturer_data: HashMap::new(),
            last_seen: now,
        });
        row.name = name;
        if let Some(rssi) = props.rssi {
            row.rssi_dbm = Some(rssi);
        }
        row.services.extend(props.services.iter().copied());
        row.service_data.extend(props.service_data.keys().copied());
        row.manufacturer_ids
            .extend(props.manufacturer_data.keys().copied());
        row.manufacturer_data.extend(
            props
                .manufacturer_data
                .iter()
                .map(|(id, bytes)| (*id, bytes.clone())),
        );
        row.last_seen = now;
    }

    /// Applies the same advertisement events the trainer scan already reacts to.
    pub fn note_central_event(
        &mut self,
        event: &CentralEvent,
        props: Option<&btleplug::api::PeripheralProperties>,
        platform_id: Option<&str>,
        now: Instant,
    ) {
        let patch = match event {
            CentralEvent::DeviceDiscovered(_) | CentralEvent::DeviceUpdated(_) => ScanPatch::None,
            CentralEvent::ServicesAdvertisement { services, .. } => {
                ScanPatch::Services(services.clone())
            }
            CentralEvent::ServiceDataAdvertisement { service_data, .. } => {
                ScanPatch::ServiceData(service_data.clone())
            }
            CentralEvent::ManufacturerDataAdvertisement {
                manufacturer_data, ..
            } => ScanPatch::Manufacturer(manufacturer_data.clone()),
            CentralEvent::RssiUpdate { rssi, .. } => ScanPatch::Rssi(*rssi),
            _ => return,
        };
        let Some(props) = props else {
            return;
        };
        let Some(address) =
            advertisement_device_key(&props.address.to_string(), platform_id.unwrap_or(""))
        else {
            return;
        };
        let row = self.rows.entry(address.clone()).or_insert_with(|| Row {
            address: address.clone(),
            name: device_name(props, &address),
            rssi_dbm: props.rssi,
            services: BTreeSet::new(),
            service_data: BTreeSet::new(),
            manufacturer_ids: BTreeSet::new(),
            manufacturer_data: HashMap::new(),
            last_seen: now,
        });
        match patch {
            ScanPatch::None => {
                row.name = device_name(props, &address);
                if let Some(rssi) = props.rssi {
                    row.rssi_dbm = Some(rssi);
                }
                row.services.extend(props.services.iter().copied());
                row.service_data.extend(props.service_data.keys().copied());
                row.manufacturer_ids
                    .extend(props.manufacturer_data.keys().copied());
                row.manufacturer_data.extend(
                    props
                        .manufacturer_data
                        .iter()
                        .map(|(id, bytes)| (*id, bytes.clone())),
                );
            }
            ScanPatch::Services(services) => {
                row.services.extend(services);
            }
            ScanPatch::ServiceData(service_data) => {
                row.service_data.extend(service_data.keys().copied());
            }
            ScanPatch::Manufacturer(manufacturer_data) => {
                row.manufacturer_ids
                    .extend(manufacturer_data.keys().copied());
                row.manufacturer_data.extend(manufacturer_data);
            }
            ScanPatch::Rssi(rssi) => row.rssi_dbm = Some(rssi),
        }
        row.last_seen = now;
    }

    pub fn snapshot_all(&self) -> Vec<Advertisement> {
        let mut rows: Vec<Advertisement> = self.rows.values().map(Row::as_snapshot).collect();
        sort_advertisements_by_rssi(&mut rows);
        rows
    }
}

impl Row {
    fn as_snapshot(&self) -> Advertisement {
        Advertisement {
            address: self.address.clone(),
            name: self.name.clone(),
            rssi_dbm: self.rssi_dbm,
            services: self.services.iter().copied().collect(),
            service_data: self.service_data.iter().copied().collect(),
            manufacturer_ids: self.manufacturer_ids.iter().copied().collect(),
            manufacturer_data: self.manufacturer_data.clone(),
            last_seen: self.last_seen,
        }
    }
}

/// Stops the shared scanner. Safe to call when it was never started.
pub fn shutdown_ble_scanner() {
    if let Some(scanner) = SCANNER.get() {
        scanner.shutdown();
    }
}

fn is_advertisement_event(event: &CentralEvent) -> bool {
    matches!(
        event,
        CentralEvent::DeviceDiscovered(_)
            | CentralEvent::DeviceUpdated(_)
            | CentralEvent::ServicesAdvertisement { .. }
            | CentralEvent::ServiceDataAdvertisement { .. }
            | CentralEvent::ManufacturerDataAdvertisement { .. }
            | CentralEvent::RssiUpdate { .. }
    )
}

impl Inner {
    fn ensure_worker(self: &Arc<Self>) {
        if self.shutting_down.load(Ordering::Acquire) {
            return;
        }
        let mut worker = lock(&self.worker);
        if worker.is_some() {
            return;
        }
        let (cmd_tx, cmd_rx) = unbounded_channel();
        *lock(&self.cmd_tx) = Some(cmd_tx);
        let inner = Arc::clone(self);
        let handle = std::thread::spawn(move || {
            run_bluetooth_worker(
                "pp-ble-scan",
                |err| eprintln!("pp-trainer: ble scan worker failed to start: {err}"),
                || eprintln!("pp-trainer: ble scan worker panicked"),
                move |runtime| {
                    runtime.block_on(run_scanner(inner, cmd_rx));
                },
            );
        });
        *worker = Some(handle);
    }

    fn bump_scan_need(self: &Arc<Self>) {
        self.scan_need.fetch_add(1, Ordering::AcqRel);
        self.signal_scan_need();
    }

    fn release_scan_need(self: &Arc<Self>) {
        let previous = self.scan_need.fetch_sub(1, Ordering::AcqRel);
        if previous > 0 {
            self.signal_scan_need();
        }
    }

    fn signal_scan_need(self: &Arc<Self>) {
        if let Some(tx) = lock(&self.cmd_tx).as_ref() {
            let _ = tx.send(WorkerCmd::ScanNeedChanged);
        }
    }

    fn shutdown(self: &Arc<Self>) {
        self.shutting_down.store(true, Ordering::Release);
        if let Some(tx) = lock(&self.cmd_tx).take() {
            let _ = tx.send(WorkerCmd::Shutdown);
        }
        let handle = lock(&self.worker).take();
        if let Some(handle) = handle {
            join_timeout(handle, std::time::Duration::from_secs(5));
        }
    }

    fn scan_wanted(&self) -> bool {
        self.scan_need.load(Ordering::Acquire) > 0 && self.scan_pause.load(Ordering::Acquire) == 0
    }

    fn release_scan_pause(self: &Arc<Self>) {
        let previous = self.scan_pause.fetch_sub(1, Ordering::AcqRel);
        if previous == 1 {
            self.signal_scan_need();
        }
    }
}

async fn run_scanner(inner: Arc<Inner>, mut cmd_rx: UnboundedReceiver<WorkerCmd>) {
    let _setup = enter_bluetooth_setup().await;
    let manager = match Manager::new().await {
        Ok(manager) => manager,
        Err(err) => {
            eprintln!("pp-trainer: ble scan manager failed: {err}");
            *lock(&inner.adapter_error) = Some(err.to_string());
            return;
        }
    };
    let adapter = match first_adapter(&manager).await {
        Ok(adapter) => adapter,
        Err(err) => {
            eprintln!("pp-trainer: ble scan adapter failed: {err}");
            *lock(&inner.adapter_error) = Some(err);
            return;
        }
    };
    inner.adapter_ready.store(true, Ordering::Release);
    let filter = ScanFilter::default();
    drop(_setup);

    let mut events = None;

    sync_discovery(&adapter, &inner, &filter, &mut events).await;

    loop {
        if inner.shutting_down.load(Ordering::Acquire) {
            break;
        }

        tokio::select! {
            cmd = cmd_rx.recv() => match cmd {
                Some(WorkerCmd::Shutdown) => break,
                Some(WorkerCmd::ScanNeedChanged) => {
                    sync_discovery(&adapter, &inner, &filter, &mut events).await;
                }
                Some(WorkerCmd::PauseScan { reply }) => {
                    sync_discovery(&adapter, &inner, &filter, &mut events).await;
                    let _ = reply.send(());
                }
                Some(WorkerCmd::LookupPeripheral { address, reply }) => {
                    let peripheral = peripheral_for_address(&adapter, &address).await;
                    let _ = reply.send(peripheral);
                }
                None => break,
            },
            event = async {
                match events.as_mut() {
                    Some(stream) => stream.next().await,
                    None => std::future::pending().await,
                }
            } => {
                if let Some(event) = event
                    && is_advertisement_event(&event)
                {
                    note_event(&adapter, &inner, &event).await;
                }
            }
            _ = tokio::time::sleep(std::time::Duration::from_millis(250)) => {
                if inner.scan_wanted() {
                    if events.is_none() {
                        start_discovery(&adapter, &inner, &filter, &mut events).await;
                    }
                    if events.is_some() {
                        refresh_table(&adapter, &inner).await;
                    }
                }
            }
        }
    }

    stop_discovery(&adapter, &inner, &mut events).await;
}

type PinBoxEventStream = std::pin::Pin<Box<dyn futures_util::Stream<Item = CentralEvent> + Send>>;

async fn stop_discovery(adapter: &Adapter, inner: &Inner, events: &mut Option<PinBoxEventStream>) {
    if let Some(stream) = events.take() {
        drop(stream);
        tokio::time::sleep(std::time::Duration::from_millis(250)).await;
        let _ = adapter.stop_scan().await;
        inner.scan_running.store(false, Ordering::Release);
    }
}

async fn start_discovery(
    adapter: &Adapter,
    inner: &Inner,
    filter: &ScanFilter,
    events: &mut Option<PinBoxEventStream>,
) {
    if events.is_some() {
        return;
    }
    if let Err(err) = adapter.start_scan(filter.clone()).await {
        eprintln!("pp-trainer: ble scan start failed: {err}");
        return;
    }
    match adapter.events().await {
        Ok(stream) => {
            inner.scan_running.store(true, Ordering::Release);
            *events = Some(stream);
        }
        Err(err) => {
            eprintln!("pp-trainer: ble scan events failed: {err}");
            let _ = adapter.stop_scan().await;
        }
    }
}

async fn sync_discovery(
    adapter: &Adapter,
    inner: &Inner,
    filter: &ScanFilter,
    events: &mut Option<PinBoxEventStream>,
) {
    if inner.scan_wanted() {
        start_discovery(adapter, inner, filter, events).await;
    } else {
        stop_discovery(adapter, inner, events).await;
    }
}

async fn note_event(adapter: &Adapter, inner: &Inner, event: &CentralEvent) {
    let now = Instant::now();
    let peripheral_id = peripheral_id_from_event(event);
    let platform_id = peripheral_id.as_ref().map(ToString::to_string);
    let props = peripheral_properties(adapter, peripheral_id).await;
    let mut table = lock(&inner.table);
    table.note_central_event(event, props.as_ref(), platform_id.as_deref(), now);
}

async fn refresh_table(adapter: &Adapter, inner: &Inner) {
    let Ok(peripherals) = adapter.peripherals().await else {
        return;
    };
    let now = Instant::now();
    let mut updates = Vec::new();
    for peripheral in peripherals {
        let Ok(Some(props)) = peripheral.properties().await else {
            continue;
        };
        updates.push((props, peripheral.id().to_string()));
    }
    let mut table = lock(&inner.table);
    for (props, platform_id) in updates {
        table.upsert_from_properties(&props, &platform_id, now);
    }
}

fn peripheral_id_from_event(event: &CentralEvent) -> Option<btleplug::platform::PeripheralId> {
    match event {
        CentralEvent::DeviceDiscovered(id) | CentralEvent::DeviceUpdated(id) => Some(id.clone()),
        CentralEvent::ServicesAdvertisement { id, .. }
        | CentralEvent::ServiceDataAdvertisement { id, .. }
        | CentralEvent::ManufacturerDataAdvertisement { id, .. }
        | CentralEvent::RssiUpdate { id, .. } => Some(id.clone()),
        _ => None,
    }
}

async fn peripheral_for_address(adapter: &Adapter, address: &str) -> Option<Peripheral> {
    let peripherals = adapter.peripherals().await.ok()?;
    for peripheral in peripherals {
        let Ok(Some(props)) = peripheral.properties().await else {
            continue;
        };
        let Some(key) =
            advertisement_device_key(&props.address.to_string(), &peripheral.id().to_string())
        else {
            continue;
        };
        if key.eq_ignore_ascii_case(address) {
            return Some(peripheral);
        }
    }
    None
}

async fn peripheral_properties(
    adapter: &Adapter,
    id: Option<btleplug::platform::PeripheralId>,
) -> Option<btleplug::api::PeripheralProperties> {
    let id = id?;
    let peripherals = adapter.peripherals().await.ok()?;
    for peripheral in peripherals {
        if peripheral.id() == id {
            return peripheral.properties().await.ok().flatten();
        }
    }
    None
}

#[cfg(test)]
#[path = "ble_scan_tests.rs"]
mod ble_scan_tests;
