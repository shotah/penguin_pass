use pp_session::{CastSnapshot, DashboardRun, Settings};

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
    /// CSC wheel circumference for trainer speed and distance.
    WheelCircumference,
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
    /// Pack power trim relative to your FTP.
    BotPower,
    /// Fish and powerups.
    Arcade,
    /// Best-lap ghost.
    Ghost,
    /// Full screen toggle.
    Fullscreen,
    /// Terrain view distance around the rider.
    ViewDistance,
    /// Corner course plan on the ride HUD.
    Minimap,
    /// Temporal anti-aliasing on Forward+.
    Taa,
    /// 3D MSAA sample count.
    Msaa,
    /// 3D resolution scale / FSR preset.
    Scale3d,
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
    /// Spoken ride cues (coach announcer).
    Announcer,
    /// Coach announcer volume.
    AnnouncerVolume,
    /// Name other riders see in a group ride.
    DisplayName,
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
        MainRow::WheelCircumference,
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
        MainRow::BotPower,
        MainRow::Arcade,
        MainRow::Ghost,
        MainRow::Fullscreen,
        MainRow::ViewDistance,
        MainRow::Minimap,
        MainRow::Taa,
        MainRow::Msaa,
        MainRow::Scale3d,
        MainRow::MusicVolume,
        MainRow::AmbientVolume,
        MainRow::EffectsVolume,
        MainRow::RiderBreathing,
        MainRow::MusicFolder,
        MainRow::Announcer,
        MainRow::AnnouncerVolume,
        MainRow::DisplayName,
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

/// Section title, then the rows under it.
pub(crate) const SECTIONS: &[(&str, &[MainRow])] = &[
    (
        "Hardware",
        &[
            MainRow::Trainer,
            MainRow::ControlTrainer,
            MainRow::TrainerDifficulty,
            MainRow::WheelCircumference,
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
        "Ride",
        &[
            MainRow::TimeOfDay,
            MainRow::Weather,
            MainRow::BotsCount,
            MainRow::BotRiders,
            MainRow::BotPower,
            MainRow::Arcade,
            MainRow::Ghost,
        ],
    ),
    (
        "Display",
        &[
            MainRow::Fullscreen,
            MainRow::ViewDistance,
            MainRow::Minimap,
            MainRow::Taa,
            MainRow::Msaa,
            MainRow::Scale3d,
        ],
    ),
    (
        "Audio",
        &[
            MainRow::MusicVolume,
            MainRow::AmbientVolume,
            MainRow::EffectsVolume,
            MainRow::RiderBreathing,
            MainRow::MusicFolder,
        ],
    ),
    ("Announcer", &[MainRow::Announcer, MainRow::AnnouncerVolume]),
    (
        "Connections",
        &[
            MainRow::DisplayName,
            MainRow::Dashboard,
            MainRow::CastTv,
            MainRow::CastDelay,
            MainRow::Strava,
            MainRow::StravaAutoUpload,
            MainRow::OpenRidesFolder,
        ],
    ),
];

/// Fully expanded main-page line count: every section header plus every row.
/// Godot sizes the row pool from this maximum.
#[must_use]
pub fn main_display_count() -> usize {
    SECTIONS.iter().map(|(_, rows)| 1 + rows.len()).sum()
}

/// Display line for a focusable row on the fully expanded list.
/// The line is never a section header. Accordion lookup uses `MenuState`.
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

/// Section that contains `row`.
#[must_use]
pub(crate) fn section_index(row: MainRow) -> usize {
    SECTIONS
        .iter()
        .position(|(_, rows)| rows.contains(&row))
        .expect("main row in a section")
}

/// Accordion line count when at most `expanded` is open.
#[must_use]
pub(crate) fn accordion_display_count(expanded: Option<usize>) -> usize {
    SECTIONS.len()
        + expanded
            .and_then(|section| SECTIONS.get(section).map(|(_, rows)| rows.len()))
            .unwrap_or(0)
}

/// Display line of a section header in the current accordion layout.
#[must_use]
pub(crate) fn accordion_header_display(section: usize, expanded: Option<usize>) -> usize {
    let mut display = 0;
    for (index, (_, rows)) in SECTIONS.iter().enumerate() {
        if index == section {
            return display;
        }
        display += 1;
        if expanded == Some(index) {
            display += rows.len();
        }
    }
    0
}

/// Display line for a row when its section is expanded.
#[must_use]
pub(crate) fn accordion_row_display(row: MainRow, expanded: Option<usize>) -> Option<usize> {
    let section = section_index(row);
    if expanded != Some(section) {
        return None;
    }
    let mut display = 0;
    for (index, (_, rows)) in SECTIONS.iter().enumerate() {
        display += 1;
        if index == section {
            for candidate in *rows {
                if candidate == &row {
                    return Some(display);
                }
                display += 1;
            }
            return None;
        }
        if expanded == Some(index) {
            display += rows.len();
        }
    }
    None
}

/// Focus target on one accordion display line.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum AccordionFocus {
    /// Section header.
    Header(usize),
    /// Settings row under an open section.
    Row(MainRow),
}

/// Map a display line to header or row focus.
#[must_use]
pub(crate) fn accordion_focus_at_display(
    display_index: usize,
    expanded: Option<usize>,
) -> Option<AccordionFocus> {
    if let Some(section) = accordion_header_section(display_index, expanded) {
        return Some(AccordionFocus::Header(section));
    }
    accordion_row_at_display(display_index, expanded).map(AccordionFocus::Row)
}

/// Focusable row at an accordion display line. `None` when that line is a header or past the end.
#[must_use]
pub(crate) fn accordion_row_at_display(
    display_index: usize,
    expanded: Option<usize>,
) -> Option<MainRow> {
    let mut display = 0;
    for (section, (_, rows)) in SECTIONS.iter().enumerate() {
        if display == display_index {
            return None;
        }
        display += 1;
        if expanded == Some(section) {
            for row in *rows {
                if display == display_index {
                    return Some(*row);
                }
                display += 1;
            }
        }
    }
    None
}

/// Section whose header sits at this accordion display line.
#[must_use]
pub(crate) fn accordion_header_section(
    display_index: usize,
    expanded: Option<usize>,
) -> Option<usize> {
    let mut display = 0;
    for (section, (_, rows)) in SECTIONS.iter().enumerate() {
        if display == display_index {
            return Some(section);
        }
        display += 1;
        if expanded == Some(section) {
            display += rows.len();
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
    /// Drop the strap link and scan again without forgetting.
    RetryHeart,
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
    /// Clear a Cast error, rescan, and reconnect the last TV when known.
    ResetCast,
}

/// Which page is showing.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    /// The settings list.
    Main,
    /// Discovered trainers.
    Pairing,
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
    /// False under `--no-bluetooth` so the menu does not claim a strap scan.
    pub heart_radio_expected: bool,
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
    /// Parallel to [`Self::lines`]. `true` is a section header on Settings.
    /// Non-main pages are empty or all `false`.
    pub headers: Vec<bool>,
    /// Parallel to [`Self::lines`]. Accordion header state: `Some(false)` collapsed,
    /// `Some(true)` expanded. `None` on a normal row or a non-main page.
    pub disclosure: Vec<Option<bool>>,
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
