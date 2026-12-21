//! Deterministic pasture animals: ground sampling, herd AI, and quadruped poses.
//!
//! Landmark-local coordinates use X east, Z north, and Y up. Each animal faces
//! **-Z** at `yaw_rad == 0`. Meshes use seven rigid parts (`Body`, `Head`, `Tail`,
//! `LegFL`, `LegFR`, `LegBL`, `LegBR`) with pitch on **+X** as described on
//! [`AnimalPose`].

use std::f32::consts::{FRAC_PI_2, PI, TAU};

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
            Self::CowHolstein | Self::CowBrown => 0.75,
            Self::Sheep => 0.95,
            Self::Pig => 0.85,
        }
    }

    /// Maximum turn rate in radians per second.
    #[must_use]
    pub const fn turn_rate_rps(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 1.5,
            Self::Sheep => 2.0,
            Self::Pig => 1.4,
        }
    }

    /// Stride length in meters for gait phase.
    #[must_use]
    pub const fn stride_length_m(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 1.15,
            Self::Sheep => 0.72,
            Self::Pig => 0.62,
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
    pub const fn graze_pitch_rad(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => -0.78,
            Self::Sheep => -0.82,
            Self::Pig => -0.58,
        }
    }

    /// Peak leg swing magnitude while walking.
    #[must_use]
    pub const fn leg_swing_rad(self) -> f32 {
        match self {
            Self::CowHolstein | Self::CowBrown => 0.34,
            Self::Sheep => 0.40,
            Self::Pig => 0.36,
        }
    }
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
    /// Vertical bob while walking.
    pub body_bob_m: f32,
    /// Lateral sway while walking.
    pub body_roll_rad: f32,
    /// Head pitch around **+X** (negative grazes down).
    pub head_pitch_rad: f32,
    /// Head yaw left/right around **+Y**.
    pub head_yaw_rad: f32,
    /// Tail yaw wag around **+Y**.
    pub tail_yaw_rad: f32,
    /// Tail pitch around **+X**.
    pub tail_pitch_rad: f32,
    /// Front-left leg pitch.
    pub leg_fl_pitch_rad: f32,
    /// Front-right leg pitch.
    pub leg_fr_pitch_rad: f32,
    /// Back-left leg pitch.
    pub leg_bl_pitch_rad: f32,
    /// Back-right leg pitch.
    pub leg_br_pitch_rad: f32,
}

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
    walk_phase_rad: f32,
    gait_blend: f32,
    head_pitch_rad: f32,
    head_yaw_rad: f32,
    tail_yaw_rad: f32,
    tail_pitch_rad: f32,
    leg_fl_pitch_rad: f32,
    leg_fr_pitch_rad: f32,
    leg_bl_pitch_rad: f32,
    leg_br_pitch_rad: f32,
    body_bob_m: f32,
    body_roll_rad: f32,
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
            let mut placed = false;
            for _ in 0..48 {
                let x = rng.range_f32(bounds.min_x + margin, bounds.max_x - margin);
                let z = rng.range_f32(bounds.min_z + margin, bounds.max_z - margin);
                if !bounds.contains(x, z, margin) || !patch.is_walkable(x, z) {
                    continue;
                }
                let mut clear = true;
                for other in &animals {
                    let dx = x - other.x;
                    let dz = z - other.z;
                    let need = species.radius_m() + other.species.radius_m() + 0.35;
                    if dx * dx + dz * dz < need * need {
                        clear = false;
                        break;
                    }
                }
                if !clear {
                    continue;
                }
                let activity = pick_activity(&mut rng);
                let mut state = AnimalState {
                    species,
                    scale: rng.range_f32(0.92, 1.08),
                    activity,
                    x,
                    z,
                    yaw_rad: rng.range_f32(-PI, PI),
                    activity_timer_s: rng.range_f32(1.0, 4.0),
                    target_x: x,
                    target_z: z,
                    walk_phase_rad: rng.range_f32(0.0, TAU),
                    gait_blend: if activity == AnimalActivity::Walking {
                        1.0
                    } else {
                        0.0
                    },
                    head_pitch_rad: if activity == AnimalActivity::Grazing {
                        species.graze_pitch_rad()
                    } else {
                        0.0
                    },
                    head_yaw_rad: 0.0,
                    tail_yaw_rad: 0.0,
                    tail_pitch_rad: 0.0,
                    leg_fl_pitch_rad: 0.0,
                    leg_fr_pitch_rad: 0.0,
                    leg_bl_pitch_rad: 0.0,
                    leg_br_pitch_rad: 0.0,
                    body_bob_m: 0.0,
                    body_roll_rad: 0.0,
                    look_phase_rad: rng.range_f32(0.0, TAU),
                };
                if state.activity == AnimalActivity::Walking {
                    pick_walk_target(&mut state, &mut rng, &bounds, &patch);
                }
                animals.push(state);
                placed = true;
                break;
            }
            if !placed {
                // Gracefully skip when the pen is fully blocked.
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
        let n = self.animals.len();
        for i in 0..n {
            self.animals[i].activity_timer_s -= dt_s;
            if self.animals[i].activity_timer_s <= 0.0 {
                transition_activity(
                    &mut self.animals[i],
                    &mut self.rng,
                    &self.bounds,
                    &self.patch,
                );
            }
            match self.animals[i].activity {
                AnimalActivity::Grazing => tick_grazing(&mut self.animals[i], self.time_s, dt_s),
                AnimalActivity::Idle => {
                    tick_idle(&mut self.animals[i], self.time_s, dt_s, rider_local_xz);
                }
                AnimalActivity::Walking => {
                    tick_walking(
                        &mut self.animals[i],
                        dt_s,
                        &self.bounds,
                        &self.patch,
                        &mut self.rng,
                    );
                }
            }
        }
        apply_separation(&mut self.animals, &self.bounds, &self.patch);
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

    fn compute_poses(&mut self) {
        self.poses.clear();
        for a in &self.animals {
            let y = self.patch.height(a.x, a.z);
            let (slope_pitch_rad, slope_roll_rad) =
                self.patch.slope_for_heading(a.x, a.z, a.yaw_rad, 0.75);
            self.poses.push(AnimalPose {
                species: a.species,
                scale: a.scale,
                activity: a.activity,
                x: a.x,
                y,
                z: a.z,
                yaw_rad: a.yaw_rad,
                slope_pitch_rad,
                slope_roll_rad,
                body_bob_m: a.body_bob_m,
                body_roll_rad: a.body_roll_rad,
                head_pitch_rad: a.head_pitch_rad,
                head_yaw_rad: a.head_yaw_rad,
                tail_yaw_rad: a.tail_yaw_rad,
                tail_pitch_rad: a.tail_pitch_rad,
                leg_fl_pitch_rad: a.leg_fl_pitch_rad,
                leg_fr_pitch_rad: a.leg_fr_pitch_rad,
                leg_bl_pitch_rad: a.leg_bl_pitch_rad,
                leg_br_pitch_rad: a.leg_br_pitch_rad,
            });
        }
    }
}

