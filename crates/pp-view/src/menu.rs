//! Settings menu as a state machine.
//!
//! Focus stops at the ends (it does not wrap): the smoke test walks three
//! steps from the first trainer to "Disconnect". The Godot side only draws
//! [`MenuView`] and performs [`Action`].

use pp_session::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, DashboardRun, MAX_BIKE_MASS_KG,
    MAX_FTP_W, MAX_LTHR_BPM, MAX_MAX_HR_BPM, MAX_RESTING_HR_BPM, MAX_RIDER_MASS_KG,
    MAX_TRAINER_DIFFICULTY, MIN_BIKE_MASS_KG, MIN_FTP_W, MIN_LTHR_BPM, MIN_MAX_HR_BPM,
    MIN_RESTING_HR_BPM, MIN_RIDER_MASS_KG, MIN_TRAINER_DIFFICULTY, Settings,
};

/// One row on the main settings page, in display order.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MainRow {
    /// Trainer link and pairing.
    Trainer,
    /// Resistance follows the road.
    ControlTrainer,
    /// Trainer difficulty percent.
    TrainerDifficulty,
    /// Rider mass.
    RiderWeight,
    /// Bike mass.
    BikeWeight,
    /// Functional threshold power.
    Ftp,
    /// Rider preset.
    Rider,
    /// Kit selection.
    Kit,
    /// Zwift Click / Play / Ride.
    ZwiftControllers,
    /// Companion dashboard.
    Dashboard,
    /// Full screen toggle.
    Fullscreen,
    /// Music volume.
    MusicVolume,
    /// Ambient sound volume.
    AmbientVolume,
    /// Sound effects volume.
    EffectsVolume,
    /// Rider breathing sound.
    RiderBreathing,
    /// Custom music folder.
    MusicFolder,
    /// Restart the ride.
    RestartRide,
    /// Quit the game.
    Quit,
    /// Open the rides folder.
    OpenRidesFolder,
    /// Fish and powerups.
    Arcade,
    /// Best-lap ghost.
    Ghost,
    /// Time of day preset.
    TimeOfDay,
    /// Weather preset.
    Weather,
    /// Computer riders count.
    BotsCount,
    /// Strava connect row.
    Strava,
    /// Strava auto-upload.
    StravaAutoUpload,
    /// Resting heart rate.
    RestingHr,
    /// Max heart rate.
    MaxHr,
    /// Threshold heart rate.
    ThresholdHr,
    /// Google Cast TV streaming.
    CastTv,
}

impl MainRow {
    /// Every main page row, top to bottom.
    pub const ALL: &[MainRow] = &[
        MainRow::Trainer,
        MainRow::ControlTrainer,
        MainRow::TrainerDifficulty,
        MainRow::RiderWeight,
        MainRow::BikeWeight,
        MainRow::Ftp,
        MainRow::Rider,
        MainRow::Kit,
        MainRow::ZwiftControllers,
        MainRow::Dashboard,
        MainRow::Fullscreen,
        MainRow::MusicVolume,
        MainRow::AmbientVolume,
        MainRow::EffectsVolume,
        MainRow::RiderBreathing,
        MainRow::MusicFolder,
        MainRow::RestartRide,
        MainRow::Quit,
        MainRow::OpenRidesFolder,
        MainRow::Arcade,
        MainRow::Ghost,
        MainRow::TimeOfDay,
        MainRow::Weather,
        MainRow::BotsCount,
        MainRow::Strava,
        MainRow::StravaAutoUpload,
        MainRow::RestingHr,
        MainRow::MaxHr,
        MainRow::ThresholdHr,
        MainRow::CastTv,
    ];

    /// Row index for this variant.
    #[must_use]
    pub fn index(self) -> usize {
        Self::ALL
            .iter()
            .position(|&row| row == self)
            .expect("main row in ALL")
    }

    /// Variant at `index`, if in range.
    #[must_use]
    pub fn from_index(index: usize) -> Option<Self> {
        Self::ALL.get(index).copied()
    }
}

/// Number of rows on the main settings page.
pub const MAIN_ROW_COUNT: usize = MainRow::ALL.len();

/// What the player just pressed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Command {
    /// Move up.
    Up,
    /// Move down.
    Down,
    /// Decrease the selected value.
    Left,
    /// Increase the selected value.
    Right,
    /// Activate the selected row.
    Accept,
    /// Close this page, or the whole menu.
    Back,
}

/// What the game should do after a command.
#[derive(Clone, Debug, PartialEq)]
#[allow(clippy::large_enum_variant)]
pub enum Action {
    /// Stay as we are.
    None,
    /// The player confirmed quit.
    Quit,
    /// The ride was restarted.
    Restart,
    /// Replace the session settings and save them.
    Apply(Settings),
    /// Open a scan.
    Scan,
    /// Connect this id.
    Connect(String),
    /// Drop the trainer and save.
    Disconnect,
    /// Open the folder picker.
    ChooseMusicFolder,
    /// Show the rides folder in the file manager.
    OpenRides,
    /// Open the heart-rate list.
    OpenHeart,
    /// Connect the strap with this id.
    ConnectHeart(String),
    /// Forget the remembered strap.
    ForgetHeart,
    /// Connect, cancel, or disconnect Strava.
    Strava,
    /// Open the Cast to TV page; the game should start mDNS scan.
    OpenCast,
    /// Leave the Cast page; the game can stop mDNS when idle.
    CloseCast,
    /// User chose Scan for TVs.
    ScanCast,
    /// User picked a discovered Cast device.
    StartCast(String),
    /// User chose Stop casting.
    StopCast,
}

/// Which page is showing.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    /// The settings list.
    Main,
    /// Discovered trainers.
    Pairing,
    /// Restart confirmation.
    ConfirmRestart,
    /// Quit confirmation.
    ConfirmQuit,
    /// Heart-rate straps.
    Heart,
    /// Chromecast / Google TV picker.
    Cast,
}

