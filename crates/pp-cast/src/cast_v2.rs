//! mDNS Chromecast discovery and CastV2 media session control.

use crate::hls::HlsEncoder;
use crate::server::HlsSlot;
use crate::tv::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, CastVideoFrame, parse_cast_txt,
};
use mdns_sd::{Receiver, ServiceDaemon, ServiceEvent, TryRecvError};
use rust_cast::channels::heartbeat::HeartbeatResponse;
use rust_cast::channels::media::{GenericMediaMetadata, Media, Metadata, StreamType};
use rust_cast::channels::receiver::CastDeviceApp;
use rust_cast::{CastDevice, ChannelMessage};
use std::collections::HashMap;
use std::net::Ipv4Addr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const CAST_SERVICE: &str = "_googlecast._tcp.local.";
const SCAN_JOIN: Duration = Duration::from_secs(2);
const CAST_JOIN: Duration = Duration::from_secs(3);

struct CastSessionState {
    stop: Option<Arc<AtomicBool>>,
    thread: Option<JoinHandle<()>>,
    encoder: Arc<Mutex<Option<Arc<HlsEncoder>>>>,
    hls_slot: Option<HlsSlot>,
}

/// Discovers Cast targets and keeps a live HLS Cast session on a background thread.
pub struct TvCastManager {
    snapshot: Arc<RwLock<CastSnapshot>>,
    scan_stop: Mutex<Option<Arc<AtomicBool>>>,
    scan_thread: Mutex<Option<JoinHandle<()>>>,
    cast: Mutex<CastSessionState>,
    reap: Mutex<Vec<JoinHandle<()>>>,
}

impl TvCastManager {
    /// Idle Cast manager. Does not open mDNS until [`Self::start_scan`].
    pub fn new() -> Self {
        Self {
            snapshot: Arc::new(RwLock::new(CastSnapshot::default())),
            scan_stop: Mutex::new(None),
            scan_thread: Mutex::new(None),
            cast: Mutex::new(CastSessionState {
                stop: None,
                thread: None,
                encoder: Arc::new(Mutex::new(None)),
                hls_slot: None,
            }),
            reap: Mutex::new(Vec::new()),
        }
    }

    /// Begin browsing for `_googlecast._tcp.local.` instances.
    pub fn start_scan(&self) {
        self.stop_scan();

        let scan_stop = Arc::new(AtomicBool::new(false));

        let Ok(daemon) = ServiceDaemon::new() else {
            if let Ok(mut snap) = self.snapshot.write() {
                snap.phase = CastPhase::Error("mDNS unavailable".to_owned());
                snap.error = Some("mDNS unavailable".to_owned());
            }
            return;
        };
        let Ok(browse_rx) = daemon.browse(CAST_SERVICE) else {
            if let Ok(mut snap) = self.snapshot.write() {
                snap.phase = CastPhase::Error("mDNS browse failed".to_owned());
                snap.error = Some("mDNS browse failed".to_owned());
            }
            return;
        };

        if let Ok(mut snap) = self.snapshot.write()
            && matches!(
                snap.phase,
                CastPhase::Idle | CastPhase::Scanning | CastPhase::Error(_)
            )
        {
            snap.phase = CastPhase::Scanning;
        }

        let snapshot = Arc::clone(&self.snapshot);
        let stop_for_thread = Arc::clone(&scan_stop);
        let handle = thread::Builder::new()
            .name("pp-cast-scan".to_owned())
            .spawn(move || scan_thread(daemon, browse_rx, stop_for_thread, snapshot));

        if let Ok(mut guard) = self.scan_stop.lock() {
            *guard = Some(scan_stop);
        }
        if let Ok(mut slot) = self.scan_thread.lock() {
            *slot = handle.ok();
        }
    }

    /// Stop discovery without blocking the caller.
    pub fn stop_scan(&self) {
        if let Ok(mut guard) = self.scan_stop.lock()
            && let Some(stop) = guard.take()
        {
            stop.store(true, Ordering::Relaxed);
        }
        if let Ok(mut slot) = self.scan_thread.lock()
            && let Some(handle) = slot.take()
        {
            self.push_reap(handle);
        }
        if let Ok(mut snap) = self.snapshot.write()
            && matches!(
                snap.phase,
                CastPhase::Scanning | CastPhase::Error(_) | CastPhase::Idle
            )
        {
            snap.phase = CastPhase::Idle;
            snap.devices.clear();
        }
    }

