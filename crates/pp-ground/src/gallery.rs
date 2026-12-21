//! Gallery cliffs, rock-tunnel mounds, and portal holes on [`Field`](crate::Field).

use crate::Field;
use crate::heightfield::GalleryMound;
use crate::relief;

/// Avalanche gallery: lateral distance behind the `+4.25 m` inner retaining wall face where
/// cliff terrain begins rising inside the gallery (`d <= 4.35 m` stays strictly untouched), metres.
pub(crate) const AVALANCHE_WALL_START_M: f32 = 4.55;
/// Avalanche gallery: pulled-back cliff toe distance outside the gallery ends, metres.
pub(crate) const AVALANCHE_OPEN_TOE_START_M: f32 = 6.8;
/// Avalanche gallery: lateral distance where terrain meets the snow-talus roof lip flush, metres.
pub(crate) const AVALANCHE_ROOF_LIP_M: f32 = 6.40;
/// Avalanche gallery: outer edge of the widened snow-talus roof apron (`X = -9.20 m`), metres.
pub(crate) const AVALANCHE_APRON_END_M: f32 = 9.50;
/// Avalanche gallery: natural rocky cliff toe ramp end outside the gallery ends, metres.
pub(crate) const AVALANCHE_OPEN_TOE_KNEE_M: f32 = 16.0;
/// Avalanche gallery: lateral distance where the steep rocky avalanche chute climbs to ridge crest, metres.
pub(crate) const AVALANCHE_CLIMB_END_M: f32 = 42.0;
/// Avalanche gallery: lateral distance where the broad mountain ridge begins fading into natural relief, metres.
pub(crate) const AVALANCHE_FADE_START_M: f32 = 95.0;
/// Avalanche gallery: outer lateral reach of the mountainside shoulder, metres.
pub(crate) const AVALANCHE_OUTER_M: f32 = 185.0;
/// Avalanche gallery: along-road feather length past both gallery ends for cliff continuity, metres.
pub(crate) const AVALANCHE_ALONG_TAPER_M: f32 = 105.0;
/// Avalanche gallery: cheek overlap past `half_length_m` before pulling back the cliff toe, metres.
pub(crate) const AVALANCHE_CHEEK_HOLD_M: f32 = 1.5;
/// Avalanche gallery: distance past `half_length_m` where the open cliff toe reaches `6.8 m`, metres.
pub(crate) const AVALANCHE_TOE_SHIFT_END_M: f32 = 16.0;
/// Avalanche gallery: lateral band over which multi-frequency granite crags blend in, metres.
pub(crate) const AVALANCHE_CRAG_START_M: f32 = 12.0;
pub(crate) const AVALANCHE_CRAG_FULL_M: f32 = 28.0;
/// Avalanche gallery: peak alpine rock/ridge crag relief amplitude on the upper chute, metres.
pub(crate) const AVALANCHE_CRAG_AMP_M: f32 = 3.0;
/// Avalanche gallery: lateral band where the outer switchback road-leg guard blends in, metres.
pub(crate) const AVALANCHE_ROAD_GUARD_START_M: f32 = 14.0;
pub(crate) const AVALANCHE_ROAD_GUARD_END_M: f32 = 18.0;
/// Avalanche gallery: road distance inside which another switchback leg stays unburied, metres.
pub(crate) const AVALANCHE_ROAD_KEEP_START_M: f32 = 6.5;
/// Avalanche gallery: road distance beyond which full outer mountainside lift resumes, metres.
pub(crate) const AVALANCHE_ROAD_KEEP_END_M: f32 = 14.0;
/// Avalanche gallery: road distance guard outside gallery ends to protect curving approaches, metres.
pub(crate) const AVALANCHE_OUTSIDE_ROAD_KEEP_START_M: f32 = 5.2;
pub(crate) const AVALANCHE_OUTSIDE_ROAD_KEEP_END_M: f32 = 9.5;

