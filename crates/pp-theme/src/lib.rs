//! Parse, defaults, validation, and shipped JSON load of `godot/themes/<name>.json`.
//!
//! Godot-free callers use [`Theme::from_stem`] or [`Theme::shipped_json`]; the game
//! engine still reads `res://themes/<name>.json` in `pp-godot`.
//!
//! No Godot, no session, no HUD.

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod load;
mod relief;
mod theme;

pub use relief::Relief;
pub use theme::{
    AtmosphereLook, Audio, Climate, DEFAULT_ROAD_WEAR, DEFAULT_SIGN_STYLE, DEFAULT_START_ARCH_ID,
    FogLook, GroundLayer, Horizon, Lint, MAX_ROAD_WEAR, MIN_ROAD_WEAR, MusicAltitudeBand,
    ROAD_KEEP_OUT_M, ScatterLayer, SkyLook, SunLook, Theme, ThemeLandmark, Water, is_theme_name,
    is_valid_music_spec, validate_music_altitude_bands,
};
