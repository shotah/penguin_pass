//! Command-line quality linter and review-sheet generator for Penguin Pass route JSON files.
//!
//! Run through `./x course-check [--built-in] [--strict] [--json] [--report-dir <DIR>] [path.json...]`.

use std::env;
use std::fs;
use std::path::PathBuf;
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
        println!(
            "  --built-in          check built-in routes (Penguin Pass, Millbrook Crossing, Redrock Caldera, Lonely Road)"
        );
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
        let pass = Course::penguin_pass();
        let pass_report = lint_course(&pass);
        checked.push((pass, pass_report));

        let millbrook = Course::millbrook_crossing();
        let millbrook_report = lint_course(&millbrook);
        checked.push((millbrook, millbrook_report));

        let redrock = Course::redrock_caldera();
        let redrock_report = lint_course(&redrock);
        checked.push((redrock, redrock_report));

        let lonely = Course::lonely_road();
        let lonely_report = lint_course(&lonely);
        checked.push((lonely, lonely_report));
    }

    for path in &args.paths {
        let text = match fs::read_to_string(path) {
            Ok(text) => text,
            Err(err) => {
                eprintln!("error: could not read {}: {err}", path.display());
                had_failure = true;
                continue;
            }
        };
        let course = match Course::from_str(&text) {
            Ok(course) => course,
            Err(err) => {
                eprintln!("error: invalid course {}: {err}", path.display());
                had_failure = true;
                continue;
            }
        };
        let report = lint_course(&course);
        checked.push((course, report));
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
