//! Sightline table storage, queries, and terrain-ray geometry.
//!
//! The bake lives in `pp-world-mesh`. This module stores the baked bits and
//! answers run-time visibility. Distances along the route are travel-order
//! meters: a reversed course is baked in its own travel direction, so
//! "ahead" is increasing distance. See Step 10 in
//! `docs/performance-decisions.md`.

/// Farthest a sightline ray is tested, in meters.
pub const SIGHTLINE_LIMIT_M: f32 = 2560.0;

/// Height-grid cell and ray sample spacing, in meters.
pub const SIGHTLINE_GRID_M: f32 = 16.0;

/// Spacing of baked viewpoints along the route, in meters.
pub const SIGHTLINE_VIEW_STEP_M: f32 = 128.0;

/// Route length of one road target cell, in meters.
pub const SIGHTLINE_ROAD_CELL_M: f32 = 64.0;

/// Eye height above the road at a viewpoint, in meters.
pub const SIGHTLINE_EYE_M: f32 = 3.0;

/// Road-target height above the road, in meters.
pub const SIGHTLINE_ROAD_TARGET_M: f32 = 2.0;

/// How far behind the rider [`SightlineTable::visible`] unions viewpoints.
pub const SIGHTLINE_BEHIND_M: f32 = 128.0;

/// How far ahead of the rider [`SightlineTable::visible`] unions viewpoints.
pub const SIGHTLINE_AHEAD_M: f32 = 256.0;

/// First and last stretch of a ray that terrain cannot block, in meters.
const RAY_IGNORE_M: f32 = 32.0;

/// Ground this far above the ray blocks it, in meters.
const RAY_BLOCK_M: f32 = 1.0;

/// Regular height samples used by [`SightlineGrid::ray_clear`].
///
/// Sample `(0, 0)` sits at [`Self::origin`]. `heights` is row-major with `x`
/// changing fastest: index `z * width + x`.
#[derive(Debug, Clone, PartialEq)]
pub struct SightlineGrid {
    /// World XZ of sample `(0, 0)`, in meters.
    pub origin: [f32; 2],
    /// Spacing between neighbouring samples, in meters.
    pub cell_m: f32,
    /// Sample count along +X.
    pub width: usize,
    /// Sample count along +Z.
    pub depth: usize,
    /// Heights in meters, length `width * depth`.
    pub heights: Vec<f32>,
}

impl Default for SightlineGrid {
    fn default() -> Self {
        Self {
            origin: [0.0, 0.0],
            cell_m: SIGHTLINE_GRID_M,
            width: 0,
            depth: 0,
            heights: Vec::new(),
        }
    }
}

impl SightlineGrid {
    /// Build a grid. `heights` must hold `width * depth` samples.
    #[must_use]
    pub fn new(
        origin: [f32; 2],
        cell_m: f32,
        width: usize,
        depth: usize,
        heights: Vec<f32>,
    ) -> Self {
        Self {
            origin,
            cell_m,
            width,
            depth,
            heights,
        }
    }

    /// Bilinear height at world `(x, z)`, clamped to the grid edge.
    ///
    /// An empty grid returns `0`.
    #[must_use]
    pub fn height_at(&self, x: f32, z: f32) -> f32 {
        if self.width == 0 || self.depth == 0 || self.cell_m <= 0.0 {
            return 0.0;
        }
        let max_x = (self.width - 1) as f32;
        let max_z = (self.depth - 1) as f32;
        let gx = ((x - self.origin[0]) / self.cell_m).clamp(0.0, max_x);
        let gz = ((z - self.origin[1]) / self.cell_m).clamp(0.0, max_z);
        let x0 = gx.floor() as usize;
        let z0 = gz.floor() as usize;
        let x1 = (x0 + 1).min(self.width - 1);
        let z1 = (z0 + 1).min(self.depth - 1);
        let tx = gx - x0 as f32;
        let tz = gz - z0 as f32;
        let h00 = self.sample(x0, z0);
        let h10 = self.sample(x1, z0);
        let h01 = self.sample(x0, z1);
        let h11 = self.sample(x1, z1);
        let h0 = h00 + (h10 - h00) * tx;
        let h1 = h01 + (h11 - h01) * tx;
        h0 + (h1 - h0) * tz
    }

