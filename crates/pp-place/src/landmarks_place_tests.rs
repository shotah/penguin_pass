use super::*;

use pp_course::test_fixture::tiny_loop;

fn specs() -> Vec<LandmarkRequest> {
    vec![
        LandmarkRequest {
            id: "waterfall".into(),
            footprint_m: 16.0,
            road_m: 36.0,
            site: SiteKind::Bend,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "village".into(),
            footprint_m: 22.0,
            road_m: 55.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "cross".into(),
            footprint_m: 8.0,
            road_m: 22.0,
            site: SiteKind::Summit,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "turbines".into(),
            footprint_m: 14.0,
            road_m: 80.0,
            site: SiteKind::Crest,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "lake".into(),
            footprint_m: 20.0,
            road_m: 48.0,
            site: SiteKind::Valley,
            rarity: 1.0,
            spans_road: false,
        },
    ]
}

#[test]
fn the_same_course_places_the_same_landmarks() {
    let course = tiny_loop();
    let ground = CourseFlat(&course);
    let first = place_landmarks(&course, 7, &specs(), &ground);
    let second = place_landmarks(&course, 7, &specs(), &ground);
    assert!(!first.is_empty());
    assert_eq!(first.len(), second.len());
    for (a, b) in first.iter().zip(&second) {
        assert_eq!(a.id, b.id);
        assert!((a.x - b.x).abs() < 0.01 && (a.z - b.z).abs() < 0.01);
    }
}

#[test]
fn sites_stay_off_the_road_and_apart() {
    let course = climb_and_descent_loop();
    let ground = CourseFlat(&course);
    let table = RideTimeTable::build(&course);
    let placed = place_landmarks(&course, 7, &specs(), &ground);
    assert!(
        placed.len() >= 3,
        "expected several reveals, got {}",
        placed.len()
    );
    let pinned = course.landmarks();
    let is_pinned = |site: &PlacedLandmark| {
        pinned
            .iter()
            .any(|p| p.id == site.id && (p.distance_m - site.distance_m).abs() < 1.0)
    };
    for (index, site) in placed.iter().enumerate() {
        let road = ground.road_distance(site.x, site.z);
        assert!(road >= 12.0, "{} is {road:.1} m from the road", site.id);
        for other in placed.iter().skip(index + 1) {
            // Authored bilateral town landmarks may intentionally share a road metre.
            if is_pinned(site) && is_pinned(other) {
                continue;
            }
            let raw_m = (site.distance_m - other.distance_m).abs();
            let gap_m = raw_m.min((course.length_m() - raw_m).max(0.0));
            assert!(
                gap_m >= MIN_SPATIAL_GAP_M - 1.0,
                "{gap_m:.0} m between {} and {}",
                site.id,
                other.id
            );
            let gap_t = table.gap_s(site.distance_m, other.distance_m, course.is_closed());
            assert!(
                gap_t >= MIN_BEAT_GAP_S - 1.0,
                "{gap_t:.1} s between {} and {}",
                site.id,
                other.id
            );
        }
    }
}

#[test]
fn a_different_seed_can_change_the_set_and_the_peak_stays_put() {
    let course = tiny_loop();
    let alpine_theme = Theme::builtin();
    let desert_theme =
        Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
    let alpine = horizon_anchor(&course, &alpine_theme, 4_500.0);
    let again = horizon_anchor(&course, &alpine_theme, 4_500.0);
    let desert = horizon_anchor(&course, &desert_theme, 4_500.0);
    assert!((alpine.0 - again.0).abs() < 0.01);
    assert!((alpine.0 - desert.0).abs() > 100.0 || (alpine.1 - desert.1).abs() > 100.0);
}

