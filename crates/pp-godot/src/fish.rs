//! Blender-authored fish collectibles on the road.
//!
//! Normal collectible fish (`pp_fish`) and golden boost fish (`pp_fish_gold`)
//! are loaded as glTF meshes from [`Catalog`] and animated along the road
//! lanes.

use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::{Material, Mesh, MeshInstance3D, Node3D, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;

use crate::assets::Catalog;
use crate::road::flat_right;

/// Translucent faceted crystal/hologram shader applied over the Blender
/// origami fish glTF meshes (`COLOR_0` carries the authored facet palette).
const FISH_SHADER: &str = r#"
shader_type spatial;
render_mode blend_mix, depth_draw_always, cull_back, unshaded;

uniform vec3 rim_color : source_color = vec3(0.55, 0.95, 1.0);
uniform float base_alpha = 0.24;
uniform float rim_alpha = 0.78;
uniform float core_glow = 1.05;
uniform float rim_glow = 3.2;
uniform float fresnel_power = 1.85;

void fragment() {
    vec3 base = clamp(COLOR.rgb, vec3(0.0), vec3(1.0));
    vec3 n = normalize(NORMAL);
    vec3 v = normalize(VIEW);
    float ndotv = clamp(dot(n, v), 0.0, 1.0);
    float fresnel = pow(1.0 - ndotv, fresnel_power);
    // Keep crisp origami facet definition via gentle top-light shading.
    float facet = 0.80 + 0.28 * clamp(n.y * 0.65 + 0.35, 0.0, 1.0);
    float phase = NODE_POSITION_WORLD.x * 0.6 + NODE_POSITION_WORLD.z * 0.6;
    float pulse = 0.90 + 0.10 * sin(TIME * 3.2 + phase);
    vec3 core = base * facet * core_glow;
    vec3 rim = mix(base, rim_color, 0.65) * rim_glow;
    ALBEDO = mix(core, rim, fresnel) * pulse;
    ALPHA = clamp(mix(base_alpha, rim_alpha, fresnel), 0.0, 1.0);
}
"#;

/// Base hover height above the road surface (metres).
const HOVER_HEIGHT_M: f32 = 0.68;
/// Vertical bob amplitude (metres).
const BOB_AMPLITUDE_M: f32 = 0.055;
/// Duration of the snappy collect pop flourish (seconds).
const POP_DURATION_S: f32 = 0.35;

/// One fish the session says is still ahead.
pub struct FishSpot {
    /// Stable index from the field.
    pub index: u32,
    /// Ride distance, same scale as the rider's total distance.
    pub distance_m: f64,
    /// Lane slot. `0` is the left asphalt edge. Fish stay on the paved slots.
    pub slot: u8,
    /// Larger, gold, and glowing.
    pub golden: bool,
}

struct Live {
    index: u32,
    node: Gd<Node3D>,
    bob: f32,
}

struct Pop {
    node: Gd<Node3D>,
    age: f32,
}

/// The fish currently on the course, plus the ones popping.
pub struct FishSchool {
    root: Gd<Node3D>,
    live: Vec<Live>,
    pops: Vec<Pop>,
    mesh_coin: Option<Gd<Mesh>>,
    mesh_boost: Option<Gd<Mesh>>,
    mat_coin: Gd<ShaderMaterial>,
    mat_boost: Gd<ShaderMaterial>,
}

impl FishSchool {
    /// Parent the school under `parent` and fetch fish glTF meshes from `catalog`.
    pub fn new(parent: &mut Gd<Node3D>, catalog: &Catalog) -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("Fish");
        parent.add_child(&root);

        Self {
            root,
            live: Vec::new(),
            pops: Vec::new(),
            mesh_coin: catalog.prop("pp_fish").map(|p| p.mesh),
            mesh_boost: catalog.prop("pp_fish_gold").map(|p| p.mesh),
            mat_coin: fish_material(false),
            mat_boost: fish_material(true),
        }
    }

    /// Move the visible fish and play collects. `volume` is 0 to 1.
    pub fn sync(
        &mut self,
        spots: &[FishSpot],
        course: &pp_course::Course,
        lane: pp_view::lane::LaneSpec,
        dt: f32,
        volume: f32,
        combo: u32,
    ) {
        let dt = dt.max(0.0);
        let mut keep = Vec::new();
        for spot in spots {
            if let Some(pos) = self.live.iter().position(|live| live.index == spot.index) {
                keep.push(self.live.swap_remove(pos));
            } else {
                keep.push(self.spawn(spot));
            }
        }
        let gone = std::mem::replace(&mut self.live, keep);
        for old in gone {
            self.pops.push(Pop {
                node: old.node,
                age: 0.0,
            });
        }
        for live in &mut self.live {
            let Some(spot) = spots.iter().find(|spot| spot.index == live.index) else {
                continue;
            };
            live.bob = (live.bob + dt * 2.1).rem_euclid(std::f32::consts::TAU);
            place_fish(&mut live.node, course, lane, spot, live.bob);
        }
        self.pops.retain_mut(|pop| {
            pop.age += dt;
            let t = (pop.age / POP_DURATION_S).clamp(0.0, 1.0);
            let scale = pop_scale(t);
            pop.node.set_scale(Vector3::ONE * scale.max(0.001));
            pop.node
                .translate(Vector3::UP * dt * 1.7 * (1.0 - t * 0.45));
            pop.node.rotate_object_local(Vector3::UP, dt * 8.5);
            if pop.age >= POP_DURATION_S {
                pop.node.queue_free();
                false
            } else {
                true
            }
        });
        let _ = (combo, volume);
    }

    fn spawn(&mut self, spot: &FishSpot) -> Live {
        let mut node = Node3D::new_alloc();
        node.set_name(&format!("Fish{}", spot.index));

        let (mesh, material) = if spot.golden {
            (self.mesh_boost.as_ref(), &self.mat_boost)
        } else {
            (self.mesh_coin.as_ref(), &self.mat_coin)
        };

        if let Some(mesh) = mesh {
            let mut body = MeshInstance3D::new_alloc();
            body.set_name("Body");
            body.set_mesh(mesh);
            body.set_material_override(&material.clone().upcast::<Material>());
            body.set_cast_shadows_setting(ShadowCastingSetting::OFF);
            node.add_child(&body);
        }

        self.root.add_child(&node);
        Live {
            index: spot.index,
            node,
            bob: (spot.index as f32 * 1.37).rem_euclid(std::f32::consts::TAU),
        }
    }
}

