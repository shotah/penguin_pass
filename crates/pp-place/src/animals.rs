//! Deterministic pasture animals: ground sampling, herd AI, and quadruped poses.
//!
//! Landmark-local coordinates use X east, Z north, and Y up. Each animal faces
//! **-Z** at `yaw_rad == 0`. [`AnimalPose::bone_turns`] bends the shared
//! skeleton in [`crate::animal_rig`].

use std::f32::consts::{PI, TAU};

use crate::animal_rig::{AnimalRig, LegPose};

/// Species of four-legged pasture animal and their locomotion tuning.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AnimalSpecies {
    /// Black-and-white dairy cow.
    CowHolstein,
    /// Brown grazing cow.
    CowBrown,
    /// Wool sheep.
    Sheep,
    /// Pink farm pig.
    Pig,
}

impl AnimalSpecies {
    /// glTF manifest id for this species.
    #[must_use]
    pub const fn manifest_id(self) -> &'static str {
        match self {
            Self::CowHolstein => "pp_cow_holstein",
            Self::CowBrown => "pp_cow_brown",
            Self::Sheep => "pp_sheep",
            Self::Pig => "pp_pig",
        }
    }

    /// Typical ambling walk speed in meters per second.
    #[must_use]
    pub const fn walk_speed_mps(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 0.7,
            Self::Sheep => 0.8,
            Self::Pig => 0.7,
        }
    }

    /// Maximum turn rate in radians per second.
    #[must_use]
    pub const fn turn_rate_rps(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 1.0,
            Self::Sheep => 1.6,
            Self::Pig => 1.4,
        }
    }

    /// Ground covered by one full walk cycle, in meters.
    #[must_use]
    pub const fn stride_length_m(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 1.0,
            Self::Sheep => 0.62,
            Self::Pig => 0.5,
        }
    }

    /// Soft separation radius in meters.
    #[must_use]
    pub const fn radius_m(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 1.25,
            Self::Sheep => 0.72,
            Self::Pig => 0.70,
        }
    }

    /// Head pitch while grazing (negative dips the muzzle toward grass).
    #[must_use]
    pub fn graze_pitch_rad(self) -> f32 {
        AnimalRig::of(self).graze_pitch_rad()
    }

    /// Whether two animals keep to the same group.
    const fn kin(self, other: Self) -> bool {
        matches!(
            (self, other),
            (
                Self::CowHolstein | Self::CowBrown,
                Self::CowHolstein | Self::CowBrown
            ) | (Self::Sheep, Self::Sheep)
                | (Self::Pig, Self::Pig)
        )
    }

    const fn habits(self) -> Habits {
        match self {
            Self::CowHolstein | Self::CowBrown => Habits {
                lift_m: 0.085,
                bites_hz: 1.3,
                bite_rad: 0.07,
                swish_rad: 0.32,
                wag_rad: 0.0,
                restless_tail: 0.0,
                tail_lift_rad: -0.12,
                breath_hz: 0.4,
                roam_m: 7.0,
                herd_pull: 0.5,
            },
            Self::Sheep => Habits {
                lift_m: 0.06,
                bites_hz: 2.4,
                bite_rad: 0.06,
                swish_rad: 0.25,
                wag_rad: 0.3,
                restless_tail: 0.0,
                tail_lift_rad: -0.1,
                breath_hz: 0.6,
                roam_m: 6.0,
                herd_pull: 0.8,
            },
            Self::Pig => Habits {
                lift_m: 0.05,
                bites_hz: 2.8,
                bite_rad: 0.09,
                swish_rad: 0.15,
                wag_rad: 0.45,
                restless_tail: 0.6,
                tail_lift_rad: 0.0,
                breath_hz: 0.5,
                roam_m: 4.0,
                herd_pull: 0.6,
            },
        }
    }
}

/// How one kind of animal carries itself.
struct Habits {
    /// Hoof clearance mid-step.
    lift_m: f32,
    /// Bites or rooting pushes per second.
    bites_hz: f32,
    bite_rad: f32,
    /// Sideways swing of each tail joint in a swish.
    swish_rad: f32,
    /// Yaw wag of each tail joint.
    wag_rad: f32,
    /// How much the tail wags between swishes.
    restless_tail: f32,
    /// Tail pitch while swishing. Negative swings a hanging tail back.
    tail_lift_rad: f32,
    breath_hz: f32,
    /// Longest ordinary walk.
    roam_m: f32,
    /// Chance of walking back toward its own kind.
    herd_pull: f32,
}

/// Baked local ground heights and walkability on a regular XZ grid.
#[derive(Clone, Debug)]
pub struct HeightPatch {
    min_x_m: f32,
    min_z_m: f32,
    step_m: f32,
    cols: usize,
    rows: usize,
    heights_m: Vec<f32>,
    walkable: Vec<bool>,
}

