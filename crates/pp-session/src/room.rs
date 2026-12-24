//! Optional multiplayer room for one session.
//!
//! The session owns at most one seat: a host room or a client room. `tick`
//! on either room returns immediately. This module does not open a socket
//! and does not name Steam.

use pp_net::{
    BotDesc, ClientIo, ClientRoom, CoursePayload, Friend, Handover, HostIo, HostRoom, LobbyCaps,
    LobbyListing, LocalIdentity, RemoteView, RideMode, RideState, RiderState, RoomEvent, Rules,
    Visibility,
};

use pp_net::{JoinTarget, Lobby, LobbyEvent, PeerId, RideFilter, RideSummary};

fn default_rules() -> Rules {
    Rules {
        mode: RideMode::Ride,
        laps: 0,
        bot_count: 0,
        fish: false,
        powerups: false,
        trainers_only: false,
        time_of_day: "auto".to_owned(),
        weather: "auto".to_owned(),
    }
}

/// Settings a guest keeps when they leave a shared ride.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct GuestPrefs {
    /// Course choice from the settings file.
    pub course: crate::CourseChoice,
    /// Direction from the settings file.
    pub course_reversed: bool,
    /// Time of day from the settings file.
    pub time_of_day: String,
    /// Weather from the settings file.
    pub weather: String,
    /// Arcade setting from the settings file.
    pub arcade: bool,
    /// Bot count from the settings file.
    pub bots_count: u8,
}

/// One race or group result row for menus.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TogetherResult {
    /// Rider id in the room.
    pub rider_id: u8,
    /// Display name.
    pub name: String,
    /// Finish time. `None` means the rider dropped out.
    pub elapsed_ms: Option<u32>,
    /// Average power from the finish message, or `0` for a dropout.
    pub avg_power_w: u16,
    /// This row is the local player.
    pub local: bool,
}

/// One rider row for the ride-together screens.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TogetherRider {
    /// Room rider id.
    pub rider_id: u8,
    /// Display name.
    pub name: String,
    /// On-screen preset.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Whether power comes from a real trainer.
    pub real_trainer: bool,
    /// This row is the local player.
    pub local: bool,
    /// This row is the lobby owner.
    pub host: bool,
}

/// Read model for ride-together menus and HUD.
#[derive(Debug, Clone, PartialEq)]
pub struct TogetherStatus {
    /// What lobby backends exist on this build.
    pub caps: LobbyCaps,
    /// A lobby backend was handed to the session.
    pub lobby_ready: bool,
    /// A multiplayer room is open.
    pub room_open: bool,
    /// This session owns the host room.
    pub hosting: bool,
    /// Gather, ride, or finish state from the room.
    pub ride_state: RideState,
    /// Who may join when this session is hosting through the lobby.
    pub visibility: Visibility,
    /// Shared rules from the room.
    pub rules: Rules,
    /// Short course label from the room.
    pub course_label: String,
    /// Humans in the roster.
    pub riders: Vec<TogetherRider>,
    /// Rows from the last lobby list response.
    pub ride_list: Vec<LobbyListing>,
    /// Friends the lobby backend could invite.
    pub friends: Vec<Friend>,
    /// Result rows with display names and a local flag for the HUD.
    pub results: Vec<TogetherResult>,
    /// Local rider id when the room assigned one.
    pub local_rider_id: Option<u8>,
    /// Seconds until the shared start, when a countdown is live.
    pub start_in_s: Option<f64>,
}

/// The session's room. The variants are boxed because a room is much larger
/// than the pointer, and only one of them exists.
pub(crate) enum Seat {
    /// This machine is the lobby owner.
    Host(Box<HostRoom>),
    /// This machine joined someone else's room.
    Client(Box<ClientRoom>),
}

impl Seat {
    pub(crate) fn host(
        rules: Rules,
        course: CoursePayload,
        identity: LocalIdentity,
        io: Box<dyn HostIo>,
    ) -> Self {
        Self::Host(Box::new(HostRoom::new(rules, course, identity, io)))
    }

    pub(crate) fn client(io: Box<dyn ClientIo>, hello: pp_net::Hello) -> Self {
        Self::Client(Box::new(ClientRoom::connect(io, hello)))
    }

    pub(crate) fn is_client(&self) -> bool {
        matches!(self, Self::Client(_))
    }

    pub(crate) fn is_host(&self) -> bool {
        matches!(self, Self::Host(_))
    }

    pub(crate) fn tick(&mut self, dt_s: f64) {
        match self {
            Self::Host(host) => host.tick(dt_s),
            Self::Client(client) => client.tick(dt_s),
        }
    }

