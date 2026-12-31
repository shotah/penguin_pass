use super::*;

#[test]
fn next_cycles_all_five_modes() {
    assert_eq!(CameraMode::Chase.next(), CameraMode::Scenic);
    assert_eq!(CameraMode::Scenic.next(), CameraMode::Handlebar);
    assert_eq!(CameraMode::Handlebar.next(), CameraMode::Drone);
    assert_eq!(CameraMode::Drone.next(), CameraMode::Helicopter);
    assert_eq!(CameraMode::Helicopter.next(), CameraMode::Chase);
    assert_eq!(CameraMode::HelicopterBack.next(), CameraMode::Chase);
}

#[test]
fn label_matches_modes() {
    assert_eq!(CameraMode::Chase.label(), "Chase");
    assert_eq!(CameraMode::Scenic.label(), "Scenic");
    assert_eq!(CameraMode::Handlebar.label(), "Handlebars");
    assert_eq!(CameraMode::Drone.label(), "Drone");
    assert_eq!(CameraMode::Helicopter.label(), "Helicopter");
}

#[test]
fn from_name_accepts_known_modes() {
    assert_eq!(CameraMode::from_name("chase"), Some(CameraMode::Chase));
    assert_eq!(CameraMode::from_name("scenic"), Some(CameraMode::Scenic));
    assert_eq!(CameraMode::from_name("tv"), Some(CameraMode::Scenic));
    assert_eq!(CameraMode::from_name("broadcast"), Some(CameraMode::Scenic));
    assert_eq!(CameraMode::from_name("first"), Some(CameraMode::Handlebar));
    assert_eq!(
        CameraMode::from_name("handlebar"),
        Some(CameraMode::Handlebar)
    );
    assert_eq!(
        CameraMode::from_name("handlebars"),
        Some(CameraMode::Handlebar)
    );
    assert_eq!(CameraMode::from_name("drone"), Some(CameraMode::Drone));
    assert_eq!(
        CameraMode::from_name("helicopter"),
        Some(CameraMode::Helicopter)
    );
    assert_eq!(
        CameraMode::from_name("helicopter-back"),
        Some(CameraMode::HelicopterBack)
    );
}

#[test]
fn from_name_rejects_unknown_names() {
    assert_eq!(CameraMode::from_name(""), None);
    assert_eq!(CameraMode::from_name("Chase"), None);
    assert_eq!(CameraMode::from_name("heli"), None);
}

fn flat_chase_ctx() -> ChaseContext {
    ChaseContext {
        grade_pct: 0.0,
        look_ahead_turn_rad: 0.0,
        look_ahead_rise_m: 0.0,
        speed_mps: 8.0,
        is_trail: false,
        viaduct_weight: 0.0,
        landmark_yaw_rad: 0.0,
        time_s: 0.0,
    }
}

#[test]
fn chase_frame_baseline_on_flat_road() {
    let mut state = ChaseState::new();
    let frame = state.frame(&flat_chase_ctx(), 0.0);
    assert!((frame.back_m - 3.45).abs() < 1.0e-3);
    assert!((frame.up_m - 1.38).abs() < 1.0e-3);
    assert!((frame.right_m - 0.55).abs() < 1.0e-3);
    assert!((frame.look_ahead_m - 7.5).abs() < 1.0e-3);
    assert!((frame.look_up_m - 0.18).abs() < 1.0e-3);
    let speed_t = ((8.0_f32 - 2.0) / (20.0 - 2.0)).clamp(0.0, 1.0);
    let speed_fov = (65.0_f32 + speed_t * 10.0).clamp(62.0, 78.0);
    assert!((frame.fov - speed_fov).abs() < 1.0e-3);
    assert!((frame.look_slope_follow - 0.35).abs() < 0.02);
}

#[test]
fn chase_frame_descent_lowers_slope_follow_and_adds_clearance() {
    let mut state = ChaseState::new();
    let ctx = ChaseContext {
        grade_pct: -8.0,
        ..flat_chase_ctx()
    };
    let frame = state.frame(&ctx, 0.0);
    assert!(frame.look_slope_follow < 0.35);
    assert!(frame.up_m > 1.38);
}

#[test]
fn chase_frame_climb_raises_camera() {
    let mut state = ChaseState::new();
    let ctx = ChaseContext {
        grade_pct: 10.0,
        ..flat_chase_ctx()
    };
    let frame = state.frame(&ctx, 0.0);
    assert!(frame.up_m > 1.38);
    assert!(frame.back_m < 3.45);
    assert!(frame.look_slope_follow < 0.22);
    assert!(frame.look_slope_follow > 0.08);
}

