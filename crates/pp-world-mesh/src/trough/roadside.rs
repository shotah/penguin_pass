//! Nordic roadside furniture baked along a trough road: steel guardrails,
//! granite guard stones, roundpole fences, dry-stone walls, and quay edges.
//!
//! Each zone's `furniture` picks the style; the ground picks the side.

use std::collections::BTreeMap;

use pp_course::{Course, CrowdDensity, RoadFurniture};
use pp_ground::{TroughGround, trough_hash};
use pp_world::Field;

use super::drawn_y;
use super::solid::{Solid, V3, at, hex, mix, shade, up};
use crate::geom::{vec3_normalize, vec3_sub};
use crate::types::MeshData;

const STEP_M: f64 = 2.0;
const CHUNK_M: f64 = 256.0;
const RAIL_M: f32 = 4.0;
const FENCE_M: f32 = 6.6;
/// Outer edge of the quay apron.
const QUAY_M: f32 = 11.0;

struct Site<'a> {
    course: &'a Course,
    field: &'a Field,
    ground: &'a TroughGround,
}

#[derive(Clone, Copy)]
struct Frame {
    o: V3,
    fwd: V3,
    right: V3,
}

impl Frame {
    fn side(&self, off: f32) -> V3 {
        at(self.o, self.right, off)
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Style {
    Rail,
    Timber,
    Stones,
    Parapet,
    DryWall,
    Fence,
    Quay,
    Poles,
}

impl Style {
    fn of(f: RoadFurniture) -> Option<Self> {
        Some(match f {
            RoadFurniture::Guardrail => Self::Rail,
            RoadFurniture::TimberRail => Self::Timber,
            RoadFurniture::PassBollards => Self::Stones,
            RoadFurniture::Parapet => Self::Parapet,
            RoadFurniture::StoneWall | RoadFurniture::SnowFence => Self::DryWall,
            RoadFurniture::WoodFence => Self::Fence,
            RoadFurniture::QuayWall => Self::Quay,
            RoadFurniture::SnowPoles => Self::Poles,
            RoadFurniture::None | RoadFurniture::TownLamps | RoadFurniture::PavedStreet => {
                return None;
            }
        })
    }

    fn offset(self) -> f32 {
        match self {
            Self::DryWall | Self::Fence => FENCE_M,
            Self::Quay => QUAY_M,
            Self::Poles => 3.7,
            _ => RAIL_M,
        }
    }

    /// Barriers guard the drop; fences bound the land above.
    fn guards_drop(self) -> bool {
        !matches!(self, Self::DryWall | Self::Fence)
    }
}

fn rnd(i: usize, k: u32) -> f32 {
    trough_hash(i as i32, 17, 900 + k)
}

impl Site<'_> {
    fn frame(&self, s: f64) -> Frame {
        let o = self.course.position_at(s);
        let t = self.course.tangent_at(s);
        let fwd = vec3_normalize([t[0], 0.0, t[2]], [0.0, 0.0, 1.0]);
        Frame {
            o: up(o, 0.08),
            fwd,
            right: [-fwd[2], 0.0, fwd[0]],
        }
    }

    fn seat(&self, p: V3) -> V3 {
        [p[0], drawn_y(self.field, self.ground, p[0], p[2]), p[2]]
    }

    fn h(&self, p: V3) -> f32 {
        self.field.height(p[0], p[2])
    }
}

/// Roadside furniture in chunks along the road.
pub(super) fn build(course: &Course, field: &Field, ground: &TroughGround) -> Vec<MeshData> {
    let forward;
    let course = if course.is_reversed() {
        forward = course.reversed();
        &forward
    } else {
        course
    };
    let site = Site {
        course,
        field,
        ground,
    };
    let length = course.length_m();
    let n = (length / STEP_M) as usize;
    let step = length / n as f64;

    let mut blocked: Vec<(f64, f64)> = Vec::new();
    blocked.extend(
        course
            .crossings()
            .iter()
            .map(|c| (c.start_m - 5.0, c.start_m + c.length_m + 5.0)),
    );
    blocked.extend(
        course
            .galleries()
            .iter()
            .map(|g| (g.start_m - 14.0, g.start_m + g.length_m + 14.0)),
    );
    let clear = |s: f64| !blocked.iter().any(|&(a, b)| s > a && s < b);
    // Signs stand on the quay footway but need a gap in fences and rails.
    let signed = |s: f64| {
        course
            .signs()
            .iter()
            .any(|g| (g.distance_m - s).abs() < 8.0)
    };
    let free = |s: f64| s > 30.0 && s < length - 30.0 && clear(s) && !signed(s);

    let frames: Vec<Frame> = (0..n).map(|i| site.frame(i as f64 * step)).collect();
    // Cross fall, positive when the ground drops to the right.
    let raw: Vec<f32> = frames
        .iter()
        .map(|f| site.h(f.side(-14.0)) - site.h(f.side(14.0)))
        .collect();
    let fall: Vec<f32> = (0..n)
        .map(|i| (0..25).map(|k| raw[(i + n + k - 12) % n]).sum::<f32>() / 25.0)
        .collect();

    let mut plan: Vec<Option<(Style, f32)>> = vec![None; n];
    let mut crowded = vec![false; n];
    for i in 0..n {
        let s = i as f64 * step;
        let Some(zone) = course.zone_at(s) else {
            continue;
        };
        crowded[i] = zone.crowds == CrowdDensity::High;
        let Some(style) = Style::of(zone.furniture) else {
            continue;
        };
        let gap = if style == Style::Quay { 0.0 } else { 12.0 };
        let open = if style == Style::Quay {
            clear(s)
        } else {
            free(s)
        };
        if !open || s < zone.start_m + gap || s > zone.end_m - gap {
            continue;
        }
        let down = if style == Style::Quay {
            // The quay faces whichever side holds water.
            if site.h(frames[i].side(30.0)) < site.h(frames[i].side(-30.0)) {
                1.0
            } else {
                -1.0
            }
        } else if fall[i] >= 0.0 {
            1.0
        } else {
            -1.0
        };
        if style == Style::Quay
            && site.h(frames[i].side(down * 30.0)) > ground.land().water_y() - 1.0
        {
            continue;
        }
        let side = if style.guards_drop() { down } else { -down };
        let p = frames[i].side(side * style.offset());
        if ground.cleared(p[0], p[2]) {
            continue;
        }
        if !style.guards_drop() {
            let y = site.h(p);
            let outer = site.h(frames[i].side(side * (FENCE_M + 3.0)));
            let (rise, slope) = if style == Style::DryWall {
                (1.0, 1.0)
            } else {
                (1.8, 1.6)
            };
            if (y - frames[i].o[1]).abs() > rise || (outer - y).abs() > slope {
                continue;
            }
        } else if !matches!(style, Style::Quay | Style::Poles) {
            // Barriers only stand where the ground really drops away.
            let f = frames[i];
            let drop = f.o[1] - site.h(f.side(side * 12.0));
            if drop < 2.0 || fall[i].abs() < 2.5 {
                continue;
            }
        }
        plan[i] = Some((style, side));
    }

    let mut chunks: BTreeMap<usize, Solid> = BTreeMap::new();
    let mut used = vec![[false; 2]; n];
    let mut i = 0;
    while i < n {
        let Some((style, side)) = plan[i] else {
            i += 1;
            continue;
        };
        let mut j = i;
        while j < n && plan[j] == Some((style, side)) {
            j += 1;
        }
        if j - i >= 8 {
            let pts: Vec<(Frame, V3)> = (i..j)
                .map(|k| {
                    let f = frames[k];
                    let mut p = site.seat(f.side(side * style.offset()));
                    if style.guards_drop() {
                        p[1] = p[1].max(f.o[1] - 0.3);
                    }
                    (f, p)
                })
                .collect();
            for k in 0..pts.len() {
                let idx = i + k;
                used[idx][usize::from(side > 0.0)] = true;
                let chunk = (idx as f64 * step / CHUNK_M) as usize;
                let out = chunks.entry(chunk).or_default();
                let run = Run {
                    pts: &pts,
                    k,
                    idx,
                    side,
                };
                match style {
                    Style::Rail => rail(out, &run),
                    Style::Timber => timber(out, &run),
                    Style::Stones => stones(out, &run),
                    Style::Parapet => parapet(out, &run),
                    Style::DryWall => dry_wall(out, &run),
                    Style::Fence => fence(out, &run),
                    Style::Quay => quay(out, &run),
                    Style::Poles => poles(out, &run),
                }
            }
        }
        i = j;
    }

    // Delineator posts on open stretches.
    for i in (10..n).step_by(20) {
        let s = i as f64 * step;
        if !free(s) || crowded[i] {
            continue;
        }
        for (b, side) in [(0, -1.0_f32), (1, 1.0)] {
            if used[i][b] {
                continue;
            }
            let f = frames[i];
            let p = site.seat(f.side(side * 3.6));
            if ground.cleared(p[0], p[2]) {
                continue;
            }
            let out = chunks.entry((s / CHUNK_M) as usize).or_default();
            out.cuboid(up(p, 0.4), f.right, f.fwd, [0.06, 0.6, 0.04], hex(0xE4E4DE));
            out.cuboid(
                up(p, 0.82),
                f.right,
                f.fwd,
                [0.065, 0.1, 0.045],
                hex(0x24262A),
            );
            out.cuboid(
                up(p, 0.82),
                f.right,
                f.fwd,
                [0.035, 0.06, 0.05],
                hex(0xF0B040),
            );
        }
    }
    chunks.into_values().map(|c| c.mesh).collect()
}

struct Run<'a> {
    pts: &'a [(Frame, V3)],
    k: usize,
    idx: usize,
    side: f32,
}

