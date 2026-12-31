//! Centreline queries for a road that folds back on itself.
//!
//! The nearest sample is what the terrain conforms to. A second leg within
//! reach imposes a ceiling, so a higher hairpin cannot lift the ground
//! through the road below it.

use std::collections::HashMap;

const CELL_M: f32 = 16.0;

/// Consecutive centreline samples grouped for coarse reach tests in
/// [`RoadIndex::blend_heights`].
const BLOCK_LEN: usize = 32;

/// Distance subtracted from a block's distance lower bound before squaring so
/// float rounding never skips a block that could hold a contributing sample.
const BLOCK_MARGIN_M: f32 = 0.01;

/// Coarse groups in [`RoadIndex::blend_heights`] before per-block reach tests.
const SUPER_BLOCK_LEN: usize = 16;

struct RoadBlock {
    cx: f32,
    cz: f32,
    radius: f32,
    start: usize,
    len: usize,
}

struct RoadSuperBlock {
    first: usize,
    len: usize,
    cx: f32,
    cz: f32,
    radius: f32,
}

/// Samples of a centreline, indexed on the ground plane.
pub struct RoadIndex {
    samples: Vec<[f32; 3]>,
    bank_sin: Vec<f32>,
    cells: HashMap<(i32, i32), Vec<u32>>,
    blocks: Vec<RoadBlock>,
    super_blocks: Vec<RoadSuperBlock>,
}

impl RoadIndex {
    /// Index `samples` as `[x, y, z]` metres.
    #[must_use]
    pub fn build(samples: &[[f32; 3]]) -> Self {
        let mut cells: HashMap<(i32, i32), Vec<u32>> = HashMap::new();
        for (index, sample) in samples.iter().enumerate() {
            let key = (cell_of(sample[0]), cell_of(sample[2]));
            cells
                .entry(key)
                .or_default()
                .push(u32::try_from(index).unwrap_or(u32::MAX));
        }
        let mut blocks = Vec::new();
        let mut start = 0_usize;
        while start < samples.len() {
            let len = (samples.len() - start).min(BLOCK_LEN);
            let slice = &samples[start..start + len];
            let count = len as f32;
            let cx = slice.iter().map(|s| s[0]).sum::<f32>() / count;
            let cz = slice.iter().map(|s| s[2]).sum::<f32>() / count;
            let mut radius = 0.0_f32;
            for sample in slice {
                let dx = sample[0] - cx;
                let dz = sample[2] - cz;
                radius = radius.max((dx * dx + dz * dz).sqrt());
            }
            blocks.push(RoadBlock {
                cx,
                cz,
                radius,
                start,
                len,
            });
            start += len;
        }
        let mut super_blocks = Vec::new();
        let mut at = 0_usize;
        while at < blocks.len() {
            let len = (blocks.len() - at).min(SUPER_BLOCK_LEN);
            let slice = &blocks[at..at + len];
            let count = len as f32;
            let cx = slice.iter().map(|block| block.cx).sum::<f32>() / count;
            let cz = slice.iter().map(|block| block.cz).sum::<f32>() / count;
            let mut radius = 0.0_f32;
            for block in slice {
                let reach = block.radius + (block.cx - cx).hypot(block.cz - cz);
                radius = radius.max(reach);
            }
            super_blocks.push(RoadSuperBlock {
                first: at,
                len,
                cx,
                cz,
                radius,
            });
            at += len;
        }
        Self {
            samples: samples.to_vec(),
            bank_sin: Vec::new(),
            cells,
            blocks,
            super_blocks,
        }
    }

    /// Per-sample `sin(bank_rad)` for camber-aware roadbed height. Cleared when lengths differ.
    pub fn set_banks(&mut self, bank_rad: &[f32]) {
        if bank_rad.len() == self.samples.len() {
            self.bank_sin = bank_rad.iter().map(|b| b.sin()).collect();
        } else {
            self.bank_sin.clear();
        }
    }

