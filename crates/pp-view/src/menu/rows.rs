use pp_session::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, DashboardRun, MAX_BIKE_MASS_KG,
    MAX_BOT_POWER_PCT, MAX_CAST_DELAY_S, MAX_FTP_W, MAX_LTHR_BPM, MAX_MAX_HR_BPM,
    MAX_RESTING_HR_BPM, MAX_RIDER_MASS_KG, MAX_TRAINER_DIFFICULTY, MAX_VIEW_DISTANCE_M,
    MAX_WHEEL_CIRCUMFERENCE_M, MIN_BIKE_MASS_KG, MIN_BOT_POWER_PCT, MIN_FTP_W, MIN_LTHR_BPM,
    MIN_MAX_HR_BPM, MIN_RESTING_HR_BPM, MIN_RIDER_MASS_KG, MIN_TRAINER_DIFFICULTY,
    MIN_VIEW_DISTANCE_M, MIN_WHEEL_CIRCUMFERENCE_M, Settings, VIEW_DISTANCE_STEP_M,
    WHEEL_CIRCUMFERENCE_STEP_M, clamp_view_distance_m,
};

use super::display_name::{display_name_glance, name_row_label};
use super::types::{MainRow, Snapshot};

pub(crate) fn toggled(mut settings: Settings, row: MainRow) -> Settings {
    match row {
        MainRow::ControlTrainer => settings.control_trainer = !settings.control_trainer,
        MainRow::RiderBreathing => settings.rider_breathing = !settings.rider_breathing,
        MainRow::Arcade => settings.arcade = !settings.arcade,
        MainRow::Ghost => settings.ghost = !settings.ghost,
        MainRow::Minimap => settings.minimap = !settings.minimap,
        MainRow::Taa => settings.taa = !settings.taa,
        MainRow::StravaAutoUpload => settings.strava_auto_upload = !settings.strava_auto_upload,
        MainRow::ZwiftControllers => settings.zwift_controllers = !settings.zwift_controllers,
        MainRow::OpenBikeControl => settings.openbikecontrol = !settings.openbikecontrol,
        MainRow::Dashboard => settings.dashboard_enabled = !settings.dashboard_enabled,
        MainRow::Fullscreen => settings.fullscreen = !settings.fullscreen,
        _ => {}
    }
    settings
}

fn strava_row(snap: &Snapshot) -> crate::extras::StravaRow {
    snap.strava.clone()
}

