//! Godot-free landmark site math, river bank queries, and dry-shore probing.

use pp_ground::Field;

use crate::landmarks::PlacedLandmark;

/// Spacing between consecutive alpine gondola pylons marching uphill from a terminal, metres.
pub const GONDOLA_PYLON_STEP_M: f32 = 42.0;
/// Footprint clearance radius for `pp_gondola_pylon`, metres.
pub const GONDOLA_PYLON_FOOTPRINT_M: f32 = 4.5;

/// Default road-corridor clearance for countryside landmark props, metres.
pub const ROAD_CORRIDOR_CLEARANCE_M: f32 = 7.5;

const BRANCH_PROP_CLEARANCE_M: f32 = 4.5;

/// Minimum elevation above [`Field::water_table_y`] for terrestrial landmark props, metres.
pub const WATER_TABLE_LANDMARK_DRY_MARGIN_M: f32 = 0.45;

const WATER_TABLE_REEDS_MIN_OFFSET_M: f32 = -0.35;
const WATER_TABLE_REEDS_MAX_OFFSET_M: f32 = 0.55;

/// Outward shoreline probe bounds along a road edge normal, metres.
/// Outward shoreline probe start along a road-edge normal, metres.
pub const WATER_TABLE_SHORE_START_M: f32 = 8.0;
/// Outward shoreline probe end along a road-edge normal, metres.
pub const WATER_TABLE_SHORE_END_M: f32 = 75.0;
/// Step size while probing toward open water, metres.
pub const WATER_TABLE_SHORE_STEP_M: f32 = 1.5;

/// Maximum distance from a `river_dock` site to an authored river polyline, metres.
pub const RIVER_DOCK_MAX_RIVER_DIST_M: f32 = 40.0;

/// World-space `(x, z)` of a child prop offset inside a landmark site rotated by `site.yaw`.
#[must_use]
pub fn child_world_xz(site: &PlacedLandmark, local_x: f32, local_z: f32) -> (f32, f32) {
    let (sin_y, cos_y) = site.yaw.sin_cos();
    (
        site.x + local_x * cos_y + local_z * sin_y,
        site.z - local_x * sin_y + local_z * cos_y,
    )
}

/// Inverse of [`child_world_xz`].
#[must_use]
pub fn world_to_site_local_xz(site: &PlacedLandmark, wx: f32, wz: f32) -> (f32, f32) {
    let dx = wx - site.x;
    let dz = wz - site.z;
    let (sin_y, cos_y) = site.yaw.sin_cos();
    (dx * cos_y - dz * sin_y, dx * sin_y + dz * cos_y)
}

/// Whether elevation `y` is at or below the flat water table plus `margin_m`.
#[must_use]
pub fn is_below_water_table(field: &Field, y: f32, margin_m: f32) -> bool {
    field.water_table_y().is_some_and(|wy| y <= wy + margin_m)
}

/// Whether `id` is an aquatic or water-edge prop allowed at the waterline.
#[must_use]
pub fn is_aquatic_landmark_prop(id: &str) -> bool {
    matches!(
        id,
        "pp_dock_boat"
            | "pp_boat_fishing"
            | "pp_boat_skiff"
            | "pp_ferry_boat"
            | "pp_ferry_pier"
            | "pp_boathouse"
            | "pp_fjord_stack_a"
            | "pp_fjord_stack_b"
            | "pp_sea_stack_a"
            | "pp_watermill"
            | "pp_reeds"
            | "pp_quay_wall"
            | "pp_seawall"
            | "pp_cargo_bollard"
            | "pp_harbour_beacon"
    )
}

/// Whether landmark prop `id` is allowed at ground elevation `ground_y`.
#[must_use]
pub fn landmark_prop_water_allowed(field: &Field, id: &str, ground_y: f32) -> bool {
    let Some(wy) = field.water_table_y() else {
        return true;
    };
    if id == "pp_reeds" {
        return (wy + WATER_TABLE_REEDS_MIN_OFFSET_M..=wy + WATER_TABLE_REEDS_MAX_OFFSET_M)
            .contains(&ground_y);
    }
    if is_aquatic_landmark_prop(id) {
        return true;
    }
    !is_below_water_table(field, ground_y, WATER_TABLE_LANDMARK_DRY_MARGIN_M)
}

/// Whether a prop footprint at world `(wx, wz)` clears the road and branch corridors.
#[must_use]
pub fn child_clears_road_with(
    field: &Field,
    wx: f32,
    wz: f32,
    clearance_m: f32,
    footprint_radius_m: f32,
) -> bool {
    let radius = footprint_radius_m.max(0.0);
    field.road_segment_distance(wx, wz) >= clearance_m + radius
        && field.branch_road_distance(wx, wz) >= BRANCH_PROP_CLEARANCE_M + radius
}

