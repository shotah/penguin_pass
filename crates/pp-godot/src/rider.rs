//! Road bike and rider.
//!
//! The meshes and the pose come from `pp-rider`, which knows nothing about
//! Godot. This file turns its surfaces into one `ArrayMesh` per part once,
//! in `ready`, and sets one transform per part in [`Rider::place`]. Wheels
//! spin with distance. Cranks and legs follow cadence and hold still when
//! cadence is missing or zero.

use std::rc::Rc;

use godot::classes::base_material_3d::{DepthDrawMode, Transparency};
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::line_base_3d::{MaterialMode, MeshAlignment, TilingMode};
use godot::classes::mesh::{ArrayType, PrimitiveType};
use godot::classes::trail_3d::LimitMode;
use godot::classes::{
    ArrayMesh, Curve, Gradient, INode3D, Material, MeshInstance3D, Node3D, Shader, ShaderMaterial,
    StandardMaterial3D, Trail3D,
};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_rider::{
    BikeKind, KitPattern, Part, PartId, Pose, PoseInput, RideAnimator, RideSample, RiderModel,
    RiderPreset, RiderStyle,
};
use pp_view::arcade::BoostVisual;

use crate::assets::{Catalog, NamedPart};
use crate::mesh_util::standard_material;

/// Where the model's road contact sits in the node, in meters.
///
/// `Game` places this node 0.06 m above the course line and the road ribbon
/// is drawn 0.08 m above it, so the tyres stand 0.02 m above the node origin.
const MODEL_ORIGIN: Vector3 = Vector3::new(0.0, 0.02, 0.0);

/// A camera closer to the rider's eyes than this does not draw the head or
/// the torso, in meters. At rest on the bike the handlebar camera is 0.3 to
/// 0.5 m from them, depending on the posture; the chase camera is 3.5 m
/// away or more.
const CLOSE_CAMERA_M: f32 = 0.75;

/// The parts a camera at the rider's head would look out through.
const HIDDEN_FROM_CLOSE_CAMERA: [PartId; 2] = [PartId::Head, PartId::Torso];

/// What the game told the rider about the ride, for the next [`Rider::place`].
#[derive(Clone, Copy)]
struct RideState {
    /// Power over FTP. `None` when the FTP is not a usable number.
    power_ratio: Option<f32>,
    grade_pct: f32,
    speed_mps: f32,
}

/// The cyclist and the bike. Origin sits on the road. The mesh faces local -Z.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct Rider {
    base: Base<Node3D>,
    model: Option<RiderModel>,
    /// One node per [`PartId`], in `PartId::ALL` order.
    parts: Vec<Gd<MeshInstance3D>>,
    animator: RideAnimator,
    ride: Option<RideState>,
    cadence_override: Option<f32>,
    input: PoseInput,
    /// Eye position and facing in this node's space.
    eye: Vector3,
    eye_forward: Vector3,
    hidden_from_camera: bool,
    built: bool,
    /// Pale blue, no shadow. Set before the node enters the tree.
    ghost: bool,
    /// When false, every rider mesh skips the shadow pass.
    casts_shadow: bool,
    /// Opacity for remote humans when the network sample is stale.
    draw_alpha: f32,
    /// [`RiderPreset::id`] of the meshes in the tree. `nils` until a preset is chosen.
    preset_id: String,
    /// Kit id. `default` keeps the preset's own colours.
    kit_id: String,
    /// Cosmetic frame id from [`BikeKind`].
    bike_id: String,
    /// Body-anchored 3D powerup visuals (distinct per Feather / Aero / Burst).
    boost_fx: Option<BoostFxRig>,
    boost_anchors: BoostAnchors,
    boost_wanted: bool,
    catalog: Option<Rc<Catalog>>,
    /// Kit-painted surface overrides per top-level part, in `parts` order.
    base_materials: Vec<Vec<(i32, Gd<Material>)>>,
    saddle_materials: Option<Vec<(i32, Gd<Material>)>>,
    cockpit_materials: Option<Vec<(i32, Gd<Material>)>>,
}

#[godot_api]
impl INode3D for Rider {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            model: None,
            parts: Vec::new(),
            animator: RideAnimator::new(),
            ride: None,
            cadence_override: None,
            input: PoseInput::default(),
            eye: Vector3::new(0.0, 1.5, -0.4),
            eye_forward: Vector3::FORWARD,
            hidden_from_camera: false,
            built: false,
            ghost: false,
            casts_shadow: true,
            draw_alpha: 1.0,
            preset_id: String::from(RiderPreset::nils().id),
            kit_id: String::from("default"),
            bike_id: BikeKind::default().id().to_owned(),
            boost_fx: None,
            boost_anchors: BoostAnchors::default(),
            boost_wanted: false,
            catalog: None,
            base_materials: Vec::new(),
            saddle_materials: None,
            cockpit_materials: None,
        }
    }

    fn ready(&mut self) {
        if self.built {
            return;
        }
        self.built = true;
        self.assemble();
        if !self.ghost && self.base().get_name() == "Rider" {
            self.ensure_boost_fx();
        }
    }

    /// Runs after `Game::process` has moved the camera for this frame.
    fn process(&mut self, _delta: f64) {
        self.hide_from_a_close_camera();
    }
}

#[godot_api]
impl Rider {
    /// World position of the rider origin.
    #[func]
    pub fn rider_origin(&self) -> Vector3 {
        self.base().get_global_position()
    }

    /// Wheel rotation, radians, from distance traveled.
    #[func]
    pub fn wheel_angle(&self) -> f64 {
        self.animator.wheel_angle_rad()
    }

    /// Crank rotation, radians. Stationary when cadence is 0 or missing.
    #[func]
    pub fn crank_angle(&self) -> f64 {
        self.animator.crank_angle_rad()
    }

    /// Tell the rider about the ride, for the next [`Rider::place`].
    ///
    /// `power_w` over `ftp_w` sets how hard the upper body works. `grade_pct`
    /// (percent, positive uphill) and `speed_mps` decide when the rider
    /// stands on the pedals and when they tuck. Call it every frame, just
    /// before `place`. When it is not called, `place` reads the grade from
    /// the tangent, estimates the speed from the distance, and guesses the
    /// effort from the cadence and the grade.
    #[func]
    pub fn set_ride_state(&mut self, power_w: f32, ftp_w: f32, grade_pct: f32, speed_mps: f32) {
        let power_ratio = (ftp_w.is_finite() && ftp_w >= 1.0 && power_w.is_finite())
            .then(|| power_w.max(0.0) / ftp_w);
        self.ride = Some(RideState {
            power_ratio,
            grade_pct,
            speed_mps,
        });
    }

    /// World position of the rider's eyes, for a first-person camera.
    #[func]
    pub fn eye_position(&self) -> Vector3 {
        self.base().get_global_transform() * self.eye
    }

    /// Unit vector the rider's head faces, in world space.
    #[func]
    pub fn eye_forward(&self) -> Vector3 {
        unit_or(
            self.base().get_global_transform().basis * self.eye_forward,
            Vector3::FORWARD,
        )
    }

    /// Out-of-saddle blend this frame. 0 is seated, 1 is standing.
    #[func]
    pub fn stand_blend(&self) -> f64 {
        f64::from(self.input.stand)
    }

    /// Tuck blend this frame. 0 is on the hoods, 1 is in the drops.
    #[func]
    pub fn tuck_blend(&self) -> f64 {
        f64::from(self.input.tuck)
    }

    /// Steering angle this frame, in radians. Positive is to the rider's right.
    #[func]
    pub fn steer_angle(&self) -> f64 {
        f64::from(self.input.steer_rad)
    }

    /// How hard the rider is shown working this frame, 0 to 1.
    #[func]
    pub fn effort(&self) -> f64 {
        f64::from(self.input.effort)
    }

    /// Use `rpm` in place of the cadence `place` is given, so a picture can
    /// show a slow grind while the simulated rider spins. Negative clears it.
    #[func]
    pub fn debug_override_cadence(&mut self, rpm: f64) {
        self.cadence_override = (rpm >= 0.0).then_some(rpm as f32);
    }

    /// Switch to the rider preset `id` (`nils`, `sigrid`, …).
    ///
    /// Godot name for [`Rider::set_preset`]. Unknown ids do nothing.
    #[func(rename = set_preset)]
    pub fn set_preset_gd(&mut self, id: GString) -> bool {
        self.set_preset(&id.to_string())
    }

    /// Godot name for [`Rider::set_bike`]. Unknown ids do nothing.
    #[func(rename = set_bike)]
    pub fn set_bike_gd(&mut self, id: GString) -> bool {
        self.set_bike(&id.to_string())
    }

    /// Draw this rider as the ghost: pale blue, see-through, no shadow.
    ///
    /// Call it before the node is added to the tree.
    #[func]
    pub fn mark_ghost(&mut self) {
        self.ghost = true;
        if self.built {
            self.apply_ghost();
        }
    }

