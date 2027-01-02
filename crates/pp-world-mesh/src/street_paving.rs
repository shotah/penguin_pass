//! Road-following street paving band mesh in world coordinates.

use pp_world::street::StreetFrame;
use pp_world::{StreetPavingResolvedBand, StreetPavingVertex};

use crate::geom::{
    vec3_add, vec3_cross, vec3_dot, vec3_len, vec3_len_sq, vec3_normalize, vec3_scale, vec3_sub,
};
use crate::road::ribbon::populate_tangents;
use crate::types::MeshData;

const SKIRT_DEPTH_M: f32 = 0.8;
const MIN_ROW_WIDTH_M: f32 = 1.0e-4;
const DEGENERATE_TRI_M: f32 = 1.0e-8;

/// Bake one continuous paved band mesh for the street paving shader.
#[must_use]
pub fn build_street_paving_mesh(band: &StreetPavingResolvedBand, frame: StreetFrame) -> MeshData {
    if band.rows.len() < 2 || band.column_count < 2 {
        return MeshData::default();
    }
    let mesh_cols = mesh_column_count(band);
    if mesh_cols < 2 {
        return MeshData::default();
    }

    let row_count = band.rows.len();
    let mut grid_pos = vec![[0.0; 3]; row_count * mesh_cols];
    let mut grid_uv = vec![[0.0; 2]; row_count * mesh_cols];
    let mut grid_color = vec![[0.0; 4]; row_count * mesh_cols];
    let mut row_width_m = vec![0.0_f32; row_count];

    for (ring, row) in band.rows.iter().enumerate() {
        let verts = resample_row(frame, row, mesh_cols);
        row_width_m[ring] = verts.width_m;
        for (col, vert) in verts.columns.into_iter().enumerate() {
            let i = ring * mesh_cols + col;
            grid_pos[i] = vert.position;
            grid_uv[i] = vert.uv;
            grid_color[i] = vert.color;
        }
    }

    let grid_normals = smooth_top_normals(&grid_pos, row_count, mesh_cols, &row_width_m);

    let mut mesh = MeshData::default();
    for ring in 0..row_count {
        for col in 0..mesh_cols {
            let i = ring * mesh_cols + col;
            push_vertex(
                &mut mesh,
                grid_pos[i],
                grid_normals[i],
                grid_color[i],
                grid_uv[i],
            );
        }
    }

    const UP: [f32; 3] = [0.0, 1.0, 0.0];
    for ring in 0..row_count.saturating_sub(1) {
        if row_width_m[ring] < MIN_ROW_WIDTH_M && row_width_m[ring + 1] < MIN_ROW_WIDTH_M {
            continue;
        }
        for col in 0..mesh_cols - 1 {
            let i00 = ring * mesh_cols + col;
            let i01 = ring * mesh_cols + col + 1;
            let i10 = (ring + 1) * mesh_cols + col;
            let i11 = (ring + 1) * mesh_cols + col + 1;
            push_top_triangle(&mut mesh, i00, i01, i11, &grid_pos, UP);
            push_top_triangle(&mut mesh, i00, i11, i10, &grid_pos, UP);
        }
    }

    append_skirts(
        &mut mesh,
        &grid_pos,
        &grid_uv,
        &grid_color,
        row_count,
        mesh_cols,
        &row_width_m,
    );
    populate_tangents(&mut mesh);
    mesh
}

struct RowMeshVertex {
    position: [f32; 3],
    uv: [f32; 2],
    color: [f32; 4],
}

struct ResampledRow {
    width_m: f32,
    columns: Vec<RowMeshVertex>,
}

fn mesh_column_count(band: &StreetPavingResolvedBand) -> usize {
    let wide = band
        .rows
        .iter()
        .any(|row| row_span_m(row) > MIN_ROW_WIDTH_M);
    if wide {
        band.column_count + 1
    } else {
        band.column_count.max(2)
    }
}

fn row_span_m(row: &[StreetPavingVertex]) -> f32 {
    if row.len() < 2 {
        return 0.0;
    }
    (row[row.len() - 1].out - row[0].out).max(0.0)
}

fn resample_row(frame: StreetFrame, row: &[StreetPavingVertex], mesh_cols: usize) -> ResampledRow {
    let inner = &row[0];
    let outer_v = &row[row.len() - 1];
    let outer = outer_v.out;
    let width = (outer - inner.out).max(0.0);
    let inset = (width * 0.5).min(1.0);
    let interior_end = outer - inset;
    let pin_out = if width > 2.0 + MIN_ROW_WIDTH_M {
        (outer - 1.0).max(inner.out)
    } else {
        interior_end
    };

    let interior_slots = mesh_cols.saturating_sub(3);
    let mut columns = Vec::with_capacity(mesh_cols);
    for col in 0..mesh_cols {
        let out = match col {
            0 => inner.out,
            c if c + 1 == mesh_cols => outer,
            c if c + 2 == mesh_cols => pin_out,
            c => {
                if interior_slots <= 1 {
                    interior_end
                } else {
                    let t = (c - 1) as f32 / (interior_slots - 1) as f32;
                    inner.out + t * (interior_end - inner.out)
                }
            }
        };
        columns.push(vertex_at_out(frame, row, outer, out));
    }
    ResampledRow {
        width_m: width,
        columns,
    }
}