    /// Vertical shift of the road bed under banked asphalt (`+` raises terrain at `x`,`z`).
    #[must_use]
    pub fn bank_height_offset(&self, x: f32, z: f32) -> f32 {
        if self.bank_sin.len() != self.samples.len() || self.samples.len() < 2 {
            return 0.0;
        }
        let Some(best_i) = self.nearest_sample_index(x, z, 20.0) else {
            return 0.0;
        };
        let sin_b = self.bank_sin[best_i];
        if sin_b.abs() < 1.0e-5 {
            return 0.0;
        }
        let prev = best_i.saturating_sub(1);
        let next = (best_i + 1).min(self.samples.len() - 1);
        let dx = self.samples[next][0] - self.samples[prev][0];
        let dz = self.samples[next][2] - self.samples[prev][2];
        let len = dx.hypot(dz);
        if len < 1.0e-4 {
            return 0.0;
        }
        let fx = dx / len;
        let fz = dz / len;
        let right_x = -fz;
        let right_z = fx;
        let center = self.samples[best_i];
        let vx = x - center[0];
        let vz = z - center[2];
        let lateral = vx * right_x + vz * right_z;
        let dist = vx.hypot(vz);
        let fade = 1.0 - crate::relief::smoothstep(crate::relief::FLAT_M, 18.0, dist);
        -lateral.clamp(-4.6, 4.6) * sin_b * fade
    }

    fn nearest_sample_index(&self, x: f32, z: f32, radius_m: f32) -> Option<usize> {
        if !x.is_finite() || !z.is_finite() || !radius_m.is_finite() || radius_m < 0.0 {
            return None;
        }
        let radius_sq = radius_m * radius_m;
        let r = (radius_m / CELL_M).ceil() as i32;
        let cx = cell_of(x);
        let cz = cell_of(z);
        let mut best_d_sq = radius_sq;
        let mut best_i = None;
        for iz in (cz - r)..=(cz + r) {
            for ix in (cx - r)..=(cx + r) {
                let Some(bucket) = self.cells.get(&(ix, iz)) else {
                    continue;
                };
                for &index in bucket {
                    let idx = index as usize;
                    let Some(sample) = self.samples.get(idx) else {
                        continue;
                    };
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let d2 = dx * dx + dz * dz;
                    if d2 <= best_d_sq {
                        best_d_sq = d2;
                        best_i = Some(idx);
                    }
                }
            }
        }
        best_i
    }

    fn sphere_may_reach(&self, center_d2: f32, radius: f32, limit_sqrt: f32) -> bool {
        let r_eff = radius + BLOCK_MARGIN_M;
        let max_center = limit_sqrt + r_eff;
        center_d2 <= max_center * max_center
    }

    /// Smooth road height. `(distance_m, tight_y, wide_y)`.
    ///
    /// Both heights are Gaussians over every sample, so neither has a cutoff
    /// and neither jumps when the closest leg changes. Blocks that are out of
    /// reach of the query are skipped; visiting order and arithmetic for the
    /// remaining samples are unchanged, so the result matches a full scan.
    #[must_use]
    pub fn blend_heights(&self, x: f32, z: f32) -> Option<(f32, f32, f32)> {
        if self.samples.is_empty() {
            return None;
        }
        let mut best_d = f32::MAX;
        let mut best_y = 0.0_f32;
        let mut near_w = 0.0_f32;
        let mut near_y = 0.0_f32;
        let mut far_w = 0.0_f32;
        let mut far_y = 0.0_f32;
        let inv_near = 1.0 / (2.0 * 10.0 * 10.0);
        let inv_far = 1.0 / (2.0 * 55.0 * 55.0);
        let mut pass1_upper = f32::MAX;
        for block in &self.blocks {
            let first = &self.samples[block.start];
            let dx = first[0] - x;
            let dz = first[2] - z;
            let d2 = dx * dx + dz * dz;
            if d2 < pass1_upper {
                pass1_upper = d2;
            }
        }
        let pass1_limit_sqrt = pass1_upper.sqrt();
        for super_block in &self.super_blocks {
            let sdx = super_block.cx - x;
            let sdz = super_block.cz - z;
            let super_d2 = sdx * sdx + sdz * sdz;
            if !self.sphere_may_reach(super_d2, super_block.radius, pass1_limit_sqrt) {
                continue;
            }
            for block in &self.blocks[super_block.first..super_block.first + super_block.len] {
                let dx = block.cx - x;
                let dz = block.cz - z;
                let center_d2 = dx * dx + dz * dz;
                if !self.sphere_may_reach(center_d2, block.radius, pass1_limit_sqrt) {
                    continue;
                }
                for sample in &self.samples[block.start..block.start + block.len] {
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let d2 = dx * dx + dz * dz;
                    if d2 < best_d {
                        best_d = d2;
                        best_y = sample[1];
                    }
                }
            }
        }
        if (-best_d * inv_far).exp() == 0.0_f32 {
            return Some((best_d.sqrt(), best_y, best_y));
        }
        // A sample this much farther than the closest one weighs under 1e-7
        // of it in the wide blend, and less in the tight one. Skipping it
        // saves two `exp` calls and moves no height.
        let reach = best_d + 96_800.0;
        let tight_reach = best_d + 3_200.0;
        let reach_limit_sqrt = reach.sqrt();
        for super_block in &self.super_blocks {
            let sdx = super_block.cx - x;
            let sdz = super_block.cz - z;
            let super_d2 = sdx * sdx + sdz * sdz;
            if !self.sphere_may_reach(super_d2, super_block.radius, reach_limit_sqrt) {
                continue;
            }
            for block in &self.blocks[super_block.first..super_block.first + super_block.len] {
                let dx = block.cx - x;
                let dz = block.cz - z;
                let center_d2 = dx * dx + dz * dz;
                if !self.sphere_may_reach(center_d2, block.radius, reach_limit_sqrt) {
                    continue;
                }
                for (offset, sample) in self.samples[block.start..block.start + block.len]
                    .iter()
                    .enumerate()
                {
                    let index = block.start + offset;
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let d2 = dx * dx + dz * dz;
                    if d2 > reach {
                        continue;
                    }
                    if d2 <= tight_reach {
                        let wn = (-d2 * inv_near).exp();
                        near_w += wn;
                        near_y += wn * sample[1];
                    }
                    // Samples are 1 to 2 m apart and the wide blend is 55 m across,
                    // so every fourth sample carries it.
                    if index % 4 == 0 {
                        let wf = (-d2 * inv_far).exp();
                        far_w += wf;
                        far_y += wf * sample[1];
                    }
                }
            }
        }
        let wide = if far_w > 1.0e-20 {
            far_y / far_w
        } else {
            best_y
        };
        let tight = if near_w > 1.0e-20 {
            near_y / near_w
        } else {
            wide
        };
        Some((best_d.sqrt(), tight, wide))
    }

