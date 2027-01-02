//! Bake a [`SightlineTable`] from a closed-course height grid and target samples.
//!
//! Storage and queries live in `pp-world`. This module fills the 16 m height
//! grid, traces terrain rays, and writes one bitset per viewpoint. See Step 10
//! in `docs/performance-decisions.md`.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};

use pp_course::{Course, GalleryKind};
use pp_world::{
    Field, GroundPlan, PlacedLandmark, SIGHTLINE_EYE_M, SIGHTLINE_GRID_M, SIGHTLINE_ROAD_CELL_M,
    SIGHTLINE_ROAD_TARGET_M, SIGHTLINE_VIEW_STEP_M, SightlineBits, SightlineGrid, SightlineTable,
    SightlineTarget, SightlineViewpoint, fill_road_gaps,
};
use rayon::prelude::*;

use crate::types::{
    CenterPoint, LoadError, PreparedArch, PreparedBridge, PreparedGalleryPiece, PreparedRiver,
    PreparedWaterKind,
};

/// Extra ground around the course bounds for the height grid, in meters.
const GRID_PAD_M: f32 = 256.0;
/// Corridor chunk edge, matching [`pp_world::ChunkGrid::DEFAULT_EDGE_M`].
const CHUNK_M: f32 = 128.0;
/// Landmark sample heights above the site origin, in meters.
const LANDMARK_LOW_M: f32 = 4.0;
const LANDMARK_HIGH_M: f32 = 12.0;
/// Bridge sample height above the road, in meters.
const BRIDGE_TARGET_M: f32 = 2.0;
/// Gallery and arch sample height above the piece origin, in meters.
const STRUCTURE_TARGET_M: f32 = 4.0;
/// River sample height above the water surface, in meters.
const RIVER_TARGET_M: f32 = 1.0;
/// River centreline sample spacing, in meters.
const RIVER_STEP_M: f32 = 64.0;
/// Bridge spans longer than this also sample both ends, in meters.
const BRIDGE_LONG_M: f64 = 64.0;

/// One world point that can set a target bit.
#[derive(Clone, Copy, Debug)]
pub struct SightlineBakeSample {
    /// Index into the table target list.
    pub target: usize,
    /// World position of the sample, in meters.
    pub position: [f32; 3],
}

/// Inputs for a synthetic or course bake.
pub struct SightlineBakeInput<'a> {
    /// Height grid the rays sample.
    pub grid: &'a SightlineGrid,
    /// Lap length in travel-order meters.
    pub lap_m: f32,
    /// True when the course is a closed loop.
    pub closed: bool,
    /// Travel distance of each viewpoint, in meters.
    pub viewpoint_m: &'a [f32],
    /// Eye position of each viewpoint.
    pub viewpoint_eye: &'a [[f32; 3]],
    /// Target list. Road cells occupy the first entries, in order.
    pub targets: Vec<SightlineTarget>,
    /// Sample points. Several samples may share one target.
    pub samples: &'a [SightlineBakeSample],
    /// Inclusive rock-tunnel spans `[start_m, end_m]` in travel order.
    pub tunnel_spans: &'a [(f32, f32)],
    /// Travel distance of each road-cell midpoint, parallel to road targets.
    pub road_mids: &'a [f32],
}

/// Closed-world pieces the production bake reads.
pub struct ClosedSightlineBake<'a> {
    /// Course whose centreline, galleries, and lap the bake follows.
    pub course: &'a Course,
    /// Height field sampled outside corridor chunks.
    pub field: &'a Field,
    /// Corridor chunk heights.
    pub ground: &'a GroundPlan,
    /// Centreline samples used for grid bounds.
    pub samples: &'a [CenterPoint],
    /// Placed landmark sites.
    pub placed: &'a [PlacedLandmark],
    /// Bridge decks.
    pub bridges: &'a [PreparedBridge],
    /// Gallery and tunnel pieces, including cliff creases.
    pub galleries: &'a [PreparedGalleryPiece],
    /// Planned rivers. Water-table planes are skipped.
    pub rivers: &'a [PreparedRiver],
    /// Start arch, when the course has one.
    pub arch: Option<&'a PreparedArch>,
}

