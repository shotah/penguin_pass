//! Steam lobby implementation of [`pp_net::Lobby`].

use std::collections::VecDeque;
use std::sync::mpsc::{self, Receiver, Sender, TryRecvError};

use pp_net::{
    DirectLobby, Friend, JoinTarget, Lobby, LobbyCaps, LobbyEvent, LobbyListing, MAX_RIDERS,
    PROTOCOL_VERSION, PeerId, RideFilter, RideSummary, Rules, Visibility,
};
use renet_steam::{
    AccessPermission, SteamClientTransport, SteamServerConfig, SteamServerTransport,
};
use steamworks::{
    CallbackHandle, Client, ComparisonFilter, FriendFlags, FriendState, GameLobbyJoinRequested,
    GameRichPresenceJoinRequested, LobbyId, LobbyKey, LobbyListFilter, LobbyType, Matchmaking,
    NumberFilter, SteamId, StringFilter, StringFilterKind,
};

use crate::transport::{SteamClientIo, SteamHostIo};

/// Which transport path is active for this lobby session.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
enum ActiveBackend {
    #[default]
    None,
    Steam,
    Direct,
}

enum Completion {
    Hosted(LobbyId),
    HostFailed(String),
    JoinedLobby(LobbyId),
    JoinFailed(String),
    Listed(Vec<LobbyListing>),
    ListFailed(String),
    OverlayJoin(LobbyId),
}

/// Steam lobbies plus direct connect on the same [`Lobby`] handle.
pub struct SteamLobby {
    client: Client,
    direct: DirectLobby,
    events: VecDeque<LobbyEvent>,
    completions: Receiver<Completion>,
    completion_tx: Sender<Completion>,
    _callback_handles: Vec<CallbackHandle>,
    current_lobby: Option<LobbyId>,
    tracked_owner: Option<u64>,
    published: Option<RideSummary>,
    pending_host: Option<SteamHostIo>,
    pending_client: Option<SteamClientIo>,
    active: ActiveBackend,
    local_id: u64,
    host_pending: bool,
    join_pending: bool,
}

impl SteamLobby {
    /// Local display name from Steam.
    pub fn persona_name(&self) -> String {
        self.client.friends().name()
    }

    /// Friends returned with the immediate list flag.
    pub fn friend_count(&self) -> usize {
        self.client
            .friends()
            .get_friends(FriendFlags::IMMEDIATE)
            .len()
    }

    /// Steam lobby id while this player is in a ride.
    pub fn current_lobby_id(&self) -> Option<u64> {
        self.current_lobby.map(|id| id.raw())
    }

    /// Open the Steam overlay invite dialog for the current lobby.
    pub fn activate_invite_dialog(&self) {
        let Some(lobby) = self.current_lobby else {
            return;
        };
        self.client.friends().activate_invite_dialog(lobby);
    }

    /// Start Steam for `app_id`. Use Valve test app 480 until the game has its own id.
    ///
    /// `bind_port` is the UDP port the embedded direct lobby uses for address joins and LAN.
    pub fn new(app_id: u32, bind_port: u16) -> Result<Self, crate::error::SteamError> {
        let client = Client::init_app(app_id).map_err(crate::error::init_error)?;
        client.networking_utils().init_relay_network_access();

        let (completion_tx, completions) = mpsc::channel();
        let mut callback_handles = Vec::new();

        let tx_overlay = completion_tx.clone();
        callback_handles.push(
            client.register_callback(move |req: GameLobbyJoinRequested| {
                let _ = tx_overlay.send(Completion::OverlayJoin(req.lobby_steam_id));
            }),
        );

        let tx_rich = completion_tx.clone();
        callback_handles.push(client.register_callback(
            move |req: GameRichPresenceJoinRequested| {
                if let Some(id) = parse_connect_lobby(&req.connect) {
                    let _ = tx_rich.send(Completion::OverlayJoin(LobbyId::from_raw(id)));
                }
            },
        ));

        let local_id = client.user().steam_id().raw();

        Ok(Self {
            client,
            direct: DirectLobby::with_lan_discovery(bind_port),
            events: VecDeque::new(),
            completions,
            completion_tx,
            _callback_handles: callback_handles,
            current_lobby: None,
            tracked_owner: None,
            published: None,
            pending_host: None,
            pending_client: None,
            active: ActiveBackend::None,
            local_id,
            host_pending: false,
            join_pending: false,
        })
    }

    fn fail_if_busy(&mut self) -> bool {
        if self.current_lobby.is_some() || self.host_pending || self.join_pending {
            self.events
                .push_back(LobbyEvent::Failed("Leave the current ride first.".into()));
            return true;
        }
        false
    }

