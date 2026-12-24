//! UDP host and join through `renet_netcode`. Loopback and LAN only.
//!
//! The frame loop drives the transport clock through [`HostIo::pump`] and
//! [`ClientIo::pump`]. Nothing here sleeps or reads the wall clock.

use std::collections::VecDeque;
use std::net::{Ipv4Addr, SocketAddr, UdpSocket};
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU32, Ordering};
use std::time::{Duration, Instant};

use crate::lan::LanDiscovery;

use renet::{RenetClient, RenetServer};
use renet_netcode::{
    ClientAuthentication, NetcodeClientTransport, NetcodeServerTransport, ServerAuthentication,
    ServerConfig,
};

use crate::io::{ClientIo, HostIo};
use crate::limits::MAX_RIDERS;
use crate::lobby::{
    Friend, JoinTarget, Lobby, LobbyCaps, LobbyEvent, LobbyListing, PeerId, RideFilter,
    RideSummary, Visibility,
};
use crate::wire::{PROTOCOL_VERSION, Rules};

/// Default UDP port for direct connect.
pub const DEFAULT_PORT: u16 = 7979;

/// Player-safe errors for host and join.
#[derive(Debug, thiserror::Error)]
pub enum DirectError {
    /// The port is already taken on this machine.
    #[error("This port is already in use.")]
    AddrInUse,
    /// The OS refused a socket.
    #[error("Could not open the network socket.")]
    Socket(#[from] std::io::Error),
    /// The netcode host could not start.
    #[error("Could not host on this network.")]
    HostFailed(String),
    /// The netcode client could not start.
    #[error("Could not join that ride.")]
    JoinFailed(String),
}

/// Parse an IPv4 address with an optional port. Uses [`DEFAULT_PORT`] when absent.
/// Trims surrounding whitespace. Rejects port 0 and non-IPv4 forms (including
/// leading-zero octets rejected by the standard parser).
pub fn parse_address(text: &str) -> Option<SocketAddr> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    let parsed = if text.contains(':') {
        text.parse::<SocketAddr>().ok()
    } else {
        format!("{text}:{DEFAULT_PORT}").parse().ok()
    }?;
    if !matches!(parsed.ip(), std::net::IpAddr::V4(_)) || parsed.port() == 0 {
        return None;
    }
    Some(parsed)
}

/// Bind a UDP host on `0.0.0.0:port`. Port `0` lets the OS choose.
pub fn host(port: u16) -> Result<(Box<dyn HostIo>, SocketAddr), DirectError> {
    let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, port)).map_err(|err| {
        if err.kind() == std::io::ErrorKind::AddrInUse {
            DirectError::AddrInUse
        } else {
            DirectError::Socket(err)
        }
    })?;
    let bound = socket.local_addr().map_err(DirectError::Socket)?;
    let connect_addr = SocketAddr::from((Ipv4Addr::LOCALHOST, bound.port()));
    let server_config = ServerConfig {
        current_time: Duration::ZERO,
        max_clients: usize::from(MAX_RIDERS),
        protocol_id: protocol_id(),
        public_addresses: vec![connect_addr],
        authentication: ServerAuthentication::Unsecure,
    };
    let transport = NetcodeServerTransport::new(server_config, socket)
        .map_err(|err| DirectError::HostFailed(err.to_string()))?;
    Ok((Box::new(DirectHost { transport }), connect_addr))
}

/// Open a UDP client aimed at `server`.
pub fn join(server: SocketAddr) -> Result<Box<dyn ClientIo>, DirectError> {
    let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)).map_err(DirectError::Socket)?;
    let authentication = ClientAuthentication::Unsecure {
        server_addr: server,
        client_id: next_client_id(),
        protocol_id: protocol_id(),
        user_data: None,
    };
    let transport = NetcodeClientTransport::new(Duration::ZERO, authentication, socket)
        .map_err(|err| DirectError::JoinFailed(err.to_string()))?;
    Ok(Box::new(DirectClient { transport }))
}

fn protocol_id() -> u64 {
    0x5070_6E67_7500_0000 | u64::from(PROTOCOL_VERSION)
}

fn next_client_id() -> u64 {
    static BASE: OnceLock<u64> = OnceLock::new();
    static NEXT: AtomicU32 = AtomicU32::new(0);
    let base = *BASE.get_or_init(|| {
        let pid = u64::from(std::process::id());
        pid.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1
    });
    let slot = u64::from(NEXT.fetch_add(1, Ordering::Relaxed));
    base.wrapping_add(slot)
}

