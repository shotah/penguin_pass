//! Persisted rider and game preferences.
//!
//! The file is TOML so a person can edit it. [`Settings::load`] never fails
//! the game: a missing file is the default settings, and a broken file is the
//! default settings plus a warning. The broken file is left in place until
//! the next [`Settings::save`].

use std::fs;
use std::path::{Path, PathBuf};

use pp_cast::CastQuality;
use pp_core::RiderProfile;
use serde::de::{self, Deserializer, Visitor};
use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::course_sel::CourseChoice;
use crate::zones::HeartProfile;

/// Lowest accepted rider mass, in kilograms.
pub const MIN_RIDER_MASS_KG: f32 = 30.0;
/// Highest accepted rider mass, in kilograms.
pub const MAX_RIDER_MASS_KG: f32 = 200.0;
/// Default rider mass, in kilograms.
pub const DEFAULT_RIDER_MASS_KG: f32 = 75.0;

/// Lowest accepted bicycle mass, in kilograms. Does not include the rider.
pub const MIN_BIKE_MASS_KG: f32 = 4.0;
/// Highest accepted bicycle mass, in kilograms. Does not include the rider.
pub const MAX_BIKE_MASS_KG: f32 = 30.0;
/// Default bicycle mass, in kilograms. Does not include the rider.
pub const DEFAULT_BIKE_MASS_KG: f32 = 9.0;

/// Lowest accepted functional threshold power, in watts.
pub const MIN_FTP_W: u16 = 50;
/// Highest accepted functional threshold power, in watts.
pub const MAX_FTP_W: u16 = 600;
/// Default functional threshold power, in watts.
pub const DEFAULT_FTP_W: u16 = 200;

/// Lowest trainer difficulty. `0.0` sends a flat grade to the trainer.
pub const MIN_TRAINER_DIFFICULTY: f32 = 0.0;
/// Highest trainer difficulty. `1.0` sends the real road grade.
pub const MAX_TRAINER_DIFFICULTY: f32 = 1.0;
/// Default trainer difficulty, as a fraction of the real road grade.
pub const DEFAULT_TRAINER_DIFFICULTY: f32 = 0.5;
/// Longest trainer grade offset for Google Cast playback, in seconds.
pub const MAX_CAST_DELAY_S: f32 = 12.0;

/// Lowest TCP port the companion dashboard may bind.
pub const MIN_DASHBOARD_PORT: u16 = 1024;
/// Highest TCP port the companion dashboard may bind.
pub const MAX_DASHBOARD_PORT: u16 = 65535;
/// Default TCP port for the companion dashboard.
pub const DEFAULT_DASHBOARD_PORT: u16 = 7878;

/// Lowest music volume. `0` is silent.
pub const MIN_MUSIC_VOLUME: u8 = 0;
/// Highest music volume.
pub const MAX_MUSIC_VOLUME: u8 = 100;
/// Default music volume, on a scale of 0 to 100.
pub const DEFAULT_MUSIC_VOLUME: u8 = 60;
/// Default coach announcer volume, on a scale of 0 to 100.
///
/// Louder than the music and effects defaults so spoken lines stay clear.
pub const DEFAULT_ANNOUNCER_VOLUME: u8 = 95;

/// Lowest terrain view distance around the rider, in metres.
pub const MIN_VIEW_DISTANCE_M: u16 = 512;
/// Highest terrain view distance around the rider, in metres.
pub const MAX_VIEW_DISTANCE_M: u16 = 2560;
/// Step between stored view-distance values, in metres.
pub const VIEW_DISTANCE_STEP_M: u16 = 128;
/// Default terrain view distance around the rider, in metres.
pub const DEFAULT_VIEW_DISTANCE_M: u16 = 1024;

/// Lowest accepted resting heart rate, in beats per minute.
pub const MIN_RESTING_HR_BPM: u8 = 30;
/// Highest accepted resting heart rate, in beats per minute.
pub const MAX_RESTING_HR_BPM: u8 = 110;
/// Lowest accepted maximum heart rate, in beats per minute.
pub const MIN_MAX_HR_BPM: u8 = 120;
/// Highest accepted maximum heart rate, in beats per minute.
pub const MAX_MAX_HR_BPM: u8 = 230;
/// Lowest accepted lactate-threshold heart rate, in beats per minute.
pub const MIN_LTHR_BPM: u8 = 100;
/// Highest accepted lactate-threshold heart rate, in beats per minute.
pub const MAX_LTHR_BPM: u8 = 215;

const HEADER: &str = "\
# Penguin Pass settings
#
# Masses are kilograms. ftp_w is watts. trainer_difficulty is the fraction
# of the real road grade sent to the trainer (0.0 to 1.0). On-screen speed
# always uses the real grade. This only scales what the legs feel.
# dashboard_port is a TCP port from 1024 to 65535.
# control_trainer: when false, the game only reads the trainer and never sends grade.
# Delete last_trainer_id to forget the remembered trainer.
# course: \"penguin_pass\", or { terrain = \"desert\", distance_km = 10, seed = 7 }.
# terrain is flat, rolling, mountain, or desert. A missing course is Penguin Pass.
# A saved course that cannot be built falls back to Penguin Pass.
# course_reversed: when true, that course is ridden backward. Missing loads as false.
# view_distance_m is how far terrain stays loaded around the rider, from 512
# to 2560 metres in steps of 128. Missing loads as 1024.
# music_volume, ambient_volume, effects_volume, and announcer_volume are 0 to 100.
# music_folder is the player's own folder of music files.
# rider_breathing: when true, a quiet breath follows the effort. Off when missing.
# announcer is off, male, male_reduced, female, or female_reduced. Male when missing.
# announcer_volume is the coach voice level. Missing loads as 95.
# Delete music_folder to choose no folder. A folder that is not on disk is kept.
# rider is the on-screen rider name, such as nils or sigrid. Unknown names are kept.
# zwift_controllers: when true, the game looks for Zwift controllers.
# openbikecontrol: when true, the game looks for OpenBikeControl remotes.
# heart_rate_id and heart_rate_name remember a heart-rate strap. Delete them to forget it.
# rides_folder is where FIT ride files are written. Delete it to use a rides folder
# next to the settings file.
# arcade: when true (the default), the ride has fish and powerups.
# ghost: when true (the default), the ride shows the stored ghost. Recording continues either way.
# minimap: when true (the default), the ride HUD shows the corner course map. Off hides only the map.
# kit is default, or a kit id such as kit-sunrise. Missing or blank loads as default.
# time_of_day is auto, day, dawn, sunset, or night. Missing loads as auto.
# weather is clear, auto, light-clouds, cloudy, heavy-clouds, rain, snow, or fog. Missing loads as clear.
# bots_count is how many computer riders to put on the road, from 0 to 24. 0 turns them off.
# bot_riders is classic or all. classic keeps the grounded human peloton. all mixes in unlockable riders.
# bike is the cosmetic frame id: all-rounder, aero, gravel, classic-steel, or tt.
# strava_auto_upload: when true (the default), a saved ride is sent to Strava if the rider is connected.
# display_name is the name other riders see. Blank or missing stays empty.
# share_heart: when true, heart rate is sent to other riders. Off when missing.
# resting_hr_bpm, max_hr_bpm, and lthr_bpm personalize heart-rate zones. Omit when unknown.
# resting_hr_bpm is 30 to 110. max_hr_bpm is 120 to 230. lthr_bpm is 100 to 215.
# cast_quality is 1080p or 720p for Google Cast TV streaming. Missing loads as 1080p.
# cast_delay_s delays trainer grades during Google Cast only (0 to 12 seconds, 0 is off).
";

