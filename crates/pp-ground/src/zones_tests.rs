use super::*;
use pp_course::Course;
use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
use pp_theme::{Relief, Theme};

/// Shipped alpine relief without the alluvial floor — isolates cut-bias mechanics.
fn relief_without_valley_floor() -> Relief {
    let mut r = Theme::builtin().relief.clone();
    r.valley_floor_m = None;
    r
}

#[test]
fn course_zones_direct_left_right_and_canyon_relief_without_steps() {
    use std::str::FromStr;

    // Open straight road along +X (right vector is +Z, left vector is -Z):
    //   0..600 m:   cut_side = "left"  -> -Z rises, +Z drops
    //   600..1200 m: cut_side = "right" -> +Z rises, -Z drops
    //   1200..1800 m: cut_side = "both" -> both -Z and +Z rise above road
    let doc = r#"{
            "name": "Cut Zone Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1800.0}],
            "grade": [{"type": "hold", "length_m": 1800.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "balcony_left", "start_m": 0.0, "end_m": 600.0, "cut_side": "left"},
                {"id": "balcony_right", "start_m": 600.0, "end_m": 1200.0, "cut_side": "right"},
                {"id": "canyon", "start_m": 1200.0, "end_m": 1800.0, "cut_side": "both"}
            ]
        }"#;
    let course = Course::from_str(doc).expect("cut zone course");
    let mut raw = Vec::new();
    let mut d = 0.0;
    while d <= course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }

    // Calling set_course_zones BEFORE use_relief vs AFTER use_relief must agree.
    let mut before = Field::new(&raw, 7);
    before.set_course_zones(&course);
    let relief = relief_without_valley_floor();
    before.use_relief_reach(relief.clone(), 7, 512.0);

    let mut after = Field::new(&raw, 7);
    after.use_relief_reach(relief, 7, 512.0);
    after.set_course_zones(&course);

    for x in [300.0_f32, 900.0, 1500.0] {
        for z in [-80.0_f32, 0.0, 80.0] {
            assert!(
                (before.height(x, z) - after.height(x, z)).abs() < 1.0e-4,
                "before/after mismatch at ({x}, {z})"
            );
        }
    }

    // CutSide::Left at x = 300: left (-Z) rises, right (+Z) drops.
    let left_bank = after.height(300.0, -70.0);
    let right_bank = after.height(300.0, 70.0);
    assert!(
        left_bank > right_bank + 15.0,
        "CutSide::Left expected left ({left_bank:.2}) > right ({right_bank:.2}) + 15"
    );

    // CutSide::Right at x = 900: right (+Z) rises, left (-Z) drops.
    let left_bank_r = after.height(900.0, -70.0);
    let right_bank_r = after.height(900.0, 70.0);
    assert!(
        right_bank_r > left_bank_r + 15.0,
        "CutSide::Right expected right ({right_bank_r:.2}) > left ({left_bank_r:.2}) + 15"
    );

    // CutSide::Both at x = 1500: both sides rise cleanly above road datum (~ -0.14 m).
    let canyon_left = after.height(1500.0, -70.0);
    let canyon_right = after.height(1500.0, 70.0);
    assert!(
        canyon_left > 5.0 && canyon_right > 5.0,
        "CutSide::Both expected both banks > 5 m, got left {canyon_left:.2}, right {canyon_right:.2}"
    );

    // Reversed course preserves the exact physical world mountain sides.
    let rev = course.reversed();
    let mut rev_field = Field::new(&raw, 7);
    rev_field.set_course_zones(&rev);
    rev_field.use_relief_reach(relief_without_valley_floor(), 7, 512.0);
    for x in [300.0_f32, 900.0, 1500.0] {
        for z in [-70.0_f32, 70.0] {
            let fwd_h = after.height(x, z);
            let rev_h = rev_field.height(x, z);
            assert!(
                (fwd_h - rev_h).abs() < 0.25,
                "reversed physical mismatch at ({x}, {z}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
            );
        }
    }

    // Smoothness (no terrain steps) across the Left->Right (600 m) and Right->Both (1200 m)
    // transitions, plus BANK_TAN slope invariant across all zones.
    for z in [-60.0_f32, 60.0] {
        let mut prev = after.height(50.0, z);
        for step in 51..=1750 {
            let x = step as f32;
            let h = after.height(x, z);
            let jump = (h - prev).abs();
            assert!(
                jump <= 1.5,
                "terrain step of {jump:.2} m along transition at ({x}, {z})"
            );
            prev = h;
        }
    }
    for x in [300.0_f32, 600.0, 900.0, 1200.0, 1500.0] {
        let road_y = after.height_exact(x, 0.0);
        for step in 0..=20 {
            let offset = relief::FLAT_M + step as f32 * 3.0;
            let allowance = (offset - relief::FLAT_M) * relief::BANK_TAN + 0.05;
            for sign in [-1.0_f32, 1.0] {
                let h = after.height_exact(x, sign * offset);
                assert!(
                    (h - road_y).abs() <= allowance,
                    "BANK_TAN violated at ({x}, {}) delta {:.2} > {allowance:.2}",
                    sign * offset,
                    (h - road_y).abs()
                );
            }
        }
    }
}

