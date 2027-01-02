//! Glacial trough landform: U-shaped channels carved out of a highland plateau.
//!
//! [`TroughLand`] is the natural ground before any road is cut into it. Course
//! generators query it to lay a road along the shore and up the walls.

use pp_course::{Trough, TroughArea, TroughPeak, TroughStation, TroughTerrace, TroughWall};

use crate::relief::smoothstep;

const STATION_STEP_M: f32 = 40.0;
const MACRO_CELL_M: f32 = 32.0;
const MACRO_PAD_M: f32 = 6_000.0;
const PARAM_CELL_M: f32 = 128.0;

/// One resampled centreline station.
#[derive(Clone, Copy, Debug)]
struct Station {
    x: f32,
    z: f32,
    along: f32,
    half_width: f32,
    floor: f32,
    left: TroughWall,
    right: TroughWall,
}

/// Cross-section parameters blended smoothly over the map.
#[derive(Clone, Copy, Default)]
struct Params {
    half_width: f32,
    floor: f32,
    wall: [f32; 6],
}

fn wall_arr(w: TroughWall) -> [f32; 6] {
    [
        w.apron_m,
        w.apron_rise_m,
        w.run_m,
        w.rim_m,
        w.shelf_m,
        w.shelf_rise_m,
    ]
}

fn arr_wall(a: [f32; 6]) -> TroughWall {
    TroughWall {
        apron_m: a[0],
        apron_rise_m: a[1],
        run_m: a[2],
        rim_m: a[3],
        shelf_m: a[4],
        shelf_rise_m: a[5],
    }
}

struct Grid<T> {
    origin: [f32; 2],
    cell: f32,
    nx: usize,
    nz: usize,
    data: Vec<T>,
}

impl<T: Copy + Default + Send> Grid<T> {
    fn build(min: [f32; 2], max: [f32; 2], cell: f32, f: impl Fn(f32, f32) -> T + Sync) -> Self {
        let nx = ((max[0] - min[0]) / cell).ceil() as usize + 1;
        let nz = ((max[1] - min[1]) / cell).ceil() as usize + 1;
        let mut data = vec![T::default(); nx * nz];
        let threads = std::thread::available_parallelism()
            .map_or(4, |n| n.get())
            .min(12);
        let rows = nz.div_ceil(threads);
        let f = &f;
        std::thread::scope(|sc| {
            for (k, chunk) in data.chunks_mut(rows * nx).enumerate() {
                sc.spawn(move || {
                    for (i, v) in chunk.iter_mut().enumerate() {
                        let x = min[0] + (i % nx) as f32 * cell;
                        let z = min[1] + (k * rows + i / nx) as f32 * cell;
                        *v = f(x, z);
                    }
                });
            }
        });
        Self {
            origin: min,
            cell,
            nx,
            nz,
            data,
        }
    }

    fn locate(&self, x: f32, z: f32) -> (usize, usize, f32, f32) {
        let fx = ((x - self.origin[0]) / self.cell).clamp(0.0, (self.nx - 1) as f32 - 0.001);
        let fz = ((z - self.origin[1]) / self.cell).clamp(0.0, (self.nz - 1) as f32 - 0.001);
        let (ix, iz) = (fx as usize, fz as usize);
        (ix, iz, fx - ix as f32, fz - iz as f32)
    }

    fn at(&self, ix: isize, iz: isize) -> T {
        let ix = ix.clamp(0, self.nx as isize - 1) as usize;
        let iz = iz.clamp(0, self.nz as isize - 1) as usize;
        self.data[iz * self.nx + ix]
    }
}

impl Grid<f32> {
    fn cubic(&self, x: f32, z: f32) -> f32 {
        let (ix, iz, tx, tz) = self.locate(x, z);
        let (ix, iz) = (ix as isize, iz as isize);
        let mut col = [0.0; 4];
        for (k, c) in col.iter_mut().enumerate() {
            let j = iz + k as isize - 1;
            *c = catmull(
                self.at(ix - 1, j),
                self.at(ix, j),
                self.at(ix + 1, j),
                self.at(ix + 2, j),
                tx,
            );
        }
        catmull(col[0], col[1], col[2], col[3], tz)
    }

    fn linear(&self, x: f32, z: f32) -> f32 {
        let (ix, iz, tx, tz) = self.locate(x, z);
        let i = iz * self.nx + ix;
        let d = &self.data;
        lerp(
            lerp(d[i], d[i + 1], tx),
            lerp(d[i + self.nx], d[i + self.nx + 1], tx),
            tz,
        )
    }
}

struct Channel {
    stations: Vec<Station>,
    coarse: Vec<Station>,
    main: bool,
    reach: f32,
}

