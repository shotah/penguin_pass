//! Chunk streaming for the Penguin Pass world.
//!
//! This crate owns [`ChunkPlanner`] (which square chunks load around the rider)
//! and [`chunk_seed`] (stable per-chunk seed derivation). It has no Godot types
//! and does not build meshes. Time of day and weather live in [`pp_atmosphere`].
//!
//! [`Field`], relief, and ground mesh planning live in [`pp_ground`]. Landmark,
//! crowd, animal, and kit placement live in [`pp_place`]. Those APIs are
//! re-exported here at the historical `pp_world::*` paths so existing callers
//! keep compiling; prefer the owning crate for new code.
//!
//! Distances are meters. The ground plane is X east and Z north, matching
//! [`pp_course::Course`]. See `docs/world-chunks.md`.
//!
//! ```
//! use pp_course::Course;
//! use pp_world::{chunk_seed, ChunkPlanner};
//!
//! let course = Course::penguin_pass();
//! let mut planner = ChunkPlanner::default();
//! let world_seed = 7_u64;
//! for coord in planner.prime(&course, 0.0) {
//!     let _terrain = chunk_seed(world_seed, coord, 0);
//! }
//! let delta = planner.update(&course, 1.0);
//! assert!(delta.load.is_empty());
//! assert_eq!(planner.pending_count(), 0);
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod animals;
mod climb_cues;
mod crowds;
mod error;
mod grid;
mod kits;
mod landmarks;
mod path_keep;
mod planner;
mod route;
mod seed;

pub use animals::{
    AnimalActivity, AnimalPose, AnimalSpecies, HeightPatch, Herd, ObstacleDisc, PastureBounds,
};
pub use climb_cues::{ClimbCue, ClimbCueKind, plan_climb_cues, sustained_climb_spans};
pub use crowds::{CheerStyle, Crowd, CrowdClimate, FanPlacement, FanPose, FanVariant};
pub use error::WorldError;
pub use grid::{ChunkBounds, ChunkCoord, ChunkGrid};
pub use kits::{
    DryPalmItem, KitLibrary, KitOp, KitProp, KitTile, LandmarkKit, PreparedProp, PropVariantItem,
};
pub use landmarks::{
    GroundQuery, LandmarkRequest, PlacedLandmark, ScatterSite, SiteKind, horizon_anchor,
    horizon_bearing, horizon_in_view, keeps_scatter, place_landmarks,
};
pub use path_keep::span_overlaps_path_keep_window;
pub use planner::{ChunkDelta, ChunkPlanner, PlannerConfig};
pub use pp_ground::{
    BRANCH_SIDE_BLEND_M, BRANCH_TIP_FADE_HALF_M, BranchRoadPolyline, BranchRoadProjection,
    BranchRoadSample, Field, GalleryMound, GroundNotch, GroundPlan, GroundVertex, PlannedChunk,
    PlannedFar, SKIRT_M, Skirt, branch_road_polyline, branch_road_polyline_with_ground, plan,
};
pub use pp_place::landmark_layout;
pub use route::{Route, StraightRoute};
pub use seed::chunk_seed;
