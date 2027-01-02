//! Near-rider shadow membership for scatter, props, and figure groups.
//!
//! Spawn sites register through this module. Distances are horizontal metres.

use std::cell::RefCell;

use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{
    MeshInstance3D, MultiMesh, MultiMeshInstance3D, Node, Node3D, VisualInstance3D,
};
use godot::obj::{Gd, InstanceId};
use godot::prelude::*;
use pp_world::{
    SHADOW_RADIUS_M, SHADOW_SELECT_M, ShadowBounds, ShadowClass, ShadowKind, ShadowRefresh,
    prop_shadow_kind, shadow_class,
};

use super::scenery::write_multimesh_transforms;

const NO_SHADOW_META: &str = "pp_no_shadow";
const NEAR_SUFFIX: &str = "_near";
const AUDIT_NAME_CAP: usize = 10;

thread_local! {
    static INBOX: RefCell<Vec<Pending>> = const { RefCell::new(Vec::new()) };
}

enum Pending {
    Mesh {
        id: InstanceId,
    },
    Group {
        id: InstanceId,
        local_bounds: ShadowBounds,
    },
    Batch {
        far_id: InstanceId,
        xforms: Vec<Transform3D>,
    },
}

struct MeshEntry {
    id: InstanceId,
    bounds: ShadowBounds,
    casting: bool,
}

struct GroupEntry {
    id: InstanceId,
    local_bounds: ShadowBounds,
    bounds: ShadowBounds,
    meshes: Vec<InstanceId>,
    casting: bool,
}

struct BatchEntry {
    far_id: InstanceId,
    near_id: Option<InstanceId>,
    xforms: Vec<Transform3D>,
    world_origins: Vec<Vector3>,
    radii: Vec<f32>,
    bounds: ShadowBounds,
    near_mask: Vec<bool>,
}

/// Audit counts for [`crate::game::Game::debug_stream_stats`].
pub(crate) struct ShadowAudit {
    pub missing: i64,
    pub casting: i64,
    pub missing_names: Vec<String>,
}

/// Owns near-shadow membership for one loaded world.
pub(crate) struct NearShadowState {
    world_root: Gd<Node3D>,
    refresh: ShadowRefresh,
    last_rider: Option<Vector3>,
    meshes: Vec<MeshEntry>,
    groups: Vec<GroupEntry>,
    batches: Vec<BatchEntry>,
}

/// Apply the shadow class for `kind` to a mesh instance and queue Near nodes.
pub(crate) fn apply(node: &mut Gd<MeshInstance3D>, kind: ShadowKind) {
    let height_m = mesh_height_m(node);
    match shadow_class(kind, height_m) {
        ShadowClass::Large => {
            set_cast(node, true);
        }
        ShadowClass::Never => {
            set_cast(node, false);
            node.set_meta(NO_SHADOW_META, &true.to_variant());
        }
        ShadowClass::Near => {
            set_cast(node, false);
            INBOX.with(|inbox| {
                inbox.borrow_mut().push(Pending::Mesh {
                    id: node.instance_id(),
                });
            });
        }
    }
}

/// Apply [`prop_shadow_kind`] then [`apply`].
pub(crate) fn apply_prop(node: &mut Gd<MeshInstance3D>, asset_id: &str) {
    apply(node, prop_shadow_kind(asset_id));
}

/// Register a crowd or herd as one group with local XZ bounds.
pub(crate) fn register_group(root: &Gd<Node3D>, local_bounds: ShadowBounds) {
    set_group_cast(root, false);
    INBOX.with(|inbox| {
        inbox.borrow_mut().push(Pending::Group {
            id: root.instance_id(),
            local_bounds,
        });
    });
}

