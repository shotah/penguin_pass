//! Per-second reduction and the ride summary.

use std::time::SystemTime;

/// Rides shorter than this are not written, in seconds.
pub const MIN_WRITTEN_ELAPSED_S: f64 = 60.0;

/// Rides shorter than this are not written, in meters.
pub const MIN_WRITTEN_DISTANCE_M: f64 = 100.0;

/// Speed above which a sample gap counts as moving, in meters per second.
///
/// About 1.8 km/h. A stop does not add moving time. A slow roll does.
pub const MOVING_SPEED_MPS: f32 = 0.5;

/// Sample gaps longer than this do not count as moving time, in seconds.
///
/// A pause of minutes stays in the elapsed clock and does not become a
/// string of invented moving seconds.
pub const MAX_MOVING_GAP_S: f64 = 5.0;

/// Rolling window for normalised power, in seconds.
pub const NORMALIZED_POWER_WINDOW_S: u32 = 30;

/// Who rode, and which course, for the file name and the activity header.
#[derive(Debug, Clone, PartialEq)]
pub struct RideMeta {
    /// Wall clock at the start of the ride, UTC.
    pub started_at: SystemTime,
    /// Course title. The file name is a slug of this.
    pub course_name: String,
    /// Rider mass, in kilograms. Kept for the caller. Not a FIT field.
    pub rider_mass_kg: f32,
    /// Bicycle mass, in kilograms, without the rider. Not a FIT field.
    pub bike_mass_kg: f32,
    /// Functional threshold power, in watts. Written as the session threshold.
    pub ftp_w: u16,
    /// Trainer the rider was connected to, when one was connected.
    pub trainer_name: Option<String>,
    /// Game version string. Written on the creator device info.
    pub game_version: String,
    /// Local time minus UTC, in seconds, used only for the file name.
    ///
    /// `0` keeps the name in UTC. Timestamps inside the FIT file stay UTC.
    pub utc_offset_s: i32,
}

/// One game tick.
///
/// Missing sensors stay `None`. The recorder does not invent a value.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RideSample {
    /// Ride clock, in seconds, from the start of the ride.
    pub elapsed_s: f64,
    /// Instantaneous power, in watts.
    pub power_w: Option<f32>,
    /// Cadence, in revolutions per minute.
    pub cadence_rpm: Option<f32>,
    /// Heart rate, in beats per minute.
    pub heart_rate_bpm: Option<u16>,
    /// Game speed, in meters per second.
    pub speed_mps: f32,
    /// Odometer, in meters.
    pub distance_m: f64,
    /// Elevation above the course datum, in meters.
    pub altitude_m: f32,
    /// Road grade, in percent. Positive is uphill.
    pub grade_pct: f32,
    /// World position east of the course origin, in meters. Game +X.
    pub east_m: Option<f32>,
    /// World position north of the course origin, in meters. Game +Z.
    pub north_m: Option<f32>,
    /// Course lap. The first lap is `1`. `0` is before the ride starts.
    pub lap: u32,
}

/// One stored second of the ride.
///
/// Power, cadence, and heart rate are means of the samples in that second.
/// Speed, distance, altitude, grade, and world position are the last finite sample.
#[derive(Debug, Clone, PartialEq)]
pub struct RecordedSecond {
    /// Whole seconds from the start of the ride. The FIT timestamp is the
    /// start time plus this many seconds.
    pub elapsed_s: u64,
    /// Mean power, in watts. `None` when the second had no power sample.
    pub power_w: Option<f32>,
    /// Mean cadence, in revolutions per minute.
    pub cadence_rpm: Option<f32>,
    /// Mean heart rate, in beats per minute.
    pub heart_rate_bpm: Option<f32>,
    /// Last speed, in meters per second.
    pub speed_mps: Option<f32>,
    /// Last odometer reading, in meters.
    pub distance_m: Option<f64>,
    /// Last altitude, in meters.
    pub altitude_m: Option<f32>,
    /// Last grade, in percent.
    pub grade_pct: Option<f32>,
    /// Last east offset, in meters.
    pub east_m: Option<f32>,
    /// Last north offset, in meters.
    pub north_m: Option<f32>,
    /// Lap of the last sample in the second.
    pub lap: u32,
}