impl Field {
    /// Mountainside spurs for galleries and rock tunnels. Applied after bridge notches.
    pub fn set_gallery_mounds(&mut self, mounds: Vec<GalleryMound>) {
        self.gallery_mounds = mounds;
        self.refresh_branch_road_elevations();
    }
    /// Fast chunk-level AABB test for whether any `RockTunnel` portal doorway
    /// can intersect `[min_x, max_x] × [min_z, max_z]`.
    #[must_use]
    pub fn box_intersects_tunnel_portal_hole(
        &self,
        min_x: f32,
        max_x: f32,
        min_z: f32,
        max_z: f32,
    ) -> bool {
        for mound in &self.gallery_mounds {
            if mound.cliff_side != 0 {
                continue;
            }
            let r = mound.half_length_m + 12.0;
            if mound.x + r >= min_x
                && mound.x - r <= max_x
                && mound.z + r >= min_z
                && mound.z - r <= max_z
            {
                return true;
            }
        }
        false
    }

    fn in_tunnel_portal_box(
        &self,
        x: f32,
        z: f32,
        inner_m: f32,
        outer_m: f32,
        half_width_m: f32,
    ) -> bool {
        for mound in &self.gallery_mounds {
            if mound.cliff_side != 0 {
                continue;
            }
            let along = (x - mound.x) * mound.dir_x + (z - mound.z) * mound.dir_z;
            let abs_along = along.abs();
            let hole_inner = (mound.half_length_m - inner_m).max(0.0);
            let hole_outer = mound.half_length_m + outer_m;
            if abs_along < hole_inner || abs_along > hole_outer {
                continue;
            }
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            if across.abs() <= half_width_m {
                return true;
            }
        }
        false
    }

    /// Returns `true` strictly inside the entrance and exit doorway openings of
    /// any `RockTunnel` (`cliff_side == 0`) mound so terrain chunk meshing cuts
    /// cleanly through the rising earth curtain without exposing sky past the
    /// `±8.2 m` stone wing-walls or above the `+8.80 m` stone portal cornice.
    #[must_use]
    pub fn in_tunnel_portal_hole(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(x, z, 2.2, 3.2, 4.15)
    }

    /// Returns `true` in a compact ring around the entrance and exit doorways
    /// of any `RockTunnel` (`cliff_side == 0`) mound so chunk meshing can
    /// subdivide only those portal quads into `1 m` sub-quads for a razor-clean
    /// `±4.15 m` doorway cutout at any tunnel angle.
    #[must_use]
    pub fn in_tunnel_portal_subdivide_zone(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(x, z, 6.0, 6.0, 6.5)
    }
    pub(crate) fn with_gallery_mounds(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.gallery_mounds.is_empty() {
            return height;
        }
        let mut out = height;
        for mound in &self.gallery_mounds {
            let along = (x - mound.x) * mound.dir_x + (z - mound.z) * mound.dir_z;
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            if mound.cliff_side != 0 {
                out = self.avalanche_gallery_cliff_height(mound, x, z, along, across, out);
                continue;
            }
            let abs_along = along.abs();
            let d = across.abs();
            if d >= 46.0 || abs_along > mound.half_length_m + 12.0 {
                continue;
            }
            let env_across = if d <= 14.0 {
                1.0
            } else {
                1.0 - relief::smoothstep(14.0, 46.0, d)
            };
            // Centerline roof over the tunnel barrel: sits at +8.15 m right behind
            // the stone headwall (half_length_m - 2.2 m) — +1.0 m above the +7.15 m
            // outer barrel vault and -0.65 m below the +8.80 m stone parapet cornice —
            // then climbs smoothly inward to full peak_height_m by half_length_m - 14.0 m,
            // while clearing down to road level by half_length_m + 3.0 m.
            let peak = mound.peak_height_m;
            let portal_roof_m = 8.15_f32.min(peak);
            let peak_start = (mound.half_length_m - 14.0).max(0.0);
            let portal_back = (mound.half_length_m - 2.2).max(0.0);
            let road_clear = mound.half_length_m + 3.0;
            let roof_m = if abs_along <= peak_start {
                peak
            } else if abs_along <= portal_back {
                let t = relief::smoothstep(peak_start, portal_back, abs_along);
                peak + (portal_roof_m - peak) * t
            } else if abs_along < road_clear {
                let t = relief::smoothstep(portal_back, road_clear, abs_along);
                portal_roof_m * (1.0 - t)
            } else {
                0.0
            };
            // Mountain flanks outside the doorway rise smoothly over
            // half_length_m + 12.0 -> half_length_m - 6.0 into and behind the
            // ±8.2 m stepped stone wing-walls while keeping the open approach road
            // (|across| <= 4.5, abs_along >= half_length_m + 3.0) clear at road level.
            let flank_peak = (mound.half_length_m - 6.0).max(0.0);
            let flank_end = mound.half_length_m + 12.0;
            let flank_env = if abs_along <= flank_peak {
                1.0
            } else {
                1.0 - relief::smoothstep(flank_peak, flank_end, abs_along)
            };
            let flank_m = peak * flank_env;
            let flank_blend = relief::smoothstep(4.5, 8.2, d);
            let rise_m = (roof_m * (1.0 - flank_blend) + flank_m * flank_blend) * env_across;
            if rise_m <= 0.0 {
                continue;
            }
            let road_y_here = mound.base_y + along * mound.slope_y;
            let target_y = road_y_here + rise_m;
            out = out.max(target_y);
        }
        out
    }