/// Register a scatter or later batched MultiMesh. Large batches cast immediately.
pub(crate) fn register_batch(
    far: &Gd<MultiMeshInstance3D>,
    xforms: Vec<Transform3D>,
    kind: ShadowKind,
) {
    let mut far = far.clone();
    let max_sy = xforms
        .iter()
        .map(|xform| xform.basis.col_b().length())
        .fold(0.0_f32, f32::max);
    let height_m = far
        .get_multimesh()
        .and_then(|multi| multi.get_mesh())
        .map(|mesh| mesh.get_aabb().size.y * max_sy)
        .unwrap_or(0.0);
    match shadow_class(kind, height_m) {
        ShadowClass::Large => {
            far.set_cast_shadows_setting(ShadowCastingSetting::ON);
        }
        ShadowClass::Never => {
            far.set_cast_shadows_setting(ShadowCastingSetting::OFF);
            far.set_meta(NO_SHADOW_META, &true.to_variant());
        }
        ShadowClass::Near => {
            far.set_cast_shadows_setting(ShadowCastingSetting::OFF);
            INBOX.with(|inbox| {
                inbox.borrow_mut().push(Pending::Batch {
                    far_id: far.instance_id(),
                    xforms,
                });
            });
        }
    }
}

impl NearShadowState {
    #[must_use]
    pub(crate) fn new(world_root: Gd<Node3D>) -> Self {
        Self {
            world_root,
            refresh: ShadowRefresh::new(),
            last_rider: None,
            meshes: Vec::new(),
            groups: Vec::new(),
            batches: Vec::new(),
        }
    }

    pub(crate) fn refresh(&mut self, rider: Vector3) {
        self.last_rider = Some(rider);
        let full = self.refresh.due(rider.x, rider.z);
        let adopted = self.adopt_inbox();
        if full {
            self.drop_dead();
            self.meshes.extend(adopted.meshes);
            self.groups.extend(adopted.groups);
            self.batches.extend(adopted.batches);
            self.refresh.mark(rider.x, rider.z);
            let meshes = std::mem::take(&mut self.meshes);
            for entry in meshes {
                self.evaluate_mesh(entry, rider);
            }
            let groups = std::mem::take(&mut self.groups);
            for entry in groups {
                self.evaluate_group(entry, rider);
            }
            let batches = std::mem::take(&mut self.batches);
            for entry in batches {
                self.evaluate_batch(entry, rider);
            }
            return;
        }
        let Some([lx, lz]) = self.refresh.last() else {
            self.meshes.extend(adopted.meshes);
            self.groups.extend(adopted.groups);
            self.batches.extend(adopted.batches);
            return;
        };
        let at = Vector3::new(lx, rider.y, lz);
        for entry in adopted.meshes {
            self.evaluate_mesh(entry, at);
        }
        for entry in adopted.groups {
            self.evaluate_group(entry, at);
        }
        for entry in adopted.batches {
            self.evaluate_batch(entry, at);
        }
    }

    #[must_use]
    pub(crate) fn audit(&self) -> ShadowAudit {
        let Some(rider) = self.last_rider else {
            return ShadowAudit {
                missing: 0,
                casting: 0,
                missing_names: Vec::new(),
            };
        };
        let mut missing = 0_i64;
        let mut casting = 0_i64;
        let mut missing_names = Vec::new();
        for batch in &self.batches {
            let Some(far) = live_multimesh(batch.far_id) else {
                continue;
            };
            let near_on = batch
                .near_id
                .and_then(live_multimesh)
                .is_some_and(|near| casts_shadows(&near.clone().upcast::<VisualInstance3D>()));
            for (index, origin) in batch.world_origins.iter().enumerate() {
                let radius = batch.radii.get(index).copied().unwrap_or(0.0);
                if !instance_within(*origin, radius, rider, SHADOW_RADIUS_M) {
                    continue;
                }
                let selected = batch.near_mask.get(index).copied().unwrap_or(false);
                if selected && near_on {
                    casting += 1;
                } else {
                    missing += 1;
                    push_name(&mut missing_names, &far.clone().upcast::<Node>());
                }
            }
        }
        if self.world_root.is_instance_valid() {
            walk_audit(
                &self.world_root.clone().upcast::<Node>(),
                rider,
                &mut missing,
                &mut casting,
                &mut missing_names,
            );
        }
        if let Some(banners) = banners_node(&self.world_root) {
            walk_audit(
                &banners.upcast::<Node>(),
                rider,
                &mut missing,
                &mut casting,
                &mut missing_names,
            );
        }
        ShadowAudit {
            missing,
            casting,
            missing_names,
        }
    }

