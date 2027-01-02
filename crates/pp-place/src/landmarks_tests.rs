//! Integration tests for synthetic street towns on unpinned generated loops.

use std::str::FromStr;

use pp_course::Course;
use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate_organic};

use crate::landmarks::place_landmarks;
use crate::street_town::synthetic_street_pins;

struct CourseFlat<'a>(&'a Course);

impl crate::landmarks::GroundQuery for CourseFlat<'_> {
    fn height(&self, _: f32, _: f32) -> f32 {
        0.0
    }
    fn road_distance(&self, x: f32, z: f32) -> f32 {
        let mut best = f32::MAX;
        let mut distance = 0.0;
        while distance < self.0.length_m() {
            let position = self.0.position_at(distance);
            let gap = (position[0] - x).hypot(position[2] - z);
            best = best.min(gap);
            distance += 10.0;
        }
        best
    }
}

const ALPINE_ORGANIC_SEED: u64 = 42;
const ALPINE_ORGANIC_DISTANCE_M: f64 = 12_000.0;
const DESERT_ORGANIC_SEED: u64 = 42;
const DESERT_ORGANIC_DISTANCE_M: f64 = 12_000.0;

fn organic_course(name: &str, seed: u64, distance_m: f64, preset: TerrainPreset) -> Course {
    let spec = RouteSpec::new(name, seed, distance_m, Terrain::Preset(preset));
    generate_organic(&spec)
        .unwrap_or_else(|e| panic!("organic {name} seed {seed}: {e}"))
        .course()
        .clone()
}

fn shop_row_distances(placed: &[crate::landmarks::PlacedLandmark]) -> Vec<f64> {
    placed
        .iter()
        .filter(|site| site.id == "shop_row")
        .map(|site| site.distance_m)
        .collect()
}

#[test]
fn organic_rolling_ten_km_seeds_one_through_eight_place_town() {
    for seed in 1_u64..=8 {
        let course = organic_course("Rolling organic", seed, 10_000.0, TerrainPreset::Rolling);
        assert!(
            course.landmarks().is_empty(),
            "seed {seed}: generated JSON must stay unpinned"
        );
        let placement_seed = seed as u32;
        let placed = place_landmarks(&course, placement_seed, &[], &CourseFlat(&course));
        assert!(
            placed.iter().any(|site| site.id == "shop_row"),
            "seed {seed}: missing shop_row"
        );
        assert!(
            placed.iter().any(|site| site.id == "town_square"),
            "seed {seed}: missing town_square"
        );
    }
}

#[test]
fn organic_rolling_default_seed_places_shop_row_and_town_square() {
    let course = organic_course("Rolling organic", 1, 10_000.0, TerrainPreset::Rolling);
    assert!(course.landmarks().is_empty());
    assert!(
        !synthetic_street_pins(&course, 1).is_empty(),
        "default rolling 10 km should qualify after seam merge"
    );
    let placed = place_landmarks(&course, 1, &[], &CourseFlat(&course));
    assert!(
        placed.iter().any(|site| site.id == "shop_row"),
        "missing shop_row on rolling seed 1"
    );
    assert!(
        placed.iter().any(|site| site.id == "town_square"),
        "missing town_square on rolling seed 1"
    );
}

#[test]
fn organic_alpine_loop_places_shop_row_and_town_square() {
    let course = organic_course(
        "Alpine organic",
        ALPINE_ORGANIC_SEED,
        ALPINE_ORGANIC_DISTANCE_M,
        TerrainPreset::Mountain,
    );
    assert!(
        course.landmarks().is_empty(),
        "generated JSON must stay unpinned"
    );
    assert!(
        !synthetic_street_pins(&course, 7).is_empty(),
        "expected a qualifying straight on this sample"
    );
    let placed = place_landmarks(&course, 7, &[], &CourseFlat(&course));
    assert!(
        placed.iter().any(|site| site.id == "shop_row"),
        "missing shop_row"
    );
    assert!(
        placed.iter().any(|site| site.id == "town_square"),
        "missing town_square"
    );
}

#[test]
fn organic_alpine_street_is_deterministic_for_seed() {
    let course = organic_course(
        "Alpine organic",
        ALPINE_ORGANIC_SEED,
        ALPINE_ORGANIC_DISTANCE_M,
        TerrainPreset::Mountain,
    );
    let a = shop_row_distances(&place_landmarks(&course, 7, &[], &CourseFlat(&course)));
    let b = shop_row_distances(&place_landmarks(&course, 7, &[], &CourseFlat(&course)));
    assert!(!a.is_empty());
    assert_eq!(a, b);
}

