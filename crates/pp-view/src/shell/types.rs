use pp_session::{CoachSnapshot, CourseChoice, TrendDirection};

use crate::menu::Action;

/// Where the player is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Screen {
    /// Launch menu over the waiting rider.
    Title,
    /// The ride, no menu.
    Riding,
    /// Resume, Trainer, Settings, End ride.
    Pause,
    /// Settings, opened from the title or the pause menu.
    Settings,
    /// Confirm ending the ride.
    ConfirmEnd,
    /// Confirm quitting the game from the title.
    ConfirmQuit,
    /// Totals after the ride ends.
    Summary,
    /// Pick a course. The list comes from the session.
    Course,
    /// Lifetime totals and badges.
    Progress,
    /// Lifetime ride metrics from saved rides and records.
    Metrics,
    /// Recent ride trends and chart.
    Trends,
    /// Pick a workout, or a free ride.
    Workout,
    /// Rider names and gaps while in a group ride.
    NetRiders,
    /// Rider, kit, and bike on the title. The rider stays parked.
    RiderBike,
    /// Confirm restarting the current ride from the pause menu.
    ConfirmRestart,
}

/// Coarse world-build stage for the loading banner.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CourseLoadStage {
    Route,
    Terrain,
    Meshes,
    Scenery,
    Uploading,
}

/// Loading banner text while a course builds in the background.
#[must_use]
pub fn course_loading_banner(
    course: &str,
    stage: CourseLoadStage,
    percent: u8,
    starting: bool,
) -> String {
    let mut text = match stage {
        CourseLoadStage::Route => format!("Loading {course} — generating route…"),
        CourseLoadStage::Terrain => format!("Loading {course} — shaping terrain…"),
        CourseLoadStage::Meshes => format!("Loading {course} — building meshes…"),
        CourseLoadStage::Scenery => format!("Loading {course} — placing scenery…"),
        CourseLoadStage::Uploading => format!("Loading {course} ({percent}%)…"),
    };
    if starting {
        text.push_str(" Starting when ready.");
    }
    text
}

/// What the game should do.
///
/// `Menu` carries the whole settings value. That is larger than the other
/// variants, and the clippy limit is the reason for the allow.
#[allow(clippy::large_enum_variant)]
#[derive(Clone, Debug, PartialEq)]
pub enum ShellEffect {
    /// Nothing structural.
    None,
    /// Leave the title and ride.
    BeginRide,
    /// Close the pause menu and keep riding.
    Resume,
    /// Quit the process.
    Quit,
    /// The player confirmed the end of the ride. Show the summary next.
    EndRide,
    /// Summary: ride the same course again.
    RideAgain,
    /// Summary or cancel: back to the title at the start line.
    BackToTitle,
    /// A settings action. The menu state already moved.
    Menu(Action),
    /// Select this course row.
    PickCourse(usize),
    /// Flip the loaded course between forward and reverse.
    ToggleCourseDirection,
    /// Choose a workout. `None` is a free ride.
    SelectWorkout(Option<String>),
    /// Pair the Ramp test with Tuning Loop for an FTP test.
    StartFtpTest,
    /// Start or leave a structured training plan.
    SelectPlan(Option<String>),
    /// Nudge workout targets by this many percent.
    WorkoutBias(i8),
    /// Skip the current workout step.
    SkipWorkout,
    /// Upload the saved ride.
    UploadStrava,
    /// Store this ramp-test FTP.
    AcceptFtp(u16),
    /// Make a new generated route for this row.
    Reroll(usize),
    /// Open the generator-card stepper for this catalog row.
    OpenGeneratorEditor(usize),
    /// Build or refresh the route preview for these generator settings while the
    /// editor stays open. Godot applies the result through
    /// [`crate::shell::Shell::finish_generator_preview`].
    RefreshGenerator(CourseChoice),
    /// Install the draft and load this catalog row.
    CommitGenerator {
        /// Catalog row for the generator card.
        index: usize,
        /// Terrain, theme, distance, and seed to build.
        choice: CourseChoice,
    },
    /// Open the rides folder. The summary row asked.
    OpenRides,
    /// Open ride together from the title screen.
    OpenTogether,
    /// Open the in-ride rider list from the pause menu.
    OpenNetRiders,
    /// Open the Steam invite UI from the pause menu.
    NetInvite,
    /// Leave the multiplayer group from the pause menu.
    LeaveNetGroup,
    /// Start the same course again from the pause menu. Distance and time reset.
    RestartRide,
    /// Next (`true`) or previous (`false`) rider on the rider and bike screen.
    StepRider(bool),
    /// Next (`true`) or previous (`false`) kit on the rider and bike screen.
    StepKit(bool),
    /// Next (`true`) or previous (`false`) bike on the rider and bike screen.
    StepBike(bool),
}

/// One row on the workout picker.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum WorkoutEntry {
    /// No structured workout.
    FreeRide,
    /// Ramp test on Tuning Loop. The summary treats the ramp estimate as FTP.
    FtpTest,
    /// Start or clear a multi-week plan. `None` leaves the active plan.
    Plan(Option<String>),
    /// A single workout from the library.
    Workout(String),
}

