//! Pre-baked directed cut-side zone weights for [`Field`](crate::Field).

use std::f32::consts::PI;

use pp_course::{Course, CutSide};

use crate::Field;
use crate::heightfield::GRID_CELL_M;
use crate::relief;
use crate::village::{VILLAGE_TERRACE_INNER_M, VILLAGE_TERRACE_OUTER_M};

/// Spacing along the centerline when pre-sampling directed `cut_side` zones.
pub(crate) const ZONE_STEP_M: f64 = 16.0;
/// Smooth along-track transition half-width at zone boundaries, metres.
pub(crate) const ZONE_FADE_HALF_M: f64 = 50.0;
/// Smooth along-track curvature half-window (~160 m full Hann span), metres.
pub(crate) const AUTO_CURVATURE_HALF_WIN_M: f32 = 80.0;
/// Curvature scale mapping rad/m into `tanh` (~160 m radius reaches ~0.76 of max).
pub(crate) const AUTO_CURVATURE_SCALE_M: f32 = 160.0;
/// Maximum automatic bend-driven sidehill bias (inside spur +, outside valley -).
pub(crate) const AUTO_CURVATURE_MAX_BIAS: f32 = 0.65;
/// Minimum curvature bias magnitude worth indexing into the spatial grid.
pub(crate) const AUTO_CURVATURE_EPS: f32 = 1.0e-3;
/// Spatial grid cell size for directed cut-zone queries, metres.
pub(crate) const ZONE_CELL_M: f32 = 160.0;
/// Search radius for directed cut-zone samples around a world point, metres.
pub(crate) const ZONE_QUERY_RADIUS_M: f32 = 240.0;
/// Maximum search radius beyond the nearest road distance `dist`, metres (~3.6 sigma).
pub(crate) const ZONE_EXCESS_RADIUS_M: f32 = 165.0;
/// Gaussian blend radius across nearby cut-zone centerline samples, metres.
pub(crate) const ZONE_SIGMA_M: f32 = 45.0;
/// Distance from the road where directed cut bias begins fading out, metres.
pub(crate) const ZONE_FADE_START_M: f32 = 160.0;
/// Distance from the road where directed cut bias reaches zero, metres.
pub(crate) const ZONE_FADE_END_M: f32 = 240.0;
#[derive(Clone, Copy, Debug)]
pub(crate) struct CutZoneSample {
    pub(crate) x: f32,
    pub(crate) z: f32,
    pub(crate) right_x: f32,
    pub(crate) right_z: f32,
    pub(crate) asym: f32,
    pub(crate) both: f32,
}

/// Cell spacing of the pre-baked cut-bias lookup grid (`2 * GRID_CELL_M`), metres.
pub(crate) const BIAS_GRID_STRIDE: i32 = 2;
pub(crate) const BIAS_CELL_M: f32 = GRID_CELL_M * BIAS_GRID_STRIDE as f32;

/// Compact flat spatial grid of [`CutZoneSample`]s used to bake the O(1) bias grid.
#[derive(Clone, Debug, Default)]
pub(crate) struct ZoneSpatialGrid {
    origin_x: f32,
    origin_z: f32,
    nx: i32,
    nz: i32,
    cells: Vec<(u32, u32)>,
    samples: Vec<CutZoneSample>,
}