fn vertex_at_out(
    frame: StreetFrame,
    row: &[StreetPavingVertex],
    outer: f32,
    out: f32,
) -> RowMeshVertex {
    let inner = row[0];
    let far = row[row.len() - 1];
    let span = (far.out - inner.out).max(1.0e-6);
    let t = ((out - inner.out) / span).clamp(0.0, 1.0);
    let position = [
        inner.position[0] + (far.position[0] - inner.position[0]) * t,
        inner.position[1] + (far.position[1] - inner.position[1]) * t,
        inner.position[2] + (far.position[2] - inner.position[2]) * t,
    ];
    let along = inner.along + (far.along - inner.along) * t;
    let lift_fraction = inner.lift_fraction + (far.lift_fraction - inner.lift_fraction) * t;
    RowMeshVertex {
        position,
        uv: [uv_x_m(frame, along), out],
        color: top_color(outer, out, lift_fraction),
    }
}

fn uv_x_m(frame: StreetFrame, along: f32) -> f32 {
    (frame.pin_distance_m() * frame.along_sign() + f64::from(along)) as f32
}

fn top_color(outer: f32, out: f32, lift_fraction: f32) -> [f32; 4] {
    [
        (outer - out).max(0.0).clamp(0.0, 1.0),
        1.0,
        0.0,
        lift_fraction.clamp(0.0, 1.0),
    ]
}

fn push_vertex(
    mesh: &mut MeshData,
    position: [f32; 3],
    normal: [f32; 3],
    color: [f32; 4],
    uv: [f32; 2],
) {
    mesh.positions.push(position);
    mesh.normals.push(normal);
    mesh.colors.push(color);
    mesh.uvs.push(uv);
}

/// Godot CW front face: outward normal is `(c - a) x (b - a)`.
fn godot_face_normal(a: [f32; 3], b: [f32; 3], c: [f32; 3]) -> [f32; 3] {
    vec3_normalize(vec3_cross(vec3_sub(c, a), vec3_sub(b, a)), [0.0, 1.0, 0.0])
}

fn push_triangle_winding(
    mesh: &mut MeshData,
    ia: i32,
    ib: i32,
    ic: i32,
    positions: &[[f32; 3]],
    desired: [f32; 3],
) {
    let a = positions[ia as usize];
    let b = positions[ib as usize];
    let c = positions[ic as usize];
    if triangle_degenerate(a, b, c) {
        return;
    }
    if vec3_dot(godot_face_normal(a, b, c), desired) < 0.0 {
        mesh.indices.extend([ia, ic, ib]);
    } else {
        mesh.indices.extend([ia, ib, ic]);
    }
}

fn push_top_triangle(
    mesh: &mut MeshData,
    ia: usize,
    ib: usize,
    ic: usize,
    positions: &[[f32; 3]],
    desired: [f32; 3],
) {
    push_triangle_winding(mesh, ia as i32, ib as i32, ic as i32, positions, desired);
}

fn triangle_degenerate(a: [f32; 3], b: [f32; 3], c: [f32; 3]) -> bool {
    let ab = vec3_sub(b, a);
    let ac = vec3_sub(c, a);
    vec3_len(vec3_cross(ab, ac)) < DEGENERATE_TRI_M
}

fn smooth_top_normals(
    positions: &[[f32; 3]],
    row_count: usize,
    mesh_cols: usize,
    row_width_m: &[f32],
) -> Vec<[f32; 3]> {
    let mut normals = vec![[0.0_f32; 3]; positions.len()];
    const UP: [f32; 3] = [0.0, 1.0, 0.0];
    for ring in 0..row_count.saturating_sub(1) {
        if row_width_m[ring] < MIN_ROW_WIDTH_M && row_width_m[ring + 1] < MIN_ROW_WIDTH_M {
            continue;
        }
        for col in 0..mesh_cols.saturating_sub(1) {
            let corners = [
                ring * mesh_cols + col,
                ring * mesh_cols + col + 1,
                (ring + 1) * mesh_cols + col + 1,
                (ring + 1) * mesh_cols + col,
            ];
            let tris = [
                [corners[0], corners[1], corners[2]],
                [corners[0], corners[2], corners[3]],
            ];
            for &[i0, i1, i2] in &tris {
                let a = positions[i0];
                let b = positions[i1];
                let c = positions[i2];
                if triangle_degenerate(a, b, c) {
                    continue;
                }
                let mut n = godot_face_normal(a, b, c);
                if vec3_dot(n, UP) < 0.0 {
                    n = vec3_scale(n, -1.0);
                }
                for &i in &[i0, i1, i2] {
                    normals[i] = vec3_add(normals[i], n);
                }
            }
        }
    }
    for n in &mut normals {
        if vec3_len_sq(*n) < 1.0e-12 {
            *n = UP;
        } else {
            *n = vec3_normalize(*n, UP);
            if n[1] < 0.0 {
                *n = vec3_scale(*n, -1.0);
            }
        }
    }
    normals
}

