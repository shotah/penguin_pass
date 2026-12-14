//! Animated cheering roadside fan crowds driven by [`pp_world::Crowd`].

use std::f32::consts::TAU;

use godot::classes::{INode3D, MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, CrowdDensity};
use pp_world::{
    ClimbCueKind, Crowd, FanPlacement, FanPose, FanVariant, PlacedLandmark, plan_climb_cues,
    sustained_climb_spans,
};

use crate::assets::{Catalog, PartProp};
use crate::road::flat_right;
use crate::theme::Theme;
use crate::world::terrain::{Field, crossing_travel_spans};

/// Maximum camera distance (metres) at which a crowd group ticks its animation.
const CROWD_TICK_DISTANCE_M: f32 = 165.0;

/// Maximum group-local distance (metres) for rider excitement and head tracking.
const RIDER_AWARENESS_DISTANCE_M: f32 = 65.0;

/// Maximum number of roadside cheer pockets per course (climb moments + sprinkled).
const MAX_ROADSIDE_POCKETS: usize = 18;

/// Minimum separation between two roadside cheer pockets, in metres.
const MIN_POCKET_SEPARATION_M: f64 = 220.0;

/// Cached 5-part rigid glTF meshes for all [`FanVariant`] archetypes.
pub(crate) struct FanMeshSet {
    parts: [Option<PartProp>; FanVariant::ALL.len()],
}

impl FanMeshSet {
    /// Load every fan variant once from `catalog`.
    pub(crate) fn from_catalog(catalog: &Catalog) -> Self {
        Self {
            parts: FanVariant::ALL.map(|v| catalog.part_prop(v.manifest_id())),
        }
    }

    /// Borrow the loaded 5-part prop for `variant`, if available.
    pub(crate) fn get(&self, variant: FanVariant) -> Option<&PartProp> {
        self.parts[variant_index(variant)].as_ref()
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
    }
}

struct FanActor {
    pose_index: usize,
    root: Gd<Node3D>,
    legs: Option<(Gd<MeshInstance3D>, Vector3)>,
    torso: Option<(Gd<MeshInstance3D>, Vector3)>,
    head: Option<(Gd<MeshInstance3D>, Vector3)>,
    arm_l: Option<(Gd<MeshInstance3D>, Vector3)>,
    arm_r: Option<(Gd<MeshInstance3D>, Vector3)>,
}

/// One animated cluster of roadside cheering fans.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct CrowdGroup {
    base: Base<Node3D>,
    crowd: Option<Crowd>,
    actors: Vec<FanActor>,
}

#[godot_api]
impl INode3D for CrowdGroup {
    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            crowd: None,
            actors: Vec::new(),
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
        if cam_pos.distance_squared_to(self.base().get_global_position())
            > CROWD_TICK_DISTANCE_M * CROWD_TICK_DISTANCE_M
        {
            return;
        }
        let local_cam = self.base().to_local(cam_pos);
        let rider_local = (local_cam.x * local_cam.x + local_cam.z * local_cam.z
            <= RIDER_AWARENESS_DISTANCE_M * RIDER_AWARENESS_DISTANCE_M)
            .then_some((local_cam.x, local_cam.z));
        if let Some(crowd) = self.crowd.as_mut() {
            crowd.tick(delta as f32, rider_local);
            apply_fan_poses(&mut self.actors, crowd.poses());
        }
    }
}

fn apply_fan_poses(actors: &mut [FanActor], poses: &[FanPose]) {
    for actor in actors {
        let Some(pose) = poses.get(actor.pose_index) else {
            continue;
        };
        actor
            .root
            .set_position(Vector3::new(pose.x, pose.y + pose.hop_y_m, pose.z));
        actor.root.set_basis(Basis::from_euler(
            EulerOrder::YXZ,
            Vector3::new(0.0, pose.yaw_rad, 0.0),
        ));
        actor.root.set_scale(Vector3::splat(pose.scale));

        if let Some((node, rest)) = actor.legs.as_mut() {
            node.set_position(*rest);
            node.set_basis(Basis::IDENTITY);
        }
        if let Some((node, rest)) = actor.torso.as_mut() {
            node.set_position(*rest);
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(
                    pose.torso_pitch_rad,
                    pose.torso_yaw_rad,
                    pose.torso_roll_rad,
                ),
            ));
        }
        if let Some((node, rest)) = actor.head.as_mut() {
            node.set_position(*rest);
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(pose.head_pitch_rad, pose.head_yaw_rad, 0.0),
            ));
        }
        if let Some((node, rest)) = actor.arm_l.as_mut() {
            node.set_position(*rest);
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(
                    pose.arm_l_pitch_rad,
                    pose.arm_l_yaw_rad,
                    pose.arm_l_roll_rad,
                ),
            ));
        }
        if let Some((node, rest)) = actor.arm_r.as_mut() {
            node.set_position(*rest);
            node.set_basis(Basis::from_euler(
                EulerOrder::YXZ,
                Vector3::new(
                    pose.arm_r_pitch_rad,
                    pose.arm_r_yaw_rad,
                    pose.arm_r_roll_rad,
                ),
            ));
        }
    }
}