/// Rider, trainer, and display preferences.
///
/// Construct with [`Settings::default`], [`Settings::load`], or a struct
/// update. Values outside the documented range are corrected by
/// [`Settings::normalized`], [`Settings::load`], [`Settings::save`], and
/// [`crate::Session::apply_settings`]. A finite value outside the range is
/// moved to the nearest bound. NaN is replaced with the field default,
/// because it has no nearest bound. `+infinity` uses the upper bound and
/// `-infinity` uses the lower bound.
///
/// `trainer_difficulty` is the fraction of the real road grade sent to the
/// trainer. On-screen speed always uses the real grade. This field only
/// scales what the legs feel.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Settings {
    /// Rider mass, in kilograms. Valid range [`MIN_RIDER_MASS_KG`] to [`MAX_RIDER_MASS_KG`].
    #[serde(
        default = "default_rider_mass_kg",
        deserialize_with = "de_rider_mass_kg"
    )]
    pub rider_mass_kg: f32,
    /// Bicycle mass, in kilograms, not including the rider.
    ///
    /// Valid range [`MIN_BIKE_MASS_KG`] to [`MAX_BIKE_MASS_KG`].
    #[serde(default = "default_bike_mass_kg", deserialize_with = "de_bike_mass_kg")]
    pub bike_mass_kg: f32,
    /// Functional threshold power, in watts. Valid range [`MIN_FTP_W`] to [`MAX_FTP_W`].
    #[serde(default = "default_ftp_w", deserialize_with = "de_ftp_w")]
    pub ftp_w: u16,
    /// Fraction of the real road grade sent to the trainer, from `0.0` to `1.0`.
    ///
    /// On-screen speed always uses the real grade. This only scales what the
    /// legs feel. `0.0` holds the trainer flat. `1.0` sends the road grade
    /// unchanged. The default is [`DEFAULT_TRAINER_DIFFICULTY`].
    #[serde(
        default = "default_trainer_difficulty",
        deserialize_with = "de_trainer_difficulty"
    )]
    pub trainer_difficulty: f32,
    /// Bluetooth address or name fragment to reconnect on the next launch.
    ///
    /// `None` when the rider has not connected a trainer yet. Blank text is
    /// stored as `None`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_trainer_id: Option<String>,
    /// Whether the LAN companion dashboard is served.
    #[serde(alias = "tv_dashboard_enabled", default = "default_true")]
    pub dashboard_enabled: bool,
    /// TCP port for the companion dashboard. Valid range [`MIN_DASHBOARD_PORT`] to [`MAX_DASHBOARD_PORT`].
    #[serde(
        alias = "tv_dashboard_port",
        default = "default_dashboard_port",
        deserialize_with = "de_dashboard_port"
    )]
    pub dashboard_port: u16,
    /// Google Cast HLS stream resolution. `1080p` or `720p`.
    ///
    /// Missing from older files, which load as `1080p`. Unknown text normalizes
    /// to `1080p`.
    #[serde(default = "default_cast_quality")]
    pub cast_quality: String,
    /// Delay trainer grades to match Google Cast playback, in seconds. Zero disables it.
    #[serde(default, deserialize_with = "de_cast_delay_s")]
    pub cast_delay_s: f32,
    /// Whether the game window starts in fullscreen. The session stores this;
    /// Godot applies it to the window.
    #[serde(default = "default_true")]
    pub fullscreen: bool,
    /// How far terrain stays loaded around the rider, in metres.
    ///
    /// Valid range [`MIN_VIEW_DISTANCE_M`] to [`MAX_VIEW_DISTANCE_M`], in steps
    /// of [`VIEW_DISTANCE_STEP_M`]. The default is [`DEFAULT_VIEW_DISTANCE_M`].
    /// Missing from older files loads the default. The session only stores it.
    #[serde(
        default = "default_view_distance_m",
        deserialize_with = "de_view_distance_m"
    )]
    pub view_distance_m: u16,
    /// Whether the game controls the trainer's resistance.
    ///
    /// When `true` (the default), the session asks for the Fitness Machine
    /// control point and sends the scaled road grade. When `false`, the game
    /// only reads power, cadence, and heart rate. It never takes control and
    /// never sends a grade, so the trainer stays in whatever mode the rider
    /// set on it.
    #[serde(default = "default_true")]
    pub control_trainer: bool,
    /// Course to load on the next launch.
    ///
    /// Missing from older files, which load as the Penguin Pass JSON route.
    /// A value that does not parse also loads as Penguin Pass, and the warning
    /// names it. Building the course happens when the session starts.
    #[serde(default = "default_course")]
    pub course: CourseChoice,
    /// Ride [`Self::course`] backward.
    ///
    /// Missing from older files, which load as `false`. Forward and reverse
    /// personal bests are stored separately.
    #[serde(default)]
    pub course_reversed: bool,
    /// Playback volume for the rider's music, from 0 to 100.
    ///
    /// The default is [`DEFAULT_MUSIC_VOLUME`]. Godot applies this to the
    /// player. The session only stores it.
    #[serde(default = "default_music_volume", deserialize_with = "de_music_volume")]
    pub music_volume: u8,
    /// Ambience bus, from 0 to 100. Same curve as [`Self::music_volume`].
    ///
    /// Missing from older files, which load as [`DEFAULT_MUSIC_VOLUME`].
    #[serde(default = "default_music_volume", deserialize_with = "de_music_volume")]
    pub ambient_volume: u8,
    /// Effects bus, from 0 to 100. Same curve as [`Self::music_volume`].
    ///
    /// Missing from older files, which load as [`DEFAULT_MUSIC_VOLUME`].
    #[serde(default = "default_music_volume", deserialize_with = "de_music_volume")]
    pub effects_volume: u8,
    /// Coach announcer volume, from 0 to 100. Same curve as [`Self::music_volume`].
    ///
    /// Missing from older files, which load as [`DEFAULT_ANNOUNCER_VOLUME`].
    #[serde(
        default = "default_announcer_volume",
        deserialize_with = "de_music_volume"
    )]
    pub announcer_volume: u8,
    /// Quiet breathing that follows effort. Off unless the rider turns it on.
    ///
    /// Missing from older files, which load as `false`.
    #[serde(default)]
    pub rider_breathing: bool,
    /// Spoken ride cues. `off`, `male`, `male_reduced`, `female`, or `female_reduced`.
    ///
    /// Male is Puck. Female is Zephyr. Reduced keeps the same voice and speaks
    /// less often. Missing from older files, which load as `male`. Blank or
    /// unknown values load as `male`.
    #[serde(default = "default_announcer")]
    pub announcer: String,
    /// Folder of music files the rider picked.
    ///
    /// `None` when no folder has been chosen. A path that is not on disk is
    /// kept. [`Settings::missing_music_folder`] reports that case.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub music_folder: Option<PathBuf>,
    /// On-screen rider name.
    ///
    /// The usual names are `nils` and `sigrid`. Any other text is kept.
    /// Missing from older files, which load as `nils`.
    #[serde(default = "default_rider_name")]
    pub rider: String,
    /// Whether the game should look for Zwift controllers.
    ///
    /// Missing from older files, which load as `false`.
    #[serde(default)]
    pub zwift_controllers: bool,
    /// Whether the game should look for OpenBikeControl remotes.
    ///
    /// Missing from older files, which load as `false`.
    #[serde(default)]
    pub openbikecontrol: bool,
    /// Bluetooth address of the remembered heart-rate strap.
    ///
    /// `None` when the rider has not connected a strap, or has forgotten it.
    /// Blank text is stored as `None`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub heart_rate_id: Option<String>,
    /// Advertised name of the remembered heart-rate strap.
    ///
    /// `None` when no strap is remembered. Blank text is stored as `None`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub heart_rate_name: Option<String>,
    /// Directory for saved FIT rides.
    ///
    /// `None` uses a `rides` folder next to the settings file. A missing
    /// directory is created on the first save. Blank text is stored as `None`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rides_folder: Option<PathBuf>,
    /// Fish and powerups.
    ///
    /// Missing from older files, which load as `true`.
    #[serde(default = "default_true")]
    pub arcade: bool,
    /// Show the stored ghost while recording still runs.
    ///
    /// Missing from older files, which load as `true`. `false` hides the ghost
    /// and still records one.
    #[serde(default = "default_true")]
    pub ghost: bool,
    /// Corner course plan on the ride HUD.
    ///
    /// Missing from older files, which load as `true`. `false` hides the map
    /// and leaves the skyline and next-kilometre chart.
    #[serde(default = "default_true")]
    pub minimap: bool,
    /// Kit laid over the chosen rider. `default` keeps that rider's colours.
    ///
    /// Missing from older files, which load as `default`.
    #[serde(default = "default_kit")]
    pub kit: String,
    /// Sky preset. `day`, `auto`, `dawn`, `sunset`, or `night`.
    ///
    /// Missing from older files, which load as `day`.
    #[serde(default = "default_time_of_day")]
    pub time_of_day: String,
    /// Weather preset. `clear`, `auto`, `cloudy`, `rain`, `snow`, or `fog`.
    ///
    /// Missing from older files, which load as `clear`.
    #[serde(default = "default_weather")]
    pub weather: String,
    /// Computer riders on the road. `0` turns them off. Clamped to `0..=24`.
    ///
    /// Missing from older files, which load as 8.
    #[serde(default = "default_bots_count")]
    pub bots_count: u8,
    /// Computer rider cast. `classic` is the grounded human peloton. `all`
    /// mixes in Tier-2 unlockable presets on the road.
    ///
    /// Missing from older files, which load as `classic`.
    #[serde(default = "default_bot_riders")]
    pub bot_riders: String,
    /// Cosmetic bicycle frame id for the player.
    ///
    /// Missing from older files, which load as `all-rounder`.
    #[serde(default = "default_bike")]
    pub bike: String,
    /// Upload a saved FIT ride when Strava is connected.
    ///
    /// Missing from older files, which load as `true`.
    #[serde(default = "default_true")]
    pub strava_auto_upload: bool,
    /// Name other riders see. Empty when the rider has not chosen one.
    ///
    /// Missing from older files, which load as empty. A blank value is stored
    /// as empty. The room uses `Rider` when this is blank; the file does not.
    #[serde(default = "default_display_name")]
    pub display_name: String,
    /// Send heart rate to other riders.
    ///
    /// Missing from older files, which load as `false`.
    #[serde(default = "default_share_heart")]
    pub share_heart: bool,
    /// Resting heart rate, in beats per minute, for Karvonen zones.
    ///
    /// Missing from older files, which load as `None`.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "de_resting_hr_bpm"
    )]
    pub resting_hr_bpm: Option<u8>,
    /// Maximum heart rate, in beats per minute.
    ///
    /// Missing from older files, which load as `None`.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "de_max_hr_bpm"
    )]
    pub max_hr_bpm: Option<u8>,
    /// Lactate-threshold heart rate, in beats per minute.
    ///
    /// Missing from older files, which load as `None`.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "de_lthr_bpm"
    )]
    pub lthr_bpm: Option<u8>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            rider_mass_kg: default_rider_mass_kg(),
            bike_mass_kg: default_bike_mass_kg(),
            ftp_w: default_ftp_w(),
            trainer_difficulty: default_trainer_difficulty(),
            last_trainer_id: None,
            dashboard_enabled: default_true(),
            dashboard_port: default_dashboard_port(),
            cast_quality: default_cast_quality(),
            cast_delay_s: 0.0,
            fullscreen: default_true(),
            view_distance_m: default_view_distance_m(),
            control_trainer: default_true(),
            course: default_course(),
            course_reversed: false,
            music_volume: default_music_volume(),
            ambient_volume: default_music_volume(),
            effects_volume: default_music_volume(),
            announcer_volume: default_announcer_volume(),
            rider_breathing: false,
            announcer: default_announcer(),
            music_folder: None,
            rider: default_rider_name(),
            zwift_controllers: false,
            openbikecontrol: false,
            heart_rate_id: None,
            heart_rate_name: None,
            rides_folder: None,
            arcade: default_true(),
            ghost: default_true(),
            minimap: default_true(),
            kit: default_kit(),
            time_of_day: default_time_of_day(),
            weather: default_weather(),
            bots_count: default_bots_count(),
            bot_riders: default_bot_riders(),
            bike: default_bike(),
            strava_auto_upload: default_true(),
            display_name: default_display_name(),
            share_heart: default_share_heart(),
            resting_hr_bpm: None,
            max_hr_bpm: None,
            lthr_bpm: None,
        }
    }
}

