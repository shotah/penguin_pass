#![allow(missing_docs)]

use super::*;

impl Session {
    /// Directory FIT ride files are written to.
    ///
    /// [`Settings::rides_folder`] wins. Otherwise this is a `rides` folder
    /// next to the settings file passed to [`Self::set_settings_path`].
    /// [`Self::set_rides_dir`] replaces both. With none of those set, the
    /// returned path is `rides` and nothing is written.
    #[must_use]
    pub fn rides_dir(&self) -> PathBuf {
        self.resolved_rides_dir()
            .unwrap_or_else(|| PathBuf::from("rides"))
    }

    /// Path of the last ride file this session wrote.
    #[must_use]
    pub fn last_saved_ride(&self) -> Option<PathBuf> {
        self.last_saved_ride.clone()
    }

    /// Write rides to `dir`, or stop overriding the settings folder when `None`.
    ///
    /// Tests pass a temporary directory. A missing directory is created on
    /// the first save. Without this, without [`Settings::rides_folder`], and
    /// without [`Self::set_settings_path`], ending a ride writes nothing.
    pub fn set_rides_dir(&mut self, dir: Option<PathBuf>) {
        self.rides_dir_override = dir;
        self.attach_files();
    }

    /// Folder for finish-line PNGs when the session knows where player files live.
    ///
    /// `screenshots` next to the settings file, or next to the parent of the
    /// rides directory when that is the only path the session has. The
    /// directory is not created here.
    #[must_use]
    pub fn screenshots_dir(&self) -> Option<PathBuf> {
        self.resolved_screenshots_dir()
    }

    /// Path for one finish-line PNG, or `None` when no screenshot folder is known.
    ///
    /// The file name uses local time ([`Self::set_utc_offset_minutes`]) and
    /// [`pp_record::screenshot_file_name`]. An existing file gets `-2`, then
    /// `-3`, up to `-99`. Nothing is created on disk.
    #[must_use]
    pub fn screenshot_path(&self, segment: &str) -> Option<PathBuf> {
        let dir = self.resolved_screenshots_dir()?;
        let local_unix_s = local_unix_now(self.utc_offset_s);
        let base = dir.join(pp_record::screenshot_file_name(segment, local_unix_s));
        if !base.exists() {
            return Some(base);
        }
        let stem = base.file_stem()?.to_string_lossy();
        for suffix in 2..=99 {
            let candidate = dir.join(format!("{stem}-{suffix}.png"));
            if !candidate.exists() {
                return Some(candidate);
            }
        }
        None
    }

    /// Local time minus UTC, in minutes, for ride file names started afterwards.
    ///
    /// `0` until this is called. The FIT timestamps stay UTC. A later call
    /// does not rename a ride that is already being recorded.
    pub fn set_utc_offset_minutes(&mut self, minutes: i32) {
        self.utc_offset_s = minutes.saturating_mul(60);
    }

    /// Remember the settings file so rides default to `<its folder>/rides`.
    pub fn set_settings_path(&mut self, path: impl Into<PathBuf>) {
        self.settings_path = Some(path.into());
        self.attach_files();
    }

    /// Write each later tick to `dir/ride.csv`, or stop when `dir` is `None`.
    ///
    /// Construction opens the same file when `PENGUIN_PASS_TRACE_DIR` names a
    /// directory. That variable is read only then. Tests pass the directory
    /// here. A missing directory is created. If the file cannot be opened,
    /// one warning is printed and the ride continues.
    pub fn set_trace_dir(&mut self, dir: Option<PathBuf>) {
        self.trace.flush();
        self.trace = match dir {
            Some(dir) => RideTrace::open(&dir),
            None => RideTrace::off(),
        };
    }

