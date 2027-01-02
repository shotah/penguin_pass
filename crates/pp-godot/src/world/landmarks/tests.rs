use super::*;
use pp_course::Course;
use pp_world::{SiteKind, place_landmarks};

fn theme_named(name: &str) -> Theme {
    Theme::from_stem(name).unwrap_or_else(|| panic!("unknown test theme {name}"))
}

#[test]
fn km0_village_children_clear_the_road_corridor() {
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let field = Field::new(&raw, 1);
    let placed = place_landmarks(
        &course,
        1,
        &requests_for_theme(&theme_named("alpine")),
        &field,
    );
    let site = placed
        .iter()
        .find(|s| s.id == "village")
        .cloned()
        .expect("km0 village");
    let checks = [
        ("house_l_front", -12.5_f32, -21.0_f32, 6.5_f32),
        ("house_r_front", 12.5, -21.0, 6.5),
        ("house_r_back", 12.5, 21.0, 6.5),
        ("church", 0.0, 32.0, 7.5),
        ("fountain", 0.0, 4.0, 2.5),
    ];
    for (name, lx, lz, radius) in checks {
        let (wx, wz) = child_world_xz(&site, lx, lz);
        assert!(
            child_clears_road(&field, wx, wz, radius),
            "{name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
            field.road_segment_distance(wx, wz)
        );
    }
    let hut = placed
        .iter()
        .find(|s| s.id == "hut")
        .cloned()
        .expect("penguin pass hut");
    assert!(
        child_clears_road(&field, hut.x, hut.z, 2.62),
        "hut at ({:.1}, {:.1}) encroaches on road (dist={:.1} m)",
        hut.x,
        hut.z,
        field.road_segment_distance(hut.x, hut.z)
    );
}

#[test]
fn urban_landmark_ids_use_snug_corridor_clearance() {
    assert_eq!(
        landmark_clearance_m("town_square", false),
        URBAN_CORRIDOR_CLEARANCE_M
    );
    assert_eq!(
        landmark_clearance_m("shop_row", false),
        URBAN_CORRIDOR_CLEARANCE_M
    );
    assert_eq!(
        landmark_clearance_m("watermill", false),
        URBAN_CORRIDOR_CLEARANCE_M
    );
    assert_eq!(
        landmark_clearance_m("village", false),
        ROAD_CORRIDOR_CLEARANCE_M
    );
    assert_eq!(
        landmark_clearance_m("bunting", true),
        ROAD_CORRIDOR_CLEARANCE_M
    );
}

#[test]
fn theme_json_landmarks_are_the_only_auto_placement_source() {
    let alpine = requests_for_theme(&theme_named("alpine"));
    assert!(alpine.iter().any(|r| r.id == "village"));
    assert!(alpine.iter().any(|r| r.id == "animals"));
    assert!(alpine.iter().any(|r| r.id == "meadow"));
    assert!(alpine.iter().any(|r| r.id == "herd"));
    assert!(alpine.iter().any(|r| r.id == "sign"));
    assert!(alpine.iter().all(|r| r.id != "tower"));
    assert!(alpine.iter().any(|r| r.id == "camp"));
    assert!(alpine.iter().any(|r| r.id == "barn"));
    assert!(alpine.iter().any(|r| r.id == "hay_barn"));
    assert!(alpine.iter().any(|r| r.id == "farmstead"));
    assert!(alpine.iter().any(|r| r.id == "hut"));

    let farmland = requests_for_theme(&theme_named("farmland"));
    let pasture = farmland
        .iter()
        .find(|r| r.id == "pasture")
        .expect("farmland pasture");
    assert!((pasture.road_m - 18.0).abs() < 0.01);
    assert!((pasture.footprint_m - 16.0).abs() < 0.01);

    let desert = requests_for_theme(&theme_named("desert"));
    assert!(desert.len() >= 5);
    assert!(desert.iter().any(|r| r.id == "arch" && r.spans_road));
    assert!(desert.iter().any(|r| r.id == "ruins"));

    let jungle = requests_for_theme(&theme_named("jungle"));
    assert_eq!(jungle.len(), 9);
    let stilt = jungle
        .iter()
        .find(|r| r.id == "jungle_stilt_village")
        .expect("jungle_stilt_village");
    assert!((stilt.road_m - 28.0).abs() < 0.01);
    assert!((stilt.footprint_m - 38.0).abs() < 0.01);
    assert!(jungle.iter().any(|r| r.id == "jungle_ruin"));
    assert!(jungle.iter().any(|r| r.id == "jungle_temple_courtyard"));
    assert!(jungle.iter().any(|r| r.id == "jungle_temple_avenue"));
    assert!(jungle.iter().all(|r| r.id != "jungle_dock"));
    assert!(jungle.iter().all(|r| r.id != "jungle_temple_sanctuary"));
    assert!(jungle.iter().any(|r| r.id == "jungle_arch" && r.spans_road));
    assert!(jungle.iter().any(|r| r.id == "jungle_lookout"));
    assert!(jungle.iter().any(|r| r.id == "jungle_shrine"));
    assert!(jungle.iter().any(|r| r.id == "jungle_waterfall"));
    assert!(jungle.iter().any(|r| r.id == "jungle_grove"));
}

