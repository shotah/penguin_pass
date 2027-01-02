#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn new(settings: Settings) -> Self {
        Self::with_options(settings, SessionOptions::default())
    }

    /// [`Session::new`] with a caller-supplied trainer factory and dashboard bind.
    #[must_use]
    pub fn with_options(settings: Settings, options: SessionOptions) -> Self {
        course_sel::warm_catalog();
        let mut settings = settings.normalized();
        let (road, choice, fallback) =
            course_sel::open_course(&settings.course, settings.course_reversed, &[]);
        if fallback.is_none() || !matches!(settings.course, CourseChoice::Custom { .. }) {
            settings.course = choice.clone();
        }
        if matches!(settings.course, CourseChoice::Endless { .. }) {
            settings.course_reversed = false;
        }
        let mut sim = SimTrainer::new("Simulated rider");
        sim.set_power(0);
        sim.set_cadence(0.0);
        let (steepest_up_pct, steepest_down_pct) = grade_extremes_road(&road);
        let endless_route = endless_route_from_road(&road);
        let ride = ride_from_built(road, settings.rider_profile());
        let mut session = Self {
            settings,
            ride,
            sim,
            sim_power_w: 0,
            trainer: None,
            factory: options.trainer_factory,
            want_trainer: false,
            using_trainer: false,
            track_simulated: false,
            ride_virtual: false,
            trainer_source_real: true,
            heart_radio_enabled: true,
            last_saved_ride_strava_eligible: false,
            saw_connected: false,
            requested_id: None,
            auto_id: None,
            remembered_wait_started_s: None,
            remembered_wait_expired: false,
            spawn_error: None,
            connect_error: None,
            switching_mode: false,
            dash: Mutex::new(DashState::default()),
            opener: Arc::new(CastOpener),
            dashboard_host: options.dashboard_host,
            dashboard_port_override: options.dashboard_port,
            drop_threads: Vec::new(),
            tv_cast: None,
            cast_grades: VecDeque::new(),
            clock_s: 0.0,
            power: PowerWindow::new(),
            stats: RideStats::new(),
            events: EventQueue::default(),
            seen: Vec::new(),
            ride_ended: false,
            steepest_up_pct,
            steepest_down_pct,
            link_lost: false,
            control_notified: false,
            stored_phase: LinkPhase::Idle,
            last_dashboard_error: None,
            phase: RidePhase::Riding,
            choice,
            custom_routes: Vec::new(),
            catalog: None,
            generator_preview: generator_preview::GeneratorPreview::new(),
            trace: RideTrace::from_env(),
            last_grade_sent: None,
            road_feel_lap_distance_m: None,
            traced_speed_mps: 0.0,
            heart_factory: None,
            heart: None,
            heart_auto_query: None,
            heart_error: None,
            heart_was_connected: false,
            recorder: None,
            rides_dir_override: None,
            settings_path: None,
            last_saved_ride: None,
            utc_offset_s: 0,
            play_state: Play::new(),
            coach: Coach::new(),
            group: Group::new(),
            virtual_gear: DEFAULT_VIRTUAL_GEAR,
            room: None,
            lobby: None,
            lobby_role: None,
            lobby_visibility: pp_net::Visibility::Friends,
            ride_listings: Vec::new(),
            join_target: None,
            reconnect_deadline_s: None,
            reconnect_next_s: 0.0,
            reconnect_rider_id: None,
            join_previous_rider_id: None,
            solo_after_reconnect: false,
            guest_prefs: None,
            last_room_identity: None,
            last_publish_s: 0.0,
            published_summary: None,
            fake_riders: None,
            room_course_fp: None,
            room_sky: None,
            state_seq: 0,
            bot_seq: 0,
            room_race_finished: false,
            room_finish_announced: std::collections::HashSet::new(),
            lobby_engaged: false,
            endless_route,
            #[cfg(test)]
            test_owner_net: None,
            #[cfg(test)]
            test_owner_promote: false,
            #[cfg(test)]
            test_owner_handover: None,
        };
        if let Some(detail) = fallback {
            session.events.push(RideEvent::CourseUnavailable { detail });
        }
        session.start_dashboard();
        session.attach_files();
        session.start_recording();
        session
    }

    /// Advance the ride by `dt_s` seconds and return the new telemetry.
    ///
    /// A zero, negative, or non-finite `dt_s` does not move the bike. The
    /// rest of the tick still runs: a trainer that has just connected becomes
    /// the active source, a grade is sent when the link is up and
    /// [`Settings::control_trainer`] is set, and telemetry is published when
    /// the dashboard is already listening. The call does not sleep, join, or
    /// wait on the network. A dashboard that is still starting receives nothing.
    pub fn tick(&mut self, dt_s: f64) -> Telemetry {
        self.drain_strava();
        self.reap_drops();
        self.poll_dashboard();
        self.note_heart_events();
        if self.phase == RidePhase::Ended {
            let frame = self.ride.telemetry();
            self.publish_dashboard(frame);
            self.note_dashboard_event();
            return frame;
        }
        self.poll_room(dt_s);
        self.poll_lobby();
        self.sync_room_identity();
        self.publish_lobby_summary();
        if self.phase == RidePhase::Ready {
            return self.tick_ready(dt_s);
        }
        self.poll_auto();
        self.poll_heart_auto();
        self.observe_link();
        let dt = accepted_dt(dt_s);
        self.clock_s += dt;
        self.poll_remembered_wait();
        let observed = self.observe_power();
        if self.phase == RidePhase::Riding {
            self.note_ride_power_source();
        }
        let telemetry = self.step_physics(dt_s, &observed.physics);
        let power_w = observed.power_w.unwrap_or(0.0);
        self.play_state
            .set_store_progress(self.persist_ride_progress());
        if !self.room_is_client() {
            self.group
                .tick_bots(dt as f32, &self.player_input(&telemetry, power_w));
        }
        self.publish_host_bots();
        let (workout_events, erg) =
            self.group
                .tick_workout(dt as f32, power_w, observed.cadence_rpm);
        for event in &workout_events {
            if matches!(event, RideEvent::WorkoutFinished { .. }) {
                self.maybe_advance_training_plan();
            }
        }
        for event in workout_events {
            self.events.push(event);
        }
        self.apply_erg(erg);
        self.power.record(self.clock_s, dt, observed.power_w);
        if let Some(event) = self.stats.record(
            dt,
            &telemetry,
            observed.power_w,
            observed.cadence_rpm,
            observed.heart_rate_bpm,
            self.power.average_1s_full(self.clock_s),
        ) {
            self.events.push(event);
        }
        for event in self
            .play_state
            .after_step(&telemetry, dt, self.effective_arcade())
        {
            self.events.push(event);
        }
        if self.phase == RidePhase::Riding {
            self.coach.tick(
                dt,
                observed.power_w,
                observed.heart_rate_bpm,
                self.settings.ftp_w,
            );
        }
        self.maybe_race_finish(&telemetry);
        self.record_sample(&telemetry);
        self.note_link_events();
        self.refresh_pairing();
        self.send_grade(telemetry.grade_pct);
        self.send_road_feel();
        self.trace_tick(dt, &observed, telemetry.speed_mps, &telemetry);
        self.publish_dashboard(telemetry);
        self.note_dashboard_event();
        self.submit_rider(&telemetry);
        telemetry
    }

    pub(in crate::session) fn tick_ready(&mut self, dt_s: f64) -> Telemetry {
        self.poll_auto();
        self.poll_heart_auto();
        self.observe_link();
        let dt = accepted_dt(dt_s);
        self.clock_s += dt;
        self.poll_remembered_wait();
        let observed = self.observe_power();
        self.power.record(self.clock_s, dt, observed.power_w);
        self.note_link_events();
        self.refresh_pairing();
        self.send_grade(0.0);
        self.send_road_feel();
        let motion = self.ride.telemetry();
        self.trace_tick(dt, &observed, motion.speed_mps, &motion);
        let mut frame = self.ride.telemetry();
        if let Some(power) = observed.power_w {
            frame.power_w = power;
        }
        frame.cadence_rpm = observed.cadence_rpm;
        frame.heart_rate_bpm = observed.heart_rate_bpm;
        self.publish_dashboard(frame);
        self.note_dashboard_event();
        self.submit_rider(&frame);
        frame
    }

    /// Add `steps` times [`SIM_POWER_STEP_W`] watts to the simulated target.
    ///
    /// Negative `steps` ease off. The result is clamped to `0..=`[`SIM_POWER_MAX_W`].
    /// Cadence is 0 rpm at 0 W and [`SIM_PEDAL_CADENCE_RPM`] otherwise.
    /// Ignored while a real trainer is the active source, including while
    /// that trainer's link is down.
    pub(in crate::session) fn apply_sim_power(&mut self) {
        self.sim.set_power(self.sim_power_w);
        let cadence = if self.sim_power_w == 0 {
            0.0
        } else {
            SIM_PEDAL_CADENCE_RPM
        };
        self.sim.set_cadence(cadence);
    }

    // Store raw road samples, never queued trainer commands. Apply the current
    // difficulty only when a sample is due, and skip over missed frames.
    pub(in crate::session) fn cast_grade(&mut self, grade_pct: f32, playback: Option<bool>) -> f32 {
        let delay_s = f64::from(self.settings.cast_delay_s);
        if delay_s == 0.0 || playback.is_none() {
            self.cast_grades.clear();
            return grade_pct;
        }
        if playback == Some(false) {
            self.cast_grades.clear();
            return 0.0;
        }
        // Bound the history even for zero-dt ticks or uncapped rendering.
        let now = self.clock_s;
        if self
            .cast_grades
            .back()
            .is_none_or(|(at, _)| now - at >= 1.0 / 60.0)
        {
            self.cast_grades.push_back((now, grade_pct));
        }
        let cutoff = now - delay_s;
        while self.cast_grades.get(1).is_some_and(|(at, _)| *at <= cutoff) {
            self.cast_grades.pop_front();
        }
        self.cast_grades
            .front()
            .filter(|(at, _)| *at <= cutoff)
            .map_or(0.0, |(_, grade)| *grade)
    }

    pub(in crate::session) fn send_grade(&mut self, grade_pct: f32) {
        if self.group.holding_erg()
            || (self.using_trainer && (!self.controlling_trainer() || self.trainer_down()))
        {
            self.cast_grades.clear();
            return;
        }
        let grade_pct = if self.phase == RidePhase::Riding && self.settings.cast_delay_s > 0.0 {
            let playback = self
                .tv_cast
                .as_ref()
                .and_then(TvCastManager::playback_active);
            self.cast_grade(grade_pct, playback)
        } else {
            grade_pct
        };
        let scaled = grade_pct * self.settings.trainer_difficulty;
        if !scaled.is_finite() {
            return;
        }
        let command = TrainerCommand::SetGrade { grade_pct: scaled };
        if self.using_trainer {
            let Some(trainer) = self.trainer.as_mut() else {
                return;
            };
            let _ = trainer.send(command);
            self.last_grade_sent = Some(scaled);
            return;
        }
        let _ = self.sim.send(command);
        self.last_grade_sent = Some(scaled);
    }

    pub(in crate::session) fn trace_tick(
        &mut self,
        dt_s: f64,
        observed: &Observation,
        game_speed_mps: f32,
        frame: &Telemetry,
    ) {
        if !self.trace.is_recording() {
            self.traced_speed_mps = game_speed_mps;
            return;
        }
        let previous_speed_mps = self.traced_speed_mps;
        self.traced_speed_mps = game_speed_mps;
        let phase = match self.phase {
            RidePhase::Ready => "ready",
            RidePhase::Riding => "riding",
            RidePhase::Ended => "ended",
        };
        let source = if !self.using_trainer {
            "sim"
        } else if self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected))
        {
            "trainer"
        } else {
            "none"
        };
        let link = self
            .trainer
            .as_ref()
            .map(|trainer| match trainer.state() {
                ConnectionState::Disconnected => "disconnected",
                ConnectionState::Scanning => "scanning",
                ConnectionState::Connecting => "connecting",
                ConnectionState::Connected => "connected",
                ConnectionState::Failed(_) => "failed",
            })
            .unwrap_or("idle");
        self.trace.record(&TraceTick {
            clock_s: self.clock_s,
            dt_s,
            phase,
            source,
            link,
            sample: SampleStamp {
                power_w: observed.power_w,
                cadence_rpm: observed.cadence_rpm,
                trainer_speed_kph: observed.physics.speed_kph,
                trainer_distance_m: observed.physics.distance_m,
                heart_rate_bpm: observed.heart_rate_bpm,
            },
            previous_speed_mps,
            game_speed_mps,
            grade_pct: frame.grade_pct,
            grade_sent_pct: self.last_grade_sent,
            distance_m: frame.distance_m,
            power_3s_w: self.power.average_3s(self.clock_s),
        });
    }

    pub(in crate::session) fn step_physics(
        &mut self,
        dt_s: f64,
        sample: &TrainerSample,
    ) -> Telemetry {
        let base = self.settings.rider_profile();
        let modifiers = self.play_state.modifiers();
        let assisted =
            self.effective_powerups() && modifiers != pp_arcade::PhysicsModifiers::IDENTITY;
        let before = self.ride.telemetry();
        let power_w = f32::from(sample.power_w.unwrap_or(0));
        let count = self.peloton_count();
        let choice = self.choice.clone();
        if let Some(course) = self.ride.course() {
            self.group
                .sync_count(course, &choice, self.bot_config(count));
        }
        let draft = self.combined_draft(&self.player_input(&before, power_w));
        let mut profile = if assisted {
            modifiers.apply(base)
        } else {
            base
        };
        if draft.is_finite() && (draft - 1.0).abs() > 1.0e-4 {
            profile.cda_m2 *= draft;
        }
        let changed = profile != base;
        if changed {
            self.ride.set_rider(profile);
        }
        let frame = self.ride.step(dt_s, sample);
        if changed {
            self.ride.set_rider(base);
        }
        self.play_state.set_assisted(assisted);
        frame
    }

    pub(in crate::session) fn record_sample(&mut self, frame: &Telemetry) {
        if self.phase != RidePhase::Riding || self.recorder.is_none() {
            return;
        }
        let readout = self.readout();
        let Some(recorder) = self.recorder.as_mut() else {
            return;
        };
        let [east_m, _, north_m] = self.ride.path().position_at(frame.lap_distance_m);
        let (east_m, north_m) = if east_m.is_finite() && north_m.is_finite() {
            (Some(east_m), Some(north_m))
        } else {
            (None, None)
        };
        recorder.push(pp_record::RideSample {
            elapsed_s: frame.elapsed_s,
            power_w: readout.power_w,
            cadence_rpm: readout.cadence_rpm,
            heart_rate_bpm: readout.heart_rate_bpm.map(u16::from),
            speed_mps: frame.speed_mps,
            distance_m: frame.distance_m,
            altitude_m: frame.elevation_m,
            grade_pct: frame.grade_pct,
            east_m,
            north_m,
            lap: frame.lap,
        });
    }

    pub(in crate::session) fn save_ride(&mut self) {
        let Some(recorder) = self.recorder.take() else {
            return;
        };
        if !self.persist_ride_progress() {
            self.events.push(RideEvent::RideNotSaved {
                reason: "Not saved: virtual trainer".to_owned(),
            });
            return;
        }
        let Some(dir) = self.resolved_rides_dir() else {
            return;
        };
        let mut activity = recorder.finish();
        activity.summary.total_calories_kcal = Some(self.summary().energy_kcal());
        match activity.write(&dir) {
            Ok(pp_record::WriteOutcome::Written(path)) => {
                eprintln!("pp-session: ride {}", path.display());
                self.last_saved_ride = Some(path.clone());
                let course_name = self.ride.name().to_owned();
                let strava_eligible = self.ride_strava_eligible();
                self.last_saved_ride_strava_eligible = strava_eligible;
                if strava_eligible {
                    self.group.maybe_auto_upload(
                        &path,
                        self.settings.strava_auto_upload,
                        &course_name,
                    );
                }
                self.events.push(RideEvent::RideSaved { path });
            }
            Ok(pp_record::WriteOutcome::Skipped(reason)) => {
                let reason = match reason {
                    pp_record::SkipReason::TooShort { .. }
                    | pp_record::SkipReason::TooShortDistance { .. } => {
                        "Ride too short to save".to_owned()
                    }
                };
                self.events.push(RideEvent::RideNotSaved { reason });
            }
            Err(err) => {
                self.events.push(RideEvent::RideNotSaved {
                    reason: format!("Could not save the ride: {err}"),
                });
            }
        }
    }
}
