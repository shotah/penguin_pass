//! Coaching physiology: peak power curve, critical power, and cardiac drift.
//!
//! All work on the frame tick is O(1) after warmup. Persistence goes to
//! `coach.toml` beside the settings file.

use std::collections::VecDeque;
use std::fs;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::settings::{MAX_FTP_W, MIN_FTP_W};
use crate::zones::HeartProfile;

/// Durations, in seconds, for the lifetime peak-power curve.
pub const PEAK_DURATIONS_S: [u32; 6] = [5, 15, 60, 300, 1200, 3600];

const PA_HR_CAP: usize = 14_400;
const PA_HR_MIN_SAMPLES: usize = 1800;
const HEADER: &str = "\
# Penguin Pass coaching profile
#
# Peak power is watts for each duration window. Values are lifetime bests.
# observed_max_hr_bpm is the highest valid 5-second heart rate seen in game.
# active_plan_id and completed_plan_sessions track structured training.
";

/// How many finished rides are kept in [`CoachProfile::recent_rides`].
pub const MAX_RECENT_RIDES: usize = 20;

/// One finished ride in the coaching log, oldest first in storage.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct RideLogEntry {
    /// Local finish day, `YYYY-MM-DD`.
    pub date: String,
    /// Human course name.
    pub course: String,
    /// Moving time, in seconds.
    pub moving_s: f64,
    /// Distance ridden, in meters.
    pub distance_m: f64,
    /// Ascent gained, in meters.
    pub ascent_m: f32,
    /// Average power, in watts.
    pub average_power_w: f32,
    /// Highest 1-second average power, in watts.
    pub max_power_w: f32,
    /// Average heart rate when enough strap time was logged.
    pub average_heart_rate_bpm: Option<f32>,
    /// Training stress score for the ride.
    pub tss: Option<f32>,
    /// Power per heart rate when both averages are usable.
    pub efficiency_factor: Option<f32>,
    /// Pa:Hr aerobic decoupling, in percent.
    pub decoupling_pct: Option<f32>,
    /// Best 5-second rolling average on this ride, in watts.
    pub peak_5s_w: Option<u16>,
    /// Best 1-minute rolling average on this ride, in watts.
    pub peak_1m_w: Option<u16>,
    /// Best 5-minute rolling average on this ride, in watts.
    pub peak_5m_w: Option<u16>,
    /// Best 20-minute rolling average on this ride, in watts.
    pub peak_20m_w: Option<u16>,
}

/// How recent rides compare to the prior block.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TrendDirection {
    /// Power, efficiency, or load is rising.
    Building,
    /// Recent block matches the prior block.
    Steady,
    /// Power or load is easing off.
    Easing,
    /// Not enough rides to compare windows yet.
    NeedMoreRides,
}

impl TrendDirection {
    /// Short label for the HUD and menus.
    #[must_use]
    pub fn label(self) -> &'static str {
        match self {
            Self::Building => "Building",
            Self::Steady => "Steady",
            Self::Easing => "Easing",
            Self::NeedMoreRides => "Need 2+ rides",
        }
    }
}

/// Aggregates over the last rides for coaching trends.
#[derive(Debug, Clone, PartialEq)]
pub struct TrendSummary {
    /// Rides in the analysis window (up to 10).
    pub rides_count: usize,
    /// Overall direction from power, EF, and TSS deltas.
    pub direction: TrendDirection,
    /// One-line headline for the summary card.
    pub headline: String,
    /// Total distance in the window, in meters.
    pub total_distance_m: f64,
    /// Total moving time in the window, in seconds.
    pub total_moving_s: f64,
    /// Total ascent in the window, in meters.
    pub total_ascent_m: f64,
    /// Sum of TSS values logged in the window.
    pub total_tss: f32,
    /// Mean power across the recent half-window.
    pub avg_power_w: Option<f32>,
    /// Recent mean power minus prior mean power, in watts.
    pub power_delta_w: Option<f32>,
    /// Mean heart rate across the recent half-window.
    pub avg_hr_bpm: Option<f32>,
    /// Recent mean heart rate minus prior mean heart rate.
    pub hr_delta_bpm: Option<f32>,
    /// Mean efficiency factor across the recent half-window.
    pub avg_ef: Option<f32>,
    /// Percent change in EF between half-windows.
    pub ef_delta_pct: Option<f32>,
    /// Mean TSS across the recent half-window.
    pub avg_tss: Option<f32>,
    /// Percent change in TSS between half-windows.
    pub tss_delta_pct: Option<f32>,
    /// Best 5-second peak in the window, in watts.
    pub best_5s_w: Option<u16>,
    /// Best 5-minute peak in the window, in watts.
    pub best_5m_w: Option<u16>,
}

/// Estimate TSS from moving time, average power, and FTP.
///
/// Returns `None` when inputs are missing or non-finite.
#[must_use]
pub fn estimate_tss(moving_s: f64, avg_power_w: f32, ftp_w: u16) -> Option<f32> {
    if moving_s <= 0.0 || avg_power_w <= 0.0 || ftp_w == 0 || !avg_power_w.is_finite() {
        return None;
    }
    let ftp = f64::from(ftp_w);
    let avg = f64::from(avg_power_w);
    let intensity = avg / ftp;
    let tss = (moving_s * avg * intensity) / (ftp * 3600.0) * 100.0;
    Some(tss as f32)
}