/// One course lap, closed when the lap number changes or the ride ends.
#[derive(Debug, Clone, PartialEq)]
pub struct LapSummary {
    /// Lap number from the samples.
    pub lap: u32,
    /// Ride clock when this lap opened, in seconds.
    pub start_s: f64,
    /// Ride clock when the next lap opened, or when the ride ended.
    pub end_s: f64,
    /// Time spent moving on this lap, in seconds.
    pub moving_s: f64,
    /// Odometer gain on this lap, in meters.
    pub distance_m: f64,
    /// Elevation gained on this lap, in meters.
    pub ascent_m: f32,
    /// Mean of the one-second power values, in watts.
    pub average_power_w: Option<f32>,
    /// Highest one-second power, in watts.
    pub max_power_w: Option<f32>,
    /// Mean of the one-second cadence values, in revolutions per minute.
    pub average_cadence_rpm: Option<f32>,
    /// Highest one-second cadence, in revolutions per minute.
    pub max_cadence_rpm: Option<f32>,
    /// Mean of the one-second heart-rate values, in beats per minute.
    pub average_heart_rate_bpm: Option<f32>,
    /// Highest one-second heart rate, in beats per minute.
    pub max_heart_rate_bpm: Option<f32>,
    /// Lap distance divided by moving time, in meters per second.
    pub average_speed_mps: Option<f32>,
    /// Highest one-second speed, in meters per second.
    pub max_speed_mps: Option<f32>,
}

/// Totals for the session message.
#[derive(Debug, Clone, PartialEq)]
pub struct ActivitySummary {
    /// Last accepted sample's ride clock, in seconds.
    pub elapsed_s: f64,
    /// Time spent above [`MOVING_SPEED_MPS`], in seconds.
    pub moving_s: f64,
    /// Last recorded odometer reading, in meters.
    pub distance_m: f64,
    /// Elevation gained between successive one-second altitudes, in meters.
    pub ascent_m: f32,
    /// Mean of the one-second power values, in watts.
    pub average_power_w: Option<f32>,
    /// Highest one-second power, in watts.
    pub max_power_w: Option<f32>,
    /// Mean cadence, in revolutions per minute.
    pub average_cadence_rpm: Option<f32>,
    /// Highest one-second cadence, in revolutions per minute.
    pub max_cadence_rpm: Option<f32>,
    /// Mean heart rate, in beats per minute.
    pub average_heart_rate_bpm: Option<f32>,
    /// Highest one-second heart rate, in beats per minute.
    pub max_heart_rate_bpm: Option<f32>,
    /// Distance divided by moving time, in meters per second.
    ///
    /// `None` when the rider never counted as moving.
    pub average_speed_mps: Option<f32>,
    /// Highest one-second speed, in meters per second.
    pub max_speed_mps: Option<f32>,
    /// Normalised power, in watts.
    ///
    /// The fourth-power mean of 30-second rolling averages. `None` when the
    /// ride is shorter than [`NORMALIZED_POWER_WINDOW_S`], or when no 30
    /// consecutive recorded seconds have power.
    pub normalized_power_w: Option<f32>,
    /// Ride work as kilocalories.
    ///
    /// Filled by the caller from the session power integral. The recorder
    /// does not integrate a second copy. `None` leaves FIT `total_calories`
    /// unset. The cycling shortcut is 1 kJ of work ≈ 1 kcal.
    pub total_calories_kcal: Option<f32>,
}

/// Why [`Activity::write`] did not create a file.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum SkipReason {
    /// Elapsed time was under [`MIN_WRITTEN_ELAPSED_S`].
    TooShort {
        /// Elapsed time of the ride, in seconds.
        elapsed_s: f64,
    },
    /// Distance was under [`MIN_WRITTEN_DISTANCE_M`].
    ///
    /// Checked only after the ride is long enough.
    TooShortDistance {
        /// Distance of the ride, in meters.
        distance_m: f64,
    },
}

