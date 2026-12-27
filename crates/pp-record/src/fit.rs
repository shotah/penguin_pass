//! FIT activity encoder and the atomic file write.
//!
//! Encoding goes through `rustyfit`. Invalid FIT sentinels are left in place
//! for sensors that were never reported, and `rustyfit` omits those fields.

use std::fs::{self, File, OpenOptions};
use std::io::{self, ErrorKind};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use embedded_io_adapters::std::FromStd;
use rustyfit::Encoder;
use rustyfit::profile::{mesgdef, typedef};
use rustyfit::proto::{FIT, Message};
use rustyfit::semconv;

use crate::{
    Activity, ActivitySummary, LapSummary, MIN_WRITTEN_DISTANCE_M, MIN_WRITTEN_ELAPSED_S,
    RecordedSecond, RideMeta, SkipReason, WriteOutcome,
};

const PRODUCT_PENGUIN_PASS: u16 = 1;
const PRODUCT_NAME: &str = "Penguin Pass";

/// Meters per degree of latitude (WGS84 approximation).
const METERS_PER_DEGREE_LAT: f64 = 111_320.0;

/// Remote eastern South Pacific for fake GPS islands (Point Nemo / open gyre).
///
/// FNV-1a of the course title picks `col` and `row` on a square grid with 1.2°
/// pitch (~133 km per cell, enough for a ~100 km generated loop). Origins sit
/// in empty ocean south of Pitcairn and east of the date line, away from New
/// Zealand, Australia, and tropical archipelagos. Arbitrary titles may still
/// collide; the grid is large enough that the four shipped built-in titles do
/// not share a cell.
const ORIGIN_CELL_DEG: f64 = 1.2;
const ORIGIN_GRID_CELLS: u64 = 17;

pub(crate) const FAKE_GPS_OCEAN_LAT_MIN_DEG: f64 = -50.0;
pub(crate) const FAKE_GPS_OCEAN_LON_MIN_DEG: f64 = -140.0;
pub(crate) const FAKE_GPS_OCEAN_LAT_MAX_DEG: f64 =
    FAKE_GPS_OCEAN_LAT_MIN_DEG + (ORIGIN_GRID_CELLS - 1) as f64 * ORIGIN_CELL_DEG;
/// Western Pacific date-line side of the grid (~−120°).
pub(crate) const FAKE_GPS_OCEAN_LON_MAX_DEG: f64 =
    FAKE_GPS_OCEAN_LON_MIN_DEG + (ORIGIN_GRID_CELLS - 1) as f64 * ORIGIN_CELL_DEG;

const ORIGIN_LAT_BASE_DEG: f64 = FAKE_GPS_OCEAN_LAT_MIN_DEG;
const ORIGIN_LON_BASE_DEG: f64 = FAKE_GPS_OCEAN_LON_MIN_DEG;

#[cfg(test)]
pub(crate) fn course_fake_gps_origin_degrees(course_name: &str) -> (f64, f64) {
    let origin = CourseGpsOrigin::from_course_name(course_name);
    (origin.lat_deg, origin.lon_deg)
}

#[derive(Debug, Clone, Copy)]
struct GpsPosition {
    lat: i32,
    lon: i32,
}

#[derive(Debug, Clone, Copy)]
struct CourseGpsOrigin {
    lat_deg: f64,
    lon_deg: f64,
    meters_per_degree_lon: f64,
}

impl CourseGpsOrigin {
    fn from_course_name(course_name: &str) -> Self {
        let hash = fnv1a64(course_name.as_bytes());
        let col = hash % ORIGIN_GRID_CELLS;
        let row = (hash >> 32) % ORIGIN_GRID_CELLS;
        let lat_deg = ORIGIN_LAT_BASE_DEG + row as f64 * ORIGIN_CELL_DEG;
        let lon_deg = ORIGIN_LON_BASE_DEG + col as f64 * ORIGIN_CELL_DEG;
        debug_assert!((FAKE_GPS_OCEAN_LAT_MIN_DEG..=FAKE_GPS_OCEAN_LAT_MAX_DEG).contains(&lat_deg));
        debug_assert!((FAKE_GPS_OCEAN_LON_MIN_DEG..=FAKE_GPS_OCEAN_LON_MAX_DEG).contains(&lon_deg));
        let lat_rad = lat_deg.to_radians();
        let meters_per_degree_lon = METERS_PER_DEGREE_LAT * lat_rad.cos();
        Self {
            lat_deg,
            lon_deg,
            meters_per_degree_lon,
        }
    }

