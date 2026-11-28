//! Discovery seam. No Steam calls here.
//!
//! [`crate::direct::DirectLobby`] hosts and joins over UDP. A later crate
//! adds Steam lobbies. The room does not call either backend.

use crate::limits::MAX_RIDERS;
use crate::wire::Rules;

/// Steam id, or whatever a later lobby crate uses for a person.
pub type PeerId = u64;

/// Who is allowed to join a ride the local player is hosting.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Visibility {
    /// Only riders this host invites.
    Invite,
    /// Friends, and riders this host invites.
    Friends,
    /// Anyone. The ride can appear in a public list.
    Open,
}

/// Where a join is aimed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum JoinTarget {
    /// A lobby id from a list or an invite.
    Lobby(u64),
    /// Join the ride a friend is in.
    Friend(u64),
    /// Direct connect. The string is an address, not parsed here.
    Address(String),
}

/// What a public-list query asks for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RideFilter {
    /// Protocol version. Search keeps rides that speak this.
    pub proto: u8,
    /// Skip rides with fewer free human slots than this.
    pub min_free_slots: u8,
}

/// Something the lobby backend noticed since the last [`Lobby::poll`].
#[derive(Debug, Clone, PartialEq)]
pub enum LobbyEvent {
    /// This player is now in a lobby.
    Joined,
    /// This player left the lobby.
    Left,
    /// The lobby owner changed. `new_owner` is a [`PeerId`].
    OwnerChanged {
        /// Peer id of the new owner.
        new_owner: u64,
    },
    /// Someone accepted an invite into this lobby.
    InviteAccepted {
        /// Lobby id they joined.
        lobby: u64,
    },
    /// A list request finished.
    Listed(Vec<LobbyListing>),
    /// The backend could not do the last request.
    Failed(String),
}

/// A person the local player can invite.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Friend {
    /// Peer id.
    pub id: u64,
    /// Display name.
    pub name: String,
}

/// Metadata the owner publishes for the ride list.
///
/// The field names match the lobby keys in `docs/multiplayer.md`: `pp`,
/// `proto`, `build`, `mode`, `state`, `course`, `km`, `ascent`, `fp`
/// (stored as `fingerprint`), and `pace`.
#[derive(Debug, Clone, PartialEq)]
pub struct RideSummary {
    /// Key `pp`. Marks a Penguin Pass lobby.
    pub pp: u8,
    /// Key `proto`. Protocol version.
    pub proto: u8,
    /// Key `build`. Shown when versions differ.
    pub build: String,
    /// Key `mode`. `ride` or `race`.
    pub mode: String,
    /// Key `state`. `gathering`, `riding`, or `finished`.
    pub state: String,
    /// Key `course`. Short label, not the route JSON.
    pub course: String,
    /// Key `km`. Length in whole kilometres.
    pub km: u16,
    /// Key `ascent`. Climbing in metres.
    pub ascent: u16,
    /// Key `fp`. Course fingerprint.
    pub fingerprint: u64,
    /// Key `pace`. Host's stated pace in watts per kilogram.
    pub pace: f32,
    /// Humans connected, for a ride-list line such as `4/16`.
    pub riders: u8,
    /// Slot cap shown after the slash.
    pub max_riders: u8,
}

/// One row from a list request. Same metadata keys as [`RideSummary`].
#[derive(Debug, Clone, PartialEq)]
pub struct LobbyListing {
    /// Lobby id to pass to [`JoinTarget::Lobby`].
    pub lobby: u64,
    /// Key `pp`.
    pub pp: u8,
    /// Key `proto`.
    pub proto: u8,
    /// Key `build`.
    pub build: String,
    /// Key `mode`.
    pub mode: String,
    /// Key `state`.
    pub state: String,
    /// Key `course`.
    pub course: String,
    /// Key `km`.
    pub km: u16,
    /// Key `ascent`.
    pub ascent: u16,
    /// Key `fp`.
    pub fingerprint: u64,
    /// Key `pace`, in watts per kilogram.
    pub pace: f32,
    /// Humans in the ride, for a `4/16` list row.
    pub riders: u8,
    /// Slot cap shown after the slash.
    pub max_riders: u8,
    /// Direct-connect address when the row came from the LAN.
    pub address: Option<String>,
}

