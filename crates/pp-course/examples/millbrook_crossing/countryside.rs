//! Batch 5 — Countryside, Sightlines & Background for Millbrook Crossing.
//!
//! Emits the two open-left countryside vista zones (`towpath-gravel` and
//! `open-valley-descent`), the towpath gravel and post-Bridge #2 smooth
//! surface spans, hillside countryside landmarks (`farmhouse`, `redwood_grove`,
//! `meadow`), and the `towpath-sector` timed sprint.

use serde_json::json;

use crate::{CourseLayout, ZoneContribution};

pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let gravel_start = layout.b1.start_m + layout.b1.length_m;
    let smooth_start = layout.b2.start_m + layout.b2.length_m;

    let zones = vec![
        // Open lakeside gravel sprint with wide views across the valley lake on rider's LEFT.
        json!({
            "id": "towpath-gravel",
            "start_m": layout.b1.mid_m + 140.0,
            "end_m": 1300.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "scatter_density": 0.85,
            "furniture": "wood-fence",
            "crowds": "none",
        }),
        // Sweeping alpine descent opening wide lake & mountain vistas on rider's LEFT.
        json!({
            "id": "open-valley-descent",
            "start_m": layout.summit_m + 260.0,
            "end_m": layout.overpass_m - 220.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "scatter_density": 0.85,
            "furniture": "wood-fence",
            "crowds": "none",
        }),
    ];

    let surfaces = vec![
        json!({
            "start_m": gravel_start,
            "length_m": 1300.0 - gravel_start,
            "surface": "gravel",
        }),
        json!({
            "start_m": smooth_start,
            "length_m": layout.s_koppenberg_start - smooth_start,
            "surface": "smooth",
        }),
    ];

    let landmarks = vec![
        // Dry hillside alpine farmhouse overlooking the lakeside towpath.
        json!({
            "id": "farmhouse",
            "distance_m": 1480.0,
            "side": "right",
            "road_m": 26.0,
            "footprint_m": 16.0,
            "parallel_to_road": false,
        }),
        // Tall woodland grove leading into Covered Bridge #2.
        json!({
            "id": "redwood_grove",
            "distance_m": 1740.0,
            "side": "right",
            "road_m": 22.0,
            "footprint_m": 16.0,
            "parallel_to_road": true,
        }),
        // Scenic alpine meadow on the upper descent hillside to break up descent pacing.
        json!({
            "id": "meadow",
            "distance_m": layout.summit_m + 420.0,
            "side": "right",
            "road_m": 24.0,
            "footprint_m": 16.0,
            "parallel_to_road": true,
        }),
    ];

    let named_segments = vec![json!({
        "id": "towpath-sector",
        "name": "Towpath Gravel Sector",
        "kind": "sprint",
        "start_m": layout.b1.mid_m + 60.0,
        "end_m": 1280.0,
    })];

    ZoneContribution {
        rivers: Vec::new(),
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}
