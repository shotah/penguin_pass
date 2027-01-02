use godot::classes::{Mesh, MeshInstance3D};
use godot::obj::{Gd, InstanceId};
use godot::prelude::*;
use pp_course::Course;
use pp_world::{
    Field as WorldField, GroundPlan, KitWallOpenings, PavingSlab, PlacedLandmark, ShadowKind,
};
use pp_world_mesh::drawn_terrain_y;
use pp_world_mesh::terrain::drawn_terrain_ramp;
use pp_world_mesh::{CellItem, group_by_cell};

use crate::assets::{Catalog, variant_seed_xz};
use crate::road::{self, CenterSample};
use crate::theme::Theme;
use crate::world::terrain::Field;

use super::{
    URBAN_CORRIDOR_CLEARANCE_M, WATER_TABLE_DOCK_LANDING_MARGIN_M,
    WATER_TABLE_LANDMARK_DRY_MARGIN_M, child_clears_road_with, child_world_xz,
    is_below_water_table, landmark_prop_water_allowed, world_to_site_local_xz,
};

pub(crate) struct LandmarkPlacer<'a> {
    pub(crate) catalog: &'a Catalog,
    pub(crate) course: &'a Course,
    pub(crate) field: &'a Field,
    pub(crate) ground_plan: &'a GroundPlan,
    pub(crate) site: &'a PlacedLandmark,
    pub(crate) theme: &'a Theme,
    pub(crate) spans_road: bool,
    pub(crate) clearance_m: f32,
    pub(crate) street_paving: Option<pp_world::StreetPavingGrid>,
    pub(crate) root: &'a mut Gd<Node3D>,
    pub(crate) paving_slabs: &'a mut Vec<PavingSlab>,
    pub(crate) pending_props: &'a mut Vec<PendingLandmarkProp>,
}

/// One landmark prop recorded until [`flush_pending_props`].
pub(crate) struct PendingLandmarkProp {
    pub(crate) name: String,
    pub(crate) mesh: Gd<Mesh>,
    pub(crate) xform: Transform3D,
    pub(crate) kind: ShadowKind,
}

fn record_pending_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    mesh: Gd<Mesh>,
    xform: Transform3D,
    kind: ShadowKind,
) {
    placer.pending_props.push(PendingLandmarkProp {
        name: name.to_owned(),
        mesh,
        xform,
        kind,
    });
}

fn spawn_recorded_prop(
    root: &mut Gd<Node3D>,
    name: &str,
    mesh: &Gd<Mesh>,
    xform: Transform3D,
    kind: ShadowKind,
    waterfall: bool,
    theme: &Theme,
) {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(mesh);
    node.set_transform(xform);
    if waterfall {
        let spray = crate::world::water::build_waterfall_spray(theme);
        node.add_child(&spray);
    }
    root.add_child(&node);
    crate::world::shadows::apply(&mut node, kind);
}

impl LandmarkPlacer<'_> {
    pub(crate) fn record_street_prop(
        &mut self,
        name: &str,
        asset_id: &str,
        mesh: Gd<Mesh>,
        xform: Transform3D,
    ) {
        record_pending_prop(
            self,
            name,
            mesh,
            xform,
            pp_world::prop_shadow_kind(asset_id),
        );
    }

    pub(crate) fn street_trs(position: Vector3, rotation: Vector3, scale: Vector3) -> Transform3D {
        crate::world::scenery::trs_transform(position, rotation, scale)
    }

    /// Spawn recorded props: repeated meshes become MultiMesh batches.
    pub(crate) fn flush_pending_props(&mut self) {
        let pending = std::mem::take(self.pending_props);
        if pending.is_empty() {
            return;
        }
        let items: Vec<CellItem<InstanceId>> = pending
            .iter()
            .map(|prop| CellItem {
                key: prop.mesh.instance_id(),
                x: prop.xform.origin.x,
                z: prop.xform.origin.z,
            })
            .collect();
        let groups = group_by_cell(&items);
        for (batch_index, group) in groups.iter().enumerate() {
            if group.members.len() < 2 {
                let prop = &pending[group.members[0]];
                spawn_recorded_prop(
                    self.root, &prop.name, &prop.mesh, prop.xform, prop.kind, false, self.theme,
                );
                continue;
            }
            let first = &pending[group.members[0]];
            let xforms: Vec<Transform3D> = group
                .members
                .iter()
                .map(|&index| pending[index].xform)
                .collect();
            crate::world::scenery::spawn_batched_multimesh(
                self.root,
                &first.mesh,
                &xforms,
                &format!("Batch{batch_index}"),
                first.kind,
            );
        }
    }
}