    /// Closest sample on the whole centreline, as `(distance_m, height_m)`.
    #[must_use]
    pub fn nearest_anywhere(&self, x: f32, z: f32) -> Option<(f32, f32)> {
        let mut best_d = f32::MAX;
        let mut best_y = 0.0;
        for sample in &self.samples {
            let dx = sample[0] - x;
            let dz = sample[2] - z;
            let d = dx * dx + dz * dz;
            if d < best_d {
                best_d = d;
                best_y = sample[1];
            }
        }
        (best_d < 1.0e20).then_some((best_d.sqrt(), best_y))
    }

    /// A nearby sample, searched sparsely. Used when the point is far from every road.
    #[must_use]
    pub fn rough_nearest(&self, x: f32, z: f32) -> Option<(f32, f32)> {
        if self.samples.is_empty() {
            return None;
        }
        let stride = (self.samples.len() / 500).max(1);
        let mut best_i = 0_usize;
        let mut best_d = f32::MAX;
        let mut index = 0_usize;
        while index < self.samples.len() {
            let sample = self.samples[index];
            let dx = sample[0] - x;
            let dz = sample[2] - z;
            let d = dx * dx + dz * dz;
            if d < best_d {
                best_d = d;
                best_i = index;
            }
            index += stride;
        }
        let start = best_i.saturating_sub(stride);
        let end = (best_i + stride + 1).min(self.samples.len());
        let mut best_y = self.samples[best_i][1];
        for sample in &self.samples[start..end] {
            let dx = sample[0] - x;
            let dz = sample[2] - z;
            let d = dx * dx + dz * dz;
            if d < best_d {
                best_d = d;
                best_y = sample[1];
            }
        }
        Some((best_d.sqrt(), best_y))
    }

    /// Closest sample within `radius_m`, as `(distance_m, height_m)`.
    #[must_use]
    pub fn nearest(&self, x: f32, z: f32, radius_m: f32) -> Option<(f32, f32)> {
        let mut best_d = radius_m;
        let mut best_y = 0.0;
        let mut found = false;
        self.visit_within(x, z, radius_m, |distance, height| {
            if !found || distance < best_d {
                best_d = distance;
                best_y = height;
                found = true;
            }
        });
        found.then_some((best_d, best_y))
    }

    /// Closest point-to-segment distance on the centreline within `radius_m`.
    #[must_use]
    pub fn nearest_segment_distance(&self, x: f32, z: f32, radius_m: f32) -> Option<f32> {
        self.nearest_segment_deck(x, z, radius_m)
            .map(|(dist, _, _, _)| dist)
    }