    pub(crate) fn take_events(&mut self) -> Vec<RoomEvent> {
        match self {
            Self::Host(host) => host.events(),
            Self::Client(client) => client.events(),
        }
    }

    pub(crate) fn submit(&mut self, state: RiderState) {
        match self {
            Self::Host(host) => host.submit(state),
            Self::Client(client) => client.submit(state),
        }
    }

    pub(crate) fn remotes(&self) -> Vec<RemoteView> {
        match self {
            Self::Host(host) => host.remotes(),
            Self::Client(client) => client.remotes(),
        }
    }

    pub(crate) fn ride_state(&self) -> RideState {
        match self {
            Self::Host(host) => host.ride_state(),
            Self::Client(client) => client.ride_state(),
        }
    }

    pub(crate) fn clock_ms(&self) -> u32 {
        match self {
            Self::Host(host) => host.host_clock_ms(),
            Self::Client(client) => client.host_clock_ms(),
        }
    }

    pub(crate) fn rider_id(&self) -> Option<u8> {
        match self {
            Self::Host(host) => Some(host.rider_id()),
            Self::Client(client) => client.rider_id(),
        }
    }

    pub(crate) fn roster_len(&self) -> usize {
        match self {
            Self::Host(host) => host.roster().len(),
            Self::Client(client) => client.roster().len(),
        }
    }

    pub(crate) fn roster(&self) -> &[pp_net::RiderInfo] {
        match self {
            Self::Host(host) => host.roster(),
            Self::Client(client) => client.roster(),
        }
    }

    pub(crate) fn room_rules(&self) -> pp_net::Rules {
        match self {
            Self::Host(host) => host.rules().clone(),
            Self::Client(client) => client.rules().cloned().unwrap_or_else(default_rules),
        }
    }

    pub(crate) fn course_label(&self) -> String {
        match self {
            Self::Host(host) => host.course().label.clone(),
            Self::Client(client) => client
                .course()
                .map(|course| course.label.clone())
                .unwrap_or_default(),
        }
    }

    /// Fingerprint of the course this room is riding. `0` before a client is welcomed.
    pub(crate) fn course_fingerprint(&self) -> u64 {
        match self {
            Self::Host(host) => host.course().fingerprint,
            Self::Client(client) => client.course().map_or(0, |course| course.fingerprint),
        }
    }

    pub(crate) fn start_at_ms(&self) -> Option<u32> {
        match self {
            Self::Host(host) => host.start_at_ms(),
            Self::Client(client) => client.start_at_ms(),
        }
    }

    pub(crate) fn results(&self) -> pp_net::Results {
        match self {
            Self::Host(host) => host.results().clone(),
            Self::Client(client) => client.results().clone(),
        }
    }

    pub(crate) fn set_local_identity(&mut self, identity: pp_net::LocalIdentity) {
        match self {
            Self::Host(host) => host.set_local_identity(identity),
            Self::Client(client) => client.set_identity(identity),
        }
    }

    pub(crate) fn merge_rules(&mut self, rules: pp_net::Rules) -> bool {
        let Self::Host(host) = self else {
            return false;
        };
        host.merge_rules(rules)
    }

    pub(crate) fn set_course(&mut self, course: pp_net::CoursePayload) -> bool {
        let Self::Host(host) = self else {
            return false;
        };
        host.set_course(course)
    }

    pub(crate) fn remove_rider(&mut self, rider_id: u8) {
        let Self::Host(host) = self else {
            return;
        };
        host.remove(rider_id);
    }

    pub(crate) fn note_dropout(&mut self, rider_id: u8) {
        let Self::Host(host) = self else {
            return;
        };
        host.note_dropout(rider_id);
    }

    pub(crate) fn finish_race(&mut self, elapsed_ms: u32, distance_cm: u32, avg_power_w: u16) {
        match self {
            Self::Host(host) => host.finish(elapsed_ms, distance_cm, avg_power_w),
            Self::Client(client) => client.finish(elapsed_ms, distance_cm, avg_power_w),
        }
    }

    pub(crate) fn bot_descs(&self) -> Vec<BotDesc> {
        match self {
            Self::Host(host) => host.bots().to_vec(),
            Self::Client(client) => client.bots().to_vec(),
        }
    }

    /// Course and rules from a client's welcome, once both have arrived.
    pub(crate) fn welcome(&self) -> Option<(CoursePayload, Rules)> {
        let Self::Client(client) = self else {
            return None;
        };
        Some((client.course()?.clone(), client.rules()?.clone()))
    }