/// Summarize training trends from chronological ride log entries.
#[must_use]
pub fn compute_trends(rides: &[RideLogEntry]) -> TrendSummary {
    if rides.is_empty() {
        return TrendSummary {
            rides_count: 0,
            direction: TrendDirection::NeedMoreRides,
            headline: "Finish 2 rides to unlock trends".to_owned(),
            total_distance_m: 0.0,
            total_moving_s: 0.0,
            total_ascent_m: 0.0,
            total_tss: 0.0,
            avg_power_w: None,
            power_delta_w: None,
            avg_hr_bpm: None,
            hr_delta_bpm: None,
            avg_ef: None,
            ef_delta_pct: None,
            avg_tss: None,
            tss_delta_pct: None,
            best_5s_w: None,
            best_5m_w: None,
        };
    }
    if rides.len() == 1 {
        let ride = &rides[0];
        return TrendSummary {
            rides_count: 1,
            direction: TrendDirection::NeedMoreRides,
            headline: "1 ride logged — finish another to see trends".to_owned(),
            total_distance_m: ride.distance_m,
            total_moving_s: ride.moving_s,
            total_ascent_m: f64::from(ride.ascent_m),
            total_tss: ride.tss.unwrap_or(0.0),
            avg_power_w: power_avg(rides),
            power_delta_w: None,
            avg_hr_bpm: hr_avg(rides),
            hr_delta_bpm: None,
            avg_ef: ef_avg(rides),
            ef_delta_pct: None,
            avg_tss: tss_avg(rides),
            tss_delta_pct: None,
            best_5s_w: best_peak(rides, |r| r.peak_5s_w),
            best_5m_w: best_peak(rides, |r| r.peak_5m_w),
        };
    }

    let window_start = rides.len().saturating_sub(10);
    let window = &rides[window_start..];
    let half = window.len() / 2;
    let prior = &window[..half];
    let recent = &window[half..];

    let totals = window_totals(window);
    let prior_power = power_avg(prior);
    let recent_power = power_avg(recent);
    let power_delta_w = delta_sub(recent_power, prior_power);

    let prior_hr = hr_avg(prior);
    let recent_hr = hr_avg(recent);
    let hr_delta_bpm = delta_sub(recent_hr, prior_hr);

    let prior_ef = ef_avg(prior);
    let recent_ef = ef_avg(recent);
    let ef_delta_pct = delta_pct(recent_ef, prior_ef);

    let prior_tss = tss_avg(prior);
    let recent_tss = tss_avg(recent);
    let tss_delta_pct = delta_pct(recent_tss, prior_tss);

    let direction = classify_trend(power_delta_w, ef_delta_pct, tss_delta_pct);
    let headline = trend_headline(
        direction,
        window.len(),
        power_delta_w,
        ef_delta_pct,
        tss_delta_pct,
    );

    TrendSummary {
        rides_count: window.len(),
        direction,
        headline,
        total_distance_m: totals.0,
        total_moving_s: totals.1,
        total_ascent_m: totals.2,
        total_tss: totals.3,
        avg_power_w: recent_power,
        power_delta_w,
        avg_hr_bpm: recent_hr,
        hr_delta_bpm,
        avg_ef: recent_ef,
        ef_delta_pct,
        avg_tss: recent_tss,
        tss_delta_pct,
        best_5s_w: best_peak(window, |r| r.peak_5s_w),
        best_5m_w: best_peak(window, |r| r.peak_5m_w),
    }
}

fn window_totals(window: &[RideLogEntry]) -> (f64, f64, f64, f32) {
    let mut distance = 0.0;
    let mut moving = 0.0;
    let mut ascent = 0.0_f64;
    let mut tss = 0.0_f32;
    for ride in window {
        distance += ride.distance_m;
        moving += ride.moving_s;
        ascent += f64::from(ride.ascent_m);
        tss += ride.tss.unwrap_or(0.0);
    }
    (distance, moving, ascent, tss)
}

fn power_avg(slice: &[RideLogEntry]) -> Option<f32> {
    let mut sum = 0.0_f64;
    let mut count = 0u32;
    for ride in slice {
        if ride.average_power_w > 0.0 && ride.average_power_w.is_finite() {
            sum += f64::from(ride.average_power_w);
            count += 1;
        }
    }
    (count > 0).then_some((sum / f64::from(count)) as f32)
}

fn hr_avg(slice: &[RideLogEntry]) -> Option<f32> {
    let mut sum = 0.0_f64;
    let mut count = 0u32;
    for ride in slice {
        if let Some(hr) = ride
            .average_heart_rate_bpm
            .filter(|hr| *hr >= 60.0 && hr.is_finite())
        {
            sum += f64::from(hr);
            count += 1;
        }
    }
    (count > 0).then_some((sum / f64::from(count)) as f32)
}

fn ef_avg(slice: &[RideLogEntry]) -> Option<f32> {
    let mut sum = 0.0_f64;
    let mut count = 0u32;
    for ride in slice {
        if let Some(ef) = ride
            .efficiency_factor
            .filter(|ef| ef.is_finite() && *ef > 0.0)
        {
            sum += f64::from(ef);
            count += 1;
        }
    }
    (count > 0).then_some((sum / f64::from(count)) as f32)
}

fn tss_avg(slice: &[RideLogEntry]) -> Option<f32> {
    let mut sum = 0.0_f64;
    let mut count = 0u32;
    for ride in slice {
        if let Some(tss) = ride.tss.filter(|tss| tss.is_finite() && *tss > 0.0) {
            sum += f64::from(tss);
            count += 1;
        }
    }
    (count > 0).then_some((sum / f64::from(count)) as f32)
}

fn delta_sub(recent: Option<f32>, prior: Option<f32>) -> Option<f32> {
    match (recent, prior) {
        (Some(r), Some(p)) => Some(r - p),
        _ => None,
    }
}

fn delta_pct(recent: Option<f32>, prior: Option<f32>) -> Option<f32> {
    match (recent, prior) {
        (Some(r), Some(p)) if p.abs() > f32::EPSILON => Some((r - p) / p * 100.0),
        _ => None,
    }
}

fn best_peak<F>(slice: &[RideLogEntry], field: F) -> Option<u16>
where
    F: Fn(&RideLogEntry) -> Option<u16>,
{
    slice.iter().filter_map(field).max()
}

