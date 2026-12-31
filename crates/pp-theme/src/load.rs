//! Shipped theme JSON and stem-based load for Godot-free callers.

use std::env;
use std::fs;
use std::path::PathBuf;

use crate::theme::{Theme, is_theme_name};

impl Theme {
    /// Embedded `godot/themes/<stem>.json` for every shipped theme pack.
    ///
    /// Returns `None` when `stem` is not one of the built-in biome files.
    #[must_use]
    pub fn shipped_json(stem: &str) -> Option<&'static str> {
        match stem {
            "alpine" => Some(include_str!("../../../godot/themes/alpine.json")),
            "coast" => Some(include_str!("../../../godot/themes/coast.json")),
            "desert" => Some(include_str!("../../../godot/themes/desert.json")),
            "farmland" => Some(include_str!("../../../godot/themes/farmland.json")),
            "fjord" => Some(include_str!("../../../godot/themes/fjord.json")),
            "gorge" => Some(include_str!("../../../godot/themes/gorge.json")),
            "harbour" => Some(include_str!("../../../godot/themes/harbour.json")),
            "jungle" => Some(include_str!("../../../godot/themes/jungle.json")),
            "salt" => Some(include_str!("../../../godot/themes/salt.json")),
            "vineyard" => Some(include_str!("../../../godot/themes/vineyard.json")),
            "volcanic" => Some(include_str!("../../../godot/themes/volcanic.json")),
            _ => None,
        }
    }

    /// Parse a theme from its file stem: shipped embed first, then disk under `godot/themes/`.
    ///
    /// Returns `None` when `stem` fails [`is_theme_name`], or when no JSON parses.
    #[must_use]
    pub fn from_stem(stem: &str) -> Option<Self> {
        if !is_theme_name(stem) {
            return None;
        }
        if let Some(text) = Self::shipped_json(stem)
            && let Ok(theme) = Self::parse(text)
        {
            return Some(theme);
        }
        if let Some(dir) = discover_themes_dir() {
            let path = dir.join(format!("{stem}.json"));
            if let Ok(text) = fs::read_to_string(&path)
                && let Ok(theme) = Self::parse(&text)
            {
                return Some(theme);
            }
        }
        None
    }
}

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/themes` directory that exists.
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
