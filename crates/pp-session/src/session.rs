//! The ride: physics, trainer, and the companion dashboard on one frame tick.

use std::collections::VecDeque;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;

use pp_bots::{BotConfig, PlayerInput};
use pp_cast::{CastSnapshot, CastVideoFrame, CourseProfile, TvCastManager};
use pp_core::{RoadSurface, Telemetry, TrainerCommand, TrainerSample, surface_under};
use pp_course::{Course, PathSample, Ride};
use pp_trainer::{
    ConnectionState, DiscoveredTrainer, HeartRateLink, SessionMode, SimTrainer, Trainer,
};
use pp_workout::{PlanProgress, find_plan};

use crate::coach::{Coach, CoachSnapshot, RideLogEntry, estimate_tss};
use crate::connection::{self, ConnectionStatus, LinkPhase, ResistanceMode};
use crate::course_sel::{self, BuiltRoad, CourseChoice, CourseOption, RidePhase, RouteEntry};
use crate::dash::{
    CastOpener, DashMsg, DashState, DashboardOpener, Inbox, PendingDash, cast_profile,
    cast_profile_path, handles_of, lock_dash, reap_handles, settle_pending, take_message,
};
use crate::events::{EventQueue, RideEvent};
use crate::group::{ErgSend, Group};
use crate::heart::{self, HeartRateFactory, SensorEntry};
use crate::link::{self, BleTrainerFactory, TrainerFactory, TrainerLink};
use crate::play::Play;
use crate::readout::{LiveReadout, PowerWindow};
use crate::settings::{LoadedSettings, Settings};
use crate::stats::RideStats;
use crate::trace::{RideTrace, SampleStamp, TraceTick};
use crate::zones::{self, HeartProfile, HeartZone};

#[path = "session_util.rs"]
mod session_util;

pub(crate) use session_util::*;

pub use crate::dash::DashboardRun;

#[path = "generator_preview.rs"]
mod generator_preview;
#[path = "session_course.rs"]
mod session_course;
#[path = "session_dash.rs"]
mod session_dash;
#[path = "session_files.rs"]
mod session_files;
#[path = "session_heart.rs"]
mod session_heart;
#[path = "session_link.rs"]
mod session_link;
#[path = "session_misc.rs"]
mod session_misc;
#[path = "session_play.rs"]
mod session_play;
#[path = "session_room.rs"]
mod session_room;
#[path = "session_sim.rs"]
mod session_sim;
#[path = "session_tick.rs"]
mod session_tick;

/// Smallest Zwift virtual gear sent over trainer service `0xFC82`.
pub const MIN_VIRTUAL_GEAR: u8 = 1;
/// Largest Zwift virtual gear sent over trainer service `0xFC82`.
pub const MAX_VIRTUAL_GEAR: u8 = 24;
/// Default virtual gear at ride start.
pub const DEFAULT_VIRTUAL_GEAR: u8 = 12;

/// Keyboard power change, in watts, applied by [`Session::nudge_sim_power`].
pub const SIM_POWER_STEP_W: u16 = 25;

/// Highest simulated target power, in watts.
pub const SIM_POWER_MAX_W: u16 = 1500;

/// Cadence reported by the simulated rider while power is above 0 W, in revolutions per minute.
///
/// Coasting (0 W) reports 0 rpm.
pub const SIM_PEDAL_CADENCE_RPM: f32 = 85.0;

/// Spacing of the elevation chart sent to the companion dashboard, in meters.
pub const DASHBOARD_PROFILE_STEP_M: f64 = 20.0;

/// How long a trainer stays on the pairing list after its last advertisement, in seconds.
///
/// One missed packet does not remove the row. Eight seconds is several
/// advertisement intervals for a trainer that broadcasts about once a second.
pub const PAIRING_HOLD_S: f64 = 8.0;

/// How long title **Start** waits for a remembered trainer, in seconds.
///
/// A trainer that never advertises must not pin the rider on the title. After
/// this wait the game opens pairing so the rider can retry or pick another
/// trainer. The simulated rider is not offered as that recovery.
pub const REMEMBERED_TRAINER_WAIT_S: f64 = 10.0;

