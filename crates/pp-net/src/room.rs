//! Host and client rooms over renet. Neither tick sleeps or reads the wall clock.

use std::collections::{HashMap, HashSet, VecDeque};
use std::time::Duration;

use renet::{
    ChannelConfig, ClientId, ConnectionConfig, RenetClient, RenetServer, SendType, ServerEvent,
};

use crate::clock::ClockSync;
use crate::io::{ClientIo, HostIo};
use crate::limits::{
    COUNTDOWN_MS, LOST_AFTER_MS, MAX_OCCUPANTS, MAX_RIDERS, MAX_TICK_S, SAMPLE_PERIOD_MS,
};
use crate::smooth::{RemoteView, Smoother};
use crate::wire::{
    BotDesc, BotRoster, CHANNEL_CLOCK, CHANNEL_RELIABLE, CHANNEL_STATE, Countdown, CoursePayload,
    Finish, HOST_PEER_ID, Hello, Message, PROTOCOL_VERSION, Ping, Pong, Refuse, RefuseReason,
    ResultRow, Results, RideMode, RideState, RiderFlags, RiderInfo, RiderQuantities, RiderState,
    Roster, Rules, Snapshot, SnapshotEntry, Welcome, channel_of, decode, encode_with_version,
};

/// Who the host is on this machine: the name and the rider the others see.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LocalIdentity {
    /// Display name.
    pub name: String,
    /// Rider preset id.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Power comes from a trainer rather than the keyboard.
    pub real_trainer: bool,
}

/// What a room did since the last [`HostRoom::events`] or [`ClientRoom::events`] call.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RoomEvent {
    /// This client received [`Welcome`].
    Welcomed,
    /// The host refused the hello.
    Refused(RefuseReason),
    /// A human joined the roster.
    PeerJoined {
        /// Room id.
        rider_id: u8,
        /// Display name.
        name: String,
    },
    /// A human left the roster on purpose, or was removed.
    PeerLeft {
        /// Room id.
        rider_id: u8,
        /// Display name.
        name: String,
    },
    /// No sample for ten seconds. The remote view no longer includes them.
    Lost {
        /// Display name.
        name: String,
    },
    /// The host named a start time.
    Countdown {
        /// Host clock when the ride releases, in milliseconds.
        start_at_ms: u32,
    },
    /// The results table changed.
    Results(Results),
    /// The host picked a new course while gathering.
    Course(CoursePayload),
    /// The host's transport is gone.
    HostGone,
    /// This client is continuing without the room.
    RidingSolo,
    /// Rules changed while the ride was still gathering.
    Rules(Rules),
    /// The new host kept the bot list and the session should fade the old bots.
    BotsReset,
}

/// Everything a new host needs so the clock and the roster do not restart.
#[derive(Debug, Clone, PartialEq)]
pub struct Handover {
    /// Rules at the moment of the hand-over.
    pub rules: Rules,
    /// Course, including the route JSON.
    pub course: CoursePayload,
    /// Humans, including riders who have not reconnected yet.
    pub roster: Vec<RiderInfo>,
    /// Finishes and dropouts so far.
    pub results: Results,
    /// Gathering, riding, or finished.
    pub ride_state: RideState,
    /// Host clock to continue from, in milliseconds.
    pub host_clock_ms: u32,
    /// Last accepted motion for humans. Bot motion is not included.
    pub states: Vec<SnapshotEntry>,
    /// Bot descriptions. The new host does not invent their motion.
    pub bots: Vec<BotDesc>,
    /// Start time, if a countdown is in progress or the ride has started.
    pub start_at_ms: Option<u32>,
}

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

    fn empty(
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
}

/// A guest. It owns one renet client, estimates the host clock, and smooths everyone else.
pub struct ClientRoom {
    client: RenetClient,
    io: Option<Box<dyn ClientIo>>,
    version: u8,
    hello: Hello,
    local_id: Option<u8>,
    rules: Option<Rules>,
    course: Option<CoursePayload>,
    roster: Vec<RiderInfo>,
    results: Results,
    bots: Vec<BotDesc>,
    /// Bot ids from any `BotRoster`, including ones a later list removed.
    /// A snapshot for a removed bot must not recreate the track.
    seen_bot_ids: HashSet<u8>,
    ride_state: RideState,
    start_at_ms: Option<u32>,
    clock: ClockSync,
    smoother: Smoother,
    pending_apply: Vec<(u8, RiderState)>,
    pending_state: Option<RiderState>,
    since_state_ms: u32,
    events: VecDeque<RoomEvent>,
    joined: bool,
    refused: bool,
    host_gone: bool,
    solo_sent: bool,
    solo_at_ms: Option<u32>,
    tick_remainder_ms: f64,
}

