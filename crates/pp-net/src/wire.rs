//! Postcard bodies with a stable kind byte in front.
//!
//! Byte 0 is the kind (the numbers below, not postcard's enum order).
//! Byte 1 is [`PROTOCOL_VERSION`] for every kind, so a foreign build can be
//! refused before the body. The rest is a postcard struct, never a message
//! enum. Field order inside each struct is the wire order.

use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};

use crate::limits::{MAX_POWER_W, MAX_SPEED_CM_S};

/// Protocol version written into every message.
pub const PROTOCOL_VERSION: u8 = 1;

const KIND_HELLO: u8 = 1;
const KIND_WELCOME: u8 = 2;
const KIND_REFUSE: u8 = 3;
const KIND_ROSTER: u8 = 4;
const KIND_RULES: u8 = 5;
const KIND_COUNTDOWN: u8 = 6;
const KIND_STATE: u8 = 7;
const KIND_SNAPSHOT: u8 = 8;
const KIND_PING: u8 = 9;
const KIND_PONG: u8 = 10;
const KIND_FINISH: u8 = 11;
const KIND_RESULTS: u8 = 12;
const KIND_BYE: u8 = 13;
const KIND_BOT_ROSTER: u8 = 14;
const KIND_COURSE: u8 = 15;

/// Reliable ordered channel: hello through bye, plus the bot roster.
pub const CHANNEL_RELIABLE: u8 = 0;
/// Unreliable rider state and snapshots.
pub const CHANNEL_STATE: u8 = 1;
/// Unreliable clock ping and pong.
pub const CHANNEL_CLOCK: u8 = 2;

/// One decoded message.
#[derive(Debug, Clone, PartialEq)]
pub enum Message {
    /// Client introduces itself.
    Hello(Hello),
    /// Host accepts a client.
    Welcome(Welcome),
    /// Host rejects a client.
    Refuse(Refuse),
    /// Every human currently in the room.
    Roster(Roster),
    /// Shared rules. The host sends these only while gathering.
    Rules(Rules),
    /// Host clock time when the ride starts.
    Countdown(Countdown),
    /// One client's rider, at most ten times a second.
    State(RiderState),
    /// Host's copy of every rider and bot, ten times a second.
    Snapshot(Snapshot),
    /// Client clock sample.
    Ping(Ping),
    /// Host echo of a [`Ping`] plus the host clock.
    Pong(Pong),
    /// A rider crossed the finish on their own clock.
    Finish(Finish),
    /// Standings so far.
    Results(Results),
    /// Leaving on purpose. No body past the version byte.
    Bye,
    /// Host replaced the bot list.
    BotRoster(BotRoster),
    /// Host changed the course while still gathering.
    Course(CoursePayload),
}

/// Why the host will not take this client.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum RefuseReason {
    /// The two builds do not speak the same protocol.
    Version {
        /// This room's [`PROTOCOL_VERSION`].
        local: u8,
        /// The version byte on the message that was refused.
        remote: u8,
    },
    /// Sixteen humans are already in the room.
    Full,
    /// A race has left `Gathering`.
    RaceStarted,
    /// This peer was removed and cannot rejoin.
    Removed,
    /// Keyboard power is not allowed in this room.
    TrainersOnly,
    /// The host sent more route data than this build accepts.
    CourseTooLarge,
}

impl std::fmt::Display for RefuseReason {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Version { local, remote } => write!(
                f,
                "Protocol versions differ: this ride is {local}, the other side is {remote}."
            ),
            Self::Full => write!(f, "The ride is full."),
            Self::RaceStarted => write!(f, "That race has already started."),
            Self::Removed => write!(f, "The host removed you."),
            Self::TrainersOnly => write!(f, "This ride accepts trainers only."),
            Self::CourseTooLarge => {
                write!(f, "The course data is too large for this build to load.")
            }
        }
    }
}

/// Client greeting. The version byte is not in this struct.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Hello {
    /// Build string shown when versions differ.
    pub build: String,
    /// Display name.
    pub name: String,
    /// Rider preset id, such as `nils`.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Power comes from a trainer rather than the keyboard.
    pub real_trainer: bool,
    /// Rider id to reclaim after a drop or a host hand-over.
    pub previous_rider_id: Option<u8>,
}

