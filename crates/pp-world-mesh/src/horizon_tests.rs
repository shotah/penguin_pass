#[test]
fn alpine_horizon_stays_strictly_outside_course_radius() {
    use super::*;
    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let theme =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
    let (cx, cz) = course_center_xz(&course);
    let bound_r = course_bounding_radius(&course, cx, cz);
    let mesh = build_horizon_mesh(&course, &field, &theme);
    assert!(!mesh.positions.is_empty());
    for pos in &mesh.positions {
        let r = (pos[0] - cx).hypot(pos[2] - cz);
        assert!(
            r >= bound_r + 480.0,
            "horizon vertex at r={r:.1} encroaches inside course radius {bound_r:.1}"
        );
    }
}

#[test]
fn mount_penguin_embeds_into_alpine_mountain_flank() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let alpine =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
    let desert =
        Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
    let desert_hero = plan_mount_penguin(&course, &field, &desert).expect("desert volcano hero");
    assert_eq!(desert_hero.hero_id, "pp_volcano_desert");
    let volcanic =
        Theme::parse(include_str!("../../../godot/themes/volcanic.json")).expect("volcanic theme");
    let volcanic_hero =
        plan_mount_penguin(&course, &field, &volcanic).expect("volcanic volcano hero");
    assert_eq!(volcanic_hero.hero_id, "pp_volcano_hero");
    let plume_origin = volcano_plume_origin_for_hero(&volcanic_hero);
    assert!(plume_origin[1] > volcanic_hero.position[1]);
    let plume = build_volcano_plume_mesh();
    assert!(
        plume.positions.len() >= 180,
        "multi-plane crossed billowing plume"
    );

    let farmland =
        Theme::parse(include_str!("../../../godot/themes/farmland.json")).expect("farmland theme");
    assert!(plan_mount_penguin(&course, &field, &farmland).is_none());

    let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
    assert_eq!(mount.hero_id, "pp_mount_penguin");
    let (cx, cz) = course_center_xz(&course);
    let bound_r = course_bounding_radius(&course, cx, cz);
    let r = (mount.position[0] - cx).hypot(mount.position[2] - cz);
    assert!(
        r >= bound_r + ALPINE_HORIZON_INNER_PAD_M,
        "mount penguin at r={r:.1} is inside horizon inner ring"
    );
    // Front apron (`-240.15 m` local Z) must stay outside the inner horizon rim.
    assert!(
        r - 240.15 * mount.scale >= bound_r + ALPINE_HORIZON_INNER_PAD_M - 15.0,
        "mount penguin front apron encroaches inside horizon inner rim (r={r:.1}, scale={:.2})",
        mount.scale
    );
    assert!(
        (4.2..=4.6).contains(&mount.scale),
        "scale {} out of heroic range",
        mount.scale
    );
    let ground = field.height(mount.position[0], mount.position[2]);
    // Buried `-100 m` concave bedrock apron must extend well below ground (zero floating gap).
    let apron_bottom = mount.position[1] - MOUNT_PENGUIN_APRON_DEPTH_M * mount.scale;
    assert!(
        apron_bottom <= ground - MOUNT_PENGUIN_BURY_MARGIN_M + 0.01,
        "mount penguin apron bottom {apron_bottom:.1} should stay buried >= 40 m below ground {ground:.1}"
    );
    // Crown (`+226 m` local Y) rises commandingly above the alpine range.
    let summit_y = mount.position[1] + 226.0 * mount.scale;
    assert!(
        summit_y >= ground + 1_300.0,
        "mount penguin summit {summit_y:.1} should tower above ground {ground:.1}"
    );
    // Procedural horizon ridge dips into a low (~160..240 m) saddle cradle directly
    // in front of Mount Penguin (`±0.22 rad`) while flanking alpine peaks rise tall.
    let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
    let mut cradle_max = 0.0_f32;
    for step in 0..=24 {
        let radial = step as f32 / 24.0;
        for offset in [-0.20_f32, 0.0, 0.20] {
            cradle_max = cradle_max.max(alpine_peak_envelope(
                mount_bearing + offset,
                radial,
                Some(mount_bearing),
            ));
        }
    }
    assert!(
        (150.0..=245.0).contains(&cradle_max),
        "mount penguin saddle cradle max height {cradle_max:.1} should stay within 150..=245 m"
    );
    let mut flank_max = 0.0_f32;
    for index in 0..ALPINE_HORIZON_PEAKS {
        let peak_a = alpine_peak_angle(index);
        if wrap_angle_delta(peak_a, mount_bearing).abs() >= 0.40 {
            flank_max = flank_max.max(alpine_peak_envelope(peak_a, 0.50, Some(mount_bearing)));
        }
    }
    assert!(
        flank_max >= 420.0,
        "flanking alpine peaks should stay tall ({flank_max:.1} m)"
    );
    // Mount Penguin sits squarely down the Km 0 forward sightline.
    let start = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-5);
    let to_mp_x = mount.position[0] - start[0];
    let to_mp_z = mount.position[2] - start[2];
    let to_mp_len = to_mp_x.hypot(to_mp_z).max(1.0e-5);
    let sight_dot = (tangent[0] * to_mp_x + tangent[2] * to_mp_z) / (tlen * to_mp_len);
    assert!(
        sight_dot > 0.999,
        "mount penguin should frame straight down Km 0 village sightline (dot={sight_dot:.4})"
    );
    // Local `-Z` (hero 3/4 penguin portrait) aims cleanly toward the Km 0 / course-center midpoint.
    let target_x = start[0] * 0.5 + cx * 0.5 - mount.position[0];
    let target_z = start[2] * 0.5 + cz * 0.5 - mount.position[2];
    let target_len = target_x.hypot(target_z).max(1.0e-5);
    let (sin_y, cos_y) = mount.yaw.sin_cos();
    let face_dot = ((-sin_y) * target_x + (-cos_y) * target_z) / target_len;
    assert!(
        face_dot > 0.999,
        "mount penguin local -Z should face valley/viaduct midpoint (dot={face_dot:.4})"
    );
}

