use super::*;
use crate::{Recorder, RideMeta, RideSample};
use fitparser::Value;
use fitparser::de::from_reader_with_options;
use fitparser::profile::MesgNum;
use std::collections::HashSet;
use std::time::Duration;

fn meta(course: &str) -> RideMeta {
    RideMeta {
        started_at: SystemTime::UNIX_EPOCH + Duration::from_secs(1_700_000_000),
        course_name: course.to_owned(),
        rider_mass_kg: 75.0,
        bike_mass_kg: 9.0,
        ftp_w: 250,
        trainer_name: Some("Tacx Neo".to_owned()),
        game_version: "0.1.0".to_owned(),
        utc_offset_s: 0,
    }
}

fn temp_dir(label: &str) -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let dir =
        std::env::temp_dir().join(format!("pp-record-{label}-{}-{nanos}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    dir
}

fn long_enough(course: &str, seconds: u32, distance_per_second: f64) -> Activity {
    let mut recorder = Recorder::new(meta(course));
    for second in 0..=seconds {
        let elapsed = f64::from(second);
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: Some(180.0),
            cadence_rpm: Some(90.0),
            heart_rate_bpm: Some(140),
            speed_mps: 5.0,
            distance_m: distance_per_second * elapsed,
            altitude_m: 1.0,
            grade_pct: 0.0,
            east_m: None,
            north_m: None,
            lap: 1,
        });
    }
    recorder.finish()
}

