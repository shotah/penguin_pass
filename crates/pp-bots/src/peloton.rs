//! The field of riders, ticked with the player.

use pp_course::{Course, MAX_SPEED_MPS, acceleration_mps2};

use crate::config::{BotConfig, Limits, sanitize_power_scale};
use crate::draft::draft;
use crate::lane::{advance_lanes, separate};
use crate::rider::{
    Rider, Roster, build_cast, cadence_rpm, pedal_power, sanitize_mass, standing, surge_of,
};
use crate::types::{BotEvent, BotState, PlayerInput};
use pp_core::Rng;

/// Longest tick that is integrated, in seconds. A longer hitch is clamped.
const MAX_DT_S: f32 = 60.0;

/// Internal step, in seconds. Ticks are split so 30 Hz and 120 Hz agree.
const STEP_S: f32 = 1.0 / 120.0;

/// A pass is only announced when the two were this close, in metres, on
/// both sides of the crossing. A rider introduced far up the road does not
/// count as a pass.
const PASS_WINDOW_M: f64 = 60.0;

/// Seconds before the same pair can raise another pass event.
const PASS_COOLDOWN_S: f64 = 4.0;

/// The riders on the road for one ride.
///
/// Build one when the course loads. Call [`Self::tick`] once per frame with
/// the player's new odometer sample. [`Self::draft_factor`] is the number to
/// multiply the player's drag area by before the bike step. The same seed,
/// course, config, and player samples always produce the same riders.
#[derive(Debug)]
pub struct Peloton {
    course: Course,
    elapsed_s: f64,
    power_scale: f32,
    riders: Vec<Rider>,
    published: Vec<BotState>,
    prev_player_m: Option<f64>,
}

impl Peloton {
    /// Riders spread along `course`. `seed` fixes start phase and jitter only.
    ///
    /// The player is assumed to be on the start line. Cast members are spread
    /// around the lap by count.
    #[must_use]
    pub fn new(course: &Course, seed: u64, config: BotConfig) -> Self {
        let limits = Limits::from_config(config);
        let mut rng = Rng::new(seed);
        let mut roster = Roster::new();
        let length = course.length_m();
        let riders = build_cast(&mut roster, &mut rng, &limits, length);
        let mut peloton = Self {
            course: course.clone(),
            elapsed_s: 0.0,
            power_scale: limits.power_scale,
            riders,
            published: Vec::new(),
            prev_player_m: None,
        };
        for index in 0..peloton.riders.len() {
            let grade = grade_at(&peloton.course, peloton.riders[index].distance_m);
            let rider = &mut peloton.riders[index];
            rider.power_w = pedal_power(rider, 0.0, grade);
            rider.cadence_rpm =
                cadence_rpm(rider.power_w, rider.mass_kg, grade, rider.cadence_offset);
        }
        peloton.publish();
        peloton
    }

    /// Advance every rider by `dt_s` seconds.
    ///
    /// Zero, negative, and non-finite steps do nothing. A step longer than
    /// 60 s is clamped. The player's sample is where they are at the end of
    /// the step; inside the step their distance is walked back by
    /// `speed_mps * dt` so a long frame does not teleport them.
    pub fn tick(&mut self, dt_s: f32, player: &PlayerInput) -> Vec<BotEvent> {
        let dt = sanitize_dt(dt_s);
        if dt == 0.0 || self.riders.is_empty() {
            return Vec::new();
        }
        let player = sanitize_player(player);
        let n = substep_count(dt);
        let h = dt / n as f32;
        let speed = f64::from(player.speed_mps);
        let end = player.total_distance_m;
        let start = end - speed * f64::from(dt);
        for step in 0..n {
            let distance = start + speed * f64::from((step + 1) as f32 * h);
            let sample = PlayerInput {
                total_distance_m: distance,
                ..player
            };
            self.substep(h, &sample);
        }
        let events = self.pass_events(player.total_distance_m);
        self.publish();
        events
    }

    /// Riders in id order.
    #[must_use]
    pub fn riders(&self) -> &[BotState] {
        &self.published
    }

