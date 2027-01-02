//! Road bed, bridge openings, tunnel spurs, and stream gullies cut into a [`TroughLand`].

use std::collections::HashMap;

use pp_course::{Course, CourseRiver, CrossingStyle, GalleryKind, RiverPoint};

use crate::Field;
use crate::relief::{ROAD_BED_CLEARANCE_M, smoothstep};
use crate::trough::{TroughLand, fbm, ridged, smax, smin, trough_noise};

const BED_M: f32 = 5.2;
const REACH_M: f32 = 110.0;
const BUCKET_M: f32 = 24.0;
const GRADE_CELL_M: f32 = 16.0;
const GRADE_SIGMA_M: f32 = 70.0;
const STREAM_STEP_M: f32 = 4.0;
const STREAM_BUCKET_M: f32 = 48.0;
const PAD_BLEND_M: f32 = 12.0;

#[derive(Clone, Copy)]
struct Bed {
    x: f32,
    y: f32,
    z: f32,
    /// Whether this sample joins the next one.
    link: bool,
}

struct Span {
    x: f32,
    z: f32,
    y: f32,
    dx: f32,
    dz: f32,
    half: f32,
    drop: f32,
    slope: f32,
    /// `+1` when the hillside rises to the right.
    uphill: f32,
}

struct Stream {
    pts: Vec<[f32; 3]>,
    half: f32,
    depth: f32,
    gully: f32,
}

/// A [`TroughLand`] with one course's road, bridges, tunnels, and streams worked in.
pub struct TroughGround {
    land: TroughLand,
    bed: Vec<Bed>,
    buckets: HashMap<(i32, i32), Vec<u32>>,
    grade_origin: [f32; 2],
    grade_n: [i32; 2],
    grade: Vec<f32>,
    bridges: Vec<Span>,
    tunnels: Vec<Span>,
    streams: Vec<Stream>,
    stream_buckets: HashMap<(i32, i32), Vec<(u16, u16)>>,
    rivers: Vec<CourseRiver>,
    clearings: HashMap<(i32, i32), Vec<[f32; 3]>>,
    /// Levelled ground under props: `[x, z, radius, height]`.
    pads: HashMap<(i32, i32), Vec<[f32; 4]>>,
    /// `64 m` cells within reach of the road bed.
    near_bed: HashMap<(i32, i32), ()>,
}

fn key(x: f32, z: f32, cell: f32) -> (i32, i32) {
    ((x / cell).floor() as i32, (z / cell).floor() as i32)
}

