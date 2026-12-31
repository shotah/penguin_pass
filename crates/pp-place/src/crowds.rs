//! Deterministic roadside fan crowds: cheering, waving, clapping, and cyclist tracking.
//!
//! Crowd-group local coordinates use X east, Z north, and Y up. Each fan faces
//! **-Z** at `yaw_rad == 0`, with left on **-X**, right on **+X**, and soles at
//! `Y = 0`. Meshes use seven articulated rigid parts (`Legs`, `Torso`, `Head`,
//! `UpperArmL`, `ForearmL`, `UpperArmR`, `ForearmR`) in a parent-child hierarchy
//! (`Root -> Legs`, `Root -> Torso -> (Head, UpperArmL -> ForearmL, UpperArmR -> ForearmR)`)
//! driven by the right-handed angles on [`FanPose`].

use std::f32::consts::{PI, TAU};

use pp_course::Course;
use pp_ground::Field;
use pp_theme::{Climate, Theme};

use crate::landmark_layout::is_below_water_table;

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
const HOP_THRESHOLD: f32 = 0.74;

/// Visual archetype of a roadside spectator and their held prop.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum FanVariant {
    /// Traditional alpine spectator holding a cowbell in the right hand.
    Alpine,
    /// Cycling-jersey fan waving a pennant flag in the right hand.
    Jersey,
    /// Empty-handed trail hiker cheering from the roadside.
    Hiker,
    /// Cold-weather fan holding a painted cheer sign in the right hand.
    Winter,
    /// Empty-handed casual spectator in a wide-brim sun hat.
    Casual,
    /// Roadside race photographer with a DSLR camera strapped on the chest.
    Photographer,
    /// Petite alpine villager in a burgundy cardigan, shawl, and midi skirt.
    Villager,
    /// Young spectator in a hoodie holding an oversized #1 foam hand.
    Kid,
    /// Off-bike club cyclist in a gilet and helmet holding a team bidon bottle.
    CyclistOffbike,
    /// Summer tourist in a bucket hat waving a wooden alpine ratchet noisemaker.
    Tourist,
    /// Nordic spectator with a red camp mug in the right hand.
    Nordic,
    /// Desert-local fan shaking a brass cowbell in the right hand.
    DesertLocal,
    /// Empty-handed fan in a light summer dress.
    SummerDress,
    /// Summer runner cheering with a sport bottle in the right hand.
    SummerRunner,
}

