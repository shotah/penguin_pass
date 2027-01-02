//! Chunk, skirt, and far-terrain mesh emission.

use pp_ground::snapped_edge_height;
use pp_theme::Theme;
use pp_world::{Field, PlannedChunk, PlannedFar, SKIRT_M, Skirt};

use crate::geom::{
    TERRAIN_ROAD_DIST_MAX_M, grid_concavity, grid_normal_f32, grid_slope, slope_at_field, vec3,
    vec3_cross, vec3_normalize, vec3_sub,
};
use crate::road::trail_ground_sink_m;
use crate::terrain::{detail_noise, ground_color_rgba};
use crate::types::MeshData;

pub fn build_chunk_mesh(
    field: &Field,
    theme: &Theme,
    chunk: &PlannedChunk,
    textured: bool,
    trail: bool,
) -> (MeshData, i32) {
    let n = chunk.steps + 1;
    let origin_x = chunk.cx as f32 * 128.0;
    let origin_z = chunk.cz as f32 * 128.0;
    let mut mesh = MeshData::default();
    let snow = field.snow_line();
    let fine_chunk = chunk.cell <= 8.0;
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * chunk.cell;
            let z = origin_z + iz as f32 * chunk.cell;
            let h = chunk.heights[(iz * n + ix) as usize];
            let slope = grid_slope(&chunk.heights, n, ix, iz, chunk.cell);
            let concavity = grid_concavity(&chunk.heights, n, ix, iz, chunk.cell);
            let road_dist = if fine_chunk {
                field
                    .road_segment_distance(x, z)
                    .clamp(0.0, TERRAIN_ROAD_DIST_MAX_M)
            } else {
                TERRAIN_ROAD_DIST_MAX_M
            };
            mesh.normals
                .push(grid_normal_f32(&chunk.heights, n, ix, iz, chunk.cell));
            mesh.colors.push(ground_color_rgba(
                theme,
                h,
                slope,
                detail_noise(x, z),
                textured,
                snow,
            ));
            mesh.uvs.push([road_dist, concavity]);
            mesh.positions.push(vec3(x, h, z));
        }
    }
    let road_near_m = (5.5_f32 + chunk.cell).max(chunk.cell * 0.8);
    let steps = chunk.steps as usize;
    let mut subdivided = vec![false; steps * steps];
    if trail {
        for iz in 0..chunk.steps {
            for ix in 0..chunk.steps {
                let corners = [(ix, iz), (ix + 1, iz), (ix, iz + 1), (ix + 1, iz + 1)];
                subdivided[(iz * chunk.steps + ix) as usize] = corners.iter().any(|&(cx, cz)| {
                    let x = origin_x + cx as f32 * chunk.cell;
                    let z = origin_z + cz as f32 * chunk.cell;
                    field.road_segment_distance(x, z) < road_near_m
                });
            }
        }
    }
    let chunk_span = chunk.steps as f32 * chunk.cell;
    let check_tunnel_holes = field.box_intersects_terrain_hole(
        origin_x,
        origin_x + chunk_span,
        origin_z,
        origin_z + chunk_span,
    );
    let mut portal_subdivided = if check_tunnel_holes && chunk.cell > 1.25 {
        vec![false; steps * steps]
    } else {
        Vec::new()
    };
    if !portal_subdivided.is_empty() {
        for iz in 0..chunk.steps {
            for ix in 0..chunk.steps {
                let x0 = origin_x + ix as f32 * chunk.cell;
                let z0 = origin_z + iz as f32 * chunk.cell;
                portal_subdivided[(iz * chunk.steps + ix) as usize] =
                    quad_in_portal_subdivide_zone(field, x0, z0, chunk.cell);
            }
        }
    }
    let mut cliff_subdivided = if chunk.cell > 1.25 {
        vec![false; steps * steps]
    } else {
        Vec::new()
    };
    if !cliff_subdivided.is_empty() {
        for iz in 0..chunk.steps {
            for ix in 0..chunk.steps {
                let x0 = origin_x + ix as f32 * chunk.cell;
                let z0 = origin_z + iz as f32 * chunk.cell;
                cliff_subdivided[(iz * chunk.steps + ix) as usize] =
                    quad_in_slope_subdivide_zone(field, x0, z0, chunk.cell);
            }
        }
        if cliff_subdivided.iter().all(|flag| !*flag) {
            cliff_subdivided.clear();
        }
    }
    let neighbor_fine = |nix: i32, niz: i32| -> bool {
        let idx = (niz * chunk.steps + nix) as usize;
        (trail && subdivided[idx])
            || (!portal_subdivided.is_empty() && portal_subdivided[idx])
            || (!cliff_subdivided.is_empty() && cliff_subdivided[idx])
    };
    let mut next_vertex = n * n;
    for iz in 0..chunk.steps {
        for ix in 0..chunk.steps {
            let i00 = iz * n + ix;
            let i10 = i00 + 1;
            let i01 = i00 + n;
            let i11 = i01 + 1;
            let x0 = origin_x + ix as f32 * chunk.cell;
            let z0 = origin_z + iz as f32 * chunk.cell;
            let h00 = chunk.heights[i00 as usize];
            let h10 = chunk.heights[i10 as usize];
            let h01 = chunk.heights[i01 as usize];
            let h11 = chunk.heights[i11 as usize];
            if check_tunnel_holes && chunk.cell <= 1.25 {
                let qx = x0 + chunk.cell * 0.5;
                let qz = z0 + chunk.cell * 0.5;
                if field.in_terrain_hole(qx, qz) {
                    continue;
                }
            }
            let q_idx = (iz * chunk.steps + ix) as usize;
            let trail_fine = trail && subdivided[q_idx];
            let portal_fine = !portal_subdivided.is_empty() && portal_subdivided[q_idx];
            let cliff_fine = !cliff_subdivided.is_empty() && cliff_subdivided[q_idx];
            if trail_fine || portal_fine || cliff_fine {
                let c00 = mesh.uvs[i00 as usize][1];
                let c10 = mesh.uvs[i10 as usize][1];
                let c01 = mesh.uvs[i01 as usize][1];
                let c11 = mesh.uvs[i11 as usize][1];
                let cell = chunk.cell;
                let west_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0, z0 + cell) >= 5.2;
                let east_far = field.road_segment_distance(x0 + cell, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let south_far = field.road_segment_distance(x0, z0) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0) >= 5.2;
                let north_far = field.road_segment_distance(x0, z0 + cell) >= 5.2
                    && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
                let west_border_fine = (trail && !west_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0 - cell, z0, cell))
                    || (!cliff_subdivided.is_empty()
                        && quad_in_slope_subdivide_zone(field, x0 - cell, z0, cell));
                let east_border_fine = (trail && !east_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0 + cell, z0, cell))
                    || (!cliff_subdivided.is_empty()
                        && quad_in_slope_subdivide_zone(field, x0 + cell, z0, cell));
                let south_border_fine = (trail && !south_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0, z0 - cell, cell))
                    || (!cliff_subdivided.is_empty()
                        && quad_in_slope_subdivide_zone(field, x0, z0 - cell, cell));
                let north_border_fine = (trail && !north_far)
                    || (!portal_subdivided.is_empty()
                        && quad_in_portal_subdivide_zone(field, x0, z0 + cell, cell))
                    || (!cliff_subdivided.is_empty()
                        && quad_in_slope_subdivide_zone(field, x0, z0 + cell, cell));
                let snap = TrailFineSnap {
                    h00,
                    h10,
                    h01,
                    h11,
                    c00,
                    c10,
                    c01,
                    c11,
                    snap_west: if ix > 0 {
                        !neighbor_fine(ix - 1, iz)
                    } else {
                        !west_border_fine
                    },
                    snap_east: if ix + 1 < chunk.steps {
                        !neighbor_fine(ix + 1, iz)
                    } else {
                        !east_border_fine
                    },
                    snap_south: if iz > 0 {
                        !neighbor_fine(ix, iz - 1)
                    } else {
                        !south_border_fine
                    },
                    snap_north: if iz + 1 < chunk.steps {
                        !neighbor_fine(ix, iz + 1)
                    } else {
                        !north_border_fine
                    },
                    apply_trail_sink: trail_fine,
                    skip_tunnel_holes: portal_fine,
                };
                next_vertex = push_trail_fine_quad(
                    field,
                    theme,
                    textured,
                    origin_x,
                    origin_z,
                    ix,
                    iz,
                    chunk.cell,
                    next_vertex,
                    &mut mesh,
                    snow,
                    &snap,
                );
            } else {
                mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
            }
        }
    }
    let mut cursor = next_vertex;
    for skirt in &chunk.skirts {
        push_skirt(theme, textured, skirt, snow, cursor, &mut mesh);
        cursor += 4;
    }
    let tris = (mesh.indices.len() / 3) as i32;
    (mesh, tris)
}

