use super::*;
use crate::course_sel::{build_course, prepare_road};
use crate::{GeneratedGeometry, GeneratorField, TerrainPreset};

fn flat_organic(seed: u64) -> CourseChoice {
    CourseChoice::Generated {
        terrain: TerrainPreset::Flat,
        distance_km: 5,
        seed,
        theme: "alpine".to_owned(),
        geometry: GeneratedGeometry::Organic,
    }
}

fn session_for_catalog() -> Session {
    let settings = Settings {
        dashboard_enabled: false,
        ..Settings::default()
    };
    let mut session = Session::new(settings);
    let _ = session.course_catalog();
    session
}

fn generator_row(session: &mut Session) -> CourseOption {
    let index = session.generator_catalog_index().expect("generator row");
    session.course_catalog()[index].clone()
}

#[test]
fn preview_request_does_not_change_catalog_until_commit() {
    let mut session = session_for_catalog();
    let before = generator_row(&mut session);
    session.open_generator_preview();
    let mut draft = before.choice.clone();
    draft.step_generator_field(GeneratorField::Theme, true);
    assert_ne!(draft.theme_name(), before.theme);
    session.request_generator_preview(draft.clone());
    let finished = session
        .wait_generator_preview()
        .expect("preview ran")
        .expect("preview ok");
    assert_eq!(finished.theme_name(), draft.theme_name());
    let preview = session.generator_preview().expect("preview stored");
    assert_eq!(preview.theme, draft.theme_name());
    assert_eq!(generator_row(&mut session).choice, before.choice);
    session.close_generator_preview();
    assert_eq!(generator_row(&mut session).choice, before.choice);
}

#[test]
fn commit_writes_catalog_row_with_new_theme() {
    let mut session = session_for_catalog();
    let before = generator_row(&mut session);
    session.open_generator_preview();
    let mut draft = before.choice.clone();
    draft.step_generator_field(GeneratorField::Theme, true);
    session.request_generator_preview(draft.clone());
    let _ = session
        .wait_generator_preview()
        .expect("preview ran")
        .expect("ok");
    session.commit_generator_preview(&draft);
    let after = generator_row(&mut session);
    assert_eq!(after.theme, draft.theme_name());
    assert!(before.choice.same_generator_shape(&after.choice));
    assert_eq!(after.choice.theme_name(), draft.theme_name());
}

#[test]
fn rematch_active_shape_clears_pending() {
    let mut session = session_for_catalog();
    session.open_generator_preview();
    let a = flat_organic(1);
    let b = flat_organic(2);
    session.request_generator_preview(a.clone());
    session.request_generator_preview(b);
    session.request_generator_preview(a.clone());
    let finished = session
        .wait_generator_preview()
        .expect("preview ran")
        .expect("preview ok");
    assert_eq!(finished, a);
}

#[test]
fn superseded_preview_returns_only_latest() {
    let mut session = session_for_catalog();
    session.open_generator_preview();
    let first = flat_organic(1);
    let second = flat_organic(2);
    session.request_generator_preview(first);
    session.request_generator_preview(second.clone());
    let finished = session
        .wait_generator_preview()
        .expect("preview ran")
        .expect("preview ok");
    assert_eq!(finished, second);
    let preview = session.generator_preview().expect("stored");
    assert_eq!(preview.choice, second);
}

#[test]
fn store_generator_road_keeps_forward_profile() {
    let mut session = session_for_catalog();
    let choice = flat_organic(3);
    let forward_road = prepare_road(&choice, false, &[]).expect("forward road");
    let reversed_road = prepare_road(&choice, true, &[]).expect("reverse road");
    let forward_option =
        course_sel::option_from_course(choice.clone(), forward_road.course().unwrap(), true);
    session.store_generator_road(&choice, &reversed_road);
    let stored = generator_row(&mut session);
    assert_eq!(stored.choice, choice);
    assert_eq!(stored.length_m, forward_option.length_m);
    assert_eq!(stored.profile, forward_option.profile);
    assert!(reversed_road.course().unwrap().is_reversed());
}

#[test]
fn organic_cache_matches_geometry_across_theme() {
    course_sel::clear_organic_geometry_cache_for_tests();
    let mut base = flat_organic(4);
    let first = build_course(&base, &[]).expect("first build");
    base.step_generator_field(GeneratorField::Theme, true);
    let second = build_course(&base, &[]).expect("second build");
    assert_ne!(first.theme(), second.theme());
    let length = first.length_m();
    let sample = length * 0.25;
    let gap = (first.elevation_at(sample) - second.elevation_at(sample)).abs();
    assert!(gap < 1.0e-3_f32, "{gap}");
}

#[test]
fn same_generator_shape_ignores_theme() {
    let a = flat_organic(9);
    let mut b = a.clone();
    b.step_generator_field(GeneratorField::Theme, true);
    assert!(a.same_generator_shape(&b));
    assert!(!a.same_generator_shape(&CourseChoice::json_route("penguin_pass")));
}