#[test]
fn pinned_village_and_hut_place_from_course_landmarks() {
    let radius = 200.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let json = format!(
        r#"{{
            "name": "Penguin Pass",
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "landmarks": [
                {{"id": "village", "distance_m": 45.0, "side": "left", "road_m": 42.0, "footprint_m": 42.0, "parallel_to_road": true}},
                {{"id": "hut", "distance_m": 500.0, "side": "left", "road_m": 15.0, "footprint_m": 6.0}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("course");
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let placed = place_landmarks(&course, 1, &[], &field);
    assert!(
        placed.iter().any(|s| s.id == "village"),
        "pinned village should place from route landmarks"
    );
    assert!(
        placed.iter().any(|s| s.id == "hut"),
        "pinned hut should place from route landmarks"
    );
}

fn abandoned_clearance_checks(id: &str, seed: u64) -> Vec<(&'static str, f32, f32, f32)> {
    match id {
        "abandoned_barn" => vec![
            ("barn", -1.0, 0.0, 7.75),
            ("fence0", 8.8, -2.5, 2.0),
            ("fence1", 12.8, -2.5, 2.0),
            ("fence2", 16.8, -2.5, 2.0),
            ("dead_tree", 9.5, -3.5, 2.78),
            ("bush_a", 5.5, 4.5, 1.01),
            ("bush_b", -4.5, 5.5, 1.11),
        ],
        "abandoned_house" => vec![
            ("house", 0.0, 0.0, 6.36),
            ("well", -6.8, -2.0, 1.88),
            ("wall0", 9.8, -3.0, 3.04),
            ("wall1", 15.8, -3.0, 3.04),
            ("dead_tree", -8.0, 2.5, 2.42),
            ("bush_a", 5.5, 4.5, 1.01),
            ("bush_b", -4.5, 5.5, 1.11),
        ],
        "abandoned_wooden_house" => vec![
            ("cabin", -2.0, 0.0, 6.24),
            ("shed", 7.5, 2.5, 3.96),
            ("well", 3.8, -2.5, 1.88),
            ("fence0", -14.5, -2.5, 2.0),
            ("fence1", -10.5, -2.5, 2.0),
            ("fence2", -6.5, -2.5, 2.0),
            ("bush_a", 4.0, 6.0, 1.11),
            ("bush_b", -6.5, 5.0, 1.11),
        ],
        "abandoned_shed" => vec![
            ("shed", 0.0, 0.0, 3.96),
            ("fence0", 6.2, -1.0, 2.0),
            ("fence1", 10.2, -1.0, 2.0),
            ("bush_a", 5.5, 4.5, 1.01),
            ("bush_b", -4.5, 5.5, 1.11),
        ],
        "abandoned_farmstead" => {
            let house_r = if seed.is_multiple_of(2) { 6.36 } else { 6.24 };
            vec![
                ("barn", -7.5, 2.0, 7.75),
                ("house", 7.5, 1.5, house_r),
                ("shed", 0.5, 9.5, 3.96),
                ("well", 0.2, 0.5, 1.88),
                ("wall0", -16.5, -2.5, 3.04),
                ("wall1", -10.5, -2.5, 3.04),
                ("fence0", 14.5, -2.0, 2.0),
                ("fence1", 18.5, -2.0, 2.0),
                ("dead_tree", 11.0, -4.0, 2.78),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ]
        }
        _ => vec![],
    }
}

#[test]
fn lonely_road_abandoned_landmarks_clear_the_road_corridor() {
    let course = Course::lonely_road();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let field = Field::new(&raw, 1);
    let placed = place_landmarks(&course, 1, &[], &field);
    let pinned_abandoned = course
        .landmarks()
        .iter()
        .filter(|pin| pin.id.starts_with("abandoned_"))
        .count();
    assert!(
        pinned_abandoned > 0,
        "lonely road should pin abandoned landmarks"
    );
    let abandoned: Vec<_> = placed
        .iter()
        .filter(|s| s.id.starts_with("abandoned_"))
        .collect();
    assert_eq!(
        abandoned.len(),
        pinned_abandoned,
        "every pinned abandoned landmark should place"
    );
    for site in abandoned {
        let seed = site_seed(site);
        let checks = abandoned_clearance_checks(&site.id, seed);
        assert!(
            !checks.is_empty(),
            "missing clearance checks for {}",
            site.id
        );
        for (name, lx, lz, radius) in checks {
            let (wx, wz) = child_world_xz(site, lx, lz);
            assert!(
                child_clears_road(&field, wx, wz, radius),
                "{} {name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
                site.id,
                field.road_segment_distance(wx, wz)
            );
        }
    }
}

#[test]
fn world_to_site_local_xz_round_trips_child_world_xz() {
    let site = PlacedLandmark {
        id: "shop_row".to_owned(),
        x: 120.5,
        z: -42.25,
        ground_y: 12.0,
        yaw: 1.13,
        distance_m: 300.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 11.0,
        reveal_x: 100.0,
        reveal_z: -20.0,
        reveal_m: 260.0,
    };
    let (wx, wz) = child_world_xz(&site, -9.5, 4.2);
    let (lx, lz) = world_to_site_local_xz(&site, wx, wz);
    assert!((lx - (-9.5)).abs() < 1.0e-4, "lx={lx}");
    assert!((lz - 4.2).abs() < 1.0e-4, "lz={lz}");
}

#[test]
fn nearest_river_bank_and_connecting_road_work_on_river_course() {
    use pp_course::{CourseRiver, RiverPoint};
    let raw: Vec<[f32; 3]> = (0..=40)
        .map(|i| [0.0_f32, 0.0, -(i as f32) * 4.0])
        .collect();
    let mut field = Field::new(&raw, 0);
    field.set_rivers(vec![CourseRiver {
        id: "brook".to_owned(),
        width_m: 12.0,
        depth_m: 2.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 24.0,
                z: 0.0,
                water_y: -1.5,
            },
            RiverPoint {
                x: 24.0,
                z: -160.0,
                water_y: -2.5,
            },
        ],
    }]);

    let bank = nearest_river_bank(&field, 14.0, -80.0, 60.0).expect("river bank");
    assert!((bank.center_x - 24.0).abs() < 1.0e-3);
    assert!((bank.center_z - (-80.0)).abs() < 1.0e-3);
    assert!((bank.water_y - (-2.0)).abs() < 1.0e-3);
    assert!(
        bank.to_site_x < -0.99,
        "normal should point toward site (-X)"
    );

    let site = PlacedLandmark {
        id: "river_dock".to_owned(),
        x: 14.0,
        z: -80.0,
        ground_y: 0.0,
        yaw: std::f32::consts::FRAC_PI_2,
        distance_m: 80.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 10.0,
        reveal_x: 0.0,
        reveal_z: -50.0,
        reveal_m: 50.0,
    };
    let edge = road_edge_local_from(&field, &site, Vector3::ZERO, None).expect("road edge");
    let (edge_wx, edge_wz) = child_world_xz(&site, edge.x, edge.z);
    let edge_dist = field.road_segment_distance(edge_wx, edge_wz);
    assert!(
        (edge_dist - CONNECTING_ROAD_EDGE_DIST_M).abs() < 0.1,
        "road edge dist={edge_dist:.3}"
    );
    let samples = connecting_road_samples(&field, None, &site, edge, Vector3::ZERO);
    assert!(samples.len() >= 6, "expected dense gravel lane samples");
}

#[test]
fn connecting_road_starts_at_main_road_edge_hugs_ground_and_stops_before_river() {
    use pp_course::{CourseRiver, RiverPoint};

    // Straight road along +X at z = 0, road ribbon elevation y = 10.08 m.
    let mut raw = Vec::new();
    let mut x = -60.0_f32;
    while x <= 180.0 {
        raw.push([x, 10.08, 0.0]);
        x += 2.0;
    }
    let mut field = Field::new(&raw, 3);
    field.use_relief_reach(crate::theme::Theme::builtin().relief.clone(), 3, 256.0);
    // Authored river behind the shop block at z = 25, width 10 -> edge z = 20.
    field.set_rivers(vec![CourseRiver {
        id: "back_creek".to_owned(),
        width_m: 10.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 40.0,
                z: 25.0,
                water_y: 8.0,
            },
            RiverPoint {
                x: 120.0,
                z: 25.0,
                water_y: 8.0,
            },
        ],
    }]);

    // Streetfront shop_row on right (+Z) side of road at road_m = 10.5, yaw = 0 (-Z faces road).
    let ground_y = field.height(60.0, 10.5);
    let site = PlacedLandmark {
        id: "shop_row".to_owned(),
        x: 60.0,
        z: 10.5,
        ground_y,
        yaw: 0.0,
        distance_m: 120.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 20.0,
        reveal_x: 30.0,
        reveal_z: 0.0,
        reveal_m: 90.0,
    };

    let start = road_edge_local_from(
        &field,
        &site,
        Vector3::new(23.5, 0.0, 0.0),
        Some((0.0, -1.0)),
    )
    .expect("alley road edge");
    let (start_wx, start_wz) = child_world_xz(&site, start.x, start.z);
    assert!(
        (field.road_segment_distance(start_wx, start_wz) - CONNECTING_ROAD_EDGE_DIST_M).abs() < 0.1,
        "side-alley should start flush at main road edge (~2.2 m)"
    );

    let samples =
        connecting_road_samples(&field, None, &site, start, Vector3::new(23.5, 0.0, 18.0));
    assert!(samples.len() >= 10, "expected dense alley samples");
    for sample in &samples {
        let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
        let expect_y = connecting_road_surface_y(&field, None, wx, wz) - site.ground_y;
        assert!(
            (sample.position.y - expect_y).abs() < 1.0e-4,
            "sample y {:.4} != connecting_road_surface_y {:.4}",
            sample.position.y,
            expect_y
        );
        let (main_dist, main_bed_y) = field.road(wx, wz);
        if main_dist <= 2.48 {
            let local_main_deck_y = main_bed_y + pp_ground::ROAD_BED_CLEARANCE_M;
            assert!(
                sample.position.y + site.ground_y <= local_main_deck_y - 0.045,
                "sample inside main road at dist={main_dist:.2} must sit >= 4.5 cm below main deck"
            );
        } else if main_dist >= CONNECTING_ROAD_EMERGE_END_M {
            let expect_terrain_y = field.height(wx, wz) + CONNECTING_ROAD_TERRAIN_LIFT_M;
            assert!(
                ((sample.position.y + site.ground_y) - expect_terrain_y).abs() < 1.0e-4,
                "sample past shoulder should hug field.height + 0.04"
            );
        }
        assert!(
            !field.is_in_river(wx, wz, CONNECTING_ROAD_RIVER_MARGIN_M),
            "alley sample at ({wx:.2}, {wz:.2}) entered authored river"
        );
    }

    let ribbon = connecting_road_ribbon_data(&field, None, &site, &samples, 4.0);
    assert!(!ribbon.positions.is_empty(), "expected road ribbon mesh");

    // Rural site past the 24 m exact-segment threshold (e.g. village / farmhouse at 42 m)
    // must still resolve its gradient toward the main road edge cleanly.
    let rural = PlacedLandmark {
        id: "farmhouse".to_owned(),
        x: 60.0,
        z: -42.0,
        ground_y: field.height(60.0, -42.0),
        yaw: std::f32::consts::PI,
        distance_m: 120.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 16.0,
        reveal_x: 30.0,
        reveal_z: 0.0,
        reveal_m: 90.0,
    };
    let rural_edge =
        road_edge_local_from(&field, &rural, Vector3::ZERO, None).expect("rural road edge");
    let (rwx, rwz) = child_world_xz(&rural, rural_edge.x, rural_edge.z);
    assert!(
        (field.road_segment_distance(rwx, rwz) - CONNECTING_ROAD_EDGE_DIST_M).abs() < 0.1,
        "rural driveway should start at main road edge (~2.2 m)"
    );
}