fn spawn_crowd_group(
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
        let Some(prop) = meshes.get(pose.variant) else {
            continue;
        };
        let mut fan_root = Node3D::new_alloc();
        fan_root.set_name(&format!("Fan_{idx}"));

        let mut actor = FanActor {
            pose_index: idx,
            root: fan_root.clone(),
            legs: None,
            torso: None,
            head: None,
            arm_l: None,
            arm_r: None,
        };

        for part in &prop.parts {
            let mut mesh_node = MeshInstance3D::new_alloc();
            mesh_node.set_name(&part.name);
            mesh_node.set_mesh(&part.mesh);
            mesh_node.set_position(part.rest_offset);
            fan_root.add_child(&mesh_node);
            let slot = match part.name.as_str() {
                "Legs" => Some(&mut actor.legs),
                "Torso" => Some(&mut actor.torso),
                "Head" => Some(&mut actor.head),
                "ArmL" => Some(&mut actor.arm_l),
                "ArmR" => Some(&mut actor.arm_r),
                _ => None,
            };
            if let Some(target) = slot {
                *target = Some((mesh_node, part.rest_offset));
            }
        }

        group.add_child(&fan_root);
        actors.push(actor);
    }

    if actors.is_empty() {
        group.free();
        return 0;
    }

    let count = actors.len();
    apply_fan_poses(&mut actors, crowd.poses());
    {
        let mut bound = group.bind_mut();
        bound.crowd = Some(crowd);
        bound.actors = actors;
    }
    parent.add_child(&group);
    count
}