    fn visibility_type(visibility: Visibility) -> LobbyType {
        match visibility {
            Visibility::Invite => LobbyType::Private,
            Visibility::Friends => LobbyType::FriendsOnly,
            Visibility::Open => LobbyType::Public,
        }
    }

    fn drain_completions(&mut self) {
        loop {
            match self.completions.try_recv() {
                Ok(Completion::Hosted(lobby)) => {
                    self.host_pending = false;
                    self.on_entered_lobby(lobby, true);
                }
                Ok(Completion::HostFailed(msg)) => {
                    self.host_pending = false;
                    self.events.push_back(LobbyEvent::Failed(msg));
                }
                Ok(Completion::JoinedLobby(lobby)) => {
                    self.join_pending = false;
                    self.on_entered_lobby(lobby, false);
                }
                Ok(Completion::JoinFailed(msg)) => {
                    self.join_pending = false;
                    self.events.push_back(LobbyEvent::Failed(msg));
                }
                Ok(Completion::Listed(rows)) => {
                    self.events.push_back(LobbyEvent::Listed(rows));
                }
                Ok(Completion::ListFailed(msg)) => {
                    self.events.push_back(LobbyEvent::Failed(msg));
                    self.events.push_back(LobbyEvent::Listed(Vec::new()));
                }
                Ok(Completion::OverlayJoin(lobby)) => {
                    self.events
                        .push_back(LobbyEvent::InviteAccepted { lobby: lobby.raw() });
                    if self.current_lobby.map(|cur| cur.raw()) != Some(lobby.raw()) {
                        self.start_join_lobby(lobby);
                    }
                }
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => break,
            }
        }
    }

    fn on_entered_lobby(&mut self, lobby: LobbyId, hosted: bool) {
        self.active = ActiveBackend::Steam;
        self.current_lobby = Some(lobby);
        let owner = self.client.matchmaking().lobby_owner(lobby).raw();
        self.tracked_owner = Some(owner);
        self.apply_stored_metadata(lobby);
        if hosted || owner == self.local_id {
            match build_host_transport(self.client.clone(), lobby) {
                Ok(io) => self.pending_host = Some(io),
                Err(msg) => {
                    self.events.push_back(LobbyEvent::Failed(msg));
                    return;
                }
            }
            self.pending_client = None;
        } else {
            match build_client_transport(self.client.clone(), SteamId::from_raw(owner)) {
                Ok(io) => self.pending_client = Some(io),
                Err(msg) => {
                    self.events.push_back(LobbyEvent::Failed(msg));
                    return;
                }
            }
            self.pending_host = None;
        }
        self.events.push_back(LobbyEvent::Joined);
    }

    fn apply_stored_metadata(&mut self, lobby: LobbyId) {
        let mm = self.client.matchmaking();
        if mm.lobby_owner(lobby).raw() != self.local_id {
            return;
        }
        let pairs = if let Some(ref summary) = self.published {
            summary.to_pairs()
        } else {
            default_host_pairs()
        };
        write_pairs(&mm, lobby, &pairs);
    }

    fn start_join_lobby(&mut self, lobby: LobbyId) {
        if self.fail_if_busy() {
            return;
        }
        self.join_pending = true;
        let tx = self.completion_tx.clone();
        self.client
            .matchmaking()
            .join_lobby(lobby, move |result| match result {
                Ok(id) => {
                    let _ = tx.send(Completion::JoinedLobby(id));
                }
                Err(()) => {
                    let _ = tx.send(Completion::JoinFailed("Could not join that ride.".into()));
                }
            });
    }

    fn rebuild_for_owner(&mut self, lobby: LobbyId, owner: u64) {
        if owner == self.local_id {
            self.pending_client = None;
            if let Ok(io) = build_host_transport(self.client.clone(), lobby) {
                self.pending_host = Some(io);
            }
        } else {
            self.pending_host = None;
            if let Ok(io) = build_client_transport(self.client.clone(), SteamId::from_raw(owner)) {
                self.pending_client = Some(io);
            }
        }
    }

    fn watch_owner(&mut self) {
        let Some(lobby) = self.current_lobby else {
            return;
        };
        let owner = self.client.matchmaking().lobby_owner(lobby).raw();
        let Some(prev) = self.tracked_owner else {
            self.tracked_owner = Some(owner);
            return;
        };
        if prev == owner {
            return;
        }
        self.tracked_owner = Some(owner);
        self.events
            .push_back(LobbyEvent::OwnerChanged { new_owner: owner });
        self.rebuild_for_owner(lobby, owner);
    }

