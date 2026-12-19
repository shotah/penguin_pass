//! Deterministic 3D geometry for fake connecting side-roads (`branch_roads`).
//!
//! Both [`crate::Field`] terrain grading and `pp-godot` spur-ribbon / barrier
//! placement share [`BranchRoadPolyline`] so the rendered spur asphalt, closed
//! gates, signs, and graded roadbed agree to sub-millimetre precision with zero
//! duplicated math.

use pp_course::{BranchRoad, Course, LandmarkSide};
use pp_view::relief;

/// Target spacing between consecutive polyline samples along a spur, metres.
const SAMPLE_STEP_M: f32 = 2.0;
/// Fraction of spur length that holds the exact authored longitudinal grade.
const NOMINAL_GRADE_FRAC: f32 = 0.65;
/// Maximum organic heading bend swept over a spur's length, degrees.
const MAX_ORGANIC_BEND_DEG: f32 = 13.0;
/// Maximum extra longitudinal slope allowed while blending the final 35% into natural ground.
const MAX_TAIL_BLEND_GRADE: f32 = 0.45;

/// Width of the smooth bank blend outside each branch road edge, metres.
pub const BRANCH_SIDE_BLEND_M: f32 = 8.5;
/// Half-span of the smooth far-tip fade `[length_m - 6, length_m + 6]`, metres.
pub const BRANCH_TIP_FADE_HALF_M: f32 = 6.0;

/// One sample along a fake connecting branch road centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BranchRoadSample {
    /// Distance along the spur from the main road junction, in metres (`0.0..=length_m`).
    pub s_m: f32,
    /// World-space 3D centerline position `[x, y, z]` in metres (right-handed Y-up).
    pub position: [f32; 3],
    /// Unit 3D forward tangent `[tx, ty, tz]` pointing away from the main road.
    pub tangent: [f32; 3],
    /// Unit horizontal right vector `[rx, rz]` (`tangent_xz × up = [-tz, tx]`).
    pub right_xz: [f32; 2],
    /// Unblended nominal elevation `p0.y + s * grade_pct / 100`, in metres.
    pub nominal_y: f32,
}

/// Result of projecting a horizontal world point `(x, z)` onto a [`BranchRoadPolyline`].
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BranchRoadProjection {
    /// Distance along the spur from the main junction, clamped to `0.0..=length_m`.
    pub s_m: f32,
    /// Effective distance along the spur extending past the far tip (`> length_m` ahead of end).
    pub s_extended_m: f32,
    /// Horizontal distance from `(x, z)` to the closest point on the polyline, metres.
    pub lateral_distance_m: f32,
    /// Interpolated road elevation `y` at the closest point, metres.
    pub road_y: f32,
}

/// Deterministic 3D centerline polyline and metadata for one fake connecting road.
#[derive(Clone, Debug, PartialEq)]
pub struct BranchRoadPolyline {
    /// Authored [`BranchRoad`] specification (with sanitized finite geometry fields).
    pub branch: BranchRoad,
    /// Ordered centerline samples from `s_m = 0.0` (main road) to `s_m = branch.length_m`.
    pub samples: Vec<BranchRoadSample>,
    /// Precomputed horizontal AABB `[min_x, max_x, min_z, max_z]` padded by the grading reach.
    pub bounds: [f32; 4],
}

impl BranchRoadPolyline {
    /// Interpolate a [`BranchRoadSample`] at distance `s_m` along the spur
    /// (clamped to `0.0..=length_m`).
    #[must_use]
    pub fn sample_at(&self, s_m: f32) -> BranchRoadSample {
        debug_assert!(!self.samples.is_empty());
        let first = self.samples[0];
        if self.samples.len() == 1 || !s_m.is_finite() || s_m <= first.s_m {
            return first;
        }
        let last = *self.samples.last().unwrap_or(&first);
        if s_m >= last.s_m {
            return last;
        }
        let idx = self
            .samples
            .partition_point(|sample| sample.s_m < s_m)
            .saturating_sub(1)
            .min(self.samples.len() - 2);
        let a = self.samples[idx];
        let b = self.samples[idx + 1];
        let span = (b.s_m - a.s_m).max(1.0e-6);
        let t = ((s_m - a.s_m) / span).clamp(0.0, 1.0);
        let position = [
            a.position[0] + (b.position[0] - a.position[0]) * t,
            a.position[1] + (b.position[1] - a.position[1]) * t,
            a.position[2] + (b.position[2] - a.position[2]) * t,
        ];
        let mut tx = a.tangent[0] + (b.tangent[0] - a.tangent[0]) * t;
        let mut ty = a.tangent[1] + (b.tangent[1] - a.tangent[1]) * t;
        let mut tz = a.tangent[2] + (b.tangent[2] - a.tangent[2]) * t;
        let t_len = (tx * tx + ty * ty + tz * tz).sqrt();
        if t_len > 1.0e-6 {
            tx /= t_len;
            ty /= t_len;
            tz /= t_len;
        } else {
            [tx, ty, tz] = a.tangent;
        }
        let (hx, hz) = normalize_xz(tx, tz, (a.right_xz[1], -a.right_xz[0]));
        BranchRoadSample {
            s_m: a.s_m + (b.s_m - a.s_m) * t,
            position,
            tangent: [tx, ty, tz],
            right_xz: [-hz, hx],
            nominal_y: a.nominal_y + (b.nominal_y - a.nominal_y) * t,
        }
    }

