//! Designed heightfield slope faces on [`Field`](crate::Field).
//!
//! Zone [`cut_bias`](crate::Field) hillsides and avalanche gallery cliff fill
//! already steepen ground beside the road. A [`Slope`](crate::Slope) owns the toe,
//! the crest, and the slope limit of one designed face without course JSON.
//! [`Field::slope`] raises or steepen that face on the height stack.
//! [`crate::Cliff`] reuses the slope rise function for authored course cliffs.

use crate::Field;
use crate::designed_face::{DesignedFace, designed_face_local_frame};
use crate::gallery::AVALANCHE_ROAD_GUARD_START_M;
use crate::heightfield::Slope;
use crate::relief::{self, directed_sidehill_m};

/// Default designed-face slope as rise/run. High enough for an S-curve
/// blasted cut that steepens past a straight ramp on the short run.
pub const SLOPE_LIMIT: f32 = 20.0;

/// Back-bench length past the crest when a designed face does not author one, metres.
pub(crate) const SLOPE_DEFAULT_FADE_M: f32 = 36.0;
/// Along-road feather past both face ends, metres.
pub const SLOPE_ALONG_TAPER_M: f32 = 16.0;
/// Extra search past the crest fade when querying the local road, metres.
const SLOPE_ROAD_SEARCH_PAD_M: f32 = 8.0;

impl Slope {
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
            along_taper_m: SLOPE_ALONG_TAPER_M,
        }
    }
}

/// S-curve weight from toe to crest. Stays low near the road, steepens
/// through the cut, then rounds over the top into the models.
fn slope_s_curve(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
}

/// Rise of a designed slope face at lateral distance `d`.
#[must_use]
pub(crate) fn slope_face_rise_m(
    d: f32,
    toe_m: f32,
    crest_m: f32,
    crest_height_m: f32,
    slope_limit: f32,
    fade_m: f32,
) -> f32 {
    if !d.is_finite()
        || !toe_m.is_finite()
        || !crest_m.is_finite()
        || !crest_height_m.is_finite()
        || !slope_limit.is_finite()
        || crest_m <= toe_m
        || crest_height_m <= 0.0
        || slope_limit <= 0.0
        || d <= toe_m
    {
        return 0.0;
    }
    let run = crest_m - toe_m;
    let crest_rise = crest_height_m.min(slope_limit * run);
    let fade = if fade_m.is_finite() && fade_m > 0.0 {
        fade_m
    } else {
        SLOPE_DEFAULT_FADE_M
    };
    if d >= crest_m + fade {
        return 0.0;
    }
    if d >= crest_m {
        return crest_rise;
    }
    let along_face = d - toe_m;
    let curved = crest_rise * slope_s_curve(along_face / run);
    curved.min(slope_limit * along_face)
}

impl Field {
    /// Designed slope faces for tests or future authored `slopes`. Not course `cliffs`.
    pub fn set_slopes(&mut self, slopes: Vec<Slope>) {
        self.slopes = slopes;
        self.refresh_branch_road_elevations();
    }

    /// Earth **Slope**: raise or steepen a designed face.
    #[must_use]
    pub fn slope(&self, x: f32, z: f32, height: f32) -> f32 {
        self.with_slopes(x, z, height)
    }

    /// Earth **Slope** operator for designed faces.
    pub(crate) fn with_slopes(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.slopes.is_empty() {
            return height;
        }
        let mut out = height;
        for slope in &self.slopes {
            out = self.apply_slope(slope, x, z, out);
        }
        out
    }

    fn apply_slope(&self, slope: &Slope, x: f32, z: f32, height: f32) -> f32 {
        let face = slope.as_designed_face();
        let Some(local) = designed_face_local_frame(&face, x, z) else {
            return height;
        };
        if local.d <= slope.toe_m {
            return height;
        }

        let road_dist = self.road_segment_distance(x, z);
        if road_dist <= slope.toe_m.max(relief::FLAT_M) {
            return height;
        }

        let env_along = local.env_along;
        if env_along <= 0.0 {
            return height;
        }

        let mut rise = slope.face_rise_m(local.d);
        let run = (slope.crest_m - slope.toe_m).max(0.0);
        let crest_rise = slope.crest_height_m.min(slope.slope_limit.max(0.0) * run);
        let (dist, _, _) = self.road_inputs(x, z);
        let cut_bias = self.cut_bias_at(x, z, dist);
        if cut_bias > 0.0 {
            let bias_rise = directed_sidehill_m(cut_bias, dist, &self.relief).max(0.0);
            let slope_cap = slope.slope_limit.max(0.0) * (local.d - slope.toe_m).max(0.0);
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

        let search = slope.crest_m + slope.fade_m + SLOPE_ROAD_SEARCH_PAD_M;
        let Some((_, bed_y, _, _)) = self.roads.nearest_segment_deck(x, z, search) else {
            return height;
        };
        let target_y = bed_y + rise;
        if target_y <= height {
            return height;
        }
        height + (target_y - height) * w
    }

    /// Quads beside a designed slope split to 1 m when slopes are present.
    #[must_use]
    pub fn in_slope_subdivide_zone(&self, x: f32, z: f32) -> bool {
        if self.slopes.is_empty() {
            return false;
        }
        let road_dist = self.road_segment_distance(x, z);
        self.slopes.iter().any(|slope| {
            let face = slope.as_designed_face();
            let Some(local) = designed_face_local_frame(&face, x, z) else {
                return false;
            };
            local.env_along > 0.0
                && road_dist >= relief::FLAT_M
                && road_dist <= slope.crest_m + 4.0
                && local.d > 0.0
                && local.d <= slope.crest_m + slope.fade_m + 4.0
        })
    }
}

#[cfg(test)]
mod tests;
