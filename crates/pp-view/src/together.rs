//! Ride-together menus and the HUD strings for other riders.
//!
//! The title screen opens ride together through [`crate::shell::ShellEffect::OpenTogether`].
//! [`Together`] decides the
//! rows and what a press should do. Godot draws [`TogetherView`] and performs
//! [`TogetherEffect`]. There are no `Gd` handles and no network types. The
//! caller passes plain lists and a [`LobbyModel`].
//!
//! Accept on Host, Ride now, a friend, a listed ride, or an address stays on
//! the current screen. The lobby appears when the caller uses
//! [`Together::set_lobby`]. Until then the hub keeps its rows.
//!
//! Back on the lobby emits [`TogetherEffect::Leave`] for the host and for a
//! client, and the lobby stays up until the caller closes it. There is no row
//! that ends the ride for everyone.
//!
//! The course row is display only. Fish, powerups, and trainers-only show the
//! bools on the model. A race that wants them off says so in `set_lobby`.
//!
//! Bots run from 0 to [`MAX_BOTS`]. Riders and bots share 24 draw slots.
//! Humans keep the rest, so this screen stops at 8 instead of counting free
//! slots.
//!
//! The address line starts at `127.0.0.1`. Left and right move the cursor,
//! including one step past the last character. Up and down cycle
//! `0-9`, `.`, and `:`. Up on that extra step inserts `0`. Down there deletes
//! the last character and then sits on the new last character, so a held key
//! does not clear the line.

use crate::format::{MISSING, format_power_w};
use crate::menu::{Command, RiderOption};
use pp_session::{
    RideState, Rules, TogetherResult, TogetherStatus, Visibility as SessionVisibility,
};

/// Most bots the lobby row will set.
///
/// Riders and bots share 24 draw slots. Humans keep the rest, so the row
/// stops at 8 instead of counting the free slots.
pub const MAX_BOTS: u8 = 8;
/// Fewest laps a race row will set.
pub const MIN_LAPS: u8 = 1;
/// Most laps a race row will set.
pub const MAX_LAPS: u8 = 20;

const STEAM_DOWN_DETAIL: &str =
    "Steam is not running. You can still host on this network or join an address.";
const ADDRESS_ERROR: &str = "Enter an address like 192.168.1.20 or 192.168.1.20:7979.";
const DEFAULT_ADDRESS: &str = "127.0.0.1";
/// Default UDP port for host-on-this-network (`docs/multiplayer.md`).
pub const DEFAULT_NET_PORT: u16 = 7979;
/// `255.255.255.255:65535`.
const MAX_ADDRESS_CHARS: usize = 21;
const SYMBOLS: [char; 12] = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '.', ':'];
const YEAR_S: f64 = 60.0 * 60.0 * 24.0 * 365.0;

/// What this process can use for a shared ride.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct NetCaps {
    /// The Steam client is running for this player.
    ///
    /// False means the client is absent. Friends, Find a ride, and Ride now
    /// need it. The host row then reads "Host on this network" when direct
    /// connect is on.
    pub steam: bool,
    /// Host and join by address are available.
    ///
    /// True on Steam builds as well as on builds without Steam.
    pub direct: bool,
}

/// Which ride-together screen is up.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    /// Host, friends, find, ride now, and join by address.
    Hub,
    /// Friends who are already riding.
    Friends,
    /// Open rides from the lobby list.
    Find,
    /// D-pad entry of an IPv4 address.
    Address,
    /// The start line, once the caller has a roster.
    Lobby,
}

/// Group ride or race.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// No finish line.
    Ride,
    /// A set number of laps, then a finish.
    Race,
}

/// Who can find and join a Steam lobby.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Visibility {
    /// Invited riders only.
    Invite,
    /// Friends, plus anyone invited. Hidden from the public list.
    Friends,
    /// Anyone. The ride shows up in Find a ride.
    Open,
}

/// One person on the start line.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LobbyRider {
    /// Name in the list.
    pub name: String,
    /// This machine's rider. The detail reads `you`.
    pub local: bool,
    /// False when their power is the keyboard.
    ///
    /// A remote rider then reads `keyboard`. The local rider still reads `you`.
    pub real_trainer: bool,
    /// Kit display name shown in the lobby row detail.
    pub kit_name: String,
}

/// Roster and rules the lobby shows. The screen does not fill these in.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LobbyModel {
    /// This machine is the lobby owner.
    pub local_is_host: bool,
    /// Riders are still on the line. Start is shown only then, and only for the host.
    pub gathering: bool,
    /// Group ride or race.
    pub mode: Mode,
    /// Steam lobby visibility. Ignored on screen when Steam is absent.
    pub visibility: Visibility,
    /// Race length. The row only appears in a race, and edits stay in 1..=20.
    pub laps: u8,
    /// Pace riders. Edits stay in 0..=[`MAX_BOTS`].
    pub bots: u8,
    /// Fish on the course. The host toggles it.
    pub fish: bool,
    /// Powerups on the course. The host toggles them.
    pub powerups: bool,
    /// Refuse keyboard riders. Shown for a race and for a group ride.
    pub trainers_only: bool,
    /// Course label. Display only.
    pub course: String,
    /// People on the line, in row order.
    pub riders: Vec<LobbyRider>,
    /// This rider's kit id. Left and right on Jersey cycle [`Self::kits`].
    pub local_kit_id: String,
    /// Kits any rider may pick. Usually twelve entries.
    pub kits: Vec<RiderOption>,
}

/// One open ride in Find a ride.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ListedRide {
    /// Course name. It is the row label.
    pub course: String,
    /// Group ride or race.
    pub mode: Mode,
    /// Humans already in the lobby.
    pub riders: u32,
    /// Lobby cap shown after the slash, such as 16 in `4/16`.
    pub capacity: u32,
}

/// One line in the ride-together list.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Row {
    /// Left label.
    pub label: String,
    /// Right-hand detail. Empty when the row is a plain action.
    pub detail: String,
}

/// What to draw for the ride-together flow.
#[derive(Clone, Debug, PartialEq, Eq)]
#[must_use]
pub struct TogetherView {
    /// Which screen is up.
    pub page: Page,
    /// Screen title.
    pub title: String,
    /// Rows, top to bottom.
    pub rows: Vec<Row>,
    /// Focused row. Zero when the list is empty.
    pub selected: usize,
    /// Line under the rows.
    pub detail: String,
    /// Cursor into the address line. `None` except on the address screen.
    ///
    /// The index counts characters of the address row's label. Equal to that
    /// length, the caret sits after the last character.
    pub cursor: Option<usize>,
}

/// What the game should do after a press.
#[derive(Clone, Debug, PartialEq, Eq)]
#[must_use]
pub enum TogetherEffect {
    /// The screen changed on its own, or the press did nothing.
    None,
    /// Leave ride together.
    Close,
    /// Create a ride and wait on the start line.
    ///
    /// The hub stays up until [`Together::set_lobby`]. On Steam the row reads
    /// "Host a ride". Without Steam it reads "Host on this network".
    Host,
    /// Take the best open ride, or host an open one when the list is empty.
    ///
    /// The screen stays on the hub. The caller picks the ride.
    RideNow,
    /// Join the friend at this index in the last [`Together::set_friends`] list.
    ///
    /// The friends screen stays up until [`Together::set_lobby`].
    JoinFriend(usize),
    /// Join the ride at this index in the last [`Together::set_rides`] list.
    ///
    /// Find a ride stays up until [`Together::set_lobby`].
    JoinListed(usize),
    /// Join this IPv4 address. The port may be absent.
    ///
    /// The address screen stays up until [`Together::set_lobby`].
    JoinAddress(String),
    /// Host starts the countdown. The row stays until gathering is false.
    Start,
    /// Open the invite UI. Steam only.
    Invite,
    /// Leave the group. Back on the lobby uses this too.
    ///
    /// The lobby stays up until the caller closes it.
    Leave,
    /// Host chose a mode. The value is already on screen.
    SetMode(Mode),
    /// Host chose a Steam visibility. The value is already on screen.
    SetVisibility(Visibility),
    /// Host chose a lap count, from 1 to 20.
    SetLaps(u8),
    /// Host chose a bot count, from 0 to [`MAX_BOTS`].
    SetBots(u8),
    /// Host flipped fish. The bool is the new value.
    SetFish(bool),
    /// Host flipped powerups. The bool is the new value.
    SetPowerups(bool),
    /// Host flipped trainers-only. The bool is the new value.
    SetTrainersOnly(bool),
    /// Host drops this rider. The index is into [`LobbyModel::riders`].
    ///
    /// The row stays until the next [`Together::set_lobby`].
    RemoveRider(usize),
    /// Any rider picked a kit. The id is already on screen.
    SetJersey(String),
}

/// One remote rider, on that rider's own odometer.
#[derive(Clone, Debug, PartialEq)]
pub struct NearbyInput {
    /// Remote rider's name.
    pub name: String,
    /// Distance on that rider's odometer, in metres.
    pub distance_m: f64,
    /// No fresh sample. Still eligible for the list.
    pub stale: bool,
}

/// One pause-menu row: signed gap on the local odometer after lap wrap.
#[derive(Clone, Debug, PartialEq)]
pub struct RosterGapLine {
    /// Rider name.
    pub name: String,
    /// Metres ahead is positive, behind is negative.
    pub gap_m: f64,
    /// Stale sample. The detail adds `weak`.
    pub stale: bool,
}

/// World name tag for a human rider.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct HumanNameTag {
    /// Name, with a `keyboard` marker when power is not from a trainer.
    pub text: String,
    /// Draw dimmed when the network sample is old.
    pub stale: bool,
}

/// One race results row for the summary table.
#[derive(Clone, Debug, PartialEq)]
pub struct RaceResultEntry {
    /// Finisher name.
    pub name: String,
    /// Finish time on this machine's clock. `None` is a dropout.
    pub elapsed_s: Option<f64>,
    /// Average power when known.
    pub avg_power_w: Option<u16>,
    /// This machine's rider.
    pub local: bool,
}

/// One HUD line for another rider inside the nearby window.
#[derive(Clone, Debug, PartialEq)]
pub struct NearbyLine {
    /// Index into the rider slice [`nearby`] picked this line from.
    pub peer_index: usize,
    /// Remote rider's name.
    pub name: String,
    /// The adjusted distance is greater than the local rider's.
    pub ahead: bool,
    /// Absolute gap in metres after the lap adjustment.
    pub gap_m: f64,
    /// The sample is old. The line is still shown.
    pub stale: bool,
}

