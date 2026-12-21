//! Shared helpers for [`super::Session`] method modules.

use std::time::{SystemTime, UNIX_EPOCH};

use pp_core::TrainerSample;
use pp_course::{Course, PathSample, Ride};

use crate::course_sel::{self, BuiltRoad};
use crate::play::ActiveSegment;

pub(crate) fn accepted_dt(dt_s: f64) -> f64 {
    if dt_s.is_finite() && dt_s > 0.0 {
        dt_s.min(pp_course::MAX_DT_S)
    } else {
        0.0
    }
}

pub(crate) fn endless_route_from_road(
    road: &BuiltRoad,
) -> Option<std::sync::Arc<pp_routegen::EndlessRoute>> {
    match road {
        BuiltRoad::Endless { route, .. } => Some(std::sync::Arc::clone(route)),
        BuiltRoad::Course(_) => None,
    }
}

pub(crate) fn grade_extremes(course: &Course) -> (f32, f32) {
    let length = course.length_m();
    if length <= 0.0 {
        return (0.0, 0.0);
    }
    let mut up = f32::MIN;
    let mut down = f32::MAX;
    let mut distance = 0.0;
    while distance <= length {
        let grade = course.grade_pct_at(distance);
        up = up.max(grade);
        down = down.min(grade);
        distance += 1.0;
    }
    (up, down)
}

pub(crate) fn grade_extremes_road(road: &BuiltRoad) -> (f32, f32) {
    match road {
        BuiltRoad::Course(course) => grade_extremes(course.as_ref()),
        BuiltRoad::Endless { route, .. } => {
            grade_extremes_path(route.as_ref(), course_sel::ENDLESS_PREVIEW_M)
        }
    }
}

fn grade_extremes_path(path: &dyn PathSample, length_m: f64) -> (f32, f32) {
    if !length_m.is_finite() || length_m <= 0.0 {
        return (0.0, 0.0);
    }
    let mut up = f32::MIN;
    let mut down = f32::MAX;
    let mut distance = 0.0;
    while distance <= length_m {
        let grade = path.grade_pct_at(distance) as f32;
        up = up.max(grade);
        down = down.min(grade);
        distance += 1.0;
    }
    (up, down)
}

pub(crate) fn ride_from_built(road: BuiltRoad, rider: pp_core::RiderProfile) -> Ride {
    match road {
        BuiltRoad::Course(course) => Ride::new(*course, rider),
        BuiltRoad::Endless { route, name, meta } => {
            Ride::on_path_at(route, name, meta, rider, course_sel::ENDLESS_START_M)
        }
    }
}

pub(crate) fn cast_segment(segment: &ActiveSegment) -> pp_cast::SegmentStatus {
    pp_cast::SegmentStatus {
        name: segment.name.clone(),
        elapsed_s: finite_f32(segment.elapsed_s),
        progress: segment.fraction.clamp(0.0, 1.0),
        delta_s: segment.split_s.map(|seconds| finite_f32(-seconds)),
    }
}

pub(crate) fn optional_arcade_count(arcade: bool, count: u32) -> Option<u32> {
    (arcade && count > 0).then_some(count)
}

pub(crate) fn finite_f32(value: f64) -> f32 {
    if value.is_finite() { value as f32 } else { 0.0 }
}

pub(crate) fn rounded_watts(watts: Option<f32>) -> u16 {
    let Some(watts) = watts else {
        return 0;
    };
    if !watts.is_finite() || watts <= 0.0 {
        return 0;
    }
    let rounded = watts.round();
    if rounded >= f32::from(u16::MAX) {
        u16::MAX
    } else {
        rounded as u16
    }
}

pub(crate) fn rounded_seconds(seconds: f32) -> u32 {
    if !seconds.is_finite() || seconds <= 0.0 {
        return 0;
    }
    let rounded = seconds.round();
    if rounded >= 4_294_967_295.0 {
        u32::MAX
    } else {
        rounded as u32
    }
}

pub(crate) fn local_unix_now(offset_s: i32) -> i64 {
    let unix = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs())
        .unwrap_or(0);
    i64::try_from(unix)
        .unwrap_or(i64::MAX)
        .saturating_add(i64::from(offset_s))
        .max(0)
}

pub(crate) fn zero_power() -> TrainerSample {
    TrainerSample {
        power_w: Some(0),
        ..TrainerSample::default()
    }
}
