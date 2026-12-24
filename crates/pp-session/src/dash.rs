//! Companion dashboard bind and background thread.
//!
//! [`DashState`] and [`lock_dash`] back the optional LAN dashboard. The frame
//! loop uses [`Receiver::try_recv`](std::sync::mpsc::Receiver::try_recv) only
//! and never joins the dashboard thread during a tick.

use std::net::SocketAddr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, TryRecvError};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;

use pp_cast::{
    CastConfig, CastServer, CourseProfile, HlsSlot, ProfilePoint as CastPoint, RideCommand,
};
use pp_core::Telemetry;
use pp_course::{Course, PathSample};

/// Where the companion dashboard is in its background start.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DashboardRun {
    /// The dashboard is switched off.
    Off,
    /// A bind is in progress on a background thread. URLs are not ready yet.
    Starting,
    /// The dashboard is listening.
    Running,
    /// The last start failed. [`crate::SessionStatus::dashboard_error`] has the reason.
    Failed,
}

pub trait DashboardHost: Send {
    fn publish(&self, telemetry: Telemetry);
    fn publish_status(&self, status: pp_cast::RideStatus);
    fn set_course(&self, course: CourseProfile);
    fn urls(&self) -> Vec<String>;

    fn hls_slot(&self) -> Option<HlsSlot> {
        None
    }

    fn cast_stream_url_for_peer(&self, _host: &str, _port: u16) -> Option<String> {
        None
    }

    fn take_commands(&self) -> Vec<RideCommand> {
        Vec::new()
    }
}

impl DashboardHost for CastServer {
    fn publish(&self, telemetry: Telemetry) {
        CastServer::publish(self, telemetry);
    }

    fn publish_status(&self, status: pp_cast::RideStatus) {
        CastServer::publish_status(self, status);
    }

    fn set_course(&self, course: CourseProfile) {
        CastServer::set_course(self, course);
    }

    fn urls(&self) -> Vec<String> {
        CastServer::urls(self)
    }

    fn hls_slot(&self) -> Option<HlsSlot> {
        Some(CastServer::hls_slot(self))
    }

    fn cast_stream_url_for_peer(&self, host: &str, port: u16) -> Option<String> {
        CastServer::cast_stream_url_for_peer(self, host, port)
    }

    fn take_commands(&self) -> Vec<RideCommand> {
        CastServer::take_commands(self)
    }
}

/// Opens a [`CastServer`] on a background thread.
pub(crate) trait DashboardOpener: Send + Sync {
    fn open(
        &self,
        bind: SocketAddr,
        course: CourseProfile,
    ) -> Result<Box<dyn DashboardHost>, String>;
}

/// Default [`DashboardOpener`] used by [`crate::Session`].
pub(crate) struct CastOpener;

impl DashboardOpener for CastOpener {
    fn open(
        &self,
        bind: SocketAddr,
        course: CourseProfile,
    ) -> Result<Box<dyn DashboardHost>, String> {
        match CastServer::start(CastConfig { bind, course }) {
            Ok(server) => Ok(Box::new(server)),
            Err(err) => Err(err.to_string()),
        }
    }
}

pub(crate) struct DashState {
    pub phase: DashboardRun,
    pub error: Option<String>,
    pub server: Option<Box<dyn DashboardHost>>,
    pub pending_course: Option<CourseProfile>,
    pub current: Option<PendingDash>,
    pub retired: Vec<PendingDash>,
    pub drop_threads: Vec<JoinHandle<()>>,
}

impl Default for DashState {
    fn default() -> Self {
        Self {
            phase: DashboardRun::Off,
            error: None,
            server: None,
            pending_course: None,
            current: None,
            retired: Vec::new(),
            drop_threads: Vec::new(),
        }
    }
}

pub(crate) struct PendingDash {
    pub rx: Receiver<DashMsg>,
    pub handle: Option<JoinHandle<()>>,
    pub cancel: Arc<AtomicBool>,
}

pub(crate) enum DashMsg {
    Ready(Box<dyn DashboardHost>),
    Failed(String),
    Cancelled,
}

pub(crate) enum Inbox {
    Waiting,
    Message(DashMsg),
}

pub(crate) fn lock_dash(mutex: &Mutex<DashState>) -> MutexGuard<'_, DashState> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

pub(crate) fn take_message(rx: &Receiver<DashMsg>) -> Inbox {
    match rx.try_recv() {
        Ok(message) => Inbox::Message(message),
        Err(TryRecvError::Empty) => Inbox::Waiting,
        Err(TryRecvError::Disconnected) => Inbox::Message(DashMsg::Failed(
            "dashboard thread stopped before it was listening".to_owned(),
        )),
    }
}

pub(crate) fn settle_pending(
    mut pending: PendingDash,
    message: DashMsg,
    install: bool,
    dash: &mut DashState,
) {
    if let Some(handle) = pending.handle.take() {
        let _ = handle.join();
    }
    let cancelled = pending.cancel.load(Ordering::SeqCst);
    match message {
        DashMsg::Ready(server) if install && !cancelled => {
            dash.server = Some(server);
            dash.phase = DashboardRun::Running;
            dash.error = None;
        }
        DashMsg::Ready(server) => {
            if let Some(handle) = spawn_drop(server) {
                dash.drop_threads.push(handle);
            }
        }
        DashMsg::Failed(err) if install && !cancelled => {
            dash.server = None;
            dash.phase = DashboardRun::Failed;
            dash.error = Some(err);
        }
        DashMsg::Failed(_) | DashMsg::Cancelled => {}
    }
}

pub(crate) fn spawn_drop(value: impl Send + 'static) -> Option<JoinHandle<()>> {
    std::thread::Builder::new()
        .name("pp-session-drop".to_owned())
        .spawn(move || drop(value))
        .ok()
}

pub(crate) fn reap_handles(handles: &mut Vec<JoinHandle<()>>) {
    let pending = std::mem::take(handles);
    for handle in pending {
        if handle.is_finished() {
            let _ = handle.join();
        } else {
            handles.push(handle);
        }
    }
}

pub(crate) fn handles_of(mut pending: PendingDash, dash: &mut DashState) {
    drop(pending.rx);
    if let Some(handle) = pending.handle.take() {
        dash.drop_threads.push(handle);
    }
}

/// Elevation chart sent to the companion dashboard.
pub(crate) fn cast_profile(course: &Course) -> CourseProfile {
    CourseProfile {
        name: course.name().to_owned(),
        length_m: course.length_m(),
        points: course
            .profile(crate::session::DASHBOARD_PROFILE_STEP_M)
            .into_iter()
            .map(|point| CastPoint {
                distance_m: point.distance_m,
                elevation_m: point.elevation_m,
            })
            .collect(),
    }
}

/// Elevation chart for an endless preview segment.
pub(crate) fn cast_profile_path(path: &dyn PathSample, name: &str, length_m: f64) -> CourseProfile {
    let step = crate::session::DASHBOARD_PROFILE_STEP_M;
    let mut points = Vec::new();
    let mut distance = 0.0;
    while distance <= length_m {
        points.push(CastPoint {
            distance_m: distance,
            elevation_m: path.elevation_at(distance) as f32,
        });
        distance += step;
    }
    CourseProfile {
        name: name.to_owned(),
        length_m,
        points,
    }
}
