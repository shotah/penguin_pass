//! Chase, handlebar, drone, and helicopter cameras.
//!
//! Smoothing is an exponential decay on `delta`, so the lag stays the same at
//! any frame rate and does not oscillate.

use godot::classes::{Camera3D, INode3D, Node3D};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_view::camera::{self, AerialFrame, CameraMode};

const CHASE_LAMBDA: f64 = 7.5;
const LOOK_LAMBDA: f64 = 9.0;
/// Steady-state chase lag is speed / `CHASE_LAMBDA`: 1.1 m at 30 km/h and
/// 2.9 m at 79 km/h, on top of the 3.05 m offset. Past this the rider on
/// the descent shrinks by more than about a quarter.
const CHASE_LAG_CAP_M: f32 = 2.4;

/// Camera that follows a rider transform. Not parented to the bike, so the
/// smoother is the only motion on top of the rider.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct CameraRig {
    base: Base<Node3D>,
    camera: Option<Gd<Camera3D>>,
    smoothed_pos: Vector3,
    smoothed_look: Vector3,
    initialized: bool,
    mode: CameraMode,
    drone_orbit: f32,
}

#[godot_api]
impl INode3D for CameraRig {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            camera: None,
            smoothed_pos: Vector3::ZERO,
            smoothed_look: Vector3::FORWARD,
            initialized: false,
            mode: CameraMode::Chase,
            drone_orbit: 0.0,
        }
    }

    fn ready(&mut self) {
        if self.camera.is_some() {
            return;
        }
        let mut camera = Camera3D::new_alloc();
        camera.set_name("Camera");
        camera.set_current(true);
        camera.set_fov(58.0);
        camera.set_near(0.08);
        camera.set_far(18_000.0);
        self.base_mut().add_child(&camera);
        self.camera = Some(camera);
    }
}

impl CameraRig {
    /// Move toward the rig described by `rider_global`.
    ///
    /// `dt` of zero snaps. Switching camera mode snaps, so the lens does not
    /// travel through the rider.
    pub fn follow(
        &mut self,
        rider_global: Transform3D,
        dt: f64,
        mode: CameraMode,
        title_frame: bool,
    ) {
        let entering_drone = mode == CameraMode::Drone && self.mode != CameraMode::Drone;
        if mode != self.mode {
            self.mode = mode;
            self.initialized = false;
        }
        if entering_drone {
            self.drone_orbit = 0.0;
            self.initialized = false;
        }
        let (desired_pos, desired_look, fov) = if title_frame && mode == CameraMode::Chase {
            // Left of the rider, looking back at them, so the title menu
            // (left side) does not cover the bike.
            (
                point(rider_global, Vector3::new(-3.4, 1.7, 4.2)),
                point(rider_global, Vector3::new(0.2, 0.85, 0.0)),
                50.0,
            )
        } else if mode == CameraMode::Handlebar {
            // Above the hoods, aimed so the bars sit just over the console
            // (the bottom 23% of the frame) and the road still fills the view.
            // Far enough back, and high enough, that both arms and the bars
            // stay inside a 16:9 frame as well as the 16:10 window.
            (
                point(rider_global, Vector3::new(0.0, 1.62, 1.55)),
                point(rider_global, Vector3::new(0.0, 1.05, -5.5)),
                66.0,
            )
        } else if mode == CameraMode::Drone {
            let frame = camera::drone_frame(self.drone_orbit);
            aerial_pose(rider_global, &frame)
        } else if mode == CameraMode::Helicopter {
            let frame = camera::helicopter_frame();
            aerial_pose(rider_global, &frame)
        } else {
            // Close and a little low. A high, distant camera turned the 6 m
            // road into a black wedge that filled the frame.
            (
                point(rider_global, Vector3::new(0.7, 1.48, 3.05)),
                // Ahead of the front wheel, a little above the road. The
                // higher aim sits the rider lower so the head clears the
                // top chips and the climb panel. The wheels stay above the
                // console band.
                point(rider_global, Vector3::new(0.0, 0.36, -1.2)),
                50.0,
            )
        };
        // The handlebar camera rides on the bike. Smoothing its position
        // leaves it behind the rider's back at speed.
        let snap = !self.initialized || dt <= 0.0 || mode == CameraMode::Handlebar || title_frame;
        if snap {
            self.smoothed_pos = desired_pos;
            self.smoothed_look = desired_look;
            self.initialized = true;
        } else {
            let pos_blend = 1.0 - (-dt * CHASE_LAMBDA).exp();
            let look_blend = 1.0 - (-dt * LOOK_LAMBDA).exp();
            self.smoothed_pos = self.smoothed_pos.lerp(desired_pos, pos_blend as f32);
            self.smoothed_look = self.smoothed_look.lerp(desired_look, look_blend as f32);
            let behind = desired_pos - self.smoothed_pos;
            let lag = behind.length();
            if lag > CHASE_LAG_CAP_M {
                self.smoothed_pos = desired_pos - behind * (CHASE_LAG_CAP_M / lag);
            }
        }
        if mode == CameraMode::Drone && dt > 0.0 {
            self.drone_orbit = camera::advance_drone_orbit(self.drone_orbit, dt);
        }
        let pos = self.smoothed_pos;
        let look = self.smoothed_look;
        if let Some(camera) = self.camera.as_mut() {
            camera.set_fov(fov);
            camera.look_at_from_position(pos, look);
        }
    }

    /// World-space transform and lens of the active ride camera.
    pub fn active_camera_state(&self) -> Option<(Transform3D, f32, f32, f32)> {
        self.camera.as_ref().map(|cam| {
            (
                cam.get_global_transform(),
                cam.get_fov(),
                cam.get_near(),
                cam.get_far(),
            )
        })
    }
}

fn point(transform: Transform3D, local: Vector3) -> Vector3 {
    transform.origin + transform.basis * local
}

fn aerial_pose(rider_global: Transform3D, frame: &AerialFrame) -> (Vector3, Vector3, f32) {
    let origin = rider_global.origin;
    let facing = unit_or(rider_global.basis * Vector3::FORWARD, Vector3::FORWARD);
    let heading = unit_or(Vector3::new(facing.x, 0.0, facing.z), Vector3::FORWARD);
    let right = crate::road::flat_right(heading);
    let pos = origin + right * frame.right_m + Vector3::UP * frame.up_m - heading * frame.back_m;
    let look = origin
        + right * frame.look_right_m
        + Vector3::UP * frame.look_up_m
        + facing * frame.look_ahead_m;
    (pos, look, frame.fov)
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}
