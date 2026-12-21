//! Rivers, water table, bridge notches, and viaduct gorges on [`Field`](crate::Field).

use pp_course::{CourseRiver, RiverSample};

use crate::Field;
use crate::gallery::structure_phase;
use crate::heightfield::{GroundNotch, NotchMeta};
use crate::relief;

/// Full roadbed protection from parallel river carving, metres.
pub(crate) const RIVER_ROAD_PROTECT_M: f32 = 4.5;
/// River carve begins fading in beyond this road distance, metres.
pub(crate) const RIVER_ROAD_CARVE_START_M: f32 = 4.6;
/// Full river carve strength beyond this road distance, metres.
pub(crate) const RIVER_ROAD_CARVE_END_M: f32 = 7.5;
/// Muddy bank rise above the water surface at the channel lip, metres.
pub(crate) const RIVER_BANK_LIP_ABOVE_WATER_M: f32 = 0.35;
/// Length over which non-water-table river channels taper cleanly to natural terrain at both ends, metres.
pub(crate) const RIVER_END_TAPER_M: f32 = 10.0;
/// Extra reach beyond `half_width` for the valley water-table basin blend, metres.
pub(crate) const WATER_TABLE_OUTER_BASIN_EXTRA_M: f32 = 44.0;
/// Distance beyond `half_width` where the water-table basin blend begins fading out, metres.
pub(crate) const WATER_TABLE_OUTER_FADE_START_M: f32 = 26.0;
/// Target basin floor depth below `water_table_y` across submerged low-valley flats, metres.
pub(crate) const WATER_TABLE_BASIN_DEPTH_M: f32 = 1.6;
/// Natural terrain height above `water_table_y` up to which full basin carving applies, metres.
pub(crate) const WATER_TABLE_LOW_VALLEY_FULL_M: f32 = 1.4;
/// Natural terrain height above `water_table_y` where basin carving fades to zero, metres.
pub(crate) const WATER_TABLE_LOW_VALLEY_ZERO_M: f32 = 3.0;
/// Road distance inside which the dry shoulder stays protected from outer basin carving, metres.
pub(crate) const WATER_TABLE_ROAD_KEEP_START_M: f32 = 8.0;
/// Road distance where outer basin carving reaches full strength, metres.
pub(crate) const WATER_TABLE_ROAD_KEEP_END_M: f32 = 15.0;
/// Minimum drop below road level to carve a sweeping alpine viaduct gorge, metres.
pub(crate) const VIADUCT_GORGE_MIN_DROP_M: f32 = 8.0;
/// Minimum notch half-width for a full viaduct gorge (narrow bridge notches keep
/// their explicit `half_width_m + side_blend_m` footprint), metres.
pub(crate) const VIADUCT_GORGE_MIN_HALF_WIDTH_M: f32 = 16.0;
/// Road-deck half-width inside which a viaduct canyon rim stays pinned at `half_length_m`, metres.
pub(crate) const VIADUCT_DECK_HALF_M: f32 = 4.5;
/// Lateral distance where a viaduct canyon reaches its full widened valley cross-section, metres.
pub(crate) const VIADUCT_WIDEN_END_M: f32 = 48.0;
/// Lateral distance where a viaduct gorge begins its outer fade into natural terrain, metres.
pub(crate) const VIADUCT_GORGE_FADE_START_M: f32 = 135.0;
/// Total perpendicular reach of a viaduct gorge on each side of the road, metres.
pub(crate) const VIADUCT_GORGE_OUTER_M: f32 = 220.0;
/// Fraction of gorge depth retained at `VIADUCT_GORGE_FADE_START_M` before the outer fade.
pub(crate) const VIADUCT_GORGE_MID_DEPTH_KEEP: f32 = 0.82;
/// Lateral distance where main-road protection guard begins blending in, metres.
pub(crate) const VIADUCT_ROAD_GUARD_ACROSS_START_M: f32 = 10.0;
/// Lateral distance where main-road protection guard reaches full strength, metres.
pub(crate) const VIADUCT_ROAD_GUARD_ACROSS_END_M: f32 = 14.0;
/// Road distance inside which another course road leg stays uncarved by a viaduct gorge, metres.
pub(crate) const VIADUCT_ROAD_KEEP_START_M: f32 = 5.6;
/// Road distance beyond which full viaduct gorge carving resumes beside another road leg, metres.
pub(crate) const VIADUCT_ROAD_KEEP_END_M: f32 = 11.2;
/// Lateral band over which gorge floor shifts from fixed `floor_y` to terrain-following depth, metres.
pub(crate) const VIADUCT_REL_FLOOR_START_M: f32 = 24.0;
pub(crate) const VIADUCT_REL_FLOOR_END_M: f32 = 90.0;
/// Concave exponent on smoothstep canyon walls (`> 1.0` opens lower gorge and outer arches
/// while preserving zero-slope tangents at both floor and rim).
pub(crate) const VIADUCT_WALL_POWER: f32 = 1.25;
/// Maximum deterministic canyon centerline meander amplitude, metres.
pub(crate) const VIADUCT_MEANDER_MAX_M: f32 = 23.5;
/// Maximum deterministic canyon rim-width wobble amplitude, metres.
pub(crate) const VIADUCT_RIM_WOBBLE_MAX_M: f32 = 10.0;
/// Subtle off-road bank extension along `along` for short creek / narrow bridge notches, metres.
pub(crate) const NARROW_OFF_ROAD_BANK_M: f32 = 3.0;
/// Inner bank slope inset inside `half_length_m` for short creek / narrow bridge notches, metres.
pub(crate) const NARROW_INNER_BANK_M: f32 = 1.5;