impl HeightPatch {
    /// Builds a grid by sampling `(local_y_m, walkable)` at each cell center.
    #[must_use]
    pub fn sample(
        min_x_m: f32,
        min_z_m: f32,
        step_m: f32,
        cols: usize,
        rows: usize,
        mut f: impl FnMut(f32, f32) -> (f32, bool),
    ) -> Self {
        let step_m = if step_m.is_finite() && step_m > 0.0 {
            step_m
        } else {
            1.0
        };
        let cols = cols.max(1);
        let rows = rows.max(1);
        let count = cols * rows;
        let mut heights_m = Vec::with_capacity(count);
        let mut walkable = Vec::with_capacity(count);
        for j in 0..rows {
            for i in 0..cols {
                let x = min_x_m + i as f32 * step_m;
                let z = min_z_m + j as f32 * step_m;
                let (y, ok) = f(x, z);
                heights_m.push(if y.is_finite() { y } else { 0.0 });
                walkable.push(ok);
            }
        }
        Self {
            min_x_m,
            min_z_m,
            step_m,
            cols,
            rows,
            heights_m,
            walkable,
        }
    }

    /// Flat walkable patch between the given bounds at `local_y_m = 0`.
    #[must_use]
    pub fn flat(min_x_m: f32, min_z_m: f32, max_x_m: f32, max_z_m: f32) -> Self {
        let step_m = 1.0_f32;
        let span_x = (max_x_m - min_x_m).max(step_m);
        let span_z = (max_z_m - min_z_m).max(step_m);
        let cols = (span_x / step_m).ceil() as usize + 1;
        let rows = (span_z / step_m).ceil() as usize + 1;
        Self::sample(min_x_m, min_z_m, step_m, cols, rows, |_x, _z| (0.0, true))
    }

    /// Bilinear height in meters; coordinates clamp to the grid edges.
    #[must_use]
    pub fn height(&self, x_m: f32, z_m: f32) -> f32 {
        if self.heights_m.is_empty() {
            return 0.0;
        }
        let x_m = if x_m.is_finite() { x_m } else { self.min_x_m };
        let z_m = if z_m.is_finite() { z_m } else { self.min_z_m };
        let max_i = (self.cols - 1) as f32;
        let max_j = (self.rows - 1) as f32;
        let fx = ((x_m - self.min_x_m) / self.step_m).clamp(0.0, max_i);
        let fz = ((z_m - self.min_z_m) / self.step_m).clamp(0.0, max_j);
        let i0 = fx.floor() as usize;
        let j0 = fz.floor() as usize;
        let i1 = i0.min(self.cols - 1);
        let j1 = j0.min(self.rows - 1);
        let i2 = (i0 + 1).min(self.cols - 1);
        let j2 = (j0 + 1).min(self.rows - 1);
        let tx = fx - i0 as f32;
        let tz = fz - j0 as f32;
        let h00 = self.heights_m[j1 * self.cols + i1];
        let h10 = self.heights_m[j1 * self.cols + i2];
        let h01 = self.heights_m[j2 * self.cols + i1];
        let h11 = self.heights_m[j2 * self.cols + i2];
        let h0 = h00 + (h10 - h00) * tx;
        let h1 = h01 + (h11 - h01) * tx;
        let h = h0 + (h1 - h0) * tz;
        if h.is_finite() { h } else { 0.0 }
    }

    /// True only when `(x_m, z_m)` is inside the grid and all four enclosing
    /// grid corners are walkable.
    #[must_use]
    pub fn is_walkable(&self, x_m: f32, z_m: f32) -> bool {
        if self.walkable.is_empty() || !x_m.is_finite() || !z_m.is_finite() {
            return false;
        }
        let max_i = (self.cols - 1) as f32;
        let max_j = (self.rows - 1) as f32;
        let fx = (x_m - self.min_x_m) / self.step_m;
        let fz = (z_m - self.min_z_m) / self.step_m;
        if fx < 0.0 || fx > max_i || fz < 0.0 || fz > max_j {
            return false;
        }
        let i0 = fx.floor() as usize;
        let j0 = fz.floor() as usize;
        let i1 = (i0 + 1).min(self.cols - 1);
        let j1 = (j0 + 1).min(self.rows - 1);
        self.walkable[j0 * self.cols + i0]
            && self.walkable[j0 * self.cols + i1]
            && self.walkable[j1 * self.cols + i0]
            && self.walkable[j1 * self.cols + i1]
    }

    /// Terrain tilt under the animal: pitch around **+X** and roll around **+Z**.
    ///
    /// `yaw_rad` faces **-Z** at zero. Uphill along the facing direction yields
    /// positive `pitch_x_rad` (nose up).
    #[must_use]
    pub fn slope_for_heading(
        &self,
        x_m: f32,
        z_m: f32,
        yaw_rad: f32,
        sample_span_m: f32,
    ) -> (f32, f32) {
        let span = if sample_span_m.is_finite() {
            sample_span_m.clamp(0.25, 4.0)
        } else {
            0.75
        };
        let sin_y = yaw_rad.sin();
        let cos_y = yaw_rad.cos();
        let fx = -sin_y;
        let fz = -cos_y;
        let rx = cos_y;
        let rz = -sin_y;
        let h_fwd = self.height(x_m + fx * span, z_m + fz * span);
        let h_back = self.height(x_m - fx * span, z_m - fz * span);
        let h_right = self.height(x_m + rx * span, z_m + rz * span);
        let h_left = self.height(x_m - rx * span, z_m - rz * span);
        let pitch = ((h_fwd - h_back) / (2.0 * span)).atan();
        let roll = ((h_right - h_left) / (2.0 * span)).atan();
        (pitch.clamp(-0.45, 0.45), roll.clamp(-0.45, 0.45))
    }
}