#[test]
fn chase_frame_climb_does_not_aim_up_the_rise() {
    let mut flat = ChaseState::new();
    let flat_frame = flat.frame(&flat_chase_ctx(), 0.0);
    let mut climb = ChaseState::new();
    let climb_frame = climb.frame(
        &ChaseContext {
            grade_pct: 10.0,
            look_ahead_rise_m: 3.8,
            ..flat_chase_ctx()
        },
        0.0,
    );
    assert!(climb_frame.look_up_m > flat_frame.look_up_m);
    assert!(climb_frame.look_up_m < flat_frame.look_up_m + 0.12);
}

#[test]
fn chase_frame_corner_swing_and_apex_look() {
    let mut state = ChaseState::new();
    let ctx = ChaseContext {
        look_ahead_turn_rad: 0.5,
        ..flat_chase_ctx()
    };
    let frame = state.frame(&ctx, 0.0);
    assert!(frame.right_m < 0.55);
    assert!(frame.look_right_m > 0.0);

    let mut trail = ChaseState::new();
    let trail_ctx = ChaseContext {
        look_ahead_turn_rad: 0.5,
        is_trail: true,
        ..flat_chase_ctx()
    };
    let trail_frame = trail.frame(&trail_ctx, 0.0);
    assert!(trail_frame.right_m > frame.right_m);
    assert!(trail_frame.look_right_m < frame.look_right_m);
}

#[test]
fn chase_frame_viaduct_and_speed_adjust_fov() {
    let mut state = ChaseState::new();
    let viaduct = state.frame(
        &ChaseContext {
            viaduct_weight: 1.0,
            ..flat_chase_ctx()
        },
        0.0,
    );
    assert!(viaduct.back_m > 3.45);
    assert!(viaduct.up_m > 1.38);
    assert!(viaduct.fov > 65.0);

    let mut fast = ChaseState::new();
    let fast_frame = fast.frame(
        &ChaseContext {
            speed_mps: 20.0,
            ..flat_chase_ctx()
        },
        0.0,
    );
    assert!((fast_frame.fov - 75.0).abs() < 1.0e-3);
}

#[test]
fn chase_frame_slow_climb_fov_stays_at_base() {
    let mut state = ChaseState::new();
    let frame = state.frame(
        &ChaseContext {
            grade_pct: 10.0,
            speed_mps: 3.0,
            ..flat_chase_ctx()
        },
        0.0,
    );
    assert!(frame.fov >= 65.0);
}

#[test]
fn viaduct_weight_at_zero_far_from_span() {
    let crossings = [CrossingSpan {
        start_m: 1000.0,
        length_m: 40.0,
        drop_m: 12.0,
    }];
    let w = CrossingSpan::viaduct_weight_at(0.0, 5000.0, &crossings);
    assert!(w < 1.0e-4);
}

#[test]
fn viaduct_weight_at_ramps_on_approach() {
    let crossings = [CrossingSpan {
        start_m: 100.0,
        length_m: 30.0,
        drop_m: 10.0,
    }];
    let far = CrossingSpan::viaduct_weight_at(60.0, 0.0, &crossings);
    let mid = CrossingSpan::viaduct_weight_at(90.0, 0.0, &crossings);
    let on = CrossingSpan::viaduct_weight_at(110.0, 0.0, &crossings);
    assert!(far < mid);
    assert!(mid < on);
    assert!((on - 1.0).abs() < 1.0e-4);
}

#[test]
fn viaduct_weight_at_short_creek_bridge_is_gentler() {
    let tall = [CrossingSpan {
        start_m: 50.0,
        length_m: 30.0,
        drop_m: 10.0,
    }];
    let creek = [CrossingSpan {
        start_m: 50.0,
        length_m: 6.0,
        drop_m: 2.0,
    }];
    let w_tall = CrossingSpan::viaduct_weight_at(50.0, 0.0, &tall);
    let w_creek = CrossingSpan::viaduct_weight_at(50.0, 0.0, &creek);
    assert!((w_tall - 1.0).abs() < 1.0e-4);
    assert!((w_creek - 0.35).abs() < 1.0e-4);
    assert!(w_creek < w_tall);
}

