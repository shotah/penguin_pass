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

use crate::{
    Activity, ActivitySummary, LapSummary, MIN_WRITTEN_DISTANCE_M, MIN_WRITTEN_ELAPSED_S,
    RecordedSecond, RideMeta, SkipReason, WriteOutcome,
};

const PRODUCT_PENGUIN_PASS: u16 = 1;
const PRODUCT_NAME: &str = "Penguin Pass";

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
    let mut messages = Vec::with_capacity(activity.records.len() + activity.laps.len() + 8);
    messages.push(Message::from(file_id(start)));
    messages.extend(device_messages(&activity.meta, start));
    messages.push(Message::from(timer_event(start, typedef::EventType::START)));
    for record in &activity.records {
        messages.push(Message::from(record_message(
            unix_plus(start_unix, record.elapsed_s)?,
            record,
        )));
    }
    messages.push(Message::from(timer_event(
        end,
        typedef::EventType::STOP_ALL,
    )));
    for (index, lap) in activity.laps.iter().enumerate() {
        messages.push(Message::from(lap_message(
            unix_plus(start_unix, whole_seconds(lap.start_s))?,
            unix_plus(start_unix, whole_seconds(lap.end_s))?,
            index,
            lap,
        )));
    }
    messages.push(Message::from(session_message(
        start,
        end,
        &activity.meta,
        &activity.summary,
        activity.laps.len(),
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

fn record_message(when: typedef::DateTime, record: &RecordedSecond) -> mesgdef::Record {
    let mut message = mesgdef::Record::new();
    message.timestamp = when;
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
    message
}

fn session_message(
    start: typedef::DateTime,
    end: typedef::DateTime,
    meta: &RideMeta,
    summary: &ActivitySummary,
    lap_count: usize,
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
