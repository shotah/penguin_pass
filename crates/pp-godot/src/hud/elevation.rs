//! Lap elevation sample holder for the HUD.

use godot::classes::{Control, IControl};
use godot::obj::Base;
use godot::prelude::*;

/// Lap elevation profile. The console draws it; this node keeps the sample count.
#[derive(GodotClass)]
#[class(base = Control)]
pub struct ElevationStrip {
    base: Base<Control>,
    points: Vec<(f64, f32)>,
    lap_length_m: f64,
    marker_m: f64,
    grade_pct: f32,
}

#[godot_api]
impl IControl for ElevationStrip {
    fn init(base: Base<Control>) -> Self {
        Self {
            base,
            points: Vec::new(),
            lap_length_m: 1.0,
            marker_m: 0.0,
            grade_pct: 0.0,
        }
    }
}

#[godot_api]
impl ElevationStrip {
    /// Sample count. Zero until [`Self::set_profile`] runs.
    #[func]
    pub fn point_count(&self) -> i32 {
        let _kept = (self.lap_length_m, self.marker_m, self.grade_pct);
        self.points.len() as i32
    }
}

impl ElevationStrip {
    /// Store the lap profile. Distances are meters from the start line.
    pub fn set_profile(&mut self, points: &[(f64, f32)], lap_length_m: f64) {
        self.points.clear();
        self.points.extend_from_slice(points);
        self.lap_length_m = lap_length_m.max(1.0);
    }

    /// Move the rider marker. The console redraws its own skyline.
    pub fn set_marker(&mut self, lap_distance_m: f64, grade_pct: f32) {
        self.marker_m = lap_distance_m;
        self.grade_pct = grade_pct;
    }
}
