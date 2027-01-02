//! Godot visibility ranges for props inside a spawned landmark site.
//!
//! The site itself streams at full landmark reach. Each prop or batch then
//! hides by the same size formula used for scenery. Crowds and herds hide
//! beyond [`pp_world::STREAM_REACH_CROWD_M`].

use godot::classes::{
    GeometryInstance3D, MeshInstance3D, MultiMeshInstance3D, Node, Node3D, VisualInstance3D,
};
use godot::obj::Gd;
use godot::prelude::*;
use pp_world::{STREAM_REACH_CROWD_M, STREAM_REACH_FULL_M, reach_for_size};

use crate::world::animals::PastureHerd;
use crate::world::crowds::CrowdGroup;

/// Walk `site_root` once and set visibility ranges on its geometry.
pub(crate) fn apply_site_ranges(site_root: &Gd<Node3D>) {
    walk(&site_root.clone().upcast::<Node>(), site_root, true);
}

fn walk(node: &Gd<Node>, site_root: &Gd<Node3D>, is_site_root: bool) {
    if node.clone().try_cast::<CrowdGroup>().is_ok()
        || node.clone().try_cast::<PastureHerd>().is_ok()
    {
        apply_fixed_range_to_geometry(node, site_root, STREAM_REACH_CROWD_M);
        return;
    }
    if let Ok(mesh) = node.clone().try_cast::<MeshInstance3D>() {
        if geometry_descendant_count(&mesh.clone().upcast::<Node>()) > 0 {
            apply_composed_range(&mesh.clone().upcast::<Node>(), site_root);
        } else {
            apply_mesh_range(&mesh, site_root);
        }
        return;
    }
    if let Ok(batch) = node.clone().try_cast::<MultiMeshInstance3D>() {
        apply_multimesh_range(&batch, site_root);
        return;
    }
    if node.clone().try_cast::<GeometryInstance3D>().is_ok() {
        apply_geometry_aabb_range(node, site_root);
        return;
    }
    if !is_site_root && node.get_name() != "StreetWorld" && geometry_descendant_count(node) >= 2 {
        apply_composed_range(node, site_root);
        return;
    }
    for child in node.get_children().iter_shared() {
        walk(&child, site_root, false);
    }
}

fn apply_mesh_range(node: &Gd<MeshInstance3D>, site_root: &Gd<Node3D>) {
    let Some(mesh) = node.get_mesh() else {
        return;
    };
    let dim = scaled_aabb_max_axis(
        mesh.get_aabb(),
        accumulated_xform(&node.clone().upcast::<Node3D>(), site_root),
    );
    apply_size_range(
        &mut node.clone().upcast::<GeometryInstance3D>(),
        site_root,
        dim,
    );
}

fn apply_multimesh_range(node: &Gd<MultiMeshInstance3D>, site_root: &Gd<Node3D>) {
    let Some(multi) = node.get_multimesh() else {
        return;
    };
    let Some(mesh) = multi.get_mesh() else {
        return;
    };
    if multi.get_instance_count() <= 0 {
        return;
    }
    let instance = multi.get_instance_transform(0);
    let node_xf = accumulated_xform(&node.clone().upcast::<Node3D>(), site_root);
    let combined = Transform3D::new(node_xf.basis * instance.basis, Vector3::ZERO);
    let dim = scaled_aabb_max_axis(mesh.get_aabb(), combined);
    apply_size_range(
        &mut node.clone().upcast::<GeometryInstance3D>(),
        site_root,
        dim,
    );
}

fn apply_geometry_aabb_range(node: &Gd<Node>, site_root: &Gd<Node3D>) {
    let Ok(visual) = node.clone().try_cast::<VisualInstance3D>() else {
        return;
    };
    let dim = scaled_aabb_max_axis(visual.get_aabb(), accumulated_xform_node(node, site_root));
    if let Ok(mut geometry) = node.clone().try_cast::<GeometryInstance3D>() {
        apply_size_range(&mut geometry, site_root, dim);
    }
}

fn apply_composed_range(root: &Gd<Node>, site_root: &Gd<Node3D>) {
    let Some(dim) = combined_max_axis(root, site_root) else {
        return;
    };
    let range = reach_for_size(dim);
    if range >= STREAM_REACH_FULL_M {
        return;
    }
    for mut geometry in geometry_descendants(root) {
        set_range_with_half_diagonal(&mut geometry, site_root, range);
    }
}

fn apply_fixed_range_to_geometry(root: &Gd<Node>, site_root: &Gd<Node3D>, range_m: f32) {
    for mut geometry in geometry_descendants(root) {
        set_range_with_half_diagonal(&mut geometry, site_root, range_m);
    }
}

