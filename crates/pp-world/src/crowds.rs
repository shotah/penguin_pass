//! Deterministic roadside fan crowds: cheering, waving, clapping, and cyclist tracking.
//!
//! Crowd-group local coordinates use X east, Z north, and Y up. Each fan faces
//! **-Z** at `yaw_rad == 0`, with left on **-X**, right on **+X**, and soles at
//! `Y = 0`. Meshes use five rigid parts (`Legs`, `Torso`, `Head`, `ArmL`, `ArmR`)
//! driven by the right-handed angles on [`FanPose`].

use std::f32::consts::{PI, TAU};

const BASELINE_EXCITEMENT: f32 = 0.45;
const AMBIENT_EXCITEMENT: f32 = 0.40;
const EXCITE_FAR_M: f32 = 55.0;
const EXCITE_NEAR_M: f32 = 22.0;
const TRACK_RANGE_M: f32 = 45.0;
const HEAD_YAW_LIMIT_RAD: f32 = 0.85;
const TORSO_YAW_LIMIT_RAD: f32 = 0.25;
const HOP_THRESHOLD: f32 = 0.65;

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
}

impl FanVariant {
    /// Every fan variant in canonical order.
    pub const ALL: [Self; 10] = [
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
        }
    }

    /// True when the fan carries a prop in their right hand (cowbell, flag, sign,
    /// foam hand, cycling bidon, or wooden noisemaker).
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
        )
    }

    /// Picks a natural default cheering style for this variant from a deterministic roll.
    #[must_use]
    pub const fn default_style(self, roll: u32) -> CheerStyle {
        if self.has_right_prop() {
            CheerStyle::WaveRightProp
        } else {
            match roll % 3 {
                0 => CheerStyle::WaveBoth,
                1 => CheerStyle::Clap,
                _ => CheerStyle::FistPump,
            }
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
    /// Left arm pitch around **+X** (positive swings forward `-Z` and up `+Y`).
    pub arm_l_pitch_rad: f32,
    /// Left arm roll around **+Z** (negative abducts outward toward `-X`).
    pub arm_l_roll_rad: f32,
    /// Left arm yaw around **+Y** (negative brings a forward arm inward toward `+X`).
    pub arm_l_yaw_rad: f32,
    /// Right arm pitch around **+X** (positive swings forward `-Z` and up `+Y`).
    pub arm_r_pitch_rad: f32,
    /// Right arm roll around **+Z** (positive abducts outward toward `+X`).
    pub arm_r_roll_rad: f32,
    /// Right arm yaw around **+Y** (positive brings a forward arm inward toward `-X`).
    pub arm_r_yaw_rad: f32,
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
    head_yaw_rad: f32,
    torso_yaw_rad: f32,
}

impl Crowd {
    /// Builds a crowd from placements with deterministic per-fan tempo variation
    /// and computes initial lively poses for frame 0.
    #[must_use]
    pub fn new(seed: u64, members: Vec<FanPlacement>) -> Self {
        let mut rng = Rng::new(seed);
        let mut fans = Vec::with_capacity(members.len());
        for raw in members {
            let placement = sanitize_placement(raw);
            let tempo = rng.range_f32(0.88, 1.16);
            let head_yaw_rad = placement.phase_offset.sin() * 0.14;
            fans.push(FanState {
                placement,
                tempo,
                excitement: BASELINE_EXCITEMENT,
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
                let target_excitement = target_excitement_for(fan.placement, rider);
                let rate = if target_excitement > fan.excitement {
                    3.2
                } else {
                    1.2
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

fn target_excitement_for(p: FanPlacement, rider: Option<(f32, f32)>) -> f32 {
    let Some((rx, rz)) = rider else {
        return AMBIENT_EXCITEMENT;
    };
    let dx = rx - p.x;
    let dz = rz - p.z;
    let dist = (dx * dx + dz * dz).sqrt();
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

fn evaluate_pose(fan: &FanState, time_s: f32) -> FanPose {
    let p = fan.placement;
    let ex = fan.excitement.clamp(0.0, 1.0);
    let hype = ((ex - HOP_THRESHOLD) / (1.0 - HOP_THRESHOLD)).clamp(0.0, 1.0);
    let phase = time_s * fan.tempo;
    let offset = p.phase_offset;

    let hop_phase = phase * 6.4 + offset * 1.3;
    let hop_sin = hop_phase.sin().max(0.0);
    let hop_curve = hop_sin * hop_sin;

    let (
        hop_y_m,
        torso_pitch_rad,
        torso_roll_rad,
        head_pitch_rad,
        arm_l_pitch_rad,
        arm_l_roll_rad,
        arm_l_yaw_rad,
        arm_r_pitch_rad,
        arm_r_roll_rad,
        arm_r_yaw_rad,
    ) = match p.style {
        CheerStyle::WaveBoth => {
            let wave_phase = phase * (4.4 + 1.8 * ex) + offset;
            let wave = wave_phase.sin();
            let pitch_base = 2.25 + 0.38 * ex;
            let pitch_bob = 0.07 * (0.5 + 0.5 * ex);
            let arm_l_pitch = pitch_base + wave * pitch_bob;
            let arm_r_pitch = pitch_base - wave * pitch_bob;
            let wave_amp = 0.28 + 0.22 * ex;
            let arm_l_roll = -0.22 + wave * wave_amp;
            let arm_r_roll = 0.22 + (wave_phase + 0.2).sin() * wave_amp;
            let torso_roll = wave * (0.04 + 0.05 * ex);
            let torso_pitch = 0.04 + 0.06 * ex;
            let head_pitch = 0.05 + 0.07 * ex + (wave_phase * 2.0).sin() * 0.03;
            let hop_y = hop_curve * 0.12 * hype;
            (
                hop_y,
                torso_pitch,
                torso_roll,
                head_pitch,
                arm_l_pitch,
                arm_l_roll,
                0.0,
                arm_r_pitch,
                arm_r_roll,
                0.0,
            )
        }
        CheerStyle::WaveRightProp => {
            let shake_phase = phase * (6.8 + 2.4 * ex) + offset;
            let shake_sin = shake_phase.sin();
            let shake_cos = shake_phase.cos();
            let arm_r_pitch = 2.38 + 0.30 * ex + shake_sin * (0.08 + 0.06 * ex);
            let arm_r_roll = 0.18 + shake_cos * (0.24 + 0.20 * ex);
            let arm_r_yaw = shake_sin * 0.14;
            let pump_sin = (shake_phase * 0.5).sin();
            let arm_l_pitch = 0.90 + 0.42 * ex + pump_sin * (0.18 + 0.14 * ex);
            let arm_l_roll = -0.18 - 0.08 * ex;
            let arm_l_yaw = -0.06;
            let torso_roll = -0.03 + pump_sin * (0.04 + 0.04 * ex);
            let torso_pitch = 0.03 + 0.07 * ex;
            let head_pitch = 0.04 + 0.06 * ex;
            let hop_y = hop_curve * 0.11 * hype;
            (
                hop_y,
                torso_pitch,
                torso_roll,
                head_pitch,
                arm_l_pitch,
                arm_l_roll,
                arm_l_yaw,
                arm_r_pitch,
                arm_r_roll,
                arm_r_yaw,
            )
        }
        CheerStyle::Clap => {
            let clap_phase = phase * (7.2 + 2.6 * ex) + offset;
            let clap_sin = clap_phase.sin();
            let clap_open = 0.5 + 0.5 * clap_sin;
            let arm_pitch = 1.18 + 0.14 * ex + clap_sin.abs() * 0.05;
            // Forward-pitched arms: negative yaw swings ArmL inward (+X), positive swings ArmR inward (-X).
            let clap_in = 0.36 - clap_open * (0.24 + 0.08 * ex);
            let arm_l_yaw = -clap_in;
            let arm_r_yaw = clap_in;
            let arm_l_roll = -0.10 - clap_open * 0.08;
            let arm_r_roll = 0.10 + clap_open * 0.08;
            let torso_pitch = 0.05 + 0.05 * ex + clap_sin * 0.03;
            let torso_roll = (clap_phase * 0.5).sin() * 0.03;
            let head_pitch = 0.02 + clap_sin * 0.04;
            let hop_y = hop_curve * 0.08 * hype;
            (
                hop_y,
                torso_pitch,
                torso_roll,
                head_pitch,
                arm_pitch,
                arm_l_roll,
                arm_l_yaw,
                arm_pitch,
                arm_r_roll,
                arm_r_yaw,
            )
        }
        CheerStyle::FistPump => {
            let pump_phase = phase * (5.2 + 2.2 * ex) + offset;
            let pump_l = 0.5 + 0.5 * pump_phase.sin();
            let pump_r = 0.5 + 0.5 * (pump_phase + PI * 0.85).sin();
            let range = 0.80 + 0.55 * ex;
            let arm_l_pitch = 1.25 + range * pump_l;
            let arm_r_pitch = 1.25 + range * pump_r;
            let arm_l_roll = -0.16 - 0.12 * pump_l;
            let arm_r_roll = 0.16 + 0.12 * pump_r;
            let arm_l_yaw = -0.06 * (1.0 - pump_l);
            let arm_r_yaw = 0.06 * (1.0 - pump_r);
            let torso_roll = pump_phase.sin() * (0.06 + 0.06 * ex);
            let torso_pitch = 0.05 + 0.08 * ex;
            let head_pitch = 0.04 + 0.06 * ex + (pump_phase * 2.0).sin() * 0.04;
            let hop_y = hop_curve * 0.14 * hype;
            (
                hop_y,
                torso_pitch,
                torso_roll,
                head_pitch,
                arm_l_pitch,
                arm_l_roll,
                arm_l_yaw,
                arm_r_pitch,
                arm_r_roll,
                arm_r_yaw,
            )
        }
    };

    FanPose {
        variant: p.variant,
        scale: p.scale,
        x: p.x,
        y: p.y,
        z: p.z,
        yaw_rad: p.base_yaw_rad,
        hop_y_m: hop_y_m.max(0.0),
        torso_pitch_rad,
        torso_yaw_rad: fan.torso_yaw_rad,
        torso_roll_rad,
        head_pitch_rad,
        head_yaw_rad: fan.head_yaw_rad,
        arm_l_pitch_rad,
        arm_l_roll_rad,
        arm_l_yaw_rad,
        arm_r_pitch_rad,
        arm_r_roll_rad,
        arm_r_yaw_rad,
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
mod tests {
    use super::*;

    fn sample_fan(
        variant: FanVariant,
        style: CheerStyle,
        x: f32,
        phase_offset: f32,
    ) -> FanPlacement {
        FanPlacement {
            x,
            y: 0.0,
            z: 0.0,
            base_yaw_rad: 0.0,
            variant,
            scale: 1.0,
            style,
            phase_offset,
        }
    }

    fn demo_members() -> Vec<FanPlacement> {
        vec![
            sample_fan(FanVariant::Alpine, CheerStyle::WaveRightProp, -3.0, 0.2),
            sample_fan(FanVariant::Jersey, CheerStyle::WaveRightProp, -1.0, 1.4),
            sample_fan(FanVariant::Hiker, CheerStyle::WaveBoth, 1.0, 2.7),
            sample_fan(FanVariant::Winter, CheerStyle::FistPump, 3.0, 4.1),
            sample_fan(FanVariant::Casual, CheerStyle::Clap, 5.0, 5.2),
        ]
    }

    fn assert_pose_finite(p: &FanPose) {
        let vals = [
            p.scale,
            p.x,
            p.y,
            p.z,
            p.yaw_rad,
            p.hop_y_m,
            p.torso_pitch_rad,
            p.torso_yaw_rad,
            p.torso_roll_rad,
            p.head_pitch_rad,
            p.head_yaw_rad,
            p.arm_l_pitch_rad,
            p.arm_l_roll_rad,
            p.arm_l_yaw_rad,
            p.arm_r_pitch_rad,
            p.arm_r_roll_rad,
            p.arm_r_yaw_rad,
        ];
        assert!(vals.iter().all(|v| v.is_finite()), "non-finite pose: {p:?}");
        assert!(p.hop_y_m >= 0.0, "negative hop_y_m: {}", p.hop_y_m);
    }

    #[test]
    fn variant_metadata_and_default_styles() {
        assert_eq!(FanVariant::ALL.len(), 10);
        assert_eq!(FanVariant::Alpine.manifest_id(), "pp_fan_alpine");
        assert_eq!(FanVariant::Jersey.manifest_id(), "pp_fan_jersey");
        assert_eq!(FanVariant::Hiker.manifest_id(), "pp_fan_hiker");
        assert_eq!(FanVariant::Winter.manifest_id(), "pp_fan_winter");
        assert_eq!(FanVariant::Casual.manifest_id(), "pp_fan_casual");
        assert_eq!(
            FanVariant::Photographer.manifest_id(),
            "pp_fan_photographer"
        );
        assert_eq!(FanVariant::Villager.manifest_id(), "pp_fan_villager");
        assert_eq!(FanVariant::Kid.manifest_id(), "pp_fan_kid");
        assert_eq!(
            FanVariant::CyclistOffbike.manifest_id(),
            "pp_fan_cyclist_offbike"
        );
        assert_eq!(FanVariant::Tourist.manifest_id(), "pp_fan_tourist");

        let prop_variants = [
            FanVariant::Alpine,
            FanVariant::Jersey,
            FanVariant::Winter,
            FanVariant::Kid,
            FanVariant::CyclistOffbike,
            FanVariant::Tourist,
        ];
        let empty_variants = [
            FanVariant::Hiker,
            FanVariant::Casual,
            FanVariant::Photographer,
            FanVariant::Villager,
        ];

        for variant in prop_variants {
            assert!(variant.has_right_prop(), "{variant:?} should hold a prop");
            for r in 0..10 {
                assert_eq!(variant.default_style(r), CheerStyle::WaveRightProp);
            }
        }

        for variant in empty_variants {
            assert!(
                !variant.has_right_prop(),
                "{variant:?} should be empty-handed"
            );
            let empty_styles: Vec<CheerStyle> = (0..6).map(|r| variant.default_style(r)).collect();
            assert!(empty_styles.contains(&CheerStyle::WaveBoth));
            assert!(empty_styles.contains(&CheerStyle::Clap));
            assert!(empty_styles.contains(&CheerStyle::FistPump));
        }
    }

    #[test]
    fn determinism_same_seed_and_placements_match() {
        let members = demo_members();
        let mut a = Crowd::new(0x00C0_FFEE, members.clone());
        let mut b = Crowd::new(0x00C0_FFEE, members);
        assert_eq!(a.poses(), b.poses());
        for step in 0..50 {
            let rider = if step > 15 {
                Some((0.0, -25.0 + step as f32 * 0.4))
            } else {
                None
            };
            a.tick(0.05, rider);
            b.tick(0.05, rider);
        }
        assert_eq!(a.poses(), b.poses());
    }

    #[test]
    fn excitement_ramp_increases_arm_energy_and_triggers_hops() {
        let member = vec![sample_fan(
            FanVariant::Hiker,
            CheerStyle::WaveBoth,
            0.0,
            0.5,
        )];
        let mut calm = Crowd::new(7, member.clone());
        let mut hyped = Crowd::new(7, member);

        let mut calm_max_hop = 0.0_f32;
        let mut hyped_max_hop = 0.0_f32;
        let mut calm_max_pitch = 0.0_f32;
        let mut hyped_max_pitch = 0.0_f32;

        for _ in 0..60 {
            calm.tick(0.05, None);
            hyped.tick(0.05, Some((0.0, -8.0)));
            let cp = calm.poses()[0];
            let hp = hyped.poses()[0];
            calm_max_hop = calm_max_hop.max(cp.hop_y_m);
            hyped_max_hop = hyped_max_hop.max(hp.hop_y_m);
            calm_max_pitch = calm_max_pitch.max(cp.arm_l_pitch_rad);
            hyped_max_pitch = hyped_max_pitch.max(hp.arm_l_pitch_rad);
        }

        assert_eq!(calm_max_hop, 0.0, "ambient fan should not hop");
        assert!(
            hyped_max_hop > 0.05,
            "nearby rider should trigger visible hops, got {hyped_max_hop}"
        );
        assert!(
            hyped_max_pitch > calm_max_pitch + 0.1,
            "nearby rider should raise arm energy: calm={calm_max_pitch}, hyped={hyped_max_pitch}"
        );
    }

    #[test]
    fn rider_head_and_torso_tracking_sign_and_clamping() {
        let member = vec![sample_fan(FanVariant::Casual, CheerStyle::Clap, 0.0, 0.0)];

        // Facing -Z: rider at (-10, -2) is to the fan's left -> positive head_yaw_rad.
        let mut left_crowd = Crowd::new(1, member.clone());
        for _ in 0..40 {
            left_crowd.tick(0.05, Some((-10.0, -2.0)));
        }
        let p_left = left_crowd.poses()[0];
        assert!(
            p_left.head_yaw_rad > 0.4 && p_left.head_yaw_rad <= HEAD_YAW_LIMIT_RAD + 1e-5,
            "rider on left (-X) should produce positive clamped head_yaw_rad, got {}",
            p_left.head_yaw_rad
        );
        assert!(
            p_left.torso_yaw_rad > 0.05 && p_left.torso_yaw_rad <= TORSO_YAW_LIMIT_RAD + 1e-5,
            "rider on left (-X) should produce positive clamped torso_yaw_rad, got {}",
            p_left.torso_yaw_rad
        );

        // Rider at (+10, -2) is to the fan's right -> negative head_yaw_rad.
        let mut right_crowd = Crowd::new(1, member.clone());
        for _ in 0..40 {
            right_crowd.tick(0.05, Some((10.0, -2.0)));
        }
        let p_right = right_crowd.poses()[0];
        assert!(
            p_right.head_yaw_rad < -0.4 && p_right.head_yaw_rad >= -HEAD_YAW_LIMIT_RAD - 1e-5,
            "rider on right (+X) should produce negative clamped head_yaw_rad, got {}",
            p_right.head_yaw_rad
        );
        assert!(
            p_right.torso_yaw_rad < -0.05 && p_right.torso_yaw_rad >= -TORSO_YAW_LIMIT_RAD - 1e-5,
            "rider on right (+X) should produce negative clamped torso_yaw_rad, got {}",
            p_right.torso_yaw_rad
        );

        // Rider behind fan at (-10, +10) should still clamp strictly within [-0.85, +0.85].
        let mut behind_crowd = Crowd::new(1, member);
        for _ in 0..60 {
            behind_crowd.tick(0.05, Some((-10.0, 10.0)));
        }
        let p_behind = behind_crowd.poses()[0];
        assert!(
            p_behind.head_yaw_rad.abs() <= HEAD_YAW_LIMIT_RAD + 1e-5,
            "head_yaw_rad exceeded clamp: {}",
            p_behind.head_yaw_rad
        );
        assert!(
            p_behind.torso_yaw_rad.abs() <= TORSO_YAW_LIMIT_RAD + 1e-5,
            "torso_yaw_rad exceeded clamp: {}",
            p_behind.torso_yaw_rad
        );
    }

    #[test]
    fn all_cheer_styles_produce_distinct_bounded_poses() {
        let styles = [
            (FanVariant::Hiker, CheerStyle::WaveBoth),
            (FanVariant::Alpine, CheerStyle::WaveRightProp),
            (FanVariant::Casual, CheerStyle::Clap),
            (FanVariant::Winter, CheerStyle::FistPump),
        ];

        for (variant, style) in styles {
            let mut crowd = Crowd::new(42, vec![sample_fan(variant, style, 0.0, 0.3)]);
            // Frame 0 should already be lively and finite.
            assert_pose_finite(&crowd.poses()[0]);

            let mut min_l = f32::INFINITY;
            let mut max_l = f32::NEG_INFINITY;
            let mut min_r = f32::INFINITY;
            let mut max_r = f32::NEG_INFINITY;

            for _ in 0..60 {
                crowd.tick(0.05, Some((0.0, -10.0)));
                let p = crowd.poses()[0];
                assert_pose_finite(&p);
                min_l = min_l.min(p.arm_l_pitch_rad);
                max_l = max_l.max(p.arm_l_pitch_rad);
                min_r = min_r.min(p.arm_r_pitch_rad);
                max_r = max_r.max(p.arm_r_pitch_rad);

                if style == CheerStyle::Clap {
                    assert!(
                        (p.arm_l_yaw_rad + p.arm_r_yaw_rad).abs() < 1e-4,
                        "Clap arm yaw must be mirrored: L={}, R={}",
                        p.arm_l_yaw_rad,
                        p.arm_r_yaw_rad
                    );
                }
            }

            match style {
                CheerStyle::WaveBoth => {
                    assert!(
                        min_l > 1.8 && min_r > 1.8,
                        "WaveBoth must keep arms overhead"
                    );
                    assert!(max_l < 2.9 && max_r < 2.9);
                }
                CheerStyle::WaveRightProp => {
                    assert!(min_r > 1.8, "WaveRightProp must hold right prop overhead");
                    assert!(
                        max_l < 1.8,
                        "WaveRightProp left arm stays at chest/shoulder height"
                    );
                }
                CheerStyle::Clap => {
                    assert!(
                        min_l > 1.0 && max_l < 1.5 && min_r > 1.0 && max_r < 1.5,
                        "Clap arms should stay pitched forward around 1.0..1.5 rad"
                    );
                }
                CheerStyle::FistPump => {
                    assert!(
                        max_l - min_l > 0.6 && max_r - min_r > 0.6,
                        "FistPump arms should visibly surge up and down"
                    );
                    assert!(max_l > 2.0 && max_r > 2.0);
                }
            }
        }
    }

    #[test]
    fn edge_cases_empty_and_invalid_inputs_never_nan() {
        let mut empty = Crowd::new(0, Vec::new());
        assert!(empty.is_empty());
        assert_eq!(empty.len(), 0);
        empty.tick(0.05, Some((0.0, 0.0)));
        assert!(empty.poses().is_empty());

        let weird = vec![FanPlacement {
            x: f32::NAN,
            y: f32::INFINITY,
            z: f32::NEG_INFINITY,
            base_yaw_rad: f32::NAN,
            variant: FanVariant::Alpine,
            scale: -3.0,
            style: CheerStyle::WaveRightProp,
            phase_offset: f32::NAN,
        }];
        let mut crowd = Crowd::new(99, weird);
        assert_eq!(crowd.len(), 1);
        assert!(!crowd.is_empty());
        assert_pose_finite(&crowd.poses()[0]);

        crowd.tick(0.0, None);
        crowd.tick(-1.0, None);
        crowd.tick(f32::NAN, None);
        crowd.tick(f32::INFINITY, Some((f32::NAN, 0.0)));
        crowd.tick(0.05, Some((0.0, f32::NAN)));
        crowd.tick(10.0, Some((1.0, -2.0)));
        assert_pose_finite(&crowd.poses()[0]);
    }
}
