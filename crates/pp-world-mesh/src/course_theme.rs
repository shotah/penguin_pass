//! Theme resolution for a [`Course`] (embedded JSON, disk, or builtin default).

use std::env;
use std::path::PathBuf;

use pp_course::Course;
use pp_theme::Theme;

/// Load the theme named by [`Course::theme`]: shipped embeds, then `godot/themes/`, else builtin.
#[must_use]
pub fn theme_for_course(course: &Course) -> Theme {
    let stem = course.theme();
    if let Some(text) = embedded_theme_json(stem)
        && let Ok(theme) = Theme::parse(text)
    {
        return theme;
    }
    if pp_theme::is_theme_name(stem)
        && let Some(dir) = discover_themes_dir()
    {
        let path = dir.join(format!("{stem}.json"));
        if let Ok(text) = std::fs::read_to_string(&path)
            && let Ok(theme) = Theme::parse(&text)
        {
            return theme;
        }
    }
    Theme::builtin()
}

fn embedded_theme_json(stem: &str) -> Option<&'static str> {
    match stem {
        "alpine" => Some(include_str!("../../../godot/themes/alpine.json")),
        "desert" => Some(include_str!("../../../godot/themes/desert.json")),
        "farmland" => Some(include_str!("../../../godot/themes/farmland.json")),
        "jungle" => Some(include_str!("../../../godot/themes/jungle.json")),
        _ => None,
    }
}

fn discover_themes_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("themes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}
