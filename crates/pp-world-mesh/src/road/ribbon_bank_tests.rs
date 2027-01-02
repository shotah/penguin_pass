//! Bank slew-limit tests (see `performance-decisions.md` step 3).

use std::str::FromStr;

use pp_course::Course;

use super::{BANK_SLEW_RAD_PER_M, build_bank_profile, slew_limit_banks, slew_limit_banks_one_pass};

const SLEW_EPS: f32 = 1.0e-5;

fn max_bank_delta(step_m: f32) -> f32 {
    BANK_SLEW_RAD_PER_M * step_m
}

fn assert_closed_slew_limited(banks: &[f32], step_m: f32) {
    let max_delta = max_bank_delta(step_m);
    for index in 1..banks.len() {
        assert!(
            (banks[index] - banks[index - 1]).abs() <= max_delta + SLEW_EPS,
            "index {index}: delta {} > {max_delta}",
            (banks[index] - banks[index - 1]).abs()
        );
    }
    let last = banks.len() - 1;
    assert!(
        (banks[0] - banks[last]).abs() <= max_delta + SLEW_EPS,
        "seam delta {} > {max_delta}",
        (banks[0] - banks[last]).abs()
    );
}

fn slew_limit_banks_legacy_unbounded(banks: &mut [f32], step_m: f32, closed: bool) {
    if banks.len() < 2 || !step_m.is_finite() || step_m <= 0.0 {
        return;
    }
    let max_delta = BANK_SLEW_RAD_PER_M * step_m;
    let max_iters = if closed { banks.len() } else { 1 };
    for _ in 0..max_iters {
        if !slew_limit_banks_one_pass(banks, max_delta, closed) {
            break;
        }
    }
}

fn exactly_four_passes(banks: &mut [f32], step_m: f32) {
    let max_delta = BANK_SLEW_RAD_PER_M * step_m;
    for _ in 0..4 {
        slew_limit_banks_one_pass(banks, max_delta, true);
    }
}

#[test]
fn bank_slew_seam_jump_uses_envelope_and_meets_limit() {
    let step_m = 0.25_f32;
    let len = 4096_usize;
    let max_delta = max_bank_delta(step_m);
    let mut banks = vec![0.0_f32; len];
    banks[0] = 0.55;
    banks[len - 1] = -0.55;

    let mut fourth_pass_changed = false;
    let mut trial = banks.clone();
    for pass_index in 0..4 {
        let changed = slew_limit_banks_one_pass(&mut trial, max_delta, true);
        if pass_index == 3 {
            fourth_pass_changed = changed;
        }
    }
    assert!(
        fourth_pass_changed,
        "large seam jump must still move on the fourth pass (envelope fallback)"
    );

    slew_limit_banks(&mut banks, step_m, true);
    assert_closed_slew_limited(&banks, step_m);
}

#[test]
fn bank_slew_fast_converging_profile_matches_legacy() {
    let step_m = 0.25_f32;
    let max_delta = max_bank_delta(step_m);
    let len = 64_usize;
    let mut source = vec![0.0_f32; len];
    source[16] = max_delta * 3.0;
    source[17] = max_delta * 5.0;
    source[18] = max_delta * 3.0;

    let mut legacy = source.clone();
    slew_limit_banks_legacy_unbounded(&mut legacy, step_m, true);

    let mut after_four = source.clone();
    exactly_four_passes(&mut after_four, step_m);
    assert_eq!(
        legacy, after_four,
        "compact hump must settle within four passes"
    );

    let mut bounded = source;
    slew_limit_banks(&mut bounded, step_m, true);
    assert_eq!(bounded, legacy);
}

#[test]
fn bank_slew_open_course_matches_legacy_single_pass() {
    let step_m = 0.25_f32;
    let source = vec![0.0_f32, 0.5, 0.0, 0.0, -0.4];
    let mut legacy = source.clone();
    slew_limit_banks_legacy_unbounded(&mut legacy, step_m, false);
    let mut bounded = source;
    slew_limit_banks(&mut bounded, step_m, false);
    assert_eq!(legacy, bounded);
}

#[test]
fn bank_profile_double_crossover_respects_slew_limit() {
    let course = Course::from_str(include_str!(
        "../../../../godot/routes/double_crossover/route.json"
    ))
    .expect("double_crossover route");
    let profile = build_bank_profile(&course);
    assert!(profile.closed);
    assert_closed_slew_limited(&profile.banks, profile.step_m as f32);
}