#[test]
fn alpine_massifs_ring_the_course_in_two_depth_bands_and_clear_mount_penguin() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let alpine =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
    let desert =
        Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
    assert!(plan_alpine_massifs(&course, &field, &desert, None).is_empty());

    let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
    let massifs = plan_alpine_massifs(&course, &field, &alpine, Some(&mount));
    assert!(
        (16..=20).contains(&massifs.len()),
        "expected 16..=20 alpine massifs, got {}",
        massifs.len()
    );
    let (cx, cz) = course_center_xz(&course);
    let bound_r = course_bounding_radius(&course, cx, cz);
    let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
    let mut inner = 0usize;
    let mut outer = 0usize;
    for massif in &massifs {
        let r = (massif.position[0] - cx).hypot(massif.position[2] - cz);
        assert!(
            r >= bound_r + 650.0,
            "massif {} at r={r:.1} encroaches too close to course radius {bound_r:.1}",
            massif.prop_id
        );
        let bearing = (massif.position[2] - cz).atan2(massif.position[0] - cx);
        assert!(
            wrap_angle_delta(bearing, mount_bearing).abs() >= HORIZON_HERO_CLEAR_RAD,
            "massif {} at bearing {bearing:.2} blocks Mount Penguin bearing {mount_bearing:.2}",
            massif.prop_id
        );
        if r <= bound_r + 1_200.0 {
            inner += 1;
            assert!(
                (1.35..=2.15).contains(&massif.scale),
                "inner massif scale {} out of range",
                massif.scale
            );
        } else {
            outer += 1;
            assert!(
                (2.10..=3.60).contains(&massif.scale),
                "outer massif scale {} out of range",
                massif.scale
            );
        }
    }
    assert!((8..=10).contains(&inner), "inner ring count {inner}");
    assert!((8..=10).contains(&outer), "outer ring count {outer}");
}

#[test]
fn horizon_catalog_plans_generic_hero_id_and_massifs_without_hero() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let mut alpine =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");

    alpine.horizon.hero_id = "pp_jungle_hero_peak".to_string();
    alpine.horizon.hero_scale = 3.8;
    alpine.horizon.bearing_rad = 1.2;
    let generic = plan_mount_penguin(&course, &field, &alpine).expect("generic hero");
    assert_eq!(generic.hero_id, "pp_jungle_hero_peak");
    assert!(
        (3.6..=4.0).contains(&generic.scale),
        "generic hero scale {}",
        generic.scale
    );

    alpine.horizon.hero_id = String::new();
    assert!(plan_mount_penguin(&course, &field, &alpine).is_none());
    let massifs_only = plan_horizon_catalog(&course, &field, &alpine).expect("massifs only");
    assert!(massifs_only.hero_id.is_empty());
    assert!(
        !massifs_only.massifs.is_empty(),
        "massif rings should plan without a hero mesh"
    );
}

