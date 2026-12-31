//! Skip kit wall and fence tiles that block building doors or driveways.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use crate::kits::{KitOp, LandmarkKit, PropVariantItem};
use crate::landmark_layout::{CONNECTING_ROAD_EDGE_DIST_M, sidewalk_curb_local_z};
use crate::landmarks::PlacedLandmark;
use pp_ground::Field;

const DOOR_CORRIDOR_MIN_HALF_WIDTH_M: f32 = 3.25;
const DOOR_CORRIDOR_DEFAULT_HALF_WIDTH_M: f32 = 3.5;
/// Half module length so a tile edge overlapping the corridor still skips the tile.
const TILE_PLACEMENT_MARGIN_M: f32 = 2.0;
/// Road-front gap beside the door: keep flanking entry walls (chapel, mission church).
const ROAD_FRONT_GAP_FLANK_HALF_WIDTH_M: f32 = 3.5;
const DRIVEWAY_MARGIN_M: f32 = 0.6;
const CONNECT_ROAD_FALLBACK_DEPTH_M: f32 = 24.0;
const ROAD_FRONT_DIR: (f32, f32) = (0.0, -1.0);

const DOOR_LANDMARK_IDS: &[&str] = &["pp_alpine_chapel", "pp_hay_barn", "pp_alpine_lodge"];

/// Authored landmark meshes that own a door but are not manifest `building` / `hut`.
#[must_use]
pub fn is_kit_door_landmark(prop_id: &str) -> bool {
    DOOR_LANDMARK_IDS.contains(&prop_id)
}

const AUTHORED_ENTRY_FLANK_PROPS: &[&str] =
    &["pp_alpine_chapel", "pp_mission_church", "pp_town_church"];

#[derive(Debug, Clone)]
struct DoorBuilding {
    prop_id: String,
    x: f32,
    z: f32,
    face_x: f32,
    face_z: f32,
    corridor_half_width: f32,
}

#[derive(Debug, Clone, Copy)]
struct DrivewayRibbon {
    x0: f32,
    z0: f32,
    x1: f32,
    z1: f32,
    half_width: f32,
}

/// Manifest kinds and footprints for Godot-free door classification.
pub trait KitWallAssetMeta {
    /// Whether this manifest id owns a door that should open facing walls.
    fn is_door_building(&self, prop_id: &str) -> bool;
    /// Half-width of the door corridor in metres (before prop scale).
    fn door_corridor_half_width_m(&self, prop_id: &str) -> f32;
}

/// Shipped manifest table (compile-time repo path, not process cwd).
#[derive(Debug, Default)]
pub struct ShippedDoorMeta {
    kinds: HashMap<String, String>,
    footprints: HashMap<String, f32>,
}

impl KitWallAssetMeta for ShippedDoorMeta {
    fn is_door_building(&self, prop_id: &str) -> bool {
        is_door_building_with_maps(prop_id, &self.kinds)
    }

    fn door_corridor_half_width_m(&self, prop_id: &str) -> f32 {
        door_corridor_half_width_with_maps(prop_id, &self.footprints)
    }
}

/// Door buildings and driveway ribbons collected from one kit JSON document.
#[derive(Debug, Clone, Default)]
pub struct KitWallOpenings {
    doors: Vec<DoorBuilding>,
    driveways: Vec<DrivewayRibbon>,
    village_parallel: bool,
}

impl KitWallOpenings {
    /// Collect openings using shipped repo manifests (occupancy, tests).
    #[must_use]
    pub fn from_kit(kit: &LandmarkKit) -> Self {
        Self::from_kit_with_meta(kit, shipped_door_meta())
    }

    /// Collect openings with explicit manifest metadata (Godot `Catalog`).
    #[must_use]
    pub fn from_kit_with_meta(kit: &LandmarkKit, meta: &impl KitWallAssetMeta) -> Self {
        Self::from_kit_with_prop_z(kit, meta, prop_variant_local_z_fallback)
    }