#[test]
fn viaduct_weight_at_handles_loop_wrap() {
    let crossings = [CrossingSpan {
        start_m: 20.0,
        length_m: 25.0,
        drop_m: 9.0,
    }];
    let w = CrossingSpan::viaduct_weight_at(5.0, 100.0, &crossings);
    assert!(w > 0.2);
}

#[test]
fn landmark_glance_yaw_right_and_left() {
    let spots_right = [ScenicSpot {
        x: 18.0,
        z: -55.0,
        distance_m: 120.0,
        reveal_m: 100.0,
        prominence: 1.0,
    }];
    let yaw_r = ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 110.0, 0.0, &spots_right);
    assert!(yaw_r > 0.0);
    assert!(yaw_r <= 0.22);

    let spots_left = [ScenicSpot {
        x: -18.0,
        z: -55.0,
        distance_m: 120.0,
        reveal_m: 100.0,
        prominence: 1.0,
    }];
    let yaw_l = ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 110.0, 0.0, &spots_left);
    assert!(yaw_l < 0.0);
    assert!(yaw_l >= -0.22);
}

#[test]
fn landmark_glance_yaw_ignores_behind_and_outside_window() {
    let behind = [ScenicSpot {
        x: 0.0,
        z: 30.0,
        distance_m: 50.0,
        reveal_m: 40.0,
        prominence: 1.0,
    }];
    assert!(
        ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 45.0, 0.0, &behind).abs() < 1.0e-4
    );

    let early = [ScenicSpot {
        x: 15.0,
        z: -20.0,
        distance_m: 200.0,
        reveal_m: 190.0,
        prominence: 1.0,
    }];
    assert!(ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 50.0, 0.0, &early).abs() < 1.0e-4);
}

#[test]
fn free_look_add_delta_wraps_yaw_and_clamps_pitch() {
    let mut look = FreeLook::new();
    look.add_delta(PI, 0.5);
    assert!(look.yaw_rad <= PI);
    assert!(look.yaw_rad >= -PI);
    assert!(look.pitch_rad <= FREE_LOOK_PITCH_MAX_RAD);

    look.add_delta(0.0, -2.0);
    assert!((look.pitch_rad - FREE_LOOK_PITCH_MIN_RAD).abs() < 1.0e-4);
}

#[test]
fn free_look_recenters_after_idle() {
    let mut look = FreeLook::new();
    look.add_delta(0.4, 0.2);
    for _ in 0..200 {
        look.step(0.1);
    }
    assert!(!look.is_active());
    assert!(look.yaw_rad.abs() < 1.0e-3);
    assert!(look.pitch_rad.abs() < 1.0e-3);
}

#[test]
fn free_look_looking_back_overrides_yaw() {
    let mut look = FreeLook::new();
    look.add_delta(0.2, 0.1);
    look.set_looking_back(true);
    assert!((look.effective_yaw_rad() - PI).abs() < 1.0e-4);
    assert!(look.effective_pitch_rad().abs() < 1.0e-4);
    assert_eq!(look.handlebar_angles(), (PI, 0.0));
}

#[test]
fn free_look_apply_preserves_radius_and_clamps_height() {
    let base = flat_chase_frame();
    let mut look = FreeLook::new();
    look.add_delta(std::f32::consts::FRAC_PI_2, -0.3);
    let adjusted = look.apply_to_aerial(base);
    let r0 = (base.right_m * base.right_m + base.back_m * base.back_m).sqrt();
    let r1 = (adjusted.right_m * adjusted.right_m + adjusted.back_m * adjusted.back_m).sqrt();
    assert!((r0 - r1).abs() < 1.0e-3);
    assert!(adjusted.up_m >= 0.75);
}

fn simple_chase_aerial() -> AerialFrame {
    AerialFrame {
        right_m: 0.55,
        up_m: 1.38,
        back_m: 3.45,
        look_right_m: 0.0,
        look_up_m: 0.18,
        look_ahead_m: 7.5,
        look_slope_follow: 0.35,
        fov: 65.0,
        roll_rad: 0.0,
    }
}

#[test]
fn free_look_yaw_pi_half_looks_right_across_rider() {
    let base = simple_chase_aerial();
    let mut look = FreeLook::new();
    look.add_delta(std::f32::consts::FRAC_PI_2, 0.0);
    let adjusted = look.apply_to_aerial(base);
    assert!(adjusted.right_m < 0.0, "camera orbits to rider's left");
    assert!(
        adjusted.look_right_m > 0.0,
        "look target shifts to rider's right"
    );
}