/// One discovered trainer, already ordered or not.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Device {
    /// Address or fake id.
    pub id: String,
    /// Name shown to the player.
    pub name: String,
    /// Signal strength. Missing sorts last.
    pub rssi_dbm: Option<i16>,
    /// Power meter only: no FTMS and no FE-C, so resistance cannot be set.
    pub power_only: bool,
    /// Signal bars, 0 to 4.
    pub bars: u8,
    /// Fitness Machine Service.
    pub ftms: bool,
    /// Cycling Power Service.
    pub cycling_power: bool,
    /// Tacx FE-C.
    pub fec: bool,
    /// This is the trainer saved in settings.
    pub remembered: bool,
}

/// What the menu needs to read. It does not touch the session.
#[derive(Clone, Debug)]
pub struct Snapshot {
    /// Current settings.
    pub settings: Settings,
    /// `SessionStatus::line`.
    pub status_line: String,
    /// Dashboard phase.
    pub dashboard: DashboardRun,
    /// First URL is the one shown.
    pub dashboard_urls: Vec<String>,
    /// Bind error, if the page failed.
    pub dashboard_error: Option<String>,
    /// Trainers from the last scan, in any order.
    pub devices: Vec<Device>,
    /// Last folder scan, for the music row. Empty when the row uses built-in tracks.
    pub music_report: String,
    /// Link phase for the pairing headline.
    pub phase: pp_session::LinkPhase,
    /// Plain sentence when the link failed.
    pub failure_reason: String,
    /// Trainer name while connecting or connected.
    pub connected_name: String,
    /// Short Zwift-controller status, empty when the row is off.
    pub controller_status: String,
    /// Heart-rate straps from the strap link.
    pub straps: Vec<Device>,
    /// One line for the heart-rate list: scanning, connected, failed.
    pub heart_line: String,
    /// Rider presets, id then display name, in menu order.
    pub riders: Vec<RiderOption>,
    /// `default` plus the kits this profile has unlocked.
    pub kits: Vec<RiderOption>,
    /// What the Strava row should say.
    pub strava: crate::extras::StravaRow,
    /// The ride is in a multiplayer room.
    pub in_group: bool,
    /// Steam is running and invites are available.
    pub steam_invites: bool,
    /// Google Cast discovery and playback.
    pub cast: CastSnapshot,
}

/// One rider the settings row can show. The id is what gets saved.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RiderOption {
    /// Settings id, such as `nils`.
    pub id: String,
    /// Name drawn in the row, such as `Nils`.
    pub name: String,
}

/// Strings for one frame of the overlay.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MenuView {
    /// Page title.
    pub title: String,
    /// Row text, without the selection marker.
    pub lines: Vec<String>,
    /// Explanation under the rows.
    pub detail: String,
    /// Highlighted row.
    pub selected: usize,
    /// Signal bars for each row. `None` hides the bars (settings and the disconnect row).
    pub bars: Vec<Option<u8>>,
    /// The detail line is a failure, drawn in the warning colour.
    pub warn: bool,
}

/// The overlay's memory.
#[derive(Clone, Debug)]
pub struct MenuState {
    /// Whether the overlay is showing.
    pub open: bool,
    page: Page,
    index: usize,
    selected_id: String,
    /// Shown when a save fails. The game sets this.
    pub save_error: String,
}

impl Default for MenuState {
    fn default() -> Self {
        Self {
            open: false,
            page: Page::Main,
            index: 0,
            selected_id: String::new(),
            save_error: String::new(),
        }
    }
}

impl MenuState {
    /// Open the pairing page and clear the remembered row.
    pub fn open_pairing(&mut self) {
        self.open = true;
        self.page = Page::Pairing;
        self.index = 0;
        self.selected_id.clear();
    }

    /// Show the main page.
    pub fn open_main(&mut self) {
        self.open = true;
        self.page = Page::Main;
        self.index = 0;
    }

    /// Open the heart-rate list.
    pub fn open_heart(&mut self) {
        self.open = true;
        self.page = Page::Heart;
        self.index = 0;
        self.selected_id.clear();
    }

    /// Move the highlight. A mouse hover uses this.
    pub fn hover(&mut self, index: usize) {
        if self.open {
            self.index = index;
        }
    }

    /// Hide the overlay.
    pub fn close(&mut self) {
        self.open = false;
    }

    /// Current page.
    pub fn page(&self) -> Page {
        self.page
    }

    /// Apply one command. The caller performs the [`Action`] on the session.
    pub fn handle(&mut self, command: Command, snap: &Snapshot) -> Action {
        if !self.open {
            return Action::None;
        }
        let action = match self.page {
            Page::Main => self.main_command(command, snap),
            Page::Pairing => self.pairing_command(command, snap),
            Page::Heart => self.heart_command(command, snap),
            Page::Cast => self.cast_command(command, snap),
            Page::ConfirmRestart => self.confirm(command, true),
            Page::ConfirmQuit => self.confirm(command, false),
        };
        self.sync_pairing_cursor(snap);
        action
    }

    /// Text for the current page. Pairing may move the cursor to follow a device.
    pub fn view(&mut self, snap: &Snapshot) -> MenuView {
        match self.page {
            Page::Main => self.main_view(snap),
            Page::Pairing => self.pairing_view(snap),
            Page::Heart => self.heart_view(snap),
            Page::Cast => self.cast_view(snap),
            Page::ConfirmRestart => confirm_view(
                "Restart the ride?",
                "Distance and time go back to zero.",
                self.index,
            ),
            Page::ConfirmQuit => confirm_view(
                "Quit Penguin Pass?",
                "The ride stops. Settings are already saved.",
                self.index,
            ),
        }
    }

