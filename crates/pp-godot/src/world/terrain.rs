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

pub(crate) const TERRAIN_SHADER: &str = include_str!("shaders/terrain.gdshader");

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
    let mut shader = Shader::new_gd();
    shader.set_code(TERRAIN_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    let _keep_vertex_colors = Flags::ALBEDO_FROM_VERTEX_COLOR;
    material
}

/// Matte travel-poster water for authored river ribbons (`#317688` → `#488E96`).
pub(crate) const RIVER_WATER_SHADER: &str = include_str!("shaders/river_water.gdshader");

pub(crate) fn river_water_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(RIVER_WATER_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

#[allow(unused_imports)]
pub use pp_world_mesh::terrain::{
    closed_course_field, crossing_travel_spans, crossing_water_landmarks, find_planned_chunk,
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
    let accent = match theme.ground_style.as_str() {
        "desert_sand" => [0.83, 0.59, 0.36],
        "farmland_crops" => [0.23, 0.38, 0.21],
        _ => [0.43, 0.55, 0.28],
    };
    material.set_shader_parameter("accent_color", &rgb(accent).to_variant());
    material.set_shader_parameter("verge_color", &rgb(theme.verge_color).to_variant());
    let textured = catalog.bind_ground(&mut material, theme);
    material.set_shader_parameter(
        "farmland",
        &(if theme.ground_style == "farmland_crops" {
            1.0_f32
        } else {
            0.0_f32
        })
        .to_variant(),
    );
    material.set_shader_parameter(
        "desert_mode",
        &(if theme.ground_style == "desert_sand" {
            1.0_f32
        } else {
            0.0_f32
        })
        .to_variant(),
    );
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
}
