//! Title, pause, summary, and course screens.
//!
//! Settings and pairing stay in [`crate::menu`]. This module decides which
//! screen is up and what a press does. Godot only draws [`ShellView`].

use crate::format::{format_clock, format_distance_km, format_elapsed};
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
    /// Pick a workout, or a free ride.
    Workout,
    /// Rider names and gaps while in a group ride.
    NetRiders,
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
    PickWorkout(Option<String>),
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

fn course_picker_shows_direction(courses: &[CourseCard], focus: usize) -> bool {
    if focus >= courses.len() {
        return true;
    }
    !courses[focus].endless
}

fn course_picker_row_count(courses: &[CourseCard], focus: usize) -> usize {
    courses.len() + usize::from(course_picker_shows_direction(courses, focus))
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
    confirm_index: usize,
    progress_index: usize,
    progress_rows: Vec<ShellRow>,
    progress_blurbs: Vec<String>,
    metrics_index: usize,
    metrics_rows: Vec<ShellRow>,
    workout_name: String,
    workout_ids: Vec<Option<String>>,
    workout_rows: Vec<ShellRow>,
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
            confirm_index: 0,
            progress_index: 0,
            progress_rows: Vec::new(),
            progress_blurbs: Vec::new(),
            metrics_index: 0,
            metrics_rows: Vec::new(),
            workout_name: "Free ride".to_owned(),
            workout_ids: Vec::new(),
            workout_rows: Vec::new(),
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
            Screen::Title => self.title_index = index.min(9),
            Screen::Pause => self.pause_index = index.min(pause_row_count(&self.net)),
            Screen::NetRiders => {}
            Screen::Workout => self.course_index = index,
            Screen::Progress => self.progress_index = index,
            Screen::Metrics => self.metrics_index = index,
            Screen::Summary => self.summary_index = index.min(2 + self.summary_extra.len()),
            Screen::ConfirmEnd | Screen::ConfirmQuit => {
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
            Screen::Title | Screen::Summary | Screen::Course | Screen::ConfirmQuit
        ) || (matches!(
            self.screen,
            Screen::Progress | Screen::Metrics | Screen::Workout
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
    }

    /// Name shown on the title's Workout row, and the picker list.
    pub fn set_workouts(&mut self, selected: &str, rows: Vec<ShellRow>, ids: Vec<Option<String>>) {
        self.workout_name = selected.to_owned();
        self.workout_rows = rows;
        self.workout_ids = ids;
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

    /// Replace metrics list rows without resetting focus.
    pub fn set_metrics(&mut self, rows: Vec<ShellRow>) {
        self.metrics_rows = rows;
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

    /// Close every menu and ride.
    pub fn close_menus(&mut self) {
        self.menu.close();
        if matches!(
            self.screen,
            Screen::Progress | Screen::Metrics | Screen::Workout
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
            Screen::Workout => self.workout_command(command, fresh),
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
                &title_rows(course_name, trainer, heart, &self.workout_name),
                self.title_index,
                course_detail,
            ),
            Screen::Pause => list_view(
                Screen::Pause,
                "Paused",
                &pause_rows(heart, net),
                self.pause_index,
                pause_detail(net),
            ),
            Screen::NetRiders => {
                let count = self.net_riders.len().max(1);
                let index = self.pause_index.min(count - 1);
                list_view(
                    Screen::NetRiders,
                    "Riders",
                    &self.net_riders,
                    index,
                    "The ride keeps going. Other riders do not pause.",
                )
            }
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
                let mut rows: Vec<ShellRow> = courses
                    .iter()
                    .map(|card| row(&card.name, &course_card_facts(card)))
                    .collect();
                let direction_at =
                    course_picker_shows_direction(courses, self.course_index).then_some(rows.len());
                if direction_at.is_some() {
                    rows.push(row(
                        "Direction",
                        if self.course_reversed {
                            "Reverse"
                        } else {
                            "Forward"
                        },
                    ));
                }
                let detail = if courses.is_empty() {
                    "Building course…".to_owned()
                } else if direction_at.is_some_and(|index| self.course_index >= index) {
                    "Left, right, or accept flips direction for your next pick.".to_owned()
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
            Screen::Workout => list_view(
                Screen::Workout,
                "Workout",
                &self.workout_rows,
                self.course_index,
                "Free ride, or a plan. Accept starts it from the title.",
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
        const N: usize = 10;
        match command {
            Command::Up => move_focus(&mut self.title_index, N, false, fresh),
            Command::Down => move_focus(&mut self.title_index, N, true, fresh),
            Command::Accept => match self.title_index {
                0 => {
                    self.screen = Screen::Riding;
                    return ShellEffect::BeginRide;
                }
                1 => return ShellEffect::OpenTogether,
                2 => {
                    self.screen = Screen::Course;
                }
                3 => {
                    self.settings_from_title = true;
                    self.screen = Screen::Settings;
                    self.menu.open_pairing();
                    return ShellEffect::Menu(Action::Scan);
                }
                4 => {
                    self.settings_from_title = true;
                    self.screen = Screen::Settings;
                    self.menu.open_heart();
                    return ShellEffect::Menu(Action::OpenHeart);
                }
                5 => {
                    self.settings_from_title = true;
                    self.screen = Screen::Settings;
                    self.menu.open_main();
                }
                6 => {
                    self.settings_from_title = true;
                    self.course_index = 0;
                    self.screen = Screen::Workout;
                }
                7 => {
                    self.screen = Screen::ConfirmQuit;
                    self.confirm_index = 0;
                }
                8 => {
                    self.settings_from_title = true;
                    self.progress_index = 0;
                    self.screen = Screen::Progress;
                }
                9 => {
                    self.settings_from_title = true;
                    self.metrics_index = 0;
                    self.screen = Screen::Metrics;
                }
                _ => {}
            },
            Command::Back | Command::Left | Command::Right => {}
        }
        ShellEffect::None
    }

    fn pause_command(&mut self, command: Command, fresh: bool, _snap: &Snapshot) -> ShellEffect {
        let kinds = pause_row_kinds(&self.net);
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
                        self.pause_index = 0;
                        ShellEffect::OpenNetRiders
                    }
                    PauseRow::Invite => ShellEffect::NetInvite,
                    PauseRow::LeaveGroup => ShellEffect::LeaveNetGroup,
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
            Command::Up => move_focus(&mut self.pause_index, count.max(1), false, fresh),
            Command::Down => move_focus(&mut self.pause_index, count.max(1), true, fresh),
            Command::Back => {
                self.screen = Screen::Pause;
                self.pause_index = 0;
            }
            Command::Accept | Command::Left | Command::Right => {}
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
        let count = self.metrics_rows.len().max(1);
        match command {
            Command::Up => move_focus(&mut self.metrics_index, count, false, fresh),
            Command::Down => move_focus(&mut self.metrics_index, count, true, fresh),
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
        let count = self.workout_ids.len().max(1);
        match command {
            Command::Up => move_focus(&mut self.course_index, count, false, fresh),
            Command::Down => move_focus(&mut self.course_index, count, true, fresh),
            Command::Back => {
                self.screen = if self.settings_from_title {
                    Screen::Title
                } else {
                    Screen::Pause
                };
            }
            Command::Accept => {
                let index = self.course_index.min(count - 1);
                let id = self.workout_ids.get(index).cloned().unwrap_or(None);
                self.screen = Screen::Title;
                self.title_index = 0;
                return ShellEffect::PickWorkout(id);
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
        // `courses` is the catalog. Direction is last when the focused row is not endless.
        let count = courses.len();
        let total = course_picker_row_count(courses, self.course_index);
        let direction_at =
            course_picker_shows_direction(courses, self.course_index).then_some(count);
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
                if direction_at == Some(index) {
                    self.course_reversed = !self.course_reversed;
                    return ShellEffect::None;
                }
                self.screen = Screen::Title;
                return ShellEffect::PickCourse(index);
            }
            Command::Left | Command::Right => {
                let index = self.course_index.min(total.saturating_sub(1));
                if direction_at == Some(index) {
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
}

fn title_rows(course: &str, trainer: &str, heart: &str, workout: &str) -> Vec<ShellRow> {
    vec![
        row("Start ride", ""),
        row("Ride together", ""),
        row("Course", course),
        row("Trainer", trainer),
        row("Heart rate", heart),
        row("Settings", ""),
        row("Workout", workout),
        row("Quit", ""),
        row("Progress", ""),
        row("Metrics", ""),
    ]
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
}

fn pause_row_kinds(net: &ShellNet) -> Vec<PauseRow> {
    let mut kinds = vec![
        PauseRow::Resume,
        PauseRow::Trainer,
        PauseRow::Heart,
        PauseRow::Settings,
    ];
    if net.in_group {
        kinds.push(PauseRow::Riders);
        if net.steam_invites {
            kinds.push(PauseRow::Invite);
        }
        kinds.push(PauseRow::LeaveGroup);
    }
    kinds.extend([
        PauseRow::EndRide,
        PauseRow::Progress,
        PauseRow::IntensityDown,
        PauseRow::IntensityUp,
        PauseRow::SkipWorkout,
    ]);
    kinds
}

fn pause_row_count(net: &ShellNet) -> usize {
    pause_row_kinds(net).len()
}

fn pause_rows(heart: &str, net: &ShellNet) -> Vec<ShellRow> {
    pause_row_kinds(net)
        .into_iter()
        .map(|kind| match kind {
            PauseRow::Resume => row("Resume", ""),
            PauseRow::Trainer => row("Trainer", ""),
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

fn metrics_route_label(route_id: &str) -> String {
    match route_id {
        "penguin_pass" => "Penguin Pass".to_owned(),
        "lonely_road" => "Lonely Road".to_owned(),
        "farmland" => "Farmland".to_owned(),
        "flat" => "Flat".to_owned(),
        "rolling" => "Rolling".to_owned(),
        "mountain" => "Mountain".to_owned(),
        "desert" => "Desert".to_owned(),
        "endless" => "Endless Road".to_owned(),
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
        "penguin_pass" => "Penguin Pass".to_owned(),
        "lonely_road" => "Lonely Road".to_owned(),
        _ if base.starts_with("endless-") => "Endless Road".to_owned(),
        _ if let Some(id) = base.strip_prefix("route:") => id.to_owned(),
        _ => {
            let parts: Vec<&str> = base.split('-').collect();
            if parts.len() >= 2 {
                let terrain = parts[0];
                if matches!(
                    terrain,
                    "desert" | "flat" | "rolling" | "mountain" | "farmland" | "alpine"
                ) {
                    let terrain_name = match terrain {
                        "desert" => "Desert",
                        "flat" => "Flat",
                        "rolling" => "Rolling",
                        "mountain" => "Mountain",
                        "farmland" => "Farmland",
                        "alpine" => "Alpine",
                        _ => terrain,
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

fn cap_metrics_rows(mut rows: Vec<ShellRow>) -> Vec<ShellRow> {
    if rows.len() > METRICS_ROW_CAP {
        rows.truncate(METRICS_ROW_CAP - 1);
        rows.push(row("More", "Some saved lines are not shown."));
    }
    rows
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
    use crate::menu::Snapshot;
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
            controller_status: String::new(),
            straps: Vec::new(),
            heart_line: String::new(),
            riders: Vec::new(),
            kits: Vec::new(),
            strava: crate::extras::StravaRow::Connect,
            in_group: false,
            steam_invites: false,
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
        let view = shell.view("Penguin Pass", "Not paired", "", &[], "", "");
        assert_eq!(view.rows[0].label, "Resume");
        assert_eq!(view.rows[4].label, "End ride");
        shell.handle(Command::Down, true, &snap(), &[]);
        shell.handle(Command::Down, true, &snap(), &[]);
        shell.handle(Command::Down, true, &snap(), &[]);
        shell.handle(Command::Down, true, &snap(), &[]);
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
        shell.title_index = 9;
        shell.handle(Command::Down, true, &snap(), &[]);
        assert_eq!(shell.title_index, 0);
        shell.title_index = 9;
        shell.handle(Command::Down, false, &snap(), &[]);
        assert_eq!(shell.title_index, 9);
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
        assert_eq!(view.rows[2].detail, "Penguin Pass");
        assert_eq!(view.rows[3].detail, "Searching");
    }

    #[test]
    fn a_pad_reaches_workout_progress_pause_and_the_summary() {
        let mut shell = Shell::new(false);
        shell.set_workouts(
            "Free ride",
            vec![row("Free ride", ""), row("Easy spin", "30 min")],
            vec![None, Some("easy".to_owned())],
        );
        for _ in 0..6 {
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
            ShellEffect::PickWorkout(Some(id)) if id == "easy"
        ));
        assert_eq!(shell.screen(), Screen::Title);
        assert_eq!(shell.title_index, 0);
        for _ in 0..6 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Workout);
        assert!(matches!(
            shell.handle(Command::Back, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Title);
        shell.title_index = 8;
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
        shell.pause_index = 5;
        shell.handle(Command::Accept, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Progress);
        shell.handle(Command::Back, true, &snap(), &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.pause_index = 6;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::WorkoutBias(-5)
        ));
        shell.pause_index = 7;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::WorkoutBias(5)
        ));
        shell.pause_index = 8;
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
        for _ in 0..5 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::None
        ));
        assert_eq!(shell.screen(), Screen::Settings);
        for _ in 0..21 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        let ShellEffect::Menu(Action::Apply(settings)) =
            shell.handle(Command::Right, true, &snap(), &[])
        else {
            panic!("time of day");
        };
        assert_eq!(settings.time_of_day, "auto");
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
        shell.handle(Command::Down, true, &snap(), &[]);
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
        assert_eq!(titled.rows[1].label, "Ride together");
        assert_eq!(titled.rows[2].label, "Course");
        assert_eq!(titled.rows[2].detail, "Penguin Pass (Reverse)");

        shell.handle(Command::Down, true, &snap(), &course_cards(8));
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
        let mut ids = vec![None];
        for index in 0..15 {
            rows.push(row(
                &format!("Workout {index}"),
                "45 min · 58 TSS · IF 0.88 · 540 kJ",
            ));
            ids.push(Some(format!("w{index}")));
        }
        shell.set_workouts("Free ride", rows, ids);
        for _ in 0..6 {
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
        assert!(view.rows[15].detail.contains("TSS"));
        assert!(view.rows[15].detail.contains("IF"));
        assert!(view.rows[15].detail.contains("kJ"));
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap(), &[]),
            ShellEffect::PickWorkout(Some(id)) if id == "w14"
        ));
    }

    #[test]
    fn title_ride_together_opens_the_hub() {
        let mut shell = Shell::new(false);
        let title = shell.view("", "", "", &[], "", "");
        assert_eq!(title.rows[1].label, "Ride together");
        shell.handle(Command::Down, true, &snap(), &[]);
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
        let solo = shell.view("", "", "", &[], "", "");
        assert_eq!(solo.detail, "The ride keeps going underneath.");
        assert_eq!(solo.rows.len(), 9);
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
        assert_eq!(grouped.rows[4].label, "Riders");
        assert_eq!(grouped.rows[5].label, "Invite");
        shell.set_net_riders(vec![row("Ada", "+12 m")]);
        shell.set_net(ShellNet {
            in_group: snap.in_group,
            steam_invites: snap.steam_invites,
        });
        for _ in 0..4 {
            shell.handle(Command::Down, true, &snap, &[]);
        }
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap, &[]),
            ShellEffect::OpenNetRiders
        ));
        assert_eq!(shell.screen(), Screen::NetRiders);
        shell.handle(Command::Back, true, &snap, &[]);
        assert_eq!(shell.screen(), Screen::Pause);
        shell.pause_index = 5;
        assert!(matches!(
            shell.handle(Command::Accept, true, &snap, &[]),
            ShellEffect::NetInvite
        ));
        shell.pause_index = 6;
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
            })
            .collect()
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
        };
        assert_eq!(course_card_facts(&card), "Endless · 420 m up · 6%");
        let mut shell = Shell::new(false);
        shell.screen = Screen::Course;
        let view = shell.view("", "", "", std::slice::from_ref(&card), "", "");
        assert_eq!(view.rows[0].detail, "Endless · 420 m up · 6%");
        assert_eq!(view.rows.len(), 1);
    }

    #[test]
    fn endless_course_picker_row_omits_direction() {
        let mut cards = course_cards(8);
        cards.push(CourseCard {
            name: "Endless Road".to_owned(),
            length_m: 10_000.0,
            ascent_m: 100.0,
            max_grade_pct: 5.0,
            profile: vec![],
            rerollable: true,
            endless: true,
        });
        let mut shell = Shell::new(false);
        shell.screen = Screen::Course;
        shell.course_index = 8;
        let view = shell.view("", "", "", &cards, "", "");
        assert_eq!(view.rows.len(), 9);
        assert!(view.rows.iter().all(|row| row.label != "Direction"));
    }

    #[test]
    fn title_metrics_opens_and_back_returns() {
        let mut shell = Shell::new(false);
        for _ in 0..9 {
            shell.handle(Command::Down, true, &snap(), &[]);
        }
        assert_eq!(shell.title_index, 9);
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
}
