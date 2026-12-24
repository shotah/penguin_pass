//! Ride-together menus and the HUD strings for other riders.
//!
//! The title screen opens ride together through [`crate::shell::ShellEffect::OpenTogether`].
//! [`Together`] decides the
//! rows and what a press should do. Godot draws [`TogetherView`] and performs
//! [`TogetherEffect`]. There are no `Gd` handles and no network types. The
//! caller passes plain lists and a [`LobbyModel`].
//!
//! Accept on Host, Ride now, a friend, a listed ride, or an address stays on
//! the current screen. The lobby appears when the caller uses
//! [`Together::set_lobby`]. Until then the hub keeps its rows.
//!
//! Back on the lobby emits [`TogetherEffect::Leave`] for the host and for a
//! client, and the lobby stays up until the caller closes it. There is no row
//! that ends the ride for everyone.
//!
//! The course row is display only. Fish, powerups, and trainers-only show the
//! bools on the model. A race that wants them off says so in `set_lobby`.
//!
//! Bots run from 0 to [`MAX_BOTS`]. Riders and bots share 24 draw slots.
//! Humans keep the rest, so this screen stops at 8 instead of counting free
//! slots.
//!
//! The address line starts at `127.0.0.1`. Left and right move the cursor,
//! including one step past the last character. Up and down cycle
//! `0-9`, `.`, and `:`. Up on that extra step inserts `0`. Down there deletes
//! the last character and then sits on the new last character, so a held key
//! does not clear the line.

/// Most bots the lobby row will set.
///
/// Riders and bots share 24 draw slots. Humans keep the rest, so the row
/// stops at 8 instead of counting the free slots.
pub const MAX_BOTS: u8 = 8;
/// Fewest laps a race row will set.
pub const MIN_LAPS: u8 = 1;
/// Most laps a race row will set.
pub const MAX_LAPS: u8 = 20;

pub(crate) const STEAM_DOWN_DETAIL: &str =
    "Steam is not running. You can still host on this network or join an address.";
pub(crate) const ADDRESS_ERROR: &str = "Enter an address like 192.168.1.20 or 192.168.1.20:7979.";
pub(crate) const DEFAULT_ADDRESS: &str = "127.0.0.1";
/// Default UDP port for host-on-this-network (`docs/multiplayer.md`).
pub const DEFAULT_NET_PORT: u16 = 7979;
/// `255.255.255.255:65535`.
pub(crate) const MAX_ADDRESS_CHARS: usize = 21;
pub(crate) const SYMBOLS: [char; 12] = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '.', ':'];

mod address;
mod machine;
mod ride_chrome;
mod rows;
mod status;
mod types;

pub use address::address_row_label;
pub(crate) use address::valid_address;
pub use machine::Together;
pub use ride_chrome::{
    GROUP_RIDE_HUD_LAYOUT, GroupNeighbour, GroupRideHud, GroupRideHudLayout, NEARBY_CAP,
    NEARBY_WINDOW_M, PeerSample, countdown_seconds, format_gap_m, format_signed_gap_m,
    group_ride_hud, human_draw_alpha, human_name_tag, nearby, neighbour_line, ordered_result_lines,
    pause_roster_rows, peer_nearby_inputs, race_entries, race_finished_toast, result_line,
    riders_chip, roster_gap_lines, start_line_text, toast,
};
pub use status::{
    NetRole, NetStateLabel, NetTraceSnapshot, TogetherFeed, feed_from_status, net_status_line,
    net_trace_snapshot, peers_drawn, rules_from_lobby,
};
pub use types::{
    HumanNameTag, ListedRide, LobbyModel, LobbyRider, NearbyInput, NearbyLine, NetCaps, NetNotice,
    Page, RaceResultEntry, RosterGapLine, Row, TogetherEffect, TogetherView,
};
