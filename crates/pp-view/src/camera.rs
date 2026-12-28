//! Ride camera mode, drone orbit timing, and aerial framing numbers.

use std::f32::consts::{PI, TAU};

/// Chase, scenic, handlebar, drone, or helicopter.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum CameraMode {
    #[default]
    Chase,
    Scenic,
    Handlebar,
    Drone,
    Helicopter,
    /// Tour/debug helicopter that looks back down the road.
    HelicopterBack,
}

impl CameraMode {
    /// Chase, scenic, handlebar, drone, helicopter, then chase again.
    #[must_use]
    pub fn next(self) -> Self {
        match self {
            Self::Chase => Self::Scenic,
            Self::Scenic => Self::Handlebar,
            Self::Handlebar => Self::Drone,
            Self::Drone => Self::Helicopter,
            Self::Helicopter | Self::HelicopterBack => Self::Chase,
        }
    }

    /// Human-readable label for menus and the HUD.
    #[must_use]
    pub fn label(self) -> &'static str {
        match self {
            Self::Chase => "Chase",
            Self::Scenic => "Scenic",
            Self::Handlebar => "Handlebars",
            Self::Drone => "Drone",
            Self::Helicopter => "Helicopter",
            Self::HelicopterBack => "Helicopter back",
        }
    }

    /// `chase`, `scenic`, `tv`, `broadcast`, `first`, `handlebar`, `handlebars`, `drone`, `helicopter`, `helicopter-back`.
    /// Anything else is `None`. Lowercase only.
    #[must_use]
    pub fn from_name(name: &str) -> Option<Self> {
        match name {
            "chase" => Some(Self::Chase),
            "scenic" | "tv" | "broadcast" => Some(Self::Scenic),
            "first" | "handlebar" | "handlebars" => Some(Self::Handlebar),
            "drone" => Some(Self::Drone),
            "helicopter" => Some(Self::Helicopter),
            "helicopter-back" => Some(Self::HelicopterBack),
            _ => None,
        }
    }
}

/// Aerial camera in rider-heading space.
///
/// `back_m` is behind the flattened heading. `right_m` is the rider's right.
/// `up_m` and `look_up_m` are world up. `look_ahead_m` is along the bike facing.
/// `look_slope_follow` blends the look direction between flat heading (`0.0`) and the
/// 3D bike tangent (`1.0`).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AerialFrame {
    pub right_m: f32,
    pub up_m: f32,
    pub back_m: f32,
    pub look_right_m: f32,
    pub look_up_m: f32,
    pub look_ahead_m: f32,
    pub look_slope_follow: f32,
    pub fov: f32,
    /// Subtle horizon roll into corners, in radians. Positive rolls clockwise
    /// (right side down) into a right turn; `0.0` on straight or level shots.
    pub roll_rad: f32,
}

pub const DRONE_RADIUS_M: f32 = 11.0;
pub const DRONE_HEIGHT_M: f32 = 6.5;
pub const DRONE_ORBIT_S: f32 = 22.0;

/// Exponential smoother time constant for trail turn before lean.
pub const TRAIL_TURN_TAU_S: f32 = 0.55;
/// Exponential smoother time constant for trail chase-camera yaw.
pub const TRAIL_CAMERA_YAW_TAU_S: f32 = 1.05;

/// Seconds of idle before free-look recenters toward the road.
pub const FREE_LOOK_RECENTER_DELAY_S: f32 = 3.5;
/// Recentre time constant for idle free-look decay.
pub const FREE_LOOK_RECENTER_TAU_S: f32 = 0.85;
/// Minimum free-look pitch (looking down).
pub const FREE_LOOK_PITCH_MIN_RAD: f32 = -0.32;
/// Maximum free-look pitch (looking up).
pub const FREE_LOOK_PITCH_MAX_RAD: f32 = 0.52;

/// Seconds each scenic broadcast shot holds before a cut.
pub const SCENIC_SHOT_DURATION_S: f32 = 12.0;

const CHASE_TURN_TAU_S: f32 = 0.38;
const CHASE_GRADE_TAU_S: f32 = 0.55;
const CHASE_VIADUCT_TAU_S: f32 = 0.70;
const CHASE_GLANCE_TAU_S: f32 = 0.45;
const CHASE_SLOPE_TAU_S: f32 = 0.50;
const CHASE_ROLL_TAU_S: f32 = 0.45;

/// Blend factor toward a lag target: `1 - exp(-dt / tau)`.
#[must_use]
pub fn exp_follow_blend(dt_s: f64, tau_s: f32) -> f32 {
    if dt_s <= 0.0 {
        return 1.0;
    }
    if tau_s <= 0.0 {
        return 1.0;
    }
    1.0 - (-(dt_s as f32) / tau_s).exp()
}

#[must_use]
fn smoothstep(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// Signed shortest delta from `from_m` to `to_m` along a loop of `course_length_m`.
#[must_use]
fn loop_delta(from_m: f64, to_m: f64, course_length_m: f64) -> f64 {
    let mut d = to_m - from_m;
    if course_length_m > 0.0 {
        let len = course_length_m;
        while d < -len * 0.5 {
            d += len;
        }
        while d > len * 0.5 {
            d -= len;
        }
    }
    d
}

/// First-order lag on a scalar (does not wrap).
#[derive(Clone, Copy, Debug, Default)]
pub struct ExpFollow {
    value: f32,
    ready: bool,
}

impl ExpFollow {
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    pub fn reset(&mut self) {
        self.ready = false;
    }

    /// `dt_s <= 0` or the first sample snaps to `target`.
    pub fn follow(&mut self, target: f32, dt_s: f64, tau_s: f32) -> f32 {
        if dt_s <= 0.0 || !self.ready {
            self.value = target;
            self.ready = true;
            return self.value;
        }
        let blend = exp_follow_blend(dt_s, tau_s);
        self.value += (target - self.value) * blend;
        self.value
    }
}

/// Yaw in radians, smoothed along the short arc.
#[derive(Clone, Copy, Debug, Default)]
pub struct YawFollow {
    yaw_rad: f32,
    ready: bool,
}

impl YawFollow {
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    pub fn reset(&mut self) {
        self.ready = false;
    }

    /// `dt_s <= 0` or the first sample snaps to `target`.
    pub fn follow(&mut self, target_rad: f32, dt_s: f64, tau_s: f32) -> f32 {
        if dt_s <= 0.0 || !self.ready {
            self.yaw_rad = target_rad;
            self.ready = true;
            return self.yaw_rad;
        }
        let delta = shortest_yaw_delta(self.yaw_rad, target_rad);
        let blend = exp_follow_blend(dt_s, tau_s);
        self.yaw_rad += delta * blend;
        self.yaw_rad
    }
}

fn shortest_yaw_delta(from_rad: f32, to_rad: f32) -> f32 {
    let mut delta = to_rad - from_rad;
    while delta > PI {
        delta -= TAU;
    }
    while delta < -PI {
        delta += TAU;
    }
    delta
}

fn wrap_yaw_rad(yaw_rad: f32) -> f32 {
    let mut yaw = yaw_rad;
    while yaw > PI {
        yaw -= TAU;
    }
    while yaw < -PI {
        yaw += TAU;
    }
    yaw
}

/// Per-tick inputs for the dynamic chase camera.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ChaseContext {
    pub grade_pct: f32,
    pub look_ahead_turn_rad: f32,
    pub look_ahead_rise_m: f32,
    pub speed_mps: f32,
    pub is_trail: bool,
    pub viaduct_weight: f32,
    pub landmark_yaw_rad: f32,
    pub time_s: f32,
}

