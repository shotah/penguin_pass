//! Which chunks should be loaded around the rider.

use std::cmp::Ordering;
use std::collections::HashSet;

use crate::{ChunkCoord, ChunkGrid, Route, WorldError};

/// How far a chunk behind the rider can be and still load before a chunk
/// ahead of it, in meters. Within this gap the chunk in front wins.
const AHEAD_BIAS_M: f64 = 32.0;

/// Distances and per-frame budgets for [`ChunkPlanner`].
///
/// Distances are meters. The defaults suit a rider at the 80 km/h descent
/// cap, a view of a few hundred meters, and a 128 m chunk.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PlannerConfig {
    /// Radius around the rider that is loaded in every direction, in meters.
    ///
    /// The rider can see sideways across a valley and back down a switchback,
    /// so this is a circle, not a wedge. Default: 512 m, four 128 m chunks.
    pub near_radius_m: f64,
    /// How far along the route, ahead of the rider, the road corridor is
    /// loaded, in meters.
    ///
    /// Default: 1280 m, ten chunks. At 80 km/h (22.22 m/s) that is 57.6 s of
    /// road, and 768 m of it sits past the 512 m view circle, about 34.6 s of
    /// time to build a chunk before it is on screen. The 150 m of road that
    /// must already be resident stays well inside this window.
    pub lookahead_m: f64,
    /// How far along the route, behind the rider, the road corridor is
    /// loaded, in meters.
    ///
    /// Default: 256 m, two chunks. On the default near radius this is already
    /// inside the view circle on a straight; it still covers the road
    /// immediately behind when the near radius is smaller, and on a hairpin
    /// where the path distance leaves the circle.
    pub lookbehind_m: f64,
    /// Half-width of the road corridor, in meters, measured from the centerline.
    ///
    /// Default: 96 m. That reaches the neighbouring chunk on each side of the
    /// centerline. A 64 m sample step on a 44 m hairpin bows about 11 m off
    /// the chord, which this half-width covers.
    pub corridor_half_width_m: f64,
    /// Extra meters a loaded chunk may sit outside the desired set before it
    /// is unloaded.
    ///
    /// Default: 64 m, half a chunk. A rider oscillating a few meters across a
    /// chunk boundary stays inside this band, so the set does not thrash.
    /// The keep region is the desired region with every radius grown by this
    /// margin.
    pub unload_margin_m: f64,
    /// Maximum chunks [`ChunkPlanner::update`] may load in one call.
    ///
    /// Default: 6. At 60 fps that is 360 chunks per second. The wider default
    /// window adds more chunks per crossing; six per frame fills it before the
    /// rider arrives at 80 km/h.
    pub max_loads_per_update: usize,
    /// Maximum chunks [`ChunkPlanner::update`] may unload in one call.
    ///
    /// Default: 6, matching the load budget so a teleport sheds old chunks
    /// as fast as it admits new ones.
    pub max_unloads_per_update: usize,
}

impl Default for PlannerConfig {
    fn default() -> Self {
        Self::from_view_distance_m(1024)
    }
}

impl PlannerConfig {
    /// Ride streaming window from Settings → View distance (metres).
    #[must_use]
    pub fn from_view_distance_m(view_distance_m: u16) -> Self {
        let near_radius_m = f64::from(view_distance_m);
        let lookahead_m = (near_radius_m * 1.5).clamp(512.0, 2560.0);
        let lookbehind_m = (near_radius_m * 0.25).clamp(128.0, 256.0);
        Self {
            near_radius_m,
            lookahead_m,
            lookbehind_m,
            corridor_half_width_m: 96.0,
            unload_margin_m: 64.0,
            max_loads_per_update: 6,
            max_unloads_per_update: 6,
        }
    }

