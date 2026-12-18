//! Slow organic-route checks (run via `cargo test --test organic_properties`).
//!
//! These generate full courses and lint them. They stay out of `cargo test --lib`
//! so pre-push unit tests stay fast.

use pp_course::lint_course;
use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate_organic};

fn organic_spec(name: &str, seed: u64, dist_m: f64, preset: TerrainPreset) -> RouteSpec {
    RouteSpec::new(name, seed, dist_m, Terrain::Preset(preset))
}

#[test]
fn organic_routes_pass_lint_across_all_presets_and_distances() {
    let presets = [
        TerrainPreset::Flat,
        TerrainPreset::Rolling,
        TerrainPreset::Mountain,
        TerrainPreset::Desert,
    ];
    let distances = [5_000.0, 10_000.0, 20_000.0];
    let seeds = [1_u64, 7, 19];

    for preset in presets {
        for &dist in &distances {
            for &seed in &seeds {
                let name = format!("Organic {preset} {}km #{seed}", (dist / 1000.0) as u32);
                let spec = organic_spec(&name, seed, dist, preset);
                let route =
                    generate_organic(&spec).unwrap_or_else(|e| panic!("{name} failed: {e}"));
                assert!(
                    (route.course().length_m() - dist).abs() < 1.0,
                    "{name} length {:.2} m",
                    route.course().length_m()
                );
                let report = lint_course(route.course());
                assert_eq!(
                    report.error_count(),
                    0,
                    "{name} had lint errors:\n{}",
                    report.format_summary()
                );
                assert!(
                    report.metrics.minority_turn_fraction >= 0.22,
                    "{name} minority turn fraction {:.1}% < 22%",
                    report.metrics.minority_turn_fraction * 100.0
                );
                assert!(
                    !report.findings.iter().any(|f| f.rule == "anti-comb"),
                    "{name} triggered anti-comb:\n{}",
                    report.format_summary()
                );
                assert!(
                    !report.findings.iter().any(|f| f.rule == "corner-easement"),
                    "{name} triggered corner-easement:\n{}",
                    report.format_summary()
                );
            }
        }
    }
}

#[test]
fn organic_is_deterministic_and_supports_trails() {
    let road_spec = organic_spec(
        "Determinism Mountain",
        11,
        10_000.0,
        TerrainPreset::Mountain,
    );
    let a = generate_organic(&road_spec).expect("first");
    let b = generate_organic(&road_spec).expect("second");
    assert_eq!(a.json(), b.json());

    let trail_spec = organic_spec("Organic Gravel", 13, 8_000.0, TerrainPreset::Rolling).trail();
    let trail = generate_organic(&trail_spec).expect("trail");
    assert!(trail.course().is_trail());
    let report = lint_course(trail.course());
    assert_eq!(
        report.error_count(),
        0,
        "trail lint errors:\n{}",
        report.format_summary()
    );
    assert!(report.metrics.minority_turn_fraction >= 0.22);
}

#[test]
fn sample_organic_reports_are_warning_free() {
    for (preset, seed, dist) in [
        (TerrainPreset::Flat, 7_u64, 10_000.0),
        (TerrainPreset::Rolling, 3, 10_000.0),
        (TerrainPreset::Mountain, 11, 10_000.0),
        (TerrainPreset::Desert, 7, 10_000.0),
    ] {
        let name = format!("Organic {preset} 10km (seed {seed})");
        let route = generate_organic(&organic_spec(&name, seed, dist, preset)).expect(&name);
        let report = lint_course(route.course());
        assert_eq!(
            report.error_count(),
            0,
            "errors on {name}:\n{}",
            report.format_summary()
        );
        assert_eq!(
            report.warning_count(),
            0,
            "warnings on {name}:\n{}",
            report.format_summary()
        );
        assert!(report.metrics.minority_turn_fraction >= 0.25);
        assert!(report.metrics.straight_length_cv >= 0.25);
        assert!(report.metrics.max_dead_stretch_s <= 120.0);
        assert!(report.metrics.min_clearance_m >= 30.0);
    }
}