fn pick_activity(rng: &mut Rng) -> AnimalActivity {
    match rng.index(3) {
        0 => AnimalActivity::Grazing,
        1 => AnimalActivity::Idle,
        _ => AnimalActivity::Walking,
    }
}

fn transition_activity(
    a: &mut AnimalState,
    rng: &mut Rng,
    bounds: &PastureBounds,
    patch: &HeightPatch,
) {
    a.activity = pick_activity(rng);
    a.activity_timer_s = match a.activity {
        AnimalActivity::Grazing => rng.range_f32(4.0, 10.0),
        AnimalActivity::Idle => rng.range_f32(2.0, 6.0),
        AnimalActivity::Walking => rng.range_f32(3.0, 8.0),
    };
    if a.activity == AnimalActivity::Walking {
        pick_walk_target(a, rng, bounds, patch);
        a.gait_blend = 1.0;
    } else {
        a.gait_blend = 0.0;
    }
}

fn pick_walk_target(
    a: &mut AnimalState,
    rng: &mut Rng,
    bounds: &PastureBounds,
    patch: &HeightPatch,
) {
    let margin = a.species.radius_m() + 0.25;
    for _ in 0..32 {
        let tx = rng.range_f32(bounds.min_x + margin, bounds.max_x - margin);
        let tz = rng.range_f32(bounds.min_z + margin, bounds.max_z - margin);
        if bounds.contains(tx, tz, margin) && patch.is_walkable(tx, tz) {
            let dx = tx - a.x;
            let dz = tz - a.z;
            if dx * dx + dz * dz > 1.0 {
                a.target_x = tx;
                a.target_z = tz;
                return;
            }
        }
    }
    a.activity = AnimalActivity::Idle;
    a.activity_timer_s = rng.range_f32(2.0, 4.0);
    a.gait_blend = 0.0;
}