    /// Id of the preset currently shown.
    ///
    /// Godot name for [`Rider::preset_id`].
    #[func(rename = preset_id)]
    pub fn preset_id_gd(&self) -> GString {
        GString::from(self.preset_id())
    }
}

impl Rider {
    /// Asset library used to load authored bike and rider meshes.
    pub fn set_catalog(&mut self, catalog: Rc<Catalog>) {
        self.catalog = Some(catalog);
    }

    /// Position and roll the node without advancing the ride pose.
    pub(crate) fn move_to(&mut self, position: Vector3, tangent: Vector3, lean: f32) -> Vector3 {
        let forward = unit_or(tangent, Vector3::FORWARD);
        let up = if forward.dot(Vector3::UP).abs() > 0.95 {
            Vector3::RIGHT
        } else {
            Vector3::UP
        };
        self.base_mut()
            .look_at_from_position_ex(position, position + forward)
            .up(up)
            .done();
        self.base_mut().rotate_object_local(Vector3::FORWARD, lean);
        forward
    }

    /// Place the bike, spin the wheels, and pose the rider.
    ///
    /// `lean` rolls the frame into the turn. Positive rolls to the rider's
    /// right, and the bars turn a little the same way. A `dt` of zero is a
    /// cut: nothing turns and the posture jumps to where the ride puts it.
    pub fn place(
        &mut self,
        position: Vector3,
        tangent: Vector3,
        distance_m: f64,
        cadence_rpm: Option<f32>,
        dt: f64,
        lean: f32,
    ) {
        let forward = self.move_to(position, tangent, lean);

        let ride = self.ride.take();
        let sample = RideSample {
            distance_m,
            cadence_rpm: self.cadence_override.or(cadence_rpm),
            lean_rad: lean,
            grade_pct: ride.map_or_else(|| grade_pct(forward), |ride| ride.grade_pct),
            speed_mps: ride.map(|ride| ride.speed_mps),
            power_ratio: ride.and_then(|ride| ride.power_ratio),
        };
        self.input = self.animator.step(&sample, dt);
        self.pose_parts();
        if dt <= 0.0
            && let Some(fx) = self.boost_fx.as_mut()
        {
            fx.clear_road_wakes();
        }
    }

    /// Give every part its transform for the current pose input.
    fn pose_parts(&mut self) {
        let Some(model) = self.model.as_ref() else {
            return;
        };
        let pose = model.pose(&self.input);
        for (node, transform) in self.parts.iter_mut().zip(&pose.transforms) {
            let [x, y, z, origin] = transform.to_cols().map(vector);
            node.set_transform(Transform3D::new(
                Basis::from_cols(x, y, z),
                origin + MODEL_ORIGIN,
            ));
        }
        self.eye = vector(pose.anchors.eye) + MODEL_ORIGIN;
        self.eye_forward = vector(pose.anchors.eye_forward);
        self.boost_anchors = BoostAnchors::from_pose(&pose);
        if self.boost_wanted {
            self.sync_boost_anchors();
        }
    }

    /// Draw only the shadow of the head and the torso while the camera is
    /// at the rider's head.
    ///
    /// The handlebar camera sits in the rider's chest. Seated, it looks out
    /// between the arms. A tucked rider lowers the collar and the helmet into
    /// its view, and a camera at the eyes is inside the head.
    fn hide_from_a_close_camera(&mut self) {
        let camera = self
            .base()
            .get_viewport()
            .and_then(|viewport| viewport.get_camera_3d());
        let Some(camera) = camera else {
            return;
        };
        let eye = self.base().get_global_transform() * self.eye;
        let hidden = camera.get_global_position().distance_to(eye) < CLOSE_CAMERA_M;
        if hidden == self.hidden_from_camera {
            return;
        }
        self.hidden_from_camera = hidden;
        self.apply_close_camera_part_shadows();
        self.sync_boost_visibility();
    }

    fn apply_close_camera_part_shadows(&mut self) {
        let close = self.hidden_from_camera;
        for part in HIDDEN_FROM_CLOSE_CAMERA {
            let setting = if close {
                ShadowCastingSetting::SHADOWS_ONLY
            } else if self.casts_shadow && !self.ghost {
                ShadowCastingSetting::ON
            } else {
                ShadowCastingSetting::OFF
            };
            if let Some(node) = self.parts.get_mut(part.index()) {
                node.set_cast_shadows_setting(setting);
            }
        }
    }

    fn apply_casts_shadow_to_meshes(&mut self) {
        if self.ghost {
            return;
        }
        let casts = self.casts_shadow;
        let close = self.hidden_from_camera;
        let child_setting = if casts {
            ShadowCastingSetting::ON
        } else {
            ShadowCastingSetting::OFF
        };
        for (index, node) in self.parts.iter_mut().enumerate() {
            let id = PartId::ALL[index];
            let setting = if !casts {
                ShadowCastingSetting::OFF
            } else if close && HIDDEN_FROM_CLOSE_CAMERA.contains(&id) {
                ShadowCastingSetting::SHADOWS_ONLY
            } else {
                ShadowCastingSetting::ON
            };
            node.set_cast_shadows_setting(setting);
            if id == PartId::Frame
                && let Some(mut saddle) = node.try_get_node_as::<MeshInstance3D>("saddle")
            {
                saddle.set_cast_shadows_setting(child_setting);
            } else if id == PartId::ForkBars
                && let Some(mut cockpit) = node.try_get_node_as::<MeshInstance3D>("cockpit")
            {
                cockpit.set_cast_shadows_setting(child_setting);
            }
        }
    }

    /// Drive the body-anchored 3D powerup visuals and the Aero / Burst road wakes.
    pub fn set_boost_visual(&mut self, visual: BoostVisual) {
        if self.ghost || !visual.is_visible() {
            self.boost_wanted = false;
            self.sync_boost_visibility();
            return;
        }
        self.ensure_boost_fx();
        self.boost_wanted = true;

        let [ar, ag, ab] = visual.accent_rgb;
        let [sr, sg, sb] = visual.secondary_rgb;
        let accent = Color::from_rgb(ar, ag, ab).to_variant();
        let secondary = Color::from_rgb(sr, sg, sb).to_variant();
        let intensity = visual.intensity.to_variant();
        let pulse = visual.pulse.to_variant();
        let phase = visual.phase_s.to_variant();
        let flow = visual.flow_speed.to_variant();

        if let Some(fx) = self.boost_fx.as_mut() {
            fx.select_kind(visual.kind);
            fx.apply_anchors(&self.boost_anchors);
            fx.set_uniforms(&accent, &secondary, &intensity, &pulse, &phase, &flow);
        }
        self.sync_boost_visibility();
    }

    fn sync_boost_anchors(&mut self) {
        if let Some(fx) = self.boost_fx.as_mut() {
            fx.apply_anchors(&self.boost_anchors);
        }
    }

    fn sync_boost_visibility(&mut self) {
        let show = self.boost_wanted && !self.hidden_from_camera && !self.ghost;
        if let Some(fx) = self.boost_fx.as_mut() {
            if fx.root.is_visible() != show {
                fx.root.set_visible(show);
            }
            fx.sync_road_wakes(show);
        }
    }

    fn ensure_boost_fx(&mut self) {
        if self.boost_fx.is_some() {
            return;
        }
        let fx = BoostFxRig::build();
        self.base_mut().add_child(&fx.root);
        self.boost_fx = Some(fx);
    }

    /// Id of the preset currently shown, such as `nils` or `sigrid`.
    pub fn preset_id(&self) -> &str {
        self.preset_id.as_str()
    }

    /// Switch to the preset `id`.
    ///
    /// Returns false when `id` is not a [`RiderPreset`]. The meshes are
    /// rebuilt in place, and the old nodes and materials are freed. Calling
    /// it again with the same id does not rebuild. Before the node is ready
    /// the choice is stored and used when the meshes are first built.
    pub fn set_preset(&mut self, id: &str) -> bool {
        let Some(preset) = RiderPreset::get(id) else {
            return false;
        };
        if self.preset_id == preset.id && self.model.is_some() {
            return true;
        }
        self.preset_id = preset.id.to_owned();
        if self.built {
            self.discard_meshes();
            self.assemble();
        }
        true
    }

    /// Turn rider mesh shadows on or off. Ghost riders and boost FX ignore this.
    pub fn set_casts_shadow(&mut self, casts: bool) {
        if self.ghost || self.casts_shadow == casts {
            return;
        }
        self.casts_shadow = casts;
        self.apply_casts_shadow_to_meshes();
    }

    /// Dim or restore the mesh. Ghost riders ignore this. Alpha 1.0 clears overrides.
    pub fn set_draw_alpha(&mut self, alpha: f32) {
        if self.ghost {
            return;
        }
        let alpha = alpha.clamp(0.0, 1.0);
        if (self.draw_alpha - alpha).abs() < f32::EPSILON {
            return;
        }
        self.draw_alpha = alpha;
        if alpha >= 1.0 - f32::EPSILON {
            self.clear_draw_alpha_overrides();
        } else {
            self.apply_draw_alpha(alpha);
        }
    }