#[derive(Copy, Clone)]
pub(crate) struct TileSpec {
    asset_id: &'static str,
    step: f32,
    end_post_id: Option<&'static str>,
    /// Ramp each tile between the drawn terrain heights at its two ends.
    follows_terrain: bool,
}

pub(crate) const FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_fence",
    step: 4.0,
    end_post_id: Some("pp_fence_post"),
    follows_terrain: true,
};
pub(crate) const ABANDONED_FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_fence",
    step: 4.0,
    end_post_id: None,
    follows_terrain: false,
};
pub(crate) const STONE_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_stone_wall",
    step: 6.0,
    end_post_id: None,
    follows_terrain: false,
};
pub(crate) const ABANDONED_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_wall",
    step: 6.0,
    end_post_id: None,
    follows_terrain: false,
};

pub(crate) fn manifest_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    position: Vector3,
    yaw: f32,
    scale: f32,
) {
    spawn_manifest_prop(placer, name, id, position, yaw, scale, None);
}

/// Spawn a manifest prop. With `fence_span_m`, ramp it along the drawn terrain mesh.
/// Returns whether the prop was spawned.
fn spawn_manifest_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    position: Vector3,
    yaw: f32,
    scale: f32,
    fence_span_m: Option<f32>,
) -> bool {
    let (wx, wz) = child_world_xz(placer.site, position.x, position.z);
    let seed = variant_seed_xz(wx, wz);
    let Some((prop, flip_180)) = placer.catalog.prop_variant(id, seed) else {
        godot_error!("Penguin Pass: manifest prop missing {id}");
        return false;
    };
    if !placer.spans_road
        && !child_clears_road_with(
            placer.field,
            wx,
            wz,
            placer.clearance_m,
            prop.footprint_radius_m * scale,
        )
    {
        return false;
    }
    let ground_y = placer.field.height(wx, wz);
    if !placer.spans_road && !landmark_prop_water_allowed(placer.field, id, ground_y) {
        return false;
    }
    let seated_y = if let Some(wy) = placer.field.water_table_y() {
        match id {
            "pp_ferry_boat" | "pp_boat_fishing" | "pp_boat_skiff" | "pp_fjord_stack_a"
            | "pp_fjord_stack_b" | "pp_sea_stack_a" => ground_y.max(wy),
            "pp_ferry_pier" | "pp_boathouse" => ground_y.max(wy + 2.0),
            "pp_harbour_beacon" => ground_y.max(wy + 0.7),
            "pp_cargo_bollard" => ground_y.max(wy + 0.35),
            _ => ground_y,
        }
    } else {
        ground_y
    };
    let ground_delta = if placer.spans_road {
        0.0
    } else {
        seated_y - placer.site.ground_y
    };
    let final_yaw = if flip_180 {
        yaw + std::f32::consts::PI
    } else {
        yaw
    };
    let xform = if let Some(span_m) = fence_span_m
        && !placer.spans_road
    {
        let (ground_y, rise) = drawn_terrain_ramp(
            placer.field,
            placer.ground_plan,
            placer.course.is_trail(),
            placer.site,
            (position.x, position.z),
            final_yaw,
            span_m,
        );
        // Shear vertically so rails ramp with the hill while posts stay plumb.
        let mut basis = Basis::from_axis_angle(Vector3::UP, final_yaw);
        basis.set_col_a(basis.col_a() + Vector3::new(0.0, rise, 0.0));
        let lift_y = ground_y - placer.site.ground_y + prop.lift;
        Transform3D::new(basis, position + Vector3::new(0.0, lift_y, 0.0))
    } else {
        crate::world::scenery::trs_transform(
            Vector3::new(
                position.x,
                position.y + ground_delta + prop.lift,
                position.z,
            ),
            Vector3::new(0.0, final_yaw, 0.0),
            Vector3::new(scale, scale, scale),
        )
    };
    if id == "pp_waterfall" {
        spawn_recorded_prop(
            placer.root,
            name,
            &prop.mesh,
            xform,
            pp_world::prop_shadow_kind(id),
            true,
            placer.theme,
        );
        return true;
    }
    record_pending_prop(
        placer,
        name,
        prop.mesh.clone(),
        xform,
        pp_world::prop_shadow_kind(id),
    );
    true
}

