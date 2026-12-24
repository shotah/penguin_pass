//! Text for fish, segments, the ghost, powerups, and badges.

/// Fish counter beside the lane hint. A combo of 1 is just the total.
#[must_use]
pub fn fish_counter(count: u32, combo: u32) -> String {
    if combo > 1 {
        format!("{count}  x{combo}")
    } else {
        format!("{count}")
    }
}

/// `m:ss` for a segment clock. Absurd values are an em dash (24 h cap).
#[must_use]
pub fn segment_clock(seconds: f64) -> String {
    if sane_seconds(seconds).is_none() {
        return crate::format::MISSING.to_owned();
    }
    crate::format::format_clock(seconds)
}

/// Split against the best. Positive `split_s` means the rider is ahead.
///
/// `None` is the first attempt. The bool is true when the rider is ahead.
#[must_use]
pub fn split_text(split_s: Option<f64>) -> (String, bool) {
    let Some(split) = split_s else {
        return ("first try".to_owned(), true);
    };
    if !split.is_finite() {
        return ("—".to_owned(), true);
    }
    let ahead = split >= 0.0;
    let text = format!(
        "{}{}",
        if ahead { "-" } else { "+" },
        segment_clock(split.abs())
    );
    (text, ahead)
}

/// Ghost chip. Positive gap means the rider is ahead.
#[must_use]
pub fn ghost_chip(gap_m: f32, gap_s: f32) -> String {
    if gap_m.is_finite() && gap_m.abs() >= 8.0 {
        let sign = if gap_m >= 0.0 { "+" } else { "−" };
        format!("Ghost  {sign}{:.0} m", gap_m.abs())
    } else if gap_s.is_finite() {
        let sign = if gap_s >= 0.0 { "+" } else { "−" };
        format!("Ghost  {sign}{:.0} s", gap_s.abs())
    } else {
        "Ghost".to_owned()
    }
}

/// Name drawn on the powerup slot.
#[must_use]
pub fn powerup_name(kind: &str) -> &'static str {
    match kind {
        "feather" | "Feather" => "Feather",
        "aero" | "Aero" => "Aero",
        "burst" | "Burst" => "Burst",
        _ => "Powerup",
    }
}

/// Primary sRGB accent colour for a powerup code (`1` Feather, `2` Aero, `3` Burst).
///
/// Values follow the `docs/ui.md` palette (`good`, `ramp-2`, `sun`).
#[must_use]
pub const fn powerup_accent_rgb(kind: u8) -> [f32; 3] {
    match kind {
        1 => [0.239, 0.839, 0.549], // #3DD68C (good)
        2 => [0.310, 0.659, 1.000], // #4FA8FF (ramp-2)
        _ => [1.000, 0.820, 0.400], // #FFD166 (sun)
    }
}

/// Secondary sRGB highlight colour paired with [`powerup_accent_rgb`].
#[must_use]
pub const fn powerup_secondary_rgb(kind: u8) -> [f32; 3] {
    match kind {
        1 => [0.831, 1.000, 0.914], // pale airy mint
        2 => [0.863, 0.937, 1.000], // crisp ice
        _ => [0.941, 0.541, 0.294], // #F08A4B (ember)
    }
}

/// One frame's visual parameters for an active powerup boost.
///
/// Consumed by the under-HUD edge shader, the 3D slipstream ribbons on the
/// rider, and the camera's subtle FOV kick.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BoostVisual {
    /// `1` Feather, `2` Aero, `3` Burst, `0` none.
    pub kind: u8,
    /// Primary sRGB accent colour.
    pub accent_rgb: [f32; 3],
    /// Secondary sRGB highlight colour.
    pub secondary_rgb: [f32; 3],
    /// Overall strength, `0.0` (off) to `1.0` (full).
    pub intensity: f32,
    /// Brief activation surge, `1.0` on trigger decaying smoothly to `0.0`.
    pub pulse: f32,
    /// Monotonic animation clock in seconds.
    pub phase_s: f32,
    /// Subtle additive camera FOV offset, in degrees.
    pub fov_boost_deg: f32,
    /// Max outer-edge vignette opacity when `intensity == 1.0`.
    pub vignette_alpha: f32,
    /// Max periphery speed/updraft streak opacity when `intensity == 1.0`.
    pub streak_alpha: f32,
    /// Shader flow speed multiplier.
    pub flow_speed: f32,
}