impl Channel {
    fn new(src: &[TroughStation], main: bool) -> Self {
        let stations = resample(src);
        let mut coarse: Vec<Station> = stations.iter().step_by(5).copied().collect();
        let last = stations[stations.len() - 1];
        if coarse[coarse.len() - 1].along < last.along {
            coarse.push(last);
        }
        let reach = stations
            .iter()
            .map(|s| s.half_width + s.left.span_m().max(s.right.span_m()))
            .fold(0.0, f32::max)
            + 1_000.0;
        Self {
            stations,
            coarse,
            main,
            reach,
        }
    }

    fn nearest(&self, x: f32, z: f32) -> (f32, usize, f32) {
        let st = &self.stations;
        let mut best = (f32::MAX, 0, 0.0);
        // Coarse pass, then refine around the winner.
        let mut i = 0;
        let mut guess = 0;
        while i + 1 < st.len() {
            let j = (i + 5).min(st.len() - 1);
            let (d2, _) = seg_dist(&st[i], &st[j], x, z);
            if d2 < best.0 {
                best.0 = d2;
                guess = i;
            }
            i = j;
        }
        best.0 = f32::MAX;
        for i in guess.saturating_sub(6)..(guess + 12).min(st.len() - 1) {
            let (d2, t) = seg_dist(&st[i], &st[i + 1], x, z);
            if d2 < best.0 {
                best = (d2, i, t);
            }
        }
        (best.0.sqrt(), best.1, best.2)
    }

    /// Soft blend of cross-sections, so parameters never jump between reaches.
    fn params(&self, x: f32, z: f32) -> Params {
        let mut rmin = f32::MAX;
        for c in &self.coarse {
            rmin = rmin.min((c.x - x).hypot(c.z - z));
        }
        let sigma = 160.0 + rmin * 0.35;
        let mut out = Params::default();
        let mut wsum = 0.0;
        let n = self.coarse.len();
        for (i, c) in self.coarse.iter().enumerate() {
            let r = (c.x - x).hypot(c.z - z);
            let e = (r - rmin) / sigma;
            if e > 3.0 {
                continue;
            }
            let w = (-e * e).exp();
            let (a, b) = (
                &self.coarse[i.saturating_sub(1)],
                &self.coarse[(i + 1).min(n - 1)],
            );
            let (tx, tz) = (b.x - a.x, b.z - a.z);
            let l = tx.hypot(tz).max(1.0e-3);
            let lateral = ((x - c.x) * -tz + (z - c.z) * tx) / l;
            let mix = smoothstep(-0.4, 0.4, lateral / r.max(1.0));
            let (lw, rw) = (wall_arr(c.left), wall_arr(c.right));
            for k in 0..6 {
                out.wall[k] += w * lerp(lw[k], rw[k], mix);
            }
            out.half_width += w * c.half_width;
            out.floor += w * c.floor;
            wsum += w;
        }
        out.half_width /= wsum;
        out.floor /= wsum;
        for v in &mut out.wall {
            *v /= wsum;
        }
        out
    }
}

fn sample_params(g: &Grid<Params>, x: f32, z: f32) -> Params {
    let (ix, iz, tx, tz) = g.locate(x, z);
    let i = iz * g.nx + ix;
    let c = [
        (g.data[i], (1.0 - tx) * (1.0 - tz)),
        (g.data[i + 1], tx * (1.0 - tz)),
        (g.data[i + g.nx], (1.0 - tx) * tz),
        (g.data[i + g.nx + 1], tx * tz),
    ];
    let mut out = Params::default();
    for (p, w) in c {
        out.half_width += p.half_width * w;
        out.floor += p.floor * w;
        for k in 0..6 {
            out.wall[k] += p.wall[k] * w;
        }
    }
    out
}

/// Where a point sits relative to one channel.
#[derive(Clone, Copy, Debug)]
pub struct ChannelFrame {
    /// Metres along the centreline.
    pub along_m: f32,
    /// Signed offset from the centreline, positive to the right.
    pub offset_m: f32,
    /// Half width of the floor here.
    pub half_width_m: f32,
    /// Floor height here, above the water table.
    pub floor_m: f32,
    /// Wall on this side.
    pub wall: TroughWall,
}

/// A point and frame on a channel centreline.
#[derive(Clone, Copy, Debug)]
pub struct ChannelPose {
    /// World X.
    pub x: f32,
    /// World Z.
    pub z: f32,
    /// Unit tangent X.
    pub tx: f32,
    /// Unit tangent Z.
    pub tz: f32,
    /// Half width of the floor.
    pub half_width_m: f32,
    /// Floor height above the water table.
    pub floor_m: f32,
    /// Left wall.
    pub left: TroughWall,
    /// Right wall.
    pub right: TroughWall,
}