    /// Project a horizontal world point `(x, z)` onto the closest polyline segment.
    #[must_use]
    pub fn closest_point(&self, x: f32, z: f32) -> Option<BranchRoadProjection> {
        if self.samples.len() < 2 {
            return None;
        }
        let mut best_seg = 0_usize;
        let mut best_t = 0.0_f32;
        let mut best_d2 = f32::INFINITY;
        for seg in 0..(self.samples.len() - 1) {
            let a = self.samples[seg].position;
            let b = self.samples[seg + 1].position;
            let ab_x = b[0] - a[0];
            let ab_z = b[2] - a[2];
            let ab_len2 = ab_x * ab_x + ab_z * ab_z;
            let ap_x = x - a[0];
            let ap_z = z - a[2];
            let t = if ab_len2 > 1.0e-10 {
                ((ap_x * ab_x + ap_z * ab_z) / ab_len2).clamp(0.0, 1.0)
            } else {
                0.0
            };
            let cx = a[0] + ab_x * t;
            let cz = a[2] + ab_z * t;
            let dx = x - cx;
            let dz = z - cz;
            let d2 = dx * dx + dz * dz;
            if d2 < best_d2 {
                best_d2 = d2;
                best_seg = seg;
                best_t = t;
            }
        }
        let a = self.samples[best_seg];
        let b = self.samples[best_seg + 1];
        let s_m = a.s_m + (b.s_m - a.s_m) * best_t;
        let road_y = a.position[1] + (b.position[1] - a.position[1]) * best_t;
        let s_extended_m = if best_seg + 1 == self.samples.len() - 1 && best_t >= 1.0 - 1.0e-5 {
            let end = self.samples[self.samples.len() - 1];
            let (etx, etz) = normalize_xz(end.tangent[0], end.tangent[2], (0.0, -1.0));
            let ahead = (x - end.position[0]) * etx + (z - end.position[2]) * etz;
            if ahead > 0.0 {
                self.branch.length_m + ahead
            } else {
                s_m
            }
        } else {
            s_m
        };
        Some(BranchRoadProjection {
            s_m,
            s_extended_m,
            lateral_distance_m: best_d2.sqrt(),
            road_y,
        })
    }

    /// Horizontal distance from `(x, z)` to the closest point on the spur centerline, metres.
    #[must_use]
    pub fn distance_to_centerline(&self, x: f32, z: f32) -> f32 {
        self.closest_point(x, z)
            .map_or(f32::INFINITY, |proj| proj.lateral_distance_m)
    }

    /// Whether main-road distance `s_m` on `side` falls inside this spur's junction mouth.
    #[must_use]
    pub(crate) fn blocks_junction_at(
        &self,
        s_m: f64,
        side: LandmarkSide,
        course_length_m: f64,
        closed: bool,
    ) -> bool {
        if !s_m.is_finite() || course_length_m <= 0.0 {
            return false;
        }
        if side != LandmarkSide::Span && self.branch.side != side {
            return false;
        }
        let s_wrapped = if closed {
            s_m.rem_euclid(course_length_m)
        } else {
            s_m.clamp(0.0, course_length_m)
        };
        let ds = signed_along_delta(self.branch.at_m, s_wrapped, course_length_m, closed);
        let angle_rad = f64::from(self.branch.angle_deg).to_radians();
        let sin_a = angle_rad.sin().abs().max(0.25);
        let cos_a = angle_rad.cos();
        // Account for where the angled spur crosses the roadside furniture line (~4.5 m off centerline)
        // plus a flared apron margin around the mouth.
        let shoulder_offset_m = 4.5_f64;
        let shift = shoulder_offset_m * (cos_a / sin_a);
        let half_mouth = (f64::from(self.branch.width_m) * 0.5) / sin_a + 3.5;
        let min_ds = (shift - half_mouth).min(-half_mouth);
        let max_ds = (shift + half_mouth).max(half_mouth);
        ds >= min_ds && ds <= max_ds
    }