/// Circular keep-out zone inside a pasture (fountain, pen post, etc.).
#[derive(Clone, Copy, Debug, PartialEq, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ObstacleDisc {
    /// Center X in landmark-local meters.
    pub x: f32,
    /// Center Z in landmark-local meters.
    pub z: f32,
    /// Radius in meters.
    pub radius_m: f32,
}

/// Axis-aligned pasture footprint plus obstacle discs.
#[derive(Clone, Debug, PartialEq)]
pub struct PastureBounds {
    /// Minimum X in meters.
    pub min_x: f32,
    /// Maximum X in meters.
    pub max_x: f32,
    /// Minimum Z in meters.
    pub min_z: f32,
    /// Maximum Z in meters.
    pub max_z: f32,
    /// Obstacles animals must not enter.
    pub obstacles: Vec<ObstacleDisc>,
}

impl PastureBounds {
    /// True when `(x, z)` lies inside the inset rectangle and clears every disc.
    #[must_use]
    pub fn contains(&self, x: f32, z: f32, margin_m: f32) -> bool {
        if !x.is_finite() || !z.is_finite() {
            return false;
        }
        let m = margin_m.max(0.0);
        if x < self.min_x + m || x > self.max_x - m || z < self.min_z + m || z > self.max_z - m {
            return false;
        }
        for disc in &self.obstacles {
            let dx = x - disc.x;
            let dz = z - disc.z;
            let need = disc.radius_m + m;
            if dx * dx + dz * dz < need * need {
                return false;
            }
        }
        true
    }
}

/// What the animal is doing this frame.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AnimalActivity {
    /// Head down, chewing in place.
    Grazing,
    /// Standing and looking around.
    Idle,
    /// Walking toward a pasture waypoint.
    Walking,
}

/// World pose and rig angles for one animal instance.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AnimalPose {
    /// Species mesh set.
    pub species: AnimalSpecies,
    /// Subtle size variation multiplier.
    pub scale: f32,
    /// High-level behaviour label.
    pub activity: AnimalActivity,
    /// Position X in meters (landmark-local).
    pub x: f32,
    /// Position Y in meters (hooves on ground).
    pub y: f32,
    /// Position Z in meters (landmark-local).
    pub z: f32,
    /// Y rotation; `0` faces **-Z**.
    pub yaw_rad: f32,
    /// Body pitch from terrain slope around **+X**.
    pub slope_pitch_rad: f32,
    /// Body roll from terrain slope around **+Z**.
    pub slope_roll_rad: f32,
    /// Vertical bob of the body. The legs bend to keep the hooves down.
    pub body_bob_m: f32,
    /// Forward lean of the body around **+X**.
    pub body_pitch_rad: f32,
    /// Lateral sway while walking.
    pub body_roll_rad: f32,
    /// Swell of the flanks with each breath, as a fraction of their size.
    pub breath: f32,
    /// How far the neck has reached for the grass, `0..=1`.
    pub graze: f32,
    /// Head pitch around **+X** (negative grazes down).
    pub head_pitch_rad: f32,
    /// Head yaw left/right around **+Y**.
    pub head_yaw_rad: f32,
    /// Head tilt around **+Z**.
    pub head_roll_rad: f32,
    /// Sideways chew of the jaw.
    pub chew_rad: f32,
    /// Backward flick of the left and right ear.
    pub ear_flick_rad: [f32; 2],
    /// Tail yaw wag around **+Y**, per tail joint.
    pub tail_yaw_rad: f32,
    /// Tail pitch around **+X**.
    pub tail_pitch_rad: f32,
    /// Sideways swing of each tail joint from root to tip.
    pub tail_swish_rad: [f32; 3],
    /// Front-left leg pitch.
    pub leg_fl_pitch_rad: f32,
    /// Front-right leg pitch.
    pub leg_fr_pitch_rad: f32,
    /// Back-left leg pitch.
    pub leg_bl_pitch_rad: f32,
    /// Back-right leg pitch.
    pub leg_br_pitch_rad: f32,
    /// Full bend of each leg: front left, front right, back left, back right.
    pub legs: [LegPose; 4],
}

/// Share of a walk cycle each hoof spends on the ground.
const STANCE: f32 = 0.62;
/// When each hoof lands in the cycle: back left, front left, back right, front right.
const FOOTFALL: [f32; 4] = [0.25, 0.75, 0.0, 0.5];

/// Deterministic herd simulation on a baked height patch.
#[derive(Clone, Debug)]
pub struct Herd {
    animals: Vec<AnimalState>,
    bounds: PastureBounds,
    patch: HeightPatch,
    poses: Vec<AnimalPose>,
    time_s: f32,
    rng: Rng,
}

