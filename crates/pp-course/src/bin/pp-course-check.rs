//! Command-line quality linter and review-sheet generator for Penguin Pass route JSON files.
//!
//! Run through `./x course-check [--built-in] [--strict] [--json] [--report-dir <DIR>] [path.json...]`.

use std::env;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::str::FromStr;

use pp_course::{Course, CourseLintReport, lint_course, write_review_sheet};

struct Args {
    built_in: bool,
    strict: bool,
    json: bool,
    help: bool,
    report_dir: Option<PathBuf>,
    paths: Vec<PathBuf>,
}

impl Args {
    fn usage() -> &'static str {
        "usage: pp-course-check [--built-in] [--strict] [--json] [--report-dir <DIR>] [<route.json>...]"
    }

    fn parse(iter: impl IntoIterator<Item = String>) -> Result<Self, String> {
        let mut args = Self {
            built_in: false,
            strict: false,
            json: false,
            help: false,
            report_dir: None,
            paths: Vec::new(),
        };
        let mut positional_only = false;
        let mut it = iter.into_iter();
        while let Some(arg) = it.next() {
            if positional_only {
                args.paths.push(PathBuf::from(arg));
                continue;
            }
            if let Some(dir) = arg.strip_prefix("--report-dir=") {
                if dir.is_empty() {
                    return Err("--report-dir requires a non-empty directory path".to_owned());
                }
                args.report_dir = Some(PathBuf::from(dir));
                continue;
            }
            match arg.as_str() {
                "--built-in" => args.built_in = true,
                "--strict" => args.strict = true,
                "--json" => args.json = true,
                "--report-dir" => {
                    let Some(dir) = it.next() else {
                        return Err("--report-dir requires a directory path".to_owned());
                    };
                    if dir.is_empty() {
                        return Err("--report-dir requires a non-empty directory path".to_owned());
                    }
                    args.report_dir = Some(PathBuf::from(dir));
                }
                "-h" | "--help" => args.help = true,
                "--" => positional_only = true,
                flag if flag.starts_with('-') => {
                    return Err(format!("unknown flag: {flag}"));
                }
                path => args.paths.push(PathBuf::from(path)),
            }
        }
        if !args.help && !args.built_in && args.paths.is_empty() {
            return Err("provide --built-in or at least one route JSON path".to_owned());
        }
        Ok(args)
    }
}

