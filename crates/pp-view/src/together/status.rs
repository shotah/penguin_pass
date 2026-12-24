use crate::menu::RiderOption;
use pp_session::{RideMode, RideState, Rules, TogetherStatus};

use super::types::{ListedRide, LobbyModel, LobbyRider, NetCaps};
use super::{MAX_BOTS, MAX_LAPS, MIN_LAPS};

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
    rules.mode = model.mode;
    rules.laps = if model.mode == RideMode::Race {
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

fn lobby_from_status(
    status: &TogetherStatus,
    kits: &[RiderOption],
    settings_kit: &str,
    gathering: bool,
) -> LobbyModel {
    LobbyModel {
        local_is_host: status.hosting,
        gathering,
        mode: status.rules.mode,
        visibility: status.visibility,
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
        RideMode::Race
    } else {
        RideMode::Ride
    };
    ListedRide {
        course: row.course.clone(),
        mode,
        riders: u32::from(row.riders),
        capacity: u32::from(row.max_riders),
    }
}
