use serde_json::json;

use crate::{CourseLayout, ZoneContribution};

/// Act 3 & Act 4 — Rock Tunnel, El Mirador 2-switchback canyon climb, Caldera Lookout Tower
/// crest breather, and Figure-8 Mesa Overpass descent.
pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let tunnel_approach_start = layout.b2.mid_m - 120.0;
    let climb_start = layout.s_el_mirador_start;
    let climb_mid = layout.s_switchback_mid;
    let climb_end = layout.s_el_mirador_end;
    let summit_end = layout.summit_m + 220.0;
    let overpass_start = layout.overpass_m - 80.0;
    let overpass_ridge_end = layout.overpass_m + 120.0;
    let overpass_end = layout.b3.mid_m - 120.0;
    let b2_end_m = layout.b2.start_m + layout.b2.length_m;

    let zones = vec![
        json!({
            "id": "canyon-tunnel-approach",
            "start_m": tunnel_approach_start,
            "end_m": climb_start,
            "cut_side": "both",
            "enclosure": "canyon-cut",
            "furniture": "none",
            "crowds": "none",
            "scatter_density": 0.75,
        }),
        json!({
            "id": "el-mirador-lower",
            "start_m": climb_start,
            "end_m": climb_mid,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "high",
            "scatter_density": 0.80,
        }),
        json!({
            "id": "el-mirador-upper",
            "start_m": climb_mid,
            "end_m": climb_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "high",
            "scatter_density": 0.75,
        }),
        json!({
            "id": "caldera-summit-crest",
            "start_m": climb_end,
            "end_m": summit_end,
            "cut_side": "none",
            "enclosure": "open",
            "furniture": "none",
            "crowds": "low",
            "scatter_density": 0.65,
        }),
        json!({
            "id": "mesa-canyon-descent",
            "start_m": summit_end,
            "end_m": overpass_start,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "none",
            "scatter_density": 0.80,
        }),
        json!({
            "id": "mesa-overpass-ridge",
            "start_m": overpass_start,
            "end_m": overpass_ridge_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "parapet",
            "crowds": "low",
            "scatter_density": 0.75,
        }),
        json!({
            "id": "mesa-valley-descent",
            "start_m": overpass_ridge_end,
            "end_m": overpass_end,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "none",
            "crowds": "low",
            "scatter_density": 0.75,
        }),
    ];

    let surfaces = vec![
        json!({
            "start_m": b2_end_m,
            "length_m": climb_start - b2_end_m,
            "surface": "concrete-plates",
        }),
        json!({
            "start_m": climb_start,
            "length_m": layout.b3.start_m - climb_start,
            "surface": "smooth",
        }),
    ];

    let landmarks = vec![
        // Lower El Mirador canyon staging beat so climb pacing stays well under 90 s.
        json!({
            "id": "abandoned_well",
            "distance_m": climb_start + 260.0,
            "side": "right",
            "road_m": 18.0,
            "footprint_m": 10.0,
            "parallel_to_road": false,
        }),
        // Firewatch-style timber lookout tower perched on the flat El Mirador crest.
        json!({
            "id": "lookout_tower",
            "distance_m": layout.summit_m - 25.0,
            "side": "right",
            "road_m": 24.0,
            "footprint_m": 14.0,
            "parallel_to_road": false,
        }),
    ];

    let named_segments = vec![json!({
        "id": "el-mirador",
        "name": "El Mirador",
        "kind": "climb",
        "start_m": climb_start,
        "end_m": climb_end,
        "category": "Cat 3",
    })];

    ZoneContribution {
        rivers: Vec::new(),
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}
