use crate::cursor::{ListIndexMoveMode, move_list_index};

use pp_session::{CastPhase, CastQuality};

use super::display_name::{
    char_count, clean_display_name, cycle_symbol, insert_default, pop_char, replace_char,
};
use super::rows::{
    cast_device_label, cast_main_detail, cast_page_status_detail, cast_picker_devices,
    dashboard_detail, dashboard_qr, main_row_line, music_folder_detail, plain_disclosure,
    plain_headers, signal, stepped, toggle_cast_quality, toggled,
};
use super::types::{
    AccordionFocus, Action, Command, Device, MAIN_ROW_COUNT, MainRow, MenuView, Page, SECTIONS,
    Snapshot, accordion_display_count, accordion_focus_at_display, accordion_header_display,
    accordion_header_section, accordion_row_at_display, accordion_row_display, section_index,
};

/// The overlay's memory.
#[derive(Clone, Debug)]
pub struct MenuState {
    /// Whether the overlay is showing.
    pub open: bool,
    pub(crate) page: Page,
    pub(crate) index: usize,
    /// Open accordion section on Settings, if any.
    expanded_section: Option<usize>,
    /// Focus on a section header instead of [`Self::index`].
    header_focus: Option<usize>,
    selected_id: String,
    /// Shown when a save fails. The game sets this.
    pub save_error: String,
    /// Pairing or Heart was opened from Title or Pause, so Back closes the menu.
    direct_subpage: bool,
    display_name_editing: bool,
    display_name_draft: String,
    display_name_cursor: usize,
}

impl Default for MenuState {
    fn default() -> Self {
        Self {
            open: false,
            page: Page::Main,
            index: 0,
            expanded_section: None,
            header_focus: None,
            selected_id: String::new(),
            save_error: String::new(),
            direct_subpage: false,
            display_name_editing: false,
            display_name_draft: String::new(),
            display_name_cursor: 0,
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
        self.expanded_section = Some(0);
        self.header_focus = None;
        self.direct_subpage = false;
    }

    /// Land on a settings row, clearing header focus and expanding its section.
    pub fn focus_main_row(&mut self, row: MainRow) {
        self.header_focus = None;
        self.index = row.index();
        self.expanded_section = Some(section_index(row));
    }

    /// Open the heart-rate list from Title or Pause. Back closes the menu.
    pub fn open_heart(&mut self) {
        self.open = true;
        self.page = Page::Heart;
        self.index = 0;
        self.selected_id.clear();
        self.direct_subpage = true;
    }

    /// Open the Cast page from the title. Back closes the menu.
    pub fn open_cast(&mut self) {
        self.open = true;
        self.page = Page::Cast;
        self.index = 0;
        self.direct_subpage = true;
    }

    /// Move the highlight. A mouse hover passes a display line.
    ///
    /// On the main page, headers and rows in the open section accept hover.
    pub fn hover(&mut self, display_index: usize) {
        if !self.open {
            return;
        }
        if self.page == Page::Main {
            self.apply_main_display_focus(display_index);
        } else {
            self.index = display_index;
        }
    }

    /// Handle a click on a main-page display line.
    /// Header: expand or collapse like Accept, keep focus on the header; return true.
    /// Row: focus that row, return false (caller Accepts as today).
    /// Other pages: return false and leave hover/accept to the existing path.
    pub fn click_main_display(&mut self, display_index: usize) -> bool {
        if !self.open || self.page != Page::Main {
            return false;
        }
        let expanded = self.expanded_section;
        if let Some(section) = accordion_header_section(display_index, expanded) {
            self.header_focus = Some(section);
            self.toggle_header_expand(section);
            return true;
        }
        if let Some(row) = accordion_row_at_display(display_index, expanded) {
            self.header_focus = None;
            self.index = row.index();
            self.expanded_section = Some(section_index(row));
        }
        false
    }

    /// Display lines for the main page accordion: every section header, plus
    /// the rows of the section that contains the focused [`MainRow`].
    /// Other pages depend on the snapshot, so this returns 0 there.
    #[must_use]
    pub fn display_row_count(&self) -> usize {
        if self.page == Page::Main {
            accordion_display_count(self.expanded_section)
        } else {
            0
        }
    }

    /// Hide the overlay.
    pub fn close(&mut self) {
        self.open = false;
        self.cancel_display_name_edit();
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
        };
        self.sync_pairing_cursor(snap);
        action
    }