#[test]
fn free_look_pitch_tilts_aim_up_and_down() {
    let base = simple_chase_aerial();
    let neutral = FreeLook::new().apply_to_aerial(base);
    let neutral_tilt = neutral.look_up_m - neutral.up_m;

    let mut look_up = FreeLook::new();
    look_up.add_delta(0.0, 0.35);
    let pitched_up = look_up.apply_to_aerial(base);
    let up_tilt = pitched_up.look_up_m - pitched_up.up_m;
    assert!(up_tilt > neutral_tilt + 0.15);
    assert!(pitched_up.up_m >= 0.75);

    let mut look_down = FreeLook::new();
    look_down.add_delta(0.0, -0.28);
    let pitched_down = look_down.apply_to_aerial(base);
    let down_tilt = pitched_down.look_up_m - pitched_down.up_m;
    assert!(down_tilt < neutral_tilt - 0.1);
    assert!(pitched_down.up_m >= 0.75);
}

fn flat_chase_frame() -> AerialFrame {
    ChaseState::new().frame(&flat_chase_ctx(), 0.0)
}

#[test]
fn scenic_director_cycles_five_shots_and_cuts() {
    let mut director = ScenicDirector::new();
    let (_, cut0) = director.step(1.0, 0.0);
    assert!(!cut0);
    let (_, cut_mid) = director.step(11.0, 0.0);
    assert!(cut_mid);
    assert_eq!(director.shot_index, 1);

    let mut all = ScenicDirector::new();
    for _ in 0..5 {
        let start = all.shot_index;
        let (_, cut) = all.step(f64::from(SCENIC_SHOT_DURATION_S), 0.0);
        assert!(cut);
        assert_eq!(all.shot_index, (start + 1) % 5);
    }
    assert_eq!(all.shot_index, 0);
}

#[test]
fn scenic_director_respects_non_positive_dt() {
    let mut director = ScenicDirector::new();
    let before = director.shot_elapsed_s;
    let (_, cut) = director.step(0.0, 0.0);
    assert!(!cut);
    assert!((director.shot_elapsed_s - before).abs() < 1.0e-6);
}

#[test]
fn scenic_director_front_shot_viaduct_pulls_ahead_and_looks_back() {
    let mut director = ScenicDirector::new();
    director.shot_index = 1;
    let (neutral, _) = director.step(0.0, 0.0);
    assert!(neutral.back_m < 0.0);
    assert!(neutral.look_ahead_m < 0.0);

    let (viaduct, _) = director.step(0.0, 1.0);
    assert!(viaduct.back_m < neutral.back_m);
    assert!(viaduct.look_ahead_m < neutral.look_ahead_m);
    assert!(viaduct.back_m < 0.0);
    assert!(viaduct.look_ahead_m < 0.0);
    assert!(viaduct.up_m > neutral.up_m);
}

#[test]
fn drone_zero_is_behind_rider() {
    let frame = drone_frame(0.0);
    assert!((frame.right_m - 0.0).abs() < 1.0e-4);
    assert!((frame.back_m - DRONE_RADIUS_M).abs() < 1.0e-4);
    assert!((frame.up_m - DRONE_HEIGHT_M).abs() < 1.0e-4);
    assert!((frame.look_up_m - 1.15).abs() < 1.0e-4);
    assert!((frame.look_slope_follow - 0.0).abs() < 1.0e-4);
}

#[test]
fn drone_quarter_turn_is_to_the_right() {
    let frame = drone_frame(std::f32::consts::FRAC_PI_2);
    assert!((frame.right_m - DRONE_RADIUS_M).abs() < 1.0e-4);
    assert!(frame.back_m.abs() < 1.0e-4);
}

#[test]
fn drone_keeps_horizontal_radius() {
    for angle in [0.25_f32, 0.9, 1.7, 3.1, 5.0] {
        let frame = drone_frame(angle);
        let dist = (frame.right_m * frame.right_m + frame.back_m * frame.back_m).sqrt();
        assert!((dist - DRONE_RADIUS_M).abs() < 1.0e-4);
    }
}

#[test]
fn advance_drone_orbit_respects_dt() {
    let start = 0.5_f32;
    let step = TAU / DRONE_ORBIT_S;
    let after_one = advance_drone_orbit(start, 1.0);
    assert!((after_one - (start + step)).abs() < 1.0e-4);
    assert!((advance_drone_orbit(start, 0.0) - start).abs() < 1.0e-4);
    assert!((advance_drone_orbit(start, -1.0) - start).abs() < 1.0e-4);
}

