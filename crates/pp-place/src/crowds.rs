//! Deterministic roadside fan crowds: clip selection, cyclist tracking, and tempo.
//!
//! Crowd-group local coordinates use X east, Z north, and Y up. Each fan faces
//! **-Z** at `yaw_rad == 0`, with left on **-X**, right on **+X**, and soles at
//! `Y = 0`. Meshes are skinned glTF people whose body motion comes from
//! `Idle` / `Wave` / `Cheer` animation clips; head and torso yaw track the rider.

use std::f32::consts::{PI, TAU};

use pp_course::Course;
use pp_ground::Field;
use pp_theme::{Climate, Theme};

use crate::landmark_layout::is_below_water_table;
use crate::paving::PavingSurfaces;

/// Horizontal clearance outside authored river edges required for a fan spot, metres.
pub const FAN_RIVER_MARGIN_M: f32 = 1.5;

/// Minimum elevation above [`Field::water_table_y`] required for a fan spot, metres.
pub const FAN_WATER_TABLE_DRY_MARGIN_M: f32 = 0.35;

const BASELINE_EXCITEMENT: f32 = 0.12;
const AMBIENT_EXCITEMENT: f32 = 0.08;
const EXCITE_FAR_M: f32 = 46.0;
const EXCITE_NEAR_M: f32 = 15.0;
const TRACK_RANGE_M: f32 = 45.0;
const HEAD_YAW_LIMIT_RAD: f32 = 0.85;
const TORSO_YAW_LIMIT_RAD: f32 = 0.25;

const WAVE_ENTER_EXCITEMENT: f32 = 0.25;
const WAVE_LEAVE_EXCITEMENT: f32 = 0.18;
const CHEER_ENTER_EXCITEMENT: f32 = 0.62;
const CHEER_LEAVE_EXCITEMENT: f32 = 0.50;

/// Visual archetype of a roadside spectator (skinned glTF person).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum FanVariant {
    /// Blonde woman, side braid, red sweater, rings a cowbell.
    Alpine,
    /// Stocky man, moustache, cycling cap, polka-dot jersey.
    Jersey,
    /// Bearded man, beanie, daypack.
    Hiker,
    /// Woman in long yellow parka, bobble hat, mittens.
    Winter,
    /// Lanky ginger teenager in a hoodie, shouts through cupped hands.
    Casual,
    /// Slim man, glasses, vest, camera.
    Photographer,
    /// Grandmother, silver bun, cardigan, long skirt.
    Villager,
    /// Curly-haired child, jumping cheer.
    Kid,
    /// Woman in helmet, jersey and bib shorts.
    CyclistOffbike,
    /// Round-bellied man, flowered shirt, sun hat, sunglasses.
    Tourist,
    /// Tall man, long blond beard, patterned sweater.
    Nordic,
    /// Older man, straw hat, grey moustache, leather vest.
    DesertLocal,
    /// Woman with big curls in a sundress.
    SummerDress,
    /// Woman with visor, singlet, race number.
    SummerRunner,
    /// Woman with a ponytail, ringer tee, rolled jeans.
    CheerA,
}

impl FanVariant {
    /// Every fan variant in canonical order.
    pub const ALL: [Self; 15] = [
        Self::Alpine,
        Self::Jersey,
        Self::Hiker,
        Self::Winter,
        Self::Casual,
        Self::Photographer,
        Self::Villager,
        Self::Kid,
        Self::CyclistOffbike,
        Self::Tourist,
        Self::Nordic,
        Self::DesertLocal,
        Self::SummerDress,
        Self::SummerRunner,
        Self::CheerA,
    ];

