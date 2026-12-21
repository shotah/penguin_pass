//! Shared mesh geometry helpers for world baking.

use pp_world::Field;

use crate::types::MeshData;

pub(crate) const TERRAIN_ROAD_DIST_MAX_M: f32 = 64.0;

pub(crate) fn vec3(x: f32, y: f32, z: f32) -> [f32; 3] {
    [x, y, z]
}

pub(crate) fn vec3_sub(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

pub(crate) fn vec3_add(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

pub(crate) fn vec3_scale(a: [f32; 3], s: f32) -> [f32; 3] {
    [a[0] * s, a[1] * s, a[2] * s]
}

pub(crate) fn vec3_len_sq(a: [f32; 3]) -> f32 {
    a[0] * a[0] + a[1] * a[1] + a[2] * a[2]
}

pub(crate) fn vec3_len(a: [f32; 3]) -> f32 {
    vec3_len_sq(a).sqrt()
}

pub(crate) fn vec3_normalize(a: [f32; 3], fallback: [f32; 3]) -> [f32; 3] {
    let len = vec3_len(a);
    if len < 1.0e-8 {
        fallback
    } else {
        vec3_scale(a, 1.0 / len)
    }
}

pub(crate) fn vec3_cross(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

pub(crate) fn vec3_dot(a: [f32; 3], b: [f32; 3]) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

pub(crate) fn grid_slope(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> f32 {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let dx = (h(ix + 1, iz) - h(ix - 1, iz)) / (2.0 * cell);
    let dz = (h(ix, iz + 1) - h(ix, iz - 1)) / (2.0 * cell);
    (dx * dx + dz * dz).sqrt()
}

pub(crate) fn grid_normal_f32(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> [f32; 3] {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let dx = h(ix + 1, iz) - h(ix - 1, iz);
    let dz = h(ix, iz + 1) - h(ix, iz - 1);
    vec3_normalize([-dx, 2.0 * cell, -dz], [0.0, 1.0, 0.0])
}

pub(crate) fn grid_concavity(heights: &[f32], n: i32, ix: i32, iz: i32, cell: f32) -> f32 {
    let h = |x: i32, z: i32| heights[(z.clamp(0, n - 1) * n + x.clamp(0, n - 1)) as usize];
    let center = h(ix, iz);
    let avg = (h(ix - 1, iz) + h(ix + 1, iz) + h(ix, iz - 1) + h(ix, iz + 1)) * 0.25;
    let denom = (cell * 0.18).max(1.0e-4);
    ((avg - center) / denom).clamp(-1.0, 1.0)
}

pub(crate) fn slope_at_field(field: &Field, x: f32, z: f32) -> ([f32; 3], f32) {
    let step = 16.0;
    let dx = field.height(x + step, z) - field.height(x - step, z);
    let dz = field.height(x, z + step) - field.height(x, z - step);
    let normal = vec3_normalize([-dx, 2.0 * step, -dz], [0.0, 1.0, 0.0]);
    let slope = (dx * dx + dz * dz).sqrt() / (2.0 * step);
    (normal, slope)
}

pub(crate) fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

pub(crate) fn peak_hash(angle: f32, radial: f32) -> f32 {
    let n =
        angle.to_bits().wrapping_mul(1_597_334_677) ^ radial.to_bits().wrapping_mul(3_812_015_801);
    (n >> 8) as f32 / 16_777_216.0 * 2.0 - 1.0
}

pub(crate) fn lerp_rgb(a: [f32; 3], b: [f32; 3], t: f32) -> [f32; 4] {
    let t = t.clamp(0.0, 1.0);
    [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
        1.0,
    ]
}

pub(crate) fn push_flat_triangle(
    mesh: &mut MeshData,
    a: [f32; 3],
    b: [f32; 3],
    c: [f32; 3],
    color: [f32; 4],
) {
    let normal = vec3_normalize(vec3_cross(vec3_sub(b, a), vec3_sub(c, a)), [0.0, 1.0, 0.0]);
    for p in [a, b, c] {
        mesh.positions.push(p);
        mesh.normals.push(normal);
        mesh.colors.push(color);
    }
}