#[test]
fn helicopter_is_higher_and_looks_ahead() {
    let heli = helicopter_frame();
    let drone = drone_frame(0.0);
    assert!(heli.up_m > drone.up_m);
    assert!(heli.back_m > 16.0);
    assert!(heli.look_ahead_m > 0.0);
    assert!((heli.look_slope_follow - 1.0).abs() < 1.0e-4);
    let back = helicopter_back_frame();
    assert!(back.look_ahead_m < 0.0);
    assert!(back.back_m < 0.0);
}

#[test]
fn yaw_follow_moves_partway_in_one_tau() {
    let mut yaw = YawFollow::new();
    let start = 0.0_f32;
    let target = 1.0_f32;
    let _ = yaw.follow(start, 0.0, TRAIL_CAMERA_YAW_TAU_S);
    let after = yaw.follow(
        target,
        f64::from(TRAIL_CAMERA_YAW_TAU_S),
        TRAIL_CAMERA_YAW_TAU_S,
    );
    let blend = exp_follow_blend(f64::from(TRAIL_CAMERA_YAW_TAU_S), TRAIL_CAMERA_YAW_TAU_S);
    let expected = start + (target - start) * blend;
    assert!((after - expected).abs() < 1.0e-4);
    assert!(after > 0.0 && after < target);
}

#[test]
fn yaw_follow_short_path_across_pi_seam() {
    let mut yaw = YawFollow::new();
    let west_of_pi = PI - 0.1;
    let _ = yaw.follow(west_of_pi, 0.0, TRAIL_CAMERA_YAW_TAU_S);
    let east_of_neg_pi = -PI + 0.1;
    let after = yaw.follow(
        east_of_neg_pi,
        f64::from(TRAIL_CAMERA_YAW_TAU_S),
        TRAIL_CAMERA_YAW_TAU_S,
    );
    assert!((after - west_of_pi).abs() < 0.25);
    assert!((after - east_of_neg_pi).abs() > 1.0);
}

#[test]
fn trail_corner_lean_stays_within_clamp() {
    let huge = trail_corner_lean(50.0, 20.0, 0.5);
    assert!((-0.18..=0.18).contains(&huge));
    let lane = trail_corner_lean(0.0, 0.0, 0.9);
    assert!((-0.18..=0.18).contains(&lane));
}

#[test]
fn trail_turn_filter_softens_weaving_turn() {
    let mut filter = ExpFollow::new();
    let raw_peak = 0.8_f32;
    let _ = filter.follow(raw_peak, 0.0, TRAIL_TURN_TAU_S);
    let step = f64::from(TRAIL_TURN_TAU_S) / 10.0;
    for i in 0..30 {
        let target = if i % 2 == 0 { -raw_peak } else { raw_peak };
        filter.follow(target, step, TRAIL_TURN_TAU_S);
    }
    let smoothed = filter.follow(raw_peak, step, TRAIL_TURN_TAU_S);
    assert!(smoothed.abs() < raw_peak * 0.5);
}

#[test]
fn road_bank_deadzone_sweeper_and_hairpin_taper() {
    // Straight and near-straights stay completely flat.
    assert_eq!(road_bank_rad(0.0), 0.0);
    assert_eq!(road_bank_rad(0.0007), 0.0);
    assert_eq!(road_bank_rad(-0.0007), 0.0);
    assert_eq!(road_bank_rad(f32::NAN), 0.0);
    assert_eq!(road_bank_rad(f32::INFINITY), 0.0);

    // Medium/fast alpine sweepers (R = 90..350 m) bank smoothly up to +-0.105 rad.
    let wide_sweeper = road_bank_rad(1.0 / 350.0);
    assert!(
        wide_sweeper > 0.04 && wide_sweeper < 0.105,
        "{wide_sweeper}"
    );
    let mid_sweeper = road_bank_rad(1.0 / 150.0);
    assert!((mid_sweeper - 0.105).abs() < 1.0e-5, "{mid_sweeper}");
    let pass_hairpin = road_bank_rad(1.0 / 92.0);
    assert!((pass_hairpin - 0.105).abs() < 1.0e-5, "{pass_hairpin}");

    // Ultra-tight slow hairpins (R < 45 m) taper gently back down toward ~0.045 rad.
    let tight_hairpin = road_bank_rad(1.0 / 25.0);
    assert!(
        tight_hairpin > 0.045 && tight_hairpin < mid_sweeper,
        "{tight_hairpin}"
    );
    let ultra_tight = road_bank_rad(1.0 / 15.0);
    assert!((ultra_tight - 0.045).abs() < 1.0e-5, "{ultra_tight}");

    // Antisymmetric: left turns carry negative bank, right turns positive bank.
    for k in [0.002_f32, 1.0 / 150.0, 1.0 / 25.0, 1.0 / 15.0] {
        assert!((road_bank_rad(-k) + road_bank_rad(k)).abs() < 1.0e-6);
    }
}