/// Result of a successful [`Activity::write`] call.
///
/// I/O failures are the `Err` side. A ride that is too short is [`Skipped`](Self::Skipped).
#[derive(Debug)]
#[must_use]
pub enum WriteOutcome {
    /// The activity file is at this path.
    Written(std::path::PathBuf),
    /// The ride was under a skip threshold. Nothing was written.
    Skipped(SkipReason),
}

/// A finished ride, ready to write.
#[derive(Debug, Clone, PartialEq)]
pub struct Activity {
    /// The meta passed to [`Recorder::new`].
    pub meta: RideMeta,
    /// One entry per recorded second, in order.
    pub records: Vec<RecordedSecond>,
    /// One entry per course lap that received a sample.
    pub laps: Vec<LapSummary>,
    /// Session totals.
    pub summary: ActivitySummary,
}

impl Activity {
    /// Write the FIT file into `dir`.
    ///
    /// The directory is created if it is missing. The write goes to a
    /// temporary name in that directory, is flushed, then renamed. An
    /// existing file is left in place; the new file gets `-2`, `-3`, and so on.
    ///
    /// # Errors
    ///
    /// Returns an error when the directory cannot be created, the file cannot
    /// be written, or the start time cannot be stored in a FIT timestamp.
    /// A short ride is [`WriteOutcome::Skipped`], not an error.
    pub fn write(&self, dir: &std::path::Path) -> std::io::Result<WriteOutcome> {
        crate::fit::write_activity(self, dir)
    }
}

/// Collects samples and reduces them to one record per second.
#[derive(Debug)]
pub struct Recorder {
    meta: RideMeta,
    last_elapsed: Option<f64>,
    moving_s: f64,
    bucket: Option<Bucket>,
    records: Vec<RecordedSecond>,
    open_lap: Option<LapSpan>,
    laps: Vec<LapSpan>,
}

impl Recorder {
    /// Start a ride. `push` may be called on every game tick.
    #[must_use]
    pub fn new(meta: RideMeta) -> Self {
        Self {
            meta,
            last_elapsed: None,
            moving_s: 0.0,
            bucket: None,
            records: Vec::new(),
            open_lap: None,
            laps: Vec::new(),
        }
    }

    /// Fold one tick into the open second.
    ///
    /// A non-finite or negative clock, or a clock that moves backwards, is
    /// ignored. A gap of minutes does not invent the missing seconds.
    pub fn push(&mut self, sample: RideSample) {
        if !sample.elapsed_s.is_finite() || sample.elapsed_s < 0.0 {
            return;
        }
        if self
            .last_elapsed
            .is_some_and(|previous| sample.elapsed_s < previous)
        {
            return;
        }
        let Some(second) = second_index(sample.elapsed_s) else {
            return;
        };
        let previous = self.last_elapsed;
        self.note_lap(sample.lap, sample.elapsed_s);
        if let Some(previous) = previous {
            self.add_moving(sample.elapsed_s - previous, sample.speed_mps);
        }
        self.last_elapsed = Some(sample.elapsed_s);
        self.fill_bucket(second, &sample);
    }

    /// Close the open second and the open lap, and compute the summary.
    #[must_use]
    pub fn finish(mut self) -> Activity {
        self.flush_bucket();
        if let Some(lap) = self.open_lap.take() {
            self.laps.push(lap);
        }
        let summary = summarize(self.last_elapsed, self.moving_s, &self.records);
        let laps = build_laps(&self.laps, &self.records);
        Activity {
            meta: self.meta,
            records: self.records,
            laps,
            summary,
        }
    }

    fn note_lap(&mut self, lap: u32, elapsed_s: f64) {
        match self.open_lap.as_mut() {
            Some(open) if open.lap == lap => open.end_s = elapsed_s,
            Some(_) => {
                if let Some(mut open) = self.open_lap.take() {
                    open.end_s = elapsed_s;
                    self.laps.push(open);
                }
                self.open_lap = Some(LapSpan::open(lap, elapsed_s));
            }
            None => self.open_lap = Some(LapSpan::open(lap, elapsed_s)),
        }
    }

