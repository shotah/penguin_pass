//! FTMS session state machine.
//!
//! The machine is synchronous. Bluetooth I/O is someone else's job: this
//! module emits [`OutAction`]s and consumes [`InEvent`]s. The BlueZ thread
//! performs the actions. Tests perform them on [`tests::FakePeripheral`],
//! which answers control-point writes the way a trainer does.
//!
//! Time is a millisecond counter the caller passes in, so tests never sleep.

#[cfg(test)]
use pp_core::TrainerSample;
use pp_core::{RoadSurface, TrainerCommand};
use pp_ftms::{
    CSC_MEASUREMENT_UUID, CYCLING_POWER_MEASUREMENT_UUID, ControlPointRequest,
    ControlPointResponse, ControlResult, CscMeasurement, CyclingPowerMeasurement, FEC_NOTIFY_UUID,
    FITNESS_MACHINE_CONTROL_POINT_UUID, FITNESS_MACHINE_STATUS_UUID, FecChecksum, FecData,
    FecMessage, HEART_RATE_MEASUREMENT_UUID, HeartRateMeasurement, INDOOR_BIKE_DATA_UUID,
    IndoorBikeData, IndoorBikeSimulation, NeoRoadFeel, OPCODE_REQUEST_CONTROL,
    OPCODE_SET_INDOOR_BIKE_SIMULATION, OPCODE_SET_TARGET_POWER, OPCODE_START_OR_RESUME,
    TargetPower, TrackResistance, UserConfiguration, WAHOO_OP_SET_ERG_POWER,
    WAHOO_OP_SET_SIM_GRADE, WAHOO_OP_SET_SIM_PARAMETERS, WAHOO_OP_UNLOCK,
    WAHOO_TRAINER_CONTROL_UUID, WahooCommand, WahooResponse, WahooSimParameters,
    WheelRevolutionData, ZWIFT_HANDSHAKE, ZWIFT_TRAINER_NOTIFY_UUID, ZWIFT_TRAINER_RESPONSE_UUID,
    ZWIFT_VIRTUAL_GEAR_RATIOS, ZwiftHubCommand, ZwiftPhysical, ZwiftRidingData, ZwiftSimulation,
    crank_cadence_rpm, wheel_speed_kph,
};
use uuid::Uuid;

use crate::ConnectionState;
use crate::config::{SessionMode, TrainerConfig, duration_ms};
#[cfg(test)]
use crate::sample_is_fresh;
use crate::trace::{BleTrace, TraceRow, hex_bytes};

/// What the peripheral can do, after service discovery.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) struct DeviceProfile {
    pub indoor_bike: bool,
    pub cycling_power: bool,
    pub heart_rate: bool,
    pub control_point: bool,
    /// Tacx FE-C notify characteristic (`6e40fec2-…`).
    pub fec_notify: bool,
    /// Tacx FE-C write characteristic (`6e40fec3-…`).
    pub fec_write: bool,
    /// CSC Measurement (`0x2A5B`). Cadence fallback, and wheel speed when
    /// the packet carries wheel revolutions. Not a control path.
    pub csc: bool,
    /// Wahoo trainer control (`A026E005-…`), under Cycling Power.
    pub wahoo_control: bool,
    /// Zwift trainer notify (`00000002-19ca-…`).
    pub zwift_notify: bool,
    /// Zwift trainer write (`00000003-19ca-…`).
    pub zwift_write: bool,
    /// Zwift trainer response (`00000004-19ca-…`).
    pub zwift_response: bool,
}

/// Something that happened on the link, or a command from the game.
#[derive(Debug)]
pub(crate) enum InEvent {
    /// Service discovery finished.
    Ready(DeviceProfile),
    /// A notification or an indication.
    Value { uuid: Uuid, bytes: Vec<u8> },
    /// The link dropped.
    LinkLost,
    /// `connect` failed before the link was up.
    ConnectFailed { reason: String },
    /// A grade or power command from the game.
    Command(TrainerCommand),
    /// Rider or bike mass changed while the control session is up.
    SetMasses {
        rider_mass_kg: Option<f32>,
        bike_mass_kg: Option<f32>,
    },
    /// CSC wheel circumference changed in settings.
    SetWheelCircumference(f32),
}

/// Work the link owner must perform. Order is significant.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum OutAction {
    /// Enable notifications or indications on this characteristic.
    Subscribe(Uuid),
    /// Write the control point and wait for the response indication.
    WriteControl(Vec<u8>),
    /// Write one FE-C frame to the Tacx UART characteristic. No response is required.
    WriteFec(Vec<u8>),
    /// Write one Wahoo WCPS command and wait for the response indication.
    WriteWahoo(Vec<u8>),
    /// Write one Zwift trainer frame. No response is required.
    WriteZwift(Vec<u8>),
    /// Drop the current link.
    Disconnect,
    /// The backoff elapsed. Open the link again.
    Reconnect,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    Idle,
    Connecting,
    Handshaking,
    Ready,
    /// Control was refused. Stay on the link and do not take it back by force.
    Held,
    Backoff,
    Stopped,
}

/// Which write path the connected trainer accepts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ControlWire {
    None,
    Ftms,
    Fec,
    /// Legacy KICKR control, after FTMS and FE-C.
    Wahoo,
    /// Zwift trainer service, after FTMS, FE-C, and Wahoo.
    Zwift,
}

/// CSC may refresh cadence once primary cadence is this old.
///
/// The stamp is the last FTMS, Cycling Power, FE-C, or Zwift cadence, not the
/// CSC sample. CSC notifies about once a second, so it keeps updating while
/// the primary source is quiet and stays out of the way while that source is fresh.
const PRIMARY_CADENCE_STALE_MS: u64 = 2_500;

/// FE-C page 25 cadence above this is not a usable sample.
///
/// The wire value is a `u8` and only `0xFF` is the invalid sentinel. A Neo
/// standing-start trace (`target/traces/20261226-114933`) put **197 rpm** on
/// page 25 while the bike was stopped. 180 rpm is above a hard sprint and
/// below that spike.
const FEC_CADENCE_MAX_RPM: u8 = 180;

/// How long to wait for a trainer frame before the first FE-C write.
///
/// Notifications arrive several times a second. Waiting lets the first page
/// 55 and page 51 use the checksum the trainer itself just sent. After this,
/// with nothing received, the write uses the ANT XOR.
const FEC_CHECKSUM_HOLD_MS: u64 = 2_000;

#[derive(Debug, Clone, Copy)]
enum Pending {
    Grade(f32),
    Power(u16),
}

/// Last successful grade or target-power flush. Coalescing applies within a mode.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ControlFlushMode {
    Grade,
    Power,
}

struct Awaiting {
    opcode: u8,
    deadline_ms: u64,
}

#[derive(Clone, Copy)]
struct Stamp<T> {
    value: T,
    at_ms: u64,
}

#[derive(Clone, Copy, Default)]
struct Reading {
    speed_kph: Option<Stamp<f32>>,
    cadence_rpm: Option<Stamp<f32>>,
    power_w: Option<Stamp<u16>>,
    heart_rate_bpm: Option<Stamp<u8>>,
    distance_m: Option<Stamp<f64>>,
}

/// One fresh field, for the BlueZ thread to stamp with wall-clock time.
#[derive(Clone, Copy)]
pub(crate) struct FieldClock<T> {
    pub value: T,
    pub at_ms: u64,
}

/// Latest value of each measurement, with the engine clock it arrived on.
#[derive(Clone, Copy, Default)]
pub(crate) struct FieldClocks {
    pub speed_kph: Option<FieldClock<f32>>,
    pub cadence_rpm: Option<FieldClock<f32>>,
    pub power_w: Option<FieldClock<u16>>,
    pub heart_rate_bpm: Option<FieldClock<u8>>,
    pub distance_m: Option<FieldClock<f64>>,
}