#[test]
fn alpine_amphitheatre_keeps_snowcaps_and_cool_alpine_palette() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let alpine =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
    let palette = AmphitheatrePalette::from_theme(&alpine);
    assert!(palette.snow.is_some(), "alpine theme must keep snow");
    assert!((palette.snow_start_m - 290.0).abs() < 1e-3);
    assert!((palette.snow_end_m - 620.0).abs() < 1e-3);

    // Foothills stay cool pine green, steep cliffs stay cool slate, high flats stay snow-white.
    let foothill = palette.color(20.0, 0.8);
    assert!(
        foothill[1] > foothill[0],
        "alpine foothill should stay green: {foothill:?}"
    );
    let cliff = palette.color(420.0, 0.25);
    assert!(
        cliff[2] > cliff[0],
        "alpine cliff should stay cool slate: {cliff:?}"
    );
    let peak = palette.color(640.0, 0.90);
    assert!(
        peak[0] > 0.84 && peak[1] > 0.88 && peak[2] > 0.90,
        "alpine peak should stay snow-bright: {peak:?}"
    );

    let mesh = build_horizon_mesh(&course, &field, &alpine);
    let snowy_verts = mesh
        .colors
        .iter()
        .filter(|c| c[0] > 0.80 && c[1] > 0.82 && c[2] > 0.85)
        .count();
    assert!(
        snowy_verts > 0,
        "alpine amphitheatre mesh should paint snow on high flat peaks"
    );
}

#[test]
fn jungle_amphitheatre_with_high_snow_line_stays_snow_free_karst_jade() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let mut jungle =
        Theme::parse(include_str!("../../../godot/themes/jungle.json")).expect("jungle theme");
    jungle.horizon.kind = "amphitheatre".to_string();

    let palette = AmphitheatrePalette::from_theme(&jungle);
    assert!(
        palette.snow.is_none(),
        "jungle theme with snow_line_m=4000 must be snow-free"
    );

    let crown = palette.color(640.0, 0.90);
    assert!(
        crown[1] > crown[0] && crown[1] > crown[2],
        "jungle upper crown should read mossy jade rather than snow: {crown:?}"
    );
    let cliff = palette.color(520.0, 0.25);
    assert!(
        cliff[0] < 0.40 && cliff[1] < 0.50 && cliff[2] < 0.50,
        "jungle steep karst cliff should stay muted karst/jade: {cliff:?}"
    );

    let mesh = build_horizon_mesh(&course, &field, &jungle);
    assert!(!mesh.colors.is_empty());
    for c in &mesh.colors {
        assert!(
            c[0] < 0.60 && c[1] < 0.68 && c[2] < 0.65,
            "jungle amphitheatre should never paint snow-bright vertices: {c:?}"
        );
        let luma = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
        assert!(
            luma >= 0.18,
            "jungle amphitheatre vertex below matte sRGB luminance floor: {c:?} (luma={luma:.3})"
        );
    }
}

#[test]
fn raising_snow_line_above_peaks_makes_amphitheatre_snow_free_even_with_snow_layer() {
    use super::*;
    let course = Course::penguin_pass();
    let mut raw = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += 4.0;
    }
    let field = Field::new(&raw, 1);
    let mut alpine_warm =
        Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
    alpine_warm.relief.snow_line_m = 4_000.0;

    let palette = AmphitheatrePalette::from_theme(&alpine_warm);
    assert!(
        palette.snow.is_none(),
        "snow_line_m=4000 must suppress amphitheatre snow even when a snow layer exists"
    );

    let mesh = build_horizon_mesh(&course, &field, &alpine_warm);
    for c in &mesh.colors {
        assert!(
            c[0] < 0.70 && c[1] < 0.75 && c[2] < 0.78,
            "raised snow_line_m should suppress snow-white peaks: {c:?}"
        );
    }
}

