use pp_session::CourseChoice;

use crate::cursor::{ListIndexMoveMode, move_list_index};
use crate::menu::{Action, Command, MenuState, Snapshot};

use super::rows::{
    GENERATOR_FIELDS, PauseRow, TitleRow, course_picker_row_count, generator_field_row,
    pause_detail, pause_row_count, pause_row_kinds, pause_rows, row,
};
use super::types::{
    CourseCard, Screen, ShellEffect, ShellNet, ShellRow, ShellView, WorkoutEntry, course_card_facts,
};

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

    /// Whether the pause menu shows workout intensity rows.
    #[must_use]
    pub fn workout_active(&self) -> bool {
        self.workout_active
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

    #[must_use]
    pub fn net_riders_rows(&self) -> &[ShellRow] {
        &self.net_riders
    }

    pub fn set_net_riders_index(&mut self, index: usize) {
        let last = self.net_riders.len().saturating_sub(1);
        self.net_riders_index = index.min(last);
    }

    /// Pause rows and the rider list while in a group ride.
    pub fn set_net(&mut self, net: ShellNet) {
        self.net = net;
    }

    /// Focus one pause row by index. For headless menu scripts.
    pub fn set_pause_index(&mut self, index: usize) {
        let last = pause_row_count(&self.net, self.workout_active).saturating_sub(1);
        self.pause_index = index.min(last);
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
pub(crate) fn list_view(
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

pub(crate) fn first_selectable(rows: &[ShellRow]) -> usize {
    rows.iter().position(|row| !row.header).unwrap_or(0)
}

pub(crate) fn next_selectable(rows: &[ShellRow], current: usize, down: bool, fresh: bool) -> usize {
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

pub(crate) fn move_focus(index: &mut usize, count: usize, down: bool, fresh: bool) {
    move_list_index(index, count, down, ListIndexMoveMode::WrapIfFresh(fresh));
}

#[cfg(test)]
#[path = "tests.rs"]
mod tests;
