//! Gallery cliffs, rock-tunnel mounds, and portal holes on [`Field`](crate::Field).
//!
//! A rock tunnel is a continuous tube: roof, walls, and floor. [`Field::height`]
//! is a heightfield, one Y per XZ, so it cannot hold a roof and a floor at the
//! same XZ. The tube interior stays the authored `pp_rock_tunnel_*` mesh.
//!
//! Tunnel contract:
//! - **Fill** the roof: raise the mountain over the road and meet the portal
//!   wing-walls.
//! - **Protect** the approach: the open road in front of the portal stays at
//!   road level.
//! - Keep **interior samples out of the roadbed** so a higher crossing road
//!   owns the hillside.
//! - **Hole** is leftover for the doorway the heightfield cannot close.
//!   Terrain beside the wing-walls stays continuous.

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

/// Rock tunnel: leftover doorway hole, metres inside `half_length_m`.
///
/// Covers the portal back (`0.5 m` inside the mound end) plus half of the
/// `1 m` subdivider cell. The old `2.2 m` bite punched the barrel roof.
pub(crate) const ROCK_TUNNEL_PORTAL_HOLE_INNER_M: f32 = 1.0;
/// Rock tunnel: leftover doorway hole, metres outside `half_length_m`.
///
/// Covers the portal mouth while fill is still above the riding surface.
/// The old `3.2 m` bite ran onto the approach after fill had cleared.
pub(crate) const ROCK_TUNNEL_PORTAL_HOLE_OUTER_M: f32 = 2.5;
/// Rock tunnel: leftover doorway hole half-width, metres.
///
/// Matches the stone opening. `|across| >= 4.25 m` stays solid so terrain
/// beside the wing-walls is continuous.
pub(crate) const ROCK_TUNNEL_PORTAL_HOLE_HALF_WIDTH_M: f32 = 4.15;
/// Rock tunnel: `1 m` subdivider ring inside `half_length_m`, metres.
pub(crate) const ROCK_TUNNEL_PORTAL_SUBDIVIDE_INNER_M: f32 = 6.0;
/// Rock tunnel: `1 m` subdivider ring outside `half_length_m`, metres.
pub(crate) const ROCK_TUNNEL_PORTAL_SUBDIVIDE_OUTER_M: f32 = 6.0;
/// Rock tunnel: `1 m` subdivider ring half-width, metres.
pub(crate) const ROCK_TUNNEL_PORTAL_SUBDIVIDE_HALF_WIDTH_M: f32 = 6.5;
/// Rock tunnel: portal wing-wall outer face, metres from the centreline.
pub(crate) const ROCK_TUNNEL_WING_WALL_M: f32 = 8.2;
/// Rock tunnel: approach half-width kept clear of roof fill, metres.
pub(crate) const ROCK_TUNNEL_APPROACH_CLEAR_HALF_M: f32 = 4.5;
/// Rock tunnel: fill returns to the approach road this far past `half_length_m`, metres.
pub(crate) const ROCK_TUNNEL_APPROACH_CLEAR_ALONG_M: f32 = 3.0;

impl Field {
    /// Mountainside spurs for galleries and rock tunnels. Applied after bridge notches.
    pub fn set_gallery_mounds(&mut self, mounds: Vec<GalleryMound>) {
        self.gallery_mounds = mounds;
        self.refresh_branch_road_elevations();
    }

    /// Earth **Fill**: raise gallery cliffs and rock-tunnel roofs.
    ///
    /// Same operator as [`Self::with_gallery_mounds`]. Raises ground and never
    /// drops a protected road.
    #[must_use]
    pub fn fill(&self, x: f32, z: f32, height: f32) -> f32 {
        self.with_gallery_mounds(x, z, height)
    }

