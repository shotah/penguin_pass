//! Landmark kit JSON: static manifest props and procedural spawn ops.
//!
//! Kits live under `godot/kits/<id>.json`. [`LandmarkKit::parse`] and
//! [`KitLibrary::load_dir`] feed Godot landmark spawn and Godot-free planners
//! in this crate.

use std::collections::HashMap;
use std::fs;
use std::path::Path;

use serde::Deserialize;

use crate::animals::{AnimalSpecies, ObstacleDisc};
pub use crate::kit_wall_skip::{
    KitWallAssetMeta, KitWallOpenings, ShippedDoorMeta, is_door_building, is_kit_door_landmark,
};
use crate::street::{StreetLayout, validate_street_layout};

/// Tiled fence or wall segments referenced by [`KitOp::TiledRun`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum KitTile {
    /// `pp_fence` with corner posts.
    Fence,
    /// `pp_stone_wall`.
    StoneWall,
    /// `pp_abandoned_fence`.
    AbandonedFence,
    /// `pp_abandoned_wall`.
    AbandonedWall,
}

/// One procedural spawn step after static [`LandmarkKit::props`].
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
#[allow(missing_docs)] // serde-tagged op payloads mirror `godot/kits` JSON field names
pub enum KitOp {
    /// Repeated `pp_stone_wall` along a local direction.
    StoneWallRun {
        name: String,
        x: f32,
        y: f32,
        z: f32,
        dir_x: f32,
        dir_z: f32,
        count: usize,
    },
    /// Repeated `pp_fence` along a local direction.
    FenceRun {
        name: String,
        x: f32,
        y: f32,
        z: f32,
        dir_x: f32,
        dir_z: f32,
        count: usize,
    },
    /// Rectangular pasture pen from modular fence tiles.
    FencePen {
        name: String,
        cols: usize,
        rows: usize,
        #[serde(default)]
        gate_col: Option<usize>,
    },
    /// Repeated manifest tile segment (`fence`, `stone_wall`, or abandoned variants).
    TiledRun {
        name: String,
        tile: KitTile,
        x: f32,
        y: f32,
        z: f32,
        dir_x: f32,
        dir_z: f32,
        count: usize,
    },
    /// Gravel or cobble ribbon from the main road edge to a local endpoint.
    ConnectRoad {
        name: String,
        cobble: bool,
        width_m: f32,
        x: f32,
        y: f32,
        z: f32,
        #[serde(default)]
        dir_x: Option<f32>,
        #[serde(default)]
        dir_z: Option<f32>,
    },
    /// Gravel or cobble ribbon between two site-local points.
    ConnectingRoad {
        name: String,
        cobble: bool,
        width_m: f32,
        x0: f32,
        y0: f32,
        z0: f32,
        x1: f32,
        y1: f32,
        z1: f32,
    },
    /// Four `pp_wheat` props in a tight cluster.
    WheatCluster {
        name: String,
        x: f32,
        z: f32,
        yaw: f32,
    },
    /// Three `pp_reeds` props in a tight cluster.
    ReedsCluster { name: String, x: f32, z: f32 },
    /// Modular sidewalk or plaza slab with paving clearance rules.
    PavingProp {
        name: String,
        id: String,
        x: f32,
        y: f32,
        z: f32,
        yaw: f32,
        scale: f32,
    },
    /// Deterministic pasture animals inside axis-aligned bounds.
    Herd {
        /// Used when [`Self::species_variants`] is absent or empty.
        #[serde(default)]
        species: Vec<AnimalSpecies>,
        /// Site picks `species_variants[site_seed % len]`; when non-empty, `species` is ignored.
        #[serde(default)]
        species_variants: Vec<Vec<AnimalSpecies>>,
        min_x: f32,
        max_x: f32,
        min_z: f32,
        max_z: f32,
        #[serde(default)]
        obstacles: Vec<ObstacleDisc>,
        #[serde(default)]
        skip_below_water: bool,
    },
    /// Climate-matched village fan crowd; `seed_xor` folds into the site seed.
    Crowd { seed_xor: u64 },
    /// `pp_sidewalk_slab` row flush with the road curb (skipped when curb query fails).
    SidewalkStrip {
        xs: Vec<f32>,
        yaw: f32,
        #[serde(default)]
        name_prefix: Option<String>,
    },
    /// `pp_plaza_slab` grid north of the curb (skipped when curb query fails).
    PlazaPad {
        name: String,
        rows: Vec<[f32; 2]>,
        cols: Vec<f32>,
        yaw: f32,
    },
    /// Manifest prop with site-local `z = curb_z + dz` (or `fallback_curb_z` when no curb).
    CurbProp {
        name: String,
        id: String,
        x: f32,
        y: f32,
        dz: f32,
        fallback_curb_z: f32,
        yaw: f32,
        scale: f32,
    },
    /// Pick `variants[site_seed % len]`; optional curb-relative `dz` and per-index `z` jitter.
    PropVariants {
        variants: Vec<Vec<PropVariantItem>>,
        #[serde(default)]
        fallback_curb_z: f32,
        #[serde(default)]
        curb_relative: bool,
        #[serde(default)]
        jitter_z: bool,
    },
    /// Six-metre `pp_stone_wall` tiles along local `+Z` with quarter-turn yaw.
    VillageWallRun {
        name: String,
        x: f32,
        z_start: f32,
        z_end: f32,
    },
    /// Cobble/gravel ribbon from main-road edge at `from_*` to `to_*` (skipped when edge missing).
    RoadEdgeRoad {
        name: String,
        cobble: bool,
        width_m: f32,
        from_x: f32,
        from_y: f32,
        from_z: f32,
        to_x: f32,
        to_y: f32,
        to_z: f32,
        #[serde(default)]
        dir_x: Option<f32>,
        #[serde(default)]
        dir_z: Option<f32>,
    },
    /// Oasis palm seated on dry ground (`find_dry_willow_local`).
    DryPalm {
        name: String,
        id: String,
        x: f32,
        z: f32,
        yaw: f32,
    },
    /// Pick `variants[site_seed % len]` of dry-palm groups.
    DryPalmVariants { variants: Vec<Vec<DryPalmItem>> },
    /// Alpine gondola station, boarding bench, and uphill pylons (`gondola_cableway_plan`).
    GondolaCableway,
    /// Riverside `pp_watermill` with river snap or fallback yard layout.
    RiverWatermill,
    /// `pp_dock_boat` with river or water-table shoreline snap.
    RiverDock,
    /// Dry willows and reed clusters for a grove site.
    WillowGrove,
    /// Seeded oasis palms and shoreline or fallback reeds.
    OasisPalms,
    /// Intentional no-op (for example spanning `bridge` with no props).
    Noop,
    /// Road-following paving, props, and fans (`street` op).
    Street(StreetLayout),
}

