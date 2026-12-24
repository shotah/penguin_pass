//! Lifetime totals, badges, and the kits they unlock.
//!
//! A ride shorter than [`MIN_RIDE_S`] is ignored. The day streak counts a
//! local calendar day only when the ride lasted at least [`STREAK_RIDE_S`].
//! The file is TOML. A missing field loads as zero, so an older file still
//! opens. Kits are not stored; they follow the badges.

use std::fs;
use std::path::Path;

use serde::de::{self, Deserializer, Visitor};
use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Ride length, in seconds, below which [`Profile::apply_ride`] changes nothing.
pub const MIN_RIDE_S: f64 = 60.0;

/// Ride length, in seconds, that counts as a day in the streak.
pub const STREAK_RIDE_S: f64 = 600.0;

/// Ride length, in seconds, that earns the hour badge.
pub const HOUR_RIDE_S: f64 = 3_600.0;

/// Course ids that count toward the every-course badge, in a stable order.
///
/// [`RideOutcome::course_id`] should be one of these: each shipped built-in
/// loop and each generated terrain name. Any other id is remembered and does
/// not count toward the badge.
pub const COURSES: &[&str] = &[
    "penguin_pass",
    "millbrook_crossing",
    "redrock_caldera",
    "lonely_road",
    "flat",
    "rolling",
    "mountain",
    "desert",
];

/// Kit unlocked by 8,849 m of climbing.
pub const KIT_KOM_DOTS: &str = "kit-kom-dots";

const VERSION: u32 = 1;

const HEADER: &str = "\
# Penguin Pass arcade profile
#
# Counts are lifetime totals. Distances and ascent are meters. Time is seconds.
# A ride under one minute is not recorded. The day streak counts a local
# calendar day when the ride lasted at least ten minutes.
# A missing field loads as zero, so an older file still opens.
# Kits are not stored; they follow the badges.
";

/// What [`Profile::progress`] is counting.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BadgeUnit {
    /// Finished rides of at least a minute.
    Rides,
    /// Laps of Penguin Pass.
    Laps,
    /// Meters. Distance badges use 1,000 m per kilometre. Climb badges use vertical meters.
    Meters,
    /// Fish collected.
    Fish,
    /// Best combo.
    Combo,
    /// Current streak, in days.
    Days,
    /// Courses from [`COURSES`] that have been ridden.
    Courses,
    /// Rides that set a segment record.
    Records,
    /// Seconds. The hour badge's target is 3,600.
    Seconds,
}

/// A stable badge id. The text does not change once shipped.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(transparent)]
pub struct BadgeId(String);

impl BadgeId {
    /// The id text.
    #[must_use]
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl From<&str> for BadgeId {
    fn from(id: &str) -> Self {
        Self(id.to_owned())
    }
}

impl AsRef<str> for BadgeId {
    fn as_ref(&self) -> &str {
        &self.0
    }
}

impl PartialEq<&str> for BadgeId {
    fn eq(&self, other: &&str) -> bool {
        self.0 == *other
    }
}

/// One badge definition.
///
/// Take them from [`Badge::catalog`]. The id, name, and description are stable.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Badge {
    /// Id that never changes.
    pub id: &'static str,
    /// Short name.
    pub name: &'static str,
    /// One line.
    pub description: &'static str,
    /// Kit unlocked when the badge is earned. `None` when the badge is only a badge.
    pub kit: Option<&'static str>,
    goal: Goal,
}

