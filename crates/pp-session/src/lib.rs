//! Ride orchestration for Penguin Pass.
//!
//! [`Session`] owns the course [`pp_course::Ride`], the active trainer, the
//! optional companion dashboard, and a copy of [`Settings`]. Godot calls
//! [`Session::tick`] once per frame. That call does not wait on Bluetooth or
//! the network.
//!
//! ```
//! use pp_session::{ActiveSource, Session, Settings};
//!
//! let settings = Settings {
//!     dashboard_enabled: false,
//!     ..Settings::default()
//! };
//! let mut session = Session::new(settings);
//! assert!(matches!(session.status().source, ActiveSource::Simulated));
//! let frame = session.tick(0.0);
//! assert_eq!(frame.elapsed_s, 0.0);
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod coach;
mod connection;
mod course_sel;
mod dash;
mod events;
mod group;
mod heart;
mod link;
mod play;
mod readout;
mod room;
mod session;
mod settings;
mod signal;
mod stats;
mod trace;
mod zones;

pub use coach::{
    CoachError, CoachProfile, CoachSnapshot, CriticalPower, MAX_RECENT_RIDES, PEAK_DURATIONS_S,
    PeakPowerCurve, RideLogEntry, RiderPhenotype, TrendDirection, TrendSummary, compute_trends,
    estimate_tss,
};
pub use connection::{ConnectionStatus, LinkPhase, ResistanceMode, plain_failure};
pub use course_sel::{
    CourseChoice, CourseOption, ENDLESS_START_M, GeneratedGeometry, GeneratorField, PreparedRoad,
    RidePhase, RouteEntry, default_generator_catalog_index, generator_theme_label,
    generator_themes, prepare_road, refresh_generator_option,
};
pub use events::{EVENT_QUEUE_CAP, RideEvent};
pub use heart::{BleHeartRateFactory, HeartRateFactory, SensorEntry};
pub use link::{BleTrainerFactory, TrainerFactory, TrainerLink};
pub use play::{
    ActivePowerup, ActiveSegment, BadgeView, FishView, GhostView, PlayView, ProfileView,
    SegmentInfo,
};
pub use play::{
    FTP_TEST_ROUTE_ID, FTP_TEST_WORKOUT_ID, WorkoutBar, WorkoutSummary, ftp_test_selected,
};
pub use pp_arcade::PowerupKind;
pub use pp_bots::BotState;
pub use pp_cast::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, CastVideoFrame, RideCommand,
    VideoPixelFormat,
};
pub use pp_core::{RiderProfile, Telemetry};
pub use pp_course::Course;
pub use pp_course::PathSample;
pub use pp_net::{
    Friend, JoinTarget, Lobby, LobbyCaps, LobbyListing, PeerId, RideMode, RideState, Rules,
    Visibility, parse_address,
};
pub use pp_routegen::{EndlessRoute, TerrainPreset};
pub use pp_segments::{SegmentKind, StoredCourse};
pub use pp_strava::StravaState;
pub use pp_trainer::{ConnectionState, DiscoveredTrainer, SessionMode, Trainer, TrainerError};
pub use pp_workout::{
    PlanProgress, PlanSession, TrainingPlan, WorkoutResult, WorkoutView, builtin_plans, find_plan,
};
pub use readout::{LiveReadout, MAX_POWER_WINDOW_S, POWER_AVERAGE_WINDOW_S};
pub use room::{ShotLobby, TogetherResult, TogetherRider, TogetherStatus};
pub use session::{
    ActiveSource, AheadPoint, CourseFacts, DASHBOARD_PROFILE_STEP_M, DashboardRun, PAIRING_HOLD_S,
    PairingEntry, REMEMBERED_TRAINER_WAIT_S, SIM_PEDAL_CADENCE_RPM, SIM_POWER_MAX_W,
    SIM_POWER_STEP_W, Session, SessionOptions, SessionStatus,
};
pub use settings::{
    DEFAULT_BIKE_MASS_KG, DEFAULT_BOT_POWER_PCT, DEFAULT_DASHBOARD_PORT, DEFAULT_FTP_W,
    DEFAULT_MUSIC_VOLUME, DEFAULT_RIDER_MASS_KG, DEFAULT_TRAINER_DIFFICULTY,
    DEFAULT_VIEW_DISTANCE_M, DEFAULT_WHEEL_CIRCUMFERENCE_M, LoadedSettings, MAX_BIKE_MASS_KG,
    MAX_BOT_POWER_PCT, MAX_CAST_DELAY_S, MAX_DASHBOARD_PORT, MAX_DISPLAY_NAME_CHARS, MAX_FTP_W,
    MAX_LTHR_BPM, MAX_MAX_HR_BPM, MAX_MUSIC_VOLUME, MAX_RESTING_HR_BPM, MAX_RIDER_MASS_KG,
    MAX_TRAINER_DIFFICULTY, MAX_VIEW_DISTANCE_M, MAX_WHEEL_CIRCUMFERENCE_M, MIN_BIKE_MASS_KG,
    MIN_BOT_POWER_PCT, MIN_DASHBOARD_PORT, MIN_FTP_W, MIN_LTHR_BPM, MIN_MAX_HR_BPM,
    MIN_MUSIC_VOLUME, MIN_RESTING_HR_BPM, MIN_RIDER_MASS_KG, MIN_TRAINER_DIFFICULTY,
    MIN_VIEW_DISTANCE_M, MIN_WHEEL_CIRCUMFERENCE_M, Settings, SettingsError, VIEW_DISTANCE_STEP_M,
    WHEEL_CIRCUMFERENCE_STEP_M, clamp_view_distance_m,
};
pub use signal::{
    SIGNAL_FAIR_DBM, SIGNAL_GOOD_DBM, SIGNAL_STRONG_DBM, SIGNAL_WEAK_DBM, signal_bars, signal_word,
};
pub use stats::{LapRecord, MOVING_SPEED_MPS, RideSummary, SegmentResult, energy_kcal_from_j};
pub use zones::{
    HeartProfile, HeartZone, HeartZoneMethod, PowerZone, heart_zone, heart_zone_bounds, power_zone,
};
