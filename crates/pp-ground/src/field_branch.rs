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
                let away_from_main = crate::protect::branch_main_road_protect(road_dist);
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

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::{Course, CourseRiver, LandmarkSide, RiverPoint};
    use pp_theme::Theme;

    use crate::field_test_support::branch_test_field;

    #[test]
    fn branch_road_grades_bed_protects_junction_and_fades_smoothly() {
        use std::str::FromStr;

        // Open straight road along +X with a steep right-side hillside (`cut_side = "right"`),
        // plus a fake connecting spur climbing into that hillside at 65° to the right.
        let doc = r#"{
            "name": "Branch Road Grade Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 600.0}],
            "grade": [{"type": "hold", "length_m": 600.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "hill", "start_m": 0.0, "end_m": 600.0, "cut_side": "right"}
            ],
            "branch_roads": [
                {
                    "at_m": 250.0,
                    "side": "right",
                    "angle_deg": 65.0,
                    "length_m": 70.0,
                    "width_m": 5.8,
                    "grade_pct": 5.0,
                    "closed_gate": true,
                    "label": "Col du Lac"
                }
            ]
        }"#;
        let course = Course::from_str(doc).expect("branch course");
        let plain = branch_test_field(&course);
        let mut graded = branch_test_field(&course);
        graded.set_branch_roads(&course);

        // Plain field without branch roads reports INFINITY distance and clear junctions.
        assert!(plain.branch_road_distance(250.0, 20.0).is_infinite());
        assert!(plain.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Right));

        assert_eq!(graded.branch_roads().len(), 1);
        let spur = &graded.branch_roads()[0];
        let p0 = course.position_at(250.0);
        let s0 = spur.sample_at(0.0);
        for (axis, (&got, &want)) in s0.position.iter().zip(&p0).enumerate() {
            assert!(
                (got - want).abs() < 1.0e-4,
                "spur start axis {axis}: {got} vs main {want}"
            );
        }

        // Subtle organic curve: heading bends gently (~9°–14°) rather than a stiff ruler line.
        let s_end = spur.sample_at(spur.branch.length_m);
        let h0 = s0.tangent[2].atan2(s0.tangent[0]);
        let h1 = s_end.tangent[2].atan2(s_end.tangent[0]);
        let bend_deg = (h1 - h0).abs().to_degrees();
        assert!(
            (8.0..=15.0).contains(&bend_deg),
            "expected gentle 8..=15 deg organic bend, got {bend_deg:.2} deg"
        );

        // Along the first 65% of the spur (outside the main carriageway), the centerline
        // follows nominal grade and terrain grades cleanly to `y_spur - ROAD_BED_CLEARANCE_M`
        // across the entire spur ribbon half-width.
        let half_w = spur.branch.width_m * 0.5;
        for &s in &[12.0_f32, 22.0, 32.0, 42.0] {
            let sample = spur.sample_at(s);
            let expect_y = p0[1] + s * 0.05;
            assert!(
                (sample.position[1] - expect_y).abs() < 1.0e-3,
                "s={s}: nominal elevation {} vs {expect_y}",
                sample.position[1]
            );
            let expect_bed = sample.position[1] - relief::ROAD_BED_CLEARANCE_M;
            for &lat in &[-half_w * 0.85, 0.0, half_w * 0.85] {
                let x = sample.position[0] + sample.right_xz[0] * lat;
                let z = sample.position[2] + sample.right_xz[1] * lat;
                let h = graded.height(x, z);
                assert!(
                    (h - expect_bed).abs() < 0.02,
                    "s={s} lat={lat:.2}: bed {h:.3} != expected {expect_bed:.3}"
                );
            }
        }

        // Main road junction mouth stays 100% flush with zero ridge bump above main asphalt,
        // and the opposite side of the main road is untouched.
        let main_asphalt_y = p0[1] + 0.08;
        assert!(
            (graded.height(p0[0], p0[2]) - plain.height(p0[0], p0[2])).abs() < 1.0e-4,
            "main centerline at s=0 must stay unchanged"
        );
        for ds in -6..=10 {
            let mx = p0[0] + ds as f32;
            for &lat in &[-3.2_f32, -1.5, 0.0, 1.5, 3.2] {
                let h = graded.height(mx, lat);
                assert!(
                    h <= main_asphalt_y - 0.05,
                    "main asphalt bump at ({mx:.1}, {lat:.1}): ground {h:.3} vs asphalt {main_asphalt_y:.3}"
                );
            }
        }
        // Opposite side of the main road (`z = -10.0`) must be completely untouched.
        assert!(
            (graded.height(p0[0], -10.0) - plain.height(p0[0], -10.0)).abs() < 1.0e-4,
            "opposite shoulder must stay untouched"
        );

        // Lateral fade back to natural terrain across `[width/2, width/2 + 8.5 m]`.
        let mid = spur.sample_at(28.0);
        let far_lat = half_w + crate::BRANCH_SIDE_BLEND_M + 0.5;
        for &sign in &[-1.0_f32, 1.0] {
            let fx = mid.position[0] + mid.right_xz[0] * sign * far_lat;
            let fz = mid.position[2] + mid.right_xz[1] * sign * far_lat;
            assert!(
                (graded.height(fx, fz) - plain.height(fx, fz)).abs() < 1.0e-4,
                "beyond width/2 + 8.5 m must match natural terrain"
            );
        }
        // Mid-bank point sits strictly between graded bed and natural terrain when they differ.
        let bank_lat = half_w + crate::BRANCH_SIDE_BLEND_M * 0.5;
        let bx = mid.position[0] + mid.right_xz[0] * bank_lat;
        let bz = mid.position[2] + mid.right_xz[1] * bank_lat;
        let bank_nat = plain.height(bx, bz);
        let bank_bed = mid.position[1] - relief::ROAD_BED_CLEARANCE_M;
        let bank_h = graded.height(bx, bz);
        if (bank_nat - bank_bed).abs() > 0.5 {
            let lo = bank_nat.min(bank_bed);
            let hi = bank_nat.max(bank_bed);
            assert!(
                bank_h > lo + 0.05 && bank_h < hi - 0.05,
                "mid-bank {bank_h:.3} should blend smoothly between {lo:.3} and {hi:.3}"
            );
        }

        // Far tip fades smoothly back to natural terrain past `length_m + 6.0 m`.
        let end_dir_len = s_end.tangent[0].hypot(s_end.tangent[2]).max(1.0e-5);
        let etx = s_end.tangent[0] / end_dir_len;
        let etz = s_end.tangent[2] / end_dir_len;
        let past_x = s_end.position[0] + etx * (crate::BRANCH_TIP_FADE_HALF_M + 1.0);
        let past_z = s_end.position[2] + etz * (crate::BRANCH_TIP_FADE_HALF_M + 1.0);
        assert!(
            (graded.height(past_x, past_z) - plain.height(past_x, past_z)).abs() < 1.0e-4,
            "past length_m + 6.0 m must match natural terrain"
        );

        // Accurate branch_road_distance(x, z) for scatter clearance.
        assert!(
            graded.branch_road_distance(mid.position[0], mid.position[2]) < 1.0e-3,
            "centerline distance should be ~0"
        );
        let off_x = mid.position[0] + mid.right_xz[0] * 6.0;
        let off_z = mid.position[2] + mid.right_xz[1] * 6.0;
        let off_dist = graded.branch_road_distance(off_x, off_z);
        assert!(
            (off_dist - 6.0).abs() < 0.15,
            "expected ~6.0 m perpendicular distance, got {off_dist:.3}"
        );
        let tip10_x = s_end.position[0] + etx * 10.0;
        let tip10_z = s_end.position[2] + etz * 10.0;
        let tip10_dist = graded.branch_road_distance(tip10_x, tip10_z);
        assert!(
            (tip10_dist - 10.0).abs() < 0.15,
            "expected ~10.0 m past-tip distance, got {tip10_dist:.3}"
        );

        // Junction mouth furniture gap helper.
        assert!(!graded.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Right));
        assert!(graded.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Left));
        assert!(graded.branch_road_clear_at_s(&course, 220.0, LandmarkSide::Right));
        assert!(graded.branch_road_clear_at_s(&course, 280.0, LandmarkSide::Right));
    }

    #[test]
    fn branch_road_reversed_course_produces_exact_same_3d_world_geometry() {
        use std::str::FromStr;

        // Closed stadium loop with two branch roads (an acute Right fork and a 90° Left spur).
        let doc = r#"{
            "name": "Branch Reverse Loop",
            "closed": true,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": 120.0, "angle_rad": 3.141592653589793},
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": 120.0, "angle_rad": 3.141592653589793}
            ],
            "grade": [{"type": "hold", "length_m": 1553.9822368615505, "grade_pct": 0.0}],
            "branch_roads": [
                {
                    "at_m": 180.0,
                    "side": "right",
                    "angle_deg": 60.0,
                    "length_m": 80.0,
                    "width_m": 6.0,
                    "grade_pct": 4.0,
                    "closed_gate": true,
                    "label": "Pass Fork"
                },
                {
                    "at_m": 920.0,
                    "side": "left",
                    "angle_deg": 90.0,
                    "length_m": 65.0,
                    "width_m": 5.4,
                    "surface": "gravel",
                    "grade_pct": -5.0,
                    "label": "Valley Lane"
                }
            ]
        }"#;
        let fwd = Course::from_str(doc).expect("forward loop");
        let rev = fwd.reversed();
        assert_eq!(fwd.branch_roads().len(), 2);
        assert_eq!(rev.branch_roads().len(), 2);

        // Pure polylines must match bit-close in 3D world space for every branch.
        for fwd_branch in fwd.branch_roads() {
            let rev_branch = rev
                .branch_roads()
                .iter()
                .find(|b| b.label == fwd_branch.label)
                .expect("matching reversed branch");
            let poly_fwd = crate::branch_road_polyline(&fwd, fwd_branch);
            let poly_rev = crate::branch_road_polyline(&rev, rev_branch);
            assert_eq!(poly_fwd.samples.len(), poly_rev.samples.len());
            for (sf, sr) in poly_fwd.samples.iter().zip(&poly_rev.samples) {
                for axis in 0..3 {
                    assert!(
                        (sf.position[axis] - sr.position[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} pos[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.position[axis],
                        sr.position[axis]
                    );
                    assert!(
                        (sf.tangent[axis] - sr.tangent[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} tan[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.tangent[axis],
                        sr.tangent[axis]
                    );
                }
                for axis in 0..2 {
                    assert!(
                        (sf.right_xz[axis] - sr.right_xz[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} right[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.right_xz[axis],
                        sr.right_xz[axis]
                    );
                }
            }
        }

        // Field-graded polylines (including the terrain-blended final 35%) and queries
        // must also match in world space when built from the same world centerline.
        let mut raw_world = Vec::new();
        let n = 800_usize;
        for i in 0..=n {
            let d = fwd.length_m() * (i as f64 / n as f64);
            let p = fwd.position_at(d);
            raw_world.push([p[0], p[1] + 0.08, p[2]]);
        }
        let mut field_fwd = Field::new(&raw_world, 7);
        field_fwd.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field_fwd.set_branch_roads(&fwd);

        let mut field_rev = Field::new(&raw_world, 7);
        field_rev.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field_rev.set_branch_roads(&rev);

        for poly_fwd in field_fwd.branch_roads() {
            let poly_rev = field_rev
                .branch_roads()
                .iter()
                .find(|b| b.branch.label == poly_fwd.branch.label)
                .expect("matching field branch");
            for (sf, sr) in poly_fwd.samples.iter().zip(&poly_rev.samples) {
                for axis in 0..3 {
                    assert!(
                        (sf.position[axis] - sr.position[axis]).abs() < 1.0e-3,
                        "field {:?} s={:.1} pos[{axis}]: fwd {} vs rev {}",
                        poly_fwd.branch.label,
                        sf.s_m,
                        sf.position[axis],
                        sr.position[axis]
                    );
                }
                let hf = field_fwd.height(sf.position[0], sf.position[2]);
                let hr = field_rev.height(sf.position[0], sf.position[2]);
                assert!(
                    (hf - hr).abs() < 1.0e-3,
                    "field height mismatch along {:?} at s={:.1}: {hf:.4} vs {hr:.4}",
                    poly_fwd.branch.label,
                    sf.s_m
                );
                let df = field_fwd.branch_road_distance(sf.position[0] + 4.0, sf.position[2] - 3.0);
                let dr = field_rev.branch_road_distance(sf.position[0] + 4.0, sf.position[2] - 3.0);
                assert!(
                    (df - dr).abs() < 1.0e-3,
                    "branch_road_distance mismatch: {df:.4} vs {dr:.4}"
                );
            }
        }

        // Furniture clearance helper agrees between forward and reversed travel order.
        let lap = fwd.length_m();
        for &anchor in &[180.0_f64, 920.0] {
            for offset in -25..=25 {
                let s_fwd = (anchor + offset as f64).rem_euclid(lap);
                let s_rev = (lap - s_fwd).rem_euclid(lap);
                for side in [LandmarkSide::Left, LandmarkSide::Right] {
                    assert_eq!(
                        field_fwd.branch_road_clear_at_s(&fwd, s_fwd, side),
                        field_rev.branch_road_clear_at_s(&rev, s_rev, side.flipped()),
                        "clear_at_s mismatch at fwd s={s_fwd:.1} side={side:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn branch_road_tail_blends_into_natural_ground_and_refreshes_after_relief() {
        use std::str::FromStr;

        let doc = r#"{
            "name": "Branch Tail Blend Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 400.0}],
            "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "valley_wall", "start_m": 0.0, "end_m": 400.0, "cut_side": "right"}
            ],
            "branch_roads": [
                {
                    "at_m": 200.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 80.0,
                    "width_m": 5.8,
                    "grade_pct": 0.0
                }
            ]
        }"#;
        let course = Course::from_str(doc).expect("tail blend course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        // Calling set_branch_roads BEFORE use_relief must match calling it AFTER use_relief.
        let mut before = Field::new(&raw, 7);
        before.set_course_zones(&course);
        before.set_branch_roads(&course);
        before.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut after = Field::new(&raw, 7);
        after.set_course_zones(&course);
        after.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        after.set_branch_roads(&course);

        let pb = &before.branch_roads()[0];
        let pa = &after.branch_roads()[0];
        assert_eq!(pb.samples.len(), pa.samples.len());
        for (sb, sa) in pb.samples.iter().zip(&pa.samples) {
            assert!(
                (sb.position[1] - sa.position[1]).abs() < 1.0e-3,
                "order sensitivity at s={:.1}: before {} vs after {}",
                sb.s_m,
                sb.position[1],
                sa.position[1]
            );
        }

        // At s = length_m, the blended tail has moved away from the flat nominal 0 m grade
        // toward the rising natural right-side hillside rather than leaving a sheer cliff.
        let end = pa.sample_at(pa.branch.length_m);
        let nominal_end_y = end.nominal_y;
        assert!(
            end.position[1] > nominal_end_y + 1.0,
            "expected tail elevation ({:.2}) to rise toward right hillside above nominal ({nominal_end_y:.2})",
            end.position[1]
        );
    }

    #[test]
    fn branch_road_across_a_river_bank_protects_the_main_road_and_grades_the_carve() {
        use std::str::FromStr;

        let doc = r#"{
            "name": "Branch River Bank",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 500.0}],
            "grade": [{"type": "hold", "length_m": 500.0, "grade_pct": 0.0}],
            "branch_roads": [
                {
                    "at_m": 250.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 70.0,
                    "width_m": 5.8,
                    "grade_pct": 0.0
                }
            ]
        }"#;
        let course = Course::from_str(doc).expect("branch river course");
        let mut carved = branch_test_field(&course);
        let bank_nat = carved.height(250.0, 42.0);
        let river = CourseRiver {
            id: "bank".to_owned(),
            width_m: 16.0,
            depth_m: 3.0,
            valley_width_m: 0.0,
            points: vec![
                RiverPoint {
                    x: 80.0,
                    z: 42.0,
                    water_y: bank_nat - 0.8,
                },
                RiverPoint {
                    x: 420.0,
                    z: 42.0,
                    water_y: bank_nat - 0.8,
                },
            ],
        };
        carved.set_rivers(vec![river]);

        let main_before_branch = carved.height(250.0, 0.0);
        let channel_off_branch = carved.height(180.0, 42.0);
        let bank_carved = carved.height_before_branch_roads(250.0, 42.0);
        assert!(
            channel_off_branch < bank_nat - 1.5,
            "river must carve the bank away from the branch ({channel_off_branch:.3} vs natural {bank_nat:.3})"
        );
        assert!(
            bank_carved < bank_nat - 0.8,
            "branch centreline must meet carved ground before grading ({bank_carved:.3} vs natural {bank_nat:.3})"
        );

        carved.set_branch_roads(&course);
        assert_eq!(carved.branch_roads().len(), 1);
        let spur = &carved.branch_roads()[0];
        let main_after = carved.height(250.0, 0.0);
        assert!(
            (main_after - main_before_branch).abs() < 0.05,
            "main road must stay protected ({main_after:.3} vs {main_before_branch:.3})"
        );
        let p0 = course.position_at(250.0);
        let main_asphalt_y = p0[1] + 0.08;
        assert!(
            main_after <= main_asphalt_y - 0.05,
            "main asphalt must stay above the bed ({main_after:.3} vs asphalt {main_asphalt_y:.3})"
        );

        let half_w = spur.branch.width_m * 0.5;
        let bank_sample = spur.sample_at(42.0);
        let expect_bed = bank_sample.position[1] - relief::ROAD_BED_CLEARANCE_M;
        for &lat in &[-half_w * 0.85, 0.0, half_w * 0.85] {
            let x = bank_sample.position[0] + bank_sample.right_xz[0] * lat;
            let z = bank_sample.position[2] + bank_sample.right_xz[1] * lat;
            let h = carved.height(x, z);
            assert!(
                (h - expect_bed).abs() < 0.08,
                "branch bed across the carved bank at lat={lat:.2} should grade to {expect_bed:.3}, got {h:.3}"
            );
        }
        assert!(
            expect_bed > bank_carved + 0.4,
            "graded branch bed must sit above the carved bank ({expect_bed:.3} vs {bank_carved:.3})"
        );

        let tail = spur.sample_at(spur.branch.length_m);
        let tail_ground = carved.height_before_branch_roads(tail.position[0], tail.position[2]);
        assert!(
            (tail.position[1] - (tail_ground + relief::ROAD_BED_CLEARANCE_M)).abs() < 1.2,
            "branch tail must blend into carved ground ({:.3} vs ground {tail_ground:.3})",
            tail.position[1]
        );
        assert!(
            carved.height(180.0, 42.0) < bank_nat - 1.5,
            "open river channel must stay carved after branch grading"
        );
    }
}
