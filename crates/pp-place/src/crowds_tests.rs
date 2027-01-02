use super::*;

fn sample_fan(variant: FanVariant, x: f32, phase_offset: f32) -> FanPlacement {
    FanPlacement {
        x,
        y: 0.0,
        z: 0.0,
        base_yaw_rad: 0.0,
        variant,
        scale: 1.0,
        phase_offset,
    }
}

fn shipped_theme(name: &str) -> Theme {
    Theme::from_stem(name).unwrap_or_else(|| panic!("unknown or invalid shipped theme {name:?}"))
}

fn demo_members() -> Vec<FanPlacement> {
    vec![
        sample_fan(FanVariant::Alpine, -3.0, 0.2),
        sample_fan(FanVariant::Jersey, -1.0, 1.4),
        sample_fan(FanVariant::Hiker, 1.0, 2.7),
        sample_fan(FanVariant::Winter, 3.0, 4.1),
        sample_fan(FanVariant::Casual, 5.0, 5.2),
    ]
}

fn assert_pose_finite(p: &FanPose) {
    let vals = [
        p.scale,
        p.x,
        p.y,
        p.z,
        p.yaw_rad,
        p.head_yaw_rad,
        p.torso_yaw_rad,
        p.tempo,
        p.phase,
    ];
    assert!(vals.iter().all(|v| v.is_finite()), "non-finite pose: {p:?}");
    assert!(
        (0.0..1.0).contains(&p.phase) || p.phase == 0.0,
        "phase should be normalized 0..1, got {}",
        p.phase
    );
}

#[test]
fn variant_metadata_and_manifest_ids() {
    assert_eq!(FanVariant::ALL.len(), 15);
    let mut ids = std::collections::HashSet::new();
    for variant in FanVariant::ALL {
        assert!(
            ids.insert(variant.manifest_id()),
            "duplicate id {}",
            variant.manifest_id()
        );
    }
    assert_eq!(FanVariant::Alpine.manifest_id(), "pp_fan_alpine");
    assert_eq!(FanVariant::CheerA.manifest_id(), "pp_fan_cheer_a");
    assert_eq!(FanClip::Idle.clip_name(), "Idle");
    assert_eq!(FanClip::Wave.clip_name(), "Wave");
    assert_eq!(FanClip::Cheer.clip_name(), "Cheer");
}

#[test]
fn fan_manifest_ids_present_in_cast_json() {
    const CAST_JSON: &str = include_str!("../../../godot/assets/manifests/cast.json");
    let data: serde_json::Value = serde_json::from_str(CAST_JSON).expect("cast.json");
    let rows = data["assets"].as_array().expect("cast assets array");
    let ids: std::collections::HashSet<&str> = rows
        .iter()
        .filter_map(|row| row.get("id").and_then(|v| v.as_str()))
        .collect();
    for variant in FanVariant::ALL {
        let id = variant.manifest_id();
        assert!(ids.contains(id), "cast.json missing fan id {id}");
    }
}

