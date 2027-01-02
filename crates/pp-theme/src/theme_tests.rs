use super::*;

#[test]
fn theme_names_are_file_stems() {
    assert!(is_theme_name("desert"));
    assert!(is_theme_name("alpine_2"));
    assert!(!is_theme_name(""));
    assert!(!is_theme_name("Desert"));
    assert!(!is_theme_name("../alpine"));
    assert!(!is_theme_name(&"a".repeat(33)));
}

#[test]
fn the_built_in_alpine_theme_loads_and_keeps_the_road_clear() {
    let theme = Theme::builtin();
    assert_eq!(theme.name, "alpine");
    assert!(
        theme
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    assert!(!theme.relief.terraced);
    assert!(theme.relief.amplitude_m > 100.0);
    assert!(theme.relief.wavelength_m >= 900.0);
    assert_eq!(theme.relief.valley_floor_m, Some(-1.5));
    assert!((theme.relief.foothill_rise_m - 140.0).abs() < 1.0e-4);
    assert_eq!(theme.label, "Alpine");
    assert_eq!(theme.climate.base, "temperate");
    assert_eq!(theme.climate.cold_above_m, Some(180.0));
    assert_eq!(theme.horizon.kind, "amphitheatre");
    assert_eq!(theme.horizon.hero_id, "pp_mount_penguin");
    assert!((theme.horizon.bearing_rad - 0.7).abs() < 0.001);
    assert_eq!(theme.water.dock_tree_id, "pp_willow_2");
    assert_eq!(theme.audio.ambience, "alpine");
    assert_eq!(theme.lint.max_straight_m, 950.0);
    assert!(!theme.landmarks.is_empty());
    assert_eq!(theme.landmarks[0].id, "village");
}

#[test]
fn a_missing_relief_section_uses_the_defaults() {
    let text = r#"{
            "name": "desert",
            "seed": 3,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "sand", "color": [0.8, 0.7, 0.4], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": []
        }"#;
    let parsed = Theme::parse(text).unwrap();
    assert!(!parsed.relief.terraced);
    assert!((parsed.relief.amplitude_m - crate::relief::Relief::default().amplitude_m).abs() < 1.0);
    assert_eq!(parsed.scatter.len(), 0);
    assert!(parsed.sky.panorama.is_empty());
    assert_eq!(parsed.climate.base, "hot");
    assert!(parsed.climate.snow_becomes_dust);
    assert_eq!(parsed.ground_style, "desert_sand");
    assert_eq!(parsed.horizon.kind, "mesa_volcano");
    assert!(parsed.horizon.has_volcano);
    assert_eq!(parsed.water.dock_tree_id, "pp_palm_oasis_2");
    assert_eq!(parsed.audio.ambience, "desert");
    assert_eq!(parsed.lint.max_straight_m, 2_500.0);
    assert!(parsed.landmarks.is_empty());
}

#[test]
fn an_old_backdrop_section_is_ignored() {
    let text = r#"{
            "name": "alpine",
            "seed": 1,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "meadow", "color": [0.3, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "backdrop": {"rings": 3, "style": "mesas", "height_m": [90.0, 200.0], "segments": 96},
            "scatter": []
        }"#;
    let parsed = Theme::parse(text).unwrap();
    assert!(!parsed.relief.terraced);
    assert!(parsed.relief.amplitude_m > 0.0);
}

