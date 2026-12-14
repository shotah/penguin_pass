//! Seeded route generator for Penguin Pass.
//!
//! [`generate`] turns a [`RouteSpec`] (seed, distance, terrain, name) into a
//! closed course in the `pp-course` JSON format. [`EndlessRoute`] is the
//! endless centerline; it implements [`pp_course::PathSample`] for ride
//! integration. Session and Godot wiring for an endless picker is still ahead.
//!
//! The mapping from spec to JSON is a compatibility promise: the same spec
//! always produces the same bytes. Random draws come from ChaCha12
//! (`rand` 0.10.4 `rngs::ChaCha12Rng`); locked bytes moved with this bump.
//! See
//! `docs/route-generator.md`.
//!
//! ```
//! use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
//!
//! let spec = RouteSpec::new("Sample", 1, 5_000.0, Terrain::Preset(TerrainPreset::Rolling));
//! let route = generate(&spec).expect("sample route");
//! assert!((route.course().length_m() - 5_000.0).abs() < 1.0);
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

pub mod blueprint;
pub mod easement;
mod endless;
mod error;
mod generate;
mod geom;
mod grade;
mod organic;
mod plan;
mod rng;
mod spec;
mod survey;
mod svg;
mod weave;

pub use blueprint::{Blueprint, BlueprintStep, ClimbPersonality, CompiledBlueprint, GradePlan};
pub use easement::{
    CompoundArc, EasementConfig, apply_easements, apply_easements_with_config, solve_compound_arc,
};
pub use endless::EndlessRoute;
pub use error::RouteGenError;
pub use generate::{GeneratedRoute, generate};
pub use geom::{Role, Seg};
pub use organic::generate_organic;
pub use rng::fingerprint;
pub use spec::{
    CENTERLINE_CLEARANCE_M, CLEARANCE_WINDOW_M, MAX_ATTEMPTS, MAX_DISTANCE_M, MAX_ELEVATION_M,
    MAX_FOOTPRINT_FRACTION, MIN_DISTANCE_M, MIN_FOOTPRINT_FRACTION, RouteSpec, SpecError, Terrain,
    TerrainParams, TerrainPreset, ascent_tolerance_m, trail_grade_params,
};
pub use survey::RouteSurvey;
pub use svg::{render_contact_sheet, render_svg};

#[cfg(test)]
mod tests;

/// Measure a parsed course for reports and tests.
///
/// `step_m` is the sample spacing in meters along the 3D centerline.
#[must_use]
pub fn survey(course: &pp_course::Course, step_m: f64) -> RouteSurvey {
    survey::survey(course, step_m)
}
