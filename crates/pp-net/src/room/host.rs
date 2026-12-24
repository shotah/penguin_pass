use std::collections::{HashMap, HashSet, VecDeque};
use std::time::Duration;

use renet::{ClientId, RenetServer, ServerEvent};

use crate::io::HostIo;
use crate::limits::{COUNTDOWN_MS, LOST_AFTER_MS, MAX_OCCUPANTS, MAX_RIDERS, SAMPLE_PERIOD_MS};
use crate::smooth::{RemoteView, Smoother};
use crate::wire::{
    BotDesc, BotRoster, CHANNEL_CLOCK, CHANNEL_RELIABLE, CHANNEL_STATE, Countdown, CoursePayload,
    Finish, HOST_PEER_ID, Hello, Message, PROTOCOL_VERSION, Pong, Refuse, RefuseReason, ResultRow,
    Results, RideMode, RideState, RiderInfo, RiderState, Roster, Rules, Snapshot, SnapshotEntry,
    Welcome, channel_of, decode, encode_with_version,
};

use super::shared::{NullIo, accept_tick, connection_config};
use super::{Handover, LocalIdentity, RoomEvent};

/// The lobby owner's room. It owns the renet server, the roster, and the clock.
pub struct HostRoom {
    server: RenetServer,
    io: Option<Box<dyn HostIo>>,
    rules: Rules,
    course: CoursePayload,
    identity: LocalIdentity,
    local_id: u8,
    clock_ms: u32,
    ride_state: RideState,
    start_at_ms: Option<u32>,
    roster: Vec<RiderInfo>,
    by_client: HashMap<ClientId, u8>,
    client_of: HashMap<u8, ClientId>,
    connected: HashSet<u8>,
    banned: HashSet<ClientId>,
    client_states: HashMap<u8, RiderState>,
    local_state: Option<RiderState>,
    bots: Vec<BotDesc>,
    bot_states: HashMap<u8, RiderState>,
    results: Results,
    smoother: Smoother,
    pending_apply: Vec<(u8, RiderState)>,
    events: VecDeque<RoomEvent>,
    kick_after_pump: Vec<ClientId>,
    snap_ms: u32,
    tick_remainder_ms: f64,
    disconnected_at: HashMap<u8, u32>,
    last_heard_ms: HashMap<u8, u32>,
    wire_version: u8,
}

impl HostRoom {
    /// Start a room that is already gathering. The host is rider `1` and is
    /// on the roster before anyone joins.
    ///
    /// `identity` is required so a test cannot forget the host's name.
    /// [`Self::set_local_identity`] updates it later.
    pub fn new(
        rules: Rules,
        course: CoursePayload,
        identity: LocalIdentity,
        io: Box<dyn HostIo>,
    ) -> Self {
        let mut room = Self::empty(rules, course, identity, 1, io);
        room.clock_ms = 0;
        room.upsert_local();
        room
    }

    /// Replace the host's name, preset, kit, and trainer flag, including the roster row.
    pub fn set_local_identity(&mut self, identity: LocalIdentity) {
        self.identity = LocalIdentity {
            name: crate::wire::sanitise_name(&identity.name),
            preset: crate::wire::sanitise_id(&identity.preset),
            kit: crate::wire::sanitise_id(&identity.kit),
            real_trainer: identity.real_trainer,
        };
        self.upsert_local();
        self.broadcast_roster();
    }

    /// Replace the course while still gathering.
    pub fn set_course(&mut self, course: CoursePayload) -> bool {
        if self.ride_state != RideState::Gathering
            || !crate::wire::route_json_ok(&course.route_json)
        {
            return false;
        }
        self.course = course.clone();
        self.broadcast(&Message::Course(course));
        true
    }

