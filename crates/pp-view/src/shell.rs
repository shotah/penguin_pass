//! Title, pause, summary, and course screens.
//!
//! Settings and pairing stay in [`crate::menu`]. This module decides which
//! screen is up and what a press does. Godot only draws [`ShellView`].

use pp_session::{
    CoachSnapshot, CourseChoice, CriticalPower, GeneratorField, HeartProfile, HeartZoneMethod,
    PeakPowerCurve, PlanProgress, RideLogEntry, RideSummary, TerrainPreset, TrendDirection,
    builtin_plans, find_plan, generator_theme_label, heart_zone_bounds, power_zone,
};

use crate::format::{format_clock, format_distance_km, format_elapsed, format_summary_laps};
use crate::menu::{Action, Command, MenuState, Snapshot};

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
    /// Refresh the generator-card preview while editing.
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

const GENERATOR_FIELDS: [GeneratorField; 4] = [
    GeneratorField::Terrain,
    GeneratorField::Theme,
    GeneratorField::DistanceKm,
    GeneratorField::Seed,
];

/// One generator stepper line for the course picker.
#[must_use]
pub fn generator_field_row(field: GeneratorField, draft: &CourseChoice) -> ShellRow {
    row(
        generator_field_label(field),
        &generator_field_detail(field, draft),
    )
}

fn generator_field_label(field: GeneratorField) -> &'static str {
    match field {
        GeneratorField::Terrain => "Terrain",
        GeneratorField::Theme => "Theme",
        GeneratorField::DistanceKm => "Distance",
        GeneratorField::Seed => "Seed",
    }
}

fn generator_field_detail(field: GeneratorField, draft: &CourseChoice) -> String {
    let CourseChoice::Generated {
        terrain,
        distance_km,
        seed,
        theme,
        ..
    } = draft
    else {
        return String::new();
    };
    match field {
        GeneratorField::Terrain => format!("◀ {} ▶", terrain_preset_label(*terrain)),
        GeneratorField::Theme => format!("◀ {} ▶", generator_theme_label(theme)),
        GeneratorField::DistanceKm => format!("◀ {distance_km} km ▶"),
        GeneratorField::Seed => format!("◀ {seed} ▶"),
    }
}

fn terrain_preset_label(terrain: TerrainPreset) -> &'static str {
    match terrain {
        TerrainPreset::Flat => "Flat",
        TerrainPreset::Rolling => "Rolling",
        TerrainPreset::Mountain => "Mountain",
        TerrainPreset::Desert => "Desert",
    }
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

fn course_picker_row_count(courses: &[CourseCard], generator_editing: bool) -> usize {
    if generator_editing {
        GENERATOR_FIELDS.len() + 1
    } else {
        courses.len() + 1
    }
}

/// The screen stack.
#[derive(Clone, Debug)]
pub struct Shell {
    screen: Screen,
    title_index: usize,
    pause_index: usize,
    summary_index: usize,
    course_index: usize,
    /// The loaded course is ridden backward. The direction row shows it.
    course_reversed: bool,
    /// Generator-card steppers replace the catalog list.
    course_generator_editing: bool,
    generator_draft: Option<CourseChoice>,
    generator_catalog_index: usize,
    confirm_index: usize,
    progress_index: usize,
    progress_rows: Vec<ShellRow>,
    progress_blurbs: Vec<String>,
    metrics_index: usize,
    metrics_rows: Vec<ShellRow>,
    trends_index: usize,
    trends_rows: Vec<ShellRow>,
    workout_name: String,
    workout_entries: Vec<WorkoutEntry>,
    workout_rows: Vec<ShellRow>,
    /// Cursor on [`Screen::Workout`]. Independent of [`Self::course_index`].
    workout_index: usize,
    /// Pause shows intensity and skip rows while a workout is running.
    workout_active: bool,
    /// Cursor on [`Screen::NetRiders`]. Independent of [`Self::pause_index`].
    net_riders_index: usize,
    /// Cursor on [`Screen::RiderBike`].
    rider_bike_index: usize,
    rider_name: String,
    kit_name: String,
    bike_name: String,
    summary_extra: Vec<ShellRow>,
    summary_ftp: Option<u16>,
    summary_upload: bool,
    /// Settings was opened from the title, so Back returns there.
    settings_from_title: bool,
    net_riders: Vec<ShellRow>,
    net: ShellNet,
    summary_results: Vec<String>,
    menu: MenuState,
}

impl Default for Shell {
    fn default() -> Self {
        Self {
            screen: Screen::Title,
            title_index: 0,
            pause_index: 0,
            summary_index: 0,
            course_index: 0,
            course_reversed: false,
            course_generator_editing: false,
            generator_draft: None,
            generator_catalog_index: 0,
            confirm_index: 0,
            progress_index: 0,
            progress_rows: Vec::new(),
            progress_blurbs: Vec::new(),
            metrics_index: 0,
            metrics_rows: Vec::new(),
            trends_index: 0,
            trends_rows: Vec::new(),
            workout_name: "Free ride".to_owned(),
            workout_entries: Vec::new(),
            workout_rows: Vec::new(),
            workout_index: 0,
            workout_active: false,
            net_riders_index: 0,
            rider_bike_index: 0,
            rider_name: "Nils".to_owned(),
            kit_name: "Default".to_owned(),
            bike_name: "All-Rounder Road".to_owned(),
            summary_extra: Vec::new(),
            summary_ftp: None,
            summary_upload: false,
            settings_from_title: false,
            net_riders: Vec::new(),
            net: ShellNet::default(),
            summary_results: Vec::new(),
            menu: MenuState::default(),
        }
    }
}

impl Shell {
    /// Start on the title, or already riding when the script asked to skip it.
    pub fn new(skip_title: bool) -> Self {
        let mut shell = Self::default();
        if skip_title {
            shell.screen = Screen::Riding;
        }
        shell
    }

    /// Current screen.
    pub fn screen(&self) -> Screen {
        self.screen
    }

    /// The ride HUD is visible only while riding with no menu over it.
    pub fn shows_hud(&self) -> bool {
        self.screen == Screen::Riding
    }

    /// Show the ride HUD after a shared start, without going through the title row.
    pub fn enter_ride_screen(&mut self) {
        self.screen = Screen::Riding;
    }

    /// Stay on the title while a course load finishes (start when ready).
    pub fn stay_on_title(&mut self) {
        self.screen = Screen::Title;
    }

    /// Move the highlight when the pointer is over a row.
    pub fn hover(&mut self, index: usize) {
        match self.screen {
            Screen::Title => self.title_index = index.min(TitleRow::ALL.len() - 1),
            Screen::Pause => {
                let last = pause_row_count(&self.net, self.workout_active).saturating_sub(1);
                self.pause_index = index.min(last);
            }
            Screen::NetRiders => {
                let last = self.net_riders.len().saturating_sub(1);
                self.net_riders_index = index.min(last);
            }
            Screen::Workout => {
                let last = self.workout_rows.len().saturating_sub(1);
                self.workout_index = index.min(last);
            }
            Screen::RiderBike => self.rider_bike_index = index.min(2),
            Screen::Progress => self.progress_index = index,
            Screen::Metrics => {
                if self.metrics_rows.get(index).is_some_and(|row| !row.header) {
                    self.metrics_index = index;
                }
            }
            Screen::Trends => {
                if self.trends_rows.get(index).is_some_and(|row| !row.header) {
                    self.trends_index = index;
                }
            }
            Screen::Summary => self.summary_index = index.min(2 + self.summary_extra.len()),
            Screen::ConfirmEnd | Screen::ConfirmQuit | Screen::ConfirmRestart => {
                self.confirm_index = index.min(1);
            }
            Screen::Course => self.course_index = index,
            _ => {}
        }
    }

    /// The rider is waiting, so power keys must not move the bike.
    pub fn holds_rider(&self) -> bool {
        matches!(
            self.screen,
            Screen::Title
                | Screen::Summary
                | Screen::Course
                | Screen::ConfirmQuit
                | Screen::RiderBike
        ) || (matches!(
            self.screen,
            Screen::Progress | Screen::Metrics | Screen::Trends | Screen::Workout
        ) && self.settings_from_title)
    }

    /// Whether the course picker should say Reverse.
    pub fn show_course_reversed(&mut self, reversed: bool) {
        self.course_reversed = reversed;
    }

    /// Pending ride direction while the course picker is open.
    #[must_use]
    pub fn course_reversed(&self) -> bool {
        self.course_reversed
    }

    /// Focus row and direction when opening the course list.
    pub fn open_course_picker(&mut self, index: usize, reversed: bool) {
        self.course_index = index;
        self.course_reversed = reversed;
        self.course_generator_editing = false;
        self.generator_draft = None;
        self.generator_catalog_index = 0;
    }

    /// Start editing the generator card with the catalog choice.
    pub fn open_generator_editor(&mut self, catalog_index: usize, choice: CourseChoice) {
        self.course_generator_editing = true;
        self.generator_catalog_index = catalog_index;
        self.generator_draft = Some(choice);
        self.course_index = 0;
    }

    pub(crate) fn close_generator_editor(&mut self) {
        self.course_generator_editing = false;
        self.generator_draft = None;
        self.generator_catalog_index = 0;
    }

    /// Name shown on the title's Workout row, and the picker list.
    pub fn set_workouts(
        &mut self,
        selected: &str,
        rows: Vec<ShellRow>,
        entries: Vec<WorkoutEntry>,
    ) {
        self.workout_name = selected.to_owned();
        self.workout_rows = rows;
        self.workout_entries = entries;
    }

    /// Pause shows intensity and skip while a structured workout is running.
    pub fn set_workout_active(&mut self, active: bool) {
        self.workout_active = active;
    }

    /// Names on the title row and the rider and bike screen.
    pub fn set_rider_bike(&mut self, rider: &str, kit: &str, bike: &str) {
        self.rider_name = rider.to_owned();
        self.kit_name = kit.to_owned();
        self.bike_name = bike.to_owned();
    }

    /// Extra summary rows: an upload, then an FTP offer.
    pub fn set_summary_extra(&mut self, upload: bool, ftp_w: Option<u16>) {
        self.summary_upload = upload;
        self.summary_ftp = ftp_w;
        self.summary_extra.clear();
        if upload {
            self.summary_extra.push(row("Upload to Strava", ""));
        }
        if let Some(watts) = ftp_w {
            self.summary_extra
                .push(row(&format!("Use {watts} W as FTP"), ""));
        }
    }

    pub fn set_progress(&mut self, rows: Vec<ShellRow>, blurbs: Vec<String>) {
        self.progress_rows = rows;
        self.progress_blurbs = blurbs;
    }

    /// Replace metrics list rows. Focus stays put when that row is still selectable.
    pub fn set_metrics(&mut self, rows: Vec<ShellRow>) {
        self.metrics_rows = rows;
        if !self
            .metrics_rows
            .get(self.metrics_index)
            .is_some_and(|row| !row.header)
        {
            self.metrics_index = first_selectable(&self.metrics_rows);
        }
    }

    /// Replace trends list rows. Focus stays put when that row is still selectable.
    pub fn set_trends(&mut self, rows: Vec<ShellRow>) {
        self.trends_rows = rows;
        if !self
            .trends_rows
            .get(self.trends_index)
            .is_some_and(|row| !row.header)
        {
            self.trends_index = first_selectable(&self.trends_rows);
        }
    }

    /// Rows for [`Screen::NetRiders`], built from [`crate::together::pause_roster_rows`].
    pub fn set_net_riders(&mut self, rows: Vec<ShellRow>) {
        self.net_riders = rows;
    }

    /// Pause rows and the rider list while in a group ride.
    pub fn set_net(&mut self, net: ShellNet) {
        self.net = net;
    }

    /// Race result lines on the summary screen.
    pub fn set_summary_results(&mut self, lines: Vec<String>) {
        self.summary_results = lines;
    }

    /// Settings menu, when that page is up.
    pub fn menu_mut(&mut self) -> &mut MenuState {
        &mut self.menu
    }

    /// Settings closed. Back to the title or the pause menu.
    pub fn leave_settings(&mut self) {
        self.menu.close();
        self.screen = if self.settings_from_title {
            Screen::Title
        } else {
            Screen::Pause
        };
    }

    /// Open settings the way the smoke test does, from a ride.
    pub fn open_settings(&mut self) {
        self.settings_from_title = self.screen == Screen::Title;
        self.screen = Screen::Settings;
        self.menu.open_main();
    }

    /// Quit from the title or settings, or confirm the end of a ride.
    pub fn open_quit_confirm(&mut self) {
        if !matches!(
            self.screen,
            Screen::Title | Screen::Riding | Screen::Pause | Screen::Settings
        ) {
            return;
        }
        self.confirm_index = 0;
        self.screen = if matches!(self.screen, Screen::Riding | Screen::Pause) {
            Screen::ConfirmEnd
        } else {
            Screen::ConfirmQuit
        };
    }