/// Host answer to a [`Hello`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Welcome {
    /// Id assigned to this client. The host is always `1` on a fresh room.
    pub rider_id: u8,
    /// Rules in force.
    pub rules: Rules,
    /// Course the client should load.
    pub course: CoursePayload,
    /// Host ride clock at the moment of the welcome, in milliseconds.
    pub host_clock_ms: u32,
    /// Gathering, riding, or finished.
    pub ride_state: RideState,
    /// Humans already in the room, including this client and the host.
    pub roster: Roster,
    /// Finishes and dropouts recorded so far.
    pub results: Results,
    /// Host clock time of the start, when a countdown is live or the ride began.
    pub start_at_ms: Option<u32>,
}

/// Refusal. The [`RefuseReason`] sentence is what a menu shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Refuse {
    /// Why the client was refused.
    pub reason: RefuseReason,
}

impl std::fmt::Display for Refuse {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.reason.fmt(f)
    }
}

/// One human on the roster.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RiderInfo {
    /// Room id. `1` is the original host. Clients receive `2..=16`.
    pub rider_id: u8,
    /// Renet client id. The host uses [`HOST_PEER_ID`].
    pub peer_id: u64,
    /// Display name.
    pub name: String,
    /// Rider preset id.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Power comes from a trainer rather than the keyboard.
    pub real_trainer: bool,
}

/// The host has no renet client id. Roster entries for the host use this.
pub const HOST_PEER_ID: u64 = 0;

/// Every human in the room.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, Default)]
pub struct Roster {
    /// Host first or not; callers should not assume an order.
    pub riders: Vec<RiderInfo>,
}

/// Group ride or a race that closes at the start.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum RideMode {
    /// No winner. Late joiners start from the line.
    Ride,
    /// Joining closes once the ride leaves gathering.
    Race,
}

/// Where the shared ride is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum RideState {
    /// On the line, waiting for the host to start.
    Gathering,
    /// Countdown has elapsed. The bikes are released.
    Riding,
    /// The host has closed the ride.
    Finished,
}

/// Shared rules. Fish, workouts, and draft are not simulated here.
///
/// Field order is the postcard body.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Rules {
    /// Ride or race.
    pub mode: RideMode,
    /// Lap count. `0` means no lap limit.
    pub laps: u8,
    /// How many bots the host intends to run. The bot bodies arrive separately.
    pub bot_count: u8,
    /// Fish are allowed. Each rider still collects their own.
    pub fish: bool,
    /// Powerups are allowed. They never change a rider's watts.
    pub powerups: bool,
    /// Keyboard power may not enter.
    pub trainers_only: bool,
    /// Time of day. The host resolves `auto` before sending.
    pub time_of_day: String,
    /// Weather name.
    pub weather: String,
}

impl Rules {
    /// A group ride with nothing extra turned on.
    pub fn ride() -> Self {
        Self {
            mode: RideMode::Ride,
            laps: 0,
            bot_count: 0,
            fish: false,
            powerups: false,
            trainers_only: false,
            time_of_day: "auto".to_owned(),
            weather: "clear".to_owned(),
        }
    }
}

/// Which course the host is running.
///
/// Variant order is the postcard discriminant. Do not reorder it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum CourseOffer {
    /// The built-in Penguin Pass route.
    PenguinPass,
    /// The built-in Lonely Road route.
    LonelyRoad,
    /// A route file that exists on the host.
    Custom {
        /// Route id, the folder name under `routes/`.
        id: String,
    },
    /// A seeded route. The JSON is still sent, so the client need not regenerate it.
    Generated {
        /// Terrain name from the generator.
        terrain: String,
        /// Length in whole kilometres.
        distance_km: u16,
        /// Generator seed.
        seed: u64,
    },
}

/// Course carried inside [`Welcome`].
///
/// This crate does not depend on session or course types. The client builds
/// a road from `route_json` when the fingerprint does not match locally.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CoursePayload {
    /// Built-in, custom, or generated.
    pub offer: CourseOffer,
    /// The host flipped the route.
    pub reversed: bool,
    /// Route JSON. Large enough for the published courses and an 8 KiB test.
    pub route_json: String,
    /// FNV-1a fingerprint of the route the host is riding.
    pub fingerprint: u64,
    /// Short label for lists, such as `Desert 10 km`.
    pub label: String,
}

/// Start time on the host clock.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Countdown {
    /// Host ride clock, in milliseconds, when `Gathering` becomes `Riding`.
    pub start_at_ms: u32,
}