#[test]
fn curved_road_raises_inside_mountain_spur_and_drops_outside_valley() {
    // Right-hand circular loop (radius 180 m, length ~1131 m): inside of bend
    // is toward the circle centre (+right), outside is away from the centre (-right).
    let radius = 180.0_f32;
    let steps = 566_usize;
    let mut raw = Vec::with_capacity(steps + 1);
    for i in 0..=steps {
        let theta = (i as f32 / steps as f32) * std::f32::consts::TAU;
        // Clockwise in (X east, Z north) so travel tangent turns toward +right (inward).
        let x = radius * theta.cos();
        let z = radius * theta.sin();
        raw.push([x, 100.08, z]);
    }
    let relief = relief_without_valley_floor();
    let mut field = Field::new(&raw, 7);
    field.use_relief_reach(relief.clone(), 7, 512.0);

    let mut inside_sum = 0.0_f32;
    let mut outside_sum = 0.0_f32;
    let probe_n = 24_usize;
    for i in 0..probe_n {
        let theta = (i as f32 / probe_n as f32) * std::f32::consts::TAU;
        let cos_t = theta.cos();
        let sin_t = theta.sin();
        let inside_h = field.height((radius - 60.0) * cos_t, (radius - 60.0) * sin_t);
        let outside_h = field.height((radius + 60.0) * cos_t, (radius + 60.0) * sin_t);
        inside_sum += inside_h;
        outside_sum += outside_h;
    }
    let inside_mean = inside_sum / probe_n as f32;
    let outside_mean = outside_sum / probe_n as f32;
    assert!(
        inside_mean > outside_mean + 14.0,
        "expected inside spur ({inside_mean:.2}) > outside valley ({outside_mean:.2}) + 14 m"
    );

    // Reversed sample order must lift the exact same physical interior spur.
    let mut rev_raw = raw.clone();
    rev_raw.reverse();
    let mut rev_field = Field::new(&rev_raw, 7);
    rev_field.use_relief_reach(relief, 7, 512.0);
    for i in 0..8 {
        let theta = (i as f32 / 8.0) * std::f32::consts::TAU;
        let ix = (radius - 60.0) * theta.cos();
        let iz = (radius - 60.0) * theta.sin();
        let fwd_h = field.height(ix, iz);
        let rev_h = rev_field.height(ix, iz);
        assert!(
            (fwd_h - rev_h).abs() < 0.25,
            "reversed auto curvature mismatch at ({ix:.1}, {iz:.1}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
        );
    }
}