#[test]
fn jungle_amphitheatre_hero_aligns_with_km0_and_moves_with_explicit_bearing() {
    use super::*;
    use std::str::FromStr;

    let make_field = |course: &Course| {
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        Field::new(&raw, 1)
    };
    let cradle_and_flank_heights =
        |mesh: &MeshData, field: &Field, cx: f32, cz: f32, target: f32| {
            let mut cradle_max = 0.0_f32;
            let mut flank_max = 0.0_f32;
            for pos in &mesh.positions {
                let angle = (pos[2] - cz).atan2(pos[0] - cx);
                let delta = wrap_angle_delta(angle, target).abs();
                let h = pos[1] - field.height(pos[0], pos[2]);
                if delta <= 0.18 {
                    cradle_max = cradle_max.max(h);
                } else if delta >= 0.40 {
                    flank_max = flank_max.max(h);
                }
            }
            (cradle_max, flank_max)
        };

    let jungle =
        Theme::parse(include_str!("../../../godot/themes/jungle.json")).expect("jungle theme");
    let mut route_json: serde_json::Value = serde_json::from_str(include_str!(
        "../../../godot/routes/welcome_to_the_jungle/route.json"
    ))
    .expect("welcome_to_the_jungle route json");

    // 1. With horizon_bearing_rad omitted (`None`), both pp_jungle_hero_peak and the
    //    amphitheatre saddle cradle align with the Km 0 forward sightline rather than
    //    falling back to theme.horizon.bearing_rad.
    route_json
        .as_object_mut()
        .expect("route object")
        .remove("horizon_bearing_rad");
    let course_km0 = Course::from_str(&route_json.to_string()).expect("jungle course km0");
    assert_eq!(course_km0.horizon_bearing_rad(), None);
    let field_km0 = make_field(&course_km0);
    let (cx, cz) = course_center_xz(&course_km0);
    let bound_r = course_bounding_radius(&course_km0, cx, cz);

    let catalog_km0 =
        plan_horizon_catalog(&course_km0, &field_km0, &jungle).expect("jungle catalog");
    assert_eq!(catalog_km0.hero_id, "pp_jungle_hero_peak");
    let hero_bearing = (catalog_km0.position[2] - cz).atan2(catalog_km0.position[0] - cx);
    assert!(
        wrap_angle_delta(hero_bearing, jungle.horizon.bearing_rad).abs() > 0.3,
        "amphitheatre hero should follow Km 0 rather than theme.horizon.bearing_rad"
    );

    let start = course_km0.position_at(0.0);
    let tangent = course_km0.tangent_at(0.0);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-5);
    let to_hero_x = catalog_km0.position[0] - start[0];
    let to_hero_z = catalog_km0.position[2] - start[2];
    let to_hero_len = to_hero_x.hypot(to_hero_z).max(1.0e-5);
    let sight_dot = (tangent[0] * to_hero_x + tangent[2] * to_hero_z) / (tlen * to_hero_len);
    assert!(
        sight_dot > 0.999,
        "pp_jungle_hero_peak should frame straight down Km 0 sightline (dot={sight_dot:.4})"
    );

    let target_x = start[0] * 0.5 + cx * 0.5 - catalog_km0.position[0];
    let target_z = start[2] * 0.5 + cz * 0.5 - catalog_km0.position[2];
    let target_len = target_x.hypot(target_z).max(1.0e-5);
    let (sin_y, cos_y) = catalog_km0.yaw.sin_cos();
    let face_dot = ((-sin_y) * target_x + (-cos_y) * target_z) / target_len;
    assert!(
        face_dot > 0.999,
        "pp_jungle_hero_peak local -Z should face Km 0/center midpoint (dot={face_dot:.4})"
    );

    let r = (catalog_km0.position[0] - cx).hypot(catalog_km0.position[2] - cz);
    assert!(
        r - HORIZON_HERO_FRONT_APRON_M * catalog_km0.scale
            >= bound_r + ALPINE_HORIZON_INNER_PAD_M - 1.0,
        "hero front apron encroaches inside inner horizon rim (r={r:.1}, scale={:.2})",
        catalog_km0.scale
    );
    let ground = field_km0.height(catalog_km0.position[0], catalog_km0.position[2]);
    let apron_bottom = catalog_km0.position[1] - MOUNT_PENGUIN_APRON_DEPTH_M * catalog_km0.scale;
    assert!(
        apron_bottom <= ground - MOUNT_PENGUIN_BURY_MARGIN_M + 0.01,
        "hero apron bottom {apron_bottom:.1} should stay buried >= 40 m below ground {ground:.1}"
    );

    let mesh_km0 = build_horizon_mesh(&course_km0, &field_km0, &jungle);
    let (cradle_max, flank_max) =
        cradle_and_flank_heights(&mesh_km0, &field_km0, cx, cz, hero_bearing);
    assert!(
        (150.0..=245.0).contains(&cradle_max),
        "amphitheatre saddle at Km 0 hero bearing should dip to 150..=245 m, got {cradle_max:.1}"
    );
    assert!(
        flank_max >= 420.0,
        "flanking karst peaks should stay tall ({flank_max:.1} m)"
    );
    assert!(!catalog_km0.massifs.is_empty());
    for massif in &catalog_km0.massifs {
        let bearing = (massif.position[2] - cz).atan2(massif.position[0] - cx);
        assert!(
            wrap_angle_delta(bearing, hero_bearing).abs() >= HORIZON_HERO_CLEAR_RAD,
            "massif {} blocks pp_jungle_hero_peak at bearing {hero_bearing:.2}",
            massif.prop_id
        );
    }

    // 2. An explicit `course.horizon_bearing_rad()` moves both hero and saddle together.
    //    Pick an angle right on a procedural alpine peak so an undipped mesh would exceed 500 m.
    let explicit_bearing = alpine_peak_angle(2);
    route_json.as_object_mut().expect("route object").insert(
        "horizon_bearing_rad".to_string(),
        serde_json::json!(explicit_bearing),
    );
    let course_override =
        Course::from_str(&route_json.to_string()).expect("jungle course explicit bearing");
    assert_eq!(
        course_override.horizon_bearing_rad(),
        Some(explicit_bearing)
    );
    let field_override = make_field(&course_override);

    let catalog_override =
        plan_horizon_catalog(&course_override, &field_override, &jungle).expect("override");
    let override_bearing =
        (catalog_override.position[2] - cz).atan2(catalog_override.position[0] - cx);
    assert!(
        wrap_angle_delta(override_bearing, explicit_bearing).abs() < 1.0e-4,
        "explicit horizon_bearing_rad {explicit_bearing:.3} should move hero (got {override_bearing:.3})"
    );

    let mesh_override = build_horizon_mesh(&course_override, &field_override, &jungle);
    let (override_cradle, override_flank) =
        cradle_and_flank_heights(&mesh_override, &field_override, cx, cz, explicit_bearing);
    assert!(
        (150.0..=245.0).contains(&override_cradle),
        "explicit bearing saddle should dip peak to 150..=245 m, got {override_cradle:.1}"
    );
    assert!(
        override_flank >= 420.0,
        "flanking peaks outside explicit saddle should stay tall ({override_flank:.1} m)"
    );
    for massif in &catalog_override.massifs {
        let bearing = (massif.position[2] - cz).atan2(massif.position[0] - cx);
        assert!(
            wrap_angle_delta(bearing, override_bearing).abs() >= HORIZON_HERO_CLEAR_RAD,
            "massif {} blocks overridden hero at bearing {override_bearing:.2}",
            massif.prop_id
        );
    }

    // 3. Non-amphitheatre themes still honor `theme.horizon.bearing_rad` when course omits it.
    let fjord =
        Theme::parse(include_str!("../../../godot/themes/fjord.json")).expect("fjord theme");
    let fjord_hero = plan_mount_penguin(&course_km0, &field_km0, &fjord).expect("fjord hero");
    let fjord_bearing = (fjord_hero.position[2] - cz).atan2(fjord_hero.position[0] - cx);
    assert!(
        wrap_angle_delta(fjord_bearing, fjord.horizon.bearing_rad).abs() < 1.0e-4,
        "non-amphitheatre hero should keep theme.horizon.bearing_rad (expected {:.3}, got {fjord_bearing:.3})",
        fjord.horizon.bearing_rad
    );
}

