//! Main-thread upload of [`super::bake`] buffers into the scene tree.

use std::collections::HashMap;

use godot::classes::base_material_3d::{Flags, SpecularMode};
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{
    Mesh, MeshInstance3D, MultiMesh, MultiMeshInstance3D, Node3D, OmniLight3D, Shader,
    ShaderMaterial, StandardMaterial3D,
};
use godot::obj::Gd;
use godot::prelude::*;

use pp_world::ChunkCoord;

use crate::assets::Catalog;
use crate::mesh_util;
use crate::road::{self, CenterSample};
use crate::theme::Theme;

use super::bake::{
    PreparedBridge, PreparedChunkMesh, PreparedClosedWorld, PreparedEndlessWorld,
    PreparedGalleryPiece, PreparedHut, PreparedMassif, PreparedMountPenguin, PreparedPost,
    PreparedRiver, PreparedRoadRun, PreparedScatterChunk, RoadRunKind, ScatterInstance,
};
use super::landmarks;
use super::scenery::{self, ScatterMeshCache, ScatterReport};
use super::stream::{ENDLESS_HAZE_END, ENDLESS_HAZE_START};
use super::terrain::{self, TERRAIN_SHADER, copy_haze};

const VOLCANO_PLUME_SHADER: &str = r#"shader_type spatial;
render_mode cull_disabled, blend_mix, depth_draw_opaque, unshaded;
void fragment() {
    float band = fract(UV.y - TIME * 0.08);
    float puff = smoothstep(0.15, 0.7, band);
    ALBEDO = mix(vec3(0.18, 0.16, 0.15), vec3(0.45, 0.40, 0.36), puff);
    ALPHA = (1.0 - UV.y) * 0.45;
}"#;

/// Terrain triangle accounting for [`PENGUIN_PASS_WORLD`] logging.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct TerrainUploadStats {
    pub chunks: i32,
    pub terrain_tris: i32,
    pub backdrop_tris: i32,
    pub fill_tris: i32,
    pub road_tris: i32,
    pub sample_count: usize,
}

pub(crate) fn terrain_shader_material(
    catalog: &Catalog,
    theme: &Theme,
    field: &pp_world::Field,
) -> (Gd<ShaderMaterial>, bool) {
    let (mut material, textured) = terrain::terrain_material_for(catalog, theme);
    let radius = field.haze_radius();
    material.set_shader_parameter("haze_start", &(radius * 0.45).to_variant());
    material.set_shader_parameter("haze_end", &(radius * 0.80).to_variant());
    (material, textured)
}

pub(crate) fn horizon_peak_material(shared: &Gd<ShaderMaterial>) -> Gd<ShaderMaterial> {
    let code = TERRAIN_SHADER.replacen(
        "render_mode diffuse_burley, specular_disabled;",
        "render_mode diffuse_burley, specular_disabled, cull_disabled;",
        1,
    );
    let mut shader = Shader::new_gd();
    shader.set_code(&code);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    copy_haze(&mut material, shared);
    material.set_shader_parameter("textured", &0.0_f32.to_variant());
    material.set_shader_parameter("ridge_haze_strength", &0.24_f32.to_variant());
    material
}

pub(crate) fn upload_terrain_chunk(
    parent: &mut Gd<Node3D>,
    chunk: &PreparedChunkMesh,
    material: &Gd<ShaderMaterial>,
) -> i32 {
    let mesh = mesh_util::upload_mesh(&chunk.mesh);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{}_{}", chunk.cx, chunk.cz));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    chunk.triangle_count
}