/// Spawn a manifest prop at exact world-space coordinates `(wx, wy, wz)` and `world_yaw`,
/// bypassing `field.height` snapping (for water-level docks and riverside watermills).
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_world_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    wx: f32,
    wy: f32,
    wz: f32,
    world_yaw: f32,
    scale: f32,
) {
    let Some(prop) = placer.catalog.prop(id) else {
        godot_error!("Penguin Pass: manifest prop missing {id}");
        return;
    };
    if placer.field.road_segment_distance(wx, wz) < URBAN_CORRIDOR_CLEARANCE_M {
        return;
    }
    let (lx, lz) = world_to_site_local_xz(placer.site, wx, wz);
    let xform = crate::world::scenery::trs_transform(
        Vector3::new(lx, wy - placer.site.ground_y + prop.lift, lz),
        Vector3::new(0.0, world_yaw - placer.site.yaw, 0.0),
        Vector3::new(scale, scale, scale),
    );
    record_pending_prop(
        placer,
        name,
        prop.mesh.clone(),
        xform,
        pp_world::prop_shadow_kind(id),
    );
}

/// Minimum road-centreline distance for a paving slab centre so it stays off the ±3.5 m carriageway.
const PAVING_MIN_ROAD_DIST_M: f32 = 3.5;
/// River clearance margin for modular sidewalk/plaza slabs, metres.
const PAVING_RIVER_MARGIN_M: f32 = 0.5;
/// Road-centreline distance where the outer edge of `pp_sidewalk_slab`'s granite curb meets the shoulder.
const SIDEWALK_CURB_ROAD_DIST_M: f32 = 3.55;

#[must_use]
pub(crate) fn paving_prop_allowed(field: &Field, wx: f32, wz: f32) -> bool {
    field.road_segment_distance(wx, wz) >= PAVING_MIN_ROAD_DIST_M
        && field.branch_road_distance(wx, wz) >= CONNECTING_ROAD_BRANCH_MARGIN_M
        && !field.is_in_river(wx, wz, PAVING_RIVER_MARGIN_M)
        && !is_below_water_table(
            field,
            field.height(wx, wz),
            WATER_TABLE_LANDMARK_DRY_MARGIN_M,
        )
}

fn paving_slab_half_extents(id: &str) -> Option<(f32, f32)> {
    match id {
        "pp_plaza_slab" => Some((6.0, 6.0)),
        "pp_sidewalk_slab" => Some((5.0, 2.8)),
        "pp_jungle_ruin_plaza" => Some((4.8, 3.4)),
        _ => None,
    }
}

/// Max drawn terrain height under a modular paving slab footprint, capped near center.
#[must_use]
#[allow(clippy::too_many_arguments)]
pub(crate) fn paving_slab_footprint_ground_y(
    field: &WorldField,
    ground_plan: &GroundPlan,
    trail: bool,
    id: &str,
    wx: f32,
    wz: f32,
    world_yaw: f32,
    scale: f32,
) -> f32 {
    let sample_y =
        |x: f32, z: f32| drawn_terrain_y(field, ground_plan, x, z, trail).max(field.height(x, z));
    let center_y = sample_y(wx, wz);
    let Some((hx, hz)) = paving_slab_half_extents(id) else {
        return center_y;
    };
    let (sin_y, cos_y) = world_yaw.sin_cos();
    let grid = [-1.0_f32, -0.5, 0.0, 0.5, 1.0];
    let mut max_y = center_y;
    for &u in &grid {
        for &v in &grid {
            let lx = u * hx * scale;
            let lz = v * hz * scale;
            let sx = wx + lx * cos_y + lz * sin_y;
            let sz = wz - lx * sin_y + lz * cos_y;
            if field.road_segment_distance(sx, sz) < PAVING_MIN_ROAD_DIST_M {
                continue;
            }
            max_y = max_y.max(sample_y(sx, sz));
        }
    }
    max_y.min(center_y + 0.55)
}

/// Spawn a modular 3D paving slab (`pp_sidewalk_slab`, `pp_plaza_slab`) snapped to
/// ground height without rejecting on `prop.footprint_radius_m` road clearance.
pub(crate) fn manifest_paving_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    position: Vector3,
    yaw: f32,
    scale: f32,
) {
    let Some(prop) = placer.catalog.prop(id) else {
        godot_error!("Penguin Pass: manifest prop missing {id}");
        return;
    };
    let (wx, wz) = child_world_xz(placer.site, position.x, position.z);
    if !paving_prop_allowed(placer.field, wx, wz) {
        return;
    }
    let center_y = placer.field.height(wx, wz);
    let world_yaw = placer.site.yaw + yaw;
    let effective_ground_y = paving_slab_footprint_ground_y(
        placer.field,
        placer.ground_plan,
        placer.course.is_trail(),
        id,
        wx,
        wz,
        world_yaw,
        scale,
    )
    .max(center_y);
    let ground_delta = effective_ground_y - placer.site.ground_y;
    let local_y = if effective_ground_y > center_y + 0.01 {
        position.y.max(0.0)
    } else {
        position.y
    };
    let xform = crate::world::scenery::trs_transform(
        Vector3::new(position.x, local_y + ground_delta + prop.lift, position.z),
        Vector3::new(0.0, yaw, 0.0),
        Vector3::new(scale, scale, scale),
    );
    record_pending_prop(
        placer,
        name,
        prop.mesh.clone(),
        xform,
        pp_world::ShadowKind::Road,
    );
    let wy = placer.site.ground_y + local_y + ground_delta + prop.lift;
    if let Some(slab) = PavingSlab::from_manifest(id, [wx, wy, wz], world_yaw, scale) {
        placer.paving_slabs.push(slab);
    }
}