    /// Closed-course scenery keep window around `rider_m`, in meters.
    ///
    /// Matches the historical Godot `closed_path_keep_window`: lookbehind and
    /// lookahead, plus the unload margin, plus a pad of
    /// `min(192, near_radius * 0.25)`. The window may fall outside `[0, lap)`.
    #[must_use]
    pub fn closed_path_keep_window(&self, rider_m: f64) -> (f64, f64) {
        const CLOSED_SCENERY_PAD_M: f64 = 192.0;
        let pad = CLOSED_SCENERY_PAD_M.min(self.near_radius_m * 0.25);
        (
            rider_m - self.lookbehind_m - self.unload_margin_m - pad,
            rider_m + self.lookahead_m + self.unload_margin_m + pad,
        )
    }

    fn validate(self) -> Result<Self, WorldError> {
        for (field, value) in [
            ("near_radius_m", self.near_radius_m),
            ("lookahead_m", self.lookahead_m),
            ("lookbehind_m", self.lookbehind_m),
            ("corridor_half_width_m", self.corridor_half_width_m),
            ("unload_margin_m", self.unload_margin_m),
        ] {
            if !value.is_finite() || value < 0.0 {
                return Err(WorldError::Config { field });
            }
        }
        Ok(self)
    }
}

const ENDLESS_HAZE_START_CAP_M: f32 = 600.0;
const ENDLESS_HAZE_END_CAP_M: f32 = 2_500.0;
const ENDLESS_HAZE_END_FLOOR_M: f32 = 420.0;

/// Distance haze for endless rides from Settings → View distance (metres).
///
/// Returns `(haze_start_m, haze_end_m)` for the terrain shader.
#[must_use]
pub fn endless_haze(view_distance_m: u16) -> (f32, f32) {
    let view = f32::from(view_distance_m);
    let haze_end = (view * 1.40).clamp(ENDLESS_HAZE_END_FLOOR_M, ENDLESS_HAZE_END_CAP_M);
    let haze_start = (haze_end * 0.56)
        .min(ENDLESS_HAZE_START_CAP_M)
        .min(view * 0.78);
    (haze_start, haze_end)
}

/// Distance haze for closed-course terrain and horizon peaks from field radius.
///
/// Returns `(haze_start_m, haze_end_m)` for the terrain shader.
#[must_use]
pub fn world_haze(haze_radius_m: f32) -> (f32, f32) {
    (haze_radius_m * 0.45, haze_radius_m * 0.80)
}

/// Chunks to spawn and chunks to free after one planner step.
///
/// [`ChunkPlanner::update`] has already recorded both lists. The caller must
/// spawn `load` and free `unload` before the next call; the planner will not
/// ask again.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChunkDelta {
    /// Chunks to create, nearest first. The rider's own chunk is first when
    /// it is in this list.
    pub load: Vec<ChunkCoord>,
    /// Chunks to free, farthest from the rider first.
    pub unload: Vec<ChunkCoord>,
}

/// Streaming set of loaded chunks.
///
/// Call [`Self::prime`] once on the load screen, then [`Self::update`] once
/// per frame with the rider's distance along the route. Both calls sample
/// the route only inside the lookahead, lookbehind, and unload margin. The
/// number of samples does not grow with the length of the route.
#[derive(Debug, Clone)]
pub struct ChunkPlanner {
    grid: ChunkGrid,
    config: PlannerConfig,
    loaded: Vec<ChunkCoord>,
    desired: HashSet<ChunkCoord>,
    keep: HashSet<ChunkCoord>,
    pending: usize,
    focus: Focus,
    offsets: Vec<f64>,
    samples: Vec<[f64; 2]>,
    ordered: Vec<ChunkCoord>,
}

#[derive(Debug, Clone, Copy)]
struct Focus {
    x: f64,
    z: f64,
    forward_x: f64,
    forward_z: f64,
    chunk: ChunkCoord,
}