struct DirectHost {
    transport: NetcodeServerTransport,
}

impl HostIo for DirectHost {
    fn pump(&mut self, server: &mut RenetServer, dt: Duration) {
        if self.transport.update(dt, server).is_err() {
            return;
        }
        self.transport.send_packets(server);
    }
}

struct DirectClient {
    transport: NetcodeClientTransport,
}

impl ClientIo for DirectClient {
    fn pump(&mut self, client: &mut RenetClient, dt: Duration) {
        match self.transport.update(dt, client) {
            Ok(()) => {}
            Err(_) if self.transport.disconnect_reason().is_some() => {
                if !client.is_disconnected() {
                    client.disconnect_due_to_transport();
                }
            }
            Err(_) => {}
        }
        if client.is_disconnected() {
            return;
        }
        if self.transport.disconnect_reason().is_some() {
            client.disconnect_due_to_transport();
            return;
        }
        let _ = self.transport.send_packets(client);
    }
}

/// Direct-connect lobby: host or join by address. LAN discovery feeds [`Self::set_listings`].
pub struct DirectLobby {
    bind_port: u16,
    events: VecDeque<LobbyEvent>,
    host_io: Option<Box<dyn HostIo>>,
    client_io: Option<Box<dyn ClientIo>>,
    listings: Vec<LobbyListing>,
    summary: Option<RideSummary>,
    in_lobby: bool,
    lan: Option<LanDiscovery>,
    own_mdns_fullname: Option<String>,
    list_unavailable_sent: bool,
    hosted_port: Option<u16>,
}

fn filter_listings(rows: Vec<LobbyListing>, filter: &RideFilter) -> Vec<LobbyListing> {
    rows.into_iter()
        .filter(|row| row.proto == filter.proto)
        .filter(|row| row.max_riders.saturating_sub(row.riders) >= filter.min_free_slots)
        .collect()
}

impl DirectLobby {
    /// Prefer this UDP port when hosting. `0` lets the OS choose.
    pub fn new(bind_port: u16) -> Self {
        Self::with_lan(bind_port, None)
    }

    /// Like [`Self::new`] but starts mDNS advertise and browse when the daemon is available.
    pub fn with_lan_discovery(bind_port: u16) -> Self {
        Self::with_lan(bind_port, LanDiscovery::try_new())
    }

    #[cfg(test)]
    pub(crate) fn with_lan_discovery_unavailable(bind_port: u16) -> Self {
        Self::with_lan(bind_port, Some(LanDiscovery::unavailable()))
    }

    fn with_lan(bind_port: u16, lan: Option<LanDiscovery>) -> Self {
        Self {
            bind_port,
            events: Vec::new().into(),
            host_io: None,
            client_io: None,
            listings: Vec::new(),
            summary: None,
            in_lobby: false,
            lan,
            own_mdns_fullname: None,
            list_unavailable_sent: false,
            hosted_port: None,
        }
    }

    fn sync_lan_publish(&mut self) {
        let Some(lan) = self.lan.as_mut() else {
            return;
        };
        let (Some(summary), Some(port)) = (self.summary.as_ref(), self.hosted_port) else {
            return;
        };
        lan.publish(port, summary);
        self.own_mdns_fullname = lan.own_fullname();
    }

    fn lan_poll(&mut self) {
        if let Some(lan) = self.lan.as_mut() {
            lan.poll(Instant::now());
            self.listings = lan.listings(self.own_mdns_fullname.as_deref());
        }
    }

    /// Replace rows a LAN discovery worker found.
    pub fn set_listings(&mut self, listings: Vec<LobbyListing>) {
        self.listings = listings;
    }

    /// Metadata last passed to [`Lobby::publish`].
    pub fn summary(&self) -> Option<&RideSummary> {
        self.summary.as_ref()
    }
}

impl Lobby for DirectLobby {
    fn poll(&mut self) -> Vec<LobbyEvent> {
        self.lan_poll();
        self.events.drain(..).collect()
    }