    pub(super) fn empty(
        rules: Rules,
        course: CoursePayload,
        identity: LocalIdentity,
        local_id: u8,
        io: Box<dyn HostIo>,
    ) -> Self {
        Self {
            server: RenetServer::new(connection_config()),
            io: Some(io),
            rules,
            course,
            identity,
            local_id,
            clock_ms: 0,
            ride_state: RideState::Gathering,
            start_at_ms: None,
            roster: Vec::new(),
            by_client: HashMap::new(),
            client_of: HashMap::new(),
            connected: HashSet::new(),
            banned: HashSet::new(),
            client_states: HashMap::new(),
            local_state: None,
            bots: Vec::new(),
            bot_states: HashMap::new(),
            results: Results::default(),
            smoother: Smoother::new(),
            pending_apply: Vec::new(),
            events: VecDeque::new(),
            kick_after_pump: Vec::new(),
            snap_ms: 0,
            tick_remainder_ms: 0.0,
            disconnected_at: HashMap::new(),
            last_heard_ms: HashMap::new(),
            wire_version: PROTOCOL_VERSION,
        }
    }

    /// Replace the version byte on every host packet. Tests only.
    #[cfg(test)]
    pub(crate) fn set_wire_version_for_test(&mut self, version: u8) {
        self.wire_version = version;
    }

    /// This machine's rider id. A fresh room uses `1`. After a hand-over it
    /// stays the id that client already had.
    pub fn rider_id(&self) -> u8 {
        self.local_id
    }

    /// Host ride clock, the sum of accepted ticks, in milliseconds.
    pub fn host_clock_ms(&self) -> u32 {
        self.clock_ms
    }

    /// Gathering, riding, or finished.
    pub fn ride_state(&self) -> RideState {
        self.ride_state
    }

    /// Countdown instant, once [`Self::start`] has been called.
    pub fn start_at_ms(&self) -> Option<u32> {
        self.start_at_ms
    }

    /// Rules in force.
    pub fn rules(&self) -> &Rules {
        &self.rules
    }

    /// Course handed to every welcome.
    pub fn course(&self) -> &CoursePayload {
        &self.course
    }

    /// Humans currently on the roster.
    pub fn roster(&self) -> &[RiderInfo] {
        &self.roster
    }

    /// Finishes and dropouts.
    pub fn results(&self) -> &Results {
        &self.results
    }

    /// Bot descriptions last installed with [`Self::set_bots`].
    pub fn bots(&self) -> &[BotDesc] {
        &self.bots
    }

    /// Distance, in centimetres, that the next snapshot will copy for `rider_id`.
    pub fn accepted_distance_cm(&self, rider_id: u8) -> Option<u32> {
        if rider_id == self.local_id {
            return self.local_state.map(|state| state.distance_cm);
        }
        self.client_states
            .get(&rider_id)
            .map(|state| state.distance_cm)
            .or_else(|| {
                self.bot_states
                    .get(&rider_id)
                    .map(|state| state.distance_cm)
            })
    }

    /// Remote riders except this host, smoothed the same way a client smooths them.
    pub fn remotes(&self) -> Vec<RemoteView> {
        self.smoother
            .views()
            .into_iter()
            .filter(|view| view.rider_id != self.local_id)
            .collect()
    }

    /// Drain events. The next call is empty until something else happens.
    pub fn events(&mut self) -> Vec<RoomEvent> {
        self.events.drain(..).collect()
    }

    /// Store the host's own motion. Snapshots include the latest submit.
    pub fn submit(&mut self, state: RiderState) {
        self.local_state = Some(crate::wire::clamp_power(state));
    }

    /// Store motion for a bot from [`Self::set_bots`]. Unknown ids are ignored.
    pub fn submit_bot(&mut self, id: u8, state: RiderState) {
        if self.bots.iter().any(|bot| bot.id == id) {
            self.bot_states.insert(id, state);
        }
    }