fn quad_in_slope_subdivide_zone(field: &Field, x0: f32, z0: f32, cell: f32) -> bool {
    let qx = x0 + cell * 0.5;
    let qz = z0 + cell * 0.5;
    face_subdivide_at(field, qx, qz)
        || face_subdivide_at(field, x0, z0)
        || face_subdivide_at(field, x0 + cell, z0)
        || face_subdivide_at(field, x0, z0 + cell)
        || face_subdivide_at(field, x0 + cell, z0 + cell)
}

fn face_subdivide_at(field: &Field, x: f32, z: f32) -> bool {
    field.in_cliff_subdivide_zone(x, z)
        || field.in_slope_subdivide_zone(x, z)
        || field.in_avalanche_gallery_subdivide_zone(x, z)
}

fn quad_in_portal_subdivide_zone(field: &Field, x0: f32, z0: f32, cell: f32) -> bool {
    let qx = x0 + cell * 0.5;
    let qz = z0 + cell * 0.5;
    field.in_terrain_hole_subdivide_zone(qx, qz)
        || field.in_terrain_hole_subdivide_zone(x0, z0)
        || field.in_terrain_hole_subdivide_zone(x0 + cell, z0)
        || field.in_terrain_hole_subdivide_zone(x0, z0 + cell)
        || field.in_terrain_hole_subdivide_zone(x0 + cell, z0 + cell)
}