impl Field {
    /// Bridge and crossing cuts under the span. Applied after landmark pads.
    pub fn set_notches(&mut self, notches: Vec<GroundNotch>) {
        self.notch_meta = notches
            .iter()
            .map(|notch| {
                let (_, road_y) = self.road(notch.x, notch.z);
                let drop_m = (road_y - notch.floor_y).max(0.0);
                let is_viaduct_gorge = drop_m >= VIADUCT_GORGE_MIN_DROP_M
                    && notch.half_width_m >= VIADUCT_GORGE_MIN_HALF_WIDTH_M;
                let deck_slope_run_m = (notch.half_length_m * 0.58).clamp(9.0, 13.5);
                let deck_floor_half_m = (notch.half_length_m - deck_slope_run_m).max(2.0);
                let canyon_floor_half_m = (deck_floor_half_m * 0.62).clamp(4.0, 6.2);
                let canyon_extra_m = (drop_m * 1.18).clamp(24.0, 38.0);
                let (max_along, max_across) = if is_viaduct_gorge {
                    (
                        notch.half_length_m
                            + canyon_extra_m
                            + VIADUCT_RIM_WOBBLE_MAX_M
                            + VIADUCT_MEANDER_MAX_M
                            + 2.0,
                        VIADUCT_GORGE_OUTER_M + 2.0,
                    )
                } else {
                    (
                        notch.half_length_m + NARROW_OFF_ROAD_BANK_M + 1.0,
                        notch.half_width_m + notch.side_blend_m + 1.0,
                    )
                };
                NotchMeta {
                    drop_m,
                    is_viaduct_gorge,
                    deck_floor_half_m,
                    canyon_floor_half_m,
                    canyon_extra_m,
                    phase: notch_phase(notch),
                    max_radius_sq: max_along * max_along + max_across * max_across,
                }
            })
            .collect();
        self.notches = notches;
        self.refresh_branch_road_elevations();
    }

    /// Authored river centerlines for terrain carving.
    pub fn set_rivers(&mut self, rivers: Vec<CourseRiver>) {
        self.rivers = rivers;
        self.rebuild_river_bounds();
        self.refresh_branch_road_elevations();
    }

    fn rebuild_river_bounds(&mut self) {
        let has_water_table = self.water_table_y.is_some();
        self.river_bounds = self
            .rivers
            .iter()
            .map(|river| {
                let half_w = river.width_m * 0.5;
                let bank_reach = half_w + (half_w * 0.85).clamp(4.0, 12.0);
                let reach = if has_water_table {
                    bank_reach.max(half_w + WATER_TABLE_OUTER_BASIN_EXTRA_M)
                } else {
                    bank_reach
                };
                let pad = reach + 1.0;
                let mut min_x = f32::INFINITY;
                let mut max_x = f32::NEG_INFINITY;
                let mut min_z = f32::INFINITY;
                let mut max_z = f32::NEG_INFINITY;
                for pt in &river.points {
                    min_x = min_x.min(pt.x);
                    max_x = max_x.max(pt.x);
                    min_z = min_z.min(pt.z);
                    max_z = max_z.max(pt.z);
                }
                [min_x - pad, max_x + pad, min_z - pad, max_z + pad]
            })
            .collect();
    }

