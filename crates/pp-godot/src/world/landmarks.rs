//! Landmarks the rider can aim at along the course.
//!
//! The places come from [`pp_world::place_landmarks`].

use godot::classes::MeshInstance3D;
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::Course;
use pp_world::{
    AnimalSpecies, GroundQuery, LandmarkRequest, ObstacleDisc, PastureBounds, PlacedLandmark,
    SiteKind, place_landmarks,
};
use serde::Deserialize;

use crate::assets::Catalog;
use crate::road::{self, CenterSample};
use crate::theme::Theme;
use crate::world::animals;
use crate::world::terrain::Field;

#[derive(Deserialize)]
struct ThemeLandmarkFile {
    #[serde(default)]
    landmarks: Vec<ThemeLandmarkEntry>,
}

#[derive(Deserialize)]
struct ThemeLandmarkEntry {
    id: String,
    #[serde(default = "default_landmark_enabled")]
    enabled: bool,
    footprint_m: f32,
    road_m: f32,
    site: String,
    #[serde(default = "default_landmark_rarity")]
    rarity: f32,
    #[serde(default)]
    spans_road: bool,
}

fn default_landmark_enabled() -> bool {
    true
}

fn default_landmark_rarity() -> f32 {
    1.0
}

fn parse_site_kind(site: &str) -> SiteKind {
    match site {
        "bend" => SiteKind::Bend,
        "vista" => SiteKind::Vista,
        "roadside" => SiteKind::Roadside,
        "crest" => SiteKind::Crest,
        "summit" => SiteKind::Summit,
        "valley" => SiteKind::Valley,
        _ => SiteKind::Straight,
    }
}

fn theme_json_text(theme_name: &str) -> Option<&'static str> {
    match theme_name {
        "alpine" => Some(include_str!("../../../../godot/themes/alpine.json")),
        "desert" => Some(include_str!("../../../../godot/themes/desert.json")),
        "farmland" => Some(include_str!("../../../../godot/themes/farmland.json")),
        "jungle" => Some(include_str!("../../../../godot/themes/jungle.json")),
        _ => None,
    }
}

fn merge_theme_landmarks(
    mut defaults: Vec<LandmarkRequest>,
    entries: &[ThemeLandmarkEntry],
) -> Vec<LandmarkRequest> {
    if !entries.iter().any(|entry| entry.enabled) {
        return defaults;
    }
    for entry in entries {
        if !entry.enabled {
            defaults.retain(|req| req.id != entry.id);
            continue;
        }
        let req = LandmarkRequest {
            id: entry.id.clone(),
            footprint_m: entry.footprint_m,
            road_m: entry.road_m,
            site: parse_site_kind(&entry.site),
            rarity: entry.rarity,
            spans_road: entry.spans_road,
        };
        if let Some(existing) = defaults.iter_mut().find(|item| item.id == entry.id) {
            *existing = req;
        } else {
            defaults.push(req);
        }
    }
    defaults
}

pub(crate) fn requests_for_theme(theme_name: &str) -> Vec<LandmarkRequest> {
    let defaults: Vec<LandmarkRequest> = kinds_for(theme_name)
        .into_iter()
        .map(|kind| LandmarkRequest {
            id: kind.id.to_owned(),
            footprint_m: kind.footprint_m,
            road_m: kind.road_m,
            site: kind.site,
            rarity: kind.rarity,
            spans_road: kind.spans_road,
        })
        .collect();
    let Some(text) = theme_json_text(theme_name) else {
        return defaults;
    };
    let Ok(parsed) = serde_json::from_str::<ThemeLandmarkFile>(text) else {
        return defaults;
    };
    merge_theme_landmarks(defaults, &parsed.landmarks)
}

struct Kind {
    id: &'static str,
    footprint_m: f32,
    road_m: f32,
    site: SiteKind,
    rarity: f32,
    spans_road: bool,
}

fn kinds_for(theme: &str) -> Vec<Kind> {
    if theme == "farmland" {
        return vec![
            Kind {
                id: "barn",
                footprint_m: 16.0,
                road_m: 26.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "silo_row",
                footprint_m: 18.0,
                road_m: 38.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "farmstead",
                footprint_m: 24.0,
                road_m: 44.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "pasture",
                footprint_m: 18.0,
                road_m: 28.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "windmill",
                footprint_m: 10.0,
                road_m: 20.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "hay_yard",
                footprint_m: 14.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
        ];
    }
    if theme == "desert" {
        return vec![
            Kind {
                id: "ruins",
                footprint_m: 22.0,
                road_m: 70.0,
                site: SiteKind::Vista,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "cactus",
                footprint_m: 10.0,
                road_m: 15.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "cactus_b",
                footprint_m: 10.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "wreck",
                footprint_m: 8.0,
                road_m: 14.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "tower",
                footprint_m: 14.0,
                road_m: 22.0,
                site: SiteKind::Crest,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "arch",
                footprint_m: 8.0,
                road_m: 8.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: true,
            },
        ];
    }
    vec![
        Kind {
            id: "village",
            footprint_m: 42.0,
            road_m: 64.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "mill",
            footprint_m: 12.0,
            road_m: 36.0,
            site: SiteKind::Valley,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "meadow",
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "herd",
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "camp",
            footprint_m: 10.0,
            road_m: 14.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "sign",
            footprint_m: 4.0,
            road_m: 13.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "tower",
            footprint_m: 16.0,
            road_m: 22.0,
            site: SiteKind::Crest,
            rarity: 1.0,
            spans_road: false,
        },
    ]
}

/// Minimum elevation above [`Field::water_table_y`] required for terrestrial landmark props
/// (willows, trees, buildings, fences, benches, etc.) so they never stand in water, metres.
pub(crate) const WATER_TABLE_LANDMARK_DRY_MARGIN_M: f32 = 0.45;

/// Minimum elevation above [`Field::water_table_y`] required across an auto-placed
/// countryside landmark's centre and footprint probes so herds, fences, and villages
/// never spawn in a lake or on tiny submerged/waterlogged spits, metres.
pub(crate) const WATER_TABLE_AUTO_SITE_DRY_MARGIN_M: f32 = 0.60;

/// Water-edge elevation band for `pp_reeds` relative to [`Field::water_table_y`], metres.
const WATER_TABLE_REEDS_MIN_OFFSET_M: f32 = -0.35;
const WATER_TABLE_REEDS_MAX_OFFSET_M: f32 = 0.55;

/// River clearance margin for auto-placed countryside landmark footprints when a flat
/// water table is active, metres.
const WATER_TABLE_AUTO_SITE_RIVER_MARGIN_M: f32 = 2.0;

/// Default footprint probe radius used while filtering auto-placed candidate sites
/// inside [`pp_world::place_landmarks`], metres.
const WATER_TABLE_CANDIDATE_PROBE_RADIUS_M: f32 = 14.0;

/// Whether elevation `y` sits at or below the course's flat water table plus `margin_m`.
/// Always `false` when `field.water_table_y()` is `None`.
#[must_use]
pub(crate) fn is_below_water_table(field: &Field, y: f32, margin_m: f32) -> bool {
    field.water_table_y().is_some_and(|wy| y <= wy + margin_m)
}

/// Whether `id` is an aquatic or water-edge prop that intentionally sits at the waterline.
#[must_use]
pub(crate) fn is_aquatic_landmark_prop(id: &str) -> bool {
    matches!(
        id,
        "pp_dock_boat" | "pp_watermill" | "pp_reeds" | "pp_quay_wall"
    )
}

/// Whether landmark prop `id` is allowed at ground elevation `ground_y` given `field`'s
/// flat water table (if any).
#[must_use]
pub(crate) fn landmark_prop_water_allowed(field: &Field, id: &str, ground_y: f32) -> bool {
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
const AUTO_LANDMARK_BRANCH_CLEARANCE_M: f32 = 8.0;
/// Minimum branch-road clearance used while probing candidate sites before the specific
/// landmark's footprint is known, metres.
const BRANCH_CANDIDATE_CLEARANCE_M: f32 = 16.0;
/// Minimum branch-road clearance for individual child props (fence posts, trees, sheds), metres.
const BRANCH_PROP_CLEARANCE_M: f32 = 4.5;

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
    matches!(id, "arch" | "bunting" | "sandstone_arch")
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

/// Enforce the centered road-spanning placement contract for `"sandstone_arch"`:
/// zero lateral offset on the carriageway centreline, seated at exact road centerline
/// elevation `road_y` so both `-3.80 m` buried bedrock pillars sink deeply into the ground,
/// aligned perpendicular to the road tangent, with no terrain pad and an `>= 18 m`
/// scatter-exclusion radius clear of both arch piers.
fn align_sandstone_arch_site(course: &Course, site: &mut PlacedLandmark) {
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
    site.footprint_m = site.footprint_m.max(18.0);
}

/// Choose sites and level pads into `field` before the ground mesh is built.
pub fn prepare(course: &Course, field: &mut Field, theme: &Theme) -> Vec<PlacedLandmark> {
    let requests = requests_for_theme(&theme.name);
    let mut placed = plan_landmarks_for_field(course, theme.seed, &requests, field);
    for site in &mut placed {
        if site.id == "waterfall" || is_spanning_landmark_id(&site.id) {
            site.pad = None;
        }
        if site.id == "sandstone_arch" {
            align_sandstone_arch_site(course, site);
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

/// Minimum clearance from road centreline to the outer edge of any rural landmark prop.
pub(crate) const ROAD_CORRIDOR_CLEARANCE_M: f32 = 7.5;

/// Tight street-front clearance for bilateral ride-through town landmarks.
pub(crate) const URBAN_CORRIDOR_CLEARANCE_M: f32 = 3.8;

/// Street-front clearance for flagship alpine resort villages so no chalet or lodge clips the road.
pub(crate) const ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M: f32 = 5.5;

/// World-space `(x, z)` of a child prop offset inside a landmark site rotated by `site.yaw`.
#[must_use]
pub(crate) fn child_world_xz(site: &PlacedLandmark, local_x: f32, local_z: f32) -> (f32, f32) {
    let (sin_y, cos_y) = site.yaw.sin_cos();
    (
        site.x + local_x * cos_y + local_z * sin_y,
        site.z - local_x * sin_y + local_z * cos_y,
    )
}

/// Inverse of [`child_world_xz`]: convert world `(wx, wz)` into site-local `(lx, lz)`.
#[must_use]
pub(crate) fn world_to_site_local_xz(site: &PlacedLandmark, wx: f32, wz: f32) -> (f32, f32) {
    let dx = wx - site.x;
    let dz = wz - site.z;
    let (sin_y, cos_y) = site.yaw.sin_cos();
    (dx * cos_y - dz * sin_y, dx * sin_y + dz * cos_y)
}

/// Closest authored river bank sample for river-snapped landmarks (dock, watermill).
#[derive(Clone, Copy, Debug)]
pub(crate) struct NearestRiverBank {
    pub center_x: f32,
    pub center_z: f32,
    pub water_y: f32,
    pub width_m: f32,
    pub flow_x: f32,
    pub flow_z: f32,
    /// Unit horizontal normal pointing from the river centreline toward `(query_x, query_z)`.
    pub to_site_x: f32,
    pub to_site_z: f32,
}

/// Search `field.rivers()` for the closest river centerline sample within `max_dist_m`.
#[must_use]
pub(crate) fn nearest_river_bank(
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
            let p0 = window[0];
            let p1 = window[1];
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

/// Maximum distance from a `river_dock` site to an authored river polyline before
/// falling back to probing the flat [`Field::water_table_y`] lake shoreline, metres.
pub(crate) const RIVER_DOCK_MAX_RIVER_DIST_M: f32 = 40.0;

/// Outward shoreline probe bounds and step from the road along a site's `+Z` direction, metres.
const WATER_TABLE_SHORE_START_M: f32 = 8.0;
const WATER_TABLE_SHORE_END_M: f32 = 75.0;
const WATER_TABLE_SHORE_STEP_M: f32 = 1.5;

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
fn probe_water_table_crossing_local_z(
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
    let (road_center_lz, road_edge_lz) =
        if let Some(edge) = road_edge_local_from(field, site, Vector3::ZERO, Some((0.0, -1.0))) {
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
pub(crate) fn child_clears_road_with(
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

#[must_use]
pub(crate) fn landmark_clearance_m(id: &str, spans_road: bool) -> f32 {
    if spans_road {
        return ROAD_CORRIDOR_CLEARANCE_M;
    }
    match id {
        "town_square" | "shop_row" | "town_church" | "watermill" | "adobe_row" | "adobe_square"
        | "mission_church" => URBAN_CORRIDOR_CLEARANCE_M,
        "alpine_resort_village" => ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M,
        _ => ROAD_CORRIDOR_CLEARANCE_M,
    }
}

/// Minimum level terrain pad radius guaranteed during [`prepare`] for alpine hero landmarks,
/// metres. `Field::with_pads` protects the carriageway (`4.2..6.2 m`) automatically.
#[must_use]
pub(crate) fn landmark_pad_radius_m(id: &str) -> Option<f32> {
    match id {
        "alpine_resort_village" => Some(22.0),
        "pass_summit" => Some(14.0),
        "gondola_terminal" => Some(12.0),
        "alpine_chapel" | "hay_barn" => Some(10.0),
        _ => None,
    }
}

/// Recognized landmark composers dispatched by [`spawn_one`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum LandmarkKind {
    Village,
    AlpineResortVillage,
    PassSummit,
    GondolaTerminal,
    AlpineChapel,
    HayBarn,
    Mill,
    Statue,
    Arch,
    Animals,
    Camp,
    Sign,
    Tower,
    Waterfall,
    Cactus,
    Temple,
    Ruin,
    Wreck,
    Barn,
    SiloRow,
    Farmstead,
    Pasture,
    Windmill,
    HayYard,
    AbandonedBarn,
    AbandonedHouse,
    AbandonedWoodenHouse,
    AbandonedShed,
    AbandonedFarmstead,
    AbandonedWell,
    Hut,
    Bridge,
    TownSquare,
    ShopRow,
    TownChurch,
    Watermill,
    RiverDock,
    Bunting,
    WillowGrove,
    RedwoodGrove,
    AdobeRow,
    AdobeSquare,
    MissionChurch,
    SandstoneArch,
    DesertWatertower,
    DesertWindmill,
    LookoutTower,
    OasisPalms,
}

impl LandmarkKind {
    #[must_use]
    pub(crate) fn from_id(id: &str) -> Option<Self> {
        match id {
            "village" => Some(Self::Village),
            "alpine_resort_village" => Some(Self::AlpineResortVillage),
            "pass_summit" => Some(Self::PassSummit),
            "gondola_terminal" => Some(Self::GondolaTerminal),
            "alpine_chapel" => Some(Self::AlpineChapel),
            "hay_barn" => Some(Self::HayBarn),
            "mill" | "winery" => Some(Self::Mill),
            "statue" => Some(Self::Statue),
            "arch" => Some(Self::Arch),
            "meadow" | "herd" | "animals" => Some(Self::Animals),
            "camp" => Some(Self::Camp),
            "sign" => Some(Self::Sign),
            "tower" => Some(Self::Tower),
            "waterfall" => Some(Self::Waterfall),
            "cactus" | "cactus_b" => Some(Self::Cactus),
            "ruins" | "temple" => Some(Self::Temple),
            "ruin" => Some(Self::Ruin),
            "wreck" => Some(Self::Wreck),
            "barn" => Some(Self::Barn),
            "silo_row" => Some(Self::SiloRow),
            "farmstead" | "farmhouse" => Some(Self::Farmstead),
            "pasture" => Some(Self::Pasture),
            "windmill" => Some(Self::Windmill),
            "hay_yard" => Some(Self::HayYard),
            "abandoned_barn" => Some(Self::AbandonedBarn),
            "abandoned_house" => Some(Self::AbandonedHouse),
            "abandoned_wooden_house" => Some(Self::AbandonedWoodenHouse),
            "abandoned_shed" => Some(Self::AbandonedShed),
            "abandoned_farmstead" => Some(Self::AbandonedFarmstead),
            "abandoned_well" => Some(Self::AbandonedWell),
            "hut" => Some(Self::Hut),
            "bridge" => Some(Self::Bridge),
            "town_square" => Some(Self::TownSquare),
            "shop_row" => Some(Self::ShopRow),
            "town_church" => Some(Self::TownChurch),
            "watermill" => Some(Self::Watermill),
            "river_dock" => Some(Self::RiverDock),
            "bunting" => Some(Self::Bunting),
            "willow_grove" => Some(Self::WillowGrove),
            "redwood_grove" => Some(Self::RedwoodGrove),
            "adobe_row" => Some(Self::AdobeRow),
            "adobe_square" => Some(Self::AdobeSquare),
            "mission_church" => Some(Self::MissionChurch),
            "sandstone_arch" => Some(Self::SandstoneArch),
            "desert_watertower" => Some(Self::DesertWatertower),
            "desert_windmill" => Some(Self::DesertWindmill),
            "lookout_tower" => Some(Self::LookoutTower),
            "oasis_palms" => Some(Self::OasisPalms),
            _ => None,
        }
    }
}

struct LandmarkPlacer<'a> {
    catalog: &'a Catalog,
    course: &'a Course,
    field: &'a Field,
    site: &'a PlacedLandmark,
    theme: &'a Theme,
    spans_road: bool,
    clearance_m: f32,
    is_desert: bool,
    root: &'a mut Gd<Node3D>,
}

/// Build the landmark meshes. Pads are already in `field`.
pub fn spawn(
    parent: &mut Gd<Node3D>,
    course: &Course,
    field: &Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
    catalog: &Catalog,
) {
    let mut group = Node3D::new_alloc();
    group.set_name("Landmarks");
    for (index, site) in placed.iter().enumerate() {
        spawn_site(&mut group, course, site, index, field, theme, catalog);
    }
    parent.add_child(&group);
}

/// One landmark site for incremental staging upload.
pub(crate) fn spawn_site(
    group: &mut Gd<Node3D>,
    course: &Course,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    theme: &Theme,
    catalog: &Catalog,
) {
    spawn_one(group, course, site, index, field, theme, catalog);
    godot_print!(
        "PENGUIN_PASS_LANDMARK id={} dist={:.0} x={:.1} z={:.1} yaw={:.2}",
        site.id,
        site.distance_m,
        site.x,
        site.z,
        site.yaw
    );
}

fn spawn_one(
    parent: &mut Gd<Node3D>,
    course: &Course,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    theme: &Theme,
    catalog: &Catalog,
) {
    let mut root = Node3D::new_alloc();
    root.set_name(&format!("Landmark_{}_{index}", site.id));
    root.set_position(Vector3::new(site.x, site.ground_y, site.z));
    root.set_rotation(Vector3::new(0.0, site.yaw, 0.0));
    root.set_meta("reveal_m", &site.reveal_m.to_variant());
    let spans_road = is_spanning_landmark_id(&site.id);
    let clearance_m = landmark_clearance_m(&site.id, spans_road);
    let mut placer = LandmarkPlacer {
        catalog,
        course,
        field,
        site,
        theme,
        spans_road,
        clearance_m,
        is_desert: theme.name == "desert",
        root: &mut root,
    };
    if let Some(kind) = LandmarkKind::from_id(&site.id) {
        match kind {
            LandmarkKind::Village => build_village_models(&mut placer),
            LandmarkKind::AlpineResortVillage => build_alpine_resort_village(&mut placer),
            LandmarkKind::PassSummit => build_pass_summit(&mut placer),
            LandmarkKind::GondolaTerminal => build_gondola_terminal(&mut placer),
            LandmarkKind::AlpineChapel => build_alpine_chapel(&mut placer),
            LandmarkKind::HayBarn => build_hay_barn(&mut placer),
            LandmarkKind::Mill => build_mill(&mut placer),
            LandmarkKind::Statue => build_statue(&mut placer),
            LandmarkKind::Arch => build_arch(&mut placer),
            LandmarkKind::Animals => build_animals(&mut placer),
            LandmarkKind::Camp => build_camp(&mut placer),
            LandmarkKind::Sign => {
                manifest_prop(
                    &mut placer,
                    "Milestone",
                    "pp_milestone",
                    Vector3::ZERO,
                    0.0,
                    1.0,
                );
            }
            LandmarkKind::Tower => build_castle(&mut placer),
            LandmarkKind::Waterfall => build_waterfall_models(&mut placer),
            LandmarkKind::Cactus => build_cacti(&mut placer),
            LandmarkKind::Temple => build_temple_models(&mut placer),
            LandmarkKind::Ruin => build_ruin(&mut placer),
            LandmarkKind::Wreck => build_wreck(&mut placer),
            LandmarkKind::Barn => build_barn(&mut placer),
            LandmarkKind::SiloRow => build_silo_row(&mut placer),
            LandmarkKind::Farmstead => build_farmstead(&mut placer),
            LandmarkKind::Pasture => build_pasture(&mut placer),
            LandmarkKind::Windmill => build_windmill(&mut placer),
            LandmarkKind::HayYard => build_hay_yard(&mut placer),
            LandmarkKind::AbandonedBarn => build_abandoned_barn(&mut placer),
            LandmarkKind::AbandonedHouse => build_abandoned_house(&mut placer),
            LandmarkKind::AbandonedWoodenHouse => build_abandoned_wooden_house(&mut placer),
            LandmarkKind::AbandonedShed => build_abandoned_shed(&mut placer),
            LandmarkKind::AbandonedFarmstead => build_abandoned_farmstead(&mut placer),
            LandmarkKind::AbandonedWell => build_abandoned_well(&mut placer),
            LandmarkKind::Hut => {
                manifest_prop(&mut placer, "Hut", "pp_hut", Vector3::ZERO, 0.0, 1.0);
            }
            LandmarkKind::Bridge => {}
            LandmarkKind::TownSquare => build_town_square(&mut placer),
            LandmarkKind::ShopRow => build_shop_row(&mut placer),
            LandmarkKind::TownChurch => build_town_church(&mut placer),
            LandmarkKind::Watermill => build_riverside_watermill(&mut placer),
            LandmarkKind::RiverDock => build_river_dock(&mut placer),
            LandmarkKind::Bunting => build_bunting_span(&mut placer),
            LandmarkKind::WillowGrove => build_willow_grove(&mut placer),
            LandmarkKind::RedwoodGrove => build_redwood_grove(&mut placer),
            LandmarkKind::AdobeRow => build_adobe_row(&mut placer),
            LandmarkKind::AdobeSquare => build_adobe_square(&mut placer),
            LandmarkKind::MissionChurch => build_mission_church(&mut placer),
            LandmarkKind::SandstoneArch => build_sandstone_arch(&mut placer),
            LandmarkKind::DesertWatertower => build_desert_watertower(&mut placer),
            LandmarkKind::DesertWindmill => build_desert_windmill(&mut placer),
            LandmarkKind::LookoutTower => build_lookout_tower(&mut placer),
            LandmarkKind::OasisPalms => build_oasis_palms(&mut placer),
        }
    }
    parent.add_child(&root);
}

#[derive(Copy, Clone)]
struct TileSpec {
    asset_id: &'static str,
    step: f32,
    end_post_id: Option<&'static str>,
}

const FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_fence",
    step: 4.0,
    end_post_id: Some("pp_fence_post"),
};
const ABANDONED_FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_fence",
    step: 4.0,
    end_post_id: None,
};
const STONE_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_stone_wall",
    step: 6.0,
    end_post_id: None,
};
const ABANDONED_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_wall",
    step: 6.0,
    end_post_id: None,
};

fn manifest_prop(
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
    if !placer.spans_road
        && !child_clears_road_with(
            placer.field,
            wx,
            wz,
            placer.clearance_m,
            prop.footprint_radius_m * scale,
        )
    {
        return;
    }
    let ground_y = placer.field.height(wx, wz);
    if !placer.spans_road && !landmark_prop_water_allowed(placer.field, id, ground_y) {
        return;
    }
    let ground_delta = if placer.spans_road {
        0.0
    } else {
        ground_y - placer.site.ground_y
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        position.x,
        position.y + ground_delta + prop.lift,
        position.z,
    ));
    node.set_rotation(Vector3::new(0.0, yaw, 0.0));
    node.set_scale(Vector3::new(scale, scale, scale));
    placer.root.add_child(&node);
}

/// Spawn a manifest prop at exact world-space coordinates `(wx, wy, wz)` and `world_yaw`,
/// bypassing `field.height` snapping (for water-level docks and riverside watermills).
#[allow(clippy::too_many_arguments)]
fn spawn_world_prop(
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
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(lx, wy - placer.site.ground_y + prop.lift, lz));
    node.set_rotation(Vector3::new(0.0, world_yaw - placer.site.yaw, 0.0));
    node.set_scale(Vector3::new(scale, scale, scale));
    placer.root.add_child(&node);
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

/// Spawn a modular 3D paving slab (`pp_sidewalk_slab`, `pp_plaza_slab`) snapped to
/// ground height without rejecting on `prop.footprint_radius_m` road clearance.
fn manifest_paving_prop(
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
    let ground_delta = placer.field.height(wx, wz) - placer.site.ground_y;
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        position.x,
        position.y + ground_delta + prop.lift,
        position.z,
    ));
    node.set_rotation(Vector3::new(0.0, yaw, 0.0));
    node.set_scale(Vector3::new(scale, scale, scale));
    placer.root.add_child(&node);
}

