//! Title, pause, summary, and course screens.
//!
//! Settings and pairing stay in [`crate::menu`]. This module decides which
//! screen is up and what a press does. Godot only draws [`ShellView`].

mod machine;
mod rows;
mod types;

pub use machine::Shell;
pub use rows::{
    ftp_test_title, generator_field_row, metrics_rows, pause_rows, plan_workout_rows,
    summary_ftp_offer_w, summary_lap_row, summary_rows, trends_chart, trends_rows,
};
pub use types::{
    COURSE_PICKER_FACTS_RESERVE_PX, COURSE_PICKER_PREVIEW_WELL_PAD_PX, CourseCard, CourseLoadStage,
    GeneratorPane, METRICS_ROW_CAP, MetricsEffort, MetricsRecord, MetricsSnapshot, Screen,
    ShellEffect, ShellNet, ShellRow, ShellView, TrendBar, TrendsChartData, WorkoutEntry,
    course_card_facts, course_loading_banner, course_picker_blurb_wrap_width,
    course_picker_columns, course_picker_inner_width_at_design, course_picker_name_fits,
};