    fn drop_dead(&mut self) {
        self.meshes.retain(|entry| mesh_live_in_tree(entry.id));
        self.groups.retain(|entry| node3d_live_in_tree(entry.id));
        self.batches
            .retain(|batch| multimesh_live_in_tree(batch.far_id));
        INBOX.with(|inbox| {
            inbox.borrow_mut().retain(Pending::keep_in_inbox);
        });
    }

    fn adopt_inbox(&mut self) -> Adopted {
        let empty = INBOX.with(|inbox| inbox.borrow().is_empty());
        if empty {
            return Adopted::default();
        }
        let world_id = self.world_root.instance_id();
        let banners_id = banners_node(&self.world_root).map(|node| node.instance_id());
        let mut adopted = Adopted::default();
        INBOX.with(|inbox| {
            let mut pending = inbox.borrow_mut();
            let mut keep = Vec::new();
            for entry in pending.drain(..) {
                if !entry.alive() || entry.queued_for_deletion() {
                    continue;
                }
                if !entry.in_tree() {
                    keep.push(entry);
                    continue;
                }
                if !entry.owned_by(world_id, banners_id) {
                    keep.push(entry);
                    continue;
                }
                match entry {
                    Pending::Mesh { id } => {
                        if let Some(node) = live_mesh(id) {
                            adopted.meshes.push(MeshEntry {
                                id,
                                bounds: world_xz_bounds(&node.clone().upcast::<VisualInstance3D>()),
                                casting: false,
                            });
                        }
                    }
                    Pending::Group { id, local_bounds } => {
                        if let Some(root) = live_node3d(id) {
                            adopted.groups.push(GroupEntry {
                                id,
                                local_bounds,
                                bounds: local_bounds_to_world(&root, local_bounds),
                                meshes: collect_mesh_ids(&root.clone().upcast::<Node>()),
                                casting: false,
                            });
                        }
                    }
                    Pending::Batch { far_id, xforms } => {
                        if let Some(far) = live_multimesh(far_id) {
                            let (world_origins, radii, bounds) =
                                batch_radii_and_bounds(&far, &xforms);
                            let near_mask = vec![false; xforms.len()];
                            adopted.batches.push(BatchEntry {
                                far_id,
                                near_id: None,
                                xforms,
                                world_origins,
                                radii,
                                bounds,
                                near_mask,
                            });
                        }
                    }
                }
            }
            *pending = keep;
        });
        adopted
    }

    fn evaluate_mesh(&mut self, mut entry: MeshEntry, rider: Vector3) {
        let Some(mut node) = live_mesh(entry.id) else {
            return;
        };
        if !node.is_inside_tree() || node.is_queued_for_deletion() {
            return;
        }
        let want = entry.bounds.within(rider.x, rider.z, SHADOW_SELECT_M);
        if want != entry.casting {
            set_cast(&mut node, want);
            entry.casting = want;
        }
        self.meshes.push(entry);
    }

    fn evaluate_group(&mut self, mut entry: GroupEntry, rider: Vector3) {
        let Some(root) = live_node3d(entry.id) else {
            return;
        };
        if !root.is_inside_tree() || root.is_queued_for_deletion() {
            return;
        }
        if entry.meshes.is_empty() {
            entry.meshes = collect_mesh_ids(&root.clone().upcast::<Node>());
        }
        let want = entry.bounds.within(rider.x, rider.z, SHADOW_SELECT_M);
        if want != entry.casting {
            for id in &entry.meshes {
                if let Some(mut mesh) = live_mesh(*id) {
                    set_cast(&mut mesh, want);
                }
            }
            entry.casting = want;
        }
        self.groups.push(entry);
    }