impl Default for Focus {
    fn default() -> Self {
        Self {
            x: 0.0,
            z: 0.0,
            forward_x: 1.0,
            forward_z: 0.0,
            chunk: ChunkCoord::new(0, 0),
        }
    }
}

impl Default for ChunkPlanner {
    /// Default 128 m grid and [`PlannerConfig::default`].
    fn default() -> Self {
        Self::from_parts(ChunkGrid::default(), PlannerConfig::default())
    }
}

impl ChunkPlanner {
    /// Planner for `grid` using `config`.
    ///
    /// Returns [`WorldError::Config`] when a distance is negative or not finite.
    pub fn try_new(grid: ChunkGrid, config: PlannerConfig) -> Result<Self, WorldError> {
        Ok(Self::from_parts(grid, config.validate()?))
    }

    fn from_parts(grid: ChunkGrid, config: PlannerConfig) -> Self {
        Self {
            grid,
            config,
            loaded: Vec::with_capacity(1024),
            desired: HashSet::with_capacity(1024),
            keep: HashSet::with_capacity(1024),
            pending: 0,
            focus: Focus::default(),
            offsets: Vec::with_capacity(64),
            samples: Vec::with_capacity(64),
            ordered: Vec::with_capacity(1024),
        }
    }

    /// Grid this planner queries.
    #[must_use]
    pub const fn grid(&self) -> &ChunkGrid {
        &self.grid
    }

    /// Config copied in at construction.
    #[must_use]
    pub const fn config(&self) -> &PlannerConfig {
        &self.config
    }

