//! Godot-free world mesh planning: terrain chunks, road ribbons, scatter, horizons.

#![forbid(unsafe_code)]

pub mod bake;
pub mod road;
pub mod scenery;
pub mod terrain;

pub use bake::*;