/// Bake sightlines for a prepared closed world.
pub fn bake_closed_sightlines(
    world: &ClosedSightlineBake<'_>,
    cancel: &AtomicBool,
) -> Result<SightlineTable, LoadError> {
    check_cancel(cancel)?;
    let course = world.course;
    let lap_m = course.length_m() as f32;
    let closed = course.is_closed();
    let grid = build_height_grid(world, cancel)?;
    let (viewpoint_m, viewpoint_eye) = viewpoint_eyes(course, lap_m);
    let tunnel_spans = rock_tunnel_spans(course);
    let mut targets = Vec::new();
    let mut samples = Vec::new();
    let mut road_mids = Vec::new();
    push_road_targets(
        course,
        lap_m,
        &tunnel_spans,
        &mut targets,
        &mut samples,
        &mut road_mids,
    );
    push_landmark_targets(world.placed, &mut targets, &mut samples);
    push_bridge_targets(course, world.bridges, &mut targets, &mut samples);
    push_gallery_targets(world.galleries, &mut targets, &mut samples);
    if let Some(arch) = world.arch {
        let index = targets.len();
        targets.push(SightlineTarget::Arch);
        samples.push(SightlineBakeSample {
            target: index,
            position: [
                arch.origin[0],
                arch.origin[1] + STRUCTURE_TARGET_M,
                arch.origin[2],
            ],
        });
    }
    push_river_targets(world.rivers, &mut targets, &mut samples);
    bake_sightline_table(
        &SightlineBakeInput {
            grid: &grid,
            lap_m,
            closed,
            viewpoint_m: &viewpoint_m,
            viewpoint_eye: &viewpoint_eye,
            targets,
            samples: &samples,
            tunnel_spans: &tunnel_spans,
            road_mids: &road_mids,
        },
        cancel,
    )
}

/// Trace rays on `input` and return the filled table.
pub fn bake_sightline_table(
    input: &SightlineBakeInput<'_>,
    cancel: &AtomicBool,
) -> Result<SightlineTable, LoadError> {
    check_cancel(cancel)?;
    if input.viewpoint_m.len() != input.viewpoint_eye.len() {
        return Err(LoadError::Failed(
            "sightline viewpoint distances and eyes differ".to_owned(),
        ));
    }
    let target_n = input.targets.len();
    let road_cells = input
        .targets
        .iter()
        .take_while(|t| matches!(t, SightlineTarget::Road { .. }))
        .count();
    let baked: Result<Vec<SightlineViewpoint>, LoadError> = input
        .viewpoint_eye
        .par_iter()
        .enumerate()
        .map(|(i, eye)| {
            check_cancel(cancel)?;
            Ok(bake_viewpoint(
                input,
                *eye,
                input.viewpoint_m[i],
                target_n,
                road_cells,
            ))
        })
        .collect();
    let mut viewpoints = baked?;
    apply_tunnel_unions(
        &mut viewpoints,
        input.viewpoint_m,
        input.tunnel_spans,
        input.closed,
        input.lap_m,
    );
    for viewpoint in &mut viewpoints {
        fill_road_gaps(&mut viewpoint.bits, road_cells, input.closed);
        clear_tunnel_road_bits(
            &mut viewpoint.bits,
            road_cells,
            input.road_mids,
            input.tunnel_spans,
        );
    }
    Ok(SightlineTable::new(
        input.lap_m,
        input.closed,
        SIGHTLINE_VIEW_STEP_M,
        input.targets.clone(),
        viewpoints,
    ))
}

fn bake_viewpoint(
    input: &SightlineBakeInput<'_>,
    eye: [f32; 3],
    viewpoint_m: f32,
    target_n: usize,
    road_cells: usize,
) -> SightlineViewpoint {
    let mut bits = SightlineBits::new(target_n);
    let mut reach_m = 0.0_f32;
    let inside_tunnel = tunnel_at(viewpoint_m, input.tunnel_spans).is_some();
    for sample in input.samples {
        if sample.target < road_cells {
            if inside_tunnel {
                continue;
            }
            if let Some(&mid) = input.road_mids.get(sample.target)
                && tunnel_at(mid, input.tunnel_spans).is_some()
            {
                continue;
            }
        }
        if !input.grid.ray_clear(eye, sample.position) {
            continue;
        }
        bits.set(sample.target);
        reach_m = reach_m.max(horizontal_m(eye, sample.position));
    }
    SightlineViewpoint { bits, reach_m }
}