    /// Replace the bot list. A changed list is sent as `BotRoster`.
    ///
    /// Humans and bots together stay within [`MAX_OCCUPANTS`]. Extra bots and
    /// any id already used by a human are dropped.
    pub fn set_bots(&mut self, bots: Vec<BotDesc>) {
        let mut kept = Vec::new();
        for mut bot in bots {
            if bot.id == 0 || self.roster.iter().any(|rider| rider.rider_id == bot.id) {
                continue;
            }
            bot.name = crate::wire::sanitise_name(&bot.name);
            bot.preset = crate::wire::sanitise_id(&bot.preset);
            bot.kit = crate::wire::sanitise_id(&bot.kit);
            if let Some(pos) = kept
                .iter()
                .position(|existing: &BotDesc| existing.id == bot.id)
            {
                kept.remove(pos);
            }
            kept.push(bot);
        }
        let room_for_bots = usize::from(MAX_OCCUPANTS).saturating_sub(self.roster.len());
        kept.truncate(room_for_bots);
        if kept == self.bots {
            return;
        }
        let live: HashSet<u8> = kept.iter().map(|bot| bot.id).collect();
        self.bot_states.retain(|id, _| live.contains(id));
        self.bots = kept;
        self.broadcast(&Message::BotRoster(BotRoster {
            bots: self.bots.clone(),
        }));
    }

    /// Change rules. Returns false when the ride has left gathering.
    pub fn set_rules(&mut self, rules: Rules) -> bool {
        if self.ride_state != RideState::Gathering {
            return false;
        }
        if rules == self.rules {
            return true;
        }
        self.rules = rules.clone();
        self.events.push_back(RoomEvent::Rules(rules.clone()));
        self.broadcast(&Message::Rules(rules));
        true
    }

    /// Merge rules from the host. Mode and laps change only while gathering.
    pub fn merge_rules(&mut self, rules: Rules) -> bool {
        let mut next = self.rules.clone();
        next.bot_count = rules.bot_count;
        next.fish = rules.fish;
        next.powerups = rules.powerups;
        next.trainers_only = rules.trainers_only;
        next.time_of_day = rules.time_of_day;
        next.weather = rules.weather;
        if self.ride_state == RideState::Gathering {
            next.mode = rules.mode;
            next.laps = rules.laps;
        }
        if next == self.rules {
            return true;
        }
        self.rules = next.clone();
        self.events.push_back(RoomEvent::Rules(next.clone()));
        self.broadcast(&Message::Rules(next));
        true
    }

    /// Broadcast a start ten seconds ahead of the host clock.
    ///
    /// A second call, or a call once the ride is no longer gathering, does nothing.
    pub fn start(&mut self) {
        if self.ride_state != RideState::Gathering || self.start_at_ms.is_some() {
            return;
        }
        let start_at_ms = self.clock_ms.wrapping_add(COUNTDOWN_MS);
        self.start_at_ms = Some(start_at_ms);
        self.events.push_back(RoomEvent::Countdown { start_at_ms });
        self.broadcast(&Message::Countdown(Countdown { start_at_ms }));
    }

    /// Record the host's own finish and send the table.
    ///
    /// `distance_cm` is accepted so the call matches a client's [`Finish`].
    /// The results row stores the time and `avg_power_w`.
    pub fn finish(&mut self, elapsed_ms: u32, distance_cm: u32, avg_power_w: u16) {
        let _ = distance_cm;
        self.record_finish(self.local_id, elapsed_ms, avg_power_w);
    }

    /// Put `rider_id` on the table with no finish time.
    pub fn note_dropout(&mut self, rider_id: u8) {
        let name = self.name_of(rider_id);
        if let Some(row) = self
            .results
            .rows
            .iter_mut()
            .find(|row| row.rider_id == rider_id)
        {
            row.elapsed_ms = None;
        } else {
            self.results.rows.push(ResultRow {
                rider_id,
                name,
                elapsed_ms: None,
                avg_power_w: 0,
            });
        }
        self.sort_results();
        self.maybe_finish_ride();
        self.publish_results();
    }

    /// Disconnect `rider_id` and refuse that peer until this room is dropped.
    pub fn remove(&mut self, rider_id: u8) {
        if rider_id == self.local_id {
            return;
        }
        let Some(peer) = self.client_of.get(&rider_id).copied() else {
            return;
        };
        self.banned.insert(peer);
        let name = self.name_of(rider_id);
        self.by_client.remove(&peer);
        self.client_of.remove(&rider_id);
        self.connected.remove(&rider_id);
        self.client_states.remove(&rider_id);
        self.smoother.forget(rider_id);
        self.roster.retain(|rider| rider.rider_id != rider_id);
        self.events
            .push_back(RoomEvent::PeerLeft { rider_id, name });
        self.broadcast_roster();
        self.refuse(peer, RefuseReason::Removed);
    }