    /// glTF manifest id for this fan variant.
    #[must_use]
    pub const fn manifest_id(self) -> &'static str {
        match self {
            Self::Alpine => "pp_fan_alpine",
            Self::Jersey => "pp_fan_jersey",
            Self::Hiker => "pp_fan_hiker",
            Self::Winter => "pp_fan_winter",
            Self::Casual => "pp_fan_casual",
            Self::Photographer => "pp_fan_photographer",
            Self::Villager => "pp_fan_villager",
            Self::Kid => "pp_fan_kid",
            Self::CyclistOffbike => "pp_fan_cyclist_offbike",
            Self::Tourist => "pp_fan_tourist",
            Self::Nordic => "pp_fan_nordic",
            Self::DesertLocal => "pp_fan_desert_local",
            Self::SummerDress => "pp_fan_summer_dress",
            Self::SummerRunner => "pp_fan_summer_runner",
            Self::CheerA => "pp_fan_cheer_a",
        }
    }

    /// Fan variants suited to a roadside climate band.
    #[must_use]
    pub const fn for_climate(climate: CrowdClimate) -> &'static [Self] {
        match climate {
            CrowdClimate::Cold => &[
                Self::Alpine,
                Self::Winter,
                Self::Nordic,
                Self::Villager,
                Self::Hiker,
                Self::Photographer,
                Self::CyclistOffbike,
                Self::Jersey,
            ],
            CrowdClimate::Temperate => &[
                Self::Jersey,
                Self::Hiker,
                Self::Casual,
                Self::Photographer,
                Self::Kid,
                Self::CyclistOffbike,
                Self::Tourist,
                Self::SummerDress,
                Self::SummerRunner,
                Self::Alpine,
                Self::CheerA,
            ],
            CrowdClimate::Hot => &[
                Self::DesertLocal,
                Self::SummerDress,
                Self::SummerRunner,
                Self::Tourist,
                Self::Jersey,
                Self::Casual,
                Self::Kid,
                Self::Photographer,
                Self::CyclistOffbike,
                Self::CheerA,
            ],
        }
    }
}

/// Roadside crowd climate inferred from world theme and elevation.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum CrowdClimate {
    /// High-alpine cold conditions.
    Cold,
    /// Mixed temperate roadside.
    Temperate,
    /// Hot desert summer roadside.
    Hot,
}

impl CrowdClimate {
    /// Maps [`Theme::climate`] and local elevation to a crowd climate band.
    #[must_use]
    pub fn for_theme(theme: &Theme, elevation_m: f32) -> Self {
        Self::for_climate_and_elevation(&theme.climate, elevation_m)
    }

    /// Maps a theme [`Climate`] and local elevation to a crowd climate band.
    ///
    /// A `"hot"` [`Climate::base`] is [`Self::Hot`]. Otherwise
    /// [`Climate::cold_above_m`] turns the band [`Self::Cold`] at or above
    /// that elevation. Every other case is [`Self::Temperate`].
    #[must_use]
    pub fn for_climate_and_elevation(climate: &Climate, elevation_m: f32) -> Self {
        if climate.base.eq_ignore_ascii_case("hot") {
            Self::Hot
        } else if climate
            .cold_above_m
            .is_some_and(|cold_above_m| elevation_m >= cold_above_m)
        {
            Self::Cold
        } else {
            Self::Temperate
        }
    }
}

/// Body animation clip for a skinned roadside fan.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum FanClip {
    /// Relaxed roadside idle loop.
    Idle,
    /// Waving as the rider approaches.
    Wave,
    /// Full cheer when the rider is near.
    Cheer,
}

impl FanClip {
    /// glTF / Godot animation name for this clip.
    #[must_use]
    pub const fn clip_name(self) -> &'static str {
        match self {
            Self::Idle => "Idle",
            Self::Wave => "Wave",
            Self::Cheer => "Cheer",
        }
    }
}

/// Static placement and personality parameters for one fan in a crowd group.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FanPlacement {
    /// Position X in crowd-group local meters.
    pub x: f32,
    /// Position Y in crowd-group local meters (soles on ground).
    pub y: f32,
    /// Position Z in crowd-group local meters.
    pub z: f32,
    /// Base facing yaw around **+Y** in radians (`0.0` faces **-Z**).
    pub base_yaw_rad: f32,
    /// Spectator mesh archetype.
    pub variant: FanVariant,
    /// Uniform height/scale multiplier (typically `0.93..1.07`).
    pub scale: f32,
    /// Animation phase offset in radians (`0..TAU`) so neighbors stay out of sync.
    pub phase_offset: f32,
}

