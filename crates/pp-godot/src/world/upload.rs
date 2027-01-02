//! Main-thread upload of [`super::bake`] buffers into the scene tree.

use std::collections::{HashMap, HashSet};

use godot::classes::base_material_3d::{Flags, SpecularMode};
use godot::classes::light_3d::Param as LightParam;
use godot::classes::{
    ArrayOccluder3D, Mesh, MeshInstance3D, MultiMeshInstance3D, Node3D, OccluderInstance3D,
    OmniLight3D, ProjectSettings, Shader, ShaderMaterial, StandardMaterial3D,
};
use godot::obj::{Gd, InstanceId};
use godot::prelude::*;

use pp_world::{ChunkCoord, ChunkPlanner, FanVariant, PlannerConfig, StreamSelector};

use crate::assets::{Catalog, variant_seed_xz};
use crate::mesh_util;
use crate::road;
use crate::theme::Theme;

use super::atmosphere::{register_road_haze_material, register_weather_material};
use super::bake::{
    BakedChunk, PreparedBridge, PreparedChunkMesh, PreparedClosedWorld, PreparedEndlessWorld,
    PreparedFurniture, PreparedGalleryPiece, PreparedMassif, PreparedMountPenguin, PreparedPost,
    PreparedRoadRun, PreparedScatterChunk, RoadRunKind, ScatterInstance,
    closed_course_sync_ready_coords,
};
use super::far_road::{hide_far_slice, show_far_slice};
use super::landmarks::stream::LandmarkStream;
use super::scenery::{self, ScatterMeshCache, ScatterReport};
use super::terrain::{self, copy_haze, load_world_shader};
use pp_world::{endless_haze, world_haze};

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
    if field.trough().is_some() {
        return super::trough::terrain_material(catalog, theme);
    }
    let (mut material, textured) = terrain::terrain_material_for(catalog, theme);
    let (haze_start, haze_end) = world_haze(field.haze_radius());
    set_shader_haze(&mut material, haze_start, haze_end);
    (material, textured)
}

pub(crate) fn set_shader_haze(material: &mut Gd<ShaderMaterial>, haze_start: f32, haze_end: f32) {
    material.set_shader_parameter("haze_start", &haze_start.to_variant());
    material.set_shader_parameter("haze_end", &haze_end.to_variant());
}

pub(crate) fn apply_endless_haze(material: &mut Gd<ShaderMaterial>, view_distance_m: u16) {
    let (haze_start, haze_end) = endless_haze(view_distance_m);
    set_shader_haze(material, haze_start, haze_end);
}

pub(crate) fn horizon_peak_material(
    haze_radius_m: f32,
    shared: &Gd<ShaderMaterial>,
) -> Gd<ShaderMaterial> {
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
    let (haze_start, haze_end) = world_haze(haze_radius_m);
    set_shader_haze(&mut material, haze_start, haze_end);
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Terrain);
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

fn ignore_occlusion_batch(node: &mut Gd<MultiMeshInstance3D>) {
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Terrain);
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
    parent.add_child(&node);
    super::shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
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
    let smoke_shader = load_world_shader("volcano_plume.gdshader");
    smoke.set_shader(&smoke_shader);
    plume.set_surface_override_material(0, &smoke);
    parent.add_child(&plume);
    super::shadows::apply(&mut plume, pp_world::ShadowKind::Atmosphere);
}

#[derive(Clone, Debug, Default)]
pub(crate) struct RoadMaterials {
    entries: Vec<(RoadRunKind, bool, Gd<ShaderMaterial>)>,
    haze_start: Option<f32>,
    haze_end: Option<f32>,
}