const fn default_rider_mass_kg() -> f32 {
    DEFAULT_RIDER_MASS_KG
}

const fn default_bike_mass_kg() -> f32 {
    DEFAULT_BIKE_MASS_KG
}

const fn default_ftp_w() -> u16 {
    DEFAULT_FTP_W
}

const fn default_trainer_difficulty() -> f32 {
    DEFAULT_TRAINER_DIFFICULTY
}

const fn default_dashboard_port() -> u16 {
    DEFAULT_DASHBOARD_PORT
}

fn default_cast_quality() -> String {
    CastQuality::FullHd1080.as_str().to_owned()
}

const fn default_true() -> bool {
    true
}

fn default_course() -> CourseChoice {
    CourseChoice::json_route("penguin_pass")
}

const fn default_music_volume() -> u8 {
    DEFAULT_MUSIC_VOLUME
}

const fn default_announcer_volume() -> u8 {
    DEFAULT_ANNOUNCER_VOLUME
}

const fn default_view_distance_m() -> u16 {
    DEFAULT_VIEW_DISTANCE_M
}

/// Clamp and snap a view distance to [`MIN_VIEW_DISTANCE_M`],
/// [`MAX_VIEW_DISTANCE_M`], and [`VIEW_DISTANCE_STEP_M`].
#[must_use]
pub fn clamp_view_distance_m(value: u16) -> u16 {
    let clamped = round_u16(
        f64::from(value),
        DEFAULT_VIEW_DISTANCE_M,
        MIN_VIEW_DISTANCE_M,
        MAX_VIEW_DISTANCE_M,
    );
    snap_view_distance_m(clamped)
}

fn snap_view_distance_m(value: u16) -> u16 {
    let offset = value.saturating_sub(MIN_VIEW_DISTANCE_M);
    let remainder = offset % VIEW_DISTANCE_STEP_M;
    if remainder == 0 {
        return value;
    }
    let lower = value - remainder;
    let upper = lower.saturating_add(VIEW_DISTANCE_STEP_M);
    if upper > MAX_VIEW_DISTANCE_M {
        return lower.max(MIN_VIEW_DISTANCE_M);
    }
    if remainder < VIEW_DISTANCE_STEP_M / 2 {
        lower.max(MIN_VIEW_DISTANCE_M)
    } else {
        upper
    }
}

fn clamp_volume(volume: u8) -> u8 {
    u8::try_from(round_u16(
        f64::from(volume),
        u16::from(DEFAULT_MUSIC_VOLUME),
        u16::from(MIN_MUSIC_VOLUME),
        u16::from(MAX_MUSIC_VOLUME),
    ))
    .unwrap_or(DEFAULT_MUSIC_VOLUME)
}

fn default_kit() -> String {
    "default".to_owned()
}

fn default_time_of_day() -> String {
    "auto".to_owned()
}

fn default_weather() -> String {
    "clear".to_owned()
}

const fn default_bots_count() -> u8 {
    8
}

fn default_bot_riders() -> String {
    "classic".to_owned()
}

fn default_announcer() -> String {
    "male".to_owned()
}

fn normalize_announcer(raw: &str) -> String {
    let trimmed = raw.trim();
    if trimmed.eq_ignore_ascii_case("off") {
        "off".to_owned()
    } else if trimmed.eq_ignore_ascii_case("male") {
        "male".to_owned()
    } else if trimmed.eq_ignore_ascii_case("male_reduced") {
        "male_reduced".to_owned()
    } else if trimmed.eq_ignore_ascii_case("female") {
        "female".to_owned()
    } else if trimmed.eq_ignore_ascii_case("female_reduced") {
        "female_reduced".to_owned()
    } else {
        default_announcer()
    }
}

fn announcer_note(key: &str, value: &toml::Value) -> Option<String> {
    let text = value.as_str()?;
    let trimmed = text.trim();
    if trimmed.is_empty() {
        return Some(format!("{key} was blank; using male"));
    }
    if trimmed.eq_ignore_ascii_case("off")
        || trimmed.eq_ignore_ascii_case("male")
        || trimmed.eq_ignore_ascii_case("male_reduced")
        || trimmed.eq_ignore_ascii_case("female")
        || trimmed.eq_ignore_ascii_case("female_reduced")
    {
        None
    } else {
        Some(format!("{key} was not recognized; using male"))
    }
}

fn default_bike() -> String {
    "all-rounder".to_owned()
}

fn default_rider_name() -> String {
    "nils".to_owned()
}

fn default_display_name() -> String {
    String::new()
}

const fn default_share_heart() -> bool {
    false
}

impl Settings {
    /// Copy with every field inside its valid range.
    ///
    /// Finite out-of-range numbers move to the nearest bound. NaN becomes the
    /// field default. Infinities move to the corresponding bound. A blank
    /// `last_trainer_id` becomes `None`.
    #[must_use]
    pub fn normalized(&self) -> Self {
        let mut settings = self.clone();
        settings.rider_mass_kg = clamp_f32(
            f64::from(settings.rider_mass_kg),
            DEFAULT_RIDER_MASS_KG,
            MIN_RIDER_MASS_KG,
            MAX_RIDER_MASS_KG,
        );
        settings.bike_mass_kg = clamp_f32(
            f64::from(settings.bike_mass_kg),
            DEFAULT_BIKE_MASS_KG,
            MIN_BIKE_MASS_KG,
            MAX_BIKE_MASS_KG,
        );
        settings.ftp_w = round_u16(
            f64::from(settings.ftp_w),
            DEFAULT_FTP_W,
            MIN_FTP_W,
            MAX_FTP_W,
        );
        settings.trainer_difficulty = clamp_f32(
            f64::from(settings.trainer_difficulty),
            DEFAULT_TRAINER_DIFFICULTY,
            MIN_TRAINER_DIFFICULTY,
            MAX_TRAINER_DIFFICULTY,
        );
        settings.dashboard_port = round_u16(
            f64::from(settings.dashboard_port),
            DEFAULT_DASHBOARD_PORT,
            MIN_DASHBOARD_PORT,
            MAX_DASHBOARD_PORT,
        );
        if settings
            .last_trainer_id
            .as_ref()
            .is_some_and(|id| id.trim().is_empty())
        {
            settings.last_trainer_id = None;
        }
        settings.music_volume = clamp_volume(settings.music_volume);
        settings.ambient_volume = clamp_volume(settings.ambient_volume);
        settings.effects_volume = clamp_volume(settings.effects_volume);
        settings.announcer_volume = clamp_volume(settings.announcer_volume);
        settings.view_distance_m = clamp_view_distance_m(settings.view_distance_m);
        if settings.music_folder.as_ref().is_some_and(|path| {
            path.as_os_str().is_empty() || path.to_string_lossy().trim().is_empty()
        }) {
            settings.music_folder = None;
        }
        if settings.rider.trim().is_empty() {
            settings.rider = default_rider_name();
        }
        if settings.kit.trim().is_empty() {
            settings.kit = default_kit();
        }
        if settings.time_of_day.trim().is_empty() {
            settings.time_of_day = default_time_of_day();
        } else {
            settings.time_of_day = settings.time_of_day.trim().to_owned();
        }
        if settings.weather.trim().is_empty() {
            settings.weather = default_weather();
        } else {
            settings.weather = settings.weather.trim().to_owned();
        }
        settings.bots_count = settings.bots_count.min(24);
        if settings.bike.trim().is_empty() {
            settings.bike = default_bike();
        } else {
            settings.bike = settings.bike.trim().to_owned();
        }
        settings.bot_riders = if settings.bot_riders.trim().eq_ignore_ascii_case("all") {
            "all".to_owned()
        } else {
            "classic".to_owned()
        };
        settings.announcer = normalize_announcer(&settings.announcer);
        if settings.display_name.trim().is_empty() {
            settings.display_name.clear();
        }
        if settings
            .heart_rate_id
            .as_ref()
            .is_some_and(|id| id.trim().is_empty())
        {
            settings.heart_rate_id = None;
        }
        if settings
            .heart_rate_name
            .as_ref()
            .is_some_and(|name| name.trim().is_empty())
        {
            settings.heart_rate_name = None;
        }
        if settings.rides_folder.as_ref().is_some_and(|path| {
            path.as_os_str().is_empty() || path.to_string_lossy().trim().is_empty()
        }) {
            settings.rides_folder = None;
        }
        settings.resting_hr_bpm = settings
            .resting_hr_bpm
            .map(|bpm| bpm.clamp(MIN_RESTING_HR_BPM, MAX_RESTING_HR_BPM));
        settings.max_hr_bpm = settings
            .max_hr_bpm
            .map(|bpm| bpm.clamp(MIN_MAX_HR_BPM, MAX_MAX_HR_BPM));
        settings.lthr_bpm = settings
            .lthr_bpm
            .map(|bpm| bpm.clamp(MIN_LTHR_BPM, MAX_LTHR_BPM));
        settings.cast_quality = CastQuality::parse(settings.cast_quality.trim())
            .as_str()
            .to_owned();
        settings.cast_delay_s =
            clamp_f32(f64::from(settings.cast_delay_s), 0.0, 0.0, MAX_CAST_DELAY_S);
        settings
    }

    /// The chosen music folder when it is not on disk.
    ///
    /// `None` when no folder is set or the path exists. The stored path is
    /// left as it is either way, so the menu can say the folder is missing
    /// without forgetting the rider's choice.
    #[must_use]
    pub fn missing_music_folder(&self) -> Option<&Path> {
        self.music_folder.as_deref().filter(|path| !path.exists())
    }

