//! Closed-course [`StreamItem`] lists for scenery and landmark selectors.

use pp_world::{
    STREAM_REACH_CROWD_M, STREAM_REACH_FULL_M, STREAM_REACH_ROAD_M, ShadowBounds, SightlineTable,
    SightlineTarget, StreamItem, StreamTarget, landmark_route_span, reach_for_size,
};

use crate::assets::Catalog;

use super::bake::{MeshData, PreparedClosedWorld, PreparedRiver, PreparedWaterKind};
use super::upload::ClosedSceneryTask;

const UNKNOWN_SIZE_M: f32 = 2.0;
const GUARD_RAIL_HEIGHT_M: f32 = 0.9;
const PRIORITY_ROAD: u8 = 0;
const PRIORITY_BRIDGE: u8 = 1;
const PRIORITY_GALLERY: u8 = 2;
const PRIORITY_GUARD_RAILS: u8 = 3;
const PRIORITY_RIVER: u8 = 4;
const PRIORITY_ARCH: u8 = 5;
const PRIORITY_CROWD: u8 = 6;
const PRIORITY_POST: u8 = 7;
const PRIORITY_FURNITURE: u8 = 8;

/// Scenery items and the upload task for each selector index.
#[derive(Clone, Debug, Default)]
pub(crate) struct SceneryStreamItems {
    pub items: Vec<StreamItem>,
    pub tasks: Vec<ClosedSceneryTask>,
}

#[must_use]
pub(crate) fn build_scenery_stream_items(prepared: &PreparedClosedWorld) -> SceneryStreamItems {
    let mut out = SceneryStreamItems::default();
    let trough = prepared.trough.is_some();
    let table = &prepared.sightlines;
    for (index, run) in prepared.road_runs.iter().enumerate() {
        let mesh = if run.far_mesh.positions.is_empty() {
            &run.mesh
        } else {
            &run.far_mesh
        };
        push_item(
            &mut out,
            ClosedSceneryTask::Road(index),
            StreamItem {
                span: ordered_span(run.travel_start_m, run.travel_end_m),
                bounds: mesh_bounds(mesh),
                reach_m: STREAM_REACH_ROAD_M,
                target: StreamTarget::None,
                priority: PRIORITY_ROAD,
                always: trough,
            },
        );
    }
    for (index, bridge) in prepared.bridges.iter().enumerate() {
        push_item(
            &mut out,
            ClosedSceneryTask::Bridge(index),
            StreamItem {
                span: ordered_span(bridge.travel_start_m, bridge.travel_end_m),
                bounds: bridge_bounds(prepared, bridge.travel_start_m, bridge.travel_end_m),
                reach_m: STREAM_REACH_FULL_M,
                target: own_or_road(table, SightlineTarget::Bridge(index)),
                priority: PRIORITY_BRIDGE,
                always: trough,
            },
        );
    }
    for (index, group) in prepared.gallery_groups.iter().enumerate() {
        let cliff = group.members.iter().any(|&piece| {
            prepared
                .galleries
                .get(piece)
                .is_some_and(|gallery| gallery.is_cliff)
        });
        let target = if cliff {
            StreamTarget::RoadSpan
        } else {
            group
                .members
                .first()
                .copied()
                .map(|piece| own_or_road(table, SightlineTarget::Gallery(piece)))
                .unwrap_or(StreamTarget::RoadSpan)
        };
        push_item(
            &mut out,
            ClosedSceneryTask::Gallery(index),
            StreamItem {
                span: ordered_span(group.start_m, group.end_m),
                bounds: gallery_group_bounds(prepared, &group.members),
                reach_m: if cliff { 0.0 } else { STREAM_REACH_FULL_M },
                target,
                priority: PRIORITY_GALLERY,
                always: trough,
            },
        );
    }
    if !prepared.trail {
        for (index, rails) in prepared.guard_rails.iter().enumerate() {
            push_item(
                &mut out,
                ClosedSceneryTask::GuardRails(index),
                StreamItem {
                    span: ordered_span(rails.travel_start_m, rails.travel_end_m),
                    bounds: mesh_bounds(&rails.mesh),
                    reach_m: 0.0,
                    target: StreamTarget::RoadSpan,
                    priority: PRIORITY_GUARD_RAILS,
                    always: trough,
                },
            );
        }
    }
    for (index, river) in prepared.rivers.iter().enumerate() {
        push_item(
            &mut out,
            ClosedSceneryTask::River(index),
            StreamItem {
                span: (0.0, prepared.course.length_m()),
                bounds: river_bounds(river),
                reach_m: STREAM_REACH_FULL_M,
                target: StreamTarget::None,
                priority: PRIORITY_RIVER,
                always: true,
            },
        );
    }
    if let Some(arch) = prepared.arch.as_ref() {
        push_item(
            &mut out,
            ClosedSceneryTask::StartArch,
            StreamItem {
                span: (0.0, 0.0),
                bounds: ShadowBounds::around(arch.origin[0], arch.origin[2], 4.0),
                reach_m: STREAM_REACH_FULL_M,
                target: own_or_road(table, SightlineTarget::Arch),
                priority: PRIORITY_ARCH,
                always: false,
            },
        );
    }
    for (index, crowd) in prepared.crowds.iter().enumerate() {
        push_item(
            &mut out,
            ClosedSceneryTask::Crowd(index),
            StreamItem {
                span: (crowd.distance_m, crowd.distance_m),
                bounds: ShadowBounds::around(crowd.origin[0], crowd.origin[2], 8.0),
                reach_m: STREAM_REACH_CROWD_M,
                target: StreamTarget::None,
                priority: PRIORITY_CROWD,
                always: false,
            },
        );
    }
    if !prepared.trail {
        for (index, group) in prepared.post_groups.iter().enumerate() {
            push_item(
                &mut out,
                ClosedSceneryTask::Post(index),
                StreamItem {
                    span: ordered_span(group.start_m, group.end_m),
                    bounds: post_group_bounds(prepared, &group.members),
                    reach_m: 0.0,
                    target: StreamTarget::RoadSpan,
                    priority: PRIORITY_POST,
                    always: false,
                },
            );
        }
        for (index, group) in prepared.furniture_groups.iter().enumerate() {
            push_item(
                &mut out,
                ClosedSceneryTask::Furniture(index),
                StreamItem {
                    span: ordered_span(group.start_m, group.end_m),
                    bounds: furniture_group_bounds(prepared, &group.members),
                    reach_m: 0.0,
                    target: StreamTarget::RoadSpan,
                    priority: PRIORITY_FURNITURE,
                    always: false,
                },
            );
        }
    }
    out
}