impl Badge {
    /// Every badge, in the order [`Profile::apply_ride`] awards them.
    #[must_use]
    pub fn catalog() -> &'static [Self] {
        CATALOG
    }

    /// The catalog entry for `id`.
    #[must_use]
    pub fn get(id: &str) -> Option<&'static Self> {
        CATALOG.iter().find(|badge| badge.id == id)
    }

    /// The progress target, in [`Self::unit`].
    #[must_use]
    pub fn target(self) -> f64 {
        self.goal.target()
    }

    /// The unit of [`Self::target`] and of [`Profile::progress`].
    #[must_use]
    pub fn unit(self) -> BadgeUnit {
        self.goal.unit()
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Goal {
    Rides(u32),
    PenguinLaps(u32),
    DistanceM(f64),
    AscentM(f64),
    Fish(u32),
    Combo(u32),
    Streak(u32),
    EveryCourse,
    Segment,
    Hour(f64),
}

impl Goal {
    fn target(self) -> f64 {
        match self {
            Self::Rides(n)
            | Self::PenguinLaps(n)
            | Self::Combo(n)
            | Self::Streak(n)
            | Self::Fish(n) => f64::from(n),
            Self::DistanceM(meters) | Self::AscentM(meters) | Self::Hour(meters) => meters,
            Self::EveryCourse => f64::from(u32::try_from(COURSES.len()).unwrap_or(0)),
            Self::Segment => 1.0,
        }
    }

    fn unit(self) -> BadgeUnit {
        match self {
            Self::Rides(_) => BadgeUnit::Rides,
            Self::PenguinLaps(_) => BadgeUnit::Laps,
            Self::DistanceM(_) | Self::AscentM(_) => BadgeUnit::Meters,
            Self::Fish(_) => BadgeUnit::Fish,
            Self::Combo(_) => BadgeUnit::Combo,
            Self::Streak(_) => BadgeUnit::Days,
            Self::EveryCourse => BadgeUnit::Courses,
            Self::Segment => BadgeUnit::Records,
            Self::Hour(_) => BadgeUnit::Seconds,
        }
    }
}

const CATALOG: &[Badge] = &[
    Badge {
        id: "first-ride",
        name: "First splash",
        description: "Finish a ride of at least a minute.",
        kit: None,
        goal: Goal::Rides(1),
    },
    Badge {
        id: "first-loop",
        name: "Round the mountain",
        description: "Finish a lap of Penguin Pass.",
        kit: None,
        goal: Goal::PenguinLaps(1),
    },
    Badge {
        id: "distance-10",
        name: "10 km",
        description: "Ride 10 km in total.",
        kit: None,
        goal: Goal::DistanceM(10_000.0),
    },
    Badge {
        id: "distance-50",
        name: "50 km",
        description: "Ride 50 km in total.",
        kit: None,
        goal: Goal::DistanceM(50_000.0),
    },
    Badge {
        id: "distance-100",
        name: "100 km",
        description: "Ride 100 km in total.",
        kit: None,
        goal: Goal::DistanceM(100_000.0),
    },
    Badge {
        id: "distance-500",
        name: "500 km",
        description: "Ride 500 km in total.",
        kit: None,
        goal: Goal::DistanceM(500_000.0),
    },
    Badge {
        id: "distance-1000",
        name: "1,000 km",
        description: "Ride 1,000 km in total.",
        kit: None,
        goal: Goal::DistanceM(1_000_000.0),
    },
    Badge {
        id: "climb-1000",
        name: "Glacier line",
        description: "Climb 1,000 m in total.",
        kit: None,
        goal: Goal::AscentM(1_000.0),
    },
    Badge {
        id: "climb-5000",
        name: "High country",
        description: "Climb 5,000 m in total.",
        kit: None,
        goal: Goal::AscentM(5_000.0),
    },
    Badge {
        id: "climb-8849",
        name: "Above Everest",
        description: "Climb 8,849 m in total.",
        kit: Some(KIT_KOM_DOTS),
        goal: Goal::AscentM(8_849.0),
    },
    Badge {
        id: "fish-100",
        name: "A handful",
        description: "Collect 100 fish.",
        kit: None,
        goal: Goal::Fish(100),
    },
    Badge {
        id: "fish-1000",
        name: "A shoal",
        description: "Collect 1,000 fish.",
        kit: None,
        goal: Goal::Fish(1_000),
    },
    Badge {
        id: "fish-10000",
        name: "The school",
        description: "Collect 10,000 fish.",
        kit: None,
        goal: Goal::Fish(10_000),
    },
    Badge {
        id: "combo-25",
        name: "Clean line",
        description: "Collect 25 fish without a miss.",
        kit: None,
        goal: Goal::Combo(25),
    },
    Badge {
        id: "streak-3",
        name: "Three days",
        description: "Ride ten minutes on three days in a row.",
        kit: None,
        goal: Goal::Streak(3),
    },
    Badge {
        id: "streak-7",
        name: "One week",
        description: "Ride ten minutes on seven days in a row.",
        kit: None,
        goal: Goal::Streak(7),
    },
    Badge {
        id: "streak-30",
        name: "A month",
        description: "Ride ten minutes on thirty days in a row.",
        kit: None,
        goal: Goal::Streak(30),
    },
    Badge {
        id: "every-course",
        name: "Every road",
        description: "Ride Penguin Pass, Millbrook Crossing, Redrock Caldera, Lonely Road, flat, rolling, mountain, and desert.",
        kit: None,
        goal: Goal::EveryCourse,
    },
    Badge {
        id: "segment-record",
        name: "Segment record",
        description: "Set a segment record.",
        kit: None,
        goal: Goal::Segment,
    },
    Badge {
        id: "hour-ride",
        name: "One hour",
        description: "Finish a ride of at least an hour.",
        kit: None,
        goal: Goal::Hour(HOUR_RIDE_S),
    },
];

/// A calendar day in the rider's local timezone.
///
/// Month is 1 to 12. [`LocalDate::new`] rejects days that are not on the
/// calendar. A date built field by field that is not a real day does not
/// move the streak.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct LocalDate {
    /// Year, such as 2026.
    pub year: i32,
    /// Month from 1 to 12.
    pub month: u8,
    /// Day of the month, from 1.
    pub day: u8,
}

