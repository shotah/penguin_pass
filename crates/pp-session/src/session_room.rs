#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn host_room(&mut self, io: Box<dyn pp_net::HostIo>) {
        if self.phase == RidePhase::Ended {
            return;
        }
        if self.refuse_endless_together() {
            return;
        }
        self.open_host_room(io);
    }

    pub(in crate::session) fn open_host_room(&mut self, io: Box<dyn pp_net::HostIo>) {
        if self.refuse_endless_together() {
            return;
        }
        self.leave_room_internal(false);
        self.prepare_for_room();
        let seat = crate::room::Seat::host(
            self.room_rules(),
            self.course_payload(),
            self.local_identity(),
            io,
        );
        self.room = Some(seat);
        self.last_room_identity = Some(self.local_identity());
    }

    /// Join a room and wait on the start line.
    ///
    /// The hello uses the same identity as [`Self::host_room`]. `previous_rider_id`
    /// asks for an id this rider already had, after a drop or a hand-over.
    /// Does nothing when the phase is [`RidePhase::Ended`], and drops `io`.
    pub fn join_room(&mut self, io: Box<dyn pp_net::ClientIo>, previous_rider_id: Option<u8>) {
        if self.refuse_endless_together() {
            return;
        }
        self.join_room_inner(io, previous_rider_id, true);
    }

    /// Ask the host room to start. The release is ten seconds ahead on the host clock.
    ///
    /// A client ignores this. [`Self::tick`] calls [`Self::begin_ride`] when the
    /// room's ride state becomes riding, which is how the countdown lets go.
    pub fn start_together(&mut self) {
        if let Some(seat) = self.room.as_mut() {
            seat.start();
        }
    }

    /// Leave the room. The ride, the trainer, the FIT recorder, and the course stay.
    ///
    /// A client sends bye. The host closes the room. The bike is not reset.
    pub fn leave_room(&mut self) {
        self.leave_room_internal(true);
    }

    pub(in crate::session) fn leave_room_internal(&mut self, restore_guest: bool) {
        if let Some(seat) = self.room.take() {
            seat.disconnect();
        }
        self.last_room_identity = None;
        self.room_sky = None;
        self.room_course_fp = None;
        self.room_race_finished = false;
        self.room_finish_announced.clear();
        if restore_guest {
            self.restore_guest_prefs();
        }
    }

    /// Copy this host room for another client and drop it here.
    ///
    /// `None` when this session is not the host. The old host is leaving.
    #[must_use]
    pub fn handover_room(&mut self) -> Option<pp_net::Handover> {
        let seat = self.room.take()?;
        match seat.into_handover() {
            Ok(handover) => Some(handover),
            Err(seat) => {
                self.room = Some(seat);
                None
            }
        }
    }

    /// Continue `handover` as the host, keeping this client's rider id.
    ///
    /// Does nothing unless this session is a client that already has a rider
    /// id. The client room is then replaced by the new host room.
    pub fn become_host(&mut self, handover: pp_net::Handover, io: Box<dyn pp_net::HostIo>) {
        let Some(seat) = self.room.take() else {
            return;
        };
        match seat.into_host(handover, io) {
            Ok(host) => self.room = Some(host),
            Err(seat) => self.room = Some(seat),
        }
    }

    /// Smoothed remote riders. Empty when this session has no room.
    #[must_use]
    pub fn room_peers(&self) -> Vec<pp_net::RemoteView> {
        self.room
            .as_ref()
            .map(crate::room::Seat::remotes)
            .unwrap_or_default()
    }

    /// Rider id in the room, once this session has one.
    ///
    /// The host has an id when the room opens. A client has one after the
    /// welcome. Pass it as `previous_rider_id` to [`Self::join_room`] after a
    /// hand-over.
    #[must_use]
    pub fn room_rider_id(&self) -> Option<u8> {
        self.room.as_ref().and_then(crate::room::Seat::rider_id)
    }

    /// Install a lobby backend, or clear it.
    ///
    /// The tick polls it without blocking, the same way it polls a heart-rate
    /// factory.
    pub fn set_lobby(&mut self, lobby: Option<Box<dyn pp_net::Lobby>>) {
        if lobby.is_none() {
            self.together_leave();
        }
        self.lobby = lobby;
    }

    /// Create a gathering room through the lobby.
    pub fn together_host(&mut self, visibility: pp_net::Visibility) {
        if self.refuse_endless_together() {
            return;
        }
        self.lobby_visibility = visibility;
        self.lobby_engaged = true;
        self.lobby_role = Some(LobbyRole::Host);
        let rules = self.room_rules();
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.host(&rules, visibility);
    }

    /// Join a ride through the lobby.
    pub fn together_join(&mut self, target: pp_net::JoinTarget) {
        if self.refuse_endless_together() {
            return;
        }
        self.join_target = Some(target.clone());
        self.reconnect_rider_id = self.room_rider_id();
        self.lobby_engaged = true;
        self.lobby_role = Some(LobbyRole::Join);
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.join(target);
    }

    /// Leave the lobby and close any open room.
    pub fn together_leave(&mut self) {
        self.leave_room_internal(true);
        self.join_target = None;
        self.reconnect_deadline_s = None;
        self.solo_after_reconnect = false;
        self.ride_listings.clear();
        self.fake_riders = None;
        self.lobby_role = None;
        if self.lobby_engaged {
            if let Some(lobby) = self.lobby.as_mut() {
                lobby.leave();
            }
            self.lobby_engaged = false;
            self.drain_lobby_events();
        }
    }

    /// Ask the lobby for a fresh public ride list.
    pub fn together_refresh_list(&mut self) {
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.list(&pp_net::RideFilter {
            proto: pp_net::PROTOCOL_VERSION,
            min_free_slots: 1,
        });
    }

    /// Invite one friend into the current lobby.
    pub fn together_invite(&mut self, friend: pp_net::PeerId) {
        let Some(lobby) = self.lobby.as_mut() else {
            return;
        };
        lobby.invite(friend);
    }

    /// Change who may join while this session hosts through the lobby.
    pub fn together_set_visibility(&mut self, visibility: pp_net::Visibility) {
        self.lobby_visibility = visibility;
    }

    /// Change shared mode and laps while gathering.
    ///
    /// Host only. Guests get an error string.
    pub fn together_set_rules(&mut self, rules: pp_net::Rules) -> Result<(), String> {
        let Some(seat) = self.room.as_mut() else {
            return Err("No room is open.".to_owned());
        };
        if !seat.is_host() {
            return Err("Only the host can change the rules.".to_owned());
        }
        if !seat.merge_rules(rules.clone()) {
            return Err("Only the host can change the rules.".to_owned());
        }
        let applied = seat.room_rules();
        self.apply_room_rules(&applied);
        Ok(())
    }

    /// Remove one rider from the host room.
    pub fn together_kick(&mut self, rider_id: u8) -> Result<(), String> {
        let Some(seat) = self.room.as_mut() else {
            return Err("No room is open.".to_owned());
        };
        if !seat.is_host() {
            return Err("Only the host can remove a rider.".to_owned());
        }
        seat.remove_rider(rider_id);
        Ok(())
    }

    /// Ride-together read model for menus and HUD.
    #[must_use]
    pub fn together(&self) -> crate::room::TogetherStatus {
        let caps = self
            .lobby
            .as_ref()
            .map(|lobby| lobby.caps())
            .unwrap_or(pp_net::LobbyCaps {
                steam: false,
                direct: false,
            });
        let friends = self
            .lobby
            .as_ref()
            .map(|lobby| lobby.friends())
            .unwrap_or_default();
        let room_open = self.room.is_some();
        let hosting = self.room.as_ref().is_some_and(crate::room::Seat::is_host);
        let ride_state = self
            .room
            .as_ref()
            .map(crate::room::Seat::ride_state)
            .unwrap_or(pp_net::RideState::Gathering);
        let rules = self
            .room
            .as_ref()
            .map(crate::room::Seat::room_rules)
            .unwrap_or_else(|| self.room_rules());
        let course_label = self
            .room
            .as_ref()
            .map(crate::room::Seat::course_label)
            .unwrap_or_else(|| self.active_course_label_with_direction());
        let local_id = self.room_rider_id();
        let host_id = self
            .room
            .as_ref()
            .and_then(|seat| seat.rider_id().filter(|_| hosting))
            .or_else(|| {
                self.room.as_ref().and_then(|seat| {
                    seat.roster()
                        .iter()
                        .find(|row| row.peer_id == pp_net::HOST_PEER_ID)
                        .map(|row| row.rider_id)
                })
            });
        let riders = self
            .room
            .as_ref()
            .map(|seat| {
                seat.roster()
                    .iter()
                    .map(|row| crate::room::TogetherRider {
                        rider_id: row.rider_id,
                        name: row.name.clone(),
                        preset: row.preset.clone(),
                        kit: row.kit.clone(),
                        real_trainer: row.real_trainer,
                        local: local_id == Some(row.rider_id),
                        host: host_id == Some(row.rider_id),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let results = self
            .room
            .as_ref()
            .map(|seat| {
                seat.results()
                    .rows
                    .iter()
                    .map(|row| crate::room::TogetherResult {
                        rider_id: row.rider_id,
                        name: row.name.clone(),
                        elapsed_ms: row.elapsed_ms,
                        avg_power_w: row.avg_power_w,
                        local: local_id == Some(row.rider_id),
                    })
                    .collect()
            })
            .unwrap_or_default();
        let start_in_s = self.room.as_ref().and_then(|seat| {
            let start_ms = seat.start_at_ms()?;
            let now_ms = seat.clock_ms();
            let delta_ms = start_ms.wrapping_sub(now_ms);
            Some(f64::from(delta_ms) / 1000.0)
        });
        crate::room::TogetherStatus {
            caps,
            lobby_ready: self.lobby.is_some(),
            room_open,
            hosting,
            ride_state,
            visibility: self.lobby_visibility,
            rules,
            course_label,
            riders,
            ride_list: self.ride_listings.clone(),
            friends,
            results,
            local_rider_id: local_id,
            start_in_s,
        }
    }

    /// Host on the memory pipe and add scripted in-process guests.
    pub fn host_fake_riders(&mut self, count: u8) {
        if self.lobby_engaged {
            self.together_leave();
        } else {
            self.leave_room_internal(false);
            self.fake_riders = None;
            self.join_target = None;
            self.reconnect_deadline_s = None;
            self.solo_after_reconnect = false;
            self.ride_listings.clear();
            self.lobby_role = None;
        }
        let net = pp_net::MemoryNet::new(pp_net::Faults::reliable());
        let hello = self.hello(None);
        self.open_host_room(net.host_io());
        let fake = crate::room::FakeRiders::spawn(count, &net, &hello);
        self.fake_riders = Some((net, fake));
    }

    /// Time of day for atmosphere while riding in a room.
    pub(in crate::session) fn prepare_for_room(&mut self) {
        if self.phase == RidePhase::Riding {
            self.finish_play();
            self.save_ride();
        }
        self.hold_at_start();
    }

    pub(in crate::session) fn snapshot_guest_prefs(&mut self) {
        if self.guest_prefs.is_some() {
            return;
        }
        self.guest_prefs = Some(crate::room::GuestPrefs {
            course: self.settings.course.clone(),
            course_reversed: self.settings.course_reversed,
            time_of_day: self.settings.time_of_day.clone(),
            weather: self.settings.weather.clone(),
            arcade: self.settings.arcade,
            bots_count: self.settings.bots_count,
        });
    }

    pub(in crate::session) fn restore_guest_prefs(&mut self) {
        let Some(prefs) = self.guest_prefs.take() else {
            return;
        };
        self.settings.course = prefs.course.clone();
        self.settings.course_reversed = prefs.course_reversed;
        self.settings.time_of_day = prefs.time_of_day;
        self.settings.weather = prefs.weather;
        self.settings.arcade = prefs.arcade;
        self.settings.bots_count = prefs.bots_count;
        let name = self.active_course_label_with_direction();
        if let Ok(road) =
            course_sel::build_road(&prefs.course, prefs.course_reversed, &self.custom_routes)
        {
            match road {
                BuiltRoad::Course(course) => {
                    self.install_guest_course(*course);
                    self.choice = prefs.course;
                }
                road => {
                    self.commit_road(road, prefs.course.clone());
                }
            }
            self.events.push(RideEvent::RoomCourseInstalled { name });
        } else if self.choice != prefs.course {
            self.choice = prefs.course;
        }
        if let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
    }

    pub(in crate::session) fn poll_lobby(&mut self) {
        if self.phase == RidePhase::Ended {
            return;
        }
        self.drain_lobby_events();
    }

    pub(in crate::session) fn drain_lobby_events(&mut self) {
        let events = {
            let Some(lobby) = self.lobby.as_mut() else {
                return;
            };
            lobby.poll()
        };
        for event in events {
            self.on_lobby_event(event);
        }
    }

    pub(in crate::session) fn on_lobby_event(&mut self, event: pp_net::LobbyEvent) {
        match event {
            pp_net::LobbyEvent::Joined => {
                self.lobby_engaged = true;
                let Some(lobby) = self.lobby.as_mut() else {
                    return;
                };
                match self.lobby_role {
                    Some(LobbyRole::Host) => {
                        if let Some(io) = lobby.take_host_io() {
                            self.open_host_room(io);
                        }
                    }
                    Some(LobbyRole::Join) => {
                        if let Some(io) = lobby.take_client_io() {
                            let previous = self.reconnect_rider_id.or(self.room_rider_id());
                            let reset = self.reconnect_deadline_s.is_none();
                            self.join_room_inner(io, previous, reset);
                        }
                    }
                    None => {}
                }
                self.lobby_role = None;
            }
            pp_net::LobbyEvent::Listed(rows) => self.ride_listings = rows,
            pp_net::LobbyEvent::Failed(reason) => {
                self.events.push(RideEvent::LobbyFailed { reason });
            }
            pp_net::LobbyEvent::Left => {
                if self.reconnect_deadline_s.is_none() && self.lobby_engaged {
                    self.leave_room_internal(true);
                    self.fake_riders = None;
                    self.lobby_role = None;
                    self.lobby_engaged = false;
                }
            }
            pp_net::LobbyEvent::OwnerChanged { .. } => {
                let io_host = {
                    #[cfg(test)]
                    let test_io = self.test_owner_host_io();
                    #[cfg(not(test))]
                    let test_io: Option<Box<dyn pp_net::HostIo>> = None;
                    test_io.or_else(|| self.lobby.as_mut()?.take_host_io())
                };
                if let Some(io) = io_host {
                    let Some(seat) = self.room.take() else {
                        return;
                    };
                    let crate::room::Seat::Client(client) = seat else {
                        self.room = Some(seat);
                        return;
                    };
                    let handover = {
                        #[cfg(test)]
                        let pending = self.test_owner_handover.take();
                        #[cfg(not(test))]
                        let pending: Option<pp_net::Handover> = None;
                        pending.or_else(|| client.handover())
                    };
                    let Some(handover) = handover else {
                        self.room = Some(crate::room::Seat::Client(client));
                        return;
                    };
                    match crate::room::Seat::Client(client).into_host(handover, io) {
                        Ok(host) => {
                            self.room = Some(host);
                            self.last_room_identity = Some(self.local_identity());
                            self.reconnect_deadline_s = None;
                            self.lobby_engaged = true;
                        }
                        Err(seat) => self.room = Some(seat),
                    }
                } else {
                    #[cfg(test)]
                    let test_client = self.test_owner_client_io();
                    #[cfg(not(test))]
                    let test_client: Option<Box<dyn pp_net::ClientIo>> = None;
                    let io_client = test_client.or_else(|| self.lobby.as_mut()?.take_client_io());
                    if let Some(io) = io_client {
                        if self.phase == RidePhase::Riding
                            && let Some(id) = self.room_rider_id()
                        {
                            self.reconnect_rider_id = Some(id);
                        }
                        let previous = self.reconnect_rider_id.or(self.room_rider_id());
                        let reset = self.phase != RidePhase::Riding;
                        self.join_room_inner(io, previous, reset);
                    }
                }
            }
            pp_net::LobbyEvent::InviteAccepted { .. } => {}
        }
    }

    pub(in crate::session) fn join_room_inner(
        &mut self,
        io: Box<dyn pp_net::ClientIo>,
        previous_rider_id: Option<u8>,
        reset_bike: bool,
    ) {
        if self.phase == RidePhase::Ended {
            return;
        }
        if reset_bike && self.refuse_endless_together() {
            return;
        }
        if reset_bike {
            self.snapshot_guest_prefs();
            self.leave_room_internal(false);
            self.prepare_for_room();
        } else {
            self.leave_room_internal(false);
        }
        let hello = self.hello(previous_rider_id);
        self.join_previous_rider_id = previous_rider_id;
        self.room = Some(crate::room::Seat::client(io, hello));
        self.last_room_identity = Some(self.local_identity());
        self.reconnect_rider_id = previous_rider_id;
    }

    pub(in crate::session) fn publish_lobby_summary(&mut self) {
        if self.lobby.is_none() || !self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            return;
        }
        let summary = self.ride_summary();
        let changed = self.published_summary.as_ref() != Some(&summary);
        let due = self.clock_s - self.last_publish_s >= 1.0;
        if (changed || due)
            && let Some(lobby) = self.lobby.as_mut()
        {
            lobby.publish(&summary);
            self.published_summary = Some(summary);
            self.last_publish_s = self.clock_s;
        }
    }

    pub(in crate::session) fn ride_summary(&self) -> pp_net::RideSummary {
        let facts = self.course_facts();
        let riders = u8::try_from(
            self.room
                .as_ref()
                .map(crate::room::Seat::roster_len)
                .unwrap_or(1),
        )
        .unwrap_or(pp_net::MAX_RIDERS);
        let state = self
            .room
            .as_ref()
            .map(crate::room::Seat::ride_state)
            .unwrap_or(pp_net::RideState::Gathering);
        let state_word = match state {
            pp_net::RideState::Gathering => "gathering",
            pp_net::RideState::Riding => "riding",
            pp_net::RideState::Finished => "finished",
        };
        let mode = match self.room_rules().mode {
            pp_net::RideMode::Ride => "ride",
            pp_net::RideMode::Race => "race",
        };
        let profile = self.settings.rider_profile();
        let pace = if profile.rider_mass_kg > 0.0 {
            f32::from(self.settings.ftp_w) / profile.rider_mass_kg
        } else {
            0.0
        };
        pp_net::RideSummary {
            pp: 1,
            proto: pp_net::PROTOCOL_VERSION,
            build: env!("CARGO_PKG_VERSION").to_owned(),
            mode: mode.to_owned(),
            state: state_word.to_owned(),
            course: self.active_course_label(),
            km: (facts.length_m / 1_000.0).round() as u16,
            ascent: facts.total_ascent_m.round() as u16,
            // The room already holds the payload. Building it again here would
            // generate the whole route on every tick.
            fingerprint: self
                .room
                .as_ref()
                .map_or(0, crate::room::Seat::course_fingerprint),
            pace,
            riders,
            max_riders: pp_net::MAX_RIDERS,
        }
    }

    pub(in crate::session) fn sync_room_identity(&mut self) {
        if self.room.is_none() {
            return;
        }
        let identity = self.local_identity();
        if self.last_room_identity.as_ref() == Some(&identity) {
            return;
        }
        if let Some(seat) = self.room.as_mut() {
            seat.set_local_identity(identity.clone());
        }
        self.last_room_identity = Some(identity);
    }

    pub(in crate::session) fn poll_room(&mut self, dt_s: f64) {
        if let Some((_net, fake)) = self.fake_riders.as_mut() {
            fake.tick(dt_s);
        }
        self.poll_room_reconnect();
        let events = {
            let Some(seat) = self.room.as_mut() else {
                return;
            };
            seat.tick(dt_s);
            seat.take_events()
        };
        let mut leave = false;
        let mut drop_room = false;
        for event in events {
            match self.on_room_event(event) {
                RoomFollow::Keep => {}
                RoomFollow::Leave => leave = true,
                RoomFollow::Drop => drop_room = true,
            }
        }
        if leave {
            self.leave_room();
        } else if drop_room {
            self.room = None;
        }
        let riding = self
            .room
            .as_ref()
            .is_some_and(|seat| seat.ride_state() == pp_net::RideState::Riding);
        if riding && self.phase == RidePhase::Ready {
            self.begin_ride();
        }
    }

    pub(in crate::session) fn on_room_event(&mut self, event: pp_net::RoomEvent) -> RoomFollow {
        match event {
            pp_net::RoomEvent::PeerJoined { name, .. } => {
                self.events.push(RideEvent::RiderJoined { name });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::PeerLeft { rider_id, name, .. } => {
                self.events.push(RideEvent::RiderLeft { name });
                if self.room.as_ref().is_some_and(crate::room::Seat::is_host)
                    && self.room.as_ref().is_some_and(|seat| {
                        seat.ride_state() == pp_net::RideState::Riding
                            && seat.room_rules().mode == pp_net::RideMode::Race
                    })
                    && let Some(seat) = self.room.as_mut()
                {
                    seat.note_dropout(rider_id);
                }
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Lost { name } => {
                self.events.push(RideEvent::RiderLost { name });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Countdown { start_at_ms } => {
                self.events.push(RideEvent::RideCountdown { start_at_ms });
                RoomFollow::Keep
            }
            pp_net::RoomEvent::RidingSolo => {
                if self.reconnect_deadline_s.is_some() && !self.reconnect_expired() {
                    RoomFollow::Keep
                } else {
                    if !self.solo_after_reconnect {
                        self.events.push(RideEvent::RidingSolo);
                        self.solo_after_reconnect = true;
                    }
                    RoomFollow::Drop
                }
            }
            pp_net::RoomEvent::Refused(reason) => {
                self.events.push(RideEvent::RoomRefused {
                    reason: reason.to_string(),
                });
                RoomFollow::Drop
            }
            pp_net::RoomEvent::HostGone => {
                self.events.push(RideEvent::HostLost);
                self.begin_host_reconnect();
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Welcomed => {
                if self.accept_welcome() {
                    self.reconnect_deadline_s = None;
                    self.solo_after_reconnect = false;
                    self.events.push(RideEvent::RoomJoined);
                    RoomFollow::Keep
                } else {
                    self.events.push(RideEvent::RoomRefused {
                        reason: "The course could not be built.".to_owned(),
                    });
                    RoomFollow::Leave
                }
            }
            pp_net::RoomEvent::Rules(rules) => {
                self.apply_room_rules(&rules);
                RoomFollow::Keep
            }
            pp_net::RoomEvent::Results(results) => {
                self.note_room_results(&results);
                RoomFollow::Keep
            }
            pp_net::RoomEvent::BotsReset => RoomFollow::Keep,
            pp_net::RoomEvent::Course(payload) => {
                if self.accept_payload(&payload) {
                    RoomFollow::Keep
                } else {
                    self.events.push(RideEvent::RoomRefused {
                        reason: "The course could not be built.".to_owned(),
                    });
                    RoomFollow::Leave
                }
            }
        }
    }

    pub(in crate::session) fn maybe_race_finish(&mut self, frame: &Telemetry) {
        if self.room_race_finished || self.phase != RidePhase::Riding {
            return;
        }
        let Some(seat) = self.room.as_ref() else {
            return;
        };
        let rules = seat.room_rules();
        if rules.mode != pp_net::RideMode::Race || rules.laps < 1 {
            return;
        }
        let lap_m = self.ride.path().length_m().unwrap_or(0.0);
        if !lap_m.is_finite() || lap_m <= 0.0 {
            return;
        }
        let finish_m = f64::from(rules.laps) * lap_m;
        if frame.distance_m + 0.5 < finish_m {
            return;
        }
        let Some(start_ms) = seat.start_at_ms() else {
            return;
        };
        let clock_ms = seat.clock_ms();
        let elapsed_ms = clock_ms.wrapping_sub(start_ms);
        let distance_cm = (frame.distance_m * 100.0).round() as u32;
        let avg_power_w = self
            .stats
            .summary(frame)
            .average_power_w
            .round()
            .clamp(0.0, f32::from(u16::MAX)) as u16;
        self.room_race_finished = true;
        if let Some(seat) = self.room.as_mut() {
            seat.finish_race(elapsed_ms, distance_cm, avg_power_w);
        }
        self.events.push(RideEvent::RaceFinished { elapsed_ms });
        if let Some(id) = self.room_rider_id() {
            self.room_finish_announced.insert(id);
        }
    }

    pub(in crate::session) fn room_is_client(&self) -> bool {
        self.room.as_ref().is_some_and(crate::room::Seat::is_client)
    }

    pub(in crate::session) fn submit_rider(&mut self, frame: &Telemetry) {
        let Some(clock_ms) = self.room.as_ref().map(crate::room::Seat::clock_ms) else {
            return;
        };
        let ready = self.phase == RidePhase::Ready;
        let distance_m = if ready { 0.0 } else { frame.distance_m };
        let speed_mps = if ready { 0.0 } else { frame.speed_mps };
        let seq = self.state_seq;
        self.state_seq = self.state_seq.wrapping_add(1);
        let state = pp_net::RiderState::from_quantities(pp_net::RiderQuantities {
            seq,
            clock_ms,
            distance_m,
            speed_mps,
            power_w: frame.power_w,
            cadence_rpm: frame.cadence_rpm.unwrap_or(0.0),
            heart_bpm: if self.settings.share_heart {
                f32::from(frame.heart_rate_bpm.unwrap_or(0))
            } else {
                0.0
            },
            slot: self.play_state.lane(),
            flags: pp_net::RiderFlags {
                standing: false,
                coasting: frame.power_w <= 0.0,
                powerup: self.powerup_active(),
                finished: self.room_race_finished,
                trainer_down: self.trainer_down(),
            },
        });
        if let Some(seat) = self.room.as_mut() {
            seat.submit(state);
        }
    }

    pub(in crate::session) fn publish_host_bots(&mut self) {
        if !self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            return;
        }
        let locals = self.group.bots();
        let humans = self
            .room
            .as_ref()
            .map(crate::room::Seat::roster_len)
            .unwrap_or(0);
        let slots = usize::from(pp_net::MAX_OCCUPANTS).saturating_sub(humans);
        self.bot_seq = self.bot_seq.wrapping_add(1);
        let seq = self.bot_seq;
        let clock_ms = self
            .room
            .as_ref()
            .map(crate::room::Seat::clock_ms)
            .unwrap_or(0);
        let mut bots = Vec::new();
        let mut states = Vec::new();
        for (index, bot) in locals.iter().take(slots).enumerate() {
            let Ok(offset) = u8::try_from(index) else {
                break;
            };
            let Some(id) = 17u8.checked_add(offset) else {
                break;
            };
            bots.push(pp_net::BotDesc {
                id,
                name: bot.name.clone(),
                preset: bot.preset.clone(),
                kit: bot.kit.clone(),
                pace_wkg: bot.pace_wkg,
            });
            states.push((id, bot_rider_state(bot, seq, clock_ms)));
        }
        if let Some(seat) = self.room.as_mut() {
            seat.publish_bots(bots, states);
        }
    }
}