impl ChannelPose {
    /// World XZ at a signed offset, positive to the right.
    #[must_use]
    pub fn at(&self, offset_m: f32) -> (f32, f32) {
        (self.x - self.tz * offset_m, self.z + self.tx * offset_m)
    }
}

fn lerp(a: f32, b: f32, t: f32) -> f32 {
    a + (b - a) * t
}

fn lerp_wall(a: TroughWall, b: TroughWall, t: f32) -> TroughWall {
    TroughWall {
        apron_m: lerp(a.apron_m, b.apron_m, t),
        apron_rise_m: lerp(a.apron_rise_m, b.apron_rise_m, t),
        run_m: lerp(a.run_m, b.run_m, t),
        rim_m: lerp(a.rim_m, b.rim_m, t),
        shelf_m: lerp(a.shelf_m, b.shelf_m, t),
        shelf_rise_m: lerp(a.shelf_rise_m, b.shelf_rise_m, t),
    }
}

pub(crate) fn smin(a: f32, b: f32, k: f32) -> f32 {
    let h = (k - (a - b).abs()).max(0.0) / k;
    a.min(b) - h * h * k * 0.25
}

pub(crate) fn smax(a: f32, b: f32, k: f32) -> f32 {
    -smin(-a, -b, k)
}

fn hash(ix: i32, iz: i32, seed: u32) -> u32 {
    let mut n = seed.wrapping_mul(0x9E37_79B1)
        ^ (ix as u32).wrapping_mul(0x85EB_CA6B)
        ^ (iz as u32).wrapping_mul(0xC2B2_AE35);
    n ^= n >> 15;
    n = n.wrapping_mul(0x2C1B_3C6D);
    n ^= n >> 12;
    n = n.wrapping_mul(0x297A_2D39);
    n ^ (n >> 15)
}

/// Uniform hash in `0..1`.
#[must_use]
pub fn trough_hash(ix: i32, iz: i32, seed: u32) -> f32 {
    (hash(ix, iz, seed) >> 8) as f32 / 16_777_216.0
}

fn grad(ix: i32, iz: i32, seed: u32, dx: f32, dz: f32) -> f32 {
    const G: [(f32, f32); 8] = [
        (1.0, 0.0),
        (-1.0, 0.0),
        (0.0, 1.0),
        (0.0, -1.0),
        (0.707, 0.707),
        (-0.707, 0.707),
        (0.707, -0.707),
        (-0.707, -0.707),
    ];
    let (gx, gz) = G[(hash(ix, iz, seed) & 7) as usize];
    gx * dx + gz * dz
}

/// Gradient noise in roughly `-1..1`.
#[must_use]
pub fn trough_noise(x: f32, z: f32, seed: u32) -> f32 {
    let fx0 = x.floor();
    let fz0 = z.floor();
    let ix = fx0 as i32;
    let iz = fz0 as i32;
    let fx = x - fx0;
    let fz = z - fz0;
    let ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0);
    let uz = fz * fz * fz * (fz * (fz * 6.0 - 15.0) + 10.0);
    let a = grad(ix, iz, seed, fx, fz);
    let b = grad(ix + 1, iz, seed, fx - 1.0, fz);
    let c = grad(ix, iz + 1, seed, fx, fz - 1.0);
    let d = grad(ix + 1, iz + 1, seed, fx - 1.0, fz - 1.0);
    lerp(lerp(a, b, ux), lerp(c, d, ux), uz) * 1.5
}

pub(crate) fn fbm(x: f32, z: f32, octaves: u32, seed: u32) -> f32 {
    let (mut x, mut z) = (x, z);
    let mut amp = 1.0;
    let mut sum = 0.0;
    let mut norm = 0.0;
    for o in 0..octaves {
        sum += trough_noise(x, z, seed.wrapping_add(o * 31)) * amp;
        norm += amp;
        amp *= 0.5;
        let nx = (x * 0.8 - z * 0.6) * 2.03;
        z = (x * 0.6 + z * 0.8) * 2.03;
        x = nx;
    }
    sum / norm
}

/// Ridged multifractal in `0..1`.
pub(crate) fn ridged(x: f32, z: f32, octaves: u32, seed: u32) -> f32 {
    let (mut x, mut z) = (x, z);
    let mut amp = 0.5;
    let mut sum = 0.0;
    let mut weight = 1.0;
    let mut norm = 0.0;
    for o in 0..octaves {
        let n = 1.0 - trough_noise(x, z, seed.wrapping_add(o * 57)).abs().min(1.0);
        let n = n * n * weight;
        weight = (n * 1.8).clamp(0.0, 1.0);
        sum += n * amp;
        norm += amp;
        amp *= 0.5;
        let nx = (x * 0.8 - z * 0.6) * 2.1;
        z = (x * 0.6 + z * 0.8) * 2.1;
        x = nx;
    }
    sum / norm
}

