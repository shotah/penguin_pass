//! Personal-record celebration clock for the 3D overlay (Godot paints later).

/// Big spinning “PR” lettering.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PrEmblem {
    Letters,
    /// Yellow trophy with PR.
    Trophy,
}

/// How long the celebration stays on screen.
pub const DURATION_S: f32 = 3.0;

const ENTRANCE_S: f32 = 0.28;
const FADE_S: f32 = 0.45;
const SPIN_STEADY_RAD_PER_S: f32 = 0.72 * std::f32::consts::TAU;
const SPIN_BURST_RAD: f32 = 0.34 * std::f32::consts::TAU;
const SPIN_BURST_DECAY: f32 = 4.2;
const BOB_AMPLITUDE_M: f32 = 0.015;
const BOB_HZ: f32 = 1.4;
const EXIT_LIFT_M: f32 = 0.045;
const ENTRANCE_START_SCALE: f32 = 0.22;
const EXIT_END_SCALE: f32 = 0.86;

const fn srgb_byte(b: u8) -> f32 {
    b as f32 / 255.0
}

/// Glacier brand blue `#4FA8FF` (ramp-2 / powerup aero).
#[must_use]
pub const fn pr_blue_rgb() -> [f32; 3] {
    [srgb_byte(0x4F), srgb_byte(0xA8), srgb_byte(0xFF)]
}

/// Brand sun yellow `#FFD166`.
#[must_use]
pub const fn pr_yellow_rgb() -> [f32; 3] {
    [srgb_byte(0xFF), srgb_byte(0xD1), srgb_byte(0x66)]
}

/// Deep glacier blue `#2D76C4` (logo left letter bottom).
#[must_use]
pub const fn pr_blue_deep_rgb() -> [f32; 3] {
    [srgb_byte(0x2D), srgb_byte(0x76), srgb_byte(0xC4)]
}

/// Logo gold/amber `#F58624` (logo right letter mid).
#[must_use]
pub const fn pr_gold_rgb() -> [f32; 3] {
    [srgb_byte(0xF5), srgb_byte(0x86), srgb_byte(0x24)]
}

/// Deep alpine night-ink `#12203F` (trophy plinth and medallion backing).
#[must_use]
pub const fn pr_ink_rgb() -> [f32; 3] {
    [srgb_byte(0x12), srgb_byte(0x20), srgb_byte(0x3F)]
}

/// Crisp snow highlight `#F4F8FF` (metallic confetti glint).
#[must_use]
pub const fn pr_snow_rgb() -> [f32; 3] {
    [srgb_byte(0xF4), srgb_byte(0xF8), srgb_byte(0xFF)]
}

/// Running PR celebration: emblem choice, spin, pop-in scale, bob, and fade for the 3D layer.
#[derive(Clone, Copy, Debug)]
pub struct PrCelebration {
    remaining_s: f32,
    elapsed_s: f32,
    emblem: Option<PrEmblem>,
    next_emblem: PrEmblem,
    generation: u64,
}

impl Default for PrCelebration {
    fn default() -> Self {
        Self {
            remaining_s: 0.0,
            elapsed_s: 0.0,
            emblem: None,
            next_emblem: PrEmblem::Letters,
            generation: 0,
        }
    }
}

impl PrCelebration {
    /// Start or restart a celebration and advance the emblem alternation.
    pub fn trigger(&mut self) {
        self.emblem = Some(self.next_emblem);
        self.next_emblem = match self.next_emblem {
            PrEmblem::Letters => PrEmblem::Trophy,
            PrEmblem::Trophy => PrEmblem::Letters,
        };
        self.remaining_s = DURATION_S;
        self.elapsed_s = 0.0;
        self.generation = self.generation.wrapping_add(1);
    }

    /// Advance the clock. Non-finite or negative `dt_s` is ignored.
    pub fn tick(&mut self, dt_s: f32) {
        if !dt_s.is_finite() || dt_s < 0.0 {
            return;
        }
        if self.emblem.is_none() {
            return;
        }
        self.elapsed_s += dt_s;
        self.remaining_s -= dt_s;
        if self.remaining_s <= 0.0 {
            self.remaining_s = 0.0;
            self.emblem = None;
        }
    }

    /// Drop an in-flight celebration without advancing alternation.
    pub fn clear(&mut self) {
        self.remaining_s = 0.0;
        self.elapsed_s = 0.0;
        self.emblem = None;
    }