    /// Chunks currently treated as loaded, in [`ChunkCoord`] order.
    pub fn loaded(&self) -> impl Iterator<Item = ChunkCoord> + '_ {
        self.loaded.iter().copied()
    }

    /// Whether `coord` is in the loaded set.
    #[must_use]
    pub fn is_loaded(&self, coord: ChunkCoord) -> bool {
        self.loaded.binary_search(&coord).is_ok()
    }

    /// Desired chunks that are not loaded yet.
    #[must_use]
    pub const fn pending_count(&self) -> usize {
        self.pending
    }

    /// Drop every loaded chunk and the last desired set.
    ///
    /// The caller frees any chunk it had spawned. The next [`Self::update`]
    /// starts from an empty world.
    pub fn reset(&mut self) {
        self.loaded.clear();
        self.desired.clear();
        self.keep.clear();
        self.pending = 0;
        self.focus = Focus::default();
    }

    /// Replace planner distances; rebuild desired/keep on the next [`Self::update`] or [`Self::prime`].
    ///
    /// Chunks already marked loaded stay until they fall outside the new keep set.
    pub fn set_config(&mut self, config: PlannerConfig) -> Result<(), WorldError> {
        self.config = config.validate()?;
        Ok(())
    }

    /// Exact number of [`Route::position_at`] calls made by one [`Self::update`]
    /// or [`Self::prime`].
    ///
    /// The step is half the chunk edge. The window is the lookahead and the
    /// lookbehind, each extended by the unload margin so hysteresis does not
    /// need a second pass over the route. The count is
    ///
    /// ```text
    /// 1 + ceil(lookahead / step) + ceil(lookbehind / step) + 2 * ceil(margin / step)
    /// ```
    ///
    /// and does not depend on the route length. The default config samples
    /// the route 27 times.
    #[must_use]
    pub fn route_samples_per_update(&self) -> usize {
        let step = sample_step_m(self.grid.edge_m());
        let margin = extent_steps(self.config.unload_margin_m, step);
        1 + extent_steps(self.config.lookahead_m, step)
            + extent_steps(self.config.lookbehind_m, step)
            + margin
            + margin
    }

    /// Load the full desired set for the load screen, ignoring budgets.
    ///
    /// Replaces the loaded set with every chunk the rider needs at
    /// `rider_distance_m`. The returned list is that set in load priority
    /// order: the rider's chunk, then nearer chunks, with a chunk ahead of
    /// the rider preferred to a chunk behind it when their distances are
    /// within 32 m. Any chunk previously loaded and absent from the list
    /// must be freed by the caller.
    #[must_use]
    pub fn prime(&mut self, route: &impl Route, rider_distance_m: f64) -> Vec<ChunkCoord> {
        self.rebuild(route, rider_distance_m);
        self.fill_ordered();
        self.loaded.clear();
        self.loaded.extend(self.ordered.iter().copied());
        self.loaded.sort_unstable();
        self.loaded.dedup();
        self.pending = 0;
        self.ordered.clone()
    }

    /// After [`Self::prime`], mark only the chunks that were uploaded into the scene.
    ///
    /// The next [`Self::update`] calls return the rest of the primed set in
    /// `load` until the ride window is complete.
    pub fn seed_loaded_subset(&mut self, present: &[ChunkCoord]) {
        self.loaded.clear();
        for &coord in present {
            self.loaded_insert(coord);
        }
        self.recompute_pending();
    }

    /// Advance the loaded set for the rider at `rider_distance_m`.
    ///
    /// Computes the desired set, then loads at most `max_loads_per_update`
    /// missing chunks (priority order) and unloads at most
    /// `max_unloads_per_update` chunks that have fallen outside the desired
    /// set by at least `unload_margin_m` (farthest first). Those chunks are
    /// recorded immediately.
    ///
    /// A large jump in `rider_distance_m` does not panic and does not drop
    /// the budgets. Later calls finish the loads and unloads.
    ///
    /// On a loop, lookahead and lookbehind wrap at the lap length. On an
    /// open route, distances below 0 clamp to the start.
    #[must_use]
    pub fn update(&mut self, route: &impl Route, rider_distance_m: f64) -> ChunkDelta {
        self.rebuild(route, rider_distance_m);
        let load = self.collect_loads();
        let unload = self.collect_unloads();
        for coord in &unload {
            self.loaded_remove(*coord);
        }
        for coord in &load {
            self.loaded_insert(*coord);
        }
        self.recompute_pending();
        ChunkDelta { load, unload }
    }

    fn rebuild(&mut self, route: &impl Route, rider_distance_m: f64) {
        let length = loop_length(route.length_m());
        let anchor = anchor_distance(rider_distance_m, length);
        let step = sample_step_m(self.grid.edge_m());
        let lookahead = self.config.lookahead_m;
        let lookbehind = self.config.lookbehind_m;
        let margin = self.config.unload_margin_m;

        self.offsets.clear();
        self.offsets.push(0.0);
        push_extent(lookahead, step, 1.0, 0.0, &mut self.offsets);
        push_extent(margin, step, 1.0, lookahead, &mut self.offsets);
        push_extent(lookbehind, step, -1.0, 0.0, &mut self.offsets);
        push_extent(margin, step, -1.0, lookbehind, &mut self.offsets);
        self.offsets.sort_unstable_by(f64::total_cmp);

        self.samples.clear();
        for offset in &self.offsets {
            let distance = distance_at(anchor, *offset, length);
            self.samples.push(finite_xz(route.position_at(distance)));
        }
        debug_assert_eq!(self.samples.len(), self.route_samples_per_update());

        self.focus = focus_from(&self.offsets, &self.samples, self.grid);
        self.desired.clear();
        self.keep.clear();

        let grid = self.grid;
        let half = self.config.corridor_half_width_m;
        let rider = self.focus;
        grid.visit_circle(rider.x, rider.z, self.config.near_radius_m, |coord| {
            let _ = self.desired.insert(coord);
        });
        grid.visit_circle(
            rider.x,
            rider.z,
            self.config.near_radius_m + margin,
            |coord| {
                let _ = self.keep.insert(coord);
            },
        );

        let segments = self.offsets.len().saturating_sub(1);
        for index in 0..segments {
            let start_offset = self.offsets[index];
            let end_offset = self.offsets[index + 1];
            let start = self.samples[index];
            let end = self.samples[index + 1];
            grid.visit_capsule(start[0], start[1], end[0], end[1], half + margin, |coord| {
                let _ = self.keep.insert(coord);
            });
            if in_window(start_offset, lookbehind, lookahead)
                && in_window(end_offset, lookbehind, lookahead)
            {
                grid.visit_capsule(start[0], start[1], end[0], end[1], half, |coord| {
                    let _ = self.desired.insert(coord);
                });
            }
        }

        let _ = self.desired.insert(self.focus.chunk);
        self.keep.extend(self.desired.iter().copied());
        debug_assert!(self.desired.iter().all(|coord| self.keep.contains(coord)));
    }

    fn fill_ordered(&mut self) {
        self.ordered.clear();
        self.ordered.extend(self.desired.iter().copied());
        let grid = self.grid;
        let focus = self.focus;
        self.ordered
            .sort_unstable_by(|left, right| load_ordering(*left, *right, grid, focus));
    }

    fn collect_loads(&mut self) -> Vec<ChunkCoord> {
        self.fill_ordered();
        let budget = self.config.max_loads_per_update;
        let mut load = Vec::new();
        for coord in &self.ordered {
            if load.len() == budget {
                break;
            }
            if self.loaded.binary_search(coord).is_err() {
                load.push(*coord);
            }
        }
        load
    }

    fn collect_unloads(&self) -> Vec<ChunkCoord> {
        let mut unload = Vec::new();
        for coord in &self.loaded {
            if !self.keep.contains(coord) {
                unload.push(*coord);
            }
        }
        let grid = self.grid;
        let focus = self.focus;
        unload.sort_unstable_by(|left, right| unload_ordering(*left, *right, grid, focus));
        unload.truncate(self.config.max_unloads_per_update);
        unload
    }

    fn loaded_insert(&mut self, coord: ChunkCoord) {
        if let Err(index) = self.loaded.binary_search(&coord) {
            self.loaded.insert(index, coord);
        }
    }

    fn loaded_remove(&mut self, coord: ChunkCoord) {
        if let Ok(index) = self.loaded.binary_search(&coord) {
            self.loaded.remove(index);
        }
    }

    fn recompute_pending(&mut self) {
        self.pending = self
            .desired
            .iter()
            .filter(|coord| self.loaded.binary_search(coord).is_err())
            .count();
    }
}