/// Computed per-frame state for one roadside fan.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FanPose {
    /// Spectator mesh archetype.
    pub variant: FanVariant,
    /// Uniform height/scale multiplier.
    pub scale: f32,
    /// Position X in crowd-group local meters.
    pub x: f32,
    /// Position Y in crowd-group local meters (ground level).
    pub y: f32,
    /// Position Z in crowd-group local meters.
    pub z: f32,
    /// Root facing yaw around **+Y** in radians (`0.0` faces **-Z**).
    pub yaw_rad: f32,
    /// Head yaw around **+Y** in radians (positive turns left toward **-X**).
    pub head_yaw_rad: f32,
    /// Torso yaw around **+Y** in radians (positive turns left toward **-X**).
    pub torso_yaw_rad: f32,
    /// Active body animation clip.
    pub clip: FanClip,
    /// Per-fan animation tempo multiplier.
    pub tempo: f32,
    /// Normalized loop phase in `0..1` (spawn offset into the clip).
    pub phase: f32,
}

/// Whether a crowd spectator spot at world `(wx, wz)` with ground height
/// `ground_y` is clear of authored rivers and safely above any water table.
#[must_use]
pub fn fan_spot_is_dry(field: &Field, wx: f32, wz: f32, ground_y: f32) -> bool {
    !field.is_in_river(wx, wz, FAN_RIVER_MARGIN_M)
        && !is_below_water_table(field, ground_y, FAN_WATER_TABLE_DRY_MARGIN_M)
}

/// World-space `[wx, ground_y, wz]` for a clear, dry roadside spectator spot at
/// `dist` along `course`, offset `lateral` metres toward `side` (`-1.0` left,
/// `+1.0` right).
///
/// Returns `None` when the spot encroaches on the road, a branch road, steep
/// terrain, an authored river (within [`FAN_RIVER_MARGIN_M`]), or sits at or
/// below `water_table_y + FAN_WATER_TABLE_DRY_MARGIN_M`.
#[must_use]
#[allow(clippy::too_many_arguments)]
pub fn roadside_fan_spot(
    course: &Course,
    field: &Field,
    dist: f64,
    side: f32,
    lateral: f32,
    min_road_dist: f32,
    max_slope: f32,
    ground_y_at: impl FnOnce(f32, f32) -> f32,
) -> Option<[f32; 3]> {
    let pos = course.position_at(dist);
    let tan = course.tangent_at(dist);
    let tlen = tan[0].hypot(tan[2]);
    let (fx, fz) = if tlen > 1.0e-4 {
        (tan[0] / tlen, tan[2] / tlen)
    } else {
        (0.0, -1.0)
    };
    // Horizontal right = forward × +Y = (-fz, fx).
    let rx = -fz;
    let rz = fx;

    let wx = pos[0] + rx * side * lateral;
    let wz = pos[2] + rz * side * lateral;

    if field.road_segment_distance(wx, wz) < min_road_dist {
        return None;
    }
    if field.branch_road_distance(wx, wz) < 5.5 {
        return None;
    }
    if fan_ground_slope(field, wx, wz) > max_slope {
        return None;
    }

    let ground_y = ground_y_at(wx, wz);
    if !fan_spot_is_dry(field, wx, wz, ground_y) {
        return None;
    }
    Some([wx, ground_y, wz])
}

fn fan_ground_slope(field: &Field, wx: f32, wz: f32) -> f32 {
    const STEP_M: f32 = 0.8;
    let hx = (field.height(wx + STEP_M, wz) - field.height(wx - STEP_M, wz)) / (2.0 * STEP_M);
    let hz = (field.height(wx, wz + STEP_M) - field.height(wx, wz - STEP_M)) / (2.0 * STEP_M);
    (hx * hx + hz * hz).sqrt()
}

/// Deterministic roadside fan crowd simulation.
#[derive(Clone, Debug)]
pub struct Crowd {
    fans: Vec<FanState>,
    poses: Vec<FanPose>,
    time_s: f32,
}

#[derive(Clone, Debug)]
struct FanState {
    placement: FanPlacement,
    tempo: f32,
    excitement: f32,
    excite_reach_offset_m: f32,
    head_yaw_rad: f32,
    torso_yaw_rad: f32,
    clip: FanClip,
}

