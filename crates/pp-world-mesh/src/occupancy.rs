//! Road occupancy lint: terrain and placed props overlapping the carriageway.
//!
//! Used by [`lint_road_occupancy`] and `pp-world-check` (via `./x course-check`).

use std::env;
use std::path::PathBuf;
use std::sync::atomic::AtomicBool;

use pp_course::{Course, GalleryKind};
use pp_course::{LintFinding, Severity};
use pp_theme::Theme;

use crate::course_theme::theme_for_course;
use pp_world::{KitLibrary, LandmarkRequest, PlacedLandmark, SiteKind, place_landmarks};

use pp_world::landmark_layout::{
    child_clears_road_with, child_world_xz, landmark_prop_water_allowed,
};

use crate::bake::plan_closed_scatter;
use crate::bridges::plan_bridges;
use crate::gallery::plan_gallery_placements;
use crate::horizon::plan_horizon_catalog;
use crate::kit_occupancy::landmark_occupancy_probes;
#[path = "street_lint.rs"]
mod street_lint;
use crate::road::ribbon::smoothed_road_bank_rad;
use crate::scenery;
use crate::terrain::{closed_course_field, sample_centerline};
use street_lint::lint_street_kits;

/// Half-width of the flat paved carriageway, metres (`4.8 m` total).
const CARRIAGEWAY_HALF_M: f32 = 2.4;
/// Ground above the riding surface by more than this fails `road-earth`, metres.
const ROAD_EARTH_TOLERANCE_M: f32 = 0.15;
/// Sample spacing while walking the lap for `road-earth`, metres.
const ROAD_EARTH_STEP_M: f64 = 4.0;
/// Conservative rocky core used for horizon massif `road-model` checks, metres.
const MASSIF_CARRIAGEWAY_CORE_M: f32 = 48.0;
/// Conservative hero core for Mount Penguin `road-model` checks, metres.
const MOUNT_PENGUIN_CARRIAGEWAY_CORE_M: f32 = 72.0;
/// Run world occupancy rules for one [`Course`].
#[must_use]
pub fn lint_road_occupancy(course: &Course) -> Vec<LintFinding> {
    let theme = theme_for_course(course);
    let mut findings = Vec::new();
    let (field, placed) = match prepare_field(course, &theme) {
        Ok(pair) => pair,
        Err(message) => {
            findings.push(LintFinding {
                rule: "road-earth",
                severity: Severity::Error,
                distance_m: None,
                message,
            });
            return findings;
        }
    };
    findings.extend(check_road_earth(course, &field));
    findings.extend(check_road_models(course, &field, &theme, &placed));
    findings
}

fn prepare_field(
    course: &Course,
    theme: &Theme,
) -> Result<(pp_world::Field, Vec<PlacedLandmark>), String> {
    let samples = sample_centerline(course);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(course, &raw, theme);
    field.set_branch_roads(course);
    let requests = landmark_requests_for_theme(theme);
    let mut placed = place_landmarks(course, theme.seed, &requests, &field);
    if let Some(kits) = kit_library() {
        for site in &mut placed {
            if let Some(kit) = kits.get(&site.id) {
                kit.fit_pen_off_road(course, &field, site);
            }
        }
    }
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    Ok((field, placed))
}