    /// Close every menu and ride.
    pub fn close_menus(&mut self) {
        self.menu.close();
        if matches!(
            self.screen,
            Screen::Progress
                | Screen::Metrics
                | Screen::Trends
                | Screen::Workout
                | Screen::RiderBike
        ) {
            self.screen = if self.settings_from_title {
                Screen::Title
            } else {
                Screen::Pause
            };
            return;
        }
        if self.screen != Screen::Title && self.screen != Screen::Summary {
            self.screen = Screen::Riding;
        }
    }

    /// Handle one press. `fresh` wraps; a key repeat does not.
    pub fn handle(
        &mut self,
        command: Command,
        fresh: bool,
        snap: &Snapshot,
        courses: &[CourseCard],
    ) -> ShellEffect {
        if command == Command::Back && matches!(self.screen, Screen::Title) {
            return ShellEffect::None;
        }
        match self.screen {
            Screen::Title => self.title_command(command, fresh, courses.len()),
            Screen::Riding => {
                if matches!(command, Command::Back) {
                    self.screen = Screen::Pause;
                    self.pause_index = 0;
                }
                ShellEffect::None
            }
            Screen::Pause => self.pause_command(command, fresh, snap),
            Screen::NetRiders => self.net_riders_command(command, fresh),
            Screen::Settings => self.settings_command(command, snap),
            Screen::ConfirmEnd => self.confirm(command, true),
            Screen::ConfirmQuit => self.confirm(command, false),
            Screen::Summary => self.summary_command(command, fresh),
            Screen::Course => self.course_command(command, fresh, courses),
            Screen::Progress => self.progress_command(command, fresh),
            Screen::Metrics => self.metrics_command(command, fresh),
            Screen::Trends => self.trends_command(command, fresh),
            Screen::Workout => self.workout_command(command, fresh),
            Screen::RiderBike => self.rider_bike_command(command, fresh),
            Screen::ConfirmRestart => self.confirm_restart(command),
        }
    }

    /// Rows for the active screen. Settings returns an empty view; the menu draws that.
    pub fn view(
        &self,
        course_name: &str,
        trainer: &str,
        course_detail: &str,
        courses: &[CourseCard],
        summary_line: &str,
        heart: &str,
    ) -> ShellView {
        let net = &self.net;
        match self.screen {
            Screen::Title => list_view(
                Screen::Title,
                "",
                &self.title_rows(course_name, trainer, heart),
                self.title_index,
                course_detail,
            ),
            Screen::Pause => list_view(
                Screen::Pause,
                "Paused",
                &pause_rows(trainer, heart, net, self.workout_active),
                self.pause_index,
                pause_detail(net),
            ),
            Screen::NetRiders => {
                let count = self.net_riders.len().max(1);
                let index = self.net_riders_index.min(count - 1);
                list_view(
                    Screen::NetRiders,
                    "Riders",
                    &self.net_riders,
                    index,
                    "The ride keeps going. Other riders do not pause.",
                )
            }
            Screen::RiderBike => {
                let rows = [
                    row("Rider", &format!("◀ {} ▶", self.rider_name)),
                    row("Kit", &format!("◀ {} ▶", self.kit_name)),
                    row("Bike", &format!("◀ {} ▶", self.bike_name)),
                ];
                let detail = match self.rider_bike_index {
                    0 => "Left and right change the rider. Your live rider updates on the road.",
                    1 => "Colours on your rider. The polka-dot kit unlocks with the climb badge.",
                    _ => {
                        "Cosmetic bike frame: All-Rounder, Aero, Gravel, Classic Steel, or TT. Speed and power stay the same."
                    }
                };
                list_view(
                    Screen::RiderBike,
                    "Rider & bike",
                    &rows,
                    self.rider_bike_index,
                    detail,
                )
            }
            Screen::ConfirmRestart => list_view(
                Screen::ConfirmRestart,
                "Restart this ride?",
                &[row("Keep riding", ""), row("Restart ride", "")],
                self.confirm_index,
                "Distance and time go back to zero.",
            ),
            Screen::ConfirmEnd => list_view(
                Screen::ConfirmEnd,
                "End this ride?",
                &[row("Keep riding", ""), row("End ride", "")],
                self.confirm_index,
                "You will see the summary, then the title screen.",
            ),
            Screen::ConfirmQuit => list_view(
                Screen::ConfirmQuit,
                "Quit Penguin Pass?",
                &[row("Keep playing", ""), row("Quit", "")],
                self.confirm_index,
                "The game closes.",
            ),
            Screen::Summary => {
                let mut rows = vec![
                    row("Ride again", ""),
                    row("Back to title", ""),
                    row("Open rides folder", ""),
                ];
                rows.extend(self.summary_extra.clone());
                let mut detail = summary_line.to_owned();
                if !self.summary_results.is_empty() {
                    if !detail.is_empty() {
                        detail.push('\n');
                    }
                    detail.push_str(&self.summary_results.join("\n"));
                }
                list_view(
                    Screen::Summary,
                    "Ride complete",
                    &rows,
                    self.summary_index,
                    &detail,
                )
            }
            Screen::Course => {
                if self.course_generator_editing {
                    let draft = self.generator_draft.as_ref().expect("generator draft");
                    let mut rows: Vec<ShellRow> = GENERATOR_FIELDS
                        .iter()
                        .map(|field| generator_field_row(*field, draft))
                        .collect();
                    let start_at = rows.len();
                    rows.push(row("Start route", ""));
                    let detail = if self.course_index >= start_at {
                        "Accept builds this closed loop and returns to the title.".to_owned()
                    } else {
                        "Left and right adjust the row. Back returns to the course list.".to_owned()
                    };
                    list_view(
                        Screen::Course,
                        "New route",
                        &rows,
                        self.course_index.min(rows.len().saturating_sub(1)),
                        &detail,
                    )
                } else {
                    let mut rows: Vec<ShellRow> = courses
                        .iter()
                        .map(|card| row(&card.name, &course_card_facts(card)))
                        .collect();
                    let direction_at = rows.len();
                    rows.push(row(
                        "Direction",
                        if self.course_reversed {
                            "Reverse"
                        } else {
                            "Forward"
                        },
                    ));
                    let detail = if courses.is_empty() {
                        "Building course…".to_owned()
                    } else if self.course_index >= direction_at {
                        "Left, right, or accept flips direction for your next pick.".to_owned()
                    } else if courses
                        .get(self.course_index)
                        .is_some_and(|card| card.generator)
                    {
                        "Accept opens terrain, theme, distance, and seed. Open road and built-in loops start directly.".to_owned()
                    } else if courses
                        .get(self.course_index)
                        .is_some_and(|card| card.endless)
                    {
                        "Left or right makes a new route. Open road rides forward only. Accept starts it.".to_owned()
                    } else if courses
                        .get(self.course_index)
                        .is_some_and(|card| card.rerollable)
                    {
                        "Left or right makes a new route. Accept starts it.".to_owned()
                    } else {
                        "Accept starts the course.".to_owned()
                    };
                    list_view(Screen::Course, "Course", &rows, self.course_index, &detail)
                }
            }
            Screen::Progress => {
                let count = self.progress_rows.len().max(1);
                let index = self.progress_index.min(count - 1);
                let blurb = self.progress_blurbs.get(index).cloned().unwrap_or_default();
                list_view(
                    Screen::Progress,
                    "Progress",
                    &self.progress_rows,
                    index,
                    &blurb,
                )
            }
            Screen::Metrics => {
                let count = self.metrics_rows.len().max(1);
                let index = self.metrics_index.min(count - 1);
                list_view(
                    Screen::Metrics,
                    "Metrics",
                    &self.metrics_rows,
                    index,
                    "Back returns to the title.",
                )
            }
            Screen::Trends => {
                let count = self.trends_rows.len().max(1);
                let index = self.trends_index.min(count - 1);
                list_view(
                    Screen::Trends,
                    "Trends",
                    &self.trends_rows,
                    index,
                    "Back returns to the title.",
                )
            }
            Screen::Workout => list_view(
                Screen::Workout,
                "Workout",
                &self.workout_rows,
                self.workout_index,
                "Free ride, a plan, or a workout. Accept selects it for your next ride.",
            ),
            Screen::Riding | Screen::Settings => ShellView {
                screen: self.screen,
                title: String::new(),
                rows: Vec::new(),
                selected: 0,
                detail: String::new(),
            },
        }
    }

