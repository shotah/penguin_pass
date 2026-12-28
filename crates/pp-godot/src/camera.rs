//! Chase, handlebar, drone, and helicopter cameras.
//!
//! Smoothing is an exponential decay on `delta`, so the lag stays the same at
//! any frame rate and does not oscillate.

use godot::classes::{AudioListener3D, Camera3D, INode3D, Node3D};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_view::camera::{
    self, AerialFrame, CameraMode, ChaseContext, ChaseState, ExpFollow, FreeLook, ScenicDirector,
};

const CHASE_ROLL_TAU_S: f32 = 0.45;
const CHASE_LAMBDA: f64 = 7.5;
const LOOK_LAMBDA: f64 = 9.0;
const FOV_LAMBDA: f64 = 6.5;
/// Steady-state chase lag is speed / `CHASE_LAMBDA`: 1.1 m at 30 km/h and
/// 2.9 m at 79 km/h, on top of the 3.05 m offset. Past this the rider on
/// the descent shrinks by more than about a quarter.
const CHASE_LAG_CAP_M: f32 = 2.4;

/// Road-banked chase camera overrides computed on the frame loop.
#[derive(Clone, Copy, Debug, Default)]
pub struct ChaseDynamics {
    pub bank_rad: f32,
    pub corner_lean_rad: f32,
    pub gallery_up_cap_m: Option<f32>,
}

/// Fixed framing for title and rider-customization menus.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MenuFrame {
    None,
    Title,
    RiderShowcase,
}

/// Camera that follows a rider transform. Not parented to the bike, so the
/// smoother is the only motion on top of the rider.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct CameraRig {
    base: Base<Node3D>,
    camera: Option<Gd<Camera3D>>,
    listener: Option<Gd<AudioListener3D>>,
    smoothed_pos: Vector3,
    smoothed_look: Vector3,
    smoothed_fov: f32,
    boost_fov_deg: f32,
    initialized: bool,
    mode: CameraMode,
    drone_orbit: f32,
    chase: ChaseState,
    chase_roll: ExpFollow,
    scenic: ScenicDirector,
    free_look: FreeLook,
    was_looking_back: bool,
}

#[godot_api]
impl INode3D for CameraRig {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            camera: None,
            listener: None,
            smoothed_pos: Vector3::ZERO,
            smoothed_look: Vector3::FORWARD,
            smoothed_fov: 50.0,
            boost_fov_deg: 0.0,
            initialized: false,
            mode: CameraMode::Chase,
            drone_orbit: 0.0,
            chase: ChaseState::new(),
            chase_roll: ExpFollow::new(),
            scenic: ScenicDirector::new(),
            free_look: FreeLook::new(),
            was_looking_back: false,
        }
    }

    fn ready(&mut self) {
        if self.camera.is_some() {
            return;
        }
        let mut camera = Camera3D::new_alloc();
        camera.set_name("Camera");
        camera.set_current(true);
        camera.set_fov(65.0);
        camera.set_near(0.08);
        camera.set_far(18_000.0);
        let mut listener = AudioListener3D::new_alloc();
        listener.set_name("RideListener");
        camera.add_child(&listener);
        self.base_mut().add_child(&camera);
        listener.make_current();
        self.camera = Some(camera);
        self.listener = Some(listener);
    }
}

impl CameraRig {
    /// Subtle additive FOV boost for an active powerup, in degrees.
    pub fn set_boost_fov(&mut self, deg: f32) {
        self.boost_fov_deg = if deg.is_finite() {
            deg.clamp(0.0, 12.0)
        } else {
            0.0
        };
    }

    pub fn add_free_look(&mut self, delta_yaw_rad: f32, delta_pitch_rad: f32) {
        self.free_look.add_delta(delta_yaw_rad, delta_pitch_rad);
    }

    pub fn reset_free_look(&mut self) {
        self.free_look.reset();
        self.was_looking_back = false;
    }

    pub fn set_looking_back(&mut self, active: bool) {
        self.free_look.set_looking_back(active);
    }

