//! Stored `x, y, z` centreline. Elevation and grade are read from these points.

use crate::CourseError;

/// Bake spacing for a generated centreline, in metres of 3D arc length.
pub const CENTERLINE_SAMPLE_STEP_M: f64 = 10.0;

/// Keep a stored point when dropping the span would move the road more than
/// this 3D distance, in metres. Straights and steady grades collapse; bends,
/// crests, and grade breaks stay. Runtime smoothing rounds the remaining
/// corners, so the stored file can stay sparse.
pub const CENTERLINE_SIMPLIFY_M: f64 = 1.0;

/// Runtime tessellation step along the smoothed centreline, in metres.
pub const CENTERLINE_SMOOTH_STEP_M: f64 = 0.5;

/// Horizontal window used to derive grade from the centreline, in metres.
///
/// Short enough that grade falls as the rider crosses a crest, long enough
/// that interpolated samples do not chatter. A span already at least this
/// long may use its two end samples; a shorter local gap pulls in more
/// points until the window reaches this length.
pub const GRADE_WINDOW_M: f64 = 20.0;

/// How far the locate estimate may walk before falling back to binary search.
const LOCATE_WALK_STEPS: usize = 8;

/// Measured polyline built from stored `[x, y, z]` points.
#[derive(Clone, Debug)]
pub struct Centerline {
    points: Vec<[f64; 3]>,
    cum_3d: Vec<f64>,
    cum_h: Vec<f64>,
    /// Stored-forward windowed grade at each tessellated vertex, in percent.
    grade_pct: Vec<f64>,
    closed: bool,
}

impl Centerline {
    /// Build a centreline from stored points.
    ///
    /// Closed loops may omit a duplicate closing point. The closing edge is
    /// included when the last point is not already the start.
    pub fn parse(points: &[[f64; 3]], closed: bool) -> Result<Self, CourseError> {
        if points.len() < 2 {
            return Err(CourseError::new(
                "centerline needs at least two [x, y, z] points",
            ));
        }
        let mut cleaned = Vec::with_capacity(points.len() + 1);
        for (index, point) in points.iter().enumerate() {
            if !point.iter().all(|v| v.is_finite()) {
                return Err(CourseError::new(format!(
                    "centerline point {index} is not finite"
                )));
            }
            cleaned.push(*point);
        }
        if closed && cleaned.len() >= 2 {
            let first = cleaned[0];
            let last = *cleaned.last().expect("points");
            if dist3(first, last) <= 1.0e-3 {
                cleaned.pop();
            }
            if cleaned.len() < 2 {
                return Err(CourseError::new(
                    "closed centerline needs at least two distinct points",
                ));
            }
        }
        let edge_count = if closed {
            cleaned.len()
        } else {
            cleaned.len() - 1
        };
        for i in 0..edge_count {
            let a = cleaned[i];
            let b = cleaned[(i + 1) % cleaned.len()];
            let d3 = dist3(a, b);
            if d3 <= 1.0e-6 {
                return Err(CourseError::new(format!(
                    "centerline gap at point {i} is too small"
                )));
            }
        }
        let smoothed = tessellate_centripetal(&cleaned, closed);
        let mut cum_3d = Vec::with_capacity(smoothed.len() + 1);
        let mut cum_h = Vec::with_capacity(smoothed.len() + 1);
        cum_3d.push(0.0);
        cum_h.push(0.0);
        let smooth_edges = if closed {
            smoothed.len()
        } else {
            smoothed.len() - 1
        };
        for i in 0..smooth_edges {
            let a = smoothed[i];
            let b = smoothed[(i + 1) % smoothed.len()];
            cum_3d.push(cum_3d[i] + dist3(a, b));
            cum_h.push(cum_h[i] + dist_h(a, b));
        }
        let mut line = Self {
            points: smoothed,
            cum_3d,
            cum_h,
            grade_pct: Vec::new(),
            closed,
        };
        line.grade_pct = line.precompute_grade_pct();
        Ok(line)
    }

    /// 3D arc length of the stored centreline, in metres.
    #[must_use]
    pub fn length_m(&self) -> f64 {
        *self.cum_3d.last().unwrap_or(&0.0)
    }

    /// Horizontal length of the stored centreline, in metres.
    #[must_use]
    pub fn horizontal_m(&self) -> f64 {
        *self.cum_h.last().unwrap_or(&0.0)
    }

    /// Position at 3D distance `distance_m` along the stored forward line.
    #[must_use]
    pub fn position_at(&self, distance_m: f64) -> [f64; 3] {
        let (i, t) = self.locate_3d(distance_m);
        let a = self.points[i];
        let b = self.points[(i + 1) % self.points.len()];
        [
            a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t,
        ]
    }

