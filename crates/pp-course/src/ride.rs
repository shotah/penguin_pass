//! Time integration of a ride along a [`PathSample`](crate::PathSample).

use std::fmt;
use std::sync::Arc;

use pp_core::{RiderProfile, Telemetry, TrainerSample};

use crate::course::{Course, CourseMeta};
use crate::path::PathSample;
use crate::physics::{BRAKE_DECEL_MPS2, acceleration_mps2, surface_crr_multiplier};

/// Fastest speed [`Ride`] will report, in meters per second.
///
/// 80 km/h. An indoor trainer has no brakes, so a long unbraked descent is
/// held here instead of running away. [`acceleration_mps2`](crate::acceleration_mps2)
/// itself does not apply this cap.
pub const MAX_SPEED_MPS: f32 = 80.0 / 3.6;

/// Longest single integration step [`Ride::step`] takes, in seconds.
///
/// Larger `dt_s` values are split into equal substeps of at most this long.
/// The split is exact: the substeps add up to the sanitized `dt_s`.
pub const MAX_STEP_S: f64 = 0.05;

/// Longest `dt_s` [`Ride::step`] will integrate, in seconds.
///
/// A hitch longer than this is clamped. The ride stays finite if a caller
/// passes a huge or non-finite timestep. Zero, negative, and non-finite
/// timesteps leave the ride unchanged.
pub const MAX_DT_S: f64 = 60.0;

/// A rider moving along a centerline.
///
/// Integration is semi-implicit Euler: acceleration is evaluated at the
/// current speed and grade, speed is updated, then distance advances at the
/// new speed. Speed is clamped to `0..=MAX_SPEED_MPS`, so the bike stops on
/// a climb instead of rolling backwards and cannot exceed the descent cap.
/// Substeps of at most [`MAX_STEP_S`] keep a 0.25 s frame, or a longer hitch
/// up to [`MAX_DT_S`], stable. The same inputs always produce the same
/// telemetry.
///
/// The elapsed clock stays at zero until the first sample with positive
/// power, then it advances on every later step, including steps spent
/// coasting or stopped. Physics still integrates before that first pedal
/// stroke, so a ride that begins on a descent can roll; Penguin Pass starts
/// on flat ground, so it does not.
pub struct Ride {
    path: Arc<dyn PathSample>,
    course: Option<Course>,
    name: String,
    meta: CourseMeta,
    rider: RiderProfile,
    speed_mps: f32,
    distance_m: f64,
    lap_distance_m: f64,
    lap: u32,
    elapsed_s: f64,
    started: bool,
    brake: f32,
    last: Telemetry,
}

impl fmt::Debug for Ride {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Ride")
            .field("name", &self.name)
            .field("lap", &self.lap)
            .field("lap_distance_m", &self.lap_distance_m)
            .field("has_course", &self.course.is_some())
            .finish_non_exhaustive()
    }
}

impl Ride {
    /// Start of a ride on a parsed course, stopped on the start line, lap 0.
    ///
    /// The initial snapshot carries the course grade and elevation at 0 m
    /// and zero power, speed, distance, and elapsed time.
    #[must_use]
    pub fn new(course: Course, rider: RiderProfile) -> Self {
        let name = course.name().to_owned();
        let meta = course.meta().clone();
        let path: Arc<dyn PathSample> = Arc::new(course.clone());
        Self::from_parts(path, Some(course), name, meta, rider)
    }

    /// Start of a ride on any [`PathSample`], including endless roads.
    #[must_use]
    pub fn on_path(
        path: Arc<dyn PathSample>,
        name: String,
        meta: CourseMeta,
        rider: RiderProfile,
    ) -> Self {
        Self::on_path_at(path, name, meta, rider, 0.0)
    }

    /// Like [`Ride::on_path`], with `lap_distance_m` on the centerline at
    /// `start_lap_m` while [`Telemetry::distance_m`](pp_core::Telemetry::distance_m)
    /// (odometer) stays zero.
    #[must_use]
    pub fn on_path_at(
        path: Arc<dyn PathSample>,
        name: String,
        meta: CourseMeta,
        rider: RiderProfile,
        start_lap_m: f64,
    ) -> Self {
        let mut ride = Self::from_parts(path, None, name, meta, rider);
        if start_lap_m.is_finite() && start_lap_m > 0.0 {
            ride.lap_distance_m = start_lap_m;
            ride.last = ride.snapshot(0.0, None, None);
        }
        ride
    }