/// Handshake, coalescing, and sample assembly for one trainer.
pub(crate) struct Engine {
    config: TrainerConfig,
    phase: Phase,
    state: ConnectionState,
    name: String,
    profile: Option<DeviceProfile>,
    reading: Reading,
    last_crank: Option<pp_ftms::CrankRevolutionData>,
    /// Crank counters from CSC Measurement. Separate from [`Self::last_crank`].
    last_csc_crank: Option<pp_ftms::CrankRevolutionData>,
    /// Wheel counters from CSC Measurement.
    last_csc_wheel: Option<WheelRevolutionData>,
    /// Accumulated CSC wheel distance, in metres, since the first wheel reading.
    csc_distance_m: f64,
    /// Engine time of the last usable CSC wheel speed.
    csc_speed_at_ms: Option<u64>,
    /// Engine time of the last cadence from the primary telemetry source.
    primary_cadence_at_ms: Option<u64>,
    /// Last Cycling Power cadence, including a stuck 0 while the second crank
    /// event has not arrived. Page 25 may fill only while this is missing or 0.
    cps_cadence_rpm: Option<f32>,
    /// Engine time of [`Self::cps_cadence_rpm`].
    cps_cadence_at_ms: Option<u64>,
    /// Engine time of the last plausible non-zero page 25 cadence fill.
    fec_cadence_at_ms: Option<u64>,
    pending: Option<Pending>,
    inflight: Option<Pending>,
    last_sent_grade: Option<f32>,
    last_sent_power: Option<u16>,
    rejected_grade: Option<f32>,
    rejected_power: Option<u16>,
    control_flush_mode: Option<ControlFlushMode>,
    last_command_ms: Option<u64>,
    awaiting: Option<Awaiting>,
    consecutive_timeouts: u8,
    recontrol_attempted: bool,
    warning: Option<String>,
    backoff: std::time::Duration,
    reconnect_at_ms: Option<u64>,
    reconnect_armed: bool,
    wire: ControlWire,
    /// `ftms`, `cps`, `fec`, or `zwift`. `none` until service discovery finishes.
    telemetry: &'static str,
    /// `ftms`, `fec`, `wahoo`, `zwift`, or `none`.
    control: &'static str,
    /// Checksum on the latest valid FE-C frame. `None` until one arrives.
    fec_checksum: Option<FecChecksum>,
    /// Page 55 is waiting for the checksum hold to lift.
    fec_user_pending: bool,
    /// Wahoo simulation parameters must be resent for a mass edit.
    wahoo_mass_pending: bool,
    /// Zwift hub physical command must be resent for a mass edit.
    zwift_physical_pending: bool,
    /// Engine time at which the hold ends if no frame has arrived.
    fec_hold_until_ms: Option<u64>,
    fec_checksum_noted: bool,
    fec_bad_noted: bool,
    trace: BleTrace,
    /// Short service ids for the connected-state trace row.
    services: String,
    mono_ms: u64,
    zwift_handshaked: bool,
    pending_gear: Option<u8>,
    last_sent_gear: Option<u8>,
    pending_surface: Option<RoadSurface>,
    last_sent_surface: Option<RoadSurface>,
}

impl Engine {
    pub(crate) fn new(config: TrainerConfig) -> Self {
        let backoff = config.reconnect_initial;
        Self {
            config,
            phase: Phase::Idle,
            state: ConnectionState::Disconnected,
            name: String::new(),
            profile: None,
            reading: Reading::default(),
            last_crank: None,
            last_csc_crank: None,
            last_csc_wheel: None,
            csc_distance_m: 0.0,
            csc_speed_at_ms: None,
            primary_cadence_at_ms: None,
            cps_cadence_rpm: None,
            cps_cadence_at_ms: None,
            fec_cadence_at_ms: None,
            pending: None,
            inflight: None,
            last_sent_grade: None,
            last_sent_power: None,
            rejected_grade: None,
            rejected_power: None,
            control_flush_mode: None,
            last_command_ms: None,
            awaiting: None,
            consecutive_timeouts: 0,
            recontrol_attempted: false,
            warning: None,
            backoff,
            reconnect_at_ms: None,
            reconnect_armed: false,
            wire: ControlWire::None,
            telemetry: "none",
            control: "none",
            fec_checksum: None,
            fec_user_pending: false,
            wahoo_mass_pending: false,
            zwift_physical_pending: false,
            fec_hold_until_ms: None,
            fec_checksum_noted: false,
            fec_bad_noted: false,
            trace: BleTrace::off(),
            services: String::new(),
            mono_ms: 0,
            zwift_handshaked: false,
            pending_gear: None,
            last_sent_gear: None,
            pending_surface: None,
            last_sent_surface: None,
        }
    }

    /// Zwift `0xFC82` virtual gear writes are available on this link.
    pub(crate) fn supports_virtual_shifting(&self) -> bool {
        self.phase == Phase::Ready
            && self
                .profile
                .as_ref()
                .is_some_and(|profile| profile.zwift_write)
    }

    /// Install a log opened by the caller.
    ///
    /// [`BleTrace::from_env`] is the spawn path. Tests pass [`BleTrace::open`]
    /// and do not read the environment.
    pub(crate) fn set_trace_log(&mut self, trace: BleTrace) {
        self.trace = trace;
    }