fn classify_trend(
    power_delta_w: Option<f32>,
    ef_delta_pct: Option<f32>,
    tss_delta_pct: Option<f32>,
) -> TrendDirection {
    let power_drop = power_delta_w.is_some_and(|d| d <= -5.0);
    let ef_drop = ef_delta_pct.is_some_and(|d| d <= -2.5);
    let building_signal = power_delta_w.is_some_and(|d| d >= 5.0)
        || ef_delta_pct.is_some_and(|d| d >= 2.5)
        || tss_delta_pct.is_some_and(|d| d >= 12.0);
    if building_signal && !(power_drop && ef_drop) {
        return TrendDirection::Building;
    }
    let ef_jump = ef_delta_pct.is_some_and(|d| d >= 3.0);
    let easing_signal =
        power_delta_w.is_some_and(|d| d <= -6.0) || tss_delta_pct.is_some_and(|d| d <= -15.0);
    if easing_signal && !ef_jump {
        return TrendDirection::Easing;
    }
    TrendDirection::Steady
}

fn trend_headline(
    direction: TrendDirection,
    recent_count: usize,
    power_delta_w: Option<f32>,
    ef_delta_pct: Option<f32>,
    tss_delta_pct: Option<f32>,
) -> String {
    match direction {
        TrendDirection::Building => {
            let mut parts = vec!["Building".to_owned()];
            if let Some(delta) = power_delta_w.filter(|d| d.abs() >= 1.0) {
                parts.push(format!(
                    "Power {:+} W",
                    delta.round().clamp(-999.0, 999.0) as i32
                ));
            }
            if let Some(delta) = ef_delta_pct.filter(|d| d.abs() >= 0.5) {
                parts.push(format!("EF {:+.1}%", delta));
            }
            parts.join(" · ")
        }
        TrendDirection::Easing => {
            if let Some(delta) = tss_delta_pct.filter(|d| d.abs() >= 1.0) {
                format!("Easing · Load {:+.0}%", delta)
            } else if let Some(delta) = power_delta_w.filter(|d| d.abs() >= 1.0) {
                format!("Easing · Power {:+} W", delta.round() as i32)
            } else {
                "Easing".to_owned()
            }
        }
        TrendDirection::Steady => format!("Steady · {recent_count} recent rides"),
        TrendDirection::NeedMoreRides => "Finish 2 rides to unlock trends".to_owned(),
    }
}

/// Lifetime peak average power for standard durations.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct PeakPowerCurve {
    /// Peak 5-second power, in watts.
    pub peak_5s_w: Option<u16>,
    /// Peak 15-second power, in watts.
    pub peak_15s_w: Option<u16>,
    /// Peak 1-minute power, in watts.
    pub peak_1m_w: Option<u16>,
    /// Peak 5-minute power, in watts.
    pub peak_5m_w: Option<u16>,
    /// Peak 20-minute power, in watts.
    pub peak_20m_w: Option<u16>,
    /// Peak 60-minute power, in watts.
    pub peak_60m_w: Option<u16>,
}

impl PeakPowerCurve {
    /// Keep the higher value for each duration. Returns `true` when anything improved.
    pub fn merge(&mut self, other: &Self) -> bool {
        let mut changed = false;
        changed |= merge_peak(&mut self.peak_5s_w, other.peak_5s_w);
        changed |= merge_peak(&mut self.peak_15s_w, other.peak_15s_w);
        changed |= merge_peak(&mut self.peak_1m_w, other.peak_1m_w);
        changed |= merge_peak(&mut self.peak_5m_w, other.peak_5m_w);
        changed |= merge_peak(&mut self.peak_20m_w, other.peak_20m_w);
        changed |= merge_peak(&mut self.peak_60m_w, other.peak_60m_w);
        changed
    }

    /// Write each rolling peak from `averages` into this curve when it is higher.
    pub fn observe_peaks(&mut self, averages: &[f32; 6]) -> bool {
        let fields = [
            &mut self.peak_5s_w,
            &mut self.peak_15s_w,
            &mut self.peak_1m_w,
            &mut self.peak_5m_w,
            &mut self.peak_20m_w,
            &mut self.peak_60m_w,
        ];
        let mut changed = false;
        for (slot, avg) in fields.into_iter().zip(averages) {
            if !avg.is_finite() || *avg <= 0.0 {
                continue;
            }
            let watts = (*avg).round().clamp(0.0, f32::from(u16::MAX)) as u16;
            if watts == 0 {
                continue;
            }
            changed |= merge_peak(slot, Some(watts));
        }
        changed
    }
}

fn merge_peak(slot: &mut Option<u16>, value: Option<u16>) -> bool {
    match value {
        Some(watts) => match *slot {
            None => {
                *slot = Some(watts);
                true
            }
            Some(current) if watts > current => {
                *slot = Some(watts);
                true
            }
            _ => false,
        },
        None => false,
    }
}

/// Rough rider phenotype from peak shapes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RiderPhenotype {
    /// High 5-second power relative to critical power.
    Sprinter,
    /// High 1-minute power relative to critical power.
    Puncher,
    /// Balanced power across durations.
    AllRounder,
    /// Lower anaerobic and sprint ratios.
    Climber,
    /// Not enough peak data yet.
    Unknown,
}

impl RiderPhenotype {
    /// UI label for this phenotype.
    #[must_use]
    pub fn label(self) -> &'static str {
        match self {
            Self::Sprinter => "Sprinter",
            Self::Puncher => "Puncher",
            Self::AllRounder => "All-rounder",
            Self::Climber => "Climber",
            Self::Unknown => "Developing",
        }
    }

    /// Classify from peaks and an estimated critical power.
    #[must_use]
    pub fn classify(peaks: &PeakPowerCurve, cp_w: u16) -> Self {
        if cp_w == 0 {
            return Self::Unknown;
        }
        if peaks.peak_5s_w.is_none() && peaks.peak_1m_w.is_none() {
            return Self::Unknown;
        }
        let cp = f32::from(cp_w);
        let sprint_ratio = peaks.peak_5s_w.map(|p| f32::from(p) / cp).unwrap_or(0.0);
        let anaerobic_ratio = peaks.peak_1m_w.map(|p| f32::from(p) / cp).unwrap_or(0.0);
        if sprint_ratio >= 4.2 {
            return Self::Sprinter;
        }
        if anaerobic_ratio >= 2.15 {
            return Self::Puncher;
        }
        let sprint_low = peaks.peak_5s_w.is_none() || sprint_ratio < 3.0;
        let anaerobic_low = peaks.peak_1m_w.is_none() || anaerobic_ratio < 1.75;
        if sprint_low && anaerobic_low {
            return Self::Climber;
        }
        Self::AllRounder
    }
}