    /// Id of the cosmetic bicycle frame currently shown.
    pub fn bike_id(&self) -> &str {
        self.bike_id.as_str()
    }

    /// Switch to the bicycle frame `id`.
    ///
    /// Returns false when `id` is not a [`BikeKind`]. The meshes are rebuilt in
    /// place when the rider is already built. Before the node is ready the
    /// choice is stored and used when the meshes are first built.
    pub fn set_bike(&mut self, id: &str) -> bool {
        let bike = BikeKind::get(id);
        if bike.id() != id {
            return false;
        }
        if self.bike_id == id && self.model.is_some() {
            return true;
        }
        self.bike_id = id.to_owned();
        if self.built {
            self.discard_meshes();
            self.assemble();
        }
        true
    }

    /// Lay `kit_id` over the current rider. Unknown ids keep the rider's colours.
    pub fn set_kit(&mut self, kit_id: &str) {
        let kit_id = if kit_id.trim().is_empty() {
            "default"
        } else {
            kit_id
        };
        if self.kit_id == kit_id && self.model.is_some() {
            return;
        }
        self.kit_id = kit_id.to_owned();
        if self.built {
            self.discard_meshes();
            self.assemble();
        }
    }

    /// Drop the part nodes so a new preset can take their place.
    ///
    /// `free` releases the node now. The mesh and its materials go with it,
    /// which is what the quit-time leak check is looking for.
    fn discard_meshes(&mut self) {
        self.model = None;
        self.hidden_from_camera = false;
        self.base_materials.clear();
        self.saddle_materials = None;
        self.cockpit_materials = None;
        for node in std::mem::take(&mut self.parts) {
            self.base_mut().remove_child(&node);
            node.free();
        }
    }

    /// Build one mesh node per part. Surfaces that share a look share a material.
    fn assemble(&mut self) {
        let preset = RiderPreset::get(&self.preset_id).unwrap_or_else(RiderPreset::nils);
        let style = pp_rider::Kit::get(&self.kit_id).paint(preset.style);
        let bike = BikeKind::get(&self.bike_id);
        self.base_materials.clear();
        self.saddle_materials = None;
        self.cockpit_materials = None;
        if self.try_assemble_from_glb(&preset, &style, bike) {
            self.pose_parts();
            if self.ghost {
                self.apply_ghost();
            } else if self.draw_alpha < 1.0 - f32::EPSILON {
                self.apply_draw_alpha(self.draw_alpha);
            }
            if !self.casts_shadow {
                self.apply_casts_shadow_to_meshes();
            }
            return;
        }
        let model = RiderModel::build_with_bike(&style, &preset.build, bike);
        let mut materials: Vec<(pp_rider::Material, Gd<StandardMaterial3D>)> = Vec::new();
        for part in model.parts() {
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(part.name());
            node.set_mesh(&part_mesh(part, &mut materials));
            node.set_cast_shadows_setting(ShadowCastingSetting::ON);
            node.set_ignore_occlusion_culling(true);
            self.base_materials
                .push(capture_procedural_materials(&node));
            self.base_mut().add_child(&node);
            self.parts.push(node);
        }
        self.model = Some(model);
        self.pose_parts();
        if self.ghost {
            self.apply_ghost();
        } else if self.draw_alpha < 1.0 - f32::EPSILON {
            self.apply_draw_alpha(self.draw_alpha);
        }
        if !self.casts_shadow {
            self.apply_casts_shadow_to_meshes();
        }
    }

    fn try_assemble_from_glb(
        &mut self,
        preset: &RiderPreset,
        style: &RiderStyle,
        bike: BikeKind,
    ) -> bool {
        let Some(catalog) = self.catalog.as_ref() else {
            return false;
        };
        let bike_asset_id = format!("pp_bike_{}", bike.id().replace('-', "_"));
        let rider_asset_id = format!("pp_rider_{}", preset.id);
        let Some(bike_prop) = catalog.rider_part_prop(&bike_asset_id) else {
            return false;
        };
        let Some(rider_prop) = catalog.rider_part_prop(&rider_asset_id) else {
            return false;
        };
        let model = RiderModel::pose_only_for_reference_bike(&preset.build, bike);
        let mut jersey_shader: Option<Gd<Shader>> = None;
        let mut built: Vec<Gd<MeshInstance3D>> = Vec::new();

        for &id in PartId::ALL.iter() {
            let prop = if id.is_bike() {
                &bike_prop
            } else {
                &rider_prop
            };
            let Some(named) = find_named_part(&prop.parts, id.name()) else {
                for node in built {
                    self.base_mut().remove_child(&node);
                    node.free();
                }
                self.base_materials.clear();
                self.saddle_materials = None;
                self.cockpit_materials = None;
                return false;
            };
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(id.name());
            node.set_mesh(&named.mesh);
            if named.rest_offset != Vector3::ZERO {
                node.set_position(named.rest_offset);
            }
            node.set_cast_shadows_setting(ShadowCastingSetting::ON);
            node.set_ignore_occlusion_culling(true);
            let overrides = apply_glb_kit(&mut node, id, style, &mut jersey_shader);
            self.base_materials.push(overrides);
            if id == PartId::Frame
                && let Some(saddle) = find_named_part(&bike_prop.parts, "saddle")
            {
                let mut child = MeshInstance3D::new_alloc();
                child.set_name("saddle");
                child.set_mesh(&saddle.mesh);
                child.set_position(vector(model.saddle_offset()));
                child.set_cast_shadows_setting(ShadowCastingSetting::ON);
                child.set_ignore_occlusion_culling(true);
                self.saddle_materials = Some(apply_glb_kit(
                    &mut child,
                    PartId::Frame,
                    style,
                    &mut jersey_shader,
                ));
                node.add_child(&child);
            } else if id == PartId::ForkBars
                && let Some(cockpit) = find_named_part(&bike_prop.parts, "cockpit")
            {
                let mut child = MeshInstance3D::new_alloc();
                child.set_name("cockpit");
                child.set_mesh(&cockpit.mesh);
                child.set_position(vector(model.cockpit_offset()));
                child.set_cast_shadows_setting(ShadowCastingSetting::ON);
                child.set_ignore_occlusion_culling(true);
                self.cockpit_materials = Some(apply_glb_kit(
                    &mut child,
                    PartId::ForkBars,
                    style,
                    &mut jersey_shader,
                ));
                node.add_child(&child);
            }
            self.base_mut().add_child(&node);
            built.push(node);
        }
        self.parts = built;
        self.model = Some(model);
        true
    }

    fn clear_draw_alpha_overrides(&mut self) {
        for (node, stored) in self.parts.iter_mut().zip(&self.base_materials) {
            restore_materials(node, stored);
        }
        if let (Some(frame), Some(stored)) = (
            self.parts.get_mut(PartId::Frame.index()),
            self.saddle_materials.as_ref(),
        ) && let Some(mut saddle) = frame.try_get_node_as::<MeshInstance3D>("saddle")
        {
            restore_materials(&mut saddle, stored);
        }
        if let (Some(fork), Some(stored)) = (
            self.parts.get_mut(PartId::ForkBars.index()),
            self.cockpit_materials.as_ref(),
        ) && let Some(mut cockpit) = fork.try_get_node_as::<MeshInstance3D>("cockpit")
        {
            restore_materials(&mut cockpit, stored);
        }
    }

    fn apply_draw_alpha(&mut self, alpha: f32) {
        for (index, node) in self.parts.iter_mut().enumerate() {
            let Some(stored) = self.base_materials.get(index) else {
                continue;
            };
            for (surface, material) in stored {
                fade_surface(node, *surface, material, alpha);
            }
            if PartId::ALL[index] == PartId::Frame
                && let Some(saddle_stored) = self.saddle_materials.as_ref()
                && let Some(mut saddle) = node.try_get_node_as::<MeshInstance3D>("saddle")
            {
                for (surface, material) in saddle_stored {
                    fade_surface(&mut saddle, *surface, material, alpha);
                }
            }
        }
        if let (Some(fork), Some(stored)) = (
            self.parts.get_mut(PartId::ForkBars.index()),
            self.cockpit_materials.as_ref(),
        ) && let Some(mut cockpit) = fork.try_get_node_as::<MeshInstance3D>("cockpit")
        {
            for (surface, material) in stored {
                fade_surface(&mut cockpit, *surface, material, alpha);
            }
        }
    }

