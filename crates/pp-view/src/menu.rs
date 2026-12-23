//! Settings menu as a state machine.
//!
//! Focus stops at the ends (it does not wrap): the smoke test walks three
//! steps from the first trainer to "Disconnect". The Godot side only draws
//! [`MenuView`] and performs [`Action`].

use pp_session::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, DashboardRun, MAX_BIKE_MASS_KG,
    MAX_CAST_DELAY_S, MAX_FTP_W, MAX_LTHR_BPM, MAX_MAX_HR_BPM, MAX_RESTING_HR_BPM,
    MAX_RIDER_MASS_KG, MAX_TRAINER_DIFFICULTY, MAX_VIEW_DISTANCE_M, MIN_BIKE_MASS_KG, MIN_FTP_W,
    MIN_LTHR_BPM, MIN_MAX_HR_BPM, MIN_RESTING_HR_BPM, MIN_RIDER_MASS_KG, MIN_TRAINER_DIFFICULTY,
    MIN_VIEW_DISTANCE_M, Settings, VIEW_DISTANCE_STEP_M, clamp_view_distance_m,
};

/// One row on the main settings page, in focus order.
///
/// Section titles are not rows. [`SECTIONS`] inserts them into [`MenuView::lines`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MainRow {
    /// Trainer link and pairing.
    Trainer,
    /// Resistance follows the road.
    ControlTrainer,
    /// Trainer difficulty percent.
    TrainerDifficulty,
    /// Heart-rate strap list.
    HeartRate,
    /// Zwift Click / Play / Ride.
    ZwiftControllers,
    /// OpenBikeControl remotes over Bluetooth and the local network.
    OpenBikeControl,
    /// Rider mass.
    RiderWeight,
    /// Bike mass.
    BikeWeight,
    /// Functional threshold power.
    Ftp,
    /// Resting heart rate.
    RestingHr,
    /// Max heart rate.
    MaxHr,
    /// Threshold heart rate.
    ThresholdHr,
    /// Time of day preset.
    TimeOfDay,
    /// Weather preset.
    Weather,
    /// Computer riders count.
    BotsCount,
    /// Classic or all computer-rider presets.
    BotRiders,
    /// Fish and powerups.
    Arcade,
    /// Best-lap ghost.
    Ghost,
    /// Corner course plan on the ride HUD.
    Minimap,
    /// Full screen toggle.
    Fullscreen,
    /// Terrain view distance around the rider.
    ViewDistance,
    /// Music volume.
    MusicVolume,
    /// Ambient sound volume.
    AmbientVolume,
    /// Sound effects volume.
    EffectsVolume,
    /// Rider breathing sound.
    RiderBreathing,
    /// Spoken ride cues (coach announcer).
    Announcer,
    /// Coach announcer volume.
    AnnouncerVolume,
    /// Custom music folder.
    MusicFolder,
    /// Companion dashboard.
    Dashboard,
    /// Google Cast TV streaming.
    CastTv,
    /// Trainer grade timing during Google Cast playback.
    CastDelay,
    /// Strava connect row.
    Strava,
    /// Strava auto-upload.
    StravaAutoUpload,
    /// Open the rides folder.
    OpenRidesFolder,
}

