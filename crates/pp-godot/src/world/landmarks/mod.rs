//! Landmarks the rider can aim at along the course.
//!
//! The places come from [`pp_world::place_landmarks`].

mod compose;
mod kits;
mod placer;
mod requests;
pub(crate) mod stream;
mod visibility;

use kits::kit_library;

use godot::obj::Gd;
use godot::prelude::*;
use pp_course::Course;
use pp_world::{GroundQuery, LandmarkRequest, PlacedLandmark, place_landmarks};

use crate::assets::Catalog;
use crate::theme::Theme;
use crate::world::terrain::Field;

use placer::CONNECTING_ROAD_EDGE_DIST_M;

pub(crate) use requests::requests_for_theme;

#[cfg(test)]
pub(crate) use compose::site_seed;
#[cfg(test)]
pub(crate) use placer::{
    CONNECTING_ROAD_BRANCH_MARGIN_M, CONNECTING_ROAD_EMERGE_END_M, CONNECTING_ROAD_RIVER_MARGIN_M,
    CONNECTING_ROAD_TERRAIN_LIFT_M, connecting_road_ribbon_data, connecting_road_samples,
    connecting_road_surface_y, paving_prop_allowed, paving_slab_footprint_ground_y,
    road_edge_local_from, sidewalk_curb_local_z,
};

#[allow(unused_imports)] // re-exported for landmark unit tests via `super::*`
pub(crate) use pp_world::landmark_layout::{
    GONDOLA_PYLON_FOOTPRINT_M, GONDOLA_PYLON_STEP_M, NearestRiverBank, RIVER_DOCK_MAX_RIVER_DIST_M,
    ROAD_CORRIDOR_CLEARANCE_M, WATER_TABLE_LANDMARK_DRY_MARGIN_M, WATER_TABLE_SHORE_END_M,
    WATER_TABLE_SHORE_START_M, WATER_TABLE_SHORE_STEP_M, child_clears_road_with, child_world_xz,
    find_dry_willow_local, gondola_cableway_plan, is_aquatic_landmark_prop, is_below_water_table,
    landmark_prop_water_allowed, nearest_river_bank, oasis_shoreline_reed_locals,
    world_to_site_local_xz,
};

/// Minimum elevation above [`Field::water_table_y`] required across an auto-placed
/// countryside landmark's centre and footprint probes so herds, fences, and villages
/// never spawn in a lake or on tiny submerged/waterlogged spits, metres.
pub(crate) const WATER_TABLE_AUTO_SITE_DRY_MARGIN_M: f32 = 0.60;

/// River clearance margin for auto-placed countryside landmark footprints when a flat
/// water table is active, metres.
const WATER_TABLE_AUTO_SITE_RIVER_MARGIN_M: f32 = 2.0;

/// Default footprint probe radius used while filtering auto-placed candidate sites
/// inside [`pp_world::place_landmarks`], metres.
const WATER_TABLE_CANDIDATE_PROBE_RADIUS_M: f32 = 14.0;

/// Whether an auto-placed countryside landmark site at `(wx, wz)` with radius `footprint_m`
/// sits on continuous dry ground above `water_table_y + WATER_TABLE_AUTO_SITE_DRY_MARGIN_M`
/// and clear of authored rivers.
#[must_use]
pub(crate) fn auto_landmark_site_dry(field: &Field, wx: f32, wz: f32, footprint_m: f32) -> bool {
    if field.water_table_y().is_none() {
        return true;
    }
    let point_dry = |px: f32, pz: f32| -> bool {
        !field.is_in_river(px, pz, WATER_TABLE_AUTO_SITE_RIVER_MARGIN_M)
            && !is_below_water_table(
                field,
                field.height(px, pz),
                WATER_TABLE_AUTO_SITE_DRY_MARGIN_M,
            )
    };
    if !point_dry(wx, wz) {
        return false;
    }
    let outer_r = footprint_m.clamp(6.0, 32.0);
    let inner_r = outer_r * 0.5;
    for r in [inner_r, outer_r] {
        for i in 0..8 {
            let angle = (i as f32) * std::f32::consts::FRAC_PI_4;
            let (sin_a, cos_a) = angle.sin_cos();
            if !point_dry(wx + r * cos_a, wz + r * sin_a) {
                return false;
            }
        }
    }
    true
}