    /// `ftms`, `cps`, `fec`, or `zwift` once a data characteristic has been chosen.
    pub(crate) fn telemetry_label(&self) -> &'static str {
        self.telemetry
    }

    /// `ftms`, `fec`, `wahoo`, `zwift`, or `none`, matching the write path taken.
    pub(crate) fn control_label(&self) -> &'static str {
        self.control
    }

    pub(crate) fn state(&self) -> ConnectionState {
        self.state.clone()
    }

    pub(crate) fn name(&self) -> &str {
        &self.name
    }

    /// The sample built from fields that are still inside the staleness window.
    #[cfg(test)]
    pub(crate) fn sample(&self, now_ms: u64) -> Option<TrainerSample> {
        self.assemble(now_ms)
    }

    /// Each measurement with the engine time it last arrived.
    pub(crate) fn fields(&self) -> FieldClocks {
        FieldClocks {
            speed_kph: clock(self.reading.speed_kph),
            cadence_rpm: clock(self.reading.cadence_rpm),
            power_w: clock(self.reading.power_w),
            heart_rate_bpm: clock(self.reading.heart_rate_bpm),
            distance_m: clock(self.reading.distance_m),
        }
    }

    /// No control-point write is waiting and no command is queued.
    pub(crate) fn control_settled(&self) -> bool {
        self.awaiting.is_none()
            && self.pending.is_none()
            && self.pending_gear.is_none()
            && self.pending_surface.is_none()
    }

    /// The most recent non-fatal control-point problem, if any.
    pub(crate) fn warning(&self) -> Option<&str> {
        self.warning.as_deref()
    }

    /// Short GATT service ids, copied into the connected-state trace row.
    pub(crate) fn set_services(&mut self, services: &str) {
        self.services = services.to_string();
    }

    /// Begin a connection attempt. Clears the previous sample and crank memory.
    pub(crate) fn start_connect(&mut self, now_ms: u64, name: impl Into<String>) {
        let resumed = self.phase == Phase::Connecting;
        self.mono_ms = now_ms;
        self.name = name.into();
        self.phase = Phase::Connecting;
        self.state = ConnectionState::Connecting;
        self.profile = None;
        self.reading = Reading::default();
        self.last_crank = None;
        self.last_csc_crank = None;
        self.last_csc_wheel = None;
        self.csc_distance_m = 0.0;
        self.csc_speed_at_ms = None;
        self.primary_cadence_at_ms = None;
        self.cps_cadence_rpm = None;
        self.cps_cadence_at_ms = None;
        self.fec_cadence_at_ms = None;
        self.pending = None;
        self.inflight = None;
        self.last_sent_grade = None;
        self.last_sent_power = None;
        self.rejected_grade = None;
        self.rejected_power = None;
        self.control_flush_mode = None;
        self.last_command_ms = None;
        self.awaiting = None;
        self.consecutive_timeouts = 0;
        self.recontrol_attempted = false;
        self.warning = None;
        self.reconnect_armed = false;
        self.wire = ControlWire::None;
        self.telemetry = "none";
        self.control = "none";
        self.fec_checksum = None;
        self.fec_user_pending = false;
        self.wahoo_mass_pending = false;
        self.zwift_physical_pending = false;
        self.fec_hold_until_ms = None;
        self.fec_checksum_noted = false;
        self.fec_bad_noted = false;
        self.zwift_handshaked = false;
        self.pending_gear = None;
        self.last_sent_gear = None;
        self.pending_surface = None;
        self.last_sent_surface = None;
        if !resumed {
            self.trace_state("connecting");
        }
    }

    /// Forget the link. Used when the owner is shutting down.
    ///
    /// On an FE-C, Wahoo, or Zwift control session this first queues a 0%
    /// grade, the same release the game asks for when a ride ends. Read-only
    /// mode and the FTMS path return no write: FTMS grade 0 is the caller's
    /// [`pp_core::TrainerCommand::SetGrade`].
    pub(crate) fn stop(&mut self) -> Vec<OutAction> {
        let mut release = self.take_user_config();
        release.extend(self.release_flat());
        self.phase = Phase::Stopped;
        self.awaiting = None;
        self.reconnect_armed = false;
        self.pending = None;
        self.pending_surface = None;
        self.state = ConnectionState::Disconnected;
        self.trace_state("disconnected");
        self.trace.flush();
        release
    }

    /// A 0% grade, when this session is allowed to write one.
    ///
    /// Called on shutdown and when a live control link is about to drop. It
    /// ignores the grade delta and the rate limit so the trainer is left flat.
    /// FTMS is left to the caller. A Wahoo session still in the unlock
    /// handshake has not accepted grade yet, so it writes nothing.
    pub(crate) fn release_flat(&mut self) -> Vec<OutAction> {
        if self.config.mode != SessionMode::Control {
            return Vec::new();
        }
        if matches!(
            self.phase,
            Phase::Idle | Phase::Stopped | Phase::Connecting | Phase::Handshaking
        ) {
            return Vec::new();
        }
        match self.wire {
            ControlWire::Fec => self.release_fec_flat(),
            ControlWire::Wahoo => self.release_wahoo_flat(),
            ControlWire::Zwift => self.release_zwift_flat(),
            ControlWire::None | ControlWire::Ftms => Vec::new(),
        }
    }

    fn release_fec_flat(&mut self) -> Vec<OutAction> {
        let mut actions = Vec::new();
        let Ok(grade) = (TrackResistance {
            grade_pct: 0.0,
            rolling_resistance: Some(self.config.crr),
        })
        .encode(self.outgoing_checksum()) else {
            return Vec::new();
        };
        self.last_sent_grade = Some(0.0);
        self.trace_fec_tx(&grade, "grade=0");
        actions.push(OutAction::WriteFec(grade));
        let feel = NeoRoadFeel::from_surface(RoadSurface::Smooth).encode(self.outgoing_checksum());
        self.last_sent_surface = Some(RoadSurface::Smooth);
        self.trace_fec_tx(&feel, "road-feel=smooth");
        actions.push(OutAction::WriteFec(feel));
        actions
    }

    fn release_wahoo_flat(&mut self) -> Vec<OutAction> {
        let Ok(bytes) = (WahooCommand::SetSimGrade { grade_pct: 0.0 }).encode() else {
            return Vec::new();
        };
        self.last_sent_grade = Some(0.0);
        self.trace_wahoo_tx(&bytes, "grade=0");
        vec![OutAction::WriteWahoo(bytes)]
    }

    fn release_zwift_flat(&mut self) -> Vec<OutAction> {
        let Ok(bytes) = zwift_simulation(0.0, &self.config).encode() else {
            return Vec::new();
        };
        self.last_sent_grade = Some(0.0);
        self.trace_zwift_tx(&bytes, "grade=0");
        vec![OutAction::WriteZwift(bytes)]
    }

    pub(crate) fn handle(&mut self, now_ms: u64, event: InEvent) -> Vec<OutAction> {
        self.mono_ms = now_ms;
        if self.phase == Phase::Stopped {
            return Vec::new();
        }
        match event {
            InEvent::Ready(profile) => self.on_ready(now_ms, profile),
            InEvent::Value { uuid, bytes } => self.on_value(now_ms, uuid, &bytes),
            InEvent::LinkLost => self.on_link_lost(now_ms),
            InEvent::ConnectFailed { reason } => self.on_connect_failed(now_ms, reason),
            InEvent::Command(command) => self.on_command(now_ms, command),
            InEvent::SetMasses {
                rider_mass_kg,
                bike_mass_kg,
            } => self.on_set_masses(now_ms, rider_mass_kg, bike_mass_kg),
            InEvent::SetWheelCircumference(circumference_m) => {
                self.on_set_wheel_circumference(circumference_m);
                Vec::new()
            }
        }
    }

    /// Timeouts, the grade rate limit, and reconnect backoff.
    pub(crate) fn poll(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.mono_ms = now_ms;
        if self.phase == Phase::Stopped {
            return Vec::new();
        }
        if let Some(waiting) = &self.awaiting
            && now_ms >= waiting.deadline_ms
        {
            let opcode = waiting.opcode;
            self.awaiting = None;
            return self.on_timeout(now_ms, opcode);
        }
        let mut actions = self.flush(now_ms);
        if self.reconnect_armed && self.reconnect_at_ms.is_some_and(|at| now_ms >= at) {
            self.reconnect_armed = false;
            self.phase = Phase::Connecting;
            self.state = ConnectionState::Connecting;
            self.trace_state("reconnecting");
            actions.push(OutAction::Reconnect);
        }
        actions
    }

    fn on_ready(&mut self, now_ms: u64, profile: DeviceProfile) -> Vec<OutAction> {
        self.profile = Some(profile);
        let mut actions = Vec::new();
        let Some(data) = self.select_telemetry(&profile) else {
            self.fail_and_backoff(now_ms, "no indoor bike, cycling power, FE-C, or Zwift data");
            actions.push(OutAction::Disconnect);
            return actions;
        };
        actions.push(OutAction::Subscribe(data));
        if !profile.indoor_bike && profile.fec_notify && data != FEC_NOTIFY_UUID {
            actions.push(OutAction::Subscribe(FEC_NOTIFY_UUID));
        }
        if profile.csc {
            actions.push(OutAction::Subscribe(CSC_MEASUREMENT_UUID));
        }
        if profile.heart_rate {
            actions.push(OutAction::Subscribe(HEART_RATE_MEASUREMENT_UUID));
        }
        if self.config.mode == SessionMode::ReadOnly {
            self.wire = ControlWire::None;
            self.control = "none";
            self.mark_connected();
            return actions;
        }
        actions.extend(self.begin_control(now_ms, &profile));
        actions
    }

    /// Indoor Bike, then Cycling Power, then FE-C, then Zwift riding data.
    fn select_telemetry(&mut self, profile: &DeviceProfile) -> Option<Uuid> {
        if profile.indoor_bike {
            self.telemetry = "ftms";
            Some(INDOOR_BIKE_DATA_UUID)
        } else if profile.cycling_power {
            self.telemetry = "cps";
            Some(CYCLING_POWER_MEASUREMENT_UUID)
        } else if profile.fec_notify {
            self.telemetry = "fec";
            Some(FEC_NOTIFY_UUID)
        } else if profile.zwift_notify {
            self.telemetry = "zwift";
            Some(ZWIFT_TRAINER_NOTIFY_UUID)
        } else {
            None
        }
    }

    /// FTMS, then FE-C, then Wahoo WCPS, then the Zwift trainer write.
    fn begin_control(&mut self, now_ms: u64, profile: &DeviceProfile) -> Vec<OutAction> {
        if profile.control_point {
            return self.begin_ftms(now_ms);
        }
        if profile.fec_write {
            return self.begin_fec(now_ms);
        }
        if profile.wahoo_control {
            return self.begin_wahoo(now_ms);
        }
        if profile.zwift_write {
            return self.begin_zwift(now_ms, profile);
        }
        // Power and cadence still flow. The warning is the phrase the session
        // crate already treats as "resistance is not available".
        self.wire = ControlWire::None;
        self.control = "none";
        self.note("control not permitted");
        self.mark_connected();
        Vec::new()
    }

    fn begin_ftms(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.wire = ControlWire::Ftms;
        self.control = "ftms";
        let bytes = vec![OPCODE_REQUEST_CONTROL];
        self.trace_control(&bytes, "request control");
        self.arm_wait(now_ms, OPCODE_REQUEST_CONTROL);
        self.phase = Phase::Handshaking;
        vec![
            OutAction::Subscribe(FITNESS_MACHINE_CONTROL_POINT_UUID),
            OutAction::WriteControl(bytes),
        ]
    }

    fn begin_fec(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.wire = ControlWire::Fec;
        self.control = "fec";
        self.fec_user_pending = true;
        self.fec_hold_until_ms = Some(now_ms.saturating_add(FEC_CHECKSUM_HOLD_MS));
        self.mark_connected();
        self.flush(now_ms)
    }

    fn begin_wahoo(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.wire = ControlWire::Wahoo;
        self.control = "wahoo";
        let Ok(bytes) = WahooCommand::Unlock.encode() else {
            self.fail_and_backoff(now_ms, "wahoo unlock failed");
            return vec![OutAction::Disconnect];
        };
        self.trace_wahoo_tx(&bytes, "unlock");
        self.arm_wait(now_ms, WAHOO_OP_UNLOCK);
        self.phase = Phase::Handshaking;
        vec![
            OutAction::Subscribe(WAHOO_TRAINER_CONTROL_UUID),
            OutAction::WriteWahoo(bytes),
        ]
    }

    fn begin_zwift(&mut self, now_ms: u64, profile: &DeviceProfile) -> Vec<OutAction> {
        self.wire = ControlWire::Zwift;
        self.control = "zwift";
        let mut actions = Vec::new();
        if profile.zwift_response {
            actions.push(OutAction::Subscribe(ZWIFT_TRAINER_RESPONSE_UUID));
        }
        let handshake = ZWIFT_HANDSHAKE.to_vec();
        self.trace_zwift_tx(&handshake, "RideOn");
        actions.push(OutAction::WriteZwift(handshake));
        let physical = ZwiftHubCommand::SetPhysical(ZwiftPhysical {
            gear_ratio_x10000: None,
            bike_weight_kg: finite_kg(self.config.bike_mass_kg),
            rider_weight_kg: finite_kg(self.config.rider_mass_kg),
        });
        match physical.encode() {
            Ok(bytes) => {
                self.trace_zwift_tx(&bytes, "physical");
                actions.push(OutAction::WriteZwift(bytes));
            }
            Err(_) => self.note("zwift physical: non-finite"),
        }
        self.zwift_handshaked = true;
        self.mark_connected();
        actions.extend(self.flush(now_ms));
        actions
    }

    fn on_value(&mut self, now_ms: u64, uuid: Uuid, bytes: &[u8]) -> Vec<OutAction> {
        if self.trace.is_recording() {
            self.record_rx(uuid, bytes);
        }
        if uuid == FITNESS_MACHINE_CONTROL_POINT_UUID {
            return self.on_control(now_ms, bytes);
        }
        if uuid == WAHOO_TRAINER_CONTROL_UUID {
            return self.on_wahoo(now_ms, bytes);
        }
        if uuid == INDOOR_BIKE_DATA_UUID {
            self.on_indoor(now_ms, bytes);
        } else if uuid == CYCLING_POWER_MEASUREMENT_UUID {
            let prefer_power = self
                .profile
                .as_ref()
                .is_some_and(|profile| !profile.indoor_bike);
            if prefer_power {
                self.on_power(now_ms, bytes);
            }
        } else if uuid == FEC_NOTIFY_UUID {
            return self.on_fec(now_ms, bytes);
        } else if uuid == CSC_MEASUREMENT_UUID {
            self.on_csc(now_ms, bytes);
        } else if uuid == ZWIFT_TRAINER_NOTIFY_UUID {
            self.on_zwift_riding(now_ms, bytes);
        } else if uuid == HEART_RATE_MEASUREMENT_UUID {
            self.on_hr(now_ms, bytes);
        }
        Vec::new()
    }

    fn on_indoor(&mut self, now_ms: u64, bytes: &[u8]) {
        let Ok(data) = IndoorBikeData::parse(bytes) else {
            return;
        };
        if let Some(speed) = data.instantaneous_speed_kph {
            self.remember_primary_speed(speed, now_ms);
        }
        if let Some(cadence) = data.instantaneous_cadence_rpm {
            self.remember_primary_cadence(cadence, now_ms);
        }
        if let Some(power) = data.instantaneous_power_w {
            remember(&mut self.reading.power_w, non_negative_watts(power), now_ms);
        }
        if let Some(heart) = data.heart_rate_bpm {
            remember(&mut self.reading.heart_rate_bpm, heart, now_ms);
        }
    }

    fn on_power(&mut self, now_ms: u64, bytes: &[u8]) {
        let Ok(data) = CyclingPowerMeasurement::parse(bytes) else {
            return;
        };
        let cadence = data.crank.and_then(|crank| {
            let rpm = self
                .last_crank
                .and_then(|previous| crank_cadence_rpm(previous, crank));
            self.last_crank = Some(crank);
            rpm
        });
        remember(
            &mut self.reading.power_w,
            non_negative_watts(data.instantaneous_power_w),
            now_ms,
        );
        if let Some(rpm) = cadence {
            self.remember_cps_cadence(rpm, now_ms);
        }
    }

    fn on_csc(&mut self, now_ms: u64, bytes: &[u8]) {
        let Ok(data) = CscMeasurement::parse(bytes) else {
            return;
        };
        if let Some(wheel) = data.wheel {
            self.on_csc_wheel(now_ms, wheel);
        }
        let Some(crank) = data.crank else {
            return;
        };
        let rpm = self
            .last_csc_crank
            .and_then(|previous| crank_cadence_rpm(previous, crank));
        self.last_csc_crank = Some(crank);
        if let Some(rpm) = rpm
            && self.primary_cadence_stale(now_ms)
        {
            remember(&mut self.reading.cadence_rpm, rpm, now_ms);
        }
    }

    fn on_csc_wheel(&mut self, now_ms: u64, wheel: WheelRevolutionData) {
        if let Some(previous) = self.last_csc_wheel {
            let revolutions = wheel
                .cumulative_revolutions
                .wrapping_sub(previous.cumulative_revolutions);
            let circumference_m = self.config.wheel_circumference_m;
            self.csc_distance_m += f64::from(revolutions) * f64::from(circumference_m);
            remember(&mut self.reading.distance_m, self.csc_distance_m, now_ms);
            if let Some(speed) = wheel_speed_kph(previous, wheel, circumference_m) {
                self.csc_speed_at_ms = Some(now_ms);
                remember(&mut self.reading.speed_kph, speed, now_ms);
            }
        } else {
            self.csc_distance_m = 0.0;
            remember(&mut self.reading.distance_m, 0.0, now_ms);
        }
        self.last_csc_wheel = Some(wheel);
    }

    fn on_zwift_riding(&mut self, now_ms: u64, bytes: &[u8]) {
        if self.telemetry != "zwift" {
            return;
        }
        let Ok(data) = ZwiftRidingData::parse(bytes) else {
            return;
        };
        if let Some(power) = data.power_w {
            remember(&mut self.reading.power_w, power, now_ms);
        }
        if let Some(rpm) = data.cadence_rpm {
            self.remember_primary_cadence(f32::from(rpm), now_ms);
        }
        if let Some(speed) = data.speed_kph {
            self.remember_primary_speed(speed, now_ms);
        }
        if let Some(heart) = data.heart_rate_bpm {
            remember(&mut self.reading.heart_rate_bpm, heart, now_ms);
        }
    }

    fn on_wahoo(&mut self, now_ms: u64, bytes: &[u8]) -> Vec<OutAction> {
        let Ok(response) = WahooResponse::parse(bytes) else {
            return Vec::new();
        };
        let Some(waiting) = &self.awaiting else {
            return Vec::new();
        };
        if response.request_opcode != waiting.opcode {
            return Vec::new();
        }
        let opcode = response.request_opcode;
        self.awaiting = None;
        match opcode {
            WAHOO_OP_UNLOCK => {
                if !response.is_success() {
                    self.fail_and_backoff(now_ms, "wahoo unlock failed");
                    return vec![OutAction::Disconnect];
                }
                self.send_wahoo_sim_parameters(now_ms)
            }
            WAHOO_OP_SET_SIM_PARAMETERS => {
                if !response.is_success() {
                    self.note(format!(
                        "wahoo sim parameters: result {:#04x}",
                        response.result_code
                    ));
                }
                self.mark_connected();
                self.flush(now_ms)
            }
            WAHOO_OP_SET_SIM_GRADE | WAHOO_OP_SET_ERG_POWER => {
                if response.is_success() {
                    self.consecutive_timeouts = 0;
                    self.inflight = None;
                    self.flush(now_ms)
                } else {
                    self.remember_rejection();
                    let what = if opcode == WAHOO_OP_SET_SIM_GRADE {
                        "grade"
                    } else {
                        "target power"
                    };
                    self.note(format!(
                        "wahoo {what}: result {:#04x}",
                        response.result_code
                    ));
                    Vec::new()
                }
            }
            _ => Vec::new(),
        }
    }

    fn send_wahoo_sim_parameters(&mut self, now_ms: u64) -> Vec<OutAction> {
        let command = WahooCommand::SetSimParameters(WahooSimParameters {
            weight_kg: total_mass_kg(&self.config),
            crr: self.config.crr,
            wind_resistance_kg_per_m: self.config.cw_kg_per_m,
        });
        let Ok(bytes) = command.encode() else {
            self.fail_and_backoff(now_ms, "wahoo sim parameters rejected");
            return vec![OutAction::Disconnect];
        };
        self.trace_wahoo_tx(&bytes, "sim parameters");
        self.arm_wait(now_ms, WAHOO_OP_SET_SIM_PARAMETERS);
        vec![OutAction::WriteWahoo(bytes)]
    }

    fn primary_cadence_stale(&self, now_ms: u64) -> bool {
        self.primary_cadence_at_ms
            .is_none_or(|at| now_ms.saturating_sub(at) >= PRIMARY_CADENCE_STALE_MS)
    }

    fn remember_primary_cadence(&mut self, rpm: f32, now_ms: u64) {
        self.primary_cadence_at_ms = Some(now_ms);
        remember(&mut self.reading.cadence_rpm, rpm, now_ms);
    }

    /// Cycling Power cadence. A stuck 0 at launch does not wipe a fresh
    /// page 25 fill; a 0 after a real CPS cadence still means the rider stopped.
    fn remember_cps_cadence(&mut self, rpm: f32, now_ms: u64) {
        let previous_good = self.cps_cadence_rpm.is_some_and(|previous| previous > 0.0);
        self.cps_cadence_rpm = Some(rpm);
        self.cps_cadence_at_ms = Some(now_ms);
        if rpm == 0.0 && !previous_good && self.fec_cadence_fresh(now_ms) {
            return;
        }
        self.fec_cadence_at_ms = None;
        self.remember_primary_cadence(rpm, now_ms);
    }

    fn cps_has_good_cadence(&self, now_ms: u64) -> bool {
        self.cps_cadence_rpm.is_some_and(|rpm| rpm > 0.0)
            && self
                .cps_cadence_at_ms
                .is_some_and(|at| now_ms.saturating_sub(at) <= duration_ms(self.config.staleness))
    }

    fn fec_cadence_fresh(&self, now_ms: u64) -> bool {
        self.fec_cadence_at_ms
            .is_some_and(|at| now_ms.saturating_sub(at) <= duration_ms(self.config.staleness))
    }

    /// Page 25 cadence. Implausible values never become the live sample.
    /// On a Cycling Power link, a plausible value fills only while CPS cadence
    /// is missing or stuck at 0, and does not overwrite a good CPS cadence.
    fn remember_fec_cadence(&mut self, rpm: u8, now_ms: u64) {
        if rpm > FEC_CADENCE_MAX_RPM {
            return;
        }
        if self.telemetry == "cps" && self.cps_has_good_cadence(now_ms) {
            return;
        }
        let rpm = f32::from(rpm);
        self.remember_primary_cadence(rpm, now_ms);
        self.fec_cadence_at_ms = (rpm > 0.0).then_some(now_ms);
    }

    /// FTMS, FE-C, and Zwift speed fill the sample only when CSC wheel speed
    /// is not fresh. A fresh CSC wheel reading wins, including over an FE-C
    /// page 16 speed of 0 while the wheel is moving.
    fn remember_primary_speed(&mut self, speed: f32, now_ms: u64) {
        if self.csc_speed_fresh(now_ms) {
            return;
        }
        remember(&mut self.reading.speed_kph, speed, now_ms);
    }

    fn csc_speed_fresh(&self, now_ms: u64) -> bool {
        self.csc_speed_at_ms
            .is_some_and(|at| now_ms.saturating_sub(at) <= duration_ms(self.config.staleness))
    }

    fn on_fec(&mut self, now_ms: u64, bytes: &[u8]) -> Vec<OutAction> {
        let message = match FecMessage::parse(bytes) {
            Ok(message) => message,
            Err(err) => {
                self.note_bad_checksum(bytes, &err);
                return Vec::new();
            }
        };
        let first = self.observe_checksum(message.checksum, message.page_number());
        self.apply_fec(now_ms, &message);
        if first {
            self.flush(now_ms)
        } else {
            Vec::new()
        }
    }

    fn apply_fec(&mut self, now_ms: u64, message: &FecMessage) {
        match message.data {
            FecData::General(data) => {
                if self.telemetry == "ftms" {
                    return;
                }
                if let Some(speed) = data.speed_kph() {
                    self.remember_primary_speed(speed, now_ms);
                }
                if let Some(heart) = data.heart_rate_bpm {
                    remember(&mut self.reading.heart_rate_bpm, heart, now_ms);
                }
            }
            FecData::Trainer(data) => {
                // Indoor Bike Data and Zwift riding data stay primary. On CPS
                // and FE-C-only links, page 25 still writes power. Cadence
                // from page 25 is rejected above [`FEC_CADENCE_MAX_RPM`]. On a
                // CPS link it fills only while CPS cadence is missing or 0.
                if !matches!(self.telemetry, "cps" | "fec") {
                    return;
                }
                if let Some(power) = data.instantaneous_power_w {
                    remember(&mut self.reading.power_w, power, now_ms);
                }
                if let Some(rpm) = data.cadence_rpm {
                    self.remember_fec_cadence(rpm, now_ms);
                }
            }
            FecData::TrackResistance(_) | FecData::UserConfiguration(_) => {}
        }
    }

    fn observe_checksum(&mut self, checksum: FecChecksum, page: u8) -> bool {
        let first = self.fec_checksum.is_none();
        self.fec_checksum = Some(checksum);
        if first && !self.fec_checksum_noted {
            self.fec_checksum_noted = true;
            eprintln!(
                "pp-trainer: fe-c checksum={} first-page={page}",
                checksum.label()
            );
        }
        first
    }

    fn note_bad_checksum(&mut self, bytes: &[u8], err: &pp_ftms::FtmsError) {
        let pp_ftms::FtmsError::Malformed {
            detail: "bad checksum",
            ..
        } = err
        else {
            return;
        };
        if self.fec_bad_noted {
            return;
        }
        self.fec_bad_noted = true;
        let hex: String = bytes.iter().map(|byte| format!("{byte:02x}")).collect();
        eprintln!("pp-trainer: fe-c checksum failed bytes={hex}");
    }

    fn outgoing_checksum(&self) -> FecChecksum {
        self.fec_checksum.unwrap_or(FecChecksum::Xor)
    }

    fn fec_held(&self, now_ms: u64) -> bool {
        self.wire == ControlWire::Fec
            && self.fec_checksum.is_none()
            && self.fec_hold_until_ms.is_some_and(|at| now_ms < at)
    }

    fn take_user_config(&mut self) -> Vec<OutAction> {
        if !self.fec_user_pending {
            return Vec::new();
        }
        self.fec_user_pending = false;
        match user_configuration(&self.config).encode(self.outgoing_checksum()) {
            Ok(bytes) => {
                self.trace_fec_tx(&bytes, "user configuration");
                vec![OutAction::WriteFec(bytes)]
            }
            Err(_) => Vec::new(),
        }
    }

    fn on_hr(&mut self, now_ms: u64, bytes: &[u8]) {
        let Ok(data) = HeartRateMeasurement::parse(bytes) else {
            return;
        };
        remember(
            &mut self.reading.heart_rate_bpm,
            data.heart_rate_bpm_u8(),
            now_ms,
        );
    }

    fn on_control(&mut self, now_ms: u64, bytes: &[u8]) -> Vec<OutAction> {
        let Ok(response) = ControlPointResponse::parse(bytes) else {
            return Vec::new();
        };
        let Some(waiting) = &self.awaiting else {
            return Vec::new();
        };
        if response.request_opcode != waiting.opcode {
            return Vec::new();
        }
        let opcode = response.request_opcode;
        self.awaiting = None;
        match (opcode, response.result) {
            (OPCODE_REQUEST_CONTROL, ControlResult::Success) => {
                self.arm_wait(now_ms, OPCODE_START_OR_RESUME);
                let bytes = vec![OPCODE_START_OR_RESUME];
                self.trace_control(&bytes, "start or resume");
                vec![OutAction::WriteControl(bytes)]
            }
            (OPCODE_REQUEST_CONTROL, ControlResult::ControlNotPermitted) => {
                self.fail_hold(response.result.to_string());
                Vec::new()
            }
            (OPCODE_REQUEST_CONTROL, other) => {
                self.fail_and_backoff(now_ms, other.to_string());
                vec![OutAction::Disconnect]
            }
            (OPCODE_START_OR_RESUME, ControlResult::Success) => {
                self.mark_connected();
                self.flush(now_ms)
            }
            (OPCODE_START_OR_RESUME, other) => {
                self.note(format!("start or resume: {other}"));
                self.mark_connected();
                self.flush(now_ms)
            }
            (
                OPCODE_SET_INDOOR_BIKE_SIMULATION | OPCODE_SET_TARGET_POWER,
                ControlResult::Success,
            ) => {
                self.consecutive_timeouts = 0;
                self.recontrol_attempted = false;
                self.inflight = None;
                self.flush(now_ms)
            }
            (
                OPCODE_SET_INDOOR_BIKE_SIMULATION | OPCODE_SET_TARGET_POWER,
                ControlResult::ControlNotPermitted,
            ) => self.on_control_lost(now_ms),
            (OPCODE_SET_INDOOR_BIKE_SIMULATION | OPCODE_SET_TARGET_POWER, other) => {
                self.remember_rejection();
                self.note(other.to_string());
                Vec::new()
            }
            (_, ControlResult::ControlNotPermitted) => {
                self.fail_hold(response.result.to_string());
                Vec::new()
            }
            (_, other) => {
                self.fail_and_backoff(now_ms, other.to_string());
                vec![OutAction::Disconnect]
            }
        }
    }

    fn on_set_masses(
        &mut self,
        now_ms: u64,
        rider_mass_kg: Option<f32>,
        bike_mass_kg: Option<f32>,
    ) -> Vec<OutAction> {
        if self.config.mode != SessionMode::Control || self.phase != Phase::Ready {
            return Vec::new();
        }
        if let Some(rider) = rider_mass_kg {
            self.config.rider_mass_kg = finite_kg(Some(rider));
        }
        if let Some(bike) = bike_mass_kg {
            self.config.bike_mass_kg = finite_kg(Some(bike));
        }
        match self.wire {
            ControlWire::Fec => self.fec_user_pending = true,
            ControlWire::Wahoo => self.wahoo_mass_pending = true,
            ControlWire::Zwift => self.zwift_physical_pending = true,
            ControlWire::Ftms | ControlWire::None => {}
        }
        self.flush(now_ms)
    }

    fn on_set_wheel_circumference(&mut self, circumference_m: f32) {
        if circumference_m.is_finite() && circumference_m > 0.0 {
            self.config.wheel_circumference_m = circumference_m;
        }
    }

    fn on_command(&mut self, now_ms: u64, command: TrainerCommand) -> Vec<OutAction> {
        if self.config.mode != SessionMode::Control || self.phase != Phase::Ready {
            return Vec::new();
        }
        match command {
            TrainerCommand::SetVirtualGear { gear } => {
                if self
                    .profile
                    .as_ref()
                    .is_some_and(|profile| profile.zwift_write)
                {
                    let clamped = gear.clamp(1, 24);
                    self.pending_gear = Some(clamped);
                }
                return self.flush(now_ms);
            }
            TrainerCommand::SetGrade { grade_pct } => {
                self.pending = Some(Pending::Grade(grade_pct));
            }
            TrainerCommand::SetTargetPower { watts } => {
                self.pending = Some(Pending::Power(watts));
            }
            TrainerCommand::SetRoadFeel { surface } => {
                self.pending_surface = Some(surface);
                return self.flush(now_ms);
            }
        }
        self.flush(now_ms)
    }

    fn flush(&mut self, now_ms: u64) -> Vec<OutAction> {
        let mut actions = Vec::new();
        if self.phase == Phase::Ready {
            actions.extend(self.flush_virtual_gear());
        }
        if self.phase != Phase::Ready || self.awaiting.is_some() {
            return actions;
        }
        if self.fec_held(now_ms) {
            return actions;
        }
        actions.extend(self.take_user_config());
        actions.extend(self.flush_wahoo_mass(now_ms));
        actions.extend(self.flush_zwift_physical());
        if self.wire == ControlWire::None {
            self.pending = None;
            self.pending_surface = None;
            return actions;
        }
        actions.extend(self.flush_road_feel());
        let Some(pending) = self.pending else {
            return actions;
        };
        if self.rate_limited(now_ms) {
            return actions;
        }
        actions.extend(match pending {
            Pending::Grade(grade) => self.flush_grade(now_ms, grade),
            Pending::Power(watts) => self.flush_power(now_ms, watts),
        });
        actions
    }

    fn flush_wahoo_mass(&mut self, now_ms: u64) -> Vec<OutAction> {
        if !self.wahoo_mass_pending || self.wire != ControlWire::Wahoo {
            return Vec::new();
        }
        self.wahoo_mass_pending = false;
        self.send_wahoo_sim_parameters(now_ms)
    }

    fn flush_zwift_physical(&mut self) -> Vec<OutAction> {
        if !self.zwift_physical_pending || self.wire != ControlWire::Zwift {
            return Vec::new();
        }
        self.zwift_physical_pending = false;
        let physical = ZwiftHubCommand::SetPhysical(ZwiftPhysical {
            gear_ratio_x10000: None,
            bike_weight_kg: finite_kg(self.config.bike_mass_kg),
            rider_weight_kg: finite_kg(self.config.rider_mass_kg),
        });
        let Ok(bytes) = physical.encode() else {
            self.note("zwift physical: non-finite");
            return Vec::new();
        };
        self.trace_zwift_tx(&bytes, "physical");
        vec![OutAction::WriteZwift(bytes)]
    }

    fn flush_road_feel(&mut self) -> Vec<OutAction> {
        let Some(surface) = self.pending_surface else {
            return Vec::new();
        };
        if self.wire != ControlWire::Fec {
            self.pending_surface = None;
            return Vec::new();
        }
        if self.last_sent_surface == Some(surface) {
            self.pending_surface = None;
            return Vec::new();
        }
        self.pending_surface = None;
        let bytes = NeoRoadFeel::from_surface(surface).encode(self.outgoing_checksum());
        self.last_sent_surface = Some(surface);
        self.trace_fec_tx(&bytes, &format!("road-feel={}", surface.label()));
        vec![OutAction::WriteFec(bytes)]
    }

    fn flush_virtual_gear(&mut self) -> Vec<OutAction> {
        let Some(gear) = self.pending_gear else {
            return Vec::new();
        };
        if !self
            .profile
            .as_ref()
            .is_some_and(|profile| profile.zwift_write)
        {
            self.pending_gear = None;
            return Vec::new();
        }
        self.pending_gear = None;
        if self.last_sent_gear == Some(gear) {
            return Vec::new();
        }
        let mut actions = Vec::new();
        if !self.zwift_handshaked {
            if self
                .profile
                .as_ref()
                .is_some_and(|profile| profile.zwift_response)
            {
                actions.push(OutAction::Subscribe(ZWIFT_TRAINER_RESPONSE_UUID));
            }
            let handshake = ZWIFT_HANDSHAKE.to_vec();
            self.trace_zwift_tx(&handshake, "RideOn");
            actions.push(OutAction::WriteZwift(handshake));
            self.zwift_handshaked = true;
        }
        let ratio = ZWIFT_VIRTUAL_GEAR_RATIOS[(gear - 1) as usize];
        let physical = ZwiftHubCommand::SetPhysical(ZwiftPhysical {
            gear_ratio_x10000: Some(ratio),
            bike_weight_kg: finite_kg(self.config.bike_mass_kg),
            rider_weight_kg: finite_kg(self.config.rider_mass_kg),
        });
        let Ok(bytes) = physical.encode() else {
            self.note("zwift physical: non-finite");
            return actions;
        };
        self.trace_zwift_tx(&bytes, &format!("gear={gear} ratio={ratio}"));
        actions.push(OutAction::WriteZwift(bytes));
        self.last_sent_gear = Some(gear);
        actions
    }

    fn rate_limited(&self, now_ms: u64) -> bool {
        let Some(last) = self.last_command_ms else {
            return false;
        };
        now_ms.saturating_sub(last) < duration_ms(self.config.min_command_interval)
    }

    fn begin_grade_flush(&mut self) {
        if self.control_flush_mode != Some(ControlFlushMode::Grade) {
            self.last_sent_power = None;
            self.rejected_power = None;
        }
        self.control_flush_mode = Some(ControlFlushMode::Grade);
    }

    fn begin_power_flush(&mut self) {
        if self.control_flush_mode != Some(ControlFlushMode::Power) {
            self.last_sent_grade = None;
            self.rejected_grade = None;
        }
        self.control_flush_mode = Some(ControlFlushMode::Power);
    }

    fn flush_grade(&mut self, now_ms: u64, grade: f32) -> Vec<OutAction> {
        self.begin_grade_flush();
        if self.rejected_grade.is_some_and(|rejected| {
            !grade_changed(rejected, grade, self.config.min_grade_delta_pct)
        }) {
            self.pending = None;
            return Vec::new();
        }
        if let Some(previous) = self.last_sent_grade
            && !grade_changed(previous, grade, self.config.min_grade_delta_pct)
        {
            self.pending = None;
            return Vec::new();
        }
        self.pending = None;
        self.rejected_grade = None;
        self.last_sent_grade = Some(grade);
        self.last_command_ms = Some(now_ms);
        if self.wire == ControlWire::Fec {
            let Ok(bytes) = (TrackResistance {
                grade_pct: grade,
                rolling_resistance: Some(self.config.crr),
            })
            .encode(self.outgoing_checksum()) else {
                return Vec::new();
            };
            if self.trace.is_recording() {
                self.trace_fec_tx(&bytes, &format!("grade={grade}"));
            }
            return vec![OutAction::WriteFec(bytes)];
        }
        if self.wire == ControlWire::Wahoo {
            let Ok(bytes) = (WahooCommand::SetSimGrade { grade_pct: grade }).encode() else {
                return Vec::new();
            };
            if self.trace.is_recording() {
                self.trace_wahoo_tx(&bytes, &format!("grade={grade}"));
            }
            self.inflight = Some(Pending::Grade(grade));
            self.arm_wait(now_ms, WAHOO_OP_SET_SIM_GRADE);
            return vec![OutAction::WriteWahoo(bytes)];
        }
        if self.wire == ControlWire::Zwift {
            let Ok(bytes) = zwift_simulation(grade, &self.config).encode() else {
                return Vec::new();
            };
            if self.trace.is_recording() {
                self.trace_zwift_tx(&bytes, &format!("grade={grade}"));
            }
            return vec![OutAction::WriteZwift(bytes)];
        }
        let simulation = IndoorBikeSimulation {
            wind_speed_mps: self.config.wind_speed_mps,
            grade_pct: grade,
            crr: self.config.crr,
            cw_kg_per_m: self.config.cw_kg_per_m,
        };
        let Ok(bytes) = ControlPointRequest::SetIndoorBikeSimulation(simulation).encode() else {
            return Vec::new();
        };
        if self.trace.is_recording() {
            self.trace_control(&bytes, &format!("grade={grade}"));
        }
        self.inflight = Some(Pending::Grade(grade));
        self.arm_wait(now_ms, OPCODE_SET_INDOOR_BIKE_SIMULATION);
        vec![OutAction::WriteControl(bytes)]
    }

    fn flush_power(&mut self, now_ms: u64, watts: u16) -> Vec<OutAction> {
        self.begin_power_flush();
        if self.wire == ControlWire::Fec {
            if self.rejected_power == Some(watts) || self.last_sent_power == Some(watts) {
                self.pending = None;
                return Vec::new();
            }
            let Ok(bytes) = (TargetPower {
                watts: f32::from(watts),
            })
            .encode(self.outgoing_checksum()) else {
                self.pending = None;
                return Vec::new();
            };
            self.pending = None;
            self.rejected_power = None;
            self.last_sent_power = Some(watts);
            self.last_command_ms = Some(now_ms);
            if self.trace.is_recording() {
                self.trace_fec_tx(&bytes, &format!("target-power={watts}"));
            }
            return vec![OutAction::WriteFec(bytes)];
        }
        if self.wire == ControlWire::Wahoo {
            return self.flush_wahoo_power(now_ms, watts);
        }
        if self.wire == ControlWire::Zwift {
            return self.flush_zwift_power(now_ms, watts);
        }
        if self.wire != ControlWire::Ftms {
            self.pending = None;
            return Vec::new();
        }
        if self.rejected_power == Some(watts) || self.last_sent_power == Some(watts) {
            self.pending = None;
            return Vec::new();
        }
        let Some(request) = ControlPointRequest::from_trainer_command(
            TrainerCommand::SetTargetPower { watts },
            IndoorBikeSimulation::standard(0.0),
        ) else {
            self.pending = None;
            return Vec::new();
        };
        let Ok(bytes) = request.encode() else {
            self.pending = None;
            return Vec::new();
        };
        if self.trace.is_recording() {
            self.trace_control(&bytes, &format!("target-power={watts}"));
        }
        self.pending = None;
        self.rejected_power = None;
        self.inflight = Some(Pending::Power(watts));
        self.last_sent_power = Some(watts);
        self.last_command_ms = Some(now_ms);
        self.arm_wait(now_ms, OPCODE_SET_TARGET_POWER);
        vec![OutAction::WriteControl(bytes)]
    }

    fn flush_wahoo_power(&mut self, now_ms: u64, watts: u16) -> Vec<OutAction> {
        if self.rejected_power == Some(watts) || self.last_sent_power == Some(watts) {
            self.pending = None;
            return Vec::new();
        }
        let Ok(bytes) = (WahooCommand::SetErgPower { watts }).encode() else {
            self.pending = None;
            return Vec::new();
        };
        self.pending = None;
        self.rejected_power = None;
        self.inflight = Some(Pending::Power(watts));
        self.last_sent_power = Some(watts);
        self.last_command_ms = Some(now_ms);
        if self.trace.is_recording() {
            self.trace_wahoo_tx(&bytes, &format!("target-power={watts}"));
        }
        self.arm_wait(now_ms, WAHOO_OP_SET_ERG_POWER);
        vec![OutAction::WriteWahoo(bytes)]
    }

    fn flush_zwift_power(&mut self, now_ms: u64, watts: u16) -> Vec<OutAction> {
        if self.rejected_power == Some(watts) || self.last_sent_power == Some(watts) {
            self.pending = None;
            return Vec::new();
        }
        let Ok(bytes) = (ZwiftHubCommand::SetTargetPower { watts }).encode() else {
            self.pending = None;
            return Vec::new();
        };
        self.pending = None;
        self.rejected_power = None;
        self.last_sent_power = Some(watts);
        self.last_command_ms = Some(now_ms);
        if self.trace.is_recording() {
            self.trace_zwift_tx(&bytes, &format!("target-power={watts}"));
        }
        vec![OutAction::WriteZwift(bytes)]
    }

    fn on_link_lost(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.awaiting = None;
        if !matches!(self.state, ConnectionState::Failed(_)) {
            self.state = ConnectionState::Disconnected;
            self.trace_state("disconnected");
        }
        if self.reconnect_armed {
            return Vec::new();
        }
        self.phase = Phase::Backoff;
        self.arm_reconnect(now_ms);
        Vec::new()
    }

    fn on_connect_failed(&mut self, now_ms: u64, reason: String) -> Vec<OutAction> {
        self.awaiting = None;
        if self.trace.is_recording() {
            self.trace_state(&format!("failed: {reason}"));
        }
        self.state = ConnectionState::Failed(reason);
        if self.reconnect_armed {
            return Vec::new();
        }
        self.phase = Phase::Backoff;
        self.arm_reconnect(now_ms);
        Vec::new()
    }

    fn mark_connected(&mut self) {
        self.phase = Phase::Ready;
        self.state = ConnectionState::Connected;
        self.backoff = self.config.reconnect_initial;
        self.reconnect_armed = false;
        if self.trace.is_recording() {
            let note = format!(
                "connected \"{}\" services=[{}] telemetry={} control={}",
                self.name, self.services, self.telemetry, self.control
            );
            self.trace_state(&note);
        }
    }

    fn fail_hold(&mut self, reason: impl Into<String>) {
        let reason = reason.into();
        self.phase = Phase::Held;
        self.warning = Some(reason.clone());
        if self.trace.is_recording() {
            self.trace_state(&format!("failed: {reason}"));
        }
        self.state = ConnectionState::Failed(reason);
        self.awaiting = None;
        self.pending = None;
        self.inflight = None;
        self.reconnect_armed = false;
    }

    fn fail_and_backoff(&mut self, now_ms: u64, reason: impl Into<String>) {
        let reason = reason.into();
        self.phase = Phase::Backoff;
        self.warning = Some(reason.clone());
        if self.trace.is_recording() {
            self.trace_state(&format!("failed: {reason}"));
        }
        self.state = ConnectionState::Failed(reason);
        self.awaiting = None;
        self.pending = None;
        self.inflight = None;
        self.arm_reconnect(now_ms);
    }

    fn on_timeout(&mut self, now_ms: u64, opcode: u8) -> Vec<OutAction> {
        match opcode {
            OPCODE_REQUEST_CONTROL => {
                self.fail_and_backoff(now_ms, "control point timed out");
                vec![OutAction::Disconnect]
            }
            WAHOO_OP_UNLOCK => {
                self.fail_and_backoff(now_ms, "wahoo unlock timed out");
                vec![OutAction::Disconnect]
            }
            OPCODE_START_OR_RESUME => {
                self.note("start or resume timed out");
                self.mark_connected();
                self.flush(now_ms)
            }
            WAHOO_OP_SET_SIM_PARAMETERS => {
                self.note("wahoo sim parameters timed out");
                self.mark_connected();
                self.flush(now_ms)
            }
            OPCODE_SET_INDOOR_BIKE_SIMULATION
            | OPCODE_SET_TARGET_POWER
            | WAHOO_OP_SET_SIM_GRADE
            | WAHOO_OP_SET_ERG_POWER => self.on_command_timeout(now_ms),
            _ => {
                self.fail_and_backoff(now_ms, "control point timed out");
                vec![OutAction::Disconnect]
            }
        }
    }

    fn on_command_timeout(&mut self, now_ms: u64) -> Vec<OutAction> {
        self.consecutive_timeouts = self.consecutive_timeouts.saturating_add(1);
        self.remember_rejection();
        self.note("control point timed out");
        if self.consecutive_timeouts >= 2 {
            self.fail_and_backoff(now_ms, "control point timed out");
            return vec![OutAction::Disconnect];
        }
        Vec::new()
    }

    fn on_control_lost(&mut self, now_ms: u64) -> Vec<OutAction> {
        if self.recontrol_attempted {
            self.fail_hold("control not permitted");
            return Vec::new();
        }
        self.recontrol_attempted = true;
        self.note("control not permitted; requesting control again");
        if let Some(command) = self.inflight.take() {
            self.pending = Some(command);
        }
        self.phase = Phase::Handshaking;
        self.arm_wait(now_ms, OPCODE_REQUEST_CONTROL);
        let bytes = vec![OPCODE_REQUEST_CONTROL];
        self.trace_control(&bytes, "request control");
        vec![OutAction::WriteControl(bytes)]
    }

    fn remember_rejection(&mut self) {
        match self.inflight.take() {
            Some(Pending::Grade(grade)) => self.rejected_grade = Some(grade),
            Some(Pending::Power(watts)) => self.rejected_power = Some(watts),
            None => {}
        }
    }

    fn note(&mut self, warning: impl Into<String>) {
        self.warning = Some(warning.into());
    }

    #[cfg(test)]
    fn assemble(&self, now_ms: u64) -> Option<TrainerSample> {
        let sample = TrainerSample {
            power_w: fresh(&self.reading.power_w, now_ms, self.config.staleness),
            cadence_rpm: fresh(&self.reading.cadence_rpm, now_ms, self.config.staleness),
            speed_kph: fresh(&self.reading.speed_kph, now_ms, self.config.staleness),
            heart_rate_bpm: fresh(&self.reading.heart_rate_bpm, now_ms, self.config.staleness),
            distance_m: fresh(&self.reading.distance_m, now_ms, self.config.staleness),
        };
        if sample.power_w.is_none()
            && sample.cadence_rpm.is_none()
            && sample.speed_kph.is_none()
            && sample.heart_rate_bpm.is_none()
            && sample.distance_m.is_none()
        {
            None
        } else {
            Some(sample)
        }
    }

    fn arm_wait(&mut self, now_ms: u64, opcode: u8) {
        self.awaiting = Some(Awaiting {
            opcode,
            deadline_ms: now_ms.saturating_add(duration_ms(self.config.control_timeout)),
        });
    }

    fn arm_reconnect(&mut self, now_ms: u64) {
        let delay = duration_ms(self.backoff);
        self.reconnect_at_ms = Some(now_ms.saturating_add(delay));
        self.reconnect_armed = true;
        let doubled = self.backoff.saturating_mul(2);
        self.backoff = if doubled > self.config.reconnect_max {
            self.config.reconnect_max
        } else {
            doubled
        };
    }

    fn trace_state(&mut self, note: &str) {
        self.trace_row("state", "", "", None, None, None, None, note);
    }

    fn trace_control(&mut self, bytes: &[u8], note: &str) {
        if !self.trace.is_recording() {
            return;
        }
        let hex = hex_bytes(bytes);
        self.trace_row("tx", "ftms-cp", &hex, None, None, None, None, note);
    }

    fn trace_fec_tx(&mut self, bytes: &[u8], note: &str) {
        if !self.trace.is_recording() {
            return;
        }
        let hex = hex_bytes(bytes);
        let page = bytes.get(4).copied();
        self.trace_row("tx", "fec", &hex, page, None, None, None, note);
    }

    fn trace_wahoo_tx(&mut self, bytes: &[u8], note: &str) {
        if !self.trace.is_recording() {
            return;
        }
        let hex = hex_bytes(bytes);
        self.trace_row("tx", "wahoo", &hex, None, None, None, None, note);
    }

    fn trace_zwift_tx(&mut self, bytes: &[u8], note: &str) {
        if !self.trace.is_recording() {
            return;
        }
        let hex = hex_bytes(bytes);
        self.trace_row("tx", "zwift", &hex, None, None, None, None, note);
    }

    fn record_rx(&mut self, uuid: Uuid, bytes: &[u8]) {
        let channel = channel_name(uuid);
        let hex = hex_bytes(bytes);
        let mut fec_page = None;
        let mut power = None;
        let mut cadence = None;
        let mut speed = None;
        let mut note = String::new();
        if uuid == FEC_NOTIFY_UUID {
            match FecMessage::parse(bytes) {
                Ok(message) => {
                    fec_page = Some(message.page_number());
                    match message.data {
                        FecData::General(data) => speed = data.speed_kph(),
                        FecData::Trainer(data) => {
                            power = data.instantaneous_power_w.map(i32::from);
                            cadence = data.cadence_rpm.map(f32::from);
                        }
                        FecData::TrackResistance(_) | FecData::UserConfiguration(_) => {}
                    }
                }
                Err(err) => {
                    if bytes.len() > 4 {
                        fec_page = Some(bytes[4]);
                    }
                    if err.to_string().contains("bad checksum") {
                        note = "bad checksum".to_string();
                    }
                }
            }
        } else if uuid == CYCLING_POWER_MEASUREMENT_UUID {
            if let Ok(data) = CyclingPowerMeasurement::parse(bytes) {
                power = Some(i32::from(data.instantaneous_power_w));
                cadence = data.crank.and_then(|crank| {
                    self.last_crank
                        .and_then(|previous| crank_cadence_rpm(previous, crank))
                });
            }
        } else if uuid == INDOOR_BIKE_DATA_UUID
            && let Ok(data) = IndoorBikeData::parse(bytes)
        {
            power = data.instantaneous_power_w.map(i32::from);
            cadence = data.instantaneous_cadence_rpm;
            speed = data.instantaneous_speed_kph;
        } else if uuid == WAHOO_TRAINER_CONTROL_UUID {
            note = wahoo_rx_note(bytes);
        } else if uuid == ZWIFT_TRAINER_NOTIFY_UUID
            && let Ok(data) = ZwiftRidingData::parse(bytes)
        {
            power = data.power_w.map(i32::from);
            cadence = data.cadence_rpm.map(f32::from);
            speed = data.speed_kph;
            if let Some(heart) = data.heart_rate_bpm {
                note = format!("hr={heart}");
            }
        } else if uuid == CSC_MEASUREMENT_UUID
            && let Ok(data) = CscMeasurement::parse(bytes)
        {
            cadence = data.crank.and_then(|crank| {
                self.last_csc_crank
                    .and_then(|previous| crank_cadence_rpm(previous, crank))
            });
            speed = data.wheel.and_then(|wheel| {
                self.last_csc_wheel.and_then(|previous| {
                    wheel_speed_kph(previous, wheel, self.config.wheel_circumference_m)
                })
            });
        }
        self.trace_row("rx", &channel, &hex, fec_page, power, cadence, speed, &note);
    }

    #[allow(clippy::too_many_arguments)]
    fn trace_row(
        &mut self,
        dir: &str,
        channel: &str,
        bytes_hex: &str,
        fec_page: Option<u8>,
        power_w: Option<i32>,
        cadence_rpm: Option<f32>,
        speed_kph: Option<f32>,
        note: &str,
    ) {
        if !self.trace.is_recording() {
            return;
        }
        self.trace.record(TraceRow {
            mono_ms: self.mono_ms,
            dir,
            channel,
            bytes_hex,
            fec_page,
            power_w,
            cadence_rpm,
            speed_kph,
            note,
        });
    }
}

