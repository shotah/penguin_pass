//! Fitted 8 m corridor-proxy heights so distant ground stays under the road.

use std::collections::{HashMap, HashSet};
use std::sync::atomic::{AtomicBool, Ordering};

use pp_course::Course;
use pp_ground::ROAD_BED_CLEARANCE_M;
use pp_theme::Theme;
use pp_world::{Field, GroundPlan, PlannedChunk};
use rayon::prelude::*;

use crate::road::{TRAIL_WIDTH_M, flat_right, road_bank_tyre_dy, smoothed_road_bank_rad};
use crate::terrain::crossing_travel_spans;
use crate::terrain::mesh::{
    build_corridor_proxy_mesh_from_chunk, corridor_proxy_mesh_from_heights,
};
use crate::types::{LoadError, MeshData};

const CHUNK_M: f32 = 128.0;
const FIT_CELL_M: f32 = 8.0;
pub(crate) const FIT_STEPS: i32 = 16;
pub(crate) const FIT_N: i32 = FIT_STEPS + 1;
const ROAD_NEAR_M: f32 = 8.0;
const CLEAR_M: f32 = 0.3;
const COVER_M: f32 = 0.05;
const SAMPLE_STEP_M: f64 = 2.0;
const CARRIAGEWAY_HALF_M: f32 = 2.40;

/// Fitted `8 m` vertex heights for one corridor chunk.
#[derive(Clone, Debug)]
pub struct ProxyFit {
    /// Chunk x index.
    pub cx: i32,
    /// Chunk z index.
    pub cz: i32,
    /// Row-major heights, `(16 + 1)` squared.
    pub heights: Vec<f32>,
    /// Row-major road-distance `UV.x`, same layout as `heights`.
    pub road_uvs: Vec<f32>,
}

/// Bake fitted 8 m proxy heights for corridor chunks near the main road.
///
/// Trough courses skip this bake and return an empty list.
pub(crate) fn bake_proxy_fits(
    course: &Course,
    field: &Field,
    ground: &GroundPlan,
    trail: bool,
    cancel: &AtomicBool,
) -> Result<Vec<ProxyFit>, LoadError> {
    if course.trough().is_some() || field.trough().is_some() {
        return Ok(Vec::new());
    }
    check_cancel(cancel)?;
    let chunks = chunk_index(ground);
    let fitted = fitted_chunk_coords(course, ground);
    if fitted.is_empty() {
        return Ok(Vec::new());
    }
    let sampled: Vec<ProxyFit> = fitted
        .par_iter()
        .map(|&(cx, cz)| {
            let chunk = chunks.get(&(cx, cz)).copied();
            ProxyFit {
                cx,
                cz,
                heights: sample_fit_heights(field, chunk, cx, cz),
                road_uvs: Vec::new(),
            }
        })
        .collect();
    check_cancel(cancel)?;
    let mut grid = HashMap::new();
    for fit in &sampled {
        write_chunk_into_grid(&mut grid, fit);
    }
    let probes = road_probes(course, trail);
    fit_grid_under_road(field, &chunks, &probes, &mut grid);
    check_cancel(cancel)?;
    let mut fits = sampled;
    for fit in &mut fits {
        read_chunk_from_grid(&grid, fit);
    }
    fits.par_iter_mut().for_each(|fit| {
        fit.road_uvs = sample_road_uvs(field, fit.cx, fit.cz);
    });
    Ok(fits)
}

/// Corridor proxy mesh: fitted `8 m` grid when `fits` has this chunk, else `32 m`.
#[must_use]
pub fn build_fitted_corridor_proxy_mesh(
    field: &Field,
    chunk: &PlannedChunk,
    fits: &[ProxyFit],
    theme: &Theme,
    textured: bool,
) -> MeshData {
    if let Some(fit) = fits
        .iter()
        .find(|fit| fit.cx == chunk.cx && fit.cz == chunk.cz)
    {
        let mut mesh = corridor_proxy_mesh_from_heights(
            field,
            theme,
            chunk.cx,
            chunk.cz,
            textured,
            &fit.heights,
            FIT_STEPS,
        );
        write_fitted_road_uvs(fit, &mut mesh);
        mesh
    } else {
        build_corridor_proxy_mesh_from_chunk(field, chunk, theme, textured)
    }
}