/// Closest authored river bank sample for river-snapped landmarks.
#[derive(Clone, Copy, Debug)]
pub struct NearestRiverBank {
    /// River centerline x at the closest point.
    pub center_x: f32,
    /// River centerline z at the closest point.
    pub center_z: f32,
    /// Interpolated water surface height.
    pub water_y: f32,
    /// Authored river width.
    pub width_m: f32,
    /// Unit vector along river flow.
    pub flow_x: f32,
    /// Unit vector along river flow.
    pub flow_z: f32,
    /// Unit horizontal normal from river center toward the query point.
    pub to_site_x: f32,
    /// Unit horizontal normal from river center toward the query point.
    pub to_site_z: f32,
}

/// Closest authored river centerline sample within `max_dist_m` of `(query_x, query_z)`.
#[must_use]
pub fn nearest_river_bank(
    field: &Field,
    query_x: f32,
    query_z: f32,
    max_dist_m: f32,
) -> Option<NearestRiverBank> {
    let mut best_dist_sq = max_dist_m * max_dist_m;
    let mut best: Option<NearestRiverBank> = None;

    for river in field.rivers() {
        if river.points.len() < 2 {
            continue;
        }
        for window in river.points.windows(2) {
            let p0 = &window[0];
            let p1 = &window[1];
            let ax = p1.x - p0.x;
            let az = p1.z - p0.z;
            let len_sq = ax * ax + az * az;
            if len_sq <= 1.0e-12 || !len_sq.is_finite() {
                continue;
            }
            let t = (((query_x - p0.x) * ax + (query_z - p0.z) * az) / len_sq).clamp(0.0, 1.0);
            let cx = p0.x + t * ax;
            let cz = p0.z + t * az;
            let dx = query_x - cx;
            let dz = query_z - cz;
            let dist_sq = dx * dx + dz * dz;
            if dist_sq < best_dist_sq {
                best_dist_sq = dist_sq;
                let seg_len = len_sq.sqrt();
                let flow_x = ax / seg_len;
                let flow_z = az / seg_len;
                let dist = dist_sq.sqrt();
                let (to_site_x, to_site_z) = if dist > 1.0e-4 {
                    (dx / dist, dz / dist)
                } else {
                    (-flow_z, flow_x)
                };
                best = Some(NearestRiverBank {
                    center_x: cx,
                    center_z: cz,
                    water_y: p0.water_y + t * (p1.water_y - p0.water_y),
                    width_m: river.width_m,
                    flow_x,
                    flow_z,
                    to_site_x,
                    to_site_z,
                });
            }
        }
    }

    best
}

/// Nudge `(local_x, local_z)` to dry ground above the water table when needed.
#[must_use]
pub fn find_dry_willow_local(
    field: &Field,
    site: &PlacedLandmark,
    local: (f32, f32),
    clearance_m: f32,
    footprint_radius_m: f32,
    existing_local: &[(f32, f32)],
) -> Option<(f32, f32)> {
    const MIN_TREE_SEP_SQ: f32 = 4.0 * 4.0;
    const PROBE_RADII_M: [f32; 8] = [2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0, 18.0];
    const RING_STEPS: usize = 16;

    let (local_x, local_z) = local;
    let point_ok = |lx: f32, lz: f32| -> Option<f32> {
        if existing_local
            .iter()
            .any(|&(ex, ez)| (lx - ex) * (lx - ex) + (lz - ez) * (lz - ez) < MIN_TREE_SEP_SQ)
        {
            return None;
        }
        let (wx, wz) = child_world_xz(site, lx, lz);
        if !child_clears_road_with(field, wx, wz, clearance_m, footprint_radius_m) {
            return None;
        }
        let gy = field.height(wx, wz);
        if field.water_table_y().is_some()
            && (is_below_water_table(field, gy, WATER_TABLE_LANDMARK_DRY_MARGIN_M)
                || field.is_in_river(wx, wz, 0.5))
        {
            return None;
        }
        Some(gy)
    };

    if point_ok(local_x, local_z).is_some() {
        return Some((local_x, local_z));
    }
    field.water_table_y()?;

    for &r in &PROBE_RADII_M {
        let mut best: Option<(f32, f32, f32)> = None;
        for step in 0..RING_STEPS {
            let theta = (step as f32) * (std::f32::consts::TAU / RING_STEPS as f32);
            let lx = local_x + r * theta.sin();
            let lz = local_z - r * theta.cos();
            let Some(gy) = point_ok(lx, lz) else {
                continue;
            };
            if best.is_none_or(|(_, _, best_y)| gy < best_y) {
                best = Some((lx, lz, gy));
            }
        }
        if let Some((lx, lz, _)) = best {
            return Some((lx, lz));
        }
    }
    None
}