impl MainRow {
    /// Every main page row, top to bottom. Section headers are not included.
    pub const ALL: &[MainRow] = &[
        MainRow::Trainer,
        MainRow::ControlTrainer,
        MainRow::TrainerDifficulty,
        MainRow::HeartRate,
        MainRow::ZwiftControllers,
        MainRow::OpenBikeControl,
        MainRow::RiderWeight,
        MainRow::BikeWeight,
        MainRow::Ftp,
        MainRow::RestingHr,
        MainRow::MaxHr,
        MainRow::ThresholdHr,
        MainRow::TimeOfDay,
        MainRow::Weather,
        MainRow::BotsCount,
        MainRow::BotRiders,
        MainRow::Arcade,
        MainRow::Ghost,
        MainRow::Minimap,
        MainRow::Fullscreen,
        MainRow::ViewDistance,
        MainRow::MusicVolume,
        MainRow::AmbientVolume,
        MainRow::EffectsVolume,
        MainRow::RiderBreathing,
        MainRow::Announcer,
        MainRow::AnnouncerVolume,
        MainRow::MusicFolder,
        MainRow::Dashboard,
        MainRow::CastTv,
        MainRow::CastDelay,
        MainRow::Strava,
        MainRow::StravaAutoUpload,
        MainRow::OpenRidesFolder,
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

/// Number of focusable rows on the main settings page.
pub const MAIN_ROW_COUNT: usize = MainRow::ALL.len();

/// Section title, then the rows under it. Headers are not focusable.
const SECTIONS: &[(&str, &[MainRow])] = &[
    (
        "Hardware",
        &[
            MainRow::Trainer,
            MainRow::ControlTrainer,
            MainRow::TrainerDifficulty,
            MainRow::HeartRate,
            MainRow::ZwiftControllers,
            MainRow::OpenBikeControl,
        ],
    ),
    (
        "Rider & zones",
        &[
            MainRow::RiderWeight,
            MainRow::BikeWeight,
            MainRow::Ftp,
            MainRow::RestingHr,
            MainRow::MaxHr,
            MainRow::ThresholdHr,
        ],
    ),
    (
        "World & ride",
        &[
            MainRow::TimeOfDay,
            MainRow::Weather,
            MainRow::BotsCount,
            MainRow::BotRiders,
            MainRow::Arcade,
            MainRow::Ghost,
            MainRow::Minimap,
        ],
    ),
    (
        "Audio & display",
        &[
            MainRow::Fullscreen,
            MainRow::ViewDistance,
            MainRow::MusicVolume,
            MainRow::AmbientVolume,
            MainRow::EffectsVolume,
            MainRow::RiderBreathing,
            MainRow::Announcer,
            MainRow::AnnouncerVolume,
            MainRow::MusicFolder,
        ],
    ),
    (
        "Connected & files",
        &[
            MainRow::Dashboard,
            MainRow::CastTv,
            MainRow::CastDelay,
            MainRow::Strava,
            MainRow::StravaAutoUpload,
            MainRow::OpenRidesFolder,
        ],
    ),
];

/// Lines on the main page, including one header per section.
#[must_use]
pub fn main_display_count() -> usize {
    SECTIONS.iter().map(|(_, rows)| 1 + rows.len()).sum()
}

/// Display line for a focusable row. The line is never a section header.
#[must_use]
pub fn display_index(row: MainRow) -> usize {
    let mut display = 0;
    for (_, rows) in SECTIONS {
        display += 1;
        for candidate in *rows {
            if *candidate == row {
                return display;
            }
            display += 1;
        }
    }
    display
}

/// Focusable row at a display line. `None` when that line is a header or past the end.
#[must_use]
fn row_at_display(display_index: usize) -> Option<MainRow> {
    let mut display = 0;
    for (_, rows) in SECTIONS {
        if display == display_index {
            return None;
        }
        display += 1;
        for row in *rows {
            if display == display_index {
                return Some(*row);
            }
            display += 1;
        }
    }
    None
}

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

/// Pad-link words for the two controller rows. Each row reads its own line.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ControllerStatus {
    /// Zwift Click / Play / Ride. Empty when that row is off.
    pub zwift: String,
    /// OpenBikeControl remotes. Empty when that row is off.
    pub openbike: String,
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
    /// Per-radio pad-link status. A row stays blank when that radio is off.
    pub controller_status: ControllerStatus,
    /// Heart-rate straps from the strap link.
    pub straps: Vec<Device>,
    /// One line for the heart-rate list: scanning, connected, failed.
    pub heart_line: String,
    /// Rider presets, id then display name, in menu order.
    pub riders: Vec<RiderOption>,
    /// `default` plus the kits this profile has unlocked.
    pub kits: Vec<RiderOption>,
    /// Cosmetic bike frames in menu order.
    pub bikes: Vec<RiderOption>,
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
    /// Parallel to [`Self::lines`]. `true` is a section header, which is not focusable.
    /// Non-main pages are empty or all `false`.
    pub headers: Vec<bool>,
    /// Explanation under the rows.
    pub detail: String,
    /// Highlighted row.
    pub selected: usize,
    /// Signal bars for each row. `None` hides the bars (settings and the disconnect row).
    pub bars: Vec<Option<u8>>,
    /// The detail line is a failure, drawn in the warning colour.
    pub warn: bool,
    /// Companion dashboard URL as a QR module grid when the server is running.
    pub dashboard_qr: Option<crate::qr::QrModuleGrid>,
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
    /// Pairing or Heart was opened from Title or Pause, so Back closes the menu.
    direct_subpage: bool,
}

impl Default for MenuState {
    fn default() -> Self {
        Self {
            open: false,
            page: Page::Main,
            index: 0,
            selected_id: String::new(),
            save_error: String::new(),
            direct_subpage: false,
        }
    }
}

impl MenuState {
    /// Open the pairing page from Title or Pause. Back closes the menu.
    pub fn open_pairing(&mut self) {
        self.open = true;
        self.page = Page::Pairing;
        self.index = 0;
        self.selected_id.clear();
        self.direct_subpage = true;
    }

    /// Show the main page at the first row.
    pub fn open_main(&mut self) {
        self.open = true;
        self.page = Page::Main;
        self.index = 0;
        self.direct_subpage = false;
    }

    /// Open the heart-rate list from Title or Pause. Back closes the menu.
    pub fn open_heart(&mut self) {
        self.open = true;
        self.page = Page::Heart;
        self.index = 0;
        self.selected_id.clear();
        self.direct_subpage = true;
    }

    /// Move the highlight. A mouse hover passes a display line.
    ///
    /// On the main page, header lines are ignored so focus stays on a [`MainRow`].
    pub fn hover(&mut self, display_index: usize) {
        if !self.open {
            return;
        }
        if self.page == Page::Main {
            if let Some(row) = row_at_display(display_index) {
                self.index = row.index();
            }
        } else {
            self.index = display_index;
        }
    }