/// Noise stretched down the fall line `(nx, nz)`, blended from four fixed directions.
fn fall_line(x: f32, z: f32, nx: f32, nz: f32, size: f32, seed: u32) -> f32 {
    const DIRS: [(f32, f32); 4] = [(1.0, 0.0), (0.707, 0.707), (0.0, 1.0), (-0.707, 0.707)];
    let mut sum = 0.0;
    let mut norm = 0.0;
    for (k, &(dx, dz)) in DIRS.iter().enumerate() {
        let a = (nx * dx + nz * dz).abs();
        let w = smoothstep(0.75, 1.0, a);
        if w <= 0.0 {
            continue;
        }
        let along = (x * dx + z * dz) / (size * 3.0);
        let across = (z * dx - x * dz) / size;
        sum += trough_noise(across, along, seed + k as u32 * 101) * w;
        norm += w * w;
    }
    sum / norm.sqrt().max(1.0e-3)
}

fn catmull(p0: f32, p1: f32, p2: f32, p3: f32, t: f32) -> f32 {
    let t2 = t * t;
    let t3 = t2 * t;
    0.5 * (2.0 * p1
        + (p2 - p0) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (3.0 * p1 - p0 - 3.0 * p2 + p3) * t3)
}

fn resample(src: &[TroughStation]) -> Vec<Station> {
    let mut out: Vec<Station> = Vec::new();
    let n = src.len();
    let mut along = 0.0;
    for i in 0..n - 1 {
        let p0 = &src[i.saturating_sub(1)];
        let p1 = &src[i];
        let p2 = &src[i + 1];
        let p3 = &src[(i + 2).min(n - 1)];
        let len = (p2.x - p1.x).hypot(p2.z - p1.z);
        let steps = ((len / STATION_STEP_M).ceil() as usize).max(1);
        let last = if i + 2 == n { steps } else { steps - 1 };
        for s in 0..=last {
            let t = s as f32 / steps as f32;
            let x = catmull(p0.x, p1.x, p2.x, p3.x, t);
            let z = catmull(p0.z, p1.z, p2.z, p3.z, t);
            if let Some(prev) = out.last() {
                along += (x - prev.x).hypot(z - prev.z);
            }
            let e = t * t * (3.0 - 2.0 * t);
            out.push(Station {
                x,
                z,
                along,
                half_width: lerp(p1.half_width_m, p2.half_width_m, e),
                floor: lerp(p1.floor_m, p2.floor_m, e),
                left: lerp_wall(p1.left, p2.left, e),
                right: lerp_wall(p1.right, p2.right, e),
            });
        }
    }
    out
}

fn seg_dist(a: &Station, b: &Station, x: f32, z: f32) -> (f32, f32) {
    let dx = b.x - a.x;
    let dz = b.z - a.z;
    let len2 = (dx * dx + dz * dz).max(1.0e-6);
    let t = (((x - a.x) * dx + (z - a.z) * dz) / len2).clamp(0.0, 1.0);
    let px = a.x + dx * t - x;
    let pz = a.z + dz * t - z;
    (px * px + pz * pz, t)
}

/// Height of the channel edge where the apron starts.
fn edge_height(floor: f32) -> f32 {
    smax(floor + 4.0, 0.0, 30.0)
}

/// Glacial U: a concave foot flowing into a steep face and a rounded brow.
fn face(v: f32) -> f32 {
    let v = v.clamp(0.0, 1.0);
    let s = v * v * (3.0 - 2.0 * v);
    let s2 = s * s * (3.0 - 2.0 * s);
    let c = v * v * (2.0 - v);
    0.22 * v + 0.30 * s + 0.22 * s2 + 0.26 * c
}

/// Cross-section height above the channel edge at `d` metres outside the shoreline.
fn wall_profile(w: &TroughWall, d: f32) -> f32 {
    let u = (d / w.apron_m).clamp(0.0, 1.0);
    let apron = w.apron_rise_m * (u * 0.5 + u * u * 0.5);
    if d <= w.apron_m {
        return apron;
    }
    let e = d - w.apron_m;
    let total = (w.rim_m - w.apron_rise_m).max(1.0e-3);
    if w.shelf_m <= 0.0 {
        return apron + total * face(e / w.run_m);
    }
    let lower = (w.shelf_rise_m - w.apron_rise_m).clamp(0.0, total);
    let lower_run = (w.run_m * lower / total).max(1.0e-3);
    if e <= lower_run {
        return apron + lower * face(e / lower_run);
    }
    // The shelf itself tilts gently up toward the back wall.
    let tilt = (w.shelf_m * 0.15).min((total - lower) * 0.5);
    let on = e - lower_run;
    if on <= w.shelf_m {
        return apron + lower + tilt * on / w.shelf_m;
    }
    let upper_run = (w.run_m - lower_run).max(1.0e-3);
    apron + lower + tilt + (total - lower - tilt) * face((on - w.shelf_m) / upper_run)
}

