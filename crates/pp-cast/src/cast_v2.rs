//! mDNS Chromecast discovery and CastV2 media session control.

mod mirror;

use crate::hls::{CastInput, HlsEncoder};
use crate::server::{CastServer, HlsSlot};
use crate::tv::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, CastVideoFrame, parse_cast_txt,
};
use mdns_sd::{Receiver, ServiceDaemon, ServiceEvent, TryRecvError};
use rust_cast::channels::heartbeat::HeartbeatResponse;
use rust_cast::channels::media::{
    GenericMediaMetadata, Media, MediaResponse, Metadata, PlayerState, ResumeState, StreamType,
};
use rust_cast::channels::receiver::CastDeviceApp;
use rust_cast::{CastDevice, ChannelMessage};
use std::collections::HashMap;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const CAST_SERVICE: &str = "_googlecast._tcp.local.";
const SCAN_JOIN: Duration = Duration::from_secs(2);
const CAST_JOIN: Duration = Duration::from_secs(3);
const PLAYBACK_POLL: Duration = Duration::from_secs(1);

struct CastSessionState {
    thread: Option<JoinHandle<()>>,
    input: Option<Arc<CastInput>>,
    hls_slot: Option<HlsSlot>,
}

/// Discovers Cast targets and runs Cast Streaming or HLS on a background thread.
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
                thread: None,
                input: None,
                hls_slot: None,
            }),
            reap: Mutex::new(Vec::new()),
        }
    }

    /// Begin browsing for `_googlecast._tcp.local.` instances.
    pub fn start_scan(&self) {
        self.stop_scan_thread();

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
            && matches!(snap.phase, CastPhase::Idle | CastPhase::Scanning)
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
        self.stop_scan_thread();
        let preserve_error = if let Ok(mut snap) = self.snapshot.write() {
            match snap.phase {
                CastPhase::Idle | CastPhase::Scanning => {
                    snap.phase = CastPhase::Idle;
                    snap.devices.clear();
                    false
                }
                CastPhase::Error(_) => true,
                _ => false,
            }
        } else {
            false
        };
        if preserve_error {
            self.abort_cast_worker();
        }
    }

    /// Start casting the game picture and stereo mix at the engine's sample rate.
    pub fn start_cast(
        &self,
        device_id: &str,
        quality: CastQuality,
        mix_rate_hz: u32,
        dashboard: Option<(HlsSlot, String)>,
        bind_host: IpAddr,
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

        let input = Arc::new(CastInput::new(quality, mix_rate_hz));
        if let Ok(mut snap) = self.snapshot.write() {
            snap.quality = quality;
            snap.last_device = Some(device.clone());
            snap.phase = CastPhase::Connecting {
                device_name: device.name.clone(),
            };
            snap.stream_url = None;
            snap.error = None;
        }

        let snapshot = Arc::clone(&self.snapshot);
        let thread_input = Arc::clone(&input);
        let hls_slot = dashboard.as_ref().map(|(slot, _)| slot.clone());
        let handle = thread::Builder::new()
            .name("pp-cast-tv".to_owned())
            .spawn(move || {
                cast_thread(CastRun {
                    snapshot,
                    input: thread_input,
                    dashboard,
                    device,
                    bind_host,
                });
            });

        match handle {
            Ok(thread) => {
                let mut cast = self.cast.lock().expect("cast session lock");
                cast.input = Some(input);
                cast.hls_slot = hls_slot;
                cast.thread = Some(thread);
            }
            Err(err) => {
                let mut snap = self.snapshot.write().expect("cast snapshot");
                let msg = format!("start casting: {err}");
                snap.phase = CastPhase::Error(msg.clone());
                snap.error = Some(msg);
            }
        }
    }

    /// Request stop without blocking the caller.
    pub fn stop_cast(&self) {
        self.abort_cast_worker();
        if let Ok(mut snap) = self.snapshot.write() {
            snap.phase = CastPhase::Idle;
            snap.stream_url = None;
            snap.error = None;
        }
    }

    /// Lookup a discovered device by id (for peer URL generation in the session).
    pub fn device_by_id(&self, device_id: &str) -> Option<CastDeviceInfo> {
        let guard = self.snapshot.read().ok()?;
        guard
            .devices
            .iter()
            .find(|d| d.id == device_id)
            .cloned()
            .or_else(|| {
                guard
                    .last_device
                    .as_ref()
                    .filter(|d| d.id == device_id)
                    .cloned()
            })
    }

    /// Stop any failed session and return to a scannable idle state without
    /// forgetting the last TV.
    pub fn reset_session(&self) {
        self.abort_cast_worker();
        if let Ok(mut snap) = self.snapshot.write() {
            snap.stream_url = None;
            snap.error = None;
            if matches!(snap.phase, CastPhase::Error(_)) {
                snap.phase = CastPhase::Idle;
            }
        }
    }

    /// Non-blocking frame handoff to the active encoder.
    pub fn push_frame(&self, frame: CastVideoFrame) {
        if let Ok(cast) = self.cast.try_lock()
            && let Some(input) = &cast.input
        {
            input.push_frame(frame);
        }
    }

    /// Non-blocking handoff of left/right Master bus samples.
    pub fn push_audio(&self, frames: &[[f32; 2]]) {
        if let Ok(cast) = self.cast.try_lock()
            && let Some(input) = &cast.input
        {
            input.push_audio(frames);
        }
    }

    /// None when not casting. While connecting, stalled or awaiting a fresh
    /// playback report, a trainer following the TV should stay flat.
    pub fn playback_active(&self) -> Option<bool> {
        let Ok(cast) = self.cast.try_lock() else {
            return Some(false);
        };
        cast.input.as_ref().map(|input| input.is_playing())
    }

    /// Clone of the latest Cast state for menus and HUD.
    pub fn snapshot(&self) -> CastSnapshot {
        match self.snapshot.read() {
            Ok(guard) => guard.clone(),
            Err(err) => err.into_inner().clone(),
        }
    }

    fn stop_scan_thread(&self) {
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
    }

    fn abort_cast_worker(&self) {
        let (hls_slot, thread) = {
            let mut cast = self.cast.lock().expect("cast session lock");
            if let Some(input) = cast.input.take() {
                input.cancelled.store(true, Ordering::Relaxed);
            }
            (cast.hls_slot.take(), cast.thread.take())
        };
        if let Some(handle) = thread {
            self.push_reap(handle);
        }
        if let Some(slot) = hls_slot {
            slot.set(None);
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
            if let Some(input) = cast.input.take() {
                input.cancelled.store(true, Ordering::Relaxed);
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
    daemon: ServiceDaemon,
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
            && scan_refreshes_devices(&snap.phase)
        {
            snap.devices = list;
        }
    }
    // The daemon owns a separate thread. Stop it before Godot unloads the
    // extension, even when discovery was closed during an active cast.
    if let Ok(done) = daemon.shutdown() {
        let _ = done.recv_timeout(SCAN_JOIN);
    }
}

fn scan_refreshes_devices(phase: &CastPhase) -> bool {
    matches!(phase, CastPhase::Scanning | CastPhase::Error(_))
}

fn prefer_ipv4(resolved: &mdns_sd::ResolvedService) -> Option<Ipv4Addr> {
    resolved
        .get_addresses_v4()
        .into_iter()
        .min_by_key(|addr| u32::from(*addr))
}

struct CastRun {
    snapshot: Arc<RwLock<CastSnapshot>>,
    input: Arc<CastInput>,
    dashboard: Option<(HlsSlot, String)>,
    device: CastDeviceInfo,
    bind_host: IpAddr,
}

impl CastRun {
    fn mark_playing(&self, url: Option<String>) {
        if let Ok(mut snap) = self.snapshot.write()
            && !self.input.cancelled.load(Ordering::Relaxed)
        {
            let (width, height) = self.input.quality.dimensions();
            snap.phase = CastPhase::Casting {
                device_name: self.device.name.clone(),
                width,
                height,
            };
            snap.stream_url = url;
            snap.error = None;
        }
    }
}

fn cast_thread(run: CastRun) {
    let CastRun {
        snapshot,
        input,
        dashboard,
        device,
        bind_host,
    } = &run;

    let stop = &input.cancelled;
    let finish_err = |msg: String| {
        input.confirm_playback_for(Duration::ZERO);
        if let Ok(mut snap) = snapshot.write()
            && !stop.load(Ordering::Relaxed)
        {
            eprintln!("PENGUIN_PASS_CAST error={msg}");
            if let Some((slot, _)) = dashboard {
                slot.set(None);
            }
            snap.phase = CastPhase::Error(msg.clone());
            snap.error = Some(msg);
            snap.stream_url = None;
        }
    };

    // rust_cast and chromiacast link rustls alongside the game's other TLS users.
    let _ = rustls::crypto::ring::default_provider().install_default();
    if std::env::var("PENGUIN_PASS_CAST_HLS").as_deref() != Ok("1") {
        match mirror::run(&run) {
            Ok(true) => return,
            Ok(false) => eprintln!("PENGUIN_PASS_CAST mirroring unavailable; using HLS"),
            Err(err) => {
                finish_err(format!("Cast mirroring: {err}"));
                return;
            }
        }
    }
    if stop.load(Ordering::Relaxed) {
        return;
    }
    // Only the compatibility receiver needs HTTP. Keep the temporary server
    // and its startup/shutdown entirely on this worker, never on Session::tick.
    let server;
    let (hls_slot, stream_url) = if let Some(pair) = dashboard {
        pair.clone()
    } else {
        server = match CastServer::start(crate::CastConfig {
            bind: SocketAddr::new(*bind_host, 0),
            course: Default::default(),
        }) {
            Ok(server) => server,
            Err(err) => return finish_err(format!("Cast HTTP: {err}")),
        };
        let Some(url) = server.cast_stream_url_for_peer(&device.host, device.port) else {
            return finish_err("No local address for Cast HTTP".into());
        };
        (server.hls_slot(), url)
    };
    let encoder = match HlsEncoder::start_ready(input, Duration::from_secs(12)) {
        Ok(enc) => enc,
        Err(msg) => {
            finish_err(msg);
            return;
        }
    };
    {
        let _guard = snapshot.read().expect("cast snapshot");
        if stop.load(Ordering::Relaxed) {
            return;
        }
        hls_slot.set(Some(encoder.dir().to_path_buf()));
    }

    let cast = match CastDevice::connect_without_host_verification(&device.host, device.port) {
        Ok(c) => c,
        Err(err) => {
            finish_err(format!("cast connect: {err}"));
            return;
        }
    };

    if stop.load(Ordering::Relaxed) {
        return;
    }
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

    if stop.load(Ordering::Relaxed) {
        let _ = cast.receiver.stop_app(&app.session_id);
        return;
    }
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

    let mut player_state = match cast.media.load(&app.transport_id, &app.session_id, &media) {
        Ok(ref status)
            if let Some(entry) = status.entries.first()
                && (entry.player_state != PlayerState::Idle || entry.idle_reason.is_none()) =>
        {
            entry.player_state
        }
        Ok(_) => {
            finish_err("TV could not play the stream".to_owned());
            return;
        }
        Err(err) => {
            finish_err(format!("cast load: {err}"));
            return;
        }
    };
    eprintln!("PENGUIN_PASS_CAST receiver={player_state}");

    run.mark_playing(Some(stream_url.clone()));

    let session_id = app.session_id.clone();
    let trace = std::env::var_os("PENGUIN_PASS_CAST_TRACE").is_some();
    let mut check_live_edge = true;
    let mut previous_time = 0.0;
    // An idle receiver need not send unsolicited traffic. Ping first, then
    // wait for its reply, so receive() cannot prevent the first heartbeat.
    let mut next_ping = Instant::now();
    while !stop.load(Ordering::Relaxed) {
        if Instant::now() >= next_ping {
            if let Err(err) = cast.heartbeat.ping() {
                finish_err(format!("cast heartbeat: {err}"));
                return;
            }
            next_ping = Instant::now() + PLAYBACK_POLL;
        }
        match cast.receive() {
            Ok(ChannelMessage::Heartbeat(HeartbeatResponse::Ping)) => {
                let _ = cast.heartbeat.pong();
            }
            Ok(ChannelMessage::Heartbeat(HeartbeatResponse::Pong)) => {
                let mut playing = false;
                if let Ok(status) = cast.media.get_status(&app.transport_id, None) {
                    for entry in status.entries {
                        if trace {
                            eprintln!(
                                "PENGUIN_PASS_CAST player={} time={:?} speed={}",
                                entry.player_state, entry.current_time, entry.playback_rate
                            );
                        }
                        // Some receivers report PLAYING at zero speed while
                        // filling their buffer. Only catch up once, after it
                        // starts moving. Never chase the user after a pause.
                        let current = entry.current_time.unwrap_or_default();
                        playing = entry.player_state == PlayerState::Playing
                            && entry.playback_rate > 0.0
                            && current > previous_time;
                        previous_time = current;
                        if playing && check_live_edge && !stop.load(Ordering::Relaxed) {
                            check_live_edge = false;
                            if let Some(target) = encoder.live_seek_target(current) {
                                match cast.media.seek(
                                    &app.transport_id,
                                    entry.media_session_id,
                                    Some(target),
                                    Some(ResumeState::PlaybackStart),
                                ) {
                                    Ok(_) => {
                                        playing = false;
                                        eprintln!(
                                            "PENGUIN_PASS_CAST live seek {current:.1}s -> {target:.1}s"
                                        );
                                    }
                                    Err(err) => eprintln!("PENGUIN_PASS_CAST seek skipped: {err}"),
                                }
                            }
                        }
                    }
                }
                input.confirm_playback_for(if playing {
                    3 * PLAYBACK_POLL
                } else {
                    Duration::ZERO
                });
                while Instant::now() < next_ping && !stop.load(Ordering::Relaxed) {
                    thread::sleep(Duration::from_millis(100));
                }
            }
            Ok(ChannelMessage::Media(MediaResponse::Status(status))) => {
                for entry in status.entries {
                    if entry.player_state != PlayerState::Playing || entry.playback_rate <= 0.0 {
                        input.confirm_playback_for(Duration::ZERO);
                    }
                    if entry.player_state == PlayerState::Idle && entry.idle_reason.is_some() {
                        finish_err(format!("TV stopped playback: {:?}", entry.idle_reason));
                        return;
                    }
                    if player_state != entry.player_state {
                        player_state = entry.player_state;
                        eprintln!("PENGUIN_PASS_CAST receiver={player_state}");
                    }
                }
            }
            Ok(ChannelMessage::Media(MediaResponse::LoadFailed(_) | MediaResponse::Error(_))) => {
                finish_err("TV could not play the stream".to_owned());
                return;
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

    drop(encoder);
    let _ = cast.receiver.stop_app(&session_id);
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scan_refreshes_devices_while_scanning_or_in_error() {
        assert!(scan_refreshes_devices(&CastPhase::Scanning));
        assert!(scan_refreshes_devices(&CastPhase::Error("x".into())));
        assert!(!scan_refreshes_devices(&CastPhase::Idle));
        assert!(!scan_refreshes_devices(&CastPhase::Casting {
            device_name: "TV".into(),
            width: 1920,
            height: 1080,
        }));
    }

    #[test]
    fn start_scan_preserves_cast_error() {
        let cast = TvCastManager::new();
        cast.snapshot.write().unwrap().phase = CastPhase::Error("sender session is closed".into());
        cast.start_scan();
        assert!(matches!(
            cast.snapshot().phase,
            CastPhase::Error(ref msg) if msg == "sender session is closed"
        ));
    }

    #[test]
    fn stop_scan_preserves_cast_error_and_devices() {
        let cast = TvCastManager::new();
        {
            let mut snap = cast.snapshot.write().unwrap();
            snap.phase = CastPhase::Error("sender session is closed".into());
            snap.error = Some("sender session is closed".into());
            snap.devices.push(CastDeviceInfo {
                id: "cast-kitchen".into(),
                name: "Kitchen TV".into(),
                model: "Chromecast".into(),
                host: "10.0.0.2".into(),
                port: 8009,
            });
        }
        cast.stop_scan();
        let snap = cast.snapshot();
        assert!(matches!(snap.phase, CastPhase::Error(_)));
        assert_eq!(snap.error.as_deref(), Some("sender session is closed"));
        assert_eq!(snap.devices.len(), 1);
    }

    #[test]
    fn device_by_id_falls_back_to_last_device() {
        let cast = TvCastManager::new();
        let living = CastDeviceInfo {
            id: "cast-living-room".to_owned(),
            name: "Living Room TV".to_owned(),
            model: "Chromecast".to_owned(),
            host: "192.168.1.50".to_owned(),
            port: 8009,
        };
        {
            let mut snap = cast.snapshot.write().unwrap();
            snap.last_device = Some(living.clone());
            snap.devices.clear();
        }
        assert_eq!(cast.device_by_id("cast-living-room"), Some(living.clone()));
        {
            let mut snap = cast.snapshot.write().unwrap();
            snap.devices.push(living.clone());
        }
        assert_eq!(cast.device_by_id("cast-living-room"), Some(living));
    }

    #[test]
    fn playback_needs_recent_progress_from_this_cast() {
        let cast = TvCastManager::new();
        assert_eq!(cast.playback_active(), None);
        cast.snapshot.write().unwrap().phase = CastPhase::Scanning;
        assert_eq!(cast.playback_active(), None);
        let input = Arc::new(CastInput::new(CastQuality::FullHd1080, 48000));
        cast.cast.lock().unwrap().input = Some(Arc::clone(&input));
        assert_eq!(cast.playback_active(), Some(false));
        input.confirm_playback_for(3 * PLAYBACK_POLL);
        assert_eq!(cast.playback_active(), Some(true));
        input.confirm_playback_for(Duration::ZERO);
        assert_eq!(cast.playback_active(), Some(false));
        cast.snapshot.write().unwrap().phase = CastPhase::Error("disconnected".into());
        cast.stop_scan();
        input.confirm_playback_for(3 * PLAYBACK_POLL);
        assert_eq!(cast.playback_active(), None);
    }
}