fn fish_material(golden: bool) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(FISH_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    if golden {
        material.set_shader_parameter("rim_color", &Color::from_rgb(1.0, 0.86, 0.38).to_variant());
        material.set_shader_parameter("base_alpha", &0.30_f32.to_variant());
        material.set_shader_parameter("rim_alpha", &0.84_f32.to_variant());
        material.set_shader_parameter("core_glow", &1.25_f32.to_variant());
        material.set_shader_parameter("rim_glow", &3.8_f32.to_variant());
    } else {
        material.set_shader_parameter("rim_color", &Color::from_rgb(0.55, 0.95, 1.0).to_variant());
        material.set_shader_parameter("base_alpha", &0.24_f32.to_variant());
        material.set_shader_parameter("rim_alpha", &0.78_f32.to_variant());
        material.set_shader_parameter("core_glow", &1.05_f32.to_variant());
        material.set_shader_parameter("rim_glow", &3.2_f32.to_variant());
    }
    material
}

fn place_fish(
    node: &mut Gd<Node3D>,
    course: &pp_course::Course,
    lane: pp_view::lane::LaneSpec,
    spot: &FishSpot,
    bob: f32,
) {
    let distance = spot.distance_m;
    let position = course.position_at(distance);
    let tangent = course.tangent_at(distance);
    let tangent_v = Vector3::new(tangent[0], tangent[1], tangent[2]);
    let side = flat_right(tangent_v);
    let offset = lane.offset_for_slot(spot.slot);
    let hover = HOVER_HEIGHT_M + bob.sin() * BOB_AMPLITUDE_M;
    let origin = Vector3::new(position[0], position[1] + hover, position[2]) + side * offset;
    let toward_rider = unit_or(-tangent_v, Vector3::FORWARD);
    let up = if toward_rider.dot(Vector3::UP).abs() > 0.92 {
        Vector3::RIGHT
    } else {
        Vector3::UP
    };
    node.look_at_from_position_ex(origin, origin + toward_rider)
        .up(up)
        .done();
    node.rotate_object_local(Vector3::FORWARD, bob.sin() * 0.065);
    node.rotate_object_local(Vector3::UP, (bob * 0.85).cos() * 0.20);
}

fn pop_scale(t: f32) -> f32 {
    if t < 0.18 {
        1.0 + (t / 0.18) * 0.14
    } else {
        let u = ((t - 0.18) / 0.82).clamp(0.0, 1.0);
        1.14 * (1.0 - u) * (1.0 - u)
    }
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pop_scale_flourish_is_snappy_and_shrinks_to_zero() {
        assert!((pop_scale(0.0) - 1.0).abs() < 1.0e-5);
        assert!(pop_scale(0.18) > 1.0 && pop_scale(0.18) < 1.2);
        assert!(pop_scale(0.5) < 0.8);
        assert!(pop_scale(1.0).abs() < 1.0e-5);
    }
}