fn apply_tunnel_unions(
    viewpoints: &mut [SightlineViewpoint],
    viewpoint_m: &[f32],
    tunnel_spans: &[(f32, f32)],
    closed: bool,
    lap_m: f32,
) {
    if viewpoints.is_empty() || tunnel_spans.is_empty() {
        return;
    }
    let original = viewpoints.to_vec();
    for (i, viewpoint) in viewpoints.iter_mut().enumerate() {
        let Some(span) = tunnel_at(viewpoint_m[i], tunnel_spans) else {
            continue;
        };
        let mut bits = SightlineBits::new(viewpoint.bits.len());
        let mut reach_m = 0.0_f32;
        if let Some(outside) =
            nearest_outside(viewpoint_m, span.0, true, tunnel_spans, closed, lap_m)
        {
            bits.union(&original[outside].bits);
            reach_m = reach_m.max(original[outside].reach_m);
        }
        if let Some(outside) =
            nearest_outside(viewpoint_m, span.1, false, tunnel_spans, closed, lap_m)
        {
            bits.union(&original[outside].bits);
            reach_m = reach_m.max(original[outside].reach_m);
        }
        viewpoint.bits = bits;
        viewpoint.reach_m = reach_m;
    }
}

fn nearest_outside(
    viewpoint_m: &[f32],
    portal_m: f32,
    before: bool,
    tunnel_spans: &[(f32, f32)],
    closed: bool,
    lap_m: f32,
) -> Option<usize> {
    let mut best: Option<(usize, f32)> = None;
    for (i, &d) in viewpoint_m.iter().enumerate() {
        if tunnel_at(d, tunnel_spans).is_some() {
            continue;
        }
        let delta = if before {
            travel_behind(d, portal_m, closed, lap_m)
        } else {
            travel_ahead(d, portal_m, closed, lap_m)
        };
        if delta < 0.0 {
            continue;
        }
        if best.is_none_or(|(_, best_d)| delta < best_d) {
            best = Some((i, delta));
        }
    }
    best.map(|(i, _)| i)
}

fn travel_behind(view_m: f32, portal_m: f32, closed: bool, lap_m: f32) -> f32 {
    if view_m <= portal_m {
        portal_m - view_m
    } else if closed && lap_m > 0.0 {
        portal_m + lap_m - view_m
    } else {
        -1.0
    }
}

fn travel_ahead(view_m: f32, portal_m: f32, closed: bool, lap_m: f32) -> f32 {
    if view_m >= portal_m {
        view_m - portal_m
    } else if closed && lap_m > 0.0 {
        view_m + lap_m - portal_m
    } else {
        -1.0
    }
}

fn clear_tunnel_road_bits(
    bits: &mut SightlineBits,
    road_cells: usize,
    road_mids: &[f32],
    tunnel_spans: &[(f32, f32)],
) {
    if tunnel_spans.is_empty() {
        return;
    }
    let mut kept = SightlineBits::new(bits.len());
    for i in bits.iter() {
        if i < road_cells
            && road_mids
                .get(i)
                .is_some_and(|&mid| tunnel_at(mid, tunnel_spans).is_some())
        {
            continue;
        }
        kept.set(i);
    }
    *bits = kept;
}

fn tunnel_at(distance_m: f32, spans: &[(f32, f32)]) -> Option<(f32, f32)> {
    spans
        .iter()
        .copied()
        .find(|&(lo, hi)| distance_m > lo && distance_m < hi)
}