fn check_road_earth(course: &Course, field: &pp_world::Field) -> Vec<LintFinding> {
    let length = course.length_m();
    if length < 1.0 {
        return Vec::new();
    }
    let mut findings = Vec::new();
    let mut distance = 0.0_f64;
    while distance < length {
        if rock_tunnel_interior(course, distance) {
            distance += ROAD_EARTH_STEP_M;
            continue;
        }
        let pos = course.position_at(distance);
        let tangent = course.tangent_at(distance);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2]).sqrt();
        let (dir_x, dir_z) = if horiz > 1.0e-5 {
            (tangent[0] / horiz, tangent[2] / horiz)
        } else {
            (0.0_f32, -1.0_f32)
        };
        let right_x = -dir_z;
        let right_z = dir_x;
        let probes = [
            (0.0_f32, pos[0], pos[2]),
            (
                -CARRIAGEWAY_HALF_M,
                pos[0] + right_x * (-CARRIAGEWAY_HALF_M),
                pos[2] + right_z * (-CARRIAGEWAY_HALF_M),
            ),
            (
                CARRIAGEWAY_HALF_M,
                pos[0] + right_x * CARRIAGEWAY_HALF_M,
                pos[2] + right_z * CARRIAGEWAY_HALF_M,
            ),
        ];
        let bank_sin = smoothed_road_bank_rad(course, distance).sin();
        for (lateral, wx, wz) in probes {
            if field.in_terrain_hole(wx, wz) {
                continue;
            }
            let road_y = pos[1] + 0.08 - lateral * bank_sin;
            let ground_y = field.height(wx, wz);
            if ground_y > road_y + ROAD_EARTH_TOLERANCE_M {
                findings.push(LintFinding {
                    rule: "road-earth",
                    severity: Severity::Error,
                    distance_m: Some(distance),
                    message: format!(
                        "terrain {:.2} m above riding surface at {distance:.0} m (wx={wx:.1}, wz={wz:.1}, road_y={road_y:.2}, ground_y={ground_y:.2})",
                        ground_y - road_y,
                    ),
                });
                break;
            }
        }
        distance += ROAD_EARTH_STEP_M;
    }
    findings
}

fn check_road_models(
    course: &Course,
    field: &pp_world::Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
) -> Vec<LintFinding> {
    let kits = kit_library();
    let mut findings = Vec::new();
    findings.extend(lint_street_kits(course, field, placed, kits.as_ref()));
    for site in placed {
        if landmark_spans_road(&site.id, kits.as_ref()) {
            continue;
        }
        let kit = kits.as_ref().and_then(|lib| lib.get(&site.id));
        let clearance_m = kit
            .and_then(|k| k.clearance_m)
            .unwrap_or(pp_world::landmark_layout::ROAD_CORRIDOR_CLEARANCE_M);
        let probes = landmark_occupancy_probes(field, site, kit);
        for probe in probes {
            let (wx, wz) = child_world_xz(site, probe.local_x, probe.local_z);
            if probe.curb_spawn
                && !child_clears_road_with(field, wx, wz, clearance_m, probe.radius_m)
            {
                continue;
            }
            let ground_y = field.height(wx, wz);
            if !landmark_prop_water_allowed(field, &probe.prop_id, ground_y) {
                continue;
            }
            if carriageway_overlap(field, wx, wz, probe.radius_m) {
                let dist_m = site.distance_m.max(0.0);
                findings.push(model_finding(
                    &probe.label,
                    &probe.prop_id,
                    dist_m,
                    wx,
                    wz,
                    field.road_segment_distance(wx, wz),
                    probe.radius_m,
                ));
            }
        }
    }
    if let Some(mount) = plan_horizon_catalog(course, field, theme) {
        if !mount.hero_id.is_empty() {
            let radius = MOUNT_PENGUIN_CARRIAGEWAY_CORE_M * mount.scale;
            if carriageway_overlap(field, mount.position[0], mount.position[2], radius) {
                let dist_m =
                    nearest_course_distance_m(course, mount.position[0], mount.position[2]);
                findings.push(model_finding(
                    &mount.hero_id,
                    &mount.hero_id,
                    dist_m,
                    mount.position[0],
                    mount.position[2],
                    field.road_segment_distance(mount.position[0], mount.position[2]),
                    radius,
                ));
            }
        }
        for massif in &mount.massifs {
            let radius = MASSIF_CARRIAGEWAY_CORE_M * massif.scale;
            if carriageway_overlap(field, massif.position[0], massif.position[2], radius) {
                let dist_m =
                    nearest_course_distance_m(course, massif.position[0], massif.position[2]);
                findings.push(model_finding(
                    &massif.prop_id,
                    &massif.prop_id,
                    dist_m,
                    massif.position[0],
                    massif.position[2],
                    field.road_segment_distance(massif.position[0], massif.position[2]),
                    radius,
                ));
            }
        }
    }
    let cancel = AtomicBool::new(false);
    if let Ok((_, _, report)) = plan_closed_scatter(course, field, theme, placed, false, &cancel)
        && report.violations > 0
    {
        findings.extend(scatter_violations(course, field, theme, placed));
    }
    let _bridges = plan_bridges(course, field);
    for piece in plan_gallery_placements(course)
        .into_iter()
        .chain(crate::gallery::plan_cliff_crease_placements(course))
    {
        if prop_spans_carriageway(piece.prop_id, kits.as_ref()) {
            continue;
        }
        let wx = piece.position[0];
        let wz = piece.position[2];
        if carriageway_overlap(field, wx, wz, 3.0) {
            findings.push(model_finding(
                piece.prop_id,
                piece.prop_id,
                piece.distance_m,
                wx,
                wz,
                field.road_segment_distance(wx, wz),
                3.0,
            ));
        }
    }
    findings
}