    /// Drop the host transport. Clients then see [`RoomEvent::HostGone`].
    pub fn close(&mut self) {
        self.io = Some(Box::new(NullIo));
        self.server.disconnect_all();
    }

    /// Copy the room so another client can become the host.
    ///
    /// The clock, rules, roster, results, and last human states are included.
    /// Bot descriptions are included. Bot motion is not.
    pub fn handover(&self) -> Handover {
        let mut states = Vec::new();
        if let Some(state) = self.local_state {
            states.push(SnapshotEntry {
                rider_id: self.local_id,
                state,
            });
        }
        for (&rider_id, state) in &self.client_states {
            states.push(SnapshotEntry {
                rider_id,
                state: *state,
            });
        }
        states.sort_by_key(|entry| entry.rider_id);
        Handover {
            rules: self.rules.clone(),
            course: self.course.clone(),
            roster: self.roster.clone(),
            results: self.results.clone(),
            ride_state: self.ride_state,
            host_clock_ms: self.clock_ms,
            states,
            bots: self.bots.clone(),
            start_at_ms: self.start_at_ms,
        }
    }

    /// Advance the room by `dt_s` seconds of ride time.
    ///
    /// Non-finite or negative values count as zero and do not move the clock.
    /// A single call is capped at [`MAX_TICK_S`] (0.25 s) so a stall does not
    /// teleport the smoother. This does not sleep and does not read the wall clock.
    pub fn tick(&mut self, dt_s: f64) {
        let (ms, dur) = accept_tick(dt_s, &mut self.tick_remainder_ms);
        self.clock_ms = self.clock_ms.wrapping_add(ms);
        self.pump(dur);
        self.flush_kicks();
        self.server.update(dur);
        self.scan_transport_drop();
        self.read();
        self.maybe_release();
        self.expire_disconnected();
        self.maybe_snapshot(ms);
        let dt_smooth = ms as f32 / 1000.0;
        self.finish_smooth(dt_smooth, self.clock_ms);
    }

    fn pump(&mut self, dt: Duration) {
        let mut io = self.io.take().unwrap_or_else(|| Box::new(NullIo));
        io.pump(&mut self.server, dt);
        self.io = Some(io);
    }

    fn flush_kicks(&mut self) {
        let kicks = std::mem::take(&mut self.kick_after_pump);
        for id in kicks {
            self.server.disconnect(id);
            self.server.remove_connection(id);
        }
    }

    fn scan_transport_drop(&mut self) {
        let pairs: Vec<(u8, ClientId)> = self
            .client_of
            .iter()
            .map(|(&rider_id, &client_id)| (rider_id, client_id))
            .collect();
        for (rider_id, client_id) in pairs {
            if !self.connected.contains(&rider_id) {
                continue;
            }
            if self.server.is_connected(client_id) {
                continue;
            }
            self.connected.remove(&rider_id);
            self.client_states.remove(&rider_id);
            self.disconnected_at
                .entry(rider_id)
                .or_insert(self.clock_ms);
        }
    }

    fn read(&mut self) {
        let mut net_events = Vec::new();
        while let Some(event) = self.server.get_event() {
            net_events.push(event);
        }
        for event in net_events {
            if let ServerEvent::ClientDisconnected { client_id, .. } = event
                && let Some(&rider_id) = self.by_client.get(&client_id)
            {
                self.connected.remove(&rider_id);
                self.client_states.remove(&rider_id);
                self.disconnected_at
                    .entry(rider_id)
                    .or_insert(self.clock_ms);
            }
        }

        let ids = self.server.clients_id();
        let mut packets = Vec::new();
        for id in ids {
            for channel in [CHANNEL_RELIABLE, CHANNEL_STATE, CHANNEL_CLOCK] {
                while let Some(bytes) = self.server.receive_message(id, channel) {
                    packets.push((id, bytes));
                }
            }
        }
        for (id, bytes) in packets {
            match decode(&bytes) {
                Ok(message) => self.on_client(id, message),
                Err(crate::wire::WireError::Version { local, remote }) => {
                    self.refuse(id, RefuseReason::Version { local, remote });
                }
                Err(_) => {}
            }
        }
    }

