//! Authored landmark kits from `res://kits/*.json`.

use std::sync::OnceLock;

#[cfg(not(test))]
use godot::classes::DirAccess;
#[cfg(not(test))]
use godot::classes::FileAccess;
#[cfg(not(test))]
use godot::classes::file_access::ModeFlags;
#[cfg(not(test))]
use godot::prelude::*;
use pp_world::KitLibrary;

#[cfg(not(test))]
const KITS_ROOT: &str = "res://kits";

static LIBRARY: OnceLock<KitLibrary> = OnceLock::new();

/// Parsed kits indexed by composer id and aliases. Empty when `res://kits` is missing.
pub(crate) fn kit_library() -> &'static KitLibrary {
    #[cfg(test)]
    {
        LIBRARY.get_or_init(load_disk_kits)
    }
    #[cfg(not(test))]
    {
        LIBRARY.get_or_init(load_res_kits)
    }
}

#[cfg(test)]
fn load_disk_kits() -> KitLibrary {
    use std::path::PathBuf;
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits");
    let Ok(read_dir) = std::fs::read_dir(&dir) else {
        return KitLibrary::default();
    };
    let mut entries: Vec<_> = read_dir.filter_map(Result::ok).collect();
    entries.sort_by_key(|entry| entry.file_name());
    let mut pairs = Vec::new();
    for entry in entries {
        let path = entry.path();
        if !path.is_file() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().to_string();
        if !name.ends_with(".json") {
            continue;
        }
        let Ok(text) = std::fs::read_to_string(&path) else {
            continue;
        };
        pairs.push((name, text));
    }
    KitLibrary::from_texts(pairs).unwrap_or_else(|error| {
        panic!(
            "Penguin Pass: landmark kits under {} rejected ({error})",
            dir.display()
        )
    })
}

#[cfg(not(test))]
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
