//! Road bike and rider.
//!
//! The meshes and the pose come from `pp-rider`, which knows nothing about
//! Godot. This file turns its surfaces into one `ArrayMesh` per part once,
//! in `ready`, and sets one transform per part in [`Rider::place`]. Wheels
//! spin with distance. Cranks and legs follow cadence and hold still when
//! cadence is missing or zero.

use godot::classes::base_material_3d::Transparency;
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::mesh::{ArrayType, PrimitiveType};
use godot::classes::{
    ArrayMesh, INode3D, Material, MeshInstance3D, Node3D, Shader, ShaderMaterial,
    StandardMaterial3D,
};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_rider::{
    BikeKind, Part, PartId, PoseInput, RideAnimator, RideSample, RiderModel, RiderPreset,
};
use pp_view::arcade::BoostVisual;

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
    /// Opacity for remote humans when the network sample is stale.
    draw_alpha: f32,
    /// [`RiderPreset::id`] of the meshes in the tree. `nils` until a preset is chosen.
    preset_id: String,
    /// Kit id. `default` keeps the preset's own colours.
    kit_id: String,
    /// Cosmetic frame id from [`BikeKind`].
    bike_id: String,
    /// World-space 3D slipstream ribbons & road wake while a powerup is active.
    boost_root: Option<Gd<Node3D>>,
    boost_ribbon_mat: Option<Gd<ShaderMaterial>>,
    boost_wake_mat: Option<Gd<ShaderMaterial>>,
    boost_wanted: bool,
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
            draw_alpha: 1.0,
            preset_id: String::from(RiderPreset::nils().id),
            kit_id: String::from("default"),
            bike_id: BikeKind::default().id().to_owned(),
            boost_root: None,
            boost_ribbon_mat: None,
            boost_wake_mat: None,
            boost_wanted: false,
        }
    }

    fn ready(&mut self) {
        if self.built {
            return;
        }
        self.built = true;
        self.assemble();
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
        let setting = if hidden {
            ShadowCastingSetting::SHADOWS_ONLY
        } else {
            ShadowCastingSetting::ON
        };
        for part in HIDDEN_FROM_CLOSE_CAMERA {
            if let Some(node) = self.parts.get_mut(part.index()) {
                node.set_cast_shadows_setting(setting);
            }
        }
        self.sync_boost_visibility();
    }

    /// Drive the 3D slipstream ribbons and road wake from one frame's boost state.
    pub fn set_boost_visual(&mut self, visual: BoostVisual) {
        if self.ghost || !visual.is_visible() {
            self.boost_wanted = false;
            self.sync_boost_visibility();
            return;
        }
        self.ensure_boost_fx();
        self.boost_wanted = true;
        self.sync_boost_visibility();

        let [ar, ag, ab] = visual.accent_rgb;
        let [sr, sg, sb] = visual.secondary_rgb;
        let accent = Color::from_rgb(ar, ag, ab).to_variant();
        let secondary = Color::from_rgb(sr, sg, sb).to_variant();
        let intensity = visual.intensity.to_variant();
        let pulse = visual.pulse.to_variant();
        let phase = visual.phase_s.to_variant();
        let flow = visual.flow_speed.to_variant();
        let mode = i32::from(visual.kind).to_variant();

        for mat in [self.boost_ribbon_mat.as_mut(), self.boost_wake_mat.as_mut()]
            .into_iter()
            .flatten()
        {
            mat.set_shader_parameter("accent_color", &accent);
            mat.set_shader_parameter("secondary_color", &secondary);
            mat.set_shader_parameter("intensity", &intensity);
            mat.set_shader_parameter("pulse", &pulse);
            mat.set_shader_parameter("phase", &phase);
            mat.set_shader_parameter("flow_speed", &flow);
            mat.set_shader_parameter("mode", &mode);
        }
    }

    fn sync_boost_visibility(&mut self) {
        let show = self.boost_wanted && !self.hidden_from_camera && !self.ghost;
        if let Some(root) = self.boost_root.as_mut()
            && root.is_visible() != show
        {
            root.set_visible(show);
        }
    }

    fn ensure_boost_fx(&mut self) {
        if self.boost_root.is_some() {
            return;
        }
        let mut root = Node3D::new_alloc();
        root.set_name("BoostFx");
        root.set_visible(false);

        let mut ribbon_shader = Shader::new_gd();
        ribbon_shader.set_code(SLIPSTREAM_SHADER);
        let mut ribbon_mat = ShaderMaterial::new_gd();
        ribbon_mat.set_shader(&ribbon_shader);

        let mut ribbons = MeshInstance3D::new_alloc();
        ribbons.set_name("BoostRibbons");
        ribbons.set_mesh(&build_slipstream_mesh());
        ribbons.set_material_override(&ribbon_mat.clone().upcast::<Material>());
        ribbons.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        root.add_child(&ribbons);

        let mut wake_shader = Shader::new_gd();
        wake_shader.set_code(GROUND_WAKE_SHADER);
        let mut wake_mat = ShaderMaterial::new_gd();
        wake_mat.set_shader(&wake_shader);

        let mut wake = MeshInstance3D::new_alloc();
        wake.set_name("BoostWake");
        wake.set_mesh(&build_ground_wake_mesh());
        wake.set_material_override(&wake_mat.clone().upcast::<Material>());
        wake.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        root.add_child(&wake);

        self.base_mut().add_child(&root);
        self.boost_root = Some(root);
        self.boost_ribbon_mat = Some(ribbon_mat);
        self.boost_wake_mat = Some(wake_mat);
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
        let model = RiderModel::build_with_bike(&style, &preset.build, bike);
        let mut materials: Vec<(pp_rider::Material, Gd<StandardMaterial3D>)> = Vec::new();
        for part in model.parts() {
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(part.name());
            node.set_mesh(&part_mesh(part, &mut materials));
            node.set_cast_shadows_setting(ShadowCastingSetting::ON);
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
    }

    fn clear_draw_alpha_overrides(&mut self) {
        for node in &mut self.parts {
            let Some(mesh) = node.get_mesh() else {
                continue;
            };
            let surfaces = mesh.get_surface_count().max(1);
            for surface in 0..surfaces {
                let Some(base) = mesh
                    .surface_get_material(surface)
                    .and_then(|material| material.try_cast::<StandardMaterial3D>().ok())
                else {
                    continue;
                };
                let mut restored = base.clone();
                let albedo = restored.get_albedo();
                restored.set_albedo(Color::from_rgba(albedo.r, albedo.g, albedo.b, 1.0));
                restored.set_transparency(Transparency::DISABLED);
                node.set_surface_override_material(surface, &restored.upcast::<Material>());
            }
        }
    }

    fn apply_draw_alpha(&mut self, alpha: f32) {
        for node in &mut self.parts {
            let Some(mesh) = node.get_mesh() else {
                continue;
            };
            let surfaces = mesh.get_surface_count().max(1);
            for surface in 0..surfaces {
                let Some(base) = mesh
                    .surface_get_material(surface)
                    .and_then(|material| material.try_cast::<StandardMaterial3D>().ok())
                else {
                    continue;
                };
                let mut faded = base.clone();
                let albedo = faded.get_albedo();
                faded.set_albedo(Color::from_rgba(
                    albedo.r,
                    albedo.g,
                    albedo.b,
                    albedo.a * alpha,
                ));
                faded.set_transparency(Transparency::ALPHA);
                node.set_surface_override_material(surface, &faded.upcast::<Material>());
            }
        }
    }

    fn apply_ghost(&mut self) {
        let mut material = StandardMaterial3D::new_gd();
        material.set_albedo(Color::from_rgba(0.55, 0.82, 1.0, 0.72));
        material.set_transparency(godot::classes::base_material_3d::Transparency::ALPHA);
        material.set_shading_mode(godot::classes::base_material_3d::ShadingMode::UNSHADED);
        material.set_cull_mode(godot::classes::base_material_3d::CullMode::DISABLED);
        let override_material = material.upcast::<godot::classes::Material>();
        for node in &mut self.parts {
            let surfaces = node
                .get_mesh()
                .map(|mesh| mesh.get_surface_count())
                .unwrap_or(1)
                .max(1);
            for surface in 0..surfaces {
                node.set_surface_override_material(surface, &override_material);
            }
            node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        }
    }
}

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

