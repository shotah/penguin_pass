//! Godot-free view logic for Penguin Pass.
//!
//! Number formatting, the settings menu, the ride-together screens, the HUD
//! strings, theme checks, scatter placement, and the mountain relief live
//! here so they can be tested without the engine. `pp-godot` draws the
//! results and owns every `Gd` handle.

pub mod arcade;
pub mod camera;
pub mod console;
pub mod controllers;
pub mod elevation;
pub mod extras;
pub mod format;
pub mod hold;
pub mod hud;
pub mod lane;
pub mod launch;
pub mod menu;
pub mod music;
pub mod power;
pub mod profile;
pub mod prompts;
pub mod relief;
pub mod rides;
pub mod roadbed;
pub mod scatter;
pub mod shell;
pub mod sound;
pub mod theme;
pub mod together;