    /// Start casting to `device_id` using a live HLS playlist at `stream_url`.
    pub fn start_cast(
        &self,
        device_id: &str,
        quality: CastQuality,
        hls_slot: HlsSlot,
        stream_url: String,
    ) {
        self.stop_cast();
        let device = self.device_by_id(device_id);
        let Some(device) = device else {
            if let Ok(mut snap) = self.snapshot.write() {
                snap.phase = CastPhase::Error("device not found".to_owned());
                snap.error = Some("device not found".to_owned());
            }
            return;
        };

        let (w, h) = quality.dimensions();
        if let Ok(mut snap) = self.snapshot.write() {
            snap.quality = quality;
            snap.phase = CastPhase::Connecting {
                device_name: device.name.clone(),
            };
            snap.stream_url = None;
            snap.error = None;
        }

        let stop = Arc::new(AtomicBool::new(false));
        let snapshot = Arc::clone(&self.snapshot);
        let cast = self.cast.lock().expect("cast session lock");
        let encoder_slot = Arc::clone(&cast.encoder);
        drop(cast);

        let device_name = device.name.clone();
        let stop_for_thread = Arc::clone(&stop);
        let hls_for_thread = hls_slot.clone();
        let handle = thread::Builder::new()
            .name("pp-cast-tv".to_owned())
            .spawn(move || {
                cast_thread(CastRun {
                    snapshot,
                    stop: stop_for_thread,
                    encoder_slot,
                    hls_slot: hls_for_thread,
                    device,
                    device_name,
                    stream_url,
                    width: w,
                    height: h,
                });
            });

        if let Ok(mut cast) = self.cast.lock() {
            cast.stop = Some(stop);
            cast.hls_slot = Some(hls_slot);
            cast.thread = handle.ok();
        }
    }

    /// Request stop without blocking the caller.
    pub fn stop_cast(&self) {
        let (encoder_slot, hls_slot, thread) = {
            let mut cast = self.cast.lock().expect("cast session lock");
            if let Some(stop) = cast.stop.take() {
                stop.store(true, Ordering::Relaxed);
            }
            if let Ok(mut enc) = cast.encoder.lock() {
                *enc = None;
            }
            (
                Arc::clone(&cast.encoder),
                cast.hls_slot.take(),
                cast.thread.take(),
            )
        };
        if let Ok(mut enc) = encoder_slot.lock() {
            *enc = None;
        }
        if let Some(slot) = hls_slot {
            slot.set(None);
        }
        if let Some(handle) = thread {
            self.push_reap(handle);
        }
        if let Ok(mut snap) = self.snapshot.write() {
            snap.phase = CastPhase::Idle;
            snap.stream_url = None;
            snap.error = None;
        }
    }

    /// Lookup a discovered device by id (for peer URL generation in the session).
    pub fn device_by_id(&self, device_id: &str) -> Option<CastDeviceInfo> {
        let guard = self.snapshot.read().ok()?;
        guard.devices.iter().find(|d| d.id == device_id).cloned()
    }

    /// Non-blocking frame handoff to the active encoder.
    pub fn push_frame(&self, frame: CastVideoFrame) {
        let cast = self.cast.lock().expect("cast session lock");
        let Ok(slot) = cast.encoder.lock() else {
            return;
        };
        if let Some(encoder) = slot.as_ref() {
            encoder.push_frame(frame);
        }
    }

    /// Clone of the latest Cast state for menus and HUD.
    pub fn snapshot(&self) -> CastSnapshot {
        match self.snapshot.read() {
            Ok(guard) => guard.clone(),
            Err(err) => err.into_inner().clone(),
        }
    }

    fn push_reap(&self, handle: JoinHandle<()>) {
        let Ok(mut reap) = self.reap.lock() else {
            return;
        };
        reap.retain(|h| !h.is_finished());
        reap.push(handle);
    }

