//! Adaptive terrain mesh for an authored trough: fine beside the road, coarse on the far peaks.

use std::collections::HashMap;

use pp_ground::TroughGround;
use pp_world::Field;
use rayon::prelude::*;

use crate::geom::vec3_normalize;
use crate::types::MeshData;

use super::{TREE_LINE_M, TroughMap, TroughTile};

const NEAR_PATCH: i32 = 16;
const FAR_PATCH: i32 = 256;
const FAR_TILE: i32 = 2048;
/// How far beyond the road the mesh reaches.
pub(super) const REACH_M: i32 = 8_192;
const ROAD_UV_M: f32 = 24.0;
const STREAM_UV_M: f32 = 16.0;

#[derive(Clone, Copy, PartialEq, Eq)]
struct Patch {
    x: i32,
    z: i32,
    size: i32,
    step: i32,
}

/// How one vertex follows a coarser neighbour edge.
#[derive(Clone, Copy)]
enum Snap {
    Free,
    AlongX(i32),
    AlongZ(i32),
}

fn cell(v: i32, size: i32) -> i32 {
    v.div_euclid(size)
}

fn near_patch(px: i32, pz: i32, step: i32) -> Patch {
    Patch {
        x: px * NEAR_PATCH,
        z: pz * NEAR_PATCH,
        size: NEAR_PATCH,
        step,
    }
}

fn far_patch(fx: i32, fz: i32, step: i32) -> Patch {
    Patch {
        x: fx * FAR_PATCH,
        z: fz * FAR_PATCH,
        size: FAR_PATCH,
        step,
    }
}

/// Seam rule for a lattice vertex, given the patches in its four quadrants.
fn snap_at(x: i32, z: i32, find: &impl Fn(i32, i32) -> Option<Patch>) -> Snap {
    let (Some(a), Some(b), Some(c), Some(d)) = (
        find(x - 1, z - 1),
        find(x, z - 1),
        find(x - 1, z),
        find(x, z),
    ) else {
        return Snap::Free;
    };
    let step = a.step.max(b.step).max(c.step).max(d.step);
    if a != b && c != d && (a == c || b == d) {
        Snap::AlongZ(step)
    } else if a != c && b != d && (a == b || c == d) {
        Snap::AlongX(step)
    } else {
        Snap::Free
    }
}

fn vertex_y(field: &Field, x: i32, z: i32, snap: Snap) -> f32 {
    let h = |x: i32, z: i32| field.height(x as f32, z as f32);
    let (t, step) = match snap {
        Snap::Free => return h(x, z),
        Snap::AlongX(s) => (x, s),
        Snap::AlongZ(s) => (z, s),
    };
    let t0 = cell(t, step) * step;
    if t0 == t {
        return h(x, z);
    }
    let u = (t - t0) as f32 / step as f32;
    let (h0, h1) = if matches!(snap, Snap::AlongX(_)) {
        (h(t0, z), h(t0 + step, z))
    } else {
        (h(x, t0), h(x, t0 + step))
    };
    h0 + (h1 - h0) * u
}

fn flip(h00: f32, h10: f32, h01: f32, h11: f32) -> bool {
    (h00 - h11).abs() < (h10 - h01).abs()
}

struct Ctx<'a> {
    field: &'a Field,
    ground: &'a TroughGround,
    map: &'a TroughMap,
}

