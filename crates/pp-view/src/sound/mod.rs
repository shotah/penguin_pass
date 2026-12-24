//! Ride audio levels. No Godot types: the player node applies the mix.
//!
//! Each layer has a target loudness and pitch from the ride, then a short
//! slew so nothing clicks when a threshold is crossed. The freewheel is the
//! coasting rule: rolling faster than a walk, with the legs quiet, and it
//! fades in and out over a fifth of a second.

mod demo;
mod director;
mod mix;

#[cfg(test)]
mod tests;

pub use demo::{DEMO_SECS, Demo, demo_input};
pub use director::{Director, SoundEvent, cue_for};
pub use mix::{
    Ambience, AmbienceBed, BedProfile, COAST_CADENCE_OFF, COAST_CADENCE_ON, COAST_POWER_OFF,
    COAST_POWER_ON, COAST_SPEED_OFF, COAST_SPEED_ON, Clip, Cue, FADE_SECS, Layer, LayerOut, Mix,
    RideInput, WIND_RUSH_MPS, ambience_for_theme, ambience_from_audio, apply_theme_audio,
    bed_for_theme, bed_profile_from_ambience_id, crowd_proximity, exposure,
    nearest_stream_distance_m, stream_water_proximity, water_proximity,
};