fn project(a: [f32; 2], b: [f32; 2], x: f32, z: f32) -> (f32, f32) {
    let dx = b[0] - a[0];
    let dz = b[1] - a[1];
    let len2 = dx * dx + dz * dz;
    let t = if len2 > 1.0e-8 {
        (((x - a[0]) * dx + (z - a[1]) * dz) / len2).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let px = a[0] + dx * t - x;
    let pz = a[1] + dz * t - z;
    (px * px + pz * pz, t)
}

fn span_of(course: &Course, start: f64, len: f64, drop: f32) -> Span {
    let a = course.position_at(start);
    let b = course.position_at(start + len);
    let (dx, dz) = (b[0] - a[0], b[2] - a[2]);
    let l = dx.hypot(dz).max(1.0e-3);
    Span {
        x: (a[0] + b[0]) * 0.5,
        z: (a[2] + b[2]) * 0.5,
        y: (a[1] + b[1]) * 0.5 + 0.08 - ROAD_BED_CLEARANCE_M,
        dx: dx / l,
        dz: dz / l,
        half: l * 0.5,
        drop,
        slope: (b[1] - a[1]) / l,
        uphill: 1.0,
    }
}

impl Span {
    fn local(&self, x: f32, z: f32) -> (f32, f32) {
        let (px, pz) = (x - self.x, z - self.z);
        (px * self.dx + pz * self.dz, pz * self.dx - px * self.dz)
    }
}

impl TroughGround {
    /// Works `course` into its trough. `None` when the course has no trough.
    #[must_use]
    pub fn new(course: &Course) -> Option<Self> {
        let spec = course.trough()?;
        let forward;
        let course = if course.is_reversed() {
            forward = course.reversed();
            &forward
        } else {
            course
        };
        let land = TroughLand::new(spec, course.water_table_y().unwrap_or(0.0));

        let mut gaps: Vec<(f64, f64)> = Vec::new();
        let mut bridges = Vec::new();
        for c in course.crossings() {
            let deck = match c.style {
                CrossingStyle::CoveredWood => 3.0,
                CrossingStyle::IronTruss => 4.0,
                _ => c.drop_m as f32,
            };
            let drop = (c.drop_m as f32).max(deck);
            bridges.push(span_of(course, c.start_m, c.length_m, drop));
            let inset = if c.length_m > 25.0 { 2.0 } else { 1.5 };
            gaps.push((c.start_m + inset, c.start_m + c.length_m - inset));
        }
        let mut tunnels = Vec::new();
        for g in course.galleries() {
            if g.kind == GalleryKind::RockTunnel {
                let mut t = span_of(course, g.start_m, g.length_m, 0.0);
                let side = |o: f32| land.shape(t.x - t.dz * o, t.z + t.dx * o);
                t.uphill = if side(80.0) >= side(-80.0) { 1.0 } else { -1.0 };
                tunnels.push(t);
                gaps.push((g.start_m + 3.0, g.start_m + g.length_m - 3.0));
            }
        }

        let length = course.length_m();
        let n = (length / 3.0).ceil() as usize;
        let mut marks: Vec<f64> = (0..=n).map(|i| length * i as f64 / n as f64).collect();
        for &(a, b) in &gaps {
            marks.push(a);
            marks.push(b);
        }
        marks.sort_by(f64::total_cmp);
        marks.dedup_by(|a, b| (*a - *b).abs() < 0.05);
        let inside = |s: f64| gaps.iter().any(|&(a, b)| s > a && s < b);
        let mut bed: Vec<Bed> = Vec::new();
        for (i, &s) in marks.iter().enumerate() {
            if inside(s) {
                continue;
            }
            let p = course.position_at(s);
            let link = marks.get(i + 1).is_some_and(|&t| !inside((s + t) * 0.5));
            bed.push(Bed {
                x: p[0],
                y: p[1] + 0.08 - ROAD_BED_CLEARANCE_M,
                z: p[2],
                link,
            });
        }
        let mut buckets: HashMap<(i32, i32), Vec<u32>> = HashMap::new();
        for (i, b) in bed.iter().enumerate() {
            buckets
                .entry(key(b.x, b.z, BUCKET_M))
                .or_default()
                .push(i as u32);
        }

        let mut clearings: HashMap<(i32, i32), Vec<[f32; 3]>> = HashMap::new();
        for p in &spec.props {
            if p.clear_m <= 0.0 {
                continue;
            }
            let (x0, z0) = key(p.x - p.clear_m, p.z - p.clear_m, 64.0);
            let (x1, z1) = key(p.x + p.clear_m, p.z + p.clear_m, 64.0);
            for kz in z0..=z1 {
                for kx in x0..=x1 {
                    clearings
                        .entry((kx, kz))
                        .or_default()
                        .push([p.x, p.z, p.clear_m]);
                }
            }
        }

        let mut near_bed = HashMap::new();
        for b in &bed {
            let (x0, z0) = key(b.x - REACH_M - 8.0, b.z - REACH_M - 8.0, 64.0);
            let (x1, z1) = key(b.x + REACH_M + 8.0, b.z + REACH_M + 8.0, 64.0);
            for kz in z0..=z1 {
                for kx in x0..=x1 {
                    near_bed.insert((kx, kz), ());
                }
            }
        }

        let mut ground = Self {
            near_bed,
            land,
            bed,
            buckets,
            grade_origin: [0.0; 2],
            grade_n: [0; 2],
            grade: Vec::new(),
            bridges,
            tunnels,
            streams: Vec::new(),
            stream_buckets: HashMap::new(),
            rivers: Vec::new(),
            clearings,
            pads: HashMap::new(),
        };
        ground.bake_grade();
        ground.carve_streams(course.rivers());
        let pads: Vec<[f32; 4]> = spec
            .props
            .iter()
            .filter(|p| p.pad_m > 0.0)
            .map(|p| {
                let y = p.y.map_or_else(
                    || ground.height(p.x, p.z, 0.0),
                    |y| ground.land.water_y() + y,
                );
                [p.x, p.z, p.pad_m, y]
            })
            .collect();
        for pad in pads {
            let reach = pad[2] + PAD_BLEND_M;
            let (x0, z0) = key(pad[0] - reach, pad[1] - reach, 64.0);
            let (x1, z1) = key(pad[0] + reach, pad[1] + reach, 64.0);
            for kz in z0..=z1 {
                for kx in x0..=x1 {
                    ground.pads.entry((kx, kz)).or_default().push(pad);
                }
            }
        }
        Some(ground)
    }

    /// The natural landform.
    #[must_use]
    pub fn land(&self) -> &TroughLand {
        &self.land
    }

    /// Streams with their water surface resolved onto the ground.
    #[must_use]
    pub fn streams(&self) -> &[CourseRiver] {
        &self.rivers
    }

    /// Whether `(x, z)` lies in a prop's clearing.
    #[must_use]
    pub fn cleared(&self, x: f32, z: f32) -> bool {
        self.clearings.get(&key(x, z, 64.0)).is_some_and(|list| {
            list.iter()
                .any(|c| (c[0] - x).powi(2) + (c[1] - z).powi(2) < c[2] * c[2])
        })
    }

    /// Spreads the mismatch between road and land into a broad, soft correction.
    fn bake_grade(&mut self) {
        let mut min = [f32::MAX; 2];
        let mut max = [f32::MIN; 2];
        for b in &self.bed {
            min = [min[0].min(b.x), min[1].min(b.z)];
            max = [max[0].max(b.x), max[1].max(b.z)];
        }
        let reach = GRADE_SIGMA_M * 2.6;
        let origin = [min[0] - reach, min[1] - reach];
        let nx = ((max[0] + reach - origin[0]) / GRADE_CELL_M).ceil() as i32 + 1;
        let nz = ((max[1] + reach - origin[1]) / GRADE_CELL_M).ceil() as i32 + 1;
        self.grade = vec![0.0; (nx * nz) as usize];
        self.grade_origin = origin;
        self.grade_n = [nx, nz];
        self.spread_grade(GRADE_SIGMA_M, 1.15, 120.0);
        // A tighter pass takes up what the broad one left behind.
        self.spread_grade(32.0, 1.3, 40.0);
    }

    fn spread_grade(&mut self, sigma: f32, slack: f32, limit: f32) {
        let origin = self.grade_origin;
        let [nx, nz] = self.grade_n;
        let reach = sigma * 2.6;
        let mut sum = vec![0.0_f32; (nx * nz) as usize];
        let mut wsum = vec![0.0_f32; (nx * nz) as usize];
        let cells = (reach / GRADE_CELL_M).ceil() as i32;
        let stride = 4;
        for b in self.bed.iter().step_by(stride) {
            let delta = (b.y - self.graded(b.x, b.z)).clamp(-limit, limit);
            let cx = ((b.x - origin[0]) / GRADE_CELL_M).round() as i32;
            let cz = ((b.z - origin[1]) / GRADE_CELL_M).round() as i32;
            for iz in (cz - cells).max(0)..=(cz + cells).min(nz - 1) {
                for ix in (cx - cells).max(0)..=(cx + cells).min(nx - 1) {
                    let dx = origin[0] + ix as f32 * GRADE_CELL_M - b.x;
                    let dz = origin[1] + iz as f32 * GRADE_CELL_M - b.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 > reach * reach {
                        continue;
                    }
                    let w = (-d2 / (2.0 * sigma * sigma)).exp()
                        * (1.0 - smoothstep(reach * 0.7, reach, d2.sqrt()));
                    let i = (iz * nx + ix) as usize;
                    sum[i] += w * delta;
                    wsum[i] += w;
                }
            }
        }
        // Weight a lone straight road gathers at its own centreline.
        let full = sigma * 2.5066 / (3.0 * stride as f32);
        for ((g, s), w) in self.grade.iter_mut().zip(&sum).zip(&wsum) {
            *g += s / w.max(full * slack);
        }
    }

    fn grade_at(&self, x: f32, z: f32) -> f32 {
        let fx = (x - self.grade_origin[0]) / GRADE_CELL_M;
        let fz = (z - self.grade_origin[1]) / GRADE_CELL_M;
        let [nx, nz] = self.grade_n;
        if fx < 0.0 || fz < 0.0 || fx >= (nx - 1) as f32 || fz >= (nz - 1) as f32 {
            return 0.0;
        }
        let (ix, iz) = (fx as i32, fz as i32);
        let (tx, tz) = (fx - ix as f32, fz - iz as f32);
        let i = (iz * nx + ix) as usize;
        let g = &self.grade;
        let a = g[i] + (g[i + 1] - g[i]) * tx;
        let j = i + nx as usize;
        let b = g[j] + (g[j + 1] - g[j]) * tx;
        a + (b - a) * tz
    }

    /// Land bent toward the road, before the hard cut and fill.
    fn graded(&self, x: f32, z: f32) -> f32 {
        let h = self.land.height(x, z);
        let g = self.grade_at(x, z);
        if g == 0.0 {
            return h;
        }
        let above = h - self.land.water_y();
        // Lifting the shore must not silt up the fjord.
        let keep = if g > 0.0 {
            smoothstep(-14.0, 2.0, above)
        } else {
            1.0
        };
        let mut out = h + g * keep;
        if g < 0.0 && above > 1.5 {
            out = smax(out, self.land.water_y() + 1.5, 2.0).min(h);
        }
        out
    }

    fn visit_bed(&self, x: f32, z: f32, reach: f32, mut f: impl FnMut(f32, f32)) {
        if reach <= REACH_M && !self.near_bed.contains_key(&key(x, z, 64.0)) {
            return;
        }
        let (x0, z0) = key(x - reach - 4.0, z - reach - 4.0, BUCKET_M);
        let (x1, z1) = key(x + reach + 4.0, z + reach + 4.0, BUCKET_M);
        let r2 = reach * reach;
        for kz in z0..=z1 {
            for kx in x0..=x1 {
                let Some(list) = self.buckets.get(&(kx, kz)) else {
                    continue;
                };
                for &i in list {
                    let a = self.bed[i as usize];
                    let b = if a.link { self.bed[i as usize + 1] } else { a };
                    let (d2, t) = project([a.x, a.z], [b.x, b.z], x, z);
                    if d2 < r2 {
                        f(d2.sqrt(), a.y + (b.y - a.y) * t);
                    }
                }
            }
        }
    }

    /// Whether `(x, z)` lies under a bridge deck or inside a tunnel, padded by `pad`.
    #[must_use]
    pub fn in_structure(&self, x: f32, z: f32, pad: f32) -> bool {
        self.bridges.iter().chain(&self.tunnels).any(|s| {
            let (along, across) = s.local(x, z);
            along.abs() < s.half + pad && across.abs() < BED_M + pad
        })
    }

    /// Whether ground near `(x, z)` is shaped sharply enough to need a fine mesh.
    #[must_use]
    pub fn needs_detail(&self, x: f32, z: f32, pad: f32) -> bool {
        self.bridges.iter().any(|s| {
            let (along, across) = s.local(x, z);
            let run = if s.drop > 10.0 { 90.0 } else { 14.0 + s.drop };
            along.abs() < s.half + pad + 4.0 && across.abs() < run + pad
        }) || self.tunnels.iter().any(|s| {
            let (along, across) = s.local(x, z);
            (along.abs() - s.half).abs() < 24.0 + pad && across.abs() < 30.0 + pad
        }) || self.stream_edge(x, z).is_some_and(|e| e < pad + 4.0)
    }

    /// Distance to the nearest road bed within `reach`.
    #[must_use]
    pub fn road_distance(&self, x: f32, z: f32, reach: f32) -> f32 {
        let mut best = reach;
        self.visit_bed(x, z, reach, |d, _| best = best.min(d));
        best
    }

    /// A rock nose thrown out from the hillside over each tunnel.
    fn with_spurs(&self, x: f32, z: f32, mut h: f32) -> f32 {
        for t in &self.tunnels {
            let (along, across) = t.local(x, z);
            let inner = t.half - along.abs();
            let up = across * t.uphill;
            if inner < -110.0 || !(-90.0..260.0).contains(&up) {
                continue;
            }
            let road = t.y + along * t.slope;
            let n = fbm(x / 45.0, z / 45.0, 3, 911);
            let crag = ridged(x / 38.0, z / 38.0, 3, 912) - 0.4;
            let away = smoothstep(7.0, 22.0, across.abs());
            // The nose widens into the hill and narrows toward the water.
            let spread = up.max(0.0) * 0.35 - (-up - 8.0).max(0.0) * 0.8;
            let face = inner + spread.min(25.0) + n * 14.0 * away - 1.0;
            let crest = 22.0 + up.max(0.0) * 0.75 - (-up - 8.0).max(0.0) * 1.9;
            let crest = crest + n * 10.0 + crag * 14.0 * away.max(0.4);
            let wall = -6.0 + face * (2.2 + n) + crag * 10.0 * away;
            let mut spur = smin(crest, wall, 8.0);
            spur -= 200.0 * smoothstep(160.0, 250.0, up) + 200.0 * smoothstep(60.0, 88.0, -up);
            spur -= 200.0 * smoothstep(25.0, 58.0, -inner);
            if inner > -60.0 {
                h = smax(h, road + spur, 5.0);
            }
            // Bank the uphill side of each approach so the road hugs the hill.
            let lead = 1.0 - smoothstep(30.0, 105.0, -inner);
            if lead > 0.0 && up > 0.0 && inner < 20.0 {
                let bank = road - 0.5 + (up - 8.0).max(0.0) * 0.5 + (n * 5.0 + crag * 4.0) * away;
                let bank = bank - 60.0 * (1.0 - lead) - 80.0 * smoothstep(100.0, 200.0, up);
                h = smax(h, bank, 6.0);
            }
        }
        h
    }

    /// Ceiling for the shared portal dome, so it cannot stand as a plateau
    /// over ground that falls away beside the tunnel.
    fn mound_limit(&self, x: f32, z: f32) -> f32 {
        let mut limit = f32::MIN;
        for t in &self.tunnels {
            let (along, across) = t.local(x, z);
            let inner = t.half - along.abs();
            let road = t.y + along * t.slope;
            let out = (across.abs() - 11.0).max(0.0) + (-inner - 2.0).max(0.0);
            limit = limit.max(road + 24.0 - out * 1.6);
        }
        limit
    }

    /// `0..1` cover of a tunnel spur over this point; the bed cut fades out under it.
    fn buried(&self, x: f32, z: f32) -> f32 {
        let mut w = 0.0_f32;
        for t in &self.tunnels {
            let (along, across) = t.local(x, z);
            let inner = t.half - along.abs();
            if inner > 0.0 && across.abs() < 240.0 {
                let reach = if across * t.uphill > 0.0 { 200.0 } else { 60.0 };
                w = w.max(
                    smoothstep(3.0, 10.0, inner)
                        * (1.0 - smoothstep(reach, reach + 40.0, across.abs())),
                );
            }
        }
        w
    }

    fn with_bed(&self, x: f32, z: f32, h: f32, bank: f32) -> f32 {
        let out = self.bed_envelope(x, z, h, bank);
        if out >= h || self.tunnels.is_empty() {
            return out;
        }
        out + (h - out) * self.buried(x, z)
    }

    fn bed_envelope(&self, x: f32, z: f32, h: f32, bank: f32) -> f32 {
        let mut near = (f32::MAX, 0.0_f32);
        let mut ceil = f32::MAX;
        let mut floor = f32::MIN;
        let mut rough: Option<(f32, f32, f32)> = None;
        self.visit_bed(x, z, REACH_M, |d, y| {
            if d < near.0 {
                near = (d, y);
            }
            let e = (d - BED_M).max(0.0);
            let (cut, fill, jag) = *rough.get_or_insert_with(|| {
                let n = fbm(x / 70.0, z / 70.0, 2, 501);
                let m = trough_noise(x / 11.0, z / 11.0, 502);
                let jag = ridged(x / 16.0, z / 16.0, 2, 503) - 0.4;
                (1.9 + n * 1.3 + m * 0.5, 0.8 + n * 0.3 + m * 0.12, jag)
            });
            // A shallow ditch, then a blasted rock face that steepens with distance.
            let far = (e - 45.0).max(0.0);
            let c = y + (e * cut + jag * e.min(6.0) * 0.9).max(0.0) + far * far * 0.06;
            let f = y - e * fill - far * far * 0.05;
            ceil = ceil.min(c);
            floor = floor.max(f);
        });
        if near.0 == f32::MAX {
            return h;
        }
        let (d, y) = near;
        let y = y + bank;
        if d <= BED_M {
            return y;
        }
        if floor > ceil {
            // Two legs too close for both batters: share the slope between them.
            let mid = (floor + ceil) * 0.5;
            let k = smoothstep(BED_M, BED_M + 8.0, d);
            y + (mid - y) * k
        } else {
            let k = ((d - BED_M) * 0.2).clamp(0.05, 2.5);
            smax(smin(h, ceil, k), floor, k).clamp(floor, ceil)
        }
    }

    fn with_openings(&self, x: f32, z: f32, mut h: f32) -> f32 {
        for b in &self.bridges {
            let (along, across) = b.local(x, z);
            let deep = b.drop > 10.0;
            let run = if deep { 150.0 } else { 14.0 + b.drop * 3.0 };
            let wide = b.half + if deep { 60.0 } else { 20.0 };
            if along.abs() > wide || across.abs() > run + 6.0 {
                continue;
            }
            let deck = b.y + along * b.slope;
            let inset = if b.half > 12.5 { 2.5 } else { 1.6 };
            let side = smoothstep(5.0, 5.0 + run, across.abs());
            let open = b.half - inset - along.abs();
            let bottom = deck - b.drop - 0.2;
            let cut = if deep {
                // A gorge that widens and wanders away from the deck.
                let loose = smoothstep(6.0, 50.0, across.abs());
                let n = fbm(x / 40.0, z / 40.0, 2, 921);
                let jag = ridged(x / 22.0, z / 22.0, 2, 922) - 0.4;
                let open = open + loose * (14.0 + n * 30.0);
                let floor = bottom - loose * 4.0;
                smax(floor, deck - open * 1.7 + jag * 8.0 * loose, 6.0).max(floor)
            } else {
                bottom.max(deck - open * 1.1)
            };
            // Hold the opening under the deck and let it run out to either side.
            let target = cut + side * (b.drop + 10.0) * 1.5;
            h = if deep {
                smin(h, target, 4.0).min(h)
            } else {
                h.min(target)
            };
            // Footings: ground under the deck never falls below the piers.
            let hold = 1.0 - smoothstep(4.0, 10.0 + b.drop, across.abs());
            let hold = hold * (1.0 - smoothstep(b.half, b.half + 8.0, along.abs()));
            if hold > 0.0 && h < bottom {
                h += (bottom - h) * hold;
            }
        }
        h
    }

    /// Fades a stream's gully out where it passes under a bridge.
    fn gully_room(&self, x: f32, z: f32) -> f32 {
        let mut room = 1.0_f32;
        for b in &self.bridges {
            let (along, across) = b.local(x, z);
            if along.abs() < b.half + 30.0 {
                let (a, c) = if b.drop > 10.0 {
                    (20.0, 120.0)
                } else {
                    (8.0, 50.0)
                };
                room = room.min(smoothstep(a, c, across.abs()));
            }
        }
        room
    }

    fn carve_streams(&mut self, rivers: &[CourseRiver]) {
        let water = self.land.water_y();
        for (si, river) in rivers.iter().enumerate() {
            let mut pts: Vec<[f32; 3]> = Vec::new();
            for w in river.points.windows(2) {
                let len = (w[1].x - w[0].x).hypot(w[1].z - w[0].z);
                let n = ((len / STREAM_STEP_M).ceil() as usize).max(1);
                for i in 0..n {
                    let t = i as f32 / n as f32;
                    pts.push([
                        w[0].x + (w[1].x - w[0].x) * t,
                        w[0].water_y + (w[1].water_y - w[0].water_y) * t,
                        w[0].z + (w[1].z - w[0].z) * t,
                    ]);
                }
            }
            let last = river.points[river.points.len() - 1];
            pts.push([last.x, last.water_y, last.z]);
            let half = river.width_m * 0.5;
            let gully = if river.valley_width_m > 0.0 {
                river.valley_width_m
            } else {
                10.0 + half * 2.0
            };
            let mut stream = Stream {
                pts,
                half,
                depth: river.depth_m,
                gully,
            };
            let n = stream.pts.len();
            let mut ys = Vec::with_capacity(n);
            for i in 0..n {
                let a = stream.pts[i.saturating_sub(1)];
                let b = stream.pts[(i + 1).min(n - 1)];
                let (dx, dz) = (b[0] - a[0], b[2] - a[2]);
                let l = dx.hypot(dz).max(1.0e-3);
                let p = stream.pts[i];
                let mut g = f32::MAX;
                let fade =
                    smoothstep(0.0, 40.0, i as f32 * STREAM_STEP_M) * self.gully_room(p[0], p[2]);
                for o in [-1.0, 0.0, 1.0] {
                    let (sx, sz) = (p[0] - dz / l * half * o, p[2] + dx / l * half * o);
                    let base = self.with_spurs(sx, sz, self.graded(sx, sz));
                    let base = self.with_bed(sx, sz, base, 0.0);
                    let base = self.with_openings(sx, sz, base);
                    g = g.min(base - stream.gully_cut(half * o.abs(), fade));
                }
                ys.push(g - 0.25);
            }
            for _ in 0..3 {
                let prev = ys.clone();
                for i in 1..n.saturating_sub(1) {
                    ys[i] = ((prev[i - 1] + prev[i] * 2.0 + prev[i + 1]) * 0.25).min(prev[i] + 0.3);
                }
            }
            let mut ceiling = f32::MAX;
            for (p, y) in stream.pts.iter_mut().zip(&ys) {
                p[1] = y.min(p[1]).min(ceiling).max(water - 0.4);
                ceiling = p[1];
            }
            let reach = half + gully;
            for i in 0..n - 1 {
                let (a, b) = (stream.pts[i], stream.pts[i + 1]);
                let (x0, z0) = key(
                    a[0].min(b[0]) - reach,
                    a[2].min(b[2]) - reach,
                    STREAM_BUCKET_M,
                );
                let (x1, z1) = key(
                    a[0].max(b[0]) + reach,
                    a[2].max(b[2]) + reach,
                    STREAM_BUCKET_M,
                );
                for kz in z0..=z1 {
                    for kx in x0..=x1 {
                        self.stream_buckets
                            .entry((kx, kz))
                            .or_default()
                            .push((si as u16, i as u16));
                    }
                }
            }
            self.rivers.push(CourseRiver {
                id: river.id.clone(),
                width_m: river.width_m,
                depth_m: river.depth_m,
                valley_width_m: river.valley_width_m,
                points: stream
                    .pts
                    .iter()
                    .map(|p| RiverPoint {
                        x: p[0],
                        z: p[2],
                        water_y: p[1],
                    })
                    .collect(),
            });
            self.streams.push(stream);
        }
    }

    /// Nearest stream segment per stream: `(stream, distance, water_y, end fade)`.
    fn visit_streams(&self, x: f32, z: f32, mut f: impl FnMut(&Stream, f32, f32, f32)) {
        let Some(list) = self.stream_buckets.get(&key(x, z, STREAM_BUCKET_M)) else {
            return;
        };
        let mut cur = u16::MAX;
        let mut best = (f32::MAX, 0.0_f32, 0.0_f32);
        for &(si, i) in list {
            if si != cur {
                if cur != u16::MAX {
                    f(&self.streams[cur as usize], best.0.sqrt(), best.1, best.2);
                }
                cur = si;
                best = (f32::MAX, 0.0, 0.0);
            }
            let s = &self.streams[si as usize];
            let i = i as usize;
            let (a, b) = (s.pts[i], s.pts[i + 1]);
            let (d2, t) = project([a[0], a[2]], [b[0], b[2]], x, z);
            if d2 < best.0 {
                let from_head = (i as f32 + t) * STREAM_STEP_M;
                best = (
                    d2,
                    a[1] + (b[1] - a[1]) * t,
                    smoothstep(0.0, 40.0, from_head),
                );
            }
        }
        if cur != u16::MAX {
            f(&self.streams[cur as usize], best.0.sqrt(), best.1, best.2);
        }
    }

    /// Signed distance to the nearest stream edge, when one is near.
    #[must_use]
    pub fn stream_edge(&self, x: f32, z: f32) -> Option<f32> {
        let mut best: Option<f32> = None;
        self.visit_streams(x, z, |s, d, _, _| {
            let e = d - s.half;
            best = Some(best.map_or(e, |b| b.min(e)));
        });
        best
    }

    /// Finished ground height. `bank` shifts the bed for road camber.
    #[must_use]
    pub fn height(&self, x: f32, z: f32, bank: f32) -> f32 {
        let base = self.with_spurs(x, z, self.graded(x, z));
        let mut h = self.with_bed(x, z, base, bank);
        h = self.with_openings(x, z, h);
        let mut held = 0.0_f32;
        if let Some(list) = self.pads.get(&key(x, z, 64.0)) {
            let (mut sum, mut weight, mut most) = (0.0, 0.0, 0.0_f32);
            for p in list {
                let d = (p[0] - x).hypot(p[1] - z);
                let w = 1.0 - smoothstep(p[2], p[2] + PAD_BLEND_M, d);
                let k = w * w * w + 1.0e-4 * w;
                sum += p[3] * k;
                weight += k;
                most = most.max(w);
            }
            if weight > 0.0 {
                let keep = smoothstep(BED_M, BED_M + 6.0, self.road_distance(x, z, 14.0));
                held = most * keep;
                h += (sum / weight - h) * held;
            }
        }
        let mut guard: Option<f32> = None;
        self.visit_streams(x, z, |s, d, y, fade| {
            if d > s.half + s.gully {
                return;
            }
            let keep = *guard.get_or_insert_with(|| {
                smoothstep(BED_M - 0.6, BED_M + 2.5, self.road_distance(x, z, 12.0))
            });
            if keep <= 0.0 {
                return;
            }
            let e = (d - s.half).max(0.0);
            // A levelled pad on the bank holds back the gully.
            let hold = held * smoothstep(0.0, 2.0, e);
            let cut = h - s.gully_cut(d, fade * self.gully_room(x, z) * (1.0 - hold));
            let channel = if d < s.half {
                let u = d / s.half;
                y - s.depth * (1.0 - u * u) - 0.1
            } else {
                y - 0.1 + e * 0.9 + (e - s.gully * 0.5).max(0.0).powi(2) * 0.5
            };
            let carved = smin(cut, channel, 1.5);
            h += (carved.min(h) - h) * keep;
        });
        h
    }
}

impl Stream {
    fn gully_cut(&self, d: f32, fade: f32) -> f32 {
        let t = 1.0 - smoothstep(self.half * 0.5, self.half + self.gully, d);
        t * (1.0 + self.gully * 0.28) * fade
    }
}

impl Field {
    /// Replaces procedural relief with the course's authored trough, if it has one.
    pub fn set_trough(&mut self, course: &Course) {
        if let Some(ground) = TroughGround::new(course) {
            self.trough = Some(std::sync::Arc::new(ground));
        }
    }

    /// The authored trough ground, when the course carries one.
    #[must_use]
    pub fn trough(&self) -> Option<&TroughGround> {
        self.trough.as_deref()
    }

    pub(crate) fn trough_height(&self, ground: &TroughGround, x: f32, z: f32) -> f32 {
        let bank = if self.road(x, z).0 < 14.0 {
            self.roads.bank_height_offset(x, z)
        } else {
            0.0
        };
        let h = self.with_pads(x, z, ground.height(x, z, bank));
        let mound = self.with_gallery_mounds(x, z, h);
        let h = if mound > h {
            mound.min(ground.mound_limit(x, z)).max(h)
        } else {
            h
        };
        self.with_portal_collar_cap(x, z, h)
    }
}