fn sample_step_m(edge_m: f64) -> f64 {
    edge_m * 0.5
}

fn extent_steps(extent_m: f64, step_m: f64) -> usize {
    if !extent_m.is_finite() || extent_m <= 0.0 || !step_m.is_finite() || step_m <= 0.0 {
        return 0;
    }
    let steps = (extent_m / step_m).ceil();
    if !steps.is_finite() || steps <= 0.0 {
        return 0;
    }
    if steps >= usize::MAX as f64 {
        return usize::MAX;
    }
    steps as usize
}

fn push_extent(extent: f64, step: f64, sign: f64, base: f64, out: &mut Vec<f64>) {
    let steps = extent_steps(extent, step);
    for index in 1..=steps {
        let mut distance = step * (index as f64);
        if index == steps || distance > extent {
            distance = extent;
        }
        out.push(sign * (base + distance));
    }
}

fn loop_length(length: Option<f64>) -> Option<f64> {
    length.filter(|len| len.is_finite() && *len > 0.0)
}

fn anchor_distance(distance_m: f64, length: Option<f64>) -> f64 {
    if !distance_m.is_finite() {
        return 0.0;
    }
    match length {
        Some(len) => distance_m.rem_euclid(len),
        None => distance_m.max(0.0),
    }
}

fn distance_at(anchor: f64, offset: f64, length: Option<f64>) -> f64 {
    let distance = anchor + offset;
    if !distance.is_finite() {
        return 0.0;
    }
    match length {
        Some(len) => distance.rem_euclid(len),
        None => distance.max(0.0),
    }
}

