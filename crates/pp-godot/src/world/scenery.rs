//! Scatter, guard rails, posts, and the start arch.

use godot::classes::base_material_3d::Flags;
use godot::classes::geometry_instance_3d::VisibilityRangeFadeMode;
use godot::classes::mesh::PrimitiveType;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{
    ArrayMesh, Mesh, MultiMesh, MultiMeshInstance3D, Node3D, StandardMaterial3D, SurfaceTool,
};
use godot::obj::Gd;
use godot::prelude::*;
use pp_theme::{ScatterLayer, Theme};
use pp_world::Field;

use crate::assets::{Catalog, ScatterProp};
use crate::world::shadows;

use pp_world::ShadowKind;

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
    let far = spawn_scatter_multimesh(parent, prop, layer, &base_name, &xforms);
    shadows::register_batch(&far, xforms, ShadowKind::Scatter);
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
) -> Gd<MultiMeshInstance3D> {
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(&prop.mesh);
    write_multimesh_transforms(&mut multi, xforms);
    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_multimesh(&multi);
    apply_scatter_visibility(&mut node, layer);
    parent.add_child(&node);
    node
}

fn apply_scatter_visibility(node: &mut Gd<MultiMeshInstance3D>, layer: &ScatterLayer) {
    node.set_meta("pp_base_vis_m", &layer.visibility_m.to_variant());
    node.set_meta("pp_is_tree", &(layer.kind == "tree").to_variant());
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

pub(crate) fn apply_chunk_scatter_view_distance(group: &Gd<Node3D>, view_distance_m: u16) {
    let count = group.get_child_count();
    for index in 0..count {
        let Some(child) = group.get_child(index) else {
            continue;
        };
        let Ok(mut node) = child.try_cast::<MultiMeshInstance3D>() else {
            continue;
        };
        if !node.has_meta("pp_base_vis_m") {
            continue;
        }
        let base_vis = node
            .get_meta("pp_base_vis_m")
            .try_to::<f32>()
            .unwrap_or(0.0);
        let eff = base_vis.min(f32::from(view_distance_m));
        node.set_visibility_range_end(eff);
        let fade_margin = if eff > 600.0 {
            160.0
        } else {
            (eff * 0.18).clamp(40.0, 90.0)
        };
        node.set_visibility_range_end_margin(fade_margin);
        if eff > 200.0 {
            node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::SELF);
        }
    }
}

/// Local transform matching Node3D `set_position` / `set_rotation` / `set_scale`.
pub(crate) fn trs_transform(position: Vector3, rotation: Vector3, scale: Vector3) -> Transform3D {
    let basis = Basis::from_euler(EulerOrder::YXZ, rotation) * Basis::from_scale(scale);
    Transform3D::new(basis, position)
}

/// One MultiMesh child: mesh, instance transforms, name, and shadow class.
pub(crate) fn spawn_batched_multimesh(
    parent: &mut Gd<Node3D>,
    mesh: &Gd<Mesh>,
    xforms: &[Transform3D],
    name: &str,
    kind: ShadowKind,
) -> Gd<MultiMeshInstance3D> {
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(mesh);
    write_multimesh_transforms(&mut multi, xforms);
    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_multimesh(&multi);
    parent.add_child(&node);
    shadows::register_batch(&node, xforms.to_vec(), kind);
    node
}

pub(crate) fn write_multimesh_transforms(multi: &mut Gd<MultiMesh>, xforms: &[Transform3D]) {
    multi.set_instance_count(xforms.len() as i32);
    if xforms.is_empty() {
        return;
    }
    // Godot TRANSFORM_3D buffer: 12 floats per instance, row-major 3x4.
    let mut buffer = PackedFloat32Array::new();
    buffer.resize(xforms.len() * 12);
    {
        let slice = buffer.as_mut_slice();
        for (index, xform) in xforms.iter().enumerate() {
            let base = index * 12;
            for row in 0..3 {
                let basis_row = xform.basis.rows[row];
                slice[base + row * 4] = basis_row.x;
                slice[base + row * 4 + 1] = basis_row.y;
                slice[base + row * 4 + 2] = basis_row.z;
                slice[base + row * 4 + 3] = match row {
                    0 => xform.origin.x,
                    1 => xform.origin.y,
                    _ => xform.origin.z,
                };
            }
        }
    }
    multi.set_buffer(&buffer);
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