fn report_passes(report: &CourseLintReport, strict: bool) -> bool {
    report.is_ok() && (!strict || report.warning_count() == 0)
}

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/routes` directory that exists.
fn discover_builtin_routes_dir() -> Result<PathBuf, String> {
    let mut dir = env::current_dir().map_err(|err| {
        format!("could not read the current directory to find godot/routes/: {err}")
    })?;
    loop {
        let candidate = dir.join("godot").join("routes");
        if candidate.is_dir() {
            return Ok(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    Err("could not find godot/routes/ from the current directory or its parents".to_owned())
}

/// Collect `godot/routes/<id>/route.json` paths, skipping folders without that
/// file, sorted by folder id.
fn builtin_route_json_paths(routes_dir: &Path) -> Result<Vec<PathBuf>, String> {
    let entries = fs::read_dir(routes_dir).map_err(|err| {
        format!(
            "could not read built-in routes directory {}: {err}",
            routes_dir.display()
        )
    })?;
    let mut found: Vec<(OsString, PathBuf)> = Vec::new();
    for entry in entries {
        let entry = entry.map_err(|err| {
            format!(
                "could not read an entry under {}: {err}",
                routes_dir.display()
            )
        })?;
        let folder = entry.path();
        if !folder.is_dir() {
            continue;
        }
        let route_json = folder.join("route.json");
        if !route_json.is_file() {
            continue;
        }
        found.push((entry.file_name(), route_json));
    }
    found.sort_by(|left, right| left.0.cmp(&right.0));
    if found.is_empty() {
        return Err(format!(
            "no route.json files found under {}",
            routes_dir.display()
        ));
    }
    Ok(found.into_iter().map(|(_, path)| path).collect())
}

fn load_and_lint(
    path: &Path,
    checked: &mut Vec<(Course, CourseLintReport)>,
    had_failure: &mut bool,
) {
    let text = match fs::read_to_string(path) {
        Ok(text) => text,
        Err(err) => {
            eprintln!("error: could not read {}: {err}", path.display());
            *had_failure = true;
            return;
        }
    };
    let course = match Course::from_str(&text) {
        Ok(course) => course,
        Err(err) => {
            eprintln!("error: invalid course {}: {err}", path.display());
            *had_failure = true;
            return;
        }
    };
    let report = lint_course(&course);
    checked.push((course, report));
}

fn main() -> ExitCode {
    let args = match Args::parse(env::args().skip(1)) {
        Ok(args) => args,
        Err(err) => {
            eprintln!("error: {err}");
            eprintln!("{}", Args::usage());
            return ExitCode::from(2);
        }
    };

    if args.help {
        println!("{}", Args::usage());
        println!("  --built-in          check every route.json under godot/routes/");
        println!("  --strict            treat warnings as failures (non-zero exit)");
        println!("  --json              emit machine-readable JSON reports to stdout");
        println!(
            "  --report-dir <DIR>  write <slug>-map.svg, <slug>-profile.svg, <slug>-metrics.json, and <slug>-stops.txt"
        );
        return ExitCode::SUCCESS;
    }

    let mut checked: Vec<(Course, CourseLintReport)> = Vec::new();
    let mut had_failure = false;

    if args.built_in {
        let routes_dir = match discover_builtin_routes_dir() {
            Ok(dir) => dir,
            Err(err) => {
                eprintln!("error: {err}");
                return ExitCode::from(1);
            }
        };
        let builtin_paths = match builtin_route_json_paths(&routes_dir) {
            Ok(paths) => paths,
            Err(err) => {
                eprintln!("error: {err}");
                return ExitCode::from(1);
            }
        };
        for path in &builtin_paths {
            load_and_lint(path, &mut checked, &mut had_failure);
        }
    }

    for path in &args.paths {
        load_and_lint(path, &mut checked, &mut had_failure);
    }

    for (_, report) in &checked {
        if !report_passes(report, args.strict) {
            had_failure = true;
        }
    }

    let mut written_sheets = Vec::new();
    if let Some(dir) = &args.report_dir {
        for (course, report) in &checked {
            match write_review_sheet(course, report, dir) {
                Ok(files) => written_sheets.push(files),
                Err(err) => {
                    eprintln!(
                        "error: failed to write review sheet for {} in {}: {err}",
                        course.name(),
                        dir.display()
                    );
                    had_failure = true;
                }
            }
        }
    }

    let reports: Vec<&CourseLintReport> = checked.iter().map(|(_, report)| report).collect();
    if args.json {
        match serde_json::to_string_pretty(&reports) {
            Ok(json) => println!("{json}"),
            Err(err) => {
                eprintln!("error: failed to serialize JSON report: {err}");
                return ExitCode::from(1);
            }
        }
        for files in &written_sheets {
            eprintln!("review sheet ({}):", files.slug);
            eprintln!("  {}", files.map_svg.display());
            eprintln!("  {}", files.profile_svg.display());
            eprintln!("  {}", files.metrics_json.display());
            eprintln!("  {}", files.stops_txt.display());
        }
    } else {
        for (idx, report) in reports.iter().enumerate() {
            if idx > 0 {
                println!();
            }
            print!("{}", report.format_summary());
        }
        for files in &written_sheets {
            println!("review sheet ({}):", files.slug);
            println!("  {}", files.map_svg.display());
            println!("  {}", files.profile_svg.display());
            println!("  {}", files.metrics_json.display());
            println!("  {}", files.stops_txt.display());
        }
    }

    if had_failure {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}
