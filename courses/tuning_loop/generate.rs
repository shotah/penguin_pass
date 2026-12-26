//! Generate `godot/routes/tuning_loop/route.json`.
//!
//! A 2 km true-flat farmland loop for checking trainer speed and distance.
//! Constant elevation, mixed left/right farm bends, a start/finish straight,
//! and no pacing bots. Two orthogonal closure straights (`ClosureA` heading
//! North, `ClosureB` heading West) close the loop; scale `k` fits the 3D
//! centreline to 2 000 m.

use std::f64::consts::{PI, TAU};
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, bake_centerline_into_route, lint_course, route_json_text};
use serde_json::{Value, json};

const TARGET_LENGTH_M: f64 = 2_000.0;
const TARGET_LENGTH_TOL_M: f64 = 5.0;
const MIN_CLOSURE_M: f64 = 50.0;
const MAX_CLOSURE_M: f64 = 420.0;

#[derive(Clone, Copy)]
enum Step {
    Line(f64),
    FixedLine(f64),
    ClosureA,
    ClosureB,
    Arc(f64, f64),
    Mark(&'static str),
}

/// Flat farmland tuning circuit. Heading starts east. Last arc is authored
/// to return heading to 360°. Tight bends (`R < 120 m`, sweep `>= 35°`) are
/// expanded into compound easements before the plan is walked.
///
/// Designed turns: L 566° / R 206°, minority 26.7%.
const PLAN: &[Step] = &[
    Step::FixedLine(150.0),
    Step::Mark("start_flat_end"),
    Step::Arc(82.0, 50.0),
    Step::Line(26.0),
    Step::Arc(74.0, -40.0),
    Step::Line(44.0),
    Step::Arc(86.0, 42.0),
    Step::Line(22.0),
    Step::Arc(76.0, -32.0),
    Step::Line(24.0),
    Step::Arc(80.0, 70.0),
    Step::Mark("north_cruise"),
    Step::ClosureA,
    Step::Arc(78.0, -38.0),
    Step::Line(30.0),
    Step::Arc(88.0, 52.0),
    Step::Line(24.0),
    Step::Arc(72.0, -28.0),
    Step::Line(20.0),
    Step::Arc(84.0, 104.0),
    Step::Mark("west_cruise_start"),
    Step::FixedLine(90.0),
    Step::ClosureB,
    Step::Mark("west_cruise_end"),
    Step::Arc(80.0, 46.0),
    Step::Line(28.0),
    Step::Arc(72.0, -36.0),
    Step::Line(24.0),
    Step::Arc(82.0, 80.0),
    Step::Mark("south_cruise"),
    Step::FixedLine(400.0),
    Step::Arc(76.0, -32.0),
    Step::Line(26.0),
    Step::Arc(74.0, 50.0),
    Step::Line(22.0),
    Step::Arc(90.0, 72.0),
    Step::Mark("finish_flat_start"),
    Step::FixedLine(115.0),
    Step::Mark("end"),
];

struct Built {
    segments: Vec<Value>,
    marks: Vec<(&'static str, f64)>,
    total_h: f64,
    end_x: f64,
    end_z: f64,
    end_heading: f64,
    heading_a: f64,
    heading_b: f64,
}

impl Built {
    fn mark(&self, name: &str) -> Result<f64, String> {
        self.marks
            .iter()
            .find(|(n, _)| *n == name)
            .map(|(_, s)| *s)
            .ok_or_else(|| format!("missing plan mark '{name}'"))
    }
}

struct Builder {
    x: f64,
    z: f64,
    heading: f64,
    s: f64,
    segments: Vec<Value>,
    marks: Vec<(&'static str, f64)>,
}

impl Builder {
    fn start_east() -> Self {
        Self {
            x: 0.0,
            z: 0.0,
            heading: 0.0,
            s: 0.0,
            segments: Vec::new(),
            marks: Vec::new(),
        }
    }

    fn mark(&mut self, name: &'static str) {
        self.marks.push((name, self.s));
    }

    fn line(&mut self, length: f64) {
        if length <= 0.0 {
            return;
        }
        self.segments.push(json!({
            "type": "line",
            "length_m": length,
        }));
        self.x += length * self.heading.cos();
        self.z += length * self.heading.sin();
        self.s += length;
    }