#[test]
fn scatter_stays_outside_a_landmark_footprint() {
    let course = tiny_loop();
    let theme = pp_theme::Theme::builtin();
    let mut raw = Vec::new();
    let mut distance = 0.0;
    while distance < course.length_m() {
        let at = course.position_at(distance);
        raw.push([at[0], at[1], at[2]]);
        distance += 4.0;
    }
    let mut field = pp_ground::Field::new(&raw, theme.seed as i32);
    field.use_relief(theme.relief.clone(), theme.seed);
    let placed = place_landmarks(&course, theme.seed, &specs(), &field);
    assert!(!placed.is_empty());
    let sites: Vec<ScatterSite> = placed
        .iter()
        .map(|site| ScatterSite {
            x: site.x,
            z: site.z,
            footprint_m: site.footprint_m,
            reveal_x: site.reveal_x,
            reveal_z: site.reveal_z,
        })
        .collect();
    let centre = &sites[0];
    assert!(
        !keeps_scatter("tree", centre.x, centre.z, &sites),
        "a tree on the site must be rejected"
    );
    assert!(
        !keeps_scatter("rock", centre.x + 1.0, centre.z, &sites),
        "a rock inside the footprint must be rejected"
    );
    assert!(keeps_scatter(
        "tree",
        centre.x + centre.footprint_m + SCATTER_MARGIN_M + 30.0,
        centre.z + 400.0,
        &sites
    ));
    for site in &sites {
        let cx = (site.x / 128.0).floor() as i32;
        let cz = (site.z / 128.0).floor() as i32;
        for layer in &theme.scatter {
            if !matches!(layer.kind.as_str(), "tree" | "rock" | "grass") {
                continue;
            }
            for ox in -1..=1 {
                for oz in -1..=1 {
                    let planned =
                        pp_scatter::plan_chunk(theme.seed, layer, cx + ox, cz + oz, |x, z| {
                            let step = 2.0;
                            let dx = field.height(x + step, z) - field.height(x - step, z);
                            let dz = field.height(x, z + step) - field.height(x, z - step);
                            pp_scatter::Ground {
                                road_m: field.road(x, z).0,
                                height: field.height(x, z),
                                slope: ((dx * dx + dz * dz).sqrt() / (2.0 * step)).min(2.0),
                            }
                        });
                    for point in planned {
                        if !keeps_scatter(&layer.kind, point.x, point.z, &sites) {
                            continue;
                        }
                        let gap = (point.x - site.x).hypot(point.z - site.z);
                        assert!(
                            gap + 0.05 >= site.footprint_m,
                            "{} at ({:.1}, {:.1}) is {gap:.1} m inside {}",
                            layer.kind,
                            point.x,
                            point.z,
                            site.footprint_m
                        );
                    }
                }
            }
        }
    }
}

fn ahead_of(course: &Course, site: &PlacedLandmark) -> f32 {
    let at = course.position_at(site.reveal_m);
    let tangent = course.tangent_at(site.reveal_m);
    let dx = site.x - at[0];
    let dz = site.z - at[2];
    let len = dx.hypot(dz).max(1.0);
    let tlen = tangent[0].hypot(tangent[2]).max(0.001);
    (dx / len) * (tangent[0] / tlen) + (dz / len) * (tangent[2] / tlen)
}

#[test]
fn a_vista_is_ahead_of_the_approach_and_a_roadside_is_close() {
    let course = Course::penguin_pass();
    let requests = vec![
        LandmarkRequest {
            id: "statue".into(),
            footprint_m: 6.0,
            road_m: 70.0,
            site: SiteKind::Vista,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "meadow".into(),
            footprint_m: 10.0,
            road_m: 16.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "bridge".into(),
            footprint_m: 6.0,
            road_m: 8.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: true,
        },
    ];
    let ground = CourseFlat(&course);
    let placed = place_landmarks(&course, 3, &requests, &ground);
    let vista = placed
        .iter()
        .find(|site| site.id == "statue")
        .expect("vista");
    let dot = ahead_of(&course, vista);
    assert!(dot > 0.90, "vista sits {dot:.2} off the forward view");
    assert!(ground.road_distance(vista.x, vista.z) >= 12.0);
    let side = placed
        .iter()
        .find(|site| site.id == "meadow")
        .expect("roadside");
    let gap = ground.road_distance(side.x, side.z);
    assert!(
        (13.0..30.0).contains(&gap),
        "roadside is {gap:.1} m from the road"
    );
    assert!(
        ahead_of(&course, side) > 0.80,
        "roadside is outside the forward view"
    );
    let bridge = placed
        .iter()
        .find(|site| site.id == "bridge")
        .expect("bridge");
    assert!(ground.road_distance(bridge.x, bridge.z) < 8.0);
    assert!(bridge.distance_m >= 700.0);
}