impl LocalDate {
    /// A real calendar day, or `None` when the day does not exist.
    #[must_use]
    pub fn new(year: i32, month: u8, day: u8) -> Option<Self> {
        let date = Self { year, month, day };
        date.epoch_day().map(|_| date)
    }

    fn epoch_day(self) -> Option<i64> {
        if !is_valid_date(self.year, self.month, self.day) {
            return None;
        }
        Some(days_from_civil(
            self.year,
            u32::from(self.month),
            u32::from(self.day),
        ))
    }
}

/// What one finished ride did.
///
/// The session fills this from the ride and from [`crate::FishRun`].
#[derive(Clone, Debug, PartialEq, Default)]
pub struct RideOutcome {
    /// Elapsed time, in seconds.
    pub duration_s: f64,
    /// Distance ridden, in meters.
    pub distance_m: f64,
    /// Ascent gained, in meters.
    pub ascent_m: f64,
    /// Fish collected.
    pub fish: u64,
    /// Golden fish collected.
    pub golden_fish: u64,
    /// Best combo on the ride.
    pub best_combo: u32,
    /// One of [`COURSES`], or any other course id the session wants remembered.
    pub course_id: String,
    /// Laps of the built-in Penguin Pass loop finished on this ride.
    pub penguin_pass_laps: u32,
    /// The rider set at least one segment record.
    pub segment_record: bool,
}

/// A badge and the local day it was earned.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EarnedBadge {
    /// Badge id. Unknown ids are kept so a newer file still round-trips.
    pub id: BadgeId,
    /// The local day of the ride that earned it.
    pub earned: LocalDate,
}

/// Lifetime arcade record.
///
/// Construct with [`Profile::default`] or [`Profile::load`]. Fields update
/// through [`Profile::apply_ride`].
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Profile {
    #[serde(default = "current_version", deserialize_with = "de_u32")]
    version: u32,
    #[serde(default, deserialize_with = "de_u32")]
    rides: u32,
    #[serde(default, deserialize_with = "de_f64")]
    time_s: f64,
    #[serde(default, deserialize_with = "de_f64")]
    distance_m: f64,
    #[serde(default, deserialize_with = "de_f64")]
    ascent_m: f64,
    #[serde(default, deserialize_with = "de_u64")]
    fish: u64,
    #[serde(default, deserialize_with = "de_u64")]
    golden_fish: u64,
    #[serde(default, deserialize_with = "de_u32")]
    best_combo: u32,
    #[serde(default, deserialize_with = "de_f64")]
    longest_ride_s: f64,
    #[serde(default, deserialize_with = "de_u32")]
    streak_days: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    streak_last: Option<LocalDate>,
    #[serde(default, deserialize_with = "de_u32")]
    penguin_pass_laps: u32,
    #[serde(default, deserialize_with = "de_u32")]
    segment_records: u32,
    #[serde(default)]
    courses: Vec<String>,
    #[serde(default)]
    badges: Vec<EarnedBadge>,
}

