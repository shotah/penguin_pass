use std::str::FromStr;

use pp_course::Course;
use pp_theme::Theme;
use pp_world::Field;

use crate::terrain::{closed_course_field, sample_centerline};

use super::{
    furniture_lateral_sides, plan_posts, plan_zone_furniture, river_favors_right,
    zone_has_barrier_on_side,
};
use crate::scenery::build_guard_rails_data;
use crate::terrain::crossing_travel_spans;
use pp_course::{CourseZone, CutSide, LandmarkSide, RoadFurniture, ZoneEnclosure};
use pp_world::{PlacedLandmark, SiteKind};

fn line_course_json(extra: &str) -> String {
    format!(
        r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
    )
}

fn field_for(course: &Course) -> Field {
    let samples = sample_centerline(course);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(course, &raw, &Theme::builtin());
    field.set_branch_roads(course);
    field
}

fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
    let v0x = b[0] - a[0];
    let v0z = b[2] - a[2];
    let v1x = c[0] - a[0];
    let v1z = c[2] - a[2];
    let denom = v0x * v1z - v1x * v0z;
    if denom.abs() < 1.0e-7 {
        return None;
    }
    let v2x = x - a[0];
    let v2z = z - a[2];
    let u = (v2x * v1z - v1x * v2z) / denom;
    let v = (v0x * v2z - v2x * v0z) / denom;
    let w = 1.0 - u - v;
    if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
        Some(a[1] * w + b[1] * u + c[1] * v)
    } else {
        None
    }
}

#[test]
fn plan_zone_furniture_places_stone_walls_and_town_lamps() {
    let json = line_course_json(
        r#",
            "zones": [
                {
                    "id": "wall_lane",
                    "start_m": 20.0,
                    "end_m": 80.0,
                    "enclosure": "village-lane",
                    "furniture": "stone-wall"
                },
                {
                    "id": "lamps",
                    "start_m": 100.0,
                    "end_m": 160.0,
                    "furniture": "town-lamps"
                }
            ]"#,
    );
    let course = Course::from_str(&json).expect("zoned course");
    let field = field_for(&course);
    let spans = crossing_travel_spans(&course);
    let furniture = plan_zone_furniture(&course, &field, &spans, &[]);
    assert!(
        furniture.iter().any(|item| item.prop_id == "pp_stone_wall"),
        "expected stone wall segments"
    );
    let lamps: Vec<_> = furniture
        .iter()
        .filter(|item| item.prop_id == "pp_street_lamp")
        .collect();
    assert!(!lamps.is_empty(), "expected street lamps");
    assert!(
        lamps.len() <= furniture.len() / 2 + 2,
        "lamps should alternate one side at a time"
    );
}

#[test]
fn plan_zone_furniture_open_right_puts_walls_on_left_only() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "balcony",
                "start_m": 30.0,
                "end_m": 90.0,
                "enclosure": "open-right",
                "furniture": "parapet"
            }]"#,
    );
    let course = Course::from_str(&json).expect("open-right zone");
    let field = field_for(&course);
    let furniture = plan_zone_furniture(&course, &field, &[], &[]);
    assert!(!furniture.is_empty());
    for piece in &furniture {
        let dist = (piece.position[0] as f64).clamp(30.0, 89.0);
        let at = course.position_at(dist);
        let tangent = course.tangent_at(dist);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / horiz;
        let right_z = tangent[0] / horiz;
        let side = (piece.position[0] - at[0]) * right_x + (piece.position[2] - at[2]) * right_z;
        assert!(
            side < 0.0,
            "parapet should sit on rider's left when open-right (side={side:.2})"
        );
    }
}