/// One prop inside a [`KitOp::PropVariants`] variant row.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(missing_docs)]
pub struct PropVariantItem {
    pub name: String,
    pub id: String,
    pub x: f32,
    pub y: f32,
    #[serde(default)]
    pub z: f32,
    #[serde(default)]
    pub dz: Option<f32>,
    pub yaw: f32,
    pub scale: f32,
}

/// One palm inside [`KitOp::DryPalmVariants`].
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(missing_docs)]
pub struct DryPalmItem {
    pub name: String,
    pub id: String,
    pub x: f32,
    pub z: f32,
    pub yaw: f32,
}

/// One manifest mesh in landmark-local space (metres, yaw radians).
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KitProp {
    /// Scene node name Godot will use when spawning.
    pub name: String,
    /// Catalog id from `godot/assets/manifests/*.json`.
    pub id: String,
    /// East offset in landmark space.
    pub x: f32,
    /// Up offset in landmark space.
    pub y: f32,
    /// North offset in landmark space.
    pub z: f32,
    /// Y-axis rotation in radians.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
}

/// Parsed kit file: composer id, optional aliases, static props, and spawn ops.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandmarkKit {
    /// Landmark composer id (`arch`, `camp`, …), not a mesh id.
    pub id: String,
    /// Extra ids that resolve to this kit (for example `cactus_b` → `cactus`).
    #[serde(default)]
    pub aliases: Vec<String>,
    /// Manifest props placed at the landmark origin before site yaw/position.
    #[serde(default)]
    pub props: Vec<KitProp>,
    /// Procedural steps run after `props` (fences, roads, herds, …).
    #[serde(default)]
    pub ops: Vec<KitOp>,
    /// When true, the kit spans the carriageway centreline (`local_x = 0`, `local_z = 0`).
    #[serde(default)]
    pub spans_road: bool,
    /// Minimum road-segment clearance for non-spanning child props (metres). Rural default when omitted.
    #[serde(default)]
    pub clearance_m: Option<f32>,
    /// Minimum level terrain pad radius before the ground mesh is built (metres).
    #[serde(default)]
    pub pad_radius_m: Option<f32>,
    /// When true, [`prepare`] does not level a terrain pad under this site.
    #[serde(default)]
    pub skip_terrain_pad: bool,
    /// When true, snap the site onto the road centreline with yaw perpendicular to tangent.
    #[serde(default)]
    pub snap_to_centerline: bool,
    /// Minimum scatter footprint after a centreline snap (metres).
    #[serde(default)]
    pub min_footprint_m: Option<f32>,
}