fn emit(ctx: &Ctx, p: Patch, find: &impl Fn(i32, i32) -> Option<Patch>, mesh: &mut MeshData) {
    let n = p.size / p.step;
    let w = n + 3;
    let mut hs = vec![0.0_f32; (w * w) as usize];
    for j in -1..=n + 1 {
        for i in -1..=n + 1 {
            let (x, z) = (p.x + i * p.step, p.z + j * p.step);
            let on_edge = (i == 0 || i == n || j == 0 || j == n)
                && (0..=n).contains(&i)
                && (0..=n).contains(&j);
            let snap = if on_edge {
                snap_at(x, z, find)
            } else {
                Snap::Free
            };
            hs[((j + 1) * w + i + 1) as usize] = vertex_y(ctx.field, x, z, snap);
        }
    }
    let land = ctx.ground.land();
    if p.size == FAR_PATCH && hs.iter().all(|&h| h < land.water_y() - 10.0) {
        return;
    }
    let at = |i: i32, j: i32| hs[((j + 1) * w + i + 1) as usize];
    let base = mesh.positions.len() as i32;
    let step = p.step as f32;
    let near = p.size == NEAR_PATCH;
    let (x0, z0, s) = (p.x as f32, p.z as f32, p.size as f32);
    let holes = near
        && ctx
            .field
            .box_intersects_terrain_hole(x0, x0 + s, z0, z0 + s);
    for j in 0..=n {
        for i in 0..=n {
            let x = (p.x + i * p.step) as f32;
            let z = (p.z + j * p.step) as f32;
            let y = at(i, j);
            let dx = at(i + 1, j) - at(i - 1, j);
            let dz = at(i, j + 1) - at(i, j - 1);
            let normal = vec3_normalize([-dx, 2.0 * step, -dz], [0.0, 1.0, 0.0]);
            let slope = dx.hypot(dz) / (2.0 * step);
            let m = ctx.map.sample(x, z);
            let (forest, road, stream) = if near {
                let road = ctx.ground.road_distance(x, z, ROAD_UV_M);
                let mut f = land.forest(x, z, y, slope.max(ctx.map.slope(x, z)), TREE_LINE_M);
                if f > 0.0 && ctx.ground.cleared(x, z) {
                    f = 0.0;
                }
                let stream = ctx
                    .ground
                    .stream_edge(x, z)
                    .map_or(STREAM_UV_M, |e| e.clamp(-4.0, STREAM_UV_M));
                (f, road, stream)
            } else {
                let stream = ctx
                    .ground
                    .stream_edge(x, z)
                    .map_or(STREAM_UV_M, |e| e.clamp(-4.0, STREAM_UV_M));
                (m[1], ROAD_UV_M, stream)
            };
            mesh.positions.push([x, y, z]);
            mesh.normals.push(normal);
            mesh.colors
                .push([forest, land.meadow(x, z), land.glacier(x, z), m[3]]);
            mesh.uvs.push([road, stream]);
        }
    }
    let row = n + 1;
    for j in 0..n {
        for i in 0..n {
            if holes
                && ctx.field.in_terrain_hole(
                    (p.x + i * p.step) as f32 + step * 0.5,
                    (p.z + j * p.step) as f32 + step * 0.5,
                )
            {
                continue;
            }
            let i00 = base + j * row + i;
            let (i10, i01, i11) = (i00 + 1, i00 + row, i00 + row + 1);
            if flip(at(i, j), at(i + 1, j), at(i, j + 1), at(i + 1, j + 1)) {
                mesh.indices.extend([i00, i10, i11, i00, i11, i01]);
            } else {
                mesh.indices.extend([i00, i10, i01, i10, i11, i01]);
            }
        }
    }
}

fn near_step(ground: &TroughGround, px: i32, pz: i32) -> i32 {
    let s = NEAR_PATCH as f32;
    let (cx, cz) = (px as f32 * s + s * 0.5, pz as f32 * s + s * 0.5);
    let d = ground.road_distance(cx, cz, 72.0);
    if ground.needs_detail(cx, cz, 10.0) {
        return if d < 36.0 || ground.in_structure(cx, cz, 24.0) {
            1
        } else if d < 72.0 {
            2
        } else {
            4
        };
    }
    if d < 22.0 {
        2
    } else if d < 72.0 {
        4
    } else {
        8
    }
}

