//! Owns roadbed queries, relief height formula, terrain field, branch roads, and ground mesh planning.
//!
//! No Godot, no session, no HUD.

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod branch;
mod cliff;
mod corridor;
mod designed_face;
mod field_branch;
mod gallery;
mod ground;
mod heightfield;
mod hydro;
mod protect;
mod relief;
mod roadbed;
mod slope;
mod trough;
mod trough_road;
mod village;
mod zones;

#[cfg(test)]
mod field_test_support;

pub use branch::{
    BRANCH_SIDE_BLEND_M, BRANCH_TIP_FADE_HALF_M, BranchRoadPolyline, BranchRoadProjection,
    BranchRoadSample, branch_road_polyline, branch_road_polyline_with_ground,
};
pub use cliff::{CLIFF_ALONG_TAPER_M, CLIFF_SLOPE_LIMIT};
pub use ground::{
    Border, GroundPlan, GroundVertex, PlannedChunk, PlannedFar, SKIRT_M, Skirt, plan,
};
pub use heightfield::{Cliff, Field, GalleryMound, GroundNotch, Slope, TunnelPortal};
pub use relief::{
    BANK_TAN, BASE_MAP_DATUM_M, FLAT_M, ROAD_BED_CLEARANCE_M, Relief, base_map_height,
    base_map_height_directed, compose, compose_directed, directed_sidehill_m, land_height,
    smoothstep, snapped_edge_height, trail_contact_lift_m, trail_ground_sink_m,
};
pub use roadbed::{RoadIndex, conform_height, leg_cap};
pub use slope::{SLOPE_ALONG_TAPER_M, SLOPE_LIMIT};
pub use trough::{ChannelFrame, ChannelPose, TroughLand, trough_hash, trough_noise};
pub use trough_road::TroughGround;