fn channel_name(uuid: Uuid) -> String {
    if uuid == INDOOR_BIKE_DATA_UUID {
        "ibd".to_string()
    } else if uuid == CYCLING_POWER_MEASUREMENT_UUID {
        "cps".to_string()
    } else if uuid == FEC_NOTIFY_UUID {
        "fec".to_string()
    } else if uuid == FITNESS_MACHINE_CONTROL_POINT_UUID {
        "ftms-cp".to_string()
    } else if uuid == FITNESS_MACHINE_STATUS_UUID {
        "ftms-status".to_string()
    } else if uuid == HEART_RATE_MEASUREMENT_UUID {
        "hr".to_string()
    } else if uuid == CSC_MEASUREMENT_UUID {
        "csc".to_string()
    } else if uuid == WAHOO_TRAINER_CONTROL_UUID {
        "wahoo".to_string()
    } else if uuid == ZWIFT_TRAINER_NOTIFY_UUID || uuid == ZWIFT_TRAINER_RESPONSE_UUID {
        "zwift".to_string()
    } else {
        uuid.to_string()
    }
}

fn wahoo_rx_note(bytes: &[u8]) -> String {
    let Ok(response) = WahooResponse::parse(bytes) else {
        return String::new();
    };
    let what = match response.request_opcode {
        WAHOO_OP_UNLOCK => "unlock",
        WAHOO_OP_SET_SIM_PARAMETERS => "sim parameters",
        WAHOO_OP_SET_SIM_GRADE => "grade",
        WAHOO_OP_SET_ERG_POWER => "target-power",
        _ => "command",
    };
    if response.is_success() {
        format!("{what} ok")
    } else {
        format!("{what} result={:02x}", response.result_code)
    }
}