    fn apply_ghost(&mut self) {
        let mut material = StandardMaterial3D::new_gd();
        material.set_albedo(Color::from_rgba(0.55, 0.82, 1.0, 0.72));
        // Road ribbons use `depth_prepass_alpha` and render_priority 2 on Forward Mobile.
        // Alpha without a depth prepass lets the asphalt composite over the tyres.
        material.set_transparency(Transparency::ALPHA_DEPTH_PRE_PASS);
        material.set_depth_draw_mode(DepthDrawMode::ALWAYS);
        material.set_shading_mode(godot::classes::base_material_3d::ShadingMode::UNSHADED);
        material.set_cull_mode(godot::classes::base_material_3d::CullMode::DISABLED);
        material.set_render_priority(3);
        let override_material = material.upcast::<godot::classes::Material>();
        for (index, node) in self.parts.iter_mut().enumerate() {
            ghost_mesh(node, &override_material);
            let id = PartId::ALL[index];
            if id == PartId::Frame
                && let Some(mut saddle) = node.try_get_node_as::<MeshInstance3D>("saddle")
            {
                ghost_mesh(&mut saddle, &override_material);
                saddle.set_cast_shadows_setting(ShadowCastingSetting::OFF);
            } else if id == PartId::ForkBars
                && let Some(mut cockpit) = node.try_get_node_as::<MeshInstance3D>("cockpit")
            {
                ghost_mesh(&mut cockpit, &override_material);
                cockpit.set_cast_shadows_setting(ShadowCastingSetting::OFF);
            }
            node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        }
    }
}

fn find_named_part<'a>(parts: &'a [NamedPart], name: &str) -> Option<&'a NamedPart> {
    parts.iter().find(|part| part.name == name)
}

fn mat_export_name(material: &Gd<Material>) -> String {
    material.get("resource_name").to_string()
}

fn mat_name_matches(exported: &str, slot: &str) -> bool {
    exported == slot || exported.starts_with(&format!("{slot}."))
}

fn jersey_pattern_part(id: PartId) -> bool {
    matches!(id, PartId::Torso)
}

fn pattern_id(pattern: KitPattern) -> i32 {
    match pattern {
        KitPattern::ClassicBand => 0,
        KitPattern::Chevron => 1,
        KitPattern::DiagonalSash => 2,
        KitPattern::Hoops => 3,
        KitPattern::PolkaDots => 4,
    }
}

fn tinted_standard(base: &Gd<Material>, rgb: [f32; 3]) -> Option<Gd<StandardMaterial3D>> {
    let dup = base.clone().duplicate_resource();
    let mut mat = dup.try_cast::<StandardMaterial3D>().ok()?;
    mat.set_albedo(Color::from_rgb(rgb[0], rgb[1], rgb[2]));
    Some(mat)
}

fn jersey_material(style: &RiderStyle, shader: &Gd<Shader>) -> Gd<ShaderMaterial> {
    let mut mat = ShaderMaterial::new_gd();
    mat.set_shader(shader);
    mat.set_shader_parameter(
        "primary_color",
        &Color::from_rgb(
            style.jersey_primary[0],
            style.jersey_primary[1],
            style.jersey_primary[2],
        )
        .to_variant(),
    );
    mat.set_shader_parameter(
        "secondary_color",
        &Color::from_rgb(
            style.jersey_secondary[0],
            style.jersey_secondary[1],
            style.jersey_secondary[2],
        )
        .to_variant(),
    );
    mat.set_shader_parameter(
        "accent_color",
        &Color::from_rgb(
            style.jersey_accent[0],
            style.jersey_accent[1],
            style.jersey_accent[2],
        )
        .to_variant(),
    );
    mat.set_shader_parameter("pattern_id", &pattern_id(style.pattern).to_variant());
    mat.set_shader_parameter("roughness", &0.82_f32.to_variant());
    mat
}

fn is_jersey_shader_mat(mat: &Gd<ShaderMaterial>) -> bool {
    !mat.get_shader_parameter("pattern_id").is_nil()
}

fn jersey_fade_material(source: &Gd<ShaderMaterial>, alpha: f32) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(JERSEY_PATTERN_FADE_SHADER);
    let mut mat = ShaderMaterial::new_gd();
    mat.set_shader(&shader);
    for name in [
        "primary_color",
        "secondary_color",
        "accent_color",
        "pattern_id",
        "roughness",
    ] {
        let value = source.get_shader_parameter(name);
        if !value.is_nil() {
            mat.set_shader_parameter(name, &value);
        }
    }
    mat.set_shader_parameter("alpha", &alpha.to_variant());
    mat
}

fn apply_glb_kit(
    node: &mut Gd<MeshInstance3D>,
    part_id: PartId,
    style: &RiderStyle,
    jersey_shader: &mut Option<Gd<Shader>>,
) -> Vec<(i32, Gd<Material>)> {
    let Some(mesh) = node.get_mesh() else {
        return Vec::new();
    };
    let surfaces = mesh.get_surface_count();
    let mut stored = Vec::new();
    let shader = jersey_shader.get_or_insert_with(|| {
        let mut shader = Shader::new_gd();
        shader.set_code(JERSEY_PATTERN_SHADER);
        shader
    });
    for surface in 0..surfaces {
        let Some(base) = mesh.surface_get_material(surface) else {
            continue;
        };
        let name = mat_export_name(&base);
        let override_mat: Option<Gd<Material>> = if mat_name_matches(&name, "mat_frame") {
            tinted_standard(&base, style.frame).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_bar_tape") {
            tinted_standard(&base, style.bar_tape).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_tyre") {
            tinted_standard(&base, style.tyre).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_tyre_wall") {
            tinted_standard(&base, style.tyre_wall).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_jersey_primary") {
            if jersey_pattern_part(part_id) {
                Some(jersey_material(style, shader).upcast())
            } else {
                tinted_standard(&base, style.jersey_primary).map(|mat| mat.upcast())
            }
        } else if mat_name_matches(&name, "mat_jersey_secondary") {
            tinted_standard(&base, style.jersey_secondary).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_jersey_accent") {
            tinted_standard(&base, style.jersey_accent).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_bibs") {
            tinted_standard(&base, style.bibs).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_helmet") {
            tinted_standard(&base, style.helmet).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_shoes") {
            tinted_standard(&base, style.shoes).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_socks") {
            tinted_standard(&base, style.socks).map(|mat| mat.upcast())
        } else if mat_name_matches(&name, "mat_skin") {
            tinted_standard(&base, style.skin).map(|mat| mat.upcast())
        } else {
            None
        };
        if let Some(mat) = override_mat {
            node.set_surface_override_material(surface, &mat);
            stored.push((surface, mat));
        } else {
            stored.push((surface, base));
        }
    }
    stored
}

fn capture_procedural_materials(node: &Gd<MeshInstance3D>) -> Vec<(i32, Gd<Material>)> {
    let Some(mesh) = node.get_mesh() else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for surface in 0..mesh.get_surface_count() {
        let Some(material) = mesh.surface_get_material(surface) else {
            continue;
        };
        out.push((surface, material));
    }
    out
}

fn restore_materials(node: &mut Gd<MeshInstance3D>, stored: &[(i32, Gd<Material>)]) {
    for (surface, material) in stored {
        let restored = if let Ok(std_mat) = material.clone().try_cast::<StandardMaterial3D>() {
            let dup = std_mat.clone().duplicate_resource();
            let mut copy = dup.try_cast::<StandardMaterial3D>().unwrap();
            let albedo = copy.get_albedo();
            copy.set_albedo(Color::from_rgba(albedo.r, albedo.g, albedo.b, 1.0));
            copy.set_transparency(Transparency::DISABLED);
            copy.upcast()
        } else if let Ok(shader_mat) = material.clone().try_cast::<ShaderMaterial>() {
            let dup = shader_mat.clone().duplicate_resource();
            dup.try_cast::<ShaderMaterial>().unwrap().upcast()
        } else {
            material.clone()
        };
        node.set_surface_override_material(*surface, &restored);
    }
}

fn fade_surface(node: &mut Gd<MeshInstance3D>, surface: i32, base: &Gd<Material>, alpha: f32) {
    if let Ok(std_mat) = base.clone().try_cast::<StandardMaterial3D>() {
        let dup = std_mat.clone().duplicate_resource();
        let mut faded = dup.try_cast::<StandardMaterial3D>().unwrap();
        let albedo = faded.get_albedo();
        faded.set_albedo(Color::from_rgba(
            albedo.r,
            albedo.g,
            albedo.b,
            albedo.a * alpha,
        ));
        faded.set_transparency(Transparency::ALPHA);
        node.set_surface_override_material(surface, &faded.upcast::<Material>());
    } else if let Ok(shader_mat) = base.clone().try_cast::<ShaderMaterial>()
        && is_jersey_shader_mat(&shader_mat)
    {
        let faded = jersey_fade_material(&shader_mat, alpha);
        node.set_surface_override_material(surface, &faded.upcast::<Material>());
    }
}

fn ghost_mesh(node: &mut Gd<MeshInstance3D>, material: &Gd<Material>) {
    let surfaces = node
        .get_mesh()
        .map(|mesh| mesh.get_surface_count())
        .unwrap_or(1)
        .max(1);
    for surface in 0..surfaces {
        node.set_surface_override_material(surface, material);
    }
}

const JERSEY_PATTERN_SHADER: &str = concat!(
    include_str!("rider_shaders/jersey_pattern_wrapper.gdshader"),
    include_str!("rider_shaders/jersey_pattern_fragment.gdshader"),
    include_str!("rider_shaders/jersey_pattern_footer.gdshader"),
);