#[derive(Clone, Debug)]
struct AnimalState {
    species: AnimalSpecies,
    scale: f32,
    activity: AnimalActivity,
    x: f32,
    z: f32,
    yaw_rad: f32,
    activity_timer_s: f32,
    target_x: f32,
    target_z: f32,
    /// Ambling to the next mouthful with the head still low.
    creeping: bool,
    speed_mps: f32,
    walk_phase: f32,
    gait_blend: f32,
    graze: f32,
    head_pitch_rad: f32,
    head_yaw_rad: f32,
    look_yaw_rad: f32,
    look_pitch_rad: f32,
    look_timer_s: f32,
    /// Lifts its head to watch a nearby rider.
    curious: bool,
    /// Seconds into the current tail swish; negative while waiting.
    swish_s: f32,
    /// Seconds into each ear's flick; negative while waiting.
    ear_s: [f32; 2],
    /// How far the left foreleg stands ahead of the right.
    stance_m: f32,
    look_phase_rad: f32,
}

impl Herd {
    /// Places animals inside walkable pasture cells with deterministic randomness.
    #[must_use]
    pub fn new(
        seed: u64,
        species_list: &[AnimalSpecies],
        bounds: PastureBounds,
        patch: HeightPatch,
    ) -> Self {
        let mut rng = Rng::new(seed);
        let mut animals: Vec<AnimalState> = Vec::with_capacity(species_list.len());
        for &species in species_list {
            let margin = species.radius_m() + 0.2;
            let mate = animals
                .iter()
                .rev()
                .find(|a| a.species.kin(species))
                .map(|a| (a.x, a.z, a.yaw_rad));
            for attempt in 0..48 {
                let mut x = rng.range_f32(bounds.min_x + margin, bounds.max_x - margin);
                let mut z = rng.range_f32(bounds.min_z + margin, bounds.max_z - margin);
                let mut yaw_rad = rng.range_f32(-PI, PI);
                // Herd mates start near each other and face roughly the same way.
                if let Some((mx, mz, myaw)) = mate
                    && attempt < 24
                {
                    let near = species.radius_m() * 2.0 + 0.5;
                    let (ox, oz) = offset(rng.range_f32(-PI, PI), rng.range_f32(near, near * 2.2));
                    (x, z) = (mx + ox, mz + oz);
                    yaw_rad = wrap_angle(myaw + rng.range_f32(-0.9, 0.9));
                }
                if !bounds.contains(x, z, margin) || !patch.is_walkable(x, z) {
                    continue;
                }
                let clear = animals.iter().all(|other| {
                    let need = species.radius_m() + other.species.radius_m() + 0.35;
                    (x - other.x).hypot(z - other.z) >= need
                });
                if !clear {
                    continue;
                }
                let activity = pick_activity(&mut rng, None);
                let grazing = activity == AnimalActivity::Grazing;
                let size = AnimalRig::of(species).size_m();
                let mut state = AnimalState {
                    species,
                    scale: rng.range_f32(0.92, 1.08),
                    activity,
                    x,
                    z,
                    yaw_rad,
                    activity_timer_s: activity_time(&mut rng, activity) * 0.6,
                    target_x: x,
                    target_z: z,
                    creeping: false,
                    speed_mps: 0.0,
                    walk_phase: rng.range_f32(0.0, 1.0),
                    gait_blend: 0.0,
                    graze: if grazing { 1.0 } else { 0.0 },
                    head_pitch_rad: if grazing {
                        species.graze_pitch_rad()
                    } else {
                        0.0
                    },
                    head_yaw_rad: 0.0,
                    look_yaw_rad: 0.0,
                    look_pitch_rad: 0.0,
                    look_timer_s: rng.range_f32(0.0, 3.0),
                    curious: rng.range_f32(0.0, 1.0) < 0.3,
                    swish_s: -rng.range_f32(0.5, 6.0),
                    ear_s: [-rng.range_f32(0.5, 5.0), -rng.range_f32(0.5, 5.0)],
                    stance_m: rng.range_f32(-0.14, 0.14) * size,
                    look_phase_rad: rng.range_f32(0.0, TAU),
                };
                if activity == AnimalActivity::Walking {
                    pick_walk_target(&mut state, mate, &mut rng, &bounds, &patch);
                }
                animals.push(state);
                break;
            }
        }
        let mut herd = Self {
            animals,
            bounds,
            patch,
            poses: Vec::new(),
            time_s: 0.0,
            rng,
        };
        herd.compute_poses();
        herd
    }