    /// River paths currently driving [`Self::height`] carving.
    #[must_use]
    pub fn rivers(&self) -> &[CourseRiver] {
        &self.rivers
    }

    /// Set an optional constant valley water-table elevation, in metres.
    ///
    /// When `Some(wy)`, river carving is strictly down-carve only (`height.min(target)`):
    /// terrain is never pushed upward into an artificial levee or berm, so both
    /// carved riverbeds and naturally low valley basins fill cleanly at `wy`.
    pub fn set_water_table_y(&mut self, water_table_y: Option<f32>) {
        self.water_table_y = water_table_y.filter(|y| y.is_finite());
        self.rebuild_river_bounds();
        self.refresh_branch_road_elevations();
    }

    /// Constant valley water-table elevation, when configured.
    #[must_use]
    pub fn water_table_y(&self) -> Option<f32> {
        self.water_table_y
    }
    /// Signed distance to the nearest river water edge. Negative inside the water surface,
    /// positive outside, and `None` when no rivers are configured.
    #[must_use]
    pub fn river_edge_distance_m(&self, x: f32, z: f32) -> Option<f32> {
        self.closest_river_query(x, z)
            .map(|(sample, river)| sample.lateral_distance_m - river.width_m * 0.5)
    }

    /// Horizontal distance from the water edge (zero on the lip). Alias of [`Self::river_edge_distance_m`].
    #[must_use]
    pub fn river_distance_m(&self, x: f32, z: f32) -> Option<f32> {
        self.river_edge_distance_m(x, z)
    }

    /// Whether `(x, z)` sits inside the river water plus `margin_m` outside the banks.
    #[must_use]
    pub fn is_in_river(&self, x: f32, z: f32, margin_m: f32) -> bool {
        self.river_edge_distance_m(x, z)
            .is_some_and(|edge| edge <= margin_m)
    }

    fn closest_river_query(&self, x: f32, z: f32) -> Option<(RiverSample, &CourseRiver)> {
        let mut best: Option<(RiverSample, usize)> = None;
        for (index, river) in self.rivers.iter().enumerate() {
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            if best.is_none_or(|(b, _)| sample.lateral_distance_m < b.lateral_distance_m) {
                best = Some((sample, index));
            }
        }
        best.map(|(sample, index)| (sample, &self.rivers[index]))
    }

