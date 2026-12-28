//! Scatter, guard rails, posts, and the start arch.

use std::collections::HashMap;

use godot::classes::base_material_3d::Flags;
use godot::classes::geometry_instance_3d::{ShadowCastingSetting, VisibilityRangeFadeMode};
use godot::classes::mesh::PrimitiveType;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{ArrayMesh, MultiMesh, MultiMeshInstance3D, StandardMaterial3D, SurfaceTool};
use godot::obj::Gd;
use godot::prelude::*;
use pp_theme::{ScatterLayer, Theme};
use pp_world::Field;

use crate::assets::{Catalog, ScatterProp};

pub use pp_world_mesh::scenery::{
    ChunkScatterPlan, CourseScatterRules, ScatterReport, recompute_checksum,
};

/// One placed prop. Coordinates are meters.
#[derive(Clone, Copy)]
pub struct Instance {
    pub position: Vector3,
    pub yaw: f32,
    pub scale: f32,
    pub slope: f32,
}

fn mesh_instance(inst: &pp_world_mesh::scenery::Instance) -> Instance {
    Instance {
        position: Vector3::new(inst.position[0], inst.position[1], inst.position[2]),
        yaw: inst.yaw,
        scale: inst.scale,
        slope: inst.slope,
    }
}

pub fn plan_chunk(
    field: &Field,
    theme: &Theme,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    sites: &[pp_world::ScatterSite],
    rules: Option<&CourseScatterRules>,
) -> Vec<Instance> {
    pp_world_mesh::scenery::plan_chunk(field, theme, layer, cx, cz, sites, rules)
        .into_iter()
        .map(|i| mesh_instance(&i))
        .collect()
}

pub fn spawn_chunk_scatter(
    parent: &mut Gd<Node3D>,
    plan: &ChunkScatterPlan<'_>,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    library: &[ScatterProp],
    fallback: Option<&ScatterProp>,
) -> (i32, i32, i64, i32) {
    if !chunk_within_scatter_range(plan.field, layer.max_road_m, cx, cz) {
        return (0, 0, 0, 0);
    }
    let planned = plan_chunk(plan.field, plan.theme, layer, cx, cz, plan.sites, None);
    if planned.is_empty() {
        return (0, 0, 0, 0);
    }
    let mut count = 0;
    let mut trees = 0;
    let mut checksum = 0_i64;
    let mut violations = 0;
    for instance in &planned {
        count += 1;
        if layer.kind == "tree" {
            trees += 1;
        }
        checksum = checksum.wrapping_add(instance_hash(layer, instance));
        if plan.field.road(instance.position.x, instance.position.z).0 < layer.min_road_m {
            violations += 1;
        }
    }
    if library.is_empty() {
        if let Some(prop) = fallback {
            spawn_chunk(parent, prop, layer, cx, cz, 0, &planned);
        }
        return (count, trees, checksum, violations);
    }
    let mut groups: Vec<Vec<Instance>> = vec![Vec::new(); library.len()];
    for instance in planned {
        let index = variant_index(&instance, library.len());
        groups[index].push(instance);
    }
    for (index, group) in groups.iter().enumerate() {
        if group.is_empty() {
            continue;
        }
        spawn_chunk(parent, &library[index], layer, cx, cz, index as i32, group);
    }
    (count, trees, checksum, violations)
}

/// Placeholder prop meshes reused while streaming scatter.
pub struct ScatterMeshCache {
    pub(crate) meshes: HashMapKind,
}

impl ScatterMeshCache {
    #[must_use]
    pub fn new() -> Self {
        Self {
            meshes: placeholder_meshes(),
        }
    }
}

