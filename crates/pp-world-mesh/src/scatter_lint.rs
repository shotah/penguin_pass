//! Cheap ride-elevation vs roadside scatter altitude coverage.
//!
//! Used by `pp-world-check` (via `./x course-check`). Does not bake terrain.

use pp_course::{Course, LintFinding, Severity};
use pp_theme::{ScatterLayer, Theme};

use crate::course_theme::theme_for_course;

/// Distant clump layers start at this road distance; nearer layers are roadside.
const ROADSIDE_MAX_MIN_ROAD_M: f32 = 80.0;
/// Sample spacing while walking ride elevation, metres.
const ELEVATION_STEP_M: f64 = 8.0;

/// Error when a ride elevation sits outside every roadside scatter altitude band.
#[must_use]
pub fn lint_scatter_altitude(course: &Course) -> Vec<LintFinding> {
    lint_scatter_altitude_with_theme(course, &theme_for_course(course))
}

/// Same check against an already loaded theme.
#[must_use]
pub fn lint_scatter_altitude_with_theme(course: &Course, theme: &Theme) -> Vec<LintFinding> {
    let roadside: Vec<&ScatterLayer> = theme
        .scatter
        .iter()
        .filter(|layer| layer.min_road_m < ROADSIDE_MAX_MIN_ROAD_M)
        .collect();
    if roadside.is_empty() {
        return vec![LintFinding {
            rule: "scatter-altitude",
            severity: Severity::Error,
            distance_m: None,
            message: format!(
                "theme '{}' has no roadside scatter layers to cover ride elevation",
                theme.name
            ),
        }];
    }

    let length = course.length_m();
    if length <= 0.0 {
        return Vec::new();
    }

    let mut distance = 0.0;
    while distance <= length {
        let elevation = course.elevation_at(distance);
        if !elevation_in_roadside_bands(elevation, &roadside) {
            return vec![LintFinding {
                rule: "scatter-altitude",
                severity: Severity::Error,
                distance_m: Some(distance),
                message: format!(
                    "ride elevation {elevation:.1} m sits outside every roadside scatter altitude band on theme '{}'",
                    theme.name
                ),
            }];
        }
        if distance >= length {
            break;
        }
        distance = (distance + ELEVATION_STEP_M).min(length);
    }
    Vec::new()
}

fn elevation_in_roadside_bands(elevation: f32, roadside: &[&ScatterLayer]) -> bool {
    roadside
        .iter()
        .any(|layer| elevation >= layer.altitude[0] && elevation <= layer.altitude[1])
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;

    use super::*;

    fn load_route(json: &str) -> Course {
        Course::from_str(json).expect("built-in route")
    }

    #[test]
    fn builtin_courses_keep_ride_elevation_inside_roadside_scatter() {
        let routes = [
            include_str!("../../../godot/routes/penguin_pass/route.json"),
            include_str!("../../../godot/routes/millbrook_crossing/route.json"),
            include_str!("../../../godot/routes/lonely_road/route.json"),
            include_str!("../../../godot/routes/tuning_loop/route.json"),
            include_str!("../../../godot/routes/redrock_caldera/route.json"),
            include_str!("../../../godot/routes/welcome_to_the_jungle/route.json"),
            include_str!("../../../godot/routes/tidewater_headland/route.json"),
        ];
        for json in routes {
            let course = load_route(json);
            let findings = lint_scatter_altitude(&course);
            assert!(
                findings.is_empty(),
                "{} ride elevation should sit in a roadside scatter band: {findings:?}",
                course.name()
            );
        }
    }

    #[test]
    fn jungle_roadside_scatter_places_at_valley_and_crest() {
        use pp_scatter::{Ground, plan_chunk};

        let theme =
            Theme::parse(include_str!("../../../godot/themes/jungle.json")).expect("jungle theme");
        let valley_m = -151.0;
        let crest_m = 0.0;

        fn roadside_count(theme: &Theme, layer: &ScatterLayer, height: f32) -> usize {
            let road_m = (layer.min_road_m + 2.0).min(layer.max_road_m);
            let mut total = 0usize;
            for cz in -2..=2 {
                for cx in -2..=2 {
                    total += plan_chunk(theme.seed, layer, cx, cz, |_, _| Ground {
                        road_m,
                        height,
                        slope: 0.1,
                    })
                    .len();
                }
            }
            total
        }

        let mut checked = 0usize;
        for layer in &theme.scatter {
            let roadside_cover = matches!(layer.kind.as_str(), "tree" | "grass" | "rock")
                && layer.min_road_m < ROADSIDE_MAX_MIN_ROAD_M;
            if !roadside_cover {
                continue;
            }
            if layer.altitude[0] > crest_m {
                assert_eq!(
                    roadside_count(&theme, layer, valley_m),
                    0,
                    "high-only {} layer should skip valley height {valley_m}",
                    layer.kind
                );
                assert_eq!(
                    roadside_count(&theme, layer, crest_m),
                    0,
                    "high-only {} layer should skip crest height {crest_m}",
                    layer.kind
                );
                continue;
            }
            let at_valley = roadside_count(&theme, layer, valley_m);
            let at_crest = roadside_count(&theme, layer, crest_m);
            assert!(
                at_valley > 0,
                "{} roadside layer {:?} should place at valley {valley_m} m, got {at_valley}",
                layer.kind,
                layer.ids
            );
            assert!(
                at_crest > 0,
                "{} roadside layer {:?} should place at crest {crest_m} m, got {at_crest}",
                layer.kind,
                layer.ids
            );
            checked += 1;
        }
        assert!(
            checked > 0,
            "jungle theme should have roadside tree, grass, or rock layers"
        );
    }

    #[test]
    fn jungle_valley_outside_roadside_scatter_fails() {
        let course = load_route(include_str!(
            "../../../godot/routes/welcome_to_the_jungle/route.json"
        ));
        let mut theme =
            Theme::parse(include_str!("../../../godot/themes/jungle.json")).expect("jungle theme");
        let valley_cutoff = course.elevation_at(0.0) + 10.0;
        for layer in &mut theme.scatter {
            if layer.min_road_m < ROADSIDE_MAX_MIN_ROAD_M && layer.altitude[0] < valley_cutoff {
                layer.altitude[0] = valley_cutoff;
            }
        }
        let findings = lint_scatter_altitude_with_theme(&course, &theme);
        assert!(
            findings
                .iter()
                .any(|finding| finding.rule == "scatter-altitude"),
            "valley ride elevation outside roadside scatter should fail: {findings:?}"
        );
    }
}