    /// Multiply the player's drag area by this.
    ///
    /// 1 means nobody ahead is close enough, or in a close enough slot, to
    /// shelter the player. The same rule the bots use on each other.
    #[must_use]
    pub fn draft_factor(&self, player: &PlayerInput) -> f32 {
        let player = sanitize_player(player);
        let mut best = 1.0_f32;
        for rider in &self.riders {
            let gap = rider.distance_m - player.total_distance_m;
            let offset = (rider.slot - player.slot).abs();
            best = best.min(draft(gap, offset));
        }
        best
    }

    /// The bot a short way up the road, and the gap in metres.
    #[must_use]
    pub fn nearest_ahead(&self, player: &PlayerInput) -> Option<(&BotState, f64)> {
        nearest(self.riders(), player, true)
    }

    /// The bot a short way down the road, and the gap in metres (positive).
    #[must_use]
    pub fn nearest_behind(&self, player: &PlayerInput) -> Option<(&BotState, f64)> {
        nearest(self.riders(), player, false)
    }

    /// Shift every rider's flat watts by `scale` without moving them or resetting ids.
    ///
    /// Uses the same sanitize and clamp as [`BotConfig::power_scale`]. Relative order and
    /// personalities are unchanged; climb bias and surge apply to the scaled flat watts.
    pub fn set_power_scale(&mut self, scale: f32) {
        let new_scale = sanitize_power_scale(scale);
        let ratio = new_scale / self.power_scale;
        if !ratio.is_finite() || (ratio - 1.0).abs() < f32::EPSILON {
            return;
        }
        self.power_scale = new_scale;
        for index in 0..self.riders.len() {
            let rider = &mut self.riders[index];
            rider.flat_wkg *= ratio;
            rider.pace_wkg = Some(rider.flat_wkg);
            let grade = grade_at(&self.course, rider.distance_m);
            rider.power_w = pedal_power(rider, self.elapsed_s, grade);
            rider.cadence_rpm =
                cadence_rpm(rider.power_w, rider.mass_kg, grade, rider.cadence_offset);
        }
        self.publish();
    }

    fn substep(&mut self, dt: f32, player: &PlayerInput) {
        self.elapsed_s += f64::from(dt);
        advance_lanes(&mut self.riders, player, dt);
        let mut powers = Vec::with_capacity(self.riders.len());
        let mut drafts = Vec::with_capacity(self.riders.len());
        for index in 0..self.riders.len() {
            let grade = grade_at(&self.course, self.riders[index].distance_m);
            powers.push(pedal_power(&self.riders[index], self.elapsed_s, grade));
            drafts.push(draft_for(index, &self.riders, player));
        }
        for index in 0..self.riders.len() {
            let grade = grade_at(&self.course, self.riders[index].distance_m);
            step_bike(
                &mut self.riders[index],
                dt,
                powers[index],
                drafts[index],
                grade,
            );
        }
        separate(&mut self.riders, player);
        for index in 0..self.riders.len() {
            let grade = grade_at(&self.course, self.riders[index].distance_m);
            let surge = surge_of(&self.riders[index], self.elapsed_s);
            let power = self.riders[index].power_w;
            let mass = self.riders[index].mass_kg;
            let offset = self.riders[index].cadence_offset;
            let phase = self.riders[index].stand_phase;
            self.riders[index].cadence_rpm = cadence_rpm(power, mass, grade, offset);
            self.riders[index].standing = standing(grade, surge, self.elapsed_s, phase);
        }
    }

    fn pass_events(&mut self, player_dist: f64) -> Vec<BotEvent> {
        let mut events = Vec::new();
        if let Some(prev_player) = self.prev_player_m {
            for rider in &mut self.riders {
                let before = prev_player - rider.prev_distance_m;
                let after = player_dist - rider.distance_m;
                let crossed = before * after < 0.0;
                let close = before.abs() < PASS_WINDOW_M && after.abs() < PASS_WINDOW_M;
                if crossed && close && self.elapsed_s >= rider.pass_ready_s {
                    if before < 0.0 {
                        events.push(BotEvent::Passed {
                            id: rider.id,
                            name: rider.name.clone(),
                        });
                    } else {
                        events.push(BotEvent::PassedBy {
                            id: rider.id,
                            name: rider.name.clone(),
                        });
                    }
                    rider.pass_ready_s = self.elapsed_s + PASS_COOLDOWN_S;
                }
            }
        }
        for rider in &mut self.riders {
            rider.prev_distance_m = rider.distance_m;
        }
        self.prev_player_m = Some(player_dist);
        events
    }