/// Natural ground of an authored [`Trough`].
pub struct TroughLand {
    spec: Trough,
    water_y: f32,
    channels: Vec<Channel>,
    shape: Grid<f32>,
}

fn channel_shape(main: bool, r: f32, p: &Params, x: f32, z: f32, seed: u32) -> f32 {
    let w = arr_wall(p.wall);
    let edge = edge_height(p.floor);
    let d = r - p.half_width;
    if d < 0.0 {
        let depth = -d;
        let inside = (depth / p.half_width).clamp(0.0, 1.0);
        let drop = edge - p.floor;
        // Drowned walls plunge; dry floors dish gently.
        let wet = 1.0 - smoothstep(-40.0, -4.0, p.floor);
        let plunge = 1.0 - (1.0 - (depth / (p.half_width * 0.4).min(160.0)).min(1.0)).powi(3);
        let dish = 1.0 - (1.0 - inside) * (1.0 - inside);
        return edge - drop * lerp(dish, plunge, wet);
    }
    let span = w.span_m();
    let mut h = wall_profile(&w, d);
    let sky = trough_noise(x / 1400.0, z / 1400.0, seed + 23) * 0.26
        + trough_noise(x / 500.0, z / 500.0, seed + 29) * 0.09;
    h *= 1.0 + sky * smoothstep(span * 0.55, span, d);
    let beyond = (d - span).max(0.0);
    if main {
        let high = smoothstep(span * 0.85, span + 1100.0, d);
        h += beyond.min(3_000.0) * 0.05;
        if high > 0.0 {
            let wx = x + trough_noise(x / 1500.0, z / 1500.0, seed + 40) * 400.0;
            let wz = z + trough_noise(x / 1500.0 + 9.0, z / 1500.0, seed + 41) * 400.0;
            let massif = ridged(wx / 2400.0, wz / 2400.0, 5, seed + 42);
            let roll = fbm(x / 700.0, z / 700.0, 3, seed + 43);
            let scale = (w.rim_m / 500.0).clamp(0.4, 1.4);
            h += high * scale * ((massif - 0.3) * 520.0 + roll * 80.0);
        }
    } else {
        h += beyond * 0.4 + (beyond - 250.0).max(0.0) * 2.5;
    }
    edge + h
}

fn with_peak(p: &TroughPeak, base: f32, x: f32, z: f32, h: f32, seed: u32) -> f32 {
    let dx = x - p.x;
    let dz = z - p.z;
    let r2 = dx * dx + dz * dz;
    let limit = p.radius_m * 2.2;
    if r2 > limit * limit {
        return h;
    }
    let r = r2.sqrt() / p.radius_m;
    let wob = fbm(x / (p.radius_m * 0.8), z / (p.radius_m * 0.8), 3, seed + 50);
    let t = (r * (1.0 + wob * 0.45)).max(0.0);
    let fall = (p.top_m - base).max(1.0);
    let body = if p.top_m < 80.0 {
        // Ice-scoured skerry: a whaleback dome.
        p.top_m - fall * t * t
    } else {
        let ridge = ridged(x / (p.radius_m * 0.9), z / (p.radius_m * 0.9), 4, seed + 51);
        let cone = (1.0 - t).max(-1.0);
        let lift = if cone > 0.0 { cone.powf(1.5) } else { cone };
        base + fall * lift * (0.7 + ridge * 0.8)
            + (ridge - 0.4) * fall * 0.2 * (1.0 - smoothstep(0.3, 1.2, t))
    };
    let body = body - (fall * 2.0 + 200.0) * smoothstep(1.4, 2.2, r);
    smax(h, body, (fall * 0.2).max(3.0))
}

fn area_mask(areas: &[TroughArea], x: f32, z: f32, wobble: f32) -> f32 {
    let mut m = 0.0_f32;
    for a in areas {
        let d = (x - a.x).hypot(z - a.z) / a.radius_m + wobble;
        m = m.max(1.0 - smoothstep(0.6, 1.0, d));
    }
    m
}

