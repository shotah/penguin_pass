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
}