    /// Re-blend the final 35% of sample elevations toward `ground_y(x, z) + ROAD_BED_CLEARANCE_M`
    /// and update sample 3D tangents to match.
    pub(crate) fn apply_ground_tail_blend(&mut self, mut ground_y: impl FnMut(f32, f32) -> f32) {
        let len = self.branch.length_m.max(1.0);
        let max_delta = (1.0 - NOMINAL_GRADE_FRAC) * len * MAX_TAIL_BLEND_GRADE;
        for sample in &mut self.samples {
            let u = (sample.s_m / len).clamp(0.0, 1.0);
            if u <= NOMINAL_GRADE_FRAC {
                sample.position[1] = sample.nominal_y;
            } else {
                let nat_y = ground_y(sample.position[0], sample.position[2]);
                let target_road_y = nat_y + relief::ROAD_BED_CLEARANCE_M;
                let clamped = sample.nominal_y
                    + (target_road_y - sample.nominal_y).clamp(-max_delta, max_delta);
                let blend = relief::smoothstep(NOMINAL_GRADE_FRAC, 1.0, u);
                sample.position[1] = sample.nominal_y + (clamped - sample.nominal_y) * blend;
            }
        }
        recompute_3d_tangents(&mut self.samples);
    }
}

/// Compute the deterministic 3D centerline polyline for a fake connecting [`BranchRoad`].
///
/// Uses the pure authored longitudinal grade (`p0.y + s * grade_pct / 100`) along
/// the full spur length. For terrain-blended elevations across the final 35% of
/// the spur, use [`branch_road_polyline_with_ground`] or [`crate::Field::branch_roads`].
///
/// The horizontal world-space curve is invariant under [`Course::reversed`].
#[must_use]
pub fn branch_road_polyline(course: &Course, branch: &BranchRoad) -> BranchRoadPolyline {
    build_polyline(course, branch, None::<fn(f32, f32) -> f32>)
}

/// Compute the deterministic 3D centerline polyline for a fake connecting [`BranchRoad`],
/// blending the final 35% of its elevation smoothly toward `ground_y(x, z) + ROAD_BED_CLEARANCE_M`
/// so the far end never forms an artificial floating ramp or cliff wall.
///
/// The horizontal world-space curve is invariant under [`Course::reversed`].
#[must_use]
pub fn branch_road_polyline_with_ground(
    course: &Course,
    branch: &BranchRoad,
    ground_y: impl FnMut(f32, f32) -> f32,
) -> BranchRoadPolyline {
    build_polyline(course, branch, Some(ground_y))
}

