//! Godot-free scenery and landmark streaming selector.
//!
//! One item list replaces the separate keep-window tests in closed-course
//! scenery and landmark streaming. See Step 12 in
//! `docs/performance-decisions.md`.

use crate::path_keep::span_overlaps_path_keep_window;
use crate::planner::PlannerConfig;
use crate::shadows::ShadowBounds;
use crate::sightline::{SightlineTable, SightlineView};

/// Rider travel that forces a wanted-set recompute, in meters.
pub const STREAM_RECOMPUTE_M: f64 = 16.0;

/// Seconds a loaded item may stay unwanted before it unloads.
pub const STREAM_UNLOAD_DELAY_S: f64 = 2.0;

/// Keep-window items closer than this load first, in meters.
pub const STREAM_NEAR_FIRST_M: f32 = 400.0;

/// Full-detail road reach, in meters. Rules 1 and 2 only.
pub const STREAM_REACH_ROAD_M: f32 = 512.0;

/// Crowd reach, in meters. Rules 1 and 2 only.
pub const STREAM_REACH_CROWD_M: f32 = 300.0;

/// Landmark, bridge, tunnel, gallery, and arch reach, in meters.
pub const STREAM_REACH_FULL_M: f32 = 2_560.0;

const SIZE_REACH_SCALE: f32 = 300.0;
const SIZE_REACH_MIN_M: f32 = 300.0;
const SIZE_REACH_MAX_M: f32 = 2_560.0;

/// Reach from the largest model dimension: `clamp(300 × dim, 300, 2560)`.
#[must_use]
pub fn reach_for_size(largest_dim_m: f32) -> f32 {
    (SIZE_REACH_SCALE * largest_dim_m).clamp(SIZE_REACH_MIN_M, SIZE_REACH_MAX_M)
}

/// How rule 3 looks up visibility for one item.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StreamTarget {
    /// Rules 1 and 2 only. Used by full-detail road and crowds.
    None,
    /// One sightline-table target index.
    Target(usize),
    /// Any road cell overlapping the item span.
    RoadSpan,
}

/// Why an item is wanted this recompute.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StreamRule {
    /// Pinned for the ride (`always`).
    Always,
    /// Route span overlaps the keep window.
    KeepWindow,
    /// Horizontal distance is within `min(D, reach)`.
    Near,
    /// Visible in the sightline table and within reach.
    Sightline,
}

/// One streamable scenery piece or landmark site.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct StreamItem {
    /// Route span `(lo, hi)` in travel-order meters. `lo > hi` wraps a closed lap.
    pub span: (f64, f64),
    /// Horizontal world box used by the distance rules.
    pub bounds: ShadowBounds,
    /// Item reach, in meters.
    pub reach_m: f32,
    /// Sightline lookup for rule 3.
    pub target: StreamTarget,
    /// Load-order category. Lower values load first after the near keep window.
    pub priority: u8,
    /// Stay resident for the ride (rivers, trough-pinned items).
    pub always: bool,
}

/// Route span from a landmark `reveal_m` to `distance_m`.
///
/// On a closed lap the shorter arc is kept. When that arc crosses the seam
/// the returned pair has `lo > hi`.
#[must_use]
pub fn landmark_route_span(reveal_m: f64, distance_m: f64, lap_m: f64, closed: bool) -> (f64, f64) {
    if !closed || lap_m <= 0.0 {
        return (reveal_m.min(distance_m), reveal_m.max(distance_m));
    }
    let a = reveal_m.rem_euclid(lap_m);
    let b = distance_m.rem_euclid(lap_m);
    let forward = (b - a).rem_euclid(lap_m);
    let backward = (a - b).rem_euclid(lap_m);
    if forward <= backward { (a, b) } else { (b, a) }
}

/// Items wanted by rule 1 only, using `cfg.closed_path_keep_window`.
///
/// On a closed lap `rider_m` is wrapped into `[0, lap)`.
#[must_use]
pub fn startup_wanted(
    items: &[StreamItem],
    rider_m: f64,
    lap_m: f64,
    closed: bool,
    cfg: &PlannerConfig,
) -> Vec<usize> {
    let rider = wrap_rider(rider_m, lap_m, closed);
    let keep = cfg.closed_path_keep_window(rider);
    items
        .iter()
        .enumerate()
        .filter(|(_, item)| item.always || span_in_keep(item.span, keep, lap_m, closed))
        .map(|(index, _)| index)
        .collect()
}

/// Stateful load and unload queues for one closed-course item list.
#[derive(Debug, Clone)]
pub struct StreamSelector {
    items: Vec<StreamItem>,
    lap_m: f64,
    closed: bool,
    loaded: Vec<bool>,
    abandoned: Vec<bool>,
    unwanted_since: Vec<Option<f64>>,
    wanted: Vec<bool>,
    matched: Vec<Option<StreamRule>>,
    load_queue: Vec<usize>,
    unload_queue: Vec<usize>,
    view: SightlineView,
    last_rider_m: Option<f64>,
    last_cfg: Option<PlannerConfig>,
    force: bool,
    flush: bool,
}