    fn host(&mut self, _rules: &Rules, _visibility: Visibility) {
        if self.in_lobby {
            self.events
                .push_back(LobbyEvent::Failed("Leave the current ride first.".into()));
            return;
        }
        match host(self.bind_port) {
            Ok((io, addr)) => {
                self.host_io = Some(io);
                self.in_lobby = true;
                self.hosted_port = Some(addr.port());
                self.sync_lan_publish();
                self.events.push_back(LobbyEvent::Joined);
            }
            Err(DirectError::AddrInUse) => self
                .events
                .push_back(LobbyEvent::Failed("This port is already in use.".into())),
            Err(err) => self.events.push_back(LobbyEvent::Failed(err.to_string())),
        }
    }

    fn join(&mut self, target: JoinTarget) {
        if self.in_lobby {
            self.events
                .push_back(LobbyEvent::Failed("Leave the current ride first.".into()));
            return;
        }
        let addr = match target {
            JoinTarget::Address(text) => match parse_address(&text) {
                Some(addr) => addr,
                None => {
                    self.events
                        .push_back(LobbyEvent::Failed("That address is not valid.".into()));
                    return;
                }
            },
            JoinTarget::Lobby(id) => {
                let Some(row) = self.listings.iter().find(|row| row.lobby == id) else {
                    self.events
                        .push_back(LobbyEvent::Failed("That ride was not found.".into()));
                    return;
                };
                let Some(text) = row.address.as_deref() else {
                    self.events.push_back(LobbyEvent::Failed(
                        "That ride has no address to join.".into(),
                    ));
                    return;
                };
                match parse_address(text) {
                    Some(addr) => addr,
                    None => {
                        self.events
                            .push_back(LobbyEvent::Failed("That address is not valid.".into()));
                        return;
                    }
                }
            }
            JoinTarget::Friend(_) => {
                self.events
                    .push_back(LobbyEvent::Failed("Friend join needs Steam.".into()));
                return;
            }
        };
        match join(addr) {
            Ok(io) => {
                self.client_io = Some(io);
                self.in_lobby = true;
                self.events.push_back(LobbyEvent::Joined);
            }
            Err(err) => self.events.push_back(LobbyEvent::Failed(err.to_string())),
        }
    }

    fn leave(&mut self) {
        if let Some(lan) = self.lan.as_mut() {
            lan.stop_advertise();
        }
        self.host_io = None;
        self.client_io = None;
        self.in_lobby = false;
        self.own_mdns_fullname = None;
        self.hosted_port = None;
        self.events.push_back(LobbyEvent::Left);
    }

    fn list(&mut self, filter: &RideFilter) {
        if let Some(lan) = self.lan.as_mut() {
            if !lan.is_available() {
                if !self.list_unavailable_sent {
                    self.list_unavailable_sent = true;
                    self.events.push_back(LobbyEvent::Failed(
                        "Local network search is not available. Join by address instead.".into(),
                    ));
                }
                self.events.push_back(LobbyEvent::Listed(Vec::new()));
                return;
            }
            if !lan.ensure_browse() {
                if !self.list_unavailable_sent {
                    self.list_unavailable_sent = true;
                    self.events.push_back(LobbyEvent::Failed(
                        "Local network search is not available. Join by address instead.".into(),
                    ));
                }
                self.events.push_back(LobbyEvent::Listed(Vec::new()));
                return;
            }
            lan.poll(Instant::now());
            let rows = lan.listings(self.own_mdns_fullname.as_deref());
            self.listings = rows.clone();
            self.events
                .push_back(LobbyEvent::Listed(filter_listings(rows, filter)));
            return;
        }
        self.events.push_back(LobbyEvent::Listed(filter_listings(
            self.listings.clone(),
            filter,
        )));
    }

    fn invite(&mut self, _friend: PeerId) {}

    fn friends(&self) -> Vec<Friend> {
        Vec::new()
    }

    fn publish(&mut self, summary: &RideSummary) {
        self.summary = Some(summary.clone());
        self.sync_lan_publish();
    }

    fn take_host_io(&mut self) -> Option<Box<dyn HostIo>> {
        self.host_io.take()
    }

    fn take_client_io(&mut self) -> Option<Box<dyn ClientIo>> {
        self.client_io.take()
    }

    fn caps(&self) -> LobbyCaps {
        LobbyCaps {
            steam: false,
            direct: true,
        }
    }
}

impl Drop for DirectLobby {
    fn drop(&mut self) {
        if let Some(lan) = self.lan.as_mut() {
            lan.stop_advertise();
        }
    }
}

#[cfg(test)]
mod lan_lobby_tests {
    use super::*;
    use crate::lobby::RideSummary;