#[test]
fn plan_zone_furniture_places_snow_fence_and_snow_poles_and_skips_hazards() {
    let json = line_course_json(
        r#",
            "zones": [
                {
                    "id": "windward_ridge",
                    "start_m": 10.0,
                    "end_m": 70.0,
                    "enclosure": "open",
                    "cut_side": "left",
                    "furniture": "snow-fence"
                },
                {
                    "id": "snow_bends",
                    "start_m": 80.0,
                    "end_m": 236.0,
                    "enclosure": "open-left",
                    "furniture": "snow-poles"
                }
            ],
            "crossings": [
                {"start_m": 30.0, "length_m": 16.0, "drop_m": 6.0, "surface": "wooden-boards", "style": "stone-arch"}
            ],
            "galleries": [
                {"start_m": 154.0, "length_m": 20.0, "open_side": "right", "kind": "avalanche-gallery"}
            ],
            "branch_roads": [
                {"at_m": 206.0, "side": "left", "angle_deg": 45.0, "length_m": 40.0, "width_m": 5.0}
            ]"#,
    );
    let course = Course::from_str(&json).expect("alpine furniture course");
    let field = field_for(&course);
    let spans = crossing_travel_spans(&course);
    let furniture = plan_zone_furniture(&course, &field, &spans, &[]);

    let fences: Vec<_> = furniture
        .iter()
        .filter(|item| item.prop_id == "pp_snow_fence")
        .collect();
    let poles: Vec<_> = furniture
        .iter()
        .filter(|item| item.prop_id == "pp_snow_pole_marker")
        .collect();
    assert!(!fences.is_empty(), "expected pp_snow_fence segments");
    assert!(!poles.is_empty(), "expected pp_snow_pole_marker poles");

    // `line_course_json` runs along +X (`tx = 1, tz = 0`, so `right = (0, 1)` = +Z).
    // With `cut_side: "left"`, snow fence sits strictly single-sided up on the left (-Z)
    // uphill bank at 7.8 m offset, chains at 6.0 m intervals, keeps scale 1.0, aligns
    // local Z parallel to +X, and leans local +X outward away from the road (-Z).
    for fence in &fences {
        let x = f64::from(fence.position[0]);
        assert!(
            !(26.0..=50.0).contains(&x),
            "snow fence at x={x:.1} should skip bridge crossing span"
        );
        assert!(
            (fence.position[2] - (-7.8)).abs() < 0.05,
            "snow fence should sit on left uphill bank at z=-7.8, got {:.2}",
            fence.position[2]
        );
        assert!(
            (fence.scale - 1.0).abs() < 1.0e-5,
            "snow fence scale should remain 1.0, got {}",
            fence.scale
        );
        let (sin_y, cos_y) = fence.yaw.sin_cos();
        // Local Z = (sin_y, cos_y) parallel to road tangent (+X = (1, 0)).
        assert!(
            sin_y.abs() > 0.999 && cos_y.abs() < 1.0e-3,
            "snow fence 6m Z-tile must run parallel to road (sin={sin_y:.3}, cos={cos_y:.3})"
        );
        // Local +X = (cos_y, -sin_y) leans away from road toward -Z (left verge outward).
        assert!(
            -sin_y < -0.999,
            "snow fence local +X lean must tilt away from road (-Z), got ({cos_y:.3}, {:.3})",
            -sin_y
        );
    }
    // Adjacent uninterrupted snow fence tiles space cleanly by 6.0 m.
    assert!(
        fences
            .windows(2)
            .any(|w| (w[1].position[0] - w[0].position[0] - 6.0).abs() < 0.05),
        "expected 6.0 m snow fence tile spacing"
    );

    // With `enclosure: "open-left"`, snow poles sit strictly single-sided on the outer/valley
    // left verge (-3.95 m) at slender 0.65 scale and airy 42.0 m spacing, skipping the
    // avalanche gallery (150..178 m) and the left branch road mouth (~206 m).
    let left_poles: Vec<_> = poles.iter().filter(|p| p.position[2] < 0.0).collect();
    let right_poles: Vec<_> = poles.iter().filter(|p| p.position[2] > 0.0).collect();
    assert!(
        !left_poles.is_empty(),
        "expected left valley-verge snow poles"
    );
    assert!(
        right_poles.is_empty(),
        "open-left snow poles must stay strictly single-sided on the valley verge"
    );
    for pole in &poles {
        let x = f64::from(pole.position[0]);
        assert!(
            !(150.0..=178.0).contains(&x),
            "snow pole at x={x:.1} should skip avalanche gallery corridor"
        );
        assert!(
            (pole.position[2] - (-3.95)).abs() < 0.05,
            "snow pole should sit at -3.95 m valley verge offset, got {:.2}",
            pole.position[2]
        );
        assert!(
            (pole.scale - 0.65).abs() < 1.0e-5,
            "snow pole scale should be slender 0.65, got {}",
            pole.scale
        );
        // Local -Z reflector plaque = (-sin_y, -cos_y) faces oncoming riders (-X).
        let (sin_y, cos_y) = pole.yaw.sin_cos();
        assert!(
            -sin_y < -0.999 && cos_y.abs() < 1.0e-3,
            "snow pole reflector (-Z) should face oncoming riders (-X)"
        );
    }
    // Left branch road at 206 m clears the left-side snow pole at 206 m.
    assert!(
        !left_poles
            .iter()
            .any(|p| (p.position[0] - 206.0).abs() < 3.0),
        "left snow pole should clear branch road mouth at 206 m"
    );
    assert!(
        left_poles
            .windows(2)
            .any(|w| (w[1].position[0] - w[0].position[0] - 42.0).abs() < 0.05),
        "expected 42.0 m snow pole spacing"
    );

    // Open-right and fully open zones also place snow poles on ONE outer verge only.
    let sample_zone = |enclosure, cut_side, furniture| CourseZone {
        id: "check".to_owned(),
        start_m: 0.0,
        end_m: 100.0,
        enclosure,
        cut_side,
        furniture,
        scatter_density: 1.0,
        crowds: pp_course::CrowdDensity::Low,
        music: None,
    };
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::OpenRight,
            CutSide::Left,
            RoadFurniture::SnowPoles,
        )),
        (false, true)
    );
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::Open,
            CutSide::None,
            RoadFurniture::SnowPoles,
        )),
        (false, true)
    );
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::CanyonCut,
            CutSide::Right,
            RoadFurniture::SnowFence,
        )),
        (false, true)
    );
}