    fn join_all_reap(&mut self) {
        let mut handles = Vec::new();
        if let Ok(mut slot) = self.scan_thread.lock()
            && let Some(handle) = slot.take()
        {
            handles.push(handle);
        }
        if let Ok(mut cast) = self.cast.lock()
            && let Some(handle) = cast.thread.take()
        {
            handles.push(handle);
        }
        if let Ok(mut guard) = self.scan_stop.lock()
            && let Some(stop) = guard.take()
        {
            stop.store(true, Ordering::Relaxed);
        }
        if let Ok(mut cast) = self.cast.lock() {
            if let Some(stop) = cast.stop.take() {
                stop.store(true, Ordering::Relaxed);
            }
            if let Some(hls) = cast.hls_slot.take() {
                hls.set(None);
            }
        }
        if let Ok(mut reap) = self.reap.lock() {
            handles.append(&mut *reap);
        }
        for handle in handles {
            join_budget(handle, CAST_JOIN.max(SCAN_JOIN));
        }
    }
}

impl Default for TvCastManager {
    fn default() -> Self {
        Self::new()
    }
}

impl Drop for TvCastManager {
    fn drop(&mut self) {
        self.stop_cast();
        self.stop_scan();
        self.join_all_reap();
    }
}

fn scan_thread(
    _daemon: ServiceDaemon,
    browse_rx: Receiver<ServiceEvent>,
    stop: Arc<AtomicBool>,
    snapshot: Arc<RwLock<CastSnapshot>>,
) {
    let mut devices: HashMap<String, CastDeviceInfo> = HashMap::new();
    let mut fullnames: HashMap<String, String> = HashMap::new();
    while !stop.load(Ordering::Relaxed) {
        let event = match browse_rx.try_recv() {
            Ok(event) => event,
            Err(TryRecvError::Empty) => {
                thread::sleep(Duration::from_millis(120));
                continue;
            }
            Err(TryRecvError::Disconnected) => break,
        };

        match event {
            ServiceEvent::ServiceResolved(resolved) => {
                let Some(ip) = prefer_ipv4(&resolved) else {
                    continue;
                };
                let host = ip.to_string();
                let port = resolved.get_port();
                let fullname = resolved.get_fullname().to_owned();
                let props: Vec<(String, String)> = resolved
                    .get_properties()
                    .iter()
                    .map(|prop| (prop.key().to_owned(), prop.val_str().to_owned()))
                    .collect();
                let txt: Vec<(&str, &str)> = props
                    .iter()
                    .map(|(k, v)| (k.as_str(), v.as_str()))
                    .collect();
                if let Some(info) = parse_cast_txt(&fullname, &host, port, &txt) {
                    fullnames.insert(fullname, info.id.clone());
                    devices.insert(info.id.clone(), info);
                }
            }
            ServiceEvent::ServiceRemoved(_, fullname) => {
                if let Some(id) = fullnames.remove(&fullname) {
                    devices.remove(&id);
                }
            }
            ServiceEvent::SearchStopped(_)
            | ServiceEvent::SearchStarted(_)
            | ServiceEvent::ServiceFound(_, _) => {}
            _ => {}
        }

        let mut list: Vec<CastDeviceInfo> = devices.values().cloned().collect();
        list.sort_by(|a, b| a.name.cmp(&b.name));
        list.dedup_by(|a, b| a.id == b.id);
        if let Ok(mut snap) = snapshot.write()
            && matches!(snap.phase, CastPhase::Scanning)
        {
            snap.devices = list;
        }
    }
}

fn prefer_ipv4(resolved: &mdns_sd::ResolvedService) -> Option<Ipv4Addr> {
    resolved
        .get_addresses_v4()
        .into_iter()
        .min_by_key(|addr| u32::from(*addr))
}

struct CastRun {
    snapshot: Arc<RwLock<CastSnapshot>>,
    stop: Arc<AtomicBool>,
    encoder_slot: Arc<Mutex<Option<Arc<HlsEncoder>>>>,
    hls_slot: HlsSlot,
    device: CastDeviceInfo,
    device_name: String,
    stream_url: String,
    width: u32,
    height: u32,
}

