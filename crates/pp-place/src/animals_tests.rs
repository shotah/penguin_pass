use super::*;
use std::f32::consts::FRAC_PI_2;

impl Herd {
    fn test_prepare_walk(&mut self, index: usize, target_x: f32, target_z: f32) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Walking;
        a.creeping = false;
        a.graze = 0.0;
        a.gait_blend = 1.0;
        a.target_x = target_x;
        a.target_z = target_z;
        a.activity_timer_s = 20.0;
    }

    fn test_prepare_idle(&mut self, index: usize, yaw_rad: f32) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Idle;
        a.yaw_rad = yaw_rad;
        a.head_yaw_rad = 0.0;
        a.activity_timer_s = 30.0;
    }

    fn test_position(&self, index: usize) -> (f32, f32) {
        let a = &self.animals[index];
        (a.x, a.z)
    }

    fn test_stop_walking(&mut self, index: usize) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Idle;
        a.activity_timer_s = 30.0;
        a.stance_m = 0.0;
    }

    fn test_reset_head_yaw(&mut self, index: usize) {
        self.animals[index].head_yaw_rad = 0.0;
    }
}

fn demo_bounds() -> PastureBounds {
    PastureBounds {
        min_x: -12.0,
        max_x: 12.0,
        min_z: -12.0,
        max_z: 12.0,
        obstacles: vec![ObstacleDisc {
            x: 0.0,
            z: 0.0,
            radius_m: 1.5,
        }],
    }
}

fn demo_patch() -> HeightPatch {
    HeightPatch::sample(-12.0, -12.0, 1.0, 25, 25, |x, _z| {
        let road = x.abs() < 1.2;
        (0.02 * x, !road)
    })
}

fn species_mix() -> Vec<AnimalSpecies> {
    vec![
        AnimalSpecies::CowHolstein,
        AnimalSpecies::CowBrown,
        AnimalSpecies::Sheep,
        AnimalSpecies::Pig,
        AnimalSpecies::Sheep,
    ]
}

#[test]
fn determinism_same_seed_matches() {
    let bounds = demo_bounds();
    let patch = demo_patch();
    let list = species_mix();
    let mut a = Herd::new(0xBEEF, &list, bounds.clone(), patch.clone());
    let mut b = Herd::new(0xBEEF, &list, bounds, patch);
    assert_eq!(a.poses(), b.poses());
    for _ in 0..40 {
        a.tick(0.1, None);
        b.tick(0.1, None);
    }
    assert_eq!(a.poses(), b.poses());
}

#[test]
fn safety_bounds_obstacles_and_road() {
    let bounds = demo_bounds();
    let patch = demo_patch();
    let list = species_mix();
    let mut herd = Herd::new(99, &list, bounds.clone(), patch.clone());
    let margin = 0.05;
    let mut t = 0.0_f32;
    while t < 120.0 {
        herd.tick(0.1, Some((8.0, -4.0)));
        for pose in herd.poses() {
            assert!(
                bounds.contains(pose.x, pose.z, pose.species.radius_m()),
                "out of bounds at t={t}"
            );
            assert!(patch.is_walkable(pose.x, pose.z), "unwalkable at t={t}");
            for disc in &bounds.obstacles {
                let dx = pose.x - disc.x;
                let dz = pose.z - disc.z;
                let need = disc.radius_m + margin;
                assert!(dx * dx + dz * dz >= need * need, "inside obstacle at t={t}");
            }
            assert!(pose.y.is_finite());
        }
        t += 0.1;
    }
}

#[test]
fn state_transitions_and_grazing_head_pitch() {
    let bounds = demo_bounds();
    let patch = demo_patch();
    let list = species_mix();
    let mut herd = Herd::new(42, &list, bounds, patch);
    let mut saw_grazing = false;
    let mut saw_idle = false;
    let mut saw_walking = false;
    let mut grazing_negative = false;
    for _ in 0..3000 {
        herd.tick(0.1, None);
        for pose in herd.poses() {
            match pose.activity {
                AnimalActivity::Grazing => {
                    saw_grazing = true;
                    if pose.head_pitch_rad < -0.3 {
                        grazing_negative = true;
                    }
                }
                AnimalActivity::Idle => saw_idle = true,
                AnimalActivity::Walking => saw_walking = true,
            }
        }
    }
    assert!(saw_grazing && saw_idle && saw_walking);
    assert!(grazing_negative);
}

