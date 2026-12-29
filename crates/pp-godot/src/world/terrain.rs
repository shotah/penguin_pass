//! Chunked heightfield. Near-road chunks are finer than the hills behind them.
//!
//! Each chunk is a function of its coordinates, the course samples, and the
//! theme seed. Chunks do not read each other's meshes.

use crate::assets::Catalog;
use crate::road::CenterSample;
use crate::theme::{Theme, rgb};
use godot::classes::base_material_3d::Flags;
use godot::classes::{MeshInstance3D, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, PathSample};
pub use pp_world::Field;
use pp_world::PlannedChunk;

/// Load a world `.gdshader` from `res://shaders/` as an independent [`Shader`].
///
/// [`load`] caches the resource. Copying code onto a fresh [`Shader`] keeps
/// runtime `set_code` patches (horizon cull, road wetness) from mutating the
/// cached resource.
pub(crate) fn load_world_shader(file_name: &str) -> Gd<Shader> {
    let path = format!("res://shaders/{file_name}");
    let loaded = load::<Shader>(path.as_str());
    let mut shader = Shader::new_gd();
    shader.set_code(&loaded.get_code());
    shader
}

#[cfg(test)]
pub(crate) const TERRAIN_SHADER: &str = include_str!("../../../../godot/shaders/terrain.gdshader");

pub(crate) fn emit_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    chunk: &PlannedChunk,
    textured: bool,
    trail: bool,
) -> i32 {
    let (data, tris) = super::bake::build_chunk_mesh(field, theme, chunk, textured, trail);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{}_{}", chunk.cx, chunk.cz));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn copy_haze(into: &mut Gd<ShaderMaterial>, from: &Gd<ShaderMaterial>) {
    for name in [
        "haze_color",
        "horizon_color",
        "ridge_haze_start",
        "ridge_haze_end",
        "ridge_haze_strength",
        "haze_start",
        "haze_end",
        "snow_cover",
    ] {
        into.set_shader_parameter(name, &from.get_shader_parameter(name));
    }
}

pub(crate) fn terrain_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("terrain.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    let _keep_vertex_colors = Flags::ALBEDO_FROM_VERTEX_COLOR;
    material
}

#[allow(unused_imports)]
pub use pp_world_mesh::terrain::{
    closed_course_field, crossing_travel_spans, crossing_water_landmarks, drawn_terrain_y,
    find_planned_chunk,
};

pub(crate) fn sample_centerline(course: &Course) -> Vec<CenterSample> {
    pp_world_mesh::terrain::sample_centerline(course)
        .into_iter()
        .map(|sample| CenterSample {
            distance_m: sample.distance_m,
            position: Vector3::new(sample.position[0], sample.position[1], sample.position[2]),
            tangent: Vector3::new(sample.tangent[0], sample.tangent[1], sample.tangent[2]),
        })
        .collect()
}

pub(crate) fn sample_path_window(
    path: &dyn PathSample,
    from_m: f64,
    to_m: f64,
) -> Vec<CenterSample> {
    pp_world_mesh::terrain::sample_path_window(path, from_m, to_m)
        .into_iter()
        .map(|sample| CenterSample {
            distance_m: sample.distance_m,
            position: Vector3::new(sample.position[0], sample.position[1], sample.position[2]),
            tangent: Vector3::new(sample.tangent[0], sample.tangent[1], sample.tangent[2]),
        })
        .collect()
}

