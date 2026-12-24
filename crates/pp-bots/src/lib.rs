//! Computer-controlled riders for Penguin Pass.
//!
//! [`Peloton`] rides the pinned cast with the same bike model as the
//! player. Each rider holds their own watts per kilogram, with hill bias
//! and a personal surge wave. The crate does not link Godot, Bluetooth,
//! or the network. See `docs/bots.md` for the calls the session makes and
//! the numbers behind the draft.
//!
//! ```
//! use pp_bots::{BotConfig, Peloton, PlayerInput};
//! use pp_course::Course;
//!
//! let course = Course::penguin_pass();
//! let mut peloton = Peloton::new(&course, 1, BotConfig::default());
//! assert!(peloton.riders().len() > 1);
//! let player = PlayerInput {
//!     total_distance_m: 0.0,
//!     speed_mps: 0.0,
//!     power_w: 180.0,
//!     slot: 2.0,
//!     mass_kg: 75.0,
//! };
//! let _events = peloton.tick(1.0 / 60.0, &player);
//! let factor = peloton.draft_factor(&player);
//! assert!((0.7..=1.0).contains(&factor));
//! ```

#![warn(missing_docs)]
#![forbid(unsafe_code)]

mod cast;
mod config;
mod draft;
mod lane;
mod peloton;
mod rider;
mod types;

pub use config::{
    BotConfig, DEFAULT_POWER_SCALE, MAX_POWER_SCALE, MIN_POWER_SCALE, sanitize_power_scale,
};
pub use draft::{DRAFT_CDA, DRAFT_FAR_M, DRAFT_NEAR_M, DRAFT_SLOT_FADE, draft};
pub use lane::{BIKE_LENGTH_M, MIN_SAME_SLOT_M, SLOT_COUNT};
pub use peloton::Peloton;
pub use types::{BotEvent, BotState, PlayerInput};

#[cfg(test)]
mod tests;