    /// Show one emblem for debug or tooling without changing [`Self::trigger`] alternation.
    pub fn preview(&mut self, emblem: PrEmblem) {
        self.emblem = Some(emblem);
        self.remaining_s = DURATION_S;
        self.elapsed_s = 0.0;
        self.generation = self.generation.wrapping_add(1);
    }

    /// Monotonic trigger counter so the renderer fires one burst per activation.
    #[must_use]
    pub fn generation(self) -> u64 {
        self.generation
    }

    #[must_use]
    pub fn active(self) -> bool {
        self.emblem.is_some()
    }

    #[must_use]
    pub fn emblem(self) -> Option<PrEmblem> {
        if self.active() { self.emblem } else { None }
    }

    #[must_use]
    pub fn elapsed_s(self) -> f32 {
        if self.active() { self.elapsed_s } else { 0.0 }
    }

    #[must_use]
    pub fn remaining_s(self) -> f32 {
        if self.active() {
            self.remaining_s.max(0.0)
        } else {
            0.0
        }
    }

    /// Brisk celebratory whip-in easing into a steady showcase turn (~2.5 turns over 3 s).
    #[must_use]
    pub fn spin_rad(self) -> f32 {
        if self.active() {
            let t = self.elapsed_s.max(0.0);
            t * SPIN_STEADY_RAD_PER_S + SPIN_BURST_RAD * (1.0 - (-t * SPIN_BURST_DECAY).exp())
        } else {
            0.0
        }
    }

    /// Springy pop-in overshoot at start, steady 1.0 hold, and subtle shrink during fade-out.
    #[must_use]
    pub fn scale(self) -> f32 {
        if !self.active() {
            return 0.0;
        }
        let entrance = if self.elapsed_s < ENTRANCE_S {
            let u = (self.elapsed_s / ENTRANCE_S).clamp(0.0, 1.0);
            let p = 1.0 - u;
            let back = 1.0 - p * p * (2.6 * p - 1.6);
            ENTRANCE_START_SCALE + (1.0 - ENTRANCE_START_SCALE) * back
        } else {
            1.0
        };
        let exit = if self.remaining_s < FADE_S {
            let fade = smoothstep((self.remaining_s / FADE_S).clamp(0.0, 1.0));
            EXIT_END_SCALE + (1.0 - EXIT_END_SCALE) * fade
        } else {
            1.0
        };
        entrance * exit
    }

    /// Subtle celebratory vertical float plus a gentle upward drift on fade-out, in metres.
    #[must_use]
    pub fn bob_m(self) -> f32 {
        if !self.active() {
            return 0.0;
        }
        let float_m = (self.elapsed_s * BOB_HZ * std::f32::consts::TAU).sin() * BOB_AMPLITUDE_M;
        let lift_m = if self.remaining_s < FADE_S {
            let fade = smoothstep((self.remaining_s / FADE_S).clamp(0.0, 1.0));
            EXIT_LIFT_M * (1.0 - fade)
        } else {
            0.0
        };
        float_m + lift_m
    }

    /// Holds at full strength, then eases out smoothly over the last [`FADE_S`] seconds.
    #[must_use]
    pub fn opacity(self) -> f32 {
        if !self.active() {
            return 0.0;
        }
        let rem = self.remaining_s;
        if rem >= FADE_S {
            1.0
        } else {
            smoothstep((rem / FADE_S).clamp(0.0, 1.0))
        }
    }
}

