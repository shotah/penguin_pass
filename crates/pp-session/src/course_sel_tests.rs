use super::*;
use std::time::Instant;

#[test]
fn reverse_label_and_build_flip_penguin_pass() {
    let choice = CourseChoice::json_route("penguin_pass");
    assert_eq!(choice.label(), "Penguin Pass");
    assert_eq!(choice.label_with_direction(false), "Penguin Pass");
    assert_eq!(choice.label_with_direction(true), "Penguin Pass (Reverse)");
    let forward = build_course_dir(&choice, false, &[]).expect("forward");
    let backward = build_course_dir(&choice, true, &[]).expect("reverse");
    assert!(!forward.is_reversed());
    assert!(backward.is_reversed());
    let length = forward.length_m();
    let sample = length * 0.37;
    let mirrored = (length - sample).rem_euclid(length);
    let gap = (backward.elevation_at(sample) - forward.elevation_at(mirrored)).abs();
    assert!(gap < 1.0e-3_f32, "{gap}");
}

#[test]
fn fresh_catalog_cost() {
    let started = Instant::now();
    let catalog = build_default_catalog();
    let elapsed = started.elapsed();
    eprintln!("CATALOG_BUILD {elapsed:?}");
    let expected_len = default_catalog_route_ids().len() + 2;
    assert_eq!(catalog.len(), expected_len);
    assert_eq!(catalog[0].name, "Penguin Pass");
    assert_eq!(catalog[1].name, "Millbrook Crossing");
    assert_eq!(catalog[2].name, "Redrock Caldera");
    assert_eq!(catalog[3].name, "Random closed loop");
    assert!(catalog[3].generator_card);
    assert_eq!(catalog[3].theme, "alpine");
    assert_eq!(catalog[4].name, "Endless Road");
    assert_eq!(catalog[5].name, "Lonely Road");
    assert_eq!(catalog[5].theme, "farmland");
    assert_eq!(catalog[6].name, "Welcome to the Jungle");
    assert_eq!(catalog[6].theme, "jungle");
    assert_eq!(catalog[7].name, "Tuning Loop");
    assert_eq!(catalog[7].theme, "farmland");
    assert!(
        catalog
            .iter()
            .any(|row| row.choice.route_id() == Some("harbour_crit") && row.theme == "harbour")
    );
    assert!(catalog.iter().all(|row| !row.name.starts_with("Rolling 5")));
    for option in &catalog {
        eprintln!(
            "CATALOG_ROW {} len {:.1} ascent {:.1} grade {:.2}..{:.2} theme {} points {}",
            option.name,
            option.length_m,
            option.ascent_m,
            option.min_grade_pct,
            option.max_grade_pct,
            option.theme,
            option.profile.len()
        );
        assert!(option.profile.len() <= 64);
    }
}

#[test]
fn catalog_descriptions_and_maps() {
    let catalog = build_default_catalog();
    for option in &catalog {
        assert!(!option.description.is_empty());
        assert!(option.map_points.len() >= 16);
        for &(x, z) in &option.map_points {
            assert!((0.0..=1.0).contains(&x), "{x}");
            assert!((0.0..=1.0).contains(&z), "{z}");
        }
    }
}

#[test]
fn course_mood_names_match_playlists() {
    assert_eq!(
        CourseChoice::json_route("lonely_road").mood_name(),
        "solitary"
    );
    assert_eq!(
        CourseChoice::json_route("penguin_pass").mood_name(),
        "energetic"
    );
    assert_eq!(
        CourseChoice::generated_v1(TerrainPreset::Mountain, 10, 11).mood_name(),
        "energetic"
    );
    for terrain in [
        TerrainPreset::Desert,
        TerrainPreset::Flat,
        TerrainPreset::Rolling,
    ] {
        assert_eq!(
            CourseChoice::generated_v1(terrain, 10, 1).mood_name(),
            "cruising"
        );
    }
}

#[test]
fn custom_route_serializes_as_plain_id() {
    let custom = CourseChoice::Custom {
        id: "valley_loop".to_owned(),
    };
    let value = toml::Value::try_from(&custom).expect("serialize");
    assert_eq!(value.as_str(), Some("valley_loop"));
    let back = CourseChoice::from_toml(&value).expect("parse");
    assert_eq!(back, custom);
    assert!(CourseChoice::from_toml(&toml::Value::String("bad id".to_owned())).is_none());
}

