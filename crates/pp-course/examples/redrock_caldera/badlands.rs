use serde_json::json;

use crate::{CourseLayout, ZoneContribution};

/// Act 2 — Sandstone Arch straightaway, red-dirt Badlands Gravel Sector, watertower,
/// windmill pump, and weathered desert ruins.
pub fn build(layout: &CourseLayout) -> ZoneContribution {
    let arch_end = layout.s_sandstone_arch + 180.0;
    let b2_approach = layout.b2.start_m - 140.0;

    let zones = vec![
        json!({
            "id": "sandstone-arch-approach",
            "start_m": layout.s_badlands_start,
            "end_m": arch_end,
            "cut_side": "none",
            "enclosure": "open",
            "furniture": "none",
            "crowds": "low",
            "scatter_density": 0.80,
        }),
        json!({
            "id": "badlands-mining-sector",
            "start_m": arch_end,
            "end_m": layout.b2.mid_m - 120.0,
            "cut_side": "right",
            "enclosure": "open-left",
            "furniture": "wood-fence",
            "crowds": "none",
            "scatter_density": 0.85,
        }),
    ];

    let surfaces = vec![
        json!({
            "start_m": layout.s_badlands_start,
            "length_m": arch_end - layout.s_badlands_start,
            "surface": "gravel",
        }),
        json!({
            "start_m": arch_end,
            "length_m": b2_approach - arch_end,
            "surface": "off-road",
        }),
        json!({
            "start_m": b2_approach,
            "length_m": layout.b2.start_m - b2_approach,
            "surface": "concrete-plates",
        }),
    ];

    let sector_span = (b2_approach - arch_end).max(400.0);
    let landmarks = vec![
        // Road-spanning natural red-sandstone arch on the straight framing the horizon volcano.
        json!({
            "id": "sandstone_arch",
            "distance_m": layout.s_sandstone_arch,
            "side": "span",
            "road_m": 0.0,
            "footprint_m": 18.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "desert_watertower",
            "distance_m": arch_end + sector_span * 0.22,
            "side": "right",
            "road_m": 22.0,
            "footprint_m": 14.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "desert_windmill",
            "distance_m": arch_end + sector_span * 0.46,
            "side": "right",
            "road_m": 20.0,
            "footprint_m": 12.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "abandoned_barn",
            "distance_m": arch_end + sector_span * 0.70,
            "side": "right",
            "road_m": 24.0,
            "footprint_m": 16.0,
            "parallel_to_road": false,
        }),
        json!({
            "id": "abandoned_well",
            "distance_m": arch_end + sector_span * 0.88,
            "side": "left",
            "road_m": 18.0,
            "footprint_m": 10.0,
            "parallel_to_road": false,
        }),
    ];

    let named_segments = vec![json!({
        "id": "badlands-gravel-sector",
        "name": "Badlands Gravel Sector",
        "kind": "sprint",
        "start_m": layout.s_sandstone_arch + 75.0,
        "end_m": layout.s_badlands_end,
    })];

    ZoneContribution {
        rivers: Vec::new(),
        landmarks,
        zones,
        surfaces,
        named_segments,
    }
}