    /// Advances simulation by `dt_s` seconds (clamped to `[0, 0.25]`).
    pub fn tick(&mut self, dt_s: f32, rider_local_xz: Option<(f32, f32)>) {
        let dt_s = if dt_s.is_finite() {
            dt_s.clamp(0.0, 0.25)
        } else {
            0.0
        };
        if dt_s == 0.0 {
            self.compute_poses();
            return;
        }
        self.time_s += dt_s;
        for i in 0..self.animals.len() {
            self.animals[i].activity_timer_s -= dt_s;
            if self.animals[i].activity_timer_s <= 0.0 {
                let mate = self.mate_of(i);
                transition_activity(
                    &mut self.animals[i],
                    mate,
                    &mut self.rng,
                    &self.bounds,
                    &self.patch,
                );
            }
            let blocked = self.blocked_ahead(i);
            let a = &mut self.animals[i];
            let rider = rider_local_xz.map(|(rx, rz)| {
                let (dx, dz) = (rx - a.x, rz - a.z);
                // Forward is (-sin(yaw), -cos(yaw)); positive head_yaw turns left (-X).
                (dx.hypot(dz), wrap_angle((-dx).atan2(-dz) - a.yaw_rad))
            });
            let mut moved = 0.0;
            if a.activity == AnimalActivity::Walking {
                if blocked {
                    settle(a, AnimalActivity::Grazing, &mut self.rng);
                } else {
                    moved = tick_walking(a, dt_s, &self.bounds, &self.patch, &mut self.rng);
                }
            }
            if a.activity != AnimalActivity::Walking {
                a.speed_mps = 0.0;
                tick_standing(a, dt_s, rider, &mut self.rng);
            }
            tick_body(a, dt_s, moved, &mut self.rng);
        }
        apply_separation(&mut self.animals, dt_s, &self.bounds, &self.patch);
        self.compute_poses();
    }

    /// Latest poses, updated on construction and each [`Self::tick`].
    #[must_use]
    pub fn poses(&self) -> &[AnimalPose] {
        &self.poses
    }

    /// Number of animals in the herd.
    #[must_use]
    pub fn len(&self) -> usize {
        self.animals.len()
    }

    /// True when the herd has no animals.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.animals.is_empty()
    }

    /// Centre and heading of the others of this animal's kind.
    fn mate_of(&self, i: usize) -> Option<(f32, f32, f32)> {
        let me = &self.animals[i];
        let (mut x, mut z, mut n) = (0.0, 0.0, 0.0);
        for (j, o) in self.animals.iter().enumerate() {
            if j != i && o.species.kin(me.species) {
                x += o.x;
                z += o.z;
                n += 1.0;
            }
        }
        (n > 0.0).then(|| (x / n, z / n, me.yaw_rad))
    }

    /// True when another animal stands just ahead of a walker.
    fn blocked_ahead(&self, i: usize) -> bool {
        let me = &self.animals[i];
        if me.activity != AnimalActivity::Walking {
            return false;
        }
        let (fx, fz) = offset(me.yaw_rad, 1.0);
        self.animals.iter().enumerate().any(|(j, o)| {
            let (dx, dz) = (o.x - me.x, o.z - me.z);
            let dist = dx.hypot(dz);
            let need = me.species.radius_m() + o.species.radius_m() + 0.5;
            j != i && dist < need && (dx * fx + dz * fz) > 0.6 * dist
        })
    }

    fn compute_poses(&mut self) {
        self.poses.clear();
        for a in &self.animals {
            let y = self.patch.height(a.x, a.z);
            let (slope_pitch_rad, slope_roll_rad) =
                self.patch.slope_for_heading(a.x, a.z, a.yaw_rad, 0.75);
            self.poses
                .push(pose_of(a, self.time_s, y, slope_pitch_rad, slope_roll_rad));
        }
    }
}