fn rock_tunnel_spans(course: &Course) -> Vec<(f32, f32)> {
    course
        .galleries()
        .iter()
        .filter(|gallery| gallery.kind == GalleryKind::RockTunnel)
        .map(|gallery| {
            (
                gallery.start_m as f32,
                (gallery.start_m + gallery.length_m) as f32,
            )
        })
        .collect()
}

fn viewpoint_eyes(course: &Course, lap_m: f32) -> (Vec<f32>, Vec<[f32; 3]>) {
    let mut distances = Vec::new();
    let mut eyes = Vec::new();
    let mut d = 0.0_f32;
    while d < lap_m {
        let at = course.position_at(f64::from(d));
        distances.push(d);
        eyes.push([at[0], at[1] + SIGHTLINE_EYE_M, at[2]]);
        d += SIGHTLINE_VIEW_STEP_M;
    }
    if distances.is_empty() {
        let at = course.position_at(0.0);
        distances.push(0.0);
        eyes.push([at[0], at[1] + SIGHTLINE_EYE_M, at[2]]);
    }
    (distances, eyes)
}

fn push_road_targets(
    course: &Course,
    lap_m: f32,
    tunnel_spans: &[(f32, f32)],
    targets: &mut Vec<SightlineTarget>,
    samples: &mut Vec<SightlineBakeSample>,
    road_mids: &mut Vec<f32>,
) {
    let cells = road_cell_count(lap_m);
    for cell in 0..cells {
        let start = cell as f32 * SIGHTLINE_ROAD_CELL_M;
        let end = ((cell + 1) as f32 * SIGHTLINE_ROAD_CELL_M).min(lap_m);
        let mid = ((start + end) * 0.5).clamp(0.0, lap_m);
        targets.push(SightlineTarget::Road { cell });
        road_mids.push(mid);
        if tunnel_at(mid, tunnel_spans).is_some() {
            continue;
        }
        let at = course.position_at(f64::from(mid));
        samples.push(SightlineBakeSample {
            target: cell,
            position: [at[0], at[1] + SIGHTLINE_ROAD_TARGET_M, at[2]],
        });
    }
}

fn road_cell_count(lap_m: f32) -> usize {
    if lap_m <= 0.0 {
        0
    } else {
        (lap_m / SIGHTLINE_ROAD_CELL_M).ceil() as usize
    }
}

fn push_landmark_targets(
    placed: &[PlacedLandmark],
    targets: &mut Vec<SightlineTarget>,
    samples: &mut Vec<SightlineBakeSample>,
) {
    for (index, site) in placed.iter().enumerate() {
        targets.push(SightlineTarget::Landmark(index));
        for height in [LANDMARK_LOW_M, LANDMARK_HIGH_M] {
            samples.push(SightlineBakeSample {
                target: targets.len() - 1,
                position: [site.x, site.ground_y + height, site.z],
            });
        }
    }
}

fn push_bridge_targets(
    course: &Course,
    bridges: &[PreparedBridge],
    targets: &mut Vec<SightlineTarget>,
    samples: &mut Vec<SightlineBakeSample>,
) {
    for (index, bridge) in bridges.iter().enumerate() {
        targets.push(SightlineTarget::Bridge(index));
        let target = targets.len() - 1;
        let mid = (bridge.travel_start_m + bridge.travel_end_m) * 0.5;
        push_road_height_sample(course, mid, BRIDGE_TARGET_M, target, samples);
        if (bridge.travel_end_m - bridge.travel_start_m).abs() > BRIDGE_LONG_M {
            push_road_height_sample(
                course,
                bridge.travel_start_m,
                BRIDGE_TARGET_M,
                target,
                samples,
            );
            push_road_height_sample(
                course,
                bridge.travel_end_m,
                BRIDGE_TARGET_M,
                target,
                samples,
            );
        }
    }
}

fn push_road_height_sample(
    course: &Course,
    distance_m: f64,
    height_m: f32,
    target: usize,
    samples: &mut Vec<SightlineBakeSample>,
) {
    let at = course.position_at(distance_m);
    samples.push(SightlineBakeSample {
        target,
        position: [at[0], at[1] + height_m, at[2]],
    });
}