impl Default for Profile {
    fn default() -> Self {
        Self {
            version: current_version(),
            rides: 0,
            time_s: 0.0,
            distance_m: 0.0,
            ascent_m: 0.0,
            fish: 0,
            golden_fish: 0,
            best_combo: 0,
            longest_ride_s: 0.0,
            streak_days: 0,
            streak_last: None,
            penguin_pass_laps: 0,
            segment_records: 0,
            courses: Vec::new(),
            badges: Vec::new(),
        }
    }
}

fn current_version() -> u32 {
    VERSION
}

impl Profile {
    /// Finished rides of at least a minute.
    #[must_use]
    pub fn rides(&self) -> u32 {
        self.rides
    }

    /// Total time of counted rides, in seconds.
    #[must_use]
    pub fn time_s(&self) -> f64 {
        self.time_s
    }

    /// Total distance of counted rides, in meters.
    #[must_use]
    pub fn distance_m(&self) -> f64 {
        self.distance_m
    }

    /// Total ascent of counted rides, in meters.
    #[must_use]
    pub fn ascent_m(&self) -> f64 {
        self.ascent_m
    }

    /// Fish collected on counted rides.
    #[must_use]
    pub fn fish(&self) -> u64 {
        self.fish
    }

    /// Golden fish collected on counted rides.
    #[must_use]
    pub fn golden_fish(&self) -> u64 {
        self.golden_fish
    }

    /// Best combo on any counted ride.
    #[must_use]
    pub fn best_combo(&self) -> u32 {
        self.best_combo
    }

    /// Longest counted ride, in seconds.
    #[must_use]
    pub fn longest_ride_s(&self) -> f64 {
        self.longest_ride_s
    }

    /// Current run of local days with a ride of at least ten minutes.
    #[must_use]
    pub fn streak_days(&self) -> u32 {
        self.streak_days
    }

    /// The local day of the last ride that counted toward the streak.
    #[must_use]
    pub fn streak_last(&self) -> Option<LocalDate> {
        self.streak_last
    }

    /// Penguin Pass laps finished on counted rides.
    #[must_use]
    pub fn penguin_pass_laps(&self) -> u32 {
        self.penguin_pass_laps
    }

    /// Counted rides that set a segment record.
    #[must_use]
    pub fn segment_records(&self) -> u32 {
        self.segment_records
    }

    /// Course ids ridden on counted rides, sorted.
    #[must_use]
    pub fn courses(&self) -> &[String] {
        &self.courses
    }

    /// Badges earned, in the order they were earned.
    ///
    /// A ride that earns several at once appends them in catalog order.
    #[must_use]
    pub fn badges(&self) -> &[EarnedBadge] {
        &self.badges
    }

    /// Whether `id` has been earned, including an id this version does not know.
    #[must_use]
    pub fn has_badge(&self, id: &str) -> bool {
        self.badges.iter().any(|badge| badge.id.as_str() == id)
    }