/// Distance from main road centreline where connecting side-streets/driveways
/// tuck flush underneath the paved carriageway edge, metres.
pub(crate) const CONNECTING_ROAD_EDGE_DIST_M: f32 = 2.2;
/// Longitudinal sample spacing along a connecting side-street or driveway, metres.
const CONNECTING_ROAD_STEP_M: f32 = 1.5;
/// Dense longitudinal sample spacing near the main-road junction (`< 5.0 m`), metres.
const CONNECTING_ROAD_JUNCTION_STEP_M: f32 = 0.5;
/// Distance from main road centreline within which connecting roads use dense junction rings, metres.
const CONNECTING_ROAD_JUNCTION_ZONE_M: f32 = 5.0;
/// River clearance margin so connecting roads stop short of water channels, metres.
pub(crate) const CONNECTING_ROAD_RIVER_MARGIN_M: f32 = 0.8;
/// Branch-road clearance margin so landmark connecting roads stop cleanly before
/// crossing any authored fake branch road, metres.
pub(crate) const CONNECTING_ROAD_BRANCH_MARGIN_M: f32 = 3.5;
/// Maximum reach when searching from a landmark toward the nearest main road edge, metres.
const CONNECTING_ROAD_MAX_REACH_M: f32 = 85.0;
/// Distance from main road centreline within which connecting-road vertices stay
/// strictly underneath the banked paved asphalt and white edge lines, metres.
pub(crate) const CONNECTING_ROAD_TUCK_END_M: f32 = 2.65;
/// Outer shoulder distance by which a connecting road has smoothly emerged onto
/// surrounding terrain (`field.height(wx, wz) + 0.04`), metres.
pub(crate) const CONNECTING_ROAD_EMERGE_END_M: f32 = 4.40;
/// Nominal vertical lift of a connecting road above terrain outside the main-road shoulder, metres.
pub(crate) const CONNECTING_ROAD_TERRAIN_LIFT_M: f32 = 0.04;
/// Vertical tuck clearance below the exact banked main-road deck inside `<= 2.65 m`, metres.
const CONNECTING_ROAD_UNDER_DECK_DROP_M: f32 = 0.065;
/// Conservative fallback clearance below unbanked deck when camber data is unavailable, metres.
const CONNECTING_ROAD_UNBANKED_FALLBACK_DROP_M: f32 = 0.14;

/// Locate a site-local point right at the main road edge (`road_dist ≈ 2.2 m`) starting
/// from `from_local`. When `dir_local` is `Some((dx, dz))`, marches strictly along that
/// local direction (e.g. `(0.0, -1.0)` for perpendicular town side-alleys); otherwise
/// follows the steepest descent of [`Field::road_segment_distance`] toward the nearest road.
#[must_use]
pub(crate) fn road_edge_local_from(
    field: &Field,
    site: &PlacedLandmark,
    from_local: Vector3,
    dir_local: Option<(f32, f32)>,
) -> Option<Vector3> {
    road_edge_local_at_dist(
        field,
        site,
        from_local,
        dir_local,
        CONNECTING_ROAD_EDGE_DIST_M,
    )
}

/// Site-local `z` where the street-facing side (`-Z`) of a town landmark meets the
/// outer road shoulder (`road_dist ≈ 3.55 m`) so `pp_sidewalk_slab`'s front curb
/// sits flush with the carriageway with zero grass sliver.
#[must_use]
pub(crate) fn sidewalk_curb_local_z(field: &Field, site: &PlacedLandmark) -> Option<f32> {
    road_edge_local_at_dist(
        field,
        site,
        Vector3::ZERO,
        Some((0.0, -1.0)),
        SIDEWALK_CURB_ROAD_DIST_M,
    )
    .map(|pt| pt.z)
}