impl ClientRoom {
    /// Queue `hello` and wait for [`Welcome`]. The first ticks deliver it.
    pub fn connect(io: Box<dyn ClientIo>, hello: Hello) -> Self {
        Self::connect_with_version(io, hello, PROTOCOL_VERSION)
    }

    pub(crate) fn connect_with_version(io: Box<dyn ClientIo>, hello: Hello, version: u8) -> Self {
        let mut room = Self {
            client: RenetClient::new(connection_config()),
            io: Some(io),
            version,
            hello: hello.clone(),
            local_id: None,
            rules: None,
            course: None,
            roster: Vec::new(),
            results: Results::default(),
            bots: Vec::new(),
            seen_bot_ids: HashSet::new(),
            ride_state: RideState::Gathering,
            start_at_ms: None,
            clock: ClockSync::new(),
            smoother: Smoother::new(),
            pending_apply: Vec::new(),
            pending_state: None,
            since_state_ms: 0,
            events: VecDeque::new(),
            joined: false,
            refused: false,
            host_gone: false,
            solo_sent: false,
            solo_at_ms: None,
            tick_remainder_ms: 0.0,
        };
        room.send(&Message::Hello(hello));
        room
    }

    /// Drop the transport without telling the host. Tests and error paths only.
    pub fn force_disconnect(&mut self) {
        self.client.disconnect();
    }

    /// Refresh name, preset, and kit without changing rider id.
    pub fn set_identity(&mut self, identity: LocalIdentity) {
        if !self.joined {
            return;
        }
        self.hello.name = crate::wire::sanitise_name(&identity.name);
        self.hello.preset = crate::wire::sanitise_id(&identity.preset);
        self.hello.kit = crate::wire::sanitise_id(&identity.kit);
        self.hello.real_trainer = identity.real_trainer;
        self.hello.previous_rider_id = self.local_id;
        self.send(&Message::Hello(self.hello.clone()));
    }

    /// Build a hand-over blob from what this client already received.
    pub fn handover(&self) -> Option<Handover> {
        if !self.joined {
            return None;
        }
        let rules = self.rules.as_ref()?.clone();
        let course = self.course.as_ref()?.clone();
        let clock_ms = self.clock.host_now();
        let mut states: Vec<SnapshotEntry> = self
            .smoother
            .views()
            .iter()
            .map(|view| SnapshotEntry {
                rider_id: view.rider_id,
                state: state_from_view(view, clock_ms),
            })
            .collect();
        states.sort_by_key(|entry| entry.rider_id);
        Some(Handover {
            rules,
            course,
            roster: self.roster.clone(),
            results: self.results.clone(),
            ride_state: self.ride_state,
            host_clock_ms: clock_ms,
            states,
            bots: self.bots.clone(),
            start_at_ms: self.start_at_ms,
        })
    }

    /// Rider id from [`Welcome`], once it has arrived.
    pub fn rider_id(&self) -> Option<u8> {
        self.local_id
    }

    /// Estimated host clock: local ticked time plus the best offset.
    pub fn host_clock_ms(&self) -> u32 {
        self.clock.host_now()
    }

    /// Shortest round trip in the last eight pongs.
    pub fn best_rtt_ms(&self) -> Option<u32> {
        self.clock.best_rtt_ms()
    }

    /// Round trips, in milliseconds, kept for the clock offset. The offset uses the shortest.
    pub fn rtt_window_ms(&self) -> Vec<u32> {
        self.clock.rtt_window_ms()
    }

    /// Rules from the welcome, or the latest [`Rules`] message.
    pub fn rules(&self) -> Option<&Rules> {
        self.rules.as_ref()
    }

    /// Course from the welcome, including `route_json`.
    pub fn course(&self) -> Option<&CoursePayload> {
        self.course.as_ref()
    }

    /// Roster from the welcome and later roster messages.
    pub fn roster(&self) -> &[RiderInfo] {
        &self.roster
    }

    /// Results from the welcome and later results messages.
    pub fn results(&self) -> &Results {
        &self.results
    }

    /// Start time from [`Countdown`], if the host has started one.
    pub fn start_at_ms(&self) -> Option<u32> {
        self.start_at_ms
    }

    /// Gathering, riding, or finished.
    ///
    /// After a countdown, this becomes `Riding` once the estimated host clock
    /// reaches [`Self::start_at_ms`].
    pub fn ride_state(&self) -> RideState {
        self.ride_state
    }

    /// Bots from the latest `BotRoster`.
    pub fn bots(&self) -> &[BotDesc] {
        &self.bots
    }

