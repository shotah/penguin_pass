//! Godot-free view logic for Penguin Pass.
//!
//! Number formatting, the settings menu, the ride-together screens, the HUD
//! strings, camera numbers, and sound mix live here so they can be tested
//! without the engine. Theme JSON parsing lives in [`pp_theme`]; ground relief,
//! roadbed queries, and scatter placement live in [`pp_ground`] and
//! [`pp_scatter`]. `pp-godot` draws the results and owns every `Gd` handle.

pub mod arcade;
pub mod camera;
pub mod celebrate;
pub mod console;
pub mod controllers;
pub mod cursor;
pub mod elevation;
pub mod extras;
pub mod format;
pub mod hold;
pub mod hud;
pub mod lane;
pub mod launch;
pub mod menu;
pub mod minimap;
pub mod music;
pub mod power;
pub mod profile;
pub mod prompts;
pub mod qr;
pub mod rides;
pub mod shell;
pub mod sound;
pub mod stepper_pointer;
pub mod together;
pub mod voice;