/// Distance from main road centreline where connecting side-streets/driveways
/// tuck flush underneath the paved carriageway edge, metres.
const CONNECTING_ROAD_EDGE_DIST_M: f32 = 2.2;
/// Longitudinal sample spacing along a connecting side-street or driveway, metres.
const CONNECTING_ROAD_STEP_M: f32 = 1.5;
/// Dense longitudinal sample spacing near the main-road junction (`< 5.0 m`), metres.
const CONNECTING_ROAD_JUNCTION_STEP_M: f32 = 0.5;
/// Distance from main road centreline within which connecting roads use dense junction rings, metres.
const CONNECTING_ROAD_JUNCTION_ZONE_M: f32 = 5.0;
/// River clearance margin so connecting roads stop short of water channels, metres.
const CONNECTING_ROAD_RIVER_MARGIN_M: f32 = 0.8;
/// Branch-road clearance margin so landmark connecting roads stop cleanly before
/// crossing any authored fake branch road, metres.
const CONNECTING_ROAD_BRANCH_MARGIN_M: f32 = 3.5;
/// Maximum reach when searching from a landmark toward the nearest main road edge, metres.
const CONNECTING_ROAD_MAX_REACH_M: f32 = 85.0;
/// Distance from main road centreline within which connecting-road vertices stay
/// strictly underneath the banked paved asphalt and white edge lines, metres.
const CONNECTING_ROAD_TUCK_END_M: f32 = 2.65;
/// Outer shoulder distance by which a connecting road has smoothly emerged onto
/// surrounding terrain (`field.height(wx, wz) + 0.04`), metres.
const CONNECTING_ROAD_EMERGE_END_M: f32 = 4.40;
/// Nominal vertical lift of a connecting road above terrain outside the main-road shoulder, metres.
const CONNECTING_ROAD_TERRAIN_LIFT_M: f32 = 0.04;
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
    let emerge_t = pp_view::relief::smoothstep(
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
fn build_connecting_road(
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
        road::road_cobble_material(placer.catalog)
    } else {
        road::road_gravel_material(placer.catalog)
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, &material);
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    placer.root.add_child(&node);
}

/// Connect `end_local` directly back to the main road edge (`road_dist ≈ 2.2 m`)
/// with a real cobble or gravel road ribbon.
fn connect_to_main_road(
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

fn build_tiled_run(
    placer: &mut LandmarkPlacer<'_>,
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
    for i in 0..count {
        let along = step * (i as f32 + 0.5);
        manifest_prop(
            placer,
            &format!("{prefix}{i}"),
            spec.asset_id,
            Vector3::new(start.x + dx * along, start.y, start.z + dz * along),
            yaw,
            1.0,
        );
    }
    if let Some(post_id) = spec.end_post_id {
        manifest_prop(placer, &format!("{prefix}PostA"), post_id, start, yaw, 1.0);
        manifest_prop(
            placer,
            &format!("{prefix}PostB"),
            post_id,
            Vector3::new(
                start.x + dx * step * count as f32,
                start.y,
                start.z + dz * step * count as f32,
            ),
            yaw,
            1.0,
        );
    }
}

fn build_fence_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(placer, prefix, FENCE_TILE, start, dir_x, dir_z, count);
}

fn build_fence_pen(
    placer: &mut LandmarkPlacer<'_>,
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
            build_fence_run(placer, &format!("{prefix}S"), south, 1.0, 0.0, gate);
        }
        if gate < cols {
            let gate_x = south.x + step * (gate as f32 + 0.5);
            manifest_prop(
                placer,
                &format!("{prefix}Gate"),
                "pp_fence_gate",
                Vector3::new(gate_x, south.y, south.z),
                0.0,
                1.0,
            );
        }
        if gate + 1 < cols {
            let skip = step * (gate as f32 + 1.0);
            build_fence_run(
                placer,
                &format!("{prefix}Sg"),
                Vector3::new(south.x + skip, south.y, south.z),
                1.0,
                0.0,
                cols - gate - 1,
            );
        }
    } else {
        build_fence_run(placer, &format!("{prefix}S"), south, 1.0, 0.0, cols);
    }
    build_fence_run(
        placer,
        &format!("{prefix}N"),
        Vector3::new(-half_w, 0.0, -half_d),
        1.0,
        0.0,
        cols,
    );
    build_fence_run(
        placer,
        &format!("{prefix}W"),
        Vector3::new(-half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
    build_fence_run(
        placer,
        &format!("{prefix}E"),
        Vector3::new(half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
}

fn build_stone_wall_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(placer, prefix, STONE_WALL_TILE, start, dir_x, dir_z, count);
}

fn wheat_cluster(placer: &mut LandmarkPlacer<'_>, prefix: &str, x: f32, z: f32, yaw: f32) {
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

fn reeds_cluster(placer: &mut LandmarkPlacer<'_>, prefix: &str, x: f32, z: f32) {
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

fn build_town_square(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-9.45);
    connect_to_main_road(
        placer,
        "SquareEntryRoad",
        true,
        4.2,
        Vector3::new(0.0, 0.0, -2.0),
        Some((0.0, -1.0)),
    );
    if let Some(road_edge_z) = curb_opt {
        for (i, x) in [-9.5_f32, 0.0, 9.5].iter().enumerate() {
            manifest_paving_prop(
                placer,
                &format!("Sidewalk{i}"),
                "pp_sidewalk_slab",
                Vector3::new(*x, 0.0, road_edge_z + 2.75),
                face_road,
                1.0,
            );
        }
        for (row_i, (dz, y_off)) in [(9.5_f32, -0.02_f32), (21.0, -0.025)].iter().enumerate() {
            for (col_i, x) in [-12.0_f32, 0.0, 12.0].iter().enumerate() {
                manifest_paving_prop(
                    placer,
                    &format!("PlazaR{row_i}C{col_i}"),
                    "pp_plaza_slab",
                    Vector3::new(*x, *y_off, road_edge_z + *dz),
                    face_road,
                    1.0,
                );
            }
        }
    }
    manifest_prop(
        placer,
        "TownHall",
        "pp_town_hall",
        Vector3::new(0.0, 0.12, 4.5),
        face_road,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.12, -2.5),
        0.25,
        1.0,
    );
    for (i, (x, z, yaw_off)) in [
        (-9.5_f32, -1.0_f32, 0.18_f32),
        (9.5, -1.0, -0.18),
        (-10.5, 5.0, 0.35),
    ]
    .iter()
    .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Stall{i}"),
            "pp_market_stall",
            Vector3::new(*x, 0.12, *z),
            face_road + *yaw_off,
            1.0,
        );
    }
    for (i, (x, z)) in [(-5.2_f32, -3.2_f32), (5.2, -3.2)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Bench{i}"),
            "pp_bench_planter",
            Vector3::new(*x, 0.12, *z),
            face_road,
            1.0,
        );
    }
    for (i, x) in [-12.5_f32, 0.0, 12.5].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.2),
            face_road,
            1.0,
        );
    }
    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        site_seed(placer.site) ^ 0x5351_5552,
    );
}

fn build_shop_row(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let seed = site_seed(placer.site);
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-6.95);
    // Cobble side-alley running perpendicular between adjacent shop_row blocks from the main road.
    if let Some(alley_start) = road_edge_local_from(
        placer.field,
        placer.site,
        Vector3::new(23.5, 0.0, 0.0),
        Some((0.0, -1.0)),
    ) {
        build_connecting_road(
            placer,
            "SideAlley",
            true,
            4.0,
            alley_start,
            Vector3::new(23.5, 0.0, 18.0),
        );
    }
    const FRONT_X: [f32; 5] = [-19.0, -9.5, 0.0, 9.5, 19.0];
    if let Some(road_edge_z) = curb_opt {
        for (i, &x) in FRONT_X.iter().enumerate() {
            manifest_paving_prop(
                placer,
                &format!("Sidewalk{i}"),
                "pp_sidewalk_slab",
                Vector3::new(x, 0.0, road_edge_z + 2.75),
                face_road,
                1.0,
            );
        }
        for (i, &x) in [-12.0_f32, 0.0, 12.0].iter().enumerate() {
            manifest_paving_prop(
                placer,
                &format!("Courtyard{i}"),
                "pp_plaza_slab",
                Vector3::new(x, -0.02, road_edge_z + 10.5),
                face_road,
                1.0,
            );
        }
    }
    const FRONT_KITS: [[(&str, &str); 5]; 4] = [
        [
            ("Bakery", "pp_shop_bakery"),
            ("House1", "pp_house_1"),
            ("Bike", "pp_shop_bike"),
            ("House2", "pp_house_2"),
            ("Farmhouse", "pp_farmhouse"),
        ],
        [
            ("House2", "pp_house_2"),
            ("Bike", "pp_shop_bike"),
            ("House1", "pp_house_1"),
            ("Bakery", "pp_shop_bakery"),
            ("House2B", "pp_house_2"),
        ],
        [
            ("Farmhouse", "pp_farmhouse"),
            ("House1", "pp_house_1"),
            ("Bakery", "pp_shop_bakery"),
            ("House2", "pp_house_2"),
            ("Bike", "pp_shop_bike"),
        ],
        [
            ("Bike", "pp_shop_bike"),
            ("House2", "pp_house_2"),
            ("House1", "pp_house_1"),
            ("Bakery", "pp_shop_bakery"),
            ("House1B", "pp_house_1"),
        ],
    ];
    let kit = &FRONT_KITS[(seed as usize) % FRONT_KITS.len()];
    for (i, (&x, &(name, id))) in FRONT_X.iter().zip(kit.iter()).enumerate() {
        let jitter = (((seed.wrapping_add(i as u64 * 13) % 9) as f32) / 8.0 - 0.5) * 0.8;
        let base_z = if id == "pp_farmhouse" {
            curb_z + 8.8
        } else {
            curb_z + 6.6
        };
        manifest_prop(
            placer,
            name,
            id,
            Vector3::new(x, 0.0, base_z + jitter),
            face_road,
            1.0,
        );
    }

    // Sidewalk streetscape tucked along the raised pedestrian pavement (+0.16 m deck).
    for (i, x) in [-14.2_f32, 4.8].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Bench{i}"),
            "pp_bench_planter",
            Vector3::new(*x, 0.16, curb_z + 2.35),
            face_road,
            1.0,
        );
    }
    for (i, x) in [-21.5_f32, -4.8, 14.2].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.05),
            face_road,
            1.0,
        );
    }
    let stall_x = if seed.is_multiple_of(2) { -4.8 } else { 14.2 };
    manifest_prop(
        placer,
        "SidewalkStall",
        "pp_market_stall",
        Vector3::new(stall_x, 0.16, curb_z + 2.95),
        face_road,
        1.0,
    );

    // Second-row backdrop houses and garden trees for real town depth down alleys.
    let (back_a, back_b) = if seed.is_multiple_of(2) {
        ("pp_house_2", "pp_house_1")
    } else {
        ("pp_house_1", "pp_house_2")
    };
    manifest_prop(
        placer,
        "BackHouseA",
        back_a,
        Vector3::new(-12.0, 0.0, 11.5),
        face_road + 0.06,
        1.0,
    );
    manifest_prop(
        placer,
        "BackHouseB",
        back_b,
        Vector3::new(10.0, 0.0, 11.5),
        face_road - 0.06,
        1.0,
    );
    manifest_prop(
        placer,
        "GardenTreeA",
        "pp_broadleaf_1",
        Vector3::new(-1.5, 0.0, 10.5),
        0.4,
        1.0,
    );
    manifest_prop(
        placer,
        "GardenTreeB",
        "pp_broadleaf_2",
        Vector3::new(17.5, 0.0, 12.0),
        1.1,
        1.0,
    );

    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        site_seed(placer.site) ^ 0x5348_4F50,
    );
}

fn build_town_church(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-9.45);
    connect_to_main_road(
        placer,
        "ChurchEntryRoad",
        true,
        4.0,
        Vector3::new(0.0, 0.0, 3.0),
        Some((0.0, -1.0)),
    );
    if let Some(road_edge_z) = curb_opt {
        for (i, x) in [-9.5_f32, 0.0, 9.5].iter().enumerate() {
            manifest_paving_prop(
                placer,
                &format!("Sidewalk{i}"),
                "pp_sidewalk_slab",
                Vector3::new(*x, 0.0, road_edge_z + 2.75),
                face_road,
                1.0,
            );
        }
        for (row_i, (dz, y_off)) in [(9.5_f32, -0.02_f32), (21.0, -0.025)].iter().enumerate() {
            for (col_i, x) in [-6.0_f32, 6.0].iter().enumerate() {
                manifest_paving_prop(
                    placer,
                    &format!("ChurchyardR{row_i}C{col_i}"),
                    "pp_plaza_slab",
                    Vector3::new(*x, *y_off, road_edge_z + *dz),
                    face_road,
                    1.0,
                );
            }
        }
    }
    manifest_prop(
        placer,
        "Church",
        "pp_church",
        Vector3::new(0.0, 0.12, 3.5),
        face_road,
        1.0,
    );
    build_stone_wall_run(
        placer,
        "CourtL",
        Vector3::new(-10.5, 0.0, -3.0),
        0.0,
        1.0,
        3,
    );
    build_stone_wall_run(placer, "CourtR", Vector3::new(10.5, 0.0, -3.0), 0.0, 1.0, 3);
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(-5.8, 0.12, -2.5),
        0.4,
        1.0,
    );
    for (i, x) in [-4.5_f32, 4.5].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.2),
            face_road,
            1.0,
        );
    }
    manifest_prop(
        placer,
        "TreeA",
        "pp_broadleaf_1",
        Vector3::new(9.5, 0.0, 6.0),
        0.5,
        1.0,
    );
    manifest_prop(
        placer,
        "TreeB",
        "pp_broadleaf_2",
        Vector3::new(-9.5, 0.0, 6.5),
        1.2,
        1.0,
    );
}