fn pose_of(
    a: &AnimalState,
    time_s: f32,
    y: f32,
    slope_pitch_rad: f32,
    slope_roll_rad: f32,
) -> AnimalPose {
    let rig = AnimalRig::of(a.species);
    let habits = a.species.habits();
    let size = rig.size_m();
    let t = time_s + a.look_phase_rad * 10.0;
    let graze = ease(a.graze);
    let gait = ease(a.gait_blend);
    let cycle = a.walk_phase * TAU;

    let (dip, drop) = rig.graze_dip(graze);
    let body_pitch_rad = dip + 0.008 * gait * (2.0 * cycle).sin();
    let body_bob_m = -drop - gait * size * (0.025 + 0.008 * (2.0 * cycle).cos());
    let body_roll_rad = 0.018 * gait * cycle.sin();

    let stride = a.species.stride_length_m() * gait;
    let mut legs = [LegPose::default(); 4];
    for (i, leg) in legs.iter_mut().enumerate() {
        let [fwd, up, fold] = footfall((a.walk_phase - FOOTFALL[i]).rem_euclid(1.0));
        // Grazing animals set one foreleg forward.
        let lead = 0.12 * size * graze;
        let rest = match i {
            0 => a.stance_m * 0.6 + lead,
            1 => -a.stance_m * 0.4,
            2 => -a.stance_m * 0.6,
            _ => a.stance_m * 0.4,
        };
        let fold = fold * if i < 2 { 0.6 } else { 0.4 };
        let step = [
            rest * (1.0 - gait) + fwd * stride * STANCE,
            up * habits.lift_m * gait,
            fold * gait,
        ];
        *leg = rig.leg(i, step, body_pitch_rad, body_bob_m);
    }

    // A bite is a quick tug followed by a slower settle.
    let bite_u = (t * habits.bites_hz).fract();
    let bite = (bite_u * PI).sin().powi(3) * (0.6 + 0.4 * (t * 0.7).sin());
    let feeding = graze * (1.0 - gait * 0.7);
    let nod = 0.05 * gait * (1.0 - graze) * (2.0 * cycle + 0.8).sin();
    let head_pitch_rad =
        a.head_pitch_rad + habits.bite_rad * bite * feeding + nod - 0.08 * gait * (1.0 - graze);
    let chewing = if a.activity == AnimalActivity::Walking {
        0.0
    } else {
        1.0
    };
    let chew_rad = 0.07 * chewing * (t * TAU * 1.4).sin();

    let swish_env = burst(a.swish_s, 1.8);
    let mut tail_swish_rad = [0.0; 3];
    for (i, s) in tail_swish_rad.iter_mut().enumerate() {
        let lag = i as f32 * 0.9;
        let idle = 0.03 * (t * 1.1 - lag).sin() + 0.06 * gait * (cycle - lag).sin();
        *s = idle + habits.swish_rad * swish_env * (a.swish_s * 7.0 - lag).sin();
    }
    let wag = swish_env.max(habits.restless_tail * (0.5 + 0.5 * gait));
    let tail_yaw_rad = habits.wag_rad * wag * (t * 11.0).sin();
    let ear_flick_rad = a
        .ear_s
        .map(|s| 0.6 * burst(s, 0.45) * (0.7 + 0.3 * (s * 30.0).sin()));

    AnimalPose {
        species: a.species,
        scale: a.scale,
        activity: a.activity,
        x: a.x,
        y,
        z: a.z,
        yaw_rad: a.yaw_rad,
        slope_pitch_rad,
        slope_roll_rad,
        body_bob_m,
        body_pitch_rad,
        body_roll_rad,
        breath: 0.018 * (t * TAU * habits.breath_hz).sin(),
        graze,
        head_pitch_rad,
        head_yaw_rad: a.head_yaw_rad,
        head_roll_rad: 0.12 * a.head_yaw_rad + 0.05 * feeding * (t * 0.9).sin(),
        chew_rad,
        ear_flick_rad,
        tail_yaw_rad,
        tail_pitch_rad: habits.tail_lift_rad * swish_env.max(gait * 0.5),
        tail_swish_rad,
        leg_fl_pitch_rad: legs[0].hip_rad,
        leg_fr_pitch_rad: legs[1].hip_rad,
        leg_bl_pitch_rad: legs[2].hip_rad,
        leg_br_pitch_rad: legs[3].hip_rad,
        legs,
    }
}

/// Hoof travel in `-0.5..=0.5`, lift, and fold through one cycle from touchdown.
fn footfall(u: f32) -> [f32; 3] {
    if u < STANCE {
        [0.5 - u / STANCE, 0.0, 0.0]
    } else {
        let s = (u - STANCE) / (1.0 - STANCE);
        let arc = (s * PI).sin();
        [-0.5 + ease(s), arc, (s.sqrt() * PI).sin()]
    }
}

fn ease(u: f32) -> f32 {
    let u = u.clamp(0.0, 1.0);
    u * u * (3.0 - 2.0 * u)
}

/// Rises quickly and fades out over `len_s`.
fn burst(s: f32, len_s: f32) -> f32 {
    if s <= 0.0 || s >= len_s {
        return 0.0;
    }
    let u = s / len_s;
    ease(u * 5.0) * ease((1.0 - u) * 2.0)
}

/// Ground offset `dist_m` along heading `yaw_rad`.
fn offset(yaw_rad: f32, dist_m: f32) -> (f32, f32) {
    (-yaw_rad.sin() * dist_m, -yaw_rad.cos() * dist_m)
}

fn approach(v: f32, target: f32, step: f32) -> f32 {
    v + (target - v).clamp(-step, step)
}

fn pick_activity(rng: &mut Rng, after: Option<AnimalActivity>) -> AnimalActivity {
    let (graze, idle) = match after {
        None => (0.7, 0.15),
        Some(AnimalActivity::Grazing) => (0.25, 0.3),
        Some(AnimalActivity::Idle) => (0.55, 0.1),
        Some(AnimalActivity::Walking) => (0.8, 0.2),
    };
    let r = rng.range_f32(0.0, 1.0);
    if r < graze {
        AnimalActivity::Grazing
    } else if r < graze + idle {
        AnimalActivity::Idle
    } else {
        AnimalActivity::Walking
    }
}

fn activity_time(rng: &mut Rng, activity: AnimalActivity) -> f32 {
    match activity {
        AnimalActivity::Grazing => rng.range_f32(8.0, 20.0),
        AnimalActivity::Idle => rng.range_f32(4.0, 9.0),
        AnimalActivity::Walking => rng.range_f32(8.0, 14.0),
    }
}

fn settle(a: &mut AnimalState, activity: AnimalActivity, rng: &mut Rng) {
    a.activity = activity;
    a.activity_timer_s = activity_time(rng, activity);
    a.creeping = false;
    a.speed_mps = 0.0;
    a.look_timer_s = 0.0;
}

