//! Generate `godot/routes/fjord_shelf/route.json`.
//!
//! The fjord is authored first as a world-space trough (`land.rs`); the road
//! is then fitted to its eastern shore (`route.rs`).

mod dress;
mod features;
mod land;
mod road;
mod route;

use std::fs;
use std::path::PathBuf;
use std::str::FromStr;

use pp_core::{RiderProfile, TrainerSample};
use pp_course::{Course, Ride, Severity, lint_course, route_json_text};
use pp_ground::{TroughGround, TroughLand};
use serde_json::{Value, json};

fn lap_report(course: &Course) {
    let mut ride = Ride::new(course.clone(), RiderProfile::default());
    let sample = TrainerSample {
        power_w: Some(200),
        ..TrainerSample::default()
    };
    let lap = course.length_m();
    let mut guard = 0;
    while ride.telemetry().distance_m < lap && guard < 400_000 {
        ride.step(0.05, &sample);
        guard += 1;
    }
    println!("lap 200 W: {:.1} min", ride.telemetry().elapsed_s / 60.0);
}

/// Rounds every float so the file stays compact and stable.
fn round_floats(v: &mut Value) {
    match v {
        Value::Number(n) if n.is_f64() => {
            let f = n.as_f64().unwrap_or(0.0);
            *v = json!((f * 1000.0).round() / 1000.0);
        }
        Value::Array(a) => a.iter_mut().for_each(round_floats),
        Value::Object(o) => o.values_mut().for_each(round_floats),
        _ => {}
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut trough = land::trough();
    let mut land = TroughLand::new(&trough, land::WATER_Y);
    let mut road = route::plan(&land);
    land::harbour(&mut trough, &road);
    land.set_dressing(&trough);
    let feats = features::plan(&mut road, &land);
    let (start, segments) = road.segments_json();
    let centerline: Vec<[f64; 3]> = road
        .centerline()
        .into_iter()
        .map(|p| p.map(|c| (c * 100.0).round() / 100.0))
        .collect();
    let mut value = json!({
        "name": "Fjord Shelf",
        "description": format!(
            "A {:.1} km loop along a deep fjord: out from the ferry quay beneath sheer walls and waterfalls, up the Shelf Stair to the Eagle Balcony, and home over the high pastures and down the mill glen.",
            road.length / 1000.0
        ),
        "closed": true,
        "kind": "road",
        "theme": "fjord",
        "mood": "energetic",
        "bots": true,
        "arcade": true,
        "water_table_y": land::WATER_Y,
        "catalog": {"builtin": true, "order": 19},
        "records_key": "route:fjord_shelf",
        "badge_id": "fjord_shelf",
        "layout_seed": 41,
        "start": start,
        "segments": segments,
        "centerline": centerline,
    });
    let draft = Course::from_str(&value.to_string())?;
    let map = features::Mapper {
        road: &road,
        course: &draft,
    };
    value["crossings"] = json!(feats.crossings_json(&map));
    value["galleries"] = json!(feats.galleries_json(&map));
    value["zones"] = json!(features::zones_json(&map));
    value["named_segments"] = json!(features::segments_json(&map));
    value["signs"] = json!(features::signs_json(&map));
    value["rivers"] = serde_json::to_value(&feats.rivers)?;
    let mut trough_json = serde_json::to_value(&trough)?;
    round_floats(&mut trough_json);
    value["trough"] = trough_json;

    // Store the water surface the engine will settle on.
    let course = Course::from_str(&value.to_string())?;
    let ground = TroughGround::new(&course).ok_or("no trough")?;
    let mut rivers = feats.rivers.clone();
    for (river, solved) in rivers.iter_mut().zip(ground.streams()) {
        for p in &mut river.points {
            let near = solved
                .points
                .iter()
                .min_by(|a, b| {
                    (a.x - p.x)
                        .hypot(a.z - p.z)
                        .total_cmp(&(b.x - p.x).hypot(b.z - p.z))
                })
                .ok_or("empty stream")?;
            p.water_y = near.water_y + 0.5;
        }
    }
    value["rivers"] = serde_json::to_value(&rivers)?;
    round_floats(&mut value["rivers"]);

    dress::dress(&mut trough, &road, &ground, &feats);
    let mut trough_json = serde_json::to_value(&trough)?;
    round_floats(&mut trough_json);
    value["trough"] = trough_json;
    println!(
        "{} props, {} meadows",
        trough.props.len(),
        trough.meadows.len()
    );

    let text = route_json_text(&value)?;
    let course = Course::from_str(&text)?;
    let report = lint_course(&course);
    println!("{}", report.format_summary());
    let mut failed = false;
    for f in &report.findings {
        println!(
            "  {} {} @ {:?}: {}",
            f.severity.tag(),
            f.rule,
            f.distance_m,
            f.message
        );
        failed |= f.severity == Severity::Error;
    }
    if failed {
        return Err("route fails lint".into());
    }
    lap_report(&course);
    let dest =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../godot/routes/fjord_shelf/route.json");
    fs::write(&dest, &text)?;
    println!(
        "wrote {} ({:.0} m, {:.0} m ascent)",
        dest.display(),
        course.length_m(),
        course.total_ascent_m()
    );
    Ok(())
}
