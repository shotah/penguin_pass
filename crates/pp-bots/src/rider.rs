//! One rider's identity and the watts they choose to hold.

use pp_core::RiderProfile;

use crate::cast::{CAST, CastRow, PassManner, cast_preset};
use crate::config::Limits;
use pp_core::Rng;

/// Reference body mass when the player sample is missing, in kilograms.
const REFERENCE_MASS_KG: f32 = 75.0;

/// A rider the peloton integrates. Not part of the public snapshot.
#[derive(Debug, Clone)]
pub(crate) struct Rider {
    pub id: u32,
    pub name: String,
    pub preset: String,
    pub kit: String,
    pub bike: String,
    pub mass_kg: f32,
    pub profile: RiderProfile,
    pub distance_m: f64,
    pub speed_mps: f32,
    pub power_w: f32,
    pub cadence_rpm: f32,
    pub slot: f32,
    pub target_slot: f32,
    pub home_slot: f32,
    pub standing: bool,
    pub pace_wkg: Option<f32>,
    pub flat_wkg: f32,
    pub climb_bias: f32,
    pub surge: f32,
    pub pass: PassManner,
    pub period_s: f64,
    pub phase: f64,
    pub cadence_offset: f32,
    pub stand_phase: f64,
    pub prev_distance_m: f64,
    pub pass_ready_s: f64,
}

#[derive(Debug)]
pub(crate) struct Roster {
    pub next_id: u32,
}

impl Roster {
    pub fn new() -> Self {
        Self { next_id: 1 }
    }

    fn alloc_id(&mut self) -> u32 {
        let id = self.next_id;
        self.next_id = self.next_id.saturating_add(1);
        id
    }
}

pub(crate) fn build_cast(
    roster: &mut Roster,
    rng: &mut Rng,
    limits: &Limits,
    length_m: f64,
) -> Vec<Rider> {
    let n = usize::from(limits.count);
    if n == 0 {
        return Vec::new();
    }
    let lap = length_m.max(1.0);
    let mut riders = Vec::with_capacity(n);
    for (index, row) in CAST.iter().enumerate().take(n) {
        let frac = (index as f64 + 0.5) / n as f64;
        let mut distance = frac * lap;
        distance += rng.range(-12.0, 12.0);
        riders.push(make_from_row(
            roster,
            rng,
            index,
            row,
            distance,
            limits.all_riders,
            limits.power_scale,
        ));
    }
    riders
}

fn make_from_row(
    roster: &mut Roster,
    rng: &mut Rng,
    cast_index: usize,
    row: &CastRow,
    distance_m: f64,
    all_riders: bool,
    power_scale: f32,
) -> Rider {
    let id = roster.alloc_id();
    let mass = row.mass_kg;
    let flat_wkg = row.flat_wkg * power_scale;
    let period = 55.0 + f64::from(rng.index(5)) * 14.0;
    let home = row.home_slot;
    Rider {
        id,
        name: row.name.to_string(),
        preset: cast_preset(cast_index, row, all_riders).to_string(),
        kit: row.kit.to_string(),
        bike: row.bike.to_string(),
        mass_kg: mass,
        profile: profile_for(mass),
        distance_m,
        speed_mps: 0.0,
        power_w: 0.0,
        cadence_rpm: 80.0,
        slot: home,
        target_slot: home,
        home_slot: home,
        standing: false,
        pace_wkg: Some(flat_wkg),
        flat_wkg,
        climb_bias: row.climb_bias,
        surge: row.surge,
        pass: row.pass,
        period_s: period,
        phase: rng.range(0.0, std::f64::consts::TAU),
        cadence_offset: rng.range(-4.0, 4.0) as f32,
        stand_phase: rng.range(0.0, 32.0),
        prev_distance_m: distance_m,
        pass_ready_s: 0.0,
    }
}

fn profile_for(mass_kg: f32) -> RiderProfile {
    let mass = mass_kg.clamp(40.0, 120.0);
    RiderProfile {
        rider_mass_kg: mass,
        bike_mass_kg: 9.0,
        cda_m2: (0.32 + 0.0012 * (mass - REFERENCE_MASS_KG)).clamp(0.27, 0.40),
        crr: 0.004,
        ftp_w: 200,
    }
}

pub(crate) fn sanitize_mass(mass_kg: f32) -> f32 {
    if mass_kg.is_finite() && (30.0..=200.0).contains(&mass_kg) {
        mass_kg
    } else {
        REFERENCE_MASS_KG
    }
}

/// Cadence from power and grade. Steep road drops it.
pub(crate) fn cadence_rpm(power_w: f32, mass_kg: f32, grade_pct: f32, offset: f32) -> f32 {
    let mass = mass_kg.max(40.0);
    let wkg = if power_w.is_finite() {
        (power_w.max(0.0) / mass).clamp(0.0, 8.0)
    } else {
        0.0
    };
    let grade = if grade_pct.is_finite() {
        grade_pct.clamp(0.0, 12.0)
    } else {
        0.0
    };
    let base = 76.0 + wkg * 4.0 + offset;
    (base - grade * 1.7).clamp(55.0, 110.0)
}

/// A few seconds out of the saddle on a steep grade, or while the rider surges.
pub(crate) fn standing(grade_pct: f32, surge: f32, elapsed_s: f64, phase_s: f64) -> bool {
    if !elapsed_s.is_finite() {
        return false;
    }
    let cycle = (elapsed_s + phase_s).rem_euclid(32.0);
    let burst = cycle < 5.5;
    let grade = if grade_pct.is_finite() {
        grade_pct
    } else {
        0.0
    };
    let steep = grade >= 6.0;
    let surging = surge >= 0.55 && grade >= 2.0;
    burst && (steep || surging)
}

pub(crate) fn variation(elapsed_s: f64, period_s: f64, phase: f64, amp: f32) -> (f32, f32) {
    let period = if period_s.is_finite() && period_s > 1.0 {
        period_s
    } else {
        60.0
    };
    let angle = elapsed_s / period * std::f64::consts::TAU + phase;
    let sine = angle.sin() as f32;
    (1.0 + amp * sine, sine)
}

pub(crate) fn pedal_power(rider: &Rider, elapsed_s: f64, grade_pct: f32) -> f32 {
    let grade = if grade_pct.is_finite() {
        grade_pct
    } else {
        0.0
    };
    let uphill = (grade / 8.0).clamp(0.0, 1.0);
    let (wave, _) = variation(elapsed_s, rider.period_s, rider.phase, rider.surge);
    let base = rider.mass_kg * rider.flat_wkg * (1.0 + rider.climb_bias * uphill);
    let power = base * wave;
    if !power.is_finite() || power < 0.0 {
        0.0
    } else {
        power.min(900.0)
    }
}

pub(crate) fn surge_of(rider: &Rider, elapsed_s: f64) -> f32 {
    variation(elapsed_s, rider.period_s, rider.phase, rider.surge).1
}