#[test]
fn road_corner_lean_scales_with_speed_and_curvature_and_clamps() {
    // Straight road with zero lane lean stays upright.
    assert_eq!(road_corner_lean_rad(0.0, 12.0, 0.0), 0.0);
    assert_eq!(road_corner_lean_rad(f32::NAN, 12.0, 0.0), 0.0);

    // Right turn (positive curvature) leans right (positive), matching lane_lean_rad.
    let slow = road_corner_lean_rad(1.0 / 100.0, 4.0, 0.0);
    let fast = road_corner_lean_rad(1.0 / 100.0, 16.0, 0.0);
    assert!(slow > 0.0);
    assert!(fast > slow * 8.0, "slow={slow} fast={fast}");

    // Left turn (negative curvature) leans left (negative) symmetrically.
    let left = road_corner_lean_rad(-1.0 / 100.0, 16.0, 0.0);
    assert!((left + fast).abs() < 1.0e-6);

    // Combines with lane_lean_rad in the same sign convention.
    let with_lane = road_corner_lean_rad(1.0 / 100.0, 10.0, 0.08);
    let without_lane = road_corner_lean_rad(1.0 / 100.0, 10.0, 0.0);
    assert!((with_lane - (without_lane + 0.08)).abs() < 1.0e-5);

    // Extreme descent speed clamps strictly to +-0.46 rad.
    let max_right = road_corner_lean_rad(1.0 / 30.0, 25.0, 0.2);
    assert!((max_right - 0.46).abs() < 1.0e-6);
    let max_left = road_corner_lean_rad(-1.0 / 30.0, 25.0, -0.2);
    assert!((max_left + 0.46).abs() < 1.0e-6);
}

#[test]
fn chase_corner_roll_ramps_above_4_mps_and_clamps() {
    // Zero roll at or below 4.0 m/s.
    assert_eq!(chase_corner_roll_rad(0.105, 0.25, 0.0), 0.0);
    assert_eq!(chase_corner_roll_rad(0.105, 0.25, 4.0), 0.0);
    assert_eq!(chase_corner_roll_rad(0.105, 0.25, f32::NAN), 0.0);

    // Smooth ramp above 4.0 m/s.
    let medium = chase_corner_roll_rad(0.105, 0.12, 8.0);
    let fast = chase_corner_roll_rad(0.105, 0.12, 15.0);
    assert!(medium > 0.0 && medium < fast);
    let expected_fast = 0.105 * 0.35 + 0.12 * 0.14;
    assert!((fast - expected_fast).abs() < 1.0e-5);

    // Left turn produces matching negative roll.
    let left = chase_corner_roll_rad(-0.105, -0.12, 15.0);
    assert!((left + fast).abs() < 1.0e-6);

    // Strictly clamped to +-0.085 rad even under extreme inputs.
    let clamped_pos = chase_corner_roll_rad(0.5, 0.46, 22.0);
    assert!((clamped_pos - 0.085).abs() < 1.0e-6);
    let clamped_neg = chase_corner_roll_rad(-0.5, -0.46, 22.0);
    assert!((clamped_neg + 0.085).abs() < 1.0e-6);

    // ChaseState::frame keeps roll_rad == 0.0 on flat straights and rolls gently in corners.
    let mut flat = ChaseState::new();
    assert_eq!(flat.frame(&flat_chase_ctx(), 0.0).roll_rad, 0.0);
    let mut turning = ChaseState::new();
    let right_turn = turning.frame(
        &ChaseContext {
            look_ahead_turn_rad: 0.4,
            speed_mps: 14.0,
            ..flat_chase_ctx()
        },
        0.0,
    );
    assert!(right_turn.roll_rad > 0.0 && right_turn.roll_rad <= 0.085);
}