/// Every scatter layer for one chunk coordinate (endless streaming).
pub fn spawn_chunk_props(
    parent: &mut Gd<Node3D>,
    plan: &ChunkScatterPlan<'_>,
    catalog: &Catalog,
    meshes: &ScatterMeshCache,
    cx: i32,
    cz: i32,
) {
    for layer in &plan.theme.scatter {
        let library = catalog.props_for(layer);
        let fallback = meshes
            .meshes
            .get(layer.kind.as_str())
            .map(|mesh| ScatterProp {
                mesh: mesh.clone().upcast(),
                lift: 0.0,
                footprint_radius_m: 0.0,
            });
        if library.is_empty() && fallback.is_none() {
            continue;
        }
        let _ = spawn_chunk_scatter(parent, plan, layer, cx, cz, &library, fallback.as_ref());
    }
}

const CHUNK_M: f32 = 128.0;
/// Horizontal radius around the rider where nearby scatter may cast.
pub(crate) const NEAR_TREE_SHADOW_RADIUS_M: f32 = 72.0;
/// Rebuild near/far membership after the rider travels this far.
const NEAR_TREE_SHADOW_REFRESH_M: f32 = 12.0;
const TREE_SHADOW_NEAR_SUFFIX: &str = "_near";

fn chunk_within_scatter_range(field: &Field, max_road_m: f32, cx: i32, cz: i32) -> bool {
    let limit = max_road_m + CHUNK_M;
    let x = (cx as f32 + 0.5) * CHUNK_M;
    let z = (cz as f32 + 0.5) * CHUNK_M;
    field.road(x, z).0 <= limit
}

pub(crate) fn variant_index(instance: &Instance, count: usize) -> usize {
    pp_world_mesh::scenery::variant_index(
        &pp_world_mesh::scenery::Instance {
            position: [
                instance.position.x,
                instance.position.y,
                instance.position.z,
            ],
            yaw: instance.yaw,
            scale: instance.scale,
            slope: instance.slope,
        },
        count,
    )
}

pub(crate) fn spawn_chunk(
    parent: &mut Gd<Node3D>,
    prop: &ScatterProp,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    variant: i32,
    planned: &[Instance],
) {
    let xforms: Vec<Transform3D> = planned
        .iter()
        .map(|instance| scatter_instance_transform(prop, layer, instance))
        .collect();
    let base_name = format!("{}_{}_{cx}_{cz}_{variant}", layer.kind, layer.seed);
    if layer_casts_near_scatter_shadows(layer) {
        // All instances start in the far ring. Stream tick bins the near
        // ring once the rider position is known, then every ~12 m.
        spawn_scatter_multimesh(
            parent,
            prop,
            layer,
            &format!("{base_name}{TREE_SHADOW_NEAR_SUFFIX}"),
            &[],
            ShadowCastingSetting::ON,
        );
        spawn_scatter_multimesh(
            parent,
            prop,
            layer,
            &base_name,
            &xforms,
            ShadowCastingSetting::OFF,
        );
        return;
    }
    spawn_scatter_multimesh(
        parent,
        prop,
        layer,
        &base_name,
        &xforms,
        ShadowCastingSetting::OFF,
    );
}

/// Every scatter layer. The 72 m rider radius decides which instances cast.
#[must_use]
pub(crate) fn layer_casts_near_scatter_shadows(layer: &ScatterLayer) -> bool {
    !layer.kind.is_empty()
}

fn scatter_instance_transform(
    prop: &ScatterProp,
    layer: &ScatterLayer,
    instance: &Instance,
) -> Transform3D {
    let mut basis = Basis::IDENTITY.rotated(Vector3::UP, instance.yaw);
    if layer.tilt_to_slope {
        basis = basis.rotated(Vector3::RIGHT, (instance.yaw * 0.15).clamp(-0.2, 0.2));
    }
    let (sx, sy, sz, sink) = if layer.kind == "rock" {
        let [x, y, z] =
            pp_scatter::rock_scale_xyz(instance.position.x, instance.position.z, instance.scale);
        let sink = pp_scatter::rock_slope_sink_m(instance.slope, instance.scale);
        (x, y, z, sink)
    } else {
        (instance.scale, instance.scale, instance.scale, 0.0)
    };
    basis = basis.scaled(Vector3::new(sx, sy, sz));
    let position = instance.position + Vector3::UP * (prop.lift * sy - sink);
    Transform3D::new(basis, position)
}