    fn publish(&mut self) {
        self.riders.sort_by_key(|rider| rider.id);
        self.published = self.riders.iter().map(snapshot).collect();
    }
}

fn snapshot(rider: &Rider) -> BotState {
    BotState {
        id: rider.id,
        name: rider.name.clone(),
        preset: rider.preset.clone(),
        kit: rider.kit.clone(),
        bike: rider.bike.clone(),
        total_distance_m: rider.distance_m,
        speed_mps: rider.speed_mps,
        power_w: rider.power_w,
        cadence_rpm: rider.cadence_rpm,
        slot: rider.slot,
        standing: rider.standing,
        pace_wkg: rider.pace_wkg,
    }
}

fn nearest<'a>(
    riders: &'a [BotState],
    player: &PlayerInput,
    ahead: bool,
) -> Option<(&'a BotState, f64)> {
    let origin = if player.total_distance_m.is_finite() {
        player.total_distance_m
    } else {
        0.0
    };
    riders
        .iter()
        .filter_map(|bot| {
            let gap = bot.total_distance_m - origin;
            let keep = if ahead { gap > 0.0 } else { gap < 0.0 };
            keep.then_some((bot, gap.abs()))
        })
        .min_by(|left, right| left.1.total_cmp(&right.1))
}

fn draft_for(index: usize, riders: &[Rider], player: &PlayerInput) -> f32 {
    let me = &riders[index];
    let mut best = 1.0_f32;
    for other in riders {
        if other.id == me.id {
            continue;
        }
        let gap = other.distance_m - me.distance_m;
        best = best.min(draft(gap, (other.slot - me.slot).abs()));
    }
    let gap = player.total_distance_m - me.distance_m;
    best.min(draft(gap, (player.slot - me.slot).abs()))
}

fn step_bike(rider: &mut Rider, dt: f32, power: f32, draft_cda: f32, grade: f32) {
    let mut profile = rider.profile;
    profile.cda_m2 *= draft_cda.max(0.0);
    let accel = acceleration_mps2(rider.speed_mps, power, grade, &profile);
    let mut speed = rider.speed_mps + accel * dt;
    if !speed.is_finite() {
        speed = rider.speed_mps.max(0.0);
    }
    speed = speed.clamp(0.0, MAX_SPEED_MPS);
    let distance = f64::from(speed) * f64::from(dt);
    rider.speed_mps = speed;
    if distance.is_finite() && distance > 0.0 {
        rider.distance_m += distance;
    }
    rider.power_w = power;
}

fn grade_at(course: &Course, distance_m: f64) -> f32 {
    if !distance_m.is_finite() || course.length_m() <= 0.0 {
        0.0
    } else {
        course.grade_pct_at(distance_m)
    }
}

fn sanitize_dt(dt_s: f32) -> f32 {
    if dt_s.is_finite() && dt_s > 0.0 {
        dt_s.min(MAX_DT_S)
    } else {
        0.0
    }
}

fn substep_count(dt: f32) -> u32 {
    let n = (f64::from(dt) / f64::from(STEP_S)).ceil();
    if n.is_finite() && n > 1.0 && n < 20_000.0 {
        n as u32
    } else {
        1
    }
}

fn sanitize_player(player: &PlayerInput) -> PlayerInput {
    PlayerInput {
        total_distance_m: if player.total_distance_m.is_finite() {
            player.total_distance_m
        } else {
            0.0
        },
        speed_mps: if player.speed_mps.is_finite() {
            player.speed_mps.max(0.0)
        } else {
            0.0
        },
        power_w: if player.power_w.is_finite() {
            player.power_w.max(0.0)
        } else {
            0.0
        },
        slot: if player.slot.is_finite() {
            player.slot.clamp(0.0, 8.0)
        } else {
            6.0
        },
        mass_kg: sanitize_mass(player.mass_kg),
    }
}