/// Extra clearance beyond half a landmark's footprint from any authored fake branch road
/// centerline so auto-placed pastures, herds, and farms never overlap a branch road, metres.
pub(crate) const AUTO_LANDMARK_BRANCH_CLEARANCE_M: f32 = 8.0;
/// Minimum branch-road clearance used while probing candidate sites before the specific
/// landmark's footprint is known, metres.
const BRANCH_CANDIDATE_CLEARANCE_M: f32 = 16.0;
/// Whether an auto-placed landmark site at `(wx, wz)` with `footprint_m` sits cleanly
/// separated from every authored fake branch road (`>= footprint_m * 0.5 + 8.0 m`).
#[must_use]
pub(crate) fn auto_landmark_site_clear_of_branch_roads(
    field: &Field,
    wx: f32,
    wz: f32,
    footprint_m: f32,
) -> bool {
    if field.branch_roads().is_empty() {
        return true;
    }
    field.branch_road_distance(wx, wz) >= footprint_m * 0.5 + AUTO_LANDMARK_BRANCH_CLEARANCE_M
}

/// [`GroundQuery`] adapter that rejects wet/waterlogged candidate sites and sites
/// overlapping authored fake branch roads during auto-placement (`stand_off`, `vista_point`)
/// while leaving authored pinned landmarks untouched.
struct DryLandmarkGround<'a> {
    field: &'a Field,
    probe_radius_m: f32,
}

impl GroundQuery for DryLandmarkGround<'_> {
    fn height(&self, x: f32, z: f32) -> f32 {
        self.field.height(x, z)
    }

    fn road_distance(&self, x: f32, z: f32) -> f32 {
        if !auto_landmark_site_dry(self.field, x, z, self.probe_radius_m) {
            return 0.0;
        }
        if !self.field.branch_roads().is_empty()
            && self.field.branch_road_distance(x, z) < BRANCH_CANDIDATE_CLEARANCE_M
        {
            return 0.0;
        }
        GroundQuery::road_distance(self.field, x, z)
    }
}

/// Whether landmark `id` spans directly across the road carriageway (`local_x = 0, local_z = 0`).
#[must_use]
pub(crate) fn is_spanning_landmark_id(id: &str) -> bool {
    kit_library().get(id).is_some_and(|kit| kit.spans_road)
}

/// Plan landmark sites for `course`, filtering out wet auto-placed countryside sites
/// whenever `field.water_table_y()` is set and keeping auto-placed sites clear of
/// authored fake `field.branch_roads()`.
#[must_use]
pub(crate) fn plan_landmarks_for_field(
    course: &Course,
    seed: u32,
    requests: &[LandmarkRequest],
    field: &Field,
) -> Vec<PlacedLandmark> {
    let dry_ground = DryLandmarkGround {
        field,
        probe_radius_m: WATER_TABLE_CANDIDATE_PROBE_RADIUS_M,
    };
    let mut placed = place_landmarks(course, seed, requests, &dry_ground);
    if field.water_table_y().is_some() || !field.branch_roads().is_empty() {
        let pinned: Vec<(&str, f64)> = course
            .landmarks()
            .iter()
            .map(|pin| {
                (
                    pin.id.as_str(),
                    pin.distance_m.clamp(0.0, course.length_m()),
                )
            })
            .collect();
        placed.retain(|site| {
            let is_pinned = pinned
                .iter()
                .any(|&(id, dist)| id == site.id && (dist - site.distance_m).abs() <= 0.5);
            if is_pinned || is_spanning_landmark_id(&site.id) {
                return true;
            }
            auto_landmark_site_dry(field, site.x, site.z, site.footprint_m)
                && auto_landmark_site_clear_of_branch_roads(field, site.x, site.z, site.footprint_m)
        });
    }
    placed
}

/// Zero lateral offset on the carriageway centreline, road elevation `road_y`, yaw
/// perpendicular to tangent, optional minimum footprint.
fn align_site_to_centerline(
    course: &Course,
    site: &mut PlacedLandmark,
    min_footprint_m: Option<f32>,
) {
    let d = site.distance_m.clamp(0.0, course.length_m());
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let tlen = tangent[0].hypot(tangent[2]);
    let (tx, tz) = if tlen > 1.0e-4 {
        (tangent[0] / tlen, tangent[2] / tlen)
    } else {
        (0.0, -1.0)
    };
    site.x = pos[0];
    site.z = pos[2];
    site.ground_y = pos[1];
    site.yaw = (-tx).atan2(-tz);
    site.pad = None;
    if let Some(min) = min_footprint_m {
        site.footprint_m = site.footprint_m.max(min);
    }
}

