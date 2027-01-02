//! Closed-course haze and distant-range formulas, plus easing for `H`.
//!
//! `H = max(D, R)` where `D` is View distance and `R` is the sightline
//! reach. See Step 13 in `docs/performance-decisions.md`.

use crate::planner::world_haze;

/// Ease applied `H` toward its target, in meters per second.
pub const HAZE_EASE_MPS: f32 = 300.0;

/// Write haze uniforms after `H` has moved this far, in meters.
pub const HAZE_WRITE_M: f32 = 8.0;

const HAZE_END_FLOOR_M: f32 = 420.0;
const HAZE_END_SCALE: f32 = 1.40;
const HAZE_START_SCALE: f32 = 0.56;
const HAZE_START_CAP: f32 = 0.78;
const RANGE_SCALE: f32 = 1.45;
const RANGE_FLOOR_M: f32 = 768.0;
const RANGE_PAD_M: f32 = 256.0;
const SETTLED_M: f32 = 0.01;

/// Closed-course terrain haze for applied `H` in meters.
///
/// Matches today's `apply_live_view_distance` formulas with `H` in place of
/// View distance: `end = (h × 1.40).min(world_haze(r).1).max(420)`,
/// `start = (end × 0.56).min(h × 0.78)`.
#[must_use]
pub fn closed_haze(h_m: f32, haze_radius_m: f32) -> (f32, f32) {
    let (_, base_end) = world_haze(haze_radius_m);
    let haze_end = (h_m * HAZE_END_SCALE).min(base_end).max(HAZE_END_FLOOR_M);
    let haze_start = (haze_end * HAZE_START_SCALE).min(h_m * HAZE_START_CAP);
    (haze_start, haze_end)
}

/// Proxy and distant-road visibility range for applied `H` in meters.
#[must_use]
pub fn distant_range(h_m: f32) -> f32 {
    (RANGE_SCALE * h_m).max(RANGE_FLOOR_M) + RANGE_PAD_M
}

/// Eases closed-course `H` and reports when haze uniforms or node range change.
#[derive(Debug, Clone)]
pub struct HazeEase {
    haze_radius_m: f32,
    current_h: f32,
    target_h: f32,
    last_written_h: Option<f32>,
    applied_range: Option<f32>,
    primed: bool,
}

impl HazeEase {
    /// Ease state for a world with the given haze radius.
    #[must_use]
    pub fn new(haze_radius_m: f32) -> Self {
        Self {
            haze_radius_m,
            current_h: 0.0,
            target_h: 0.0,
            last_written_h: None,
            applied_range: None,
            primed: false,
        }
    }

    /// Set `H = max(D, R)`. The first target snaps.
    pub fn set_target(&mut self, d_m: f32, r_m: f32) {
        let target = d_m.max(r_m);
        self.target_h = target;
        if !self.primed {
            self.current_h = target;
            self.primed = true;
        }
    }

    /// Move current `H` toward the target at [`HAZE_EASE_MPS`].
    pub fn step(&mut self, dt_s: f32) {
        if !self.primed {
            return;
        }
        let delta = self.target_h - self.current_h;
        let max_step = HAZE_EASE_MPS * dt_s.max(0.0);
        if delta.abs() <= max_step {
            self.current_h = self.target_h;
        } else {
            self.current_h += max_step.copysign(delta);
        }
    }

    /// Jump current `H` to the target. Used by `flush_window`.
    pub fn snap(&mut self) {
        if self.primed {
            self.current_h = self.target_h;
        }
    }

    /// Current eased `H`, in meters.
    #[must_use]
    pub fn current_h(&self) -> f32 {
        self.current_h
    }

    /// Target `H`, in meters.
    #[must_use]
    pub fn target_h(&self) -> f32 {
        self.target_h
    }

    /// Haze start and end for the current `H`.
    #[must_use]
    pub fn haze(&self) -> (f32, f32) {
        closed_haze(self.current_h, self.haze_radius_m)
    }

    /// True when haze uniforms should be written.
    ///
    /// Writes after `H` has moved at least [`HAZE_WRITE_M`] since the last
    /// write, or when easing has reached the target and `H` still differs
    /// from the last write.
    #[must_use]
    pub fn should_write_uniforms(&self) -> bool {
        if !self.primed {
            return false;
        }
        let Some(last) = self.last_written_h else {
            return true;
        };
        let moved = (self.current_h - last).abs();
        if moved >= HAZE_WRITE_M {
            return true;
        }
        self.settled() && moved > SETTLED_M
    }

    /// Record that haze uniforms were written for the current `H`.
    pub fn mark_uniforms_written(&mut self) {
        self.last_written_h = Some(self.current_h);
    }

    /// Range to apply now.
    ///
    /// While easing, grow immediately to `distant_range(max(current, target))`
    /// and keep a larger applied range until `H` settles. Once settled, use
    /// the current `H` so a lower target can shrink the range.
    #[must_use]
    pub fn pending_range(&self) -> f32 {
        if self.settled() {
            return distant_range(self.current_h);
        }
        let needed = distant_range(self.current_h.max(self.target_h));
        match self.applied_range {
            Some(applied) if applied >= needed => applied,
            _ => needed,
        }
    }

    /// True when the node visibility range should change.
    #[must_use]
    pub fn should_update_range(&self) -> bool {
        if !self.primed {
            return false;
        }
        self.applied_range
            .is_none_or(|applied| (self.pending_range() - applied).abs() > SETTLED_M)
    }

    /// Record that the node visibility range was applied.
    pub fn mark_range_applied(&mut self) {
        self.applied_range = Some(self.pending_range());
    }

    fn settled(&self) -> bool {
        (self.current_h - self.target_h).abs() <= SETTLED_M
    }
}

#[cfg(test)]
#[path = "haze_tests.rs"]
mod tests;
