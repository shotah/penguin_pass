//! `road-model` lint for landmark kits with a `street` op.

use pp_course::{Course, LintFinding, Severity};
use pp_ground::Field;
use pp_world::street::{StreetPropDropReason, plan_street};
use pp_world::{KitLibrary, PlacedLandmark};

use crate::kit_occupancy::street_lint_footprints;

/// Run [`plan_street`] for every placed site whose kit defines a street layout.
#[must_use]
pub(crate) fn lint_street_kits(
    course: &Course,
    field: &Field,
    placed: &[PlacedLandmark],
    kits: Option<&KitLibrary>,
) -> Vec<LintFinding> {
    let Some(kits) = kits else {
        return Vec::new();
    };
    let has_street_site = placed.iter().any(|site| {
        kits.get(&site.id)
            .is_some_and(|kit| kit.street_layout().is_some())
    });
    if !has_street_site {
        return Vec::new();
    }
    let manifest = street_lint_footprints();
    let mut findings = Vec::new();
    for site in placed {
        let Some(kit) = kits.get(&site.id) else {
            continue;
        };
        let Some(layout) = kit.street_layout() else {
            continue;
        };
        let distance_m = site.distance_m.max(0.0);
        for prop in &layout.props {
            if !manifest.known_manifest_id(&prop.id) {
                findings.push(LintFinding {
                    rule: "road-model",
                    severity: Severity::Error,
                    distance_m: Some(distance_m),
                    message: format!(
                        "kit `{}`: street prop `{}` (`{}`) is not in any shipped manifest",
                        site.id, prop.name, prop.id,
                    ),
                });
            }
        }
        let plan = plan_street(
            course,
            site,
            layout,
            field,
            manifest.footprints(),
            |wx, wz| field.height(wx, wz),
        );
        for prop in &plan.props {
            if prop.push_out_m > 0.0 {
                findings.push(LintFinding {
                    rule: "road-model",
                    severity: Severity::Error,
                    distance_m: Some(distance_m),
                    message: format!(
                        "kit `{}`: street prop `{}` (`{}`) pushed outward {:.2} m for road clearance",
                        site.id, prop.name, prop.id, prop.push_out_m,
                    ),
                });
            }
        }
        for drop in &plan.dropped_props {
            match drop.reason {
                StreetPropDropReason::RoadClearance => findings.push(LintFinding {
                    rule: "road-model",
                    severity: Severity::Error,
                    distance_m: Some(distance_m),
                    message: format!(
                        "kit `{}`: street prop `{}` (`{}`) dropped for road clearance",
                        site.id, drop.name, drop.id,
                    ),
                }),
                StreetPropDropReason::Water => findings.push(LintFinding {
                    rule: "road-model",
                    severity: Severity::Warning,
                    distance_m: Some(distance_m),
                    message: format!(
                        "kit `{}`: street prop `{}` (`{}`) dropped for water",
                        site.id, drop.name, drop.id,
                    ),
                }),
            }
        }
        if plan.dropped_fans > 0 {
            findings.push(LintFinding {
                rule: "road-model",
                severity: Severity::Error,
                distance_m: Some(distance_m),
                message: format!(
                    "kit `{}`: {} street fan spot(s) dropped for clearance or water",
                    site.id, plan.dropped_fans,
                ),
            });
        }
    }
    findings
}

#[cfg(test)]
mod tests {
    use std::str::FromStr as _;

    use super::*;
    use pp_theme::Theme;
    use pp_world::{KitLibrary, SiteKind};

    use crate::terrain::{closed_course_field, sample_centerline};

    fn line_course(len_m: f64) -> Course {
        let json = format!(
            r#"{{
            "name": "Lint line",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": {len_m}}}],
            "grade": [{{"type": "hold", "length_m": {len_m}, "grade_pct": 0.0}}]
        }}"#
        );
        Course::from_str(&json).expect("line course")
    }

    fn roadside_site(course: &Course, field: &Field, distance_m: f64) -> PlacedLandmark {
        let d = distance_m.clamp(0.0, course.length_m());
        let pos = course.position_at(d);
        let tangent = course.tangent_at(d);
        let tlen = tangent[0].hypot(tangent[2]).max(1.0e-6);
        let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);
        let (right_x, right_z) = (-tz, tx);
        let road_m = 12.0_f32;
        let x = pos[0] + right_x * road_m;
        let z = pos[2] + right_z * road_m;
        PlacedLandmark {
            id: "street_lint_kit".to_owned(),
            x,
            z,
            ground_y: field.height(x, z),
            yaw: right_x.atan2(right_z),
            distance_m: d,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 40.0,
            reveal_x: pos[0],
            reveal_z: pos[2],
            reveal_m: d,
        }
    }

    fn street_kit_json(props_json: &str) -> KitLibrary {
        let text = format!(
            r#"{{
            "id": "street_lint_kit",
            "skip_terrain_pad": true,
            "ops": [{{
                "op": "street",
                "paving": [],
                "props": [{props_json}],
                "fans": []
            }}]
        }}"#
        );
        KitLibrary::from_texts([("street_lint_kit".to_owned(), text)]).expect("street kit library")
    }

    #[test]
    fn street_lint_flags_prop_dropped_for_road_clearance() {
        let course = line_course(200.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let site = roadside_site(&course, &field, 50.0);
        let kits = street_kit_json(
            r#"{ "name": "TooClose", "id": "pp_town_hall", "along": 0, "out": 3.0, "turn_deg": 0, "footprint": [8.0, 8.0] }"#,
        );
        let findings = lint_street_kits(&course, &field, &[site], Some(&kits));
        assert!(
            findings.iter().any(|f| {
                f.rule == "road-model"
                    && f.severity == Severity::Error
                    && f.message.contains("TooClose")
                    && f.message.contains("pp_town_hall")
                    && f.message.contains("road clearance")
            }),
            "expected road clearance drop: {findings:?}"
        );
    }

    #[test]
    fn street_lint_unknown_manifest_id_is_error() {
        let course = line_course(80.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let site = roadside_site(&course, &field, 20.0);
        let kits = street_kit_json(
            r#"{ "name": "Ghost", "id": "pp_not_in_any_manifest_xyz", "along": 0, "out": 12.0, "turn_deg": 0 }"#,
        );
        let findings = lint_street_kits(&course, &field, &[site], Some(&kits));
        assert!(
            findings.iter().any(|f| {
                f.severity == Severity::Error
                    && f.message.contains("pp_not_in_any_manifest_xyz")
                    && f.message.contains("not in any shipped manifest")
            }),
            "expected manifest error: {findings:?}"
        );
    }
}
