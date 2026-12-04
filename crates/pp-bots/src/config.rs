//! How many cast riders to put on the road.

/// Default number of riders on the road.
pub const DEFAULT_COUNT: u8 = 8;

/// How many riders to put on the road.
///
/// `count == 0` turns the field off: no riders, and the draft factor is 1.
/// The default is eight, the first eight cast members. Counts above twelve
/// still load from older settings but only twelve names can ride. A request
/// above 24 is treated as 24 before that cap.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BotConfig {
    /// Riders on the road. `0` turns the field off.
    pub count: u8,
    /// When `true`, mix Tier-2 unlockable presets into the cast.
    pub all_riders: bool,
}

impl Default for BotConfig {
    fn default() -> Self {
        Self {
            count: DEFAULT_COUNT,
            all_riders: false,
        }
    }
}

/// Count after settings are pulled into the cast band.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Limits {
    pub count: u8,
    pub all_riders: bool,
}

impl Limits {
    pub fn from_config(config: BotConfig) -> Self {
        let raw = config.count.min(24);
        let count = if raw == 0 { 0 } else { raw.min(12) };
        Self {
            count,
            all_riders: config.all_riders,
        }
    }
}