    fn clear_steam_session(&mut self) {
        if self.active == ActiveBackend::Steam
            && let Some(lobby) = self.current_lobby
        {
            self.client.matchmaking().leave_lobby(lobby);
        }
        if let Some(mut client_io) = self.pending_client.take() {
            client_io.disconnect();
        }
        self.pending_host = None;
        self.current_lobby = None;
        self.tracked_owner = None;
        self.active = ActiveBackend::None;
        self.client.friends().clear_rich_presence();
    }
}

impl Lobby for SteamLobby {
    fn poll(&mut self) -> Vec<LobbyEvent> {
        self.client.run_callbacks();
        self.drain_completions();
        self.watch_owner();
        let mut out: Vec<LobbyEvent> = self.events.drain(..).collect();
        out.extend(self.direct.poll());
        out
    }

    fn host(&mut self, _rules: &Rules, visibility: Visibility) {
        if self.fail_if_busy() {
            return;
        }
        self.host_pending = true;
        let ty = Self::visibility_type(visibility);
        let tx = self.completion_tx.clone();
        let cap = u32::from(MAX_RIDERS);
        self.client
            .matchmaking()
            .create_lobby(ty, cap, move |res| match res {
                Ok(lobby) => {
                    let _ = tx.send(Completion::Hosted(lobby));
                }
                Err(_err) => {
                    let _ = tx.send(Completion::HostFailed(
                        "Could not host a Steam ride.".into(),
                    ));
                }
            });
    }

    fn join(&mut self, target: JoinTarget) {
        match target {
            JoinTarget::Address(text) => {
                if self.fail_if_busy() {
                    return;
                }
                self.active = ActiveBackend::Direct;
                self.direct.join(JoinTarget::Address(text));
            }
            JoinTarget::Lobby(id) => self.start_join_lobby(LobbyId::from_raw(id)),
            JoinTarget::Friend(friend_id) => {
                if self.fail_if_busy() {
                    return;
                }
                let friend = self
                    .client
                    .friends()
                    .get_friend(SteamId::from_raw(friend_id));
                let Some(game) = friend.game_played() else {
                    self.events
                        .push_back(LobbyEvent::Failed("That friend is not in a ride.".into()));
                    return;
                };
                if game.lobby.raw() == 0 {
                    self.events
                        .push_back(LobbyEvent::Failed("That friend is not in a ride.".into()));
                    return;
                }
                self.start_join_lobby(game.lobby);
            }
        }
    }

    fn leave(&mut self) {
        let was_steam = self.active == ActiveBackend::Steam && self.current_lobby.is_some();
        let was_direct = self.active == ActiveBackend::Direct;
        self.host_pending = false;
        self.join_pending = false;
        self.clear_steam_session();
        if was_direct {
            self.direct.leave();
        } else if was_steam {
            self.events.push_back(LobbyEvent::Left);
        }
    }

    fn list(&mut self, filter: &RideFilter) {
        let proto_byte = filter.proto;
        let proto_key = filter.proto.to_string();
        let min_slots = filter.min_free_slots;
        self.client
            .matchmaking()
            .set_lobby_list_filter(LobbyListFilter {
                string: Some(vec![
                    StringFilter(LobbyKey::new("pp"), "1", StringFilterKind::Equal),
                    StringFilter(LobbyKey::new("proto"), &proto_key, StringFilterKind::Equal),
                ]),
                number: Some(vec![NumberFilter(
                    LobbyKey::new("proto"),
                    i32::from(filter.proto),
                    ComparisonFilter::Equal,
                )]),
                open_slots: Some(min_slots),
                ..Default::default()
            });
        let client = self.client.clone();
        let tx = self.completion_tx.clone();
        self.client
            .matchmaking()
            .request_lobby_list(move |result| match result {
                Ok(ids) => {
                    let rows = build_listings(&client, ids, proto_byte, min_slots);
                    let _ = tx.send(Completion::Listed(rows));
                }
                Err(_err) => {
                    let _ = tx.send(Completion::ListFailed(
                        "Could not fetch the ride list.".into(),
                    ));
                }
            });
    }

    fn invite(&mut self, friend: PeerId) {
        if friend == 0 {
            self.activate_invite_dialog();
            return;
        }
        let Some(lobby) = self.current_lobby else {
            return;
        };
        let connect = format!("+connect_lobby {}", lobby.raw());
        let steam_friend = self.client.friends().get_friend(SteamId::from_raw(friend));
        steam_friend.invite_user_to_game(&connect);
    }

