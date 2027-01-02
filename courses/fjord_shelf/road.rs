//! Closed road laid through waypoints, with filleted corners and an eased grade.

use std::f64::consts::{FRAC_PI_2, PI, TAU};

use serde_json::{Value, json};

/// A corner of the road polygon.
#[derive(Clone, Copy, Debug)]
pub struct Way {
    pub x: f64,
    pub z: f64,
    pub r: f64,
    /// Height at this corner. `None` interpolates between neighbours.
    pub y: Option<f64>,
    pub tag: &'static str,
}

#[derive(Clone, Copy, Debug)]
enum Seg {
    Line(f64),
    Arc(f64, f64),
}

impl Seg {
    fn len(self) -> f64 {
        match self {
            Seg::Line(l) => l,
            Seg::Arc(r, a) => r * a.abs(),
        }
    }
}

struct Corner {
    arcs: Vec<(f64, f64)>,
    tangent: f64,
}

pub struct Road {
    start: (f64, f64, f64),
    segs: Vec<(f64, Seg, (f64, f64, f64))>,
    pub length: f64,
    /// Arc position of each waypoint.
    pub at: Vec<f64>,
    pub ways: Vec<Way>,
    /// Straight runs as `(from, to)`.
    pub straights: Vec<(f64, f64)>,
    /// Tight corners as `(from, to)`.
    pub hairpins: Vec<(f64, f64)>,
    /// Grade weight overrides `(from, to, weight)`.
    pub ease: Vec<(f64, f64, f64)>,
    profile: Vec<f64>,
}

fn advance(p: (f64, f64, f64), seg: Seg, d: f64) -> (f64, f64, f64) {
    let (x, z, h) = p;
    match seg {
        Seg::Line(_) => (x + d * h.cos(), z + d * h.sin(), h),
        Seg::Arc(r, a) => {
            let s = a.signum();
            let cx = x + r * (h + s * FRAC_PI_2).cos();
            let cz = z + r * (h + s * FRAC_PI_2).sin();
            let turn = s * d / r;
            let ang = h - s * FRAC_PI_2 + turn;
            (cx + r * ang.cos(), cz + r * ang.sin(), h + turn)
        }
    }
}

fn corner(r: f64, turn: f64) -> Corner {
    let s = turn.signum();
    let a = turn.abs();
    let arcs = if r < 100.0 && a > 34f64.to_radians() {
        let e = (a * 0.14).min(14f64.to_radians());
        let re = (r * 2.6).min(380.0);
        vec![(re, e * s), (r, (a - 2.0 * e) * s), (re, e * s)]
    } else {
        vec![(r, turn)]
    };
    let mut p = (0.0, 0.0, 0.0);
    for &(r, a) in &arcs {
        let seg = Seg::Arc(r, a);
        p = advance(p, seg, seg.len());
    }
    // Distance from the entry point to the intersection of the two tangents.
    let tangent = p.0 - p.1 / turn.tan();
    Corner { arcs, tangent }
}

const STEP: f64 = 4.0;

impl Road {
    /// The start line sits `lead` metres after the end of the first corner.
    pub fn new(ways: Vec<Way>, lead: f64) -> Self {
        let n = ways.len();
        let dir = |i: usize| {
            let (a, b) = (ways[i % n], ways[(i + 1) % n]);
            ((b.z - a.z).atan2(b.x - a.x), (b.x - a.x).hypot(b.z - a.z))
        };
        let turns: Vec<f64> = (0..n)
            .map(|i| {
                let d = dir(i).0 - dir(i + n - 1).0;
                (d + PI).rem_euclid(TAU) - PI
            })
            .collect();
        let mut radii: Vec<f64> = ways.iter().map(|w| w.r).collect();
        let mut corners: Vec<Corner>;
        loop {
            corners = (0..n).map(|i| corner(radii[i], turns[i])).collect();
            let mut ok = true;
            for i in 0..n {
                let j = (i + 1) % n;
                let need = corners[i].tangent + corners[j].tangent + 6.0;
                let have = dir(i).1;
                if need > have {
                    let k = (have / need * 0.98).max(0.5);
                    radii[i] *= k;
                    radii[j] *= k;
                    ok = false;
                }
            }
            if ok {
                break;
            }
        }
        let (h0, l0) = dir(0);
        let off = corners[0].tangent + lead;
        let start = (ways[0].x + h0.cos() * off, ways[0].z + h0.sin() * off, h0);
        let mut road = Road {
            start,
            segs: Vec::new(),
            length: 0.0,
            at: vec![0.0; n],
            ways: ways.clone(),
            straights: Vec::new(),
            hairpins: Vec::new(),
            ease: Vec::new(),
            profile: Vec::new(),
        };
        let mut p = start;
        let mut push = |road: &mut Road, seg: Seg| {
            road.segs.push((road.length, seg, p));
            if let Seg::Line(l) = seg {
                road.straights.push((road.length, road.length + l));
            }
            p = advance(p, seg, seg.len());
            road.length += seg.len();
        };
        push(&mut road, Seg::Line(l0 - off - corners[1].tangent));
        for k in 1..=n {
            let i = k % n;
            let c = &corners[i];
            let from = road.length;
            let total: f64 = c.arcs.iter().map(|&(r, a)| r * a.abs()).sum();
            road.at[i] = from + total * 0.5;
            for &(r, a) in &c.arcs {
                push(&mut road, Seg::Arc(r, a));
            }
            if radii[i] < 80.0 && turns[i].abs() > 80f64.to_radians() {
                road.hairpins.push((from, road.length));
            }
            let l = if k == n {
                lead
            } else {
                dir(i).1 - c.tangent - corners[(i + 1) % n].tangent
            };
            push(&mut road, Seg::Line(l));
        }
        road
    }

