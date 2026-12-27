#![allow(missing_docs)]

use super::*;

impl Session {
    pub(in crate::session) fn note_dashboard_event(&mut self) {
        let error = {
            let dash = lock_dash(&self.dash);
            if dash.phase == crate::dash::DashboardRun::Failed {
                dash.error.clone()
            } else {
                None
            }
        };
        if error != self.last_dashboard_error {
            if let Some(reason) = error.clone() {
                self.events.push(RideEvent::DashboardFailed { reason });
            }
            self.last_dashboard_error = error;
        }
    }

    pub(in crate::session) fn dashboard_endpoint(&self) -> Option<SocketAddr> {
        if !self.settings.dashboard_enabled {
            return None;
        }
        let port = self
            .dashboard_port_override
            .unwrap_or(self.settings.dashboard_port);
        Some(SocketAddr::new(self.dashboard_host, port))
    }

    pub(in crate::session) fn restart_dashboard(&mut self) {
        self.stop_dashboard();
        self.start_dashboard();
    }

    pub(in crate::session) fn stop_dashboard(&mut self) {
        let server = {
            let mut dash = lock_dash(&self.dash);
            dash.phase = crate::dash::DashboardRun::Off;
            dash.error = None;
            if let Some(pending) = dash.current.take() {
                pending.cancel.store(true, Ordering::SeqCst);
                dash.retired.push(pending);
            }
            dash.server.take()
        };
        if let Some(server) = server {
            self.defer_drop(server);
        }
    }

    pub(in crate::session) fn start_dashboard(&mut self) {
        self.stop_dashboard();
        let Some(addr) = self.dashboard_endpoint() else {
            return;
        };
        let course = self.dashboard_profile();
        let opener = Arc::clone(&self.opener);
        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_thread = Arc::clone(&cancel);
        let (tx, rx) = mpsc::channel();
        let spawned = std::thread::Builder::new()
            .name("pp-session-dash".to_owned())
            .spawn(move || {
                let result = opener.open(addr, course);
                if cancel_thread.load(Ordering::SeqCst) {
                    drop(result);
                    let _ = tx.send(DashMsg::Cancelled);
                    return;
                }
                let message = match result {
                    Ok(server) => DashMsg::Ready(server),
                    Err(err) => DashMsg::Failed(err),
                };
                let _ = tx.send(message);
            });
        let mut dash = lock_dash(&self.dash);
        match spawned {
            Ok(handle) => {
                dash.phase = crate::dash::DashboardRun::Starting;
                dash.error = None;
                dash.current = Some(PendingDash {
                    rx,
                    handle: Some(handle),
                    cancel,
                });
            }
            Err(err) => {
                dash.phase = crate::dash::DashboardRun::Failed;
                dash.error = Some(format!("could not start the dashboard thread: {err}"));
            }
        }
    }

    pub(in crate::session) fn publish_dashboard(&self, telemetry: Telemetry) {
        self.poll_dashboard();
        let status = self.cast_status();
        let mut dash = lock_dash(&self.dash);
        if dash.phase == crate::dash::DashboardRun::Running {
            let pending = dash.pending_course.take();
            if let Some(server) = &dash.server {
                if let Some(profile) = pending {
                    server.set_course(profile);
                }
                server.publish(telemetry);
                server.publish_status(status);
            }
        }
    }