    fn friends(&self) -> Vec<Friend> {
        let flags = FriendFlags::IMMEDIATE;
        self.client
            .friends()
            .get_friends(flags)
            .into_iter()
            .filter(|f| friend_is_online(f.state()))
            .map(|f| Friend {
                id: f.id().raw(),
                name: f.name(),
            })
            .collect()
    }

    fn publish(&mut self, summary: &RideSummary) {
        self.published = Some(summary.clone());
        let Some(lobby) = self.current_lobby else {
            return;
        };
        let mm = self.client.matchmaking();
        if mm.lobby_owner(lobby).raw() == self.local_id {
            write_pairs(&mm, lobby, &summary.to_pairs());
            let joinable = !(summary.mode == "race" && summary.state != "gathering");
            let _ = mm.set_lobby_joinable(lobby, joinable);
        }
        let friends = self.client.friends();
        let status = format!("{}, {} riders", summary.course, summary.riders);
        let _ = friends.set_rich_presence("status", Some(&status));
        let group = lobby.raw().to_string();
        let _ = friends.set_rich_presence("steam_player_group", Some(&group));
        let size = summary.riders.to_string();
        let _ = friends.set_rich_presence("steam_player_group_size", Some(&size));
        let connect = format!("+connect_lobby {}", lobby.raw());
        let _ = friends.set_rich_presence("connect", Some(&connect));
    }

    fn take_host_io(&mut self) -> Option<Box<dyn pp_net::HostIo>> {
        if self.active == ActiveBackend::Direct {
            return self.direct.take_host_io();
        }
        self.pending_host
            .take()
            .map(|io| Box::new(io) as Box<dyn pp_net::HostIo>)
    }

    fn take_client_io(&mut self) -> Option<Box<dyn pp_net::ClientIo>> {
        if self.active == ActiveBackend::Direct {
            return self.direct.take_client_io();
        }
        self.pending_client
            .take()
            .map(|io| -> Box<dyn pp_net::ClientIo> { Box::new(io) })
    }

    fn caps(&self) -> LobbyCaps {
        LobbyCaps {
            steam: true,
            direct: true,
        }
    }
}

fn friend_is_online(state: FriendState) -> bool {
    !matches!(state, FriendState::Offline | FriendState::Invisible)
}

fn parse_connect_lobby(connect: &str) -> Option<u64> {
    let trimmed = connect.trim();
    let rest = trimmed
        .strip_prefix("+connect_lobby ")
        .or_else(|| trimmed.strip_prefix("connect_lobby "))?;
    rest.trim().parse().ok()
}

fn default_host_pairs() -> Vec<(&'static str, String)> {
    vec![("pp", "1".into()), ("proto", PROTOCOL_VERSION.to_string())]
}

fn write_pairs(mm: &Matchmaking, lobby: LobbyId, pairs: &[(&'static str, String)]) {
    for (key, value) in pairs {
        let _ = mm.set_lobby_data(lobby, key, value);
    }
}

fn lobby_pairs(mm: &Matchmaking, lobby: LobbyId) -> Vec<(String, String)> {
    let count = mm.lobby_data_count(lobby);
    let mut out = Vec::new();
    for idx in 0..count {
        if let Some(pair) = mm.lobby_data_by_index(lobby, idx) {
            out.push(pair);
        }
    }
    out
}

fn build_listings(
    client: &Client,
    ids: Vec<LobbyId>,
    proto: u8,
    min_free_slots: u8,
) -> Vec<LobbyListing> {
    let mm = client.matchmaking();
    let mut rows = Vec::new();
    for id in ids {
        let pairs = lobby_pairs(&mm, id);
        let Some(mut row) = LobbyListing::from_pairs(id.raw(), &pairs) else {
            continue;
        };
        let members = mm.lobby_member_count(id);
        row.riders = u8::try_from(members).unwrap_or(u8::MAX);
        if row.proto != proto {
            continue;
        }
        if row.max_riders.saturating_sub(row.riders) < min_free_slots {
            continue;
        }
        rows.push(row);
    }
    rows
}

fn build_host_transport(client: Client, lobby: LobbyId) -> Result<SteamHostIo, String> {
    let config = SteamServerConfig {
        max_clients: usize::from(MAX_RIDERS),
        access_permission: AccessPermission::InLobby(lobby),
    };
    match SteamServerTransport::new(client, config) {
        Ok(transport) => Ok(SteamHostIo::new(transport)),
        Err(_invalid) => Err("Could not open the ride connection.".into()),
    }
}

fn build_client_transport(client: Client, owner: SteamId) -> Result<SteamClientIo, String> {
    match SteamClientTransport::new(client, &owner) {
        Ok(transport) => Ok(SteamClientIo::new(transport)),
        Err(_invalid) => Err("Could not join that ride.".into()),
    }
}