fn spawn_scatter_multimesh(
    parent: &mut Gd<Node3D>,
    prop: &ScatterProp,
    layer: &ScatterLayer,
    name: &str,
    xforms: &[Transform3D],
    shadows: ShadowCastingSetting,
) {
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(&prop.mesh);
    write_multimesh_transforms(&mut multi, xforms);
    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_multimesh(&multi);
    apply_scatter_visibility(&mut node, layer);
    node.set_cast_shadows_setting(shadows);
    parent.add_child(&node);
}

fn apply_scatter_visibility(node: &mut Gd<MultiMeshInstance3D>, layer: &ScatterLayer) {
    if layer.kind == "tree" {
        // Real models out to the theme distance. They fade into the fog.
        node.set_visibility_range_end(layer.visibility_m);
        let fade_margin = if layer.visibility_m > 600.0 {
            180.0
        } else {
            80.0
        };
        node.set_visibility_range_end_margin(fade_margin);
        node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::SELF);
    } else if layer.visibility_m > 600.0 {
        node.set_visibility_range_end(layer.visibility_m);
        node.set_visibility_range_end_margin(160.0);
        node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::SELF);
    } else {
        node.set_visibility_range_end(layer.visibility_m);
    }
}

fn write_multimesh_transforms(multi: &mut Gd<MultiMesh>, xforms: &[Transform3D]) {
    multi.set_instance_count(xforms.len() as i32);
    for (index, xform) in xforms.iter().enumerate() {
        multi.set_instance_transform(index as i32, *xform);
    }
}

fn collect_multimesh_transforms(node: &Gd<MultiMeshInstance3D>) -> Vec<Transform3D> {
    let Some(multi) = node.get_multimesh() else {
        return Vec::new();
    };
    let count = multi.get_instance_count();
    (0..count)
        .map(|index| multi.get_instance_transform(index))
        .collect()
}

fn chunk_may_hold_near_scatter(cx: i32, cz: i32, rider: Vector3, radius_m: f32) -> bool {
    let min_x = cx as f32 * CHUNK_M;
    let max_x = min_x + CHUNK_M;
    let min_z = cz as f32 * CHUNK_M;
    let max_z = min_z + CHUNK_M;
    let closest_x = rider.x.clamp(min_x, max_x);
    let closest_z = rider.z.clamp(min_z, max_z);
    let dx = rider.x - closest_x;
    let dz = rider.z - closest_z;
    dx * dx + dz * dz <= radius_m * radius_m
}

fn horizontal_distance_sq(a: Vector3, b: Vector3) -> f32 {
    let dx = a.x - b.x;
    let dz = a.z - b.z;
    dx * dx + dz * dz
}

/// Near/far scatter MultiMesh pairs that follow the rider.
pub(crate) struct NearTreeShadowState {
    last_rider: Option<Vector3>,
    dirty: bool,
    pairs: Vec<TreeShadowPair>,
}

struct TreeShadowPair {
    cx: i32,
    cz: i32,
    near: Gd<MultiMeshInstance3D>,
    far: Gd<MultiMeshInstance3D>,
    xforms: Vec<Transform3D>,
    near_count: usize,
}

impl NearTreeShadowState {
    #[must_use]
    pub(crate) fn new() -> Self {
        Self {
            last_rider: None,
            dirty: true,
            pairs: Vec::new(),
        }
    }

    pub(crate) fn register_loaded(&mut self, chunks: &HashMap<(i32, i32), Gd<Node3D>>) {
        for (&(cx, cz), group) in chunks {
            self.register_chunk(group, cx, cz);
        }
    }

