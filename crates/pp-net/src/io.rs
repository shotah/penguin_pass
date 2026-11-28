//! Transport seam. The room never opens a socket. [`crate::direct`] and Steam
//! implement these traits; tests use [`crate::MemoryNet`].

/// Moves packets between a [`renet::RenetServer`] and whatever carries them.
///
/// `pump` must not block and must not read the wall clock. `dt` is the
/// room's accepted tick. Call [`renet::RenetServer::add_connection`] when a
/// peer appears.
pub trait HostIo: Send {
    /// Exchange packets with the server.
    fn pump(&mut self, server: &mut renet::RenetServer, dt: std::time::Duration);
}

/// Moves packets between a [`renet::RenetClient`] and whatever carries them.
///
/// `pump` must not block and must not read the wall clock.
pub trait ClientIo: Send {
    /// Exchange packets with the client.
    fn pump(&mut self, client: &mut renet::RenetClient, dt: std::time::Duration);
}