pub(crate) fn main_row_line(
    row: MainRow,
    snap: &Snapshot,
    display_name_edit: Option<(&str, usize)>,
) -> String {
    let settings = &snap.settings;
    match row {
        MainRow::Trainer => format!("Trainer    {}", snap.status_line),
        MainRow::ControlTrainer => format!(
            "Resistance follows the road    {}",
            on_off(settings.control_trainer)
        ),
        MainRow::TrainerDifficulty => format!(
            "Trainer difficulty    ◀ {}% ▶",
            (settings.trainer_difficulty * 100.0).round() as i32
        ),
        MainRow::WheelCircumference => format!(
            "Wheel circumference    ◀ {:.3} m ▶",
            settings.wheel_circumference_m
        ),
        MainRow::HeartRate => format!("Heart rate    {}", heart_status(snap)),
        MainRow::ZwiftControllers => format!(
            "Zwift controllers    {}{}",
            on_off(settings.zwift_controllers),
            zwift_note(snap)
        ),
        MainRow::OpenBikeControl => format!(
            "OpenBikeControl    {}{}",
            on_off(settings.openbikecontrol),
            openbike_note(snap)
        ),
        MainRow::RiderWeight => {
            format!("Rider weight    ◀ {:.1} kg ▶", settings.rider_mass_kg)
        }
        MainRow::BikeWeight => format!("Bike weight    ◀ {:.1} kg ▶", settings.bike_mass_kg),
        MainRow::Ftp => format!("FTP    ◀ {} W ▶", settings.ftp_w),
        MainRow::RestingHr => resting_hr_line(settings.resting_hr_bpm),
        MainRow::MaxHr => max_hr_line(settings.max_hr_bpm),
        MainRow::ThresholdHr => lthr_line(settings.lthr_bpm),
        MainRow::TimeOfDay => format!(
            "Time of day    ◀ {} ▶",
            crate::extras::time_label(&settings.time_of_day)
        ),
        MainRow::Weather => format!(
            "Weather    ◀ {} ▶",
            crate::extras::weather_label(&settings.weather)
        ),
        MainRow::BotsCount => format!(
            "Other riders    ◀ {} ▶",
            crate::extras::bots_label(settings.bots_count)
        ),
        MainRow::BotRiders => format!(
            "Bot riders    ◀ {} ▶",
            crate::extras::bot_riders_label(&settings.bot_riders)
        ),
        MainRow::BotPower => format!("Bot power    ◀ {}% ▶", settings.bot_power_pct),
        MainRow::Arcade => format!("Fish and powerups    {}", on_off(settings.arcade)),
        MainRow::Ghost => format!("Ghost    {}", on_off(settings.ghost)),
        MainRow::Minimap => format!("Minimap    {}", on_off(settings.minimap)),
        MainRow::Taa => format!("TAA    {}", on_off(settings.taa)),
        MainRow::Msaa => format!("MSAA    ◀ {} ▶", msaa_label(settings.msaa)),
        MainRow::Scale3d => format!("3D scale    ◀ {} ▶", scale_3d_label(&settings.scale_3d)),
        MainRow::Fullscreen => format!("Full screen    {}", on_off(settings.fullscreen)),
        MainRow::ViewDistance => {
            format!("View distance    ◀ {} m ▶", settings.view_distance_m)
        }
        MainRow::MusicVolume => format!("Music volume    ◀ {}% ▶", settings.music_volume),
        MainRow::AmbientVolume => format!("Ambient sound    ◀ {}% ▶", settings.ambient_volume),
        MainRow::EffectsVolume => format!("Sound effects    ◀ {}% ▶", settings.effects_volume),
        MainRow::RiderBreathing => {
            format!("Rider breathing    {}", on_off(settings.rider_breathing))
        }
        MainRow::Announcer => format!(
            "Announcer    ◀ {} ▶",
            crate::extras::announcer_label(&settings.announcer)
        ),
        MainRow::AnnouncerVolume => {
            format!("Announcer volume    ◀ {}% ▶", settings.announcer_volume)
        }
        MainRow::MusicFolder => format!("Music folder    {}", music_folder_line(snap)),
        MainRow::DisplayName => {
            let value = if let Some((draft, cursor)) = display_name_edit {
                name_row_label(draft, cursor)
            } else {
                display_name_glance(&snap.settings)
            };
            format!("Display name    {value}")
        }
        MainRow::Dashboard => format!("Companion dashboard    {}", dashboard_value(snap)),
        MainRow::CastTv => cast_main_line(&snap.cast),
        MainRow::CastDelay => {
            let delay = if settings.cast_delay_s == 0.0 {
                "Off".to_owned()
            } else {
                format!("{:.1} s", settings.cast_delay_s)
            };
            format!("Cast delay    ◀ {delay} ▶")
        }
        MainRow::Strava => crate::extras::strava_line(&strava_row(snap)),
        MainRow::StravaAutoUpload => format!(
            "Strava auto-upload    {}",
            on_off(settings.strava_auto_upload)
        ),
        MainRow::OpenRidesFolder => "Open rides folder".to_owned(),
    }
}

fn heart_status(snap: &Snapshot) -> &str {
    const UNAVAILABLE: &str = "Bluetooth unavailable";
    if !snap.heart_radio_expected {
        let line = snap.heart_line.as_str();
        if line.is_empty() || line == "Scanning" || line == "Connecting" || line == "Not paired" {
            return UNAVAILABLE;
        }
    }
    if snap.heart_line.is_empty() {
        "Pair strap"
    } else {
        snap.heart_line.as_str()
    }
}