    pub(crate) fn register_chunk(&mut self, group: &Gd<Node3D>, cx: i32, cz: i32) {
        self.drop_chunk(cx, cz);
        let count = group.get_child_count();
        for index in 0..count {
            let Some(child) = group.get_child(index) else {
                continue;
            };
            let Ok(near) = child.try_cast::<MultiMeshInstance3D>() else {
                continue;
            };
            let name = near.get_name().to_string();
            let Some(base) = name.strip_suffix(TREE_SHADOW_NEAR_SUFFIX) else {
                continue;
            };
            let Some(far) = group.try_get_node_as::<MultiMeshInstance3D>(base) else {
                continue;
            };
            let mut xforms = collect_multimesh_transforms(&near);
            xforms.extend(collect_multimesh_transforms(&far));
            let near_count = near
                .get_multimesh()
                .map(|multi| multi.get_instance_count().max(0) as usize)
                .unwrap_or(0);
            self.pairs.push(TreeShadowPair {
                cx,
                cz,
                near,
                far,
                xforms,
                near_count,
            });
        }
        self.dirty = true;
    }

    pub(crate) fn drop_chunk(&mut self, cx: i32, cz: i32) {
        self.pairs.retain(|pair| pair.cx != cx || pair.cz != cz);
    }

    pub(crate) fn clear(&mut self) {
        self.pairs.clear();
        self.last_rider = None;
        self.dirty = true;
    }

    pub(crate) fn refresh(&mut self, rider: Vector3) {
        if !self.dirty
            && let Some(last) = self.last_rider
            && horizontal_distance_sq(rider, last)
                < NEAR_TREE_SHADOW_REFRESH_M * NEAR_TREE_SHADOW_REFRESH_M
        {
            return;
        }
        let radius_sq = NEAR_TREE_SHADOW_RADIUS_M * NEAR_TREE_SHADOW_RADIUS_M;
        for pair in &mut self.pairs {
            pair.rebin(rider, radius_sq);
        }
        self.last_rider = Some(rider);
        self.dirty = false;
    }
}

impl TreeShadowPair {
    fn rebin(&mut self, rider: Vector3, radius_sq: f32) {
        if !chunk_may_hold_near_scatter(self.cx, self.cz, rider, NEAR_TREE_SHADOW_RADIUS_M) {
            if self.near_count == 0 {
                return;
            }
            write_pair_multimeshes(&mut self.near, &mut self.far, &[], &self.xforms);
            self.near_count = 0;
            return;
        }
        let mut near_xforms = Vec::new();
        let mut far_xforms = Vec::new();
        for xform in &self.xforms {
            if horizontal_distance_sq(xform.origin, rider) <= radius_sq {
                near_xforms.push(*xform);
            } else {
                far_xforms.push(*xform);
            }
        }
        write_pair_multimeshes(&mut self.near, &mut self.far, &near_xforms, &far_xforms);
        self.near_count = near_xforms.len();
    }
}

fn write_pair_multimeshes(
    near: &mut Gd<MultiMeshInstance3D>,
    far: &mut Gd<MultiMeshInstance3D>,
    near_xforms: &[Transform3D],
    far_xforms: &[Transform3D],
) {
    if let Some(mut multi) = near.get_multimesh() {
        write_multimesh_transforms(&mut multi, near_xforms);
    }
    if let Some(mut multi) = far.get_multimesh() {
        write_multimesh_transforms(&mut multi, far_xforms);
    }
}

fn placeholder_meshes() -> HashMapKind {
    let mut meshes = HashMapKind::default();
    meshes.insert("tree", tree_mesh());
    meshes.insert("bush", bush_mesh());
    meshes.insert("grass", tuft_mesh(Color::from_rgb(0.35, 0.58, 0.22)));
    meshes.insert("flower", tuft_mesh(Color::from_rgb(0.86, 0.72, 0.28)));
    meshes.insert("rock", rock_mesh());
    meshes
}

pub(crate) struct HashMapKind {
    pairs: Vec<(&'static str, Gd<ArrayMesh>)>,
}

impl HashMapKind {
    fn default() -> Self {
        Self { pairs: Vec::new() }
    }