impl FanVariant {
    /// Every fan variant in canonical order.
    pub const ALL: [Self; 14] = [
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
        }
    }

    /// True when the fan carries a prop in their right hand (cowbell, flag, sign,
    /// foam hand, cycling bidon, wooden noisemaker, camp mug, or sport bottle).
    #[must_use]
    pub const fn has_right_prop(self) -> bool {
        matches!(
            self,
            Self::Alpine
                | Self::Jersey
                | Self::Winter
                | Self::Kid
                | Self::CyclistOffbike
                | Self::Tourist
                | Self::Nordic
                | Self::DesertLocal
                | Self::SummerRunner
        )
    }

    /// Picks a natural default cheering style for this variant from a deterministic roll.
    #[must_use]
    pub const fn default_style(self, roll: u32) -> CheerStyle {
        if matches!(self, Self::Photographer) {
            CheerStyle::TakePhoto
        } else if self.has_right_prop() {
            CheerStyle::WaveRightProp
        } else {
            match roll % 3 {
                0 => CheerStyle::WaveBoth,
                1 => CheerStyle::Clap,
                _ => CheerStyle::FistPump,
            }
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

/// Arm and torso cheering choreography for a spectator.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum CheerStyle {
    /// Both arms raised overhead, waving side-to-side.
    WaveBoth,
    /// Right arm raised overhead shaking a prop; left arm pumping at chest height.
    WaveRightProp,
    /// Both arms pitched forward, clapping rhythmically together.
    Clap,
    /// Alternating energetic upward fist pumps.
    FistPump,
    /// Both bent elbows framing a camera toward the passing cyclist, with a shutter nod.
    TakePhoto,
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
    /// Cheering choreography style.
    pub style: CheerStyle,
    /// Animation phase offset in radians (`0..TAU`) so neighbors stay out of sync.
    pub phase_offset: f32,
}

/// Computed per-frame rig pose for one roadside fan.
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
    /// Vertical hop offset above `y` in meters (`>= 0.0`).
    pub hop_y_m: f32,
    /// Legs pitch around **+X** in radians (subtle crouch / weight shift).
    pub legs_pitch_rad: f32,
    /// Torso pitch around **+X** in radians.
    pub torso_pitch_rad: f32,
    /// Torso yaw around **+Y** in radians (positive turns left toward **-X**).
    pub torso_yaw_rad: f32,
    /// Torso roll around **+Z** in radians.
    pub torso_roll_rad: f32,
    /// Head pitch around **+X** in radians.
    pub head_pitch_rad: f32,
    /// Head yaw around **+Y** in radians (positive turns left toward **-X**).
    pub head_yaw_rad: f32,
    /// Head roll around **+Z** in radians (expressive tilt).
    pub head_roll_rad: f32,
    /// Left upper-arm pitch around **+X** (positive swings forward `-Z` and up `+Y`).
    pub arm_l_pitch_rad: f32,
    /// Left upper-arm roll around **+Z** (negative abducts outward toward `-X`).
    pub arm_l_roll_rad: f32,
    /// Left upper-arm yaw around **+Y** (negative brings a forward arm inward toward `+X`).
    pub arm_l_yaw_rad: f32,
    /// Left forearm elbow flexion around **+X** (`>= 0.0` bends forward/up).
    pub forearm_l_pitch_rad: f32,
    /// Left forearm yaw around **+Y** (negative swings forward forearm inward toward `+X`).
    pub forearm_l_yaw_rad: f32,
    /// Right upper-arm pitch around **+X** (positive swings forward `-Z` and up `+Y`).
    pub arm_r_pitch_rad: f32,
    /// Right upper-arm roll around **+Z** (positive abducts outward toward `+X`).
    pub arm_r_roll_rad: f32,
    /// Right upper-arm yaw around **+Y** (positive brings a forward arm inward toward `-X`).
    pub arm_r_yaw_rad: f32,
    /// Right forearm elbow flexion around **+X** (`>= 0.0` bends forward/up).
    pub forearm_r_pitch_rad: f32,
    /// Right forearm yaw around **+Y** (positive swings forward forearm inward toward `-X`).
    pub forearm_r_yaw_rad: f32,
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
    hop_enthusiasm: f32,
    excite_reach_offset_m: f32,
    head_yaw_rad: f32,
    torso_yaw_rad: f32,
}