/// A sentence for the toast queue.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum NetNotice {
    /// `{name} joined`.
    Joined,
    /// `Joined the ride`. The name is ignored.
    JoinedRide,
    /// `The host lost connection`. The name is ignored.
    HostLost,
    /// `{name} left`.
    Left,
    /// `{name} lost connection`.
    Lost,
    /// `{name} is the host`.
    NewHost,
    /// `Starting in {seconds} s`. The name is ignored.
    Countdown {
        /// Whole seconds remaining.
        seconds: u32,
    },
    /// `{name} finished`.
    Finished,
    /// `Riding solo`. The name is ignored.
    RidingSolo,
    /// The refusal text, unchanged. The name is ignored.
    Refused(String),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum HubAction {
    Host,
    Friends,
    Find,
    RideNow,
    Address,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum LobbyItem {
    Rider(usize),
    Jersey,
    Course,
    Mode,
    Visibility,
    Laps,
    Bots,
    Fish,
    Powerups,
    Trainers,
    Invite,
    Start,
    Leave,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Switch {
    Fish,
    Powerups,
    Trainers,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RangeField {
    Laps,
    Bots,
}

struct Body {
    rows: Vec<Row>,
    detail: String,
    cursor: Option<usize>,
    index: usize,
}

/// The ride-together state machine.
#[derive(Debug)]
pub struct Together {
    caps: NetCaps,
    screen: Page,
    hub_index: usize,
    friends: Vec<String>,
    friend_index: usize,
    rides: Vec<ListedRide>,
    ride_index: usize,
    address: String,
    address_cursor: usize,
    address_error: bool,
    lobby: Option<LobbyModel>,
    lobby_index: usize,
}

impl Together {
    /// Hub for this build. Nothing is loaded yet.
    #[must_use]
    pub fn new(caps: NetCaps) -> Self {
        Self {
            caps,
            screen: Page::Hub,
            hub_index: 0,
            friends: Vec::new(),
            friend_index: 0,
            rides: Vec::new(),
            ride_index: 0,
            address: DEFAULT_ADDRESS.to_owned(),
            address_cursor: 0,
            address_error: false,
            lobby: None,
            lobby_index: 0,
        }
    }

    /// Screen that [`Together::view`] will draw.
    #[must_use]
    pub fn page(&self) -> Page {
        self.screen
    }

    /// Replace the friends list. Row order follows the vector.
    ///
    /// An empty list reads "No friends are riding." Safe to call before that
    /// screen is open. A shorter list clamps the focus.
    pub fn set_friends(&mut self, names: Vec<String>) {
        self.friends = names;
        self.friend_index = clamped(self.friend_index, self.friends.len());
    }

    /// Replace the open-ride list. Row order follows the vector.
    ///
    /// An empty list reads "No open rides."
    pub fn set_rides(&mut self, rides: Vec<ListedRide>) {
        self.rides = rides;
        self.ride_index = clamped(self.ride_index, self.rides.len());
    }

    /// Show the lobby, or refresh the one already up.
    ///
    /// The first call focuses the first row. A later call keeps the focus,
    /// clamped to the new rows. Host, Ride now, and the join effects wait for
    /// this before they leave their screen.
    pub fn set_lobby(&mut self, model: LobbyModel) {
        let entering = self.screen != Page::Lobby;
        self.lobby = Some(model);
        self.screen = Page::Lobby;
        if entering {
            self.lobby_index = 0;
        }
        let steam = self.caps.steam;
        let len = self
            .lobby
            .as_ref()
            .map_or(0, |model| lobby_items(steam, model).len());
        self.lobby_index = clamped(self.lobby_index, len);
    }

    /// Apply one press. Focus stops at the ends of a list.
    pub fn handle(&mut self, command: Command) -> TogetherEffect {
        match self.screen {
            Page::Address => self.address_command(command),
            Page::Hub | Page::Friends | Page::Find | Page::Lobby => self.list_command(command),
        }
    }

    /// Rows, focus, and the detail line for the current screen.
    pub fn view(&self) -> TogetherView {
        let body = match self.screen {
            Page::Hub => self.hub_body(),
            Page::Friends => self.friends_body(),
            Page::Find => self.find_body(),
            Page::Address => self.address_body(),
            Page::Lobby => self.lobby_body(),
        };
        TogetherView {
            page: self.screen,
            title: page_title(self.screen).to_owned(),
            selected: clamped(body.index, body.rows.len()),
            rows: body.rows,
            detail: body.detail,
            cursor: body.cursor,
        }
    }

    fn list_command(&mut self, command: Command) -> TogetherEffect {
        match command {
            Command::Back => self.back(),
            Command::Up | Command::Down => {
                let down = command == Command::Down;
                let len = self.list_len();
                move_selection(self.selection_mut(), len, down);
                TogetherEffect::None
            }
            Command::Left | Command::Right | Command::Accept => self.activate(command),
        }
    }

    fn back(&mut self) -> TogetherEffect {
        match self.screen {
            Page::Hub => TogetherEffect::Close,
            Page::Lobby => TogetherEffect::Leave,
            Page::Friends | Page::Find | Page::Address => {
                self.screen = Page::Hub;
                TogetherEffect::None
            }
        }
    }

    fn activate(&mut self, command: Command) -> TogetherEffect {
        match self.screen {
            Page::Hub => self.hub_activate(command),
            Page::Friends => self.friends_activate(command),
            Page::Find => self.find_activate(command),
            Page::Lobby => self.lobby_activate(command),
            Page::Address => TogetherEffect::None,
        }
    }

    fn hub_activate(&mut self, command: Command) -> TogetherEffect {
        if command != Command::Accept {
            return TogetherEffect::None;
        }
        let actions = hub_actions(self.caps);
        let index = clamped(self.hub_index, actions.len());
        self.hub_index = index;
        let Some(action) = actions.get(index).copied() else {
            return TogetherEffect::None;
        };
        match action {
            HubAction::Host => TogetherEffect::Host,
            HubAction::Friends => {
                self.friend_index = 0;
                self.screen = Page::Friends;
                TogetherEffect::None
            }
            HubAction::Find => {
                self.ride_index = 0;
                self.screen = Page::Find;
                TogetherEffect::None
            }
            HubAction::RideNow => TogetherEffect::RideNow,
            HubAction::Address => {
                self.open_address();
                TogetherEffect::None
            }
        }
    }

    fn friends_activate(&mut self, command: Command) -> TogetherEffect {
        if command != Command::Accept || self.friends.is_empty() {
            return TogetherEffect::None;
        }
        let index = clamped(self.friend_index, self.friends.len());
        self.friend_index = index;
        TogetherEffect::JoinFriend(index)
    }

    fn find_activate(&mut self, command: Command) -> TogetherEffect {
        if command != Command::Accept || self.rides.is_empty() {
            return TogetherEffect::None;
        }
        let index = clamped(self.ride_index, self.rides.len());
        self.ride_index = index;
        TogetherEffect::JoinListed(index)
    }

    fn lobby_activate(&mut self, command: Command) -> TogetherEffect {
        let steam = self.caps.steam;
        let found = {
            let Some(model) = self.lobby.as_ref() else {
                return TogetherEffect::None;
            };
            let items = lobby_items(steam, model);
            let index = clamped(self.lobby_index, items.len());
            (index, items.get(index).copied())
        };
        self.lobby_index = found.0;
        let Some(item) = found.1 else {
            return TogetherEffect::None;
        };
        self.apply_lobby_item(item, command, steam)
    }

    fn apply_lobby_item(
        &mut self,
        item: LobbyItem,
        command: Command,
        steam: bool,
    ) -> TogetherEffect {
        match item {
            LobbyItem::Rider(index) => self.rider_command(index, command),
            LobbyItem::Jersey => self.jersey_command(command),
            LobbyItem::Course => TogetherEffect::None,
            LobbyItem::Mode => self.mode_command(command),
            LobbyItem::Visibility => self.visibility_command(command, steam),
            LobbyItem::Laps => self.range_command(command, MIN_LAPS, MAX_LAPS, RangeField::Laps),
            LobbyItem::Bots => self.range_command(command, 0, MAX_BOTS, RangeField::Bots),
            LobbyItem::Fish => self.switch_command(command, Switch::Fish),
            LobbyItem::Powerups => self.switch_command(command, Switch::Powerups),
            LobbyItem::Trainers => self.switch_command(command, Switch::Trainers),
            LobbyItem::Invite => effect_on_accept(command, TogetherEffect::Invite),
            LobbyItem::Start => effect_on_accept(command, TogetherEffect::Start),
            LobbyItem::Leave => effect_on_accept(command, TogetherEffect::Leave),
        }
    }

    fn jersey_command(&mut self, command: Command) -> TogetherEffect {
        let Some(step) = increase(command) else {
            return TogetherEffect::None;
        };
        let Some(model) = self.lobby.as_mut() else {
            return TogetherEffect::None;
        };
        if model.kits.is_empty() {
            return TogetherEffect::None;
        }
        let pos = model
            .kits
            .iter()
            .position(|kit| kit.id == model.local_kit_id)
            .unwrap_or(0);
        let next = if step {
            (pos + 1) % model.kits.len()
        } else {
            (pos + model.kits.len() - 1) % model.kits.len()
        };
        model.local_kit_id = model.kits[next].id.clone();
        TogetherEffect::SetJersey(model.local_kit_id.clone())
    }

    fn rider_command(&mut self, index: usize, command: Command) -> TogetherEffect {
        if command != Command::Left {
            return TogetherEffect::None;
        }
        let Some(model) = self.lobby.as_ref() else {
            return TogetherEffect::None;
        };
        if !model.local_is_host {
            return TogetherEffect::None;
        }
        match model.riders.get(index) {
            Some(rider) if !rider.local => TogetherEffect::RemoveRider(index),
            _ => TogetherEffect::None,
        }
    }

    fn mode_command(&mut self, command: Command) -> TogetherEffect {
        if increase(command).is_none() {
            return TogetherEffect::None;
        }
        let Some(model) = self.host_mut() else {
            return TogetherEffect::None;
        };
        model.mode = toggled_mode(model.mode);
        TogetherEffect::SetMode(model.mode)
    }

    fn visibility_command(&mut self, command: Command, steam: bool) -> TogetherEffect {
        let Some(step) = increase(command) else {
            return TogetherEffect::None;
        };
        if !steam {
            return TogetherEffect::None;
        }
        let Some(model) = self.host_mut() else {
            return TogetherEffect::None;
        };
        model.visibility = cycled_visibility(model.visibility, step);
        TogetherEffect::SetVisibility(model.visibility)
    }

    fn range_command(
        &mut self,
        command: Command,
        min: u8,
        max: u8,
        field: RangeField,
    ) -> TogetherEffect {
        let Some(step) = increase(command) else {
            return TogetherEffect::None;
        };
        let Some(model) = self.host_mut() else {
            return TogetherEffect::None;
        };
        let current = match field {
            RangeField::Laps => model.laps,
            RangeField::Bots => model.bots,
        };
        let Some(next) = step_range(current, min, max, step) else {
            return TogetherEffect::None;
        };
        match field {
            RangeField::Laps => {
                model.laps = next;
                TogetherEffect::SetLaps(next)
            }
            RangeField::Bots => {
                model.bots = next;
                TogetherEffect::SetBots(next)
            }
        }
    }

    fn switch_command(&mut self, command: Command, switch: Switch) -> TogetherEffect {
        if command != Command::Accept {
            return TogetherEffect::None;
        }
        let Some(model) = self.host_mut() else {
            return TogetherEffect::None;
        };
        match switch {
            Switch::Fish => {
                model.fish = !model.fish;
                TogetherEffect::SetFish(model.fish)
            }
            Switch::Powerups => {
                model.powerups = !model.powerups;
                TogetherEffect::SetPowerups(model.powerups)
            }
            Switch::Trainers => {
                model.trainers_only = !model.trainers_only;
                TogetherEffect::SetTrainersOnly(model.trainers_only)
            }
        }
    }

    fn host_mut(&mut self) -> Option<&mut LobbyModel> {
        match self.lobby.as_mut() {
            Some(model) if model.local_is_host => Some(model),
            _ => None,
        }
    }

    fn open_address(&mut self) {
        self.address = DEFAULT_ADDRESS.to_owned();
        self.address_cursor = 0;
        self.address_error = false;
        self.screen = Page::Address;
    }

    fn address_command(&mut self, command: Command) -> TogetherEffect {
        let len = char_count(&self.address);
        if self.address_cursor > len {
            self.address_cursor = len;
        }
        match command {
            Command::Up => {
                self.address_up();
                TogetherEffect::None
            }
            Command::Down => {
                self.address_down();
                TogetherEffect::None
            }
            Command::Left => {
                self.address_cursor = self.address_cursor.saturating_sub(1);
                TogetherEffect::None
            }
            Command::Right => {
                let len = char_count(&self.address);
                if self.address_cursor < len {
                    self.address_cursor += 1;
                }
                TogetherEffect::None
            }
            Command::Accept => self.address_accept(),
            Command::Back => self.back(),
        }
    }

    fn address_up(&mut self) {
        let len = char_count(&self.address);
        if self.address_cursor >= len {
            if len >= MAX_ADDRESS_CHARS {
                return;
            }
            self.address.push('0');
            self.address_cursor = len;
            self.address_error = false;
            return;
        }
        self.cycle_address(true);
    }

    fn address_down(&mut self) {
        let len = char_count(&self.address);
        if self.address_cursor >= len {
            if self.address.is_empty() {
                return;
            }
            pop_char(&mut self.address);
            let len = char_count(&self.address);
            self.address_cursor = len.saturating_sub(1);
            self.address_error = false;
            return;
        }
        self.cycle_address(false);
    }

    fn cycle_address(&mut self, next: bool) {
        let index = self.address_cursor;
        let current = self.address.chars().nth(index).unwrap_or('0');
        self.address = replace_char(&self.address, index, cycle_symbol(current, next));
        self.address_error = false;
    }

    fn address_accept(&mut self) -> TogetherEffect {
        if valid_address(&self.address) {
            self.address_error = false;
            TogetherEffect::JoinAddress(self.address.clone())
        } else {
            self.address_error = true;
            TogetherEffect::None
        }
    }

    fn list_len(&self) -> usize {
        match self.screen {
            Page::Hub => hub_actions(self.caps).len(),
            Page::Friends => self.friends.len(),
            Page::Find => self.rides.len(),
            Page::Address => 1,
            Page::Lobby => {
                let steam = self.caps.steam;
                self.lobby
                    .as_ref()
                    .map_or(0, |model| lobby_items(steam, model).len())
            }
        }
    }

    fn selection_mut(&mut self) -> &mut usize {
        match self.screen {
            Page::Hub => &mut self.hub_index,
            Page::Friends => &mut self.friend_index,
            Page::Find => &mut self.ride_index,
            Page::Lobby => &mut self.lobby_index,
            Page::Address => &mut self.address_cursor,
        }
    }

    fn hub_body(&self) -> Body {
        Body {
            rows: hub_rows(self.caps),
            detail: if self.caps.steam {
                String::new()
            } else {
                STEAM_DOWN_DETAIL.to_owned()
            },
            cursor: None,
            index: self.hub_index,
        }
    }

    fn friends_body(&self) -> Body {
        Body {
            rows: names_to_rows(&self.friends),
            detail: if self.friends.is_empty() {
                "No friends are riding.".to_owned()
            } else {
                String::new()
            },
            cursor: None,
            index: self.friend_index,
        }
    }

    fn find_body(&self) -> Body {
        Body {
            rows: ride_rows(&self.rides),
            detail: if self.rides.is_empty() {
                "No open rides.".to_owned()
            } else {
                String::new()
            },
            cursor: None,
            index: self.ride_index,
        }
    }

    fn address_body(&self) -> Body {
        let len = char_count(&self.address);
        Body {
            rows: vec![Row {
                label: self.address.clone(),
                detail: String::new(),
            }],
            detail: if self.address_error {
                ADDRESS_ERROR.to_owned()
            } else {
                String::new()
            },
            cursor: Some(self.address_cursor.min(len)),
            index: 0,
        }
    }

    fn lobby_body(&self) -> Body {
        let Some(model) = self.lobby.as_ref() else {
            return Body {
                rows: Vec::new(),
                detail: String::new(),
                cursor: None,
                index: 0,
            };
        };
        Body {
            rows: lobby_rows(self.caps.steam, model),
            detail: String::new(),
            cursor: None,
            index: self.lobby_index,
        }
    }
}

/// Wrapped gap, in metres, that still counts as nearby on the HUD card.
pub const NEARBY_WINDOW_M: f64 = 1_500.0;
/// Most other riders the HUD card keeps after the nearby window.
pub const NEARBY_CAP: usize = 8;

/// Other riders within [`NEARBY_WINDOW_M`], capped at [`NEARBY_CAP`].
///
/// Each remote distance shifts by whole laps until it is as close as it can
/// be to `own_distance_m`. A lap that is not finite, or not positive, skips
/// that shift. Ahead means the adjusted distance is greater. A rider who
/// lands on the same metre is left out. A wrapped absolute gap greater than
/// [`NEARBY_WINDOW_M`] is left out. Stale riders stay in the list. When more
/// than [`NEARBY_CAP`] riders are inside the window, the ones with the
/// smallest absolute gap stay. Ties keep the earlier input. The kept riders
/// sort by signed gap descending, so the furthest ahead is first and the
/// furthest behind is last.
#[must_use]
pub fn nearby(own_distance_m: f64, lap_m: f64, riders: &[NearbyInput]) -> Vec<NearbyLine> {
    let mut kept: Vec<(usize, f64)> = Vec::new();
    for (index, rider) in riders.iter().enumerate() {
        let Some(distance) = align_distance(own_distance_m, rider.distance_m, lap_m) else {
            continue;
        };
        let delta = distance - own_distance_m;
        if delta == 0.0 {
            continue;
        }
        if delta.abs() > NEARBY_WINDOW_M {
            continue;
        }
        kept.push((index, delta));
    }
    if kept.len() > NEARBY_CAP {
        kept.sort_by(|left, right| {
            left.1
                .abs()
                .partial_cmp(&right.1.abs())
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| left.0.cmp(&right.0))
        });
        kept.truncate(NEARBY_CAP);
    }
    kept.sort_by(|left, right| {
        right
            .1
            .partial_cmp(&left.1)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.0.cmp(&right.0))
    });
    kept.into_iter()
        .map(|(index, delta)| nearby_line(index, &riders[index], delta > 0.0, delta.abs()))
        .collect()
}

/// Right-aligned riders pill/card on the 1280×800 HUD (design frame).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GroupRideHudLayout {
    /// Right edge of the card, aligned with the Menu chip margin.
    pub right_x: f32,
    /// Top of the card when stacked under the Menu chip.
    pub min_y: f32,
    /// Minimum card width.
    pub min_card_w: f32,
    /// Maximum card width.
    pub max_card_w: f32,
    /// Horizontal padding inside the card.
    pub pad_x: f32,
    /// Gap between the header label and detail columns.
    pub column_gap: f32,
    /// Card height when there are no neighbour rows.
    pub pill_h: f32,
    /// Header band height when neighbour rows are shown.
    pub header_h: f32,
    /// Padding between the header and the first row.
    pub rows_top_pad: f32,
    /// Height of one neighbour row.
    pub row_h: f32,
    /// Padding below the last neighbour row.
    pub rows_bottom_pad: f32,
    /// Text size for the chip and neighbour rows.
    pub font_size: f32,
}