    /// Elevation at 3D distance `distance_m`.
    #[must_use]
    pub fn elevation_at(&self, distance_m: f64) -> f64 {
        let (i, t) = self.locate_3d(distance_m);
        let y0 = self.points[i][1];
        let y1 = self.points[(i + 1) % self.points.len()][1];
        y0 + (y1 - y0) * t
    }

    /// Grade at 3D distance `distance_m`, in percent, stored-forward.
    ///
    /// Parse stores the centred [`GRADE_WINDOW_M`] grade at each tessellated
    /// vertex. A query locates the sample and lerps the two neighbouring
    /// cached grades. The window still slides with the rider, so grade
    /// changes as the next points enter it.
    #[must_use]
    pub fn grade_pct_at(&self, distance_m: f64, closed: bool) -> f64 {
        let length = self.length_m();
        if length <= 1.0e-6 || self.horizontal_m() <= 1.0e-6 || self.grade_pct.is_empty() {
            return 0.0;
        }
        let d = if closed {
            distance_m.rem_euclid(length)
        } else {
            distance_m.clamp(0.0, length)
        };
        let (i, t) = self.locate_3d(d);
        let g0 = self.grade_pct[i];
        let next = i + 1;
        let g1 = if next < self.grade_pct.len() {
            self.grade_pct[next]
        } else {
            self.grade_pct[0]
        };
        let grade = g0 + (g1 - g0) * t;
        if grade.abs() < 0.01 { 0.0 } else { grade }
    }

    /// Horizontal distance at 3D distance `distance_m`.
    #[must_use]
    pub fn horizontal_at_3d(&self, distance_m: f64) -> f64 {
        let (i, t) = self.locate_3d(distance_m);
        let h0 = self.cum_h[i];
        let h1 = self.cum_h[i + 1];
        h0 + (h1 - h0) * t
    }