    fn from_parts(
        path: Arc<dyn PathSample>,
        course: Option<Course>,
        name: String,
        meta: CourseMeta,
        rider: RiderProfile,
    ) -> Self {
        let mut ride = Self {
            path,
            course,
            name,
            meta,
            rider,
            speed_mps: 0.0,
            distance_m: 0.0,
            lap_distance_m: 0.0,
            lap: 0,
            elapsed_s: 0.0,
            started: false,
            brake: 0.0,
            last: Telemetry::default(),
        };
        ride.last = ride.snapshot(0.0, None, None);
        ride
    }

    /// Advances the ride by `dt_s` seconds using `sample.power_w`.
    ///
    /// Missing power is 0 W. Cadence and heart rate are copied through.
    /// Trainer-reported speed is ignored; game speed comes from the bike
    /// model. A timestep of 0, a negative timestep, or a non-finite timestep
    /// returns the previous snapshot and changes nothing.
    pub fn step(&mut self, dt_s: f64, sample: &TrainerSample) -> Telemetry {
        let dt = sanitize_dt(dt_s);
        if dt == 0.0 {
            return self.last;
        }
        let power_w = f32::from(sample.power_w.unwrap_or(0));
        if power_w > 0.0 {
            self.started = true;
        }
        if self.started {
            self.elapsed_s += dt;
        }
        let n = substep_count(dt);
        let h = dt / n as f64;
        for _ in 0..n {
            self.integrate(h, power_w);
        }
        self.last = self.snapshot(power_w, sample.cadence_rpm, sample.heart_rate_bpm);
        self.last
    }

    /// Telemetry from the most recent [`Ride::step`], or the initial snapshot.
    #[must_use]
    pub fn telemetry(&self) -> Telemetry {
        self.last
    }

    /// The parsed course, when the ride was built from [`Ride::new`].
    #[must_use]
    pub fn course(&self) -> Option<&Course> {
        self.course.as_ref()
    }

    /// The centerline this ride follows.
    #[must_use]
    pub fn path(&self) -> &dyn PathSample {
        &*self.path
    }