fn apply_size_range(node: &mut Gd<GeometryInstance3D>, site_root: &Gd<Node3D>, dim_m: f32) {
    let range = reach_for_size(dim_m);
    if range >= STREAM_REACH_FULL_M {
        return;
    }
    set_range_with_half_diagonal(node, site_root, range);
}

fn set_range_with_half_diagonal(
    node: &mut Gd<GeometryInstance3D>,
    site_root: &Gd<Node3D>,
    range_m: f32,
) {
    if node.get_visibility_range_end() != 0.0 {
        return;
    }
    let end = range_m + half_diagonal_m(node, site_root);
    node.set_visibility_range_end(end);
}

fn combined_max_axis(root: &Gd<Node>, site_root: &Gd<Node3D>) -> Option<f32> {
    let mut merged: Option<Aabb> = None;
    for geometry in geometry_descendants(root) {
        let visual = geometry.clone().upcast::<VisualInstance3D>();
        let aabb = transformed_aabb(
            visual.get_aabb(),
            accumulated_xform_node(&geometry.clone().upcast::<Node>(), site_root),
        );
        merged = Some(match merged {
            Some(current) => current.merge(aabb),
            None => aabb,
        });
    }
    merged.map(|aabb| aabb.size.x.max(aabb.size.y).max(aabb.size.z))
}

fn half_diagonal_m(node: &Gd<GeometryInstance3D>, site_root: &Gd<Node3D>) -> f32 {
    let visual = node.clone().upcast::<VisualInstance3D>();
    let aabb = transformed_aabb(
        visual.get_aabb(),
        accumulated_xform_node(&node.clone().upcast::<Node>(), site_root),
    );
    0.5 * aabb.size.length()
}

fn scaled_aabb_max_axis(aabb: Aabb, xform: Transform3D) -> f32 {
    let sx = xform.basis.col_a().length();
    let sy = xform.basis.col_b().length();
    let sz = xform.basis.col_c().length();
    (aabb.size.x * sx)
        .max(aabb.size.y * sy)
        .max(aabb.size.z * sz)
}

fn transformed_aabb(aabb: Aabb, xform: Transform3D) -> Aabb {
    let mut min = Vector3::new(f32::INFINITY, f32::INFINITY, f32::INFINITY);
    let mut max = Vector3::new(f32::NEG_INFINITY, f32::NEG_INFINITY, f32::NEG_INFINITY);
    for i in 0..8 {
        let corner = Vector3::new(
            aabb.position.x + if i & 1 == 0 { 0.0 } else { aabb.size.x },
            aabb.position.y + if i & 2 == 0 { 0.0 } else { aabb.size.y },
            aabb.position.z + if i & 4 == 0 { 0.0 } else { aabb.size.z },
        );
        let world = xform * corner;
        min.x = min.x.min(world.x);
        min.y = min.y.min(world.y);
        min.z = min.z.min(world.z);
        max.x = max.x.max(world.x);
        max.y = max.y.max(world.y);
        max.z = max.z.max(world.z);
    }
    if !min.x.is_finite() {
        return Aabb::new(Vector3::ZERO, Vector3::ZERO);
    }
    Aabb::new(min, max - min)
}

fn accumulated_xform(node: &Gd<Node3D>, site_root: &Gd<Node3D>) -> Transform3D {
    accumulated_xform_node(&node.clone().upcast::<Node>(), site_root)
}

fn accumulated_xform_node(node: &Gd<Node>, site_root: &Gd<Node3D>) -> Transform3D {
    let Ok(node_3d) = node.clone().try_cast::<Node3D>() else {
        return Transform3D::IDENTITY;
    };
    let mut xform = node_3d.get_transform();
    let mut parent = node_3d.get_parent();
    let stop = site_root.instance_id();
    while let Some(step) = parent {
        if step.instance_id() == stop {
            break;
        }
        let Ok(parent_3d) = step.clone().try_cast::<Node3D>() else {
            break;
        };
        xform = parent_3d.get_transform() * xform;
        parent = parent_3d.get_parent();
    }
    xform
}

fn geometry_descendant_count(node: &Gd<Node>) -> usize {
    let mut out = Vec::new();
    collect_geometry_descendants(node, false, &mut out);
    out.len()
}

fn geometry_descendants(node: &Gd<Node>) -> Vec<Gd<GeometryInstance3D>> {
    let mut out = Vec::new();
    collect_geometry_descendants(node, true, &mut out);
    out
}

fn collect_geometry_descendants(
    node: &Gd<Node>,
    include_self: bool,
    out: &mut Vec<Gd<GeometryInstance3D>>,
) {
    if include_self && let Ok(geometry) = node.clone().try_cast::<GeometryInstance3D>() {
        out.push(geometry);
    }
    for child in node.get_children().iter_shared() {
        collect_geometry_descendants(&child, true, out);
    }
}
