//! Roadside sign copy for Penguin Pass (`route.json` `"signs"` array).
//!
//! Distances are chosen for village sightlines, `segment-start` tour shots,
//! summit approach, and the return wayfinder — with clearance from crossings
//! and other same-side signs per `pp-course` lint.

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

const WELCOME_M: f64 = 32.0;
const MEADOW_WAYFINDER_M: f64 = 292.0;
const SUMMIT_APPROACH_OFFSET_M: f64 = 35.0;
const VILLAGE_WAYFINDER_BEFORE_FINISH_M: f64 = 420.0;
const VILLAGE_WAYFINDER_TARGET_BEFORE_FINISH_M: f64 = 40.0;

fn sign(value: Value) -> Value {
    value
}

pub fn build_signs(built: &Built, spans: &[Span], course: &Course) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_ridge = m3d("ridge_start")?;
    let summit_m = (s_ridge + 95.0).round();
    let summit_elev_m = course.elevation_at(summit_m).round() as i32;
    let summit_sign_m = (summit_m - SUMMIT_APPROACH_OFFSET_M).round();
    let village_wayfinder_m = (total - VILLAGE_WAYFINDER_BEFORE_FINISH_M).round();
    let village_target_m = (total - VILLAGE_WAYFINDER_TARGET_BEFORE_FINISH_M).round();

    let summit_subtitle = format!("Summit · {summit_elev_m} m");

    Ok(vec![
        sign(json!({
            "distance_m": WELCOME_M,
            "side": "right",
            "style": "wood",
            "title": "Welcome to Pingouin",
            "subtitle": "Alpine Resort Village",
            "back_title": "Leaving Pingouin",
            "road_m": 4.6,
        })),
        sign(json!({
            "distance_m": MEADOW_WAYFINDER_M,
            "side": "right",
            "style": "wayfinder",
            "title": "Col du Pingouin",
            "target_distance_m": summit_m,
            "one_way": true,
            "road_m": 4.5,
        })),
        sign(json!({
            "distance_m": summit_sign_m,
            "side": "left",
            "style": "rock",
            "title": "Col du Pingouin",
            "subtitle": summit_subtitle,
            "road_m": 4.5,
        })),
        sign(json!({
            "distance_m": village_wayfinder_m,
            "side": "right",
            "style": "wayfinder",
            "title": "Pingouin Village",
            "target_distance_m": village_target_m,
            "one_way": true,
            "road_m": 4.5,
        })),
    ])
}