const JERSEY_PATTERN_FADE_SHADER: &str = concat!(
    include_str!("rider_shaders/jersey_pattern_fade_wrapper.gdshader"),
    include_str!("rider_shaders/jersey_pattern_fragment.gdshader"),
    include_str!("rider_shaders/jersey_pattern_fade_footer.gdshader"),
);

/// One `ArrayMesh` surface per `pp-rider` surface, wound the way Godot draws.
fn part_mesh(
    part: &Part,
    materials: &mut Vec<(pp_rider::Material, Gd<StandardMaterial3D>)>,
) -> Gd<ArrayMesh> {
    let mut mesh = ArrayMesh::new_gd();
    for (index, surface) in part.surfaces().iter().enumerate() {
        let positions: PackedVector3Array = surface.positions.iter().copied().map(vector).collect();
        let normals: PackedVector3Array = surface.normals.iter().copied().map(vector).collect();
        let indices: PackedInt32Array = surface
            .indices_clockwise()
            .into_iter()
            .map(|index| index as i32)
            .collect();
        let mut arrays = VarArray::new();
        arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
        arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
        arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
        arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
        mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);

        let wanted = surface.material;
        let material = match materials.iter().find(|(known, _)| *known == wanted) {
            Some((_, material)) => material.clone(),
            None => {
                // `base_color` is sRGB, which is what `Color::from_rgb` takes.
                let [r, g, b] = wanted.base_color;
                let material =
                    standard_material(Color::from_rgb(r, g, b), wanted.roughness, wanted.metallic);
                materials.push((wanted, material.clone()));
                material
            }
        };
        mesh.surface_set_material(index as i32, &material);
    }
    mesh
}

/// Road grade along `forward`, in percent. Positive is uphill.
fn grade_pct(forward: Vector3) -> f32 {
    let run = Vector2::new(forward.x, forward.z).length();
    if run < 1.0e-4 {
        0.0
    } else {
        forward.y / run * 100.0
    }
}

