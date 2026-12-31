//! Main-thread upload of [`super::bake`] buffers into the scene tree.

use std::collections::{HashMap, HashSet};

use godot::classes::base_material_3d::{Flags, SpecularMode};
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::{
    ArrayOccluder3D, MeshInstance3D, Node3D, OccluderInstance3D, OmniLight3D, ProjectSettings,
    Shader, ShaderMaterial, StandardMaterial3D,
};
use godot::obj::Gd;
use godot::prelude::*;

use pp_course::Course;
use pp_world::{ChunkCoord, ChunkPlanner, FanVariant, PlannerConfig};

use crate::assets::{Catalog, variant_seed_xz};
use crate::mesh_util;
use crate::road;
use crate::theme::Theme;

use super::bake::{
    CenterPoint, PreparedBridge, PreparedChunkMesh, PreparedClosedWorld, PreparedEndlessWorld,
    PreparedFurniture, PreparedGalleryPiece, PreparedHut, PreparedMassif, PreparedMountPenguin,
    PreparedPost, PreparedRiver, PreparedRoadRun, PreparedScatterChunk, PreparedWaterKind,
    RoadRunKind, ScatterInstance, closed_course_sync_ready_coords,
};
use super::landmarks::stream::LandmarkStream;
use super::scenery::{self, ScatterMeshCache, ScatterReport};
use super::stream::{ENDLESS_HAZE_END, ENDLESS_HAZE_START};
use super::terrain::{self, copy_haze, load_world_shader};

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
    let loaded = load_world_shader("terrain.gdshader");
    let code = loaded.get_code().to_string().replacen(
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
    // Layer 1 (cameras/lights) + layer 2 (terrain-only damp bank decals).
    node.set_layer_mask(super::water::TERRAIN_DECAL_RECEIVER_LAYERS);
    parent.add_child(&node);
    attach_terrain_occluder(parent, chunk);
    chunk.triangle_count
}

/// Coarse occluder cell, in metres. Draw meshes stay finer than this.
const OCCLUDER_CELL_M: f32 = 32.0;
const OCCLUDER_CHUNK_M: f32 = 128.0;

fn occlusion_culling_enabled() -> bool {
    match std::env::var("PENGUIN_PASS_OCCLUSION").ok().as_deref() {
        Some("0" | "false" | "off" | "no") => false,
        Some("1" | "true" | "on" | "yes") => true,
        _ => ProjectSettings::singleton()
            .get_setting("rendering/occlusion_culling/use_occlusion_culling")
            .booleanize(),
    }
}

fn apply_viewport_occlusion(node: &Gd<Node3D>) {
    if !occlusion_culling_enabled() {
        return;
    }
    if let Some(mut viewport) = node.get_viewport()
        && !viewport.is_using_occlusion_culling()
    {
        viewport.set_use_occlusion_culling(true);
        godot_print!("PENGUIN_PASS_OCCLUSION on");
    }
}

fn ignore_occlusion(node: &mut Gd<MeshInstance3D>) {
    node.set_ignore_occlusion_culling(true);
}

fn attach_terrain_occluder(parent: &mut Gd<Node3D>, chunk: &PreparedChunkMesh) {
    apply_viewport_occlusion(parent);
    if !occlusion_culling_enabled() {
        return;
    }
    let Some((vertices, indices)) = coarse_terrain_occluder(chunk) else {
        return;
    };
    let mut occluder = ArrayOccluder3D::new_gd();
    occluder.set_arrays(&vertices, &indices);
    let mut node = OccluderInstance3D::new_alloc();
    node.set_name(&format!("Occluder{}_{}", chunk.cx, chunk.cz));
    node.set_occluder(&occluder);
    parent.add_child(&node);
}

fn coarse_terrain_occluder(
    chunk: &PreparedChunkMesh,
) -> Option<(PackedVector3Array, PackedInt32Array)> {
    let surface = surface_heights(&chunk.mesh.positions);
    if surface.len() < 3 {
        return None;
    }
    let steps = (OCCLUDER_CHUNK_M / OCCLUDER_CELL_M).round() as i32;
    let n = steps + 1;
    let origin_x = chunk.cx as f32 * OCCLUDER_CHUNK_M;
    let origin_z = chunk.cz as f32 * OCCLUDER_CHUNK_M;
    let mut vertices = PackedVector3Array::new();
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * OCCLUDER_CELL_M;
            let z = origin_z + iz as f32 * OCCLUDER_CELL_M;
            let y = conservative_height(&surface, x, z)?;
            vertices.push(Vector3::new(x, y, z));
        }
    }
    let mut indices = PackedInt32Array::new();
    for iz in 0..steps {
        for ix in 0..steps {
            let i00 = iz * n + ix;
            let i10 = i00 + 1;
            let i01 = i00 + n;
            let i11 = i01 + 1;
            indices.push(i00);
            indices.push(i10);
            indices.push(i01);
            indices.push(i10);
            indices.push(i11);
            indices.push(i01);
        }
    }
    Some((vertices, indices))
}

fn surface_heights(positions: &[[f32; 3]]) -> Vec<(f32, f32, f32)> {
    let mut best: HashMap<(i32, i32), (f32, f32, f32)> = HashMap::new();
    for &[x, y, z] in positions {
        let key = ((x * 4.0).round() as i32, (z * 4.0).round() as i32);
        best.entry(key)
            .and_modify(|sample| {
                if y > sample.1 {
                    *sample = (x, y, z);
                }
            })
            .or_insert((x, y, z));
    }
    best.into_values().collect()
}