pub(crate) fn stepped(mut settings: Settings, row: MainRow, increase: bool) -> Option<Settings> {
    match row {
        MainRow::ControlTrainer
        | MainRow::ZwiftControllers
        | MainRow::OpenBikeControl
        | MainRow::Dashboard
        | MainRow::Fullscreen
        | MainRow::RiderBreathing
        | MainRow::Arcade
        | MainRow::Ghost
        | MainRow::Minimap
        | MainRow::Taa
        | MainRow::StravaAutoUpload => Some(toggled(settings, row)),
        MainRow::CastDelay => {
            settings.cast_delay_s =
                step_f32(settings.cast_delay_s, 0.5, increase, 0.0, MAX_CAST_DELAY_S);
            Some(settings)
        }
        MainRow::TrainerDifficulty => {
            settings.trainer_difficulty = step_f32(
                settings.trainer_difficulty,
                0.05,
                increase,
                MIN_TRAINER_DIFFICULTY,
                MAX_TRAINER_DIFFICULTY,
            );
            Some(settings)
        }
        MainRow::WheelCircumference => {
            settings.wheel_circumference_m = step_f32(
                settings.wheel_circumference_m,
                WHEEL_CIRCUMFERENCE_STEP_M,
                increase,
                MIN_WHEEL_CIRCUMFERENCE_M,
                MAX_WHEEL_CIRCUMFERENCE_M,
            );
            Some(settings)
        }
        MainRow::RiderWeight => {
            settings.rider_mass_kg = step_f32(
                settings.rider_mass_kg,
                0.5,
                increase,
                MIN_RIDER_MASS_KG,
                MAX_RIDER_MASS_KG,
            );
            Some(settings)
        }
        MainRow::BikeWeight => {
            settings.bike_mass_kg = step_f32(
                settings.bike_mass_kg,
                0.5,
                increase,
                MIN_BIKE_MASS_KG,
                MAX_BIKE_MASS_KG,
            );
            Some(settings)
        }
        MainRow::Ftp => {
            let next = i32::from(settings.ftp_w) + if increase { 5 } else { -5 };
            settings.ftp_w = u16::try_from(next.clamp(i32::from(MIN_FTP_W), i32::from(MAX_FTP_W)))
                .unwrap_or(MIN_FTP_W);
            Some(settings)
        }
        MainRow::TimeOfDay => {
            settings.time_of_day =
                crate::extras::cycle_time(&settings.time_of_day, increase).to_owned();
            Some(settings)
        }
        MainRow::Weather => {
            settings.weather = crate::extras::cycle_weather(&settings.weather, increase).to_owned();
            Some(settings)
        }
        MainRow::BotsCount => {
            settings.bots_count = crate::extras::cycle_bots(settings.bots_count, increase);
            Some(settings)
        }
        MainRow::BotRiders => {
            settings.bot_riders = crate::extras::toggle_bot_riders(&settings.bot_riders);
            Some(settings)
        }
        MainRow::BotPower => {
            settings.bot_power_pct = step_bot_power(settings.bot_power_pct, increase);
            Some(settings)
        }
        MainRow::Announcer => {
            settings.announcer = crate::extras::cycle_announcer(&settings.announcer, increase);
            Some(settings)
        }
        MainRow::ViewDistance => {
            settings.view_distance_m = step_view_distance(settings.view_distance_m, increase);
            Some(settings)
        }
        MainRow::Msaa => {
            settings.msaa = step_msaa(settings.msaa, increase);
            Some(settings)
        }
        MainRow::Scale3d => {
            settings.scale_3d = step_scale_3d(&settings.scale_3d, increase);
            Some(settings)
        }
        MainRow::MusicVolume => {
            settings.music_volume = step_volume(settings.music_volume, increase);
            Some(settings)
        }
        MainRow::AmbientVolume => {
            settings.ambient_volume = step_volume(settings.ambient_volume, increase);
            Some(settings)
        }
        MainRow::EffectsVolume => {
            settings.effects_volume = step_volume(settings.effects_volume, increase);
            Some(settings)
        }
        MainRow::AnnouncerVolume => {
            settings.announcer_volume = step_volume(settings.announcer_volume, increase);
            Some(settings)
        }
        MainRow::MusicFolder => {
            if !increase {
                settings.music_folder = None;
                Some(settings)
            } else {
                None
            }
        }
        MainRow::RestingHr => {
            settings.resting_hr_bpm = step_optional_hr(
                settings.resting_hr_bpm,
                increase,
                60,
                MIN_RESTING_HR_BPM,
                MAX_RESTING_HR_BPM,
            );
            Some(settings)
        }
        MainRow::MaxHr => {
            settings.max_hr_bpm = step_optional_hr(
                settings.max_hr_bpm,
                increase,
                185,
                MIN_MAX_HR_BPM,
                MAX_MAX_HR_BPM,
            );
            Some(settings)
        }
        MainRow::ThresholdHr => {
            settings.lthr_bpm =
                step_optional_hr(settings.lthr_bpm, increase, 165, MIN_LTHR_BPM, MAX_LTHR_BPM);
            Some(settings)
        }
        MainRow::Trainer
        | MainRow::HeartRate
        | MainRow::OpenRidesFolder
        | MainRow::DisplayName
        | MainRow::Strava
        | MainRow::CastTv => None,
    }
}