pub(crate) fn upload_far_mesh(
    parent: &mut Gd<Node3D>,
    data: &super::bake::MeshData,
    tris: i32,
    material: &Gd<ShaderMaterial>,
) -> i32 {
    let mesh = mesh_util::upload_mesh(data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Far");
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn upload_horizon_peak(
    parent: &mut Gd<Node3D>,
    data: &super::bake::MeshData,
    material: &Gd<ShaderMaterial>,
) {
    let mesh = mesh_util::upload_mesh(data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("HorizonPeak");
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    parent.add_child(&node);
}

pub(crate) fn upload_volcano(
    parent: &mut Gd<Node3D>,
    data: &super::bake::MeshData,
    material: &Gd<ShaderMaterial>,
) {
    let mesh = mesh_util::upload_mesh(data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Volcano");
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
}

pub(crate) fn upload_volcano_plume(
    parent: &mut Gd<Node3D>,
    data: &super::bake::MeshData,
    origin: [f32; 3],
) {
    let mesh = mesh_util::upload_mesh(data);
    let mut plume = MeshInstance3D::new_alloc();
    plume.set_name("Plume");
    plume.set_position(Vector3::new(origin[0], origin[1], origin[2]));
    plume.set_mesh(&mesh);
    let mut smoke = ShaderMaterial::new_gd();
    let mut smoke_shader = Shader::new_gd();
    smoke_shader.set_code(VOLCANO_PLUME_SHADER);
    smoke.set_shader(&smoke_shader);
    plume.set_surface_override_material(0, &smoke);
    parent.add_child(&plume);
}

pub(crate) fn upload_road_run(
    parent: &mut Gd<Node3D>,
    run: &PreparedRoadRun,
    catalog: &Catalog,
    theme_name: &str,
    trail: bool,
) {
    if run.mesh.positions.len() < 2 {
        return;
    }
    let mesh = mesh_util::upload_mesh(&run.mesh);
    let mut material = road_run_material(run.kind, catalog, theme_name);
    // Both `ROAD_SHADER` and `STYLIZED_ROAD_SHADER` use `depth_prepass_alpha`, so in
    // Forward Mobile they sort in the transparent pass by `render_priority`. Keep main
    // road runs strictly ahead of branch spurs so the white edge line and gravel shoulder
    // always composite cleanly over any branch junction seam.
    material.set_render_priority(if run.is_branch { 0 } else { 2 });
    let mut node = MeshInstance3D::new_alloc();
    let name = road_run_node_name(run.kind, run.index);
    node.set_name(&name);
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, &material);
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    if trail {
        node.set_position(Vector3::new(
            0.0,
            -pp_view::relief::ROAD_BED_CLEARANCE_M,
            0.0,
        ));
    }
    parent.add_child(&node);
}

fn road_run_node_name(kind: RoadRunKind, index: usize) -> String {
    match kind {
        RoadRunKind::Asphalt
        | RoadRunKind::Cobble
        | RoadRunKind::Brick
        | RoadRunKind::RoadGravel
        | RoadRunKind::RoadDirt => {
            if index == 1 {
                "Road".to_owned()
            } else {
                format!("Road{index}")
            }
        }
        _ => {
            if index == 1 {
                "Trail".to_owned()
            } else {
                format!("Trail{index}")
            }
        }
    }
}

fn road_run_material(kind: RoadRunKind, catalog: &Catalog, theme_name: &str) -> Gd<ShaderMaterial> {
    let desert = theme_name == "desert";
    match kind {
        RoadRunKind::Asphalt => road::road_material(catalog),
        RoadRunKind::Cobble => road::road_cobble_material(catalog),
        RoadRunKind::Brick => road::road_brick_material(catalog),
        RoadRunKind::RoadGravel => road::road_gravel_material(catalog),
        RoadRunKind::RoadDirt => road::road_dirt_material(catalog),
        RoadRunKind::TrailGravel => road::trail_gravel_material(catalog, desert),
        RoadRunKind::TrailDirt => road::trail_dirt_material(catalog, desert),
        RoadRunKind::TrailPlank => road::trail_plank_material(),
    }
}

pub(crate) fn upload_guard_rails(parent: &mut Gd<Node3D>, data: &super::bake::MeshData) {
    let mut mesh = mesh_util::upload_mesh(data);
    let material = matte_vertex_color_material(0.92);
    mesh.surface_set_material(0, &material);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("GuardRails");
    node.set_mesh(&mesh);
    parent.add_child(&node);
}

fn matte_vertex_color_material(roughness: f32) -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    material.set_flag(Flags::ALBEDO_FROM_VERTEX_COLOR, true);
    material.set_flag(Flags::SRGB_VERTEX_COLOR, true);
    material.set_roughness(roughness);
    material.set_metallic(0.0);
    material.set_specular(0.0);
    material.set_specular_mode(SpecularMode::DISABLED);
    material
}

pub(crate) fn upload_gallery_piece(
    parent: &mut Gd<Node3D>,
    piece: &PreparedGalleryPiece,
    catalog: &Catalog,
    attach_tunnel_lantern: bool,
) {
    let Some(prop) = catalog.prop(piece.prop_id) else {
        return;
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(piece.prop_id);
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        piece.position[0],
        piece.position[1] + prop.lift,
        piece.position[2],
    ));
    node.set_rotation(Vector3::new(piece.pitch, piece.yaw, 0.0));
    node.set_scale(Vector3::new(1.0, 1.0, piece.scale_z));
    parent.add_child(&node);
    if attach_tunnel_lantern && piece.prop_id == "pp_rock_tunnel_bay" {
        let mut light = OmniLight3D::new_alloc();
        light.set_name("TunnelLantern");
        light.set_position(Vector3::new(0.0, 4.1, 0.0));
        light.set_color(Color::from_rgb(1.0, 0.78, 0.42));
        light.set_param(LightParam::ENERGY, 2.8);
        light.set_param(LightParam::RANGE, 16.5);
        light.set_param(LightParam::ATTENUATION, 1.4);
        light.set_shadow(false);
        node.add_child(&light);
    }
}

pub(crate) fn upload_galleries(
    parent: &mut Gd<Node3D>,
    pieces: &[PreparedGalleryPiece],
    catalog: &Catalog,
) {
    if pieces.is_empty() {
        return;
    }
    let mut group = Node3D::new_alloc();
    group.set_name("Galleries");
    let tunnel_lantern_pieces: HashMap<usize, ()> = pieces
        .iter()
        .enumerate()
        .filter(|(_, piece)| piece.prop_id == "pp_rock_tunnel_bay")
        .enumerate()
        .filter_map(|(bay_index, (piece_index, _))| {
            bay_index.is_multiple_of(2).then_some((piece_index, ()))
        })
        .collect();
    for (index, piece) in pieces.iter().enumerate() {
        let mut slot = Node3D::new_alloc();
        slot.set_name(&format!("Gallery{index}"));
        let attach_tunnel_lantern = tunnel_lantern_pieces.contains_key(&index);
        upload_gallery_piece(&mut slot, piece, catalog, attach_tunnel_lantern);
        group.add_child(&slot);
    }
    parent.add_child(&group);
}

pub(crate) fn upload_rivers(parent: &mut Gd<Node3D>, rivers: &[PreparedRiver]) {
    if rivers.is_empty() {
        return;
    }
    let material = terrain::river_water_material();
    let mut group = Node3D::new_alloc();
    group.set_name("Rivers");
    for river in rivers {
        if river.mesh.positions.len() < 2 {
            continue;
        }
        let mesh = mesh_util::upload_mesh(&river.mesh);
        let mut node = MeshInstance3D::new_alloc();
        node.set_name(&format!("River_{}", river.id));
        node.set_mesh(&mesh);
        node.set_surface_override_material(0, &material);
        node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        group.add_child(&node);
    }
    parent.add_child(&group);
}

pub(crate) fn upload_bridge(parent: &mut Gd<Node3D>, bridge: &PreparedBridge, catalog: &Catalog) {
    let Some(prop) = catalog.prop(bridge.prop_id) else {
        return;
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(match bridge.prop_id {
        "pp_viaduct" => "Viaduct",
        "pp_bridge_covered" => "CoveredBridge",
        "pp_bridge_truss" => "TrussBridge",
        _ => "Bridge",
    });
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        bridge.position[0],
        bridge.position[1] + prop.lift,
        bridge.position[2],
    ));
    node.set_rotation(Vector3::new(bridge.pitch, bridge.yaw, 0.0));
    node.set_scale(Vector3::new(1.0, bridge.scale_y, bridge.scale_z));
    parent.add_child(&node);
    for piece in &bridge.water {
        let Some(water_prop) = catalog.prop(piece.prop_id) else {
            continue;
        };
        let mut water = MeshInstance3D::new_alloc();
        water.set_name("BridgeWater");
        water.set_mesh(&water_prop.mesh);
        water.set_position(Vector3::new(
            piece.position[0],
            piece.position[1],
            piece.position[2],
        ));
        water.set_rotation(Vector3::new(0.0, piece.yaw, 0.0));
        parent.add_child(&water);
    }
}

