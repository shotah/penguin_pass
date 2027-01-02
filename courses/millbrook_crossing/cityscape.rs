use serde_json::{Value, json};

use crate::{CourseLayout, ZoneContribution};

fn town_zone(id: &str, start_m: f64, end_m: f64) -> Value {
    json!({
        "id": id,
        "start_m": start_m,
        "end_m": end_m,
        "enclosure": "village-lane",
        "cut_side": "none",
        "furniture": "paved-street",
        "crowds": "high",
    })
}

fn surface_span(start_m: f64, end_m: f64, surface: &str) -> Value {
    json!({
        "start_m": start_m,
        "length_m": end_m - start_m,
        "surface": surface,
    })
}

fn landmark(
    id: &str,
    distance_m: f64,
    side: &str,
    road_m: f64,
    footprint_m: f64,
    parallel_to_road: bool,
) -> Value {
    json!({
        "id": id,
        "distance_m": distance_m,
        "side": side,
        "road_m": road_m,
        "footprint_m": footprint_m,
        "parallel_to_road": parallel_to_road,
    })
}

/// Old Town street kits, gate spans, and bunting (`docs/courses/millbrook-old-town.md`).
/// Columns: id, distance_m, side, road_m, footprint_m, parallel_to_road.
const OLD_TOWN_LANDMARKS: &[(&str, f64, &str, f64, f64, bool)] = &[
    ("old_town_west_gate_l", 5637.0, "left", 10.0, 14.0, false),
    ("old_town_guild_l", 5717.0, "left", 10.0, 14.0, false),
    ("old_town_bend_outer_l", 5810.0, "left", 10.0, 14.0, false),
    ("old_town_finish_l", 5906.0, "left", 10.0, 14.0, false),
    ("old_town_start_plaza_l", 5998.0, "left", 10.0, 14.0, false),
    ("old_town_high_street_l", 82.0, "left", 10.0, 14.0, false),
    ("old_town_bakers_alley_l", 162.0, "left", 10.0, 14.0, false),
    (
        "old_town_cobble_crescent_l",
        250.0,
        "left",
        10.0,
        14.0,
        false,
    ),
    ("old_town_market_square_l", 342.0, "left", 10.0, 14.0, false),
    ("old_town_church_close_l", 415.0, "left", 10.0, 14.0, false),
    ("old_town_east_gate_l", 463.0, "left", 10.0, 14.0, false),
    ("old_town_west_gate_r", 5637.0, "right", 10.0, 14.0, false),
    ("old_town_guild_r", 5714.0, "right", 10.0, 14.0, false),
    ("old_town_courtyard_r", 5806.0, "right", 10.0, 14.0, false),
    ("old_town_finish_r", 5905.0, "right", 10.0, 14.0, false),
    ("old_town_start_plaza_r", 5998.0, "right", 10.0, 14.0, false),
    ("old_town_high_street_r", 82.0, "right", 10.0, 14.0, false),
    ("old_town_bend_inner_r", 159.0, "right", 10.0, 14.0, false),
    ("old_town_tanners_nook_r", 228.0, "right", 10.0, 14.0, false),
    (
        "old_town_market_approach_r",
        284.0,
        "right",
        10.0,
        14.0,
        false,
    ),
    ("old_town_market_row_r", 347.0, "right", 10.0, 14.0, false),
    ("old_town_millers_row_r", 415.0, "right", 10.0, 14.0, false),
    ("old_town_east_gate_r", 463.0, "right", 10.0, 14.0, false),
    ("old_town_gate", 5616.0, "span", 0.0, 16.0, true),
    ("old_town_gate", 466.0, "span", 0.0, 16.0, true),
    ("bunting", 5720.0, "span", 0.0, 14.0, true),
    ("bunting", 5845.0, "span", 0.0, 14.0, true),
    ("bunting", 160.0, "span", 0.0, 14.0, true),
];

pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let zones = vec![
        town_zone("old-town-launch", 0.0, 260.0),
        town_zone("market-square", 260.0, layout.s_town_end),
        town_zone("finish-corridor", layout.s_finish_town_start, layout.lap_m),
    ];

    let surfaces = vec![
        surface_span(0.0, 305.0, "cobblestones-soft"),
        surface_span(305.0, layout.b1.start_m, "brick-road"),
        surface_span(layout.s_finish_town_start, layout.lap_m, "brick-road"),
    ];

    let mut landmarks = Vec::with_capacity(OLD_TOWN_LANDMARKS.len() + 1);
    for &(id, distance_m, side, road_m, footprint_m, parallel_to_road) in OLD_TOWN_LANDMARKS {
        landmarks.push(landmark(
            id,
            distance_m,
            side,
            road_m,
            footprint_m,
            parallel_to_road,
        ));
    }

    landmarks.push(landmark(
        "town_church",
        layout.b3.mid_m + 85.0,
        "right",
        13.0,
        18.0,
        false,
    ));

    ZoneContribution {
        zones,
        surfaces,
        landmarks,
        ..ZoneContribution::default()
    }
}