/// Load `res://kits/*.json` on the main thread before a background course-load worker reads it.
pub(crate) fn prewarm_kits() {
    let _ = kit_library();
}

/// Flush street gutter bands from authored `street` kit ops on placed landmarks.
pub(crate) fn road_gutter_coverage(
    course: &Course,
    placed: &[PlacedLandmark],
) -> pp_world_mesh::RoadGutterCoverage {
    pp_world_mesh::RoadGutterCoverage::collect(course, placed, |site| {
        kit_library()
            .get(&site.id)
            .and_then(|kit| kit.street_layout())
    })
}

/// Choose sites and level pads into `field` before the ground mesh is built.
pub fn prepare(course: &Course, field: &mut Field, theme: &Theme) -> Vec<PlacedLandmark> {
    let requests = requests_for_theme(theme);
    let mut placed = plan_landmarks_for_field(course, theme.seed, &requests, field);
    for site in &mut placed {
        if let Some(kit) = kit_library().get(&site.id) {
            kit.fit_pen_off_road(course, field, site);
            if kit.skip_terrain_pad || kit.spans_road {
                site.pad = None;
            }
            if kit.snap_to_centerline {
                align_site_to_centerline(course, site, kit.min_footprint_m);
            }
        }
        if let Some(min_radius) = landmark_pad_radius_m(&site.id) {
            let radius = site.pad.map_or(min_radius, |pad| pad.2.max(min_radius));
            site.pad = Some((site.x, site.z, radius, site.ground_y));
        }
    }
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    placed
}

/// Tight street-front clearance for bilateral ride-through town landmarks.
pub(crate) const URBAN_CORRIDOR_CLEARANCE_M: f32 = 3.8;

/// Street-front clearance for flagship alpine resort villages so no chalet or lodge clips the road.
#[allow(dead_code)] // landmark unit tests; kits carry `clearance_m` at runtime.
pub(crate) const ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M: f32 = 5.5;

/// Minimum dry clearance above [`Field::water_table_y`] for a dock's gravel connecting spur, metres.
pub(crate) const WATER_TABLE_DOCK_LANDING_MARGIN_M: f32 = 0.25;

/// Shoreward offset behind the `pp_dock_boat` origin where its granite bank abutment ends, metres.
const WATER_TABLE_DOCK_ABUTMENT_BACK_M: f32 = 0.8;

/// First open water-table shoreline crossing probed outward from the road along a
/// landmark site's outward `+Z` side direction.
#[derive(Clone, Copy, Debug)]
pub(crate) struct WaterTableShoreline {
    pub shore_x: f32,
    pub shore_z: f32,
    pub water_y: f32,
    pub shore_local_z: f32,
    /// World yaw aiming glTF `-Z` straight out over the water (matching `build_river_dock`).
    pub dock_yaw: f32,
    /// Site-local `z` of the dry dock landing strictly above `water_y + 0.25 m`.
    pub landing_local_z: f32,
    pub probe_start_local_z: f32,
    pub probe_end_local_z: f32,
}

/// Probe outward along `site`'s `+Z` side direction at `local_x` in `1.5 m` steps,
/// returning the linearly interpolated site-local `z` of the first dry-to-wet crossing
/// where `field.height(wx, wz) <= wy`.
#[must_use]
pub(crate) fn probe_water_table_crossing_local_z(
    field: &Field,
    site: &PlacedLandmark,
    wy: f32,
    local_x: f32,
    start_lz: f32,
    end_lz: f32,
) -> Option<f32> {
    let (wx0, wz0) = child_world_xz(site, local_x, start_lz);
    let mut prev_lz = start_lz;
    let mut prev_h = field.height(wx0, wz0);
    if !prev_h.is_finite() || prev_h <= wy {
        return None;
    }

    let mut offset = WATER_TABLE_SHORE_STEP_M;
    while start_lz + offset <= end_lz + WATER_TABLE_SHORE_STEP_M - 0.01 {
        let lz = (start_lz + offset).min(end_lz);
        let (wx, wz) = child_world_xz(site, local_x, lz);
        let h = field.height(wx, wz);
        if h.is_finite() && h <= wy {
            let denom = prev_h - h;
            let frac = if denom > 1.0e-5 {
                ((prev_h - wy) / denom).clamp(0.0, 1.0)
            } else {
                0.5
            };
            return Some(prev_lz + (lz - prev_lz) * frac);
        }
        if lz >= end_lz {
            break;
        }
        if h.is_finite() {
            prev_lz = lz;
            prev_h = h;
        }
        offset += WATER_TABLE_SHORE_STEP_M;
    }
    None
}