    fn main_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        match command {
            Command::Up => self.index = self.index.saturating_sub(1),
            Command::Down => self.index = (self.index + 1).min(MAIN_ROW_COUNT - 1),
            Command::Back => self.close(),
            Command::Accept => {
                let Some(row) = MainRow::from_index(self.index) else {
                    return Action::None;
                };
                match row {
                    MainRow::Trainer => {
                        self.page = Page::Pairing;
                        self.index = 0;
                        self.selected_id.clear();
                        return Action::Scan;
                    }
                    MainRow::MusicFolder => return Action::ChooseMusicFolder,
                    MainRow::RestartRide => {
                        self.page = Page::ConfirmRestart;
                        self.index = 0;
                    }
                    MainRow::Quit => {
                        self.page = Page::ConfirmQuit;
                        self.index = 0;
                    }
                    MainRow::OpenRidesFolder => return Action::OpenRides,
                    MainRow::CastTv => {
                        self.page = Page::Cast;
                        self.index = 0;
                        return Action::OpenCast;
                    }
                    MainRow::Arcade | MainRow::Ghost | MainRow::StravaAutoUpload => {
                        return Action::Apply(toggled(snap.settings.clone(), row));
                    }
                    MainRow::Strava => return Action::Strava,
                    MainRow::ControlTrainer
                    | MainRow::ZwiftControllers
                    | MainRow::Dashboard
                    | MainRow::Fullscreen
                    | MainRow::RiderBreathing => {
                        return Action::Apply(toggled(snap.settings.clone(), row));
                    }
                    MainRow::TrainerDifficulty
                    | MainRow::RiderWeight
                    | MainRow::BikeWeight
                    | MainRow::Ftp
                    | MainRow::Rider
                    | MainRow::Kit
                    | MainRow::MusicVolume
                    | MainRow::AmbientVolume
                    | MainRow::EffectsVolume
                    | MainRow::TimeOfDay
                    | MainRow::Weather
                    | MainRow::BotsCount
                    | MainRow::RestingHr
                    | MainRow::MaxHr
                    | MainRow::ThresholdHr => {}
                }
            }
            Command::Left | Command::Right => {
                if MainRow::from_index(self.index) == Some(MainRow::MusicFolder)
                    && matches!(command, Command::Right)
                {
                    return Action::ChooseMusicFolder;
                }
                let increase = matches!(command, Command::Right);
                let Some(row) = MainRow::from_index(self.index) else {
                    return Action::None;
                };
                if let Some(settings) = stepped(
                    snap.settings.clone(),
                    row,
                    increase,
                    &snap.riders,
                    &snap.kits,
                ) {
                    return Action::Apply(settings);
                }
            }
        }
        Action::None
    }

    fn pairing_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let devices = rank(&snap.devices);
        let count = devices.len() + 1;
        let action = match command {
            Command::Up => {
                self.index = self.index.saturating_sub(1);
                Action::None
            }
            Command::Down => {
                self.index = (self.index + 1).min(count.saturating_sub(1));
                Action::None
            }
            Command::Back => {
                self.page = Page::Main;
                self.index = 0;
                Action::None
            }
            Command::Accept => {
                if self.index >= devices.len() {
                    Action::Disconnect
                } else {
                    self.selected_id = devices[self.index].id.clone();
                    Action::Connect(devices[self.index].id.clone())
                }
            }
            Command::Left | Command::Right => Action::None,
        };
        if let Some(device) = devices.get(self.index) {
            self.selected_id = device.id.clone();
        } else {
            self.selected_id.clear();
        }
        action
    }

    fn heart_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let count = snap.straps.len() + 1;
        match command {
            Command::Up => self.index = self.index.saturating_sub(1),
            Command::Down => self.index = (self.index + 1).min(count.saturating_sub(1)),
            Command::Back => {
                self.page = Page::Main;
                self.index = 0;
            }
            Command::Accept => {
                if self.index >= snap.straps.len() {
                    return Action::ForgetHeart;
                }
                return Action::ConnectHeart(snap.straps[self.index].id.clone());
            }
            Command::Left | Command::Right => {}
        }
        Action::None
    }

    fn cast_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let device_rows = snap.cast.devices.len();
        let count = 2 + device_rows;
        match command {
            Command::Up => self.index = self.index.saturating_sub(1),
            Command::Down => self.index = (self.index + 1).min(count.saturating_sub(1)),
            Command::Back => {
                self.page = Page::Main;
                self.index = MainRow::CastTv.index();
                return Action::CloseCast;
            }
            Command::Accept => match self.index {
                0 => {
                    let mut settings = snap.settings.clone();
                    toggle_cast_quality(&mut settings);
                    return Action::Apply(settings);
                }
                1 => {
                    if matches!(
                        snap.cast.phase,
                        CastPhase::Connecting { .. } | CastPhase::Casting { .. }
                    ) {
                        return Action::StopCast;
                    }
                    return Action::ScanCast;
                }
                row => {
                    if let Some(device) = snap.cast.devices.get(row - 2) {
                        return Action::StartCast(device.id.clone());
                    }
                }
            },
            Command::Left | Command::Right if self.index == 0 => {
                let mut settings = snap.settings.clone();
                toggle_cast_quality(&mut settings);
                return Action::Apply(settings);
            }
            Command::Left | Command::Right => {}
        }
        Action::None
    }

    fn cast_view(&mut self, snap: &Snapshot) -> MenuView {
        let quality = CastQuality::parse(&snap.settings.cast_quality);
        let mut lines = vec![
            format!("Cast quality: {}", quality.label()),
            if matches!(
                snap.cast.phase,
                CastPhase::Connecting { .. } | CastPhase::Casting { .. }
            ) {
                "Stop casting".to_owned()
            } else {
                "Scan for TVs".to_owned()
            },
        ];
        for device in &snap.cast.devices {
            lines.push(cast_device_label(device));
        }
        let index = self.index.min(lines.len().saturating_sub(1));
        self.index = index;

        let (detail, warn) = if index == 0 {
            (
                "1080p (16:9) matches most TVs; switch to 720p if the stream stutters.".to_owned(),
                false,
            )
        } else if index >= 2 {
            let device = &snap.cast.devices[index - 2];
            (
                format!(
                    "Stream at {} to {} ({}:{}).",
                    quality.label(),
                    device.name,
                    device.host,
                    device.port
                ),
                false,
            )
        } else {
            cast_page_status_detail(snap)
        };

        MenuView {
            title: "Cast to TV".to_owned(),
            lines,
            detail,
            selected: index,
            bars: Vec::new(),
            warn,
        }
    }

    fn heart_view(&mut self, snap: &Snapshot) -> MenuView {
        let mut lines = Vec::new();
        let mut bars = Vec::new();
        for strap in &snap.straps {
            let saved = if strap.remembered { "  saved" } else { "" };
            lines.push(format!("{}{saved}", strap.name));
            bars.push(Some(strap.bars));
        }
        lines.push("Forget this strap".to_owned());
        bars.push(None);
        let index = self.index.min(lines.len().saturating_sub(1));
        self.index = index;
        MenuView {
            title: "Heart rate".to_owned(),
            lines,
            detail: snap.heart_line.clone(),
            selected: index,
            bars,
            warn: snap.heart_line.to_ascii_lowercase().contains("fail"),
        }
    }

    fn confirm(&mut self, command: Command, restart: bool) -> Action {
        match command {
            Command::Up | Command::Down | Command::Left | Command::Right => {
                self.index = if self.index == 0 { 1 } else { 0 };
            }
            Command::Back => {
                self.page = Page::Main;
                self.index = 0;
            }
            Command::Accept => {
                let yes = self.index == 0;
                self.page = Page::Main;
                self.index = 0;
                if yes {
                    return if restart {
                        Action::Restart
                    } else {
                        Action::Quit
                    };
                }
            }
        }
        Action::None
    }

    fn sync_pairing_cursor(&mut self, snap: &Snapshot) {
        if self.page != Page::Pairing {
            return;
        }
        let devices = rank(&snap.devices);
        if self.index < devices.len()
            && let Some(position) = devices
                .iter()
                .position(|device| device.id == self.selected_id)
        {
            self.index = position;
        }
    }

    fn main_view(&self, snap: &Snapshot) -> MenuView {
        let settings = &snap.settings;
        let lines = vec![
            format!("Trainer    {}", snap.status_line),
            format!(
                "Resistance follows the road    {}",
                on_off(settings.control_trainer)
            ),
            format!(
                "Trainer difficulty    {}%",
                (settings.trainer_difficulty * 100.0).round() as i32
            ),
            format!("Rider weight    {:.1} kg", settings.rider_mass_kg),
            format!("Bike weight    {:.1} kg", settings.bike_mass_kg),
            format!("FTP    {} W", settings.ftp_w),
            format!("Rider    ◀ {} ▶", rider_name(snap)),
            format!("Kit    ◀ {} ▶", kit_name(snap)),
            format!(
                "Zwift controllers    {}{}",
                on_off(settings.zwift_controllers),
                zwift_note(snap)
            ),
            format!("Companion dashboard    {}", dashboard_value(snap)),
            format!("Full screen    {}", on_off(settings.fullscreen)),
            format!("Music volume    {}%", settings.music_volume),
            format!("Ambient sound    {}%", settings.ambient_volume),
            format!("Sound effects    {}%", settings.effects_volume),
            format!("Rider breathing    {}", on_off(settings.rider_breathing)),
            format!("Music folder    {}", music_folder_line(snap)),
            "Restart ride".to_owned(),
            "Quit".to_owned(),
            "Open rides folder".to_owned(),
            format!("Fish and powerups    {}", on_off(settings.arcade)),
            format!("Ghost    {}", on_off(settings.ghost)),
            format!(
                "Time of day    ◀ {} ▶",
                crate::extras::time_label(&settings.time_of_day)
            ),
            format!(
                "Weather    ◀ {} ▶",
                crate::extras::weather_label(&settings.weather)
            ),
            format!(
                "Other riders    ◀ {} ▶",
                crate::extras::bots_label(settings.bots_count)
            ),
            crate::extras::strava_line(&strava_row(snap)),
            format!(
                "Strava auto-upload    {}",
                on_off(settings.strava_auto_upload)
            ),
            resting_hr_line(settings.resting_hr_bpm),
            max_hr_line(settings.max_hr_bpm),
            lthr_line(settings.lthr_bpm),
            cast_main_line(&snap.cast),
        ];
        let (cast_warn, cast_detail) = cast_main_detail(&snap.cast);
        let detail = if !self.save_error.is_empty() {
            self.save_error.clone()
        } else {
            match MainRow::from_index(self.index) {
                Some(MainRow::TrainerDifficulty) => "How much of the hill the trainer makes you feel. On-screen speed always uses the real hill.".to_owned(),
                Some(MainRow::Rider) => "Left and right change the rider.".to_owned(),
                Some(MainRow::Kit) => "Colours on that rider. Left and right change it now. The polka-dot kit stays locked until the climb badge.".to_owned(),
                Some(MainRow::ZwiftControllers) => "Look for Zwift Click, Play, and Ride controllers.".to_owned(),
                Some(MainRow::Dashboard) => dashboard_detail(snap),
                Some(MainRow::Trainer) => "Open this to scan and connect. The ride keeps going.".to_owned(),
                Some(MainRow::MusicVolume) => "How loud the music is. Left and right change it immediately.".to_owned(),
                Some(MainRow::AmbientVolume) => "Birds, wind, and the odd bell or stream. Left and right change it immediately.".to_owned(),
                Some(MainRow::EffectsVolume) => "The bike, the rush of air, and the ride's cues.".to_owned(),
                Some(MainRow::RiderBreathing) => "A quiet breath that follows how hard you are working.".to_owned(),
                Some(MainRow::MusicFolder) => music_folder_detail(snap),
                Some(MainRow::OpenRidesFolder) => "Show the folder of saved rides in the file manager.".to_owned(),
                Some(MainRow::Arcade) => "Fish to steer for, and the powerups they award.".to_owned(),
                Some(MainRow::Ghost) => "A pale rider on your best first lap.".to_owned(),
                Some(MainRow::TimeOfDay) => "Day, a clock that moves with the ride, dawn, sunset, or night.".to_owned(),
                Some(MainRow::Weather) => "Clear, a changing sky, cloud, rain, snow, or fog.".to_owned(),
                Some(MainRow::BotsCount) => "Computer riders on the road. Off, or a small group.".to_owned(),
                Some(MainRow::Strava) => "Open Strava in the browser, or disconnect.".to_owned(),
                Some(MainRow::StravaAutoUpload) => "Send a saved ride when Strava is connected.".to_owned(),
                Some(MainRow::RestingHr) => "Resting HR feeds Karvonen heart-rate reserve when threshold HR is not set. Left and right change it. Auto leaves it unset.".to_owned(),
                Some(MainRow::MaxHr) => "Max HR sets percent-of-max zones when threshold and resting are not both set. Auto uses your highest sustained HR from rides.".to_owned(),
                Some(MainRow::ThresholdHr) => "Threshold HR overrides Karvonen and max HR for zone boundaries. Auto leaves it unset.".to_owned(),
                Some(MainRow::CastTv) => cast_detail,
                _ => String::new(),
            }
        };
        let warn = matches!(MainRow::from_index(self.index), Some(MainRow::CastTv)) && cast_warn;
        MenuView {
            title: "Settings".to_owned(),
            selected: self.index.min(lines.len().saturating_sub(1)),
            lines,
            detail,
            bars: Vec::new(),
            warn,
        }
    }

    fn pairing_view(&mut self, snap: &Snapshot) -> MenuView {
        let devices = rank(&snap.devices);
        if self.index < devices.len()
            && let Some(position) = devices
                .iter()
                .position(|device| device.id == self.selected_id)
        {
            self.index = position;
        }
        let mut lines = Vec::new();
        let mut bars = Vec::new();
        for device in &devices {
            let mut chips = String::new();
            if device.remembered {
                chips.push_str("  saved");
            }
            if device.ftms {
                chips.push_str("  FTMS");
            }
            if device.cycling_power {
                chips.push_str("  Power");
            }
            if device.fec {
                chips.push_str("  FE-C");
            }
            if device.power_only {
                chips.push_str("  power only, no resistance");
            }
            if snap.phase == pp_session::LinkPhase::Connecting && snap.connected_name == device.name
            {
                chips.push_str("  connecting");
            }
            if snap.phase == pp_session::LinkPhase::Connected && snap.connected_name == device.name
            {
                chips.push_str("  connected");
            }
            lines.push(format!(
                "{}    {}{chips}",
                device.name,
                signal(device.rssi_dbm)
            ));
            bars.push(Some(device.bars));
        }
        lines.push("Disconnect and use the simulated rider".to_owned());
        bars.push(None);
        let index = self.index.min(lines.len().saturating_sub(1));
        self.index = index;
        let hint = if snap.status_line.contains("Bluetooth unavailable") {
            "Bluetooth is unavailable on this computer. The simulated rider keeps going. Up and Down still change power.".to_owned()
        } else if devices.is_empty() && snap.status_line.contains("Scanning") {
            "Looking for trainers. Wake yours by pedalling. Close other apps or bike computers that may already be connected to it.".to_owned()
        } else {
            snap.status_line.clone()
        };
        let failed = snap.phase == pp_session::LinkPhase::Failed && !snap.failure_reason.is_empty();
        let hint = if failed {
            snap.failure_reason.clone()
        } else {
            hint
        };
        let detail = if self.save_error.is_empty() {
            hint
        } else {
            format!("{hint} {}", self.save_error)
        };
        MenuView {
            title: "Trainers".to_owned(),
            lines,
            detail,
            selected: index,
            bars,
            warn: failed,
        }
    }
}