    /// 3D distance at horizontal distance `s_h`.
    #[must_use]
    pub fn distance_at_horizontal(&self, s_h: f64) -> f64 {
        let target = s_h.clamp(0.0, self.horizontal_m());
        let n = self.cum_h.len().saturating_sub(1);
        if n == 0 {
            return 0.0;
        }
        let mut i = self
            .cum_h
            .partition_point(|&h| h < target)
            .saturating_sub(1);
        if i >= n {
            i = n - 1;
        }
        let h0 = self.cum_h[i];
        let h1 = self.cum_h[i + 1];
        let t = if h1 > h0 {
            ((target - h0) / (h1 - h0)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let d0 = self.cum_3d[i];
        let d1 = self.cum_3d[i + 1];
        d0 + (d1 - d0) * t
    }

    /// Uniform 3D-distance table of horizontal distance, matching the old arc table shape.
    #[must_use]
    pub fn arc_table(&self) -> Vec<f64> {
        let length = self.length_m();
        let n = ((length / 0.25).round() as usize).max(8);
        let step = length / n as f64;
        let mut table = vec![0.0; n + 1];
        for (i, slot) in table.iter_mut().enumerate().skip(1).take(n - 1) {
            *slot = self.horizontal_at_3d(i as f64 * step);
        }
        table[n] = self.horizontal_m();
        table
    }

    /// Total ascent along the stored forward line, in metres.
    #[must_use]
    pub fn total_ascent_m(&self) -> f64 {
        let mut up = 0.0;
        let edge_count = self.cum_3d.len().saturating_sub(1);
        for i in 0..edge_count {
            let y0 = self.points[i][1];
            let y1 = self.points[(i + 1) % self.points.len()][1];
            if y1 > y0 {
                up += y1 - y0;
            }
        }
        up
    }

    fn precompute_grade_pct(&self) -> Vec<f64> {
        let mut grade_pct = Vec::with_capacity(self.points.len());
        for i in 0..self.points.len() {
            grade_pct.push(self.windowed_grade_pct_at(self.cum_3d[i]));
        }
        grade_pct
    }

    /// Windowed stored-forward grade at 3D distance `distance_m`, in percent.
    ///
    /// Uses a centred horizontal window of [`GRADE_WINDOW_M`]. If the local
    /// points are already farther apart than the window, the two samples at
    /// the window ends are enough.
    fn windowed_grade_pct_at(&self, distance_m: f64) -> f64 {
        let length = self.length_m();
        let horizontal = self.horizontal_m();
        if length <= 1.0e-6 || horizontal <= 1.0e-6 {
            return 0.0;
        }
        let d = if self.closed {
            distance_m.rem_euclid(length)
        } else {
            distance_m.clamp(0.0, length)
        };
        let s = self.horizontal_at_3d(d);
        let half = (GRADE_WINDOW_M * 0.5).min(horizontal * 0.25);
        let (s0, s1) = if self.closed {
            (
                (s - half).rem_euclid(horizontal),
                (s + half).rem_euclid(horizontal),
            )
        } else {
            ((s - half).max(0.0), (s + half).min(horizontal))
        };
        let p0 = self.position_at(self.distance_at_horizontal(s0));
        let p1 = self.position_at(self.distance_at_horizontal(s1));
        let rise = p1[1] - p0[1];
        let horiz = if self.closed {
            let raw = s1 - s0;
            if raw < 0.0 { raw + horizontal } else { raw }
        } else {
            (s1 - s0).max(0.0)
        };
        if horiz <= 1.0e-6 {
            return 0.0;
        }
        let grade = 100.0 * rise / horiz;
        if grade.abs() < 0.01 { 0.0 } else { grade }
    }

    fn locate_3d(&self, distance_m: f64) -> (usize, f64) {
        let length = self.length_m();
        let d = if length <= 0.0 {
            0.0
        } else {
            distance_m.clamp(0.0, length)
        };
        let n = self.cum_3d.len().saturating_sub(1);
        if n == 0 {
            return (0, 0.0);
        }
        let i = self.locate_index(d, n);
        let s0 = self.cum_3d[i];
        let s1 = self.cum_3d[i + 1];
        let t = if s1 > s0 {
            ((d - s0) / (s1 - s0)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        (i, t)
    }

    fn locate_index(&self, d: f64, n: usize) -> usize {
        let length = self.cum_3d[n];
        let mut i = if length > 0.0 {
            ((d / length) * n as f64).floor() as usize
        } else {
            0
        };
        if i >= n {
            i = n - 1;
        }
        for _ in 0..LOCATE_WALK_STEPS {
            if i > 0 && self.cum_3d[i] >= d && d > 0.0 {
                i -= 1;
            } else if i + 1 < n && self.cum_3d[i + 1] < d {
                i += 1;
            } else {
                return i;
            }
        }
        if self.locate_index_matches(i, d, n) {
            i
        } else {
            self.locate_index_binary(d, n)
        }
    }

    fn locate_index_matches(&self, i: usize, d: f64, n: usize) -> bool {
        if i >= n {
            return false;
        }
        if d <= 0.0 {
            return i == 0;
        }
        let left_ok = i == 0 || self.cum_3d[i] < d;
        let right_ok = i + 1 == n || self.cum_3d[i + 1] >= d;
        left_ok && right_ok
    }

    fn locate_index_binary(&self, d: f64, n: usize) -> usize {
        let mut i = self.cum_3d.partition_point(|&s| s < d).saturating_sub(1);
        if i >= n {
            i = n - 1;
        }
        i
    }
}

/// Drop centreline points that sit within [`CENTERLINE_SIMPLIFY_M`] of the
/// chord between their neighbours. The test uses full 3D distance, so a
/// climb, descent, or turn all keep a point.
#[must_use]
pub fn simplify_centerline(points: &[[f64; 3]], closed: bool, max_error_m: f64) -> Vec<[f64; 3]> {
    if points.len() <= 2 {
        return points.to_vec();
    }
    let error = if max_error_m.is_finite() && max_error_m > 0.0 {
        max_error_m
    } else {
        CENTERLINE_SIMPLIFY_M
    };
    let mut ring = points.to_vec();
    if closed {
        let first = ring[0];
        let last = *ring.last().expect("points");
        if dist3(first, last) > 1.0e-3 {
            ring.push(first);
        }
    }
    let mut simplified = douglas_peucker(&ring, error);
    if closed && simplified.len() >= 2 {
        let first = simplified[0];
        let last = *simplified.last().expect("points");
        if dist3(first, last) <= 1.0e-3 {
            simplified.pop();
        }
    }
    if simplified.len() < 2 {
        points[..2.min(points.len())].to_vec()
    } else {
        simplified
    }
}

fn douglas_peucker(points: &[[f64; 3]], max_error_m: f64) -> Vec<[f64; 3]> {
    if points.len() <= 2 {
        return points.to_vec();
    }
    let mut keep = vec![false; points.len()];
    keep[0] = true;
    keep[points.len() - 1] = true;
    douglas_peucker_range(points, 0, points.len() - 1, max_error_m, &mut keep);
    points
        .iter()
        .zip(keep)
        .filter_map(|(point, kept)| kept.then_some(*point))
        .collect()
}

fn douglas_peucker_range(
    points: &[[f64; 3]],
    start: usize,
    end: usize,
    max_error_m: f64,
    keep: &mut [bool],
) {
    if end <= start + 1 {
        return;
    }
    let mut farthest = start;
    let mut farthest_d = 0.0;
    for i in (start + 1)..end {
        let d = point_line_distance(points[i], points[start], points[end]);
        if d > farthest_d {
            farthest_d = d;
            farthest = i;
        }
    }
    if farthest_d > max_error_m {
        keep[farthest] = true;
        douglas_peucker_range(points, start, farthest, max_error_m, keep);
        douglas_peucker_range(points, farthest, end, max_error_m, keep);
    }
}

fn point_line_distance(point: [f64; 3], a: [f64; 3], b: [f64; 3]) -> f64 {
    let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    let ap = [point[0] - a[0], point[1] - a[1], point[2] - a[2]];
    let ab_len2 = ab[0] * ab[0] + ab[1] * ab[1] + ab[2] * ab[2];
    if ab_len2 <= 1.0e-18 {
        return dist3(point, a);
    }
    let t = ((ap[0] * ab[0] + ap[1] * ab[1] + ap[2] * ab[2]) / ab_len2).clamp(0.0, 1.0);
    let closest = [a[0] + ab[0] * t, a[1] + ab[1] * t, a[2] + ab[2] * t];
    dist3(point, closest)
}

fn tessellate_centripetal(points: &[[f64; 3]], closed: bool) -> Vec<[f64; 3]> {
    if points.len() < 3 {
        return points.to_vec();
    }
    let spans = if closed {
        points.len()
    } else {
        points.len() - 1
    };
    let mut out = Vec::new();
    out.push(points[0]);
    for i in 0..spans {
        let p0 = control_point(points, i as isize - 1, closed);
        let p1 = control_point(points, i as isize, closed);
        let p2 = control_point(points, i as isize + 1, closed);
        let p3 = control_point(points, i as isize + 2, closed);
        let chord = dist3(p1, p2).max(CENTERLINE_SMOOTH_STEP_M);
        let steps = (chord / CENTERLINE_SMOOTH_STEP_M).ceil().max(1.0) as usize;
        for k in 1..=steps {
            let u = k as f64 / steps as f64;
            let mut sample = centripetal_catmull_rom(p0, p1, p2, p3, u);
            let y_lo = p1[1].min(p2[1]);
            let y_hi = p1[1].max(p2[1]);
            sample[1] = sample[1].clamp(y_lo, y_hi);
            out.push(sample);
        }
    }
    if closed && out.len() >= 2 {
        let first = out[0];
        let last = *out.last().expect("tessellation");
        if dist3(first, last) <= 1.0e-6 {
            out.pop();
        }
    }
    out
}

fn control_point(points: &[[f64; 3]], index: isize, closed: bool) -> [f64; 3] {
    let n = points.len() as isize;
    if closed {
        points[index.rem_euclid(n) as usize]
    } else if index < 0 {
        let a = points[0];
        let b = points[1];
        [2.0 * a[0] - b[0], 2.0 * a[1] - b[1], 2.0 * a[2] - b[2]]
    } else if index >= n {
        let a = points[points.len() - 1];
        let b = points[points.len() - 2];
        [2.0 * a[0] - b[0], 2.0 * a[1] - b[1], 2.0 * a[2] - b[2]]
    } else {
        points[index as usize]
    }
}

fn centripetal_catmull_rom(
    p0: [f64; 3],
    p1: [f64; 3],
    p2: [f64; 3],
    p3: [f64; 3],
    u: f64,
) -> [f64; 3] {
    let t0 = 0.0;
    let t1 = t0 + dist3(p0, p1).sqrt().max(1.0e-6);
    let t2 = t1 + dist3(p1, p2).sqrt().max(1.0e-6);
    let t3 = t2 + dist3(p2, p3).sqrt().max(1.0e-6);
    let t = t1 + (t2 - t1) * u.clamp(0.0, 1.0);
    let a1 = lerp3(p0, p1, (t - t0) / (t1 - t0));
    let a2 = lerp3(p1, p2, (t - t1) / (t2 - t1));
    let a3 = lerp3(p2, p3, (t - t2) / (t3 - t2));
    let b1 = lerp3(a1, a2, (t - t0) / (t2 - t0));
    let b2 = lerp3(a2, a3, (t - t1) / (t3 - t1));
    lerp3(b1, b2, (t - t1) / (t2 - t1))
}

fn lerp3(a: [f64; 3], b: [f64; 3], t: f64) -> [f64; 3] {
    [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    ]
}

fn dist3(a: [f64; 3], b: [f64; 3]) -> f64 {
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let dz = b[2] - a[2];
    (dx * dx + dy * dy + dz * dz).sqrt()
}

fn dist_h(a: [f64; 3], b: [f64; 3]) -> f64 {
    let dx = b[0] - a[0];
    let dz = b[2] - a[2];
    (dx * dx + dz * dz).sqrt()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ramp_line(length_h: f64, grade_pct: f64, step: f64) -> Vec<[f64; 3]> {
        let mut points = Vec::new();
        let mut x = 0.0;
        while x < length_h - 1.0e-9 {
            points.push([x, grade_pct / 100.0 * x, 0.0]);
            x += step;
        }
        points.push([length_h, grade_pct / 100.0 * length_h, 0.0]);
        points
    }

    #[test]
    fn ramp_grade_matches_rise_over_run() {
        let line = Centerline::parse(&ramp_line(200.0, 5.0, 2.0), false).expect("ramp");
        let grade = line.grade_pct_at(100.0, false);
        assert!((grade - 5.0).abs() < 0.15, "grade {grade}");
        let d = line.distance_at_horizontal(100.0);
        assert!((line.elevation_at(d) - 5.0).abs() < 1.0e-6);
    }

    #[test]
    fn sliding_window_drops_after_crest() {
        let mut points = Vec::new();
        for i in 0..=80 {
            let x = i as f64 * 2.0;
            let y = if x <= 80.0 {
                x * 0.06
            } else {
                4.8 - (x - 80.0) * 0.06
            };
            points.push([x, y, 0.0]);
        }
        let line = Centerline::parse(&points, false).expect("hill");
        let before = line.grade_pct_at(60.0, false);
        let after = line.grade_pct_at(110.0, false);
        assert!(before > 3.0, "climb {before}");
        assert!(after < -3.0, "descent {after}");
    }

    #[test]
    fn long_flat_gap_is_accepted() {
        let line = Centerline::parse(&[[0.0, 0.0, 0.0], [200.0, 0.0, 0.0]], false).expect("flat");
        assert!((line.length_m() - 200.0).abs() < 1.0e-9);
        assert!(line.grade_pct_at(100.0, false).abs() < 1.0e-6);
    }

    #[test]
    fn simplify_drops_flat_straight_middles() {
        let dense = ramp_line(200.0, 0.0, 2.0);
        let thin = simplify_centerline(&dense, false, CENTERLINE_SIMPLIFY_M);
        assert_eq!(thin.len(), 2, "{thin:?}");
    }

    #[test]
    fn simplify_keeps_a_crest() {
        let mut points = Vec::new();
        for i in 0..=80 {
            let x = i as f64 * 2.0;
            let y = if x <= 80.0 {
                x * 0.06
            } else {
                4.8 - (x - 80.0) * 0.06
            };
            points.push([x, y, 0.0]);
        }
        let thin = simplify_centerline(&points, false, CENTERLINE_SIMPLIFY_M);
        assert!(thin.len() >= 3, "{thin:?}");
        assert!(thin.iter().any(|p| (p[0] - 80.0).abs() < 2.1 && p[1] > 4.0));
    }

    #[test]
    fn simplify_keeps_a_bend() {
        let mut points = Vec::new();
        for i in 0..=40 {
            let t = i as f64 / 40.0 * std::f64::consts::FRAC_PI_2;
            points.push([40.0 * t.sin(), 0.0, 40.0 * (1.0 - t.cos())]);
        }
        let thin = simplify_centerline(&points, false, CENTERLINE_SIMPLIFY_M);
        assert!(thin.len() > 4, "{thin:?}");
    }

    #[test]
    fn smoothing_rounds_a_corner_off_the_chord() {
        let points = [[0.0, 0.0, 0.0], [40.0, 0.0, 0.0], [40.0, 0.0, 40.0]];
        let line = Centerline::parse(&points, false).expect("corner");
        let mid = line.position_at(line.length_m() * 0.5);
        let chord_mid = [40.0, 0.0, 20.0];
        let off = ((mid[0] - chord_mid[0]).powi(2) + (mid[2] - chord_mid[2]).powi(2)).sqrt();
        assert!(off > 0.2, "smoothed corner stayed on the chord: {mid:?}");
        assert!(line.position_at(0.0)[0].abs() < 1.0e-9);
    }
}