/// Resolve a dry shoreline site-local `(lx, lz)` for a willow tree.
///
/// When `field.water_table_y()` is set and the nominal spot sits at or below
/// `wy + WATER_TABLE_LANDMARK_DRY_MARGIN_M` (or inside an authored river), probes
/// expanding concentric rings around `local` for the nearest dry shoreline spot
/// (`ground_y > wy + WATER_TABLE_LANDMARK_DRY_MARGIN_M`) that clears the road corridor
/// and stays separated from `existing_local`. Returns `None` if no dry spot is found.
#[must_use]
pub(crate) fn find_dry_willow_local(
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
            // Angle 0 points along local -Z (toward the road / dry shoreline).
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

fn spawn_river_edge_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    bank: &NearestRiverBank,
    from_center_m: f32,
    along_flow_m: f32,
    yaw: f32,
) {
    let wx = bank.center_x + bank.to_site_x * from_center_m + bank.flow_x * along_flow_m;
    let wz = bank.center_z + bank.to_site_z * from_center_m + bank.flow_z * along_flow_m;
    let (mut lx, mut lz) = world_to_site_local_xz(placer.site, wx, wz);
    if matches!(id, "pp_willow_1" | "pp_willow_2") {
        let radius = placer
            .catalog
            .prop(id)
            .map_or(0.0, |prop| prop.footprint_radius_m);
        let Some((dry_lx, dry_lz)) = find_dry_willow_local(
            placer.field,
            placer.site,
            (lx, lz),
            placer.clearance_m,
            radius,
            &[],
        ) else {
            return;
        };
        lx = dry_lx;
        lz = dry_lz;
    }
    manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
}

fn build_riverside_watermill(placer: &mut LandmarkPlacer<'_>) {
    if let Some(bank) = nearest_river_bank(placer.field, placer.site.x, placer.site.z, 60.0) {
        let half_w = bank.width_m * 0.5;
        let mill_x = bank.center_x + bank.to_site_x * (half_w + 2.2);
        let mill_z = bank.center_z + bank.to_site_z * (half_w + 2.2);
        let mill_y = bank.water_y + 0.45;
        // `pp_watermill` has its overshot waterwheel on glTF `+X`; aim `+X` straight into the river.
        let mill_yaw = bank.to_site_z.atan2(-bank.to_site_x);
        spawn_world_prop(
            placer,
            "Mill",
            "pp_watermill",
            mill_x,
            mill_y,
            mill_z,
            mill_yaw,
            1.0,
        );
        let yard_x = mill_x + bank.to_site_x * 2.5;
        let yard_z = mill_z + bank.to_site_z * 2.5;
        let (yard_lx, yard_lz) = world_to_site_local_xz(placer.site, yard_x, yard_z);
        connect_to_main_road(
            placer,
            "MillDriveway",
            false,
            3.8,
            Vector3::new(yard_lx, 0.0, yard_lz),
            None,
        );
        spawn_river_edge_prop(
            placer,
            "Willow",
            "pp_willow_1",
            &bank,
            half_w + 1.8,
            9.5,
            0.3,
        );
        for (i, (off_bank, along)) in [(0.7_f32, -7.5_f32), (1.3, -6.0), (0.8, 6.5), (1.4, 8.0)]
            .iter()
            .enumerate()
        {
            spawn_river_edge_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                &bank,
                half_w + *off_bank,
                *along,
                i as f32 * 0.45,
            );
        }
        return;
    }

    connect_to_main_road(
        placer,
        "MillDriveway",
        false,
        3.8,
        Vector3::new(6.0, 0.0, 0.0),
        None,
    );
    manifest_prop(
        placer,
        "Mill",
        "pp_watermill",
        Vector3::new(8.0, 0.0, 0.0),
        -std::f32::consts::FRAC_PI_2,
        1.0,
    );
    build_stone_wall_run(placer, "Wall", Vector3::new(4.0, 0.0, -6.0), 0.0, 1.0, 3);
    manifest_prop(
        placer,
        "Willow",
        "pp_willow_1",
        Vector3::new(2.0, 0.0, 7.0),
        0.3,
        1.0,
    );
    reeds_cluster(placer, "Reeds", 0.5, 9.0);
}

fn build_river_dock(placer: &mut LandmarkPlacer<'_>) {
    if let Some(bank) = nearest_river_bank(
        placer.field,
        placer.site.x,
        placer.site.z,
        RIVER_DOCK_MAX_RIVER_DIST_M,
    ) {
        let half_w = bank.width_m * 0.5;
        let bank_x = bank.center_x + bank.to_site_x * (half_w - 0.5);
        let bank_z = bank.center_z + bank.to_site_z * (half_w - 0.5);
        // `pp_dock_boat` juts riverward along glTF `-Z`; aim `-Z` straight out over the river center.
        let dock_yaw = bank.to_site_x.atan2(bank.to_site_z);
        spawn_world_prop(
            placer,
            "Dock",
            "pp_dock_boat",
            bank_x,
            bank.water_y,
            bank_z,
            dock_yaw,
            1.0,
        );
        let abut_x = bank.center_x + bank.to_site_x * (half_w + 2.2);
        let abut_z = bank.center_z + bank.to_site_z * (half_w + 2.2);
        let (abut_lx, abut_lz) = world_to_site_local_xz(placer.site, abut_x, abut_z);
        connect_to_main_road(
            placer,
            "DockLane",
            false,
            3.8,
            Vector3::new(abut_lx, 0.0, abut_lz),
            None,
        );
        let (tree_a, tree_b) = if placer.is_desert {
            ("pp_palm_oasis_1", "pp_palm_oasis_2")
        } else {
            ("pp_willow_1", "pp_willow_2")
        };
        spawn_river_edge_prop(placer, "WillowA", tree_a, &bank, half_w + 2.0, -7.5, 0.35);
        spawn_river_edge_prop(placer, "WillowB", tree_b, &bank, half_w + 2.2, 7.5, 0.9);
        for (i, (off_bank, along)) in [
            (0.6_f32, -4.5_f32),
            (1.2, -3.2),
            (0.7, 4.2),
            (1.4, 5.5),
            (0.9, 9.0),
        ]
        .iter()
        .enumerate()
        {
            spawn_river_edge_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                &bank,
                half_w + *off_bank,
                *along,
                i as f32 * 0.4,
            );
        }
        return;
    }

    if let Some(shore) = water_table_shoreline(placer.field, placer.site) {
        spawn_world_prop(
            placer,
            "Dock",
            "pp_dock_boat",
            shore.shore_x,
            shore.water_y,
            shore.shore_z,
            shore.dock_yaw,
            1.0,
        );
        let landing_local = Vector3::new(0.0, 0.0, shore.landing_local_z);
        if let Some(start_local) =
            road_edge_local_from(placer.field, placer.site, landing_local, Some((0.0, -1.0)))
                .or_else(|| road_edge_local_from(placer.field, placer.site, landing_local, None))
        {
            build_connecting_road(placer, "DockLane", false, 3.8, start_local, landing_local);
        }
        for (i, (along_x, shore_off_z)) in [
            (-11.5_f32, -0.2_f32),
            (-8.2, 0.15),
            (-5.4, -0.15),
            (5.6, -0.1),
            (8.6, 0.2),
            (11.8, -0.25),
        ]
        .iter()
        .enumerate()
        {
            let flank_lz = probe_water_table_crossing_local_z(
                placer.field,
                placer.site,
                shore.water_y,
                *along_x,
                shore.probe_start_local_z,
                shore.probe_end_local_z,
            )
            .unwrap_or(shore.shore_local_z);
            manifest_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                Vector3::new(*along_x, 0.0, flank_lz + *shore_off_z),
                i as f32 * 0.55,
                1.0,
            );
        }
        return;
    }

    connect_to_main_road(
        placer,
        "DockLane",
        false,
        3.8,
        Vector3::new(4.0, 0.0, 0.0),
        None,
    );
    manifest_prop(
        placer,
        "Dock",
        "pp_dock_boat",
        Vector3::new(6.0, 0.0, 0.0),
        -std::f32::consts::FRAC_PI_2,
        1.0,
    );
    let dock_tree = if placer.is_desert {
        "pp_palm_oasis_2"
    } else {
        "pp_willow_2"
    };
    manifest_prop(
        placer,
        "Willow",
        dock_tree,
        Vector3::new(-2.0, 0.0, 5.0),
        0.6,
        1.0,
    );
    reeds_cluster(placer, "Reeds", 3.0, -3.0);
}

fn build_bunting_span(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Bunting",
        "pp_bunting_span",
        Vector3::ZERO,
        0.0,
        1.0,
    );
}

fn build_willow_grove(placer: &mut LandmarkPlacer<'_>) {
    let mut placed_local: Vec<(f32, f32)> = Vec::new();
    for (name, id, x, z, yaw) in [
        ("WillowA", "pp_willow_1", -4.0_f32, 0.0_f32, 0.2_f32),
        ("WillowB", "pp_willow_2", 5.0_f32, 4.0_f32, 0.7_f32),
    ] {
        let radius = placer
            .catalog
            .prop(id)
            .map_or(0.0, |prop| prop.footprint_radius_m);
        let Some((lx, lz)) = find_dry_willow_local(
            placer.field,
            placer.site,
            (x, z),
            placer.clearance_m,
            radius,
            &placed_local,
        ) else {
            continue;
        };
        placed_local.push((lx, lz));
        manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
    }
    reeds_cluster(placer, "ReedsA", -1.0, 8.0);
    reeds_cluster(placer, "ReedsB", 3.5, -5.0);
    reeds_cluster(placer, "ReedsC", 8.0, 2.0);
}

fn build_redwood_grove(placer: &mut LandmarkPlacer<'_>) {
    for (i, (id, x, z)) in [
        ("pp_redwood_1", -6.0_f32, -4.0),
        ("pp_redwood_2", 5.0, -2.0),
        ("pp_redwood_3", -2.0, 6.0),
        ("pp_redwood_4", 8.0, 5.0),
    ]
    .iter()
    .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Redwood{i}"),
            id,
            Vector3::new(*x, 0.0, *z),
            i as f32 * 0.4,
            1.0,
        );
    }
    for (i, (x, z)) in [(4.0_f32, 0.0), (-4.5, 3.0), (1.0, -6.0)]
        .iter()
        .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Fern{i}"),
            "pp_fern",
            Vector3::new(*x, 0.0, *z),
            i as f32 * 0.5,
            1.0,
        );
    }
}

fn add_sidewalk_strip(
    placer: &mut LandmarkPlacer<'_>,
    road_edge_z: f32,
    xs: &[f32],
    face_road: f32,
) {
    for (i, &x) in xs.iter().enumerate() {
        manifest_paving_prop(
            placer,
            &format!("Sidewalk{i}"),
            "pp_sidewalk_slab",
            Vector3::new(x, 0.0, road_edge_z + 2.75),
            face_road,
            1.0,
        );
    }
}

fn add_plaza_pad(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    road_edge_z: f32,
    rows: &[(f32, f32)],
    cols: &[f32],
    face_road: f32,
) {
    for (row_i, &(dz, y_off)) in rows.iter().enumerate() {
        for (col_i, &x) in cols.iter().enumerate() {
            manifest_paving_prop(
                placer,
                &format!("{prefix}R{row_i}C{col_i}"),
                "pp_plaza_slab",
                Vector3::new(x, y_off, road_edge_z + dz),
                face_road,
                1.0,
            );
        }
    }
}

fn spawn_dry_palm(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    local: (f32, f32),
    yaw: f32,
    placed_local: &mut Vec<(f32, f32)>,
) {
    let radius = placer
        .catalog
        .prop(id)
        .map_or(0.0, |prop| prop.footprint_radius_m);
    let Some((lx, lz)) = find_dry_willow_local(
        placer.field,
        placer.site,
        local,
        placer.clearance_m,
        radius,
        placed_local,
    ) else {
        return;
    };
    placed_local.push((lx, lz));
    manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
}

/// Probe the flat water-table shoreline outward from the nearest main road edge along
/// staggered shore offsets, returning site-local `(lx, lz)` points seated on the waterline
/// (`ground_y ≈ wy`). Works for both `parallel_to_road: true` and `false` lakeside pins.
#[must_use]
pub(crate) fn oasis_shoreline_reed_locals(
    field: &Field,
    site: &PlacedLandmark,
    along_offsets: &[f32],
) -> Vec<(f32, f32)> {
    let Some(wy) = field.water_table_y() else {
        return Vec::new();
    };
    let Some(edge_local) = road_edge_local_from(field, site, Vector3::ZERO, None) else {
        return Vec::new();
    };
    let edge_len = edge_local.x.hypot(edge_local.z);
    if edge_len <= 1.0e-4 {
        return Vec::new();
    }
    let out_x = -edge_local.x / edge_len;
    let out_z = -edge_local.z / edge_len;
    let along_x = -out_z;
    let along_z = out_x;

    let (edge_wx, edge_wz) = child_world_xz(site, edge_local.x, edge_local.z);
    let edge_road_dist = field.road_segment_distance(edge_wx, edge_wz);
    let center_lx = edge_local.x - out_x * edge_road_dist;
    let center_lz = edge_local.z - out_z * edge_road_dist;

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

fn build_adobe_row(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let seed = site_seed(placer.site);
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-6.95);
    // Sun-baked gravel side-alley running perpendicular between adjacent adobe blocks.
    if let Some(alley_start) = road_edge_local_from(
        placer.field,
        placer.site,
        Vector3::new(23.5, 0.0, 0.0),
        Some((0.0, -1.0)),
    ) {
        build_connecting_road(
            placer,
            "AdobeSideAlley",
            false,
            4.0,
            alley_start,
            Vector3::new(23.5, 0.0, 18.0),
        );
    }
    const FRONT_X: [f32; 5] = [-19.0, -9.5, 0.0, 9.5, 19.0];
    if let Some(road_edge_z) = curb_opt {
        add_sidewalk_strip(placer, road_edge_z, &FRONT_X, face_road);
        add_plaza_pad(
            placer,
            "Courtyard",
            road_edge_z,
            &[(10.5, -0.02)],
            &[-12.0, 0.0, 12.0],
            face_road,
        );
    }
    const FRONT_KITS: [[(&str, &str); 5]; 4] = [
        [
            ("AdobeA", "pp_adobe_house_1"),
            ("PuebloA", "pp_adobe_house_2"),
            ("Cantina", "pp_adobe_cantina"),
            ("AdobeB", "pp_adobe_house_1"),
            ("PuebloB", "pp_adobe_house_2"),
        ],
        [
            ("PuebloA", "pp_adobe_house_2"),
            ("AdobeA", "pp_adobe_house_1"),
            ("PuebloB", "pp_adobe_house_2"),
            ("Cantina", "pp_adobe_cantina"),
            ("AdobeB", "pp_adobe_house_1"),
        ],
        [
            ("Cantina", "pp_adobe_cantina"),
            ("AdobeA", "pp_adobe_house_1"),
            ("PuebloA", "pp_adobe_house_2"),
            ("AdobeB", "pp_adobe_house_1"),
            ("PuebloB", "pp_adobe_house_2"),
        ],
        [
            ("AdobeA", "pp_adobe_house_1"),
            ("Cantina", "pp_adobe_cantina"),
            ("AdobeB", "pp_adobe_house_1"),
            ("PuebloA", "pp_adobe_house_2"),
            ("AdobeC", "pp_adobe_house_1"),
        ],
    ];
    let kit = &FRONT_KITS[(seed as usize) % FRONT_KITS.len()];
    for (i, (&x, &(name, id))) in FRONT_X.iter().zip(kit.iter()).enumerate() {
        let jitter = (((seed.wrapping_add(i as u64 * 13) % 9) as f32) / 8.0 - 0.5) * 0.8;
        let base_z = if id == "pp_adobe_cantina" {
            curb_z + 7.4
        } else {
            curb_z + 6.7
        };
        manifest_prop(
            placer,
            name,
            id,
            Vector3::new(x, 0.0, base_z + jitter),
            face_road,
            1.0,
        );
    }

    // Raised pedestrian streetscape (+0.16 m sidewalk deck).
    for (i, x) in [-14.2_f32, 4.8].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Bench{i}"),
            "pp_bench_planter",
            Vector3::new(*x, 0.16, curb_z + 2.35),
            face_road,
            1.0,
        );
    }
    for (i, x) in [-21.5_f32, -4.8, 14.2].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.05),
            face_road,
            1.0,
        );
    }

    // Second-row adobe backdrop and occasional dry oasis palm for Arroyo Town depth.
    let (back_a, back_b) = if seed.is_multiple_of(2) {
        ("pp_adobe_house_2", "pp_adobe_house_1")
    } else {
        ("pp_adobe_house_1", "pp_adobe_house_2")
    };
    manifest_prop(
        placer,
        "BackAdobeA",
        back_a,
        Vector3::new(-12.0, 0.0, 12.0),
        face_road + 0.06,
        1.0,
    );
    manifest_prop(
        placer,
        "BackAdobeB",
        back_b,
        Vector3::new(10.0, 0.0, 12.0),
        face_road - 0.06,
        1.0,
    );
    let mut placed_palms: Vec<(f32, f32)> = Vec::new();
    match seed % 3 {
        0 => {
            spawn_dry_palm(
                placer,
                "CourtPalmA",
                "pp_palm_oasis_1",
                (-1.5, 11.5),
                0.4,
                &mut placed_palms,
            );
        }
        1 => {
            spawn_dry_palm(
                placer,
                "CourtPalmB",
                "pp_palm_oasis_2",
                (17.5, 12.5),
                1.1,
                &mut placed_palms,
            );
        }
        _ => {
            spawn_dry_palm(
                placer,
                "CourtPalmA",
                "pp_palm_oasis_1",
                (-1.5, 11.5),
                0.6,
                &mut placed_palms,
            );
            spawn_dry_palm(
                placer,
                "CourtPalmB",
                "pp_palm_oasis_2",
                (17.5, 12.5),
                1.4,
                &mut placed_palms,
            );
        }
    }

    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        seed ^ 0x4144_4F42,
    );
}

fn build_adobe_square(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-9.45);
    connect_to_main_road(
        placer,
        "AdobeSquareEntry",
        true,
        4.2,
        Vector3::new(0.0, 0.0, -2.0),
        Some((0.0, -1.0)),
    );
    if let Some(road_edge_z) = curb_opt {
        add_sidewalk_strip(placer, road_edge_z, &[-9.5, 0.0, 9.5], face_road);
        add_plaza_pad(
            placer,
            "Plaza",
            road_edge_z,
            &[(9.5, -0.02), (21.0, -0.025)],
            &[-12.0, 0.0, 12.0],
            face_road,
        );
    }
    manifest_prop(
        placer,
        "Cantina",
        "pp_adobe_cantina",
        Vector3::new(0.0, 0.12, 5.0),
        face_road,
        1.0,
    );
    manifest_prop(
        placer,
        "FlankAdobeL",
        "pp_adobe_house_2",
        Vector3::new(-13.5, 0.12, 8.5),
        face_road + 0.22,
        1.0,
    );
    manifest_prop(
        placer,
        "FlankAdobeR",
        "pp_adobe_house_1",
        Vector3::new(13.5, 0.12, 8.5),
        face_road - 0.22,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.12, -2.5),
        0.25,
        1.0,
    );
    for (i, (x, z, yaw_off)) in [
        (-9.5_f32, -1.0_f32, 0.18_f32),
        (9.5, -1.0, -0.18),
        (-10.5, 4.5, 0.35),
    ]
    .iter()
    .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Stall{i}"),
            "pp_market_stall",
            Vector3::new(*x, 0.12, *z),
            face_road + *yaw_off,
            1.0,
        );
    }
    for (i, (x, z)) in [(-5.2_f32, -3.2_f32), (5.2, -3.2)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Bench{i}"),
            "pp_bench_planter",
            Vector3::new(*x, 0.12, *z),
            face_road,
            1.0,
        );
    }
    for (i, x) in [-12.5_f32, 0.0, 12.5].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.2),
            face_road,
            1.0,
        );
    }
    let mut placed_palms: Vec<(f32, f32)> = Vec::new();
    for (name, id, local, yaw) in [
        ("PalmA", "pp_palm_oasis_1", (-13.0_f32, 1.5_f32), 0.4_f32),
        ("PalmB", "pp_palm_oasis_2", (13.0, 2.0), 1.1),
        ("PalmC", "pp_palm_oasis_1", (10.5, 11.5), 2.0),
    ] {
        spawn_dry_palm(placer, name, id, local, yaw, &mut placed_palms);
    }
    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        site_seed(placer.site) ^ 0x4153_5152,
    );
}