fn tick_grazing(a: &mut AnimalState, time_s: f32, dt_s: f32) {
    let target = a.species.graze_pitch_rad() + (time_s * 4.2).sin() * 0.06;
    a.head_pitch_rad = lerp(a.head_pitch_rad, target, dt_s * 5.0);
    a.head_yaw_rad = lerp(a.head_yaw_rad, 0.0, dt_s * 2.0);
    a.gait_blend = lerp(a.gait_blend, 0.0, dt_s * 6.0);
    damp_legs(a, dt_s);
    if (time_s * 0.37 + a.look_phase_rad).sin() > 0.92 {
        a.tail_yaw_rad = (time_s * 3.1).sin() * 0.25;
    } else {
        a.tail_yaw_rad = lerp(a.tail_yaw_rad, 0.0, dt_s * 4.0);
    }
    a.tail_pitch_rad = lerp(a.tail_pitch_rad, 0.05, dt_s * 2.0);
    a.body_bob_m = lerp(a.body_bob_m, 0.0, dt_s * 8.0);
    a.body_roll_rad = lerp(a.body_roll_rad, 0.0, dt_s * 8.0);
}

fn tick_idle(a: &mut AnimalState, time_s: f32, dt_s: f32, rider_local_xz: Option<(f32, f32)>) {
    let mut head_target_yaw = (time_s * 0.35 + a.look_phase_rad).sin() * 0.35;
    if let Some((rx, rz)) = rider_local_xz {
        let dx = rx - a.x;
        let dz = rz - a.z;
        let dist_sq = dx * dx + dz * dz;
        if dist_sq < 24.0 * 24.0 && dist_sq > 0.01 {
            // Forward is (-sin(yaw), -cos(yaw)); positive head_yaw turns left (-X).
            let to_rider = wrap_angle((-dx).atan2(-dz) - a.yaw_rad);
            head_target_yaw = to_rider.clamp(-0.55, 0.55);
        }
    }
    a.head_pitch_rad = lerp(a.head_pitch_rad, 0.05, dt_s * 4.0);
    a.head_yaw_rad = lerp(a.head_yaw_rad, head_target_yaw, dt_s * 3.0);
    a.gait_blend = lerp(a.gait_blend, 0.0, dt_s * 6.0);
    damp_legs(a, dt_s);
    a.tail_yaw_rad = lerp(a.tail_yaw_rad, 0.0, dt_s * 3.0);
    a.tail_pitch_rad = lerp(a.tail_pitch_rad, 0.0, dt_s * 3.0);
    a.body_bob_m = lerp(a.body_bob_m, 0.0, dt_s * 8.0);
    a.body_roll_rad = lerp(a.body_roll_rad, 0.0, dt_s * 8.0);
}