    fn touch_client(&mut self, rider_id: u8) {
        self.last_heard_ms.insert(rider_id, self.clock_ms);
    }

    fn on_client(&mut self, client_id: ClientId, message: Message) {
        if let Some(&rider_id) = self.by_client.get(&client_id) {
            self.touch_client(rider_id);
        }
        match message {
            Message::Hello(hello) => self.on_hello(client_id, hello),
            Message::State(state) => self.on_state(client_id, state),
            Message::Finish(finish) => self.on_finish(client_id, finish),
            Message::Ping(ping) => {
                let host_ms = self.clock_ms;
                self.send_to(
                    client_id,
                    &Message::Pong(Pong {
                        client_ms: ping.client_ms,
                        host_ms,
                    }),
                );
            }
            Message::Bye => self.on_bye(client_id),
            _ => {}
        }
    }

    fn on_hello(&mut self, client_id: ClientId, mut hello: Hello) {
        if self.kick_after_pump.contains(&client_id) {
            return;
        }
        hello.name = crate::wire::sanitise_name(&hello.name);
        hello.preset = crate::wire::sanitise_id(&hello.preset);
        hello.kit = crate::wire::sanitise_id(&hello.kit);
        if self.rules.trainers_only && !hello.real_trainer {
            self.refuse(client_id, RefuseReason::TrainersOnly);
            return;
        }
        let rider_id = match self.assign(client_id, hello.previous_rider_id) {
            Ok(id) => id,
            Err(reason) => {
                self.refuse(client_id, reason);
                return;
            }
        };
        let was_here = self.roster.iter().any(|rider| rider.rider_id == rider_id);
        if let Some(previous_owner) = self.client_of.get(&rider_id).copied()
            && previous_owner != client_id
        {
            self.by_client.remove(&previous_owner);
        }
        self.by_client.insert(client_id, rider_id);
        self.client_of.insert(rider_id, client_id);
        self.connected.insert(rider_id);
        self.disconnected_at.remove(&rider_id);
        self.touch_client(rider_id);
        let info = RiderInfo {
            rider_id,
            peer_id: client_id,
            name: hello.name.clone(),
            preset: hello.preset.clone(),
            kit: hello.kit.clone(),
            real_trainer: hello.real_trainer,
        };
        if let Some(slot) = self
            .roster
            .iter_mut()
            .find(|rider| rider.rider_id == rider_id)
        {
            *slot = info;
        } else {
            self.roster.push(info);
        }
        self.sync_names();
        if !was_here {
            self.events.push_back(RoomEvent::PeerJoined {
                rider_id,
                name: hello.name.clone(),
            });
        }
        self.broadcast_roster();
        self.send_welcome(client_id, rider_id);
    }

    fn assign(&self, client_id: ClientId, previous: Option<u8>) -> Result<u8, RefuseReason> {
        if self.banned.contains(&client_id) {
            return Err(RefuseReason::Removed);
        }
        if let Some(&id) = self.by_client.get(&client_id)
            && id != self.local_id
            && !self.held_by_other(id, client_id)
        {
            return Ok(id);
        }
        if let Some(prev) = previous
            && prev != 0
            && prev <= MAX_RIDERS
            && prev != self.local_id
            && !self.held_by_other(prev, client_id)
            && (self.claimable(prev) || self.known_rider(prev))
        {
            return Ok(prev);
        }
        if self.rules.mode == RideMode::Race && self.ride_state != RideState::Gathering {
            return Err(RefuseReason::RaceStarted);
        }
        self.fresh_id().ok_or(RefuseReason::Full)
    }

