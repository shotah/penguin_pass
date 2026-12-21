use serde_json::json;

use crate::{CourseLayout, ZoneContribution};

/// Batch 4: Mountain, Rock Tunnel, Koppenberg Climb & Over-Tunnel Ridge Crossing.
pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let tunnel_approach_start = layout.b2.mid_m + 140.0;
    let koppenberg_start = layout.s_koppenberg_start;
    let koppenberg_end = layout.s_koppenberg_end;
    let upper_ridge_end = layout.summit_m + 260.0;
    let over_tunnel_start = layout.overpass_m - 220.0;
    let overpass_wall_start = layout.overpass_m - 90.0;
    let overpass_wall_end = layout.overpass_m + 90.0;
    let over_tunnel_end = layout.b3.mid_m - 120.0;

    let zones = vec![
        json!({
            "id": "tunnel-approach",
            "start_m": tunnel_approach_start,
            "end_m": koppenberg_start,
            "cut_side": "both",
            "enclosure": "forest-tunnel",
            "furniture": "none",
            "crowds": "none",
        }),
        json!({
            "id": "koppenberg-cobbles",
            "start_m": koppenberg_start,
            "end_m": koppenberg_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "high",
        }),
        json!({
            "id": "upper-ridge",
            "start_m": koppenberg_end,
            "end_m": upper_ridge_end,
            "cut_side": "none",
            "enclosure": "open",
            "furniture": "none",
            "crowds": "low",
        }),
        json!({
            "id": "over-tunnel-approach",
            "start_m": over_tunnel_start,
            "end_m": overpass_wall_start,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "low",
        }),
        // Brief single-sided stone wall accent framing the Figure-8 ridge overpass above the rock tunnel.
        json!({
            "id": "over-tunnel-overpass",
            "start_m": overpass_wall_start,
            "end_m": overpass_wall_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "stone-wall",
            "crowds": "low",
        }),
        json!({
            "id": "over-tunnel-ridge",
            "start_m": overpass_wall_end,
            "end_m": over_tunnel_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "low",
        }),
    ];

    let surfaces = vec![
        json!({
            "start_m": koppenberg_start,
            "length_m": koppenberg_end - koppenberg_start,
            "surface": "cobblestones-soft",
        }),
        json!({
            "start_m": koppenberg_end,
            "length_m": layout.b3.start_m - koppenberg_end,
            "surface": "smooth",
        }),
    ];

    let landmarks = vec![json!({
        "id": "winery",
        "distance_m": layout.summit_m - 45.0,
        "side": "right",
        "road_m": 26.0,
        "footprint_m": 16.0,
        "parallel_to_road": false,
    })];

    let named_segments = vec![json!({
        "id": "koppenberg",
        "name": "Millbrook Koppenberg",
        "kind": "climb",
        "start_m": koppenberg_start,
        "end_m": koppenberg_end,
        "category": "Cat 4",
    })];

    ZoneContribution {
        rivers: Vec::new(),
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}
