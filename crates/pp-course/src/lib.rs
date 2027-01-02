//! Course geometry and longitudinal bike physics for Penguin Pass.
//!
//! [`Course`] is a closed road centerline in meters, right-handed, Y up.
//! [`Ride`] integrates trainer power along that centerline. This crate does
//! not depend on Godot or Bluetooth.
//!
//! ```
//! use pp_core::{RiderProfile, TrainerSample};
//! use pp_course::{Course, Ride};
//!
//! let mut ride = Ride::new(Course::penguin_pass(), RiderProfile::default());
//! let sample = TrainerSample {
//!     power_w: Some(200),
//!     cadence_rpm: Some(85.0),
//!     heart_rate_bpm: Some(140),
//!     ..TrainerSample::default()
//! };
//! let frame = ride.step(1.0 / 60.0, &sample);
//! let _position = ride.path().position_at(frame.lap_distance_m);
//! assert!(frame.speed_mps >= 0.0);
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod bridge_span;
mod builtin;
mod centerline;
mod course;
mod lint;
mod lint_span;
mod parse;
mod path;
mod physics;
mod report;
mod ride;
mod route_bake;
#[cfg(any(test, feature = "test-fixture"))]
#[doc(hidden)]
pub mod test_fixture;
mod trough;

pub use bridge_span::{
    BRIDGE_SCALE_MAX, BRIDGE_SCALE_MIN, COVERED_WOOD_NATIVE_SPAN_M, IRON_TRUSS_NATIVE_SPAN_M,
    STONE_ARCH_HALF_SPAN_M, STONE_ARCH_OVERLAP_M, STONE_ARCH_SPAN_M, StoneArchPiece, StoneArchTile,
    VIADUCT_NATIVE_SPAN_M, crossing_length_scale, crossing_mesh_matches_length,
    is_viaduct_crossing, scaled_mesh_length_m, tile_short_stone_arch, tiles_are_valid,
};
pub use centerline::{
    CENTERLINE_SAMPLE_STEP_M, CENTERLINE_SIMPLIFY_M, CENTERLINE_SMOOTH_STEP_M, Centerline,
    GRADE_WINDOW_M, simplify_centerline,
};
pub use course::{
    BranchRoad, CatalogMeta, Course, CourseCliff, CourseError, CourseGallery, CourseKind,
    CourseMeta, CourseRiver, CourseZone, Crossing, CrossingStyle, CrowdDensity, CutSide,
    GalleryKind, LandmarkSide, NamedSegment, NamedSegmentKind, PinnedLandmark, ProfilePoint,
    RiverPoint, RiverSample, RoadFurniture, RoadSign, SignStyle, SurfaceSpan, ZoneEnclosure,
    badge_id_for, catalog_builtin_for, catalog_order_for, is_route_id, layout_seed_for,
    records_key_for, resolve_sign_copy,
};
pub use lint::{CourseLintReport, CourseMetrics, LintFinding, Severity, lint_course};
pub use path::PathSample;
pub use physics::{
    AIR_DENSITY_KG_PER_M3, BRAKE_DECEL_MPS2, GRAVITY_MPS2, LOW_SPEED_FLOOR_MPS, acceleration_mps2,
    surface_crr_multiplier,
};
pub use report::{
    ReviewSheetFiles, TourStop, course_slug, plan_tour_stops, render_map_svg, render_profile_svg,
    write_review_sheet,
};
pub use ride::{MAX_DT_S, MAX_SPEED_MPS, MAX_STEP_S, Ride};
pub use route_bake::{
    bake_centerline_into_route, bake_centerline_into_route_with, route_json_text,
};
pub use trough::{
    Trough, TroughArea, TroughChannel, TroughPeak, TroughProp, TroughStation, TroughTerrace,
    TroughWall,
};
