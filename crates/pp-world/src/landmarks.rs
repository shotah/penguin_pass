//! Where a landmark can be seen for the first time.
//!
//! Implementation lives in [`pp_place::landmarks`]. This module re-exports it
//! so existing `pp_world::landmarks::*` and `mod landmarks` file locks keep compiling.

pub use pp_place::landmarks::*;