#[test]
fn crowd_climate_and_variant_pools() {
    let desert_theme = shipped_theme("desert");
    assert_eq!(
        CrowdClimate::for_theme(&desert_theme, 0.0),
        CrowdClimate::Hot
    );
    assert_eq!(
        CrowdClimate::for_theme(&desert_theme, 500.0),
        CrowdClimate::Hot
    );

    let alpine_theme = Theme::builtin();
    assert_eq!(
        CrowdClimate::for_theme(&alpine_theme, 400.0),
        CrowdClimate::Cold
    );
    assert_eq!(
        CrowdClimate::for_theme(&alpine_theme, 50.0),
        CrowdClimate::Temperate
    );
    assert_eq!(
        CrowdClimate::for_theme(&alpine_theme, 180.0),
        CrowdClimate::Cold
    );

    let farmland_theme = shipped_theme("farmland");
    assert_eq!(
        CrowdClimate::for_theme(&farmland_theme, 300.0),
        CrowdClimate::Temperate
    );

    let jungle_theme = shipped_theme("jungle");
    assert_eq!(
        CrowdClimate::for_theme(&jungle_theme, 300.0),
        CrowdClimate::Hot
    );

    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&alpine_theme.climate, 50.0),
        CrowdClimate::Temperate
    );
    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&alpine_theme.climate, 180.0),
        CrowdClimate::Cold
    );
    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&alpine_theme.climate, 400.0),
        CrowdClimate::Cold
    );
    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&desert_theme.climate, 0.0),
        CrowdClimate::Hot
    );
    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&desert_theme.climate, 500.0),
        CrowdClimate::Hot
    );
    assert_eq!(
        CrowdClimate::for_climate_and_elevation(&farmland_theme.climate, 300.0),
        CrowdClimate::Temperate
    );

    let hot = FanVariant::for_climate(CrowdClimate::Hot);
    for cold_variant in [
        FanVariant::Alpine,
        FanVariant::Winter,
        FanVariant::Nordic,
        FanVariant::Villager,
        FanVariant::Hiker,
    ] {
        assert!(
            !hot.contains(&cold_variant),
            "Hot pool must not include {cold_variant:?}"
        );
    }

    let cold = FanVariant::for_climate(CrowdClimate::Cold);
    for want in [FanVariant::Alpine, FanVariant::Winter, FanVariant::Nordic] {
        assert!(cold.contains(&want), "Cold pool missing {want:?}");
    }

    let temperate = FanVariant::for_climate(CrowdClimate::Temperate);
    assert!(temperate.contains(&FanVariant::CheerA));
    assert!(hot.contains(&FanVariant::CheerA));
}

#[test]
fn determinism_same_seed_and_placements_match() {
    let members = demo_members();
    let mut a = Crowd::new(0x00C0_FFEE, members.clone());
    let mut b = Crowd::new(0x00C0_FFEE, members);
    assert_eq!(a.poses(), b.poses());
    for step in 0..50 {
        let rider = if step > 15 {
            Some((0.0, -25.0 + step as f32 * 0.4))
        } else {
            None
        };
        a.tick(0.05, rider);
        b.tick(0.05, rider);
    }
    assert_eq!(a.poses(), b.poses());
}

#[test]
fn clip_progression_idle_wave_cheer_and_hysteresis() {
    let member = vec![sample_fan(FanVariant::Hiker, 0.0, 0.0)];
    let mut crowd = Crowd::new(1, member);
    assert_eq!(crowd.poses()[0].clip, FanClip::Idle);

    for _ in 0..80 {
        crowd.tick(0.05, Some((0.0, -33.0)));
    }
    assert_eq!(
        crowd.poses()[0].clip,
        FanClip::Wave,
        "approaching rider should reach Wave before Cheer"
    );

    for _ in 0..80 {
        crowd.tick(0.05, Some((0.0, -6.0)));
    }
    assert_eq!(
        crowd.poses()[0].clip,
        FanClip::Cheer,
        "near rider should reach Cheer"
    );

    for _ in 0..120 {
        crowd.tick(0.05, None);
    }
    assert_eq!(
        crowd.poses()[0].clip,
        FanClip::Idle,
        "rider gone should return to Idle"
    );

    // Hover in the Wave band: once Wave is latched, excitement dipping toward the
    // threshold must not flicker back to Idle before 0.18.
    let mut hover = Crowd::new(2, vec![sample_fan(FanVariant::Casual, 0.0, 0.0)]);
    for _ in 0..80 {
        hover.tick(0.05, Some((0.0, -33.0)));
    }
    assert_eq!(hover.poses()[0].clip, FanClip::Wave);
    let mut clips = Vec::new();
    for _ in 0..60 {
        hover.tick(0.05, Some((0.0, -36.0)));
        clips.push(hover.poses()[0].clip);
    }
    assert!(
        clips.iter().all(|&c| c == FanClip::Wave),
        "clip flickered at wave threshold: {:?}",
        clips
    );
}