pub(crate) fn toggle_cast_quality(settings: &mut Settings) {
    settings.cast_quality = match CastQuality::parse(&settings.cast_quality) {
        CastQuality::FullHd1080 => CastQuality::Hd720,
        CastQuality::Hd720 => CastQuality::FullHd1080,
    }
    .as_str()
    .to_owned();
}

pub fn cast_glance_value(cast: &CastSnapshot) -> String {
    match &cast.phase {
        CastPhase::Idle | CastPhase::Scanning => "Off".to_owned(),
        CastPhase::Connecting { device_name } => {
            format!("Connecting to {device_name}…")
        }
        CastPhase::Casting {
            device_name,
            height,
            ..
        } => format!("{device_name} ({height}p)"),
        CastPhase::Error(_) => "Error".to_owned(),
    }
}

fn cast_main_line(cast: &CastSnapshot) -> String {
    format!("Cast to TV    {}", cast_glance_value(cast))
}

pub(crate) fn cast_main_detail(cast: &CastSnapshot) -> (bool, String) {
    match &cast.phase {
        CastPhase::Error(msg) => (true, msg.clone()),
        CastPhase::Casting {
            device_name,
            width,
            height,
            ..
        } => {
            let mode = if cast.stream_url.is_some() {
                "Buffered HLS"
            } else {
                "Real-time mirroring"
            };
            (
                false,
                format!("{mode} to {device_name} at {width}×{height}. Open to change or stop."),
            )
        }
        _ => (
            false,
            "Show the ride on both screens with stereo game audio on a Chromecast or Google TV."
                .to_owned(),
        ),
    }
}

/// Devices shown on the Cast page, including the last TV when the scan list was cleared.
pub(crate) fn cast_picker_devices(cast: &CastSnapshot) -> Vec<CastDeviceInfo> {
    let mut list = cast.devices.clone();
    if let Some(ref last) = cast.last_device
        && !list.iter().any(|d| d.id == last.id)
    {
        list.push(last.clone());
    }
    list.sort_by(|a, b| a.name.cmp(&b.name));
    list
}

pub(crate) fn cast_device_label(device: &CastDeviceInfo) -> String {
    if device.model.is_empty() || device.model == device.name {
        device.name.clone()
    } else {
        format!("{} · {}", device.name, device.model)
    }
}

