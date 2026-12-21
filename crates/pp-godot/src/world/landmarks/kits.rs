//! Authored landmark kits from `res://kits/*.json`.

use std::sync::OnceLock;

use godot::classes::DirAccess;
use godot::classes::FileAccess;
use godot::classes::file_access::ModeFlags;
use godot::prelude::*;
use pp_world::KitLibrary;

const KITS_ROOT: &str = "res://kits";

static LIBRARY: OnceLock<KitLibrary> = OnceLock::new();

/// Parsed kits indexed by composer id and aliases. Empty when `res://kits` is missing.
pub(crate) fn kit_library() -> &'static KitLibrary {
    LIBRARY.get_or_init(load_res_kits)
}

fn load_res_kits() -> KitLibrary {
    let Some(dir) = DirAccess::open(KITS_ROOT) else {
        return KitLibrary::default();
    };
    let mut pairs = Vec::new();
    for index in 0..dir.get_files().len() {
        let Some(name) = dir.get_files().get(index) else {
            continue;
        };
        let name = name.to_string();
        if !name.ends_with(".json") {
            continue;
        }
        let path = format!("{KITS_ROOT}/{name}");
        let Some(file) = FileAccess::open(&path, ModeFlags::READ) else {
            godot_error!("Penguin Pass: kit '{path}' missing or unreadable");
            continue;
        };
        pairs.push((name, file.get_as_text().to_string()));
    }
    let count = pairs.len();
    match KitLibrary::from_texts(pairs) {
        Ok(library) => {
            if count > 0 {
                godot_print!("PENGUIN_PASS_KITS loaded");
            }
            library
        }
        Err(error) => {
            godot_error!("Penguin Pass: landmark kits rejected ({error}), using composers");
            KitLibrary::default()
        }
    }
}