    fn map(&self, east_m: f32, north_m: f32) -> Option<GpsPosition> {
        if !east_m.is_finite() || !north_m.is_finite() {
            return None;
        }
        let lat_deg = self.lat_deg + f64::from(north_m) / METERS_PER_DEGREE_LAT;
        let lon_deg = self.lon_deg + f64::from(east_m) / self.meters_per_degree_lon;
        let lat = semconv::to_semicircles(lat_deg)?;
        let lon = semconv::to_semicircles(lon_deg)?;
        Some(GpsPosition { lat, lon })
    }
}

fn fnv1a64(bytes: &[u8]) -> u64 {
    const OFFSET: u64 = 14_695_981_039_346_656_037;
    const PRIME: u64 = 1_099_511_628_211;
    let mut hash = OFFSET;
    for &byte in bytes {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(PRIME);
    }
    hash
}

fn map_record(origin: &CourseGpsOrigin, record: &RecordedSecond) -> Option<GpsPosition> {
    let east = record.east_m?;
    let north = record.north_m?;
    origin.map(east, north)
}

fn first_last_mapped<'a>(
    origin: &CourseGpsOrigin,
    records: impl IntoIterator<Item = &'a RecordedSecond>,
) -> (Option<GpsPosition>, Option<GpsPosition>) {
    let mut start = None;
    let mut end = None;
    for record in records {
        if let Some(position) = map_record(origin, record) {
            if start.is_none() {
                start = Some(position);
            }
            end = Some(position);
        }
    }
    (start, end)
}

fn assign_position_lat_lon(message_lat: &mut i32, message_lon: &mut i32, position: GpsPosition) {
    *message_lat = position.lat;
    *message_lon = position.lon;
}

fn assign_session_positions(
    message: &mut mesgdef::Session,
    start: Option<GpsPosition>,
    end: Option<GpsPosition>,
) {
    if let Some(position) = start {
        assign_position_lat_lon(
            &mut message.start_position_lat,
            &mut message.start_position_long,
            position,
        );
    }
    if let Some(position) = end {
        assign_position_lat_lon(
            &mut message.end_position_lat,
            &mut message.end_position_long,
            position,
        );
    }
}

fn assign_lap_positions(
    message: &mut mesgdef::Lap,
    start: Option<GpsPosition>,
    end: Option<GpsPosition>,
) {
    if let Some(position) = start {
        assign_position_lat_lon(
            &mut message.start_position_lat,
            &mut message.start_position_long,
            position,
        );
    }
    if let Some(position) = end {
        assign_position_lat_lon(
            &mut message.end_position_lat,
            &mut message.end_position_long,
            position,
        );
    }
}

fn lap_records<'a>(activity: &'a Activity, lap: &LapSummary) -> Vec<&'a RecordedSecond> {
    let start_s = whole_seconds(lap.start_s);
    let end_s = whole_seconds(lap.end_s).max(start_s);
    activity
        .records
        .iter()
        .filter(|record| {
            record.lap == lap.lap && record.elapsed_s >= start_s && record.elapsed_s <= end_s
        })
        .collect()
}

pub(crate) fn write_activity(activity: &Activity, dir: &Path) -> io::Result<WriteOutcome> {
    if let Some(reason) = skip_reason(activity) {
        return Ok(WriteOutcome::Skipped(reason));
    }
    let stem = file_stem(&activity.meta)?;
    fs::create_dir_all(dir)?;
    let (tmp, mut file) = create_temp(dir, &stem)?;
    let _remove_tmp = RemoveOnDrop(tmp.clone());
    let mut fit = encode(activity)?;
    {
        let mut writer = FromStd::new(&mut file);
        Encoder::new()
            .encode(&mut writer, &mut fit)
            .map_err(|err| io::Error::new(ErrorKind::InvalidData, err.to_string()))?;
    }
    file.sync_all()?;
    drop(file);
    let path = commit(&tmp, dir, &stem)?;
    Ok(WriteOutcome::Written(path))
}