/// A bridge or viaduct span along the course centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct CrossingSpan {
    pub start_m: f64,
    pub length_m: f64,
    pub drop_m: f32,
}

impl CrossingSpan {
    /// Smooth 0..=1 weight when the rider nears or crosses a span, including loop wrap.
    #[must_use]
    pub fn viaduct_weight_at(
        distance_m: f64,
        course_length_m: f64,
        crossings: &[CrossingSpan],
    ) -> f32 {
        const APPROACH_M: f64 = 25.0;
        const TAIL_M: f64 = 12.0;

        let mut best = 0.0_f32;
        for crossing in crossings {
            let base = if crossing.drop_m >= 8.0 || crossing.length_m >= 24.0 {
                1.0
            } else if crossing.drop_m >= 1.5 {
                0.35
            } else {
                0.0
            };
            if base <= 0.0 {
                continue;
            }

            let window_start = crossing.start_m - APPROACH_M;
            let along = loop_delta(window_start, distance_m, course_length_m);
            let window_len = APPROACH_M + crossing.length_m + TAIL_M;
            if along < 0.0 || along > window_len {
                continue;
            }

            let ramp = if along < APPROACH_M {
                smoothstep((along / APPROACH_M) as f32)
            } else if along <= APPROACH_M + crossing.length_m {
                1.0
            } else {
                let tail = (along - APPROACH_M - crossing.length_m) / TAIL_M;
                smoothstep((1.0 - tail as f32).clamp(0.0, 1.0))
            };
            best = best.max(base * ramp);
        }
        best.clamp(0.0, 1.0)
    }
}

/// A roadside landmark used for a brief chase-camera glance.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ScenicSpot {
    pub x: f32,
    pub z: f32,
    pub distance_m: f64,
    pub reveal_m: f64,
    pub prominence: f32,
}

impl ScenicSpot {
    /// Signed glance yaw toward the strongest active scenic spot, clamped for readability.
    #[must_use]
    pub fn landmark_glance_yaw(
        rider_x: f32,
        rider_z: f32,
        heading_x: f32,
        heading_z: f32,
        distance_m: f64,
        course_length_m: f64,
        spots: &[ScenicSpot],
    ) -> f32 {
        let h_len = (heading_x * heading_x + heading_z * heading_z).sqrt();
        if h_len < 1.0e-4 {
            return 0.0;
        }
        let inv = 1.0 / h_len;
        let hx = heading_x * inv;
        let hz = heading_z * inv;

        let mut best_yaw = 0.0_f32;
        let mut best_strength = 0.0_f32;

        for spot in spots {
            let win_start = spot.reveal_m - 12.0;
            let win_end = spot.distance_m + 25.0;
            let along_start = loop_delta(win_start, distance_m, course_length_m);
            let win_len = loop_delta(win_start, win_end, course_length_m);
            if win_len <= 0.0 {
                continue;
            }
            if along_start < 0.0 || along_start > win_len {
                continue;
            }

            let dx = spot.x - rider_x;
            let dz = spot.z - rider_z;
            let planar = (dx * dx + dz * dz).sqrt();
            if planar < 8.0 || planar > 220.0 {
                continue;
            }

            let forward = dx * hx + dz * hz;
            if forward <= 0.15 {
                continue;
            }
            let right = dx * -hz + dz * hx;
            let angle = right.atan2(forward);
            if angle.abs() > 1.25 {
                continue;
            }

            let ramp_in = smoothstep((along_start / 12.0).clamp(0.0, 1.0) as f32);
            let dist_to_end = win_len - along_start;
            let ramp_out = smoothstep((dist_to_end / 25.0).clamp(0.0, 1.0) as f32);
            let window = ramp_in * ramp_out;
            let strength = spot.prominence.clamp(0.0, 1.0) * window;
            if strength > best_strength {
                best_strength = strength;
                best_yaw = angle.clamp(-0.22, 0.22) * spot.prominence.clamp(0.0, 1.0) * window;
            }
        }
        best_yaw.clamp(-0.22, 0.22)
    }
}

/// Smoothed dynamic chase-camera framing.
#[derive(Clone, Copy, Debug, Default)]
pub struct ChaseState {
    turn: ExpFollow,
    grade: ExpFollow,
    viaduct: ExpFollow,
    glance: ExpFollow,
    slope_follow: ExpFollow,
    roll: ExpFollow,
}

impl ChaseState {
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    pub fn reset(&mut self) {
        self.turn.reset();
        self.grade.reset();
        self.viaduct.reset();
        self.glance.reset();
        self.slope_follow.reset();
        self.roll.reset();
    }

    /// Computes rider-local chase framing from live road context.
    pub fn frame(&mut self, ctx: &ChaseContext, dt_s: f64) -> AerialFrame {
        let turn_target =
            ctx.look_ahead_turn_rad.clamp(-0.85, 0.85) * if ctx.is_trail { 0.5 } else { 1.0 };
        let turn = self.turn.follow(turn_target, dt_s, CHASE_TURN_TAU_S);
        let grade = self.grade.follow(ctx.grade_pct, dt_s, CHASE_GRADE_TAU_S);
        let viaduct_w = self.viaduct.follow(
            ctx.viaduct_weight.clamp(0.0, 1.0),
            dt_s,
            CHASE_VIADUCT_TAU_S,
        );
        let glance = self.glance.follow(
            ctx.landmark_yaw_rad.clamp(-0.22, 0.22),
            dt_s,
            CHASE_GLANCE_TAU_S,
        );

        let grade_blend = ((grade + 2.0) / 4.0).clamp(0.0, 1.0);
        let slope_target = 0.22 + grade_blend * (0.48 - 0.22);
        let look_slope_follow = self
            .slope_follow
            .follow(slope_target, dt_s, CHASE_SLOPE_TAU_S);

        let mut back_m = 3.45_f32;
        let mut up_m = 1.38_f32;
        let mut right_m = 0.55_f32;
        let mut look_ahead_m = 7.5_f32;
        let mut look_up_m = 0.18_f32;
        let mut look_right_m = 0.0_f32;
        let mut fov = 65.0_f32;

        look_up_m += (ctx.look_ahead_rise_m * 0.04).clamp(-0.35, 0.65);

        if grade > 0.0 {
            let climb = grade.min(12.0);
            up_m += (climb / 12.0) * 0.14;
            back_m -= (climb / 12.0) * 0.15;
        }
        if grade < 0.0 {
            up_m += (-grade).min(12.0) * 0.032;
        }

        right_m += -turn * 1.15;
        right_m = right_m.clamp(-1.1, 1.1);
        look_right_m += turn * 3.4;
        look_right_m += (glance.tan() * (back_m + look_ahead_m)).clamp(-2.8, 2.8);

        back_m += viaduct_w * 2.4;
        up_m += viaduct_w * 1.35;
        right_m += viaduct_w * 1.3;
        look_ahead_m += viaduct_w * 4.5;
        fov += viaduct_w * 4.0;

        let speed_t = ((ctx.speed_mps - 2.0) / (20.0 - 2.0)).clamp(0.0, 1.0);
        fov += speed_t * 10.0;
        fov = fov.clamp(62.0, 78.0);

        if ctx.time_s > 0.0 {
            let drift_scale = if ctx.is_trail { 0.35 } else { 1.0 };
            right_m += (ctx.time_s * 0.23).sin() * 0.14 * drift_scale;
            up_m += (ctx.time_s * 0.17).sin() * 0.05 * drift_scale;
        }

        let est_curvature = ctx.look_ahead_turn_rad.clamp(-0.85, 0.85) / 28.0;
        let bank_rad = if ctx.is_trail {
            0.0
        } else {
            road_bank_rad(est_curvature)
        };
        let corner_lean_rad = if ctx.is_trail {
            trail_corner_lean(ctx.look_ahead_turn_rad, ctx.speed_mps, 0.0)
        } else {
            road_corner_lean_rad(est_curvature, ctx.speed_mps, 0.0)
        };
        let roll_target = chase_corner_roll_rad(bank_rad, corner_lean_rad, ctx.speed_mps);
        let roll_rad = self.roll.follow(roll_target, dt_s, CHASE_ROLL_TAU_S);

        AerialFrame {
            right_m,
            up_m,
            back_m,
            look_right_m,
            look_up_m,
            look_ahead_m,
            look_slope_follow,
            fov,
            roll_rad,
        }
    }
}

