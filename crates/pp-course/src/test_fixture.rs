//! Inline course geometry for unit tests only. Not a shipped route pack.
#![cfg(any(test, feature = "test-fixture"))]

use std::str::FromStr;

use crate::Course;

/// Slug for the [`tiny_loop`] fixture. Must not appear in the player course catalog.
pub const TINY_LOOP_ROUTE_ID: &str = "tiny_loop";

/// Closed flat circle: 40 m radius, name `"Tiny"` (~251 m lap).
pub fn tiny_loop() -> Course {
    let radius = 40.0;
    let length = radius * std::f64::consts::TAU;
    let json = serde_json::json!({
        "name": "Tiny",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
        "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
    });
    Course::from_str(&json.to_string()).expect("tiny test loop")
}
