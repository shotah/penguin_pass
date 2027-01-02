use pp_session::{CourseChoice, GeneratorField, generator_theme_label};

use crate::cursor::{ListIndexMoveMode, move_list_index};
use crate::menu::{Action, Command, MenuState, Snapshot};

use super::rows::{
    GENERATOR_BUILD_ROW, GENERATOR_CANCEL_ROW, GENERATOR_FIELDS, GENERATOR_PREVIEW_ROW, PauseRow,
    TitleEntry, TitleGroup, TitleRow, course_picker_catalog_index, course_picker_is_direction_row,
    course_picker_row_count, course_picker_view_index, disclosure_row, generator_field_row,
    indent_row, pause_detail, pause_row_count, pause_row_kinds, pause_rows, row,
    title_entry_for_label, visible_title_entries,
};
use super::types::{
    CourseCard, GeneratorPane, Screen, ShellEffect, ShellNet, ShellRow, ShellView, WorkoutEntry,
    course_card_facts,
};

/// The screen stack.
#[derive(Clone, Debug)]
pub struct Shell {
    screen: Screen,
    title_index: usize,
    /// Rider accordion on the title. Starts collapsed.
    title_rider_open: bool,
    /// Stats accordion on the title. Starts collapsed.
    title_stats_open: bool,
    /// Title destination that opened the current sub-screen, if any.
    title_return_row: Option<TitleRow>,
    pause_index: usize,
    summary_index: usize,
    course_index: usize,
    /// The loaded course is ridden backward. The direction row shows it.
    course_reversed: bool,
    /// Generator-card steppers replace the catalog list.
    course_generator_editing: bool,
    generator_draft: Option<CourseChoice>,
    generator_previewed: Option<CourseChoice>,
    generator_pending: Option<CourseChoice>,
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
    /// Status on the title **Cast to TV** row (Off, connecting, TV name, Error).
    cast_glance: String,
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
            title_rider_open: false,
            title_stats_open: false,
            title_return_row: None,
            pause_index: 0,
            summary_index: 0,
            course_index: 0,
            course_reversed: false,
            course_generator_editing: false,
            generator_draft: None,
            generator_previewed: None,
            generator_pending: None,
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
            cast_glance: "Off".to_owned(),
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

    /// Open trainer pairing from the title, as the **Trainer** row does.
    ///
    /// Used when a remembered trainer never appears. Back returns to that row.
    pub fn open_trainer_pairing(&mut self) -> ShellEffect {
        self.open_title_row(TitleRow::Trainer)
    }