pub(crate) fn cast_page_status_detail(snap: &Snapshot) -> (String, bool) {
    match &snap.cast.phase {
        CastPhase::Error(msg) => (msg.clone(), true),
        CastPhase::Connecting { device_name } => (
            format!("Connecting to {device_name} and starting video and audio…"),
            false,
        ),
        CastPhase::Casting { .. } if snap.cast.stream_url.is_some() => (
            "Buffered HLS. The TV may be several seconds behind the local screen.".to_owned(),
            false,
        ),
        CastPhase::Casting { .. } => (
            "Real-time mirroring with stereo audio. Keep Cast delay Off unless hills feel early."
                .to_owned(),
            false,
        ),
        CastPhase::Scanning if snap.cast.devices.is_empty() => (
            "Looking for Chromecast or Google TV devices on this Wi-Fi network…".to_owned(),
            false,
        ),
        _ if snap.cast.devices.is_empty() => (
            "No Cast TVs found yet. Select Scan for TVs to search again.".to_owned(),
            false,
        ),
        _ => (String::new(), false),
    }
}

/// Step bot power trim: `1`, then `5`, `10`, … `100` with plain ±5 in between.
fn step_bot_power(value: u8, increase: bool) -> u8 {
    if increase {
        if value <= MIN_BOT_POWER_PCT {
            return 5;
        }
        (value + 5).min(MAX_BOT_POWER_PCT)
    } else if value <= 5 {
        MIN_BOT_POWER_PCT
    } else {
        value - 5
    }
}

fn step_volume(value: u8, increase: bool) -> u8 {
    let next = i32::from(value) + if increase { 5 } else { -5 };
    u8::try_from(next.clamp(0, 100)).unwrap_or(0)
}

fn msaa_label(value: u8) -> &'static str {
    match value {
        0 => "Off",
        4 => "4x",
        8 => "8x",
        _ => "2x",
    }
}

fn step_msaa(value: u8, increase: bool) -> u8 {
    const STEPS: [u8; 4] = [0, 2, 4, 8];
    let current = match value {
        0 | 2 | 4 | 8 => value,
        _ => 2,
    };
    let index = STEPS.iter().position(|&step| step == current).unwrap_or(1);
    if increase {
        STEPS[(index + 1).min(STEPS.len() - 1)]
    } else {
        STEPS[index.saturating_sub(1)]
    }
}

fn scale_3d_label(value: &str) -> &'static str {
    match value.trim().to_ascii_lowercase().as_str() {
        "ultra_quality" => "FSR Ultra Quality",
        "quality" => "FSR Quality",
        "balanced" => "FSR Balanced",
        "performance" => "FSR Performance",
        _ => "Native",
    }
}

fn step_scale_3d(value: &str, increase: bool) -> String {
    const STEPS: [&str; 5] = [
        "native",
        "ultra_quality",
        "quality",
        "balanced",
        "performance",
    ];
    let current = match value.trim().to_ascii_lowercase().as_str() {
        "ultra_quality" => "ultra_quality",
        "quality" => "quality",
        "balanced" => "balanced",
        "performance" => "performance",
        _ => "native",
    };
    let index = STEPS.iter().position(|&step| step == current).unwrap_or(0);
    if increase {
        STEPS[(index + 1).min(STEPS.len() - 1)].to_owned()
    } else {
        STEPS[index.saturating_sub(1)].to_owned()
    }
}

fn step_view_distance(value: u16, increase: bool) -> u16 {
    let delta = i32::from(VIEW_DISTANCE_STEP_M) * if increase { 1 } else { -1 };
    let next = i32::from(value) + delta;
    let clamped = u16::try_from(next.clamp(
        i32::from(MIN_VIEW_DISTANCE_M),
        i32::from(MAX_VIEW_DISTANCE_M),
    ))
    .unwrap_or(MIN_VIEW_DISTANCE_M);
    clamp_view_distance_m(clamped)
}

fn step_f32(value: f32, step: f32, increase: bool, min: f32, max: f32) -> f32 {
    let next = if increase { value + step } else { value - step };
    (next.clamp(min, max) * 100.0).round() / 100.0
}

fn zwift_note(snap: &Snapshot) -> String {
    controller_note(
        snap.settings.zwift_controllers,
        &snap.controller_status.zwift,
    )
}

fn openbike_note(snap: &Snapshot) -> String {
    controller_note(
        snap.settings.openbikecontrol,
        &snap.controller_status.openbike,
    )
}

