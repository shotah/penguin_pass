//! Ride minimap: sample a [`PathSample`] into world `(x, z)` and fit into a rectangle.
//!
//! North-up: world `+X` is screen `+X`, world `+Z` (north) is screen `-Y`.
//! Paint and HUD layout numbers live in later slices.

use crate::elevation::Pt;
use crate::profile::grade_ramp;
use pp_session::{PathSample, SegmentKind};

/// Maximum distance between samples along the path, in metres.
const SAMPLE_STEP_M: f64 = 16.0;

/// Upper bound on polyline vertices. At [`SAMPLE_STEP_M`], a ~100 km route stays near this cap.
const MAX_SAMPLES: usize = 6_250;

/// Local map window: metres behind the rider along travel.
const WINDOW_BEHIND_M: f64 = 800.0;

/// Local map window: metres ahead of the rider along travel.
const WINDOW_AHEAD_M: f64 = 800.0;

/// Rebuild the sliding window when the rider has moved this far from the build centre.
const WINDOW_REBUILD_CENTER_M: f64 = 8.0;

/// Inset from the well edge so the route stroke still reads at the rim.
const WELL_EDGE_PAD_PX: f32 = 3.0;

/// Design-frame rectangle the caller supplies (pixels).
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct MapRect {
    /// Left edge, in pixels.
    pub left: f32,
    /// Top edge, in pixels.
    pub top: f32,
    /// Width, in pixels.
    pub width: f32,
    /// Height, in pixels.
    pub height: f32,
}

/// One world sample on the centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MapSample {
    /// Distance along the path, in metres.
    pub distance_m: f64,
    /// World east, in metres.
    pub x: f32,
    /// World north, in metres.
    pub z: f32,
    /// Travel-direction grade at [`Self::distance_m`], in percent.
    pub grade_pct: f32,
}

/// Climb or sprint span to mark on the map (`play().segments`, without lap rows).
#[derive(Clone, Debug, PartialEq)]
pub struct MapSegmentSpan {
    /// Stable segment id when the caller has one.
    pub id: Option<String>,
    /// Climb or sprint only; lap spans are ignored.
    pub kind: SegmentKind,
    /// Start line, in metres along travel (`PathSample` / segment timers).
    pub start_m: f64,
    /// Finish line, in metres along travel. May be less than [`Self::start_m`] when the span wraps.
    pub end_m: f64,
}

/// Which end of a segment span a tick marks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MapSegmentTickEnd {
    /// Start line of the climb or sprint.
    Start,
    /// Finish line when the caller asked for end ticks.
    End,
}

/// A climb or sprint start (or finish) projected onto the fitted polyline.
#[derive(Clone, Debug, PartialEq)]
pub struct MapSegmentTick {
    /// Same id as the source span, when present.
    pub id: Option<String>,
    /// Climb or sprint.
    pub kind: SegmentKind,
    /// Start or finish line for this tick.
    pub end: MapSegmentTickEnd,
    /// Screen position on the polyline.
    pub at: Pt,
    /// Travel distance that produced this tick, in metres.
    pub distance_m: f64,
}

/// Another rider (bot or remote neighbour) projected onto the fitted polyline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MapRiderDot {
    /// Screen position on the polyline.
    pub at: Pt,
    /// Caller odometer distance along travel, in metres.
    pub distance_m: f64,
}

/// Rider, start, or finish glyph position and travel heading in map space.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MapMark {
    /// Mark centre on the fitted polyline.
    pub at: Pt,
    /// Screen-space heading X (world tangent east).
    pub heading_x: f32,
    /// Screen-space heading Y (world tangent north is `-heading_y` when north-up).
    pub heading_y: f32,
}

/// Drawable minimap geometry in design pixels (north-up until [`MinimapFrame::orient_heading_up`]).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct MinimapFrame {
    /// Fitted centreline.
    pub line: Vec<Pt>,
    /// Ridden and ahead polylines at the rider distance.
    pub split: MapSplit,
    pub rider: Option<MapMark>,
    pub start: Option<MapMark>,
    pub finish: Option<MapMark>,
    pub segment_ticks: Vec<MapSegmentTick>,
    pub rider_dots: Vec<MapRiderDot>,
}

impl MinimapFrame {
    /// Rotate line, marks, and ticks around the well centre so travel heading points screen-up `(0, -1)`.
    pub fn orient_heading_up(&mut self, rect: MapRect, heading_x: f32, heading_y: f32) {
        let len = (heading_x * heading_x + heading_y * heading_y).sqrt();
        let (hx, hy) = if len > 1e-6 {
            (heading_x / len, heading_y / len)
        } else {
            (0.0, -1.0)
        };
        let delta = -std::f32::consts::FRAC_PI_2 - hy.atan2(hx);
        let (sin_t, cos_t) = delta.sin_cos();
        let center = well_center_pt(rect);
        for point in &mut self.line {
            *point = rotate_pt(center, *point, cos_t, sin_t);
        }
        for point in &mut self.split.ridden {
            *point = rotate_pt(center, *point, cos_t, sin_t);
        }
        for point in &mut self.split.ahead {
            *point = rotate_pt(center, *point, cos_t, sin_t);
        }
        for run in &mut self.split.ahead_grade_runs {
            for point in &mut run.points {
                *point = rotate_pt(center, *point, cos_t, sin_t);
            }
        }
        if let Some(mark) = &mut self.rider {
            *mark = rotate_mark(center, *mark, cos_t, sin_t);
        }
        if let Some(mark) = &mut self.start {
            *mark = rotate_mark(center, *mark, cos_t, sin_t);
        }
        if let Some(mark) = &mut self.finish {
            *mark = rotate_mark(center, *mark, cos_t, sin_t);
        }
        for tick in &mut self.segment_ticks {
            tick.at = rotate_pt(center, tick.at, cos_t, sin_t);
        }
        for dot in &mut self.rider_dots {
            dot.at = rotate_pt(center, dot.at, cos_t, sin_t);
        }
        // Rotation alone puts heading up but leaves the rider's right on the
        // left, because the ride camera's right is `forward × up`. Mirror X so
        // heading-up matches the chase view: forward up, right on the right.
        self.mirror_x(rect);
    }

    fn mirror_x(&mut self, rect: MapRect) {
        let center = well_center_pt(rect);
        for point in &mut self.line {
            *point = mirror_x_pt(center, *point);
        }
        for point in &mut self.split.ridden {
            *point = mirror_x_pt(center, *point);
        }
        for point in &mut self.split.ahead {
            *point = mirror_x_pt(center, *point);
        }
        for run in &mut self.split.ahead_grade_runs {
            for point in &mut run.points {
                *point = mirror_x_pt(center, *point);
            }
        }
        if let Some(mark) = &mut self.rider {
            *mark = mirror_x_mark(center, *mark);
        }
        if let Some(mark) = &mut self.start {
            *mark = mirror_x_mark(center, *mark);
        }
        if let Some(mark) = &mut self.finish {
            *mark = mirror_x_mark(center, *mark);
        }
        for tick in &mut self.segment_ticks {
            tick.at = mirror_x_pt(center, tick.at);
        }
        for dot in &mut self.rider_dots {
            dot.at = mirror_x_pt(center, dot.at);
        }
    }
}

/// Well centre in design pixels.
#[must_use]
pub fn well_center_pt(rect: MapRect) -> Pt {
    Pt {
        x: rect.left + rect.width * 0.5,
        y: rect.top + rect.height * 0.5,
    }
}

fn rotate_pt(center: Pt, point: Pt, cos_t: f32, sin_t: f32) -> Pt {
    let rx = point.x - center.x;
    let ry = point.y - center.y;
    Pt {
        x: center.x + rx * cos_t - ry * sin_t,
        y: center.y + rx * sin_t + ry * cos_t,
    }
}

fn mirror_x_pt(center: Pt, point: Pt) -> Pt {
    Pt {
        x: center.x * 2.0 - point.x,
        y: point.y,
    }
}

fn mirror_x_mark(center: Pt, mark: MapMark) -> MapMark {
    MapMark {
        at: mirror_x_pt(center, mark.at),
        heading_x: -mark.heading_x,
        heading_y: mark.heading_y,
    }
    .normalized_heading()
}