fn smoothstep(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn idle_is_inactive() {
        let c = PrCelebration::default();
        assert!(!c.active());
        assert_eq!(c.emblem(), None);
        assert_eq!(c.elapsed_s(), 0.0);
        assert_eq!(c.remaining_s(), 0.0);
        assert_eq!(c.opacity(), 0.0);
    }

    #[test]
    fn trigger_alternates_letters_trophy_letters() {
        let mut c = PrCelebration::default();
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Letters));
        c.tick(DURATION_S);
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Trophy));
        c.tick(DURATION_S);
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Letters));
    }

    #[test]
    fn tick_expires_after_duration() {
        let mut c = PrCelebration::default();
        c.trigger();
        c.tick(DURATION_S);
        assert!(!c.active());
        c.tick(1.0);
        assert!(!c.active());
    }

    #[test]
    fn retrigger_while_active_restarts_and_alternates() {
        let mut c = PrCelebration::default();
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Letters));
        c.tick(1.0);
        assert!(c.active());
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Trophy));
        assert_eq!(c.elapsed_s(), 0.0);
        assert_eq!(c.remaining_s(), DURATION_S);
    }

    #[test]
    fn clear_hides_celebration() {
        let mut c = PrCelebration::default();
        c.trigger();
        assert!(c.active());
        c.clear();
        assert!(!c.active());
        assert_eq!(c.emblem(), None);
    }

    #[test]
    fn colours_match_hex() {
        assert_eq!(
            pr_blue_rgb(),
            [srgb_byte(0x4F), srgb_byte(0xA8), srgb_byte(0xFF)]
        );
        assert_eq!(
            pr_yellow_rgb(),
            [srgb_byte(0xFF), srgb_byte(0xD1), srgb_byte(0x66)]
        );
        assert_eq!(
            pr_blue_deep_rgb(),
            [srgb_byte(0x2D), srgb_byte(0x76), srgb_byte(0xC4)]
        );
        assert_eq!(
            pr_gold_rgb(),
            [srgb_byte(0xF5), srgb_byte(0x86), srgb_byte(0x24)]
        );
        assert_eq!(
            pr_ink_rgb(),
            [srgb_byte(0x12), srgb_byte(0x20), srgb_byte(0x3F)]
        );
        assert_eq!(
            pr_snow_rgb(),
            [srgb_byte(0xF4), srgb_byte(0xF8), srgb_byte(0xFF)]
        );
    }

    #[test]
    fn generation_advances_on_trigger_and_preview() {
        let mut c = PrCelebration::default();
        assert_eq!(c.generation(), 0);
        c.trigger();
        assert_eq!(c.generation(), 1);
        c.trigger();
        assert_eq!(c.generation(), 2);
        c.preview(PrEmblem::Letters);
        assert_eq!(c.generation(), 3);
        c.clear();
        assert_eq!(c.generation(), 3);
    }

    #[test]
    fn scale_pops_in_holds_and_eases_out() {
        let mut c = PrCelebration::default();
        assert_eq!(c.scale(), 0.0);
        c.trigger();
        let start = c.scale();
        assert!(start > 0.1 && start < 0.5, "start scale {start}");
        c.tick(ENTRANCE_S * 0.6);
        assert!(c.scale() > 1.0, "pop-in overshoot {}", c.scale());
        c.tick(ENTRANCE_S * 0.5);
        assert!((c.scale() - 1.0).abs() < 1e-4, "hold scale {}", c.scale());
        c.tick(DURATION_S - ENTRANCE_S * 1.1 - FADE_S * 0.5);
        let exit = c.scale();
        assert!(exit > EXIT_END_SCALE && exit < 1.0, "exit scale {exit}");
    }

    #[test]
    fn spin_is_monotonic_and_bob_stays_bounded() {
        let mut c = PrCelebration::default();
        c.trigger();
        let mut prev_spin = c.spin_rad();
        for _ in 0..170 {
            c.tick(1.0 / 60.0);
            let spin = c.spin_rad();
            assert!(
                spin > prev_spin,
                "spin went backwards: {prev_spin} -> {spin}"
            );
            prev_spin = spin;
            let bob = c.bob_m();
            assert!(bob.is_finite() && bob.abs() <= BOB_AMPLITUDE_M + EXIT_LIFT_M + 1e-4);
        }
    }

    #[test]
    fn tick_ignores_bad_dt() {
        let mut c = PrCelebration::default();
        c.trigger();
        let rem = c.remaining_s();
        c.tick(f32::NAN);
        c.tick(f32::NEG_INFINITY);
        c.tick(-1.0);
        assert_eq!(c.remaining_s(), rem);
    }

    #[test]
    fn preview_shows_emblem_without_advancing_alternation() {
        let mut c = PrCelebration::default();
        c.preview(PrEmblem::Trophy);
        assert_eq!(c.emblem(), Some(PrEmblem::Trophy));
        c.clear();
        c.trigger();
        assert_eq!(c.emblem(), Some(PrEmblem::Letters));
    }

    #[test]
    fn opacity_fades_in_last_window() {
        let mut c = PrCelebration::default();
        c.trigger();
        assert_eq!(c.opacity(), 1.0);
        c.tick(DURATION_S - FADE_S);
        assert_eq!(c.opacity(), 1.0);
        c.tick(FADE_S * 0.5);
        assert!(c.opacity() > 0.0 && c.opacity() < 1.0);
    }
}