#[test]
fn a_ten_kilometre_mountain_gets_a_site_every_few_hundred_metres() {
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
    let spec = RouteSpec::new(
        "mountain",
        11,
        10_000.0,
        Terrain::Preset(TerrainPreset::Mountain),
    );
    let course = generate(&spec).expect("mountain").course().clone();
    let mut requests = Vec::new();
    for (index, kind) in [
        SiteKind::Vista,
        SiteKind::Roadside,
        SiteKind::Crest,
        SiteKind::Vista,
        SiteKind::Roadside,
        SiteKind::Straight,
        SiteKind::Roadside,
        SiteKind::Crest,
    ]
    .into_iter()
    .enumerate()
    {
        requests.push(LandmarkRequest {
            id: format!("kind{index}"),
            footprint_m: 8.0,
            road_m: if kind == SiteKind::Roadside {
                16.0
            } else {
                24.0
            },
            site: kind,
            rarity: 1.0,
            spans_road: kind == SiteKind::Straight,
        });
    }
    let reference = tiny_loop();
    let placed = place_landmarks(&course, 11, &requests, &CourseFlat(&course));
    let spacing = course.length_m() / placed.len().max(1) as f64;
    let short = place_landmarks(&reference, 1, &requests, &CourseFlat(&reference));
    println!(
        "SITE_COUNTS mountain_m {:.0} placed {} every {:.0} short_m {:.0} short_placed {}",
        course.length_m(),
        placed.len(),
        spacing,
        reference.length_m(),
        short.len()
    );
    assert!(
        placed.len() >= 6,
        "mountain {:.0} m placed only {}",
        course.length_m(),
        placed.len()
    );
    assert!(spacing < 900.0, "sites are {spacing:.0} m apart");
}

struct CourseFlat<'a>(&'a Course);
impl GroundQuery for CourseFlat<'_> {
    fn height(&self, _: f32, _: f32) -> f32 {
        0.0
    }
    fn road_distance(&self, x: f32, z: f32) -> f32 {
        let mut best = f32::MAX;
        let mut distance = 0.0;
        while distance < self.0.length_m() {
            let position = self.0.position_at(distance);
            let gap = (position[0] - x).hypot(position[2] - z);
            best = best.min(gap);
            distance += 10.0;
        }
        best
    }
}

fn climb_and_descent_loop() -> Course {
    // Large closed loop (~11.4 km): 4.5 km straight (ramping into +9% climb),
    // 1.2 km flat turnaround arc, 4.5 km return straight (ramping into -9% descent),
    // 1.2 km flat turnaround arc.
    let r = 382.0_f64; // pi * 382 ≈ 1200 m half-circle
    let arc_len = std::f64::consts::PI * r;
    let straight = 4_500.0_f64;
    let ramp = 200.0_f64;
    let hold = straight - 2.0 * ramp;
    let json = format!(
        r#"{{
                "name": "Climb Descent Test",
                "landmarks": [
                    {{"id": "hut", "distance_m": 6000.0, "side": "left"}}
                ],
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}},
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}}
                ],
                "grade": [
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 9.0}},
                    {{"type": "hold", "length_m": {hold}, "grade_pct": 9.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {arc_len}, "grade_pct": 0.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": -9.0}},
                    {{"type": "hold", "length_m": {hold}, "grade_pct": -9.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {arc_len}, "grade_pct": 0.0}}
                ]
            }}"#,
        pi = std::f64::consts::PI
    );
    json.parse().expect("valid climb+descent loop")
}

