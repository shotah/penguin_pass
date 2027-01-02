//! Tileable detail textures baked for the trough shaders.

use pp_ground::trough_hash;
use rayon::prelude::*;

use crate::geom::smoothstep;

/// Square RGBA8 image.
#[derive(Clone, Debug, Default)]
pub struct TroughImage {
    pub size: usize,
    pub rgba: Vec<u8>,
}

fn hash(x: i32, y: i32, px: i32, py: i32, seed: u32) -> f32 {
    trough_hash(x.rem_euclid(px), y.rem_euclid(py), seed)
}

/// Tileable gradient noise, roughly `-1..1`. `u`, `v` in `0..1`.
fn perlin(u: f32, v: f32, px: i32, py: i32, seed: u32) -> f32 {
    let (x, y) = (u * px as f32, v * py as f32);
    let (ix, iy) = (x.floor() as i32, y.floor() as i32);
    let (fx, fy) = (x - ix as f32, y - iy as f32);
    let g = |a: i32, b: i32| {
        let (s, c) = (hash(ix + a, iy + b, px, py, seed) * std::f32::consts::TAU).sin_cos();
        c * (fx - a as f32) + s * (fy - b as f32)
    };
    let q = |t: f32| t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
    let (sx, sy) = (q(fx), q(fy));
    let top = g(0, 0) + (g(1, 0) - g(0, 0)) * sx;
    let bot = g(0, 1) + (g(1, 1) - g(0, 1)) * sx;
    (top + (bot - top) * sy) * 1.6
}

fn fbm(u: f32, v: f32, px: i32, py: i32, octaves: u32, seed: u32) -> f32 {
    let (mut sum, mut amp, mut norm) = (0.0, 1.0, 0.0);
    for o in 0..octaves {
        sum += perlin(u, v, px << o, py << o, seed + o * 31) * amp;
        norm += amp;
        amp *= 0.5;
    }
    sum / norm
}

fn ridged(u: f32, v: f32, px: i32, py: i32, octaves: u32, seed: u32) -> f32 {
    let (mut sum, mut amp, mut norm, mut weight) = (0.0, 1.0, 0.0, 1.0);
    for o in 0..octaves {
        let n = 1.0 - perlin(u, v, px << o, py << o, seed + o * 17).abs().min(1.0);
        let n = n * n * weight;
        weight = (n * 1.8).clamp(0.0, 1.0);
        sum += n * amp;
        norm += amp;
        amp *= 0.5;
    }
    sum / norm
}

struct Cell {
    edge: f32,
    dist: f32,
    id: f32,
    dx: f32,
    dy: f32,
}

fn voronoi(u: f32, v: f32, px: i32, py: i32, seed: u32) -> Cell {
    let (x, y) = (u * px as f32, v * py as f32);
    let (ix, iy) = (x.floor() as i32, y.floor() as i32);
    let (mut d1, mut d2) = (9.0_f32, 9.0_f32);
    let mut best = (0.0, 0.0, 0.0);
    for b in -1..=1 {
        for a in -1..=1 {
            let (cx, cy) = (ix + a, iy + b);
            let ox = cx as f32 + 0.1 + 0.8 * hash(cx, cy, px, py, seed) - x;
            let oy = cy as f32 + 0.1 + 0.8 * hash(cx, cy, px, py, seed + 1) - y;
            let d = ox.hypot(oy);
            if d < d1 {
                d2 = d1;
                d1 = d;
                best = (hash(cx, cy, px, py, seed + 2), ox, oy);
            } else if d < d2 {
                d2 = d;
            }
        }
    }
    Cell {
        edge: d2 - d1,
        dist: d1,
        id: best.0,
        dx: best.1,
        dy: best.2,
    }
}

fn byte(v: f32) -> u8 {
    (v.clamp(0.0, 1.0) * 255.0 + 0.5) as u8
}

fn fill<T: Send>(n: usize, f: impl Fn(f32, f32) -> T + Sync) -> Vec<T> {
    (0..n * n)
        .into_par_iter()
        .map(|k| f((k % n) as f32 / n as f32, (k / n) as f32 / n as f32))
        .collect()
}

/// R and G: independent fractal noise. B: ridged noise. A: rounded clumps.
pub(super) fn noise() -> TroughImage {
    let size = 256;
    let px = fill(size, |u, v| {
        let c = voronoi(u, v, 16, 16, 7);
        [
            byte(0.5 + fbm(u, v, 4, 4, 5, 1) * 1.25),
            byte(0.5 + fbm(u, v, 8, 8, 4, 101) * 1.2),
            byte(ridged(u, v, 6, 6, 4, 201) * 1.3),
            byte((1.0 - c.dist * 1.3) * (0.6 + 0.4 * c.id) * 1.3),
        ]
    });
    TroughImage {
        size,
        rgba: px.into_flattened(),
    }
}

