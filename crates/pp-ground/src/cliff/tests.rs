use super::*;
use crate::heightfield::Cliff;
use crate::relief;
use pp_theme::Theme;

fn straight_field() -> (Field, f32) {
    let samples: Vec<[f32; 3]> = (-100..=500)
        .step_by(4)
        .map(|z| [0.0_f32, 50.0, z as f32])
        .collect();
    let mut field = Field::new(&samples, 7);
    field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
    let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;
    (field, base_y)
}

fn left_cliff(base_y: f32) -> Cliff {
    Cliff {
        x: 0.0,
        z: 200.0,
        dir_x: 0.0,
        dir_z: 1.0,
        base_y,
        slope_y: 0.0,
        half_length_m: 40.0,
        cliff_side: -1,
        toe_m: 6.8,
        crest_m: 28.0,
        crest_height_m: 22.0,
        slope_limit: 1.20,
        fade_m: 48.0,
        span_xz: Vec::new(),
    }
}

#[test]
fn designed_cliff_raises_or_steepens_the_face_and_protects_the_carriageway() {
    let (mut field, base_y) = straight_field();
    let centre_z = 200.0_f32;
    let cliff = left_cliff(base_y);
    let carriage = [-4.0_f32, 0.0, 4.0];
    let natural_road: Vec<f32> = carriage
        .iter()
        .map(|&x| field.height(x, centre_z))
        .collect();
    let natural_toe = field.height(cliff.toe_m, centre_z);
    let natural_crest = field.height(cliff.crest_m, centre_z);
    let natural_mid = field.height(0.5 * (cliff.toe_m + cliff.crest_m), centre_z);
    let natural_slope = (natural_crest - natural_toe) / (cliff.crest_m - cliff.toe_m);

    field.set_cliffs(vec![cliff.clone()]);

    for (&x, &nat) in carriage.iter().zip(&natural_road) {
        let h = field.height(x, centre_z);
        assert!(
            (h - nat).abs() < 1.0e-4,
            "carriageway at x={x} must stay protected ({h:.4} vs {nat:.4})"
        );
    }
    let toe_h = field.height(cliff.toe_m, centre_z);
    assert!(
        (toe_h - natural_toe).abs() < 1.0e-4,
        "toe must stay at the natural roadside ({toe_h:.4} vs {natural_toe:.4})"
    );

    let crest_h = field.height(cliff.crest_m, centre_z);
    let mid_x = 0.5 * (cliff.toe_m + cliff.crest_m);
    let mid_h = field.height(mid_x, centre_z);
    assert!(
        crest_h > natural_crest + 4.0 || mid_h > natural_mid + 2.0,
        "cliff should raise or steepen the face (crest {crest_h:.2} vs {natural_crest:.2}, mid {mid_h:.2} vs {natural_mid:.2})"
    );
    let designed_slope = (crest_h - toe_h) / (cliff.crest_m - cliff.toe_m);
    assert!(
        designed_slope > natural_slope + 0.15,
        "face should steepen ({designed_slope:.3} vs natural {natural_slope:.3})"
    );

    let filled = field.cliff(cliff.crest_m, centre_z, natural_crest);
    assert_eq!(
        filled,
        field.with_cliffs(cliff.crest_m, centre_z, natural_crest),
        "cliff is the authored-face operator"
    );
    assert!(
        filled >= natural_crest,
        "cliff fill never lowers the face ({filled:.2} vs {natural_crest:.2})"
    );
}

#[test]
fn designed_cliff_never_buries_a_nearby_switchback_leg() {
    let mut samples = Vec::new();
    for z in (-100..=500).step_by(4) {
        samples.push([0.0_f32, 50.0, z as f32]);
    }
    let mut with_switchback = samples.clone();
    for z in (120..=280).step_by(4) {
        with_switchback.push([52.0_f32, 35.0, z as f32]);
    }
    let centre_z = 200.0_f32;
    let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;
    let cliff = left_cliff(base_y);

    let mut sw_field = Field::new(&with_switchback, 11);
    sw_field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
    let nat_switchback = sw_field.height(52.0, centre_z);
    sw_field.set_cliffs(vec![cliff]);
    let guarded = sw_field.height(52.0, centre_z);
    assert!(
        (guarded - nat_switchback).abs() < 1.0e-4,
        "cliff fill must never bury a nearby switchback road leg ({guarded:.3} vs {nat_switchback:.3})"
    );
}

#[test]
fn span_point_far_from_authored_cliff_leaves_height_unchanged() {
    let (mut field, base_y) = straight_field();
    let span: Vec<[f32; 2]> = (0..=20)
        .map(|i| {
            let z = 100.0 + i as f32 * 4.0;
            [0.0_f32, z]
        })
        .collect();
    let cliff = Cliff {
        x: 0.0,
        z: 140.0,
        dir_x: 0.0,
        dir_z: 1.0,
        base_y,
        slope_y: 0.0,
        half_length_m: 40.0,
        cliff_side: -1,
        toe_m: 6.8,
        crest_m: 28.0,
        crest_height_m: 22.0,
        slope_limit: 1.20,
        fade_m: 36.0,
        span_xz: span,
    };
    let natural_far = field.height(500.0, 500.0);
    field.set_cliffs(vec![cliff]);
    let with_cliff = field.height(500.0, 500.0);
    assert!(
        (with_cliff - natural_far).abs() < 0.05,
        "kilometres from the span must not rise ({with_cliff:.2} vs {natural_far:.2})"
    );
}