/// Spawn the Start/Finish festival crowd and sprinkled roadside cheer pockets
/// along a closed course.
pub(crate) fn spawn_course_crowds(
    parent: &mut Gd<Node3D>,
    course: &Course,
    field: &Field,
    theme: &Theme,
    catalog: &Catalog,
) {
    let meshes = FanMeshSet::from_catalog(catalog);
    let mut root = Node3D::new_alloc();
    root.set_name("Crowds");

    let crossings = crossing_travel_spans(course);
    let trail = course.is_trail();
    let theme_seed = u64::from(theme.seed);
    let mut rng = CrowdRng::new(theme_seed ^ 0x4352_4F57_4453_0001);
    let mut pockets = 0usize;
    let mut total_fans = 0usize;

    // A) Start / Finish festival crowd flanking the start arch (unless zone disables crowds).
    if crowd_density_at(course, 18.0) != CrowdDensity::None {
        let start_pos = course.position_at(18.0);
        let start_origin = Vector3::new(start_pos[0], start_pos[1], start_pos[2]);
        let mut start_placements = Vec::new();
        let (distances, lat_front, lat_back, min_road_dist): (&[f64], (f32, f32), (f32, f32), f32) =
            if trail {
                (&[10.0, 14.5, 19.5, 25.0], (4.2, 4.8), (4.9, 5.6), 3.8)
            } else {
                (
                    &[5.0, 8.5, 12.0, 24.0, 27.5, 31.5, 35.5, 40.0],
                    (5.3, 5.9),
                    (6.2, 7.1),
                    4.9,
                )
            };

        for (row_idx, &base_dist) in distances.iter().enumerate() {
            for (side_idx, &side) in [-1.0_f32, 1.0_f32].iter().enumerate() {
                let dist = (base_dist + f64::from(rng.range_f32(-0.9, 0.9))).max(1.5);
                if dist >= course.length_m() - 1.0 || in_crossing(dist, &crossings) {
                    continue;
                }
                let (lat_lo, lat_hi) = if (row_idx + side_idx).is_multiple_of(2) {
                    lat_front
                } else {
                    lat_back
                };
                let lateral = rng.range_f32(lat_lo, lat_hi);
                if let Some(p) = try_roadside_fan(
                    course,
                    field,
                    start_origin,
                    dist,
                    side,
                    lateral,
                    min_road_dist,
                    0.58,
                    &mut rng,
                ) {
                    start_placements.push(p);
                }
            }
        }

        if !trail {
            const SECOND_ROW: [(f64, f32); 4] =
                [(9.5, -1.0), (13.5, 1.0), (25.5, -1.0), (33.0, 1.0)];
            for &(base_dist, side) in &SECOND_ROW {
                let dist = (base_dist + f64::from(rng.range_f32(-0.8, 0.8))).max(1.5);
                if dist >= course.length_m() - 1.0 || in_crossing(dist, &crossings) {
                    continue;
                }
                let lateral = rng.range_f32(6.6, 7.6);
                if let Some(p) = try_roadside_fan(
                    course,
                    field,
                    start_origin,
                    dist,
                    side,
                    lateral,
                    min_road_dist,
                    0.58,
                    &mut rng,
                ) {
                    start_placements.push(p);
                }
            }
        }

        let start_count = spawn_crowd_group(
            &mut root,
            "StartFinishCrowd",
            start_origin,
            theme_seed ^ 0x5354_4152_5443_5257,
            start_placements,
            &meshes,
        );
        if start_count > 0 {
            pockets += 1;
            total_fans += start_count;
        }
    }

    // B) High-value climb moments (steep kicks, hairpin exits, summit approaches)
    // and sprinkled roadside cheer pockets, all respecting zone crowd density.
    let length_m = course.length_m();
    if length_m > 600.0 {
        let mut pocket_idx = 0usize;
        let mut placed_dists: Vec<f64> = Vec::new();
        let min_road_dist = if trail { 3.8 } else { 5.0 };
        let (lat_lo, lat_hi) = if trail { (4.2, 5.6) } else { (5.4, 7.2) };

        let climb_spans = sustained_climb_spans(course);
        let cues = plan_climb_cues(course, &climb_spans);
        for cue in &cues {
            if pocket_idx >= MAX_ROADSIDE_POCKETS {
                break;
            }
            let candidate_dist = match cue.kind {
                ClimbCueKind::KickCheer => cue.distance_m,
                // Hairpin signs sit 25 m before the apex; fans cheer at the exit.
                ClimbCueKind::Hairpin { .. } => cue.distance_m + 35.0,
                ClimbCueKind::SummitCountdown { .. } => continue,
            };
            if candidate_dist < 220.0 || candidate_dist > length_m - 200.0 {
                continue;
            }
            if too_close_to_existing(candidate_dist, &placed_dists) {
                continue;
            }
            let spawned = spawn_roadside_pocket(
                &mut root,
                course,
                field,
                &crossings,
                &meshes,
                candidate_dist,
                pocket_idx,
                theme_seed,
                min_road_dist,
                (lat_lo, lat_hi),
                true,
                &mut rng,
            );
            if spawned > 0 {
                placed_dists.push(candidate_dist);
                pocket_idx += 1;
                pockets += 1;
                total_fans += spawned;
            }
        }

        let mut cursor = 280.0;
        let max_dist = length_m - 220.0;
        while cursor <= max_dist && pocket_idx < MAX_ROADSIDE_POCKETS {
            let jittered =
                (cursor + f64::from(rng.range_f32(-180.0, 180.0))).clamp(240.0, length_m - 200.0);
            let center_dist = nudge_toward_climb(course, jittered, 120.0);
            cursor += 900.0;

            if too_close_to_existing(center_dist, &placed_dists) {
                continue;
            }

            let spawned = spawn_roadside_pocket(
                &mut root,
                course,
                field,
                &crossings,
                &meshes,
                center_dist,
                pocket_idx,
                theme_seed,
                min_road_dist,
                (lat_lo, lat_hi),
                false,
                &mut rng,
            );
            if spawned > 0 {
                placed_dists.push(center_dist);
                pocket_idx += 1;
                pockets += 1;
                total_fans += spawned;
            }
        }
    }

    godot_print!("PENGUIN_PASS_CROWDS pockets={pockets} fans={total_fans}");
    parent.add_child(&root);
}