fn skip_reason(activity: &Activity) -> Option<SkipReason> {
    if activity.summary.elapsed_s < MIN_WRITTEN_ELAPSED_S {
        return Some(SkipReason::TooShort {
            elapsed_s: activity.summary.elapsed_s,
        });
    }
    if activity.summary.distance_m < MIN_WRITTEN_DISTANCE_M {
        return Some(SkipReason::TooShortDistance {
            distance_m: activity.summary.distance_m,
        });
    }
    None
}

fn encode(activity: &Activity) -> io::Result<FIT> {
    let start_unix = unix_of(activity.meta.started_at)?;
    let end_extra = end_offset(activity);
    let start = fit_time(start_unix)?;
    let end = unix_plus(start_unix, end_extra)?;
    let origin = CourseGpsOrigin::from_course_name(&activity.meta.course_name);
    let (session_start, session_end) = first_last_mapped(&origin, &activity.records);
    let mut messages = Vec::with_capacity(activity.records.len() + activity.laps.len() + 8);
    messages.push(Message::from(file_id(start)));
    messages.extend(device_messages(&activity.meta, start));
    messages.push(Message::from(timer_event(start, typedef::EventType::START)));
    for record in &activity.records {
        messages.push(Message::from(record_message(
            unix_plus(start_unix, record.elapsed_s)?,
            &origin,
            record,
        )));
    }
    messages.push(Message::from(timer_event(
        end,
        typedef::EventType::STOP_ALL,
    )));
    for (index, lap) in activity.laps.iter().enumerate() {
        let lap_slice = lap_records(activity, lap);
        let (lap_start, lap_end) = first_last_mapped(&origin, lap_slice);
        messages.push(Message::from(lap_message(
            unix_plus(start_unix, whole_seconds(lap.start_s))?,
            unix_plus(start_unix, whole_seconds(lap.end_s))?,
            index,
            lap,
            lap_start,
            lap_end,
        )));
    }
    messages.push(Message::from(session_message(
        start,
        end,
        &activity.meta,
        &activity.summary,
        activity.laps.len(),
        session_start,
        session_end,
    )));
    messages.push(Message::from(activity_message(end, &activity.summary)));
    Ok(FIT {
        messages,
        ..FIT::default()
    })
}

fn file_id(start: typedef::DateTime) -> mesgdef::FileId {
    let mut file_id = mesgdef::FileId::new();
    file_id.r#type = typedef::File::ACTIVITY;
    file_id.manufacturer = typedef::Manufacturer::DEVELOPMENT;
    file_id.product = PRODUCT_PENGUIN_PASS;
    file_id.time_created = start;
    file_id.product_name = PRODUCT_NAME.into();
    file_id
}

fn device_messages(meta: &RideMeta, start: typedef::DateTime) -> Vec<Message> {
    let mut messages = Vec::with_capacity(2);
    let mut creator = mesgdef::DeviceInfo::new();
    creator.timestamp = start;
    creator.device_index = typedef::DeviceIndex::CREATOR;
    creator.manufacturer = typedef::Manufacturer::DEVELOPMENT;
    creator.product = PRODUCT_PENGUIN_PASS;
    creator.product_name = PRODUCT_NAME.into();
    let version = meta.game_version.trim();
    if !version.is_empty() {
        creator.descriptor = clip(version, 64).into();
    }
    messages.push(Message::from(creator));
    if let Some(name) = meta
        .trainer_name
        .as_deref()
        .map(str::trim)
        .filter(|name| !name.is_empty())
    {
        let mut trainer = mesgdef::DeviceInfo::new();
        trainer.timestamp = start;
        trainer.device_index = typedef::DeviceIndex(1);
        trainer.product_name = clip(name, 64).into();
        messages.push(Message::from(trainer));
    }
    messages
}

