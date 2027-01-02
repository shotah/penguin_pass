//! Resident scenery for courses built on an authored trough.

use std::collections::BTreeMap;

use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::image::Format as ImageFormat;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{
    Image, ImageTexture, MeshInstance3D, MultiMesh, MultiMeshInstance3D, Node3D, ShaderMaterial,
};
use godot::obj::Gd;
use godot::prelude::*;
use pp_atmosphere::AtmosphereState;
use pp_world_mesh::trough::{PlacedTroughProp, PreparedTrough, TroughImage, TroughMap};
use pp_world_mesh::types::MeshData;

use super::atmosphere::{Atmosphere, register_weather_material};
use super::terrain::load_world_shader;
use crate::assets::Catalog;
use crate::mesh_util::upload_mesh;
use crate::theme::{Theme, rgb};

/// Group under `Terrain` that holds every trough mesh.
pub(crate) const GROUP: &str = "Trough";
/// Distance at which near tiles swap to their coarse twin.
const DETAIL_RANGE_M: f32 = 900.0;
const FOREST_RANGE_M: f32 = 4_500.0;
const ROADSIDE_RANGE_M: f32 = 700.0;

fn material(file: &str) -> Gd<ShaderMaterial> {
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&load_world_shader(file));
    material
}

/// Terrain material for a trough course.
pub(crate) fn terrain_material(catalog: &Catalog, theme: &Theme) -> (Gd<ShaderMaterial>, bool) {
    let mut probe = ShaderMaterial::new_gd();
    let textured = catalog.bind_ground(&mut probe, theme);
    let mut mat = material("trough_terrain.gdshader");
    mat.set_shader_parameter("grass_tex", &probe.get_shader_parameter("layer0"));
    mat.set_shader_parameter("scree_tex", &probe.get_shader_parameter("layer2"));
    mat.set_shader_parameter(
        "textured",
        &(if textured { 1.0_f32 } else { 0.0 }).to_variant(),
    );
    (mat, textured)
}

fn image_texture(image: &TroughImage) -> Variant {
    let n = image.size as i32;
    Image::create_from_data(
        n,
        n,
        false,
        ImageFormat::RGBA8,
        &PackedByteArray::from(image.rgba.as_slice()),
    )
    .and_then(|mut img| {
        img.generate_mipmaps();
        ImageTexture::create_from_image(&img)
    })
    .map_or_else(Variant::nil, |t| t.to_variant())
}

fn map_texture(map: &TroughMap) -> Variant {
    let n = map.n as i32;
    let bytes: Vec<u8> = map
        .data
        .iter()
        .flatten()
        .flat_map(|v| v.to_le_bytes())
        .collect();
    Image::create_from_data(
        n,
        n,
        false,
        ImageFormat::RGBAF,
        &PackedByteArray::from(bytes.as_slice()),
    )
    .and_then(|mut img| {
        img.convert(ImageFormat::RGBAH);
        ImageTexture::create_from_image(&img)
    })
    .map_or_else(Variant::nil, |t| t.to_variant())
}

fn linear(c: [f32; 3], k: f32) -> Vector3 {
    Vector3::new(c[0].powf(2.2), c[1].powf(2.2), c[2].powf(2.2)) * k
}