/// Locate the open water-table shoreline outward from the road along `site`'s `+Z`
/// direction (`8.0..=75.0 m` in `1.5 m` steps) when `field.water_table_y()` is set.
#[must_use]
pub(crate) fn water_table_shoreline(
    field: &Field,
    site: &PlacedLandmark,
) -> Option<WaterTableShoreline> {
    let wy = field.water_table_y()?;
    let (road_center_lz, road_edge_lz) = if let Some(edge) =
        placer::road_edge_local_from(field, site, Vector3::ZERO, Some((0.0, -1.0)))
    {
        let (ewx, ewz) = child_world_xz(site, edge.x, edge.z);
        let edge_dist = field.road_segment_distance(ewx, ewz);
        (edge.z - edge_dist, edge.z)
    } else {
        (0.0, CONNECTING_ROAD_EDGE_DIST_M)
    };
    let probe_start_local_z = road_center_lz + WATER_TABLE_SHORE_START_M;
    let probe_end_local_z = road_center_lz + WATER_TABLE_SHORE_END_M;

    let shore_local_z = probe_water_table_crossing_local_z(
        field,
        site,
        wy,
        0.0,
        probe_start_local_z,
        probe_end_local_z,
    )?;
    let (shore_x, shore_z) = child_world_xz(site, 0.0, shore_local_z);
    let (out_x, out_z) = site.yaw.sin_cos();
    // `pp_dock_boat` juts waterward along glTF `-Z`; aim `-Z` straight out over the water
    // (`+Z` granite abutment shoreward toward the road), matching the river-bank convention.
    let dock_yaw = (-out_x).atan2(-out_z);

    let mut landing_local_z = (shore_local_z - WATER_TABLE_DOCK_ABUTMENT_BACK_M).max(road_edge_lz);
    while landing_local_z > road_edge_lz {
        let (lwx, lwz) = child_world_xz(site, 0.0, landing_local_z);
        if field.height(lwx, lwz) > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M {
            break;
        }
        landing_local_z = (landing_local_z - 0.25).max(road_edge_lz);
    }

    Some(WaterTableShoreline {
        shore_x,
        shore_z,
        water_y: wy,
        shore_local_z,
        dock_yaw,
        landing_local_z,
        probe_start_local_z,
        probe_end_local_z,
    })
}

/// Hard road-corridor invariant: non-spanning landmark props must never encroach on the road or shoulder.
#[must_use]
pub(crate) fn child_clears_road(field: &Field, wx: f32, wz: f32, footprint_radius_m: f32) -> bool {
    child_clears_road_with(field, wx, wz, ROAD_CORRIDOR_CLEARANCE_M, footprint_radius_m)
}

#[must_use]
pub(crate) fn landmark_clearance_m(id: &str, spans_road: bool) -> f32 {
    if spans_road {
        return ROAD_CORRIDOR_CLEARANCE_M;
    }
    kit_library()
        .get(id)
        .and_then(|kit| kit.clearance_m)
        .unwrap_or(ROAD_CORRIDOR_CLEARANCE_M)
}

/// Minimum level terrain pad radius guaranteed during [`prepare`] for alpine hero landmarks,
/// metres. `Field::with_pads` protects the carriageway (`4.2..6.2 m`) automatically.
#[must_use]
pub(crate) fn landmark_pad_radius_m(id: &str) -> Option<f32> {
    kit_library().get(id).and_then(|kit| kit.pad_radius_m)
}

/// One landmark site for incremental staging upload.
#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_site(
    group: &mut Gd<Node3D>,
    course: &Course,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    ground_plan: &pp_world::GroundPlan,
    theme: &Theme,
    catalog: &Catalog,
) -> compose::LandmarkComposeResult {
    let composed = compose::spawn_one(
        group,
        course,
        site,
        index,
        field,
        ground_plan,
        theme,
        catalog,
    );
    let site_name = format!("Landmark_{}_{index}", site.id);
    if let Some(root) = group.try_get_node_as::<Node3D>(site_name.as_str()) {
        visibility::apply_site_ranges(&root);
    }
    godot_print!(
        "PENGUIN_PASS_LANDMARK id={} dist={:.0} x={:.1} z={:.1} yaw={:.2}",
        site.id,
        site.distance_m,
        site.x,
        site.z,
        site.yaw
    );
    composed
}

#[cfg(test)]
mod tests;