/// Weight and surface height of a terrace over ground at `h`.
fn terrace_at(t: &TroughTerrace, x: f32, z: f32, h: f32) -> (f32, f32) {
    let reach = t.half_length_m.max(t.half_width_m) * 1.15 + t.blend_m * 1.6;
    let dx = x - t.x;
    let dz = z - t.z;
    if dx.abs() > reach || dz.abs() > reach {
        return (0.0, 0.0);
    }
    let (s, c) = t.heading_deg.to_radians().sin_cos();
    let a = dx * c + dz * s;
    let b = -dx * s + dz * c;
    let mut top = t.top_m + b * t.tilt;
    if t.fill_only {
        top = smax(h, top, 4.0);
    }
    // Superellipse: a rounded rectangle that holds its corners.
    let k = ((a / t.half_length_m).abs().powi(3) + (b / t.half_width_m).abs().powi(3)).cbrt();
    if k <= 1.0 {
        return (1.0, top);
    }
    let r = a.hypot(b);
    let mut outside = r - r / k;
    if t.tilt != 0.0 || t.fill_only {
        // Hillside ramps fade out along a ragged edge.
        let rag = fbm(x / 320.0, z / 320.0, 3, 77) * t.blend_m * 0.6;
        outside += rag * smoothstep(0.0, t.blend_m * 0.4, outside);
    }
    (1.0 - smoothstep(0.0, t.blend_m, outside), top)
}

impl TroughLand {
    /// Builds the landform for `spec` with its waterline at `water_y`.
    #[must_use]
    pub fn new(spec: &Trough, water_y: f32) -> Self {
        let mut min = [f32::MAX; 2];
        let mut max = [f32::MIN; 2];
        for s in spec.channels.iter().flat_map(|c| &c.stations) {
            min = [min[0].min(s.x), min[1].min(s.z)];
            max = [max[0].max(s.x), max[1].max(s.z)];
        }
        min = [min[0] - MACRO_PAD_M, min[1] - MACRO_PAD_M];
        max = [max[0] + MACRO_PAD_M, max[1] + MACRO_PAD_M];
        let channels: Vec<Channel> = spec
            .channels
            .iter()
            .enumerate()
            .map(|(i, c)| Channel::new(&c.stations, i == 0))
            .collect();
        let seed = spec.seed;
        let params: Vec<Grid<Params>> = channels
            .iter()
            .map(|ch| {
                let (lo, hi) = if ch.main {
                    (min, max)
                } else {
                    let mut lo = [f32::MAX; 2];
                    let mut hi = [f32::MIN; 2];
                    for s in &ch.stations {
                        lo = [lo[0].min(s.x - ch.reach), lo[1].min(s.z - ch.reach)];
                        hi = [hi[0].max(s.x + ch.reach), hi[1].max(s.z + ch.reach)];
                    }
                    (lo, hi)
                };
                Grid::build(lo, hi, PARAM_CELL_M, |x, z| ch.params(x, z))
            })
            .collect();
        let channel_at = |ci: usize, x: f32, z: f32, warp: f32| -> Option<(f32, f32)> {
            let (ch, g) = (&channels[ci], &params[ci]);
            if !ch.main {
                let ex = g.origin[0] + (g.nx - 1) as f32 * g.cell;
                let ez = g.origin[1] + (g.nz - 1) as f32 * g.cell;
                if x < g.origin[0] || z < g.origin[1] || x > ex || z > ez {
                    return None;
                }
            }
            let (r, _, _) = ch.nearest(x, z);
            if !ch.main && r > ch.reach {
                return None;
            }
            let p = sample_params(g, x, z);
            let r = r + warp * (p.half_width / 350.0).min(1.0);
            let span = arr_wall(p.wall).span_m();
            let inland = (r - p.half_width) / span;
            Some((channel_shape(ch.main, r, &p, x, z, seed), inland))
        };
        let warp_at = |x: f32, z: f32| fbm(x / 1100.0, z / 1100.0, 3, seed + 1) * 120.0;
        let bases: Vec<f32> = spec
            .peaks
            .iter()
            .map(|p| {
                let g = channel_at(0, p.x, p.z, 0.0).map_or(0.0, |c| c.0);
                g - (p.top_m - g).max(0.0) * 0.3
            })
            .collect();
        let shape = Grid::build(min, max, MACRO_CELL_M, |x, z| {
            let warp = warp_at(x, z);
            let (mut h, inland) = channel_at(0, x, z, warp).unwrap_or((0.0, 0.0));
            // Summits stand on the plateau and never spill into the channel.
            let keep = smoothstep(0.7, 1.6, inland);
            if keep > 0.0 {
                let mut top = h;
                for (p, &base) in spec.peaks.iter().zip(&bases) {
                    if p.top_m >= 80.0 {
                        top = with_peak(p, base, x, z, top, seed);
                    }
                }
                h = lerp(h, top, keep);
            }
            for ci in 1..channels.len() {
                if let Some((c, _)) = channel_at(ci, x, z, warp) {
                    h = smin(h, c, 70.0);
                }
            }
            h
        });
        Self {
            spec: spec.clone(),
            water_y,
            channels,
            shape,
        }
    }

    /// The authored description.
    #[must_use]
    pub fn spec(&self) -> &Trough {
        &self.spec
    }