struct TrailFineSnap {
    h00: f32,
    h10: f32,
    h01: f32,
    h11: f32,
    c00: f32,
    c10: f32,
    c01: f32,
    c11: f32,
    snap_west: bool,
    snap_east: bool,
    snap_south: bool,
    snap_north: bool,
    apply_trail_sink: bool,
    skip_tunnel_holes: bool,
}

#[allow(clippy::too_many_arguments)]
fn push_trail_fine_quad(
    field: &Field,
    theme: &Theme,
    textured: bool,
    origin_x: f32,
    origin_z: f32,
    ix: i32,
    iz: i32,
    cell: f32,
    base: i32,
    mesh: &mut MeshData,
    snow_line: f32,
    snap: &TrailFineSnap,
) -> i32 {
    let div = (cell / 1.0).round().max(1.0) as i32;
    let fine_cell = cell / div as f32;
    let x0 = origin_x + ix as f32 * cell;
    let z0 = origin_z + iz as f32 * cell;
    if snap.skip_tunnel_holes {
        let mut any_visible = false;
        for fz in 0..div {
            for fx in 0..div {
                let sub_qx = x0 + (fx as f32 + 0.5) * fine_cell;
                let sub_qz = z0 + (fz as f32 + 0.5) * fine_cell;
                if !field.in_terrain_hole(sub_qx, sub_qz) {
                    any_visible = true;
                    break;
                }
            }
            if any_visible {
                break;
            }
        }
        if !any_visible {
            return base;
        }
    }
    let fine_n = div + 1;
    let mut heights = vec![0.0_f32; (fine_n * fine_n) as usize];
    let mut dists = vec![TERRAIN_ROAD_DIST_MAX_M; (fine_n * fine_n) as usize];
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let dist = field.road_segment_distance(x, z);
            let idx = (fz * fine_n + fx) as usize;
            dists[idx] = dist.clamp(0.0, TERRAIN_ROAD_DIST_MAX_M);
            let sink = if snap.apply_trail_sink {
                trail_ground_sink_m(dist)
            } else {
                0.0
            };
            heights[idx] = field.height(x, z) - sink;
        }
    }
    if snap.snap_west {
        for fz in 0..fine_n {
            heights[(fz * fine_n) as usize] =
                snapped_edge_height(snap.h00, snap.h01, fz as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_east {
        for fz in 0..fine_n {
            heights[(fz * fine_n + div) as usize] =
                snapped_edge_height(snap.h10, snap.h11, fz as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_south {
        for fx in 0..fine_n {
            heights[fx as usize] =
                snapped_edge_height(snap.h00, snap.h10, fx as f32 * fine_cell, 0.0, cell);
        }
    }
    if snap.snap_north {
        for fx in 0..fine_n {
            heights[(div * fine_n + fx) as usize] =
                snapped_edge_height(snap.h01, snap.h11, fx as f32 * fine_cell, 0.0, cell);
        }
    }
    let mut concavities = vec![0.0_f32; (fine_n * fine_n) as usize];
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            concavities[(fz * fine_n + fx) as usize] =
                grid_concavity(&heights, fine_n, fx, fz, fine_cell);
        }
    }
    let inv_div = 1.0 / div as f32;
    if snap.snap_west {
        for fz in 0..fine_n {
            let t = fz as f32 * inv_div;
            concavities[(fz * fine_n) as usize] = snap.c00 + (snap.c01 - snap.c00) * t;
        }
    }
    if snap.snap_east {
        for fz in 0..fine_n {
            let t = fz as f32 * inv_div;
            concavities[(fz * fine_n + div) as usize] = snap.c10 + (snap.c11 - snap.c10) * t;
        }
    }
    if snap.snap_south {
        for fx in 0..fine_n {
            let t = fx as f32 * inv_div;
            concavities[fx as usize] = snap.c00 + (snap.c10 - snap.c00) * t;
        }
    }
    if snap.snap_north {
        for fx in 0..fine_n {
            let t = fx as f32 * inv_div;
            concavities[(div * fine_n + fx) as usize] = snap.c01 + (snap.c11 - snap.c01) * t;
        }
    }
    for fz in 0..fine_n {
        for fx in 0..fine_n {
            let x = x0 + fx as f32 * fine_cell;
            let z = z0 + fz as f32 * fine_cell;
            let idx = (fz * fine_n + fx) as usize;
            let h = heights[idx];
            let slope = grid_slope(&heights, fine_n, fx, fz, fine_cell);
            mesh.normals
                .push(grid_normal_f32(&heights, fine_n, fx, fz, fine_cell));
            mesh.colors.push(ground_color_rgba(
                theme,
                h,
                slope,
                detail_noise(x, z),
                textured,
                snow_line,
            ));
            mesh.uvs.push([dists[idx], concavities[idx]]);
            mesh.positions.push(vec3(x, h, z));
        }
    }
    for fz in 0..div {
        for fx in 0..div {
            if snap.skip_tunnel_holes {
                let sub_qx = x0 + (fx as f32 + 0.5) * fine_cell;
                let sub_qz = z0 + (fz as f32 + 0.5) * fine_cell;
                if field.in_terrain_hole(sub_qx, sub_qz) {
                    continue;
                }
            }
            let i00 = base + fz * fine_n + fx;
            let i10 = i00 + 1;
            let i01 = i00 + fine_n;
            let i11 = i01 + 1;
            mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
        }
    }
    base + fine_n * fine_n
}

fn push_skirt(
    theme: &Theme,
    textured: bool,
    skirt: &Skirt,
    snow_line: f32,
    base: i32,
    mesh: &mut MeshData,
) {
    let positions = [
        vec3(skirt.x0, skirt.y0, skirt.z0),
        vec3(skirt.x1, skirt.y1, skirt.z1),
        vec3(skirt.x1, skirt.y1 - SKIRT_M, skirt.z1),
        vec3(skirt.x0, skirt.y0 - SKIRT_M, skirt.z0),
    ];
    let colors: Vec<_> = [
        (skirt.x0, skirt.y0, skirt.z0),
        (skirt.x1, skirt.y1, skirt.z1),
        (skirt.x1, skirt.y1, skirt.z1),
        (skirt.x0, skirt.y0, skirt.z0),
    ]
    .into_iter()
    .map(|(x, y, z)| ground_color_rgba(theme, y, 0.2, detail_noise(x, z), textured, snow_line))
    .collect();
    let edge = vec3_sub(positions[1], positions[0]);
    let down = vec3_sub(positions[3], positions[0]);
    let normal = vec3_normalize(vec3_cross(edge, down), [0.0, 1.0, 0.0]);
    for (position, color) in positions.iter().zip(colors) {
        mesh.positions.push(*position);
        mesh.normals.push(normal);
        mesh.colors.push(color);
        mesh.uvs.push([TERRAIN_ROAD_DIST_MAX_M, 0.0]);
    }
    let b = base;
    mesh.indices.extend([
        b,
        b + 1,
        b + 2,
        b,
        b + 2,
        b + 3,
        b,
        b + 2,
        b + 1,
        b,
        b + 3,
        b + 2,
    ]);
}

#[must_use]
pub fn build_far_mesh(
    field: &Field,
    theme: &Theme,
    far: &PlannedFar,
    textured: bool,
) -> (MeshData, i32) {
    if far.triangles.is_empty() {
        return (MeshData::default(), 0);
    }
    let snow = field.snow_line();
    let mut mesh = MeshData::default();
    for vertex in &far.vertices {
        let (normal, slope) = slope_at_field(field, vertex.x, vertex.z);
        mesh.positions.push([vertex.x, vertex.y, vertex.z]);
        mesh.normals.push(normal);
        mesh.colors.push(ground_color_rgba(
            theme,
            vertex.y,
            slope,
            detail_noise(vertex.x, vertex.z),
            textured,
            snow,
        ));
        mesh.uvs.push([TERRAIN_ROAD_DIST_MAX_M, 0.0]);
    }
    for tri in &far.triangles {
        mesh.indices.extend(tri.iter().map(|&v| v as i32));
    }
    let mut cursor = far.vertices.len() as i32;
    for skirt in &far.skirts {
        push_skirt(theme, textured, skirt, snow, cursor, &mut mesh);
        cursor += 4;
    }
    (
        mesh,
        far.triangles.len() as i32 + far.skirts.len() as i32 * 4,
    )
}

#[must_use]
pub fn build_field_chunk_mesh(
    field: &Field,
    theme: &Theme,
    cx: i32,
    cz: i32,
    textured: bool,
) -> (MeshData, i32) {
    let cell = 8.0_f32;
    let steps = 16_i32;
    let n = steps + 1;
    let origin_x = cx as f32 * 128.0;
    let origin_z = cz as f32 * 128.0;
    let mut heights = vec![0.0_f32; (n * n) as usize];
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * cell;
            let z = origin_z + iz as f32 * cell;
            heights[(iz * n + ix) as usize] = field.height(x, z);
        }
    }
    let chunk = PlannedChunk {
        cx,
        cz,
        cell,
        steps,
        heights,
        sampled: vec![true; (n * n) as usize],
        skirts: Vec::new(),
    };
    build_chunk_mesh(field, theme, &chunk, textured, false)
}

const CORRIDOR_PROXY_CELL_M: f32 = 32.0;
const CORRIDOR_PROXY_STEPS: i32 = 4;

pub(crate) fn corridor_proxy_vertex_heights(
    field: &Field,
    chunk: Option<&PlannedChunk>,
    cx: i32,
    cz: i32,
) -> Vec<f32> {
    let steps = CORRIDOR_PROXY_STEPS;
    let n = steps + 1;
    let mut heights = vec![0.0_f32; (n * n) as usize];
    let origin_x = cx as f32 * 128.0;
    let origin_z = cz as f32 * 128.0;
    let cell = CORRIDOR_PROXY_CELL_M;
    if let Some(chunk) = chunk.filter(|chunk| {
        chunk.cx == cx && chunk.cz == cz && chunk.steps >= 4 && chunk.steps % 4 == 0
    }) {
        let stride = chunk.steps / 4;
        let grid_n = chunk.steps + 1;
        for iz in 0..n {
            for ix in 0..n {
                let gi = (iz * stride) * grid_n + (ix * stride);
                heights[(iz * n + ix) as usize] = chunk.heights[gi as usize];
            }
        }
    } else {
        for iz in 0..n {
            for ix in 0..n {
                let x = origin_x + ix as f32 * cell;
                let z = origin_z + iz as f32 * cell;
                heights[(iz * n + ix) as usize] = field.height(x, z);
            }
        }
    }
    heights
}

pub(crate) fn corridor_proxy_mesh_from_heights(
    field: &Field,
    theme: &Theme,
    cx: i32,
    cz: i32,
    textured: bool,
    heights: &[f32],
    steps: i32,
) -> MeshData {
    let cell = 128.0 / steps as f32;
    let n = steps + 1;
    let origin_x = cx as f32 * 128.0;
    let origin_z = cz as f32 * 128.0;
    let snow = field.snow_line();
    let mut mesh = MeshData::default();
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * cell;
            let z = origin_z + iz as f32 * cell;
            let y = heights[(iz * n + ix) as usize];
            let slope = grid_slope(heights, n, ix, iz, cell);
            mesh.positions.push([x, y, z]);
            mesh.normals.push(grid_normal_f32(heights, n, ix, iz, cell));
            mesh.colors.push(ground_color_rgba(
                theme,
                y,
                slope,
                detail_noise(x, z),
                textured,
                snow,
            ));
            mesh.uvs.push([TERRAIN_ROAD_DIST_MAX_M, 0.0]);
        }
    }
    for iz in 0..steps {
        for ix in 0..steps {
            let i00 = iz * n + ix;
            let i10 = i00 + 1;
            let i01 = i00 + n;
            let i11 = i01 + 1;
            mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
        }
    }
    let mut cursor = mesh.positions.len() as i32;
    let mut push_edge = |x0: f32, y0: f32, z0: f32, x1: f32, y1: f32, z1: f32| {
        let skirt = Skirt {
            x0,
            y0,
            z0,
            x1,
            y1,
            z1,
        };
        push_skirt(theme, textured, &skirt, snow, cursor, &mut mesh);
        cursor += 4;
    };
    for i in 0..steps {
        let a = i as f32 * cell;
        let b = (i + 1) as f32 * cell;
        push_edge(
            origin_x + a,
            heights[i as usize],
            origin_z,
            origin_x + b,
            heights[(i + 1) as usize],
            origin_z,
        );
        let south_row = (steps * n) as usize;
        push_edge(
            origin_x + b,
            heights[south_row + (i + 1) as usize],
            origin_z + 128.0,
            origin_x + a,
            heights[south_row + i as usize],
            origin_z + 128.0,
        );
        push_edge(
            origin_x,
            heights[((i + 1) * n) as usize],
            origin_z + b,
            origin_x,
            heights[(i * n) as usize],
            origin_z + a,
        );
        push_edge(
            origin_x + 128.0,
            heights[(i * n + steps) as usize],
            origin_z + a,
            origin_x + 128.0,
            heights[((i + 1) * n + steps) as usize],
            origin_z + b,
        );
    }
    mesh
}