    /// Occupancy probes: shipped manifests plus curb-relative variant z when a site exists.
    #[must_use]
    pub fn from_kit_for_site(kit: &LandmarkKit, field: &Field, site: &PlacedLandmark) -> Self {
        Self::from_kit_for_site_with_meta(kit, shipped_door_meta(), field, site)
    }

    /// Like [`Self::from_kit_with_meta`] but resolves curb-relative [`KitOp::PropVariants`] z.
    #[must_use]
    pub fn from_kit_for_site_with_meta(
        kit: &LandmarkKit,
        meta: &impl KitWallAssetMeta,
        field: &Field,
        site: &PlacedLandmark,
    ) -> Self {
        Self::from_kit_with_prop_z(kit, meta, |item, fallback_curb_z, curb_relative| {
            prop_variant_local_z(field, site, item, fallback_curb_z, curb_relative)
        })
    }

    fn from_kit_with_prop_z(
        kit: &LandmarkKit,
        meta: &impl KitWallAssetMeta,
        prop_z: impl Fn(&PropVariantItem, f32, bool) -> f32,
    ) -> Self {
        let mut openings = Self {
            village_parallel: kit
                .ops
                .iter()
                .any(|op| matches!(op, KitOp::VillageWallRun { .. })),
            ..Self::default()
        };
        for prop in &kit.props {
            openings.push_door_prop(meta, &prop.id, prop.x, prop.z, prop.yaw, prop.scale);
        }
        for op in &kit.ops {
            match op {
                KitOp::PropVariants {
                    variants,
                    fallback_curb_z,
                    curb_relative,
                    ..
                } => {
                    for variant in variants {
                        for item in variant {
                            let z = prop_z(item, *fallback_curb_z, *curb_relative);
                            openings
                                .push_door_prop(meta, &item.id, item.x, z, item.yaw, item.scale);
                        }
                    }
                }
                KitOp::ConnectRoad {
                    width_m,
                    x,
                    z,
                    dir_x,
                    dir_z,
                    ..
                } => openings.push_connect_road(*x, *z, *width_m, *dir_x, *dir_z),
                KitOp::ConnectingRoad {
                    width_m,
                    x0,
                    z0,
                    x1,
                    z1,
                    ..
                } => openings.push_segment(*x0, *z0, *x1, *z1, *width_m),
                KitOp::RoadEdgeRoad {
                    width_m,
                    from_x,
                    from_z,
                    to_x,
                    to_z,
                    ..
                } => openings.push_segment(*from_x, *from_z, *to_x, *to_z, *width_m),
                _ => {}
            }
        }
        openings
    }

    /// Register one door building when composing procedural fallbacks (watermill yard).
    pub fn push_door_prop(
        &mut self,
        meta: &impl KitWallAssetMeta,
        prop_id: &str,
        x: f32,
        z: f32,
        yaw: f32,
        scale: f32,
    ) {
        if meta.is_door_building(prop_id) {
            let half = meta.door_corridor_half_width_m(prop_id) * scale.max(0.1);
            self.push_door(prop_id, x, z, yaw, half);
        }
    }

    /// Register a kit driveway endpoint ribbon toward the main road.
    pub fn push_connect_road(
        &mut self,
        x: f32,
        z: f32,
        width_m: f32,
        dir_x: Option<f32>,
        dir_z: Option<f32>,
    ) {
        let (dx, dz) = match (dir_x, dir_z) {
            (Some(rx), Some(rz)) => {
                let len = rx.hypot(rz);
                if len > f32::EPSILON {
                    (rx / len, rz / len)
                } else {
                    ROAD_FRONT_DIR
                }
            }
            _ => ROAD_FRONT_DIR,
        };
        let depth = CONNECT_ROAD_FALLBACK_DEPTH_M.max(z.abs() + CONNECTING_ROAD_EDGE_DIST_M + 4.0);
        let start_x = x + dx * depth;
        let start_z = z + dz * depth;
        self.push_segment(start_x, start_z, x, z, width_m);
    }

