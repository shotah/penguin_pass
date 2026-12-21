use super::imports::*;
use super::workout_plans;

impl super::Game {
    /// One simulation step: sample, integrate, publish.
    pub(crate) fn step_ride(&mut self, dt: f64) -> Telemetry {
        let sample = self.read_trainer_sample();
        let telemetry = self.integrate_ride(dt, &sample);
        self.publish_telemetry(&telemetry);
        telemetry
    }

    /// Latest keyboard reading.
    ///
    /// The session reads the active trainer inside [`Session::tick`]. This
    /// seam stays so a later source can still be inspected before the step.
    /// The value returned here is what the simulated rider would report.
    pub(crate) fn read_trainer_sample(&mut self) -> TrainerSample {
        self.keys.sample()
    }

    /// Integrate `dt` seconds. The session applies the real trainer sample,
    /// sends the scaled grade, and publishes to the dashboard.
    pub(crate) fn integrate_ride(&mut self, dt: f64, _sample: &TrainerSample) -> Telemetry {
        self.advance_fake(dt as f32);
        self.session_mut().tick(dt)
    }

    /// Remember the snapshot. The dashboard publish happens inside the session tick.
    pub(crate) fn publish_telemetry(&mut self, telemetry: &Telemetry) {
        self.last = *telemetry;
    }

    pub(crate) fn advance_fake(&self, dt: f32) {
        if let Some(hub) = &self.hub {
            hub.advance(dt);
        }
    }

    pub(crate) fn session(&self) -> &Session {
        self.session.as_ref().expect("session")
    }

    pub(crate) fn session_mut(&mut self) -> &mut Session {
        self.session.as_mut().expect("session")
    }

    pub(crate) fn settings_path(&self) -> &PathBuf {
        &self.launch.as_ref().expect("launch").settings_path
    }

    pub(crate) fn ensure_catalog_loaded(&mut self) {
        if self.catalog.is_none() {
            self.catalog = Some(Rc::new(crate::assets::Catalog::load()));
        }
    }

    pub(crate) fn ensure_workout_cache(&mut self) {
        if self.workout_cache_valid {
            return;
        }
        self.cached_workout_plans = workout_plans(self.settings_path());
        self.cached_workout_summaries = self.session().workouts();
        self.workout_cache_valid = true;
    }

    pub(crate) fn invalidate_workout_cache(&mut self) {
        self.workout_cache_valid = false;
        self.cached_workout_plans.clear();
        self.cached_workout_summaries.clear();
    }

    pub(crate) fn status_sentence(&self, telemetry: &Telemetry) -> String {
        let status = self.session().status();
        pp_view::hud::status_sentence(
            telemetry.elapsed_s,
            &status.line,
            &self.settings_warning,
            self.session().settings().last_trainer_id.is_none(),
        )
    }
}