fn vector(v: [f32; 3]) -> Vector3 {
    Vector3::new(v[0], v[1], v[2])
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

/// Solved body & bike anchor positions in `Rider`-local space for active powerup visuals.
#[derive(Clone, Copy, Default)]
struct BoostAnchors {
    shoulder_l: Vector3,
    shoulder_r: Vector3,
    hip_l: Vector3,
    hip_r: Vector3,
    upper_back: Vector3,
    dropout_l: Vector3,
    dropout_r: Vector3,
    ground_rear: Vector3,
    ground_center: Vector3,
    burst_ring: Vector3,
}

impl BoostAnchors {
    fn from_pose(pose: &Pose) -> Self {
        let sh_l = vector(pose.transform(PartId::UpperArmL).translation) + MODEL_ORIGIN;
        let sh_r = vector(pose.transform(PartId::UpperArmR).translation) + MODEL_ORIGIN;
        let hip_l = vector(pose.transform(PartId::ThighL).translation) + MODEL_ORIGIN;
        let hip_r = vector(pose.transform(PartId::ThighR).translation) + MODEL_ORIGIN;
        // Local [0, 0.30, 0.010] sits flush on the upper-back jersey surface between the shoulder blades.
        let upper_back = vector(
            pose.transform(PartId::Torso)
                .transform_point([0.0, 0.30, 0.010]),
        ) + MODEL_ORIGIN;
        let rear_axle = vector(pose.anchors.rear_axle) + MODEL_ORIGIN;
        let bb = vector(pose.anchors.bottom_bracket) + MODEL_ORIGIN;
        Self {
            shoulder_l: sh_l + Vector3::new(-0.044, 0.006, 0.018),
            shoulder_r: sh_r + Vector3::new(0.044, 0.006, 0.018),
            hip_l: hip_l + Vector3::new(-0.060, 0.004, 0.024),
            hip_r: hip_r + Vector3::new(0.060, 0.004, 0.024),
            upper_back,
            dropout_l: rear_axle + Vector3::new(-0.068, 0.010, 0.032),
            dropout_r: rear_axle + Vector3::new(0.068, 0.010, 0.032),
            ground_rear: Vector3::new(rear_axle.x, 0.045, rear_axle.z),
            ground_center: Vector3::new(0.5 * (bb.x + rear_axle.x), 0.045, bb.z + 0.10),
            burst_ring: Vector3::new(rear_axle.x, rear_axle.y + 0.08, rear_axle.z + 0.18),
        }
    }
}

/// World-space `Trail3D` road wake styling for Aero (cool laminar sheen) and Burst (warm sprint wake).
///
/// Main road ribbons use `depth_prepass_alpha` with `render_priority = 2` on Forward Mobile,
/// so both the `Trail3D` wakes (`3`) and body-anchored boost FX (`4`) composite strictly after
/// the road while still depth-testing behind the opaque rider and tyres.
const ROAD_WAKE_MIN_SECTION_M: f32 = 0.10;
const ROAD_WAKE_LIFT_Y: f32 = 0.012;
const ROAD_WAKE_RENDER_PRIORITY: i32 = 3;
const BOOST_FX_RENDER_PRIORITY: i32 = 4;

struct RoadWakeStyle {
    lifetime_s: f32,
    width_m: f32,
    width_stops: &'static [(f32, f32)],
    color_stops: &'static [(f32, [f32; 4])],
}

const AERO_ROAD_WAKE_STYLE: RoadWakeStyle = RoadWakeStyle {
    lifetime_s: 0.42,
    width_m: 0.34,
    width_stops: &[(0.0, 0.38), (0.18, 0.88), (0.55, 1.00), (1.0, 0.55)],
    color_stops: &[
        (0.00, [0.863, 0.937, 1.000, 0.00]),
        (0.10, [0.518, 0.769, 1.000, 1.00]),
        (0.55, [0.310, 0.659, 1.000, 0.80]),
        (1.00, [0.208, 0.533, 0.910, 0.00]),
    ],
};

const BURST_ROAD_WAKE_STYLE: RoadWakeStyle = RoadWakeStyle {
    lifetime_s: 0.28,
    width_m: 0.38,
    width_stops: &[(0.0, 0.55), (0.16, 1.00), (0.50, 0.80), (1.0, 0.22)],
    color_stops: &[
        (0.00, [1.000, 0.945, 0.769, 0.00]),
        (0.08, [1.000, 0.820, 0.400, 1.00]),
        (0.52, [0.941, 0.541, 0.294, 0.82]),
        (1.00, [0.851, 0.408, 0.196, 0.00]),
    ],
};

/// Three distinct body-anchored 3D powerup visual sub-trees under `BoostFx`.
/// Aero and Burst also own a world-space `Trail3D` road wake at the rear tyre.
struct BoostFxRig {
    root: Gd<Node3D>,
    feather_root: Gd<Node3D>,
    aero_root: Gd<Node3D>,
    burst_root: Gd<Node3D>,
    feather_plumes: [Gd<MeshInstance3D>; 4],
    feather_halo: Gd<MeshInstance3D>,
    aero_ribbons: [Gd<MeshInstance3D>; 4],
    aero_spine: Gd<MeshInstance3D>,
    aero_wake: Gd<MeshInstance3D>,
    aero_road_wake: Gd<Trail3D>,
    burst_streaks: [Gd<MeshInstance3D>; 4],
    burst_rings: Gd<MeshInstance3D>,
    burst_wake: Gd<MeshInstance3D>,
    burst_road_wake: Gd<Trail3D>,
    feather_plume_mat: Gd<ShaderMaterial>,
    feather_halo_mat: Gd<ShaderMaterial>,
    aero_ribbon_mat: Gd<ShaderMaterial>,
    aero_wake_mat: Gd<ShaderMaterial>,
    aero_road_wake_mat: Gd<ShaderMaterial>,
    burst_streak_mat: Gd<ShaderMaterial>,
    burst_rings_mat: Gd<ShaderMaterial>,
    burst_wake_mat: Gd<ShaderMaterial>,
    burst_road_wake_mat: Gd<ShaderMaterial>,
    active_kind: u8,
}

impl BoostFxRig {
    fn build() -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("BoostFx");
        root.set_visible(false);

        // 1. Feather: buoyant rising updraft plumes off shoulders/hips + concentric lift halo under bike.
        let mut feather_root = Node3D::new_alloc();
        feather_root.set_name("FeatherFx");
        feather_root.set_visible(false);
        let feather_plume_mat = shader_material(FEATHER_PLUME_SHADER);
        let feather_halo_mat = shader_material(FEATHER_HALO_SHADER);
        let feather_plumes = [
            fx_mesh_node(
                "FeatherShoulderL",
                build_feather_plume_mesh(-1.0, 0.34, 0.48, 0.026, 0.13),
                &feather_plume_mat,
            ),
            fx_mesh_node(
                "FeatherShoulderR",
                build_feather_plume_mesh(1.0, 0.34, 0.48, 0.026, 0.47),
                &feather_plume_mat,
            ),
            fx_mesh_node(
                "FeatherHipL",
                build_feather_plume_mesh(-1.0, 0.42, 0.52, 0.023, 0.71),
                &feather_plume_mat,
            ),
            fx_mesh_node(
                "FeatherHipR",
                build_feather_plume_mesh(1.0, 0.42, 0.52, 0.023, 0.29),
                &feather_plume_mat,
            ),
        ];
        for plume in &feather_plumes {
            feather_root.add_child(plume);
        }
        let feather_halo = fx_mesh_node(
            "FeatherHalo",
            build_feather_halo_mesh(0.42, 0.78),
            &feather_halo_mat,
        );
        feather_root.add_child(&feather_halo);
        root.add_child(&feather_root);

        // 2. Aero: sleek converging laminar slipstream off shoulders/hips + spine flow sheet + smooth twin-track sheen.
        let mut aero_root = Node3D::new_alloc();
        aero_root.set_name("AeroFx");
        aero_root.set_visible(false);
        let aero_ribbon_mat = shader_material(AERO_RIBBON_SHADER);
        let aero_wake_mat = shader_material(AERO_WAKE_SHADER);
        let mut aero_road_wake_mat = shader_material(AERO_ROAD_WAKE_SHADER);
        aero_road_wake_mat.set_render_priority(ROAD_WAKE_RENDER_PRIORITY);
        let aero_ribbons = [
            fx_mesh_node(
                "AeroShoulderL",
                build_aero_ribbon_mesh(-1.0, 0.055, -0.08, 1.24, 0.023, 0.11),
                &aero_ribbon_mat,
            ),
            fx_mesh_node(
                "AeroShoulderR",
                build_aero_ribbon_mesh(1.0, 0.055, -0.08, 1.24, 0.023, 0.43),
                &aero_ribbon_mat,
            ),
            fx_mesh_node(
                "AeroHipL",
                build_aero_ribbon_mesh(-1.0, 0.042, -0.06, 1.10, 0.019, 0.67),
                &aero_ribbon_mat,
            ),
            fx_mesh_node(
                "AeroHipR",
                build_aero_ribbon_mesh(1.0, 0.042, -0.06, 1.10, 0.019, 0.29),
                &aero_ribbon_mat,
            ),
        ];
        for ribbon in &aero_ribbons {
            aero_root.add_child(ribbon);
        }
        let aero_spine = fx_mesh_node("AeroSpine", build_aero_spine_mesh(), &aero_ribbon_mat);
        aero_root.add_child(&aero_spine);
        let aero_wake = fx_mesh_node(
            "AeroWake",
            build_ground_wake_mesh(1.22, 0.18, 0.28),
            &aero_wake_mat,
        );
        aero_root.add_child(&aero_wake);
        let aero_road_wake =
            road_wake_trail("AeroRoadWake", &AERO_ROAD_WAKE_STYLE, &aero_road_wake_mat);
        aero_root.add_child(&aero_road_wake);
        root.add_child(&aero_root);

        // 3. Burst: snappy comet streaks off shoulders/rear dropouts + rear propulsion rings + swept chevron wake.
        let mut burst_root = Node3D::new_alloc();
        burst_root.set_name("BurstFx");
        burst_root.set_visible(false);
        let burst_streak_mat = shader_material(BURST_STREAK_SHADER);
        let burst_rings_mat = shader_material(BURST_RINGS_SHADER);
        let burst_wake_mat = shader_material(BURST_WAKE_SHADER);
        let mut burst_road_wake_mat = shader_material(BURST_ROAD_WAKE_SHADER);
        burst_road_wake_mat.set_render_priority(ROAD_WAKE_RENDER_PRIORITY);
        let burst_streaks = [
            fx_mesh_node(
                "BurstShoulderL",
                build_burst_streak_mesh(-1.0, 0.068, -0.05, 1.22, 0.023, 0.17),
                &burst_streak_mat,
            ),
            fx_mesh_node(
                "BurstShoulderR",
                build_burst_streak_mesh(1.0, 0.068, -0.05, 1.22, 0.023, 0.53),
                &burst_streak_mat,
            ),
            fx_mesh_node(
                "BurstDropoutL",
                build_burst_streak_mesh(-1.0, 0.045, -0.02, 1.26, 0.019, 0.81),
                &burst_streak_mat,
            ),
            fx_mesh_node(
                "BurstDropoutR",
                build_burst_streak_mesh(1.0, 0.045, -0.02, 1.26, 0.019, 0.37),
                &burst_streak_mat,
            ),
        ];
        for streak in &burst_streaks {
            burst_root.add_child(streak);
        }
        let burst_rings = fx_mesh_node(
            "BurstRings",
            build_burst_rings_mesh(1.04, 0.15, 0.28),
            &burst_rings_mat,
        );
        burst_root.add_child(&burst_rings);
        let burst_wake = fx_mesh_node(
            "BurstWake",
            build_ground_wake_mesh(1.35, 0.20, 0.36),
            &burst_wake_mat,
        );
        burst_root.add_child(&burst_wake);
        let burst_road_wake = road_wake_trail(
            "BurstRoadWake",
            &BURST_ROAD_WAKE_STYLE,
            &burst_road_wake_mat,
        );
        burst_root.add_child(&burst_road_wake);
        root.add_child(&burst_root);

        Self {
            root,
            feather_root,
            aero_root,
            burst_root,
            feather_plumes,
            feather_halo,
            aero_ribbons,
            aero_spine,
            aero_wake,
            aero_road_wake,
            burst_streaks,
            burst_rings,
            burst_wake,
            burst_road_wake,
            feather_plume_mat,
            feather_halo_mat,
            aero_ribbon_mat,
            aero_wake_mat,
            aero_road_wake_mat,
            burst_streak_mat,
            burst_rings_mat,
            burst_wake_mat,
            burst_road_wake_mat,
            active_kind: 0,
        }
    }

    fn select_kind(&mut self, kind: u8) {
        if self.active_kind == kind {
            return;
        }
        self.active_kind = kind;
        self.feather_root.set_visible(kind == 1);
        self.aero_root.set_visible(kind == 2);
        self.burst_root.set_visible(kind == 3);
    }

    fn apply_anchors(&mut self, anchors: &BoostAnchors) {
        let trail_anchor = anchors.ground_rear + Vector3::new(0.0, ROAD_WAKE_LIFT_Y, 0.0);
        match self.active_kind {
            1 => {
                self.feather_plumes[0].set_position(anchors.shoulder_l);
                self.feather_plumes[1].set_position(anchors.shoulder_r);
                self.feather_plumes[2].set_position(anchors.hip_l);
                self.feather_plumes[3].set_position(anchors.hip_r);
                self.feather_halo.set_position(anchors.ground_center);
            }
            2 => {
                self.aero_ribbons[0].set_position(anchors.shoulder_l);
                self.aero_ribbons[1].set_position(anchors.shoulder_r);
                self.aero_ribbons[2].set_position(anchors.hip_l);
                self.aero_ribbons[3].set_position(anchors.hip_r);
                self.aero_spine.set_position(anchors.upper_back);
                self.aero_wake.set_position(anchors.ground_rear);
                self.aero_road_wake.set_position(trail_anchor);
            }
            3 => {
                self.burst_streaks[0].set_position(anchors.shoulder_l);
                self.burst_streaks[1].set_position(anchors.shoulder_r);
                self.burst_streaks[2].set_position(anchors.dropout_l);
                self.burst_streaks[3].set_position(anchors.dropout_r);
                self.burst_rings.set_position(anchors.burst_ring);
                self.burst_wake.set_position(anchors.ground_rear);
                self.burst_road_wake.set_position(trail_anchor);
            }
            _ => {}
        }
    }

    fn set_uniforms(
        &mut self,
        accent: &Variant,
        secondary: &Variant,
        intensity: &Variant,
        pulse: &Variant,
        phase: &Variant,
        flow: &Variant,
    ) {
        match self.active_kind {
            1 => {
                for mat in [&mut self.feather_plume_mat, &mut self.feather_halo_mat] {
                    set_boost_params(mat, accent, secondary, intensity, pulse, phase, flow);
                }
            }
            2 => {
                for mat in [
                    &mut self.aero_ribbon_mat,
                    &mut self.aero_wake_mat,
                    &mut self.aero_road_wake_mat,
                ] {
                    set_boost_params(mat, accent, secondary, intensity, pulse, phase, flow);
                }
            }
            3 => {
                for mat in [
                    &mut self.burst_streak_mat,
                    &mut self.burst_rings_mat,
                    &mut self.burst_wake_mat,
                    &mut self.burst_road_wake_mat,
                ] {
                    set_boost_params(mat, accent, secondary, intensity, pulse, phase, flow);
                }
            }
            _ => {}
        }
    }

    /// Drive the world-space road wakes. `set_emitting(true)` clears the trail,
    /// so this only toggles when the wanted state actually changes.
    fn sync_road_wakes(&mut self, show: bool) {
        let aero = show && self.active_kind == 2;
        let burst = show && self.active_kind == 3;
        set_trail_emitting(&mut self.aero_road_wake, aero);
        set_trail_emitting(&mut self.burst_road_wake, burst);
    }

    /// Drop recorded wake points on a position teleport cut so no streak bridges the jump.
    fn clear_road_wakes(&mut self) {
        self.aero_road_wake.clear();
        self.burst_road_wake.clear();
    }
}