    /// Text for the current page. Pairing may move the cursor to follow a device.
    pub fn view(&mut self, snap: &Snapshot) -> MenuView {
        if self.page == Page::Main {
            self.sync_main_expand_from_row_focus();
        }
        match self.page {
            Page::Main => self.main_view(snap),
            Page::Pairing => self.pairing_view(snap),
            Page::Heart => self.heart_view(snap),
            Page::Cast => self.cast_view(snap),
        }
    }

    fn main_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        if self.display_name_editing
            && MainRow::from_index(self.index) != Some(MainRow::DisplayName)
            && let Some(action) = self.commit_display_name_edit(snap)
        {
            return action;
        }
        match command {
            Command::Up => {
                if self.display_name_editing
                    && MainRow::from_index(self.index) == Some(MainRow::DisplayName)
                {
                    self.display_name_cycle(true);
                    return Action::None;
                }
                if let Some(action) = self.commit_display_name_edit(snap) {
                    return action;
                }
                self.move_main_display(false);
            }
            Command::Down => {
                if self.display_name_editing
                    && MainRow::from_index(self.index) == Some(MainRow::DisplayName)
                {
                    self.display_name_cycle(false);
                    return Action::None;
                }
                if let Some(action) = self.commit_display_name_edit(snap) {
                    return action;
                }
                self.move_main_display(true);
            }
            Command::Back => {
                if self.display_name_editing {
                    self.cancel_display_name_edit();
                    return Action::None;
                }
                self.close();
            }
            Command::Accept => {
                if let Some(section) = self.header_focus {
                    self.toggle_header_expand(section);
                    return Action::None;
                }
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
                    | MainRow::Taa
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
                    MainRow::DisplayName => {
                        if self.display_name_editing {
                            return self.commit_display_name_edit(snap).unwrap_or(Action::None);
                        }
                        self.begin_display_name_edit(&snap.settings.display_name);
                        return Action::None;
                    }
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
                    | MainRow::WheelCircumference
                    | MainRow::CastDelay
                    | MainRow::RiderWeight
                    | MainRow::BikeWeight
                    | MainRow::Ftp
                    | MainRow::ViewDistance
                    | MainRow::Msaa
                    | MainRow::Scale3d
                    | MainRow::MusicVolume
                    | MainRow::AmbientVolume
                    | MainRow::EffectsVolume
                    | MainRow::AnnouncerVolume
                    | MainRow::TimeOfDay
                    | MainRow::Weather
                    | MainRow::BotsCount
                    | MainRow::BotPower
                    | MainRow::RestingHr
                    | MainRow::MaxHr
                    | MainRow::ThresholdHr => {}
                }
            }
            Command::Left | Command::Right => {
                if let Some(section) = self.header_focus {
                    if matches!(command, Command::Right) {
                        self.expanded_section = Some(section);
                    }
                    return Action::None;
                }
                if self.display_name_editing
                    && MainRow::from_index(self.index) == Some(MainRow::DisplayName)
                {
                    self.display_name_move_cursor(command == Command::Right);
                    return Action::None;
                }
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

    /// Up/Down clamp and Back for device-list subpages (`Pairing`, `Heart`).
    /// Returns `None` when the caller should handle `Accept`.
    fn device_list_nav(
        &mut self,
        command: Command,
        row_count: usize,
        return_row: MainRow,
    ) -> Option<Action> {
        match command {
            Command::Up => {
                move_list_index(&mut self.index, row_count, false, ListIndexMoveMode::Clamp);
                Some(Action::None)
            }
            Command::Down => {
                move_list_index(&mut self.index, row_count, true, ListIndexMoveMode::Clamp);
                Some(Action::None)
            }
            Command::Back => {
                self.leave_subpage(return_row);
                Some(Action::None)
            }
            Command::Left | Command::Right => Some(Action::None),
            Command::Accept => None,
        }
    }

    fn pairing_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let devices = rank(&snap.devices);
        let count = devices.len() + 1;
        let action = if let Some(action) = self.device_list_nav(command, count, MainRow::Trainer) {
            action
        } else if self.index >= devices.len() {
            Action::Disconnect
        } else {
            let id = devices[self.index].id.clone();
            self.selected_id = id.clone();
            Action::Connect(id)
        };
        if let Some(device) = devices.get(self.index) {
            self.selected_id = device.id.clone();
        } else {
            self.selected_id.clear();
        }
        action
    }