#[test]
fn river_favors_right_picks_lower_water_table_shore_when_no_river_within_30m() {
    // Distant river on the dry right hillside (> 30 m away) while cut_side "right"
    // drops the left side into the valley lake (water_table_y).
    let left_lake_json = line_course_json(
        r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 120.0, "water_y": -2.4},
                    {"x": 240.0, "z": 120.0, "water_y": -2.4}
                ]
            }]"#,
    );
    let left_course = Course::from_str(&left_lake_json).expect("left lake course");
    let left_field = field_for(&left_course);
    let at = left_course.position_at(120.0);
    let tangent = left_course.tangent_at(120.0);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let right_x = -tangent[2] / horiz;
    let right_z = tangent[0] / horiz;
    assert!(
        left_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0)
            < left_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0),
        "expected left lake shore to sit lower than right hillside"
    );
    assert!(
        !river_favors_right(&left_field, at[0], at[2], right_x, right_z),
        "quay wall should pick lower left water-table shore over distant right river"
    );

    // Mirror: cut_side "left" drops the right side into the valley lake while
    // a distant river sits on the dry left hillside.
    let right_lake_json = line_course_json(
        r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "left",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_left",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": -120.0, "water_y": -2.4},
                    {"x": 240.0, "z": -120.0, "water_y": -2.4}
                ]
            }]"#,
    );
    let right_course = Course::from_str(&right_lake_json).expect("right lake course");
    let right_field = field_for(&right_course);
    assert!(
        right_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0)
            < right_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0),
        "expected right lake shore to sit lower than left hillside"
    );
    assert!(
        river_favors_right(&right_field, at[0], at[2], right_x, right_z),
        "quay wall should pick lower right water-table shore over distant left river"
    );

    // Nearby river (<= 30 m) still takes precedence over terrain slope.
    let near_river_json = line_course_json(
        r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "near_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 22.0, "water_y": -2.4},
                    {"x": 240.0, "z": 22.0, "water_y": -2.4}
                ]
            }]"#,
    );
    let near_course = Course::from_str(&near_river_json).expect("near river course");
    let near_field = field_for(&near_course);
    assert!(
        river_favors_right(&near_field, at[0], at[2], right_x, right_z),
        "river within 30 m on the right should still favor the right side"
    );
}