pub(crate) fn upload_mount_penguin(
    parent: &mut Gd<Node3D>,
    mount: &PreparedMountPenguin,
    catalog: &Catalog,
) {
    if let Some(prop) = catalog.prop("pp_mount_penguin") {
        let mut node = MeshInstance3D::new_alloc();
        node.set_name("MountPenguin");
        node.set_mesh(&prop.mesh);
        node.set_position(Vector3::new(
            mount.position[0],
            mount.position[1] + prop.lift,
            mount.position[2],
        ));
        node.set_rotation(Vector3::new(0.0, mount.yaw, 0.0));
        let uniform = mount.scale;
        node.set_scale(Vector3::new(uniform, uniform, uniform));
        node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        parent.add_child(&node);
    }
    upload_massifs(parent, &mount.massifs, catalog);
}

pub(crate) fn upload_massifs(
    parent: &mut Gd<Node3D>,
    massifs: &[PreparedMassif],
    catalog: &Catalog,
) {
    if massifs.is_empty() {
        return;
    }
    let mut group = Node3D::new_alloc();
    group.set_name("AlpineMassifs");
    for (index, massif) in massifs.iter().enumerate() {
        let Some(prop) = catalog.prop(massif.prop_id) else {
            continue;
        };
        let mut node = MeshInstance3D::new_alloc();
        node.set_name(&format!("Massif{index}_{}", massif.prop_id));
        node.set_mesh(&prop.mesh);
        node.set_position(Vector3::new(
            massif.position[0],
            massif.position[1] + prop.lift,
            massif.position[2],
        ));
        node.set_rotation(Vector3::new(0.0, massif.yaw, 0.0));
        let uniform = massif.scale;
        node.set_scale(Vector3::new(uniform, uniform, uniform));
        node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        group.add_child(&node);
    }
    parent.add_child(&group);
}