fn conservative_height(surface: &[(f32, f32, f32)], x: f32, z: f32) -> Option<f32> {
    let half = OCCLUDER_CELL_M;
    let mut min_y = f32::MAX;
    let mut found = false;
    let mut nearest_d2 = f32::MAX;
    let mut nearest_y = 0.0;
    for &(sx, sy, sz) in surface {
        let dx = sx - x;
        let dz = sz - z;
        let d2 = dx * dx + dz * dz;
        if d2 < nearest_d2 {
            nearest_d2 = d2;
            nearest_y = sy;
        }
        if dx.abs() <= half && dz.abs() <= half {
            min_y = min_y.min(sy);
            found = true;
        }
    }
    if found {
        Some(min_y)
    } else if nearest_d2.is_finite() {
        Some(nearest_y)
    } else {
        None
    }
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
    plume.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    let mut smoke = ShaderMaterial::new_gd();
    let smoke_shader = load_world_shader("volcano_plume.gdshader");
    smoke.set_shader(&smoke_shader);
    plume.set_surface_override_material(0, &smoke);
    parent.add_child(&plume);
}

pub(crate) fn upload_road_run(
    parent: &mut Gd<Node3D>,
    run: &PreparedRoadRun,
    catalog: &Catalog,
    theme: &Theme,
    trail: bool,
) {
    if run.mesh.positions.len() < 2 {
        return;
    }
    let mesh = mesh_util::upload_mesh(&run.mesh);
    let mut material = road_run_material(run.kind, catalog, theme);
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
    ignore_occlusion(&mut node);
    if trail {
        node.set_position(Vector3::new(0.0, -pp_ground::ROAD_BED_CLEARANCE_M, 0.0));
    }
    parent.add_child(&node);
}

