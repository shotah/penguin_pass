//! Multiplayer protocol and ride room for Penguin Pass.
//!
//! Messages, the host and client rooms, clock sync, and remote-rider
//! smoothing live here. Direct connect over UDP lives in [`direct`], with
//! optional LAN discovery in [`lan`]. The in-memory pipe is for tests.
//! Nothing here links Godot or talks to Steam.
//! See `docs/multiplayer.md`.
//!
//! ```
//! use pp_net::{encode, decode, Hello, Message, PROTOCOL_VERSION};
//!
//! let hello = Message::Hello(Hello {
//!     build: "0.1.3".into(),
//!     name: "Ada".into(),
//!     preset: "nils".into(),
//!     kit: "default".into(),
//!     real_trainer: false,
//!     previous_rider_id: None,
//! });
//! let bytes = encode(&hello).expect("hello encodes");
//! assert_eq!(&bytes[..2], &[1, PROTOCOL_VERSION]);
//! assert_eq!(decode(&bytes).expect("hello decodes"), hello);
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod clock;
mod direct;
mod io;
mod lan;
mod limits;
mod lobby;
mod memory;
mod room;
mod smooth;
mod wire;

pub use direct::{
    DEFAULT_PORT, DirectError, DirectLobby, host as direct_host, join as direct_join, parse_address,
};
pub use io::{ClientIo, HostIo};
pub use lan::{LanDiscovery, RideAdvertiser, RideBrowser, SERVICE_TYPE, lobby_id_from_address};
pub use limits::{
    MAX_ID_CHARS, MAX_NAME_CHARS, MAX_OCCUPANTS, MAX_POWER_W, MAX_RIDERS, MAX_ROUTE_JSON_BYTES,
    MAX_SPEED_CM_S, MAX_SPEED_MPS, MAX_TICK_S,
};
pub use lobby::{
    Friend, JoinTarget, Lobby, LobbyCaps, LobbyEvent, LobbyListing, PeerId, RideFilter,
    RideSummary, Visibility,
};
pub use memory::{Faults, MemoryNet};
pub use room::{ClientRoom, Handover, HostRoom, LocalIdentity, RoomEvent};
pub use smooth::RemoteView;
pub use wire::{
    BotDesc, BotRoster, CHANNEL_CLOCK, CHANNEL_RELIABLE, CHANNEL_STATE, Countdown, CourseOffer,
    CoursePayload, Finish, HOST_PEER_ID, Hello, Message, PROTOCOL_VERSION, Ping, Pong, Refuse,
    RefuseReason, ResultRow, Results, RideMode, RideState, RiderFlags, RiderInfo, RiderQuantities,
    RiderState, Roster, Rules, Snapshot, SnapshotEntry, Welcome, WireError, decode, encode,
};

#[cfg(test)]
mod direct_tests;
#[cfg(test)]
mod tests;