/// Title-card facts for the course the session is riding.
#[derive(Debug, Clone, PartialEq)]
pub struct CourseFacts {
    /// Course name.
    pub name: String,
    /// Lap length, in meters. On a route that is not a loop this is the route length.
    pub length_m: f64,
    /// Total ascent of one lap, in meters.
    pub total_ascent_m: f32,
    /// Steepest uphill grade, in percent.
    pub steepest_up_pct: f32,
    /// Steepest downhill grade, in percent. Negative is downhill.
    pub steepest_down_pct: f32,
    /// `true` when the course returns to its start line.
    ///
    /// This session only rides closed loops, so this is `true`.
    pub is_loop: bool,
}

/// One sample of the road ahead of the rider.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct AheadPoint {
    /// Distance ahead of the rider, in meters.
    pub ahead_m: f64,
    /// Distance from the start line, in meters, wrapped onto the lap.
    pub distance_m: f64,
    /// Elevation above the course datum, in meters.
    pub elevation_m: f32,
    /// Grade, in percent. Positive is uphill.
    pub grade_pct: f32,
}

/// One row of the pairing list.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PairingEntry {
    /// Bluetooth address or the id the trainer reported.
    pub id: String,
    /// Advertised name.
    pub name: String,
    /// Received signal strength, in dBm, when the adapter reported it.
    pub rssi_dbm: Option<i16>,
    /// Signal bars, from 0 to 4. See [`crate::signal_bars`].
    pub bars: u8,
    /// `true` when this row matches [`Settings::last_trainer_id`](crate::Settings::last_trainer_id).
    pub remembered: bool,
    /// Advertises the Fitness Machine Service.
    pub ftms: bool,
    /// Advertises the Cycling Power Service.
    pub cycling_power: bool,
    /// Advertises the Tacx FE-C service.
    pub fec: bool,
}

struct SeenTrainer {
    id: String,
    name: String,
    rssi_dbm: Option<i16>,
    last_seen_s: f64,
    ftms: bool,
    cycling_power: bool,
    fec: bool,
}

struct Observation {
    physics: TrainerSample,
    power_w: Option<f32>,
    cadence_rpm: Option<f32>,
    heart_rate_bpm: Option<u8>,
}

/// Who is supplying power for the ride.
#[derive(Debug, Clone, PartialEq)]
pub enum ActiveSource {
    /// Keyboard or gamepad target on [`SimTrainer`].
    Simulated,
    /// A Bluetooth trainer, including one that is retrying after a drop.
    Trainer {
        /// Name advertised by the trainer, or the id used to connect.
        name: String,
        /// Link lifecycle. [`ConnectionState::Disconnected`] and
        /// [`ConnectionState::Failed`] stay on this source so the keyboard
        /// target cannot push the bike while the rider is stopped.
        state: ConnectionState,
    },
}

/// Plain snapshot for the HUD.
#[derive(Debug, Clone, PartialEq)]
pub struct SessionStatus {
    /// Trainer that currently feeds [`Session::tick`].
    pub source: ActiveSource,
    /// One line for the HUD, such as `Simulated rider` or
    /// `Tacx Neo 2T: connected, resistance follows the road`.
    ///
    /// A trainer warning from [`Trainer::last_warning`] is appended in
    /// parentheses when one is present.
    pub line: String,
    /// Dashboard URLs. Empty when the dashboard is off or failed to bind.
    pub dashboard_urls: Vec<String>,
    /// Why the dashboard is not running, when it was requested and failed.
    ///
    /// `None` when the dashboard is running, starting, or switched off.
    pub dashboard_error: Option<String>,
    /// Whether the dashboard is off, starting, running, or failed.
    pub dashboard: crate::dash::DashboardRun,
}

/// Injected Bluetooth factory and dashboard bind, for tests and the game.
///
/// [`SessionOptions::default`] is the real trainer and an all-interfaces
/// bind. Tests pass a fake factory and a loopback port so they never touch
/// Bluetooth or a fixed port.
pub struct SessionOptions {
    /// Called from [`Session::start_scan`] the first time a trainer is needed.
    pub trainer_factory: Box<dyn TrainerFactory>,
    /// Interface the dashboard binds. The game uses an unspecified address
    /// so a phone or tablet on the LAN can open the page. Tests use loopback.
    pub dashboard_host: IpAddr,
    /// Port override. `None` uses [`Settings::dashboard_port`].
    ///
    /// `Some(0)` asks the operating system for a free port each time the
    /// dashboard starts. A fixed override ignores later port edits in
    /// [`Settings`] until the session is rebuilt.
    pub dashboard_port: Option<u16>,
}