fn scatter_violations(
    course: &Course,
    field: &pp_world::Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
) -> Vec<LintFinding> {
    let layers = scenery::scatter_layers(theme, false);
    let rules = scenery::CourseScatterRules::from_course(course);
    let sites: Vec<pp_world::ScatterSite> = placed
        .iter()
        .map(|site| pp_world::ScatterSite {
            x: site.x,
            z: site.z,
            footprint_m: site.footprint_m,
            reveal_x: site.reveal_x,
            reveal_z: site.reveal_z,
        })
        .collect();
    let mut findings = Vec::new();
    for layer in &layers {
        let asset_id = layer
            .ids
            .first()
            .map(String::as_str)
            .unwrap_or(layer.kind.as_str());
        scenery::visit_chunks_public(field, layer.max_road_m, |cx, cz| {
            let instances = scenery::plan_chunk(field, theme, layer, cx, cz, &sites, Some(&rules));
            for inst in instances {
                let wx = inst.position[0];
                let wz = inst.position[2];
                if field.road(wx, wz).0 < layer.min_road_m {
                    let dist_m = nearest_course_distance_m(course, wx, wz);
                    let radius = 2.0_f32 * inst.scale.max(0.5);
                    if carriageway_overlap(field, wx, wz, radius) {
                        findings.push(model_finding(
                            asset_id,
                            asset_id,
                            dist_m,
                            wx,
                            wz,
                            field.road_segment_distance(wx, wz),
                            radius,
                        ));
                    }
                }
            }
        });
    }
    findings
}

fn model_finding(
    label: &str,
    prop_id: &str,
    distance_m: f64,
    wx: f32,
    wz: f32,
    road_dist_m: f32,
    radius_m: f32,
) -> LintFinding {
    LintFinding {
        rule: "road-model",
        severity: Severity::Error,
        distance_m: Some(distance_m),
        message: format!(
            "prop `{prop_id}` ({label}) overlaps carriageway at {distance_m:.0} m (wx={wx:.1}, wz={wz:.1}, road_dist={road_dist_m:.2} m, radius≈{radius_m:.1} m)",
        ),
    }
}

fn carriageway_overlap(field: &pp_world::Field, wx: f32, wz: f32, footprint_radius_m: f32) -> bool {
    field.road_segment_distance(wx, wz) < CARRIAGEWAY_HALF_M + footprint_radius_m.max(0.0)
}

fn landmark_spans_road(id: &str, kits: Option<&KitLibrary>) -> bool {
    if matches!(
        id,
        "arch" | "bunting" | "sandstone_arch" | "jungle_arch" | "start_arch"
    ) {
        return true;
    }
    if let Some(kits) = kits
        && kits.get(id).is_some_and(|kit| kit.spans_road)
    {
        return true;
    }
    false
}