    /// Display lines for the main page, including section headers.
    /// Other pages depend on the snapshot, so this returns 0 there.
    #[must_use]
    pub fn display_row_count(&self) -> usize {
        if self.page == Page::Main {
            main_display_count()
        } else {
            0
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
                "Keep riding",
                "Restart ride",
                self.index,
            ),
            Page::ConfirmQuit => confirm_view(
                "Quit Penguin Pass?",
                "The ride stops. Settings are already saved.",
                "Keep playing",
                "Quit",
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
                        self.direct_subpage = false;
                        return Action::Scan;
                    }
                    MainRow::HeartRate => {
                        self.page = Page::Heart;
                        self.index = 0;
                        self.selected_id.clear();
                        self.direct_subpage = false;
                        return Action::OpenHeart;
                    }
                    MainRow::MusicFolder => return Action::ChooseMusicFolder,
                    MainRow::OpenRidesFolder => return Action::OpenRides,
                    MainRow::CastTv => {
                        self.page = Page::Cast;
                        self.index = 0;
                        return Action::OpenCast;
                    }
                    MainRow::Arcade
                    | MainRow::Ghost
                    | MainRow::Minimap
                    | MainRow::StravaAutoUpload
                    | MainRow::ControlTrainer
                    | MainRow::ZwiftControllers
                    | MainRow::OpenBikeControl
                    | MainRow::Dashboard
                    | MainRow::Fullscreen
                    | MainRow::RiderBreathing => {
                        return Action::Apply(toggled(snap.settings.clone(), row));
                    }
                    MainRow::Strava => return Action::Strava,
                    MainRow::BotRiders => {
                        let mut settings = snap.settings.clone();
                        settings.bot_riders =
                            crate::extras::toggle_bot_riders(&settings.bot_riders);
                        return Action::Apply(settings);
                    }
                    MainRow::Announcer => {
                        let mut settings = snap.settings.clone();
                        settings.announcer =
                            crate::extras::cycle_announcer(&settings.announcer, true);
                        return Action::Apply(settings);
                    }
                    MainRow::TrainerDifficulty
                    | MainRow::CastDelay
                    | MainRow::RiderWeight
                    | MainRow::BikeWeight
                    | MainRow::Ftp
                    | MainRow::ViewDistance
                    | MainRow::MusicVolume
                    | MainRow::AmbientVolume
                    | MainRow::EffectsVolume
                    | MainRow::AnnouncerVolume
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
                if let Some(settings) = stepped(snap.settings.clone(), row, increase) {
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
                self.leave_subpage(MainRow::Trainer);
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
            Command::Back => self.leave_subpage(MainRow::HeartRate),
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
            format!("Cast quality    {}", quality.label()),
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

        let (detail, warn) = if matches!(snap.cast.phase, CastPhase::Error(_)) {
            cast_page_status_detail(snap)
        } else if index == 0 {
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
            headers: plain_headers(lines.len()),
            lines,
            detail,
            selected: index,
            bars: Vec::new(),
            warn,
            dashboard_qr: None,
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
            headers: plain_headers(lines.len()),
            lines,
            detail: snap.heart_line.clone(),
            selected: index,
            bars,
            warn: snap.heart_line.to_ascii_lowercase().contains("fail"),
            dashboard_qr: None,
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
                let confirm = self.index == 1;
                self.page = Page::Main;
                self.index = 0;
                if confirm {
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

    fn leave_subpage(&mut self, return_row: MainRow) {
        if self.direct_subpage {
            self.direct_subpage = false;
            self.close();
        } else {
            self.page = Page::Main;
            self.index = return_row.index();
        }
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
        let focus = self.index.min(MAIN_ROW_COUNT - 1);
        let focus_row = MainRow::from_index(focus);
        let mut lines = Vec::with_capacity(main_display_count());
        let mut headers = Vec::with_capacity(main_display_count());
        let mut selected = 0;
        for (title, rows) in SECTIONS {
            lines.push((*title).to_owned());
            headers.push(true);
            for row in *rows {
                if Some(*row) == focus_row {
                    selected = lines.len();
                }
                lines.push(main_row_line(*row, snap));
                headers.push(false);
            }
        }
        let (cast_warn, cast_detail) = cast_main_detail(&snap.cast);
        let detail = if !self.save_error.is_empty() {
            self.save_error.clone()
        } else {
            match focus_row {
                Some(MainRow::TrainerDifficulty) => "How much of the hill the trainer makes you feel. On-screen speed always uses the real hill.".to_owned(),
                Some(MainRow::HeartRate) => "Open this to scan for a strap. The ride keeps going.".to_owned(),
                Some(MainRow::ZwiftControllers) => "Look for Zwift Click, Play, and Ride controllers.".to_owned(),
                Some(MainRow::OpenBikeControl) => "Look for OpenBikeControl remotes over Bluetooth and the local network. BikeControl can bridge Di2, AXS, and Zwift controllers.".to_owned(),
                Some(MainRow::Dashboard) => dashboard_detail(snap),
                Some(MainRow::Trainer) => "Open this to scan and connect. The ride keeps going.".to_owned(),
                Some(MainRow::ViewDistance) => "How far terrain stays loaded around the rider. Higher fills sweeping valley views and costs more GPU.".to_owned(),
                Some(MainRow::MusicVolume) => "How loud the music is. Left and right change it immediately.".to_owned(),
                Some(MainRow::AmbientVolume) => "Birds, wind, and the odd bell or stream. Left and right change it immediately.".to_owned(),
                Some(MainRow::EffectsVolume) => "The bike, the rush of air, and the ride's cues.".to_owned(),
                Some(MainRow::RiderBreathing) => "A quiet breath that follows how hard you are working.".to_owned(),
                Some(MainRow::Announcer) => {
                    "Spoken ride cues. Off is silent. Male is Puck. Female is Zephyr. Reduced speaks less often.".to_owned()
                }
                Some(MainRow::AnnouncerVolume) => {
                    "How loud the coach is. Left and right change it immediately.".to_owned()
                }
                Some(MainRow::MusicFolder) => music_folder_detail(snap),
                Some(MainRow::OpenRidesFolder) => "Show the folder of saved rides in the file manager.".to_owned(),
                Some(MainRow::Arcade) => "Fish to steer for, and the powerups they award.".to_owned(),
                Some(MainRow::Ghost) => "A pale rider on your best first lap.".to_owned(),
                Some(MainRow::Minimap) => {
                    "A small plan of the course and where you are on it.".to_owned()
                }
                Some(MainRow::TimeOfDay) => "A live day and night cycle, or hold at day, dawn, sunset, or night.".to_owned(),
                Some(MainRow::Weather) => {
                    "Sunny, drifting weather, light to heavy clouds, rain, snow, or fog.".to_owned()
                }
                Some(MainRow::BotsCount) => "Computer riders on the road. Off, or a small group.".to_owned(),
                Some(MainRow::BotRiders) => {
                    "Classic keeps computer riders grounded. All mixes in Penguin, Goblin, Orc, Yeti, and Cyber-Rider.".to_owned()
                }
                Some(MainRow::Strava) => "Open Strava in the browser, or disconnect.".to_owned(),
                Some(MainRow::StravaAutoUpload) => "Send a saved ride when Strava is connected.".to_owned(),
                Some(MainRow::RestingHr) => "Resting HR feeds Karvonen heart-rate reserve when threshold HR is not set. Left and right change it. Auto leaves it unset.".to_owned(),
                Some(MainRow::MaxHr) => "Max HR sets percent-of-max zones when threshold and resting are not both set. Auto uses your highest sustained HR from rides.".to_owned(),
                Some(MainRow::ThresholdHr) => "Threshold HR overrides Karvonen and max HR for zone boundaries. Auto leaves it unset.".to_owned(),
                Some(MainRow::CastTv) => cast_detail,
                Some(MainRow::CastDelay) => "Leave Off for real-time mirroring. Increase only if hills feel early.".to_owned(),
                _ => String::new(),
            }
        };
        let warn = matches!(focus_row, Some(MainRow::CastTv)) && cast_warn;
        MenuView {
            title: "Settings".to_owned(),
            lines,
            headers,
            detail,
            selected,
            bars: Vec::new(),
            warn,
            dashboard_qr: dashboard_qr(snap),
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
            headers: plain_headers(lines.len()),
            lines,
            detail,
            selected: index,
            bars,
            warn: failed,
            dashboard_qr: None,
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
        MainRow::Minimap => settings.minimap = !settings.minimap,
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

fn main_row_line(row: MainRow, snap: &Snapshot) -> String {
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
        MainRow::Arcade => format!("Fish and powerups    {}", on_off(settings.arcade)),
        MainRow::Ghost => format!("Ghost    {}", on_off(settings.ghost)),
        MainRow::Minimap => format!("Minimap    {}", on_off(settings.minimap)),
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
    if snap.heart_line.is_empty() {
        "Pair strap"
    } else {
        snap.heart_line.as_str()
    }
}

fn stepped(mut settings: Settings, row: MainRow, increase: bool) -> Option<Settings> {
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
        MainRow::Announcer => {
            settings.announcer = crate::extras::cycle_announcer(&settings.announcer, increase);
            Some(settings)
        }
        MainRow::ViewDistance => {
            settings.view_distance_m = step_view_distance(settings.view_distance_m, increase);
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
        CastPhase::Idle | CastPhase::Scanning => "Cast to TV    Off".to_owned(),
        CastPhase::Connecting { device_name } => {
            format!("Cast to TV    Connecting to {device_name}…")
        }
        CastPhase::Casting {
            device_name,
            height,
            ..
        } => format!("Cast to TV    {device_name} ({height}p)"),
        CastPhase::Error(_) => "Cast to TV    Error".to_owned(),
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

fn step_volume(value: u8, increase: bool) -> u8 {
    let next = i32::from(value) + if increase { 5 } else { -5 };
    u8::try_from(next.clamp(0, 100)).unwrap_or(0)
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
        None => format!("{label}    ◀ Auto ▶"),
        Some(bpm) => format!("{label}    ◀ {bpm} bpm ▶"),
    }
}

fn plain_headers(len: usize) -> Vec<bool> {
    vec![false; len]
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

fn confirm_view(
    title: &str,
    detail: &str,
    safe_label: &str,
    action_label: &str,
    index: usize,
) -> MenuView {
    let lines = vec![safe_label.to_owned(), action_label.to_owned()];
    MenuView {
        title: title.to_owned(),
        headers: plain_headers(lines.len()),
        lines,
        detail: detail.to_owned(),
        selected: index.min(1),
        bars: Vec::new(),
        warn: false,
        dashboard_qr: None,
    }
}

/// QR for the first dashboard URL when the companion server is listening.
fn dashboard_qr(snap: &Snapshot) -> Option<crate::qr::QrModuleGrid> {
    match snap.dashboard {
        DashboardRun::Running => snap
            .dashboard_urls
            .first()
            .and_then(|url| crate::qr::encode_url(url)),
        DashboardRun::Off | DashboardRun::Starting | DashboardRun::Failed => None,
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
            controller_status: ControllerStatus::default(),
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
            bikes: vec![RiderOption {
                id: "all-rounder".to_owned(),
                name: "All-Rounder Road".to_owned(),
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
    fn cast_delay_is_a_bounded_stepper_right_after_cast() {
        let mut menu = MenuState::default();
        menu.open_main();
        let mut sample = snap();
        menu.index = MainRow::CastTv.index();
        menu.handle(Command::Down, &sample);
        assert_eq!(menu.index, MainRow::CastDelay.index());
        let row = display_index(MainRow::CastDelay);
        assert_eq!(menu.view(&sample).lines[row], "Cast delay    ◀ Off ▶");
        for (command, from, to) in [
            (Command::Left, 0.0, 0.0),
            (Command::Right, 3.0, 3.5),
            (Command::Left, 4.0, 3.5),
            (Command::Right, MAX_CAST_DELAY_S, MAX_CAST_DELAY_S),
        ] {
            sample.settings.cast_delay_s = from;
            let Action::Apply(settings) = menu.handle(command, &sample) else {
                panic!("Cast delay must apply immediately");
            };
            assert_eq!(settings.cast_delay_s, to);
        }
        sample.settings.cast_delay_s = 3.5;
        assert_eq!(menu.view(&sample).lines[row], "Cast delay    ◀ 3.5 s ▶");
    }

    #[test]
    fn grouped_rows_follow_section_order() {
        assert_eq!(MAIN_ROW_COUNT, MainRow::ALL.len());
        assert_eq!(main_display_count(), MAIN_ROW_COUNT + SECTIONS.len());
        let mut flat = Vec::new();
        let mut previous = None;
        for (_, rows) in SECTIONS {
            flat.extend_from_slice(rows);
            for row in *rows {
                if let Some(before) = previous {
                    assert!(row.index() > before);
                }
                previous = Some(row.index());
            }
        }
        assert_eq!(flat.as_slice(), MainRow::ALL);
        assert_eq!(previous, Some(MAIN_ROW_COUNT - 1));
        assert!(MainRow::HeartRate.index() > MainRow::TrainerDifficulty.index());
        assert!(MainRow::HeartRate.index() < MainRow::ZwiftControllers.index());
        assert!(MainRow::OpenBikeControl.index() > MainRow::ZwiftControllers.index());
        assert!(MainRow::OpenBikeControl.index() < MainRow::RiderWeight.index());
    }

    #[test]
    fn minimap_row_toggles_with_accept_and_arrows() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::Minimap.index();
        let view = menu.view(&snap());
        assert_eq!(view.lines[display_index(MainRow::Minimap)], "Minimap    On");
        assert_eq!(
            view.detail,
            "A small plan of the course and where you are on it."
        );

        let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) else {
            panic!("accept should toggle Minimap");
        };
        assert!(!settings.minimap);

        let mut off = snap();
        off.settings.minimap = false;
        let view = menu.view(&off);
        assert_eq!(
            view.lines[display_index(MainRow::Minimap)],
            "Minimap    Off"
        );

        let Action::Apply(settings) = menu.handle(Command::Right, &off) else {
            panic!("right should toggle Minimap");
        };
        assert!(settings.minimap);
    }

    #[test]
    fn openbikecontrol_row_toggles_with_accept_and_arrows() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::OpenBikeControl.index();
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[display_index(MainRow::OpenBikeControl)],
            "OpenBikeControl    Off"
        );
        assert_eq!(
            view.detail,
            "Look for OpenBikeControl remotes over Bluetooth and the local network. BikeControl can bridge Di2, AXS, and Zwift controllers."
        );

        let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) else {
            panic!("accept should toggle OpenBikeControl");
        };
        assert!(settings.openbikecontrol);

        let mut on = snap();
        on.settings.openbikecontrol = true;
        let view = menu.view(&on);
        assert_eq!(
            view.lines[display_index(MainRow::OpenBikeControl)],
            "OpenBikeControl    On"
        );

        let Action::Apply(settings) = menu.handle(Command::Right, &on) else {
            panic!("right should toggle OpenBikeControl");
        };
        assert!(!settings.openbikecontrol);

        let Action::Apply(settings) = menu.handle(Command::Left, &on) else {
            panic!("left should toggle OpenBikeControl");
        };
        assert!(!settings.openbikecontrol);
    }

    #[test]
    fn controller_rows_show_their_own_status() {
        let mut menu = MenuState::default();
        menu.open_main();
        let mut sample = snap();
        sample.settings.zwift_controllers = true;
        sample.settings.openbikecontrol = true;
        sample.controller_status.zwift = "1 connected".to_owned();
        sample.controller_status.openbike = "2 connected · 80%".to_owned();
        let view = menu.view(&sample);
        assert_eq!(
            view.lines[display_index(MainRow::ZwiftControllers)],
            "Zwift controllers    On  1 connected"
        );
        assert_eq!(
            view.lines[display_index(MainRow::OpenBikeControl)],
            "OpenBikeControl    On  2 connected · 80%"
        );
    }

    #[test]
    fn section_headers_are_skipped_by_focus() {
        let mut menu = MenuState::default();
        menu.open_main();
        assert_eq!(menu.display_row_count(), main_display_count());
        let view = menu.view(&snap());
        assert_eq!(view.headers.len(), view.lines.len());
        let titles: Vec<_> = view
            .lines
            .iter()
            .enumerate()
            .filter(|(index, _)| view.headers[*index])
            .map(|(_, line)| line.as_str())
            .collect();
        assert_eq!(
            titles,
            [
                "Hardware",
                "Rider & zones",
                "World & ride",
                "Audio & display",
                "Connected & files",
            ]
        );
        assert!(!view.headers[view.selected]);
        assert_eq!(view.selected, display_index(MainRow::Trainer));
        assert!(view.lines.iter().all(|line| {
            !line.starts_with("Rider    ") && !line.starts_with("Kit    ") && line != "Quit"
        }));

        menu.hover(0);
        assert_eq!(menu.index, MainRow::Trainer.index());
        menu.hover(display_index(MainRow::Ftp));
        assert_eq!(menu.index, MainRow::Ftp.index());
        menu.hover(0);
        assert_eq!(menu.index, MainRow::Ftp.index());

        menu.index = MainRow::Trainer.index();
        menu.handle(Command::Up, &snap());
        assert_eq!(menu.index, MainRow::Trainer.index());
        for _ in 0..MAIN_ROW_COUNT {
            let view = menu.view(&snap());
            assert!(!view.headers[view.selected]);
            menu.handle(Command::Down, &snap());
        }
        assert_eq!(menu.index, MainRow::OpenRidesFolder.index());
        menu.handle(Command::Down, &snap());
        assert_eq!(menu.index, MainRow::OpenRidesFolder.index());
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
        menu.index = MainRow::RiderWeight.index();
        let mut current = snap();
        current.settings = settings;
        let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
            panic!("weight");
        };
        assert!((settings.rider_mass_kg - 75.5).abs() < 0.01);
        current.settings.ftp_w = MAX_FTP_W;
        menu.index = MainRow::Ftp.index();
        let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
            panic!("ftp");
        };
        assert_eq!(settings.ftp_w, MAX_FTP_W);
        menu.index = MainRow::Trainer.index();
        menu.handle(Command::Up, &current);
        assert_eq!(menu.index, MainRow::Trainer.index());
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
    fn confirms_default_to_the_safe_row() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.page = Page::ConfirmQuit;
        menu.index = 0;
        let view = menu.view(&snap());
        assert_eq!(
            view.lines,
            vec!["Keep playing".to_owned(), "Quit".to_owned()]
        );
        assert_eq!(view.selected, 0);
        assert!(view.headers.iter().all(|header| !header));
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::None
        ));
        assert_eq!(menu.page(), Page::Main);

        menu.page = Page::ConfirmQuit;
        menu.index = 1;
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Quit
        ));

        menu.page = Page::ConfirmRestart;
        menu.index = 0;
        let view = menu.view(&snap());
        assert_eq!(view.lines[0], "Keep riding");
        assert_eq!(view.lines[1], "Restart ride");
        assert_eq!(view.selected, 0);
        menu.index = 1;
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Restart
        ));
    }