const TXT_BUILD_MAX: usize = 32;
const TXT_MODE_MAX: usize = 16;
const TXT_STATE_MAX: usize = 16;
const TXT_COURSE_MAX: usize = 48;
const TXT_VALUE_MAX: usize = 255;

/// Trim a TXT value so the key and value fit the 255-byte record limit.
fn trim_txt_value(key: &str, value: &str, cap: usize) -> String {
    let max_val = cap.min(TXT_VALUE_MAX.saturating_sub(key.len() + 1));
    if value.len() <= max_val {
        return value.to_owned();
    }
    value[..max_val].to_owned()
}

fn parse_pair_u8(text: &str) -> Option<u8> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    let n: u16 = text.parse().ok()?;
    u8::try_from(n).ok()
}

fn parse_pair_u16(text: &str) -> Option<u16> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    text.parse().ok()
}

fn parse_pair_f32(text: &str) -> Option<f32> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    text.parse().ok().filter(|v: &f32| v.is_finite())
}

fn parse_pair_hex_u64(text: &str) -> Option<u64> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    u64::from_str_radix(text, 16).ok()
}

fn pair_lookup<'a>(pairs: &'a [(String, String)], key: &str) -> Option<&'a str> {
    pairs
        .iter()
        .find(|(k, _)| k.eq_ignore_ascii_case(key))
        .map(|(_, v)| v.as_str())
}

impl RideSummary {
    /// Lobby metadata as key/value pairs for Steam or mDNS TXT records.
    pub fn to_pairs(&self) -> Vec<(&'static str, String)> {
        vec![
            ("pp", self.pp.to_string()),
            ("proto", self.proto.to_string()),
            ("build", trim_txt_value("build", &self.build, TXT_BUILD_MAX)),
            ("mode", trim_txt_value("mode", &self.mode, TXT_MODE_MAX)),
            ("state", trim_txt_value("state", &self.state, TXT_STATE_MAX)),
            (
                "course",
                trim_txt_value("course", &self.course, TXT_COURSE_MAX),
            ),
            ("km", self.km.to_string()),
            ("ascent", self.ascent.to_string()),
            ("fp", format!("{:016x}", self.fingerprint)),
            ("pace", format!("{:.2}", self.pace)),
            ("riders", self.riders.to_string()),
            ("max", self.max_riders.to_string()),
        ]
    }
}

impl LobbyListing {
    /// Build a list row from lobby metadata pairs. `lobby` is assigned by the caller.
    pub fn from_pairs(lobby: u64, pairs: &[(String, String)]) -> Option<Self> {
        let pp = parse_pair_u8(pair_lookup(pairs, "pp")?)?;
        if pp != 1 {
            return None;
        }
        let proto = parse_pair_u8(pair_lookup(pairs, "proto")?)?;
        let build = pair_lookup(pairs, "build")
            .map(|v| trim_txt_value("build", v, TXT_BUILD_MAX))
            .unwrap_or_default();
        let mode = pair_lookup(pairs, "mode")
            .map(|v| trim_txt_value("mode", v, TXT_MODE_MAX))
            .unwrap_or_else(|| "ride".to_owned());
        let state = pair_lookup(pairs, "state")
            .map(|v| trim_txt_value("state", v, TXT_STATE_MAX))
            .unwrap_or_else(|| "gathering".to_owned());
        let course = pair_lookup(pairs, "course")
            .map(|v| trim_txt_value("course", v, TXT_COURSE_MAX))
            .unwrap_or_default();
        let km = pair_lookup(pairs, "km")
            .and_then(parse_pair_u16)
            .unwrap_or(0);
        let ascent = pair_lookup(pairs, "ascent")
            .and_then(parse_pair_u16)
            .unwrap_or(0);
        let fingerprint = pair_lookup(pairs, "fp")
            .and_then(parse_pair_hex_u64)
            .unwrap_or(0);
        let pace = pair_lookup(pairs, "pace")
            .and_then(parse_pair_f32)
            .unwrap_or(0.0);
        let riders = pair_lookup(pairs, "riders")
            .and_then(parse_pair_u8)
            .unwrap_or(0);
        let max_riders = pair_lookup(pairs, "max")
            .and_then(parse_pair_u8)
            .unwrap_or(MAX_RIDERS);
        Some(Self {
            lobby,
            pp,
            proto,
            build,
            mode,
            state,
            course,
            km,
            ascent,
            fingerprint,
            pace,
            riders,
            max_riders,
            address: None,
        })
    }
}