fn row_mid_xz(positions: &[[f32; 3]], ring: usize, col: usize, mesh_cols: usize) -> [f32; 2] {
    let p = positions[ring * mesh_cols + col];
    [p[0], p[2]]
}

fn append_skirts(
    mesh: &mut MeshData,
    grid_pos: &[[f32; 3]],
    grid_uv: &[[f32; 2]],
    grid_color: &[[f32; 4]],
    row_count: usize,
    mesh_cols: usize,
    row_width_m: &[f32],
) {
    if row_count < 2 || mesh_cols < 2 {
        return;
    }

    for ring in 0..row_count.saturating_sub(1) {
        if row_width_m[ring] < MIN_ROW_WIDTH_M && row_width_m[ring + 1] < MIN_ROW_WIDTH_M {
            continue;
        }
        for &edge_col in &[0usize, mesh_cols - 1] {
            let i0 = ring * mesh_cols + edge_col;
            let i1 = (ring + 1) * mesh_cols + edge_col;
            let normal = side_skirt_normal(grid_pos, ring, mesh_cols, edge_col, i0, i1);
            let uv_y_sign = if edge_col == 0 {
                -SKIRT_DEPTH_M
            } else {
                SKIRT_DEPTH_M
            };
            add_side_skirt_segment(
                mesh,
                grid_pos[i0],
                grid_pos[i1],
                grid_uv[i0],
                grid_uv[i1],
                grid_color[i0],
                grid_color[i1],
                normal,
                uv_y_sign,
            );
        }
    }

    for col in 0..mesh_cols.saturating_sub(1) {
        if row_width_m[0] >= MIN_ROW_WIDTH_M {
            append_end_cap_segment(
                mesh,
                grid_pos[col],
                grid_pos[col + 1],
                grid_uv[col],
                grid_uv[col + 1],
                grid_color[col],
                grid_color[col + 1],
                grid_pos,
                0,
                mesh_cols,
                true,
            );
        }
        if row_width_m[row_count - 1] >= MIN_ROW_WIDTH_M {
            let base = (row_count - 1) * mesh_cols;
            append_end_cap_segment(
                mesh,
                grid_pos[base + col],
                grid_pos[base + col + 1],
                grid_uv[base + col],
                grid_uv[base + col + 1],
                grid_color[base + col],
                grid_color[base + col + 1],
                grid_pos,
                row_count - 1,
                mesh_cols,
                false,
            );
        }
    }
}

fn side_skirt_normal(
    grid_pos: &[[f32; 3]],
    ring: usize,
    mesh_cols: usize,
    edge_col: usize,
    i0: usize,
    i1: usize,
) -> [f32; 3] {
    let along = flat_along_dir(grid_pos[i0], grid_pos[i1]);
    let inner = edge_mid_xz(grid_pos, ring, 0, mesh_cols, ring + 1, 0);
    let outer = edge_mid_xz(
        grid_pos,
        ring,
        mesh_cols - 1,
        mesh_cols,
        ring + 1,
        mesh_cols - 1,
    );
    let to_outer = [outer[0] - inner[0], outer[1] - inner[1]];
    let mut perp = [-along[2], 0.0, along[0]];
    if vec3_len_sq(perp) < 1.0e-12 {
        perp = [1.0, 0.0, 0.0];
    } else {
        perp = vec3_normalize(perp, [1.0, 0.0, 0.0]);
    }
    let across = to_outer[0] * perp[0] + to_outer[1] * perp[2];
    if edge_col == 0 {
        if across > 0.0 {
            perp = vec3_scale(perp, -1.0);
        }
    } else if across < 0.0 {
        perp = vec3_scale(perp, -1.0);
    }
    perp
}

fn edge_mid_xz(
    grid_pos: &[[f32; 3]],
    ring_a: usize,
    col_a: usize,
    mesh_cols: usize,
    ring_b: usize,
    col_b: usize,
) -> [f32; 2] {
    let a = row_mid_xz(grid_pos, ring_a, col_a, mesh_cols);
    let b = row_mid_xz(grid_pos, ring_b, col_b, mesh_cols);
    [0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])]
}