/// Packed look and motion for one rider.
///
/// Quantities use [`RiderState::from_quantities`]. The integer fields are the
/// wire. Field order is the postcard body.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct RiderState {
    /// Wraps. A newer value wins when the forward distance is `1..=32767`.
    pub seq: u16,
    /// Host ride clock when this sample was taken, in milliseconds.
    pub clock_ms: u32,
    /// Odometer from the start line, in centimetres.
    pub distance_cm: u32,
    /// Speed in centimetres per second.
    pub speed_cm_s: u16,
    /// Power in watts.
    pub power_w: u16,
    /// Cadence in revolutions per minute.
    pub cadence_rpm: u8,
    /// Heart rate in beats per minute. `0` means not shared.
    pub heart_bpm: u8,
    /// Lane slot times 16. Slot `0.0..=8.0` packs to `0..=128`.
    pub lane_q: u8,
    /// Flag bits. See [`RiderFlags`].
    pub flags: u8,
}

/// Inputs before they are packed into a [`RiderState`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RiderQuantities {
    /// Sequence number.
    pub seq: u16,
    /// Host clock in milliseconds.
    pub clock_ms: u32,
    /// Odometer in metres.
    pub distance_m: f64,
    /// Speed in metres per second.
    pub speed_mps: f32,
    /// Power in watts. Rounded, then saturated.
    pub power_w: f32,
    /// Cadence in revolutions per minute.
    pub cadence_rpm: f32,
    /// Heart rate. `0` means not shared. Non-finite or negative becomes `0`.
    pub heart_bpm: f32,
    /// Lane slot, `0.0..=8.0`.
    pub slot: f32,
    /// Look flags.
    pub flags: RiderFlags,
}

/// Bits in [`RiderState::flags`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct RiderFlags {
    /// Out of the saddle.
    pub standing: bool,
    /// Not pedalling.
    pub coasting: bool,
    /// A powerup is changing this rider's mass or drag.
    pub powerup: bool,
    /// This rider has finished.
    pub finished: bool,
    /// The trainer link is down. Power is 0 W and others see them coast.
    pub trainer_down: bool,
}

impl RiderFlags {
    /// Bit 0.
    pub const STANDING: u8 = 1 << 0;
    /// Bit 1.
    pub const COASTING: u8 = 1 << 1;
    /// Bit 2.
    pub const POWERUP: u8 = 1 << 2;
    /// Bit 3.
    pub const FINISHED: u8 = 1 << 3;
    /// Bit 4.
    pub const TRAINER_DOWN: u8 = 1 << 4;

    /// Pack the five bits. Higher bits are left clear.
    pub fn pack(self) -> u8 {
        let mut bits = 0;
        if self.standing {
            bits |= Self::STANDING;
        }
        if self.coasting {
            bits |= Self::COASTING;
        }
        if self.powerup {
            bits |= Self::POWERUP;
        }
        if self.finished {
            bits |= Self::FINISHED;
        }
        if self.trainer_down {
            bits |= Self::TRAINER_DOWN;
        }
        bits
    }

    /// Unpack the five bits. Unknown bits are ignored.
    pub fn unpack(bits: u8) -> Self {
        Self {
            standing: bits & Self::STANDING != 0,
            coasting: bits & Self::COASTING != 0,
            powerup: bits & Self::POWERUP != 0,
            finished: bits & Self::FINISHED != 0,
            trainer_down: bits & Self::TRAINER_DOWN != 0,
        }
    }
}

impl RiderState {
    /// Quantize with rounding and saturate into the integer fields.
    ///
    /// Non-finite or negative distance, speed, power, cadence, heart, and
    /// slot become zero. Slot stops at `8.0` (`lane_q` 128).
    pub fn from_quantities(q: RiderQuantities) -> Self {
        Self {
            seq: q.seq,
            clock_ms: q.clock_ms,
            distance_cm: quantize_cm(q.distance_m),
            speed_cm_s: quantize_cm_s(q.speed_mps),
            power_w: quantize_watts(q.power_w),
            cadence_rpm: quantize_u8(q.cadence_rpm),
            heart_bpm: quantize_u8(q.heart_bpm),
            lane_q: quantize_lane(q.slot),
            flags: q.flags.pack(),
        }
    }

    /// Odometer in metres.
    pub fn distance_m(self) -> f64 {
        f64::from(self.distance_cm) / 100.0
    }

