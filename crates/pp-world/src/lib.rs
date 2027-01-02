//! Chunk streaming for the Penguin Pass world.
//!
//! This crate owns [`ChunkPlanner`] (which square chunks load around the rider)
//! and [`chunk_seed`] (stable per-chunk seed derivation). It has no Godot types
//! and does not build meshes. Time of day and weather live in [`pp_atmosphere`].
//!
//! [`Field`], relief, and ground mesh planning live in [`pp_ground`]. Landmark,
//! crowd, animal, and kit placement live in [`pp_place`]; crowd fans are skinned
//! glTF people driven by animation clips. Those APIs are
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
mod haze;
mod kits;
mod landmarks;
mod path_keep;
mod planner;
mod route;
mod seed;
mod shadows;
mod sightline;
mod stream_meter;
mod stream_select;

pub use animals::{
    AnimalActivity, AnimalPose, AnimalSpecies, HeightPatch, Herd, ObstacleDisc, PastureBounds,
};
pub use climb_cues::{ClimbCue, ClimbCueKind, plan_climb_cues, sustained_climb_spans};
pub use crowds::{
    Crowd, CrowdClimate, FAN_RIVER_MARGIN_M, FAN_WATER_TABLE_DRY_MARGIN_M, FanClip, FanPlacement,
    FanPose, FanVariant, fan_spot_is_dry, roadside_fan_spot,
};
pub use error::WorldError;
pub use grid::{ChunkBounds, ChunkCoord, ChunkGrid};
pub use haze::{HAZE_EASE_MPS, HAZE_WRITE_M, HazeEase, closed_haze, distant_range};
pub use kits::{
    DryPalmItem, KitLibrary, KitOp, KitProp, KitTile, KitWallAssetMeta, KitWallOpenings,
    LandmarkKit, PreparedProp, PropVariantItem, ShippedDoorMeta, is_door_building,
    is_kit_door_landmark,
};
pub use landmarks::{
    GroundQuery, LandmarkRequest, PlacedLandmark, ScatterSite, SiteKind, horizon_anchor,
    horizon_bearing, horizon_in_view, keeps_scatter, place_landmarks,
};
pub use path_keep::span_overlaps_path_keep_window;
pub use planner::{ChunkDelta, ChunkPlanner, PlannerConfig, endless_haze, world_haze};
pub use pp_ground::{
    BRANCH_SIDE_BLEND_M, BRANCH_TIP_FADE_HALF_M, BranchRoadPolyline, BranchRoadProjection,
    BranchRoadSample, Field, GalleryMound, GroundNotch, GroundPlan, GroundVertex, PlannedChunk,
    PlannedFar, SKIRT_M, Skirt, TunnelPortal, branch_road_polyline,
    branch_road_polyline_with_ground, plan,
};
pub use pp_place::animal_rig::{ANIMAL_BONES, BoneTurn, LegPose};
pub use pp_place::landmark_layout;
pub use pp_place::paving::{
    PavingSlab, PavingSurfaces, StreetPavingBounds, StreetPavingGrid, StreetPavingResolvedBand,
    StreetPavingVertex,
};
pub use pp_place::street;
pub use route::{Route, StraightRoute};
pub use seed::chunk_seed;
pub use shadows::{
    SHADOW_LARGE_HEIGHT_M, SHADOW_RADIUS_M, SHADOW_REFRESH_M, SHADOW_SELECT_M, ShadowBounds,
    ShadowClass, ShadowKind, ShadowRefresh, prop_shadow_kind, rider_casts_shadow, shadow_class,
};
pub use sightline::{
    SIGHTLINE_AHEAD_M, SIGHTLINE_BEHIND_M, SIGHTLINE_EYE_M, SIGHTLINE_GRID_M, SIGHTLINE_LIMIT_M,
    SIGHTLINE_ROAD_CELL_M, SIGHTLINE_ROAD_TARGET_M, SIGHTLINE_VIEW_STEP_M, SightlineBits,
    SightlineGrid, SightlineTable, SightlineTarget, SightlineView, SightlineViewpoint,
    fill_road_gaps,
};
pub use stream_meter::{StreamCounts, StreamMeter, StreamWindowReport};
pub use stream_select::{
    STREAM_NEAR_FIRST_M, STREAM_REACH_CROWD_M, STREAM_REACH_FULL_M, STREAM_REACH_ROAD_M,
    STREAM_RECOMPUTE_M, STREAM_UNLOAD_DELAY_S, StreamItem, StreamRule, StreamSelector,
    StreamTarget, landmark_route_span, reach_for_size, startup_wanted,
};
