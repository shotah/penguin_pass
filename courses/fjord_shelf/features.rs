//! Bridges, tunnels, streams, zones, signs, and timed segments along the road.

use pp_course::{Course, CourseRiver, RiverPoint};
use pp_ground::TroughLand;
use serde_json::{Value, json};

use crate::land::WATER_Y;
use crate::road::Road;

pub struct Bridge {
    pub mid: f64,
    pub len: f64,
    pub drop: f64,
    pub style: &'static str,
}

pub struct Features {
    pub bridges: Vec<Bridge>,
    pub tunnels: Vec<(f64, f64)>,
    pub rivers: Vec<CourseRiver>,
}

pub fn r1(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

/// Middle of the straight after `tag`, or the nearest straight long enough for `len`.
fn slot(road: &Road, tag: &str, len: f64) -> f64 {
    let s = road.tag(tag);
    let (a, b) = road
        .straights
        .iter()
        .copied()
        .filter(|(a, b)| b - a >= len + 30.0)
        .min_by(|p, q| {
            let dp = if p.0 >= s - 1.0 { p.0 - s } else { 1.0e6 };
            let dq = if q.0 >= s - 1.0 { q.0 - s } else { 1.0e6 };
            dp.total_cmp(&dq)
        })
        .expect("straight for feature");
    (a + b) * 0.5
}

/// Breaks long straight reaches into a wandering course.
fn wander(pts: &[Pt], amp: f64) -> Vec<Pt> {
    let mut out = vec![pts[0]];
    let mut phase = pts[0].0 * 0.01;
    for w in pts.windows(2) {
        let (a, b) = (w[0], w[1]);
        let (dx, dz) = (b.0 - a.0, b.1 - a.1);
        let len = dx.hypot(dz);
        let n = (len / 45.0).floor() as usize;
        if len > 110.0 && a.2 == FREE && b.2 == FREE {
            for i in 1..n {
                let t = i as f64 / n as f64;
                phase += 0.9;
                let k = (phase.sin() + 0.5 * (phase * 2.3 + 1.0).sin())
                    * amp.min(len * 0.12)
                    * (t * std::f64::consts::PI).sin();
                out.push((
                    a.0 + dx * t - dz / len * k,
                    a.1 + dz * t + dx / len * k,
                    FREE,
                ));
            }
        }
        out.push(b);
    }
    out
}

fn river(id: &str, width: f32, gully: f32, pts: &[(f64, f64, f64)]) -> CourseRiver {
    let pts = wander(pts, 14.0 + f64::from(width));
    CourseRiver {
        id: id.to_owned(),
        width_m: width,
        depth_m: (width * 0.12).clamp(0.6, 2.0),
        valley_width_m: gully,
        points: pts
            .iter()
            .map(|&(x, z, cap)| RiverPoint {
                x: r1(x) as f32,
                z: r1(z) as f32,
                water_y: r1(cap) as f32,
            })
            .collect(),
    }
}

const FREE: f64 = 3000.0;

type Pt = (f64, f64, f64);

/// Points carrying a stream square under a bridge. `flow` is +1 when water runs to the rider's right.
fn under(road: &Road, b: &Bridge, flow: f64, reach: f64) -> Vec<Pt> {
    let cap = road.y(b.mid) - b.drop + 0.4;
    // The viaduct has a pier at mid span; pass through the arch beside it.
    let at = if b.style == "viaduct" {
        b.mid + 5.4 * b.len / pp_course::VIADUCT_NATIVE_SPAN_M
    } else {
        b.mid
    };
    [-1.0, -0.4, 0.0, 0.4, 1.0]
        .iter()
        .map(|&k| {
            let (x, z) = road.side(at, k * reach * flow);
            let c = if k < -0.5 { FREE } else { cap };
            (x, z, c)
        })
        .collect()
}

/// Headwaters feeding a bridge from `len` metres inland.
fn feed(road: &Road, b: &Bridge, flow: f64, len: f64) -> Vec<Pt> {
    let (x, z) = road.side(b.mid, -80.0 * flow);
    [(1.0, 0.12), (0.65, -0.04), (0.35, 0.05), (0.0, 0.0)]
        .iter()
        .map(|&(k, sway)| (x + k * len, z + sway * len, FREE))
        .collect()
}

/// Outflow from a bridge down to the fjord.
fn drain(road: &Road, land: &TroughLand, b: &Bridge, flow: f64) -> Vec<Pt> {
    let (x, z) = road.side(b.mid, 30.0 * flow);
    let (ox, oz) = road.side(b.mid, 31.0 * flow);
    let mut pts = vec![(x + (ox - x) * 30.0, z + (oz - z) * 30.0, FREE)];
    pts.extend(descend(land, (pts[0].0, pts[0].1), (ox - x, oz - z), 900.0));
    pts
}

/// Walks downhill from a point until the water or `max` metres.
fn descend(
    land: &TroughLand,
    from: (f64, f64),
    bias: (f64, f64),
    max: f64,
) -> Vec<(f64, f64, f64)> {
    let (mut x, mut z) = from;
    let (mut dx, mut dz) = bias;
    let mut out = Vec::new();
    let mut gone = 0.0;
    while gone < max {
        let h = |a: f64, b: f64| f64::from(land.shape(a as f32, b as f32));
        let gx = h(x + 30.0, z) - h(x - 30.0, z);
        let gz = h(x, z + 30.0) - h(x, z - 30.0);
        let g = gx.hypot(gz).max(1.0e-3);
        // Follow the real gullies, loosely.
        let r = |a: f64, b: f64| f64::from(land.height(a as f32, b as f32));
        let rx = r(x + 40.0, z) - r(x - 40.0, z);
        let rz = r(x, z + 40.0) - r(x, z - 40.0);
        let rl = rx.hypot(rz).max(1.0e-3);
        dx = dx * 0.6 - gx / g * 0.25 - rx / rl * 0.2 + bias.0 * 0.2;
        dz = dz * 0.6 - gz / g * 0.25 - rz / rl * 0.2 + bias.1 * 0.2;
        let l = dx.hypot(dz);
        dx /= l;
        dz /= l;
        x += dx * 40.0;
        z += dz * 40.0;
        gone += 40.0;
        out.push((x, z, FREE));
        if land.height(x as f32, z as f32) < WATER_Y - 4.0 {
            out.push((x + dx * 30.0, z + dz * 30.0, FREE));
            break;
        }
    }
    out
}

fn flow_toward(road: &Road, b: &Bridge, dir: (f64, f64)) -> f64 {
    let h = road.pose(b.mid).2;
    if -h.sin() * dir.0 + h.cos() * dir.1 > 0.0 {
        1.0
    } else {
        -1.0
    }
}

/// A meander between the outflow of one bridge and the inflow of the next.
fn between(road: &Road, hi: &Bridge, lo: &Bridge, sway: f64) -> Vec<Pt> {
    let gap = (road.pose(hi.mid).0 - road.pose(lo.mid).0)
        .hypot(road.pose(hi.mid).1 - road.pose(lo.mid).1);
    let lead = (gap * 0.25).min(80.0);
    let (ax, az) = road.side(hi.mid, -lead);
    let (bx, bz) = road.side(lo.mid, -lead);
    let len = (bx - ax).hypot(bz - az);
    let (nx, nz) = (-(bz - az) / len, (bx - ax) / len);
    [(0.0, 0.0), (0.33, 1.0), (0.66, -1.0), (1.0, 0.0)]
        .iter()
        .map(|&(t, k)| {
            (
                ax + (bx - ax) * t + nx * sway * k,
                az + (bz - az) * t + nz * sway * k,
                FREE,
            )
        })
        .collect()
}

fn free(pts: &[(f64, f64)]) -> Vec<(f64, f64, f64)> {
    pts.iter().map(|&(x, z)| (x, z, FREE)).collect()
}

pub fn plan(road: &mut Road, land: &TroughLand) -> Features {
    let mk = |road: &Road, tag, len, drop, style| Bridge {
        mid: slot(road, tag, len),
        len,
        drop,
        style,
    };
    let bridges = vec![
        mk(road, "brook", 11.6, 2.2, "stone-arch"),
        mk(road, "cascade", 11.6, 2.2, "stone-arch"),
        mk(road, "falls", 16.8, 2.2, "stone-arch"),
        mk(road, "viaduct", 52.0, 26.0, "viaduct"),
        mk(road, "tarn", 11.6, 2.2, "stone-arch"),
        mk(road, "brook_hi", 11.6, 2.2, "stone-arch"),
        mk(road, "glen_bridge", 18.0, 3.2, "covered-wood"),
        mk(road, "return", 32.0, 4.2, "iron-truss"),
    ];
    for b in &bridges {
        let half = b.len * 0.5 + 45.0;
        road.ease.push((b.mid - half, b.mid + half, 0.12));
    }
    road.build_profile();
    let road = &*road;

    let tunnels = vec![
        (slot(road, "tunnel", 90.0) - 45.0, 90.0),
        (slot(road, "high_tunnel", 80.0) - 40.0, 80.0),
    ];

    // The fjord lies to the right on the shore road and to the left on the shelf.
    let pair = |id: &str, w: f32, gully: f32, hi: &Bridge, lo: &Bridge, reach: f64, sway: f64| {
        let mut pts = feed(road, hi, -1.0, 900.0);
        pts.extend(under(road, hi, -1.0, reach));
        pts.extend(between(road, hi, lo, sway));
        pts.extend(under(road, lo, 1.0, 30.0));
        pts.extend(drain(road, land, lo, 1.0));
        river(id, w, gully, &pts)
    };
    let mut rivers = vec![
        pair("farm_beck", 5.0, 12.0, &bridges[5], &bridges[0], 30.0, 18.0),
        pair(
            "gorge_falls",
            8.0,
            22.0,
            &bridges[3],
            &bridges[2],
            45.0,
            8.0,
        ),
    ];

    // Corrie stream: out of the corrie and over the lip to the fjord.
    let (hi, lo) = (&bridges[4], &bridges[1]);
    let flow = flow_toward(road, hi, (-0.5, 1.0));
    let mut pts = free(&[
        (2450.0, 1150.0),
        (2050.0, 900.0),
        (1800.0, 640.0),
        (1560.0, 560.0),
    ]);
    pts.extend(under(road, hi, flow, 30.0));
    let (ex, ez) = road.side(lo.mid, -90.0);
    pts.extend(free(&[
        (1150.0, 880.0),
        (880.0, 800.0),
        (ex + 220.0, ez - 60.0),
        (ex, ez),
    ]));
    pts.extend(under(road, lo, 1.0, 30.0));
    pts.extend(drain(road, land, lo, 1.0));
    rivers.push(river("corrie_stream", 6.0, 14.0, &pts));

    // Glen river.
    let (hi, lo) = (&bridges[6], &bridges[7]);
    let west = |b: &Bridge| flow_toward(road, b, (-1.0, 0.0));
    let (ix, iz) = road.side(hi.mid, -120.0 * west(hi));
    let mut pts = free(&[
        (2900.0, -1450.0),
        (2300.0, -1760.0),
        (ix + 200.0, iz + 60.0),
        (ix, iz),
    ]);
    pts.extend(under(road, hi, west(hi), 30.0));
    let (ox, oz) = road.side(hi.mid, 100.0 * west(hi));
    let (ix, iz) = road.side(lo.mid, -100.0 * west(lo));
    // The river swings in beside the road to drive the mills.
    let mill = road.tag("mill");
    pts.extend(free(&[
        (ox, oz),
        (1300.0, -1880.0),
        road.side(mill - 200.0, -90.0),
        road.side(mill - 60.0, -34.0),
        road.side(mill + 60.0, -32.0),
        road.side(mill + 200.0, -90.0),
        (ix, iz),
    ]));
    pts.extend(under(road, lo, west(lo), 30.0));
    pts.extend(drain(road, land, lo, west(lo)));
    rivers.push(river("glen_river", 9.0, 10.0, &pts));

    // Falls on the far shore.
    let fall = |id: &str, w: f32, src: &[(f64, f64)], bias: (f64, f64)| {
        let mut pts = free(src);
        let last = src[src.len() - 1];
        pts.extend(descend(land, last, bias, 2500.0));
        river(id, w, w * 1.6, &pts)
    };
    rivers.push(fall(
        "seven_veils",
        22.0,
        &[
            (-2400.0, 2750.0),
            (-1900.0, 2350.0),
            (-1100.0, 2000.0),
            (-600.0, 1920.0),
        ],
        (1.0, -0.15),
    ));
    // Sister strands braiding down beside the main fall.
    rivers.push(fall(
        "veil_north",
        9.0,
        &[(-1000.0, 2060.0), (-700.0, 2010.0)],
        (1.0, 0.05),
    ));
    rivers.push(fall(
        "veil_south",
        11.0,
        &[(-1000.0, 1960.0), (-720.0, 1880.0)],
        (1.0, -0.4),
    ));
    rivers.push(fall(
        "bridal_veil",
        20.0,
        &[(-2200.0, -420.0), (-1500.0, -600.0), (-1050.0, -520.0)],
        (1.0, 0.15),
    ));
    rivers.push(fall(
        "suitor_falls",
        16.0,
        &[(-1200.0, 2950.0), (-750.0, 2900.0)],
        (1.0, -0.1),
    ));
    rivers.push(fall(
        "head_falls",
        28.0,
        &[
            (-600.0, 6500.0),
            (-800.0, 5800.0),
            (-800.0, 4900.0),
            (-540.0, 4300.0),
        ],
        (0.6, -0.8),
    ));
    rivers.push(fall(
        "outer_falls",
        18.0,
        &[(-1500.0, -1900.0), (-1100.0, -1850.0)],
        (1.0, 0.2),
    ));
    rivers.push(fall(
        "skerry_falls",
        10.0,
        &[(-1700.0, 500.0), (-1350.0, 450.0)],
        (1.0, -0.1),
    ));
    rivers.push(fall(
        "north_falls",
        14.0,
        &[(800.0, 5000.0), (600.0, 4600.0)],
        (-0.6, -0.8),
    ));

    Features {
        bridges,
        tunnels,
        rivers,
    }
}

pub struct Mapper<'a> {
    pub road: &'a Road,
    pub course: &'a Course,
}