    /// True when terrain does not hide `to` from `from`.
    ///
    /// The ray is false beyond [`SIGHTLINE_LIMIT_M`] of horizontal distance.
    /// Samples run every [`SIGHTLINE_GRID_M`] along the horizontal ray and
    /// skip the first and last 32 m. Ground more than 1 m above the ray
    /// blocks it. Trees and buildings are ignored.
    #[must_use]
    pub fn ray_clear(&self, from: [f32; 3], to: [f32; 3]) -> bool {
        let dx = to[0] - from[0];
        let dz = to[2] - from[2];
        let horiz = (dx * dx + dz * dz).sqrt();
        if horiz > SIGHTLINE_LIMIT_M {
            return false;
        }
        if horiz <= 2.0 * RAY_IGNORE_M {
            return true;
        }
        let start = RAY_IGNORE_M;
        let end = horiz - RAY_IGNORE_M;
        let mut travelled = start;
        while travelled <= end {
            let t = travelled / horiz;
            let x = from[0] + dx * t;
            let z = from[2] + dz * t;
            let ray_y = from[1] + (to[1] - from[1]) * t;
            if self.height_at(x, z) > ray_y + RAY_BLOCK_M {
                return false;
            }
            travelled += SIGHTLINE_GRID_M;
        }
        true
    }

    fn sample(&self, x: usize, z: usize) -> f32 {
        let i = z.saturating_mul(self.width).saturating_add(x);
        self.heights.get(i).copied().unwrap_or(0.0)
    }
}

/// What one bit in a [`SightlineTable`] refers to.
///
/// Several sample points may share one target (two landmark heights, many
/// river samples). The baker ORs those hits into the same bit.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SightlineTarget {
    /// Midpoint of road cell `cell` (64 m of route). Road cells occupy the
    /// first targets in the table, in order.
    Road {
        /// Zero-based road cell along the route.
        cell: usize,
    },
    /// Landmark site `index`.
    Landmark(usize),
    /// Bridge `index`.
    Bridge(usize),
    /// Gallery piece `index`.
    Gallery(usize),
    /// The start arch.
    Arch,
    /// River `index`.
    River(usize),
}

/// Compact bitset stored as `Vec<u64>`.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct SightlineBits {
    words: Vec<u64>,
    len: usize,
}

impl SightlineBits {
    /// Empty bitset of `len` bits, all clear.
    #[must_use]
    pub fn new(len: usize) -> Self {
        let words = len.div_ceil(64);
        Self {
            words: vec![0; words],
            len,
        }
    }

    /// Number of bits.
    #[must_use]
    pub fn len(&self) -> usize {
        self.len
    }

    /// True when the bitset holds no bits.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    /// True when bit `index` is set. Out of range is false.
    #[must_use]
    pub fn get(&self, index: usize) -> bool {
        if index >= self.len {
            return false;
        }
        let word = index / 64;
        let bit = index % 64;
        self.words
            .get(word)
            .is_some_and(|w| w & (1_u64 << bit) != 0)
    }

    /// Set bit `index`. Out of range is ignored.
    pub fn set(&mut self, index: usize) {
        if index >= self.len {
            return;
        }
        let word = index / 64;
        let bit = index % 64;
        if let Some(w) = self.words.get_mut(word) {
            *w |= 1_u64 << bit;
        }
    }

    /// Set every bit that is set in `other`. Extra bits in `other` are ignored.
    pub fn union(&mut self, other: &Self) {
        let n = self.words.len().min(other.words.len());
        for i in 0..n {
            self.words[i] |= other.words[i];
        }
    }

    /// Indices of set bits, in increasing order.
    pub fn iter(&self) -> impl Iterator<Item = usize> + '_ {
        SightlineBitIter {
            bits: self,
            next: 0,
        }
    }
}

struct SightlineBitIter<'a> {
    bits: &'a SightlineBits,
    next: usize,
}

impl Iterator for SightlineBitIter<'_> {
    type Item = usize;

    fn next(&mut self) -> Option<Self::Item> {
        while self.next < self.bits.len {
            let i = self.next;
            self.next += 1;
            if self.bits.get(i) {
                return Some(i);
            }
        }
        None
    }
}

/// One baked viewpoint: visibility bits and the farthest visible target.
#[derive(Debug, Clone, PartialEq)]
pub struct SightlineViewpoint {
    /// One bit per target in the parent table.
    pub bits: SightlineBits,
    /// Distance to the farthest visible target, in meters.
    pub reach_m: f32,
}

