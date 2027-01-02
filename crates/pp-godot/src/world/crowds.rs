//! Animated cheering roadside fan crowds driven by [`pp_world::Crowd`].

use godot::classes::animation_mixer::AnimationCallbackModeProcess;
use godot::classes::{AnimationPlayer, Node, Node3D, PackedScene, Skeleton3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_world::{Crowd, CrowdClimate, FanClip, FanPlacement, FanPose, FanVariant, PavingSurfaces};
use pp_world_mesh::scenery::{CrowdRng, FAN_SOLE_SINK_M, PreparedCrowd, make_fan_placement};

use super::terrain::drawn_terrain_y;

use crate::assets::Catalog;

/// Maximum camera distance (metres) at which a crowd group ticks its animation.
const CROWD_TICK_DISTANCE_M: f32 = 165.0;

/// Maximum group-local distance (metres) for rider excitement and head tracking.
const RIDER_AWARENESS_DISTANCE_M: f32 = 65.0;

const CLIP_BLEND_S: f64 = 0.35;

/// Cached skinned glTF scenes for all [`FanVariant`] archetypes.
#[derive(Clone, Debug)]
pub(crate) struct FanMeshSet {
    scenes: [Option<Gd<PackedScene>>; FanVariant::ALL.len()],
}

impl FanMeshSet {
    /// Load every fan variant once from `catalog`.
    pub(crate) fn from_catalog(catalog: &Catalog) -> Self {
        Self {
            scenes: FanVariant::ALL.map(|v| catalog.skinned_scene(v.manifest_id())),
        }
    }

    /// Borrow the loaded scene for `variant`, if available.
    pub(crate) fn get(&self, variant: FanVariant) -> Option<&Gd<PackedScene>> {
        self.scenes[variant_index(variant)].as_ref()
    }
}

const fn variant_index(variant: FanVariant) -> usize {
    match variant {
        FanVariant::Alpine => 0,
        FanVariant::Jersey => 1,
        FanVariant::Hiker => 2,
        FanVariant::Winter => 3,
        FanVariant::Casual => 4,
        FanVariant::Photographer => 5,
        FanVariant::Villager => 6,
        FanVariant::Kid => 7,
        FanVariant::CyclistOffbike => 8,
        FanVariant::Tourist => 9,
        FanVariant::Nordic => 10,
        FanVariant::DesertLocal => 11,
        FanVariant::SummerDress => 12,
        FanVariant::SummerRunner => 13,
        FanVariant::CheerA => 14,
    }
}

struct FanActor {
    pose_index: usize,
    root: Gd<Node3D>,
    skeleton: Gd<Skeleton3D>,
    head_bone: i32,
    torso_bone: i32,
    player: Gd<AnimationPlayer>,
    current_clip: FanClip,
}

/// One animated cluster of roadside cheering fans.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct CrowdGroup {
    base: Base<Node3D>,
    crowd: Option<Crowd>,
    actors: Vec<FanActor>,
    lod_accum_s: f32,
}