impl Run<'_> {
    fn f(&self) -> Frame {
        self.pts[self.k].0
    }
    fn p(&self) -> V3 {
        self.pts[self.k].1
    }
    fn next(&self) -> Option<V3> {
        self.pts.get(self.k + 1).map(|q| q.1)
    }
    /// Unit vector away from the road.
    fn out(&self) -> V3 {
        self.f().right.map(|v| v * self.side)
    }
    /// 0 at either end of the run, 1 inside.
    fn taper(&self, len: f32) -> f32 {
        let e = self.k.min(self.pts.len() - 1 - self.k) as f32;
        (e / len).min(1.0)
    }
    fn taper_next(&self, len: f32) -> f32 {
        let e = (self.k + 1).min(self.pts.len().saturating_sub(self.k + 2)) as f32;
        (e / len).min(1.0)
    }
}

fn rail(out: &mut Solid, r: &Run) {
    let steel = hex(0x9AA0A4);
    let o = r.out();
    let lift = |t: f32| 0.15 + 0.5 * t;
    let flare = |t: f32| (1.0 - t) * 0.8;
    let a = at(up(r.p(), lift(r.taper(4.0))), o, flare(r.taper(4.0)));
    if r.k.is_multiple_of(2) {
        let h = lift(r.taper(4.0));
        out.cuboid(
            at(up(r.p(), h * 0.5 - 0.15), o, 0.1 + flare(r.taper(4.0))),
            r.f().right,
            r.f().fwd,
            [0.05, h * 0.5 + 0.25, 0.07],
            hex(0x6E5A48),
        );
    }
    if let Some(q) = r.next() {
        let t = r.taper_next(4.0);
        let b = at(up(q, lift(t)), o, flare(t));
        // W-beam profile.
        let prof = [
            (0.04, -0.16),
            (-0.04, -0.09),
            (0.02, 0.0),
            (-0.04, 0.09),
            (0.04, 0.16),
        ];
        for w in prof.windows(2) {
            let pt = |c: V3, (d, y): (f32, f32)| at(up(c, y), o, d);
            let quad = [pt(a, w[0]), pt(b, w[0]), pt(b, w[1]), pt(a, w[1])];
            let mid = mix(a, b, 0.5);
            let c = if w[0].1 < 0.0 {
                shade(steel, 0.9)
            } else {
                steel
            };
            out.quad(quad, at(mid, o, 1.0), c);
            out.quad(quad, at(mid, o, -1.0), shade(steel, 0.8));
        }
    }
}