impl ZoneSpatialGrid {
    pub(crate) fn build(raw: Vec<CutZoneSample>) -> Self {
        if raw.is_empty() {
            return Self::default();
        }
        let mut min_x = f32::MAX;
        let mut max_x = f32::MIN;
        let mut min_z = f32::MAX;
        let mut max_z = f32::MIN;
        for sample in &raw {
            min_x = min_x.min(sample.x);
            max_x = max_x.max(sample.x);
            min_z = min_z.min(sample.z);
            max_z = max_z.max(sample.z);
        }
        let origin_x = (min_x / ZONE_CELL_M).floor() * ZONE_CELL_M;
        let origin_z = (min_z / ZONE_CELL_M).floor() * ZONE_CELL_M;
        let nx = (((max_x - origin_x) / ZONE_CELL_M).floor() as i32 + 1).max(1);
        let nz = (((max_z - origin_z) / ZONE_CELL_M).floor() as i32 + 1).max(1);
        let total_cells = (nx as usize).saturating_mul(nz as usize);
        let mut counts = vec![0_u32; total_cells];
        for sample in &raw {
            let ix = ((sample.x - origin_x) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nx - 1) as f32) as usize;
            let iz = ((sample.z - origin_z) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nz - 1) as f32) as usize;
            counts[iz * nx as usize + ix] += 1;
        }
        let mut cells = Vec::with_capacity(total_cells);
        let mut cursors = Vec::with_capacity(total_cells);
        let mut offset = 0_u32;
        for count in counts {
            cells.push((offset, count));
            cursors.push(offset);
            offset += count;
        }
        let mut samples = vec![
            CutZoneSample {
                x: 0.0,
                z: 0.0,
                right_x: 0.0,
                right_z: 1.0,
                asym: 0.0,
                both: 0.0,
            };
            raw.len()
        ];
        for sample in raw {
            let ix = ((sample.x - origin_x) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nx - 1) as f32) as usize;
            let iz = ((sample.z - origin_z) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nz - 1) as f32) as usize;
            let cell_idx = iz * nx as usize + ix;
            let dst = cursors[cell_idx] as usize;
            cursors[cell_idx] += 1;
            samples[dst] = sample;
        }
        Self {
            origin_x,
            origin_z,
            nx,
            nz,
            cells,
            samples,
        }
    }

    pub(crate) fn cut_bias_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.samples.is_empty() || dist <= relief::FLAT_M || dist >= ZONE_FADE_END_M {
            return 0.0;
        }
        let search_r = (dist + ZONE_EXCESS_RADIUS_M).min(ZONE_QUERY_RADIUS_M);
        let min_ix = (((x - search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).max(0);
        let max_ix =
            (((x + search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).min(self.nx - 1);
        let min_iz = (((z - search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).max(0);
        let max_iz =
            (((z + search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).min(self.nz - 1);
        if min_ix > max_ix || min_iz > max_iz {
            return 0.0;
        }
        let max_d2 = search_r * search_r;
        let radial_start = search_r * 0.75;
        let dist2 = dist * dist;
        let inv_two_sigma2 = 1.0 / (2.0 * ZONE_SIGMA_M * ZONE_SIGMA_M);
        let mut sum_w = 0.0_f32;
        let mut sum_bias = 0.0_f32;
        let nx = self.nx as usize;
        for iz in min_iz..=max_iz {
            let row = iz as usize * nx;
            for ix in min_ix..=max_ix {
                let (start, len) = self.cells[row + ix as usize];
                if len == 0 {
                    continue;
                }
                let slice = &self.samples[start as usize..(start + len) as usize];
                for sample in slice {
                    let dx = x - sample.x;
                    let dz = z - sample.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 >= max_d2 {
                        continue;
                    }
                    let d = d2.sqrt();
                    let side_signed = dx * sample.right_x + dz * sample.right_z;
                    let lat = (side_signed / d.max(relief::FLAT_M)).clamp(-1.0, 1.0);
                    let local = (sample.asym * lat + sample.both).clamp(-1.0, 1.0);
                    let radial = 1.0 - relief::smoothstep(radial_start, search_r, d);
                    let excess_d2 = (d2 - dist2).max(0.0);
                    let w = (-excess_d2 * inv_two_sigma2).exp() * radial;
                    sum_w += w;
                    sum_bias += w * local;
                }
            }
        }
        if sum_w <= 1.0e-20 {
            return 0.0;
        }
        let far_fade = 1.0 - relief::smoothstep(ZONE_FADE_START_M, ZONE_FADE_END_M, dist);
        ((sum_bias / sum_w) * far_fade).clamp(-1.0, 1.0)
    }

    pub(crate) fn terrace_strength_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.samples.is_empty()
            || dist <= VILLAGE_TERRACE_INNER_M
            || dist >= VILLAGE_TERRACE_OUTER_M
        {
            return 0.0;
        }
        let search_r = (dist + ZONE_EXCESS_RADIUS_M).min(ZONE_QUERY_RADIUS_M);
        let min_ix = (((x - search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).max(0);
        let max_ix =
            (((x + search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).min(self.nx - 1);
        let min_iz = (((z - search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).max(0);
        let max_iz =
            (((z + search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).min(self.nz - 1);
        if min_ix > max_ix || min_iz > max_iz {
            return 0.0;
        }
        let max_d2 = search_r * search_r;
        let radial_start = search_r * 0.75;
        let dist2 = dist * dist;
        let inv_two_sigma2 = 1.0 / (2.0 * ZONE_SIGMA_M * ZONE_SIGMA_M);
        let mut sum_w = 0.0_f32;
        let mut sum_strength = 0.0_f32;
        let nx = self.nx as usize;
        for iz in min_iz..=max_iz {
            let row = iz as usize * nx;
            for ix in min_ix..=max_ix {
                let (start, len) = self.cells[row + ix as usize];
                if len == 0 {
                    continue;
                }
                let slice = &self.samples[start as usize..(start + len) as usize];
                for sample in slice {
                    let dx = x - sample.x;
                    let dz = z - sample.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 >= max_d2 {
                        continue;
                    }
                    let d = d2.sqrt();
                    let radial = 1.0 - relief::smoothstep(radial_start, search_r, d);
                    let excess_d2 = (d2 - dist2).max(0.0);
                    let w = (-excess_d2 * inv_two_sigma2).exp() * radial;
                    sum_w += w;
                    sum_strength += w * sample.both;
                }
            }
        }
        if sum_w <= 1.0e-20 {
            return 0.0;
        }
        (sum_strength / sum_w).clamp(0.0, 1.0)
    }
}

impl Field {
    /// Apply directed `cut_side` hillside relief from `course`'s authored zones.
    ///
    /// Explicit zones (`CutSide::Left`, `Right`, `Both`) take full priority over
    /// automatic bend-driven curvature sidehill, while unzoned spans keep the
    /// natural inside-spur / outside-valley bias. Transitions are smoothed over
    /// roughly 50 m along the centerline so zone boundaries never create terrain
    /// steps. May be called either before or after [`Self::use_relief`] /
    /// [`Self::use_relief_reach`]; if the surface has already been baked, it is
    /// re-baked with the new zones.
    pub fn set_course_zones(&mut self, course: &Course) {
        let length = course.length_m();
        self.rebuild_village_terrace_grid(course);
        let has_cut = course.zones().iter().any(|z| z.cut_side != CutSide::None);
        if length <= 0.0 {
            if self.has_explicit_zones {
                self.clear_cut_bias_grid();
                self.has_explicit_zones = false;
                if let Some(reach_m) = self.baked_reach_m {
                    self.bake_surface(reach_m);
                }
            }
            return;
        }
        if !has_cut && !self.has_explicit_zones {
            if let Some(reach_m) = self.baked_reach_m {
                self.bake_surface(reach_m);
            }
            return;
        }

        let n = ((length / ZONE_STEP_M).ceil() as usize).max(1);
        let step = length / n as f64;
        let closed = course.is_closed();
        let mut positions = Vec::with_capacity(n);
        let mut exp_asym = Vec::with_capacity(n);
        let mut exp_both = Vec::with_capacity(n);
        let mut exp_weight = Vec::with_capacity(n);
        for i in 0..n {
            let d = (i as f64 + 0.5) * step;
            let pos = course.position_at(d);
            positions.push((pos[0], pos[2]));
            let (asym, both, w) = match course.zone_at(d).map(|z| z.cut_side) {
                Some(CutSide::Left) => (-1.0_f32, 0.0_f32, 1.0_f32),
                Some(CutSide::Right) => (1.0_f32, 0.0_f32, 1.0_f32),
                Some(CutSide::Both) => (0.0_f32, 1.0_f32, 1.0_f32),
                Some(CutSide::None) | None => (0.0_f32, 0.0_f32, 0.0_f32),
            };
            exp_asym.push(asym);
            exp_both.push(both);
            exp_weight.push(w);
        }

        let (_, auto_asym) = compute_auto_curvature_asym(&positions, closed, step as f32);
        let has_auto = auto_asym.iter().any(|&a| a.abs() > AUTO_CURVATURE_EPS);
        if !has_cut && !has_auto {
            self.clear_cut_bias_grid();
            self.has_explicit_zones = false;
            if let Some(reach_m) = self.baked_reach_m {
                self.bake_surface(reach_m);
            }
            return;
        }

        // Smooth explicit zone overrides along-track over ±ZONE_FADE_HALF_M with
        // a Hann bell so boundaries stay C1-continuous, then blend with automatic
        // bend-driven curvature bias where no explicit zone applies.
        let half_win = (ZONE_FADE_HALF_M / step).round() as isize;
        let denom = (half_win + 1).max(1) as f32;
        let mut raw_samples = Vec::with_capacity(n);
        for i in 0..n {
            let mut sum_w = 0.0_f32;
            let mut sum_asym = 0.0_f32;
            let mut sum_both = 0.0_f32;
            let mut sum_exp = 0.0_f32;
            for k in -half_win..=half_win {
                let w = 0.5 * (1.0 + (PI * k as f32 / denom).cos());
                let j = if closed {
                    (i as isize + k).rem_euclid(n as isize) as usize
                } else {
                    (i as isize + k).clamp(0, n as isize - 1) as usize
                };
                sum_w += w;
                sum_asym += w * exp_asym[j];
                sum_both += w * exp_both[j];
                sum_exp += w * exp_weight[j];
            }
            let inv_w = if sum_w > 0.0 { 1.0 / sum_w } else { 0.0 };
            let exp_frac = (sum_exp * inv_w).clamp(0.0, 1.0);
            let asym = sum_asym * inv_w + (1.0 - exp_frac) * auto_asym[i];
            let both = sum_both * inv_w;

            let d = (i as f64 + 0.5) * step;
            let tangent = course.tangent_at(d);
            let mut right_x = -tangent[2];
            let mut right_z = tangent[0];
            let span = right_x.hypot(right_z);
            if span > 1.0e-4 {
                right_x /= span;
                right_z /= span;
            } else {
                right_x = 0.0;
                right_z = 1.0;
            }
            raw_samples.push(CutZoneSample {
                x: positions[i].0,
                z: positions[i].1,
                right_x,
                right_z,
                asym,
                both,
            });
        }

        let zone_grid = ZoneSpatialGrid::build(raw_samples);
        self.bake_cut_bias_grid(&zone_grid);
        self.has_explicit_zones = has_cut;
        if let Some(reach_m) = self.baked_reach_m {
            self.bake_surface(reach_m);
        }
        self.refresh_branch_road_elevations();
    }

    fn clear_cut_bias_grid(&mut self) {
        self.bias_nx = 0;
        self.bias_nz = 0;
        self.cut_bias.clear();
    }
    pub(crate) fn bake_cut_bias_grid(&mut self, zone_grid: &ZoneSpatialGrid) {
        if zone_grid.samples.is_empty() {
            self.clear_cut_bias_grid();
            return;
        }
        let bias_nx = ((self.nx - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let bias_nz = ((self.nz - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let mut grid = vec![0.0_f32; (bias_nx * bias_nz) as usize];
        let limit_m = ZONE_FADE_END_M + BIAS_CELL_M;
        for bz in 0..bias_nz {
            let gz = (bz * BIAS_GRID_STRIDE).min(self.nz - 1);
            let z = self.origin_z + gz as f32 * self.cell;
            let dist_row = (gz * self.nx) as usize;
            let bias_row = (bz * bias_nx) as usize;
            for bx in 0..bias_nx {
                let gx = (bx * BIAS_GRID_STRIDE).min(self.nx - 1);
                let grid_dist = self.dist[dist_row + gx as usize];
                if grid_dist >= limit_m {
                    continue;
                }
                let x = self.origin_x + gx as f32 * self.cell;
                // Sample with dist clamped above FLAT_M so points right beside the
                // road still populate the bilinear stencil cleanly.
                let query_dist = grid_dist.max(relief::FLAT_M + 0.1);
                grid[bias_row + bx as usize] = zone_grid.cut_bias_at(x, z, query_dist);
            }
        }
        self.bias_nx = bias_nx;
        self.bias_nz = bias_nz;
        self.cut_bias = grid;
    }
    pub(crate) fn cut_bias_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.cut_bias.is_empty() || dist <= relief::FLAT_M || dist >= ZONE_FADE_END_M {
            return 0.0;
        }
        let fx = (x - self.origin_x) / BIAS_CELL_M;
        let fz = (z - self.origin_z) / BIAS_CELL_M;
        let x0 = fx.floor() as i32;
        let z0 = fz.floor() as i32;
        if x0 < 0 || z0 < 0 || x0 + 1 >= self.bias_nx || z0 + 1 >= self.bias_nz {
            return 0.0;
        }
        let tx = fx - x0 as f32;
        let tz = fz - z0 as f32;
        let nx = self.bias_nx as usize;
        let row0 = z0 as usize * nx + x0 as usize;
        let row1 = row0 + nx;
        let a = self.cut_bias[row0] + (self.cut_bias[row0 + 1] - self.cut_bias[row0]) * tx;
        let b = self.cut_bias[row1] + (self.cut_bias[row1 + 1] - self.cut_bias[row1]) * tx;
        (a + (b - a) * tz).clamp(-1.0, 1.0)
    }
}

/// Build automatic bend-driven sidehill samples directly from a centerline polyline.
///
/// Resamples the polyline uniformly along horizontal arc length, computes low-frequency
/// signed curvature smoothed over a ~160 m Hann window, and biases the inside of each
/// bend upward (mountain spur) and the outside downward (open valley view).
pub(crate) fn build_auto_zone_grid(samples: &[[f32; 3]]) -> ZoneSpatialGrid {
    if samples.len() < 3 {
        return ZoneSpatialGrid::default();
    }
    let mut pts: Vec<(f32, f32)> = Vec::with_capacity(samples.len());
    let mut cum_s: Vec<f32> = Vec::with_capacity(samples.len());
    for sample in samples {
        let p = (sample[0], sample[2]);
        if let Some(&prev) = pts.last() {
            let seg = (p.0 - prev.0).hypot(p.1 - prev.1);
            if seg < 1.0e-4 {
                continue;
            }
            let next_s = cum_s.last().copied().unwrap_or(0.0) + seg;
            pts.push(p);
            cum_s.push(next_s);
        } else {
            pts.push(p);
            cum_s.push(0.0);
        }
    }
    if pts.len() < 3 {
        return ZoneSpatialGrid::default();
    }
    let mut total_len = *cum_s.last().unwrap_or(&0.0);
    if total_len < 24.0 {
        return ZoneSpatialGrid::default();
    }
    let first = pts[0];
    let last = *pts.last().unwrap_or(&first);
    let seam = (last.0 - first.0).hypot(last.1 - first.1);
    let closed = total_len >= 40.0 && seam <= 12.0;
    if closed && seam > 1.0e-4 {
        total_len += seam;
        pts.push(first);
        cum_s.push(total_len);
    }

    let n = ((total_len / ZONE_STEP_M as f32).round() as usize).max(3);
    let step = total_len / n as f32;
    let mut positions = Vec::with_capacity(n);
    let mut seg_idx = 0_usize;
    let last_seg = pts.len().saturating_sub(2);
    for i in 0..n {
        let target_s = (i as f32 + 0.5) * step;
        while seg_idx < last_seg && cum_s[seg_idx + 1] < target_s {
            seg_idx += 1;
        }
        let s0 = cum_s[seg_idx];
        let s1 = cum_s[seg_idx + 1];
        let denom = (s1 - s0).max(1.0e-6);
        let t = ((target_s - s0) / denom).clamp(0.0, 1.0);
        let p0 = pts[seg_idx];
        let p1 = pts[seg_idx + 1];
        positions.push((p0.0 + (p1.0 - p0.0) * t, p0.1 + (p1.1 - p0.1) * t));
    }

    let (rights, auto_asym) = compute_auto_curvature_asym(&positions, closed, step);
    if !auto_asym.iter().any(|&a| a.abs() > AUTO_CURVATURE_EPS) {
        return ZoneSpatialGrid::default();
    }
    let raw: Vec<CutZoneSample> = positions
        .into_iter()
        .zip(rights)
        .zip(auto_asym)
        .map(|(((x, z), (right_x, right_z)), asym)| CutZoneSample {
            x,
            z,
            right_x,
            right_z,
            asym,
            both: 0.0,
        })
        .collect();
    ZoneSpatialGrid::build(raw)
}

/// Unit right-hand vectors and Hann-smoothed curvature sidehill bias (`-0.65..=0.65`)
/// along evenly spaced centerline `(x, z)` points.
fn compute_auto_curvature_asym(
    positions: &[(f32, f32)],
    closed: bool,
    step_m: f32,
) -> (Vec<(f32, f32)>, Vec<f32>) {
    let n = positions.len();
    if n < 3 || !step_m.is_finite() || step_m <= 1.0e-3 {
        return (vec![(0.0, 1.0); n], vec![0.0; n]);
    }
    let mut rights = Vec::with_capacity(n);
    let mut raw_kappa = Vec::with_capacity(n);
    for i in 0..n {
        let prev = if closed {
            (i + n - 1) % n
        } else {
            i.saturating_sub(1)
        };
        let next = if closed {
            (i + 1) % n
        } else {
            (i + 1).min(n - 1)
        };
        let p_prev = positions[prev];
        let p_cur = positions[i];
        let p_next = positions[next];
        let t_in = unit_xz(p_cur.0 - p_prev.0, p_cur.1 - p_prev.1);
        let t_out = unit_xz(p_next.0 - p_cur.0, p_next.1 - p_cur.1);
        let (t_in, t_out) = match (t_in, t_out) {
            (Some(a), Some(b)) => (a, b),
            (Some(a), None) => (a, a),
            (None, Some(b)) => (b, b),
            (None, None) => ((1.0, 0.0), (1.0, 0.0)),
        };
        let t_mid = unit_xz(t_in.0 + t_out.0, t_in.1 + t_out.1).unwrap_or(t_out);
        rights.push((-t_mid.1, t_mid.0));
        // Right turn (toward +right) has positive cross = t_in.x * t_out.z - t_in.z * t_out.x,
        // so positive asym lifts the inside (+lat) and drops the outside (-lat).
        let cross = t_in.0 * t_out.1 - t_in.1 * t_out.0;
        let dot = t_in.0 * t_out.0 + t_in.1 * t_out.1;
        raw_kappa.push(cross.atan2(dot) / step_m);
    }

    let half_win = (AUTO_CURVATURE_HALF_WIN_M / step_m).round().max(1.0) as isize;
    let denom = (half_win + 1) as f32;
    let mut asym = Vec::with_capacity(n);
    for i in 0..n {
        let mut sum_w = 0.0_f32;
        let mut sum_k = 0.0_f32;
        for k in -half_win..=half_win {
            let w = 0.5 * (1.0 + (PI * k as f32 / denom).cos());
            let j = if closed {
                (i as isize + k).rem_euclid(n as isize) as usize
            } else {
                (i as isize + k).clamp(0, n as isize - 1) as usize
            };
            sum_w += w;
            sum_k += w * raw_kappa[j];
        }
        let k_smooth = if sum_w > 0.0 { sum_k / sum_w } else { 0.0 };
        asym.push((k_smooth * AUTO_CURVATURE_SCALE_M).tanh() * AUTO_CURVATURE_MAX_BIAS);
    }
    (rights, asym)
}

fn unit_xz(dx: f32, dz: f32) -> Option<(f32, f32)> {
    let len = dx.hypot(dz);
    (len > 1.0e-4).then_some((dx / len, dz / len))
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
    use pp_theme::Theme;

    #[test]
    fn course_zones_direct_left_right_and_canyon_relief_without_steps() {
        use std::str::FromStr;

        // Open straight road along +X (right vector is +Z, left vector is -Z):
        //   0..600 m:   cut_side = "left"  -> -Z rises, +Z drops
        //   600..1200 m: cut_side = "right" -> +Z rises, -Z drops
        //   1200..1800 m: cut_side = "both" -> both -Z and +Z rise above road
        let doc = r#"{
            "name": "Cut Zone Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1800.0}],
            "grade": [{"type": "hold", "length_m": 1800.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "balcony_left", "start_m": 0.0, "end_m": 600.0, "cut_side": "left"},
                {"id": "balcony_right", "start_m": 600.0, "end_m": 1200.0, "cut_side": "right"},
                {"id": "canyon", "start_m": 1200.0, "end_m": 1800.0, "cut_side": "both"}
            ]
        }"#;
        let course = Course::from_str(doc).expect("cut zone course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        // Calling set_course_zones BEFORE use_relief vs AFTER use_relief must agree.
        let mut before = Field::new(&raw, 7);
        before.set_course_zones(&course);
        before.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut after = Field::new(&raw, 7);
        after.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        after.set_course_zones(&course);

        for x in [300.0_f32, 900.0, 1500.0] {
            for z in [-80.0_f32, 0.0, 80.0] {
                assert!(
                    (before.height(x, z) - after.height(x, z)).abs() < 1.0e-4,
                    "before/after mismatch at ({x}, {z})"
                );
            }
        }

        // CutSide::Left at x = 300: left (-Z) rises, right (+Z) drops.
        let left_bank = after.height(300.0, -70.0);
        let right_bank = after.height(300.0, 70.0);
        assert!(
            left_bank > right_bank + 15.0,
            "CutSide::Left expected left ({left_bank:.2}) > right ({right_bank:.2}) + 15"
        );

        // CutSide::Right at x = 900: right (+Z) rises, left (-Z) drops.
        let left_bank_r = after.height(900.0, -70.0);
        let right_bank_r = after.height(900.0, 70.0);
        assert!(
            right_bank_r > left_bank_r + 15.0,
            "CutSide::Right expected right ({right_bank_r:.2}) > left ({left_bank_r:.2}) + 15"
        );

        // CutSide::Both at x = 1500: both sides rise cleanly above road datum (~ -0.14 m).
        let canyon_left = after.height(1500.0, -70.0);
        let canyon_right = after.height(1500.0, 70.0);
        assert!(
            canyon_left > 5.0 && canyon_right > 5.0,
            "CutSide::Both expected both banks > 5 m, got left {canyon_left:.2}, right {canyon_right:.2}"
        );

        // Reversed course preserves the exact physical world mountain sides.
        let rev = course.reversed();
        let mut rev_field = Field::new(&raw, 7);
        rev_field.set_course_zones(&rev);
        rev_field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        for x in [300.0_f32, 900.0, 1500.0] {
            for z in [-70.0_f32, 70.0] {
                let fwd_h = after.height(x, z);
                let rev_h = rev_field.height(x, z);
                assert!(
                    (fwd_h - rev_h).abs() < 0.25,
                    "reversed physical mismatch at ({x}, {z}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
                );
            }
        }

        // Smoothness (no terrain steps) across the Left->Right (600 m) and Right->Both (1200 m)
        // transitions, plus BANK_TAN slope invariant across all zones.
        for z in [-60.0_f32, 60.0] {
            let mut prev = after.height(50.0, z);
            for step in 51..=1750 {
                let x = step as f32;
                let h = after.height(x, z);
                let jump = (h - prev).abs();
                assert!(
                    jump <= 1.5,
                    "terrain step of {jump:.2} m along transition at ({x}, {z})"
                );
                prev = h;
            }
        }
        for x in [300.0_f32, 600.0, 900.0, 1200.0, 1500.0] {
            let road_y = after.height_exact(x, 0.0);
            for step in 0..=20 {
                let offset = relief::FLAT_M + step as f32 * 3.0;
                let allowance = (offset - relief::FLAT_M) * relief::BANK_TAN + 0.05;
                for sign in [-1.0_f32, 1.0] {
                    let h = after.height_exact(x, sign * offset);
                    assert!(
                        (h - road_y).abs() <= allowance,
                        "BANK_TAN violated at ({x}, {}) delta {:.2} > {allowance:.2}",
                        sign * offset,
                        (h - road_y).abs()
                    );
                }
            }
        }
    }

    #[test]
    fn curved_road_raises_inside_mountain_spur_and_drops_outside_valley() {
        // Right-hand circular loop (radius 180 m, length ~1131 m): inside of bend
        // is toward the circle centre (+right), outside is away from the centre (-right).
        let radius = 180.0_f32;
        let steps = 566_usize;
        let mut raw = Vec::with_capacity(steps + 1);
        for i in 0..=steps {
            let theta = (i as f32 / steps as f32) * std::f32::consts::TAU;
            // Clockwise in (X east, Z north) so travel tangent turns toward +right (inward).
            let x = radius * theta.cos();
            let z = radius * theta.sin();
            raw.push([x, 100.08, z]);
        }
        let mut field = Field::new(&raw, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut inside_sum = 0.0_f32;
        let mut outside_sum = 0.0_f32;
        let probe_n = 24_usize;
        for i in 0..probe_n {
            let theta = (i as f32 / probe_n as f32) * std::f32::consts::TAU;
            let cos_t = theta.cos();
            let sin_t = theta.sin();
            let inside_h = field.height((radius - 60.0) * cos_t, (radius - 60.0) * sin_t);
            let outside_h = field.height((radius + 60.0) * cos_t, (radius + 60.0) * sin_t);
            inside_sum += inside_h;
            outside_sum += outside_h;
        }
        let inside_mean = inside_sum / probe_n as f32;
        let outside_mean = outside_sum / probe_n as f32;
        assert!(
            inside_mean > outside_mean + 14.0,
            "expected inside spur ({inside_mean:.2}) > outside valley ({outside_mean:.2}) + 14 m"
        );

        // Reversed sample order must lift the exact same physical interior spur.
        let mut rev_raw = raw.clone();
        rev_raw.reverse();
        let mut rev_field = Field::new(&rev_raw, 7);
        rev_field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        for i in 0..8 {
            let theta = (i as f32 / 8.0) * std::f32::consts::TAU;
            let ix = (radius - 60.0) * theta.cos();
            let iz = (radius - 60.0) * theta.sin();
            let fwd_h = field.height(ix, iz);
            let rev_h = rev_field.height(ix, iz);
            assert!(
                (fwd_h - rev_h).abs() < 0.25,
                "reversed auto curvature mismatch at ({ix:.1}, {iz:.1}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
            );
        }
    }

    #[test]
    fn explicit_course_zone_overrides_automatic_curvature_bias() {
        use std::str::FromStr;

        // Constant right-hand arc (radius 160 m, turn +90° over ~251 m, plus entry/exit
        // straights). Automatic curvature would lift the RIGHT (inside) side; an explicit
        // CutSide::Left zone over the bend must flip it so LEFT rises higher than RIGHT!
        let doc = r#"{
            "name": "Override Bend",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 250.0},
                {"type": "arc", "radius_m": 160.0, "angle_rad": 1.57079632679},
                {"type": "line", "length_m": 250.0}
            ],
            "grade": [{"type": "hold", "length_m": 751.3274122864, "grade_pct": 0.0}],
            "zones": [
                {"id": "override_left", "start_m": 180.0, "end_m": 580.0, "cut_side": "left"}
            ]
        }"#;
        let course = Course::from_str(doc).expect("override bend course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        let mid_d = 250.0 + 160.0 * std::f64::consts::FRAC_PI_4;
        let mid_p = course.position_at(mid_d);
        let mid_t = course.tangent_at(mid_d);
        let mut rx = -mid_t[2];
        let mut rz = mid_t[0];
        let span = rx.hypot(rz).max(1.0e-4);
        rx /= span;
        rz /= span;

        let left_x = mid_p[0] - rx * 65.0;
        let left_z = mid_p[2] - rz * 65.0;
        let right_x = mid_p[0] + rx * 65.0;
        let right_z = mid_p[2] + rz * 65.0;

        // Without set_course_zones, automatic curvature raises the inside of the arc.
        let mut auto_only = Field::new(&raw, 7);
        auto_only.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let auto_left = auto_only.height(left_x, left_z);
        let auto_right = auto_only.height(right_x, right_z);

        // With set_course_zones, explicit CutSide::Left takes full priority over auto curvature.
        let mut overridden = Field::new(&raw, 7);
        overridden.set_course_zones(&course);
        overridden.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let ov_left = overridden.height(left_x, left_z);
        let ov_right = overridden.height(right_x, right_z);

        assert!(
            ov_left > ov_right + 15.0,
            "explicit CutSide::Left should raise left ({ov_left:.2}) > right ({ov_right:.2}) + 15 m (auto was left {auto_left:.2}, right {auto_right:.2})"
        );
        assert!(
            (ov_left - ov_right) > (auto_left - auto_right) + 10.0,
            "explicit override should decisively shift bias over auto curvature"
        );
    }

    #[test]
    fn penguin_pass_and_generated_mountain_keep_bank_tan_and_no_steps_with_auto_sidehill() {
        let courses = [
            Course::penguin_pass(),
            generate(&RouteSpec::new(
                "mountain",
                11,
                10_000.0,
                Terrain::Preset(TerrainPreset::Mountain),
            ))
            .expect("mountain")
            .course()
            .clone(),
        ];
        for course in &courses {
            let mut raw = Vec::new();
            let mut d = 0.0;
            while d < course.length_m() {
                let pos = course.position_at(d);
                raw.push([pos[0], pos[1] + 0.08, pos[2]]);
                d += 2.0;
            }
            raw.push({
                let pos = course.position_at(0.0);
                [pos[0], pos[1] + 0.08, pos[2]]
            });
            let mut field = Field::new(&raw, 7);
            field.set_course_zones(course);
            field.use_relief_reach(Theme::builtin().relief, 7, 512.0);

            // Check BANK_TAN slope cap along the road.
            let mut d = 0.0;
            while d < course.length_m() {
                let p = course.position_at(d);
                let t = course.tangent_at(d);
                let mut rx = -t[2];
                let mut rz = t[0];
                let span = rx.hypot(rz).max(1.0e-4);
                rx /= span;
                rz /= span;
                for step in 0..=16 {
                    let offset = relief::FLAT_M + step as f32 * 3.0;
                    for sign in [-1.0_f32, 1.0] {
                        let x = p[0] + rx * sign * offset;
                        let z = p[2] + rz * sign * offset;
                        let h = field.height_exact(x, z);
                        let (dist, road_y, _) = field.road_inputs(x, z);
                        let allowance = (dist - relief::FLAT_M).max(0.0) * relief::BANK_TAN + 0.05;
                        assert!(
                            (h - road_y).abs() <= allowance,
                            "{} BANK_TAN violated at d={d:.0} offset={offset:.1}: delta {:.2} > {allowance:.2}",
                            course.name(),
                            (h - road_y).abs()
                        );
                    }
                }
                d += 120.0;
            }

            // Check zero terrain steps along 3 transects through the course.
            let origin = course.position_at(course.length_m() * 0.25);
            for (x0, z0, dx, dz) in [
                (origin[0], origin[2], 1.0_f32, 0.0_f32),
                (origin[0], origin[2], 0.0, 1.0),
                (origin[0] - 300.0, origin[2] - 300.0, 0.7, 0.7),
            ] {
                let mut prev = field.height(x0, z0);
                for step in 1..600 {
                    let x = x0 + dx * step as f32;
                    let z = z0 + dz * step as f32;
                    let h = field.height(x, z);
                    let jump = (h - prev).abs();
                    assert!(
                        jump <= 2.5,
                        "{} step of {jump:.2} m at ({x:.0}, {z:.0})",
                        course.name()
                    );
                    prev = h;
                }
            }
        }
    }
}