#[godot_api]
impl INode3D for CrowdGroup {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            crowd: None,
            actors: Vec::new(),
            lod_accum_s: 0.0,
        }
    }

    fn process(&mut self, delta: f64) {
        if self.crowd.is_none() || self.actors.is_empty() {
            return;
        }
        let Some(cam_pos) = self
            .base()
            .get_viewport()
            .and_then(|v| v.get_camera_3d())
            .map(|c| c.get_global_position())
        else {
            return;
        };
        let dist_sq = cam_pos.distance_squared_to(self.base().get_global_position());
        if dist_sq > CROWD_TICK_DISTANCE_M * CROWD_TICK_DISTANCE_M {
            return;
        }
        let mut step_dt = if delta.is_finite() { delta as f32 } else { 0.0 };
        if step_dt.is_finite() {
            step_dt = step_dt.clamp(0.0, 0.25);
        } else {
            step_dt = 0.0;
        }
        if step_dt <= 0.0 {
            return;
        }
        let awareness_sq = RIDER_AWARENESS_DISTANCE_M * RIDER_AWARENESS_DISTANCE_M;
        let step_dt = if dist_sq > awareness_sq {
            self.lod_accum_s += step_dt;
            if self.lod_accum_s < 0.05 {
                return;
            }
            std::mem::take(&mut self.lod_accum_s)
        } else {
            step_dt + std::mem::take(&mut self.lod_accum_s)
        };
        let local_cam = self.base().to_local(cam_pos);
        let rider_local = (local_cam.x * local_cam.x + local_cam.z * local_cam.z
            <= RIDER_AWARENESS_DISTANCE_M * RIDER_AWARENESS_DISTANCE_M)
            .then_some((local_cam.x, local_cam.z));
        if let Some(crowd) = self.crowd.as_mut() {
            crowd.tick(step_dt, rider_local);
            apply_fan_poses(&mut self.actors, crowd.poses(), step_dt);
        }
    }
}

fn yaw_about_y(rad: f32) -> Quaternion {
    Quaternion::from_euler(Vector3::new(0.0, rad, 0.0))
}

fn apply_bone_tracking_yaws(actor: &mut FanActor, pose: &FanPose) {
    if actor.torso_bone >= 0 {
        let bone = actor.torso_bone;
        let rot = actor.skeleton.get_bone_pose_rotation(bone);
        actor
            .skeleton
            .set_bone_pose_rotation(bone, yaw_about_y(pose.torso_yaw_rad) * rot);
    }
    if actor.head_bone >= 0 {
        let bone = actor.head_bone;
        let head_yaw = pose.head_yaw_rad - pose.torso_yaw_rad;
        let rot = actor.skeleton.get_bone_pose_rotation(bone);
        actor
            .skeleton
            .set_bone_pose_rotation(bone, yaw_about_y(head_yaw) * rot);
    }
}

fn clip_length_s(player: &Gd<AnimationPlayer>, clip: FanClip) -> f64 {
    crate::assets::fan_animation_length(player, clip.clip_name()).unwrap_or(match clip {
        FanClip::Idle => 4.0,
        FanClip::Wave => 2.0,
        FanClip::Cheer => 1.5,
    })
}

fn start_fan_clip(player: &mut Gd<AnimationPlayer>, clip: FanClip, phase: f32) {
    let name = clip.clip_name();
    player
        .play_ex()
        .name(name)
        .custom_blend(CLIP_BLEND_S)
        .done();
    let length = clip_length_s(player, clip);
    let seek_t = (phase as f64).clamp(0.0, 1.0) * length;
    player.seek_ex(seek_t).update(true).done();
    player.advance(0.0);
}

fn compose_transform_to_ancestor(node: &Gd<Node3D>, stop: &Gd<Node3D>) -> Transform3D {
    let mut xform = node.get_transform();
    let mut parent = node.get_parent();
    while let Some(p) = parent {
        let Ok(parent_3d) = p.clone().try_cast::<Node3D>() else {
            break;
        };
        if parent_3d == *stop {
            break;
        }
        xform = parent_3d.get_transform() * xform;
        parent = parent_3d.get_parent();
    }
    xform
}

fn yaw_from_basis(basis: &Basis) -> f32 {
    let col = basis.col_c();
    col.x.atan2(col.z)
}