    /// Whether a wall or fence tile at local `(tile_x, tile_z)` should be omitted.
    #[must_use]
    pub fn skip_tile(&self, tile_x: f32, tile_z: f32, run_dir_x: f32, run_dir_z: f32) -> bool {
        if self.tile_in_driveway(tile_x, tile_z) {
            return true;
        }
        let run_len = run_dir_x.hypot(run_dir_z);
        let (run_x, run_z) = if run_len > f32::EPSILON {
            (run_dir_x / run_len, run_dir_z / run_len)
        } else {
            (1.0, 0.0)
        };
        let run_along_z = run_z.abs() > run_x.abs();
        for door in &self.doors {
            if self.village_parallel {
                if door_corridor_hit(tile_x, tile_z, door, door.face_x, door.face_z, true) {
                    return true;
                }
            } else if door_corridor_hit(tile_x, tile_z, door, door.face_x, door.face_z, false) {
                return true;
            } else if door_corridor_hit(
                tile_x,
                tile_z,
                door,
                ROAD_FRONT_DIR.0,
                ROAD_FRONT_DIR.1,
                false,
            ) {
                if run_along_z && side_wall_beside_door(tile_x, tile_z, door, run_x, run_z) {
                    continue;
                }
                let run_along_x = run_x.abs() > run_z.abs();
                if run_along_x
                    && AUTHORED_ENTRY_FLANK_PROPS.contains(&door.prop_id.as_str())
                    && (tile_x - door.x).abs() > ROAD_FRONT_GAP_FLANK_HALF_WIDTH_M
                {
                    continue;
                }
                return true;
            }
        }
        false
    }

    fn push_door(&mut self, prop_id: &str, x: f32, z: f32, yaw: f32, corridor_half_width: f32) {
        let (face_x, face_z) = yaw.sin_cos();
        self.doors.push(DoorBuilding {
            prop_id: prop_id.to_owned(),
            x,
            z,
            face_x,
            face_z,
            corridor_half_width: corridor_half_width.max(DOOR_CORRIDOR_MIN_HALF_WIDTH_M),
        });
    }

    fn push_segment(&mut self, x0: f32, z0: f32, x1: f32, z1: f32, width_m: f32) {
        self.driveways.push(DrivewayRibbon {
            x0,
            z0,
            x1,
            z1,
            half_width: width_m * 0.5 + DRIVEWAY_MARGIN_M,
        });
    }

    fn tile_in_driveway(&self, tile_x: f32, tile_z: f32) -> bool {
        self.driveways
            .iter()
            .any(|ribbon| distance_point_to_segment(tile_x, tile_z, *ribbon) <= ribbon.half_width)
    }
}

fn prop_variant_local_z(
    field: &Field,
    site: &PlacedLandmark,
    item: &PropVariantItem,
    fallback_curb_z: f32,
    curb_relative: bool,
) -> f32 {
    if curb_relative {
        let curb_z = sidewalk_curb_local_z(field, site).unwrap_or(fallback_curb_z);
        curb_z + item.dz.unwrap_or(0.0)
    } else {
        item.z
    }
}

fn prop_variant_local_z_fallback(
    item: &PropVariantItem,
    fallback_curb_z: f32,
    curb_relative: bool,
) -> f32 {
    if curb_relative {
        fallback_curb_z + item.dz.unwrap_or(0.0)
    } else {
        item.z
    }
}

/// Whether `prop_id` is a house, hut, barn, or chapel that owns a door opening.
#[must_use]
pub fn is_door_building(prop_id: &str) -> bool {
    shipped_door_meta().is_door_building(prop_id)
}

fn is_door_building_with_maps(prop_id: &str, kinds: &HashMap<String, String>) -> bool {
    if DOOR_LANDMARK_IDS.contains(&prop_id) {
        return true;
    }
    if let Some(kind) = kinds.get(prop_id) {
        return matches!(kind.as_str(), "building" | "hut");
    }
    door_building_id_fallback(prop_id)
}

fn door_corridor_half_width_with_maps(prop_id: &str, footprints: &HashMap<String, f32>) -> f32 {
    footprints
        .get(prop_id)
        .copied()
        .unwrap_or(DOOR_CORRIDOR_DEFAULT_HALF_WIDTH_M)
        .max(DOOR_CORRIDOR_MIN_HALF_WIDTH_M)
}