pub(crate) fn upload_hut(parent: &mut Gd<Node3D>, hut: &PreparedHut, catalog: &Catalog) {
    let Some(prop) = catalog.prop("pp_hut") else {
        return;
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Hut");
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        hut.position[0],
        hut.position[1],
        hut.position[2],
    ));
    node.set_rotation(Vector3::new(0.0, hut.yaw, 0.0));
    parent.add_child(&node);
}

pub(crate) fn upload_start_arch(
    parent: &mut Gd<Node3D>,
    arch: &super::bake::PreparedArch,
    catalog: &Catalog,
) {
    let Some(prop) = catalog.prop("pp_start_arch") else {
        return;
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("StartArch");
    node.set_mesh(&prop.mesh);
    let origin = Vector3::new(arch.origin[0], arch.origin[1] + prop.lift, arch.origin[2]);
    let aim = Vector3::new(arch.aim[0], arch.aim[1] + prop.lift, arch.aim[2]);
    node.look_at_from_position(origin, aim);
    parent.add_child(&node);
}

pub(crate) fn upload_zone_furniture(
    parent: &mut Gd<Node3D>,
    furniture: &[super::bake::PreparedFurniture],
    catalog: &Catalog,
) {
    use std::collections::HashMap;

    if furniture.is_empty() {
        return;
    }
    let mut by_prop: HashMap<&str, Vec<&super::bake::PreparedFurniture>> = HashMap::new();
    for piece in furniture {
        by_prop.entry(piece.prop_id).or_default().push(piece);
    }
    let mut group = Node3D::new_alloc();
    group.set_name("ZoneFurniture");
    for (prop_id, pieces) in by_prop {
        let Some(prop) = catalog.prop(prop_id) else {
            continue;
        };
        let mut multi = MultiMesh::new_gd();
        multi.set_transform_format(TransformFormat::TRANSFORM_3D);
        multi.set_mesh(&prop.mesh);
        multi.set_instance_count(pieces.len() as i32);
        for (index, piece) in pieces.iter().enumerate() {
            let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, piece.yaw, 0.0))
                .scaled(Vector3::new(piece.scale, piece.scale, piece.scale));
            let pos = Vector3::new(
                piece.position[0],
                piece.position[1] + prop.lift * piece.scale,
                piece.position[2],
            );
            multi.set_instance_transform(index as i32, Transform3D::new(basis, pos));
        }
        let mut node = MultiMeshInstance3D::new_alloc();
        node.set_name(prop_id);
        node.set_multimesh(&multi);
        group.add_child(&node);
    }
    if group.get_child_count() > 0 {
        parent.add_child(&group);
    }
}