    pub(crate) fn start(&mut self) {
        if let Self::Host(host) = self {
            host.start();
        }
    }

    pub(crate) fn publish_bots(&mut self, bots: Vec<BotDesc>, states: Vec<(u8, RiderState)>) {
        let Self::Host(host) = self else {
            return;
        };
        host.set_bots(bots);
        for (id, state) in states {
            host.submit_bot(id, state);
        }
    }

    /// Send bye, or close the host, and pump once so the packet leaves.
    pub(crate) fn disconnect(mut self) {
        match &mut self {
            Self::Client(client) => {
                client.bye();
                client.tick(0.0);
            }
            Self::Host(host) => host.close(),
        }
    }

    pub(crate) fn into_handover(self) -> Result<Handover, Self> {
        match self {
            Self::Host(host) => Ok(host.handover()),
            client => Err(client),
        }
    }

    /// Become the host when this seat is a client that already has an id.
    pub(crate) fn into_host(self, handover: Handover, io: Box<dyn HostIo>) -> Result<Self, Self> {
        let Self::Client(client) = self else {
            return Err(self);
        };
        if client.rider_id().is_none() {
            return Err(Self::Client(client));
        }
        Ok(Self::Host(Box::new((*client).become_host(handover, io))))
    }
}

/// Move `remote_m` by whole laps so it sits as close as possible to `own_m`.
///
/// A lap length that is not finite, or that is not positive, leaves the
/// remote distance unchanged.
#[must_use]
pub(crate) fn align_distance(remote_m: f64, own_m: f64, lap_m: f64) -> f64 {
    if !remote_m.is_finite() || !own_m.is_finite() || !lap_m.is_finite() || lap_m <= 0.0 {
        return remote_m;
    }
    let laps = ((own_m - remote_m) / lap_m).round();
    if !laps.is_finite() {
        return remote_m;
    }
    remote_m + laps * lap_m
}

/// Scripted in-process guests for `--net-fake-riders`.
pub(crate) struct FakeRiders {
    clients: Vec<FakeRiderClient>,
}

struct FakeRiderClient {
    room: ClientRoom,
    lane: f32,
    speed_mps: f32,
    power_w: u16,
    distance_m: f64,
    /// The host ignores a state whose `seq` is not newer than the last one.
    seq: u16,
}

const FAKE_KITS: [&str; 5] = [
    "kit-sunrise",
    "kit-glacier",
    "kit-fuchsia",
    "kit-lime",
    "kit-cobalt",
];

const FAKE_NAMES: [&str; 15] = [
    "Alex", "Blake", "Casey", "Drew", "Ellis", "Frankie", "Gray", "Harper", "Indigo", "Jules",
    "Kelly", "Logan", "Morgan", "Noel", "Parker",
];

impl FakeRiders {
    pub(crate) fn spawn(count: u8, net: &pp_net::MemoryNet, hello_host: &pp_net::Hello) -> Self {
        let capped = count.min(15);
        let mut clients = Vec::with_capacity(usize::from(capped));
        for index in 0..capped {
            let name = FAKE_NAMES[usize::from(index % 15)].to_owned();
            let preset = if index % 2 == 0 { "nils" } else { "sigrid" };
            let kit = FAKE_KITS[usize::from(index % 5)];
            let hello = pp_net::Hello {
                build: hello_host.build.clone(),
                name: name.clone(),
                preset: preset.to_owned(),
                kit: kit.to_owned(),
                real_trainer: false,
                previous_rider_id: None,
            };
            let (_id, io) = net.open_client();
            clients.push(FakeRiderClient {
                room: ClientRoom::connect(io, hello),
                lane: -2.0 + f32::from(index) * 0.75,
                speed_mps: 7.8 + f32::from(index % 5) * 0.55,
                power_w: 140 + u16::from(index % 6) * 18,
                distance_m: f64::from(index) * 2.5,
                seq: 0,
            });
        }
        Self { clients }
    }

    pub(crate) fn tick(&mut self, dt_s: f64) {
        for client in &mut self.clients {
            client.room.tick(dt_s);
            client.distance_m += client.speed_mps as f64 * dt_s;
            let clock_ms = client.room.host_clock_ms();
            client.seq = client.seq.wrapping_add(1);
            client.room.submit(pp_net::RiderState::from_quantities(
                pp_net::RiderQuantities {
                    seq: client.seq,
                    clock_ms,
                    distance_m: client.distance_m,
                    speed_mps: client.speed_mps,
                    power_w: f32::from(client.power_w),
                    cadence_rpm: 85.0,
                    heart_bpm: 0.0,
                    slot: client.lane,
                    flags: pp_net::RiderFlags::default(),
                },
            ));
        }
    }
}