fn apply_light(mat: &mut Gd<ShaderMaterial>, state: &AtmosphereState, snow: f32) {
    let (elev, azim, sun) = if state.sun_energy > 0.001 {
        (
            state.sun_elevation_deg,
            state.sun_azimuth_deg,
            linear(state.sun_color, state.sun_energy),
        )
    } else {
        (
            state.moon_elevation_deg,
            state.moon_azimuth_deg,
            linear([0.64, 0.76, 0.96], state.moon_energy),
        )
    };
    let (se, ce) = elev.max(2.0).to_radians().sin_cos();
    let (sa, ca) = azim.to_radians().sin_cos();
    let ambient = (linear(state.sky_zenith, 0.35) + linear(state.sky_horizon, 0.3))
        * state.sky_energy
        + linear(state.ambient_color, 0.4);
    let ambient = ambient * state.ambient_energy;
    for (name, value) in [
        ("haze_color", rgb(state.fog_color).to_variant()),
        ("horizon_color", rgb(state.sky_horizon).to_variant()),
        ("zenith_color", rgb(state.sky_zenith).to_variant()),
        ("sun_dir", Vector3::new(ce * sa, se, ce * ca).to_variant()),
        ("sun_light", sun.to_variant()),
        ("ambient_light", ambient.to_variant()),
        ("fog_density", state.fog_density.to_variant()),
        ("fog_energy", state.fog_energy.to_variant()),
        ("cloud_cover", state.cloud_coverage.to_variant()),
        ("snow_cover", snow.to_variant()),
    ] {
        mat.set_shader_parameter(name, &value);
    }
}

/// Pushes the live sky onto every trough material. False when `terrain` has none.
pub(crate) fn update_light(terrain: &Gd<Node3D>, state: &AtmosphereState, snow: f32) -> bool {
    let Some(group) = terrain.try_get_node_as::<Node3D>(GROUP) else {
        return false;
    };
    let mut seen = Vec::new();
    for child in group.get_children().iter_shared() {
        let Some(mat) = child
            .try_cast::<MeshInstance3D>()
            .ok()
            .and_then(|m| m.get_surface_override_material(0))
            .and_then(|m| m.try_cast::<ShaderMaterial>().ok())
        else {
            continue;
        };
        let mut mat = mat;
        if !seen.contains(&mat.instance_id()) {
            seen.push(mat.instance_id());
            apply_light(&mut mat, state, snow);
        }
    }
    true
}

fn add_mesh(
    group: &mut Gd<Node3D>,
    name: &str,
    data: &MeshData,
    mat: &Gd<ShaderMaterial>,
    shadows: bool,
) -> Option<Gd<MeshInstance3D>> {
    if data.indices.is_empty() {
        return None;
    }
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&upload_mesh(data));
    node.set_surface_override_material(0, mat);
    if !shadows {
        node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    }
    group.add_child(&node);
    Some(node)
}