    /// Course display name.
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }

    /// Theme, mood, and picker metadata for the ride.
    #[must_use]
    pub fn meta(&self) -> &CourseMeta {
        &self.meta
    }

    /// The rider this ride is integrating.
    #[must_use]
    pub fn rider(&self) -> &RiderProfile {
        &self.rider
    }

    /// Replace the rider used by later steps.
    ///
    /// Speed, distance, lap, elapsed time, and the last telemetry snapshot
    /// stay as they are. The profile is stored as given, the same way
    /// [`Ride::new`] stores its rider. A non-positive or non-finite total
    /// mass cannot poison the ride: the next step treats that mass as zero
    /// acceleration, the same rule [`acceleration_mps2`](crate::acceleration_mps2)
    /// already applies, so speed stays finite.
    pub fn set_rider(&mut self, rider: RiderProfile) {
        self.rider = rider;
    }

    /// Brake amount for later steps, as a fraction of full braking.
    ///
    /// `0.0` releases the brake. `1.0` is full braking. Non-finite values become
    /// `0.0`. Finite inputs are clamped into `0.0..=1.0`.
    pub fn set_brake(&mut self, amount: f32) {
        self.brake = if amount.is_finite() {
            amount.clamp(0.0, 1.0)
        } else {
            0.0
        };
    }

    /// Brake amount applied on the last integration step.
    #[must_use]
    pub fn brake(&self) -> f32 {
        self.brake
    }

    fn integrate(&mut self, h: f64, power_w: f32) {
        let grade = self.path.grade_pct_at(self.lap_distance_m) as f32;
        let effective_power = power_w * (1.0 - self.brake);
        let mut rider = self.rider;
        if let Some(course) = self.course.as_ref()
            && let Some(surface) = course.surface_at(self.lap_distance_m)
        {
            rider.crr *= surface_crr_multiplier(surface);
        }
        let a = acceleration_mps2(self.speed_mps, effective_power, grade, &rider)
            - self.brake * BRAKE_DECEL_MPS2;
        let mut speed = self.speed_mps + a * h as f32;
        if !speed.is_finite() {
            speed = self.speed_mps;
        }
        speed = speed.clamp(0.0, MAX_SPEED_MPS);
        let ds = f64::from(speed) * h;
        self.speed_mps = speed;
        self.advance(ds);
    }

    fn advance(&mut self, ds: f64) {
        if !ds.is_finite() || ds <= 0.0 {
            return;
        }
        let starting = self.lap == 0;
        if self.path.wraps() {
            self.distance_m += ds;
            self.lap_distance_m += ds;
            let Some(len) = self.path.length_m() else {
                return;
            };
            let mut crossings = 0u32;
            if len > 0.0 {
                let spans = (self.lap_distance_m / len).floor();
                if spans >= 1.0 {
                    self.lap_distance_m -= spans * len;
                    crossings = if spans < f64::from(u32::MAX) {
                        spans as u32
                    } else {
                        u32::MAX
                    };
                }
                if !(0.0..len).contains(&self.lap_distance_m) {
                    self.lap_distance_m = self.lap_distance_m.rem_euclid(len);
                }
            }
            self.lap = if starting {
                1 + crossings
            } else {
                self.lap.saturating_add(crossings)
            };
            return;
        }

        let mut step_m = ds;
        if let Some(len) = self.path.length_m()
            && len > 0.0
        {
            if self.lap_distance_m >= len {
                return;
            }
            step_m = ds.min(len - self.lap_distance_m);
        }
        self.distance_m += step_m;
        self.lap_distance_m += step_m;
        if let Some(len) = self.path.length_m()
            && len > 0.0
        {
            self.lap_distance_m = self.lap_distance_m.clamp(0.0, len);
        }
        if starting && (self.lap_distance_m > 0.0 || self.started) {
            self.lap = 1;
        }
    }

    fn snapshot(
        &self,
        power_w: f32,
        cadence_rpm: Option<f32>,
        heart_rate_bpm: Option<u8>,
    ) -> Telemetry {
        let lap_distance_m = self.lap_distance_m;
        Telemetry {
            power_w,
            cadence_rpm,
            heart_rate_bpm,
            speed_mps: self.speed_mps,
            distance_m: self.distance_m,
            lap_distance_m,
            lap: self.lap,
            grade_pct: self.path.grade_pct_at(lap_distance_m) as f32,
            elevation_m: self.path.elevation_at(lap_distance_m) as f32,
            elapsed_s: self.elapsed_s,
        }
    }
}

fn sanitize_dt(dt_s: f64) -> f64 {
    if dt_s.is_finite() && dt_s > 0.0 {
        dt_s.min(MAX_DT_S)
    } else {
        0.0
    }
}