    /// Kits unlocked by earned badges, in catalog order.
    #[must_use]
    pub fn kits(&self) -> Vec<&'static str> {
        CATALOG
            .iter()
            .filter_map(|badge| {
                if self.has_badge(badge.id) {
                    badge.kit
                } else {
                    None
                }
            })
            .collect()
    }

    /// `(current, target)` for a progress screen.
    ///
    /// `current` is the lifetime total in [`Badge::unit`] and is not capped
    /// at `target`. A badge this profile does not know returns `(0, 1)`.
    #[must_use]
    pub fn progress(&self, badge: &Badge) -> (f64, f64) {
        (self.current(badge.goal), badge.target())
    }

    /// Add a ride and return the badges it just earned, in catalog order.
    ///
    /// A ride under [`MIN_RIDE_S`], or a non-finite duration, returns an empty
    /// list and leaves the profile unchanged. Negative distances and counts
    /// count as zero. The streak moves only when the ride lasted at least
    /// [`STREAK_RIDE_S`] and `date` is a real day after the previous streak
    /// day: the next day continues it, a later day starts it at one, and an
    /// earlier day leaves it alone. A shorter counted ride does not consume
    /// the day.
    #[must_use]
    pub fn apply_ride(&mut self, outcome: &RideOutcome, date: LocalDate) -> Vec<BadgeId> {
        let Some(duration) = counted_duration(outcome.duration_s) else {
            return Vec::new();
        };
        self.record(outcome, duration);
        self.note_streak(duration, date);
        self.award(date)
    }

    /// Read a profile from `path`.
    ///
    /// A missing file is a fresh profile and is not created. An empty file or
    /// a file of only comments is a fresh profile and is left in place. A
    /// file that is not TOML is moved to `<name>.bad` and replaced with a
    /// fresh profile. Unknown keys are ignored. Missing keys use zero. This
    /// does not panic.
    #[must_use]
    pub fn load(path: impl AsRef<Path>) -> Self {
        let path = path.as_ref();
        let text = match fs::read_to_string(path) {
            Ok(text) => text,
            Err(_) => return Self::default(),
        };
        match parse_profile(&text) {
            Ok(profile) => profile,
            Err(()) => {
                if pp_core::quarantine_broken_file(path) {
                    let fresh = Self::default();
                    let _ = fresh.save(path);
                    fresh
                } else {
                    Self::default()
                }
            }
        }
    }

    /// Write this profile to `path`.
    ///
    /// The bytes go to a temporary file beside `path` and are then renamed
    /// over it. The parent directory is created when it is missing. The
    /// temporary file is removed if the rename fails.
    ///
    /// # Errors
    ///
    /// Returns [`ProfileError`] when the directory cannot be created, the
    /// bytes cannot be written, or the rename fails.
    pub fn save(&self, path: impl AsRef<Path>) -> Result<(), ProfileError> {
        let path = path.as_ref();
        let mut profile = self.clone();
        profile.normalize();
        let body = encode(&profile)?;
        pp_core::atomic_write(path, body.as_bytes()).map_err(|err| match err {
            pp_core::AtomicWriteError::CreateDir(source) => ProfileError::CreateDir(source),
            pp_core::AtomicWriteError::Write(source) => ProfileError::Write(source),
            pp_core::AtomicWriteError::Rename(source) => ProfileError::Rename(source),
        })
    }

    fn record(&mut self, outcome: &RideOutcome, duration: f64) {
        self.rides = self.rides.saturating_add(1);
        self.time_s += duration;
        self.distance_m += nonneg(outcome.distance_m);
        self.ascent_m += nonneg(outcome.ascent_m);
        self.fish = self.fish.saturating_add(outcome.fish);
        self.golden_fish = self.golden_fish.saturating_add(outcome.golden_fish);
        self.best_combo = self.best_combo.max(outcome.best_combo);
        self.longest_ride_s = self.longest_ride_s.max(duration);
        self.penguin_pass_laps = self
            .penguin_pass_laps
            .saturating_add(outcome.penguin_pass_laps);
        if outcome.segment_record {
            self.segment_records = self.segment_records.saturating_add(1);
        }
        self.remember_course(&outcome.course_id);
    }

    fn remember_course(&mut self, id: &str) {
        let id = id.trim();
        if id.is_empty() || self.courses.iter().any(|got| got == id) {
            return;
        }
        self.courses.push(id.to_owned());
        self.courses.sort();
    }

    fn note_streak(&mut self, duration_s: f64, date: LocalDate) {
        if duration_s < STREAK_RIDE_S {
            return;
        }
        let Some(today) = date.epoch_day() else {
            return;
        };
        match self.streak_last.and_then(LocalDate::epoch_day) {
            Some(last) if today == last => {}
            Some(last) if today == last + 1 => {
                self.streak_days = self.streak_days.saturating_add(1);
                self.streak_last = Some(date);
            }
            Some(last) if today > last => {
                self.streak_days = 1;
                self.streak_last = Some(date);
            }
            Some(_) => {}
            None => {
                self.streak_days = 1;
                self.streak_last = Some(date);
            }
        }
    }

    fn award(&mut self, date: LocalDate) -> Vec<BadgeId> {
        let mut earned = Vec::new();
        for badge in CATALOG {
            if self.has_badge(badge.id) || !self.meets(badge.goal) {
                continue;
            }
            self.badges.push(EarnedBadge {
                id: BadgeId::from(badge.id),
                earned: date,
            });
            earned.push(BadgeId::from(badge.id));
        }
        earned
    }

    fn meets(&self, goal: Goal) -> bool {
        match goal {
            Goal::Rides(n) => self.rides >= n,
            Goal::PenguinLaps(n) => self.penguin_pass_laps >= n,
            Goal::DistanceM(meters) => self.distance_m >= meters,
            Goal::AscentM(meters) => self.ascent_m >= meters,
            Goal::Fish(n) => self.fish >= u64::from(n),
            Goal::Combo(n) => self.best_combo >= n,
            Goal::Streak(n) => self.streak_days >= n,
            Goal::EveryCourse => COURSES
                .iter()
                .all(|id| self.courses.iter().any(|got| got == id)),
            Goal::Segment => self.segment_records > 0,
            Goal::Hour(seconds) => self.longest_ride_s >= seconds,
        }
    }

    fn current(&self, goal: Goal) -> f64 {
        match goal {
            Goal::Rides(_) => f64::from(self.rides),
            Goal::PenguinLaps(_) => f64::from(self.penguin_pass_laps),
            Goal::DistanceM(_) => self.distance_m,
            Goal::AscentM(_) => self.ascent_m,
            Goal::Fish(_) => self.fish as f64,
            Goal::Combo(_) => f64::from(self.best_combo),
            Goal::Streak(_) => f64::from(self.streak_days),
            Goal::EveryCourse => {
                let n = COURSES
                    .iter()
                    .filter(|id| self.courses.iter().any(|got| got == *id))
                    .count();
                u32::try_from(n).map_or(0.0, f64::from)
            }
            Goal::Segment => f64::from(self.segment_records),
            Goal::Hour(_) => self.longest_ride_s,
        }
    }

    fn normalize(&mut self) {
        self.version = current_version();
        self.time_s = nonneg(self.time_s);
        self.distance_m = nonneg(self.distance_m);
        self.ascent_m = nonneg(self.ascent_m);
        self.longest_ride_s = nonneg(self.longest_ride_s);
        let mut courses: Vec<String> = self
            .courses
            .iter()
            .map(|id| id.trim().to_owned())
            .filter(|id| !id.is_empty())
            .collect();
        courses.sort();
        courses.dedup();
        self.courses = courses;
        let mut seen = Vec::new();
        self.badges.retain(|badge| {
            let id = badge.id.as_str();
            if id.is_empty() || seen.iter().any(|got: &String| got == id) {
                return false;
            }
            seen.push(id.to_owned());
            true
        });
    }
}

