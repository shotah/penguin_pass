//! Settings menu as a state machine.
//!
//! Focus stops at the ends (it does not wrap): the smoke test walks three
//! steps from the first trainer to "Disconnect". The Godot side only draws
//! [`MenuView`] and performs [`Action`].

mod display_name;
mod machine;
mod rows;
#[cfg(test)]
mod tests;
mod types;

pub use machine::{MenuState, rank};
pub use rows::cast_glance_value;
pub use types::{
    Action, Command, ControllerStatus, Device, MAIN_ROW_COUNT, MainRow, MenuView, Page,
    RiderOption, Snapshot, display_index, main_display_count,
};