fn rotate_mark(center: Pt, mark: MapMark, cos_t: f32, sin_t: f32) -> MapMark {
    let at = rotate_pt(center, mark.at, cos_t, sin_t);
    let hx = mark.heading_x * cos_t - mark.heading_y * sin_t;
    let hy = mark.heading_x * sin_t + mark.heading_y * cos_t;
    MapMark {
        at,
        heading_x: hx,
        heading_y: hy,
    }
    .normalized_heading()
}

/// One continuous ahead stroke in a single gradient ramp step.
#[derive(Clone, Debug, PartialEq)]
pub struct MapGradeRun {
    /// Ramp index `0`..=`6`, matching [`crate::profile::grade_ramp`].
    pub ramp: u8,
    /// At least two points; joints are shared with the neighbouring run.
    pub points: Vec<Pt>,
}

/// Polyline split at the rider distance: ridden behind, ahead in front.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct MapSplit {
    /// Vertices from the travel start up to and including the rider point.
    pub ridden: Vec<Pt>,
    /// Vertices from the rider point through the remaining route (wraps on closed loops).
    pub ahead: Vec<Pt>,
    /// Ahead polyline as grade-coloured runs (same geometry as [`Self::ahead`]).
    pub ahead_grade_runs: Vec<MapGradeRun>,
}

/// Cached plan-view geometry for a finite route. Endless windowing is [`MiniMap::build_window`] (MM3).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct MiniMap {
    /// Rectangle the polyline was fitted into.
    pub rect: MapRect,
    /// World samples along the path, in travel order.
    pub samples: Vec<MapSample>,
    /// Fitted screen polyline, one [`Pt`] per sample.
    pub line: Vec<Pt>,
    /// Distance along the path for each [`Self::line`] point, in metres.
    pub line_m: Vec<f64>,
    /// World metres per pixel on the map (equal on X and Z).
    pub metres_per_px: f32,
    /// Path length used when this map was built, in metres.
    ///
    /// Finite closed or open routes: full centreline length. Endless sliding window:
    /// the sampled span (`to_m - from_m`), not the odometer extent of the road.
    pub length_m: f64,
    /// Whether distances wrap along this path.
    pub wraps: bool,
    /// Whether this cache is a rider-centred sliding window (not a full-route fit).
    pub windowed: bool,
    /// Rider travel distance when [`Self::build`] last sampled the window.
    pub center_rider_m: f64,
}

impl MiniMap {
    /// Build a rider-centred local window around `rider_distance_m` for every ride kind.
    #[must_use]
    pub fn build(path: &dyn PathSample, rect: MapRect, rider_distance_m: f64) -> Self {
        Self::build_local_window(path, rect, rider_distance_m)
    }

    /// Build a minimap for a finite path. Closed loops close the ring; open routes end at the finish.
    ///
    /// When [`PathSample::length_m`] is [`None`] (Endless Road), returns an empty map; prefer
    /// [`Self::build`] or [`Self::build_window`].
    #[must_use]
    pub fn build_closed_or_open(path: &dyn PathSample, rect: MapRect) -> Self {
        let Some(length_m) = path.length_m() else {
            return Self {
                rect,
                ..Self::default()
            };
        };
        if !length_m.is_finite() || length_m <= 0.0 || rect.width < 1.0 || rect.height < 1.0 {
            return Self {
                rect,
                ..Self::default()
            };
        }
        let distances = sample_distances(length_m, path.wraps());
        let samples = distances
            .iter()
            .map(|&distance_m| {
                let position = path.position_at(distance_m);
                MapSample {
                    distance_m,
                    x: position[0],
                    z: position[2],
                    grade_pct: path.grade_pct_at(distance_m) as f32,
                }
            })
            .collect::<Vec<_>>();
        let wraps = path.wraps();
        fit_samples(&samples, rect, length_m, wraps, false)
    }

    /// Project a distance along the path to a screen mark with heading from `path`.
    ///
    /// Returns [`None`] when the cache has no polyline.
    #[must_use]
    pub fn project(&self, path: &dyn PathSample, distance_m: f64) -> Option<MapMark> {
        let at = self.interpolate_pixel(distance_m)?;
        let tangent = path.tangent_at(self.tangent_query_distance(path, distance_m));
        Some(
            MapMark {
                at,
                heading_x: tangent[0],
                heading_y: -tangent[2],
            }
            .normalized_heading(),
        )
    }

    /// Mark at the travel start when distance 0 lies inside the cached window.
    #[must_use]
    pub fn start_mark(&self, path: &dyn PathSample) -> Option<MapMark> {
        if self.line.len() < 2 {
            return None;
        }
        if self.windowed {
            let (from_m, to_m) = self.sample_span_m()?;
            let loop_len = self.wraps.then_some(self.length_m);
            self.nearest_in_window(0.0, from_m, to_m, loop_len)?;
        } else {
            let (from_m, _to_m) = self.sample_span_m()?;
            if from_m > 1e-6 {
                return None;
            }
        }
        self.project(path, 0.0)
    }

    /// Mark at the finish when the path has a known length, does not wrap, and the finish lies in the window.
    #[must_use]
    pub fn finish_mark(&self, path: &dyn PathSample) -> Option<MapMark> {
        if self.wraps || self.line.len() < 2 {
            return None;
        }
        let length_m = path.length_m()?;
        if !length_m.is_finite() || length_m <= 0.0 {
            return None;
        }
        if self.windowed {
            let (from_m, to_m) = self.sample_span_m()?;
            self.nearest_in_window(length_m, from_m, to_m, None)?;
        }
        self.project(path, length_m)
    }

    /// Project odometer distances for other riders onto the cached polyline.
    ///
    /// Inputs are odometer-style travel distances (`BotState::total_distance_m`, remote
    /// `distance_m`). Wrapped finite loops use [`f64::rem_euclid`] on [`Self::length_m`] inside
    /// interpolation. Endless sliding windows omit dots outside the cached sample span.
    #[must_use]
    pub fn rider_dots(&self, _path: &dyn PathSample, distances_m: &[f64]) -> Vec<MapRiderDot> {
        if self.line.len() < 2 || distances_m.is_empty() {
            return Vec::new();
        }
        let span = self.windowed.then(|| self.sample_span_m()).flatten();
        let loop_len = if self.windowed && self.wraps {
            Some(self.length_m)
        } else {
            None
        };
        let mut out = Vec::with_capacity(distances_m.len());
        for &distance_m in distances_m {
            let mut query = distance_m;
            if self.wraps && self.length_m > 0.0 {
                query = query.rem_euclid(self.length_m);
            }
            if let Some((from_m, to_m)) = span
                && self
                    .nearest_in_window(query, from_m, to_m, loop_len)
                    .is_none()
            {
                continue;
            }
            let Some(at) = self.interpolate_pixel(distance_m) else {
                continue;
            };
            out.push(MapRiderDot { at, distance_m });
        }
        out
    }

    /// Split the fitted polyline into ridden and ahead at `distance_m`.
    #[must_use]
    pub fn split_ridden_ahead(&self, path: &dyn PathSample, distance_m: f64) -> MapSplit {
        let Some(marker) = self.interpolate_pixel(distance_m) else {
            return MapSplit::default();
        };
        let d = self.sample_distance(distance_m);
        let segment_start = segment_index(&self.line_m, d);
        let mut ridden = Vec::new();
        ridden.push(self.line[0]);
        for index in 1..=segment_start {
            ridden.push(self.line[index]);
        }
        if ridden.last() != Some(&marker) {
            ridden.push(marker);
        }
        let mut ahead = vec![marker];
        for index in (segment_start + 1)..self.line.len() {
            ahead.push(self.line[index]);
        }
        let ahead_grade_runs = self.ahead_grade_runs(path, distance_m, &ahead, segment_start);
        MapSplit {
            ridden,
            ahead,
            ahead_grade_runs,
        }
    }

    fn grade_pct_at_travel(&self, path: &dyn PathSample, distance_m: f64) -> f32 {
        path.grade_pct_at(self.tangent_query_distance(path, distance_m)) as f32
    }

