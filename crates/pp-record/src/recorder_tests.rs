use super::*;
use std::time::Duration;

fn meta() -> RideMeta {
    RideMeta {
        started_at: SystemTime::UNIX_EPOCH + Duration::from_secs(1_700_000_000),
        course_name: "Penguin Pass".to_owned(),
        rider_mass_kg: 75.0,
        bike_mass_kg: 9.0,
        ftp_w: 200,
        trainer_name: None,
        game_version: "0.1.0".to_owned(),
        utc_offset_s: 0,
    }
}

fn sample(elapsed_s: f64, lap: u32) -> RideSample {
    RideSample {
        elapsed_s,
        power_w: Some(100.0),
        cadence_rpm: Some(80.0),
        heart_rate_bpm: Some(120),
        speed_mps: 5.0,
        distance_m: elapsed_s * 5.0,
        altitude_m: 0.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap,
    }
}

#[test]
fn one_second_keeps_the_mean_and_the_last_sample() {
    let mut recorder = Recorder::new(meta());
    recorder.push(RideSample {
        elapsed_s: 0.0,
        power_w: Some(100.0),
        cadence_rpm: Some(80.0),
        heart_rate_bpm: Some(100),
        speed_mps: 4.0,
        distance_m: 0.0,
        altitude_m: 1.0,
        grade_pct: 1.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    recorder.push(RideSample {
        elapsed_s: 0.4,
        power_w: Some(300.0),
        cadence_rpm: Some(100.0),
        heart_rate_bpm: Some(140),
        speed_mps: 9.0,
        distance_m: 8.0,
        altitude_m: 6.0,
        grade_pct: -2.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    recorder.push(RideSample {
        elapsed_s: 1.2,
        power_w: None,
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: 3.0,
        distance_m: 11.0,
        altitude_m: 6.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    let activity = recorder.finish();
    assert_eq!(activity.records.len(), 2);
    let first = &activity.records[0];
    assert_eq!(first.elapsed_s, 0);
    assert_eq!(first.power_w, Some(200.0));
    assert_eq!(first.cadence_rpm, Some(90.0));
    assert_eq!(first.heart_rate_bpm, Some(120.0));
    assert_eq!(first.speed_mps, Some(9.0));
    assert_eq!(first.distance_m, Some(8.0));
    assert_eq!(first.altitude_m, Some(6.0));
    assert_eq!(first.grade_pct, Some(-2.0));
    let second = &activity.records[1];
    assert_eq!(second.elapsed_s, 1);
    assert_eq!(second.power_w, None);
    assert_eq!(second.cadence_rpm, None);
    assert_eq!(second.heart_rate_bpm, None);
    assert_eq!(second.speed_mps, Some(3.0));
    assert_eq!(second.distance_m, Some(11.0));
}

#[test]
fn position_keeps_the_last_finite_sample_in_the_second() {
    let mut recorder = Recorder::new(meta());
    recorder.push(RideSample {
        east_m: Some(10.0),
        north_m: Some(20.0),
        ..sample(0.0, 1)
    });
    recorder.push(RideSample {
        east_m: Some(100.0),
        north_m: Some(200.0),
        elapsed_s: 0.8,
        ..sample(0.8, 1)
    });
    let activity = recorder.finish();
    assert_eq!(activity.records.len(), 1);
    assert_eq!(activity.records[0].east_m, Some(100.0));
    assert_eq!(activity.records[0].north_m, Some(200.0));
}

#[test]
fn summary_matches_a_hand_computed_ride() {
    let mut recorder = Recorder::new(meta());
    let mut tick = |elapsed, power, cadence, heart, speed, distance, altitude, lap| {
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: power,
            cadence_rpm: cadence,
            heart_rate_bpm: heart,
            speed_mps: speed,
            distance_m: distance,
            altitude_m: altitude,
            grade_pct: 0.0,
            east_m: None,
            north_m: None,
            lap,
        });
    };
    tick(0.0, Some(100.0), Some(80.0), Some(120), 5.0, 0.0, 0.0, 1);
    tick(1.0, Some(200.0), Some(100.0), Some(140), 5.0, 5.0, 3.0, 1);
    tick(2.0, Some(300.0), None, None, 0.0, 5.0, 3.0, 1);
    tick(3.0, Some(100.0), Some(90.0), Some(130), 5.0, 10.0, 4.0, 2);
    let activity = recorder.finish();
    let summary = &activity.summary;
    assert_eq!(summary.elapsed_s, 3.0);
    assert_eq!(summary.moving_s, 2.0);
    assert_eq!(summary.distance_m, 10.0);
    assert_eq!(summary.ascent_m, 4.0);
    assert_eq!(summary.average_power_w, Some(175.0));
    assert_eq!(summary.max_power_w, Some(300.0));
    assert_eq!(summary.average_cadence_rpm, Some(90.0));
    assert_eq!(summary.max_cadence_rpm, Some(100.0));
    assert_eq!(summary.average_heart_rate_bpm, Some(130.0));
    assert_eq!(summary.max_heart_rate_bpm, Some(140.0));
    assert_eq!(summary.average_speed_mps, Some(5.0));
    assert_eq!(summary.max_speed_mps, Some(5.0));
    assert_eq!(summary.normalized_power_w, None);
    assert_eq!(summary.total_calories_kcal, None);
    assert_eq!(activity.laps.len(), 2);
    assert_eq!(activity.laps[0].lap, 1);
    assert_eq!(activity.laps[0].start_s, 0.0);
    assert_eq!(activity.laps[0].end_s, 3.0);
    assert_eq!(activity.laps[0].moving_s, 1.0);
    assert_eq!(activity.laps[0].distance_m, 5.0);
    assert_eq!(activity.laps[0].ascent_m, 3.0);
    assert_eq!(activity.laps[0].average_power_w, Some(200.0));
    assert_eq!(activity.laps[1].lap, 2);
    assert_eq!(activity.laps[1].start_s, 3.0);
    assert_eq!(activity.laps[1].end_s, 3.0);
    assert_eq!(activity.laps[1].moving_s, 1.0);
    assert_eq!(activity.laps[1].distance_m, 5.0);
    assert_eq!(activity.laps[1].ascent_m, 1.0);
    assert_eq!(activity.laps[1].average_power_w, Some(100.0));
    assert_eq!(activity.laps[1].average_speed_mps, Some(5.0));
}

#[test]
fn missing_sensors_stay_absent() {
    let mut recorder = Recorder::new(meta());
    recorder.push(RideSample {
        power_w: Some(150.0),
        cadence_rpm: None,
        heart_rate_bpm: Some(0),
        ..sample(0.0, 1)
    });
    recorder.push(RideSample {
        power_w: Some(250.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        ..sample(1.0, 1)
    });
    let activity = recorder.finish();
    assert_eq!(activity.records[0].cadence_rpm, None);
    assert_eq!(activity.records[0].heart_rate_bpm, None);
    assert_eq!(activity.summary.average_power_w, Some(200.0));
    assert_eq!(activity.summary.average_cadence_rpm, None);
    assert_eq!(activity.summary.max_cadence_rpm, None);
    assert_eq!(activity.summary.average_heart_rate_bpm, None);
    assert_eq!(activity.summary.max_heart_rate_bpm, None);
}

#[test]
fn gaps_do_not_invent_records() {
    let mut recorder = Recorder::new(meta());
    recorder.push(sample(1.0, 1));
    recorder.push(sample(2.0, 1));
    recorder.push(RideSample {
        elapsed_s: 180.0,
        distance_m: 20.0,
        ..sample(180.0, 1)
    });
    let activity = recorder.finish();
    let seconds: Vec<u64> = activity
        .records
        .iter()
        .map(|record| record.elapsed_s)
        .collect();
    assert_eq!(seconds, vec![1, 2, 180]);
    assert_eq!(activity.summary.moving_s, 1.0);
    assert_eq!(activity.summary.elapsed_s, 180.0);
}

#[test]
fn odd_input_does_not_panic() {
    let mut recorder = Recorder::new(meta());
    recorder.push(RideSample {
        elapsed_s: f64::NAN,
        power_w: Some(f32::NAN),
        cadence_rpm: Some(-4.0),
        heart_rate_bpm: Some(0),
        speed_mps: f32::NEG_INFINITY,
        distance_m: f64::NAN,
        altitude_m: f32::NAN,
        grade_pct: f32::INFINITY,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    recorder.push(RideSample {
        elapsed_s: -3.0,
        ..sample(0.0, 1)
    });
    recorder.push(RideSample {
        elapsed_s: 1.0,
        power_w: Some(f32::NAN),
        cadence_rpm: Some(-1.0),
        heart_rate_bpm: Some(0),
        speed_mps: -2.0,
        distance_m: -10.0,
        altitude_m: f32::NAN,
        grade_pct: f32::NAN,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    recorder.push(sample(0.4, 1));
    recorder.push(RideSample {
        elapsed_s: 1.0,
        power_w: Some(80.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: f32::NAN,
        distance_m: f64::NAN,
        altitude_m: f32::NAN,
        grade_pct: f32::NAN,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    let activity = recorder.finish();
    assert_eq!(activity.records.len(), 1);
    assert_eq!(activity.records[0].elapsed_s, 1);
    assert_eq!(activity.records[0].power_w, Some(80.0));
    assert_eq!(activity.records[0].cadence_rpm, None);
    assert_eq!(activity.records[0].speed_mps, None);
    assert_eq!(activity.records[0].distance_m, None);
    assert_eq!(activity.summary.elapsed_s, 1.0);
    let empty = Recorder::new(meta()).finish();
    assert!(empty.records.is_empty());
    assert_eq!(empty.summary.elapsed_s, 0.0);
    assert_eq!(empty.summary.distance_m, 0.0);
}

#[test]
fn normalised_power_is_the_fourth_power_mean() {
    let mut steady = Recorder::new(meta());
    for second in 0..=30 {
        steady.push(RideSample {
            power_w: Some(200.0),
            ..sample(f64::from(second), 1)
        });
    }
    let steady = steady.finish();
    let normalized = steady.summary.normalized_power_w.expect("30 s of power");
    assert!((normalized - 200.0).abs() < 0.01, "{normalized}");

    let mut varying = Recorder::new(meta());
    for second in 0..=30 {
        let power = if second < 15 { 100.0 } else { 300.0 };
        varying.push(RideSample {
            power_w: Some(power),
            ..sample(f64::from(second), 1)
        });
    }
    let mean_a = 200.0_f64;
    let mean_b = 6200.0_f64 / 30.0;
    let expected = ((mean_a.powi(4) + mean_b.powi(4)) / 2.0).powf(0.25) as f32;
    let actual = varying
        .finish()
        .summary
        .normalized_power_w
        .expect("two windows");
    assert!((actual - expected).abs() < 0.05, "{actual} vs {expected}");

    let mut short = Recorder::new(meta());
    for second in 0..30 {
        short.push(RideSample {
            power_w: Some(200.0),
            ..sample(f64::from(second), 1)
        });
    }
    assert_eq!(short.finish().summary.normalized_power_w, None);

    let mut gapped = Recorder::new(meta());
    for second in 0..=20 {
        gapped.push(RideSample {
            power_w: Some(200.0),
            ..sample(f64::from(second), 1)
        });
    }
    for second in 100..=120 {
        gapped.push(RideSample {
            power_w: Some(200.0),
            distance_m: f64::from(second),
            ..sample(f64::from(second), 1)
        });
    }
    assert_eq!(gapped.finish().summary.normalized_power_w, None);
}
