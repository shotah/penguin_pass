//! How many cast riders to put on the road.

/// Default number of riders on the road.
pub const DEFAULT_COUNT: u8 = 8;

/// Pack power at the authored cast table (`1.0`).
pub const DEFAULT_POWER_SCALE: f32 = 1.0;

/// Smallest allowed pack power scale.
pub const MIN_POWER_SCALE: f32 = 0.01;

/// Largest allowed pack power scale.
pub const MAX_POWER_SCALE: f32 = 3.0;

/// Non-finite or non-positive scales become [`DEFAULT_POWER_SCALE`]; otherwise clamped to
/// [`MIN_POWER_SCALE`]..=[`MAX_POWER_SCALE`].
pub fn sanitize_power_scale(scale: f32) -> f32 {
    if scale.is_finite() && scale > 0.0 {
        scale.clamp(MIN_POWER_SCALE, MAX_POWER_SCALE)
    } else {
        DEFAULT_POWER_SCALE
    }
}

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
    /// Multiplies every cast rider's flat watts. `1.0` is the authored cast table.
    pub power_scale: f32,
}

impl Default for BotConfig {
    fn default() -> Self {
        Self {
            count: DEFAULT_COUNT,
            all_riders: false,
            power_scale: DEFAULT_POWER_SCALE,
        }
    }
}

/// Count after settings are pulled into the cast band.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Limits {
    pub count: u8,
    pub all_riders: bool,
    pub power_scale: f32,
}

impl Limits {
    pub fn from_config(config: BotConfig) -> Self {
        let raw = config.count.min(24);
        let count = if raw == 0 { 0 } else { raw.min(12) };
        Self {
            count,
            all_riders: config.all_riders,
            power_scale: sanitize_power_scale(config.power_scale),
        }
    }
}