    fn ahead_grade_runs(
        &self,
        path: &dyn PathSample,
        distance_m: f64,
        ahead: &[Pt],
        segment_start: usize,
    ) -> Vec<MapGradeRun> {
        if ahead.len() < 2 {
            return Vec::new();
        }
        let mut ramps = Vec::with_capacity(ahead.len());
        ramps.push(grade_ramp(self.grade_pct_at_travel(path, distance_m)));
        for index in (segment_start + 1)..self.line.len() {
            ramps.push(grade_ramp(self.samples[index].grade_pct));
        }
        debug_assert_eq!(ramps.len(), ahead.len());
        build_ahead_grade_runs(ahead, &ramps)
    }

    fn sample_span_m(&self) -> Option<(f64, f64)> {
        if self.samples.len() < 2 {
            return None;
        }
        let from_m = self.samples.first()?.distance_m;
        let to_m = self.samples.last()?.distance_m;
        Some((from_m, to_m))
    }

    /// Whether the cache should be resampled around `rider_distance_m`.
    ///
    /// Full-route maps ([`Self::windowed`] is false) rebuild only when the polyline is empty.
    /// Rider-centred windows rebuild when the polyline is empty or the rider has moved about
    /// [`WINDOW_REBUILD_CENTER_M`] from [`Self::center_rider_m`].
    #[must_use]
    pub fn needs_rebuild(&self, rider_distance_m: f64) -> bool {
        if self.line.len() < 2 {
            return true;
        }
        if !self.windowed {
            return false;
        }
        along_path_delta(
            self.wraps,
            self.length_m,
            rider_distance_m,
            self.center_rider_m,
        ) > WINDOW_REBUILD_CENTER_M
    }

    /// Project climb and sprint segment spans onto the cached polyline.
    ///
    /// Whole-lap ([`SegmentKind::Lap`]) rows are skipped. When [`Self::windowed`] is true, ticks
    /// are omitted unless their distance lies inside the cached sample span.
    #[must_use]
    pub fn segment_ticks(
        &self,
        spans: &[MapSegmentSpan],
        include_end: bool,
    ) -> Vec<MapSegmentTick> {
        if self.line.len() < 2 {
            return Vec::new();
        }
        let mut out = Vec::new();
        for span in spans {
            if !matches!(span.kind, SegmentKind::Climb | SegmentKind::Sprint) {
                continue;
            }
            self.push_segment_tick(&mut out, span, MapSegmentTickEnd::Start);
            if include_end {
                self.push_segment_tick(&mut out, span, MapSegmentTickEnd::End);
            }
        }
        out
    }

    fn push_segment_tick(
        &self,
        out: &mut Vec<MapSegmentTick>,
        span: &MapSegmentSpan,
        end: MapSegmentTickEnd,
    ) {
        let distance_m = match end {
            MapSegmentTickEnd::Start => span.start_m,
            MapSegmentTickEnd::End => span.end_m,
        };
        if self.windowed {
            let Some((from_m, to_m)) = self.sample_span_m() else {
                return;
            };
            let loop_len = self.wraps.then_some(self.length_m);
            if self
                .nearest_in_window(distance_m, from_m, to_m, loop_len)
                .is_none()
            {
                return;
            }
        }
        let Some(at) = self.interpolate_pixel(distance_m) else {
            return;
        };
        out.push(MapSegmentTick {
            id: span.id.clone(),
            kind: span.kind,
            end,
            at,
            distance_m,
        });
    }

    fn tangent_query_distance(&self, path: &dyn PathSample, distance_m: f64) -> f64 {
        if self.wraps && self.length_m > 0.0 && self.length_m.is_finite() {
            return distance_m.rem_euclid(self.length_m);
        }
        if let Some(len) = path.length_m() {
            return distance_m.clamp(0.0, len);
        }
        distance_m
    }

    fn nearest_in_window(
        &self,
        distance_m: f64,
        from_m: f64,
        to_m: f64,
        loop_length_m: Option<f64>,
    ) -> Option<f64> {
        nearest_distance_in_window(distance_m, from_m, to_m, loop_length_m, self.center_rider_m)
    }

    fn sample_distance(&self, distance_m: f64) -> f64 {
        if self.windowed {
            let Some((from_m, to_m)) = self.sample_span_m() else {
                return 0.0;
            };
            let loop_len = self.wraps.then_some(self.length_m);
            return self
                .nearest_in_window(distance_m, from_m, to_m, loop_len)
                .unwrap_or(from_m);
        }
        if self.wraps {
            if self.length_m <= 0.0 || !self.length_m.is_finite() {
                return 0.0;
            }
            return distance_m.rem_euclid(self.length_m);
        }
        if let Some((from_m, to_m)) = self.sample_span_m() {
            return distance_m.clamp(from_m, to_m);
        }
        if self.length_m <= 0.0 || !self.length_m.is_finite() {
            return 0.0;
        }
        distance_m.clamp(0.0, self.length_m)
    }

    fn interpolate_pixel(&self, distance_m: f64) -> Option<Pt> {
        if self.line.len() < 2 || self.line_m.len() != self.line.len() {
            return None;
        }
        if self.windowed {
            let (from_m, to_m) = self.sample_span_m()?;
            let loop_len = self.wraps.then_some(self.length_m);
            let d = self.nearest_in_window(distance_m, from_m, to_m, loop_len)?;
            return self.interpolate_along_line_m(d);
        }
        let d = self.sample_distance(distance_m);
        self.interpolate_along_line_m(d)
    }

    fn interpolate_along_line_m(&self, d: f64) -> Option<Pt> {
        let start = segment_index(&self.line_m, d);
        let end = (start + 1).min(self.line.len() - 1);
        if start == end {
            return Some(self.line[start]);
        }
        let d0 = self.line_m[start];
        let d1 = self.line_m[end];
        let t = if (d1 - d0).abs() < 1e-9 {
            0.0
        } else {
            ((d - d0) / (d1 - d0)).clamp(0.0, 1.0)
        };
        Some(lerp_pt(self.line[start], self.line[end], t as f32))
    }

    /// Endless Road sliding window around the rider. Prefer [`Self::build`].
    #[must_use]
    pub fn build_window(path: &dyn PathSample, rect: MapRect, rider_distance_m: f64) -> Self {
        if path.length_m().is_some() || path.wraps() {
            return Self {
                rect,
                ..Self::default()
            };
        }
        Self::build_local_window(path, rect, rider_distance_m)
    }

    fn build_local_window(path: &dyn PathSample, rect: MapRect, rider_distance_m: f64) -> Self {
        if rect.width < 1.0 || rect.height < 1.0 {
            return Self {
                rect,
                ..Self::default()
            };
        }
        let path_length = path.length_m();
        let wraps = path.wraps();
        let query_distance = match path_length {
            Some(len) if wraps => rider_distance_m.rem_euclid(len),
            _ => rider_distance_m.max(0.0),
        };
        let (from_m, to_m) = window_span(query_distance, path_length, wraps);
        let span_m = to_m - from_m;
        if span_m <= 0.0 || !span_m.is_finite() {
            return Self {
                rect,
                ..Self::default()
            };
        }
        let position_at_query = if path_length.is_some() && wraps {
            query_distance
        } else {
            rider_distance_m.max(0.0)
        };
        let rider_pos = path.position_at(position_at_query);
        let distances = sample_distances_range(from_m, to_m);
        if distances.len() < 2 {
            return Self {
                rect,
                ..Self::default()
            };
        }
        let samples = distances
            .iter()
            .map(|&distance_m| {
                let sample_query = if wraps {
                    if let Some(len) = path_length {
                        distance_m.rem_euclid(len)
                    } else {
                        distance_m
                    }
                } else {
                    distance_m
                };
                let position = path.position_at(sample_query);
                MapSample {
                    distance_m,
                    x: position[0],
                    z: position[2],
                    grade_pct: path.grade_pct_at(sample_query) as f32,
                }
            })
            .collect::<Vec<_>>();
        let length_m = path_length.unwrap_or(span_m);
        fit_samples_at_rider(
            &samples,
            rect,
            [rider_pos[0], rider_pos[2]],
            length_m,
            wraps,
            query_distance,
        )
    }
}