impl Mapper<'_> {
    pub fn m(&self, s: f64) -> f64 {
        let k = self.course.horizontal_length_m() / self.road.length;
        self.course
            .travel_distance_at_horizontal_m((s * k).clamp(0.0, self.course.horizontal_length_m()))
    }
    pub fn t(&self, tag: &str) -> f64 {
        r1(self.m(self.road.tag(tag)))
    }
}

impl Features {
    pub fn crossings_json(&self, map: &Mapper) -> Vec<Value> {
        self.bridges
            .iter()
            .map(|b| {
                let surface = if b.style == "covered-wood" { "wooden-boards" } else { "smooth" };
                json!({"start_m": r1(map.m(b.mid) - b.len * 0.5), "length_m": b.len, "drop_m": b.drop, "style": b.style, "surface": surface})
            })
            .collect()
    }

    pub fn galleries_json(&self, map: &Mapper) -> Vec<Value> {
        self.tunnels
            .iter()
            .map(|&(s, l)| {
                let open = if map.road.pose(s).2.sin() > 0.0 { "right" } else { "left" };
                json!({"start_m": r1(map.m(s)), "length_m": l, "kind": "rock-tunnel", "open_side": open})
            })
            .collect()
    }
}

/// `(id, end, enclosure, density, crowds, furniture)`; each zone starts where the last ended.
pub fn zones_json(map: &Mapper) -> Vec<Value> {
    let t = |tag: &str| map.road.tag(tag);
    // (id, until, enclosure, density, crowds, [furniture cycle])
    type Act<'a> = (&'a str, f64, &'a str, f64, &'a str, &'a [&'a str]);
    let acts: Vec<Act> = vec![
        (
            "ferry_quay",
            t("quay_out"),
            "open-right",
            0.5,
            "high",
            &["quay-wall"],
        ),
        (
            "shore_farms",
            t("cove"),
            "open-right",
            0.7,
            "low",
            &["wood-fence", "none", "stone-wall", "none"],
        ),
        (
            "birch_shore",
            t("ledge"),
            "forest-tunnel",
            1.3,
            "none",
            &["none", "none", "timber-rail"],
        ),
        (
            "narrows_ledge",
            t("falls"),
            "open-right",
            0.8,
            "none",
            &["pass-bollards", "guardrail", "guardrail", "parapet"],
        ),
        (
            "falls_approach",
            t("stair") + 150.0,
            "open-right",
            1.0,
            "low",
            &["none", "guardrail"],
        ),
        (
            "shelf_stair",
            t("summit") - 100.0,
            "open",
            0.8,
            "normal",
            &[
                "pass-bollards",
                "none",
                "guardrail",
                "none",
                "parapet",
                "none",
            ],
        ),
        (
            "eagle_balcony",
            t("viaduct"),
            "open-left",
            0.5,
            "high",
            &["parapet", "none"],
        ),
        (
            "high_shelf",
            t("corrie"),
            "open-left",
            0.8,
            "none",
            &["guardrail", "none", "pass-bollards", "none"],
        ),
        (
            "corrie",
            t("seter") + 300.0,
            "open",
            0.6,
            "low",
            &["none", "wood-fence", "none"],
        ),
        (
            "shelf_pasture",
            t("glen_top"),
            "open-left",
            0.8,
            "none",
            &["none", "wood-fence", "none", "stone-wall"],
        ),
        (
            "glen_wall",
            t("glen_bridge"),
            "forest-tunnel",
            1.3,
            "none",
            &["timber-rail", "none"],
        ),
        (
            "glen_floor",
            t("delta"),
            "open",
            1.0,
            "low",
            &["none", "wood-fence", "none"],
        ),
        (
            "delta_return",
            map.road.length - 110.0,
            "open-right",
            0.7,
            "normal",
            &["none", "wood-fence"],
        ),
        (
            "quay_return",
            map.road.length,
            "open-right",
            0.5,
            "high",
            &["quay-wall"],
        ),
    ];
    let mut out = Vec::new();
    let mut from = 0.0;
    let total = (map.course.length_m() * 100.0).floor() / 100.0;
    for (ai, (id, until, enc, dens, crowds, furn)) in acts.iter().enumerate() {
        let span = until - from;
        let n = ((span / 260.0).round() as usize).max(1);
        for i in 0..n {
            let a = from + span * i as f64 / n as f64;
            let b = from + span * (i + 1) as f64 / n as f64;
            let f = furn[i % furn.len()];
            let end = if ai + 1 == acts.len() && i + 1 == n {
                total
            } else {
                r1(map.m(b))
            };
            let start = if a == 0.0 { 0.0 } else { r1(map.m(a)) };
            let cut = match *enc {
                "open-right" => "left",
                "open-left" => "right",
                _ => "none",
            };
            out.push(json!({
                "id": format!("{id}_{}", i + 1),
                "start_m": start, "end_m": end,
                "enclosure": enc, "cut_side": cut,
                "scatter_density": dens, "crowds": crowds, "furniture": f,
            }));
        }
        from = *until;
    }
    out
}

