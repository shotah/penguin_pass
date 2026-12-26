//! Shared types for Penguin Pass.
//!
//! Units are plain SI-ish numbers. The field name carries the unit. There is
//! no units library: other crates should use these fields as documented.

use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};

mod rng;

pub use rng::Rng;

/// Which step of [`atomic_write`] failed.
#[derive(Debug)]
pub enum AtomicWriteError {
    /// Creating the parent directory failed.
    CreateDir(io::Error),
    /// Writing the temporary file failed.
    Write(io::Error),
    /// Renaming the temporary file over the destination failed.
    Rename(io::Error),
}

impl fmt::Display for AtomicWriteError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::CreateDir(err) => write!(formatter, "could not create parent directory: {err}"),
            Self::Write(err) => write!(formatter, "could not write temporary file: {err}"),
            Self::Rename(err) => write!(formatter, "could not replace destination file: {err}"),
        }
    }
}

impl std::error::Error for AtomicWriteError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::CreateDir(err) | Self::Write(err) | Self::Rename(err) => Some(err),
        }
    }
}

/// Replace `path` with `bytes` using a same-directory temporary file.
///
/// Creates the parent directory when it is missing and non-empty. The bytes
/// are written to a unique sibling `.tmp` file first, then renamed over
/// `path`. The temporary file is removed when the write or rename fails.
///
/// # Errors
///
/// Returns [`AtomicWriteError`] when the parent directory cannot be created,
/// the temporary file cannot be written, or the rename fails.
pub fn atomic_write(path: &Path, bytes: &[u8]) -> Result<(), AtomicWriteError> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent).map_err(AtomicWriteError::CreateDir)?;
    }
    let tmp = sibling_temp_path(path);
    if let Err(err) = fs::write(&tmp, bytes) {
        let _ = fs::remove_file(&tmp);
        return Err(AtomicWriteError::Write(err));
    }
    if let Err(err) = fs::rename(&tmp, path) {
        let _ = fs::remove_file(&tmp);
        return Err(AtomicWriteError::Rename(err));
    }
    Ok(())
}

/// Move a broken file at `path` to a sibling `<name>.bad`.
///
/// An existing `.bad` file is removed first. Only a regular file is moved;
/// missing paths, directories, and paths without a file name return `false`.
#[must_use]
pub fn quarantine_broken_file(path: &Path) -> bool {
    if !path.is_file() {
        return false;
    }
    let Some(bad) = bad_sibling_path(path) else {
        return false;
    };
    let _ = fs::remove_file(&bad);
    fs::rename(path, bad).is_ok()
}

fn bad_sibling_path(path: &Path) -> Option<PathBuf> {
    let name = path.file_name()?;
    let mut bad_name = name.to_os_string();
    bad_name.push(".bad");
    let bad = path.with_file_name(bad_name);
    if bad == path {
        return None;
    }
    Some(bad)
}

fn sibling_temp_path(path: &Path) -> PathBuf {
    let file_name = path.file_name().unwrap_or(std::ffi::OsStr::new("file"));
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    let unique = format!(
        ".{}.{}.{}.tmp",
        file_name.to_string_lossy(),
        std::process::id(),
        nanos
    );
    match path.parent() {
        Some(parent) if !parent.as_os_str().is_empty() => parent.join(unique),
        _ => PathBuf::from(unique),
    }
}

/// One reading from a trainer.
///
/// Missing sensors stay `None`. The game does not invent a value for them.
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct TrainerSample {
    /// Instantaneous power, in watts.
    pub power_w: Option<u16>,
    /// Cadence, in revolutions per minute.
    pub cadence_rpm: Option<f32>,
    /// Trainer-reported wheel speed, in kilometers per hour.
    ///
    /// Informational only. Game physics owns the speed used for the ride.
    pub speed_kph: Option<f32>,
    /// Trainer-reported wheel distance, in meters.
    ///
    /// Informational only. Game physics owns the distance used for the ride.
    /// Missing stays `None`.
    pub distance_m: Option<f64>,
    /// Heart rate, in beats per minute.
    pub heart_rate_bpm: Option<u8>,
}