/// What a lobby backend can do on this build.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LobbyCaps {
    /// Steam lobbies and relay.
    pub steam: bool,
    /// Host or join by IP address over UDP.
    pub direct: bool,
}

/// Find, host, and invite. Implemented by [`crate::direct::DirectLobby`] or Steam.
///
/// `poll` does not block. Nothing in this trait opens a socket or calls Steam.
pub trait Lobby: Send {
    /// Events since the previous poll.
    fn poll(&mut self) -> Vec<LobbyEvent>;
    /// Create a lobby and publish `rules` at `visibility`.
    fn host(&mut self, rules: &Rules, visibility: Visibility);
    /// Join a lobby, a friend, or an address.
    fn join(&mut self, target: JoinTarget);
    /// Leave the current lobby.
    fn leave(&mut self);
    /// Ask for a public list. The rows arrive later as [`LobbyEvent::Listed`].
    fn list(&mut self, filter: &RideFilter);
    /// Invite one friend.
    fn invite(&mut self, friend: PeerId);
    /// Friends the local player could invite.
    fn friends(&self) -> Vec<Friend>;
    /// Replace the metadata other players can see.
    fn publish(&mut self, summary: &RideSummary);
    /// Host transport after [`LobbyEvent::Joined`] from [`Self::host`]. `None` after the first take.
    fn take_host_io(&mut self) -> Option<Box<dyn crate::io::HostIo>>;
    /// Client transport after [`LobbyEvent::Joined`] from [`Self::join`]. `None` after the first take.
    fn take_client_io(&mut self) -> Option<Box<dyn crate::io::ClientIo>>;
    /// Which backends exist on this build.
    fn caps(&self) -> LobbyCaps;
}

#[cfg(test)]
mod pair_tests {
    use super::{LobbyListing, RideSummary};

    fn sample_summary() -> RideSummary {
        RideSummary {
            pp: 1,
            proto: 1,
            build: "0.2.0".to_owned(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: "Desert 10 km".to_owned(),
            km: 10,
            ascent: 110,
            fingerprint: 0xccb3_998f_bd11_8f27,
            pace: 2.5,
            riders: 4,
            max_riders: 16,
        }
    }

    fn to_string_pairs(summary: &RideSummary) -> Vec<(String, String)> {
        summary
            .to_pairs()
            .into_iter()
            .map(|(k, v)| (k.to_owned(), v))
            .collect()
    }

    #[test]
    fn ride_summary_pairs_round_trip() {
        let summary = sample_summary();
        let pairs = to_string_pairs(&summary);
        let row = LobbyListing::from_pairs(42, &pairs).expect("parses");
        assert_eq!(row.pp, summary.pp);
        assert_eq!(row.proto, summary.proto);
        assert_eq!(row.build, summary.build);
        assert_eq!(row.course, summary.course);
        assert_eq!(row.fingerprint, summary.fingerprint);
        assert_eq!(row.riders, summary.riders);
        assert_eq!(row.max_riders, summary.max_riders);
        assert_eq!(row.lobby, 42);
    }

    #[test]
    fn from_pairs_rejects_bad_pp_or_proto() {
        let pairs = vec![
            ("pp".to_owned(), "0".to_owned()),
            ("proto".to_owned(), "1".to_owned()),
        ];
        assert!(LobbyListing::from_pairs(1, &pairs).is_none());
        let pairs = vec![
            ("pp".to_owned(), "1".to_owned()),
            ("proto".to_owned(), "x".to_owned()),
        ];
        assert!(LobbyListing::from_pairs(1, &pairs).is_none());
        assert!(LobbyListing::from_pairs(1, &[]).is_none());
    }

    #[test]
    fn from_pairs_hostile_and_defaults() {
        let huge = "x".repeat(10_000);
        let pairs = vec![
            ("pp".to_owned(), "1".to_owned()),
            ("proto".to_owned(), "1".to_owned()),
            ("course".to_owned(), huge),
            ("km".to_owned(), "not-a-number".to_owned()),
            ("pace".to_owned(), "nan".to_owned()),
        ];
        let row = LobbyListing::from_pairs(7, &pairs).expect("parses");
        assert!(row.course.len() <= 48);
        assert_eq!(row.km, 0);
        assert_eq!(row.pace, 0.0);
        assert_eq!(row.mode, "ride");
        assert_eq!(row.max_riders, 16);
    }
}