#[test]
fn connecting_road_tucks_under_main_road_deck_on_steep_grade_and_oblique_angle() {
    // Steep 10% climbing road along +X at z = 0, ribbon elevation y = 10.08 + 0.10 * x.
    let mut raw = Vec::new();
    let mut x = -60.0_f32;
    while x <= 180.0 {
        raw.push([x, 10.08 + 0.10 * x, 0.0]);
        x += 1.0;
    }
    let mut field = Field::new(&raw, 7);
    field.use_relief_reach(crate::theme::Theme::builtin().relief.clone(), 7, 256.0);
    // Raised terrace pad right beside the road so terrain rises steeply past 4.2 m.
    let pad_base = field.height(60.0, 12.0);
    field.set_pads(vec![(60.0, 12.0, 14.0, pad_base + 1.2)]);

    let site = PlacedLandmark {
        id: "farmhouse".to_owned(),
        x: 60.0,
        z: 14.0,
        ground_y: field.height(60.0, 14.0),
        yaw: 0.0,
        distance_m: 120.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 16.0,
        reveal_x: 30.0,
        reveal_z: 0.0,
        reveal_m: 90.0,
    };

    // Oblique 45° driveway starting right inside the paved road edge (z = 1.8 m, main_dist = 1.8 m)
    // and climbing out across the outer shoulder onto the raised pad.
    let start_local = Vector3::new(-4.0, 0.0, -12.2); // world (56.0, 1.8)
    let end_local = Vector3::new(6.0, 0.0, -2.2); // world (66.0, 11.8)
    let samples = connecting_road_samples(&field, None, &site, start_local, end_local);
    assert!(samples.len() >= 10, "expected dense junction samples");

    let mut saw_tucked_sample = false;
    let mut saw_emerged_sample = false;
    for sample in &samples {
        let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
        let wy = sample.position.y + site.ground_y;
        let (main_dist, main_bed_y) = field.road(wx, wz);
        let local_main_deck_y = main_bed_y + pp_ground::ROAD_BED_CLEARANCE_M;
        if main_dist <= 2.48 {
            saw_tucked_sample = true;
            assert!(
                wy <= local_main_deck_y - 0.045,
                "sample at ({wx:.2}, {wz:.2}) dist={main_dist:.2} must sit >= 4.5 cm under main deck ({wy:.4} vs {local_main_deck_y:.4})"
            );
        } else if main_dist >= CONNECTING_ROAD_EMERGE_END_M {
            saw_emerged_sample = true;
            let expect_y = field.height(wx, wz) + CONNECTING_ROAD_TERRAIN_LIFT_M;
            assert!(
                (wy - expect_y).abs() < 1.0e-4,
                "emerged sample at dist={main_dist:.2} should sit at ground+0.04 ({wy:.4} vs {expect_y:.4})"
            );
        }
    }
    assert!(
        saw_tucked_sample,
        "expected samples inside main_dist <= 2.48 m"
    );
    assert!(saw_emerged_sample, "expected samples outside 4.40 m");

    // Every vertex across all 6 cross-section columns of the 4.2 m ribbon — including
    // downhill and oblique outer edges — must stay strictly under the local main-road deck.
    let ribbon = connecting_road_ribbon_data(&field, None, &site, &samples, 4.2);
    assert!(!ribbon.positions.is_empty());
    let mut checked_inner_verts = 0usize;
    for pos in &ribbon.positions {
        let (wx, wz) = child_world_xz(&site, pos[0], pos[2]);
        let wy = pos[1] + site.ground_y;
        let (main_dist, main_bed_y) = field.road(wx, wz);
        if main_dist <= 2.48 {
            checked_inner_verts += 1;
            let local_main_deck_y = main_bed_y + pp_ground::ROAD_BED_CLEARANCE_M;
            assert!(
                wy <= local_main_deck_y - 0.045,
                "ribbon vertex at ({wx:.2}, {wz:.2}) dist={main_dist:.2} must sit >= 4.5 cm below main deck ({wy:.4} vs {local_main_deck_y:.4})"
            );
        }
    }
    assert!(
        checked_inner_verts > 0,
        "expected ribbon vertices inside main_dist <= 2.48 m"
    );
}

#[test]
fn connecting_road_clears_banked_inside_curve_asphalt_on_penguin_pass() {
    let course = Course::penguin_pass();
    let samples = crate::world::terrain::sample_centerline(&course);
    let raw: Vec<[f32; 3]> = samples
        .iter()
        .map(|s| [s.position.x, s.position.y, s.position.z])
        .collect();
    let field = crate::world::terrain::closed_course_field(&course, &raw, &Theme::builtin());

    // Find a strongly banked left-hand curve on Penguin Pass and place a driveway on its inside.
    let mut best_d = 864.0_f64;
    let mut best_bank = 0.0_f32;
    let mut d = 100.0_f64;
    while d < 3000.0 {
        let b = crate::world::bake::smoothed_road_bank_rad(&course, d);
        if b.abs() > best_bank {
            best_bank = b.abs();
            best_d = d;
        }
        d += 20.0;
    }
    assert!(
        best_bank > 0.04,
        "expected strongly banked curve on Penguin Pass"
    );
    let bank = crate::world::bake::smoothed_road_bank_rad(&course, best_d);
    let center = course.position_at(best_d);
    let tan = course.tangent_at(best_d);
    let h = tan[0].hypot(tan[2]).max(1.0e-5);
    let (rx, rz) = (-tan[2] / h, tan[0] / h);
    // Inside of curve: where `-lateral * sin(bank) < 0` => `lateral` has the same sign as `bank`.
    let inside_sign = if bank >= 0.0 { 1.0_f32 } else { -1.0_f32 };
    let site_x = center[0] + rx * inside_sign * 14.0;
    let site_z = center[2] + rz * inside_sign * 14.0;
    let site = PlacedLandmark {
        id: "farmhouse".to_owned(),
        x: site_x,
        z: site_z,
        ground_y: field.height(site_x, site_z),
        yaw: 0.0,
        distance_m: best_d,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 14.0,
        reveal_x: center[0],
        reveal_z: center[2],
        reveal_m: 90.0,
    };
    // Drive from inside the lowered inner asphalt edge (1.8 m from centreline) out to the site.
    let start_local = Vector3::new(-rx * inside_sign * 12.2, 0.0, -rz * inside_sign * 12.2);
    let end_local = Vector3::ZERO;
    let conn = connecting_road_samples(&field, Some(&course), &site, start_local, end_local);
    assert!(conn.len() >= 8);
    let ribbon = connecting_road_ribbon_data(&field, Some(&course), &site, &conn, 4.0);
    let mut checked = 0_usize;
    for pos in &ribbon.positions {
        let (wx, wz) = child_world_xz(&site, pos[0], pos[2]);
        let wy = pos[1] + site.ground_y;
        let (main_dist, exact_banked_y, has_bank) =
            crate::world::bake::main_road_deck_y_at(Some(&course), &field, wx, wz);
        if main_dist <= 2.55 {
            assert!(has_bank, "closed_course_field must carry exact bank data");
            checked += 1;
            assert!(
                wy <= exact_banked_y - 0.06,
                "connecting road vertex at main_dist={main_dist:.2}m must sit >= 6 cm under banked inside asphalt ({wy:.4} vs {exact_banked_y:.4})"
            );
        }
    }
    assert!(checked > 0, "expected vertices inside main_dist <= 2.55 m");
}