    /// Smoothed remotes, excluding this client.
    pub fn remotes(&self) -> Vec<RemoteView> {
        self.smoother
            .views()
            .into_iter()
            .filter(|view| Some(view.rider_id) != self.local_id)
            .collect()
    }

    /// Drain events. The next call is empty until something else happens.
    pub fn events(&mut self) -> Vec<RoomEvent> {
        self.events.drain(..).collect()
    }

    /// Keep the latest state and send it at 10 Hz of ticked time, not once per call.
    pub fn submit(&mut self, state: RiderState) {
        self.pending_state = Some(state);
    }

    /// Tell the host this rider finished. Average power is whatever the caller reports.
    pub fn finish(&mut self, elapsed_ms: u32, distance_cm: u32, avg_power_w: u16) {
        self.send(&Message::Finish(Finish {
            elapsed_ms,
            distance_cm,
            avg_power_w,
        }));
    }

    /// Leave on purpose. The host removes this rider without the ten second wait.
    pub fn bye(&mut self) {
        self.send(&Message::Bye);
    }

    /// Emit [`RoomEvent::RidingSolo`] now. The caller already decided to continue alone.
    pub fn go_solo(&mut self) {
        if self.solo_sent {
            return;
        }
        self.solo_sent = true;
        self.solo_at_ms = None;
        self.events.push_back(RoomEvent::RidingSolo);
    }