#[allow(clippy::too_many_arguments)]
fn spawn_roadside_pocket(
    root: &mut Gd<Node3D>,
    course: &Course,
    field: &Field,
    crossings: &[(f64, f64)],
    meshes: &FanMeshSet,
    center_dist: f64,
    pocket_idx: usize,
    theme_seed: u64,
    min_road_dist: f32,
    lateral_range: (f32, f32),
    climb_highlight: bool,
    rng: &mut CrowdRng,
) -> usize {
    if in_crossing(center_dist, crossings) {
        return 0;
    }
    let density = crowd_density_at(course, center_dist);
    let base_count = if climb_highlight || rng.next_u32().is_multiple_of(2) {
        5
    } else {
        4
    };
    let fan_count = scaled_fan_count(base_count, density);
    if fan_count == 0 {
        return 0;
    }

    let length_m = course.length_m();
    let cpos = course.position_at(center_dist);
    let origin = Vector3::new(cpos[0], cpos[1], cpos[2]);
    let both_sides =
        density == CrowdDensity::High || climb_highlight || !rng.next_u32().is_multiple_of(3);
    let primary_side = if rng.next_u32().is_multiple_of(2) {
        1.0_f32
    } else {
        -1.0_f32
    };
    let half_spread = if density == CrowdDensity::High {
        7.5_f32
    } else {
        6.0_f32
    };

    let mut placements = Vec::with_capacity(fan_count);
    for i in 0..fan_count {
        let spread = if fan_count > 1 {
            let frac = i as f32 / (fan_count - 1) as f32;
            -half_spread + frac * (half_spread * 2.0) + rng.range_f32(-0.8, 0.8)
        } else {
            0.0
        };
        let dist = (center_dist + f64::from(spread)).clamp(200.0, length_m - 180.0);
        if in_crossing(dist, crossings) || crowd_density_at(course, dist) == CrowdDensity::None {
            continue;
        }
        let side = if both_sides && i % 2 == 1 {
            -primary_side
        } else {
            primary_side
        };
        let lateral = rng.range_f32(lateral_range.0, lateral_range.1);
        if let Some(p) = try_roadside_fan(
            course,
            field,
            origin,
            dist,
            side,
            lateral,
            min_road_dist,
            0.55,
            rng,
        ) {
            placements.push(p);
        }
    }

    spawn_crowd_group(
        root,
        &format!("Pocket_{pocket_idx}"),
        origin,
        theme_seed ^ (0x504F_434B_4554_0000_u64 + pocket_idx as u64),
        placements,
        meshes,
    )
}

fn crowd_density_at(course: &Course, distance_m: f64) -> CrowdDensity {
    course
        .zone_at(distance_m)
        .map_or(CrowdDensity::Normal, |zone| zone.crowds)
}

fn scaled_fan_count(base: usize, density: CrowdDensity) -> usize {
    match density {
        CrowdDensity::None => 0,
        CrowdDensity::Low => (base / 2).max(2),
        CrowdDensity::Normal => base,
        CrowdDensity::High => (base.saturating_mul(3) / 2).clamp(6, 8),
    }
}

fn too_close_to_existing(dist: f64, placed: &[f64]) -> bool {
    placed
        .iter()
        .any(|&other| (dist - other).abs() < MIN_POCKET_SEPARATION_M)
}

