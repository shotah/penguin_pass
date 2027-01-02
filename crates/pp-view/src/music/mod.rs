//! Music playlist rules. No Godot types: the player node executes decisions.
//!
//! Playable files are mp3, ogg, and wav. A seeded rotation plays every ride
//! track once before any repeat, and the next cycle does not open on the
//! track that just finished. The title track is always the bundled one.
//! Volume is a 0–100 slider mapped to decibels.

mod director;
mod library;
mod zone;

#[cfg(test)]
mod tests;

pub use director::{
    DEFAULT_VOLUME_PERCENT, DUCK_DB, Decision, Director, FadeShape, MusicScene, PlayRequest,
    Rotation, SCENE_CROSSFADE_SECS, SEGMENT_CROSSFADE_SECS, SILENT_FADE_SECS, TRACK_CROSSFADE_SECS,
    VOICE_DUCK_DB, ZONE_FADE_IN_SECS, ZONE_FADE_OUT_SECS, ZONE_INCOMING_DELAY_SECS, bus_db,
    volume_db,
};
pub use library::{
    CourseMood, FolderReport, Library, MusicPalette, SkippedFile, SongMood, TrackInfo,
    display_name_from_file, inspect_names, library_from_manifest,
};
pub use zone::{
    ALTITUDE_HYSTERESIS_M, ZONE_COOLDOWN_SECS, ZONE_DWELL_SECS, ZoneMusicChange, ZoneMusicInput,
    ZoneMusicTracker,
};