    /// Rider profile for [`pp_course::Ride`], using these masses and FTP.
    ///
    /// CdA and Crr stay at [`RiderProfile`]'s defaults. The numbers are
    /// normalized first, so a NaN mass does not reach the physics.
    #[must_use]
    pub fn rider_profile(&self) -> RiderProfile {
        let settings = self.normalized();
        let defaults = RiderProfile::default();
        RiderProfile {
            rider_mass_kg: settings.rider_mass_kg,
            bike_mass_kg: settings.bike_mass_kg,
            cda_m2: defaults.cda_m2,
            crr: defaults.crr,
            ftp_w: settings.ftp_w,
        }
    }

    /// Heart-rate inputs for [`crate::heart_zone`] and the coaching snapshot.
    #[must_use]
    pub fn heart_profile(&self) -> HeartProfile {
        let settings = self.normalized();
        HeartProfile {
            resting_bpm: settings.resting_hr_bpm,
            max_bpm: settings.max_hr_bpm,
            lthr_bpm: settings.lthr_bpm,
        }
    }

    /// Read settings from `path`.
    ///
    /// A missing file yields [`Settings::default`] and no warning. An
    /// unreadable or malformed file yields defaults and a warning, and the
    /// file is not rewritten. Unknown keys are ignored. Missing keys use
    /// their defaults. Out-of-range and non-finite values are corrected as
    /// in [`Settings::normalized`], and the warning names each correction.
    #[must_use]
    pub fn load(path: impl AsRef<Path>) -> LoadedSettings {
        let path = path.as_ref();
        let text = match fs::read_to_string(path) {
            Ok(text) => text,
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
                return LoadedSettings {
                    settings: Settings::default(),
                    warning: None,
                };
            }
            Err(err) => {
                return LoadedSettings {
                    settings: Settings::default(),
                    warning: Some(format!("could not read {}: {err}", path.display())),
                };
            }
        };
        match parse_settings(&text) {
            Ok((settings, notes)) => LoadedSettings {
                settings,
                warning: join_notes(&notes),
            },
            Err(err) => LoadedSettings {
                settings: Settings::default(),
                warning: Some(format!("could not parse {}: {err}", path.display())),
            },
        }
    }

    /// Write these settings to `path`, creating the parent directory if needed.
    ///
    /// The write goes to a temporary file in the same directory and is then
    /// renamed over `path`, so a crash cannot leave a half-written settings
    /// file. The temporary file is removed if the rename fails. Values are
    /// normalized before they are written. This is the only file I/O the
    /// session performs on the caller's thread.
    ///
    /// # Errors
    ///
    /// Returns [`SettingsError`] when the directory cannot be created, the
    /// bytes cannot be written, or the rename fails.
    pub fn save(&self, path: impl AsRef<Path>) -> Result<(), SettingsError> {
        let path = path.as_ref();
        let body = encode(&self.normalized())?;
        pp_core::atomic_write(path, body.as_bytes()).map_err(|err| match err {
            pp_core::AtomicWriteError::CreateDir(source) => SettingsError::CreateDir(source),
            pp_core::AtomicWriteError::Write(source) => SettingsError::Write(source),
            pp_core::AtomicWriteError::Rename(source) => SettingsError::Rename(source),
        })
    }
}

/// Settings read from disk, plus a warning when the file was not used as written.
#[derive(Debug, Clone, PartialEq)]
pub struct LoadedSettings {
    /// Settings to use. Defaults when the file was missing or unusable.
    pub settings: Settings,
    /// Why the file was missing data or could not be trusted.
    ///
    /// `None` when the file was missing, empty, or fully usable. Corrections
    /// of out-of-range or non-finite fields are reported here and are not
    /// applied back to the file until [`Settings::save`].
    pub warning: Option<String>,
}

