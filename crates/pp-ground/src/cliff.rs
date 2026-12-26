//! Authored course cliff faces on [`Field`](crate::Field).

use crate::Field;
use crate::designed_face::{DesignedFace, designed_face_local_frame};
use crate::gallery::AVALANCHE_ROAD_GUARD_START_M;
use crate::heightfield::Cliff;
use crate::relief::{self, directed_sidehill_m};
use crate::slope::{SLOPE_DEFAULT_FADE_M, slope_face_rise_m};

/// Default cliff face slope as rise/run when course JSON omits `slope_limit`.
pub const CLIFF_SLOPE_LIMIT: f32 = 20.0;

/// Along-road feather past both cliff ends, metres.
pub const CLIFF_ALONG_TAPER_M: f32 = 16.0;

const CLIFF_ROAD_SEARCH_PAD_M: f32 = 8.0;

impl Cliff {
    /// Face rise above the toe at lateral distance `d`, metres.
    #[must_use]
    pub fn face_rise_m(&self, d: f32) -> f32 {
        slope_face_rise_m(
            d,
            self.toe_m,
            self.crest_m,
            self.crest_height_m,
            self.slope_limit,
            self.fade_m,
        )
    }

    fn as_designed_face(&self) -> DesignedFace<'_> {
        DesignedFace {
            x: self.x,
            z: self.z,
            dir_x: self.dir_x,
            dir_z: self.dir_z,
            half_length_m: self.half_length_m,
            cliff_side: self.cliff_side,
            toe_m: self.toe_m,
            crest_m: self.crest_m,
            fade_m: self.fade_m,
            span_xz: &self.span_xz,
            along_taper_m: CLIFF_ALONG_TAPER_M,
        }
    }
}

impl Field {
    /// Authored course cliffs from optional course JSON `cliffs`. Applied after gallery mound fill.
    pub fn set_cliffs(&mut self, cliffs: Vec<Cliff>) {
        self.cliffs = cliffs;
        self.refresh_branch_road_elevations();
    }

    /// Earth **Cliff**: raise or steepen an authored cliff face.
    #[must_use]
    pub fn cliff(&self, x: f32, z: f32, height: f32) -> f32 {
        self.with_cliffs(x, z, height)
    }

    /// Earth **Cliff** operator for course JSON faces.
    pub(crate) fn with_cliffs(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.cliffs.is_empty() {
            return height;
        }
        let mut out = height;
        for cliff in &self.cliffs {
            out = self.apply_cliff(cliff, x, z, out);
        }
        out
    }

    fn apply_cliff(&self, cliff: &Cliff, x: f32, z: f32, height: f32) -> f32 {
        let face = cliff.as_designed_face();
        let Some(local) = designed_face_local_frame(&face, x, z) else {
            return height;
        };
        if local.d <= cliff.toe_m {
            return height;
        }

        let road_dist = self.road_segment_distance(x, z);
        if road_dist <= cliff.toe_m.max(relief::FLAT_M) {
            return height;
        }

        let env_along = local.env_along;
        if env_along <= 0.0 {
            return height;
        }

        let mut rise = cliff.face_rise_m(local.d);
        let run = (cliff.crest_m - cliff.toe_m).max(0.0);
        let crest_rise = cliff.crest_height_m.min(cliff.slope_limit.max(0.0) * run);
        let (dist, _, _) = self.road_inputs(x, z);
        let cut_bias = self.cut_bias_at(x, z, dist);
        if cut_bias > 0.0 {
            let bias_rise = directed_sidehill_m(cut_bias, dist, &self.relief).max(0.0);
            let slope_cap = cliff.slope_limit.max(0.0) * (local.d - cliff.toe_m).max(0.0);
            rise = rise.max(bias_rise.min(slope_cap));
        }
        rise = rise.min(crest_rise);
        if rise <= 0.0 {
            return height;
        }

        let mut road_guard = 1.0_f32;
        if local.d > AVALANCHE_ROAD_GUARD_START_M {
            road_guard = crate::protect::avalanche_road_keep(road_dist);
        }
        let w = env_along * road_guard;
        if w <= 0.0 {
            return height;
        }

        let fade = if cliff.fade_m.is_finite() && cliff.fade_m > 0.0 {
            cliff.fade_m
        } else {
            SLOPE_DEFAULT_FADE_M
        };
        let search = cliff.crest_m + fade + CLIFF_ROAD_SEARCH_PAD_M;
        let Some((_, bed_y, _, _)) = self.roads.nearest_segment_deck(x, z, search) else {
            return height;
        };
        let target_y = bed_y + rise;
        if target_y <= height {
            return height;
        }
        height + (target_y - height) * w
    }

    /// Quads beside a course cliff split to 1 m so a coarse triangle cannot
    /// climb from the protected bed onto the face.
    #[must_use]
    pub fn in_cliff_subdivide_zone(&self, x: f32, z: f32) -> bool {
        if self.cliffs.is_empty() {
            return false;
        }
        let road_dist = self.road_segment_distance(x, z);
        self.cliffs.iter().any(|cliff| {
            let face = cliff.as_designed_face();
            let Some(local) = designed_face_local_frame(&face, x, z) else {
                return false;
            };
            local.env_along > 0.0
                && road_dist >= relief::FLAT_M
                && road_dist <= cliff.crest_m + 4.0
                && local.d > 0.0
                && local.d <= cliff.crest_m + cliff.fade_m + 4.0
        })
    }
}

#[cfg(test)]
mod tests;