/// One prop ready for the Godot painter to instantiate from the catalog.
#[derive(Debug, Clone, PartialEq)]
pub struct PreparedProp {
    /// Scene node name.
    pub name: String,
    /// Manifest mesh id.
    pub id: String,
    /// East offset in landmark space.
    pub x: f32,
    /// Up offset in landmark space.
    pub y: f32,
    /// North offset in landmark space.
    pub z: f32,
    /// Y-axis rotation in radians.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
}

impl From<&KitProp> for PreparedProp {
    fn from(prop: &KitProp) -> Self {
        Self {
            name: prop.name.clone(),
            id: prop.id.clone(),
            x: prop.x,
            y: prop.y,
            z: prop.z,
            yaw: prop.yaw,
            scale: prop.scale,
        }
    }
}

impl LandmarkKit {
    /// Parse one kit JSON document.
    ///
    /// Fails on invalid JSON, unknown fields, empty `id`, or empty layout (`props` and `ops`).
    pub fn parse(text: &str) -> Result<Self, String> {
        let kit: Self = serde_json::from_str(text).map_err(|err| err.to_string())?;
        if kit.id.is_empty() {
            return Err("kit id is required".to_string());
        }
        if kit.props.is_empty() && kit.ops.is_empty() {
            return Err(format!(
                "kit {:?}: props and ops cannot both be empty",
                kit.id
            ));
        }
        let mut street_ops = 0usize;
        for (index, op) in kit.ops.iter().enumerate() {
            if let KitOp::Herd {
                species,
                species_variants,
                ..
            } = op
                && species_variants.is_empty()
                && species.is_empty()
            {
                return Err(format!(
                    "kit {:?}: herd op {index}: species or non-empty species_variants is required",
                    kit.id
                ));
            }
            if let KitOp::Street(layout) = op {
                street_ops += 1;
                validate_street_layout(&kit.id, layout)?;
            }
        }
        if street_ops > 1 {
            return Err(format!(
                "kit {:?}: at most one street op is allowed, found {street_ops}",
                kit.id
            ));
        }
        Ok(kit)
    }

    /// Static manifest props in spawn order (ops expand at the landmark site).
    pub fn prepared_props(&self) -> Vec<PreparedProp> {
        self.props.iter().map(PreparedProp::from).collect()
    }

    /// Parsed `street` op body when this kit defines one.
    #[must_use]
    pub fn street_layout(&self) -> Option<&StreetLayout> {
        self.ops.iter().find_map(|op| match op {
            KitOp::Street(layout) => Some(layout),
            _ => None,
        })
    }
}