pub(crate) fn upload_posts(parent: &mut Gd<Node3D>, posts: &[PreparedPost], catalog: &Catalog) {
    // `plan_posts` stores `at[1] + 0.08 + height * 0.5` (0.83 m for markers, 0.43 m for
    // delineators). Subtract that baked offset to recover road-verge ground elevation `at[1]`
    // so both Blender glTF post types sit cleanly at ground level with buried roots below.
    let mut marker_positions = Vec::new();
    let mut delineator_positions = Vec::new();
    for post in posts {
        if post.kind == "marker" {
            marker_positions.push(Vector3::new(
                post.position[0],
                post.position[1] - 0.83,
                post.position[2],
            ));
        } else {
            delineator_positions.push(Vector3::new(
                post.position[0],
                post.position[1] - 0.43,
                post.position[2],
            ));
        }
    }

    let mut group = Node3D::new_alloc();
    group.set_name("Posts");
    if !marker_positions.is_empty()
        && let Some(prop) = catalog.prop("pp_milestone")
    {
        add_post_multimesh(
            &mut group,
            "Markers",
            &prop.mesh,
            prop.lift,
            &marker_positions,
        );
    }
    if !delineator_positions.is_empty()
        && let Some(prop) = catalog.prop("pp_delineator")
    {
        add_post_multimesh(
            &mut group,
            "Delineators",
            &prop.mesh,
            prop.lift,
            &delineator_positions,
        );
    }
    parent.add_child(&group);
}

fn add_post_multimesh(
    parent: &mut Gd<Node3D>,
    name: &str,
    mesh: &Gd<Mesh>,
    lift: f32,
    positions: &[Vector3],
) {
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(mesh);
    multi.set_instance_count(positions.len() as i32);
    for (index, &pos) in positions.iter().enumerate() {
        let lifted = Vector3::new(pos.x, pos.y + lift, pos.z);
        multi.set_instance_transform(index as i32, Transform3D::new(Basis::IDENTITY, lifted));
    }
    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_multimesh(&multi);
    parent.add_child(&node);
}