#[test]
fn quadruped_gait_phase_and_damp() {
    let bounds = PastureBounds {
        min_x: -20.0,
        max_x: 20.0,
        min_z: -20.0,
        max_z: 20.0,
        obstacles: vec![],
    };
    let patch = HeightPatch::flat(-20.0, -20.0, 20.0, 20.0);
    let list = vec![AnimalSpecies::CowHolstein];
    let mut herd = Herd::new(7, &list, bounds, patch);
    let (sx, sz) = herd.test_position(0);
    let (tx, tz) = (sx + 8.0, sz - 10.0);
    let start_dist = ((tx - sx).powi(2) + (tz - sz).powi(2)).sqrt();
    herd.test_prepare_walk(0, tx, tz);
    let mut max_leg = 0.0_f32;
    let mut phases_differ = false;
    for _ in 0..70 {
        herd.tick(0.1, None);
        if let Some(p) = herd.poses().first() {
            max_leg = max_leg.max(p.leg_fl_pitch_rad.abs());
            max_leg = max_leg.max(p.leg_fr_pitch_rad.abs());
            let legs = [
                p.leg_fl_pitch_rad,
                p.leg_fr_pitch_rad,
                p.leg_bl_pitch_rad,
                p.leg_br_pitch_rad,
            ];
            if legs.iter().any(|v| v.abs() > 0.05) {
                let same = legs[0].abs() - legs[2].abs();
                if same.abs() > 0.02 {
                    phases_differ = true;
                }
            }
        }
    }
    let (ex, ez) = herd.test_position(0);
    let end_dist = ((tx - ex).powi(2) + (tz - ez).powi(2)).sqrt();
    assert!(
        end_dist < start_dist - 1.5,
        "animal should walk toward target: start_dist={start_dist}, end_dist={end_dist}"
    );
    assert!(max_leg > 0.05);
    assert!(phases_differ);
    herd.test_stop_walking(0);
    for _ in 0..30 {
        herd.tick(0.1, None);
    }
    if let Some(p) = herd.poses().first() {
        assert!(p.leg_fl_pitch_rad.abs() < 0.08);
        assert!(p.leg_fr_pitch_rad.abs() < 0.08);
        assert!(p.leg_bl_pitch_rad.abs() < 0.08);
        assert!(p.leg_br_pitch_rad.abs() < 0.08);
    }
}

#[test]
fn rider_awareness_head_yaw() {
    let bounds = PastureBounds {
        min_x: -15.0,
        max_x: 15.0,
        min_z: -15.0,
        max_z: 15.0,
        obstacles: vec![],
    };
    let patch = HeightPatch::flat(-15.0, -15.0, 15.0, 15.0);
    let list = vec![AnimalSpecies::Sheep];
    let mut herd = Herd::new(1, &list, bounds, patch);
    let (ax, az) = herd.test_position(0);
    herd.test_prepare_idle(0, 0.0);
    // Facing -Z: left is -X (positive head_yaw_rad), right is +X (negative head_yaw_rad).
    let rider_left = (ax - 6.0, az);
    for _ in 0..40 {
        herd.tick(0.1, Some(rider_left));
    }
    let yaw_left = herd.poses()[0].head_yaw_rad;
    herd.test_reset_head_yaw(0);
    let rider_right = (ax + 6.0, az);
    for _ in 0..40 {
        herd.tick(0.1, Some(rider_right));
    }
    let yaw_right = herd.poses()[0].head_yaw_rad;
    assert!(
        yaw_left > 0.15,
        "rider on left (-X) should produce positive head_yaw_rad, got {yaw_left}"
    );
    assert!(
        yaw_right < -0.15,
        "rider on right (+X) should produce negative head_yaw_rad, got {yaw_right}"
    );
}

#[test]
fn height_patch_interp_and_slope_sign() {
    let patch = HeightPatch::sample(0.0, 0.0, 1.0, 3, 3, |x, z| (x + z, true));
    let h = patch.height(1.2, 0.4);
    assert!((h - 1.6).abs() < 0.01);

    // Uphill toward -Z: facing -Z (yaw = 0) should pitch nose up (+X rotation > 0).
    let patch_uphill_neg_z = HeightPatch::sample(-2.0, -2.0, 1.0, 5, 5, |_x, z| {
        let y = -0.15 * z;
        (y, true)
    });
    let (pitch, roll) = patch_uphill_neg_z.slope_for_heading(0.0, 0.0, 0.0, 1.0);
    assert!(
        pitch > 0.05,
        "uphill toward -Z should pitch nose up, got {pitch}"
    );
    assert!(roll.abs() < 1e-4, "flat side slope should have ~0 roll");

    // Higher on +X (right side when yaw = 0): roll around +Z must be positive (lifts +X up).
    let patch_right_up = HeightPatch::sample(-2.0, -2.0, 1.0, 5, 5, |x, _z| {
        let y = 0.2 * x;
        (y, true)
    });
    let (pitch_r, roll_r) = patch_right_up.slope_for_heading(0.0, 0.0, 0.0, 1.0);
    assert!(pitch_r.abs() < 1e-4);
    assert!(
        roll_r > 0.1,
        "higher terrain on animal's right (+X) should yield positive roll_z, got {roll_r}"
    );

    // Facing -X (yaw = +PI/2): right vector is (0, -1) = -Z, so uphill -Z is higher on right.
    let (pitch_rot, roll_rot) = patch_uphill_neg_z.slope_for_heading(0.0, 0.0, FRAC_PI_2, 1.0);
    assert!(pitch_rot.abs() < 1e-4);
    assert!(
        roll_rot > 0.05,
        "at yaw=+PI/2, higher terrain at -Z (right side) should yield positive roll_z, got {roll_rot}"
    );

    assert!(!patch.height(f32::NAN, 0.0).is_nan());
    let unwalk = HeightPatch::sample(0.0, 0.0, 1.0, 2, 2, |_, z| {
        if z > 0.5 { (0.0, false) } else { (0.0, true) }
    });
    assert!(!unwalk.is_walkable(0.0, 1.0));
    assert!(!unwalk.is_walkable(-1.0, 0.0));
    assert!(!unwalk.is_walkable(5.0, 0.0));
}