pub(crate) fn field_from_samples_streaming(
    samples: &[CenterSample],
    theme: &Theme,
    reach_m: f32,
) -> Field {
    let mesh_samples: Vec<pp_world_mesh::terrain::CenterSample> = samples
        .iter()
        .map(|sample| pp_world_mesh::terrain::CenterSample {
            distance_m: sample.distance_m,
            position: [sample.position.x, sample.position.y, sample.position.z],
            tangent: [sample.tangent.x, sample.tangent.y, sample.tangent.z],
        })
        .collect();
    pp_world_mesh::terrain::field_from_samples_streaming(&mesh_samples, theme, reach_m)
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct GroundStyleUniforms {
    accent_color: [f32; 3],
    farmland: f32,
    desert_mode: f32,
    jungle_mode: f32,
}

fn ground_style_uniforms(ground_style: &str) -> GroundStyleUniforms {
    match ground_style {
        "desert_sand" => GroundStyleUniforms {
            accent_color: [0.83, 0.59, 0.36],
            farmland: 0.0,
            desert_mode: 1.0,
            jungle_mode: 0.0,
        },
        "farmland_crops" => GroundStyleUniforms {
            accent_color: [0.23, 0.38, 0.21],
            farmland: 1.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
        },
        "jungle_canopy" => GroundStyleUniforms {
            // Mid rainforest canopy (#3B7A47) for sunlit canopy dapples and far-ridge crowns.
            accent_color: [0.231, 0.478, 0.278],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 1.0,
        },
        _ => GroundStyleUniforms {
            accent_color: [0.43, 0.55, 0.28],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
        },
    }
}

pub(crate) fn terrain_material_for(catalog: &Catalog, theme: &Theme) -> (Gd<ShaderMaterial>, bool) {
    let mut material = terrain_material();
    material.set_shader_parameter("haze_color", &rgb(theme.fog.color).to_variant());
    material.set_shader_parameter("horizon_color", &rgb(theme.sky.horizon).to_variant());
    for index in 0..4 {
        let color = theme
            .ground
            .get(index)
            .or_else(|| theme.ground.last())
            .map(|layer| layer.color)
            .unwrap_or([0.5, 0.5, 0.5]);
        material.set_shader_parameter(&format!("layer_color{index}"), &rgb(color).to_variant());
    }
    let style = ground_style_uniforms(theme.ground_style.as_str());
    material.set_shader_parameter("accent_color", &rgb(style.accent_color).to_variant());
    material.set_shader_parameter("verge_color", &rgb(theme.verge_color).to_variant());
    let textured = catalog.bind_ground(&mut material, theme);
    material.set_shader_parameter("farmland", &style.farmland.to_variant());
    material.set_shader_parameter("desert_mode", &style.desert_mode.to_variant());
    material.set_shader_parameter("jungle_mode", &style.jungle_mode.to_variant());
    (material, textured)
}

pub(crate) fn emit_field_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    cx: i32,
    cz: i32,
    textured: bool,
) -> i32 {
    let (data, tris) = super::bake::build_field_chunk_mesh(field, theme, cx, cz, textured);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{cx}_{cz}"));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

#[cfg(test)]
mod terrain_shader_tests {
    const SHADER: &str = super::TERRAIN_SHADER;

    #[test]
    fn terrain_shader_clamps_vertex_color_before_splat() {
        assert!(
            SHADER.contains("clamp(COLOR, vec4(0.0), vec4(1.0))"),
            "terrain fragment should clamp COLOR for MSAA extrapolation"
        );
        assert!(
            !SHADER.contains("srgb_to_linear(COLOR.rgb)"),
            "terrain should not pass raw COLOR.rgb to srgb_to_linear"
        );
    }

    #[test]
    fn terrain_shader_has_stylized_surface_layers() {
        assert!(
            SHADER.contains("render_mode diffuse_burley, specular_disabled;"),
            "terrain must stay matte travel-poster (and keep horizon_peak_material replace target)"
        );
        assert!(SHADER.contains("v_road_dist = UV.x;"));
        assert!(SHADER.contains("v_concavity = UV.y;"));
        assert!(SHADER.contains("TIME * 0.012"));
        assert!(SHADER.contains("VIEW_MATRIX * vec4(perturbed_world, 0.0)"));
        assert!(SHADER.contains("near_detail"));
        assert!(SHADER.contains("mid_detail"));
    }

    #[test]
    fn terrain_shader_exposes_alpine_granite_on_steep_snow_cliffs() {
        assert!(
            SHADER.contains("alpine_cliff_mask = smoothstep(0.20, 0.38, cliff_slope)"),
            "only true steep slopes (~37..52+ deg) must transition into exposed alpine granite"
        );
        assert!(
            SHADER.contains("effective_snow_mask = snow_mask * (1.0 - alpine_cliff_mask)"),
            "snow must shear off steep alpine cliffs instead of plastering gorge walls"
        );
        assert!(
            SHADER.contains("world_pos.x * 0.055, world_pos.y * 0.095")
                && SHADER.contains("world_pos.z * 0.055, world_pos.y * 0.095"),
            "cliff granite should sample triplanar vertical coordinates so walls do not stretch"
        );
        assert!(
            !SHADER.contains("strata_phase") && !SHADER.contains("ledge_phase"),
            "alpine cliffs must not use periodic horizontal sine/triangle zebra stripes"
        );
        assert!(
            SHADER.contains("vec3(0.24, 0.29, 0.36)")
                && SHADER.contains("vec3(0.36, 0.41, 0.48)")
                && SHADER.contains("vec3(0.46, 0.50, 0.56)"),
            "exposed granite should stay in rich cool slate tones without washing out afar"
        );
        assert!(
            SHADER.contains("base = mix(base, alpine_granite, rock_expose);"),
            "exposed granite must override snow albedo on steep alpine cliffs"
        );
    }

    #[test]
    fn jungle_canopy_style_selects_jungle_mode_and_alpine_does_not() {
        let jungle = super::ground_style_uniforms("jungle_canopy");
        assert_eq!(jungle.jungle_mode, 1.0);
        assert_eq!(jungle.desert_mode, 0.0);
        assert_eq!(jungle.farmland, 0.0);

        let alpine = super::ground_style_uniforms("alpine_meadow");
        assert_eq!(alpine.jungle_mode, 0.0);
        assert_eq!(alpine.desert_mode, 0.0);
        assert_eq!(alpine.farmland, 0.0);

        let desert = super::ground_style_uniforms("desert_sand");
        assert_eq!(desert.desert_mode, 1.0);
        assert_eq!(desert.jungle_mode, 0.0);
        assert_eq!(desert.farmland, 0.0);

        let farmland = super::ground_style_uniforms("farmland_crops");
        assert_eq!(farmland.farmland, 1.0);
        assert_eq!(farmland.jungle_mode, 0.0);
        assert_eq!(farmland.desert_mode, 0.0);
    }

    #[test]
    fn terrain_shader_supports_snow_free_jungle_canopy_palette() {
        assert!(
            SHADER.contains("uniform float jungle_mode = 0.0;"),
            "terrain shader must expose the jungle_mode uniform"
        );
        assert!(
            SHADER.contains("else if (jungle_mode > 0.5)"),
            "jungle_canopy must branch before the alpine meadow and wildflower branch"
        );
        assert!(
            SHADER.contains("vec3(0.184, 0.349, 0.204)")
                && SHADER.contains("vec3(0.141, 0.329, 0.239)")
                && SHADER.contains("vec3(0.329, 0.380, 0.345)"),
            "jungle_canopy must paint #2F5934 forest floor, #24543D mossy slope, and #546158 rock"
        );
        assert!(
            SHADER.contains("* (1.0 - jungle_mode)")
                && SHADER.contains("desert_mode < 0.5 && jungle_mode < 0.5"),
            "jungle_canopy must remain snow-free even if snow_cover or a 4th layer is active"
        );
        assert!(
            SHADER.contains("desert_mode < 0.5 && farmland < 0.5 && jungle_mode < 0.5"),
            "alpine granite cliff layer must not run when jungle_mode is active"
        );
    }
}