    fn known_rider(&self, rider_id: u8) -> bool {
        self.roster_has(rider_id) || self.results.rows.iter().any(|row| row.rider_id == rider_id)
    }

    fn held_by_other(&self, rider_id: u8, client_id: ClientId) -> bool {
        self.connected.contains(&rider_id) && self.client_of.get(&rider_id) != Some(&client_id)
    }

    fn claimable(&self, rider_id: u8) -> bool {
        rider_id != 0
            && rider_id <= MAX_RIDERS
            && rider_id != self.local_id
            && !self.connected.contains(&rider_id)
    }

    fn fresh_id(&self) -> Option<u8> {
        // Ids still remembered for a departed peer stay claimable via
        // `previous_rider_id` or that same client id. A newcomer does not
        // take one of those while any never-used id remains.
        let reserved = |id: u8| self.by_client.values().any(|held| *held == id);
        (1..=MAX_RIDERS)
            .find(|&id| {
                id != self.local_id
                    && !self.connected.contains(&id)
                    && !self.roster_has(id)
                    && !reserved(id)
            })
            .or_else(|| {
                (1..=MAX_RIDERS).find(|&id| id != self.local_id && !self.connected.contains(&id))
            })
    }

    fn roster_has(&self, rider_id: u8) -> bool {
        self.roster.iter().any(|rider| rider.rider_id == rider_id)
    }

    fn on_state(&mut self, client_id: ClientId, state: RiderState) {
        let Some(&rider_id) = self.by_client.get(&client_id) else {
            return;
        };
        let prev = self.client_states.get(&rider_id).copied();
        if let Some(prev) = prev
            && !crate::wire::seq_is_newer(prev.seq, state.seq)
        {
            return;
        }
        let state = crate::wire::clamp_power(state);
        if !crate::wire::physics_ok(prev.as_ref(), &state) {
            return;
        }
        self.client_states.insert(rider_id, state);
        self.pending_apply.push((rider_id, state));
    }

    fn on_finish(&mut self, client_id: ClientId, finish: Finish) {
        let Some(&rider_id) = self.by_client.get(&client_id) else {
            return;
        };
        let _ = finish.distance_cm;
        self.record_finish(rider_id, finish.elapsed_ms, finish.avg_power_w);
    }

    fn on_bye(&mut self, client_id: ClientId) {
        let Some(&rider_id) = self.by_client.get(&client_id) else {
            return;
        };
        if rider_id == self.local_id {
            return;
        }
        let name = self.name_of(rider_id);
        self.connected.remove(&rider_id);
        self.client_of.remove(&rider_id);
        self.client_states.remove(&rider_id);
        self.smoother.forget(rider_id);
        self.roster.retain(|rider| rider.rider_id != rider_id);
        self.events
            .push_back(RoomEvent::PeerLeft { rider_id, name });
        self.broadcast_roster();
        self.schedule_kick(client_id);
    }

    fn record_finish(&mut self, rider_id: u8, elapsed_ms: u32, avg_power_w: u16) {
        let name = self.name_of(rider_id);
        if let Some(row) = self
            .results
            .rows
            .iter()
            .find(|row| row.rider_id == rider_id)
            && row.elapsed_ms.is_some()
        {
            return;
        }
        if let Some(row) = self
            .results
            .rows
            .iter_mut()
            .find(|row| row.rider_id == rider_id)
        {
            row.elapsed_ms = Some(elapsed_ms);
            row.avg_power_w = avg_power_w;
            row.name = name;
        } else {
            self.results.rows.push(ResultRow {
                rider_id,
                name,
                elapsed_ms: Some(elapsed_ms),
                avg_power_w,
            });
        }
        self.sort_results();
        self.maybe_finish_ride();
        self.publish_results();
    }

    fn sort_results(&mut self) {
        self.results
            .rows
            .sort_by(|left, right| match (left.elapsed_ms, right.elapsed_ms) {
                (Some(left_ms), Some(right_ms)) => left_ms.cmp(&right_ms),
                (Some(_), None) => std::cmp::Ordering::Less,
                (None, Some(_)) => std::cmp::Ordering::Greater,
                (None, None) => left.rider_id.cmp(&right.rider_id),
            });
    }