fn timber(out: &mut Solid, r: &Run) {
    let wood = shade(hex(0x7A5C42), 0.9 + 0.2 * rnd(r.idx, 0));
    let h = 0.3 + 0.45 * r.taper(2.0);
    out.cuboid(
        up(r.p(), h * 0.5 - 0.1),
        r.f().right,
        r.f().fwd,
        [0.09, h * 0.5 + 0.2, 0.09],
        shade(wood, 0.85),
    );
    if let Some(q) = r.next() {
        let h2 = 0.3 + 0.45 * r.taper_next(2.0);
        let o = r.out();
        out.beam(
            at(up(r.p(), h - 0.08), o, -0.12),
            at(up(q, h2 - 0.08), o, -0.12),
            0.08,
            0.24,
            wood,
        );
        out.beam(
            at(up(r.p(), h * 0.45), o, -0.1),
            at(up(q, h2 * 0.45), o, -0.1),
            0.05,
            0.1,
            hex(0x55585C),
        );
    }
}

/// Rough hewn block.
fn block(out: &mut Solid, o: V3, [ax, az]: [V3; 2], half: V3, top: f32, seed: usize, c: V3) {
    let corners = [(-1.0_f32, -1.0_f32), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)];
    let lo = corners.map(|(a, b)| at(at(o, ax, a * half[0]), az, b * half[2]));
    let mut hi = lo;
    for (k, &(a, b)) in corners.iter().enumerate() {
        let j = rnd(seed, 10 + k as u32);
        hi[k] = up(
            at(at(o, ax, a * half[0] * top), az, b * half[2] * top),
            half[1] * (0.88 + 0.2 * j),
        );
    }
    out.hexa(lo, hi, c);
}