    /// Move toward the rig described by `rider_global`.
    ///
    /// `dt` of zero snaps. Switching camera mode snaps, so the lens does not
    /// travel through the rider.
    pub fn follow(
        &mut self,
        rider_global: Transform3D,
        dt: f64,
        mode: CameraMode,
        menu_frame: MenuFrame,
        ctx: &ChaseContext,
        dynamics: Option<ChaseDynamics>,
    ) {
        let menu_shot = menu_frame != MenuFrame::None;
        let entering_drone = mode == CameraMode::Drone && self.mode != CameraMode::Drone;
        if mode != self.mode {
            self.mode = mode;
            self.chase.reset();
            self.chase_roll.reset();
            self.scenic.reset();
            self.free_look.reset();
            self.was_looking_back = false;
            self.initialized = false;
        }
        if entering_drone {
            self.drone_orbit = 0.0;
            self.initialized = false;
        }
        if dt > 0.0 && !menu_shot {
            self.free_look.step(dt);
        }

        let mut force_snap = false;
        if self.free_look.looking_back != self.was_looking_back {
            force_snap = true;
        }
        self.was_looking_back = self.free_look.looking_back;

        let (desired_pos, desired_look, fov, roll_rad) =
            if menu_frame == MenuFrame::Title && mode == CameraMode::Chase {
                // Left of the rider, looking back at them, so the title menu
                // (left side) does not cover the bike.
                (
                    point(rider_global, Vector3::new(-3.4, 1.7, 4.2)),
                    point(rider_global, Vector3::new(0.2, 0.85, 0.0)),
                    50.0,
                    0.0,
                )
            } else if menu_frame == MenuFrame::RiderShowcase && mode == CameraMode::Chase {
                // Front-right close-up: rider and drive-side bike on the right half
                // of the frame, clear of the left menu panel.
                (
                    point(rider_global, Vector3::new(2.08, 1.28, -2.38)),
                    point(rider_global, Vector3::new(0.54, 0.84, 0.24)),
                    40.0,
                    0.0,
                )
            } else if mode == CameraMode::Handlebar {
                let cam_local = Vector3::new(0.0, 1.62, 1.55);
                let mut look_local = Vector3::new(0.0, 1.05, -5.5);
                if !menu_shot && self.free_look.is_active() {
                    let (yaw, pitch) = self.free_look.handlebar_angles();
                    look_local = rotate_handlebar_look(cam_local, look_local, yaw, pitch);
                }
                let hb_speed_t = ((ctx.speed_mps - 2.0) / (20.0 - 2.0)).clamp(0.0, 1.0);
                let hb_fov = 72.0 + hb_speed_t * 6.0;
                (
                    point(rider_global, cam_local),
                    point(rider_global, look_local),
                    hb_fov,
                    0.0,
                )
            } else if mode == CameraMode::Chase {
                let mut frame = self.chase.frame(ctx, dt);
                if !ctx.is_trail
                    && let Some(chase) = dynamics
                {
                    let roll_target = camera::chase_corner_roll_rad(
                        chase.bank_rad,
                        chase.corner_lean_rad,
                        ctx.speed_mps,
                    );
                    frame.roll_rad = self.chase_roll.follow(roll_target, dt, CHASE_ROLL_TAU_S);
                    if let Some(cap) = chase.gallery_up_cap_m {
                        frame.up_m = frame.up_m.min(cap);
                    }
                }
                if !menu_shot && self.free_look.is_active() {
                    frame = self.free_look.apply_to_aerial(frame);
                }
                aerial_pose(rider_global, &frame)
            } else if mode == CameraMode::Scenic {
                let (mut frame, did_cut) = self.scenic.step(dt, ctx.viaduct_weight);
                if did_cut {
                    force_snap = true;
                }
                if !menu_shot && self.free_look.is_active() {
                    frame = self.free_look.apply_to_aerial(frame);
                }
                aerial_pose(rider_global, &frame)
            } else if mode == CameraMode::Drone {
                let mut frame = camera::drone_frame(self.drone_orbit);
                if !menu_shot && self.free_look.is_active() {
                    frame = self.free_look.apply_to_aerial(frame);
                }
                aerial_pose(rider_global, &frame)
            } else {
                let mut frame = if mode == CameraMode::HelicopterBack {
                    camera::helicopter_back_frame()
                } else {
                    camera::helicopter_frame()
                };
                if !menu_shot && self.free_look.is_active() {
                    frame = self.free_look.apply_to_aerial(frame);
                }
                aerial_pose(rider_global, &frame)
            };
        let extra_fov = if menu_shot {
            0.0
        } else if matches!(
            mode,
            CameraMode::Scenic
                | CameraMode::Drone
                | CameraMode::Helicopter
                | CameraMode::HelicopterBack
        ) {
            self.boost_fov_deg * 0.35
        } else {
            self.boost_fov_deg
        };
        let target_fov = fov + extra_fov;
        let snap_fov = !self.initialized || dt <= 0.0 || menu_shot || force_snap;
        // The handlebar camera rides on the bike. Smoothing its position
        // leaves it behind the rider's back at speed.
        let snap = !self.initialized
            || dt <= 0.0
            || mode == CameraMode::Handlebar
            || menu_shot
            || force_snap;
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
        if snap_fov {
            self.smoothed_fov = target_fov;
        } else {
            let fov_blend = (1.0 - (-dt * FOV_LAMBDA).exp()) as f32;
            self.smoothed_fov += (target_fov - self.smoothed_fov) * fov_blend;
        }
        if mode == CameraMode::Drone && dt > 0.0 {
            self.drone_orbit = camera::advance_drone_orbit(self.drone_orbit, dt);
        }
        let pos = self.smoothed_pos;
        let look = self.smoothed_look;
        let applied_fov = self.smoothed_fov;
        if let Some(camera) = self.camera.as_mut() {
            camera.set_fov(applied_fov);
            apply_look_with_roll(camera, pos, look, roll_rad);
        }
        if let Some(listener) = self.listener.as_mut()
            && !listener.is_current()
        {
            listener.make_current();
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

fn rotate_handlebar_look(cam: Vector3, look: Vector3, yaw: f32, pitch: f32) -> Vector3 {
    let mut offset = look - cam;
    let cos_p = pitch.cos();
    let sin_p = pitch.sin();
    let y = offset.y * cos_p - offset.z * sin_p;
    let z = offset.y * sin_p + offset.z * cos_p;
    offset.y = y;
    offset.z = z;
    let cos_y = yaw.cos();
    let sin_y = yaw.sin();
    let x = offset.x * cos_y - offset.z * sin_y;
    let z2 = offset.x * sin_y + offset.z * cos_y;
    offset.x = x;
    offset.z = z2;
    cam + offset
}

fn aerial_pose(rider_global: Transform3D, frame: &AerialFrame) -> (Vector3, Vector3, f32, f32) {
    let origin = rider_global.origin;
    let facing = unit_or(rider_global.basis * Vector3::FORWARD, Vector3::FORWARD);
    let heading = unit_or(Vector3::new(facing.x, 0.0, facing.z), Vector3::FORWARD);
    let right = crate::road::flat_right(heading);
    let pos = origin + right * frame.right_m + Vector3::UP * frame.up_m - heading * frame.back_m;
    let look_dir = unit_or(
        heading.lerp(facing, frame.look_slope_follow.clamp(0.0, 1.0)),
        heading,
    );
    let look = origin
        + right * frame.look_right_m
        + Vector3::UP * frame.look_up_m
        + look_dir * frame.look_ahead_m;
    (pos, look, frame.fov, frame.roll_rad)
}

fn apply_look_with_roll(camera: &mut Gd<Camera3D>, pos: Vector3, look: Vector3, roll_rad: f32) {
    if roll_rad.abs() < 1.0e-5 {
        camera.look_at_from_position(pos, look);
        return;
    }
    let forward = unit_or(look - pos, Vector3::FORWARD);
    let up = Vector3::UP;
    let right = unit_or(forward.cross(up), Vector3::RIGHT);
    let rolled_up = (up * roll_rad.cos() + right * roll_rad.sin()).normalized();
    camera
        .look_at_from_position_ex(pos, look)
        .up(rolled_up)
        .done();
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}