fn build_mission_church(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-9.95);
    connect_to_main_road(
        placer,
        "MissionEntryRoad",
        true,
        4.0,
        Vector3::new(0.0, 0.0, 3.0),
        Some((0.0, -1.0)),
    );
    if let Some(road_edge_z) = curb_opt {
        add_sidewalk_strip(placer, road_edge_z, &[-9.5, 0.0, 9.5], face_road);
        add_plaza_pad(
            placer,
            "MissionYard",
            road_edge_z,
            &[(9.5, -0.02), (21.0, -0.025)],
            &[-6.0, 6.0],
            face_road,
        );
    }
    manifest_prop(
        placer,
        "MissionBelltower",
        "pp_mission_belltower",
        Vector3::new(0.0, 0.12, 4.0),
        face_road,
        1.0,
    );
    build_stone_wall_run(
        placer,
        "CourtL",
        Vector3::new(-10.5, 0.0, -3.5),
        0.0,
        1.0,
        3,
    );
    build_stone_wall_run(placer, "CourtR", Vector3::new(10.5, 0.0, -3.5), 0.0, 1.0, 3);
    build_stone_wall_run(
        placer,
        "FrontWallL",
        Vector3::new(-10.5, 0.0, -3.5),
        1.0,
        0.0,
        1,
    );
    build_stone_wall_run(
        placer,
        "FrontWallR",
        Vector3::new(4.5, 0.0, -3.5),
        1.0,
        0.0,
        1,
    );
    for (i, x) in [-4.5_f32, 4.5].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Lamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, curb_z + 1.2),
            face_road,
            1.0,
        );
    }
    for (i, x) in [-6.5_f32, 6.5].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("Bench{i}"),
            "pp_bench_planter",
            Vector3::new(*x, 0.12, -1.5),
            face_road,
            1.0,
        );
    }
    let mut placed_palms: Vec<(f32, f32)> = Vec::new();
    for (name, id, local, yaw) in [
        ("PalmA", "pp_palm_oasis_1", (9.5_f32, 6.5_f32), 0.5_f32),
        ("PalmB", "pp_palm_oasis_2", (-9.5, 7.0), 1.3),
        ("PalmC", "pp_palm_oasis_1", (-13.0, 0.5), 2.1),
    ] {
        spawn_dry_palm(placer, name, id, local, yaw, &mut placed_palms);
    }
}

fn build_sandstone_arch(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "SandstoneArch",
        "pp_sandstone_arch",
        Vector3::ZERO,
        0.0,
        1.0,
    );
}

fn build_desert_watertower(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    connect_to_main_road(
        placer,
        "WatertowerSpur",
        false,
        3.8,
        Vector3::new(0.0, 0.0, -2.5),
        None,
    );
    manifest_prop(
        placer,
        "Watertower",
        "pp_desert_watertower",
        Vector3::ZERO,
        face_road,
        1.0,
    );
    build_fence_run(placer, "FenceL", Vector3::new(-8.0, 0.0, -4.5), 0.0, 1.0, 3);
    build_fence_run(
        placer,
        "FenceBack",
        Vector3::new(-8.0, 0.0, 7.5),
        1.0,
        0.0,
        4,
    );
    manifest_prop(
        placer,
        "RockA",
        "pp_rock_block_a_sandstone",
        Vector3::new(5.2, 0.0, -2.0),
        0.4,
        1.0,
    );
    manifest_prop(
        placer,
        "RockB",
        "pp_rock_cluster_sandstone",
        Vector3::new(-5.5, 0.0, 4.2),
        1.3,
        0.95,
    );
    manifest_prop(
        placer,
        "RockC",
        "pp_rock_slab_sandstone",
        Vector3::new(6.5, 0.0, 4.5),
        2.1,
        0.9,
    );
    manifest_prop(
        placer,
        "Sage",
        "pp_desert_sage",
        Vector3::new(4.2, 0.0, -4.2),
        0.7,
        0.85,
    );
}

fn build_desert_windmill(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    manifest_prop(
        placer,
        "WindmillPump",
        "pp_windmill_pump",
        Vector3::ZERO,
        face_road + 0.25,
        1.0,
    );
    build_fence_run(placer, "FenceW", Vector3::new(-6.5, 0.0, -4.0), 0.0, 1.0, 3);
    build_fence_run(
        placer,
        "FenceBack",
        Vector3::new(-6.5, 0.0, 8.0),
        1.0,
        0.0,
        3,
    );
    build_fence_run(placer, "FenceE", Vector3::new(5.5, 0.0, -4.0), 0.0, 1.0, 3);
    manifest_prop(
        placer,
        "RockA",
        "pp_rock_block_b_sandstone",
        Vector3::new(-4.8, 0.0, 2.5),
        0.8,
        0.9,
    );
    manifest_prop(
        placer,
        "Sage",
        "pp_desert_sage",
        Vector3::new(4.2, 0.0, -2.5),
        0.3,
        0.8,
    );
    manifest_prop(
        placer,
        "Bush",
        "pp_dead_bush_desert_1",
        Vector3::new(-3.5, 0.0, -3.5),
        1.4,
        1.0,
    );
}

fn build_lookout_tower(placer: &mut LandmarkPlacer<'_>) {
    let face_road = std::f32::consts::PI;
    connect_to_main_road(
        placer,
        "LookoutPullout",
        false,
        4.4,
        Vector3::new(0.0, 0.0, -3.5),
        None,
    );
    manifest_prop(
        placer,
        "LookoutTower",
        "pp_lookout_tower",
        Vector3::new(0.0, 0.0, 1.0),
        face_road,
        1.0,
    );
    // Wooden guardrail posts framing the El Mirador gravel pullout & overlook edge.
    for (i, x) in [-9.0_f32, -6.2, -3.4, 3.4, 6.2, 9.0].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("GuardPost{i}"),
            "pp_fence_post",
            Vector3::new(*x, 0.0, -5.5),
            0.0,
            1.0,
        );
    }
    build_fence_run(
        placer,
        "RimRailL",
        Vector3::new(-11.5, 0.0, -5.0),
        1.0,
        0.0,
        1,
    );
    build_fence_run(
        placer,
        "RimRailR",
        Vector3::new(7.5, 0.0, -5.0),
        1.0,
        0.0,
        1,
    );
    manifest_prop(
        placer,
        "CragL",
        "pp_rock_crag_sandstone",
        Vector3::new(-7.5, 0.0, 4.5),
        0.5,
        0.95,
    );
    manifest_prop(
        placer,
        "SlabR",
        "pp_rock_slab_sandstone",
        Vector3::new(7.0, 0.0, 3.0),
        1.6,
        1.0,
    );
    manifest_prop(
        placer,
        "Sage",
        "pp_desert_sage",
        Vector3::new(5.0, 0.0, -3.0),
        0.9,
        0.85,
    );
}

fn build_oasis_palms(placer: &mut LandmarkPlacer<'_>) {
    let seed = site_seed(placer.site);
    let yaw_base = ((seed % 64) as f32 / 64.0) * std::f32::consts::TAU;
    let mut placed_local: Vec<(f32, f32)> = Vec::new();
    let specs: [(&str, &str, (f32, f32), f32); 5] = [
        ("PalmA", "pp_palm_oasis_1", (-1.5, -10.0), 0.25),
        ("PalmB", "pp_palm_oasis_2", (1.2, -4.2), 1.15),
        ("PalmC", "pp_palm_oasis_1", (-2.0, 1.4), 2.20),
        ("PalmD", "pp_palm_oasis_2", (0.8, 6.8), 3.35),
        ("PalmE", "pp_palm_oasis_1", (-1.2, 11.8), 4.60),
    ];
    for (name, id, local, yaw_off) in specs {
        spawn_dry_palm(
            placer,
            name,
            id,
            local,
            yaw_base + yaw_off,
            &mut placed_local,
        );
    }

    const REED_ALONG: [f32; 6] = [-12.0, -7.2, -2.6, 2.4, 7.0, 11.8];
    let shore_pts = oasis_shoreline_reed_locals(placer.field, placer.site, &REED_ALONG);
    if !shore_pts.is_empty() {
        for (i, (lx, lz)) in shore_pts.into_iter().enumerate() {
            manifest_prop(
                placer,
                &format!("ShoreReeds{i}A"),
                "pp_reeds",
                Vector3::new(lx, 0.0, lz),
                i as f32 * 0.55,
                1.0,
            );
            manifest_prop(
                placer,
                &format!("ShoreReeds{i}B"),
                "pp_reeds",
                Vector3::new(lx + 0.6, 0.0, lz + 0.8),
                i as f32 * 0.55 + 0.8,
                1.0,
            );
        }
    } else {
        reeds_cluster(placer, "ReedsA", -2.0, -6.0);
        reeds_cluster(placer, "ReedsB", -3.0, 1.5);
        reeds_cluster(placer, "ReedsC", -2.0, 8.0);
    }
}

fn build_abandoned_well(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::ZERO,
        PI + 0.22,
        1.0,
    );
    manifest_prop(
        placer,
        "Rock",
        "pp_rock_block_a_sandstone",
        Vector3::new(-3.8, 0.0, 2.0),
        0.5,
        0.9,
    );
    dead_bush_accents(placer, "Well");
}

fn build_village_wall_run(
    placer: &mut LandmarkPlacer<'_>,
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
        manifest_prop(
            placer,
            &format!("{prefix}{index}"),
            "pp_stone_wall",
            Vector3::new(x, 0.0, z + TILE_M * 0.5),
            WALL_YAW,
            1.0,
        );
        z += TILE_M;
        index += 1;
    }
}

/// Spacing between consecutive alpine gondola pylons marching uphill from a terminal, metres.
const GONDOLA_PYLON_STEP_M: f32 = 42.0;
/// Footprint clearance radius for `pp_gondola_pylon` (`manifest.json`: 4.468 m), metres.
const GONDOLA_PYLON_FOOTPRINT_M: f32 = 4.5;

/// Choose the best uphill cableway direction away from the road (`local +Z` fan) for a
/// `"gondola_terminal"` site, returning `(station_yaw, pylons)` where each pylon entry is
/// `(local_x, local_z, local_yaw)` at ~42 m intervals along the cable line.
#[must_use]
pub(crate) fn gondola_cableway_plan(
    field: &Field,
    site: &PlacedLandmark,
) -> (f32, Vec<(f32, f32, f32)>) {
    const FAN_ANGLES: [f32; 5] = [-0.35, -0.18, 0.0, 0.18, 0.35];
    let mut best_yaw = std::f32::consts::PI;
    let mut best_pylons: Vec<(f32, f32, f32)> = Vec::new();
    let mut best_score: (usize, f32) = (0, f32::NEG_INFINITY);

    for angle in FAN_ANGLES {
        let (dx, dz) = angle.sin_cos();
        // `pp_gondola_station`'s open cable launch bay faces local `-Z`; rotating local `-Z`
        // to `(dx, dz)` aligns the bay straight down the cable line. `pp_gondola_pylon`'s
        // cable runs along local `Z` with crossarms along local `X`, matching the same yaw.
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

fn build_alpine_resort_village(placer: &mut LandmarkPlacer<'_>) {
    // Legacy buildings/slabs (`pp_shop_*`, `pp_sidewalk_slab`, `pp_plaza_slab`) face glTF `+Z`,
    // so `face_legacy = PI` turns them toward the road (site-local `-Z`).
    // New Pass 2 alpine props (`pp_alpine_lodge`, `pp_ski_rack_bench`) face glTF `-Z` (`yaw = 0`).
    let face_legacy = std::f32::consts::PI;
    let curb_opt = sidewalk_curb_local_z(placer.field, placer.site);
    let curb_z = curb_opt.unwrap_or(-9.45);
    connect_to_main_road(
        placer,
        "ResortEntryRoad",
        true,
        4.4,
        Vector3::new(0.0, 0.0, -3.5),
        Some((0.0, -1.0)),
    );
    if let Some(road_edge_z) = curb_opt {
        add_sidewalk_strip(placer, road_edge_z, &[-14.0, -4.5, 5.0, 14.5], face_legacy);
        add_plaza_pad(
            placer,
            "ResortPlaza",
            road_edge_z,
            &[(9.5, -0.02), (21.0, -0.025)],
            &[-12.0, 0.0, 12.0],
            face_legacy,
        );
    }
    manifest_prop(
        placer,
        "AlpineLodge",
        "pp_alpine_lodge",
        Vector3::new(0.0, 0.12, 6.0),
        0.0,
        1.0,
    );
    manifest_prop(
        placer,
        "BikeShop",
        "pp_shop_bike",
        Vector3::new(-13.2, 0.12, 3.0),
        face_legacy + 0.16,
        1.0,
    );
    manifest_prop(
        placer,
        "Bakery",
        "pp_shop_bakery",
        Vector3::new(13.2, 0.12, 3.0),
        face_legacy - 0.16,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.12, -3.5),
        0.0,
        1.0,
    );
    for (i, (x, yaw)) in [(-6.2_f32, 0.18_f32), (6.2, -0.18)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("SkiBench{i}"),
            "pp_ski_rack_bench",
            Vector3::new(*x, 0.12, -3.0),
            *yaw,
            1.0,
        );
    }
    for (i, (x, yaw)) in [(-7.5_f32, 0.12_f32), (7.5, -0.12)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("ResortBunting{i}"),
            "pp_bunting_span",
            Vector3::new(*x, 0.0, 1.5),
            *yaw,
            1.0,
        );
    }
    let lamp_z = curb_z + 2.6;
    for (i, x) in [-12.0_f32, -4.5, 4.5, 12.0].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("ResortLamp{i}"),
            "pp_street_lamp",
            Vector3::new(*x, 0.16, lamp_z),
            face_legacy,
            1.0,
        );
    }
    manifest_prop(
        placer,
        "ResortPineL",
        "pp_pine_1",
        Vector3::new(-18.5, 0.0, 9.0),
        0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "ResortPineR",
        "pp_pine_2",
        Vector3::new(18.5, 0.0, 9.5),
        1.45,
        1.0,
    );
    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        site_seed(placer.site) ^ 0x414C_5056,
    );
}

fn build_pass_summit(placer: &mut LandmarkPlacer<'_>) {
    connect_to_main_road(
        placer,
        "SummitPullout",
        true,
        4.2,
        Vector3::new(0.0, 0.0, -4.0),
        Some((0.0, -1.0)),
    );
    for (i, x) in [-6.0_f32, 6.0].iter().enumerate() {
        manifest_paving_prop(
            placer,
            &format!("SummitPlaza{i}"),
            "pp_plaza_slab",
            Vector3::new(*x, -0.02, 0.5),
            std::f32::consts::PI,
            1.0,
        );
    }
    // `pp_pass_monument` front elevation plaque & penguin medallion face glTF `-Z` (toward road).
    manifest_prop(
        placer,
        "PassMonument",
        "pp_pass_monument",
        Vector3::new(0.0, 0.12, 0.0),
        0.0,
        1.0,
    );
    for (i, (x, yaw)) in [(-6.4_f32, 0.22_f32), (6.4, -0.22)].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("SummitBench{i}"),
            "pp_ski_rack_bench",
            Vector3::new(*x, 0.12, -1.2),
            *yaw,
            1.0,
        );
    }
    // Chained 6.0 m `pp_snow_fence` windbreak behind the summit plaza.
    // `yaw = -FRAC_PI_2` aligns the 6.0 m local-Z tile along site-local X with slatted front
    // (`-X`) facing the plaza (`-Z`) and the 18 deg lean (`+X`) tilting backward (`+Z`).
    for (i, x) in [-6.0_f32, 0.0, 6.0].iter().enumerate() {
        manifest_prop(
            placer,
            &format!("SummitSnowFence{i}"),
            "pp_snow_fence",
            Vector3::new(*x, 0.0, 6.8),
            -std::f32::consts::FRAC_PI_2,
            1.0,
        );
    }
}

fn build_gondola_terminal(placer: &mut LandmarkPlacer<'_>) {
    let (station_yaw, pylons) = gondola_cableway_plan(placer.field, placer.site);
    connect_to_main_road(
        placer,
        "GondolaAccess",
        false,
        4.2,
        Vector3::new(0.0, 0.0, -4.5),
        Some((0.0, -1.0)),
    );
    manifest_prop(
        placer,
        "GondolaStation",
        "pp_gondola_station",
        Vector3::ZERO,
        station_yaw,
        1.0,
    );
    // Place `pp_ski_rack_bench` directly beside the station's `-X` boarding terrace.
    let (sin_s, cos_s) = station_yaw.sin_cos();
    let bench_lx = -7.2 * cos_s + (-1.5) * sin_s;
    let bench_lz = -(-7.2) * sin_s + (-1.5) * cos_s;
    manifest_prop(
        placer,
        "BoardingBench",
        "pp_ski_rack_bench",
        Vector3::new(bench_lx, 0.0, bench_lz),
        station_yaw + std::f32::consts::FRAC_PI_2,
        1.0,
    );
    for (i, (lx, lz, yaw)) in pylons.into_iter().enumerate() {
        manifest_prop(
            placer,
            &format!("GondolaPylon{i}"),
            "pp_gondola_pylon",
            Vector3::new(lx, 0.0, lz),
            yaw,
            1.0,
        );
    }
}

fn build_alpine_chapel(placer: &mut LandmarkPlacer<'_>) {
    connect_to_main_road(
        placer,
        "ChapelPath",
        false,
        3.0,
        Vector3::new(0.0, 0.0, -3.5),
        Some((0.0, -1.0)),
    );
    // `pp_alpine_chapel` entrance porch & stone steps face glTF `-Z` (toward road/valley).
    manifest_prop(
        placer,
        "AlpineChapel",
        "pp_alpine_chapel",
        Vector3::new(0.0, 0.0, 1.5),
        0.0,
        1.0,
    );
    build_stone_wall_run(
        placer,
        "TerraceL",
        Vector3::new(-9.5, 0.0, -3.5),
        0.0,
        1.0,
        2,
    );
    build_stone_wall_run(
        placer,
        "TerraceR",
        Vector3::new(9.5, 0.0, -3.5),
        0.0,
        1.0,
        2,
    );
    build_stone_wall_run(
        placer,
        "EntryWallL",
        Vector3::new(-9.5, 0.0, -3.5),
        1.0,
        0.0,
        1,
    );
    build_stone_wall_run(
        placer,
        "EntryWallR",
        Vector3::new(3.5, 0.0, -3.5),
        1.0,
        0.0,
        1,
    );
    manifest_prop(
        placer,
        "ChapelPineL",
        "pp_pine_1",
        Vector3::new(-7.5, 0.0, 6.5),
        0.4,
        1.0,
    );
    manifest_prop(
        placer,
        "ChapelPineR",
        "pp_pine_2",
        Vector3::new(8.0, 0.0, 5.5),
        1.6,
        1.0,
    );
}