/// Spawn cheerful villagers along a village landmark's central lane beside the fountain.
pub(crate) fn spawn_village_crowd(
    parent: &mut Gd<Node3D>,
    field: &Field,
    site: &PlacedLandmark,
    catalog: &Catalog,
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
        let ly = field.height(wx, wz) - 0.03 - site.ground_y;
        // Face inward toward the central lane and fountain at (0, 4).
        let target_z = lz * 0.5 + 2.0;
        let dx = -lx;
        let dz = target_z - lz;
        let yaw = (-dx).atan2(-dz) + rng.range_f32(-0.24, 0.24);
        placements.push(make_fan_placement(lx, ly, lz, yaw, &mut rng));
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

/// Spawn four cheering spectators flanking a segment finish gantry in arch-local space.
pub(crate) fn spawn_finish_arch_crowd(parent: &mut Gd<Node3D>, meshes: &FanMeshSet, seed: u64) {
    const SPOTS: [(f32, f32); 4] = [(-5.2, -1.5), (-5.9, 1.6), (5.2, -1.4), (5.9, 1.7)];

    let mut rng = CrowdRng::new(seed ^ 0x4649_4E49_5348_0001);
    let mut placements = Vec::with_capacity(SPOTS.len());

    for &(lx, lz) in &SPOTS {
        let dx = -lx;
        let dz = -lz;
        let yaw = (-dx).atan2(-dz) + rng.range_f32(-0.18, 0.18);
        placements.push(make_fan_placement(lx, -0.02, lz, yaw, &mut rng));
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

#[allow(clippy::too_many_arguments)]
fn try_roadside_fan(
    course: &Course,
    field: &Field,
    origin: Vector3,
    dist: f64,
    side: f32,
    lateral: f32,
    min_road_dist: f32,
    max_slope: f32,
    rng: &mut CrowdRng,
) -> Option<FanPlacement> {
    let pos = course.position_at(dist);
    let tan = course.tangent_at(dist);
    let flat_fwd = Vector3::new(tan[0], 0.0, tan[2]);
    let fwd = if flat_fwd.length_squared() > 1.0e-8 {
        flat_fwd.normalized()
    } else {
        Vector3::FORWARD
    };
    let right = flat_right(fwd);

    let wx = pos[0] + right.x * side * lateral;
    let wz = pos[2] + right.z * side * lateral;

    if field.road_segment_distance(wx, wz) < min_road_dist {
        return None;
    }
    if ground_slope(field, wx, wz) > max_slope {
        return None;
    }

    let wy = field.height(wx, wz) - 0.03;
    let dx = pos[0] - wx;
    let dz = pos[2] - wz;
    let base_yaw_rad = (-dx).atan2(-dz) + rng.range_f32(-0.22, 0.22);

    Some(make_fan_placement(
        wx - origin.x,
        wy - origin.y,
        wz - origin.z,
        base_yaw_rad,
        rng,
    ))
}

fn make_fan_placement(
    x: f32,
    y: f32,
    z: f32,
    base_yaw_rad: f32,
    rng: &mut CrowdRng,
) -> FanPlacement {
    let variant = FanVariant::ALL[(rng.next_u32() as usize) % FanVariant::ALL.len()];
    let style = variant.default_style(rng.next_u32());
    let scale = rng.range_f32(0.94, 1.06);
    let phase_offset = rng.range_f32(0.0, TAU);
    FanPlacement {
        x,
        y,
        z,
        base_yaw_rad,
        variant,
        scale,
        style,
        phase_offset,
    }
}

fn ground_slope(field: &Field, wx: f32, wz: f32) -> f32 {
    const STEP_M: f32 = 0.8;
    let hx = (field.height(wx + STEP_M, wz) - field.height(wx - STEP_M, wz)) / (2.0 * STEP_M);
    let hz = (field.height(wx, wz + STEP_M) - field.height(wx, wz - STEP_M)) / (2.0 * STEP_M);
    (hx * hx + hz * hz).sqrt()
}

fn in_crossing(dist: f64, spans: &[(f64, f64)]) -> bool {
    const MARGIN_M: f64 = 12.0;
    spans
        .iter()
        .any(|&(start, end)| dist >= start - MARGIN_M && dist <= end + MARGIN_M)
}

fn nudge_toward_climb(course: &Course, base_dist: f64, window_m: f64) -> f64 {
    let length_m = course.length_m();
    let mut best_dist = base_dist;
    let mut best_grade = course.grade_pct_at(base_dist);
    let mut offset = -window_m;
    while offset <= window_m {
        let d = (base_dist + offset).clamp(220.0, length_m - 200.0);
        let grade = course.grade_pct_at(d);
        if grade > best_grade {
            best_grade = grade;
            best_dist = d;
        }
        offset += 20.0;
    }
    if best_grade >= 3.5 {
        best_dist
    } else {
        base_dist
    }
}

struct CrowdRng {
    state: u64,
}

impl CrowdRng {
    fn new(seed: u64) -> Self {
        let mut z = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        let state = z ^ (z >> 31);
        Self {
            state: if state == 0 {
                0xA5A5_A5A5_A5A5_A5A5
            } else {
                state
            },
        }
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.state = x;
        x
    }

    fn next_u32(&mut self) -> u32 {
        (self.next_u64() >> 32) as u32
    }

    fn unit(&mut self) -> f32 {
        let bits = self.next_u64() >> 40;
        (bits as f32) * (1.0 / ((1_u32 << 24) as f32))
    }

    fn range_f32(&mut self, lo: f32, hi: f32) -> f32 {
        lo + (hi - lo) * self.unit()
    }
}
