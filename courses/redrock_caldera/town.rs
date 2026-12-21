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

/// Arroyo Oasis Town: bilateral adobe street, brick-road plaza, Mission spire, and bunting.
pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let zones = vec![
        town_zone("arroyo-launch", 0.0, 260.0),
        town_zone("arroyo-plaza", 260.0, layout.s_town_end),
        town_zone("arroyo-finish", layout.s_finish_town_start, layout.lap_m),
    ];

    let brick_end = (layout.s_town_end - 220.0).max(480.0);
    let surfaces = vec![
        surface_span(0.0, 260.0, "smooth"),
        surface_span(260.0, brick_end, "brick-road"),
        surface_span(brick_end, layout.b1.start_m, "smooth"),
        surface_span(layout.s_finish_town_start, layout.lap_m, "smooth"),
    ];

    let mut landmarks = Vec::new();

    // Act 1 Arroyo Oasis Town (0 .. layout.s_town_end): bilateral adobe rows,
    // brick plaza square, Mission belltower spire, and festive overhead bunting.
    for d in [70.0, 155.0, 240.0, 560.0, 650.0, 740.0] {
        if d < layout.s_town_end - 35.0 {
            landmarks.push(landmark("adobe_row", d, "left", 10.5, 14.0, false));
            landmarks.push(landmark("adobe_row", d, "right", 10.5, 14.0, false));
        }
    }

    // Arroyo Adobe Cantina & Fountain Square at d = 345 m.
    landmarks.push(landmark("adobe_square", 345.0, "left", 13.0, 18.0, false));
    landmarks.push(landmark("adobe_row", 345.0, "right", 10.5, 14.0, false));

    // Arroyo Mission Belltower Spire at d = 455 m.
    landmarks.push(landmark("mission_church", 455.0, "left", 13.5, 18.0, false));
    landmarks.push(landmark("adobe_row", 455.0, "right", 10.5, 14.0, false));

    for d in [195.0, 395.0, 605.0] {
        if d < layout.s_town_end - 20.0 {
            landmarks.push(landmark("bunting", d, "span", 0.0, 14.0, true));
        }
    }

    // Finish Arroyo Oasis Town Corridor (layout.s_finish_town_start .. layout.lap_m):
    // bilateral adobe rows kept clear of the start/finish arch at 0 m, plus overhead bunting.
    let arch_clearance_m = layout.lap_m - 55.0;
    let mut d = layout.s_finish_town_start + 45.0;
    while d < arch_clearance_m {
        landmarks.push(landmark("adobe_row", d, "left", 10.5, 14.0, false));
        landmarks.push(landmark("adobe_row", d, "right", 10.5, 14.0, false));
        d += 85.0;
    }

    let mut bd = layout.s_finish_town_start + 90.0;
    while bd < layout.lap_m - 30.0 {
        landmarks.push(landmark("bunting", bd, "span", 0.0, 14.0, true));
        bd += 165.0;
    }

    ZoneContribution {
        zones,
        surfaces,
        landmarks,
        ..ZoneContribution::default()
    }
}