impl GroupRideHudLayout {
    /// Total card height for the given neighbour count.
    #[must_use]
    pub const fn height(&self, neighbour_count: usize) -> f32 {
        if neighbour_count == 0 {
            self.pill_h
        } else {
            self.header_h
                + self.rows_top_pad
                + self.row_h * neighbour_count as f32
                + self.rows_bottom_pad
        }
    }

    /// Baseline for the riders chip header, centred in the pill or header band.
    #[must_use]
    pub fn header_baseline_y(&self, top_y: f32, has_neighbours: bool) -> f32 {
        let band = if has_neighbours {
            self.header_h
        } else {
            self.pill_h
        };
        top_y + band * 0.5 + self.font_size * 0.35
    }

    /// Y of the divider between the header and neighbour rows.
    #[must_use]
    pub fn divider_y(&self, top_y: f32) -> f32 {
        top_y + self.header_h
    }

    /// Baseline for neighbour row `index`.
    #[must_use]
    pub fn row_baseline_y(&self, top_y: f32, index: usize) -> f32 {
        top_y
            + self.header_h
            + self.rows_top_pad
            + self.row_h * index as f32
            + self.row_h * 0.5
            + self.font_size * 0.35
    }
}

/// Layout for [`GroupRideHud`].
pub const GROUP_RIDE_HUD_LAYOUT: GroupRideHudLayout = GroupRideHudLayout {
    right_x: 1248.0,
    min_y: 76.0,
    min_card_w: 196.0,
    max_card_w: 280.0,
    pad_x: 14.0,
    column_gap: 16.0,
    pill_h: 36.0,
    header_h: 34.0,
    rows_top_pad: 4.0,
    row_h: 28.0,
    rows_bottom_pad: 8.0,
    font_size: 18.0,
};

/// One remote rider for HUD gap math (human or bot).
#[derive(Clone, Debug, PartialEq)]
pub struct PeerSample {
    /// Display name.
    pub name: String,
    /// Odometer on that rider's course, in metres.
    pub distance_m: f64,
    /// The network sample is old.
    pub stale: bool,
    /// Current watts when known.
    pub power_w: Option<f32>,
    /// Computer rider rather than a networked human.
    pub bot: bool,
}

/// One formatted neighbour row for the multiplayer HUD card.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GroupNeighbour {
    /// Rider display name.
    pub name: String,
    /// Formatted signed gap (`+12 m`, `−8 m`, `+1.2 km`, or `—`). Bot rows may
    /// append `  {watts} W`. The You row stores current watts here.
    pub gap: String,
    /// The network sample is old; paint dimmed.
    pub stale: bool,
}

/// Riders chip and neighbour rows for one HUD frame.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct GroupRideHud {
    /// Chip label. Empty hides the chip.
    pub chip_label: String,
    /// Chip detail, usually a count.
    pub chip_detail: String,
    /// Neighbour rows for drawing, including You when the card is open.
    pub neighbours: Vec<GroupNeighbour>,
}

/// Map smoothed peers into [`NearbyInput`].
#[must_use]
pub fn peer_nearby_inputs(peers: &[PeerSample]) -> Vec<NearbyInput> {
    peers
        .iter()
        .map(|peer| NearbyInput {
            name: peer.name.clone(),
            distance_m: peer.distance_m,
            stale: peer.stale,
        })
        .collect()
}

/// Signed gaps for the pause rider list.
#[must_use]
pub fn roster_gap_lines(
    own_distance_m: f64,
    lap_m: f64,
    peers: &[PeerSample],
) -> Vec<RosterGapLine> {
    peer_nearby_inputs(peers)
        .iter()
        .filter_map(|peer| {
            let remote = align_distance(own_distance_m, peer.distance_m, lap_m)?;
            Some(RosterGapLine {
                name: peer.name.clone(),
                gap_m: remote - own_distance_m,
                stale: peer.stale,
            })
        })
        .collect()
}

/// Riders chip and nearby neighbour rows, with You in the middle.
///
/// The chip is hidden only when the room is closed and there are no peers.
/// With bots but no room, the chip shows [`riders_chip`] with `riding_solo`
/// treated as false so the count is visible. `other_humans` is the number of
/// other riders on the listing (peer count) for the chip detail.
/// `own_power_w` is the local rider's current watts for the You row.
#[must_use]
pub fn group_ride_hud(
    room_open: bool,
    riding_solo: bool,
    other_humans: usize,
    own_distance_m: f64,
    lap_m: f64,
    own_power_w: f32,
    peers: &[PeerSample],
) -> GroupRideHud {
    if !room_open && peers.is_empty() {
        return GroupRideHud::default();
    }
    let inputs = peer_nearby_inputs(peers);
    let (chip_label, chip_detail) = if room_open {
        riders_chip(other_humans, riding_solo)
    } else {
        riders_chip(other_humans, false)
    };
    let lines = nearby(own_distance_m, lap_m, &inputs);
    let mut neighbours = Vec::new();
    if !lines.is_empty() {
        let mut you_inserted = false;
        for line in &lines {
            if !you_inserted && !line.ahead {
                neighbours.push(you_neighbour(own_power_w));
                you_inserted = true;
            }
            let peer = peers.get(line.peer_index);
            neighbours.push(GroupNeighbour {
                name: line.name.clone(),
                gap: neighbour_row_gap(line, peer),
                stale: line.stale,
            });
        }
        if !you_inserted {
            neighbours.push(you_neighbour(own_power_w));
        }
    }
    GroupRideHud {
        chip_label,
        chip_detail,
        neighbours,
    }
}

fn you_neighbour(own_power_w: f32) -> GroupNeighbour {
    GroupNeighbour {
        name: "You".to_owned(),
        gap: if own_power_w.is_finite() {
            format!("{} W", format_power_w(own_power_w))
        } else {
            MISSING.to_owned()
        },
        stale: false,
    }
}

fn neighbour_row_gap(line: &NearbyLine, peer: Option<&PeerSample>) -> String {
    let gap = format_gap_m(line.gap_m, line.ahead);
    let Some(peer) = peer else {
        return gap;
    };
    if !peer.bot {
        return gap;
    }
    let Some(watts) = peer.power_w.filter(|w| w.is_finite()) else {
        return gap;
    };
    format!("{gap}  {} W", format_power_w(watts))
}

/// Toast when this rider finishes a race.
#[must_use]
pub fn race_finished_toast(elapsed_ms: u32) -> String {
    let seconds = f64::from(elapsed_ms) / 1000.0;
    match result_clock(seconds) {
        Some(clock) => format!("Race finished in {clock}"),
        None => "Race finished".to_owned(),
    }
}

/// Map session results into [`RaceResultEntry`].
#[must_use]
pub fn race_entries(rows: &[TogetherResult]) -> Vec<RaceResultEntry> {
    rows.iter()
        .map(|row| RaceResultEntry {
            name: row.name.clone(),
            elapsed_s: row.elapsed_ms.map(|ms| f64::from(ms) / 1000.0),
            avg_power_w: (row.avg_power_w > 0).then_some(row.avg_power_w),
            local: row.local,
        })
        .collect()
}

/// Dim human meshes and tags when the sample is stale.
#[must_use]
pub fn human_draw_alpha(stale: bool) -> f32 {
    if stale { 0.45 } else { 1.0 }
}

/// Riders chip beside the trainer chip.
///
/// `(name, detail)`. Solo is `("Solo", "")`, including when `others` is 0.
/// A group is `("Riders", "3")` with the count of other humans.
#[must_use]
pub fn riders_chip(others: usize, solo: bool) -> (String, String) {
    if solo || others == 0 {
        ("Solo".to_owned(), String::new())
    } else {
        ("Riders".to_owned(), others.to_string())
    }
}

/// Toast text. Countdown, riding solo, host lost, joined ride, and a refusal ignore `name`.
#[must_use]
pub fn toast(name: &str, notice: &NetNotice) -> String {
    match notice {
        NetNotice::Joined => format!("{name} joined"),
        NetNotice::JoinedRide => "Joined the ride".to_owned(),
        NetNotice::Left => format!("{name} left"),
        NetNotice::Lost => format!("{name} lost connection"),
        NetNotice::HostLost => "The host lost connection".to_owned(),
        NetNotice::NewHost => format!("{name} is the host"),
        NetNotice::Countdown { seconds } => format!("Starting in {seconds} s"),
        NetNotice::Finished => format!("{name} finished"),
        NetNotice::RidingSolo => "Riding solo".to_owned(),
        NetNotice::Refused(reason) => reason.clone(),
    }
}

/// Signed gap for the HUD: `+12 m` ahead, `−8 m` behind, `1.2 km` from 1000 m, em dash when not finite.
#[must_use]
pub fn format_gap_m(gap_m: f64, ahead: bool) -> String {
    let Some(magnitude) = gap_magnitude(gap_m) else {
        return MISSING.to_owned();
    };
    if ahead {
        format!("+{magnitude}")
    } else {
        format!("{MINUS_SIGN}{magnitude}")
    }
}

/// Signed gap on one odometer: `+12 m`, `−8 m`, or an em dash.
#[must_use]
pub fn format_signed_gap_m(gap_m: f64) -> String {
    if !gap_m.is_finite() {
        return MISSING.to_owned();
    }
    if gap_m.abs() < f64::EPSILON {
        return format!(
            "+{}",
            gap_magnitude(0.0).unwrap_or_else(|| "0 m".to_owned())
        );
    }
    let Some(magnitude) = gap_magnitude(gap_m.abs()) else {
        return MISSING.to_owned();
    };
    if gap_m > 0.0 {
        format!("+{magnitude}")
    } else {
        format!("{MINUS_SIGN}{magnitude}")
    }
}