    /// Speed in metres per second.
    pub fn speed_mps(self) -> f32 {
        f32::from(self.speed_cm_s) / 100.0
    }

    /// Power in watts.
    pub fn power_watts(self) -> u16 {
        self.power_w
    }

    /// Cadence in revolutions per minute.
    pub fn cadence(self) -> u8 {
        self.cadence_rpm
    }

    /// Heart rate in beats per minute. `0` means not shared.
    pub fn heart(self) -> u8 {
        self.heart_bpm
    }

    /// Lane slot, `lane_q / 16`.
    pub fn slot(self) -> f32 {
        f32::from(self.lane_q) / 16.0
    }

    /// Unpacked flag bits.
    pub fn rider_flags(self) -> RiderFlags {
        RiderFlags::unpack(self.flags)
    }
}

fn quantize_cm(metres: f64) -> u32 {
    if !metres.is_finite() || metres <= 0.0 {
        return 0;
    }
    let cm = (metres * 100.0).round();
    if cm >= f64::from(u32::MAX) {
        u32::MAX
    } else {
        cm as u32
    }
}

fn quantize_cm_s(speed_mps: f32) -> u16 {
    if !speed_mps.is_finite() || speed_mps <= 0.0 {
        return 0;
    }
    let cm = (speed_mps * 100.0).round();
    if cm >= f32::from(u16::MAX) {
        u16::MAX
    } else {
        cm as u16
    }
}

fn quantize_watts(power_w: f32) -> u16 {
    if !power_w.is_finite() || power_w <= 0.0 {
        return 0;
    }
    let watts = power_w.round();
    if watts >= f32::from(u16::MAX) {
        u16::MAX
    } else {
        watts as u16
    }
}

fn quantize_u8(value: f32) -> u8 {
    if !value.is_finite() || value <= 0.0 {
        return 0;
    }
    let rounded = value.round();
    if rounded >= f32::from(u8::MAX) {
        u8::MAX
    } else {
        rounded as u8
    }
}

fn quantize_lane(slot: f32) -> u8 {
    if !slot.is_finite() || slot <= 0.0 {
        return 0;
    }
    let q = (slot * 16.0).round();
    if q >= 128.0 { 128 } else { q as u8 }
}

/// A `seq` is newer when the forward distance on the `u16` ring is `1..=32767`.
pub(crate) fn seq_is_newer(prev: u16, next: u16) -> bool {
    let forward = next.wrapping_sub(prev);
    (1..32_768).contains(&forward)
}

/// Host range check. The first sample skips the distance-advance test.
///
/// A sample is dropped, not disconnected, when power, speed, or lane is past
/// the cap, or when the distance gain since `prev` implies a faster speed
/// than [`MAX_SPEED_CM_S`].
/// Sanitise a display string for the wire.
pub(crate) fn sanitise_name(raw: &str) -> String {
    sanitise_field(raw, crate::limits::MAX_NAME_CHARS, "Rider")
}

/// Sanitise a preset or kit id.
pub(crate) fn sanitise_id(raw: &str) -> String {
    sanitise_field(raw, crate::limits::MAX_ID_CHARS, "default")
}

fn sanitise_field(raw: &str, max_chars: usize, empty_default: &str) -> String {
    let trimmed = raw.trim();
    let cleaned: String = trimmed.chars().filter(|ch| !ch.is_control()).collect();
    let mut out: String = cleaned.chars().take(max_chars).collect();
    if out.is_empty() {
        out = empty_default.to_owned();
    }
    out
}

/// True when `route_json` is within the wire limit.
pub(crate) fn route_json_ok(json: &str) -> bool {
    json.len() <= crate::limits::MAX_ROUTE_JSON_BYTES
}

pub(crate) fn clamp_power(mut state: RiderState) -> RiderState {
    if state.power_w > MAX_POWER_W {
        state.power_w = MAX_POWER_W;
    }
    state
}

pub(crate) fn physics_ok(prev: Option<&RiderState>, next: &RiderState) -> bool {
    if next.speed_cm_s > MAX_SPEED_CM_S || next.lane_q > 128 {
        return false;
    }
    let Some(prev) = prev else {
        return true;
    };
    if next.distance_cm <= prev.distance_cm {
        return true;
    }
    let dt_ms = next.clock_ms.wrapping_sub(prev.clock_ms);
    // A small step backwards on the clock is a huge wrapping delta.
    if dt_ms > 1_000_000_000 {
        return false;
    }
    let gained = u64::from(next.distance_cm - prev.distance_cm);
    let allowed = u64::from(MAX_SPEED_CM_S) * u64::from(dt_ms) / 1_000;
    gained <= allowed.saturating_add(1)
}