fn build_polyline(
    course: &Course,
    branch: &BranchRoad,
    ground_y: Option<impl FnMut(f32, f32) -> f32>,
) -> BranchRoadPolyline {
    let length_m = if branch.length_m.is_finite() {
        branch.length_m.max(1.0)
    } else {
        15.0
    };
    let width_m = if branch.width_m.is_finite() {
        branch.width_m.max(1.0)
    } else {
        5.8
    };
    let angle_deg = if branch.angle_deg.is_finite() {
        branch.angle_deg
    } else {
        65.0
    };
    let grade_pct = if branch.grade_pct.is_finite() {
        branch.grade_pct
    } else {
        0.0
    };
    let grade = grade_pct / 100.0;

    let p0 = course.position_at(branch.at_m);
    let main_tan = course.tangent_at(branch.at_m);
    let (tx, tz) = normalize_xz(main_tan[0], main_tan[2], (0.0, -1.0));
    // Right-handed Y-up: forward × up = (-tz, 0, tx).
    let rx = -tz;
    let rz = tx;

    let side_sign = match branch.side {
        LandmarkSide::Left => -1.0_f32,
        LandmarkSide::Right | LandmarkSide::Vista | LandmarkSide::Span => 1.0_f32,
    };
    let side_world_x = rx * side_sign;
    let side_world_z = rz * side_sign;

    let angle_rad = angle_deg.to_radians();
    let (cos_a, sin_a) = (angle_rad.cos(), angle_rad.sin());
    let (d0x, d0z) = normalize_xz(
        tx * cos_a + side_world_x * sin_a,
        tz * cos_a + side_world_z * sin_a,
        (side_world_x, side_world_z),
    );
    // World-space right vector of the initial spur heading (invariant under Course::reversed).
    let r0x = -d0z;
    let r0z = d0x;

    // Gentle organic clothoid bend (~10°–13°) curving softly away from the main road
    // for acute/obtuse forks and using a continuous world-space wave near 90° T-junctions.
    // Every input (`p0`, `d0`, `r0`, `side_world`) is invariant under `Course::reversed()`.
    let away = r0x * side_world_x + r0z * side_world_z;
    let wave = (p0[0] * 0.0173 + p0[2] * 0.0231).sin();
    let bend_bias = if away.abs() > 0.15 {
        away.signum() * (0.78 + 0.22 * wave.abs())
    } else {
        let u = away / 0.15;
        let smooth_away = u * (0.78 + 0.22 * wave.abs());
        let fallback = wave * (1.0 - u * u);
        (smooth_away + fallback).clamp(-1.0, 1.0)
    };
    let total_bend_rad = (MAX_ORGANIC_BEND_DEG * bend_bias).to_radians();

    let n_segs = ((length_m / SAMPLE_STEP_M).ceil() as usize).max(4);
    let ds = length_m / n_segs as f32;
    let mut samples = Vec::with_capacity(n_segs + 1);
    let mut x = p0[0];
    let mut z = p0[2];
    let mut min_x = x;
    let mut max_x = x;
    let mut min_z = z;
    let mut max_z = z;

    for i in 0..=n_segs {
        let s_m = if i == n_segs { length_m } else { i as f32 * ds };
        let u = (s_m / length_m).clamp(0.0, 1.0);
        let theta = total_bend_rad * u * u;
        let (hx, hz) = normalize_xz(
            d0x * theta.cos() + r0x * theta.sin(),
            d0z * theta.cos() + r0z * theta.sin(),
            (d0x, d0z),
        );
        let nominal_y = p0[1] + s_m * grade;
        samples.push(BranchRoadSample {
            s_m,
            position: [x, nominal_y, z],
            tangent: [hx, 0.0, hz],
            right_xz: [-hz, hx],
            nominal_y,
        });
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);

        if i < n_segs {
            let s_mid = (i as f32 + 0.5) * ds;
            let u_mid = (s_mid / length_m).clamp(0.0, 1.0);
            let theta_mid = total_bend_rad * u_mid * u_mid;
            let (mx, mz) = normalize_xz(
                d0x * theta_mid.cos() + r0x * theta_mid.sin(),
                d0z * theta_mid.cos() + r0z * theta_mid.sin(),
                (d0x, d0z),
            );
            x += mx * ds;
            z += mz * ds;
        }
    }

    let pad = (width_m * 0.5 + BRANCH_SIDE_BLEND_M).max(BRANCH_TIP_FADE_HALF_M) + 1.0;
    let mut sanitized = branch.clone();
    sanitized.angle_deg = angle_deg;
    sanitized.length_m = length_m;
    sanitized.width_m = width_m;
    sanitized.grade_pct = grade_pct;
    let mut polyline = BranchRoadPolyline {
        branch: sanitized,
        samples,
        bounds: [min_x - pad, max_x + pad, min_z - pad, max_z + pad],
    };
    if let Some(ground_fn) = ground_y {
        polyline.apply_ground_tail_blend(ground_fn);
    } else {
        recompute_3d_tangents(&mut polyline.samples);
    }
    polyline
}

fn recompute_3d_tangents(samples: &mut [BranchRoadSample]) {
    let n = samples.len();
    if n < 2 {
        return;
    }
    let ys: Vec<f32> = samples.iter().map(|s| s.position[1]).collect();
    let ss: Vec<f32> = samples.iter().map(|s| s.s_m).collect();
    for (i, sample) in samples.iter_mut().enumerate() {
        let (i0, i1) = if i == 0 {
            (0, 1)
        } else if i + 1 == n {
            (n - 2, n - 1)
        } else {
            (i - 1, i + 1)
        };
        let ds = (ss[i1] - ss[i0]).max(1.0e-5);
        let dy_ds = (ys[i1] - ys[i0]) / ds;
        // Horizontal unit direction is already encoded in `right_xz = [-hz, hx]`.
        let hx = sample.right_xz[1];
        let hz = -sample.right_xz[0];
        let inv_len = 1.0 / (1.0 + dy_ds * dy_ds).sqrt();
        sample.tangent = [hx * inv_len, dy_ds * inv_len, hz * inv_len];
    }
}

fn normalize_xz(x: f32, z: f32, fallback: (f32, f32)) -> (f32, f32) {
    let len = x.hypot(z);
    if len > 1.0e-5 {
        (x / len, z / len)
    } else {
        fallback
    }
}

fn signed_along_delta(origin_m: f64, query_m: f64, length_m: f64, closed: bool) -> f64 {
    let mut delta = query_m - origin_m;
    if closed && length_m > 0.0 {
        let half = length_m * 0.5;
        if delta > half {
            delta -= length_m;
        } else if delta < -half {
            delta += length_m;
        }
    }
    delta
}
