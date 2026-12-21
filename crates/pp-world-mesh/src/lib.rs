//! Godot-free world mesh planning: terrain chunks, road ribbons, scatter, horizons.

#![forbid(unsafe_code)]

pub mod bake;
pub mod bridges;
pub mod furniture;
pub mod gallery;
pub(crate) mod geom;
pub mod horizon;
pub mod rivers;
pub mod road;
pub mod scenery;
pub mod terrain;
pub mod types;

pub use bake::*;