/// Why [`Settings::save`] could not replace the file.
#[derive(Debug, Error)]
pub enum SettingsError {
    /// The parent directory could not be created.
    #[error("could not create settings directory: {0}")]
    CreateDir(#[source] std::io::Error),
    /// The temporary file could not be written.
    #[error("could not write settings file: {0}")]
    Write(#[source] std::io::Error),
    /// The temporary file could not be renamed over the destination.
    #[error("could not replace settings file: {0}")]
    Rename(#[source] std::io::Error),
    /// The settings could not be encoded as TOML.
    #[error("could not encode settings: {0}")]
    Encode(#[source] toml::ser::Error),
}

fn encode(settings: &Settings) -> Result<String, SettingsError> {
    let body = toml::to_string_pretty(settings).map_err(SettingsError::Encode)?;
    Ok(format!("{HEADER}\n{body}"))
}

fn join_notes(notes: &[String]) -> Option<String> {
    if notes.is_empty() {
        None
    } else {
        Some(notes.join("; "))
    }
}

fn parse_settings(text: &str) -> Result<(Settings, Vec<String>), String> {
    if text.trim().is_empty() {
        return Ok((Settings::default(), Vec::new()));
    }
    let quoted = quote_non_finite(text);
    let value: toml::Value = toml::from_str(&quoted).map_err(|err| err.to_string())?;
    let notes = notes_from(&value)?;
    let settings: Settings = toml::from_str(&quoted).map_err(|err| err.to_string())?;
    Ok((settings.normalized(), notes))
}

fn notes_from(value: &toml::Value) -> Result<Vec<String>, String> {
    let Some(table) = value.as_table() else {
        return Err("settings file must be a TOML table".to_owned());
    };
    let mut notes = Vec::new();
    for (key, item) in table {
        match key.as_str() {
            "rider_mass_kg" => note_f32(
                &mut notes,
                key,
                item,
                DEFAULT_RIDER_MASS_KG,
                MIN_RIDER_MASS_KG,
                MAX_RIDER_MASS_KG,
            )?,
            "bike_mass_kg" => note_f32(
                &mut notes,
                key,
                item,
                DEFAULT_BIKE_MASS_KG,
                MIN_BIKE_MASS_KG,
                MAX_BIKE_MASS_KG,
            )?,
            "trainer_difficulty" => note_f32(
                &mut notes,
                key,
                item,
                DEFAULT_TRAINER_DIFFICULTY,
                MIN_TRAINER_DIFFICULTY,
                MAX_TRAINER_DIFFICULTY,
            )?,
            "ftp_w" => note_u16(&mut notes, key, item, DEFAULT_FTP_W, MIN_FTP_W, MAX_FTP_W)?,
            "dashboard_port" | "tv_dashboard_port" => note_u16(
                &mut notes,
                key,
                item,
                DEFAULT_DASHBOARD_PORT,
                MIN_DASHBOARD_PORT,
                MAX_DASHBOARD_PORT,
            )?,
            "dashboard_enabled"
            | "tv_dashboard_enabled"
            | "fullscreen"
            | "control_trainer"
            | "arcade"
            | "ghost"
            | "minimap"
            | "rider_breathing"
            | "strava_auto_upload"
            | "course_reversed"
            | "share_heart" => {
                expect_bool(key, item)?;
            }
            "last_trainer_id" => expect_string(key, item)?,
            "course" if CourseChoice::from_toml(item).is_none() => {
                notes.push("course could not be read; using Penguin Pass".to_owned());
            }
            "view_distance_m" => note_u16(
                &mut notes,
                key,
                item,
                DEFAULT_VIEW_DISTANCE_M,
                MIN_VIEW_DISTANCE_M,
                MAX_VIEW_DISTANCE_M,
            )?,
            "music_volume" | "ambient_volume" | "effects_volume" => note_u16(
                &mut notes,
                key,
                item,
                u16::from(DEFAULT_MUSIC_VOLUME),
                u16::from(MIN_MUSIC_VOLUME),
                u16::from(MAX_MUSIC_VOLUME),
            )?,
            "announcer_volume" => note_u16(
                &mut notes,
                key,
                item,
                u16::from(DEFAULT_ANNOUNCER_VOLUME),
                u16::from(MIN_MUSIC_VOLUME),
                u16::from(MAX_MUSIC_VOLUME),
            )?,
            "music_folder" => expect_string(key, item)?,
            "cast_quality" => expect_string(key, item)?,
            "cast_delay_s" => note_f32(&mut notes, key, item, 0.0, 0.0, MAX_CAST_DELAY_S)?,
            "announcer" => {
                expect_string(key, item)?;
                if let Some(note) = announcer_note(key, item) {
                    notes.push(note);
                }
            }
            "rider" | "heart_rate_id" | "heart_rate_name" | "rides_folder" | "time_of_day"
            | "weather" | "display_name" | "bike" | "bot_riders" => {
                expect_string(key, item)?;
            }
            "bots_count" => note_u16(&mut notes, key, item, 8, 0, 24)?,
            "resting_hr_bpm" => note_optional_u8(
                &mut notes,
                key,
                item,
                MIN_RESTING_HR_BPM,
                MAX_RESTING_HR_BPM,
            )?,
            "max_hr_bpm" => {
                note_optional_u8(&mut notes, key, item, MIN_MAX_HR_BPM, MAX_MAX_HR_BPM)?
            }
            "lthr_bpm" => note_optional_u8(&mut notes, key, item, MIN_LTHR_BPM, MAX_LTHR_BPM)?,
            "zwift_controllers" | "openbikecontrol" => expect_bool(key, item)?,
            _ => {}
        }
    }
    Ok(notes)
}

fn note_f32(
    notes: &mut Vec<String>,
    key: &str,
    value: &toml::Value,
    default: f32,
    min: f32,
    max: f32,
) -> Result<(), String> {
    let number = as_number(value).ok_or_else(|| format!("{key} must be a number"))?;
    if let Some(note) = f32_note(key, number, default, min, max) {
        notes.push(note);
    }
    Ok(())
}

fn note_u16(
    notes: &mut Vec<String>,
    key: &str,
    value: &toml::Value,
    default: u16,
    min: u16,
    max: u16,
) -> Result<(), String> {
    let number = as_number(value).ok_or_else(|| format!("{key} must be a number"))?;
    if let Some(note) = u16_note(key, number, default, min, max) {
        notes.push(note);
    }
    Ok(())
}

fn note_optional_u8(
    notes: &mut Vec<String>,
    key: &str,
    value: &toml::Value,
    min: u8,
    max: u8,
) -> Result<(), String> {
    let number = as_number(value).ok_or_else(|| format!("{key} must be a number"))?;
    if let Some(note) = u8_note(key, number, min, max) {
        notes.push(note);
    }
    Ok(())
}

fn u8_note(key: &str, value: f64, min: u8, max: u8) -> Option<String> {
    let clamped = clamp_u8(value, min, max);
    adjustment(key, value, f64::from(clamped), format!("{min}..={max}"))
}

fn f32_note(key: &str, value: f64, default: f32, min: f32, max: f32) -> Option<String> {
    let clamped = clamp_f32(value, default, min, max);
    adjustment(key, value, f64::from(clamped), default)
}

fn u16_note(key: &str, value: f64, default: u16, min: u16, max: u16) -> Option<String> {
    let clamped = round_u16(value, default, min, max);
    adjustment(key, value, f64::from(clamped), default)
}

fn adjustment(
    key: &str,
    value: f64,
    clamped: f64,
    default: impl std::fmt::Display,
) -> Option<String> {
    if value.is_nan() {
        return Some(format!("{key} was not a number and was reset to {default}"));
    }
    if (clamped - value).abs() < 1e-4 {
        return None;
    }
    Some(format!("{key} {value} was clamped to {clamped}"))
}

fn expect_bool(key: &str, value: &toml::Value) -> Result<(), String> {
    if value.as_bool().is_some() {
        Ok(())
    } else {
        Err(format!("{key} must be true or false"))
    }
}

fn expect_string(key: &str, value: &toml::Value) -> Result<(), String> {
    if value.as_str().is_some() {
        Ok(())
    } else {
        Err(format!("{key} must be a string"))
    }
}

fn as_number(value: &toml::Value) -> Option<f64> {
    match value {
        toml::Value::Float(number) => Some(*number),
        toml::Value::Integer(number) => Some(*number as f64),
        toml::Value::String(text) => parse_loose_str(text),
        _ => None,
    }
}

fn parse_loose_str(text: &str) -> Option<f64> {
    let text = text.trim();
    match text.to_ascii_lowercase().as_str() {
        "nan" | "+nan" | "-nan" => Some(f64::NAN),
        "inf" | "+inf" | "infinity" | "+infinity" => Some(f64::INFINITY),
        "-inf" | "-infinity" => Some(f64::NEG_INFINITY),
        _ => text.parse().ok(),
    }
}

fn clamp_f32(value: f64, default: f32, min: f32, max: f32) -> f32 {
    if value.is_nan() {
        return default;
    }
    if value == f64::INFINITY {
        return max;
    }
    if value == f64::NEG_INFINITY {
        return min;
    }
    let value = value as f32;
    if value.is_nan() {
        return default;
    }
    if value == f32::INFINITY {
        return max;
    }
    if value == f32::NEG_INFINITY {
        return min;
    }
    value.clamp(min, max)
}

fn round_u16(value: f64, default: u16, min: u16, max: u16) -> u16 {
    if value.is_nan() {
        return default;
    }
    if value == f64::INFINITY {
        return max;
    }
    if value == f64::NEG_INFINITY || value <= 0.0 {
        return min;
    }
    if value >= f64::from(u16::MAX) {
        return max;
    }
    let rounded = value.round();
    if rounded >= f64::from(u16::MAX) {
        return max;
    }
    let whole = rounded as u16;
    whole.clamp(min, max)
}

struct LooseVisitor;

impl Visitor<'_> for LooseVisitor {
    type Value = f64;

    fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("a number")
    }

    fn visit_i64<E: de::Error>(self, value: i64) -> Result<f64, E> {
        Ok(value as f64)
    }

    fn visit_u64<E: de::Error>(self, value: u64) -> Result<f64, E> {
        Ok(value as f64)
    }

    fn visit_f64<E: de::Error>(self, value: f64) -> Result<f64, E> {
        Ok(value)
    }

    fn visit_str<E: de::Error>(self, value: &str) -> Result<f64, E> {
        parse_loose_str(value).ok_or_else(|| E::custom(format!("invalid number {value:?}")))
    }

    fn visit_string<E: de::Error>(self, value: String) -> Result<f64, E> {
        self.visit_str(&value)
    }
}

fn de_f32<'de, D>(deserializer: D, default: f32, min: f32, max: f32) -> Result<f32, D::Error>
where
    D: Deserializer<'de>,
{
    let value = deserializer.deserialize_any(LooseVisitor)?;
    Ok(clamp_f32(value, default, min, max))
}

fn de_u16<'de, D>(deserializer: D, default: u16, min: u16, max: u16) -> Result<u16, D::Error>
where
    D: Deserializer<'de>,
{
    let value = deserializer.deserialize_any(LooseVisitor)?;
    Ok(round_u16(value, default, min, max))
}

fn de_rider_mass_kg<'de, D: Deserializer<'de>>(deserializer: D) -> Result<f32, D::Error> {
    de_f32(
        deserializer,
        DEFAULT_RIDER_MASS_KG,
        MIN_RIDER_MASS_KG,
        MAX_RIDER_MASS_KG,
    )
}

fn de_bike_mass_kg<'de, D: Deserializer<'de>>(deserializer: D) -> Result<f32, D::Error> {
    de_f32(
        deserializer,
        DEFAULT_BIKE_MASS_KG,
        MIN_BIKE_MASS_KG,
        MAX_BIKE_MASS_KG,
    )
}

fn de_trainer_difficulty<'de, D: Deserializer<'de>>(deserializer: D) -> Result<f32, D::Error> {
    de_f32(
        deserializer,
        DEFAULT_TRAINER_DIFFICULTY,
        MIN_TRAINER_DIFFICULTY,
        MAX_TRAINER_DIFFICULTY,
    )
}

fn de_cast_delay_s<'de, D: Deserializer<'de>>(deserializer: D) -> Result<f32, D::Error> {
    de_f32(deserializer, 0.0, 0.0, MAX_CAST_DELAY_S)
}

fn de_ftp_w<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u16, D::Error> {
    de_u16(deserializer, DEFAULT_FTP_W, MIN_FTP_W, MAX_FTP_W)
}

fn de_dashboard_port<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u16, D::Error> {
    de_u16(
        deserializer,
        DEFAULT_DASHBOARD_PORT,
        MIN_DASHBOARD_PORT,
        MAX_DASHBOARD_PORT,
    )
}

fn de_music_volume<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u8, D::Error> {
    let volume = de_u16(
        deserializer,
        u16::from(DEFAULT_MUSIC_VOLUME),
        u16::from(MIN_MUSIC_VOLUME),
        u16::from(MAX_MUSIC_VOLUME),
    )?;
    Ok(u8::try_from(volume).unwrap_or(DEFAULT_MUSIC_VOLUME))
}

fn de_view_distance_m<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u16, D::Error> {
    de_u16(
        deserializer,
        DEFAULT_VIEW_DISTANCE_M,
        MIN_VIEW_DISTANCE_M,
        MAX_VIEW_DISTANCE_M,
    )
}

fn clamp_u8(value: f64, min: u8, max: u8) -> u8 {
    if value.is_nan() {
        return min;
    }
    if value == f64::INFINITY {
        return max;
    }
    if value == f64::NEG_INFINITY || value <= 0.0 {
        return min;
    }
    if value >= f64::from(u8::MAX) {
        return max;
    }
    (value.round() as u8).clamp(min, max)
}

fn de_optional_u8<'de, D: Deserializer<'de>>(
    deserializer: D,
    min: u8,
    max: u8,
) -> Result<Option<u8>, D::Error> {
    let value = <Option<f64>>::deserialize(deserializer)?;
    Ok(value.map(|number| clamp_u8(number, min, max)))
}

fn de_resting_hr_bpm<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Option<u8>, D::Error> {
    de_optional_u8(deserializer, MIN_RESTING_HR_BPM, MAX_RESTING_HR_BPM)
}

fn de_max_hr_bpm<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Option<u8>, D::Error> {
    de_optional_u8(deserializer, MIN_MAX_HR_BPM, MAX_MAX_HR_BPM)
}

fn de_lthr_bpm<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Option<u8>, D::Error> {
    de_optional_u8(deserializer, MIN_LTHR_BPM, MAX_LTHR_BPM)
}

/// Quote bare `nan` and `inf` tokens. Standard TOML rejects them, and a hand
/// edit should be clamped rather than treated as a broken file.
fn quote_non_finite(src: &str) -> String {
    let chars: Vec<char> = src.chars().collect();
    let mut out = String::with_capacity(src.len());
    let mut index = 0;
    while index < chars.len() {
        match chars[index] {
            '#' => index = copy_comment(&chars, index, &mut out),
            '"' => index = copy_basic_string(&chars, index, &mut out),
            '\'' => index = copy_literal_string(&chars, index, &mut out),
            _ => {
                if let Some((quoted, len)) = non_finite_at(&chars, index) {
                    out.push_str(quoted);
                    index += len;
                } else {
                    out.push(chars[index]);
                    index += 1;
                }
            }
        }
    }
    out
}

fn copy_comment(chars: &[char], start: usize, out: &mut String) -> usize {
    copy_while(chars, start, out, |ch| ch != '\n')
}

fn copy_basic_string(chars: &[char], start: usize, out: &mut String) -> usize {
    let mut index = start;
    out.push(chars[index]);
    index += 1;
    while index < chars.len() {
        let ch = chars[index];
        out.push(ch);
        index += 1;
        if ch == '\\' {
            if index < chars.len() {
                out.push(chars[index]);
                index += 1;
            }
            continue;
        }
        if ch == '"' {
            break;
        }
    }
    index
}

fn copy_literal_string(chars: &[char], start: usize, out: &mut String) -> usize {
    let mut index = start + 1;
    out.push('\'');
    while index < chars.len() {
        let ch = chars[index];
        out.push(ch);
        index += 1;
        if ch == '\'' {
            break;
        }
    }
    index
}

fn copy_while(
    chars: &[char],
    start: usize,
    out: &mut String,
    pred: impl Fn(char) -> bool,
) -> usize {
    let mut index = start;
    while index < chars.len() && pred(chars[index]) {
        out.push(chars[index]);
        index += 1;
    }
    index
}

fn non_finite_at(chars: &[char], index: usize) -> Option<(&'static str, usize)> {
    const WORDS: &[(&str, &str)] = &[
        ("+infinity", "\"+inf\""),
        ("-infinity", "\"-inf\""),
        ("infinity", "\"+inf\""),
        ("+nan", "\"nan\""),
        ("-nan", "\"nan\""),
        ("+inf", "\"+inf\""),
        ("-inf", "\"-inf\""),
        ("nan", "\"nan\""),
        ("inf", "\"+inf\""),
    ];
    for (word, quoted) in WORDS {
        let len = word.len();
        if starts_with_ignore_ascii_case(chars, index, word) && token_edges(chars, index, len) {
            return Some((quoted, len));
        }
    }
    None
}

fn starts_with_ignore_ascii_case(chars: &[char], index: usize, word: &str) -> bool {
    let bytes = word.as_bytes();
    if chars.len().saturating_sub(index) < bytes.len() {
        return false;
    }
    chars[index..index + bytes.len()]
        .iter()
        .zip(bytes)
        .all(|(ch, byte)| {
            ch.is_ascii() && ch.to_ascii_lowercase() as u8 == byte.to_ascii_lowercase()
        })
}

fn token_edges(chars: &[char], start: usize, len: usize) -> bool {
    let before_ok = start == 0 || is_token_edge(chars[start - 1]);
    let end = start + len;
    let after_ok = end >= chars.len() || is_token_edge(chars[end]);
    before_ok && after_ok
}

fn is_token_edge(ch: char) -> bool {
    !ch.is_ascii_alphanumeric() && ch != '_'
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDir(PathBuf);

    impl TempDir {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "pp-session-{}-{}",
                std::process::id(),
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .expect("clock")
                    .as_nanos()
            ));
            fs::create_dir_all(&path).expect("temp dir");
            Self(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn write(dir: &TempDir, name: &str, text: &str) -> PathBuf {
        let path = dir.path().join(name);
        fs::write(&path, text).expect("write fixture");
        path
    }

    fn tmp_files(dir: &Path) -> Vec<String> {
        fs::read_dir(dir)
            .expect("read dir")
            .map(|entry| {
                entry
                    .expect("dir entry")
                    .file_name()
                    .to_string_lossy()
                    .into_owned()
            })
            .filter(|name| name.contains(".tmp"))
            .collect()
    }

    #[test]
    fn defaults_match_a_typical_rider() {
        let settings = Settings::default();
        assert_eq!(settings.rider_mass_kg, 75.0);
        assert_eq!(settings.bike_mass_kg, 9.0);
        assert_eq!(settings.ftp_w, 200);
        assert_eq!(settings.trainer_difficulty, 0.5);
        assert_eq!(settings.last_trainer_id, None);
        assert!(settings.dashboard_enabled);
        assert_eq!(settings.dashboard_port, 7878);
        assert!(settings.fullscreen);
        assert!(settings.control_trainer);
        assert_eq!(settings.music_volume, 60);
        assert_eq!(settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);
        assert_eq!(settings.music_folder, None);
        assert_eq!(settings.rider, "nils");
        assert!(!settings.zwift_controllers);
        assert!(!settings.openbikecontrol);
        assert_eq!(settings.heart_rate_id, None);
        assert_eq!(settings.heart_rate_name, None);
        assert_eq!(settings.rides_folder, None);
        assert!(settings.arcade);
        assert!(settings.ghost);
        assert!(settings.minimap);
        assert_eq!(settings.time_of_day, "auto");
        assert_eq!(settings.weather, "clear");
        assert_eq!(settings.bots_count, 8);
        assert_eq!(settings.bot_riders, "classic");
        assert_eq!(settings.bike, "all-rounder");
        assert!(settings.strava_auto_upload);
        assert!(!settings.course_reversed);
        assert_eq!(settings.display_name, "");
        assert!(!settings.share_heart);
        assert_eq!(settings.cast_quality, "1080p");
        assert_eq!(settings.announcer, "male");
        assert_eq!(settings.announcer_volume, DEFAULT_ANNOUNCER_VOLUME);

        let profile = settings.rider_profile();
        let defaults = RiderProfile::default();
        assert_eq!(profile.rider_mass_kg, 75.0);
        assert_eq!(profile.bike_mass_kg, 9.0);
        assert_eq!(profile.ftp_w, 200);
        assert_eq!(profile.cda_m2, defaults.cda_m2);
        assert_eq!(profile.crr, defaults.crr);
    }

    #[test]
    fn round_trip_through_a_temp_file() {
        let dir = TempDir::new();
        let path = dir.path().join("nested").join("penguin-pass.toml");
        let settings = Settings {
            rider_mass_kg: 82.5,
            bike_mass_kg: 8.0,
            ftp_w: 275,
            trainer_difficulty: 0.8,
            last_trainer_id: Some("AA:BB:CC:DD:EE:FF".to_owned()),
            dashboard_enabled: false,
            dashboard_port: 9000,
            fullscreen: false,
            control_trainer: false,
            course: CourseChoice::generated_v1(pp_routegen::TerrainPreset::Desert, 10, 7),
            course_reversed: true,
            music_volume: 40,
            ambient_volume: 25,
            effects_volume: 80,
            announcer_volume: 90,
            rider_breathing: true,
            announcer: "female".to_owned(),
            music_folder: Some(PathBuf::from("/music/rides")),
            rider: "sigrid".to_owned(),
            zwift_controllers: true,
            openbikecontrol: true,
            heart_rate_id: Some("AA:BB:CC:DD:EE:FF".to_owned()),
            heart_rate_name: Some("HRM-Dual".to_owned()),
            rides_folder: Some(PathBuf::from("/tmp/penguin-rides")),
            arcade: false,
            ghost: false,
            minimap: false,
            kit: "kit-sunrise".to_owned(),
            time_of_day: "sunset".to_owned(),
            weather: "rain".to_owned(),
            bots_count: 3,
            bot_riders: "all".to_owned(),
            bike: "aero".to_owned(),
            strava_auto_upload: false,
            display_name: String::new(),
            share_heart: false,
            resting_hr_bpm: None,
            max_hr_bpm: None,
            lthr_bpm: None,
            cast_quality: "720p".to_owned(),
            cast_delay_s: 3.5,
            view_distance_m: 1280,
        };

        settings.save(&path).expect("save");
        let text = fs::read_to_string(&path).expect("read back");
        assert!(text.starts_with('#'), "{text}");
        assert!(text.contains("what the legs feel"), "{text}");
        assert!(text.contains("trainer_difficulty"), "{text}");
        assert!(text.contains("terrain"), "{text}");
        assert!(text.contains("penguin_pass"), "{text}");
        assert!(text.contains("music_volume"), "{text}");
        assert!(text.contains("view_distance_m"), "{text}");
        assert!(text.contains("music_folder"), "{text}");
        assert!(text.contains("sigrid"), "{text}");
        assert!(text.contains("zwift_controllers"), "{text}");
        assert!(text.contains("openbikecontrol"), "{text}");
        assert!(text.contains("heart_rate_id"), "{text}");
        assert!(text.contains("arcade"), "{text}");
        assert!(text.contains("ghost"), "{text}");
        assert!(text.contains("minimap"), "{text}");
        assert!(text.contains("kit-sunrise"), "{text}");
        assert!(text.contains("sunset"), "{text}");
        assert!(text.contains("rain"), "{text}");
        assert!(text.contains("bots_count"), "{text}");
        assert!(text.contains("bot_riders"), "{text}");
        assert!(text.contains("bike"), "{text}");
        assert!(text.contains("strava_auto_upload"), "{text}");
        assert!(text.contains("course_reversed = true"), "{text}");
        assert!(tmp_files(path.parent().expect("parent")).is_empty());

        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings, settings.normalized());
    }

    #[test]
    fn display_name_and_share_heart_default_blank_and_round_trip() {
        let dir = TempDir::new();
        let missing = Settings::load(dir.path().join("missing.toml"));
        assert_eq!(missing.warning, None);
        assert_eq!(missing.settings.display_name, "");
        assert!(!missing.settings.share_heart);

        let older = write(&dir, "older-name.toml", "rider = \"nils\"\n");
        let loaded = Settings::load(&older);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings.display_name, "");
        assert!(!loaded.settings.share_heart);

        let blank = Settings {
            display_name: "   ".to_owned(),
            share_heart: true,
            ..Settings::default()
        };
        assert_eq!(blank.normalized().display_name, "");
        assert!(blank.normalized().share_heart);

        let settings = Settings {
            display_name: "Ada".to_owned(),
            share_heart: true,
            ..Settings::default()
        };
        let path = dir.path().join("name.toml");
        settings.save(&path).expect("save");
        let again = Settings::load(&path);
        assert_eq!(again.warning, None);
        assert_eq!(again.settings.display_name, "Ada");
        assert!(again.settings.share_heart);
    }

