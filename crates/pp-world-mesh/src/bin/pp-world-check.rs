//! World occupancy lint for route JSON (terrain and props on the carriageway).
//!
//! Invoked by `./x course-check` after `pp-course-check`.

use std::env;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::str::FromStr;

use pp_course::{Course, LintFinding, Severity};
use pp_world_mesh::{lint_road_occupancy, lint_scatter_altitude};

struct Args {
    built_in: bool,
    strict: bool,
    json: bool,
    help: bool,
    paths: Vec<PathBuf>,
}

impl Args {
    fn usage() -> &'static str {
        "usage: pp-world-check [--built-in] [--strict] [--json] [<route.json>...]"
    }

    fn parse(iter: impl IntoIterator<Item = String>) -> Result<Self, String> {
        let mut args = Self {
            built_in: false,
            strict: false,
            json: false,
            help: false,
            paths: Vec::new(),
        };
        let mut positional_only = false;
        let mut it = iter.into_iter();
        while let Some(arg) = it.next() {
            if positional_only {
                args.paths.push(PathBuf::from(arg));
                continue;
            }
            match arg.as_str() {
                "--built-in" => args.built_in = true,
                "--strict" => args.strict = true,
                "--json" => args.json = true,
                "--report-dir" | "--report-dir=" => {
                    if arg == "--report-dir" {
                        let _ = it.next();
                    }
                }
                "-h" | "--help" => args.help = true,
                "--" => positional_only = true,
                flag if flag.starts_with('-') => {
                    if flag.starts_with("--report-dir=") {
                        continue;
                    }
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

fn format_findings(course_name: &str, findings: &[LintFinding]) -> String {
    let errors = findings
        .iter()
        .filter(|f| f.severity == Severity::Error)
        .count();
    let status = if errors == 0 { "PASS" } else { "FAIL" };
    let mut out = format!(
        "=== {} world occupancy [{}] ({} error{}) ===\n",
        course_name,
        status,
        errors,
        if errors == 1 { "" } else { "s" }
    );
    if findings.is_empty() {
        out.push_str("  findings:       none\n");
    } else {
        out.push_str("  findings:\n");
        for finding in findings {
            let loc = match finding.distance_m {
                Some(d) => format!(" @ {d:.0} m"),
                None => String::new(),
            };
            out.push_str(&format!(
                "    [{:<5}] {}{}: {}\n",
                finding.severity.tag(),
                finding.rule,
                loc,
                finding.message
            ));
        }
    }
    out
}

fn load_and_lint(
    path: &Path,
    reports: &mut Vec<(String, Vec<LintFinding>)>,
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
    let mut findings = lint_road_occupancy(&course);
    findings.extend(lint_scatter_altitude(&course));
    let errors = findings
        .iter()
        .filter(|f| f.severity == Severity::Error)
        .count();
    if errors > 0 {
        *had_failure = true;
    }
    reports.push((course.name().to_owned(), findings));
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
        println!("  --built-in   check every route.json under godot/routes/");
        println!("  --strict     included for parity with pp-course-check");
        return ExitCode::SUCCESS;
    }

    let mut reports: Vec<(String, Vec<LintFinding>)> = Vec::new();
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
            load_and_lint(path, &mut reports, &mut had_failure);
        }
    }

    for path in &args.paths {
        load_and_lint(path, &mut reports, &mut had_failure);
    }

    if args.json {
        let payload: Vec<_> = reports
            .iter()
            .map(
                |(name, findings)| serde_json::json!({ "course_name": name, "findings": findings }),
            )
            .collect();
        match serde_json::to_string_pretty(&payload) {
            Ok(json) => println!("{json}"),
            Err(err) => {
                eprintln!("error: failed to serialize JSON report: {err}");
                return ExitCode::from(1);
            }
        }
    } else {
        for (idx, (name, findings)) in reports.iter().enumerate() {
            if idx > 0 {
                println!();
            }
            print!("{}", format_findings(name, findings));
        }
    }

    let _ = args.strict;

    if had_failure {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}
