//! Distant road ribbons that stay for the ride under `FarRoad`.

use std::collections::HashMap;

use godot::classes::geometry_instance_3d::VisibilityRangeFadeMode;
use godot::classes::{MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;

use crate::assets::Catalog;
use crate::mesh_util;
use crate::theme::Theme;

use super::bake::PreparedClosedWorld;
use super::shadows;
use super::upload::{ClosedSceneryLoaded, road_run_node_name};

/// Far-road slices uploaded on a closed-course ride frame.
pub(crate) const FAR_ROAD_UPLOAD_BUDGET: usize = 8;

pub(crate) fn ensure_far_road_parent(scenery_parent: &mut Gd<Node3D>) -> Gd<Node3D> {
    if let Some(existing) = scenery_parent.try_get_node_as::<Node3D>("FarRoad") {
        return existing;
    }
    let mut group = Node3D::new_alloc();
    group.set_name("FarRoad");
    scenery_parent.add_child(&group);
    group
}

pub(crate) fn apply_distant_range(node: &mut Gd<MeshInstance3D>, range_m: f32) {
    node.set_visibility_range_end(range_m);
    node.set_visibility_range_end_margin(0.0);
    node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::DISABLED);
}

pub(crate) fn hide_far_slice(loaded: &mut ClosedSceneryLoaded, index: usize) {
    if let Some(node) = loaded.far_road.get_mut(&index) {
        node.set_visible(false);
    }
}

pub(crate) fn show_far_slice(loaded: &mut ClosedSceneryLoaded, index: usize) {
    if let Some(node) = loaded.far_road.get_mut(&index) {
        node.set_visible(true);
    }
}

#[must_use]
pub(crate) fn visible_far_road_count(loaded: &ClosedSceneryLoaded) -> usize {
    loaded
        .far_road
        .values()
        .filter(|node| node.is_visible())
        .count()
}

pub(crate) fn apply_far_road_ranges(
    far_road: &mut HashMap<usize, Gd<MeshInstance3D>>,
    range_m: f32,
) {
    for node in far_road.values_mut() {
        apply_distant_range(node, range_m);
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn upload_far_road_slices(
    scenery_parent: &mut Gd<Node3D>,
    prepared: &PreparedClosedWorld,
    loaded: &mut ClosedSceneryLoaded,
    catalog: &Catalog,
    theme: &Theme,
    range_m: f32,
    cursor: &mut usize,
    budget: usize,
) {
    if *cursor >= prepared.road_runs.len() || budget == 0 {
        return;
    }
    let mut group = ensure_far_road_parent(scenery_parent);
    let mut built = 0usize;
    while *cursor < prepared.road_runs.len() && built < budget {
        let index = *cursor;
        *cursor += 1;
        let run = &prepared.road_runs[index];
        if run.far_mesh.indices.is_empty() {
            continue;
        }
        if loaded.far_road.contains_key(&index) {
            continue;
        }
        let mesh = mesh_util::upload_mesh(&run.far_mesh);
        let material = loaded
            .road_materials
            .material(run.kind, run.is_branch, catalog, theme);
        let mut node = MeshInstance3D::new_alloc();
        node.set_name(&road_run_node_name(run.kind, run.index));
        node.set_mesh(&mesh);
        node.set_surface_override_material(0, &material);
        node.set_ignore_occlusion_culling(true);
        if prepared.trail {
            node.set_position(Vector3::new(0.0, -pp_ground::ROAD_BED_CLEARANCE_M, 0.0));
        }
        shadows::apply(&mut node, pp_world::ShadowKind::Backdrop);
        apply_distant_range(&mut node, range_m);
        node.set_visible(!loaded.roads.contains(&index));
        group.add_child(&node);
        loaded.far_road.insert(index, node);
        built += 1;
    }
}