/// Manual orbit offsets layered on top of chase or handlebar framing.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FreeLook {
    pub yaw_rad: f32,
    pub pitch_rad: f32,
    pub idle_s: f32,
    pub looking_back: bool,
}

impl FreeLook {
    #[must_use]
    pub fn new() -> Self {
        Self {
            yaw_rad: 0.0,
            pitch_rad: 0.0,
            idle_s: 0.0,
            looking_back: false,
        }
    }

    pub fn reset(&mut self) {
        *self = Self::new();
    }

    pub fn add_delta(&mut self, delta_yaw_rad: f32, delta_pitch_rad: f32) {
        self.yaw_rad = wrap_yaw_rad(self.yaw_rad + delta_yaw_rad);
        self.pitch_rad = (self.pitch_rad + delta_pitch_rad)
            .clamp(FREE_LOOK_PITCH_MIN_RAD, FREE_LOOK_PITCH_MAX_RAD);
        self.idle_s = 0.0;
    }

    pub fn set_looking_back(&mut self, active: bool) {
        self.looking_back = active;
    }

    pub fn step(&mut self, dt_s: f64) {
        if dt_s <= 0.0 {
            return;
        }
        self.idle_s += dt_s as f32;
        if self.looking_back || self.idle_s < FREE_LOOK_RECENTER_DELAY_S {
            return;
        }
        let blend = exp_follow_blend(dt_s, FREE_LOOK_RECENTER_TAU_S);
        self.yaw_rad *= 1.0 - blend;
        self.pitch_rad *= 1.0 - blend;
        if self.yaw_rad.abs() < 1.0e-4 {
            self.yaw_rad = 0.0;
        }
        if self.pitch_rad.abs() < 1.0e-4 {
            self.pitch_rad = 0.0;
        }
    }

    #[must_use]
    pub fn effective_yaw_rad(&self) -> f32 {
        if self.looking_back { PI } else { self.yaw_rad }
    }

    #[must_use]
    pub fn effective_pitch_rad(&self) -> f32 {
        if self.looking_back {
            0.0
        } else {
            self.pitch_rad
        }
    }

    #[must_use]
    pub fn is_active(&self) -> bool {
        self.looking_back || self.yaw_rad.abs() > 1.0e-4 || self.pitch_rad.abs() > 1.0e-4
    }

    #[must_use]
    pub fn apply_to_aerial(&self, frame: AerialFrame) -> AerialFrame {
        let yaw = self.effective_yaw_rad();
        let pitch = self.effective_pitch_rad();
        let cos_y = yaw.cos();
        let sin_y = yaw.sin();

        let right_o = frame.right_m * cos_y - frame.back_m * sin_y;
        let back_o = frame.right_m * sin_y + frame.back_m * cos_y;

        let look_right_o = frame.look_right_m * cos_y + frame.look_ahead_m * sin_y;
        let look_ahead_o = -frame.look_right_m * sin_y + frame.look_ahead_m * cos_y;

        let cam_dist = (frame.right_m * frame.right_m + frame.back_m * frame.back_m)
            .sqrt()
            .max(1.0);
        let dx = look_right_o - right_o;
        let df = look_ahead_o + back_o;
        let look_dist = (dx * dx + df * df).sqrt().max(2.0);
        let up_m = (frame.up_m - pitch.sin() * cam_dist * 0.25).max(0.75);
        let look_up_m = frame.look_up_m + pitch.sin() * look_dist * 0.75;

        AerialFrame {
            right_m: right_o,
            up_m,
            back_m: back_o,
            look_right_m: look_right_o,
            look_up_m,
            look_ahead_m: look_ahead_o,
            look_slope_follow: frame.look_slope_follow,
            fov: frame.fov,
            roll_rad: if self.is_active() {
                0.0
            } else {
                frame.roll_rad
            },
        }
    }

    #[must_use]
    pub fn handlebar_angles(&self) -> (f32, f32) {
        if self.looking_back {
            return (PI, 0.0);
        }
        (
            self.yaw_rad.clamp(-1.25, 1.25),
            self.pitch_rad.clamp(-0.22, 0.42),
        )
    }
}

impl Default for FreeLook {
    fn default() -> Self {
        Self::new()
    }
}

/// Calm TV-style shot director for [`CameraMode::Scenic`].
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ScenicDirector {
    pub shot_index: usize,
    pub shot_elapsed_s: f32,
    pub total_s: f32,
}

impl ScenicDirector {
    #[must_use]
    pub fn new() -> Self {
        Self {
            shot_index: 0,
            shot_elapsed_s: 0.0,
            total_s: 0.0,
        }
    }

    pub fn reset(&mut self) {
        *self = Self::new();
    }