#[test]
fn endless_choice_labels_reroll_and_toml() {
    let choice = CourseChoice::Endless { seed: 7 };
    assert_eq!(choice.label(), "Endless Road");
    assert!(choice.is_solitary());
    assert!(choice.is_rerollable());
    assert_eq!(choice.theme_name(), "alpine");
    assert_eq!(choice.mood_name(), "cruising");
    assert!(choice.route_id().is_none());
    let value = toml::Value::try_from(&choice).expect("serialize");
    let table = value.as_table().expect("table");
    assert_eq!(
        table.get("endless").and_then(toml::Value::as_bool),
        Some(true)
    );
    assert_eq!(table.get("seed").and_then(toml::Value::as_integer), Some(7));
    let back = CourseChoice::from_toml(&value).expect("parse");
    assert_eq!(back, choice);
}

#[test]
fn build_road_endless_has_no_course_length() {
    let choice = CourseChoice::Endless { seed: 3 };
    let built = build_road(&choice, false, &[]).expect("endless");
    let BuiltRoad::Endless { route, .. } = built else {
        panic!("expected endless");
    };
    assert!(route.length_m().is_none());
    assert!(!route.wraps());
}

#[test]
fn rolling_trail_serializes_and_has_no_bots() {
    let choice = CourseChoice::trail_v1(TerrainPreset::Rolling, 10, 13);
    assert_eq!(choice.label(), "Rolling gravel 10 km");
    assert_eq!(choice.mood_name(), "cruising");
    let value = toml::Value::try_from(&choice).expect("serialize");
    let table = value.as_table().expect("table");
    assert_eq!(
        table.get("kind").and_then(toml::Value::as_str),
        Some("trail")
    );
    let back = CourseChoice::from_toml(&value).expect("parse");
    assert_eq!(back, choice);
    let course = build_course(&choice, &[]).expect("rolling gravel");
    assert!(course.is_trail());
    assert!(!course.bots());
}

#[test]
fn prepare_road_wraps_built_road() {
    let pass = prepare_road(&CourseChoice::json_route("penguin_pass"), false, &[]).expect("pass");
    assert!(pass.course().is_some());
    assert!(!pass.is_endless());
    assert_eq!(pass.theme_name(), "alpine");
    let endless = prepare_road(&CourseChoice::Endless { seed: 2 }, false, &[]).expect("endless");
    assert!(endless.endless_route().is_some());
    assert!(endless.is_endless());
}

#[test]
fn lonely_road_serializes_and_flags() {
    let lonely = CourseChoice::json_route("lonely_road");
    assert!(lonely.is_solitary());
    assert!(!lonely.is_rerollable());
    assert!(!CourseChoice::json_route("penguin_pass").is_solitary());
    let lonely_course = build_course(&lonely, &[]).expect("lonely road");
    assert!(!lonely_course.bots());
    assert!(CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1).is_rerollable());

    let value = toml::Value::try_from(&lonely).expect("serialize");
    assert_eq!(value.as_str(), Some("lonely_road"));
    let back = CourseChoice::from_toml(&value).expect("parse");
    assert_eq!(back, lonely);
    assert_eq!(back.theme_name(), "farmland");
}