#[test]
fn sea_horizon_seats_coastal_massifs_at_water_table_without_alpine_wall_scale() {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    let course = Course::from_str(include_str!(
        "../../../godot/routes/tidewater_headland/route.json"
    ))
    .expect("tidewater route");
    let coast =
        Theme::parse(include_str!("../../../godot/themes/coast.json")).expect("coast theme");
    let mut raw = Vec::new();
    let mut s = 0.0;
    while s < course.length_m() {
        raw.push(course.position_at(s));
        s += 25.0;
    }
    let mut field = Field::new(&raw, 1);
    field.set_water_table_y(course.water_table_y());

    let catalog =
        super::plan_horizon_catalog(&course, &field, &coast).expect("sea horizon catalog");
    assert!(catalog.hero_id.is_empty());
    assert_eq!(
        catalog.massifs.len(),
        (coast.horizon.inner_ring + coast.horizon.outer_ring) as usize
    );
    let wy = course.water_table_y().expect("tidewater water_table_y");
    for massif in &catalog.massifs {
        assert!(
            massif.position[1] <= wy + 0.01,
            "sea massif {} should seat at or below water_table_y ({wy:.2}), got {:.2}",
            massif.prop_id,
            massif.position[1]
        );
        assert!(
            massif.scale <= 1.70,
            "sea massif {} scale should stay coastal (<= 1.70), got {:.2}",
            massif.prop_id,
            massif.scale
        );
    }
}

