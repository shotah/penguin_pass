use std::path::PathBuf;

use super::{RideTrace, SampleStamp, TraceTick};

fn trace_dir(name: &str) -> PathBuf {
    let path = std::env::temp_dir().join(format!(
        "pp-session-trace-age-{name}-{}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&path);
    std::fs::create_dir_all(&path).expect("trace dir");
    path
}

fn sample(power_w: f32) -> SampleStamp {
    SampleStamp {
        power_w: Some(power_w),
        cadence_rpm: Some(80.0),
        trainer_speed_kph: None,
        trainer_distance_m: None,
        heart_rate_bpm: None,
    }
}

fn record(
    trace: &mut RideTrace,
    clock_s: f64,
    dt_s: f64,
    stamp: SampleStamp,
    previous_speed_mps: f32,
    game_speed_mps: f32,
) {
    trace.record(&TraceTick {
        clock_s,
        dt_s,
        phase: "riding",
        source: "trainer",
        link: "connected",
        sample: stamp,
        previous_speed_mps,
        game_speed_mps,
        grade_pct: 0.0,
        grade_sent_pct: None,
        distance_m: 0.0,
        power_3s_w: None,
    });
}

fn age_cell(row: &str) -> &str {
    row.split(',').nth(12).expect("sample_age_ms column")
}

#[test]
fn sample_age_is_empty_without_a_reported_sample() {
    let dir = trace_dir("absent");
    let mut trace = RideTrace::open(&dir);
    let empty = SampleStamp {
        power_w: None,
        cadence_rpm: None,
        trainer_speed_kph: None,
        trainer_distance_m: None,
        heart_rate_bpm: None,
    };
    record(&mut trace, 0.2, 0.2, empty, 0.0, 0.0);
    drop(trace);
    let text = std::fs::read_to_string(dir.join("ride.csv")).expect("ride.csv");
    let row = text.lines().nth(1).expect("data row");
    assert!(age_cell(row).is_empty(), "{row}");
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
fn sample_age_resets_on_change_and_grows_on_session_clock() {
    let dir = trace_dir("grow");
    let mut trace = RideTrace::open(&dir);
    record(&mut trace, 0.2, 0.2, sample(100.0), 0.0, 1.0);
    record(&mut trace, 0.4, 0.2, sample(100.0), 1.0, 1.0);
    record(&mut trace, 0.6, 0.2, sample(140.0), 1.0, 1.0);
    drop(trace);
    let text = std::fs::read_to_string(dir.join("ride.csv")).expect("ride.csv");
    let rows: Vec<&str> = text.lines().skip(1).collect();
    assert_eq!(rows.len(), 3);
    assert_eq!(age_cell(rows[0]), "0");
    assert_eq!(age_cell(rows[1]), "200");
    assert_eq!(age_cell(rows[2]), "0");
    let _ = std::fs::remove_dir_all(dir);
}
