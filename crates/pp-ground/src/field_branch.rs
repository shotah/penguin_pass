//! Branch-road terrain grading on [`Field`](crate::Field).

use pp_course::{Course, LandmarkSide};

use crate::Field;
use crate::branch::{
    BRANCH_SIDE_BLEND_M, BRANCH_TIP_FADE_HALF_M, BranchRoadPolyline,
    branch_road_polyline_with_ground,
};
use crate::relief;

/// Distance along a branch road over which main-road bed protection fades out, metres.
pub(crate) const BRANCH_JUNCTION_BLEND_M: f32 = 5.0;
/// Main carriageway distance inside which a branch road never lifts terrain upward, metres.
pub(crate) const BRANCH_MAIN_ROAD_PROTECT_START_M: f32 = 6.0;
/// Main carriageway distance beyond which full upward branch grading applies, metres.
pub(crate) const BRANCH_MAIN_ROAD_PROTECT_END_M: f32 = 9.5;

impl Field {
    /// Grade fake connecting side-roads (`course.branch_roads()`) into the terrain.
    ///
    /// Computes deterministic 3D polylines whose final 35% smoothly blends into
    /// this field's uncarved ground height, so [`Self::branch_roads`] exposes the
    /// exact centerline geometry used by [`Self::height`].
    pub fn set_branch_roads(&mut self, course: &Course) {
        self.branch_roads = course
            .branch_roads()
            .iter()
            .map(|branch| {
                branch_road_polyline_with_ground(course, branch, |x, z| {
                    self.height_before_branch_roads(x, z)
                })
            })
            .collect();
    }

    /// Deterministic 3D polylines for the fake connecting branch roads loaded on this field.
    #[must_use]
    pub fn branch_roads(&self) -> &[BranchRoadPolyline] {
        &self.branch_roads
    }

    pub(crate) fn refresh_branch_road_elevations(&mut self) {
        if self.branch_roads.is_empty() {
            return;
        }
        let mut updated = std::mem::take(&mut self.branch_roads);
        for branch in &mut updated {
            branch.apply_ground_tail_blend(|x, z| self.height_before_branch_roads(x, z));
        }
        self.branch_roads = updated;
    }
    /// Horizontal distance from `(x, z)` to the nearest fake connecting branch
    /// road centerline, in metres.
    ///
    /// Returns [`f32::INFINITY`] when no branch roads are configured on this field.
    #[must_use]
    pub fn branch_road_distance(&self, x: f32, z: f32) -> f32 {
        if self.branch_roads.is_empty() {
            return f32::INFINITY;
        }
        let mut best = f32::INFINITY;
        for branch in &self.branch_roads {
            if best.is_finite() {
                let [min_x, max_x, min_z, max_z] = branch.bounds;
                let dx = if x < min_x {
                    min_x - x
                } else if x > max_x {
                    x - max_x
                } else {
                    0.0
                };
                let dz = if z < min_z {
                    min_z - z
                } else if z > max_z {
                    z - max_z
                } else {
                    0.0
                };
                if dx * dx + dz * dz >= best * best {
                    continue;
                }
            }
            best = best.min(branch.distance_to_centerline(x, z));
        }
        best
    }

    /// Returns `true` when distance `s_m` along `course` on `side` is clear of
    /// every branch road junction mouth (so roadside guardrails, walls, fences,
    /// and posts can open cleanly across connecting roads).
    #[must_use]
    pub fn branch_road_clear_at_s(&self, course: &Course, s_m: f64, side: LandmarkSide) -> bool {
        if self.branch_roads.is_empty() {
            return true;
        }
        let length = course.length_m();
        let closed = course.is_closed();
        !self
            .branch_roads
            .iter()
            .any(|branch| branch.blocks_junction_at(s_m, side, length, closed))
    }

    pub(crate) fn with_branch_roads(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.branch_roads.is_empty() {
            return height;
        }
        let mut sum_w = 0.0_f32;
        let mut sum_wy = 0.0_f32;
        let mut max_w = 0.0_f32;
        let mut cached_road_dist: Option<f32> = None;
        for branch in &self.branch_roads {
            let [min_x, max_x, min_z, max_z] = branch.bounds;
            if x < min_x || x > max_x || z < min_z || z > max_z {
                continue;
            }
            let Some(proj) = branch.closest_point(x, z) else {
                continue;
            };
            if proj.s_m <= 0.0 {
                continue;
            }
            let half_w = branch.branch.width_m * 0.5;
            let outer_w = half_w + BRANCH_SIDE_BLEND_M;
            if proj.lateral_distance_m >= outer_w {
                continue;
            }
            let tip_end = branch.branch.length_m + BRANCH_TIP_FADE_HALF_M;
            if proj.s_extended_m >= tip_end {
                continue;
            }
            let lateral_w = 1.0 - relief::smoothstep(half_w, outer_w, proj.lateral_distance_m);
            let tip_start =
                (branch.branch.length_m - BRANCH_TIP_FADE_HALF_M).max(BRANCH_JUNCTION_BLEND_M);
            let tip_w = 1.0 - relief::smoothstep(tip_start, tip_end, proj.s_extended_m);
            let junction_w = relief::smoothstep(0.0, BRANCH_JUNCTION_BLEND_M, proj.s_m);
            let mut w = lateral_w * tip_w * junction_w;
            if w <= 0.0 {
                continue;
            }
            let target_y = proj.road_y - relief::ROAD_BED_CLEARANCE_M;
            // Keep the main road deck and junction mouth free of upward ridge bumps.
            if target_y > height {
                let road_dist =
                    *cached_road_dist.get_or_insert_with(|| self.road_segment_distance(x, z));
                let away_from_main = relief::smoothstep(
                    BRANCH_MAIN_ROAD_PROTECT_START_M,
                    BRANCH_MAIN_ROAD_PROTECT_END_M,
                    road_dist,
                );
                w *= away_from_main;
                if w <= 0.0 {
                    continue;
                }
            }
            sum_w += w;
            sum_wy += w * target_y;
            max_w = max_w.max(w);
        }
        if sum_w <= 1.0e-6 {
            return height;
        }
        let target = sum_wy / sum_w;
        height + (target - height) * max_w.clamp(0.0, 1.0)
    }
}