    fn sample_summary() -> RideSummary {
        RideSummary {
            pp: 1,
            proto: 1,
            build: "test".to_owned(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: "Test".to_owned(),
            km: 10,
            ascent: 0,
            fingerprint: 1,
            pace: 2.0,
            riders: 1,
            max_riders: 16,
        }
    }

    #[test]
    fn with_lan_discovery_unavailable_list_does_not_panic() {
        let mut lobby = DirectLobby::with_lan_discovery_unavailable(0);
        lobby.list(&RideFilter {
            proto: 1,
            min_free_slots: 1,
        });
        let events = lobby.poll();
        assert!(events.iter().any(|e| matches!(e, LobbyEvent::Failed(_))));
        assert!(
            events
                .iter()
                .any(|e| matches!(e, LobbyEvent::Listed(v) if v.is_empty()))
        );
        lobby.host(&Rules::ride(), Visibility::Open);
        lobby.publish(&sample_summary());
        let _ = lobby.poll();
    }

    #[test]
    fn filter_listings_proto_and_free_slots() {
        let rows = vec![
            LobbyListing {
                lobby: 1,
                pp: 1,
                proto: 2,
                build: String::new(),
                mode: "ride".to_owned(),
                state: "gathering".to_owned(),
                course: "A".to_owned(),
                km: 10,
                ascent: 0,
                fingerprint: 0,
                pace: 0.0,
                riders: 0,
                max_riders: 16,
                address: None,
            },
            LobbyListing {
                lobby: 2,
                pp: 1,
                proto: 1,
                build: String::new(),
                mode: "ride".to_owned(),
                state: "gathering".to_owned(),
                course: "B".to_owned(),
                km: 10,
                ascent: 0,
                fingerprint: 0,
                pace: 0.0,
                riders: 15,
                max_riders: 16,
                address: None,
            },
            LobbyListing {
                lobby: 3,
                pp: 1,
                proto: 1,
                build: String::new(),
                mode: "ride".to_owned(),
                state: "gathering".to_owned(),
                course: "C".to_owned(),
                km: 10,
                ascent: 0,
                fingerprint: 0,
                pace: 0.0,
                riders: 1,
                max_riders: 16,
                address: None,
            },
        ];
        let filtered = filter_listings(
            rows,
            &RideFilter {
                proto: 1,
                min_free_slots: 2,
            },
        );
        assert_eq!(filtered.len(), 1);
        assert_eq!(filtered[0].lobby, 3);
    }

    #[test]
    fn with_lan_discovery_constructor_does_not_panic() {
        let mut lobby = DirectLobby::with_lan_discovery(0);
        lobby.list(&RideFilter {
            proto: 1,
            min_free_slots: 0,
        });
        let _ = lobby.poll();
    }
}

#[cfg(test)]
mod address_tests {
    use super::*;

    #[test]
    fn parse_ipv4_default_port() {
        let addr = parse_address("127.0.0.1").expect("ipv4");
        assert_eq!(addr, SocketAddr::from((Ipv4Addr::LOCALHOST, DEFAULT_PORT)));
    }

    #[test]
    fn parse_ipv4_with_port() {
        let addr = parse_address("192.168.1.10:9000").expect("ipv4");
        assert_eq!(addr.port(), 9000);
    }

    #[test]
    fn parse_rejects_empty_and_ipv6() {
        assert!(parse_address("").is_none());
        assert!(parse_address("   ").is_none());
        assert!(parse_address("::1").is_none());
        assert!(parse_address("localhost").is_none());
        assert!(parse_address("127.0.0.1abc").is_none());
    }

    #[test]
    fn parse_trims_surrounding_whitespace() {
        let addr = parse_address(" 127.0.0.1 ").expect("trimmed ipv4");
        assert_eq!(addr, SocketAddr::from((Ipv4Addr::LOCALHOST, DEFAULT_PORT)));
    }

    #[test]
    fn parse_rejects_port_zero_and_rust_ipv4_leading_zeros() {
        assert!(parse_address("127.0.0.1:0").is_none());
        assert!(parse_address("027.0.0.1").is_none());
        assert!(parse_address("01.02.03.04").is_none());
    }

    #[test]
    fn parse_rejects_bad_port_and_host() {
        assert!(parse_address("127.0.0.1:65536").is_none());
        assert!(parse_address("10.0.0.2:").is_none());
        assert!(parse_address("256.0.0.1").is_none());
    }
}