fn road_wake_trail(name: &str, style: &RoadWakeStyle, mat: &Gd<ShaderMaterial>) -> Gd<Trail3D> {
    let mut trail = Trail3D::new_alloc();
    trail.set_name(name);
    trail.set_emitting(false);
    trail.set_visible(false);
    trail.set_limit_mode(LimitMode::LIFETIME);
    trail.set_lifetime(style.lifetime_s);
    trail.set_width(style.width_m);
    trail.set_width_curve(&road_wake_width_curve(style.width_stops));
    trail.set_color(Color::WHITE);
    trail.set_color_gradient(&road_wake_gradient(style.color_stops));
    trail.set_min_section_length(ROAD_WAKE_MIN_SECTION_M);
    trail.set_tiling_mode(TilingMode::MODE_STRETCH);
    trail.set_tiling_multiplier(1.0);
    // Local Y-up keeps the ribbon on the road plane behind the rear tyre.
    trail.set_mesh_alignment(MeshAlignment::LOCAL);
    // `Trail3D::set_material` ignores assignments unless `MaterialMode::CUSTOM` is active first.
    trail.set_material_mode(MaterialMode::CUSTOM);
    trail.set_material(mat);
    trail.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    trail
}

fn road_wake_width_curve(stops: &[(f32, f32)]) -> Gd<Curve> {
    let mut curve = Curve::new_gd();
    curve.set_min_domain(0.0);
    curve.set_max_domain(1.0);
    curve.set_min_value(0.0);
    curve.set_max_value(1.0);
    for &(x, y) in stops {
        curve.add_point(Vector2::new(x, y));
    }
    curve.bake();
    curve
}

fn road_wake_gradient(stops: &[(f32, [f32; 4])]) -> Gd<Gradient> {
    let mut gradient = Gradient::new_gd();
    let offsets: PackedFloat32Array = stops.iter().map(|&(offset, _)| offset).collect();
    let colors: PackedColorArray = stops
        .iter()
        .map(|&(_, [r, g, b, a])| Color::from_rgba(r, g, b, a))
        .collect();
    gradient.set_offsets(&offsets);
    gradient.set_colors(&colors);
    gradient
}

fn set_trail_emitting(trail: &mut Gd<Trail3D>, emit: bool) {
    if trail.is_visible() != emit {
        trail.set_visible(emit);
    }
    if trail.is_emitting() != emit {
        trail.set_emitting(emit);
        if !emit {
            trail.clear();
        }
    }
}

fn shader_material(code: &str) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(code);
    let mut mat = ShaderMaterial::new_gd();
    mat.set_shader(&shader);
    mat.set_render_priority(BOOST_FX_RENDER_PRIORITY);
    mat
}

fn fx_mesh_node(name: &str, mesh: Gd<ArrayMesh>, mat: &Gd<ShaderMaterial>) -> Gd<MeshInstance3D> {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_material_override(&mat.clone().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_ignore_occlusion_culling(true);
    node
}

fn set_boost_params(
    mat: &mut Gd<ShaderMaterial>,
    accent: &Variant,
    secondary: &Variant,
    intensity: &Variant,
    pulse: &Variant,
    phase: &Variant,
    flow: &Variant,
) {
    mat.set_shader_parameter("accent_color", accent);
    mat.set_shader_parameter("secondary_color", secondary);
    mat.set_shader_parameter("intensity", intensity);
    mat.set_shader_parameter("pulse", pulse);
    mat.set_shader_parameter("phase", phase);
    mat.set_shader_parameter("flow_speed", flow);
}

/// Feather: gentle rising buoyant updraft plumes curling off the rider's shoulders & hips.
const FEATHER_PLUME_SHADER: &str = include_str!("rider_shaders/feather_plume.gdshader");
/// Feather: calm buoyant lift-cushion halo with expanding concentric oval rings under the bike.
const FEATHER_HALO_SHADER: &str = include_str!("rider_shaders/feather_halo.gdshader");
/// Aero: smooth, tight wind-tunnel laminar slipstream ribbons & overhead spine flow sheet.
const AERO_RIBBON_SHADER: &str = include_str!("rider_shaders/aero_ribbon.gdshader");
/// Aero: sleek twin-track smooth laminar slipstream sheen on the asphalt behind the rear tyre.
const AERO_WAKE_SHADER: &str = include_str!("rider_shaders/aero_wake.gdshader");
/// Burst: punchy ember-gold sprint streaks anchored to the shoulders & rear dropouts.
const BURST_STREAK_SHADER: &str = include_str!("rider_shaders/burst_streak.gdshader");
/// Burst: crisp concentric golden-ember propulsion rings launching backward off the rear wheel.
const BURST_RINGS_SHADER: &str = include_str!("rider_shaders/burst_rings.gdshader");
/// Burst: energetic swept-chevron heat wake racing backward on the road behind the rear tyre.
const BURST_WAKE_SHADER: &str = include_str!("rider_shaders/burst_wake.gdshader");
/// Aero: world-space `Trail3D` cool laminar road sheen curving behind the rear tyre.
const AERO_ROAD_WAKE_SHADER: &str = r#"
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.75;

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float center_dist = abs(v - 0.5) * 2.0;

    float edge_soft = smoothstep(1.0, 0.78, center_dist);
    float along = smoothstep(0.0, 0.08, u) * pow(smoothstep(1.0, 0.08, u), 1.30);

    // Sleek twin laminar outer rails plus a calm translucent centre sheen.
    float rail = exp(-pow((center_dist - 0.60) * 5.2, 2.0));
    float center_sheen = pow(clamp(1.0 - center_dist, 0.0, 1.0), 2.2) * 0.18;
    float glide = 0.76 + 0.24 * sin((u * 3.0 - phase * flow_speed * 1.15) * 6.2831853);

    float alpha = along * edge_soft
        * (center_sheen + rail * glide * (0.28 + pulse * 0.10))
        * intensity * COLOR.a;
    vec3 base = mix(COLOR.rgb, accent_color, 0.20);
    vec3 col = mix(base, secondary_color, clamp(rail * 0.48 + (1.0 - u) * 0.18 + pulse * 0.20, 0.0, 1.0));
    ALBEDO = col * (1.08 + pulse * 0.14);
    ALPHA = clamp(alpha, 0.0, 0.34);
}
"#;
/// Burst: world-space `Trail3D` warm, snappy ember-gold sprint wake behind the rear tyre.
const BURST_ROAD_WAKE_SHADER: &str = r#"
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(1.00, 0.82, 0.40);
uniform vec3 secondary_color : source_color = vec3(0.94, 0.54, 0.29);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 2.60;

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float center_dist = abs(v - 0.5) * 2.0;

    float edge_soft = smoothstep(1.0, 0.74, center_dist);
    float across = pow(clamp(1.0 - center_dist, 0.0, 1.0), 1.35) * edge_soft;
    float along = smoothstep(0.0, 0.06, u) * pow(smoothstep(1.0, 0.06, u), 1.25);

    float chevron_u = u - center_dist * 0.24;
    float wave = fract(chevron_u * 3.6 - phase * flow_speed * 1.55);
    float chevron = smoothstep(0.0, 0.22, wave) * smoothstep(0.58, 0.22, wave);
    float core = exp(-pow(center_dist * 3.2, 2.0)) * smoothstep(0.75, 0.0, u);

    float alpha = along * edge_soft
        * (across * 0.14 + across * chevron * 0.26 + core * (0.16 + pulse * 0.12))
        * intensity * COLOR.a;
    vec3 base = mix(COLOR.rgb, secondary_color, 0.20);
    vec3 col = mix(base, accent_color, clamp(core * 0.65 + chevron * 0.48 + (1.0 - u) * 0.20 + pulse * 0.22, 0.0, 1.0));
    ALBEDO = col * (1.14 + pulse * 0.16);
    ALPHA = clamp(alpha, 0.0, 0.42);
}
"#;

/// Build one curved strip mesh in anchor-local space (starts at `(0, 0, 0)` on the body).
fn build_strip_mesh(
    segments: usize,
    half_width: f32,
    side_axis: Vector3,
    seed: f32,
    weight: f32,
    sample_center: impl Fn(f32) -> Vector3,
    sample_taper: impl Fn(f32) -> f32,
) -> Gd<ArrayMesh> {
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut colors = PackedColorArray::new();
    let mut indices = PackedInt32Array::new();

    let side = side_axis.normalized();
    let color = Color::from_rgba(seed, weight, 1.0, 1.0);
    for step in 0..=segments {
        let t = step as f32 / segments as f32;
        let center = sample_center(t);
        let hw = half_width * sample_taper(t);
        positions.push(center - side * hw);
        positions.push(center + side * hw);
        normals.push(Vector3::UP);
        normals.push(Vector3::UP);
        uvs.push(Vector2::new(t, 0.0));
        uvs.push(Vector2::new(t, 1.0));
        colors.push(color);
        colors.push(color);
    }
    for step in 0..segments {
        let i0 = (step * 2) as i32;
        let i1 = i0 + 1;
        let i2 = i0 + 2;
        let i3 = i0 + 3;
        indices.push(i0);
        indices.push(i2);
        indices.push(i1);
        indices.push(i1);
        indices.push(i2);
        indices.push(i3);
    }

    mesh_from_arrays(positions, normals, uvs, Some(colors), indices)
}