fn prop_spans_carriageway(prop_id: &str, kits: Option<&KitLibrary>) -> bool {
    if matches!(
        prop_id,
        "pp_start_arch"
            | "pp_bridge"
            | "pp_bridge_half"
            | "pp_bridge_covered"
            | "pp_bridge_truss"
            | "pp_viaduct"
            | "pp_sandstone_arch"
            | "pp_rock_tunnel_portal"
            | "pp_avalanche_gallery"
            | "pp_avalanche_gallery_bay"
            | "pp_avalanche_gallery_cap"
            | "pp_avalanche_gallery_roof"
            | "pp_rock_tunnel_bay"
    ) {
        return true;
    }
    landmark_spans_road(prop_id.strip_prefix("pp_").unwrap_or(prop_id), kits)
}

fn rock_tunnel_interior(course: &Course, distance_m: f64) -> bool {
    const PORTAL_MARGIN_M: f64 = 3.0;
    course.galleries().iter().any(|gallery| {
        if gallery.kind != GalleryKind::RockTunnel {
            return false;
        }
        let interior_start = gallery.start_m + PORTAL_MARGIN_M;
        let interior_end = gallery.start_m + gallery.length_m - PORTAL_MARGIN_M;
        distance_m > interior_start && distance_m < interior_end
    })
}

fn landmark_requests_for_theme(theme: &Theme) -> Vec<LandmarkRequest> {
    theme
        .landmarks
        .iter()
        .filter(|entry| entry.enabled)
        .map(|entry| LandmarkRequest {
            id: entry.id.clone(),
            footprint_m: entry.footprint_m,
            road_m: entry.road_m,
            site: parse_site_kind(&entry.site),
            rarity: entry.rarity,
            spans_road: entry.spans_road,
        })
        .collect()
}

fn parse_site_kind(site: &str) -> SiteKind {
    match site {
        "bend" => SiteKind::Bend,
        "vista" => SiteKind::Vista,
        "roadside" => SiteKind::Roadside,
        "crest" => SiteKind::Crest,
        "summit" => SiteKind::Summit,
        "valley" => SiteKind::Valley,
        _ => SiteKind::Straight,
    }
}

fn kit_library() -> Option<KitLibrary> {
    let path = discover_kits_dir()?;
    KitLibrary::load_dir(&path).ok()
}

fn discover_kits_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("kits");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

