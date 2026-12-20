//! mDNS browse and TCP session for OpenBikeControl remotes.
//!
//! The game thread never waits on multicast or a socket. A background thread
//! owns the mDNS daemon and a Tokio runtime. TCP is a byte stream with no
//! length prefix, so the reader uses the plan's conservative parser: `0x02` is
//! three bytes, one odd-length read that starts with `0x01` is one button-state
//! message, and a concatenated or unknown frame is logged and dropped. The
//! connection stays up.
//!
//! Tests stay on TXT helpers, the TCP parser, and a localhost mock. They do
//! not call [`spawn`] and they do not browse the public LAN.

use std::collections::{HashMap, VecDeque};
use std::net::{Ipv4Addr, SocketAddr, SocketAddrV4};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, mpsc};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use mdns_sd::{Receiver, ServiceDaemon, ServiceEvent, TryRecvError};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::sync::{Notify, mpsc::UnboundedReceiver, oneshot};
use tokio::task::JoinHandle as TokioJoin;

use crate::LinkState;
use crate::obc_edges::ButtonTracker;
use crate::obc_protocol::{
    HapticCommand, MSG_APP_INFO, MSG_BUTTON_STATE, MSG_DEVICE_STATUS, MSG_HAPTIC, decode_app_info,
    decode_button_state, decode_device_status, encode_haptic, encode_penguin_pass_app_info,
};
use crate::obc_sim::{
    DiscoveredOpenBike, MAX_QUEUED_EVENTS, OpenBikeEvent, OpenBikeLink, OpenBikeTransport,
};

/// OpenBikeControl TCP service type.
pub const SERVICE_TYPE: &str = "_openbikecontrol._tcp.local.";

const RECONNECT_AFTER: Duration = Duration::from_secs(1);
const PROTOCOL_VERSION: &str = "1";
const READ_BUF: usize = 1024;

struct Shared {
    state: Mutex<LinkState>,
    discovered: Mutex<Vec<DiscoveredOpenBike>>,
    endpoints: Mutex<HashMap<String, SocketAddr>>,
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
            endpoints: Mutex::new(HashMap::new()),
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

    fn set_listings(&self, found: Vec<DiscoveredOpenBike>, endpoints: HashMap<String, SocketAddr>) {
        *lock(&self.discovered) = found;
        *lock(&self.endpoints) = endpoints;
    }

    fn endpoint(&self, id: &str) -> Option<SocketAddr> {
        lock(&self.endpoints).get(id).copied()
    }