    fn insert(&mut self, kind: &'static str, mesh: Gd<ArrayMesh>) {
        self.pairs.push((kind, mesh));
    }

    pub(crate) fn get(&self, kind: &str) -> Option<&Gd<ArrayMesh>> {
        self.pairs
            .iter()
            .find(|(name, _)| *name == kind)
            .map(|(_, mesh)| mesh)
    }
}

fn tree_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        1.3,
        5.2,
        1.35,
        Color::from_rgb(0.08, 0.32, 0.14),
        8,
    );
    cone(
        &mut tool,
        0.7,
        3.4,
        1.15,
        Color::from_rgb(0.12, 0.40, 0.16),
        8,
    );
    cylinder(
        &mut tool,
        0.0,
        1.5,
        0.18,
        Color::from_rgb(0.36, 0.22, 0.12),
        6,
    );
    finish_mesh(tool)
}

fn bush_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        0.15,
        1.3,
        0.9,
        Color::from_rgb(0.16, 0.42, 0.18),
        7,
    );
    finish_mesh(tool)
}

fn tuft_mesh(color: Color) -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(&mut tool, 0.0, 0.55, 0.22, color, 4);
    finish_mesh(tool)
}

fn rock_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        0.0,
        0.7,
        0.55,
        Color::from_rgb(0.45, 0.44, 0.42),
        5,
    );
    finish_mesh(tool)
}

fn finish_mesh(mut tool: Gd<SurfaceTool>) -> Gd<ArrayMesh> {
    let mut mesh = tool.commit().unwrap_or_else(ArrayMesh::new_gd);
    let mut material = StandardMaterial3D::new_gd();
    material.set_flag(Flags::ALBEDO_FROM_VERTEX_COLOR, true);
    material.set_roughness(0.9);
    mesh.surface_set_material(0, &material);
    mesh
}

fn cone(tool: &mut Gd<SurfaceTool>, y0: f32, y1: f32, radius: f32, color: Color, sides: i32) {
    let tip = Vector3::new(0.0, y1, 0.0);
    for i in 0..sides {
        let a0 = i as f32 / sides as f32 * std::f32::consts::TAU;
        let a1 = (i + 1) as f32 / sides as f32 * std::f32::consts::TAU;
        let p0 = Vector3::new(a0.cos() * radius, y0, a0.sin() * radius);
        let p1 = Vector3::new(a1.cos() * radius, y0, a1.sin() * radius);
        let normal = ((p0 + p1) * 0.5 + Vector3::UP).normalized();
        for vertex in [p0, p1, tip] {
            tool.set_normal(normal);
            tool.set_color(color);
            tool.add_vertex(vertex);
        }
    }
}

fn cylinder(tool: &mut Gd<SurfaceTool>, y0: f32, y1: f32, radius: f32, color: Color, sides: i32) {
    for i in 0..sides {
        let a0 = i as f32 / sides as f32 * std::f32::consts::TAU;
        let a1 = (i + 1) as f32 / sides as f32 * std::f32::consts::TAU;
        let b0 = Vector3::new(a0.cos() * radius, y0, a0.sin() * radius);
        let b1 = Vector3::new(a1.cos() * radius, y0, a1.sin() * radius);
        let t0 = Vector3::new(a0.cos() * radius, y1, a0.sin() * radius);
        let t1 = Vector3::new(a1.cos() * radius, y1, a1.sin() * radius);
        let normal = Vector3::new(a0.cos(), 0.0, a0.sin());
        for vertex in [b0, b1, t1, b0, t1, t0] {
            tool.set_normal(normal);
            tool.set_color(color);
            tool.add_vertex(vertex);
        }
    }
}

fn instance_hash(layer: &ScatterLayer, instance: &Instance) -> i64 {
    pp_scatter::instance_hash(
        &layer.kind,
        instance.position.x,
        instance.position.y,
        instance.position.z,
    )
}