impl StreamSelector {
    /// Selector over `items` for a course of length `lap_m`.
    #[must_use]
    pub fn new(items: Vec<StreamItem>, lap_m: f64, closed: bool) -> Self {
        let n = items.len();
        Self {
            items,
            lap_m,
            closed,
            loaded: vec![false; n],
            abandoned: vec![false; n],
            unwanted_since: vec![None; n],
            wanted: vec![false; n],
            matched: vec![None; n],
            load_queue: Vec::new(),
            unload_queue: Vec::new(),
            view: SightlineView::default(),
            last_rider_m: None,
            last_cfg: None,
            force: true,
            flush: false,
        }
    }

    /// Item list in caller order. Queue indices refer to this slice.
    #[must_use]
    pub fn items(&self) -> &[StreamItem] {
        &self.items
    }

    /// Force the next [`Self::update`] to rebuild the wanted set.
    pub fn force(&mut self) {
        self.force = true;
    }

    /// When true, unwanted loaded items unload without the 2 s delay.
    pub fn set_flush(&mut self, flush: bool) {
        self.flush = flush;
        self.force = true;
    }

    /// True while flush mode is on.
    #[must_use]
    pub fn flush(&self) -> bool {
        self.flush
    }

    /// Sightline union from the last recompute.
    #[must_use]
    pub fn view(&self) -> &SightlineView {
        &self.view
    }

    /// Why item `index` was wanted at the last recompute.
    #[must_use]
    pub fn matched_rule(&self, index: usize) -> Option<StreamRule> {
        self.matched.get(index).copied().flatten()
    }

    /// True when item `index` is marked loaded.
    #[must_use]
    pub fn is_loaded(&self, index: usize) -> bool {
        self.loaded.get(index).copied().unwrap_or(false)
    }

    /// Indices waiting to load, already ordered.
    #[must_use]
    pub fn load_queue(&self) -> &[usize] {
        &self.load_queue
    }

    /// Indices waiting to unload.
    #[must_use]
    pub fn unload_queue(&self) -> &[usize] {
        &self.unload_queue
    }

    /// Number of items still waiting to load.
    #[must_use]
    pub fn pending_load_count(&self) -> usize {
        self.load_queue.len()
    }

    /// Number of items still waiting to unload.
    #[must_use]
    pub fn pending_unload_count(&self) -> usize {
        self.unload_queue.len()
    }

    /// Load plus unload queue lengths.
    #[must_use]
    pub fn pending_count(&self) -> usize {
        self.load_queue.len() + self.unload_queue.len()
    }

    /// Mark a successful load. The item leaves the load queue.
    pub fn mark_loaded(&mut self, index: usize) {
        if let Some(flag) = self.loaded.get_mut(index) {
            *flag = true;
        }
        if let Some(since) = self.unwanted_since.get_mut(index) {
            *since = None;
        }
        self.load_queue.retain(|&i| i != index);
    }

    /// Mark a finished unload. The item leaves the unload queue.
    pub fn mark_unloaded(&mut self, index: usize) {
        if let Some(flag) = self.loaded.get_mut(index) {
            *flag = false;
        }
        if let Some(since) = self.unwanted_since.get_mut(index) {
            *since = None;
        }
        self.unload_queue.retain(|&i| i != index);
    }

    /// Give up on item `index`. It is never queued again.
    pub fn abandon(&mut self, index: usize) {
        if let Some(flag) = self.abandoned.get_mut(index) {
            *flag = true;
        }
        if let Some(flag) = self.loaded.get_mut(index) {
            *flag = false;
        }
        self.load_queue.retain(|&i| i != index);
        self.unload_queue.retain(|&i| i != index);
    }

    /// Recompute when the rider has moved 16 m or `cfg` changed, then refresh
    /// unload eligibility from `now_s`.
    ///
    /// `rider_pos` is world `(x, z)`. `D` is `cfg.near_radius_m`. Standing
    /// still still advances the 2 s unload delay.
    pub fn update(
        &mut self,
        rider_m: f64,
        rider_pos: [f32; 2],
        cfg: &PlannerConfig,
        table: &SightlineTable,
        now_s: f64,
    ) {
        let rider_m = wrap_rider(rider_m, self.lap_m, self.closed);
        let moved = self.last_rider_m.is_none_or(|last| {
            travel_delta(last, rider_m, self.lap_m, self.closed) >= STREAM_RECOMPUTE_M
        });
        let cfg_changed = self.last_cfg.is_none_or(|last| last != *cfg);
        if self.force || moved || cfg_changed {
            self.recompute(rider_m, rider_pos, cfg, table);
            self.last_rider_m = Some(rider_m);
            self.last_cfg = Some(*cfg);
            self.force = false;
        }
        self.refresh_unloads(now_s);
    }