impl Default for BoostVisual {
    fn default() -> Self {
        Self {
            kind: 0,
            accent_rgb: powerup_accent_rgb(0),
            secondary_rgb: powerup_secondary_rgb(0),
            intensity: 0.0,
            pulse: 0.0,
            phase_s: 0.0,
            fov_boost_deg: 0.0,
            vignette_alpha: 0.0,
            streak_alpha: 0.0,
            flow_speed: 1.0,
        }
    }
}

impl BoostVisual {
    /// True when the visual is faint enough to skip drawing completely.
    #[must_use]
    pub fn is_visible(&self) -> bool {
        self.kind != 0 && self.intensity > 0.002
    }
}

/// Smooths powerup boost visuals across activation, running, and expiry.
#[derive(Clone, Copy, Debug, Default)]
pub struct BoostVisualState {
    intensity: f32,
    pulse: f32,
    phase_s: f32,
    last_kind: u8,
    was_active: bool,
}

impl BoostVisualState {
    /// Clear all active visual state immediately (course switch or restart).
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    /// Advance the boost visual by `dt_s`.
    ///
    /// `kind` is `1` Feather, `2` Aero, `3` Burst, `0` none. `fill` is the
    /// remaining fraction `0.0..=1.0`. A non-positive `dt_s` snaps cleanly.
    pub fn step(&mut self, kind: u8, active: bool, fill: f32, dt_s: f64) -> BoostVisual {
        let valid_kind = matches!(kind, 1..=3);
        let active = active && valid_kind;
        let fill = if fill.is_finite() {
            fill.clamp(0.0, 1.0)
        } else {
            0.0
        };

        if active {
            if !self.was_active || kind != self.last_kind {
                self.pulse = if dt_s > 0.0 { 1.0 } else { 0.0 };
            }
            self.last_kind = kind;
        }
        self.was_active = active;

        let target = if active {
            // Soften slightly in the final 12% of the timer so expiry feels gentle.
            (fill / 0.12).clamp(0.40, 1.0)
        } else {
            0.0
        };

        if dt_s <= 0.0 || !dt_s.is_finite() {
            self.intensity = target;
            self.pulse = 0.0;
        } else {
            let dt = (dt_s as f32).min(0.25);
            let tau = if target > self.intensity { 0.14 } else { 0.28 };
            let blend = 1.0 - (-dt / tau).exp();
            self.intensity += (target - self.intensity) * blend;
            if self.intensity < 0.001 && !active {
                self.intensity = 0.0;
            }
            self.pulse *= (-dt / 0.28).exp();
            if self.pulse < 0.001 {
                self.pulse = 0.0;
            }
            self.phase_s = (self.phase_s + dt) % 1000.0;
        }

        if self.intensity <= 0.001 && !active {
            self.last_kind = 0;
            return BoostVisual::default();
        }

        let shown_kind = self.last_kind;
        let (base_fov, pulse_fov, vignette_alpha, streak_alpha, flow_speed) = match shown_kind {
            1 => (1.6, 0.4, 0.08, 0.17, 0.95),
            2 => (3.8, 0.9, 0.10, 0.20, 1.75),
            3 => (6.0, 1.4, 0.13, 0.27, 2.60),
            _ => (0.0, 0.0, 0.0, 0.0, 1.0),
        };

        BoostVisual {
            kind: shown_kind,
            accent_rgb: powerup_accent_rgb(shown_kind),
            secondary_rgb: powerup_secondary_rgb(shown_kind),
            intensity: self.intensity.clamp(0.0, 1.0),
            pulse: self.pulse.clamp(0.0, 1.0),
            phase_s: self.phase_s,
            fov_boost_deg: base_fov * self.intensity + pulse_fov * self.pulse,
            vignette_alpha,
            streak_alpha,
            flow_speed,
        }
    }
}