fn zwift_simulation(grade_pct: f32, config: &crate::config::TrainerConfig) -> ZwiftHubCommand {
    ZwiftHubCommand::SetSimulation(ZwiftSimulation {
        wind_speed_mps: 0.0,
        grade_pct,
        cw_kg_per_m: config.cw_kg_per_m,
        crr: config.crr,
    })
}

fn total_mass_kg(config: &crate::config::TrainerConfig) -> f32 {
    finite_kg(config.rider_mass_kg).unwrap_or(0.0) + finite_kg(config.bike_mass_kg).unwrap_or(0.0)
}

fn user_configuration(config: &crate::config::TrainerConfig) -> UserConfiguration {
    UserConfiguration {
        user_weight_kg: finite_kg(config.rider_mass_kg),
        bike_weight_kg: finite_kg(config.bike_mass_kg),
        wheel_diameter_offset_mm: None,
        wheel_diameter_m: None,
        gear_ratio: None,
    }
}

fn finite_kg(kg: Option<f32>) -> Option<f32> {
    kg.filter(|kg| kg.is_finite())
}

fn grade_changed(previous: f32, next: f32, min_delta: f32) -> bool {
    (next - previous).abs() + 1.0e-4 >= min_delta
}

fn non_negative_watts(watts: i16) -> u16 {
    u16::try_from(watts).unwrap_or(0)
}

fn remember<T: Copy>(slot: &mut Option<Stamp<T>>, value: T, now_ms: u64) {
    *slot = Some(Stamp {
        value,
        at_ms: now_ms,
    });
}

#[cfg(test)]
fn fresh<T: Copy>(
    slot: &Option<Stamp<T>>,
    now_ms: u64,
    staleness: std::time::Duration,
) -> Option<T> {
    let stamp = slot.as_ref()?;
    let age = std::time::Duration::from_millis(now_ms.saturating_sub(stamp.at_ms));
    if sample_is_fresh(age, staleness) {
        Some(stamp.value)
    } else {
        None
    }
}

fn clock<T: Copy>(slot: Option<Stamp<T>>) -> Option<FieldClock<T>> {
    slot.map(|stamp| FieldClock {
        value: stamp.value,
        at_ms: stamp.at_ms,
    })
}

#[cfg(test)]
#[path = "session_tests.rs"]
mod tests;