/// Critical power and anaerobic work capacity.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CriticalPower {
    /// Critical power, in watts.
    pub cp_w: u16,
    /// Anaerobic work capacity W′, in joules.
    pub w_prime_j: u32,
    /// `true` when the numbers came from a power curve fit.
    pub estimated_from_curve: bool,
}

impl CriticalPower {
    /// Estimate CP and W′ from peaks, falling back to a fraction of FTP.
    #[must_use]
    pub fn estimate(peaks: &PeakPowerCurve, ftp_w: u16) -> Self {
        if let (Some(p5m), Some(p20m)) = (peaks.peak_5m_w, peaks.peak_20m_w)
            && p5m > p20m
        {
            let delta = f64::from(p5m - p20m);
            let w_prime = (delta * 400.0).round() as u32;
            let cp = (f64::from(p20m) - f64::from(w_prime) / 1200.0).round() as u16;
            return Self::clamped(cp, w_prime, true);
        }
        if let (Some(p1m), Some(p5m)) = (peaks.peak_1m_w, peaks.peak_5m_w)
            && p1m > p5m
        {
            let delta = f64::from(p1m - p5m);
            let w_prime = (delta * 75.0).round() as u32;
            let cp = (f64::from(p5m) - f64::from(w_prime) / 300.0).round() as u16;
            return Self::clamped(cp, w_prime, true);
        }
        let cp = (f32::from(ftp_w) * 0.95).round() as u16;
        Self::clamped(cp, 18_000, false)
    }

    fn clamped(cp_w: u16, w_prime_j: u32, from_curve: bool) -> Self {
        Self {
            cp_w: cp_w.clamp(50, 600),
            w_prime_j: w_prime_j.clamp(5_000, 45_000),
            estimated_from_curve: from_curve,
        }
    }
}

/// Running W′ balance during a ride.
#[derive(Debug, Clone)]
pub(crate) struct WPrimeTracker {
    w_bal_j: f64,
    w_prime_j: u32,
}

impl WPrimeTracker {
    pub(crate) fn new(w_prime_j: u32) -> Self {
        Self {
            w_bal_j: f64::from(w_prime_j),
            w_prime_j,
        }
    }

    pub(crate) fn reset(&mut self, w_prime_j: u32) {
        self.w_prime_j = w_prime_j;
        self.w_bal_j = f64::from(w_prime_j);
    }

    pub(crate) fn tick(&mut self, dt_s: f64, power_w: f32, cp: CriticalPower) {
        if dt_s <= 0.0 || !power_w.is_finite() {
            return;
        }
        let w_prime = f64::from(cp.w_prime_j);
        let cp_w = f64::from(cp.cp_w);
        let power = f64::from(power_w);
        if power > cp_w {
            self.w_bal_j = (self.w_bal_j - (power - cp_w) * dt_s).max(0.0);
        } else {
            let d_cp = cp_w - power;
            let tau = 546.0 * (-0.01 * d_cp).exp() + 316.0;
            self.w_bal_j = w_prime - (w_prime - self.w_bal_j) * (-dt_s / tau).exp();
        }
        self.w_bal_j = self.w_bal_j.clamp(0.0, w_prime);
    }

    #[must_use]
    pub(crate) fn fraction(&self) -> f32 {
        let w_prime = f64::from(self.w_prime_j);
        if w_prime <= 0.0 {
            return 0.0;
        }
        (self.w_bal_j / w_prime).clamp(0.0, 1.0) as f32
    }
}

struct SecondAccum {
    power_energy: f64,
    hr_sum: f64,
    hr_count: u32,
    dt: f64,
}

impl SecondAccum {
    fn new() -> Self {
        Self {
            power_energy: 0.0,
            hr_sum: 0.0,
            hr_count: 0,
            dt: 0.0,
        }
    }

    fn clear(&mut self) {
        *self = Self::new();
    }
}

/// Per-ride peak and cardiac-drift sampling.
pub(crate) struct PeakWindowTracker {
    buckets: VecDeque<f32>,
    rolling: [f64; 6],
    accum: SecondAccum,
    hr_ring: VecDeque<Option<u8>>,
    ride_max_hr_5s: Option<u8>,
    pa_hr: Vec<(f32, f32)>,
}

impl PeakWindowTracker {
    pub(crate) fn new() -> Self {
        Self {
            buckets: VecDeque::new(),
            rolling: [0.0; 6],
            accum: SecondAccum::new(),
            hr_ring: VecDeque::new(),
            ride_max_hr_5s: None,
            pa_hr: Vec::new(),
        }
    }

    pub(crate) fn clear(&mut self) {
        self.buckets.clear();
        self.rolling = [0.0; 6];
        self.accum.clear();
        self.hr_ring.clear();
        self.ride_max_hr_5s = None;
        self.pa_hr.clear();
    }