    fn maybe_finish_ride(&mut self) {
        if self.ride_state != RideState::Riding {
            return;
        }
        let mut riders = vec![self.local_id];
        riders.extend(self.connected.iter().copied());
        riders.sort_unstable();
        riders.dedup();
        if riders.is_empty() {
            return;
        }
        let all_accounted = riders.iter().all(|rider_id| {
            self.results
                .rows
                .iter()
                .any(|row| row.rider_id == *rider_id)
        });
        if all_accounted {
            self.ride_state = RideState::Finished;
        }
    }

    fn publish_results(&mut self) {
        self.results.ride_state = self.ride_state;
        let results = self.results.clone();
        self.events.push_back(RoomEvent::Results(results.clone()));
        self.broadcast(&Message::Results(results));
    }

    fn refuse(&mut self, client_id: ClientId, reason: RefuseReason) {
        if self.kick_after_pump.contains(&client_id) {
            return;
        }
        self.send_to(client_id, &Message::Refuse(Refuse { reason }));
        self.schedule_kick(client_id);
    }

    fn schedule_kick(&mut self, client_id: ClientId) {
        if !self.kick_after_pump.contains(&client_id) {
            self.kick_after_pump.push(client_id);
        }
    }

    fn send_welcome(&mut self, client_id: ClientId, rider_id: u8) {
        let welcome = Welcome {
            rider_id,
            rules: self.rules.clone(),
            course: self.course.clone(),
            host_clock_ms: self.clock_ms,
            ride_state: self.ride_state,
            roster: self.roster_msg(),
            results: self.results.clone(),
            start_at_ms: self.start_at_ms,
        };
        self.send_to(client_id, &Message::Welcome(welcome));
    }

    fn expire_disconnected(&mut self) {
        let mut due: Vec<u8> = self
            .disconnected_at
            .iter()
            .filter_map(|(&rider_id, &since)| {
                let age = self.clock_ms.wrapping_sub(since);
                if age >= LOST_AFTER_MS {
                    Some(rider_id)
                } else {
                    None
                }
            })
            .collect();
        for rider in &self.roster {
            if rider.rider_id == self.local_id {
                continue;
            }
            let last = self
                .last_heard_ms
                .get(&rider.rider_id)
                .copied()
                .unwrap_or(0);
            if self.clock_ms.wrapping_sub(last) >= LOST_AFTER_MS && !due.contains(&rider.rider_id) {
                due.push(rider.rider_id);
            }
        }
        for rider_id in due {
            self.disconnected_at.remove(&rider_id);
            if rider_id == self.local_id {
                continue;
            }
            let name = self.name_of(rider_id);
            self.by_client.retain(|_, id| *id != rider_id);
            self.client_of.remove(&rider_id);
            self.smoother.forget(rider_id);
            self.roster.retain(|rider| rider.rider_id != rider_id);
            self.events.push_back(RoomEvent::Lost { name });
            if self.ride_state == RideState::Riding {
                self.note_dropout(rider_id);
            } else {
                self.broadcast_roster();
            }
        }
    }

    fn maybe_release(&mut self) {
        if self.ride_state != RideState::Gathering {
            return;
        }
        if let Some(start_at) = self.start_at_ms
            && self.clock_ms >= start_at
        {
            self.ride_state = RideState::Riding;
        }
    }

    fn maybe_snapshot(&mut self, ms: u32) {
        self.snap_ms = self.snap_ms.saturating_add(ms);
        if self.snap_ms < SAMPLE_PERIOD_MS {
            return;
        }
        self.snap_ms = 0;
        let snapshot = self.build_snapshot();
        if !snapshot.entries.is_empty() {
            self.broadcast(&Message::Snapshot(snapshot));
        }
    }