    /// Become the host with `handover`. The clock continues from `handover.host_clock_ms`.
    ///
    /// Bot descriptions are kept. One [`RoomEvent::BotsReset`] is queued so the
    /// session can fade the previous bots. This crate does not simulate them.
    pub fn become_host(self, handover: Handover, io: Box<dyn HostIo>) -> HostRoom {
        let local_id = self.local_id.unwrap_or(1);
        let identity = LocalIdentity {
            name: self.hello.name.clone(),
            preset: self.hello.preset.clone(),
            kit: self.hello.kit.clone(),
            real_trainer: self.hello.real_trainer,
        };
        let mut room = HostRoom::empty(handover.rules, handover.course, identity, local_id, io);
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

    /// Advance by `dt_s` seconds. The same cap and non-finite rule as [`HostRoom::tick`].
    pub fn tick(&mut self, dt_s: f64) {
        let (ms, dur) = accept_tick(dt_s, &mut self.tick_remainder_ms);
        self.pump(dur);
        self.client.update(dur);
        if let Some(client_ms) = self.clock.advance(ms)
            && self.joined
        {
            self.send(&Message::Ping(Ping { client_ms }));
        }
        self.notice_host();
        self.read();
        self.flush_state(ms);
        self.maybe_release();
        self.maybe_solo();
        let dt_smooth = ms as f32 / 1000.0;
        self.finish_smooth(dt_smooth, self.clock.host_now());
    }

    fn pump(&mut self, dt: Duration) {
        let mut io = self.io.take().unwrap_or_else(|| Box::new(NullClient));
        io.pump(&mut self.client, dt);
        self.io = Some(io);
    }

    fn notice_host(&mut self) {
        if self.joined && !self.refused && !self.host_gone && self.client.is_disconnected() {
            self.host_gone = true;
            self.events.push_back(RoomEvent::HostGone);
            if !self.solo_sent {
                self.solo_at_ms = Some(self.clock.local_ms().wrapping_add(LOST_AFTER_MS));
            }
        }
    }

    fn read(&mut self) {
        let mut packets = Vec::new();
        for channel in [CHANNEL_RELIABLE, CHANNEL_STATE, CHANNEL_CLOCK] {
            while let Some(bytes) = self.client.receive_message(channel) {
                packets.push(bytes);
            }
        }
        for bytes in packets {
            match decode(&bytes) {
                Ok(message) => self.on_message(message),
                Err(crate::wire::WireError::Version { local, remote }) if !self.joined => {
                    self.refused = true;
                    self.joined = false;
                    self.events
                        .push_back(RoomEvent::Refused(RefuseReason::Version { local, remote }));
                    self.client.disconnect();
                }
                Err(_) => {}
            }
        }
    }

    fn on_message(&mut self, message: Message) {
        match message {
            Message::Welcome(welcome) => {
                if !crate::wire::route_json_ok(&welcome.course.route_json) {
                    self.refused = true;
                    self.joined = false;
                    self.events
                        .push_back(RoomEvent::Refused(RefuseReason::CourseTooLarge));
                    self.client.disconnect();
                    return;
                }
                self.local_id = Some(welcome.rider_id);
                self.rules = Some(welcome.rules);
                self.course = Some(welcome.course);
                self.results = welcome.results.clone();
                self.ride_state = welcome.ride_state;
                if welcome.results.ride_state == RideState::Finished {
                    self.ride_state = RideState::Finished;
                }
                self.start_at_ms = welcome.start_at_ms;
                self.joined = true;
                self.clock.seed_host_clock(welcome.host_clock_ms);
                self.events.push_back(RoomEvent::Welcomed);
                if let Some(start_at_ms) = welcome.start_at_ms
                    && self.ride_state == RideState::Gathering
                {
                    self.events.push_back(RoomEvent::Countdown { start_at_ms });
                }
                if !welcome.results.rows.is_empty() {
                    self.events.push_back(RoomEvent::Results(welcome.results));
                }
                self.apply_roster(welcome.roster.riders, true);
            }
            Message::Refuse(refuse) => {
                self.refused = true;
                self.joined = false;
                self.events.push_back(RoomEvent::Refused(refuse.reason));
                self.client.disconnect();
            }
            Message::Roster(roster) => {
                if !self.joined {
                    return;
                }
                self.apply_roster(roster.riders, false);
            }
            Message::Rules(rules) => {
                self.rules = Some(rules.clone());
                self.events.push_back(RoomEvent::Rules(rules));
            }
            Message::Countdown(countdown) => {
                self.start_at_ms = Some(countdown.start_at_ms);
                self.events.push_back(RoomEvent::Countdown {
                    start_at_ms: countdown.start_at_ms,
                });
            }
            Message::Snapshot(snapshot) => {
                for entry in snapshot.entries {
                    if Some(entry.rider_id) == self.local_id {
                        continue;
                    }
                    self.pending_apply.push((entry.rider_id, entry.state));
                }
            }
            Message::Pong(pong) => self.clock.observe(pong),
            Message::Results(results) => {
                self.results = results.clone();
                self.ride_state = results.ride_state;
                self.events.push_back(RoomEvent::Results(results));
            }
            Message::Course(course) => {
                if !crate::wire::route_json_ok(&course.route_json) {
                    self.refused = true;
                    self.joined = false;
                    self.events
                        .push_back(RoomEvent::Refused(RefuseReason::CourseTooLarge));
                    self.client.disconnect();
                    return;
                }
                self.course = Some(course.clone());
                self.events.push_back(RoomEvent::Course(course));
            }
            Message::BotRoster(roster) => self.install_bots(roster.bots),
            _ => {}
        }
    }

    fn apply_roster(&mut self, riders: Vec<RiderInfo>, suppress_join_events: bool) {
        let old = self.roster.clone();
        let old_ids: HashSet<u8> = old.iter().map(|rider| rider.rider_id).collect();
        for rider in &riders {
            self.smoother.set_rider(rider);
        }
        if !suppress_join_events {
            for rider in &riders {
                if Some(rider.rider_id) == self.local_id {
                    continue;
                }
                if !old_ids.contains(&rider.rider_id) {
                    self.events.push_back(RoomEvent::PeerJoined {
                        rider_id: rider.rider_id,
                        name: rider.name.clone(),
                    });
                }
            }
        }
        for previous in &old {
            if !riders
                .iter()
                .any(|rider| rider.rider_id == previous.rider_id)
            {
                self.smoother.forget(previous.rider_id);
                self.events.push_back(RoomEvent::PeerLeft {
                    rider_id: previous.rider_id,
                    name: previous.name.clone(),
                });
            }
        }
        self.roster = riders;
    }

    /// Register bot display names. Bots stay off the human roster.
    ///
    /// A roster entry with the same id keeps its name: a bot cannot overwrite
    /// a human. Ids the new list dropped lose their track and their name,
    /// unless that id is a human.
    fn install_bots(&mut self, bots: Vec<BotDesc>) {
        let next: HashSet<u8> = bots.iter().map(|bot| bot.id).collect();
        let previous: Vec<u8> = self.bots.iter().map(|bot| bot.id).collect();
        for id in previous {
            if next.contains(&id) || self.human_rider(id) {
                continue;
            }
            self.seen_bot_ids.insert(id);
            self.smoother.forget_bot(id);
        }
        for bot in &bots {
            if self.human_rider(bot.id) {
                continue;
            }
            self.seen_bot_ids.insert(bot.id);
            self.smoother.set_rider(&RiderInfo {
                rider_id: bot.id,
                peer_id: 0,
                name: bot.name.clone(),
                preset: bot.preset.clone(),
                kit: bot.kit.clone(),
                real_trainer: false,
            });
        }
        self.bots = bots;
    }

    fn human_rider(&self, rider_id: u8) -> bool {
        self.roster.iter().any(|rider| rider.rider_id == rider_id)
    }

    /// Humans and current bots are drawn. A sample for a bot id this room
    /// has already dropped is not put back by a snapshot still in flight.
    fn sample_still_current(&self, rider_id: u8) -> bool {
        if self.human_rider(rider_id) || self.bots.iter().any(|bot| bot.id == rider_id) {
            return true;
        }
        !self.seen_bot_ids.contains(&rider_id)
    }

    fn flush_state(&mut self, ms: u32) {
        if !self.joined || self.pending_state.is_none() {
            return;
        }
        self.since_state_ms = self.since_state_ms.saturating_add(ms);
        if self.since_state_ms < SAMPLE_PERIOD_MS {
            return;
        }
        self.since_state_ms = 0;
        if let Some(state) = self.pending_state.take() {
            self.send(&Message::State(state));
        }
    }

    fn maybe_release(&mut self) {
        if self.ride_state != RideState::Gathering {
            return;
        }
        if let Some(start_at) = self.start_at_ms
            && self.clock.host_now() >= start_at
        {
            self.ride_state = RideState::Riding;
        }
    }

    fn maybe_solo(&mut self) {
        if self.solo_sent {
            return;
        }
        if let Some(at) = self.solo_at_ms
            && self.clock.local_ms() >= at
        {
            self.solo_sent = true;
            self.events.push_back(RoomEvent::RidingSolo);
        }
    }

    fn finish_smooth(&mut self, dt_s: f32, host_now_ms: u32) {
        for name in self.smoother.advance(dt_s, host_now_ms) {
            self.events.push_back(RoomEvent::Lost { name });
        }
        let pending = std::mem::take(&mut self.pending_apply);
        for (rider_id, state) in pending {
            if Some(rider_id) != self.local_id && self.sample_still_current(rider_id) {
                self.smoother.apply(rider_id, state, host_now_ms);
            }
        }
    }

    fn send(&mut self, message: &Message) {
        let Ok(bytes) = encode_with_version(message, self.version) else {
            return;
        };
        self.client.send_message(channel_of(message), bytes);
    }
}

struct NullIo;

impl HostIo for NullIo {
    fn pump(&mut self, _server: &mut RenetServer, _dt: Duration) {}
}

struct NullClient;

impl ClientIo for NullClient {
    fn pump(&mut self, _client: &mut RenetClient, _dt: Duration) {}
}

fn accept_tick(dt_s: f64, remainder_ms: &mut f64) -> (u32, Duration) {
    if !dt_s.is_finite() || dt_s <= 0.0 {
        return (0, Duration::ZERO);
    }
    let capped = dt_s.min(MAX_TICK_S);
    *remainder_ms += capped * 1000.0;
    let ms_f = remainder_ms.floor();
    if ms_f <= 0.0 {
        return (0, Duration::ZERO);
    }
    let ms = if ms_f >= f64::from(u32::MAX) {
        u32::MAX
    } else {
        ms_f as u32
    };
    *remainder_ms -= f64::from(ms);
    (ms, Duration::from_millis(u64::from(ms)))
}

fn state_from_view(view: &RemoteView, clock_ms: u32) -> RiderState {
    RiderState::from_quantities(RiderQuantities {
        seq: 0,
        clock_ms,
        distance_m: view.distance_m,
        speed_mps: view.speed_mps,
        power_w: f32::from(view.power_w),
        cadence_rpm: view.cadence_rpm,
        heart_bpm: f32::from(view.heart_bpm),
        slot: view.lane,
        flags: RiderFlags::unpack(view.flags),
    })
}

fn connection_config() -> ConnectionConfig {
    ConnectionConfig {
        // A 64 KiB route, sliced, fits in one tick with room for the ack.
        available_bytes_per_tick: 512 * 1024,
        server_channels_config: channels(),
        client_channels_config: channels(),
    }
}

fn channels() -> Vec<ChannelConfig> {
    vec![
        ChannelConfig {
            channel_id: CHANNEL_RELIABLE,
            max_memory_usage_bytes: 1024 * 1024,
            send_type: SendType::ReliableOrdered {
                resend_time: Duration::from_millis(100),
            },
        },
        ChannelConfig {
            channel_id: CHANNEL_STATE,
            max_memory_usage_bytes: 256 * 1024,
            send_type: SendType::Unreliable,
        },
        ChannelConfig {
            channel_id: CHANNEL_CLOCK,
            max_memory_usage_bytes: 64 * 1024,
            send_type: SendType::Unreliable,
        },
    ]
}