#[test]
fn plan_zone_furniture_places_pp_quay_wall_facing_water() {
    // Road runs along +X (`right = (0, +1)` = +Z). Right-side lake sits at +Z;
    // left-side lake sits at -Z.
    for (cut_side, expected_side_sign) in [("left", 1.0_f32), ("right", -1.0_f32)] {
        let json = line_course_json(&format!(
            r#",
                "water_table_y": -2.4,
                "zones": [{{
                    "id": "promenade",
                    "start_m": 20.0,
                    "end_m": 100.0,
                    "cut_side": "{cut_side}",
                    "furniture": "quay-wall"
                }}]"#
        ));
        let course = Course::from_str(&json).expect("quay course");
        let field = field_for(&course);
        let furniture = plan_zone_furniture(&course, &field, &[], &[]);
        assert!(!furniture.is_empty(), "expected quay wall pieces");
        for piece in &furniture {
            assert_eq!(piece.prop_id, "pp_quay_wall");
            assert_eq!(piece.position[2].signum(), expected_side_sign);
            // Local -Z = (-sin(yaw), -cos(yaw)) must point outward toward water (`expected_side_sign` along Z).
            let (sin_y, cos_y) = piece.yaw.sin_cos();
            assert!(
                sin_y.abs() < 1.0e-3 && (-cos_y - expected_side_sign).abs() < 1.0e-3,
                "quay wall -Z water face should point toward {expected_side_sign:+.0}Z, got ({:.3}, {:.3})",
                -sin_y,
                -cos_y
            );
        }
        assert!(
            furniture
                .windows(2)
                .any(|w| (w[1].position[0] - w[0].position[0] - 8.0).abs() < 0.05),
            "expected 8.0 m quay wall spacing"
        );
    }
}

fn roadside_landmark(
    course: &Course,
    distance_m: f64,
    road_m: f32,
    footprint_m: f32,
    id: &str,
) -> PlacedLandmark {
    let at = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let right_x = -tangent[2] / horiz;
    let right_z = tangent[0] / horiz;
    PlacedLandmark {
        id: id.to_owned(),
        x: at[0] + right_x * road_m,
        z: at[2] + right_z * road_m,
        ground_y: at[1],
        yaw: 0.0,
        distance_m,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m,
        reveal_x: at[0],
        reveal_z: at[2],
        reveal_m: distance_m,
    }
}

#[test]
fn plan_zone_furniture_landmark_frontage_skips_same_side_verge() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "fence_lane",
                "start_m": 20.0,
                "end_m": 140.0,
                "enclosure": "village-lane",
                "furniture": "wood-fence"
            }]"#,
    );
    let course = Course::from_str(&json).expect("zoned line");
    let field = field_for(&course);
    let landmarks = vec![roadside_landmark(&course, 80.0, 32.0, 26.0, "farmstead")];
    let furniture = plan_zone_furniture(&course, &field, &[], &landmarks);
    let right_fence: Vec<_> = furniture
        .iter()
        .filter(|p| p.prop_id == "pp_fence" && p.position[2] > 0.0)
        .collect();
    assert!(
        right_fence
            .iter()
            .any(|p| (p.position[0] - 52.0).abs() < 1.0),
        "fence should still run before the landmark footprint along the road"
    );
    assert!(
        !right_fence
            .iter()
            .any(|p| (56.0..=104.0).contains(&f64::from(p.position[0]))),
        "wood-fence on the landmark side should skip the frontage corridor"
    );
    let left_fence: Vec<_> = furniture
        .iter()
        .filter(|p| p.prop_id == "pp_fence" && p.position[2] < 0.0)
        .collect();
    assert!(
        left_fence
            .iter()
            .any(|p| (56.0..=104.0).contains(&f64::from(p.position[0]))),
        "opposite-side fence should continue through the landmark along-track span"
    );
}