/// Re-seat every [`CrowdGroup`] under `scope`, using `ancestor` as the world root.
pub(crate) fn seat_crowd_groups_under(
    scope: &mut Gd<Node3D>,
    paving: &PavingSurfaces,
    ancestor: &Gd<Node3D>,
) {
    for child in scope.get_children().iter_shared() {
        let Ok(child_3d) = child.try_cast::<Node3D>() else {
            continue;
        };
        if let Ok(mut group) = child_3d.clone().try_cast::<CrowdGroup>() {
            let group_node: Gd<Node3D> = group.clone().upcast();
            let xform = compose_transform_to_ancestor(&group_node, ancestor);
            let origin = xform.origin;
            let yaw = yaw_from_basis(&xform.basis);
            let origin_xyz = [origin.x, origin.y, origin.z];
            let poses = {
                let mut bound = group.bind_mut();
                let Some(crowd) = bound.crowd.as_mut() else {
                    continue;
                };
                if !crowd.seat_on_paving(paving, origin_xyz, yaw) {
                    continue;
                }
                crowd.poses().to_vec()
            };
            let mut bound = group.bind_mut();
            apply_fan_poses(&mut bound.actors, &poses, 0.0);
        } else {
            let mut nested = child_3d;
            seat_crowd_groups_under(&mut nested, paving, ancestor);
        }
    }
}

fn apply_fan_poses(actors: &mut [FanActor], poses: &[FanPose], dt_s: f32) {
    for actor in actors {
        let Some(pose) = poses.get(actor.pose_index) else {
            continue;
        };
        actor
            .root
            .set_position(Vector3::new(pose.x, pose.y, pose.z));
        actor.root.set_basis(Basis::from_euler(
            EulerOrder::YXZ,
            Vector3::new(0.0, pose.yaw_rad, 0.0),
        ));
        actor.root.set_scale(Vector3::splat(pose.scale));

        if pose.clip != actor.current_clip {
            start_fan_clip(&mut actor.player, pose.clip, pose.phase);
            actor.current_clip = pose.clip;
        }

        let advance = (dt_s * pose.tempo).max(0.0) as f64;
        if advance > 0.0 {
            actor.player.advance(advance);
        }
        apply_bone_tracking_yaws(actor, pose);
    }
}

fn bind_fan_actor(
    pose_index: usize,
    mut fan_root: Gd<Node3D>,
    instance: Gd<Node>,
    initial_pose: &FanPose,
) -> Option<FanActor> {
    let Some(skel_node) = find_skeleton(&instance) else {
        instance.free();
        return None;
    };
    let Ok(skeleton) = skel_node.try_cast::<Skeleton3D>() else {
        instance.free();
        return None;
    };
    let Some(player_node) = find_animation_player(&instance) else {
        instance.free();
        return None;
    };
    let Ok(mut player) = player_node.try_cast::<AnimationPlayer>() else {
        instance.free();
        return None;
    };
    let head_bone = skeleton.find_bone("Head");
    let torso_bone = skeleton.find_bone("Torso");
    fan_root.add_child(&instance);
    player.set_callback_mode_process(AnimationCallbackModeProcess::MANUAL);
    let current_clip = initial_pose.clip;
    start_fan_clip(&mut player, current_clip, initial_pose.phase);
    Some(FanActor {
        pose_index,
        root: fan_root,
        skeleton,
        head_bone,
        torso_bone,
        player,
        current_clip,
    })
}

pub(super) fn find_skeleton(node: &Gd<Node>) -> Option<Gd<Node>> {
    if node.clone().try_cast::<Skeleton3D>().is_ok() {
        return Some(node.clone());
    }
    for child in node.get_children().iter_shared() {
        if let Some(found) = find_skeleton(&child) {
            return Some(found);
        }
    }
    None
}

fn find_animation_player(node: &Gd<Node>) -> Option<Gd<Node>> {
    if node.clone().try_cast::<AnimationPlayer>().is_ok() {
        return Some(node.clone());
    }
    for child in node.get_children().iter_shared() {
        if let Some(found) = find_animation_player(&child) {
            return Some(found);
        }
    }
    None
}