    /// World height of the waterline.
    #[must_use]
    pub fn water_y(&self) -> f32 {
        self.water_y
    }

    /// Length of channel `index` along its centreline.
    #[must_use]
    pub fn channel_length(&self, index: usize) -> f32 {
        self.channels[index]
            .stations
            .last()
            .map_or(0.0, |s| s.along)
    }

    /// Centreline pose `along_m` metres down channel `index`.
    #[must_use]
    pub fn pose(&self, index: usize, along_m: f32) -> ChannelPose {
        let st = &self.channels[index].stations;
        let i = st
            .partition_point(|s| s.along <= along_m)
            .clamp(1, st.len() - 1)
            - 1;
        let (a, b) = (&st[i], &st[i + 1]);
        let len = (b.along - a.along).max(1.0e-3);
        let t = ((along_m - a.along) / len).clamp(0.0, 1.0);
        let tangent = |k: usize| {
            let p = &st[k.saturating_sub(3)];
            let q = &st[(k + 3).min(st.len() - 1)];
            let (tx, tz) = (q.x - p.x, q.z - p.z);
            let l = tx.hypot(tz).max(1.0e-3);
            (tx / l, tz / l)
        };
        let (ta, tb) = (tangent(i), tangent(i + 1));
        let (tx, tz) = (lerp(ta.0, tb.0, t), lerp(ta.1, tb.1, t));
        let l = tx.hypot(tz).max(1.0e-3);
        ChannelPose {
            x: lerp(a.x, b.x, t),
            z: lerp(a.z, b.z, t),
            tx: tx / l,
            tz: tz / l,
            half_width_m: lerp(a.half_width, b.half_width, t),
            floor_m: lerp(a.floor, b.floor, t),
            left: lerp_wall(a.left, b.left, t),
            right: lerp_wall(a.right, b.right, t),
        }
    }

    /// Frame of `(x, z)` relative to channel `index`.
    #[must_use]
    pub fn frame(&self, index: usize, x: f32, z: f32) -> ChannelFrame {
        let ch = &self.channels[index];
        let (r, i, t) = ch.nearest(x, z);
        let (a, b) = (&ch.stations[i], &ch.stations[i + 1]);
        let side = (x - a.x) * -(b.z - a.z) + (z - a.z) * (b.x - a.x);
        ChannelFrame {
            along_m: lerp(a.along, b.along, t),
            offset_m: if side >= 0.0 { r } else { -r },
            half_width_m: lerp(a.half_width, b.half_width, t),
            floor_m: lerp(a.floor, b.floor, t),
            wall: if side >= 0.0 {
                lerp_wall(a.right, b.right, t)
            } else {
                lerp_wall(a.left, b.left, t)
            },
        }
    }

    /// Smooth large-scale world height, without crags.
    #[must_use]
    pub fn shape(&self, x: f32, z: f32) -> f32 {
        let mut h = self.shape.linear(x, z);
        for t in &self.spec.terraces {
            let (w, top) = terrace_at(t, x, z, h);
            h = lerp(h, top, w);
        }
        self.water_y + h
    }

    /// Replaces terraces, meadows, and props without rebaking the channels.
    pub fn set_dressing(&mut self, spec: &Trough) {
        self.spec.terraces.clone_from(&spec.terraces);
        self.spec.meadows.clone_from(&spec.meadows);
        self.spec.props.clone_from(&spec.props);
    }