/// Mass and drag of the rider, plus functional threshold power.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct RiderProfile {
    /// Rider mass, in kilograms.
    pub rider_mass_kg: f32,
    /// Bicycle mass, in kilograms. Does not include the rider.
    pub bike_mass_kg: f32,
    /// Aerodynamic drag area (Cd × A), in square meters.
    pub cda_m2: f32,
    /// Coefficient of rolling resistance, dimensionless.
    pub crr: f32,
    /// Functional threshold power, in watts.
    pub ftp_w: u16,
}

impl Default for RiderProfile {
    /// A typical road rider: 75 kg, 9 kg bike, CdA 0.32 m², Crr 0.004, FTP 200 W.
    fn default() -> Self {
        Self {
            rider_mass_kg: 75.0,
            bike_mass_kg: 9.0,
            cda_m2: 0.32,
            crr: 0.004,
            ftp_w: 200,
        }
    }
}

impl RiderProfile {
    /// Rider mass plus bicycle mass, in kilograms.
    pub fn total_mass_kg(&self) -> f32 {
        self.rider_mass_kg + self.bike_mass_kg
    }
}

/// Per-frame ride snapshot sent to the HUD and the companion dashboard.
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct Telemetry {
    /// Current power, in watts.
    pub power_w: f32,
    /// Cadence, in revolutions per minute. `None` when no sensor is reporting.
    pub cadence_rpm: Option<f32>,
    /// Heart rate, in beats per minute. `None` when no sensor is reporting.
    pub heart_rate_bpm: Option<u8>,
    /// Game physics speed, in meters per second.
    pub speed_mps: f32,
    /// Total distance ridden this session, in meters.
    pub distance_m: f64,
    /// Distance ridden on the current lap, in meters.
    pub lap_distance_m: f64,
    /// Current lap number. `0` before the ride starts; the first lap is `1`.
    pub lap: u32,
    /// Road grade, in percent, not a fraction. `5.0` is a 5% grade. Positive is uphill.
    pub grade_pct: f32,
    /// Elevation above the course datum, in meters.
    pub elevation_m: f32,
    /// Elapsed ride time, in seconds.
    pub elapsed_s: f64,
}

impl Telemetry {
    /// Game physics speed, in kilometers per hour.
    pub fn speed_kph(&self) -> f32 {
        self.speed_mps * 3.6
    }
}

/// What the wheels are rolling on.
///
/// A trainer that can shake maps this to road feel. [`Self::Smooth`] is
/// pavement and turns the effect off. A course span (a bridge deck, a gravel
/// trail) names a surface directly. The lane is the other source.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RoadSurface {
    /// Smooth pavement. Road feel is off.
    Smooth,
    /// Concrete plates.
    ConcretePlates,
    /// Cattle grid.
    CattleGrid,
    /// Hard cobblestones.
    CobblestonesHard,
    /// Soft cobblestones.
    CobblestonesSoft,
    /// Brick road.
    BrickRoad,
    /// Compact dirt.
    OffRoad,
    /// Loose gravel.
    Gravel,
    /// Ice.
    Ice,
    /// Plank deck. A bridge uses this.
    WoodenBoards,
}

impl Serialize for RoadSurface {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(self.label())
    }
}

impl<'de> Deserialize<'de> for RoadSurface {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let label = String::deserialize(deserializer)?;
        Self::from_label(&label)
            .ok_or_else(|| serde::de::Error::custom(format!("unknown road surface {label:?}")))
    }
}

impl RoadSurface {
    #[must_use]
    fn from_label(label: &str) -> Option<Self> {
        match label {
            "smooth" => Some(Self::Smooth),
            "concrete-plates" => Some(Self::ConcretePlates),
            "cattle-grid" => Some(Self::CattleGrid),
            "cobblestones-hard" => Some(Self::CobblestonesHard),
            "cobblestones-soft" => Some(Self::CobblestonesSoft),
            "brick-road" => Some(Self::BrickRoad),
            "off-road" => Some(Self::OffRoad),
            "gravel" => Some(Self::Gravel),
            "ice" => Some(Self::Ice),
            "wooden-boards" => Some(Self::WoodenBoards),
            _ => None,
        }
    }

    /// Stable name for logs and course data.
    #[must_use]
    pub const fn label(self) -> &'static str {
        match self {
            Self::Smooth => "smooth",
            Self::ConcretePlates => "concrete-plates",
            Self::CattleGrid => "cattle-grid",
            Self::CobblestonesHard => "cobblestones-hard",
            Self::CobblestonesSoft => "cobblestones-soft",
            Self::BrickRoad => "brick-road",
            Self::OffRoad => "off-road",
            Self::Gravel => "gravel",
            Self::Ice => "ice",
            Self::WoodenBoards => "wooden-boards",
        }
    }
}