    pub fn pose(&self, s: f64) -> (f64, f64, f64) {
        let s = s.rem_euclid(self.length);
        let i = self.segs.partition_point(|g| g.0 <= s).max(1) - 1;
        let (s0, seg, p) = self.segs[i];
        advance(p, seg, s - s0)
    }

    pub fn tag(&self, tag: &str) -> f64 {
        let i = self
            .ways
            .iter()
            .position(|w| w.tag == tag)
            .unwrap_or_else(|| panic!("no waypoint {tag}"));
        self.at[i]
    }

    pub fn segments_json(&self) -> (Value, Vec<Value>) {
        let (x, z, h) = self.start;
        let segs = self
            .segs
            .iter()
            .map(|(_, seg, _)| match seg {
                Seg::Line(l) => json!({"type": "line", "length_m": l}),
                Seg::Arc(r, a) => json!({"type": "arc", "radius_m": r, "angle_rad": a}),
            })
            .collect();
        (json!({"x": x, "z": z, "heading_rad": h}), segs)
    }

    /// Spreads the climb between fixed waypoints, easing through hairpins and `ease` spans.
    pub fn build_profile(&mut self) {
        let n = (self.length / STEP).round() as usize;
        let step = self.length / n as f64;
        let mut weight = vec![1.0_f64; n];
        let spans: Vec<(f64, f64, f64)> = self
            .hairpins
            .iter()
            .map(|&(a, b)| (a - 10.0, b + 10.0, 0.55))
            .chain(self.ease.iter().copied())
            .collect();
        for (i, w) in weight.iter_mut().enumerate() {
            let s = (i as f64 + 0.5) * step;
            for &(a, b, k) in &spans {
                let d = (s - a).rem_euclid(self.length);
                if d <= b - a {
                    *w = w.min(k);
                }
            }
        }
        // Soften weight changes.
        for _ in 0..3 {
            let prev = weight.clone();
            for i in 0..n {
                let mut acc = 0.0;
                for k in 0..9 {
                    acc += prev[(i + n + k - 4) % n];
                }
                weight[i] = acc / 9.0;
            }
        }
        let mut knots: Vec<(usize, f64)> = self
            .ways
            .iter()
            .zip(&self.at)
            .filter_map(|(w, &s)| w.y.map(|y| (((s / step).round() as usize) % n, y)))
            .collect();
        knots.sort_by_key(|k| k.0);
        let mut y = vec![0.0; n];
        for k in 0..knots.len() {
            let (a, ya) = knots[k];
            let (b, yb) = knots[(k + 1) % knots.len()];
            let len = if b > a { b - a } else { b + n - a };
            let total: f64 = (0..len).map(|j| weight[(a + j) % n]).sum();
            let mut acc = 0.0;
            for j in 0..len {
                y[(a + j) % n] = ya + (yb - ya) * acc / total;
                acc += weight[(a + j) % n];
            }
        }
        for _ in 0..4 {
            let prev = y.clone();
            for i in 0..n {
                let mut acc = 0.0;
                for k in 0..13 {
                    acc += prev[(i + n + k - 6) % n];
                }
                y[i] = acc / 13.0;
            }
        }
        self.profile = y;
    }

    pub fn y(&self, s: f64) -> f64 {
        let n = self.profile.len();
        let f = s.rem_euclid(self.length) / self.length * n as f64;
        let i = (f as usize).min(n - 1);
        let t = f - i as f64;
        self.profile[i] + (self.profile[(i + 1) % n] - self.profile[i]) * t
    }

    pub fn centerline(&self) -> Vec<[f64; 3]> {
        let n = (self.length / 5.0).round() as usize;
        (0..n)
            .map(|i| {
                let s = self.length * i as f64 / n as f64;
                let (x, z, _) = self.pose(s);
                [x, self.y(s), z]
            })
            .collect()
    }

    /// Point `right` metres to the rider's right at `s`.
    pub fn side(&self, s: f64, right: f64) -> (f64, f64) {
        let (x, z, h) = self.pose(s);
        (x - h.sin() * right, z + h.cos() * right)
    }
}