#[test]
fn short_rides_are_not_written() {
    let dir = temp_dir("skip");
    let empty = Recorder::new(meta("Penguin Pass")).finish();
    match empty.write(&dir).unwrap() {
        WriteOutcome::Skipped(SkipReason::TooShort { elapsed_s }) => {
            assert_eq!(elapsed_s, 0.0);
        }
        other => panic!("expected a short-ride skip, got {other:?}"),
    }

    let mut brief = Recorder::new(meta("Penguin Pass"));
    brief.push(RideSample {
        elapsed_s: 0.0,
        distance_m: 0.0,
        power_w: Some(200.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: 8.0,
        altitude_m: 0.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    brief.push(RideSample {
        elapsed_s: 30.0,
        distance_m: 500.0,
        power_w: Some(200.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: 8.0,
        altitude_m: 0.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    match brief.finish().write(&dir).unwrap() {
        WriteOutcome::Skipped(SkipReason::TooShort { .. }) => {}
        other => panic!("duration is checked first, got {other:?}"),
    }

    let mut far = Recorder::new(meta("Penguin Pass"));
    far.push(RideSample {
        elapsed_s: 0.0,
        distance_m: 0.0,
        power_w: Some(100.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: 1.0,
        altitude_m: 0.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    far.push(RideSample {
        elapsed_s: 90.0,
        distance_m: 50.0,
        power_w: Some(100.0),
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_mps: 1.0,
        altitude_m: 0.0,
        grade_pct: 0.0,
        east_m: None,
        north_m: None,
        lap: 1,
    });
    match far.finish().write(&dir).unwrap() {
        WriteOutcome::Skipped(SkipReason::TooShortDistance { distance_m }) => {
            assert_eq!(distance_m, 50.0);
        }
        other => panic!("expected a short-distance skip, got {other:?}"),
    }
    assert!(fs::read_dir(&dir).unwrap().next().is_none());
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn file_names_do_not_overwrite() {
    let dir = temp_dir("name");
    let activity = long_enough("Penguin Pass!", 60, 2.0);
    let WriteOutcome::Written(first) = activity.write(&dir).unwrap() else {
        panic!("a 60 s, 120 m ride is written");
    };
    assert_eq!(
        first.file_name().and_then(|name| name.to_str()),
        Some("2023-11-14-2213-penguin-pass.fit")
    );
    let bytes = fs::read(&first).unwrap();
    let WriteOutcome::Written(second) = activity.write(&dir).unwrap() else {
        panic!("the second ride still writes");
    };
    assert_eq!(
        second.file_name().and_then(|name| name.to_str()),
        Some("2023-11-14-2213-penguin-pass-2.fit")
    );
    assert_eq!(fs::read(&first).unwrap(), bytes);

    let blank = long_enough("   ", 60, 2.0);
    let WriteOutcome::Written(third) = blank.write(&dir).unwrap() else {
        panic!("an empty course name still writes");
    };
    assert_eq!(
        third.file_name().and_then(|name| name.to_str()),
        Some("2023-11-14-2213-ride.fit")
    );
    let leftovers: Vec<_> = fs::read_dir(&dir)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
        .filter(|name| name.ends_with(".tmp") || name.starts_with('.'))
        .collect();
    assert!(leftovers.is_empty(), "{leftovers:?}");
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn file_name_uses_the_local_offset_and_fit_timestamps_stay_utc() {
    // 2023-11-15 06:26:00 UTC.
    let started = SystemTime::UNIX_EPOCH + Duration::from_secs(1_700_029_560);
    let dir = temp_dir("offset");
    let utc = write_offset(&dir, started, 0);
    let west = write_offset(&dir, started, -480 * 60);
    let odd = write_offset(&dir, started, 345 * 60);
    assert_eq!(fit_name(&utc), "2023-11-15-0626-offset.fit");
    assert_eq!(fit_name(&west), "2023-11-14-2226-offset.fit");
    assert_eq!(fit_name(&odd), "2023-11-15-1211-offset.fit");
    assert_eq!(record_times(&utc), record_times(&west));
    assert_eq!(record_times(&utc), record_times(&odd));
    let _ = fs::remove_dir_all(&dir);
}

fn write_offset(dir: &Path, started: SystemTime, offset_s: i32) -> PathBuf {
    let mut header = meta("Offset");
    header.started_at = started;
    header.utc_offset_s = offset_s;
    let mut recorder = Recorder::new(header);
    for second in 0..=60 {
        let elapsed = f64::from(second);
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: Some(180.0),
            cadence_rpm: Some(90.0),
            heart_rate_bpm: Some(140),
            speed_mps: 5.0,
            distance_m: 2.0 * elapsed,
            altitude_m: 1.0,
            grade_pct: 0.0,
            east_m: None,
            north_m: None,
            lap: 1,
        });
    }
    let WriteOutcome::Written(path) = recorder.finish().write(dir).unwrap() else {
        panic!("offset ride should be written");
    };
    path
}

fn fit_name(path: &Path) -> String {
    path.file_name()
        .and_then(|name| name.to_str())
        .unwrap()
        .to_owned()
}

fn record_times(path: &Path) -> Vec<i64> {
    let bytes = fs::read(path).unwrap();
    parse(&bytes)
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .map(timestamp)
        .collect()
}

#[test]
fn ten_minute_ride_round_trips_through_an_independent_reader() {
    let dir = temp_dir("fit");
    let mut recorder = Recorder::new(meta("Penguin Pass"));
    for second in 0u32..600 {
        let elapsed = f64::from(second);
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: Some(180.0 + (second % 7) as f32),
            cadence_rpm: Some(80.0 + (second % 3) as f32),
            heart_rate_bpm: Some(120 + u16::try_from(second % 5).unwrap()),
            speed_mps: 8.0,
            distance_m: 8.0 * elapsed,
            altitude_m: elapsed as f32,
            grade_pct: 1.5,
            east_m: None,
            north_m: None,
            lap: 1 + second / 200,
        });
    }
    let activity = recorder.finish();
    assert_eq!(activity.records.len(), 600);
    assert!(activity.summary.normalized_power_w.is_some());
    let WriteOutcome::Written(path) = activity.write(&dir).unwrap() else {
        panic!("the ten minute ride is written");
    };
    assert_eq!(
        path.file_name().and_then(|name| name.to_str()),
        Some("2023-11-14-2213-penguin-pass.fit")
    );

    let bytes = fs::read(&path).unwrap();
    assert!(bytes.windows(4).any(|window| window == b".FIT"));
    let parsed = parse(&bytes);
    let records: Vec<_> = parsed
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .collect();
    assert_eq!(records.len(), 600);
    let mut times: Vec<i64> = records.iter().map(|record| timestamp(record)).collect();
    times.sort_unstable();
    assert_eq!(times.first().copied(), Some(1_700_000_000));
    assert_eq!(times.last().copied(), Some(1_700_000_599));

    let at = |second: i64| {
        records
            .iter()
            .find(|record| timestamp(record) == 1_700_000_000 + second)
            .unwrap_or_else(|| panic!("missing record at {second}"))
    };
    assert_close(number(field(at(0), "power")), 180.0);
    assert_close(number(field(at(0), "cadence")), 80.0);
    assert_close(number(field(at(0), "heart_rate")), 120.0);
    assert_close(number(field(at(1), "power")), 181.0);
    assert_close(number(field(at(1), "cadence")), 81.0);
    assert_close(number(field(at(1), "heart_rate")), 121.0);
    assert_close(number(field(at(599), "power")), 184.0);
    assert_close(number(field(at(599), "cadence")), 82.0);
    assert_close(number(field(at(599), "heart_rate")), 124.0);
    assert_close(number(field(at(599), "distance")), 8.0 * 599.0);
    assert_close(speed_mps(at(0)), 8.0);
    assert_close(speed_mps(at(599)), 8.0);
    assert_close(altitude_m(at(0)), 0.0);
    assert_close(altitude_m(at(599)), 599.0);

    let session = parsed
        .iter()
        .find(|message| message.kind() == MesgNum::Session)
        .expect("session message");
    assert!(
        is_named(field(session, "sport"), "cycling", 2),
        "{}",
        describe(session)
    );
    assert!(
        is_named(field(session, "sub_sport"), "virtual_activity", 58),
        "{}",
        describe(session)
    );
    assert_close(number(field(session, "total_distance")), 8.0 * 599.0);
    assert_close(number(field(session, "total_ascent")), 599.0);
    let normalized = activity.summary.normalized_power_w.unwrap().round();
    assert_close(
        number(field(session, "normalized_power")),
        f64::from(normalized),
    );
    assert!(
        field(session, "total_calories").is_none(),
        "{}",
        describe(session)
    );
    assert_eq!(
        parsed
            .iter()
            .filter(|message| message.kind() == MesgNum::Lap)
            .count(),
        3
    );
    assert_no_gps_fields(&parsed);
    let names: Vec<String> = parsed
        .iter()
        .filter_map(|message| field(message, "product_name"))
        .filter_map(text)
        .map(str::to_owned)
        .collect();
    assert!(names.iter().any(|name| name == "Penguin Pass"), "{names:?}");
    assert!(names.iter().any(|name| name == "Tacx Neo"), "{names:?}");

    let mut corrupt = bytes.clone();
    corrupt[20] ^= 0xff;
    let mut cursor = std::io::Cursor::new(corrupt);
    let options = HashSet::new();
    assert!(
        from_reader_with_options(&mut cursor, &options).is_err(),
        "a damaged file must fail the FIT CRC check"
    );
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn missing_sensors_are_omitted_from_the_file() {
    let dir = temp_dir("absent");
    let mut recorder = Recorder::new(meta("Penguin Pass"));
    for second in 0u32..=70 {
        let elapsed = f64::from(second);
        let present = second != 10;
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: present.then_some(200.0),
            cadence_rpm: present.then_some(85.0),
            heart_rate_bpm: present.then_some(130),
            speed_mps: 4.0,
            distance_m: 4.0 * elapsed,
            altitude_m: 2.0,
            grade_pct: 0.0,
            east_m: None,
            north_m: None,
            lap: 1,
        });
    }
    let WriteOutcome::Written(path) = recorder.finish().write(&dir).unwrap() else {
        panic!("70 s and 280 m is written");
    };
    let parsed = parse(&fs::read(&path).unwrap());
    let quiet = parsed
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .find(|record| timestamp(record) == 1_700_000_010)
        .expect("second 10");
    assert!(field(quiet, "power").is_none(), "{}", describe(quiet));
    assert!(field(quiet, "cadence").is_none(), "{}", describe(quiet));
    assert!(field(quiet, "heart_rate").is_none(), "{}", describe(quiet));
    assert_close(speed_mps(quiet), 4.0);
    let neighbor = parsed
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .find(|record| timestamp(record) == 1_700_000_011)
        .expect("second 11");
    assert_close(number(field(neighbor, "power")), 200.0);
    assert_close(number(field(neighbor, "cadence")), 85.0);
    assert_close(number(field(neighbor, "heart_rate")), 130.0);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn session_writes_total_calories_when_the_caller_sets_them() {
    let dir = temp_dir("fit-calories");
    let mut activity = long_enough("Penguin Pass", 90, 5.0);
    assert_eq!(activity.summary.total_calories_kcal, None);
    activity.summary.total_calories_kcal = Some(42.4);
    let WriteOutcome::Written(path) = activity.write(&dir).unwrap() else {
        panic!("calorie ride should be written");
    };
    let parsed = parse(&fs::read(&path).unwrap());
    let session = parsed
        .iter()
        .find(|message| message.kind() == MesgNum::Session)
        .expect("session message");
    assert_close(number(field(session, "total_calories")), 42.0);
    let _ = fs::remove_dir_all(&dir);
}

fn parse(bytes: &[u8]) -> Vec<fitparser::FitDataRecord> {
    let mut cursor = std::io::Cursor::new(bytes);
    let options = HashSet::new();
    from_reader_with_options(&mut cursor, &options).expect("FIT CRC and structure")
}

fn field<'a>(message: &'a fitparser::FitDataRecord, name: &str) -> Option<&'a Value> {
    message
        .fields()
        .iter()
        .find(|field| field.name() == name)
        .map(|field| field.value())
}

fn timestamp(message: &fitparser::FitDataRecord) -> i64 {
    match field(message, "timestamp") {
        Some(Value::Timestamp(time)) => time.timestamp(),
        Some(value) => number(Some(value)).unwrap_or(0.0) as i64,
        None => 0,
    }
}

fn speed_mps(message: &fitparser::FitDataRecord) -> Option<f64> {
    number(field(message, "enhanced_speed")).or_else(|| number(field(message, "speed")))
}

fn altitude_m(message: &fitparser::FitDataRecord) -> Option<f64> {
    number(field(message, "enhanced_altitude")).or_else(|| number(field(message, "altitude")))
}

fn number(value: Option<&Value>) -> Option<f64> {
    match value? {
        Value::Byte(v) | Value::UInt8(v) | Value::UInt8z(v) | Value::Enum(v) => Some(f64::from(*v)),
        Value::SInt8(v) => Some(f64::from(*v)),
        Value::UInt16(v) | Value::UInt16z(v) => Some(f64::from(*v)),
        Value::SInt16(v) => Some(f64::from(*v)),
        Value::UInt32(v) | Value::UInt32z(v) => Some(f64::from(*v)),
        Value::SInt32(v) => Some(f64::from(*v)),
        Value::Float32(v) => Some(f64::from(*v)),
        Value::Float64(v) => Some(*v),
        Value::SInt64(v) => Some(*v as f64),
        Value::UInt64(v) | Value::UInt64z(v) => Some(*v as f64),
        Value::String(text) => text.trim_end_matches('\0').parse().ok(),
        Value::Timestamp(time) => Some(time.timestamp() as f64),
        Value::Array(_) | Value::Invalid => None,
    }
}

fn text(value: &Value) -> Option<&str> {
    match value {
        Value::String(text) => Some(text.trim_end_matches('\0')),
        _ => None,
    }
}

fn is_named(value: Option<&Value>, name: &str, code: u8) -> bool {
    match value {
        Some(Value::String(text)) => text.trim_end_matches('\0').eq_ignore_ascii_case(name),
        Some(Value::Enum(v) | Value::UInt8(v) | Value::Byte(v)) => *v == code,
        Some(_) => number(value) == Some(f64::from(code)),
        None => false,
    }
}

#[test]
fn builtin_course_titles_land_on_distinct_fake_gps_origins() {
    let dir = temp_dir("builtin-origins");
    let courses = [
        "Lonely Road",
        "Millbrook Crossing",
        "Penguin Pass",
        "Redrock Caldera",
    ];
    let mut origins: Vec<(f64, f64)> = Vec::new();
    for course in courses {
        let path = write_gps_course(&dir, course, 0.0, 0.0, 0.0, 0.0);
        let (lat, lon) = course_fake_gps_origin_degrees(course);
        assert_in_fake_ocean_box(lat, lon, course);
        let origin = fit_origin_at_course_start(&path);
        assert!(
            origins.iter().all(|&(lat, lon)| {
                (origin.0 - lat).abs() > 1e-6 || (origin.1 - lon).abs() > 1e-6
            }),
            "{course} collides with an earlier built-in at {origin:?}; all {origins:?}"
        );
        origins.push(origin);
    }
    assert_eq!(origins.len(), 4);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn world_position_maps_to_fake_gps_with_session_and_lap_endpoints() {
    let dir = temp_dir("gps");
    let alpha_a = write_gps_course(&dir, "Alpha Course", 0.0, 0.0, 2_000.0, 1_000.0);
    let alpha_b = write_gps_course(&dir, "Alpha Course", 0.0, 0.0, 2_000.0, 1_000.0);
    let beta = write_gps_course(&dir, "Beta Course", 0.0, 0.0, 2_000.0, 1_000.0);

    let parsed_a = parse(&fs::read(&alpha_a).unwrap());
    let start_record = parsed_a
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .min_by_key(|record| timestamp(record))
        .expect("first record");
    assert!(field(start_record, "position_lat").is_some());
    assert!(field(start_record, "position_long").is_some());

    let start_a = position_pair(start_record).expect("start position");
    let start_b = position_pair(
        parse(&fs::read(&alpha_b).unwrap())
            .iter()
            .filter(|message| message.kind() == MesgNum::Record)
            .min_by_key(|record| timestamp(record))
            .expect("second first record"),
    )
    .expect("repeat start");
    assert!((start_a.0 - start_b.0).abs() < 1e-9);
    assert!((start_a.1 - start_b.1).abs() < 1e-9);

    let start_beta = position_pair(
        parse(&fs::read(&beta).unwrap())
            .iter()
            .filter(|message| message.kind() == MesgNum::Record)
            .min_by_key(|record| timestamp(record))
            .expect("beta first record"),
    )
    .expect("beta start");
    let delta_lat = (start_a.0 - start_beta.0).abs();
    let delta_lon = (start_a.1 - start_beta.1).abs();
    assert!(
        delta_lat > 0.01 || delta_lon > 0.01,
        "different courses should land on different islands: {start_a:?} vs {start_beta:?}"
    );

    let session = parsed_a
        .iter()
        .find(|message| message.kind() == MesgNum::Session)
        .expect("session");
    assert!(field(session, "start_position_lat").is_some());
    assert!(field(session, "start_position_long").is_some());
    assert!(field(session, "end_position_lat").is_some());
    assert!(field(session, "end_position_long").is_some());

    let lap = parsed_a
        .iter()
        .find(|message| message.kind() == MesgNum::Lap)
        .expect("lap");
    assert!(field(lap, "start_position_lat").is_some());
    assert!(field(lap, "start_position_long").is_some());
    assert!(field(lap, "end_position_lat").is_some());
    assert!(field(lap, "end_position_long").is_some());

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn rides_without_position_still_omit_gps() {
    let dir = temp_dir("nogps");
    let path = {
        let activity = long_enough("No Gps", 60, 2.0);
        let WriteOutcome::Written(path) = activity.write(&dir).unwrap() else {
            panic!("ride without position is written");
        };
        path
    };
    assert_no_gps_fields(&parse(&fs::read(&path).unwrap()));
    let _ = fs::remove_dir_all(&dir);
}

fn assert_in_fake_ocean_box(lat: f64, lon: f64, course: &str) {
    assert!(
        (FAKE_GPS_OCEAN_LAT_MIN_DEG..=FAKE_GPS_OCEAN_LAT_MAX_DEG).contains(&lat)
            && (FAKE_GPS_OCEAN_LON_MIN_DEG..=FAKE_GPS_OCEAN_LON_MAX_DEG).contains(&lon),
        "{course} origin ({lat}, {lon}) is outside the fake ocean box",
    );
}

fn fit_origin_at_course_start(path: &Path) -> (f64, f64) {
    let parsed = parse(&fs::read(path).unwrap());
    let start_record = parsed
        .iter()
        .filter(|message| message.kind() == MesgNum::Record)
        .min_by_key(|record| timestamp(record))
        .expect("first record");
    position_pair(start_record).expect("start position")
}

fn write_gps_course(
    dir: &Path,
    course: &str,
    start_east_m: f32,
    start_north_m: f32,
    end_east_m: f32,
    end_north_m: f32,
) -> PathBuf {
    let mut recorder = Recorder::new(meta(course));
    for second in 0..=60 {
        let elapsed = f64::from(second);
        let (east_m, north_m) = if second == 0 {
            (Some(start_east_m), Some(start_north_m))
        } else if second == 60 {
            (Some(end_east_m), Some(end_north_m))
        } else {
            (None, None)
        };
        recorder.push(RideSample {
            elapsed_s: elapsed,
            power_w: Some(180.0),
            cadence_rpm: Some(90.0),
            heart_rate_bpm: Some(140),
            speed_mps: 5.0,
            distance_m: 2.0 * elapsed,
            altitude_m: 10.0,
            grade_pct: 0.0,
            east_m,
            north_m,
            lap: 1,
        });
    }
    let WriteOutcome::Written(path) = recorder.finish().write(dir).unwrap() else {
        panic!("gps ride is written");
    };
    path
}

fn assert_no_gps_fields(parsed: &[fitparser::FitDataRecord]) {
    for message in parsed {
        for field in message.fields() {
            assert_ne!(field.name(), "position_lat", "{}", describe(message));
            assert_ne!(field.name(), "position_long");
            assert_ne!(field.name(), "start_position_lat");
            assert_ne!(field.name(), "start_position_long");
            assert_ne!(field.name(), "end_position_lat");
            assert_ne!(field.name(), "end_position_long");
        }
    }
}

fn position_pair(message: &fitparser::FitDataRecord) -> Option<(f64, f64)> {
    let lat = semicircle_degrees(field(message, "position_lat"))?;
    let lon = semicircle_degrees(field(message, "position_long"))?;
    Some((lat, lon))
}

fn semicircle_degrees(value: Option<&Value>) -> Option<f64> {
    let degrees = match value? {
        Value::SInt32(v) => f64::from(*v) * 180.0 / f64::from(1_i32 << 31),
        Value::SInt64(v) => (*v) as f64 * 180.0 / f64::from(1_i32 << 31),
        _ => number(value)? * 180.0 / f64::from(1_i32 << 31),
    };
    degrees.is_finite().then_some(degrees)
}

#[test]
fn screenshot_names_use_local_seconds_and_the_course_slug() {
    assert_eq!(
        screenshot_file_name("Penguin Pass climb", 90_123),
        "1970-01-02-010203-penguin-pass-climb.png"
    );
    assert_eq!(
        screenshot_file_name("Penguin Pass climb", -5),
        "1970-01-01-000000-penguin-pass-climb.png"
    );
    assert_eq!(screenshot_file_name("", 0), "1970-01-01-000000-ride.png");
}

fn assert_close(actual: Option<f64>, expected: f64) {
    let Some(actual) = actual else {
        panic!("missing value, expected {expected}");
    };
    assert!((actual - expected).abs() < 0.02, "{actual} vs {expected}");
}

fn describe(message: &fitparser::FitDataRecord) -> String {
    message
        .fields()
        .iter()
        .map(|field| format!("{}={:?}", field.name(), field.value()))
        .collect::<Vec<_>>()
        .join(", ")
}