pub(crate) fn spawn_crowd_group(
    parent: &mut Gd<Node3D>,
    name: &str,
    origin: Vector3,
    seed: u64,
    placements: Vec<FanPlacement>,
    meshes: &FanMeshSet,
) -> usize {
    let crowd = Crowd::new(seed, placements);
    if crowd.is_empty() {
        return 0;
    }

    let mut group = CrowdGroup::new_alloc();
    group.set_name(name);
    group.set_position(origin);

    let mut actors = Vec::with_capacity(crowd.len());
    for (idx, pose) in crowd.poses().iter().enumerate() {
        let Some(packed) = meshes.get(pose.variant) else {
            continue;
        };
        let Some(instance) = packed.instantiate() else {
            continue;
        };
        let mut fan_root = Node3D::new_alloc();
        fan_root.set_name(&format!("Fan_{idx}"));
        group.add_child(&fan_root);
        match bind_fan_actor(idx, fan_root.clone(), instance, pose) {
            Some(actor) => actors.push(actor),
            None => fan_root.free(),
        }
    }

    if actors.is_empty() {
        group.free();
        return 0;
    }

    let count = actors.len();
    apply_fan_poses(&mut actors, crowd.poses(), 0.0);
    {
        let mut bound = group.bind_mut();
        bound.crowd = Some(crowd);
        bound.actors = actors;
    }
    parent.add_child(&group);
    let mut local_bounds = pp_world::ShadowBounds {
        min_x: f32::INFINITY,
        min_z: f32::INFINITY,
        max_x: f32::NEG_INFINITY,
        max_z: f32::NEG_INFINITY,
    };
    for pose in crowd_placements_for_bounds(&group) {
        local_bounds.min_x = local_bounds.min_x.min(pose.0);
        local_bounds.min_z = local_bounds.min_z.min(pose.1);
        local_bounds.max_x = local_bounds.max_x.max(pose.0);
        local_bounds.max_z = local_bounds.max_z.max(pose.1);
    }
    if local_bounds.min_x.is_finite() {
        local_bounds.min_x -= 1.5;
        local_bounds.min_z -= 1.5;
        local_bounds.max_x += 1.5;
        local_bounds.max_z += 1.5;
        crate::world::shadows::register_group(&group.clone().upcast::<Node3D>(), local_bounds);
    }
    count
}

fn crowd_placements_for_bounds(group: &Gd<CrowdGroup>) -> Vec<(f32, f32)> {
    group
        .bind()
        .crowd
        .as_ref()
        .map(|crowd| crowd.poses().iter().map(|pose| (pose.x, pose.z)).collect())
        .unwrap_or_default()
}

fn ensure_crowds_parent(scenery_parent: &mut Gd<Node3D>) -> Gd<Node3D> {
    if let Some(node) = scenery_parent.try_get_node_as::<Node3D>("Crowds") {
        return node;
    }
    let mut root = Node3D::new_alloc();
    root.set_name("Crowds");
    scenery_parent.add_child(&root);
    root
}

/// Spawn one baked [`PreparedCrowd`] under the permanent `Crowds` parent.
pub(crate) fn spawn_prepared_crowd(
    scenery_parent: &mut Gd<Node3D>,
    prepared: &PreparedCrowd,
    meshes: &FanMeshSet,
) -> bool {
    if prepared.fans.is_empty() {
        return false;
    }
    let mut crowds = ensure_crowds_parent(scenery_parent);
    spawn_crowd_group(
        &mut crowds,
        &prepared.name,
        Vector3::new(prepared.origin[0], prepared.origin[1], prepared.origin[2]),
        prepared.seed,
        prepared.fans.clone(),
        meshes,
    ) > 0
}