#[test]
fn organic_desert_ten_km_seed_one_places_adobe_ids() {
    let course = organic_course("Desert organic", 1, 10_000.0, TerrainPreset::Desert);
    assert!(course.landmarks().is_empty());
    assert!(
        !synthetic_street_pins(&course, 1).is_empty(),
        "desert 10 km seed 1 should qualify"
    );
    let placed = place_landmarks(&course, 1, &[], &CourseFlat(&course));
    assert!(
        placed.iter().any(|site| site.id == "adobe_row"),
        "missing adobe_row on desert seed 1"
    );
    assert!(
        placed.iter().any(|site| site.id == "adobe_square"),
        "missing adobe_square on desert seed 1"
    );
    assert!(
        !placed.iter().any(|site| site.id == "shop_row"),
        "shop_row must not appear on desert"
    );
}

#[test]
fn organic_desert_loop_places_adobe_not_shop_row() {
    let course = organic_course(
        "Desert organic",
        DESERT_ORGANIC_SEED,
        DESERT_ORGANIC_DISTANCE_M,
        TerrainPreset::Desert,
    );
    assert!(course.landmarks().is_empty());
    assert!(
        !synthetic_street_pins(&course, 5).is_empty(),
        "expected a qualifying straight on this desert sample"
    );
    let placed = place_landmarks(&course, 5, &[], &CourseFlat(&course));
    assert!(
        placed.iter().any(|site| site.id == "adobe_row"),
        "missing adobe_row"
    );
    assert!(
        placed.iter().any(|site| site.id == "adobe_square"),
        "missing adobe_square"
    );
    assert!(
        !placed.iter().any(|site| site.id == "shop_row"),
        "shop_row must not appear on desert"
    );
}

#[test]
fn penguin_pass_does_not_gain_synthetic_shop_rows() {
    let course = Course::penguin_pass();
    assert!(!course.landmarks().is_empty());
    let authored_shop_rows: Vec<f64> = course
        .landmarks()
        .iter()
        .filter(|pin| pin.id == "shop_row")
        .map(|pin| pin.distance_m)
        .collect();
    assert!(
        !authored_shop_rows.is_empty(),
        "penguin pass authors shop_row on the launch and finish streets"
    );
    assert!(
        synthetic_street_pins(&course, 1).is_empty(),
        "authored pins must skip synthetic street synthesis"
    );
    let placed = place_landmarks(&course, 1, &[], &CourseFlat(&course));
    let placed_shop_rows = shop_row_distances(&placed);
    assert_eq!(
        placed_shop_rows.len(),
        authored_shop_rows.len(),
        "penguin pass must keep only authored shop_row pins: placed {placed_shop_rows:?} authored {authored_shop_rows:?}"
    );
    for distance in &authored_shop_rows {
        assert!(
            placed_shop_rows
                .iter()
                .any(|placed_m| (placed_m - distance).abs() < 0.5),
            "missing authored shop_row at {distance}"
        );
    }
    let extra: Vec<_> = placed
        .iter()
        .filter(|site| {
            !course
                .landmarks()
                .iter()
                .any(|pin| pin.id == site.id && (pin.distance_m - site.distance_m).abs() < 0.5)
        })
        .collect();
    assert!(
        extra.is_empty(),
        "unexpected extra landmarks: {:?}",
        extra
            .iter()
            .map(|site| (&site.id, site.distance_m))
            .collect::<Vec<_>>()
    );
}

#[test]
fn short_and_authored_courses_skip_synthetic_street() {
    use pp_course::test_fixture::tiny_loop;

    let tiny = tiny_loop();
    assert!(synthetic_street_pins(&tiny, 3).is_empty());
    assert!(place_landmarks(&tiny, 3, &[], &CourseFlat(&tiny)).is_empty());

    let millbrook = Course::from_str(include_str!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../godot/routes/millbrook_crossing/route.json"
    )))
    .expect("millbrook");
    assert!(!millbrook.landmarks().is_empty());
    let before = millbrook.landmarks().len();
    assert!(synthetic_street_pins(&millbrook, 9).is_empty());
    let placed = place_landmarks(&millbrook, 9, &[], &CourseFlat(&millbrook));
    assert!(
        placed.len() >= before,
        "millbrook should only use authored pins"
    );
    let synth_only: Vec<_> = placed
        .iter()
        .filter(|site| {
            !millbrook
                .landmarks()
                .iter()
                .any(|pin| pin.id == site.id && (pin.distance_m - site.distance_m).abs() < 0.5)
        })
        .collect();
    assert!(
        synth_only.is_empty(),
        "unexpected extra landmarks: {:?}",
        synth_only
            .iter()
            .map(|s| (&s.id, s.distance_m))
            .collect::<Vec<_>>()
    );
}