/// Uploads terrain, water, streams, and props. Returns the terrain triangle count.
pub(crate) fn upload(
    terrain: &mut Gd<Node3D>,
    trough: &PreparedTrough,
    catalog: &Catalog,
    theme: &Theme,
    ground: &Gd<ShaderMaterial>,
) -> i32 {
    let mut group = Node3D::new_alloc();
    group.set_name(GROUP);

    let map = &trough.map;
    let map_tex = map_texture(map);
    let noise = image_texture(&trough.noise);
    let rect = Vector4::new(map.origin[0], map.origin[1], 1.0 / map.span(), map.cell);
    let state = Atmosphere::default_atmosphere(theme);
    let mut ground = ground.clone();
    ground.set_shader_parameter("rock_tex", &image_texture(&trough.rock));
    let mut water = material("trough_water.gdshader");
    water.set_shader_parameter("deep_color", &rgb(theme.water.deep_color).to_variant());
    water.set_shader_parameter("shallow_color", &rgb(theme.water.bank_color).to_variant());
    let mut stream = material("trough_stream.gdshader");
    stream.set_render_priority(1);
    let mut spray = material("trough_spray.gdshader");
    spray.set_render_priority(2);
    let mut solid = material("trough_solid.gdshader");
    for mat in [&mut ground, &mut water, &mut stream, &mut spray, &mut solid] {
        mat.set_shader_parameter("map_tex", &map_tex);
        mat.set_shader_parameter("map_rect", &rect.to_variant());
        mat.set_shader_parameter("noise_tex", &noise);
        mat.set_shader_parameter("water_y", &trough.water_y.to_variant());
        mat.set_shader_parameter("snow_line", &trough.snow_line.to_variant());
        apply_light(mat, &state, 0.0);
    }
    register_weather_material(&ground, true);
    register_weather_material(&solid, true);

    add_mesh(&mut group, "Water", &trough.water, &water, false);
    add_mesh(&mut group, "Streams", &trough.streams, &stream, false);
    if let Some(mut node) = add_mesh(&mut group, "Spray", &trough.spray, &spray, false) {
        node.set_extra_cull_margin(200.0);
    }
    for (i, tile) in trough.tiles.iter().enumerate() {
        let near = !tile.coarse.indices.is_empty();
        let Some(mut node) = add_mesh(&mut group, &format!("Tile{i}"), &tile.mesh, &ground, near)
        else {
            continue;
        };
        if near
            && let Some(mut coarse) = add_mesh(
                &mut group,
                &format!("TileFar{i}"),
                &tile.coarse,
                &ground,
                false,
            )
        {
            // Both levels must measure distance from the same centre.
            let bounds = node.get_aabb().merge(coarse.get_aabb());
            node.set_custom_aabb(bounds);
            coarse.set_custom_aabb(bounds);
            node.set_visibility_range_end(DETAIL_RANGE_M);
            coarse.set_visibility_range_begin(DETAIL_RANGE_M);
        }
    }
    for (i, mesh) in trough.forest.iter().enumerate() {
        if let Some(mut node) = add_mesh(&mut group, &format!("Forest{i}"), mesh, &solid, false) {
            node.set_visibility_range_end(FOREST_RANGE_M);
        }
    }
    for (i, mesh) in trough.roadside.iter().enumerate() {
        if let Some(mut node) = add_mesh(&mut group, &format!("Roadside{i}"), mesh, &solid, true) {
            node.set_visibility_range_end(ROADSIDE_RANGE_M);
        }
    }
    upload_props(&mut group, &trough.props, catalog);
    terrain.add_child(&group);
    let tris = trough.triangle_count();
    godot_print!(
        "PENGUIN_PASS_TROUGH tiles={} tris={tris} props={}",
        trough.tiles.len(),
        trough.props.len()
    );
    tris
}

fn upload_props(group: &mut Gd<Node3D>, props: &[PlacedTroughProp], catalog: &Catalog) {
    let mut by_id: BTreeMap<&str, Vec<&PlacedTroughProp>> = BTreeMap::new();
    for p in props {
        by_id.entry(p.id.as_str()).or_default().push(p);
    }
    let mut root = Node3D::new_alloc();
    root.set_name("Props");
    for (id, list) in by_id {
        let Some(prop) = catalog.prop(id) else {
            godot_warn!("trough prop '{id}' is missing");
            continue;
        };
        let size = prop.mesh.get_aabb().size;
        let extent = size.x.max(size.y).max(size.z);
        // Batch by area so small props cull together.
        let mut cells: BTreeMap<(i32, i32), Vec<Transform3D>> = BTreeMap::new();
        let mut reach = 0.0_f32;
        for p in list {
            let [x, y, z] = p.position;
            let basis = Basis::from_axis_angle(Vector3::UP, p.yaw).scaled(Vector3::splat(p.scale));
            let at = Vector3::new(x, y + prop.lift * p.scale, z);
            reach = reach.max(extent * p.scale);
            cells
                .entry(((x / 400.0).floor() as i32, (z / 400.0).floor() as i32))
                .or_default()
                .push(Transform3D::new(basis, at));
        }
        for ((cx, cz), xforms) in cells {
            let mut multi = MultiMesh::new_gd();
            multi.set_transform_format(TransformFormat::TRANSFORM_3D);
            multi.set_mesh(&prop.mesh);
            multi.set_instance_count(xforms.len() as i32);
            for (i, xf) in xforms.into_iter().enumerate() {
                multi.set_instance_transform(i as i32, xf);
            }
            let mut node = MultiMeshInstance3D::new_alloc();
            node.set_name(&format!("{id}_{cx}_{cz}"));
            node.set_multimesh(&multi);
            node.set_visibility_range_end((reach * 160.0).clamp(450.0, 4000.0));
            root.add_child(&node);
        }
    }
    group.add_child(&root);
}