    /// Broad, continuous alpine mountainside cliff anchoring an avalanche gallery.
    ///
    /// Keeps the entire clear roadway (`|d| <= 4.35 m`) and open valley side (`d < 0`)
    /// 100% untouched, locks flush with the uphill snow-talus roof apron (`d = 4.55..9.5 m`),
    /// climbs continuously up a steep cragged alpine avalanche chute (`d = 9.5..42 m` to
    /// `+28..33 m`), holds a broad mountain ridge (`d = 42..95 m`) before blending very
    /// gradually into the surrounding alpine massif (`d = 95..185 m`), and feathers
    /// smoothly along the road for `105 m` past both ends with a pulled-back open toe
    /// (`d_start = 6.8 m`) and a `road_segment_distance` switchback guard.
    fn avalanche_gallery_cliff_height(
        &self,
        mound: &GalleryMound,
        x: f32,
        z: f32,
        along: f32,
        across: f32,
        height: f32,
    ) -> f32 {
        let abs_along = along.abs();
        let taper_end = mound.half_length_m + AVALANCHE_ALONG_TAPER_M;
        if abs_along >= taper_end {
            return height;
        }
        let d = across * (mound.cliff_side as f32);
        if d <= AVALANCHE_WALL_START_M || d >= AVALANCHE_OUTER_M {
            return height;
        }

        let env_along = if abs_along <= mound.half_length_m {
            1.0
        } else {
            1.0 - relief::smoothstep(mound.half_length_m, taper_end, abs_along)
        };
        let outside_t = relief::smoothstep(
            mound.half_length_m + AVALANCHE_CHEEK_HOLD_M,
            mound.half_length_m + AVALANCHE_TOE_SHIFT_END_M,
            abs_along,
        );
        let d_start = AVALANCHE_WALL_START_M
            + (AVALANCHE_OPEN_TOE_START_M - AVALANCHE_WALL_START_M) * outside_t;
        if d <= d_start {
            return height;
        }
        let d_knee =
            AVALANCHE_ROOF_LIP_M + (AVALANCHE_OPEN_TOE_KNEE_M - AVALANCHE_ROOF_LIP_M) * outside_t;
        let toe = relief::smoothstep(d_start, d_knee, d);

        let peak = mound.peak_height_m;
        let roof_lip_m = 9.2_f32.min(peak);
        let apron_outer_m = 10.65_f32.min(peak);
        let chute_crest_m = (peak * 1.82).max(peak + 11.5);
        let ridge_top_m = chute_crest_m + (peak * 0.20).min(3.5);

        let base_m = if d <= AVALANCHE_ROOF_LIP_M {
            roof_lip_m
        } else if d <= AVALANCHE_APRON_END_M {
            let u = (d - AVALANCHE_ROOF_LIP_M) / (AVALANCHE_APRON_END_M - AVALANCHE_ROOF_LIP_M);
            roof_lip_m + (apron_outer_m - roof_lip_m) * u
        } else if d <= AVALANCHE_CLIMB_END_M {
            let u = (d - AVALANCHE_APRON_END_M) / (AVALANCHE_CLIMB_END_M - AVALANCHE_APRON_END_M);
            let t = u * (1.42 - 0.42 * u);
            apron_outer_m + (chute_crest_m - apron_outer_m) * t
        } else if d <= AVALANCHE_FADE_START_M {
            let v = (d - AVALANCHE_CLIMB_END_M) / (AVALANCHE_FADE_START_M - AVALANCHE_CLIMB_END_M);
            chute_crest_m + (ridge_top_m - chute_crest_m) * (v * (2.0 - v))
        } else {
            ridge_top_m
        };

        // Subtle multi-frequency cleaved granite & snow couloir crags above the roof apron.
        let crag_env = relief::smoothstep(AVALANCHE_CRAG_START_M, AVALANCHE_CRAG_FULL_M, d);
        let crag_m = if crag_env > 0.0 {
            let phase = structure_phase(mound.x, mound.z, mound.dir_x, mound.dir_z);
            let rib1 = (along * 0.055 + d * 0.022 + phase).sin();
            let s2 = (along * 0.115 - d * 0.048 + phase * 1.7 + 0.9).sin();
            let rib2 = 0.65 - 1.30 * s2.abs();
            let ledge = (d * 0.19 + along * 0.042 + phase * 2.3).sin()
                * (along * 0.083 - d * 0.031 + phase).cos();
            let crag_amp_m = AVALANCHE_CRAG_AMP_M * (peak / 16.5).clamp(0.4, 1.5);
            crag_env * crag_amp_m * (0.50 * rib1 + 0.34 * rib2 + 0.16 * ledge)
        } else {
            0.0
        };
        let raw_height_m = (base_m + crag_m).max(0.0);

        let outer_fade = if d <= AVALANCHE_FADE_START_M {
            1.0
        } else {
            1.0 - relief::smoothstep(AVALANCHE_FADE_START_M, AVALANCHE_OUTER_M, d)
        };

        // Guard any switchback road leg beyond d > 14 m, plus curving approach/exit road
        // carriageways outside the gallery ends.
        let mut road_guard = 1.0_f32;
        let outer_guard_mix =
            relief::smoothstep(AVALANCHE_ROAD_GUARD_START_M, AVALANCHE_ROAD_GUARD_END_M, d);
        let outside_guard_mix = relief::smoothstep(
            mound.half_length_m + 3.0,
            mound.half_length_m + 12.0,
            abs_along,
        );
        if outer_guard_mix > 0.0 || outside_guard_mix > 0.0 {
            let road_dist = self.road_segment_distance(x, z);
            if outer_guard_mix > 0.0 {
                let protect = relief::smoothstep(
                    AVALANCHE_ROAD_KEEP_START_M,
                    AVALANCHE_ROAD_KEEP_END_M,
                    road_dist,
                );
                road_guard = road_guard.min(1.0 - outer_guard_mix * (1.0 - protect));
            }
            if outside_guard_mix > 0.0 {
                let protect = relief::smoothstep(
                    AVALANCHE_OUTSIDE_ROAD_KEEP_START_M,
                    AVALANCHE_OUTSIDE_ROAD_KEEP_END_M,
                    road_dist,
                );
                road_guard = road_guard.min(1.0 - outside_guard_mix * (1.0 - protect));
            }
        }

        let w = env_along * toe * outer_fade * road_guard;
        if w <= 0.0 {
            return height;
        }
        let road_y_here = mound.base_y + along * mound.slope_y;
        let full_target_y = road_y_here + raw_height_m;
        if full_target_y <= height {
            return height;
        }
        height + (full_target_y - height) * w
    }
}

pub(crate) fn structure_phase(x: f32, z: f32, dir_x: f32, dir_z: f32) -> f32 {
    let mut h = x.to_bits().wrapping_mul(0x9E37_79B1)
        ^ z.to_bits().wrapping_mul(0x85EB_CA77)
        ^ dir_x.to_bits().wrapping_mul(0xC2B2_AE35)
        ^ dir_z.to_bits().wrapping_mul(0x27D4_EB2F);
    h ^= h >> 15;
    h = h.wrapping_mul(0x2C1B_3C6D);
    h ^= h >> 12;
    (h & 0x00FF_FFFF) as f32 * (std::f32::consts::TAU / 16_777_216.0)
}