fn timer_event(when: typedef::DateTime, event_type: typedef::EventType) -> mesgdef::Event {
    let mut event = mesgdef::Event::new();
    event.timestamp = when;
    event.event = typedef::Event::TIMER;
    event.event_type = event_type;
    event
}

fn record_message(
    when: typedef::DateTime,
    origin: &CourseGpsOrigin,
    record: &RecordedSecond,
) -> mesgdef::Record {
    let mut message = mesgdef::Record::new();
    message.timestamp = when;
    if let Some(position) = map_record(origin, record) {
        assign_position_lat_lon(
            &mut message.position_lat,
            &mut message.position_long,
            position,
        );
    }
    if let Some(distance) = record.distance_m {
        assign_u32(&mut message.distance, scale_u32(distance, 100.0));
    }
    if let Some(speed) = record.speed_mps {
        let raw = scale_u32(f64::from(speed), 1000.0);
        if let Some(raw) = raw {
            assign_u32(&mut message.enhanced_speed, Some(raw));
            if let Ok(narrow) = u16::try_from(raw)
                && narrow != u16::MAX
            {
                message.speed = narrow;
            }
        }
    }
    if let Some(altitude) = record.altitude_m {
        let scaled = altitude_raw(altitude);
        if let Some(raw) = scaled {
            assign_u32(&mut message.enhanced_altitude, Some(raw));
            if let Ok(narrow) = u16::try_from(raw)
                && narrow != u16::MAX
            {
                message.altitude = narrow;
            }
        }
    }
    if let Some(grade) = record.grade_pct.and_then(grade_raw) {
        message.grade = grade;
    }
    if let Some(power) = record.power_w.and_then(round_u16) {
        message.power = power;
    }
    if let Some(cadence) = record.cadence_rpm.and_then(|value| round_u8(value, 0)) {
        message.cadence = cadence;
    }
    if let Some(heart) = record.heart_rate_bpm.and_then(|value| round_u8(value, 1)) {
        message.heart_rate = heart;
    }
    message
}

fn lap_message(
    start: typedef::DateTime,
    end: typedef::DateTime,
    index: usize,
    lap: &LapSummary,
    lap_start: Option<GpsPosition>,
    lap_end: Option<GpsPosition>,
) -> mesgdef::Lap {
    let mut message = mesgdef::Lap::new();
    if let Ok(index) = u16::try_from(index)
        && index != u16::MAX
    {
        message.message_index = typedef::MessageIndex(index);
    }
    message.timestamp = end;
    message.start_time = start;
    message.event = typedef::Event::LAP;
    message.event_type = typedef::EventType::STOP;
    message.sport = typedef::Sport::CYCLING;
    message.sub_sport = typedef::SubSport::VIRTUAL_ACTIVITY;
    let elapsed = (lap.end_s - lap.start_s).max(0.0);
    assign_u32(&mut message.total_elapsed_time, scale_u32(elapsed, 1000.0));
    assign_u32(
        &mut message.total_timer_time,
        scale_u32(lap.moving_s, 1000.0),
    );
    assign_u32(
        &mut message.total_distance,
        scale_u32(lap.distance_m, 100.0),
    );
    if let Some(ascent) = round_u16(lap.ascent_m) {
        message.total_ascent = ascent;
    }
    assign_speed(&mut message.avg_speed, lap.average_speed_mps);
    assign_speed(&mut message.max_speed, lap.max_speed_mps);
    assign_u16(&mut message.avg_power, lap.average_power_w);
    assign_u16(&mut message.max_power, lap.max_power_w);
    assign_u8(&mut message.avg_cadence, lap.average_cadence_rpm, 0);
    assign_u8(&mut message.max_cadence, lap.max_cadence_rpm, 0);
    assign_u8(&mut message.avg_heart_rate, lap.average_heart_rate_bpm, 1);
    assign_u8(&mut message.max_heart_rate, lap.max_heart_rate_bpm, 1);
    assign_lap_positions(&mut message, lap_start, lap_end);
    message
}