/// Choose the best uphill cableway direction for a gondola terminal site.
#[must_use]
pub fn gondola_cableway_plan(field: &Field, site: &PlacedLandmark) -> (f32, Vec<(f32, f32, f32)>) {
    const FAN_ANGLES: [f32; 5] = [-0.35, -0.18, 0.0, 0.18, 0.35];
    let mut best_yaw = std::f32::consts::PI;
    let mut best_pylons: Vec<(f32, f32, f32)> = Vec::new();
    let mut best_score: (usize, f32) = (0, f32::NEG_INFINITY);

    for angle in FAN_ANGLES {
        let (dx, dz) = angle.sin_cos();
        let yaw = (-dx).atan2(-dz);
        let mut pylons = Vec::with_capacity(3);
        let mut max_gain = f32::NEG_INFINITY;
        for step_i in 1..=3 {
            let dist = GONDOLA_PYLON_STEP_M * step_i as f32;
            let lx = dx * dist;
            let lz = dz * dist;
            let (wx, wz) = child_world_xz(site, lx, lz);
            if !child_clears_road_with(
                field,
                wx,
                wz,
                ROAD_CORRIDOR_CLEARANCE_M,
                GONDOLA_PYLON_FOOTPRINT_M,
            ) {
                break;
            }
            let wy = field.height(wx, wz);
            if !landmark_prop_water_allowed(field, "pp_gondola_pylon", wy) {
                break;
            }
            max_gain = max_gain.max(wy - site.ground_y);
            pylons.push((lx, lz, yaw));
        }
        let score = (pylons.len(), max_gain);
        if score.0 > best_score.0 || (score.0 == best_score.0 && score.1 > best_score.1) {
            best_score = score;
            best_yaw = yaw;
            best_pylons = pylons;
        }
    }

    (best_yaw, best_pylons)
}

/// Site-local reed points on a flat water-table shoreline outward from `edge_local`.
#[must_use]
pub fn oasis_shoreline_reed_locals(
    field: &Field,
    site: &PlacedLandmark,
    edge_local: (f32, f32),
    along_offsets: &[f32],
) -> Vec<(f32, f32)> {
    let Some(wy) = field.water_table_y() else {
        return Vec::new();
    };
    let (edge_local_x, edge_local_z) = edge_local;
    let edge_len = edge_local_x.hypot(edge_local_z);
    if edge_len <= 1.0e-4 {
        return Vec::new();
    }
    let out_x = -edge_local_x / edge_len;
    let out_z = -edge_local_z / edge_len;
    let along_x = -out_z;
    let along_z = out_x;

    let (edge_wx, edge_wz) = child_world_xz(site, edge_local_x, edge_local_z);
    let edge_road_dist = field.road_segment_distance(edge_wx, edge_wz);
    let center_lx = edge_local_x - out_x * edge_road_dist;
    let center_lz = edge_local_z - out_z * edge_road_dist;

    let mut out = Vec::with_capacity(along_offsets.len());
    for &along in along_offsets {
        let base_lx = center_lx + along_x * along;
        let base_lz = center_lz + along_z * along;
        let start_s = WATER_TABLE_SHORE_START_M;
        let end_s = WATER_TABLE_SHORE_END_M;
        let (wx0, wz0) = child_world_xz(site, base_lx + out_x * start_s, base_lz + out_z * start_s);
        let mut prev_s = start_s;
        let mut prev_h = field.height(wx0, wz0);
        if !prev_h.is_finite() || prev_h <= wy {
            continue;
        }
        let mut offset = WATER_TABLE_SHORE_STEP_M;
        while start_s + offset <= end_s + WATER_TABLE_SHORE_STEP_M - 0.01 {
            let s = (start_s + offset).min(end_s);
            let lx = base_lx + out_x * s;
            let lz = base_lz + out_z * s;
            let (wx, wz) = child_world_xz(site, lx, lz);
            let h = field.height(wx, wz);
            if h.is_finite() && h <= wy {
                let denom = prev_h - h;
                let frac = if denom > 1.0e-5 {
                    ((prev_h - wy) / denom).clamp(0.0, 1.0)
                } else {
                    0.5
                };
                let cross_s = prev_s + (s - prev_s) * frac;
                out.push((base_lx + out_x * cross_s, base_lz + out_z * cross_s));
                break;
            }
            if s >= end_s {
                break;
            }
            if h.is_finite() {
                prev_s = s;
                prev_h = h;
            }
            offset += WATER_TABLE_SHORE_STEP_M;
        }
    }
    out
}

