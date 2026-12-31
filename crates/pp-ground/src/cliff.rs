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

fn cliff_hash2(ix: i32, iz: i32, seed: u32) -> f32 {
    let mut n = (ix as u32)
        .wrapping_mul(374_761_393)
        .wrapping_add((iz as u32).wrapping_mul(668_265_263))
        .wrapping_add(seed.wrapping_mul(1_442_695_041));
    n = (n ^ (n >> 13)).wrapping_mul(1_274_126_177);
    ((n ^ (n >> 16)) & 0x00ff_ffff) as f32 / 16_777_215.0
}

fn cliff_value_noise(x: f32, z: f32, freq: f32, seed: u32) -> f32 {
    let sx = x * freq;
    let sz = z * freq;
    let ix = sx.floor() as i32;
    let iz = sz.floor() as i32;
    let fx = sx - ix as f32;
    let fz = sz - iz as f32;
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uz = fz * fz * (3.0 - 2.0 * fz);
    let a = cliff_hash2(ix, iz, seed);
    let b = cliff_hash2(ix + 1, iz, seed);
    let c = cliff_hash2(ix, iz + 1, seed);
    let d = cliff_hash2(ix + 1, iz + 1, seed);
    let ab = a + (b - a) * ux;
    let cd = c + (d - c) * ux;
    (ab + (cd - ab) * uz) * 2.0 - 1.0
}