#[test]
fn plan_zone_furniture_landmark_frontage_respects_footprint_along_road() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "wall_lane",
                "start_m": 0.0,
                "end_m": 200.0,
                "enclosure": "village-lane",
                "furniture": "stone-wall"
            }]"#,
    );
    let course = Course::from_str(&json).expect("wall course");
    let field = field_for(&course);
    let landmarks = vec![roadside_landmark(&course, 100.0, 28.0, 18.0, "church")];
    let furniture = plan_zone_furniture(&course, &field, &[], &landmarks);
    let right_walls: Vec<_> = furniture
        .iter()
        .filter(|p| p.prop_id == "pp_stone_wall" && p.position[2] > 0.0)
        .collect();
    assert!(
        right_walls
            .iter()
            .any(|p| (p.position[0] - 74.0).abs() < 3.5),
        "stone wall should remain before the cleared footprint"
    );
    assert!(
        !right_walls
            .iter()
            .any(|p| (82.0..=118.0).contains(&f64::from(p.position[0]))),
        "stone wall inside footprint_m along the road should be skipped"
    );
}

#[test]
fn plan_zone_furniture_spanning_landmark_does_not_clear_zone_furniture() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "fence",
                "start_m": 10.0,
                "end_m": 90.0,
                "enclosure": "village-lane",
                "furniture": "wood-fence"
            }]"#,
    );
    let course = Course::from_str(&json).expect("fence course");
    let field = field_for(&course);
    let at = course.position_at(50.0);
    let landmarks = vec![PlacedLandmark {
        id: "sandstone_arch".to_owned(),
        x: at[0],
        z: at[2],
        ground_y: at[1],
        yaw: 0.0,
        distance_m: 50.0,
        site: SiteKind::Straight,
        pad: None,
        footprint_m: 22.0,
        reveal_x: at[0],
        reveal_z: at[2],
        reveal_m: 50.0,
    }];
    let furniture = plan_zone_furniture(&course, &field, &[], &landmarks);
    assert!(
        furniture
            .iter()
            .filter(|p| p.prop_id == "pp_fence")
            .any(|p| (48.0..=52.0).contains(&f64::from(p.position[0]))),
        "spanning landmarks must not punch a zone-furniture frontage gap"
    );
}

#[test]
fn plan_zone_furniture_parapet_uses_alpine_parapet_asset() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "balcony",
                "start_m": 30.0,
                "end_m": 90.0,
                "enclosure": "open-right",
                "furniture": "parapet"
            }]"#,
    );
    let course = Course::from_str(&json).expect("parapet zone");
    let field = field_for(&course);
    let furniture = plan_zone_furniture(&course, &field, &[], &[]);
    assert!(!furniture.is_empty());
    assert!(
        furniture.iter().all(|p| p.prop_id == "pp_alpine_parapet"),
        "parapet zones should tile pp_alpine_parapet"
    );
}

