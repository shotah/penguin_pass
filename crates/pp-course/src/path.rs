//! Distance sampling along a ride centerline.

use crate::Course;

/// A centerline that can be sampled at any along-path distance.
///
/// Closed loops report a finite [`PathSample::length_m`] and [`PathSample::wraps`]
/// true. Finite open courses report a length but do not wrap. Endless roads
/// return [`None`] for length and never wrap.
pub trait PathSample: Send + Sync {
    /// Centerline position at `distance_m`, in meters, as `[x, y, z]`.
    fn position_at(&self, distance_m: f64) -> [f32; 3];

    /// Unit tangent at `distance_m`, in the direction of travel.
    fn tangent_at(&self, distance_m: f64) -> [f32; 3];

    /// Elevation above the datum at `distance_m`, in meters.
    fn elevation_at(&self, distance_m: f64) -> f64;

    /// Grade at `distance_m`, in percent. Positive is uphill.
    fn grade_pct_at(&self, distance_m: f64) -> f64;

    /// Finite centerline length when known. Endless routes return [`None`].
    fn length_m(&self) -> Option<f64>;

    /// When true, distances wrap with Euclidean remainder over [`Self::length_m`].
    ///
    /// Must be false when [`Self::length_m`] is [`None`].
    fn wraps(&self) -> bool;
}

impl PathSample for crate::Course {
    fn position_at(&self, distance_m: f64) -> [f32; 3] {
        Course::position_at(self, distance_m)
    }

    fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
        Course::tangent_at(self, distance_m)
    }

    fn elevation_at(&self, distance_m: f64) -> f64 {
        f64::from(Course::elevation_at(self, distance_m))
    }

    fn grade_pct_at(&self, distance_m: f64) -> f64 {
        f64::from(Course::grade_pct_at(self, distance_m))
    }

    fn length_m(&self) -> Option<f64> {
        Some(Course::length_m(self))
    }

    fn wraps(&self) -> bool {
        self.is_closed() && self.length_m() > 0.0
    }
}