fn cast_thread(run: CastRun) {
    let CastRun {
        snapshot,
        stop,
        encoder_slot,
        hls_slot,
        device,
        device_name,
        stream_url,
        width,
        height,
    } = run;

    let finish_err = |msg: String| {
        if stop.load(Ordering::Relaxed) {
            return;
        }
        hls_slot.set(None);
        if let Ok(mut enc) = encoder_slot.lock() {
            *enc = None;
        }
        if let Ok(mut snap) = snapshot.write() {
            snap.phase = CastPhase::Error(msg.clone());
            snap.error = Some(msg);
            snap.stream_url = None;
        }
    };

    let encoder = match HlsEncoder::start_ready(width, height, Duration::from_secs(8), &stop) {
        Ok(enc) => Arc::new(enc),
        Err(msg) => {
            if stop.load(Ordering::Relaxed) {
                return;
            }
            finish_err(msg);
            return;
        }
    };
    hls_slot.set(Some(encoder.dir().to_path_buf()));
    if let Ok(mut slot) = encoder_slot.lock() {
        *slot = Some(Arc::clone(&encoder));
    }

    if stop.load(Ordering::Relaxed) {
        hls_slot.set(None);
        return;
    }

    let cast = match CastDevice::connect_without_host_verification(&device.host, device.port) {
        Ok(c) => c,
        Err(err) => {
            finish_err(format!("cast connect: {err}"));
            return;
        }
    };

    if let Err(err) = cast.connection.connect("receiver-0") {
        finish_err(format!("cast connection: {err}"));
        return;
    }

    let app = match cast
        .receiver
        .launch_app(&CastDeviceApp::DefaultMediaReceiver)
    {
        Ok(app) => app,
        Err(err) => {
            finish_err(format!("cast launch: {err}"));
            return;
        }
    };

    if let Err(err) = cast.connection.connect(&app.transport_id) {
        finish_err(format!("cast app connect: {err}"));
        return;
    }

    let media = Media {
        content_id: stream_url.clone(),
        content_type: "application/vnd.apple.mpegurl".to_owned(),
        stream_type: StreamType::Live,
        duration: None,
        metadata: Some(Metadata::Generic(GenericMediaMetadata {
            title: Some("Penguin Pass".to_owned()),
            ..GenericMediaMetadata::default()
        })),
    };

    if let Err(err) = cast.media.load(&app.transport_id, &app.session_id, &media) {
        finish_err(format!("cast load: {err}"));
        return;
    }

    if stop.load(Ordering::Relaxed) {
        let _ = cast.receiver.stop_app(&app.session_id);
        hls_slot.set(None);
        return;
    }

    if let Ok(mut snap) = snapshot.write() {
        snap.phase = CastPhase::Casting {
            device_name: device_name.clone(),
            width,
            height,
        };
        snap.stream_url = Some(stream_url);
        snap.error = None;
    }

    let session_id = app.session_id.clone();
    let mut last_ping = Instant::now();
    while !stop.load(Ordering::Relaxed) {
        if last_ping.elapsed() >= Duration::from_secs(5) {
            let _ = cast.heartbeat.ping();
            last_ping = Instant::now();
        }
        match cast.receive() {
            Ok(ChannelMessage::Heartbeat(HeartbeatResponse::Ping)) => {
                let _ = cast.heartbeat.pong();
            }
            Ok(_) => {}
            Err(_) if stop.load(Ordering::Relaxed) => break,
            Err(err) => {
                finish_err(format!("cast receive: {err}"));
                let _ = cast.receiver.stop_app(&session_id);
                return;
            }
        }
    }

    let _ = cast.receiver.stop_app(&session_id);
    hls_slot.set(None);
    if let Ok(mut enc) = encoder_slot.lock() {
        *enc = None;
    }
    if stop.load(Ordering::Relaxed) {
        return;
    }
    if let Ok(mut snap) = snapshot.write() {
        snap.phase = CastPhase::Idle;
        snap.stream_url = None;
    }
}

fn join_budget(handle: JoinHandle<()>, budget: Duration) {
    let (done_tx, done_rx) = std::sync::mpsc::channel();
    let waiter = thread::spawn(move || {
        let _ = handle.join();
        let _ = done_tx.send(());
    });
    if done_rx.recv_timeout(budget).is_err() {
        return;
    }
    let _unused = waiter.join();
}