#[test]
fn volcanic_horizon_mesh_uses_basalt_palette_and_clears_volcano_hero() {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    let course = Course::from_str(include_str!(
        "../../../godot/routes/cinder_corkscrew/route.json"
    ))
    .expect("cinder corkscrew route");
    let volcanic =
        Theme::parse(include_str!("../../../godot/themes/volcanic.json")).expect("volcanic theme");
    let mut raw = Vec::new();
    let mut s = 0.0;
    while s < course.length_m() {
        raw.push(course.position_at(s));
        s += 25.0;
    }
    let field = Field::new(&raw, 1);

    let mesh = super::build_horizon_mesh(&course, &field, &volcanic);
    assert!(!mesh.colors.is_empty());
    for color in &mesh.colors {
        assert!(
            color[0] <= 0.40 && (color[0] - color[2]).abs() <= 0.12,
            "volcanic horizon mesh must stay dark basalt/scoria, not orange sandstone: {color:?}"
        );
    }
    let hero =
        super::plan_mount_penguin(&course, &field, &volcanic).expect("volcanic stratovolcano hero");
    let sum = mesh.positions.iter().fold([0.0_f64; 2], |acc, p| {
        [acc[0] + f64::from(p[0]), acc[1] + f64::from(p[2])]
    });
    let n = mesh.positions.len().max(1) as f64;
    let mx = (sum[0] / n) as f32;
    let mz = (sum[1] / n) as f32;
    let sep = (mx - hero.position[0]).hypot(mz - hero.position[2]);
    assert!(
        sep >= 2_200.0,
        "volcanic horizon plateau should flank pp_volcano_hero cleanly (sep={sep:.1} m)"
    );
}

#[test]
fn ridge_hero_peak_replaces_legacy_cone_and_clears_vineyard_massifs() {
    use std::str::FromStr;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU8};

    use pp_course::Course;
    use pp_theme::Theme;

    let course = Course::from_str(include_str!(
        "../../../godot/routes/vineyard_terraces/route.json"
    ))
    .expect("vineyard terraces route");
    let vineyard =
        Theme::parse(include_str!("../../../godot/themes/vineyard.json")).expect("vineyard theme");
    let cancel = AtomicBool::new(false);
    let progress = AtomicU8::new(0);
    let prepared = crate::bake::prepare_closed_world(
        Arc::new(course.clone()),
        vineyard.clone(),
        false,
        &cancel,
        &progress,
        |_, _, _| Vec::new(),
    )
    .expect("prepare vineyard closed world");

    assert!(
        prepared.horizon.is_none(),
        "ridge theme with catalog hero_id must not spawn the legacy procedural HorizonPeak cone"
    );
    let mount = prepared
        .mount_penguin
        .expect("vineyard catalog horizon hero + massifs");
    assert_eq!(mount.hero_id, "pp_ridge_hero_peak");
    assert!(
        (mount.scale - vineyard.horizon.hero_scale).abs() <= 0.21,
        "unexpected ridge hero scale {}",
        mount.scale
    );
    let (cx, cz) = super::course_center_xz(&course);
    let hero_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
    let expected_bearing = course
        .horizon_bearing_rad()
        .expect("vineyard horizon bearing");
    assert!(
        super::wrap_angle_delta(hero_bearing, expected_bearing).abs() < 1.0e-4,
        "ridge hero bearing {hero_bearing:.3} != expected {expected_bearing:.3}"
    );
    assert!(!mount.massifs.is_empty());
    for massif in &mount.massifs {
        let b = (massif.position[2] - cz).atan2(massif.position[0] - cx);
        assert!(
            super::wrap_angle_delta(b, hero_bearing).abs() >= super::HORIZON_HERO_CLEAR_RAD,
            "massif {} crowds pp_ridge_hero_peak sightline",
            massif.prop_id
        );
    }
}
