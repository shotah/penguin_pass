//! Remote riders drawn ahead of the last sample, then eased onto the next one.
//!
//! `d_now = d_sample + speed * seconds since the sample` on the host clock.
//! A disagreement blends to zero over 250 ms. Lane and cadence ease the same
//! way. Nothing here imports `pp-bots`: draft is the session's job.

use std::collections::HashMap;

use crate::limits::{BLEND_S, LOST_AFTER_MS, STALE_AFTER_MS};
use crate::wire::{RiderInfo, RiderState};

/// One remote rider after smoothing. The local rider is not in this list.
#[derive(Debug, Clone, PartialEq)]
pub struct RemoteView {
    /// Room id.
    pub rider_id: u8,
    /// Display name from the roster.
    pub name: String,
    /// Preset id from the roster.
    pub preset: String,
    /// Kit id from the roster.
    pub kit: String,
    /// Trainer power, from the roster, not from the sample.
    pub real_trainer: bool,
    /// Smoothed odometer in metres.
    pub distance_m: f64,
    /// Sample speed in metres per second. It is not scaled for draft.
    pub speed_mps: f32,
    /// Smoothed lane slot.
    pub lane: f32,
    /// Smoothed cadence in revolutions per minute.
    pub cadence_rpm: f32,
    /// Sample power in watts.
    pub power_w: u16,
    /// Sample heart rate. `0` means not shared.
    pub heart_bpm: u8,
    /// Sample flag bits.
    pub flags: u8,
    /// No newer sample for at least one second and less than ten.
    pub stale: bool,
}

#[derive(Debug, Clone)]
struct Name {
    name: String,
    preset: String,
    kit: String,
    real_trainer: bool,
}

#[derive(Debug, Clone)]
struct Track {
    seq: u16,
    distance_m: f64,
    speed_mps: f32,
    clock_ms: u32,
    power_w: u16,
    heart_bpm: u8,
    flags: u8,
    lane_target: f32,
    cadence_target: f32,
    pos_error_m: f64,
    lane_error: f32,
    cadence_error: f32,
    blend_left_s: f32,
    shown_distance_m: f64,
    shown_lane: f32,
    shown_cadence: f32,
    stale: bool,
}

/// Projects and eases every remote rider except the local one.
#[derive(Debug, Default)]
pub(crate) struct Smoother {
    names: HashMap<u8, Name>,
    tracks: HashMap<u8, Track>,
}

impl Smoother {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    pub(crate) fn set_rider(&mut self, info: &RiderInfo) {
        let name = Name {
            name: info.name.clone(),
            preset: info.preset.clone(),
            kit: info.kit.clone(),
            real_trainer: info.real_trainer,
        };
        self.names.insert(info.rider_id, name);
    }

    pub(crate) fn forget(&mut self, rider_id: u8) {
        self.tracks.remove(&rider_id);
    }

    /// Drop a bot's track and display name. A human who shared the id is not
    /// this caller's concern; the room skips the call when a roster entry owns it.
    pub(crate) fn forget_bot(&mut self, rider_id: u8) {
        self.tracks.remove(&rider_id);
        self.names.remove(&rider_id);
    }

