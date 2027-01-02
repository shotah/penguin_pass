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
        if self.fjord_basin.is_empty() {
            self.bias_nx = 0;
            self.bias_nz = 0;
        }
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

    fn rasterize_interior_mask(&self, course: &Course) -> Vec<f32> {
        let length = course.length_m();
        let n = ((length / 20.0).ceil() as usize).clamp(32, 1024);
        let mut poly = Vec::with_capacity(n);
        for i in 0..n {
            let d = length * (i as f64) / (n as f64);
            let p = course.position_at(d);
            poly.push((p[0], p[2]));
        }
        let nx = self.nx.max(1);
        let nz = self.nz.max(1);
        let mut mask = vec![0.0_f32; (nx * nz) as usize];
        let pn = poly.len();
        if pn < 3 {
            return mask;
        }
        let mut min_x = f32::INFINITY;
        let mut max_x = f32::NEG_INFINITY;
        let mut min_z = f32::INFINITY;
        let mut max_z = f32::NEG_INFINITY;
        for &(px, pz) in &poly {
            min_x = min_x.min(px);
            max_x = max_x.max(px);
            min_z = min_z.min(pz);
            max_z = max_z.max(pz);
        }
        let cell = self.cell;
        let origin_x = self.origin_x;
        let origin_z = self.origin_z;
        let min_gx = ((min_x - origin_x) / cell).floor() as i32;
        let max_gx = ((max_x - origin_x) / cell).ceil() as i32;
        for gz in 0..nz {
            let z = origin_z + gz as f32 * cell;
            if z < min_z || z > max_z {
                continue;
            }
            let mut crossings = Vec::new();
            let mut j = pn - 1;
            for i in 0..pn {
                let (xi, zi) = poly[i];
                let (xj, zj) = poly[j];
                if (zi > z) != (zj > z) {
                    let x_cross = (xj - xi) * (z - zi) / ((zj - zi) + 1.0e-12) + xi;
                    crossings.push(x_cross);
                }
                j = i;
            }
            crossings.sort_by(|a, b| a.total_cmp(b));
            let row = (gz * nx) as usize;
            let start_gx = min_gx.clamp(0, nx - 1);
            let end_gx = max_gx.clamp(0, nx - 1);
            let mut cross_idx = 0;
            let mut inside = crossings.len() % 2 == 1;
            for gx in 0..nx {
                let x = origin_x + gx as f32 * cell;
                while cross_idx < crossings.len() && crossings[cross_idx] <= x {
                    inside = !inside;
                    cross_idx += 1;
                }
                if gx > end_gx {
                    break;
                }
                if gx >= start_gx && inside {
                    mask[row + gx as usize] = 1.0;
                }
            }
        }
        mask
    }

    fn rebake_surface_if_already_baked(&mut self) {
        if self.surface_nx > 1
            && self.surface_nz > 1
            && !self.surface.is_empty()
            && let Some(reach_m) = self.baked_reach_m
        {
            self.bake_surface(reach_m);
        }
    }

    fn sample_grid_mask(&self, grid: &[f32], x: f32, z: f32) -> f32 {
        if grid.is_empty() || self.nx < 2 || self.nz < 2 {
            return 0.0;
        }
        let fx = (x - self.origin_x) / self.cell;
        let fz = (z - self.origin_z) / self.cell;
        let x0 = fx.floor() as i32;
        let z0 = fz.floor() as i32;
        if x0 < 0 || z0 < 0 || x0 + 1 >= self.nx || z0 + 1 >= self.nz {
            return 0.0;
        }
        let tx = fx - x0 as f32;
        let tz = fz - z0 as f32;
        let nx = self.nx as usize;
        let row0 = z0 as usize * nx + x0 as usize;
        let row1 = row0 + nx;
        let a = grid[row0] + (grid[row0 + 1] - grid[row0]) * tx;
        let b = grid[row1] + (grid[row1 + 1] - grid[row1]) * tx;
        (a + (b - a) * tz).clamp(0.0, 1.0)
    }

    /// Pre-bake an interior drowned fjord basin mask for closed coastal fjord rings.
    ///
    /// Inside the closed loop polygon (past the protected road shoulder), terrain
    /// plunges steeply down to `water_y - 14.0 m` so the fjord water table fills
    /// the drowned valley while inland cliffs outside the loop remain untouched.
    pub fn set_fjord_basin(&mut self, course: &Course, water_y: f32) {
        if !course.is_closed() || !water_y.is_finite() || course.length_m() <= 10.0 {
            self.fjord_basin.clear();
            self.fjord_basin_water_y = None;
            return;
        }
        self.fjord_basin = self.rasterize_interior_mask(course);
        self.fjord_basin_water_y = Some(water_y);
        self.rebake_surface_if_already_baked();
        self.refresh_branch_road_elevations();
    }

    /// Pre-bake a flat interior dry-lake salt playa floor for closed salt-pan loops.
    ///
    /// Inside the closed loop polygon (past the protected road shoulder), terrain
    /// eases smoothly down from the shoreline or mesa shelf onto a vast mirror-flat
    /// evaporite floor at `floor_y` while exterior mesas and cliffs remain untouched.
    pub fn set_playa_basin(&mut self, course: &Course, floor_y: f32) {
        if !course.is_closed() || !floor_y.is_finite() || course.length_m() <= 10.0 {
            self.playa_basin.clear();
            self.playa_basin_y = None;
            return;
        }
        self.playa_basin = self.rasterize_interior_mask(course);
        self.playa_basin_y = Some(floor_y);
        self.rebake_surface_if_already_baked();
        self.refresh_branch_road_elevations();
    }

    /// Pre-bake a sheltered interior harbour water basin mask for closed coastal port loops.
    ///
    /// Inside the closed loop polygon (past the protected road shoulder), low quay
    /// frontages drop crisply into the sheltered harbour basin (`water_y - 6.5 m`) while
    /// elevated inland hillsides ease down gently so town buildings and markets stay dry
    /// above the basin overlook.
    pub fn set_harbour_basin(&mut self, course: &Course, water_y: f32) {
        if !course.is_closed() || !water_y.is_finite() || course.length_m() <= 10.0 {
            self.harbour_basin.clear();
            self.harbour_basin_water_y = None;
            return;
        }
        self.harbour_basin = self.rasterize_interior_mask(course);
        self.harbour_basin_water_y = Some(water_y);
        self.rebake_surface_if_already_baked();
        self.refresh_branch_road_elevations();
    }

    /// True when this field carries a drowned interior fjord water basin.
    #[must_use]
    pub fn has_fjord_basin(&self) -> bool {
        self.fjord_basin_water_y.is_some() && !self.fjord_basin.is_empty()
    }

    /// True when this field carries a flat interior salt-playa basin.
    #[must_use]
    pub fn has_playa_basin(&self) -> bool {
        self.playa_basin_y.is_some() && !self.playa_basin.is_empty()
    }

    /// True when this field carries a sheltered interior harbour water basin.
    #[must_use]
    pub fn has_harbour_basin(&self) -> bool {
        self.harbour_basin_water_y.is_some() && !self.harbour_basin.is_empty()
    }

    pub(crate) fn fjord_basin_at(&self, x: f32, z: f32) -> f32 {
        self.sample_grid_mask(&self.fjord_basin, x, z)
    }

    pub(crate) fn playa_basin_at(&self, x: f32, z: f32) -> f32 {
        self.sample_grid_mask(&self.playa_basin, x, z)
    }

    pub(crate) fn harbour_basin_at(&self, x: f32, z: f32) -> f32 {
        self.sample_grid_mask(&self.harbour_basin, x, z)
    }

    pub(crate) fn with_harbour_basin(
        &self,
        x: f32,
        z: f32,
        dist: f32,
        road_y: f32,
        height: f32,
    ) -> f32 {
        let Some(wy) = self.harbour_basin_water_y else {
            return height;
        };
        let lip_start = relief::FLAT_M + 0.6;
        if dist <= lip_start {
            return height;
        }
        let mask = self.harbour_basin_at(x, z);
        if mask <= 1.0e-3 {
            return height;
        }
        let above_water = (road_y - wy).max(0.0);
        // Low quay stretches (Inner Quay, East Mole, Outer Quay) drop briskly past the
        // quay wall into the harbour basin; elevated hillside stretches (Harbour Steps,
        // Old Town, West Market) ease down gently so waterside buildings stay high and dry.
        let hill_t = relief::smoothstep(10.0, 22.0, above_water);
        let cove_wobble = ((x * 0.011 + z * 0.009).sin() * 6.0
            + (x * 0.025 - z * 0.021).cos() * 2.8)
            * relief::smoothstep(lip_start + 3.0, lip_start + 24.0, dist);
        let past_lip = (dist - lip_start + cove_wobble).max(0.0);
        let slope = 0.56 - 0.24 * hill_t;
        let seabed_y = wy - 6.5;
        let drop_y = (road_y - past_lip * slope).max(seabed_y);
        let shoulder_t = relief::smoothstep(lip_start, lip_start + 6.5, dist);
        let mask_sharp = relief::smoothstep(0.10, 0.55, mask);
        let basin_t = (mask_sharp * shoulder_t).clamp(0.0, 1.0);
        let target = height + (drop_y - height) * basin_t;
        height.min(target)
    }

    pub(crate) fn with_playa_basin(
        &self,
        x: f32,
        z: f32,
        dist: f32,
        road_y: f32,
        height: f32,
    ) -> f32 {
        let Some(floor_y) = self.playa_basin_y else {
            return height;
        };
        let lip_start = relief::FLAT_M + 0.6;
        if dist <= lip_start {
            return height;
        }
        let mask = self.playa_basin_at(x, z);
        if mask <= 1.0e-3 {
            return height;
        }
        // Gentle evaporative micro-undulation on the dry lake bed (±0.10 m) so the
        // basin reads as a vast mirror-flat salt pan without ruler-flat aliasing.
        let micro = (x * 0.0042 + z * 0.0031).sin() * 0.06 + (x * 0.0085 - z * 0.0063).cos() * 0.04;
        let pan_y = floor_y + micro;

        // Low pan shore eases softly down (0.34 slope) so roadside landmarks sit on a
        // natural alkali beach; high Mesa Shelf (>24 m above floor) descends a sculpted
        // sandstone talus escarpment (0.58 slope with broad alluvial fan flutes).
        let above_pan = (road_y - floor_y).max(0.0);
        let shelf_t = relief::smoothstep(18.0, 56.0, above_pan);
        let fan_wobble = ((x * 0.0065 + z * 0.0052).sin() * 14.0
            + (x * 0.014 - z * 0.011).cos() * 6.0)
            * shelf_t
            * relief::smoothstep(lip_start + 4.0, lip_start + 36.0, dist);
        let past_lip = (dist - lip_start + fan_wobble).max(0.0);
        let slope = 0.34 + 0.24 * shelf_t;
        let shore_drop_y = (road_y - past_lip * slope).max(pan_y);

        let shoulder_t = relief::smoothstep(lip_start, lip_start + 8.0, dist);
        let mask_sharp = relief::smoothstep(0.10, 0.55, mask);
        let basin_t = (mask_sharp * shoulder_t).clamp(0.0, 1.0);
        height + (shore_drop_y - height) * basin_t
    }

    pub(crate) fn with_fjord_basin(
        &self,
        x: f32,
        z: f32,
        dist: f32,
        road_y: f32,
        height: f32,
    ) -> f32 {
        let Some(wy) = self.fjord_basin_water_y else {
            return height;
        };
        let lip_start = relief::FLAT_M + 0.6;
        if dist <= lip_start {
            return height;
        }
        let mask = self.fjord_basin_at(x, z);
        if mask <= 1.0e-3 {
            return height;
        }
        // Multi-scale glacial headland spurs, rocky coves, and terraced green benches so the
        // fjord plunge looks like a sculpted Norwegian valley wall rather than a smooth ramp.
        let spur_broad =
            (x * 0.0055 + z * 0.0042).sin() * 24.0 + (x * 0.0091 - z * 0.0068).cos() * 14.0;
        let cove_mid = (x * 0.019 + z * 0.015).sin() * 5.5 + (x * 0.043 - z * 0.037).cos() * 2.5;
        let wobble = (spur_broad * relief::smoothstep(24.0, 120.0, dist) + cove_mid)
            * relief::smoothstep(lip_start + 1.0, lip_start + 20.0, dist);
        let past_lip = (dist - lip_start + wobble).max(0.0);
        // Sculpted terraced fjord slope: ~0.88..1.05 drop so lush green clings to mid-benches
        // while still plunging cleanly into a deep -14 m sapphire fjord basin.
        let slope_var = 0.94 + 0.16 * (x * 0.008 - z * 0.007).sin();
        let bench_step = (past_lip * 0.045).sin() * 4.5 * relief::smoothstep(35.0, 140.0, past_lip);
        let seabed_y = wy - 14.0;
        let wall_drop_y = (road_y - past_lip * slope_var + bench_step).max(seabed_y);
        let shoulder_t = relief::smoothstep(lip_start, lip_start + 6.0, dist);
        let mask_sharp = relief::smoothstep(0.10, 0.55, mask);
        let basin_t = (mask_sharp * shoulder_t).clamp(0.0, 1.0);
        let target = height + (wall_drop_y - height) * basin_t;
        height.min(target)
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
#[path = "zones_tests.rs"]
mod tests;