fn session_message(
    start: typedef::DateTime,
    end: typedef::DateTime,
    meta: &RideMeta,
    summary: &ActivitySummary,
    lap_count: usize,
    session_start: Option<GpsPosition>,
    session_end: Option<GpsPosition>,
) -> mesgdef::Session {
    let mut message = mesgdef::Session::new();
    message.timestamp = end;
    message.start_time = start;
    message.event = typedef::Event::SESSION;
    message.event_type = typedef::EventType::STOP;
    message.sport = typedef::Sport::CYCLING;
    message.sub_sport = typedef::SubSport::VIRTUAL_ACTIVITY;
    assign_u32(
        &mut message.total_elapsed_time,
        scale_u32(summary.elapsed_s, 1000.0),
    );
    assign_u32(
        &mut message.total_timer_time,
        scale_u32(summary.moving_s, 1000.0),
    );
    assign_u32(
        &mut message.total_distance,
        scale_u32(summary.distance_m, 100.0),
    );
    if let Some(ascent) = round_u16(summary.ascent_m) {
        message.total_ascent = ascent;
    }
    assign_speed(&mut message.avg_speed, summary.average_speed_mps);
    assign_speed(&mut message.max_speed, summary.max_speed_mps);
    assign_u16(&mut message.avg_power, summary.average_power_w);
    assign_u16(&mut message.max_power, summary.max_power_w);
    assign_u16(&mut message.normalized_power, summary.normalized_power_w);
    assign_u16(&mut message.total_calories, summary.total_calories_kcal);
    assign_u8(&mut message.avg_cadence, summary.average_cadence_rpm, 0);
    assign_u8(&mut message.max_cadence, summary.max_cadence_rpm, 0);
    assign_u8(
        &mut message.avg_heart_rate,
        summary.average_heart_rate_bpm,
        1,
    );
    assign_u8(&mut message.max_heart_rate, summary.max_heart_rate_bpm, 1);
    if let Ok(laps) = u16::try_from(lap_count)
        && laps != u16::MAX
    {
        message.num_laps = laps;
    }
    if meta.ftp_w > 0 && meta.ftp_w != u16::MAX {
        message.threshold_power = meta.ftp_w;
    }
    assign_session_positions(&mut message, session_start, session_end);
    message
}

fn activity_message(end: typedef::DateTime, summary: &ActivitySummary) -> mesgdef::Activity {
    let mut message = mesgdef::Activity::new();
    message.timestamp = end;
    message.num_sessions = 1;
    message.r#type = typedef::Activity::MANUAL;
    message.event = typedef::Event::ACTIVITY;
    message.event_type = typedef::EventType::STOP;
    assign_u32(
        &mut message.total_timer_time,
        scale_u32(summary.moving_s, 1000.0),
    );
    message
}

fn assign_u32(slot: &mut u32, value: Option<u32>) {
    if let Some(value) = value {
        *slot = value;
    }
}

fn assign_u16(slot: &mut u16, value: Option<f32>) {
    if let Some(value) = value.and_then(round_u16) {
        *slot = value;
    }
}

fn assign_u8(slot: &mut u8, value: Option<f32>, min: u8) {
    if let Some(value) = value.and_then(|value| round_u8(value, min)) {
        *slot = value;
    }
}

fn assign_speed(slot: &mut u16, meters_per_second: Option<f32>) {
    let Some(speed) = meters_per_second else {
        return;
    };
    let Some(raw) = scale_u32(f64::from(speed), 1000.0) else {
        return;
    };
    if let Ok(narrow) = u16::try_from(raw)
        && narrow != u16::MAX
    {
        *slot = narrow;
    }
}

fn scale_u32(value: f64, scale: f64) -> Option<u32> {
    if !value.is_finite() || !scale.is_finite() || scale <= 0.0 || value < 0.0 {
        return None;
    }
    let scaled = (value * scale).round();
    if !scaled.is_finite() || scaled < 0.0 || scaled >= f64::from(u32::MAX) {
        return None;
    }
    Some(scaled as u32)
}

fn altitude_raw(meters: f32) -> Option<u32> {
    if !meters.is_finite() {
        return None;
    }
    let scaled = ((f64::from(meters) + 500.0) * 5.0).round();
    if !scaled.is_finite() || scaled < 0.0 || scaled >= f64::from(u32::MAX) {
        return None;
    }
    Some(scaled as u32)
}

