use crate::menu::RiderOption;
use pp_session::{RideMode, Visibility};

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
    pub mode: RideMode,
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
    pub mode: RideMode,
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
    SetMode(RideMode),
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
pub(crate) enum HubAction {
    Host,
    Friends,
    Find,
    RideNow,
    Address,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum LobbyItem {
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
pub(crate) enum Switch {
    Fish,
    Powerups,
    Trainers,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RangeField {
    Laps,
    Bots,
}

pub(crate) struct Body {
    pub(crate) rows: Vec<Row>,
    pub(crate) detail: String,
    pub(crate) cursor: Option<usize>,
    pub(crate) index: usize,
}