/// Nearest centreline distance to horizontal world `(x, z)` (refined search).
fn nearest_course_distance_m(course: &Course, x: f32, z: f32) -> f64 {
    let length = course.length_m();
    if length <= 1.0e-6 {
        return 0.0;
    }
    let closed = course.is_closed();
    let coarse_step = 8.0_f64;
    let mut best_s = 0.0_f64;
    let mut best_d2 = f32::MAX;
    let mut s = 0.0_f64;
    while s <= length {
        let p = course.position_at(s);
        let d2 = (p[0] - x) * (p[0] - x) + (p[2] - z) * (p[2] - z);
        if d2 < best_d2 {
            best_d2 = d2;
            best_s = s;
        }
        s += coarse_step;
    }
    for &step in &[1.0_f64, 0.25_f64] {
        let mut local = best_s;
        let mut local_best = best_d2;
        for _ in 0..32 {
            for offset in [-step, step] {
                let candidate = if closed {
                    (local + offset).rem_euclid(length)
                } else {
                    (local + offset).clamp(0.0, length)
                };
                let p = course.position_at(candidate);
                let d2 = (p[0] - x) * (p[0] - x) + (p[2] - z) * (p[2] - z);
                if d2 < local_best {
                    local_best = d2;
                    local = candidate;
                }
            }
            if (local - best_s).abs() < step * 0.25 {
                break;
            }
            best_s = local;
            best_d2 = local_best;
        }
    }
    best_s
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use pp_theme::Theme;
    use pp_world::GalleryMound;

    use super::*;
    use crate::terrain::closed_course_field;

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

    #[test]
    fn road_earth_reports_terrain_on_carriageway() {
        let course = line_course(120.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(&course, &raw, &theme);
        let at = course.position_at(40.0);
        field.set_gallery_mounds(vec![GalleryMound {
            x: at[0],
            z: at[2],
            dir_x: 0.0,
            dir_z: -1.0,
            base_y: at[1],
            slope_y: 0.0,
            half_length_m: 18.0,
            cliff_side: 0,
            peak_height_m: 12.0,
            portals: None,
        }]);
        let findings = check_road_earth(&course, &field);
        assert!(
            findings
                .iter()
                .any(|f| f.rule == "road-earth" && f.distance_m.is_some()),
            "expected road-earth finding: {findings:?}"
        );
    }

    #[test]
    fn road_earth_clear_on_flat_line() {
        let course = line_course(80.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let findings = check_road_earth(&course, &field);
        assert!(
            findings.iter().all(|f| f.severity != Severity::Error),
            "unexpected occupancy errors: {findings:?}"
        );
    }

    #[test]
    fn road_model_flags_overlap_on_centreline() {
        let course = line_course(100.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let at = course.position_at(30.0);
        let site = PlacedLandmark {
            id: "hut".to_owned(),
            x: at[0],
            z: at[2],
            ground_y: at[1],
            yaw: 0.0,
            distance_m: 30.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x: at[0],
            reveal_z: at[2],
            reveal_m: 30.0,
        };
        let findings = check_road_models(&course, &field, &theme, &[site]);
        assert!(
            findings
                .iter()
                .any(|f| f.rule == "road-model" && f.message.contains("pp_hut")),
            "expected road-model: {findings:?}"
        );
    }

    #[test]
    fn road_model_ignores_landmark_scatter_footprint_disk() {
        let course = line_course(120.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let at = course.position_at(40.0);
        let tangent = course.tangent_at(40.0);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2]).sqrt();
        let (dir_x, dir_z) = if horiz > 1.0e-5 {
            (tangent[0] / horiz, tangent[2] / horiz)
        } else {
            (0.0_f32, -1.0_f32)
        };
        let right_x = -dir_z;
        let right_z = dir_x;
        let road_m = 10.5_f32;
        let site = PlacedLandmark {
            id: "shop_row".to_owned(),
            x: at[0] + right_x * road_m,
            z: at[2] + right_z * road_m,
            ground_y: at[1],
            yaw: 0.0,
            distance_m: 40.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 14.0,
            reveal_x: at[0],
            reveal_z: at[2],
            reveal_m: 40.0,
        };
        let findings = check_road_models(&course, &field, &theme, &[site]);
        assert!(
            findings.iter().all(|f| f.rule != "road-model"),
            "shop_row props should stay off the carriageway: {findings:?}"
        );
    }

    #[test]
    fn road_model_prop_on_centreline_fails() {
        let course = line_course(80.0);
        let theme = Theme::builtin();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let field = closed_course_field(&course, &raw, &theme);
        let at = course.position_at(20.0);
        let site = PlacedLandmark {
            id: "shed_test".to_owned(),
            x: at[0],
            z: at[2],
            ground_y: at[1],
            yaw: 0.0,
            distance_m: 20.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 50.0,
            reveal_x: at[0],
            reveal_z: at[2],
            reveal_m: 20.0,
        };
        let findings = check_road_models(&course, &field, &theme, &[site]);
        assert!(
            findings.iter().any(|f| f.rule == "road-model"),
            "fallback probe on the centreline should fail: {findings:?}"
        );
        assert!(
            !findings.iter().any(|f| f.message.contains("footprint≈50")),
            "must not use the scatter keep-out disk: {findings:?}"
        );
    }

    #[test]
    fn cinder_corkscrew_coil_sides_bridges_river_and_tunnel_are_coherent() {
        let course = Course::from_str(include_str!(
            "../../../godot/routes/cinder_corkscrew/route.json"
        ))
        .expect("cinder corkscrew route");
        let theme = Theme::parse(include_str!("../../../godot/themes/volcanic.json"))
            .expect("volcanic theme");
        let (field, placed) = prepare_field(&course, &theme).expect("field");

        assert!(
            lint_road_occupancy(&course).is_empty(),
            "cinder_corkscrew should have zero road occupancy errors"
        );

        // Roadside landmarks must stay readable near saddle level (never hidden +15..20 m atop cliffs).
        for site in &placed {
            if site.id == "cinder_cone" {
                continue;
            }
            let rp = course.position_at(site.distance_m);
            let dy = site.ground_y - rp[1];
            assert!(
                (-7.0..=7.0).contains(&dy),
                "landmark {} @ {:.1} m should sit near saddle level (dy={dy:+.1} m)",
                site.id,
                site.distance_m
            );
        }

        // Corkscrew coil: cone flank rises on rider-right, outer valley opens on rider-left.
        for d in [2_500.0_f64, 3_050.0, 3_550.0] {
            let p = course.position_at(d);
            let t = course.tangent_at(d);
            let h = t[0].hypot(t[2]).max(1.0e-5);
            let rx = -t[2] / h;
            let rz = t[0] / h;
            let y_right = field.height(p[0] + rx * 20.0, p[2] + rz * 20.0);
            let y_left = field.height(p[0] - rx * 20.0, p[2] - rz * 20.0);
            assert!(
                y_right > y_left + 8.0,
                "coil @ {d:.0} m should have cone cliff on rider-right ({y_right:.1}) > open left ({y_left:.1})"
            );
        }

        // Flank descent: volcanic flank rises on rider-left, cinder plain opens on rider-right.
        for d in [4_600.0_f64, 5_300.0, 5_550.0] {
            let p = course.position_at(d);
            let t = course.tangent_at(d);
            let h = t[0].hypot(t[2]).max(1.0e-5);
            let rx = -t[2] / h;
            let rz = t[0] / h;
            let y_left = field.height(p[0] - rx * 21.0, p[2] - rz * 21.0);
            let y_right = field.height(p[0] + rx * 21.0, p[2] + rz * 21.0);
            assert!(
                y_left > y_right + 8.0,
                "flank descent @ {d:.0} m should have flank on rider-left ({y_left:.1}) > open right ({y_right:.1})"
            );
        }

        // Resolved river stays monotonically non-increasing and stays close under both bridges.
        let resolved = field.resolved_rivers();
        assert_eq!(resolved.len(), 1);
        let wash = &resolved[0];
        for pair in wash.points.windows(2) {
            assert!(
                pair[1].water_y <= pair[0].water_y + 1.0e-3,
                "cinder_wash must never flow uphill: {:?} -> {:?}",
                pair[0],
                pair[1]
            );
        }
        for crossing in course.crossings() {
            let mid = course.crossing_travel_start(crossing) + crossing.length_m * 0.5;
            let p = course.position_at(mid);
            let sample = wash
                .closest_sample(p[0], p[2])
                .expect("wash under crossing");
            assert!(
                sample.lateral_distance_m <= 0.8,
                "crossing @ {mid:.1} m should centre over cinder_wash (lat={:.2} m)",
                sample.lateral_distance_m
            );
            let clearance = p[1] - sample.water_y;
            assert!(
                (1.8..=3.2).contains(&clearance),
                "crossing @ {mid:.1} m water clearance should seat pp_bridge piers (got {clearance:.2} m, road={:.2}, water={:.2})",
                p[1],
                sample.water_y
            );
        }

        // Rock tunnel has filled mountain roof and open portal doorways.
        let gallery = &course.galleries()[0];
        let mid_t = gallery.start_m + gallery.length_m * 0.5;
        let pm = course.position_at(mid_t);
        let roof_y = field.height(pm[0], pm[2]);
        assert!(
            roof_y >= pm[1] + 10.0,
            "rock-tunnel roof should rise >= 10 m above road ({roof_y:.1} vs {:.1})",
            pm[1]
        );
        for doorway_m in [
            gallery.start_m + 3.5,
            gallery.start_m + gallery.length_m - 3.5,
        ] {
            let pd = course.position_at(doorway_m);
            assert!(
                field.in_terrain_hole(pd[0], pd[2]),
                "tunnel doorway @ {doorway_m:.1} m must stay open"
            );
        }
    }
}