fn controller_note(on: bool, status: &str) -> String {
    if !on || status.is_empty() {
        return String::new();
    }
    format!("  {status}")
}

fn music_folder_line(snap: &Snapshot) -> String {
    match snap.settings.music_folder.as_ref() {
        Some(path) => path.display().to_string(),
        None => "Built-in tracks".to_owned(),
    }
}

pub(crate) fn music_folder_detail(snap: &Snapshot) -> String {
    let mut text =
        "mp3, ogg and wav files in this folder replace the ride music. Other files are skipped."
            .to_owned();
    if snap.settings.missing_music_folder().is_some() {
        text.push_str(" That folder is not on this computer.");
    }
    if !snap.music_report.is_empty() {
        text.push(' ');
        text.push_str(&snap.music_report);
    }
    text
}

fn on_off(value: bool) -> &'static str {
    if value { "On" } else { "Off" }
}

fn resting_hr_line(bpm: Option<u8>) -> String {
    optional_hr_line("Resting HR", bpm)
}

fn max_hr_line(bpm: Option<u8>) -> String {
    optional_hr_line("Max HR", bpm)
}

fn lthr_line(bpm: Option<u8>) -> String {
    optional_hr_line("Threshold HR", bpm)
}

fn optional_hr_line(label: &str, bpm: Option<u8>) -> String {
    match bpm {
        None => format!("{label}    ◀ Auto ▶"),
        Some(bpm) => format!("{label}    ◀ {bpm} bpm ▶"),
    }
}

pub(crate) fn plain_headers(len: usize) -> Vec<bool> {
    vec![false; len]
}

pub(crate) fn plain_disclosure(len: usize) -> Vec<Option<bool>> {
    vec![None; len]
}

fn step_optional_hr(value: Option<u8>, increase: bool, start: u8, min: u8, max: u8) -> Option<u8> {
    match value {
        None => {
            if increase {
                Some(start)
            } else {
                None
            }
        }
        Some(v) => {
            if increase {
                Some((v + 1).min(max))
            } else if v <= min {
                None
            } else {
                Some(v - 1)
            }
        }
    }
}

pub(crate) fn signal(rssi_dbm: Option<i16>) -> &'static str {
    match rssi_dbm {
        Some(rssi) if rssi >= -60 => "strong",
        Some(rssi) if rssi >= -75 => "ok",
        Some(_) => "weak",
        None => "no signal",
    }
}

fn dashboard_value(snap: &Snapshot) -> String {
    match snap.dashboard {
        DashboardRun::Off => "Off".to_owned(),
        DashboardRun::Starting => "Starting".to_owned(),
        DashboardRun::Running => snap
            .dashboard_urls
            .first()
            .cloned()
            .unwrap_or_else(|| "On".to_owned()),
        DashboardRun::Failed => "Could not start".to_owned(),
    }
}

pub(crate) fn dashboard_detail(snap: &Snapshot) -> String {
    if let Some(error) = &snap.dashboard_error {
        return format!("The companion dashboard did not start: {error}");
    }
    match snap.dashboard {
        DashboardRun::Running => snap
            .dashboard_urls
            .first()
            .map(|url| format!("Open {url} in a phone or tablet browser."))
            .unwrap_or_else(|| "The companion dashboard is running.".to_owned()),
        DashboardRun::Starting => "The companion dashboard is starting.".to_owned(),
        DashboardRun::Off => {
            "Turn this on to view live metrics in a phone or tablet browser.".to_owned()
        }
        DashboardRun::Failed => "The companion dashboard did not start.".to_owned(),
    }
}

/// QR for the first dashboard URL when the companion server is listening.
pub(crate) fn dashboard_qr(snap: &Snapshot) -> Option<crate::qr::QrModuleGrid> {
    match snap.dashboard {
        DashboardRun::Running => snap
            .dashboard_urls
            .first()
            .and_then(|url| crate::qr::encode_url(url)),
        DashboardRun::Off | DashboardRun::Starting | DashboardRun::Failed => None,
    }
}