/// Headless [`Lobby`] for menu screenshots: Steam hub caps with canned friends
/// and listings. No sockets, Steam, or public network.
pub struct ShotLobby {
    events: std::collections::VecDeque<LobbyEvent>,
    friends: Vec<Friend>,
    listings: Vec<LobbyListing>,
    in_lobby: bool,
    hosting: bool,
}

impl ShotLobby {
    /// Friends and an open ride for headless menu captures.
    #[must_use]
    pub fn menu_shots() -> Self {
        Self {
            events: std::collections::VecDeque::new(),
            friends: vec![
                Friend {
                    id: 1001,
                    name: "Bea".to_owned(),
                },
                Friend {
                    id: 1002,
                    name: "Cal".to_owned(),
                },
            ],
            listings: vec![LobbyListing {
                lobby: 42_001,
                pp: 1,
                proto: pp_net::PROTOCOL_VERSION,
                build: env!("CARGO_PKG_VERSION").to_owned(),
                mode: "ride".to_owned(),
                state: "gathering".to_owned(),
                course: "Penguin Pass".to_owned(),
                km: 10,
                ascent: 420,
                fingerprint: 0,
                pace: 2.5,
                riders: 2,
                max_riders: 16,
                address: None,
            }],
            in_lobby: false,
            hosting: false,
        }
    }
}

impl Lobby for ShotLobby {
    fn poll(&mut self) -> Vec<LobbyEvent> {
        self.events.drain(..).collect()
    }

    fn host(&mut self, _rules: &Rules, _visibility: Visibility) {
        if self.in_lobby {
            self.events.push_back(LobbyEvent::Failed(
                "Leave the current ride first.".to_owned(),
            ));
            return;
        }
        self.in_lobby = true;
        self.hosting = true;
        self.events.push_back(LobbyEvent::Joined);
    }

    fn join(&mut self, _target: JoinTarget) {
        if self.in_lobby {
            self.events.push_back(LobbyEvent::Failed(
                "Leave the current ride first.".to_owned(),
            ));
            return;
        }
        self.in_lobby = true;
        self.events.push_back(LobbyEvent::Joined);
    }

    fn leave(&mut self) {
        self.in_lobby = false;
        self.hosting = false;
        self.events.push_back(LobbyEvent::Left);
    }

    fn list(&mut self, _filter: &RideFilter) {
        self.events
            .push_back(LobbyEvent::Listed(self.listings.clone()));
    }

    fn invite(&mut self, _friend: PeerId) {}

    fn friends(&self) -> Vec<Friend> {
        self.friends.clone()
    }

    fn publish(&mut self, _summary: &RideSummary) {}

    fn take_host_io(&mut self) -> Option<Box<dyn HostIo>> {
        None
    }

    fn take_client_io(&mut self) -> Option<Box<dyn ClientIo>> {
        None
    }

    fn caps(&self) -> LobbyCaps {
        LobbyCaps {
            steam: true,
            direct: true,
        }
    }
}

/// In-memory [`Lobby`] for session tests.
#[cfg(test)]
pub(crate) struct MemoryLobby {
    events: std::collections::VecDeque<LobbyEvent>,
    shared: Option<std::sync::Arc<std::sync::Mutex<pp_net::MemoryNet>>>,
    visibility: Visibility,
    friends: Vec<Friend>,
    listings: Vec<LobbyListing>,
    summary: Option<RideSummary>,
    in_lobby: bool,
    /// Set by [`Lobby::host`]. Only the rider who opened the ride gets host transport.
    hosting: bool,
}

#[cfg(test)]
impl MemoryLobby {
    pub(crate) fn new() -> Self {
        Self {
            events: std::collections::VecDeque::new(),
            shared: None,
            visibility: Visibility::Friends,
            friends: Vec::new(),
            listings: Vec::new(),
            summary: None,
            in_lobby: false,
            hosting: false,
        }
    }

    pub(crate) fn pair() -> (Self, Self) {
        let shared = std::sync::Arc::new(std::sync::Mutex::new(pp_net::MemoryNet::new(
            pp_net::Faults::reliable(),
        )));
        let mut host = Self::new();
        host.shared = Some(shared.clone());
        let mut guest = Self::new();
        guest.shared = Some(shared);
        (host, guest)
    }

    pub(crate) fn set_friends(&mut self, friends: Vec<Friend>) {
        self.friends = friends;
    }