#[test]
fn pass_bollards_and_timber_rail_open_valley_edge_and_block_guardrails() {
    let sample_zone = |enclosure, furniture| CourseZone {
        id: "edge".to_owned(),
        start_m: 0.0,
        end_m: 100.0,
        enclosure,
        cut_side: CutSide::None,
        furniture,
        scatter_density: 1.0,
        crowds: pp_course::CrowdDensity::Low,
        music: None,
    };
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::OpenLeft,
            RoadFurniture::PassBollards,
        )),
        (true, false)
    );
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::OpenRight,
            RoadFurniture::TimberRail,
        )),
        (false, true)
    );
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::Open,
            RoadFurniture::PassBollards,
        )),
        (true, true)
    );
    assert_eq!(
        furniture_lateral_sides(&sample_zone(
            ZoneEnclosure::CanyonCut,
            RoadFurniture::TimberRail,
        )),
        (false, false)
    );

    let json = line_course_json(
        r#",
            "zones": [{
                "id": "open_right_bollards",
                "start_m": 0.0,
                "end_m": 240.0,
                "enclosure": "open-right",
                "furniture": "pass-bollards"
            }],
            "surfaces": [{"start_m": 0.0, "length_m": 240.0, "surface": "smooth"}]"#,
    );
    let course = Course::from_str(&json).expect("pass-bollards course");
    let field = field_for(&course);
    assert!(
        zone_has_barrier_on_side(&course, 120.0, LandmarkSide::Right),
        "pass-bollards on open-right should block the open valley edge (right)"
    );
    assert!(
        !zone_has_barrier_on_side(&course, 120.0, LandmarkSide::Left),
        "pass-bollards on open-right should not claim the enclosed side"
    );
    let furniture = plan_zone_furniture(&course, &field, &[], &[]);
    assert!(
        furniture.iter().any(|p| p.prop_id == "pp_pass_bollards"),
        "expected pass bollard tiles along the open verge"
    );

    let radius = 40.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let arc_json = format!(
        r#"{{
            "name": "Open-left bollard curve",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "zones": [{{
                "id": "open_left_bollards",
                "start_m": 0.0,
                "end_m": {lap_m},
                "enclosure": "open-left",
                "furniture": "pass-bollards"
            }}],
            "surfaces": [{{"start_m": 0.0, "length_m": {lap_m}, "surface": "smooth"}}]
        }}"#,
        radius = radius,
        tau = std::f64::consts::TAU,
        lap_m = lap_m,
    );
    let arc_course = Course::from_str(&arc_json).expect("arc pass-bollards");
    let arc_field = field_for(&arc_course);
    let bare_arc_json = format!(
        r#"{{
            "name": "Bare curve",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "surfaces": [{{"start_m": 0.0, "length_m": {lap_m}, "surface": "smooth"}}]
        }}"#,
        radius = radius,
        tau = std::f64::consts::TAU,
        lap_m = lap_m,
    );
    let bare_arc = Course::from_str(&bare_arc_json).expect("bare arc");
    let bare_field = field_for(&bare_arc);
    let blocked_posts = build_guard_rails_data(&arc_course, &arc_field)
        .iter()
        .map(|rails| rails.mesh.positions.len())
        .sum::<usize>();
    let bare_posts = build_guard_rails_data(&bare_arc, &bare_field)
        .iter()
        .map(|rails| rails.mesh.positions.len())
        .sum::<usize>();
    assert!(
        blocked_posts < bare_posts,
        "pass-bollards on open-left should suppress procedural guardrails on the protected bend side (blocked={blocked_posts} bare={bare_posts})"
    );
}

#[test]
fn pass_bollards_on_climb_roll_and_tile_endpoints_meet() {
    const GRADE_PCT: f64 = 7.8;
    const LENGTH_M: f64 = 120.0;
    const STEP_M: f64 = 4.0;
    let json = format!(
        r#"{{
            "name": "Climbing bollards",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": {LENGTH_M}}}],
            "grade": [{{"type": "hold", "length_m": {LENGTH_M}, "grade_pct": {GRADE_PCT}}}],
            "zones": [{{
                "id": "climb_bollards",
                "start_m": 8.0,
                "end_m": 80.0,
                "enclosure": "open-right",
                "furniture": "pass-bollards"
            }}],
            "surfaces": [{{"start_m": 0.0, "length_m": {LENGTH_M}, "surface": "smooth"}}]
        }}"#
    );
    let course = Course::from_str(&json).expect("climbing pass-bollards");
    let field = field_for(&course);
    let mut pieces: Vec<_> = plan_zone_furniture(&course, &field, &[], &[])
        .into_iter()
        .filter(|p| p.prop_id == "pp_pass_bollards")
        .collect();
    assert!(pieces.len() >= 3, "expected several bollard tiles");

    for piece in &pieces {
        assert!(
            piece.roll < 0.0,
            "climbing verge tiles should pitch negative roll, got {}",
            piece.roll
        );
        let expected_grade_roll = -(GRADE_PCT as f32 / 100.0).atan();
        assert!(
            (piece.roll - expected_grade_roll).abs() < 0.04,
            "roll {:.4} should track road grade (~{expected_grade_roll:.4})",
            piece.roll
        );
    }

    let half = (STEP_M * 0.5) as f32;
    let tangent = course.tangent_at(40.0);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6) as f32;
    let tx = tangent[0] as f32 / horiz;
    let tz = tangent[2] as f32 / horiz;
    pieces.sort_by(|a, b| {
        (a.position[0] * tx + a.position[2] * tz)
            .partial_cmp(&(b.position[0] * tx + b.position[2] * tz))
            .unwrap()
    });
    for pair in pieces.windows(2) {
        let a = &pair[0];
        let b = &pair[1];
        let y_fwd_a = field.height(a.position[0] + tx * half, a.position[2] + tz * half);
        let y_back_b = field.height(b.position[0] - tx * half, b.position[2] - tz * half);
        assert!(
            (y_fwd_a - y_back_b).abs() < 0.02,
            "adjacent tile chain ends should meet within 2 cm (gap {:.4} m)",
            (y_fwd_a - y_back_b).abs()
        );
    }
}