fn window_span(rider: f64, path_length: Option<f64>, wraps: bool) -> (f64, f64) {
    let mut from_m = rider - WINDOW_BEHIND_M;
    let mut to_m = rider + WINDOW_AHEAD_M;
    if let Some(len) = path_length {
        if wraps {
            // Unwrapped distances; wrap only at `position_at`.
        } else {
            from_m = from_m.max(0.0);
            to_m = to_m.min(len);
        }
    } else {
        from_m = from_m.max(0.0);
    }
    (from_m, to_m)
}

fn along_path_delta(wraps: bool, length_m: f64, a: f64, b: f64) -> f64 {
    let d = (a - b).abs();
    if wraps && length_m > 0.0 && length_m.is_finite() {
        d.min(length_m - d)
    } else {
        d
    }
}

fn nearest_distance_in_window(
    distance_m: f64,
    from_m: f64,
    to_m: f64,
    loop_length_m: Option<f64>,
    prefer_near_m: f64,
) -> Option<f64> {
    if let Some(l) = loop_length_m {
        if l <= 0.0 || !l.is_finite() {
            return None;
        }
        let base = distance_m.rem_euclid(l);
        let n_min = ((from_m - base) / l).floor() as i64 - 1;
        let n_max = ((to_m - base) / l).ceil() as i64 + 1;
        let mut best: Option<f64> = None;
        let mut best_delta = f64::INFINITY;
        for n in n_min..=n_max {
            let candidate = base + (n as f64) * l;
            if candidate < from_m - 1e-6 || candidate > to_m + 1e-6 {
                continue;
            }
            let delta = (candidate - prefer_near_m).abs();
            if delta < best_delta {
                best_delta = delta;
                best = Some(candidate);
            }
        }
        return best;
    }
    if distance_m >= from_m - 1e-6 && distance_m <= to_m + 1e-6 {
        Some(distance_m)
    } else {
        None
    }
}

fn sample_distances_range(from_m: f64, to_m: f64) -> Vec<f64> {
    let span_m = to_m - from_m;
    if span_m <= 0.0 || !span_m.is_finite() {
        return Vec::new();
    }
    let mut count = (span_m / SAMPLE_STEP_M).ceil() as usize + 1;
    count = count.clamp(2, MAX_SAMPLES);
    let last_index = count - 1;
    let mut out = Vec::with_capacity(count);
    for index in 0..count {
        let t = index as f64 / last_index as f64;
        out.push((from_m + span_m * t).min(to_m));
    }
    out
}

fn sample_distances(length_m: f64, wraps: bool) -> Vec<f64> {
    if length_m <= 0.0 || !length_m.is_finite() {
        return Vec::new();
    }
    let mut count = (length_m / SAMPLE_STEP_M).ceil() as usize + 1;
    count = count.clamp(2, MAX_SAMPLES);
    let last_index = count - 1;
    let mut out = Vec::with_capacity(count);
    for index in 0..count {
        let t = index as f64 / last_index as f64;
        let distance_m = if wraps && index == last_index {
            length_m
        } else {
            (length_m * t).min(length_m)
        };
        out.push(distance_m);
    }
    out
}

impl MapMark {
    pub(crate) fn normalized_heading(mut self) -> Self {
        let len = (self.heading_x * self.heading_x + self.heading_y * self.heading_y).sqrt();
        if len > 1e-6 {
            self.heading_x /= len;
            self.heading_y /= len;
        } else {
            self.heading_x = 0.0;
            self.heading_y = -1.0;
        }
        self
    }
}

fn lerp_pt(a: Pt, b: Pt, t: f32) -> Pt {
    Pt {
        x: a.x + (b.x - a.x) * t,
        y: a.y + (b.y - a.y) * t,
    }
}

fn build_ahead_grade_runs(ahead: &[Pt], ramps: &[u8]) -> Vec<MapGradeRun> {
    if ahead.len() < 2 || ramps.len() != ahead.len() {
        return Vec::new();
    }
    let mut out = Vec::new();
    let mut begin = 0usize;
    for end in 1..ahead.len() {
        if ramps[end] == ramps[end - 1] {
            continue;
        }
        push_grade_run(&mut out, ramps[begin], &ahead[begin..=end]);
        begin = end;
    }
    push_grade_run(&mut out, ramps[begin], &ahead[begin..]);
    out
}

fn push_grade_run(out: &mut Vec<MapGradeRun>, ramp: u8, points: &[Pt]) {
    if points.len() >= 2 {
        out.push(MapGradeRun {
            ramp,
            points: points.to_vec(),
        });
    } else if let Some(point) = points.first()
        && let Some(last) = out.last_mut()
        && last.points.last() != Some(point)
    {
        last.points.push(*point);
    }
}

fn segment_index(line_m: &[f64], distance_m: f64) -> usize {
    let mut index = 0usize;
    for (i, &m) in line_m.iter().enumerate() {
        if m <= distance_m + 1e-9 {
            index = i;
        } else {
            break;
        }
    }
    index
}

fn fit_samples(
    samples: &[MapSample],
    rect: MapRect,
    length_m: f64,
    wraps: bool,
    windowed: bool,
) -> MiniMap {
    if samples.len() < 2 {
        return MiniMap {
            rect,
            length_m,
            wraps,
            windowed,
            ..MiniMap::default()
        };
    }
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    for sample in samples {
        min_x = min_x.min(sample.x);
        max_x = max_x.max(sample.x);
        min_z = min_z.min(sample.z);
        max_z = max_z.max(sample.z);
    }
    let span_x = (max_x - min_x).max(1e-6);
    let span_z = (max_z - min_z).max(1e-6);
    let center_x = (min_x + max_x) * 0.5;
    let center_z = (min_z + max_z) * 0.5;
    let scale = (rect.width / span_x).min(rect.height / span_z);
    let metres_per_px = 1.0 / scale;
    let cx = rect.left + rect.width * 0.5;
    let cy = rect.top + rect.height * 0.5;
    let mut line = Vec::with_capacity(samples.len());
    let mut line_m = Vec::with_capacity(samples.len());
    for sample in samples {
        line.push(Pt {
            x: cx + (sample.x - center_x) * scale,
            y: cy - (sample.z - center_z) * scale,
        });
        line_m.push(sample.distance_m);
    }
    MiniMap {
        rect,
        samples: samples.to_vec(),
        line,
        line_m,
        metres_per_px,
        length_m,
        wraps,
        windowed,
        center_rider_m: 0.0,
    }
}

