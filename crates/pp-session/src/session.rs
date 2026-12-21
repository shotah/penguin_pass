//! The ride: physics, trainer, and the companion dashboard on one frame tick.

use std::collections::VecDeque;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::{SystemTime, UNIX_EPOCH};

use pp_bots::{BotConfig, PlayerInput};
use pp_cast::{
    CastConfig, CastServer, CastSnapshot, CastVideoFrame, CourseProfile, HlsSlot,
    ProfilePoint as CastPoint, TvCastManager,
};
use pp_core::{RoadSurface, Telemetry, TrainerCommand, TrainerSample, surface_under};
use pp_course::{Course, PathSample, Ride};
use pp_trainer::{
    ConnectionState, DiscoveredTrainer, HeartRateLink, SessionMode, SimTrainer, Trainer,
};
use pp_workout::{PlanProgress, find_plan};

use crate::coach::{Coach, CoachSnapshot, RideLogEntry, estimate_tss};
use crate::connection::{self, ConnectionStatus, LinkPhase, ResistanceMode};
use crate::course_sel::{self, BuiltRoad, CourseChoice, CourseOption, RidePhase, RouteEntry};
use crate::events::{EventQueue, RideEvent};
use crate::group::{ErgSend, Group};
use crate::heart::{self, HeartRateFactory, SensorEntry};
use crate::link::{BleTrainerFactory, TrainerFactory, TrainerLink};
use crate::play::Play;
use crate::readout::{LiveReadout, PowerWindow};
use crate::settings::{LoadedSettings, Settings};
use crate::stats::RideStats;
use crate::trace::{RideTrace, SampleStamp, TraceTick};
use crate::zones::{self, HeartProfile, HeartZone};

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

/// Where the companion dashboard is in its background start.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DashboardRun {
    /// The dashboard is switched off.
    Off,
    /// A bind is in progress on a background thread. URLs are not ready yet.
    Starting,
    /// The dashboard is listening.
    Running,
    /// The last start failed. [`SessionStatus::dashboard_error`] has the reason.
    Failed,
}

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
    pub dashboard: DashboardRun,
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
    saw_connected: bool,
    requested_id: Option<String>,
    auto_id: Option<String>,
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
    trace: RideTrace,
    last_grade_sent: Option<f32>,
    traced_speed_mps: f32,
    heart_factory: Option<Box<dyn HeartRateFactory>>,
    heart: Option<Box<dyn HeartRateLink>>,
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

impl Session {
    /// Start in [`RidePhase::Riding`] on `settings.course` with the simulated rider.
    ///
    /// The default course is Penguin Pass. A saved course that cannot be
    /// generated falls back to Penguin Pass and queues
    /// [`RideEvent::CourseUnavailable`]. When the dashboard is enabled this
    /// binds it. A bind failure is stored on [`SessionStatus::dashboard_error`]
    /// and does not fail construction. Bluetooth is not opened until
    /// [`Session::start_scan`] or [`Session::connect`].
    #[must_use]
    pub fn new(settings: Settings) -> Self {
        Self::with_options(settings, SessionOptions::default())
    }

    /// [`Session::new`] with a caller-supplied trainer factory and dashboard bind.
    #[must_use]
    pub fn with_options(settings: Settings, options: SessionOptions) -> Self {
        course_sel::warm_catalog();
        let mut settings = settings.normalized();
        let (road, choice, fallback) =
            course_sel::open_course(&settings.course, settings.course_reversed, &[]);
        if fallback.is_none() || !matches!(settings.course, CourseChoice::Custom { .. }) {
            settings.course = choice.clone();
        }
        if matches!(settings.course, CourseChoice::Endless { .. }) {
            settings.course_reversed = false;
        }
        let mut sim = SimTrainer::new("Simulated rider");
        sim.set_power(0);
        sim.set_cadence(0.0);
        let (steepest_up_pct, steepest_down_pct) = grade_extremes_road(&road);
        let endless_route = endless_route_from_road(&road);
        let ride = ride_from_built(road, settings.rider_profile());
        let mut session = Self {
            settings,
            ride,
            sim,
            sim_power_w: 0,
            trainer: None,
            factory: options.trainer_factory,
            want_trainer: false,
            using_trainer: false,
            saw_connected: false,
            requested_id: None,
            auto_id: None,
            spawn_error: None,
            connect_error: None,
            switching_mode: false,
            dash: Mutex::new(DashState::default()),
            opener: Arc::new(CastOpener),
            dashboard_host: options.dashboard_host,
            dashboard_port_override: options.dashboard_port,
            drop_threads: Vec::new(),
            tv_cast: None,
            cast_grades: VecDeque::new(),
            clock_s: 0.0,
            power: PowerWindow::new(),
            stats: RideStats::new(),
            events: EventQueue::default(),
            seen: Vec::new(),
            ride_ended: false,
            steepest_up_pct,
            steepest_down_pct,
            link_lost: false,
            control_notified: false,
            stored_phase: LinkPhase::Idle,
            last_dashboard_error: None,
            phase: RidePhase::Riding,
            choice,
            custom_routes: Vec::new(),
            catalog: None,
            trace: RideTrace::from_env(),
            last_grade_sent: None,
            traced_speed_mps: 0.0,
            heart_factory: None,
            heart: None,
            heart_error: None,
            heart_was_connected: false,
            recorder: None,
            rides_dir_override: None,
            settings_path: None,
            last_saved_ride: None,
            utc_offset_s: 0,
            play_state: Play::new(),
            coach: Coach::new(),
            group: Group::new(),
            virtual_gear: DEFAULT_VIRTUAL_GEAR,
            room: None,
            lobby: None,
            lobby_role: None,
            lobby_visibility: pp_net::Visibility::Friends,
            ride_listings: Vec::new(),
            join_target: None,
            reconnect_deadline_s: None,
            reconnect_next_s: 0.0,
            reconnect_rider_id: None,
            join_previous_rider_id: None,
            solo_after_reconnect: false,
            guest_prefs: None,
            last_room_identity: None,
            last_publish_s: 0.0,
            published_summary: None,
            fake_riders: None,
            room_course_fp: None,
            room_sky: None,
            state_seq: 0,
            bot_seq: 0,
            room_race_finished: false,
            room_finish_announced: std::collections::HashSet::new(),
            lobby_engaged: false,
            endless_route,
            #[cfg(test)]
            test_owner_net: None,
            #[cfg(test)]
            test_owner_promote: false,
            #[cfg(test)]
            test_owner_handover: None,
        };
        if let Some(detail) = fallback {
            session.events.push(RideEvent::CourseUnavailable { detail });
        }
        session.start_dashboard();
        session.attach_files();
        session.start_recording();
        session
    }

    /// Directory FIT ride files are written to.
    ///
    /// [`Settings::rides_folder`] wins. Otherwise this is a `rides` folder
    /// next to the settings file passed to [`Self::set_settings_path`].
    /// [`Self::set_rides_dir`] replaces both. With none of those set, the
    /// returned path is `rides` and nothing is written.
    #[must_use]
    pub fn rides_dir(&self) -> PathBuf {
        self.resolved_rides_dir()
            .unwrap_or_else(|| PathBuf::from("rides"))
    }

    /// Path of the last ride file this session wrote.
    #[must_use]
    pub fn last_saved_ride(&self) -> Option<PathBuf> {
        self.last_saved_ride.clone()
    }

    /// Write rides to `dir`, or stop overriding the settings folder when `None`.
    ///
    /// Tests pass a temporary directory. A missing directory is created on
    /// the first save. Without this, without [`Settings::rides_folder`], and
    /// without [`Self::set_settings_path`], ending a ride writes nothing.
    pub fn set_rides_dir(&mut self, dir: Option<PathBuf>) {
        self.rides_dir_override = dir;
        self.attach_files();
    }

    /// Folder for finish-line PNGs when the session knows where player files live.
    ///
    /// `screenshots` next to the settings file, or next to the parent of the
    /// rides directory when that is the only path the session has. The
    /// directory is not created here.
    #[must_use]
    pub fn screenshots_dir(&self) -> Option<PathBuf> {
        self.resolved_screenshots_dir()
    }

    /// Path for one finish-line PNG, or `None` when no screenshot folder is known.
    ///
    /// The file name uses local time ([`Self::set_utc_offset_minutes`]) and
    /// [`pp_record::screenshot_file_name`]. An existing file gets `-2`, then
    /// `-3`, up to `-99`. Nothing is created on disk.
    #[must_use]
    pub fn screenshot_path(&self, segment: &str) -> Option<PathBuf> {
        let dir = self.resolved_screenshots_dir()?;
        let local_unix_s = local_unix_now(self.utc_offset_s);
        let base = dir.join(pp_record::screenshot_file_name(segment, local_unix_s));
        if !base.exists() {
            return Some(base);
        }
        let stem = base.file_stem()?.to_string_lossy();
        for suffix in 2..=99 {
            let candidate = dir.join(format!("{stem}-{suffix}.png"));
            if !candidate.exists() {
                return Some(candidate);
            }
        }
        None
    }

    /// Local time minus UTC, in minutes, for ride file names started afterwards.
    ///
    /// `0` until this is called. The FIT timestamps stay UTC. A later call
    /// does not rename a ride that is already being recorded.
    pub fn set_utc_offset_minutes(&mut self, minutes: i32) {
        self.utc_offset_s = minutes.saturating_mul(60);
    }

    /// Remember the settings file so rides default to `<its folder>/rides`.
    pub fn set_settings_path(&mut self, path: impl Into<PathBuf>) {
        self.settings_path = Some(path.into());
        self.attach_files();
    }

    /// Write each later tick to `dir/ride.csv`, or stop when `dir` is `None`.
    ///
    /// Construction opens the same file when `PENGUIN_PASS_TRACE_DIR` names a
    /// directory. That variable is read only then. Tests pass the directory
    /// here. A missing directory is created. If the file cannot be opened,
    /// one warning is printed and the ride continues.
    pub fn set_trace_dir(&mut self, dir: Option<PathBuf>) {
        self.trace.flush();
        self.trace = match dir {
            Some(dir) => RideTrace::open(&dir),
            None => RideTrace::off(),
        };
    }

    /// Install the heart-rate strap link, or drop it when `factory` is `None`.
    ///
    /// Nothing is spawned until this is called. A remembered
    /// [`Settings::heart_rate_id`] is connected immediately. Straps that are
    /// only nearby are listed and left alone until [`Self::connect_heart_rate`].
    /// The trainer link is not touched.
    pub fn set_heart_rate_factory(&mut self, factory: Option<Box<dyn HeartRateFactory>>) {
        self.disconnect_heart();
        self.heart_factory = factory;
        self.open_heart();
    }

    /// Straps seen by the strap link, strongest first.
    ///
    /// Empty when no strap link is installed. `remembered` matches
    /// [`Settings::heart_rate_id`] or [`Settings::heart_rate_name`].
    /// [`crate::signal_bars`] is the same rule as the trainer pairing list.
    #[must_use]
    pub fn heart_rate_entries(&self) -> Vec<SensorEntry> {
        let Some(link) = self.heart.as_ref() else {
            return Vec::new();
        };
        let saved_id = self.settings.heart_rate_id.as_deref();
        let saved_name = self.settings.heart_rate_name.as_deref();
        let mut entries: Vec<SensorEntry> = link
            .discovered()
            .iter()
            .map(|sensor| heart::entry(sensor, saved_id, saved_name))
            .collect();
        entries.sort_by(|left, right| {
            right
                .bars
                .cmp(&left.bars)
                .then_with(|| rssi_rank(right.rssi_dbm).cmp(&rssi_rank(left.rssi_dbm)))
                .then_with(|| left.name.cmp(&right.name))
                .then_with(|| left.id.cmp(&right.id))
        });
        entries
    }

    /// Connect the strap link to `id` and remember it.
    ///
    /// `id` is a Bluetooth address or a name fragment. Does nothing when no
    /// strap link is installed. The trainer is left as it is.
    pub fn connect_heart_rate(&mut self, id: &str) {
        let query = id.trim();
        if query.is_empty() || self.heart.is_none() {
            return;
        }
        let matched = self.heart.as_ref().and_then(|link| {
            link.discovered().into_iter().find(|sensor| {
                sensor.id.eq_ignore_ascii_case(query)
                    || sensor
                        .name
                        .to_ascii_lowercase()
                        .contains(&query.to_ascii_lowercase())
            })
        });
        if self.heart_was_connected {
            let name = self
                .heart
                .as_ref()
                .and_then(|link| link.name())
                .or_else(|| self.settings.heart_rate_name.clone())
                .unwrap_or_else(|| "Heart rate".to_owned());
            self.events.push(RideEvent::HeartRateLost { name });
            self.heart_was_connected = false;
        }
        if let Some(sensor) = matched {
            self.settings.heart_rate_id = Some(sensor.id);
            self.settings.heart_rate_name = Some(sensor.name);
        } else {
            self.settings.heart_rate_id = Some(query.to_owned());
        }
        if let Some(link) = self.heart.as_mut() {
            link.connect(query);
        }
        self.note_heart_events();
    }

    /// Forget the remembered strap and disconnect it.
    ///
    /// Later launches do not reconnect. The trainer link stays up.
    pub fn forget_heart_rate(&mut self) {
        self.settings.heart_rate_id = None;
        self.settings.heart_rate_name = None;
        if let Some(link) = self.heart.as_mut() {
            link.disconnect();
        }
        self.note_heart_events();
    }

    /// Lifecycle of the strap link.
    ///
    /// [`ConnectionState::Disconnected`] when no link was installed.
    #[must_use]
    pub fn heart_rate_state(&self) -> ConnectionState {
        if let Some(link) = self.heart.as_ref() {
            return link.state();
        }
        if let Some(err) = &self.heart_error {
            return ConnectionState::Failed(err.clone());
        }
        ConnectionState::Disconnected
    }

    /// Name of the connected strap, or the remembered name when the link is down.
    #[must_use]
    pub fn heart_rate_name(&self) -> Option<String> {
        self.heart
            .as_ref()
            .and_then(|link| link.name())
            .or_else(|| self.settings.heart_rate_name.clone())
    }

    /// Advance the ride by `dt_s` seconds and return the new telemetry.
    ///
    /// A zero, negative, or non-finite `dt_s` does not move the bike. The
    /// rest of the tick still runs: a trainer that has just connected becomes
    /// the active source, a grade is sent when the link is up and
    /// [`Settings::control_trainer`] is set, and telemetry is published when
    /// the dashboard is already listening. The call does not sleep, join, or
    /// wait on the network. A dashboard that is still starting receives nothing.
    ///
    /// When a room is open, the tick polls it first and passes `dt_s` through.
    /// The room caps a long frame. That poll does not sleep. After the phase
    /// is [`RidePhase::Ended`] the room is not polled; [`Self::leave_room`]
    /// still works.
    ///
    /// Power comes from the active source. A real trainer with no fresh
    /// sample, or a link that is not [`ConnectionState::Connected`], counts
    /// as 0 W. The last wattage is not reused.
    pub fn tick(&mut self, dt_s: f64) -> Telemetry {
        self.drain_strava();
        self.reap_drops();
        self.poll_dashboard();
        self.note_heart_events();
        if self.phase == RidePhase::Ended {
            let frame = self.ride.telemetry();
            self.publish_dashboard(frame);
            self.note_dashboard_event();
            return frame;
        }
        self.poll_room(dt_s);
        self.poll_lobby();
        self.sync_room_identity();
        self.publish_lobby_summary();
        if self.phase == RidePhase::Ready {
            return self.tick_ready(dt_s);
        }
        self.poll_auto();
        self.observe_link();
        let dt = accepted_dt(dt_s);
        self.clock_s += dt;
        let observed = self.observe_power();
        let telemetry = self.step_physics(dt_s, &observed.physics);
        let power_w = observed.power_w.unwrap_or(0.0);
        if !self.room_is_client() {
            self.group
                .tick_bots(dt as f32, &self.player_input(&telemetry, power_w));
        }
        self.publish_host_bots();
        let (workout_events, erg) =
            self.group
                .tick_workout(dt as f32, power_w, observed.cadence_rpm);
        for event in &workout_events {
            if matches!(event, RideEvent::WorkoutFinished { .. }) {
                self.maybe_advance_training_plan();
            }
        }
        for event in workout_events {
            self.events.push(event);
        }
        self.apply_erg(erg);
        self.power.record(self.clock_s, dt, observed.power_w);
        if let Some(event) = self.stats.record(
            dt,
            &telemetry,
            observed.power_w,
            observed.cadence_rpm,
            observed.heart_rate_bpm,
            self.power.average_1s_full(self.clock_s),
        ) {
            self.events.push(event);
        }
        for event in self
            .play_state
            .after_step(&telemetry, dt, self.effective_arcade())
        {
            self.events.push(event);
        }
        if self.phase == RidePhase::Riding {
            self.coach.tick(
                dt,
                observed.power_w,
                observed.heart_rate_bpm,
                self.settings.ftp_w,
            );
        }
        self.maybe_race_finish(&telemetry);
        self.record_sample(&telemetry);
        self.note_link_events();
        self.refresh_pairing();
        self.send_grade(telemetry.grade_pct);
        self.send_road_feel();
        self.trace_tick(dt, &observed, telemetry.speed_mps, &telemetry);
        self.publish_dashboard(telemetry);
        self.note_dashboard_event();
        self.submit_rider(&telemetry);
        telemetry
    }

    fn tick_ready(&mut self, dt_s: f64) -> Telemetry {
        self.poll_auto();
        self.observe_link();
        let dt = accepted_dt(dt_s);
        self.clock_s += dt;
        let observed = self.observe_power();
        self.power.record(self.clock_s, dt, observed.power_w);
        self.note_link_events();
        self.refresh_pairing();
        self.send_grade(0.0);
        self.send_road_feel();
        let motion = self.ride.telemetry();
        self.trace_tick(dt, &observed, motion.speed_mps, &motion);
        let mut frame = self.ride.telemetry();
        if let Some(power) = observed.power_w {
            frame.power_w = power;
        }
        frame.cadence_rpm = observed.cadence_rpm;
        frame.heart_rate_bpm = observed.heart_rate_bpm;
        self.publish_dashboard(frame);
        self.note_dashboard_event();
        self.submit_rider(&frame);
        frame
    }