    /// Move the highlight when the pointer is over a row.
    pub fn hover(&mut self, index: usize) {
        match self.screen {
            Screen::Title => {
                let last = self.title_visible_entries().len().saturating_sub(1);
                self.title_index = index.min(last);
                self.collapse_title_groups_outside_focus();
            }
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
        self.course_index = course_picker_view_index(index);
        self.course_reversed = reversed;
        self.course_generator_editing = false;
        self.generator_draft = None;
        self.generator_previewed = None;
        self.generator_pending = None;
        self.generator_catalog_index = 0;
    }

    /// Start editing the generator card with the catalog choice.
    pub fn open_generator_editor(&mut self, catalog_index: usize, choice: CourseChoice) {
        self.course_generator_editing = true;
        self.generator_catalog_index = catalog_index;
        self.generator_previewed = Some(choice.clone());
        self.generator_pending = None;
        self.generator_draft = Some(choice);
        self.course_index = 0;
    }

    pub(crate) fn close_generator_editor(&mut self) {
        self.course_generator_editing = false;
        self.generator_draft = None;
        self.generator_previewed = None;
        self.generator_pending = None;
        self.generator_catalog_index = 0;
    }

    /// Draft generator settings while the Random closed loop editor is open.
    #[must_use]
    pub fn generator_draft(&self) -> Option<&CourseChoice> {
        self.generator_draft.as_ref()
    }

    /// Whether the previewed route matches the draft shape (theme ignored).
    #[must_use]
    pub fn generator_preview_current(&self) -> bool {
        self.generator_draft_matches_previewed()
    }

    /// Preview build finished or failed. Clears pending; `Some(choice)` becomes
    /// the previewed route. No-op when the editor is closed.
    pub fn finish_generator_preview(&mut self, result: Option<CourseChoice>) {
        if !self.course_generator_editing {
            return;
        }
        self.generator_pending = None;
        if let Some(choice) = result {
            self.generator_previewed = Some(choice);
        }
    }

    /// Right-hand preview column for the generator editor.
    #[must_use]
    pub fn generator_pane(&self) -> Option<GeneratorPane> {
        let draft = self.generator_draft.as_ref()?;
        let mut description = draft.description();
        let (theme, distance_km) = match draft {
            CourseChoice::Generated {
                distance_km, theme, ..
            } => (generator_theme_label(theme), *distance_km),
            _ => return None,
        };
        let pending_meta = if self.generator_draft_matches_pending() {
            Some(format!("{theme} · {distance_km} km · Building preview…"))
        } else if self.generator_preview_current() {
            None
        } else {
            description.push_str(" Preview route shows the map, climbing, and grades.");
            Some(format!("{theme} · {distance_km} km · Not previewed"))
        };
        Some(GeneratorPane {
            heading: draft.label(),
            description,
            pending_meta,
        })
    }

    fn generator_draft_matches_previewed(&self) -> bool {
        match (&self.generator_draft, &self.generator_previewed) {
            (Some(draft), Some(previewed)) => previewed.same_generator_shape(draft),
            _ => false,
        }
    }

    fn generator_draft_matches_pending(&self) -> bool {
        match (&self.generator_draft, &self.generator_pending) {
            (Some(draft), Some(pending)) => pending.same_generator_shape(draft),
            _ => false,
        }
    }

    fn generator_preview_row_detail(&self) -> String {
        if self.generator_draft_matches_pending() {
            "Building…".to_owned()
        } else if self.generator_preview_current() {
            "Up to date".to_owned()
        } else {
            String::new()
        }
    }

    fn generator_editor_detail(&self, focused_row: usize) -> String {
        if focused_row < GENERATOR_PREVIEW_ROW {
            "Left and right adjust the row. Nothing is built until you preview or build.".to_owned()
        } else if focused_row == GENERATOR_PREVIEW_ROW {
            "Accept shows the map, climbing, and grades for these settings.".to_owned()
        } else if focused_row == GENERATOR_BUILD_ROW {
            "Accept builds this closed loop and returns to the title.".to_owned()
        } else {
            "Accept discards your changes and returns to the course list.".to_owned()
        }
    }

    fn cancel_generator_editor(&mut self) {
        let catalog = self.generator_catalog_index;
        self.close_generator_editor();
        self.course_index = course_picker_view_index(catalog);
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

    /// Glance on the title **Cast to TV** row.
    pub fn set_cast_glance(&mut self, glance: &str) {
        self.cast_glance = glance.to_owned();
    }

    /// Title glance from a live Cast snapshot (same strings as the settings row).
    pub fn set_cast_from_snapshot(&mut self, cast: &pp_session::CastSnapshot) {
        self.set_cast_glance(&crate::menu::cast_glance_value(cast));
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

    /// Expand the owning title group if needed and focus that visible label.
    /// Returns false when the label is missing.
    pub fn focus_title_label(&mut self, label: &str) -> bool {
        let Some(entry) = title_entry_for_label(label) else {
            return false;
        };
        if let TitleEntry::Row(row) = entry
            && let Some(group) = row.group()
        {
            self.set_title_group_open(group, true);
        }
        let Some(index) = self.title_visible_index(entry) else {
            return false;
        };
        self.title_index = index;
        true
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
        if self.settings_from_title {
            self.return_to_title();
        } else {
            self.screen = Screen::Pause;
        }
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
            if self.settings_from_title {
                self.return_to_title();
            } else {
                self.screen = Screen::Pause;
            }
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
                    rows.push(row("Preview route", &self.generator_preview_row_detail()));
                    rows.push(row("Build route", ""));
                    rows.push(row("Cancel", ""));
                    let focused = self.course_index.min(rows.len().saturating_sub(1));
                    list_view(
                        Screen::Course,
                        "Random closed loop",
                        &rows,
                        focused,
                        &self.generator_editor_detail(focused),
                    )
                } else {
                    let mut rows: Vec<ShellRow> = vec![row(
                        "Direction",
                        if self.course_reversed {
                            "Reverse"
                        } else {
                            "Forward"
                        },
                    )];
                    rows.extend(
                        courses
                            .iter()
                            .map(|card| row(&card.name, &course_card_facts(card))),
                    );
                    let focused = course_picker_catalog_index(self.course_index);
                    let detail = if courses.is_empty() {
                        "Building course…".to_owned()
                    } else if course_picker_is_direction_row(self.course_index) {
                        "Left, right, or accept flips direction for your next pick.".to_owned()
                    } else if focused
                        .and_then(|index| courses.get(index))
                        .is_some_and(|card| card.generator)
                    {
                        "Accept opens terrain, theme, distance, and seed. Open road and built-in loops start directly.".to_owned()
                    } else if focused
                        .and_then(|index| courses.get(index))
                        .is_some_and(|card| card.endless)
                    {
                        "Left or right makes a new route. Open road rides forward only. Accept starts it.".to_owned()
                    } else if focused
                        .and_then(|index| courses.get(index))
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
                "Free ride, FTP test, a plan, or a workout. Accept selects it for your next ride.",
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
        self.clamp_title_index();
        let count = self.title_visible_entries().len();
        match command {
            Command::Up => {
                move_focus(&mut self.title_index, count, false, fresh);
                self.collapse_title_groups_outside_focus();
            }
            Command::Down => {
                move_focus(&mut self.title_index, count, true, fresh);
                self.collapse_title_groups_outside_focus();
            }
            Command::Accept => {
                let Some(entry) = self.focused_title_entry() else {
                    return ShellEffect::None;
                };
                match entry {
                    TitleEntry::Group(group) => {
                        let open = !self.title_group_open(group);
                        self.set_title_group_open(group, open);
                    }
                    TitleEntry::Row(row) => return self.open_title_row(row),
                }
            }
            Command::Right => {
                if let Some(TitleEntry::Group(group)) = self.focused_title_entry() {
                    self.set_title_group_open(group, true);
                }
            }
            Command::Left => self.collapse_focused_title_group(),
            Command::Back => self.collapse_title_groups_from_back(),
        }
        ShellEffect::None
    }

    fn open_title_row(&mut self, row: TitleRow) -> ShellEffect {
        self.title_return_row = Some(row);
        match row {
            TitleRow::StartRide => {
                self.title_return_row = None;
                self.screen = Screen::Riding;
                ShellEffect::BeginRide
            }
            TitleRow::RideTogether => {
                self.title_return_row = None;
                ShellEffect::OpenTogether
            }
            TitleRow::Course => {
                self.screen = Screen::Course;
                ShellEffect::None
            }
            TitleRow::Trainer => {
                self.settings_from_title = true;
                self.screen = Screen::Settings;
                self.menu.open_pairing();
                ShellEffect::Menu(Action::Scan)
            }
            TitleRow::HeartRate => {
                self.settings_from_title = true;
                self.screen = Screen::Settings;
                self.menu.open_heart();
                ShellEffect::Menu(Action::OpenHeart)
            }
            TitleRow::CastTv => {
                self.settings_from_title = true;
                self.screen = Screen::Settings;
                self.menu.open_cast();
                ShellEffect::Menu(Action::OpenCast)
            }
            TitleRow::Settings => {
                self.settings_from_title = true;
                self.screen = Screen::Settings;
                self.menu.open_main();
                ShellEffect::None
            }
            TitleRow::Workout => {
                self.settings_from_title = true;
                self.workout_index = 0;
                self.screen = Screen::Workout;
                ShellEffect::None
            }
            TitleRow::RiderBike => {
                self.settings_from_title = true;
                self.rider_bike_index = 0;
                self.screen = Screen::RiderBike;
                ShellEffect::None
            }
            TitleRow::Quit => {
                self.screen = Screen::ConfirmQuit;
                self.confirm_index = 0;
                ShellEffect::None
            }
            TitleRow::Progress => {
                self.settings_from_title = true;
                self.progress_index = 0;
                self.screen = Screen::Progress;
                ShellEffect::None
            }
            TitleRow::Metrics => {
                self.settings_from_title = true;
                self.metrics_index = first_selectable(&self.metrics_rows);
                self.screen = Screen::Metrics;
                ShellEffect::None
            }
            TitleRow::Trends => {
                self.settings_from_title = true;
                self.trends_index = first_selectable(&self.trends_rows);
                self.screen = Screen::Trends;
                ShellEffect::None
            }
        }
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
                self.return_to_title();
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
        if !self.menu.open {
            if self.settings_from_title {
                self.return_to_title();
            } else {
                self.screen = Screen::Pause;
            }
        }
        ShellEffect::Menu(action)
    }

    fn confirm(&mut self, command: Command, end_ride: bool) -> ShellEffect {
        match command {
            Command::Left | Command::Right | Command::Up | Command::Down => {
                self.confirm_index = if self.confirm_index == 0 { 1 } else { 0 };
            }
            Command::Back => {
                if end_ride {
                    self.screen = Screen::Pause;
                } else {
                    self.return_to_title();
                }
                self.confirm_index = 0;
            }
            Command::Accept => {
                let yes = self.confirm_index == 1;
                self.confirm_index = 0;
                if !yes {
                    if end_ride {
                        self.screen = Screen::Pause;
                    } else {
                        self.return_to_title();
                    }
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
                if self.settings_from_title {
                    self.return_to_title();
                } else {
                    self.screen = Screen::Pause;
                }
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
                if self.settings_from_title {
                    self.return_to_title();
                } else {
                    self.screen = Screen::Pause;
                }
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
                if self.settings_from_title {
                    self.return_to_title();
                } else {
                    self.screen = Screen::Pause;
                }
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
                if self.settings_from_title {
                    self.return_to_title();
                } else {
                    self.screen = Screen::Pause;
                }
            }
            Command::Accept => {
                let index = self.workout_index.min(count - 1);
                let entry = self
                    .workout_entries
                    .get(index)
                    .cloned()
                    .unwrap_or(WorkoutEntry::FreeRide);
                self.screen = Screen::Title;
                self.title_return_row = None;
                self.title_index = 0;
                return match entry {
                    WorkoutEntry::FreeRide => ShellEffect::SelectWorkout(None),
                    WorkoutEntry::FtpTest => ShellEffect::StartFtpTest,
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
                self.reset_title_rail();
                self.screen = Screen::Title;
                return ShellEffect::BackToTitle;
            }
            Command::Accept => match self.summary_index {
                0 => {
                    self.screen = Screen::Riding;
                    return ShellEffect::RideAgain;
                }
                1 => {
                    self.reset_title_rail();
                    self.screen = Screen::Title;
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
        // `courses` is the catalog. Direction is always the first row.
        let total = course_picker_row_count(courses, false);
        if self.course_index >= total {
            self.course_index = total.saturating_sub(1);
        }
        match command {
            Command::Up => move_focus(&mut self.course_index, total, false, fresh),
            Command::Down => move_focus(&mut self.course_index, total, true, fresh),
            Command::Back => {
                self.return_to_title();
            }
            Command::Accept => {
                let index = self.course_index.min(total.saturating_sub(1));
                if course_picker_is_direction_row(index) {
                    self.course_reversed = !self.course_reversed;
                    return ShellEffect::None;
                }
                let Some(catalog) = course_picker_catalog_index(index) else {
                    return ShellEffect::None;
                };
                if courses.get(catalog).is_some_and(|card| card.generator) {
                    return ShellEffect::OpenGeneratorEditor(catalog);
                }
                self.return_to_title();
                return ShellEffect::PickCourse(catalog);
            }
            Command::Left | Command::Right => {
                let index = self.course_index.min(total.saturating_sub(1));
                if course_picker_is_direction_row(index) {
                    if fresh {
                        self.course_reversed = !self.course_reversed;
                    }
                    return ShellEffect::None;
                }
                let Some(catalog) = course_picker_catalog_index(index) else {
                    return ShellEffect::None;
                };
                if courses
                    .get(catalog)
                    .is_some_and(|card| card.rerollable && !card.generator)
                {
                    return ShellEffect::Reroll(catalog);
                }
            }
        }
        ShellEffect::None
    }

    fn generator_command(&mut self, command: Command, fresh: bool) -> ShellEffect {
        let total = course_picker_row_count(&[], true);
        if self.course_index >= total {
            self.course_index = total.saturating_sub(1);
        }
        match command {
            Command::Up => move_focus(&mut self.course_index, total, false, fresh),
            Command::Down => move_focus(&mut self.course_index, total, true, fresh),
            Command::Back => self.cancel_generator_editor(),
            Command::Accept => {
                let index = self.course_index.min(total.saturating_sub(1));
                self.course_index = index;
                if index == GENERATOR_PREVIEW_ROW {
                    if !self.generator_preview_current() && !self.generator_draft_matches_pending()
                    {
                        let draft = self.generator_draft.clone().expect("generator draft");
                        self.generator_pending = Some(draft.clone());
                        return ShellEffect::RefreshGenerator(draft);
                    }
                } else if index == GENERATOR_BUILD_ROW {
                    let catalog = self.generator_catalog_index;
                    let choice = self.generator_draft.clone().expect("generator draft");
                    self.close_generator_editor();
                    self.return_to_title();
                    return ShellEffect::CommitGenerator {
                        index: catalog,
                        choice,
                    };
                } else if index == GENERATOR_CANCEL_ROW {
                    self.cancel_generator_editor();
                }
            }
            Command::Left | Command::Right => {
                if self.course_index < GENERATOR_PREVIEW_ROW {
                    let field = GENERATOR_FIELDS[self.course_index];
                    let needs_fresh =
                        matches!(field, GeneratorField::Terrain | GeneratorField::Theme);
                    if needs_fresh && !fresh {
                        return ShellEffect::None;
                    }
                    let increase = command == Command::Right;
                    if let Some(draft) = self.generator_draft.as_mut() {
                        draft.step_generator_field(field, increase);
                    }
                }
            }
        }
        ShellEffect::None
    }

    fn title_rows(&self, course: &str, trainer: &str, heart: &str) -> Vec<ShellRow> {
        let rider_glance = format!("{} · {}", self.rider_name, self.kit_name);
        self.title_visible_entries()
            .into_iter()
            .map(|entry| match entry {
                TitleEntry::Group(TitleGroup::Rider) => {
                    disclosure_row("Rider", &rider_glance, self.title_rider_open)
                }
                TitleEntry::Group(TitleGroup::Stats) => {
                    disclosure_row("Stats", "", self.title_stats_open)
                }
                TitleEntry::Row(TitleRow::StartRide) => row("Start ride", ""),
                TitleEntry::Row(TitleRow::Course) => row("Course", course),
                TitleEntry::Row(TitleRow::Workout) => row("Workout", &self.workout_name),
                TitleEntry::Row(TitleRow::CastTv) => row("Cast to TV", &self.cast_glance),
                TitleEntry::Row(TitleRow::RiderBike) => indent_row("Rider & bike", &rider_glance),
                TitleEntry::Row(TitleRow::RideTogether) => row("Ride together", ""),
                TitleEntry::Row(TitleRow::Trainer) => row("Trainer", trainer),
                TitleEntry::Row(TitleRow::HeartRate) => row("Heart rate", heart),
                TitleEntry::Row(TitleRow::Progress) => indent_row("Progress", ""),
                TitleEntry::Row(TitleRow::Metrics) => indent_row("Metrics", ""),
                TitleEntry::Row(TitleRow::Trends) => indent_row("Trends", ""),
                TitleEntry::Row(TitleRow::Settings) => row("Settings", ""),
                TitleEntry::Row(TitleRow::Quit) => row("Quit", ""),
            })
            .collect()
    }

    fn title_visible_entries(&self) -> Vec<TitleEntry> {
        visible_title_entries(self.title_rider_open, self.title_stats_open)
    }

    fn title_group_open(&self, group: TitleGroup) -> bool {
        match group {
            TitleGroup::Rider => self.title_rider_open,
            TitleGroup::Stats => self.title_stats_open,
        }
    }

    fn set_title_group_open(&mut self, group: TitleGroup, open: bool) {
        match group {
            TitleGroup::Rider => self.title_rider_open = open,
            TitleGroup::Stats => self.title_stats_open = open,
        }
    }

    fn focused_title_entry(&self) -> Option<TitleEntry> {
        self.title_visible_entries().get(self.title_index).copied()
    }

    fn title_visible_index(&self, entry: TitleEntry) -> Option<usize> {
        self.title_visible_entries()
            .iter()
            .position(|&visible| visible == entry)
    }

    fn clamp_title_index(&mut self) {
        let last = self.title_visible_entries().len().saturating_sub(1);
        self.title_index = self.title_index.min(last);
    }

    fn collapse_title_groups_outside_focus(&mut self) {
        let Some(focused) = self.focused_title_entry() else {
            return;
        };
        for &group in TitleGroup::ALL {
            if self.title_group_open(group) && !focused.in_group(group) {
                self.set_title_group_open(group, false);
            }
        }
        if let Some(index) = self.title_visible_index(focused) {
            self.title_index = index;
        } else {
            self.clamp_title_index();
        }
    }

    fn collapse_focused_title_group(&mut self) {
        let Some(focused) = self.focused_title_entry() else {
            return;
        };
        let group = match focused {
            TitleEntry::Group(group) => group,
            TitleEntry::Row(row) => match row.group() {
                Some(group) => group,
                None => return,
            },
        };
        if !self.title_group_open(group) {
            return;
        }
        self.set_title_group_open(group, false);
        if let Some(index) = self.title_visible_index(TitleEntry::Group(group)) {
            self.title_index = index;
        }
    }

    fn collapse_title_groups_from_back(&mut self) {
        if !self.title_rider_open && !self.title_stats_open {
            return;
        }
        let land = match self.focused_title_entry() {
            Some(TitleEntry::Row(row)) => row
                .group()
                .map(TitleEntry::Group)
                .unwrap_or(TitleEntry::Row(row)),
            Some(entry) => entry,
            None => TitleEntry::Row(TitleRow::StartRide),
        };
        self.title_rider_open = false;
        self.title_stats_open = false;
        if let Some(index) = self.title_visible_index(land) {
            self.title_index = index;
        } else {
            self.clamp_title_index();
        }
    }

    fn return_to_title(&mut self) {
        self.screen = Screen::Title;
        if let Some(row) = self.title_return_row {
            if let Some(group) = row.group() {
                self.set_title_group_open(group, true);
            }
            if let Some(index) = self.title_visible_index(TitleEntry::Row(row)) {
                self.title_index = index;
            }
        } else {
            self.clamp_title_index();
        }
    }

    fn reset_title_rail(&mut self) {
        self.title_rider_open = false;
        self.title_stats_open = false;
        self.title_return_row = None;
        self.title_index = 0;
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
