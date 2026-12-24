//! Designed heightfield cliff faces on [`Field`](crate::Field).
//!
//! Zone [`cut_bias`](crate::Field) hillsides and avalanche gallery cliff fill
//! already steepen ground beside the road. This module names that earth action:
//! a [`Cliff`] owns the toe, the crest, and the slope limit of one designed
//! face. [`Field::cliff`] raises or steepens that face on the same height
//! stack [`Field::height`] samples. Fill never buries a protected road.

use crate::Field;
use crate::gallery::AVALANCHE_ROAD_GUARD_START_M;
use crate::heightfield::Cliff;
use crate::relief::{self, directed_sidehill_m};

/// Default cliff face slope as rise/run. High enough for an S-curve
/// blasted cut that steepens past a straight ramp on the short run.
pub const CLIFF_SLOPE_LIMIT: f32 = 20.0;

/// Back-bench length past the crest when a designed face does not author one, metres.
pub(crate) const CLIFF_DEFAULT_FADE_M: f32 = 36.0;
/// Along-road feather past both face ends, metres.
pub const CLIFF_ALONG_TAPER_M: f32 = 16.0;
/// Extra search past the crest fade when querying the local road, metres.
const CLIFF_ROAD_SEARCH_PAD_M: f32 = 8.0;

impl Cliff {
    /// Face rise above the toe at lateral distance `d`, metres.
    ///
    /// Zero at and inside [`Self::toe_m`]. Reaches the slope-capped crest
    /// height at [`Self::crest_m`], then holds a back bench across [`Self::fade_m`]
    /// so the cut runs into the hill instead of dropping off the crest.
    #[must_use]
    pub fn face_rise_m(&self, d: f32) -> f32 {
        cliff_face_rise_m(
            d,
            self.toe_m,
            self.crest_m,
            self.crest_height_m,
            self.slope_limit,
            self.fade_m,
        )
    }
}

/// S-curve weight from toe to crest. Stays low near the road, steepens
/// through the cut, then rounds over the top into the models.
fn cliff_s_curve(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
}

/// Rise of a designed cliff face at lateral distance `d`.
///
/// The run from toe to crest caps the crest so the face never exceeds
/// `slope_limit`. The face follows an S-curve: low at the toe, steep
/// through the cut, then rounded down onto the crest. Past the crest
/// the rise holds as a back bench, then releases so natural hillside
/// can take over.
#[must_use]
pub(crate) fn cliff_face_rise_m(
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
        CLIFF_DEFAULT_FADE_M
    };
    if d >= crest_m + fade {
        return 0.0;
    }
    if d >= crest_m {
        return crest_rise;
    }
    let along_face = d - toe_m;
    let curved = crest_rise * cliff_s_curve(along_face / run);
    curved.min(slope_limit * along_face)
}

impl Field {
    /// Designed cliff faces. Applied after gallery mound fill.
    pub fn set_cliffs(&mut self, cliffs: Vec<Cliff>) {
        self.cliffs = cliffs;
        self.refresh_branch_road_elevations();
    }

    /// Earth **Cliff**: raise or steepen a designed face.
    ///
    /// Same operator as [`Self::with_cliffs`]. Uses the authored [`Cliff`]
    /// toe, crest, and slope limit, and reuses directed `cut_bias` sidehill
    /// plus the avalanche gallery road-keep. Raises ground and never buries
    /// a protected road. Cut never raises: this operator only fills.
    #[must_use]
    pub fn cliff(&self, x: f32, z: f32, height: f32) -> f32 {
        self.with_cliffs(x, z, height)
    }

    /// Earth **Cliff** operator for designed faces.
    /// [`Self::cliff`] is the named earth-action entry.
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
        let Some(local) = cliff_local_frame(cliff, x, z) else {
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
        // Positive cut_bias already builds a hillside wall in relief. Keep
        // that rise when it is the taller designed face, still under the
        // cliff slope limit from the toe and never above the designed crest.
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

        let search = cliff.crest_m + cliff.fade_m + CLIFF_ROAD_SEARCH_PAD_M;
        let road_y_here = self
            .roads
            .nearest_segment_deck(x, z, search)
            .map(|(_, bed_y, _, _)| bed_y)
            .unwrap_or(cliff.base_y + local.along * cliff.slope_y);
        let target_y = road_y_here + rise;
        if target_y <= height {
            return height;
        }
        height + (target_y - height) * w
    }

