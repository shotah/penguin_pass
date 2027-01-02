//! Settles the fjord: the ferry village, shore farms, the summit café, summer
//! pastures, the mill glen, hamlets across the water, and boats.

use pp_course::{Trough, TroughProp};
use pp_ground::{TroughGround, trough_hash};

use crate::features::Features;
use crate::land::{WATER_Y, area};
use crate::road::Road;

type P = (f64, f64);

const HOUSES: [&str; 6] = [
    "house_red",
    "farmhouse",
    "house_ochre",
    "cottage_blue",
    "house_red",
    "cottage_sage",
];
const CARS: [&str; 3] = ["car", "car_white", "car_red"];
const GARDEN: [&str; 4] = ["birch", "rowan", "birch_multi", "alder"];
const ROWBOATS: [&str; 2] = ["rowboat", "rowboat_green"];
const SJARKS: [&str; 2] = ["sjark", "sjark_blue"];
/// Quay deck height above the water.
const DECK: f64 = 2.98;

/// Footprint radius of a building.
fn size(id: &str) -> f64 {
    match id {
        "hotel" => 13.0,
        "church" | "stave_church" => 12.0,
        "barn" => 10.0,
        "lodge" => 9.0,
        "farmhouse" => 7.5,
        "house_red" | "house_ochre" => 6.5,
        "cottage_blue" | "cottage_sage" | "cabin" | "mill" => 5.5,
        _ => 4.0,
    }
}

fn add(a: P, b: P, k: f64) -> P {
    (a.0 + b.0 * k, a.1 + b.1 * k)
}

fn unit(a: P) -> P {
    let l = a.0.hypot(a.1).max(1.0e-9);
    (a.0 / l, a.1 / l)
}

fn toward(a: P, b: P) -> P {
    unit((b.0 - a.0, b.1 - a.1))
}

fn turn(a: P, deg: f64) -> P {
    let (s, c) = deg.to_radians().sin_cos();
    (a.0 * c - a.1 * s, a.0 * s + a.1 * c)
}

fn dist(a: P, b: P) -> f64 {
    (a.0 - b.0).hypot(a.1 - b.1)
}

/// A local frame: `f` is the facing direction.
#[derive(Clone, Copy)]
struct Frame {
    o: P,
    f: P,
}

impl Frame {
    /// Point `x` to the model's right and `y` ahead.
    fn at(&self, x: f64, y: f64) -> P {
        (
            self.o.0 - self.f.1 * x + self.f.0 * y,
            self.o.1 + self.f.0 * x + self.f.1 * y,
        )
    }
}

struct Dresser<'a> {
    road: &'a Road,
    ground: &'a TroughGround,
    feats: &'a Features,
    out: Trough,
    taken: Vec<(P, f64)>,
    seed: i32,
}

