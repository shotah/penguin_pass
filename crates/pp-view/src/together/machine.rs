use crate::menu::Command;

use super::address::{self, ADDRESS_ERROR, DEFAULT_ADDRESS, MAX_ADDRESS_CHARS};
use super::rows::{
    clamped, cycled_visibility, effect_on_accept, hub_actions, hub_rows, increase, lobby_items,
    lobby_rows, move_selection, names_to_rows, page_title, ride_rows, step_range, toggled_mode,
};
use super::types::{
    Body, HubAction, ListedRide, LobbyItem, LobbyModel, NetCaps, Page, RangeField, Row, Switch,
    TogetherEffect, TogetherView,
};
use super::{MAX_BOTS, MAX_LAPS, MIN_LAPS, STEAM_DOWN_DETAIL};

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
        let len = address::char_count(&self.address);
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
                let len = address::char_count(&self.address);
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
        let len = address::char_count(&self.address);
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
        let len = address::char_count(&self.address);
        if self.address_cursor >= len {
            if self.address.is_empty() {
                return;
            }
            address::pop_char(&mut self.address);
            let len = address::char_count(&self.address);
            self.address_cursor = len.saturating_sub(1);
            self.address_error = false;
            return;
        }
        self.cycle_address(false);
    }

    fn cycle_address(&mut self, next: bool) {
        let index = self.address_cursor;
        let current = self.address.chars().nth(index).unwrap_or('0');
        self.address =
            address::replace_char(&self.address, index, address::cycle_symbol(current, next));
        self.address_error = false;
    }

    fn address_accept(&mut self) -> TogetherEffect {
        if address::valid_address(&self.address) {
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
        let len = address::char_count(&self.address);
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

#[cfg(test)]
#[path = "tests.rs"]
mod tests;