/// Organic multi-scale imperfections for an authored cliff at world `(x, z)`:
/// `(lateral_warp_m, crest_height_mult, ledge_jitter_m, back_undulation_m)`.
fn cliff_imperfections(x: f32, z: f32, run_m: f32) -> (f32, f32, f32, f32) {
    // Broad buttress spurs & eroded alcoves (~48 m wavelength) + crag ribs (~15 m) + fracture chips (~6 m).
    let n_broad = cliff_value_noise(x + 17.3, z - 11.9, 1.0 / 48.0, 101);
    let n_mid = cliff_value_noise(x - 31.7, z + 23.4, 1.0 / 15.0, 211);
    let n_fine = cliff_value_noise(x + 7.1, z + 41.8, 1.0 / 6.0, 307);

    // Push/pull the cliff face setback organically, bounded to keep the toe clear.
    let max_warp = (run_m * 0.52).clamp(1.2, 3.6);
    let lateral_warp_m = (n_broad * 0.58 + n_mid * 0.30 + n_fine * 0.12) * max_warp;

    // Undulating weathered rim skyline (~64 m ridges/notches + ~21 m crags + ~7.5 m chips).
    let h_broad = cliff_value_noise(x - 53.2, z + 19.6, 1.0 / 64.0, 409);
    let h_mid = cliff_value_noise(x + 29.4, z - 37.1, 1.0 / 21.0, 521);
    let h_fine = cliff_value_noise(x - 13.8, z - 8.5, 1.0 / 7.5, 613);
    let crest_height_mult = (1.0 + h_broad * 0.22 + h_mid * 0.10 + h_fine * 0.04).clamp(0.76, 1.28);

    // Subtle eroded mid-face rock ledges / talus bumps so the S-curve isn't fiberglass-smooth.
    let ledge_jitter_m = (n_mid * 0.65 + n_fine * 0.35) * 1.15;

    // Rolling back-slope hills behind the rim so the top never reads as a flat concrete tabletop.
    let back_undulation_m = h_broad * 2.6 + n_mid * 1.1 + h_fine * 0.45;
    (
        lateral_warp_m,
        crest_height_mult,
        ledge_jitter_m,
        back_undulation_m,
    )
}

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
        self.cliff_bounds = cliffs
            .iter()
            .map(|cliff| {
                let pad = cliff.crest_m + cliff.fade_m + CLIFF_ALONG_TAPER_M + 6.0;
                if cliff.span_xz.is_empty() {
                    let r = cliff.half_length_m + pad;
                    [cliff.x - r, cliff.x + r, cliff.z - r, cliff.z + r]
                } else {
                    let mut min_x = f32::INFINITY;
                    let mut max_x = f32::NEG_INFINITY;
                    let mut min_z = f32::INFINITY;
                    let mut max_z = f32::NEG_INFINITY;
                    for &[px, pz] in &cliff.span_xz {
                        min_x = min_x.min(px);
                        max_x = max_x.max(px);
                        min_z = min_z.min(pz);
                        max_z = max_z.max(pz);
                    }
                    [min_x - pad, max_x + pad, min_z - pad, max_z + pad]
                }
            })
            .collect();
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
        for (index, cliff) in self.cliffs.iter().enumerate() {
            if let Some(&[min_x, max_x, min_z, max_z]) = self.cliff_bounds.get(index)
                && (x < min_x || x > max_x || z < min_z || z > max_z)
            {
                continue;
            }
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

        let run = (cliff.crest_m - cliff.toe_m).max(0.0);
        let fade = if cliff.fade_m.is_finite() && cliff.fade_m > 0.0 {
            cliff.fade_m
        } else {
            SLOPE_DEFAULT_FADE_M
        };

        // Organic geological imperfections: wandering buttress setback, undulating crest
        // skyline, mid-face ledges, and a rolling back-bench fade (never a flat tabletop).
        let (lateral_warp_m, crest_mult, ledge_jitter_m, back_undulation_m) =
            cliff_imperfections(x, z, run);
        // Ramp lateral warp smoothly from zero right at `toe_m` so the toe stays strictly
        // clear of the carriageway while the face juts and recedes organically behind it.
        let past_toe = (local.d - cliff.toe_m).max(0.0);
        let warp_ramp = relief::smoothstep(0.0, (run * 0.45).clamp(1.2, 4.0), past_toe);
        let warped_d = (local.d + lateral_warp_m * warp_ramp).max(cliff.toe_m);

        let base_crest_rise = cliff.crest_height_m.min(cliff.slope_limit.max(0.0) * run);
        let varied_crest_rise = base_crest_rise * crest_mult;
        let mut rise = slope_face_rise_m(
            warped_d,
            cliff.toe_m,
            cliff.crest_m,
            varied_crest_rise,
            cliff.slope_limit,
            fade,
        );

        // Add subtle rocky ledge irregularities along the steep face, faded at toe & far back.
        let face_frac = if run > 1.0e-3 {
            ((warped_d - cliff.toe_m) / run).clamp(0.0, 1.0)
        } else {
            1.0
        };
        let mid_face_env = relief::smoothstep(0.05, 0.28, face_frac)
            * (1.0 - relief::smoothstep(0.75, 1.0, face_frac));
        let slope_cap = cliff.slope_limit.max(0.0) * past_toe;
        rise = (rise + ledge_jitter_m * mid_face_env).clamp(0.0, slope_cap);

        // Behind the crest, undulate gently and roll naturally back down into the hillside
        // across the outer portion of `fade` instead of holding a razor-flat shelf.
        if local.d > cliff.crest_m && fade > 1.0 {
            let back_t = ((local.d - cliff.crest_m) / fade).clamp(0.0, 1.0);
            let back_taper = 1.0 - relief::smoothstep(0.50, 1.0, back_t);
            let undulate_env = relief::smoothstep(0.0, 0.25, back_t) * back_taper;
            rise = (rise * (0.25 + 0.75 * back_taper) + back_undulation_m * undulate_env)
                .clamp(0.0, slope_cap);
        }

        let (dist, _, _) = self.road_inputs(x, z);
        let cut_bias = self.cut_bias_at(x, z, dist);
        if cut_bias > 0.0 {
            let bias_rise = directed_sidehill_m(cut_bias, dist, &self.relief).max(0.0);
            rise = rise.max(bias_rise.min(slope_cap));
        }
        rise = rise.min(varied_crest_rise + 3.0);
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
        let mut any_in_bounds = false;
        for &[min_x, max_x, min_z, max_z] in &self.cliff_bounds {
            if x >= min_x && x <= max_x && z >= min_z && z <= max_z {
                any_in_bounds = true;
                break;
            }
        }
        if !any_in_bounds && !self.cliff_bounds.is_empty() {
            return false;
        }
        let road_dist = self.road_segment_distance(x, z);
        self.cliffs.iter().enumerate().any(|(index, cliff)| {
            if let Some(&[min_x, max_x, min_z, max_z]) = self.cliff_bounds.get(index)
                && (x < min_x || x > max_x || z < min_z || z > max_z)
            {
                return false;
            }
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
