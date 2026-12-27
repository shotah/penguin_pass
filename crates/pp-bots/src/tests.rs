//! Unit checks on the cast, power, passing, and frame-rate agreement.

use std::str::FromStr;

use pp_core::RiderProfile;
use pp_course::{Course, MAX_SPEED_MPS, acceleration_mps2};

use crate::cast::{CAST, CastRow, replacement_preset};

const DEFAULT_NAMES: [&str; 8] = [
    "Signe", "Lars", "Linnea", "Otto", "Freya", "Hugo", "Ingrid", "Peder",
];
use crate::cast::PassManner;
use crate::config::Limits;
use crate::lane::{MIN_SAME_SLOT_M, cut_slot, pass_look};
use crate::rider::{Rider, Roster, build_cast, cadence_rpm, pedal_power, standing, variation};
use crate::{BotConfig, Peloton, PlayerInput};
use pp_core::Rng;

fn flat_loop(length_m: f64) -> Course {
    let radius = length_m / std::f64::consts::TAU;
    let angle = std::f64::consts::TAU;
    let text = format!(
        "{{\"name\":\"Flat loop\",\"start\":{{\"x\":0.0,\"z\":0.0,\"heading_rad\":0.0}},\"segments\":[{{\"type\":\"arc\",\"radius_m\":{radius},\"angle_rad\":{angle}}}],\"grade\":[{{\"type\":\"hold\",\"length_m\":{length_m},\"grade_pct\":0.0}}]}}"
    );
    Course::from_str(&text).expect("flat loop")
}