#[test]
fn connecting_road_and_auto_landmarks_stay_clear_of_branch_roads() {
    let radius = 260.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let json = format!(
        r#"{{
            "name": "Branch Clearance Circuit",
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "branch_roads": [
                {{
                    "at_m": 220.0,
                    "side": "left",
                    "angle_deg": 75.0,
                    "length_m": 65.0,
                    "width_m": 5.0,
                    "surface": "gravel",
                    "grade_pct": 0.0,
                    "closed_gate": false
                }},
                {{
                    "at_m": 780.0,
                    "side": "right",
                    "angle_deg": 65.0,
                    "length_m": 70.0,
                    "width_m": 5.4,
                    "surface": "smooth",
                    "grade_pct": 1.0,
                    "closed_gate": true
                }}
            ],
            "landmarks": [
                {{"id": "hay_barn", "distance_m": 500.0, "side": "right", "road_m": 20.0, "footprint_m": 12.0}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("course");
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let mut field = Field::new(&raw, 4);
    field.use_relief_reach(crate::theme::Theme::builtin().relief.clone(), 4, 128.0);
    field.set_branch_roads(&course);
    assert_eq!(field.branch_roads().len(), 2);

    // 1. Connecting road polyline crossing a branch road stops cleanly before < 3.5 m.
    let spur = &field.branch_roads()[0];
    let mid = spur.sample_at(24.0);
    let [rx, rz] = mid.right_xz;
    let site = PlacedLandmark {
        id: "farmhouse".to_owned(),
        x: mid.position[0] - rx * 18.0,
        z: mid.position[2] - rz * 18.0,
        ground_y: field.height(mid.position[0] - rx * 18.0, mid.position[2] - rz * 18.0),
        yaw: 0.0,
        distance_m: 220.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 16.0,
        reveal_x: 0.0,
        reveal_z: 0.0,
        reveal_m: 180.0,
    };
    let end_local = Vector3::new(rx * 36.0, 0.0, rz * 36.0);
    let clipped = connecting_road_samples(&field, Some(&course), &site, Vector3::ZERO, end_local);
    assert!(
        clipped.len() >= 2,
        "expected connecting road to run up to branch clearance margin"
    );
    for sample in &clipped {
        let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
        let branch_dist = field.branch_road_distance(wx, wz);
        assert!(
            branch_dist >= CONNECTING_ROAD_BRANCH_MARGIN_M,
            "connecting road sample at ({wx:.2}, {wz:.2}) encroached on branch road (dist={branch_dist:.2} m)"
        );
    }
    // Individual props and paving slabs also reject points on the branch road.
    assert!(!child_clears_road(
        &field,
        mid.position[0],
        mid.position[2],
        1.5
    ));
    assert!(!paving_prop_allowed(
        &field,
        mid.position[0],
        mid.position[2]
    ));

    // 2. Auto-placed pastures/herds/landmarks stay >= footprint_m * 0.5 + 8.0 m away from branch roads.
    let placed = plan_landmarks_for_field(
        &course,
        4,
        &requests_for_theme(&theme_named("farmland")),
        &field,
    );
    assert!(
        placed.iter().any(|s| s.id == "hay_barn"),
        "pinned landmark should remain"
    );
    for site in &placed {
        if site.id == "hay_barn" || is_spanning_landmark_id(&site.id) {
            continue;
        }
        let min_clear = site.footprint_m * 0.5 + AUTO_LANDMARK_BRANCH_CLEARANCE_M;
        let dist = field.branch_road_distance(site.x, site.z);
        assert!(
            dist >= min_clear,
            "auto-placed '{}' at ({:.1}, {:.1}) too close to branch road ({dist:.2} m < {min_clear:.2} m)",
            site.id,
            site.x,
            site.z
        );
    }
}

#[test]
fn town_sidewalk_and_plaza_slabs_align_flush_with_curb_and_skip_rivers() {
    use pp_course::{CourseRiver, RiverPoint};

    let mut raw = Vec::new();
    let mut x = -60.0_f32;
    while x <= 180.0 {
        raw.push([x, 10.08, 0.0]);
        x += 2.0;
    }
    let mut field = Field::new(&raw, 3);
    field.use_relief_reach(crate::theme::Theme::builtin().relief.clone(), 3, 256.0);
    field.set_rivers(vec![CourseRiver {
        id: "town_brook".to_owned(),
        width_m: 10.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 40.0,
                z: 28.0,
                water_y: 8.0,
            },
            RiverPoint {
                x: 120.0,
                z: 28.0,
                water_y: 8.0,
            },
        ],
    }]);

    let shop_site = PlacedLandmark {
        id: "shop_row".to_owned(),
        x: 60.0,
        z: 10.5,
        ground_y: field.height(60.0, 10.5),
        yaw: 0.0,
        distance_m: 120.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 20.0,
        reveal_x: 30.0,
        reveal_z: 0.0,
        reveal_m: 90.0,
    };
    let curb_z = sidewalk_curb_local_z(&field, &shop_site).expect("shop_row curb_z");
    assert!(
        (curb_z - (-6.95)).abs() < 0.05,
        "expected curb_z ≈ -6.95 for road_m=10.5, got {curb_z:.3}"
    );
    // Sidewalk slab at local_z = curb_z + 2.75 puts front curb (-2.80 m) at road_dist ≈ 3.50 m
    // and slab centre cleanly outside the ±3.5 m carriageway.
    for lx in [-19.0_f32, -9.5, 0.0, 9.5, 19.0] {
        let (wx, wz) = child_world_xz(&shop_site, lx, curb_z + 2.75);
        assert!(
            paving_prop_allowed(&field, wx, wz),
            "sidewalk slab at lx={lx} should be allowed"
        );
        let (curb_wx, curb_wz) = child_world_xz(&shop_site, lx, curb_z + 2.75 - 2.80);
        let curb_dist = field.road_segment_distance(curb_wx, curb_wz);
        assert!(
            (curb_dist - 3.50).abs() < 0.08,
            "front curb at lx={lx} should sit at road_dist ≈ 3.50 m, got {curb_dist:.3}"
        );
    }
    // Paving slab centre on the road carriageway or inside a river must be rejected.
    assert!(!paving_prop_allowed(&field, 60.0, 2.0));
    assert!(!paving_prop_allowed(&field, 60.0, 28.0));
}

#[test]
fn water_table_rejects_terrestrial_props_and_allows_aquatic_waterline_props() {
    let raw: Vec<[f32; 3]> = (0..=40)
        .map(|i| [0.0_f32, 10.08, -(i as f32) * 4.0])
        .collect();
    let mut field = Field::new(&raw, 0);

    // Without a flat water table, every landmark prop is allowed at any elevation.
    assert!(!is_below_water_table(
        &field,
        -10.0,
        WATER_TABLE_LANDMARK_DRY_MARGIN_M
    ));
    assert!(landmark_prop_water_allowed(&field, "pp_willow_1", -10.0));
    assert!(landmark_prop_water_allowed(&field, "pp_fence", -10.0));

    let wy = -2.4_f32;
    field.set_water_table_y(Some(wy));
    let boundary = wy + WATER_TABLE_LANDMARK_DRY_MARGIN_M;

    assert!(is_below_water_table(
        &field,
        wy,
        WATER_TABLE_LANDMARK_DRY_MARGIN_M
    ));
    assert!(is_below_water_table(
        &field,
        boundary,
        WATER_TABLE_LANDMARK_DRY_MARGIN_M
    ));
    assert!(!is_below_water_table(
        &field,
        boundary + 0.05,
        WATER_TABLE_LANDMARK_DRY_MARGIN_M
    ));

    // Non-aquatic terrestrial props must not spawn at or below water_table_y + 0.45 m.
    for id in [
        "pp_willow_1",
        "pp_willow_2",
        "pp_broadleaf_1",
        "pp_fence",
        "pp_house_1",
        "pp_bench_planter",
    ] {
        assert!(
            !landmark_prop_water_allowed(&field, id, wy - 0.50),
            "{id} should be rejected underwater"
        );
        assert!(
            !landmark_prop_water_allowed(&field, id, wy),
            "{id} should be rejected at waterline"
        );
        assert!(
            !landmark_prop_water_allowed(&field, id, boundary),
            "{id} should be rejected at water_table_y + 0.45 m"
        );
        assert!(
            landmark_prop_water_allowed(&field, id, boundary + 0.05),
            "{id} should be allowed above water_table_y + 0.45 m"
        );
    }

    // Reeds grow along the shallow waterline band [wy - 0.35, wy + 0.55].
    assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy - 0.35));
    assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy));
    assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy + 0.30));
    assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy + 0.55));
    assert!(!landmark_prop_water_allowed(&field, "pp_reeds", wy - 0.80));
    assert!(!landmark_prop_water_allowed(&field, "pp_reeds", wy + 1.20));

    // Docks, watermills, and quay walls remain allowed at the waterline.
    for aquatic_id in ["pp_dock_boat", "pp_watermill", "pp_quay_wall"] {
        assert!(is_aquatic_landmark_prop(aquatic_id));
        assert!(
            landmark_prop_water_allowed(&field, aquatic_id, wy),
            "{aquatic_id} should remain allowed at waterline"
        );
        assert!(
            landmark_prop_water_allowed(&field, aquatic_id, wy - 0.25),
            "{aquatic_id} should remain allowed slightly below waterline"
        );
    }
}