/// Union of viewpoint bits around the rider, plus the largest `reach_m`.
#[derive(Debug, Clone, PartialEq)]
pub struct SightlineView {
    bits: SightlineBits,
    reach_m: f32,
}

impl Default for SightlineView {
    fn default() -> Self {
        Self {
            bits: SightlineBits::new(0),
            reach_m: 0.0,
        }
    }
}

impl SightlineView {
    /// True when target index `target` is visible in this window.
    #[must_use]
    pub fn contains(&self, target: usize) -> bool {
        self.bits.get(target)
    }

    /// True when any road cell overlapping `[lo, hi]` is visible.
    ///
    /// On a closed lap, `lo > hi` means the span wraps the seam.
    #[must_use]
    pub fn any_in_span(&self, table: &SightlineTable, lo: f32, hi: f32) -> bool {
        table
            .road_targets_in_span(lo, hi)
            .any(|target| self.contains(target))
    }

    /// Largest `reach_m` among the viewpoints that formed this view.
    #[must_use]
    pub fn reach_m(&self) -> f32 {
        self.reach_m
    }
}

/// Baked visibility from viewpoints along one course.
///
/// Road cells are the first targets, in order. An empty table answers every
/// lookup with no visibility and zero reach.
#[derive(Debug, Clone, PartialEq)]
pub struct SightlineTable {
    lap_m: f32,
    closed: bool,
    view_step_m: f32,
    targets: Vec<SightlineTarget>,
    viewpoints: Vec<SightlineViewpoint>,
    road_cells: usize,
    landmark_of: Vec<usize>,
    bridge_of: Vec<usize>,
    gallery_of: Vec<usize>,
    river_of: Vec<usize>,
    arch_of: Option<usize>,
}

impl Default for SightlineTable {
    fn default() -> Self {
        Self {
            lap_m: 0.0,
            closed: false,
            view_step_m: SIGHTLINE_VIEW_STEP_M,
            targets: Vec::new(),
            viewpoints: Vec::new(),
            road_cells: 0,
            landmark_of: Vec::new(),
            bridge_of: Vec::new(),
            gallery_of: Vec::new(),
            river_of: Vec::new(),
            arch_of: None,
        }
    }
}

impl SightlineTable {
    /// Build a table the baker has filled.
    ///
    /// `targets` lists road cells first, in cell order, then every other
    /// target. Each viewpoint's bits should be as long as `targets`.
    #[must_use]
    pub fn new(
        lap_m: f32,
        closed: bool,
        view_step_m: f32,
        targets: Vec<SightlineTarget>,
        viewpoints: Vec<SightlineViewpoint>,
    ) -> Self {
        let mut table = Self {
            lap_m,
            closed,
            view_step_m: if view_step_m > 0.0 {
                view_step_m
            } else {
                SIGHTLINE_VIEW_STEP_M
            },
            targets,
            viewpoints,
            road_cells: 0,
            landmark_of: Vec::new(),
            bridge_of: Vec::new(),
            gallery_of: Vec::new(),
            river_of: Vec::new(),
            arch_of: None,
        };
        table.index_targets();
        table
    }

    /// Lap length in travel-order meters.
    #[must_use]
    pub fn lap_m(&self) -> f32 {
        self.lap_m
    }

    /// True when the course is a closed loop.
    #[must_use]
    pub fn closed(&self) -> bool {
        self.closed
    }

    /// Spacing of baked viewpoints, in meters.
    #[must_use]
    pub fn view_step_m(&self) -> f32 {
        self.view_step_m
    }

    /// Target list. Road cells occupy the first [`Self::road_cells`] entries.
    #[must_use]
    pub fn targets(&self) -> &[SightlineTarget] {
        &self.targets
    }

    /// Number of baked viewpoints.
    #[must_use]
    pub fn viewpoint_count(&self) -> usize {
        self.viewpoints.len()
    }

    /// Travel distance of viewpoint `index`, in meters.
    #[must_use]
    pub fn viewpoint_m(&self, index: usize) -> Option<f32> {
        (index < self.viewpoints.len()).then_some(index as f32 * self.view_step_m)
    }

    /// Baked bits and reach at viewpoint `index`.
    #[must_use]
    pub fn viewpoint(&self, index: usize) -> Option<&SightlineViewpoint> {
        self.viewpoints.get(index)
    }