#[test]
fn explicit_course_zone_overrides_automatic_curvature_bias() {
    use std::str::FromStr;

    // Constant right-hand arc (radius 160 m, turn +90° over ~251 m, plus entry/exit
    // straights). Automatic curvature would lift the RIGHT (inside) side; an explicit
    // CutSide::Left zone over the bend must flip it so LEFT rises higher than RIGHT!
    let doc = r#"{
            "name": "Override Bend",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 250.0},
                {"type": "arc", "radius_m": 160.0, "angle_rad": 1.57079632679},
                {"type": "line", "length_m": 250.0}
            ],
            "grade": [{"type": "hold", "length_m": 751.3274122864, "grade_pct": 0.0}],
            "zones": [
                {"id": "override_left", "start_m": 180.0, "end_m": 580.0, "cut_side": "left"}
            ]
        }"#;
    let course = Course::from_str(doc).expect("override bend course");
    let mut raw = Vec::new();
    let mut d = 0.0;
    while d <= course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 2.0;
    }

    let mid_d = 250.0 + 160.0 * std::f64::consts::FRAC_PI_4;
    let mid_p = course.position_at(mid_d);
    let mid_t = course.tangent_at(mid_d);
    let mut rx = -mid_t[2];
    let mut rz = mid_t[0];
    let span = rx.hypot(rz).max(1.0e-4);
    rx /= span;
    rz /= span;

    let left_x = mid_p[0] - rx * 65.0;
    let left_z = mid_p[2] - rz * 65.0;
    let right_x = mid_p[0] + rx * 65.0;
    let right_z = mid_p[2] + rz * 65.0;

    let relief = relief_without_valley_floor();
    // Without set_course_zones, automatic curvature raises the inside of the arc.
    let mut auto_only = Field::new(&raw, 7);
    auto_only.use_relief_reach(relief.clone(), 7, 512.0);
    let auto_left = auto_only.height(left_x, left_z);
    let auto_right = auto_only.height(right_x, right_z);

    // With set_course_zones, explicit CutSide::Left takes full priority over auto curvature.
    let mut overridden = Field::new(&raw, 7);
    overridden.set_course_zones(&course);
    overridden.use_relief_reach(relief, 7, 512.0);
    let ov_left = overridden.height(left_x, left_z);
    let ov_right = overridden.height(right_x, right_z);

    assert!(
        ov_left > ov_right + 15.0,
        "explicit CutSide::Left should raise left ({ov_left:.2}) > right ({ov_right:.2}) + 15 m (auto was left {auto_left:.2}, right {auto_right:.2})"
    );
    assert!(
        (ov_left - ov_right) > (auto_left - auto_right) + 10.0,
        "explicit override should decisively shift bias over auto curvature"
    );
}