impl Dresser<'_> {
    fn rnd(&mut self) -> f64 {
        self.seed += 1;
        f64::from(trough_hash(self.seed, 7, 4242))
    }

    fn range(&mut self, a: f64, b: f64) -> f64 {
        a + (b - a) * self.rnd()
    }

    fn pick(&mut self, list: &[&'static str]) -> &'static str {
        list[((self.rnd() * list.len() as f64) as usize).min(list.len() - 1)]
    }

    fn h(&self, p: P) -> f64 {
        f64::from(self.ground.height(p.0 as f32, p.1 as f32, 0.0))
    }

    fn road_d(&self, p: P) -> f64 {
        f64::from(self.ground.road_distance(p.0 as f32, p.1 as f32, 100.0))
    }

    fn wet(&self, p: P, margin: f64) -> bool {
        self.ground
            .stream_edge(p.0 as f32, p.1 as f32)
            .is_some_and(|e| f64::from(e) < margin)
    }

    /// Height range over a disc.
    fn relief(&self, p: P, r: f64) -> (f64, f64) {
        let c = self.h(p);
        let (mut lo, mut hi) = (c, c);
        for k in 0..8 {
            let a = f64::from(k) * std::f64::consts::FRAC_PI_4;
            let v = self.h((p.0 + a.cos() * r, p.1 + a.sin() * r));
            lo = lo.min(v);
            hi = hi.max(v);
        }
        (lo, hi)
    }

    fn downhill(&self, p: P) -> P {
        let e = 12.0;
        unit((
            self.h((p.0 - e, p.1)) - self.h((p.0 + e, p.1)),
            self.h((p.0, p.1 - e)) - self.h((p.0, p.1 + e)),
        ))
    }

    fn free(&self, p: P, r: f64) -> bool {
        self.taken.iter().all(|&(q, s)| dist(p, q) > r + s)
    }

    fn fits(&self, p: P, r: f64, gap: f64, rough: f64) -> bool {
        if !self.free(p, r) || self.road_d(p) < r + gap || self.wet(p, r + 3.0) {
            return false;
        }
        if self
            .ground
            .in_structure(p.0 as f32, p.1 as f32, (r + 12.0) as f32)
        {
            return false;
        }
        let (lo, hi) = self.relief(p, r);
        lo > f64::from(WATER_Y) + 0.8 && hi - lo <= rough
    }

    /// Nearest fitting spot to `p`.
    fn seek(&self, p: P, r: f64, gap: f64, rough: f64, reach: f64) -> Option<P> {
        let mut d = 0.0;
        while d <= reach {
            let n = ((d * 0.8) as usize).max(1);
            for k in 0..n {
                let a = k as f64 / n as f64 * std::f64::consts::TAU;
                let q = (p.0 + a.cos() * d, p.1 + a.sin() * d);
                if self.fits(q, r, gap, rough) {
                    return Some(q);
                }
            }
            d += 5.0;
        }
        None
    }

    fn put(&mut self, id: &str, p: P, f: P) -> &mut TroughProp {
        let r1 = |v: f64| ((v * 10.0).round() / 10.0) as f32;
        self.out.props.push(TroughProp {
            id: format!("pp_fjord_{id}"),
            x: r1(p.0),
            z: r1(p.1),
            yaw_deg: r1((-f.0).atan2(-f.1).to_degrees()),
            scale: 1.0,
            y: None,
            clear_m: 0.0,
            pad_m: 0.0,
        });
        self.out.props.last_mut().expect("just pushed")
    }

    fn meadow(&mut self, p: P, r: f64) {
        self.out
            .meadows
            .push(area(p.0 as f32, p.1 as f32, r as f32));
    }

    /// A building on a levelled pad.
    fn build(&mut self, id: &str, p: P, f: P) -> Frame {
        let r = size(id);
        let (lo, hi) = self.relief(p, r * 0.8);
        let y = (lo + hi) * 0.5 - f64::from(WATER_Y);
        let prop = self.put(id, p, f);
        prop.y = Some(y as f32);
        prop.pad_m = r as f32;
        prop.clear_m = (r + 5.0) as f32;
        self.taken.push((p, r + 2.0));
        Frame { o: p, f }
    }

    /// A building near `p`, facing `look` or downhill.
    fn site(&mut self, id: &str, p: P, look: Option<P>, reach: f64) -> Option<Frame> {
        let r = size(id);
        let q = self.seek(p, r, 9.0, r * 0.9, reach)?;
        let f = look.map_or_else(|| self.downhill(q), |l| toward(q, l));
        Some(self.build(id, q, f))
    }

    /// A small prop on the ground when the spot allows.
    fn small(&mut self, id: &str, p: P, f: P, r: f64) -> bool {
        if !self.fits(p, r, 4.5, r * 0.8 + 0.5) {
            return false;
        }
        self.put(id, p, f).clear_m = (r + 1.5) as f32;
        self.taken.push((p, r));
        true
    }

    fn tree(&mut self, id: &str, p: P) {
        if self.fits(p, 1.5, 10.0, 3.0) {
            let f = turn((1.0, 0.0), self.range(0.0, 360.0));
            let s = self.range(0.8, 1.15) as f32;
            self.put(id, p, f).scale = s;
            self.taken.push((p, 2.0));
        }
    }

    fn grove(&mut self, c: P, r: f64, n: usize, kinds: &[&'static str]) {
        for _ in 0..n {
            let a = self.range(0.0, 360.0);
            let d = r * self.rnd().sqrt();
            let id = self.pick(kinds);
            self.tree(id, add(c, turn((1.0, 0.0), a), d));
        }
    }

    fn afloat(&mut self, id: &str, p: P, f: P, depth: f64, r: f64) -> bool {
        let (_, hi) = self.relief(p, r);
        if hi > f64::from(WATER_Y) - depth || !self.free(p, r) {
            return false;
        }
        self.put(id, p, f).y = Some(0.0);
        self.taken.push((p, r));
        true
    }

    fn on_deck(&mut self, id: &str, s: f64, off: f64, f: P) {
        let p = self.road.side(s, off);
        self.put(id, p, f).y = Some(DECK as f32);
    }

    fn here(&self, s: f64) -> P {
        let (x, z, _) = self.road.pose(s);
        (x, z)
    }

    fn fwd(&self, s: f64) -> P {
        let h = self.road.pose(s).2;
        (h.cos(), h.sin())
    }

    /// Unit vector to the rider's right.
    fn right(&self, s: f64) -> P {
        let f = self.fwd(s);
        (-f.1, f.0)
    }

    /// First shoreline met walking from `p` along `d`, with the seaward normal.
    fn shore(&self, p: P, d: P, max: f64) -> Option<Frame> {
        let w = f64::from(WATER_Y);
        let start = self.h(p) > w;
        let mut t = 0.0;
        while t < max {
            let q = add(p, d, t);
            if (self.h(q) > w) != start {
                let mut f = self.downhill(q);
                let sea = if start { d } else { (-d.0, -d.1) };
                if f.0 * sea.0 + f.1 * sea.1 < 0.3 {
                    f = sea;
                }
                return Some(Frame { o: q, f });
            }
            t += 2.0;
        }
        None
    }

    /// A waterfront building straddling the shore.
    fn wharf(&mut self, id: &str, at: Frame) -> bool {
        let (push, r) = match id {
            "brygge" => (3.0, 12.0),
            "pier" => (1.0, 5.0),
            "naust" => (-1.5, 5.0),
            _ => (2.0, 4.5),
        };
        let p = at.at(0.0, push);
        let w = f64::from(WATER_Y);
        if !self.free(p, r)
            || self.road_d(p) < r + 8.0
            || self.wet(p, r + 4.0)
            || self.h(at.at(0.0, -8.0)) > w + 6.0
            || self.h(at.at(0.0, 14.0)) > w - 0.8
        {
            return false;
        }
        let prop = self.put(id, p, at.f);
        prop.y = Some(0.0);
        prop.clear_m = (r + 3.0) as f32;
        self.taken.push((p, r));
        if id != "naust" {
            let boat = if id == "brygge" {
                self.pick(&SJARKS)
            } else {
                self.pick(&ROWBOATS)
            };
            let (q, f) = if id == "pier" {
                (at.at(3.2, 9.0), at.f)
            } else {
                (at.at(1.0, push + r + 5.0), turn(at.f, 80.0))
            };
            self.afloat(boat, q, f, 0.8, 2.5);
        }
        true
    }

    /// Wharf buildings along the shore beside the road between two stations.
    fn waterfront(
        &mut self,
        s0: f64,
        s1: f64,
        step: f64,
        side: f64,
        kinds: &[&'static str],
    ) -> usize {
        let mut n = 0;
        let mut s = s0;
        while s < s1 {
            let d = self.right(s);
            let d = (d.0 * side, d.1 * side);
            if let Some(at) = self.shore(self.here(s), d, 400.0) {
                let id = kinds[n % kinds.len()];
                if self.wharf(id, at) {
                    n += 1;
                }
            }
            s += step;
        }
        n
    }

    // ---- places ---------------------------------------------------------

    fn village(&mut self) {
        let len = self.road.length;
        let out = self.right(150.0);
        let along = self.fwd(150.0);
        let back = (-out.0, -out.1);
        for s in [-120.0, 0.0, 120.0, 240.0, 360.0] {
            let p = self.road.side(s, -70.0);
            self.meadow(p, 150.0);
        }

        // Ferry berth with the ferry alongside.
        let berth = self.road.side(120.0, 16.5);
        self.put("ferry_quay", berth, out).y = Some(0.0);
        let fr = Frame { o: berth, f: out };
        self.put("ferry", fr.at(0.0, 54.0), back).y = Some(0.0);
        self.taken.push((fr.at(0.0, 35.0), 45.0));
        for (i, y) in [6.0, 12.0].into_iter().enumerate() {
            self.put(CARS[i], fr.at(2.0, y), out).y = Some(3.02);
        }

        // Life on the quay.
        let mut s: f64 = -70.0;
        let mut i = 0;
        while s < 350.0 {
            if (s - 120.0).abs() > 14.0 {
                match i % 6 {
                    0 => self.on_deck("crates", s, 8.0, back),
                    1 => self.on_deck("bench", s, 6.5, out),
                    2 => self.on_deck("lifebuoy", s, 10.3, back),
                    3 => self.on_deck("planter", s, 5.0, out),
                    4 => self.on_deck("picnic", s, 7.5, along),
                    _ => self.on_deck("crates", s, 8.5, along),
                }
                if i % 2 == 0 {
                    self.on_deck("lamp", s + 8.0, 10.2, out);
                }
                if i % 3 == 1 {
                    let id = self.pick(&SJARKS);
                    let p = self.road.side(s, 14.5);
                    self.afloat(id, p, along, 2.0, 6.0);
                } else if i % 3 == 2 {
                    for k in 0..2 {
                        let id = self.pick(&ROWBOATS);
                        let p = self.road.side(s + f64::from(k) * 6.5, 13.5 + f64::from(k));
                        let f = turn(along, self.range(-15.0, 15.0));
                        self.afloat(id, p, f, 0.5, 2.0);
                    }
                }
            }
            s += 19.0;
            i += 1;
        }
        for (s, off) in [(30.0, 60.0), (230.0, 70.0), (290.0, 110.0), (-20.0, 120.0)] {
            let id = self.pick(&["sjark", "sailboat", "sjark_blue"]);
            let p = self.road.side(s, off);
            let f = turn(along, self.range(-60.0, 60.0));
            self.afloat(id, p, f, 3.0, 8.0);
        }

        // Landmarks first.
        let p = self.road.side(185.0, -26.0);
        let hotel = self.build("hotel", p, out);
        self.small("flag", hotel.at(17.0, 10.0), out, 1.0);
        self.small("flag", hotel.at(-17.0, 10.0), out, 1.0);
        for k in 0..4 {
            let id = CARS[k % 3];
            self.small(id, hotel.at(20.0 + k as f64 * 3.0, -2.0), out, 1.4);
        }
        let p = self.road.side(60.0, -62.0);
        let church = self.build("church", p, out);
        for k in 0..6 {
            let x = if k % 2 == 0 { -18.0 } else { 18.0 };
            self.tree("birch", church.at(x, -12.0 + f64::from(k / 2) * 12.0));
        }
        let p = self.road.side(290.0, -36.0);
        let stave = self.build("stave_church", p, turn(out, 25.0));
        self.grove(stave.o, 40.0, 8, &["birch", "spruce_young", "rowan"]);

        // Street front.
        let mut s = -150.0;
        let mut i = 0;
        while s < 380.0 {
            let id = HOUSES[i % HOUSES.len()];
            let r = size(id);
            let p = self.road.side(s, -(r + 14.0 + self.range(0.0, 4.0)));
            if self.fits(p, r, 8.0, 5.0) {
                let f = turn(out, self.range(-6.0, 6.0));
                let fr = self.build(id, p, f);
                self.yard(fr, r);
            }
            s += r * 2.0 + self.range(7.0, 12.0);
            i += 1;
        }
        let p = self.road.side(70.0, -7.5);
        self.put("bus_stop", p, out).clear_m = 3.0;
        for s in [
            -80.0, -40.0, 20.0, 60.0, 100.0, 140.0, 220.0, 260.0, 300.0, 340.0,
        ] {
            let p = self.road.side(s, -6.2);
            self.put("lamp", p, out);
        }

        // Back lanes climbing the slope.
        for row in 0..3 {
            let off = 55.0 + f64::from(row) * 34.0;
            let mut s = -260.0 + f64::from(row) * 13.0;
            while s < 420.0 {
                let id = self.pick(&HOUSES);
                let r = size(id);
                let p = self.road.side(s, -(off + self.range(-6.0, 8.0)));
                if self.rnd() < 0.85 - f64::from(row) * 0.12 && self.fits(p, r, 10.0, r * 1.1) {
                    let f = turn(out, self.range(-20.0, 20.0));
                    let fr = self.build(id, p, f);
                    if self.rnd() < 0.5 {
                        self.yard(fr, r);
                    }
                }
                s += self.range(24.0, 36.0);
            }
        }
        for k in 0..8 {
            let c = self.road.side(-250.0 + f64::from(k) * 90.0, -100.0);
            self.grove(c, 70.0, 7, &GARDEN);
        }

        // Fishing hamlet where the quay ends.
        self.waterfront(
            330.0,
            620.0,
            11.0,
            1.0,
            &[
                "brygge",
                "rorbu",
                "rorbu",
                "rorbu_ochre",
                "pier",
                "rorbu",
                "naust",
            ],
        );
        self.waterfront(
            len - 420.0,
            len - 170.0,
            12.0,
            1.0,
            &["rorbu", "rorbu_ochre", "rorbu", "pier", "brygge", "naust"],
        );
        for s in [400.0, 440.0, 480.0] {
            if let Some(at) = self.shore(self.here(s), self.right(s), 300.0) {
                self.small("fish_rack", at.at(0.0, -16.0), at.f, 4.5);
            }
        }
    }

    /// Garden bits around a house.
    fn yard(&mut self, fr: Frame, r: f64) {
        let side = if self.rnd() < 0.5 { 1.0 } else { -1.0 };
        match (self.rnd() * 4.0) as i32 {
            0 => {
                let id = self.pick(&CARS);
                self.small(id, fr.at(side * (r + 4.0), 1.0), fr.f, 1.5);
            }
            1 => {
                self.small("flag", fr.at(side * (r + 3.5), r * 0.6), fr.f, 0.8);
            }
            2 => {
                self.small("woodpile", fr.at(side * (r + 4.5), -2.0), fr.f, 2.0);
            }
            _ => {
                self.small("picnic", fr.at(side * (r + 4.0), 2.0), fr.f, 1.5);
            }
        }
        self.small("hedge", fr.at(-side * 5.5, r + 6.5), fr.f, 3.0);
        let id = self.pick(&GARDEN);
        self.tree(id, fr.at(-side * (r + 6.0), -r));
    }

    /// A farmstead: house, barn, storehouse, and hay fields.
    fn farm(&mut self, s: f64, off: f64, house: &'static str) {
        let here = self.here(s);
        let want = self.road.side(s, off);
        let Some(home) = self.site(house, want, Some(here), 80.0) else {
            eprintln!("warning: no site for the farm at {s:.0} m");
            return;
        };
        self.meadow(home.o, 120.0);
        self.small("flag", home.at(11.0, 8.0), home.f, 0.8);
        if let Some(q) = self.seek(home.at(-30.0, -8.0), 10.0, 10.0, 10.0, 40.0) {
            let barn = self.build("barn", q, toward(q, home.at(0.0, 20.0)));
            self.small("tractor", barn.at(6.0, 16.0), turn(barn.f, 60.0), 2.0);
            self.small("bales", barn.at(-14.0, 8.0), barn.f, 2.0);
        }
        if let Some(q) = self.seek(home.at(18.0, -6.0), 4.0, 8.0, 5.0, 20.0) {
            self.build("stabbur", q, toward(q, home.at(0.0, 10.0)));
        }
        self.small("woodpile", home.at(4.0, -13.0), home.f, 2.0);
        let id = self.pick(&CARS);
        self.small(id, home.at(-12.0, 8.0), home.f, 1.5);
        self.grove(home.at(0.0, -20.0), 30.0, 7, &GARDEN);
        let p = self.road.side(s + 10.0, off.signum() * 6.0);
        let f = toward(p, self.here(s + 10.0));
        self.put("mailbox", p, f).clear_m = 2.0;
        self.field(s + 90.0, off * 0.8);
    }

    /// Hay meadow with racks, bales, and a hay barn.
    fn field(&mut self, s: f64, off: f64) {
        let c = self.road.side(s, off);
        self.meadow(c, 90.0);
        let f = toward(c, self.here(s));
        let fr = Frame { o: c, f };
        if self.rnd() < 0.6 {
            for k in 0..3 {
                self.small(
                    "hesje",
                    fr.at(f64::from(k) * 3.0 - 3.0, f64::from(k) * 9.0 - 9.0),
                    f,
                    5.0,
                );
            }
        } else {
            for _ in 0..9 {
                let q = fr.at(self.range(-35.0, 35.0), self.range(-20.0, 20.0));
                let g = turn(f, self.range(0.0, 180.0));
                self.small("bale", q, g, 1.0);
            }
        }
        self.site("hay_barn", fr.at(30.0, -15.0), Some(self.here(s)), 30.0);
    }

    fn camp(&mut self, s: f64, off: f64) {
        let c = self.road.side(s, off);
        self.meadow(c, 60.0);
        let fr = Frame {
            o: c,
            f: toward(c, self.here(s)),
        };
        for k in 0..4 {
            let x = f64::from(k) * 11.0 - 16.0;
            if k % 2 == 1 {
                self.site("cabin", fr.at(x, -14.0), Some(fr.at(x, 50.0)), 15.0);
            } else {
                self.small("camper", fr.at(x, 0.0), turn(fr.f, 20.0), 3.5);
            }
            self.small("picnic", fr.at(x + 5.0, 6.0), fr.f, 1.5);
        }
        for k in 0..4 {
            let id = if k % 2 == 0 { "tent" } else { "tent_green" };
            let q = fr.at(self.range(-25.0, 25.0), self.range(-30.0, -22.0));
            let g = turn(fr.f, self.range(-60.0, 60.0));
            self.small(id, q, g, 2.0);
        }
    }

    fn lookout(&mut self, s: f64, side: f64) {
        let r = self.right(s);
        let f = (r.0 * side, r.1 * side);
        let p = self.road.side(s, side * 7.5);
        let y = self.road.y(s) - f64::from(WATER_Y);
        let prop = self.put("viewpoint", p, f);
        prop.y = Some(y as f32);
        prop.clear_m = 9.0;
        self.taken.push((p, 8.0));
        let c = self.road.side(s, side * 60.0);
        self.meadow(c, 70.0);
    }

    fn rest(&mut self, s: f64, off: f64) {
        let c = self.road.side(s, off);
        let Some(q) = self.seek(c, 4.0, 5.0, 3.0, 30.0) else {
            return;
        };
        let f = self.downhill(q);
        let fr = Frame { o: q, f };
        self.small("picnic", q, f, 1.5);
        self.small("picnic", fr.at(5.0, 1.0), turn(f, 15.0), 1.5);
        self.small("bench", fr.at(-4.0, 3.0), f, 1.2);
        let id = self.pick(&CARS);
        self.small(id, fr.at(2.0, -7.0), turn(f, 90.0), 2.0);
    }

    fn summit(&mut self) {
        let s = self.road.tag("summit");
        // Open the view down over the fjord.
        for k in -2..6 {
            let t = s + f64::from(k) * 90.0;
            for off in [-50.0, -140.0, -240.0] {
                let c = self.road.side(t, off);
                self.meadow(c, 110.0);
            }
        }
        // The café stands on the lay-by levelled beside the road.
        let t = s + 40.0;
        let c = self.road.side(t, 26.0);
        self.meadow(c, 80.0);
        let f = toward(c, self.here(t));
        let cafe = self.build("lodge", c, f);
        self.small("flag", cafe.at(14.0, 6.0), cafe.f, 1.0);
        for k in 0..5 {
            let id = if k == 4 { "camper" } else { CARS[k % 3] };
            self.small(id, cafe.at(-15.0 - k as f64 * 3.4, 6.0), cafe.f, 1.6);
        }
        self.small("picnic", cafe.at(16.0, 12.0), cafe.f, 1.5);
        self.small("picnic", cafe.at(21.0, 11.0), turn(cafe.f, 20.0), 1.5);
        self.small("bench", cafe.at(-5.0, 14.0), cafe.f, 1.2);
        self.lookout(s + 70.0, -1.0);
        let p = self.road.side(s + 55.0, -8.0);
        let f = self.right(s + 55.0);
        self.put("cairn", p, f).scale = 1.3;
        self.lookout(self.road.tag("balcony") + 60.0, -1.0);
    }

    fn seter(&mut self, s: f64, off: f64, n: usize) {
        let c = self.road.side(s, off);
        let here = self.here(s);
        self.meadow(c, 130.0);
        let fr = Frame {
            o: c,
            f: toward(c, here),
        };
        for k in 0..n {
            let id = ["seter", "cabin", "seter", "stabbur", "hay_barn"][k % 5];
            let a = k as f64 * 137.0;
            let q = add(c, turn(fr.f, a), 12.0 + k as f64 * 7.0);
            if let Some(hut) = self.site(id, q, Some(add(c, fr.f, 60.0)), 30.0)
                && k % 2 == 0
            {
                self.small("woodpile", hut.at(9.0, 0.0), hut.f, 2.0);
            }
        }
        // A paddock.
        let pen = Frame {
            o: fr.at(-45.0, 0.0),
            f: fr.f,
        };
        for k in 0..5 {
            let t = f64::from(k) * 6.0 - 12.0;
            self.small("skigard", pen.at(t, 15.0), pen.f, 0.5);
            self.small("skigard", pen.at(t, -15.0), pen.f, 0.5);
            self.small("skigard", pen.at(15.0, t), turn(pen.f, 90.0), 0.5);
            if k != 2 {
                self.small("skigard", pen.at(-15.0, t), turn(pen.f, 90.0), 0.5);
            }
        }
        self.grove(c, 110.0, 14, &["birch_multi", "birch", "rowan"]);
    }

    fn mill(&mut self) {
        let s = self.road.tag("mill");
        let here = self.here(s);
        let Some(river) = self.ground.streams().iter().find(|r| r.id == "glen_river") else {
            return;
        };
        let half = f64::from(river.width_m) * 0.5;
        let pts: Vec<(P, f64)> = river
            .points
            .iter()
            .map(|p| ((f64::from(p.x), f64::from(p.z)), f64::from(p.water_y)))
            .collect();
        let Some(i) = (1..pts.len() - 1)
            .min_by(|&a, &b| dist(pts[a].0, here).total_cmp(&dist(pts[b].0, here)))
        else {
            return;
        };
        for k in [i.saturating_sub(12).max(1), i + 6] {
            let (p, wy) = pts[k];
            let mut f = toward(pts[k - 1].0, pts[k + 1].0);
            // Stand on the far bank with the wheel (+X) in the water, facing the road.
            let mut fr = Frame { o: p, f };
            if dist(fr.at(-10.0, 0.0), here) < dist(fr.at(10.0, 0.0), here) {
                f = (-f.0, -f.1);
                fr.f = f;
            }
            let q = fr.at(-(half + 2.5), 0.0);
            let prop = self.put("mill", q, f);
            prop.y = Some((wy + 0.6 - f64::from(WATER_Y)) as f32);
            prop.scale = 1.4;
            prop.pad_m = 7.0;
            prop.clear_m = 12.0;
            self.taken.push((q, 9.0));
        }
        self.meadow(here, 110.0);
        let p = self.road.side(s - 10.0, -12.0);
        self.small("bench", p, toward(p, self.road.side(s - 10.0, -40.0)), 1.2);
        self.farm(s - 120.0, 45.0, "farmhouse");
    }

    /// A roadless hamlet on the far shore.
    fn hamlet(&mut self, z: f64, side: f32, n: usize) {
        let land = self.ground.land();
        let along = land.frame(0, -200.0, z as f32).along_m;
        let pose = land.pose(0, along);
        let c = (f64::from(pose.x), f64::from(pose.z));
        let e = pose.at(side * 100.0);
        let d = toward(c, (f64::from(e.0), f64::from(e.1)));
        let Some(at) = self.shore(c, d, 1500.0) else {
            return;
        };
        let t = turn(d, 90.0);
        for k in 0..7 {
            let from = add(c, t, f64::from(k) * 14.0 - 42.0);
            if let Some(sh) = self.shore(from, d, 1500.0) {
                let id = [
                    "rorbu",
                    "rorbu",
                    "naust",
                    "pier",
                    "rorbu_ochre",
                    "rorbu",
                    "naust",
                ][k as usize];
                self.wharf(id, sh);
            }
        }
        self.meadow(at.at(0.0, -70.0), 130.0);
        for k in 0..n {
            let id = if k == 0 { "barn" } else { self.pick(&HOUSES) };
            let q = at.at(self.range(-80.0, 80.0), -self.range(30.0, 120.0));
            if let Some(q) = self.seek(q, size(id), 0.0, 14.0, 60.0) {
                self.build(id, q, at.f);
            }
        }
    }

    /// A lonely farm high on the far wall, in the manner of Skageflå.
    fn eyrie(&mut self, z: f64) {
        let land = self.ground.land();
        let wet: Vec<P> = self
            .ground
            .streams()
            .iter()
            .flat_map(|r| r.points.iter().step_by(4))
            .map(|p| (f64::from(p.x), f64::from(p.z)))
            .collect();
        let mut best: Option<(f64, P, P)> = None;
        for i in -10..=10 {
            let pose = land.pose(
                0,
                land.frame(0, -200.0, (z + f64::from(i) * 30.0) as f32)
                    .along_m,
            );
            let c = (f64::from(pose.x), f64::from(pose.z));
            let mut off = pose.half_width_m;
            while off < 2000.0 {
                let (x, zz) = pose.at(off);
                let p = (f64::from(x), f64::from(zz));
                off += 20.0;
                if !(120.0..420.0).contains(&self.h(p)) {
                    continue;
                }
                let (lo, hi) = self.relief(p, 30.0);
                if best.is_none_or(|b| hi - lo < b.0) && wet.iter().all(|&w| dist(w, p) > 90.0) {
                    best = Some((hi - lo, p, toward(p, c)));
                }
            }
        }
        let Some((_, p, f)) = best else { return };
        let fr = Frame { o: p, f };
        self.meadow(p, 90.0);
        for (id, dx, dy) in [
            ("farmhouse", 0.0, 0.0),
            ("barn", 30.0, -4.0),
            ("stabbur", -20.0, 4.0),
            ("seter", -34.0, -6.0),
        ] {
            let q = fr.at(dx, dy);
            let (lo, hi) = self.relief(q, 8.0);
            // The barn's hay ramp climbs into the hillside.
            let g = if id == "barn" { (-f.0, -f.1) } else { f };
            let prop = self.put(id, q, g);
            prop.y = Some((lo + (hi - lo) * 0.6 - f64::from(WATER_Y)) as f32);
            prop.pad_m = 12.0;
            prop.scale = 1.3;
            prop.clear_m = 16.0;
        }
    }

    fn skerry(&mut self, c: P, id: &str) {
        let mut best = (c, self.h(c));
        for i in -10..=10 {
            for j in -10..=10 {
                let q = (c.0 + f64::from(i) * 5.0, c.1 + f64::from(j) * 5.0);
                let v = self.h(q);
                if v > best.1 {
                    best = (q, v);
                }
            }
        }
        if best.1 > f64::from(WATER_Y) {
            let prop = self.put(id, best.0, (1.0, 0.0));
            prop.y = Some((best.1 - f64::from(WATER_Y) - 0.5) as f32);
            prop.clear_m = 60.0;
            prop.scale = 1.5;
        }
    }

    fn traffic(&mut self) {
        let land = self.ground.land();
        let spot = |z: f32, off: f32| {
            let pose = land.pose(0, land.frame(0, -200.0, z).along_m);
            let (x, zz) = pose.at(off * pose.half_width_m);
            (
                (f64::from(x), f64::from(zz)),
                (f64::from(pose.tx), f64::from(pose.tz)),
            )
        };
        let ships = [
            ("steamer", spot(1500.0, 0.1), 180.0),
            ("ferry", spot(-2300.0, 0.2), 20.0),
            ("longship", spot(-250.0, -0.45), 160.0),
            ("sailboat", spot(-1500.0, -0.3), 40.0),
            ("sailboat", spot(600.0, -0.3), 200.0),
            ("sailboat", spot(2500.0, 0.3), 120.0),
            ("sailboat", spot(3200.0, -0.2), 300.0),
            ("sjark", spot(1000.0, -0.5), 10.0),
            ("sjark_blue", spot(2000.0, -0.4), 190.0),
            ("sjark", spot(-1900.0, -0.5), 80.0),
        ];
        for (id, (p, f), a) in ships {
            let r = if id == "steamer" { 45.0 } else { 12.0 };
            self.afloat(id, p, turn(f, a), 4.0, r);
        }
        for (z, off) in [
            (-600.0, -0.7),
            (100.0, -0.6),
            (1800.0, -0.7),
            (2700.0, -0.6),
            (-1350.0, -0.6),
        ] {
            let (p, f) = spot(z, off);
            let fr = Frame { o: p, f };
            for k in 0..5 {
                let q = fr.at(f64::from(k) * 5.0, self.range(-8.0, 8.0));
                let g = turn(f, self.range(-20.0, 20.0));
                self.afloat("kayak", q, g, 1.0, 1.5);
            }
        }
    }

    fn wayside(&mut self) {
        for tag in ["h1", "h2", "h3"] {
            let s = self.road.tag(tag) + 60.0;
            for side in [-1.0, 1.0] {
                let p = self.road.side(s, side * 14.0);
                let f = self.fwd(s);
                self.small("cairn", p, f, 1.2);
            }
        }
        // Glacial erratics in the open.
        let mut s = 500.0;
        while s < self.road.length - 500.0 {
            let off = self.range(25.0, 70.0) * if self.rnd() < 0.5 { -1.0 } else { 1.0 };
            let p = self.road.side(s, off);
            if self.fits(p, 4.0, 15.0, 6.0) {
                let f = turn((1.0, 0.0), self.range(0.0, 360.0));
                let k = self.range(0.7, 1.3) as f32;
                let prop = self.put("erratic", p, f);
                prop.scale = k;
                prop.clear_m = 6.0;
                self.taken.push((p, 5.0));
            }
            s += self.range(250.0, 500.0);
        }
        // Boulders in the stream beds near each bridge.
        let mids: Vec<P> = self
            .feats
            .bridges
            .iter()
            .map(|b| self.here(b.mid))
            .collect();
        let mut stones = Vec::new();
        for r in self.ground.streams() {
            for p in r.points.iter().step_by(3) {
                let q = (f64::from(p.x), f64::from(p.z));
                if p.water_y > WATER_Y + 1.0
                    && mids.iter().any(|&m| (25.0..160.0).contains(&dist(m, q)))
                {
                    stones.push((q, f64::from(p.water_y), f64::from(r.width_m)));
                }
            }
        }
        for (q, wy, w) in stones {
            let o = add(
                q,
                turn((1.0, 0.0), self.range(0.0, 360.0)),
                w * self.range(0.3, 0.7),
            );
            if self.road_d(o) < 12.0 {
                continue;
            }
            let id = self.pick(&["boulder", "boulder_group", "boulder_slab"]);
            let f = turn((1.0, 0.0), self.range(0.0, 360.0));
            let k = self.range(0.5, 1.0) as f32;
            let prop = self.put(id, o, f);
            prop.y = Some((wy - 0.4 - f64::from(WATER_Y)) as f32);
            prop.scale = k;
        }
    }
}

/// Fills `trough` with meadows and props.
pub fn dress(trough: &mut Trough, road: &Road, ground: &TroughGround, feats: &Features) {
    let mut d = Dresser {
        road,
        ground,
        feats,
        out: trough.clone(),
        taken: Vec::new(),
        seed: 0,
    };
    let t = |tag: &str| road.tag(tag);
    d.village();

    // Shore farms. The fjord is on the right.
    d.farm(t("farms"), -50.0, "farmhouse");
    d.field(t("farms") - 120.0, 45.0);
    d.farm(t("beck") + 150.0, -55.0, "house_red");
    d.field(t("beck") - 60.0, 40.0);
    d.waterfront(
        t("farms") - 100.0,
        t("brook"),
        70.0,
        1.0,
        &["naust", "pier", "naust", "rorbu"],
    );
    d.camp(t("brook") - 20.0, 50.0);
    d.farm(t("cove") - 130.0, -50.0, "house_ochre");
    d.waterfront(
        t("cove") - 150.0,
        t("cove") + 100.0,
        13.0,
        1.0,
        &["rorbu", "rorbu_ochre", "rorbu", "pier", "naust"],
    );

    // Narrows and the climb.
    d.rest(t("cascade") - 60.0, 16.0);
    d.lookout(t("ledge") + 60.0, 1.0);
    d.lookout(t("falls") + 60.0, 1.0);
    d.rest(t("stair") + 120.0, -18.0);
    d.farm(t("stair") + 500.0, -60.0, "house_red");
    d.field(t("stair") + 800.0, 60.0);
    d.rest(t("stair_mid"), 18.0);
    d.lookout(t("h2") - 150.0, 1.0);
    d.summit();
    d.lookout(t("viaduct") + 60.0, -1.0);
    d.lookout(t("high_tunnel") - 300.0, -1.0);

    // High pastures. The fjord is on the left.
    d.seter(t("tarn") - 150.0, 60.0, 4);
    d.seter(t("seter") + 60.0, -60.0, 7);
    d.seter(t("seter") + 450.0, 55.0, 4);
    d.farm(t("brook_hi") - 150.0, 55.0, "cabin");
    d.farm(t("shelf_farm"), 55.0, "farmhouse");
    d.field(t("shelf_farm") - 200.0, -50.0);
    d.farm(t("shelf_farm") + 420.0, -55.0, "house_red");
    d.lookout(t("glen_top") - 120.0, -1.0);

    // Glen and delta.
    d.farm(t("glen_top") + 700.0, -50.0, "house_ochre");
    d.seter(t("glen") - 100.0, 50.0, 3);
    d.farm(t("glen_bridge") + 350.0, -50.0, "house_red");
    d.field(t("glen_bridge") + 550.0, 40.0);
    d.mill();
    d.farm(t("delta") + 60.0, -55.0, "farmhouse");
    d.camp(t("delta") + 200.0, 50.0);
    d.waterfront(
        t("delta") + 150.0,
        t("return") + 100.0,
        16.0,
        1.0,
        &["naust", "rorbu", "pier", "rorbu_ochre"],
    );

    // Across the water.
    d.hamlet(-1100.0, 1.0, 9);
    d.hamlet(150.0, 1.0, 5);
    d.hamlet(3500.0, -1.0, 6);
    d.eyrie(1000.0);
    d.eyrie(2600.0);
    d.skerry((-330.0, -1000.0), "light");
    d.skerry((-420.0, 300.0), "light");
    d.traffic();
    d.wayside();
    *trough = d.out;
}