    /// Quads beside a designed face split to 1 m so a coarse triangle cannot
    /// climb from the protected bed onto the cliff.
    #[must_use]
    pub fn in_cliff_subdivide_zone(&self, x: f32, z: f32) -> bool {
        if self.cliffs.is_empty() {
            return false;
        }
        let road_dist = self.road_segment_distance(x, z);
        self.cliffs.iter().any(|cliff| {
            let Some(local) = cliff_local_frame(cliff, x, z) else {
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

struct CliffLocal {
    along: f32,
    d: f32,
    env_along: f32,
}

fn cliff_local_frame(cliff: &Cliff, x: f32, z: f32) -> Option<CliffLocal> {
    if cliff.span_xz.len() >= 2 {
        return cliff_span_frame(cliff, x, z);
    }
    let along = (x - cliff.x) * cliff.dir_x + (z - cliff.z) * cliff.dir_z;
    let abs_along = along.abs();
    let taper_end = cliff.half_length_m + CLIFF_ALONG_TAPER_M;
    if abs_along >= taper_end {
        return None;
    }
    let right_x = -cliff.dir_z;
    let right_z = cliff.dir_x;
    let across = (x - cliff.x) * right_x + (z - cliff.z) * right_z;
    let d = if cliff.cliff_side == 0 {
        across.abs()
    } else {
        across * f32::from(cliff.cliff_side)
    };
    let env_along = if abs_along <= cliff.half_length_m {
        1.0
    } else {
        1.0 - relief::smoothstep(cliff.half_length_m, taper_end, abs_along)
    };
    Some(CliffLocal {
        along,
        d,
        env_along,
    })
}

fn cliff_span_frame(cliff: &Cliff, x: f32, z: f32) -> Option<CliffLocal> {
    let mut best_d_sq = f32::MAX;
    let mut best_along = 0.0_f32;
    let mut best_px = cliff.span_xz[0][0];
    let mut best_pz = cliff.span_xz[0][1];
    let mut best_dir_x = cliff.dir_x;
    let mut best_dir_z = cliff.dir_z;
    let mut walked = 0.0_f32;
    let mut span_len = 0.0_f32;
    for pair in cliff.span_xz.windows(2) {
        let ax = pair[0][0];
        let az = pair[0][1];
        let bx = pair[1][0];
        let bz = pair[1][1];
        let sx = bx - ax;
        let sz = bz - az;
        let seg_len = (sx * sx + sz * sz).sqrt();
        if seg_len <= 1.0e-4 {
            continue;
        }
        let t = (((x - ax) * sx + (z - az) * sz) / (seg_len * seg_len)).clamp(0.0, 1.0);
        let px = ax + sx * t;
        let pz = az + sz * t;
        let dx = x - px;
        let dz = z - pz;
        let d_sq = dx * dx + dz * dz;
        if d_sq < best_d_sq {
            best_d_sq = d_sq;
            best_along = walked + seg_len * t;
            best_px = px;
            best_pz = pz;
            best_dir_x = sx / seg_len;
            best_dir_z = sz / seg_len;
        }
        walked += seg_len;
        span_len += seg_len;
    }
    if span_len <= 1.0e-3 {
        return None;
    }
    // Nearest-point clamp keeps `best_along` inside the span, so measure
    // end overrun from the unclamped projection onto the end segments.
    let env_along = cliff_span_along_env(cliff, x, z)?;
    if env_along <= 0.0 {
        return None;
    }
    let right_x = -best_dir_z;
    let right_z = best_dir_x;
    let across = (x - best_px) * right_x + (z - best_pz) * right_z;
    let d = if cliff.cliff_side == 0 {
        across.abs()
    } else {
        across * f32::from(cliff.cliff_side)
    };
    Some(CliffLocal {
        along: best_along - span_len * 0.5,
        d,
        env_along,
    })
}

fn cliff_span_along_env(cliff: &Cliff, x: f32, z: f32) -> Option<f32> {
    let first = cliff.span_xz.first()?;
    let second = cliff.span_xz.get(1)?;
    let last = cliff.span_xz.last()?;
    let prev = cliff.span_xz.get(cliff.span_xz.len().saturating_sub(2))?;
    let start_dir_x = second[0] - first[0];
    let start_dir_z = second[1] - first[1];
    let start_len = (start_dir_x * start_dir_x + start_dir_z * start_dir_z).sqrt();
    let end_dir_x = last[0] - prev[0];
    let end_dir_z = last[1] - prev[1];
    let end_len = (end_dir_x * end_dir_x + end_dir_z * end_dir_z).sqrt();
    if start_len <= 1.0e-4 || end_len <= 1.0e-4 {
        return None;
    }
    let before = -((x - first[0]) * start_dir_x + (z - first[1]) * start_dir_z) / start_len;
    let after = ((x - last[0]) * end_dir_x + (z - last[1]) * end_dir_z) / end_len;
    if before > 0.0 {
        let env = 1.0 - relief::smoothstep(0.0, CLIFF_ALONG_TAPER_M, before);
        return Some(env);
    }
    if after > 0.0 {
        let env = 1.0 - relief::smoothstep(0.0, CLIFF_ALONG_TAPER_M, after);
        return Some(env);
    }
    Some(1.0)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::heightfield::Cliff;
    use crate::relief;
    use pp_theme::Theme;

    fn straight_field() -> (Field, f32) {
        let samples: Vec<[f32; 3]> = (-100..=500)
            .step_by(4)
            .map(|z| [0.0_f32, 50.0, z as f32])
            .collect();
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;
        (field, base_y)
    }

    fn left_cliff(base_y: f32) -> Cliff {
        Cliff {
            x: 0.0,
            z: 200.0,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: 40.0,
            cliff_side: -1,
            toe_m: 6.8,
            crest_m: 28.0,
            crest_height_m: 22.0,
            slope_limit: 1.20,
            fade_m: 48.0,
            span_xz: Vec::new(),
        }
    }

    #[test]
    fn cliff_face_rise_honours_toe_crest_and_slope_limit() {
        let rise_at_toe = cliff_face_rise_m(6.8, 6.8, 28.0, 22.0, 1.20, 48.0);
        assert_eq!(rise_at_toe, 0.0);
        let mid = cliff_face_rise_m(17.4, 6.8, 28.0, 22.0, 1.20, 48.0);
        let crest = cliff_face_rise_m(28.0, 6.8, 28.0, 22.0, 1.20, 48.0);
        assert!(mid > 0.0 && mid < crest, "face climbs from toe to crest");
        let run = 28.0 - 6.8;
        let quarter = cliff_face_rise_m(6.8 + 0.25 * run, 6.8, 28.0, 22.0, 8.0, 48.0);
        let three_quarter = cliff_face_rise_m(6.8 + 0.75 * run, 6.8, 28.0, 22.0, 8.0, 48.0);
        let s_crest = cliff_face_rise_m(28.0, 6.8, 28.0, 22.0, 8.0, 48.0);
        assert!(
            quarter < 0.25 * s_crest,
            "S-curve should stay low near the toe, got {quarter:.2} vs linear {}",
            0.25 * s_crest
        );
        assert!(
            three_quarter > 0.75 * s_crest,
            "S-curve should round over the top, got {three_quarter:.2} vs linear {}",
            0.75 * s_crest
        );
        assert!(
            crest <= 1.20 * run + 1.0e-4,
            "crest rise {crest:.2} exceeds slope limit over run {run:.2}"
        );
        let steep_request = cliff_face_rise_m(28.0, 6.8, 28.0, 80.0, 1.20, 48.0);
        assert!(
            (steep_request - 1.20 * run).abs() < 1.0e-4,
            "requested crest 80 m must cap at slope_limit * run, got {steep_request:.2}"
        );
        let bench = cliff_face_rise_m(28.0 + 12.0, 6.8, 28.0, 22.0, 1.20, 48.0);
        assert!(
            (bench - crest).abs() < 1.0e-4,
            "past the crest the rise holds as a back bench, got {bench:.2} vs crest {crest:.2}"
        );
        let past = cliff_face_rise_m(28.0 + 48.0, 6.8, 28.0, 22.0, 1.20, 48.0);
        assert_eq!(past, 0.0);
    }

    #[test]
    fn designed_cliff_raises_or_steepens_the_face_and_protects_the_carriageway() {
        let (mut field, base_y) = straight_field();
        let centre_z = 200.0_f32;
        let cliff = left_cliff(base_y);
        // Forward +Z: rider's left is +X. cliff_side = -1 puts the face on +X.
        let carriage = [-4.0_f32, 0.0, 4.0];
        let natural_road: Vec<f32> = carriage
            .iter()
            .map(|&x| field.height(x, centre_z))
            .collect();
        let natural_toe = field.height(cliff.toe_m, centre_z);
        let natural_crest = field.height(cliff.crest_m, centre_z);
        let natural_mid = field.height(0.5 * (cliff.toe_m + cliff.crest_m), centre_z);
        let natural_slope = (natural_crest - natural_toe) / (cliff.crest_m - cliff.toe_m);

        field.set_cliffs(vec![cliff.clone()]);

        for (&x, &nat) in carriage.iter().zip(&natural_road) {
            let h = field.height(x, centre_z);
            assert!(
                (h - nat).abs() < 1.0e-4,
                "carriageway at x={x} must stay protected ({h:.4} vs {nat:.4})"
            );
        }
        let toe_h = field.height(cliff.toe_m, centre_z);
        assert!(
            (toe_h - natural_toe).abs() < 1.0e-4,
            "toe must stay at the natural roadside ({toe_h:.4} vs {natural_toe:.4})"
        );

        let crest_h = field.height(cliff.crest_m, centre_z);
        let mid_x = 0.5 * (cliff.toe_m + cliff.crest_m);
        let mid_h = field.height(mid_x, centre_z);
        assert!(
            crest_h > natural_crest + 4.0 || mid_h > natural_mid + 2.0,
            "cliff should raise or steepen the designed face (crest {crest_h:.2} vs {natural_crest:.2}, mid {mid_h:.2} vs {natural_mid:.2})"
        );
        assert!(
            crest_h > toe_h + 8.0,
            "designed face must climb from toe to crest ({crest_h:.2} vs toe {toe_h:.2})"
        );
        let designed_slope = (crest_h - toe_h) / (cliff.crest_m - cliff.toe_m);
        assert!(
            designed_slope > natural_slope + 0.15,
            "face should steepen ({designed_slope:.3} vs natural {natural_slope:.3})"
        );
        assert!(
            designed_slope <= cliff.slope_limit + 0.08,
            "face slope {designed_slope:.3} exceeds slope limit {}",
            cliff.slope_limit
        );

        let filled = field.cliff(cliff.crest_m, centre_z, natural_crest);
        assert_eq!(
            filled,
            field.with_cliffs(cliff.crest_m, centre_z, natural_crest),
            "cliff is the designed-face operator"
        );
        assert!(
            filled >= natural_crest,
            "cliff fill never lowers the face ({filled:.2} vs {natural_crest:.2})"
        );
        assert_eq!(
            field.cliff(0.0, centre_z, natural_road[1]),
            natural_road[1],
            "cliff must not bury the protected carriageway"
        );
        for shoulder_x in [4.0_f32, 6.0] {
            let plain = {
                let (plain_field, _) = straight_field();
                plain_field.height(shoulder_x, centre_z)
            };
            let kept = field.height(shoulder_x, centre_z);
            assert!(
                (kept - plain).abs() < 1.0e-3,
                "shoulder at x={shoulder_x} must stay off the cliff ({kept:.3} vs {plain:.3})"
            );
        }
        let valley = field.height(-20.0, centre_z);
        let natural_valley = {
            let (plain, _) = straight_field();
            plain.height(-20.0, centre_z)
        };
        assert!(
            (valley - natural_valley).abs() < 1.0e-4,
            "open valley side must stay untouched ({valley:.3} vs {natural_valley:.3})"
        );

        let bench_x = cliff.crest_m + 10.0;
        let bench_h = field.height(bench_x, centre_z);
        assert!(
            bench_h + 0.6 >= crest_h,
            "back bench must stay near crest height instead of dropping ({bench_h:.2} vs crest {crest_h:.2})"
        );
    }

    #[test]
    fn designed_cliff_never_buries_a_nearby_switchback_leg() {
        let mut samples = Vec::new();
        for z in (-100..=500).step_by(4) {
            samples.push([0.0_f32, 50.0, z as f32]);
        }
        let mut with_switchback = samples.clone();
        for z in (120..=280).step_by(4) {
            with_switchback.push([52.0_f32, 35.0, z as f32]);
        }
        let centre_z = 200.0_f32;
        let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;
        let cliff = left_cliff(base_y);

        let mut sw_field = Field::new(&with_switchback, 11);
        sw_field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let nat_switchback = sw_field.height(52.0, centre_z);
        sw_field.set_cliffs(vec![cliff]);
        let guarded = sw_field.height(52.0, centre_z);
        assert!(
            (guarded - nat_switchback).abs() < 1.0e-4,
            "cliff fill must never bury a nearby switchback road leg ({guarded:.3} vs {nat_switchback:.3})"
        );
        let (road_dist, _) = sw_field.road(52.0, centre_z);
        assert!(
            road_dist < 1.5,
            "switchback sample should sit on that carriageway, dist={road_dist:.3}"
        );
    }

    #[test]
    fn empty_cliff_list_leaves_height_unchanged() {
        let (field, _) = straight_field();
        let h = field.height(18.0, 200.0);
        assert_eq!(field.cliff(18.0, 200.0, h), h);
        assert_eq!(field.with_cliffs(18.0, 200.0, h), h);
    }
}