impl RoadMaterials {
    pub(crate) fn material(
        &mut self,
        kind: RoadRunKind,
        is_branch: bool,
        catalog: &Catalog,
        theme: &Theme,
    ) -> Gd<ShaderMaterial> {
        if let Some((_, _, material)) = self
            .entries
            .iter()
            .find(|(k, branch, _)| *k == kind && *branch == is_branch)
        {
            return material.clone();
        }
        let mut material = road_run_material(kind, catalog, theme);
        // Both `ROAD_SHADER` and `STYLIZED_ROAD_SHADER` use `depth_prepass_alpha`, so in
        // Forward Mobile they sort in the transparent pass by `render_priority`. Keep main
        // road runs strictly ahead of branch spurs so the white edge line and gravel shoulder
        // always composite cleanly over any branch junction seam.
        material.set_render_priority(if is_branch { 0 } else { 2 });
        material.set_shader_parameter(
            "horizon_color",
            &crate::theme::rgb(theme.sky.horizon).to_variant(),
        );
        if let (Some(haze_start), Some(haze_end)) = (self.haze_start, self.haze_end) {
            material.set_shader_parameter("haze_start", &haze_start.to_variant());
            material.set_shader_parameter("haze_end", &haze_end.to_variant());
        }
        register_weather_material(&material, road_run_takes_wetness(kind));
        register_road_haze_material(&material);
        self.entries.push((kind, is_branch, material.clone()));
        material
    }

    pub(crate) fn set_haze_range(&mut self, haze_start: f32, haze_end: f32) {
        self.haze_start = Some(haze_start);
        self.haze_end = Some(haze_end);
        for (_, _, material) in &mut self.entries {
            material.set_shader_parameter("haze_start", &haze_start.to_variant());
            material.set_shader_parameter("haze_end", &haze_end.to_variant());
        }
    }
}

#[must_use]
fn road_run_takes_wetness(kind: RoadRunKind) -> bool {
    matches!(
        kind,
        RoadRunKind::Asphalt
            | RoadRunKind::Cobble
            | RoadRunKind::Brick
            | RoadRunKind::RoadGravel
            | RoadRunKind::RoadDirt
            | RoadRunKind::RoadSalt
    )
}

pub(crate) fn upload_road_run(
    parent: &mut Gd<Node3D>,
    run: &PreparedRoadRun,
    catalog: &Catalog,
    theme: &Theme,
    trail: bool,
    road_materials: &mut RoadMaterials,
) {
    if run.mesh.positions.len() < 2 {
        return;
    }
    let mesh = mesh_util::upload_mesh(&run.mesh);
    let material = road_materials.material(run.kind, run.is_branch, catalog, theme);
    let mut node = MeshInstance3D::new_alloc();
    let name = road_run_node_name(run.kind, run.index);
    node.set_name(&name);
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, &material);
    ignore_occlusion(&mut node);
    if trail {
        node.set_position(Vector3::new(0.0, -pp_ground::ROAD_BED_CLEARANCE_M, 0.0));
    }
    parent.add_child(&node);
    super::shadows::apply(&mut node, pp_world::ShadowKind::Road);
}

pub(crate) fn road_run_node_name(kind: RoadRunKind, index: usize) -> String {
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

pub(crate) fn upload_guard_rails(
    parent: &mut Gd<Node3D>,
    data: &super::bake::MeshData,
    index: usize,
) {
    let mut mesh = mesh_util::upload_mesh(data);
    let material = matte_vertex_color_material(0.92);
    mesh.surface_set_material(0, &material);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&guard_rails_child_name(index));
    node.set_mesh(&mesh);
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    super::shadows::apply(&mut node, pp_world::ShadowKind::Rail);
}

fn guard_rails_child_name(index: usize) -> String {
    if index == 0 {
        "GuardRails".to_owned()
    } else {
        format!("GuardRails{index}")
    }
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Structure);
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Structure);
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
        super::shadows::apply(&mut water, pp_world::ShadowKind::Water);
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
        parent.add_child(&node);
        super::shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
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
        group.add_child(&node);
        super::shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
    }
    parent.add_child(&group);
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
    super::shadows::apply(&mut node, pp_world::ShadowKind::Structure);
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