    /// Closest point on any centreline segment within `radius_m`:
    /// `(distance_m, bed_y, signed_lateral_m, bank_sin)`.
    ///
    /// `bed_y` is linearly interpolated along the closest segment, `signed_lateral_m` is
    /// positive to the rider's right (`flat_right`), and `bank_sin` is `Some(sin(bank_rad))`
    /// when [`Self::set_banks`] was called with matching sample count.
    #[must_use]
    pub fn nearest_segment_deck(
        &self,
        x: f32,
        z: f32,
        radius_m: f32,
    ) -> Option<(f32, f32, f32, Option<f32>)> {
        if self.samples.is_empty()
            || !x.is_finite()
            || !z.is_finite()
            || !radius_m.is_finite()
            || radius_m < 0.0
        {
            return None;
        }
        let search = radius_m + 4.0;
        let radius_sq = radius_m * radius_m;
        let min_x = cell_of(x - search);
        let max_x = cell_of(x + search);
        let min_z = cell_of(z - search);
        let max_z = cell_of(z + search);
        let mut best_d_sq = f32::MAX;
        let mut best_hit: Option<(usize, usize, f32, f32, f32)> = None;
        let gap_guard_sq = 6.0_f32 * 6.0_f32;
        let mut consider = |a: usize, b: usize| {
            let (d_sq, t, px, pz) = segment_project(x, z, a, b, &self.samples, gap_guard_sq);
            if d_sq < best_d_sq {
                best_d_sq = d_sq;
                best_hit = Some((a, b, t, px, pz));
            }
        };
        for iz in min_z..=max_z {
            for ix in min_x..=max_x {
                let Some(bucket) = self.cells.get(&(ix, iz)) else {
                    continue;
                };
                for &index in bucket {
                    let idx = index as usize;
                    if idx > 0 {
                        consider(idx - 1, idx);
                    }
                    if idx + 1 < self.samples.len() {
                        consider(idx, idx + 1);
                    }
                }
            }
        }
        let (a, b, t, px, pz) = best_hit?;
        if best_d_sq > radius_sq {
            return None;
        }
        let sa = self.samples[a];
        let sb = self.samples[b];
        let bed_y = sa[1] + (sb[1] - sa[1]) * t;
        let dx = sb[0] - sa[0];
        let dz = sb[2] - sa[2];
        let len = dx.hypot(dz);
        let signed_lateral = if len > 1.0e-5 {
            let right_x = -dz / len;
            let right_z = dx / len;
            (x - px) * right_x + (z - pz) * right_z
        } else {
            0.0
        };
        let bank_sin = (self.bank_sin.len() == self.samples.len())
            .then(|| self.bank_sin[a] + (self.bank_sin[b] - self.bank_sin[a]) * t);
        Some((best_d_sq.sqrt(), bed_y, signed_lateral, bank_sin))
    }

    /// Every sample within `radius_m`. `visit` receives distance and height.
    pub fn visit_within(&self, x: f32, z: f32, radius_m: f32, mut visit: impl FnMut(f32, f32)) {
        if !x.is_finite() || !z.is_finite() || !radius_m.is_finite() || radius_m < 0.0 {
            return;
        }
        let radius_sq = radius_m * radius_m;
        let min_x = cell_of(x - radius_m);
        let max_x = cell_of(x + radius_m);
        let min_z = cell_of(z - radius_m);
        let max_z = cell_of(z + radius_m);
        for iz in min_z..=max_z {
            for ix in min_x..=max_x {
                let Some(bucket) = self.cells.get(&(ix, iz)) else {
                    continue;
                };
                for &index in bucket {
                    let Some(sample) = self.samples.get(index as usize) else {
                        continue;
                    };
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let distance_sq = dx * dx + dz * dz;
                    if distance_sq <= radius_sq {
                        visit(distance_sq.sqrt(), sample[1]);
                    }
                }
            }
        }
    }

