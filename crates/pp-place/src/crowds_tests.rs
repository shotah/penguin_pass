use super::*;

fn sample_fan(variant: FanVariant, style: CheerStyle, x: f32, phase_offset: f32) -> FanPlacement {
    FanPlacement {
        x,
        y: 0.0,
        z: 0.0,
        base_yaw_rad: 0.0,
        variant,
        scale: 1.0,
        style,
        phase_offset,
    }
}

fn shipped_theme(name: &str) -> Theme {
    Theme::from_stem(name).unwrap_or_else(|| panic!("unknown or invalid shipped theme {name:?}"))
}

fn demo_members() -> Vec<FanPlacement> {
    vec![
        sample_fan(FanVariant::Alpine, CheerStyle::WaveRightProp, -3.0, 0.2),
        sample_fan(FanVariant::Jersey, CheerStyle::WaveRightProp, -1.0, 1.4),
        sample_fan(FanVariant::Hiker, CheerStyle::WaveBoth, 1.0, 2.7),
        sample_fan(FanVariant::Winter, CheerStyle::FistPump, 3.0, 4.1),
        sample_fan(FanVariant::Casual, CheerStyle::Clap, 5.0, 5.2),
    ]
}

fn assert_pose_finite(p: &FanPose) {
    let vals = [
        p.scale,
        p.x,
        p.y,
        p.z,
        p.yaw_rad,
        p.hop_y_m,
        p.legs_pitch_rad,
        p.torso_pitch_rad,
        p.torso_yaw_rad,
        p.torso_roll_rad,
        p.head_pitch_rad,
        p.head_yaw_rad,
        p.head_roll_rad,
        p.arm_l_pitch_rad,
        p.arm_l_roll_rad,
        p.arm_l_yaw_rad,
        p.forearm_l_pitch_rad,
        p.forearm_l_yaw_rad,
        p.arm_r_pitch_rad,
        p.arm_r_roll_rad,
        p.arm_r_yaw_rad,
        p.forearm_r_pitch_rad,
        p.forearm_r_yaw_rad,
    ];
    assert!(vals.iter().all(|v| v.is_finite()), "non-finite pose: {p:?}");
    assert!(p.hop_y_m >= 0.0, "negative hop_y_m: {}", p.hop_y_m);
    assert!(
        p.forearm_l_pitch_rad >= 0.10 && p.forearm_l_pitch_rad <= 2.2,
        "forearm_l_pitch_rad out of bent range: {}",
        p.forearm_l_pitch_rad
    );
    assert!(
        p.forearm_r_pitch_rad >= 0.10 && p.forearm_r_pitch_rad <= 2.2,
        "forearm_r_pitch_rad out of bent range: {}",
        p.forearm_r_pitch_rad
    );
}