    /// Natural height above the water table.
    fn land(&self, x: f32, z: f32) -> f32 {
        let seed = self.spec.seed;
        let g = &self.shape;
        let base = g.linear(x, z);
        let e = 48.0;
        let gx = (g.linear(x + e, z) - g.linear(x - e, z)) / (2.0 * e);
        let gz = (g.linear(x, z + e) - g.linear(x, z - e)) / (2.0 * e);
        let slope = gx.hypot(gz);

        // Spurs and couloirs: push the wall in and out along its fall line.
        let steep = smoothstep(0.3, 1.0, slope) * smoothstep(-20.0, 30.0, base);
        let mut h;
        if steep > 0.0 {
            let (nx, nz) = (gx / slope, gz / slope);
            let big = trough_noise(x / 520.0, z / 520.0, seed + 5);
            let (wx, wz) = (x + big * 70.0, z - big * 50.0);
            let ribs = fall_line(wx, wz, nx, nz, 300.0, seed + 9);
            let fine = fall_line(wx, wz, nx, nz, 95.0, seed + 13);
            // Broad rounded buttresses split by narrow couloirs; some reaches stay polished.
            let cut =
                0.35 + 0.9 * smoothstep(-0.4, 0.4, trough_noise(x / 800.0, z / 800.0, seed + 7));
            let notch = (1.0 - (ribs.abs() * 2.2).min(1.0)).powi(2);
            let groove = (1.0 - (fine.abs() * 2.8).min(1.0)).powi(2);
            let scale = (1.3 / slope.max(0.6)).clamp(0.7, 1.4);
            let push = (big * 110.0 + ((notch - 0.3) * 75.0 + (groove - 0.3) * 18.0) * cut)
                * steep
                * scale;
            h = g.cubic(x + nx * push, z + nz * push);

            // Broken ledges.
            let mask = smoothstep(
                -0.1,
                0.4,
                trough_noise(x / 500.0 + h / 400.0, z / 500.0, seed + 17),
            );
            if mask > 0.0 {
                let step = 110.0;
                let tilt = trough_noise(x / 700.0, z / 700.0, seed + 19) * 160.0;
                let q = (h + tilt) / step;
                let fl = q.floor();
                let stepped = (fl + smoothstep(0.2, 0.95, q - fl)) * step - tilt;
                h = lerp(h, stepped, 0.5 * mask * steep);
            }
            let crag = ridged(x / 150.0, z / 150.0, 3, seed + 21);
            h += (crag - 0.4) * 18.0 * steep;
        } else {
            h = g.cubic(x, z);
        }

        for p in &self.spec.peaks {
            if p.top_m < 80.0 {
                h = with_peak(p, p.top_m - p.top_m.max(1.0) / 0.36, x, z, h, seed);
            }
        }

        // Hummocks on the gentler ground.
        let dry = smoothstep(-4.0, 8.0, h);
        if dry > 0.0 {
            let rough = fbm(x / 180.0, z / 180.0, 3, seed + 60);
            let fine = trough_noise(x / 26.0, z / 26.0, seed + 61);
            let amp = 1.5 + (h.max(0.0) * 0.06).min(16.0);
            h += dry * (rough * amp * 1.5 + fine * 0.8);
        }

        // Glaciers fill hollows with a smooth dome.
        if !self.spec.glaciers.is_empty() {
            let ice = self.glacier(x, z);
            if ice > 0.0 {
                h = lerp(h, base.max(h) + 40.0, ice * 0.8);
            }
        }

        for t in &self.spec.terraces {
            let (w, top) = terrace_at(t, x, z, h);
            if w > 0.0 && t.fill_only {
                let ripple = fbm(x / 90.0, z / 90.0, 2, seed + 64) * 1.2;
                h = lerp(h, top + ripple, w);
            } else if w > 0.0 {
                // Tilted ramps keep some of the hillside's texture.
                let keep = if t.tilt == 0.0 {
                    0.0
                } else {
                    fbm(x / 150.0, z / 150.0, 3, seed + 62) * 6.0
                        + (ridged(x / 220.0, z / 220.0, 3, seed + 63) - 0.4) * 70.0 * (1.0 - w)
                };
                h = lerp(h, top + keep, w);
            }
        }
        h
    }

    /// Natural world height at `(x, z)`.
    #[must_use]
    pub fn height(&self, x: f32, z: f32) -> f32 {
        self.water_y + self.land(x, z)
    }

    /// Glacier cover in `0..1`.
    #[must_use]
    pub fn glacier(&self, x: f32, z: f32) -> f32 {
        if self.spec.glaciers.is_empty() {
            return 0.0;
        }
        let wobble = fbm(x / 500.0, z / 500.0, 2, self.spec.seed + 70) * 0.35;
        area_mask(&self.spec.glaciers, x, z, wobble)
    }

    /// Meadow cover in `0..1`.
    #[must_use]
    pub fn meadow(&self, x: f32, z: f32) -> f32 {
        if self.spec.meadows.is_empty() {
            return 0.0;
        }
        let wobble = trough_noise(x / 60.0, z / 60.0, self.spec.seed + 71) * 0.2;
        area_mask(&self.spec.meadows, x, z, wobble)
    }

    /// Forest cover in `0..1` for ground at world height `y` with gradient `slope`.
    #[must_use]
    pub fn forest(&self, x: f32, z: f32, y: f32, slope: f32, tree_line_m: f32) -> f32 {
        let h = y - self.water_y;
        let seed = self.spec.seed;
        let patch = fbm(x / 260.0, z / 260.0, 3, seed + 80);
        let line = tree_line_m + patch * tree_line_m * 0.35;
        let alt = smoothstep(2.0, 9.0, h) * (1.0 - smoothstep(line * 0.7, line, h));
        let steep = 1.0 - smoothstep(0.85, 1.4, slope + patch * 0.25);
        let clumps = smoothstep(-0.42, -0.05, patch);
        alt * steep * clumps * (1.0 - self.meadow(x, z)) * (1.0 - self.glacier(x, z))
    }
}

#[cfg(test)]
#[path = "trough_tests.rs"]
mod tests;