    #[test]
    fn minimap_defaults_on_and_explicit_off_round_trips() {
        let dir = TempDir::new();
        let older = write(&dir, "older.toml", "rider = \"nils\"\n");
        let loaded = Settings::load(&older);
        assert!(loaded.settings.minimap);

        let off = write(&dir, "off.toml", "minimap = false\n");
        let loaded = Settings::load(&off);
        assert!(!loaded.settings.minimap);

        let settings = Settings {
            minimap: false,
            ..Settings::default()
        };
        let path = dir.path().join("minimap.toml");
        settings.save(&path).expect("save");
        let again = Settings::load(&path);
        assert!(!again.settings.minimap);
    }

    #[test]
    fn a_missing_kit_loads_as_default_and_a_chosen_kit_round_trips() {
        let dir = TempDir::new();
        let older = dir.path().join("older.toml");
        fs::write(&older, "rider = \"nils\"\n").expect("write");
        let loaded = Settings::load(&older);
        assert_eq!(loaded.settings.kit, "default");

        let settings = Settings {
            kit: "kit-glacier".to_owned(),
            ..Settings::default()
        };
        let path = dir.path().join("kit.toml");
        settings.save(&path).expect("save");
        let again = Settings::load(&path);
        assert_eq!(again.settings.kit, "kit-glacier");

        let blank = Settings {
            kit: "  ".to_owned(),
            ..Settings::default()
        };
        assert_eq!(blank.normalized().kit, "default");
    }