fn road_edge_local_at_dist(
    field: &Field,
    site: &PlacedLandmark,
    from_local: Vector3,
    dir_local: Option<(f32, f32)>,
    target_dist_m: f32,
) -> Option<Vector3> {
    let (start_wx, start_wz) = child_world_xz(site, from_local.x, from_local.z);
    if field.branch_road_distance(start_wx, start_wz) < CONNECTING_ROAD_BRANCH_MARGIN_M {
        return None;
    }
    let d0 = field.road_segment_distance(start_wx, start_wz);
    if !d0.is_finite() || d0 > CONNECTING_ROAD_MAX_REACH_M {
        return None;
    }
    if d0 <= target_dist_m {
        return Some(Vector3::new(from_local.x, 0.0, from_local.z));
    }

    let grad_step = if d0 > 22.0 { 8.0_f32 } else { 1.0_f32 };
    let (dx, dz) = match dir_local {
        Some((lx, lz)) => {
            let len = lx.hypot(lz);
            if len <= 1.0e-4 {
                return None;
            }
            (lx / len, lz / len)
        }
        None => {
            let gx = field.road_segment_distance(start_wx + grad_step, start_wz)
                - field.road_segment_distance(start_wx - grad_step, start_wz);
            let gz = field.road_segment_distance(start_wx, start_wz + grad_step)
                - field.road_segment_distance(start_wx, start_wz - grad_step);
            let glen = gx.hypot(gz);
            if glen <= 1.0e-4 {
                return None;
            }
            let (wx1, wz1) = (start_wx - gx / glen, start_wz - gz / glen);
            let (lx1, lz1) = world_to_site_local_xz(site, wx1, wz1);
            let lx = lx1 - from_local.x;
            let lz = lz1 - from_local.z;
            let len = lx.hypot(lz);
            if len <= 1.0e-4 {
                return None;
            }
            (lx / len, lz / len)
        }
    };

    let road_dist_at = |s: f32| -> f32 {
        let (wx, wz) = child_world_xz(site, from_local.x + dx * s, from_local.z + dz * s);
        field.road_segment_distance(wx, wz)
    };

    // Require the chosen direction to actually move closer to the road.
    if road_dist_at(grad_step) >= d0 - 0.05 {
        return None;
    }

    let mut prev_s = 0.0_f32;
    let mut s = 1.0_f32;
    while s <= CONNECTING_ROAD_MAX_REACH_M + 0.01 {
        let probe = s.min(CONNECTING_ROAD_MAX_REACH_M);
        let (wx, wz) = child_world_xz(site, from_local.x + dx * probe, from_local.z + dz * probe);
        if field.is_in_river(wx, wz, CONNECTING_ROAD_RIVER_MARGIN_M)
            || field.branch_road_distance(wx, wz) < CONNECTING_ROAD_BRANCH_MARGIN_M
        {
            return None;
        }
        if field.road_segment_distance(wx, wz) <= target_dist_m {
            let mut lo = prev_s;
            let mut hi = probe;
            for _ in 0..12 {
                let mid = 0.5 * (lo + hi);
                if road_dist_at(mid) <= target_dist_m {
                    hi = mid;
                } else {
                    lo = mid;
                }
            }
            return Some(Vector3::new(
                from_local.x + dx * hi,
                0.0,
                from_local.z + dz * hi,
            ));
        }
        if probe >= CONNECTING_ROAD_MAX_REACH_M {
            break;
        }
        prev_s = probe;
        s += 1.0;
    }
    None
}

/// Exact world-space surface elevation for a connecting-road sample or ribbon vertex at `(wx, wz)`.
///
/// Any point inside the main paved carriageway and white edge stripe (`main_dist <= 2.65 m`)
/// stays strictly `>= 6.5 cm` below the **exact banked** local main-road deck (or `>= 14 cm`
/// below the unbanked deck when camber data is unavailable), smoothly emerging across the outer
/// shoulder (`2.65..4.40 m`) onto `field.height(wx, wz) + 0.04`.
#[must_use]
pub(crate) fn connecting_road_surface_y(
    field: &Field,
    course: Option<&Course>,
    wx: f32,
    wz: f32,
) -> f32 {
    let ground_y = field.height(wx, wz);
    let terrain_y = ground_y + CONNECTING_ROAD_TERRAIN_LIFT_M;
    let (main_dist, exact_banked_deck_y, has_exact_bank) =
        crate::world::bake::main_road_deck_y_at(course, field, wx, wz);
    if main_dist >= CONNECTING_ROAD_EMERGE_END_M {
        return terrain_y;
    }
    let under_drop = if has_exact_bank {
        CONNECTING_ROAD_UNDER_DECK_DROP_M
    } else {
        CONNECTING_ROAD_UNBANKED_FALLBACK_DROP_M
    };
    let deck_ceiling = exact_banked_deck_y - under_drop;
    let under_y = deck_ceiling.min(terrain_y);
    let emerge_t = pp_ground::smoothstep(
        CONNECTING_ROAD_TUCK_END_M,
        CONNECTING_ROAD_EMERGE_END_M,
        main_dist,
    );
    let mut y = under_y + (terrain_y - under_y) * emerge_t;
    if main_dist <= CONNECTING_ROAD_TUCK_END_M {
        y = y.min(deck_ceiling);
    }
    y
}