    /// Take a sample. An older `seq` is ignored. A sample that is already ten
    /// seconds behind `host_now_ms` is ignored, so a repeated snapshot cannot
    /// put a lost rider back. Returns whether it was kept.
    pub(crate) fn apply(&mut self, rider_id: u8, state: RiderState, host_now_ms: u32) -> bool {
        if age_ms(host_now_ms, state.clock_ms) >= LOST_AFTER_MS {
            return false;
        }
        if let Some(track) = self.tracks.get(&rider_id)
            && !crate::wire::seq_is_newer(track.seq, state.seq)
        {
            return false;
        }
        let had = self.tracks.contains_key(&rider_id);
        let shown_distance = self
            .tracks
            .get(&rider_id)
            .map(|track| track.shown_distance_m)
            .unwrap_or_else(|| state.distance_m());
        let shown_lane = self
            .tracks
            .get(&rider_id)
            .map(|track| track.shown_lane)
            .unwrap_or_else(|| state.slot());
        let shown_cadence = self
            .tracks
            .get(&rider_id)
            .map(|track| track.shown_cadence)
            .unwrap_or_else(|| f32::from(state.cadence()));

        let mut track = Track {
            seq: state.seq,
            distance_m: state.distance_m(),
            speed_mps: state.speed_mps(),
            clock_ms: state.clock_ms,
            power_w: state.power_w,
            heart_bpm: state.heart_bpm,
            flags: state.flags,
            lane_target: state.slot(),
            cadence_target: f32::from(state.cadence()),
            pos_error_m: 0.0,
            lane_error: 0.0,
            cadence_error: 0.0,
            blend_left_s: 0.0,
            shown_distance_m: state.distance_m(),
            shown_lane: state.slot(),
            shown_cadence: f32::from(state.cadence()),
            stale: false,
        };
        if had {
            let projected = project(
                track.distance_m,
                track.speed_mps,
                track.clock_ms,
                host_now_ms,
            );
            track.pos_error_m = shown_distance - projected;
            track.lane_error = shown_lane - track.lane_target;
            track.cadence_error = shown_cadence - track.cadence_target;
            track.blend_left_s = BLEND_S;
            track.shown_distance_m = projected + track.pos_error_m;
            track.shown_lane = track.lane_target + track.lane_error;
            track.shown_cadence = track.cadence_target + track.cadence_error;
        }
        self.tracks.insert(rider_id, track);
        true
    }

    /// Step blends and drop anyone silent for ten seconds. Names are returned
    /// so the room can emit `Lost`.
    pub(crate) fn advance(&mut self, dt_s: f32, host_now_ms: u32) -> Vec<String> {
        let mut lost = Vec::new();
        let mut drop_ids = Vec::new();
        for (id, track) in &mut self.tracks {
            track.blend_left_s = (track.blend_left_s - dt_s).max(0.0);
            let age = age_ms(host_now_ms, track.clock_ms);
            if age >= LOST_AFTER_MS {
                drop_ids.push(*id);
                continue;
            }
            track.stale = age >= STALE_AFTER_MS;
            let factor = if track.blend_left_s <= 0.0 {
                0.0
            } else {
                (track.blend_left_s / BLEND_S).clamp(0.0, 1.0)
            };
            let projected = project(
                track.distance_m,
                track.speed_mps,
                track.clock_ms,
                host_now_ms,
            );
            track.shown_distance_m = projected + track.pos_error_m * f64::from(factor);
            track.shown_lane = track.lane_target + track.lane_error * factor;
            track.shown_cadence = track.cadence_target + track.cadence_error * factor;
        }
        for id in drop_ids {
            self.tracks.remove(&id);
            let name = self
                .names
                .get(&id)
                .map(|info| info.name.clone())
                .unwrap_or_default();
            lost.push(name);
        }
        lost
    }

    pub(crate) fn views(&self) -> Vec<RemoteView> {
        let mut views: Vec<RemoteView> = self
            .tracks
            .iter()
            .map(|(id, track)| {
                let name = self.names.get(id);
                RemoteView {
                    rider_id: *id,
                    name: name.map(|info| info.name.clone()).unwrap_or_default(),
                    preset: name.map(|info| info.preset.clone()).unwrap_or_default(),
                    kit: name.map(|info| info.kit.clone()).unwrap_or_default(),
                    real_trainer: name.is_some_and(|info| info.real_trainer),
                    distance_m: track.shown_distance_m,
                    speed_mps: track.speed_mps,
                    lane: track.shown_lane,
                    cadence_rpm: track.shown_cadence,
                    power_w: track.power_w,
                    heart_bpm: track.heart_bpm,
                    flags: track.flags,
                    stale: track.stale,
                }
            })
            .collect();
        views.sort_by_key(|view| view.rider_id);
        views
    }
}

fn project(distance_m: f64, speed_mps: f32, clock_ms: u32, host_now_ms: u32) -> f64 {
    let age_s = f64::from(age_ms(host_now_ms, clock_ms)) / 1000.0;
    distance_m + f64::from(speed_mps) * age_s
}

/// Milliseconds from the sample to `host_now`. A sample slightly in the
/// future counts as age zero so a small clock error does not remove them.
fn age_ms(host_now_ms: u32, sample_ms: u32) -> u32 {
    let delta = host_now_ms.wrapping_sub(sample_ms);
    if delta > 1_000_000_000 { 0 } else { delta }
}