    fn base_shot(index: usize) -> AerialFrame {
        match index % 5 {
            0 => AerialFrame {
                right_m: -2.4,
                up_m: 2.5,
                back_m: 6.2,
                look_right_m: 0.0,
                look_up_m: 1.4,
                look_ahead_m: 14.0,
                look_slope_follow: 0.30,
                fov: 56.0,
                roll_rad: 0.0,
            },
            1 => AerialFrame {
                right_m: 2.1,
                up_m: 1.55,
                back_m: -5.2,
                look_right_m: 0.0,
                look_up_m: 1.15,
                look_ahead_m: -2.0,
                look_slope_follow: 0.25,
                fov: 52.0,
                roll_rad: 0.0,
            },
            2 => AerialFrame {
                right_m: 2.8,
                up_m: 2.75,
                back_m: 6.5,
                look_right_m: 0.0,
                look_up_m: 1.5,
                look_ahead_m: 16.0,
                look_slope_follow: 0.30,
                fov: 58.0,
                roll_rad: 0.0,
            },
            3 => AerialFrame {
                right_m: 4.8,
                up_m: 1.45,
                back_m: 1.6,
                look_right_m: 0.0,
                look_up_m: 1.2,
                look_ahead_m: 4.5,
                look_slope_follow: 0.25,
                fov: 54.0,
                roll_rad: 0.0,
            },
            _ => AerialFrame {
                right_m: -4.2,
                up_m: 6.8,
                back_m: 11.5,
                look_right_m: 0.0,
                look_up_m: 1.4,
                look_ahead_m: 22.0,
                look_slope_follow: 0.40,
                fov: 52.0,
                roll_rad: 0.0,
            },
        }
    }

    /// Advance time and return the active scenic frame plus whether a cut just occurred.
    pub fn step(&mut self, dt_s: f64, viaduct_weight: f32) -> (AerialFrame, bool) {
        let mut did_cut = false;
        if dt_s > 0.0 {
            self.shot_elapsed_s += dt_s as f32;
            self.total_s += dt_s as f32;
            if self.shot_elapsed_s >= SCENIC_SHOT_DURATION_S {
                self.shot_elapsed_s -= SCENIC_SHOT_DURATION_S;
                self.shot_index = (self.shot_index + 1) % 5;
                did_cut = true;
            }
        }

        let mut frame = Self::base_shot(self.shot_index);
        if self.total_s > 0.0 {
            let phase = self.total_s * 0.14 + self.shot_index as f32 * 1.1;
            frame.right_m += phase.sin() * 0.32;
            frame.up_m += (phase * 0.7).cos() * 0.12;
        }

        if viaduct_weight > 0.45 {
            let lift = ((viaduct_weight - 0.45) / 0.55).clamp(0.0, 1.0);
            frame.up_m += lift * 1.2;
            frame.fov += lift * 2.5;
            if frame.back_m < 0.0 {
                frame.back_m -= lift * 1.8;
                frame.look_ahead_m -= lift * 2.5;
            } else {
                frame.back_m += lift * 1.8;
                frame.look_ahead_m += lift * 3.0;
            }
        }

        (frame, did_cut)
    }
}

impl Default for ScenicDirector {
    fn default() -> Self {
        Self::new()
    }
}

/// Comfortable alpine road superelevation / banking angle for a paved curve, in radians.
///
/// `signed_curvature` is `κ = d(heading)/ds` in `rad/m` (positive = right turn,
/// negative = left turn).
/// - Near-straights (`|κ| < 0.0008`, `R > 1250 m`) stay completely flat (`0.0`).
/// - Medium and fast sweepers (`R ≈ 50..350 m`) ramp smoothly up to `±0.105 rad` (`≈ ±6.0°`).
/// - Ultra-tight slow hairpins (`R < 45 m`, `|κ| > 0.022`) taper gently back down toward
///   `±0.045 rad` (`≈ ±2.6°`) so slow climbing switchbacks stay natural.
///
/// Sign: positive `bank_rad` = right turn = right road edge (`+side`) lowers by
/// `-offset * sin(bank_rad)` and left edge (`-side`) rises, banking into the apex.
#[must_use]
pub fn road_bank_rad(signed_curvature: f32) -> f32 {
    const DEADZONE_K: f32 = 0.0008;
    const FULL_BANK_K: f32 = 0.0045;
    const TAPER_START_K: f32 = 0.020;
    const TAPER_END_K: f32 = 0.050;
    const MAX_BANK_RAD: f32 = 0.105;
    const HAIRPIN_BANK_RAD: f32 = 0.045;

    if !signed_curvature.is_finite() {
        return 0.0;
    }
    let abs_k = signed_curvature.abs();
    if abs_k < DEADZONE_K {
        return 0.0;
    }

    let mag = if abs_k < FULL_BANK_K {
        let t = (abs_k - DEADZONE_K) / (FULL_BANK_K - DEADZONE_K);
        MAX_BANK_RAD * smoothstep(t)
    } else if abs_k <= TAPER_START_K {
        MAX_BANK_RAD
    } else {
        let t = (abs_k - TAPER_START_K) / (TAPER_END_K - TAPER_START_K);
        MAX_BANK_RAD + (HAIRPIN_BANK_RAD - MAX_BANK_RAD) * smoothstep(t)
    };
    mag * signed_curvature.signum()
}

/// Speed-coupled road bicycle lean angle into a corner, in radians.
///
/// Models centripetal equilibrium `atan(v² * κ / 9.81)` scaled by `0.85` so the
/// lean reads naturally from the chase camera, adds `lane_lean_rad`, and clamps
/// to `±0.46 rad` (`≈ ±26.4°`).
///
/// Sign matches [`crate::lane::LanePose::lean_rad`] and `Rider::place`:
/// positive rolls to the rider's right (right turn), negative to the rider's left.
#[must_use]
pub fn road_corner_lean_rad(signed_curvature: f32, speed_mps: f32, lane_lean_rad: f32) -> f32 {
    const GRAVITY_MPS2: f32 = 9.81;
    const VISUAL_SCALE: f32 = 0.85;
    const MAX_LEAN_RAD: f32 = 0.46;

    let kappa = if signed_curvature.is_finite() {
        signed_curvature
    } else {
        0.0
    };
    let v = if speed_mps.is_finite() {
        speed_mps.max(0.0)
    } else {
        0.0
    };
    let lane = if lane_lean_rad.is_finite() {
        lane_lean_rad
    } else {
        0.0
    };
    let ideal = (v * v * kappa / GRAVITY_MPS2).atan();
    (ideal * VISUAL_SCALE + lane).clamp(-MAX_LEAN_RAD, MAX_LEAN_RAD)
}

/// Subtle, zero-nausea chase-camera horizon roll into corners, in radians.
///
/// Stays `0.0` at or below `4.0 m/s` (`~14 km/h`), ramps smoothly in above
/// `4.0 m/s`, blends `bank_rad * 0.35 + corner_lean_rad * 0.14`, and clamps
/// strictly to `±0.085 rad` (`≈ ±4.9°`).
///
/// Positive rolls clockwise (right side dips into a right turn).
#[must_use]
pub fn chase_corner_roll_rad(bank_rad: f32, corner_lean_rad: f32, speed_mps: f32) -> f32 {
    const ROLL_SPEED_MIN_MPS: f32 = 4.0;
    const ROLL_SPEED_FULL_MPS: f32 = 12.0;
    const BANK_WEIGHT: f32 = 0.35;
    const LEAN_WEIGHT: f32 = 0.14;
    const MAX_ROLL_RAD: f32 = 0.085;

    if !speed_mps.is_finite() || speed_mps <= ROLL_SPEED_MIN_MPS {
        return 0.0;
    }
    let bank = if bank_rad.is_finite() { bank_rad } else { 0.0 };
    let lean = if corner_lean_rad.is_finite() {
        corner_lean_rad
    } else {
        0.0
    };
    let speed_t =
        smoothstep((speed_mps - ROLL_SPEED_MIN_MPS) / (ROLL_SPEED_FULL_MPS - ROLL_SPEED_MIN_MPS));
    ((bank * BANK_WEIGHT + lean * LEAN_WEIGHT) * speed_t).clamp(-MAX_ROLL_RAD, MAX_ROLL_RAD)
}