fn grade_raw(percent: f32) -> Option<i16> {
    if !percent.is_finite() {
        return None;
    }
    let scaled = (f64::from(percent) * 100.0).round();
    if !scaled.is_finite() || scaled < f64::from(i16::MIN) || scaled >= f64::from(i16::MAX) {
        return None;
    }
    Some(scaled as i16)
}

fn round_u16(value: f32) -> Option<u16> {
    if !value.is_finite() || value < 0.0 {
        return None;
    }
    let rounded = value.round();
    if rounded >= f32::from(u16::MAX) {
        return None;
    }
    Some(rounded as u16)
}

fn round_u8(value: f32, min: u8) -> Option<u8> {
    if !value.is_finite() || value < f32::from(min) {
        return None;
    }
    let rounded = value.round();
    if rounded >= f32::from(u8::MAX) {
        return None;
    }
    Some(rounded as u8)
}

fn whole_seconds(elapsed_s: f64) -> u64 {
    if !elapsed_s.is_finite() || elapsed_s <= 0.0 {
        return 0;
    }
    let floored = elapsed_s.floor();
    if floored > 1.0e12 { 0 } else { floored as u64 }
}

fn end_offset(activity: &Activity) -> u64 {
    let last_record = activity
        .records
        .last()
        .map(|record| record.elapsed_s)
        .unwrap_or(0);
    let elapsed = activity.summary.elapsed_s;
    if !elapsed.is_finite() || elapsed <= 0.0 {
        return last_record;
    }
    let rounded = elapsed.round();
    if !rounded.is_finite() || rounded <= 0.0 || rounded > 1.0e12 {
        return last_record;
    }
    (rounded as u64).max(last_record)
}

fn unix_of(time: SystemTime) -> io::Result<u64> {
    time.duration_since(SystemTime::UNIX_EPOCH)
        .map(|duration| duration.as_secs())
        .map_err(|_| io::Error::new(ErrorKind::InvalidInput, "ride start is before 1970-01-01"))
}

fn fit_time(unix: u64) -> io::Result<typedef::DateTime> {
    let secs = i64::try_from(unix).map_err(|_| {
        io::Error::new(
            ErrorKind::InvalidInput,
            "timestamp does not fit in the FIT clock",
        )
    })?;
    let stamp = typedef::DateTime::from_unix_timestamp(secs);
    if stamp.unix_timestamp().is_none() {
        return Err(io::Error::new(
            ErrorKind::InvalidInput,
            "timestamp is outside the FIT range",
        ));
    }
    Ok(stamp)
}

fn unix_plus(start: u64, extra: u64) -> io::Result<typedef::DateTime> {
    let sum = start
        .checked_add(extra)
        .ok_or_else(|| io::Error::new(ErrorKind::InvalidInput, "ride timestamp overflowed"))?;
    fit_time(sum)
}

fn file_stem(meta: &RideMeta) -> io::Result<String> {
    let local = local_unix(unix_of(meta.started_at)?, meta.utc_offset_s)?;
    let stamp = format_stamp(local);
    Ok(format!("{stamp}-{}", course_slug(&meta.course_name)))
}

/// Shift a UTC unix time by a fixed offset for the file name only.
fn local_unix(unix: u64, offset_s: i32) -> io::Result<u64> {
    let shifted = i64::try_from(unix)
        .unwrap_or(i64::MAX)
        .saturating_add(i64::from(offset_s));
    if shifted < 0 {
        return Err(io::Error::new(
            ErrorKind::InvalidInput,
            "local file name is before 1970-01-01",
        ));
    }
    u64::try_from(shifted).map_err(|_| {
        io::Error::new(
            ErrorKind::InvalidInput,
            "local file name does not fit in the clock",
        )
    })
}

fn format_stamp(unix: u64) -> String {
    let days = unix / 86_400;
    let time_of_day = unix % 86_400;
    let hour = time_of_day / 3_600;
    let minute = (time_of_day % 3_600) / 60;
    let (year, month, day) = civil_from_days(days);
    format!("{year:04}-{month:02}-{day:02}-{hour:02}{minute:02}")
}