fn tick_walking(
    a: &mut AnimalState,
    dt_s: f32,
    bounds: &PastureBounds,
    patch: &HeightPatch,
    rng: &mut Rng,
) {
    let dx = a.target_x - a.x;
    let dz = a.target_z - a.z;
    let dist = (dx * dx + dz * dz).sqrt();
    if dist < 0.6 {
        a.activity = AnimalActivity::Grazing;
        a.activity_timer_s = rng.range_f32(4.0, 8.0);
        a.gait_blend = lerp(a.gait_blend, 0.0, dt_s * 8.0);
        damp_legs(a, dt_s);
        return;
    }
    // Forward is (-sin(yaw), -cos(yaw)), so desired yaw for (dx, dz) is (-dx).atan2(-dz).
    let desired_yaw = (-dx).atan2(-dz);
    let yaw_err = wrap_angle(desired_yaw - a.yaw_rad);
    let max_turn = a.species.turn_rate_rps() * dt_s;
    a.yaw_rad = wrap_angle(a.yaw_rad + yaw_err.clamp(-max_turn, max_turn));
    a.head_pitch_rad = lerp(a.head_pitch_rad, 0.02, dt_s * 6.0);
    a.head_yaw_rad = lerp(a.head_yaw_rad, yaw_err.clamp(-0.25, 0.25), dt_s * 4.0);
    a.gait_blend = lerp(a.gait_blend, 1.0, dt_s * 5.0);
    let forward_x = -a.yaw_rad.sin();
    let forward_z = -a.yaw_rad.cos();
    let align = forward_x * (dx / dist) + forward_z * (dz / dist);
    let mut step = 0.0_f32;
    if align > 0.55 {
        step = a.species.walk_speed_mps() * dt_s * align;
    } else if align > 0.0 {
        step = a.species.walk_speed_mps() * dt_s * align * 0.35;
    }
    let nx = a.x + forward_x * step;
    let nz = a.z + forward_z * step;
    let margin = a.species.radius_m();
    if step > 0.0 && bounds.contains(nx, nz, margin) && patch.is_walkable(nx, nz) {
        a.x = nx;
        a.z = nz;
        a.walk_phase_rad = (a.walk_phase_rad + step / a.species.stride_length_m() * TAU) % TAU;
        a.body_bob_m = a.walk_phase_rad.sin().abs() * 0.04;
        a.body_roll_rad = (a.walk_phase_rad * 2.0).sin() * 0.03;
    } else if !bounds.contains(nx, nz, margin) || !patch.is_walkable(nx, nz) {
        pick_walk_target(a, rng, bounds, patch);
        if a.activity != AnimalActivity::Walking {
            return;
        }
    }
    let swing = a.species.leg_swing_rad() * a.gait_blend;
    let phase = a.walk_phase_rad;
    a.leg_fl_pitch_rad = lerp(a.leg_fl_pitch_rad, phase.sin() * swing, dt_s * 10.0);
    a.leg_br_pitch_rad = lerp(
        a.leg_br_pitch_rad,
        (phase + FRAC_PI_2).sin() * swing,
        dt_s * 10.0,
    );
    a.leg_fr_pitch_rad = lerp(a.leg_fr_pitch_rad, (phase + PI).sin() * swing, dt_s * 10.0);
    a.leg_bl_pitch_rad = lerp(
        a.leg_bl_pitch_rad,
        (phase + FRAC_PI_2 + PI).sin() * swing,
        dt_s * 10.0,
    );
}

fn damp_legs(a: &mut AnimalState, dt_s: f32) {
    a.leg_fl_pitch_rad = lerp(a.leg_fl_pitch_rad, 0.0, dt_s * 10.0);
    a.leg_fr_pitch_rad = lerp(a.leg_fr_pitch_rad, 0.0, dt_s * 10.0);
    a.leg_bl_pitch_rad = lerp(a.leg_bl_pitch_rad, 0.0, dt_s * 10.0);
    a.leg_br_pitch_rad = lerp(a.leg_br_pitch_rad, 0.0, dt_s * 10.0);
}