    #[test]
    fn missing_file_yields_defaults() {
        let dir = TempDir::new();
        let loaded = Settings::load(dir.path().join("missing.toml"));
        assert_eq!(loaded.settings, Settings::default());
        assert_eq!(loaded.warning, None);
    }

    #[test]
    fn malformed_file_yields_defaults_and_is_left_untouched() {
        let dir = TempDir::new();
        let syntax = write(&dir, "broken.toml", "rider_mass_kg = [\nthis is not toml\n");
        let before = fs::read_to_string(&syntax).expect("fixture");
        let loaded = Settings::load(&syntax);
        assert_eq!(loaded.settings, Settings::default());
        assert!(loaded.warning.is_some(), "expected a warning");
        assert_eq!(fs::read_to_string(&syntax).expect("still there"), before);

        let typed = write(&dir, "typed.toml", "fullscreen = \"yes\"\nftp_w = 240\n");
        let before = fs::read_to_string(&typed).expect("fixture");
        let loaded = Settings::load(&typed);
        assert_eq!(loaded.settings, Settings::default());
        assert!(
            loaded
                .warning
                .as_deref()
                .is_some_and(|warning| warning.contains("fullscreen")),
            "{:?}",
            loaded.warning
        );
        assert_eq!(fs::read_to_string(&typed).expect("still there"), before);
    }

    #[test]
    fn unreadable_path_yields_defaults_and_a_warning() {
        let dir = TempDir::new();
        let loaded = Settings::load(dir.path());
        assert_eq!(loaded.settings, Settings::default());
        assert!(loaded.warning.is_some(), "reading a directory should warn");
    }