/// One line on the title, pause, summary, or course list.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ShellRow {
    /// Label.
    pub label: String,
    /// Right-hand detail. Empty for a plain button.
    pub detail: String,
    /// Section or course header when true; a normal line when false.
    pub header: bool,
    /// Accordion parent. `None` is a plain row. `Some(false)` is collapsed.
    /// `Some(true)` is expanded.
    pub disclosure: Option<bool>,
    /// Child of an open accordion. Paint indents the label.
    pub indent: bool,
}

/// Maximum rows on the metrics screen before a trailing “More” line.
pub const METRICS_ROW_CAP: usize = 48;

/// One bar on the trends chart (oldest left → newest right).
#[derive(Clone, Debug, PartialEq)]
pub struct TrendBar {
    /// Short date label or `#n` when the log date is missing.
    pub date_short: String,
    /// Average power for the ride, watts.
    pub power_w: f32,
    /// Bar height, `0.0..=1.0` against [`TrendsChartData::max_power_w`].
    pub power_frac: f32,
    /// Coggan zone index, `1..=7`.
    pub zone_index: u8,
    /// Aerobic efficiency, watts per bpm.
    pub ef: Option<f32>,
    /// Sparkline height when EF is known, `0.0..=1.0`.
    pub ef_frac: Option<f32>,
}

/// Chart view-model for [`Screen::Trends`].
#[derive(Clone, Debug, PartialEq)]
pub struct TrendsChartData {
    /// One-line trend headline.
    pub headline: String,
    /// Overall direction from recent rides.
    pub direction: TrendDirection,
    /// FTP reference line height, `0.05..=0.95` of chart height.
    pub ftp_frac: Option<f32>,
    /// Functional threshold power, watts.
    pub ftp_w: u16,
    /// Scale for bar heights, watts.
    pub max_power_w: f32,
    /// Up to the last ten rides, oldest first.
    pub bars: Vec<TrendBar>,
}

impl Default for TrendsChartData {
    fn default() -> Self {
        Self {
            headline: String::new(),
            direction: TrendDirection::NeedMoreRides,
            ftp_frac: None,
            ftp_w: 0,
            max_power_w: 100.0,
            bars: Vec::new(),
        }
    }
}

/// Inputs for [`metrics_rows`]: lifetime totals, remembered routes, and segment records.
#[derive(Clone, Debug, PartialEq)]
pub struct MetricsSnapshot {
    /// Finished ride count.
    pub rides: u32,
    /// Total distance ridden, metres.
    pub distance_m: f64,
    /// Total ascent, metres.
    pub ascent_m: f64,
    /// Total moving time, seconds.
    pub time_s: f64,
    /// Fish collected.
    pub fish: u64,
    /// Golden fish collected.
    pub golden_fish: u64,
    /// Best fish combo streak.
    pub best_combo: u32,
    /// Consecutive days with at least one ride.
    pub streak_days: u32,
    /// Rides that stored a clean segment best.
    pub segment_records: u32,
    /// Profile course ids the player has remembered.
    pub routes: Vec<String>,
    /// Per-course segment and ghost records.
    pub records: Vec<MetricsRecord>,
    /// Coaching physiology from the saved profile, when loaded.
    pub coach: Option<CoachSnapshot>,
}

impl Default for MetricsSnapshot {
    fn default() -> Self {
        Self {
            rides: 0,
            distance_m: 0.0,
            ascent_m: 0.0,
            time_s: 0.0,
            fish: 0,
            golden_fish: 0,
            best_combo: 0,
            streak_days: 0,
            segment_records: 0,
            routes: Vec::new(),
            records: Vec::new(),
            coach: None,
        }
    }
}

/// Stored bests for one course on the metrics screen.
#[derive(Clone, Debug, PartialEq)]
pub struct MetricsRecord {
    /// Record store key (`penguin_pass`, `desert-10-1`, `penguin_pass:rev`, …).
    pub key: String,
    /// Course length in metres for the detail line.
    pub length_m: f64,
    /// Segment efforts, unordered; [`metrics_rows`] sorts them.
    pub efforts: Vec<MetricsEffort>,
    /// Ghost standing-start time when present.
    pub standing_start_s: Option<f64>,
    /// Date label for the standing-start line.
    pub standing_start_date: String,
}

/// One segment best under a course.
#[derive(Clone, Debug, PartialEq)]
pub struct MetricsEffort {
    /// Segment id (`lap`, `sprint`, `climb-273`, …).
    pub segment_id: String,
    /// Effort time in seconds.
    pub time_s: f64,
    /// Optional date suffix after the clock.
    pub date: String,
}

/// What to draw, not including the settings overlay.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ShellView {
    /// Which screen.
    pub screen: Screen,
    /// Title or empty when the settings menu draws itself.
    pub title: String,
    /// Rows.
    pub rows: Vec<ShellRow>,
    /// Focused row.
    pub selected: usize,
    /// One line under the rows.
    pub detail: String,
}