fn push_gallery_targets(
    galleries: &[PreparedGalleryPiece],
    targets: &mut Vec<SightlineTarget>,
    samples: &mut Vec<SightlineBakeSample>,
) {
    for (index, piece) in galleries.iter().enumerate() {
        if piece.is_cliff {
            continue;
        }
        targets.push(SightlineTarget::Gallery(index));
        samples.push(SightlineBakeSample {
            target: targets.len() - 1,
            position: [
                piece.position[0],
                piece.position[1] + STRUCTURE_TARGET_M,
                piece.position[2],
            ],
        });
    }
}

fn push_river_targets(
    rivers: &[PreparedRiver],
    targets: &mut Vec<SightlineTarget>,
    samples: &mut Vec<SightlineBakeSample>,
) {
    for (index, river) in rivers.iter().enumerate() {
        let PreparedWaterKind::Ribbon { centerline, .. } = &river.kind else {
            continue;
        };
        targets.push(SightlineTarget::River(index));
        let target = targets.len() - 1;
        for point in sample_polyline(centerline, RIVER_STEP_M) {
            samples.push(SightlineBakeSample {
                target,
                position: [point[0], point[1] + RIVER_TARGET_M, point[2]],
            });
        }
    }
}

fn sample_polyline(points: &[[f32; 3]], step_m: f32) -> Vec<[f32; 3]> {
    if points.is_empty() {
        return Vec::new();
    }
    let mut out = vec![points[0]];
    if points.len() == 1 || step_m <= 0.0 {
        return out;
    }
    let mut next = step_m;
    let mut travelled = 0.0_f32;
    for pair in points.windows(2) {
        let a = pair[0];
        let b = pair[1];
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        let dz = b[2] - a[2];
        let seg = (dx * dx + dz * dz).sqrt();
        if seg <= 1.0e-4 {
            continue;
        }
        while next <= travelled + seg {
            let t = (next - travelled) / seg;
            out.push([a[0] + dx * t, a[1] + dy * t, a[2] + dz * t]);
            next += step_m;
        }
        travelled += seg;
    }
    let last = points[points.len() - 1];
    if out.last().is_none_or(|p| horizontal_m(*p, last) > 1.0) {
        out.push(last);
    }
    out
}

fn build_height_grid(
    world: &ClosedSightlineBake<'_>,
    cancel: &AtomicBool,
) -> Result<SightlineGrid, LoadError> {
    let (min_x, max_x, min_z, max_z) = course_bounds(world.course, world.samples);
    let origin = [min_x - GRID_PAD_M, min_z - GRID_PAD_M];
    let width = (((max_x - min_x) + 2.0 * GRID_PAD_M) / SIGHTLINE_GRID_M).ceil() as usize + 1;
    let depth = (((max_z - min_z) + 2.0 * GRID_PAD_M) / SIGHTLINE_GRID_M).ceil() as usize + 1;
    let chunks: HashMap<(i32, i32), &pp_world::PlannedChunk> = world
        .ground
        .chunks
        .iter()
        .map(|chunk| ((chunk.cx, chunk.cz), chunk))
        .collect();
    let water_y = world.field.water_table_y();
    let mut heights = vec![0.0_f32; width.saturating_mul(depth)];
    heights
        .par_chunks_mut(width)
        .enumerate()
        .try_for_each(|(iz, row)| {
            if cancel.load(Ordering::Relaxed) {
                return Err(LoadError::Cancelled);
            }
            let z = origin[1] + iz as f32 * SIGHTLINE_GRID_M;
            for (ix, slot) in row.iter_mut().enumerate() {
                let x = origin[0] + ix as f32 * SIGHTLINE_GRID_M;
                let mut y = sample_ground(world.field, &chunks, x, z);
                if let Some(wy) = water_y {
                    y = y.max(wy);
                }
                *slot = y;
            }
            Ok(())
        })?;
    Ok(SightlineGrid::new(
        origin,
        SIGHTLINE_GRID_M,
        width,
        depth,
        heights,
    ))
}