/// One set of parallel joints. `a`, `b` are whole cycles across the tile.
fn joints(u: f32, v: f32, a: f32, b: f32, wobble: f32, seed: u32) -> (f32, f32) {
    let q = u * a + v * b + wobble;
    let i = q.floor();
    // Both cycle counts are multiples of four, so ids repeat seamlessly.
    (q - i, trough_hash((i as i32).rem_euclid(4), 3, seed))
}

/// Fractured gneiss. R, G: surface slope. B: tone. A: height.
pub(super) fn rock() -> TroughImage {
    let size = 1024_usize;
    let field = fill(size, |u, v| {
        let wu = u + fbm(u, v, 4, 4, 3, 11) * 0.05;
        let wv = v + fbm(u, v, 4, 4, 3, 12) * 0.05;
        // Broad polished slabs between rougher, broken ground.
        let broken = smoothstep(-0.1, 0.4, fbm(u, v, 3, 3, 3, 13));
        let broad = fbm(wu, wv, 4, 4, 6, 14);
        let crag = ridged(wu, wv, 5, 4, 6, 15);

        // Steep master joints and a shallower cross set.
        let wob = fbm(u, v, 8, 8, 3, 16) * 0.2;
        let (f1, id1) = joints(wu, wv, 12.0, 4.0, wob, 17);
        let (f2, id2) = joints(wu, wv, 4.0, 16.0, wob * 1.5, 18);
        let gap1 = smoothstep(-0.2, 0.25, fbm(u, v, 6, 3, 2, 19));
        let gap2 = smoothstep(-0.1, 0.3, fbm(u, v, 4, 8, 2, 20));
        let crack = |f: f32, w: f32| 1.0 - smoothstep(0.0, w, f.min(1.0 - f));
        let c1 = crack(f1, 0.07) * gap1;
        let c2 = crack(f2, 0.08) * gap2 * (0.3 + 0.7 * broken);

        let block = voronoi(wu, wv, 16, 8, 21);
        let small = voronoi(wu + 0.3, wv, 40, 28, 25);
        let tilt = |c: &Cell| {
            let (s, k) = (c.id * 40.0).sin_cos();
            (c.dx * k + c.dy * s) * 0.5 + (c.id - 0.5) * 0.4
        };
        let bevel = smoothstep(0.0, 0.12, block.edge);
        let bevel2 = smoothstep(0.0, 0.15, small.edge);

        let mut h = broad * 0.9 + (crag - 0.4) * (0.35 + 0.6 * broken);
        h += (f1 - 0.5) * 0.22 * gap1 + (id1 - 0.5) * 0.12 * gap1;
        h += (f2 - 0.5) * 0.16 * gap2;
        h -= c1 * 0.16 + c2 * 0.10;
        h += broken * (tilt(&block) * 0.5 * bevel + tilt(&small) * 0.16 * bevel2);
        h -= broken * ((1.0 - bevel) * 0.08 + (1.0 - bevel2) * 0.03);

        let grain = fbm(u, v, 64, 64, 3, 30);
        let tone = 0.5
            + fbm(wu, wv, 6, 6, 4, 31) * 0.55
            + (id1 - 0.5) * 0.16 * gap1
            + (id2 - 0.5) * 0.05 * gap2
            + (block.id - 0.5) * 0.14 * broken
            + grain * 0.25
            - c1 * 0.35
            - c2 * 0.25
            - (1.0 - bevel) * broken * 0.2;
        (h, tone)
    });
    let at = |x: isize, y: isize| {
        let n = size as isize;
        field[(y.rem_euclid(n) * n + x.rem_euclid(n)) as usize].0
    };
    let (lo, hi) = field
        .iter()
        .fold((f32::MAX, f32::MIN), |(l, h), p| (l.min(p.0), h.max(p.0)));
    let px: Vec<[u8; 4]> = (0..size * size)
        .into_par_iter()
        .map(|k| {
            let (x, y) = ((k % size) as isize, (k / size) as isize);
            let dx = at(x + 1, y) - at(x - 1, y);
            let dy = at(x, y + 1) - at(x, y - 1);
            // Cavity from a ring of neighbours.
            let mut ring = 0.0;
            for (ox, oy) in [
                (9, 0),
                (-9, 0),
                (0, 9),
                (0, -9),
                (6, 6),
                (-6, 6),
                (6, -6),
                (-6, -6),
            ] {
                ring += at(x + ox, y + oy);
            }
            let (h, tone) = field[k];
            let cavity = (h - ring / 8.0) * 2.2;
            let s = 8.0;
            [
                byte(0.5 - dx * s),
                byte(0.5 - dy * s),
                byte(tone + cavity.clamp(-0.35, 0.2)),
                byte((h - lo) / (hi - lo)),
            ]
        })
        .collect();
    TroughImage {
        size,
        rgba: px.into_flattened(),
    }
}