#[derive(Clone, Copy, Default)]
struct PoseChannels {
    torso_pitch_rad: f32,
    torso_roll_rad: f32,
    head_pitch_rad: f32,
    head_roll_rad: f32,
    legs_pitch_rad: f32,
    arm_l_pitch_rad: f32,
    arm_l_roll_rad: f32,
    arm_l_yaw_rad: f32,
    forearm_l_pitch_rad: f32,
    forearm_l_yaw_rad: f32,
    arm_r_pitch_rad: f32,
    arm_r_roll_rad: f32,
    arm_r_yaw_rad: f32,
    forearm_r_pitch_rad: f32,
    forearm_r_yaw_rad: f32,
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
            let hop_enthusiasm = if rng.unit() < 0.55 {
                rng.range_f32(0.7, 1.0)
            } else {
                rng.range_f32(0.0, 0.15)
            };
            let excite_reach_offset_m = rng.range_f32(-4.0, 4.0);
            fans.push(FanState {
                placement,
                tempo,
                excitement: BASELINE_EXCITEMENT,
                hop_enthusiasm,
                excite_reach_offset_m,
                head_yaw_rad,
                torso_yaw_rad: 0.0,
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
    /// excitement, cyclist tracking, and cheering poses.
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

    fn compute_poses(&mut self) {
        self.poses.clear();
        let time_s = self.time_s;
        for fan in &self.fans {
            self.poses.push(evaluate_pose(fan, time_s));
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

fn cheer_smooth(ex: f32) -> f32 {
    let cheer = ((ex - 0.14) / 0.86).clamp(0.0, 1.0);
    cheer * cheer * (3.0 - 2.0 * cheer)
}

fn idle_channels(phase: f32, offset: f32) -> PoseChannels {
    let breath = (phase * 1.4 + offset).sin();
    let sway = (phase * 0.85 + offset).sin();
    let head_sway = (phase * 0.7 + offset).sin();
    let arm_l_wiggle = (phase * 1.1 + offset).sin();
    let arm_r_wiggle = (phase * 1.15 + offset * 0.7).cos();
    let elbow_l = 0.30 + 0.08 * (phase * 0.9 + offset).sin().abs();
    let elbow_r = 0.32 + 0.10 * (phase * 0.95 + offset * 1.1).cos().abs();

    PoseChannels {
        torso_pitch_rad: 0.015 + breath * 0.018,
        torso_roll_rad: sway * 0.025,
        head_pitch_rad: breath * 0.02,
        head_roll_rad: head_sway * 0.04,
        legs_pitch_rad: sway * 0.012,
        arm_l_pitch_rad: 0.10 + 0.04 * arm_l_wiggle,
        arm_l_roll_rad: -0.10,
        arm_l_yaw_rad: 0.0,
        forearm_l_pitch_rad: elbow_l.clamp(0.30, 0.38),
        forearm_l_yaw_rad: 0.0,
        arm_r_pitch_rad: 0.14 + 0.04 * arm_r_wiggle,
        arm_r_roll_rad: 0.10,
        arm_r_yaw_rad: 0.0,
        forearm_r_pitch_rad: elbow_r.clamp(0.32, 0.42),
        forearm_r_yaw_rad: 0.0,
    }
}

fn active_channels(style: CheerStyle, phase: f32, offset: f32, ex: f32) -> PoseChannels {
    match style {
        CheerStyle::WaveBoth => {
            let wave_phase = phase * (4.2 + 1.6 * ex) + offset;
            let wave = wave_phase.sin();
            let follow = (wave_phase - 0.55).sin();
            let pitch_base = 2.05 + 0.30 * ex;
            let pitch_bob = 0.07 * (0.5 + 0.5 * ex);
            let wave_amp = 0.26 + wave * 0.24;
            let elbow = 0.42 + 0.36 * ex;
            PoseChannels {
                torso_pitch_rad: 0.04 + 0.05 * ex,
                torso_roll_rad: wave * 0.08,
                head_pitch_rad: 0.04 + 0.06 * ex,
                head_roll_rad: wave * 0.06,
                legs_pitch_rad: 0.0,
                arm_l_pitch_rad: pitch_base + wave * pitch_bob,
                arm_l_roll_rad: -wave_amp,
                arm_l_yaw_rad: 0.0,
                forearm_l_pitch_rad: (elbow + follow * 0.14).clamp(0.42, 0.78),
                forearm_l_yaw_rad: 0.0,
                arm_r_pitch_rad: pitch_base - wave * pitch_bob,
                arm_r_roll_rad: wave_amp,
                arm_r_yaw_rad: 0.0,
                forearm_r_pitch_rad: (elbow - follow * 0.14).clamp(0.42, 0.78),
                forearm_r_yaw_rad: 0.0,
            }
        }
        CheerStyle::WaveRightProp => {
            let shake_phase = phase * (6.2 + 2.4 * ex) + offset;
            let shake = shake_phase.sin();
            let shake_lag = (shake_phase - 0.35).sin();
            let pump = (shake_phase * 0.5).sin();
            let flick_pitch = shake * 0.32 + shake_lag * 0.12;
            let flick_yaw = shake_lag * 0.22;
            let elbow_r = 0.65 + 0.40 * ex;
            PoseChannels {
                torso_pitch_rad: 0.03 + 0.06 * ex,
                torso_roll_rad: -0.03 + pump * 0.06,
                head_pitch_rad: 0.04 + 0.05 * ex,
                head_roll_rad: shake * 0.04,
                legs_pitch_rad: 0.0,
                arm_l_pitch_rad: 0.48 + pump * 0.22 + 0.10 * ex,
                arm_l_roll_rad: -0.16 - 0.06 * ex,
                arm_l_yaw_rad: -0.05,
                forearm_l_pitch_rad: (1.18 + pump * 0.25).clamp(0.55, 1.55),
                forearm_l_yaw_rad: 0.0,
                arm_r_pitch_rad: 1.95 + 0.25 * ex + flick_pitch * 0.15,
                arm_r_roll_rad: 0.20 + shake_lag * 0.18,
                arm_r_yaw_rad: flick_yaw,
                forearm_r_pitch_rad: (elbow_r + flick_pitch).clamp(0.65, 1.05),
                forearm_r_yaw_rad: flick_yaw * 0.85,
            }
        }
        CheerStyle::Clap => {
            let clap_phase = phase * (6.8 + 2.6 * ex) + offset;
            let clap_sin = clap_phase.sin();
            let clap_open = (0.5 + 0.5 * clap_sin).powf(0.65);
            let arm_pitch = 0.52 + 0.12 * ex + clap_sin.abs() * 0.03;
            let elbow = 1.48 + 0.14 * ex;
            let yaw_mag = 0.46 - clap_open * 0.38;
            PoseChannels {
                torso_pitch_rad: 0.04 + 0.04 * ex + clap_sin * 0.025,
                torso_roll_rad: (clap_phase * 0.5).sin() * 0.03,
                head_pitch_rad: 0.02 + clap_sin * 0.035,
                head_roll_rad: clap_sin * 0.02,
                legs_pitch_rad: 0.0,
                arm_l_pitch_rad: arm_pitch,
                arm_l_roll_rad: -0.08 - clap_open * 0.06,
                arm_l_yaw_rad: -yaw_mag * 0.15,
                forearm_l_pitch_rad: elbow,
                forearm_l_yaw_rad: -yaw_mag,
                arm_r_pitch_rad: arm_pitch,
                arm_r_roll_rad: 0.08 + clap_open * 0.06,
                arm_r_yaw_rad: yaw_mag * 0.15,
                forearm_r_pitch_rad: elbow,
                forearm_r_yaw_rad: yaw_mag,
            }
        }
        CheerStyle::FistPump => {
            let pump_phase = phase * (4.8 + 2.2 * ex) + offset;
            let pump_l = 0.5 + 0.5 * pump_phase.sin();
            let pump_r = 0.5 + 0.5 * (pump_phase + PI * 0.85).sin();
            let arm_l_upper = 0.62 + (2.28 - 0.62) * pump_l;
            let arm_r_upper = 0.62 + (2.28 - 0.62) * pump_r;
            let elbow_l = 1.85 + (0.35 - 1.85) * pump_l;
            let elbow_r = 1.85 + (0.35 - 1.85) * pump_r;
            PoseChannels {
                torso_pitch_rad: 0.04 + 0.06 * ex,
                torso_roll_rad: pump_phase.sin() * (0.05 + 0.05 * ex),
                head_pitch_rad: 0.04 + 0.05 * ex + pump_phase.sin() * 0.03,
                head_roll_rad: (pump_phase * 0.5).sin() * 0.04,
                legs_pitch_rad: 0.0,
                arm_l_pitch_rad: arm_l_upper,
                arm_l_roll_rad: -0.14 - 0.10 * pump_l,
                arm_l_yaw_rad: -0.05 * (1.0 - pump_l),
                forearm_l_pitch_rad: elbow_l.max(0.35),
                forearm_l_yaw_rad: 0.0,
                arm_r_pitch_rad: arm_r_upper,
                arm_r_roll_rad: 0.14 + 0.10 * pump_r,
                arm_r_yaw_rad: 0.05 * (1.0 - pump_r),
                forearm_r_pitch_rad: elbow_r.max(0.35),
                forearm_r_yaw_rad: 0.0,
            }
        }
        CheerStyle::TakePhoto => {
            let nod_phase = phase * (5.4 + 2.0 * ex) + offset;
            let nod = nod_phase.sin();
            let inward = 0.12 + 0.06 * ex;
            PoseChannels {
                torso_pitch_rad: -0.05 - 0.02 * ex,
                torso_roll_rad: nod * 0.02,
                head_pitch_rad: 0.06 + nod * (0.05 + 0.06 * ex),
                head_roll_rad: nod * 0.03,
                legs_pitch_rad: 0.02 * nod.max(0.0),
                arm_l_pitch_rad: 0.88 + 0.06 * ex,
                arm_l_roll_rad: -inward,
                arm_l_yaw_rad: -0.10,
                forearm_l_pitch_rad: 1.62,
                forearm_l_yaw_rad: -0.38,
                arm_r_pitch_rad: 0.88 + 0.06 * ex,
                arm_r_roll_rad: inward,
                arm_r_yaw_rad: 0.10,
                forearm_r_pitch_rad: 1.62,
                forearm_r_yaw_rad: 0.38,
            }
        }
    }
}

fn blend_channels(idle: PoseChannels, active: PoseChannels, cheer_s: f32) -> PoseChannels {
    PoseChannels {
        torso_pitch_rad: lerp(idle.torso_pitch_rad, active.torso_pitch_rad, cheer_s),
        torso_roll_rad: lerp(idle.torso_roll_rad, active.torso_roll_rad, cheer_s),
        head_pitch_rad: lerp(idle.head_pitch_rad, active.head_pitch_rad, cheer_s),
        head_roll_rad: lerp(idle.head_roll_rad, active.head_roll_rad, cheer_s),
        legs_pitch_rad: lerp(idle.legs_pitch_rad, active.legs_pitch_rad, cheer_s),
        arm_l_pitch_rad: lerp(idle.arm_l_pitch_rad, active.arm_l_pitch_rad, cheer_s),
        arm_l_roll_rad: lerp(idle.arm_l_roll_rad, active.arm_l_roll_rad, cheer_s),
        arm_l_yaw_rad: lerp(idle.arm_l_yaw_rad, active.arm_l_yaw_rad, cheer_s),
        forearm_l_pitch_rad: lerp(
            idle.forearm_l_pitch_rad,
            active.forearm_l_pitch_rad,
            cheer_s,
        ),
        forearm_l_yaw_rad: lerp(idle.forearm_l_yaw_rad, active.forearm_l_yaw_rad, cheer_s),
        arm_r_pitch_rad: lerp(idle.arm_r_pitch_rad, active.arm_r_pitch_rad, cheer_s),
        arm_r_roll_rad: lerp(idle.arm_r_roll_rad, active.arm_r_roll_rad, cheer_s),
        arm_r_yaw_rad: lerp(idle.arm_r_yaw_rad, active.arm_r_yaw_rad, cheer_s),
        forearm_r_pitch_rad: lerp(
            idle.forearm_r_pitch_rad,
            active.forearm_r_pitch_rad,
            cheer_s,
        ),
        forearm_r_yaw_rad: lerp(idle.forearm_r_yaw_rad, active.forearm_r_yaw_rad, cheer_s),
    }
}

fn soften_elbows(ch: &mut PoseChannels) {
    ch.forearm_l_pitch_rad = ch.forearm_l_pitch_rad.clamp(0.15, 2.2);
    ch.forearm_r_pitch_rad = ch.forearm_r_pitch_rad.clamp(0.15, 2.2);
}

fn evaluate_pose(fan: &FanState, time_s: f32) -> FanPose {
    let p = fan.placement;
    let ex = fan.excitement.clamp(0.0, 1.0);
    let cheer_s = cheer_smooth(ex);
    let phase = time_s * fan.tempo;
    let offset = p.phase_offset;

    let idle = idle_channels(phase, offset);
    let active = active_channels(p.style, phase, offset, ex);
    let mut ch = blend_channels(idle, active, cheer_s);
    soften_elbows(&mut ch);

    let hop_hype = if ex > HOP_THRESHOLD {
        ((ex - HOP_THRESHOLD) / (1.0 - HOP_THRESHOLD)).clamp(0.0, 1.0) * fan.hop_enthusiasm
    } else {
        0.0
    };
    let hop_scale = if p.style == CheerStyle::TakePhoto {
        hop_hype * 0.12
    } else {
        hop_hype
    };

    let hop_phase = phase * 5.6 + offset * 1.3;
    let hop_sin = hop_phase.sin();
    let hop_up = hop_sin.max(0.0);
    let hop_curve = hop_up * hop_up * hop_up;
    let hop_y_m = (hop_curve * 0.11 * hop_scale).min(0.11);

    let anticip = (hop_phase - 0.35).sin().max(0.0) * hop_scale * 0.08;
    ch.legs_pitch_rad += anticip;

    FanPose {
        variant: p.variant,
        scale: p.scale,
        x: p.x,
        y: p.y,
        z: p.z,
        yaw_rad: p.base_yaw_rad,
        hop_y_m: hop_y_m.max(0.0),
        legs_pitch_rad: ch.legs_pitch_rad,
        torso_pitch_rad: ch.torso_pitch_rad,
        torso_yaw_rad: fan.torso_yaw_rad,
        torso_roll_rad: ch.torso_roll_rad,
        head_pitch_rad: ch.head_pitch_rad,
        head_yaw_rad: fan.head_yaw_rad,
        head_roll_rad: ch.head_roll_rad,
        arm_l_pitch_rad: ch.arm_l_pitch_rad,
        arm_l_roll_rad: ch.arm_l_roll_rad,
        arm_l_yaw_rad: ch.arm_l_yaw_rad,
        forearm_l_pitch_rad: ch.forearm_l_pitch_rad,
        forearm_l_yaw_rad: ch.forearm_l_yaw_rad,
        arm_r_pitch_rad: ch.arm_r_pitch_rad,
        arm_r_roll_rad: ch.arm_r_roll_rad,
        arm_r_yaw_rad: ch.arm_r_yaw_rad,
        forearm_r_pitch_rad: ch.forearm_r_pitch_rad,
        forearm_r_yaw_rad: ch.forearm_r_yaw_rad,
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