    #[cfg(test)]
    fn pass2_samples_examined(&self, x: f32, z: f32) -> usize {
        if self.samples.is_empty() {
            return 0;
        }
        let mut best_d = f32::MAX;
        let mut pass1_upper = f32::MAX;
        for block in &self.blocks {
            let first = &self.samples[block.start];
            let dx = first[0] - x;
            let dz = first[2] - z;
            let d2 = dx * dx + dz * dz;
            if d2 < pass1_upper {
                pass1_upper = d2;
            }
        }
        let pass1_limit_sqrt = pass1_upper.sqrt();
        for super_block in &self.super_blocks {
            let sdx = super_block.cx - x;
            let sdz = super_block.cz - z;
            let super_d2 = sdx * sdx + sdz * sdz;
            if !self.sphere_may_reach(super_d2, super_block.radius, pass1_limit_sqrt) {
                continue;
            }
            for block in &self.blocks[super_block.first..super_block.first + super_block.len] {
                let dx = block.cx - x;
                let dz = block.cz - z;
                let center_d2 = dx * dx + dz * dz;
                if !self.sphere_may_reach(center_d2, block.radius, pass1_limit_sqrt) {
                    continue;
                }
                for sample in &self.samples[block.start..block.start + block.len] {
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let d2 = dx * dx + dz * dz;
                    if d2 < best_d {
                        best_d = d2;
                    }
                }
            }
        }
        if (-best_d / (2.0 * 55.0 * 55.0)).exp() == 0.0_f32 {
            return 0;
        }
        let reach = best_d + 96_800.0;
        let reach_limit_sqrt = reach.sqrt();
        let mut examined = 0_usize;
        for super_block in &self.super_blocks {
            let sdx = super_block.cx - x;
            let sdz = super_block.cz - z;
            let super_d2 = sdx * sdx + sdz * sdz;
            if !self.sphere_may_reach(super_d2, super_block.radius, reach_limit_sqrt) {
                continue;
            }
            for block in &self.blocks[super_block.first..super_block.first + super_block.len] {
                let dx = block.cx - x;
                let dz = block.cz - z;
                let center_d2 = dx * dx + dz * dz;
                if !self.sphere_may_reach(center_d2, block.radius, reach_limit_sqrt) {
                    continue;
                }
                for sample in &self.samples[block.start..block.start + block.len] {
                    let dx = sample[0] - x;
                    let dz = sample[2] - z;
                    let d2 = dx * dx + dz * dz;
                    if d2 <= reach {
                        examined += 1;
                    }
                }
            }
        }
        examined
    }
}

/// Ground height following one leg. Matches the single-road blend: the bed
/// sits 0.4 m under the ribbon inside 5.2 m, then eases out to `free` by 42 m.
#[must_use]
pub fn conform_height(distance_m: f32, road_y: f32, free: f32) -> f32 {
    if distance_m <= 5.2 {
        return road_y - 0.4;
    }
    // A shallow bank. The old 0.55 rise, on a coarse quad, stood up as a spike.
    let allowance = (distance_m - 5.2) * 0.28;
    let capped = free.clamp(road_y - allowance, road_y + allowance);
    let blend = smoothstep(5.2, 70.0, distance_m);
    (road_y - 0.4) + (capped - (road_y - 0.4)) * blend
}

/// Ceiling from one leg. `None` inside the road bed, where [`conform_height`]
/// already owns the surface. Outside it, the ground may not rise through the
/// deck of this leg.
#[must_use]
pub fn leg_cap(distance_m: f32, road_y: f32) -> Option<f32> {
    if distance_m <= 5.0 {
        return None;
    }
    Some(road_y - 0.02 + (distance_m - 5.0) * 1.8)
}

fn cell_of(value: f32) -> i32 {
    (value / CELL_M).floor() as i32
}

fn segment_project(
    x: f32,
    z: f32,
    a: usize,
    b: usize,
    samples: &[[f32; 3]],
    gap_guard_sq: f32,
) -> (f32, f32, f32, f32) {
    let ax = samples[a][0];
    let az = samples[a][2];
    let bx = samples[b][0];
    let bz = samples[b][2];
    let abx = bx - ax;
    let abz = bz - az;
    let ab_len_sq = abx * abx + abz * abz;
    if ab_len_sq > gap_guard_sq {
        return (f32::MAX, 0.0, ax, az);
    }
    if ab_len_sq < 1.0e-12 {
        let dx = x - ax;
        let dz = z - az;
        return (dx * dx + dz * dz, 0.0, ax, az);
    }
    let t = ((x - ax) * abx + (z - az) * abz) / ab_len_sq;
    let t = t.clamp(0.0, 1.0);
    let px = ax + abx * t;
    let pz = az + abz * t;
    let dx = x - px;
    let dz = z - pz;
    (dx * dx + dz * dz, t, px, pz)
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[cfg(test)]
#[path = "roadbed_tests.rs"]
mod tests;
