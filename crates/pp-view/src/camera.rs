//! Ride camera mode, drone orbit timing, and aerial framing numbers.

use std::f32::consts::TAU;

/// Chase, handlebar, drone, or helicopter.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum CameraMode {
    #[default]
    Chase,
    Handlebar,
    Drone,
    Helicopter,
}

impl CameraMode {
    /// Chase, handlebar, drone, helicopter, then chase again.
    #[must_use]
    pub fn next(self) -> Self {
        match self {
            Self::Chase => Self::Handlebar,
            Self::Handlebar => Self::Drone,
            Self::Drone => Self::Helicopter,
            Self::Helicopter => Self::Chase,
        }
    }

    /// `chase`, `first`, `handlebar`, `handlebars`, `drone`, `helicopter`.
    /// Anything else is `None`. Lowercase only.
    #[must_use]
    pub fn from_name(name: &str) -> Option<Self> {
        match name {
            "chase" => Some(Self::Chase),
            "first" | "handlebar" | "handlebars" => Some(Self::Handlebar),
            "drone" => Some(Self::Drone),
            "helicopter" => Some(Self::Helicopter),
            _ => None,
        }
    }
}

/// Aerial camera in rider-heading space.
///
/// `back_m` is behind the flattened heading. `right_m` is the rider's right.
/// `up_m` and `look_up_m` are world up. `look_ahead_m` is along the bike facing.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AerialFrame {
    pub right_m: f32,
    pub up_m: f32,
    pub back_m: f32,
    pub look_right_m: f32,
    pub look_up_m: f32,
    pub look_ahead_m: f32,
    pub fov: f32,
}

pub const DRONE_RADIUS_M: f32 = 11.0;
pub const DRONE_HEIGHT_M: f32 = 6.5;
pub const DRONE_ORBIT_S: f32 = 22.0;

/// Exponential smoother time constant for trail turn before lean.
pub const TRAIL_TURN_TAU_S: f32 = 0.55;
/// Exponential smoother time constant for trail chase-camera yaw.
pub const TRAIL_CAMERA_YAW_TAU_S: f32 = 1.05;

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
    while delta > std::f32::consts::PI {
        delta -= TAU;
    }
    while delta < -std::f32::consts::PI {
        delta += TAU;
    }
    delta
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
        fov: 60.0,
    }
}

/// High follow along the road.
#[must_use]
pub fn helicopter_frame() -> AerialFrame {
    AerialFrame {
        right_m: 7.0,
        up_m: 26.0,
        back_m: 16.0,
        look_right_m: 0.0,
        look_up_m: 1.2,
        look_ahead_m: 40.0,
        fov: 48.0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn next_cycles_all_four_modes() {
        assert_eq!(CameraMode::Chase.next(), CameraMode::Handlebar);
        assert_eq!(CameraMode::Handlebar.next(), CameraMode::Drone);
        assert_eq!(CameraMode::Drone.next(), CameraMode::Helicopter);
        assert_eq!(CameraMode::Helicopter.next(), CameraMode::Chase);
    }

    #[test]
    fn from_name_accepts_known_modes() {
        assert_eq!(CameraMode::from_name("chase"), Some(CameraMode::Chase));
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
    }

    #[test]
    fn from_name_rejects_unknown_names() {
        assert_eq!(CameraMode::from_name(""), None);
        assert_eq!(CameraMode::from_name("Chase"), None);
        assert_eq!(CameraMode::from_name("heli"), None);
    }

    #[test]
    fn drone_zero_is_behind_rider() {
        let frame = drone_frame(0.0);
        assert!((frame.right_m - 0.0).abs() < 1.0e-4);
        assert!((frame.back_m - DRONE_RADIUS_M).abs() < 1.0e-4);
        assert!((frame.up_m - DRONE_HEIGHT_M).abs() < 1.0e-4);
        assert!((frame.look_up_m - 1.15).abs() < 1.0e-4);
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
        assert!(heli.look_ahead_m > 0.0);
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
        let west_of_pi = std::f32::consts::PI - 0.1;
        let _ = yaw.follow(west_of_pi, 0.0, TRAIL_CAMERA_YAW_TAU_S);
        let east_of_neg_pi = -std::f32::consts::PI + 0.1;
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
}