    pub(in crate::session) fn cast_status(&self) -> pp_cast::RideStatus {
        let trainer = self.using_trainer;
        let frame = self.ride.telemetry();
        let view = self
            .play_state
            .view(self.effective_arcade(), self.settings.ghost, &frame);
        let draft = self.draft_saving(&self.player_input(&frame, frame.power_w));
        let link = match self.link_phase() {
            LinkPhase::Searching | LinkPhase::Connecting => pp_cast::LinkPhase::Searching,
            LinkPhase::Connected => pp_cast::LinkPhase::Connected,
            LinkPhase::Reconnecting => pp_cast::LinkPhase::Reconnecting,
            LinkPhase::Idle | LinkPhase::Failed => pp_cast::LinkPhase::Unknown,
        };
        pp_cast::RideStatus {
            ftp_w: Some(self.settings.ftp_w),
            source: if trainer {
                pp_cast::RideSource::Trainer
            } else {
                pp_cast::RideSource::Simulated
            },
            trainer_name: trainer.then(|| self.trainer_name()).flatten(),
            link: if trainer {
                link
            } else {
                pp_cast::LinkPhase::Unknown
            },
            resistance: trainer.then(|| match self.resistance_mode() {
                ResistanceMode::Controlled => pp_cast::ResistanceMode::Controlled,
                ResistanceMode::ReadingOnly => pp_cast::ResistanceMode::ReadingOnly,
            }),
            power_3s_w: self.power.average_3s(self.clock_s),
            energy_kcal: Some(self.summary().energy_kcal()),
            workout: self.cast_workout(),
            segment: view.active_segment.as_ref().map(cast_segment),
            draft_saving_pct: (draft > 0).then_some(draft),
            fish_collected: optional_arcade_count(self.effective_arcade(), view.fish_count),
            fish_combo: optional_arcade_count(self.effective_arcade(), view.combo),
            active_powerup: view.powerup_active.map(|power| pp_cast::PowerupStatus {
                name: power.kind.to_string(),
                remaining_s: power.remaining_s.max(0.0),
            }),
            course_reversed: self.settings.course_reversed,
        }
    }

    pub(in crate::session) fn cast_workout(&self) -> Option<pp_cast::WorkoutStatus> {
        let view = self.group.workout_view()?;
        let name = self.group.workout_name()?.to_owned();
        let span = view.total_elapsed_s + view.total_remaining_s;
        let progress = if span.is_finite() && span > 0.0 {
            (view.total_elapsed_s / span).clamp(0.0, 1.0)
        } else {
            0.0
        };
        Some(pp_cast::WorkoutStatus {
            name,
            block_label: view.label,
            target_w: rounded_watts(view.target_w),
            remaining_s: rounded_seconds(view.step_remaining_s),
            progress,
            erg_active: self.group.holding_erg(),
        })
    }

    /// Drains companion ride-control commands queued by `POST /api/control`.
    ///
    /// Returns an empty vec when the dashboard is off, starting, or failed.
    pub fn take_dashboard_commands(&mut self) -> Vec<pp_cast::RideCommand> {
        self.poll_dashboard();
        let dash = lock_dash(&self.dash);
        if dash.phase == crate::dash::DashboardRun::Running
            && let Some(server) = &dash.server
        {
            return server.take_commands();
        }
        Vec::new()
    }

    pub(in crate::session) fn poll_dashboard(&self) {
        let mut dash = lock_dash(&self.dash);
        reap_handles(&mut dash.drop_threads);
        let retired = std::mem::take(&mut dash.retired);
        let mut still = Vec::new();
        for pending in retired {
            match take_message(&pending.rx) {
                Inbox::Waiting => still.push(pending),
                Inbox::Message(message) => settle_pending(pending, message, false, &mut dash),
            }
        }
        dash.retired = still;
        if let Some(pending) = dash.current.take() {
            match take_message(&pending.rx) {
                Inbox::Waiting => dash.current = Some(pending),
                Inbox::Message(message) => settle_pending(pending, message, true, &mut dash),
            }
        }
    }

    pub(in crate::session) fn dashboard_profile(&self) -> CourseProfile {
        if let Some(course) = self.ride.course() {
            cast_profile(course)
        } else {
            cast_profile_path(
                self.ride.path(),
                self.ride.name(),
                course_sel::ENDLESS_PREVIEW_M,
            )
        }
    }

    pub(in crate::session) fn defer_drop(&mut self, value: impl Send + 'static) {
        self.reap_drops();
        // If the thread cannot be started, dropping the closure drops `value`
        // on this thread. That is the fallback when the process is out of threads.
        if let Ok(handle) = std::thread::Builder::new()
            .name("pp-session-drop".to_owned())
            .spawn(move || drop(value))
        {
            self.drop_threads.push(handle);
        }
    }

    pub(in crate::session) fn reap_drops(&mut self) {
        let pending = std::mem::take(&mut self.drop_threads);
        for handle in pending {
            if handle.is_finished() {
                let _ = handle.join();
            } else {
                self.drop_threads.push(handle);
            }
        }
    }
}
