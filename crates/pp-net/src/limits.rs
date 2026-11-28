//! Caps copied from the ride so this crate does not depend on `pp-course`
//! or `pp-session`. `pp-session` will depend on `pp-net`; a cycle is forbidden.

/// Descent speed cap from `pp_course::ride::MAX_SPEED_MPS` (`80.0 / 3.6`).
pub const MAX_SPEED_MPS: f32 = 80.0 / 3.6;

/// Fastest `speed_cm_s` the host accepts: `ceil(MAX_SPEED_MPS * 100)`.
pub const MAX_SPEED_CM_S: u16 = 2223;

/// Simulated-power cap, in watts. Values above this are clamped, not dropped.
pub const MAX_POWER_W: u16 = 2500;

/// Display name length on the wire.
pub const MAX_NAME_CHARS: usize = 24;

/// Preset and kit id length on the wire.
pub const MAX_ID_CHARS: usize = 32;

/// Route JSON carried in welcome and course messages.
pub const MAX_ROUTE_JSON_BYTES: usize = 512 * 1024;

/// Longest single `tick` the room applies, in seconds.
///
/// A stall longer than a quarter second would project remote riders too far
/// in one step. Extra time is dropped, not banked. Non-finite or negative
/// deltas count as zero and do not move the ride clock.
pub const MAX_TICK_S: f64 = 0.25;

/// Humans in one room, including the host. Rider ids are `1..=MAX_RIDERS`.
pub const MAX_RIDERS: u8 = 16;

/// Humans and bots together. Bots give up places to humans.
pub const MAX_OCCUPANTS: u8 = 24;

/// How long a remote sample keeps projecting before the name is stale.
pub(crate) const STALE_AFTER_MS: u32 = 1_000;

/// How long a remote sample may go without a newer `seq` before removal.
pub(crate) const LOST_AFTER_MS: u32 = 10_000;

/// Blend window for position, lane, and cadence, in seconds.
pub(crate) const BLEND_S: f32 = 0.25;

/// Host clock offset from the countdown to the start, in milliseconds.
pub(crate) const COUNTDOWN_MS: u32 = 10_000;

/// Client `State` and host `Snapshot` period, in milliseconds.
pub(crate) const SAMPLE_PERIOD_MS: u32 = 100;

/// Client `Ping` period, in milliseconds.
pub(crate) const PING_PERIOD_MS: u32 = 2_000;

/// Pongs remembered for the shortest-round-trip clock offset.
pub(crate) const PING_WINDOW: usize = 8;

#[cfg(test)]
mod tests {
    #[test]
    fn speed_cap_matches_the_course_formula() {
        let ceil = (super::MAX_SPEED_MPS * 100.0).ceil();
        assert_eq!(ceil as u16, super::MAX_SPEED_CM_S);
    }
}
