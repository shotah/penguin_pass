#![allow(missing_docs)]

use super::*;

impl Session {
    /// Allow segment records, arcade, coach, and FIT files from the simulated rider.
    ///
    /// Default is off so keyboard course previews do not overwrite real-trainer progress.
    pub fn set_track_simulated(&mut self, track: bool) {
        self.track_simulated = track;
    }

    pub fn nudge_sim_power(&mut self, steps: i32) {
        if self.using_trainer {
            return;
        }
        let delta = steps.saturating_mul(i32::from(SIM_POWER_STEP_W));
        let next = i32::from(self.sim_power_w).saturating_add(delta);
        let clamped = next.clamp(0, i32::from(SIM_POWER_MAX_W));
        self.sim_power_w = u16::try_from(clamped).unwrap_or(SIM_POWER_MAX_W);
        self.apply_sim_power();
    }

    /// Set the simulated target power, in watts, clamped to `0..=`[`SIM_POWER_MAX_W`].
    ///
    /// Cadence follows the same rule as [`Session::nudge_sim_power`]. Ignored
    /// while a real trainer is the active source, including while that
    /// trainer's link is down.
    pub fn set_sim_power(&mut self, watts: u16) {
        if self.using_trainer {
            return;
        }
        self.sim_power_w = watts.min(SIM_POWER_MAX_W);
        self.apply_sim_power();
    }

    /// Brake amount for later ride steps, as a fraction of full braking.
    ///
    /// Forwards to [`Ride::set_brake`](pp_course::Ride::set_brake).
    pub fn set_brake(&mut self, amount: f32) {
        self.ride.set_brake(amount);
    }

    /// Brake amount on the active ride.
    #[must_use]
    pub fn brake(&self) -> f32 {
        self.ride.brake()
    }

    /// True when any braking is applied on the active ride.
    #[must_use]
    pub fn is_braking(&self) -> bool {
        self.ride.brake() > 0.0
    }

    /// Simulated target power, in watts. Unchanged while a real trainer is active.
    #[must_use]
    pub fn sim_power_w(&self) -> u16 {
        self.sim_power_w
    }

    /// Current Zwift virtual gear (`1`..=`24`).
    #[must_use]
    pub fn virtual_gear(&self) -> u8 {
        self.virtual_gear
    }

    /// True when trainer control is on and the link reports Zwift `0xFC82` gear
    /// writes.
    #[must_use]
    pub fn virtual_shifting_available(&self) -> bool {
        self.settings.control_trainer
            && self
                .trainer
                .as_ref()
                .is_some_and(|trainer| trainer.supports_virtual_shifting())
    }

    /// Shift virtual gear by `delta` when [`Self::virtual_shifting_available`].
    ///
    /// Returns the new gear after clamping, or `None` when shifting is not
    /// available.
    pub fn shift_virtual_gear(&mut self, delta: i8) -> Option<u8> {
        if !self.virtual_shifting_available() {
            return None;
        }
        let next = (self.virtual_gear as i16 + i16::from(delta))
            .clamp(i16::from(MIN_VIRTUAL_GEAR), i16::from(MAX_VIRTUAL_GEAR))
            as u8;
        self.set_virtual_gear(next)
    }

    /// Set virtual gear to `gear` when [`Self::virtual_shifting_available`].
    ///
    /// Clamps to `1..=24`. Returns the gear after clamping, or `None` when
    /// shifting is not available.
    pub fn set_virtual_gear(&mut self, gear: u8) -> Option<u8> {
        if !self.virtual_shifting_available() {
            return None;
        }
        let next = gear.clamp(MIN_VIRTUAL_GEAR, MAX_VIRTUAL_GEAR);
        self.virtual_gear = next;
        if let Some(trainer) = self.trainer.as_mut() {
            let _ = trainer.send(TrainerCommand::SetVirtualGear { gear: next });
        }
        Some(next)
    }
}