fn far_step(ground: &TroughGround, map: &TroughMap, fx: i32, fz: i32) -> i32 {
    let land = ground.land();
    let cx = (fx * FAR_PATCH + FAR_PATCH / 2) as f32;
    let cz = (fz * FAR_PATCH + FAR_PATCH / 2) as f32;
    let d = map.road_far(cx, cz);
    let mut lo = f32::MAX;
    let mut hi = f32::MIN;
    let mut wet = false;
    for k in 0..25 {
        let x = cx + ((k % 5) - 2) as f32 * 60.0;
        let z = cz + ((k / 5) - 2) as f32 * 60.0;
        let h = land.shape(x, z);
        lo = lo.min(h);
        hi = hi.max(h);
        wet |= ground.stream_edge(x, z).is_some();
    }
    let skerry = land
        .spec()
        .peaks
        .iter()
        .any(|p| p.top_m < 80.0 && (p.x - cx).hypot(p.z - cz) < p.radius_m + 180.0);
    if hi < land.water_y() - 20.0 && !skerry {
        return 64;
    }
    let mut step = if d < 700.0 {
        8
    } else if d < 2_600.0 {
        16
    } else if d < 5_000.0 {
        32
    } else {
        64
    };
    if hi - lo < 30.0 && !skerry && d > 700.0 && step < 64 {
        step *= 2;
    }
    if wet && d < 2_600.0 {
        step = 8;
    }
    step
}

/// Builds every terrain tile. Near tiles carry a coarse twin for distance.
pub(super) fn build(field: &Field, ground: &TroughGround, map: &TroughMap) -> Vec<TroughTile> {
    let ctx = Ctx { field, ground, map };
    let (min_x, max_x, min_z, max_z) = field.spans();
    let per = FAR_PATCH / NEAR_PATCH;
    let per_far = FAR_TILE / FAR_PATCH;
    let f0x = cell(min_x as i32 - REACH_M, FAR_TILE) * per_far;
    let f1x = (cell(max_x as i32 + REACH_M, FAR_TILE) + 1) * per_far;
    let f0z = cell(min_z as i32 - REACH_M, FAR_TILE) * per_far;
    let f1z = (cell(max_z as i32 + REACH_M, FAR_TILE) + 1) * per_far;

    let mut near_tiles = Vec::new();
    let mut far: HashMap<(i32, i32), i32> = HashMap::new();
    for fz in f0z..f1z {
        for fx in f0x..f1x {
            let cx = (fx * FAR_PATCH + FAR_PATCH / 2) as f32;
            let cz = (fz * FAR_PATCH + FAR_PATCH / 2) as f32;
            if map.road_far(cx, cz) < 300.0 {
                near_tiles.push((fx, fz));
            } else {
                far.insert((fx, fz), far_step(ground, map, fx, fz));
            }
        }
    }
    let keys: Vec<(i32, i32)> = near_tiles
        .iter()
        .flat_map(|&(tx, tz)| (0..per * per).map(move |k| (tx * per + k % per, tz * per + k / per)))
        .collect();
    let near: HashMap<(i32, i32), i32> = keys
        .par_iter()
        .map(|&(px, pz)| ((px, pz), near_step(ground, px, pz)))
        .collect();
    let find = |x: i32, z: i32| {
        let (px, pz) = (cell(x, NEAR_PATCH), cell(z, NEAR_PATCH));
        if let Some(&s) = near.get(&(px, pz)) {
            return Some(near_patch(px, pz, s));
        }
        let (fx, fz) = (cell(x, FAR_PATCH), cell(z, FAR_PATCH));
        far.get(&(fx, fz)).map(|&s| far_patch(fx, fz, s))
    };

    let mut tiles: Vec<TroughTile> = near_tiles
        .par_iter()
        .map(|&(tx, tz)| {
            let mut mesh = MeshData::default();
            for k in 0..per * per {
                let key = (tx * per + k % per, tz * per + k / per);
                emit(&ctx, near_patch(key.0, key.1, near[&key]), &find, &mut mesh);
            }
            let mut coarse = MeshData::default();
            let p = far_patch(tx, tz, 16);
            emit(&ctx, p, &|_, _| Some(p), &mut coarse);
            if coarse.indices.is_empty() {
                return TroughTile { mesh, coarse };
            }
            skirt(&mut coarse, 17, 40.0);
            TroughTile { mesh, coarse }
        })
        .collect();

    let mut groups = Vec::new();
    for gz in f0z / per_far..f1z / per_far {
        for gx in f0x / per_far..f1x / per_far {
            groups.push((gx, gz));
        }
    }
    let far_tiles: Vec<TroughTile> = groups
        .par_iter()
        .map(|&(gx, gz)| {
            let mut mesh = MeshData::default();
            for k in 0..per_far * per_far {
                let key = (gx * per_far + k % per_far, gz * per_far + k / per_far);
                if let Some(&step) = far.get(&key) {
                    emit(&ctx, far_patch(key.0, key.1, step), &find, &mut mesh);
                }
            }
            TroughTile {
                mesh,
                coarse: MeshData::default(),
            }
        })
        .filter(|t| !t.mesh.indices.is_empty())
        .collect();
    tiles.extend(far_tiles);
    tiles
}