/// Multiplayer rows on the pause menu and the rider list.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ShellNet {
    /// The session is in a room with other humans.
    pub in_group: bool,
    /// Steam invites are available on this build.
    pub steam_invites: bool,
}

/// Right-hand preview column while the Random closed loop editor is open.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GeneratorPane {
    /// Draft route title, for example `Rolling 10 km`.
    pub heading: String,
    /// Blurb for the draft terrain and distance.
    pub description: String,
    /// Theme, distance, and preview status when the map is stale or building.
    pub pending_meta: Option<String>,
}

/// Course row the picker can show.
#[derive(Clone, Debug, PartialEq)]
pub struct CourseCard {
    /// Name.
    pub name: String,
    /// Length in metres.
    pub length_m: f64,
    /// Ascent in metres.
    pub ascent_m: f32,
    /// Steepest uphill grade, percent.
    pub max_grade_pct: f32,
    /// Thumbnail samples, `(distance_m, elevation_m)`.
    pub profile: Vec<(f32, f32)>,
    /// Left and right can reroll this row in the course picker.
    pub rerollable: bool,
    /// Open road with no lap length; the list line shows [`course_card_facts`].
    pub endless: bool,
    /// Generator-card row; accept opens the terrain/theme steppers.
    pub generator: bool,
}

/// Subtitle under a course name on the picker list and title card line.
#[must_use]
pub fn course_card_facts(card: &CourseCard) -> String {
    if card.endless {
        format!(
            "Endless · {:.0} m up · {:.0}%",
            card.ascent_m, card.max_grade_pct
        )
    } else {
        format!(
            "{:.1} km · {:.0} m up · {:.0}%",
            card.length_m / 1000.0,
            card.ascent_m,
            card.max_grade_pct
        )
    }
}

/// Course picker card width on the 1280×800 frame (`pp-godot` `panel_width` for `Screen::Course`).
pub const COURSE_PICKER_PANEL_WIDTH_PX: f32 = 1100.0;

/// Inner content width inside menu card padding (24 px per side).
pub const COURSE_PICKER_CARD_PADDING_PX: f32 = 48.0;

/// Gap between the course list and the preview pane.
pub const COURSE_PICKER_SPLIT_GAP_PX: f32 = 16.0;

/// Left list column when the preview pane still meets its minimum width.
pub const COURSE_PICKER_LIST_WIDTH_PX: f32 = 640.0;

/// Minimum width reserved for the preview column.
pub const COURSE_PICKER_PREVIEW_MIN_PX: f32 = 360.0;

/// Horizontal inset inside the preview well (stylebox padding on both sides).
pub const COURSE_PICKER_PREVIEW_WELL_PAD_PX: f32 = 32.0;

/// Conservative width for one 32 px menu label character (semi-bold).
pub const COURSE_PICKER_MENU_CHAR_WIDTH_PX: f32 = 18.0;

/// Disclosure mark, separation, and row padding consumed beside the label.
pub const COURSE_PICKER_ROW_CHROME_PX: f32 = 80.0;

/// Facts column kept visible; may ellipsize before the course name does.
pub const COURSE_PICKER_FACTS_RESERVE_PX: f32 = 140.0;

/// Inner width inside the course picker card at 1280×800.
#[must_use]
pub fn course_picker_inner_width_at_design() -> f32 {
    (COURSE_PICKER_PANEL_WIDTH_PX - COURSE_PICKER_CARD_PADDING_PX).max(160.0)
}

/// Split the course picker content area between the list and preview columns.
#[must_use]
pub fn course_picker_columns(inner_width_px: f32) -> (f32, f32) {
    let available = (inner_width_px - COURSE_PICKER_SPLIT_GAP_PX).max(280.0);
    if available >= COURSE_PICKER_LIST_WIDTH_PX + COURSE_PICKER_PREVIEW_MIN_PX {
        let left = COURSE_PICKER_LIST_WIDTH_PX.min(available - COURSE_PICKER_PREVIEW_MIN_PX);
        return (left, available - left);
    }
    let left = (available * 0.52)
        .floor()
        .clamp(160.0, COURSE_PICKER_LIST_WIDTH_PX);
    (left, (available - left).max(120.0))
}

/// Wrap width for the preview-pane course blurb at a given preview column width.
#[must_use]
pub fn course_picker_blurb_wrap_width(preview_column_width_px: f32) -> f32 {
    (preview_column_width_px - COURSE_PICKER_PREVIEW_WELL_PAD_PX).max(80.0)
}

/// Whether the list column leaves room for a full 32 px course name at 1280×800.
#[must_use]
pub fn course_picker_name_fits(list_column_width_px: f32, name: &str) -> bool {
    let label_budget =
        list_column_width_px - COURSE_PICKER_ROW_CHROME_PX - COURSE_PICKER_FACTS_RESERVE_PX;
    if label_budget <= 0.0 {
        return false;
    }
    let need = name.chars().count() as f32 * COURSE_PICKER_MENU_CHAR_WIDTH_PX;
    need <= label_budget
}