#[test]
fn willow_grove_nudges_onto_dry_shoreline_and_auto_sites_skip_wet_ground() {
    use pp_course::{CourseRiver, RiverPoint};

    let raw: Vec<[f32; 3]> = (0..=40)
        .map(|i| [0.0_f32, 10.08, -(i as f32) * 4.0])
        .collect();
    let mut field = Field::new(&raw, 0);
    let wy = -2.4_f32;
    field.set_water_table_y(Some(wy));
    // River channel along x = -24 (water edges x = -32..-16), dry bank rising toward road x = 0.
    field.set_rivers(vec![CourseRiver {
        id: "valley_river".to_owned(),
        width_m: 16.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: -24.0,
                z: 0.0,
                water_y: wy,
            },
            RiverPoint {
                x: -24.0,
                z: -160.0,
                water_y: wy,
            },
        ],
    }]);

    // Willow site pinned at x = -18 (submerged inside the river bank), yaw = -PI/2 so
    // local -Z points toward the road (+X).
    let site = PlacedLandmark {
        id: "willow_grove".to_owned(),
        x: -18.0,
        z: -80.0,
        ground_y: field.height(-18.0, -80.0),
        yaw: -std::f32::consts::FRAC_PI_2,
        distance_m: 80.0,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 14.0,
        reveal_x: 0.0,
        reveal_z: -50.0,
        reveal_m: 50.0,
    };
    assert!(
        is_below_water_table(&field, site.ground_y, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
        "nominal willow site should start submerged (ground_y={:.2})",
        site.ground_y
    );

    let nudged = find_dry_willow_local(
        &field,
        &site,
        (0.0, 0.0),
        ROAD_CORRIDOR_CLEARANCE_M,
        3.0,
        &[],
    )
    .expect("willow should nudge onto nearby dry bank");
    let (wx, wz) = child_world_xz(&site, nudged.0, nudged.1);
    let gy = field.height(wx, wz);
    assert!(
        !is_below_water_table(&field, gy, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
        "nudged willow must sit strictly above water_table_y + 0.45 m (gy={gy:.2})"
    );
    assert!(
        child_clears_road_with(&field, wx, wz, ROAD_CORRIDOR_CLEARANCE_M, 3.0),
        "nudged willow must still clear the road corridor"
    );
    assert!(
        !field.is_in_river(wx, wz, 0.5),
        "nudged willow must sit outside the river channel"
    );

    // Auto-placed countryside sites reject both river centres and narrow banks whose
    // footprint probes dip into the river/water table, while allowing dry hillside sites.
    assert!(!auto_landmark_site_dry(&field, -24.0, -80.0, 15.0));
    assert!(!auto_landmark_site_dry(&field, -12.0, -80.0, 15.0));
    assert!(auto_landmark_site_dry(&field, 24.0, -80.0, 15.0));

    // When the entire terrain sits below the water table, willows skip cleanly and
    // auto-placed countryside landmarks are skipped while pinned landmarks remain.
    field.set_water_table_y(Some(50.0));
    assert!(
        find_dry_willow_local(
            &field,
            &site,
            (0.0, 0.0),
            ROAD_CORRIDOR_CLEARANCE_M,
            3.0,
            &[],
        )
        .is_none(),
        "completely submerged willow should skip instead of spawning underwater"
    );
    assert!(!auto_landmark_site_dry(&field, 24.0, -80.0, 15.0));

    let radius = 200.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let json = format!(
        r#"{{
            "name": "Flooded Valley",
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "landmarks": [
                {{"id": "river_dock", "distance_m": 120.0, "side": "left", "road_m": 16.0, "footprint_m": 12.0}},
                {{"id": "watermill", "distance_m": 320.0, "side": "right", "road_m": 16.0, "footprint_m": 14.0}},
                {{"id": "willow_grove", "distance_m": 520.0, "side": "left", "road_m": 16.0, "footprint_m": 14.0}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("course");
    let mut loop_raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        loop_raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let mut flooded_field = Field::new(&loop_raw, 1);
    flooded_field.set_water_table_y(Some(50.0));
    let placed = plan_landmarks_for_field(
        &course,
        1,
        &requests_for_theme(&theme_named("alpine")),
        &flooded_field,
    );
    assert!(
        placed.iter().any(|s| s.id == "river_dock"),
        "pinned river_dock should remain"
    );
    assert!(
        placed.iter().any(|s| s.id == "watermill"),
        "pinned watermill should remain"
    );
    assert!(
        placed.iter().any(|s| s.id == "willow_grove"),
        "pinned willow_grove should remain"
    );
    assert!(
        placed
            .iter()
            .all(|s| matches!(s.id.as_str(), "river_dock" | "watermill" | "willow_grove")),
        "no auto-placed countryside landmarks should spawn below the water table, got: {:?}",
        placed.iter().map(|s| s.id.as_str()).collect::<Vec<_>>()
    );
}

#[test]
fn river_dock_snaps_to_water_table_shoreline_when_no_river_is_nearby() {
    use pp_course::{CourseRiver, RiverPoint};

    let radius = 200.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let wy = -2.4_f32;
    let json = format!(
        r#"{{
            "name": "Lake Towpath",
            "water_table_y": {wy},
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "zones": [
                {{"id": "towpath", "start_m": 0.0, "end_m": {lap_m}, "enclosure": "open-left", "cut_side": "right"}}
            ],
            "landmarks": [
                {{"id": "river_dock", "distance_m": 200.0, "side": "left", "road_m": 18.0, "footprint_m": 12.0}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("course");
    let mut loop_raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        loop_raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let mut field = Field::new(&loop_raw, 0);
    field.set_course_zones(&course);
    let mut relief = crate::theme::Theme::builtin().relief.clone();
    relief.valley_floor_m = None;
    field.use_relief_reach(relief, 0, 128.0);
    field.set_water_table_y(course.water_table_y());

    let placed = plan_landmarks_for_field(
        &course,
        0,
        &requests_for_theme(&theme_named("alpine")),
        &field,
    );
    let site = placed
        .iter()
        .find(|s| s.id == "river_dock")
        .expect("pinned river_dock");

    // A river polyline more than 40 m away must not hijack the open-lake dock.
    field.set_rivers(vec![CourseRiver {
        id: "far_bridge_river".to_owned(),
        width_m: 14.0,
        depth_m: 2.5,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: site.x + 120.0,
                z: site.z - 20.0,
                water_y: wy,
            },
            RiverPoint {
                x: site.x + 120.0,
                z: site.z + 20.0,
                water_y: wy,
            },
        ],
    }]);
    assert!(
        nearest_river_bank(&field, site.x, site.z, RIVER_DOCK_MAX_RIVER_DIST_M).is_none(),
        "river > 40 m away should fall through to water-table shoreline snapping"
    );

    let shore = water_table_shoreline(&field, site).expect("open water-table shoreline");
    assert!((shore.water_y - wy).abs() < 1.0e-5);
    let shore_ground_y = field.height(shore.shore_x, shore.shore_z);
    assert!(
        (shore_ground_y - wy).abs() < 0.15,
        "dock should snap to water_table_y={wy:.2}, got ground_y={shore_ground_y:.3}"
    );
    let shore_road_dist = field.road_segment_distance(shore.shore_x, shore.shore_z);
    assert!(
        (WATER_TABLE_SHORE_START_M..=WATER_TABLE_SHORE_END_M).contains(&shore_road_dist),
        "shoreline road_dist={shore_road_dist:.2} outside 8..=75 m probe band"
    );

    // `pp_dock_boat` juts waterward along glTF `-Z`: (-sin(yaw), -cos(yaw)) must point
    // straight along the site's outward side vector (sin(site.yaw), cos(site.yaw)).
    let (out_x, out_z) = site.yaw.sin_cos();
    let dock_fwd_x = -shore.dock_yaw.sin();
    let dock_fwd_z = -shore.dock_yaw.cos();
    let align = dock_fwd_x * out_x + dock_fwd_z * out_z;
    assert!(
        align > 0.999,
        "pp_dock_boat glTF -Z should point straight out over the lake (dot={align:.4})"
    );

    // Dry dock landing and gravel connecting spur stop cleanly above water_table_y + 0.25 m.
    let (lwx, lwz) = child_world_xz(site, 0.0, shore.landing_local_z);
    let landing_y = field.height(lwx, lwz);
    assert!(
        landing_y > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
        "dock landing must stay above wy + 0.25 m (landing_y={landing_y:.3})"
    );
    let landing_local = Vector3::new(0.0, 0.0, shore.landing_local_z);
    let start_local =
        road_edge_local_from(&field, site, landing_local, Some((0.0, -1.0))).expect("road edge");
    let spur = connecting_road_samples(&field, Some(&course), site, start_local, landing_local);
    assert!(spur.len() >= 2, "expected gravel spur samples to dock");
    for sample in &spur {
        let (swx, swz) = child_world_xz(site, sample.position.x, sample.position.z);
        let sy = field.height(swx, swz);
        assert!(
            sy > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
            "gravel spur sample dipped into waterline (sy={sy:.3}, wy={wy:.2})"
        );
    }
    let clipped_spur = connecting_road_samples(
        &field,
        Some(&course),
        site,
        start_local,
        Vector3::new(0.0, 0.0, shore.shore_local_z + 10.0),
    );
    assert!(clipped_spur.len() >= 2);
    for sample in &clipped_spur {
        let (swx, swz) = child_world_xz(site, sample.position.x, sample.position.z);
        let sy = field.height(swx, swz);
        assert!(
            sy > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
            "clipped spur should stop before wy + 0.25 m (sy={sy:.3})"
        );
    }

    // Flanking shoreline reed probes (+/-5..12 m) land inside the valid reed waterline band.
    for along_x in [-11.5_f32, -5.4, 5.6, 11.8] {
        let flank_lz = probe_water_table_crossing_local_z(
            &field,
            site,
            wy,
            along_x,
            shore.probe_start_local_z,
            shore.probe_end_local_z,
        )
        .expect("flank shoreline");
        let (rwx, rwz) = child_world_xz(site, along_x, flank_lz);
        assert!(
            landmark_prop_water_allowed(&field, "pp_reeds", field.height(rwx, rwz)),
            "flank reeds at along_x={along_x} should sit on the waterline"
        );
    }

    // A river polyline within 40 m still takes the existing `nearest_river_bank` path.
    field.set_rivers(vec![CourseRiver {
        id: "nearby_brook".to_owned(),
        width_m: 12.0,
        depth_m: 2.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: site.x + out_x * 20.0 - out_z * 20.0,
                z: site.z + out_z * 20.0 + out_x * 20.0,
                water_y: wy,
            },
            RiverPoint {
                x: site.x + out_x * 20.0 + out_z * 20.0,
                z: site.z + out_z * 20.0 - out_x * 20.0,
                water_y: wy,
            },
        ],
    }]);
    assert!(
        nearest_river_bank(&field, site.x, site.z, RIVER_DOCK_MAX_RIVER_DIST_M).is_some(),
        "river within 40 m must keep using nearest_river_bank"
    );

    // Without a flat water table, `water_table_shoreline` returns None.
    field.set_water_table_y(None);
    assert!(water_table_shoreline(&field, site).is_none());
}

#[test]
fn desert_landmark_ids_are_all_recognized_and_classified() {
    let library = kits::kit_library();
    assert!(
        library.get("oasis_palms").is_some(),
        "oasis_palms must resolve to a kit"
    );
    for kit_id in [
        "adobe_row",
        "adobe_square",
        "mission_church",
        "sandstone_arch",
        "desert_watertower",
        "desert_windmill",
        "lookout_tower",
        "abandoned_well",
        "oasis_palms",
    ] {
        assert!(
            library.get(kit_id).is_some(),
            "kit id '{kit_id}' must load from godot/kits"
        );
    }
    assert!(library.get("unknown_placeholder_id").is_none());

    // Spanning contract matches "arch" and "bunting".
    assert!(is_spanning_landmark_id("sandstone_arch"));
    assert!(is_spanning_landmark_id("bunting"));
    assert!(is_spanning_landmark_id("arch"));
    for non_span in [
        "adobe_row",
        "adobe_square",
        "mission_church",
        "desert_watertower",
        "desert_windmill",
        "lookout_tower",
        "oasis_palms",
    ] {
        assert!(
            !is_spanning_landmark_id(non_span),
            "'{non_span}' must not span the road"
        );
    }

    // Arroyo town streetfront IDs use snug urban corridor clearance; rural desert IDs keep 7.5 m.
    for urban_id in ["adobe_row", "adobe_square", "mission_church"] {
        assert_eq!(
            landmark_clearance_m(urban_id, false),
            URBAN_CORRIDOR_CLEARANCE_M,
            "'{urban_id}' should use urban corridor clearance"
        );
    }
    for rural_id in [
        "desert_watertower",
        "desert_windmill",
        "lookout_tower",
        "oasis_palms",
    ] {
        assert_eq!(
            landmark_clearance_m(rural_id, false),
            ROAD_CORRIDOR_CLEARANCE_M,
            "'{rural_id}' should use rural road corridor clearance"
        );
    }
    assert_eq!(
        landmark_clearance_m("sandstone_arch", true),
        ROAD_CORRIDOR_CLEARANCE_M
    );
}

#[test]
fn sandstone_arch_centers_on_carriageway_and_aligns_perpendicular_to_road() {
    let radius = 200.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let q = lap_m / 4.0;
    let arch_dist = q;
    let json = format!(
        r#"{{
            "name": "Redrock Arch Test",
            "theme": "desert",
            "water_table_y": -2.4,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [
                {{"type": "smooth", "length_m": {q}, "to_grade_pct": 3.0}},
                {{"type": "smooth", "length_m": {q}, "to_grade_pct": 0.0}},
                {{"type": "smooth", "length_m": {q}, "to_grade_pct": -3.0}},
                {{"type": "smooth", "length_m": {q}, "to_grade_pct": 0.0}}
            ],
            "landmarks": [
                {{"id": "sandstone_arch", "distance_m": {arch_dist}, "side": "span", "road_m": 0.0, "footprint_m": 18.0, "parallel_to_road": false}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("desert test course");
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let mut field = Field::new(&raw, 11);
    let theme = theme_named("desert");
    field.use_relief_reach(theme.relief.clone(), theme.seed, 128.0);
    field.set_water_table_y(course.water_table_y());

    let placed = prepare(&course, &mut field, &theme);
    let site = placed
        .iter()
        .find(|s| s.id == "sandstone_arch")
        .expect("pinned sandstone_arch should be prepared");

    let pos = course.position_at(site.distance_m);
    let tangent = course.tangent_at(site.distance_m);
    let tlen = tangent[0].hypot(tangent[2]);
    let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);

    // Zero lateral offset: centered directly on the road carriageway.
    assert!(
        (site.x - pos[0]).abs() < 1.0e-4,
        "site.x={} pos.x={}",
        site.x,
        pos[0]
    );
    assert!(
        (site.z - pos[2]).abs() < 1.0e-4,
        "site.z={} pos.z={}",
        site.z,
        pos[2]
    );
    assert!(
        field.road_segment_distance(site.x, site.z) < 0.05,
        "sandstone_arch must sit dead-center on carriageway"
    );

    // Seated at exact road centerline elevation (`road_y`) so -3.80 m bedrock pillars bury cleanly.
    assert!(
        pos[1] > 1.0,
        "test course should place arch at non-zero elevation, got {}",
        pos[1]
    );
    assert!(
        (site.ground_y - pos[1]).abs() < 1.0e-4,
        "site.ground_y={} should match road_y={}",
        site.ground_y,
        pos[1]
    );

    // Arch opening runs along glTF Z (local -Z aligns with road forward tangent),
    // and pillars on local +/-X stand perpendicular across the carriageway.
    let (sin_y, cos_y) = site.yaw.sin_cos();
    let forward_dot = (-sin_y) * tx + (-cos_y) * tz;
    let span_dot = cos_y * tx + (-sin_y) * tz;
    assert!(
        forward_dot > 0.999,
        "arch glTF -Z should align with road tangent (dot={forward_dot:.4})"
    );
    assert!(
        span_dot.abs() < 1.0e-4,
        "arch pillar axis (+/-X) must be perpendicular to road (dot={span_dot:.4})"
    );

    // Both piers at local_x = +/-6.0 m sit cleanly outside the carriageway on opposite sides.
    for side_x in [-6.0_f32, 6.0_f32] {
        let (px, pz) = child_world_xz(site, side_x, 0.0);
        let dist = field.road_segment_distance(px, pz);
        assert!(
            (dist - 6.0).abs() < 0.25,
            "pier at local_x={side_x} should sit ~6.0 m off centreline, got {dist:.2} m"
        );
    }

    // No terrain pad carved across the road; >= 18 m scatter-exclusion radius clears both piers.
    assert!(site.pad.is_none());
    assert!(site.footprint_m >= 18.0);
}

#[test]
fn arroyo_town_sidewalks_and_oasis_palms_clear_road_and_stay_dry() {
    let radius = 200.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let wy = -2.4_f32;
    let json = format!(
        r#"{{
            "name": "Arroyo Oasis Test",
            "theme": "desert",
            "water_table_y": {wy},
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
            "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
            "zones": [
                {{"id": "arroyo-town", "start_m": 0.0, "end_m": 450.0, "enclosure": "village-lane", "cut_side": "none"}},
                {{"id": "oasis-shore", "start_m": 450.0, "end_m": {lap_m}, "enclosure": "open-left", "cut_side": "right"}}
            ],
            "landmarks": [
                {{"id": "adobe_row", "distance_m": 120.0, "side": "right", "road_m": 10.5, "footprint_m": 14.0, "parallel_to_road": false}},
                {{"id": "adobe_square", "distance_m": 240.0, "side": "right", "road_m": 13.0, "footprint_m": 18.0, "parallel_to_road": false}},
                {{"id": "mission_church", "distance_m": 360.0, "side": "right", "road_m": 13.5, "footprint_m": 18.0, "parallel_to_road": false}},
                {{"id": "oasis_palms", "distance_m": 700.0, "side": "left", "road_m": 16.0, "footprint_m": 14.0, "parallel_to_road": true}}
            ]
        }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("arroyo oasis test course");
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let mut field = Field::new(&raw, 11);
    field.set_course_zones(&course);
    let theme = theme_named("desert");
    field.use_relief_reach(theme.relief.clone(), theme.seed, 128.0);
    field.set_water_table_y(course.water_table_y());

    let placed = prepare(&course, &mut field, &theme);

    // Arroyo adobe_row curb aligns flush at road_dist ~3.55 m and buildings clear urban corridor.
    let adobe_row = placed
        .iter()
        .find(|s| s.id == "adobe_row")
        .expect("adobe_row");
    let curb_z = sidewalk_curb_local_z(&field, adobe_row).expect("adobe_row curb_z");
    let (swx, swz) = child_world_xz(adobe_row, 0.0, curb_z + 2.75);
    assert!(paving_prop_allowed(&field, swx, swz));
    let (bwx, bwz) = child_world_xz(adobe_row, 0.0, curb_z + 7.4);
    assert!(
        child_clears_road_with(&field, bwx, bwz, URBAN_CORRIDOR_CLEARANCE_M, 6.0),
        "adobe_cantina should clear urban corridor"
    );

    // Mission church hero sanctuary clears urban corridor.
    let mission = placed
        .iter()
        .find(|s| s.id == "mission_church")
        .expect("mission_church");
    let (mwx, mwz) = child_world_xz(mission, 0.0, 4.0);
    assert!(
        child_clears_road_with(&field, mwx, mwz, URBAN_CORRIDOR_CLEARANCE_M, 7.4),
        "mission_belltower should clear urban corridor"
    );

    // Oasis palms (parallel_to_road: true) nudge strictly onto dry shore (> wy + 0.45 m)
    // and shoreline reed probes land inside the valid waterline band.
    let palms = placed
        .iter()
        .find(|s| s.id == "oasis_palms")
        .expect("oasis_palms");
    let mut placed_palms = Vec::new();
    for local in [(-1.5_f32, -10.0_f32), (1.2, -4.2), (-2.0, 1.4)] {
        let dry = find_dry_willow_local(
            &field,
            palms,
            local,
            ROAD_CORRIDOR_CLEARANCE_M,
            3.5,
            &placed_palms,
        )
        .expect("oasis palm should resolve to dry shoreline");
        placed_palms.push(dry);
        let (pwx, pwz) = child_world_xz(palms, dry.0, dry.1);
        let py = field.height(pwx, pwz);
        assert!(
            !is_below_water_table(&field, py, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
            "oasis palm must sit strictly above water_table_y + 0.45 m (py={py:.2}, wy={wy:.2})"
        );
        assert!(
            child_clears_road_with(&field, pwx, pwz, ROAD_CORRIDOR_CLEARANCE_M, 3.5),
            "oasis palm must clear road corridor"
        );
    }

    let edge = road_edge_local_from(&field, palms, Vector3::ZERO, None).expect("road edge");
    let reed_pts =
        oasis_shoreline_reed_locals(&field, palms, (edge.x, edge.z), &[-12.0, -2.6, 2.4, 11.8]);
    assert!(
        !reed_pts.is_empty(),
        "oasis_palms should locate open water-table shoreline reed spots"
    );
    for (rlx, rlz) in reed_pts {
        let (rwx, rwz) = child_world_xz(palms, rlx, rlz);
        let ry = field.height(rwx, rwz);
        assert!(
            landmark_prop_water_allowed(&field, "pp_reeds", ry),
            "oasis shoreline reeds at ({rlx:.1}, {rlz:.1}) should sit on waterline (ry={ry:.2}, wy={wy:.2})"
        );
    }
}

#[test]
fn alpine_landmark_ids_clearance_and_pad_radius_are_registered() {
    let id = "gondola_terminal";
    let expected_clearance = ROAD_CORRIDOR_CLEARANCE_M;
    let expected_pad = 12.0_f32;
    assert!(
        kits::kit_library().get(id).is_some(),
        "gondola_terminal must load from godot/kits"
    );
    assert!(
        !is_spanning_landmark_id(id),
        "'{id}' must not span across the carriageway"
    );
    let clearance = landmark_clearance_m(id, false);
    assert_eq!(clearance, expected_clearance);
    assert!(
        clearance >= 5.5,
        "'{id}' clearance {clearance} m must be >= 5.5 m"
    );
    assert_eq!(landmark_pad_radius_m(id), Some(expected_pad));
    let library = kits::kit_library();
    for kit_id in [
        "alpine_resort_village",
        "pass_summit",
        "alpine_chapel",
        "hay_barn",
    ] {
        assert!(
            library.get(kit_id).is_some(),
            "kit id '{kit_id}' must load from godot/kits"
        );
        assert!(
            !is_spanning_landmark_id(kit_id),
            "'{kit_id}' must not span across the carriageway"
        );
        let clearance = landmark_clearance_m(kit_id, false);
        assert!(
            clearance >= 5.5,
            "'{kit_id}' clearance {clearance} m must be >= 5.5 m"
        );
        assert!(landmark_pad_radius_m(kit_id).is_some());
    }
}

#[test]
fn alpine_landmarks_prepare_pads_and_gondola_cableway_marches_uphill() {
    let json = r#"{
        "name": "Alpine Landmarks Test",
        "closed": false,
        "theme": "alpine",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 600.0}],
        "grade": [{"type": "hold", "length_m": 600.0, "grade_pct": 4.0}],
        "zones": [{
            "id": "mountain_wall",
            "start_m": 0.0,
            "end_m": 600.0,
            "cut_side": "right",
            "enclosure": "open-left"
        }],
        "landmarks": [
            {"id": "alpine_resort_village", "distance_m": 80.0, "side": "right", "road_m": 16.0, "footprint_m": 24.0, "parallel_to_road": false},
            {"id": "hay_barn", "distance_m": 180.0, "side": "right", "road_m": 18.0, "footprint_m": 12.0, "parallel_to_road": false},
            {"id": "alpine_chapel", "distance_m": 300.0, "side": "right", "road_m": 18.0, "footprint_m": 12.0, "parallel_to_road": false},
            {"id": "gondola_terminal", "distance_m": 420.0, "side": "right", "road_m": 22.0, "footprint_m": 16.0, "parallel_to_road": false},
            {"id": "pass_summit", "distance_m": 540.0, "side": "right", "road_m": 18.0, "footprint_m": 16.0, "parallel_to_road": false}
        ]
    }"#;
    let course: Course = json.parse().expect("alpine test course");
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d <= course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }
    let mut field = Field::new(&raw, 7);
    let theme = theme_named("alpine");
    field.use_relief_reach(theme.relief.clone(), theme.seed, 256.0);
    field.set_course_zones(&course);

    let placed = prepare(&course, &mut field, &theme);
    for id in [
        "alpine_resort_village",
        "hay_barn",
        "alpine_chapel",
        "gondola_terminal",
        "pass_summit",
    ] {
        let site = placed
            .iter()
            .find(|s| s.id == id)
            .unwrap_or_else(|| panic!("expected pinned '{id}' to be prepared"));
        let pad = site
            .pad
            .unwrap_or_else(|| panic!("expected level terrain pad for '{id}'"));
        assert!(
            pad.2 >= landmark_pad_radius_m(id).unwrap(),
            "pad radius {:.1} for '{id}' smaller than minimum",
            pad.2
        );
    }

    // Verify flagship lodge + shops in `alpine_resort_village` clear road centerline >= 5.5 m.
    let village = placed
        .iter()
        .find(|s| s.id == "alpine_resort_village")
        .expect("alpine_resort_village");
    for (local_x, local_z, footprint_r) in [
        (0.0_f32, 6.0_f32, 8.596_f32),
        (-13.2, 3.0, 5.293),
        (13.2, 3.0, 5.371),
    ] {
        let (wx, wz) = child_world_xz(village, local_x, local_z);
        assert!(
            child_clears_road_with(
                &field,
                wx,
                wz,
                ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M,
                footprint_r
            ),
            "alpine_resort_village building at ({local_x}, {local_z}) should stay >= 5.5 m clear of road"
        );
    }

    // Verify `gondola_terminal` aims its launch bay (`-Z`) toward 2..=3 marching pylons at ~42 m.
    let gondola = placed
        .iter()
        .find(|s| s.id == "gondola_terminal")
        .expect("gondola_terminal");
    let (station_yaw, pylons) = gondola_cableway_plan(&field, gondola);
    assert!(
        (2..=3).contains(&pylons.len()),
        "expected 2..=3 gondola pylons, got {}",
        pylons.len()
    );
    let (sin_s, cos_s) = station_yaw.sin_cos();
    // Station launch bay points along local `-Z` rotated by `station_yaw`: `(-sin_s, -cos_s)`.
    let bay_x = -sin_s;
    let bay_z = -cos_s;
    assert!(
        bay_z > 0.85,
        "gondola launch bay should point away from road (+Z), got ({bay_x:.2}, {bay_z:.2})"
    );
    for (idx, &(lx, lz, yaw)) in pylons.iter().enumerate() {
        let expected_dist = GONDOLA_PYLON_STEP_M * (idx + 1) as f32;
        let dist = lx.hypot(lz);
        assert!(
            (dist - expected_dist).abs() < 0.05,
            "pylon {idx} distance {dist:.2} m should match {expected_dist:.1} m"
        );
        let align = (lx * bay_x + lz * bay_z) / dist;
        assert!(
            align > 0.999,
            "pylon {idx} must lie straight along station launch bay (dot={align:.4})"
        );
        assert!((yaw - station_yaw).abs() < 1.0e-5);
        let (wx, wz) = child_world_xz(gondola, lx, lz);
        assert!(
            child_clears_road_with(
                &field,
                wx,
                wz,
                ROAD_CORRIDOR_CLEARANCE_M,
                GONDOLA_PYLON_FOOTPRINT_M
            ),
            "pylon {idx} must clear the road corridor"
        );
    }
}

#[test]
fn paving_slab_footprint_ground_y_covers_sloped_plaza_corners() {
    use pp_world::plan;
    use pp_world_mesh::drawn_terrain_y;

    let mut raw = Vec::new();
    let mut x = 0.0_f32;
    while x <= 400.0 {
        raw.push([x, 12.0 + x * 0.05, 0.0]);
        x += 2.0;
    }
    let mut field = Field::new(&raw, 17);
    field.use_relief_reach(crate::theme::Theme::builtin().relief.clone(), 17, 256.0);
    let ground_plan = plan(&field);
    let trail = false;
    let wx = 220.0_f32;
    let wz = 12.0_f32;
    let world_yaw = 0.42_f32;
    let scale = 1.0_f32;
    let (sin_y, cos_y) = world_yaw.sin_cos();
    let (hx, hz) = (6.0_f32, 6.0_f32);
    let sample_y =
        |x: f32, z: f32| drawn_terrain_y(&field, &ground_plan, x, z, trail).max(field.height(x, z));
    let center_y = sample_y(wx, wz);
    let grid = [-1.0_f32, -0.5, 0.0, 0.5, 1.0];
    let mut max_corner = center_y;
    for &u in &grid {
        for &v in &grid {
            let lx = u * hx * scale;
            let lz = v * hz * scale;
            let sx = wx + lx * cos_y + lz * sin_y;
            let sz = wz - lx * sin_y + lz * cos_y;
            if field.road_segment_distance(sx, sz) < 3.5 {
                continue;
            }
            max_corner = max_corner.max(sample_y(sx, sz));
        }
    }
    assert!(
        max_corner > center_y + 0.02,
        "test needs measurable slope across 12 m plaza (center={center_y:.3}, max_corner={max_corner:.3})"
    );
    let raised = paving_slab_footprint_ground_y(
        &field,
        &ground_plan,
        trail,
        "pp_plaza_slab",
        wx,
        wz,
        world_yaw,
        scale,
    );
    assert!(
        raised + 1.0e-4 >= max_corner,
        "footprint ground y {raised:.4} must cover highest corner {max_corner:.4}"
    );
    assert!(
        raised <= center_y + 0.55 + 1.0e-4,
        "footprint ground y {raised:.4} must cap at center + 0.55 ({:.4})",
        center_y + 0.55
    );
}
