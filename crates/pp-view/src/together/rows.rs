use crate::menu::Command;
use pp_session::{RideMode, Visibility};

use super::types::{
    HubAction, ListedRide, LobbyItem, LobbyModel, LobbyRider, NetCaps, Page, Row, TogetherEffect,
};

pub(crate) fn page_title(page: Page) -> &'static str {
    match page {
        Page::Hub => "Ride together",
        Page::Friends => "Friends riding",
        Page::Find => "Find a ride",
        Page::Address => "Join an address",
        Page::Lobby => "Lobby",
    }
}

pub(crate) fn hub_actions(caps: NetCaps) -> Vec<HubAction> {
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

pub(crate) fn hub_rows(caps: NetCaps) -> Vec<Row> {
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

pub(crate) fn names_to_rows(names: &[String]) -> Vec<Row> {
    names
        .iter()
        .map(|name| Row {
            label: name.clone(),
            detail: String::new(),
        })
        .collect()
}

pub(crate) fn ride_rows(rides: &[ListedRide]) -> Vec<Row> {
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

pub(crate) fn lobby_items(steam: bool, model: &LobbyModel) -> Vec<LobbyItem> {
    let mut items = Vec::with_capacity(model.riders.len() + 12);
    for index in 0..model.riders.len() {
        items.push(LobbyItem::Rider(index));
    }
    items.push(LobbyItem::Jersey);
    items.push(LobbyItem::Course);
    items.push(LobbyItem::Mode);
    items.push(LobbyItem::Visibility);
    if model.mode == RideMode::Race {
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

pub(crate) fn lobby_rows(steam: bool, model: &LobbyModel) -> Vec<Row> {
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

fn mode_name(mode: RideMode) -> &'static str {
    match mode {
        RideMode::Ride => "Ride",
        RideMode::Race => "Race",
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

pub(crate) fn toggled_mode(mode: RideMode) -> RideMode {
    match mode {
        RideMode::Ride => RideMode::Race,
        RideMode::Race => RideMode::Ride,
    }
}

pub(crate) fn cycled_visibility(visibility: Visibility, increase: bool) -> Visibility {
    match (visibility, increase) {
        (Visibility::Invite, true) | (Visibility::Open, false) => Visibility::Friends,
        (Visibility::Friends, true) | (Visibility::Invite, false) => Visibility::Open,
        (Visibility::Open, true) | (Visibility::Friends, false) => Visibility::Invite,
    }
}

pub(crate) fn step_range(value: u8, min: u8, max: u8, increase: bool) -> Option<u8> {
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

pub(crate) fn increase(command: Command) -> Option<bool> {
    match command {
        Command::Right => Some(true),
        Command::Left => Some(false),
        Command::Up | Command::Down | Command::Accept | Command::Back => None,
    }
}

pub(crate) fn effect_on_accept(command: Command, effect: TogetherEffect) -> TogetherEffect {
    if command == Command::Accept {
        effect
    } else {
        TogetherEffect::None
    }
}

pub(crate) fn clamped(index: usize, len: usize) -> usize {
    if len == 0 { 0 } else { index.min(len - 1) }
}

pub(crate) fn move_selection(index: &mut usize, len: usize, down: bool) {
    if len == 0 {
        *index = 0;
        return;
    }
    if *index >= len {
        *index = len - 1;
    }
    crate::cursor::move_list_index(index, len, down, crate::cursor::ListIndexMoveMode::Clamp);
}
