//! Low-poly forest standing on the slopes beyond the reach of streamed scatter.

use pp_ground::{TroughGround, trough_hash, trough_noise};
use pp_world::Field;
use rayon::prelude::*;

use super::solid::{Solid, V3, hex, mix, shade, up};
use super::{TREE_LINE_M, TroughMap};
use crate::geom::{smoothstep, vec3_normalize};
use crate::types::MeshData;

const TILE_M: f32 = 1024.0;
/// Streamed scatter owns the trees inside this distance of the road.
const INNER_M: f32 = 130.0;
const OUTER_M: f32 = 3_600.0;

/// Share of broadleaf trees in the stand at `(x, z)`, `alt` metres above the water.
pub(super) fn birch_share(x: f32, z: f32, alt: f32) -> f32 {
    (0.5 + trough_noise(x / 300.0, z / 300.0, 77) * 0.9 - alt / 1200.0).clamp(0.1, 0.9)
}

/// One merged tree mesh per occupied tile.
pub(super) fn build(field: &Field, ground: &TroughGround, map: &TroughMap) -> Vec<MeshData> {
    let (x0, x1, z0, z1) = field.spans();
    let lo = |v: f32| ((v - OUTER_M) / TILE_M).floor() as i32;
    let hi = |v: f32| ((v + OUTER_M) / TILE_M).ceil() as i32;
    let tiles: Vec<(i32, i32)> = (lo(z0)..hi(z1))
        .flat_map(|j| (lo(x0)..hi(x1)).map(move |i| (i, j)))
        .collect();
    tiles
        .par_iter()
        .map(|&(i, j)| tile(field, ground, map, i, j))
        .filter(|m| !m.indices.is_empty())
        .collect()
}

fn tile(field: &Field, ground: &TroughGround, map: &TroughMap, ti: i32, tj: i32) -> MeshData {
    let mut out = Solid::new();
    out.leaf = 1.0;
    let (ox, oz) = (ti as f32 * TILE_M, tj as f32 * TILE_M);
    let far = map.road_far(ox + TILE_M * 0.5, oz + TILE_M * 0.5);
    if far > OUTER_M + TILE_M * 0.7 {
        return out.mesh;
    }
    let land = ground.land();
    // Farther tiles trade count for size.
    let (per, grow) = if far < 1_300.0 {
        (104, 1.15)
    } else if far < 2_400.0 {
        (68, 1.5)
    } else {
        (46, 1.9)
    };
    let cell = TILE_M / per as f32;
    for j in 0..per {
        for i in 0..per {
            let (gi, gj) = (ti * per + i, tj * per + j);
            let r = |k: u32| trough_hash(gi, gj, 700 + k);
            let x = ox + (i as f32 + r(0)) * cell;
            let z = oz + (j as f32 + r(1)) * cell;
            let m = map.sample(x, z);
            if m[1] < 0.15 || m[0] < land.water_y() {
                continue;
            }
            let d = map.road_far(x, z);
            let keep = smoothstep(INNER_M - 30.0, INNER_M + 30.0, d)
                * (1.0 - smoothstep(OUTER_M * 0.75, OUTER_M, d));
            if r(2) > keep * 1.2 {
                continue;
            }
            let slope = map.slope(x, z);
            let cover = land.forest(x, z, m[0], slope, TREE_LINE_M);
            if r(3) > cover * 1.4 {
                continue;
            }
            if ground.cleared(x, z)
                || ground.in_structure(x, z, 8.0)
                || ground.stream_edge(x, z).is_some_and(|e| e < 5.0)
            {
                continue;
            }
            let y = field.height(x, z);
            if y < land.water_y() + 2.0 {
                continue;
            }
            out.sky = m[3];
            let alt = y - land.water_y();
            let birch = r(4) < birch_share(x, z, alt);
            let size = (0.7 + 0.6 * r(5)) * grow * (0.65 + 0.35 * cover);
            let base = [x, y - 1.0 - slope * 1.5, z];
            let spin = r(6) * std::f32::consts::TAU;
            let tone = 0.85 + 0.3 * r(7);
            if birch {
                let c = shade(mix(hex(0x4C6A26), hex(0x6E8430), r(8)), tone);
                broadleaf(&mut out, base, 11.0 * size, spin, c);
            } else {
                let c = shade(mix(hex(0x24402A), hex(0x34502C), r(8)), tone);
                conifer(&mut out, base, 17.0 * size, spin, c, per > 60);
            }
        }
    }
    out.mesh
}

fn ring(out: &mut Solid, o: V3, r: f32, n: i32, spin: f32, lift: f32, c: V3) -> i32 {
    let first = out.mesh.positions.len() as i32;
    for k in 0..n {
        let (s, co) = (spin + k as f32 / n as f32 * std::f32::consts::TAU).sin_cos();
        let nrm = vec3_normalize([co, lift, s], [0.0, 1.0, 0.0]);
        out.vert([o[0] + co * r, o[1], o[2] + s * r], nrm, c);
    }
    first
}

fn cone(out: &mut Solid, o: V3, r: f32, y0: f32, y1: f32, spin: f32, c: V3) {
    let n = 5;
    let b = ring(out, up(o, y0), r, n, spin, 0.35, shade(c, 0.7));
    let t = out.vert([o[0], o[1] + y1, o[2]], [0.0, 1.0, 0.0], shade(c, 1.15));
    for k in 0..n {
        out.tri(b + k, b + (k + 1) % n, t);
    }
}

fn conifer(out: &mut Solid, o: V3, h: f32, spin: f32, c: V3, tiers: bool) {
    if tiers {
        cone(out, o, h * 0.24, h * 0.08, h * 0.68, spin, c);
        cone(out, o, h * 0.16, h * 0.45, h, spin + 0.6, shade(c, 1.08));
    } else {
        cone(out, o, h * 0.25, 0.0, h, spin, c);
    }
}

fn broadleaf(out: &mut Solid, o: V3, h: f32, spin: f32, c: V3) {
    let n = 5;
    let b = ring(out, up(o, h * 0.45), h * 0.36, n, spin, 0.2, shade(c, 0.78));
    let t = out.vert([o[0], o[1] + h, o[2]], [0.0, 1.0, 0.0], shade(c, 1.15));
    let u = out.vert([o[0], o[1], o[2]], [0.0, -1.0, 0.0], shade(c, 0.5));
    for k in 0..n {
        out.tri(b + k, b + (k + 1) % n, t);
        out.tri(b + k, b + (k + 1) % n, u);
    }
}