/// Height of the triangulated proxy at `(x, z)`, using fitted 8 m cells when present.
#[cfg(test)]
#[must_use]
pub(crate) fn proxy_surface_y(
    field: &Field,
    ground: &GroundPlan,
    fits: &[ProxyFit],
    x: f32,
    z: f32,
) -> Option<f32> {
    let cx = (x / CHUNK_M).floor() as i32;
    let cz = (z / CHUNK_M).floor() as i32;
    if let Some(fit) = fits.iter().find(|fit| fit.cx == cx && fit.cz == cz) {
        return Some(triangulate_chunk(
            &fit.heights,
            FIT_STEPS,
            FIT_CELL_M,
            cx,
            cz,
            x,
            z,
        ));
    }
    let chunk = crate::terrain::find_planned_chunk(ground, cx, cz)?;
    let heights =
        crate::terrain::mesh::corridor_proxy_vertex_heights(field, Some(chunk), chunk.cx, chunk.cz);
    Some(triangulate_chunk(&heights, 4, 32.0, cx, cz, x, z))
}

fn check_cancel(cancel: &AtomicBool) -> Result<(), LoadError> {
    if cancel.load(Ordering::Relaxed) {
        Err(LoadError::Cancelled)
    } else {
        Ok(())
    }
}

fn chunk_index(ground: &GroundPlan) -> HashMap<(i32, i32), &PlannedChunk> {
    ground
        .chunks
        .iter()
        .map(|chunk| ((chunk.cx, chunk.cz), chunk))
        .collect()
}

fn fitted_chunk_coords(course: &Course, ground: &GroundPlan) -> Vec<(i32, i32)> {
    let occupied: HashSet<(i32, i32)> = ground.chunks.iter().map(|c| (c.cx, c.cz)).collect();
    let mut near = HashSet::new();
    let length = course.length_m();
    let mut distance = 0.0;
    while distance < length {
        let pos = course.position_at(distance);
        mark_near_chunks(&occupied, &mut near, pos[0], pos[2]);
        distance += SAMPLE_STEP_M;
    }
    let mut coords: Vec<(i32, i32)> = near.into_iter().collect();
    coords.sort_unstable();
    coords
}

fn mark_near_chunks(
    occupied: &HashSet<(i32, i32)>,
    near: &mut HashSet<(i32, i32)>,
    x: f32,
    z: f32,
) {
    let cx0 = ((x - ROAD_NEAR_M) / CHUNK_M).floor() as i32;
    let cx1 = ((x + ROAD_NEAR_M) / CHUNK_M).floor() as i32;
    let cz0 = ((z - ROAD_NEAR_M) / CHUNK_M).floor() as i32;
    let cz1 = ((z + ROAD_NEAR_M) / CHUNK_M).floor() as i32;
    for cz in cz0..=cz1 {
        for cx in cx0..=cx1 {
            if !occupied.contains(&(cx, cz)) {
                continue;
            }
            if chunk_near_point(cx, cz, x, z, ROAD_NEAR_M) {
                near.insert((cx, cz));
            }
        }
    }
}

fn chunk_near_point(cx: i32, cz: i32, x: f32, z: f32, reach: f32) -> bool {
    let x0 = cx as f32 * CHUNK_M;
    let z0 = cz as f32 * CHUNK_M;
    let dx = if x < x0 {
        x0 - x
    } else if x > x0 + CHUNK_M {
        x - (x0 + CHUNK_M)
    } else {
        0.0
    };
    let dz = if z < z0 {
        z0 - z
    } else if z > z0 + CHUNK_M {
        z - (z0 + CHUNK_M)
    } else {
        0.0
    };
    dx * dx + dz * dz <= reach * reach
}

