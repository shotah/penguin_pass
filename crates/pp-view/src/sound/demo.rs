use super::director::SoundEvent;
use super::mix::{Ambience, RideInput};

/// Scripted ride used by the capture: pedal, sprint, coast, pause.
#[derive(Clone, Debug)]
pub struct Demo {
    /// Seconds since the script started.
    pub t: f32,
    fish_sent: bool,
}

impl Demo {
    /// Start at the pedal.
    #[must_use]
    pub fn new() -> Self {
        Self {
            t: 0.0,
            fish_sent: false,
        }
    }

    /// The scripted state, and a fish once the coast has begun.
    pub fn advance(&mut self, dt: f32) -> (RideInput, Option<SoundEvent>) {
        let dt = if dt.is_finite() { dt.max(0.0) } else { 0.0 };
        let previous = self.t;
        self.t += dt;
        let event = if !self.fish_sent && previous < 5.2 && self.t >= 5.2 {
            self.fish_sent = true;
            Some(SoundEvent::Fish {
                golden: false,
                combo: 3,
            })
        } else {
            None
        };
        (demo_input(self.t), event)
    }
}

impl Default for Demo {
    fn default() -> Self {
        Self::new()
    }
}

/// The ride state at `t` seconds into [`Demo`].
#[must_use]
pub fn demo_input(t: f32) -> RideInput {
    if t < 2.5 {
        ride(6.0, Some(80.0), 160.0, 3, Some(130), 3.0, 40.0, false)
    } else if t < 4.5 {
        ride(11.0, Some(105.0), 420.0, 6, Some(168), 6.0, 90.0, false)
    } else if t < 7.5 {
        ride(14.0, Some(0.0), 0.0, 1, Some(150), -8.0, 140.0, false)
    } else {
        ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 140.0, true)
    }
}

/// Length of [`Demo`], in seconds.
pub const DEMO_SECS: f32 = 9.0;

#[allow(clippy::too_many_arguments)]
pub(crate) fn ride(
    speed_mps: f32,
    cadence_rpm: Option<f32>,
    power_w: f32,
    zone: u8,
    heart_bpm: Option<u8>,
    grade_pct: f32,
    elevation_m: f32,
    paused: bool,
) -> RideInput {
    RideInput {
        speed_mps,
        cadence_rpm,
        power_w,
        zone,
        heart_bpm,
        grade_pct,
        elevation_m,
        theme: Ambience::Alpine,
        wind_loop_id: String::new(),
        extra_loop_id: String::new(),
        riding: true,
        paused,
        breathing: true,
        water_proximity: 0.0,
        crowd_proximity: 0.0,
    }
}
