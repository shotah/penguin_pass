//! Slow full-ride peloton simulations (run via `cargo test --test long_rides`).

use std::str::FromStr;

use pp_bots::{BotConfig, MIN_SAME_SLOT_M, Peloton, PlayerInput, draft};
use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride};

fn flat_loop(length_m: f64) -> Course {
    let radius = length_m / std::f64::consts::TAU;
    let angle = std::f64::consts::TAU;
    let text = format!(
        "{{\"name\":\"Flat loop\",\"start\":{{\"x\":0.0,\"z\":0.0,\"heading_rad\":0.0}},\"segments\":[{{\"type\":\"arc\",\"radius_m\":{radius},\"angle_rad\":{angle}}}],\"grade\":[{{\"type\":\"hold\",\"length_m\":{length_m},\"grade_pct\":0.0}}]}}"
    );
    Course::from_str(&text).expect("flat loop")
}

fn overlaps(peloton: &Peloton, player: &PlayerInput) -> Option<String> {
    let riders = peloton.riders();
    for i in 0..riders.len() {
        for j in (i + 1)..riders.len() {
            let gap = (riders[i].total_distance_m - riders[j].total_distance_m).abs();
            let slot = (riders[i].slot - riders[j].slot).abs();
            if slot < 0.5 && gap < MIN_SAME_SLOT_M {
                return Some(format!(
                    "riders {} and {} are {gap:.2} m apart in slots {:.2} and {:.2}",
                    riders[i].id, riders[j].id, riders[i].slot, riders[j].slot
                ));
            }
        }
        let gap = (riders[i].total_distance_m - player.total_distance_m).abs();
        let slot = (riders[i].slot - player.slot).abs();
        if slot < 0.5 && gap < MIN_SAME_SLOT_M {
            return Some(format!(
                "rider {} is {gap:.2} m from the player in slot {:.2}",
                riders[i].id, riders[i].slot
            ));
        }
    }
    None
}

fn player_from_ride(ride: &Ride, power_w: f32) -> PlayerInput {
    let frame = ride.telemetry();
    PlayerInput {
        total_distance_m: frame.distance_m,
        speed_mps: frame.speed_mps,
        power_w,
        slot: 2.0,
        mass_kg: 75.0,
    }
}

fn check_stable_ids(before: &[(u32, f64)], peloton: &Peloton) {
    assert_eq!(before.len(), peloton.riders().len());
    for (id, _) in before {
        assert!(
            peloton.riders().iter().any(|rider| rider.id == *id),
            "id {id} disappeared"
        );
    }
}

fn check_draft_matches(peloton: &Peloton, player: &PlayerInput) {
    let mut expect = 1.0_f32;
    for rider in peloton.riders() {
        let gap = rider.total_distance_m - player.total_distance_m;
        expect = expect.min(draft(gap, (rider.slot - player.slot).abs()));
    }
    let got = peloton.draft_factor(player);
    assert!((got - expect).abs() < 1.0e-5, "draft {got} vs {expect}");
}

#[test]
fn cast_rides_twenty_minutes_without_overlap_or_replacement() {
    let tiny = pp_course::test_fixture::tiny_loop();
    let flat = flat_loop(5_000.0);
    let courses: &[(&Course, &str)] = &[(&tiny, "tiny"), (&flat, "flat")];
    let seconds = 20.0 * 60.0;
    let dt = 1.0 / 30.0;
    let steps = (seconds / dt) as i32;
    for (course, name) in courses {
        for power in [100_u16, 200, 350] {
            let mut ride = Ride::new((*course).clone(), RiderProfile::default());
            let mut peloton = Peloton::new(course, 21, BotConfig::default());
            let base = RiderProfile::default();
            let ids: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
            for _ in 0..steps {
                let posed = player_from_ride(&ride, f32::from(power));
                let mut profile = base;
                profile.cda_m2 *= peloton.draft_factor(&posed);
                ride.set_rider(profile);
                let sample = TrainerSample {
                    power_w: Some(power),
                    ..TrainerSample::default()
                };
                let frame = ride.step(dt, &sample);
                let player = PlayerInput {
                    total_distance_m: frame.distance_m,
                    speed_mps: frame.speed_mps,
                    power_w: f32::from(power),
                    slot: 2.0,
                    mass_kg: base.rider_mass_kg,
                };
                let before: Vec<(u32, f64)> = peloton
                    .riders()
                    .iter()
                    .map(|rider| (rider.id, rider.total_distance_m))
                    .collect();
                peloton.tick(dt as f32, &player);
                if let Some(hit) = overlaps(&peloton, &player) {
                    panic!("{name} {power} W overlap: {hit}");
                }
                check_stable_ids(&before, &peloton);
                let now: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
                assert_eq!(now, ids);
                check_draft_matches(&peloton, &player);
            }
        }
    }
}