fn granite(seed: usize) -> V3 {
    shade(
        mix(hex(0x77767A), hex(0x8C857A), rnd(seed, 1)),
        0.85 + 0.25 * rnd(seed, 2),
    )
}

fn stones(out: &mut Solid, r: &Run) {
    // Stabbestein: upright granite slabs guarding the edge.
    let f = r.f();
    let h = 0.62 + 0.16 * rnd(r.idx, 3);
    let c = shade(granite(r.idx), 0.8);
    let w = 0.2 + 0.06 * rnd(r.idx, 4);
    let o = up(r.p(), -0.3);
    block(
        out,
        o,
        [f.right, f.fwd],
        [0.17, h * 0.7 + 0.3, w],
        0.9,
        r.idx,
        c,
    );
    block(
        out,
        up(o, h * 0.7 + 0.22),
        [f.right, f.fwd],
        [0.15, h * 0.3 + 0.08, w * 0.88],
        0.5,
        r.idx + 7,
        shade(c, 1.05),
    );
    // A low rubble kerb ties the stones together.
    if let Some(q) = r.next() {
        slab(
            out,
            r.p(),
            q,
            r.out(),
            [0.22, -1.5, 0.12],
            shade(granite(r.idx + 3), 0.7),
        );
    }
}

fn slab(out: &mut Solid, a: V3, b: V3, o: V3, [w, y0, y1]: V3, c: V3) {
    let lo = [
        at(up(a, y0), o, -w),
        at(up(b, y0), o, -w),
        at(up(b, y0), o, w),
        at(up(a, y0), o, w),
    ];
    let hi = lo.map(|p| up(p, y1 - y0));
    out.hexa(lo, hi, c);
}