    fn title_command(&mut self, command: Command, fresh: bool, _courses: usize) -> ShellEffect {
        let count = TitleRow::ALL.len();
        match command {
            Command::Up => move_focus(&mut self.title_index, count, false, fresh),
            Command::Down => move_focus(&mut self.title_index, count, true, fresh),
            Command::Accept => {
                let Some(row) = TitleRow::ALL.get(self.title_index).copied() else {
                    return ShellEffect::None;
                };
                match row {
                    TitleRow::StartRide => {
                        self.screen = Screen::Riding;
                        return ShellEffect::BeginRide;
                    }
                    TitleRow::RideTogether => return ShellEffect::OpenTogether,
                    TitleRow::Course => {
                        self.screen = Screen::Course;
                    }
                    TitleRow::Trainer => {
                        self.settings_from_title = true;
                        self.screen = Screen::Settings;
                        self.menu.open_pairing();
                        return ShellEffect::Menu(Action::Scan);
                    }
                    TitleRow::HeartRate => {
                        self.settings_from_title = true;
                        self.screen = Screen::Settings;
                        self.menu.open_heart();
                        return ShellEffect::Menu(Action::OpenHeart);
                    }
                    TitleRow::Settings => {
                        self.settings_from_title = true;
                        self.screen = Screen::Settings;
                        self.menu.open_main();
                    }
                    TitleRow::Workout => {
                        self.settings_from_title = true;
                        self.workout_index = 0;
                        self.screen = Screen::Workout;
                    }
                    TitleRow::RiderBike => {
                        self.settings_from_title = true;
                        self.rider_bike_index = 0;
                        self.screen = Screen::RiderBike;
                    }
                    TitleRow::Quit => {
                        self.screen = Screen::ConfirmQuit;
                        self.confirm_index = 0;
                    }
                    TitleRow::Progress => {
                        self.settings_from_title = true;
                        self.progress_index = 0;
                        self.screen = Screen::Progress;
                    }
                    TitleRow::Metrics => {
                        self.settings_from_title = true;
                        self.metrics_index = first_selectable(&self.metrics_rows);
                        self.screen = Screen::Metrics;
                    }
                    TitleRow::Trends => {
                        self.settings_from_title = true;
                        self.trends_index = first_selectable(&self.trends_rows);
                        self.screen = Screen::Trends;
                    }
                }
            }
            Command::Back | Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn pause_command(&mut self, command: Command, fresh: bool, _snap: &Snapshot) -> ShellEffect {
        let kinds = pause_row_kinds(&self.net, self.workout_active);
        let count = kinds.len();
        match command {
            Command::Up => move_focus(&mut self.pause_index, count, false, fresh),
            Command::Down => move_focus(&mut self.pause_index, count, true, fresh),
            Command::Back => {
                self.screen = Screen::Riding;
                return ShellEffect::Resume;
            }
            Command::Accept => {
                let index = self.pause_index.min(count.saturating_sub(1));
                self.pause_index = index;
                let Some(kind) = kinds.get(index).copied() else {
                    return ShellEffect::None;
                };
                return match kind {
                    PauseRow::Resume => {
                        self.screen = Screen::Riding;
                        ShellEffect::Resume
                    }
                    PauseRow::Trainer => {
                        self.settings_from_title = false;
                        self.screen = Screen::Settings;
                        self.menu.open_pairing();
                        ShellEffect::Menu(Action::Scan)
                    }
                    PauseRow::Heart => {
                        self.settings_from_title = false;
                        self.screen = Screen::Settings;
                        self.menu.open_heart();
                        ShellEffect::Menu(Action::OpenHeart)
                    }
                    PauseRow::Settings => {
                        self.settings_from_title = false;
                        self.screen = Screen::Settings;
                        self.menu.open_main();
                        ShellEffect::None
                    }
                    PauseRow::Riders => {
                        self.screen = Screen::NetRiders;
                        self.net_riders_index = 0;
                        ShellEffect::OpenNetRiders
                    }
                    PauseRow::Invite => ShellEffect::NetInvite,
                    PauseRow::LeaveGroup => ShellEffect::LeaveNetGroup,
                    PauseRow::RestartRide => {
                        self.screen = Screen::ConfirmRestart;
                        self.confirm_index = 0;
                        ShellEffect::None
                    }
                    PauseRow::EndRide => {
                        self.screen = Screen::ConfirmEnd;
                        self.confirm_index = 0;
                        ShellEffect::None
                    }
                    PauseRow::Progress => {
                        self.settings_from_title = false;
                        self.progress_index = 0;
                        self.screen = Screen::Progress;
                        ShellEffect::None
                    }
                    PauseRow::IntensityDown => ShellEffect::WorkoutBias(-5),
                    PauseRow::IntensityUp => ShellEffect::WorkoutBias(5),
                    PauseRow::SkipWorkout => ShellEffect::SkipWorkout,
                };
            }
            Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn net_riders_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let count = self.net_riders.len();
        match command {
            Command::Up => move_focus(&mut self.net_riders_index, count.max(1), false, fresh),
            Command::Down => move_focus(&mut self.net_riders_index, count.max(1), true, fresh),
            Command::Back => {
                self.screen = Screen::Pause;
            }
            Command::Accept | Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn rider_bike_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        match command {
            Command::Up => move_focus(&mut self.rider_bike_index, 3, false, fresh),
            Command::Down => move_focus(&mut self.rider_bike_index, 3, true, fresh),
            Command::Left | Command::Right => {
                let right = command == Command::Right;
                return match self.rider_bike_index {
                    0 => ShellEffect::StepRider(right),
                    1 => ShellEffect::StepKit(right),
                    2 => ShellEffect::StepBike(right),
                    _ => ShellEffect::None,
                };
            }
            Command::Accept => {
                return match self.rider_bike_index {
                    0 => ShellEffect::StepRider(true),
                    1 => ShellEffect::StepKit(true),
                    2 => ShellEffect::StepBike(true),
                    _ => ShellEffect::None,
                };
            }
            Command::Back => {
                self.screen = Screen::Title;
            }
        }
        ShellEffect::None
    }

    fn confirm_restart(&mut self, command: Command) -> ShellEffect {
        match command {
            Command::Left | Command::Right | Command::Up | Command::Down => {
                self.confirm_index = if self.confirm_index == 0 { 1 } else { 0 };
            }
            Command::Back => {
                self.screen = Screen::Pause;
                self.confirm_index = 0;
            }
            Command::Accept => {
                let yes = self.confirm_index == 1;
                self.confirm_index = 0;
                if yes {
                    self.screen = Screen::Riding;
                    return ShellEffect::RestartRide;
                }
                self.screen = Screen::Pause;
            }
        }
        ShellEffect::None
    }

    fn settings_command(&mut self, command: Command, snap: &Snapshot) -> ShellEffect {
        let action = self.menu.handle(command, snap);
        if matches!(action, Action::Quit) {
            self.screen = Screen::Summary;
            self.summary_index = 0;
            self.menu.close();
            return ShellEffect::EndRide;
        }
        if self.menu.page() == crate::menu::Page::Main && !self.menu.open {
            self.screen = if self.settings_from_title {
                Screen::Title
            } else {
                Screen::Pause
            };
        }
        ShellEffect::Menu(action)
    }

    fn confirm(&mut self, command: Command, end_ride: bool) -> ShellEffect {
        match command {
            Command::Left | Command::Right | Command::Up | Command::Down => {
                self.confirm_index = if self.confirm_index == 0 { 1 } else { 0 };
            }
            Command::Back => {
                self.screen = if end_ride {
                    Screen::Pause
                } else {
                    Screen::Title
                };
                self.confirm_index = 0;
            }
            Command::Accept => {
                let yes = self.confirm_index == 1;
                self.confirm_index = 0;
                if !yes {
                    self.screen = if end_ride {
                        Screen::Pause
                    } else {
                        Screen::Title
                    };
                    return ShellEffect::None;
                }
                if end_ride {
                    self.screen = Screen::Summary;
                    self.summary_index = 0;
                    return ShellEffect::EndRide;
                }
                return ShellEffect::Quit;
            }
        }
        ShellEffect::None
    }

    fn progress_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let count = self.progress_rows.len().max(1);
        match command {
            Command::Up => move_focus(&mut self.progress_index, count, false, fresh),
            Command::Down => move_focus(&mut self.progress_index, count, true, fresh),
            Command::Back | Command::Accept => {
                self.screen = if self.settings_from_title {
                    Screen::Title
                } else {
                    Screen::Pause
                };
            }
            Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn metrics_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        match command {
            Command::Up => {
                self.metrics_index =
                    next_selectable(&self.metrics_rows, self.metrics_index, false, fresh);
            }
            Command::Down => {
                self.metrics_index =
                    next_selectable(&self.metrics_rows, self.metrics_index, true, fresh);
            }
            Command::Back | Command::Accept => {
                self.screen = if self.settings_from_title {
                    Screen::Title
                } else {
                    Screen::Pause
                };
            }
            Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn trends_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        match command {
            Command::Up => {
                self.trends_index =
                    next_selectable(&self.trends_rows, self.trends_index, false, fresh);
            }
            Command::Down => {
                self.trends_index =
                    next_selectable(&self.trends_rows, self.trends_index, true, fresh);
            }
            Command::Back | Command::Accept => {
                self.screen = if self.settings_from_title {
                    Screen::Title
                } else {
                    Screen::Pause
                };
            }
            Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn workout_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let count = self.workout_entries.len().max(1);
        match command {
            Command::Up => move_focus(&mut self.workout_index, count, false, fresh),
            Command::Down => move_focus(&mut self.workout_index, count, true, fresh),
            Command::Back => {
                self.screen = if self.settings_from_title {
                    Screen::Title
                } else {
                    Screen::Pause
                };
            }
            Command::Accept => {
                let index = self.workout_index.min(count - 1);
                let entry = self
                    .workout_entries
                    .get(index)
                    .cloned()
                    .unwrap_or(WorkoutEntry::FreeRide);
                self.screen = Screen::Title;
                self.title_index = 0;
                return match entry {
                    WorkoutEntry::FreeRide => ShellEffect::SelectWorkout(None),
                    WorkoutEntry::Plan(id) => ShellEffect::SelectPlan(id),
                    WorkoutEntry::Workout(id) => ShellEffect::SelectWorkout(Some(id)),
                };
            }
            Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn summary_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let count = 3 + self.summary_extra.len();
        match command {
            Command::Up => move_focus(&mut self.summary_index, count, false, fresh),
            Command::Down => move_focus(&mut self.summary_index, count, true, fresh),
            Command::Left | Command::Right => {}
            Command::Back => {
                self.screen = Screen::Title;
                self.title_index = 0;
                return ShellEffect::BackToTitle;
            }
            Command::Accept => match self.summary_index {
                0 => {
                    self.screen = Screen::Riding;
                    return ShellEffect::RideAgain;
                }
                1 => {
                    self.screen = Screen::Title;
                    self.title_index = 0;
                    return ShellEffect::BackToTitle;
                }
                2 => return ShellEffect::OpenRides,
                _ => {
                    let extra = self.summary_index - 3;
                    if self.summary_upload && extra == 0 {
                        return ShellEffect::UploadStrava;
                    }
                    if let Some(watts) = self.summary_ftp {
                        return ShellEffect::AcceptFtp(watts);
                    }
                }
            },
        }
        ShellEffect::None
    }

    fn course_command(
        &mut self,
        command: Command,
        fresh: bool,
        courses: &[CourseCard],
    ) -> ShellEffect {
        if self.course_generator_editing {
            return self.generator_command(command, fresh);
        }
        // `courses` is the catalog. Direction is always the last row.
        let count = courses.len();
        let total = course_picker_row_count(courses, false);
        if self.course_index >= total {
            self.course_index = total.saturating_sub(1);
        }
        match command {
            Command::Up => move_focus(&mut self.course_index, total, false, fresh),
            Command::Down => move_focus(&mut self.course_index, total, true, fresh),
            Command::Back => {
                self.screen = Screen::Title;
            }
            Command::Accept => {
                let index = self.course_index.min(total.saturating_sub(1));
                if index == count {
                    self.course_reversed = !self.course_reversed;
                    return ShellEffect::None;
                }
                if courses.get(index).is_some_and(|card| card.generator) {
                    return ShellEffect::OpenGeneratorEditor(index);
                }
                self.screen = Screen::Title;
                return ShellEffect::PickCourse(index);
            }
            Command::Left | Command::Right => {
                let index = self.course_index.min(total.saturating_sub(1));
                if index == count {
                    if fresh {
                        self.course_reversed = !self.course_reversed;
                    }
                    return ShellEffect::None;
                }
                if courses.get(index).is_some_and(|card| card.rerollable) {
                    return ShellEffect::Reroll(index);
                }
            }
        }
        ShellEffect::None
    }

    fn generator_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let total = course_picker_row_count(&[], true);
        let start_at = GENERATOR_FIELDS.len();
        if self.course_index >= total {
            self.course_index = total.saturating_sub(1);
        }
        match command {
            Command::Up => move_focus(&mut self.course_index, total, false, fresh),
            Command::Down => move_focus(&mut self.course_index, total, true, fresh),
            Command::Back => {
                self.close_generator_editor();
            }
            Command::Accept => {
                if self.course_index >= start_at {
                    let index = self.generator_catalog_index;
                    let choice = self.generator_draft.clone().expect("generator draft");
                    self.screen = Screen::Title;
                    self.close_generator_editor();
                    return ShellEffect::CommitGenerator { index, choice };
                }
            }
            Command::Left | Command::Right => {
                if self.course_index < start_at && fresh {
                    let field = GENERATOR_FIELDS[self.course_index];
                    let increase = command == Command::Right;
                    if let Some(draft) = self.generator_draft.as_mut() {
                        draft.step_generator_field(field, increase);
                        return ShellEffect::RefreshGenerator(draft.clone());
                    }
                }
            }
        }
        ShellEffect::None
    }

    fn title_rows(&self, course: &str, trainer: &str, heart: &str) -> Vec<ShellRow> {
        TitleRow::ALL
            .iter()
            .map(|&kind| match kind {
                TitleRow::StartRide => row("Start ride", ""),
                TitleRow::Course => row("Course", course),
                TitleRow::Workout => row("Workout", &self.workout_name),
                TitleRow::RiderBike => row(
                    "Rider & bike",
                    &format!("{} · {}", self.rider_name, self.kit_name),
                ),
                TitleRow::RideTogether => row("Ride together", ""),
                TitleRow::Trainer => row("Trainer", trainer),
                TitleRow::HeartRate => row("Heart rate", heart),
                TitleRow::Progress => row("Progress", ""),
                TitleRow::Metrics => row("Metrics", ""),
                TitleRow::Trends => row("Trends", ""),
                TitleRow::Settings => row("Settings", ""),
                TitleRow::Quit => row("Quit", ""),
            })
            .collect()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum TitleRow {
    StartRide,
    Course,
    Workout,
    RiderBike,
    RideTogether,
    Trainer,
    HeartRate,
    Progress,
    Metrics,
    Trends,
    Settings,
    Quit,
}

impl TitleRow {
    const ALL: &[TitleRow] = &[
        TitleRow::StartRide,
        TitleRow::Course,
        TitleRow::Workout,
        TitleRow::RiderBike,
        TitleRow::RideTogether,
        TitleRow::Trainer,
        TitleRow::HeartRate,
        TitleRow::Progress,
        TitleRow::Metrics,
        TitleRow::Trends,
        TitleRow::Settings,
        TitleRow::Quit,
    ];
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum PauseRow {
    Resume,
    Trainer,
    Heart,
    Settings,
    Riders,
    Invite,
    LeaveGroup,
    EndRide,
    Progress,
    IntensityDown,
    IntensityUp,
    SkipWorkout,
    RestartRide,
}

fn pause_row_kinds(net: &ShellNet, workout_active: bool) -> Vec<PauseRow> {
    let mut kinds = vec![PauseRow::Resume];
    if workout_active {
        kinds.extend([
            PauseRow::IntensityDown,
            PauseRow::IntensityUp,
            PauseRow::SkipWorkout,
        ]);
    }
    if net.in_group {
        kinds.push(PauseRow::Riders);
        if net.steam_invites {
            kinds.push(PauseRow::Invite);
        }
        kinds.push(PauseRow::LeaveGroup);
    }
    kinds.extend([
        PauseRow::Trainer,
        PauseRow::Heart,
        PauseRow::Settings,
        PauseRow::Progress,
    ]);
    if !net.in_group {
        kinds.push(PauseRow::RestartRide);
    }
    kinds.push(PauseRow::EndRide);
    kinds
}

fn pause_row_count(net: &ShellNet, workout_active: bool) -> usize {
    pause_row_kinds(net, workout_active).len()
}

fn pause_rows(trainer: &str, heart: &str, net: &ShellNet, workout_active: bool) -> Vec<ShellRow> {
    pause_row_kinds(net, workout_active)
        .into_iter()
        .map(|kind| match kind {
            PauseRow::Resume => row("Resume", ""),
            PauseRow::Trainer => row("Trainer", trainer),
            PauseRow::Heart => row("Heart rate", heart),
            PauseRow::Settings => row("Settings", ""),
            PauseRow::Riders => row("Riders", ""),
            PauseRow::Invite => row("Invite", ""),
            PauseRow::LeaveGroup => row("Leave group", ""),
            PauseRow::EndRide => row("End ride", ""),
            PauseRow::Progress => row("Progress", ""),
            PauseRow::IntensityDown => row("Intensity −5%", ""),
            PauseRow::IntensityUp => row("Intensity +5%", ""),
            PauseRow::SkipWorkout => row("Skip interval", ""),
            PauseRow::RestartRide => row("Restart ride", ""),
        })
        .collect()
}

fn pause_detail(net: &ShellNet) -> &'static str {
    if net.in_group {
        "The ride keeps going. Other riders do not pause."
    } else {
        "The ride keeps going underneath."
    }
}

/// Build workout picker rows: free ride, plans, optional leave, then library workouts.
#[must_use]
pub fn plan_workout_rows(
    active_plan_id: Option<&str>,
    completed: &[usize],
    selected_workout_id: Option<&str>,
    workouts: &[(String, String, String)],
) -> (Vec<ShellRow>, Vec<WorkoutEntry>, Option<String>) {
    let mut rows = vec![ShellRow {
        label: "Free ride".to_owned(),
        detail: String::new(),
        header: false,
    }];
    let mut entries = vec![WorkoutEntry::FreeRide];
    let mut title_name = None;

    for plan in builtin_plans() {
        let active = active_plan_id == Some(plan.id);
        let total = plan.sessions.len();
        let done = completed.len();
        let detail = if active {
            let progress = PlanProgress {
                plan_id: plan.id.to_owned(),
                completed: completed.to_vec(),
            };
            if progress.is_complete(plan) {
                format!("Active · Complete ({total}/{total})")
            } else if let Some((_, next)) = progress.next_session(plan) {
                format!(
                    "Active · Wk {} ({}/{}) · {}",
                    next.week,
                    done + 1,
                    total,
                    next.focus
                )
            } else {
                format!("Active · Complete ({total}/{total})")
            }
        } else {
            format!("4 wk · {total} rides")
        };
        rows.push(ShellRow {
            label: format!("Plan · {}", plan.name),
            detail,
            header: false,
        });
        entries.push(WorkoutEntry::Plan(Some(plan.id.to_owned())));
    }

    if active_plan_id.is_some() {
        rows.push(ShellRow {
            label: "Leave training plan".to_owned(),
            detail: "Keep progress, switch off plan".to_owned(),
            header: false,
        });
        entries.push(WorkoutEntry::Plan(None));
    }

    for (name, detail, id) in workouts {
        rows.push(ShellRow {
            label: name.clone(),
            detail: detail.clone(),
            header: false,
        });
        entries.push(WorkoutEntry::Workout(id.clone()));
    }

    if let Some(plan_id) = active_plan_id
        && let Some(plan) = find_plan(plan_id)
    {
        let progress = PlanProgress {
            plan_id: plan_id.to_owned(),
            completed: completed.to_vec(),
        };
        if let Some((_, next)) = progress.next_session(plan)
            && selected_workout_id == Some(next.workout_id)
        {
            let total = plan.sessions.len();
            title_name = Some(format!(
                "{} · Wk {} ({}/{})",
                plan.name,
                next.week,
                completed.len() + 1,
                total
            ));
        }
    }

    (rows, entries, title_name)
}

fn row(label: &str, detail: &str) -> ShellRow {
    ShellRow {
        label: label.to_owned(),
        detail: detail.to_owned(),
        header: false,
    }
}

fn header_row(label: &str, detail: &str) -> ShellRow {
    ShellRow {
        label: label.to_owned(),
        detail: detail.to_owned(),
        header: true,
    }
}

fn effort_detail(time_s: f64, date: &str) -> String {
    let mut detail = format_clock(time_s);
    if !date.is_empty() {
        detail.push_str(" · ");
        detail.push_str(date);
    }
    detail
}

fn format_streak_days(days: u32) -> String {
    if days == 1 {
        "1 day".to_owned()
    } else {
        format!("{days} days")
    }
}

fn capitalize_words(text: &str) -> String {
    text.split('_')
        .map(|word| {
            let mut chars = word.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => {
                    let mut out = first.to_uppercase().to_string();
                    out.push_str(chars.as_str());
                    out
                }
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/themes` directory that exists.
fn discover_themes_dir() -> Option<std::path::PathBuf> {
    let mut dir = std::env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("themes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            return None;
        }
    }
}

/// Display name for a biome stem. Prefer [`pp_theme::Theme::label`] when
/// `godot/themes/<stem>.json` is reachable; otherwise capitalise the stem.
fn biome_display_label(stem: &str) -> String {
    if pp_theme::is_theme_name(stem)
        && let Some(themes_dir) = discover_themes_dir()
    {
        let path = themes_dir.join(format!("{stem}.json"));
        if let Ok(text) = std::fs::read_to_string(&path)
            && let Ok(theme) = pp_theme::Theme::parse(&text)
        {
            return theme.label;
        }
    }
    capitalize_words(stem)
}

fn metrics_route_label(route_id: &str) -> String {
    match route_id {
        "flat" => "Flat".to_owned(),
        "rolling" => "Rolling".to_owned(),
        "mountain" => "Mountain".to_owned(),
        "endless" => "Endless Road".to_owned(),
        stem if pp_theme::is_theme_name(stem) => biome_display_label(stem),
        other => capitalize_words(other),
    }
}

fn metrics_record_label(key: &str) -> String {
    let (base, reversed) = if let Some(stripped) = key.strip_suffix(":rev") {
        (stripped, true)
    } else {
        (key, false)
    };
    let name = metrics_record_base_name(base);
    if reversed {
        format!("{name}, reverse")
    } else {
        name
    }
}

fn metrics_record_base_name(base: &str) -> String {
    match base {
        _ if base.starts_with("endless-") => "Endless Road".to_owned(),
        _ if let Some(id) = base.strip_prefix("route:") => capitalize_words(id),
        _ => {
            let parts: Vec<&str> = base.split('-').collect();
            if parts.len() >= 2 {
                let terrain = parts[0];
                if matches!(terrain, "flat" | "rolling" | "mountain")
                    || pp_theme::is_theme_name(terrain)
                {
                    let terrain_name = match terrain {
                        "flat" => "Flat".to_owned(),
                        "rolling" => "Rolling".to_owned(),
                        "mountain" => "Mountain".to_owned(),
                        stem if pp_theme::is_theme_name(stem) => biome_display_label(stem),
                        _ => terrain.to_owned(),
                    };
                    return format!("{terrain_name} {} km", parts[1]);
                }
            }
            capitalize_words(base)
        }
    }
}

fn metrics_segment_label(segment_id: &str) -> String {
    match segment_id {
        "lap" => "Lap".to_owned(),
        "sprint" => "Sprint".to_owned(),
        _ if let Some(rest) = segment_id.strip_prefix("climb-") => {
            format!("Climb at {rest} m")
        }
        other => other.to_owned(),
    }
}

fn effort_sort_key(segment_id: &str) -> (u8, i32, String) {
    match segment_id {
        "lap" => (0, 0, String::new()),
        "sprint" => (1, 0, String::new()),
        id if id.starts_with("climb-") => {
            let metres = id
                .strip_prefix("climb-")
                .and_then(|value| value.parse::<i32>().ok())
                .unwrap_or(0);
            (2, metres, String::new())
        }
        other => (3, 0, other.to_owned()),
    }
}

fn heart_zone_method_label(method: HeartZoneMethod) -> &'static str {
    match method {
        HeartZoneMethod::Lthr => "LTHR",
        HeartZoneMethod::Karvonen => "HRR",
        HeartZoneMethod::MaxHr => "Max HR",
    }
}

fn coach_peak_watts(watts: Option<u16>) -> String {
    watts
        .map(|watts| format!("{watts} W"))
        .unwrap_or_else(|| "—".to_owned())
}

fn append_coach_peak_rows(rows: &mut Vec<ShellRow>, peaks: &PeakPowerCurve) {
    let any = peaks.peak_5s_w.is_some()
        || peaks.peak_15s_w.is_some()
        || peaks.peak_1m_w.is_some()
        || peaks.peak_5m_w.is_some()
        || peaks.peak_20m_w.is_some()
        || peaks.peak_60m_w.is_some();
    if !any {
        rows.push(row("Peak power", "Ride to build curve"));
        return;
    }
    if peaks.peak_5s_w.is_some() || peaks.peak_15s_w.is_some() || peaks.peak_1m_w.is_some() {
        let left = peaks.peak_5s_w.or(peaks.peak_15s_w);
        let right = peaks.peak_1m_w;
        rows.push(row(
            "Peaks 5s / 1m",
            &format!("{} · {}", coach_peak_watts(left), coach_peak_watts(right)),
        ));
    }
    if peaks.peak_5m_w.is_some() || peaks.peak_20m_w.is_some() || peaks.peak_60m_w.is_some() {
        rows.push(row(
            "Peaks 5m / 20m",
            &format!(
                "{} · {}",
                coach_peak_watts(peaks.peak_5m_w),
                coach_peak_watts(peaks.peak_20m_w)
            ),
        ));
    }
}

fn coach_heart_zones_detail(profile: HeartProfile) -> String {
    match heart_zone_bounds(profile) {
        Some((method, [z1, z2, z3, z4])) => {
            format!("{} ({z1}/{z2}/{z3}/{z4})", heart_zone_method_label(method))
        }
        None => "Set Max HR or pair strap".to_owned(),
    }
}

fn coach_critical_power_detail(cp: CriticalPower) -> String {
    let est = if cp.estimated_from_curve {
        ""
    } else {
        " (est.)"
    };
    format!(
        "{} W · W′ {:.1} kJ{est}",
        cp.cp_w,
        cp.w_prime_j as f32 / 1000.0
    )
}

fn append_physiology_rows(rows: &mut Vec<ShellRow>, coach: &CoachSnapshot) {
    rows.push(header_row("Physiology", ""));
    rows.push(row("Profile", coach.phenotype.label()));
    rows.push(row(
        "Critical power",
        &coach_critical_power_detail(coach.cp),
    ));
    append_coach_peak_rows(rows, &coach.peaks);
    rows.push(row(
        "Heart zones",
        &coach_heart_zones_detail(coach.heart_profile),
    ));
}

fn cardiac_drift_note(pct: f32) -> &'static str {
    if pct <= 5.0 {
        "steady"
    } else if pct <= 8.0 {
        "moderate"
    } else {
        "high"
    }
}

/// Label/detail rows for the ride summary screen.
#[must_use]
pub fn summary_rows(summary: &RideSummary) -> Vec<ShellRow> {
    let speed = if summary.elapsed_s > 0.5 {
        format!("{:.1}", summary.distance_m / summary.elapsed_s * 3.6)
    } else {
        "—".to_owned()
    };
    let lap_times: Vec<(u32, f64)> = summary
        .laps
        .iter()
        .map(|lap| (lap.lap, lap.time_s))
        .collect();
    let mut rows = vec![
        row("Time", &format_clock(summary.elapsed_s)),
        row(
            "Distance",
            &format!("{:.2} km", summary.distance_m / 1000.0),
        ),
        row("Climbing", &format!("{:.0} m", summary.ascent_m)),
        row(
            "Average power",
            &format!("{:.0} W", summary.average_power_w),
        ),
        row("Best power", &format!("{:.0} W", summary.max_power_w)),
        row("Average speed", &format!("{speed} km/h")),
        row("Laps", &format_summary_laps(&lap_times)),
        row("Fish", &summary.fish.to_string()),
        row("Best combo", &summary.best_combo.to_string()),
    ];
    if let Some(result) = &summary.workout_result {
        rows.push(row(
            "Workout",
            &crate::extras::workout_result_line(result.in_range_fraction, result.average_power_w),
        ));
        if let Some(watts) = result.ramp_test_ftp_w.filter(|watts| watts.is_finite()) {
            rows.push(row("Estimated FTP", &format!("{:.0} W", watts.round())));
        }
    }
    for segment in &summary.segments {
        let mark = if segment.record { "record" } else { "" };
        rows.push(row(
            &segment.name,
            &format!("{}  {mark}", crate::arcade::segment_clock(segment.time_s)),
        ));
    }
    if let Some(pct) = summary.decoupling_pct.filter(|pct| pct.is_finite()) {
        let note = cardiac_drift_note(pct);
        rows.push(row("Cardiac drift", &format!("{pct:+.1}% ({note})")));
    }
    rows
}

fn cap_metrics_rows(mut rows: Vec<ShellRow>) -> Vec<ShellRow> {
    if rows.len() > METRICS_ROW_CAP {
        rows.truncate(METRICS_ROW_CAP - 1);
        rows.push(row("More", "Some saved lines are not shown."));
    }
    rows
}

fn short_date(date: &str) -> String {
    if date.len() >= 10
        && date.as_bytes().get(4) == Some(&b'-')
        && date.as_bytes().get(7) == Some(&b'-')
    {
        let month = &date[5..7];
        let day = &date[8..10];
        return format!("{month}/{day}");
    }
    if date.is_empty() {
        "—".to_owned()
    } else {
        date.to_owned()
    }
}

fn trend_date_short(date: &str, ordinal: usize) -> String {
    if date.len() >= 10
        && date.as_bytes().get(4) == Some(&b'-')
        && date.as_bytes().get(7) == Some(&b'-')
    {
        let month = &date[5..7];
        let day = &date[8..10];
        return format!("{month}/{day}");
    }
    format!("#{ordinal}")
}

fn short_course(course: &str) -> String {
    let trimmed = course.trim();
    if trimmed.len() <= 18 {
        trimmed.to_owned()
    } else {
        let mut out = trimmed[..18].to_owned();
        out.push('…');
        out
    }
}

fn format_moving_compact(moving_s: f64) -> String {
    let mins = (moving_s / 60.0).round() as i64;
    if mins >= 60 {
        let hours = mins / 60;
        let rem = mins % 60;
        format!("{hours}h{rem:02}m")
    } else {
        format!("{mins}m")
    }
}

fn normalize_ef_frac(value: f32, min: f32, max: f32) -> f32 {
    if !value.is_finite() {
        return 0.5;
    }
    if (max - min).abs() < f32::EPSILON {
        0.5
    } else {
        let t = ((value - min) / (max - min)).clamp(0.0, 1.0);
        0.25 + t * 0.6
    }
}

fn format_power_with_delta(power_w: f32, delta_w: Option<f32>) -> String {
    let base = format!("{} W", power_w.round() as i32);
    match delta_w.filter(|d| d.is_finite() && d.abs() >= 0.5) {
        Some(delta) => format!("{base} ({delta:+.0} W)"),
        None => base,
    }
}

fn format_tss_with_delta(tss: f32, delta_pct: Option<f32>) -> String {
    let base = format!("{} TSS", tss.round() as i32);
    match delta_pct.filter(|p| p.is_finite() && p.abs() >= 0.05) {
        Some(pct) => format!("{base} ({pct:+.0}%)"),
        None => base,
    }
}

fn format_ef_with_delta(ef: f32, delta_pct: Option<f32>) -> String {
    let base = format!("{ef:.2} W/bpm");
    match delta_pct.filter(|p| p.is_finite() && p.abs() >= 0.05) {
        Some(pct) => format!("{base} ({pct:+.1}%)"),
        None => base,
    }
}

fn format_hr_with_delta(hr_bpm: f32, delta_bpm: Option<f32>) -> String {
    let base = format!("{} bpm", hr_bpm.round() as i32);
    match delta_bpm.filter(|d| d.is_finite() && d.abs() >= 0.5) {
        Some(delta) => format!("{base} ({delta:+.0})"),
        None => base,
    }
}

fn recent_ride_detail(ride: &RideLogEntry) -> String {
    let watts = ride.average_power_w.round() as i32;
    let dist_km = ride.distance_m / 1000.0;
    if let Some(hr) = ride.average_heart_rate_bpm.filter(|v| v.is_finite()) {
        let hr = hr.round() as i32;
        format!("{watts}W · {hr}bpm · {dist_km:.1}km")
    } else if let Some(tss) = ride.tss.filter(|v| v.is_finite()) {
        let tss = tss.round() as i32;
        format!("{watts}W · {dist_km:.1}km · {tss} TSS")
    } else {
        format!(
            "{watts}W · {dist_km:.1}km · {}",
            format_moving_compact(ride.moving_s)
        )
    }
}

/// Build chart data for [`Screen::Trends`].
#[must_use]
pub fn trends_chart(coach: &CoachSnapshot, ftp_w: u16) -> TrendsChartData {
    let rides = &coach.recent_rides;
    if rides.is_empty() {
        return TrendsChartData {
            headline: coach.trends.headline.clone(),
            direction: coach.trends.direction,
            ftp_frac: None,
            ftp_w,
            max_power_w: (f32::from(ftp_w) * 1.15).max(100.0),
            bars: Vec::new(),
        };
    }
    let take = rides.len().min(10);
    let window = &rides[rides.len() - take..];
    let highest = window
        .iter()
        .map(|ride| ride.average_power_w)
        .fold(0.0f32, f32::max);
    let max_power_w = highest.max(f32::from(ftp_w) * 1.15).max(100.0);
    let ftp_frac = (f32::from(ftp_w) / max_power_w).clamp(0.05, 0.95);
    let ef_values: Vec<f32> = window
        .iter()
        .filter_map(|ride| ride.efficiency_factor.filter(|value| value.is_finite()))
        .collect();
    let ef_min = ef_values.iter().copied().reduce(f32::min).unwrap_or(0.0);
    let ef_max = ef_values.iter().copied().reduce(f32::max).unwrap_or(0.0);
    let bars = window
        .iter()
        .enumerate()
        .map(|(index, ride)| {
            let ef = ride.efficiency_factor.filter(|value| value.is_finite());
            TrendBar {
                date_short: trend_date_short(&ride.date, index + 1),
                power_w: ride.average_power_w,
                power_frac: (ride.average_power_w / max_power_w).clamp(0.0, 1.0),
                zone_index: power_zone(ride.average_power_w, ftp_w).index,
                ef,
                ef_frac: ef.map(|value| normalize_ef_frac(value, ef_min, ef_max)),
            }
        })
        .collect();
    TrendsChartData {
        headline: coach.trends.headline.clone(),
        direction: coach.trends.direction,
        ftp_frac: Some(ftp_frac),
        ftp_w,
        max_power_w,
        bars,
    }
}

/// Build scrollable trends lines for [`Screen::Trends`].
#[must_use]
pub fn trends_rows(coach: &CoachSnapshot) -> Vec<ShellRow> {
    let trends = &coach.trends;
    let mut rows = Vec::new();

    rows.push(header_row("Trend summary", ""));
    rows.push(row("Trend", trends.direction.label()));
    if trends.rides_count == 0 {
        rows.push(row("Status", "Finish 2 rides to unlock trends"));
    } else {
        if let Some(power) = trends.avg_power_w {
            rows.push(row(
                "Avg power",
                &format_power_with_delta(power, trends.power_delta_w),
            ));
        }
        if let Some(tss) = trends.avg_tss {
            rows.push(row(
                "Avg load",
                &format_tss_with_delta(tss, trends.tss_delta_pct),
            ));
        }
        if let Some(ef) = trends.avg_ef {
            rows.push(row(
                "Aerobic EF",
                &format_ef_with_delta(ef, trends.ef_delta_pct),
            ));
        }
        if let Some(hr) = trends.avg_hr_bpm {
            rows.push(row(
                "Avg heart rate",
                &format_hr_with_delta(hr, trends.hr_delta_bpm),
            ));
        }
        rows.push(row(
            "Recent volume",
            &format!(
                "{:.1} km · {}",
                trends.total_distance_m / 1000.0,
                format_elapsed(trends.total_moving_s)
            ),
        ));
        if trends.total_ascent_m >= 1.0 {
            rows.push(row(
                "Recent climbing",
                &format!(
                    "{} m · {} rides",
                    trends.total_ascent_m.round() as i64,
                    trends.rides_count
                ),
            ));
        }
    }

    rows.push(header_row("Recent rides", ""));
    if coach.recent_rides.is_empty() {
        rows.push(row("No rides yet", "Complete a ride over 1 min"));
    } else {
        for ride in coach.recent_rides.iter().rev().take(12) {
            rows.push(row(
                &format!(
                    "{} · {}",
                    short_date(&ride.date),
                    short_course(&ride.course)
                ),
                &recent_ride_detail(ride),
            ));
        }
    }

    cap_metrics_rows(rows)
}

/// Build scrollable metrics lines for [`Screen::Metrics`].
#[must_use]
pub fn metrics_rows(snapshot: &MetricsSnapshot) -> Vec<ShellRow> {
    let mut rows = Vec::new();

    rows.push(header_row("Totals", ""));
    rows.push(row("Rides", &snapshot.rides.to_string()));
    rows.push(row(
        "Distance",
        &format!("{} km", format_distance_km(snapshot.distance_m)),
    ));
    rows.push(row("Time", &format_elapsed(snapshot.time_s)));
    rows.push(row(
        "Ascent",
        &format!("{} m", snapshot.ascent_m.round() as i64),
    ));
    rows.push(row("Fish", &snapshot.fish.to_string()));
    rows.push(row("Golden fish", &snapshot.golden_fish.to_string()));
    rows.push(row("Best combo", &snapshot.best_combo.to_string()));
    rows.push(row("Streak", &format_streak_days(snapshot.streak_days)));
    rows.push(row("Record rides", &snapshot.segment_records.to_string()));

    if let Some(coach) = &snapshot.coach {
        append_physiology_rows(&mut rows, coach);
    }

    rows.push(header_row("Routes", ""));
    if snapshot.routes.is_empty() {
        rows.push(row("None yet", ""));
    } else {
        for route_id in &snapshot.routes {
            rows.push(row(&metrics_route_label(route_id), ""));
        }
    }

    rows.push(header_row("Records", ""));
    if snapshot.records.is_empty() {
        rows.push(row("None yet", ""));
    } else {
        for record in &snapshot.records {
            let length_km = record.length_m / 1000.0;
            rows.push(header_row(
                &metrics_record_label(&record.key),
                &format!("{length_km:.1} km"),
            ));
            let mut efforts: Vec<_> = record.efforts.iter().collect();
            efforts.sort_by(|left, right| {
                effort_sort_key(&left.segment_id).cmp(&effort_sort_key(&right.segment_id))
            });
            for effort in efforts {
                rows.push(row(
                    &metrics_segment_label(&effort.segment_id),
                    &effort_detail(effort.time_s, &effort.date),
                ));
            }
            if let Some(time_s) = record.standing_start_s {
                rows.push(row(
                    "Standing start",
                    &effort_detail(time_s, &record.standing_start_date),
                ));
            }
        }
    }

    cap_metrics_rows(rows)
}

fn list_view(
    screen: Screen,
    title: &str,
    rows: &[ShellRow],
    selected: usize,
    detail: &str,
) -> ShellView {
    ShellView {
        screen,
        title: title.to_owned(),
        rows: rows.to_vec(),
        selected: selected.min(rows.len().saturating_sub(1)),
        detail: detail.to_owned(),
    }
}

fn first_selectable(rows: &[ShellRow]) -> usize {
    rows.iter().position(|row| !row.header).unwrap_or(0)
}

fn next_selectable(rows: &[ShellRow], current: usize, down: bool, fresh: bool) -> usize {
    let selectable: Vec<usize> = rows
        .iter()
        .enumerate()
        .filter(|(_, row)| !row.header)
        .map(|(index, _)| index)
        .collect();
    if selectable.is_empty() {
        return current;
    }
    let Some(pos) = selectable.iter().position(|&index| index == current) else {
        let stepped = if down {
            selectable.iter().copied().find(|&index| index > current)
        } else {
            selectable
                .iter()
                .copied()
                .rev()
                .find(|&index| index < current)
        };
        return stepped.unwrap_or(if fresh {
            if down {
                selectable[0]
            } else {
                selectable[selectable.len() - 1]
            }
        } else {
            current
        });
    };
    if down {
        if pos + 1 >= selectable.len() {
            if fresh {
                selectable[0]
            } else {
                selectable[pos]
            }
        } else {
            selectable[pos + 1]
        }
    } else if pos == 0 {
        if fresh {
            selectable[selectable.len() - 1]
        } else {
            selectable[0]
        }
    } else {
        selectable[pos - 1]
    }
}

fn move_focus(index: &mut usize, count: usize, down: bool, fresh: bool) {
    if count == 0 {
        return;
    }
    if down {
        if *index + 1 >= count {
            if fresh {
                *index = 0;
            }
        } else {
            *index += 1;
        }
    } else if *index == 0 {
        if fresh {
            *index = count - 1;
        }
    } else {
        *index -= 1;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::menu::{MainRow, Snapshot};
    use pp_session::Settings;

    fn snap() -> Snapshot {
        Snapshot {
            settings: Settings::default(),
            status_line: "Simulated rider".to_owned(),
            dashboard: pp_session::DashboardRun::Off,
            dashboard_urls: Vec::new(),
            dashboard_error: None,
            devices: Vec::new(),
            music_report: String::new(),
            phase: pp_session::LinkPhase::Idle,
            failure_reason: String::new(),
            connected_name: String::new(),
            controller_status: crate::menu::ControllerStatus::default(),
            straps: Vec::new(),
            heart_line: String::new(),
            riders: Vec::new(),
            kits: Vec::new(),
            bikes: Vec::new(),
            strava: crate::extras::StravaRow::Connect,
            in_group: false,
            steam_invites: false,
            cast: pp_session::CastSnapshot::default(),
        }
    }

    #[test]
    fn title_starts_the_ride_and_quit_confirms() {
        let mut shell = Shell::new(false);
        assert_eq!(shell.screen(), Screen::Title);
        assert!(!shell.shows_hud());
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::BeginRide
        ));
        assert!(shell.shows_hud());
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        let view = shell.view("Penguin Pass", "Not paired", "", &[], "", "72 bpm");
        assert_eq!(view.rows[0].label, "Resume");
        assert_eq!(view.rows[1].label, "Trainer");
        assert_eq!(view.rows[1].detail, "Not paired");
        assert_eq!(view.rows[2].detail, "72 bpm");
        assert_eq!(view.rows[view.rows.len() - 2].label, "Restart ride");
        assert_eq!(view.rows.last().expect("end").label, "End ride");
        let end = view.rows.len() - 1;
        for _ in 0..end {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::ConfirmEnd);
        shell.handle(Command::Right, true, &snap(), &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::EndRide
        ));
        assert_eq!(shell.screen(), Screen::Summary);
        shell.handle(Command::Down, true, &snap(), &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::BackToTitle
        ));
        assert_eq!(shell.screen(), Screen::Title);
        assert!(!shell.shows_hud());
    }

    #[test]
    fn hover_reaches_summary_extra_rows() {
        let mut shell = Shell::new(false);
        shell.screen = Screen::Summary;
        shell.set_summary_extra(true, Some(200));
        shell.hover(3);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 3);
        shell.hover(4);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 4);
    }

    #[test]
    fn a_fresh_press_wraps_and_a_hold_stops() {
        let mut shell = Shell::new(false);
        let last = shell.view("", "", "", &[], "", "").rows.len() - 1;
        shell.title_index = last;
        shell.handle(Command::Down, true, &snap(), &[]);
        assert_eq!(shell.title_index, 0);
        shell.title_index = last;
        shell.handle(Command::Down, false, &snap(), &[]);
        assert_eq!(shell.title_index, last);
    }

    #[test]
    fn skip_title_starts_on_the_ride_and_back_does_nothing_on_the_title() {
        let shell = Shell::new(true);
        assert_eq!(shell.screen(), Screen::Riding);
        let mut shell = Shell::new(false);
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Title);
        let view = shell.view("Penguin Pass", "Searching", "5.0 km", &[], "", "");
        assert_eq!(view.rows.len(), 12);
        assert_eq!(view.rows[1].label, "Course");
        assert_eq!(view.rows[1].detail, "Penguin Pass");
        assert_eq!(view.rows[3].label, "Rider & bike");
        assert_eq!(view.rows[3].detail, "Nils · Default");
        assert_eq!(view.rows[5].label, "Trainer");
        assert_eq!(view.rows[5].detail, "Searching");
        assert_eq!(view.rows.last().expect("quit").label, "Quit");
    }

    #[test]
    fn a_pad_reaches_workout_progress_pause_and_the_summary() {
        let mut shell = Shell::new(false);
        shell.set_workouts(
            "Free ride",
            vec![row("Free ride", ""), row("Easy spin", "30 min")],
            vec![
                WorkoutEntry::FreeRide,
                WorkoutEntry::Workout("easy".to_owned()),
            ],
        );
        for _ in 0..2 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Workout);
        shell.handle(Command::Down, true, &snap(), &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::SelectWorkout(Some(id)) if id == "easy"
        ));
        assert_eq!(shell.screen(), Screen::Title);
        assert_eq!(shell.title_index, 0);
        for _ in 0..2 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Workout);
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Title);
        shell.title_index = 7;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Progress);
        shell.set_progress(
            vec![row("Rides", "1"), row("First splash", "Earned")],
            vec![String::new(), "Finish a ride.".to_owned()],
        );
        shell.handle(Command::Down, true, &snap(), &[]);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
        shell.handle(Command::Up, true, &snap(), &[]);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 0);
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Title);
        shell.title_index = 0;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::BeginRide
        ));
        assert!(shell.shows_hud());
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.pause_index = 4;
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Progress);
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.set_workout_active(true);
        let workout_pause = shell.view("", "Paired", "", &[], "", "");
        assert_eq!(workout_pause.rows[1].label, "Intensity −5%");
        assert_eq!(workout_pause.rows[2].label, "Intensity +5%");
        assert_eq!(workout_pause.rows[3].label, "Skip interval");
        assert_eq!(workout_pause.rows[4].detail, "Paired");
        shell.pause_index = 1;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::WorkoutBias(-5)
        ));
        shell.pause_index = 2;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::WorkoutBias(5)
        ));
        shell.pause_index = 3;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::SkipWorkout
        ));
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::Resume
        ));
        assert_eq!(shell.screen(), Screen::Riding);
        shell.screen = Screen::Summary;
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::BackToTitle
        ));
        assert_eq!(shell.screen(), Screen::Title);
        assert!(!shell.shows_hud());
    }

    #[test]
    fn settings_from_the_title_cycles_the_new_rows_and_back_returns() {
        let mut shell = Shell::new(false);
        let settings_row = TitleRow::ALL
            .iter()
            .position(|&row| row == TitleRow::Settings)
            .expect("settings");
        assert_eq!(settings_row, 10);
        for _ in 0..settings_row {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Settings);
        for _ in 0..MainRow::TimeOfDay.index() {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        let ShellEffect::Menu(Action::Apply(settings)) =
            shell.handle(Command::Right, true, &snap(), &[])
        else {
            panic!("time of day");
        };
        assert_eq!(settings.time_of_day, "day");
        shell.handle(Command::Down, true, &snap(), &[]);
        let ShellEffect::Menu(Action::Apply(settings)) =
            shell.handle(Command::Right, true, &snap(), &[])
        else {
            panic!("weather");
        };
        assert_eq!(settings.weather, "auto");
        shell.handle(Command::Down, true, &snap(), &[]);
        let ShellEffect::Menu(Action::Apply(settings)) =
            shell.handle(Command::Left, true, &snap(), &[])
        else {
            panic!("riders");
        };
        assert_eq!(settings.bots_count, 4);
        let to_strava = MainRow::Strava.index() - MainRow::BotsCount.index();
        for _ in 0..to_strava {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::Menu(Action::Strava)
        ));
        shell.handle(Command::Down, true, &snap(), &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::Menu(Action::Apply(_))
        ));
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::Menu(Action::None)
        ));
        assert_eq!(shell.screen(), Screen::Title);
        assert!(shell.holds_rider());
    }

    #[test]
    fn the_title_course_row_shows_reverse_and_the_picker_toggles_it() {
        let mut shell = Shell::new(false);
        let titled = shell.view(
            "Penguin Pass (Reverse)",
            "Not paired",
            "5.0 km",
            &[],
            "",
            "",
        );
        assert_eq!(titled.rows[1].label, "Course");
        assert_eq!(titled.rows[1].detail, "Penguin Pass (Reverse)");
        assert_eq!(titled.rows[4].label, "Ride together");

        shell.handle(Command::Down, true, &snap(), &course_cards(8));
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Course);
        let cards = course_cards(8);
        let opened = shell.view("Penguin Pass", "", "", &cards, "", "");
        assert_eq!(opened.selected, 0);
        assert_eq!(opened.rows[0].label, "Course 0");
        assert_eq!(opened.rows[8].label, "Direction");
        assert_eq!(opened.rows[8].detail, "Forward");
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
            ShellEffect::PickCourse(0)
        ));
        assert_eq!(shell.screen(), Screen::Title);

        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Course);
        for _ in 0..8 {
            shell.handle(Command::Down, true, &snap(), &course_cards(8));
        }
        let at_direction = shell.view("Penguin Pass", "", "", &cards, "", "");
        assert_eq!(at_direction.selected, 8);
        assert_eq!(at_direction.rows[8].label, "Direction");
        assert_eq!(
            at_direction.detail,
            "Left, right, or accept flips direction for your next pick."
        );
        shell.handle(Command::Down, false, &snap(), &course_cards(8));
        assert_eq!(
            shell.view("Penguin Pass", "", "", &cards, "", "").selected,
            8
        );
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Course);
        assert_eq!(
            shell.view("Penguin Pass", "", "", &cards, "", "").rows[8].detail,
            "Reverse"
        );
        assert!(matches!(
            shell.handle(Command::Right, true, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        assert!(matches!(
            shell.handle(Command::Left, true, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        assert!(matches!(
            shell.handle(Command::Right, false, &snap(), &course_cards(8)),
            ShellEffect::None
        ));
        shell.show_course_reversed(true);
        let reversed = shell.view("Penguin Pass (Reverse)", "", "", &cards, "", "");
        assert_eq!(reversed.rows[8].detail, "Reverse");

        shell.course_index = 0;
        shell.handle(Command::Up, true, &snap(), &course_cards(8));
        assert_eq!(
            shell.view("Penguin Pass", "", "", &cards, "", "").selected,
            8
        );
        shell.course_index = 1;
        assert!(matches!(
            shell.handle(Command::Left, true, &snap(), &course_cards(8)),
            ShellEffect::Reroll(1)
        ));
        shell.open_course_picker(3, true);
        assert_eq!(shell.course_index, 3);
        assert!(shell.course_reversed());
    }

    #[test]
    fn the_workout_picker_reaches_every_plan() {
        let mut shell = Shell::new(false);
        let mut rows = vec![row("Free ride", "")];
        let mut entries = vec![WorkoutEntry::FreeRide];
        for index in 0..15 {
            rows.push(row(
                &format!("Workout {index}"),
                "45 min · 58 TSS · IF 0.88 · 540 kJ",
            ));
            entries.push(WorkoutEntry::Workout(format!("w{index}")));
        }
        shell.set_workouts("Free ride", rows, entries);
        for _ in 0..2 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Workout);
        for _ in 0..15 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        let view = shell.view("", "", "", &[], "", "");
        assert_eq!(view.rows.len(), 16);
        assert_eq!(view.selected, 15);
        assert_eq!(
            view.detail,
            "Free ride, a plan, or a workout. Accept selects it for your next ride."
        );
        assert!(view.rows[15].detail.contains("TSS"));
        assert!(view.rows[15].detail.contains("IF"));
        assert!(view.rows[15].detail.contains("kJ"));
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::SelectWorkout(Some(id)) if id == "w14"
        ));
    }

    #[test]
    fn title_ride_together_opens_the_hub() {
        let mut shell = Shell::new(false);
        let title = shell.view("", "", "", &[], "", "");
        assert_eq!(title.rows[4].label, "Ride together");
        for _ in 0..4 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::OpenTogether
        ));
        assert_eq!(shell.screen(), Screen::Title);
    }

    #[test]
    fn pause_group_rows_and_rider_list() {
        let mut shell = Shell::new(true);
        shell.handle(Command::Back, true, &snap(), &[]);
        let solo = shell.view("", "Not paired", "", &[], "", "72 bpm");
        assert_eq!(solo.detail, "The ride keeps going underneath.");
        assert_eq!(
            solo.rows
                .iter()
                .map(|row| row.label.as_str())
                .collect::<Vec<_>>(),
            [
                "Resume",
                "Trainer",
                "Heart rate",
                "Settings",
                "Progress",
                "Restart ride",
                "End ride",
            ]
        );
        assert_eq!(solo.rows[1].detail, "Not paired");
        assert_eq!(solo.rows[2].detail, "72 bpm");
        let mut snap = snap();
        snap.in_group = true;
        snap.steam_invites = true;
        shell.set_net(ShellNet {
            in_group: true,
            steam_invites: true,
        });
        let grouped = shell.view("", "", "", &[], "", "");
        assert_eq!(
            grouped.detail,
            "The ride keeps going. Other riders do not pause."
        );
        assert_eq!(grouped.rows[1].label, "Riders");
        assert_eq!(grouped.rows[2].label, "Invite");
        assert_eq!(grouped.rows[3].label, "Leave group");
        assert!(grouped.rows.iter().all(|row| row.label != "Restart ride"));
        assert_eq!(grouped.rows.last().expect("end").label, "End ride");
        shell.set_net_riders(vec![row("Ada", "+12 m"), row("Bea", "+40 m")]);
        shell.set_net(ShellNet {
            in_group: snap.in_group,
            steam_invites: snap.steam_invites,
        });
        shell.handle(Command::Down, true, &snap, &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap, &[]),
            ShellEffect::OpenNetRiders
        ));
        assert_eq!(shell.screen(), Screen::NetRiders);
        shell.handle(Command::Down, true, &snap, &[]);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
        let pause_focus = shell.pause_index;
        shell.handle(Command::Back, true, &snap, &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        assert_eq!(shell.pause_index, pause_focus);
        assert_eq!(
            shell.view("", "", "", &[], "", "").rows[shell.pause_index].label,
            "Riders"
        );
        shell.pause_index = 2;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap, &[]),
            ShellEffect::NetInvite
        ));
        shell.pause_index = 3;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap, &[]),
            ShellEffect::LeaveNetGroup
        ));
    }

    #[test]
    fn summary_lists_group_race_results() {
        let mut shell = Shell::new(false);
        shell.set_summary_results(vec![
            "1  Ada  20:03  186 W".to_owned(),
            "2  Bea  20:15".to_owned(),
        ]);
        shell.screen = Screen::Summary;
        let view = shell.view("", "", "", &[], "12 km · 240 W avg", "");
        assert!(view.detail.contains("12 km"));
        assert!(view.detail.contains("1  Ada  20:03  186 W"));
        assert!(view.detail.contains("2  Bea  20:15"));
    }

    fn course_cards(count: usize) -> Vec<CourseCard> {
        (0..count)
            .map(|index| CourseCard {
                name: format!("Course {index}"),
                length_m: 5_000.0,
                ascent_m: 120.0,
                max_grade_pct: 8.0,
                profile: vec![(0.0, 0.0), (5_000.0, 40.0)],
                rerollable: index > 0,
                endless: false,
                generator: false,
            })
            .collect()
    }

    #[test]
    fn generator_steppers_use_value_gap_rows() {
        let draft = pp_session::CourseChoice::catalog_generator();
        let row = generator_field_row(GeneratorField::Theme, &draft);
        assert_eq!(row.label, "Theme");
        assert_eq!(row.detail, "◀ Alpine ▶");
    }

    #[test]
    fn endless_course_card_shows_endless_instead_of_preview_kilometres() {
        let card = CourseCard {
            name: "Endless Road".to_owned(),
            length_m: 10_000.0,
            ascent_m: 420.0,
            max_grade_pct: 6.0,
            profile: vec![],
            rerollable: true,
            endless: true,
            generator: false,
        };
        assert_eq!(course_card_facts(&card), "Endless · 420 m up · 6%");
        let mut shell = Shell::new(false);
        shell.screen = Screen::Course;
        let view = shell.view("", "", "", std::slice::from_ref(&card), "", "");
        assert_eq!(view.rows[0].detail, "Endless · 420 m up · 6%");
        assert_eq!(view.rows.len(), 2);
        assert_eq!(view.rows[1].label, "Direction");
        assert_eq!(view.rows[1].detail, "Forward");
    }

    #[test]
    fn endless_course_picker_keeps_direction_row() {
        let mut cards = course_cards(8);
        cards.push(CourseCard {
            name: "Endless Road".to_owned(),
            length_m: 10_000.0,
            ascent_m: 100.0,
            max_grade_pct: 5.0,
            profile: vec![],
            rerollable: true,
            endless: true,
            generator: false,
        });
        let mut shell = Shell::new(false);
        shell.screen = Screen::Course;
        shell.course_index = 8;
        let focused = shell.view("", "", "", &cards, "", "");
        assert_eq!(focused.rows.len(), 10);
        assert_eq!(focused.rows[9].label, "Direction");
        assert_eq!(focused.rows[9].detail, "Forward");
        assert!(focused.detail.contains("forward only"));
        shell.course_index = 0;
        let other = shell.view("", "", "", &cards, "", "");
        assert_eq!(other.rows.len(), focused.rows.len());
        assert_eq!(other.rows[9].label, "Direction");
    }

    fn coach_from_rides(rides: Vec<RideLogEntry>) -> CoachSnapshot {
        CoachSnapshot {
            peaks: PeakPowerCurve::default(),
            ride_peaks: PeakPowerCurve::default(),
            cp: CriticalPower {
                cp_w: 200,
                w_prime_j: 20_000,
                estimated_from_curve: true,
            },
            phenotype: pp_session::RiderPhenotype::AllRounder,
            observed_max_hr_bpm: None,
            heart_profile: HeartProfile::default(),
            w_prime_fraction: 1.0,
            active_plan_id: None,
            completed_plan_sessions: Vec::new(),
            recent_rides: rides.clone(),
            trends: pp_session::compute_trends(&rides),
        }
    }

    fn sample_log_ride(
        date: &str,
        course: &str,
        power: f32,
        hr: Option<f32>,
        ef: Option<f32>,
        tss: Option<f32>,
    ) -> RideLogEntry {
        RideLogEntry {
            date: date.to_owned(),
            course: course.to_owned(),
            moving_s: 2_880.0,
            distance_m: 24_800.0,
            ascent_m: 320.0,
            average_power_w: power,
            max_power_w: power + 40.0,
            average_heart_rate_bpm: hr,
            tss,
            efficiency_factor: ef,
            ..RideLogEntry::default()
        }
    }

    #[test]
    fn title_trends_opens_and_back_returns() {
        let mut shell = Shell::new(false);
        for _ in 0..9 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert_eq!(shell.title_index, 9);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Trends);
        assert!(shell.holds_rider());
        let view = shell.view("", "", "", &[], "", "");
        assert_eq!(view.title, "Trends");
        assert_eq!(view.detail, "Back returns to the title.");
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Title);
    }

    #[test]
    fn trends_chart_empty_and_six_rides() {
        let empty = trends_chart(&coach_from_rides(vec![]), 200);
        assert!(empty.bars.is_empty());
        assert_eq!(empty.direction, TrendDirection::NeedMoreRides);
        assert!(empty.max_power_w >= 100.0);

        let rides = (0..6)
            .map(|index| {
                sample_log_ride(
                    &format!("2026-11-{:02}", index + 1),
                    "Penguin Pass",
                    180.0 + index as f32 * 8.0,
                    Some(140.0 + index as f32),
                    Some(1.2 + index as f32 * 0.02),
                    Some(60.0 + index as f32 * 3.0),
                )
            })
            .collect();
        let chart = trends_chart(&coach_from_rides(rides), 200);
        assert_eq!(chart.bars.len(), 6);
        assert_eq!(chart.bars[0].date_short, "11/01");
        assert_eq!(chart.bars[5].date_short, "11/06");
        assert!(
            chart
                .bars
                .iter()
                .all(|bar| (0.0..=1.0).contains(&bar.power_frac))
        );
        assert!(chart.ftp_frac.is_some());
        let ftp_frac = chart.ftp_frac.unwrap();
        assert!((0.05..=0.95).contains(&ftp_frac));
        assert!(
            chart
                .bars
                .iter()
                .all(|bar| (1..=7).contains(&bar.zone_index))
        );
        assert!(chart.bars[5].ef_frac.is_some());
        let ef_fracs: Vec<f32> = chart.bars.iter().filter_map(|bar| bar.ef_frac).collect();
        assert_eq!(ef_fracs.len(), 6);
        assert!(ef_fracs.iter().all(|frac| (0.25..=0.85).contains(frac)));
    }

    #[test]
    fn trends_rows_empty_one_and_six_rides() {
        let zero = trends_rows(&coach_from_rides(vec![]));
        assert_eq!(zero[0].label, "Trend summary");
        assert_eq!(zero[2].label, "Status");
        let recent = zero
            .iter()
            .position(|line| line.label == "Recent rides")
            .unwrap();
        assert_eq!(zero[recent + 1].label, "No rides yet");

        let one = trends_rows(&coach_from_rides(vec![sample_log_ride(
            "2026-12-01",
            "Lonely Road",
            210.0,
            Some(148.0),
            Some(1.42),
            Some(72.0),
        )]));
        assert_eq!(one[2].label, "Avg power");
        assert_eq!(one[2].detail, "210 W");
        let recent_one = one
            .iter()
            .position(|line| line.label == "Recent rides")
            .unwrap();
        assert!(one[recent_one + 1].label.starts_with("12/01 · Lonely Road"));
        assert_eq!(one[recent_one + 1].detail, "210W · 148bpm · 24.8km");

        let six_rides: Vec<_> = (0..6)
            .map(|index| {
                sample_log_ride(
                    &format!("2026-11-{:02}", 20 + index),
                    "Test course",
                    200.0 + index as f32 * 5.0,
                    Some(145.0),
                    Some(1.35),
                    Some(65.0),
                )
            })
            .collect();
        let coach = coach_from_rides(six_rides);
        let rows = trends_rows(&coach);
        assert_eq!(rows[0].label, "Trend summary");
        assert_eq!(rows[1].detail, coach.trends.direction.label());
        assert!(rows.iter().any(|line| line.label == "Avg power"));
        let recent_six = rows
            .iter()
            .position(|line| line.label == "Recent rides")
            .unwrap();
        assert!(rows[recent_six + 1].label.starts_with("11/25"));
        assert_eq!(rows[recent_six + 1].detail, "225W · 145bpm · 24.8km");
        assert!(rows[recent_six + 2].label.starts_with("11/24"));
        assert!(
            rows.iter()
                .find(|line| line.label == "Recent volume")
                .unwrap()
                .detail
                .starts_with("148.8 km ·")
        );
    }

    #[test]
    fn title_metrics_opens_and_back_returns() {
        let mut shell = Shell::new(false);
        for _ in 0..8 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert_eq!(shell.title_index, 8);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Metrics);
        assert!(shell.holds_rider());
        let view = shell.view("", "", "", &[], "", "");
        assert_eq!(view.title, "Metrics");
        assert_eq!(view.detail, "Back returns to the title.");
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Title);
    }

    #[test]
    fn metrics_rows_zero_snapshot() {
        let rows = metrics_rows(&MetricsSnapshot::default());
        assert_eq!(rows[0].label, "Totals");
        assert!(rows[0].header);
        assert_eq!(rows[1].label, "Rides");
        assert_eq!(rows[1].detail, "0");
        assert_eq!(rows[2].label, "Distance");
        assert_eq!(rows[2].detail, "0.00 km");
        assert_eq!(rows[3].label, "Time");
        assert_eq!(rows[3].detail, "0:00:00");
        assert_eq!(rows[4].label, "Ascent");
        assert_eq!(rows[4].detail, "0 m");
        assert_eq!(rows[5].detail, "0");
        assert_eq!(rows[6].label, "Golden fish");
        assert_eq!(rows[8].label, "Streak");
        assert_eq!(rows[8].detail, "0 days");
        assert_eq!(rows[9].label, "Record rides");
        let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
        assert!(rows[routes].header);
        assert_eq!(rows[routes + 1].label, "None yet");
        let records = rows
            .iter()
            .position(|line| line.label == "Records")
            .unwrap();
        assert!(rows[records].header);
        assert_eq!(rows[records + 1].label, "None yet");
    }

    #[test]
    fn metrics_rows_names_efforts_and_order() {
        let snapshot = MetricsSnapshot {
            routes: vec!["penguin_pass".to_owned(), "desert".to_owned()],
            records: vec![MetricsRecord {
                key: "penguin_pass:rev".to_owned(),
                length_m: 5_000.0,
                efforts: vec![
                    MetricsEffort {
                        segment_id: "sprint".to_owned(),
                        time_s: 120.0,
                        date: "2025-01-01".to_owned(),
                    },
                    MetricsEffort {
                        segment_id: "lap".to_owned(),
                        time_s: 600.0,
                        date: String::new(),
                    },
                    MetricsEffort {
                        segment_id: "climb-273".to_owned(),
                        time_s: 90.0,
                        date: "Jan 2".to_owned(),
                    },
                ],
                standing_start_s: Some(45.0),
                standing_start_date: "Jan 3".to_owned(),
            }],
            ..Default::default()
        };
        let rows = metrics_rows(&snapshot);
        let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
        assert_eq!(rows[routes + 1].label, "Penguin Pass");
        assert_eq!(rows[routes + 2].label, "Desert");
        let records = rows
            .iter()
            .position(|line| line.label == "Records")
            .unwrap();
        assert_eq!(rows[records + 1].label, "Penguin Pass, reverse");
        assert!(rows[records + 1].header);
        assert_eq!(rows[records + 1].detail, "5.0 km");
        assert_eq!(rows[records + 2].label, "Lap");
        assert_eq!(rows[records + 2].detail, "10:00");
        assert_eq!(rows[records + 3].label, "Sprint");
        assert_eq!(rows[records + 3].detail, "2:00 · 2025-01-01");
        assert_eq!(rows[records + 4].label, "Climb at 273 m");
        assert_eq!(rows[records + 4].detail, "1:30 · Jan 2");
        assert_eq!(rows[records + 5].label, "Standing start");
        assert_eq!(rows[records + 5].detail, "0:45 · Jan 3");
    }

    #[test]
    fn metrics_route_label_uses_theme_pack_for_biomes() {
        assert_eq!(metrics_route_label("alpine"), "Alpine");
        assert_eq!(metrics_route_label("desert"), "Desert");
        assert_eq!(metrics_route_label("farmland"), "Farmland");
        assert_eq!(metrics_route_label("jungle"), "Jungle");
        assert_eq!(metrics_route_label("flat"), "Flat");
        assert_eq!(metrics_route_label("rolling"), "Rolling");
        assert_eq!(metrics_route_label("mountain"), "Mountain");
        assert_eq!(metrics_route_label("endless"), "Endless Road");
        assert_eq!(metrics_route_label("penguin_pass"), "Penguin Pass");
    }

    #[test]
    fn metrics_record_base_name_keeps_generated_terrain_and_biomes() {
        assert_eq!(metrics_record_base_name("flat-10-1"), "Flat 10 km");
        assert_eq!(metrics_record_base_name("rolling-20-1"), "Rolling 20 km");
        assert_eq!(metrics_record_base_name("mountain-30-1"), "Mountain 30 km");
        assert_eq!(metrics_record_base_name("desert-20-7"), "Desert 20 km");
        assert_eq!(metrics_record_base_name("farmland-20-1"), "Farmland 20 km");
        assert_eq!(metrics_record_base_name("alpine-20-1"), "Alpine 20 km");
        assert_eq!(metrics_record_base_name("jungle-20-1"), "Jungle 20 km");
        assert_eq!(metrics_record_base_name("endless-1"), "Endless Road");
        assert_eq!(
            metrics_record_base_name("route:penguin_pass"),
            "Penguin Pass"
        );
    }

    #[test]
    fn metrics_rows_physiology_when_coach_loaded() {
        let coach = CoachSnapshot {
            peaks: PeakPowerCurve {
                peak_5s_w: Some(820),
                peak_1m_w: Some(410),
                peak_5m_w: Some(290),
                peak_20m_w: Some(245),
                ..PeakPowerCurve::default()
            },
            ride_peaks: PeakPowerCurve::default(),
            cp: CriticalPower {
                cp_w: 240,
                w_prime_j: 20_000,
                estimated_from_curve: true,
            },
            phenotype: pp_session::RiderPhenotype::Sprinter,
            observed_max_hr_bpm: None,
            heart_profile: HeartProfile {
                resting_bpm: None,
                max_bpm: Some(180),
                lthr_bpm: None,
            },
            w_prime_fraction: 1.0,
            active_plan_id: None,
            completed_plan_sessions: Vec::new(),
            recent_rides: Vec::new(),
            trends: pp_session::compute_trends(&[]),
        };
        let snapshot = MetricsSnapshot {
            coach: Some(coach),
            ..Default::default()
        };
        let rows = metrics_rows(&snapshot);
        let physiology = rows
            .iter()
            .position(|line| line.label == "Physiology")
            .unwrap();
        assert!(rows[physiology].header);
        assert_eq!(rows[physiology + 1].label, "Profile");
        assert_eq!(rows[physiology + 1].detail, "Sprinter");
        assert_eq!(rows[physiology + 2].label, "Critical power");
        assert!(rows[physiology + 2].detail.contains("240 W"));
        assert_eq!(rows[physiology + 3].label, "Peaks 5s / 1m");
        assert_eq!(rows[physiology + 3].detail, "820 W · 410 W");
        assert_eq!(rows[physiology + 4].label, "Peaks 5m / 20m");
        assert_eq!(rows[physiology + 4].detail, "290 W · 245 W");
        assert_eq!(rows[physiology + 5].label, "Heart zones");
        assert!(rows[physiology + 5].detail.starts_with("Max HR ("));
        let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
        assert!(routes > physiology + 5);
    }

    #[test]
    fn metrics_rows_skips_physiology_without_coach() {
        let rows = metrics_rows(&MetricsSnapshot::default());
        assert!(rows.iter().all(|line| line.label != "Physiology"));
    }

    #[test]
    fn summary_rows_cardiac_drift_thresholds() {
        let mut summary = RideSummary {
            elapsed_s: 3600.0,
            moving_s: 3600.0,
            distance_m: 40_000.0,
            ascent_m: 500.0,
            average_power_w: 180.0,
            max_power_w: 400.0,
            average_cadence_rpm: None,
            average_heart_rate_bpm: None,
            max_heart_rate_bpm: None,
            laps: Vec::new(),
            fish: 0,
            best_combo: 0,
            segments: Vec::new(),
            workout_result: None,
            strava_uploaded: false,
            decoupling_pct: None,
            suggested_ftp_w: None,
        };
        summary.decoupling_pct = Some(3.0);
        let rows = summary_rows(&summary);
        let drift = rows
            .iter()
            .find(|line| line.label == "Cardiac drift")
            .unwrap();
        assert_eq!(drift.detail, "+3.0% (steady)");

        summary.decoupling_pct = Some(7.0);
        let rows = summary_rows(&summary);
        assert_eq!(
            rows.iter()
                .find(|line| line.label == "Cardiac drift")
                .unwrap()
                .detail,
            "+7.0% (moderate)"
        );

        summary.decoupling_pct = Some(12.0);
        let rows = summary_rows(&summary);
        assert_eq!(
            rows.iter()
                .find(|line| line.label == "Cardiac drift")
                .unwrap()
                .detail,
            "+12.0% (high)"
        );

        summary.decoupling_pct = None;
        let rows = summary_rows(&summary);
        assert!(rows.iter().all(|line| line.label != "Cardiac drift"));
    }

    #[test]
    fn metrics_rows_cap_appends_more_line() {
        let mut efforts = Vec::new();
        for index in 0..40 {
            efforts.push(MetricsEffort {
                segment_id: format!("extra-{index}"),
                time_s: 60.0,
                date: String::new(),
            });
        }
        let snapshot = MetricsSnapshot {
            records: vec![MetricsRecord {
                key: "penguin_pass".to_owned(),
                length_m: 5_000.0,
                efforts,
                standing_start_s: None,
                standing_start_date: String::new(),
            }],
            ..Default::default()
        };
        let rows = metrics_rows(&snapshot);
        assert_eq!(rows.len(), METRICS_ROW_CAP);
        assert_eq!(rows[METRICS_ROW_CAP - 1].label, "More");
        assert_eq!(
            rows[METRICS_ROW_CAP - 1].detail,
            "Some saved lines are not shown."
        );
        assert!(!rows[METRICS_ROW_CAP - 1].header);
    }

    #[test]
    fn course_loading_banner_stages() {
        assert_eq!(
            course_loading_banner("Desert 20 km", CourseLoadStage::Route, 0, false),
            "Loading Desert 20 km — generating route…"
        );
        assert_eq!(
            course_loading_banner("Penguin Pass", CourseLoadStage::Terrain, 0, false),
            "Loading Penguin Pass — shaping terrain…"
        );
        assert_eq!(
            course_loading_banner("Lonely Road", CourseLoadStage::Meshes, 0, false),
            "Loading Lonely Road — building meshes…"
        );
        assert_eq!(
            course_loading_banner("Rolling 10 km", CourseLoadStage::Scenery, 0, false),
            "Loading Rolling 10 km — placing scenery…"
        );
        assert_eq!(
            course_loading_banner("Endless Road", CourseLoadStage::Uploading, 64, false),
            "Loading Endless Road (64%)…"
        );
    }

    #[test]
    fn course_loading_banner_starting_when_ready() {
        assert_eq!(
            course_loading_banner("Penguin Pass", CourseLoadStage::Uploading, 12, true),
            "Loading Penguin Pass (12%)… Starting when ready."
        );
        assert_eq!(
            course_loading_banner("Penguin Pass", CourseLoadStage::Meshes, 0, true),
            "Loading Penguin Pass — building meshes… Starting when ready."
        );
    }

    #[test]
    fn plan_workout_rows_show_active_progress_and_title() {
        let workouts = vec![(
            "Easy spin".to_owned(),
            "30 min".to_owned(),
            "easy-spin".to_owned(),
        )];
        let (rows, entries, title) =
            plan_workout_rows(Some("base-builder"), &[0], Some("endurance-20"), &workouts);
        assert_eq!(rows[0].label, "Free ride");
        assert!(rows[1].label.starts_with("Plan · "));
        assert!(rows[1].detail.contains("Active · Wk"));
        assert!(matches!(
            &entries[1],
            WorkoutEntry::Plan(Some(id)) if id == "base-builder"
        ));
        assert!(rows.iter().any(|r| r.label == "Leave training plan"));
        assert!(title.is_some());
        assert!(title.unwrap().contains("Base Builder"));
    }

    #[test]
    fn workout_picker_plan_selection_emits_select_plan() {
        let mut shell = Shell::new(false);
        let workouts = vec![(
            "Easy spin".to_owned(),
            String::new(),
            "easy-spin".to_owned(),
        )];
        let (rows, entries, _) = plan_workout_rows(None, &[], None, &workouts);
        shell.set_workouts("Free ride", rows, entries);
        shell.screen = Screen::Workout;
        shell.course_index = 4;
        shell.workout_index = 1;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::SelectPlan(Some(id)) if id == "base-builder"
        ));
        assert_eq!(shell.course_index, 4);
    }

    #[test]
    fn workout_picker_leave_plan_emits_select_plan_none() {
        let mut shell = Shell::new(false);
        let workouts = vec![(
            "Easy spin".to_owned(),
            String::new(),
            "easy-spin".to_owned(),
        )];
        let (rows, entries, _) = plan_workout_rows(Some("base-builder"), &[], None, &workouts);
        let leave = entries
            .iter()
            .position(|e| *e == WorkoutEntry::Plan(None))
            .expect("leave");
        shell.set_workouts("Free ride", rows, entries);
        shell.screen = Screen::Workout;
        shell.course_index = 2;
        shell.workout_index = leave;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::SelectPlan(None)
        ));
        assert_eq!(shell.course_index, 2);
    }

    #[test]
    fn rider_bike_steps_and_back_keeps_the_title_row() {
        let mut shell = Shell::new(false);
        for _ in 0..3 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        let title = shell.view("", "", "", &[], "", "");
        assert_eq!(title.rows[3].label, "Rider & bike");
        assert_eq!(title.rows[3].detail, "Nils · Default");
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::RiderBike);
        assert!(shell.holds_rider());
        let view = shell.view("", "", "", &[], "", "");
        assert_eq!(view.title, "Rider & bike");
        assert_eq!(view.rows[0].detail, "◀ Nils ▶");
        assert_eq!(view.rows[1].detail, "◀ Default ▶");
        assert_eq!(view.rows[2].detail, "◀ All-Rounder Road ▶");
        assert!(view.detail.contains("Left and right"));
        assert!(matches!(
            shell.handle(Command::Right, true, &snap(), &[]),
            ShellEffect::StepRider(true)
        ));
        assert!(matches!(
            shell.handle(Command::Left, true, &snap(), &[]),
            ShellEffect::StepRider(false)
        ));
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::StepRider(true)
        ));
        shell.handle(Command::Down, true, &snap(), &[]);
        let kit = shell.view("", "", "", &[], "", "");
        assert!(kit.detail.contains("polka-dot"));
        assert!(matches!(
            shell.handle(Command::Right, true, &snap(), &[]),
            ShellEffect::StepKit(true)
        ));
        shell.handle(Command::Down, true, &snap(), &[]);
        let bike = shell.view("", "", "", &[], "", "");
        assert!(
            bike.detail
                .contains("Cosmetic bike frame: All-Rounder, Aero, Gravel")
        );
        assert!(matches!(
            shell.handle(Command::Right, true, &snap(), &[]),
            ShellEffect::StepBike(true)
        ));
        assert!(matches!(
            shell.handle(Command::Left, true, &snap(), &[]),
            ShellEffect::StepBike(false)
        ));
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::StepBike(true)
        ));
        shell.set_rider_bike("Ada", "Polka", "Aero");
        let named = shell.view("", "", "", &[], "", "");
        assert_eq!(named.rows[0].detail, "◀ Ada ▶");
        assert_eq!(named.rows[1].detail, "◀ Polka ▶");
        assert_eq!(named.rows[2].detail, "◀ Aero ▶");
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Title);
        assert_eq!(shell.title_index, 3);
        assert_eq!(
            shell.view("", "", "", &[], "", "").rows[3].detail,
            "Ada · Polka"
        );
    }

    #[test]
    fn confirm_restart_keeps_riding_first() {
        let mut shell = Shell::new(true);
        shell.handle(Command::Back, true, &snap(), &[]);
        let pause = shell.view("", "", "", &[], "", "");
        let restart = pause
            .rows
            .iter()
            .position(|row| row.label == "Restart ride")
            .expect("restart");
        for _ in 0..restart {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::ConfirmRestart);
        let confirm = shell.view("", "", "", &[], "", "");
        assert_eq!(confirm.title, "Restart this ride?");
        assert_eq!(confirm.rows[0].label, "Keep riding");
        assert_eq!(confirm.rows[1].label, "Restart ride");
        assert_eq!(confirm.selected, 0);
        assert_eq!(confirm.detail, "Distance and time go back to zero.");
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::ConfirmRestart);
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.handle(Command::Accept, true, &snap(), &[]);
        shell.handle(Command::Right, true, &snap(), &[]);
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::RestartRide
        ));
        assert_eq!(shell.screen(), Screen::Riding);
    }

    #[test]
    fn open_quit_confirm_from_title_ride_and_pause() {
        let mut shell = Shell::new(false);
        shell.open_quit_confirm();
        assert_eq!(shell.screen(), Screen::ConfirmQuit);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 0);
        shell.screen = Screen::Riding;
        shell.open_quit_confirm();
        assert_eq!(shell.screen(), Screen::ConfirmEnd);
        shell.screen = Screen::Pause;
        shell.open_quit_confirm();
        assert_eq!(shell.screen(), Screen::ConfirmEnd);
        shell.screen = Screen::Settings;
        shell.open_quit_confirm();
        assert_eq!(shell.screen(), Screen::ConfirmQuit);
        shell.screen = Screen::Summary;
        shell.open_quit_confirm();
        assert_eq!(shell.screen(), Screen::Summary);
    }

    #[test]
    fn metrics_and_trends_skip_header_rows() {
        let mut shell = Shell::new(false);
        let metrics = metrics_rows(&MetricsSnapshot::default());
        assert!(metrics[0].header);
        shell.metrics_index = 0;
        shell.set_metrics(metrics);
        assert_eq!(shell.metrics_index, 1);
        shell.screen = Screen::Title;
        shell.title_index = 8;
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Metrics);
        let opened = shell.view("", "", "", &[], "", "");
        assert_eq!(opened.selected, 1);
        assert!(!opened.rows[opened.selected].header);
        shell.hover(0);
        assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
        let last = shell
            .metrics_rows
            .iter()
            .rposition(|row| !row.header)
            .expect("selectable");
        shell.metrics_index = last;
        shell.handle(Command::Down, true, &snap(), &[]);
        assert_eq!(shell.metrics_index, 1);
        shell.handle(Command::Up, false, &snap(), &[]);
        assert_eq!(shell.metrics_index, 1);

        let trends = trends_rows(&coach_from_rides(Vec::new()));
        assert!(trends[0].header);
        shell.set_trends(trends);
        shell.screen = Screen::Title;
        shell.settings_from_title = true;
        shell.title_index = 9;
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Trends);
        assert_eq!(shell.trends_index, 1);
        assert!(!shell.trends_rows[shell.trends_index].header);
        shell.hover(0);
        assert_eq!(shell.trends_index, 1);
        shell.handle(Command::Down, true, &snap(), &[]);
        assert!(!shell.trends_rows[shell.trends_index].header);
    }
}