fn finite_xz(position: [f32; 3]) -> [f64; 2] {
    let x = f64::from(position[0]);
    let z = f64::from(position[2]);
    if x.is_finite() && z.is_finite() {
        [x, z]
    } else {
        [0.0, 0.0]
    }
}

fn in_window(offset: f64, lookbehind_m: f64, lookahead_m: f64) -> bool {
    offset >= -lookbehind_m && offset <= lookahead_m
}

fn focus_from(offsets: &[f64], samples: &[[f64; 2]], grid: ChunkGrid) -> Focus {
    let rider_index = offsets
        .iter()
        .position(|offset| offset.abs() <= 1e-9)
        .unwrap_or(0);
    let rider = samples.get(rider_index).copied().unwrap_or([0.0, 0.0]);
    let mut forward = (1.0, 0.0);
    let mut found_ahead = false;
    let mut best_ahead = f64::MAX;
    let mut best_behind = f64::MIN;
    let mut behind = (1.0, 0.0);
    let mut found_behind = false;
    for (offset, sample) in offsets.iter().zip(samples.iter()) {
        if *offset > 1e-9 && *offset < best_ahead {
            best_ahead = *offset;
            forward = unit_xz(sample[0] - rider[0], sample[1] - rider[1]);
            found_ahead = true;
        } else if *offset < -1e-9 && (!found_behind || *offset > best_behind) {
            best_behind = *offset;
            behind = unit_xz(rider[0] - sample[0], rider[1] - sample[1]);
            found_behind = true;
        }
    }
    if !found_ahead && found_behind {
        forward = behind;
    }
    Focus {
        x: rider[0],
        z: rider[1],
        forward_x: forward.0,
        forward_z: forward.1,
        chunk: grid.coord_at(rider[0], rider[1]),
    }
}

fn unit_xz(x: f64, z: f64) -> (f64, f64) {
    let len_sq = x * x + z * z;
    if len_sq > 1e-12 {
        let len = len_sq.sqrt();
        (x / len, z / len)
    } else {
        (1.0, 0.0)
    }
}

fn center_distance(coord: ChunkCoord, grid: ChunkGrid, focus: Focus) -> f64 {
    let [x, z] = grid.center_m(coord);
    let dx = x - focus.x;
    let dz = z - focus.z;
    (dx * dx + dz * dz).sqrt()
}

fn priority_score(coord: ChunkCoord, grid: ChunkGrid, focus: Focus) -> f64 {
    let [x, z] = grid.center_m(coord);
    let dx = x - focus.x;
    let dz = z - focus.z;
    let distance = (dx * dx + dz * dz).sqrt();
    if dx * focus.forward_x + dz * focus.forward_z >= 0.0 {
        distance
    } else {
        distance + AHEAD_BIAS_M
    }
}

fn load_ordering(left: ChunkCoord, right: ChunkCoord, grid: ChunkGrid, focus: Focus) -> Ordering {
    let left_rank = u8::from(left != focus.chunk);
    let right_rank = u8::from(right != focus.chunk);
    left_rank
        .cmp(&right_rank)
        .then_with(|| {
            priority_score(left, grid, focus).total_cmp(&priority_score(right, grid, focus))
        })
        .then_with(|| left.x.cmp(&right.x))
        .then_with(|| left.z.cmp(&right.z))
}

fn unload_ordering(left: ChunkCoord, right: ChunkCoord, grid: ChunkGrid, focus: Focus) -> Ordering {
    center_distance(right, grid, focus)
        .total_cmp(&center_distance(left, grid, focus))
        .then_with(|| right.x.cmp(&left.x))
        .then_with(|| right.z.cmp(&left.z))
}

#[cfg(test)]
#[path = "planner_tests.rs"]
mod tests;
