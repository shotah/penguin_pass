#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn summary(&self) -> crate::stats::RideSummary {
        let mut summary = self.stats.summary(&self.ride.telemetry());
        let (fish, best_combo, segments) = self.play_state.summary_bits();
        summary.fish = fish;
        summary.best_combo = best_combo;
        summary.segments = segments;
        summary.workout_result = self.group.workout_result();
        summary.strava_uploaded = self.group.strava_uploaded();
        summary.decoupling_pct = self.coach.decoupling_pct();
        summary.heart_zone_s = summary
            .average_heart_rate_bpm
            .and_then(|_| self.coach.heart_zone_s(self.effective_heart_profile()));
        summary.suggested_ftp_w = self
            .persist_ride_progress()
            .then(|| self.coach.suggested_ftp_w())
            .flatten();
        summary
    }

    /// Segments, the ghost, fish, and the powerup slot for this frame.
    #[must_use]
    pub fn play(&self) -> crate::play::PlayView {
        let frame = self.ride.telemetry();
        let mut view = self
            .play_state
            .view(self.effective_arcade(), self.settings.ghost, &frame);
        let power_w = frame.power_w;
        let player = self.player_input(&frame, power_w);
        view.bots = self.view_bots();
        view.draft_saving_pct = self.draft_saving(&player);
        view.workout = self.group.workout_view();
        view.workout_profile = self.group.workout_profile();
        view.workout_erg_w = self.group.erg_w();
        view
    }

    /// Lane the rider is in, from `0.0` to `7.0`. The game calls this every frame.
    ///
    /// `0.0` is the left asphalt edge and `7.0` is the right asphalt edge.
    /// A fish is collected when this value is within half a slot of the fish.
    /// Non-finite values are ignored.
    pub fn set_lane_position(&mut self, slot: f32) {
        self.play_state.set_lane(slot);
    }

    /// Start the powerup held in the slot.
    ///
    /// Does nothing when the slot is empty or arcade mode is off. The effect
    /// changes the physics for its duration and does not change trainer grade,
    /// recorded watts, or the FIT power channel.
    pub fn activate_powerup(&mut self) {
        if !self.effective_powerups() {
            return;
        }
        if let Some(kind) = self.play_state.activate() {
            self.events.push(RideEvent::PowerupActivated { kind });
        }
    }

    /// Lifetime rides, badges, and unlocked kits.
    #[must_use]
    pub fn profile(&self) -> crate::play::ProfileView {
        self.play_state.profile_view()
    }

    /// Every stored course from the loaded `records.toml`, sorted by key.
    #[must_use]
    pub fn stored_records(&self) -> Vec<pp_segments::StoredCourse> {
        self.play_state.stored_records()
    }

    /// Built-in workouts, then any `.zwo` files beside the settings.
    #[must_use]
    pub fn workouts(&self) -> Vec<crate::play::WorkoutSummary> {
        Group::workouts(self.bundle_dir().as_deref())
    }

    /// The workout selected for the next ride, if one is selected.
    #[must_use]
    pub fn selected_workout_id(&self) -> Option<&str> {
        self.group.selected_workout_id()
    }

    /// Select a workout, or `None` for a free ride.
    ///
    /// An unknown id is ignored. The runner reloads from the start.
    pub fn select_workout(&mut self, id: Option<&str>) {
        let dir = self.bundle_dir();
        let peaks = &self.coach.profile.peaks;
        self.group
            .select(id, dir.as_deref(), self.settings.ftp_w, peaks);
    }

    /// Select the Ramp test and load Tuning Loop for an FTP test.
    ///
    /// Godot still reloads the world through the course picker path. This
    /// method is the session half: workout id and course choice.
    pub fn start_ftp_test(&mut self) {
        self.select_workout(Some(crate::play::FTP_TEST_WORKOUT_ID));
        let choice = CourseChoice::json_route(crate::play::FTP_TEST_ROUTE_ID);
        if self.course_choice() != &choice {
            let _ = self.set_course(choice);
        }
    }

    /// Scale workout targets by this percent, clamped to `-25..=25`.
    ///
    /// A ramp test ignores the nudge.
    pub fn set_workout_bias(&mut self, percent: i8) {
        self.group.set_bias(percent);
    }

    /// End the current workout step and start the next one.
    pub fn skip_workout_step(&mut self) {
        let (events, erg) = self.group.skip();
        for event in &events {
            if matches!(event, RideEvent::WorkoutFinished { .. }) {
                self.maybe_advance_training_plan();
            }
        }
        for event in events {
            self.events.push(event);
        }
        self.apply_erg(erg);
    }

    /// Store a ramp-test FTP and save settings when a settings path is known.
    pub fn accept_ramp_ftp(&mut self, ftp_w: u16) {
        self.settings.ftp_w = ftp_w;
        self.settings = self.settings.normalized();
        self.ride.set_rider(self.settings.rider_profile());
        if let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
    }

    /// Coaching snapshot: peaks, critical power, phenotype, and W′ balance.
    #[must_use]
    pub fn coach_snapshot(&self) -> CoachSnapshot {
        let heart = self.effective_heart_profile();
        self.coach.snapshot(heart, self.settings.ftp_w)
    }

    /// Current W′ balance fraction (`0.0..=1.0`), without cloning ride history.
    #[must_use]
    pub fn w_prime_fraction(&self) -> f32 {
        self.coach.w_prime_fraction()
    }

    /// Heart profile with observed max heart rate as a fallback.
    #[must_use]
    pub fn effective_heart_profile(&self) -> HeartProfile {
        self.coach
            .effective_heart_profile(self.settings.heart_profile())
    }

    /// Personalized heart-rate zone for `bpm`.
    #[must_use]
    pub fn heart_zone(&self, bpm: u8) -> Option<HeartZone> {
        zones::heart_zone(bpm, self.effective_heart_profile())
    }

    /// Select a structured training plan, or clear the plan when `plan_id` is `None`.
    pub fn select_training_plan(&mut self, plan_id: Option<&str>) {
        self.coach.select_plan(plan_id);
    }

    /// Mark a session index complete on the active plan.
    pub fn mark_plan_session_done(&mut self, index: usize) {
        self.coach.mark_plan_session_done(index);
    }

    /// Point Strava at these origins. Tests use a local server.
    ///
    /// Nothing is opened until a settings path or rides directory is set.
    pub fn set_strava_endpoints(&mut self, endpoints: pp_strava::Endpoints) {
        self.group.set_endpoints(endpoints);
        if let Some(dir) = self.bundle_dir() {
            self.group.ensure_strava(&dir);
        }
    }

    /// What the Strava menu can show without waiting.
    #[must_use]
    pub fn strava_state(&self) -> pp_strava::StravaState {
        self.group.strava_state()
    }

    /// Start the Strava login. The string is the page to open.
    ///
    /// `None` when no settings directory is configured.
    pub fn begin_strava_connect(&mut self) -> Option<String> {
        self.group.begin_strava_connect()
    }

    /// Stop a Strava login that is in progress.
    pub fn cancel_strava_connect(&mut self) {
        self.group.cancel_strava_connect();
    }

    /// Forget the Strava login and keep the application keys.
    pub fn disconnect_strava(&mut self) {
        self.group.disconnect_strava();
    }

    /// Upload the last saved FIT file, if there is one and it has not been sent.
    pub fn upload_last_ride_to_strava(&mut self) {
        if !self.last_saved_ride_strava_eligible {
            return;
        }
        let Some(path) = self.last_saved_ride.clone() else {
            return;
        };
        let name = self.ride.name().to_owned();
        self.group.upload_file(&path, &name, false);
    }

    /// Whether saved rides from a connected trainer in this process may upload to Strava.
    ///
    /// Godot clears this for `--fake-trainer` and `--no-bluetooth`. Session tests that
    /// install a [`TrainerFactory`] stand-in keep the default (`true`).
    pub fn set_trainer_source_real(&mut self, real: bool) {
        self.trainer_source_real = real;
    }

    /// Whether this process may open a Bluetooth heart-rate strap link.
    ///
    /// `--no-bluetooth` clears this. `--fake-trainer` keeps it so the simulated
    /// strap factory can run.
    pub fn set_heart_radio_enabled(&mut self, enabled: bool) {
        self.heart_radio_enabled = enabled;
        if !enabled {
            self.disconnect_heart();
            self.heart_factory = None;
        }
    }

    /// Whether Bluetooth strap discovery may run in this process.
    #[must_use]
    pub fn heart_radio_enabled(&self) -> bool {
        self.heart_radio_enabled
    }

    /// Freeze the ride and the summary, and ease a controlled trainer to flat.
    ///
    /// Later [`Session::tick`] calls publish the frozen telemetry and do not
    /// move the bike until [`Session::restart`].
    pub fn end_ride(&mut self) {
        if self.ride_ended {
            return;
        }
        self.together_leave();
        self.stats.finish();
        let persist = self.persist_ride_progress();
        self.finish_play();
        let _ =
            self.coach
                .finish_ride(self.settings.ftp_w, persist, self.effective_heart_profile());
        if persist && self.group.workout_result().is_some() {
            self.maybe_advance_training_plan();
        }
        let summary = self.summary();
        if persist && (summary.moving_s >= 60.0 || summary.distance_m >= 500.0) {
            let peaks = self.coach.ride_peaks();
            let tss = summary
                .workout_result
                .as_ref()
                .and_then(|w| {
                    estimate_tss(
                        f64::from(w.completed_s),
                        w.average_power_w,
                        self.settings.ftp_w,
                    )
                })
                .or_else(|| {
                    estimate_tss(
                        summary.moving_s,
                        summary.average_power_w,
                        self.settings.ftp_w,
                    )
                });
            let efficiency_factor = summary
                .average_heart_rate_bpm
                .filter(|hr| *hr >= 60.0 && summary.average_power_w > 0.0)
                .map(|hr| summary.average_power_w / hr);
            let entry = RideLogEntry {
                date: crate::play::local_date_iso(),
                course: self.ride.name().to_owned(),
                moving_s: summary.moving_s,
                distance_m: summary.distance_m,
                ascent_m: summary.ascent_m,
                average_power_w: summary.average_power_w,
                max_power_w: summary.max_power_w,
                average_heart_rate_bpm: summary.average_heart_rate_bpm,
                max_heart_rate_bpm: summary.max_heart_rate_bpm,
                heart_zone_s: summary.heart_zone_s,
                tss,
                efficiency_factor,
                decoupling_pct: summary.decoupling_pct,
                peak_5s_w: peaks.peak_5s_w,
                peak_1m_w: peaks.peak_1m_w,
                peak_5m_w: peaks.peak_5m_w,
                peak_20m_w: peaks.peak_20m_w,
            };
            self.coach.record_ride(entry);
        }
        if persist {
            self.coach.save_if_dirty();
        }
        self.ride_ended = true;
        self.phase = RidePhase::Ended;
        self.send_flat_grade();
        self.trace.flush();
        self.save_ride();
    }

    /// Whether [`Session::end_ride`] is in effect.
    #[must_use]
    pub fn ride_ended(&self) -> bool {
        self.phase == RidePhase::Ended
    }

    pub(in crate::session) fn open_play(&mut self) {
        let choice = self.choice.clone();
        let arcade = self.effective_arcade();
        let count = self.peloton_count();
        let ftp_w = self.settings.ftp_w;
        let dir = self.bundle_dir();
        if let Some(course) = self.ride.course() {
            let reversed = course.is_reversed();
            self.play_state.open(course, &choice, arcade, reversed);
            let peaks = &self.coach.profile.peaks;
            self.group.on_ride_start(
                course,
                &choice,
                self.bot_config(count),
                ftp_w,
                peaks,
                dir.as_deref(),
            );
        } else {
            self.play_state.open_endless(&choice, arcade);
            let peaks = &self.coach.profile.peaks;
            self.group
                .on_ride_start_endless(ftp_w, peaks, dir.as_deref());
        }
    }

    pub(in crate::session) fn maybe_advance_training_plan(&mut self) {
        let Some(workout_id) = self.group.selected_workout_id() else {
            return;
        };
        let Some(plan_id) = self.coach.active_plan_id() else {
            return;
        };
        let Some(plan) = find_plan(plan_id) else {
            return;
        };
        let progress = PlanProgress {
            plan_id: plan_id.to_owned(),
            completed: self.coach.profile.completed_plan_sessions.clone(),
        };
        let Some((next_idx, next_session)) = progress.next_session(plan) else {
            return;
        };
        if next_session.workout_id == workout_id {
            self.mark_plan_session_done(next_idx);
        }
    }

    pub(in crate::session) fn finish_play(&mut self) {
        if self.phase == RidePhase::Ready {
            return;
        }
        self.play_state
            .set_store_progress(self.persist_ride_progress());
        let ascent_m = self.stats.summary(&self.ride.telemetry()).ascent_m;
        let frame = self.ride.telemetry();
        let offset_s = self.utc_offset_s;
        for event in self.play_state.finish(&frame, ascent_m, offset_s) {
            self.events.push(event);
        }
    }

    pub(in crate::session) fn bot_config(&self, count: u8) -> BotConfig {
        BotConfig {
            count,
            all_riders: self.settings.bot_riders == "all",
            power_scale: self.settings.bot_power_scale(),
        }
    }

    pub(in crate::session) fn peloton_count(&self) -> u8 {
        if self.room_is_client() {
            0
        } else if let Some(seat) = self.room.as_ref() {
            if seat.is_host() {
                seat.room_rules().bot_count
            } else {
                self.settings.bots_count
            }
        } else {
            self.settings.bots_count
        }
    }

    pub(in crate::session) fn view_bots(&self) -> Vec<pp_bots::BotState> {
        let Some(client) = self.room.as_ref().map(crate::room::Seat::is_client) else {
            return self.group.bots();
        };
        let remotes = self.peers_as_bots(client);
        if client {
            remotes
        } else {
            let mut bots = self.group.bots();
            bots.extend(remotes);
            bots
        }
    }

    pub(in crate::session) fn draft_saving(&self, player: &PlayerInput) -> u8 {
        crate::group::saving_pct(self.combined_draft(player))
    }

    pub(in crate::session) fn player_input(&self, frame: &Telemetry, power_w: f32) -> PlayerInput {
        PlayerInput {
            total_distance_m: frame.distance_m,
            speed_mps: frame.speed_mps,
            power_w,
            slot: self.play_state.lane(),
            mass_kg: self.settings.rider_profile().rider_mass_kg,
        }
    }

    pub(in crate::session) fn apply_erg(&mut self, send: ErgSend) {
        match send {
            ErgSend::Keep => {}
            ErgSend::Hold(watts) => {
                if self.send_target_power(watts) {
                    self.group.note_erg(Some(watts));
                }
            }
            ErgSend::Release => self.group.note_erg(None),
        }
    }

    /// Drop workout ERG hold and tell a connected controlled trainer to go flat.
    ///
    /// Workouts are not ticked in [`RidePhase::Ready`], so a mid-ride
    /// `hold_at_start` or `restart` must clear the hold or [`Session::send_grade`]
    /// would keep skipping grade while ERG was active.
    pub(in crate::session) fn clear_workout_erg_for_hold(&mut self) {
        self.group.note_erg(None);
        self.send_flat_grade();
    }

    pub(in crate::session) fn drain_strava(&mut self) {
        for event in self.group.drain_strava() {
            self.events.push(event);
        }
    }

    #[cfg(test)]
    pub(crate) fn sim_grade_and_target(&self) -> (Option<f32>, Option<u16>) {
        (self.sim.last_grade_pct(), self.sim.last_target_power_w())
    }
}