    /// Install the heart-rate strap link, or drop it when `factory` is `None`.
    ///
    /// Nothing is spawned until this is called. A remembered
    /// [`Settings::heart_rate_id`] is connected immediately. Straps that are
    /// only nearby are listed and left alone until [`Self::connect_heart_rate`].
    /// The trainer link is not touched.
    pub fn tv_cast_status(&self) -> CastSnapshot {
        let quality = pp_cast::CastQuality::parse(&self.settings.cast_quality);
        let mut snap = self
            .tv_cast
            .as_ref()
            .map(TvCastManager::snapshot)
            .unwrap_or_else(|| CastSnapshot {
                quality,
                ..CastSnapshot::default()
            });
        if matches!(
            snap.phase,
            pp_cast::CastPhase::Idle | pp_cast::CastPhase::Scanning
        ) {
            snap.quality = quality;
        }
        snap
    }

    /// Begin browsing for Cast targets on a background thread.
    pub fn start_tv_cast_scan(&mut self) {
        if self.tv_cast.is_none() {
            self.tv_cast = Some(TvCastManager::new());
        }
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.start_scan();
        }
    }

    /// Stop Cast discovery without blocking the frame loop.
    pub fn stop_tv_cast_scan(&mut self) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.stop_scan();
        }
    }

    /// Start casting to `device_id` with stereo audio at the game's mix rate.
    pub fn start_tv_cast(&mut self, device_id: &str, mix_rate_hz: u32) {
        if self.tv_cast.is_none() {
            self.tv_cast = Some(TvCastManager::new());
        }
        let Some(cast) = self.tv_cast.as_ref() else {
            return;
        };
        let Some(device) = cast.device_by_id(device_id) else {
            return;
        };

        self.poll_dashboard();
        let from_dashboard = {
            let dash = lock_dash(&self.dash);
            if dash.phase == crate::dash::DashboardRun::Running {
                dash.server.as_ref().and_then(|server| {
                    let url = server.cast_stream_url_for_peer(&device.host, device.port)?;
                    let hls = server.hls_slot()?;
                    Some((hls, url))
                })
            } else {
                None
            }
        };

        let quality = pp_cast::CastQuality::parse(&self.settings.cast_quality);
        self.cast_grades.clear();
        cast.start_cast(
            device_id,
            quality,
            mix_rate_hz,
            from_dashboard,
            self.dashboard_host,
        );
    }

    /// Stop the active Cast session and tear down any cast-only HTTP server.
    pub fn stop_tv_cast(&mut self) {
        self.cast_grades.clear();
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.stop_cast();
        }
    }

    /// After a Cast failure: stop any leftover session, clear the error, rescan,
    /// and start casting again on the last TV when it is still known.
    pub fn reset_tv_cast(&mut self, mix_rate_hz: u32) {
        self.cast_grades.clear();
        if self.tv_cast.is_none() {
            self.tv_cast = Some(TvCastManager::new());
        }
        let Some(cast) = self.tv_cast.as_ref() else {
            return;
        };
        cast.reset_session();
        let last_id = cast
            .snapshot()
            .last_device
            .as_ref()
            .map(|device| device.id.clone());
        cast.start_scan();
        if let Some(id) = last_id {
            self.start_tv_cast(&id, mix_rate_hz);
        }
    }

    /// Hand one viewport frame to the active Cast encoder. Non-blocking.
    pub fn push_tv_cast_frame(&self, frame: CastVideoFrame) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.push_frame(frame);
        }
    }

    /// Hand stereo Master bus samples to the same stream as the viewport.
    pub fn push_tv_cast_audio(&self, frames: &[[f32; 2]]) {
        if let Some(cast) = self.tv_cast.as_ref() {
            cast.push_audio(frames);
        }
    }

    /// Replace settings.
    ///
    /// Trainer difficulty applies on the next [`Session::tick`]. Rider mass,
    /// bike mass, and FTP apply immediately, including mid-ride: speed,
    /// distance, and elapsed time stay put. [`Session::rider`] matches
    /// [`Session::settings`] after this returns. Changing
    /// [`Settings::control_trainer`] while a trainer is open respawns it in
    /// the new mode and, if a link was requested, reconnects. The status line
    /// says so. The dashboard is started, stopped, or rebound on a background
    /// thread when the enabled flag or the effective port changes. This call
    /// does not wait for that thread.
    pub fn apply_settings(&mut self, new: Settings) {
        let new = new.normalized();
        let old_endpoint = self.dashboard_endpoint();
        let rider_changed = new.rider_profile() != self.settings.rider_profile();
        let control_changed = new.control_trainer != self.settings.control_trainer;
        if control_changed || new.cast_delay_s != self.settings.cast_delay_s {
            self.cast_grades.clear();
        }
        let wheel_changed = new.wheel_circumference_m != self.settings.wheel_circumference_m;
        let reversed_changed = new.course_reversed != self.settings.course_reversed;
        let previous_reversed = self.settings.course_reversed;
        let requested = new.course.clone();
        let choice = self.choice.clone();
        self.settings = new;
        self.settings.course = choice.clone();
        if requested != choice {
            if let Err(detail) = self.set_course(requested) {
                self.settings.course_reversed = previous_reversed;
                self.events.push(RideEvent::CourseUnavailable { detail });
                if rider_changed {
                    self.ride.set_rider(self.settings.rider_profile());
                }
            }
        } else if reversed_changed {
            if let Err(detail) = self.reload_course_direction() {
                self.settings.course_reversed = previous_reversed;
                self.events.push(RideEvent::CourseUnavailable { detail });
                if rider_changed {
                    self.ride.set_rider(self.settings.rider_profile());
                }
            }
        } else if rider_changed {
            self.ride.set_rider(self.settings.rider_profile());
        }
        if rider_changed && !control_changed {
            self.send_trainer_masses();
        }
        if wheel_changed {
            self.send_trainer_wheel_circumference();
        }
        if control_changed {
            self.reopen_trainer_for_mode();
        }
        if self.dashboard_endpoint() != old_endpoint {
            self.restart_dashboard();
        }
    }

    /// Settings currently stored, already normalized.
    #[must_use]
    pub fn settings(&self) -> &Settings {
        &self.settings
    }

    /// Latest telemetry, without advancing the ride.
    #[must_use]
    pub fn telemetry(&self) -> Telemetry {
        self.ride.telemetry()
    }

    /// Parsed course geometry when the ride was built from [`Ride::new`].
    #[must_use]
    pub fn rider(&self) -> pp_core::RiderProfile {
        *self.ride.rider()
    }

    /// Put the bike back on the start line and apply the current rider profile.
    ///
    /// Elapsed time, distance, speed, and lap return to zero. Ride statistics
    /// and the toast queue are cleared. The simulated power target and the
    /// trainer connection are left as they are. A ride ended with
    /// [`Session::end_ride`] runs again.
    pub fn restart(&mut self) {
        self.leave_room();
        self.finish_play();
        self.clear_workout_erg_for_hold();
        self.phase = RidePhase::Riding;
        self.ride_ended = false;
        self.stats.clear();
        self.power.clear();
        self.events.clear();
        self.clock_s = 0.0;
        self.rebuild_ride();
        self.save_ride();
        self.start_recording();
    }

    /// HUD numbers for this moment, separate from the physics sample.
    ///
    /// A real trainer whose link is down or whose sample is stale reports
    /// `None` for power and cadence. The physics still uses 0 W. Coasting on
    /// the simulated rider, or on a connected trainer that reports 0 W, is
    /// `Some(0.0)`.
    #[must_use]
    pub fn readout(&self) -> LiveReadout {
        let observed = self.observe_power();
        LiveReadout {
            power_w: observed.power_w,
            cadence_rpm: observed.cadence_rpm,
            heart_rate_bpm: observed.heart_rate_bpm,
            power_3s_w: self.power.average_3s(self.clock_s),
        }
    }

    /// Link facts for the trainer chip and the pairing headline.
    #[must_use]
    pub fn drain_events(&mut self) -> Vec<RideEvent> {
        self.events.drain()
    }

    /// Remember a settings load so a damaged file can raise a toast.
    ///
    /// Call this once after [`Settings::load`] when the warning should be
    /// shown. A missing file has no warning and queues nothing.
    pub fn note_settings_load(&mut self, loaded: &LoadedSettings) {
        if let Some(detail) = loaded.warning.clone() {
            self.events.push(RideEvent::SettingsFileDamaged { detail });
        }
    }

    /// Write the current settings and queue [`RideEvent::SettingsSaved`] on success.
    ///
    /// # Errors
    ///
    /// Returns the same errors as [`Settings::save`]. A failed save queues nothing.
    pub fn save_settings(&mut self, path: impl AsRef<Path>) -> Result<(), crate::SettingsError> {
        self.settings.save(path)?;
        self.events.push(RideEvent::SettingsSaved);
        Ok(())
    }

    pub(in crate::session) fn resolved_rides_dir(&self) -> Option<PathBuf> {
        if let Some(dir) = &self.rides_dir_override {
            return Some(dir.clone());
        }
        if let Some(dir) = &self.settings.rides_folder {
            return Some(dir.clone());
        }
        self.settings_path.as_ref().and_then(|path| {
            path.parent()
                .map(|parent| parent.join("rides"))
                .filter(|parent| !parent.as_os_str().is_empty())
        })
    }

    pub(in crate::session) fn resolved_screenshots_dir(&self) -> Option<PathBuf> {
        if let Some(path) = &self.settings_path
            && let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty())
        {
            return Some(parent.join("screenshots"));
        }
        self.resolved_rides_dir().and_then(|rides| {
            rides
                .parent()
                .filter(|parent| !parent.as_os_str().is_empty())
                .map(|parent| parent.join("screenshots"))
        })
    }

    pub(in crate::session) fn bundle_dir(&self) -> Option<PathBuf> {
        if let Some(path) = &self.settings_path {
            return path.parent().and_then(|parent| {
                if parent.as_os_str().is_empty() {
                    None
                } else {
                    Some(parent.to_path_buf())
                }
            });
        }
        if let Some(dir) = &self.rides_dir_override {
            return Some(dir.clone());
        }
        self.settings.rides_folder.clone()
    }

    pub(in crate::session) fn attach_files(&mut self) {
        let Some(dir) = self.bundle_dir() else {
            return;
        };
        self.coach.attach(dir.clone(), self.settings.ftp_w);
        if self.play_state.has_dir() && self.ride.telemetry().distance_m > 1.0 {
            self.group.ensure_strava(&dir);
            return;
        }
        let choice = self.choice.clone();
        let arcade = self.effective_arcade();
        if let Some(course) = self.ride.course() {
            self.play_state.attach(dir.clone(), course, &choice, arcade);
        } else {
            self.play_state.attach_endless(dir.clone(), &choice, arcade);
        }
        self.group.ensure_strava(&dir);
    }

    pub(in crate::session) fn start_recording(&mut self) {
        if self.phase != RidePhase::Riding {
            return;
        }
        self.group.clear_uploaded();
        self.ride_virtual = !self.trainer_source_real || !self.using_trainer;
        self.coach.reset_ride(self.settings.ftp_w);
        self.open_play();
        let rider = self.rider();
        let trainer_name = if self.using_trainer {
            self.trainer_name().filter(|name| !name.is_empty())
        } else {
            Some("Simulated rider".to_owned())
        };
        self.recorder = Some(pp_record::Recorder::new(pp_record::RideMeta {
            started_at: std::time::SystemTime::now(),
            course_name: self.ride.name().to_owned(),
            rider_mass_kg: rider.rider_mass_kg,
            bike_mass_kg: rider.bike_mass_kg,
            ftp_w: rider.ftp_w,
            trainer_name,
            game_version: env!("CARGO_PKG_VERSION").to_owned(),
            utc_offset_s: self.utc_offset_s,
        }));
    }
}