impl Crowd {
    /// Builds a crowd from placements with deterministic per-fan tempo variation
    /// and computes initial relaxed poses for frame 0.
    #[must_use]
    pub fn new(seed: u64, members: Vec<FanPlacement>) -> Self {
        let mut rng = Rng::new(seed);
        let mut fans = Vec::with_capacity(members.len());
        for raw in members {
            let placement = sanitize_placement(raw);
            let tempo = rng.range_f32(0.88, 1.16);
            let head_yaw_rad = placement.phase_offset.sin() * 0.14;
            let excite_reach_offset_m = rng.range_f32(-4.0, 4.0);
            fans.push(FanState {
                placement,
                tempo,
                excitement: BASELINE_EXCITEMENT,
                excite_reach_offset_m,
                head_yaw_rad,
                torso_yaw_rad: 0.0,
                clip: FanClip::Idle,
            });
        }
        let poses = Vec::with_capacity(fans.len());
        let mut crowd = Self {
            fans,
            poses,
            time_s: 0.0,
        };
        crowd.compute_poses();
        crowd
    }

    /// Advances the crowd by `dt_s` seconds (clamped to `[0.0, 0.25]`), updating
    /// excitement, cyclist tracking, clip selection, and poses.
    pub fn tick(&mut self, dt_s: f32, rider_local_xz: Option<(f32, f32)>) {
        let dt_s = if dt_s.is_finite() {
            dt_s.clamp(0.0, 0.25)
        } else {
            0.0
        };
        let rider = rider_local_xz.filter(|(rx, rz)| rx.is_finite() && rz.is_finite());

        if dt_s > 0.0 {
            self.time_s += dt_s;
            let time_s = self.time_s;
            let head_alpha = exp_blend(dt_s, 6.0);
            let torso_alpha = exp_blend(dt_s, 4.0);

            for fan in &mut self.fans {
                let target_excitement =
                    target_excitement_for(fan.placement, rider, fan.excite_reach_offset_m);
                let rate = if target_excitement > fan.excitement {
                    4.2
                } else {
                    1.35
                };
                let ex_alpha = exp_blend(dt_s, rate);
                fan.excitement = lerp(fan.excitement, target_excitement, ex_alpha);
                fan.clip = next_clip(fan.clip, fan.excitement);

                let (target_head_yaw, target_torso_yaw) =
                    target_tracking_yaw(fan.placement, time_s, rider);
                fan.head_yaw_rad = lerp(fan.head_yaw_rad, target_head_yaw, head_alpha);
                fan.torso_yaw_rad = lerp(fan.torso_yaw_rad, target_torso_yaw, torso_alpha);
            }
        }

        self.compute_poses();
    }

    /// Latest poses, updated on construction and each [`Self::tick`].
    #[must_use]
    pub fn poses(&self) -> &[FanPose] {
        &self.poses
    }

    /// Number of fans in this crowd.
    #[must_use]
    pub fn len(&self) -> usize {
        self.fans.len()
    }

    /// True when the crowd contains no fans.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.fans.is_empty()
    }

    /// Raises fans whose soles lie on recorded paving so they stand on the slab top.
    ///
    /// `origin` and `yaw` map crowd-group local coordinates to world space (same
    /// convention as [`crate::landmark_layout::child_world_xz`]). Only raises `y`;
    /// repeated calls are idempotent.
    pub fn seat_on_paving(&mut self, paving: &PavingSurfaces, origin: [f32; 3], yaw: f32) -> bool {
        let (sin_y, cos_y) = yaw.sin_cos();
        let mut changed = false;
        for fan in &mut self.fans {
            let p = &mut fan.placement;
            let wx = origin[0] + p.x * cos_y + p.z * sin_y;
            let wz = origin[2] - p.x * sin_y + p.z * cos_y;
            let sole_world_y = origin[1] + p.y;
            let Some(top) = paving.top_y([wx, sole_world_y, wz]) else {
                continue;
            };
            let target_y = top - origin[1];
            if target_y > p.y + 1.0e-4 {
                p.y = target_y;
                changed = true;
            }
        }
        if changed {
            self.compute_poses();
        }
        changed
    }

    fn compute_poses(&mut self) {
        self.poses.clear();
        for fan in &self.fans {
            self.poses.push(evaluate_pose(fan));
        }
    }
}