impl Default for SessionOptions {
    fn default() -> Self {
        Self {
            trainer_factory: Box::new(BleTrainerFactory),
            dashboard_host: IpAddr::V4(Ipv4Addr::UNSPECIFIED),
            dashboard_port: None,
        }
    }
}

/// One ride: course physics, the active trainer, settings, the dashboard,
/// and an optional multiplayer room.
///
/// The simulated rider is active until a Bluetooth trainer reaches
/// [`ConnectionState::Connected`]. Dropping the session joins the short-lived
/// threads that dispose of a trainer or a dashboard. That join can take a few
/// seconds and belongs on shutdown, not in the frame loop.
pub struct Session {
    settings: Settings,
    ride: Ride,
    sim: SimTrainer,
    sim_power_w: u16,
    trainer: Option<Box<dyn TrainerLink>>,
    factory: Box<dyn TrainerFactory>,
    want_trainer: bool,
    using_trainer: bool,
    /// Process opt-in: persist progress when the ride used the simulated rider (`--track-simulated`).
    track_simulated: bool,
    /// Sticky for the current recording: virtual / untracked when sim watts, non-real
    /// trainer source, or explicit disconnect back to the keyboard occurred.
    ride_virtual: bool,
    /// When false, this process must not treat trainer rides as Strava-real (`--fake-trainer`).
    trainer_source_real: bool,
    heart_radio_enabled: bool,
    /// Snapshot for [`last_saved_ride`]: Strava eligibility at FIT write (survives [`Session::restart`]).
    last_saved_ride_strava_eligible: bool,
    saw_connected: bool,
    requested_id: Option<String>,
    auto_id: Option<String>,
    /// [`Self::clock_s`] when [`Self::auto_connect`] started waiting for [`Settings::last_trainer_id`].
    remembered_wait_started_s: Option<f64>,
    /// The remembered trainer did not connect before [`REMEMBERED_TRAINER_WAIT_S`].
    remembered_wait_expired: bool,
    spawn_error: Option<String>,
    connect_error: Option<String>,
    switching_mode: bool,
    dash: Mutex<DashState>,
    opener: Arc<dyn DashboardOpener>,
    dashboard_host: IpAddr,
    dashboard_port_override: Option<u16>,
    drop_threads: Vec<JoinHandle<()>>,
    tv_cast: Option<TvCastManager>,
    cast_grades: VecDeque<(f64, f32)>,
    clock_s: f64,
    power: PowerWindow,
    stats: RideStats,
    events: EventQueue,
    seen: Vec<SeenTrainer>,
    ride_ended: bool,
    steepest_up_pct: f32,
    steepest_down_pct: f32,
    link_lost: bool,
    control_notified: bool,
    stored_phase: LinkPhase,
    last_dashboard_error: Option<String>,
    phase: RidePhase,
    choice: CourseChoice,
    custom_routes: Vec<RouteEntry>,
    catalog: Option<Vec<CourseOption>>,
    generator_preview: generator_preview::GeneratorPreview,
    trace: RideTrace,
    last_grade_sent: Option<f32>,
    /// Lap distance at the last road-feel send; `None` until the first send.
    road_feel_lap_distance_m: Option<f64>,
    traced_speed_mps: f32,
    heart_factory: Option<Box<dyn HeartRateFactory>>,
    heart: Option<Box<dyn HeartRateLink>>,
    /// Remembered strap id or name; connect when it appears in `discovered()`.
    heart_auto_query: Option<String>,
    heart_error: Option<String>,
    heart_was_connected: bool,
    recorder: Option<pp_record::Recorder>,
    rides_dir_override: Option<PathBuf>,
    settings_path: Option<PathBuf>,
    last_saved_ride: Option<PathBuf>,
    utc_offset_s: i32,
    play_state: Play,
    coach: Coach,
    group: Group,
    virtual_gear: u8,
    room: Option<crate::room::Seat>,
    lobby: Option<Box<dyn pp_net::Lobby>>,
    lobby_role: Option<LobbyRole>,
    lobby_visibility: pp_net::Visibility,
    ride_listings: Vec<pp_net::LobbyListing>,
    join_target: Option<pp_net::JoinTarget>,
    reconnect_deadline_s: Option<f64>,
    reconnect_next_s: f64,
    reconnect_rider_id: Option<u8>,
    join_previous_rider_id: Option<u8>,
    solo_after_reconnect: bool,
    guest_prefs: Option<crate::room::GuestPrefs>,
    last_room_identity: Option<pp_net::LocalIdentity>,
    last_publish_s: f64,
    published_summary: Option<pp_net::RideSummary>,
    fake_riders: Option<(pp_net::MemoryNet, crate::room::FakeRiders)>,
    room_course_fp: Option<u64>,
    room_sky: Option<(String, String)>,
    state_seq: u16,
    bot_seq: u16,
    room_race_finished: bool,
    room_finish_announced: std::collections::HashSet<u8>,
    /// A `together_host` or `together_join` is in flight or active.
    lobby_engaged: bool,
    /// Arc held while the active ride is [`BuiltRoad::Endless`].
    endless_route: Option<std::sync::Arc<pp_routegen::EndlessRoute>>,
    /// Owner-change transport for lobby tests.
    #[cfg(test)]
    test_owner_net: Option<std::sync::Arc<std::sync::Mutex<pp_net::MemoryNet>>>,
    /// Take host transport on the next `OwnerChanged`.
    #[cfg(test)]
    test_owner_promote: bool,
    /// Host blob from the previous owner in lobby tests.
    #[cfg(test)]
    test_owner_handover: Option<pp_net::Handover>,
}
/// High bit set on a human rider drawn through [`pp_bots::BotState`].
const REMOTE_HUMAN_ID: u32 = 0x8000_0000;