/// Strongest signal first. Equal signals stay in name, then id, order.
pub fn rank(devices: &[Device]) -> Vec<Device> {
    let mut devices = devices.to_vec();
    devices.sort_by(|left, right| {
        right
            .rssi_dbm
            .unwrap_or(i16::MIN)
            .cmp(&left.rssi_dbm.unwrap_or(i16::MIN))
            .then_with(|| left.name.cmp(&right.name))
            .then_with(|| left.id.cmp(&right.id))
    });
    devices
}

fn toggled(mut settings: Settings, row: MainRow) -> Settings {
    match row {
        MainRow::ControlTrainer => settings.control_trainer = !settings.control_trainer,
        MainRow::RiderBreathing => settings.rider_breathing = !settings.rider_breathing,
        MainRow::Arcade => settings.arcade = !settings.arcade,
        MainRow::Ghost => settings.ghost = !settings.ghost,
        MainRow::StravaAutoUpload => settings.strava_auto_upload = !settings.strava_auto_upload,
        MainRow::ZwiftControllers => settings.zwift_controllers = !settings.zwift_controllers,
        MainRow::Dashboard => settings.dashboard_enabled = !settings.dashboard_enabled,
        MainRow::Fullscreen => settings.fullscreen = !settings.fullscreen,
        _ => {}
    }
    settings
}