#[test]
fn steep_climbs_space_landmarks_closer_in_meters_than_fast_descents() {
    let course = climb_and_descent_loop();
    let ground = CourseFlat(&course);
    let requests = vec![
        LandmarkRequest {
            id: "meadow".into(),
            footprint_m: 10.0,
            road_m: 18.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "sign".into(),
            footprint_m: 4.0,
            road_m: 14.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "camp".into(),
            footprint_m: 10.0,
            road_m: 16.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "mill".into(),
            footprint_m: 12.0,
            road_m: 24.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "herd".into(),
            footprint_m: 14.0,
            road_m: 22.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "hut".into(),
            footprint_m: 8.0,
            road_m: 18.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
    ];
    let placed = place_landmarks(&course, 13, &requests, &ground);
    let climb_sites: Vec<f64> = placed
        .iter()
        .filter(|s| s.distance_m >= 200.0 && s.distance_m <= 4_300.0)
        .map(|s| s.distance_m)
        .collect();
    let descent_start = 4_500.0 + std::f64::consts::PI * 382.0;
    let descent_sites: Vec<f64> = placed
        .iter()
        .filter(|s| {
            s.distance_m >= descent_start + 200.0 && s.distance_m <= descent_start + 4_300.0
        })
        .map(|s| s.distance_m)
        .collect();

    assert!(
        climb_sites.len() >= 6,
        "expected dense beats on 9% climb, got {}",
        climb_sites.len()
    );
    assert!(
        !descent_sites.is_empty(),
        "expected at least one beat on -9% descent"
    );
    let span_m = 4_100.0_f64;
    let climb_gap_m = span_m / climb_sites.len() as f64;
    let descent_gap_m = span_m / descent_sites.len() as f64;
    assert!(
        climb_gap_m * 2.0 < descent_gap_m,
        "climb spacing ({climb_gap_m:.0} m, {} sites) should be far tighter than descent spacing ({descent_gap_m:.0} m, {} sites)",
        climb_sites.len(),
        descent_sites.len()
    );
}

#[test]
fn long_course_caps_total_and_large_footprint_repeats() {
    let course = Course::penguin_pass();
    let requests = vec![
        LandmarkRequest {
            id: "village".into(),
            footprint_m: 42.0,
            road_m: 64.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "mill".into(),
            footprint_m: 12.0,
            road_m: 36.0,
            site: SiteKind::Valley,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "meadow".into(),
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "herd".into(),
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "sign".into(),
            footprint_m: 4.0,
            road_m: 13.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "animals".into(),
            footprint_m: 12.0,
            road_m: 26.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
    ];
    let ground = CourseFlat(&course);
    let placed = place_landmarks(&course, 7, &requests, &ground);
    let auto_count = placed.len().saturating_sub(course.landmarks().len());
    assert!(
        auto_count <= MAX_AUTO_LANDMARKS,
        "expected <= {MAX_AUTO_LANDMARKS} auto sites, got {auto_count}"
    );
    let villages = placed.iter().filter(|s| s.id == "village").count();
    assert!(
        villages <= 1,
        "large village should appear at most once, got {villages}"
    );
    for id in ["mill", "meadow", "herd", "animals"] {
        let count = placed.iter().filter(|s| s.id == id).count();
        assert!(count <= 2, "medium landmark {id} repeated {count} times");
    }
}

#[test]
fn different_seeds_vary_auto_placement_while_same_seed_is_deterministic() {
    let course = climb_and_descent_loop();
    let ground = CourseFlat(&course);
    let a1 = place_landmarks(&course, 7, &specs(), &ground);
    let a2 = place_landmarks(&course, 7, &specs(), &ground);
    let b = place_landmarks(&course, 4242, &specs(), &ground);
    assert_eq!(a1.len(), a2.len());
    for (x, y) in a1.iter().zip(&a2) {
        assert_eq!(x.id, y.id);
        assert!((x.distance_m - y.distance_m).abs() < 1.0e-6);
    }
    let differs = a1.len() != b.len()
        || a1
            .iter()
            .zip(&b)
            .any(|(x, y)| x.id != y.id || (x.distance_m - y.distance_m).abs() > 1.0);
    assert!(differs, "different seeds should vary auto-placed sites");
}

#[test]
fn zero_rarity_skips_request() {
    let course = tiny_loop();
    let requests = vec![
        LandmarkRequest {
            id: "never".into(),
            footprint_m: 10.0,
            road_m: 20.0,
            site: SiteKind::Roadside,
            rarity: 0.0,
            spans_road: false,
        },
        LandmarkRequest {
            id: "always".into(),
            footprint_m: 10.0,
            road_m: 20.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
    ];
    let placed = place_landmarks(&course, 7, &requests, &CourseFlat(&course));
    assert!(
        placed.iter().all(|s| s.id != "never"),
        "rarity 0.0 request must never be placed"
    );
    assert!(
        placed.iter().any(|s| s.id == "always"),
        "rarity 1.0 request should be placed"
    );
}

#[test]
fn pinned_landmarks_land_at_exact_distance_and_side() {
    let r = 200.0_f64;
    let arc_len = std::f64::consts::PI * r;
    let straight = 1_000.0_f64;
    let total = 2.0 * straight + 2.0 * arc_len;
    let json = format!(
        r#"{{
                "name": "Pinned Test",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}},
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}}
                ],
                "grade": [
                    {{"type": "hold", "length_m": {total}, "grade_pct": 0.0}}
                ],
                "landmarks": [
                    {{"id": "village", "distance_m": 250.0, "side": "left", "road_m": 40.0, "footprint_m": 32.0, "parallel_to_road": true}},
                    {{"id": "hut", "distance_m": 600.0, "side": "right", "road_m": 18.0, "footprint_m": 6.0, "parallel_to_road": false}},
                    {{"id": "arch", "distance_m": 850.0, "side": "span", "road_m": 0.0, "footprint_m": 8.0}},
                    {{"id": "tower", "distance_m": 1300.0, "side": "vista", "road_m": 35.0, "footprint_m": 12.0}}
                ]
            }}"#,
        pi = std::f64::consts::PI
    );
    let course: Course = json.parse().expect("pinned course");
    let ground = CourseFlat(&course);
    let placed = place_landmarks(&course, 5, &specs(), &ground);

    let village = placed
        .iter()
        .find(|s| s.id == "village" && (s.distance_m - 250.0).abs() < 0.01)
        .expect("pinned village");
    let v_at = course.position_at(250.0);
    let v_tan = course.tangent_at(250.0);
    let v_right = (-v_tan[2], v_tan[0]);
    let v_side = (village.x - v_at[0]) * v_right.0 + (village.z - v_at[2]) * v_right.1;
    assert!(
        (v_side + 40.0).abs() < 0.1,
        "left pin should sit at -40 m, got {v_side:.2}"
    );

    let hut = placed
        .iter()
        .find(|s| s.id == "hut" && (s.distance_m - 600.0).abs() < 0.01)
        .expect("pinned hut");
    let h_at = course.position_at(600.0);
    let h_tan = course.tangent_at(600.0);
    let h_right = (-h_tan[2], h_tan[0]);
    let h_side = (hut.x - h_at[0]) * h_right.0 + (hut.z - h_at[2]) * h_right.1;
    assert!(
        (h_side - 18.0).abs() < 0.1,
        "right pin should sit at +18 m, got {h_side:.2}"
    );

    let arch = placed
        .iter()
        .find(|s| s.id == "arch" && (s.distance_m - 850.0).abs() < 0.01)
        .expect("pinned arch");
    let a_at = course.position_at(850.0);
    assert!(
        (arch.x - a_at[0]).hypot(arch.z - a_at[2]) < 0.05,
        "span pin should sit on centreline"
    );

    let tower = placed
        .iter()
        .find(|s| s.id == "tower" && (s.distance_m - 1300.0).abs() < 0.01)
        .expect("pinned vista");
    assert_eq!(tower.site, SiteKind::Vista);

    // Auto-placed landmarks must respect ride-time spacing from pinned sites.
    let table = RideTimeTable::build(&course);
    for site in &placed {
        let is_pin = [250.0, 600.0, 850.0, 1300.0]
            .iter()
            .any(|d| (site.distance_m - d).abs() < 0.01);
        if is_pin {
            continue;
        }
        for pin_d in [250.0, 600.0, 850.0, 1300.0] {
            assert!(
                table.gap_s(site.distance_m, pin_d, true) >= MIN_BEAT_GAP_S - 0.5,
                "auto site {} at {:.0} m crowded pin at {pin_d:.0} m",
                site.id,
                site.distance_m
            );
        }
    }
}