/// Trail lean: half the road scale and a tighter clamp.
#[must_use]
pub fn trail_corner_lean(turn: f32, speed_mps: f32, lane_lean: f32) -> f32 {
    (turn * speed_mps * 0.10 + lane_lean).clamp(-0.18, 0.18)
}

/// Advance the orbit angle. Non-positive `dt_s` leaves the angle unchanged.
#[must_use]
pub fn advance_drone_orbit(orbit_rad: f32, dt_s: f64) -> f32 {
    let dt_s = dt_s.max(0.0);
    if dt_s == 0.0 {
        return orbit_rad;
    }
    orbit_rad + dt_s as f32 * TAU / DRONE_ORBIT_S
}

/// Drone offset for one orbit angle. Zero is directly behind the rider.
#[must_use]
pub fn drone_frame(orbit_rad: f32) -> AerialFrame {
    AerialFrame {
        right_m: DRONE_RADIUS_M * orbit_rad.sin(),
        up_m: DRONE_HEIGHT_M,
        back_m: DRONE_RADIUS_M * orbit_rad.cos(),
        look_right_m: 0.0,
        look_up_m: 1.15,
        look_ahead_m: 0.0,
        look_slope_follow: 0.0,
        fov: 60.0,
        roll_rad: 0.0,
    }
}

/// High follow along the road.
#[must_use]
pub fn helicopter_frame() -> AerialFrame {
    AerialFrame {
        right_m: 7.0,
        up_m: 26.0,
        back_m: 42.0,
        look_right_m: 0.0,
        look_up_m: 1.2,
        look_ahead_m: 15.0,
        look_slope_follow: 1.0,
        fov: 48.0,
        roll_rad: 0.0,
    }
}

