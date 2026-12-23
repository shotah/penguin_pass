//! Write a stored `[x, y, z]` centreline into route JSON and drop `grade`.
//!
//! Invoked by `./x route-centerline`.

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::str::FromStr;

use pp_course::{Course, bake_centerline_into_route, route_json_text};

fn main() -> ExitCode {
    let mut write = false;
    let mut built_in = false;
    let mut paths = Vec::new();
    for arg in env::args().skip(1) {
        match arg.as_str() {
            "--write" => write = true,
            "--built-in" => built_in = true,
            "-h" | "--help" => {
                eprintln!("usage: pp-route-centerline [--write] [--built-in] [<route.json|id>...]");
                return ExitCode::SUCCESS;
            }
            other => paths.push(other.to_owned()),
        }
    }
    let mut files = Vec::new();
    if built_in {
        match builtin_routes() {
            Ok(found) => files.extend(found),
            Err(err) => {
                eprintln!("error: {err}");
                return ExitCode::from(1);
            }
        }
    }
    for arg in paths {
        match resolve(&arg) {
            Ok(path) => files.push(path),
            Err(err) => {
                eprintln!("error: {err}");
                return ExitCode::from(1);
            }
        }
    }
    if files.is_empty() {
        eprintln!("usage: pp-route-centerline [--write] [--built-in] [<route.json|id>...]");
        return ExitCode::from(2);
    }
    for path in files {
        if let Err(err) = bake_file(&path, write) {
            eprintln!("error: {err}");
            return ExitCode::from(1);
        }
    }
    ExitCode::SUCCESS
}

fn bake_file(path: &Path, write: bool) -> Result<(), String> {
    let raw = fs::read_to_string(path).map_err(|err| format!("{}: {err}", path.display()))?;
    let course = Course::from_str(&raw).map_err(|err| format!("{}: {err}", path.display()))?;
    let mut value: serde_json::Value =
        serde_json::from_str(&raw).map_err(|err| format!("{}: {err}", path.display()))?;
    bake_centerline_into_route(&course, &mut value)?;
    let text = route_json_text(&value)?;
    if write {
        fs::write(path, text).map_err(|err| format!("{}: {err}", path.display()))?;
        eprintln!("wrote centerline to {}", path.display());
    } else {
        print!("{text}");
    }
    Ok(())
}

fn resolve(arg: &str) -> Result<PathBuf, String> {
    let path = Path::new(arg);
    if path.is_file() {
        return Ok(path.to_path_buf());
    }
    let by_id = PathBuf::from("godot/routes").join(arg).join("route.json");
    if by_id.is_file() {
        return Ok(by_id);
    }
    Err(format!("could not find route JSON for {arg:?}"))
}

fn builtin_routes() -> Result<Vec<PathBuf>, String> {
    let dir = PathBuf::from("godot/routes");
    let mut found = Vec::new();
    for entry in fs::read_dir(&dir).map_err(|err| format!("{}: {err}", dir.display()))? {
        let entry = entry.map_err(|err| err.to_string())?;
        let route = entry.path().join("route.json");
        if route.is_file() {
            found.push(route);
        }
    }
    found.sort();
    Ok(found)
}