/// Feather rising updraft plume curving gently outward, up, and back from a body anchor.
fn build_feather_plume_mesh(
    side: f32,
    rise_y: f32,
    drift_z: f32,
    half_width: f32,
    seed: f32,
) -> Gd<ArrayMesh> {
    build_strip_mesh(
        16,
        half_width,
        Vector3::new(0.68, -side * 0.22, side * 0.70),
        seed,
        1.0,
        |t| {
            let x = side
                * (0.095 * (t * std::f32::consts::PI * 0.85).sin()
                    + 0.025 * t
                    + 0.018 * (t * std::f32::consts::PI * 2.0).sin() * t);
            let y = rise_y * t.powf(0.82);
            let z = drift_z * t.powf(1.10);
            Vector3::new(x, y, z)
        },
        |t| 0.45 + 0.55 * (t * std::f32::consts::PI).sin() * (1.0 - 0.30 * t),
    )
}

/// Feather elliptical lift-cushion plane under the bike wheelbase.
fn build_feather_halo_mesh(rx: f32, rz: f32) -> Gd<ArrayMesh> {
    const GRID: usize = 8;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();

    for iz in 0..=GRID {
        let vz = iz as f32 / GRID as f32;
        let z = (vz * 2.0 - 1.0) * rz;
        for ix in 0..=GRID {
            let vx = ix as f32 / GRID as f32;
            let x = (vx * 2.0 - 1.0) * rx;
            positions.push(Vector3::new(x, 0.0, z));
            normals.push(Vector3::UP);
            uvs.push(Vector2::new(vx, vz));
        }
    }
    let stride = (GRID + 1) as i32;
    for iz in 0..GRID as i32 {
        for ix in 0..GRID as i32 {
            let i0 = iz * stride + ix;
            let i1 = i0 + 1;
            let i2 = i0 + stride;
            let i3 = i2 + 1;
            indices.push(i0);
            indices.push(i2);
            indices.push(i1);
            indices.push(i1);
            indices.push(i2);
            indices.push(i3);
        }
    }

    mesh_from_arrays(positions, normals, uvs, None, indices)
}

/// Aero aerodynamic laminar slipstream ribbon peeling smoothly off a shoulder or hip.
fn build_aero_ribbon_mesh(
    side: f32,
    bow_x: f32,
    drop_y: f32,
    len_z: f32,
    half_width: f32,
    seed: f32,
) -> Gd<ArrayMesh> {
    build_strip_mesh(
        16,
        half_width,
        Vector3::new(0.65, side * 0.76, 0.0),
        seed,
        1.0,
        |t| {
            // Bow gently past the shoulder/hip contour then draw smoothly back into the wake.
            let bow = (t * std::f32::consts::PI).sin() * bow_x;
            let converge = t * t * bow_x * 0.65;
            Vector3::new(side * (bow - converge), drop_y * t.powf(1.15), len_z * t)
        },
        |t| (0.65 + 0.35 * (t * std::f32::consts::PI).sin()) * (1.0 - 0.60 * t * t),
    )
}

/// Aero gently arched laminar flow sheet grazing off the rider's upper back.
fn build_aero_spine_mesh() -> Gd<ArrayMesh> {
    const SEGMENTS: usize = 14;
    const ACROSS: usize = 4;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut colors = PackedColorArray::new();
    let mut indices = PackedInt32Array::new();

    let color = Color::from_rgba(0.35, 0.68, 1.0, 1.0);
    for step in 0..=SEGMENTS {
        let t = step as f32 / SEGMENTS as f32;
        let cy = 0.055 * (t * std::f32::consts::PI * 0.85).sin() - 0.16 * t.powf(1.35);
        let cz = 1.02 * t;
        let hw = 0.088 * (1.0 - 0.62 * t) * (0.68 + 0.32 * (t * std::f32::consts::PI).sin());
        for col in 0..=ACROSS {
            let v = col as f32 / ACROSS as f32;
            let s = v * 2.0 - 1.0;
            let x = s * hw;
            let y = cy - 0.022 * s * s;
            positions.push(Vector3::new(x, y, cz));
            normals.push(Vector3::UP);
            uvs.push(Vector2::new(t, v));
            colors.push(color);
        }
    }
    let stride = (ACROSS + 1) as i32;
    for step in 0..SEGMENTS as i32 {
        for col in 0..ACROSS as i32 {
            let i0 = step * stride + col;
            let i1 = i0 + 1;
            let i2 = i0 + stride;
            let i3 = i2 + 1;
            indices.push(i0);
            indices.push(i2);
            indices.push(i1);
            indices.push(i1);
            indices.push(i2);
            indices.push(i3);
        }
    }

    mesh_from_arrays(positions, normals, uvs, Some(colors), indices)
}

/// Burst crisp tapered comet streak anchored to a shoulder or rear dropout.
fn build_burst_streak_mesh(
    side: f32,
    flare_x: f32,
    drop_y: f32,
    len_z: f32,
    half_width: f32,
    seed: f32,
) -> Gd<ArrayMesh> {
    build_strip_mesh(
        16,
        half_width,
        Vector3::new(0.72, side * 0.69, 0.0),
        seed,
        1.0,
        |t| Vector3::new(side * flare_x * t.powf(1.2), drop_y * t, len_z * t),
        |t| (1.0 - t).powf(0.65).max(0.08),
    )
}

/// Burst open-ended expanding translucent cone for rear-wheel propulsion pulse rings.
fn build_burst_rings_mesh(len_z: f32, r_start: f32, r_end: f32) -> Gd<ArrayMesh> {
    const SEGMENTS: usize = 16;
    const RADIAL: usize = 24;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();

    for step in 0..=SEGMENTS {
        let u = step as f32 / SEGMENTS as f32;
        let z = len_z * u;
        let r = r_start + (r_end - r_start) * u.powf(0.85);
        for seg in 0..=RADIAL {
            let v = seg as f32 / RADIAL as f32;
            let angle = v * std::f32::consts::TAU;
            let (sin_a, cos_a) = angle.sin_cos();
            positions.push(Vector3::new(r * sin_a, r * cos_a, z));
            normals.push(Vector3::new(sin_a, cos_a, 0.0));
            uvs.push(Vector2::new(u, v));
        }
    }
    let stride = (RADIAL + 1) as i32;
    for step in 0..SEGMENTS as i32 {
        for seg in 0..RADIAL as i32 {
            let i0 = step * stride + seg;
            let i1 = i0 + 1;
            let i2 = i0 + stride;
            let i3 = i2 + 1;
            indices.push(i0);
            indices.push(i2);
            indices.push(i1);
            indices.push(i1);
            indices.push(i2);
            indices.push(i3);
        }
    }

    mesh_from_arrays(positions, normals, uvs, None, indices)
}

/// Build a flat wake strip starting at `(0, 0, 0)` (anchored directly at the rear tyre contact).
fn build_ground_wake_mesh(len_z: f32, start_hw: f32, end_hw: f32) -> Gd<ArrayMesh> {
    const SEGMENTS: usize = 12;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();

    for step in 0..=SEGMENTS {
        let t = step as f32 / SEGMENTS as f32;
        let z = t * len_z;
        let hw = start_hw + t * (end_hw - start_hw);
        positions.push(Vector3::new(-hw, 0.0, z));
        positions.push(Vector3::new(hw, 0.0, z));
        normals.push(Vector3::UP);
        normals.push(Vector3::UP);
        uvs.push(Vector2::new(t, 0.0));
        uvs.push(Vector2::new(t, 1.0));
    }
    for step in 0..SEGMENTS {
        let i0 = (step * 2) as i32;
        let i1 = i0 + 1;
        let i2 = i0 + 2;
        let i3 = i0 + 3;
        indices.push(i0);
        indices.push(i2);
        indices.push(i1);
        indices.push(i1);
        indices.push(i2);
        indices.push(i3);
    }

    mesh_from_arrays(positions, normals, uvs, None, indices)
}

fn mesh_from_arrays(
    positions: PackedVector3Array,
    normals: PackedVector3Array,
    uvs: PackedVector2Array,
    colors: Option<PackedColorArray>,
    indices: PackedInt32Array,
) -> Gd<ArrayMesh> {
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    if let Some(colors) = colors {
        arrays.set(ArrayType::COLOR.ord() as usize, &colors.to_variant());
    }
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());

    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}