fn connecting_road_cross_drop(u: f32) -> f32 {
    if u <= 0.02 || u >= 0.98 {
        0.28
    } else if u < 1.3 / 9.0 || u > 7.7 / 9.0 {
        0.12
    } else {
        0.0
    }
}

/// Pure-Rust site-local [`CenterSample`] polyline tucked strictly underneath the exact banked
/// main paved road inside `main_dist <= 2.65 m`, emerging smoothly onto `field.height(wx, wz) + 0.04`
/// across `2.65..4.40 m`, and stopping cleanly before any authored river or fake branch road.
#[must_use]
pub(crate) fn connecting_road_samples(
    field: &Field,
    course: Option<&Course>,
    site: &PlacedLandmark,
    start_local: Vector3,
    end_local: Vector3,
) -> Vec<CenterSample> {
    let dx = end_local.x - start_local.x;
    let dz = end_local.z - start_local.z;
    let horiz_len = dx.hypot(dz);
    if !horiz_len.is_finite() || horiz_len < 0.5 {
        return Vec::new();
    }
    let dir_x = dx / horiz_len;
    let dir_z = dz / horiz_len;
    let mut pts: Vec<Vector3> =
        Vec::with_capacity((horiz_len / CONNECTING_ROAD_STEP_M).ceil() as usize + 8);
    let mut s = 0.0_f32;
    loop {
        let lx = start_local.x + dir_x * s;
        let lz = start_local.z + dir_z * s;
        let (wx, wz) = child_world_xz(site, lx, lz);
        if field.is_in_river(wx, wz, CONNECTING_ROAD_RIVER_MARGIN_M)
            || field.branch_road_distance(wx, wz) < CONNECTING_ROAD_BRANCH_MARGIN_M
        {
            if pts.is_empty() {
                if s >= horiz_len {
                    break;
                }
                let next_s = (s + CONNECTING_ROAD_JUNCTION_STEP_M).min(horiz_len);
                s = if horiz_len - next_s < 0.05 {
                    horiz_len
                } else {
                    next_s
                };
                continue;
            }
            break;
        }
        let ground_y = field.height(wx, wz);
        if is_below_water_table(field, ground_y, WATER_TABLE_DOCK_LANDING_MARGIN_M) {
            if pts.is_empty() {
                if s >= horiz_len {
                    break;
                }
                let next_s = (s + CONNECTING_ROAD_JUNCTION_STEP_M).min(horiz_len);
                s = if horiz_len - next_s < 0.05 {
                    horiz_len
                } else {
                    next_s
                };
                continue;
            }
            break;
        }
        let wy = connecting_road_surface_y(field, course, wx, wz);
        pts.push(Vector3::new(lx, wy - site.ground_y, lz));
        if s >= horiz_len {
            break;
        }
        let main_dist = field.road(wx, wz).0;
        let step = if main_dist < CONNECTING_ROAD_JUNCTION_ZONE_M {
            CONNECTING_ROAD_JUNCTION_STEP_M
        } else {
            CONNECTING_ROAD_STEP_M
        };
        let next_s = (s + step).min(horiz_len);
        s = if horiz_len - next_s < 0.05 {
            horiz_len
        } else {
            next_s
        };
    }
    if pts.len() < 2 {
        return Vec::new();
    }
    let mut out = Vec::with_capacity(pts.len());
    let mut dist_m = 0.0_f64;
    for i in 0..pts.len() {
        if i > 0 {
            dist_m += f64::from(pts[i].distance_to(pts[i - 1]));
        }
        let delta = if i == 0 {
            pts[1] - pts[0]
        } else if i + 1 == pts.len() {
            pts[i] - pts[i - 1]
        } else {
            pts[i + 1] - pts[i - 1]
        };
        let tangent = if delta.length_squared() > 1.0e-8 {
            delta.normalized()
        } else {
            Vector3::new(dir_x, 0.0, dir_z)
        };
        out.push(CenterSample {
            distance_m: dist_m,
            position: pts[i],
            tangent,
        });
    }
    out
}