    fn evaluate_batch(&mut self, mut entry: BatchEntry, rider: Vector3) {
        let Some(far) = live_multimesh(entry.far_id) else {
            return;
        };
        if !far.is_inside_tree() || far.is_queued_for_deletion() {
            return;
        }
        let in_range = entry.bounds.within(rider.x, rider.z, SHADOW_SELECT_M);
        let any_near = entry.near_mask.iter().any(|near| *near);
        if !in_range && !any_near {
            self.batches.push(entry);
            return;
        }
        let mut next_mask = vec![false; entry.xforms.len()];
        if in_range {
            for (index, origin) in entry.world_origins.iter().enumerate() {
                let radius = entry.radii.get(index).copied().unwrap_or(0.0);
                next_mask[index] = instance_within(*origin, radius, rider, SHADOW_SELECT_M);
            }
        }
        if next_mask == entry.near_mask
            && (next_mask.iter().all(|near| !*near)
                || entry.near_id.and_then(live_multimesh).is_some())
        {
            self.batches.push(entry);
            return;
        }
        let mut near_xforms = Vec::new();
        let mut far_xforms = Vec::new();
        for (index, xform) in entry.xforms.iter().enumerate() {
            if next_mask[index] {
                near_xforms.push(*xform);
            } else {
                far_xforms.push(*xform);
            }
        }
        if near_xforms.is_empty() {
            if let Some(mut near) = entry.near_id.and_then(live_multimesh) {
                near.queue_free();
            }
            entry.near_id = None;
            if let Some(mut multi) = far.get_multimesh() {
                write_multimesh_transforms(&mut multi, &entry.xforms);
            }
        } else {
            let near = ensure_near_multimesh(&far, entry.near_id);
            if let Some(mut multi) = near.get_multimesh() {
                write_multimesh_transforms(&mut multi, &near_xforms);
            }
            if let Some(mut multi) = far.get_multimesh() {
                write_multimesh_transforms(&mut multi, &far_xforms);
            }
            entry.near_id = Some(near.instance_id());
        }
        entry.near_mask = next_mask;
        self.batches.push(entry);
    }
}

impl Drop for NearShadowState {
    fn drop(&mut self) {
        let banners_id = banners_node(&self.world_root).map(|node| node.instance_id());
        let Some(banners_id) = banners_id else {
            return;
        };
        let _ = INBOX.try_with(|inbox| {
            let mut pending = inbox.borrow_mut();
            for entry in self.meshes.drain(..) {
                if let Some(mut node) = live_mesh(entry.id)
                    && node_under_id(&node.clone().upcast::<Node>(), banners_id)
                {
                    set_cast(&mut node, false);
                    pending.push(Pending::Mesh { id: entry.id });
                }
            }
            for entry in self.groups.drain(..) {
                if let Some(root) = live_node3d(entry.id)
                    && node_under_id(&root.clone().upcast::<Node>(), banners_id)
                {
                    set_group_cast(&root, false);
                    pending.push(Pending::Group {
                        id: entry.id,
                        local_bounds: entry.local_bounds,
                    });
                }
            }
        });
    }
}

#[derive(Default)]
struct Adopted {
    meshes: Vec<MeshEntry>,
    groups: Vec<GroupEntry>,
    batches: Vec<BatchEntry>,
}

impl Pending {
    fn alive(&self) -> bool {
        match self {
            Self::Mesh { id } => mesh_alive(*id),
            Self::Group { id, .. } => node3d_alive(*id),
            Self::Batch { far_id, .. } => live_multimesh(*far_id).is_some(),
        }
    }

    fn queued_for_deletion(&self) -> bool {
        match self {
            Self::Mesh { id } => live_mesh(*id).is_some_and(|node| node.is_queued_for_deletion()),
            Self::Group { id, .. } => {
                live_node3d(*id).is_some_and(|node| node.is_queued_for_deletion())
            }
            Self::Batch { far_id, .. } => {
                live_multimesh(*far_id).is_some_and(|node| node.is_queued_for_deletion())
            }
        }
    }

