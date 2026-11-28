//! Steam lobbies and `renet_steam` transport. The only crate that links
//! `libsteam_api`. Implements [`pp_net::Lobby`] for Steam builds.
#![forbid(unsafe_code)]
#![warn(missing_docs)]

mod error;
mod lobby;
mod transport;

pub use error::SteamError;
pub use lobby::SteamLobby;
pub use transport::{SteamClientIo, SteamHostIo};