fn builtin_course(offer: &pp_net::CourseOffer) -> Option<CourseChoice> {
    match offer {
        pp_net::CourseOffer::PenguinPass => Some(CourseChoice::json_route("penguin_pass")),
        pp_net::CourseOffer::LonelyRoad => Some(CourseChoice::json_route("lonely_road")),
        pp_net::CourseOffer::Custom { .. } | pp_net::CourseOffer::Generated { .. } => None,
    }
}

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/routes` directory that exists.
fn discover_repo_routes_dir() -> Option<PathBuf> {
    if let Ok(mut dir) = std::env::current_dir() {
        loop {
            let candidate = dir.join("godot").join("routes");
            if candidate.is_dir() {
                return Some(candidate);
            }
            if !dir.pop() {
                break;
            }
        }
    }
    let from_manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/routes");
    from_manifest.is_dir().then_some(from_manifest)
}

/// Compile-time pack bytes for a route that was already embedded before a
/// generic folder scan. Used only when the session has no loaded JSON and no
/// repo `godot/routes/<id>/route.json`.
fn pack_route_json(id: &str) -> Option<&'static str> {
    match id {
        "penguin_pass" => Some(include_str!(
            "../../../godot/routes/penguin_pass/route.json"
        )),
        "lonely_road" => Some(include_str!("../../../godot/routes/lonely_road/route.json")),
        "millbrook_crossing" => Some(include_str!(
            "../../../godot/routes/millbrook_crossing/route.json"
        )),
        "redrock_caldera" => Some(include_str!(
            "../../../godot/routes/redrock_caldera/route.json"
        )),
        "welcome_to_the_jungle" => Some(include_str!(
            "../../../godot/routes/welcome_to_the_jungle/route.json"
        )),
        _ => None,
    }
}

/// Route JSON for a ride-together payload.
///
/// Prefers the scanned pack on this session, then `godot/routes/<id>/route.json`
/// from a discovered repo routes directory, then compile-time pack bytes.
fn route_json_for_id(id: &str, custom_routes: &[RouteEntry]) -> Option<String> {
    if !pp_course::is_route_id(id) {
        return None;
    }
    if let Some(json) = custom_routes
        .iter()
        .find(|entry| entry.id == id)
        .and_then(|entry| entry.route_json.as_deref())
        .filter(|json| !json.is_empty())
    {
        return Some(json.to_owned());
    }
    if let Some(dir) = discover_repo_routes_dir() {
        let path = dir.join(id).join("route.json");
        if let Ok(json) = std::fs::read_to_string(path)
            && !json.is_empty()
        {
            return Some(json);
        }
    }
    pack_route_json(id).map(str::to_owned)
}

/// Wire offer for a JSON route. Penguin Pass and Lonely Road keep their
/// dedicated [`pp_net::CourseOffer`] discriminants; other ids travel as Custom.
fn offer_for_route_id(id: &str) -> pp_net::CourseOffer {
    match id {
        "penguin_pass" => pp_net::CourseOffer::PenguinPass,
        "lonely_road" => pp_net::CourseOffer::LonelyRoad,
        other => pp_net::CourseOffer::Custom {
            id: other.to_owned(),
        },
    }
}

fn bot_rider_state(bot: &pp_bots::BotState, seq: u16, clock_ms: u32) -> pp_net::RiderState {
    pp_net::RiderState::from_quantities(pp_net::RiderQuantities {
        seq,
        clock_ms,
        distance_m: bot.total_distance_m,
        speed_mps: bot.speed_mps,
        power_w: bot.power_w,
        cadence_rpm: bot.cadence_rpm,
        heart_bpm: 0.0,
        slot: bot.slot,
        flags: pp_net::RiderFlags {
            standing: bot.standing,
            coasting: bot.power_w <= 0.0,
            powerup: false,
            finished: false,
            trainer_down: false,
        },
    })
}

/// What to do with the room after one [`pp_net::RoomEvent`].
enum RoomFollow {
    Keep,
    Leave,
    Drop,
}

/// Which lobby request is waiting on [`pp_net::LobbyEvent::Joined`].
enum LobbyRole {
    Host,
    Join,
}
impl Drop for Session {
    fn drop(&mut self) {
        self.together_leave();
        self.trace.flush();
        self.finish_play();
        self.save_ride();
        if let Some(trainer) = self.trainer.take() {
            self.defer_drop(trainer);
        }
        let (server, mut handles) = {
            let mut dash = lock_dash(&self.dash);
            dash.phase = crate::dash::DashboardRun::Off;
            if let Some(pending) = dash.current.take() {
                pending.cancel.store(true, Ordering::SeqCst);
                handles_of(pending, &mut dash);
            }
            let retired = std::mem::take(&mut dash.retired);
            for pending in retired {
                pending.cancel.store(true, Ordering::SeqCst);
                handles_of(pending, &mut dash);
            }
            let server = dash.server.take();
            let handles = std::mem::take(&mut dash.drop_threads);
            (server, handles)
        };
        if let Some(server) = server {
            self.defer_drop(server);
        }
        if let Some(cast) = self.tv_cast.take() {
            drop(cast);
        }
        self.drop_threads.append(&mut handles);
        for handle in self.drop_threads.drain(..) {
            let _ = handle.join();
        }
    }
}

#[cfg(test)]
impl Session {
    pub(crate) fn test_lobby_event(&mut self, event: pp_net::LobbyEvent) {
        self.on_lobby_event(event);
    }

    pub(crate) fn test_arm_owner_net(
        &mut self,
        net: std::sync::Arc<std::sync::Mutex<pp_net::MemoryNet>>,
    ) {
        self.test_owner_net = Some(net);
    }

    pub(crate) fn test_mark_owner_promote(&mut self) {
        self.test_owner_promote = true;
    }

    pub(crate) fn test_set_owner_handover(&mut self, handover: pp_net::Handover) {
        self.test_owner_handover = Some(handover);
    }

    fn test_owner_host_io(&self) -> Option<Box<dyn pp_net::HostIo>> {
        if !self.test_owner_promote {
            return None;
        }
        let net = self.test_owner_net.as_ref()?.lock().ok()?;
        Some(net.host_io())
    }

    fn test_owner_client_io(&self) -> Option<Box<dyn pp_net::ClientIo>> {
        if self.test_owner_promote {
            return None;
        }
        let net = self.test_owner_net.as_ref()?.lock().ok()?;
        Some(net.open_client().1)
    }
}

#[cfg(test)]
#[path = "session_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "session_start_gate_tests.rs"]
mod session_start_gate_tests;

#[cfg(test)]
#[path = "session_generator_preview_tests.rs"]
mod session_generator_preview_tests;