    #[test]
    fn bluetooth_failure_has_a_plain_hint() {
        let mut menu = MenuState::default();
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
        menu.index = MainRow::RestingHr.index();
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[display_index(MainRow::RestingHr)],
            "Resting HR    ◀ Auto ▶"
        );
        assert!(view.detail.contains("Karvonen"));

        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("resting hr");
        };
        assert_eq!(settings.resting_hr_bpm, Some(60));
        let mut next = snap();
        next.settings = settings;
        let view = menu.view(&next);
        assert_eq!(
            view.lines[display_index(MainRow::RestingHr)],
            "Resting HR    ◀ 60 bpm ▶"
        );

        menu.index = MainRow::MaxHr.index();
        let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
            panic!("max hr");
        };
        assert_eq!(settings.max_hr_bpm, Some(185));
        next.settings = settings.clone();
        let view = menu.view(&next);
        assert_eq!(
            view.lines[display_index(MainRow::MaxHr)],
            "Max HR    ◀ 185 bpm ▶"
        );

        menu.index = MainRow::ThresholdHr.index();
        let Action::Apply(settings) = menu.handle(Command::Right, &next) else {
            panic!("lthr");
        };
        assert_eq!(settings.lthr_bpm, Some(165));

        next.settings.resting_hr_bpm = Some(MIN_RESTING_HR_BPM);
        menu.index = MainRow::RestingHr.index();
        let Action::Apply(settings) = menu.handle(Command::Left, &next) else {
            panic!("clear resting");
        };
        assert!(settings.resting_hr_bpm.is_none());

        next.settings.lthr_bpm = Some(MIN_LTHR_BPM);
        menu.index = MainRow::ThresholdHr.index();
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
    fn steppers_and_heart_rate_use_the_value_gap() {
        let mut menu = MenuState::default();
        menu.open_main();
        let sample = snap();
        let settings = &sample.settings;
        let view = menu.view(&sample);
        assert_eq!(
            view.lines[display_index(MainRow::TrainerDifficulty)],
            format!(
                "Trainer difficulty    ◀ {}% ▶",
                (settings.trainer_difficulty * 100.0).round() as i32
            )
        );
        assert_eq!(
            view.lines[display_index(MainRow::RiderWeight)],
            format!("Rider weight    ◀ {:.1} kg ▶", settings.rider_mass_kg)
        );
        assert_eq!(
            view.lines[display_index(MainRow::BikeWeight)],
            format!("Bike weight    ◀ {:.1} kg ▶", settings.bike_mass_kg)
        );
        assert_eq!(
            view.lines[display_index(MainRow::Ftp)],
            format!("FTP    ◀ {} W ▶", settings.ftp_w)
        );
        assert_eq!(
            view.lines[display_index(MainRow::ViewDistance)],
            format!("View distance    ◀ {} m ▶", settings.view_distance_m)
        );
        assert_eq!(
            view.lines[display_index(MainRow::MusicVolume)],
            format!("Music volume    ◀ {}% ▶", settings.music_volume)
        );
        assert_eq!(
            view.lines[display_index(MainRow::AmbientVolume)],
            format!("Ambient sound    ◀ {}% ▶", settings.ambient_volume)
        );
        assert_eq!(
            view.lines[display_index(MainRow::EffectsVolume)],
            format!("Sound effects    ◀ {}% ▶", settings.effects_volume)
        );
        assert_eq!(
            view.lines[display_index(MainRow::AnnouncerVolume)],
            format!("Announcer volume    ◀ {}% ▶", settings.announcer_volume)
        );
        assert_eq!(
            view.lines[display_index(MainRow::TimeOfDay)],
            format!(
                "Time of day    ◀ {} ▶",
                crate::extras::time_label(&settings.time_of_day)
            )
        );
        assert_eq!(
            view.lines[display_index(MainRow::Weather)],
            format!(
                "Weather    ◀ {} ▶",
                crate::extras::weather_label(&settings.weather)
            )
        );
        assert_eq!(
            view.lines[display_index(MainRow::BotsCount)],
            format!(
                "Other riders    ◀ {} ▶",
                crate::extras::bots_label(settings.bots_count)
            )
        );
        assert_eq!(
            view.lines[display_index(MainRow::BotRiders)],
            "Bot riders    ◀ Classic ▶"
        );
        assert_eq!(
            view.lines[display_index(MainRow::HeartRate)],
            "Heart rate    Pair strap"
        );
        assert_eq!(
            view.lines[display_index(MainRow::ThresholdHr)],
            "Threshold HR    ◀ Auto ▶"
        );

        let mut paired = sample.clone();
        paired.heart_line = "Connected".to_owned();
        let view = menu.view(&paired);
        assert_eq!(
            view.lines[display_index(MainRow::HeartRate)],
            "Heart rate    Connected"
        );
    }

    #[test]
    fn direct_hardware_pages_close_and_settings_pages_return() {
        let mut menu = MenuState::default();
        menu.open_pairing();
        assert!(matches!(menu.handle(Command::Back, &snap()), Action::None));
        assert!(!menu.open);

        menu.open_heart();
        menu.handle(Command::Back, &snap());
        assert!(!menu.open);

        menu.open_main();
        menu.index = MainRow::Trainer.index();
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::Scan
        ));
        menu.handle(Command::Back, &snap());
        assert!(menu.open);
        assert_eq!(menu.page(), Page::Main);
        assert_eq!(menu.index, MainRow::Trainer.index());

        menu.index = MainRow::HeartRate.index();
        assert!(matches!(
            menu.handle(Command::Accept, &snap()),
            Action::OpenHeart
        ));
        menu.handle(Command::Back, &snap());
        assert!(menu.open);
        assert_eq!(menu.page(), Page::Main);
        assert_eq!(menu.index, MainRow::HeartRate.index());
    }

    #[test]
    fn bot_riders_row_toggles_with_accept_and_arrows() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::BotRiders.index();
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[display_index(MainRow::BotRiders)],
            "Bot riders    ◀ Classic ▶"
        );
        assert!(view.detail.contains("Penguin, Goblin"));

        if let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) {
            assert_eq!(settings.bot_riders, "all");
        } else {
            panic!("accept should apply all riders");
        }

        let mut snap_all = snap();
        snap_all.settings.bot_riders = "all".to_owned();
        if let Action::Apply(settings) = menu.handle(Command::Right, &snap_all) {
            assert_eq!(settings.bot_riders, "classic");
        } else {
            panic!("right should toggle bot riders");
        }
    }

    #[test]
    fn announcer_row_cycles_with_accept_and_arrows() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::Announcer.index();
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[display_index(MainRow::Announcer)],
            "Announcer    ◀ Male ▶"
        );
        assert!(view.detail.contains("Puck"));
        assert!(view.detail.contains("Zephyr"));
        assert!(view.detail.contains("Reduced"));

        if let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) {
            assert_eq!(settings.announcer, "male_reduced");
        } else {
            panic!("accept should step announcer to male reduced");
        }

        let mut snap_male = snap();
        snap_male.settings.announcer = "male".to_owned();
        if let Action::Apply(settings) = menu.handle(Command::Right, &snap_male) {
            assert_eq!(settings.announcer, "male_reduced");
        } else {
            panic!("right should step announcer to male reduced");
        }

        let mut snap_female = snap();
        snap_female.settings.announcer = "female_reduced".to_owned();
        menu.index = MainRow::Announcer.index();
        if let Action::Apply(settings) = menu.handle(Command::Left, &snap_female) {
            assert_eq!(settings.announcer, "female");
        } else {
            panic!("left should step announcer back to female");
        }
    }

    #[test]
    fn announcer_volume_steps_and_defaults_loud() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.index = MainRow::AnnouncerVolume.index();
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[display_index(MainRow::AnnouncerVolume)],
            "Announcer volume    ◀ 95% ▶"
        );
        if let Action::Apply(settings) = menu.handle(Command::Left, &snap()) {
            assert_eq!(settings.announcer_volume, 90);
        } else {
            panic!("left should lower announcer volume");
        }
    }

    #[test]
    fn cast_row_uses_the_four_space_gap() {
        let mut menu = MenuState::default();
        menu.open_main();
        let view = menu.view(&snap());
        let line = &view.lines[display_index(MainRow::CastTv)];
        assert_eq!(line, "Cast to TV    Off");
        assert!(!line.contains(':'));

        let mut connecting = snap();
        connecting.cast.phase = CastPhase::Connecting {
            device_name: "Kitchen TV".to_owned(),
        };
        let view = menu.view(&connecting);
        assert_eq!(
            view.lines[display_index(MainRow::CastTv)],
            "Cast to TV    Connecting to Kitchen TV…"
        );

        let mut casting = snap();
        casting.cast.phase = CastPhase::Casting {
            device_name: "Living Room TV".to_owned(),
            width: 1920,
            height: 1080,
        };
        let view = menu.view(&casting);
        assert_eq!(
            view.lines[display_index(MainRow::CastTv)],
            "Cast to TV    Living Room TV (1080p)"
        );

        let mut failed = snap();
        failed.cast.phase = CastPhase::Error("no route".to_owned());
        let view = menu.view(&failed);
        assert_eq!(
            view.lines[display_index(MainRow::CastTv)],
            "Cast to TV    Error"
        );

        menu.index = MainRow::CastTv.index();
        menu.handle(Command::Accept, &snap());
        let view = menu.view(&snap());
        assert_eq!(
            view.lines[0],
            format!("Cast quality    {}", CastQuality::default().label())
        );
        assert!(view.lines[0].starts_with("Cast quality    "));
        assert!(!view.lines[0].contains("Cast quality:"));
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

        let mut failed = discovered.clone();
        failed.cast.phase = CastPhase::Error("TV stopped playback".to_owned());
        let view = menu.view(&failed);
        assert!(view.warn);
        assert_eq!(view.detail, "TV stopped playback");

        let mut casting = discovered.clone();
        casting.cast.phase = CastPhase::Casting {
            device_name: "Living Room TV".to_owned(),
            width: 1920,
            height: 1080,
        };
        menu.page = Page::Cast;
        menu.index = 1;
        assert!(menu.view(&casting).detail.contains("Real-time mirroring"));
        casting.cast.stream_url = Some("http://localhost/cast/stream.m3u8".into());
        assert!(menu.view(&casting).detail.contains("local screen"));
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
    fn running_dashboard_url_exposes_menu_qr() {
        let mut menu = MenuState::default();
        menu.open_main();
        let mut sample = snap();
        sample.dashboard = DashboardRun::Running;
        sample.dashboard_urls = vec!["http://192.168.1.20:7878/".to_owned()];
        let view = menu.view(&sample);
        let grid = view.dashboard_qr.expect("dashboard QR");
        assert!(grid.modules_per_side > 21);
        assert!(crate::qr::symbol_has_finder_corners(&grid));
    }

    #[test]
    fn dashboard_menu_qr_only_when_running_with_url() {
        let mut menu = MenuState::default();
        menu.open_main();
        let url = "http://192.168.1.20:7878/".to_owned();

        let mut off = snap();
        off.dashboard_urls = vec![url.clone()];
        off.dashboard = DashboardRun::Off;
        assert!(menu.view(&off).dashboard_qr.is_none());

        let mut starting = snap();
        starting.dashboard = DashboardRun::Starting;
        starting.dashboard_urls = vec![url.clone()];
        assert!(menu.view(&starting).dashboard_qr.is_none());

        let mut failed = snap();
        failed.dashboard = DashboardRun::Failed;
        failed.dashboard_urls = vec![url.clone()];
        assert!(menu.view(&failed).dashboard_qr.is_none());

        let mut running_empty = snap();
        running_empty.dashboard = DashboardRun::Running;
        assert!(menu.view(&running_empty).dashboard_qr.is_none());

        let mut running = snap();
        running.dashboard = DashboardRun::Running;
        running.dashboard_urls = vec![url];
        assert!(menu.view(&running).dashboard_qr.is_some());
    }

    #[test]
    fn view_distance_steps_by_128_and_clamps() {
        let mut menu = MenuState::default();
        menu.open_main();
        menu.hover(display_index(MainRow::ViewDistance));

        let mut sample = snap();
        sample.settings.view_distance_m = 1024;
        assert_eq!(
            menu.view(&sample).lines[display_index(MainRow::ViewDistance)],
            "View distance    ◀ 1024 m ▶"
        );

        let right = menu.handle(Command::Right, &sample);
        let settings = match right {
            Action::Apply(settings) => settings,
            other => panic!("expected apply, got {other:?}"),
        };
        assert_eq!(settings.view_distance_m, 1152);

        sample.settings.view_distance_m = MIN_VIEW_DISTANCE_M;
        let left = menu.handle(Command::Left, &sample);
        let settings = match left {
            Action::Apply(settings) => settings,
            other => panic!("expected apply, got {other:?}"),
        };
        assert_eq!(settings.view_distance_m, MIN_VIEW_DISTANCE_M);

        sample.settings.view_distance_m = MAX_VIEW_DISTANCE_M;
        let right = menu.handle(Command::Right, &sample);
        assert!(
            matches!(right, Action::Apply(settings) if settings.view_distance_m == MAX_VIEW_DISTANCE_M)
        );
    }
}