#[test]
fn penguin_pass_and_generated_mountain_keep_bank_tan_and_no_steps_with_auto_sidehill() {
    let courses = [
        Course::penguin_pass(),
        generate(&RouteSpec::new(
            "mountain",
            11,
            10_000.0,
            Terrain::Preset(TerrainPreset::Mountain),
        ))
        .expect("mountain")
        .course()
        .clone(),
    ];
    for course in &courses {
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d < course.length_m() {
            let pos = course.position_at(d);
            raw.push([pos[0], pos[1] + 0.08, pos[2]]);
            d += 2.0;
        }
        raw.push({
            let pos = course.position_at(0.0);
            [pos[0], pos[1] + 0.08, pos[2]]
        });
        let mut field = Field::new(&raw, 7);
        field.set_course_zones(course);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        // Check BANK_TAN slope cap along the road.
        let mut d = 0.0;
        while d < course.length_m() {
            let p = course.position_at(d);
            let t = course.tangent_at(d);
            let mut rx = -t[2];
            let mut rz = t[0];
            let span = rx.hypot(rz).max(1.0e-4);
            rx /= span;
            rz /= span;
            for step in 0..=16 {
                let offset = relief::FLAT_M + step as f32 * 3.0;
                for sign in [-1.0_f32, 1.0] {
                    let x = p[0] + rx * sign * offset;
                    let z = p[2] + rz * sign * offset;
                    let h = field.height_exact(x, z);
                    let (dist, road_y, _) = field.road_inputs(x, z);
                    let allowance = (dist - relief::FLAT_M).max(0.0) * relief::BANK_TAN + 0.05;
                    assert!(
                        (h - road_y).abs() <= allowance,
                        "{} BANK_TAN violated at d={d:.0} offset={offset:.1}: delta {:.2} > {allowance:.2}",
                        course.name(),
                        (h - road_y).abs()
                    );
                }
            }
            d += 120.0;
        }

        // Check zero terrain steps along 3 transects through the course.
        let origin = course.position_at(course.length_m() * 0.25);
        for (x0, z0, dx, dz) in [
            (origin[0], origin[2], 1.0_f32, 0.0_f32),
            (origin[0], origin[2], 0.0, 1.0),
            (origin[0] - 300.0, origin[2] - 300.0, 0.7, 0.7),
        ] {
            let mut prev = field.height(x0, z0);
            for step in 1..600 {
                let x = x0 + dx * step as f32;
                let z = z0 + dz * step as f32;
                let h = field.height(x, z);
                let jump = (h - prev).abs();
                assert!(
                    jump <= 2.5,
                    "{} step of {jump:.2} m at ({x:.0}, {z:.0})",
                    course.name()
                );
                prev = h;
            }
        }
    }
}

#[test]
fn set_fjord_basin_drowns_interior_while_keeping_road_and_exterior_dry() {
    let course: Course = r#"{
            "name": "Fjord Ring Test",
            "closed": true,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "arc", "radius_m": 220.0, "angle_rad": 6.283185307179586}
            ],
            "grade": [{"type": "hold", "length_m": 1382.300767579509, "grade_pct": 0.0}]
        }"#
    .parse()
    .expect("parse test ring");
    let mut raw = Vec::new();
    let mut d = 0.0;
    while d < course.length_m() {
        let pos = course.position_at(d);
        raw.push([pos[0], pos[1] + 24.0, pos[2]]);
        d += 6.0;
    }
    let p0 = course.position_at(0.0);
    raw.push([p0[0], p0[1] + 24.0, p0[2]]);
    let mut field = Field::new(&raw, 41);
    let relief = Theme::builtin().relief;
    field.use_relief_reach(relief.clone(), 41, 600.0);
    let center_x = 0.0_f32;
    let center_z = 220.0_f32;
    let outside_x = 0.0_f32;
    let outside_z = -80.0_f32;
    let road_before = field.height(0.0, 0.0);
    let outside_before = field.height(outside_x, outside_z);
    let wy = -2.2_f32;
    field.set_water_table_y(Some(wy));
    field.set_fjord_basin(&course, wy);
    let road_after = field.height(0.0, 0.0);
    let outside_after = field.height(outside_x, outside_z);
    let center_after = field.height(center_x, center_z);
    assert!(
        (road_after - road_before).abs() < 0.05,
        "fjord basin must not alter roadbed ({road_after:.2} vs {road_before:.2})"
    );
    assert!(
        (outside_after - outside_before).abs() < 0.05,
        "fjord basin must leave exterior cliffside untouched ({outside_after:.2} vs {outside_before:.2})"
    );
    assert!(
        center_after < wy - 6.0,
        "fjord basin center must plunge cleanly below water_table_y={wy:.2}, got {center_after:.2}"
    );
}

