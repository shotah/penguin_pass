//! Title, pause, summary, and course screens.
//!
//! Settings and pairing stay in [`crate::menu`]. This module decides which
//! screen is up and what a press does. Godot only draws [`ShellView`].

mod machine;
mod rows;
mod types;

pub use machine::Shell;
pub use rows::{
    generator_field_row, metrics_rows, pause_rows, plan_workout_rows, summary_rows, trends_chart,
    trends_rows,
};
pub use types::{
    CourseCard, CourseLoadStage, METRICS_ROW_CAP, MetricsEffort, MetricsRecord, MetricsSnapshot,
    Screen, ShellEffect, ShellNet, ShellRow, ShellView, TrendBar, TrendsChartData, WorkoutEntry,
    course_card_facts, course_loading_banner,
};