    /// Fast chunk-level AABB test for whether any terrain hole can intersect
    /// `[min_x, max_x] × [min_z, max_z]`. Today that is a rock-tunnel portal.
    #[must_use]
    pub fn box_intersects_terrain_hole(
        &self,
        min_x: f32,
        max_x: f32,
        min_z: f32,
        max_z: f32,
    ) -> bool {
        self.box_intersects_tunnel_portal_hole(min_x, max_x, min_z, max_z)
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

    /// Leftover hole for the rock-tunnel doorway the heightfield cannot close.
    ///
    /// `Field::height` fills the mountain and meets the `±8.2 m` wing-walls.
    /// This query marks only the stone mouth (`±4.15 m`) so mesh skip can keep
    /// that doorway open. Terrain beside the wing-walls stays continuous.
    #[must_use]
    pub fn in_tunnel_portal_hole(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(
            x,
            z,
            ROCK_TUNNEL_PORTAL_HOLE_INNER_M,
            ROCK_TUNNEL_PORTAL_HOLE_OUTER_M,
            ROCK_TUNNEL_PORTAL_HOLE_HALF_WIDTH_M,
        )
    }

    /// Earth **Hole**: terrain triangles the chunk mesh must omit.
    ///
    /// Today that is the leftover rock-tunnel doorway
    /// ([`Self::in_tunnel_portal_hole`]). Later holes, such as a river channel,
    /// join this query.
    #[must_use]
    pub fn in_terrain_hole(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_hole(x, z)
    }

    /// Compact ring where coarse quads that touch a terrain hole subdivide
    /// first. Today that is the rock-tunnel portal ring.
    #[must_use]
    pub fn in_terrain_hole_subdivide_zone(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_subdivide_zone(x, z)
    }

    /// Returns `true` in a compact ring around the entrance and exit doorways
    /// of any `RockTunnel` (`cliff_side == 0`) mound so chunk meshing can
    /// subdivide only those portal quads into `1 m` sub-quads for a razor-clean
    /// doorway cutout at any tunnel angle. The leftover hole stays inside this
    /// ring.
    #[must_use]
    pub fn in_tunnel_portal_subdivide_zone(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(
            x,
            z,
            ROCK_TUNNEL_PORTAL_SUBDIVIDE_INNER_M,
            ROCK_TUNNEL_PORTAL_SUBDIVIDE_OUTER_M,
            ROCK_TUNNEL_PORTAL_SUBDIVIDE_HALF_WIDTH_M,
        )
    }

    /// Earth **Fill** operator for gallery cliffs and rock-tunnel roofs.
    /// [`Self::fill`] is the named earth-action entry.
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
            let road_clear = mound.half_length_m + ROCK_TUNNEL_APPROACH_CLEAR_ALONG_M;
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
            let flank_blend = relief::smoothstep(
                ROCK_TUNNEL_APPROACH_CLEAR_HALF_M,
                ROCK_TUNNEL_WING_WALL_M,
                d,
            );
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
                let protect = crate::protect::avalanche_road_keep(road_dist);
                road_guard = road_guard.min(1.0 - outer_guard_mix * (1.0 - protect));
            }
            if outside_guard_mix > 0.0 {
                let protect = crate::protect::avalanche_outside_road_keep(road_dist);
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::heightfield::GalleryMound;
    use pp_theme::Theme;

    #[test]
    fn rock_tunnel_mound_arches_real_mountain_over_tunnel_with_portal_holes() {
        let samples: Vec<[f32; 3]> = (-100..=500)
            .step_by(4)
            .map(|z| [0.0_f32, 50.0, z as f32])
            .collect();
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        let half_len = 40.0_f32;
        let peak_h = 13.5_f32;
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        let natural_approach = field.height(0.0, centre_z + half_len + 10.0);
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: 0,
            peak_height_m: peak_h,
        }]);
        let (_, road_y) = field.road(0.0, centre_z);
        // Center of tunnel (along = 0) has real mountain roof >= road_y + 12 m.
        for across in [-12.0_f32, -4.0, 0.0, 4.0, 12.0] {
            let roof_h = field.height(across, centre_z);
            assert!(
                roof_h >= road_y + 12.0,
                "rock tunnel roof at across={across} should rise >= 12 m above road ({roof_h:.2} vs {road_y:.2})"
            );
        }
        // Right behind the portal headwall (abs_along = half_length_m - 2.5, across = 0):
        // clears the +7.15 m outer vault AND tucks under the +8.80 m stone parapet cornice.
        for portal_z in [centre_z - half_len + 2.5, centre_z + half_len - 2.5] {
            let portal_roof_h = field.height(0.0, portal_z);
            assert!(
                (road_y + 7.4..=road_y + 8.7).contains(&portal_roof_h),
                "roof behind portal at z={portal_z} should sit in [road_y+7.4, road_y+8.7] ({portal_roof_h:.2} vs road_y {road_y:.2})"
            );
        }
        // Flank behind the stepped wing-wall (abs_along = half_length_m - 1.0, across = 6.0):
        // never deleted and rises solidly behind the ±8.2 m wing-walls.
        let flank_z = centre_z + half_len - 1.0;
        assert!(
            !field.in_tunnel_portal_hole(6.0, flank_z),
            "flank behind wing-wall must not be deleted by portal hole"
        );
        let flank_h = field.height(6.0, flank_z);
        assert!(
            flank_h > road_y + 4.0,
            "flank behind wing-wall should rise > 4 m above road ({flank_h:.2} vs {road_y:.2})"
        );
        // Center of doorway (abs_along = half_length_m, across = 0.0):
        // inside both portal hole and portal subdivide zone.
        for doorway_z in [centre_z - half_len, centre_z + half_len] {
            assert!(field.in_tunnel_portal_hole(0.0, doorway_z));
            assert!(field.in_tunnel_portal_subdivide_zone(0.0, doorway_z));
        }
        assert!(
            !field.in_tunnel_portal_hole(0.0, centre_z),
            "tunnel center must keep solid mountain roof"
        );
        assert!(
            !field.in_tunnel_portal_subdivide_zone(0.0, centre_z),
            "tunnel center should not trigger portal subdivision"
        );
        assert!(
            !field.in_tunnel_portal_hole(4.25, centre_z + half_len),
            "flanks at |across| >= 4.25 m must never be deleted"
        );
        // Approach road well outside portal (abs_along = half_length_m + 10.0, across = 0.0):
        // outside portal hole and stays clear at road level.
        let approach_z = centre_z + half_len + 10.0;
        assert!(
            !field.in_tunnel_portal_hole(0.0, approach_z),
            "approach road past portal must not be inside portal hole"
        );
        let approach_h = field.height(0.0, approach_z);
        assert!(
            (approach_h - natural_approach).abs() < 0.05,
            "open approach road should stay at road level ({approach_h:.2} vs {natural_approach:.2})"
        );
        // Named earth actions reuse the same fill and hole queries.
        let filled_roof = field.fill(0.0, centre_z, road_y);
        assert!(
            filled_roof >= road_y + 12.0,
            "fill should raise the tunnel roof >= 12 m above road ({filled_roof:.2} vs {road_y:.2})"
        );
        assert_eq!(
            filled_roof,
            field.with_gallery_mounds(0.0, centre_z, road_y),
            "fill is the gallery mound operator"
        );
        assert_eq!(
            field.fill(0.0, approach_z, natural_approach),
            natural_approach,
            "fill must not bury the protected approach road"
        );
        for doorway_z in [centre_z - half_len, centre_z + half_len] {
            assert_eq!(
                field.in_terrain_hole(0.0, doorway_z),
                field.in_tunnel_portal_hole(0.0, doorway_z),
                "in_terrain_hole is the mesh skip query"
            );
            assert!(field.in_terrain_hole(0.0, doorway_z));
            assert_eq!(
                field.in_terrain_hole_subdivide_zone(0.0, doorway_z),
                field.in_tunnel_portal_subdivide_zone(0.0, doorway_z)
            );
        }
        assert!(!field.in_terrain_hole(0.0, centre_z));
        assert!(field.box_intersects_terrain_hole(-8.0, 8.0, centre_z - 8.0, centre_z + 8.0));
        assert_eq!(
            field.box_intersects_terrain_hole(-8.0, 8.0, centre_z - 8.0, centre_z + 8.0),
            field.box_intersects_tunnel_portal_hole(-8.0, 8.0, centre_z - 8.0, centre_z + 8.0)
        );
    }

    #[test]
    fn rock_tunnel_terrain_beside_wing_walls_stays_continuous() {
        // Fill meets the wing-walls. The leftover hole is the doorway only.
        let samples: Vec<[f32; 3]> = (-100..=500)
            .step_by(4)
            .map(|z| [0.0_f32, 50.0, z as f32])
            .collect();
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        let half_len = 40.0_f32;
        let peak_h = 13.5_f32;
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: 0,
            peak_height_m: peak_h,
        }]);
        let (_, road_y) = field.road(0.0, centre_z);

        for doorway_z in [centre_z - half_len, centre_z + half_len] {
            assert!(
                field.in_tunnel_portal_hole(0.0, doorway_z),
                "doorway at z={doorway_z} must stay open"
            );
            assert!(
                field.in_tunnel_portal_subdivide_zone(0.0, doorway_z),
                "doorway at z={doorway_z} must stay inside the 1 m subdivider zone"
            );
            for across in [
                ROCK_TUNNEL_APPROACH_CLEAR_HALF_M,
                6.0,
                ROCK_TUNNEL_WING_WALL_M,
            ] {
                for side in [-across, across] {
                    assert!(
                        !field.in_tunnel_portal_hole(side, doorway_z),
                        "terrain beside the wing-wall at across={side}, z={doorway_z} must not be holed"
                    );
                    assert!(
                        !field.in_terrain_hole(side, doorway_z),
                        "mesh skip beside the wing-wall at across={side}, z={doorway_z} must stay continuous"
                    );
                    let wall_h = field.height(side, doorway_z);
                    assert!(
                        wall_h > road_y + 4.0,
                        "fill must meet the wing-wall at across={side}, z={doorway_z} ({wall_h:.2} vs road {road_y:.2})"
                    );
                }
            }
        }

        // Old coarse bite: 2.2 m into the barrel and 3.2 m onto the approach.
        let old_inner_z = centre_z + half_len - 2.0;
        let old_outer_z = centre_z + half_len + 3.0;
        assert!(
            !field.in_tunnel_portal_hole(0.0, old_inner_z),
            "barrel roof 2.0 m inside half_length must stay filled, not holed"
        );
        assert!(
            !field.in_tunnel_portal_hole(0.0, old_outer_z),
            "approach 3.0 m past half_length must stay clear, not holed"
        );
        let barrel_h = field.height(0.0, old_inner_z);
        assert!(
            barrel_h > road_y + 7.0,
            "barrel roof behind the doorway must stay filled ({barrel_h:.2} vs road {road_y:.2})"
        );

        let hole_inner_z = centre_z + half_len - ROCK_TUNNEL_PORTAL_HOLE_INNER_M;
        let hole_outer_z = centre_z + half_len + ROCK_TUNNEL_PORTAL_HOLE_OUTER_M;
        assert!(field.in_tunnel_portal_hole(0.0, hole_inner_z));
        assert!(field.in_tunnel_portal_hole(0.0, hole_outer_z));
        assert!(
            field.in_tunnel_portal_hole(ROCK_TUNNEL_PORTAL_HOLE_HALF_WIDTH_M, centre_z + half_len)
        );
        assert!(!field.in_tunnel_portal_hole(4.25, centre_z + half_len));
    }

    #[test]
    fn gallery_mound_avalanche_open_side_stays_clear() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        // Forward +Z: rider's right is -X (`across > 0`), rider's left is +X (`across < 0`).
        // Open right colonnade (`cliff_side = -1`) puts cliff at `d = -across = +X` and valley at `-X`.
        let open_samples = [-25.0_f32, -8.0, -4.25, 0.0, 4.25];
        let natural: Vec<f32> = open_samples
            .iter()
            .map(|&x| field.height(x, centre_z))
            .collect();
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: 36.0,
            cliff_side: -1,
            peak_height_m: 16.5,
        }]);
        // Open valley side (d < 0) and entire clear roadway (|d| <= 4.25 m) stay untouched.
        for (&x, &nat) in open_samples.iter().zip(&natural) {
            let h = field.height(x, centre_z);
            assert!(
                (h - nat).abs() < 0.05,
                "valley / clear roadway at x={x} must stay untouched ({h:.2} vs {nat:.2})"
            );
        }
        // Cliffside edge right behind solid retaining wall (d = +6.4 m) meets gallery roof talus flush.
        let (_, road_y) = field.road(6.4, centre_z);
        let roof_lip = field.height(6.4, centre_z);
        assert!(
            roof_lip >= road_y + 8.5,
            "cliffside edge at d=+6.4 m should rise >= 8.5 m above road ({roof_lip:.2} vs {road_y:.2})"
        );
        // Uphill mountainside (d = +16..+22 m) rises smoothly above the gallery roof.
        for d in [16.0_f32, 19.0, 22.0] {
            let (_, ry) = field.road(d, centre_z);
            let cliff = field.height(d, centre_z);
            assert!(
                cliff >= ry + 14.5,
                "uphill mountainside at d=+{d} m should rise >= 14.5 m above road ({cliff:.2} vs {ry:.2})"
            );
        }
    }

    #[test]
    fn avalanche_gallery_forms_continuous_mountainside_cliff_and_protects_switchbacks() {
        // Straight road along +Z plus a parallel switchback leg on the cliff side at x = +52 m.
        let mut samples = Vec::new();
        for z in (-100..=500).step_by(4) {
            samples.push([0.0_f32, 50.0, z as f32]);
        }
        // Separate switchback leg 52 m uphill (at lower elevation 35 m) to verify road protection.
        let mut samples_with_switchback = samples.clone();
        for z in (120..=280).step_by(4) {
            samples_with_switchback.push([52.0_f32, 35.0, z as f32]);
        }

        let mut field = Field::new(&samples, 11);
        field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let centre_z = 200.0_f32;
        let half_len = 36.0_f32;
        let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;

        let clear_xs = [-30.0_f32, -8.0, -4.35, 0.0, 4.35];
        let nat_clear: Vec<f32> = clear_xs
            .iter()
            .map(|&x| field.height(x, centre_z))
            .collect();
        let nat_outside_verge = field.height(6.0, centre_z + half_len + 30.0);

        let mound = GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: -1,
            peak_height_m: 16.5,
        };
        field.set_gallery_mounds(vec![mound]);

        // 1. Roadway (|d| <= 4.35 m) and open valley side (d < 0) stay 100% untouched.
        for (&x, &nat) in clear_xs.iter().zip(&nat_clear) {
            let h = field.height(x, centre_z);
            assert!(
                (h - nat).abs() < 1.0e-4,
                "open valley / clear roadway at d={x} must remain untouched ({h:.4} vs {nat:.4})"
            );
        }

        // 2. Uphill mountainside keeps climbing past d = 30 m (no 60 m isolated pimple drop-off!).
        let h_20 = field.height(20.0, centre_z);
        let h_30 = field.height(30.0, centre_z);
        let h_45 = field.height(45.0, centre_z);
        let h_60 = field.height(60.0, centre_z);
        assert!(
            h_30 > h_20 + 2.0,
            "cliff should climb cleanly past d=20..30 m ({h_30:.2} vs {h_20:.2})"
        );
        assert!(
            h_45 > h_30 + 1.5,
            "cliff should keep climbing past d=30 m into the massif ({h_45:.2} vs {h_30:.2})"
        );
        assert!(
            h_60 >= base_y + 24.0,
            "broad mountain ridge at d=60 m must stay high (no 60 m pimple drop-off: {h_60:.2} vs base {base_y:.2})"
        );

        // 3. Long along-road cliff continuity past half_length_m + 30 m with pulled-back toe (6.8 m).
        let past_z = centre_z + half_len + 35.0;
        let past_verge = field.height(6.0, centre_z + half_len + 30.0);
        assert!(
            (past_verge - nat_outside_verge).abs() < 1.0e-4,
            "pulled-back toe outside gallery ends must keep d=6.0 m verge clear ({past_verge:.3} vs {nat_outside_verge:.3})"
        );
        let past_cliff = field.height(45.0, past_z);
        assert!(
            past_cliff >= base_y + 18.0,
            "mountainside cliff must continue cleanly past half_length_m + 35 m ({past_cliff:.2} vs base {base_y:.2})"
        );

        // 4. Nearby switchback road leg on the cliff side (d = 52 m) is never buried.
        let mut sw_field = Field::new(&samples_with_switchback, 11);
        sw_field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let nat_switchback = sw_field.height(52.0, centre_z);
        sw_field.set_gallery_mounds(vec![mound]);
        let guarded_switchback = sw_field.height(52.0, centre_z);
        assert!(
            (guarded_switchback - nat_switchback).abs() < 1.0e-4,
            "outer mountainside lift must never bury a nearby switchback road leg ({guarded_switchback:.3} vs {nat_switchback:.3})"
        );
    }

    #[test]
    fn rock_tunnel_under_an_upper_road_keeps_interior_samples_out_of_the_roadbed() {
        // Lower tunnel road along +Z, upper ridge road along +X, crossing at (0, 200).
        // Interior tunnel samples stay out of the roadbed so the upper road owns the
        // hillside; the mound still fills a roof over the barrel beside that crossing.
        let lower_y = 2.08_f32;
        let upper_y = 16.08_f32;
        let centre_z = 200.0_f32;
        let half_len = 36.0_f32;
        let interior_margin_m = 3.0_f32;
        let peak_h = 13.5_f32;

        let mut lower_all = Vec::new();
        let mut lower_kept = Vec::new();
        for z in (-80..=480).step_by(4) {
            let sample = [0.0_f32, lower_y, z as f32];
            lower_all.push(sample);
            if (z as f32 - centre_z).abs() >= half_len - interior_margin_m {
                lower_kept.push(sample);
            }
        }
        let mut upper = Vec::new();
        for x in (-80..=80).step_by(4) {
            upper.push([x as f32, upper_y, centre_z]);
        }

        let mut kept_samples = lower_kept;
        kept_samples.extend(upper.iter().copied());
        let mut pulled_samples = lower_all;
        pulled_samples.extend(upper.iter().copied());

        let mound = GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y: lower_y - relief::ROAD_BED_CLEARANCE_M,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: 0,
            peak_height_m: peak_h,
        };

        let mut kept = Field::new(&kept_samples, 7);
        kept.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let kept_crossing_before_fill = kept.height(0.0, centre_z);
        kept.set_gallery_mounds(vec![mound]);

        let mut pulled = Field::new(&pulled_samples, 7);
        pulled.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let pulled_crossing_before_fill = pulled.height(0.0, centre_z);
        pulled.set_gallery_mounds(vec![mound]);

        let (kept_dist, kept_road_y) = kept.road(0.0, centre_z);
        assert!(
            kept_dist < 1.5,
            "kept roadbed at the crossing should sit on the upper road, dist={kept_dist:.3}"
        );
        assert!(
            (kept_road_y - (upper_y - relief::ROAD_BED_CLEARANCE_M)).abs() < 0.2,
            "kept roadbed Y at the crossing should match the upper road ({kept_road_y:.3})"
        );
        let kept_crossing = kept.height(0.0, centre_z);
        assert!(
            (kept_crossing - kept_crossing_before_fill).abs() < 0.15,
            "upper road must stay clear of tunnel fill ({kept_crossing:.3} vs {kept_crossing_before_fill:.3})"
        );
        assert!(
            kept_crossing > lower_y + 10.0,
            "upper road must stay well above the lower tunnel ({kept_crossing:.3} vs lower {lower_y:.2})"
        );

        assert!(
            pulled_crossing_before_fill < kept_crossing_before_fill - 3.0,
            "interior tunnel samples must pull the crossing roadbed down ({pulled_crossing_before_fill:.3} vs kept {kept_crossing_before_fill:.3})"
        );

        for x in [-40.0_f32, 40.0] {
            let upper_h = kept.height(x, centre_z);
            assert!(
                (upper_h - kept_crossing).abs() < 0.35,
                "upper road at x={x} must stay clear ({upper_h:.3} vs crossing {kept_crossing:.3})"
            );
        }

        let roof_z = centre_z + 20.0;
        let roof_h = kept.height(0.0, roof_z);
        let (_, lower_road_y) = kept.road(0.0, centre_z - half_len - 12.0);
        assert!(
            roof_h >= lower_road_y + 12.0,
            "tunnel roof beside the crossing must still fill ({roof_h:.2} vs lower road {lower_road_y:.2})"
        );
        let approach_h = kept.height(0.0, centre_z + half_len + 12.0);
        assert!(
            (approach_h - lower_road_y).abs() < 0.35,
            "lower approach past the portal must stay at the lower road ({approach_h:.3} vs {lower_road_y:.3})"
        );
        assert!(
            !kept.in_terrain_hole(0.0, centre_z),
            "crossing over the barrel must keep a solid roof, not a portal hole"
        );
    }
}