fn fit_samples_at_rider(
    samples: &[MapSample],
    rect: MapRect,
    rider_xz: [f32; 2],
    length_m: f64,
    wraps: bool,
    center_rider_m: f64,
) -> MiniMap {
    let rider_x = rider_xz[0];
    let rider_z = rider_xz[1];
    if samples.len() < 2 {
        return MiniMap {
            rect,
            length_m,
            wraps,
            windowed: true,
            center_rider_m,
            ..MiniMap::default()
        };
    }
    let half = (rect.width.min(rect.height) * 0.5 - WELL_EDGE_PAD_PX).max(1.0);
    let mut radius_m = 1.0_f32;
    for sample in samples {
        let dx = sample.x - rider_x;
        let dz = sample.z - rider_z;
        radius_m = radius_m.max((dx * dx + dz * dz).sqrt());
    }
    let scale = (half / radius_m).max(1e-9);
    let metres_per_px = radius_m / half.max(1e-6);
    let cx = rect.left + rect.width * 0.5;
    let cy = rect.top + rect.height * 0.5;
    let mut line = Vec::with_capacity(samples.len());
    let mut line_m = Vec::with_capacity(samples.len());
    for sample in samples {
        line.push(Pt {
            x: cx + (sample.x - rider_x) * scale,
            y: cy - (sample.z - rider_z) * scale,
        });
        line_m.push(sample.distance_m);
    }
    MiniMap {
        rect,
        samples: samples.to_vec(),
        line,
        line_m,
        metres_per_px,
        length_m,
        wraps,
        windowed: true,
        center_rider_m,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const RECT: MapRect = MapRect {
        left: 0.0,
        top: 0.0,
        width: 100.0,
        height: 100.0,
    };

    struct SegmentPath {
        length_m: f64,
        wraps: bool,
        sample: Box<dyn Fn(f64) -> [f32; 3] + Send + Sync>,
        tangent: Box<dyn Fn(f64) -> [f32; 3] + Send + Sync>,
        grade: Box<dyn Fn(f64) -> f64 + Send + Sync>,
    }

    impl PathSample for SegmentPath {
        fn position_at(&self, distance_m: f64) -> [f32; 3] {
            (self.sample)(distance_m)
        }

        fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
            (self.tangent)(distance_m)
        }

        fn elevation_at(&self, _distance_m: f64) -> f64 {
            0.0
        }

        fn grade_pct_at(&self, distance_m: f64) -> f64 {
            (self.grade)(distance_m)
        }

        fn length_m(&self) -> Option<f64> {
            Some(self.length_m)
        }

        fn wraps(&self) -> bool {
            self.wraps
        }
    }

    fn open_line_along_x(length_m: f64) -> SegmentPath {
        SegmentPath {
            length_m,
            wraps: false,
            sample: Box::new(move |distance_m| {
                let t = (distance_m / length_m).clamp(0.0, 1.0) as f32;
                [t * 1000.0, 0.0, 0.0]
            }),
            tangent: Box::new(|_| [1.0, 0.0, 0.0]),
            grade: Box::new(|_| 0.0),
        }
    }

    fn closed_square_loop(length_m: f64) -> SegmentPath {
        SegmentPath {
            length_m,
            wraps: true,
            sample: Box::new(move |distance_m| {
                let t = (distance_m / length_m).rem_euclid(1.0);
                let side = (t * 4.0).floor() as i32;
                let u = ((t * 4.0) - side as f64) as f32;
                match side {
                    0 => [u * 100.0, 0.0, 0.0],
                    1 => [100.0, 0.0, u * 100.0],
                    2 => [100.0 - u * 100.0, 0.0, 100.0],
                    _ => [0.0, 0.0, 100.0 - u * 100.0],
                }
            }),
            tangent: Box::new(|_| [0.0, 0.0, -1.0]),
            grade: Box::new(|_| 0.0),
        }
    }

    /// Lemniscate-style loop: `x = 80*sin(t)`, `z = 80*sin(2t)`, one period closed.
    fn figure_eight_path() -> SegmentPath {
        const SCALE: f32 = 80.0;
        const LENGTH_M: f64 = 800.0;
        SegmentPath {
            length_m: LENGTH_M,
            wraps: true,
            sample: Box::new(move |distance_m| {
                let t = (distance_m / LENGTH_M).rem_euclid(1.0) * std::f64::consts::TAU;
                let x = (SCALE as f64 * t.sin()) as f32;
                let z = (SCALE as f64 * (2.0 * t).sin()) as f32;
                [x, 0.0, z]
            }),
            tangent: Box::new(|_| [0.0, 0.0, -1.0]),
            grade: Box::new(|_| 0.0),
        }
    }

    struct ReversibleTangent {
        inner: SegmentPath,
        reverse: bool,
    }

    impl PathSample for ReversibleTangent {
        fn position_at(&self, distance_m: f64) -> [f32; 3] {
            self.inner.position_at(distance_m)
        }

        fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
            let mut t = self.inner.tangent_at(distance_m);
            if self.reverse {
                t[0] = -t[0];
                t[1] = -t[1];
                t[2] = -t[2];
            }
            t
        }

        fn elevation_at(&self, distance_m: f64) -> f64 {
            self.inner.elevation_at(distance_m)
        }

        fn grade_pct_at(&self, distance_m: f64) -> f64 {
            self.inner.grade_pct_at(distance_m)
        }

        fn length_m(&self) -> Option<f64> {
            self.inner.length_m()
        }

        fn wraps(&self) -> bool {
            self.inner.wraps()
        }
    }

    fn px_dist(a: Pt, b: Pt) -> f32 {
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        (dx * dx + dy * dy).sqrt()
    }

    fn well_center(rect: MapRect) -> Pt {
        well_center_pt(rect)
    }

    fn nearest_line_distance(map: &MiniMap, point: Pt) -> f32 {
        let mut best = f32::INFINITY;
        for window in map.line.windows(2) {
            let a = window[0];
            let b = window[1];
            let ab_x = b.x - a.x;
            let ab_y = b.y - a.y;
            let len_sq = ab_x * ab_x + ab_y * ab_y;
            let t = if len_sq < 1e-9 {
                0.0
            } else {
                ((point.x - a.x) * ab_x + (point.y - a.y) * ab_y) / len_sq
            };
            let t = t.clamp(0.0, 1.0);
            let close = Pt {
                x: a.x + ab_x * t,
                y: a.y + ab_y * t,
            };
            best = best.min(px_dist(point, close));
        }
        best
    }

    #[test]
    fn fit_keeps_aspect_for_a_long_thin_route() {
        let path = open_line_along_x(10_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        assert!(map.line.len() >= 2);
        let ys: Vec<f32> = map.line.iter().map(|point| point.y).collect();
        let y_span = ys.iter().copied().fold(f32::NEG_INFINITY, f32::max)
            - ys.iter().copied().fold(f32::INFINITY, f32::min);
        assert!(
            y_span < 5.0,
            "a route along +X should not stretch vertically to fill the rect"
        );
        let xs: Vec<f32> = map.line.iter().map(|point| point.x).collect();
        let x_span = xs.iter().copied().fold(f32::NEG_INFINITY, f32::max)
            - xs.iter().copied().fold(f32::INFINITY, f32::min);
        assert!(x_span > 80.0, "the long axis should use most of the width");
    }

    #[test]
    fn closed_sample_list_ends_where_it_starts() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        assert!(map.line.len() >= 3);
        assert_eq!(map.line.first(), map.line.last());
        assert_eq!(
            map.samples.first().map(|s| (s.x, s.z)),
            map.samples.last().map(|s| (s.x, s.z))
        );
    }

    #[test]
    fn open_sample_list_does_not_invent_a_closing_chord() {
        let path = open_line_along_x(500.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let first = map.samples.first().unwrap();
        let last = map.samples.last().unwrap();
        assert!((first.x - 0.0).abs() < 0.1);
        assert!((last.x - 1000.0).abs() < 1.0);
        assert_ne!(map.line.first(), map.line.last());
    }

    #[test]
    fn figure_eight_nearby_distances_stay_apart_on_the_map() {
        const SAMPLE_GAP_M: f64 = 3.0 * 16.0;
        const MIN_WORLD_M: f32 = 25.0;
        const MIN_PIXEL: f32 = 12.0;

        let path = figure_eight_path();
        let map = MiniMap::build_closed_or_open(&path, RECT);
        assert!(map.samples.len() >= 4);

        let mut pair = None;
        'outer: for i in 0..map.samples.len().saturating_sub(1) {
            for j in (i + 1)..map.samples.len() {
                if (map.line_m[i] - map.line_m[j]).abs() > SAMPLE_GAP_M {
                    continue;
                }
                let si = &map.samples[i];
                let sj = &map.samples[j];
                let wx = si.x - sj.x;
                let wz = si.z - sj.z;
                if (wx * wx + wz * wz).sqrt() < MIN_WORLD_M {
                    continue;
                }
                pair = Some((map.line[i], map.line[j]));
                break 'outer;
            }
        }
        let (a, b) =
            pair.expect("figure-8 should yield nearby-distance samples on different (x,z)");
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        assert!(
            (dx * dx + dy * dy).sqrt() > MIN_PIXEL,
            "lobes with different (x,z) at nearby distances must not collapse on the map"
        );
    }

    #[test]
    fn missing_or_tiny_path_yields_empty_polyline() {
        let zero = SegmentPath {
            length_m: 0.0,
            wraps: false,
            sample: Box::new(|_| [0.0, 0.0, 0.0]),
            tangent: Box::new(|_| [0.0, 0.0, -1.0]),
            grade: Box::new(|_| 0.0),
        };
        let map = MiniMap::build_closed_or_open(&zero, RECT);
        assert!(map.line.is_empty());

        struct Endless;
        impl PathSample for Endless {
            fn position_at(&self, _: f64) -> [f32; 3] {
                [0.0; 3]
            }
            fn tangent_at(&self, _: f64) -> [f32; 3] {
                [0.0, 0.0, -1.0]
            }
            fn elevation_at(&self, _: f64) -> f64 {
                0.0
            }
            fn grade_pct_at(&self, _: f64) -> f64 {
                0.0
            }
            fn length_m(&self) -> Option<f64> {
                None
            }
            fn wraps(&self) -> bool {
                false
            }
        }
        let endless = MiniMap::build_closed_or_open(&Endless, RECT);
        assert!(endless.line.is_empty());
    }

    #[test]
    fn north_up_places_larger_z_higher_on_the_screen() {
        let path = SegmentPath {
            length_m: 100.0,
            wraps: false,
            sample: Box::new(|distance_m| {
                if distance_m < 50.0 {
                    [0.0, 0.0, 0.0]
                } else {
                    [0.0, 0.0, 200.0]
                }
            }),
            tangent: Box::new(|_| [0.0, 0.0, 1.0]),
            grade: Box::new(|_| 0.0),
        };
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let south = map.line[0];
        let north = map.line[map.line.len() - 1];
        assert!(
            north.y < south.y,
            "larger world Z (north) must have smaller screen Y"
        );
    }

    #[test]
    fn marker_at_zero_sits_on_start() {
        let path = open_line_along_x(800.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let start = map.line[0];
        let mark = map
            .project(&path, 0.0)
            .expect("marker should project on a built map");
        assert!(px_dist(mark.at, start) < 0.5);
        let start_mark = map.start_mark(&path).expect("start mark");
        assert!(px_dist(start_mark.at, start) < 0.5);
    }

    #[test]
    fn marker_at_mid_lap_lies_on_the_polyline() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let mid = map.length_m * 0.5;
        let mark = map
            .project(&path, mid)
            .expect("mid-lap marker should project");
        assert!(
            nearest_line_distance(&map, mark.at) < 1.5,
            "marker should sit on the fitted polyline"
        );
    }

    #[test]
    fn heading_follows_reverse() {
        let path = open_line_along_x(500.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let forward = ReversibleTangent {
            inner: path,
            reverse: false,
        };
        let reverse = ReversibleTangent {
            inner: open_line_along_x(500.0),
            reverse: true,
        };
        let fwd = map.project(&forward, 100.0).expect("forward heading");
        let rev = map.project(&reverse, 100.0).expect("reverse heading");
        assert!((fwd.heading_x - 1.0).abs() < 0.01);
        assert!((rev.heading_x + 1.0).abs() < 0.01);
        assert!((fwd.heading_y - rev.heading_y).abs() < 0.01);
    }

    #[test]
    fn open_route_has_finish_mark_closed_loop_does_not() {
        let open_path = open_line_along_x(600.0);
        let open_map = MiniMap::build_closed_or_open(&open_path, RECT);
        let finish = open_map
            .finish_mark(&open_path)
            .expect("open route should have a finish mark");
        let end = *open_map.line.last().unwrap();
        assert!(px_dist(finish.at, end) < 1.0);

        let closed_path = closed_square_loop(400.0);
        let closed_map = MiniMap::build_closed_or_open(&closed_path, RECT);
        assert!(closed_map.finish_mark(&closed_path).is_none());
        let start_only = closed_map.start_mark(&closed_path).expect("start on loop");
        assert!(px_dist(start_only.at, closed_map.line[0]) < 0.5);
    }

    #[test]
    fn ridden_ahead_split_at_mid_lap_is_non_empty_both_sides() {
        let path = open_line_along_x(2_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let split = map.split_ridden_ahead(&path, map.length_m * 0.5);
        assert!(split.ridden.len() >= 2);
        assert!(split.ahead.len() >= 2);
    }

    #[test]
    fn empty_map_project_returns_none() {
        let map = MiniMap::default();
        struct Dummy;
        impl PathSample for Dummy {
            fn position_at(&self, _: f64) -> [f32; 3] {
                [0.0; 3]
            }
            fn tangent_at(&self, _: f64) -> [f32; 3] {
                [1.0, 0.0, 0.0]
            }
            fn elevation_at(&self, _: f64) -> f64 {
                0.0
            }
            fn grade_pct_at(&self, _: f64) -> f64 {
                0.0
            }
            fn length_m(&self) -> Option<f64> {
                Some(100.0)
            }
            fn wraps(&self) -> bool {
                false
            }
        }
        let dummy = Dummy;
        assert!(map.project(&dummy, 0.0).is_none());
        assert!(map.start_mark(&dummy).is_none());
    }

    struct EndlessAlongX;

    impl PathSample for EndlessAlongX {
        fn position_at(&self, distance_m: f64) -> [f32; 3] {
            [distance_m as f32, 0.0, 0.0]
        }

        fn tangent_at(&self, _: f64) -> [f32; 3] {
            [1.0, 0.0, 0.0]
        }

        fn elevation_at(&self, _: f64) -> f64 {
            0.0
        }

        fn grade_pct_at(&self, _: f64) -> f64 {
            0.0
        }

        fn length_m(&self) -> Option<f64> {
            None
        }

        fn wraps(&self) -> bool {
            false
        }
    }

    struct EndlessGentleCurve;

    impl PathSample for EndlessGentleCurve {
        fn position_at(&self, distance_m: f64) -> [f32; 3] {
            let t = distance_m * 0.01;
            [(t.cos() * 200.0) as f32, 0.0, (t.sin() * 200.0) as f32]
        }

        fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
            let t = distance_m * 0.01;
            [(-t.sin() * 2.0) as f32, 0.0, (t.cos() * 2.0) as f32]
        }

        fn elevation_at(&self, _: f64) -> f64 {
            0.0
        }

        fn grade_pct_at(&self, _: f64) -> f64 {
            0.0
        }

        fn length_m(&self) -> Option<f64> {
            None
        }

        fn wraps(&self) -> bool {
            false
        }
    }

    #[test]
    fn endless_window_contains_rider_mark() {
        let path = EndlessAlongX;
        let rider = 2_000.0;
        let map = MiniMap::build_window(&path, RECT, rider);
        assert!(map.line.len() >= 2);
        assert!(!map.wraps);
        assert!(map.windowed);
        let mark = map
            .project(&path, rider)
            .expect("rider should project inside the window");
        assert!(
            nearest_line_distance(&map, mark.at) < 1.5,
            "rider mark should sit on the polyline"
        );
        assert!(
            px_dist(mark.at, well_center(RECT)) < 2.0,
            "rider mark should sit near the well centre"
        );
        assert!(map.finish_mark(&path).is_none());
        assert!(map.start_mark(&path).is_none());

        let map_at_start = MiniMap::build_window(&path, RECT, 100.0);
        assert!(map_at_start.start_mark(&path).is_some());
    }

    #[test]
    fn endless_needs_rebuild_when_rider_leaves_centre() {
        let path = EndlessAlongX;
        let rider = 5_000.0;
        let map = MiniMap::build_window(&path, RECT, rider);
        assert!(!map.needs_rebuild(rider));
        let from_m = map.samples.first().unwrap().distance_m;
        let to_m = map.samples.last().unwrap().distance_m;
        assert!((from_m - (rider - WINDOW_BEHIND_M)).abs() < 1.0);
        assert!((to_m - (rider + WINDOW_AHEAD_M)).abs() < 1.0);

        assert!(!map.needs_rebuild(rider + WINDOW_REBUILD_CENTER_M - 0.5));
        assert!(
            map.needs_rebuild(rider + WINDOW_REBUILD_CENTER_M + 0.5),
            "moved past rebuild centre tolerance"
        );
    }

    #[test]
    fn endless_gentle_curve_projects_on_window() {
        let path = EndlessGentleCurve;
        let rider = 3_000.0;
        let map = MiniMap::build(&path, RECT, rider);
        assert!(map.windowed);
        let mark = map.project(&path, rider).expect("curve rider projects");
        assert!(nearest_line_distance(&map, mark.at) < 1.5);
        assert!(px_dist(mark.at, well_center(RECT)) < 2.0);
    }

    #[test]
    fn build_uses_local_window_not_full_lap() {
        let path = closed_square_loop(10_000.0);
        let windowed = MiniMap::build(&path, RECT, 500.0);
        let direct = MiniMap::build_closed_or_open(&path, RECT);
        assert!(windowed.windowed);
        assert!(windowed.wraps);
        assert!(direct.line.len() > windowed.line.len());
        let span = windowed.samples.last().unwrap().distance_m
            - windowed.samples.first().unwrap().distance_m;
        assert!(
            (span - (WINDOW_BEHIND_M + WINDOW_AHEAD_M)).abs() < 32.0,
            "window span should be about 1600 m, not the full lap"
        );
    }

    #[test]
    fn rider_mark_near_well_centre_when_window_symmetric() {
        let path = open_line_along_x(10_000.0);
        let rider = 5_000.0;
        let map = MiniMap::build(&path, RECT, rider);
        let mark = map.project(&path, rider).expect("rider projects");
        assert!(
            px_dist(mark.at, well_center(RECT)) < 2.0,
            "symmetric open window should centre the rider"
        );
    }

    #[test]
    fn closed_loop_window_omits_far_side_of_long_loop() {
        let path = closed_square_loop(10_000.0);
        let rider = 100.0;
        let map = MiniMap::build(&path, RECT, rider);
        let far = map.project(&path, rider + 5_000.0);
        assert!(
            far.is_none(),
            "opposite side of a long loop should fall outside the local window"
        );
    }

    #[test]
    fn open_route_near_start_still_centres_rider() {
        let path = open_line_along_x(10_000.0);
        let rider = 100.0;
        let map = MiniMap::build(&path, RECT, rider);
        let mark = map.project(&path, rider).expect("rider at start stub");
        assert!(px_dist(mark.at, well_center(RECT)) < 2.0);
        assert!(
            map.samples.first().unwrap().distance_m < 1e-3,
            "window clamps at the travel start"
        );
    }

    #[test]
    fn finite_closed_loop_window_rebuilds_after_centre_moves() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build(&path, RECT, 50.0);
        assert!(map.windowed);
        assert!(!map.needs_rebuild(50.0));
        assert!(!map.needs_rebuild(50.0 + WINDOW_REBUILD_CENTER_M));
        assert!(map.needs_rebuild(50.0 + WINDOW_REBUILD_CENTER_M + 1.0));
    }

    #[test]
    fn full_route_map_does_not_rebuild_for_finite_loop() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        assert!(!map.windowed);
        assert!(!map.needs_rebuild(50.0));
        assert!(!map.needs_rebuild(399.0));
    }

    #[test]
    fn climb_start_tick_projects_onto_polyline() {
        let path = open_line_along_x(2_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let spans = [MapSegmentSpan {
            id: Some("climb-a".into()),
            kind: SegmentKind::Climb,
            start_m: 800.0,
            end_m: 1_200.0,
        }];
        let ticks = map.segment_ticks(&spans, false);
        assert_eq!(ticks.len(), 1);
        assert_eq!(ticks[0].end, MapSegmentTickEnd::Start);
        assert!((ticks[0].distance_m - 800.0).abs() < 1e-6);
        assert!(
            nearest_line_distance(&map, ticks[0].at) < 1.5,
            "climb start should sit on the polyline"
        );
    }

    #[test]
    fn wrap_sprint_start_still_projects() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let spans = [MapSegmentSpan {
            id: Some("sprint".into()),
            kind: SegmentKind::Sprint,
            start_m: 350.0,
            end_m: 50.0,
        }];
        let ticks = map.segment_ticks(&spans, false);
        assert_eq!(ticks.len(), 1);
        let mark = map.project(&path, 350.0).expect("sprint start projects");
        assert!(px_dist(ticks[0].at, mark.at) < 1.0);
    }

    #[test]
    fn endless_segment_tick_outside_window_is_omitted() {
        let path = EndlessAlongX;
        let rider = 5_000.0;
        let map = MiniMap::build_window(&path, RECT, rider);
        let outside = [MapSegmentSpan {
            id: None,
            kind: SegmentKind::Climb,
            start_m: 100.0,
            end_m: 300.0,
        }];
        assert!(map.segment_ticks(&outside, false).is_empty());

        let inside = [MapSegmentSpan {
            id: None,
            kind: SegmentKind::Sprint,
            start_m: rider,
            end_m: rider + 200.0,
        }];
        let ticks = map.segment_ticks(&inside, false);
        assert_eq!(ticks.len(), 1);
        assert!(
            nearest_line_distance(&map, ticks[0].at) < 1.5,
            "in-window sprint start should project"
        );
    }

    #[test]
    fn empty_map_segment_ticks_is_empty() {
        let map = MiniMap::default();
        let spans = [MapSegmentSpan {
            id: None,
            kind: SegmentKind::Climb,
            start_m: 0.0,
            end_m: 100.0,
        }];
        assert!(map.segment_ticks(&spans, true).is_empty());
    }

    #[test]
    fn lap_segment_span_is_skipped() {
        let path = open_line_along_x(1_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let spans = [MapSegmentSpan {
            id: Some("lap".into()),
            kind: SegmentKind::Lap,
            start_m: 0.0,
            end_m: 1_000.0,
        }];
        assert!(map.segment_ticks(&spans, true).is_empty());
    }

    #[test]
    fn endless_empty_rect_or_negative_rider_does_not_panic() {
        let path = EndlessAlongX;
        let tiny = MapRect {
            width: 0.0,
            height: 100.0,
            ..RECT
        };
        let map = MiniMap::build_window(&path, tiny, 100.0);
        assert!(map.line.is_empty());
        let map = MiniMap::build_window(&path, RECT, -50.0);
        assert!(map.line.len() >= 2);
        assert!(map.samples.first().unwrap().distance_m < 1e-6);
    }

    #[test]
    fn rider_dots_two_lap_distances_on_closed_square_differ() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let dots = map.rider_dots(&path, &[50.0, 200.0]);
        assert_eq!(dots.len(), 2);
        assert!(
            px_dist(dots[0].at, dots[1].at) > 5.0,
            "bots at different lap distances should land on different pixels"
        );
    }

    #[test]
    fn rider_dots_odometer_one_lap_ahead_matches_lap_distance_on_loop() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let lap = 100.0;
        let ahead = lap + map.length_m;
        let near = map.rider_dots(&path, &[lap]);
        let wrapped = map.rider_dots(&path, &[ahead]);
        assert_eq!(near.len(), 1);
        assert_eq!(wrapped.len(), 1);
        assert!(
            px_dist(near[0].at, wrapped[0].at) < 0.5,
            "odometer one lap ahead should wrap to the same pixel"
        );
    }

    #[test]
    fn rider_dots_endless_omits_rider_far_ahead_of_window() {
        let path = EndlessAlongX;
        let rider = 5_000.0;
        let map = MiniMap::build_window(&path, RECT, rider);
        let to_m = map.samples.last().unwrap().distance_m;
        let far_ahead = to_m + 500.0;
        let dots = map.rider_dots(&path, &[rider, far_ahead]);
        assert_eq!(dots.len(), 1);
        assert!((dots[0].distance_m - rider).abs() < 1e-6);
    }

    #[test]
    fn heading_up_orient_puts_ahead_point_above_well_center() {
        let path = open_line_along_x(10_000.0);
        let rider = 5_000.0;
        let map = MiniMap::build(&path, RECT, rider);
        let rider_mark = map.project(&path, rider).expect("rider projects");
        assert!((rider_mark.heading_x - 1.0).abs() < 0.05);
        let ahead_m = rider + 600.0;
        let ahead_mark = map.project(&path, ahead_m).expect("ahead projects");
        let center = well_center_pt(RECT);
        assert!(
            ahead_mark.at.x > center.x + 1.0,
            "eastbound ahead should sit to the right in north-up"
        );
        let mut frame = MinimapFrame {
            line: map.line.clone(),
            split: map.split_ridden_ahead(&path, rider),
            rider: Some(rider_mark),
            start: None,
            finish: None,
            segment_ticks: Vec::new(),
            rider_dots: vec![MapRiderDot {
                at: ahead_mark.at,
                distance_m: ahead_m,
            }],
        };
        frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
        let oriented = &frame.rider_dots[0];
        assert!(
            oriented.at.y < center.y - 1.0,
            "ahead should sit above the well centre in heading-up mode"
        );
        assert!(
            (oriented.at.x - center.x).abs() < 4.0,
            "ahead should stay centred horizontally when directly ahead"
        );
        let mark = frame.rider.expect("rider mark");
        assert!((mark.heading_x).abs() < 0.02);
        assert!((mark.heading_y + 1.0).abs() < 0.02);
    }

    #[test]
    fn heading_up_keeps_a_right_turn_on_the_right() {
        // Facing +X, the ride camera's right is +Z. A turn onto +Z is a right turn.
        let path = SegmentPath {
            length_m: 1_000.0,
            wraps: false,
            sample: Box::new(|distance_m| {
                if distance_m <= 500.0 {
                    [distance_m as f32, 0.0, 0.0]
                } else {
                    [500.0, 0.0, (distance_m - 500.0) as f32]
                }
            }),
            tangent: Box::new(|distance_m| {
                if distance_m <= 500.0 {
                    [1.0, 0.0, 0.0]
                } else {
                    [0.0, 0.0, 1.0]
                }
            }),
            grade: Box::new(|_| 0.0),
        };
        let rider = 250.0;
        let map = MiniMap::build(&path, RECT, rider);
        let rider_mark = map.project(&path, rider).expect("rider");
        let after_turn = map.project(&path, 700.0).expect("after turn");
        let mut frame = MinimapFrame {
            line: map.line.clone(),
            split: map.split_ridden_ahead(&path, rider),
            rider: Some(rider_mark),
            rider_dots: vec![MapRiderDot {
                at: after_turn.at,
                distance_m: 700.0,
            }],
            ..MinimapFrame::default()
        };
        frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
        let center = well_center_pt(RECT);
        let turned = frame.rider_dots[0].at;
        assert!(
            turned.y < center.y - 1.0,
            "road after the turn should stay ahead of the rider"
        );
        assert!(
            turned.x > center.x + 1.0,
            "a right turn should stay on the rider's right in heading-up mode"
        );
    }

    #[test]
    fn north_up_line_unchanged_when_orient_is_not_applied() {
        let path = open_line_along_x(2_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let expected = map.line.clone();
        let frame = MinimapFrame {
            line: map.line,
            ..MinimapFrame::default()
        };
        assert_eq!(frame.line, expected);
    }

    #[test]
    fn rider_dots_empty_input_is_empty() {
        let path = closed_square_loop(400.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        assert!(map.rider_dots(&path, &[]).is_empty());
        assert!(MiniMap::default().rider_dots(&path, &[100.0]).is_empty());
    }

    #[test]
    fn local_window_keeps_uniform_scale_on_a_straight() {
        let path = open_line_along_x(10_000.0);
        let rider = 5_000.0;
        let map = MiniMap::build(&path, RECT, rider);
        let rider_at = map.project(&path, rider).expect("rider").at;
        assert!(px_dist(rider_at, well_center_pt(RECT)) < 2.0);
        let reaches_side = map.line.iter().any(|point| {
            (point.x - RECT.left).abs() < 5.0 || (RECT.left + RECT.width - point.x).abs() < 5.0
        });
        let reaches_vert = map.line.iter().any(|point| {
            (point.y - RECT.top).abs() < 5.0 || (RECT.top + RECT.height - point.y).abs() < 5.0
        });
        assert!(reaches_side, "long straight should reach a side edge");
        assert!(
            !reaches_vert,
            "uniform scale must not stretch a straight onto the vertical edges"
        );
        let start = map.line.first().copied().expect("start");
        let end = map.line.last().copied().expect("end");
        assert!(
            (start.y - end.y).abs() < 0.5,
            "a straight must stay straight under uniform scale"
        );
    }

    fn flatten_grade_runs(runs: &[MapGradeRun]) -> Vec<Pt> {
        let mut out = Vec::new();
        for run in runs {
            for (index, point) in run.points.iter().enumerate() {
                if index == 0 && out.last() == Some(point) {
                    continue;
                }
                out.push(*point);
            }
        }
        out
    }

    fn open_line_flat_then_climb(length_m: f64, switch_m: f64) -> SegmentPath {
        SegmentPath {
            length_m,
            wraps: false,
            sample: Box::new(move |distance_m| {
                let t = (distance_m / length_m).clamp(0.0, 1.0) as f32;
                [t * 1000.0, 0.0, 0.0]
            }),
            tangent: Box::new(|_| [1.0, 0.0, 0.0]),
            grade: Box::new(
                move |distance_m| {
                    if distance_m < switch_m { 0.0 } else { 5.0 }
                },
            ),
        }
    }

    #[test]
    fn ahead_grade_runs_split_on_grade_change() {
        let path = open_line_flat_then_climb(2_000.0, 1_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let rider = 400.0;
        let split = map.split_ridden_ahead(&path, rider);
        let ramps: Vec<u8> = split.ahead_grade_runs.iter().map(|run| run.ramp).collect();
        assert!(
            ramps.len() >= 2,
            "flat then climb ahead should yield at least two grade runs, got {ramps:?}"
        );
        assert!(ramps.iter().any(|r| *r != ramps[0]));
    }

    #[test]
    fn flat_ahead_grade_runs_use_ramp_zero() {
        let path = open_line_along_x(2_000.0);
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let split = map.split_ridden_ahead(&path, 500.0);
        assert!(!split.ahead_grade_runs.is_empty());
        assert!(
            split.ahead_grade_runs.iter().all(|run| run.ramp == 0),
            "flat road ahead should stay on ramp 0"
        );
    }

    #[test]
    fn downhill_below_minus_one_percent_uses_ramp_one() {
        let path = SegmentPath {
            length_m: 1_000.0,
            wraps: false,
            sample: Box::new(|distance_m| {
                let t = (distance_m / 1_000.0).clamp(0.0, 1.0) as f32;
                [t * 500.0, 0.0, 0.0]
            }),
            tangent: Box::new(|_| [1.0, 0.0, 0.0]),
            grade: Box::new(|_| -2.0),
        };
        let map = MiniMap::build_closed_or_open(&path, RECT);
        let split = map.split_ridden_ahead(&path, 0.0);
        assert!(!split.ahead_grade_runs.is_empty());
        assert!(
            split.ahead_grade_runs.iter().all(|run| run.ramp == 1),
            "downhill under -1 % should paint ramp 1"
        );
    }

    #[test]
    fn orient_keeps_grade_runs_aligned_with_ahead() {
        let path = open_line_flat_then_climb(4_000.0, 2_000.0);
        let rider = 1_500.0;
        let map = MiniMap::build(&path, RECT, rider);
        let rider_mark = map.project(&path, rider).expect("rider");
        let split_before = map.split_ridden_ahead(&path, rider);
        let mut frame = MinimapFrame {
            line: map.line.clone(),
            split: split_before.clone(),
            rider: Some(rider_mark),
            ..MinimapFrame::default()
        };
        frame.orient_heading_up(RECT, rider_mark.heading_x, rider_mark.heading_y);
        let flattened = flatten_grade_runs(&frame.split.ahead_grade_runs);
        assert_eq!(
            flattened.len(),
            frame.split.ahead.len(),
            "grade runs should cover every ahead vertex"
        );
        for (left, right) in flattened.iter().zip(&frame.split.ahead) {
            assert!(
                px_dist(*left, *right) < 0.01,
                "grade-run point should match the ahead polyline after transform"
            );
        }
        assert_eq!(flattened.first(), frame.split.ahead.first());
        assert_eq!(flattened.last(), frame.split.ahead.last());
    }
}