#[test]
fn variant_metadata_and_default_styles() {
    assert_eq!(FanVariant::ALL.len(), 14);
    for (i, variant) in FanVariant::ALL.iter().enumerate() {
        assert_eq!(*variant, FanVariant::ALL[i]);
    }

    assert_eq!(FanVariant::Alpine.manifest_id(), "pp_fan_alpine");
    assert_eq!(FanVariant::Jersey.manifest_id(), "pp_fan_jersey");
    assert_eq!(FanVariant::Hiker.manifest_id(), "pp_fan_hiker");
    assert_eq!(FanVariant::Winter.manifest_id(), "pp_fan_winter");
    assert_eq!(FanVariant::Casual.manifest_id(), "pp_fan_casual");
    assert_eq!(
        FanVariant::Photographer.manifest_id(),
        "pp_fan_photographer"
    );
    assert_eq!(FanVariant::Villager.manifest_id(), "pp_fan_villager");
    assert_eq!(FanVariant::Kid.manifest_id(), "pp_fan_kid");
    assert_eq!(
        FanVariant::CyclistOffbike.manifest_id(),
        "pp_fan_cyclist_offbike"
    );
    assert_eq!(FanVariant::Tourist.manifest_id(), "pp_fan_tourist");
    assert_eq!(FanVariant::Nordic.manifest_id(), "pp_fan_nordic");
    assert_eq!(FanVariant::DesertLocal.manifest_id(), "pp_fan_desert_local");
    assert_eq!(FanVariant::SummerDress.manifest_id(), "pp_fan_summer_dress");
    assert_eq!(
        FanVariant::SummerRunner.manifest_id(),
        "pp_fan_summer_runner"
    );

    let prop_variants = [
        FanVariant::Alpine,
        FanVariant::Jersey,
        FanVariant::Winter,
        FanVariant::Kid,
        FanVariant::CyclistOffbike,
        FanVariant::Tourist,
        FanVariant::Nordic,
        FanVariant::DesertLocal,
        FanVariant::SummerRunner,
    ];
    let empty_variants = [
        FanVariant::Hiker,
        FanVariant::Casual,
        FanVariant::Photographer,
        FanVariant::Villager,
        FanVariant::SummerDress,
    ];

    for variant in prop_variants {
        assert!(variant.has_right_prop(), "{variant:?} should hold a prop");
        for r in 0..10 {
            assert_eq!(variant.default_style(r), CheerStyle::WaveRightProp);
        }
    }

    for variant in empty_variants {
        assert!(
            !variant.has_right_prop(),
            "{variant:?} should be empty-handed"
        );
        if variant == FanVariant::Photographer {
            for r in 0..12 {
                assert_eq!(variant.default_style(r), CheerStyle::TakePhoto);
            }
        } else {
            let empty_styles: Vec<CheerStyle> = (0..6).map(|r| variant.default_style(r)).collect();
            assert!(empty_styles.contains(&CheerStyle::WaveBoth));
            assert!(empty_styles.contains(&CheerStyle::Clap));
            assert!(empty_styles.contains(&CheerStyle::FistPump));
        }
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
fn excitement_ramp_increases_arm_energy_and_triggers_hops() {
    let member = vec![sample_fan(
        FanVariant::Hiker,
        CheerStyle::WaveBoth,
        0.0,
        0.5,
    )];
    let mut calm = Crowd::new(7, member.clone());
    let mut hyped_max_hop = 0.0_f32;
    let mut hyped_max_pitch = 0.0_f32;
    let mut calm_max_hop = 0.0_f32;
    let mut calm_max_pitch = 0.0_f32;

    let mut hyped_seed = None;
    for seed in 0..256u64 {
        let mut hyped = Crowd::new(seed, member.clone());
        let mut local_hop = 0.0_f32;
        for _ in 0..80 {
            hyped.tick(0.05, Some((0.0, -8.0)));
            local_hop = local_hop.max(hyped.poses()[0].hop_y_m);
        }
        if local_hop > 0.04 {
            hyped_seed = Some(seed);
            hyped_max_hop = local_hop;
            for _ in 0..80 {
                hyped.tick(0.05, Some((0.0, -8.0)));
                hyped_max_pitch = hyped_max_pitch.max(hyped.poses()[0].arm_l_pitch_rad);
            }
            break;
        }
    }

    for _ in 0..80 {
        calm.tick(0.05, None);
        let cp = calm.poses()[0];
        calm_max_hop = calm_max_hop.max(cp.hop_y_m);
        calm_max_pitch = calm_max_pitch.max(cp.arm_l_pitch_rad);
    }

    assert!(
        hyped_seed.is_some(),
        "expected some seed to produce visible hops with hop_enthusiasm >= 0.7"
    );
    assert_eq!(calm_max_hop, 0.0, "ambient fan should not hop");
    assert!(
        hyped_max_hop > 0.04,
        "nearby rider should trigger visible hops, got {hyped_max_hop}"
    );
    assert!(
        hyped_max_pitch > calm_max_pitch + 0.35,
        "nearby rider should raise arm energy: calm={calm_max_pitch}, hyped={hyped_max_pitch}"
    );
    assert!(
        calm_max_pitch < 0.5,
        "calm arms stay relaxed: {calm_max_pitch}"
    );
}

#[test]
fn rider_head_and_torso_tracking_sign_and_clamping() {
    let member = vec![sample_fan(FanVariant::Casual, CheerStyle::Clap, 0.0, 0.0)];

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
fn all_cheer_styles_produce_distinct_bounded_poses() {
    let styles = [
        (FanVariant::Hiker, CheerStyle::WaveBoth),
        (FanVariant::Alpine, CheerStyle::WaveRightProp),
        (FanVariant::Casual, CheerStyle::Clap),
        (FanVariant::Winter, CheerStyle::FistPump),
        (FanVariant::Photographer, CheerStyle::TakePhoto),
    ];

    for (variant, style) in styles {
        let mut crowd = Crowd::new(42, vec![sample_fan(variant, style, 0.0, 0.3)]);
        assert_pose_finite(&crowd.poses()[0]);

        let mut min_l = f32::INFINITY;
        let mut max_l = f32::NEG_INFINITY;
        let mut min_r = f32::INFINITY;
        let mut max_r = f32::NEG_INFINITY;

        for tick in 0..80 {
            crowd.tick(0.05, Some((0.0, -10.0)));
            let p = crowd.poses()[0];
            assert_pose_finite(&p);
            if tick < 35 {
                continue;
            }
            min_l = min_l.min(p.arm_l_pitch_rad);
            max_l = max_l.max(p.arm_l_pitch_rad);
            min_r = min_r.min(p.arm_r_pitch_rad);
            max_r = max_r.max(p.arm_r_pitch_rad);

            if style == CheerStyle::Clap && tick >= 35 {
                assert!(
                    (p.arm_l_yaw_rad + p.arm_r_yaw_rad).abs() < 1e-4,
                    "Clap upper-arm yaw must be mirrored: L={}, R={}",
                    p.arm_l_yaw_rad,
                    p.arm_r_yaw_rad
                );
                assert!(
                    (p.forearm_l_yaw_rad + p.forearm_r_yaw_rad).abs() < 1e-4,
                    "Clap forearm yaw must be mirrored: L={}, R={}",
                    p.forearm_l_yaw_rad,
                    p.forearm_r_yaw_rad
                );
            }
        }

        assert!(
            max_l.is_finite() && max_r.is_finite(),
            "style {:?} should reach hyped poses after warmup",
            style
        );

        match style {
            CheerStyle::WaveBoth => {
                assert!(
                    max_l > 1.9 && max_r > 1.9,
                    "WaveBoth must raise arms overhead when hyped (max_l={max_l}, max_r={max_r})"
                );
                assert!(max_l < 2.6 && max_r < 2.6);
                assert!(
                    min_l > 1.75 && min_r > 1.75,
                    "WaveBoth wave should stay mostly overhead (min_l={min_l}, min_r={min_r})"
                );
            }
            CheerStyle::WaveRightProp => {
                assert!(min_r > 1.85, "WaveRightProp must raise right prop arm");
                assert!(max_l < 1.25, "WaveRightProp left arm stays at chest height");
            }
            CheerStyle::Clap => {
                assert!(
                    min_l > 0.48 && max_l < 0.85 && min_r > 0.48 && max_r < 0.85,
                    "Clap upper arms stay pitched forward modestly"
                );
            }
            CheerStyle::FistPump => {
                assert!(
                    max_l - min_l > 0.9 && max_r - min_r > 0.9,
                    "FistPump arms should visibly surge up and down"
                );
                assert!(max_l > 2.0 && max_r > 2.0);
            }
            CheerStyle::TakePhoto => {
                assert!(
                    min_l > 0.75 && max_l < 1.05,
                    "TakePhoto keeps arms forward to frame camera"
                );
                assert!(
                    min_r > 0.75 && max_r < 1.05,
                    "TakePhoto keeps arms forward to frame camera"
                );
            }
        }
    }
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
        style: CheerStyle::WaveRightProp,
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

    // Authored river running parallel to the launch straight (heading +X along z = 0)
    // on rider-left (-Z): centre at z = -17.0, width = 20.0 => water ribbon spans
    // z in [-27.0, -7.0], so the 1.5 m bank margin reaches z = -5.5 (lateral >= 5.5 on left).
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
        // Left-side fans whose lateral offset lands on or within 1.5 m of the river ribbon.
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

        // Dry opposite-bank fans remain intact.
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

    // Water-table guard: reject fans at or below water_table_y + 0.35 m, keep dry ground above.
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
