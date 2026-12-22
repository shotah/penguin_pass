//! Protected corridors. Later earth actions may not break these.

use crate::field_branch::{BRANCH_MAIN_ROAD_PROTECT_END_M, BRANCH_MAIN_ROAD_PROTECT_START_M};
use crate::gallery::{
    AVALANCHE_OUTSIDE_ROAD_KEEP_END_M, AVALANCHE_OUTSIDE_ROAD_KEEP_START_M,
    AVALANCHE_ROAD_KEEP_END_M, AVALANCHE_ROAD_KEEP_START_M,
};
use crate::hydro::{
    RIVER_ROAD_CARVE_END_M, RIVER_ROAD_CARVE_START_M, RIVER_ROAD_PROTECT_M,
    VIADUCT_ROAD_KEEP_END_M, VIADUCT_ROAD_KEEP_START_M, WATER_TABLE_ROAD_KEEP_END_M,
    WATER_TABLE_ROAD_KEEP_START_M,
};
use crate::relief;
use crate::village::{PAD_ROAD_KEEP_END_M, PAD_ROAD_KEEP_START_M};

/// River carve weight. The carriageway stays dry except inside a bridge notch.
#[must_use]
pub(crate) fn river_road_carve_weight(road_dist: f32, in_bridge_span: bool) -> f32 {
    if in_bridge_span {
        return 1.0;
    }
    if road_dist <= RIVER_ROAD_PROTECT_M {
        0.0
    } else if road_dist >= RIVER_ROAD_CARVE_END_M {
        1.0
    } else {
        relief::smoothstep(RIVER_ROAD_CARVE_START_M, RIVER_ROAD_CARVE_END_M, road_dist)
    }
}

/// Landmark-pad weight. Zero on the paved ribbon, full past the shoulder.
#[must_use]
pub(crate) fn pad_road_keep(road_dist: f32) -> f32 {
    relief::smoothstep(PAD_ROAD_KEEP_START_M, PAD_ROAD_KEEP_END_M, road_dist)
}

/// Water-table basin weight. Zero on the dry shoulder, full past the fade.
#[must_use]
pub(crate) fn water_table_road_keep(road_dist: f32) -> f32 {
    relief::smoothstep(
        WATER_TABLE_ROAD_KEEP_START_M,
        WATER_TABLE_ROAD_KEEP_END_M,
        road_dist,
    )
}

/// Viaduct gorge weight beside another road leg. Zero on that carriageway.
#[must_use]
pub(crate) fn viaduct_road_keep(road_dist: f32) -> f32 {
    relief::smoothstep(
        VIADUCT_ROAD_KEEP_START_M,
        VIADUCT_ROAD_KEEP_END_M,
        road_dist,
    )
}

/// Avalanche cliff weight beside another switchback leg. Zero on that carriageway.
#[must_use]
pub(crate) fn avalanche_road_keep(road_dist: f32) -> f32 {
    relief::smoothstep(
        AVALANCHE_ROAD_KEEP_START_M,
        AVALANCHE_ROAD_KEEP_END_M,
        road_dist,
    )
}

/// Avalanche cliff weight on a curving approach outside the gallery ends.
#[must_use]
pub(crate) fn avalanche_outside_road_keep(road_dist: f32) -> f32 {
    relief::smoothstep(
        AVALANCHE_OUTSIDE_ROAD_KEEP_START_M,
        AVALANCHE_OUTSIDE_ROAD_KEEP_END_M,
        road_dist,
    )
}

/// Branch-road upward-grade weight. Zero on the main carriageway.
#[must_use]
pub(crate) fn branch_main_road_protect(road_dist: f32) -> f32 {
    relief::smoothstep(
        BRANCH_MAIN_ROAD_PROTECT_START_M,
        BRANCH_MAIN_ROAD_PROTECT_END_M,
        road_dist,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_fade(keep: fn(f32) -> f32, start: f32, end: f32) {
        assert_eq!(keep(start), 0.0, "keep is zero at the start of the fade");
        assert_eq!(keep(end), 1.0, "keep is full at the end of the fade");
        assert_eq!(
            keep(start - 1.0),
            0.0,
            "keep stays zero inside the corridor"
        );
        assert_eq!(keep(end + 1.0), 1.0, "keep stays full past the fade");
        let mid = keep(0.5 * (start + end));
        assert!(
            mid > 0.0 && mid < 1.0,
            "keep fades between the start and the end, got {mid}"
        );
    }

    #[test]
    fn river_road_carve_weight_protects_the_carriageway() {
        assert_eq!(river_road_carve_weight(0.0, false), 0.0);
        assert_eq!(river_road_carve_weight(RIVER_ROAD_PROTECT_M, false), 0.0);
        assert_eq!(river_road_carve_weight(RIVER_ROAD_CARVE_END_M, false), 1.0);
        assert_eq!(
            river_road_carve_weight(RIVER_ROAD_CARVE_END_M + 1.0, false),
            1.0
        );
        let mid = river_road_carve_weight(
            0.5 * (RIVER_ROAD_CARVE_START_M + RIVER_ROAD_CARVE_END_M),
            false,
        );
        assert!(
            mid > 0.0 && mid < 1.0,
            "carve fades past the protect radius"
        );
        assert_eq!(river_road_carve_weight(0.0, true), 1.0);
        assert_eq!(
            river_road_carve_weight(RIVER_ROAD_PROTECT_M, true),
            1.0,
            "a bridge notch still carves the span"
        );
    }

    #[test]
    fn pad_road_keep_fades_off_the_ribbon() {
        assert_fade(pad_road_keep, PAD_ROAD_KEEP_START_M, PAD_ROAD_KEEP_END_M);
    }

    #[test]
    fn water_table_road_keep_fades_off_the_shoulder() {
        assert_fade(
            water_table_road_keep,
            WATER_TABLE_ROAD_KEEP_START_M,
            WATER_TABLE_ROAD_KEEP_END_M,
        );
    }

    #[test]
    fn viaduct_road_keep_fades_off_another_leg() {
        assert_fade(
            viaduct_road_keep,
            VIADUCT_ROAD_KEEP_START_M,
            VIADUCT_ROAD_KEEP_END_M,
        );
    }

    #[test]
    fn avalanche_road_keep_fades_off_another_leg() {
        assert_fade(
            avalanche_road_keep,
            AVALANCHE_ROAD_KEEP_START_M,
            AVALANCHE_ROAD_KEEP_END_M,
        );
    }

    #[test]
    fn avalanche_outside_road_keep_fades_off_the_approach() {
        assert_fade(
            avalanche_outside_road_keep,
            AVALANCHE_OUTSIDE_ROAD_KEEP_START_M,
            AVALANCHE_OUTSIDE_ROAD_KEEP_END_M,
        );
    }

    #[test]
    fn branch_main_road_protect_fades_off_the_carriageway() {
        assert_fade(
            branch_main_road_protect,
            BRANCH_MAIN_ROAD_PROTECT_START_M,
            BRANCH_MAIN_ROAD_PROTECT_END_M,
        );
    }
}