/// Lane slot where the gravel right shoulder takes over.
///
/// Slots `0.0` through `7.0` are the paved road (`pp-view` slots 0..=7).
/// Slot `8.0` is the gravel shoulder, past the right edge of the asphalt.
/// Feel starts halfway through the move onto that shoulder.
pub const GRAVEL_SHOULDER_SLOT: f32 = 7.5;

/// Surface under the wheels.
///
/// `span` is a course feature at this distance. It wins over the lane, so a
/// wooden bridge stays wooden in the shoulder slot and a gravel trail is
/// gravel in every lane. [`Some`]`(`[`RoadSurface::Smooth`]`)` is pavement,
/// not “no span.” `None` is today's roads: slot [`GRAVEL_SHOULDER_SLOT`] and
/// above is gravel, and the rest is smooth. A non-finite slot with no span
/// is smooth.
#[must_use]
pub fn surface_under(lane_slot: f32, span: Option<RoadSurface>) -> RoadSurface {
    if let Some(surface) = span {
        return surface;
    }
    if !lane_slot.is_finite() {
        return RoadSurface::Smooth;
    }
    if lane_slot >= GRAVEL_SHOULDER_SLOT {
        RoadSurface::Gravel
    } else {
        RoadSurface::Smooth
    }
}

/// What the game asks a trainer to do.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub enum TrainerCommand {
    /// Simulate this grade, in percent, not a fraction. Positive is uphill.
    SetGrade {
        /// Grade to hold, in percent.
        grade_pct: f32,
    },
    /// Hold this power target, in watts (ERG mode).
    SetTargetPower {
        /// Power target, in watts.
        watts: u16,
    },
    /// Set the Zwift virtual gear over trainer service `0xFC82`.
    ///
    /// Valid gears are `1`..=`24` (`1` is easiest, `24` is hardest). Values
    /// outside that range are clamped by the trainer layer before they hit the
    /// radio.
    SetVirtualGear {
        /// Requested gear, before clamping.
        gear: u8,
    },
    /// Shake the trainer to match the surface under the wheels.
    ///
    /// [`RoadSurface::Smooth`] turns the effect off. Trainers that cannot shake
    /// ignore it. It does not change grade or target power.
    SetRoadFeel {
        /// Surface to simulate under the wheels.
        surface: RoadSurface,
    },
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_rider_is_a_typical_road_rider() {
        let rider = RiderProfile::default();
        assert_eq!(rider.rider_mass_kg, 75.0);
        assert_eq!(rider.bike_mass_kg, 9.0);
        assert_eq!(rider.cda_m2, 0.32);
        assert_eq!(rider.crr, 0.004);
        assert_eq!(rider.ftp_w, 200);
        assert_eq!(rider.total_mass_kg(), 84.0);
    }

    #[test]
    fn total_mass_adds_rider_and_bike() {
        let rider = RiderProfile {
            rider_mass_kg: 1.5,
            bike_mass_kg: 2.5,
            ..RiderProfile::default()
        };
        assert_eq!(rider.total_mass_kg(), 4.0);
    }

    #[test]
    fn speed_kph_converts_from_meters_per_second() {
        let telemetry = Telemetry {
            speed_mps: 10.0,
            ..Telemetry::default()
        };
        assert_eq!(telemetry.speed_kph(), 36.0);
    }

    #[test]
    fn surface_under_defaults_to_pavement_then_gravel_shoulder() {
        assert_eq!(surface_under(0.0, None), RoadSurface::Smooth);
        assert_eq!(surface_under(6.0, None), RoadSurface::Smooth);
        assert_eq!(surface_under(7.49, None), RoadSurface::Smooth);
        assert_eq!(
            surface_under(GRAVEL_SHOULDER_SLOT, None),
            RoadSurface::Gravel
        );
        assert_eq!(surface_under(8.0, None), RoadSurface::Gravel);
        assert_eq!(surface_under(f32::NAN, None), RoadSurface::Smooth);
        assert_eq!(surface_under(f32::INFINITY, None), RoadSurface::Smooth);
        assert_eq!(
            surface_under(8.0, Some(RoadSurface::WoodenBoards)),
            RoadSurface::WoodenBoards
        );
        assert_eq!(
            surface_under(2.0, Some(RoadSurface::Gravel)),
            RoadSurface::Gravel
        );
        assert_eq!(
            surface_under(8.0, Some(RoadSurface::Smooth)),
            RoadSurface::Smooth
        );
    }

    #[test]
    fn road_surface_labels_are_kebab_case() {
        assert_eq!(RoadSurface::Smooth.label(), "smooth");
        assert_eq!(RoadSurface::ConcretePlates.label(), "concrete-plates");
        assert_eq!(RoadSurface::CattleGrid.label(), "cattle-grid");
        assert_eq!(RoadSurface::CobblestonesHard.label(), "cobblestones-hard");
        assert_eq!(RoadSurface::CobblestonesSoft.label(), "cobblestones-soft");
        assert_eq!(RoadSurface::BrickRoad.label(), "brick-road");
        assert_eq!(RoadSurface::OffRoad.label(), "off-road");
        assert_eq!(RoadSurface::Gravel.label(), "gravel");
        assert_eq!(RoadSurface::Ice.label(), "ice");
        assert_eq!(RoadSurface::WoodenBoards.label(), "wooden-boards");
    }

    #[test]
    fn atomic_write_creates_nested_parent_directory() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        let base = std::env::temp_dir().join(format!(
            "pp-core-atomic-write-nested-{}-{stamp}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        let path = base.join("nested/deep/settings.toml");
        atomic_write(&path, b"ok\n").expect("write");
        assert_eq!(fs::read(&path).unwrap(), b"ok\n");
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn atomic_write_overwrites_without_leaving_temp_files() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        let base = std::env::temp_dir().join(format!(
            "pp-core-atomic-write-overwrite-{}-{stamp}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).unwrap();
        let path = base.join("settings.toml");
        atomic_write(&path, b"first\n").expect("first write");
        atomic_write(&path, b"second\n").expect("second write");
        assert_eq!(fs::read(&path).unwrap(), b"second\n");
        for entry in fs::read_dir(&base).unwrap() {
            let name = entry.unwrap().file_name();
            assert!(
                !name.to_string_lossy().ends_with(".tmp"),
                "leftover temp file: {}",
                name.to_string_lossy()
            );
        }
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn quarantine_broken_file_moves_file_and_replaces_existing_bad() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        let base =
            std::env::temp_dir().join(format!("pp-core-quarantine-{}-{stamp}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).unwrap();
        let path = base.join("records.toml");
        fs::write(&path, b"not valid\n").unwrap();
        let bad = base.join("records.toml.bad");
        fs::write(&bad, b"old bad\n").unwrap();
        assert!(quarantine_broken_file(&path));
        assert!(!path.exists());
        assert_eq!(fs::read(&bad).unwrap(), b"not valid\n");
        assert!(!quarantine_broken_file(&base));
        assert!(!quarantine_broken_file(&base.join("missing.toml")));
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn atomic_write_removes_temp_when_rename_fails() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        let base = std::env::temp_dir().join(format!(
            "pp-core-atomic-write-rename-fail-{}-{stamp}",
            std::process::id()
        ));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).unwrap();
        let blocker = base.join("blocker");
        fs::create_dir(&blocker).unwrap();
        let err = atomic_write(&blocker, b"data").expect_err("rename onto directory");
        assert!(matches!(err, AtomicWriteError::Rename(_)));
        for entry in fs::read_dir(&base).unwrap() {
            let path = entry.unwrap().path();
            if path == blocker {
                assert!(path.is_dir());
                continue;
            }
            assert!(
                !path.extension().is_some_and(|ext| ext == "tmp"),
                "leftover temp file: {}",
                path.display()
            );
        }
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn telemetry_json_round_trip() {
        let original = Telemetry {
            power_w: 250.5,
            cadence_rpm: Some(88.0),
            heart_rate_bpm: None,
            speed_mps: 9.5,
            distance_m: 4321.25,
            lap_distance_m: 321.0,
            lap: 3,
            grade_pct: -2.5,
            elevation_m: 48.0,
            elapsed_s: 905.5,
        };
        let json = serde_json::to_string(&original).unwrap();
        let decoded: Telemetry = serde_json::from_str(&json).unwrap();
        assert_eq!(original, decoded);
    }
}