/// HUD neighbour line: name and a signed gap.
#[must_use]
pub fn neighbour_line(line: &NearbyLine) -> String {
    format!("{}  {}", line.name, format_gap_m(line.gap_m, line.ahead))
}

/// Floating tag for a human on the road.
#[must_use]
pub fn human_name_tag(name: &str, real_trainer: bool, stale: bool) -> HumanNameTag {
    let text = if real_trainer {
        name.to_owned()
    } else {
        format!("{name} keyboard")
    };
    HumanNameTag { text, stale }
}

/// Pause-menu rider list, furthest ahead to furthest behind.
#[must_use]
pub fn pause_roster_rows(lines: &[RosterGapLine]) -> Vec<Row> {
    let mut sorted = lines.to_vec();
    sorted.sort_by(|left, right| {
        right
            .gap_m
            .partial_cmp(&left.gap_m)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.name.cmp(&right.name))
    });
    sorted
        .into_iter()
        .map(|line| {
            let gap = format_signed_gap_m(line.gap_m);
            let detail = if line.stale {
                if gap == MISSING {
                    "weak".to_owned()
                } else {
                    format!("{gap} · weak")
                }
            } else {
                gap
            };
            Row {
                label: line.name,
                detail,
            }
        })
        .collect()
}

/// Race results for the summary: finishers by time, then dropouts.
#[must_use]
pub fn ordered_result_lines(entries: &[RaceResultEntry]) -> Vec<String> {
    let mut finishers: Vec<&RaceResultEntry> = entries
        .iter()
        .filter(|entry| entry.elapsed_s.is_some())
        .collect();
    finishers.sort_by(|left, right| {
        let left_t = left.elapsed_s.unwrap_or(f64::MAX);
        let right_t = right.elapsed_s.unwrap_or(f64::MAX);
        left_t
            .partial_cmp(&right_t)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.name.cmp(&right.name))
    });
    let dropouts: Vec<&RaceResultEntry> = entries
        .iter()
        .filter(|entry| entry.elapsed_s.is_none())
        .collect();
    let mut lines = Vec::with_capacity(entries.len());
    let mut place = 1u32;
    for entry in finishers {
        lines.push(result_line(
            place,
            &entry.name,
            entry.elapsed_s,
            entry.avg_power_w,
        ));
        place = place.saturating_add(1);
    }
    for entry in dropouts {
        lines.push(result_line(place, &entry.name, None, entry.avg_power_w));
        place = place.saturating_add(1);
    }
    lines
}

/// Big start-line digits: `10` through `1`, then `Go`, then nothing.
#[must_use]
pub fn start_line_text(seconds_remaining: f32) -> Option<String> {
    if !seconds_remaining.is_finite() || seconds_remaining <= 0.0 {
        return None;
    }
    if seconds_remaining <= 1.0 {
        return Some("Go".to_owned());
    }
    let whole = seconds_remaining.floor() as u32;
    if whole > 10 {
        return None;
    }
    if whole < 1 {
        Some("Go".to_owned())
    } else {
        Some(whole.to_string())
    }
}

/// Whole seconds for a countdown toast.
#[must_use]
pub fn countdown_seconds(seconds_remaining: f32) -> Option<u32> {
    if !seconds_remaining.is_finite() || seconds_remaining <= 0.0 {
        return None;
    }
    if seconds_remaining <= 1.0 {
        return Some(1);
    }
    let whole = seconds_remaining.floor() as u32;
    if whole > 10 {
        return None;
    }
    Some(whole.max(1))
}

const MINUS_SIGN: char = '\u{2212}';

fn gap_magnitude(gap_m: f64) -> Option<String> {
    if !gap_m.is_finite() {
        return None;
    }
    let abs = gap_m.abs();
    if abs >= 1000.0 {
        Some(format!("{:.1} km", abs / 1000.0))
    } else {
        Some(format!("{:.0} m", abs.round()))
    }
}

/// One results row: place, name, clock, and average power.
///
/// Under an hour the clock is `m:ss`. From an hour up it is `h:mm:ss`.
/// Seconds round to the nearest whole second. A missing time, or a time that
/// is not a real duration, is an em dash in place of both the place and the
/// clock: `—  Ada  —`. Power is omitted when it is missing.
#[must_use]
pub fn result_line(
    place: u32,
    name: &str,
    elapsed_s: Option<f64>,
    avg_power_w: Option<u16>,
) -> String {
    let Some(elapsed_s) = elapsed_s else {
        return dropout_line(name);
    };
    let Some(clock) = result_clock(elapsed_s) else {
        return dropout_line(name);
    };
    match avg_power_w {
        Some(watts) => format!("{place}  {name}  {clock}  {watts} W"),
        None => format!("{place}  {name}  {clock}"),
    }
}

fn dropout_line(name: &str) -> String {
    format!("{MISSING}  {name}  {MISSING}")
}

fn result_clock(elapsed_s: f64) -> Option<String> {
    if !elapsed_s.is_finite() || elapsed_s > YEAR_S {
        return None;
    }
    let rounded = if elapsed_s < 0.0 {
        0.0
    } else {
        elapsed_s.round()
    };
    if !rounded.is_finite() || rounded > YEAR_S {
        return None;
    }
    let total = rounded as u64;
    let seconds = total % 60;
    let minutes_total = total / 60;
    if minutes_total < 60 {
        Some(format!("{minutes_total}:{seconds:02}"))
    } else {
        let hours = total / 3600;
        let minutes = (total % 3600) / 60;
        Some(format!("{hours}:{minutes:02}:{seconds:02}"))
    }
}

fn align_distance(own: f64, remote: f64, lap: f64) -> Option<f64> {
    if !own.is_finite() || !remote.is_finite() {
        return None;
    }
    if !lap.is_finite() || lap <= 0.0 {
        return Some(remote);
    }
    let steps = ((own - remote) / lap).round();
    if !steps.is_finite() {
        return None;
    }
    let adjusted = remote + steps * lap;
    adjusted.is_finite().then_some(adjusted)
}

fn nearby_line(peer_index: usize, rider: &NearbyInput, ahead: bool, gap_m: f64) -> NearbyLine {
    NearbyLine {
        peer_index,
        name: rider.name.clone(),
        ahead,
        gap_m,
        stale: rider.stale,
    }
}

fn page_title(page: Page) -> &'static str {
    match page {
        Page::Hub => "Ride together",
        Page::Friends => "Friends riding",
        Page::Find => "Find a ride",
        Page::Address => "Join an address",
        Page::Lobby => "Lobby",
    }
}

fn hub_actions(caps: NetCaps) -> Vec<HubAction> {
    let mut actions = Vec::with_capacity(5);
    if caps.steam || caps.direct {
        actions.push(HubAction::Host);
    }
    if caps.steam {
        actions.push(HubAction::Friends);
        actions.push(HubAction::Find);
        actions.push(HubAction::RideNow);
    }
    if caps.direct {
        actions.push(HubAction::Address);
    }
    actions
}

fn hub_rows(caps: NetCaps) -> Vec<Row> {
    hub_actions(caps)
        .into_iter()
        .map(|action| Row {
            label: hub_label(caps, action).to_owned(),
            detail: String::new(),
        })
        .collect()
}

fn hub_label(caps: NetCaps, action: HubAction) -> &'static str {
    match action {
        HubAction::Host => {
            if caps.steam {
                "Host a ride"
            } else {
                "Host on this network"
            }
        }
        HubAction::Friends => "Friends riding",
        HubAction::Find => "Find a ride",
        HubAction::RideNow => "Ride now",
        HubAction::Address => "Join an address",
    }
}

fn names_to_rows(names: &[String]) -> Vec<Row> {
    names
        .iter()
        .map(|name| Row {
            label: name.clone(),
            detail: String::new(),
        })
        .collect()
}

fn ride_rows(rides: &[ListedRide]) -> Vec<Row> {
    rides
        .iter()
        .map(|ride| {
            let mode = mode_name(ride.mode);
            let riders = ride.riders;
            let capacity = ride.capacity;
            Row {
                label: ride.course.clone(),
                detail: format!("{mode} · {riders}/{capacity}"),
            }
        })
        .collect()
}

fn lobby_items(steam: bool, model: &LobbyModel) -> Vec<LobbyItem> {
    let mut items = Vec::with_capacity(model.riders.len() + 12);
    for index in 0..model.riders.len() {
        items.push(LobbyItem::Rider(index));
    }
    items.push(LobbyItem::Jersey);
    items.push(LobbyItem::Course);
    items.push(LobbyItem::Mode);
    items.push(LobbyItem::Visibility);
    if model.mode == Mode::Race {
        items.push(LobbyItem::Laps);
    }
    items.push(LobbyItem::Bots);
    items.push(LobbyItem::Fish);
    items.push(LobbyItem::Powerups);
    items.push(LobbyItem::Trainers);
    if steam {
        items.push(LobbyItem::Invite);
    }
    if model.local_is_host && model.gathering {
        items.push(LobbyItem::Start);
    }
    items.push(LobbyItem::Leave);
    items
}

fn lobby_rows(steam: bool, model: &LobbyModel) -> Vec<Row> {
    lobby_items(steam, model)
        .into_iter()
        .map(|item| lobby_row(steam, model, item))
        .collect()
}

fn lobby_row(steam: bool, model: &LobbyModel, item: LobbyItem) -> Row {
    match item {
        LobbyItem::Rider(index) => {
            let Some(rider) = model.riders.get(index) else {
                return Row {
                    label: String::new(),
                    detail: String::new(),
                };
            };
            Row {
                label: rider.name.clone(),
                detail: rider_detail(rider),
            }
        }
        LobbyItem::Jersey => Row {
            label: "Jersey".to_owned(),
            detail: jersey_detail(model),
        },
        LobbyItem::Course => Row {
            label: "Course".to_owned(),
            detail: model.course.clone(),
        },
        LobbyItem::Mode => Row {
            label: "Mode".to_owned(),
            detail: mode_name(model.mode).to_owned(),
        },
        LobbyItem::Visibility => Row {
            label: "Visibility".to_owned(),
            detail: if steam {
                visibility_name(model.visibility).to_owned()
            } else {
                "This network".to_owned()
            },
        },
        LobbyItem::Laps => Row {
            label: "Laps".to_owned(),
            detail: model.laps.to_string(),
        },
        LobbyItem::Bots => Row {
            label: "Bots".to_owned(),
            detail: model.bots.to_string(),
        },
        LobbyItem::Fish => Row {
            label: "Fish".to_owned(),
            detail: on_off(model.fish).to_owned(),
        },
        LobbyItem::Powerups => Row {
            label: "Powerups".to_owned(),
            detail: on_off(model.powerups).to_owned(),
        },
        LobbyItem::Trainers => Row {
            label: "Trainers only".to_owned(),
            detail: on_off(model.trainers_only).to_owned(),
        },
        LobbyItem::Invite => plain_row("Invite"),
        LobbyItem::Start => plain_row("Start"),
        LobbyItem::Leave => plain_row("Leave group"),
    }
}

fn plain_row(label: &str) -> Row {
    Row {
        label: label.to_owned(),
        detail: String::new(),
    }
}

fn rider_detail(rider: &LobbyRider) -> String {
    let mut parts = Vec::with_capacity(3);
    if !rider.kit_name.is_empty() {
        parts.push(rider.kit_name.as_str());
    }
    if rider.local {
        parts.push("you");
    } else if !rider.real_trainer {
        parts.push("keyboard");
    }
    parts.join(" · ")
}

fn jersey_detail(model: &LobbyModel) -> String {
    kit_label(model).unwrap_or_default()
}

fn kit_label(model: &LobbyModel) -> Option<String> {
    model
        .kits
        .iter()
        .find(|kit| kit.id == model.local_kit_id)
        .map(|kit| kit.name.clone())
}

fn mode_name(mode: Mode) -> &'static str {
    match mode {
        Mode::Ride => "Ride",
        Mode::Race => "Race",
    }
}

fn visibility_name(visibility: Visibility) -> &'static str {
    match visibility {
        Visibility::Invite => "Invite only",
        Visibility::Friends => "Friends",
        Visibility::Open => "Open",
    }
}

fn on_off(on: bool) -> &'static str {
    if on { "On" } else { "Off" }
}

fn toggled_mode(mode: Mode) -> Mode {
    match mode {
        Mode::Ride => Mode::Race,
        Mode::Race => Mode::Ride,
    }
}

fn cycled_visibility(visibility: Visibility, increase: bool) -> Visibility {
    match (visibility, increase) {
        (Visibility::Invite, true) | (Visibility::Open, false) => Visibility::Friends,
        (Visibility::Friends, true) | (Visibility::Invite, false) => Visibility::Open,
        (Visibility::Open, true) | (Visibility::Friends, false) => Visibility::Invite,
    }
}

fn step_range(value: u8, min: u8, max: u8, increase: bool) -> Option<u8> {
    if !(min..=max).contains(&value) {
        let pulled = value.clamp(min, max);
        return (pulled != value).then_some(pulled);
    }
    let next = if increase {
        value.saturating_add(1)
    } else {
        value.saturating_sub(1)
    };
    if next == value || !(min..=max).contains(&next) {
        None
    } else {
        Some(next)
    }
}