    fn keep_in_inbox(&self) -> bool {
        self.alive() && !self.queued_for_deletion()
    }

    fn in_tree(&self) -> bool {
        match self {
            Self::Mesh { id } => live_mesh(*id).is_some_and(|node| node.is_inside_tree()),
            Self::Group { id, .. } => live_node3d(*id).is_some_and(|node| node.is_inside_tree()),
            Self::Batch { far_id, .. } => {
                live_multimesh(*far_id).is_some_and(|node| node.is_inside_tree())
            }
        }
    }

    fn owned_by(&self, world_id: InstanceId, banners_id: Option<InstanceId>) -> bool {
        let node = match self {
            Self::Mesh { id } => live_mesh(*id).map(|node| node.upcast::<Node>()),
            Self::Group { id, .. } => live_node3d(*id).map(|node| node.upcast::<Node>()),
            Self::Batch { far_id, .. } => live_multimesh(*far_id).map(|node| node.upcast::<Node>()),
        };
        let Some(node) = node else {
            return false;
        };
        node_under_id(&node, world_id) || banners_id.is_some_and(|id| node_under_id(&node, id))
    }
}

fn mesh_height_m(node: &Gd<MeshInstance3D>) -> f32 {
    let Some(mesh) = node.get_mesh() else {
        return 0.0;
    };
    mesh.get_aabb().size.y * node.get_scale().y.abs()
}

fn set_cast(node: &mut Gd<MeshInstance3D>, on: bool) {
    let setting = if on {
        ShadowCastingSetting::ON
    } else {
        ShadowCastingSetting::OFF
    };
    if node.get_cast_shadows_setting() != setting {
        node.set_cast_shadows_setting(setting);
    }
}

fn set_group_cast(root: &Gd<Node3D>, on: bool) {
    for id in collect_mesh_ids(&root.clone().upcast::<Node>()) {
        if let Some(mut mesh) = live_mesh(id) {
            set_cast(&mut mesh, on);
        }
    }
}

fn collect_mesh_ids(node: &Gd<Node>) -> Vec<InstanceId> {
    let mut ids = Vec::new();
    collect_mesh_ids_into(node, &mut ids);
    ids
}

fn collect_mesh_ids_into(node: &Gd<Node>, ids: &mut Vec<InstanceId>) {
    if node.clone().try_cast::<MeshInstance3D>().is_ok() {
        ids.push(node.instance_id());
    }
    for child in node.get_children().iter_shared() {
        collect_mesh_ids_into(&child, ids);
    }
}

fn world_xz_bounds(node: &Gd<VisualInstance3D>) -> ShadowBounds {
    let aabb = node.get_aabb();
    let xf = node.get_global_transform();
    let mut min_x = f32::INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    for i in 0..8 {
        let corner = Vector3::new(
            aabb.position.x + if i & 1 == 0 { 0.0 } else { aabb.size.x },
            aabb.position.y + if i & 2 == 0 { 0.0 } else { aabb.size.y },
            aabb.position.z + if i & 4 == 0 { 0.0 } else { aabb.size.z },
        );
        let world = xf * corner;
        min_x = min_x.min(world.x);
        min_z = min_z.min(world.z);
        max_x = max_x.max(world.x);
        max_z = max_z.max(world.z);
    }
    if !min_x.is_finite() {
        let origin = xf.origin;
        return ShadowBounds::around(origin.x, origin.z, 0.0);
    }
    ShadowBounds {
        min_x,
        min_z,
        max_x,
        max_z,
    }
}

fn local_bounds_to_world(root: &Gd<Node3D>, local: ShadowBounds) -> ShadowBounds {
    let xf = root.get_global_transform();
    let corners = [
        Vector3::new(local.min_x, 0.0, local.min_z),
        Vector3::new(local.min_x, 0.0, local.max_z),
        Vector3::new(local.max_x, 0.0, local.min_z),
        Vector3::new(local.max_x, 0.0, local.max_z),
    ];
    let mut min_x = f32::INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    for corner in corners {
        let world = xf * corner;
        min_x = min_x.min(world.x);
        min_z = min_z.min(world.z);
        max_x = max_x.max(world.x);
        max_z = max_z.max(world.z);
    }
    ShadowBounds {
        min_x,
        min_z,
        max_x,
        max_z,
    }
}

