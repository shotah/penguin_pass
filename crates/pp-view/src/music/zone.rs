//! Godot-free zone and altitude music palette tracking.

use pp_theme::MusicAltitudeBand;

use super::library::{CourseMood, MusicPalette, SongMood};

/// Hysteresis around altitude band edges, in metres.
pub const ALTITUDE_HYSTERESIS_M: f32 = 15.0;
/// Dwell before a normal zone or altitude palette commits.
pub const ZONE_DWELL_SECS: f32 = 2.0;
/// Cooldown between committed zone palette changes.
pub const ZONE_COOLDOWN_SECS: f32 = 8.0;

/// Per-frame ride context for palette resolution.
pub struct ZoneMusicInput<'a> {
    pub course_mood: CourseMood,
    pub segment_music: Option<&'a str>,
    pub zone_music: Option<&'a str>,
    pub is_village_lane: bool,
    pub elevation_m: f32,
    pub route_altitude: &'a [MusicAltitudeBand],
    pub theme_altitude: &'a [MusicAltitudeBand],
}

/// Palette change the session should apply through the director.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ZoneMusicChange {
    pub palette: Option<MusicPalette>,
    pub prompt: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum AltitudeSource {
    Route,
    Theme,
}

/// Debounces area and altitude palettes; segments commit immediately.
#[derive(Clone, Debug, Default)]
pub struct ZoneMusicTracker {
    initialized: bool,
    committed: Option<MusicPalette>,
    pending: Option<MusicPalette>,
    pending_secs: f32,
    cooldown_secs: f32,
    altitude_idx: Option<usize>,
    altitude_source: Option<AltitudeSource>,
}

impl ZoneMusicTracker {
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    pub fn update(&mut self, input: &ZoneMusicInput<'_>, dt_secs: f32) -> Option<ZoneMusicChange> {
        let (target, is_segment) = self.resolve_target(input);
        if !self.initialized {
            self.initialized = true;
            self.committed = target.clone();
            self.pending = None;
            self.pending_secs = 0.0;
            self.cooldown_secs = 0.0;
            return Some(ZoneMusicChange {
                palette: target,
                prompt: true,
            });
        }
        let dt = dt_secs.max(0.0);
        self.cooldown_secs = (self.cooldown_secs - dt).max(0.0);
        if target == self.committed {
            self.pending = None;
            self.pending_secs = 0.0;
            return None;
        }
        if is_segment {
            self.committed = target.clone();
            self.pending = None;
            self.pending_secs = 0.0;
            self.cooldown_secs = 0.0;
            return Some(ZoneMusicChange {
                palette: target,
                prompt: true,
            });
        }
        if self.pending.as_ref() != target.as_ref() {
            self.pending = target.clone();
            self.pending_secs = 0.0;
        } else {
            self.pending_secs += dt;
        }
        if self.pending_secs >= ZONE_DWELL_SECS && self.cooldown_secs <= 0.0 {
            self.committed = target.clone();
            self.pending = None;
            self.pending_secs = 0.0;
            self.cooldown_secs = ZONE_COOLDOWN_SECS;
            return Some(ZoneMusicChange {
                palette: self.committed.clone(),
                prompt: false,
            });
        }
        None
    }

    fn resolve_target(&mut self, input: &ZoneMusicInput<'_>) -> (Option<MusicPalette>, bool) {
        if let Some(spec) = input.segment_music {
            return (MusicPalette::parse(spec), true);
        }
        if let Some(spec) = input.zone_music {
            return (MusicPalette::parse(spec), false);
        }
        if input.is_village_lane && input.course_mood != CourseMood::Solitary {
            return (Some(MusicPalette::Moods(vec![SongMood::Village])), false);
        }
        if let Some(palette) = self.match_altitude(
            input.elevation_m,
            input.route_altitude,
            AltitudeSource::Route,
        ) {
            return (Some(palette), false);
        }
        if input.course_mood != CourseMood::Solitary
            && let Some(palette) = self.match_altitude(
                input.elevation_m,
                input.theme_altitude,
                AltitudeSource::Theme,
            )
        {
            return (Some(palette), false);
        }
        (None, false)
    }

    fn match_altitude(
        &mut self,
        elevation_m: f32,
        bands: &[MusicAltitudeBand],
        source: AltitudeSource,
    ) -> Option<MusicPalette> {
        if bands.is_empty() {
            return None;
        }
        if self.altitude_source == Some(source)
            && let Some(idx) = self.altitude_idx
            && idx < bands.len()
            && band_contains_with_hysteresis(elevation_m, &bands[idx])
        {
            return MusicPalette::parse(&bands[idx].music);
        }
        let idx = first_band_index(elevation_m, bands)?;
        self.altitude_idx = Some(idx);
        self.altitude_source = Some(source);
        MusicPalette::parse(&bands[idx].music)
    }
}

fn band_contains_with_hysteresis(elevation_m: f32, band: &MusicAltitudeBand) -> bool {
    if let Some(lo) = band.min_m
        && elevation_m < lo - ALTITUDE_HYSTERESIS_M
    {
        return false;
    }
    if let Some(hi) = band.max_m
        && elevation_m >= hi + ALTITUDE_HYSTERESIS_M
    {
        return false;
    }
    true
}

fn first_band_index(elevation_m: f32, bands: &[MusicAltitudeBand]) -> Option<usize> {
    bands.iter().position(|band| {
        band.min_m.is_none_or(|lo| elevation_m >= lo)
            && band.max_m.is_none_or(|hi| elevation_m < hi)
    })
}