#[test]
fn rider_head_and_torso_tracking_sign_and_clamping() {
    let member = vec![sample_fan(FanVariant::Casual, 0.0, 0.0)];

    // Facing -Z: rider at (-10, -2) is to the fan's left -> positive head_yaw_rad.
    let mut left_crowd = Crowd::new(1, member.clone());
    for _ in 0..40 {
        left_crowd.tick(0.05, Some((-10.0, -2.0)));
    }
    let p_left = left_crowd.poses()[0];
    assert!(
        p_left.head_yaw_rad > 0.4 && p_left.head_yaw_rad <= HEAD_YAW_LIMIT_RAD + 1e-5,
        "rider on left (-X) should produce positive clamped head_yaw_rad, got {}",
        p_left.head_yaw_rad
    );
    assert!(
        p_left.torso_yaw_rad > 0.05 && p_left.torso_yaw_rad <= TORSO_YAW_LIMIT_RAD + 1e-5,
        "rider on left (-X) should produce positive clamped torso_yaw_rad, got {}",
        p_left.torso_yaw_rad
    );

    // Rider at (+10, -2) is to the fan's right -> negative head_yaw_rad.
    let mut right_crowd = Crowd::new(1, member.clone());
    for _ in 0..40 {
        right_crowd.tick(0.05, Some((10.0, -2.0)));
    }
    let p_right = right_crowd.poses()[0];
    assert!(
        p_right.head_yaw_rad < -0.4 && p_right.head_yaw_rad >= -HEAD_YAW_LIMIT_RAD - 1e-5,
        "rider on right (+X) should produce negative clamped head_yaw_rad, got {}",
        p_right.head_yaw_rad
    );
    assert!(
        p_right.torso_yaw_rad < -0.05 && p_right.torso_yaw_rad >= -TORSO_YAW_LIMIT_RAD - 1e-5,
        "rider on right (+X) should produce negative clamped torso_yaw_rad, got {}",
        p_right.torso_yaw_rad
    );

    // Rider behind fan at (-10, +10) should still clamp strictly within [-0.85, +0.85].
    let mut behind_crowd = Crowd::new(1, member);
    for _ in 0..60 {
        behind_crowd.tick(0.05, Some((-10.0, 10.0)));
    }
    let p_behind = behind_crowd.poses()[0];
    assert!(
        p_behind.head_yaw_rad.abs() <= HEAD_YAW_LIMIT_RAD + 1e-5,
        "head_yaw_rad exceeded clamp: {}",
        p_behind.head_yaw_rad
    );
    assert!(
        p_behind.torso_yaw_rad.abs() <= TORSO_YAW_LIMIT_RAD + 1e-5,
        "torso_yaw_rad exceeded clamp: {}",
        p_behind.torso_yaw_rad
    );
}

#[test]
fn edge_cases_empty_and_invalid_inputs_never_nan() {
    let mut empty = Crowd::new(0, Vec::new());
    assert!(empty.is_empty());
    assert_eq!(empty.len(), 0);
    empty.tick(0.05, Some((0.0, 0.0)));
    assert!(empty.poses().is_empty());

    let weird = vec![FanPlacement {
        x: f32::NAN,
        y: f32::INFINITY,
        z: f32::NEG_INFINITY,
        base_yaw_rad: f32::NAN,
        variant: FanVariant::Alpine,
        scale: -3.0,
        phase_offset: f32::NAN,
    }];
    let mut crowd = Crowd::new(99, weird);
    assert_eq!(crowd.len(), 1);
    assert!(!crowd.is_empty());
    assert_pose_finite(&crowd.poses()[0]);

    crowd.tick(0.0, None);
    crowd.tick(-1.0, None);
    crowd.tick(f32::NAN, None);
    crowd.tick(f32::INFINITY, Some((f32::NAN, 0.0)));
    crowd.tick(0.05, Some((0.0, f32::NAN)));
    crowd.tick(10.0, Some((1.0, -2.0)));
    assert_pose_finite(&crowd.poses()[0]);
}

