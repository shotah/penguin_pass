//! Host and client rooms over renet. Neither tick sleeps or reads the wall clock.

use crate::wire::{
    BotDesc, CoursePayload, RefuseReason, Results, RideState, RiderInfo, Rules, SnapshotEntry,
};

/// Who the host is on this machine: the name and the rider the others see.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LocalIdentity {
    /// Display name.
    pub name: String,
    /// Rider preset id.
    pub preset: String,
    /// Kit id.
    pub kit: String,
    /// Power comes from a trainer rather than the keyboard.
    pub real_trainer: bool,
}

/// What a room did since the last [`HostRoom::events`] or [`ClientRoom::events`] call.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RoomEvent {
    /// This client received [`Welcome`].
    Welcomed,
    /// The host refused the hello.
    Refused(RefuseReason),
    /// A human joined the roster.
    PeerJoined {
        /// Room id.
        rider_id: u8,
        /// Display name.
        name: String,
    },
    /// A human left the roster on purpose, or was removed.
    PeerLeft {
        /// Room id.
        rider_id: u8,
        /// Display name.
        name: String,
    },
    /// No sample for ten seconds. The remote view no longer includes them.
    Lost {
        /// Display name.
        name: String,
    },
    /// The host named a start time.
    Countdown {
        /// Host clock when the ride releases, in milliseconds.
        start_at_ms: u32,
    },
    /// The results table changed.
    Results(Results),
    /// The host picked a new course while gathering.
    Course(CoursePayload),
    /// The host's transport is gone.
    HostGone,
    /// This client is continuing without the room.
    RidingSolo,
    /// Rules changed while the ride was still gathering.
    Rules(Rules),
    /// The new host kept the bot list and the session should fade the old bots.
    BotsReset,
}

/// Everything a new host needs so the clock and the roster do not restart.
#[derive(Debug, Clone, PartialEq)]
pub struct Handover {
    /// Rules at the moment of the hand-over.
    pub rules: Rules,
    /// Course, including the route JSON.
    pub course: CoursePayload,
    /// Humans, including riders who have not reconnected yet.
    pub roster: Vec<RiderInfo>,
    /// Finishes and dropouts so far.
    pub results: Results,
    /// Gathering, riding, or finished.
    pub ride_state: RideState,
    /// Host clock to continue from, in milliseconds.
    pub host_clock_ms: u32,
    /// Last accepted motion for humans. Bot motion is not included.
    pub states: Vec<SnapshotEntry>,
    /// Bot descriptions. The new host does not invent their motion.
    pub bots: Vec<BotDesc>,
    /// Start time, if a countdown is in progress or the ride has started.
    pub start_at_ms: Option<u32>,
}

mod client;
mod host;
mod shared;

pub use client::ClientRoom;
pub use host::HostRoom;