pub(crate) fn fill_scenery_stream_reach(
    items: &mut SceneryStreamItems,
    prepared: &PreparedClosedWorld,
    catalog: &Catalog,
) {
    for (item, task) in items.items.iter_mut().zip(items.tasks.iter()) {
        if item.reach_m > 0.0 {
            continue;
        }
        item.reach_m = match task {
            ClosedSceneryTask::GuardRails(_) => reach_for_size(GUARD_RAIL_HEIGHT_M),
            ClosedSceneryTask::Gallery(index) => {
                reach_for_size(gallery_group_size_m(prepared, catalog, *index))
            }
            ClosedSceneryTask::Post(index) => {
                reach_for_size(post_group_size_m(prepared, catalog, *index))
            }
            ClosedSceneryTask::Furniture(index) => {
                reach_for_size(furniture_group_size_m(prepared, catalog, *index))
            }
            _ => STREAM_REACH_FULL_M,
        };
    }
}

#[must_use]
pub(crate) fn build_landmark_stream_items(prepared: &PreparedClosedWorld) -> Vec<StreamItem> {
    let lap_m = prepared.course.length_m();
    let closed = prepared.course.is_closed();
    prepared
        .placed
        .iter()
        .enumerate()
        .map(|(index, site)| StreamItem {
            span: landmark_route_span(site.reveal_m, site.distance_m, lap_m, closed),
            bounds: ShadowBounds::around(site.x, site.z, site.footprint_m.max(1.0)),
            reach_m: STREAM_REACH_FULL_M,
            target: own_or_road(&prepared.sightlines, SightlineTarget::Landmark(index)),
            priority: 0,
            always: false,
        })
        .collect()
}

fn push_item(out: &mut SceneryStreamItems, task: ClosedSceneryTask, item: StreamItem) {
    out.tasks.push(task);
    out.items.push(item);
}

fn ordered_span(lo: f64, hi: f64) -> (f64, f64) {
    if lo <= hi { (lo, hi) } else { (hi, lo) }
}

fn own_or_road(table: &SightlineTable, target: SightlineTarget) -> StreamTarget {
    table
        .target_of(target)
        .map(StreamTarget::Target)
        .unwrap_or(StreamTarget::RoadSpan)
}

fn mesh_bounds(mesh: &MeshData) -> ShadowBounds {
    bounds_from_xz(mesh.positions.iter().map(|p| (p[0], p[2])))
}