fn batch_radii_and_bounds(
    far: &Gd<MultiMeshInstance3D>,
    xforms: &[Transform3D],
) -> (Vec<Vector3>, Vec<f32>, ShadowBounds) {
    let (half_x, half_z) = far
        .get_multimesh()
        .and_then(|multi| multi.get_mesh())
        .map(|mesh| {
            let size = mesh.get_aabb().size;
            (size.x * 0.5, size.z * 0.5)
        })
        .unwrap_or((0.0, 0.0));
    let mut world_origins = Vec::with_capacity(xforms.len());
    let mut radii = Vec::with_capacity(xforms.len());
    let mut bounds = ShadowBounds {
        min_x: f32::INFINITY,
        min_z: f32::INFINITY,
        max_x: f32::NEG_INFINITY,
        max_z: f32::NEG_INFINITY,
    };
    let far_xf = if far.is_inside_tree() {
        far.get_global_transform()
    } else {
        Transform3D::IDENTITY
    };
    for xform in xforms {
        let sx = xform.basis.col_a().length();
        let sz = xform.basis.col_c().length();
        let radius = (half_x * sx).hypot(half_z * sz);
        radii.push(radius);
        let world = far_xf * xform.origin;
        world_origins.push(world);
        bounds.min_x = bounds.min_x.min(world.x - radius);
        bounds.min_z = bounds.min_z.min(world.z - radius);
        bounds.max_x = bounds.max_x.max(world.x + radius);
        bounds.max_z = bounds.max_z.max(world.z + radius);
    }
    if !bounds.min_x.is_finite() {
        bounds = ShadowBounds::around(0.0, 0.0, 0.0);
    }
    (world_origins, radii, bounds)
}

fn instance_within(origin: Vector3, radius: f32, rider: Vector3, limit_m: f32) -> bool {
    let dx = origin.x - rider.x;
    let dz = origin.z - rider.z;
    let dist = (dx * dx + dz * dz).sqrt() - radius;
    dist <= limit_m
}

fn ensure_near_multimesh(
    far: &Gd<MultiMeshInstance3D>,
    near_id: Option<InstanceId>,
) -> Gd<MultiMeshInstance3D> {
    if let Some(near) = near_id.and_then(live_multimesh) {
        return near;
    }
    let mut parent = far
        .get_parent()
        .and_then(|node| node.try_cast::<Node3D>().ok())
        .expect("scatter parent");
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    if let Some(far_multi) = far.get_multimesh()
        && let Some(mesh) = far_multi.get_mesh()
    {
        multi.set_mesh(&mesh);
    }
    write_multimesh_transforms(&mut multi, &[]);
    let mut near = MultiMeshInstance3D::new_alloc();
    near.set_name(&format!("{}{NEAR_SUFFIX}", far.get_name()));
    near.set_multimesh(&multi);
    near.set_cast_shadows_setting(ShadowCastingSetting::ON);
    near.set_transform(far.get_transform());
    if let Some(material) = far.get_material_override() {
        near.set_material_override(&material);
    }
    near.set_ignore_occlusion_culling(far.is_ignoring_occlusion_culling());
    copy_scatter_view(&mut near, far);
    parent.add_child(&near);
    near
}

fn copy_scatter_view(near: &mut Gd<MultiMeshInstance3D>, far: &Gd<MultiMeshInstance3D>) {
    near.set_visibility_range_end(far.get_visibility_range_end());
    near.set_visibility_range_end_margin(far.get_visibility_range_end_margin());
    near.set_visibility_range_begin(far.get_visibility_range_begin());
    near.set_visibility_range_begin_margin(far.get_visibility_range_begin_margin());
    near.set_visibility_range_fade_mode(far.get_visibility_range_fade_mode());
    if far.has_meta("pp_base_vis_m") {
        near.set_meta("pp_base_vis_m", &far.get_meta("pp_base_vis_m"));
    }
    if far.has_meta("pp_is_tree") {
        near.set_meta("pp_is_tree", &far.get_meta("pp_is_tree"));
    }
}