/// Lightweight `32 m` (`4 × 4` = 32 surface triangles + border skirts) distant
/// terrain proxy for an unloaded closed-course corridor chunk. Matches
/// [`build_far_mesh`]'s `32 m` near-cell grid so distant valleys, fjords, and
/// opposite shores never show empty square voids when corridor chunks stream out.
#[must_use]
pub fn build_corridor_proxy_mesh(
    field: &Field,
    theme: &Theme,
    cx: i32,
    cz: i32,
    textured: bool,
) -> MeshData {
    let heights = corridor_proxy_vertex_heights(field, None, cx, cz);
    let mut mesh = corridor_proxy_mesh_from_heights(
        field,
        theme,
        cx,
        cz,
        textured,
        &heights,
        CORRIDOR_PROXY_STEPS,
    );
    // Normals and slope for the field-sampled path match [`slope_at_field`].
    let cell = CORRIDOR_PROXY_CELL_M;
    let steps = CORRIDOR_PROXY_STEPS;
    let n = steps + 1;
    let origin_x = cx as f32 * 128.0;
    let origin_z = cz as f32 * 128.0;
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * cell;
            let z = origin_z + iz as f32 * cell;
            let (normal, slope) = slope_at_field(field, x, z);
            let idx = (iz * n + ix) as usize;
            mesh.normals[idx] = normal;
            mesh.colors[idx] = ground_color_rgba(
                theme,
                heights[idx],
                slope,
                detail_noise(x, z),
                textured,
                field.snow_line(),
            );
        }
    }
    mesh
}

