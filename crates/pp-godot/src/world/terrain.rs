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

/// Load a cached world `.gdshader` from `res://shaders/`.
///
/// Returns the shared [`Shader`] resource from Godot's resource cache so each
/// material reuses one Vulkan pipeline instead of compiling duplicate shaders.
/// Callers that need a private copy with edited code (for example horizon cull)
/// should allocate their own [`Shader::new_gd()`] like `upload::horizon_peak_material`.
pub(crate) fn load_world_shader(file_name: &str) -> Gd<Shader> {
    let path = format!("res://shaders/{file_name}");
    load::<Shader>(path.as_str())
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Terrain);
    tris
}

pub(crate) fn copy_haze(into: &mut Gd<ShaderMaterial>, from: &Gd<ShaderMaterial>) {
    for name in [
        "haze_color",
        "horizon_color",
        "ridge_haze_start",
        "ridge_haze_end",
        "ridge_haze_strength",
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
    volcanic_mode: f32,
    coast_mode: f32,
    gorge_mode: f32,
    fjord_mode: f32,
    vineyard_mode: f32,
    salt_mode: f32,
    harbour_mode: f32,
}

fn ground_style_uniforms(ground_style: &str) -> GroundStyleUniforms {
    match ground_style {
        "desert_sand" => GroundStyleUniforms {
            accent_color: [0.83, 0.59, 0.36],
            farmland: 0.0,
            desert_mode: 1.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "farmland_crops" => GroundStyleUniforms {
            accent_color: [0.23, 0.38, 0.21],
            farmland: 1.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "jungle_canopy" => GroundStyleUniforms {
            // Sunlit warm fern-green (#557E34) for jungle clearings and far-ridge crowns.
            accent_color: [0.335, 0.495, 0.205],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 1.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "cinder_ash" => GroundStyleUniforms {
            // Weathered oxidized scoria (#6B5348) accent over charcoal cinder ash.
            accent_color: [0.420, 0.325, 0.282],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 1.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "coast_strand" => GroundStyleUniforms {
            // Coastal marram dune grass (#7A8F4A) over tidewater strand sand.
            accent_color: [0.478, 0.561, 0.290],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 1.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "gorge_limestone" => GroundStyleUniforms {
            // Temperate sunlit oak-bench grass (#526F3D) over pale limestone gorge benches.
            accent_color: [0.322, 0.435, 0.239],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 1.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "fjord_turf" => GroundStyleUniforms {
            // Cold Nordic shelf turf (#4A6238) over wet cleaved blue-slate fjord walls.
            accent_color: [0.290, 0.384, 0.220],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 1.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "vineyard_rows" => GroundStyleUniforms {
            // Sunlit Tuscan vine-leaf olive (#4F6B38) over warm terrace earth.
            accent_color: [0.310, 0.420, 0.220],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 1.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
        },
        "salt_playa" => GroundStyleUniforms {
            // Luminous evaporite salt crust (#E8E2D4) framed by ochre mesa sandstone.
            accent_color: [0.835, 0.780, 0.675],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 1.0,
            harbour_mode: 0.0,
        },
        "harbour_quay" => GroundStyleUniforms {
            // Warm weathered harbour quay stone & maritime coastal downs turf (#4A6A38).
            accent_color: [0.290, 0.416, 0.220],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 1.0,
        },
        _ => GroundStyleUniforms {
            accent_color: [0.43, 0.55, 0.28],
            farmland: 0.0,
            desert_mode: 0.0,
            jungle_mode: 0.0,
            volcanic_mode: 0.0,
            coast_mode: 0.0,
            gorge_mode: 0.0,
            fjord_mode: 0.0,
            vineyard_mode: 0.0,
            salt_mode: 0.0,
            harbour_mode: 0.0,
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
    material.set_shader_parameter("volcanic_mode", &style.volcanic_mode.to_variant());
    material.set_shader_parameter("coast_mode", &style.coast_mode.to_variant());
    material.set_shader_parameter("gorge_mode", &style.gorge_mode.to_variant());
    material.set_shader_parameter("fjord_mode", &style.fjord_mode.to_variant());
    material.set_shader_parameter("vineyard_mode", &style.vineyard_mode.to_variant());
    material.set_shader_parameter("salt_mode", &style.salt_mode.to_variant());
    material.set_shader_parameter("harbour_mode", &style.harbour_mode.to_variant());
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Terrain);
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
            SHADER.contains(
                "effective_snow_mask = snow_mask * (1.0 - max(alpine_cliff_mask, fjord_cliff_mask))"
            ),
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
        assert_eq!(farmland.volcanic_mode, 0.0);

        let volcanic = super::ground_style_uniforms("cinder_ash");
        assert_eq!(volcanic.volcanic_mode, 1.0);
        assert_eq!(volcanic.jungle_mode, 0.0);
        assert_eq!(volcanic.desert_mode, 0.0);
        assert_eq!(volcanic.farmland, 0.0);
        assert_eq!(volcanic.coast_mode, 0.0);

        let coast = super::ground_style_uniforms("coast_strand");
        assert_eq!(coast.coast_mode, 1.0);
        assert_eq!(coast.volcanic_mode, 0.0);
        assert_eq!(coast.jungle_mode, 0.0);
        assert_eq!(coast.desert_mode, 0.0);
        assert_eq!(coast.farmland, 0.0);
        assert_eq!(coast.gorge_mode, 0.0);

        let gorge = super::ground_style_uniforms("gorge_limestone");
        assert_eq!(gorge.gorge_mode, 1.0);
        assert_eq!(gorge.coast_mode, 0.0);
        assert_eq!(gorge.volcanic_mode, 0.0);
        assert_eq!(gorge.jungle_mode, 0.0);
        assert_eq!(gorge.desert_mode, 0.0);
        assert_eq!(gorge.farmland, 0.0);
        assert_eq!(gorge.fjord_mode, 0.0);

        let fjord = super::ground_style_uniforms("fjord_turf");
        assert_eq!(fjord.fjord_mode, 1.0);
        assert_eq!(fjord.gorge_mode, 0.0);
        assert_eq!(fjord.coast_mode, 0.0);
        assert_eq!(fjord.volcanic_mode, 0.0);
        assert_eq!(fjord.jungle_mode, 0.0);
        assert_eq!(fjord.desert_mode, 0.0);
        assert_eq!(fjord.farmland, 0.0);
        assert_eq!(fjord.vineyard_mode, 0.0);

        let vineyard = super::ground_style_uniforms("vineyard_rows");
        assert_eq!(vineyard.vineyard_mode, 1.0);
        assert_eq!(vineyard.fjord_mode, 0.0);
        assert_eq!(vineyard.gorge_mode, 0.0);
        assert_eq!(vineyard.coast_mode, 0.0);
        assert_eq!(vineyard.volcanic_mode, 0.0);
        assert_eq!(vineyard.jungle_mode, 0.0);
        assert_eq!(vineyard.desert_mode, 0.0);
        assert_eq!(vineyard.farmland, 0.0);
        assert_eq!(vineyard.salt_mode, 0.0);

        let salt = super::ground_style_uniforms("salt_playa");
        assert_eq!(salt.salt_mode, 1.0);
        assert_eq!(salt.harbour_mode, 0.0);
        assert_eq!(salt.vineyard_mode, 0.0);
        assert_eq!(salt.fjord_mode, 0.0);
        assert_eq!(salt.gorge_mode, 0.0);
        assert_eq!(salt.coast_mode, 0.0);
        assert_eq!(salt.volcanic_mode, 0.0);
        assert_eq!(salt.jungle_mode, 0.0);
        assert_eq!(salt.desert_mode, 0.0);
        assert_eq!(salt.farmland, 0.0);

        let harbour = super::ground_style_uniforms("harbour_quay");
        assert_eq!(harbour.harbour_mode, 1.0);
        assert_eq!(harbour.salt_mode, 0.0);
        assert_eq!(harbour.vineyard_mode, 0.0);
        assert_eq!(harbour.fjord_mode, 0.0);
        assert_eq!(harbour.gorge_mode, 0.0);
        assert_eq!(harbour.coast_mode, 0.0);
        assert_eq!(harbour.volcanic_mode, 0.0);
        assert_eq!(harbour.jungle_mode, 0.0);
        assert_eq!(harbour.desert_mode, 0.0);
        assert_eq!(harbour.farmland, 0.0);
    }

    #[test]
    fn terrain_shader_supports_harbour_quay_palette() {
        assert!(
            SHADER.contains("uniform float harbour_mode = 0.0;"),
            "terrain shader must expose the harbour_mode uniform"
        );
        assert!(
            SHADER.contains("else if (harbour_mode > 0.5)"),
            "harbour_quay must branch before the alpine meadow and farmland branches"
        );
        assert!(
            SHADER.contains("base = mix(base, harbour_quay_rock, rock_expose);"),
            "harbour_quay steep cuts must render weathered coastal harbour granite"
        );
    }

    #[test]
    fn terrain_shader_supports_salt_playa_palette() {
        assert!(
            SHADER.contains("uniform float salt_mode = 0.0;"),
            "terrain shader must expose the salt_mode uniform"
        );
        assert!(
            SHADER.contains("else if (salt_mode > 0.5)"),
            "salt_playa must branch before the alpine meadow and farmland branches"
        );
        assert!(
            SHADER.contains("base = mix(base, salt_mesa_rock, rock_expose);"),
            "salt_playa steep cuts must render stratified desert mesa sandstone"
        );
    }

    #[test]
    fn terrain_shader_supports_vineyard_rows_palette() {
        assert!(
            SHADER.contains("uniform float vineyard_mode = 0.0;"),
            "terrain shader must expose the vineyard_mode uniform"
        );
        assert!(
            SHADER.contains("else if (vineyard_mode > 0.5)"),
            "vineyard_rows must branch before the alpine meadow and farmland branches"
        );
        assert!(
            SHADER.contains("base = mix(base, vineyard_terrace_rock, rock_expose);"),
            "vineyard_rows steep cuts must render warm Mediterranean terrace stone"
        );
    }

    #[test]
    fn terrain_shader_supports_fjord_turf_palette() {
        assert!(
            SHADER.contains("uniform float fjord_mode = 0.0;"),
            "terrain shader must expose the fjord_mode uniform"
        );
        assert!(
            SHADER.contains("else if (fjord_mode > 0.5)"),
            "fjord_turf must branch before the alpine meadow and wildflower branch"
        );
        assert!(
            SHADER.contains("base = mix(base, fjord_slate_rock, rock_expose);"),
            "fjord_turf steep cliffs must render wet cleaved blue-slate fjord walls"
        );
    }

    #[test]
    fn terrain_shader_supports_gorge_limestone_palette() {
        assert!(
            SHADER.contains("uniform float gorge_mode = 0.0;"),
            "terrain shader must expose the gorge_mode uniform"
        );
        assert!(
            SHADER.contains("else if (gorge_mode > 0.5)"),
            "gorge_limestone must branch before the alpine meadow and wildflower branch"
        );
        assert!(
            SHADER.contains("base = mix(base, gorge_limestone_rock, rock_expose);"),
            "gorge_limestone steep cliffs must render warm bedded limestone gorge walls"
        );
    }

    #[test]
    fn terrain_shader_supports_coast_strand_palette() {
        assert!(
            SHADER.contains("uniform float coast_mode = 0.0;"),
            "terrain shader must expose the coast_mode uniform"
        );
        assert!(
            SHADER.contains("else if (coast_mode > 0.5)"),
            "coast_strand must branch before the alpine meadow and wildflower branch"
        );
        assert!(
            SHADER.contains("base = mix(base, coast_headland_rock, rock_expose);"),
            "coast_strand steep cliffs must render weathered coastal headland rock"
        );
    }

    #[test]
    fn terrain_shader_supports_volcanic_cinder_ash_palette() {
        assert!(
            SHADER.contains("uniform float volcanic_mode = 0.0;"),
            "terrain shader must expose the volcanic_mode uniform"
        );
        assert!(
            SHADER.contains("else if (volcanic_mode > 0.5)"),
            "cinder_ash must branch before the alpine meadow and wildflower branch"
        );
        assert!(
            SHADER.contains("base = mix(base, volcanic_basalt, rock_expose);"),
            "volcanic_mode must apply triplanar cleaved dark basalt on steep crater slopes"
        );
        assert!(
            SHADER.contains("uniform sampler2D cliff_tex")
                && SHADER.contains("uniform sampler2D cliff_normal")
                && SHADER.contains("texture(cliff_tex, uv_zy)")
                && SHADER.contains("texture(cliff_normal, uv_zy)"),
            "terrain shader must sample triplanar cliff albedo and normal maps on steep cliffs"
        );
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