fn bridge_bounds(prepared: &PreparedClosedWorld, start_m: f64, end_m: f64) -> ShadowBounds {
    let mid_m = (start_m + end_m) * 0.5;
    bounds_from_xz([start_m, mid_m, end_m].into_iter().map(|distance| {
        let pos = prepared.course.position_at(distance);
        (pos[0], pos[2])
    }))
}

fn gallery_group_bounds(prepared: &PreparedClosedWorld, members: &[usize]) -> ShadowBounds {
    bounds_from_xz(members.iter().filter_map(|&index| {
        prepared
            .galleries
            .get(index)
            .map(|piece| (piece.position[0], piece.position[2]))
    }))
}

fn post_group_bounds(prepared: &PreparedClosedWorld, members: &[usize]) -> ShadowBounds {
    bounds_from_xz(members.iter().filter_map(|&index| {
        prepared
            .posts
            .get(index)
            .map(|post| (post.position[0], post.position[2]))
    }))
}

fn furniture_group_bounds(prepared: &PreparedClosedWorld, members: &[usize]) -> ShadowBounds {
    bounds_from_xz(members.iter().filter_map(|&index| {
        prepared
            .furniture
            .get(index)
            .map(|piece| (piece.position[0], piece.position[2]))
    }))
}

fn river_bounds(river: &PreparedRiver) -> ShadowBounds {
    match &river.kind {
        PreparedWaterKind::WaterTable { bounds_xz, .. } => ShadowBounds {
            min_x: bounds_xz[0],
            min_z: bounds_xz[2],
            max_x: bounds_xz[1],
            max_z: bounds_xz[3],
        },
        PreparedWaterKind::Ribbon { centerline, .. } => {
            bounds_from_xz(centerline.iter().map(|p| (p[0], p[2])))
        }
    }
}

fn bounds_from_xz(points: impl IntoIterator<Item = (f32, f32)>) -> ShadowBounds {
    let mut min_x = f32::INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    let mut any = false;
    for (x, z) in points {
        any = true;
        min_x = min_x.min(x);
        min_z = min_z.min(z);
        max_x = max_x.max(x);
        max_z = max_z.max(z);
    }
    if any {
        ShadowBounds {
            min_x,
            min_z,
            max_x,
            max_z,
        }
    } else {
        ShadowBounds::around(0.0, 0.0, 1.0)
    }
}

fn catalog_largest_axis_m(catalog: &Catalog, prop_id: &str, scale: f32) -> f32 {
    catalog
        .manifest_aabb_size_m(prop_id)
        .map(|size| size[0].max(size[1]).max(size[2]) * scale.abs().max(0.01))
        .unwrap_or(UNKNOWN_SIZE_M)
}

fn gallery_group_size_m(prepared: &PreparedClosedWorld, catalog: &Catalog, index: usize) -> f32 {
    let Some(group) = prepared.gallery_groups.get(index) else {
        return UNKNOWN_SIZE_M;
    };
    let size = group
        .members
        .iter()
        .filter_map(|&piece| prepared.galleries.get(piece))
        .map(|piece| {
            catalog_largest_axis_m(catalog, piece.prop_id, piece.scale_y.max(piece.scale_z))
        })
        .fold(0.0_f32, f32::max);
    if group.members.is_empty() {
        UNKNOWN_SIZE_M
    } else {
        size
    }
}

fn post_group_size_m(prepared: &PreparedClosedWorld, catalog: &Catalog, index: usize) -> f32 {
    let Some(group) = prepared.post_groups.get(index) else {
        return UNKNOWN_SIZE_M;
    };
    let size = group
        .members
        .iter()
        .filter_map(|&piece| prepared.posts.get(piece))
        .map(|post| catalog_largest_axis_m(catalog, post_prop_id(post.kind), 1.0))
        .fold(0.0_f32, f32::max);
    if group.members.is_empty() {
        UNKNOWN_SIZE_M
    } else {
        size
    }
}

fn furniture_group_size_m(prepared: &PreparedClosedWorld, catalog: &Catalog, index: usize) -> f32 {
    let Some(group) = prepared.furniture_groups.get(index) else {
        return UNKNOWN_SIZE_M;
    };
    let size = group
        .members
        .iter()
        .filter_map(|&piece| prepared.furniture.get(piece))
        .map(|piece| catalog_largest_axis_m(catalog, piece.prop_id, piece.scale))
        .fold(0.0_f32, f32::max);
    if group.members.is_empty() {
        UNKNOWN_SIZE_M
    } else {
        size
    }
}

fn post_prop_id(kind: &str) -> &'static str {
    if kind == "marker" {
        "pp_milestone"
    } else {
        "pp_delineator"
    }
}