fn scatter_instances_to_scenery(instances: &[ScatterInstance]) -> Vec<scenery::Instance> {
    instances
        .iter()
        .map(|i| scenery::Instance {
            position: Vector3::new(i.position[0], i.position[1], i.position[2]),
            yaw: i.yaw,
            scale: i.scale,
            slope: i.slope,
        })
        .collect()
}

pub(crate) fn upload_scatter_chunk(
    parent: &mut Gd<Node3D>,
    _field: &pp_world::Field,
    _theme: &Theme,
    catalog: &Catalog,
    layer: &crate::theme::ScatterLayer,
    chunk: &PreparedScatterChunk,
    cache: &ScatterMeshCache,
) {
    if chunk.instances.is_empty() {
        return;
    }
    let planned = scatter_instances_to_scenery(&chunk.instances);
    let library = catalog.props_for(layer);
    let fallback = cache
        .meshes
        .get(layer.kind.as_str())
        .map(|mesh| crate::assets::ScatterProp {
            mesh: mesh.clone().upcast(),
            lift: 0.0,
            footprint_radius_m: 0.0,
        });
    if library.is_empty() {
        if let Some(prop) = fallback {
            scenery::spawn_chunk(parent, &prop, layer, chunk.cx, chunk.cz, 0, &planned);
        }
        return;
    }
    let mut groups: Vec<Vec<scenery::Instance>> = vec![Vec::new(); library.len()];
    for instance in planned {
        let index = scenery::variant_index(&instance, library.len());
        groups[index].push(instance);
    }
    for (index, group) in groups.iter().enumerate() {
        if group.is_empty() {
            continue;
        }
        scenery::spawn_chunk(
            parent,
            &library[index],
            layer,
            chunk.cx,
            chunk.cz,
            index as i32,
            group,
        );
    }
}