#[test]
fn wood_fence_runs_get_one_post_on_each_open_end() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "fence_lane",
                "start_m": 20.0,
                "end_m": 140.0,
                "enclosure": "village-lane",
                "furniture": "wood-fence"
            }]"#,
    );
    let course = Course::from_str(&json).expect("zoned line");
    let field = field_for(&course);
    let landmarks = vec![roadside_landmark(&course, 80.0, 32.0, 26.0, "farmstead")];
    let furniture = plan_zone_furniture(&course, &field, &[], &landmarks);
    for right in [false, true] {
        let xs = |id: &str| {
            let mut xs: Vec<f32> = furniture
                .iter()
                .filter(|p| p.prop_id == id && (p.position[2] > 0.0) == right)
                .map(|p| p.position[0])
                .collect();
            xs.sort_by(f32::total_cmp);
            xs
        };
        let tiles = xs("pp_fence");
        let caps = xs("pp_fence_post");
        // Joint posts sit on the far (+X here) end, so each run starts with a cap.
        let starts: Vec<f32> = tiles
            .iter()
            .enumerate()
            .filter(|&(i, &x)| i == 0 || x - tiles[i - 1] > 4.5)
            .map(|(_, &x)| x - 2.0)
            .collect();
        assert_eq!(starts.len(), if right { 2 } else { 1 });
        assert_eq!(caps.len(), starts.len());
        for (cap, start) in caps.iter().zip(&starts) {
            assert!(
                (cap - start).abs() < 0.05,
                "cap at {cap}, run starts at {start}"
            );
        }
    }
}

#[test]
fn paved_street_skips_zone_furniture_posts_and_blocks_both_verges() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "main_street",
                "start_m": 0.0,
                "end_m": 240.0,
                "furniture": "paved-street"
            }],
            "surfaces": [{"start_m": 0.0, "length_m": 240.0, "surface": "smooth"}]"#,
    );
    let course = Course::from_str(&json).expect("paved-street course");
    let field = field_for(&course);
    assert!(
        zone_has_barrier_on_side(&course, 120.0, LandmarkSide::Left),
        "paved-street should block automatic roadside fans on the left"
    );
    assert!(
        zone_has_barrier_on_side(&course, 120.0, LandmarkSide::Right),
        "paved-street should block automatic roadside fans on the right"
    );
    assert!(
        plan_zone_furniture(&course, &field, &[], &[]).is_empty(),
        "paved-street should not spawn automatic zone furniture"
    );
    assert!(
        plan_posts(&course, &field).is_empty(),
        "paved-street should not spawn reflector posts or milestones"
    );
}

fn horizontal_distance_xz(a: [f32; 3], b: [f32; 3]) -> f32 {
    (a[0] - b[0]).hypot(a[2] - b[2])
}

#[test]
fn baked_posts_furniture_and_guard_rails_carry_plausible_distances() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let crossing_spans = crossing_travel_spans(&course);
    let furniture = plan_zone_furniture(&course, &field, &crossing_spans, &[]);
    let posts = plan_posts(&course, &field);
    let guard_rails = build_guard_rails_data(&course, &field);
    const MAX_HORIZ_M: f32 = 12.0;

    for post in &posts {
        let at = course.position_at(post.distance_m);
        assert!(
            horizontal_distance_xz(at, post.position) < MAX_HORIZ_M,
            "post at {} m should sit near the course centerline",
            post.distance_m
        );
    }
    for piece in furniture.iter().take(40) {
        let at = course.position_at(piece.distance_m);
        assert!(
            horizontal_distance_xz(at, piece.position) < MAX_HORIZ_M + 6.0,
            "{} at {} m should sit near the course",
            piece.prop_id,
            piece.distance_m
        );
    }
    for rails in &guard_rails {
        assert!(rails.travel_start_m <= rails.travel_end_m);
        let mid = 0.5 * (rails.travel_start_m + rails.travel_end_m);
        let _ = course.position_at(mid);
    }
}