#[test]
fn roadside_crowd_pocket_skips_river_and_water_table_spots_but_keeps_dry_bank() {
    use std::str::FromStr;

    use pp_course::{CourseRiver, RiverPoint};

    let straight = 120.0_f64;
    let radius = 60.0_f64;
    let total = 2.0 * straight + std::f64::consts::TAU * radius;
    let json = serde_json::json!({
        "name": "RiverPocketTest",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": straight},
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI},
            {"type": "line", "length_m": straight},
            {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI}
        ],
        "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&json.to_string()).expect("flat oval course");

    let mut samples = Vec::new();
    let mut d = 0.0_f64;
    while d < course.length_m() {
        samples.push(course.position_at(d));
        d += 2.0;
    }
    let mut field = Field::new(&samples, 1);

    field.set_rivers(vec![CourseRiver {
        id: "karst_river".to_owned(),
        width_m: 20.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: -20.0,
                z: -17.0,
                water_y: -1.5,
            },
            RiverPoint {
                x: 140.0,
                z: -17.0,
                water_y: -1.5,
            },
        ],
    }]);

    let pocket_dists = [24.0_f64, 32.0, 40.0, 48.0];
    let mut dry_right_kept = 0usize;
    for &dist in &pocket_dists {
        for &wet_lateral in &[5.8_f32, 7.5_f32] {
            let wet = roadside_fan_spot(
                &course,
                &field,
                dist,
                -1.0,
                wet_lateral,
                4.0,
                0.58,
                |wx, wz| field.height(wx, wz),
            );
            assert!(
                wet.is_none(),
                "fan at d={dist} left lateral={wet_lateral} should be skipped near river"
            );
        }

        let dry_right = roadside_fan_spot(&course, &field, dist, 1.0, 5.5, 4.0, 0.58, |wx, wz| {
            field.height(wx, wz)
        });
        assert!(
            dry_right.is_some(),
            "dry right-bank fan at d={dist} should be kept"
        );
        dry_right_kept += 1;
    }
    assert_eq!(dry_right_kept, pocket_dists.len());

    let dry_spot = roadside_fan_spot(&course, &field, 36.0, 1.0, 5.5, 4.0, 0.58, |wx, wz| {
        field.height(wx, wz)
    })
    .expect("baseline dry spot");
    let ground_y = dry_spot[1];

    field.set_water_table_y(Some(0.0));
    assert!(
        !fan_spot_is_dry(
            &field,
            dry_spot[0],
            dry_spot[2],
            FAN_WATER_TABLE_DRY_MARGIN_M
        ),
        "spot right at water_table_y + 0.35 m should be rejected"
    );
    assert!(
        fan_spot_is_dry(
            &field,
            dry_spot[0],
            dry_spot[2],
            FAN_WATER_TABLE_DRY_MARGIN_M + 0.15
        ),
        "spot strictly above water_table_y + 0.35 m should be accepted"
    );

    field.set_water_table_y(Some(ground_y - 0.30));
    assert!(
        roadside_fan_spot(&course, &field, 36.0, 1.0, 5.5, 4.0, 0.58, |_, _| ground_y).is_none(),
        "roadside fan below water_table_y + 0.35 m should be skipped"
    );

    field.set_water_table_y(Some(ground_y - 0.50));
    assert!(
        roadside_fan_spot(&course, &field, 36.0, 1.0, 5.5, 4.0, 0.58, |_, _| ground_y).is_some(),
        "roadside fan above water_table_y + 0.35 m should be kept"
    );
}

#[test]
fn seat_on_paving_raises_only_slab_fans() {
    use crate::paving::{PavingSlab, PavingSurfaces};
    use std::f32::consts::FRAC_PI_2;

    let mut paving = PavingSurfaces::default();
    paving.record_site(
        0,
        vec![PavingSlab::from_manifest("pp_plaza_slab", [40.0, 2.0, 40.0], 0.0, 1.0).unwrap()],
    );

    let mut crowd = Crowd::new(
        7,
        vec![
            sample_fan(FanVariant::Jersey, 0.0, 0.0),
            FanPlacement {
                y: -0.03,
                x: 40.0,
                z: 40.0,
                ..sample_fan(FanVariant::Alpine, 0.0, 0.0)
            },
        ],
    );
    assert!(crowd.seat_on_paving(&paving, [0.0, 0.0, 0.0], 0.0));
    assert_eq!(crowd.poses()[0].y, 0.0);
    assert!((crowd.poses()[1].y - 2.14).abs() < 1.0e-4);

    assert!(!crowd.seat_on_paving(&paving, [0.0, 0.0, 0.0], 0.0));

    let mut rotated = Crowd::new(
        8,
        vec![FanPlacement {
            y: -0.03,
            x: 0.0,
            z: 0.0,
            ..sample_fan(FanVariant::Kid, 0.0, 0.0)
        }],
    );
    assert!(rotated.seat_on_paving(&paving, [40.0, 0.0, 40.0], FRAC_PI_2));
    rotated.tick(0.1, None);
    assert!((rotated.poses()[0].y - 2.14).abs() < 1.0e-4);
}