    fn recompute(
        &mut self,
        rider_m: f64,
        rider_pos: [f32; 2],
        cfg: &PlannerConfig,
        table: &SightlineTable,
    ) {
        self.view = table.visible(rider_m as f32);
        let keep = cfg.closed_path_keep_window(rider_m);
        let view_d = cfg.near_radius_m as f32;
        let margin = cfg.unload_margin_m as f32;
        self.load_queue.clear();
        for (index, item) in self.items.iter().enumerate() {
            let loaded = self.loaded[index];
            let extra = if loaded { margin } else { 0.0 };
            let rule = match_rule(
                item,
                &SelectQuery {
                    rider_pos,
                    keep,
                    view_d,
                    extra_m: extra,
                    lap_m: self.lap_m,
                    closed: self.closed,
                    table,
                    view: &self.view,
                },
            );
            self.matched[index] = rule;
            self.wanted[index] = rule.is_some();
            if self.wanted[index] {
                self.unwanted_since[index] = None;
                if !loaded && !self.abandoned[index] {
                    self.load_queue.push(index);
                }
            }
        }
        let items = &self.items;
        let matched = &self.matched;
        self.load_queue.sort_by(|&a, &b| {
            load_order_key(items, matched, rider_pos, a)
                .cmp(&load_order_key(items, matched, rider_pos, b))
        });
    }

    fn refresh_unloads(&mut self, now_s: f64) {
        self.unload_queue.clear();
        for index in 0..self.items.len() {
            if !self.loaded[index] || self.items[index].always {
                self.unwanted_since[index] = None;
                continue;
            }
            if self.wanted[index] {
                self.unwanted_since[index] = None;
                continue;
            }
            let since = *self.unwanted_since[index].get_or_insert(now_s);
            if self.flush || now_s - since >= STREAM_UNLOAD_DELAY_S {
                self.unload_queue.push(index);
            }
        }
    }
}

struct SelectQuery<'a> {
    rider_pos: [f32; 2],
    keep: (f64, f64),
    view_d: f32,
    extra_m: f32,
    lap_m: f64,
    closed: bool,
    table: &'a SightlineTable,
    view: &'a SightlineView,
}

fn match_rule(item: &StreamItem, query: &SelectQuery<'_>) -> Option<StreamRule> {
    if item.always {
        return Some(StreamRule::Always);
    }
    if span_in_keep(item.span, query.keep, query.lap_m, query.closed) {
        return Some(StreamRule::KeepWindow);
    }
    let dist = item
        .bounds
        .distance_sq(query.rider_pos[0], query.rider_pos[1])
        .sqrt();
    let near_limit = query.view_d.min(item.reach_m) + query.extra_m;
    if dist <= near_limit {
        return Some(StreamRule::Near);
    }
    if item.target == StreamTarget::None {
        return None;
    }
    let visible = match item.target {
        StreamTarget::None => false,
        StreamTarget::Target(index) => query.view.contains(index),
        StreamTarget::RoadSpan => {
            query
                .view
                .any_in_span(query.table, item.span.0 as f32, item.span.1 as f32)
        }
    };
    if visible && dist <= item.reach_m + query.extra_m {
        Some(StreamRule::Sightline)
    } else {
        None
    }
}

fn span_in_keep(span: (f64, f64), keep: (f64, f64), lap_m: f64, closed: bool) -> bool {
    let (lo, hi) = span;
    if closed && lo > hi {
        return span_overlaps_path_keep_window(lo, lap_m, keep.0, keep.1, lap_m, true)
            || span_overlaps_path_keep_window(0.0, hi, keep.0, keep.1, lap_m, true);
    }
    span_overlaps_path_keep_window(lo, hi, keep.0, keep.1, lap_m, closed)
}

fn load_order_key(
    items: &[StreamItem],
    matched: &[Option<StreamRule>],
    rider_pos: [f32; 2],
    index: usize,
) -> (u8, u8, i32, usize) {
    let item = items[index];
    let dist = item.bounds.distance_sq(rider_pos[0], rider_pos[1]).sqrt();
    let near_keep = matched[index] == Some(StreamRule::KeepWindow) && dist <= STREAM_NEAR_FIRST_M;
    let bucket = if item.always || near_keep { 0 } else { 1 };
    let dist_mm = (dist * 1000.0) as i32;
    (bucket, item.priority, dist_mm, index)
}

fn wrap_rider(rider_m: f64, lap_m: f64, closed: bool) -> f64 {
    if closed && lap_m > 0.0 {
        rider_m.rem_euclid(lap_m)
    } else {
        rider_m
    }
}

fn travel_delta(from_m: f64, to_m: f64, lap_m: f64, closed: bool) -> f64 {
    let delta = (to_m - from_m).abs();
    if closed && lap_m > 0.0 {
        delta.min((lap_m - delta).abs())
    } else {
        delta
    }
}

#[cfg(test)]
#[path = "stream_select_tests.rs"]
mod tests;