#[test]
fn json_route_helpers_keep_settings_strings() {
    let pass = CourseChoice::json_route("penguin_pass");
    assert_eq!(pass.route_id(), Some("penguin_pass"));
    assert!(pass.is_json_route());
    assert_eq!(
        pass,
        CourseChoice::Custom {
            id: "penguin_pass".to_owned(),
        }
    );
    assert_eq!(
        CourseChoice::json_route("lonely_road").route_id(),
        Some("lonely_road")
    );
    assert_eq!(
        CourseChoice::json_route("millbrook_crossing").route_id(),
        Some("millbrook_crossing")
    );
    assert_eq!(
        CourseChoice::json_route("redrock_caldera").route_id(),
        Some("redrock_caldera")
    );
    assert!(!CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1).is_json_route());
    assert!(!CourseChoice::Endless { seed: 1 }.is_json_route());

    let loaded = CourseChoice::from_toml(&toml::Value::String("penguin_pass".to_owned()))
        .expect("penguin_pass");
    assert_eq!(loaded, CourseChoice::json_route("penguin_pass"));
    assert_eq!(
        CourseChoice::from_toml(&toml::Value::String("lonely_road".to_owned())),
        Some(CourseChoice::json_route("lonely_road"))
    );
    assert_eq!(
        CourseChoice::from_toml(&toml::Value::String("millbrook_crossing".to_owned())),
        Some(CourseChoice::json_route("millbrook_crossing"))
    );
    assert_eq!(
        CourseChoice::from_toml(&toml::Value::String("redrock_caldera".to_owned())),
        Some(CourseChoice::json_route("redrock_caldera"))
    );

    let penguin = toml::Value::try_from(&pass).expect("serialize");
    assert_eq!(penguin.as_str(), Some("penguin_pass"));
    let lonely = toml::Value::try_from(CourseChoice::json_route("lonely_road")).expect("serialize");
    assert_eq!(lonely.as_str(), Some("lonely_road"));
    let millbrook =
        toml::Value::try_from(CourseChoice::json_route("millbrook_crossing")).expect("serialize");
    assert_eq!(millbrook.as_str(), Some("millbrook_crossing"));
    let redrock =
        toml::Value::try_from(CourseChoice::json_route("redrock_caldera")).expect("serialize");
    assert_eq!(redrock.as_str(), Some("redrock_caldera"));
    let json_pass = toml::Value::try_from(&pass).expect("serialize json");
    assert_eq!(json_pass.as_str(), Some("penguin_pass"));

    let defaults = default_choices();
    assert_eq!(defaults[0], CourseChoice::json_route("penguin_pass"));
    assert_eq!(defaults[1], CourseChoice::json_route("millbrook_crossing"));
    assert_eq!(defaults[2], CourseChoice::json_route("redrock_caldera"));
    assert_eq!(defaults[3], CourseChoice::catalog_generator());
    assert_eq!(defaults[4], CourseChoice::Endless { seed: ENDLESS_SEED });
    assert_eq!(defaults[5], CourseChoice::json_route("lonely_road"));
    assert_eq!(
        defaults[6],
        CourseChoice::json_route("welcome_to_the_jungle")
    );
    assert_eq!(defaults[7], CourseChoice::json_route("tuning_loop"));

    let built = build_course(&pass, &[]).expect("shipped json route");
    assert_eq!(built.name(), Course::penguin_pass().name());
    assert_eq!(CourseChoice::theme_from_course(&built), "alpine");
    assert_eq!(CourseChoice::mood_from_course(&built), "energetic");
    assert!(CourseChoice::bots_from_course(&built));
    assert_eq!(CourseChoice::label_from_course(&built), "Penguin Pass");
    assert!(!CourseChoice::description_from_course(&built).is_empty());

    let meta = built.meta();
    assert_eq!(
        pass.records_key_for(meta, false).as_deref(),
        Some("route:penguin_pass")
    );
    let lonely_meta = load_pack("lonely_road").expect("lonely road pack");
    assert_eq!(
        CourseChoice::json_route("lonely_road")
            .badge_id_for(lonely_meta.meta())
            .as_deref(),
        Some("lonely_road")
    );
    assert_eq!(pass.layout_seed_for(meta), Some(1));
    assert_eq!(pass.catalog_builtin_for(meta), Some(true));
    assert_eq!(pass.catalog_order_for(meta), Some(0));
    let default_meta = CourseMeta::default();
    assert_eq!(
        CourseChoice::json_route("valley_loop")
            .records_key_for(&default_meta, false)
            .as_deref(),
        Some("route:valley_loop")
    );
    assert!(
        CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1)
            .records_key_for(meta, false)
            .is_none()
    );
}

#[test]
fn legacy_generated_settings_load_as_v1_with_legacy_theme() {
    let table = toml::toml! {
        terrain = "desert"
        distance_km = 10
        seed = 7
    };
    let back = CourseChoice::from_toml(&toml::Value::Table(table)).expect("parse");
    assert_eq!(
        back,
        CourseChoice::generated_v1(TerrainPreset::Desert, 10, 7)
    );
    assert_eq!(back.theme_name(), "desert");
}

#[test]
fn organic_generator_choice_builds_with_generate_organic() {
    let choice = CourseChoice::catalog_generator();
    let course = build_course(&choice, &[]).expect("organic route");
    assert!((course.length_m() - 10_000.0).abs() < 500.0);
}

#[test]
fn generator_theme_steps_and_serializes() {
    let mut choice = CourseChoice::catalog_generator();
    choice.step_generator_field(GeneratorField::Theme, true);
    assert_eq!(choice.theme_name(), "desert");
    let value = toml::Value::try_from(&choice).expect("serialize");
    let table = value.as_table().expect("table");
    assert_eq!(
        table.get("geometry").and_then(toml::Value::as_str),
        Some("organic")
    );
    assert_eq!(
        table.get("theme").and_then(toml::Value::as_str),
        Some("desert")
    );
}