/// Same footprint as [`build_corridor_proxy_mesh`], sampling vertex heights from
/// [`PlannedChunk::heights`] when the chunk grid aligns with the `32 m` proxy grid.
#[must_use]
pub fn build_corridor_proxy_mesh_from_chunk(
    field: &Field,
    chunk: &PlannedChunk,
    theme: &Theme,
    textured: bool,
) -> MeshData {
    let heights = corridor_proxy_vertex_heights(field, Some(chunk), chunk.cx, chunk.cz);
    corridor_proxy_mesh_from_heights(
        field,
        theme,
        chunk.cx,
        chunk.cz,
        textured,
        &heights,
        CORRIDOR_PROXY_STEPS,
    )
}

#[cfg(test)]
mod chunk_mesh_tests {
    use pp_theme::Theme;
    use pp_world::{Field, PlannedChunk, Skirt};

    use super::build_chunk_mesh;
    use crate::geom::TERRAIN_ROAD_DIST_MAX_M;

    #[test]
    fn chunk_mesh_encodes_finite_road_dist_and_concavity_uvs() {
        let raw: Vec<[f32; 3]> = (0..64).map(|i| [i as f32 * 4.0, 10.0, 24.0]).collect();
        let mut field = Field::new(&raw, 7);
        let theme = Theme::parse(include_str!("../../../../godot/themes/alpine.json"))
            .expect("alpine theme");
        field.use_relief(theme.relief.clone(), theme.seed);
        field.set_snow_line(theme.relief.snow_line_m);

        let make_chunk = |cell: f32, steps: i32, with_skirt: bool| {
            let n = steps + 1;
            let mut heights = vec![0.0_f32; (n * n) as usize];
            for iz in 0..n {
                for ix in 0..n {
                    let x = ix as f32 * cell;
                    let z = iz as f32 * cell;
                    heights[(iz * n + ix) as usize] = field.height(x, z);
                }
            }
            let skirts = if with_skirt {
                vec![Skirt {
                    x0: 0.0,
                    y0: heights[0],
                    z0: 0.0,
                    x1: cell,
                    y1: heights[1],
                    z1: 0.0,
                }]
            } else {
                Vec::new()
            };
            PlannedChunk {
                cx: 0,
                cz: 0,
                cell,
                steps,
                heights,
                sampled: vec![true; (n * n) as usize],
                skirts,
            }
        };

        let coarse = make_chunk(16.0, 8, false);
        let (coarse_mesh, _) = build_chunk_mesh(&field, &theme, &coarse, true, false);
        assert_eq!(coarse_mesh.uvs.len(), coarse_mesh.positions.len());
        for &[dist, conc] in &coarse_mesh.uvs {
            assert_eq!(dist, TERRAIN_ROAD_DIST_MAX_M);
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }

        let fine = make_chunk(4.0, 32, false);
        let (fine_mesh, _) = build_chunk_mesh(&field, &theme, &fine, true, false);
        assert_eq!(fine_mesh.uvs.len(), fine_mesh.positions.len());
        assert!(
            fine_mesh.uvs.iter().any(|&[dist, _]| dist < 5.0),
            "expected near-road vertices with road_dist < 5 m"
        );
        for &[dist, conc] in &fine_mesh.uvs {
            assert!(dist.is_finite() && (0.0..=TERRAIN_ROAD_DIST_MAX_M).contains(&dist));
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }

        let trail_chunk = make_chunk(4.0, 32, true);
        let (trail_mesh, _) = build_chunk_mesh(&field, &theme, &trail_chunk, true, true);
        assert_eq!(trail_mesh.uvs.len(), trail_mesh.positions.len());
        assert!(
            trail_mesh.positions.len() > 33 * 33 + 4,
            "expected subdivided trail vertices to be emitted"
        );
        for &[dist, conc] in &trail_mesh.uvs {
            assert!(dist.is_finite() && (0.0..=TERRAIN_ROAD_DIST_MAX_M).contains(&dist));
            assert!(conc.is_finite() && (-1.0..=1.0).contains(&conc));
        }
    }
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod portal_hole_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::build_chunk_mesh;
    use pp_world::PlannedChunk;