fn door_building_id_fallback(prop_id: &str) -> bool {
    if prop_id.starts_with("pp_house_") {
        return true;
    }
    matches!(
        prop_id,
        "pp_farmhouse"
            | "pp_winery"
            | "pp_church"
            | "pp_hut"
            | "pp_town_hall"
            | "pp_watermill"
            | "pp_abandoned_house"
            | "pp_abandoned_wooden_house"
            | "pp_abandoned_barn"
            | "pp_abandoned_shed"
            | "pp_mission_church"
            | "pp_adobe_church"
            | "pp_desert_farmhouse"
            | "pp_beach_hut"
            | "pp_jungle_stilt_house"
    ) || prop_id.ends_with("_house")
        || prop_id.ends_with("_hut")
        || (prop_id.ends_with("_barn") && prop_id != "pp_hay_barn")
}

fn door_corridor_hit(
    tile_x: f32,
    tile_z: f32,
    door: &DoorBuilding,
    dir_x: f32,
    dir_z: f32,
    village_lane: bool,
) -> bool {
    let to_x = tile_x - door.x;
    let to_z = tile_z - door.z;
    let along = to_x * dir_x + to_z * dir_z;
    if along < 0.2 {
        return false;
    }
    let perp_x = -dir_z;
    let perp_z = dir_x;
    let perp_center = to_x * perp_x + to_z * perp_z;
    let perp = perp_center.abs();
    let overlaps = if village_lane {
        perp <= door.corridor_half_width
    } else {
        let extent = TILE_PLACEMENT_MARGIN_M * (perp_x.abs() + perp_z.abs());
        perp - extent <= door.corridor_half_width
    };
    if !overlaps {
        return false;
    }
    if dir_x == ROAD_FRONT_DIR.0 && dir_z == ROAD_FRONT_DIR.1 && tile_z >= door.z - 0.15 {
        return false;
    }
    true
}

fn side_wall_beside_door(
    tile_x: f32,
    tile_z: f32,
    door: &DoorBuilding,
    run_x: f32,
    run_z: f32,
) -> bool {
    let along_door = (tile_x - door.x) * door.face_x + (tile_z - door.z) * door.face_z;
    if along_door > 1.0 {
        return false;
    }
    let run_along_z = run_z.abs() > run_x.abs();
    if !run_along_z {
        return false;
    }
    let perp_door = (-door.face_z * (tile_x - door.x) + door.face_x * (tile_z - door.z)).abs();
    perp_door > door.corridor_half_width * 0.75
}

fn distance_point_to_segment(px: f32, pz: f32, ribbon: DrivewayRibbon) -> f32 {
    let seg_x = ribbon.x1 - ribbon.x0;
    let seg_z = ribbon.z1 - ribbon.z0;
    let len_sq = seg_x * seg_x + seg_z * seg_z;
    if len_sq <= f32::EPSILON {
        return (px - ribbon.x0).hypot(pz - ribbon.z0);
    }
    let t = ((px - ribbon.x0) * seg_x + (pz - ribbon.z0) * seg_z) / len_sq;
    let t = t.clamp(0.0, 1.0);
    let near_x = ribbon.x0 + seg_x * t;
    let near_z = ribbon.z0 + seg_z * t;
    (px - near_x).hypot(pz - near_z)
}

fn shipped_door_meta() -> &'static ShippedDoorMeta {
    static META: OnceLock<ShippedDoorMeta> = OnceLock::new();
    META.get_or_init(load_shipped_door_meta)
}

fn load_shipped_door_meta() -> ShippedDoorMeta {
    let mut meta = ShippedDoorMeta::default();
    let dir = shipped_manifests_dir();
    if !dir.is_dir() {
        return meta;
    }
    let Ok(entries) = fs::read_dir(&dir) else {
        return meta;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().is_some_and(|ext| ext == "json")
            && let Ok(text) = fs::read_to_string(&path)
        {
            merge_manifest_file(&mut meta, &text);
        }
    }
    meta
}

fn shipped_manifests_dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/assets/manifests")
}