    /// Add `steps` times [`SIM_POWER_STEP_W`] watts to the simulated target.
    ///
    /// Negative `steps` ease off. The result is clamped to `0..=`[`SIM_POWER_MAX_W`].
    /// Cadence is 0 rpm at 0 W and [`SIM_PEDAL_CADENCE_RPM`] otherwise.
    /// Ignored while a real trainer is the active source, including while
    /// that trainer's link is down.
    pub fn nudge_sim_power(&mut self, steps: i32) {
        if self.using_trainer {
            return;
        }
        let delta = steps.saturating_mul(i32::from(SIM_POWER_STEP_W));
        let next = i32::from(self.sim_power_w).saturating_add(delta);
        let clamped = next.clamp(0, i32::from(SIM_POWER_MAX_W));
        self.sim_power_w = u16::try_from(clamped).unwrap_or(SIM_POWER_MAX_W);
        self.apply_sim_power();
    }

    /// Set the simulated target power, in watts, clamped to `0..=`[`SIM_POWER_MAX_W`].
    ///
    /// Cadence follows the same rule as [`Session::nudge_sim_power`]. Ignored
    /// while a real trainer is the active source, including while that
    /// trainer's link is down.
    pub fn set_sim_power(&mut self, watts: u16) {
        if self.using_trainer {
            return;
        }
        self.sim_power_w = watts.min(SIM_POWER_MAX_W);
        self.apply_sim_power();
    }

    /// Brake amount for later ride steps, as a fraction of full braking.
    ///
    /// Forwards to [`Ride::set_brake`](pp_course::Ride::set_brake).
    pub fn set_brake(&mut self, amount: f32) {
        self.ride.set_brake(amount);
    }

    /// Brake amount on the active ride.
    #[must_use]
    pub fn brake(&self) -> f32 {
        self.ride.brake()
    }

    /// True when any braking is applied on the active ride.
    #[must_use]
    pub fn is_braking(&self) -> bool {
        self.ride.brake() > 0.0
    }

    /// Simulated target power, in watts. Unchanged while a real trainer is active.
    #[must_use]
    pub fn sim_power_w(&self) -> u16 {
        self.sim_power_w
    }

    /// Current Zwift virtual gear (`1`..=`24`).
    #[must_use]
    pub fn virtual_gear(&self) -> u8 {
        self.virtual_gear
    }

    /// True when trainer control is on and the link reports Zwift `0xFC82` gear
    /// writes.
    #[must_use]
    pub fn virtual_shifting_available(&self) -> bool {
        self.settings.control_trainer
            && self
                .trainer
                .as_ref()
                .is_some_and(|trainer| trainer.supports_virtual_shifting())
    }

    /// Shift virtual gear by `delta` when [`Self::virtual_shifting_available`].
    ///
    /// Returns the new gear after clamping, or `None` when shifting is not
    /// available.
    pub fn shift_virtual_gear(&mut self, delta: i8) -> Option<u8> {
        if !self.virtual_shifting_available() {
            return None;
        }
        let next = (self.virtual_gear as i16 + i16::from(delta))
            .clamp(i16::from(MIN_VIRTUAL_GEAR), i16::from(MAX_VIRTUAL_GEAR))
            as u8;
        self.set_virtual_gear(next)
    }

    /// Set virtual gear to `gear` when [`Self::virtual_shifting_available`].
    ///
    /// Clamps to `1..=24`. Returns the gear after clamping, or `None` when
    /// shifting is not available.
    pub fn set_virtual_gear(&mut self, gear: u8) -> Option<u8> {
        if !self.virtual_shifting_available() {
            return None;
        }
        let next = gear.clamp(MIN_VIRTUAL_GEAR, MAX_VIRTUAL_GEAR);
        self.virtual_gear = next;
        if let Some(trainer) = self.trainer.as_mut() {
            let _ = trainer.send(TrainerCommand::SetVirtualGear { gear: next });
        }
        Some(next)
    }

    /// Start scanning, creating the Bluetooth trainer if it does not exist yet.
    ///
    /// A second call while the trainer object is alive does nothing. If the
    /// factory cannot start Bluetooth, the failure is stored on
    /// [`SessionStatus::line`] and the simulated rider stays active.
    pub fn start_scan(&mut self) {
        if self.trainer.is_some() {
            return;
        }
        self.connect_error = None;
        match self.factory.spawn_configured(
            self.trainer_mode(),
            Some(self.settings.rider_mass_kg),
            Some(self.settings.bike_mass_kg),
        ) {
            Ok(trainer) => {
                self.trainer = Some(trainer);
                self.spawn_error = None;
            }
            Err(err) => {
                self.spawn_error = Some(err);
            }
        }
    }

    /// Trainers seen by the active scan. Empty when no scan is running.
    #[must_use]
    pub fn discovered(&self) -> Vec<DiscoveredTrainer> {
        self.trainer
            .as_ref()
            .map(|trainer| trainer.discovered())
            .unwrap_or_default()
    }

    /// Queue a connection to `id_or_name` and scan first if needed.
    ///
    /// The trainer becomes the active source on a later [`Session::tick`]
    /// once its state is [`ConnectionState::Connected`]. `last_trainer_id`
    /// is updated at that moment, not when this method returns. An empty id
    /// or a Bluetooth failure is reported on [`SessionStatus`] and does not
    /// panic.
    pub fn connect(&mut self, id_or_name: &str) {
        let id = id_or_name.trim();
        if id.is_empty() {
            self.connect_error = Some("trainer id is empty".to_owned());
            return;
        }
        self.auto_id = None;
        self.start_scan();
        if self.trainer.is_none() {
            return;
        }
        self.requested_id = Some(id.to_owned());
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        match trainer.connect(id) {
            Ok(()) => {
                self.cast_grades.clear();
                self.connect_error = None;
                self.want_trainer = true;
                self.observe_link();
            }
            Err(err) => {
                self.connect_error = Some(err.to_string());
            }
        }
    }

    /// Leave the real trainer and return to the simulated rider.
    ///
    /// The trainer object is dropped on a `pp-session-drop` thread. Dropping
    /// a [`BleTrainer`](pp_trainer::BleTrainer) waits for its radio thread,
    /// which can take about three seconds; doing that here would stall the
    /// frame. The helper exits when the drop finishes. [`Session`]'s
    /// destructor joins any helper that is still running, so the thread is
    /// not detached. `last_trainer_id` is left as it is.
    pub fn disconnect(&mut self) {
        self.cast_grades.clear();
        self.want_trainer = false;
        self.using_trainer = false;
        self.saw_connected = false;
        self.requested_id = None;
        self.auto_id = None;
        self.connect_error = None;
        self.switching_mode = false;
        self.link_lost = false;
        self.stored_phase = LinkPhase::Idle;
        self.control_notified = false;
        if let Some(trainer) = self.trainer.take() {
            self.defer_drop(trainer);
        }
    }

    /// Scan and connect to [`Settings::last_trainer_id`] when that trainer appears.
    ///
    /// Does nothing when the id is missing or blank. The connect is queued
    /// from this call when the trainer is already in [`Session::discovered`],
    /// and otherwise from a later [`Session::tick`]. Matching is the same
    /// rule the Bluetooth trainer uses: the address, or a case-insensitive
    /// name fragment.
    pub fn auto_connect(&mut self) {
        let Some(id) = self
            .settings
            .last_trainer_id
            .clone()
            .filter(|id| !id.trim().is_empty())
        else {
            return;
        };
        self.auto_id = Some(id);
        self.start_scan();
        self.poll_auto();
    }

    /// HUD snapshot. Does not change the ride.
    #[must_use]
    pub fn status(&self) -> SessionStatus {
        self.poll_dashboard();
        let (dashboard_urls, dashboard_error, dashboard) = {
            let dash = lock_dash(&self.dash);
            let dashboard_urls = dash
                .server
                .as_ref()
                .map(|server| server.urls())
                .unwrap_or_default();
            (dashboard_urls, dash.error.clone(), dash.phase)
        };
        SessionStatus {
            source: self.active_source(),
            line: self.status_line(),
            dashboard_urls,
            dashboard_error,
            dashboard,
        }
    }

    /// Latest Google Cast discovery and playback state for menus and the HUD.
    ///
    /// Does not open mDNS until [`Self::start_tv_cast_scan`]. While idle or
    /// scanning, [`pp_cast::CastSnapshot::quality`] follows
    /// [`Settings::cast_quality`].
    #[must_use]
    pub fn tv_cast_status(&self) -> CastSnapshot {
        let quality = pp_cast::CastQuality::parse(&self.settings.cast_quality);
        let mut snap = self
            .tv_cast
            .as_ref()
            .map(TvCastManager::snapshot)
            .unwrap_or_else(|| CastSnapshot {
                quality,
                ..CastSnapshot::default()
            });
        if matches!(
            snap.phase,
            pp_cast::CastPhase::Idle | pp_cast::CastPhase::Scanning
        ) {
            snap.quality = quality;
        }
        snap
    }