    fn add_moving(&mut self, dt_s: f64, speed_mps: f32) {
        if !dt_s.is_finite() || dt_s <= 0.0 || dt_s > MAX_MOVING_GAP_S {
            return;
        }
        let Some(speed) = non_negative(speed_mps) else {
            return;
        };
        if speed <= MOVING_SPEED_MPS {
            return;
        }
        self.moving_s += dt_s;
        if let Some(lap) = self.open_lap.as_mut() {
            lap.moving_s += dt_s;
        }
    }

    fn fill_bucket(&mut self, second: u64, sample: &RideSample) {
        if self
            .bucket
            .as_ref()
            .is_some_and(|bucket| second < bucket.second)
        {
            return;
        }
        if self
            .bucket
            .as_ref()
            .is_some_and(|bucket| second > bucket.second)
        {
            self.flush_bucket();
        }
        if self.bucket.is_none() {
            self.bucket = Some(Bucket::new(second, sample.lap));
        }
        let Some(bucket) = self.bucket.as_mut() else {
            return;
        };
        bucket.lap = sample.lap;
        if let Some(power) = sample.power_w.and_then(non_negative) {
            bucket.power.push(f64::from(power));
        }
        if let Some(cadence) = sample.cadence_rpm.and_then(non_negative) {
            bucket.cadence.push(f64::from(cadence));
        }
        if let Some(heart) = sample.heart_rate_bpm.filter(|bpm| *bpm > 0) {
            bucket.heart.push(f64::from(heart));
        }
        if let Some(speed) = non_negative(sample.speed_mps) {
            bucket.speed_mps = Some(speed);
        }
        if sample.distance_m.is_finite() && sample.distance_m >= 0.0 {
            bucket.distance_m = Some(sample.distance_m);
        }
        if sample.altitude_m.is_finite() {
            bucket.altitude_m = Some(sample.altitude_m);
        }
        if sample.grade_pct.is_finite() {
            bucket.grade_pct = Some(sample.grade_pct);
        }
        if let Some(east) = sample.east_m.filter(|value| value.is_finite()) {
            bucket.east_m = Some(east);
        }
        if let Some(north) = sample.north_m.filter(|value| value.is_finite()) {
            bucket.north_m = Some(north);
        }
    }

    fn flush_bucket(&mut self) {
        if let Some(bucket) = self.bucket.take() {
            self.records.push(bucket.finish());
        }
    }
}

#[derive(Debug, Clone, Copy)]
struct LapSpan {
    lap: u32,
    start_s: f64,
    end_s: f64,
    moving_s: f64,
}

impl LapSpan {
    fn open(lap: u32, elapsed_s: f64) -> Self {
        Self {
            lap,
            start_s: elapsed_s,
            end_s: elapsed_s,
            moving_s: 0.0,
        }
    }
}

#[derive(Debug)]
struct Accum {
    sum: f64,
    count: u32,
}

impl Accum {
    fn new() -> Self {
        Self { sum: 0.0, count: 0 }
    }

    fn push(&mut self, value: f64) {
        self.sum += value;
        self.count = self.count.saturating_add(1);
    }

    fn mean(&self) -> Option<f32> {
        if self.count == 0 {
            None
        } else {
            Some((self.sum / f64::from(self.count)) as f32)
        }
    }
}

#[derive(Debug)]
struct Bucket {
    second: u64,
    lap: u32,
    power: Accum,
    cadence: Accum,
    heart: Accum,
    speed_mps: Option<f32>,
    distance_m: Option<f64>,
    altitude_m: Option<f32>,
    grade_pct: Option<f32>,
    east_m: Option<f32>,
    north_m: Option<f32>,
}

impl Bucket {
    fn new(second: u64, lap: u32) -> Self {
        Self {
            second,
            lap,
            power: Accum::new(),
            cadence: Accum::new(),
            heart: Accum::new(),
            speed_mps: None,
            distance_m: None,
            altitude_m: None,
            grade_pct: None,
            east_m: None,
            north_m: None,
        }
    }