fn build_hay_barn(placer: &mut LandmarkPlacer<'_>) {
    // `pp_hay_barn` double barn doors & timber loading ramp face glTF `-Z` (toward road).
    manifest_prop(
        placer,
        "HayBarn",
        "pp_hay_barn",
        Vector3::new(0.0, 0.0, 0.5),
        0.12,
        1.0,
    );
    build_fence_run(
        placer,
        "PastureFenceF",
        Vector3::new(-9.0, 0.0, -4.5),
        1.0,
        0.0,
        2,
    );
    build_fence_run(
        placer,
        "PastureFenceR",
        Vector3::new(6.5, 0.0, -4.0),
        0.0,
        1.0,
        3,
    );
    manifest_prop(
        placer,
        "BarnPine",
        "pp_pine_3",
        Vector3::new(-7.5, 0.0, 4.5),
        0.8,
        1.0,
    );
}

fn build_village_models(placer: &mut LandmarkPlacer<'_>) {
    const HOUSE_IDS: [&str; 4] = ["pp_house_1", "pp_house_2", "pp_farmhouse", "pp_winery"];
    const HOUSE_X: f32 = 12.5;
    const LANE_Z: [f32; 4] = [-21.0, -7.0, 7.0, 21.0];

    connect_to_main_road(
        placer,
        "VillageAccessLane",
        false,
        4.0,
        Vector3::new(0.0, 0.0, -24.0),
        None,
    );
    build_connecting_road(
        placer,
        "VillageMainLane",
        false,
        4.0,
        Vector3::new(0.0, 0.0, -24.0),
        Vector3::new(0.0, 0.0, 28.0),
    );

    let mut pick = 0usize;
    for (lane_i, &z) in LANE_Z.iter().enumerate() {
        for side in [-1.0_f32, 1.0] {
            let id = HOUSE_IDS[pick % HOUSE_IDS.len()];
            pick += 1;
            let yaw = if side < 0.0 {
                std::f32::consts::FRAC_PI_2 + lane_i as f32 * 0.04
            } else {
                -std::f32::consts::FRAC_PI_2 - lane_i as f32 * 0.04
            };
            manifest_prop(
                placer,
                &format!("House{lane_i}_{}", if side < 0.0 { "L" } else { "R" }),
                id,
                Vector3::new(side * HOUSE_X, 0.0, z),
                yaw,
                1.0,
            );
        }
    }

    manifest_prop(
        placer,
        "Church",
        "pp_church",
        Vector3::new(0.0, 0.0, 32.0),
        0.15,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 4.0),
        0.35,
        1.0,
    );
    build_village_wall_run(placer, "WallL", -5.5, -24.0, 24.0);
    build_village_wall_run(placer, "WallR", 5.5, -24.0, 24.0);
    for (i, (x, z)) in [(-14.0, -18.0), (14.5, 16.0), (-13.0, 12.0)]
        .iter()
        .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Tree{i}"),
            if i % 2 == 0 {
                "pp_broadleaf_1"
            } else {
                "pp_broadleaf_2"
            },
            Vector3::new(*x, 0.0, *z),
            i as f32 * 0.5,
            1.0,
        );
    }
    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        pp_world::CrowdClimate::for_theme_and_elevation(&placer.theme.name, placer.site.ground_y),
        site_seed(placer.site) ^ 0x5649_4C4C,
    );
}

fn build_mill(placer: &mut LandmarkPlacer<'_>) {
    connect_to_main_road(placer, "WineryDriveway", false, 3.8, Vector3::ZERO, None);
    manifest_prop(placer, "Mill", "pp_winery", Vector3::ZERO, 0.2, 1.0);
    build_stone_wall_run(placer, "Wall", Vector3::new(-9.0, 0.0, -6.0), 0.0, 1.0, 4);
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_1",
        Vector3::new(8.0, 0.0, 4.0),
        0.4,
        1.0,
    );
}

fn build_statue(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Crag",
        "pp_rock_crag_granite",
        Vector3::new(0.0, 0.0, 1.0),
        0.1,
        1.15,
    );
    manifest_prop(
        placer,
        "Cliff",
        "pp_cliff_granite_a",
        Vector3::new(-6.0, 0.0, -2.0),
        0.5,
        0.9,
    );
    build_stone_wall_run(placer, "Plinth", Vector3::new(-3.0, 0.0, 5.0), 1.0, 0.0, 3);
}

fn build_arch(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(placer, "Arch", "pp_desert_arch", Vector3::ZERO, 0.0, 1.0);
}

fn site_seed(site: &PlacedLandmark) -> u64 {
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

fn build_animals(placer: &mut LandmarkPlacer<'_>) {
    build_fence_pen(placer, "Pen", 7, 5, Some(3));
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 0.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "FlowersA",
        "pp_flowers_alpine_a",
        Vector3::new(-4.0, 0.0, 3.0),
        0.3,
        1.0,
    );
    manifest_prop(
        placer,
        "FlowersB",
        "pp_flowers_alpine_b",
        Vector3::new(3.5, 0.0, -2.5),
        0.8,
        1.0,
    );
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_2",
        Vector3::new(6.0, 0.0, 5.0),
        0.5,
        1.0,
    );
    let species: &[AnimalSpecies] = if placer.site.id == "herd" {
        &[
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
        ]
    } else {
        &[
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowBrown,
        ]
    };
    let bounds = PastureBounds {
        min_x: -12.6,
        max_x: 12.6,
        min_z: -8.6,
        max_z: 8.6,
        obstacles: vec![
            ObstacleDisc {
                x: 0.0,
                z: 0.0,
                radius_m: 2.4,
            },
            ObstacleDisc {
                x: 6.0,
                z: 5.0,
                radius_m: 1.8,
            },
        ],
    };
    if !is_below_water_table(
        placer.field,
        placer.site.ground_y,
        WATER_TABLE_LANDMARK_DRY_MARGIN_M,
    ) {
        animals::spawn_herd(
            placer.root,
            placer.field,
            placer.site,
            placer.catalog,
            site_seed(placer.site),
            species,
            bounds,
        );
    }
}

fn build_camp(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Hut",
        "pp_hut",
        Vector3::new(-2.0, 0.0, 0.5),
        0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Rocks",
        "pp_rock_cluster_granite",
        Vector3::new(3.5, 0.0, -1.0),
        0.8,
        1.0,
    );
    manifest_prop(
        placer,
        "PineA",
        "pp_pine_1",
        Vector3::new(-5.0, 0.0, 4.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "PineB",
        "pp_pine_2",
        Vector3::new(5.5, 0.0, 3.0),
        1.1,
        1.0,
    );
}

fn build_cacti(placer: &mut LandmarkPlacer<'_>) {
    let models = [
        ("SaguaroA", "pp_saguaro_1", -3.0_f32, 0.0, 0.0),
        ("SaguaroB", "pp_saguaro_2", 1.5, 2.0, 0.4),
        ("SaguaroC", "pp_saguaro_1", 4.0, -1.0, 0.9),
        ("Sage", "pp_desert_sage", -1.0, 4.0, 0.2),
        ("Rock", "pp_rock_block_a_sandstone", 3.0, 5.0, 1.4),
    ];
    for (name, id, x, z, yaw) in models {
        manifest_prop(placer, name, id, Vector3::new(x, 0.0, z), yaw, 1.0);
    }
}

fn build_ruin(placer: &mut LandmarkPlacer<'_>) {
    for (i, (id, x, z, yaw, scale)) in [
        ("pp_rock_crag_sandstone", -6.0_f32, 0.0, 0.0, 1.0),
        ("pp_cliff_sandstone_a", -2.0, 2.0, 0.9, 0.75),
        ("pp_rock_slab_sandstone", 3.0, -1.0, 0.2, 1.05),
        ("pp_stone_wall", 6.5, 2.5, 1.4, 1.0),
    ]
    .iter()
    .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Ruin{i}"),
            id,
            Vector3::new(*x, 0.0, *z),
            *yaw,
            *scale,
        );
    }
}

fn build_wreck(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "RockA",
        "pp_rock_block_b_sandstone",
        Vector3::new(0.0, 0.0, 0.0),
        0.6,
        1.1,
    );
    manifest_prop(
        placer,
        "RockB",
        "pp_rock_cluster_sandstone",
        Vector3::new(2.5, 0.0, 1.2),
        1.2,
        0.95,
    );
}

fn build_castle(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Keep",
        "pp_cliff_granite_b",
        Vector3::new(0.0, 0.0, 2.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "FlankL",
        "pp_cliff_granite_a",
        Vector3::new(-8.0, 0.0, -2.0),
        0.4,
        0.95,
    );
    manifest_prop(
        placer,
        "FlankR",
        "pp_cliff_sandstone_a",
        Vector3::new(7.0, 0.0, -1.0),
        1.1,
        0.9,
    );
    build_stone_wall_run(placer, "Wall", Vector3::new(-6.0, 0.0, -5.0), 1.0, 0.0, 4);
    manifest_prop(
        placer,
        "Rubble",
        "pp_rock_crag_granite",
        Vector3::new(5.0, 0.0, 3.0),
        0.8,
        1.0,
    );
}

fn build_temple_models(placer: &mut LandmarkPlacer<'_>) {
    for row in 0..2 {
        for index in 0..4 {
            manifest_prop(
                placer,
                &format!("Rock{row}{index}"),
                if index % 2 == 0 {
                    "pp_rock_crag_sandstone"
                } else {
                    "pp_rock_slab_sandstone"
                },
                Vector3::new(-9.0 + index as f32 * 6.0, 0.0, row as f32 * 7.0),
                0.15 * index as f32,
                1.0,
            );
        }
    }
    manifest_prop(
        placer,
        "Arch",
        "pp_desert_arch",
        Vector3::new(0.0, 0.0, -4.0),
        0.0,
        0.85,
    );
    build_stone_wall_run(placer, "WallL", Vector3::new(-10.0, 0.0, 10.0), 0.0, 1.0, 4);
    build_stone_wall_run(placer, "WallR", Vector3::new(4.0, 0.0, 10.0), 0.0, 1.0, 4);
}

fn build_waterfall_models(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Falls",
        "pp_waterfall",
        Vector3::new(0.0, 0.0, 0.0),
        0.0,
        1.0,
    );
    manifest_prop(
        placer,
        "Pool",
        "pp_pond",
        Vector3::new(0.0, 0.0, 6.0),
        0.0,
        1.0,
    );
    manifest_prop(
        placer,
        "Crag",
        "pp_rock_crag_granite",
        Vector3::new(-3.5, 0.0, 1.0),
        0.5,
        1.1,
    );
}

fn build_barn(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Barn",
        "pp_farmhouse",
        Vector3::new(-2.0, 0.0, 0.0),
        0.1,
        1.0,
    );
    build_fence_run(placer, "Fence", Vector3::new(-10.0, 0.0, -7.0), 0.0, 1.0, 6);
    let bounds = PastureBounds {
        min_x: 4.5,
        max_x: 11.5,
        min_z: -5.5,
        max_z: 5.5,
        obstacles: vec![ObstacleDisc {
            x: -2.0,
            z: 0.0,
            radius_m: 5.5,
        }],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[AnimalSpecies::Pig, AnimalSpecies::Pig, AnimalSpecies::Pig],
        bounds,
    );
}

fn build_silo_row(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "SiloL",
        "pp_farmhouse",
        Vector3::new(-6.0, 0.0, 0.0),
        0.0,
        0.95,
    );
    manifest_prop(
        placer,
        "SiloR",
        "pp_hut",
        Vector3::new(6.0, 0.0, 0.0),
        0.2,
        1.0,
    );
    wheat_cluster(placer, "Hay", 0.0, -4.0, 0.1);
    build_stone_wall_run(placer, "Wall", Vector3::new(-9.0, 0.0, 5.0), 1.0, 0.0, 4);
}

fn build_farmstead(placer: &mut LandmarkPlacer<'_>) {
    connect_to_main_road(
        placer,
        "FarmDriveway",
        false,
        4.0,
        Vector3::new(0.5, 0.0, 1.0),
        None,
    );
    manifest_prop(
        placer,
        "Farm",
        "pp_farmhouse",
        Vector3::new(-5.0, 0.0, 3.0),
        0.25,
        1.0,
    );
    manifest_prop(
        placer,
        "House",
        "pp_house_1",
        Vector3::new(6.0, 0.0, 2.0),
        -0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(1.0, 0.0, -1.0),
        0.4,
        1.0,
    );
    build_stone_wall_run(placer, "Wall", Vector3::new(-8.0, 0.0, -6.0), 1.0, 0.0, 5);
    let bounds = PastureBounds {
        min_x: -7.5,
        max_x: 8.5,
        min_z: -4.5,
        max_z: 9.5,
        obstacles: vec![
            ObstacleDisc {
                x: -5.0,
                z: 3.0,
                radius_m: 5.5,
            },
            ObstacleDisc {
                x: 6.0,
                z: 2.0,
                radius_m: 5.5,
            },
            ObstacleDisc {
                x: 1.0,
                z: -1.0,
                radius_m: 2.4,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[
            AnimalSpecies::CowHolstein,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Pig,
        ],
        bounds,
    );
}

fn build_pasture(placer: &mut LandmarkPlacer<'_>) {
    build_fence_pen(placer, "Pasture", 9, 6, Some(4));
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 0.0),
        0.1,
        1.0,
    );
    manifest_prop(
        placer,
        "Flowers",
        "pp_flowers_alpine_a",
        Vector3::new(-5.0, 0.0, 4.0),
        0.5,
        1.0,
    );
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_2",
        Vector3::new(7.0, 0.0, -3.0),
        0.9,
        1.0,
    );
    let seed = site_seed(placer.site);
    let species: &[AnimalSpecies] = match seed % 3 {
        0 => &[
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowBrown,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
        ],
        1 => &[
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
        ],
        _ => &[
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
            AnimalSpecies::Sheep,
        ],
    };
    let bounds = PastureBounds {
        min_x: -16.6,
        max_x: 16.6,
        min_z: -10.6,
        max_z: 10.6,
        obstacles: vec![
            ObstacleDisc {
                x: 0.0,
                z: 0.0,
                radius_m: 2.4,
            },
            ObstacleDisc {
                x: 7.0,
                z: -3.0,
                radius_m: 1.8,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        seed,
        species,
        bounds,
    );
}

fn build_windmill(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Shed",
        "pp_hut",
        Vector3::new(0.0, 0.0, 0.0),
        0.15,
        1.0,
    );
    wheat_cluster(placer, "Crop", 5.0, 2.0, 0.6);
    build_stone_wall_run(placer, "Wall", Vector3::new(4.0, 0.0, -4.0), 0.0, 1.0, 4);
}

fn dead_bush_accents(placer: &mut LandmarkPlacer<'_>, prefix: &str) {
    manifest_prop(
        placer,
        &format!("{prefix}BushA"),
        "pp_dead_bush_desert_1",
        Vector3::new(5.5, 0.0, 4.5),
        0.4,
        1.0,
    );
    manifest_prop(
        placer,
        &format!("{prefix}BushB"),
        "pp_dead_bush_desert_2",
        Vector3::new(-4.5, 0.0, 5.5),
        0.9,
        1.0,
    );
}

fn build_abandoned_barn(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Barn",
        "pp_abandoned_barn",
        Vector3::new(-1.0, 0.0, 0.0),
        PI + 0.28,
        1.0,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(6.8, 0.0, -2.5),
        1.0,
        0.0,
        3,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_desert_2",
        Vector3::new(9.5, 0.0, -3.5),
        0.35,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
}

fn build_abandoned_house(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "House",
        "pp_abandoned_house",
        Vector3::ZERO,
        PI - 0.26,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(-6.8, 0.0, -2.0),
        PI + 0.22,
        1.0,
    );
    build_tiled_run(
        placer,
        "Wall",
        ABANDONED_WALL_TILE,
        Vector3::new(6.8, 0.0, -3.0),
        1.0,
        0.0,
        2,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_alpine_2",
        Vector3::new(-8.0, 0.0, 2.5),
        0.2,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
}

fn build_abandoned_wooden_house(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Cabin",
        "pp_abandoned_wooden_house",
        Vector3::new(-2.0, 0.0, 0.0),
        PI + 0.24,
        1.0,
    );
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::new(7.5, 0.0, 2.5),
        PI - 0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(3.8, 0.0, -2.5),
        PI - 0.18,
        1.0,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(-16.5, 0.0, -2.5),
        1.0,
        0.0,
        3,
    );
    manifest_prop(
        placer,
        "BushA",
        "pp_dead_bush_desert_2",
        Vector3::new(4.0, 0.0, 6.0),
        0.5,
        1.0,
    );
    manifest_prop(
        placer,
        "BushB",
        "pp_dead_bush_desert_2",
        Vector3::new(-6.5, 0.0, 5.0),
        1.1,
        1.0,
    );
}

fn build_abandoned_shed(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::ZERO,
        PI + 0.30,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(4.2, 0.0, -1.0),
        1.0,
        0.0,
        2,
    );
}

fn build_abandoned_farmstead(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Barn",
        "pp_abandoned_barn",
        Vector3::new(-7.5, 0.0, 2.0),
        PI + 0.30,
        1.0,
    );
    if site_seed(placer.site).is_multiple_of(2) {
        manifest_prop(
            placer,
            "House",
            "pp_abandoned_house",
            Vector3::new(7.5, 0.0, 1.5),
            PI - 0.30,
            1.0,
        );
    } else {
        manifest_prop(
            placer,
            "Cabin",
            "pp_abandoned_wooden_house",
            Vector3::new(7.5, 0.0, 1.5),
            PI - 0.30,
            1.0,
        );
    }
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::new(0.5, 0.0, 9.5),
        PI + 0.25,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(0.2, 0.0, 0.5),
        PI + 0.18,
        1.0,
    );
    build_tiled_run(
        placer,
        "Wall",
        ABANDONED_WALL_TILE,
        Vector3::new(-19.5, 0.0, -2.5),
        1.0,
        0.0,
        2,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(12.5, 0.0, -2.0),
        1.0,
        0.0,
        2,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_desert_2",
        Vector3::new(11.0, 0.0, -4.0),
        0.45,
        1.0,
    );
    dead_bush_accents(placer, "Homestead");
}