fn sample_fit_heights(field: &Field, chunk: Option<&PlannedChunk>, cx: i32, cz: i32) -> Vec<f32> {
    let origin_x = cx as f32 * CHUNK_M;
    let origin_z = cz as f32 * CHUNK_M;
    let mut heights = vec![0.0_f32; (FIT_N * FIT_N) as usize];
    for iz in 0..FIT_N {
        for ix in 0..FIT_N {
            let x = origin_x + ix as f32 * FIT_CELL_M;
            let z = origin_z + iz as f32 * FIT_CELL_M;
            heights[(iz * FIT_N + ix) as usize] = sample_source_height(field, chunk, x, z);
        }
    }
    heights
}

fn sample_source_height(field: &Field, chunk: Option<&PlannedChunk>, x: f32, z: f32) -> f32 {
    let Some(chunk) = chunk else {
        return field.height(x, z);
    };
    if chunk.cell > FIT_CELL_M + 1.0e-3 {
        return field.height(x, z);
    }
    interpolate_chunk(chunk, x, z).unwrap_or_else(|| field.height(x, z))
}

fn interpolate_chunk(chunk: &PlannedChunk, x: f32, z: f32) -> Option<f32> {
    let origin_x = chunk.cx as f32 * CHUNK_M;
    let origin_z = chunk.cz as f32 * CHUNK_M;
    let lx = ((x - origin_x) / chunk.cell).clamp(0.0, chunk.steps as f32);
    let lz = ((z - origin_z) / chunk.cell).clamp(0.0, chunk.steps as f32);
    let ix = lx.floor() as i32;
    let iz = lz.floor() as i32;
    let n = chunk.steps + 1;
    let ix1 = (ix + 1).min(chunk.steps);
    let iz1 = (iz + 1).min(chunk.steps);
    let tx = lx - ix as f32;
    let tz = lz - iz as f32;
    let h = |x: i32, z: i32| chunk.heights[(z * n + x) as usize];
    let h00 = h(ix, iz);
    let h10 = h(ix1, iz);
    let h01 = h(ix, iz1);
    let h11 = h(ix1, iz1);
    Some(h00 + (h10 - h00) * tx + (h01 - h00) * tz + (h00 - h10 - h01 + h11) * tx * tz)
}

fn write_chunk_into_grid(grid: &mut HashMap<(i32, i32), f32>, fit: &ProxyFit) {
    let gx0 = fit.cx * FIT_STEPS;
    let gz0 = fit.cz * FIT_STEPS;
    for iz in 0..FIT_N {
        for ix in 0..FIT_N {
            let key = (gx0 + ix, gz0 + iz);
            let y = fit.heights[(iz * FIT_N + ix) as usize];
            grid.entry(key)
                .and_modify(|prev| *prev = prev.min(y))
                .or_insert(y);
        }
    }
}

fn read_chunk_from_grid(grid: &HashMap<(i32, i32), f32>, fit: &mut ProxyFit) {
    let gx0 = fit.cx * FIT_STEPS;
    let gz0 = fit.cz * FIT_STEPS;
    for iz in 0..FIT_N {
        for ix in 0..FIT_N {
            if let Some(&y) = grid.get(&(gx0 + ix, gz0 + iz)) {
                fit.heights[(iz * FIT_N + ix) as usize] = y;
            }
        }
    }
}

#[derive(Clone, Copy)]
struct RoadProbe {
    x: f32,
    z: f32,
    road_y: f32,
}