#[test]
fn set_playa_basin_flattens_interior_while_keeping_road_and_exterior_mesa_intact() {
    let course: Course = r#"{
            "name": "Salt Playa Ring Test",
            "closed": true,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "arc", "radius_m": 220.0, "angle_rad": 6.283185307179586}
            ],
            "grade": [{"type": "hold", "length_m": 1382.300767579509, "grade_pct": 0.0}]
        }"#
    .parse()
    .expect("parse test ring");
    let mut raw = Vec::new();
    let mut d = 0.0;
    while d < course.length_m() {
        let pos = course.position_at(d);
        raw.push([pos[0], pos[1] + 12.0, pos[2]]);
        d += 6.0;
    }
    let p0 = course.position_at(0.0);
    raw.push([p0[0], p0[1] + 12.0, p0[2]]);
    let mut field = Field::new(&raw, 53);
    let relief = Theme::parse(include_str!("../../../godot/themes/desert.json"))
        .expect("desert relief")
        .relief;
    field.use_relief_reach(relief, 53, 600.0);
    let center_x = 0.0_f32;
    let center_z = 220.0_f32;
    let outside_x = 0.0_f32;
    let outside_z = -80.0_f32;
    let road_before = field.height(0.0, 0.0);
    let outside_before = field.height(outside_x, outside_z);
    let floor_y = -2.2_f32;
    field.set_playa_basin(&course, floor_y);
    assert!(field.has_playa_basin());
    let road_after = field.height(0.0, 0.0);
    let outside_after = field.height(outside_x, outside_z);
    let center_after = field.height(center_x, center_z);
    assert!(
        (road_after - road_before).abs() < 0.05,
        "playa basin must not alter roadbed ({road_after:.2} vs {road_before:.2})"
    );
    assert!(
        (outside_after - outside_before).abs() < 0.05,
        "playa basin must leave exterior mesa rim untouched ({outside_after:.2} vs {outside_before:.2})"
    );
    assert!(
        (center_after - floor_y).abs() < 0.25,
        "playa basin center must flatten onto floor_y={floor_y:.2}, got {center_after:.2}"
    );
}

#[test]
fn set_harbour_basin_drowns_interior_while_keeping_road_and_exterior_dry() {
    let course: Course = r#"{
            "name": "Harbour Basin Ring Test",
            "closed": true,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "arc", "radius_m": 220.0, "angle_rad": 6.283185307179586}
            ],
            "grade": [{"type": "hold", "length_m": 1382.300767579509, "grade_pct": 0.0}]
        }"#
    .parse()
    .expect("parse test ring");
    let mut raw = Vec::new();
    let mut d = 0.0;
    while d < course.length_m() {
        let pos = course.position_at(d);
        raw.push([pos[0], pos[1], pos[2]]);
        d += 6.0;
    }
    let p0 = course.position_at(0.0);
    raw.push([p0[0], p0[1], p0[2]]);
    let mut field = Field::new(&raw, 20);
    let relief = Theme::parse(include_str!("../../../godot/themes/harbour.json"))
        .expect("harbour relief")
        .relief;
    field.use_relief_reach(relief, 20, 600.0);
    let center_x = 0.0_f32;
    let center_z = 220.0_f32;
    let outside_x = 0.0_f32;
    let outside_z = -80.0_f32;
    let road_before = field.height(0.0, 0.0);
    let outside_before = field.height(outside_x, outside_z);
    let wy = -2.2_f32;
    field.set_water_table_y(Some(wy));
    field.set_harbour_basin(&course, wy);
    assert!(field.has_harbour_basin());
    let road_after = field.height(0.0, 0.0);
    let outside_after = field.height(outside_x, outside_z);
    let center_after = field.height(center_x, center_z);
    assert!(
        (road_after - road_before).abs() < 0.05,
        "harbour basin must not alter roadbed ({road_after:.2} vs {road_before:.2})"
    );
    assert!(
        (outside_after - outside_before).abs() < 0.05,
        "harbour basin must leave exterior quay town untouched ({outside_after:.2} vs {outside_before:.2})"
    );
    assert!(
        center_after < wy - 3.0,
        "harbour basin center must drop cleanly below water_table_y={wy:.2}, got {center_after:.2}"
    );
}
