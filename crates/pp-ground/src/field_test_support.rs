//! Shared helpers for `Field` integration tests across `pp-ground`.

use crate::Field;
use pp_course::{Course, CourseRiver};
use pp_theme::Theme;

#[must_use]
pub(crate) fn field_for(course: &Course) -> Field {
    let mut raw = Vec::new();
    let mut distance = 0.0;
    let length = course.length_m();
    while distance < length {
        let position = course.position_at(distance);
        raw.push([position[0], position[1] + 0.08, position[2]]);
        distance += 2.0;
    }
    raw.push({
        let position = course.position_at(0.0);
        [position[0], position[1] + 0.08, position[2]]
    });
    let mut field = Field::new(&raw, 7);
    field.use_relief(Theme::builtin().relief, 7);
    field
}

pub(crate) fn assert_bed(course: &Course) {
    let field = field_for(course);
    let mut distance = 0.0;
    let length = course.length_m();
    while distance < length {
        let position = course.position_at(distance);
        let tangent = course.tangent_at(distance);
        let mut right_x = -tangent[2];
        let mut right_z = tangent[0];
        let span = (right_x * right_x + right_z * right_z).sqrt();
        if span > 1.0e-4 {
            right_x /= span;
            right_z /= span;
        }
        let road_surface = position[1] + 0.08;
        for offset in [-3.0_f32, 0.0, 3.0] {
            let x = position[0] + right_x * offset;
            let z = position[2] + right_z * offset;
            let height = field.height(x, z);
            let formula = field.height_exact(x, z);
            assert!(
                (height - formula).abs() < 0.05,
                "bed drift {height:.3} vs formula {formula:.3} at {distance:.0} m offset {offset}"
            );
            assert!(
                height <= road_surface + 0.005,
                "ground {height:.3} rises above the road {road_surface:.3} at {distance:.0} m offset {offset}"
            );
        }
        distance += 2.0;
    }
}

#[must_use]
pub(crate) fn river_field(rivers: Vec<CourseRiver>) -> Field {
    let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
    let mut field = Field::new(&samples, 9);
    field.use_relief_reach(Theme::builtin().relief, 9, 640.0);
    field.set_rivers(rivers);
    field
}

#[must_use]
pub(crate) fn branch_test_field(course: &Course) -> Field {
    let mut raw = Vec::new();
    let mut d = 0.0;
    let step = 2.0;
    while d < course.length_m() {
        let p = course.position_at(d);
        raw.push([p[0], p[1] + 0.08, p[2]]);
        d += step;
    }
    if course.is_closed() {
        let p = course.position_at(0.0);
        raw.push([p[0], p[1] + 0.08, p[2]]);
    } else {
        let p = course.position_at(course.length_m());
        raw.push([p[0], p[1] + 0.08, p[2]]);
    }
    let mut field = Field::new(&raw, 7);
    field.set_course_zones(course);
    field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
    field
}