    pub(crate) fn tick(&mut self, dt_s: f64, power_w: Option<f32>, hr_bpm: Option<u8>) -> [f32; 6] {
        if dt_s <= 0.0 {
            return self.current_averages();
        }
        if let Some(power) = power_w.filter(|p| p.is_finite()) {
            self.accum.power_energy += f64::from(power) * dt_s;
        }
        if let Some(hr) = hr_bpm {
            self.accum.hr_sum += f64::from(hr);
            self.accum.hr_count += 1;
        }
        self.accum.dt += dt_s;
        while self.accum.dt >= 1.0 {
            let power_avg = if self.accum.dt > 0.0 {
                (self.accum.power_energy / self.accum.dt) as f32
            } else {
                0.0
            };
            let hr_avg = if self.accum.hr_count > 0 {
                Some((self.accum.hr_sum / f64::from(self.accum.hr_count)).round() as u8)
            } else {
                None
            };
            self.finish_second(power_avg, hr_avg);
            self.accum.dt -= 1.0;
            self.accum.power_energy = 0.0;
            self.accum.hr_sum = 0.0;
            self.accum.hr_count = 0;
        }
        self.current_averages()
    }

    fn finish_second(&mut self, power_w: f32, hr_bpm: Option<u8>) {
        self.push_bucket(power_w);
        self.hr_ring.push_back(hr_bpm);
        if self.hr_ring.len() > 5 {
            self.hr_ring.pop_front();
        }
        if self.hr_ring.len() == 5
            && let Some(mean) = mean_hr_5s(&self.hr_ring)
        {
            self.ride_max_hr_5s = Some(self.ride_max_hr_5s.map_or(mean, |max| max.max(mean)));
        }
        if power_w > 30.0
            && let Some(hr) = hr_bpm.filter(|hr| *hr >= 60)
            && self.pa_hr.len() < PA_HR_CAP
        {
            self.pa_hr.push((power_w, f32::from(hr)));
        }
    }

    fn push_bucket(&mut self, power_w: f32) {
        let value = if power_w.is_finite() { power_w } else { 0.0 };
        self.buckets.push_back(value);
        for (index, duration) in PEAK_DURATIONS_S.iter().enumerate() {
            let len = usize::try_from(*duration).unwrap_or(0);
            self.rolling[index] += f64::from(value);
            if self.buckets.len() > len {
                let dropped = f64::from(self.buckets[self.buckets.len() - len - 1]);
                self.rolling[index] -= dropped;
            }
        }
        const MAX_BUCKETS: usize = 3600;
        if self.buckets.len() > MAX_BUCKETS {
            let _ = self.buckets.pop_front();
        }
    }

    fn current_averages(&self) -> [f32; 6] {
        let mut out = [0.0_f32; 6];
        for (index, duration) in PEAK_DURATIONS_S.iter().enumerate() {
            let len = usize::try_from(*duration).unwrap_or(1).max(1);
            let window = self.buckets.len().min(len);
            if window == 0 {
                continue;
            }
            out[index] = (self.rolling[index] / window as f64) as f32;
        }
        out
    }

    #[must_use]
    pub(crate) fn ride_max_hr_5s(&self) -> Option<u8> {
        self.ride_max_hr_5s
    }

    #[must_use]
    pub(crate) fn decoupling_pct(&self) -> Option<f32> {
        if self.pa_hr.len() < PA_HR_MIN_SAMPLES {
            return None;
        }
        let mid = self.pa_hr.len() / 2;
        let (p1, h1) = mean_pair(&self.pa_hr[..mid])?;
        let (p2, h2) = mean_pair(&self.pa_hr[mid..])?;
        if h1 <= 0.0 || h2 <= 0.0 {
            return None;
        }
        let ef1 = p1 / h1;
        let ef2 = p2 / h2;
        if ef1 <= 0.0 {
            return None;
        }
        Some((ef1 - ef2) / ef1 * 100.0)
    }
}

fn mean_hr_5s(ring: &VecDeque<Option<u8>>) -> Option<u8> {
    let mut sum = 0u32;
    for hr in ring {
        let hr = (*hr).filter(|bpm| (40..=230).contains(bpm))?;
        sum += u32::from(hr);
    }
    Some((sum / 5).min(255) as u8)
}

fn mean_pair(samples: &[(f32, f32)]) -> Option<(f32, f32)> {
    if samples.is_empty() {
        return None;
    }
    let mut power = 0.0_f64;
    let mut hr = 0.0_f64;
    for (p, h) in samples {
        power += f64::from(*p);
        hr += f64::from(*h);
    }
    let count = samples.len() as f64;
    Some(((power / count) as f32, (hr / count) as f32))
}

/// Persisted coaching data beside the settings file.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct CoachProfile {
    /// Lifetime peak power curve.
    pub peaks: PeakPowerCurve,
    /// Highest valid 5-second heart rate observed in game.
    pub observed_max_hr_bpm: Option<u8>,
    /// Selected structured plan id, when any.
    pub active_plan_id: Option<String>,
    /// Completed session indices for the active plan.
    pub completed_plan_sessions: Vec<usize>,
    /// Finished rides, oldest first, capped at [`MAX_RECENT_RIDES`].
    pub recent_rides: Vec<RideLogEntry>,
}

impl CoachProfile {
    /// Read `coach.toml` at `path`, or defaults when missing or broken.
    #[must_use]
    pub fn load(path: impl AsRef<Path>) -> Self {
        let path = path.as_ref();
        let text = match fs::read_to_string(path) {
            Ok(text) => text,
            Err(_) => return Self::default(),
        };
        toml::from_str::<CoachProfile>(&text).unwrap_or_default()
    }

    /// Write this profile atomically.
    ///
    /// # Errors
    ///
    /// Returns [`CoachError`] when the directory, write, or rename fails.
    pub fn save(&self, path: impl AsRef<Path>) -> Result<(), CoachError> {
        let path = path.as_ref();
        let body = encode(self)?;
        if let Some(parent) = path.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent).map_err(CoachError::CreateDir)?;
        }
        let tmp = temp_path(path);
        if let Err(err) = fs::write(&tmp, body.as_bytes()) {
            let _ = fs::remove_file(&tmp);
            return Err(CoachError::Write(err));
        }
        if let Err(err) = fs::rename(&tmp, path) {
            let _ = fs::remove_file(&tmp);
            return Err(CoachError::Rename(err));
        }
        Ok(())
    }
}