fn transition_activity(
    a: &mut AnimalState,
    mate: Option<(f32, f32, f32)>,
    rng: &mut Rng,
    bounds: &PastureBounds,
    patch: &HeightPatch,
) {
    let was_grazing = a.activity == AnimalActivity::Grazing;
    let next = pick_activity(rng, Some(a.activity));
    settle(a, next, rng);
    if next == AnimalActivity::Walking {
        a.creeping = was_grazing && rng.range_f32(0.0, 1.0) < 0.5;
        pick_walk_target(a, mate, rng, bounds, patch);
    }
}

fn pick_walk_target(
    a: &mut AnimalState,
    mate: Option<(f32, f32, f32)>,
    rng: &mut Rng,
    bounds: &PastureBounds,
    patch: &HeightPatch,
) {
    let margin = a.species.radius_m() + 0.25;
    let habits = a.species.habits();
    let size = AnimalRig::of(a.species).size_m();
    let mut heading = a.yaw_rad;
    if let Some((mx, mz, _)) = mate
        && !a.creeping
        && (mx - a.x).hypot(mz - a.z) > a.species.radius_m() * 5.0
        && rng.range_f32(0.0, 1.0) < habits.herd_pull
    {
        heading = (-(mx - a.x)).atan2(-(mz - a.z));
    }
    for attempt in 0..32 {
        let (tx, tz) = if attempt < 16 {
            // Prefer somewhere ahead, widening the search as tries fail.
            let spread = 0.5 + attempt as f32 * 0.18;
            let dist = if a.creeping {
                rng.range_f32(1.5, 3.0) * size.max(0.8)
            } else {
                rng.range_f32(2.5, habits.roam_m)
            };
            let (ox, oz) = offset(heading + rng.range_f32(-spread, spread), dist);
            (a.x + ox, a.z + oz)
        } else {
            a.creeping = false;
            (
                rng.range_f32(bounds.min_x + margin, bounds.max_x - margin),
                rng.range_f32(bounds.min_z + margin, bounds.max_z - margin),
            )
        };
        if bounds.contains(tx, tz, margin)
            && patch.is_walkable(tx, tz)
            && (tx - a.x).hypot(tz - a.z) > 1.0
        {
            a.target_x = tx;
            a.target_z = tz;
            return;
        }
    }
    settle(a, AnimalActivity::Idle, rng);
}

fn tick_standing(a: &mut AnimalState, dt_s: f32, rider: Option<(f32, f32)>, rng: &mut Rng) {
    a.look_timer_s -= dt_s;
    let grazing = a.activity == AnimalActivity::Grazing;
    if a.look_timer_s <= 0.0 {
        if grazing {
            a.look_yaw_rad = rng.range_f32(-0.3, 0.3);
            a.look_pitch_rad = 0.0;
            a.look_timer_s = rng.range_f32(1.5, 4.0);
        } else {
            a.look_yaw_rad = rng.range_f32(-0.8, 0.8);
            a.look_pitch_rad = rng.range_f32(-0.08, 0.12);
            a.look_timer_s = rng.range_f32(2.0, 5.0);
        }
    }
    let watch = rider.filter(|&(d, _)| {
        d > 0.1
            && ((!grazing && d < 24.0)
                || (a.curious && d < 10.0 && a.activity_timer_s % 12.0 < 4.0))
    });
    let down = grazing && watch.is_none();
    let (yaw, pitch, rate) = match watch {
        Some((_, to_rider)) => (to_rider.clamp(-0.9, 0.9), 0.08, 2.5),
        None if down => (a.look_yaw_rad, a.species.graze_pitch_rad(), 1.2),
        None => (a.look_yaw_rad, a.look_pitch_rad, 2.0),
    };
    carry_head(a, if down { 1.0 } else { 0.0 }, pitch, dt_s);
    a.head_yaw_rad = lerp(a.head_yaw_rad, yaw, dt_s * rate);
}

/// Lower or raise the neck over about a second and a half.
fn carry_head(a: &mut AnimalState, graze: f32, pitch: f32, dt_s: f32) {
    a.graze = approach(a.graze, graze, dt_s * 0.7);
    let full = a.species.graze_pitch_rad();
    let raised = if graze > 0.5 { 0.0 } else { pitch };
    let target = lerp(raised, full, ease(a.graze));
    a.head_pitch_rad = lerp(a.head_pitch_rad, target, dt_s * 6.0);
}