#[test]
fn span_cliff_skips_fill_when_local_road_is_outside_search_radius() {
    let samples: Vec<[f32; 3]> = (0..=40).map(|i| [0.0_f32, 50.0, i as f32 * 4.0]).collect();
    let mut field = Field::new(&samples, 3);
    field.use_relief_reach(Theme::builtin().relief, 3, 128.0);
    let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;
    let span = vec![[50.0_f32, 0.0_f32], [150.0_f32, 0.0_f32]];
    let cliff = Cliff {
        x: 100.0,
        z: 0.0,
        dir_x: 1.0,
        dir_z: 0.0,
        base_y,
        slope_y: 0.0,
        half_length_m: 50.0,
        cliff_side: -1,
        toe_m: 6.8,
        crest_m: 28.0,
        crest_height_m: 80.0,
        slope_limit: 2.0,
        fade_m: 36.0,
        span_xz: span,
    };
    let probe_x = 100.0_f32;
    let probe_z = -40.0_f32;
    let natural = field.height(probe_x, probe_z);
    field.set_cliffs(vec![cliff]);
    let with_cliff = field.height(probe_x, probe_z);
    assert!(
        (with_cliff - natural).abs() < 0.5,
        "without a local road the fill must not jump to base_y ({with_cliff:.2} vs natural {natural:.2})"
    );
}

#[test]
fn empty_cliff_list_leaves_height_unchanged() {
    let (field, _) = straight_field();
    let h = field.height(18.0, 200.0);
    assert_eq!(field.cliff(18.0, 200.0, h), h);
    assert_eq!(field.with_cliffs(18.0, 200.0, h), h);
}

#[test]
fn authored_cliff_skyline_and_face_have_organic_variation() {
    let (mut field, base_y) = straight_field();
    let mut cliff = left_cliff(base_y);
    cliff.half_length_m = 140.0;
    cliff.crest_m = 14.0;
    cliff.slope_limit = 20.0;
    field.set_cliffs(vec![cliff.clone()]);

    let mut min_crest = f32::INFINITY;
    let mut max_crest = f32::NEG_INFINITY;
    let mut min_mid = f32::INFINITY;
    let mut max_mid = f32::NEG_INFINITY;
    let mid_x = 0.5 * (cliff.toe_m + cliff.crest_m);
    for z in (110..=290).step_by(6) {
        let ch = field.height(cliff.crest_m, z as f32);
        let mh = field.height(mid_x, z as f32);
        min_crest = min_crest.min(ch);
        max_crest = max_crest.max(ch);
        min_mid = min_mid.min(mh);
        max_mid = max_mid.max(mh);
    }
    assert!(
        max_crest - min_crest > 2.5,
        "cliff crest skyline should undulate organically instead of forming a flat tabletop (range {:.2} m)",
        max_crest - min_crest
    );
    assert!(
        max_mid - min_mid > 2.0,
        "cliff mid-face should vary organically with buttresses and alcoves (range {:.2} m)",
        max_mid - min_mid
    );
}

#[test]
fn curved_270_deg_span_cliff_raises_all_along_coil() {
    // 270-degree right-turning arc around (0, 200) of radius 200 m (like Cinder Corkscrew).
    // Previously `designed_face_span_along_env` tested `before`/`after` against global
    // endpoint planes, erasing the interior of any cliff turning more than 90 degrees.
    let radius = 200.0_f32;
    let cx = 0.0_f32;
    let cz = 200.0_f32;
    let mut samples = Vec::new();
    let mut span = Vec::new();
    for deg in 0..=270 {
        let a = -std::f32::consts::FRAC_PI_2 + (deg as f32).to_radians();
        let x = cx + radius * a.cos();
        let z = cz + radius * a.sin();
        samples.push([x, 40.0, z]);
        span.push([x, z]);
    }
    let mut field = Field::new(&samples, 7);
    field.use_relief_reach(Theme::builtin().relief, 7, 128.0);
    let base_y = 40.0 - relief::ROAD_BED_CLEARANCE_M;
    let mid = samples[samples.len() / 2];
    let cliff = Cliff {
        x: mid[0],
        z: mid[2],
        dir_x: -1.0,
        dir_z: 0.0,
        base_y,
        slope_y: 0.0,
        half_length_m: 470.0,
        cliff_side: 1,
        toe_m: 7.2,
        crest_m: 10.5,
        crest_height_m: 18.0,
        slope_limit: 20.0,
        fade_m: 36.0,
        span_xz: span,
    };
    field.set_cliffs(vec![cliff]);

    // Check inside (toward center = rider-right) vs outside (rider-left) at 45°, 135°, 225°.
    for deg in [45.0_f32, 135.0, 225.0] {
        let a = -std::f32::consts::FRAC_PI_2 + deg.to_radians();
        let rx = cx + (radius - 14.0) * a.cos();
        let rz = cz + (radius - 14.0) * a.sin();
        let lx = cx + (radius + 14.0) * a.cos();
        let lz = cz + (radius + 14.0) * a.sin();
        let y_inside = field.height(rx, rz);
        let y_outside = field.height(lx, lz);
        assert!(
            y_inside > y_outside + 12.0,
            "270 deg coil cliff at {deg} deg must raise inside ({y_inside:.1}) > outside ({y_outside:.1})"
        );
    }
}