fn increase(command: Command) -> Option<bool> {
    match command {
        Command::Right => Some(true),
        Command::Left => Some(false),
        Command::Up | Command::Down | Command::Accept | Command::Back => None,
    }
}

fn effect_on_accept(command: Command, effect: TogetherEffect) -> TogetherEffect {
    if command == Command::Accept {
        effect
    } else {
        TogetherEffect::None
    }
}

fn clamped(index: usize, len: usize) -> usize {
    if len == 0 { 0 } else { index.min(len - 1) }
}

fn move_selection(index: &mut usize, len: usize, down: bool) {
    if len == 0 {
        *index = 0;
        return;
    }
    if *index >= len {
        *index = len - 1;
    }
    if down {
        if *index + 1 < len {
            *index += 1;
        }
    } else if *index > 0 {
        *index -= 1;
    }
}

/// IPv4 with optional `:port`, same rule as accepting Join an address.
#[must_use]
pub(crate) fn valid_address(text: &str) -> bool {
    if text.is_empty() {
        return false;
    }
    let host = if let Some((host, port)) = text.split_once(':') {
        if !valid_port(port) {
            return false;
        }
        host
    } else {
        text
    };
    valid_ipv4(host)
}

fn valid_port(port: &str) -> bool {
    if port.is_empty() || port.len() > 5 || !port.bytes().all(|byte| byte.is_ascii_digit()) {
        return false;
    }
    match port.parse::<u32>() {
        Ok(value) => (1..=65535).contains(&value),
        Err(_) => false,
    }
}

fn valid_ipv4(host: &str) -> bool {
    let mut parts = host.split('.');
    for _ in 0..4 {
        let Some(part) = parts.next() else {
            return false;
        };
        if !valid_octet(part) {
            return false;
        }
    }
    parts.next().is_none()
}

fn valid_octet(part: &str) -> bool {
    if part.is_empty() || part.len() > 3 || !part.bytes().all(|byte| byte.is_ascii_digit()) {
        return false;
    }
    match part.parse::<u16>() {
        Ok(value) => value <= 255,
        Err(_) => false,
    }
}

fn cycle_symbol(current: char, next: bool) -> char {
    let position = SYMBOLS
        .iter()
        .position(|symbol| *symbol == current)
        .unwrap_or(0);
    let length = SYMBOLS.len();
    let index = if next {
        (position + 1) % length
    } else {
        (position + length - 1) % length
    };
    SYMBOLS[index]
}

fn char_count(text: &str) -> usize {
    text.chars().count()
}

fn pop_char(text: &mut String) {
    if let Some((index, _)) = text.char_indices().next_back() {
        text.truncate(index);
    }
}

fn replace_char(text: &str, index: usize, symbol: char) -> String {
    text.chars()
        .enumerate()
        .map(|(at, current)| if at == index { symbol } else { current })
        .collect()
}

/// Mapped lists and caps for one [`Together`] frame.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TogetherFeed {
    /// What this build can show on the hub.
    pub caps: NetCaps,
    /// Lobby roster when a room is open.
    pub lobby: Option<LobbyModel>,
    /// Friend display names.
    pub friends: Vec<String>,
    /// Open rides for Find a ride.
    pub rides: Vec<ListedRide>,
}

/// Turn session status into what [`Together`] expects.
#[must_use]
pub fn feed_from_status(
    status: &TogetherStatus,
    kits: &[RiderOption],
    settings_kit: &str,
) -> TogetherFeed {
    let caps = NetCaps {
        steam: status.caps.steam,
        direct: status.caps.direct,
    };
    let gathering = status.ride_state == RideState::Gathering;
    let lobby = status
        .room_open
        .then(|| lobby_from_status(status, kits, settings_kit, gathering));
    let friends = status
        .friends
        .iter()
        .map(|friend| friend.name.clone())
        .collect();
    let rides = status.ride_list.iter().map(listed_from_row).collect();
    TogetherFeed {
        caps,
        lobby,
        friends,
        rides,
    }
}

/// Render the address row with a caret at `cursor`.
#[must_use]
pub fn address_row_label(address: &str, cursor: usize) -> String {
    let chars: Vec<char> = address.chars().collect();
    let pos = cursor.min(chars.len());
    let mut out = String::new();
    for (index, ch) in chars.iter().enumerate() {
        if index == pos {
            out.push('|');
        }
        out.push(*ch);
    }
    if pos == chars.len() {
        out.push('|');
    }
    out
}

/// Remote human bots currently drawn (high bit set).
#[must_use]
pub fn peers_drawn(bot_ids: &[u32]) -> usize {
    const HUMAN_BOT: u32 = 0x8000_0000;
    bot_ids.iter().filter(|id| **id & HUMAN_BOT != 0).count()
}

/// Host or guest for script logging.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NetRole {
    /// This session owns the room.
    Host,
    /// This session joined a room.
    Guest,
}

/// Ride phase names for script logging.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NetStateLabel {
    /// Riders are on the start line.
    Gathering,
    /// The countdown has released the bikes.
    Riding,
    /// The shared ride ended.
    Finished,
}

/// Values that feed [`net_status_line`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct NetTraceSnapshot {
    /// Host or guest.
    pub role: NetRole,
    /// Humans in the roster.
    pub riders: usize,
    /// Gather, ride, or finish.
    pub state: NetStateLabel,
    /// Remote humans in the draw list.
    pub peers_drawn: usize,
    /// Whether another human is in range to draw.
    pub peer_nearby: bool,
}

/// Build one script log sample.
#[must_use]
pub fn net_trace_snapshot(
    status: &TogetherStatus,
    bot_ids: &[u32],
    peer_nearby: bool,
) -> NetTraceSnapshot {
    let role = if status.hosting {
        NetRole::Host
    } else {
        NetRole::Guest
    };
    let state = match status.ride_state {
        RideState::Gathering => NetStateLabel::Gathering,
        RideState::Riding => NetStateLabel::Riding,
        RideState::Finished => NetStateLabel::Finished,
    };
    NetTraceSnapshot {
        role,
        riders: status.riders.len(),
        state,
        peers_drawn: peers_drawn(bot_ids),
        peer_nearby,
    }
}

/// One `PENGUIN_PASS_NET` line for scripts.
#[must_use]
pub fn net_status_line(snapshot: &NetTraceSnapshot) -> String {
    let role = match snapshot.role {
        NetRole::Host => "host",
        NetRole::Guest => "guest",
    };
    let state = match snapshot.state {
        NetStateLabel::Gathering => "gathering",
        NetStateLabel::Riding => "riding",
        NetStateLabel::Finished => "finished",
    };
    format!(
        "PENGUIN_PASS_NET role={role} riders={} state={state} peers_drawn={}",
        snapshot.riders, snapshot.peers_drawn
    )
}

/// Build room rules to send after a lobby edit.
#[must_use]
pub fn rules_from_lobby(model: &LobbyModel, base: &Rules) -> Rules {
    let mut rules = base.clone();
    rules.mode = match model.mode {
        Mode::Ride => pp_session::RideMode::Ride,
        Mode::Race => pp_session::RideMode::Race,
    };
    rules.laps = if model.mode == Mode::Race {
        model.laps
    } else {
        0
    };
    rules.bot_count = model.bots;
    rules.fish = model.fish;
    rules.powerups = model.powerups;
    rules.trainers_only = model.trainers_only;
    rules
}

/// Lobby visibility for the session API.
#[must_use]
pub fn session_visibility(value: Visibility) -> SessionVisibility {
    match value {
        Visibility::Invite => SessionVisibility::Invite,
        Visibility::Friends => SessionVisibility::Friends,
        Visibility::Open => SessionVisibility::Open,
    }
}

/// Lobby visibility for the menu.
#[must_use]
pub fn view_visibility(value: SessionVisibility) -> Visibility {
    match value {
        SessionVisibility::Invite => Visibility::Invite,
        SessionVisibility::Friends => Visibility::Friends,
        SessionVisibility::Open => Visibility::Open,
    }
}

fn lobby_from_status(
    status: &TogetherStatus,
    kits: &[RiderOption],
    settings_kit: &str,
    gathering: bool,
) -> LobbyModel {
    LobbyModel {
        local_is_host: status.hosting,
        gathering,
        mode: match status.rules.mode {
            pp_session::RideMode::Ride => Mode::Ride,
            pp_session::RideMode::Race => Mode::Race,
        },
        visibility: view_visibility(status.visibility),
        laps: status.rules.laps.clamp(MIN_LAPS, MAX_LAPS),
        bots: status.rules.bot_count.min(MAX_BOTS),
        fish: status.rules.fish,
        powerups: status.rules.powerups,
        trainers_only: status.rules.trainers_only,
        course: status.course_label.clone(),
        riders: status
            .riders
            .iter()
            .map(|rider| LobbyRider {
                name: rider.name.clone(),
                local: rider.local,
                real_trainer: rider.real_trainer,
                kit_name: lookup_kit_name(&rider.kit, kits),
            })
            .collect(),
        local_kit_id: settings_kit.to_owned(),
        kits: kits.to_vec(),
    }
}

fn lookup_kit_name(id: &str, kits: &[RiderOption]) -> String {
    kits.iter()
        .find(|kit| kit.id == id)
        .map(|kit| kit.name.clone())
        .unwrap_or_else(|| id.to_owned())
}