fn build_hay_yard(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Shed",
        "pp_farmhouse",
        Vector3::new(-5.0, 0.0, 0.0),
        0.0,
        0.9,
    );
    wheat_cluster(placer, "Hay", 1.0, 0.0, 0.2);
    build_fence_run(placer, "Fence", Vector3::new(5.0, 0.0, -4.0), 0.0, 1.0, 5);
    let bounds = PastureBounds {
        min_x: -2.0,
        max_x: 4.0,
        min_z: -5.0,
        max_z: 7.0,
        obstacles: vec![
            ObstacleDisc {
                x: -5.0,
                z: 0.0,
                radius_m: 5.2,
            },
            ObstacleDisc {
                x: 1.0,
                z: 0.0,
                radius_m: 2.4,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[AnimalSpecies::Pig, AnimalSpecies::Pig, AnimalSpecies::Sheep],
        bounds,
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::world::terrain::{penguin_pass_hut_landmark, penguin_pass_km0_village_landmark};

    #[test]
    fn km0_village_children_clear_the_road_corridor() {
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let field = Field::new(&raw, 1);
        let placed = place_landmarks(&course, 1, &requests_for_theme("alpine"), &field);
        let site = placed
            .iter()
            .find(|s| s.id == "village")
            .cloned()
            .or_else(|| penguin_pass_km0_village_landmark(&course, &field))
            .expect("km0 village");
        let checks = [
            ("house_l_front", -12.5_f32, -21.0_f32, 6.5_f32),
            ("house_r_front", 12.5, -21.0, 6.5),
            ("house_r_back", 12.5, 21.0, 6.5),
            ("church", 0.0, 32.0, 7.5),
            ("fountain", 0.0, 4.0, 2.5),
        ];
        for (name, lx, lz, radius) in checks {
            let (wx, wz) = child_world_xz(&site, lx, lz);
            assert!(
                child_clears_road(&field, wx, wz, radius),
                "{name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
                field.road_segment_distance(wx, wz)
            );
        }
        let hut = placed
            .iter()
            .find(|s| s.id == "hut")
            .cloned()
            .or_else(|| penguin_pass_hut_landmark(&course, &field))
            .expect("penguin pass hut");
        assert!(
            child_clears_road(&field, hut.x, hut.z, 2.62),
            "hut at ({:.1}, {:.1}) encroaches on road (dist={:.1} m)",
            hut.x,
            hut.z,
            field.road_segment_distance(hut.x, hut.z)
        );
    }

    #[test]
    fn urban_landmark_ids_use_snug_corridor_clearance() {
        assert_eq!(
            landmark_clearance_m("town_square", false),
            URBAN_CORRIDOR_CLEARANCE_M
        );
        assert_eq!(
            landmark_clearance_m("shop_row", false),
            URBAN_CORRIDOR_CLEARANCE_M
        );
        assert_eq!(
            landmark_clearance_m("watermill", false),
            URBAN_CORRIDOR_CLEARANCE_M
        );
        assert_eq!(
            landmark_clearance_m("village", false),
            ROAD_CORRIDOR_CLEARANCE_M
        );
        assert_eq!(
            landmark_clearance_m("bunting", true),
            ROAD_CORRIDOR_CLEARANCE_M
        );
    }

    #[test]
    fn theme_json_landmarks_merge_without_starving_themes() {
        let alpine = requests_for_theme("alpine");
        assert!(alpine.iter().any(|r| r.id == "village"));
        assert!(alpine.iter().any(|r| r.id == "animals"));
        assert!(alpine.iter().any(|r| r.id == "meadow"));
        // Disabled in alpine.json
        assert!(alpine.iter().all(|r| r.id != "camp" && r.id != "tower"));

        let farmland = requests_for_theme("farmland");
        let pasture = farmland
            .iter()
            .find(|r| r.id == "pasture")
            .expect("farmland pasture");
        assert!((pasture.road_m - 18.0).abs() < 0.01);
        assert!((pasture.footprint_m - 16.0).abs() < 0.01);

        // desert.json currently disables all entries, so fallback defaults keep it populated.
        let desert = requests_for_theme("desert");
        assert!(desert.len() >= 5);
        assert!(desert.iter().any(|r| r.id == "arch" && r.spans_road));
    }

    #[test]
    fn pinned_village_and_hut_suppress_penguin_pass_fallbacks() {
        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = format!(
            r#"{{
                "name": "Penguin Pass",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "landmarks": [
                    {{"id": "village", "distance_m": 45.0, "side": "left", "road_m": 42.0, "footprint_m": 42.0, "parallel_to_road": true}},
                    {{"id": "hut", "distance_m": 500.0, "side": "left", "road_m": 15.0, "footprint_m": 6.0}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        assert!(penguin_pass_km0_village_landmark(&course, &field).is_none());
        assert!(penguin_pass_hut_landmark(&course, &field).is_none());
    }

    fn abandoned_clearance_checks(id: &str, seed: u64) -> Vec<(&'static str, f32, f32, f32)> {
        match id {
            "abandoned_barn" => vec![
                ("barn", -1.0, 0.0, 7.75),
                ("fence0", 8.8, -2.5, 2.0),
                ("fence1", 12.8, -2.5, 2.0),
                ("fence2", 16.8, -2.5, 2.0),
                ("dead_tree", 9.5, -3.5, 2.78),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_house" => vec![
                ("house", 0.0, 0.0, 6.36),
                ("well", -6.8, -2.0, 1.88),
                ("wall0", 9.8, -3.0, 3.04),
                ("wall1", 15.8, -3.0, 3.04),
                ("dead_tree", -8.0, 2.5, 2.42),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_wooden_house" => vec![
                ("cabin", -2.0, 0.0, 6.24),
                ("shed", 7.5, 2.5, 3.96),
                ("well", 3.8, -2.5, 1.88),
                ("fence0", -14.5, -2.5, 2.0),
                ("fence1", -10.5, -2.5, 2.0),
                ("fence2", -6.5, -2.5, 2.0),
                ("bush_a", 4.0, 6.0, 1.11),
                ("bush_b", -6.5, 5.0, 1.11),
            ],
            "abandoned_shed" => vec![
                ("shed", 0.0, 0.0, 3.96),
                ("fence0", 6.2, -1.0, 2.0),
                ("fence1", 10.2, -1.0, 2.0),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_farmstead" => {
                let house_r = if seed.is_multiple_of(2) { 6.36 } else { 6.24 };
                vec![
                    ("barn", -7.5, 2.0, 7.75),
                    ("house", 7.5, 1.5, house_r),
                    ("shed", 0.5, 9.5, 3.96),
                    ("well", 0.2, 0.5, 1.88),
                    ("wall0", -16.5, -2.5, 3.04),
                    ("wall1", -10.5, -2.5, 3.04),
                    ("fence0", 14.5, -2.0, 2.0),
                    ("fence1", 18.5, -2.0, 2.0),
                    ("dead_tree", 11.0, -4.0, 2.78),
                    ("bush_a", 5.5, 4.5, 1.01),
                    ("bush_b", -4.5, 5.5, 1.11),
                ]
            }
            _ => vec![],
        }
    }

    #[test]
    fn lonely_road_abandoned_landmarks_clear_the_road_corridor() {
        let course = Course::lonely_road();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let field = Field::new(&raw, 1);
        let placed = place_landmarks(&course, 1, &[], &field);
        let pinned_abandoned = course
            .landmarks()
            .iter()
            .filter(|pin| pin.id.starts_with("abandoned_"))
            .count();
        assert!(
            pinned_abandoned > 0,
            "lonely road should pin abandoned landmarks"
        );
        let abandoned: Vec<_> = placed
            .iter()
            .filter(|s| s.id.starts_with("abandoned_"))
            .collect();
        assert_eq!(
            abandoned.len(),
            pinned_abandoned,
            "every pinned abandoned landmark should place"
        );
        for site in abandoned {
            let seed = site_seed(site);
            let checks = abandoned_clearance_checks(&site.id, seed);
            assert!(
                !checks.is_empty(),
                "missing clearance checks for {}",
                site.id
            );
            for (name, lx, lz, radius) in checks {
                let (wx, wz) = child_world_xz(site, lx, lz);
                assert!(
                    child_clears_road(&field, wx, wz, radius),
                    "{} {name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
                    site.id,
                    field.road_segment_distance(wx, wz)
                );
            }
        }
    }

    #[test]
    fn world_to_site_local_xz_round_trips_child_world_xz() {
        let site = PlacedLandmark {
            id: "shop_row".to_owned(),
            x: 120.5,
            z: -42.25,
            ground_y: 12.0,
            yaw: 1.13,
            distance_m: 300.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 11.0,
            reveal_x: 100.0,
            reveal_z: -20.0,
            reveal_m: 260.0,
        };
        let (wx, wz) = child_world_xz(&site, -9.5, 4.2);
        let (lx, lz) = world_to_site_local_xz(&site, wx, wz);
        assert!((lx - (-9.5)).abs() < 1.0e-4, "lx={lx}");
        assert!((lz - 4.2).abs() < 1.0e-4, "lz={lz}");
    }

    #[test]
    fn nearest_river_bank_and_connecting_road_work_on_river_course() {
        use pp_course::{CourseRiver, RiverPoint};
        let raw: Vec<[f32; 3]> = (0..=40)
            .map(|i| [0.0_f32, 0.0, -(i as f32) * 4.0])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.set_rivers(vec![CourseRiver {
            id: "brook".to_owned(),
            width_m: 12.0,
            depth_m: 2.0,
            points: vec![
                RiverPoint {
                    x: 24.0,
                    z: 0.0,
                    water_y: -1.5,
                },
                RiverPoint {
                    x: 24.0,
                    z: -160.0,
                    water_y: -2.5,
                },
            ],
        }]);

        let bank = nearest_river_bank(&field, 14.0, -80.0, 60.0).expect("river bank");
        assert!((bank.center_x - 24.0).abs() < 1.0e-3);
        assert!((bank.center_z - (-80.0)).abs() < 1.0e-3);
        assert!((bank.water_y - (-2.0)).abs() < 1.0e-3);
        assert!(
            bank.to_site_x < -0.99,
            "normal should point toward site (-X)"
        );

        let site = PlacedLandmark {
            id: "river_dock".to_owned(),
            x: 14.0,
            z: -80.0,
            ground_y: 0.0,
            yaw: std::f32::consts::FRAC_PI_2,
            distance_m: 80.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 10.0,
            reveal_x: 0.0,
            reveal_z: -50.0,
            reveal_m: 50.0,
        };
        let edge = road_edge_local_from(&field, &site, Vector3::ZERO, None).expect("road edge");
        let (edge_wx, edge_wz) = child_world_xz(&site, edge.x, edge.z);
        let edge_dist = field.road_segment_distance(edge_wx, edge_wz);
        assert!(
            (edge_dist - CONNECTING_ROAD_EDGE_DIST_M).abs() < 0.1,
            "road edge dist={edge_dist:.3}"
        );
        let samples = connecting_road_samples(&field, None, &site, edge, Vector3::ZERO);
        assert!(samples.len() >= 6, "expected dense gravel lane samples");
    }

    #[test]
    fn connecting_road_starts_at_main_road_edge_hugs_ground_and_stops_before_river() {
        use pp_course::{CourseRiver, RiverPoint};

        // Straight road along +X at z = 0, road ribbon elevation y = 10.08 m.
        let mut raw = Vec::new();
        let mut x = -60.0_f32;
        while x <= 180.0 {
            raw.push([x, 10.08, 0.0]);
            x += 2.0;
        }
        let mut field = Field::new(&raw, 3);
        field.use_relief_reach(pp_view::theme::Theme::builtin().relief.clone(), 3, 256.0);
        // Authored river behind the shop block at z = 25, width 10 -> edge z = 20.
        field.set_rivers(vec![CourseRiver {
            id: "back_creek".to_owned(),
            width_m: 10.0,
            depth_m: 3.0,
            points: vec![
                RiverPoint {
                    x: 40.0,
                    z: 25.0,
                    water_y: 8.0,
                },
                RiverPoint {
                    x: 120.0,
                    z: 25.0,
                    water_y: 8.0,
                },
            ],
        }]);

        // Streetfront shop_row on right (+Z) side of road at road_m = 10.5, yaw = 0 (-Z faces road).
        let ground_y = field.height(60.0, 10.5);
        let site = PlacedLandmark {
            id: "shop_row".to_owned(),
            x: 60.0,
            z: 10.5,
            ground_y,
            yaw: 0.0,
            distance_m: 120.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 20.0,
            reveal_x: 30.0,
            reveal_z: 0.0,
            reveal_m: 90.0,
        };

        let start = road_edge_local_from(
            &field,
            &site,
            Vector3::new(23.5, 0.0, 0.0),
            Some((0.0, -1.0)),
        )
        .expect("alley road edge");
        let (start_wx, start_wz) = child_world_xz(&site, start.x, start.z);
        assert!(
            (field.road_segment_distance(start_wx, start_wz) - CONNECTING_ROAD_EDGE_DIST_M).abs()
                < 0.1,
            "side-alley should start flush at main road edge (~2.2 m)"
        );

        let samples =
            connecting_road_samples(&field, None, &site, start, Vector3::new(23.5, 0.0, 18.0));
        assert!(samples.len() >= 10, "expected dense alley samples");
        for sample in &samples {
            let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
            let expect_y = connecting_road_surface_y(&field, None, wx, wz) - site.ground_y;
            assert!(
                (sample.position.y - expect_y).abs() < 1.0e-4,
                "sample y {:.4} != connecting_road_surface_y {:.4}",
                sample.position.y,
                expect_y
            );
            let (main_dist, main_bed_y) = field.road(wx, wz);
            if main_dist <= 2.48 {
                let local_main_deck_y = main_bed_y + pp_view::relief::ROAD_BED_CLEARANCE_M;
                assert!(
                    sample.position.y + site.ground_y <= local_main_deck_y - 0.045,
                    "sample inside main road at dist={main_dist:.2} must sit >= 4.5 cm below main deck"
                );
            } else if main_dist >= CONNECTING_ROAD_EMERGE_END_M {
                let expect_terrain_y = field.height(wx, wz) + CONNECTING_ROAD_TERRAIN_LIFT_M;
                assert!(
                    ((sample.position.y + site.ground_y) - expect_terrain_y).abs() < 1.0e-4,
                    "sample past shoulder should hug field.height + 0.04"
                );
            }
            assert!(
                !field.is_in_river(wx, wz, CONNECTING_ROAD_RIVER_MARGIN_M),
                "alley sample at ({wx:.2}, {wz:.2}) entered authored river"
            );
        }

        let ribbon = connecting_road_ribbon_data(&field, None, &site, &samples, 4.0);
        assert!(!ribbon.positions.is_empty(), "expected road ribbon mesh");

        // Rural site past the 24 m exact-segment threshold (e.g. village / farmhouse at 42 m)
        // must still resolve its gradient toward the main road edge cleanly.
        let rural = PlacedLandmark {
            id: "farmhouse".to_owned(),
            x: 60.0,
            z: -42.0,
            ground_y: field.height(60.0, -42.0),
            yaw: std::f32::consts::PI,
            distance_m: 120.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 16.0,
            reveal_x: 30.0,
            reveal_z: 0.0,
            reveal_m: 90.0,
        };
        let rural_edge =
            road_edge_local_from(&field, &rural, Vector3::ZERO, None).expect("rural road edge");
        let (rwx, rwz) = child_world_xz(&rural, rural_edge.x, rural_edge.z);
        assert!(
            (field.road_segment_distance(rwx, rwz) - CONNECTING_ROAD_EDGE_DIST_M).abs() < 0.1,
            "rural driveway should start at main road edge (~2.2 m)"
        );
    }

    #[test]
    fn connecting_road_tucks_under_main_road_deck_on_steep_grade_and_oblique_angle() {
        // Steep 10% climbing road along +X at z = 0, ribbon elevation y = 10.08 + 0.10 * x.
        let mut raw = Vec::new();
        let mut x = -60.0_f32;
        while x <= 180.0 {
            raw.push([x, 10.08 + 0.10 * x, 0.0]);
            x += 1.0;
        }
        let mut field = Field::new(&raw, 7);
        field.use_relief_reach(pp_view::theme::Theme::builtin().relief.clone(), 7, 256.0);
        // Raised terrace pad right beside the road so terrain rises steeply past 4.2 m.
        let pad_base = field.height(60.0, 12.0);
        field.set_pads(vec![(60.0, 12.0, 14.0, pad_base + 1.2)]);

        let site = PlacedLandmark {
            id: "farmhouse".to_owned(),
            x: 60.0,
            z: 14.0,
            ground_y: field.height(60.0, 14.0),
            yaw: 0.0,
            distance_m: 120.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 16.0,
            reveal_x: 30.0,
            reveal_z: 0.0,
            reveal_m: 90.0,
        };

        // Oblique 45° driveway starting right inside the paved road edge (z = 1.8 m, main_dist = 1.8 m)
        // and climbing out across the outer shoulder onto the raised pad.
        let start_local = Vector3::new(-4.0, 0.0, -12.2); // world (56.0, 1.8)
        let end_local = Vector3::new(6.0, 0.0, -2.2); // world (66.0, 11.8)
        let samples = connecting_road_samples(&field, None, &site, start_local, end_local);
        assert!(samples.len() >= 10, "expected dense junction samples");

        let mut saw_tucked_sample = false;
        let mut saw_emerged_sample = false;
        for sample in &samples {
            let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
            let wy = sample.position.y + site.ground_y;
            let (main_dist, main_bed_y) = field.road(wx, wz);
            let local_main_deck_y = main_bed_y + pp_view::relief::ROAD_BED_CLEARANCE_M;
            if main_dist <= 2.48 {
                saw_tucked_sample = true;
                assert!(
                    wy <= local_main_deck_y - 0.045,
                    "sample at ({wx:.2}, {wz:.2}) dist={main_dist:.2} must sit >= 4.5 cm under main deck ({wy:.4} vs {local_main_deck_y:.4})"
                );
            } else if main_dist >= CONNECTING_ROAD_EMERGE_END_M {
                saw_emerged_sample = true;
                let expect_y = field.height(wx, wz) + CONNECTING_ROAD_TERRAIN_LIFT_M;
                assert!(
                    (wy - expect_y).abs() < 1.0e-4,
                    "emerged sample at dist={main_dist:.2} should sit at ground+0.04 ({wy:.4} vs {expect_y:.4})"
                );
            }
        }
        assert!(
            saw_tucked_sample,
            "expected samples inside main_dist <= 2.48 m"
        );
        assert!(saw_emerged_sample, "expected samples outside 4.40 m");

        // Every vertex across all 6 cross-section columns of the 4.2 m ribbon — including
        // downhill and oblique outer edges — must stay strictly under the local main-road deck.
        let ribbon = connecting_road_ribbon_data(&field, None, &site, &samples, 4.2);
        assert!(!ribbon.positions.is_empty());
        let mut checked_inner_verts = 0usize;
        for pos in &ribbon.positions {
            let (wx, wz) = child_world_xz(&site, pos[0], pos[2]);
            let wy = pos[1] + site.ground_y;
            let (main_dist, main_bed_y) = field.road(wx, wz);
            if main_dist <= 2.48 {
                checked_inner_verts += 1;
                let local_main_deck_y = main_bed_y + pp_view::relief::ROAD_BED_CLEARANCE_M;
                assert!(
                    wy <= local_main_deck_y - 0.045,
                    "ribbon vertex at ({wx:.2}, {wz:.2}) dist={main_dist:.2} must sit >= 4.5 cm below main deck ({wy:.4} vs {local_main_deck_y:.4})"
                );
            }
        }
        assert!(
            checked_inner_verts > 0,
            "expected ribbon vertices inside main_dist <= 2.48 m"
        );
    }

    #[test]
    fn connecting_road_clears_banked_inside_curve_asphalt_on_penguin_pass() {
        let course = Course::penguin_pass();
        let samples = crate::world::terrain::sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position.x, s.position.y, s.position.z])
            .collect();
        let field = crate::world::terrain::closed_course_field(&course, &raw, &Theme::builtin());

        // Find a strongly banked left-hand curve on Penguin Pass and place a driveway on its inside.
        let mut best_d = 864.0_f64;
        let mut best_bank = 0.0_f32;
        let mut d = 100.0_f64;
        while d < 3000.0 {
            let b = crate::world::bake::smoothed_road_bank_rad(&course, d);
            if b.abs() > best_bank {
                best_bank = b.abs();
                best_d = d;
            }
            d += 20.0;
        }
        assert!(
            best_bank > 0.04,
            "expected strongly banked curve on Penguin Pass"
        );
        let bank = crate::world::bake::smoothed_road_bank_rad(&course, best_d);
        let center = course.position_at(best_d);
        let tan = course.tangent_at(best_d);
        let h = tan[0].hypot(tan[2]).max(1.0e-5);
        let (rx, rz) = (-tan[2] / h, tan[0] / h);
        // Inside of curve: where `-lateral * sin(bank) < 0` => `lateral` has the same sign as `bank`.
        let inside_sign = if bank >= 0.0 { 1.0_f32 } else { -1.0_f32 };
        let site_x = center[0] + rx * inside_sign * 14.0;
        let site_z = center[2] + rz * inside_sign * 14.0;
        let site = PlacedLandmark {
            id: "farmhouse".to_owned(),
            x: site_x,
            z: site_z,
            ground_y: field.height(site_x, site_z),
            yaw: 0.0,
            distance_m: best_d,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 14.0,
            reveal_x: center[0],
            reveal_z: center[2],
            reveal_m: 90.0,
        };
        // Drive from inside the lowered inner asphalt edge (1.8 m from centreline) out to the site.
        let start_local = Vector3::new(-rx * inside_sign * 12.2, 0.0, -rz * inside_sign * 12.2);
        let end_local = Vector3::ZERO;
        let conn = connecting_road_samples(&field, Some(&course), &site, start_local, end_local);
        assert!(conn.len() >= 8);
        let ribbon = connecting_road_ribbon_data(&field, Some(&course), &site, &conn, 4.0);
        let mut checked = 0_usize;
        for pos in &ribbon.positions {
            let (wx, wz) = child_world_xz(&site, pos[0], pos[2]);
            let wy = pos[1] + site.ground_y;
            let (main_dist, exact_banked_y, has_bank) =
                crate::world::bake::main_road_deck_y_at(Some(&course), &field, wx, wz);
            if main_dist <= 2.55 {
                assert!(has_bank, "closed_course_field must carry exact bank data");
                checked += 1;
                assert!(
                    wy <= exact_banked_y - 0.06,
                    "connecting road vertex at main_dist={main_dist:.2}m must sit >= 6 cm under banked inside asphalt ({wy:.4} vs {exact_banked_y:.4})"
                );
            }
        }
        assert!(checked > 0, "expected vertices inside main_dist <= 2.55 m");
    }

    #[test]
    fn connecting_road_and_auto_landmarks_stay_clear_of_branch_roads() {
        let radius = 260.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = format!(
            r#"{{
                "name": "Branch Clearance Circuit",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "branch_roads": [
                    {{
                        "at_m": 220.0,
                        "side": "left",
                        "angle_deg": 75.0,
                        "length_m": 65.0,
                        "width_m": 5.0,
                        "surface": "gravel",
                        "grade_pct": 0.0,
                        "closed_gate": false
                    }},
                    {{
                        "at_m": 780.0,
                        "side": "right",
                        "angle_deg": 65.0,
                        "length_m": 70.0,
                        "width_m": 5.4,
                        "surface": "smooth",
                        "grade_pct": 1.0,
                        "closed_gate": true
                    }}
                ],
                "landmarks": [
                    {{"id": "hay_barn", "distance_m": 500.0, "side": "right", "road_m": 20.0, "footprint_m": 12.0}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let mut field = Field::new(&raw, 4);
        field.use_relief_reach(pp_view::theme::Theme::builtin().relief.clone(), 4, 128.0);
        field.set_branch_roads(&course);
        assert_eq!(field.branch_roads().len(), 2);

        // 1. Connecting road polyline crossing a branch road stops cleanly before < 3.5 m.
        let spur = &field.branch_roads()[0];
        let mid = spur.sample_at(24.0);
        let [rx, rz] = mid.right_xz;
        let site = PlacedLandmark {
            id: "farmhouse".to_owned(),
            x: mid.position[0] - rx * 18.0,
            z: mid.position[2] - rz * 18.0,
            ground_y: field.height(mid.position[0] - rx * 18.0, mid.position[2] - rz * 18.0),
            yaw: 0.0,
            distance_m: 220.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 16.0,
            reveal_x: 0.0,
            reveal_z: 0.0,
            reveal_m: 180.0,
        };
        let end_local = Vector3::new(rx * 36.0, 0.0, rz * 36.0);
        let clipped =
            connecting_road_samples(&field, Some(&course), &site, Vector3::ZERO, end_local);
        assert!(
            clipped.len() >= 2,
            "expected connecting road to run up to branch clearance margin"
        );
        for sample in &clipped {
            let (wx, wz) = child_world_xz(&site, sample.position.x, sample.position.z);
            let branch_dist = field.branch_road_distance(wx, wz);
            assert!(
                branch_dist >= CONNECTING_ROAD_BRANCH_MARGIN_M,
                "connecting road sample at ({wx:.2}, {wz:.2}) encroached on branch road (dist={branch_dist:.2} m)"
            );
        }
        // Individual props and paving slabs also reject points on the branch road.
        assert!(!child_clears_road(
            &field,
            mid.position[0],
            mid.position[2],
            1.5
        ));
        assert!(!paving_prop_allowed(
            &field,
            mid.position[0],
            mid.position[2]
        ));

        // 2. Auto-placed pastures/herds/landmarks stay >= footprint_m * 0.5 + 8.0 m away from branch roads.
        let placed = plan_landmarks_for_field(&course, 4, &requests_for_theme("farmland"), &field);
        assert!(
            placed.iter().any(|s| s.id == "hay_barn"),
            "pinned landmark should remain"
        );
        for site in &placed {
            if site.id == "hay_barn" || is_spanning_landmark_id(&site.id) {
                continue;
            }
            let min_clear = site.footprint_m * 0.5 + AUTO_LANDMARK_BRANCH_CLEARANCE_M;
            let dist = field.branch_road_distance(site.x, site.z);
            assert!(
                dist >= min_clear,
                "auto-placed '{}' at ({:.1}, {:.1}) too close to branch road ({dist:.2} m < {min_clear:.2} m)",
                site.id,
                site.x,
                site.z
            );
        }
    }

    #[test]
    fn town_sidewalk_and_plaza_slabs_align_flush_with_curb_and_skip_rivers() {
        use pp_course::{CourseRiver, RiverPoint};

        let mut raw = Vec::new();
        let mut x = -60.0_f32;
        while x <= 180.0 {
            raw.push([x, 10.08, 0.0]);
            x += 2.0;
        }
        let mut field = Field::new(&raw, 3);
        field.use_relief_reach(pp_view::theme::Theme::builtin().relief.clone(), 3, 256.0);
        field.set_rivers(vec![CourseRiver {
            id: "town_brook".to_owned(),
            width_m: 10.0,
            depth_m: 3.0,
            points: vec![
                RiverPoint {
                    x: 40.0,
                    z: 28.0,
                    water_y: 8.0,
                },
                RiverPoint {
                    x: 120.0,
                    z: 28.0,
                    water_y: 8.0,
                },
            ],
        }]);

        let shop_site = PlacedLandmark {
            id: "shop_row".to_owned(),
            x: 60.0,
            z: 10.5,
            ground_y: field.height(60.0, 10.5),
            yaw: 0.0,
            distance_m: 120.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 20.0,
            reveal_x: 30.0,
            reveal_z: 0.0,
            reveal_m: 90.0,
        };
        let curb_z = sidewalk_curb_local_z(&field, &shop_site).expect("shop_row curb_z");
        assert!(
            (curb_z - (-6.95)).abs() < 0.05,
            "expected curb_z ≈ -6.95 for road_m=10.5, got {curb_z:.3}"
        );
        // Sidewalk slab at local_z = curb_z + 2.75 puts front curb (-2.80 m) at road_dist ≈ 3.50 m
        // and slab centre cleanly outside the ±3.5 m carriageway.
        for lx in [-19.0_f32, -9.5, 0.0, 9.5, 19.0] {
            let (wx, wz) = child_world_xz(&shop_site, lx, curb_z + 2.75);
            assert!(
                paving_prop_allowed(&field, wx, wz),
                "sidewalk slab at lx={lx} should be allowed"
            );
            let (curb_wx, curb_wz) = child_world_xz(&shop_site, lx, curb_z + 2.75 - 2.80);
            let curb_dist = field.road_segment_distance(curb_wx, curb_wz);
            assert!(
                (curb_dist - 3.50).abs() < 0.08,
                "front curb at lx={lx} should sit at road_dist ≈ 3.50 m, got {curb_dist:.3}"
            );
        }
        // Paving slab centre on the road carriageway or inside a river must be rejected.
        assert!(!paving_prop_allowed(&field, 60.0, 2.0));
        assert!(!paving_prop_allowed(&field, 60.0, 28.0));
    }

    #[test]
    fn water_table_rejects_terrestrial_props_and_allows_aquatic_waterline_props() {
        let raw: Vec<[f32; 3]> = (0..=40)
            .map(|i| [0.0_f32, 10.08, -(i as f32) * 4.0])
            .collect();
        let mut field = Field::new(&raw, 0);

        // Without a flat water table, every landmark prop is allowed at any elevation.
        assert!(!is_below_water_table(
            &field,
            -10.0,
            WATER_TABLE_LANDMARK_DRY_MARGIN_M
        ));
        assert!(landmark_prop_water_allowed(&field, "pp_willow_1", -10.0));
        assert!(landmark_prop_water_allowed(&field, "pp_fence", -10.0));

        let wy = -2.4_f32;
        field.set_water_table_y(Some(wy));
        let boundary = wy + WATER_TABLE_LANDMARK_DRY_MARGIN_M;

        assert!(is_below_water_table(
            &field,
            wy,
            WATER_TABLE_LANDMARK_DRY_MARGIN_M
        ));
        assert!(is_below_water_table(
            &field,
            boundary,
            WATER_TABLE_LANDMARK_DRY_MARGIN_M
        ));
        assert!(!is_below_water_table(
            &field,
            boundary + 0.05,
            WATER_TABLE_LANDMARK_DRY_MARGIN_M
        ));

        // Non-aquatic terrestrial props must not spawn at or below water_table_y + 0.45 m.
        for id in [
            "pp_willow_1",
            "pp_willow_2",
            "pp_broadleaf_1",
            "pp_fence",
            "pp_house_1",
            "pp_bench_planter",
        ] {
            assert!(
                !landmark_prop_water_allowed(&field, id, wy - 0.50),
                "{id} should be rejected underwater"
            );
            assert!(
                !landmark_prop_water_allowed(&field, id, wy),
                "{id} should be rejected at waterline"
            );
            assert!(
                !landmark_prop_water_allowed(&field, id, boundary),
                "{id} should be rejected at water_table_y + 0.45 m"
            );
            assert!(
                landmark_prop_water_allowed(&field, id, boundary + 0.05),
                "{id} should be allowed above water_table_y + 0.45 m"
            );
        }

        // Reeds grow along the shallow waterline band [wy - 0.35, wy + 0.55].
        assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy - 0.35));
        assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy));
        assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy + 0.30));
        assert!(landmark_prop_water_allowed(&field, "pp_reeds", wy + 0.55));
        assert!(!landmark_prop_water_allowed(&field, "pp_reeds", wy - 0.80));
        assert!(!landmark_prop_water_allowed(&field, "pp_reeds", wy + 1.20));

        // Docks, watermills, and quay walls remain allowed at the waterline.
        for aquatic_id in ["pp_dock_boat", "pp_watermill", "pp_quay_wall"] {
            assert!(is_aquatic_landmark_prop(aquatic_id));
            assert!(
                landmark_prop_water_allowed(&field, aquatic_id, wy),
                "{aquatic_id} should remain allowed at waterline"
            );
            assert!(
                landmark_prop_water_allowed(&field, aquatic_id, wy - 0.25),
                "{aquatic_id} should remain allowed slightly below waterline"
            );
        }
    }

    #[test]
    fn willow_grove_nudges_onto_dry_shoreline_and_auto_sites_skip_wet_ground() {
        use pp_course::{CourseRiver, RiverPoint};

        let raw: Vec<[f32; 3]> = (0..=40)
            .map(|i| [0.0_f32, 10.08, -(i as f32) * 4.0])
            .collect();
        let mut field = Field::new(&raw, 0);
        let wy = -2.4_f32;
        field.set_water_table_y(Some(wy));
        // River channel along x = -24 (water edges x = -32..-16), dry bank rising toward road x = 0.
        field.set_rivers(vec![CourseRiver {
            id: "valley_river".to_owned(),
            width_m: 16.0,
            depth_m: 3.0,
            points: vec![
                RiverPoint {
                    x: -24.0,
                    z: 0.0,
                    water_y: wy,
                },
                RiverPoint {
                    x: -24.0,
                    z: -160.0,
                    water_y: wy,
                },
            ],
        }]);

        // Willow site pinned at x = -18 (submerged inside the river bank), yaw = -PI/2 so
        // local -Z points toward the road (+X).
        let site = PlacedLandmark {
            id: "willow_grove".to_owned(),
            x: -18.0,
            z: -80.0,
            ground_y: field.height(-18.0, -80.0),
            yaw: -std::f32::consts::FRAC_PI_2,
            distance_m: 80.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 14.0,
            reveal_x: 0.0,
            reveal_z: -50.0,
            reveal_m: 50.0,
        };
        assert!(
            is_below_water_table(&field, site.ground_y, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
            "nominal willow site should start submerged (ground_y={:.2})",
            site.ground_y
        );

        let nudged = find_dry_willow_local(
            &field,
            &site,
            (0.0, 0.0),
            ROAD_CORRIDOR_CLEARANCE_M,
            3.0,
            &[],
        )
        .expect("willow should nudge onto nearby dry bank");
        let (wx, wz) = child_world_xz(&site, nudged.0, nudged.1);
        let gy = field.height(wx, wz);
        assert!(
            !is_below_water_table(&field, gy, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
            "nudged willow must sit strictly above water_table_y + 0.45 m (gy={gy:.2})"
        );
        assert!(
            child_clears_road_with(&field, wx, wz, ROAD_CORRIDOR_CLEARANCE_M, 3.0),
            "nudged willow must still clear the road corridor"
        );
        assert!(
            !field.is_in_river(wx, wz, 0.5),
            "nudged willow must sit outside the river channel"
        );

        // Auto-placed countryside sites reject both river centres and narrow banks whose
        // footprint probes dip into the river/water table, while allowing dry hillside sites.
        assert!(!auto_landmark_site_dry(&field, -24.0, -80.0, 15.0));
        assert!(!auto_landmark_site_dry(&field, -12.0, -80.0, 15.0));
        assert!(auto_landmark_site_dry(&field, 24.0, -80.0, 15.0));

        // When the entire terrain sits below the water table, willows skip cleanly and
        // auto-placed countryside landmarks are skipped while pinned landmarks remain.
        field.set_water_table_y(Some(50.0));
        assert!(
            find_dry_willow_local(
                &field,
                &site,
                (0.0, 0.0),
                ROAD_CORRIDOR_CLEARANCE_M,
                3.0,
                &[],
            )
            .is_none(),
            "completely submerged willow should skip instead of spawning underwater"
        );
        assert!(!auto_landmark_site_dry(&field, 24.0, -80.0, 15.0));

        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = format!(
            r#"{{
                "name": "Flooded Valley",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "landmarks": [
                    {{"id": "river_dock", "distance_m": 120.0, "side": "left", "road_m": 16.0, "footprint_m": 12.0}},
                    {{"id": "watermill", "distance_m": 320.0, "side": "right", "road_m": 16.0, "footprint_m": 14.0}},
                    {{"id": "willow_grove", "distance_m": 520.0, "side": "left", "road_m": 16.0, "footprint_m": 14.0}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("course");
        let mut loop_raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            loop_raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let mut flooded_field = Field::new(&loop_raw, 1);
        flooded_field.set_water_table_y(Some(50.0));
        let placed =
            plan_landmarks_for_field(&course, 1, &requests_for_theme("alpine"), &flooded_field);
        assert!(
            placed.iter().any(|s| s.id == "river_dock"),
            "pinned river_dock should remain"
        );
        assert!(
            placed.iter().any(|s| s.id == "watermill"),
            "pinned watermill should remain"
        );
        assert!(
            placed.iter().any(|s| s.id == "willow_grove"),
            "pinned willow_grove should remain"
        );
        assert!(
            placed
                .iter()
                .all(|s| matches!(s.id.as_str(), "river_dock" | "watermill" | "willow_grove")),
            "no auto-placed countryside landmarks should spawn below the water table, got: {:?}",
            placed.iter().map(|s| s.id.as_str()).collect::<Vec<_>>()
        );
    }

    #[test]
    fn river_dock_snaps_to_water_table_shoreline_when_no_river_is_nearby() {
        use pp_course::{CourseRiver, RiverPoint};

        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let wy = -2.4_f32;
        let json = format!(
            r#"{{
                "name": "Lake Towpath",
                "water_table_y": {wy},
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "zones": [
                    {{"id": "towpath", "start_m": 0.0, "end_m": {lap_m}, "enclosure": "open-left", "cut_side": "right"}}
                ],
                "landmarks": [
                    {{"id": "river_dock", "distance_m": 200.0, "side": "left", "road_m": 18.0, "footprint_m": 12.0}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("course");
        let mut loop_raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            loop_raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let mut field = Field::new(&loop_raw, 0);
        field.set_course_zones(&course);
        field.use_relief_reach(pp_view::theme::Theme::builtin().relief.clone(), 0, 128.0);
        field.set_water_table_y(course.water_table_y());

        let placed = plan_landmarks_for_field(&course, 0, &requests_for_theme("alpine"), &field);
        let site = placed
            .iter()
            .find(|s| s.id == "river_dock")
            .expect("pinned river_dock");

        // A river polyline more than 40 m away must not hijack the open-lake dock.
        field.set_rivers(vec![CourseRiver {
            id: "far_bridge_river".to_owned(),
            width_m: 14.0,
            depth_m: 2.5,
            points: vec![
                RiverPoint {
                    x: site.x + 120.0,
                    z: site.z - 20.0,
                    water_y: wy,
                },
                RiverPoint {
                    x: site.x + 120.0,
                    z: site.z + 20.0,
                    water_y: wy,
                },
            ],
        }]);
        assert!(
            nearest_river_bank(&field, site.x, site.z, RIVER_DOCK_MAX_RIVER_DIST_M).is_none(),
            "river > 40 m away should fall through to water-table shoreline snapping"
        );

        let shore = water_table_shoreline(&field, site).expect("open water-table shoreline");
        assert!((shore.water_y - wy).abs() < 1.0e-5);
        let shore_ground_y = field.height(shore.shore_x, shore.shore_z);
        assert!(
            (shore_ground_y - wy).abs() < 0.15,
            "dock should snap to water_table_y={wy:.2}, got ground_y={shore_ground_y:.3}"
        );
        let shore_road_dist = field.road_segment_distance(shore.shore_x, shore.shore_z);
        assert!(
            (WATER_TABLE_SHORE_START_M..=WATER_TABLE_SHORE_END_M).contains(&shore_road_dist),
            "shoreline road_dist={shore_road_dist:.2} outside 8..=75 m probe band"
        );

        // `pp_dock_boat` juts waterward along glTF `-Z`: (-sin(yaw), -cos(yaw)) must point
        // straight along the site's outward side vector (sin(site.yaw), cos(site.yaw)).
        let (out_x, out_z) = site.yaw.sin_cos();
        let dock_fwd_x = -shore.dock_yaw.sin();
        let dock_fwd_z = -shore.dock_yaw.cos();
        let align = dock_fwd_x * out_x + dock_fwd_z * out_z;
        assert!(
            align > 0.999,
            "pp_dock_boat glTF -Z should point straight out over the lake (dot={align:.4})"
        );

        // Dry dock landing and gravel connecting spur stop cleanly above water_table_y + 0.25 m.
        let (lwx, lwz) = child_world_xz(site, 0.0, shore.landing_local_z);
        let landing_y = field.height(lwx, lwz);
        assert!(
            landing_y > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
            "dock landing must stay above wy + 0.25 m (landing_y={landing_y:.3})"
        );
        let landing_local = Vector3::new(0.0, 0.0, shore.landing_local_z);
        let start_local = road_edge_local_from(&field, site, landing_local, Some((0.0, -1.0)))
            .expect("road edge");
        let spur = connecting_road_samples(&field, Some(&course), site, start_local, landing_local);
        assert!(spur.len() >= 2, "expected gravel spur samples to dock");
        for sample in &spur {
            let (swx, swz) = child_world_xz(site, sample.position.x, sample.position.z);
            let sy = field.height(swx, swz);
            assert!(
                sy > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
                "gravel spur sample dipped into waterline (sy={sy:.3}, wy={wy:.2})"
            );
        }
        let clipped_spur = connecting_road_samples(
            &field,
            Some(&course),
            site,
            start_local,
            Vector3::new(0.0, 0.0, shore.shore_local_z + 10.0),
        );
        assert!(clipped_spur.len() >= 2);
        for sample in &clipped_spur {
            let (swx, swz) = child_world_xz(site, sample.position.x, sample.position.z);
            let sy = field.height(swx, swz);
            assert!(
                sy > wy + WATER_TABLE_DOCK_LANDING_MARGIN_M,
                "clipped spur should stop before wy + 0.25 m (sy={sy:.3})"
            );
        }

        // Flanking shoreline reed probes (+/-5..12 m) land inside the valid reed waterline band.
        for along_x in [-11.5_f32, -5.4, 5.6, 11.8] {
            let flank_lz = probe_water_table_crossing_local_z(
                &field,
                site,
                wy,
                along_x,
                shore.probe_start_local_z,
                shore.probe_end_local_z,
            )
            .expect("flank shoreline");
            let (rwx, rwz) = child_world_xz(site, along_x, flank_lz);
            assert!(
                landmark_prop_water_allowed(&field, "pp_reeds", field.height(rwx, rwz)),
                "flank reeds at along_x={along_x} should sit on the waterline"
            );
        }

        // A river polyline within 40 m still takes the existing `nearest_river_bank` path.
        field.set_rivers(vec![CourseRiver {
            id: "nearby_brook".to_owned(),
            width_m: 12.0,
            depth_m: 2.0,
            points: vec![
                RiverPoint {
                    x: site.x + out_x * 20.0 - out_z * 20.0,
                    z: site.z + out_z * 20.0 + out_x * 20.0,
                    water_y: wy,
                },
                RiverPoint {
                    x: site.x + out_x * 20.0 + out_z * 20.0,
                    z: site.z + out_z * 20.0 - out_x * 20.0,
                    water_y: wy,
                },
            ],
        }]);
        assert!(
            nearest_river_bank(&field, site.x, site.z, RIVER_DOCK_MAX_RIVER_DIST_M).is_some(),
            "river within 40 m must keep using nearest_river_bank"
        );

        // Without a flat water table, `water_table_shoreline` returns None.
        field.set_water_table_y(None);
        assert!(water_table_shoreline(&field, site).is_none());
    }

    #[test]
    fn desert_landmark_ids_are_all_recognized_and_classified() {
        const DESERT_IDS: [&str; 8] = [
            "adobe_row",
            "adobe_square",
            "mission_church",
            "sandstone_arch",
            "desert_watertower",
            "desert_windmill",
            "lookout_tower",
            "oasis_palms",
        ];
        for id in DESERT_IDS {
            assert!(
                LandmarkKind::from_id(id).is_some(),
                "desert landmark id '{id}' must resolve to a composer (not fallback)"
            );
        }
        assert_eq!(
            LandmarkKind::from_id("abandoned_well"),
            Some(LandmarkKind::AbandonedWell)
        );
        assert!(LandmarkKind::from_id("unknown_placeholder_id").is_none());

        // Spanning contract matches "arch" and "bunting".
        assert!(is_spanning_landmark_id("sandstone_arch"));
        assert!(is_spanning_landmark_id("bunting"));
        assert!(is_spanning_landmark_id("arch"));
        for non_span in [
            "adobe_row",
            "adobe_square",
            "mission_church",
            "desert_watertower",
            "desert_windmill",
            "lookout_tower",
            "oasis_palms",
        ] {
            assert!(
                !is_spanning_landmark_id(non_span),
                "'{non_span}' must not span the road"
            );
        }

        // Arroyo town streetfront IDs use snug urban corridor clearance; rural desert IDs keep 7.5 m.
        for urban_id in ["adobe_row", "adobe_square", "mission_church"] {
            assert_eq!(
                landmark_clearance_m(urban_id, false),
                URBAN_CORRIDOR_CLEARANCE_M,
                "'{urban_id}' should use urban corridor clearance"
            );
        }
        for rural_id in [
            "desert_watertower",
            "desert_windmill",
            "lookout_tower",
            "oasis_palms",
        ] {
            assert_eq!(
                landmark_clearance_m(rural_id, false),
                ROAD_CORRIDOR_CLEARANCE_M,
                "'{rural_id}' should use rural road corridor clearance"
            );
        }
        assert_eq!(
            landmark_clearance_m("sandstone_arch", true),
            ROAD_CORRIDOR_CLEARANCE_M
        );
    }

    #[test]
    fn sandstone_arch_centers_on_carriageway_and_aligns_perpendicular_to_road() {
        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let q = lap_m / 4.0;
        let arch_dist = q;
        let json = format!(
            r#"{{
                "name": "Redrock Arch Test",
                "theme": "desert",
                "water_table_y": -2.4,
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [
                    {{"type": "smooth", "length_m": {q}, "to_grade_pct": 3.0}},
                    {{"type": "smooth", "length_m": {q}, "to_grade_pct": 0.0}},
                    {{"type": "smooth", "length_m": {q}, "to_grade_pct": -3.0}},
                    {{"type": "smooth", "length_m": {q}, "to_grade_pct": 0.0}}
                ],
                "landmarks": [
                    {{"id": "sandstone_arch", "distance_m": {arch_dist}, "side": "span", "road_m": 0.0, "footprint_m": 18.0, "parallel_to_road": false}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("desert test course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let mut field = Field::new(&raw, 11);
        let theme = Theme::parse(theme_json_text("desert").expect("desert json"))
            .expect("parse desert theme");
        field.use_relief_reach(theme.relief.clone(), theme.seed, 128.0);
        field.set_water_table_y(course.water_table_y());

        let placed = prepare(&course, &mut field, &theme);
        let site = placed
            .iter()
            .find(|s| s.id == "sandstone_arch")
            .expect("pinned sandstone_arch should be prepared");

        let pos = course.position_at(site.distance_m);
        let tangent = course.tangent_at(site.distance_m);
        let tlen = tangent[0].hypot(tangent[2]);
        let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);

        // Zero lateral offset: centered directly on the road carriageway.
        assert!(
            (site.x - pos[0]).abs() < 1.0e-4,
            "site.x={} pos.x={}",
            site.x,
            pos[0]
        );
        assert!(
            (site.z - pos[2]).abs() < 1.0e-4,
            "site.z={} pos.z={}",
            site.z,
            pos[2]
        );
        assert!(
            field.road_segment_distance(site.x, site.z) < 0.05,
            "sandstone_arch must sit dead-center on carriageway"
        );

        // Seated at exact road centerline elevation (`road_y`) so -3.80 m bedrock pillars bury cleanly.
        assert!(
            pos[1] > 1.0,
            "test course should place arch at non-zero elevation, got {}",
            pos[1]
        );
        assert!(
            (site.ground_y - pos[1]).abs() < 1.0e-4,
            "site.ground_y={} should match road_y={}",
            site.ground_y,
            pos[1]
        );

        // Arch opening runs along glTF Z (local -Z aligns with road forward tangent),
        // and pillars on local +/-X stand perpendicular across the carriageway.
        let (sin_y, cos_y) = site.yaw.sin_cos();
        let forward_dot = (-sin_y) * tx + (-cos_y) * tz;
        let span_dot = cos_y * tx + (-sin_y) * tz;
        assert!(
            forward_dot > 0.999,
            "arch glTF -Z should align with road tangent (dot={forward_dot:.4})"
        );
        assert!(
            span_dot.abs() < 1.0e-4,
            "arch pillar axis (+/-X) must be perpendicular to road (dot={span_dot:.4})"
        );

        // Both piers at local_x = +/-6.0 m sit cleanly outside the carriageway on opposite sides.
        for side_x in [-6.0_f32, 6.0_f32] {
            let (px, pz) = child_world_xz(site, side_x, 0.0);
            let dist = field.road_segment_distance(px, pz);
            assert!(
                (dist - 6.0).abs() < 0.25,
                "pier at local_x={side_x} should sit ~6.0 m off centreline, got {dist:.2} m"
            );
        }

        // No terrain pad carved across the road; >= 18 m scatter-exclusion radius clears both piers.
        assert!(site.pad.is_none());
        assert!(site.footprint_m >= 18.0);
    }

    #[test]
    fn arroyo_town_sidewalks_and_oasis_palms_clear_road_and_stay_dry() {
        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let wy = -2.4_f32;
        let json = format!(
            r#"{{
                "name": "Arroyo Oasis Test",
                "theme": "desert",
                "water_table_y": {wy},
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "zones": [
                    {{"id": "arroyo-town", "start_m": 0.0, "end_m": 450.0, "enclosure": "village-lane", "cut_side": "none"}},
                    {{"id": "oasis-shore", "start_m": 450.0, "end_m": {lap_m}, "enclosure": "open-left", "cut_side": "right"}}
                ],
                "landmarks": [
                    {{"id": "adobe_row", "distance_m": 120.0, "side": "right", "road_m": 10.5, "footprint_m": 14.0, "parallel_to_road": false}},
                    {{"id": "adobe_square", "distance_m": 240.0, "side": "right", "road_m": 13.0, "footprint_m": 18.0, "parallel_to_road": false}},
                    {{"id": "mission_church", "distance_m": 360.0, "side": "right", "road_m": 13.5, "footprint_m": 18.0, "parallel_to_road": false}},
                    {{"id": "oasis_palms", "distance_m": 700.0, "side": "left", "road_m": 16.0, "footprint_m": 14.0, "parallel_to_road": true}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("arroyo oasis test course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let mut field = Field::new(&raw, 11);
        field.set_course_zones(&course);
        let theme = Theme::parse(theme_json_text("desert").expect("desert json"))
            .expect("parse desert theme");
        field.use_relief_reach(theme.relief.clone(), theme.seed, 128.0);
        field.set_water_table_y(course.water_table_y());

        let placed = prepare(&course, &mut field, &theme);

        // Arroyo adobe_row curb aligns flush at road_dist ~3.55 m and buildings clear urban corridor.
        let adobe_row = placed
            .iter()
            .find(|s| s.id == "adobe_row")
            .expect("adobe_row");
        let curb_z = sidewalk_curb_local_z(&field, adobe_row).expect("adobe_row curb_z");
        let (swx, swz) = child_world_xz(adobe_row, 0.0, curb_z + 2.75);
        assert!(paving_prop_allowed(&field, swx, swz));
        let (bwx, bwz) = child_world_xz(adobe_row, 0.0, curb_z + 7.4);
        assert!(
            child_clears_road_with(&field, bwx, bwz, URBAN_CORRIDOR_CLEARANCE_M, 6.0),
            "adobe_cantina should clear urban corridor"
        );

        // Mission church hero sanctuary clears urban corridor.
        let mission = placed
            .iter()
            .find(|s| s.id == "mission_church")
            .expect("mission_church");
        let (mwx, mwz) = child_world_xz(mission, 0.0, 4.0);
        assert!(
            child_clears_road_with(&field, mwx, mwz, URBAN_CORRIDOR_CLEARANCE_M, 7.4),
            "mission_belltower should clear urban corridor"
        );

        // Oasis palms (parallel_to_road: true) nudge strictly onto dry shore (> wy + 0.45 m)
        // and shoreline reed probes land inside the valid waterline band.
        let palms = placed
            .iter()
            .find(|s| s.id == "oasis_palms")
            .expect("oasis_palms");
        let mut placed_palms = Vec::new();
        for local in [(-1.5_f32, -10.0_f32), (1.2, -4.2), (-2.0, 1.4)] {
            let dry = find_dry_willow_local(
                &field,
                palms,
                local,
                ROAD_CORRIDOR_CLEARANCE_M,
                3.5,
                &placed_palms,
            )
            .expect("oasis palm should resolve to dry shoreline");
            placed_palms.push(dry);
            let (pwx, pwz) = child_world_xz(palms, dry.0, dry.1);
            let py = field.height(pwx, pwz);
            assert!(
                !is_below_water_table(&field, py, WATER_TABLE_LANDMARK_DRY_MARGIN_M),
                "oasis palm must sit strictly above water_table_y + 0.45 m (py={py:.2}, wy={wy:.2})"
            );
            assert!(
                child_clears_road_with(&field, pwx, pwz, ROAD_CORRIDOR_CLEARANCE_M, 3.5),
                "oasis palm must clear road corridor"
            );
        }

        let reed_pts = oasis_shoreline_reed_locals(&field, palms, &[-12.0, -2.6, 2.4, 11.8]);
        assert!(
            !reed_pts.is_empty(),
            "oasis_palms should locate open water-table shoreline reed spots"
        );
        for (rlx, rlz) in reed_pts {
            let (rwx, rwz) = child_world_xz(palms, rlx, rlz);
            let ry = field.height(rwx, rwz);
            assert!(
                landmark_prop_water_allowed(&field, "pp_reeds", ry),
                "oasis shoreline reeds at ({rlx:.1}, {rlz:.1}) should sit on waterline (ry={ry:.2}, wy={wy:.2})"
            );
        }
    }

    #[test]
    fn alpine_landmark_ids_clearance_and_pad_radius_are_registered() {
        for (id, expected_kind, expected_clearance, expected_pad) in [
            (
                "alpine_resort_village",
                LandmarkKind::AlpineResortVillage,
                ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M,
                22.0,
            ),
            (
                "pass_summit",
                LandmarkKind::PassSummit,
                ROAD_CORRIDOR_CLEARANCE_M,
                14.0,
            ),
            (
                "gondola_terminal",
                LandmarkKind::GondolaTerminal,
                ROAD_CORRIDOR_CLEARANCE_M,
                12.0,
            ),
            (
                "alpine_chapel",
                LandmarkKind::AlpineChapel,
                ROAD_CORRIDOR_CLEARANCE_M,
                10.0,
            ),
            (
                "hay_barn",
                LandmarkKind::HayBarn,
                ROAD_CORRIDOR_CLEARANCE_M,
                10.0,
            ),
        ] {
            assert_eq!(
                LandmarkKind::from_id(id),
                Some(expected_kind),
                "expected LandmarkKind for '{id}'"
            );
            assert!(
                !is_spanning_landmark_id(id),
                "'{id}' must not span across the carriageway"
            );
            let clearance = landmark_clearance_m(id, false);
            assert_eq!(clearance, expected_clearance);
            assert!(
                clearance >= 5.5,
                "'{id}' clearance {clearance} m must be >= 5.5 m"
            );
            assert_eq!(landmark_pad_radius_m(id), Some(expected_pad));
        }
    }

    #[test]
    fn alpine_landmarks_prepare_pads_and_gondola_cableway_marches_uphill() {
        let json = r#"{
            "name": "Alpine Landmarks Test",
            "closed": false,
            "theme": "alpine",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 600.0}],
            "grade": [{"type": "hold", "length_m": 600.0, "grade_pct": 4.0}],
            "zones": [{
                "id": "mountain_wall",
                "start_m": 0.0,
                "end_m": 600.0,
                "cut_side": "right",
                "enclosure": "open-left"
            }],
            "landmarks": [
                {"id": "alpine_resort_village", "distance_m": 80.0, "side": "right", "road_m": 16.0, "footprint_m": 24.0, "parallel_to_road": false},
                {"id": "hay_barn", "distance_m": 180.0, "side": "right", "road_m": 18.0, "footprint_m": 12.0, "parallel_to_road": false},
                {"id": "alpine_chapel", "distance_m": 300.0, "side": "right", "road_m": 18.0, "footprint_m": 12.0, "parallel_to_road": false},
                {"id": "gondola_terminal", "distance_m": 420.0, "side": "right", "road_m": 22.0, "footprint_m": 16.0, "parallel_to_road": false},
                {"id": "pass_summit", "distance_m": 540.0, "side": "right", "road_m": 18.0, "footprint_m": 16.0, "parallel_to_road": false}
            ]
        }"#;
        let course: Course = json.parse().expect("alpine test course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let mut field = Field::new(&raw, 7);
        let theme = Theme::parse(theme_json_text("alpine").expect("alpine json"))
            .expect("parse alpine theme");
        field.use_relief_reach(theme.relief.clone(), theme.seed, 256.0);
        field.set_course_zones(&course);

        let placed = prepare(&course, &mut field, &theme);
        for id in [
            "alpine_resort_village",
            "hay_barn",
            "alpine_chapel",
            "gondola_terminal",
            "pass_summit",
        ] {
            let site = placed
                .iter()
                .find(|s| s.id == id)
                .unwrap_or_else(|| panic!("expected pinned '{id}' to be prepared"));
            let pad = site
                .pad
                .unwrap_or_else(|| panic!("expected level terrain pad for '{id}'"));
            assert!(
                pad.2 >= landmark_pad_radius_m(id).unwrap(),
                "pad radius {:.1} for '{id}' smaller than minimum",
                pad.2
            );
        }

        // Verify flagship lodge + shops in `alpine_resort_village` clear road centerline >= 5.5 m.
        let village = placed
            .iter()
            .find(|s| s.id == "alpine_resort_village")
            .expect("alpine_resort_village");
        for (local_x, local_z, footprint_r) in [
            (0.0_f32, 6.0_f32, 8.596_f32),
            (-13.2, 3.0, 5.293),
            (13.2, 3.0, 5.371),
        ] {
            let (wx, wz) = child_world_xz(village, local_x, local_z);
            assert!(
                child_clears_road_with(
                    &field,
                    wx,
                    wz,
                    ALPINE_VILLAGE_CORRIDOR_CLEARANCE_M,
                    footprint_r
                ),
                "alpine_resort_village building at ({local_x}, {local_z}) should stay >= 5.5 m clear of road"
            );
        }

        // Verify `gondola_terminal` aims its launch bay (`-Z`) toward 2..=3 marching pylons at ~42 m.
        let gondola = placed
            .iter()
            .find(|s| s.id == "gondola_terminal")
            .expect("gondola_terminal");
        let (station_yaw, pylons) = gondola_cableway_plan(&field, gondola);
        assert!(
            (2..=3).contains(&pylons.len()),
            "expected 2..=3 gondola pylons, got {}",
            pylons.len()
        );
        let (sin_s, cos_s) = station_yaw.sin_cos();
        // Station launch bay points along local `-Z` rotated by `station_yaw`: `(-sin_s, -cos_s)`.
        let bay_x = -sin_s;
        let bay_z = -cos_s;
        assert!(
            bay_z > 0.85,
            "gondola launch bay should point away from road (+Z), got ({bay_x:.2}, {bay_z:.2})"
        );
        for (idx, &(lx, lz, yaw)) in pylons.iter().enumerate() {
            let expected_dist = GONDOLA_PYLON_STEP_M * (idx + 1) as f32;
            let dist = lx.hypot(lz);
            assert!(
                (dist - expected_dist).abs() < 0.05,
                "pylon {idx} distance {dist:.2} m should match {expected_dist:.1} m"
            );
            let align = (lx * bay_x + lz * bay_z) / dist;
            assert!(
                align > 0.999,
                "pylon {idx} must lie straight along station launch bay (dot={align:.4})"
            );
            assert!((yaw - station_yaw).abs() < 1.0e-5);
            let (wx, wz) = child_world_xz(gondola, lx, lz);
            assert!(
                child_clears_road_with(
                    &field,
                    wx,
                    wz,
                    ROAD_CORRIDOR_CLEARANCE_M,
                    GONDOLA_PYLON_FOOTPRINT_M
                ),
                "pylon {idx} must clear the road corridor"
            );
        }
    }
}