fn parapet(out: &mut Solid, r: &Run) {
    let Some(q) = r.next() else { return };
    let o = r.out();
    let h = 0.3 + 0.28 * r.taper(2.0);
    let mortar = hex(0x3F3C38);
    slab(out, r.p(), q, o, [0.26, -2.5, h], mortar);
    // Coursed granite with staggered joints.
    let course = (h + 0.3) / 3.0;
    for row in 0..3 {
        let y = -0.3 + row as f32 * course;
        let cuts: &[f32] = if row % 2 == 0 {
            &[0.0, 0.36, 0.7, 1.0]
        } else {
            &[0.0, 0.18, 0.52, 0.84, 1.0]
        };
        for (k, w) in cuts.windows(2).enumerate() {
            let seed = r.idx * 16 + row * 5 + k;
            let c = shade(
                mix(granite(seed), hex(0x6E675C), 0.45),
                0.78 + 0.3 * rnd(seed, 6),
            );
            slab(
                out,
                mix(r.p(), q, w[0] + 0.008),
                mix(r.p(), q, w[1] - 0.008),
                o,
                [0.28 + 0.03 * rnd(seed, 7), y + 0.015, y + course - 0.015],
                c,
            );
        }
    }
    for k in 0..2 {
        let t = k as f32 * 0.5;
        slab(
            out,
            mix(r.p(), q, t + 0.006),
            mix(r.p(), q, t + 0.494),
            o,
            [0.34, h, h + 0.12],
            shade(hex(0x857F75), 0.88 + 0.16 * rnd(r.idx * 2 + k, 5)),
        );
    }
}

fn dry_wall(out: &mut Solid, r: &Run) {
    let Some(q) = r.next() else { return };
    let o = r.out();
    let h = 0.35 + 0.4 * r.taper(3.0);
    slab(out, r.p(), q, o, [0.26, -0.8, h * 0.85], hex(0x3E3C38));
    let d = vec3_normalize(vec3_sub(q, r.p()), r.f().fwd);
    let d = vec3_normalize([d[0], 0.0, d[2]], r.f().fwd);
    for row in 0..3 {
        for k in 0..3 {
            let seed = r.idx * 16 + row * 4 + k;
            let t = (k as f32 + 0.5 + (row % 2) as f32 * 0.4) / 3.2;
            let c = up(mix(r.p(), q, t), row as f32 * h / 3.0 - 0.05);
            let w = 0.42 - row as f32 * 0.05;
            let c = up(c, (rnd(seed, 8) - 0.5) * 0.06);
            let stone = shade(
                mix(granite(seed), hex(0x6B6A55), 0.4),
                0.8 + 0.3 * rnd(seed, 9),
            );
            block(
                out,
                c,
                [o, d],
                [w, h / 3.0 + 0.04, 0.3 + 0.08 * rnd(seed, 7)],
                0.75,
                seed,
                stone,
            );
        }
    }
    if rnd(r.idx, 6) < 0.5 {
        let c = up(mix(r.p(), q, rnd(r.idx, 7)), h - 0.02);
        block(out, c, [o, d], [0.3, 0.1, 0.5], 0.7, r.idx, hex(0x5C6E34));
    }
}

fn fence(out: &mut Solid, r: &Run) {
    // Skigard: slanted roundpoles held between paired stakes.
    let Some(q) = r.next() else { return };
    let o = r.out();
    let grey = |k: usize| {
        shade(
            mix(hex(0x6F6254), hex(0x8A8074), rnd(r.idx * 8 + k, 0)),
            0.9 + 0.2 * rnd(r.idx * 8 + k, 1),
        )
    };
    for s in [-0.09, 0.09] {
        out.post(at(up(r.p(), -0.4), o, s), 0.05, 0.035, 1.9, 4, grey(7));
    }
    let d = vec3_sub(q, r.p());
    let h = 0.5 + 0.6 * r.taper(2.0);
    for k in 0..5 {
        let a = up(at(r.p(), d, k as f32 * 0.2 - 0.5), 0.05);
        let b = up(at(a, d, 1.25), h * (0.9 + 0.2 * rnd(r.idx * 8 + k, 2)));
        out.beam(a, b, 0.07, 0.08, grey(k));
    }
}