/// All kits found in a directory, indexed by id and aliases.
#[derive(Debug, Default)]
pub struct KitLibrary {
    kits: HashMap<String, LandmarkKit>,
    keys: HashMap<String, String>,
}

impl KitLibrary {
    /// Build a library from in-memory JSON documents (Godot `res://` reads, tests).
    ///
    /// The string in each pair is only used for error messages; keys are not indexed.
    /// Duplicate composer ids or duplicate ids/aliases across kits fail.
    pub fn from_texts(texts: impl IntoIterator<Item = (String, String)>) -> Result<Self, String> {
        let mut library = Self::default();
        for (label, text) in texts {
            let kit = LandmarkKit::parse(&text).map_err(|err| format!("{label}: {err}"))?;
            library.insert(kit)?;
        }
        Ok(library)
    }

    /// Load every `*.json` file in `path` and index ids and aliases.
    ///
    /// Duplicate composer ids or duplicate ids/aliases across kits fail.
    pub fn load_dir(path: &Path) -> Result<Self, String> {
        let entries =
            fs::read_dir(path).map_err(|err| format!("read {}: {err}", path.display()))?;
        let mut texts = Vec::new();
        for entry in entries {
            let entry = entry.map_err(|err| err.to_string())?;
            let file_path = entry.path();
            if file_path.extension().and_then(|ext| ext.to_str()) != Some("json") {
                continue;
            }
            let label = file_path
                .file_name()
                .and_then(|name| name.to_str())
                .unwrap_or("kit.json")
                .to_string();
            let text = fs::read_to_string(&file_path)
                .map_err(|err| format!("read {}: {err}", file_path.display()))?;
            texts.push((label, text));
        }
        Self::from_texts(texts)
    }

    /// Look up a kit by composer id or alias.
    pub fn get(&self, id: &str) -> Option<&LandmarkKit> {
        self.keys
            .get(id)
            .and_then(|canonical| self.kits.get(canonical))
    }

    fn insert(&mut self, kit: LandmarkKit) -> Result<(), String> {
        let canonical = kit.id.clone();
        if self.kits.contains_key(&canonical) {
            return Err(format!("duplicate kit id {canonical:?}"));
        }
        let keys =
            std::iter::once(canonical.as_str()).chain(kit.aliases.iter().map(String::as_str));
        for key in keys {
            if let Some(existing) = self.keys.get(key)
                && existing != &canonical
            {
                return Err(format!(
                    "duplicate kit key {key:?}: already maps to {:?}, not {canonical:?}",
                    existing
                ));
            }
            self.keys.insert(key.to_string(), canonical.clone());
        }
        self.kits.insert(canonical, kit);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn kits_dir() -> std::path::PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits")
    }

    fn shipped_library() -> KitLibrary {
        KitLibrary::load_dir(&kits_dir()).expect("godot/kits")
    }