fn road_probes(course: &Course, trail: bool) -> Vec<RoadProbe> {
    let spans = crossing_travel_spans(course);
    let half = if trail {
        TRAIL_WIDTH_M * 0.5
    } else {
        CARRIAGEWAY_HALF_M
    };
    let laterals = [0.0, -half, half];
    let length = course.length_m();
    let mut distances = Vec::new();
    let mut distance = 0.0;
    while distance < length {
        distances.push(distance);
        distance += SAMPLE_STEP_M;
    }
    distances
        .into_par_iter()
        .flat_map(|distance| {
            if skip_road_sample(course, &spans, distance) {
                return Vec::new();
            }
            let pos = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let right = flat_right([tangent[0], tangent[1], tangent[2]]);
            let mut drawn = pos[1] + 0.08;
            if trail {
                drawn -= ROAD_BED_CLEARANCE_M;
            }
            let bank = smoothed_road_bank_rad(course, distance);
            laterals
                .iter()
                .map(|&lateral| RoadProbe {
                    x: pos[0] + right[0] * lateral,
                    z: pos[2] + right[2] * lateral,
                    road_y: drawn + road_bank_tyre_dy(lateral, bank),
                })
                .collect()
        })
        .collect()
}

fn skip_road_sample(course: &Course, spans: &[(f64, f64)], distance_m: f64) -> bool {
    if course.gallery_at(distance_m).is_some() {
        return true;
    }
    // Portal hoods sit just outside the tagged gallery span.
    const PORTAL_HOOD_M: f64 = 16.0;
    if course.gallery_at(distance_m - PORTAL_HOOD_M).is_some()
        || course.gallery_at(distance_m + PORTAL_HOOD_M).is_some()
    {
        return true;
    }
    spans
        .iter()
        .any(|&(start, end)| distance_m >= start && distance_m <= end)
}

fn fit_grid_under_road(
    field: &Field,
    chunks: &HashMap<(i32, i32), &PlannedChunk>,
    probes: &[RoadProbe],
    grid: &mut HashMap<(i32, i32), f32>,
) {
    // One in-place pass: each violating probe lowers only its triangle.
    for probe in probes {
        let Some(surface) = grid_surface_y(grid, probe.x, probe.z) else {
            continue;
        };
        let target = probe.road_y - CLEAR_M;
        if surface <= target {
            continue;
        }
        if detailed_covers_road(field, chunks, probe) {
            continue;
        }
        lower_triangle_to_target(grid, probe.x, probe.z, target);
    }
}

fn detailed_covers_road(
    field: &Field,
    chunks: &HashMap<(i32, i32), &PlannedChunk>,
    probe: &RoadProbe,
) -> bool {
    detailed_height(field, chunks, probe.x, probe.z) > probe.road_y + COVER_M
}

fn detailed_height(
    field: &Field,
    chunks: &HashMap<(i32, i32), &PlannedChunk>,
    x: f32,
    z: f32,
) -> f32 {
    let cx = (x / CHUNK_M).floor() as i32;
    let cz = (z / CHUNK_M).floor() as i32;
    if let Some(chunk) = chunks.get(&(cx, cz)).copied() {
        interpolate_chunk(chunk, x, z).unwrap_or_else(|| field.height(x, z))
    } else {
        field.height(x, z)
    }
}

fn triangle_under_probe(x: f32, z: f32) -> ([(i32, i32); 3], [f32; 3]) {
    let gx = (x / FIT_CELL_M).floor() as i32;
    let gz = (z / FIT_CELL_M).floor() as i32;
    let fx = (x - gx as f32 * FIT_CELL_M) / FIT_CELL_M;
    let fz = (z - gz as f32 * FIT_CELL_M) / FIT_CELL_M;
    if fx + fz <= 1.0 {
        (
            [(gx, gz), (gx + 1, gz), (gx, gz + 1)],
            [1.0 - fx - fz, fx, fz],
        )
    } else {
        (
            [(gx + 1, gz), (gx + 1, gz + 1), (gx, gz + 1)],
            [1.0 - fz, fx + fz - 1.0, 1.0 - fx],
        )
    }
}