/// Spawn cheerful villagers along a village landmark's central lane beside the fountain.
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_village_crowd(
    parent: &mut Gd<Node3D>,
    field: &pp_world::Field,
    ground_plan: &pp_world::GroundPlan,
    trail: bool,
    site: &pp_world::PlacedLandmark,
    catalog: &Catalog,
    climate: CrowdClimate,
    seed: u64,
) {
    const SPOTS: [(f32, f32); 5] = [
        (-3.6, -5.0),
        (3.8, -2.5),
        (-3.8, 9.5),
        (3.6, 11.5),
        (-3.5, 1.5),
    ];

    let meshes = FanMeshSet::from_catalog(catalog);
    let mut rng = CrowdRng::new(seed ^ 0x5649_4C4C_4147_4501);
    let mut placements = Vec::with_capacity(SPOTS.len());

    for &(lx, lz) in &SPOTS {
        let (wx, wz) = super::landmarks::child_world_xz(site, lx, lz);
        if !super::landmarks::child_clears_road(field, wx, wz, 0.8) {
            continue;
        }
        let ground_y = drawn_terrain_y(field, ground_plan, wx, wz, trail);
        if !pp_world::fan_spot_is_dry(field, wx, wz, ground_y) {
            continue;
        }
        let ly = ground_y - FAN_SOLE_SINK_M - site.ground_y;
        let target_z = lz * 0.5 + 2.0;
        let dx = -lx;
        let dz = target_z - lz;
        let yaw = (-dx).atan2(-dz) + rng.range_f32(-0.24, 0.24);
        placements.push(make_fan_placement(lx, ly, lz, yaw, climate, &mut rng));
    }

    spawn_crowd_group(
        parent,
        "VillageCrowd",
        Vector3::ZERO,
        seed,
        placements,
        &meshes,
    );
}

/// Spectators from a resolved `street` kit op, in site-local space on paving tops.
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_street_crowd(
    parent: &mut Gd<Node3D>,
    site: &pp_world::PlacedLandmark,
    catalog: &Catalog,
    climate: CrowdClimate,
    seed: u64,
    fans: &[pp_world::street::ResolvedStreetFan],
) {
    if fans.is_empty() {
        return;
    }
    let meshes = FanMeshSet::from_catalog(catalog);
    let mut rng = CrowdRng::new(seed ^ 0x5354_5245_4554_0001);
    let mut placements = Vec::with_capacity(fans.len());
    for fan in fans {
        let [wx, wy, wz] = fan.position;
        let (lx, lz) = super::landmarks::world_to_site_local_xz(site, wx, wz);
        let ly = wy - site.ground_y;
        let yaw = fan.yaw - site.yaw + rng.range_f32(-0.24, 0.24);
        placements.push(make_fan_placement(lx, ly, lz, yaw, climate, &mut rng));
    }
    spawn_crowd_group(
        parent,
        "StreetCrowd",
        Vector3::ZERO,
        seed,
        placements,
        &meshes,
    );
}

/// Spawn four cheering spectators flanking a segment finish gantry in arch-local space.
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_finish_arch_crowd(
    parent: &mut Gd<Node3D>,
    field: &pp_world::Field,
    ground_plan: &pp_world::GroundPlan,
    trail: bool,
    arch_origin: Vector3,
    arch_right: Vector3,
    arch_forward: Vector3,
    meshes: &FanMeshSet,
    climate: CrowdClimate,
    seed: u64,
) {
    const SPOTS: [(f32, f32); 4] = [(-5.2, -1.5), (-5.9, 1.6), (5.2, -1.4), (5.9, 1.7)];

    let mut rng = CrowdRng::new(seed ^ 0x4649_4E49_5348_0001);
    let mut placements = Vec::with_capacity(SPOTS.len());

    for &(lx, lz) in &SPOTS {
        let wx = arch_origin.x + arch_right.x * lx - arch_forward.x * lz;
        let wz = arch_origin.z + arch_right.z * lx - arch_forward.z * lz;
        let ground_y = drawn_terrain_y(field, ground_plan, wx, wz, trail);
        if !pp_world::fan_spot_is_dry(field, wx, wz, ground_y) {
            continue;
        }
        let world_y = ground_y - FAN_SOLE_SINK_M;
        let ly = world_y - arch_origin.y;
        let dx = -lx;
        let dz = -lz;
        let yaw = (-dx).atan2(-dz) + rng.range_f32(-0.18, 0.18);
        placements.push(make_fan_placement(lx, ly, lz, yaw, climate, &mut rng));
    }

    spawn_crowd_group(
        parent,
        "FinishCrowd",
        Vector3::ZERO,
        seed,
        placements,
        meshes,
    );
}