/// One rider inside a [`Snapshot`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct SnapshotEntry {
    /// Human or bot id.
    pub rider_id: u8,
    /// Motion. Bot entries carry motion only; the description is on [`BotRoster`].
    pub state: RiderState,
}

/// Host broadcast of every rider it currently has a state for.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Snapshot {
    /// Host ride clock when the snapshot was built, in milliseconds.
    pub host_clock_ms: u32,
    /// Humans and bots.
    pub entries: Vec<SnapshotEntry>,
}

/// Clock probe. `client_ms` is the sender's ticked clock.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Ping {
    /// Client ride clock when the ping was sent, in milliseconds.
    pub client_ms: u32,
}

/// Answer to a [`Ping`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Pong {
    /// The `client_ms` from the ping, echoed.
    pub client_ms: u32,
    /// Host ride clock when the pong was sent, in milliseconds.
    pub host_ms: u32,
}

/// A finisher's own clock and the average power they report.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Finish {
    /// Elapsed time from this rider's own start, in milliseconds.
    pub elapsed_ms: u32,
    /// Odometer at the finish, in centimetres.
    pub distance_cm: u32,
    /// Average power the finisher put in the message, in watts.
    pub avg_power_w: u16,
}

/// One row of the results table.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ResultRow {
    /// Rider id.
    pub rider_id: u8,
    /// Display name.
    pub name: String,
    /// Finish time. `None` means they dropped out.
    pub elapsed_ms: Option<u32>,
    /// Average power from the finish message, or `0` for a dropout with no finish.
    pub avg_power_w: u16,
}

/// Standings collected by the host.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Results {
    /// One row per finisher or noted dropout.
    pub rows: Vec<ResultRow>,
    /// Shared ride phase so clients learn when a race ends.
    pub ride_state: RideState,
}

impl Default for Results {
    fn default() -> Self {
        Self {
            rows: Vec::new(),
            ride_state: RideState::Gathering,
        }
    }
}

/// A bot the host is publishing. Motion for this id travels in snapshots.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BotDesc {
    /// Id. Must not collide with a human. Humans and bots together stay within 24.
    pub id: u8,
    /// Display name.
    pub name: String,
    /// Rider preset id.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Pace in watts per kilogram, when the bot is holding a pace.
    pub pace_wkg: Option<f32>,
}

/// The whole bot list. Sent when the descriptions change.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct BotRoster {
    /// Replacement list. An empty list clears the bots.
    pub bots: Vec<BotDesc>,
}

