use super::*;
use crate::heightfield::Slope;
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

fn left_slope(base_y: f32) -> Slope {
    Slope {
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
fn slope_face_rise_honours_toe_crest_and_slope_limit() {
    let rise_at_toe = slope_face_rise_m(6.8, 6.8, 28.0, 22.0, 1.20, 48.0);
    assert_eq!(rise_at_toe, 0.0);
    let mid = slope_face_rise_m(17.4, 6.8, 28.0, 22.0, 1.20, 48.0);
    let crest = slope_face_rise_m(28.0, 6.8, 28.0, 22.0, 1.20, 48.0);
    assert!(mid > 0.0 && mid < crest, "face climbs from toe to crest");
    let run = 28.0 - 6.8;
    let quarter = slope_face_rise_m(6.8 + 0.25 * run, 6.8, 28.0, 22.0, 8.0, 48.0);
    let three_quarter = slope_face_rise_m(6.8 + 0.75 * run, 6.8, 28.0, 22.0, 8.0, 48.0);
    let s_crest = slope_face_rise_m(28.0, 6.8, 28.0, 22.0, 8.0, 48.0);
    assert!(
        quarter < 0.25 * s_crest,
        "S-curve should stay low near the toe, got {quarter:.2} vs linear {}",
        0.25 * s_crest
    );
    assert!(
        three_quarter > 0.75 * s_crest,
        "S-curve should round over the top, got {three_quarter:.2} vs linear {}",
        0.75 * s_crest
    );
    assert!(
        crest <= 1.20 * run + 1.0e-4,
        "crest rise {crest:.2} exceeds slope limit over run {run:.2}"
    );
    let steep_request = slope_face_rise_m(28.0, 6.8, 28.0, 80.0, 1.20, 48.0);
    assert!(
        (steep_request - 1.20 * run).abs() < 1.0e-4,
        "requested crest 80 m must cap at slope_limit * run, got {steep_request:.2}"
    );
    let bench = slope_face_rise_m(28.0 + 12.0, 6.8, 28.0, 22.0, 1.20, 48.0);
    assert!(
        (bench - crest).abs() < 1.0e-4,
        "past the crest the rise holds as a back bench, got {bench:.2} vs crest {crest:.2}"
    );
    let past = slope_face_rise_m(28.0 + 48.0, 6.8, 28.0, 22.0, 1.20, 48.0);
    assert_eq!(past, 0.0);
}

#[test]
fn designed_slope_raises_or_steepens_the_face_and_protects_the_carriageway() {
    let (mut field, base_y) = straight_field();
    let centre_z = 200.0_f32;
    let slope = left_slope(base_y);
    let carriage = [-4.0_f32, 0.0, 4.0];
    let natural_road: Vec<f32> = carriage
        .iter()
        .map(|&x| field.height(x, centre_z))
        .collect();
    let natural_toe = field.height(slope.toe_m, centre_z);
    let natural_crest = field.height(slope.crest_m, centre_z);
    let natural_mid = field.height(0.5 * (slope.toe_m + slope.crest_m), centre_z);
    let natural_slope = (natural_crest - natural_toe) / (slope.crest_m - slope.toe_m);

    field.set_slopes(vec![slope.clone()]);

    for (&x, &nat) in carriage.iter().zip(&natural_road) {
        let h = field.height(x, centre_z);
        assert!(
            (h - nat).abs() < 1.0e-4,
            "carriageway at x={x} must stay protected ({h:.4} vs {nat:.4})"
        );
    }
    let toe_h = field.height(slope.toe_m, centre_z);
    assert!(
        (toe_h - natural_toe).abs() < 1.0e-4,
        "toe must stay at the natural roadside ({toe_h:.4} vs {natural_toe:.4})"
    );

    let crest_h = field.height(slope.crest_m, centre_z);
    let mid_x = 0.5 * (slope.toe_m + slope.crest_m);
    let mid_h = field.height(mid_x, centre_z);
    assert!(
        crest_h > natural_crest + 4.0 || mid_h > natural_mid + 2.0,
        "slope should raise or steepen the designed face (crest {crest_h:.2} vs {natural_crest:.2}, mid {mid_h:.2} vs {natural_mid:.2})"
    );
    assert!(
        crest_h > toe_h + 8.0,
        "designed face must climb from toe to crest ({crest_h:.2} vs toe {toe_h:.2})"
    );
    let designed_slope = (crest_h - toe_h) / (slope.crest_m - slope.toe_m);
    assert!(
        designed_slope > natural_slope + 0.15,
        "face should steepen ({designed_slope:.3} vs natural {natural_slope:.3})"
    );
    assert!(
        designed_slope <= slope.slope_limit + 0.08,
        "face slope {designed_slope:.3} exceeds slope limit {}",
        slope.slope_limit
    );

    let filled = field.slope(slope.crest_m, centre_z, natural_crest);
    assert_eq!(
        filled,
        field.with_slopes(slope.crest_m, centre_z, natural_crest),
        "slope is the designed-face operator"
    );
    assert!(
        filled >= natural_crest,
        "slope fill never lowers the face ({filled:.2} vs {natural_crest:.2})"
    );
    assert_eq!(
        field.slope(0.0, centre_z, natural_road[1]),
        natural_road[1],
        "slope must not bury the protected carriageway"
    );
    for shoulder_x in [4.0_f32, 6.0] {
        let plain = {
            let (plain_field, _) = straight_field();
            plain_field.height(shoulder_x, centre_z)
        };
        let kept = field.height(shoulder_x, centre_z);
        assert!(
            (kept - plain).abs() < 1.0e-3,
            "shoulder at x={shoulder_x} must stay off the slope face ({kept:.3} vs {plain:.3})"
        );
    }
    let valley = field.height(-20.0, centre_z);
    let natural_valley = {
        let (plain, _) = straight_field();
        plain.height(-20.0, centre_z)
    };
    assert!(
        (valley - natural_valley).abs() < 1.0e-4,
        "open valley side must stay untouched ({valley:.3} vs {natural_valley:.3})"
    );

    let bench_x = slope.crest_m + 10.0;
    let bench_h = field.height(bench_x, centre_z);
    assert!(
        bench_h + 0.6 >= crest_h,
        "back bench must stay near crest height instead of dropping ({bench_h:.2} vs crest {crest_h:.2})"
    );
}

#[test]
fn designed_slope_never_buries_a_nearby_switchback_leg() {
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
    let slope = left_slope(base_y);

    let mut sw_field = Field::new(&with_switchback, 11);
    sw_field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
    let nat_switchback = sw_field.height(52.0, centre_z);
    sw_field.set_slopes(vec![slope]);
    let guarded = sw_field.height(52.0, centre_z);
    assert!(
        (guarded - nat_switchback).abs() < 1.0e-4,
        "slope fill must never bury a nearby switchback road leg ({guarded:.3} vs {nat_switchback:.3})"
    );
    let (road_dist, _) = sw_field.road(52.0, centre_z);
    assert!(
        road_dist < 1.5,
        "switchback sample should sit on that carriageway, dist={road_dist:.3}"
    );
}

#[test]
fn empty_slope_list_leaves_height_unchanged() {
    let (field, _) = straight_field();
    let h = field.height(18.0, 200.0);
    assert_eq!(field.slope(18.0, 200.0, h), h);
    assert_eq!(field.with_slopes(18.0, 200.0, h), h);
}
