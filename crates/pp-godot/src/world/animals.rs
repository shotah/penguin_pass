//! Animated four-legged pasture animals driven by [`pp_world::Herd`].

use godot::classes::{INode3D, MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_world::{AnimalPose, AnimalSpecies, HeightPatch, Herd, PastureBounds, PlacedLandmark};

use crate::assets::Catalog;
use crate::world::terrain::Field;

/// Maximum camera distance (metres) at which a herd ticks its animation.
const HERD_TICK_DISTANCE_M: f32 = 165.0;

/// Maximum landmark-local distance (metres) for rider head-tracking awareness.
const RIDER_AWARENESS_DISTANCE_M: f32 = 45.0;

struct AnimalActor {
    pose_index: usize,
    root: Gd<Node3D>,
    body: Option<(Gd<MeshInstance3D>, Vector3)>,
    head: Option<(Gd<MeshInstance3D>, Vector3)>,
    tail: Option<(Gd<MeshInstance3D>, Vector3)>,
    leg_fl: Option<(Gd<MeshInstance3D>, Vector3)>,
    leg_fr: Option<(Gd<MeshInstance3D>, Vector3)>,
    leg_bl: Option<(Gd<MeshInstance3D>, Vector3)>,
    leg_br: Option<(Gd<MeshInstance3D>, Vector3)>,
}

/// One landmark's animated herd of pasture animals.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct PastureHerd {
    base: Base<Node3D>,
    herd: Option<Herd>,
    actors: Vec<AnimalActor>,
}

#[godot_api]
impl INode3D for PastureHerd {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            herd: None,
            actors: Vec::new(),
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
        if cam_pos.distance_squared_to(self.base().get_global_position())
            > HERD_TICK_DISTANCE_M * HERD_TICK_DISTANCE_M
        {
            return;
        }
        let local_cam = self.base().to_local(cam_pos);
        let rider_local = (local_cam.x * local_cam.x + local_cam.z * local_cam.z
            <= RIDER_AWARENESS_DISTANCE_M * RIDER_AWARENESS_DISTANCE_M)
            .then_some((local_cam.x, local_cam.z));
        if let Some(herd) = self.herd.as_mut() {
            herd.tick(delta as f32, rider_local);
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

        if let Some((node, rest)) = actor.body.as_mut() {
            node.set_position(*rest + Vector3::new(0.0, pose.body_bob_m, 0.0));
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(0.0, 0.0, pose.body_roll_rad),
            ));
        }
        if let Some((node, rest)) = actor.head.as_mut() {
            node.set_position(*rest + Vector3::new(0.0, pose.body_bob_m, 0.0));
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(pose.head_pitch_rad, pose.head_yaw_rad, pose.body_roll_rad),
            ));
        }
        if let Some((node, rest)) = actor.tail.as_mut() {
            node.set_position(*rest + Vector3::new(0.0, pose.body_bob_m, 0.0));
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(pose.tail_pitch_rad, pose.tail_yaw_rad, 0.0),
            ));
        }
        apply_leg(&mut actor.leg_fl, pose.leg_fl_pitch_rad);
        apply_leg(&mut actor.leg_fr, pose.leg_fr_pitch_rad);
        apply_leg(&mut actor.leg_bl, pose.leg_bl_pitch_rad);
        apply_leg(&mut actor.leg_br, pose.leg_br_pitch_rad);
    }
}

fn apply_leg(part: &mut Option<(Gd<MeshInstance3D>, Vector3)>, pitch_rad: f32) {
    if let Some((node, rest)) = part.as_mut() {
        node.set_position(*rest);
        node.set_basis(Basis::from_euler(
            EulerOrder::YXZ,
            Vector3::new(pitch_rad, 0.0, 0.0),
        ));
    }
}

/// Spawn an animated herd under a landmark node.
pub(crate) fn spawn_herd(
    parent: &mut Gd<Node3D>,
    field: &Field,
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
        let local_y = field.height(wx, wz) - site.ground_y;
        let walkable = super::landmarks::child_clears_road(field, wx, wz, 1.35);
        (local_y, walkable)
    });

    let herd = Herd::new(seed, species, bounds, patch);
    if herd.is_empty() {
        return;
    }

    let mut herd_node = PastureHerd::new_alloc();
    herd_node.set_name("Herd");

    let mut actors = Vec::with_capacity(herd.len());
    for (idx, pose) in herd.poses().iter().enumerate() {
        let Some(prop) = catalog.part_prop(pose.species.manifest_id()) else {
            continue;
        };
        let mut animal_root = Node3D::new_alloc();
        animal_root.set_name(&format!("Animal_{idx}"));

        let mut actor = AnimalActor {
            pose_index: idx,
            root: animal_root.clone(),
            body: None,
            head: None,
            tail: None,
            leg_fl: None,
            leg_fr: None,
            leg_bl: None,
            leg_br: None,
        };

        for part in prop.parts {
            let mut mesh_node = MeshInstance3D::new_alloc();
            mesh_node.set_name(&part.name);
            mesh_node.set_mesh(&part.mesh);
            mesh_node.set_position(part.rest_offset);
            animal_root.add_child(&mesh_node);
            let slot = match part.name.as_str() {
                "Body" => Some(&mut actor.body),
                "Head" => Some(&mut actor.head),
                "Tail" => Some(&mut actor.tail),
                "LegFL" => Some(&mut actor.leg_fl),
                "LegFR" => Some(&mut actor.leg_fr),
                "LegBL" => Some(&mut actor.leg_bl),
                "LegBR" => Some(&mut actor.leg_br),
                _ => None,
            };
            if let Some(target) = slot {
                *target = Some((mesh_node, part.rest_offset));
            }
        }

        herd_node.add_child(&animal_root);
        actors.push(actor);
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
}