/// Failure to encode or decode a message.
#[derive(Debug, thiserror::Error, PartialEq, Eq)]
pub enum WireError {
    /// The buffer had no bytes.
    #[error("empty message")]
    Empty,
    /// The buffer ended before a whole message.
    #[error("truncated message")]
    Truncated,
    /// Byte 0 is not a kind this build knows.
    #[error("unknown message kind {0}")]
    UnknownKind(u8),
    /// Byte 1 was not [`PROTOCOL_VERSION`]. The message was not produced.
    #[error("protocol version {remote} is not {local}")]
    Version {
        /// This build's version.
        local: u8,
        /// The byte that was read.
        remote: u8,
    },
    /// Postcard rejected the body.
    #[error(transparent)]
    Postcard(#[from] postcard::Error),
}

/// Encode `message` with [`PROTOCOL_VERSION`] in byte 1.
pub fn encode(message: &Message) -> Result<Vec<u8>, WireError> {
    encode_with_version(message, PROTOCOL_VERSION)
}

pub(crate) fn encode_with_version(message: &Message, version: u8) -> Result<Vec<u8>, WireError> {
    let mut out = vec![kind_of(message), version];
    match message {
        Message::Bye => {}
        Message::Hello(body) => push_body(&mut out, body)?,
        Message::Welcome(body) => push_body(&mut out, body)?,
        Message::Refuse(body) => push_body(&mut out, body)?,
        Message::Roster(body) => push_body(&mut out, body)?,
        Message::Rules(body) => push_body(&mut out, body)?,
        Message::Countdown(body) => push_body(&mut out, body)?,
        Message::State(body) => push_body(&mut out, body)?,
        Message::Snapshot(body) => push_body(&mut out, body)?,
        Message::Ping(body) => push_body(&mut out, body)?,
        Message::Pong(body) => push_body(&mut out, body)?,
        Message::Finish(body) => push_body(&mut out, body)?,
        Message::Results(body) => push_body(&mut out, body)?,
        Message::BotRoster(body) => push_body(&mut out, body)?,
        Message::Course(body) => push_body(&mut out, body)?,
    }
    Ok(out)
}

fn push_body(out: &mut Vec<u8>, body: &impl Serialize) -> Result<(), WireError> {
    out.extend(postcard::to_allocvec(body)?);
    Ok(())
}

fn kind_of(message: &Message) -> u8 {
    match message {
        Message::Hello(_) => KIND_HELLO,
        Message::Welcome(_) => KIND_WELCOME,
        Message::Refuse(_) => KIND_REFUSE,
        Message::Roster(_) => KIND_ROSTER,
        Message::Rules(_) => KIND_RULES,
        Message::Countdown(_) => KIND_COUNTDOWN,
        Message::State(_) => KIND_STATE,
        Message::Snapshot(_) => KIND_SNAPSHOT,
        Message::Ping(_) => KIND_PING,
        Message::Pong(_) => KIND_PONG,
        Message::Finish(_) => KIND_FINISH,
        Message::Results(_) => KIND_RESULTS,
        Message::Bye => KIND_BYE,
        Message::BotRoster(_) => KIND_BOT_ROSTER,
        Message::Course(_) => KIND_COURSE,
    }
}

/// Channel a message belongs on.
pub(crate) fn channel_of(message: &Message) -> u8 {
    match message {
        Message::State(_) | Message::Snapshot(_) => CHANNEL_STATE,
        Message::Ping(_) | Message::Pong(_) => CHANNEL_CLOCK,
        _ => CHANNEL_RELIABLE,
    }
}

/// Decode one message. A wrong version is a [`WireError::Version`] and does
/// not produce a [`Message`].
pub fn decode(bytes: &[u8]) -> Result<Message, WireError> {
    if bytes.is_empty() {
        return Err(WireError::Empty);
    }
    if bytes.len() < 2 {
        return Err(WireError::Truncated);
    }
    let kind = bytes[0];
    let version = bytes[1];
    if version != PROTOCOL_VERSION {
        return Err(WireError::Version {
            local: PROTOCOL_VERSION,
            remote: version,
        });
    }
    let body = &bytes[2..];
    match kind {
        KIND_HELLO => Ok(Message::Hello(read_body(body)?)),
        KIND_WELCOME => Ok(Message::Welcome(read_body(body)?)),
        KIND_REFUSE => Ok(Message::Refuse(read_body(body)?)),
        KIND_ROSTER => Ok(Message::Roster(read_body(body)?)),
        KIND_RULES => Ok(Message::Rules(read_body(body)?)),
        KIND_COUNTDOWN => Ok(Message::Countdown(read_body(body)?)),
        KIND_STATE => Ok(Message::State(read_body(body)?)),
        KIND_SNAPSHOT => Ok(Message::Snapshot(read_body(body)?)),
        KIND_PING => Ok(Message::Ping(read_body(body)?)),
        KIND_PONG => Ok(Message::Pong(read_body(body)?)),
        KIND_FINISH => Ok(Message::Finish(read_body(body)?)),
        KIND_RESULTS => Ok(Message::Results(read_body(body)?)),
        KIND_BYE => {
            if body.is_empty() {
                Ok(Message::Bye)
            } else {
                Err(WireError::Truncated)
            }
        }
        KIND_BOT_ROSTER => Ok(Message::BotRoster(read_body(body)?)),
        KIND_COURSE => Ok(Message::Course(read_body(body)?)),
        other => Err(WireError::UnknownKind(other)),
    }
}

fn read_body<T: DeserializeOwned>(body: &[u8]) -> Result<T, WireError> {
    match postcard::from_bytes(body) {
        Ok(value) => Ok(value),
        Err(postcard::Error::DeserializeUnexpectedEnd) => Err(WireError::Truncated),
        Err(error) => Err(WireError::Postcard(error)),
    }
}