fn listed_from_row(row: &pp_session::LobbyListing) -> ListedRide {
    let mode = if row.mode.eq_ignore_ascii_case("race") {
        Mode::Race
    } else {
        Mode::Ride
    };
    ListedRide {
        course: row.course.clone(),
        mode,
        riders: u32::from(row.riders),
        capacity: u32::from(row.max_riders),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::menu::Command;

    const STEAM_DOWN: &str =
        "Steam is not running. You can still host on this network or join an address.";
    const ADDRESS_HINT: &str = "Enter an address like 192.168.1.20 or 192.168.1.20:7979.";

    fn assert_labels(together: &Together, expected: &[&str]) {
        let view = together.view();
        let found: Vec<&str> = view.rows.iter().map(|row| row.label.as_str()).collect();
        assert_eq!(found, expected);
    }

    fn detail_of(together: &Together, label: &str) -> String {
        let view = together.view();
        view.rows
            .iter()
            .find(|row| row.label == label)
            .unwrap_or_else(|| panic!("missing row {label}"))
            .detail
            .clone()
    }

    fn has_row(together: &Together, label: &str) -> bool {
        together.view().rows.iter().any(|row| row.label == label)
    }

    fn index_of(together: &Together, label: &str) -> usize {
        let view = together.view();
        view.rows
            .iter()
            .position(|row| row.label == label)
            .unwrap_or_else(|| panic!("missing row {label}"))
    }

    fn focus(together: &mut Together, label: &str) {
        let index = index_of(together, label);
        move_to(together, index);
    }

    fn move_to(together: &mut Together, index: usize) {
        let selected = together.view().selected;
        if index > selected {
            for _ in selected..index {
                assert_eq!(together.handle(Command::Down), TogetherEffect::None);
            }
        } else {
            for _ in index..selected {
                assert_eq!(together.handle(Command::Up), TogetherEffect::None);
            }
        }
        assert_eq!(together.view().selected, index);
    }

    fn open_from_hub(caps: NetCaps, label: &str) -> Together {
        let mut together = Together::new(caps);
        let index = index_of(&together, label);
        move_to(&mut together, index);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        together
    }

    fn listed(course: &str, mode: Mode, riders: u32, capacity: u32) -> ListedRide {
        ListedRide {
            course: course.to_owned(),
            mode,
            riders,
            capacity,
        }
    }

    fn lobby_kits() -> Vec<RiderOption> {
        vec![
            RiderOption {
                id: "default".to_owned(),
                name: "Default".to_owned(),
            },
            RiderOption {
                id: "sunrise".to_owned(),
                name: "Sunrise".to_owned(),
            },
        ]
    }

    fn group_lobby(host: bool, gathering: bool, mode: Mode) -> LobbyModel {
        LobbyModel {
            local_is_host: host,
            gathering,
            mode,
            visibility: Visibility::Friends,
            laps: 3,
            bots: 2,
            fish: false,
            powerups: false,
            trainers_only: false,
            course: "Penguin Pass".to_owned(),
            riders: vec![
                LobbyRider {
                    name: "Ada".to_owned(),
                    local: true,
                    real_trainer: false,
                    kit_name: "Default".to_owned(),
                },
                LobbyRider {
                    name: "Bea".to_owned(),
                    local: false,
                    real_trainer: false,
                    kit_name: "Sunrise".to_owned(),
                },
                LobbyRider {
                    name: "Cal".to_owned(),
                    local: false,
                    real_trainer: true,
                    kit_name: "Default".to_owned(),
                },
            ],
            local_kit_id: "default".to_owned(),
            kits: lobby_kits(),
        }
    }

    #[test]
    fn hub_rows_follow_caps() {
        let both = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        assert_labels(
            &both,
            &[
                "Host a ride",
                "Friends riding",
                "Find a ride",
                "Ride now",
                "Join an address",
            ],
        );
        assert_eq!(both.view().title, "Ride together");
        assert_eq!(both.view().detail, "");
        assert_eq!(both.page(), Page::Hub);

        let steam = Together::new(NetCaps {
            steam: true,
            direct: false,
        });
        assert_labels(
            &steam,
            &["Host a ride", "Friends riding", "Find a ride", "Ride now"],
        );
        assert_eq!(steam.view().detail, "");

        let direct = Together::new(NetCaps {
            steam: false,
            direct: true,
        });
        assert_labels(&direct, &["Host on this network", "Join an address"]);
        assert_eq!(direct.view().detail, STEAM_DOWN);

        let neither = Together::new(NetCaps {
            steam: false,
            direct: false,
        });
        assert!(neither.view().rows.is_empty());
        assert_eq!(neither.view().detail, STEAM_DOWN);
    }

    #[test]
    fn empty_hub_closes_without_hosting() {
        let mut together = Together::new(NetCaps {
            steam: false,
            direct: false,
        });
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(together.page(), Page::Hub);
        assert_eq!(together.handle(Command::Back), TogetherEffect::Close);
        assert_eq!(together.page(), Page::Hub);
    }

    #[test]
    fn host_stays_on_the_hub_until_set_lobby() {
        let mut steam = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        assert_eq!(steam.handle(Command::Up), TogetherEffect::None);
        assert_eq!(steam.view().selected, 0);
        assert_eq!(steam.handle(Command::Left), TogetherEffect::None);
        assert_eq!(steam.handle(Command::Right), TogetherEffect::None);
        assert_eq!(steam.handle(Command::Accept), TogetherEffect::Host);
        assert_eq!(steam.page(), Page::Hub);
        assert_eq!(steam.view().detail, "");
        steam.set_lobby(group_lobby(true, true, Mode::Ride));
        assert_eq!(steam.page(), Page::Lobby);
        assert_eq!(steam.view().selected, 0);

        let mut direct = Together::new(NetCaps {
            steam: false,
            direct: true,
        });
        assert_eq!(direct.view().rows[0].label, "Host on this network");
        assert_eq!(direct.handle(Command::Accept), TogetherEffect::Host);
        assert_eq!(direct.page(), Page::Hub);
        assert_eq!(direct.view().detail, STEAM_DOWN);

        let mut steam_only = Together::new(NetCaps {
            steam: true,
            direct: false,
        });
        let ride_now = index_of(&steam_only, "Ride now");
        move_to(&mut steam_only, ride_now);
        assert_eq!(steam_only.handle(Command::Accept), TogetherEffect::RideNow);
        assert_eq!(steam_only.page(), Page::Hub);
        let last = steam_only.view().rows.len() - 1;
        move_to(&mut steam_only, last);
        assert_eq!(steam_only.handle(Command::Down), TogetherEffect::None);
        assert_eq!(steam_only.view().selected, last);
        assert_eq!(steam_only.handle(Command::Back), TogetherEffect::Close);
    }

    #[test]
    fn friends_empty_and_join_the_second() {
        let mut together = open_from_hub(
            NetCaps {
                steam: true,
                direct: true,
            },
            "Friends riding",
        );
        assert_eq!(together.page(), Page::Friends);
        assert_eq!(together.view().title, "Friends riding");
        assert_eq!(together.view().detail, "No friends are riding.");
        assert!(together.view().rows.is_empty());
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);

        together.set_friends(vec!["Ada".to_owned(), "Bea".to_owned()]);
        assert_eq!(together.view().detail, "");
        assert_labels(&together, &["Ada", "Bea"]);
        move_to(&mut together, 1);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().selected, 1);
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::JoinFriend(1)
        );
        assert_eq!(together.page(), Page::Friends);
        together.set_friends(vec!["Cal".to_owned()]);
        assert_labels(&together, &["Cal"]);
        assert_eq!(together.view().selected, 0);
        assert_eq!(together.handle(Command::Back), TogetherEffect::None);
        assert_eq!(together.page(), Page::Hub);
        assert_eq!(together.view().detail, "");
    }

    #[test]
    fn find_empty_and_join_a_listed_ride() {
        let mut together = open_from_hub(
            NetCaps {
                steam: true,
                direct: false,
            },
            "Find a ride",
        );
        assert_eq!(together.page(), Page::Find);
        assert_eq!(together.view().detail, "No open rides.");
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);

        together.set_rides(vec![
            listed("Desert 10 km", Mode::Race, 4, 16),
            listed("Lonely Road", Mode::Ride, 1, 16),
        ]);
        assert_eq!(together.view().detail, "");
        let view = together.view();
        assert_eq!(view.rows[0].label, "Desert 10 km");
        assert!(view.rows[0].detail.contains("4/16"));
        assert!(view.rows[0].detail.contains("Race"));
        assert_eq!(view.rows[0].detail, "Race · 4/16");
        move_to(&mut together, 1);
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::JoinListed(1)
        );
        assert_eq!(together.page(), Page::Find);
        assert_eq!(together.handle(Command::Back), TogetherEffect::None);
        assert_eq!(together.page(), Page::Hub);
    }

    #[test]
    fn set_lobby_replaces_the_open_screen() {
        for label in ["Friends riding", "Find a ride", "Join an address"] {
            let mut together = open_from_hub(
                NetCaps {
                    steam: true,
                    direct: true,
                },
                label,
            );
            together.set_lobby(group_lobby(true, true, Mode::Ride));
            assert_eq!(together.page(), Page::Lobby);
            assert_eq!(together.view().selected, 0);
            assert_eq!(together.view().title, "Lobby");
        }
    }

    #[test]
    fn address_d_pad_edits_the_line() {
        for steam in [false, true] {
            let mut together = open_from_hub(
                NetCaps {
                    steam,
                    direct: true,
                },
                "Join an address",
            );
            assert_eq!(together.page(), Page::Address);
            assert_eq!(together.view().rows[0].label, "127.0.0.1");
            assert_eq!(together.view().cursor, Some(0));
            assert_eq!(together.handle(Command::Left), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "127.0.0.1");
            assert_eq!(together.handle(Command::Up), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "227.0.0.1");
            assert_eq!(together.handle(Command::Down), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "127.0.0.1");
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
            assert_eq!(together.view().cursor, Some(1));
            assert_eq!(together.handle(Command::Up), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "137.0.0.1");
            assert_eq!(together.handle(Command::Left), TogetherEffect::None);
            assert_eq!(together.view().cursor, Some(0));
            for _ in 0..9 {
                assert_eq!(together.handle(Command::Right), TogetherEffect::None);
            }
            assert_eq!(together.view().cursor, Some(9));
            assert_eq!(together.handle(Command::Up), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "137.0.0.10");
            assert_eq!(together.view().cursor, Some(9));
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
            assert_eq!(together.view().cursor, Some(10));
            assert_eq!(together.handle(Command::Down), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "137.0.0.1");
            assert_eq!(together.handle(Command::Down), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "137.0.0.0");
            assert_eq!(together.handle(Command::Back), TogetherEffect::None);
            assert_eq!(together.page(), Page::Hub);
            if steam {
                assert_eq!(together.view().detail, "");
            } else {
                assert_eq!(together.view().detail, STEAM_DOWN);
            }
            let index = index_of(&together, "Join an address");
            move_to(&mut together, index);
            assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
            assert_eq!(together.view().rows[0].label, "127.0.0.1");
            assert_eq!(together.view().cursor, Some(0));
        }
    }

    #[test]
    fn address_cycles_dot_colon_and_stops_at_max_length() {
        let mut together = open_from_hub(
            NetCaps {
                steam: true,
                direct: true,
            },
            "Join an address",
        );
        for _ in 0..3 {
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        }
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127:0.0.1");
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127.0.0.1");
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127.:.0.1");

        together.address = "a".to_owned();
        together.address_cursor = 0;
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.address, "1");

        together.address = "1".repeat(MAX_ADDRESS_CHARS);
        together.address_cursor = MAX_ADDRESS_CHARS;
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.address.chars().count(), MAX_ADDRESS_CHARS);

        together.address.clear();
        together.address_cursor = 0;
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert!(together.address.is_empty());
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.address, "0");
    }

    #[test]
    fn address_accept_judges_the_text() {
        let accepted = [
            "127.0.0.1",
            "10.0.0.2:7979",
            "10.0.0.2:65535",
            "10.0.0.2:1",
            "0.0.0.0",
            "255.255.255.255",
            "027.0.0.1",
        ];
        for text in accepted {
            let (effect, detail, page) = judge(text);
            assert_eq!(
                effect,
                TogetherEffect::JoinAddress(text.to_owned()),
                "{text}"
            );
            assert_eq!(detail, "");
            assert_eq!(page, Page::Address);
        }
        let rejected = [
            "",
            "999.1.1.1",
            ":7979",
            "10.0.0.2:0",
            "10.0.0.2:65536",
            "10.0.0.2:",
            "10.0.0.2:abc",
            "10.0.0",
            "1.2.3.4.5",
            "256.0.0.1",
            "10.0.0.a",
            "10.0.0.1234",
        ];
        for text in rejected {
            let (effect, detail, page) = judge(text);
            assert_eq!(effect, TogetherEffect::None, "{text}");
            assert_eq!(detail, ADDRESS_HINT);
            assert_eq!(page, Page::Address);
        }
    }

    fn judge(text: &str) -> (TogetherEffect, String, Page) {
        let mut together = open_from_hub(
            NetCaps {
                steam: false,
                direct: true,
            },
            "Join an address",
        );
        together.address = text.to_owned();
        together.address_cursor = 0;
        together.address_error = false;
        let effect = together.handle(Command::Accept);
        let detail = together.view().detail;
        (effect, detail, together.page())
    }

    #[test]
    fn address_edit_clears_a_rejection_and_back_does_not_join() {
        let mut together = open_from_hub(
            NetCaps {
                steam: true,
                direct: true,
            },
            "Join an address",
        );
        together.address = "999.1.1.1".to_owned();
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(together.view().detail, ADDRESS_HINT);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.view().detail, ADDRESS_HINT);
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().detail, "");
        together.address = "10.0.0.2:7979".to_owned();
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::JoinAddress("10.0.0.2:7979".to_owned())
        );
        assert_eq!(together.page(), Page::Address);
        assert_eq!(together.handle(Command::Back), TogetherEffect::None);
        assert_eq!(together.page(), Page::Hub);
    }

    #[test]
    fn host_cycles_mode_visibility_and_laps() {
        assert_eq!(MIN_LAPS, 1);
        assert_eq!(MAX_LAPS, 20);
        assert_eq!(MAX_BOTS, 8);
        let mut together = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        together.set_lobby(group_lobby(true, true, Mode::Ride));
        assert_labels(
            &together,
            &[
                "Ada",
                "Bea",
                "Cal",
                "Jersey",
                "Course",
                "Mode",
                "Visibility",
                "Bots",
                "Fish",
                "Powerups",
                "Trainers only",
                "Invite",
                "Start",
                "Leave group",
            ],
        );
        assert_eq!(detail_of(&together, "Ada"), "Default · you");
        assert_eq!(detail_of(&together, "Bea"), "Sunrise · keyboard");
        assert_eq!(detail_of(&together, "Cal"), "Default");
        assert_eq!(detail_of(&together, "Course"), "Penguin Pass");
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().selected, 0);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().selected, 1);

        focus(&mut together, "Mode");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetMode(Mode::Race)
        );
        assert_eq!(detail_of(&together, "Mode"), "Race");
        assert!(has_row(&together, "Laps"));
        assert!(has_row(&together, "Trainers only"));
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetMode(Mode::Ride)
        );
        assert!(!has_row(&together, "Laps"));
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetMode(Mode::Race)
        );

        focus(&mut together, "Visibility");
        assert_eq!(detail_of(&together, "Visibility"), "Friends");
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetVisibility(Visibility::Open)
        );
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetVisibility(Visibility::Invite)
        );
        assert_eq!(detail_of(&together, "Visibility"), "Invite only");
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetVisibility(Visibility::Friends)
        );
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetVisibility(Visibility::Invite)
        );
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetVisibility(Visibility::Open)
        );
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetVisibility(Visibility::Friends)
        );

        focus(&mut together, "Laps");
        assert_eq!(detail_of(&together, "Laps"), "3");
        assert_eq!(together.handle(Command::Right), TogetherEffect::SetLaps(4));
        assert_eq!(detail_of(&together, "Laps"), "4");
        let at_laps = together.view().selected;
        let mut at_max = group_lobby(true, true, Mode::Race);
        at_max.laps = 20;
        together.set_lobby(at_max);
        assert_eq!(together.view().selected, at_laps);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Laps"), "20");
        let mut at_min = group_lobby(true, true, Mode::Race);
        at_min.laps = 1;
        together.set_lobby(at_min);
        assert_eq!(together.view().selected, at_laps);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::SetLaps(2));
    }

    #[test]
    fn host_toggles_rows_and_can_start() {
        let mut together = Together::new(NetCaps {
            steam: true,
            direct: false,
        });
        together.set_lobby(group_lobby(true, true, Mode::Ride));
        assert!(has_row(&together, "Invite"));
        assert!(has_row(&together, "Trainers only"));

        focus(&mut together, "Course");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Course"), "Penguin Pass");

        focus(&mut together, "Bots");
        assert_eq!(detail_of(&together, "Bots"), "2");
        assert_eq!(together.handle(Command::Right), TogetherEffect::SetBots(3));
        let at_bots = together.view().selected;
        let mut none = group_lobby(true, true, Mode::Ride);
        none.bots = 0;
        together.set_lobby(none);
        assert_eq!(together.view().selected, at_bots);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        let mut full = group_lobby(true, true, Mode::Ride);
        full.bots = 8;
        together.set_lobby(full);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Bots"), "8");

        focus(&mut together, "Fish");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Fish"), "Off");
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::SetFish(true)
        );
        assert_eq!(detail_of(&together, "Fish"), "On");
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::SetFish(false)
        );

        focus(&mut together, "Powerups");
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::SetPowerups(true)
        );
        assert_eq!(detail_of(&together, "Powerups"), "On");

        focus(&mut together, "Trainers only");
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::SetTrainersOnly(true)
        );
        assert_eq!(detail_of(&together, "Trainers only"), "On");

        focus(&mut together, "Invite");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::Invite);

        focus(&mut together, "Start");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::Start);
        assert!(has_row(&together, "Start"));

        focus(&mut together, "Leave group");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::Leave);
        assert_eq!(together.page(), Page::Lobby);
        assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
        assert_eq!(together.page(), Page::Lobby);
    }

    #[test]
    fn host_removes_another_rider_only() {
        let mut together = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        together.set_lobby(group_lobby(true, true, Mode::Ride));
        move_to(&mut together, 0);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        move_to(&mut together, 1);
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::RemoveRider(1)
        );
        assert!(has_row(&together, "Bea"));
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        move_to(&mut together, 2);
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::RemoveRider(2)
        );
    }

    #[test]
    fn client_cannot_edit_and_back_leaves() {
        for steam in [false, true] {
            let mut together = Together::new(NetCaps {
                steam,
                direct: true,
            });
            together.set_lobby(group_lobby(false, true, Mode::Ride));
            assert!(!has_row(&together, "Start"));
            assert!(has_row(&together, "Trainers only"));
            if steam {
                assert!(has_row(&together, "Invite"));
                assert_eq!(detail_of(&together, "Visibility"), "Friends");
            } else {
                assert!(!has_row(&together, "Invite"));
                assert_eq!(detail_of(&together, "Visibility"), "This network");
            }
            assert_eq!(together.handle(Command::Up), TogetherEffect::None);
            assert_eq!(together.view().selected, 0);
            assert_eq!(together.handle(Command::Down), TogetherEffect::None);
            focus(&mut together, "Mode");
            assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
            assert_eq!(together.handle(Command::Left), TogetherEffect::None);
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
            assert_eq!(detail_of(&together, "Mode"), "Ride");
            focus(&mut together, "Visibility");
            assert_eq!(together.handle(Command::Left), TogetherEffect::None);
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
            move_to(&mut together, 1);
            assert_eq!(together.handle(Command::Left), TogetherEffect::None);
            focus(&mut together, "Fish");
            assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
            assert_eq!(detail_of(&together, "Fish"), "Off");
            if steam {
                focus(&mut together, "Invite");
                assert_eq!(together.handle(Command::Accept), TogetherEffect::Invite);
            }
            assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
            assert_eq!(together.page(), Page::Lobby);
        }
    }

    #[test]
    fn start_is_hidden_when_the_ride_has_begun() {
        let mut together = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        together.set_lobby(group_lobby(true, false, Mode::Race));
        assert!(!has_row(&together, "Start"));
        assert!(has_row(&together, "Laps"));
        assert!(has_row(&together, "Trainers only"));
        together.set_lobby(group_lobby(true, true, Mode::Race));
        assert!(has_row(&together, "Start"));
        together.set_lobby(group_lobby(false, true, Mode::Race));
        assert!(!has_row(&together, "Start"));
    }

    #[test]
    fn steam_down_host_has_no_steam_rows() {
        let mut together = Together::new(NetCaps {
            steam: false,
            direct: true,
        });
        together.set_lobby(group_lobby(true, true, Mode::Ride));
        assert!(!has_row(&together, "Invite"));
        assert!(has_row(&together, "Start"));
        assert!(has_row(&together, "Trainers only"));
        assert_eq!(detail_of(&together, "Visibility"), "This network");
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        focus(&mut together, "Visibility");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Visibility"), "This network");
        focus(&mut together, "Mode");
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetMode(Mode::Race)
        );
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetMode(Mode::Ride)
        );
        move_to(&mut together, 0);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        move_to(&mut together, 1);
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::RemoveRider(1)
        );
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        focus(&mut together, "Fish");
        assert_eq!(
            together.handle(Command::Accept),
            TogetherEffect::SetFish(true)
        );
        focus(&mut together, "Start");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::Start);
        assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
        assert_eq!(together.page(), Page::Lobby);
    }

    #[test]
    fn result_line_formats_finishers_and_dropouts() {
        assert_eq!(
            result_line(1, "Ada", Some(1_203.0), Some(186)),
            "1  Ada  20:03  186 W"
        );
        assert_eq!(
            result_line(1, "Ada", Some(3_723.0), Some(186)),
            "1  Ada  1:02:03  186 W"
        );
        assert_eq!(result_line(1, "Ada", None, Some(186)), "—  Ada  —");
        assert_eq!(result_line(2, "Bea", Some(65.0), None), "2  Bea  1:05");
        assert_eq!(result_line(1, "Ada", Some(3_599.0), None), "1  Ada  59:59");
        assert_eq!(
            result_line(1, "Ada", Some(3_600.0), None),
            "1  Ada  1:00:00"
        );
        assert_eq!(result_line(1, "Ada", Some(1_202.4), None), "1  Ada  20:02");
        assert_eq!(result_line(1, "Ada", Some(1_202.6), None), "1  Ada  20:03");
        assert_eq!(result_line(1, "Ada", Some(-5.0), None), "1  Ada  0:00");
        assert_eq!(result_line(1, "Ada", Some(f64::NAN), Some(10)), "—  Ada  —");
        assert_eq!(
            result_line(1, "Ada", Some(f64::INFINITY), None),
            "—  Ada  —"
        );
    }

    #[test]
    fn nearby_wraps_a_full_lap_back_beside_the_rider() {
        let own = 1_000.0;
        let lap = 5_000.0;
        let lines = nearby(
            own,
            lap,
            &[
                NearbyInput {
                    name: "Far".to_owned(),
                    distance_m: own - 40.0,
                    stale: false,
                },
                NearbyInput {
                    name: "Lap".to_owned(),
                    distance_m: own + lap + 2.0,
                    stale: true,
                },
                NearbyInput {
                    name: "Near".to_owned(),
                    distance_m: own - 8.0,
                    stale: false,
                },
            ],
        );
        assert_eq!(lines.len(), 3);
        assert_eq!(lines[0].name, "Lap");
        assert!(lines[0].ahead);
        assert_eq!(lines[0].gap_m, 2.0);
        assert!(lines[0].stale);
        assert_eq!(lines[1].name, "Near");
        assert!(!lines[1].ahead);
        assert_eq!(lines[1].gap_m, 8.0);
        assert_eq!(lines[2].name, "Far");
        assert!(!lines[2].ahead);
        assert_eq!(lines[2].gap_m, 40.0);
    }

    #[test]
    fn nearby_breaks_ties_and_skips_a_useless_lap() {
        assert!(nearby(0.0, 10.0, &[]).is_empty());
        let tied = nearby(
            0.0,
            0.0,
            &[
                NearbyInput {
                    name: "First".to_owned(),
                    distance_m: 5.0,
                    stale: false,
                },
                NearbyInput {
                    name: "Second".to_owned(),
                    distance_m: 5.0,
                    stale: false,
                },
            ],
        );
        assert_eq!(tied.len(), 2);
        assert_eq!(tied[0].name, "First");
        assert!(tied[0].ahead);
        assert_eq!(tied[0].gap_m, 5.0);
        assert_eq!(tied[1].name, "Second");
        assert!(tied[1].ahead);
        assert_eq!(tied[1].gap_m, 5.0);

        let own = 1_000.0;
        let remote = own + 400.0;
        for lap in [0.0, -10.0, f64::NAN, f64::INFINITY] {
            let lines = nearby(
                own,
                lap,
                &[NearbyInput {
                    name: "A".to_owned(),
                    distance_m: remote,
                    stale: false,
                }],
            );
            assert_eq!(lines.len(), 1, "lap {lap}");
            assert_eq!(lines[0].gap_m, 400.0);
        }

        let same = nearby(
            100.0,
            1_000.0,
            &[
                NearbyInput {
                    name: "Same".to_owned(),
                    distance_m: 100.0,
                    stale: false,
                },
                NearbyInput {
                    name: "Back".to_owned(),
                    distance_m: 90.0,
                    stale: false,
                },
            ],
        );
        assert_eq!(same.len(), 1);
        assert_eq!(same[0].name, "Back");

        let skipped = nearby(
            0.0,
            100.0,
            &[
                NearbyInput {
                    name: "Nan".to_owned(),
                    distance_m: f64::NAN,
                    stale: false,
                },
                NearbyInput {
                    name: "Ok".to_owned(),
                    distance_m: 4.0,
                    stale: false,
                },
            ],
        );
        assert_eq!(skipped.len(), 1);
        assert_eq!(skipped[0].name, "Ok");
    }

    fn nearby_input(name: &str, distance_m: f64) -> NearbyInput {
        NearbyInput {
            name: name.to_owned(),
            distance_m,
            stale: false,
        }
    }

    #[test]
    fn nearby_keeps_three_ahead_furthest_first() {
        let lines = nearby(
            1_000.0,
            5_000.0,
            &[
                nearby_input("Close", 1_100.0),
                nearby_input("Mid", 1_200.0),
                nearby_input("Far", 1_400.0),
            ],
        );
        assert_eq!(
            lines
                .iter()
                .map(|line| line.name.as_str())
                .collect::<Vec<_>>(),
            ["Far", "Mid", "Close"]
        );
        assert!(lines.iter().all(|line| line.ahead));
    }

    #[test]
    fn nearby_includes_1500_m_and_drops_1501_m() {
        let inside = nearby(0.0, 10_000.0, &[nearby_input("Edge", 1_500.0)]);
        assert_eq!(inside.len(), 1);
        assert_eq!(inside[0].name, "Edge");
        assert_eq!(inside[0].gap_m, 1_500.0);

        let outside = nearby(0.0, 10_000.0, &[nearby_input("Past", 1_501.0)]);
        assert!(outside.is_empty());
    }

    #[test]
    fn nearby_caps_at_eight_nearest() {
        let riders: Vec<NearbyInput> = (1..=9)
            .map(|n| nearby_input(&format!("R{n}"), f64::from(n) * 100.0))
            .collect();
        let lines = nearby(0.0, 10_000.0, &riders);
        assert_eq!(lines.len(), 8);
        assert_eq!(
            lines
                .iter()
                .map(|line| line.name.as_str())
                .collect::<Vec<_>>(),
            ["R8", "R7", "R6", "R5", "R4", "R3", "R2", "R1"]
        );
        assert!(lines.iter().all(|line| line.name != "R9"));
    }

    #[test]
    fn riders_chip_is_solo_or_a_count() {
        assert_eq!(riders_chip(0, false), ("Solo".to_owned(), String::new()));
        assert_eq!(riders_chip(0, true), ("Solo".to_owned(), String::new()));
        assert_eq!(riders_chip(3, true), ("Solo".to_owned(), String::new()));
        assert_eq!(riders_chip(3, false), ("Riders".to_owned(), "3".to_owned()));
    }

    #[test]
    fn toast_sentences_are_exact() {
        assert_eq!(toast("Ada", &NetNotice::Joined), "Ada joined");
        assert_eq!(toast("Ada", &NetNotice::JoinedRide), "Joined the ride");
        assert_eq!(toast("Ada", &NetNotice::Left), "Ada left");
        assert_eq!(toast("Ada", &NetNotice::Lost), "Ada lost connection");
        assert_eq!(
            toast("Ada", &NetNotice::HostLost),
            "The host lost connection"
        );
        assert_eq!(toast("Ada", &NetNotice::NewHost), "Ada is the host");
        assert_eq!(
            toast("Ada", &NetNotice::Countdown { seconds: 10 }),
            "Starting in 10 s"
        );
        assert_eq!(toast("Ada", &NetNotice::Finished), "Ada finished");
        assert_eq!(toast("Ada", &NetNotice::RidingSolo), "Riding solo");
        assert_eq!(
            toast(
                "Ada",
                &NetNotice::Refused("race already started".to_owned())
            ),
            "race already started"
        );
    }

    #[test]
    fn gap_neighbour_tag_and_roster_lines() {
        assert_eq!(format_gap_m(12.0, true), "+12 m");
        assert_eq!(format_gap_m(8.0, false), "−8 m");
        assert_eq!(format_gap_m(1_200.0, true), "+1.2 km");
        assert_eq!(format_gap_m(f64::NAN, true), MISSING);
        assert_eq!(format_signed_gap_m(-8.0), "−8 m");
        let line = NearbyLine {
            peer_index: 0,
            name: "Bea".to_owned(),
            ahead: true,
            gap_m: 12.0,
            stale: false,
        };
        assert_eq!(neighbour_line(&line), "Bea  +12 m");
        let tag = human_name_tag("Ada", false, true);
        assert_eq!(tag.text, "Ada keyboard");
        assert!(tag.stale);
        let rows = pause_roster_rows(&[
            RosterGapLine {
                name: "Near".to_owned(),
                gap_m: -5.0,
                stale: false,
            },
            RosterGapLine {
                name: "Far".to_owned(),
                gap_m: 40.0,
                stale: true,
            },
        ]);
        assert_eq!(rows[0].label, "Far");
        assert_eq!(rows[0].detail, "+40 m · weak");
        assert_eq!(rows[1].label, "Near");
        assert_eq!(rows[1].detail, "−5 m");
    }

    #[test]
    fn group_hud_hides_when_the_room_is_closed() {
        let hud = group_ride_hud(false, false, 2, 100.0, 1_000.0, 180.0, &[]);
        assert!(hud.chip_label.is_empty());
        assert!(hud.neighbours.is_empty());
    }

    #[test]
    fn group_ride_hud_returns_structured_neighbours() {
        let hud = group_ride_hud(
            true,
            false,
            2,
            1_000.0,
            5_000.0,
            180.0,
            &[
                PeerSample {
                    name: "Ahead".to_owned(),
                    distance_m: 1_012.0,
                    stale: false,
                    power_w: None,
                    bot: false,
                },
                PeerSample {
                    name: "Behind".to_owned(),
                    distance_m: 992.0,
                    stale: true,
                    power_w: None,
                    bot: false,
                },
            ],
        );
        assert_eq!(hud.chip_label, "Riders");
        assert_eq!(hud.chip_detail, "2");
        assert_eq!(hud.neighbours.len(), 3);
        assert_eq!(hud.neighbours[0].name, "Ahead");
        assert_eq!(hud.neighbours[0].gap, "+12 m");
        assert!(!hud.neighbours[0].stale);
        assert_eq!(hud.neighbours[1].name, "You");
        assert_eq!(hud.neighbours[1].gap, "180 W");
        assert!(!hud.neighbours[1].stale);
        assert_eq!(hud.neighbours[2].name, "Behind");
        assert_eq!(hud.neighbours[2].gap, "−8 m");
        assert!(hud.neighbours[2].stale);

        let no_peers = group_ride_hud(true, false, 0, 100.0, 1_000.0, 180.0, &[]);
        assert!(no_peers.neighbours.is_empty());

        let solo = group_ride_hud(true, true, 0, 100.0, 1_000.0, 180.0, &[]);
        assert!(solo.neighbours.is_empty());

        let closed = group_ride_hud(false, false, 2, 100.0, 1_000.0, 180.0, &[]);
        assert!(closed.neighbours.is_empty());
    }

    #[test]
    fn group_ride_hud_solo_bots_show_chip_and_bot_watts() {
        let hud = group_ride_hud(
            false,
            true,
            2,
            1_000.0,
            5_000.0,
            175.0,
            &[
                PeerSample {
                    name: "BotAhead".to_owned(),
                    distance_m: 1_012.0,
                    stale: false,
                    power_w: Some(186.4),
                    bot: true,
                },
                PeerSample {
                    name: "BotBehind".to_owned(),
                    distance_m: 992.0,
                    stale: false,
                    power_w: Some(210.0),
                    bot: true,
                },
            ],
        );
        assert_eq!(hud.chip_label, "Riders");
        assert_eq!(hud.chip_detail, "2");
        let ahead = hud
            .neighbours
            .iter()
            .find(|row| row.name == "BotAhead")
            .expect("BotAhead");
        let behind = hud
            .neighbours
            .iter()
            .find(|row| row.name == "BotBehind")
            .expect("BotBehind");
        assert_eq!(ahead.gap, "+12 m  186 W");
        assert_eq!(behind.gap, "−8 m  210 W");
        let you = hud
            .neighbours
            .iter()
            .find(|row| row.name == "You")
            .expect("You");
        assert_eq!(you.gap, "175 W");
    }

    #[test]
    fn group_ride_hud_human_neighbour_gap_only() {
        let hud = group_ride_hud(
            true,
            false,
            1,
            1_000.0,
            5_000.0,
            180.0,
            &[PeerSample {
                name: "Human".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: Some(200.0),
                bot: false,
            }],
        );
        let human = hud
            .neighbours
            .iter()
            .find(|row| row.name == "Human")
            .expect("Human");
        assert_eq!(human.gap, "+12 m");
    }

    #[test]
    fn group_ride_hud_duplicate_name_bot_watts_not_human() {
        let hud = group_ride_hud(
            false,
            false,
            2,
            1_000.0,
            5_000.0,
            180.0,
            &[
                PeerSample {
                    name: "Signe".to_owned(),
                    distance_m: 1_012.0,
                    stale: false,
                    power_w: Some(186.0),
                    bot: true,
                },
                PeerSample {
                    name: "Signe".to_owned(),
                    distance_m: 992.0,
                    stale: false,
                    power_w: Some(200.0),
                    bot: false,
                },
            ],
        );
        assert_eq!(hud.neighbours[0].name, "Signe");
        assert_eq!(hud.neighbours[0].gap, "+12 m  186 W");
        assert_eq!(hud.neighbours[1].name, "You");
        assert_eq!(hud.neighbours[2].name, "Signe");
        assert_eq!(hud.neighbours[2].gap, "−8 m");
    }

    #[test]
    fn group_ride_hud_mixed_nearest_bot_watts_human_gap_only() {
        let hud = group_ride_hud(
            false,
            false,
            2,
            1_000.0,
            5_000.0,
            180.0,
            &[
                PeerSample {
                    name: "Bot".to_owned(),
                    distance_m: 1_012.0,
                    stale: false,
                    power_w: Some(150.0),
                    bot: true,
                },
                PeerSample {
                    name: "Human".to_owned(),
                    distance_m: 992.0,
                    stale: false,
                    power_w: Some(220.0),
                    bot: false,
                },
            ],
        );
        let bot = hud
            .neighbours
            .iter()
            .find(|row| row.name == "Bot")
            .expect("Bot");
        let human = hud
            .neighbours
            .iter()
            .find(|row| row.name == "Human")
            .expect("Human");
        assert_eq!(bot.gap, "+12 m  150 W");
        assert_eq!(human.gap, "−8 m");
    }

    #[test]
    fn group_ride_hud_bot_missing_power_keeps_gap_only() {
        let hud = group_ride_hud(
            false,
            false,
            1,
            1_000.0,
            5_000.0,
            180.0,
            &[PeerSample {
                name: "Bot".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: None,
                bot: true,
            }],
        );
        let bot = hud
            .neighbours
            .iter()
            .find(|row| row.name == "Bot")
            .expect("Bot");
        assert_eq!(bot.gap, "+12 m");
    }

    #[test]
    fn group_ride_hud_room_open_no_peers_still_solo() {
        let hud = group_ride_hud(true, false, 0, 100.0, 1_000.0, 180.0, &[]);
        assert_eq!(hud.chip_label, "Solo");
        assert!(hud.chip_detail.is_empty());
    }

    fn peer_sample(name: &str, distance_m: f64) -> PeerSample {
        PeerSample {
            name: name.to_owned(),
            distance_m,
            stale: false,
            power_w: None,
            bot: false,
        }
    }

    #[test]
    fn group_ride_hud_you_sits_between_ahead_and_behind() {
        let hud = group_ride_hud(
            true,
            false,
            2,
            1_000.0,
            5_000.0,
            186.4,
            &[peer_sample("Ahead", 1_040.0), peer_sample("Behind", 980.0)],
        );
        assert_eq!(
            hud.neighbours
                .iter()
                .map(|row| row.name.as_str())
                .collect::<Vec<_>>(),
            ["Ahead", "You", "Behind"]
        );
        assert_eq!(hud.neighbours[1].gap, "186 W");
        assert!(!hud.neighbours[1].stale);
    }

    #[test]
    fn group_ride_hud_nobody_inside_window_keeps_the_pill() {
        let hud = group_ride_hud(
            true,
            false,
            1,
            1_000.0,
            10_000.0,
            180.0,
            &[peer_sample("Far", 2_600.0)],
        );
        assert_eq!(hud.chip_label, "Riders");
        assert_eq!(hud.chip_detail, "1");
        assert!(hud.neighbours.is_empty());
    }

    #[test]
    fn group_ride_hud_layout_geometry() {
        let layout = GROUP_RIDE_HUD_LAYOUT;
        assert_eq!(layout.right_x, 1248.0);
        assert!(layout.right_x - layout.max_card_w > 850.0 + 32.0);
        assert!(layout.min_y >= 76.0);
        assert_eq!(layout.height(0), layout.pill_h);

        let top_y = layout.min_y;
        for count in [1_usize, 2, 9] {
            let height = layout.height(count);
            let divider = layout.divider_y(top_y);
            let first_cap_top = layout.row_baseline_y(top_y, 0) - 0.70 * layout.font_size;
            assert!(first_cap_top > divider);
            let last_baseline = layout.row_baseline_y(top_y, count - 1);
            assert!(last_baseline < top_y + height);
            assert!(last_baseline > top_y);
        }
    }

    #[test]
    fn race_finished_toast_formats_elapsed_time() {
        assert_eq!(race_finished_toast(1_203_000), "Race finished in 20:03");
    }

    #[test]
    fn ordered_results_and_countdown() {
        let lines = ordered_result_lines(&[
            RaceResultEntry {
                name: "Bea".to_owned(),
                elapsed_s: Some(1_200.0),
                avg_power_w: None,
                local: false,
            },
            RaceResultEntry {
                name: "Ada".to_owned(),
                elapsed_s: Some(1_203.0),
                avg_power_w: Some(186),
                local: true,
            },
            RaceResultEntry {
                name: "Cal".to_owned(),
                elapsed_s: None,
                avg_power_w: None,
                local: false,
            },
        ]);
        assert_eq!(lines[0], "1  Bea  20:00");
        assert_eq!(lines[1], "2  Ada  20:03  186 W");
        assert_eq!(lines[2], "—  Cal  —");
        assert_eq!(start_line_text(10.5), Some("10".to_owned()));
        assert_eq!(start_line_text(10.0), Some("10".to_owned()));
        assert_eq!(start_line_text(1.2), Some("1".to_owned()));
        assert_eq!(start_line_text(0.8), Some("Go".to_owned()));
        assert_eq!(start_line_text(0.0), None);
        assert_eq!(countdown_seconds(10.4), Some(10));
    }

    #[test]
    fn jersey_cycles_for_any_rider() {
        let mut together = Together::new(NetCaps {
            steam: true,
            direct: true,
        });
        together.set_lobby(group_lobby(false, true, Mode::Ride));
        focus(&mut together, "Jersey");
        assert_eq!(detail_of(&together, "Jersey"), "Default");
        assert_eq!(
            together.handle(Command::Right),
            TogetherEffect::SetJersey("sunrise".to_owned())
        );
        assert_eq!(detail_of(&together, "Jersey"), "Sunrise");
        assert_eq!(
            together.handle(Command::Left),
            TogetherEffect::SetJersey("default".to_owned())
        );
    }

    #[test]
    fn net_status_line_matches_script_contract() {
        let snapshot = NetTraceSnapshot {
            role: NetRole::Host,
            riders: 2,
            state: NetStateLabel::Riding,
            peers_drawn: 1,
            peer_nearby: true,
        };
        assert_eq!(
            net_status_line(&snapshot),
            "PENGUIN_PASS_NET role=host riders=2 state=riding peers_drawn=1"
        );
    }

    #[test]
    fn feed_from_status_maps_room_and_lists() {
        use pp_session::{LobbyCaps, Rules, TogetherRider, TogetherStatus};

        let kits = lobby_kits();
        let status = TogetherStatus {
            caps: LobbyCaps {
                steam: false,
                direct: true,
            },
            lobby_ready: true,
            room_open: true,
            hosting: true,
            ride_state: RideState::Gathering,
            visibility: SessionVisibility::Open,
            rules: Rules {
                mode: pp_session::RideMode::Ride,
                laps: 0,
                bot_count: 2,
                fish: true,
                powerups: false,
                trainers_only: false,
                time_of_day: "auto".to_owned(),
                weather: "clear".to_owned(),
            },
            course_label: "Penguin Pass".to_owned(),
            riders: vec![TogetherRider {
                rider_id: 1,
                name: "Ada".to_owned(),
                preset: "default".to_owned(),
                kit: "default".to_owned(),
                real_trainer: true,
                local: true,
                host: true,
            }],
            ride_list: vec![],
            friends: vec![pp_session::Friend {
                id: 7,
                name: "Bea".to_owned(),
            }],
            results: vec![],
            local_rider_id: Some(1),
            start_in_s: None,
        };
        let feed = feed_from_status(&status, &kits, "default");
        assert!(feed.caps.direct);
        assert_eq!(feed.friends, vec!["Bea".to_owned()]);
        let lobby = feed.lobby.expect("lobby");
        assert!(lobby.local_is_host);
        assert_eq!(lobby.bots, 2);
        assert!(lobby.fish);
    }
}