    fn arc(&mut self, radius: f64, angle: f64) {
        self.segments.push(json!({
            "type": "arc",
            "radius_m": radius,
            "angle_rad": angle,
        }));
        let (x, z, heading) = sample_arc(self.x, self.z, self.heading, radius, angle);
        self.x = x;
        self.z = z;
        self.heading = heading;
        self.s += radius * angle.abs();
    }
}

fn sample_arc(x: f64, z: f64, heading: f64, radius: f64, angle: f64) -> (f64, f64, f64) {
    let dir = if angle >= 0.0 { 1.0 } else { -1.0 };
    let travelled = angle;
    let normal = heading + dir * std::f64::consts::FRAC_PI_2;
    let cx = x + radius * normal.cos();
    let cz = z + radius * normal.sin();
    let start_from_center = heading - dir * std::f64::consts::FRAC_PI_2;
    let a = start_from_center + travelled;
    (
        cx + radius * a.cos(),
        cz + radius * a.sin(),
        heading + travelled,
    )
}

fn angle_diff(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(TAU);
    if d > PI { d - TAU } else { d }
}

fn expand_plan(plan: &[Step]) -> Vec<Step> {
    let mut out = Vec::new();
    for &step in plan {
        match step {
            Step::Arc(radius, deg) if radius < 120.0 && deg.abs() >= 35.0 => {
                let ease_r = (radius * 1.9).max(radius + 50.0).min(400.0);
                let mut ease_deg = if deg.abs() >= 50.0 { 12.0 } else { 10.0 };
                if deg.abs() - 2.0 * ease_deg < 16.0 {
                    ease_deg = ((deg.abs() - 16.0) / 2.0).max(8.0);
                }
                let sign = if deg >= 0.0 { 1.0 } else { -1.0 };
                let tight = deg - 2.0 * sign * ease_deg;
                out.push(Step::Arc(ease_r, sign * ease_deg));
                out.push(Step::Arc(radius, tight));
                out.push(Step::Arc(ease_r, sign * ease_deg));
            }
            other => out.push(other),
        }
    }
    out
}

fn build_plan(plan: &[Step], k: f64, len_a: f64, len_b: f64) -> Built {
    let mut b = Builder::start_east();
    let mut heading_a = 0.0;
    let mut heading_b = 0.0;

    for &step in plan {
        match step {
            Step::Line(len) => b.line(len * k),
            Step::FixedLine(len) => b.line(len * k),
            Step::ClosureA => {
                heading_a = b.heading;
                b.line(len_a);
            }
            Step::ClosureB => {
                heading_b = b.heading;
                b.line(len_b);
            }
            Step::Arc(radius, deg) => b.arc(radius * k, deg.to_radians()),
            Step::Mark(name) => b.mark(name),
        }
    }

    Built {
        segments: b.segments,
        marks: b.marks,
        total_h: b.s,
        end_x: b.x,
        end_z: b.z,
        end_heading: b.heading,
        heading_a,
        heading_b,
    }
}

fn solve_closure(plan: &[Step], k: f64) -> Result<(f64, f64), String> {
    let probe = build_plan(plan, k, 0.0, 0.0);
    let heading_err = angle_diff(probe.end_heading, 0.0).abs();
    if heading_err > 1e-9 {
        return Err(format!(
            "plan heading does not close: err {heading_err} rad"
        ));
    }
    let ca = probe.heading_a.cos();
    let sa = probe.heading_a.sin();
    let cb = probe.heading_b.cos();
    let sb = probe.heading_b.sin();
    let det = ca * sb - sa * cb;
    if det.abs() < 0.2 {
        return Err(format!("ill-conditioned closure system: det {det}"));
    }
    let len_a = (-probe.end_x * sb + probe.end_z * cb) / det;
    let len_b = (ca * (-probe.end_z) - sa * (-probe.end_x)) / det;
    if !(MIN_CLOSURE_M..=MAX_CLOSURE_M).contains(&len_a)
        || !(MIN_CLOSURE_M..=MAX_CLOSURE_M).contains(&len_b)
    {
        return Err(format!(
            "closure straights out of range at k={k:.4}: len_a={len_a:.1} m, len_b={len_b:.1} m"
        ));
    }
    let closed = build_plan(plan, k, len_a, len_b);
    let gap = closed.end_x.hypot(closed.end_z);
    if gap > 1e-6 {
        return Err(format!(
            "plan failed to close at k={k:.4}: gap {gap} m (len_a={len_a:.1}, len_b={len_b:.1})"
        ));
    }
    Ok((len_a, len_b))
}

fn parse_flat(built: &Built, start_x: f64, start_z: f64) -> Result<Course, String> {
    let value = course_json(built, start_x, start_z, &[], &[], &[]);
    Course::from_str(&value.to_string()).map_err(|err| err.to_string())
}

fn fit(plan: &[Step]) -> Result<(f64, f64, f64), String> {
    let mut lo = 0.45;
    let mut hi = 1.15;
    let mut best: Option<(f64, f64, f64, f64)> = None;
    for _ in 0..40 {
        let k = 0.5 * (lo + hi);
        match solve_closure(plan, k) {
            Ok((len_a, len_b)) => {
                let built = build_plan(plan, k, len_a, len_b);
                let course = parse_flat(&built, 0.0, 0.0)?;
                let length = course.length_m();
                println!("fit k={k:.6} len_a={len_a:.1} len_b={len_b:.1} length={length:.3}");
                if best.is_none_or(|(_, _, _, prev)| {
                    (length - TARGET_LENGTH_M).abs() < (prev - TARGET_LENGTH_M).abs()
                }) {
                    best = Some((k, len_a, len_b, length));
                }
                if (length - TARGET_LENGTH_M).abs() < 0.4 {
                    return Ok((k, len_a, len_b));
                }
                if length > TARGET_LENGTH_M {
                    hi = k;
                } else {
                    lo = k;
                }
            }
            Err(err) => {
                println!("fit k={k:.6} skipped: {err}");
                // Prefer shrinking if closure failed high; otherwise grow.
                if k > 0.8 {
                    hi = k;
                } else {
                    lo = k;
                }
            }
        }
    }
    if let Some((k, len_a, len_b, length)) = best
        && (length - TARGET_LENGTH_M).abs() <= TARGET_LENGTH_TOL_M
    {
        return Ok((k, len_a, len_b));
    }
    Err(format!("fit did not reach {TARGET_LENGTH_M} m"))
}

fn zone_json(
    id: &str,
    start_m: f64,
    end_m: f64,
    enclosure: &str,
    furniture: &str,
    crowds: &str,
    scatter_density: f64,
) -> Value {
    json!({
        "id": id,
        "start_m": (start_m * 10.0).round() / 10.0,
        "end_m": (end_m * 10.0).round() / 10.0,
        "enclosure": enclosure,
        "cut_side": "none",
        "scatter_density": scatter_density,
        "crowds": crowds,
        "furniture": furniture,
    })
}

fn build_zones(built: &Built, course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let scale = if built.total_h > 1.0 {
        total / built.total_h
    } else {
        1.0
    };
    let m = |name: &str| -> Result<f64, String> { Ok(built.mark(name)? * scale) };

    let s_start = m("start_flat_end")?;
    let s_north = m("north_cruise")?;
    let s_west0 = m("west_cruise_start")?;
    let s_west1 = m("west_cruise_end")?;
    let s_south = m("south_cruise")?;
    let s_finish = m("finish_flat_start")?;

    let mut zones = Vec::new();
    let mut cursor = 0.0_f64;
    let mut push = |id: &str,
                    end_m: f64,
                    enclosure: &str,
                    furniture: &str,
                    crowds: &str,
                    scatter_density: f64| {
        let clamped = end_m.min(total);
        if clamped > cursor + 1.0 {
            zones.push(zone_json(
                id,
                cursor,
                clamped,
                enclosure,
                furniture,
                crowds,
                scatter_density,
            ));
            cursor = clamped;
        }
    };

    push("start-straight", s_start, "open", "none", "low", 0.90);
    push("east-farm-bends", s_north, "open", "none", "low", 1.00);
    push(
        "barn-fence",
        (s_north + 90.0).min(s_west0),
        "open-left",
        "wood-fence",
        "low",
        0.85,
    );
    push("north-fields", s_west0, "open", "none", "low", 0.95);
    push("west-cruise", s_west1, "open", "none", "low", 1.00);
    push("south-bend", s_south, "open", "none", "low", 0.90);
    push("south-cruise", s_finish, "open", "none", "low", 0.95);
    push("finish-straight", total, "open", "none", "low", 0.85);

    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((total * 100.0).floor() / 100.0);
    }
    Ok(zones)
}

fn landmark(id: &str, distance_m: f64, side: &str, road_m: f64, footprint_m: f64) -> Value {
    json!({
        "id": id,
        "distance_m": (distance_m * 10.0).round() / 10.0,
        "side": side,
        "road_m": road_m,
        "footprint_m": footprint_m,
        "parallel_to_road": false,
    })
}

fn build_landmarks(built: &Built, course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let scale = if built.total_h > 1.0 {
        total / built.total_h
    } else {
        1.0
    };
    let s_north = built.mark("north_cruise")? * scale;
    let s_west0 = built.mark("west_cruise_start")? * scale;
    let s_west1 = built.mark("west_cruise_end")? * scale;
    let s_south = built.mark("south_cruise")? * scale;
    let s_finish = built.mark("finish_flat_start")? * scale;

    let specs = [
        landmark("farmstead", 90.0, "right", 44.0, 24.0),
        landmark("barn", (s_north * 0.55).max(220.0), "left", 28.0, 16.0),
        landmark("windmill", 0.5 * (s_north + s_west0), "right", 22.0, 10.0),
        landmark("hay_barn", 0.5 * (s_west0 + s_west1), "left", 26.0, 16.0),
        landmark("sign", s_west1 - 30.0, "right", 14.0, 6.0),
        landmark("pasture", 0.5 * (s_south + s_finish), "right", 30.0, 16.0),
        landmark(
            "hay_yard",
            (s_finish + 40.0).min(total - 80.0),
            "left",
            22.0,
            14.0,
        ),
    ];
    Ok(specs
        .into_iter()
        .filter(|lm| {
            let d = lm["distance_m"].as_f64().unwrap_or(0.0);
            d > 20.0 && d < total - 40.0
        })
        .collect())
}

fn build_named_segments(built: &Built, course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let scale = if built.total_h > 1.0 {
        total / built.total_h
    } else {
        1.0
    };
    let start = built.mark("west_cruise_start")? * scale + 20.0;
    let end = (built.mark("west_cruise_end")? * scale - 20.0).min(total - 10.0);
    if end - start < 80.0 {
        return Err(format!(
            "Hay Bale Dash span too short: {start:.1}..{end:.1}"
        ));
    }
    Ok(vec![json!({
        "id": "hay-bale-dash",
        "name": "Hay Bale Dash",
        "kind": "sprint",
        "start_m": (start * 10.0).round() / 10.0,
        "end_m": (end * 10.0).round() / 10.0,
    })])
}

fn course_json(
    built: &Built,
    start_x: f64,
    start_z: f64,
    zones: &[Value],
    landmarks: &[Value],
    named_segments: &[Value],
) -> Value {
    let mut obj = json!({
        "name": "Tuning Loop",
        "description": "A 2 km flat tuning loop for steady efforts. Constant elevation, mixed farm bends, and the Hay Bale Dash sprint on the west cruise — no bots and no fish or powerups, just a true 0% lap for checking trainer speed and distance.",
        "theme": "farmland",
        "mood": "cruising",
        "bots": false,
        "arcade": false,
        "badge_id": "tuning_loop",
        "records_key": "route:tuning_loop",
        "layout_seed": 6,
        "catalog": {"builtin": true, "order": 15},
        "horizon_bearing_rad": 1.05,
        "closed": true,
        "kind": "road",
        "start": {"x": start_x, "z": start_z, "heading_rad": 0.0},
        "segments": built.segments,
        "grade": [{"type": "hold", "length_m": built.total_h, "grade_pct": 0.0}],
    });
    if !zones.is_empty() {
        obj["zones"] = json!(zones);
    }
    if !landmarks.is_empty() {
        obj["landmarks"] = json!(landmarks);
    }
    if !named_segments.is_empty() {
        obj["named_segments"] = json!(named_segments);
    }
    obj
}

fn bbox(course: &Course) -> (f64, f64, f64, f64) {
    let n = course.length_m().round() as usize;
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for i in 0..n {
        let p = course.position_at(course.length_m() * i as f64 / n as f64);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
    }
    (min_x, max_x, min_z, max_z)
}

fn ascii_map(course: &Course) -> String {
    let n = 400;
    let mut pts = Vec::with_capacity(n);
    let mut min_x = f64::MAX;
    let mut max_x = f64::MIN;
    let mut min_z = f64::MAX;
    let mut max_z = f64::MIN;
    for i in 0..n {
        let p = course.position_at(course.length_m() * i as f64 / n as f64);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
        pts.push((x, z));
    }
    let cols = 72;
    let rows = 26;
    let mut grid = vec![vec![' '; cols]; rows];
    for (i, (x, z)) in pts.iter().enumerate() {
        let c = ((*x - min_x) / (max_x - min_x).max(1.0) * (cols - 1) as f64).round() as usize;
        let r = ((max_z - *z) / (max_z - min_z).max(1.0) * (rows - 1) as f64).round() as usize;
        let ch = if i == 0 { 'S' } else { '#' };
        if grid[r][c] == ' ' || ch == 'S' {
            grid[r][c] = ch;
        }
    }
    grid.into_iter()
        .map(|row| row.into_iter().collect())
        .collect::<Vec<String>>()
        .join("\n")
}

fn grade_range(course: &Course) -> (f64, f64, f64) {
    let n = course.length_m().round() as usize;
    let mut min_g = f64::MAX;
    let mut max_g = f64::MIN;
    let mut min_y = f64::MAX;
    let mut max_y = f64::MIN;
    for i in 0..=n {
        let d = course.length_m() * i as f64 / n.max(1) as f64;
        let g = f64::from(course.grade_pct_at(d));
        min_g = min_g.min(g);
        max_g = max_g.max(g);
        let y = f64::from(course.position_at(d)[1]);
        min_y = min_y.min(y);
        max_y = max_y.max(y);
    }
    (min_g, max_g, max_y - min_y)
}

fn lap_report(course: &Course) {
    let mut ride = Ride::new(course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };
    let lap = course.length_m();
    let mut guard = 0;
    while ride.telemetry().distance_m < lap {
        ride.step(0.05, &sample);
        guard += 1;
        if guard > 200_000 {
            break;
        }
    }
    let frame = ride.telemetry();
    println!(
        "lap 200 W: {:.1} s ({:.1} min), distance {:.1} m, lap {}",
        frame.elapsed_s,
        frame.elapsed_s / 60.0,
        frame.distance_m,
        frame.lap
    );
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let plan = expand_plan(PLAN);
    let (k, len_a, len_b) = fit(&plan)?;
    println!("solved len_a = {len_a:.3} m len_b = {len_b:.3} m at k = {k:.6}");
    let built = build_plan(&plan, k, len_a, len_b);
    let rough_course = parse_flat(&built, 0.0, 0.0)?;
    let zones = build_zones(&built, &rough_course)?;
    let landmarks = build_landmarks(&built, &rough_course)?;
    let named_segments = build_named_segments(&built, &rough_course)?;
    let (min_x, max_x, min_z, max_z) = bbox(&rough_course);
    let value = course_json(
        &built,
        -0.5 * (min_x + max_x),
        -0.5 * (min_z + max_z),
        &zones,
        &landmarks,
        &named_segments,
    );
    let text = serde_json::to_string_pretty(&value)? + "\n";
    let course = Course::from_str(&text)?;
    println!("{}", ascii_map(&course));

    let report = lint_course(&course);
    println!("{}", report.format_summary());
    if report.error_count() > 0 || report.warning_count() > 0 {
        return Err(format!(
            "course-check failed: {} errors, {} warnings",
            report.error_count(),
            report.warning_count()
        )
        .into());
    }

    let mut baked = value;
    bake_centerline_into_route(&course, &mut baked)?;
    let baked_text = route_json_text(&baked)?;
    let baked_course = Course::from_str(&baked_text)?;
    let baked_report = lint_course(&baked_course);
    println!("baked: {}", baked_report.format_summary());
    if baked_report.error_count() > 0 || baked_report.warning_count() > 0 {
        return Err(format!(
            "baked course-check failed: {} errors, {} warnings",
            baked_report.error_count(),
            baked_report.warning_count()
        )
        .into());
    }

    let baked_len = baked_course.length_m();
    let baked_asc = f64::from(baked_course.total_ascent_m());
    let (gmin, gmax, yspan) = grade_range(&baked_course);
    println!(
        "lap length {baked_len:.2} m  ascent {baked_asc:.3} m  grade {gmin:.3}..{gmax:.3}%  yspan {yspan:.4} m"
    );
    if (baked_len - TARGET_LENGTH_M).abs() > TARGET_LENGTH_TOL_M {
        return Err(format!(
            "baked length {baked_len:.2} m outside {TARGET_LENGTH_M}±{TARGET_LENGTH_TOL_M} m"
        )
        .into());
    }
    if baked_asc > 0.05 || yspan > 0.05 || gmin.abs() > 0.15 || gmax.abs() > 0.15 {
        return Err(format!(
            "loop is not true-flat: ascent {baked_asc:.3} m, yspan {yspan:.4} m, grade {gmin:.3}..{gmax:.3}%"
        )
        .into());
    }
    if baked.get("grade").is_some() {
        return Err("baked route still stores grade".into());
    }
    lap_report(&baked_course);

    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/tuning_loop/route.json");
    fs::create_dir_all(dest.parent().unwrap())?;
    let staging = dest.with_extension("json.staging");
    fs::write(&staging, &baked_text)?;
    fs::rename(&staging, &dest)?;
    println!("wrote {}", dest.display());
    Ok(())
}