fn road_run_node_name(kind: RoadRunKind, index: usize) -> String {
    match kind {
        RoadRunKind::Asphalt
        | RoadRunKind::Cobble
        | RoadRunKind::Brick
        | RoadRunKind::RoadGravel
        | RoadRunKind::RoadDirt
        | RoadRunKind::RoadSalt => {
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

fn road_run_material(kind: RoadRunKind, catalog: &Catalog, theme: &Theme) -> Gd<ShaderMaterial> {
    let desert = theme.trail_tint == "desert";
    match kind {
        RoadRunKind::Asphalt => road::road_material(catalog, theme),
        RoadRunKind::Cobble => road::road_cobble_material(catalog, theme),
        RoadRunKind::Brick => road::road_brick_material(catalog, theme),
        RoadRunKind::RoadGravel => road::road_gravel_material(catalog, theme),
        RoadRunKind::RoadDirt => road::road_dirt_material(catalog, theme),
        RoadRunKind::RoadSalt => road::road_salt_material(catalog, theme),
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
    ignore_occlusion(&mut node);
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

#[must_use]
pub(crate) fn upload_gallery_piece(
    parent: &mut Gd<Node3D>,
    piece: &PreparedGalleryPiece,
    catalog: &Catalog,
    attach_tunnel_lantern: bool,
) -> bool {
    let Some(prop) = catalog.prop(piece.prop_id) else {
        return false;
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
    node.set_scale(Vector3::new(1.0, piece.scale_y, piece.scale_z));
    ignore_occlusion(&mut node);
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
    true
}

/// Hidden omni so the renderer sees a tunnel lantern before galleries stream in.
pub(crate) fn attach_tunnel_lantern_warmup(parent: &mut Gd<Node3D>) {
    if parent.has_node("TunnelLanternWarmup") {
        return;
    }
    let mut light = OmniLight3D::new_alloc();
    light.set_name("TunnelLanternWarmup");
    light.set_position(Vector3::new(0.0, 4.1, 0.0));
    light.set_color(Color::from_rgb(1.0, 0.78, 0.42));
    light.set_param(LightParam::ENERGY, 2.8);
    light.set_param(LightParam::RANGE, 16.5);
    light.set_param(LightParam::ATTENUATION, 1.4);
    light.set_shadow(false);
    light.set_visible(false);
    parent.add_child(&light);
}

#[must_use]
pub(crate) fn upload_bridge(
    parent: &mut Gd<Node3D>,
    bridge: &PreparedBridge,
    catalog: &Catalog,
) -> bool {
    let Some(prop) = catalog.prop(bridge.prop_id) else {
        return false;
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
    true
}

pub(crate) fn upload_mount_penguin(
    parent: &mut Gd<Node3D>,
    mount: &PreparedMountPenguin,
    catalog: &Catalog,
) {
    if !mount.hero_id.is_empty()
        && let Some(prop) = catalog.prop(&mount.hero_id)
    {
        let mut node = MeshInstance3D::new_alloc();
        node.set_name("HorizonHero");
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
    group.set_name("HorizonMassifs");
    for (index, massif) in massifs.iter().enumerate() {
        let Some(prop) = catalog.prop(&massif.prop_id) else {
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

#[must_use]
pub(crate) fn upload_hut(parent: &mut Gd<Node3D>, hut: &PreparedHut, catalog: &Catalog) -> bool {
    let Some(prop) = catalog.prop("pp_hut") else {
        return false;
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
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    true
}

fn resolve_start_arch_id<'a>(catalog: &Catalog, theme: &'a Theme) -> &'a str {
    let id = theme.start_arch_id();
    if id != pp_theme::DEFAULT_START_ARCH_ID && catalog.has_models("", &[id.to_owned()]) {
        id
    } else {
        pp_theme::DEFAULT_START_ARCH_ID
    }
}

#[must_use]
pub(crate) fn upload_start_arch(
    parent: &mut Gd<Node3D>,
    arch: &super::bake::PreparedArch,
    theme: &Theme,
    catalog: &Catalog,
) -> bool {
    let arch_id = theme.start_arch_id();
    let prop = catalog.prop(arch_id).or_else(|| {
        (arch_id != pp_theme::DEFAULT_START_ARCH_ID)
            .then(|| catalog.prop(pp_theme::DEFAULT_START_ARCH_ID))
            .flatten()
    });
    let Some(prop) = prop else {
        return false;
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("StartArch");
    node.set_mesh(&prop.mesh);
    let origin = Vector3::new(arch.origin[0], arch.origin[1] + prop.lift, arch.origin[2]);
    let aim = Vector3::new(arch.aim[0], arch.aim[1] + prop.lift, arch.aim[2]);
    node.look_at_from_position(origin, aim);
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    true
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

/// Extra path distance beyond the chunk keep window for road scenery and landmarks.
pub(crate) const CLOSED_SCENERY_PAD_M: f64 = 192.0;

#[derive(Clone, Debug, Default)]
pub(crate) struct ClosedSceneryMeta {
    pub roads: Vec<(f64, f64)>,
    pub bridges: Vec<(f64, f64)>,
    pub galleries: Vec<f64>,
    pub posts: Vec<f64>,
    pub furniture: Vec<f64>,
    pub hut: Option<f64>,
    pub guard_rails: Option<(f64, f64)>,
    pub rivers: Vec<(f64, f64)>,
    pub arch_m: f64,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct ClosedSceneryLoaded {
    pub roads: HashSet<usize>,
    pub bridges: HashSet<usize>,
    pub galleries: HashSet<usize>,
    pub posts: HashSet<usize>,
    pub furniture: HashSet<usize>,
    pub rivers: HashSet<usize>,
    pub hut: bool,
    pub guard_rails: bool,
    pub arch_crowds: bool,
}

#[derive(Clone, Debug)]
pub(crate) enum ClosedSceneryTask {
    Road(usize),
    River(usize),
    Bridge(usize),
    Gallery(usize),
    Hut,
    GuardRails,
    ArchCrowds,
    Post(usize),
    Furniture(usize),
}

/// Scene parents and bake state for one closed-scenery upload or stream step.
pub(crate) struct ClosedSceneryUpload<'a> {
    pub scenery_parent: &'a mut Gd<Node3D>,
    pub terrain_group: &'a mut Gd<Node3D>,
    pub prepared: &'a PreparedClosedWorld,
    pub loaded: &'a mut ClosedSceneryLoaded,
    pub theme: &'a Theme,
    pub catalog: &'a Catalog,
}

impl ClosedSceneryUpload<'_> {
    /// Upload one scenery task. Returns whether spawned nodes were added (mesh props ready).
    pub(crate) fn run_task(&mut self, task: &ClosedSceneryTask) -> bool {
        match task {
            ClosedSceneryTask::Road(index) => {
                if let Some(run) = self.prepared.road_runs.get(*index) {
                    upload_road_run(
                        self.scenery_parent,
                        run,
                        self.catalog,
                        self.theme,
                        self.prepared.trail,
                    );
                    self.loaded.roads.insert(*index);
                    return true;
                }
                false
            }
            ClosedSceneryTask::River(index) => {
                if let Some(river) = self.prepared.rivers.get(*index) {
                    super::water::upload_water_surface(self.terrain_group, river, self.theme);
                    self.loaded.rivers.insert(*index);
                    return true;
                }
                false
            }
            ClosedSceneryTask::Bridge(index) => {
                let Some(bridge) = self.prepared.bridges.get(*index) else {
                    return false;
                };
                let mut slot = Node3D::new_alloc();
                slot.set_name(&format!("BridgeSlot{index}"));
                if !upload_bridge(&mut slot, bridge, self.catalog) {
                    slot.queue_free();
                    return false;
                }
                self.scenery_parent.add_child(&slot);
                self.loaded.bridges.insert(*index);
                true
            }
            ClosedSceneryTask::Gallery(index) => {
                let Some(piece) = self.prepared.galleries.get(*index) else {
                    return false;
                };
                ensure_galleries_group(self.scenery_parent);
                let mut slot = Node3D::new_alloc();
                slot.set_name(&format!("GallerySlot{index}"));
                let attach_tunnel_lantern =
                    piece.prop_id == "pp_rock_tunnel_bay" && index.is_multiple_of(2);
                if !upload_gallery_piece(&mut slot, piece, self.catalog, attach_tunnel_lantern) {
                    slot.queue_free();
                    return false;
                }
                let Some(mut group) = self.scenery_parent.try_get_node_as::<Node3D>("Galleries")
                else {
                    slot.queue_free();
                    return false;
                };
                group.add_child(&slot);
                self.loaded.galleries.insert(*index);
                true
            }
            ClosedSceneryTask::Hut => {
                let Some(ref hut) = self.prepared.hut else {
                    return false;
                };
                if !upload_hut(self.scenery_parent, hut, self.catalog) {
                    return false;
                }
                self.loaded.hut = true;
                true
            }
            ClosedSceneryTask::GuardRails => {
                if let Some(ref rails) = self.prepared.guard_rails {
                    upload_guard_rails(self.scenery_parent, rails);
                    self.loaded.guard_rails = true;
                    return true;
                }
                false
            }
            ClosedSceneryTask::ArchCrowds => {
                if let Some(ref arch) = self.prepared.arch
                    && !upload_start_arch(self.scenery_parent, arch, self.theme, self.catalog)
                {
                    return false;
                }
                super::crowds::spawn_course_crowds(
                    self.scenery_parent,
                    &self.prepared.course,
                    &self.prepared.field,
                    &self.prepared.ground_plan,
                    self.theme,
                    self.catalog,
                );
                self.loaded.arch_crowds = true;
                true
            }
            ClosedSceneryTask::Post(index) => {
                let Some(post) = self.prepared.posts.get(*index) else {
                    return false;
                };
                if !upload_one_post(self.scenery_parent, post, self.catalog, *index) {
                    return false;
                }
                self.loaded.posts.insert(*index);
                true
            }
            ClosedSceneryTask::Furniture(index) => {
                let Some(piece) = self.prepared.furniture.get(*index) else {
                    return false;
                };
                if !upload_one_furniture(self.scenery_parent, piece, self.catalog, *index) {
                    return false;
                }
                self.loaded.furniture.insert(*index);
                true
            }
        }
    }
}

pub(crate) struct ClosedStreamInstall {
    pub closed_world: super::stream::ClosedWorld,
    pub report: ScatterReport,
    pub stats: TerrainUploadStats,
}

#[must_use]
pub(crate) fn closed_path_keep_window(rider_m: f64, cfg: &PlannerConfig) -> (f64, f64) {
    let pad = CLOSED_SCENERY_PAD_M;
    (
        rider_m - cfg.lookbehind_m - cfg.unload_margin_m - pad,
        rider_m + cfg.lookahead_m + cfg.unload_margin_m + pad,
    )
}

#[must_use]
pub(crate) fn build_closed_scenery_meta(prepared: &PreparedClosedWorld) -> ClosedSceneryMeta {
    let samples = prepared.samples.as_slice();
    ClosedSceneryMeta {
        roads: prepared
            .road_runs
            .iter()
            .map(|run| mesh_path_span(samples, &run.mesh))
            .collect(),
        bridges: prepared
            .bridges
            .iter()
            .map(|bridge| (bridge.travel_start_m, bridge.travel_end_m))
            .collect(),
        galleries: prepared
            .galleries
            .iter()
            .map(|piece| piece.distance_m)
            .collect(),
        posts: prepared
            .posts
            .iter()
            .map(|post| {
                nearest_center_distance(
                    samples,
                    post.position[0],
                    post.position[1],
                    post.position[2],
                )
            })
            .collect(),
        furniture: prepared
            .furniture
            .iter()
            .map(|piece| {
                nearest_center_distance(
                    samples,
                    piece.position[0],
                    piece.position[1],
                    piece.position[2],
                )
            })
            .collect(),
        hut: prepared.hut.as_ref().map(|hut| {
            nearest_center_distance(samples, hut.position[0], hut.position[1], hut.position[2])
        }),
        guard_rails: prepared
            .guard_rails
            .as_ref()
            .map(|mesh| mesh_path_span(samples, mesh)),
        rivers: prepared
            .rivers
            .iter()
            .map(|river| river_path_span(samples, prepared.course.length_m(), river))
            .collect(),
        arch_m: 0.0,
    }
}

#[must_use]
pub(crate) fn closed_scenery_tasks_for_window(
    prepared: &PreparedClosedWorld,
    meta: &ClosedSceneryMeta,
    rider_m: f64,
    cfg: &PlannerConfig,
) -> Vec<ClosedSceneryTask> {
    let mut tasks = Vec::new();
    for (index, span) in meta.roads.iter().enumerate() {
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            tasks.push(ClosedSceneryTask::Road(index));
        }
    }
    for (index, span) in meta.bridges.iter().enumerate() {
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            tasks.push(ClosedSceneryTask::Bridge(index));
        }
    }
    for (index, &dist) in meta.galleries.iter().enumerate() {
        if closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg) {
            tasks.push(ClosedSceneryTask::Gallery(index));
        }
    }
    if let Some(dist) = meta.hut
        && closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg)
    {
        tasks.push(ClosedSceneryTask::Hut);
    }
    if let Some((lo, hi)) = meta.guard_rails
        && closed_span_in_keep_window(&prepared.course, rider_m, lo, hi, cfg)
    {
        tasks.push(ClosedSceneryTask::GuardRails);
    }
    for (index, span) in meta.rivers.iter().enumerate() {
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            tasks.push(ClosedSceneryTask::River(index));
        }
    }
    if closed_point_in_keep_window(&prepared.course, rider_m, meta.arch_m, cfg) {
        tasks.push(ClosedSceneryTask::ArchCrowds);
    }
    for (index, &dist) in meta.posts.iter().enumerate() {
        if closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg) {
            tasks.push(ClosedSceneryTask::Post(index));
        }
    }
    for (index, &dist) in meta.furniture.iter().enumerate() {
        if closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg) {
            tasks.push(ClosedSceneryTask::Furniture(index));
        }
    }
    if prepared.trail {
        return tasks
            .into_iter()
            .filter(|task| {
                !matches!(
                    task,
                    ClosedSceneryTask::Hut
                        | ClosedSceneryTask::GuardRails
                        | ClosedSceneryTask::ArchCrowds
                        | ClosedSceneryTask::Post(_)
                        | ClosedSceneryTask::Furniture(_)
                )
            })
            .collect();
    }
    tasks
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn sync_closed_scenery_window(
    scenery_parent: &mut Gd<Node3D>,
    terrain_group: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    meta: &ClosedSceneryMeta,
    loaded: &mut ClosedSceneryLoaded,
    rider_m: f64,
    theme: &Theme,
    catalog: &Catalog,
    load_budget: usize,
    unload_budget: usize,
    cfg: &PlannerConfig,
) {
    let mut upload = ClosedSceneryUpload {
        scenery_parent,
        terrain_group,
        prepared,
        loaded,
        theme,
        catalog,
    };
    let mut loads = 0usize;
    for (index, span) in meta.roads.iter().enumerate() {
        let want = closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg);
        if want && !upload.loaded.roads.contains(&index) && loads < load_budget {
            upload.run_task(&ClosedSceneryTask::Road(index));
            loads += 1;
        }
    }
    for (index, span) in meta.bridges.iter().enumerate() {
        let want = closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg);
        if want && !upload.loaded.bridges.contains(&index) && loads < load_budget {
            let task = ClosedSceneryTask::Bridge(index);
            if closed_scenery_task_ready(catalog, prepared, theme, &task) {
                if upload.run_task(&task) {
                    loads += 1;
                }
            } else {
                touch_closed_scenery_task(catalog, prepared, theme, &task);
            }
        }
    }
    for (index, &dist) in meta.galleries.iter().enumerate() {
        let want = closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg);
        if want && !upload.loaded.galleries.contains(&index) && loads < load_budget {
            let task = ClosedSceneryTask::Gallery(index);
            if closed_scenery_task_ready(catalog, prepared, theme, &task) {
                if upload.run_task(&task) {
                    loads += 1;
                }
            } else {
                touch_closed_scenery_task(catalog, prepared, theme, &task);
            }
        }
    }
    if let Some(dist) = meta.hut {
        let want = closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg);
        if want && !upload.loaded.hut && loads < load_budget {
            let task = ClosedSceneryTask::Hut;
            if closed_scenery_task_ready(catalog, prepared, theme, &task) {
                if upload.run_task(&task) {
                    loads += 1;
                }
            } else {
                touch_closed_scenery_task(catalog, prepared, theme, &task);
            }
        }
    }
    if let Some((lo, hi)) = meta.guard_rails {
        let want = closed_span_in_keep_window(&prepared.course, rider_m, lo, hi, cfg);
        if want && !upload.loaded.guard_rails && loads < load_budget {
            upload.run_task(&ClosedSceneryTask::GuardRails);
            loads += 1;
        }
    }
    for (index, span) in meta.rivers.iter().enumerate() {
        let want = closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg);
        if want && !upload.loaded.rivers.contains(&index) && loads < load_budget {
            upload.run_task(&ClosedSceneryTask::River(index));
            loads += 1;
        }
    }
    if closed_point_in_keep_window(&prepared.course, rider_m, meta.arch_m, cfg)
        && !upload.loaded.arch_crowds
        && loads < load_budget
    {
        let task = ClosedSceneryTask::ArchCrowds;
        if closed_scenery_task_ready(catalog, prepared, theme, &task) {
            if upload.run_task(&task) {
                loads += 1;
            }
        } else {
            touch_closed_scenery_task(catalog, prepared, theme, &task);
        }
    }
    for (index, &dist) in meta.posts.iter().enumerate() {
        let want = closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg);
        if want && !upload.loaded.posts.contains(&index) && loads < load_budget {
            let task = ClosedSceneryTask::Post(index);
            if closed_scenery_task_ready(catalog, prepared, theme, &task) {
                if upload.run_task(&task) {
                    loads += 1;
                }
            } else {
                touch_closed_scenery_task(catalog, prepared, theme, &task);
            }
        }
    }
    for (index, &dist) in meta.furniture.iter().enumerate() {
        let want = closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg);
        if want && !upload.loaded.furniture.contains(&index) && loads < load_budget {
            let task = ClosedSceneryTask::Furniture(index);
            if closed_scenery_task_ready(catalog, prepared, theme, &task) {
                if upload.run_task(&task) {
                    loads += 1;
                }
            } else {
                touch_closed_scenery_task(catalog, prepared, theme, &task);
            }
        }
    }
    if unload_budget == 0 {
        return;
    }
    let mut unloads = 0usize;
    let road_indices: Vec<_> = upload.loaded.roads.iter().copied().collect();
    for index in road_indices {
        let Some(span) = meta.roads.get(index) else {
            continue;
        };
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            continue;
        }
        free_named_road(upload.scenery_parent, &prepared.road_runs[index]);
        upload.loaded.roads.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    for index in upload.loaded.bridges.iter().copied().collect::<Vec<_>>() {
        let span = meta.bridges[index];
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            continue;
        }
        free_child(upload.scenery_parent, &format!("BridgeSlot{index}"));
        upload.loaded.bridges.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    for index in upload.loaded.galleries.iter().copied().collect::<Vec<_>>() {
        if closed_point_in_keep_window(&prepared.course, rider_m, meta.galleries[index], cfg) {
            continue;
        }
        if let Some(mut galleries) = upload.scenery_parent.try_get_node_as::<Node3D>("Galleries") {
            free_child(&mut galleries, &format!("GallerySlot{index}"));
        }
        upload.loaded.galleries.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    if upload.loaded.hut
        && let Some(dist) = meta.hut
        && !closed_point_in_keep_window(&prepared.course, rider_m, dist, cfg)
    {
        free_child(upload.scenery_parent, "Hut");
        upload.loaded.hut = false;
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    if upload.loaded.guard_rails
        && let Some((lo, hi)) = meta.guard_rails
        && !closed_span_in_keep_window(&prepared.course, rider_m, lo, hi, cfg)
    {
        free_child(upload.scenery_parent, "GuardRails");
        upload.loaded.guard_rails = false;
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    for index in upload.loaded.rivers.iter().copied().collect::<Vec<_>>() {
        let span = meta.rivers[index];
        if closed_span_in_keep_window(&prepared.course, rider_m, span.0, span.1, cfg) {
            continue;
        }
        if let Some(river) = prepared.rivers.get(index)
            && let Some(mut rivers) = upload.terrain_group.try_get_node_as::<Node3D>("Rivers")
        {
            free_child(&mut rivers, &format!("River_{}", river.id));
        }
        upload.loaded.rivers.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    if upload.loaded.arch_crowds
        && !closed_point_in_keep_window(&prepared.course, rider_m, meta.arch_m, cfg)
    {
        free_child(upload.scenery_parent, "StartArch");
        free_child(upload.scenery_parent, "Crowds");
        upload.loaded.arch_crowds = false;
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    for index in upload.loaded.posts.iter().copied().collect::<Vec<_>>() {
        if closed_point_in_keep_window(&prepared.course, rider_m, meta.posts[index], cfg) {
            continue;
        }
        free_child(upload.scenery_parent, &format!("Post{index}"));
        upload.loaded.posts.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
    for index in upload.loaded.furniture.iter().copied().collect::<Vec<_>>() {
        if closed_point_in_keep_window(&prepared.course, rider_m, meta.furniture[index], cfg) {
            continue;
        }
        free_child(upload.scenery_parent, &format!("Furniture{index}"));
        upload.loaded.furniture.remove(&index);
        unloads += 1;
        if unloads >= unload_budget {
            return;
        }
    }
}

fn free_named_road(parent: &mut Gd<Node3D>, run: &PreparedRoadRun) {
    let name = road_run_node_name(run.kind, run.index);
    free_child(parent, &name);
}

fn free_child(parent: &mut Gd<Node3D>, name: &str) {
    if let Some(mut node) = parent.get_node_or_null(&NodePath::from(name)) {
        node.queue_free();
    }
}

fn ensure_galleries_group(scenery_parent: &mut Gd<Node3D>) {
    if scenery_parent
        .get_node_or_null(&NodePath::from("Galleries"))
        .is_none()
    {
        let mut group = Node3D::new_alloc();
        group.set_name("Galleries");
        scenery_parent.add_child(&group);
    }
}

#[must_use]
fn upload_one_post(
    parent: &mut Gd<Node3D>,
    post: &PreparedPost,
    catalog: &Catalog,
    index: usize,
) -> bool {
    let prop_id = if post.kind == "marker" {
        "pp_milestone"
    } else {
        "pp_delineator"
    };
    let Some(prop) = catalog.prop(prop_id) else {
        return false;
    };
    let y_off = if post.kind == "marker" { 0.83 } else { 0.43 };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Post{index}"));
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        post.position[0],
        post.position[1] - y_off,
        post.position[2],
    ));
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    true
}

#[must_use]
fn upload_one_furniture(
    parent: &mut Gd<Node3D>,
    piece: &PreparedFurniture,
    catalog: &Catalog,
    index: usize,
) -> bool {
    let seed = variant_seed_xz(piece.position[0], piece.position[2]);
    let Some((prop, flip_180)) = catalog.prop_variant(piece.prop_id, seed) else {
        return false;
    };
    let yaw = if flip_180 {
        piece.yaw + std::f32::consts::PI
    } else {
        piece.yaw
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Furniture{index}"));
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        piece.position[0],
        piece.position[1] + prop.lift * piece.scale,
        piece.position[2],
    ));
    node.set_rotation(Vector3::new(0.0, yaw, 0.0));
    node.set_scale(Vector3::new(piece.scale, piece.scale, piece.scale));
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    true
}

fn bridge_assets_ready(catalog: &Catalog, bridge: &PreparedBridge) -> bool {
    if catalog.mesh_pending(bridge.prop_id) {
        return false;
    }
    bridge
        .water
        .iter()
        .all(|piece| !catalog.mesh_pending(piece.prop_id))
}

fn touch_bridge_assets(catalog: &Catalog, bridge: &PreparedBridge) {
    let _ = catalog.prop(bridge.prop_id);
    for piece in &bridge.water {
        let _ = catalog.prop(piece.prop_id);
    }
}

fn course_fan_meshes_ready(catalog: &Catalog) -> bool {
    FanVariant::ALL
        .iter()
        .all(|variant| !catalog.part_mesh_pending(variant.manifest_id()))
}

fn try_load_one_course_fan(catalog: &Catalog) {
    for variant in FanVariant::ALL {
        let id = variant.manifest_id();
        if catalog.part_mesh_pending(id) {
            let _ = catalog.part_prop(id);
            return;
        }
    }
}

#[must_use]
pub(crate) fn closed_scenery_task_ready(
    catalog: &Catalog,
    prepared: &PreparedClosedWorld,
    theme: &Theme,
    task: &ClosedSceneryTask,
) -> bool {
    match task {
        ClosedSceneryTask::Bridge(index) => prepared
            .bridges
            .get(*index)
            .is_some_and(|bridge| bridge_assets_ready(catalog, bridge)),
        ClosedSceneryTask::Gallery(index) => prepared
            .galleries
            .get(*index)
            .is_none_or(|piece| !catalog.mesh_pending(piece.prop_id)),
        ClosedSceneryTask::Hut => prepared.hut.is_none() || !catalog.mesh_pending("pp_hut"),
        ClosedSceneryTask::Post(index) => prepared.posts.get(*index).is_some_and(|post| {
            let id = if post.kind == "marker" {
                "pp_milestone"
            } else {
                "pp_delineator"
            };
            !catalog.mesh_pending(id)
        }),
        ClosedSceneryTask::Furniture(index) => prepared
            .furniture
            .get(*index)
            .is_none_or(|piece| !catalog.mesh_pool_pending(piece.prop_id)),
        ClosedSceneryTask::ArchCrowds => {
            let arch_id = resolve_start_arch_id(catalog, theme);
            let arch_ready = prepared
                .arch
                .as_ref()
                .is_none_or(|_| !catalog.mesh_pending(arch_id));
            arch_ready && course_fan_meshes_ready(catalog)
        }
        ClosedSceneryTask::Road(_)
        | ClosedSceneryTask::River(_)
        | ClosedSceneryTask::GuardRails => true,
    }
}

pub(crate) fn touch_closed_scenery_task(
    catalog: &Catalog,
    prepared: &PreparedClosedWorld,
    theme: &Theme,
    task: &ClosedSceneryTask,
) {
    match task {
        ClosedSceneryTask::Bridge(index) => {
            if let Some(bridge) = prepared.bridges.get(*index) {
                touch_bridge_assets(catalog, bridge);
            }
        }
        ClosedSceneryTask::Gallery(index) => {
            if let Some(piece) = prepared.galleries.get(*index) {
                let _ = catalog.prop(piece.prop_id);
            }
        }
        ClosedSceneryTask::Hut => {
            let _ = catalog.prop("pp_hut");
        }
        ClosedSceneryTask::Post(index) => {
            if let Some(post) = prepared.posts.get(*index) {
                let id = if post.kind == "marker" {
                    "pp_milestone"
                } else {
                    "pp_delineator"
                };
                let _ = catalog.prop(id);
            }
        }
        ClosedSceneryTask::Furniture(index) => {
            if let Some(piece) = prepared.furniture.get(*index) {
                catalog.touch_prop_pool(piece.prop_id);
            }
        }
        ClosedSceneryTask::ArchCrowds => {
            if prepared.arch.is_some() {
                let _ = catalog.prop(resolve_start_arch_id(catalog, theme));
            }
            try_load_one_course_fan(catalog);
        }
        ClosedSceneryTask::Road(_)
        | ClosedSceneryTask::River(_)
        | ClosedSceneryTask::GuardRails => {}
    }
}

#[must_use]
fn nearest_center_distance(samples: &[CenterPoint], x: f32, y: f32, z: f32) -> f64 {
    let mut best_d2 = f32::MAX;
    let mut best_m = 0.0_f64;
    for sample in samples {
        let dx = sample.position[0] - x;
        let dy = sample.position[1] - y;
        let dz = sample.position[2] - z;
        let d2 = dx * dx + dy * dy + dz * dz;
        if d2 < best_d2 {
            best_d2 = d2;
            best_m = sample.distance_m;
        }
    }
    best_m
}

#[must_use]
fn river_path_span(
    samples: &[CenterPoint],
    course_length_m: f64,
    river: &PreparedRiver,
) -> (f64, f64) {
    match &river.kind {
        PreparedWaterKind::WaterTable { .. } => (0.0, course_length_m),
        PreparedWaterKind::Ribbon { centerline, .. } => {
            if centerline.is_empty() {
                return (0.0, 0.0);
            }
            let mut lo = f64::MAX;
            let mut hi = f64::MIN;
            for pos in centerline {
                let d = nearest_center_distance(samples, pos[0], pos[1], pos[2]);
                lo = lo.min(d);
                hi = hi.max(d);
            }
            if lo > hi { (0.0, 0.0) } else { (lo, hi) }
        }
    }
}

#[must_use]
fn mesh_path_span(samples: &[CenterPoint], mesh: &super::bake::MeshData) -> (f64, f64) {
    points_path_span(samples, &mesh.positions)
}

fn points_path_span(samples: &[CenterPoint], points: &[[f32; 3]]) -> (f64, f64) {
    if points.is_empty() {
        return (0.0, 0.0);
    }
    let mut lo = f64::MAX;
    let mut hi = f64::MIN;
    for (index, pos) in points.iter().enumerate() {
        if index.is_multiple_of(4) || index + 1 == points.len() {
            let d = nearest_center_distance(samples, pos[0], pos[1], pos[2]);
            lo = lo.min(d);
            hi = hi.max(d);
        }
    }
    if lo > hi { (0.0, 0.0) } else { (lo, hi) }
}

#[must_use]
pub(crate) fn closed_point_in_keep_window(
    course: &Course,
    rider_m: f64,
    point_m: f64,
    cfg: &PlannerConfig,
) -> bool {
    closed_span_in_keep_window(course, rider_m, point_m, point_m, cfg)
}

#[must_use]
fn closed_span_in_keep_window(
    course: &Course,
    rider_m: f64,
    span_lo: f64,
    span_hi: f64,
    cfg: &PlannerConfig,
) -> bool {
    let (win_lo, win_hi) = closed_path_keep_window(rider_m, cfg);
    pp_world::span_overlaps_path_keep_window(
        span_lo,
        span_hi,
        win_lo,
        win_hi,
        course.length_m(),
        course.is_closed(),
    )
}

pub(crate) fn upload_closed_backdrop(
    terrain_group: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    theme: &Theme,
    terrain_material: &Gd<ShaderMaterial>,
    stats: &mut TerrainUploadStats,
) {
    let horizon_mat = horizon_peak_material(terrain_material);
    if let Some((ref far_mesh, tris)) = prepared.far {
        stats.backdrop_tris = upload_far_mesh(terrain_group, far_mesh, tris, terrain_material);
    }
    if theme.ground_style != "farmland_crops" {
        if let Some(ref horizon) = prepared.horizon {
            upload_horizon_peak(terrain_group, horizon, &horizon_mat);
        }
        if let Some(ref volcano) = prepared.volcano_mesh {
            upload_volcano(terrain_group, volcano, &horizon_mat);
        }
        if let Some((ref plume, origin)) = prepared.volcano_plume {
            upload_volcano_plume(terrain_group, plume, origin);
        }
        if let Some(ref mount) = prepared.mount_penguin {
            if !mount.hero_id.is_empty() {
                let _ = catalog.prop(&mount.hero_id);
            }
            for massif in &mount.massifs {
                let _ = catalog.prop(&massif.prop_id);
            }
            upload_mount_penguin(terrain_group, mount, catalog);
        }
    }
}

/// Start-window terrain/scatter, backdrop, and nearby road/landmarks; keeps a ride streamer.
pub(crate) fn install_closed_streaming(
    parent: &mut Gd<Node3D>,
    prepared: PreparedClosedWorld,
    catalog: &Catalog,
    theme: &Theme,
    rider_distance_m: f64,
    view_distance_m: u16,
    title_ready: bool,
) -> ClosedStreamInstall {
    use super::scenery::ScatterMeshCache;

    let course = prepared.course.clone();
    let (mut terrain_material, _) = terrain_shader_material(catalog, theme, &prepared.field);
    terrain_material.set_shader_parameter(
        "textured",
        &(if prepared.textured { 1.0_f32 } else { 0.0_f32 }).to_variant(),
    );

    let mut terrain_group = Node3D::new_alloc();
    terrain_group.set_name("Terrain");
    parent.add_child(&terrain_group);

    let prime_at = rider_distance_m.max(0.0);
    let ride_cfg = PlannerConfig::from_view_distance_m(view_distance_m);
    let title_cfg = super::bake::sync_ready_planner_config(ride_cfg);
    let primed_coords = closed_course_sync_ready_coords(course.as_ref(), prime_at);
    let mut planner = ChunkPlanner::try_new(pp_world::ChunkGrid::default(), ride_cfg)
        .expect("ride planner config");
    planner.seed_loaded_subset(&primed_coords);

    let mut stats = TerrainUploadStats {
        sample_count: prepared.samples.len(),
        ..TerrainUploadStats::default()
    };
    let mut scatter_cache = ScatterMeshCache::new();
    let mut chunks = HashMap::new();
    if !title_ready {
        for layer in &prepared.scatter_layers {
            let _ = catalog.props_for(layer);
        }
    }
    for coord in &primed_coords {
        let (group, tris) = upload_closed_coord(
            &mut terrain_group,
            &prepared,
            *coord,
            &terrain_material,
            theme,
            catalog,
            &mut scatter_cache,
        );
        stats.terrain_tris += tris;
        stats.chunks += 1;
        chunks.insert((coord.x, coord.z), group);
    }

    let backdrop_pending = if title_ready {
        true
    } else {
        upload_closed_backdrop(
            &mut terrain_group,
            &prepared,
            catalog,
            theme,
            &terrain_material,
            &mut stats,
        );
        false
    };

    let mut landmark_stream = LandmarkStream::new(parent);
    let landmark_meta = LandmarkStream::build_meta(&prepared);
    let scenery_meta = build_closed_scenery_meta(&prepared);
    let mut scenery_loaded = ClosedSceneryLoaded::default();
    let scenery_cfg = if title_ready { title_cfg } else { ride_cfg };
    let window_tasks =
        closed_scenery_tasks_for_window(&prepared, &scenery_meta, prime_at, &scenery_cfg);
    let mut scenery_upload = ClosedSceneryUpload {
        scenery_parent: parent,
        terrain_group: &mut terrain_group,
        prepared: &prepared,
        loaded: &mut scenery_loaded,
        theme,
        catalog,
    };
    if title_ready {
        for task in window_tasks {
            if matches!(task, ClosedSceneryTask::Road(_)) {
                scenery_upload.run_task(&task);
            }
        }
    } else {
        for task in window_tasks {
            scenery_upload.run_task(&task);
        }
        landmark_stream.prime_window(
            &prepared,
            &landmark_meta,
            prime_at,
            &ride_cfg,
            theme,
            catalog,
        );
    }

    godot_print!(
        "PENGUIN_PASS_SCATTER count={} trees={}",
        prepared.scatter_report.count,
        count_trees(&prepared.scatter_layers, &prepared.scatter_chunks)
    );

    stats.road_tris = prepared.samples.len().saturating_sub(1) as i32 * 2;
    let report = prepared.scatter_report.clone();
    let closed_world = super::stream::ClosedWorld::from_staged(
        parent.clone(),
        landmark_stream,
        landmark_meta,
        course,
        prepared,
        terrain_group,
        chunks,
        planner,
        terrain_material,
        scatter_cache,
        scenery_meta,
        scenery_loaded,
        backdrop_pending,
    );
    ClosedStreamInstall {
        closed_world,
        report,
        stats,
    }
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

/// One closed-course chunk cell: corridor or fill terrain plus scatter layers.
pub(crate) fn upload_closed_coord(
    chunk_root: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    coord: ChunkCoord,
    terrain_material: &Gd<godot::classes::ShaderMaterial>,
    theme: &Theme,
    catalog: &Catalog,
    scatter_cache: &mut ScatterMeshCache,
) -> (Gd<Node3D>, i32) {
    let mut group = Node3D::new_alloc();
    group.set_name(&format!("Chunk{}_{}", coord.x, coord.z));
    chunk_root.add_child(&group);
    let chunk_mesh = prepared
        .chunks
        .iter()
        .find(|c| c.cx == coord.x && c.cz == coord.z)
        .cloned()
        .unwrap_or_else(|| prepared.terrain_chunk_at(theme, coord));
    let tris = upload_terrain_chunk(&mut group, &chunk_mesh, terrain_material);
    let baked: Vec<_> = prepared
        .scatter_chunks
        .iter()
        .filter(|c| c.cx == coord.x && c.cz == coord.z)
        .collect();
    if baked.is_empty() {
        for sc in prepared.scatter_chunks_at(theme, coord) {
            let Some(layer) = prepared.scatter_layers.get(sc.layer_index) else {
                continue;
            };
            upload_scatter_chunk(
                &mut group,
                &prepared.field,
                theme,
                catalog,
                layer,
                &sc,
                scatter_cache,
            );
        }
    } else {
        for sc in baked {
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
                scatter_cache,
            );
        }
    }
    (group, tris)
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
        upload_road_run(parent, run, catalog, theme, false);
    }

    chunks
}