    fn line_course_json(extra: &str) -> String {
        format!(
            r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
        )
    }

    fn field_for(course: &Course) -> Field {
        let samples = sample_centerline(course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(course, &raw, &Theme::builtin());
        field.set_branch_roads(course);
        field
    }

    fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
        let v0x = b[0] - a[0];
        let v0z = b[2] - a[2];
        let v1x = c[0] - a[0];
        let v1z = c[2] - a[2];
        let denom = v0x * v1z - v1x * v0z;
        if denom.abs() < 1.0e-7 {
            return None;
        }
        let v2x = x - a[0];
        let v2z = z - a[2];
        let u = (v2x * v1z - v1x * v2z) / denom;
        let v = (v0x * v2z - v2x * v0z) / denom;
        let w = 1.0 - u - v;
        if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
            Some(a[1] * w + b[1] * u + c[1] * v)
        } else {
            None
        }
    }

    #[test]
    fn build_chunk_mesh_skips_rock_tunnel_portal_hole_and_keeps_center_mountain() {
        let json = line_course_json(
            r#",
            "galleries": [{
                "kind": "rock-tunnel",
                "start_m": 28.0,
                "length_m": 72.0
            }]"#,
        );
        let course = Course::from_str(&json).expect("tunnel course");
        let theme = Theme::builtin();
        let field = field_for(&course);
        // Chunk (0, 0) spans x = 0..128 m, z = 0..128 m (road lies along +X at z = 0).
        // Tunnel spans x = 28..100 m, midpoint at x = 64 m, portals at x ≈ 31.5 m and 96.5 m.
        let cell = 4.0_f32;
        let steps = 32_i32;
        let n = steps + 1;
        let mut heights = Vec::with_capacity((n * n) as usize);
        for iz in 0..n {
            for ix in 0..n {
                heights.push(field.height(ix as f32 * cell, iz as f32 * cell));
            }
        }
        let chunk = PlannedChunk {
            cx: 0,
            cz: 0,
            cell,
            steps,
            heights,
            sampled: vec![true; (n * n) as usize],
            skirts: Vec::new(),
        };
        let (mesh, tris) = build_chunk_mesh(&field, &theme, &chunk, true, false);
        let full_tris = steps * steps * 2;
        assert!(
            tris > full_tris,
            "expected portal zone coarse quads to subdivide at 1 m resolution ({tris} vs coarse {full_tris})"
        );
        assert_eq!(tris as usize * 3, mesh.indices.len());
        assert!(
            field.in_terrain_hole(31.5, 1.5),
            "expected west tunnel doorway to lie inside the terrain hole"
        );

        // No emitted triangle centroid should land inside a tunnel portal hole,
        // while solid terrain triangles stay intact right beside the doorway
        // (behind the ±8.2 m stone wing-walls), right behind the headwall, and
        // over the tunnel center.
        let half_length_m = 72.0_f32 * 0.5 - 3.5;
        let mut saw_beside_doorway = false;
        let mut saw_behind_headwall = false;
        let mut saw_center_mountain = false;
        let (_, road_y) = field.road(64.0, 0.0);
        for tri in mesh.indices.as_chunks::<3>().0 {
            let p0 = mesh.positions[tri[0] as usize];
            let p1 = mesh.positions[tri[1] as usize];
            let p2 = mesh.positions[tri[2] as usize];
            let cx = (p0[0] + p1[0] + p2[0]) / 3.0;
            let cy = (p0[1] + p1[1] + p2[1]) / 3.0;
            let cz = (p0[2] + p1[2] + p2[2]) / 3.0;
            assert!(
                !field.in_terrain_hole(cx, cz),
                "triangle centroid ({cx:.1}, {cz:.1}) emitted inside terrain hole"
            );
            let abs_along = (cx - 64.0).abs();
            if (abs_along - half_length_m).abs() <= 2.5
                && (5.5..=7.5).contains(&cz.abs())
                && cy >= road_y + 3.0
            {
                saw_beside_doorway = true;
            }
            if (abs_along - (half_length_m - 3.5)).abs() <= 1.0
                && cz.abs() <= 2.0
                && cy >= road_y + 7.0
            {
                saw_behind_headwall = true;
            }
            if (cx - 64.0).abs() <= 4.0 && cz.abs() <= 4.0 && cy >= road_y + 11.5 {
                saw_center_mountain = true;
            }
        }
        assert!(
            saw_beside_doorway,
            "expected solid terrain right beside doorway (|across| = 5.5..7.5 m behind ±8.2 m wing-walls)"
        );
        assert!(
            saw_behind_headwall,
            "expected solid terrain right behind headwall (abs_along ≈ half_length_m - 3.5 m, |across| <= 2 m)"
        );
        assert!(
            saw_center_mountain,
            "expected continuous real mountain terrain over tunnel center (x=64, z=0)"
        );
    }

    #[test]
    fn corridor_proxy_mesh_covers_chunk_with_32m_grid_and_skirts() {
        let raw: Vec<[f32; 3]> = (0..64).map(|i| [i as f32 * 4.0, 10.0, 24.0]).collect();
        let mut field = Field::new(&raw, 7);
        let theme =
            Theme::parse(include_str!("../../../../godot/themes/fjord.json")).expect("fjord theme");
        field.use_relief(theme.relief.clone(), theme.seed);
        let mesh = super::build_corridor_proxy_mesh(&field, &theme, 0, 0, true);
        // 4x4 quads = 32 surface tris + 16 border skirt edges * 4 tris = 96 tris
        assert_eq!(mesh.indices.len() / 3, 96);
        assert_eq!(mesh.positions.len(), mesh.normals.len());
        assert_eq!(mesh.positions.len(), mesh.colors.len());
        assert_eq!(mesh.positions.len(), mesh.uvs.len());
        for p in &mesh.positions {
            assert!(p[0].is_finite() && p[1].is_finite() && p[2].is_finite());
        }
    }
}