fn player_at(distance_m: f64, speed_mps: f32, power_w: f32) -> PlayerInput {
    PlayerInput {
        total_distance_m: distance_m,
        speed_mps,
        power_w,
        slot: 2.0,
        mass_kg: 75.0,
    }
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

fn equilibrium_speed_mps(power_w: f32, grade_pct: f32, profile: &RiderProfile) -> f32 {
    let mut lo = 0.5_f32;
    let mut hi = MAX_SPEED_MPS;
    if acceleration_mps2(lo, power_w, grade_pct, profile) <= 0.0 {
        return 0.0;
    }
    for _ in 0..80 {
        let mid = 0.5 * (lo + hi);
        if acceleration_mps2(mid, power_w, grade_pct, profile) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    0.5 * (lo + hi)
}

fn rider_for_row(row: &CastRow) -> Rider {
    Rider {
        id: 1,
        name: row.name.to_string(),
        preset: row.preset.to_string(),
        kit: row.kit.to_string(),
        bike: row.bike.to_string(),
        mass_kg: row.mass_kg,
        profile: RiderProfile {
            rider_mass_kg: row.mass_kg,
            bike_mass_kg: 9.0,
            cda_m2: (0.32 + 0.0012 * (row.mass_kg - 75.0)).clamp(0.27, 0.40),
            crr: 0.004,
            ftp_w: 200,
        },
        distance_m: 0.0,
        speed_mps: 0.0,
        power_w: 0.0,
        cadence_rpm: 80.0,
        slot: row.home_slot,
        target_slot: row.home_slot,
        home_slot: row.home_slot,
        standing: false,
        pace_wkg: Some(row.flat_wkg),
        flat_wkg: row.flat_wkg,
        climb_bias: row.climb_bias,
        surge: row.surge,
        pass: row.pass,
        period_s: 60.0,
        phase: 0.0,
        cadence_offset: 0.0,
        stand_phase: 0.0,
        prev_distance_m: 0.0,
        pass_ready_s: 0.0,
    }
}

#[test]
fn default_peloton_is_the_first_eight_names() {
    let peloton = Peloton::new(&flat_loop(5_000.0), 3, BotConfig::default());
    let names: Vec<_> = peloton.riders().iter().map(|r| r.name.as_str()).collect();
    assert_eq!(names, DEFAULT_NAMES.as_slice());
    for (i, rider) in peloton.riders().iter().enumerate() {
        let row = &CAST[i];
        let expected = row.mass_kg * row.flat_wkg;
        let low = expected * (1.0 - row.surge) - 0.6;
        let high = expected * (1.0 + row.surge) + 0.6;
        assert!(
            rider.power_w >= low && rider.power_w <= high,
            "{} flat watts {:.1} outside [{low:.1}, {high:.1}]",
            rider.name,
            rider.power_w
        );
    }
}

#[test]
fn another_seed_keeps_names_and_moves_starts() {
    let course = flat_loop(5_000.0);
    let a = Peloton::new(&course, 1, BotConfig::default());
    let b = Peloton::new(&course, 2, BotConfig::default());
    let names_a: Vec<_> = a.riders().iter().map(|r| r.name.as_str()).collect();
    let names_b: Vec<_> = b.riders().iter().map(|r| r.name.as_str()).collect();
    assert_eq!(names_a, names_b);
    let mut moved = false;
    for (left, right) in a.riders().iter().zip(b.riders()) {
        if (left.total_distance_m - right.total_distance_m).abs() > 0.5 {
            moved = true;
        }
    }
    assert!(moved, "seed should move start positions");
}

#[test]
fn cast_table_watts_and_speeds_match_physics() {
    for row in &CAST {
        let rider = rider_for_row(row);
        let flat_w = pedal_power(&rider, 0.0, 0.0);
        let climb_w = pedal_power(&rider, 0.0, 8.0);
        let flat_kph = equilibrium_speed_mps(flat_w, 0.0, &rider.profile) * 3.6;
        let climb_kph = equilibrium_speed_mps(climb_w, 8.0, &rider.profile) * 3.6;
        let doc = cast_doc_numbers(row.name);
        if let Some((w_flat, v_flat, w_climb, v_climb)) = doc {
            assert!(
                (flat_w - w_flat).abs() < 1.0,
                "{} flat power {:.0} vs doc {w_flat:.0}",
                row.name,
                flat_w
            );
            assert!(
                (flat_kph - v_flat).abs() < 0.35,
                "{} flat speed {:.1} km/h vs doc {v_flat}",
                row.name,
                flat_kph
            );
            assert!(
                (climb_w - w_climb).abs() < 1.5,
                "{} climb power {:.0} vs doc {w_climb:.0}",
                row.name,
                climb_w
            );
            assert!(
                (climb_kph - v_climb).abs() < 0.35,
                "{} climb speed {:.1} km/h vs doc {v_climb}",
                row.name,
                climb_kph
            );
        }
    }
}

fn cast_doc_numbers(name: &str) -> Option<(f32, f32, f32, f32)> {
    let table: &[(&str, f32, f32, f32, f32)] = &[
        ("Signe", 209.0, 35.9, 272.0, 16.6),
        ("Lars", 304.0, 38.8, 228.0, 9.7),
        ("Linnea", 182.0, 33.4, 109.0, 6.0),
        ("Otto", 213.0, 35.0, 213.0, 10.7),
        ("Freya", 205.0, 35.3, 225.0, 13.0),
        ("Hugo", 200.0, 33.9, 190.0, 9.2),
        ("Ingrid", 231.0, 36.6, 250.0, 13.6),
        ("Peder", 235.0, 34.9, 188.0, 7.6),
        ("Astrid", 166.0, 33.5, 241.0, 16.2),
        ("Jonas", 318.0, 39.9, 216.0, 9.8),
        ("Hanna", 226.0, 36.0, 235.0, 12.2),
        ("Leif", 223.0, 35.5, 205.0, 10.2),
    ];
    table
        .iter()
        .find(|(who, ..)| *who == name)
        .map(|(_, wf, vf, wc, vc)| (*wf, *vf, *wc, *vc))
}

#[test]
fn surge_band_on_the_flat_and_hill_bias_on_eight_percent() {
    let course = flat_loop(2_000.0);
    let mut peloton = Peloton::new(&course, 5, BotConfig::default());
    let player = player_at(500.0, 0.0, 0.0);
    peloton.tick(10.0, &player);
    for rider in peloton.riders() {
        let row = CAST
            .iter()
            .find(|row| row.name == rider.name)
            .expect("cast");
        let base = row.mass_kg * row.flat_wkg;
        let low = base * (1.0 - row.surge);
        let high = base * (1.0 + row.surge);
        assert!(
            rider.power_w >= low - 0.6 && rider.power_w <= high + 0.6,
            "{} power {:.1} outside [{low:.1}, {high:.1}]",
            rider.name,
            rider.power_w
        );
    }
    let signe_w = pedal_power(&rider_for_row(&CAST[0]), 0.0, 8.0);
    let linnea_w = pedal_power(&rider_for_row(&CAST[2]), 0.0, 8.0);
    let otto_w = pedal_power(&rider_for_row(&CAST[3]), 0.0, 8.0);
    assert!(
        (signe_w / (58.0 * 3.6) - 1.30).abs() < 0.04,
        "Signe climb {:.1} W",
        signe_w
    );
    assert!(
        (linnea_w / (70.0 * 2.6) - 0.60).abs() < 0.04,
        "Linnea climb {:.1} W",
        linnea_w
    );
    assert!((otto_w - 213.0).abs() < 1.0, "Otto moved to {otto_w}");
}

#[test]
fn a_stopped_player_does_not_stop_the_field() {
    let course = flat_loop(8_000.0);
    let mut peloton = Peloton::new(&course, 4, BotConfig::default());
    let player = player_at(0.0, 0.0, 0.0);
    let dt = 1.0 / 30.0;
    let mut peak = 0.0_f32;
    for _ in 0..(120.0 / dt) as i32 {
        peloton.tick(dt, &player);
        for rider in peloton.riders() {
            peak = peak.max(rider.speed_mps);
        }
        assert!(
            overlaps(&peloton, &player).is_none(),
            "{}",
            overlaps(&peloton, &player).unwrap_or_default()
        );
    }
    assert!(peak > 4.0, "field peak speed was {peak} m/s");
}

#[test]
fn early_passer_pulls_out_sooner_than_patient() {
    let closing = 0.5_f32;
    let (_, patient_look) = pass_look(PassManner::Patient, closing, false);
    let (_, early_look) = pass_look(PassManner::Early, closing, false);
    assert!(early_look > patient_look + 5.0);
    let gap = 0.5 * (patient_look + early_look);
    assert!(gap > patient_look);
    assert!(gap < early_look);
}

#[test]
fn ids_stay_stable_for_the_ride() {
    let course = flat_loop(5_000.0);
    let mut peloton = Peloton::new(&course, 9, BotConfig::default());
    let ids: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
    let dt = 1.0 / 30.0;
    for step in 0..(600.0 / dt) as i32 {
        let t = dt * (step + 1) as f32;
        let sample = player_at(8.0 * f64::from(t), 8.0, 200.0);
        peloton.tick(dt, &sample);
        let now: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
        assert_eq!(now, ids);
    }
}

#[test]
fn frame_rate_changes_little() {
    let course = flat_loop(5_000.0);
    let fine = scripted(&course, 11, 1.0 / 120.0, 90.0);
    let coarse = scripted(&course, 11, 1.0 / 30.0, 90.0);
    assert_eq!(fine.len(), coarse.len());
    for (left, right) in fine.iter().zip(coarse.iter()) {
        assert_eq!(left.id, right.id);
        let gap = (left.total_distance_m - right.total_distance_m).abs();
        assert!(
            gap < 8.0,
            "rider {} moved {gap:.2} m between 120 Hz and 30 Hz",
            left.id
        );
        assert!(
            (left.slot - right.slot).abs() < 0.2,
            "rider {} slot {:.3} vs {:.3}",
            left.id,
            left.slot,
            right.slot
        );
    }
}

fn scripted(course: &Course, seed: u64, dt: f32, seconds: f32) -> Vec<crate::BotState> {
    let mut peloton = Peloton::new(course, seed, BotConfig::default());
    let speed = 8.0_f32;
    let steps = (seconds / dt).round() as i32;
    for step in 0..steps {
        let t = dt * (step + 1) as f32;
        let player = player_at(f64::from(speed) * f64::from(t), speed, 200.0);
        peloton.tick(dt, &player);
    }
    peloton.riders().to_vec()
}

#[test]
fn zero_count_is_an_empty_road() {
    let course = pp_course::test_fixture::tiny_loop();
    let mut peloton = Peloton::new(
        &course,
        1,
        BotConfig {
            count: 0,
            all_riders: false,
            power_scale: 1.0,
        },
    );
    let player = player_at(0.0, 0.0, 200.0);
    assert!(peloton.riders().is_empty());
    assert!(peloton.tick(1.0 / 60.0, &player).is_empty());
    assert_eq!(peloton.draft_factor(&player), 1.0);
    assert!(peloton.nearest_ahead(&player).is_none());
    assert!(peloton.nearest_behind(&player).is_none());
    assert!(peloton.tick(0.0, &player).is_empty());
    assert!(peloton.tick(f32::NAN, &player).is_empty());
}

#[test]
fn bots_stay_on_paved_slots_when_the_player_rides_the_right_edge() {
    let course = flat_loop(5_000.0);
    let mut peloton = Peloton::new(&course, 5, BotConfig::default());
    let dt = 1.0 / 30.0;
    let speed = 8.0_f32;
    for step in 0..(40.0 / dt) as i32 {
        let t = dt * (step + 1) as f32;
        let mut player = player_at(f64::from(speed) * f64::from(t), speed, 220.0);
        player.slot = 7.0;
        peloton.tick(dt, &player);
        for rider in peloton.riders() {
            assert!(
                (0.0..=7.0).contains(&rider.slot),
                "rider {} left the paved ribbon at {:.2}",
                rider.id,
                rider.slot
            );
        }
    }
}

#[test]
fn cadence_is_lower_on_a_steep_grade_and_standing_is_brief() {
    let flat = cadence_rpm(250.0, 75.0, 0.0, 0.0);
    let climb = cadence_rpm(250.0, 75.0, 8.0, 0.0);
    assert!(climb < flat - 8.0);
    assert!(standing(7.0, 0.0, 1.0, 0.0));
    assert!(!standing(7.0, 0.0, 10.0, 0.0));
    assert!(!standing(0.0, 0.9, 1.0, 0.0));
    assert!(standing(3.0, 0.8, 1.0, 0.0));
    let (wave, _) = variation(0.0, 60.0, 0.0, 0.14);
    assert!((wave - 1.0).abs() < 1.0e-5);
}

#[test]
fn no_two_cast_members_share_preset_and_kit() {
    for (i, left) in CAST.iter().enumerate() {
        for right in CAST.iter().skip(i + 1) {
            let same_body = left.preset == right.preset && left.kit == right.kit;
            assert!(
                !same_body,
                "{} and {} both wear {} / {}",
                left.name, right.name, left.preset, left.kit
            );
        }
    }
}

#[test]
fn cast_bikes_flow_into_bot_state() {
    let peloton = Peloton::new(&flat_loop(5_000.0), 3, BotConfig::default());
    for (index, rider) in peloton.riders().iter().enumerate() {
        assert_eq!(rider.bike, CAST[index].bike);
        assert!(!rider.bike.is_empty());
    }
}

#[test]
fn all_riders_false_keeps_human_presets_true_swaps_tier_two() {
    let course = flat_loop(5_000.0);
    let classic = Peloton::new(
        &course,
        3,
        BotConfig {
            count: 12,
            all_riders: false,
            power_scale: 1.0,
        },
    );
    let mixed = Peloton::new(
        &course,
        3,
        BotConfig {
            count: 12,
            all_riders: true,
            power_scale: 1.0,
        },
    );
    assert_eq!(classic.riders()[2].preset, "maya");
    assert_eq!(mixed.riders()[2].preset, "penguin");
    assert_eq!(classic.riders()[5].preset, "nils");
    assert_eq!(mixed.riders()[5].preset, "goblin");
    assert_eq!(mixed.riders()[7].preset, "orc");
    assert_eq!(mixed.riders()[9].preset, "yeti");
    assert_eq!(mixed.riders()[11].preset, "cyber");
    assert_eq!(classic.riders()[0].preset, mixed.riders()[0].preset);
}

#[test]
fn replacement_preset_rotates_tier_two_when_all_riders() {
    let row = &CAST[0];
    assert_eq!(replacement_preset(0, row, false, 0), "sigrid");
    assert_eq!(replacement_preset(0, row, true, 0), "penguin");
    assert_eq!(replacement_preset(1, row, true, 1), "goblin");
    assert_eq!(replacement_preset(2, row, true, 0), "penguin");
    assert_eq!(replacement_preset(4, row, true, 4), "cyber");
    assert_eq!(replacement_preset(4, row, true, 5), "penguin");
}

fn assert_flat_watt_bands(peloton: &Peloton, scale: f32) {
    for rider in peloton.riders() {
        let row = CAST
            .iter()
            .find(|row| row.name == rider.name)
            .expect("cast");
        let expected = row.mass_kg * row.flat_wkg * scale;
        let low = expected * (1.0 - row.surge) - 0.6;
        let high = expected * (1.0 + row.surge) + 0.6;
        assert!(
            rider.power_w >= low && rider.power_w <= high,
            "{} scale {scale} flat watts {:.1} outside [{low:.1}, {high:.1}]",
            rider.name,
            rider.power_w
        );
        let tag = rider.pace_wkg.expect("pace tag");
        assert!(
            (tag - row.flat_wkg * scale).abs() < 1.0e-4,
            "{} pace_wkg {tag} vs scaled {}",
            rider.name,
            row.flat_wkg * scale
        );
    }
}

#[test]
fn power_scale_doubles_and_halves_flat_watts() {
    let course = flat_loop(5_000.0);
    let double = Peloton::new(
        &course,
        3,
        BotConfig {
            power_scale: 2.0,
            ..BotConfig::default()
        },
    );
    assert_flat_watt_bands(&double, 2.0);
    let half = Peloton::new(
        &course,
        3,
        BotConfig {
            power_scale: 0.5,
            ..BotConfig::default()
        },
    );
    assert_flat_watt_bands(&half, 0.5);
}

#[test]
fn set_power_scale_updates_watts_without_moving_riders() {
    let course = flat_loop(5_000.0);
    let mut peloton = Peloton::new(&course, 7, BotConfig::default());
    let player = player_at(200.0, 6.0, 180.0);
    peloton.tick(2.0, &player);
    let before_ids: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
    let before_dist: Vec<f64> = peloton
        .riders()
        .iter()
        .map(|r| r.total_distance_m)
        .collect();
    peloton.set_power_scale(2.0);
    assert_flat_watt_bands(&peloton, 2.0);
    let after_ids: Vec<u32> = peloton.riders().iter().map(|r| r.id).collect();
    let after_dist: Vec<f64> = peloton
        .riders()
        .iter()
        .map(|r| r.total_distance_m)
        .collect();
    assert_eq!(before_ids, after_ids);
    for (before, after) in before_dist.iter().zip(after_dist.iter()) {
        assert!(
            (*before - *after).abs() < 1.0e-6,
            "distance moved from {before} to {after}"
        );
    }
}

#[test]
fn climb_bias_applies_to_scaled_flat_power() {
    let scale = 1.75_f32;
    let signe = {
        let mut rider = rider_for_row(&CAST[0]);
        rider.flat_wkg *= scale;
        rider
    };
    let linnea = {
        let mut rider = rider_for_row(&CAST[2]);
        rider.flat_wkg *= scale;
        rider
    };
    let otto = {
        let mut rider = rider_for_row(&CAST[3]);
        rider.flat_wkg *= scale;
        rider
    };
    let signe_w = pedal_power(&signe, 0.0, 8.0);
    let linnea_w = pedal_power(&linnea, 0.0, 8.0);
    let otto_w = pedal_power(&otto, 0.0, 8.0);
    let signe_flat = pedal_power(&signe, 0.0, 0.0);
    let linnea_flat = pedal_power(&linnea, 0.0, 0.0);
    assert!(signe_w > signe_flat * 1.25, "Signe should rise on 8%");
    assert!(linnea_w < linnea_flat * 0.75, "Linnea should fade on 8%");
    assert!(
        (otto_w - pedal_power(&otto, 0.0, 0.0)).abs() < 1.5,
        "Otto neutral on 8%"
    );
}

#[test]
fn cutters_sit_beside_the_player_then_ease_home() {
    let course = flat_loop(500.0);
    let limits = Limits::from_config(BotConfig {
        count: 6,
        all_riders: false,
        power_scale: 1.0,
    });
    let mut rng = Rng::new(3);
    let mut roster = Roster::new();
    let mut riders = build_cast(&mut roster, &mut rng, &limits, 500.0);
    let hugo_index = riders.iter().position(|r| r.name == "Hugo").expect("hugo");
    riders[hugo_index].distance_m = 40.0;
    riders[hugo_index].slot = 5.0;
    riders[hugo_index].target_slot = 5.0;
    let player = PlayerInput {
        total_distance_m: 55.0,
        speed_mps: 3.0,
        power_w: 80.0,
        slot: 5.0,
        mass_kg: 75.0,
    };
    let slot = cut_slot(hugo_index, &riders, &player, 5.0).expect("neighbour slot");
    assert!((slot - player.slot).abs() >= 0.5);
    assert!((slot - player.slot).abs() <= 1.6);
    let mut peloton = Peloton::new(
        &course,
        12,
        BotConfig {
            count: 6,
            all_riders: false,
            power_scale: 1.0,
        },
    );
    let mut player = player_at(0.0, 2.5, 50.0);
    player.slot = 5.0;
    let dt = 1.0 / 60.0;
    for _ in 0..(4.0 * 60.0 / dt) as i32 {
        peloton.tick(dt, &player);
        player.total_distance_m += f64::from(player.speed_mps) * f64::from(dt);
        assert!(
            overlaps(&peloton, &player).is_none(),
            "{}",
            overlaps(&peloton, &player).unwrap_or_default()
        );
    }
}