fn format_stamp_seconds(unix: u64) -> String {
    let days = unix / 86_400;
    let time_of_day = unix % 86_400;
    let hour = time_of_day / 3_600;
    let minute = (time_of_day % 3_600) / 60;
    let second = time_of_day % 60;
    let (year, month, day) = civil_from_days(days);
    format!("{year:04}-{month:02}-{day:02}-{hour:02}{minute:02}{second:02}")
}

/// `YYYY-MM-DD-HHMMSS-<slug>.png` in local unix time.
///
/// `local_unix_s` is already shifted. A negative value is treated as 0.
/// The slug uses the same rules as a FIT course name.
/// An empty slug becomes `ride`.
#[must_use]
pub fn screenshot_file_name(segment: &str, local_unix_s: i64) -> String {
    let unix = u64::try_from(local_unix_s.max(0)).unwrap_or(0);
    let stamp = format_stamp_seconds(unix);
    format!("{stamp}-{}.png", course_slug(segment))
}

/// Howard Hinnant's `civil_from_days`. `days` is the count since 1970-01-01.
fn civil_from_days(days: u64) -> (i32, u32, u32) {
    let z = i64::try_from(days).unwrap_or(i64::MAX) + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = u64::try_from(z - era * 146_097).unwrap_or(0);
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let year = i64::try_from(yoe).unwrap_or(0) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if month <= 2 { year + 1 } else { year };
    (
        i32::try_from(year).unwrap_or(i32::MAX),
        u32::try_from(month).unwrap_or(1),
        u32::try_from(day).unwrap_or(1),
    )
}

fn course_slug(name: &str) -> String {
    let mut slug = String::new();
    let mut hyphen = false;
    for character in name.chars() {
        if character.is_ascii_alphanumeric() {
            slug.push(character.to_ascii_lowercase());
            hyphen = false;
        } else if !slug.is_empty() && !hyphen {
            slug.push('-');
            hyphen = true;
        }
    }
    if slug.ends_with('-') {
        slug.pop();
    }
    if slug.len() > 80 {
        slug.truncate(80);
        if slug.ends_with('-') {
            slug.pop();
        }
    }
    if slug.is_empty() {
        "ride".to_owned()
    } else {
        slug
    }
}

fn clip(text: &str, max: usize) -> String {
    if text.len() <= max {
        return text.to_owned();
    }
    let mut end = max;
    while end > 0 && !text.is_char_boundary(end) {
        end -= 1;
    }
    text[..end].to_owned()
}

fn create_temp(dir: &Path, stem: &str) -> io::Result<(PathBuf, File)> {
    for n in 0..100 {
        let name = if n == 0 {
            format!(".{stem}.{}.tmp", std::process::id())
        } else {
            format!(".{stem}.{}.{n}.tmp", std::process::id())
        };
        let path = dir.join(name);
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(file) => return Ok((path, file)),
            Err(err) if err.kind() == ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(err),
        }
    }
    Err(io::Error::new(
        ErrorKind::AlreadyExists,
        "could not create a temporary activity file",
    ))
}

fn commit(tmp: &Path, dir: &Path, stem: &str) -> io::Result<PathBuf> {
    for n in 1..10_000 {
        let name = if n == 1 {
            format!("{stem}.fit")
        } else {
            format!("{stem}-{n}.fit")
        };
        let dest = dir.join(name);
        match fs::hard_link(tmp, &dest) {
            Ok(()) => return Ok(dest),
            Err(err) if err.kind() == ErrorKind::AlreadyExists => continue,
            Err(_) if dest.exists() => continue,
            Err(_) => {
                fs::rename(tmp, &dest)?;
                return Ok(dest);
            }
        }
    }
    Err(io::Error::new(
        ErrorKind::AlreadyExists,
        "no free activity file name",
    ))
}

struct RemoveOnDrop(PathBuf);

impl Drop for RemoveOnDrop {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

#[cfg(test)]
#[path = "fit_tests.rs"]
mod tests;