/// Returns the ground covered by the hooves this tick, turning included.
fn tick_walking(
    a: &mut AnimalState,
    dt_s: f32,
    bounds: &PastureBounds,
    patch: &HeightPatch,
    rng: &mut Rng,
) -> f32 {
    let dx = a.target_x - a.x;
    let dz = a.target_z - a.z;
    let dist = dx.hypot(dz);
    if dist < 0.5 {
        let next = if a.creeping {
            AnimalActivity::Grazing
        } else {
            pick_activity(rng, Some(AnimalActivity::Walking))
        };
        settle(a, next, rng);
        return 0.0;
    }
    // Forward is (-sin(yaw), -cos(yaw)), so desired yaw for (dx, dz) is (-dx).atan2(-dz).
    let yaw_err = wrap_angle((-dx).atan2(-dz) - a.yaw_rad);
    if a.creeping {
        carry_head(a, 0.85, 0.0, dt_s);
    } else {
        carry_head(a, 0.0, 0.0, dt_s);
    }
    a.head_yaw_rad = lerp(a.head_yaw_rad, yaw_err.clamp(-0.5, 0.5), dt_s * 3.0);
    if !a.creeping && a.graze > 0.5 {
        return 0.0; // Lift the head before setting off.
    }

    let rate = a.species.turn_rate_rps();
    let turned = (yaw_err * 2.5).clamp(-rate, rate) * dt_s;
    a.yaw_rad = wrap_angle(a.yaw_rad + turned);
    let cruise = a.species.walk_speed_mps() * if a.creeping { 0.5 } else { 1.0 };
    let align = ease((yaw_err.cos() - 0.2) / 0.7);
    let arrive = ((dist - 0.3) / 1.2).clamp(0.35, 1.0);
    a.speed_mps = approach(a.speed_mps, cruise * align * arrive, cruise * 1.2 * dt_s);

    let (forward_x, forward_z) = offset(a.yaw_rad, 1.0);
    let mut step = a.speed_mps * dt_s;
    let nx = a.x + forward_x * step;
    let nz = a.z + forward_z * step;
    let margin = a.species.radius_m();
    if bounds.contains(nx, nz, margin) && patch.is_walkable(nx, nz) {
        a.x = nx;
        a.z = nz;
    } else {
        step = 0.0;
        a.speed_mps = 0.0;
        a.creeping = false;
        pick_walk_target(a, None, rng, bounds, patch);
    }
    step.max(turned.abs() * a.species.radius_m() * 0.5)
}

fn tick_body(a: &mut AnimalState, dt_s: f32, moved: f32, rng: &mut Rng) {
    let stepping = moved > 0.02 * dt_s;
    let target = if stepping { 1.0 } else { 0.0 };
    a.gait_blend = approach(a.gait_blend, target, dt_s * 2.0);
    let stride = a.species.stride_length_m() * a.scale * ease(a.gait_blend).max(0.4);
    a.walk_phase = (a.walk_phase + moved / stride).fract();

    a.swish_s += dt_s;
    if a.swish_s > 1.8 {
        a.swish_s = -rng.range_f32(2.0, 8.0);
    }
    for s in &mut a.ear_s {
        *s += dt_s;
        if *s > 0.45 {
            *s = -rng.range_f32(1.5, 7.0);
        }
    }
}

fn apply_separation(
    animals: &mut [AnimalState],
    dt_s: f32,
    bounds: &PastureBounds,
    patch: &HeightPatch,
) {
    let n = animals.len();
    for i in 0..n {
        let mut push_x = 0.0_f32;
        let mut push_z = 0.0_f32;
        for j in 0..n {
            if i == j {
                continue;
            }
            let dx = animals[i].x - animals[j].x;
            let dz = animals[i].z - animals[j].z;
            let need = animals[i].species.radius_m() + animals[j].species.radius_m() + 0.35;
            let dist_sq = dx * dx + dz * dz;
            if dist_sq < need * need && dist_sq > 1e-6 {
                let dist = dist_sq.sqrt();
                let strength = (need - dist) / need * dt_s * 4.0;
                push_x += (dx / dist) * strength;
                push_z += (dz / dist) * strength;
            }
        }
        if push_x.abs() + push_z.abs() > 1e-6 {
            let margin = animals[i].species.radius_m();
            let nx = animals[i].x + push_x;
            let nz = animals[i].z + push_z;
            if bounds.contains(nx, nz, margin) && patch.is_walkable(nx, nz) {
                animals[i].x = nx;
                animals[i].z = nz;
            }
        }
    }
}

fn lerp(a: f32, b: f32, t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    a + (b - a) * t
}

fn wrap_angle(rad: f32) -> f32 {
    let mut a = rad % TAU;
    if a > PI {
        a -= TAU;
    } else if a < -PI {
        a += TAU;
    }
    a
}

#[derive(Clone, Debug)]
struct Rng {
    state: u64,
}

impl Rng {
    fn new(seed: u64) -> Self {
        let mut state = splitmix(seed);
        if state == 0 {
            state = 0xA5A5_A5A5_A5A5_A5A5;
        }
        Self { state }
    }

    fn unit(&mut self) -> f64 {
        let bits = self.next_u64() >> 11;
        (bits as f64) * (1.0 / ((1_u64 << 53) as f64))
    }

    fn range_f32(&mut self, lo: f32, hi: f32) -> f32 {
        if hi <= lo {
            lo
        } else {
            lo + (hi - lo) * self.unit() as f32
        }
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.state = x;
        x
    }
}

fn splitmix(seed: u64) -> u64 {
    let mut z = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

#[cfg(test)]
#[path = "animals_tests.rs"]
mod tests;