pub(crate) fn upload_closed_world(
    parent: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    theme: &Theme,
) -> (ScatterReport, TerrainUploadStats, Vec<CenterSample>) {
    let course = prepared.course.as_ref();
    let (mut terrain_material, _) = terrain_shader_material(catalog, theme, &prepared.field);
    terrain_material.set_shader_parameter(
        "textured",
        &(if prepared.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
    );
    let horizon_mat = horizon_peak_material(&terrain_material);

    let mut terrain_group = Node3D::new_alloc();
    terrain_group.set_name("Terrain");
    parent.add_child(&terrain_group);

    let mut stats = TerrainUploadStats {
        sample_count: prepared.samples.len(),
        ..TerrainUploadStats::default()
    };
    for chunk in &prepared.chunks {
        stats.terrain_tris += upload_terrain_chunk(&mut terrain_group, chunk, &terrain_material);
        stats.chunks += 1;
    }
    if let Some((ref far_mesh, tris)) = prepared.far {
        stats.backdrop_tris =
            upload_far_mesh(&mut terrain_group, far_mesh, tris, &terrain_material);
    }
    if theme.name != "farmland" {
        if let Some(ref horizon) = prepared.horizon {
            upload_horizon_peak(&mut terrain_group, horizon, &horizon_mat);
        }
        if let Some(ref mount) = prepared.mount_penguin {
            upload_mount_penguin(&mut terrain_group, mount, catalog);
        }
        if let Some(ref volcano) = prepared.volcano_mesh {
            upload_volcano(&mut terrain_group, volcano, &horizon_mat);
        }
        if let Some((ref plume, origin)) = prepared.volcano_plume {
            upload_volcano_plume(&mut terrain_group, plume, origin);
        }
    }

    upload_rivers(&mut terrain_group, &prepared.rivers);
    for bridge in &prepared.bridges {
        upload_bridge(parent, bridge, catalog);
    }
    upload_galleries(parent, &prepared.galleries, catalog);
    if let Some(ref hut) = prepared.hut {
        upload_hut(parent, hut, catalog);
    }

    landmarks::spawn(
        parent,
        course,
        &prepared.field,
        theme,
        &prepared.placed,
        catalog,
    );

    for run in &prepared.road_runs {
        upload_road_run(parent, run, catalog, &theme.name, prepared.trail);
    }

    let cache = ScatterMeshCache::new();
    for chunk in &prepared.scatter_chunks {
        let Some(layer) = prepared.scatter_layers.get(chunk.layer_index) else {
            continue;
        };
        upload_scatter_chunk(
            &mut terrain_group,
            &prepared.field,
            theme,
            catalog,
            layer,
            chunk,
            &cache,
        );
    }
    godot_print!(
        "PENGUIN_PASS_SCATTER count={} trees={}",
        prepared.scatter_report.count,
        count_trees(&prepared.scatter_layers, &prepared.scatter_chunks)
    );

    if !prepared.trail {
        if let Some(ref rails) = prepared.guard_rails {
            upload_guard_rails(parent, rails);
        }
        if let Some(ref arch) = prepared.arch {
            upload_start_arch(parent, arch, catalog);
        }
        upload_posts(parent, &prepared.posts, catalog);
        upload_zone_furniture(parent, &prepared.furniture, catalog);
    }

    super::crowds::spawn_course_crowds(parent, course, &prepared.field, theme, catalog);

    stats.road_tris = prepared.samples.len().saturating_sub(1) as i32 * 2;

    let samples: Vec<CenterSample> = prepared
        .samples
        .iter()
        .map(|s| CenterSample {
            distance_m: s.distance_m,
            position: Vector3::new(s.position[0], s.position[1], s.position[2]),
            tangent: Vector3::new(s.tangent[0], s.tangent[1], s.tangent[2]),
        })
        .collect();

    (prepared.scatter_report.clone(), stats, samples)
}

fn count_trees(layers: &[crate::theme::ScatterLayer], chunks: &[PreparedScatterChunk]) -> i32 {
    let mut trees = 0;
    for chunk in chunks {
        if layers
            .get(chunk.layer_index)
            .is_some_and(|l| l.kind == "tree")
        {
            trees += chunk.instances.len() as i32;
        }
    }
    trees
}

pub(crate) fn upload_endless_primeds(
    parent: &mut Gd<Node3D>,
    prepared: &PreparedEndlessWorld,
    catalog: &Catalog,
    theme: &Theme,
    chunk_root: &mut Gd<Node3D>,
    coords: &[ChunkCoord],
) -> HashMap<(i32, i32), Gd<Node3D>> {
    let (mut material, _) = terrain_shader_material(catalog, theme, &prepared.field);
    material.set_shader_parameter("haze_start", &ENDLESS_HAZE_START.to_variant());
    material.set_shader_parameter("haze_end", &ENDLESS_HAZE_END.to_variant());
    material.set_shader_parameter(
        "textured",
        &(if prepared.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
    );

    let cache = ScatterMeshCache::new();
    let mut chunks = HashMap::new();

    for coord in coords {
        let name = format!("Chunk{}_{}", coord.x, coord.z);
        let mut group = Node3D::new_alloc();
        group.set_name(&name);
        chunk_root.add_child(&group);

        if let Some(chunk) = prepared
            .primed_chunks
            .iter()
            .find(|c| c.cx == coord.x && c.cz == coord.z)
        {
            upload_terrain_chunk(&mut group, chunk, &material);
        }

        for sc in prepared
            .scatter_chunks
            .iter()
            .filter(|c| c.cx == coord.x && c.cz == coord.z)
        {
            let Some(layer) = prepared.scatter_layers.get(sc.layer_index) else {
                continue;
            };
            upload_scatter_chunk(
                &mut group,
                &prepared.field,
                theme,
                catalog,
                layer,
                sc,
                &cache,
            );
        }

        chunks.insert((coord.x, coord.z), group);
    }

    for run in &prepared.road_runs {
        upload_road_run(parent, run, catalog, &theme.name, false);
    }

    chunks
}