    fn heart_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let count = snap.straps.len() + 2;
        if let Some(action) = self.device_list_nav(command, count, MainRow::HeartRate) {
            return action;
        }
        if self.index == snap.straps.len() {
            Action::RetryHeart
        } else if self.index > snap.straps.len() {
            Action::ForgetHeart
        } else {
            Action::ConnectHeart(snap.straps[self.index].id.clone())
        }
    }

    fn cast_command(&mut self, command: Command, snap: &Snapshot) -> Action {
        let devices = cast_picker_devices(&snap.cast);
        let device_rows = devices.len();
        let count = 2 + device_rows;
        match command {
            Command::Up => move_list_index(&mut self.index, count, false, ListIndexMoveMode::Clamp),
            Command::Down => {
                move_list_index(&mut self.index, count, true, ListIndexMoveMode::Clamp)
            }
            Command::Back => {
                self.leave_subpage(MainRow::CastTv);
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
                    if matches!(snap.cast.phase, CastPhase::Error(_)) {
                        return Action::ResetCast;
                    }
                    return Action::ScanCast;
                }
                row => {
                    if let Some(device) = devices.get(row - 2) {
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
        let devices = cast_picker_devices(&snap.cast);
        let action_row = if matches!(
            snap.cast.phase,
            CastPhase::Connecting { .. } | CastPhase::Casting { .. }
        ) {
            "Stop casting".to_owned()
        } else if matches!(snap.cast.phase, CastPhase::Error(_)) {
            "Reset Cast".to_owned()
        } else {
            "Scan for TVs".to_owned()
        };
        let mut lines = vec![format!("Cast quality    {}", quality.label()), action_row];
        for device in &devices {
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
        } else if index == 1 && matches!(snap.cast.phase, CastPhase::Error(_)) {
            (
                "Stop the failed session, search again, and reconnect the last TV.".to_owned(),
                false,
            )
        } else if index >= 2 {
            let device = &devices[index - 2];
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
            disclosure: plain_disclosure(lines.len()),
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
        lines.push("Try again".to_owned());
        bars.push(None);
        lines.push("Forget this strap".to_owned());
        bars.push(None);
        let index = self.index.min(lines.len().saturating_sub(1));
        self.index = index;
        MenuView {
            title: "Heart rate".to_owned(),
            headers: plain_headers(lines.len()),
            disclosure: plain_disclosure(lines.len()),
            lines,
            detail: snap.heart_line.clone(),
            selected: index,
            bars,
            warn: snap.heart_line.to_ascii_lowercase().contains("fail"),
            dashboard_qr: None,
        }
    }

    fn leave_subpage(&mut self, return_row: MainRow) {
        if self.direct_subpage {
            self.direct_subpage = false;
            self.close();
        } else {
            self.page = Page::Main;
            self.index = return_row.index();
            self.header_focus = None;
            self.expanded_section = Some(section_index(return_row));
        }
    }

    fn sync_main_expand_from_row_focus(&mut self) {
        if self.header_focus.is_none()
            && let Some(row) = MainRow::from_index(self.index)
        {
            self.expanded_section = Some(section_index(row));
        }
    }

    fn current_main_display_index(&self) -> usize {
        if let Some(section) = self.header_focus {
            accordion_header_display(section, self.expanded_section)
        } else if let Some(row) = MainRow::from_index(self.index) {
            accordion_row_display(row, self.expanded_section).unwrap_or_else(|| {
                accordion_header_display(section_index(row), self.expanded_section)
            })
        } else {
            0
        }
    }

    fn apply_main_display_focus(&mut self, display_index: usize) {
        let Some(focus) = accordion_focus_at_display(display_index, self.expanded_section) else {
            return;
        };
        match focus {
            AccordionFocus::Header(section) => {
                if self.expanded_section != Some(section) {
                    self.expanded_section = None;
                }
                self.header_focus = Some(section);
            }
            AccordionFocus::Row(row) => {
                self.header_focus = None;
                self.index = row.index();
                self.expanded_section = Some(section_index(row));
            }
        }
    }

    fn move_main_display(&mut self, down: bool) {
        self.sync_main_expand_from_row_focus();
        let count = accordion_display_count(self.expanded_section);
        let mut display = self.current_main_display_index();
        move_list_index(&mut display, count, down, ListIndexMoveMode::Clamp);
        self.apply_main_display_focus(display);
    }

    fn toggle_header_expand(&mut self, section: usize) {
        if self.expanded_section == Some(section) {
            self.expanded_section = None;
        } else {
            self.expanded_section = Some(section);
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
        let focus_row = if self.header_focus.is_some() {
            None
        } else {
            MainRow::from_index(focus)
        };
        let expanded = self.expanded_section;
        let display_name_edit = self
            .display_name_editing
            .then_some((self.display_name_draft.as_str(), self.display_name_cursor));
        let line_count = accordion_display_count(expanded);
        let mut lines = Vec::with_capacity(line_count);
        let mut headers = Vec::with_capacity(line_count);
        let mut disclosure = Vec::with_capacity(line_count);
        let mut selected = if let Some(section) = self.header_focus {
            accordion_header_display(section, expanded)
        } else if let Some(row) = focus_row {
            accordion_row_display(row, expanded).unwrap_or(0)
        } else {
            0
        };
        for (section, (title, rows)) in SECTIONS.iter().enumerate() {
            lines.push((*title).to_owned());
            headers.push(true);
            disclosure.push(Some(expanded == Some(section)));
            if expanded == Some(section) {
                for row in *rows {
                    if Some(*row) == focus_row {
                        selected = lines.len();
                    }
                    let name_edit = if *row == MainRow::DisplayName {
                        display_name_edit
                    } else {
                        None
                    };
                    lines.push(main_row_line(*row, snap, name_edit));
                    headers.push(false);
                    disclosure.push(None);
                }
            }
        }
        let (cast_warn, cast_detail) = cast_main_detail(&snap.cast);
        let detail = if !self.save_error.is_empty() {
            self.save_error.clone()
        } else {
            match focus_row {
                Some(MainRow::TrainerDifficulty) => "How much of the hill the trainer makes you feel. On-screen speed always uses the real hill.".to_owned(),
                Some(MainRow::WheelCircumference) => "Meters per CSC wheel revolution for trainer speed and distance. HUD kilometres still follow the course.".to_owned(),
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
                Some(MainRow::Taa) => {
                    "Temporal anti-aliasing. Forward+ only; the Mobile renderer ignores it."
                        .to_owned()
                }
                Some(MainRow::Msaa) => {
                    "Multisample anti-aliasing. Higher costs more GPU.".to_owned()
                }
                Some(MainRow::Scale3d) => {
                    "Native keeps 3D at full resolution so TAA still works. Other presets undersample the 3D view. Forward+ uses FSR 2.2; Mobile uses bilinear. The HUD stays native.".to_owned()
                }
                Some(MainRow::TimeOfDay) => "A live day and night cycle, or hold at day, dawn, sunset, or night.".to_owned(),
                Some(MainRow::Weather) => {
                    "Sunny, drifting weather, light to heavy clouds, rain, snow, or fog.".to_owned()
                }
                Some(MainRow::BotsCount) => "Computer riders on the road. Off, or a small group.".to_owned(),
                Some(MainRow::BotRiders) => {
                    "Classic keeps computer riders grounded. All mixes in Penguin, Goblin, Orc, Yeti, and Cyber-Rider.".to_owned()
                }
                Some(MainRow::BotPower) => {
                    "Shifts every computer rider up or down. Default is 50%. 100% matches the pack to your FTP. Some stay faster, some slower.".to_owned()
                }
                Some(MainRow::Strava) => "Open Strava in the browser, or disconnect.".to_owned(),
                Some(MainRow::StravaAutoUpload) => "Send a saved ride when Strava is connected.".to_owned(),
                Some(MainRow::RestingHr) => "Resting HR feeds Karvonen heart-rate reserve when threshold HR is not set. Left and right change it. Auto leaves it unset.".to_owned(),
                Some(MainRow::MaxHr) => "Max HR sets percent-of-max zones when threshold and resting are not both set. Auto uses your highest sustained HR from rides.".to_owned(),
                Some(MainRow::ThresholdHr) => "Threshold HR overrides Karvonen and max HR for zone boundaries. Auto leaves it unset.".to_owned(),
                Some(MainRow::CastTv) => cast_detail,
                Some(MainRow::CastDelay) => "Leave Off for real-time mirroring. Increase only if hills feel early.".to_owned(),
                Some(MainRow::DisplayName) if self.display_name_editing => {
                    "Left and right move the cursor. Up and down change letters. Accept saves. Back cancels.".to_owned()
                }
                Some(MainRow::DisplayName) => {
                    "Name shown to other riders in a group. Leave blank to appear as Rider.".to_owned()
                }
                _ => String::new(),
            }
        };
        let warn = matches!(focus_row, Some(MainRow::CastTv)) && cast_warn;
        MenuView {
            title: "Settings".to_owned(),
            lines,
            headers,
            disclosure,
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
            disclosure: plain_disclosure(lines.len()),
            lines,
            detail,
            selected: index,
            bars,
            warn: failed,
            dashboard_qr: None,
        }
    }

    fn begin_display_name_edit(&mut self, current: &str) {
        self.display_name_editing = true;
        self.display_name_draft = current.to_owned();
        self.display_name_cursor = char_count(&self.display_name_draft);
    }

    fn cancel_display_name_edit(&mut self) {
        self.display_name_editing = false;
        self.display_name_draft.clear();
        self.display_name_cursor = 0;
    }

    fn commit_display_name_edit(&mut self, snap: &Snapshot) -> Option<Action> {
        if !self.display_name_editing {
            return None;
        }
        let mut settings = snap.settings.clone();
        settings.display_name = clean_display_name(&self.display_name_draft);
        self.cancel_display_name_edit();
        Some(Action::Apply(settings))
    }

    fn display_name_move_cursor(&mut self, forward: bool) {
        let len = char_count(&self.display_name_draft);
        if self.display_name_cursor > len {
            self.display_name_cursor = len;
        }
        if forward {
            if self.display_name_cursor < len {
                self.display_name_cursor += 1;
            }
        } else {
            self.display_name_cursor = self.display_name_cursor.saturating_sub(1);
        }
    }

    fn display_name_cycle(&mut self, up: bool) {
        let len = char_count(&self.display_name_draft);
        if self.display_name_cursor > len {
            self.display_name_cursor = len;
        }
        if self.display_name_cursor >= len {
            if up {
                insert_default(&mut self.display_name_draft);
                self.display_name_cursor = len;
            } else if !self.display_name_draft.is_empty() {
                pop_char(&mut self.display_name_draft);
                let len = char_count(&self.display_name_draft);
                self.display_name_cursor = len.saturating_sub(1);
            }
            return;
        }
        let index = self.display_name_cursor;
        let current = self.display_name_draft.chars().nth(index).unwrap_or('A');
        self.display_name_draft =
            replace_char(&self.display_name_draft, index, cycle_symbol(current, up));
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