    fn record_present(&self, id: &str) -> bool {
        lock(&self.endpoints).contains_key(id)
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

struct MdnsOpenBike {
    shared: Arc<Shared>,
    cmd_tx: Option<tokio::sync::mpsc::UnboundedSender<Cmd>>,
    notify: Arc<Notify>,
    thread: Option<JoinHandle<()>>,
}

impl MdnsOpenBike {
    fn spawn() -> Result<Self, String> {
        let shared = Arc::new(Shared::new());
        let notify = Arc::new(Notify::new());
        let (cmd_tx, cmd_rx) = tokio::sync::mpsc::unbounded_channel();
        let shared_thread = Arc::clone(&shared);
        let notify_thread = Arc::clone(&notify);
        let thread = std::thread::Builder::new()
            .name("pp-openbike-mdns".into())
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

impl OpenBikeLink for MdnsOpenBike {
    fn state(&self) -> LinkState {
        self.shared.state()
    }

    fn discovered(&self) -> Vec<DiscoveredOpenBike> {
        self.shared.discovered()
    }

    fn connect_all(&mut self) {
        self.shared.set_want(true);
        if self.send(Cmd::ConnectAll).is_err() {
            self.shared.fail("mdns stopped");
        }
    }

    fn disconnect(&mut self) {
        self.shared.set_want(false);
        if self.send(Cmd::Disconnect).is_err() {
            self.shared.fail("mdns stopped");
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
            self.shared.fail("mdns stopped");
        }
    }
}

impl Drop for MdnsOpenBike {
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
    Ok(Box::new(MdnsOpenBike::spawn()?))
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
        .thread_name("pp-openbike-mdns-rt")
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
        shared.fail("mdns thread panicked");
    }
}

async fn run(shared: Arc<Shared>, notify: Arc<Notify>, mut cmd_rx: UnboundedReceiver<Cmd>) {
    let daemon = match ServiceDaemon::new() {
        Ok(daemon) => daemon,
        Err(err) => {
            eprintln!("pp-openbike-mdns: daemon unavailable: {err}");
            shared.set_state(LinkState::Unavailable);
            return;
        }
    };
    let browse_rx = match daemon.browse(SERVICE_TYPE) {
        Ok(rx) => rx,
        Err(err) => {
            shared.fail(&err.to_string());
            let _ = daemon.shutdown();
            return;
        }
    };
    shared.set_state(LinkState::Scanning);

    let mut listings: HashMap<String, Listing> = HashMap::new();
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
            () = notify.notified() => {}
            () = tokio::time::sleep(Duration::from_millis(250)) => {}
        }
        drain_browse(&browse_rx, &mut listings, &shared);
        if take_commands(&mut cmd_rx, &shared, &mut live, &mut retries) {
            break;
        }
        reap(&mut live, &mut retries, &shared);
        if shared.wants() {
            connect_new(&shared, &mut live, &mut retries);
        } else {
            stop_sessions(&mut live);
        }
        shared.publish();
    }

    stop_sessions(&mut live);
    finish_tasks(&mut live).await;
    if let Ok(done) = daemon.shutdown() {
        let _ = done.recv_timeout(Duration::from_secs(2));
    }
    let mut state = lock(&shared.state);
    if !matches!(*state, LinkState::Failed(_) | LinkState::Unavailable) {
        *state = LinkState::Idle;
    }
}

#[derive(Clone)]
struct Listing {
    device: DiscoveredOpenBike,
    addr: SocketAddr,
    fullname: String,
}

fn drain_browse(
    browse_rx: &Receiver<ServiceEvent>,
    listings: &mut HashMap<String, Listing>,
    shared: &Shared,
) {
    loop {
        match browse_rx.try_recv() {
            Ok(event) => apply_browse_event(event, listings),
            Err(TryRecvError::Empty) => break,
            Err(TryRecvError::Disconnected) => break,
        }
    }
    publish_listings(listings, shared);
}

fn apply_browse_event(event: ServiceEvent, listings: &mut HashMap<String, Listing>) {
    match event {
        ServiceEvent::ServiceResolved(resolved) => {
            if let Some(listing) = listing_from_resolved(&resolved) {
                listings.insert(listing.device.id.clone(), listing);
            }
        }
        ServiceEvent::ServiceRemoved(_, fullname) => {
            listings.retain(|_, listing| listing.fullname != fullname);
        }
        ServiceEvent::SearchStopped(_)
        | ServiceEvent::SearchStarted(_)
        | ServiceEvent::ServiceFound(_, _) => {}
        _ => {}
    }
}

fn listing_from_resolved(resolved: &mdns_sd::ResolvedService) -> Option<Listing> {
    let ip = prefer_ipv4(resolved)?;
    let port = resolved.get_port();
    let pairs: Vec<(String, String)> = resolved
        .get_properties()
        .iter()
        .map(|prop| (prop.key().to_owned(), prop.val_str().to_owned()))
        .collect();
    let fallback_id = format!("{ip}:{port}");
    let device = discovered_from_txt(&pairs, &fallback_id)?;
    Some(Listing {
        device,
        addr: SocketAddr::V4(SocketAddrV4::new(ip, port)),
        fullname: resolved.get_fullname().to_owned(),
    })
}

fn prefer_ipv4(resolved: &mdns_sd::ResolvedService) -> Option<Ipv4Addr> {
    resolved
        .get_addresses_v4()
        .into_iter()
        .min_by_key(|addr| u32::from(*addr))
}

fn publish_listings(listings: &HashMap<String, Listing>, shared: &Shared) {
    let mut found: Vec<DiscoveredOpenBike> = listings
        .values()
        .map(|listing| listing.device.clone())
        .collect();
    sort_discovered(&mut found);
    let endpoints = listings
        .iter()
        .map(|(id, listing)| (id.clone(), listing.addr))
        .collect();
    shared.set_listings(found, endpoints);
}

/// Parse TXT `version`, `id`, `name`, `manufacturer`, and `model`.
///
/// A present `version` other than `1` is skipped. A missing `id` uses
/// `fallback_id`. A missing `name` uses the id. `rssi_dbm` stays empty.
fn discovered_from_txt(
    pairs: &[(String, String)],
    fallback_id: &str,
) -> Option<DiscoveredOpenBike> {
    if let Some(version) = txt_value(pairs, "version")
        && version != PROTOCOL_VERSION
    {
        return None;
    }
    let id = txt_value(pairs, "id")
        .filter(|value| !value.is_empty())
        .unwrap_or(fallback_id)
        .to_string();
    let name = txt_value(pairs, "name")
        .filter(|value| !value.is_empty())
        .unwrap_or(id.as_str())
        .to_string();
    Some(DiscoveredOpenBike {
        id,
        name,
        rssi_dbm: None,
        manufacturer: txt_value(pairs, "manufacturer")
            .filter(|value| !value.is_empty())
            .map(str::to_string),
        model: txt_value(pairs, "model")
            .filter(|value| !value.is_empty())
            .map(str::to_string),
        transport: OpenBikeTransport::Mdns,
    })
}

fn txt_value<'a>(pairs: &'a [(String, String)], key: &str) -> Option<&'a str> {
    pairs
        .iter()
        .find(|(found, _)| found.eq_ignore_ascii_case(key))
        .map(|(_, value)| value.as_str())
}