#[test]
fn a_bad_theme_is_rejected_and_a_terrace_is_kept() {
    assert!(Theme::parse("{").is_err());
    assert!(Theme::parse(r#"{"name":" ","seed":1}"#).is_err());
    let theme = Theme::parse(include_str!("../../../godot/themes/desert.json")).unwrap();
    assert!(theme.relief.terraced);
}

#[test]
fn the_desert_file_is_a_mesa_theme_without_the_alpine_sky() {
    let theme = Theme::parse(include_str!("../../../godot/themes/desert.json")).unwrap();
    assert_eq!(theme.name, "desert");
    assert_eq!(theme.sky.panorama, "none");
    assert!(theme.relief.terraced);
    assert!(theme.relief.snow_line_m > 1_000.0);
    assert_eq!(theme.label, "Desert");
    assert_eq!(theme.climate.base, "hot");
    assert!(theme.climate.snow_becomes_dust);
    assert_eq!(theme.ground_style, "desert_sand");
    assert_eq!(theme.trail_tint, "desert");
    assert_eq!(theme.horizon.kind, "mesa_volcano");
    assert!(theme.horizon.has_volcano);
    assert_eq!(theme.water.dock_tree_id, "pp_palm_oasis_2");
    assert_eq!(theme.audio.ambience, "desert");
    assert_eq!(theme.lint.max_straight_m, 2_500.0);
    assert!(!theme.landmarks.is_empty());
    assert!(
        theme
            .ground
            .iter()
            .any(|layer| layer.texture == "ground_sand")
    );
    assert!(
        theme
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
}

#[test]
fn the_jungle_file_parses_and_keeps_the_road_clear() {
    let theme = Theme::parse(include_str!("../../../godot/themes/jungle.json")).unwrap();
    assert_eq!(theme.name, "jungle");
    assert!(!theme.scatter.is_empty());
    assert!(
        theme
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    assert!(theme.relief.snow_line_m > 1_000.0);
    assert_eq!(theme.label, "Jungle");
    assert_eq!(theme.climate.base, "hot");
    assert!(!theme.climate.snow_becomes_dust);
    assert_eq!(theme.ground_style, "jungle_canopy");
    assert_eq!(theme.horizon.kind, "amphitheatre");
    assert_eq!(theme.horizon.hero_id, "pp_jungle_hero_peak");
    assert!((theme.horizon.hero_scale - 3.8).abs() < 1e-5);
    assert_eq!(
        theme.horizon.massif_ids,
        ["pp_massif_jungle_spire", "pp_massif_jungle_ridge"]
    );
    assert_eq!(theme.water.dock_tree_id, "pp_jungle_dock_1");
    assert_eq!(theme.water.dock_tree_pair_id, "pp_jungle_dock_2");
    assert_eq!(theme.water.shore_reed_id, "pp_reeds");
    assert_eq!(theme.audio.ambience, "tropical");
    assert_eq!(theme.audio.wind_loop, "jungle-canopy");
    assert_eq!(theme.audio.extra_loop, "jungle-wildlife");
    assert_eq!(theme.lint.max_straight_m, 1_500.0);
    assert_eq!(theme.start_arch_id(), "pp_start_arch_jungle");
    assert!(
        theme
            .scatter
            .iter()
            .any(|layer| layer.ids == ["pp_jungle_1"])
    );
    assert!(
        theme
            .scatter
            .iter()
            .any(|layer| layer.ids == ["pp_jungle_3"])
    );
    assert_eq!(theme.landmarks.len(), 11);
    let ids: Vec<_> = theme.landmarks.iter().map(|row| row.id.as_str()).collect();
    assert_eq!(
        ids,
        [
            "jungle_stilt_village",
            "jungle_ruin",
            "jungle_temple_courtyard",
            "jungle_temple_avenue",
            "jungle_temple_sanctuary",
            "jungle_dock",
            "jungle_arch",
            "jungle_lookout",
            "jungle_shrine",
            "jungle_waterfall",
            "jungle_grove"
        ]
    );
    let dock = theme
        .landmarks
        .iter()
        .find(|landmark| landmark.id == "jungle_dock")
        .expect("jungle_dock landmark");
    assert!(!dock.enabled);
    assert!(
        theme
            .landmarks
            .iter()
            .all(|landmark| landmark.road_m >= ROAD_KEEP_OUT_M)
    );
    assert!((theme.atmosphere.ambient - 1.05).abs() < 1e-5);
    assert!((theme.atmosphere.valley_cloud_opacity - 0.46).abs() < 1e-5);
    assert!((theme.verge_color[0] - 0.56).abs() < 1e-5);
    assert!((theme.verge_color[1] - 0.31).abs() < 1e-5);
    assert!((theme.verge_color[2] - 0.19).abs() < 1e-5);
}

#[test]
fn farmland_theme_metadata_matches_today() {
    let theme = Theme::parse(include_str!("../../../godot/themes/farmland.json")).unwrap();
    assert_eq!(theme.name, "farmland");
    assert_eq!(theme.label, "Farmland");
    assert_eq!(theme.climate.base, "temperate");
    assert_eq!(theme.ground_style, "farmland_crops");
    assert_eq!(theme.horizon.kind, "none");
    assert_eq!(theme.lint.max_straight_m, 2_500.0);
    assert_eq!(theme.landmarks[0].id, "barn");
    assert!((theme.atmosphere.ambient - 0.90).abs() < 1e-5);
}

#[test]
fn a_partial_climate_block_keeps_the_name_defaults() {
    let text = r#"{
            "name": "alpine",
            "seed": 1,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "meadow", "color": [0.3, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": [],
            "climate": {"base": "temperate"}
        }"#;
    let parsed = Theme::parse(text).unwrap();
    assert_eq!(parsed.climate.cold_above_m, Some(180.0));
    assert!(!parsed.climate.snow_becomes_dust);
    assert_eq!(parsed.horizon.hero_id, "pp_mount_penguin");
}

#[test]
fn road_wear_defaults_validates_range_and_normalises() {
    let base = r#"{
            "name": "alpine",
            "seed": 1,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "meadow", "color": [0.3, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": []
        }"#;
    let defaulted = Theme::parse(base).unwrap();
    assert_eq!(defaulted.road_wear, DEFAULT_ROAD_WEAR);
    assert!((defaulted.road_wear_unit() - 4.0 / 9.0).abs() < 1e-5);

    let fresh = Theme::parse(&base.replace("\"scatter\": []", "\"scatter\": [], \"road_wear\": 1"))
        .unwrap();
    assert_eq!(fresh.road_wear, 1);
    assert!(fresh.road_wear_unit().abs() < 1e-5);

    let baked =
        Theme::parse(&base.replace("\"scatter\": []", "\"scatter\": [], \"road_wear\": 10"))
            .unwrap();
    assert_eq!(baked.road_wear, 10);
    assert!((baked.road_wear_unit() - 1.0).abs() < 1e-5);

    assert!(
        Theme::parse(&base.replace("\"scatter\": []", "\"scatter\": [], \"road_wear\": 0"))
            .is_err()
    );
    assert!(
        Theme::parse(&base.replace("\"scatter\": []", "\"scatter\": [], \"road_wear\": 11"))
            .is_err()
    );
}

#[test]
fn start_arch_id_defaults_and_accepts_theme_override() {
    let base = r#"{
            "name": "jungle",
            "seed": 5,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "floor", "color": [0.2, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": []
        }"#;
    let defaulted = Theme::parse(base).unwrap();
    assert_eq!(defaulted.start_arch_id, "pp_start_arch");
    assert_eq!(defaulted.start_arch_id(), "pp_start_arch");

    let custom = r#"{
            "name": "jungle",
            "seed": 5,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "floor", "color": [0.2, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": [],
            "start_arch_id": "pp_start_arch_jungle"
        }"#;
    let mut parsed = Theme::parse(custom).unwrap();
    assert_eq!(parsed.start_arch_id, "pp_start_arch_jungle");
    assert_eq!(parsed.start_arch_id(), "pp_start_arch_jungle");

    parsed.start_arch_id.clear();
    assert_eq!(parsed.start_arch_id(), "pp_start_arch");
}

#[test]
fn sign_style_defaults_and_accepts_theme_override() {
    let base = r#"{
            "name": "jungle",
            "seed": 5,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "floor", "color": [0.2, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": []
        }"#;
    let defaulted = Theme::parse(base).unwrap();
    assert_eq!(defaulted.sign_style, "wood");
    assert_eq!(defaulted.sign_style(), "wood");

    let bamboo = base.replace(
        "\"scatter\": []",
        "\"scatter\": [], \"sign_style\": \"bamboo\"",
    );
    let parsed = Theme::parse(&bamboo).unwrap();
    assert_eq!(parsed.sign_style, "bamboo");
    assert_eq!(parsed.sign_style(), "bamboo");

    let rock = base.replace(
        "\"scatter\": []",
        "\"scatter\": [], \"sign_style\": \"rock\"",
    );
    let parsed = Theme::parse(&rock).unwrap();
    assert_eq!(parsed.sign_style, "rock");
    assert_eq!(parsed.sign_style(), "rock");

    let mut cleared = Theme::parse(base).unwrap();
    cleared.sign_style.clear();
    assert_eq!(cleared.sign_style(), "wood");

    let blank = base.replace(
        "\"scatter\": []",
        "\"scatter\": [], \"sign_style\": \"   \"",
    );
    let parsed = Theme::parse(&blank).unwrap();
    assert_eq!(parsed.sign_style, "wood");
    assert_eq!(parsed.sign_style(), "wood");
}

#[test]
fn every_shipped_theme_sign_style_is_valid() {
    const VALID: &[&str] = &["wood", "bamboo", "rock", "coast", "wayfinder"];
    let themes_dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .join("godot/themes");
    let mut paths: Vec<_> = std::fs::read_dir(&themes_dir)
        .unwrap_or_else(|error| panic!("read {}: {error}", themes_dir.display()))
        .filter_map(|entry| entry.ok().map(|e| e.path()))
        .filter(|path| path.extension().and_then(|e| e.to_str()) == Some("json"))
        .collect();
    paths.sort();
    for path in paths {
        let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("theme");
        let text =
            std::fs::read_to_string(&path).unwrap_or_else(|error| panic!("{path:?}: {error}"));
        let theme = Theme::parse(&text).unwrap_or_else(|error| panic!("{stem}: {error}"));
        let style = theme.sign_style();
        assert!(
            VALID.contains(&style),
            "{stem} sign_style {style:?} is not one of {VALID:?}"
        );
    }
}

#[test]
fn deadwood_scatter_layers_match_the_manifest() {
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
    }
    let manifests_dir =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/assets/manifests");
    let mut names: Vec<_> = std::fs::read_dir(&manifests_dir)
        .unwrap_or_else(|error| panic!("manifests directory: {error}"))
        .filter_map(|entry| entry.ok())
        .map(|entry| entry.file_name().to_string_lossy().into_owned())
        .filter(|name| name.ends_with(".json"))
        .collect();
    names.sort();
    let mut manifest_ids = std::collections::HashSet::new();
    for name in names {
        let path = manifests_dir.join(&name);
        let text =
            std::fs::read_to_string(&path).unwrap_or_else(|error| panic!("{path:?}: {error}"));
        let manifest: Manifest =
            serde_json::from_str(&text).unwrap_or_else(|error| panic!("{path:?}: {error}"));
        for asset in manifest.assets {
            assert!(
                manifest_ids.insert(asset.id.clone()),
                "duplicate manifest id {} in {name}",
                asset.id
            );
        }
    }

    let themes = [
        ("alpine", include_str!("../../../godot/themes/alpine.json")),
        ("desert", include_str!("../../../godot/themes/desert.json")),
        (
            "farmland",
            include_str!("../../../godot/themes/farmland.json"),
        ),
    ];
    for (name, text) in themes {
        let theme = Theme::parse(text).unwrap_or_else(|error| panic!("{name}: {error}"));
        assert!(
            theme
                .scatter
                .iter()
                .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M),
            "{name} scatter must keep the road clear"
        );
        assert!(
            theme
                .scatter
                .iter()
                .any(|layer| { layer.ids.iter().any(|id| id.starts_with("pp_dead_tree_")) }),
            "{name} must scatter dead trees"
        );
        assert!(
            theme
                .scatter
                .iter()
                .any(|layer| { layer.ids.iter().any(|id| id.starts_with("pp_dead_bush_")) }),
            "{name} must scatter dead bushes"
        );
        for id in theme
            .scatter
            .iter()
            .flat_map(|layer| layer.ids.iter())
            .filter(|id| id.starts_with("pp_dead_"))
        {
            assert!(
                manifest_ids.contains(id.as_str()),
                "{name} references missing manifest id {id}"
            );
        }
    }

    let volcanic = Theme::parse(include_str!("../../../godot/themes/volcanic.json")).unwrap();
    assert_eq!(volcanic.ground_style, "cinder_ash");
    assert!(
        volcanic
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    for id in volcanic.scatter.iter().flat_map(|layer| layer.ids.iter()) {
        assert!(
            manifest_ids.contains(id.as_str()),
            "volcanic theme references missing manifest id {id}"
        );
    }
}

#[test]
fn coast_theme_and_tidewater_kits_resolve_every_asset_in_manifests() {
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
        path: String,
    }
    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let manifests_dir = repo_root.join("godot/assets/manifests");
    let mut manifest_paths = std::collections::HashMap::new();
    for entry in std::fs::read_dir(&manifests_dir).expect("manifests dir") {
        let entry = entry.expect("manifest entry");
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.ends_with(".json") {
            continue;
        }
        let text = std::fs::read_to_string(entry.path()).expect("read manifest");
        let manifest: Manifest = serde_json::from_str(&text).expect("parse manifest");
        for asset in manifest.assets {
            assert!(
                manifest_paths
                    .insert(asset.id.clone(), asset.path)
                    .is_none(),
                "duplicate manifest id {}",
                asset.id
            );
        }
    }

    let coast =
        Theme::parse(include_str!("../../../godot/themes/coast.json")).expect("coast theme");
    assert_eq!(coast.relief.valley_floor_m, None);
    assert_eq!(coast.ground_style, "coast_strand");
    assert_eq!(coast.horizon.kind, "sea");
    assert!(!coast.horizon.massif_ids.is_empty());
    assert!(coast.horizon.inner_ring > 0 && coast.horizon.outer_ring > 0);

    let mut required_ids: Vec<String> = Vec::new();
    for layer in &coast.scatter {
        assert!(
            !layer.ids.is_empty(),
            "coast scatter layer '{}' must name real models",
            layer.kind
        );
        if layer.kind == "tree" || layer.kind == "grass" {
            assert!(
                !layer.random_yaw,
                "wind-blown coast {} scatter ({:?}) must not use 360° random_yaw",
                layer.kind, layer.ids
            );
        }
        required_ids.extend(layer.ids.iter().cloned());
    }
    required_ids.extend(coast.horizon.massif_ids.iter().cloned());
    required_ids.push(coast.water.dock_tree_id.clone());
    required_ids.push(coast.water.shore_reed_id.clone());

    for kit_name in [
        "harbour_front.json",
        "beach_huts.json",
        "headland_rocks.json",
        "lighthouse.json",
    ] {
        let text = std::fs::read_to_string(repo_root.join("godot/kits").join(kit_name))
            .unwrap_or_else(|e| panic!("read kit {kit_name}: {e}"));
        let doc: serde_json::Value = serde_json::from_str(&text).expect("parse kit");
        if let Some(props) = doc.get("props").and_then(|v| v.as_array()) {
            for prop in props {
                if let Some(id) = prop.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
            }
        }
        if let Some(ops) = doc.get("ops").and_then(|v| v.as_array()) {
            for op in ops {
                if let Some(id) = op.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
                if let Some(variants) = op.get("variants").and_then(|v| v.as_array()) {
                    for group in variants {
                        if let Some(arr) = group.as_array() {
                            for item in arr {
                                if let Some(id) = item.get("id").and_then(|v| v.as_str()) {
                                    required_ids.push(id.to_owned());
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    for id in required_ids {
        let res_path = manifest_paths
            .get(&id)
            .unwrap_or_else(|| panic!("coast / tidewater asset '{id}' missing from manifests"));
        let rel = res_path
            .strip_prefix("res://")
            .unwrap_or_else(|| panic!("unexpected res path {res_path}"));
        let disk = repo_root.join("godot").join(rel);
        assert!(
            disk.is_file(),
            "manifest asset '{id}' missing on disk at {}",
            disk.display()
        );
    }
}

#[test]
fn gorge_theme_and_double_crossover_kits_resolve_every_asset_in_manifests() {
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
        path: String,
    }
    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let manifests_dir = repo_root.join("godot/assets/manifests");
    let mut manifest_paths = std::collections::HashMap::new();
    for entry in std::fs::read_dir(&manifests_dir).expect("manifests dir") {
        let entry = entry.expect("manifest entry");
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.ends_with(".json") {
            continue;
        }
        let text = std::fs::read_to_string(entry.path()).expect("read manifest");
        let manifest: Manifest = serde_json::from_str(&text).expect("parse manifest");
        for asset in manifest.assets {
            assert!(
                manifest_paths
                    .insert(asset.id.clone(), asset.path)
                    .is_none(),
                "duplicate manifest id {}",
                asset.id
            );
        }
    }

    let gorge =
        Theme::parse(include_str!("../../../godot/themes/gorge.json")).expect("gorge theme");
    assert_eq!(gorge.ground_style, "gorge_limestone");
    assert_eq!(gorge.horizon.kind, "ridge");
    assert_eq!(gorge.horizon.hero_id, "pp_ridge_hero_peak");
    assert!(!gorge.horizon.massif_ids.is_empty());
    assert!(gorge.horizon.inner_ring > 0 && gorge.horizon.outer_ring > 0);
    assert!(
        gorge
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    assert!(
        gorge
            .scatter
            .iter()
            .any(|layer| layer.min_road_m >= 100.0 && layer.max_road_m >= 400.0),
        "gorge theme must include a distant forest clump layer to avoid a hard tree cutoff"
    );
    for loop_id in [&gorge.audio.wind_loop, &gorge.audio.extra_loop] {
        let clip = repo_root
            .join("godot/assets/sfx")
            .join(format!("{loop_id}.ogg"));
        assert!(
            clip.is_file(),
            "gorge audio loop '{loop_id}' missing at {}",
            clip.display()
        );
    }

    let mut required_ids: Vec<String> = Vec::new();
    for layer in &gorge.scatter {
        assert!(
            !layer.ids.is_empty(),
            "gorge scatter layer '{}' must name real models",
            layer.kind
        );
        required_ids.extend(layer.ids.iter().cloned());
    }
    required_ids.push(gorge.horizon.hero_id.clone());
    required_ids.extend(gorge.horizon.massif_ids.iter().cloned());
    required_ids.push(gorge.water.dock_tree_id.clone());
    if !gorge.water.dock_tree_pair_id.is_empty() {
        required_ids.push(gorge.water.dock_tree_pair_id.clone());
    }
    required_ids.push(gorge.water.shore_reed_id.clone());

    for kit_name in [
        "gorge_mill.json",
        "gorge_oak.json",
        "gorge_pinnacle.json",
        "gorge_spur.json",
        "gorge_viaduct.json",
    ] {
        let text = std::fs::read_to_string(repo_root.join("godot/kits").join(kit_name))
            .unwrap_or_else(|e| panic!("read kit {kit_name}: {e}"));
        let doc: serde_json::Value = serde_json::from_str(&text).expect("parse kit");
        if let Some(props) = doc.get("props").and_then(|v| v.as_array()) {
            for prop in props {
                if let Some(id) = prop.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
            }
        }
    }

    for id in required_ids {
        let res_path = manifest_paths.get(&id).unwrap_or_else(|| {
            panic!("gorge / double_crossover asset '{id}' missing from manifests")
        });
        let rel = res_path
            .strip_prefix("res://")
            .unwrap_or_else(|| panic!("unexpected res path {res_path}"));
        let disk = repo_root.join("godot").join(rel);
        assert!(
            disk.is_file(),
            "manifest asset '{id}' missing on disk at {}",
            disk.display()
        );
    }
}

#[test]
fn volcanic_theme_and_crater_bore_kits_resolve_every_asset_in_manifests() {
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
        path: String,
    }
    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let manifests_dir = repo_root.join("godot/assets/manifests");
    let mut manifest_paths = std::collections::HashMap::new();
    for entry in std::fs::read_dir(&manifests_dir).expect("read manifests dir") {
        let path = entry.expect("dir entry").path();
        if path.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let text = std::fs::read_to_string(&path).expect("read manifest");
        let manifest: Manifest = serde_json::from_str(&text).expect("parse manifest");
        for asset in manifest.assets {
            manifest_paths.insert(asset.id, asset.path);
        }
    }

    let volcanic =
        Theme::parse(include_str!("../../../godot/themes/volcanic.json")).expect("volcanic theme");
    assert_eq!(volcanic.ground_style, "cinder_ash");
    assert_eq!(volcanic.horizon.kind, "mesa_volcano");
    assert_eq!(volcanic.horizon.hero_id, "pp_volcano_hero");
    assert!(volcanic.horizon.has_volcano);
    assert!(
        volcanic
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    for loop_id in [&volcanic.audio.wind_loop, &volcanic.audio.extra_loop] {
        let clip = repo_root
            .join("godot/assets/sfx")
            .join(format!("{loop_id}.ogg"));
        assert!(
            clip.is_file(),
            "volcanic audio loop '{loop_id}' missing at {}",
            clip.display()
        );
    }

    let desert =
        Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
    assert_eq!(desert.horizon.hero_id, "pp_volcano_desert");

    let mut required_ids: Vec<String> = Vec::new();
    for layer in &volcanic.scatter {
        assert!(
            !layer.ids.is_empty(),
            "volcanic scatter layer '{}' must name real models",
            layer.kind
        );
        required_ids.extend(layer.ids.iter().cloned());
    }
    required_ids.push(volcanic.horizon.hero_id.clone());
    required_ids.push(desert.horizon.hero_id.clone());
    required_ids.push(volcanic.water.dock_tree_id.clone());
    required_ids.push(volcanic.water.shore_reed_id.clone());
    for cliff_tex in [
        "cliff_granite",
        "cliff_sandstone",
        "cliff_karst",
        "cliff_basalt",
    ] {
        required_ids.push(cliff_tex.to_owned());
    }

    for kit_name in [
        "cinder_cone.json",
        "cinder_field.json",
        "cinder_blocks.json",
        "crater_rim.json",
        "rim_cairn.json",
        "crater_observatory.json",
        "sign.json",
    ] {
        let text = std::fs::read_to_string(repo_root.join("godot/kits").join(kit_name))
            .unwrap_or_else(|e| panic!("read kit {kit_name}: {e}"));
        let doc: serde_json::Value = serde_json::from_str(&text).expect("parse kit");
        if let Some(props) = doc.get("props").and_then(|v| v.as_array()) {
            for prop in props {
                if let Some(id) = prop.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
            }
        }
    }

    for id in required_ids {
        let res_path = manifest_paths.get(&id).unwrap_or_else(|| {
            panic!("volcanic / crater_bore asset '{id}' missing from manifests")
        });
        let rel = res_path
            .strip_prefix("res://")
            .unwrap_or_else(|| panic!("unexpected res path {res_path}"));
        let disk = repo_root.join("godot").join(rel);
        assert!(
            disk.is_file(),
            "manifest asset '{id}' missing on disk at {}",
            disk.display()
        );
    }
}

#[test]
fn fjord_theme_and_fjord_shelf_kits_resolve_every_asset_in_manifests() {
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
        path: String,
    }
    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let manifests_dir = repo_root.join("godot/assets/manifests");
    let mut manifest_paths = std::collections::HashMap::new();
    for entry in std::fs::read_dir(&manifests_dir).expect("read manifests dir") {
        let path = entry.expect("dir entry").path();
        if path.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let text = std::fs::read_to_string(&path).expect("read manifest");
        let manifest: Manifest = serde_json::from_str(&text).expect("parse manifest");
        for asset in manifest.assets {
            assert!(
                manifest_paths
                    .insert(asset.id.clone(), asset.path)
                    .is_none(),
                "duplicate manifest id {}",
                asset.id
            );
        }
    }

    let fjord =
        Theme::parse(include_str!("../../../godot/themes/fjord.json")).expect("fjord theme");
    assert_eq!(fjord.ground_style, "fjord_turf");
    assert_eq!(fjord.horizon.kind, "fjord");
    assert_eq!(fjord.horizon.hero_id, "pp_fjord_hero_wall");
    assert_eq!(fjord.horizon.massif_ids, ["pp_massif_fjord_wall"]);
    assert_eq!(fjord.climate.cold_above_m, Some(0.0));
    assert!(
        fjord
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );
    for loop_id in [&fjord.audio.wind_loop, &fjord.audio.extra_loop] {
        let clip = repo_root
            .join("godot/assets/sfx")
            .join(format!("{loop_id}.ogg"));
        assert!(
            clip.is_file(),
            "fjord audio loop '{loop_id}' missing at {}",
            clip.display()
        );
    }

    let mut required_ids: Vec<String> = Vec::new();
    for layer in &fjord.scatter {
        assert!(
            !layer.ids.is_empty(),
            "fjord scatter layer '{}' must name real models",
            layer.kind
        );
        required_ids.extend(layer.ids.iter().cloned());
    }
    required_ids.push(fjord.horizon.hero_id.clone());
    required_ids.extend(fjord.horizon.massif_ids.iter().cloned());
    required_ids.push(fjord.water.dock_tree_id.clone());
    if !fjord.water.dock_tree_pair_id.is_empty() {
        required_ids.push(fjord.water.dock_tree_pair_id.clone());
    }
    required_ids.push(fjord.water.shore_reed_id.clone());

    for kit_name in [
        "ferry_village.json",
        "fjord_boathouse.json",
        "turf_hamlet.json",
        "turf_bothy.json",
        "harbour_light.json",
        "fjord_stacks.json",
    ] {
        let text = std::fs::read_to_string(repo_root.join("godot/kits").join(kit_name))
            .unwrap_or_else(|e| panic!("read kit {kit_name}: {e}"));
        let doc: serde_json::Value = serde_json::from_str(&text).expect("parse kit");
        if let Some(props) = doc.get("props").and_then(|v| v.as_array()) {
            for prop in props {
                if let Some(id) = prop.get("id").and_then(|v| v.as_str()) {
                    assert!(
                        !matches!(
                            id,
                            "pp_house_1"
                                | "pp_house_2"
                                | "pp_hut"
                                | "pp_lookout_tower"
                                | "pp_pine_2"
                                | "pp_pine_3"
                        ),
                        "fjord kit {kit_name} must not use alpine/desert placeholder '{id}'"
                    );
                    required_ids.push(id.to_owned());
                }
            }
        }
        if let Some(ops) = doc.get("ops").and_then(|v| v.as_array()) {
            for op in ops {
                if let Some(id) = op.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
                if let Some(variants) = op.get("variants").and_then(|v| v.as_array()) {
                    for group in variants {
                        if let Some(arr) = group.as_array() {
                            for item in arr {
                                if let Some(id) = item.get("id").and_then(|v| v.as_str()) {
                                    assert!(
                                        !id.starts_with("pp_pine_"),
                                        "fjord kit {kit_name} must not use alpine pine '{id}'"
                                    );
                                    required_ids.push(id.to_owned());
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    for id in required_ids {
        let res_path = manifest_paths
            .get(&id)
            .unwrap_or_else(|| panic!("fjord / fjord_shelf asset '{id}' missing from manifests"));
        let rel = res_path
            .strip_prefix("res://")
            .unwrap_or_else(|| panic!("unexpected res path {res_path}"));
        let disk = repo_root.join("godot").join(rel);
        assert!(
            disk.is_file(),
            "manifest asset '{id}' missing on disk at {}",
            disk.display()
        );
    }
}

#[test]
fn vineyard_theme_and_kits_reference_registered_vineyard_assets() {
    #[derive(serde::Deserialize)]
    struct ManifestAsset {
        id: String,
        path: String,
    }
    #[derive(serde::Deserialize)]
    struct Manifest {
        assets: Vec<ManifestAsset>,
    }

    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(|p| p.parent())
        .expect("workspace root");
    let manifests_dir = repo_root.join("godot/assets/manifests");
    let mut manifest_paths = std::collections::HashMap::new();
    for entry in std::fs::read_dir(&manifests_dir).expect("read manifests dir") {
        let path = entry.expect("manifest entry").path();
        if path.extension().and_then(|s| s.to_str()) != Some("json") {
            continue;
        }
        let text = std::fs::read_to_string(&path).expect("read manifest");
        let manifest: Manifest = serde_json::from_str(&text).expect("parse manifest");
        for asset in manifest.assets {
            assert!(
                manifest_paths
                    .insert(asset.id.clone(), asset.path)
                    .is_none(),
                "duplicate manifest id {}",
                asset.id
            );
        }
    }

    let vineyard =
        Theme::parse(include_str!("../../../godot/themes/vineyard.json")).expect("vineyard theme");
    assert_eq!(vineyard.ground_style, "vineyard_rows");
    assert_eq!(vineyard.horizon.kind, "ridge");
    assert_eq!(vineyard.horizon.hero_id, "pp_ridge_hero_peak");
    assert_eq!(vineyard.lint.max_straight_m, 1400.0);
    assert!(
        vineyard
            .scatter
            .iter()
            .all(|layer| layer.min_road_m >= ROAD_KEEP_OUT_M)
    );

    let forbidden = [
        "pp_wheat",
        "pp_house_1",
        "pp_house_2",
        "pp_farmhouse",
        "pp_church",
        "pp_winery",
        "pp_fountain",
        "pp_alpine_chapel",
    ];
    let mut required_ids: Vec<String> = Vec::new();
    for layer in &vineyard.scatter {
        assert!(!layer.ids.is_empty());
        for id in &layer.ids {
            assert!(
                !forbidden.contains(&id.as_str()),
                "vineyard scatter must not use forbidden placeholder '{id}'"
            );
        }
        required_ids.extend(layer.ids.iter().cloned());
    }
    required_ids.push(vineyard.horizon.hero_id.clone());
    required_ids.extend(vineyard.horizon.massif_ids.iter().cloned());
    required_ids.push(vineyard.water.dock_tree_id.clone());
    if !vineyard.water.dock_tree_pair_id.is_empty() {
        required_ids.push(vineyard.water.dock_tree_pair_id.clone());
    }
    required_ids.push(vineyard.water.shore_reed_id.clone());

    for kit_name in [
        "vineyard_village.json",
        "vineyard_church.json",
        "vineyard_chapel.json",
        "vineyard_winery.json",
        "cypress_allee.json",
    ] {
        let text = std::fs::read_to_string(repo_root.join("godot/kits").join(kit_name))
            .unwrap_or_else(|e| panic!("read kit {kit_name}: {e}"));
        let doc: serde_json::Value = serde_json::from_str(&text).expect("parse kit");
        if let Some(props) = doc.get("props").and_then(|v| v.as_array()) {
            for prop in props {
                if let Some(id) = prop.get("id").and_then(|v| v.as_str()) {
                    assert!(
                        !forbidden.contains(&id),
                        "vineyard kit {kit_name} must not use placeholder '{id}'"
                    );
                    required_ids.push(id.to_owned());
                }
            }
        }
    }

    for id in required_ids {
        let res_path = manifest_paths
            .get(&id)
            .unwrap_or_else(|| panic!("vineyard asset '{id}' missing from manifests"));
        let rel = res_path
            .strip_prefix("res://")
            .unwrap_or_else(|| panic!("unexpected res path {res_path}"));
        let disk = repo_root.join("godot").join(rel);
        assert!(
            disk.is_file(),
            "manifest asset '{id}' missing on disk at {}",
            disk.display()
        );
    }
}

#[test]
fn every_shipped_theme_stem_loads_from_embed_and_from_stem() {
    let themes_dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .join("godot/themes");
    let mut stems: Vec<String> = std::fs::read_dir(&themes_dir)
        .unwrap_or_else(|error| panic!("read {}: {error}", themes_dir.display()))
        .filter_map(|entry| {
            let entry = entry.ok()?;
            let path = entry.path();
            if path.extension()? != "json" {
                return None;
            }
            Some(path.file_stem()?.to_str()?.to_owned())
        })
        .collect();
    stems.sort();
    assert!(
        !stems.is_empty(),
        "expected at least one theme JSON under {}",
        themes_dir.display()
    );
    for stem in stems {
        let json = Theme::shipped_json(&stem).unwrap_or_else(|| panic!("missing embed for {stem}"));
        Theme::parse(json).unwrap_or_else(|error| panic!("shipped_json for {stem}: {error}"));
        let loaded =
            Theme::from_stem(&stem).unwrap_or_else(|| panic!("from_stem failed for {stem}"));
        assert_eq!(loaded.name, stem);
    }
}

#[test]
fn unknown_or_invalid_stems_do_not_load() {
    assert!(Theme::from_stem("").is_none());
    assert!(Theme::from_stem("Desert").is_none());
    assert!(Theme::from_stem("../alpine").is_none());
    assert!(Theme::from_stem("missing_biome").is_none());
    assert!(Theme::shipped_json("missing_biome").is_none());
}

#[test]
fn salt_theme_and_kits_reference_registered_salt_assets() {
    let manifest_dir =
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/assets/manifests");
    let mut manifest_ids = std::collections::HashSet::new();
    for entry in std::fs::read_dir(&manifest_dir).expect("read manifests") {
        let path = entry.expect("entry").path();
        if path.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let doc: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&path).expect("read manifest"))
                .expect("parse manifest");
        if let Some(assets) = doc.get("assets").and_then(|v| v.as_array()) {
            for asset in assets {
                if let Some(id) = asset.get("id").and_then(|v| v.as_str()) {
                    manifest_ids.insert(id.to_owned());
                }
            }
        }
    }

    let salt = Theme::parse(include_str!("../../../godot/themes/salt.json")).expect("salt theme");
    assert_eq!(salt.ground_style, "salt_playa");
    assert_eq!(salt.horizon.kind, "mesa_volcano");
    assert!(
        !salt.horizon.has_volcano,
        "salt theme horizon stays pure mesa"
    );
    assert_eq!(salt.lint.max_straight_m, 2500.0);
    assert!(
        salt.landmarks.iter().all(|l| !l.enabled),
        "salt theme disables auto-landmarks so Salt Basin's pinned landmarks stay curated"
    );

    let mut required_ids: Vec<String> = Vec::new();
    for layer in &salt.scatter {
        assert!(!layer.ids.is_empty());
        required_ids.extend(layer.ids.iter().cloned());
    }
    assert!(
        required_ids.iter().any(|id| id == "pp_salt_crust"),
        "salt scatter must include pp_salt_crust"
    );
    assert!(
        required_ids.iter().any(|id| id == "pp_playa_cairn"),
        "salt scatter must include pp_playa_cairn"
    );

    let kits_dir = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits");
    for kit_name in ["playa_cairn.json", "salt_works.json"] {
        let kit: serde_json::Value = serde_json::from_str(
            &std::fs::read_to_string(kits_dir.join(kit_name)).expect("read salt kit"),
        )
        .expect("parse salt kit");
        for prop in kit
            .get("props")
            .and_then(|v| v.as_array())
            .expect("kit props")
        {
            let id = prop.get("id").and_then(|v| v.as_str()).expect("prop id");
            required_ids.push(id.to_owned());
        }
    }
    assert!(
        required_ids.iter().any(|id| id == "pp_salt_works"),
        "salt_works kit must place pp_salt_works"
    );
    required_ids.push("road_salt".to_owned());

    for id in required_ids {
        assert!(
            manifest_ids.contains(&id),
            "salt / salt_basin asset '{id}' missing from manifests"
        );
    }
}

#[test]
fn harbour_theme_and_kits_reference_registered_harbour_assets() {
    let manifest_dir =
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/assets/manifests");
    let mut manifest_ids = std::collections::HashSet::new();
    for entry in std::fs::read_dir(&manifest_dir).expect("read manifests") {
        let path = entry.expect("entry").path();
        if path.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let doc: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&path).expect("read manifest"))
                .expect("parse manifest");
        if let Some(assets) = doc.get("assets").and_then(|v| v.as_array()) {
            for asset in assets {
                if let Some(id) = asset.get("id").and_then(|v| v.as_str()) {
                    manifest_ids.insert(id.to_owned());
                }
            }
        }
    }

    let harbour =
        Theme::parse(include_str!("../../../godot/themes/harbour.json")).expect("harbour theme");
    assert_eq!(harbour.ground_style, "harbour_quay");
    assert_eq!(harbour.horizon.kind, "sea");
    assert!(
        !harbour.horizon.massif_ids.is_empty(),
        "harbour theme must configure coastal horizon massifs"
    );
    assert_eq!(harbour.water.dock_tree_id, "pp_harbour_lime_1");

    let mut required_ids: Vec<String> = Vec::new();
    required_ids.push(harbour.water.dock_tree_id.clone());
    required_ids.extend(harbour.horizon.massif_ids.iter().cloned());
    for layer in &harbour.scatter {
        assert!(!layer.ids.is_empty());
        required_ids.extend(layer.ids.iter().cloned());
    }
    assert!(
        required_ids.iter().any(|id| id == "pp_harbour_lime_1"),
        "harbour scatter must include pp_harbour_lime_1"
    );

    let kits_dir = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits");
    for kit_name in [
        "harbour_warehouse.json",
        "harbour_crane.json",
        "fish_market.json",
        "harbour_beacon.json",
    ] {
        let kit: serde_json::Value = serde_json::from_str(
            &std::fs::read_to_string(kits_dir.join(kit_name)).expect("read harbour kit"),
        )
        .expect("parse harbour kit");
        for prop in kit
            .get("props")
            .and_then(|v| v.as_array())
            .expect("kit props")
        {
            let id = prop.get("id").and_then(|v| v.as_str()).expect("prop id");
            required_ids.push(id.to_owned());
        }
        if let Some(ops) = kit.get("ops").and_then(|v| v.as_array()) {
            for op in ops {
                if let Some(id) = op.get("id").and_then(|v| v.as_str()) {
                    required_ids.push(id.to_owned());
                }
                if let Some(variants) = op.get("variants").and_then(|v| v.as_array()) {
                    for group in variants {
                        if let Some(items) = group.as_array() {
                            for item in items {
                                if let Some(id) = item.get("id").and_then(|v| v.as_str()) {
                                    required_ids.push(id.to_owned());
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    for expected in [
        "pp_harbour_warehouse",
        "pp_harbour_crane",
        "pp_fish_market",
        "pp_harbour_beacon",
        "pp_cargo_bollard",
        "pp_harbour_lime_1",
    ] {
        assert!(
            required_ids.iter().any(|id| id == expected),
            "harbour theme/kits should reference {expected}"
        );
    }

    for id in required_ids {
        assert!(
            manifest_ids.contains(&id),
            "harbour / harbour_crit asset '{id}' missing from manifests"
        );
    }
}

#[test]
fn builtin_is_still_alpine() {
    let theme = Theme::builtin();
    assert_eq!(theme.name, "alpine");
    assert_eq!(
        Theme::from_stem("alpine").map(|t| t.label),
        Some(theme.label.clone())
    );
}

#[test]
fn is_valid_music_spec_accepts_granular_legacy_and_silent() {
    for mood in [
        "still", "village", "bright", "whimsy", "cruise", "drive", "heroic", "chase", "void",
    ] {
        assert!(is_valid_music_spec(mood), "{mood}");
        assert!(
            is_valid_music_spec(&mood.to_uppercase()),
            "{mood} uppercase"
        );
    }
    assert!(is_valid_music_spec("bright,cruise,drive"));
    assert!(is_valid_music_spec("silent"));
    assert!(is_valid_music_spec("SILENT"));
    assert!(is_valid_music_spec("solitary"));
    assert!(is_valid_music_spec("Cruising"));
    assert!(is_valid_music_spec("energetic"));
    assert!(is_valid_music_spec("track:battle-theme-a.mp3"));
    assert!(is_valid_music_spec("track:snowfall.ogg"));
    assert!(is_valid_music_spec("track:foo.WAV"));
    assert!(is_valid_music_spec("TRACK:ride.mp3"));
}

#[test]
fn is_valid_music_spec_rejects_unknown_empty_and_mixed_special() {
    assert!(!is_valid_music_spec(""));
    assert!(!is_valid_music_spec("   "));
    assert!(!is_valid_music_spec("unknown"));
    assert!(!is_valid_music_spec("still,unknown"));
    assert!(!is_valid_music_spec("silent,still"));
    assert!(!is_valid_music_spec("solitary,bright"));
    assert!(!is_valid_music_spec("bright,"));
    assert!(!is_valid_music_spec("track:"));
    assert!(!is_valid_music_spec("track:a/b.mp3"));
    assert!(!is_valid_music_spec("track:../a.mp3"));
    assert!(!is_valid_music_spec("track:.mp3"));
    assert!(!is_valid_music_spec("track:song.flac"));
    assert!(!is_valid_music_spec("track:a.mp3,village"));
}

#[test]
fn validate_music_altitude_bands_checks_bounds_and_music() {
    assert!(validate_music_altitude_bands(&[]).is_ok());
    assert!(
        validate_music_altitude_bands(&[MusicAltitudeBand {
            min_m: None,
            max_m: Some(100.0),
            music: "cruise".to_owned(),
        },])
        .is_ok()
    );
    assert!(
        validate_music_altitude_bands(&[MusicAltitudeBand {
            min_m: Some(100.0),
            max_m: Some(100.0),
            music: "cruise".to_owned(),
        },])
        .is_err()
    );
    assert!(
        validate_music_altitude_bands(&[MusicAltitudeBand {
            min_m: Some(f32::NAN),
            max_m: None,
            music: "cruise".to_owned(),
        },])
        .is_err()
    );
    assert!(
        validate_music_altitude_bands(&[MusicAltitudeBand {
            min_m: None,
            max_m: Some(f32::INFINITY),
            music: "cruise".to_owned(),
        },])
        .is_err()
    );
    assert!(
        validate_music_altitude_bands(&[MusicAltitudeBand {
            min_m: None,
            max_m: Some(50.0),
            music: "not-a-mood".to_owned(),
        },])
        .is_err()
    );
}

#[test]
fn alpine_and_volcanic_shipped_themes_carry_music_altitude_bands() {
    let alpine = Theme::parse(include_str!("../../../godot/themes/alpine.json")).unwrap();
    assert_eq!(alpine.audio.music_altitude.len(), 3);
    assert_eq!(alpine.audio.music_altitude[0].music, "bright,cruise");
    assert_eq!(alpine.audio.music_altitude[0].max_m, Some(180.0));
    assert_eq!(alpine.audio.music_altitude[2].music, "still");
    assert_eq!(alpine.audio.music_altitude[2].min_m, Some(540.0));

    let volcanic = Theme::parse(include_str!("../../../godot/themes/volcanic.json")).unwrap();
    assert_eq!(volcanic.audio.music_altitude.len(), 3);
    assert_eq!(volcanic.audio.music_altitude[1].music, "drive,heroic");
    assert_eq!(volcanic.audio.music_altitude[2].music, "chase");

    let desert = Theme::parse(include_str!("../../../godot/themes/desert.json")).unwrap();
    assert!(desert.audio.music_altitude.is_empty());
}

#[test]
fn theme_parse_rejects_invalid_audio_music_altitude() {
    let base = r#"{
            "name": "alpine",
            "seed": 1,
            "sky": {"top": [1,1,1], "horizon": [1,1,1], "ground_horizon": [1,1,1], "ground_bottom": [1,1,1], "curve": 0.1, "energy": 1.0},
            "sun": {"pitch": -20.0, "yaw": 10.0, "energy": 1.0, "color": [1,1,1], "shadow_distance": 100.0},
            "fog": {"density": 0.001, "aerial": 0.1, "color": [1,1,1], "energy": 1.0},
            "ground": [{"name": "meadow", "color": [0.3, 0.5, 0.2], "altitude": [0.0, 10.0], "slope": [0.0, 1.0], "blend": 1.0}],
            "scatter": [],
            "audio": {
                "music_altitude": [
                    {"max_m": 100.0, "music": "silent,still"}
                ]
            }
        }"#;
    assert!(Theme::parse(base).is_err());
}