    fn finish(self) -> RecordedSecond {
        RecordedSecond {
            elapsed_s: self.second,
            power_w: self.power.mean(),
            cadence_rpm: self.cadence.mean(),
            heart_rate_bpm: self.heart.mean(),
            speed_mps: self.speed_mps,
            distance_m: self.distance_m,
            altitude_m: self.altitude_m,
            grade_pct: self.grade_pct,
            east_m: self.east_m,
            north_m: self.north_m,
            lap: self.lap,
        }
    }
}

struct Group {
    lap: u32,
    start: usize,
    end: usize,
}

fn second_index(elapsed_s: f64) -> Option<u64> {
    let floored = elapsed_s.floor();
    if floored < 0.0 || floored > 1.0e12 {
        None
    } else {
        Some(floored as u64)
    }
}

fn non_negative(value: f32) -> Option<f32> {
    (value.is_finite() && value >= 0.0).then_some(value)
}

fn mean_and_max(values: impl Iterator<Item = f32>) -> (Option<f32>, Option<f32>) {
    let mut sum = 0.0f64;
    let mut count = 0u32;
    let mut max = None;
    for value in values.filter(|value| value.is_finite()) {
        sum += f64::from(value);
        count = count.saturating_add(1);
        max = Some(max.map_or(value, |seen: f32| seen.max(value)));
    }
    let mean = (count > 0).then(|| (sum / f64::from(count)) as f32);
    (mean, max)
}

fn summarize(
    last_elapsed: Option<f64>,
    moving_s: f64,
    records: &[RecordedSecond],
) -> ActivitySummary {
    let elapsed_s = last_elapsed.unwrap_or(0.0);
    let distance_m = records
        .iter()
        .rev()
        .find_map(|record| record.distance_m)
        .unwrap_or(0.0);
    let (average_power_w, max_power_w) =
        mean_and_max(records.iter().filter_map(|record| record.power_w));
    let (average_cadence_rpm, max_cadence_rpm) =
        mean_and_max(records.iter().filter_map(|record| record.cadence_rpm));
    let (average_heart_rate_bpm, max_heart_rate_bpm) =
        mean_and_max(records.iter().filter_map(|record| record.heart_rate_bpm));
    let max_speed_mps = records
        .iter()
        .filter_map(|record| record.speed_mps)
        .reduce(f32::max);
    let average_speed_mps = (moving_s > 0.0).then(|| (distance_m / moving_s) as f32);
    ActivitySummary {
        elapsed_s,
        moving_s,
        distance_m,
        ascent_m: ascent(records, &mut None),
        average_power_w,
        max_power_w,
        average_cadence_rpm,
        max_cadence_rpm,
        average_heart_rate_bpm,
        max_heart_rate_bpm,
        average_speed_mps,
        max_speed_mps,
        normalized_power_w: normalized_power(records, elapsed_s),
        total_calories_kcal: None,
    }
}

fn ascent(records: &[RecordedSecond], previous: &mut Option<f32>) -> f32 {
    let mut gained = 0.0f32;
    for record in records {
        match record.altitude_m {
            Some(altitude) => {
                if let Some(earlier) = *previous {
                    let rise = altitude - earlier;
                    if rise.is_finite() && rise > 0.0 {
                        gained += rise;
                    }
                }
                *previous = Some(altitude);
            }
            None => *previous = None,
        }
    }
    gained
}

fn normalized_power(records: &[RecordedSecond], elapsed_s: f64) -> Option<f32> {
    let window_s = NORMALIZED_POWER_WINDOW_S;
    if elapsed_s < f64::from(window_s) {
        return None;
    }
    let Ok(window) = usize::try_from(window_s) else {
        return None;
    };
    if window == 0 {
        return None;
    }
    let powers: Vec<(u64, f64)> = records
        .iter()
        .filter_map(|record| {
            record
                .power_w
                .map(|power| (record.elapsed_s, f64::from(power)))
        })
        .collect();
    if powers.len() < window {
        return None;
    }
    let mut fourth = 0.0f64;
    let mut count = 0u32;
    let span = u64::from(window_s - 1);
    for end in (window - 1)..powers.len() {
        let start = end + 1 - window;
        if powers[end].0.wrapping_sub(powers[start].0) != span {
            continue;
        }
        let sum: f64 = powers[start..=end].iter().map(|(_, power)| *power).sum();
        let average = sum / f64::from(window_s);
        let square = average * average;
        fourth += square * square;
        count = count.saturating_add(1);
    }
    if count == 0 {
        return None;
    }
    let value = (fourth / f64::from(count)).powf(0.25);
    value.is_finite().then_some(value as f32)
}

