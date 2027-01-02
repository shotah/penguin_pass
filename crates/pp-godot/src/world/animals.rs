//! Animated four-legged pasture animals driven by [`pp_world::Herd`].

use godot::classes::{INode3D, Node3D, Skeleton3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_world::{
    ANIMAL_BONES, AnimalPose, AnimalSpecies, GroundPlan, HeightPatch, Herd, PastureBounds,
    PlacedLandmark,
};

use super::crowds::find_skeleton;
use super::terrain::{Field, drawn_terrain_y};
use crate::assets::Catalog;

/// Maximum camera distance (metres) at which a herd ticks its animation.
const HERD_TICK_DISTANCE_M: f32 = 115.0;

/// Maximum landmark-local distance (metres) for rider head-tracking awareness.
const RIDER_AWARENESS_DISTANCE_M: f32 = 45.0;

struct AnimalActor {
    pose_index: usize,
    root: Gd<Node3D>,
    skeleton: Gd<Skeleton3D>,
    /// Skeleton index and rest transform of each bone in [`ANIMAL_BONES`].
    bones: [(i32, Transform3D); ANIMAL_BONES.len()],
}

/// One landmark's animated herd of pasture animals.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct PastureHerd {
    base: Base<Node3D>,
    herd: Option<Herd>,
    actors: Vec<AnimalActor>,
    lod_accum_s: f32,
}

#[godot_api]
impl INode3D for PastureHerd {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            herd: None,
            actors: Vec::new(),
            lod_accum_s: 0.0,
        }
    }

    fn process(&mut self, delta: f64) {
        if self.herd.is_none() || self.actors.is_empty() {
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
        if dist_sq > HERD_TICK_DISTANCE_M * HERD_TICK_DISTANCE_M {
            return;
        }
        let step_dt = if dist_sq > 45.0 * 45.0 {
            self.lod_accum_s += delta as f32;
            if self.lod_accum_s < 0.05 {
                return;
            }
            std::mem::take(&mut self.lod_accum_s)
        } else {
            delta as f32 + std::mem::take(&mut self.lod_accum_s)
        };
        let local_cam = self.base().to_local(cam_pos);
        let rider_local = (local_cam.x * local_cam.x + local_cam.z * local_cam.z
            <= RIDER_AWARENESS_DISTANCE_M * RIDER_AWARENESS_DISTANCE_M)
            .then_some((local_cam.x, local_cam.z));
        if let Some(herd) = self.herd.as_mut() {
            herd.tick(step_dt, rider_local);
            apply_poses(&mut self.actors, herd.poses());
        }
    }
}

fn apply_poses(actors: &mut [AnimalActor], poses: &[AnimalPose]) {
    for actor in actors {
        let Some(pose) = poses.get(actor.pose_index) else {
            continue;
        };
        let root_basis = Basis::from_euler(
            EulerOrder::YXZ,
            Vector3::new(pose.slope_pitch_rad, pose.yaw_rad, pose.slope_roll_rad),
        );
        actor
            .root
            .set_position(Vector3::new(pose.x, pose.y, pose.z));
        actor
            .root
            .set_basis(root_basis.scaled(Vector3::splat(pose.scale)));

        // Every bone rests unrotated, so a turn in animal axes is the bone's own.
        for (i, (&(bone, rest), turn)) in actor.bones.iter().zip(pose.bone_turns()).enumerate() {
            if bone < 0 {
                continue;
            }
            let mut at = rest.origin + Vector3::new(0.0, 0.0, -turn.shift_m);
            match ANIMAL_BONES[i] {
                "Body" => at.y += pose.body_bob_m,
                "Belly" => {
                    let swell = 1.0 + pose.breath;
                    actor
                        .skeleton
                        .set_bone_pose_scale(bone, Vector3::new(swell, swell, 1.0));
                    continue;
                }
                _ => {}
            }
            actor.skeleton.set_bone_pose_position(bone, at);
            actor.skeleton.set_bone_pose_rotation(
                bone,
                Quaternion::from_euler(Vector3::new(turn.pitch_rad, turn.yaw_rad, turn.roll_rad)),
            );
        }
    }
}

/// Spawn an animated herd under a landmark node.
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_herd(
    parent: &mut Gd<Node3D>,
    field: &Field,
    ground_plan: &GroundPlan,
    trail: bool,
    site: &PlacedLandmark,
    catalog: &Catalog,
    seed: u64,
    species: &[AnimalSpecies],
    bounds: PastureBounds,
) {
    let pad_m = 2.0_f32;
    let step_m = 1.0_f32;
    let min_x = bounds.min_x - pad_m;
    let min_z = bounds.min_z - pad_m;
    let max_x = bounds.max_x + pad_m;
    let max_z = bounds.max_z + pad_m;
    let cols = ((max_x - min_x) / step_m).ceil() as usize + 1;
    let rows = ((max_z - min_z) / step_m).ceil() as usize + 1;
    let patch = HeightPatch::sample(min_x, min_z, step_m, cols, rows, |lx, lz| {
        let (wx, wz) = super::landmarks::child_world_xz(site, lx, lz);
        let local_y = drawn_terrain_y(field, ground_plan, wx, wz, trail) - site.ground_y;
        let walkable = super::landmarks::child_clears_road(field, wx, wz, 1.35);
        (local_y, walkable)
    });

    let shadow_bounds = pp_world::ShadowBounds {
        min_x: bounds.min_x - pad_m,
        min_z: bounds.min_z - pad_m,
        max_x: bounds.max_x + pad_m,
        max_z: bounds.max_z + pad_m,
    };
    let herd = Herd::new(seed, species, bounds, patch);
    if herd.is_empty() {
        return;
    }

    let mut herd_node = PastureHerd::new_alloc();
    herd_node.set_name("Herd");

    let mut actors = Vec::with_capacity(herd.len());
    for (idx, pose) in herd.poses().iter().enumerate() {
        let Some(instance) = catalog
            .skinned_scene(pose.species.manifest_id())
            .and_then(|scene| scene.instantiate())
        else {
            continue;
        };
        let Some(skeleton) = find_skeleton(&instance).and_then(|n| n.try_cast::<Skeleton3D>().ok())
        else {
            instance.free();
            continue;
        };
        let mut root = Node3D::new_alloc();
        root.set_name(&format!("Animal_{idx}"));
        root.add_child(&instance);
        herd_node.add_child(&root);
        let bones = ANIMAL_BONES.map(|name| {
            let bone = skeleton.find_bone(name);
            let rest = if bone < 0 {
                Transform3D::IDENTITY
            } else {
                skeleton.get_bone_rest(bone)
            };
            (bone, rest)
        });
        actors.push(AnimalActor {
            pose_index: idx,
            root,
            skeleton,
            bones,
        });
    }

    if actors.is_empty() {
        herd_node.free();
        return;
    }

    apply_poses(&mut actors, herd.poses());
    {
        let mut bound = herd_node.bind_mut();
        bound.herd = Some(herd);
        bound.actors = actors;
    }
    parent.add_child(&herd_node);
    crate::world::shadows::register_group(&herd_node.clone().upcast::<Node3D>(), shadow_bounds);
}