#[derive(Clone, Debug, Default)]
pub(crate) struct ClosedSceneryMeta {
    pub stream: super::stream_items::SceneryStreamItems,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct ClosedSceneryLoaded {
    pub road_materials: RoadMaterials,
    pub roads: HashSet<usize>,
    pub bridges: HashSet<usize>,
    pub galleries: HashSet<usize>,
    pub posts: HashSet<usize>,
    pub furniture: HashSet<usize>,
    pub rivers: HashSet<usize>,
    pub guard_rails: HashSet<usize>,
    pub start_arch: bool,
    /// Distant road slices, keyed by the same index as [`Self::roads`].
    pub far_road: HashMap<usize, Gd<MeshInstance3D>>,
    pub crowds: HashSet<usize>,
    /// Crowd indices that were attempted but spawned zero fans (do not retry).
    pub crowds_abandoned: HashSet<usize>,
    pub fan_meshes: Option<super::crowds::FanMeshSet>,
    pub crowd_revision: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ClosedSceneryTask {
    Road(usize),
    River(usize),
    Bridge(usize),
    Gallery(usize),
    GuardRails(usize),
    StartArch,
    Crowd(usize),
    Post(usize),
    Furniture(usize),
}

fn bump_crowd_revision(loaded: &mut ClosedSceneryLoaded) {
    loaded.crowd_revision = loaded.crowd_revision.wrapping_add(1);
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
                        &mut self.loaded.road_materials,
                    );
                    self.loaded.roads.insert(*index);
                    hide_far_slice(self.loaded, *index);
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
                if !upload_gallery_group(self.scenery_parent, self.prepared, self.catalog, *index) {
                    return false;
                }
                self.loaded.galleries.insert(*index);
                true
            }
            ClosedSceneryTask::GuardRails(index) => {
                let Some(rails) = self.prepared.guard_rails.get(*index) else {
                    return false;
                };
                upload_guard_rails(self.scenery_parent, &rails.mesh, *index);
                self.loaded.guard_rails.insert(*index);
                true
            }
            ClosedSceneryTask::StartArch => {
                let Some(ref arch) = self.prepared.arch else {
                    return false;
                };
                if !upload_start_arch(self.scenery_parent, arch, self.theme, self.catalog) {
                    return false;
                }
                self.loaded.start_arch = true;
                true
            }
            ClosedSceneryTask::Crowd(index) => {
                if self.loaded.crowds_abandoned.contains(index) {
                    return true;
                }
                if self.loaded.crowds.contains(index) {
                    return true;
                }
                let Some(crowd) = self.prepared.crowds.get(*index) else {
                    return false;
                };
                if self.loaded.fan_meshes.is_none() {
                    if !course_fan_meshes_ready(self.catalog) {
                        return false;
                    }
                    self.loaded.fan_meshes =
                        Some(super::crowds::FanMeshSet::from_catalog(self.catalog));
                }
                let meshes = self.loaded.fan_meshes.as_ref().unwrap().clone();
                if super::crowds::spawn_prepared_crowd(self.scenery_parent, crowd, &meshes) {
                    self.loaded.crowds.insert(*index);
                    bump_crowd_revision(self.loaded);
                    true
                } else {
                    self.loaded.crowds_abandoned.insert(*index);
                    bump_crowd_revision(self.loaded);
                    true
                }
            }
            ClosedSceneryTask::Post(index) => {
                if !upload_post_group(self.scenery_parent, self.prepared, self.catalog, *index) {
                    return false;
                }
                self.loaded.posts.insert(*index);
                true
            }
            ClosedSceneryTask::Furniture(index) => {
                if !upload_furniture_group(self.scenery_parent, self.prepared, self.catalog, *index)
                {
                    return false;
                }
                self.loaded.furniture.insert(*index);
                true
            }
        }
    }

    pub(crate) fn unload_task(&mut self, task: &ClosedSceneryTask) {
        match task {
            ClosedSceneryTask::Road(index) => {
                if let Some(run) = self.prepared.road_runs.get(*index) {
                    free_named_road(self.scenery_parent, run);
                }
                self.loaded.roads.remove(index);
                show_far_slice(self.loaded, *index);
            }
            ClosedSceneryTask::River(index) => {
                self.loaded.rivers.remove(index);
            }
            ClosedSceneryTask::Bridge(index) => {
                free_child(self.scenery_parent, &format!("BridgeSlot{index}"));
                self.loaded.bridges.remove(index);
            }
            ClosedSceneryTask::Gallery(index) => {
                if let Some(mut galleries) =
                    self.scenery_parent.try_get_node_as::<Node3D>("Galleries")
                {
                    free_child(
                        &mut galleries,
                        &gallery_group_node_name(self.prepared, *index),
                    );
                }
                self.loaded.galleries.remove(index);
            }
            ClosedSceneryTask::GuardRails(index) => {
                free_child(self.scenery_parent, &guard_rails_child_name(*index));
                self.loaded.guard_rails.remove(index);
            }
            ClosedSceneryTask::StartArch => {
                free_child(self.scenery_parent, "StartArch");
                self.loaded.start_arch = false;
            }
            ClosedSceneryTask::Crowd(index) => {
                if let Some(crowd) = self.prepared.crowds.get(*index)
                    && let Some(mut crowds) =
                        self.scenery_parent.try_get_node_as::<Node3D>("Crowds")
                {
                    free_child(&mut crowds, &crowd.name);
                }
                self.loaded.crowds.remove(index);
                bump_crowd_revision(self.loaded);
            }
            ClosedSceneryTask::Post(index) => {
                free_child(
                    self.scenery_parent,
                    &post_group_node_name(self.prepared, *index),
                );
                self.loaded.posts.remove(index);
            }
            ClosedSceneryTask::Furniture(index) => {
                free_child(
                    self.scenery_parent,
                    &furniture_group_node_name(self.prepared, *index),
                );
                self.loaded.furniture.remove(index);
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
pub(crate) fn build_closed_scenery_meta(prepared: &PreparedClosedWorld) -> ClosedSceneryMeta {
    ClosedSceneryMeta {
        stream: super::stream_items::build_scenery_stream_items(prepared),
    }
}

#[must_use]
pub(crate) fn closed_scenery_tasks_for_window(
    prepared: &PreparedClosedWorld,
    meta: &ClosedSceneryMeta,
    rider_m: f64,
    cfg: &PlannerConfig,
) -> Vec<ClosedSceneryTask> {
    pp_world::startup_wanted(
        &meta.stream.items,
        rider_m,
        prepared.course.length_m(),
        prepared.course.is_closed(),
        cfg,
    )
    .into_iter()
    .filter_map(|index| meta.stream.tasks.get(index).copied())
    .collect()
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn sync_closed_scenery_window(
    scenery_parent: &mut Gd<Node3D>,
    terrain_group: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    meta: &ClosedSceneryMeta,
    loaded: &mut ClosedSceneryLoaded,
    selector: &mut StreamSelector,
    rider_m: f64,
    rider_pos: [f32; 2],
    now_s: f64,
    theme: &Theme,
    catalog: &Catalog,
    load_budget: usize,
    unload_budget: usize,
    cfg: &PlannerConfig,
    flush: bool,
) {
    selector.update(rider_m, rider_pos, cfg, &prepared.sightlines, now_s);
    let mut upload = ClosedSceneryUpload {
        scenery_parent,
        terrain_group,
        prepared,
        loaded,
        theme,
        catalog,
    };
    let mut loads = 0usize;
    let mut load_i = 0usize;
    while loads < load_budget {
        let Some(item) = selector.load_queue().get(load_i).copied() else {
            break;
        };
        let Some(task) = meta.stream.tasks.get(item).copied() else {
            load_i += 1;
            continue;
        };
        if matches!(task, ClosedSceneryTask::Crowd(index) if upload.loaded.crowds_abandoned.contains(&index))
        {
            selector.abandon(item);
            continue;
        }
        if closed_scenery_task_ready(catalog, prepared, theme, &task) {
            if upload.run_task(&task) {
                if matches!(task, ClosedSceneryTask::Crowd(index) if upload.loaded.crowds_abandoned.contains(&index))
                {
                    selector.abandon(item);
                } else {
                    selector.mark_loaded(item);
                }
                loads += 1;
            } else if flush {
                selector.abandon(item);
            } else {
                load_i += 1;
            }
        } else {
            touch_closed_scenery_task(catalog, prepared, theme, &task);
            load_i += 1;
        }
    }
    if unload_budget == 0 {
        return;
    }
    let mut unloads = 0usize;
    let mut unload_i = 0usize;
    while unloads < unload_budget {
        let Some(item) = selector.unload_queue().get(unload_i).copied() else {
            break;
        };
        let Some(task) = meta.stream.tasks.get(item).copied() else {
            unload_i += 1;
            continue;
        };
        upload.unload_task(&task);
        selector.mark_unloaded(item);
        unloads += 1;
    }
}

fn free_named_road(parent: &mut Gd<Node3D>, run: &PreparedRoadRun) {
    let name = road_run_node_name(run.kind, run.index);
    free_child(parent, &name);
}

fn free_child(parent: &mut Gd<Node3D>, name: &str) {
    if let Some(mut node) = parent.get_node_or_null(&NodePath::from(name)) {
        parent.remove_child(&node);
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
    super::shadows::apply_prop(&mut node, prop_id);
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
    let roll = if flip_180 { -piece.roll } else { piece.roll };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Furniture{index}"));
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        piece.position[0],
        piece.position[1] + prop.lift * piece.scale,
        piece.position[2],
    ));
    node.set_rotation(Vector3::new(0.0, yaw, roll));
    node.set_scale(Vector3::new(piece.scale, piece.scale, piece.scale));
    ignore_occlusion(&mut node);
    parent.add_child(&node);
    super::shadows::apply_prop(&mut node, piece.prop_id);
    true
}

fn gallery_group_node_name(prepared: &PreparedClosedWorld, group_index: usize) -> String {
    match prepared.gallery_groups.get(group_index) {
        Some(group) if group.members.len() == 1 => {
            format!("GallerySlot{}", group.members[0])
        }
        _ => format!("GalleryBatch{group_index}"),
    }
}

fn post_group_node_name(prepared: &PreparedClosedWorld, group_index: usize) -> String {
    match prepared.post_groups.get(group_index) {
        Some(group) if group.members.len() == 1 => format!("Post{}", group.members[0]),
        _ => format!("PostBatch{group_index}"),
    }
}

fn furniture_group_node_name(prepared: &PreparedClosedWorld, group_index: usize) -> String {
    match prepared.furniture_groups.get(group_index) {
        Some(group) if group.members.len() == 1 => format!("Furniture{}", group.members[0]),
        _ => format!("FurnitureBatch{group_index}"),
    }
}

fn post_prop_id(kind: &str) -> &'static str {
    if kind == "marker" {
        "pp_milestone"
    } else {
        "pp_delineator"
    }
}

fn gallery_piece_transform(piece: &PreparedGalleryPiece, lift: f32) -> Transform3D {
    scenery::trs_transform(
        Vector3::new(
            piece.position[0],
            piece.position[1] + lift,
            piece.position[2],
        ),
        Vector3::new(piece.pitch, piece.yaw, 0.0),
        Vector3::new(1.0, piece.scale_y, piece.scale_z),
    )
}

fn post_transform(post: &PreparedPost) -> Transform3D {
    let y_off = if post.kind == "marker" { 0.83 } else { 0.43 };
    Transform3D::new(
        Basis::IDENTITY,
        Vector3::new(post.position[0], post.position[1] - y_off, post.position[2]),
    )
}

fn furniture_resolved_transform(
    piece: &PreparedFurniture,
    lift: f32,
    flip_180: bool,
) -> Transform3D {
    let yaw = if flip_180 {
        piece.yaw + std::f32::consts::PI
    } else {
        piece.yaw
    };
    let roll = if flip_180 { -piece.roll } else { piece.roll };
    scenery::trs_transform(
        Vector3::new(
            piece.position[0],
            piece.position[1] + lift * piece.scale,
            piece.position[2],
        ),
        Vector3::new(0.0, yaw, roll),
        Vector3::new(piece.scale, piece.scale, piece.scale),
    )
}

fn spawn_mesh_batches(
    parent: &mut Gd<Node3D>,
    batches: &[(Gd<Mesh>, Vec<Transform3D>, pp_world::ShadowKind)],
    ignore_occlusion_culling: bool,
) {
    for (batch_index, (mesh, xforms, kind)) in batches.iter().enumerate() {
        let mut node = scenery::spawn_batched_multimesh(
            parent,
            mesh,
            xforms,
            &format!("Batch{batch_index}"),
            *kind,
        );
        if ignore_occlusion_culling {
            ignore_occlusion_batch(&mut node);
        }
    }
}

fn upload_gallery_group(
    scenery_parent: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    group_index: usize,
) -> bool {
    let Some(group) = prepared.gallery_groups.get(group_index) else {
        return false;
    };
    ensure_galleries_group(scenery_parent);
    let Some(mut galleries) = scenery_parent.try_get_node_as::<Node3D>("Galleries") else {
        return false;
    };
    if group.members.len() == 1 {
        let piece_index = group.members[0];
        let Some(piece) = prepared.galleries.get(piece_index) else {
            return false;
        };
        let mut slot = Node3D::new_alloc();
        slot.set_name(&format!("GallerySlot{piece_index}"));
        let attach_tunnel_lantern =
            piece.prop_id == "pp_rock_tunnel_bay" && piece_index.is_multiple_of(2);
        if !upload_gallery_piece(&mut slot, piece, catalog, attach_tunnel_lantern) {
            slot.queue_free();
            return false;
        }
        galleries.add_child(&slot);
        return true;
    }
    let mut by_mesh: Vec<(InstanceId, Gd<Mesh>, Vec<Transform3D>)> = Vec::new();
    for &piece_index in &group.members {
        let Some(piece) = prepared.galleries.get(piece_index) else {
            return false;
        };
        let Some(prop) = catalog.prop(piece.prop_id) else {
            return false;
        };
        let mesh_id = prop.mesh.instance_id();
        let xform = gallery_piece_transform(piece, prop.lift);
        if let Some((_, _, xforms)) = by_mesh.iter_mut().find(|(id, _, _)| *id == mesh_id) {
            xforms.push(xform);
        } else {
            by_mesh.push((mesh_id, prop.mesh.clone(), vec![xform]));
        }
    }
    let mut slot = Node3D::new_alloc();
    slot.set_name(&format!("GalleryBatch{group_index}"));
    let batches: Vec<_> = by_mesh
        .into_iter()
        .map(|(_, mesh, xforms)| (mesh, xforms, pp_world::ShadowKind::Structure))
        .collect();
    spawn_mesh_batches(&mut slot, &batches, true);
    galleries.add_child(&slot);
    true
}

fn upload_post_group(
    parent: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    group_index: usize,
) -> bool {
    let Some(group) = prepared.post_groups.get(group_index) else {
        return false;
    };
    if group.members.len() == 1 {
        let piece_index = group.members[0];
        let Some(post) = prepared.posts.get(piece_index) else {
            return false;
        };
        return upload_one_post(parent, post, catalog, piece_index);
    }
    let mut by_mesh: Vec<(InstanceId, Gd<Mesh>, Vec<Transform3D>, &'static str)> = Vec::new();
    for &piece_index in &group.members {
        let Some(post) = prepared.posts.get(piece_index) else {
            return false;
        };
        let prop_id = post_prop_id(post.kind);
        let Some(prop) = catalog.prop(prop_id) else {
            return false;
        };
        let mesh_id = prop.mesh.instance_id();
        let xform = post_transform(post);
        if let Some((_, _, xforms, _)) = by_mesh.iter_mut().find(|(id, _, _, _)| *id == mesh_id) {
            xforms.push(xform);
        } else {
            by_mesh.push((mesh_id, prop.mesh.clone(), vec![xform], prop_id));
        }
    }
    let mut slot = Node3D::new_alloc();
    slot.set_name(&format!("PostBatch{group_index}"));
    let batches: Vec<_> = by_mesh
        .into_iter()
        .map(|(_, mesh, xforms, prop_id)| (mesh, xforms, pp_world::prop_shadow_kind(prop_id)))
        .collect();
    spawn_mesh_batches(&mut slot, &batches, true);
    parent.add_child(&slot);
    true
}

fn upload_furniture_group(
    parent: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    group_index: usize,
) -> bool {
    let Some(group) = prepared.furniture_groups.get(group_index) else {
        return false;
    };
    if group.members.len() == 1 {
        let piece_index = group.members[0];
        let Some(piece) = prepared.furniture.get(piece_index) else {
            return false;
        };
        return upload_one_furniture(parent, piece, catalog, piece_index);
    }
    let mut by_mesh: Vec<(InstanceId, Gd<Mesh>, Vec<Transform3D>, &'static str)> = Vec::new();
    for &piece_index in &group.members {
        let Some(piece) = prepared.furniture.get(piece_index) else {
            return false;
        };
        let seed = variant_seed_xz(piece.position[0], piece.position[2]);
        let Some((prop, flip_180)) = catalog.prop_variant(piece.prop_id, seed) else {
            return false;
        };
        let mesh_id = prop.mesh.instance_id();
        let xform = furniture_resolved_transform(piece, prop.lift, flip_180);
        if let Some((_, _, xforms, _)) = by_mesh.iter_mut().find(|(id, _, _, _)| *id == mesh_id) {
            xforms.push(xform);
        } else {
            by_mesh.push((mesh_id, prop.mesh.clone(), vec![xform], piece.prop_id));
        }
    }
    let mut slot = Node3D::new_alloc();
    slot.set_name(&format!("FurnitureBatch{group_index}"));
    let batches: Vec<_> = by_mesh
        .into_iter()
        .map(|(_, mesh, xforms, prop_id)| (mesh, xforms, pp_world::prop_shadow_kind(prop_id)))
        .collect();
    spawn_mesh_batches(&mut slot, &batches, true);
    parent.add_child(&slot);
    true
}

fn gallery_group_ready(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) -> bool {
    prepared.gallery_groups.get(index).is_none_or(|group| {
        group.members.iter().all(|&member| {
            prepared
                .galleries
                .get(member)
                .is_none_or(|piece| !catalog.mesh_pending(piece.prop_id))
        })
    })
}

fn post_group_ready(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) -> bool {
    prepared.post_groups.get(index).is_some_and(|group| {
        group.members.iter().all(|&member| {
            prepared
                .posts
                .get(member)
                .is_some_and(|post| !catalog.mesh_pending(post_prop_id(post.kind)))
        })
    })
}

fn furniture_group_ready(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) -> bool {
    prepared.furniture_groups.get(index).is_none_or(|group| {
        group.members.iter().all(|&member| {
            prepared
                .furniture
                .get(member)
                .is_none_or(|piece| !catalog.mesh_pool_pending(piece.prop_id))
        })
    })
}

fn touch_gallery_group(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) {
    let Some(group) = prepared.gallery_groups.get(index) else {
        return;
    };
    for &member in &group.members {
        if let Some(piece) = prepared.galleries.get(member) {
            let _ = catalog.prop(piece.prop_id);
        }
    }
}

fn touch_post_group(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) {
    let Some(group) = prepared.post_groups.get(index) else {
        return;
    };
    for &member in &group.members {
        if let Some(post) = prepared.posts.get(member) {
            let _ = catalog.prop(post_prop_id(post.kind));
        }
    }
}

fn touch_furniture_group(catalog: &Catalog, prepared: &PreparedClosedWorld, index: usize) {
    let Some(group) = prepared.furniture_groups.get(index) else {
        return;
    };
    for &member in &group.members {
        if let Some(piece) = prepared.furniture.get(member) {
            catalog.touch_prop_pool(piece.prop_id);
        }
    }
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
        .all(|variant| !catalog.skinned_scene_pending(variant.manifest_id()))
}

fn try_load_one_course_fan(catalog: &Catalog) {
    for variant in FanVariant::ALL {
        let id = variant.manifest_id();
        if catalog.skinned_scene_pending(id) {
            let _ = catalog.skinned_scene(id);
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
        ClosedSceneryTask::Gallery(index) => gallery_group_ready(catalog, prepared, *index),
        ClosedSceneryTask::Post(index) => post_group_ready(catalog, prepared, *index),
        ClosedSceneryTask::Furniture(index) => furniture_group_ready(catalog, prepared, *index),
        ClosedSceneryTask::StartArch => {
            let arch_id = resolve_start_arch_id(catalog, theme);
            prepared
                .arch
                .as_ref()
                .is_some_and(|_| !catalog.mesh_pending(arch_id))
        }
        ClosedSceneryTask::Crowd(_) => course_fan_meshes_ready(catalog),
        ClosedSceneryTask::Road(_)
        | ClosedSceneryTask::River(_)
        | ClosedSceneryTask::GuardRails(_) => true,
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
            touch_gallery_group(catalog, prepared, *index);
        }
        ClosedSceneryTask::Post(index) => {
            touch_post_group(catalog, prepared, *index);
        }
        ClosedSceneryTask::Furniture(index) => {
            touch_furniture_group(catalog, prepared, *index);
        }
        ClosedSceneryTask::StartArch => {
            if prepared.arch.is_some() {
                let _ = catalog.prop(resolve_start_arch_id(catalog, theme));
            }
        }
        ClosedSceneryTask::Crowd(_) => {
            try_load_one_course_fan(catalog);
        }
        ClosedSceneryTask::Road(_)
        | ClosedSceneryTask::River(_)
        | ClosedSceneryTask::GuardRails(_) => {}
    }
}

pub(crate) fn upload_closed_backdrop(
    terrain_group: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
    theme: &Theme,
    terrain_material: &Gd<ShaderMaterial>,
    stats: &mut TerrainUploadStats,
) {
    if let Some(trough) = prepared.trough.as_deref() {
        stats.backdrop_tris =
            super::trough::upload(terrain_group, trough, catalog, theme, terrain_material);
        return;
    }
    let horizon_mat = horizon_peak_material(prepared.field.haze_radius(), terrain_material);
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

    stats.road_tris = prepared.road_triangle_count();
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
        catalog,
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

/// Upload a ready closed-course chunk: optional terrain plus scatter layers.
pub(crate) fn upload_baked_closed_chunk(
    chunk_root: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    baked: &BakedChunk,
    terrain_material: &Gd<godot::classes::ShaderMaterial>,
    theme: &Theme,
    catalog: &Catalog,
    scatter_cache: &mut ScatterMeshCache,
) -> (Gd<Node3D>, i32) {
    let coord = baked.coord;
    let mut group = Node3D::new_alloc();
    group.set_name(&format!("Chunk{}_{}", coord.x, coord.z));
    chunk_root.add_child(&group);
    let tris = if let Some(chunk_mesh) = baked.terrain.as_ref() {
        upload_terrain_chunk(&mut group, chunk_mesh, terrain_material)
    } else {
        0
    };
    for sc in &baked.scatter {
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
    (group, tris)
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
    let baked = prepared.bake_chunk(theme, coord);
    upload_baked_closed_chunk(
        chunk_root,
        prepared,
        &baked,
        terrain_material,
        theme,
        catalog,
        scatter_cache,
    )
}

pub(crate) fn upload_endless_primeds(
    parent: &mut Gd<Node3D>,
    prepared: &PreparedEndlessWorld,
    catalog: &Catalog,
    theme: &Theme,
    chunk_root: &mut Gd<Node3D>,
    material: &Gd<ShaderMaterial>,
    coords: &[ChunkCoord],
) -> (HashMap<(i32, i32), Gd<Node3D>>, RoadMaterials) {
    let cache = ScatterMeshCache::new();
    let mut chunks = HashMap::new();
    let mut road_materials = RoadMaterials::default();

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
            upload_terrain_chunk(&mut group, chunk, material);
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
        upload_road_run(parent, run, catalog, theme, false, &mut road_materials);
    }

    (chunks, road_materials)
}