fn flat_along_dir(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    let mut d = vec3_sub(b, a);
    d[1] = 0.0;
    vec3_normalize(d, [0.0, 0.0, -1.0])
}

#[allow(clippy::too_many_arguments)]
fn add_side_skirt_segment(
    mesh: &mut MeshData,
    top_a: [f32; 3],
    top_b: [f32; 3],
    uv_a: [f32; 2],
    uv_b: [f32; 2],
    color_a: [f32; 4],
    color_b: [f32; 4],
    normal: [f32; 3],
    uv_y_delta: f32,
) {
    let bot_a = [top_a[0], top_a[1] - SKIRT_DEPTH_M, top_a[2]];
    let bot_b = [top_b[0], top_b[1] - SKIRT_DEPTH_M, top_b[2]];
    let uv_bot_a = [uv_a[0], uv_a[1] + uv_y_delta];
    let uv_bot_b = [uv_b[0], uv_b[1] + uv_y_delta];
    emit_skirt_quad(
        mesh,
        top_a,
        top_b,
        bot_b,
        bot_a,
        normal,
        skirt_shade(color_a),
        skirt_shade(color_b),
        uv_a,
        uv_b,
        uv_bot_b,
        uv_bot_a,
    );
}

fn skirt_shade(top: [f32; 4]) -> ([f32; 4], [f32; 4]) {
    let a = top[3].clamp(0.0, 1.0);
    let top_c = [top[0], 0.0, 0.0, a];
    let bot_c = [top[0], 0.0, SKIRT_DEPTH_M.clamp(0.0, 1.0), a];
    (top_c, bot_c)
}

#[allow(clippy::too_many_arguments)]
fn append_end_cap_segment(
    mesh: &mut MeshData,
    top_left: [f32; 3],
    top_right: [f32; 3],
    uv_left: [f32; 2],
    uv_right: [f32; 2],
    color_left: [f32; 4],
    color_right: [f32; 4],
    grid_pos: &[[f32; 3]],
    ring: usize,
    mesh_cols: usize,
    start_cap: bool,
) {
    let neighbor_ring = if start_cap {
        ring + 1
    } else {
        ring.saturating_sub(1)
    };
    let mid_col = 0usize;
    let here = grid_pos[ring * mesh_cols + mid_col];
    let neighbour = grid_pos[neighbor_ring * mesh_cols + mid_col];
    let mut away = vec3_sub(here, neighbour);
    away[1] = 0.0;
    let normal = vec3_normalize(away, [0.0, 0.0, -1.0]);
    let sign = if start_cap { -1.0 } else { 1.0 };
    let bot_left = [top_left[0], top_left[1] - SKIRT_DEPTH_M, top_left[2]];
    let bot_right = [top_right[0], top_right[1] - SKIRT_DEPTH_M, top_right[2]];
    let (lt, lb) = skirt_shade(color_left);
    let (rt, rb) = skirt_shade(color_right);
    let uv_bot_left = [uv_left[0] + sign * SKIRT_DEPTH_M, uv_left[1]];
    let uv_bot_right = [uv_right[0] + sign * SKIRT_DEPTH_M, uv_right[1]];
    emit_skirt_quad(
        mesh,
        top_left,
        top_right,
        bot_right,
        bot_left,
        normal,
        (lt, lb),
        (rt, rb),
        uv_left,
        uv_right,
        uv_bot_right,
        uv_bot_left,
    );
}

#[allow(clippy::too_many_arguments)]
fn emit_skirt_quad(
    mesh: &mut MeshData,
    v0: [f32; 3],
    v1: [f32; 3],
    v2: [f32; 3],
    v3: [f32; 3],
    desired: [f32; 3],
    color0: ([f32; 4], [f32; 4]),
    color1: ([f32; 4], [f32; 4]),
    uv0: [f32; 2],
    uv1: [f32; 2],
    uv2: [f32; 2],
    uv3: [f32; 2],
) {
    let base = mesh.positions.len() as i32;
    push_vertex(mesh, v0, desired, color0.0, uv0);
    push_vertex(mesh, v1, desired, color1.0, uv1);
    push_vertex(mesh, v2, desired, color1.1, uv2);
    push_vertex(mesh, v3, desired, color0.1, uv3);
    let positions = mesh.positions.clone();
    push_triangle_winding(mesh, base, base + 1, base + 2, &positions, desired);
    push_triangle_winding(mesh, base, base + 2, base + 3, &positions, desired);
}

#[cfg(test)]
#[path = "street_paving_tests.rs"]
mod tests;
