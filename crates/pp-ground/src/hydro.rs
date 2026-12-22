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
/// Minimum earth bank lip height above a ground-resolved river water surface, metres.
pub const RIVER_BANK_LIP_ABOVE_WATER_M: f32 = 0.40;
/// Maximum segment length when subdividing a sloped river to clamp water_y below terrain, metres.
const RIVER_RESOLVE_STEP_M: f32 = 6.0;
/// Lateral probe distance beyond `half_width` when checking uncut bank ground, metres.
const RIVER_BANK_LIP_PROBE_M: f32 = 1.5;
/// Authored rivers whose points all sit above `water_table_y + margin` stay sloped mountain ribbons.
const WATER_TABLE_ELEVATED_MARGIN_M: f32 = 2.0;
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
        self.rebuild_river_state();
        self.refresh_branch_road_elevations();
    }

    pub(crate) fn rebuild_river_state(&mut self) {
        let water_table_y = self.water_table_y;
        self.resolved_rivers = self
            .rivers
            .iter()
            .map(|river| self.resolve_river(river, water_table_y))
            .collect();
        self.rebuild_river_bounds();
    }

    fn resolve_river(&self, river: &CourseRiver, water_table_y: Option<f32>) -> CourseRiver {
        if river.points.len() < 2 {
            return river.clone();
        }
        if let Some(wy) = water_table_y
            && river_uses_water_table_at(river, wy)
        {
            let points = river
                .points
                .iter()
                .map(|pt| pp_course::RiverPoint {
                    x: pt.x,
                    z: pt.z,
                    water_y: wy,
                })
                .collect();
            return CourseRiver {
                id: river.id.clone(),
                width_m: river.width_m,
                depth_m: river.depth_m,
                points,
            };
        }
        let subdivided = subdivide_river_points(&river.points, RIVER_RESOLVE_STEP_M);
        let half_w = river.width_m * 0.5;
        let outer_probe = half_w + RIVER_BANK_LIP_PROBE_M;
        let mut caps = Vec::with_capacity(subdivided.len());
        let mut ys = Vec::with_capacity(subdivided.len());
        for (i, pt) in subdivided.iter().enumerate() {
            let (left_x, left_z) = river_point_left_normal(&subdivided, i);
            let mut min_ground = f32::INFINITY;
            for offset in [-outer_probe, -half_w, 0.0, half_w, outer_probe] {
                let sx = pt.x + left_x * offset;
                let sz = pt.z + left_z * offset;
                let g = self
                    .pre_river_height(sx, sz)
                    .min(self.relief_height(sx, sz));
                min_ground = min_ground.min(g);
            }
            let cap = min_ground - RIVER_BANK_LIP_ABOVE_WATER_M;
            let clamped = pt.water_y.min(cap);
            caps.push(cap);
            ys.push(clamped);
        }
        // Smooth water surface along the centerline while strictly respecting the
        // uncut-bank ceiling so water never floats above adjacent ground.
        for _ in 0..2 {
            let prev = ys.clone();
            for i in 1..ys.len().saturating_sub(1) {
                let smoothed = 0.25 * prev[i - 1] + 0.5 * prev[i] + 0.25 * prev[i + 1];
                ys[i] = smoothed.min(caps[i]).min(subdivided[i].water_y);
            }
        }
        for i in 1..ys.len() {
            ys[i] = ys[i].min(ys[i - 1]);
        }
        let points = subdivided
            .into_iter()
            .zip(ys)
            .map(|(pt, water_y)| pp_course::RiverPoint {
                x: pt.x,
                z: pt.z,
                water_y,
            })
            .collect();
        CourseRiver {
            id: river.id.clone(),
            width_m: river.width_m,
            depth_m: river.depth_m,
            points,
        }
    }

    fn rebuild_river_bounds(&mut self) {
        let water_table_y = self.water_table_y;
        self.river_bounds = self
            .resolved_rivers
            .iter()
            .map(|river| {
                let half_w = river.width_m * 0.5;
                let bank_reach = half_w + river_bank_blend_m(half_w);
                let uses_wt = water_table_y.is_some_and(|wy| river_uses_water_table_at(river, wy));
                let reach = if uses_wt {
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

    /// Authored river paths registered on this field.
    #[must_use]
    pub fn rivers(&self) -> &[CourseRiver] {
        &self.rivers
    }

    /// Ground-resolved river paths actually driving [`Self::height`] carving and water drawing.
    ///
    /// On valley water-table courses, valley rivers resolve to `water_table_y`.
    /// On sloped rivers, every point's `water_y` is clamped at least
    /// [`RIVER_BANK_LIP_ABOVE_WATER_M`] below adjacent uncut bank terrain so no
    /// water ribbon can float above the earth, then forced non-increasing from
    /// upstream to downstream so the ribbon never climbs uphill.
    #[must_use]
    pub fn resolved_rivers(&self) -> &[CourseRiver] {
        &self.resolved_rivers
    }

    /// Whether `river` belongs to the flat valley water table rather than a sloped ribbon.
    #[must_use]
    pub fn river_uses_water_table(&self, river: &CourseRiver) -> bool {
        self.water_table_y
            .is_some_and(|wy| river_uses_water_table_at(river, wy))
    }

    /// Set an optional constant valley water-table elevation, in metres.
    ///
    /// When `Some(wy)`, river carving is strictly down-carve only (`height.min(target)`):
    /// terrain is never pushed upward into an artificial levee or berm, so both
    /// carved riverbeds and naturally low valley basins fill cleanly at `wy`.
    pub fn set_water_table_y(&mut self, water_table_y: Option<f32>) {
        self.water_table_y = water_table_y.filter(|y| y.is_finite());
        self.rebuild_river_state();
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
        let rivers = if self.resolved_rivers.is_empty() {
            &self.rivers
        } else {
            &self.resolved_rivers
        };
        for (index, river) in rivers.iter().enumerate() {
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            if best.is_none_or(|(b, _)| sample.lateral_distance_m < b.lateral_distance_m) {
                best = Some((sample, index));
            }
        }
        best.map(|(sample, index)| (sample, &rivers[index]))
    }

    pub(crate) fn with_rivers(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.resolved_rivers.is_empty() {
            return height;
        }
        let mut carved: Option<f32> = None;
        let mut cached_road_dist: Option<f32> = None;
        for (index, river) in self.resolved_rivers.iter().enumerate() {
            if let Some(&[min_x, max_x, min_z, max_z]) = self.river_bounds.get(index)
                && (x < min_x || x > max_x || z < min_z || z > max_z)
            {
                continue;
            }
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            let half_width = river.width_m * 0.5;
            let bank_blend_m = river_bank_blend_m(half_width);
            let outer_basin_m = half_width + WATER_TABLE_OUTER_BASIN_EXTRA_M;
            let uses_wt = self
                .water_table_y
                .is_some_and(|wy| river_uses_water_table_at(river, wy));
            let reach_m = if uses_wt {
                outer_basin_m.max(half_width + bank_blend_m)
            } else {
                half_width + bank_blend_m
            };
            if sample.lateral_distance_m > reach_m {
                continue;
            }
            let water_y = sample.water_y;
            // Strictly down-carve: expose the full water channel below `water_y`
            // and cut banks smoothly down from natural ground with zero raised berm.
            let raw = if sample.lateral_distance_m <= half_width {
                river_channel_height(
                    sample.lateral_distance_m,
                    half_width,
                    water_y,
                    river.depth_m,
                    height,
                )
            } else if sample.lateral_distance_m < half_width + bank_blend_m {
                river_bank_height(
                    sample.lateral_distance_m,
                    half_width,
                    bank_blend_m,
                    water_y,
                    height,
                )
            } else {
                height
            };
            let target = if uses_wt && let Some(wy) = self.water_table_y {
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
                let away_from_road = crate::protect::water_table_road_keep(road_dist);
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
        let carve_weight =
            crate::protect::river_road_carve_weight(road_dist, self.in_bridge_notch_span(x, z));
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
            let protect = crate::protect::viaduct_road_keep(road_dist);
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

fn river_bank_blend_m(half_width: f32) -> f32 {
    (half_width * 0.85).clamp(5.0, 14.0)
}

fn river_uses_water_table_at(river: &CourseRiver, water_table_y: f32) -> bool {
    !river.points.is_empty()
        && river
            .points
            .iter()
            .all(|pt| pt.water_y <= water_table_y + WATER_TABLE_ELEVATED_MARGIN_M)
}

fn subdivide_river_points(
    points: &[pp_course::RiverPoint],
    max_step_m: f32,
) -> Vec<pp_course::RiverPoint> {
    if points.len() < 2 {
        return points.to_vec();
    }
    let mut out = Vec::with_capacity(points.len());
    for (seg, window) in points.windows(2).enumerate() {
        let p0 = window[0];
        let p1 = window[1];
        let seg_len = (p1.x - p0.x).hypot(p1.z - p0.z);
        let steps = ((seg_len / max_step_m).ceil() as usize).max(1);
        let last_seg = seg + 2 == points.len();
        let end = if last_seg { steps } else { steps - 1 };
        for step in 0..=end {
            let t = step as f32 / steps as f32;
            out.push(pp_course::RiverPoint {
                x: p0.x + (p1.x - p0.x) * t,
                z: p0.z + (p1.z - p0.z) * t,
                water_y: p0.water_y + (p1.water_y - p0.water_y) * t,
            });
        }
    }
    out
}

fn river_point_left_normal(points: &[pp_course::RiverPoint], index: usize) -> (f32, f32) {
    let (dx, dz) = if index == 0 {
        (points[1].x - points[0].x, points[1].z - points[0].z)
    } else if index + 1 >= points.len() {
        let last = points.len() - 1;
        (
            points[last].x - points[last - 1].x,
            points[last].z - points[last - 1].z,
        )
    } else {
        (
            points[index + 1].x - points[index - 1].x,
            points[index + 1].z - points[index - 1].z,
        )
    };
    let len = dx.hypot(dz).max(1.0e-6);
    (-dz / len, dx / len)
}

/// Curved U-trough elevation inside the water channel (`0` at centreline, `half_width` at waterline),
/// exposing the full authored `width_m` below `water_y` while staying strictly `<= natural_height`.
fn river_channel_height(
    lateral: f32,
    half_width: f32,
    water_y: f32,
    depth_m: f32,
    natural_height: f32,
) -> f32 {
    let edge_y = water_y.min(natural_height);
    let bed_y = (water_y - depth_m).min(edge_y);
    if half_width <= 1.0e-3 {
        return bed_y;
    }
    let t = (lateral / half_width).clamp(0.0, 1.0);
    bed_y + (edge_y - bed_y) * (t * t)
}

/// Smooth cut-bank slope outside the waterline (`half_width .. half_width + bank_blend_m`),
/// rising cleanly above `water_y` to overlap tucked ribbon edges and joining `natural_height`
/// with zero artificial berm.
fn river_bank_height(
    lateral: f32,
    half_width: f32,
    bank_blend_m: f32,
    water_y: f32,
    natural_height: f32,
) -> f32 {
    let edge_y = water_y.min(natural_height);
    if bank_blend_m <= 1.0e-3 {
        return natural_height;
    }
    let u = ((lateral - half_width) / bank_blend_m).clamp(0.0, 1.0);
    let inv = 1.0 - u;
    let bank_curve = 1.0 - inv * inv * inv;
    edge_y + (natural_height - edge_y) * bank_curve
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::heightfield::GroundNotch;
    use pp_course::{CourseRiver, RiverPoint};
    use pp_theme::Theme;

    use crate::field_test_support::river_field;

    #[test]
    fn ground_notch_drops_the_span_centre() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut field = Field::new(&samples, 7);
        field.use_relief(Theme::builtin().relief, 7);
        let centre_x = 0.0_f32;
        let centre_z = 200.0_f32;
        let natural_centre = field.height(centre_x, centre_z);
        let past_along_z = 221.0_f32;
        let natural_past = field.height(centre_x, past_along_z);
        let outside_x = 30.0_f32;
        let natural_outside = field.height(outside_x, centre_z);
        field.set_notches(vec![GroundNotch {
            x: centre_x,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 20.0,
            half_width_m: 10.0,
            floor_y: 30.0,
            side_blend_m: 8.0,
        }]);
        assert!(
            (field.height(centre_x, centre_z) - 30.0).abs() < 0.05,
            "notch floor at centre"
        );
        assert!(
            (field.height(centre_x, past_along_z) - natural_past).abs() < 0.05,
            "past half_length keeps natural height"
        );
        assert!(
            (field.height(outside_x, centre_z) - natural_outside).abs() < 0.05,
            "outside side blend keeps natural height"
        );
        assert!(
            natural_centre > 30.0,
            "test setup: natural centre should sit above the notch floor ({natural_centre:.3})"
        );
    }

    #[test]
    fn viaduct_gorge_carves_sloped_winding_ravine_and_protects_nearby_road() {
        // Main viaduct leg along x = 0 (z = -100..460), then switchback leg along x = 95 (z = 460..40).
        let mut samples = Vec::new();
        for step in 0..=56 {
            samples.push([0.0_f32, 100.0, -100.0 + step as f32 * 10.0]);
        }
        for step in 1..=9 {
            samples.push([step as f32 * 10.0, 100.0, 460.0]);
        }
        samples.push([95.0, 100.0, 460.0]);
        for step in 1..=42 {
            samples.push([95.0_f32, 100.0, 460.0 - step as f32 * 10.0]);
        }

        let mut natural = Field::new(&samples, 13);
        natural.use_relief_reach(Theme::builtin().relief, 13, 512.0);
        let mut field = Field::new(&samples, 13);
        field.use_relief_reach(Theme::builtin().relief, 13, 512.0);

        let centre_z = 200.0_f32;
        let floor_y = 72.5_f32; // ~27.3 m drop under a 44 m stone viaduct
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 20.85,
            half_width_m: 28.0,
            floor_y,
            side_blend_m: 14.0,
        }]);

        // 1. Gorge floor under the viaduct center and outer creek prop sits cleanly at floor_y.
        assert!(
            (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
            "viaduct gorge floor at centre: {:.3}",
            field.height(0.0, centre_z)
        );
        assert!(
            (field.height(-16.0, centre_z) - floor_y).abs() < 0.05,
            "viaduct gorge floor at outer creek prop: {:.3}",
            field.height(-16.0, centre_z)
        );

        // 2. Approach road past the stone end-abutment stays completely untouched.
        let approach_z = centre_z + 21.5;
        assert!(
            (field.height(0.0, approach_z) - natural.height(0.0, approach_z)).abs() < 0.02,
            "approach road past viaduct abutment drifted: {:.3} vs {:.3}",
            field.height(0.0, approach_z),
            natural.height(0.0, approach_z)
        );

        // 3. Smooth sloped gorge walls along `along` directly under the deck (no 90 deg step).
        let mut prev_h = field.height(0.0, centre_z);
        for step in 1..=24 {
            let z = centre_z + step as f32;
            let h = field.height(0.0, z);
            assert!(
                (h - prev_h).abs() < 4.5,
                "steep step under viaduct at along={step}: {prev_h:.2} -> {h:.2}"
            );
            prev_h = h;
        }
        let mid_wall_h = field.height(0.0, centre_z + 15.0);
        assert!(
            mid_wall_h > floor_y + 4.0 && mid_wall_h < natural.height(0.0, centre_z + 15.0) - 4.0,
            "under-deck gorge wall should slope smoothly through mid-height: {mid_wall_h:.2}"
        );

        // 4. Sweeps far past 60 m across the open valley (-X) with organic meander and gentle walls.
        let mut floor_alongs = Vec::new();
        for &across_x in &[-65.0_f32, -100.0, -140.0] {
            let mut best_carve = 0.0_f32;
            let mut best_along = 0.0_f32;
            let mut prev_canyon_h = field.height(across_x, centre_z - 80.0);
            for step in -39..=40 {
                let along = step as f32 * 2.0;
                let z = centre_z + along;
                let h = field.height(across_x, z);
                let nat = natural.height(across_x, z);
                let carve = nat - h;
                if carve > best_carve {
                    best_carve = carve;
                    best_along = along;
                }
                assert!(
                    (h - prev_canyon_h).abs() < 2.8,
                    "canyon wall too steep at x={across_x}, along={along}: {prev_canyon_h:.2} -> {h:.2}"
                );
                prev_canyon_h = h;
            }
            assert!(
                best_carve > 14.0,
                "gorge at across={across_x} should remain a deep alpine ravine (carve={best_carve:.2} m)"
            );
            floor_alongs.push(best_along);
        }
        assert!(
            floor_alongs.iter().any(|&a| a.abs() >= 4.0),
            "gorge centerline should wind organically away from along=0: {floor_alongs:?}"
        );

        // 5. Outer valley fade has no dead-end bathtub cliff and returns to natural past 220 m.
        let mut prev_min_carve: Option<f32> = None;
        for step in 10..=58 {
            let x = -(step as f32) * 4.0;
            let max_carve = (-40..=40)
                .map(|dz| {
                    let z = centre_z + dz as f32 * 2.0;
                    natural.height(x, z) - field.height(x, z)
                })
                .fold(0.0_f32, f32::max);
            if let Some(prev) = prev_min_carve {
                assert!(
                    (max_carve - prev).abs() < 3.5,
                    "abrupt lateral bathtub step near x={x}: carve {prev:.2} -> {max_carve:.2}"
                );
            }
            prev_min_carve = Some(max_carve);
        }
        assert!(
            (field.height(-225.0, centre_z) - natural.height(-225.0, centre_z)).abs() < 0.02,
            "past outer gorge fade should match natural terrain"
        );

        // 6. Strictly down-carve only across the entire gorge footprint.
        for ix in -56..=56 {
            let x = ix as f32 * 4.0;
            for iz in -20..=20 {
                let z = centre_z + iz as f32 * 4.0;
                let carved = field.height(x, z);
                let nat = natural.height(x, z);
                assert!(
                    carved <= nat + 1.0e-4,
                    "viaduct gorge raised terrain at ({x}, {z}): carved={carved:.3} > natural={nat:.3}"
                );
            }
        }

        // 7. Nearby switchback road leg at x = 95.0 (plus both shoulders) stays uncarved.
        for &road_x in &[91.0_f32, 95.0, 99.0] {
            for &dz in &[-20.0_f32, 0.0, 20.0] {
                let z = centre_z + dz;
                let carved = field.height(road_x, z);
                let nat = natural.height(road_x, z);
                assert!(
                    (carved - nat).abs() < 0.02,
                    "nearby switchback road at ({road_x}, {z}) dropped: carved={carved:.3} vs natural={nat:.3}"
                );
            }
        }
    }

    #[test]
    fn short_creek_bridge_notch_stays_narrow_with_smooth_offroad_banks() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut natural = Field::new(&samples, 5);
        natural.use_relief_reach(Theme::builtin().relief, 5, 512.0);
        let mut field = Field::new(&samples, 5);
        field.use_relief_reach(Theme::builtin().relief, 5, 512.0);

        let centre_z = 200.0_f32;
        let floor_y = 47.85_f32; // ~2.15 m creek bridge drop
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 4.45,
            half_width_m: 8.4,
            floor_y,
            side_blend_m: 3.8,
        }]);

        assert!(
            (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
            "creek floor under bridge"
        );
        // Road deck immediately past abutment stays crisp and untouched.
        let road_past = centre_z + 4.6;
        assert!(
            (field.height(0.0, road_past) - natural.height(0.0, road_past)).abs() < 0.02,
            "approach road immediately past creek abutment must stay natural"
        );
        // Away from the road deck (across = 7.0 m), the creek bank tapers gently past half_length_m.
        let bank_z = centre_z + 5.2;
        let bank_h = field.height(7.0, bank_z);
        let nat_bank = natural.height(7.0, bank_z);
        assert!(
            bank_h < nat_bank - 0.15 && bank_h > floor_y + 0.15,
            "off-road creek bank should slope smoothly instead of a 90 deg drop: {bank_h:.3} vs {nat_bank:.3}"
        );
        // Stays strictly narrow laterally outside half_width_m + side_blend_m = 12.2 m.
        assert!(
            (field.height(14.0, centre_z) - natural.height(14.0, centre_z)).abs() < 0.02,
            "creek bridge notch must stay narrow outside side_blend_m"
        );
    }

    #[test]
    fn sloped_river_resolved_water_y_never_rises_downstream() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Raise uncut bank ground on the downstream half so per-point caps climb along +Z
        // while the authored surface stays high and flat.
        let river_x = 220.0_f32;
        field.set_pads(vec![(river_x, 72.0, 42.0, 118.0)]);

        let mut points = Vec::new();
        for step in 0..=36 {
            let z = -72.0 + step as f32 * 4.0;
            points.push(RiverPoint {
                x: river_x,
                z,
                water_y: 120.0,
            });
        }
        let river = CourseRiver {
            id: "uphill_cap".to_owned(),
            width_m: 18.0,
            depth_m: 3.0,
            points,
        };
        field.set_rivers(vec![river]);
        let resolved = &field.resolved_rivers()[0].points;
        assert!(
            resolved.len() >= 3,
            "subdivided resolve should yield multiple points"
        );

        let upstream_y = resolved[0].water_y;
        let last = resolved.last().expect("resolved points");
        let bank_down = field
            .pre_river_height(last.x, last.z)
            .min(field.relief_height(last.x, last.z));
        let cap_down = bank_down - RIVER_BANK_LIP_ABOVE_WATER_M;
        assert!(
            cap_down > upstream_y + 0.25,
            "downstream bank cap ({cap_down:.2}) should sit above upstream water ({upstream_y:.2})"
        );
        assert!(
            last.water_y < cap_down - 1.0e-3,
            "monotonic ribbon must stay below the rising downstream bank cap ({cap_down:.2}), got {:.3}",
            last.water_y
        );

        let mut prev_y = upstream_y;
        for pt in resolved.iter().skip(1) {
            assert!(
                pt.water_y <= prev_y + 1.0e-5,
                "downstream water_y ({:.3}) must not exceed upstream ({:.3}) at z={:.1}",
                pt.water_y,
                prev_y,
                pt.z
            );
            prev_y = pt.water_y;
        }
    }

    #[test]
    fn river_channel_carves_u_trough_and_blends_to_terrain() {
        let river = CourseRiver {
            id: "test".to_owned(),
            width_m: 24.0,
            depth_m: 4.0,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: 62.0,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: 62.0,
                },
            ],
        };
        let field = river_field(vec![river.clone()]);
        let mut without = Field::new(&[[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]], 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);
        let natural = without.height_exact(180.0, 0.0);
        assert!(
            natural > 62.0 - 4.0 + 0.5,
            "natural meadow should sit above the river bed ({natural:.2})"
        );
        let center = field.height_exact(180.0, 0.0);
        assert!(
            (center - (62.0 - 4.0)).abs() < 0.08,
            "river centre should reach bed_y, got {center:.3}"
        );
        let off_channel_x = 205.0;
        let far_bank = field.height_exact(off_channel_x, 0.0);
        assert!(
            (far_bank - without.height_exact(off_channel_x, 0.0)).abs() < 0.15,
            "outside bank blend should match natural ({far_bank:.2})"
        );
        let mut prev = field.height_exact(off_channel_x, -40.0);
        for step in (-39..=40).step_by(1) {
            let h = field.height_exact(off_channel_x, step as f32);
            assert!(
                (h - prev).abs() < 0.35,
                "river transect step {}: jump {:.3}",
                step,
                (h - prev).abs()
            );
            prev = h;
        }
        assert_eq!(field.rivers().len(), 1);
        assert_eq!(field.rivers()[0].id, river.id);
    }

    #[test]
    fn parallel_river_protects_roadbed_but_bridge_notch_allows_depth() {
        let samples = vec![[0.0_f32, 55.0, -100.0], [0.0, 55.0, 500.0]];
        let river = CourseRiver {
            id: "mill".to_owned(),
            width_m: 28.0,
            depth_m: 5.0,
            points: vec![
                RiverPoint {
                    x: -120.0,
                    z: 200.0,
                    water_y: 50.0,
                },
                RiverPoint {
                    x: 120.0,
                    z: 200.0,
                    water_y: 50.0,
                },
            ],
        };
        let mut field = Field::new(&samples, 3);
        field.use_relief_reach(Theme::builtin().relief, 3, 512.0);
        field.set_rivers(vec![river]);
        let bed_y = 50.0 - 5.0;
        let natural_beside_road = field.height_exact(4.2, 200.0);
        let channel_mid = field.height_exact(-12.0, 200.0);
        assert!(
            channel_mid <= bed_y + 0.12,
            "open channel should reach bed ({channel_mid:.3})"
        );
        let protected = field.height_exact(3.5, 200.0);
        assert!(
            (protected - natural_beside_road).abs() < 0.08,
            "road shoulder must stay natural ({protected:.3} vs {natural_beside_road:.3})"
        );
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: 200.0,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 26.0,
            half_width_m: 12.0,
            floor_y: bed_y,
            side_blend_m: 6.0,
        }]);
        let under_bridge = field.height(0.0, 200.0);
        assert!(
            under_bridge <= bed_y + 0.08,
            "bridge notch span should allow river bed ({under_bridge:.3})"
        );
        assert!(
            (field.height_exact(3.5, 230.0) - field.height_exact(4.2, 230.0)).abs() < 0.1,
            "past the notch span, road protection should return"
        );
    }

    #[test]
    fn non_water_table_river_never_raises_floating_berms_on_low_terrain() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut without = Field::new(&samples, 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Case 1: water surface sits well above natural terrain (even bed_y > natural).
        // Non-water-table rivers must NEVER lift low terrain into raised aqueduct levees.
        let natural_at_lip = without.height_exact(192.0, 0.0);
        let high_water_y = natural_at_lip + 6.0;
        let depth_m = 3.5;
        let elevated = CourseRiver {
            id: "elevated_flume".to_owned(),
            width_m: 24.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: high_water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: high_water_y,
                },
            ],
        };
        let high_field = river_field(vec![elevated]);
        assert!(
            natural_at_lip < high_water_y - 1.0,
            "test setup: natural terrain ({natural_at_lip:.2}) must sit below water_y ({high_water_y:.2})"
        );
        // Resolved water surface must clamp strictly below the lowest adjacent bank ground
        // so the river never floats as a raised aqueduct/viaduct.
        let high_resolved = high_field.resolved_rivers()[0]
            .closest_sample(180.0, 0.0)
            .expect("resolved elevated river")
            .water_y;
        assert!(
            high_resolved <= natural_at_lip - RIVER_BANK_LIP_ABOVE_WATER_M + 1.0e-3,
            "resolved water_y ({high_resolved:.3}) must sit at least {RIVER_BANK_LIP_ABOVE_WATER_M} m below bank ({natural_at_lip:.3})"
        );
        for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
            let nat = without.height_exact(x, 0.0);
            let h = high_field.height_exact(x, 0.0);
            assert!(
                h <= nat + 1.0e-4,
                "non-water-table river raised terrain into a berm at x={x}: {h:.3} > natural {nat:.3}"
            );
        }
        assert!(
            high_field.height_exact(180.0, 0.0) < high_resolved - depth_m + 0.08,
            "even when authored high, river centre must carve below resolved water_y as the low point"
        );

        // Case 2: authored water_y sits slightly above natural terrain.
        // The resolved water surface drops under the surrounding earth, the bed carves to the
        // lowest point, and the cut bank rises above the water surface without raising any berm.
        let natural_center = without.height_exact(180.0, 0.0);
        let mid_water_y = natural_center.max(natural_at_lip) + 1.0;
        let shallow_bank = CourseRiver {
            id: "low_bank_river".to_owned(),
            width_m: 24.0,
            depth_m: 4.0,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: mid_water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: mid_water_y,
                },
            ],
        };
        let low_bank_field = river_field(vec![shallow_bank]);
        let resolved_mid_y = low_bank_field.resolved_rivers()[0]
            .closest_sample(180.0, 0.0)
            .expect("resolved low-bank river")
            .water_y;
        assert!(
            resolved_mid_y <= natural_at_lip - RIVER_BANK_LIP_ABOVE_WATER_M + 1.0e-3,
            "resolved water_y ({resolved_mid_y:.3}) must sit below natural bank ({natural_at_lip:.3})"
        );
        let expected_bed = resolved_mid_y - 4.0;
        let center_y = low_bank_field.height_exact(180.0, 0.0);
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "channel centre should carve down to {expected_bed:.2}, got {center_y:.3}"
        );
        for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
            let nat = without.height_exact(x, 0.0);
            let h = low_bank_field.height_exact(x, 0.0);
            assert!(
                h <= nat + 1.0e-4,
                "low-bank river raised terrain above natural relief at x={x}: {h:.3} > {nat:.3}"
            );
        }
        assert!(
            low_bank_field.height_exact(193.5, 0.0) > resolved_mid_y,
            "cut bank outside half_width must sit above resolved water_y to overlap ribbon edge"
        );
    }

    #[test]
    fn authored_river_is_lowest_point_with_water_under_bank_lip() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut baseline = Field::new(&samples, 9);
        baseline.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        let river = CourseRiver {
            id: "cut_channel".to_owned(),
            width_m: 20.0,
            depth_m: 3.2,
            points: vec![
                RiverPoint {
                    x: 160.0,
                    z: -100.0,
                    water_y: 62.0,
                },
                RiverPoint {
                    x: 160.0,
                    z: 100.0,
                    water_y: 62.0,
                },
            ],
        };
        let field = river_field(vec![river]);
        let water_y = field.resolved_rivers()[0]
            .closest_sample(160.0, 0.0)
            .expect("resolved")
            .water_y;
        let center_y = field.height(160.0, 0.0);

        // Centre is strictly the lowest point across the entire corridor transect.
        for dx in -24..=24 {
            let x = 160.0 + dx as f32;
            let h = field.height(x, 0.0);
            let nat = baseline.height(x, 0.0);
            assert!(
                h >= center_y - 1.0e-3,
                "river centre ({center_y:.3}) must be the lowest point in its corridor, got {h:.3} at dx={dx}"
            );
            assert!(
                h <= nat + 1.0e-4,
                "river must never raise terrain above natural at dx={dx}: {h:.3} > {nat:.3}"
            );
        }

        // Full authored width_m (|dx| < 10 m) sits strictly below water_y so the earth
        // cut exposes the full blue ribbon.
        for dx in -9..=9 {
            let x = 160.0 + dx as f32;
            let h = field.height(x, 0.0);
            assert!(
                h < water_y,
                "inside river width at dx={dx}, bed ({h:.3}) must sit below water_y ({water_y:.3})"
            );
        }

        // Outside half_width (|dx| >= 11 m), the carved earth rises strictly above water_y
        // so the water ribbon sits tucked slightly under the surrounding earth.
        for dx in [-12_i32, -11, 11, 12] {
            let x = 160.0 + dx as f32;
            let h = field.height(x, 0.0);
            assert!(
                h > water_y,
                "cut bank at dx={dx} ({h:.3}) must sit above water_y ({water_y:.3})"
            );
        }
    }

    #[test]
    fn non_water_table_river_tapers_channel_ends_while_water_table_stays_full_depth() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut without = Field::new(&samples, 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        let water_y = 62.0_f32;
        let depth_m = 4.0_f32;
        let bed_y = water_y - depth_m;
        let river = CourseRiver {
            id: "tapered_creek".to_owned(),
            width_m: 24.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y,
                },
            ],
        };

        // Without water_table_y: endpoints taper smoothly to natural terrain over 10 m,
        // eliminating vertical dead-end ditches and craters past the polyline ends.
        let non_wt = river_field(vec![river.clone()]);
        for z in [-126.0_f32, -120.0, 120.0, 126.0] {
            let nat = without.height_exact(180.0, z);
            let h = non_wt.height_exact(180.0, z);
            assert!(
                (h - nat).abs() < 1.0e-3,
                "non-water-table river end at z={z} should match natural terrain ({h:.3} vs {nat:.3})"
            );
        }
        for z in [-115.0_f32, 115.0] {
            let nat = without.height_exact(180.0, z);
            let h = non_wt.height_exact(180.0, z);
            assert!(
                h > bed_y + 0.5 && h < nat - 0.5,
                "mid-taper at z={z} should smoothly ramp between bed ({bed_y:.2}) and natural ({nat:.2}), got {h:.3}"
            );
        }
        for z in [-108.0_f32, 0.0, 108.0] {
            let h = non_wt.height_exact(180.0, z);
            assert!(
                (h - bed_y).abs() < 0.08,
                "interior channel at z={z} must keep full depth ({h:.3} vs {bed_y:.2})"
            );
        }

        // With water_table_y: inlets stay full depth right to their endpoints so they
        // open seamlessly into the valley lake.
        let mut wt = river_field(vec![river]);
        wt.set_water_table_y(Some(water_y));
        for z in [-120.0_f32, 120.0] {
            let h = wt.height_exact(180.0, z);
            assert!(
                (h - bed_y).abs() < 0.08,
                "water-table river inlet at z={z} must remain full depth ({h:.3} vs {bed_y:.2})"
            );
        }
    }

    #[test]
    fn river_proximity_queries_match_geometry() {
        let river = CourseRiver {
            id: "q".to_owned(),
            width_m: 20.0,
            depth_m: 3.0,
            points: vec![
                RiverPoint {
                    x: 300.0,
                    z: -50.0,
                    water_y: 40.0,
                },
                RiverPoint {
                    x: 300.0,
                    z: 50.0,
                    water_y: 40.0,
                },
            ],
        };
        let field = river_field(vec![river]);
        let centre = field.river_edge_distance_m(300.0, 0.0).expect("river");
        let on_lip = field.river_edge_distance_m(310.0, 0.0).expect("river");
        let outside = field.river_edge_distance_m(325.0, 0.0).expect("river");
        assert!(centre < -5.0, "inside water {centre:.3}");
        assert!(on_lip.abs() < 0.05, "on lip {on_lip:.3}");
        assert!((outside - 15.0).abs() < 0.05, "outside {outside:.3}");
        assert!(field.is_in_river(300.0, 0.0, 0.0));
        assert!(field.is_in_river(309.0, 0.0, 1.0));
        assert!(!field.is_in_river(325.0, 0.0, 0.0));
        assert_eq!(field.river_distance_m(300.0, 0.0), Some(centre));
    }

    #[test]
    fn water_table_y_down_carves_river_without_raising_low_valley_or_touching_roadbed() {
        let samples: Vec<[f32; 3]> = (-50..=150)
            .map(|step| [0.0_f32, 4.0, step as f32 * 4.0])
            .collect();
        let mut baseline = Field::new(&samples, 9);
        baseline.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Pick a water table that sits above a natural valley depression at (140, 0)
        // while staying below the roadbed, proving down-carve-only never lifts berms.
        let natural_valley = baseline.height(140.0, 0.0);
        let natural_channel = baseline.height(80.0, 0.0);
        let water_y = natural_valley.min(natural_channel) + 1.5;
        let depth_m = 3.4_f32;
        let river_high = CourseRiver {
            id: "valley_river".to_owned(),
            width_m: 16.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 80.0,
                    z: -150.0,
                    water_y,
                },
                RiverPoint {
                    x: 80.0,
                    z: 150.0,
                    water_y,
                },
            ],
        };
        let river_crossing_road = CourseRiver {
            id: "near_road".to_owned(),
            width_m: 16.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: -60.0,
                    z: 240.0,
                    water_y,
                },
                RiverPoint {
                    x: 60.0,
                    z: 240.0,
                    water_y,
                },
            ],
        };
        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(Theme::builtin().relief, 9, 640.0);
        field.set_rivers(vec![river_high, river_crossing_road]);
        field.set_water_table_y(Some(water_y));
        assert_eq!(field.water_table_y(), Some(water_y));

        // Channel centre carves down to water_y - depth_m (never above natural ground).
        let center_y = field.height(80.0, 0.0);
        let expected_bed = (water_y - depth_m).min(natural_channel);
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "riverbed should carve down to {expected_bed:.2}, got {center_y:.3}"
        );

        // Down-carve-only invariant: terrain is NEVER pushed upward into a raised levee/berm,
        // and natural valley basins dipping below water_y stay untouched!
        for &(x, z) in &[
            (72.0_f32, 0.0_f32),
            (88.0, 0.0),
            (94.0, 0.0),
            (140.0, 0.0),
            (-120.0, 0.0),
            (200.0, 100.0),
        ] {
            let nat = baseline.height(x, z);
            let h = field.height(x, z);
            assert!(
                h <= nat + 1.0e-4,
                "water_table_y raised terrain into a berm at ({x}, {z}): {h:.3} > natural {nat:.3}"
            );
        }
        assert!(
            (field.height(140.0, 0.0) - natural_valley).abs() < 1.0e-4,
            "natural valley floor below water_y must remain at natural height ({:.3} vs {:.3})",
            field.height(140.0, 0.0),
            natural_valley
        );

        // Non-bridge roadbed stays protected even where a river crosses the corridor.
        let natural_road = baseline.height(0.0, 240.0);
        let road_h = field.height(0.0, 240.0);
        assert!(
            (road_h - natural_road).abs() < 0.05,
            "non-bridge roadbed must stay protected ({road_h:.3} vs {natural_road:.3})"
        );
    }

    #[test]
    fn water_table_y_submerges_low_valley_levee_while_keeping_hills_and_road_dry() {
        let samples: Vec<[f32; 3]> = (-25..=150)
            .map(|step| {
                let z = step as f32 * 4.0;
                let y = 1.0 + 9.0 * relief::smoothstep(100.0, 300.0, z);
                [0.0_f32, y, z]
            })
            .collect();
        let mut flat_relief = Theme::builtin().relief;
        flat_relief.amplitude_m = 0.0;
        flat_relief.side_m = 0.0;

        let mut baseline = Field::new(&samples, 9);
        baseline.use_relief_reach(flat_relief.clone(), 9, 640.0);

        // River runs parallel to the road at x = 24 m (half_width = 8 m).
        // At x = 42 m (18 m from river centerline, 42 m from road), place water_y
        // 0.8 m below the natural valley shoulder so it would otherwise form an
        // isolated green levee outside half_width + bank_blend_m (14.8 m).
        let low_x = 42.0_f32;
        let low_z = 0.0_f32;
        let baseline_low = baseline.height(low_x, low_z);
        let water_y = baseline_low - 0.8;

        let hill_x = 42.0_f32;
        let hill_z = 450.0_f32;
        let baseline_hill = baseline.height(hill_x, hill_z);
        assert!(
            baseline_hill >= water_y + 4.5,
            "test setup expects hillside >= water_y + 4.5 m ({baseline_hill:.2} vs {water_y:.2})"
        );

        let river = CourseRiver {
            id: "valley_canal".to_owned(),
            width_m: 16.0,
            depth_m: 3.4,
            points: vec![
                RiverPoint {
                    x: 24.0,
                    z: -80.0,
                    water_y,
                },
                RiverPoint {
                    x: 24.0,
                    z: 520.0,
                    water_y,
                },
            ],
        };

        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(flat_relief, 9, 640.0);
        // Set rivers before water_table_y (matching production course setup) to verify
        // river_bounds expands to cover the outer basin blend.
        field.set_rivers(vec![river]);
        field.set_water_table_y(Some(water_y));

        // Low valley shoulder 18 m outside river centerline is submerged cleanly below water_y.
        let submerged_h = field.height(low_x, low_z);
        let submerged_exact = field.height_exact(low_x, low_z);
        assert!(
            submerged_h < water_y - 1.0,
            "low valley shoulder must submerge below water_y ({submerged_h:.3} vs {water_y:.3})"
        );
        assert!(
            (submerged_h - submerged_exact).abs() < 1.0e-4,
            "height ({submerged_h:.3}) and height_exact ({submerged_exact:.3}) should agree"
        );

        // Channel centerline keeps its full authored depth.
        let center_y = field.height(24.0, low_z);
        let expected_bed = (water_y - 3.4).min(baseline.height(24.0, low_z));
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "river channel centre must preserve depth ({center_y:.3} vs {expected_bed:.3})"
        );

        // Higher hillside (>= water_y + 4.5 m) at the same 18 m lateral offset stays untouched.
        let hill_h = field.height(hill_x, hill_z);
        assert!(
            (hill_h - baseline_hill).abs() < 1.0e-4,
            "higher hillside must stay untouched ({hill_h:.3} vs {baseline_hill:.3})"
        );

        // Roadbed and dry shoulder (road_dist <= 8 m) remain untouched.
        for &(x, z) in &[(0.0_f32, 0.0_f32), (7.5, 0.0), (0.0, 450.0)] {
            let nat = baseline.height(x, z);
            let h = field.height(x, z);
            assert!(
                (h - nat).abs() < 1.0e-4,
                "road/shoulder at ({x}, {z}) must stay dry ({h:.3} vs {nat:.3})"
            );
        }
    }

    #[test]
    fn height_exact_matches_height_on_a_carved_river_near_the_road() {
        let river = CourseRiver {
            id: "stack".to_owned(),
            width_m: 16.0,
            depth_m: 2.5,
            points: vec![
                RiverPoint {
                    x: 40.0,
                    z: -80.0,
                    water_y: 70.0,
                },
                RiverPoint {
                    x: 40.0,
                    z: 80.0,
                    water_y: 70.0,
                },
            ],
        };
        let mut field = river_field(vec![river]);
        field.set_pads(vec![(48.0, 0.0, 10.0, 78.0)]);
        for &(x, z) in &[(40.0_f32, 0.0), (48.0, 0.0), (0.0, 0.0)] {
            let height = field.height(x, z);
            let exact = field.height_exact(x, z);
            assert!(
                (height - exact).abs() < 0.05,
                "height ({height:.3}) and height_exact ({exact:.3}) must agree at ({x}, {z})"
            );
        }
    }

    #[test]
    fn bridge_notch_still_carves_a_river_under_the_deck() {
        let river = CourseRiver {
            id: "under_bridge".to_owned(),
            width_m: 12.0,
            depth_m: 2.0,
            points: vec![
                RiverPoint {
                    x: -40.0,
                    z: 0.0,
                    water_y: 76.0,
                },
                RiverPoint {
                    x: 40.0,
                    z: 0.0,
                    water_y: 76.0,
                },
            ],
        };
        let mut field = river_field(vec![river]);
        let road_y = field.height(0.0, 0.0);
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: 0.0,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 8.0,
            half_width_m: 10.0,
            floor_y: road_y - 3.0,
            side_blend_m: 3.0,
        }]);
        let under = field.height(0.0, 0.0);
        assert!(
            under < road_y - 0.4,
            "bridge notch must still cut the river corridor under the deck ({under:.3} vs road {road_y:.3})"
        );
        let bank = field.height(0.0, 18.0);
        assert!(
            bank > under,
            "cut bank away from the deck must sit above the carved floor ({bank:.3} vs {under:.3})"
        );
    }
}