/// High follow that looks back down the road, for cliff-exit review shots.
#[must_use]
pub fn helicopter_back_frame() -> AerialFrame {
    AerialFrame {
        right_m: 12.0,
        up_m: 36.0,
        back_m: -42.0,
        look_right_m: 0.0,
        look_up_m: 1.2,
        look_ahead_m: -88.0,
        look_slope_follow: 1.0,
        fov: 54.0,
        roll_rad: 0.0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn next_cycles_all_five_modes() {
        assert_eq!(CameraMode::Chase.next(), CameraMode::Scenic);
        assert_eq!(CameraMode::Scenic.next(), CameraMode::Handlebar);
        assert_eq!(CameraMode::Handlebar.next(), CameraMode::Drone);
        assert_eq!(CameraMode::Drone.next(), CameraMode::Helicopter);
        assert_eq!(CameraMode::Helicopter.next(), CameraMode::Chase);
        assert_eq!(CameraMode::HelicopterBack.next(), CameraMode::Chase);
    }

    #[test]
    fn label_matches_modes() {
        assert_eq!(CameraMode::Chase.label(), "Chase");
        assert_eq!(CameraMode::Scenic.label(), "Scenic");
        assert_eq!(CameraMode::Handlebar.label(), "Handlebars");
        assert_eq!(CameraMode::Drone.label(), "Drone");
        assert_eq!(CameraMode::Helicopter.label(), "Helicopter");
    }

    #[test]
    fn from_name_accepts_known_modes() {
        assert_eq!(CameraMode::from_name("chase"), Some(CameraMode::Chase));
        assert_eq!(CameraMode::from_name("scenic"), Some(CameraMode::Scenic));
        assert_eq!(CameraMode::from_name("tv"), Some(CameraMode::Scenic));
        assert_eq!(CameraMode::from_name("broadcast"), Some(CameraMode::Scenic));
        assert_eq!(CameraMode::from_name("first"), Some(CameraMode::Handlebar));
        assert_eq!(
            CameraMode::from_name("handlebar"),
            Some(CameraMode::Handlebar)
        );
        assert_eq!(
            CameraMode::from_name("handlebars"),
            Some(CameraMode::Handlebar)
        );
        assert_eq!(CameraMode::from_name("drone"), Some(CameraMode::Drone));
        assert_eq!(
            CameraMode::from_name("helicopter"),
            Some(CameraMode::Helicopter)
        );
        assert_eq!(
            CameraMode::from_name("helicopter-back"),
            Some(CameraMode::HelicopterBack)
        );
    }

    #[test]
    fn from_name_rejects_unknown_names() {
        assert_eq!(CameraMode::from_name(""), None);
        assert_eq!(CameraMode::from_name("Chase"), None);
        assert_eq!(CameraMode::from_name("heli"), None);
    }

    fn flat_chase_ctx() -> ChaseContext {
        ChaseContext {
            grade_pct: 0.0,
            look_ahead_turn_rad: 0.0,
            look_ahead_rise_m: 0.0,
            speed_mps: 8.0,
            is_trail: false,
            viaduct_weight: 0.0,
            landmark_yaw_rad: 0.0,
            time_s: 0.0,
        }
    }

    #[test]
    fn chase_frame_baseline_on_flat_road() {
        let mut state = ChaseState::new();
        let frame = state.frame(&flat_chase_ctx(), 0.0);
        assert!((frame.back_m - 3.45).abs() < 1.0e-3);
        assert!((frame.up_m - 1.38).abs() < 1.0e-3);
        assert!((frame.right_m - 0.55).abs() < 1.0e-3);
        assert!((frame.look_ahead_m - 7.5).abs() < 1.0e-3);
        assert!((frame.look_up_m - 0.18).abs() < 1.0e-3);
        let speed_t = ((8.0_f32 - 2.0) / (20.0 - 2.0)).clamp(0.0, 1.0);
        let speed_fov = (65.0_f32 + speed_t * 10.0).clamp(62.0, 78.0);
        assert!((frame.fov - speed_fov).abs() < 1.0e-3);
        assert!((frame.look_slope_follow - 0.35).abs() < 0.02);
    }

    #[test]
    fn chase_frame_descent_lowers_slope_follow_and_adds_clearance() {
        let mut state = ChaseState::new();
        let ctx = ChaseContext {
            grade_pct: -8.0,
            ..flat_chase_ctx()
        };
        let frame = state.frame(&ctx, 0.0);
        assert!(frame.look_slope_follow < 0.35);
        assert!(frame.up_m > 1.38);
    }

    #[test]
    fn chase_frame_climb_raises_camera() {
        let mut state = ChaseState::new();
        let ctx = ChaseContext {
            grade_pct: 10.0,
            ..flat_chase_ctx()
        };
        let frame = state.frame(&ctx, 0.0);
        assert!(frame.up_m > 1.38);
        assert!(frame.back_m < 3.45);
        assert!(frame.look_slope_follow > 0.35);
    }

    #[test]
    fn chase_frame_corner_swing_and_apex_look() {
        let mut state = ChaseState::new();
        let ctx = ChaseContext {
            look_ahead_turn_rad: 0.5,
            ..flat_chase_ctx()
        };
        let frame = state.frame(&ctx, 0.0);
        assert!(frame.right_m < 0.55);
        assert!(frame.look_right_m > 0.0);

        let mut trail = ChaseState::new();
        let trail_ctx = ChaseContext {
            look_ahead_turn_rad: 0.5,
            is_trail: true,
            ..flat_chase_ctx()
        };
        let trail_frame = trail.frame(&trail_ctx, 0.0);
        assert!(trail_frame.right_m > frame.right_m);
        assert!(trail_frame.look_right_m < frame.look_right_m);
    }

    #[test]
    fn chase_frame_viaduct_and_speed_adjust_fov() {
        let mut state = ChaseState::new();
        let viaduct = state.frame(
            &ChaseContext {
                viaduct_weight: 1.0,
                ..flat_chase_ctx()
            },
            0.0,
        );
        assert!(viaduct.back_m > 3.45);
        assert!(viaduct.up_m > 1.38);
        assert!(viaduct.fov > 65.0);

        let mut fast = ChaseState::new();
        let fast_frame = fast.frame(
            &ChaseContext {
                speed_mps: 20.0,
                ..flat_chase_ctx()
            },
            0.0,
        );
        assert!((fast_frame.fov - 75.0).abs() < 1.0e-3);
    }

    #[test]
    fn chase_frame_slow_climb_fov_stays_at_base() {
        let mut state = ChaseState::new();
        let frame = state.frame(
            &ChaseContext {
                grade_pct: 10.0,
                speed_mps: 3.0,
                ..flat_chase_ctx()
            },
            0.0,
        );
        assert!(frame.fov >= 65.0);
    }

    #[test]
    fn viaduct_weight_at_zero_far_from_span() {
        let crossings = [CrossingSpan {
            start_m: 1000.0,
            length_m: 40.0,
            drop_m: 12.0,
        }];
        let w = CrossingSpan::viaduct_weight_at(0.0, 5000.0, &crossings);
        assert!(w < 1.0e-4);
    }

    #[test]
    fn viaduct_weight_at_ramps_on_approach() {
        let crossings = [CrossingSpan {
            start_m: 100.0,
            length_m: 30.0,
            drop_m: 10.0,
        }];
        let far = CrossingSpan::viaduct_weight_at(60.0, 0.0, &crossings);
        let mid = CrossingSpan::viaduct_weight_at(90.0, 0.0, &crossings);
        let on = CrossingSpan::viaduct_weight_at(110.0, 0.0, &crossings);
        assert!(far < mid);
        assert!(mid < on);
        assert!((on - 1.0).abs() < 1.0e-4);
    }

    #[test]
    fn viaduct_weight_at_short_creek_bridge_is_gentler() {
        let tall = [CrossingSpan {
            start_m: 50.0,
            length_m: 30.0,
            drop_m: 10.0,
        }];
        let creek = [CrossingSpan {
            start_m: 50.0,
            length_m: 6.0,
            drop_m: 2.0,
        }];
        let w_tall = CrossingSpan::viaduct_weight_at(50.0, 0.0, &tall);
        let w_creek = CrossingSpan::viaduct_weight_at(50.0, 0.0, &creek);
        assert!((w_tall - 1.0).abs() < 1.0e-4);
        assert!((w_creek - 0.35).abs() < 1.0e-4);
        assert!(w_creek < w_tall);
    }

    #[test]
    fn viaduct_weight_at_handles_loop_wrap() {
        let crossings = [CrossingSpan {
            start_m: 20.0,
            length_m: 25.0,
            drop_m: 9.0,
        }];
        let w = CrossingSpan::viaduct_weight_at(5.0, 100.0, &crossings);
        assert!(w > 0.2);
    }

    #[test]
    fn landmark_glance_yaw_right_and_left() {
        let spots_right = [ScenicSpot {
            x: 18.0,
            z: -55.0,
            distance_m: 120.0,
            reveal_m: 100.0,
            prominence: 1.0,
        }];
        let yaw_r = ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 110.0, 0.0, &spots_right);
        assert!(yaw_r > 0.0);
        assert!(yaw_r <= 0.22);

        let spots_left = [ScenicSpot {
            x: -18.0,
            z: -55.0,
            distance_m: 120.0,
            reveal_m: 100.0,
            prominence: 1.0,
        }];
        let yaw_l = ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 110.0, 0.0, &spots_left);
        assert!(yaw_l < 0.0);
        assert!(yaw_l >= -0.22);
    }

    #[test]
    fn landmark_glance_yaw_ignores_behind_and_outside_window() {
        let behind = [ScenicSpot {
            x: 0.0,
            z: 30.0,
            distance_m: 50.0,
            reveal_m: 40.0,
            prominence: 1.0,
        }];
        assert!(
            ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 45.0, 0.0, &behind).abs() < 1.0e-4
        );

        let early = [ScenicSpot {
            x: 15.0,
            z: -20.0,
            distance_m: 200.0,
            reveal_m: 190.0,
            prominence: 1.0,
        }];
        assert!(
            ScenicSpot::landmark_glance_yaw(0.0, 0.0, 0.0, -1.0, 50.0, 0.0, &early).abs() < 1.0e-4
        );
    }

    #[test]
    fn free_look_add_delta_wraps_yaw_and_clamps_pitch() {
        let mut look = FreeLook::new();
        look.add_delta(PI, 0.5);
        assert!(look.yaw_rad <= PI);
        assert!(look.yaw_rad >= -PI);
        assert!(look.pitch_rad <= FREE_LOOK_PITCH_MAX_RAD);

        look.add_delta(0.0, -2.0);
        assert!((look.pitch_rad - FREE_LOOK_PITCH_MIN_RAD).abs() < 1.0e-4);
    }

    #[test]
    fn free_look_recenters_after_idle() {
        let mut look = FreeLook::new();
        look.add_delta(0.4, 0.2);
        for _ in 0..200 {
            look.step(0.1);
        }
        assert!(!look.is_active());
        assert!(look.yaw_rad.abs() < 1.0e-3);
        assert!(look.pitch_rad.abs() < 1.0e-3);
    }

    #[test]
    fn free_look_looking_back_overrides_yaw() {
        let mut look = FreeLook::new();
        look.add_delta(0.2, 0.1);
        look.set_looking_back(true);
        assert!((look.effective_yaw_rad() - PI).abs() < 1.0e-4);
        assert!(look.effective_pitch_rad().abs() < 1.0e-4);
        assert_eq!(look.handlebar_angles(), (PI, 0.0));
    }

    #[test]
    fn free_look_apply_preserves_radius_and_clamps_height() {
        let base = flat_chase_frame();
        let mut look = FreeLook::new();
        look.add_delta(std::f32::consts::FRAC_PI_2, -0.3);
        let adjusted = look.apply_to_aerial(base);
        let r0 = (base.right_m * base.right_m + base.back_m * base.back_m).sqrt();
        let r1 = (adjusted.right_m * adjusted.right_m + adjusted.back_m * adjusted.back_m).sqrt();
        assert!((r0 - r1).abs() < 1.0e-3);
        assert!(adjusted.up_m >= 0.75);
    }

    fn simple_chase_aerial() -> AerialFrame {
        AerialFrame {
            right_m: 0.55,
            up_m: 1.38,
            back_m: 3.45,
            look_right_m: 0.0,
            look_up_m: 0.18,
            look_ahead_m: 7.5,
            look_slope_follow: 0.35,
            fov: 65.0,
            roll_rad: 0.0,
        }
    }

    #[test]
    fn free_look_yaw_pi_half_looks_right_across_rider() {
        let base = simple_chase_aerial();
        let mut look = FreeLook::new();
        look.add_delta(std::f32::consts::FRAC_PI_2, 0.0);
        let adjusted = look.apply_to_aerial(base);
        assert!(adjusted.right_m < 0.0, "camera orbits to rider's left");
        assert!(
            adjusted.look_right_m > 0.0,
            "look target shifts to rider's right"
        );
    }

    #[test]
    fn free_look_pitch_tilts_aim_up_and_down() {
        let base = simple_chase_aerial();
        let neutral = FreeLook::new().apply_to_aerial(base);
        let neutral_tilt = neutral.look_up_m - neutral.up_m;

        let mut look_up = FreeLook::new();
        look_up.add_delta(0.0, 0.35);
        let pitched_up = look_up.apply_to_aerial(base);
        let up_tilt = pitched_up.look_up_m - pitched_up.up_m;
        assert!(up_tilt > neutral_tilt + 0.15);
        assert!(pitched_up.up_m >= 0.75);

        let mut look_down = FreeLook::new();
        look_down.add_delta(0.0, -0.28);
        let pitched_down = look_down.apply_to_aerial(base);
        let down_tilt = pitched_down.look_up_m - pitched_down.up_m;
        assert!(down_tilt < neutral_tilt - 0.1);
        assert!(pitched_down.up_m >= 0.75);
    }

    fn flat_chase_frame() -> AerialFrame {
        ChaseState::new().frame(&flat_chase_ctx(), 0.0)
    }

    #[test]
    fn scenic_director_cycles_five_shots_and_cuts() {
        let mut director = ScenicDirector::new();
        let (_, cut0) = director.step(1.0, 0.0);
        assert!(!cut0);
        let (_, cut_mid) = director.step(11.0, 0.0);
        assert!(cut_mid);
        assert_eq!(director.shot_index, 1);

        let mut all = ScenicDirector::new();
        for _ in 0..5 {
            let start = all.shot_index;
            let (_, cut) = all.step(f64::from(SCENIC_SHOT_DURATION_S), 0.0);
            assert!(cut);
            assert_eq!(all.shot_index, (start + 1) % 5);
        }
        assert_eq!(all.shot_index, 0);
    }

    #[test]
    fn scenic_director_respects_non_positive_dt() {
        let mut director = ScenicDirector::new();
        let before = director.shot_elapsed_s;
        let (_, cut) = director.step(0.0, 0.0);
        assert!(!cut);
        assert!((director.shot_elapsed_s - before).abs() < 1.0e-6);
    }

    #[test]
    fn scenic_director_front_shot_viaduct_pulls_ahead_and_looks_back() {
        let mut director = ScenicDirector::new();
        director.shot_index = 1;
        let (neutral, _) = director.step(0.0, 0.0);
        assert!(neutral.back_m < 0.0);
        assert!(neutral.look_ahead_m < 0.0);

        let (viaduct, _) = director.step(0.0, 1.0);
        assert!(viaduct.back_m < neutral.back_m);
        assert!(viaduct.look_ahead_m < neutral.look_ahead_m);
        assert!(viaduct.back_m < 0.0);
        assert!(viaduct.look_ahead_m < 0.0);
        assert!(viaduct.up_m > neutral.up_m);
    }

    #[test]
    fn drone_zero_is_behind_rider() {
        let frame = drone_frame(0.0);
        assert!((frame.right_m - 0.0).abs() < 1.0e-4);
        assert!((frame.back_m - DRONE_RADIUS_M).abs() < 1.0e-4);
        assert!((frame.up_m - DRONE_HEIGHT_M).abs() < 1.0e-4);
        assert!((frame.look_up_m - 1.15).abs() < 1.0e-4);
        assert!((frame.look_slope_follow - 0.0).abs() < 1.0e-4);
    }

    #[test]
    fn drone_quarter_turn_is_to_the_right() {
        let frame = drone_frame(std::f32::consts::FRAC_PI_2);
        assert!((frame.right_m - DRONE_RADIUS_M).abs() < 1.0e-4);
        assert!(frame.back_m.abs() < 1.0e-4);
    }

    #[test]
    fn drone_keeps_horizontal_radius() {
        for angle in [0.25_f32, 0.9, 1.7, 3.1, 5.0] {
            let frame = drone_frame(angle);
            let dist = (frame.right_m * frame.right_m + frame.back_m * frame.back_m).sqrt();
            assert!((dist - DRONE_RADIUS_M).abs() < 1.0e-4);
        }
    }

    #[test]
    fn advance_drone_orbit_respects_dt() {
        let start = 0.5_f32;
        let step = TAU / DRONE_ORBIT_S;
        let after_one = advance_drone_orbit(start, 1.0);
        assert!((after_one - (start + step)).abs() < 1.0e-4);
        assert!((advance_drone_orbit(start, 0.0) - start).abs() < 1.0e-4);
        assert!((advance_drone_orbit(start, -1.0) - start).abs() < 1.0e-4);
    }

    #[test]
    fn helicopter_is_higher_and_looks_ahead() {
        let heli = helicopter_frame();
        let drone = drone_frame(0.0);
        assert!(heli.up_m > drone.up_m);
        assert!(heli.back_m > 16.0);
        assert!(heli.look_ahead_m > 0.0);
        assert!((heli.look_slope_follow - 1.0).abs() < 1.0e-4);
        let back = helicopter_back_frame();
        assert!(back.look_ahead_m < 0.0);
        assert!(back.back_m < 0.0);
    }

    #[test]
    fn yaw_follow_moves_partway_in_one_tau() {
        let mut yaw = YawFollow::new();
        let start = 0.0_f32;
        let target = 1.0_f32;
        let _ = yaw.follow(start, 0.0, TRAIL_CAMERA_YAW_TAU_S);
        let after = yaw.follow(
            target,
            f64::from(TRAIL_CAMERA_YAW_TAU_S),
            TRAIL_CAMERA_YAW_TAU_S,
        );
        let blend = exp_follow_blend(f64::from(TRAIL_CAMERA_YAW_TAU_S), TRAIL_CAMERA_YAW_TAU_S);
        let expected = start + (target - start) * blend;
        assert!((after - expected).abs() < 1.0e-4);
        assert!(after > 0.0 && after < target);
    }

    #[test]
    fn yaw_follow_short_path_across_pi_seam() {
        let mut yaw = YawFollow::new();
        let west_of_pi = PI - 0.1;
        let _ = yaw.follow(west_of_pi, 0.0, TRAIL_CAMERA_YAW_TAU_S);
        let east_of_neg_pi = -PI + 0.1;
        let after = yaw.follow(
            east_of_neg_pi,
            f64::from(TRAIL_CAMERA_YAW_TAU_S),
            TRAIL_CAMERA_YAW_TAU_S,
        );
        assert!((after - west_of_pi).abs() < 0.25);
        assert!((after - east_of_neg_pi).abs() > 1.0);
    }

    #[test]
    fn trail_corner_lean_stays_within_clamp() {
        let huge = trail_corner_lean(50.0, 20.0, 0.5);
        assert!((-0.18..=0.18).contains(&huge));
        let lane = trail_corner_lean(0.0, 0.0, 0.9);
        assert!((-0.18..=0.18).contains(&lane));
    }

    #[test]
    fn trail_turn_filter_softens_weaving_turn() {
        let mut filter = ExpFollow::new();
        let raw_peak = 0.8_f32;
        let _ = filter.follow(raw_peak, 0.0, TRAIL_TURN_TAU_S);
        let step = f64::from(TRAIL_TURN_TAU_S) / 10.0;
        for i in 0..30 {
            let target = if i % 2 == 0 { -raw_peak } else { raw_peak };
            filter.follow(target, step, TRAIL_TURN_TAU_S);
        }
        let smoothed = filter.follow(raw_peak, step, TRAIL_TURN_TAU_S);
        assert!(smoothed.abs() < raw_peak * 0.5);
    }

    #[test]
    fn road_bank_deadzone_sweeper_and_hairpin_taper() {
        // Straight and near-straights stay completely flat.
        assert_eq!(road_bank_rad(0.0), 0.0);
        assert_eq!(road_bank_rad(0.0007), 0.0);
        assert_eq!(road_bank_rad(-0.0007), 0.0);
        assert_eq!(road_bank_rad(f32::NAN), 0.0);
        assert_eq!(road_bank_rad(f32::INFINITY), 0.0);

        // Medium/fast alpine sweepers (R = 90..350 m) bank smoothly up to +-0.105 rad.
        let wide_sweeper = road_bank_rad(1.0 / 350.0);
        assert!(
            wide_sweeper > 0.04 && wide_sweeper < 0.105,
            "{wide_sweeper}"
        );
        let mid_sweeper = road_bank_rad(1.0 / 150.0);
        assert!((mid_sweeper - 0.105).abs() < 1.0e-5, "{mid_sweeper}");
        let pass_hairpin = road_bank_rad(1.0 / 92.0);
        assert!((pass_hairpin - 0.105).abs() < 1.0e-5, "{pass_hairpin}");

        // Ultra-tight slow hairpins (R < 45 m) taper gently back down toward ~0.045 rad.
        let tight_hairpin = road_bank_rad(1.0 / 25.0);
        assert!(
            tight_hairpin > 0.045 && tight_hairpin < mid_sweeper,
            "{tight_hairpin}"
        );
        let ultra_tight = road_bank_rad(1.0 / 15.0);
        assert!((ultra_tight - 0.045).abs() < 1.0e-5, "{ultra_tight}");

        // Antisymmetric: left turns carry negative bank, right turns positive bank.
        for k in [0.002_f32, 1.0 / 150.0, 1.0 / 25.0, 1.0 / 15.0] {
            assert!((road_bank_rad(-k) + road_bank_rad(k)).abs() < 1.0e-6);
        }
    }

    #[test]
    fn road_corner_lean_scales_with_speed_and_curvature_and_clamps() {
        // Straight road with zero lane lean stays upright.
        assert_eq!(road_corner_lean_rad(0.0, 12.0, 0.0), 0.0);
        assert_eq!(road_corner_lean_rad(f32::NAN, 12.0, 0.0), 0.0);

        // Right turn (positive curvature) leans right (positive), matching lane_lean_rad.
        let slow = road_corner_lean_rad(1.0 / 100.0, 4.0, 0.0);
        let fast = road_corner_lean_rad(1.0 / 100.0, 16.0, 0.0);
        assert!(slow > 0.0);
        assert!(fast > slow * 8.0, "slow={slow} fast={fast}");

        // Left turn (negative curvature) leans left (negative) symmetrically.
        let left = road_corner_lean_rad(-1.0 / 100.0, 16.0, 0.0);
        assert!((left + fast).abs() < 1.0e-6);

        // Combines with lane_lean_rad in the same sign convention.
        let with_lane = road_corner_lean_rad(1.0 / 100.0, 10.0, 0.08);
        let without_lane = road_corner_lean_rad(1.0 / 100.0, 10.0, 0.0);
        assert!((with_lane - (without_lane + 0.08)).abs() < 1.0e-5);

        // Extreme descent speed clamps strictly to +-0.46 rad.
        let max_right = road_corner_lean_rad(1.0 / 30.0, 25.0, 0.2);
        assert!((max_right - 0.46).abs() < 1.0e-6);
        let max_left = road_corner_lean_rad(-1.0 / 30.0, 25.0, -0.2);
        assert!((max_left + 0.46).abs() < 1.0e-6);
    }

    #[test]
    fn chase_corner_roll_ramps_above_4_mps_and_clamps() {
        // Zero roll at or below 4.0 m/s.
        assert_eq!(chase_corner_roll_rad(0.105, 0.25, 0.0), 0.0);
        assert_eq!(chase_corner_roll_rad(0.105, 0.25, 4.0), 0.0);
        assert_eq!(chase_corner_roll_rad(0.105, 0.25, f32::NAN), 0.0);

        // Smooth ramp above 4.0 m/s.
        let medium = chase_corner_roll_rad(0.105, 0.12, 8.0);
        let fast = chase_corner_roll_rad(0.105, 0.12, 15.0);
        assert!(medium > 0.0 && medium < fast);
        let expected_fast = 0.105 * 0.35 + 0.12 * 0.14;
        assert!((fast - expected_fast).abs() < 1.0e-5);

        // Left turn produces matching negative roll.
        let left = chase_corner_roll_rad(-0.105, -0.12, 15.0);
        assert!((left + fast).abs() < 1.0e-6);

        // Strictly clamped to +-0.085 rad even under extreme inputs.
        let clamped_pos = chase_corner_roll_rad(0.5, 0.46, 22.0);
        assert!((clamped_pos - 0.085).abs() < 1.0e-6);
        let clamped_neg = chase_corner_roll_rad(-0.5, -0.46, 22.0);
        assert!((clamped_neg + 0.085).abs() < 1.0e-6);

        // ChaseState::frame keeps roll_rad == 0.0 on flat straights and rolls gently in corners.
        let mut flat = ChaseState::new();
        assert_eq!(flat.frame(&flat_chase_ctx(), 0.0).roll_rad, 0.0);
        let mut turning = ChaseState::new();
        let right_turn = turning.frame(
            &ChaseContext {
                look_ahead_turn_rad: 0.4,
                speed_mps: 14.0,
                ..flat_chase_ctx()
            },
            0.0,
        );
        assert!(right_turn.roll_rad > 0.0 && right_turn.roll_rad <= 0.085);
    }
}