#[test]
fn horizon_anchor_honors_authored_horizon_bearing_rad() {
    let radius = 150.0_f64;
    let lap_m = radius * std::f64::consts::TAU;
    let bearing = 2.45_f32;
    let json = format!(
        r#"{{
                "name": "Horizon Override",
                "horizon_bearing_rad": {bearing},
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}]
            }}"#,
        tau = std::f64::consts::TAU
    );
    let course: Course = json.parse().expect("horizon course");
    let range = 4_000.0_f32;
    let alpine_theme = Theme::builtin();
    let desert_theme =
        Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
    let alpine = horizon_anchor(&course, &alpine_theme, range);
    let desert = horizon_anchor(&course, &desert_theme, range);
    // Same override regardless of theme.
    assert!((alpine.0 - desert.0).abs() < 0.01);
    assert!((alpine.1 - desert.1).abs() < 0.01);

    // Direction from centroid matches authored bearing.
    let mut cx = 0.0_f64;
    let mut cz = 0.0_f64;
    let mut n = 0.0_f64;
    let mut d = 0.0;
    while d < course.length_m() {
        let p = course.position_at(d);
        cx += f64::from(p[0]);
        cz += f64::from(p[2]);
        n += 1.0;
        d += 40.0;
    }
    let actual = (alpine.1 - (cz / n) as f32).atan2(alpine.0 - (cx / n) as f32);
    assert!(
        (actual - bearing).abs() < 0.01,
        "expected bearing {bearing:.3}, got {actual:.3}"
    );
}
