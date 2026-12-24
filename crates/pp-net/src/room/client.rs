use std::collections::{HashSet, VecDeque};
use std::time::Duration;

use renet::RenetClient;

use crate::clock::ClockSync;
use crate::io::{ClientIo, HostIo};
use crate::limits::{LOST_AFTER_MS, SAMPLE_PERIOD_MS};
use crate::smooth::{RemoteView, Smoother};
use crate::wire::{
    BotDesc, CHANNEL_CLOCK, CHANNEL_RELIABLE, CHANNEL_STATE, CoursePayload, Finish, Hello, Message,
    PROTOCOL_VERSION, Ping, RefuseReason, Results, RideState, RiderInfo, RiderState, Rules,
    SnapshotEntry, channel_of, decode, encode_with_version,
};

use super::host::HostRoom;
use super::shared::{NullClient, accept_tick, connection_config, state_from_view};
use super::{Handover, LocalIdentity, RoomEvent};

/// A guest. It owns one renet client, estimates the host clock, and smooths everyone else.
pub struct ClientRoom {
    client: RenetClient,
    io: Option<Box<dyn ClientIo>>,
    version: u8,
    pub(super) hello: Hello,
    pub(super) local_id: Option<u8>,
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
        HostRoom::from_client_promotion(self, handover, io)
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
