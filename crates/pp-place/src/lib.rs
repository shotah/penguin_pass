//! Landmark, crowd, animal, and climb-cue placement.
//!
//! Godot-free and session-free. The world crate re-exports these modules at
//! the old paths for existing callers.

#![warn(missing_docs)]
#![forbid(unsafe_code)]

pub mod animal_rig;
pub mod animals;
pub mod climb_cues;
pub mod crowds;
mod kit_wall_skip;
pub mod kits;
pub mod landmark_layout;
pub mod landmarks;
pub mod paving;
mod pen_fit;
pub mod street;
mod street_town;

#[cfg(test)]
mod landmarks_tests;
