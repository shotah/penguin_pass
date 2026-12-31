//! Theme resolution for a [`Course`] (embedded JSON, disk, or builtin default).

use pp_course::Course;
use pp_theme::Theme;

/// Load the theme named by [`Course::theme`]: shipped embeds, then `godot/themes/`, else builtin.
#[must_use]
pub fn theme_for_course(course: &Course) -> Theme {
    let mut theme = Theme::from_stem(course.theme()).unwrap_or_else(Theme::builtin);
    if let Some(wear) = course.road_wear() {
        theme.road_wear = wear;
    }
    theme
}