fn walk_audit(
    node: &Gd<Node>,
    rider: Vector3,
    missing: &mut i64,
    casting: &mut i64,
    missing_names: &mut Vec<String>,
) {
    let name = node.get_name().to_string();
    if name == "Trough" || name == "Atmosphere" {
        return;
    }
    if node.has_meta(NO_SHADOW_META) {
        return;
    }
    if let Ok(mesh) = node.clone().try_cast::<MeshInstance3D>() {
        let bounds = world_xz_bounds(&mesh.clone().upcast::<VisualInstance3D>());
        if bounds.within(rider.x, rider.z, SHADOW_RADIUS_M) {
            if casts_shadows(&mesh.upcast::<VisualInstance3D>()) {
                *casting += 1;
            } else {
                *missing += 1;
                push_name(missing_names, node);
            }
        }
    }
    for child in node.get_children().iter_shared() {
        walk_audit(&child, rider, missing, casting, missing_names);
    }
}

fn casts_shadows(node: &Gd<VisualInstance3D>) -> bool {
    node.clone()
        .try_cast::<MeshInstance3D>()
        .map(|mesh| mesh.get_cast_shadows_setting() != ShadowCastingSetting::OFF)
        .or_else(|_| {
            node.clone()
                .try_cast::<MultiMeshInstance3D>()
                .map(|mesh| mesh.get_cast_shadows_setting() != ShadowCastingSetting::OFF)
        })
        .unwrap_or(false)
}

fn push_name(names: &mut Vec<String>, node: &Gd<Node>) {
    if names.len() >= AUDIT_NAME_CAP {
        return;
    }
    names.push(node.get_path().to_string());
}

fn banners_node(world_root: &Gd<Node3D>) -> Option<Gd<Node3D>> {
    if !world_root.is_instance_valid() {
        return None;
    }
    world_root
        .get_parent()
        .and_then(|parent| parent.try_get_node_as::<Node3D>("Banners"))
}

fn node_under_id(node: &Gd<Node>, ancestor_id: InstanceId) -> bool {
    let mut current = Some(node.clone());
    while let Some(step) = current {
        if step.instance_id() == ancestor_id {
            return true;
        }
        current = step.get_parent();
    }
    false
}

fn live_mesh(id: InstanceId) -> Option<Gd<MeshInstance3D>> {
    Gd::<MeshInstance3D>::try_from_instance_id(id)
        .ok()
        .filter(|node| node.is_instance_valid())
}

fn live_multimesh(id: InstanceId) -> Option<Gd<MultiMeshInstance3D>> {
    Gd::<MultiMeshInstance3D>::try_from_instance_id(id)
        .ok()
        .filter(|node| node.is_instance_valid())
}

fn live_node3d(id: InstanceId) -> Option<Gd<Node3D>> {
    Gd::<Node3D>::try_from_instance_id(id)
        .ok()
        .filter(|node| node.is_instance_valid())
}

fn mesh_alive(id: InstanceId) -> bool {
    live_mesh(id).is_some()
}

fn node3d_alive(id: InstanceId) -> bool {
    live_node3d(id).is_some()
}

fn mesh_live_in_tree(id: InstanceId) -> bool {
    live_mesh(id).is_some_and(|node| node.is_inside_tree() && !node.is_queued_for_deletion())
}

fn node3d_live_in_tree(id: InstanceId) -> bool {
    live_node3d(id).is_some_and(|node| node.is_inside_tree() && !node.is_queued_for_deletion())
}

fn multimesh_live_in_tree(id: InstanceId) -> bool {
    live_multimesh(id).is_some_and(|node| node.is_inside_tree() && !node.is_queued_for_deletion())
}