fn skirt(mesh: &mut MeshData, n: i32, drop: f32) {
    let mut ring = Vec::new();
    ring.extend(0..n - 1);
    ring.extend((0..n - 1).map(|i| i * n + n - 1));
    ring.extend((1..n).rev().map(|i| (n - 1) * n + i));
    ring.extend((1..n).rev().map(|i| i * n));
    let base = mesh.positions.len() as i32;
    for &r in &ring {
        let r = r as usize;
        let mut p = mesh.positions[r];
        p[1] -= drop;
        mesh.positions.push(p);
        mesh.normals.push(mesh.normals[r]);
        mesh.colors.push(mesh.colors[r]);
        mesh.uvs.push(mesh.uvs[r]);
    }
    let len = ring.len() as i32;
    for k in 0..len {
        let k1 = (k + 1) % len;
        let (a, b, c, d) = (ring[k as usize], ring[k1 as usize], base + k, base + k1);
        mesh.indices.extend([a, b, c, b, d, c, a, c, b, b, c, d]);
    }
}

/// Height of the drawn near mesh at `(x, z)`.
#[must_use]
pub fn drawn_y(field: &Field, ground: &TroughGround, x: f32, z: f32) -> f32 {
    let px = (x / NEAR_PATCH as f32).floor() as i32;
    let pz = (z / NEAR_PATCH as f32).floor() as i32;
    let step = near_step(ground, px, pz);
    let p = near_patch(px, pz, step);
    let s = step as f32;
    let n = NEAR_PATCH / step;
    let fx = (x - p.x as f32) / s;
    let fz = (z - p.z as f32) / s;
    let i = (fx as i32).clamp(0, n - 1);
    let j = (fz as i32).clamp(0, n - 1);
    let (u, v) = (fx - i as f32, fz - j as f32);
    let find = |x: i32, z: i32| {
        let (a, b) = (cell(x, NEAR_PATCH), cell(z, NEAR_PATCH));
        Some(near_patch(
            a,
            b,
            if (a, b) == (px, pz) {
                step
            } else {
                near_step(ground, a, b)
            },
        ))
    };
    let vert = |a: i32, b: i32| {
        let (vx, vz) = (p.x + a * step, p.z + b * step);
        let snap = if a == 0 || a == n || b == 0 || b == n {
            snap_at(vx, vz, &find)
        } else {
            Snap::Free
        };
        vertex_y(field, vx, vz, snap)
    };
    let (h00, h10, h01, h11) = (
        vert(i, j),
        vert(i + 1, j),
        vert(i, j + 1),
        vert(i + 1, j + 1),
    );
    if flip(h00, h10, h01, h11) {
        if u >= v {
            h00 + (h10 - h00) * u + (h11 - h10) * v
        } else {
            h00 + (h01 - h00) * v + (h11 - h01) * u
        }
    } else if u + v <= 1.0 {
        h00 + (h10 - h00) * u + (h01 - h00) * v
    } else {
        h11 + (h01 - h11) * (1.0 - u) + (h10 - h11) * (1.0 - v)
    }
}