pub fn segments_json(map: &Mapper) -> Vec<Value> {
    let len = map.course.length_m();
    vec![
        json!({"id": "ferry_quay_sprint", "name": "Ferry Quay Sprint", "kind": "sprint", "start_m": 80.0, "end_m": 380.0}),
        json!({"id": "shelf_stair", "name": "Shelf Stair", "kind": "climb", "start_m": map.t("stair"), "end_m": map.t("summit"), "category": "Cat 2"}),
        json!({"id": "quay_return_sprint", "name": "Quay Return Sprint", "kind": "sprint", "start_m": r1(len - 330.0), "end_m": r1(len - 130.0)}),
    ]
}

pub fn signs_json(map: &Mapper) -> Vec<Value> {
    let summit = map.t("summit");
    let top = (map.course.elevation_at(summit) - WATER_Y).round() as i32;
    let sign = |d: f64, side: &str, style: &str, title: &str, sub: &str| json!({"distance_m": r1(d), "side": side, "style": style, "title": title, "subtitle": sub, "road_m": 4.8});
    vec![
        sign(40.0, "left", "coast", "Skarvvik", "Ferry quay"),
        json!({"distance_m": map.t("farms") - 60.0, "side": "left", "style": "wayfinder", "title": "Eagle Balcony", "target_distance_m": summit, "one_way": true, "road_m": 4.8}),
        sign(
            map.t("ledge") - 40.0,
            "left",
            "rock",
            "The Narrows",
            "Falling rock",
        ),
        sign(
            map.t("stair") + 60.0,
            "left",
            "wood",
            "Shelf Stair",
            "Three hairpins up",
        ),
        sign(
            summit + 40.0,
            "left",
            "rock",
            "Eagle Balcony",
            &format!("Summit {top} m"),
        ),
        sign(
            map.t("corrie") - 30.0,
            "left",
            "wood",
            "Huldrebotn",
            "Summer pasture",
        ),
        sign(map.t("glen_top"), "left", "wood", "Kverndalen", "Mill glen"),
        json!({"distance_m": map.t("mill"), "side": "left", "style": "wayfinder", "title": "Skarvvik", "target_distance_m": r1(map.course.length_m() - 40.0), "one_way": true, "road_m": 4.8}),
    ]
}