/// World-space aerodynamic slipstream ribbons trailing behind the rider.
const SLIPSTREAM_SHADER: &str = r#"
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.8;
uniform int mode = 2;

void vertex() {
    float u = UV.x;
    float seed = COLOR.r * 6.2831853;
    float flutter = sin(u * 6.0 - phase * flow_speed * 4.2 + seed) * 0.026 * u;
    VERTEX.x += flutter;
    VERTEX.y += cos(u * 4.5 - phase * flow_speed * 3.4 + seed) * 0.018 * u;
    if (mode == 1) {
        // Feather lifts the slipstream gently upward to convey lightness.
        VERTEX.y += pow(u, 1.35) * 0.42;
    } else if (mode == 3) {
        // Burst fans the wake slightly wider on activation surge.
        VERTEX.x *= 1.0 + pulse * 0.25 * u;
    }
}

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float seed = COLOR.r;

    // Soft feathered cross-section and smooth front/tail taper.
    float across = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 1.6);
    float along = smoothstep(0.0, 0.16, u) * smoothstep(1.0, 0.20, u);

    // Animated flowing wind filaments racing backward along the ribbon.
    float travel = u * 2.2 - phase * flow_speed * 1.45 + seed * 5.0;
    float band1 = 0.55 + 0.45 * sin(travel * 6.2831853);
    float dash = fract(u * 1.35 - phase * flow_speed * 1.1 + seed * 3.7);
    float filament = smoothstep(0.05, 0.30, dash) * smoothstep(0.88, 0.30, dash);
    float core = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 3.0) * filament;

    float flow = mix(0.35, 1.0, band1 * 0.55 + filament * 0.55);
    float boost_alpha = (mode == 3) ? 0.62 : (mode == 2 ? 0.54 : 0.48);
    float alpha = across * along * flow * (boost_alpha + pulse * 0.18) * intensity;

    vec3 col = mix(accent_color, secondary_color, clamp(core * 0.85 + pulse * 0.35, 0.0, 1.0));
    ALBEDO = col * (1.15 + pulse * 0.4);
    ALPHA = clamp(alpha, 0.0, 0.78);
}
"#;