fn course_bounds(course: &Course, samples: &[CenterPoint]) -> (f32, f32, f32, f32) {
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    let mut consider = |p: [f32; 3]| {
        min_x = min_x.min(p[0]);
        max_x = max_x.max(p[0]);
        min_z = min_z.min(p[2]);
        max_z = max_z.max(p[2]);
    };
    if samples.is_empty() {
        let length = course.length_m();
        let mut d = 0.0;
        while d < length {
            consider(course.position_at(d));
            d += 16.0;
        }
        consider(course.position_at(length));
    } else {
        for sample in samples {
            consider(sample.position);
        }
    }
    if !min_x.is_finite() {
        return (0.0, 0.0, 0.0, 0.0);
    }
    (min_x, max_x, min_z, max_z)
}

fn sample_ground(
    field: &Field,
    chunks: &HashMap<(i32, i32), &pp_world::PlannedChunk>,
    x: f32,
    z: f32,
) -> f32 {
    if let Some(chunk) = corridor_chunk(chunks, x, z) {
        chunk_height(chunk, x, z)
    } else {
        field.height(x, z)
    }
}

fn corridor_chunk<'a>(
    chunks: &'a HashMap<(i32, i32), &'a pp_world::PlannedChunk>,
    x: f32,
    z: f32,
) -> Option<&'a pp_world::PlannedChunk> {
    let cx = (x / CHUNK_M).floor() as i32;
    let cz = (z / CHUNK_M).floor() as i32;
    if let Some(chunk) = chunks.get(&(cx, cz)) {
        return Some(*chunk);
    }
    for dx in [-1, 0] {
        for dz in [-1, 0] {
            if dx == 0 && dz == 0 {
                continue;
            }
            let key = (cx + dx, cz + dz);
            if let Some(chunk) = chunks.get(&key)
                && point_in_chunk(chunk, x, z)
            {
                return Some(*chunk);
            }
        }
    }
    None
}

fn point_in_chunk(chunk: &pp_world::PlannedChunk, x: f32, z: f32) -> bool {
    let min_x = chunk.cx as f32 * CHUNK_M;
    let min_z = chunk.cz as f32 * CHUNK_M;
    x >= min_x - 1.0e-3
        && x <= min_x + CHUNK_M + 1.0e-3
        && z >= min_z - 1.0e-3
        && z <= min_z + CHUNK_M + 1.0e-3
}

fn chunk_height(chunk: &pp_world::PlannedChunk, x: f32, z: f32) -> f32 {
    let n = (chunk.steps + 1).max(1) as usize;
    if chunk.cell <= 0.0 || chunk.heights.len() < n * n {
        return 0.0;
    }
    let origin_x = chunk.cx as f32 * CHUNK_M;
    let origin_z = chunk.cz as f32 * CHUNK_M;
    let max = (n - 1) as f32;
    let gx = ((x - origin_x) / chunk.cell).clamp(0.0, max);
    let gz = ((z - origin_z) / chunk.cell).clamp(0.0, max);
    let x0 = gx.floor() as usize;
    let z0 = gz.floor() as usize;
    let x1 = (x0 + 1).min(n - 1);
    let z1 = (z0 + 1).min(n - 1);
    let tx = gx - x0 as f32;
    let tz = gz - z0 as f32;
    let h00 = chunk.heights[z0 * n + x0];
    let h10 = chunk.heights[z0 * n + x1];
    let h01 = chunk.heights[z1 * n + x0];
    let h11 = chunk.heights[z1 * n + x1];
    let h0 = h00 + (h10 - h00) * tx;
    let h1 = h01 + (h11 - h01) * tx;
    h0 + (h1 - h0) * tz
}

fn horizontal_m(a: [f32; 3], b: [f32; 3]) -> f32 {
    let dx = b[0] - a[0];
    let dz = b[2] - a[2];
    (dx * dx + dz * dz).sqrt()
}

fn check_cancel(cancel: &AtomicBool) -> Result<(), LoadError> {
    if cancel.load(Ordering::Relaxed) {
        Err(LoadError::Cancelled)
    } else {
        Ok(())
    }
}

#[cfg(test)]
#[path = "sightline_tests.rs"]
mod tests;