fn sanitize_placement(mut p: FanPlacement) -> FanPlacement {
    if !p.x.is_finite() {
        p.x = 0.0;
    }
    if !p.y.is_finite() {
        p.y = 0.0;
    }
    if !p.z.is_finite() {
        p.z = 0.0;
    }
    p.base_yaw_rad = if p.base_yaw_rad.is_finite() {
        wrap_angle(p.base_yaw_rad)
    } else {
        0.0
    };
    p.scale = if p.scale.is_finite() && p.scale > 0.0 {
        p.scale.clamp(0.5, 2.0)
    } else {
        1.0
    };
    p.phase_offset = if p.phase_offset.is_finite() {
        p.phase_offset.rem_euclid(TAU)
    } else {
        0.0
    };
    p
}

fn target_excitement_for(
    p: FanPlacement,
    rider: Option<(f32, f32)>,
    excite_reach_offset_m: f32,
) -> f32 {
    let Some((rx, rz)) = rider else {
        return AMBIENT_EXCITEMENT;
    };
    let dx = rx - p.x;
    let dz = rz - p.z;
    let dist = (dx * dx + dz * dz).sqrt();
    let dist = (dist - excite_reach_offset_m).max(0.0);
    if dist >= EXCITE_FAR_M {
        AMBIENT_EXCITEMENT
    } else if dist <= EXCITE_NEAR_M {
        1.0
    } else {
        let u = ((EXCITE_FAR_M - dist) / (EXCITE_FAR_M - EXCITE_NEAR_M)).clamp(0.0, 1.0);
        let smooth = u * u * (3.0 - 2.0 * u);
        AMBIENT_EXCITEMENT + (1.0 - AMBIENT_EXCITEMENT) * smooth
    }
}

fn target_tracking_yaw(p: FanPlacement, time_s: f32, rider: Option<(f32, f32)>) -> (f32, f32) {
    if let Some((rx, rz)) = rider {
        let dx = rx - p.x;
        let dz = rz - p.z;
        let dist_sq = dx * dx + dz * dz;
        if dist_sq < TRACK_RANGE_M * TRACK_RANGE_M && dist_sq > 1e-4 {
            // Forward is (-sin(yaw), -cos(yaw)); desired yaw toward (dx, dz) is (-dx).atan2(-dz).
            let desired_yaw = (-dx).atan2(-dz);
            let rel = wrap_angle(desired_yaw - p.base_yaw_rad);
            let head_yaw = rel.clamp(-HEAD_YAW_LIMIT_RAD, HEAD_YAW_LIMIT_RAD);
            let torso_yaw = (rel * 0.35).clamp(-TORSO_YAW_LIMIT_RAD, TORSO_YAW_LIMIT_RAD);
            return (head_yaw, torso_yaw);
        }
    }
    let ambient_head = (time_s * 0.65 + p.phase_offset).sin() * 0.14;
    (ambient_head, 0.0)
}

fn next_clip(current: FanClip, excitement: f32) -> FanClip {
    let ex = excitement.clamp(0.0, 1.0);
    match current {
        FanClip::Idle => {
            if ex >= CHEER_ENTER_EXCITEMENT {
                FanClip::Cheer
            } else if ex >= WAVE_ENTER_EXCITEMENT {
                FanClip::Wave
            } else {
                FanClip::Idle
            }
        }
        FanClip::Wave => {
            if ex >= CHEER_ENTER_EXCITEMENT {
                FanClip::Cheer
            } else if ex < WAVE_LEAVE_EXCITEMENT {
                FanClip::Idle
            } else {
                FanClip::Wave
            }
        }
        FanClip::Cheer => {
            if ex < CHEER_LEAVE_EXCITEMENT {
                if ex < WAVE_LEAVE_EXCITEMENT {
                    FanClip::Idle
                } else {
                    FanClip::Wave
                }
            } else {
                FanClip::Cheer
            }
        }
    }
}

fn evaluate_pose(fan: &FanState) -> FanPose {
    let p = fan.placement;
    let phase = p.phase_offset / TAU;
    FanPose {
        variant: p.variant,
        scale: p.scale,
        x: p.x,
        y: p.y,
        z: p.z,
        yaw_rad: p.base_yaw_rad,
        head_yaw_rad: fan.head_yaw_rad,
        torso_yaw_rad: fan.torso_yaw_rad,
        clip: fan.clip,
        tempo: fan.tempo,
        phase,
    }
}

fn exp_blend(dt_s: f32, rate: f32) -> f32 {
    (1.0 - (-rate * dt_s).exp()).clamp(0.0, 1.0)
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
#[path = "crowds_tests.rs"]
mod tests;
