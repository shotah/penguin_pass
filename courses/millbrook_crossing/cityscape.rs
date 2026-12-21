use serde_json::{Value, json};

use crate::{CourseLayout, ZoneContribution};

fn town_zone(id: &str, start_m: f64, end_m: f64) -> Value {
    json!({
        "id": id,
        "start_m": start_m,
        "end_m": end_m,
        "enclosure": "village-lane",
        "cut_side": "none",
        "furniture": "town-lamps",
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

pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let zones = vec![
        town_zone("old-town-launch", 0.0, 260.0),
        town_zone("market-square", 260.0, layout.s_town_end),
        town_zone("finish-corridor", layout.s_finish_town_start, layout.lap_m),
    ];

    let surfaces = vec![
        surface_span(0.0, 310.0, "cobblestones-hard"),
        surface_span(310.0, layout.b1.start_m, "brick-road"),
        surface_span(layout.s_finish_town_start, layout.lap_m, "smooth"),
    ];

    let mut landmarks = Vec::new();

    // Act 1 Old Town (0 .. layout.s_town_end): bilateral shop rows, Market Square,
    // Old Town Church, and overhead festive bunting.
    for d in [65.0, 135.0, 205.0, 275.0] {
        landmarks.push(landmark("shop_row", d, "left", 10.5, 14.0, false));
        landmarks.push(landmark("shop_row", d, "right", 10.5, 14.0, false));
    }

    // Market Square at d = 345.0 m.
    landmarks.push(landmark("town_square", 345.0, "left", 13.0, 18.0, false));
    landmarks.push(landmark("shop_row", 345.0, "right", 10.5, 14.0, false));

    // Old Town Church at d = 425.0 m.
    landmarks.push(landmark("town_church", 425.0, "left", 13.0, 18.0, false));
    landmarks.push(landmark("shop_row", 425.0, "right", 10.5, 14.0, false));

    for d in [165.0, 310.0, 455.0] {
        landmarks.push(landmark("bunting", d, "span", 0.0, 14.0, true));
    }

    // Riverside Church Spire past Bridge #3 (dry hillside right side).
    landmarks.push(landmark(
        "town_church",
        layout.b3.mid_m + 85.0,
        "right",
        13.0,
        18.0,
        false,
    ));

    // Finish Town Corridor (layout.s_finish_town_start .. layout.lap_m):
    // bilateral shop rows kept clear of the start arch at 0 m, plus overhead bunting.
    let arch_clearance_m = layout.lap_m - 50.0;
    for d in [5635.0, 5705.0, 5775.0, 5845.0, 5915.0] {
        if d < arch_clearance_m {
            landmarks.push(landmark("shop_row", d, "left", 10.5, 14.0, false));
            landmarks.push(landmark("shop_row", d, "right", 10.5, 14.0, false));
        }
    }

    for d in [5670.0, 5810.0, 5945.0] {
        if d < layout.lap_m - 25.0 {
            landmarks.push(landmark("bunting", d, "span", 0.0, 14.0, true));
        }
    }

    ZoneContribution {
        zones,
        surfaces,
        landmarks,
        ..ZoneContribution::default()
    }
}