fn sort_discovered(found: &mut [DiscoveredOpenBike]) {
    found.sort_by(|left, right| left.id.cmp(&right.id));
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

fn reap(live: &mut HashMap<String, Live>, retries: &mut HashMap<String, Instant>, shared: &Shared) {
    let finished: Vec<String> = live
        .iter()
        .filter(|(_, slot)| slot.task.is_finished())
        .map(|(id, _)| id.clone())
        .collect();
    for id in finished {
        let Some(slot) = live.remove(&id) else {
            continue;
        };
        if shared.wants() && !slot.stopping && shared.record_present(&id) {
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

fn connect_new(
    shared: &Arc<Shared>,
    live: &mut HashMap<String, Live>,
    retries: &mut HashMap<String, Instant>,
) {
    let found = shared.discovered();
    if found.is_empty() {
        return;
    }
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
        let Some(addr) = shared.endpoint(&device.id) else {
            continue;
        };
        retries.remove(&device.id);
        let (stop_tx, stop_rx) = oneshot::channel();
        let (haptic_tx, haptic_rx) = tokio::sync::mpsc::unbounded_channel();
        let task = tokio::spawn(run_session(
            addr,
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

async fn run_session(
    addr: SocketAddr,
    id: String,
    name: String,
    shared: Arc<Shared>,
    mut stop: oneshot::Receiver<()>,
    haptic_rx: tokio::sync::mpsc::UnboundedReceiver<HapticCommand>,
) {
    let mut guard = FlightGuard::begin(Arc::clone(&shared), id, name);
    tokio::select! {
        result = session_body(addr, &mut guard, haptic_rx) => {
            if let Err(err) = result {
                eprintln!(
                    "pp-openbike-mdns: connect failed \"{}\": {err}",
                    guard.name
                );
            }
        }
        _ = &mut stop => {}
    }
}

async fn session_body(
    addr: SocketAddr,
    guard: &mut FlightGuard,
    mut haptic_rx: tokio::sync::mpsc::UnboundedReceiver<HapticCommand>,
) -> Result<(), String> {
    let mut stream =
        match tokio::time::timeout(Duration::from_secs(10), TcpStream::connect(addr)).await {
            Ok(Ok(stream)) => stream,
            Ok(Err(err)) => return Err(err.to_string()),
            Err(_) => return Err("connection timed out".to_string()),
        };
    write_app_info(&mut stream).await;
    guard.mark_connected();
    let (mut reader, mut writer) = stream.into_split();
    let mut framer = TcpFramer::new();
    let mut tracker = ButtonTracker::new();
    let mut buf = [0u8; READ_BUF];
    let mut haptic_open = true;
    loop {
        tokio::select! {
            read = reader.read(&mut buf) => {
                let n = read.map_err(|err| err.to_string())?;
                if n == 0 {
                    return Ok(());
                }
                for frame in framer.push_read(&buf[..n]) {
                    apply_frame(guard, &mut tracker, &frame);
                }
            }
            command = haptic_rx.recv(), if haptic_open => {
                let Some(command) = command else {
                    haptic_open = false;
                    continue;
                };
                write_haptic(&mut writer, command).await;
            }
        }
    }
}

async fn write_app_info(stream: &mut TcpStream) {
    let payload = encode_penguin_pass_app_info(env!("CARGO_PKG_VERSION"));
    if stream.write_all(&payload).await.is_ok() {
        return;
    }
    tokio::time::sleep(Duration::from_millis(250)).await;
    if let Err(err) = stream.write_all(&payload).await {
        eprintln!("pp-openbike-mdns: app-info write failed: {err}");
    }
}

async fn write_haptic(writer: &mut tokio::net::tcp::OwnedWriteHalf, command: HapticCommand) {
    let payload = encode_haptic(command);
    if let Err(err) = writer.write_all(&payload).await {
        eprintln!("pp-openbike-mdns: haptic write failed: {err}");
    }
}

fn apply_frame(guard: &FlightGuard, tracker: &mut ButtonTracker, frame: &[u8]) {
    match frame.first().copied() {
        Some(MSG_BUTTON_STATE) => {
            for event in tracker.apply(&guard.id, frame) {
                guard.shared.push(event);
            }
        }
        Some(MSG_DEVICE_STATUS) => {
            let Some(status) = decode_device_status(frame) else {
                return;
            };
            if let Some(percent) = status.battery_percent {
                guard.shared.push(OpenBikeEvent::Battery {
                    id: guard.id.clone(),
                    name: guard.name.clone(),
                    percent,
                });
            }
            guard.shared.push(OpenBikeEvent::Status {
                id: guard.id.clone(),
                status,
            });
        }
        _ => {}
    }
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
        eprintln!(
            "pp-openbike-mdns: connected \"{}\" id={}",
            self.name, self.id
        );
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
            eprintln!(
                "pp-openbike-mdns: disconnected \"{}\" id={}",
                self.name, self.id
            );
            self.shared.push(OpenBikeEvent::Disconnected {
                id: self.id.clone(),
                name: self.name.clone(),
            });
        }
        self.shared.publish();
    }
}

/// Conservative TCP frame reader.
///
/// Known lengths: `0x02` is 3 bytes, `0x03` is 4, `0x04` is length-prefixed.
/// `0x01` is accepted only when one read starts with `0x01` and has odd
/// length. Concatenated or unknown frames are logged and the buffer is
/// dropped.
struct TcpFramer {
    buf: Vec<u8>,
}

impl TcpFramer {
    fn new() -> Self {
        Self { buf: Vec::new() }
    }

    fn push_read(&mut self, chunk: &[u8]) -> Vec<Vec<u8>> {
        if chunk.is_empty() {
            return Vec::new();
        }
        let started_empty = self.buf.is_empty();
        self.buf.extend_from_slice(chunk);
        self.take_frames(started_empty, chunk)
    }

    fn take_frames(&mut self, started_empty: bool, chunk: &[u8]) -> Vec<Vec<u8>> {
        let Some(&kind) = self.buf.first() else {
            return Vec::new();
        };
        match kind {
            MSG_DEVICE_STATUS => self.take_fixed(3),
            MSG_HAPTIC => self.take_fixed(4),
            MSG_APP_INFO => self.take_app_info(),
            MSG_BUTTON_STATE => self.take_button_state(started_empty, chunk),
            _ => {
                self.drop_buffer("unknown type");
                Vec::new()
            }
        }
    }

    fn take_fixed(&mut self, len: usize) -> Vec<Vec<u8>> {
        if self.buf.len() < len {
            return Vec::new();
        }
        if self.buf.len() > len {
            let frame = self.buf[..len].to_vec();
            self.drop_buffer("concatenated frames");
            return vec![frame];
        }
        vec![std::mem::take(&mut self.buf)]
    }

    fn take_app_info(&mut self) -> Vec<Vec<u8>> {
        match app_info_len(&self.buf) {
            AppInfoLen::NeedMore => Vec::new(),
            AppInfoLen::Complete(len) => {
                if decode_app_info(&self.buf[..len]).is_none() {
                    self.drop_buffer("bad app-info");
                    return Vec::new();
                }
                if self.buf.len() > len {
                    let frame = self.buf[..len].to_vec();
                    self.drop_buffer("concatenated frames");
                    return vec![frame];
                }
                vec![std::mem::take(&mut self.buf)]
            }
        }
    }

    fn take_button_state(&mut self, started_empty: bool, chunk: &[u8]) -> Vec<Vec<u8>> {
        if started_empty && chunk.first() == Some(&MSG_BUTTON_STATE) && chunk.len() % 2 == 1 {
            if decode_button_state(chunk).is_some() {
                self.buf.clear();
                return vec![chunk.to_vec()];
            }
            self.drop_buffer("bad button state");
            return Vec::new();
        }
        if self.buf.len().is_multiple_of(2) {
            // Incomplete pair, or two messages whose lengths we cannot split.
            // Wait only while a single pair is still arriving.
            if self.buf.len() < 3 {
                return Vec::new();
            }
            self.drop_buffer("concatenated or even-length button state");
            return Vec::new();
        }
        // Odd length after more than one read: the original boundary is gone.
        self.drop_buffer("button state split across reads");
        Vec::new()
    }

    fn drop_buffer(&mut self, reason: &str) {
        eprintln!(
            "pp-openbike-mdns: {reason}; dropping {} bytes {:02x?}",
            self.buf.len(),
            self.buf
        );
        self.buf.clear();
    }
}

enum AppInfoLen {
    NeedMore,
    Complete(usize),
}

fn app_info_len(buf: &[u8]) -> AppInfoLen {
    if buf.len() < 3 {
        return AppInfoLen::NeedMore;
    }
    let mut offset = 2;
    for _ in 0..2 {
        let Some(&len) = buf.get(offset) else {
            return AppInfoLen::NeedMore;
        };
        offset += 1;
        let len = usize::from(len);
        if buf.len() < offset + len {
            return AppInfoLen::NeedMore;
        }
        offset += len;
    }
    let Some(&count) = buf.get(offset) else {
        return AppInfoLen::NeedMore;
    };
    offset += 1;
    let count = usize::from(count);
    if buf.len() < offset + count {
        return AppInfoLen::NeedMore;
    }
    offset += count;
    AppInfoLen::Complete(offset)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::DeviceStatus;
    use crate::obc_protocol::{
        ID_SHIFT_DOWN, ID_SHIFT_UP, STATE_PRESSED, STATE_RELEASED, decode_app_info,
        encode_penguin_pass_app_info,
    };
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::thread;
    use std::time::Duration as StdDuration;

    fn txt(pairs: &[(&str, &str)]) -> Vec<(String, String)> {
        pairs
            .iter()
            .map(|(key, value)| ((*key).to_string(), (*value).to_string()))
            .collect()
    }

    #[test]
    fn txt_reads_version_id_name_manufacturer_model() {
        let device = discovered_from_txt(
            &txt(&[
                ("version", "1"),
                ("id", "bike-1"),
                ("name", "BikeControl"),
                ("manufacturer", "OpenBike"),
                ("model", "Bridge"),
            ]),
            "127.0.0.1:9",
        )
        .expect("txt");
        assert_eq!(device.id, "bike-1");
        assert_eq!(device.name, "BikeControl");
        assert_eq!(device.manufacturer.as_deref(), Some("OpenBike"));
        assert_eq!(device.model.as_deref(), Some("Bridge"));
        assert_eq!(device.transport, OpenBikeTransport::Mdns);
        assert_eq!(device.rssi_dbm, None);
    }

    #[test]
    fn txt_falls_back_to_address_and_skips_other_versions() {
        let device = discovered_from_txt(&txt(&[("version", "1")]), "10.0.0.2:1234").expect("txt");
        assert_eq!(device.id, "10.0.0.2:1234");
        assert_eq!(device.name, "10.0.0.2:1234");
        assert!(discovered_from_txt(&txt(&[("version", "2"), ("id", "x")]), "fallback").is_none());
    }

    #[test]
    fn status_frame_is_three_bytes() {
        let mut framer = TcpFramer::new();
        let frames = framer.push_read(&[0x02, 0x55, 0x01]);
        assert_eq!(frames, vec![vec![0x02, 0x55, 0x01]]);
        assert!(framer.buf.is_empty());
    }

    #[test]
    fn split_status_waits_for_the_third_byte() {
        let mut framer = TcpFramer::new();
        assert!(framer.push_read(&[0x02, 0x55]).is_empty());
        let frames = framer.push_read(&[0x01]);
        assert_eq!(frames, vec![vec![0x02, 0x55, 0x01]]);
    }

    #[test]
    fn odd_length_button_read_is_one_message() {
        let mut framer = TcpFramer::new();
        let frames = framer.push_read(&[0x01, ID_SHIFT_UP, STATE_PRESSED]);
        assert_eq!(frames, vec![vec![0x01, ID_SHIFT_UP, STATE_PRESSED]]);
    }

    #[test]
    fn concatenated_frames_drop_the_rest() {
        let mut framer = TcpFramer::new();
        let frames = framer.push_read(&[0x02, 0x55, 0x01, 0x01, ID_SHIFT_UP, STATE_PRESSED]);
        assert_eq!(frames, vec![vec![0x02, 0x55, 0x01]]);
        assert!(framer.buf.is_empty());
        let next = framer.push_read(&[0x01, ID_SHIFT_DOWN, STATE_PRESSED]);
        assert_eq!(next, vec![vec![0x01, ID_SHIFT_DOWN, STATE_PRESSED]]);
    }

    #[test]
    fn even_length_button_read_is_dropped() {
        let mut framer = TcpFramer::new();
        let frames = framer.push_read(&[
            0x01,
            ID_SHIFT_UP,
            STATE_PRESSED,
            0x01,
            ID_SHIFT_DOWN,
            STATE_PRESSED,
        ]);
        assert!(frames.is_empty());
        assert!(framer.buf.is_empty());
    }

    #[test]
    fn unknown_type_drops_the_buffer() {
        let mut framer = TcpFramer::new();
        assert!(framer.push_read(&[0x99, 0x00]).is_empty());
        assert!(framer.buf.is_empty());
    }

    fn read_app_info(stream: &mut std::net::TcpStream) {
        stream
            .set_read_timeout(Some(StdDuration::from_secs(2)))
            .expect("timeout");
        let mut buf = vec![0u8; 256];
        let mut got = Vec::new();
        let deadline = Instant::now() + StdDuration::from_secs(2);
        loop {
            match stream.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    got.extend_from_slice(&buf[..n]);
                    if decode_app_info(&got).is_some() {
                        break;
                    }
                }
                Err(err)
                    if err.kind() == std::io::ErrorKind::WouldBlock
                        || err.kind() == std::io::ErrorKind::TimedOut =>
                {
                    if Instant::now() >= deadline {
                        break;
                    }
                }
                Err(_) => break,
            }
        }
        let info = decode_app_info(&got).expect("app info from client");
        assert_eq!(info.app_id, crate::APP_ID);
        assert_eq!(
            encode_penguin_pass_app_info(env!("CARGO_PKG_VERSION")),
            got[..encode_penguin_pass_app_info(env!("CARGO_PKG_VERSION")).len()]
        );
    }

    fn wait_until(shared: &Shared, pred: impl Fn(&[OpenBikeEvent]) -> bool) -> Vec<OpenBikeEvent> {
        let deadline = Instant::now() + StdDuration::from_secs(3);
        let mut seen = Vec::new();
        loop {
            seen.extend(shared.drain());
            if pred(&seen) || Instant::now() >= deadline {
                return seen;
            }
            thread::sleep(StdDuration::from_millis(20));
        }
    }

    #[test]
    fn localhost_mock_delivers_status_press_and_release() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind localhost");
        let addr = listener.local_addr().expect("local addr");
        let server = thread::spawn(move || {
            let (mut stream, peer) = listener.accept().expect("accept");
            assert!(peer.ip().is_loopback());
            read_app_info(&mut stream);
            stream.write_all(&[0x02, 0x55, 0x01]).expect("status");
            stream
                .write_all(&[0x01, ID_SHIFT_UP, STATE_PRESSED])
                .expect("press");
            stream
                .write_all(&[0x01, ID_SHIFT_UP, STATE_RELEASED])
                .expect("release");
            thread::sleep(StdDuration::from_millis(300));
        });

        let shared = Arc::new(Shared::new());
        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()
            .expect("runtime");
        let (stop_tx, stop_rx) = oneshot::channel();
        let (_haptic_tx, haptic_rx) = tokio::sync::mpsc::unbounded_channel();
        let shared_session = Arc::clone(&shared);
        let events = runtime.block_on(async {
            let task = tokio::spawn(run_session(
                addr,
                "bike-1".into(),
                "BikeControl".into(),
                shared_session,
                stop_rx,
                haptic_rx,
            ));
            let events = wait_until(&shared, |seen| {
                seen.iter().any(
                    |event| matches!(event, OpenBikeEvent::Connected { id, .. } if id == "bike-1"),
                ) && seen.iter().any(|event| {
                    matches!(
                        event,
                        OpenBikeEvent::Status {
                            status: DeviceStatus {
                                battery_percent: Some(0x55),
                                ready: true,
                            },
                            ..
                        }
                    )
                }) && seen.iter().any(|event| {
                    matches!(
                        event,
                        OpenBikeEvent::Press {
                            button_id: ID_SHIFT_UP,
                            state: STATE_PRESSED,
                            ..
                        }
                    )
                }) && seen.iter().any(|event| {
                    matches!(
                        event,
                        OpenBikeEvent::Release {
                            button_id: ID_SHIFT_UP,
                            ..
                        }
                    )
                })
            });
            let _ = stop_tx.send(());
            let _ = task.await;
            events
        });
        server.join().expect("server");

        assert!(events.iter().any(|event| matches!(
            event,
            OpenBikeEvent::Connected { name, .. } if name == "BikeControl"
        )));
        assert!(
            events
                .iter()
                .any(|event| matches!(event, OpenBikeEvent::Battery { percent: 0x55, .. }))
        );
        assert!(events.iter().any(|event| matches!(
            event,
            OpenBikeEvent::Disconnected { id, .. } if id == "bike-1"
        )));
    }

    #[test]
    fn localhost_reconnects_after_the_peer_drops() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind localhost");
        let addr = listener.local_addr().expect("local addr");
        let server = thread::spawn(move || {
            for round in 0..2 {
                let (mut stream, peer) = listener.accept().expect("accept");
                assert!(peer.ip().is_loopback());
                read_app_info(&mut stream);
                let id = if round == 0 {
                    ID_SHIFT_UP
                } else {
                    ID_SHIFT_DOWN
                };
                stream.write_all(&[0x01, id, STATE_PRESSED]).expect("press");
                thread::sleep(StdDuration::from_millis(150));
            }
        });

        let shared = Arc::new(Shared::new());
        shared.set_listings(
            vec![DiscoveredOpenBike {
                id: "bike-1".into(),
                name: "BikeControl".into(),
                rssi_dbm: None,
                manufacturer: None,
                model: None,
                transport: OpenBikeTransport::Mdns,
            }],
            HashMap::from([("bike-1".into(), addr)]),
        );
        shared.set_want(true);

        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()
            .expect("runtime");
        let events = runtime.block_on(async {
            let mut live: HashMap<String, Live> = HashMap::new();
            let mut retries: HashMap<String, Instant> = HashMap::new();
            let deadline = Instant::now() + StdDuration::from_secs(5);
            let mut seen = Vec::new();
            while Instant::now() < deadline {
                reap(&mut live, &mut retries, &shared);
                connect_new(&shared, &mut live, &mut retries);
                seen.extend(shared.drain());
                let saw_up = seen.iter().any(|event| {
                    matches!(
                        event,
                        OpenBikeEvent::Press {
                            button_id: ID_SHIFT_UP,
                            ..
                        }
                    )
                });
                let saw_down = seen.iter().any(|event| {
                    matches!(
                        event,
                        OpenBikeEvent::Press {
                            button_id: ID_SHIFT_DOWN,
                            ..
                        }
                    )
                });
                if saw_up && saw_down {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
            stop_sessions(&mut live);
            finish_tasks(&mut live).await;
            seen.extend(shared.drain());
            seen
        });
        server.join().expect("server");

        assert!(events.iter().any(|event| matches!(
            event,
            OpenBikeEvent::Press {
                button_id: ID_SHIFT_UP,
                ..
            }
        )));
        assert!(events.iter().any(|event| matches!(
            event,
            OpenBikeEvent::Press {
                button_id: ID_SHIFT_DOWN,
                ..
            }
        )));
        let connects = events
            .iter()
            .filter(|event| matches!(event, OpenBikeEvent::Connected { .. }))
            .count();
        assert!(connects >= 2, "reconnect while the record remains");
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
    }
}