/// `current / target` for a badge that is still open.
#[must_use]
pub fn badge_progress(current: f64, target: f64) -> String {
    if !current.is_finite() || !target.is_finite() || target <= 0.0 {
        return "—".to_owned();
    }
    let frac = (current / target).clamp(0.0, 1.0);
    format!("{:.0}%", frac * 100.0)
}

fn sane_seconds(seconds: f64) -> Option<u64> {
    if !seconds.is_finite() || seconds < 0.0 || seconds > 60.0 * 60.0 * 24.0 {
        return None;
    }
    Some(seconds.round() as u64)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_fish_counter_shows_a_combo_only_after_the_first() {
        assert_eq!(fish_counter(3, 1), "3");
        assert_eq!(fish_counter(12, 4), "12  x4");
    }

    #[test]
    fn a_split_ahead_is_green_and_a_first_try_has_no_gap() {
        assert_eq!(split_text(Some(5.0)), ("-0:05".to_owned(), true));
        assert_eq!(split_text(Some(-3.0)), ("+0:03".to_owned(), false));
        assert_eq!(split_text(None), ("first try".to_owned(), true));
        assert_eq!(segment_clock(12.0 * 60.0 + 41.0), "12:41");
    }

    #[test]
    fn ghost_and_badge_text_stay_plain() {
        assert_eq!(ghost_chip(12.4, 1.0), "Ghost  +12 m");
        assert_eq!(ghost_chip(-2.0, -3.2), "Ghost  −3 s");
        assert_eq!(powerup_name("Aero"), "Aero");
        assert_eq!(badge_progress(25.0, 100.0), "25%");
        assert_eq!(badge_progress(f64::NAN, 10.0), "—");
    }

    #[test]
    fn boost_visual_snaps_on_zero_dt_and_distinguishes_kinds() {
        let mut state = BoostVisualState::default();
        let feather = state.step(1, true, 1.0, 0.0);
        let aero = state.step(2, true, 1.0, 0.0);
        let burst = state.step(3, true, 1.0, 0.0);
        assert!(feather.is_visible());
        assert!(aero.is_visible());
        assert!(burst.is_visible());
        assert!(feather.fov_boost_deg < aero.fov_boost_deg);
        assert!(aero.fov_boost_deg < burst.fov_boost_deg);
        assert!(feather.flow_speed < aero.flow_speed);
        assert!(aero.flow_speed < burst.flow_speed);
        assert_ne!(feather.accent_rgb, aero.accent_rgb);
        assert_ne!(aero.accent_rgb, burst.accent_rgb);
    }

    #[test]
    fn boost_visual_ramps_pulses_and_preserves_kind_while_fading_out() {
        let mut state = BoostVisualState::default();
        let first = state.step(2, true, 1.0, 0.05);
        assert!(first.intensity > 0.0 && first.intensity < 1.0);
        assert!(first.pulse > 0.5);
        for _ in 0..30 {
            let _ = state.step(2, true, 0.8, 0.05);
        }
        let steady = state.step(2, true, 0.8, 0.05);
        assert!(steady.intensity > 0.98);
        assert!(steady.pulse < 0.05);

        // Expiry fades out while keeping Aero's colour until invisible.
        let fading = state.step(0, false, 0.0, 0.10);
        assert!(fading.is_visible());
        assert_eq!(fading.kind, 2);
        assert_eq!(fading.accent_rgb, powerup_accent_rgb(2));

        for _ in 0..60 {
            let _ = state.step(0, false, 0.0, 0.05);
        }
        let off = state.step(0, false, 0.0, 0.05);
        assert!(!off.is_visible());
        assert_eq!(off.kind, 0);
        assert_eq!(off.fov_boost_deg, 0.0);
    }

    #[test]
    fn boost_visual_softens_near_end_of_timer() {
        let mut state = BoostVisualState::default();
        let full = state.step(3, true, 0.8, 0.0);
        let tail = state.step(3, true, 0.04, 0.0);
        assert!(tail.intensity < full.intensity);
        assert!(tail.intensity >= 0.39);
    }
}