    pub(crate) fn with_rivers(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.rivers.is_empty() {
            return height;
        }
        let down_carve_only = self.water_table_y.is_some();
        let mut carved: Option<f32> = None;
        let mut cached_road_dist: Option<f32> = None;
        for (index, river) in self.rivers.iter().enumerate() {
            if let Some(&[min_x, max_x, min_z, max_z]) = self.river_bounds.get(index)
                && (x < min_x || x > max_x || z < min_z || z > max_z)
            {
                continue;
            }
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            let half_width = river.width_m * 0.5;
            let bank_blend_m = (half_width * 0.85).clamp(4.0, 12.0);
            let outer_basin_m = half_width + WATER_TABLE_OUTER_BASIN_EXTRA_M;
            let reach_m = if down_carve_only {
                outer_basin_m.max(half_width + bank_blend_m)
            } else {
                half_width + bank_blend_m
            };
            if sample.lateral_distance_m > reach_m {
                continue;
            }
            let water_y = self.water_table_y.unwrap_or(sample.water_y);
            // Strictly down-carve: never lift natural valley ground into a raised
            // aqueduct berm above natural relief.
            let raw = if sample.lateral_distance_m <= half_width {
                river_channel_height(
                    sample.lateral_distance_m,
                    half_width,
                    water_y,
                    river.depth_m,
                    height,
                )
            } else if sample.lateral_distance_m < half_width + bank_blend_m {
                let lip_y =
                    river_channel_height(half_width, half_width, water_y, river.depth_m, height);
                let bank_t = relief::smoothstep(
                    half_width,
                    half_width + bank_blend_m,
                    sample.lateral_distance_m,
                );
                lip_y * (1.0 - bank_t) + height * bank_t
            } else {
                height
            };
            let target = if let Some(wy) = self.water_table_y {
                // Smoothly submerge low valley strips between the river channel
                // and the natural lake while keeping road shoulders and hills dry.
                let basin_y = wy - WATER_TABLE_BASIN_DEPTH_M;
                let low_valley = 1.0
                    - relief::smoothstep(
                        wy + WATER_TABLE_LOW_VALLEY_FULL_M,
                        wy + WATER_TABLE_LOW_VALLEY_ZERO_M,
                        height,
                    );
                let road_dist =
                    *cached_road_dist.get_or_insert_with(|| self.road_segment_distance(x, z));
                let away_from_road = relief::smoothstep(
                    WATER_TABLE_ROAD_KEEP_START_M,
                    WATER_TABLE_ROAD_KEEP_END_M,
                    road_dist,
                );
                let outer_fade = 1.0
                    - relief::smoothstep(
                        half_width + WATER_TABLE_OUTER_FADE_START_M,
                        outer_basin_m,
                        sample.lateral_distance_m,
                    );
                let basin_w = low_valley * away_from_road * outer_fade;
                let basin_raw = if basin_w > 0.0 && raw > basin_y {
                    raw + (basin_y - raw) * basin_w
                } else {
                    raw
                };
                height.min(basin_raw)
            } else {
                let down_carved = height.min(raw);
                let end_taper = river_end_taper(river, x, z, reach_m);
                height + (down_carved - height) * end_taper
            };
            carved = Some(match carved {
                Some(prev) => prev.min(target),
                None => target,
            });
        }
        let Some(carved) = carved else {
            return height;
        };
        let carved = height.min(carved);
        let road_dist = cached_road_dist.unwrap_or_else(|| self.road_segment_distance(x, z));
        let carve_weight = river_carve_weight(road_dist, self.in_bridge_notch_span(x, z));
        height + (carved - height) * carve_weight
    }

    fn in_bridge_notch_span(&self, x: f32, z: f32) -> bool {
        self.notches.iter().any(|notch| {
            let along = (x - notch.x) * notch.dir_x + (z - notch.z) * notch.dir_z;
            along.abs() <= notch.half_length_m
        })
    }

    pub(crate) fn with_notches(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.notches.is_empty() {
            return height;
        }
        let mut out = height;
        for (notch, meta) in self.notches.iter().zip(&self.notch_meta) {
            let dx = x - notch.x;
            let dz = z - notch.z;
            if dx * dx + dz * dz >= meta.max_radius_sq {
                continue;
            }
            let along = dx * notch.dir_x + dz * notch.dir_z;
            let perp_x = -notch.dir_z;
            let perp_z = notch.dir_x;
            let across_signed = dx * perp_x + dz * perp_z;
            let target = if meta.is_viaduct_gorge {
                self.viaduct_gorge_target(notch, meta, [x, z], [along, across_signed], height)
            } else {
                narrow_notch_target(notch, along.abs(), across_signed.abs(), height)
            };
            if let Some(target_y) = target {
                out = out.min(target_y);
            }
        }
        out
    }