/// Why [`Profile::save`] could not replace the file.
#[derive(Debug, Error)]
pub enum ProfileError {
    /// The parent directory could not be created.
    #[error("could not create the profile directory: {0}")]
    CreateDir(#[source] std::io::Error),
    /// The temporary file could not be written.
    #[error("could not write the profile: {0}")]
    Write(#[source] std::io::Error),
    /// The temporary file could not be renamed over the destination.
    #[error("could not replace the profile: {0}")]
    Rename(#[source] std::io::Error),
    /// The profile could not be encoded as TOML.
    #[error("could not encode the profile: {0}")]
    Encode(#[source] toml::ser::Error),
}

fn counted_duration(duration_s: f64) -> Option<f64> {
    if duration_s.is_finite() && duration_s >= MIN_RIDE_S {
        Some(duration_s)
    } else {
        None
    }
}

fn nonneg(value: f64) -> f64 {
    if value.is_finite() && value > 0.0 {
        value
    } else {
        0.0
    }
}

fn encode(profile: &Profile) -> Result<String, ProfileError> {
    let body = toml::to_string_pretty(profile).map_err(ProfileError::Encode)?;
    Ok(format!("{HEADER}\n{body}"))
}

fn parse_profile(text: &str) -> Result<Profile, ()> {
    if text.trim().is_empty() {
        return Ok(Profile::default());
    }
    let mut profile: Profile = toml::from_str(text).map_err(|_| ())?;
    profile.normalize();
    Ok(profile)
}

fn is_valid_date(year: i32, month: u8, day: u8) -> bool {
    let Some(last) = days_in_month(year, month) else {
        return false;
    };
    day >= 1 && day <= last
}

fn days_in_month(year: i32, month: u8) -> Option<u8> {
    let days = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if is_leap(year) => 29,
        2 => 28,
        _ => return None,
    };
    Some(days)
}

fn is_leap(year: i32) -> bool {
    let year = i64::from(year);
    year.rem_euclid(4) == 0 && (year.rem_euclid(100) != 0 || year.rem_euclid(400) == 0)
}

/// Howard Hinnant's `days_from_civil`. Day 0 is 1970-01-01.
fn days_from_civil(year: i32, month: u32, day: u32) -> i64 {
    let mut year = i64::from(year);
    if month <= 2 {
        year -= 1;
    }
    let era = year.div_euclid(400);
    let yoe = u64::try_from(year - era * 400).unwrap_or(0);
    let month_prime = if month > 2 { month - 3 } else { month + 9 };
    let day_of_year = (153 * u64::from(month_prime) + 2) / 5 + u64::from(day) - 1;
    let day_of_era = yoe * 365 + yoe / 4 - yoe / 100 + day_of_year;
    era * 146097 + i64::try_from(day_of_era).unwrap_or(0) - 719468
}

struct LooseF64;

impl Visitor<'_> for LooseF64 {
    type Value = f64;

    fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("a number")
    }

    fn visit_i64<E: de::Error>(self, value: i64) -> Result<f64, E> {
        Ok(value as f64)
    }

    fn visit_u64<E: de::Error>(self, value: u64) -> Result<f64, E> {
        Ok(value as f64)
    }

    fn visit_f64<E: de::Error>(self, value: f64) -> Result<f64, E> {
        Ok(value)
    }
}

fn de_f64<'de, D: Deserializer<'de>>(deserializer: D) -> Result<f64, D::Error> {
    deserializer.deserialize_any(LooseF64)
}

fn de_u32<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u32, D::Error> {
    Ok(to_u32(deserializer.deserialize_any(LooseF64)?))
}

fn de_u64<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u64, D::Error> {
    Ok(to_u64(deserializer.deserialize_any(LooseF64)?))
}

fn to_u32(value: f64) -> u32 {
    if !value.is_finite() || value <= 0.0 {
        return 0;
    }
    if value >= f64::from(u32::MAX) {
        return u32::MAX;
    }
    let rounded = value.round();
    if rounded >= f64::from(u32::MAX) {
        u32::MAX
    } else {
        // `rounded` is in `0.0 .. u32::MAX` and those integers are exact in f64.
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        {
            rounded as u32
        }
    }
}

fn to_u64(value: f64) -> u64 {
    if !value.is_finite() || value <= 0.0 {
        return 0;
    }
    if value >= 1.0e15 {
        return 1_000_000_000_000_000;
    }
    let rounded = value.round();
    if rounded >= 1.0e15 {
        1_000_000_000_000_000
    } else {
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        {
            rounded as u64
        }
    }
}

#[cfg(test)]
#[path = "profile_tests.rs"]
mod tests;