fn group_records(records: &[RecordedSecond]) -> Vec<Group> {
    let mut groups: Vec<Group> = Vec::new();
    for (index, record) in records.iter().enumerate() {
        if let Some(last) = groups.last_mut()
            && last.lap == record.lap
        {
            last.end = index + 1;
        } else {
            groups.push(Group {
                lap: record.lap,
                start: index,
                end: index + 1,
            });
        }
    }
    groups
}

fn build_laps(spans: &[LapSpan], records: &[RecordedSecond]) -> Vec<LapSummary> {
    let groups = group_records(records);
    let mut group_index = 0;
    let mut distance_cursor = 0.0f64;
    let mut previous_altitude = None;
    let mut laps = Vec::new();
    for span in spans {
        let slice = matched_slice(records, &groups, &mut group_index, span.lap);
        let (distance_m, next_cursor) = span_distance(slice, distance_cursor);
        if !slice.is_empty() {
            distance_cursor = next_cursor;
        }
        let ascent_m = ascent(slice, &mut previous_altitude);
        laps.push(lap_summary(span, slice, distance_m, ascent_m));
    }
    while group_index < groups.len() {
        let group = &groups[group_index];
        group_index += 1;
        let slice = &records[group.start..group.end];
        let start_s = slice.first().map_or(0.0, |record| record.elapsed_s as f64);
        let end_s = slice
            .last()
            .map_or(start_s, |record| record.elapsed_s as f64);
        let span = LapSpan {
            lap: group.lap,
            start_s,
            end_s,
            moving_s: 0.0,
        };
        let (distance_m, next_cursor) = span_distance(slice, distance_cursor);
        distance_cursor = next_cursor;
        let ascent_m = ascent(slice, &mut previous_altitude);
        laps.push(lap_summary(&span, slice, distance_m, ascent_m));
    }
    laps
}

fn matched_slice<'a>(
    records: &'a [RecordedSecond],
    groups: &[Group],
    group_index: &mut usize,
    lap: u32,
) -> &'a [RecordedSecond] {
    if *group_index < groups.len() && groups[*group_index].lap == lap {
        let group = &groups[*group_index];
        *group_index += 1;
        &records[group.start..group.end]
    } else {
        &[]
    }
}

fn span_distance(slice: &[RecordedSecond], cursor: f64) -> (f64, f64) {
    let Some(end) = slice.iter().rev().find_map(|record| record.distance_m) else {
        return (0.0, cursor);
    };
    ((end - cursor).max(0.0), end)
}

fn lap_summary(
    span: &LapSpan,
    slice: &[RecordedSecond],
    distance_m: f64,
    ascent_m: f32,
) -> LapSummary {
    let (average_power_w, max_power_w) =
        mean_and_max(slice.iter().filter_map(|record| record.power_w));
    let (average_cadence_rpm, max_cadence_rpm) =
        mean_and_max(slice.iter().filter_map(|record| record.cadence_rpm));
    let (average_heart_rate_bpm, max_heart_rate_bpm) =
        mean_and_max(slice.iter().filter_map(|record| record.heart_rate_bpm));
    let max_speed_mps = slice
        .iter()
        .filter_map(|record| record.speed_mps)
        .reduce(f32::max);
    let average_speed_mps = (span.moving_s > 0.0).then(|| (distance_m / span.moving_s) as f32);
    LapSummary {
        lap: span.lap,
        start_s: span.start_s,
        end_s: span.end_s,
        moving_s: span.moving_s,
        distance_m,
        ascent_m,
        average_power_w,
        max_power_w,
        average_cadence_rpm,
        max_cadence_rpm,
        average_heart_rate_bpm,
        max_heart_rate_bpm,
        average_speed_mps,
        max_speed_mps,
    }
}

#[cfg(test)]
#[path = "recorder_tests.rs"]
mod tests;
