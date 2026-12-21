//! Parse, defaults, and validation of `godot/themes/<name>.json`.
//!
//! No Godot, no session, no HUD.

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod relief;
mod theme;

pub use relief::Relief;
pub use theme::{
    AtmosphereLook, Audio, Climate, FogLook, GroundLayer, Horizon, Lint, ROAD_KEEP_OUT_M,
    ScatterLayer, SkyLook, SunLook, Theme, ThemeLandmark, Water, is_theme_name,
};