    /// How many leading targets are road cells.
    #[must_use]
    pub fn road_cells(&self) -> usize {
        self.road_cells
    }

    /// Target index of the road cell that contains `distance_m`.
    #[must_use]
    pub fn road_target(&self, distance_m: f32) -> Option<usize> {
        if self.road_cells == 0 {
            return None;
        }
        let d = self.wrap_distance(distance_m)?;
        let cell = (d / SIGHTLINE_ROAD_CELL_M).floor() as usize;
        if cell < self.road_cells {
            Some(cell)
        } else {
            Some(self.road_cells - 1)
        }
    }

    /// Road target indices whose cells overlap the span `[lo, hi]`.
    ///
    /// On a closed lap, `lo > hi` walks from `lo` across the seam to `hi`.
    pub fn road_targets_in_span(&self, lo: f32, hi: f32) -> impl Iterator<Item = usize> + '_ {
        let ranges = self.span_cell_ranges(lo, hi);
        ranges
            .into_iter()
            .flatten()
            .flat_map(|(start, end)| start..end)
    }

    /// Target index for `target`, or `None` when the table has no such bit.
    #[must_use]
    pub fn target_of(&self, target: SightlineTarget) -> Option<usize> {
        match target {
            SightlineTarget::Road { cell } => {
                if cell < self.road_cells {
                    Some(cell)
                } else {
                    None
                }
            }
            SightlineTarget::Landmark(i) => lookup_index(&self.landmark_of, i),
            SightlineTarget::Bridge(i) => lookup_index(&self.bridge_of, i),
            SightlineTarget::Gallery(i) => lookup_index(&self.gallery_of, i),
            SightlineTarget::Arch => self.arch_of,
            SightlineTarget::River(i) => lookup_index(&self.river_of, i),
        }
    }

    /// Visibility from `rider_m`: union of viewpoints 128 m behind to 256 m
    /// ahead, wrapping on a closed loop.
    ///
    /// Always includes the nearest viewpoint when the table has any. An empty
    /// table returns an empty view with zero reach.
    #[must_use]
    pub fn visible(&self, rider_m: f32) -> SightlineView {
        if self.viewpoints.is_empty() {
            return SightlineView {
                bits: SightlineBits::new(self.targets.len()),
                reach_m: 0.0,
            };
        }
        let rider = self.normalize_rider(rider_m);
        let mut bits = SightlineBits::new(self.targets.len());
        let mut reach_m = 0.0_f32;
        let mut any = false;
        for (i, viewpoint) in self.viewpoints.iter().enumerate() {
            if self.viewpoint_in_window(i, rider) {
                bits.union(&viewpoint.bits);
                reach_m = reach_m.max(viewpoint.reach_m);
                any = true;
            }
        }
        if !any {
            let nearest = self.nearest_viewpoint(rider);
            if let Some(viewpoint) = self.viewpoints.get(nearest) {
                bits.union(&viewpoint.bits);
                reach_m = viewpoint.reach_m;
            }
        }
        SightlineView { bits, reach_m }
    }

    fn index_targets(&mut self) {
        self.road_cells = 0;
        self.landmark_of.clear();
        self.bridge_of.clear();
        self.gallery_of.clear();
        self.river_of.clear();
        self.arch_of = None;
        for (index, target) in self.targets.iter().copied().enumerate() {
            match target {
                SightlineTarget::Road { cell } if cell == self.road_cells && index == cell => {
                    self.road_cells += 1;
                }
                SightlineTarget::Road { .. } => {}
                SightlineTarget::Landmark(i) => store_index(&mut self.landmark_of, i, index),
                SightlineTarget::Bridge(i) => store_index(&mut self.bridge_of, i, index),
                SightlineTarget::Gallery(i) => store_index(&mut self.gallery_of, i, index),
                SightlineTarget::Arch => self.arch_of = Some(index),
                SightlineTarget::River(i) => store_index(&mut self.river_of, i, index),
            }
        }
    }

    fn wrap_distance(&self, distance_m: f32) -> Option<f32> {
        if self.closed {
            if self.lap_m <= 0.0 {
                return None;
            }
            Some(distance_m.rem_euclid(self.lap_m))
        } else if distance_m < 0.0 || (self.lap_m > 0.0 && distance_m > self.lap_m) {
            None
        } else {
            Some(distance_m)
        }
    }

    fn normalize_rider(&self, rider_m: f32) -> f32 {
        if self.closed && self.lap_m > 0.0 {
            rider_m.rem_euclid(self.lap_m)
        } else {
            rider_m
        }
    }

    fn viewpoint_distance(&self, index: usize) -> f32 {
        index as f32 * self.view_step_m
    }

    fn viewpoint_in_window(&self, index: usize, rider: f32) -> bool {
        let view = self.viewpoint_distance(index);
        if self.closed && self.lap_m > 0.0 {
            let ahead = (view - rider).rem_euclid(self.lap_m);
            ahead <= SIGHTLINE_AHEAD_M || ahead >= self.lap_m - SIGHTLINE_BEHIND_M
        } else {
            view >= rider - SIGHTLINE_BEHIND_M && view <= rider + SIGHTLINE_AHEAD_M
        }
    }

    fn nearest_viewpoint(&self, rider: f32) -> usize {
        let mut best = 0;
        let mut best_d = f32::MAX;
        for i in 0..self.viewpoints.len() {
            let view = self.viewpoint_distance(i);
            let d = if self.closed && self.lap_m > 0.0 {
                let ahead = (view - rider).rem_euclid(self.lap_m);
                ahead.min(self.lap_m - ahead)
            } else {
                (view - rider).abs()
            };
            if d < best_d {
                best_d = d;
                best = i;
            }
        }
        best
    }

    fn span_cell_ranges(&self, lo: f32, hi: f32) -> [Option<(usize, usize)>; 2] {
        if self.road_cells == 0 {
            return [None, None];
        }
        if self.closed && self.lap_m > 0.0 && lo > hi {
            let a = self.cells_overlapping(lo, self.lap_m);
            let b = self.cells_overlapping(0.0, hi);
            return [a, b];
        }
        let (start, end) = if lo <= hi { (lo, hi) } else { (hi, lo) };
        [self.cells_overlapping(start, end), None]
    }

    fn cells_overlapping(&self, lo: f32, hi: f32) -> Option<(usize, usize)> {
        if self.road_cells == 0 {
            return None;
        }
        let mut a = lo;
        let mut b = hi;
        if !self.closed {
            a = a.max(0.0);
            if self.lap_m > 0.0 {
                b = b.min(self.lap_m);
            }
        } else if self.lap_m > 0.0 {
            a = a.clamp(0.0, self.lap_m);
            b = b.clamp(0.0, self.lap_m);
        }
        if a > b {
            return None;
        }
        let last = self.road_cells - 1;
        let start = ((a / SIGHTLINE_ROAD_CELL_M).floor() as usize).min(last);
        let end_cell = if b <= a {
            start
        } else {
            // A span that ends on a cell boundary does not enter the next cell.
            let raw = (b / SIGHTLINE_ROAD_CELL_M).floor() as usize;
            let on_boundary = (b / SIGHTLINE_ROAD_CELL_M).fract() == 0.0 && b > a;
            if on_boundary {
                raw.saturating_sub(1)
            } else {
                raw
            }
            .min(last)
        };
        Some((start, end_cell + 1))
    }
}

