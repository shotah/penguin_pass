//! Godot-free world mesh planning: terrain chunks, road ribbons, scatter, horizons.

#![forbid(unsafe_code)]

pub mod bake;
pub mod batching;
pub mod bridges;
pub mod chunk_baker;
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
pub mod sightline;
mod street_paving;
pub mod terrain;
pub mod trough;
pub mod types;

pub use bake::*;
pub use batching::{
    BATCH_MIN, CELL_M, CellItem, MemberGroup, RouteGroup, RouteItem, STRETCH_M, group_by_cell,
    group_by_route,
};
pub use chunk_baker::{BakedChunk, ChunkBaker};
pub use occupancy::lint_road_occupancy;
pub use scatter_lint::lint_scatter_altitude;
pub use street_paving::build_street_paving_mesh;