fn lower_triangle_to_target(grid: &mut HashMap<(i32, i32), f32>, x: f32, z: f32, target: f32) {
    let (keys, weights) = triangle_under_probe(x, z);
    let mut heights = [0.0_f32; 3];
    for (slot, key) in keys.iter().enumerate() {
        let Some(&y) = grid.get(key) else {
            return;
        };
        heights[slot] = y;
    }
    let surface = weights[0] * heights[0] + weights[1] * heights[1] + weights[2] * heights[2];
    if surface <= target {
        return;
    }
    let mut weighted_excess = 0.0_f32;
    for i in 0..3 {
        if heights[i] > target {
            weighted_excess += weights[i] * (heights[i] - target);
        }
    }
    if weighted_excess <= 1.0e-6 {
        return;
    }
    let scale = ((surface - target) / weighted_excess).clamp(0.0, 1.0);
    for i in 0..3 {
        if heights[i] > target {
            grid.insert(keys[i], heights[i] - scale * (heights[i] - target));
        }
    }
}

fn grid_surface_y(grid: &HashMap<(i32, i32), f32>, x: f32, z: f32) -> Option<f32> {
    let gx = (x / FIT_CELL_M).floor() as i32;
    let gz = (z / FIT_CELL_M).floor() as i32;
    let h00 = *grid.get(&(gx, gz))?;
    let h10 = *grid.get(&(gx + 1, gz))?;
    let h01 = *grid.get(&(gx, gz + 1))?;
    let h11 = *grid.get(&(gx + 1, gz + 1))?;
    let fx = (x - gx as f32 * FIT_CELL_M) / FIT_CELL_M;
    let fz = (z - gz as f32 * FIT_CELL_M) / FIT_CELL_M;
    Some(triangulate_quad(h00, h10, h01, h11, fx, fz))
}

#[cfg(test)]
fn triangulate_chunk(
    heights: &[f32],
    steps: i32,
    cell: f32,
    cx: i32,
    cz: i32,
    x: f32,
    z: f32,
) -> f32 {
    let n = steps + 1;
    let origin_x = cx as f32 * CHUNK_M;
    let origin_z = cz as f32 * CHUNK_M;
    let lx = ((x - origin_x) / cell).clamp(0.0, steps as f32);
    let lz = ((z - origin_z) / cell).clamp(0.0, steps as f32);
    let ix = (lx.floor() as i32).min(steps - 1);
    let iz = (lz.floor() as i32).min(steps - 1);
    let fx = lx - ix as f32;
    let fz = lz - iz as f32;
    let h = |x: i32, z: i32| heights[(z * n + x) as usize];
    triangulate_quad(
        h(ix, iz),
        h(ix + 1, iz),
        h(ix, iz + 1),
        h(ix + 1, iz + 1),
        fx,
        fz,
    )
}

fn sample_road_uvs(field: &Field, cx: i32, cz: i32) -> Vec<f32> {
    let n = FIT_N;
    let origin_x = cx as f32 * CHUNK_M;
    let origin_z = cz as f32 * CHUNK_M;
    let mut uvs = vec![0.0_f32; (n * n) as usize];
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * FIT_CELL_M;
            let z = origin_z + iz as f32 * FIT_CELL_M;
            uvs[(iz * n + ix) as usize] = field
                .road_segment_distance(x, z)
                .clamp(0.0, crate::geom::TERRAIN_ROAD_DIST_MAX_M);
        }
    }
    uvs
}

fn write_fitted_road_uvs(fit: &ProxyFit, mesh: &mut MeshData) {
    let n = (FIT_N * FIT_N) as usize;
    if fit.road_uvs.len() != n {
        return;
    }
    for (idx, &road_dist) in fit.road_uvs.iter().enumerate() {
        mesh.uvs[idx][0] = road_dist;
    }
}

fn triangulate_quad(h00: f32, h10: f32, h01: f32, h11: f32, fx: f32, fz: f32) -> f32 {
    if fx + fz <= 1.0 {
        h00 + fx * (h10 - h00) + fz * (h01 - h00)
    } else {
        (1.0 - fz) * h10 + (fx + fz - 1.0) * h11 + (1.0 - fx) * h01
    }
}

#[cfg(test)]
#[path = "proxy_fit_tests.rs"]
mod tests;