/// Distance from main road centreline where connecting side-streets tuck under the edge, metres.
pub const CONNECTING_ROAD_EDGE_DIST_M: f32 = 2.2;
const CONNECTING_ROAD_RIVER_MARGIN_M: f32 = 0.8;
const CONNECTING_ROAD_BRANCH_MARGIN_M: f32 = 3.5;
const CONNECTING_ROAD_MAX_REACH_M: f32 = 85.0;
/// Road-centreline distance where `pp_sidewalk_slab` curb meets the outer shoulder, metres.
pub const SIDEWALK_CURB_ROAD_DIST_M: f32 = 3.55;

/// Site-local point for road-edge probing (Y ignored).
#[derive(Debug, Clone, Copy)]
pub struct LocalPoint {
    /// East offset in landmark space.
    pub x: f32,
    /// North offset in landmark space.
    pub z: f32,
}

/// Site-local `z` for the street-facing curb (`road_dist ≈ 3.55 m`), same rule as
/// `pp-godot` landmark sidewalk placement.
#[must_use]
pub fn sidewalk_curb_local_z(field: &Field, site: &PlacedLandmark) -> Option<f32> {
    road_edge_local_at_dist(
        field,
        site,
        LocalPoint { x: 0.0, z: 0.0 },
        Some((0.0, -1.0)),
        SIDEWALK_CURB_ROAD_DIST_M,
    )
    .map(|pt| pt.z)
}

/// Site-local point on the main road shoulder (`road_dist ≈ 2.2 m`) from `from`.
#[must_use]
pub fn road_edge_local_from(
    field: &Field,
    site: &PlacedLandmark,
    from: LocalPoint,
    dir_local: Option<(f32, f32)>,
) -> Option<LocalPoint> {
    road_edge_local_at_dist(field, site, from, dir_local, CONNECTING_ROAD_EDGE_DIST_M)
}

fn road_edge_local_at_dist(
    field: &Field,
    site: &PlacedLandmark,
    from: LocalPoint,
    dir_local: Option<(f32, f32)>,
    target_dist_m: f32,
) -> Option<LocalPoint> {
    let (start_wx, start_wz) = child_world_xz(site, from.x, from.z);
    if field.branch_road_distance(start_wx, start_wz) < CONNECTING_ROAD_BRANCH_MARGIN_M {
        return None;
    }
    let d0 = field.road_segment_distance(start_wx, start_wz);
    if !d0.is_finite() || d0 > CONNECTING_ROAD_MAX_REACH_M {
        return None;
    }
    if d0 <= target_dist_m {
        return Some(from);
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
            let lx = lx1 - from.x;
            let lz = lz1 - from.z;
            let len = lx.hypot(lz);
            if len <= 1.0e-4 {
                return None;
            }
            (lx / len, lz / len)
        }
    };

    let road_dist_at = |s: f32| -> f32 {
        let (wx, wz) = child_world_xz(site, from.x + dx * s, from.z + dz * s);
        field.road_segment_distance(wx, wz)
    };

    if road_dist_at(grad_step) >= d0 - 0.05 {
        return None;
    }

    let mut prev_s = 0.0_f32;
    let mut s = 1.0_f32;
    while s <= CONNECTING_ROAD_MAX_REACH_M + 0.01 {
        let probe = s.min(CONNECTING_ROAD_MAX_REACH_M);
        let (wx, wz) = child_world_xz(site, from.x + dx * probe, from.z + dz * probe);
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
            return Some(LocalPoint {
                x: from.x + dx * hi,
                z: from.z + dz * hi,
            });
        }
        if probe >= CONNECTING_ROAD_MAX_REACH_M {
            break;
        }
        prev_s = probe;
        s += 1.0;
    }
    None
}

/// FNV-style site seed (matches Godot landmark spawn).
#[must_use]
pub fn site_seed(site: &PlacedLandmark) -> u64 {
    let mut hash: u64 = 0x517C_C1B7_2722_0A95;
    for value in [
        u64::from(site.x.to_bits()),
        u64::from(site.z.to_bits()),
        site.distance_m.to_bits(),
    ] {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ value;
    }
    for byte in site.id.as_bytes() {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ u64::from(*byte);
    }
    hash
}