    fn viaduct_gorge_target(
        &self,
        notch: &GroundNotch,
        meta: &NotchMeta,
        pos: [f32; 2],
        local: [f32; 2],
        height: f32,
    ) -> Option<f32> {
        let [along, across_signed] = local;
        let across = across_signed.abs();
        if across >= VIADUCT_GORGE_OUTER_M {
            return None;
        }

        // Subtle deterministic S-curve meander of the gorge floor away from the viaduct.
        let meander_env = relief::smoothstep(8.0, 52.0, across);
        let meander_m = meander_env
            * (16.0 * (across_signed * 0.017 + meta.phase).sin()
                + 7.5 * (across_signed * 0.041 + meta.phase * 1.73 + 1.1).sin());
        let shifted_along = along - meander_m;
        let abs_shifted_along = shifted_along.abs();

        // Smooth C1 rim-width wobble (asymmetric between +along and -along canyon walls).
        let rim_warp_env = relief::smoothstep(10.0, 48.0, across);
        let pos_wobble = 6.5 * (across_signed * 0.023 + meta.phase * 2.1 + 0.85).sin()
            + 3.5 * (across_signed * 0.059 + meta.phase * 0.9 - 1.4).sin();
        let neg_wobble = 6.5 * (across_signed * 0.023 + meta.phase * 2.1 - 0.85).sin()
            + 3.5 * (across_signed * 0.059 + meta.phase * 0.9 + 1.4).sin();
        let wall_mix = relief::smoothstep(-6.0, 6.0, shifted_along);
        let rim_wobble = rim_warp_env * (neg_wobble + (pos_wobble - neg_wobble) * wall_mix);

        // Under the bridge deck (|across| <= 4.5 m), rim stays pinned at `half_length_m`
        // so the approach road and stone end-abutments embed solidly; beyond the deck,
        // widen smoothly into a 35-48 deg V/U-shaped alpine canyon cross-section.
        let widen_t = relief::smoothstep(VIADUCT_DECK_HALF_M, VIADUCT_WIDEN_END_M, across);
        let floor_half_m =
            meta.deck_floor_half_m + (meta.canyon_floor_half_m - meta.deck_floor_half_m) * widen_t;
        let rim_half_m = (notch.half_length_m + meta.canyon_extra_m * widen_t + rim_wobble)
            .max(floor_half_m + 6.0);
        if abs_shifted_along >= rim_half_m {
            return None;
        }

        let along_w = if abs_shifted_along <= floor_half_m {
            1.0
        } else {
            let wall = relief::smoothstep(floor_half_m, rim_half_m, abs_shifted_along);
            1.0 - wall.powf(VIADUCT_WALL_POWER)
        };
        if along_w <= 0.0 {
            return None;
        }

        // Sweep across the valley out to 220 m with a gentle 85 m outer fade into
        // natural alpine terrain (no dead-end bathtub walls).
        let full_hold_m = notch
            .half_width_m
            .clamp(28.0, VIADUCT_GORGE_FADE_START_M - 10.0);
        let across_w = if across <= full_hold_m {
            1.0
        } else if across < VIADUCT_GORGE_FADE_START_M {
            let mid_t = relief::smoothstep(full_hold_m, VIADUCT_GORGE_FADE_START_M, across);
            1.0 - (1.0 - VIADUCT_GORGE_MID_DEPTH_KEEP) * mid_t
        } else {
            let outer_t =
                relief::smoothstep(VIADUCT_GORGE_FADE_START_M, VIADUCT_GORGE_OUTER_M, across);
            VIADUCT_GORGE_MID_DEPTH_KEEP * (1.0 - outer_t)
        };
        if across_w <= 0.0 {
            return None;
        }

        // Protect any nearby switchback leg of the course road once clear of the viaduct deck.
        let road_guard = if across > VIADUCT_ROAD_GUARD_ACROSS_START_M {
            let road_dist = self.road_segment_distance(pos[0], pos[1]);
            let protect = relief::smoothstep(
                VIADUCT_ROAD_KEEP_START_M,
                VIADUCT_ROAD_KEEP_END_M,
                road_dist,
            );
            let guard_mix = relief::smoothstep(
                VIADUCT_ROAD_GUARD_ACROSS_START_M,
                VIADUCT_ROAD_GUARD_ACROSS_END_M,
                across,
            );
            1.0 - guard_mix * (1.0 - protect)
        } else {
            1.0
        };
        if road_guard <= 0.0 {
            return None;
        }

        // Pin exact `floor_y` under the viaduct and creek props (|across| <= 24 m),
        // then smoothly follow the surrounding mountain slope at `height - drop_m`
        // so the ravine climbs naturally uphill and tumbles naturally downhill.
        let rel_t = relief::smoothstep(VIADUCT_REL_FLOOR_START_M, VIADUCT_REL_FLOOR_END_M, across);
        let local_floor_y = notch.floor_y + ((height - meta.drop_m) - notch.floor_y) * rel_t;
        let w = along_w * across_w * road_guard;
        Some(height + (local_floor_y - height) * w)
    }
}