    /// Begin browsing for Cast targets on a background thread.
    pub fn start_tv_cast_scan(&mut self) {
        if self.tv_cast.is_none() {
            self.tv_cast = Some(TvCastManager::new());
        }
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.start_scan();
        }
    }

    /// Stop Cast discovery without blocking the frame loop.
    pub fn stop_tv_cast_scan(&mut self) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.stop_scan();
        }
    }

    /// Start casting to `device_id` with stereo audio at the game's mix rate.
    pub fn start_tv_cast(&mut self, device_id: &str, mix_rate_hz: u32) {
        if self.tv_cast.is_none() {
            self.tv_cast = Some(TvCastManager::new());
        }
        let Some(cast) = self.tv_cast.as_ref() else {
            return;
        };
        let Some(device) = cast.device_by_id(device_id) else {
            return;
        };

        self.poll_dashboard();
        let from_dashboard = {
            let dash = lock_dash(&self.dash);
            if dash.phase == DashboardRun::Running {
                dash.server.as_ref().and_then(|server| {
                    let url = server.cast_stream_url_for_peer(&device.host, device.port)?;
                    let hls = server.hls_slot()?;
                    Some((hls, url))
                })
            } else {
                None
            }
        };

        let quality = pp_cast::CastQuality::parse(&self.settings.cast_quality);
        self.cast_grades.clear();
        cast.start_cast(
            device_id,
            quality,
            mix_rate_hz,
            from_dashboard,
            self.dashboard_host,
        );
    }

    /// Stop the active Cast session and tear down any cast-only HTTP server.
    pub fn stop_tv_cast(&mut self) {
        self.cast_grades.clear();
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.stop_cast();
        }
    }

    /// Hand one viewport frame to the active Cast encoder. Non-blocking.
    pub fn push_tv_cast_frame(&self, frame: CastVideoFrame) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.push_frame(frame);
        }
    }

    /// Hand stereo Master bus samples to the same stream as the viewport.
    pub fn push_tv_cast_audio(&self, frames: &[[f32; 2]]) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.push_audio(frames);
        }
    }

    /// Replace settings.
    ///
    /// Trainer difficulty applies on the next [`Session::tick`]. Rider mass,
    /// bike mass, and FTP apply immediately, including mid-ride: speed,
    /// distance, and elapsed time stay put. [`Session::rider`] matches
    /// [`Session::settings`] after this returns. Changing
    /// [`Settings::control_trainer`] while a trainer is open respawns it in
    /// the new mode and, if a link was requested, reconnects. The status line
    /// says so. The dashboard is started, stopped, or rebound on a background
    /// thread when the enabled flag or the effective port changes. This call
    /// does not wait for that thread.
    pub fn apply_settings(&mut self, new: Settings) {
        let new = new.normalized();
        let old_endpoint = self.dashboard_endpoint();
        let rider_changed = new.rider_profile() != self.settings.rider_profile();
        let control_changed = new.control_trainer != self.settings.control_trainer;
        if control_changed || new.cast_delay_s != self.settings.cast_delay_s {
            self.cast_grades.clear();
        }
        let reversed_changed = new.course_reversed != self.settings.course_reversed;
        let previous_reversed = self.settings.course_reversed;
        let requested = new.course.clone();
        let choice = self.choice.clone();
        self.settings = new;
        self.settings.course = choice.clone();
        if requested != choice {
            if let Err(detail) = self.set_course(requested) {
                self.settings.course_reversed = previous_reversed;
                self.events.push(RideEvent::CourseUnavailable { detail });
                if rider_changed {
                    self.ride.set_rider(self.settings.rider_profile());
                }
            }
        } else if reversed_changed {
            if let Err(detail) = self.reload_course_direction() {
                self.settings.course_reversed = previous_reversed;
                self.events.push(RideEvent::CourseUnavailable { detail });
                if rider_changed {
                    self.ride.set_rider(self.settings.rider_profile());
                }
            }
        } else if rider_changed {
            self.ride.set_rider(self.settings.rider_profile());
        }
        if control_changed {
            self.reopen_trainer_for_mode();
        }
        if self.dashboard_endpoint() != old_endpoint {
            self.restart_dashboard();
        }
    }

    /// Settings currently stored, already normalized.
    #[must_use]
    pub fn settings(&self) -> &Settings {
        &self.settings
    }

    /// Latest telemetry, without advancing the ride.
    #[must_use]
    pub fn telemetry(&self) -> Telemetry {
        self.ride.telemetry()
    }

    /// Parsed course geometry when the ride was built from [`Ride::new`].
    #[must_use]
    pub fn course(&self) -> Option<&Course> {
        self.ride.course()
    }

    /// Centerline for the active ride, including endless roads.
    #[must_use]
    pub fn path(&self) -> &dyn PathSample {
        self.ride.path()
    }

    /// Endless route geometry when the menu choice is [`CourseChoice::Endless`].
    #[must_use]
    pub fn endless_route(&self) -> Option<std::sync::Arc<pp_routegen::EndlessRoute>> {
        self.endless_route.clone()
    }

    /// Title, riding, or summary.
    ///
    /// A new session is [`RidePhase::Riding`]. [`Self::hold_at_start`] waits
    /// at the title. [`Self::ride_ended`] is true only in [`RidePhase::Ended`].
    #[must_use]
    pub fn phase(&self) -> RidePhase {
        self.phase
    }

    /// Zero the ride and wait at the title.
    ///
    /// Distance, the ride clock, laps, and the summary go back to zero.
    /// The phase becomes [`RidePhase::Ready`]. The trainer connection and
    /// the simulated power target stay. The next ticks keep trainer I/O,
    /// scanning, pairing, the live readout, and the companion dashboard running,
    /// and they send grade 0 instead of the road grade.
    pub fn hold_at_start(&mut self) {
        self.phase = RidePhase::Ready;
        self.ride_ended = false;
        self.stats.clear();
        self.power.clear();
        self.coach.reset_ride(self.settings.ftp_w);
        self.rebuild_ride();
        self.recorder = None;
    }

    /// Leave [`RidePhase::Ready`] and start the ride clock from zero.
    ///
    /// Does nothing when the phase is [`RidePhase::Riding`] or
    /// [`RidePhase::Ended`].
    pub fn begin_ride(&mut self) {
        if self.phase != RidePhase::Ready {
            return;
        }
        self.phase = RidePhase::Riding;
        self.ride_ended = false;
        self.start_recording();
    }

    /// Open a gathering room and wait on the start line.
    ///
    /// The name is [`Settings::display_name`] when that is not blank, and
    /// `Rider` when it is. The preset and kit come from settings. A simulated
    /// rider is not marked as a real trainer. A JSON route sends the loaded
    /// course JSON and its fingerprint. A generated course sends the offer,
    /// the generated JSON, and the fingerprint.
    ///
    /// Rules are a group ride with no lap limit, [`Settings::bots_count`] bots,
    /// fish and powerups from [`Settings::arcade`], and the stored time of day
    /// and weather, including `auto`.
    ///
    /// An open room is left first. [`Self::hold_at_start`] then holds the bike.
    /// Does nothing when the phase is [`RidePhase::Ended`], and drops `io`.
    pub fn host_room(&mut self, io: Box<dyn pp_net::HostIo>) {
        if self.phase == RidePhase::Ended {
            return;
        }
        self.open_host_room(io);
    }

    fn open_host_room(&mut self, io: Box<dyn pp_net::HostIo>) {
        self.leave_room_internal(false);
        self.prepare_for_room();
        let seat = crate::room::Seat::host(
            self.room_rules(),
            self.course_payload(),
            self.local_identity(),
            io,
        );
        self.room = Some(seat);
        self.last_room_identity = Some(self.local_identity());
    }

    /// Join a room and wait on the start line.
    ///
    /// The hello uses the same identity as [`Self::host_room`]. `previous_rider_id`
    /// asks for an id this rider already had, after a drop or a hand-over.
    /// Does nothing when the phase is [`RidePhase::Ended`], and drops `io`.
    pub fn join_room(&mut self, io: Box<dyn pp_net::ClientIo>, previous_rider_id: Option<u8>) {
        self.join_room_inner(io, previous_rider_id, true);
    }

    /// Ask the host room to start. The release is ten seconds ahead on the host clock.
    ///
    /// A client ignores this. [`Self::tick`] calls [`Self::begin_ride`] when the
    /// room's ride state becomes riding, which is how the countdown lets go.
    pub fn start_together(&mut self) {
        if let Some(seat) = self.room.as_mut() {
            seat.start();
        }
    }

    /// Leave the room. The ride, the trainer, the FIT recorder, and the course stay.
    ///
    /// A client sends bye. The host closes the room. The bike is not reset.
    pub fn leave_room(&mut self) {
        self.leave_room_internal(true);
    }

    fn leave_room_internal(&mut self, restore_guest: bool) {
        if let Some(seat) = self.room.take() {
            seat.disconnect();
        }
        self.last_room_identity = None;
        self.room_sky = None;
        self.room_course_fp = None;
        self.room_race_finished = false;
        self.room_finish_announced.clear();
        if restore_guest {
            self.restore_guest_prefs();
        }
    }

    /// Copy this host room for another client and drop it here.
    ///
    /// `None` when this session is not the host. The old host is leaving.
    #[must_use]
    pub fn handover_room(&mut self) -> Option<pp_net::Handover> {
        let seat = self.room.take()?;
        match seat.into_handover() {
            Ok(handover) => Some(handover),
            Err(seat) => {
                self.room = Some(seat);
                None
            }
        }
    }

    /// Continue `handover` as the host, keeping this client's rider id.
    ///
    /// Does nothing unless this session is a client that already has a rider
    /// id. The client room is then replaced by the new host room.
    pub fn become_host(&mut self, handover: pp_net::Handover, io: Box<dyn pp_net::HostIo>) {
        let Some(seat) = self.room.take() else {
            return;
        };
        match seat.into_host(handover, io) {
            Ok(host) => self.room = Some(host),
            Err(seat) => self.room = Some(seat),
        }
    }

    /// Smoothed remote riders. Empty when this session has no room.
    #[must_use]
    pub fn room_peers(&self) -> Vec<pp_net::RemoteView> {
        self.room
            .as_ref()
            .map(crate::room::Seat::remotes)
            .unwrap_or_default()
    }

    /// Rider id in the room, once this session has one.
    ///
    /// The host has an id when the room opens. A client has one after the
    /// welcome. Pass it as `previous_rider_id` to [`Self::join_room`] after a
    /// hand-over.
    #[must_use]
    pub fn room_rider_id(&self) -> Option<u8> {
        self.room.as_ref().and_then(crate::room::Seat::rider_id)
    }

    /// Install a lobby backend, or clear it.
    ///
    /// The tick polls it without blocking, the same way it polls a heart-rate
    /// factory.
    pub fn set_lobby(&mut self, lobby: Option<Box<dyn pp_net::Lobby>>) {
        if lobby.is_none() {
            self.together_leave();
        }
        self.lobby = lobby;
    }

    /// Create a gathering room through the lobby.
    pub fn together_host(&mut self, visibility: pp_net::Visibility) {
        self.lobby_visibility = visibility;
        self.lobby_engaged = true;
        self.lobby_role = Some(LobbyRole::Host);
        let rules = self.room_rules();
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.host(&rules, visibility);
    }

    /// Join a ride through the lobby.
    pub fn together_join(&mut self, target: pp_net::JoinTarget) {
        self.join_target = Some(target.clone());
        self.reconnect_rider_id = self.room_rider_id();
        self.lobby_engaged = true;
        self.lobby_role = Some(LobbyRole::Join);
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.join(target);
    }

    /// Leave the lobby and close any open room.
    pub fn together_leave(&mut self) {
        self.leave_room_internal(false);
        self.join_target = None;
        self.reconnect_deadline_s = None;
        self.solo_after_reconnect = false;
        self.ride_listings.clear();
        self.fake_riders = None;
        self.lobby_role = None;
        if self.lobby_engaged {
            if let Some(lobby) = self.lobby.as_mut() {
                lobby.leave();
            }
            self.lobby_engaged = false;
            self.drain_lobby_events();
        }
    }

    /// Ask the lobby for a fresh public ride list.
    pub fn together_refresh_list(&mut self) {
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.list(&pp_net::RideFilter {
            proto: pp_net::PROTOCOL_VERSION,
            min_free_slots: 1,
        });
    }

    /// Invite one friend into the current lobby.
    pub fn together_invite(&mut self, friend: pp_net::PeerId) {
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.invite(friend);
    }

    /// Change who may join while this session hosts through the lobby.
    pub fn together_set_visibility(&mut self, visibility: pp_net::Visibility) {
        self.lobby_visibility = visibility;
    }

    /// Change shared mode and laps while gathering.
    ///
    /// Host only. Guests get an error string.
    pub fn together_set_rules(&mut self, rules: pp_net::Rules) -> Result<(), String> {
        let Some(seat) = self.room.as_mut() else {
            return Err("No room is open.".to_owned());
        };
        if !seat.is_host() {
            return Err("Only the host can change the rules.".to_owned());
        }
        if !seat.merge_rules(rules.clone()) {
            return Err("Only the host can change the rules.".to_owned());
        }
        let applied = seat.room_rules();
        self.apply_room_rules(&applied);
        Ok(())
    }

    /// Remove one rider from the host room.
    pub fn together_kick(&mut self, rider_id: u8) -> Result<(), String> {
        let Some(seat) = self.room.as_mut() else {
            return Err("No room is open.".to_owned());
        };
        if !seat.is_host() {
            return Err("Only the host can remove a rider.".to_owned());
        }
        seat.remove_rider(rider_id);
        Ok(())
    }

    /// Ride-together read model for menus and HUD.
    #[must_use]
    pub fn together(&self) -> crate::room::TogetherStatus {
        let caps = self
            .lobby
            .as_ref()
            .map(|lobby| lobby.caps())
            .unwrap_or(pp_net::LobbyCaps {
                steam: false,
                direct: false,
            });
        let friends = self
            .lobby
            .as_ref()
            .map(|lobby| lobby.friends())
            .unwrap_or_default();
        let room_open = self.room.is_some();
        let hosting = self.room.as_ref().is_some_and(crate::room::Seat::is_host);
        let ride_state = self
            .room
            .as_ref()
            .map(crate::room::Seat::ride_state)
            .unwrap_or(pp_net::RideState::Gathering);
        let rules = self
            .room
            .as_ref()
            .map(crate::room::Seat::room_rules)
            .unwrap_or_else(|| self.room_rules());
        let course_label = self
            .room
            .as_ref()
            .map(crate::room::Seat::course_label)
            .unwrap_or_else(|| self.active_course_label_with_direction());
        let local_id = self.room_rider_id();
        let host_id = self
            .room
            .as_ref()
            .and_then(|seat| seat.rider_id().filter(|_| hosting))
            .or_else(|| {
                self.room.as_ref().and_then(|seat| {
                    seat.roster()
                        .iter()
                        .find(|row| row.peer_id == pp_net::HOST_PEER_ID)
                        .map(|row| row.rider_id)
                })
            });
        let riders = self
            .room
            .as_ref()
            .map(|seat| {
                seat.roster()
                    .iter()
                    .map(|row| crate::room::TogetherRider {
                        rider_id: row.rider_id,
                        name: row.name.clone(),
                        preset: row.preset.clone(),
                        kit: row.kit.clone(),
                        real_trainer: row.real_trainer,
                        local: local_id == Some(row.rider_id),
                        host: host_id == Some(row.rider_id),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let results = self
            .room
            .as_ref()
            .map(|seat| {
                seat.results()
                    .rows
                    .iter()
                    .map(|row| crate::room::TogetherResult {
                        rider_id: row.rider_id,
                        name: row.name.clone(),
                        elapsed_ms: row.elapsed_ms,
                        avg_power_w: row.avg_power_w,
                        local: local_id == Some(row.rider_id),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let start_in_s = self.room.as_ref().and_then(|seat| {
            let start_ms = seat.start_at_ms()?;
            let now_ms = seat.clock_ms();
            let delta_ms = start_ms.wrapping_sub(now_ms);
            Some(f64::from(delta_ms) / 1000.0)
        });
        crate::room::TogetherStatus {
            caps,
            lobby_ready: self.lobby.is_some(),
            room_open,
            hosting,
            ride_state,
            visibility: self.lobby_visibility,
            rules,
            course_label,
            riders,
            ride_list: self.ride_listings.clone(),
            friends,
            results,
            local_rider_id: local_id,
            start_in_s,
        }
    }

    /// Host on the memory pipe and add scripted in-process guests.
    pub fn host_fake_riders(&mut self, count: u8) {
        if self.lobby_engaged {
            self.together_leave();
        } else {
            self.leave_room_internal(false);
            self.fake_riders = None;
            self.join_target = None;
            self.reconnect_deadline_s = None;
            self.solo_after_reconnect = false;
            self.ride_listings.clear();
            self.lobby_role = None;
        }
        let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
        let hello = self.hello(None);
        self.open_host_room(net.host_io());
        let fake = crate::room::FakeRiders::spawn(count, &net, &hello);
        self.fake_riders = Some((net, fake));
    }

    /// Time of day for atmosphere while riding in a room.
    #[must_use]
    pub fn effective_time_of_day(&self) -> &str {
        self.room_sky
            .as_ref()
            .map(|(time, _)| time.as_str())
            .unwrap_or(self.settings.time_of_day.as_str())
    }

    /// Weather for atmosphere while riding in a room.
    #[must_use]
    pub fn effective_weather(&self) -> &str {
        self.room_sky
            .as_ref()
            .map(|(_, weather)| weather.as_str())
            .unwrap_or(self.settings.weather.as_str())
    }

    /// Fish for arcade while riding in a room.
    #[must_use]
    pub fn effective_fish(&self) -> bool {
        self.room
            .as_ref()
            .map(|seat| seat.room_rules().fish)
            .unwrap_or(self.settings.arcade)
    }

    /// Powerups for arcade while riding in a room.
    #[must_use]
    pub fn effective_powerups(&self) -> bool {
        self.room
            .as_ref()
            .map(|seat| seat.room_rules().powerups)
            .unwrap_or(self.settings.arcade)
    }

    /// Fish or powerups for play and physics while in a room.
    #[must_use]
    pub fn effective_arcade(&self) -> bool {
        self.effective_fish() || self.effective_powerups()
    }

    /// Course currently loaded.
    #[must_use]
    pub fn course_choice(&self) -> &CourseChoice {
        &self.choice
    }

    /// The proof-of-concept course list.
    ///
    /// Computed once per process and cached on this session. The first call
    /// waits if the background build started in [`Self::new`] is still running.
    /// Headless rows come from the default catalog. Scanned extras with
    /// `catalog.builtin` insert by `catalog.order`; other scanned routes append.
    #[must_use]
    pub fn course_catalog(&mut self) -> &[CourseOption] {
        if self.catalog.is_none() {
            let mut catalog = course_sel::shared_catalog();
            let mut builtins = Vec::new();
            let mut extras = Vec::new();
            for entry in &self.custom_routes {
                if pp_course::catalog_builtin_for(&entry.id, entry.course.meta()) {
                    builtins.push(entry);
                } else {
                    extras.push(entry);
                }
            }
            builtins.sort_by(|left, right| {
                let left_order = pp_course::catalog_order_for(&left.id, left.course.meta());
                let right_order = pp_course::catalog_order_for(&right.id, right.course.meta());
                left_order
                    .cmp(&right_order)
                    .then_with(|| left.id.cmp(&right.id))
            });
            for entry in builtins {
                let option = course_sel::option_from_course(
                    CourseChoice::json_route(entry.id.clone()),
                    &entry.course,
                    false,
                );
                match pp_course::catalog_order_for(&entry.id, entry.course.meta()) {
                    Some(order) if order >= 0 => {
                        let index = (order as usize).min(catalog.len());
                        catalog.insert(index, option);
                    }
                    _ => catalog.push(option),
                }
            }
            for entry in extras {
                catalog.push(course_sel::option_from_course(
                    CourseChoice::json_route(entry.id.clone()),
                    &entry.course,
                    false,
                ));
            }
            self.catalog = Some(catalog);
        }
        self.catalog.as_deref().unwrap_or(&[])
    }

    /// Register JSON routes from Godot (`res://routes/` and `user://routes/`).
    ///
    /// Ids already placed by the default catalog are ignored, including the
    /// shipped loops already on that catalog. Duplicate ids keep the first
    /// entry. The course catalog is rebuilt. When the saved course is a custom
    /// route that was not loaded yet, it is activated here.
    pub fn register_routes(&mut self, routes: Vec<RouteEntry>) {
        let default_ids = course_sel::default_catalog_route_ids();
        let mut seen = std::collections::HashSet::new();
        self.custom_routes.clear();
        for route in routes {
            if !pp_course::is_route_id(&route.id) {
                continue;
            }
            if default_ids.contains(&route.id) {
                continue;
            }
            if !seen.insert(route.id.clone()) {
                continue;
            }
            self.custom_routes.push(route);
        }
        self.custom_routes
            .sort_by(|left, right| left.id.cmp(&right.id));
        self.catalog = None;
        if let Some(id) = self.settings.course.route_id()
            && self.custom_routes.iter().any(|entry| entry.id == id)
        {
            let _ = self.set_course(self.settings.course.clone());
        }
    }

    /// Theme file stem for the loaded course.
    #[must_use]
    pub fn active_theme_name(&self) -> &str {
        &self.ride.meta().theme
    }

    /// Ride-music mood id for the loaded course.
    #[must_use]
    pub fn active_mood_name(&self) -> &str {
        &self.ride.meta().mood
    }

    /// True when the loaded course rides without pacing bots.
    #[must_use]
    pub fn active_is_solitary(&self) -> bool {
        !self.ride.meta().bots
    }

    /// Display name of the loaded course.
    #[must_use]
    pub fn active_course_label(&self) -> String {
        self.ride.name().to_owned()
    }

    /// Display name with ` (Reverse)` when the course is ridden backward.
    #[must_use]
    pub fn active_course_label_with_direction(&self) -> String {
        let name = self.active_course_label();
        if self.settings.course_reversed {
            format!("{name} (Reverse)")
        } else {
            name
        }
    }

    /// Ids of custom routes currently registered on this session.
    #[must_use]
    pub fn custom_route_ids(&self) -> Vec<&str> {
        self.custom_routes
            .iter()
            .map(|entry| entry.id.as_str())
            .collect()
    }

    /// Replace one generated catalog row with the next seed.
    ///
    /// Index 0 is Penguin Pass and returns `None`. An index past the end
    /// returns `None`. The ride stays on [`Self::course_choice`] until
    /// [`Self::set_course`].
    pub fn reroll(&mut self, index: usize) -> Option<&CourseOption> {
        if self.catalog.is_none() {
            self.catalog = Some(course_sel::shared_catalog());
        }
        let generator_card = self.catalog.as_ref()?.get(index)?.generator_card;
        let bumped = match self.catalog.as_ref()?.get(index)?.choice.clone() {
            CourseChoice::Generated {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => CourseChoice::Generated {
                terrain,
                distance_km,
                seed: seed.wrapping_add(1),
                theme,
                geometry,
            },
            CourseChoice::Trail {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => CourseChoice::Trail {
                terrain,
                distance_km,
                seed: seed.wrapping_add(1),
                theme,
                geometry,
            },
            CourseChoice::Endless { seed } => CourseChoice::Endless {
                seed: seed.wrapping_add(1),
            },
            _ => return None,
        };
        let choice = bumped;
        let option =
            course_sel::course_option(&choice, &self.custom_routes, generator_card).ok()?;
        self.catalog.as_mut()?[index] = option;
        self.catalog.as_ref()?.get(index)
    }

    /// Index of the generator-card row in [`Self::course_catalog`].
    #[must_use]
    pub fn generator_catalog_index(&self) -> Option<usize> {
        self.catalog
            .as_ref()?
            .iter()
            .position(|row| row.generator_card)
    }

    /// Replace the generator-card preview after a picker edit.
    pub fn refresh_generator_catalog(&mut self, choice: CourseChoice) -> Option<&CourseOption> {
        if self.catalog.is_none() {
            self.catalog = Some(course_sel::shared_catalog());
        }
        let index = self.generator_catalog_index()?;
        let option = course_sel::refresh_generator_option(choice, &self.custom_routes).ok()?;
        self.catalog.as_mut()?[index] = option;
        self.catalog.as_ref()?.get(index)
    }

    /// Build `choice`, swap it in, and reset the ride to zero.
    ///
    /// The phase, the trainer connection, and the other settings stay.
    /// [`Settings::course_reversed`] is honored, so a reversed session stays
    /// reversed. Course facts, the road ahead, the summary, and the lap
    /// length follow the new course. The companion dashboard is told, and
    /// [`RideEvent::CourseSelected`] is queued. The event name ends with
    /// ` (Reverse)` when the course is ridden backward. On failure the old
    /// course stays and the string is a plain sentence.
    ///
    /// # Errors
    ///
    /// Returns a sentence when the route cannot be generated. Penguin Pass
    /// does not fail.
    pub fn set_course(&mut self, choice: CourseChoice) -> Result<(), String> {
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        let road = course_sel::prepare_road(&choice, reversed, &self.custom_routes)?;
        self.install_prepared_road(choice, reversed, road)
    }

    /// Custom [`RouteEntry`] when `choice` is [`CourseChoice::Custom`].
    #[must_use]
    pub fn custom_route_for(&self, choice: &CourseChoice) -> Vec<RouteEntry> {
        match choice {
            CourseChoice::Custom { id } => self
                .custom_routes
                .iter()
                .filter(|entry| entry.id == *id)
                .cloned()
                .collect(),
            _ => Vec::new(),
        }
    }

    /// Install geometry from [`course_sel::prepare_road`] without regenerating the route.
    ///
    /// # Errors
    ///
    /// Same multiplayer and endless rules as [`Self::set_course`].
    pub fn install_prepared_road(
        &mut self,
        choice: CourseChoice,
        reversed: bool,
        road: course_sel::PreparedRoad,
    ) -> Result<(), String> {
        if matches!(choice, CourseChoice::Endless { .. }) && self.room.is_some() {
            return Err("Endless Road is not available in multiplayer yet.".to_owned());
        }
        let applied_reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            reversed
        };
        if let Some(seat) = self.room.as_ref() {
            if seat.ride_state() == pp_net::RideState::Gathering && seat.is_host() {
                let direction_changed = self.settings.course_reversed != applied_reversed;
                self.settings.course_reversed = applied_reversed;
                self.commit_road(road.0, choice.clone());
                if direction_changed && let Some(path) = self.settings_path.clone() {
                    let _ = self.save_settings(&path);
                }
                let payload = self.course_payload();
                if let Some(seat) = self.room.as_mut() {
                    let _ = seat.set_course(payload);
                }
                return Ok(());
            }
            if self.room.is_some() {
                return Err("Only the host can change the course while gathering.".to_owned());
            }
        }
        let direction_changed = self.settings.course_reversed != applied_reversed;
        self.settings.course_reversed = applied_reversed;
        self.commit_road(road.0, choice);
        if direction_changed && let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
        Ok(())
    }

    /// Whether the loaded course is ridden backward.
    #[must_use]
    pub fn course_reversed(&self) -> bool {
        self.settings.course_reversed
    }

    /// Ride the current course forward or backward.
    ///
    /// `Ok(())` and no event when `reversed` already matches. Otherwise the
    /// course is rebuilt from [`Self::course_choice`], the ride returns to
    /// the start line, segment records use a `:rev` key when `reversed` is
    /// true, the dashboard course profile is refreshed, and settings are saved when
    /// a settings path is known. [`RideEvent::CourseSelected`] carries
    /// [`Self::active_course_label_with_direction`], so the toast ends with
    /// ` (Reverse)` when `reversed` is true.
    ///
    /// # Errors
    ///
    /// Returns a sentence when the route cannot be generated. The previous
    /// direction stays loaded.
    pub fn set_course_reversed(&mut self, reversed: bool) -> Result<(), String> {
        if matches!(self.choice, CourseChoice::Endless { .. }) {
            return Ok(());
        }
        if self.settings.course_reversed == reversed {
            return Ok(());
        }
        let choice = self.choice.clone();
        let road = course_sel::prepare_road(&choice, reversed, &self.custom_routes)?;
        self.install_prepared_road(choice, reversed, road)?;
        Ok(())
    }

    fn reload_course_direction(&mut self) -> Result<(), String> {
        let choice = self.choice.clone();
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        let road = course_sel::build_road(&choice, reversed, &self.custom_routes)?;
        self.commit_road(road, choice);
        Ok(())
    }

    fn commit_course(&mut self, course: Course, choice: CourseChoice) {
        self.swap_road(BuiltRoad::Course(Box::new(course)), Some(choice));
    }

    fn commit_road(&mut self, road: BuiltRoad, choice: CourseChoice) {
        self.swap_road(road, Some(choice));
    }

    fn install_guest_course(&mut self, course: Course) {
        self.swap_road(BuiltRoad::Course(Box::new(course)), None);
    }

    fn swap_road(&mut self, road: BuiltRoad, choice: Option<CourseChoice>) {
        self.cast_grades.clear();
        let riding = self.phase == RidePhase::Riding;
        if riding {
            self.finish_play();
            self.save_ride();
        }
        let (steepest_up_pct, steepest_down_pct) = grade_extremes_road(&road);
        self.endless_route = endless_route_from_road(&road);
        self.ride = ride_from_built(road, self.settings.rider_profile());
        self.steepest_up_pct = steepest_up_pct;
        self.steepest_down_pct = steepest_down_pct;
        self.stats.clear();
        self.power.clear();
        if let Some(choice) = choice {
            self.choice = choice.clone();
            self.settings.course = choice;
            if matches!(self.settings.course, CourseChoice::Endless { .. }) {
                self.settings.course_reversed = false;
            }
            let name = self.active_course_label_with_direction();
            self.events.push(RideEvent::CourseSelected { name });
        }
        self.push_dashboard_course();
        if riding {
            self.start_recording();
        } else {
            self.open_play();
        }
    }

    /// Rider profile the physics are using right now.
    ///
    /// [`Session::apply_settings`] updates this immediately. [`Session::restart`]
    /// builds a new ride from the same profile and returns the bike to the
    /// start line.
    #[must_use]
    pub fn rider(&self) -> pp_core::RiderProfile {
        *self.ride.rider()
    }

    /// Put the bike back on the start line and apply the current rider profile.
    ///
    /// Elapsed time, distance, speed, and lap return to zero. Ride statistics
    /// and the toast queue are cleared. The simulated power target and the
    /// trainer connection are left as they are. A ride ended with
    /// [`Session::end_ride`] runs again.
    pub fn restart(&mut self) {
        self.leave_room();
        self.finish_play();
        self.phase = RidePhase::Riding;
        self.ride_ended = false;
        self.stats.clear();
        self.power.clear();
        self.events.clear();
        self.clock_s = 0.0;
        self.rebuild_ride();
        self.save_ride();
        self.start_recording();
    }

    /// HUD numbers for this moment, separate from the physics sample.
    ///
    /// A real trainer whose link is down or whose sample is stale reports
    /// `None` for power and cadence. The physics still uses 0 W. Coasting on
    /// the simulated rider, or on a connected trainer that reports 0 W, is
    /// `Some(0.0)`.
    #[must_use]
    pub fn readout(&self) -> LiveReadout {
        let observed = self.observe_power();
        LiveReadout {
            power_w: observed.power_w,
            cadence_rpm: observed.cadence_rpm,
            heart_rate_bpm: observed.heart_rate_bpm,
            power_3s_w: self.power.average_3s(self.clock_s),
        }
    }

    /// Link facts for the trainer chip and the pairing headline.
    #[must_use]
    pub fn connection(&self) -> ConnectionStatus {
        let phase = self.link_phase();
        let detail = self.failure_detail();
        let failed = matches!(phase, LinkPhase::Failed);
        let bluetooth_available = self.bluetooth_available();
        ConnectionStatus {
            source: self.active_source(),
            trainer_name: self.trainer_name(),
            phase,
            resistance: self.resistance_mode(),
            bluetooth_available,
            failure_reason: failed
                .then(|| connection::plain_failure(detail.as_deref().unwrap_or(""))),
            failure_detail: detail,
        }
    }

    /// Trainers for the pairing list, strongest first.
    ///
    /// A trainer that disappears for one advertisement stays until
    /// [`PAIRING_HOLD_S`] has passed. Ties break by name, then id. The
    /// remembered trainer is flagged.
    #[must_use]
    pub fn pairing(&mut self) -> Vec<PairingEntry> {
        self.refresh_pairing();
        let mut entries: Vec<PairingEntry> = self
            .seen
            .iter()
            .map(|seen| PairingEntry {
                id: seen.id.clone(),
                name: seen.name.clone(),
                rssi_dbm: seen.rssi_dbm,
                bars: crate::signal::signal_bars(seen.rssi_dbm),
                remembered: self.trainer_is_remembered(&seen.id, &seen.name),
                ftms: seen.ftms,
                cycling_power: seen.cycling_power,
                fec: seen.fec,
            })
            .collect();
        entries.sort_by(|left, right| {
            right
                .bars
                .cmp(&left.bars)
                .then_with(|| rssi_rank(right.rssi_dbm).cmp(&rssi_rank(left.rssi_dbm)))
                .then_with(|| left.name.cmp(&right.name))
                .then_with(|| left.id.cmp(&right.id))
        });
        entries
    }

    /// Drop the current scan and start a new one.
    ///
    /// Works whether or not a scan is already running. The ride returns to
    /// the simulated rider. `last_trainer_id` is kept, and the pairing list
    /// starts empty.
    pub fn search_again(&mut self) {
        self.seen.clear();
        self.disconnect();
        self.spawn_error = None;
        self.start_scan();
    }

    /// Totals so far. After [`Session::end_ride`] these no longer change.
    #[must_use]
    pub fn summary(&self) -> crate::stats::RideSummary {
        let mut summary = self.stats.summary(&self.ride.telemetry());
        let (fish, best_combo, segments) = self.play_state.summary_bits();
        summary.fish = fish;
        summary.best_combo = best_combo;
        summary.segments = segments;
        summary.workout_result = self.group.workout_result();
        summary.strava_uploaded = self.group.strava_uploaded();
        summary.decoupling_pct = self.coach.decoupling_pct();
        summary.suggested_ftp_w = self.coach.suggested_ftp_w();
        summary
    }

    /// Segments, the ghost, fish, and the powerup slot for this frame.
    #[must_use]
    pub fn play(&self) -> crate::play::PlayView {
        let frame = self.ride.telemetry();
        let mut view = self
            .play_state
            .view(self.effective_arcade(), self.settings.ghost, &frame);
        let power_w = frame.power_w;
        let player = self.player_input(&frame, power_w);
        view.bots = self.view_bots();
        view.draft_saving_pct = self.draft_saving(&player);
        view.workout = self.group.workout_view();
        view.workout_profile = self.group.workout_profile();
        view.workout_erg_w = self.group.erg_w();
        view
    }

    /// Lane the rider is in, from `0.0` to `8.0`. The game calls this every frame.
    ///
    /// `0.0` is the left asphalt edge and `8.0` is the gravel right shoulder.
    /// A fish is collected when this value is within half a slot of the fish.
    /// Non-finite values are ignored.
    pub fn set_lane_position(&mut self, slot: f32) {
        self.play_state.set_lane(slot);
    }

    /// Start the powerup held in the slot.
    ///
    /// Does nothing when the slot is empty or arcade mode is off. The effect
    /// changes the physics for its duration and does not change trainer grade,
    /// recorded watts, or the FIT power channel.
    pub fn activate_powerup(&mut self) {
        if !self.effective_powerups() {
            return;
        }
        if let Some(kind) = self.play_state.activate() {
            self.events.push(RideEvent::PowerupActivated { kind });
        }
    }

    /// Lifetime rides, badges, and unlocked kits.
    #[must_use]
    pub fn profile(&self) -> crate::play::ProfileView {
        self.play_state.profile_view()
    }

    /// Every stored course from the loaded `records.toml`, sorted by key.
    #[must_use]
    pub fn stored_records(&self) -> Vec<pp_segments::StoredCourse> {
        self.play_state.stored_records()
    }

    /// Built-in workouts, then any `.zwo` files beside the settings.
    #[must_use]
    pub fn workouts(&self) -> Vec<crate::play::WorkoutSummary> {
        Group::workouts(self.bundle_dir().as_deref())
    }

    /// The workout selected for the next ride, if one is selected.
    #[must_use]
    pub fn selected_workout_id(&self) -> Option<&str> {
        self.group.selected_workout_id()
    }

    /// Select a workout, or `None` for a free ride.
    ///
    /// An unknown id is ignored. The runner reloads from the start.
    pub fn select_workout(&mut self, id: Option<&str>) {
        let dir = self.bundle_dir();
        let peaks = &self.coach.profile.peaks;
        self.group
            .select(id, dir.as_deref(), self.settings.ftp_w, peaks);
    }

    /// Scale workout targets by this percent, clamped to `-25..=25`.
    ///
    /// A ramp test ignores the nudge.
    pub fn set_workout_bias(&mut self, percent: i8) {
        self.group.set_bias(percent);
    }

    /// End the current workout step and start the next one.
    pub fn skip_workout_step(&mut self) {
        let (events, erg) = self.group.skip();
        for event in &events {
            if matches!(event, RideEvent::WorkoutFinished { .. }) {
                self.maybe_advance_training_plan();
            }
        }
        for event in events {
            self.events.push(event);
        }
        self.apply_erg(erg);
    }

    /// Store a ramp-test FTP and save settings when a settings path is known.
    pub fn accept_ramp_ftp(&mut self, ftp_w: u16) {
        self.settings.ftp_w = ftp_w;
        self.settings = self.settings.normalized();
        self.ride.set_rider(self.settings.rider_profile());
        if let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
    }

    /// Coaching snapshot: peaks, critical power, phenotype, and W′ balance.
    #[must_use]
    pub fn coach_snapshot(&self) -> CoachSnapshot {
        let heart = self.effective_heart_profile();
        self.coach.snapshot(heart, self.settings.ftp_w)
    }

    /// Heart profile with observed max heart rate as a fallback.
    #[must_use]
    pub fn effective_heart_profile(&self) -> HeartProfile {
        self.coach
            .effective_heart_profile(self.settings.heart_profile())
    }

    /// Personalized heart-rate zone for `bpm`.
    #[must_use]
    pub fn heart_zone(&self, bpm: u8) -> Option<HeartZone> {
        zones::heart_zone(bpm, self.effective_heart_profile())
    }

    /// Select a structured training plan, or clear the plan when `plan_id` is `None`.
    pub fn select_training_plan(&mut self, plan_id: Option<&str>) {
        self.coach.select_plan(plan_id);
    }

    /// Mark a session index complete on the active plan.
    pub fn mark_plan_session_done(&mut self, index: usize) {
        self.coach.mark_plan_session_done(index);
    }

    /// Point Strava at these origins. Tests use a local server.
    ///
    /// Nothing is opened until a settings path or rides directory is set.
    pub fn set_strava_endpoints(&mut self, endpoints: pp_strava::Endpoints) {
        self.group.set_endpoints(endpoints);
        if let Some(dir) = self.bundle_dir() {
            self.group.ensure_strava(&dir);
        }
    }

    /// What the Strava menu can show without waiting.
    #[must_use]
    pub fn strava_state(&self) -> pp_strava::StravaState {
        self.group.strava_state()
    }

    /// Start the Strava login. The string is the page to open.
    ///
    /// `None` when no settings directory is configured.
    pub fn begin_strava_connect(&mut self) -> Option<String> {
        self.group.begin_strava_connect()
    }

    /// Stop a Strava login that is in progress.
    pub fn cancel_strava_connect(&mut self) {
        self.group.cancel_strava_connect();
    }

    /// Forget the Strava login and keep the application keys.
    pub fn disconnect_strava(&mut self) {
        self.group.disconnect_strava();
    }

    /// Upload the last saved FIT file, if there is one and it has not been sent.
    pub fn upload_last_ride_to_strava(&mut self) {
        let Some(path) = self.last_saved_ride.clone() else {
            return;
        };
        let name = self.ride.name().to_owned();
        self.group.upload_file(&path, &name, false);
    }

    /// Freeze the ride and the summary, and ease a controlled trainer to flat.
    ///
    /// Later [`Session::tick`] calls publish the frozen telemetry and do not
    /// move the bike until [`Session::restart`].
    pub fn end_ride(&mut self) {
        if self.ride_ended {
            return;
        }
        self.together_leave();
        self.stats.finish();
        self.finish_play();
        let _ = self.coach.finish_ride(self.settings.ftp_w);
        if self.group.workout_result().is_some() {
            self.maybe_advance_training_plan();
        }
        let summary = self.summary();
        if summary.moving_s >= 60.0 || summary.distance_m >= 500.0 {
            let peaks = self.coach.ride_peaks();
            let tss = summary
                .workout_result
                .as_ref()
                .and_then(|w| {
                    estimate_tss(
                        f64::from(w.completed_s),
                        w.average_power_w,
                        self.settings.ftp_w,
                    )
                })
                .or_else(|| {
                    estimate_tss(
                        summary.moving_s,
                        summary.average_power_w,
                        self.settings.ftp_w,
                    )
                });
            let efficiency_factor = summary
                .average_heart_rate_bpm
                .filter(|hr| *hr >= 60.0 && summary.average_power_w > 0.0)
                .map(|hr| summary.average_power_w / hr);
            let entry = RideLogEntry {
                date: crate::play::local_date_iso(),
                course: self.ride.name().to_owned(),
                moving_s: summary.moving_s,
                distance_m: summary.distance_m,
                ascent_m: summary.ascent_m,
                average_power_w: summary.average_power_w,
                max_power_w: summary.max_power_w,
                average_heart_rate_bpm: summary.average_heart_rate_bpm,
                tss,
                efficiency_factor,
                decoupling_pct: summary.decoupling_pct,
                peak_5s_w: peaks.peak_5s_w,
                peak_1m_w: peaks.peak_1m_w,
                peak_5m_w: peaks.peak_5m_w,
                peak_20m_w: peaks.peak_20m_w,
            };
            self.coach.record_ride(entry);
        }
        self.coach.save_if_dirty();
        self.ride_ended = true;
        self.phase = RidePhase::Ended;
        self.send_flat_grade();
        self.trace.flush();
        self.save_ride();
    }

    /// Whether [`Session::end_ride`] is in effect.
    #[must_use]
    pub fn ride_ended(&self) -> bool {
        self.phase == RidePhase::Ended
    }

    /// Facts for the title card and the course line.
    #[must_use]
    pub fn course_facts(&self) -> CourseFacts {
        let course = self.ride.course();
        CourseFacts {
            name: self.ride.name().to_owned(),
            length_m: self.ride.path().length_m().unwrap_or(0.0),
            total_ascent_m: course.map(Course::total_ascent_m).unwrap_or(0.0),
            steepest_up_pct: self.steepest_up_pct,
            steepest_down_pct: self.steepest_down_pct,
            is_loop: self.ride.path().wraps(),
        }
    }

    /// Distance still to ride, in meters.
    ///
    /// On a wrapping loop this is the distance left in the current lap. On a
    /// finite open course it is distance left to the end. Endless roads report 0.
    #[must_use]
    pub fn distance_left_m(&self) -> f64 {
        let Some(length) = self.ride.path().length_m() else {
            return 0.0;
        };
        let at = self.ride.telemetry().lap_distance_m;
        (length - at).clamp(0.0, length)
    }

    /// Fill `out` with the road from the rider through `window_m` ahead.
    ///
    /// `step_m` is the spacing, in meters. The first sample is the rider and
    /// the last is the end of the window. Distance wraps at the lap. `out`
    /// is cleared and its capacity is reused, so a steady window does not
    /// allocate again. A bad step or window clears `out`. At most 4096
    /// samples are written.
    pub fn fill_ahead(&self, window_m: f64, step_m: f64, out: &mut Vec<AheadPoint>) {
        out.clear();
        if !window_m.is_finite() || window_m < 0.0 || !step_m.is_finite() || step_m < 1.0e-3 {
            return;
        }
        let path = self.ride.path();
        let length = path.length_m();
        let wraps = path.wraps();
        let origin = self.ride.telemetry().lap_distance_m;
        let mut ahead = 0.0;
        loop {
            let raw = origin + ahead;
            let distance = match length {
                Some(len) if wraps && len > 0.0 => raw.rem_euclid(len),
                Some(len) => raw.clamp(0.0, len),
                None => raw.max(0.0),
            };
            out.push(AheadPoint {
                ahead_m: ahead,
                distance_m: distance,
                elevation_m: path.elevation_at(distance) as f32,
                grade_pct: path.grade_pct_at(distance) as f32,
            });
            if ahead >= window_m - 1.0e-9 || out.len() >= 4096 {
                break;
            }
            let mut next = ahead + step_m;
            if next > window_m {
                next = window_m;
            }
            if next <= ahead {
                break;
            }
            ahead = next;
        }
    }

    /// Take the toasts queued since the last drain.
    ///
    /// The queue keeps at most [`crate::EVENT_QUEUE_CAP`] events and drops
    /// the oldest when it is full.
    pub fn drain_events(&mut self) -> Vec<RideEvent> {
        self.events.drain()
    }

    /// Remember a settings load so a damaged file can raise a toast.
    ///
    /// Call this once after [`Settings::load`] when the warning should be
    /// shown. A missing file has no warning and queues nothing.
    pub fn note_settings_load(&mut self, loaded: &LoadedSettings) {
        if let Some(detail) = loaded.warning.clone() {
            self.events.push(RideEvent::SettingsFileDamaged { detail });
        }
    }

    /// Write the current settings and queue [`RideEvent::SettingsSaved`] on success.
    ///
    /// # Errors
    ///
    /// Returns the same errors as [`Settings::save`]. A failed save queues nothing.
    pub fn save_settings(&mut self, path: impl AsRef<Path>) -> Result<(), crate::SettingsError> {
        self.settings.save(path)?;
        self.events.push(RideEvent::SettingsSaved);
        Ok(())
    }

    fn apply_sim_power(&mut self) {
        self.sim.set_power(self.sim_power_w);
        let cadence = if self.sim_power_w == 0 {
            0.0
        } else {
            SIM_PEDAL_CADENCE_RPM
        };
        self.sim.set_cadence(cadence);
    }

    // Store raw road samples, never queued trainer commands. Apply the current
    // difficulty only when a sample is due, and skip over missed frames.
    fn cast_grade(&mut self, grade_pct: f32, playback: Option<bool>) -> f32 {
        let delay_s = f64::from(self.settings.cast_delay_s);
        if delay_s == 0.0 || playback.is_none() {
            self.cast_grades.clear();
            return grade_pct;
        }
        if playback == Some(false) {
            self.cast_grades.clear();
            return 0.0;
        }
        // Bound the history even for zero-dt ticks or uncapped rendering.
        let now = self.clock_s;
        if self
            .cast_grades
            .back()
            .is_none_or(|(at, _)| now - at >= 1.0 / 60.0)
        {
            self.cast_grades.push_back((now, grade_pct));
        }
        let cutoff = now - delay_s;
        while self.cast_grades.get(1).is_some_and(|(at, _)| *at <= cutoff) {
            self.cast_grades.pop_front();
        }
        self.cast_grades
            .front()
            .filter(|(at, _)| *at <= cutoff)
            .map_or(0.0, |(_, grade)| *grade)
    }

    fn send_grade(&mut self, grade_pct: f32) {
        if self.group.holding_erg()
            || (self.using_trainer && (!self.controlling_trainer() || self.trainer_down()))
        {
            self.cast_grades.clear();
            return;
        }
        let grade_pct = if self.phase == RidePhase::Riding && self.settings.cast_delay_s > 0.0 {
            let playback = self
                .tv_cast
                .as_ref()
                .and_then(TvCastManager::playback_active);
            self.cast_grade(grade_pct, playback)
        } else {
            grade_pct
        };
        let scaled = grade_pct * self.settings.trainer_difficulty;
        if !scaled.is_finite() {
            return;
        }
        let command = TrainerCommand::SetGrade { grade_pct: scaled };
        if self.using_trainer {
            let Some(trainer) = self.trainer.as_mut() else {
                return;
            };
            let _ = trainer.send(command);
            self.last_grade_sent = Some(scaled);
            return;
        }
        let _ = self.sim.send(command);
        self.last_grade_sent = Some(scaled);
    }

    fn observe_link(&mut self) {
        if !self.want_trainer {
            return;
        }
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        self.using_trainer = true;
        self.saw_connected = true;
        self.switching_mode = false;
        self.connect_error = None;
        if let Some(id) = &self.requested_id
            && self.settings.last_trainer_id.as_ref() != Some(id)
        {
            self.settings.last_trainer_id = Some(id.clone());
        }
    }

    fn poll_auto(&mut self) {
        let Some(id) = self.auto_id.clone() else {
            return;
        };
        if self.trainer.is_none() {
            return;
        }
        if !self
            .discovered()
            .iter()
            .any(|device| device_matches(device, &id))
        {
            return;
        }
        self.auto_id = None;
        self.connect(&id);
    }

    fn active_source(&self) -> ActiveSource {
        if self.using_trainer
            && let Some(trainer) = self.trainer.as_ref()
        {
            return ActiveSource::Trainer {
                name: self.display_name(),
                state: trainer.state(),
            };
        }
        ActiveSource::Simulated
    }

    fn status_line(&self) -> String {
        let Some(trainer) = self.trainer.as_ref() else {
            if let Some(err) = &self.connect_error {
                return format!("Could not connect: {err}");
            }
            if let Some(err) = &self.spawn_error {
                return format!("Bluetooth unavailable: {err}");
            }
            return "Simulated rider".to_owned();
        };
        let warning = trainer.last_warning();
        if self.switching_mode {
            return append_warning(
                format!(
                    "{}: reconnecting, {}",
                    self.display_name(),
                    self.resistance_phrase()
                ),
                warning,
            );
        }
        if let Some(err) = &self.connect_error
            && !self.using_trainer
        {
            return append_warning(format!("Could not connect: {err}"), warning);
        }
        let line = match trainer.state() {
            ConnectionState::Scanning => "Scanning for trainers".to_owned(),
            ConnectionState::Connecting => format!("Connecting to {}", self.display_name()),
            ConnectionState::Connected => format!(
                "{}: connected, {}",
                self.display_name(),
                self.resistance_phrase()
            ),
            ConnectionState::Disconnected | ConnectionState::Failed(_) if self.saw_connected => {
                format!("{}: connection lost, retrying", self.display_name())
            }
            ConnectionState::Disconnected => "Simulated rider".to_owned(),
            ConnectionState::Failed(reason) => format!("Bluetooth unavailable: {reason}"),
        };
        append_warning(line, warning)
    }

    fn display_name(&self) -> String {
        let Some(trainer) = self.trainer.as_ref() else {
            return "trainer".to_owned();
        };
        if matches!(trainer.state(), ConnectionState::Connected) || self.saw_connected {
            let name = trainer.name();
            if !name.is_empty() && name != "FTMS" {
                return name;
            }
        }
        if let Some(id) = &self.requested_id {
            let found = trainer.discovered();
            if let Some(device) = found.iter().find(|device| device_matches(device, id)) {
                return device.name.clone();
            }
            return id.clone();
        }
        let name = trainer.name();
        if name.is_empty() {
            "trainer".to_owned()
        } else {
            name
        }
    }

    fn observe_power(&self) -> Observation {
        if !self.using_trainer {
            let sample = self.sim.latest_sample().unwrap_or(TrainerSample {
                power_w: Some(0),
                cadence_rpm: Some(0.0),
                ..TrainerSample::default()
            });
            return self.with_strap_heart(Observation {
                physics: sample,
                power_w: sample.power_w.map(f32::from),
                cadence_rpm: sample.cadence_rpm,
                heart_rate_bpm: sample.heart_rate_bpm,
            });
        }
        let down = Observation {
            physics: zero_power(),
            power_w: None,
            cadence_rpm: None,
            heart_rate_bpm: None,
        };
        let Some(trainer) = self.trainer.as_ref() else {
            return self.with_strap_heart(down);
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return self.with_strap_heart(down);
        }
        let Some(sample) = trainer.latest_sample() else {
            return self.with_strap_heart(down);
        };
        self.with_strap_heart(Observation {
            physics: TrainerSample {
                power_w: Some(sample.power_w.unwrap_or(0)),
                cadence_rpm: sample.cadence_rpm,
                speed_kph: sample.speed_kph,
                heart_rate_bpm: sample.heart_rate_bpm,
            },
            power_w: sample.power_w.map(f32::from),
            cadence_rpm: sample.cadence_rpm,
            heart_rate_bpm: sample.heart_rate_bpm,
        })
    }

    fn with_strap_heart(&self, mut observed: Observation) -> Observation {
        if let Some(bpm) = self
            .heart
            .as_ref()
            .and_then(|link| heart::strap_bpm_u8(link.as_ref()))
        {
            observed.heart_rate_bpm = Some(bpm);
            observed.physics.heart_rate_bpm = Some(bpm);
        }
        observed
    }

    fn open_heart(&mut self) {
        let Some(factory) = self.heart_factory.as_mut() else {
            return;
        };
        match factory.spawn() {
            Ok(mut link) => {
                if let Some(id) = self.settings.heart_rate_id.clone() {
                    link.connect(&id);
                }
                self.heart = Some(link);
                self.heart_error = None;
                self.note_heart_events();
            }
            Err(err) => {
                self.heart = None;
                self.heart_error = Some(err);
            }
        }
    }

    fn disconnect_heart(&mut self) {
        if let Some(mut link) = self.heart.take() {
            link.disconnect();
        }
        self.heart_error = None;
        self.note_heart_events();
    }

    fn note_heart_events(&mut self) {
        let connected = self
            .heart
            .as_ref()
            .is_some_and(|link| heart::is_connected(&link.state()));
        if connected && !self.heart_was_connected {
            let name = self
                .heart
                .as_ref()
                .and_then(|link| link.name())
                .or_else(|| self.settings.heart_rate_name.clone())
                .unwrap_or_else(|| "Heart rate".to_owned());
            if self.settings.heart_rate_name.is_none() {
                self.settings.heart_rate_name = Some(name.clone());
            }
            self.events.push(RideEvent::HeartRateConnected { name });
            self.heart_was_connected = true;
        } else if !connected && self.heart_was_connected {
            let name = self
                .settings
                .heart_rate_name
                .clone()
                .or_else(|| self.heart.as_ref().and_then(|link| link.name()))
                .unwrap_or_else(|| "Heart rate".to_owned());
            self.events.push(RideEvent::HeartRateLost { name });
            self.heart_was_connected = false;
        }
    }

    fn link_phase(&self) -> LinkPhase {
        if self.spawn_error.is_some() && self.trainer.is_none() {
            return LinkPhase::Failed;
        }
        if self.switching_mode {
            return LinkPhase::Reconnecting;
        }
        let Some(trainer) = self.trainer.as_ref() else {
            return LinkPhase::Idle;
        };
        match trainer.state() {
            ConnectionState::Scanning => LinkPhase::Searching,
            ConnectionState::Connecting => LinkPhase::Connecting,
            ConnectionState::Connected => LinkPhase::Connected,
            ConnectionState::Disconnected if self.saw_connected => LinkPhase::Reconnecting,
            ConnectionState::Failed(_) if self.saw_connected => LinkPhase::Reconnecting,
            ConnectionState::Failed(_) => LinkPhase::Failed,
            ConnectionState::Disconnected => LinkPhase::Idle,
        }
    }

    fn bluetooth_available(&self) -> bool {
        if self.spawn_error.is_some() {
            return false;
        }
        !matches!(
            self.trainer.as_ref().map(|trainer| trainer.state()),
            Some(ConnectionState::Failed(reason))
                if !self.saw_connected && adapter_failure(&reason)
        )
    }

    fn failure_detail(&self) -> Option<String> {
        if let Some(err) = &self.spawn_error {
            return Some(err.clone());
        }
        if let Some(err) = &self.connect_error {
            return Some(err.clone());
        }
        match self.trainer.as_ref().map(|trainer| trainer.state()) {
            Some(ConnectionState::Failed(reason)) => Some(reason),
            _ => None,
        }
    }

    fn trainer_name(&self) -> Option<String> {
        self.trainer.as_ref().map(|_| self.display_name())
    }

    fn resistance_mode(&self) -> ResistanceMode {
        if self.controlling_trainer() {
            ResistanceMode::Controlled
        } else {
            ResistanceMode::ReadingOnly
        }
    }

    fn controlling_trainer(&self) -> bool {
        self.settings.control_trainer && !self.control_refused()
    }

    fn control_refused(&self) -> bool {
        connection::control_was_refused(
            self.trainer
                .as_ref()
                .and_then(|trainer| trainer.last_warning())
                .as_deref(),
        )
    }

    fn note_link_events(&mut self) {
        let phase = self.link_phase();
        if phase != self.stored_phase {
            let name = self.trainer_name().unwrap_or_else(|| "Trainer".to_owned());
            match phase {
                LinkPhase::Connected if self.link_lost => {
                    self.events.push(RideEvent::TrainerReconnected { name });
                    self.link_lost = false;
                }
                LinkPhase::Connected => {
                    self.events.push(RideEvent::TrainerConnected { name });
                }
                LinkPhase::Reconnecting | LinkPhase::Failed if self.link_phase_was_connected() => {
                    self.events.push(RideEvent::TrainerLinkLost { name });
                    self.link_lost = true;
                }
                _ => {}
            }
            self.stored_phase = phase;
        }
        if phase == LinkPhase::Connected && self.control_refused() && !self.control_notified {
            self.control_notified = true;
            let name = self.trainer_name().unwrap_or_else(|| "Trainer".to_owned());
            self.events.push(RideEvent::ControlRefused { name });
        }
        if phase != LinkPhase::Connected {
            self.control_notified = false;
        }
    }

    fn link_phase_was_connected(&self) -> bool {
        self.stored_phase == LinkPhase::Connected
    }

    fn note_dashboard_event(&mut self) {
        let error = {
            let dash = lock_dash(&self.dash);
            if dash.phase == DashboardRun::Failed {
                dash.error.clone()
            } else {
                None
            }
        };
        if error != self.last_dashboard_error {
            if let Some(reason) = error.clone() {
                self.events.push(RideEvent::DashboardFailed { reason });
            }
            self.last_dashboard_error = error;
        }
    }

    fn refresh_pairing(&mut self) {
        if let Some(trainer) = self.trainer.as_ref() {
            for found in trainer.discovered() {
                if let Some(seen) = self.seen.iter_mut().find(|seen| seen.id == found.id) {
                    seen.name = found.name;
                    seen.rssi_dbm = found.rssi_dbm;
                    seen.last_seen_s = self.clock_s;
                    seen.ftms = found.ftms;
                    seen.cycling_power = found.cycling_power;
                    seen.fec = found.fec;
                } else {
                    self.seen.push(SeenTrainer {
                        id: found.id,
                        name: found.name,
                        rssi_dbm: found.rssi_dbm,
                        last_seen_s: self.clock_s,
                        ftms: found.ftms,
                        cycling_power: found.cycling_power,
                        fec: found.fec,
                    });
                }
            }
        }
        let now = self.clock_s;
        self.seen
            .retain(|seen| now - seen.last_seen_s <= PAIRING_HOLD_S);
    }

    fn trainer_is_remembered(&self, id: &str, name: &str) -> bool {
        self.settings
            .last_trainer_id
            .as_deref()
            .is_some_and(|remembered| {
                let remembered = remembered.trim();
                !remembered.is_empty()
                    && (id.eq_ignore_ascii_case(remembered)
                        || name
                            .to_ascii_lowercase()
                            .contains(&remembered.to_ascii_lowercase()))
            })
    }

    fn trace_tick(
        &mut self,
        dt_s: f64,
        observed: &Observation,
        game_speed_mps: f32,
        frame: &Telemetry,
    ) {
        if !self.trace.is_recording() {
            self.traced_speed_mps = game_speed_mps;
            return;
        }
        let previous_speed_mps = self.traced_speed_mps;
        self.traced_speed_mps = game_speed_mps;
        let phase = match self.phase {
            RidePhase::Ready => "ready",
            RidePhase::Riding => "riding",
            RidePhase::Ended => "ended",
        };
        let source = if !self.using_trainer {
            "sim"
        } else if self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected))
        {
            "trainer"
        } else {
            "none"
        };
        let link = self
            .trainer
            .as_ref()
            .map(|trainer| match trainer.state() {
                ConnectionState::Disconnected => "disconnected",
                ConnectionState::Scanning => "scanning",
                ConnectionState::Connecting => "connecting",
                ConnectionState::Connected => "connected",
                ConnectionState::Failed(_) => "failed",
            })
            .unwrap_or("idle");
        self.trace.record(&TraceTick {
            clock_s: self.clock_s,
            dt_s,
            phase,
            source,
            link,
            sample: SampleStamp {
                power_w: observed.power_w,
                cadence_rpm: observed.cadence_rpm,
                trainer_speed_kph: observed.physics.speed_kph,
                heart_rate_bpm: observed.heart_rate_bpm,
            },
            previous_speed_mps,
            game_speed_mps,
            grade_pct: frame.grade_pct,
            grade_sent_pct: self.last_grade_sent,
            distance_m: frame.distance_m,
            power_3s_w: self.power.average_3s(self.clock_s),
        });
    }

    fn resolved_rides_dir(&self) -> Option<PathBuf> {
        if let Some(dir) = &self.rides_dir_override {
            return Some(dir.clone());
        }
        if let Some(dir) = &self.settings.rides_folder {
            return Some(dir.clone());
        }
        self.settings_path.as_ref().and_then(|path| {
            path.parent()
                .map(|parent| parent.join("rides"))
                .filter(|parent| !parent.as_os_str().is_empty())
        })
    }

    fn resolved_screenshots_dir(&self) -> Option<PathBuf> {
        if let Some(path) = &self.settings_path
            && let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty())
        {
            return Some(parent.join("screenshots"));
        }
        self.resolved_rides_dir().and_then(|rides| {
            rides
                .parent()
                .filter(|parent| !parent.as_os_str().is_empty())
                .map(|parent| parent.join("screenshots"))
        })
    }

    fn bundle_dir(&self) -> Option<PathBuf> {
        if let Some(path) = &self.settings_path {
            return path.parent().and_then(|parent| {
                if parent.as_os_str().is_empty() {
                    None
                } else {
                    Some(parent.to_path_buf())
                }
            });
        }
        if let Some(dir) = &self.rides_dir_override {
            return Some(dir.clone());
        }
        self.settings.rides_folder.clone()
    }

    fn attach_files(&mut self) {
        let Some(dir) = self.bundle_dir() else {
            return;
        };
        self.coach.attach(dir.clone(), self.settings.ftp_w);
        if self.play_state.has_dir() && self.ride.telemetry().distance_m > 1.0 {
            self.group.ensure_strava(&dir);
            return;
        }
        let choice = self.choice.clone();
        let arcade = self.settings.arcade;
        if let Some(course) = self.ride.course() {
            self.play_state.attach(dir.clone(), course, &choice, arcade);
        } else {
            self.play_state.attach_endless(dir.clone(), &choice, arcade);
        }
        self.group.ensure_strava(&dir);
    }

    fn open_play(&mut self) {
        let choice = self.choice.clone();
        let arcade = self.settings.arcade;
        let count = self.peloton_count();
        let ftp_w = self.settings.ftp_w;
        let dir = self.bundle_dir();
        if let Some(course) = self.ride.course() {
            let reversed = course.is_reversed();
            self.play_state.open(course, &choice, arcade, reversed);
            let peaks = &self.coach.profile.peaks;
            self.group.on_ride_start(
                course,
                &choice,
                BotConfig {
                    count,
                    all_riders: self.settings.bot_riders == "all",
                },
                ftp_w,
                peaks,
                dir.as_deref(),
            );
        } else {
            self.play_state.open_endless(&choice, arcade);
            let peaks = &self.coach.profile.peaks;
            self.group
                .on_ride_start_endless(ftp_w, peaks, dir.as_deref());
        }
    }

    fn maybe_advance_training_plan(&mut self) {
        let Some(workout_id) = self.group.selected_workout_id() else {
            return;
        };
        let Some(plan_id) = self.coach.active_plan_id() else {
            return;
        };
        let Some(plan) = find_plan(plan_id) else {
            return;
        };
        let progress = PlanProgress {
            plan_id: plan_id.to_owned(),
            completed: self.coach.profile.completed_plan_sessions.clone(),
        };
        let Some((next_idx, next_session)) = progress.next_session(plan) else {
            return;
        };
        if next_session.workout_id == workout_id {
            self.mark_plan_session_done(next_idx);
        }
    }

    fn finish_play(&mut self) {
        if self.phase == RidePhase::Ready {
            return;
        }
        let ascent_m = self.stats.summary(&self.ride.telemetry()).ascent_m;
        let frame = self.ride.telemetry();
        let offset_s = self.utc_offset_s;
        for event in self.play_state.finish(&frame, ascent_m, offset_s) {
            self.events.push(event);
        }
    }

    fn prepare_for_room(&mut self) {
        if self.phase == RidePhase::Riding {
            self.finish_play();
            self.save_ride();
        }
        self.hold_at_start();
    }

    fn snapshot_guest_prefs(&mut self) {
        if self.guest_prefs.is_some() {
            return;
        }
        self.guest_prefs = Some(crate::room::GuestPrefs {
            course: self.settings.course.clone(),
            course_reversed: self.settings.course_reversed,
            time_of_day: self.settings.time_of_day.clone(),
            weather: self.settings.weather.clone(),
            arcade: self.settings.arcade,
            bots_count: self.settings.bots_count,
        });
    }

    fn restore_guest_prefs(&mut self) {
        let Some(prefs) = self.guest_prefs.take() else {
            return;
        };
        self.settings.course = prefs.course.clone();
        self.settings.course_reversed = prefs.course_reversed;
        self.settings.time_of_day = prefs.time_of_day;
        self.settings.weather = prefs.weather;
        self.settings.arcade = prefs.arcade;
        self.settings.bots_count = prefs.bots_count;
        if self.choice != prefs.course
            && let Ok(road) =
                course_sel::build_road(&prefs.course, prefs.course_reversed, &self.custom_routes)
        {
            if let BuiltRoad::Course(course) = road {
                self.install_guest_course(*course);
            } else {
                self.commit_road(road, prefs.course.clone());
            }
            self.choice = prefs.course;
        }
        if let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
    }

    fn poll_lobby(&mut self) {
        if self.phase == RidePhase::Ended {
            return;
        }
        self.drain_lobby_events();
    }

    fn drain_lobby_events(&mut self) {
        let events = {
            let Some(lobby) = self.lobby.as_mut() else {
                return;
            };
            lobby.poll()
        };
        for event in events {
            self.on_lobby_event(event);
        }
    }

    fn on_lobby_event(&mut self, event: pp_net::LobbyEvent) {
        match event {
            pp_net::LobbyEvent::Joined => {
                self.lobby_engaged = true;
                let Some(lobby) = self.lobby.as_mut() else {
                    return;
                };
                match self.lobby_role {
                    Some(LobbyRole::Host) => {
                        if let Some(io) = lobby.take_host_io() {
                            self.open_host_room(io);
                        }
                    }
                    Some(LobbyRole::Join) => {
                        if let Some(io) = lobby.take_client_io() {
                            let previous = self.reconnect_rider_id.or(self.room_rider_id());
                            let reset = self.reconnect_deadline_s.is_none();
                            self.join_room_inner(io, previous, reset);
                        }
                    }
                    None => {}
                }
                self.lobby_role = None;
            }
            pp_net::LobbyEvent::Listed(rows) => self.ride_listings = rows,
            pp_net::LobbyEvent::Failed(reason) => {
                self.events.push(RideEvent::LobbyFailed { reason });
            }
            pp_net::LobbyEvent::Left => {
                if self.reconnect_deadline_s.is_none() && self.lobby_engaged {
                    self.leave_room_internal(true);
                    self.fake_riders = None;
                    self.lobby_role = None;
                    self.lobby_engaged = false;
                }
            }
            pp_net::LobbyEvent::OwnerChanged { .. } => {
                let io_host = {
                    #[cfg(test)]
                    let test_io = self.test_owner_host_io();
                    #[cfg(not(test))]
                    let test_io: Option<Box<dyn pp_net::HostIo>> = None;
                    test_io.or_else(|| self.lobby.as_mut()?.take_host_io())
                };
                if let Some(io) = io_host {
                    let Some(seat) = self.room.take() else {
                        return;
                    };
                    let crate::room::Seat::Client(client) = seat else {
                        self.room = Some(seat);
                        return;
                    };
                    let handover = {
                        #[cfg(test)]
                        let pending = self.test_owner_handover.take();
                        #[cfg(not(test))]
                        let pending: Option<pp_net::Handover> = None;
                        pending.or_else(|| client.handover())
                    };
                    let Some(handover) = handover else {
                        self.room = Some(crate::room::Seat::Client(client));
                        return;
                    };
                    match crate::room::Seat::Client(client).into_host(handover, io) {
                        Ok(host) => {
                            self.room = Some(host);
                            self.last_room_identity = Some(self.local_identity());
                            self.reconnect_deadline_s = None;
                            self.lobby_engaged = true;
                        }
                        Err(seat) => self.room = Some(seat),
                    }
                } else {
                    #[cfg(test)]
                    let test_client = self.test_owner_client_io();
                    #[cfg(not(test))]
                    let test_client: Option<Box<dyn pp_net::ClientIo>> = None;
                    let io_client = test_client.or_else(|| self.lobby.as_mut()?.take_client_io());
                    if let Some(io) = io_client {
                        if self.phase == RidePhase::Riding
                            && let Some(id) = self.room_rider_id()
                        {
                            self.reconnect_rider_id = Some(id);
                        }
                        let previous = self.reconnect_rider_id.or(self.room_rider_id());
                        let reset = self.phase != RidePhase::Riding;
                        self.join_room_inner(io, previous, reset);
                    }
                }
            }
            pp_net::LobbyEvent::InviteAccepted { .. } => {}
        }
    }

    fn join_room_inner(
        &mut self,
        io: Box<dyn pp_net::ClientIo>,
        previous_rider_id: Option<u8>,
        reset_bike: bool,
    ) {
        if self.phase == RidePhase::Ended {
            return;
        }
        if reset_bike {
            self.snapshot_guest_prefs();
            self.leave_room_internal(false);
            self.prepare_for_room();
        } else {
            self.leave_room_internal(false);
        }
        let hello = self.hello(previous_rider_id);
        self.join_previous_rider_id = previous_rider_id;
        self.room = Some(crate::room::Seat::client(io, hello));
        self.last_room_identity = Some(self.local_identity());
        self.reconnect_rider_id = previous_rider_id;
    }

    fn publish_lobby_summary(&mut self) {
        if self.lobby.is_none() || !self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            return;
        }
        let summary = self.ride_summary();
        let changed = self.published_summary.as_ref() != Some(&summary);
        let due = self.clock_s - self.last_publish_s >= 1.0;
        if (changed || due)
            && let Some(lobby) = self.lobby.as_mut()
        {
            lobby.publish(&summary);
            self.published_summary = Some(summary);
            self.last_publish_s = self.clock_s;
        }
    }

    fn ride_summary(&self) -> pp_net::RideSummary {
        let facts = self.course_facts();
        let riders = u8::try_from(
            self.room
                .as_ref()
                .map(crate::room::Seat::roster_len)
                .unwrap_or(1),
        )
        .unwrap_or(pp_net::MAX_RIDERS);
        let state = self
            .room
            .as_ref()
            .map(crate::room::Seat::ride_state)
            .unwrap_or(pp_net::RideState::Gathering);
        let state_word = match state {
            pp_net::RideState::Gathering => "gathering",
            pp_net::RideState::Riding => "riding",
            pp_net::RideState::Finished => "finished",
        };
        let mode = match self.room_rules().mode {
            pp_net::RideMode::Ride => "ride",
            pp_net::RideMode::Race => "race",
        };
        let profile = self.settings.rider_profile();
        let pace = if profile.rider_mass_kg > 0.0 {
            f32::from(self.settings.ftp_w) / profile.rider_mass_kg
        } else {
            0.0
        };
        pp_net::RideSummary {
            pp: 1,
            proto: pp_net::PROTOCOL_VERSION,
            build: env!("CARGO_PKG_VERSION").to_owned(),
            mode: mode.to_owned(),
            state: state_word.to_owned(),
            course: self.active_course_label(),
            km: (facts.length_m / 1_000.0).round() as u16,
            ascent: facts.total_ascent_m.round() as u16,
            // The room already holds the payload. Building it again here would
            // generate the whole route on every tick.
            fingerprint: self
                .room
                .as_ref()
                .map_or(0, crate::room::Seat::course_fingerprint),
            pace,
            riders,
            max_riders: pp_net::MAX_RIDERS,
        }
    }

    fn sync_room_identity(&mut self) {
        if self.room.is_none() {
            return;
        }
        let identity = self.local_identity();
        if self.last_room_identity.as_ref() == Some(&identity) {
            return;
        }
        if let Some(seat) = self.room.as_mut() {
            seat.set_local_identity(identity.clone());
        }
        self.last_room_identity = Some(identity);
    }

    fn poll_room(&mut self, dt_s: f64) {
        if let Some((_net, fake)) = self.fake_riders.as_mut() {
            fake.tick(dt_s);
        }
        self.poll_room_reconnect();
        let events = {
            let Some(seat) = self.room.as_mut() else {
                return;
            };
            seat.tick(dt_s);
            seat.take_events()
        };
        let mut leave = false;
        let mut drop_room = false;
        for event in events {
            match self.on_room_event(event) {
                RoomFollow::Keep => {}
                RoomFollow::Leave => leave = true,
                RoomFollow::Drop => drop_room = true,
            }
        }
        if leave {
            self.leave_room();
        } else if drop_room {
            self.room = None;
        }
        let riding = self
            .room
            .as_ref()
            .is_some_and(|seat| seat.ride_state() == pp_net::RideState::Riding);
        if riding && self.phase == RidePhase::Ready {
            self.begin_ride();
        }
    }

    fn on_room_event(&mut self, event: pp_net::RoomEvent) -> RoomFollow {
        match event {
            pp_net::RoomEvent::PeerJoined { name, .. } => {
                self.events.push(RideEvent::RiderJoined { name });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::PeerLeft { rider_id, name, .. } => {
                self.events.push(RideEvent::RiderLeft { name });
                if self.room.as_ref().is_some_and(crate::room::Seat::is_host)
                    && self.room.as_ref().is_some_and(|seat| {
                        seat.ride_state() == pp_net::RideState::Riding
                            && seat.room_rules().mode == pp_net::RideMode::Race
                    })
                    && let Some(seat) = self.room.as_mut()
                {
                    seat.note_dropout(rider_id);
                }
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Lost { name } => {
                self.events.push(RideEvent::RiderLost { name });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Countdown { start_at_ms } => {
                self.events.push(RideEvent::RideCountdown { start_at_ms });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::RidingSolo => {
                if self.reconnect_deadline_s.is_some() && !self.reconnect_expired() {
                    RoomFollow::Keep
                } else {
                    if !self.solo_after_reconnect {
                        self.events.push(RideEvent::RidingSolo);
                        self.solo_after_reconnect = true;
                    }
                    RoomFollow::Drop
                }
            }
            pp_net::RoomEvent::Refused(reason) => {
                self.events.push(RideEvent::RoomRefused {
                    reason: reason.to_string(),
                });
                RoomFollow::Drop
            }
            pp_net::RoomEvent::HostGone => {
                self.events.push(RideEvent::HostLost);
                self.begin_host_reconnect();
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Welcomed => {
                if self.accept_welcome() {
                    self.reconnect_deadline_s = None;
                    self.solo_after_reconnect = false;
                    self.events.push(RideEvent::RoomJoined);
                    RoomFollow::Keep
                } else {
                    self.events.push(RideEvent::RoomRefused {
                        reason: "The course could not be built.".to_owned(),
                    });
                    RoomFollow::Leave
                }
            }
            pp_net::RoomEvent::Rules(rules) => {
                self.apply_room_rules(&rules);
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Results(results) => {
                self.note_room_results(&results);
                RoomFollow::Keep
            }
            pp_net::RoomEvent::BotsReset => RoomFollow::Keep,
            pp_net::RoomEvent::Course(payload) => {
                if self.accept_payload(&payload) {
                    RoomFollow::Keep
                } else {
                    self.events.push(RideEvent::RoomRefused {
                        reason: "The course could not be built.".to_owned(),
                    });
                    RoomFollow::Leave
                }
            }
        }
    }

    fn begin_host_reconnect(&mut self) {
        if self.join_target.is_none() {
            return;
        }
        if self.reconnect_deadline_s.is_none() {
            self.reconnect_deadline_s = Some(self.clock_s + 30.0);
            self.reconnect_next_s = self.clock_s;
        }
        self.reconnect_rider_id = self.room_rider_id();
        self.leave_room_internal(false);
    }

    fn poll_room_reconnect(&mut self) {
        let Some(deadline) = self.reconnect_deadline_s else {
            return;
        };
        if self.clock_s < self.reconnect_next_s {
            return;
        }
        self.reconnect_next_s = self.clock_s + 5.0;
        if self.clock_s >= deadline {
            self.reconnect_deadline_s = None;
            if !self.solo_after_reconnect {
                self.events.push(RideEvent::RidingSolo);
                self.solo_after_reconnect = true;
            }
            return;
        }
        let Some(target) = self.join_target.clone() else {
            return;
        };
        if let Some(lobby) = self.lobby.as_mut() {
            lobby.leave();
            self.lobby_role = Some(LobbyRole::Join);
            lobby.join(target);
        }
    }

    fn reconnect_expired(&self) -> bool {
        self.reconnect_deadline_s
            .is_some_and(|deadline| self.clock_s >= deadline)
    }

    fn accept_welcome(&mut self) -> bool {
        let Some((payload, rules)) = self.room.as_ref().and_then(crate::room::Seat::welcome) else {
            return false;
        };
        let keep_id = self.reconnect_rider_id.or(self.join_previous_rider_id);
        if keep_id.is_some() && self.phase == RidePhase::Riding {
            self.apply_room_rules(&rules);
            self.room_course_fp = Some(payload.fingerprint);
            self.join_previous_rider_id = None;
            return true;
        }
        if !self.accept_payload(&payload) {
            return false;
        }
        self.apply_room_rules(&rules);
        true
    }

    fn accept_payload(&mut self, payload: &pp_net::CoursePayload) -> bool {
        if self.guest_prefs.is_some()
            && self.room_course_fp == Some(payload.fingerprint)
            && payload.fingerprint != 0
        {
            return true;
        }
        let Some(course) = self.build_course_from_payload(payload) else {
            return false;
        };
        let choice = self.choice_from_offer(&payload.offer, &course);
        self.apply_host_course(choice, payload.reversed, course);
        self.room_course_fp = Some(payload.fingerprint);
        true
    }

    fn build_course_from_payload(&self, payload: &pp_net::CoursePayload) -> Option<Course> {
        if let pp_net::CourseOffer::Generated {
            terrain,
            distance_km,
            seed,
        } = &payload.offer
        {
            let terrain = pp_routegen::TerrainPreset::parse(terrain)?;
            let choice = CourseChoice::generated_v1(terrain, *distance_km, *seed);
            if let Ok((_, fp)) = self.generated_wire(&choice)
                && fp == payload.fingerprint
            {
                return course_sel::build_course_dir(
                    &choice,
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
        }
        if let Some(choice) = builtin_course(&payload.offer) {
            let json = choice
                .route_id()
                .and_then(|id| route_json_for_id(id, &self.custom_routes))
                .unwrap_or_default();
            let local = pp_routegen::fingerprint(&json);
            if !json.is_empty() && local == payload.fingerprint {
                return course_sel::build_course_dir(
                    &choice,
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
            eprintln!(
                "pp-session: built-in course fingerprint {local:x} does not match the host {:x}",
                payload.fingerprint
            );
        }
        if let pp_net::CourseOffer::Custom { id } = &payload.offer {
            let json = route_json_for_id(id, &self.custom_routes).unwrap_or_default();
            if !json.is_empty() && pp_routegen::fingerprint(&json) == payload.fingerprint {
                return course_sel::build_course_dir(
                    &CourseChoice::json_route(id.clone()),
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
        }
        if payload.route_json.is_empty() {
            return None;
        }
        let parsed = <Course as std::str::FromStr>::from_str(&payload.route_json).ok()?;
        Some(if payload.reversed {
            parsed.reversed()
        } else {
            parsed
        })
    }

    fn choice_from_offer(&self, offer: &pp_net::CourseOffer, _course: &Course) -> CourseChoice {
        match offer {
            pp_net::CourseOffer::PenguinPass => CourseChoice::json_route("penguin_pass"),
            pp_net::CourseOffer::LonelyRoad => CourseChoice::json_route("lonely_road"),
            pp_net::CourseOffer::Custom { id } => CourseChoice::json_route(id.clone()),
            pp_net::CourseOffer::Generated {
                terrain,
                distance_km,
                seed,
            } => {
                let terrain = pp_routegen::TerrainPreset::parse(terrain)
                    .unwrap_or(pp_routegen::TerrainPreset::Rolling);
                CourseChoice::generated_v1(terrain, *distance_km, *seed)
            }
        }
    }

    fn apply_host_course(&mut self, choice: CourseChoice, reversed: bool, course: Course) {
        let name = if reversed {
            format!("{} (Reverse)", course.name())
        } else {
            course.name().to_owned()
        };
        if self.guest_prefs.is_some() {
            self.install_guest_course(course);
            self.choice = choice;
            self.events.push(RideEvent::RoomCourseInstalled { name });
        } else {
            self.settings.course_reversed = reversed;
            self.commit_course(course, choice);
            self.events.push(RideEvent::RoomCourseInstalled { name });
        }
    }

    fn generated_wire(&self, choice: &CourseChoice) -> Result<(String, u64), String> {
        let spec = course_sel::route_spec_for_choice(choice)?;
        let route = pp_routegen::generate(&spec).map_err(|err| err.to_string())?;
        Ok((
            route.json().to_owned(),
            pp_routegen::fingerprint(route.json()),
        ))
    }

    fn apply_shared_sky(&mut self, rules: &pp_net::Rules) {
        self.room_sky = Some((rules.time_of_day.clone(), rules.weather.clone()));
        if self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            self.settings.time_of_day = rules.time_of_day.clone();
            self.settings.weather = rules.weather.clone();
        }
    }

    fn apply_room_rules(&mut self, rules: &pp_net::Rules) {
        self.apply_shared_sky(rules);
        if self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            let count = rules.bot_count;
            let choice = self.choice.clone();
            if let Some(course) = self.ride.course() {
                self.group.sync_count(
                    course,
                    &choice,
                    BotConfig {
                        count,
                        all_riders: self.settings.bot_riders == "all",
                    },
                );
            }
        }
    }

    fn note_room_results(&mut self, results: &pp_net::Results) {
        let local_id = self.room_rider_id();
        for row in &results.rows {
            if row.elapsed_ms.is_none() {
                continue;
            }
            if !self.room_finish_announced.insert(row.rider_id) {
                continue;
            }
            if local_id == Some(row.rider_id) {
                continue;
            }
            self.events.push(RideEvent::RiderFinished {
                name: row.name.clone(),
            });
        }
    }

    fn maybe_race_finish(&mut self, frame: &Telemetry) {
        if self.room_race_finished || self.phase != RidePhase::Riding {
            return;
        }
        let Some(seat) = self.room.as_ref() else {
            return;
        };
        let rules = seat.room_rules();
        if rules.mode != pp_net::RideMode::Race || rules.laps < 1 {
            return;
        }
        let lap_m = self.ride.path().length_m().unwrap_or(0.0);
        if !lap_m.is_finite() || lap_m <= 0.0 {
            return;
        }
        let finish_m = f64::from(rules.laps) * lap_m;
        if frame.distance_m + 0.5 < finish_m {
            return;
        }
        let Some(start_ms) = seat.start_at_ms() else {
            return;
        };
        let clock_ms = seat.clock_ms();
        let elapsed_ms = clock_ms.wrapping_sub(start_ms);
        let distance_cm = (frame.distance_m * 100.0).round() as u32;
        let avg_power_w = self
            .stats
            .summary(frame)
            .average_power_w
            .round()
            .clamp(0.0, f32::from(u16::MAX)) as u16;
        self.room_race_finished = true;
        if let Some(seat) = self.room.as_mut() {
            seat.finish_race(elapsed_ms, distance_cm, avg_power_w);
        }
        self.events.push(RideEvent::RaceFinished { elapsed_ms });
        if let Some(id) = self.room_rider_id() {
            self.room_finish_announced.insert(id);
        }
    }

    fn room_rules(&self) -> pp_net::Rules {
        pp_net::Rules {
            mode: pp_net::RideMode::Ride,
            laps: 0,
            bot_count: self.settings.bots_count,
            fish: self.settings.arcade,
            powerups: self.settings.arcade,
            trainers_only: false,
            time_of_day: self.settings.time_of_day.clone(),
            weather: self.settings.weather.clone(),
        }
    }

    fn course_payload(&self) -> pp_net::CoursePayload {
        let reversed = self.ride.course().is_some_and(Course::is_reversed);
        let label = self.active_course_label();
        if let Some(id) = self.choice.route_id() {
            let json = route_json_for_id(id, &self.custom_routes).unwrap_or_default();
            return pp_net::CoursePayload {
                offer: offer_for_route_id(id),
                reversed,
                fingerprint: pp_routegen::fingerprint(&json),
                route_json: json,
                label,
            };
        }
        match &self.choice {
            CourseChoice::Endless { .. } => pp_net::CoursePayload {
                offer: pp_net::CourseOffer::Custom {
                    id: "endless_unsupported".to_owned(),
                },
                reversed: false,
                route_json: String::new(),
                fingerprint: 0,
                label,
            },
            CourseChoice::Generated {
                terrain,
                distance_km,
                seed,
                ..
            }
            | CourseChoice::Trail {
                terrain,
                distance_km,
                seed,
                ..
            } => {
                let (json, fingerprint) = self
                    .generated_wire(&self.choice)
                    .unwrap_or_else(|_| (String::new(), 0));
                pp_net::CoursePayload {
                    offer: pp_net::CourseOffer::Generated {
                        terrain: terrain.as_str().to_owned(),
                        distance_km: *distance_km,
                        seed: *seed,
                    },
                    reversed,
                    route_json: json,
                    fingerprint,
                    label,
                }
            }
            _ => pp_net::CoursePayload {
                offer: pp_net::CourseOffer::Custom { id: String::new() },
                reversed,
                route_json: String::new(),
                fingerprint: 0,
                label,
            },
        }
    }

    fn local_identity(&self) -> pp_net::LocalIdentity {
        pp_net::LocalIdentity {
            name: self.public_name(),
            preset: self.settings.rider.clone(),
            kit: self.settings.kit.clone(),
            real_trainer: self.using_trainer,
        }
    }

    fn hello(&self, previous_rider_id: Option<u8>) -> pp_net::Hello {
        let identity = self.local_identity();
        pp_net::Hello {
            build: env!("CARGO_PKG_VERSION").to_owned(),
            name: identity.name,
            preset: identity.preset,
            kit: identity.kit,
            real_trainer: identity.real_trainer,
            previous_rider_id,
        }
    }

    fn public_name(&self) -> String {
        let name = self.settings.display_name.trim();
        if name.is_empty() {
            "Rider".to_owned()
        } else {
            name.to_owned()
        }
    }

    fn peloton_count(&self) -> u8 {
        if self.room_is_client() {
            0
        } else if let Some(seat) = self.room.as_ref() {
            if seat.is_host() {
                seat.room_rules().bot_count
            } else {
                self.settings.bots_count
            }
        } else {
            self.settings.bots_count
        }
    }

    fn room_is_client(&self) -> bool {
        self.room.as_ref().is_some_and(crate::room::Seat::is_client)
    }

    fn submit_rider(&mut self, frame: &Telemetry) {
        let Some(clock_ms) = self.room.as_ref().map(crate::room::Seat::clock_ms) else {
            return;
        };
        let ready = self.phase == RidePhase::Ready;
        let distance_m = if ready { 0.0 } else { frame.distance_m };
        let speed_mps = if ready { 0.0 } else { frame.speed_mps };
        let seq = self.state_seq;
        self.state_seq = self.state_seq.wrapping_add(1);
        let state = pp_net::RiderState::from_quantities(pp_net::RiderQuantities {
            seq,
            clock_ms,
            distance_m,
            speed_mps,
            power_w: frame.power_w,
            cadence_rpm: frame.cadence_rpm.unwrap_or(0.0),
            heart_bpm: if self.settings.share_heart {
                f32::from(frame.heart_rate_bpm.unwrap_or(0))
            } else {
                0.0
            },
            slot: self.play_state.lane(),
            flags: pp_net::RiderFlags {
                standing: false,
                coasting: frame.power_w <= 0.0,
                powerup: self.powerup_active(),
                finished: self.room_race_finished,
                trainer_down: self.trainer_down(),
            },
        });
        if let Some(seat) = self.room.as_mut() {
            seat.submit(state);
        }
    }

    fn publish_host_bots(&mut self) {
        if !self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            return;
        }
        let locals = self.group.bots();
        let humans = self
            .room
            .as_ref()
            .map(crate::room::Seat::roster_len)
            .unwrap_or(0);
        let slots = usize::from(pp_net::MAX_OCCUPANTS).saturating_sub(humans);
        self.bot_seq = self.bot_seq.wrapping_add(1);
        let seq = self.bot_seq;
        let clock_ms = self
            .room
            .as_ref()
            .map(crate::room::Seat::clock_ms)
            .unwrap_or(0);
        let mut bots = Vec::new();
        let mut states = Vec::new();
        for (index, bot) in locals.iter().take(slots).enumerate() {
            let Ok(offset) = u8::try_from(index) else {
                break;
            };
            let Some(id) = 17u8.checked_add(offset) else {
                break;
            };
            bots.push(pp_net::BotDesc {
                id,
                name: bot.name.clone(),
                preset: bot.preset.clone(),
                kit: bot.kit.clone(),
                pace_wkg: bot.pace_wkg,
            });
            states.push((id, bot_rider_state(bot, seq, clock_ms)));
        }
        if let Some(seat) = self.room.as_mut() {
            seat.publish_bots(bots, states);
        }
    }

    fn view_bots(&self) -> Vec<pp_bots::BotState> {
        let Some(client) = self.room.as_ref().map(crate::room::Seat::is_client) else {
            return self.group.bots();
        };
        let remotes = self.peers_as_bots(client);
        if client {
            remotes
        } else {
            let mut bots = self.group.bots();
            bots.extend(remotes);
            bots
        }
    }

    fn peers_as_bots(&self, include_bots: bool) -> Vec<pp_bots::BotState> {
        let own = self.ride.telemetry().distance_m;
        let lap = self.ride.path().length_m().unwrap_or(0.0);
        let descs = self
            .room
            .as_ref()
            .map(crate::room::Seat::bot_descs)
            .unwrap_or_default();
        let mut out = Vec::new();
        for remote in self.room_peers() {
            let listed = descs.iter().find(|bot| bot.id == remote.rider_id);
            let is_bot = listed.is_some() || remote.rider_id > pp_net::MAX_RIDERS;
            if is_bot && !include_bots {
                continue;
            }
            let mut name = remote.name.clone();
            if name.is_empty()
                && let Some(bot) = listed
            {
                name = bot.name.clone();
            }
            let flags = pp_net::RiderFlags::unpack(remote.flags);
            out.push(pp_bots::BotState {
                id: if is_bot {
                    u32::from(remote.rider_id)
                } else {
                    REMOTE_HUMAN_ID | u32::from(remote.rider_id)
                },
                name,
                preset: remote.preset.clone(),
                kit: remote.kit.clone(),
                bike: "all-rounder".to_owned(),
                total_distance_m: crate::room::align_distance(remote.distance_m, own, lap),
                speed_mps: remote.speed_mps,
                power_w: f32::from(remote.power_w),
                cadence_rpm: remote.cadence_rpm,
                slot: remote.lane,
                standing: flags.standing,
                pace_wkg: if is_bot {
                    listed.and_then(|bot| bot.pace_wkg)
                } else {
                    None
                },
            });
        }
        out
    }

    fn combined_draft(&self, player: &PlayerInput) -> f32 {
        let local = self.group.draft_factor(player);
        let lap = self.ride.path().length_m().unwrap_or(0.0);
        let mut remote = 1.0_f32;
        for view in self.room_peers() {
            let aligned =
                crate::room::align_distance(view.distance_m, player.total_distance_m, lap);
            let gap = aligned - player.total_distance_m;
            remote = remote.min(pp_bots::draft(gap, (view.lane - player.slot).abs()));
        }
        local.min(remote)
    }

    fn draft_saving(&self, player: &PlayerInput) -> u8 {
        crate::group::saving_pct(self.combined_draft(player))
    }

    fn powerup_active(&self) -> bool {
        self.effective_powerups()
            && self.play_state.modifiers() != pp_arcade::PhysicsModifiers::IDENTITY
    }

    fn trainer_down(&self) -> bool {
        if !self.using_trainer {
            return false;
        }
        !self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected))
    }

    fn step_physics(&mut self, dt_s: f64, sample: &TrainerSample) -> Telemetry {
        let base = self.settings.rider_profile();
        let modifiers = self.play_state.modifiers();
        let assisted =
            self.effective_powerups() && modifiers != pp_arcade::PhysicsModifiers::IDENTITY;
        let before = self.ride.telemetry();
        let power_w = f32::from(sample.power_w.unwrap_or(0));
        let count = self.peloton_count();
        let choice = self.choice.clone();
        if let Some(course) = self.ride.course() {
            self.group.sync_count(
                course,
                &choice,
                BotConfig {
                    count,
                    all_riders: self.settings.bot_riders == "all",
                },
            );
        }
        let draft = self.combined_draft(&self.player_input(&before, power_w));
        let mut profile = if assisted {
            modifiers.apply(base)
        } else {
            base
        };
        if draft.is_finite() && (draft - 1.0).abs() > 1.0e-4 {
            profile.cda_m2 *= draft;
        }
        let changed = profile != base;
        if changed {
            self.ride.set_rider(profile);
        }
        let frame = self.ride.step(dt_s, sample);
        if changed {
            self.ride.set_rider(base);
        }
        self.play_state.set_assisted(assisted);
        frame
    }

    fn player_input(&self, frame: &Telemetry, power_w: f32) -> PlayerInput {
        PlayerInput {
            total_distance_m: frame.distance_m,
            speed_mps: frame.speed_mps,
            power_w,
            slot: self.play_state.lane(),
            mass_kg: self.settings.rider_profile().rider_mass_kg,
        }
    }

    fn apply_erg(&mut self, send: ErgSend) {
        match send {
            ErgSend::Keep => {}
            ErgSend::Hold(watts) => {
                if self.send_target_power(watts) {
                    self.group.note_erg(Some(watts));
                }
            }
            ErgSend::Release => self.group.note_erg(None),
        }
    }

    fn send_target_power(&mut self, watts: u16) -> bool {
        if self.using_trainer && !self.controlling_trainer() {
            return false;
        }
        let command = TrainerCommand::SetTargetPower { watts };
        if self.using_trainer {
            let Some(trainer) = self.trainer.as_mut() else {
                return false;
            };
            if !matches!(trainer.state(), ConnectionState::Connected) {
                return false;
            }
            let _ = trainer.send(command);
            return true;
        }
        let _ = self.sim.send(command);
        true
    }

    fn drain_strava(&mut self) {
        for event in self.group.drain_strava() {
            self.events.push(event);
        }
    }

    #[cfg(test)]
    pub(crate) fn sim_grade_and_target(&self) -> (Option<f32>, Option<u16>) {
        (self.sim.last_grade_pct(), self.sim.last_target_power_w())
    }

    fn start_recording(&mut self) {
        if self.phase != RidePhase::Riding {
            return;
        }
        self.coach.reset_ride(self.settings.ftp_w);
        self.open_play();
        let rider = self.rider();
        let trainer_name = if self.using_trainer {
            self.trainer_name().filter(|name| !name.is_empty())
        } else {
            Some("Simulated rider".to_owned())
        };
        self.recorder = Some(pp_record::Recorder::new(pp_record::RideMeta {
            started_at: std::time::SystemTime::now(),
            course_name: self.ride.name().to_owned(),
            rider_mass_kg: rider.rider_mass_kg,
            bike_mass_kg: rider.bike_mass_kg,
            ftp_w: rider.ftp_w,
            trainer_name,
            game_version: env!("CARGO_PKG_VERSION").to_owned(),
            utc_offset_s: self.utc_offset_s,
        }));
    }

    fn record_sample(&mut self, frame: &Telemetry) {
        if self.phase != RidePhase::Riding || self.recorder.is_none() {
            return;
        }
        let readout = self.readout();
        let Some(recorder) = self.recorder.as_mut() else {
            return;
        };
        recorder.push(pp_record::RideSample {
            elapsed_s: frame.elapsed_s,
            power_w: readout.power_w,
            cadence_rpm: readout.cadence_rpm,
            heart_rate_bpm: readout.heart_rate_bpm.map(u16::from),
            speed_mps: frame.speed_mps,
            distance_m: frame.distance_m,
            altitude_m: frame.elevation_m,
            grade_pct: frame.grade_pct,
            lap: frame.lap,
        });
    }

    fn save_ride(&mut self) {
        let Some(recorder) = self.recorder.take() else {
            return;
        };
        let Some(dir) = self.resolved_rides_dir() else {
            return;
        };
        match recorder.finish().write(&dir) {
            Ok(pp_record::WriteOutcome::Written(path)) => {
                eprintln!("pp-session: ride {}", path.display());
                self.last_saved_ride = Some(path.clone());
                let course_name = self.ride.name().to_owned();
                self.group
                    .maybe_auto_upload(&path, self.settings.strava_auto_upload, &course_name);
                self.events.push(RideEvent::RideSaved { path });
            }
            Ok(pp_record::WriteOutcome::Skipped(reason)) => {
                let reason = match reason {
                    pp_record::SkipReason::TooShort { .. }
                    | pp_record::SkipReason::TooShortDistance { .. } => {
                        "Ride too short to save".to_owned()
                    }
                };
                self.events.push(RideEvent::RideNotSaved { reason });
            }
            Err(err) => {
                self.events.push(RideEvent::RideNotSaved {
                    reason: format!("Could not save the ride: {err}"),
                });
            }
        }
    }

    fn send_flat_grade(&mut self) {
        if !self.using_trainer || !self.controlling_trainer() {
            return;
        }
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        let _ = trainer.send(TrainerCommand::SetGrade { grade_pct: 0.0 });
        self.last_grade_sent = Some(0.0);
        let _ = trainer.send(TrainerCommand::SetRoadFeel {
            surface: RoadSurface::Smooth,
        });
    }

    fn send_road_feel(&mut self) {
        if self.using_trainer && !self.controlling_trainer() {
            return;
        }
        if !self.using_trainer {
            return;
        }
        let connected = self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected));
        if !connected {
            return;
        }
        let distance_m = self.telemetry().lap_distance_m;
        let span = self
            .course()
            .and_then(|course| course.surface_at(distance_m));
        let surface = surface_under(self.play_state.lane(), span);
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        let _ = trainer.send(TrainerCommand::SetRoadFeel { surface });
    }

    fn trainer_mode(&self) -> SessionMode {
        if self.settings.control_trainer {
            SessionMode::Control
        } else {
            SessionMode::ReadOnly
        }
    }

    fn resistance_phrase(&self) -> &'static str {
        if self.controlling_trainer() {
            "resistance follows the road"
        } else if self.control_refused() {
            "reports power only and cannot change resistance"
        } else {
            "reading only"
        }
    }

    /// Drop the open trainer and spawn another in the current control mode.
    ///
    /// A trainer the rider had asked to use is connected again. Power stays
    /// on that trainer (0 W until the new link is up) so the keyboard target
    /// does not take over during the swap.
    fn reopen_trainer_for_mode(&mut self) {
        let reconnect = if self.want_trainer || self.using_trainer || self.saw_connected {
            self.requested_id
                .clone()
                .or_else(|| self.settings.last_trainer_id.clone())
        } else {
            None
        };
        let had_trainer = self.trainer.is_some();
        if let Some(trainer) = self.trainer.take() {
            self.defer_drop(trainer);
        }
        if !had_trainer {
            return;
        }
        self.switching_mode = reconnect.is_some();
        self.start_scan();
        let Some(id) = reconnect else {
            return;
        };
        self.requested_id = Some(id.clone());
        self.want_trainer = true;
        self.using_trainer = true;
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        match trainer.connect(&id) {
            Ok(()) => self.connect_error = None,
            Err(err) => self.connect_error = Some(err.to_string()),
        }
    }

    fn dashboard_endpoint(&self) -> Option<SocketAddr> {
        if !self.settings.dashboard_enabled {
            return None;
        }
        let port = self
            .dashboard_port_override
            .unwrap_or(self.settings.dashboard_port);
        Some(SocketAddr::new(self.dashboard_host, port))
    }

    fn restart_dashboard(&mut self) {
        self.stop_dashboard();
        self.start_dashboard();
    }

    fn stop_dashboard(&mut self) {
        let server = {
            let mut dash = lock_dash(&self.dash);
            dash.phase = DashboardRun::Off;
            dash.error = None;
            if let Some(pending) = dash.current.take() {
                pending.cancel.store(true, Ordering::SeqCst);
                dash.retired.push(pending);
            }
            dash.server.take()
        };
        if let Some(server) = server {
            self.defer_drop(server);
        }
    }

    fn start_dashboard(&mut self) {
        self.stop_dashboard();
        let Some(addr) = self.dashboard_endpoint() else {
            return;
        };
        let course = self.dashboard_profile();
        let opener = Arc::clone(&self.opener);
        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_thread = Arc::clone(&cancel);
        let (tx, rx) = mpsc::channel();
        let spawned = std::thread::Builder::new()
            .name("pp-session-dash".to_owned())
            .spawn(move || {
                let result = opener.open(addr, course);
                if cancel_thread.load(Ordering::SeqCst) {
                    drop(result);
                    let _ = tx.send(DashMsg::Cancelled);
                    return;
                }
                let message = match result {
                    Ok(server) => DashMsg::Ready(server),
                    Err(err) => DashMsg::Failed(err),
                };
                let _ = tx.send(message);
            });
        let mut dash = lock_dash(&self.dash);
        match spawned {
            Ok(handle) => {
                dash.phase = DashboardRun::Starting;
                dash.error = None;
                dash.current = Some(PendingDash {
                    rx,
                    handle: Some(handle),
                    cancel,
                });
            }
            Err(err) => {
                dash.phase = DashboardRun::Failed;
                dash.error = Some(format!("could not start the dashboard thread: {err}"));
            }
        }
    }

    fn push_dashboard_course(&self) {
        let profile = self.dashboard_profile();
        let mut dash = lock_dash(&self.dash);
        if dash.phase == DashboardRun::Running {
            if let Some(server) = dash.server.as_ref() {
                server.set_course(profile);
            } else {
                dash.pending_course = Some(profile);
                return;
            }
            dash.pending_course = None;
        } else {
            dash.pending_course = Some(profile);
        }
    }

    fn publish_dashboard(&self, telemetry: Telemetry) {
        self.poll_dashboard();
        let status = self.cast_status();
        let mut dash = lock_dash(&self.dash);
        if dash.phase == DashboardRun::Running {
            let pending = dash.pending_course.take();
            if let Some(server) = &dash.server {
                if let Some(profile) = pending {
                    server.set_course(profile);
                }
                server.publish(telemetry);
                server.publish_status(status);
            }
        }
    }

    fn cast_status(&self) -> pp_cast::RideStatus {
        let trainer = self.using_trainer;
        let frame = self.ride.telemetry();
        let view = self
            .play_state
            .view(self.effective_arcade(), self.settings.ghost, &frame);
        let draft = self.draft_saving(&self.player_input(&frame, frame.power_w));
        let link = match self.link_phase() {
            LinkPhase::Searching | LinkPhase::Connecting => pp_cast::LinkPhase::Searching,
            LinkPhase::Connected => pp_cast::LinkPhase::Connected,
            LinkPhase::Reconnecting => pp_cast::LinkPhase::Reconnecting,
            LinkPhase::Idle | LinkPhase::Failed => pp_cast::LinkPhase::Unknown,
        };
        pp_cast::RideStatus {
            ftp_w: Some(self.settings.ftp_w),
            source: if trainer {
                pp_cast::RideSource::Trainer
            } else {
                pp_cast::RideSource::Simulated
            },
            trainer_name: trainer.then(|| self.trainer_name()).flatten(),
            link: if trainer {
                link
            } else {
                pp_cast::LinkPhase::Unknown
            },
            resistance: trainer.then(|| match self.resistance_mode() {
                ResistanceMode::Controlled => pp_cast::ResistanceMode::Controlled,
                ResistanceMode::ReadingOnly => pp_cast::ResistanceMode::ReadingOnly,
            }),
            power_3s_w: self.power.average_3s(self.clock_s),
            workout: self.cast_workout(),
            segment: view.active_segment.as_ref().map(cast_segment),
            draft_saving_pct: (draft > 0).then_some(draft),
            fish_collected: optional_arcade_count(self.effective_arcade(), view.fish_count),
            fish_combo: optional_arcade_count(self.effective_arcade(), view.combo),
            active_powerup: view.powerup_active.map(|power| pp_cast::PowerupStatus {
                name: power.kind.to_string(),
                remaining_s: power.remaining_s.max(0.0),
            }),
            course_reversed: self.settings.course_reversed,
        }
    }

    fn cast_workout(&self) -> Option<pp_cast::WorkoutStatus> {
        let view = self.group.workout_view()?;
        let name = self.group.workout_name()?.to_owned();
        let span = view.total_elapsed_s + view.total_remaining_s;
        let progress = if span.is_finite() && span > 0.0 {
            (view.total_elapsed_s / span).clamp(0.0, 1.0)
        } else {
            0.0
        };
        Some(pp_cast::WorkoutStatus {
            name,
            block_label: view.label,
            target_w: rounded_watts(view.target_w),
            remaining_s: rounded_seconds(view.step_remaining_s),
            progress,
            erg_active: self.group.holding_erg(),
        })
    }

    fn poll_dashboard(&self) {
        let mut dash = lock_dash(&self.dash);
        reap_handles(&mut dash.drop_threads);
        let retired = std::mem::take(&mut dash.retired);
        let mut still = Vec::new();
        for pending in retired {
            match take_message(&pending.rx) {
                Inbox::Waiting => still.push(pending),
                Inbox::Message(message) => settle_pending(pending, message, false, &mut dash),
            }
        }
        dash.retired = still;
        if let Some(pending) = dash.current.take() {
            match take_message(&pending.rx) {
                Inbox::Waiting => dash.current = Some(pending),
                Inbox::Message(message) => settle_pending(pending, message, true, &mut dash),
            }
        }
    }

    fn rebuild_ride(&mut self) {
        self.cast_grades.clear();
        let reversed = if matches!(self.choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        if let Ok(road) = course_sel::build_road(&self.choice, reversed, &self.custom_routes) {
            self.endless_route = endless_route_from_road(&road);
            self.ride = ride_from_built(road, self.settings.rider_profile());
        }
    }

    fn dashboard_profile(&self) -> CourseProfile {
        if let Some(course) = self.ride.course() {
            cast_profile(course)
        } else {
            cast_profile_path(
                self.ride.path(),
                self.ride.name(),
                course_sel::ENDLESS_PREVIEW_M,
            )
        }
    }

    fn defer_drop(&mut self, value: impl Send + 'static) {
        self.reap_drops();
        // If the thread cannot be started, dropping the closure drops `value`
        // on this thread. That is the fallback when the process is out of threads.
        if let Ok(handle) = std::thread::Builder::new()
            .name("pp-session-drop".to_owned())
            .spawn(move || drop(value))
        {
            self.drop_threads.push(handle);
        }
    }

    fn reap_drops(&mut self) {
        let pending = std::mem::take(&mut self.drop_threads);
        for handle in pending {
            if handle.is_finished() {
                let _ = handle.join();
            } else {
                self.drop_threads.push(handle);
            }
        }
    }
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
            dash.phase = DashboardRun::Off;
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

trait DashboardHost: Send {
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
}

trait DashboardOpener: Send + Sync {
    fn open(
        &self,
        bind: SocketAddr,
        course: CourseProfile,
    ) -> Result<Box<dyn DashboardHost>, String>;
}

struct CastOpener;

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

struct DashState {
    phase: DashboardRun,
    error: Option<String>,
    server: Option<Box<dyn DashboardHost>>,
    pending_course: Option<CourseProfile>,
    current: Option<PendingDash>,
    retired: Vec<PendingDash>,
    drop_threads: Vec<JoinHandle<()>>,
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

struct PendingDash {
    rx: Receiver<DashMsg>,
    handle: Option<JoinHandle<()>>,
    cancel: Arc<AtomicBool>,
}

enum DashMsg {
    Ready(Box<dyn DashboardHost>),
    Failed(String),
    Cancelled,
}

enum Inbox {
    Waiting,
    Message(DashMsg),
}

fn lock_dash(mutex: &Mutex<DashState>) -> MutexGuard<'_, DashState> {
    mutex.lock().unwrap_or_else(|err| err.into_inner())
}

fn take_message(rx: &Receiver<DashMsg>) -> Inbox {
    match rx.try_recv() {
        Ok(message) => Inbox::Message(message),
        Err(TryRecvError::Empty) => Inbox::Waiting,
        Err(TryRecvError::Disconnected) => Inbox::Message(DashMsg::Failed(
            "dashboard thread stopped before it was listening".to_owned(),
        )),
    }
}

fn settle_pending(mut pending: PendingDash, message: DashMsg, install: bool, dash: &mut DashState) {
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

fn spawn_drop(value: impl Send + 'static) -> Option<JoinHandle<()>> {
    std::thread::Builder::new()
        .name("pp-session-drop".to_owned())
        .spawn(move || drop(value))
        .ok()
}

fn reap_handles(handles: &mut Vec<JoinHandle<()>>) {
    let pending = std::mem::take(handles);
    for handle in pending {
        if handle.is_finished() {
            let _ = handle.join();
        } else {
            handles.push(handle);
        }
    }
}

fn handles_of(mut pending: PendingDash, dash: &mut DashState) {
    drop(pending.rx);
    if let Some(handle) = pending.handle.take() {
        dash.drop_threads.push(handle);
    }
}

fn accepted_dt(dt_s: f64) -> f64 {
    if dt_s.is_finite() && dt_s > 0.0 {
        dt_s.min(pp_course::MAX_DT_S)
    } else {
        0.0
    }
}

fn endless_route_from_road(road: &BuiltRoad) -> Option<std::sync::Arc<pp_routegen::EndlessRoute>> {
    match road {
        BuiltRoad::Endless { route, .. } => Some(std::sync::Arc::clone(route)),
        BuiltRoad::Course(_) => None,
    }
}

fn grade_extremes(course: &Course) -> (f32, f32) {
    let length = course.length_m();
    if length <= 0.0 {
        return (0.0, 0.0);
    }
    let mut up = f32::MIN;
    let mut down = f32::MAX;
    let mut distance = 0.0;
    while distance <= length {
        let grade = course.grade_pct_at(distance);
        up = up.max(grade);
        down = down.min(grade);
        distance += 1.0;
    }
    (up, down)
}

fn grade_extremes_road(road: &BuiltRoad) -> (f32, f32) {
    match road {
        BuiltRoad::Course(course) => grade_extremes(course.as_ref()),
        BuiltRoad::Endless { route, .. } => {
            grade_extremes_path(route.as_ref(), course_sel::ENDLESS_PREVIEW_M)
        }
    }
}

fn grade_extremes_path(path: &dyn PathSample, length_m: f64) -> (f32, f32) {
    if !length_m.is_finite() || length_m <= 0.0 {
        return (0.0, 0.0);
    }
    let mut up = f32::MIN;
    let mut down = f32::MAX;
    let mut distance = 0.0;
    while distance <= length_m {
        let grade = path.grade_pct_at(distance) as f32;
        up = up.max(grade);
        down = down.min(grade);
        distance += 1.0;
    }
    (up, down)
}

fn ride_from_built(road: BuiltRoad, rider: pp_core::RiderProfile) -> Ride {
    match road {
        BuiltRoad::Course(course) => Ride::new(*course, rider),
        BuiltRoad::Endless { route, name, meta } => {
            Ride::on_path_at(route, name, meta, rider, course_sel::ENDLESS_START_M)
        }
    }
}

fn cast_profile_path(path: &dyn PathSample, name: &str, length_m: f64) -> CourseProfile {
    let step = DASHBOARD_PROFILE_STEP_M;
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

fn adapter_failure(reason: &str) -> bool {
    let reason = reason.to_ascii_lowercase();
    reason.contains("adapter") || reason.contains("bluetooth") || reason.contains("not available")
}

fn rssi_rank(rssi_dbm: Option<i16>) -> i16 {
    rssi_dbm.unwrap_or(i16::MIN)
}

fn zero_power() -> TrainerSample {
    TrainerSample {
        power_w: Some(0),
        ..TrainerSample::default()
    }
}

fn device_matches(device: &DiscoveredTrainer, id: &str) -> bool {
    let needle = id.to_ascii_lowercase();
    device.id.eq_ignore_ascii_case(id) || device.name.to_ascii_lowercase().contains(&needle)
}

fn append_warning(line: String, warning: Option<String>) -> String {
    match warning {
        Some(warning) if !warning.is_empty() => format!("{line} ({warning})"),
        _ => line,
    }
}

fn cast_segment(segment: &crate::play::ActiveSegment) -> pp_cast::SegmentStatus {
    pp_cast::SegmentStatus {
        name: segment.name.clone(),
        elapsed_s: finite_f32(segment.elapsed_s),
        progress: segment.fraction.clamp(0.0, 1.0),
        delta_s: segment.split_s.map(|seconds| finite_f32(-seconds)),
    }
}

fn optional_arcade_count(arcade: bool, count: u32) -> Option<u32> {
    (arcade && count > 0).then_some(count)
}

fn finite_f32(value: f64) -> f32 {
    if value.is_finite() { value as f32 } else { 0.0 }
}

fn rounded_watts(watts: Option<f32>) -> u16 {
    let Some(watts) = watts else {
        return 0;
    };
    if !watts.is_finite() || watts <= 0.0 {
        return 0;
    }
    let rounded = watts.round();
    if rounded >= f32::from(u16::MAX) {
        u16::MAX
    } else {
        rounded as u16
    }
}

fn rounded_seconds(seconds: f32) -> u32 {
    if !seconds.is_finite() || seconds <= 0.0 {
        return 0;
    }
    let rounded = seconds.round();
    if rounded >= 4_294_967_295.0 {
        u32::MAX
    } else {
        rounded as u32
    }
}

fn local_unix_now(offset_s: i32) -> i64 {
    let unix = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs())
        .unwrap_or(0);
    i64::try_from(unix)
        .unwrap_or(i64::MAX)
        .saturating_add(i64::from(offset_s))
        .max(0)
}

fn cast_profile(course: &Course) -> CourseProfile {
    CourseProfile {
        name: course.name().to_owned(),
        length_m: course.length_m(),
        points: course
            .profile(DASHBOARD_PROFILE_STEP_M)
            .into_iter()
            .map(|point| CastPoint {
                distance_m: point.distance_m,
                elevation_m: point.elevation_m,
            })
            .collect(),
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
}

#[cfg(test)]
impl Session {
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