fn substep_count(dt: f64) -> u64 {
    let n = (dt / MAX_STEP_S).ceil();
    if n.is_finite() && n > 1.0 {
        n as u64
    } else {
        1
    }
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;
    use std::sync::Arc;

    use super::*;
    use crate::physics::{LOW_SPEED_FLOOR_MPS, acceleration_mps2};
    use crate::test_fixture::tiny_loop;
    use pp_core::RiderProfile;

    fn flat_circle(radius: f64) -> Course {
        let angle = std::f64::consts::TAU;
        let length = radius * angle;
        let json = serde_json::json!({
            "name": "Flat circle",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": angle}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
        });
        Course::from_str(&json.to_string()).expect("flat circle closes")
    }

    fn open_line(length_m: f64) -> Course {
        let json = serde_json::json!({
            "name": "Open east",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": length_m}],
            "grade": [{"type": "hold", "length_m": length_m, "grade_pct": 0.0}]
        });
        Course::from_str(&json.to_string()).expect("open line parses")
    }

    struct EndlessFlat;

    impl PathSample for EndlessFlat {
        fn position_at(&self, distance_m: f64) -> [f32; 3] {
            [distance_m as f32, 0.0, 0.0]
        }

        fn tangent_at(&self, _: f64) -> [f32; 3] {
            [1.0, 0.0, 0.0]
        }

        fn elevation_at(&self, _: f64) -> f64 {
            0.0
        }

        fn grade_pct_at(&self, _: f64) -> f64 {
            0.0
        }

        fn length_m(&self) -> Option<f64> {
            None
        }

        fn wraps(&self) -> bool {
            false
        }
    }

    fn sample(power_w: u16) -> TrainerSample {
        TrainerSample {
            power_w: Some(power_w),
            cadence_rpm: Some(90.0),
            heart_rate_bpm: Some(150),
            speed_kph: Some(99.0),
            distance_m: None,
        }
    }

    #[test]
    fn zero_and_non_finite_dt_change_nothing() {
        let mut ride = Ride::new(flat_circle(40.0), RiderProfile::default());
        let before = ride.telemetry();
        assert_eq!(before.lap, 0);
        assert_eq!(ride.step(0.0, &sample(200)), before);
        assert_eq!(ride.step(-1.0, &sample(200)), before);
        assert_eq!(ride.step(f64::NAN, &sample(200)), before);
        assert_eq!(ride.telemetry(), before);
        assert_eq!(ride.telemetry().elapsed_s, 0.0);
    }

    #[test]
    fn clock_starts_on_the_first_positive_power_and_keeps_running() {
        let mut ride = Ride::new(flat_circle(40.0), RiderProfile::default());
        let coast = TrainerSample::default();
        let held = ride.step(2.0, &coast);
        assert_eq!(held.elapsed_s, 0.0);
        assert_eq!(held.power_w, 0.0);
        assert_eq!(held.distance_m, 0.0);
        assert_eq!(held.lap, 0);

        let moving = ride.step(
            1.5,
            &TrainerSample {
                power_w: Some(100),
                cadence_rpm: Some(85.0),
                heart_rate_bpm: Some(140),
                ..TrainerSample::default()
            },
        );
        assert!((moving.elapsed_s - 1.5).abs() < 1e-9);
        assert_eq!(moving.power_w, 100.0);
        assert_eq!(moving.cadence_rpm, Some(85.0));
        assert_eq!(moving.heart_rate_bpm, Some(140));
        assert!(moving.distance_m > 0.0);
        assert_eq!(moving.lap, 1);
        assert!(moving.speed_mps > 0.0);
        // Trainer speed is not the game speed.
        assert!(moving.speed_mps < 20.0);

        let still = ride.step(1.0, &TrainerSample::default());
        assert!((still.elapsed_s - 2.5).abs() < 1e-9);
        assert_eq!(still.power_w, 0.0);
        assert!(still.cadence_rpm.is_none());
    }

    #[test]
    fn flat_ride_reaches_the_same_speed_as_the_force_balance() {
        let rider = RiderProfile::default();
        let mut ride = Ride::new(flat_circle(80.0), rider);
        let sample = sample(200);
        for _ in 0..(180.0 / 0.05) as i32 {
            ride.step(0.05, &sample);
        }
        let speed = ride.telemetry().speed_mps;
        let mut lo = LOW_SPEED_FLOOR_MPS;
        let mut hi = 40.0;
        for _ in 0..60 {
            let mid = 0.5 * (lo + hi);
            if acceleration_mps2(mid, 200.0, 0.0, &rider) > 0.0 {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        let expected = 0.5 * (lo + hi);
        assert!(
            (speed - expected).abs() < 0.1,
            "ride {speed} m/s vs balance {expected} m/s"
        );
        assert!(ride.telemetry().grade_pct.abs() < 1e-3);
        assert!(ride.telemetry().elevation_m.abs() < 1e-2);
        assert!((ride.rider().total_mass_kg() - 84.0).abs() < 1e-6);
    }

    #[test]
    fn descent_cap_holds_a_huge_power() {
        let mut ride = Ride::new(flat_circle(100.0), RiderProfile::default());
        let sample = sample(5_000);
        for _ in 0..(120.0 / 0.05) as i32 {
            let frame = ride.step(0.05, &sample);
            assert!(frame.speed_mps <= MAX_SPEED_MPS + 1e-4);
            assert!(frame.speed_mps >= 0.0);
        }
        assert!(
            (ride.telemetry().speed_mps - MAX_SPEED_MPS).abs() < 0.05,
            "expected the cap, got {} m/s",
            ride.telemetry().speed_mps
        );
    }

    #[test]
    fn coasting_on_the_flat_stops_and_never_goes_negative() {
        let mut ride = Ride::new(flat_circle(60.0), RiderProfile::default());
        let push = sample(300);
        for _ in 0..400 {
            ride.step(0.05, &push);
        }
        assert!(ride.telemetry().speed_mps > 3.0);
        let coast = TrainerSample {
            power_w: Some(0),
            ..TrainerSample::default()
        };
        let mut saw_zero = false;
        for _ in 0..20_000 {
            let frame = ride.step(0.05, &coast);
            assert!(frame.speed_mps >= 0.0);
            if frame.speed_mps == 0.0 {
                saw_zero = true;
                break;
            }
        }
        assert!(
            saw_zero,
            "coast did not stop, speed {}",
            ride.telemetry().speed_mps
        );
        for _ in 0..50 {
            assert_eq!(ride.step(0.05, &coast).speed_mps, 0.0);
        }
    }

    #[test]
    fn closed_loop_laps_wrap_and_distance_stays_monotonic() {
        let course = tiny_loop();
        let length = course.length_m();
        let mut ride = Ride::new(course, RiderProfile::default());
        let sample = sample(2_000);
        let mut previous = 0.0;
        let mut guard = 0;
        while ride.telemetry().distance_m < length * 2.0 + 150.0 {
            let frame = ride.step(0.25, &sample);
            assert!(frame.distance_m + 1e-6 >= previous);
            assert!(frame.lap_distance_m >= 0.0);
            assert!(frame.lap_distance_m < length);
            assert!(frame.speed_mps >= 0.0 && frame.speed_mps <= MAX_SPEED_MPS + 1e-4);
            assert!(frame.grade_pct.is_finite());
            let expected_grade = ride.path().grade_pct_at(frame.lap_distance_m) as f32;
            assert!((frame.grade_pct - expected_grade).abs() < 1e-4);
            if frame.distance_m > 0.0 {
                let expected_lap = (frame.distance_m / length).floor() as u32 + 1;
                assert_eq!(frame.lap, expected_lap);
            }
            previous = frame.distance_m;
            guard += 1;
            assert!(guard < 20_000, "ride did not cover two laps");
        }
        let frame = ride.telemetry();
        assert!(frame.lap >= 3);
        assert!(frame.distance_m > length * 2.0);
        assert!(frame.lap_distance_m < length);
    }

    #[test]
    fn open_finite_course_clamps_and_does_not_wrap() {
        let length = 500.0;
        let course = open_line(length);
        assert!(!course.is_closed());
        let mut ride = Ride::new(course, RiderProfile::default());
        let sample = sample(400);
        for _ in 0..10_000 {
            ride.step(0.1, &sample);
        }
        let frame = ride.telemetry();
        assert!(
            (frame.lap_distance_m - length).abs() < 0.5,
            "clamped at end"
        );
        assert_eq!(frame.lap, 1);
        assert!(
            (frame.distance_m - length).abs() < 0.5,
            "odometer stops at course length"
        );
    }

    #[test]
    fn on_path_at_keeps_odometer_at_zero() {
        let path: Arc<dyn PathSample> = Arc::new(EndlessFlat);
        let start = 512.0;
        let ride = Ride::on_path_at(
            path,
            "Endless".to_owned(),
            CourseMeta::default(),
            RiderProfile::default(),
            start,
        );
        let frame = ride.telemetry();
        assert!((frame.lap_distance_m - start).abs() < 1e-9);
        assert_eq!(frame.distance_m, 0.0);
    }

    #[test]
    fn endless_path_advances_without_a_length_cap() {
        let path: Arc<dyn PathSample> = Arc::new(EndlessFlat);
        let mut ride = Ride::on_path(
            path,
            "Endless".to_owned(),
            CourseMeta::default(),
            RiderProfile::default(),
        );
        assert!(ride.course().is_none());
        let sample = sample(250);
        for _ in 0..30_000 {
            ride.step(0.1, &sample);
        }
        let frame = ride.telemetry();
        assert!(frame.distance_m > 5_000.0);
        assert_eq!(frame.lap, 1);
        assert!(ride.path().length_m().is_none());
    }

    #[test]
    fn reversed_penguin_pass_finishes_a_lap() {
        let course = Course::penguin_pass().reversed();
        assert!(course.is_reversed());
        assert_eq!(course.name(), "Penguin Pass");
        let length = course.length_m();
        let mut ride = Ride::new(course, RiderProfile::default());
        let sample = sample(250);
        let mut previous = 0.0;
        let mut guard = 0;
        while ride.telemetry().distance_m < length {
            let frame = ride.step(0.25, &sample);
            assert!(frame.speed_mps.is_finite(), "speed {}", frame.speed_mps);
            assert!(frame.power_w.is_finite() && frame.power_w > 0.0);
            assert!(frame.distance_m.is_finite() && frame.distance_m > 0.0);
            assert!(frame.distance_m + 1e-6 >= previous);
            assert!(frame.grade_pct.is_finite());
            assert!(frame.elevation_m.is_finite());
            assert!(frame.speed_mps >= 0.0 && frame.speed_mps <= MAX_SPEED_MPS + 1e-4);
            previous = frame.distance_m;
            guard += 1;
            assert!(guard < 40_000, "reversed ride did not finish a lap");
        }
        let frame = ride.telemetry();
        assert!(frame.lap >= 1);
        assert!(frame.distance_m >= length);
    }

    #[test]
    fn same_inputs_produce_identical_telemetry() {
        let seq = [
            (0.0_f64, 0_u16),
            (0.016, 180),
            (0.05, 200),
            (0.25, 220),
            (1.0, 0),
            (10.0, 250),
            (0.0, 400),
        ];
        let loop_course = tiny_loop();
        let mut a = Ride::new(loop_course.clone(), RiderProfile::default());
        let mut b = Ride::new(loop_course, RiderProfile::default());
        for (dt, power) in seq {
            let frame_a = a.step(dt, &sample(power));
            let frame_b = b.step(dt, &sample(power));
            assert_eq!(frame_a, frame_b);
        }
    }

    #[test]
    fn a_huge_timestep_stays_finite() {
        let mut ride = Ride::new(tiny_loop(), RiderProfile::default());
        let frame = ride.step(1.0e9, &sample(250));
        assert!(frame.speed_mps.is_finite());
        assert!(frame.distance_m.is_finite());
        assert!(frame.elapsed_s.is_finite());
        assert!(frame.speed_mps >= 0.0);
        assert!(frame.speed_mps <= MAX_SPEED_MPS + 1e-4);
        assert!(frame.elapsed_s <= MAX_DT_S + 1e-9);
        assert!(frame.distance_m > 0.0);
        assert!(frame.lap >= 1);
    }

    fn mass(rider_mass_kg: f32) -> RiderProfile {
        RiderProfile {
            rider_mass_kg,
            ..RiderProfile::default()
        }
    }

    #[test]
    fn set_rider_keeps_state_and_a_heavier_rider_accelerates_less() {
        let course = tiny_loop();
        let sample = sample(200);
        let mut light = Ride::new(course.clone(), mass(60.0));
        let mut heavy = Ride::new(course, mass(60.0));
        light.step(1.0, &sample);
        heavy.step(1.0, &sample);
        assert_eq!(light.telemetry(), heavy.telemetry());

        let before = heavy.telemetry();
        heavy.set_rider(mass(140.0));
        assert_eq!(heavy.telemetry(), before);
        assert_eq!(heavy.rider().rider_mass_kg, 140.0);
        assert_eq!(light.rider().rider_mass_kg, 60.0);
        assert_eq!(heavy.telemetry().distance_m, before.distance_m);
        assert_eq!(heavy.telemetry().elapsed_s, before.elapsed_s);
        assert_eq!(heavy.telemetry().lap, before.lap);
        assert_eq!(heavy.telemetry().speed_mps, before.speed_mps);

        let light_frame = light.step(0.5, &sample);
        let heavy_frame = heavy.step(0.5, &sample);
        assert!(
            light_frame.speed_mps > heavy_frame.speed_mps,
            "light {} m/s, heavy {} m/s",
            light_frame.speed_mps,
            heavy_frame.speed_mps
        );
        assert!(heavy_frame.distance_m > before.distance_m);
        assert!(heavy_frame.elapsed_s > before.elapsed_s);
        assert_eq!(heavy_frame.grade_pct, light_frame.grade_pct);
    }

    #[test]
    fn set_rider_with_non_finite_or_non_positive_mass_stays_finite() {
        let sample = sample(180);
        for rider in [
            RiderProfile {
                rider_mass_kg: f32::NAN,
                bike_mass_kg: f32::INFINITY,
                cda_m2: f32::NAN,
                crr: f32::NAN,
                ..RiderProfile::default()
            },
            RiderProfile {
                rider_mass_kg: 0.0,
                bike_mass_kg: 0.0,
                ..RiderProfile::default()
            },
            RiderProfile {
                rider_mass_kg: -10.0,
                bike_mass_kg: -3.0,
                ..RiderProfile::default()
            },
        ] {
            let mut ride = Ride::new(tiny_loop(), mass(75.0));
            ride.step(1.0, &sample);
            let speed = ride.telemetry().speed_mps;
            assert!(speed > 0.0);
            ride.set_rider(rider);
            let frame = ride.step(1.0, &sample);
            assert!(frame.speed_mps.is_finite());
            assert!(frame.distance_m.is_finite());
            assert!(frame.elapsed_s.is_finite());
            assert!(
                (frame.speed_mps - speed).abs() < 1e-3,
                "bad mass changed speed from {speed} to {}",
                frame.speed_mps
            );
        }
    }

    fn graded_line(length_m: f64, grade_pct: f64) -> Course {
        let json = serde_json::json!({
            "name": "Graded line",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": length_m}],
            "grade": [{"type": "hold", "length_m": length_m, "grade_pct": grade_pct}]
        });
        Course::from_str(&json.to_string()).expect("graded line parses")
    }

    #[test]
    fn full_brake_on_flat_stops_under_25s_while_power_reports_input() {
        let mut ride = Ride::new(flat_circle(80.0), RiderProfile::default());
        let push = sample(300);
        for _ in 0..600 {
            ride.step(0.05, &push);
        }
        assert!(ride.telemetry().speed_mps > 5.0);
        ride.set_brake(1.0);
        let mut elapsed = 0.0;
        let mut stopped_at = None;
        for _ in 0..500 {
            let frame = ride.step(0.05, &push);
            elapsed += 0.05;
            assert_eq!(frame.power_w, 300.0);
            if frame.speed_mps == 0.0 {
                stopped_at = Some(elapsed);
                break;
            }
        }
        let stop_s = stopped_at.expect("full brake did not stop the bike");
        assert!(stop_s < 2.5, "stopped in {stop_s} s, wanted under 2.5 s");
        for _ in 0..20 {
            assert_eq!(ride.step(0.05, &push).speed_mps, 0.0);
        }
    }

    #[test]
    fn full_brake_on_steep_descent_holds_stopped() {
        let course = graded_line(50_000.0, -10.0);
        let mut ride = Ride::new(course, RiderProfile::default());
        let coast = TrainerSample::default();
        for _ in 0..800 {
            ride.step(0.05, &coast);
        }
        assert!(
            ride.telemetry().speed_mps >= 15.0,
            "speed {}",
            ride.telemetry().speed_mps
        );
        ride.set_brake(1.0);
        let push = sample(400);
        let mut saw_zero = false;
        for _ in 0..2_000 {
            let frame = ride.step(0.05, &push);
            if frame.speed_mps == 0.0 {
                saw_zero = true;
                break;
            }
        }
        assert!(saw_zero, "brake did not stop descent");
        for _ in 0..100 {
            assert_eq!(ride.step(0.05, &push).speed_mps, 0.0);
        }
    }

    #[test]
    fn partial_brake_decelerates_slower_than_full_brake() {
        let start_speed = || {
            let mut ride = Ride::new(flat_circle(60.0), RiderProfile::default());
            let push = sample(250);
            for _ in 0..500 {
                ride.step(0.05, &push);
            }
            ride.telemetry().speed_mps
        };
        let v0 = start_speed();
        let decel_over = |brake: f32| -> f32 {
            let mut ride = Ride::new(flat_circle(60.0), RiderProfile::default());
            let push = sample(250);
            for _ in 0..500 {
                ride.step(0.05, &push);
            }
            ride.set_brake(brake);
            let speed_before = ride.telemetry().speed_mps;
            for _ in 0..40 {
                ride.step(0.05, &push);
            }
            speed_before - ride.telemetry().speed_mps
        };
        let half = decel_over(0.5);
        let full = decel_over(1.0);
        assert!(v0 > 8.0);
        assert!(full > half, "full delta {full} vs half {half}");
        assert!(half > 0.0);
    }

    #[test]
    fn set_brake_sanitizes_non_finite_and_out_of_range() {
        let mut ride = Ride::new(flat_circle(20.0), RiderProfile::default());
        ride.set_brake(f32::NAN);
        assert_eq!(ride.brake(), 0.0);
        ride.set_brake(f32::INFINITY);
        assert_eq!(ride.brake(), 0.0);
        ride.set_brake(-0.5);
        assert_eq!(ride.brake(), 0.0);
        ride.set_brake(2.5);
        assert_eq!(ride.brake(), 1.0);
    }

    fn flat_loop_with_surface(surface: &str) -> Course {
        let radius = 80.0;
        let length = radius * std::f64::consts::TAU;
        let json = serde_json::json!({
            "name": "Surface loop",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}],
            "surfaces": [{"start_m": 0.0, "length_m": length, "surface": surface}]
        });
        Course::from_str(&json.to_string()).expect("surface loop")
    }

    fn settle_speed(course: Course, power_w: u16) -> f32 {
        let mut ride = Ride::new(course, RiderProfile::default());
        let sample_pwr = sample(power_w);
        for _ in 0..12_000 {
            ride.step(0.05, &sample_pwr);
        }
        ride.telemetry().speed_mps
    }

    #[test]
    fn gravel_surface_slower_than_smooth_at_same_power() {
        let smooth = settle_speed(flat_loop_with_surface("smooth"), 200);
        let gravel = settle_speed(flat_loop_with_surface("gravel"), 200);
        let cobbles = settle_speed(flat_loop_with_surface("cobblestones-hard"), 200);
        assert!(smooth > cobbles, "smooth {smooth} vs cobbles {cobbles}");
        assert!(cobbles > gravel, "cobbles {cobbles} vs gravel {gravel}");
        assert!(smooth > 8.0);
        assert!(gravel > 6.0);
    }

    #[test]
    fn rider_crr_unchanged_after_gravel_step() {
        let course = flat_loop_with_surface("gravel");
        let rider_before = RiderProfile::default();
        let mut ride = Ride::new(course, rider_before);
        for _ in 0..200 {
            ride.step(0.05, &sample(200));
        }
        assert_eq!(ride.rider().crr, rider_before.crr);
    }

    #[test]
    fn releasing_brake_restores_acceleration() {
        let mut ride = Ride::new(flat_circle(60.0), RiderProfile::default());
        let push = sample(300);
        for _ in 0..400 {
            ride.step(0.05, &push);
        }
        let cruise = ride.telemetry().speed_mps;
        ride.set_brake(1.0);
        for _ in 0..200 {
            ride.step(0.05, &push);
        }
        assert_eq!(ride.telemetry().speed_mps, 0.0);
        ride.set_brake(0.0);
        for _ in 0..100 {
            ride.step(0.05, &push);
        }
        assert!(
            ride.telemetry().speed_mps > cruise * 0.15,
            "speed after release {}",
            ride.telemetry().speed_mps
        );
    }
}