fn merge_manifest_file(meta: &mut ShippedDoorMeta, text: &str) {
    let Ok(file) = serde_json::from_str::<serde_json::Value>(text) else {
        return;
    };
    let Some(assets) = file.get("assets").and_then(|value| value.as_array()) else {
        return;
    };
    for asset in assets {
        let Some(id) = asset.get("id").and_then(|value| value.as_str()) else {
            continue;
        };
        if let Some(kind) = asset.get("kind").and_then(|value| value.as_str()) {
            meta.kinds.insert(id.to_owned(), kind.to_owned());
        }
        if let Some(radius) = asset
            .get("footprint_radius_m")
            .and_then(|value| value.as_f64())
            && radius > 0.0
        {
            meta.footprints.insert(id.to_owned(), radius as f32);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kits::KitLibrary;

    fn shipped_library() -> KitLibrary {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits");
        KitLibrary::load_dir(&dir).expect("godot/kits")
    }

    #[test]
    fn door_building_without_cwd_manifests_uses_id_fallback() {
        let empty = ShippedDoorMeta::default();
        assert!(empty.is_door_building("pp_house_1"));
        assert!(empty.is_door_building("pp_farmhouse"));
        assert!(!empty.is_door_building("pp_fountain"));
    }

    #[test]
    fn village_house_opens_lane_wall_tile() {
        let library = shipped_library();
        let kit = library.get("village").expect("village");
        let openings = KitWallOpenings::from_kit(kit);
        assert!(openings.skip_tile(-5.5, -21.0, 0.0, 1.0));
        assert!(!openings.skip_tile(-5.5, -15.0, 0.0, 1.0));
    }

    #[test]
    fn farmstead_driveway_opens_front_wall_tile() {
        let library = shipped_library();
        let kit = library.get("farmstead").expect("farmstead");
        let openings = KitWallOpenings::from_kit(kit);
        assert!(openings.skip_tile(1.0, -6.0, 1.0, 0.0));
    }

    #[test]
    fn hay_barn_front_fence_opens() {
        let library = shipped_library();
        let kit = library.get("hay_barn").expect("hay_barn");
        let openings = KitWallOpenings::from_kit(kit);
        assert!(openings.skip_tile(-3.0, -4.5, 1.0, 0.0));
        assert!(openings.skip_tile(-7.0, -4.5, 1.0, 0.0));
        assert!(!openings.skip_tile(6.5, -4.0, 0.0, 1.0));
    }

    #[test]
    fn alpine_chapel_entry_side_walls_stay() {
        let library = shipped_library();
        let kit = library.get("alpine_chapel").expect("alpine_chapel");
        let openings = KitWallOpenings::from_kit(kit);
        assert!(!openings.skip_tile(-6.5, -3.5, 1.0, 0.0));
        assert!(!openings.skip_tile(6.5, -3.5, 1.0, 0.0));
        assert!(!openings.skip_tile(-9.5, 0.5, 0.0, 1.0));
    }

    #[test]
    fn pasture_pen_fence_stays() {
        let library = shipped_library();
        let kit = library.get("pasture").expect("pasture");
        let openings = KitWallOpenings::from_kit(kit);
        assert!(!openings.skip_tile(-16.0, 10.6, 1.0, 0.0));
        assert!(!openings.skip_tile(-18.0, -10.6, 1.0, 0.0));
    }

    #[test]
    fn side_wall_along_z_beside_building_stays() {
        let kit = LandmarkKit::parse(
            r#"{
            "id": "side_wall_test",
            "props": [
                {"name":"House","id":"pp_house_1","x":0.0,"y":0.0,"z":0.0,"yaw":3.1415927,"scale":1.0}
            ],
            "ops": [
                {"op":"stone_wall_run","name":"Side","x":4.0,"y":0.0,"z":-4.0,"dir_x":0.0,"dir_z":1.0,"count":3}
            ]
        }"#,
        )
        .expect("parse");
        let openings = KitWallOpenings::from_kit(&kit);
        assert!(!openings.skip_tile(4.0, 2.0, 0.0, 1.0));
    }
}