    #[test]
    fn parse_arch_one_prop() {
        let kit = LandmarkKit::parse(
            r#"{
  "id": "arch",
  "aliases": [],
  "props": [
    { "name": "Arch", "id": "pp_desert_arch", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0 }
  ]
}"#,
        )
        .expect("arch kit");
        assert_eq!(kit.id, "arch");
        assert_eq!(kit.props.len(), 1);
        assert!(kit.ops.is_empty());
        let prop = &kit.props[0];
        assert_eq!(prop.name, "Arch");
        assert_eq!(prop.id, "pp_desert_arch");
        assert_eq!(prop.x, 0.0);
        assert_eq!(prop.z, 0.0);
        assert_eq!(prop.yaw, 0.0);
        assert_eq!(prop.scale, 1.0);
    }

    #[test]
    fn parse_ops_only_kit() {
        let kit = LandmarkKit::parse(
            r#"{
  "id": "pen_only",
  "props": [],
  "ops": [
    { "op": "fence_pen", "name": "Pen", "cols": 7, "rows": 5, "gate_col": 3 }
  ]
}"#,
        )
        .expect("ops only");
        assert!(kit.props.is_empty());
        assert_eq!(kit.ops.len(), 1);
        assert!(matches!(kit.ops[0], KitOp::FencePen { .. }));
    }

    #[test]
    fn parse_stone_wall_and_herd_ops() {
        let kit = LandmarkKit::parse(
            r#"{
  "id": "mixed",
  "props": [
    { "name": "Crag", "id": "pp_rock_crag_granite", "x": 0.0, "y": 0.0, "z": 1.0, "yaw": 0.1, "scale": 1.15 }
  ],
  "ops": [
    { "op": "stone_wall_run", "name": "Plinth", "x": -3.0, "y": 0.0, "z": 5.0, "dir_x": 1.0, "dir_z": 0.0, "count": 3 },
    {
      "op": "herd",
      "species": ["pig","pig","pig"],
      "min_x": 4.5, "max_x": 11.5, "min_z": -5.5, "max_z": 5.5,
      "obstacles": [{ "x": -2.0, "z": 0.0, "radius_m": 5.5 }]
    }
  ]
}"#,
        )
        .expect("mixed kit");
        assert_eq!(kit.props.len(), 1);
        assert_eq!(kit.ops.len(), 2);
        let KitOp::Herd { species, .. } = &kit.ops[1] else {
            panic!("expected herd");
        };
        assert_eq!(
            species,
            &[AnimalSpecies::Pig, AnimalSpecies::Pig, AnimalSpecies::Pig]
        );
    }

    #[test]
    fn parse_herd_with_species_variants() {
        let kit = LandmarkKit::parse(
            r#"{
  "id": "variants",
  "props": [{ "name": "A", "id": "pp_hut", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0 }],
  "ops": [{
    "op": "herd",
    "species_variants": [
      ["pig","pig"],
      ["sheep","sheep","sheep"]
    ],
    "min_x": 0.0, "max_x": 1.0, "min_z": 0.0, "max_z": 1.0
  }]
}"#,
        )
        .expect("variants herd");
        let KitOp::Herd {
            species,
            species_variants,
            ..
        } = &kit.ops[0]
        else {
            panic!("expected herd");
        };
        assert!(species.is_empty());
        assert_eq!(species_variants.len(), 2);
        assert_eq!(
            species_variants[0],
            &[AnimalSpecies::Pig, AnimalSpecies::Pig]
        );
        assert_eq!(
            species_variants[1],
            &[
                AnimalSpecies::Sheep,
                AnimalSpecies::Sheep,
                AnimalSpecies::Sheep
            ]
        );
    }

    #[test]
    fn reject_herd_without_species_or_variants() {
        let err = LandmarkKit::parse(
            r#"{
  "id": "empty_herd",
  "props": [{ "name": "A", "id": "pp_hut", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0 }],
  "ops": [{
    "op": "herd",
    "min_x": 0.0, "max_x": 1.0, "min_z": 0.0, "max_z": 1.0
  }]
}"#,
        )
        .expect_err("herd needs species");
        assert!(
            err.contains("species or non-empty species_variants"),
            "{err}"
        );
    }

    #[test]
    fn reject_unknown_op() {
        let err = LandmarkKit::parse(
            r#"{
  "id": "bad",
  "props": [{ "name": "A", "id": "pp_hut", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0 }],
  "ops": [{ "op": "fly_away", "name": "Nope" }]
}"#,
        )
        .expect_err("unknown op");
        assert!(
            err.contains("unknown variant") || err.contains("fly_away"),
            "{err}"
        );
    }

    #[test]
    fn cactus_b_resolves_through_alias() {
        let library = KitLibrary::load_dir(&kits_dir()).expect("godot/kits");
        let kit = library.get("cactus_b").expect("cactus_b alias");
        assert_eq!(kit.id, "cactus");
        assert_eq!(kit.props[0].name, "SaguaroA");
    }

    #[test]
    fn from_texts_indexes_cactus_b_alias() {
        let library = KitLibrary::from_texts([(
            "cactus.json".to_string(),
            r#"{
  "id": "cactus",
  "aliases": ["cactus_b"],
  "props": [
    { "name": "SaguaroA", "id": "pp_saguaro_1", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0 }
  ]
}"#
            .to_string(),
        )])
        .expect("from_texts");
        let kit = library.get("cactus_b").expect("cactus_b alias");
        assert_eq!(kit.id, "cactus");
        assert_eq!(kit.props[0].name, "SaguaroA");
    }

    #[test]
    fn load_dir_finds_authored_kits() {
        let library = KitLibrary::load_dir(&kits_dir()).expect("godot/kits");
        for id in [
            "arch",
            "camp",
            "cactus",
            "ruin",
            "wreck",
            "hut",
            "sign",
            "waterfall",
            "sandstone_arch",
            "bunting",
            "redwood_grove",
            "abandoned_well",
            "statue",
            "tower",
            "temple",
            "silo_row",
            "windmill",
            "hay_barn",
            "alpine_bothy",
            "alpine_chalet_row",
            "alpine_chapel",
            "alpine_cabin",
            "alpine_lookout",
            "mill",
            "barn",
            "farmstead",
            "pasture",
            "hay_yard",
            "herd",
            "animals",
            "abandoned_barn",
            "abandoned_house",
            "abandoned_wooden_house",
            "abandoned_shed",
            "desert_watertower",
            "desert_windmill",
            "lookout_tower",
            "pass_summit",
            "village",
            "alpine_resort_village",
            "town_square",
            "shop_row",
            "town_church",
            "adobe_row",
            "adobe_square",
            "mission_church",
            "abandoned_farmstead",
            "gondola_terminal",
            "watermill",
            "river_dock",
            "willow_grove",
            "oasis_palms",
            "bridge",
        ] {
            assert!(library.get(id).is_some(), "missing kit {id}");
        }
        assert_eq!(library.get("ruins").unwrap().id, "temple");
        assert_eq!(library.get("winery").unwrap().id, "mill");
        assert_eq!(library.get("farmhouse").unwrap().id, "farmstead");
        assert_eq!(library.get("meadow").unwrap().id, "animals");
    }

    #[test]
    fn duplicate_alias_fails() {
        use std::time::{SystemTime, UNIX_EPOCH};
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("time")
            .as_nanos();
        let dir = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join(format!("../../target/pp-place-kit-dup-{stamp}"));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).expect("mkdir");
        fs::write(
            dir.join("a.json"),
            r#"{"id":"alpha","aliases":["shared"],"props":[{"name":"A","id":"pp_hut","x":0.0,"y":0.0,"z":0.0,"yaw":0.0,"scale":1.0}]}"#,
        )
        .expect("write a");
        fs::write(
            dir.join("b.json"),
            r#"{"id":"beta","aliases":["shared"],"props":[{"name":"B","id":"pp_hut","x":0.0,"y":0.0,"z":0.0,"yaw":0.0,"scale":1.0}]}"#,
        )
        .expect("write b");
        let err = KitLibrary::load_dir(&dir).expect_err("duplicate alias");
        assert!(err.contains("duplicate kit key"), "{err}");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn authored_kit_placement_metadata() {
        let library = KitLibrary::load_dir(&kits_dir()).expect("godot/kits");
        for id in ["arch", "bunting", "sandstone_arch"] {
            let kit = library.get(id).expect("spanning kit");
            assert!(kit.spans_road, "{id} should span the road");
        }
        let arch = library.get("sandstone_arch").expect("sandstone arch");
        assert!(arch.snap_to_centerline);
        assert_eq!(arch.min_footprint_m, Some(18.0));
        let waterfall = library.get("waterfall").expect("waterfall");
        assert!(waterfall.skip_terrain_pad);
        for id in [
            "town_square",
            "shop_row",
            "town_church",
            "watermill",
            "adobe_row",
            "adobe_square",
            "mission_church",
        ] {
            let kit = library.get(id).expect("urban kit");
            assert_eq!(kit.clearance_m, Some(3.8), "{id} urban clearance");
        }
        let alpine = library
            .get("alpine_resort_village")
            .expect("alpine village");
        assert_eq!(alpine.clearance_m, Some(5.5));
        assert_eq!(alpine.pad_radius_m, Some(22.0));
        for (id, pad) in [
            ("pass_summit", 14.0_f32),
            ("gondola_terminal", 12.0),
            ("alpine_chapel", 10.0),
            ("hay_barn", 10.0),
        ] {
            let kit = library.get(id).expect("pad kit");
            assert_eq!(kit.pad_radius_m, Some(pad), "{id} pad radius");
        }
        let rural = library.get("village").expect("village");
        assert!(!rural.spans_road);
        assert_eq!(rural.clearance_m, None);
        assert_eq!(rural.pad_radius_m, None);
    }

    #[test]
    fn shipped_village_static_props_and_ops() {
        let library = shipped_library();
        let kit = library.get("village").expect("village");
        let names: Vec<_> = kit.props.iter().map(|p| p.name.as_str()).collect();
        assert_eq!(
            names,
            [
                "House0_L", "House0_R", "House1_L", "House1_R", "House2_L", "House2_R", "House3_L",
                "House3_R", "Church", "Fountain", "Tree0", "Tree1", "Tree2",
            ]
        );
        let church = kit
            .prepared_props()
            .into_iter()
            .find(|p| p.name == "Church")
            .expect("Church prop");
        assert_eq!(church.id, "pp_church");
        assert_eq!(church.z, 32.0);
        assert_eq!(kit.ops.len(), 5);
        assert!(matches!(kit.ops[0], KitOp::ConnectRoad { .. }));
        assert!(matches!(kit.ops[1], KitOp::ConnectingRoad { .. }));
        assert!(matches!(kit.ops[2], KitOp::VillageWallRun { .. }));
        assert!(matches!(kit.ops[3], KitOp::VillageWallRun { .. }));
        let KitOp::Crowd { seed_xor } = &kit.ops[4] else {
            panic!("village crowd op");
        };
        assert_eq!(*seed_xor, 1_447_644_236);
    }

    #[test]
    fn shipped_pasture_fence_pen_and_herd() {
        let library = shipped_library();
        let kit = library.get("pasture").expect("pasture");
        let prepared = kit.prepared_props();
        assert_eq!(prepared.len(), 3);
        assert_eq!(prepared[0].name, "Fountain");
        assert_eq!(prepared[0].id, "pp_fountain");
        assert_eq!(kit.ops.len(), 2);
        let KitOp::FencePen {
            name,
            cols,
            rows,
            gate_col,
        } = &kit.ops[0]
        else {
            panic!("pasture fence pen");
        };
        assert_eq!(name, "Pasture");
        assert_eq!(*cols, 9);
        assert_eq!(*rows, 6);
        assert_eq!(*gate_col, Some(4));
        let KitOp::Herd {
            species,
            species_variants,
            min_x,
            max_x,
            min_z,
            max_z,
            obstacles,
            ..
        } = &kit.ops[1]
        else {
            panic!("pasture herd");
        };
        assert!(species.is_empty());
        assert_eq!(species_variants.len(), 3);
        assert_eq!(*min_x, -16.6);
        assert_eq!(*max_x, 16.6);
        assert_eq!(*min_z, -10.6);
        assert_eq!(*max_z, 10.6);
        assert_eq!(obstacles.len(), 2);
        assert_eq!(obstacles[0].radius_m, 2.4);
    }

    #[test]
    fn shipped_gondola_terminal_ops_only() {
        let library = shipped_library();
        let kit = library.get("gondola_terminal").expect("gondola_terminal");
        assert!(kit.props.is_empty());
        assert!(kit.prepared_props().is_empty());
        assert_eq!(kit.pad_radius_m, Some(12.0));
        assert_eq!(kit.ops.len(), 2);
        let KitOp::ConnectRoad {
            name,
            cobble,
            width_m,
            ..
        } = &kit.ops[0]
        else {
            panic!("gondola access road");
        };
        assert_eq!(name, "GondolaAccess");
        assert!(!*cobble);
        assert_eq!(*width_m, 4.2);
        assert!(matches!(kit.ops[1], KitOp::GondolaCableway));
    }

    #[test]
    fn shipped_town_square_crowd_and_paving_ops() {
        let library = shipped_library();
        let kit = library.get("town_square").expect("town_square");
        assert_eq!(kit.clearance_m, Some(3.8));
        let hall = kit
            .prepared_props()
            .into_iter()
            .find(|p| p.name == "TownHall")
            .expect("town hall");
        assert_eq!(hall.id, "pp_town_hall");
        assert_eq!(hall.y, 0.12);
        assert_eq!(kit.ops.len(), 7);
        assert!(matches!(kit.ops[0], KitOp::ConnectRoad { .. }));
        let KitOp::SidewalkStrip { xs, .. } = &kit.ops[1] else {
            panic!("town square sidewalk");
        };
        assert_eq!(xs, &[-9.5, 0.0, 9.5]);
        assert!(matches!(kit.ops[2], KitOp::PlazaPad { .. }));
        assert!(matches!(kit.ops[3], KitOp::CurbProp { .. }));
        let KitOp::Crowd { seed_xor } = &kit.ops[6] else {
            panic!("town square crowd");
        };
        assert_eq!(*seed_xor, 1_397_839_186);
    }

    #[test]
    fn shipped_cactus_b_alias_prepared_props() {
        let library = shipped_library();
        let kit = library.get("cactus_b").expect("cactus_b alias");
        assert_eq!(kit.id, "cactus");
        assert_eq!(kit.aliases, ["cactus_b"]);
        let names: Vec<_> = kit.prepared_props().into_iter().map(|p| p.name).collect();
        assert_eq!(names, ["SaguaroA", "SaguaroB", "SaguaroC", "Sage", "Rock"]);
    }

    #[test]
    fn shipped_ruins_alias_temple_props_and_ops() {
        let library = shipped_library();
        let kit = library.get("ruins").expect("ruins alias");
        assert_eq!(kit.id, "temple");
        assert_eq!(kit.aliases, ["ruins"]);
        assert_eq!(kit.prepared_props().len(), 9);
        let arch = kit.props.iter().find(|p| p.name == "Arch").expect("arch");
        assert_eq!(arch.id, "pp_desert_arch");
        assert_eq!(arch.scale, 0.85);
        assert_eq!(kit.ops.len(), 2);
        assert!(matches!(kit.ops[0], KitOp::StoneWallRun { .. }));
        assert!(matches!(kit.ops[1], KitOp::StoneWallRun { .. }));
    }

    #[test]
    fn prepared_props_match_kit_props() {
        let library = shipped_library();
        for id in [
            "arch",
            "camp",
            "cactus",
            "ruin",
            "wreck",
            "hut",
            "sign",
            "waterfall",
            "sandstone_arch",
            "bunting",
            "redwood_grove",
            "abandoned_well",
        ] {
            let kit = library.get(id).expect("kit");
            let prepared = kit.prepared_props();
            assert_eq!(prepared.len(), kit.props.len());
            for (prep, raw) in prepared.iter().zip(kit.props.iter()) {
                assert_eq!(prep.name, raw.name);
                assert_eq!(prep.id, raw.id);
                assert_eq!(prep.x, raw.x);
                assert_eq!(prep.y, raw.y);
                assert_eq!(prep.z, raw.z);
                assert_eq!(prep.yaw, raw.yaw);
                assert_eq!(prep.scale, raw.scale);
            }
        }
    }
}
