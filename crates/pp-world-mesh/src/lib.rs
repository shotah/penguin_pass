//! Godot-free world mesh planning: terrain chunks, road ribbons, scatter, horizons.

#![forbid(unsafe_code)]

pub mod bake;
pub mod bridges;
mod course_theme;
pub mod furniture;
pub mod gallery;
pub(crate) mod geom;
pub mod horizon;
mod kit_occupancy;
pub mod occupancy;
pub mod rivers;
pub mod road;
pub mod scatter_lint;
pub mod scenery;
pub mod terrain;
pub mod types;

pub use bake::*;
pub use occupancy::lint_road_occupancy;
pub use scatter_lint::lint_scatter_altitude;