fn strava_row(snap: &Snapshot) -> crate::extras::StravaRow {
    snap.strava.clone()
}

fn kit_name(snap: &Snapshot) -> String {
    snap.kits
        .iter()
        .find(|kit| kit.id == snap.settings.kit)
        .map(|kit| kit.name.clone())
        .unwrap_or_else(|| "Default".to_owned())
}

fn rider_name(snap: &Snapshot) -> String {
    snap.riders
        .iter()
        .find(|rider| rider.id == snap.settings.rider)
        .map(|rider| rider.name.clone())
        .unwrap_or_else(|| snap.settings.rider.clone())
}

fn stepped(
    mut settings: Settings,
    row: MainRow,
    increase: bool,
    riders: &[RiderOption],
    kits: &[RiderOption],
) -> Option<Settings> {
    match row {
        MainRow::ControlTrainer
        | MainRow::ZwiftControllers
        | MainRow::Dashboard
        | MainRow::Fullscreen
        | MainRow::RiderBreathing
        | MainRow::Arcade
        | MainRow::Ghost
        | MainRow::StravaAutoUpload => Some(toggled(settings, row)),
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
        MainRow::Rider => {
            if riders.is_empty() {
                return None;
            }
            let pos = riders
                .iter()
                .position(|rider| rider.id == settings.rider)
                .unwrap_or(0);
            let next = if increase {
                (pos + 1) % riders.len()
            } else {
                (pos + riders.len() - 1) % riders.len()
            };
            settings.rider = riders[next].id.clone();
            Some(settings)
        }
        MainRow::Kit => {
            if kits.is_empty() {
                return None;
            }
            let pos = kits
                .iter()
                .position(|kit| kit.id == settings.kit)
                .unwrap_or(0);
            let next = if increase {
                (pos + 1) % kits.len()
            } else {
                (pos + kits.len() - 1) % kits.len()
            };
            settings.kit = kits[next].id.clone();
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
        | MainRow::RestartRide
        | MainRow::Quit
        | MainRow::OpenRidesFolder
        | MainRow::Strava
        | MainRow::CastTv => None,
    }
}

fn toggle_cast_quality(settings: &mut Settings) {
    settings.cast_quality = match CastQuality::parse(&settings.cast_quality) {
        CastQuality::FullHd1080 => CastQuality::Hd720,
        CastQuality::Hd720 => CastQuality::FullHd1080,
    }
    .as_str()
    .to_owned();
}

fn cast_main_line(cast: &CastSnapshot) -> String {
    match &cast.phase {
        CastPhase::Idle | CastPhase::Scanning => "Cast to TV: Off".to_owned(),
        CastPhase::Connecting { device_name } => {
            format!("Cast to TV: Connecting to {device_name}…")
        }
        CastPhase::Casting {
            device_name,
            height,
            ..
        } => format!("Cast to TV: {device_name} ({height}p)"),
        CastPhase::Error(_) => "Cast to TV: Error".to_owned(),
    }
}

fn cast_main_detail(cast: &CastSnapshot) -> (bool, String) {
    match &cast.phase {
        CastPhase::Error(msg) => (true, msg.clone()),
        CastPhase::Casting {
            device_name,
            width,
            height,
            ..
        } => (
            false,
            format!(
                "Streaming to {device_name} at {width}×{height} (16:9). Open to change or stop."
            ),
        ),
        _ => (
            false,
            "Stream the 3D ride and HUD to a Chromecast or Google TV on this Wi-Fi at 16:9."
                .to_owned(),
        ),
    }
}

fn cast_device_label(device: &CastDeviceInfo) -> String {
    if device.model.is_empty() || device.model == device.name {
        device.name.clone()
    } else {
        format!("{} · {}", device.name, device.model)
    }
}

fn cast_page_status_detail(snap: &Snapshot) -> (String, bool) {
    match &snap.cast.phase {
        CastPhase::Error(msg) => (msg.clone(), true),
        CastPhase::Connecting { device_name } => (
            format!("Connecting to {device_name} and starting live video…"),
            false,
        ),
        CastPhase::Casting {
            device_name,
            width,
            height,
            ..
        } => (
            format!(
                "Casting to {device_name} at {width}×{height}. Press Accept on Stop casting to return to this screen."
            ),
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

/// Text lines for the local screen while single-render TV casting is active.
pub fn cast_card_lines(
    cast: &CastSnapshot,
    power_w: f32,
    speed_kph: f32,
    grade_pct: f32,
) -> (String, String, String) {
    let headline = match &cast.phase {
        CastPhase::Connecting { device_name } => format!("Connecting to {device_name}…"),
        CastPhase::Casting {
            device_name,
            height,
            ..
        } => format!("Casting to {device_name} · {height}p"),
        _ => String::new(),
    };
    let stats_line = format!(
        "{:.0} W  ·  {:.1} km/h  ·  {:+.1}%",
        power_w.round(),
        speed_kph,
        grade_pct
    );
    let hint_line =
        "3D rendering moved to the TV (16:9). Open Settings → Cast to TV to stop.".to_owned();
    (headline, stats_line, hint_line)
}

fn step_volume(value: u8, increase: bool) -> u8 {
    let next = i32::from(value) + if increase { 5 } else { -5 };
    u8::try_from(next.clamp(0, 100)).unwrap_or(0)
}

fn step_f32(value: f32, step: f32, increase: bool, min: f32, max: f32) -> f32 {
    let next = if increase { value + step } else { value - step };
    (next.clamp(min, max) * 100.0).round() / 100.0
}

fn zwift_note(snap: &Snapshot) -> String {
    if !snap.settings.zwift_controllers || snap.controller_status.is_empty() {
        return String::new();
    }
    format!("  {}", snap.controller_status)
}

fn music_folder_line(snap: &Snapshot) -> String {
    match snap.settings.music_folder.as_ref() {
        Some(path) => path.display().to_string(),
        None => "Built-in tracks".to_owned(),
    }
}

fn music_folder_detail(snap: &Snapshot) -> String {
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
        None => format!("{label}    Auto"),
        Some(bpm) => format!("{label}    {bpm} bpm"),
    }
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

fn signal(rssi_dbm: Option<i16>) -> &'static str {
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

fn dashboard_detail(snap: &Snapshot) -> String {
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

fn confirm_view(title: &str, detail: &str, index: usize) -> MenuView {
    MenuView {
        title: title.to_owned(),
        lines: vec!["Yes".to_owned(), "No".to_owned()],
        detail: detail.to_owned(),
        selected: index.min(1),
        bars: Vec::new(),
        warn: false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn snap() -> Snapshot {
        Snapshot {
            settings: Settings::default(),
            status_line: "Simulated rider".to_owned(),
            dashboard: DashboardRun::Off,
            dashboard_urls: Vec::new(),
            dashboard_error: None,
            music_report: String::new(),
            phase: pp_session::LinkPhase::Idle,
            failure_reason: String::new(),
            connected_name: String::new(),
            controller_status: String::new(),
            straps: Vec::new(),
            heart_line: String::new(),
            riders: vec![
                RiderOption {
                    id: "nils".to_owned(),
                    name: "Nils".to_owned(),
                },
                RiderOption {
                    id: "sigrid".to_owned(),
                    name: "Sigrid".to_owned(),
                },
            ],
            kits: vec![RiderOption {
                id: "default".to_owned(),
                name: "Default".to_owned(),
            }],
            strava: crate::extras::StravaRow::Connect,
            in_group: false,
            steam_invites: false,
            cast: CastSnapshot::default(),
            devices: vec![
                Device {
                    id: "FAKE:KICKR".to_owned(),
                    name: "Fake Kickr".to_owned(),
                    rssi_dbm: Some(-72),
                    power_only: false,
                    bars: 2,
                    ftms: true,
                    cycling_power: true,
                    fec: false,
                    remembered: false,
                },
                Device {
                    id: "FAKE:NEO".to_owned(),
                    name: "Fake Neo 2T".to_owned(),
                    rssi_dbm: Some(-48),
                    power_only: true,
                    bars: 4,
                    ftms: false,
                    cycling_power: true,
                    fec: false,
                    remembered: false,
                },
            ],
        }
    }

    #[test]
    fn the_rider_row_shows_the_display_name_and_cycles_ids() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = 6;
        let view = menu.view(&snap());
        assert_eq!(view.lines[6], "Rider    ◀ Nils ▶");
        assert!(view.detail.contains("Left and right"));
        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("rider");
        };
        assert_eq!(settings.rider, "sigrid");
        let mut next = snap();
        next.settings = settings;
        let view = menu.view(&next);
        assert_eq!(view.lines[6], "Rider    ◀ Sigrid ▶");
    }

    #[test]
    fn the_kit_row_lists_only_the_kits_it_was_given() {
        let mut menu = MenuState::default();
        menu.open_main();
        let mut snap = snap();
        snap.kits.push(RiderOption {
            id: "kit-sunrise".to_owned(),
            name: "Sunrise".to_owned(),
        });
        menu.index = 7;
        let view = menu.view(&snap);
        assert_eq!(view.lines[7], "Kit    ◀ Default ▶");
        let Action::Apply(settings) = menu.handle(Command::Right, &snap) else {
            panic!("kit");
        };
        assert_eq!(settings.kit, "kit-sunrise");
        assert_eq!(settings.rider, "nils");
    }

    #[test]
    fn weight_and_difficulty_step_and_clamp() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.handle(Command::Down, &snap());
        menu.handle(Command::Down, &snap());
        let Action::Apply(settings) = menu.handle(Command::Left, &snap()) else {
            panic!("difficulty");
        };
        assert!((settings.trainer_difficulty - 0.45).abs() < 0.001);
        menu.handle(Command::Down, &snap());
        let mut current = snap();
        current.settings = settings;
        let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
            panic!("weight");
        };
        assert!((settings.rider_mass_kg - 75.5).abs() < 0.01);
        current.settings.ftp_w = MAX_FTP_W;
        menu.index = 5;
        let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
            panic!("ftp");
        };
        assert_eq!(settings.ftp_w, MAX_FTP_W);
        menu.index = 0;
        menu.handle(Command::Up, &current);
        assert_eq!(menu.index, 0);
    }

    #[test]
    fn pairing_lists_the_strongest_first_and_disconnect_is_the_last_row() {
        let ranked = rank(&snap().devices);
        assert_eq!(ranked[0].name, "Fake Neo 2T");
        assert_eq!(ranked[1].name, "Fake Kickr");
        let mut menu = MenuState::default();
        menu.open_main();
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Scan
        ));
        let view = menu.view(&snap());
        assert_eq!(view.title, "Trainers");
        assert!(view.lines[0].contains("Fake Neo 2T"));
        assert!(view.lines[0].contains("strong"));
        assert!(view.lines[0].contains("power only, no resistance"));
        assert!(view.lines[1].contains("ok"));
        assert!(!view.lines[1].contains("power only"));
        menu.handle(Command::Down, &snap());
        menu.handle(Command::Down, &snap());
        menu.handle(Command::Down, &snap());
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Disconnect
        ));
    }

    #[test]
    fn confirm_yes_quits_and_no_returns_and_bluetooth_has_a_plain_hint() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = 17;
        menu.handle(Command::Accept, &snap());
        assert_eq!(menu.page(), Page::ConfirmQuit);
        menu.handle(Command::Down, &snap());
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::None
        ));
        assert_eq!(menu.page(), Page::Main);
        menu.index = 17;
        menu.handle(Command::Accept, &snap());
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Quit
        ));
        let mut offline = snap();
        offline.status_line = "Bluetooth unavailable: off".to_owned();
        offline.devices.clear();
        menu.open_main();
        menu.handle(Command::Accept, &offline);
        let view = menu.view(&offline);
        assert!(view.detail.contains("Bluetooth is unavailable"));
        menu.save_error = "Could not save settings: denied".to_owned();
        let view = menu.view(&snap());
        assert!(view.detail.contains("Could not save"));
    }

    #[test]
    fn heart_settings_rows_render_and_step_to_auto() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = 26;
        let view = menu.view(&snap());
        assert_eq!(view.lines[26], "Resting HR    Auto");
        assert!(view.detail.contains("Karvonen"));

        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("resting hr");
        };
        assert_eq!(settings.resting_hr_bpm, Some(60));
        let mut next = snap();
        next.settings = settings;
        let view = menu.view(&next);
        assert_eq!(view.lines[26], "Resting HR    60 bpm");

        menu.index = 27;
        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("max hr");
        };
        assert_eq!(settings.max_hr_bpm, Some(185));
        next.settings = settings.clone();
        let view = menu.view(&next);
        assert_eq!(view.lines[27], "Max HR    185 bpm");

        menu.index = 28;
        let Action::Apply(settings) = menu.handle(Command::Right, &next) else {
            panic!("lthr");
        };
        assert_eq!(settings.lthr_bpm, Some(165));

        next.settings.resting_hr_bpm = Some(MIN_RESTING_HR_BPM);
        menu.index = 26;
        let Action::Apply(settings) = menu.handle(Command::Left, &next) else {
            panic!("clear resting");
        };
        assert!(settings.resting_hr_bpm.is_none());

        next.settings.lthr_bpm = Some(MIN_LTHR_BPM);
        menu.index = 28;
        let Action::Apply(settings) = menu.handle(Command::Left, &next) else {
            panic!("clear lthr");
        };
        assert!(settings.lthr_bpm.is_none());
    }

    #[test]
    fn equal_signals_stay_in_name_order() {
        let devices = vec![
            Device {
                id: "b".to_owned(),
                name: "Beta".to_owned(),
                rssi_dbm: Some(-70),
                power_only: false,
                bars: 2,
                ftms: false,
                cycling_power: false,
                fec: false,
                remembered: false,
            },
            Device {
                id: "a".to_owned(),
                name: "Alpha".to_owned(),
                rssi_dbm: Some(-70),
                power_only: false,
                bars: 2,
                ftms: false,
                cycling_power: false,
                fec: false,
                remembered: false,
            },
        ];
        let ranked = rank(&devices);
        assert_eq!(ranked[0].name, "Alpha");
        assert_eq!(signal(None), "no signal");
        assert_eq!(signal(Some(-80)), "weak");
    }

    #[test]
    fn music_volume_stays_at_index_eleven_for_smoke_navigation() {
        assert_eq!(MainRow::MusicVolume.index(), 11);
        assert_eq!(MainRow::CastTv.index(), 29);
    }

    #[test]
    fn cast_page_opens_toggles_quality_and_controls_devices() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::CastTv.index();
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::OpenCast
        ));
        assert_eq!(menu.page(), Page::Cast);

        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("cast quality");
        };
        assert_eq!(settings.cast_quality, "720p");

        let mut with_720 = snap();
        with_720.settings.cast_quality = "720p".to_owned();
        let Action::Apply(settings) = menu.handle(Command::Accept, &with_720) else {
            panic!("cast quality accept");
        };
        assert_eq!(settings.cast_quality, "1080p");

        menu.index = 1;
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::ScanCast
        ));

        let mut discovered = snap();
        discovered.cast.devices.push(CastDeviceInfo {
            id: "cast-living-room".to_owned(),
            name: "Living Room TV".to_owned(),
            model: "Chromecast".to_owned(),
            host: "192.168.1.50".to_owned(),
            port: 8009,
        });
        menu.handle(Command::Down, &discovered);
        let Action::StartCast(id) = menu.handle(Command::Accept, &discovered) else {
            panic!("start cast");
        };
        assert_eq!(id, "cast-living-room");

        let mut casting = discovered.clone();
        casting.cast.phase = CastPhase::Casting {
            device_name: "Living Room TV".to_owned(),
            width: 1920,
            height: 1080,
        };
        menu.page = Page::Cast;
        menu.index = 1;
        assert!(matches!(
            menu.handle(Command::Accept, &casting),
            Action::StopCast
        ));

        menu.page = Page::Cast;
        menu.index = 0;
        assert!(matches!(
            menu.handle(Command::Back, &casting),
            Action::CloseCast
        ));
        assert_eq!(menu.page(), Page::Main);
        assert_eq!(menu.index, MainRow::CastTv.index());
    }

    #[test]
    fn cast_card_lines_format_headline_stats_and_hint() {
        let cast = CastSnapshot {
            phase: CastPhase::Casting {
                device_name: "Living Room TV".to_owned(),
                width: 1920,
                height: 1080,
            },
            ..CastSnapshot::default()
        };
        let (headline, stats, hint) = cast_card_lines(&cast, 212.4, 31.26, 4.8);
        assert_eq!(headline, "Casting to Living Room TV · 1080p");
        assert_eq!(stats, "212 W  ·  31.3 km/h  ·  +4.8%");
        assert!(hint.contains("Cast to TV"));

        let connecting = CastSnapshot {
            phase: CastPhase::Connecting {
                device_name: "Kitchen TV".to_owned(),
            },
            ..CastSnapshot::default()
        };
        let (headline, _, _) = cast_card_lines(&connecting, 0.0, 0.0, 0.0);
        assert_eq!(headline, "Connecting to Kitchen TV…");
    }
}