/// Pure-Rust connecting road ribbon mesh whose every vertex queries `(main_dist, main_bed_y)`
/// at its exact world `(wx, wz)` so cobble and gravel driveways stay strictly tucked beneath
/// the main paved asphalt & white edge stripes across steep grades, curves, and oblique angles.
#[must_use]
pub(crate) fn connecting_road_ribbon_data(
    field: &Field,
    course: Option<&Course>,
    site: &PlacedLandmark,
    samples: &[CenterSample],
    width_m: f32,
) -> crate::world::bake::MeshData {
    if samples.len() < 2 {
        return crate::world::bake::MeshData::default();
    }
    let points: Vec<crate::world::bake::CenterPoint> = samples
        .iter()
        .map(|s| crate::world::bake::CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect();
    let mut data = crate::world::bake::build_road_ribbon_data(&points, width_m, None);
    for (pos, uv) in data.positions.iter_mut().zip(&data.uvs) {
        let (wx, wz) = child_world_xz(site, pos[0], pos[2]);
        let drop = connecting_road_cross_drop(uv[0]);
        let wy = connecting_road_surface_y(field, course, wx, wz) - drop;
        pos[1] = wy - site.ground_y;
    }
    data
}

/// Build a real road ribbon (cobble side-street/alley or rural gravel driveway)
/// tucked strictly underneath the banked main road deck inside `<= 2.65 m` and smoothly
/// emerging onto `field.height(wx, wz) + 0.04` outside `4.40 m`.
pub(crate) fn build_connecting_road(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    cobble: bool,
    width_m: f32,
    start_local: Vector3,
    end_local: Vector3,
) {
    let samples = connecting_road_samples(
        placer.field,
        Some(placer.course),
        placer.site,
        start_local,
        end_local,
    );
    if samples.len() < 2 {
        return;
    }
    let data = connecting_road_ribbon_data(
        placer.field,
        Some(placer.course),
        placer.site,
        &samples,
        width_m,
    );
    if data.positions.is_empty() {
        return;
    }
    let mesh = crate::mesh_util::upload_mesh(&data);
    let material = if cobble {
        road::road_cobble_material(placer.catalog, placer.theme)
    } else if placer.theme.ground_style == "salt_playa" {
        road::road_salt_material(placer.catalog, placer.theme)
    } else {
        road::road_gravel_material(placer.catalog, placer.theme)
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, &material);
    placer.root.add_child(&node);
    crate::world::shadows::apply(&mut node, pp_world::ShadowKind::Road);
}

/// Connect `end_local` directly back to the main road edge (`road_dist ≈ 2.2 m`)
/// with a real cobble or gravel road ribbon.
pub(crate) fn connect_to_main_road(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    cobble: bool,
    width_m: f32,
    end_local: Vector3,
    dir_local: Option<(f32, f32)>,
) {
    let Some(start_local) = road_edge_local_from(placer.field, placer.site, end_local, dir_local)
    else {
        return;
    };
    build_connecting_road(placer, name, cobble, width_m, start_local, end_local);
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn build_tiled_run(
    placer: &mut LandmarkPlacer<'_>,
    openings: &KitWallOpenings,
    prefix: &str,
    spec: TileSpec,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    let step = spec.step;
    let len = (dir_x * dir_x + dir_z * dir_z).sqrt();
    let (dx, dz) = if len > f32::EPSILON {
        (dir_x / len, dir_z / len)
    } else {
        (1.0, 0.0)
    };
    let yaw = (-dz).atan2(dx);
    let mut spawned = Vec::with_capacity(count);
    for i in 0..count {
        let along = step * (i as f32 + 0.5);
        let tile_x = start.x + dx * along;
        let tile_z = start.z + dz * along;
        spawned.push(
            !openings.skip_tile(tile_x, tile_z, dir_x, dir_z)
                && spawn_manifest_prop(
                    placer,
                    &format!("{prefix}{i}"),
                    spec.asset_id,
                    Vector3::new(tile_x, start.y, tile_z),
                    yaw,
                    1.0,
                    spec.follows_terrain.then_some(step),
                ),
        );
    }
    if let Some(post_id) = spec.end_post_id {
        let post_span = spec.follows_terrain.then_some(0.0);
        if !openings.skip_tile(start.x, start.z, dir_x, dir_z) {
            spawn_manifest_prop(
                placer,
                &format!("{prefix}PostA"),
                post_id,
                start,
                yaw,
                1.0,
                post_span,
            );
        }
        let end = Vector3::new(
            start.x + dx * step * count as f32,
            start.y,
            start.z + dz * step * count as f32,
        );
        let end_closed = !openings.skip_tile(end.x, end.z, dir_x, dir_z)
            && spawn_manifest_prop(
                placer,
                &format!("{prefix}PostB"),
                post_id,
                end,
                yaw,
                1.0,
                post_span,
            );
        // Each fence tile carries only its start post, so cap any tile whose
        // far end has neither a following tile nor the end post.
        spawned.push(end_closed);
        for (i, pair) in spawned.windows(2).enumerate() {
            if pair == [true, false] {
                let along = step * (i + 1) as f32;
                spawn_manifest_prop(
                    placer,
                    &format!("{prefix}Post{i}"),
                    post_id,
                    Vector3::new(start.x + dx * along, start.y, start.z + dz * along),
                    yaw,
                    1.0,
                    post_span,
                );
            }
        }
    }
}

pub(crate) fn build_fence_run(
    placer: &mut LandmarkPlacer<'_>,
    openings: &KitWallOpenings,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(
        placer, openings, prefix, FENCE_TILE, start, dir_x, dir_z, count,
    );
}

pub(crate) fn build_fence_pen(
    placer: &mut LandmarkPlacer<'_>,
    openings: &KitWallOpenings,
    prefix: &str,
    cols: usize,
    rows: usize,
    gate_col: Option<usize>,
) {
    let step = FENCE_TILE.step;
    let w = cols as f32 * step;
    let d = rows as f32 * step;
    let half_w = w * 0.5;
    let half_d = d * 0.5;
    let south = Vector3::new(-half_w, 0.0, half_d);
    if let Some(gate) = gate_col {
        if gate > 0 {
            build_fence_run(
                placer,
                openings,
                &format!("{prefix}S"),
                south,
                1.0,
                0.0,
                gate,
            );
        }
        if gate < cols {
            let gate_x = south.x + step * (gate as f32 + 0.5);
            spawn_manifest_prop(
                placer,
                &format!("{prefix}Gate"),
                "pp_fence_gate",
                Vector3::new(gate_x, south.y, south.z),
                0.0,
                1.0,
                Some(step),
            );
        }
        if gate + 1 < cols {
            let skip = step * (gate as f32 + 1.0);
            build_fence_run(
                placer,
                openings,
                &format!("{prefix}Sg"),
                Vector3::new(south.x + skip, south.y, south.z),
                1.0,
                0.0,
                cols - gate - 1,
            );
        }
    } else {
        build_fence_run(
            placer,
            openings,
            &format!("{prefix}S"),
            south,
            1.0,
            0.0,
            cols,
        );
    }
    build_fence_run(
        placer,
        openings,
        &format!("{prefix}N"),
        Vector3::new(-half_w, 0.0, -half_d),
        1.0,
        0.0,
        cols,
    );
    build_fence_run(
        placer,
        openings,
        &format!("{prefix}W"),
        Vector3::new(-half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
    build_fence_run(
        placer,
        openings,
        &format!("{prefix}E"),
        Vector3::new(half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
}

pub(crate) fn build_stone_wall_run(
    placer: &mut LandmarkPlacer<'_>,
    openings: &KitWallOpenings,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(
        placer,
        openings,
        prefix,
        STONE_WALL_TILE,
        start,
        dir_x,
        dir_z,
        count,
    );
}

/// `pp_stone_wall` tiles every six metres along local `+Z` (village lane walls).
pub(crate) fn build_village_wall_run(
    placer: &mut LandmarkPlacer<'_>,
    openings: &KitWallOpenings,
    prefix: &str,
    x: f32,
    z_start: f32,
    z_end: f32,
) {
    const TILE_M: f32 = 6.0;
    const WALL_YAW: f32 = std::f32::consts::FRAC_PI_2;
    let mut index = 0usize;
    let mut z = z_start;
    while z < z_end - TILE_M * 0.25 {
        let tile_z = z + TILE_M * 0.5;
        if !openings.skip_tile(x, tile_z, 0.0, 1.0) {
            manifest_prop(
                placer,
                &format!("{prefix}{index}"),
                "pp_stone_wall",
                Vector3::new(x, 0.0, tile_z),
                WALL_YAW,
                1.0,
            );
        }
        z += TILE_M;
        index += 1;
    }
}

pub(crate) fn wheat_cluster(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    x: f32,
    z: f32,
    yaw: f32,
) {
    for (i, (ox, oz)) in [(0.0, 0.0), (1.2, 0.8), (-0.9, 1.1), (1.5, -0.6)]
        .iter()
        .enumerate()
    {
        manifest_prop(
            placer,
            &format!("{prefix}{i}"),
            "pp_wheat",
            Vector3::new(x + ox, 0.0, z + oz),
            yaw + i as f32 * 0.3,
            1.65,
        );
    }
}

pub(crate) fn reeds_cluster(placer: &mut LandmarkPlacer<'_>, prefix: &str, x: f32, z: f32) {
    for (i, (ox, oz)) in [(0.0_f32, 0.0), (1.4, 0.9), (-1.1, 1.2)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("{prefix}{i}"),
            "pp_reeds",
            Vector3::new(x + ox, 0.0, z + oz),
            i as f32 * 0.35,
            1.0,
        );
    }
}