    #[test]
    fn partial_file_uses_defaults_for_missing_keys() {
        let dir = TempDir::new();
        let path = write(
            &dir,
            "partial.toml",
            "# the word nan in a comment is not a value\nftp_w = 250\nunknown_hud = true\n",
        );
        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None, "{:?}", loaded.warning);
        assert_eq!(loaded.settings.ftp_w, 250);
        assert_eq!(loaded.settings.rider_mass_kg, 75.0);
        assert_eq!(loaded.settings.bike_mass_kg, 9.0);
        assert_eq!(loaded.settings.trainer_difficulty, 0.5);
        assert!(loaded.settings.dashboard_enabled);
        assert_eq!(loaded.settings.dashboard_port, 7878);
        assert!(loaded.settings.fullscreen);
        assert!(loaded.settings.control_trainer);
        assert_eq!(loaded.settings.last_trainer_id, None);
        assert_eq!(loaded.settings.course.route_id(), Some("penguin_pass"));
        assert_eq!(loaded.settings.music_volume, DEFAULT_MUSIC_VOLUME);
        assert_eq!(loaded.settings.music_folder, None);
        assert_eq!(loaded.settings.rider, "nils");
        assert!(!loaded.settings.zwift_controllers);
        assert!(!loaded.settings.openbikecontrol);
        assert_eq!(loaded.settings.heart_rate_id, None);
        assert_eq!(loaded.settings.heart_rate_name, None);
        assert_eq!(loaded.settings.rides_folder, None);
        assert!(loaded.settings.arcade);
        assert!(loaded.settings.ghost);
        assert!(loaded.settings.minimap);
        assert_eq!(loaded.settings.time_of_day, "auto");
        assert_eq!(loaded.settings.weather, "clear");
        assert_eq!(loaded.settings.bots_count, 8);
        assert!(loaded.settings.strava_auto_upload);
        assert!(!loaded.settings.course_reversed);
        assert!(loaded.settings.missing_music_folder().is_none());
    }

    #[test]
    fn bike_and_bot_riders_normalize_blanks() {
        let blank_bike = Settings {
            bike: "   ".to_owned(),
            ..Settings::default()
        };
        assert_eq!(blank_bike.normalized().bike, "all-rounder");

        let all_caps = Settings {
            bot_riders: "  ALL  ".to_owned(),
            ..Settings::default()
        };
        assert_eq!(all_caps.normalized().bot_riders, "all");

        let dir = TempDir::new();
        let path = write(
            &dir,
            "bike-bot.toml",
            "bike = \"\"\nbot_riders = \"classic\"\n",
        );
        let loaded = Settings::load(&path);
        assert_eq!(loaded.settings.bike, "all-rounder");
        assert_eq!(loaded.settings.bot_riders, "classic");
        assert!(loaded.warning.is_none());
    }

    #[test]
    fn bots_count_clamps_at_24() {
        let dir = TempDir::new();
        let path = write(&dir, "bots.toml", "bots_count = 40\n");
        let loaded = Settings::load(&path);
        assert_eq!(loaded.settings.bots_count, 24);
        assert!(
            loaded
                .warning
                .as_deref()
                .is_some_and(|warning| warning.contains("bots_count")),
            "{:?}",
            loaded.warning
        );
    }

    #[test]
    fn music_volume_clamps_and_a_missing_folder_is_kept() {
        let dir = TempDir::new();
        let path = write(
            &dir,
            "music.toml",
            "music_volume = 250\nmusic_folder = \"/no/such/penguin-pass-tunes\"\n",
        );
        let loaded = Settings::load(&path);
        assert_eq!(loaded.settings.music_volume, 100);
        assert_eq!(
            loaded.settings.music_folder.as_deref(),
            Some(Path::new("/no/such/penguin-pass-tunes"))
        );
        assert_eq!(
            loaded.settings.missing_music_folder(),
            Some(Path::new("/no/such/penguin-pass-tunes"))
        );
        let warning = loaded.warning.expect("volume was clamped");
        assert!(warning.contains("music_volume"), "{warning}");

        let present = dir.path().join("tunes");
        fs::create_dir(&present).expect("folder");
        let mut settings = loaded.settings;
        settings.music_folder = Some(present.clone());
        assert!(settings.missing_music_folder().is_none());
        settings.music_volume = 140;
        assert_eq!(settings.normalized().music_volume, 100);
        settings.music_folder = Some(PathBuf::from("   "));
        assert_eq!(settings.normalized().music_folder, None);
    }

    #[test]
    fn view_distance_m_defaults_clamps_snaps_and_round_trips() {
        let settings = Settings::default();
        assert_eq!(settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);

        let mut high = settings.clone();
        high.view_distance_m = 5000;
        assert_eq!(high.normalized().view_distance_m, MAX_VIEW_DISTANCE_M);

        let mut low = settings.clone();
        low.view_distance_m = 100;
        assert_eq!(low.normalized().view_distance_m, MIN_VIEW_DISTANCE_M);

        let mut off_step = settings.clone();
        off_step.view_distance_m = 600;
        assert_eq!(off_step.normalized().view_distance_m, 640);

        let dir = TempDir::new();
        let older = write(&dir, "older.toml", "music_volume = 10\n");
        let loaded = Settings::load(&older);
        assert_eq!(loaded.settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);

        let path = dir.path().join("view.toml");
        let saved = Settings {
            view_distance_m: 1536,
            ..Settings::default()
        };
        saved.save(&path).expect("save");
        let again = Settings::load(&path);
        assert_eq!(again.warning, None);
        assert_eq!(again.settings.view_distance_m, 1536);

        let clamped = write(&dir, "clamp.toml", "view_distance_m = 100\n");
        let loaded = Settings::load(&clamped);
        assert_eq!(loaded.settings.view_distance_m, MIN_VIEW_DISTANCE_M);
        let warning = loaded.warning.expect("view distance was clamped");
        assert!(warning.contains("view_distance_m"), "{warning}");
    }

    #[test]
    fn course_reversed_missing_is_false_and_a_bad_value_is_rejected() {
        let dir = TempDir::new();
        let missing = write(&dir, "older.toml", "ftp_w = 210\n");
        let loaded = Settings::load(&missing);
        assert!(!loaded.settings.course_reversed);
        assert_eq!(loaded.settings.ftp_w, 210);

        let path = dir.path().join("rev.toml");
        let settings = Settings {
            course_reversed: true,
            ..Settings::default()
        };
        settings.save(&path).expect("save");
        let again = Settings::load(&path);
        assert_eq!(again.warning, None);
        assert!(again.settings.course_reversed);

        let bad = write(
            &dir,
            "bad-rev.toml",
            "course_reversed = \"yes\"\nftp_w = 220\n",
        );
        let before = fs::read_to_string(&bad).expect("fixture");
        let loaded = Settings::load(&bad);
        assert_eq!(loaded.settings, Settings::default());
        assert!(
            loaded
                .warning
                .as_deref()
                .is_some_and(|warning| warning.contains("course_reversed")),
            "{:?}",
            loaded.warning
        );
        assert_eq!(fs::read_to_string(&bad).expect("still there"), before);
    }

    #[test]
    fn unreadable_course_keeps_the_rest_of_the_file() {
        let dir = TempDir::new();
        let path = write(&dir, "course.toml", "ftp_w = 250\ncourse = 4\n");
        let loaded = Settings::load(&path);
        assert_eq!(loaded.settings.ftp_w, 250);
        assert_eq!(loaded.settings.course.route_id(), Some("penguin_pass"));
        let warning = loaded.warning.expect("course warning");
        assert!(warning.contains("course"), "{warning}");
    }

    #[test]
    fn out_of_range_and_non_finite_values_are_clamped() {
        let dir = TempDir::new();
        let path = write(
            &dir,
            "wild.toml",
            "\
rider_mass_kg = 500
bike_mass_kg = -inf
ftp_w = nan
trainer_difficulty = inf
dashboard_port = 80
fullscreen = false
",
        );
        let original = fs::read_to_string(&path).expect("fixture");
        let loaded = Settings::load(&path);
        assert_eq!(fs::read_to_string(&path).expect("untouched"), original);
        assert_eq!(loaded.settings.rider_mass_kg, 200.0);
        assert_eq!(loaded.settings.bike_mass_kg, 4.0);
        assert_eq!(loaded.settings.ftp_w, 200);
        assert_eq!(loaded.settings.trainer_difficulty, 1.0);
        assert_eq!(loaded.settings.dashboard_port, 1024);
        assert!(!loaded.settings.fullscreen);
        let warning = loaded.warning.expect("corrections are reported");
        assert!(warning.contains("rider_mass_kg"), "{warning}");
        assert!(warning.contains("bike_mass_kg"), "{warning}");
        assert!(warning.contains("ftp_w"), "{warning}");
        assert!(warning.contains("trainer_difficulty"), "{warning}");
        assert!(warning.contains("dashboard_port"), "{warning}");

        let in_memory = Settings {
            rider_mass_kg: f32::NAN,
            bike_mass_kg: f32::NEG_INFINITY,
            trainer_difficulty: f32::INFINITY,
            ..Settings::default()
        };
        let normalized = in_memory.normalized();
        assert_eq!(normalized.rider_mass_kg, 75.0);
        assert_eq!(normalized.bike_mass_kg, 4.0);
        assert_eq!(normalized.trainer_difficulty, 1.0);

        let saved = dir.path().join("saved.toml");
        in_memory.save(&saved).expect("save clamps");
        let round = Settings::load(&saved);
        assert_eq!(round.warning, None, "{:?}", round.warning);
        assert_eq!(round.settings.rider_mass_kg, 75.0);
        assert_eq!(round.settings.bike_mass_kg, 4.0);
        assert_eq!(round.settings.trainer_difficulty, 1.0);
    }

    #[test]
    fn save_is_atomic_and_creates_the_parent_directory() {
        let dir = TempDir::new();
        let path = dir.path().join("a").join("b").join("penguin-pass.toml");
        assert!(!path.parent().expect("parent").exists());
        Settings::default().save(&path).expect("save");
        assert!(path.is_file());
        assert!(tmp_files(path.parent().expect("parent")).is_empty());
        assert!(tmp_files(dir.path()).is_empty());
    }

    #[test]
    fn audio_settings_round_trip_and_a_missing_key_uses_the_default() {
        let dir = TempDir::new();
        let path = dir.path().join("audio.toml");
        let settings = Settings {
            ambient_volume: 25,
            effects_volume: 80,
            announcer_volume: 85,
            rider_breathing: true,
            announcer: "male".to_owned(),
            ..Settings::default()
        };
        settings.save(&path).expect("save");
        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings.ambient_volume, 25);
        assert_eq!(loaded.settings.effects_volume, 80);
        assert_eq!(loaded.settings.announcer_volume, 85);
        assert!(loaded.settings.rider_breathing);
        assert_eq!(loaded.settings.announcer, "male");

        let older = write(&dir, "older-audio.toml", "music_volume = 10\n");
        let loaded = Settings::load(&older);
        assert_eq!(loaded.settings.music_volume, 10);
        assert_eq!(loaded.settings.ambient_volume, DEFAULT_MUSIC_VOLUME);
        assert_eq!(loaded.settings.effects_volume, DEFAULT_MUSIC_VOLUME);
        assert_eq!(loaded.settings.announcer_volume, DEFAULT_ANNOUNCER_VOLUME);
        assert!(!loaded.settings.rider_breathing);
        assert_eq!(loaded.settings.announcer, "male");

        let reduced = write(
            &dir,
            "reduced-announcer.toml",
            "announcer = \"female_reduced\"\n",
        );
        let loaded = Settings::load(&reduced);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings.announcer, "female_reduced");

        let junk = write(&dir, "junk-announcer.toml", "announcer = \"puck\"\n");
        let loaded = Settings::load(&junk);
        assert_eq!(loaded.settings.announcer, "male");
        let warning = loaded.warning.expect("unknown announcer");
        assert!(warning.contains("announcer"), "{warning}");

        let hot = write(
            &dir,
            "hot-audio.toml",
            "ambient_volume = 250\neffects_volume = 250\nannouncer_volume = 250\n",
        );
        let loaded = Settings::load(&hot);
        assert_eq!(loaded.settings.ambient_volume, 100);
        assert_eq!(loaded.settings.effects_volume, 100);
        assert_eq!(loaded.settings.announcer_volume, 100);
        let warning = loaded.warning.expect("out of range");
        assert!(warning.contains("ambient_volume"), "{warning}");
        assert!(warning.contains("effects_volume"), "{warning}");
        assert!(warning.contains("announcer_volume"), "{warning}");
    }

    #[test]
    fn legacy_tv_dashboard_keys_load_without_warnings() {
        let dir = TempDir::new();
        let path = write(
            &dir,
            "legacy.toml",
            "tv_dashboard_enabled = false\ntv_dashboard_port = 9000\n",
        );
        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None, "{:?}", loaded.warning);
        assert!(!loaded.settings.dashboard_enabled);
        assert_eq!(loaded.settings.dashboard_port, 9000);
    }

    #[test]
    fn heart_profile_round_trip_omission_and_clamping() {
        let dir = TempDir::new();
        let path = dir.path().join("heart.toml");
        let settings = Settings {
            resting_hr_bpm: Some(55),
            max_hr_bpm: Some(185),
            lthr_bpm: Some(160),
            ..Settings::default()
        };
        settings.save(&path).expect("save");
        let text = fs::read_to_string(&path).expect("read");
        assert!(text.contains("resting_hr_bpm = 55"), "{text}");
        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings.resting_hr_bpm, Some(55));
        assert_eq!(loaded.settings.max_hr_bpm, Some(185));
        assert_eq!(loaded.settings.lthr_bpm, Some(160));
        assert_eq!(
            loaded.settings.heart_profile(),
            HeartProfile {
                resting_bpm: Some(55),
                max_bpm: Some(185),
                lthr_bpm: Some(160),
            }
        );

        let older = write(&dir, "older-heart.toml", "ftp_w = 210\n");
        let legacy = Settings::load(&older);
        assert_eq!(legacy.settings.resting_hr_bpm, None);
        assert_eq!(legacy.settings.max_hr_bpm, None);
        assert_eq!(legacy.settings.lthr_bpm, None);

        let wild = write(
            &dir,
            "wild-heart.toml",
            "resting_hr_bpm = 10\nmax_hr_bpm = 300\nlthr_bpm = 50\n",
        );
        let clamped = Settings::load(&wild);
        assert_eq!(clamped.settings.resting_hr_bpm, Some(30));
        assert_eq!(clamped.settings.max_hr_bpm, Some(230));
        assert_eq!(clamped.settings.lthr_bpm, Some(100));
        let warning = clamped.warning.expect("clamp notes");
        assert!(warning.contains("resting_hr_bpm"), "{warning}");
        assert!(warning.contains("max_hr_bpm"), "{warning}");
        assert!(warning.contains("lthr_bpm"), "{warning}");
    }

    #[test]
    fn cast_settings_default_round_trip_and_normalize() {
        let defaults = Settings::default();
        assert_eq!(defaults.cast_quality, "1080p");
        assert_eq!(defaults.cast_delay_s, 0.0);

        let dir = TempDir::new();
        let path = dir.path().join("cast.toml");
        let settings = Settings {
            cast_quality: "720p".to_owned(),
            cast_delay_s: 3.5,
            ..Settings::default()
        };
        settings.save(&path).expect("save");
        let loaded = Settings::load(&path);
        assert_eq!(loaded.warning, None);
        assert_eq!(loaded.settings.cast_quality, "720p");
        assert_eq!(loaded.settings.cast_delay_s, 3.5);
        for (raw, expected) in [("99", MAX_CAST_DELAY_S), ("-2", 0.0), ("nan", 0.0)] {
            let settings: Settings = toml::from_str(&format!("cast_delay_s = {raw}")).unwrap();
            assert_eq!(settings.cast_delay_s, expected);
        }

        let mixed = Settings {
            cast_quality: "720P".to_owned(),
            ..Settings::default()
        };
        assert_eq!(mixed.normalized().cast_quality, "720p");

        let junk = Settings {
            cast_quality: "  4k  ".to_owned(),
            ..Settings::default()
        };
        assert_eq!(junk.normalized().cast_quality, "1080p");

        let blank = Settings {
            cast_quality: "   ".to_owned(),
            ..Settings::default()
        };
        assert_eq!(blank.normalized().cast_quality, "1080p");
    }

    #[test]
    fn failed_save_removes_the_temp_file() {
        let dir = TempDir::new();
        let path = dir.path().join("penguin-pass.toml");
        fs::create_dir(&path).expect("path is a directory");
        let error = Settings::default().save(&path);
        assert!(error.is_err(), "renaming onto a directory should fail");
        assert!(tmp_files(dir.path()).is_empty());
    }
}