/// Why [`CoachProfile::save`] could not replace the file.
#[derive(Debug, Error)]
pub enum CoachError {
    /// The parent directory could not be created.
    #[error("could not create coach directory: {0}")]
    CreateDir(#[source] std::io::Error),
    /// The temporary file could not be written.
    #[error("could not write coach file: {0}")]
    Write(#[source] std::io::Error),
    /// The temporary file could not be renamed over the destination.
    #[error("could not replace coach file: {0}")]
    Rename(#[source] std::io::Error),
    /// The profile could not be encoded as TOML.
    #[error("could not encode coach profile: {0}")]
    Encode(#[source] toml::ser::Error),
}

fn encode(profile: &CoachProfile) -> Result<String, CoachError> {
    let body = toml::to_string_pretty(profile).map_err(CoachError::Encode)?;
    Ok(format!("{HEADER}\n{body}"))
}

fn temp_path(path: &Path) -> PathBuf {
    let file_name = path
        .file_name()
        .unwrap_or(std::ffi::OsStr::new("coach.toml"));
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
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

/// Read-only coaching snapshot for the HUD and menus.
#[derive(Debug, Clone, PartialEq)]
pub struct CoachSnapshot {
    /// Lifetime peak curve.
    pub peaks: PeakPowerCurve,
    /// Peaks from the current or last ride.
    pub ride_peaks: PeakPowerCurve,
    /// Estimated critical power.
    pub cp: CriticalPower,
    /// Rider phenotype from peaks.
    pub phenotype: RiderPhenotype,
    /// Highest valid 5-second heart rate stored in the profile.
    pub observed_max_hr_bpm: Option<u8>,
    /// Effective heart profile for zones.
    pub heart_profile: HeartProfile,
    /// W′ balance as a fraction of W′.
    pub w_prime_fraction: f32,
    /// Active structured plan id.
    pub active_plan_id: Option<String>,
    /// Completed sessions on the active plan.
    pub completed_plan_sessions: Vec<usize>,
    /// Recent ride log copied from the profile.
    pub recent_rides: Vec<RideLogEntry>,
    /// Trends computed from [`recent_rides`].
    pub trends: TrendSummary,
}

/// Per-session coaching state and persistence.
pub(crate) struct Coach {
    dir: Option<PathBuf>,
    pub profile: CoachProfile,
    ride_peaks: PeakPowerCurve,
    peaks: PeakWindowTracker,
    wbal: WPrimeTracker,
    cp: CriticalPower,
    last_decoupling_pct: Option<f32>,
    last_suggested_ftp_w: Option<u16>,
    dirty: bool,
}

impl Coach {
    pub(crate) fn new() -> Self {
        let cp =
            CriticalPower::estimate(&PeakPowerCurve::default(), crate::settings::DEFAULT_FTP_W);
        Self {
            dir: None,
            profile: CoachProfile::default(),
            ride_peaks: PeakPowerCurve::default(),
            peaks: PeakWindowTracker::new(),
            wbal: WPrimeTracker::new(cp.w_prime_j),
            cp,
            last_decoupling_pct: None,
            last_suggested_ftp_w: None,
            dirty: false,
        }
    }

    pub(crate) fn attach(&mut self, dir: PathBuf, ftp_w: u16) {
        if self.dir.as_ref() == Some(&dir) {
            return;
        }
        self.profile = CoachProfile::load(dir.join("coach.toml"));
        self.dir = Some(dir);
        self.refresh_cp(ftp_w);
    }

    pub(crate) fn reset_ride(&mut self, ftp_w: u16) {
        self.ride_peaks = PeakPowerCurve::default();
        self.peaks.clear();
        self.last_decoupling_pct = None;
        self.last_suggested_ftp_w = None;
        self.refresh_cp(ftp_w);
        self.wbal.reset(self.cp.w_prime_j);
    }

    fn refresh_cp(&mut self, ftp_w: u16) {
        self.cp = CriticalPower::estimate(&self.profile.peaks, ftp_w);
        self.wbal.reset(self.cp.w_prime_j);
    }

    pub(crate) fn tick(&mut self, dt_s: f64, power_w: Option<f32>, hr_bpm: Option<u8>, ftp_w: u16) {
        let averages = self.peaks.tick(dt_s, power_w, hr_bpm);
        let _ = self.ride_peaks.observe_peaks(&averages);
        if let Some(power) = power_w.filter(|p| p.is_finite()) {
            self.wbal.tick(dt_s, power, self.cp);
        }
        let fresh_cp = CriticalPower::estimate(&self.profile.peaks, ftp_w);
        if fresh_cp.w_prime_j != self.cp.w_prime_j {
            self.cp = fresh_cp;
        }
    }

    pub(crate) fn finish_ride(&mut self, ftp_w: u16) -> (bool, Option<f32>, Option<u16>) {
        let ride_hr = self.peaks.ride_max_hr_5s();
        let decoupling = self.peaks.decoupling_pct();
        let mut dirty = self.profile.peaks.merge(&self.ride_peaks);
        if let Some(hr) = ride_hr {
            match self.profile.observed_max_hr_bpm {
                None => {
                    self.profile.observed_max_hr_bpm = Some(hr);
                    dirty = true;
                }
                Some(max) if hr > max => {
                    self.profile.observed_max_hr_bpm = Some(hr);
                    dirty = true;
                }
                _ => {}
            }
        }
        self.last_decoupling_pct = decoupling;
        self.peaks.clear();
        self.last_suggested_ftp_w = self.ride_peaks.peak_20m_w.and_then(|p20| {
            let est = (f32::from(p20) * 0.95).round() as u16;
            let est = est.clamp(MIN_FTP_W, MAX_FTP_W);
            if est > ftp_w.saturating_add(2) {
                Some(est)
            } else {
                None
            }
        });
        self.refresh_cp(ftp_w);
        self.dirty |= dirty;
        (
            self.dirty,
            self.last_decoupling_pct,
            self.last_suggested_ftp_w,
        )
    }

    pub(crate) fn decoupling_pct(&self) -> Option<f32> {
        self.last_decoupling_pct
    }

    pub(crate) fn suggested_ftp_w(&self) -> Option<u16> {
        self.last_suggested_ftp_w
    }

    /// Append a finished ride to the profile log and recompute trends.
    pub(crate) fn record_ride(&mut self, entry: RideLogEntry) {
        self.profile.recent_rides.push(entry);
        if self.profile.recent_rides.len() > MAX_RECENT_RIDES {
            let drop = self.profile.recent_rides.len() - MAX_RECENT_RIDES;
            self.profile.recent_rides.drain(0..drop);
        }
        self.dirty = true;
    }

    pub(crate) fn ride_peaks(&self) -> PeakPowerCurve {
        self.ride_peaks
    }

    pub(crate) fn save_if_dirty(&mut self) -> bool {
        if !self.dirty {
            return false;
        }
        let Some(dir) = self.dir.clone() else {
            return false;
        };
        match self.profile.save(dir.join("coach.toml")) {
            Ok(()) => {
                self.dirty = false;
                true
            }
            Err(err) => {
                eprintln!("pp-session: could not save coach profile: {err}");
                false
            }
        }
    }

    pub(crate) fn active_plan_id(&self) -> Option<&str> {
        self.profile.active_plan_id.as_deref()
    }

    pub(crate) fn select_plan(&mut self, plan_id: Option<&str>) {
        let next = plan_id
            .map(str::trim)
            .filter(|id| !id.is_empty())
            .map(str::to_owned);
        if self.profile.active_plan_id == next {
            return;
        }
        self.profile.active_plan_id = next;
        self.profile.completed_plan_sessions.clear();
        self.dirty = true;
        self.save_if_dirty();
    }

    pub(crate) fn mark_plan_session_done(&mut self, index: usize) {
        if self.profile.completed_plan_sessions.contains(&index) {
            return;
        }
        self.profile.completed_plan_sessions.push(index);
        self.dirty = true;
        self.save_if_dirty();
    }

    pub(crate) fn effective_heart_profile(&self, settings: HeartProfile) -> HeartProfile {
        HeartProfile {
            resting_bpm: settings.resting_bpm,
            max_bpm: settings.max_bpm.or(self.profile.observed_max_hr_bpm),
            lthr_bpm: settings.lthr_bpm,
        }
    }

    pub(crate) fn snapshot(&self, heart: HeartProfile, ftp_w: u16) -> CoachSnapshot {
        let cp = CriticalPower::estimate(&self.profile.peaks, ftp_w);
        let recent_rides = self.profile.recent_rides.clone();
        let trends = compute_trends(&recent_rides);
        CoachSnapshot {
            peaks: self.profile.peaks,
            ride_peaks: self.ride_peaks,
            phenotype: RiderPhenotype::classify(&self.profile.peaks, cp.cp_w),
            cp,
            observed_max_hr_bpm: self.profile.observed_max_hr_bpm,
            heart_profile: heart,
            w_prime_fraction: self.wbal.fraction(),
            active_plan_id: self.profile.active_plan_id.clone(),
            completed_plan_sessions: self.profile.completed_plan_sessions.clone(),
            recent_rides,
            trends,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn critical_power_from_5m_and_20m() {
        let peaks = PeakPowerCurve {
            peak_5m_w: Some(300),
            peak_20m_w: Some(250),
            ..PeakPowerCurve::default()
        };
        let cp = CriticalPower::estimate(&peaks, 200);
        assert!(cp.estimated_from_curve);
        assert_eq!(cp.w_prime_j, 20_000);
        assert_eq!(cp.cp_w, 233);
    }

    #[test]
    fn phenotype_sprinter_and_unknown() {
        let peaks = PeakPowerCurve {
            peak_5s_w: Some(900),
            peak_1m_w: Some(400),
            ..PeakPowerCurve::default()
        };
        assert_eq!(
            RiderPhenotype::classify(&peaks, 200),
            RiderPhenotype::Sprinter
        );
        assert_eq!(
            RiderPhenotype::classify(&PeakPowerCurve::default(), 200),
            RiderPhenotype::Unknown
        );
    }

    #[test]
    fn peak_curve_merge_and_coach_round_trip() {
        let dir = std::env::temp_dir().join(format!(
            "pp-coach-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&dir).expect("dir");
        let path = dir.join("coach.toml");
        let mut profile = CoachProfile::default();
        profile.peaks.peak_5s_w = Some(500);
        profile.save(&path).expect("save");
        let loaded = CoachProfile::load(&path);
        assert_eq!(loaded.peaks.peak_5s_w, Some(500));
        let mut curve = PeakPowerCurve::default();
        assert!(curve.merge(&PeakPowerCurve {
            peak_5s_w: Some(600),
            ..PeakPowerCurve::default()
        }));
        assert_eq!(curve.peak_5s_w, Some(600));
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn partial_coach_toml_deserializes_missing_fields() {
        let dir = std::env::temp_dir().join(format!(
            "pp-coach-partial-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&dir).expect("dir");
        let path = dir.join("coach.toml");
        fs::write(
            &path,
            "\
observed_max_hr_bpm = 188

[peaks]
peak_5s_w = 880
peak_15s_w = 690
peak_1m_w = 430
peak_5m_w = 310
peak_20m_w = 260
",
        )
        .expect("write");
        let loaded = CoachProfile::load(&path);
        assert_eq!(loaded.observed_max_hr_bpm, Some(188));
        assert_eq!(loaded.peaks.peak_5s_w, Some(880));
        assert_eq!(loaded.peaks.peak_15s_w, Some(690));
        assert_eq!(loaded.peaks.peak_1m_w, Some(430));
        assert_eq!(loaded.peaks.peak_5m_w, Some(310));
        assert_eq!(loaded.peaks.peak_20m_w, Some(260));
        assert!(loaded.completed_plan_sessions.is_empty());
        assert!(loaded.active_plan_id.is_none());
        let _ = fs::remove_dir_all(dir);
    }

    fn sample_ride(date: &str, power: f32, hr: f32, ef: f32, tss: f32) -> RideLogEntry {
        RideLogEntry {
            date: date.to_owned(),
            course: "Test".to_owned(),
            moving_s: 3600.0,
            distance_m: 30_000.0,
            ascent_m: 400.0,
            average_power_w: power,
            max_power_w: power + 50.0,
            average_heart_rate_bpm: Some(hr),
            tss: Some(tss),
            efficiency_factor: Some(ef),
            decoupling_pct: None,
            peak_5s_w: Some((power * 1.5) as u16),
            peak_1m_w: Some((power * 1.2) as u16),
            peak_5m_w: Some(power as u16),
            peak_20m_w: Some((power * 0.9) as u16),
        }
    }

    #[test]
    fn compute_trends_empty_and_one_ride() {
        let empty = compute_trends(&[]);
        assert_eq!(empty.direction, TrendDirection::NeedMoreRides);
        assert_eq!(empty.headline, "Finish 2 rides to unlock trends");

        let one = compute_trends(&[sample_ride("2026-01-01", 200.0, 150.0, 1.33, 80.0)]);
        assert_eq!(one.direction, TrendDirection::NeedMoreRides);
        assert_eq!(one.rides_count, 1);
        assert!(one.headline.contains("another"));
        assert_eq!(one.total_distance_m, 30_000.0);
    }

    #[test]
    fn compute_trends_building_easing_and_steady() {
        let prior = [
            sample_ride("2026-01-01", 190.0, 152.0, 1.25, 70.0),
            sample_ride("2026-01-02", 192.0, 151.0, 1.27, 72.0),
            sample_ride("2026-01-03", 188.0, 153.0, 1.23, 68.0),
        ];
        let building: Vec<_> = prior
            .iter()
            .cloned()
            .chain([
                sample_ride("2026-01-04", 210.0, 150.0, 1.40, 90.0),
                sample_ride("2026-01-05", 215.0, 149.0, 1.44, 95.0),
                sample_ride("2026-01-06", 218.0, 148.0, 1.47, 98.0),
            ])
            .collect();
        let summary = compute_trends(&building);
        assert_eq!(summary.direction, TrendDirection::Building);
        assert!(summary.headline.starts_with("Building"));

        let easing: Vec<_> = prior
            .iter()
            .cloned()
            .chain([
                sample_ride("2026-01-04", 170.0, 150.0, 1.13, 45.0),
                sample_ride("2026-01-05", 168.0, 151.0, 1.11, 42.0),
                sample_ride("2026-01-06", 165.0, 152.0, 1.09, 40.0),
            ])
            .collect();
        let easing_summary = compute_trends(&easing);
        assert_eq!(easing_summary.direction, TrendDirection::Easing);

        let steady = compute_trends(&[
            sample_ride("2026-01-01", 200.0, 150.0, 1.33, 80.0),
            sample_ride("2026-01-02", 201.0, 150.0, 1.34, 81.0),
            sample_ride("2026-01-03", 199.0, 151.0, 1.32, 79.0),
            sample_ride("2026-01-04", 200.0, 150.0, 1.33, 80.0),
        ]);
        assert_eq!(steady.direction, TrendDirection::Steady);
        assert!(steady.headline.contains("Steady"));
    }

    #[test]
    fn record_ride_caps_at_max_recent() {
        let mut coach = Coach::new();
        for index in 1..=MAX_RECENT_RIDES + 5 {
            coach.record_ride(RideLogEntry {
                date: format!("2026-01-{index:02}"),
                ..RideLogEntry::default()
            });
        }
        assert_eq!(coach.profile.recent_rides.len(), MAX_RECENT_RIDES);
        assert_eq!(
            coach.profile.recent_rides.first().map(|r| r.date.as_str()),
            Some("2026-01-06")
        );
        assert_eq!(
            coach.profile.recent_rides.last().map(|r| r.date.as_str()),
            Some("2026-01-25")
        );
    }

    #[test]
    fn recent_rides_round_trip_and_missing_field() {
        let dir = std::env::temp_dir().join(format!(
            "pp-coach-recent-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&dir).expect("dir");
        let path = dir.join("coach.toml");
        let entry = sample_ride("2026-11-28", 220.0, 145.0, 1.52, 95.0);
        let mut profile = CoachProfile::default();
        profile.recent_rides.push(entry.clone());
        profile.save(&path).expect("save");
        let loaded = CoachProfile::load(&path);
        assert_eq!(loaded.recent_rides, vec![entry]);

        fs::write(&path, "observed_max_hr_bpm = 175\n").expect("write");
        let legacy = CoachProfile::load(&path);
        assert!(legacy.recent_rides.is_empty());
        assert_eq!(legacy.observed_max_hr_bpm, Some(175));
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn estimate_tss_one_hour_at_ftp() {
        let tss = estimate_tss(3600.0, 200.0, 200).expect("tss");
        assert!((tss - 100.0).abs() < 0.1);
        assert!(estimate_tss(0.0, 200.0, 200).is_none());
        assert!(estimate_tss(3600.0, 0.0, 200).is_none());
    }

    #[test]
    fn w_prime_recovers_below_cp() {
        let cp = CriticalPower {
            cp_w: 200,
            w_prime_j: 20_000,
            estimated_from_curve: true,
        };
        let mut tracker = WPrimeTracker::new(cp.w_prime_j);
        tracker.tick(10.0, 300.0, cp);
        assert!(tracker.fraction() < 1.0);
        tracker.tick(60.0, 150.0, cp);
        assert!(tracker.fraction() > 0.0);
    }
}