/// Fill single-cell road gaps from the original bits.
///
/// A hidden road cell whose two neighbours were visible becomes visible.
/// Neighbours wrap when `closed`. Later fills do not cascade: each decision
/// reads the bits as they were on entry.
pub fn fill_road_gaps(bits: &mut SightlineBits, road_cells: usize, closed: bool) {
    if road_cells == 0 {
        return;
    }
    let original = bits.clone();
    for cell in 0..road_cells {
        if original.get(cell) {
            continue;
        }
        let prev = if cell == 0 {
            if closed && road_cells > 1 {
                road_cells - 1
            } else {
                continue;
            }
        } else {
            cell - 1
        };
        let next = if cell + 1 == road_cells {
            if closed && road_cells > 1 {
                0
            } else {
                continue;
            }
        } else {
            cell + 1
        };
        if original.get(prev) && original.get(next) {
            bits.set(cell);
        }
    }
}

fn store_index(map: &mut Vec<usize>, key: usize, index: usize) {
    if key >= map.len() {
        map.resize(key + 1, usize::MAX);
    }
    map[key] = index;
}

fn lookup_index(map: &[usize], key: usize) -> Option<usize> {
    map.get(key).copied().filter(|&i| i != usize::MAX)
}

#[cfg(test)]
#[path = "sightline_tests.rs"]
mod tests;