/// Subtle translucent slipstream wake wash hovering just over the asphalt behind the rear wheel.
const GROUND_WAKE_SHADER: &str = r#"
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.8;
uniform int mode = 2;

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float center_dist = abs(v - 0.5) * 2.0;

    float across = pow(clamp(1.0 - center_dist, 0.0, 1.0), 1.8);
    float along = smoothstep(0.0, 0.22, u) * smoothstep(1.0, 0.12, u);

    // Swept chevron slipstream ripples travelling backward along the road.
    float chevron_u = u - center_dist * 0.28;
    float wave = fract(chevron_u * 2.6 - phase * flow_speed * 1.35);
    float ripple = smoothstep(0.0, 0.28, wave) * smoothstep(0.68, 0.28, wave);

    float base_wash = (mode == 1) ? 0.14 : (mode == 2 ? 0.16 : 0.20);
    float ripple_gain = (mode == 3) ? 0.22 : 0.16;
    float alpha = across * along * (base_wash + ripple * ripple_gain + pulse * 0.12) * intensity;

    vec3 col = mix(accent_color, secondary_color, ripple * 0.55 + pulse * 0.25);
    ALBEDO = col * 1.1;
    ALPHA = clamp(alpha, 0.0, 0.42);
}
"#;

/// Build 6 sleek curved slipstream ribbons around and behind the rider in one mesh.
fn build_slipstream_mesh() -> Gd<ArrayMesh> {
    struct RibbonSpec {
        start: Vector3,
        end: Vector3,
        half_width: f32,
        tilt: Vector3,
        seed: f32,
    }

    let specs = [
        // Upper shoulder slipstream ribbons.
        RibbonSpec {
            start: Vector3::new(-0.35, 1.24, 0.04),
            end: Vector3::new(-0.24, 1.16, 2.08),
            half_width: 0.032,
            tilt: Vector3::new(0.70, 0.71, 0.0),
            seed: 0.11,
        },
        RibbonSpec {
            start: Vector3::new(0.35, 1.24, 0.04),
            end: Vector3::new(0.24, 1.16, 2.08),
            half_width: 0.032,
            tilt: Vector3::new(0.70, -0.71, 0.0),
            seed: 0.43,
        },
        // Mid-hip aerodynamic ribbons.
        RibbonSpec {
            start: Vector3::new(-0.29, 0.80, 0.14),
            end: Vector3::new(-0.19, 0.74, 1.96),
            half_width: 0.026,
            tilt: Vector3::new(0.55, 0.83, 0.0),
            seed: 0.67,
        },
        RibbonSpec {
            start: Vector3::new(0.29, 0.80, 0.14),
            end: Vector3::new(0.19, 0.74, 1.96),
            half_width: 0.026,
            tilt: Vector3::new(0.55, -0.83, 0.0),
            seed: 0.29,
        },
        // Lower rear-triangle / wheel wake ribbons.
        RibbonSpec {
            start: Vector3::new(-0.15, 0.34, 0.30),
            end: Vector3::new(-0.09, 0.28, 2.15),
            half_width: 0.023,
            tilt: Vector3::new(0.85, 0.52, 0.0),
            seed: 0.82,
        },
        RibbonSpec {
            start: Vector3::new(0.15, 0.34, 0.30),
            end: Vector3::new(0.09, 0.28, 2.15),
            half_width: 0.023,
            tilt: Vector3::new(0.85, -0.52, 0.0),
            seed: 0.54,
        },
    ];

    const SEGMENTS: usize = 16;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut colors = PackedColorArray::new();
    let mut indices = PackedInt32Array::new();

    for spec in specs {
        let base_vertex = positions.len() as i32;
        let side = spec.tilt.normalized();
        for step in 0..=SEGMENTS {
            let t = step as f32 / SEGMENTS as f32;
            let center = spec.start.lerp(spec.end, t);
            let taper = 0.55 + 0.45 * (t * std::f32::consts::PI).sin();
            let hw = spec.half_width * taper;
            positions.push(center - side * hw);
            positions.push(center + side * hw);
            normals.push(Vector3::UP);
            normals.push(Vector3::UP);
            uvs.push(Vector2::new(t, 0.0));
            uvs.push(Vector2::new(t, 1.0));
            let color = Color::from_rgba(spec.seed, 1.0, 1.0, 1.0);
            colors.push(color);
            colors.push(color);
        }
        for step in 0..SEGMENTS {
            let i0 = base_vertex + (step * 2) as i32;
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
    }

    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    arrays.set(ArrayType::COLOR.ord() as usize, &colors.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());

    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

/// Build the subtle flat wake strip hovering just above the road behind the rear tyre.
fn build_ground_wake_mesh() -> Gd<ArrayMesh> {
    const SEGMENTS: usize = 12;
    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();

    for step in 0..=SEGMENTS {
        let t = step as f32 / SEGMENTS as f32;
        let z = 0.25 + t * 1.90;
        let hw = 0.24 + t * 0.16;
        let y = 0.055;
        positions.push(Vector3::new(-hw, y, z));
        positions.push(Vector3::new(hw, y, z));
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

    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());

    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}
