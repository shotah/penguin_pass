//! `renet_steam` wrappers for the [`pp_net::HostIo`] and [`pp_net::ClientIo`] seams.

use std::time::Duration;

use pp_net::{ClientIo, HostIo};
use renet::{RenetClient, RenetServer};
use renet_steam::{SteamClientTransport, SteamServerTransport};

/// Host packets through Steam Datagram Relay.
pub struct SteamHostIo {
    transport: SteamServerTransport,
}

impl SteamHostIo {
    /// Wrap an already-built server transport.
    pub fn new(transport: SteamServerTransport) -> Self {
        Self { transport }
    }
}

impl HostIo for SteamHostIo {
    fn pump(&mut self, server: &mut RenetServer, _dt: Duration) {
        self.transport.update(server);
        self.transport.send_packets(server);
    }
}

/// Client packets through Steam Datagram Relay.
pub struct SteamClientIo {
    transport: SteamClientTransport,
}

impl SteamClientIo {
    /// Wrap an already-built client transport.
    pub fn new(transport: SteamClientTransport) -> Self {
        Self { transport }
    }

    /// Ask the underlying socket to close.
    pub fn disconnect(&mut self) {
        self.transport.disconnect();
    }
}

impl ClientIo for SteamClientIo {
    fn pump(&mut self, client: &mut RenetClient, _dt: Duration) {
        self.transport.update(client);
        if client.is_disconnected() {
            return;
        }
        if self.transport.disconnect_reason().is_some() {
            client.disconnect_due_to_transport();
            return;
        }
        if self.transport.send_packets(client).is_err() && !client.is_disconnected() {
            client.disconnect_due_to_transport();
        }
    }
}