fn river_carve_weight(road_dist: f32, in_bridge_span: bool) -> f32 {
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

fn notch_phase(notch: &GroundNotch) -> f32 {
    structure_phase(notch.x, notch.z, notch.dir_x, notch.dir_z)
}

fn narrow_notch_target(
    notch: &GroundNotch,
    abs_along: f32,
    across: f32,
    height: f32,
) -> Option<f32> {
    let outer_across = notch.half_width_m + notch.side_blend_m;
    if across >= outer_across {
        return None;
    }
    // Keep the road approach crisp at `half_length_m` under the deck (|across| <= 4.5 m),
    // and add a subtle 3.0 m smooth bank transition away from the deck so creek banks
    // never drop as razor 90-degree vertical walls.
    let off_road = relief::smoothstep(4.5, 6.5, across);
    let outer_along = notch.half_length_m + NARROW_OFF_ROAD_BANK_M * off_road;
    if abs_along >= outer_along {
        return None;
    }
    let inner_along = (notch.half_length_m - NARROW_INNER_BANK_M).max(0.0);
    let along_w = if abs_along <= inner_along {
        1.0
    } else {
        1.0 - relief::smoothstep(inner_along, outer_along, abs_along)
    };
    let across_w = if across <= notch.half_width_m {
        1.0
    } else {
        1.0 - relief::smoothstep(notch.half_width_m, outer_across, across)
    };
    let w = along_w * across_w;
    if w <= 0.0 {
        return None;
    }
    Some(height + (notch.floor_y - height) * w)
}

/// Curved U-trough elevation inside the water channel (0 at centreline, `half_width` at lip),
/// clamped below `natural_height` so rivers never raise artificial levee berms on low ground.
fn river_channel_height(
    lateral: f32,
    half_width: f32,
    water_y: f32,
    depth_m: f32,
    natural_height: f32,
) -> f32 {
    let lip_y = (water_y + RIVER_BANK_LIP_ABOVE_WATER_M).min(natural_height);
    let bed_y = (water_y - depth_m).min(lip_y);
    if half_width <= 1.0e-3 {
        return bed_y;
    }
    let t = (lateral / half_width).clamp(0.0, 1.0);
    let bowl = t * t * (3.0 - 2.0 * t);
    bed_y + (lip_y - bed_y) * bowl
}

/// Smooth `[0, 1]` taper fading river channel carving cleanly to natural terrain
/// over the first and last [`RIVER_END_TAPER_M`] of an authored river polyline.
///
/// Only applied when `water_table_y` is `None` so water-table inlets stay full
/// depth all the way into the lake basin.
fn river_end_taper(river: &CourseRiver, x: f32, z: f32, reach_m: f32) -> f32 {
    let (Some(first), Some(last)) = (river.points.first(), river.points.last()) else {
        return 0.0;
    };
    let bound = reach_m + RIVER_END_TAPER_M;
    let bound_sq = bound * bound;
    let d0_sq = (x - first.x) * (x - first.x) + (z - first.z) * (z - first.z);
    let d1_sq = (x - last.x) * (x - last.x) + (z - last.z) * (z - last.z);
    if d0_sq >= bound_sq && d1_sq >= bound_sq {
        return 1.0;
    }

    let mut total_len = 0.0_f32;
    let mut best_dist_sq = f32::INFINITY;
    let mut best_s = 0.0_f32;
    for window in river.points.windows(2) {
        let p0 = window[0];
        let p1 = window[1];
        let ax = p1.x - p0.x;
        let az = p1.z - p0.z;
        let len_sq = ax * ax + az * az;
        if len_sq <= 1.0e-12 || !len_sq.is_finite() {
            continue;
        }
        let seg_len = len_sq.sqrt();
        let apx = x - p0.x;
        let apz = z - p0.z;
        let t = ((apx * ax + apz * az) / len_sq).clamp(0.0, 1.0);
        let cx = p0.x + t * ax;
        let cz = p0.z + t * az;
        let dx = x - cx;
        let dz = z - cz;
        let dist_sq = dx * dx + dz * dz;
        if dist_sq < best_dist_sq {
            best_dist_sq = dist_sq;
            best_s = total_len + t * seg_len;
        }
        total_len += seg_len;
    }
    let taper_m = RIVER_END_TAPER_M.min(total_len * 0.5);
    if taper_m <= 1.0e-3 || !best_dist_sq.is_finite() {
        return 0.0;
    }
    let end_dist = best_s.min((total_len - best_s).max(0.0));
    relief::smoothstep(0.0, taper_m, end_dist)
}