    fn build_snapshot(&self) -> Snapshot {
        let mut entries = Vec::new();
        if let Some(state) = self.local_state {
            entries.push(SnapshotEntry {
                rider_id: self.local_id,
                state,
            });
        }
        for (&rider_id, state) in &self.client_states {
            entries.push(SnapshotEntry {
                rider_id,
                state: *state,
            });
        }
        for bot in &self.bots {
            if let Some(state) = self.bot_states.get(&bot.id) {
                entries.push(SnapshotEntry {
                    rider_id: bot.id,
                    state: *state,
                });
            }
        }
        entries.sort_by_key(|entry| entry.rider_id);
        Snapshot {
            host_clock_ms: self.clock_ms,
            entries,
        }
    }

    fn finish_smooth(&mut self, dt_s: f32, host_now_ms: u32) {
        for name in self.smoother.advance(dt_s, host_now_ms) {
            self.events.push_back(RoomEvent::Lost { name });
        }
        for (rider_id, state) in self.pending_apply.drain(..) {
            if rider_id != self.local_id {
                self.smoother.apply(rider_id, state, host_now_ms);
            }
        }
    }

    fn upsert_local(&mut self) {
        let info = RiderInfo {
            rider_id: self.local_id,
            peer_id: HOST_PEER_ID,
            name: self.identity.name.clone(),
            preset: self.identity.preset.clone(),
            kit: self.identity.kit.clone(),
            real_trainer: self.identity.real_trainer,
        };
        if let Some(slot) = self
            .roster
            .iter_mut()
            .find(|rider| rider.rider_id == self.local_id)
        {
            *slot = info;
        } else {
            self.roster.push(info);
        }
        self.sync_names();
    }

    fn sync_names(&mut self) {
        for info in &self.roster.clone() {
            self.smoother.set_rider(info);
        }
    }

    fn name_of(&self, rider_id: u8) -> String {
        self.roster
            .iter()
            .find(|rider| rider.rider_id == rider_id)
            .map(|rider| rider.name.clone())
            .unwrap_or_default()
    }

    fn roster_msg(&self) -> Roster {
        let mut riders = self.roster.clone();
        riders.sort_by_key(|rider| rider.rider_id);
        Roster { riders }
    }

    fn broadcast_roster(&mut self) {
        let roster = self.roster_msg();
        self.broadcast(&Message::Roster(roster));
    }

    fn broadcast(&mut self, message: &Message) {
        let Ok(bytes) = encode_with_version(message, self.wire_version) else {
            return;
        };
        self.server.broadcast_message(channel_of(message), bytes);
    }

    fn send_to(&mut self, client_id: ClientId, message: &Message) {
        let Ok(bytes) = encode_with_version(message, self.wire_version) else {
            return;
        };
        self.server
            .send_message(client_id, channel_of(message), bytes);
    }

    pub(super) fn from_client_promotion(
        client: super::client::ClientRoom,
        handover: Handover,
        io: Box<dyn HostIo>,
    ) -> Self {
        let local_id = client.local_id.unwrap_or(1);
        let identity = LocalIdentity {
            name: client.hello.name.clone(),
            preset: client.hello.preset.clone(),
            kit: client.hello.kit.clone(),
            real_trainer: client.hello.real_trainer,
        };
        let mut room = Self::empty(handover.rules, handover.course, identity, local_id, io);
        room.clock_ms = handover.host_clock_ms;
        room.ride_state = handover.ride_state;
        room.start_at_ms = handover.start_at_ms;
        room.results = handover.results;
        room.roster = handover.roster;
        room.bots = handover.bots;
        room.upsert_local();
        let bot_ids: HashSet<u8> = room.bots.iter().map(|bot| bot.id).collect();
        for entry in handover.states {
            if bot_ids.contains(&entry.rider_id) {
                continue;
            }
            if entry.rider_id == local_id {
                room.local_state = Some(entry.state);
                continue;
            }
            room.client_states.insert(entry.rider_id, entry.state);
            room.smoother
                .apply(entry.rider_id, entry.state, room.clock_ms);
        }
        room.sync_names();
        room.events.push_back(RoomEvent::BotsReset);
        room
    }
}