fn apply_separation(animals: &mut [AnimalState], bounds: &PastureBounds, patch: &HeightPatch) {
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
                let strength = (need - dist) / need;
                push_x += (dx / dist) * strength * 0.15;
                push_z += (dz / dist) * strength * 0.15;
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

    fn index(&mut self, n: u32) -> u32 {
        if n == 0 {
            0
        } else {
            u32::try_from(self.next_u64() % u64::from(n)).unwrap_or(0)
        }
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
impl Herd {
    fn test_prepare_walk(&mut self, index: usize, target_x: f32, target_z: f32) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Walking;
        a.gait_blend = 1.0;
        a.target_x = target_x;
        a.target_z = target_z;
        a.activity_timer_s = 20.0;
    }

    fn test_prepare_idle(&mut self, index: usize, yaw_rad: f32) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Idle;
        a.yaw_rad = yaw_rad;
        a.head_yaw_rad = 0.0;
        a.activity_timer_s = 30.0;
    }

    fn test_position(&self, index: usize) -> (f32, f32) {
        let a = &self.animals[index];
        (a.x, a.z)
    }

    fn test_stop_walking(&mut self, index: usize) {
        let a = &mut self.animals[index];
        a.activity = AnimalActivity::Idle;
        a.gait_blend = 0.0;
    }

    fn test_reset_head_yaw(&mut self, index: usize) {
        self.animals[index].head_yaw_rad = 0.0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn demo_bounds() -> PastureBounds {
        PastureBounds {
            min_x: -12.0,
            max_x: 12.0,
            min_z: -12.0,
            max_z: 12.0,
            obstacles: vec![ObstacleDisc {
                x: 0.0,
                z: 0.0,
                radius_m: 1.5,
            }],
        }
    }

    fn demo_patch() -> HeightPatch {
        HeightPatch::sample(-12.0, -12.0, 1.0, 25, 25, |x, _z| {
            let road = x.abs() < 1.2;
            (0.02 * x, !road)
        })
    }

    fn species_mix() -> Vec<AnimalSpecies> {
        vec![
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowBrown,
            AnimalSpecies::Sheep,
            AnimalSpecies::Pig,
            AnimalSpecies::Sheep,
        ]
    }

    #[test]
    fn determinism_same_seed_matches() {
        let bounds = demo_bounds();
        let patch = demo_patch();
        let list = species_mix();
        let mut a = Herd::new(0xBEEF, &list, bounds.clone(), patch.clone());
        let mut b = Herd::new(0xBEEF, &list, bounds, patch);
        assert_eq!(a.poses(), b.poses());
        for _ in 0..40 {
            a.tick(0.1, None);
            b.tick(0.1, None);
        }
        assert_eq!(a.poses(), b.poses());
    }

    #[test]
    fn safety_bounds_obstacles_and_road() {
        let bounds = demo_bounds();
        let patch = demo_patch();
        let list = species_mix();
        let mut herd = Herd::new(99, &list, bounds.clone(), patch.clone());
        let margin = 0.05;
        let mut t = 0.0_f32;
        while t < 120.0 {
            herd.tick(0.1, Some((8.0, -4.0)));
            for pose in herd.poses() {
                assert!(
                    bounds.contains(pose.x, pose.z, pose.species.radius_m()),
                    "out of bounds at t={t}"
                );
                assert!(patch.is_walkable(pose.x, pose.z), "unwalkable at t={t}");
                for disc in &bounds.obstacles {
                    let dx = pose.x - disc.x;
                    let dz = pose.z - disc.z;
                    let need = disc.radius_m + margin;
                    assert!(dx * dx + dz * dz >= need * need, "inside obstacle at t={t}");
                }
                assert!(pose.y.is_finite());
            }
            t += 0.1;
        }
    }

    #[test]
    fn state_transitions_and_grazing_head_pitch() {
        let bounds = demo_bounds();
        let patch = demo_patch();
        let list = species_mix();
        let mut herd = Herd::new(42, &list, bounds, patch);
        let mut saw_grazing = false;
        let mut saw_idle = false;
        let mut saw_walking = false;
        let mut grazing_negative = false;
        for _ in 0..800 {
            herd.tick(0.1, None);
            for pose in herd.poses() {
                match pose.activity {
                    AnimalActivity::Grazing => {
                        saw_grazing = true;
                        if pose.head_pitch_rad < -0.3 {
                            grazing_negative = true;
                        }
                    }
                    AnimalActivity::Idle => saw_idle = true,
                    AnimalActivity::Walking => saw_walking = true,
                }
            }
        }
        assert!(saw_grazing && saw_idle && saw_walking);
        assert!(grazing_negative);
    }

    #[test]
    fn quadruped_gait_phase_and_damp() {
        let bounds = PastureBounds {
            min_x: -20.0,
            max_x: 20.0,
            min_z: -20.0,
            max_z: 20.0,
            obstacles: vec![],
        };
        let patch = HeightPatch::flat(-20.0, -20.0, 20.0, 20.0);
        let list = vec![AnimalSpecies::CowHolstein];
        let mut herd = Herd::new(7, &list, bounds, patch);
        let (sx, sz) = herd.test_position(0);
        let (tx, tz) = (sx + 8.0, sz - 10.0);
        let start_dist = ((tx - sx).powi(2) + (tz - sz).powi(2)).sqrt();
        herd.test_prepare_walk(0, tx, tz);
        let mut max_leg = 0.0_f32;
        let mut phases_differ = false;
        for _ in 0..50 {
            herd.tick(0.1, None);
            if let Some(p) = herd.poses().first() {
                max_leg = max_leg.max(p.leg_fl_pitch_rad.abs());
                max_leg = max_leg.max(p.leg_fr_pitch_rad.abs());
                let legs = [
                    p.leg_fl_pitch_rad,
                    p.leg_fr_pitch_rad,
                    p.leg_bl_pitch_rad,
                    p.leg_br_pitch_rad,
                ];
                if legs.iter().any(|v| v.abs() > 0.05) {
                    let same = legs[0].abs() - legs[2].abs();
                    if same.abs() > 0.02 {
                        phases_differ = true;
                    }
                }
            }
        }
        let (ex, ez) = herd.test_position(0);
        let end_dist = ((tx - ex).powi(2) + (tz - ez).powi(2)).sqrt();
        assert!(
            end_dist < start_dist - 1.5,
            "animal should walk toward target: start_dist={start_dist}, end_dist={end_dist}"
        );
        assert!(max_leg > 0.05);
        assert!(phases_differ);
        herd.test_stop_walking(0);
        for _ in 0..30 {
            herd.tick(0.1, None);
        }
        if let Some(p) = herd.poses().first() {
            assert!(p.leg_fl_pitch_rad.abs() < 0.08);
            assert!(p.leg_fr_pitch_rad.abs() < 0.08);
            assert!(p.leg_bl_pitch_rad.abs() < 0.08);
            assert!(p.leg_br_pitch_rad.abs() < 0.08);
        }
    }

    #[test]
    fn rider_awareness_head_yaw() {
        let bounds = PastureBounds {
            min_x: -15.0,
            max_x: 15.0,
            min_z: -15.0,
            max_z: 15.0,
            obstacles: vec![],
        };
        let patch = HeightPatch::flat(-15.0, -15.0, 15.0, 15.0);
        let list = vec![AnimalSpecies::Sheep];
        let mut herd = Herd::new(1, &list, bounds, patch);
        let (ax, az) = herd.test_position(0);
        herd.test_prepare_idle(0, 0.0);
        // Facing -Z: left is -X (positive head_yaw_rad), right is +X (negative head_yaw_rad).
        let rider_left = (ax - 6.0, az);
        for _ in 0..40 {
            herd.tick(0.1, Some(rider_left));
        }
        let yaw_left = herd.poses()[0].head_yaw_rad;
        herd.test_reset_head_yaw(0);
        let rider_right = (ax + 6.0, az);
        for _ in 0..40 {
            herd.tick(0.1, Some(rider_right));
        }
        let yaw_right = herd.poses()[0].head_yaw_rad;
        assert!(
            yaw_left > 0.15,
            "rider on left (-X) should produce positive head_yaw_rad, got {yaw_left}"
        );
        assert!(
            yaw_right < -0.15,
            "rider on right (+X) should produce negative head_yaw_rad, got {yaw_right}"
        );
    }

    #[test]
    fn height_patch_interp_and_slope_sign() {
        let patch = HeightPatch::sample(0.0, 0.0, 1.0, 3, 3, |x, z| (x + z, true));
        let h = patch.height(1.2, 0.4);
        assert!((h - 1.6).abs() < 0.01);

        // Uphill toward -Z: facing -Z (yaw = 0) should pitch nose up (+X rotation > 0).
        let patch_uphill_neg_z = HeightPatch::sample(-2.0, -2.0, 1.0, 5, 5, |_x, z| {
            let y = -0.15 * z;
            (y, true)
        });
        let (pitch, roll) = patch_uphill_neg_z.slope_for_heading(0.0, 0.0, 0.0, 1.0);
        assert!(
            pitch > 0.05,
            "uphill toward -Z should pitch nose up, got {pitch}"
        );
        assert!(roll.abs() < 1e-4, "flat side slope should have ~0 roll");

        // Higher on +X (right side when yaw = 0): roll around +Z must be positive (lifts +X up).
        let patch_right_up = HeightPatch::sample(-2.0, -2.0, 1.0, 5, 5, |x, _z| {
            let y = 0.2 * x;
            (y, true)
        });
        let (pitch_r, roll_r) = patch_right_up.slope_for_heading(0.0, 0.0, 0.0, 1.0);
        assert!(pitch_r.abs() < 1e-4);
        assert!(
            roll_r > 0.1,
            "higher terrain on animal's right (+X) should yield positive roll_z, got {roll_r}"
        );

        // Facing -X (yaw = +PI/2): right vector is (0, -1) = -Z, so uphill -Z is higher on right.
        let (pitch_rot, roll_rot) = patch_uphill_neg_z.slope_for_heading(0.0, 0.0, FRAC_PI_2, 1.0);
        assert!(pitch_rot.abs() < 1e-4);
        assert!(
            roll_rot > 0.05,
            "at yaw=+PI/2, higher terrain at -Z (right side) should yield positive roll_z, got {roll_rot}"
        );

        assert!(!patch.height(f32::NAN, 0.0).is_nan());
        let unwalk = HeightPatch::sample(0.0, 0.0, 1.0, 2, 2, |_, z| {
            if z > 0.5 { (0.0, false) } else { (0.0, true) }
        });
        assert!(!unwalk.is_walkable(0.0, 1.0));
        assert!(!unwalk.is_walkable(-1.0, 0.0));
        assert!(!unwalk.is_walkable(5.0, 0.0));
    }

    #[test]
    fn edge_cases_empty_and_dt_clamp() {
        let bounds = demo_bounds();
        let patch = demo_patch();
        let empty = Herd::new(0, &[], bounds.clone(), patch.clone());
        assert!(empty.is_empty());
        assert_eq!(empty.len(), 0);
        let blocked = HeightPatch::sample(-5.0, -5.0, 1.0, 3, 3, |_x, _z| (0.0, false));
        let skipped = Herd::new(0, &species_mix(), bounds.clone(), blocked);
        assert!(skipped.is_empty());
        let mut herd = Herd::new(11, &[AnimalSpecies::Pig], bounds, patch);
        herd.tick(0.0, None);
        herd.tick(-1.0, None);
        herd.tick(f32::NAN, None);
        for p in herd.poses() {
            assert!(p.x.is_finite() && p.y.is_finite() && p.z.is_finite());
        }
        herd.tick(5.0, None);
        for p in herd.poses() {
            assert!(p.x.is_finite() && p.y.is_finite() && p.z.is_finite());
        }
    }
}