fn quay(out: &mut Solid, r: &Run) {
    let o = r.out();
    let f = r.f();
    let top = |p: V3, f: Frame| [p[0], f.o[1] - 0.1, p[2]];
    let a = top(r.p(), f);
    if let Some(&(g, q)) = r.pts.get(r.k + 1) {
        let b = top(q, g);
        // Granite wall dropping into the harbour, capped by a timber deck.
        let inner = QUAY_M - 2.5;
        let half = inner * 0.5;
        slab(
            out,
            at(a, o, -half),
            at(b, o, -half),
            o,
            [half, -7.0, -0.2],
            shade(granite(r.idx), 0.85),
        );
        slab(
            out,
            at(a, o, -half),
            at(b, o, -half),
            o,
            [half + 0.1, -0.25, -0.03],
            hex(0x2E2822),
        );
        // Weathered planks laid lengthwise with staggered butt joints.
        let planks = 30;
        let w = inner / planks as f32;
        for k in 0..planks {
            let off = -(k as f32 + 0.5) * w;
            let run = (r.idx + k * 7 % 3) / 3 * 64 + k;
            let c = shade(
                mix(hex(0x6A5E52), hex(0x807668), rnd(run, 0)),
                0.92 + 0.12 * rnd(run, 1),
            );
            let (pa, pb) = (at(a, o, off), at(b, o, off));
            let e = w * 0.46;
            out.quad(
                [at(pa, o, -e), at(pb, o, -e), at(pb, o, e), at(pa, o, e)],
                up(pa, -1.0),
                c,
            );
        }
        // Paved footway on the landward side.
        let land = |p: V3, d: f32| at(p, o, -(QUAY_M + d));
        slab(
            out,
            land(a, 4.0),
            land(b, 4.0),
            o,
            [1.5, -1.0, 0.12],
            shade(hex(0x8A8680), 0.94 + 0.08 * rnd(r.idx, 9)),
        );
        slab(
            out,
            land(a, 2.6),
            land(b, 2.6),
            o,
            [0.14, -0.4, 0.16],
            shade(granite(r.idx + 11), 1.15),
        );
        // Kerb timber and fender piles.
        slab(
            out,
            at(a, o, -0.15),
            at(b, o, -0.15),
            o,
            [0.13, 0.0, 0.22],
            hex(0x4A3C30),
        );
        if r.k.is_multiple_of(2) {
            out.post(at(up(a, -6.0), o, 0.2), 0.18, 0.17, 6.1, 6, hex(0x3E342C));
        }
        // Granite kerb along the asphalt.
        let k = -(QUAY_M - 2.65);
        slab(
            out,
            at(a, o, k),
            at(b, o, k),
            o,
            [0.15, -0.3, 0.1],
            shade(granite(r.idx + 5), 1.1),
        );
    }
    if r.k % 8 == 4 {
        let p = at(a, o, -0.8);
        out.post(p, 0.2, 0.14, 0.55, 8, hex(0x2C2E32));
        out.post(up(p, 0.55), 0.22, 0.2, 0.1, 8, hex(0x2C2E32));
    }
}

fn poles(out: &mut Solid, r: &Run) {
    if !r.k.is_multiple_of(10) {
        return;
    }
    out.post(up(r.p(), -0.3), 0.03, 0.025, 2.6, 5, hex(0xD8642A));
    out.post(up(r.p(), 1.9), 0.032, 0.032, 0.2, 5, hex(0xE8E8E4));
}