    pub(crate) fn set_listings(&mut self, listings: Vec<LobbyListing>) {
        self.listings = listings;
    }

    pub(crate) fn with_shared(shared: std::sync::Arc<std::sync::Mutex<pp_net::MemoryNet>>) -> Self {
        Self {
            events: std::collections::VecDeque::new(),
            shared: Some(shared),
            visibility: Visibility::Friends,
            friends: Vec::new(),
            listings: Vec::new(),
            summary: None,
            in_lobby: false,
            hosting: false,
        }
    }

    pub(crate) fn triple() -> (Self, Self, Self) {
        let shared = std::sync::Arc::new(std::sync::Mutex::new(pp_net::MemoryNet::new(
            pp_net::Faults::reliable(),
        )));
        (
            Self::with_shared(shared.clone()),
            Self::with_shared(shared.clone()),
            Self::with_shared(shared),
        )
    }
}

#[cfg(test)]
impl Lobby for MemoryLobby {
    fn poll(&mut self) -> Vec<LobbyEvent> {
        self.events.drain(..).collect()
    }

    fn host(&mut self, _rules: &Rules, visibility: Visibility) {
        if self.in_lobby {
            self.events.push_back(LobbyEvent::Failed(
                "Leave the current ride first.".to_owned(),
            ));
            return;
        }
        if self.shared.is_none() {
            self.shared = Some(std::sync::Arc::new(std::sync::Mutex::new(
                pp_net::MemoryNet::new(pp_net::Faults::reliable()),
            )));
        }
        self.visibility = visibility;
        self.in_lobby = true;
        self.hosting = true;
        self.events.push_back(LobbyEvent::Joined);
    }

    fn join(&mut self, _target: JoinTarget) {
        if self.in_lobby {
            self.events.push_back(LobbyEvent::Failed(
                "Leave the current ride first.".to_owned(),
            ));
            return;
        }
        if self.shared.is_none() {
            self.shared = Some(std::sync::Arc::new(std::sync::Mutex::new(
                pp_net::MemoryNet::new(pp_net::Faults::reliable()),
            )));
        }
        self.in_lobby = true;
        self.events.push_back(LobbyEvent::Joined);
    }

    fn leave(&mut self) {
        self.in_lobby = false;
        self.hosting = false;
        self.events.push_back(LobbyEvent::Left);
    }

    fn list(&mut self, _filter: &RideFilter) {
        self.events
            .push_back(LobbyEvent::Listed(self.listings.clone()));
    }

    fn invite(&mut self, _friend: PeerId) {}

    fn friends(&self) -> Vec<Friend> {
        self.friends.clone()
    }

    fn publish(&mut self, summary: &RideSummary) {
        self.summary = Some(summary.clone());
    }

    fn take_host_io(&mut self) -> Option<Box<dyn HostIo>> {
        if !self.hosting {
            return None;
        }
        let net = self.shared.as_ref()?.lock().ok()?;
        Some(net.host_io())
    }

    fn take_client_io(&mut self) -> Option<Box<dyn ClientIo>> {
        let net = self.shared.as_ref()?.lock().ok()?;
        Some(net.open_client().1)
    }

    fn caps(&self) -> LobbyCaps {
        LobbyCaps {
            steam: false,
            direct: true,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::align_distance;

    #[test]
    fn align_on_half_lap_boundary_picks_the_nearest_lap() {
        let lap = 100.0;
        let own = 49.0;
        let remote = 51.0;
        let aligned = align_distance(remote, own, lap);
        assert!((aligned - remote).abs() < 1e-9, "{aligned}");
    }

    #[test]
    fn align_leaves_distance_unchanged_for_bad_lap_length() {
        assert_eq!(align_distance(10.0, 5.0, 0.0), 10.0);
        assert_eq!(align_distance(10.0, 5.0, -1.0), 10.0);
    }

    #[test]
    fn align_leaves_distance_unchanged_for_non_finite_inputs() {
        assert!(align_distance(f64::NAN, 5.0, 100.0).is_nan());
        assert_eq!(align_distance(10.0, f64::INFINITY, 100.0), 10.0);
    }

    #[test]
    fn a_remote_a_lap_and_two_metres_ahead_lands_two_metres_ahead() {
        let own = 40.0;
        let lap = 100.0;
        let remote = own + lap + 2.0;
        let aligned = align_distance(remote, own, lap);
        assert!(
            (aligned - (own + 2.0)).abs() < 1e-9,
            "aligned {aligned}, wanted {}",
            own + 2.0
        );
    }
}