#[test]
fn edge_cases_empty_and_dt_clamp() {
    let bounds = demo_bounds();
    let patch = demo_patch();
    let empty = Herd::new(0, &[], bounds.clone(), patch.clone());
    assert!(empty.is_empty());
    assert_eq!(empty.len(), 0);
    let blocked = HeightPatch::sample(-5.0, -5.0, 1.0, 3, 3, |_x, _z| (0.0, false));
    let skipped = Herd::new(0, &species_mix(), bounds.clone(), blocked);
    assert!(skipped.is_empty());
    let mut herd = Herd::new(11, &[AnimalSpecies::Pig], bounds, patch);
    herd.tick(0.0, None);
    herd.tick(-1.0, None);
    herd.tick(f32::NAN, None);
    for p in herd.poses() {
        assert!(p.x.is_finite() && p.y.is_finite() && p.z.is_finite());
    }
    herd.tick(5.0, None);
    for p in herd.poses() {
        assert!(p.x.is_finite() && p.y.is_finite() && p.z.is_finite());
    }
}

fn open_field(list: &[AnimalSpecies], seed: u64) -> Herd {
    let bounds = PastureBounds {
        min_x: -20.0,
        max_x: 20.0,
        min_z: -20.0,
        max_z: 20.0,
        obstacles: vec![],
    };
    Herd::new(
        seed,
        list,
        bounds,
        HeightPatch::flat(-20.0, -20.0, 20.0, 20.0),
    )
}

#[test]
fn planted_hoof_keeps_pace_with_the_ground() {
    // Over a tenth of the cycle a planted hoof slides back a tenth of a stride.
    let [a, up, _] = footfall(0.2);
    let [b, _, _] = footfall(0.3);
    assert_eq!(up, 0.0);
    assert!(((a - b) * STANCE - 0.1).abs() < 1e-5);
    for k in 0..100 {
        let u = k as f32 / 100.0;
        let down = FOOTFALL
            .iter()
            .filter(|f| (u - **f).rem_euclid(1.0) < STANCE)
            .count();
        assert!(down >= 2, "only {down} hooves down at {u}");
    }
}

#[test]
fn herd_mostly_grazes_and_eases_between_poses() {
    let mut herd = open_field(&species_mix(), 5);
    let mut grazing = 0;
    let mut last = herd.poses().to_vec();
    for _ in 0..3000 {
        herd.tick(0.05, None);
        for (now, before) in herd.poses().iter().zip(&last) {
            grazing += usize::from(now.activity == AnimalActivity::Grazing);
            assert!((now.graze - before.graze).abs() < 0.1);
            for (l, m) in now.legs.iter().zip(&before.legs) {
                assert!(l.knee_rad.is_finite());
                assert!((l.hip_rad - m.hip_rad).abs() < 0.3, "leg popped");
            }
        }
        last = herd.poses().to_vec();
    }
    assert!(grazing > 3000 * 5 / 2, "grazed {grazing} of 15000");
}

#[test]
fn walker_stops_short_of_a_neighbour() {
    let mut herd = open_field(&[AnimalSpecies::CowBrown, AnimalSpecies::CowBrown], 3);
    for (i, z) in [(0, 5.0), (1, 0.0)] {
        herd.animals[i].x = 0.0;
        herd.animals[i].z = z;
        herd.test_prepare_idle(i, 0.0);
    }
    herd.test_prepare_walk(0, 0.0, -10.0);
    for _ in 0..100 {
        herd.tick(0.1, None);
    }
    assert_eq!(herd.poses()[0].activity, AnimalActivity::Grazing);
    assert!(herd.poses()[0].z > 2.5);
}
