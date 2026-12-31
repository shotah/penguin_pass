#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn start_scan(&mut self) {
        if self.trainer.is_some() {
            return;
        }
        self.connect_error = None;
        match self.factory.spawn_configured(
            self.trainer_mode(),
            Some(self.settings.rider_mass_kg),
            Some(self.settings.bike_mass_kg),
            self.settings.wheel_circumference_m,
        ) {
            Ok(trainer) => {
                self.trainer = Some(trainer);
                self.spawn_error = None;
            }
            Err(err) => {
                self.spawn_error = Some(err);
            }
        }
    }

    /// Trainers in the shared advertisement table. Empty when no trainer link is open.
    #[must_use]
    pub fn discovered(&self) -> Vec<DiscoveredTrainer> {
        self.trainer
            .as_ref()
            .map(|trainer| trainer.discovered())
            .unwrap_or_default()
    }

    /// Queue a connection to `id_or_name` and scan first if needed.
    ///
    /// The trainer becomes the active source on a later [`Session::tick`]
    /// once its state is [`ConnectionState::Connected`]. `last_trainer_id`
    /// is updated at that moment, not when this method returns. An empty id
    /// or a Bluetooth failure is reported on [`SessionStatus`] and does not
    /// panic.
    pub fn connect(&mut self, id_or_name: &str) {
        let id = id_or_name.trim();
        if id.is_empty() {
            self.connect_error = Some("trainer id is empty".to_owned());
            return;
        }
        self.auto_id = None;
        self.start_scan();
        if self.trainer.is_none() {
            return;
        }
        self.requested_id = Some(id.to_owned());
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        match trainer.connect(id) {
            Ok(()) => {
                self.cast_grades.clear();
                self.connect_error = None;
                self.want_trainer = true;
                self.observe_link();
            }
            Err(err) => {
                self.connect_error = Some(err.to_string());
            }
        }
    }

    /// Leave the real trainer and return to the simulated rider.
    ///
    /// The trainer object is dropped on a `pp-session-drop` thread. Dropping
    /// a [`BleTrainer`](pp_trainer::BleTrainer) waits for its radio thread,
    /// which can take about three seconds; doing that here would stall the
    /// frame. The helper exits when the drop finishes. [`Session`]'s
    /// destructor joins any helper that is still running, so the thread is
    /// not detached. `last_trainer_id` is left as it is.
    pub fn disconnect(&mut self) {
        if self.phase == RidePhase::Riding || self.recorder.is_some() {
            self.ride_virtual = true;
        }
        self.cast_grades.clear();
        self.want_trainer = false;
        self.using_trainer = false;
        self.saw_connected = false;
        self.requested_id = None;
        self.auto_id = None;
        self.clear_remembered_wait();
        self.connect_error = None;
        self.switching_mode = false;
        self.link_lost = false;
        self.stored_phase = LinkPhase::Idle;
        self.control_notified = false;
        if let Some(trainer) = self.trainer.take() {
            self.defer_drop(trainer);
        }
    }

    /// Scan and connect to [`Settings::last_trainer_id`] when that trainer appears.
    ///
    /// Does nothing when the id is missing or blank. The connect is queued
    /// from this call when the trainer is already in [`Session::discovered`],
    /// and otherwise from each later [`Session::tick`] via [`Self::poll_auto`]
    /// until the shared list shows a match. Matching is the same rule the
    /// Bluetooth trainer uses: the address, or a case-insensitive name fragment.
    pub fn auto_connect(&mut self) {
        let Some(id) = self
            .settings
            .last_trainer_id
            .clone()
            .filter(|id| !id.trim().is_empty())
        else {
            return;
        };
        self.auto_id = Some(id);
        self.remembered_wait_started_s = Some(self.clock_s);
        self.remembered_wait_expired = false;
        self.start_scan();
        self.poll_auto();
    }

    /// Whether title **Start** / **Ride again** may call [`Self::begin_ride`] without
    /// marking the activity virtual from simulated watts before a real trainer connects.
    ///
    /// `--fake-trainer` and `--no-bluetooth` set [`Self::set_trainer_source_real`] false,
    /// so this stays true. After an explicit [`Self::disconnect`], Start may use the
    /// simulated rider even when [`Settings::last_trainer_id`] is still set.
    /// A missing remembered trainer stays not-ready after
    /// [`Self::remembered_trainer_needs_pairing`]: Start must open pairing, not
    /// begin on keyboard power.
    #[must_use]
    pub fn ready_to_begin_recorded_ride(&self) -> bool {
        if !self.trainer_source_real {
            return true;
        }
        if self.using_trainer {
            return true;
        }
        if self.want_trainer || self.auto_id.is_some() {
            return false;
        }
        let remembered = self
            .settings
            .last_trainer_id
            .as_ref()
            .is_some_and(|id| !id.trim().is_empty());
        if remembered {
            let phase = self.link_phase();
            if matches!(
                phase,
                LinkPhase::Searching | LinkPhase::Connecting | LinkPhase::Reconnecting
            ) {
                return false;
            }
        }
        true
    }

    /// Title **Start** should open pairing instead of waiting on a remembered trainer.
    ///
    /// True after [`REMEMBERED_TRAINER_WAIT_S`] with no connected trainer, while
    /// this process still expects Bluetooth. The simulated rider is not a
    /// recovery for that miss.
    #[must_use]
    pub fn remembered_trainer_needs_pairing(&self) -> bool {
        self.trainer_source_real && !self.using_trainer && self.remembered_wait_expired
    }

    /// HUD snapshot. Does not change the ride.
    #[must_use]
    pub fn status(&self) -> SessionStatus {
        self.poll_dashboard();
        let (dashboard_urls, dashboard_error, dashboard) = {
            let dash = lock_dash(&self.dash);
            let dashboard_urls = dash
                .server
                .as_ref()
                .map(|server| server.urls())
                .unwrap_or_default();
            (dashboard_urls, dash.error.clone(), dash.phase)
        };
        SessionStatus {
            source: self.active_source(),
            line: self.status_line(),
            dashboard_urls,
            dashboard_error,
            dashboard,
        }
    }

    /// Latest Google Cast discovery and playback state for menus and the HUD.
    ///
    /// Does not open mDNS until [`Self::start_tv_cast_scan`]. While idle or
    /// scanning, [`pp_cast::CastSnapshot::quality`] follows
    /// [`Settings::cast_quality`].
    #[must_use]
    pub fn connection(&self) -> ConnectionStatus {
        let phase = self.link_phase();
        let detail = self.failure_detail();
        let failed = matches!(phase, LinkPhase::Failed);
        let bluetooth_available = self.bluetooth_available();
        ConnectionStatus {
            source: self.active_source(),
            trainer_name: self.trainer_name(),
            phase,
            resistance: self.resistance_mode(),
            bluetooth_available,
            failure_reason: failed
                .then(|| connection::plain_failure(detail.as_deref().unwrap_or(""))),
            failure_detail: detail,
        }
    }

    /// Trainers for the pairing list, strongest first.
    ///
    /// A trainer that disappears for one advertisement stays until
    /// [`PAIRING_HOLD_S`] has passed. Ties break by name, then id. The
    /// remembered trainer is flagged.
    #[must_use]
    pub fn pairing(&mut self) -> Vec<PairingEntry> {
        self.refresh_pairing();
        let mut entries: Vec<PairingEntry> = self
            .seen
            .iter()
            .map(|seen| PairingEntry {
                id: seen.id.clone(),
                name: seen.name.clone(),
                rssi_dbm: seen.rssi_dbm,
                bars: crate::signal::signal_bars(seen.rssi_dbm),
                remembered: self.trainer_is_remembered(&seen.id, &seen.name),
                ftms: seen.ftms,
                cycling_power: seen.cycling_power,
                fec: seen.fec,
            })
            .collect();
        entries.sort_by(|left, right| {
            right
                .bars
                .cmp(&left.bars)
                .then_with(|| link::rssi_rank(right.rssi_dbm).cmp(&link::rssi_rank(left.rssi_dbm)))
                .then_with(|| left.name.cmp(&right.name))
                .then_with(|| left.id.cmp(&right.id))
        });
        entries
    }

    /// Clear the pairing list and keep shared discovery running.
    ///
    /// Works whether or not a scan is already running. The trainer GATT link
    /// stays open when one is already running; this only empties `seen` and
    /// starts a scan when no trainer link exists yet. `last_trainer_id` is
    /// kept.
    pub fn search_again(&mut self) {
        self.seen.clear();
        self.connect_error = None;
        if self.trainer.is_none() {
            self.spawn_error = None;
            self.start_scan();
        }
    }

    pub(in crate::session) fn observe_link(&mut self) {
        if !self.want_trainer {
            return;
        }
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        self.using_trainer = true;
        self.saw_connected = true;
        self.switching_mode = false;
        self.connect_error = None;
        self.clear_remembered_wait();
        if let Some(id) = &self.requested_id
            && self.settings.last_trainer_id.as_ref() != Some(id)
        {
            self.settings.last_trainer_id = Some(id.clone());
            if let Some(path) = self.settings_path.clone() {
                let _ = self.save_settings(&path);
            }
        }
    }

    pub(in crate::session) fn poll_auto(&mut self) {
        let Some(id) = self.auto_id.clone() else {
            return;
        };
        if self.trainer.is_none() {
            return;
        }
        if !self
            .discovered()
            .iter()
            .any(|device| link::device_matches(device, &id))
        {
            return;
        }
        self.auto_id = None;
        self.connect(&id);
    }

    pub(in crate::session) fn poll_remembered_wait(&mut self) {
        if self.using_trainer {
            self.clear_remembered_wait();
            return;
        }
        if self.remembered_wait_expired {
            return;
        }
        let Some(started) = self.remembered_wait_started_s else {
            return;
        };
        if self.clock_s - started >= REMEMBERED_TRAINER_WAIT_S {
            self.remembered_wait_expired = true;
        }
    }

    fn clear_remembered_wait(&mut self) {
        self.remembered_wait_started_s = None;
        self.remembered_wait_expired = false;
    }

    pub(in crate::session) fn active_source(&self) -> ActiveSource {
        if self.using_trainer
            && let Some(trainer) = self.trainer.as_ref()
        {
            return ActiveSource::Trainer {
                name: self.display_name(),
                state: trainer.state(),
            };
        }
        ActiveSource::Simulated
    }

    pub(in crate::session) fn status_line(&self) -> String {
        let Some(trainer) = self.trainer.as_ref() else {
            if let Some(err) = &self.connect_error {
                return format!("Could not connect: {err}");
            }
            if let Some(err) = &self.spawn_error {
                return format!("Bluetooth unavailable: {err}");
            }
            return "Simulated rider".to_owned();
        };
        let warning = trainer.last_warning();
        if self.switching_mode {
            return link::append_warning(
                format!(
                    "{}: reconnecting, {}",
                    self.display_name(),
                    self.resistance_phrase()
                ),
                warning,
            );
        }
        if let Some(err) = &self.connect_error
            && !self.using_trainer
        {
            return link::append_warning(format!("Could not connect: {err}"), warning);
        }
        let line = match trainer.state() {
            ConnectionState::Scanning => "Scanning for trainers".to_owned(),
            ConnectionState::Connecting => format!("Connecting to {}", self.display_name()),
            ConnectionState::Connected => format!(
                "{}: connected, {}",
                self.display_name(),
                self.resistance_phrase()
            ),
            ConnectionState::Disconnected | ConnectionState::Failed(_) if self.saw_connected => {
                format!("{}: connection lost, retrying", self.display_name())
            }
            ConnectionState::Disconnected => "Simulated rider".to_owned(),
            ConnectionState::Failed(reason) => format!("Bluetooth unavailable: {reason}"),
        };
        link::append_warning(line, warning)
    }

    pub(in crate::session) fn display_name(&self) -> String {
        let Some(trainer) = self.trainer.as_ref() else {
            return "trainer".to_owned();
        };
        if matches!(trainer.state(), ConnectionState::Connected) || self.saw_connected {
            let name = trainer.name();
            if !name.is_empty() && name != "FTMS" {
                return name;
            }
        }
        if let Some(id) = &self.requested_id {
            let found = trainer.discovered();
            if let Some(device) = found.iter().find(|device| link::device_matches(device, id)) {
                return device.name.clone();
            }
            return id.clone();
        }
        let name = trainer.name();
        if name.is_empty() {
            "trainer".to_owned()
        } else {
            name
        }
    }

    pub(in crate::session) fn observe_power(&self) -> Observation {
        if !self.using_trainer {
            let sample = self.sim.latest_sample().unwrap_or(TrainerSample {
                power_w: Some(0),
                cadence_rpm: Some(0.0),
                ..TrainerSample::default()
            });
            return self.with_strap_heart(Observation {
                physics: sample,
                power_w: sample.power_w.map(f32::from),
                cadence_rpm: sample.cadence_rpm,
                heart_rate_bpm: sample.heart_rate_bpm,
            });
        }
        let down = Observation {
            physics: zero_power(),
            power_w: None,
            cadence_rpm: None,
            heart_rate_bpm: None,
        };
        let Some(trainer) = self.trainer.as_ref() else {
            return self.with_strap_heart(down);
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return self.with_strap_heart(down);
        }
        let Some(sample) = trainer.latest_sample() else {
            return self.with_strap_heart(down);
        };
        self.with_strap_heart(Observation {
            physics: TrainerSample {
                power_w: Some(sample.power_w.unwrap_or(0)),
                cadence_rpm: sample.cadence_rpm,
                speed_kph: sample.speed_kph,
                distance_m: sample.distance_m,
                heart_rate_bpm: sample.heart_rate_bpm,
            },
            power_w: sample.power_w.map(f32::from),
            cadence_rpm: sample.cadence_rpm,
            heart_rate_bpm: sample.heart_rate_bpm,
        })
    }

    pub(in crate::session) fn link_phase(&self) -> LinkPhase {
        if self.spawn_error.is_some() && self.trainer.is_none() {
            return LinkPhase::Failed;
        }
        if self.switching_mode {
            return LinkPhase::Reconnecting;
        }
        let Some(trainer) = self.trainer.as_ref() else {
            return LinkPhase::Idle;
        };
        match trainer.state() {
            ConnectionState::Scanning => LinkPhase::Searching,
            ConnectionState::Connecting => LinkPhase::Connecting,
            ConnectionState::Connected => LinkPhase::Connected,
            ConnectionState::Disconnected if self.saw_connected => LinkPhase::Reconnecting,
            ConnectionState::Failed(_) if self.saw_connected => LinkPhase::Reconnecting,
            ConnectionState::Failed(_) => LinkPhase::Failed,
            ConnectionState::Disconnected => LinkPhase::Idle,
        }
    }

    pub(in crate::session) fn bluetooth_available(&self) -> bool {
        if self.spawn_error.is_some() {
            return false;
        }
        !matches!(
            self.trainer.as_ref().map(|trainer| trainer.state()),
            Some(ConnectionState::Failed(reason))
                if !self.saw_connected && link::adapter_failure(&reason)
        )
    }

    pub(in crate::session) fn failure_detail(&self) -> Option<String> {
        if let Some(err) = &self.spawn_error {
            return Some(err.clone());
        }
        if let Some(err) = &self.connect_error {
            return Some(err.clone());
        }
        match self.trainer.as_ref().map(|trainer| trainer.state()) {
            Some(ConnectionState::Failed(reason)) => Some(reason),
            _ => None,
        }
    }

    pub(in crate::session) fn trainer_name(&self) -> Option<String> {
        self.trainer.as_ref().map(|_| self.display_name())
    }

    pub(in crate::session) fn resistance_mode(&self) -> ResistanceMode {
        if self.controlling_trainer() {
            ResistanceMode::Controlled
        } else {
            ResistanceMode::ReadingOnly
        }
    }

    pub(in crate::session) fn controlling_trainer(&self) -> bool {
        self.settings.control_trainer && !self.control_refused()
    }

    pub(in crate::session) fn control_refused(&self) -> bool {
        connection::control_was_refused(
            self.trainer
                .as_ref()
                .and_then(|trainer| trainer.last_warning())
                .as_deref(),
        )
    }

    pub(in crate::session) fn note_link_events(&mut self) {
        let phase = self.link_phase();
        if phase != self.stored_phase {
            let name = self.trainer_name().unwrap_or_else(|| "Trainer".to_owned());
            match phase {
                LinkPhase::Connected if self.link_lost => {
                    self.events.push(RideEvent::TrainerReconnected { name });
                    self.link_lost = false;
                }
                LinkPhase::Connected => {
                    self.events.push(RideEvent::TrainerConnected { name });
                }
                LinkPhase::Reconnecting | LinkPhase::Failed if self.link_phase_was_connected() => {
                    self.events.push(RideEvent::TrainerLinkLost { name });
                    self.link_lost = true;
                }
                _ => {}
            }
            self.stored_phase = phase;
        }
        if phase == LinkPhase::Connected && self.control_refused() && !self.control_notified {
            self.control_notified = true;
            let name = self.trainer_name().unwrap_or_else(|| "Trainer".to_owned());
            self.events.push(RideEvent::ControlRefused { name });
        }
        if phase != LinkPhase::Connected {
            self.control_notified = false;
        }
    }

    pub(in crate::session) fn link_phase_was_connected(&self) -> bool {
        self.stored_phase == LinkPhase::Connected
    }

    pub(in crate::session) fn refresh_pairing(&mut self) {
        if let Some(trainer) = self.trainer.as_ref() {
            for found in trainer.discovered() {
                if let Some(seen) = self.seen.iter_mut().find(|seen| seen.id == found.id) {
                    seen.name = found.name;
                    seen.rssi_dbm = found.rssi_dbm;
                    seen.last_seen_s = self.clock_s;
                    seen.ftms = found.ftms;
                    seen.cycling_power = found.cycling_power;
                    seen.fec = found.fec;
                } else {
                    self.seen.push(SeenTrainer {
                        id: found.id,
                        name: found.name,
                        rssi_dbm: found.rssi_dbm,
                        last_seen_s: self.clock_s,
                        ftms: found.ftms,
                        cycling_power: found.cycling_power,
                        fec: found.fec,
                    });
                }
            }
        }
        let now = self.clock_s;
        self.seen
            .retain(|seen| now - seen.last_seen_s <= PAIRING_HOLD_S);
    }

    pub(in crate::session) fn trainer_is_remembered(&self, id: &str, name: &str) -> bool {
        self.settings
            .last_trainer_id
            .as_deref()
            .is_some_and(|remembered| {
                let remembered = remembered.trim();
                !remembered.is_empty()
                    && (id.eq_ignore_ascii_case(remembered)
                        || name
                            .to_ascii_lowercase()
                            .contains(&remembered.to_ascii_lowercase()))
            })
    }

    pub(in crate::session) fn send_trainer_masses(&mut self) {
        if !self.using_trainer || !self.controlling_trainer() {
            return;
        }
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        let profile = self.settings.rider_profile();
        let _ = trainer.set_masses(Some(profile.rider_mass_kg), Some(profile.bike_mass_kg));
    }

    pub(in crate::session) fn send_trainer_wheel_circumference(&mut self) {
        if !self.using_trainer {
            return;
        }
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        let _ = trainer.set_wheel_circumference_m(self.settings.wheel_circumference_m);
    }

    pub(in crate::session) fn send_flat_grade(&mut self) {
        if !self.using_trainer || !self.controlling_trainer() {
            return;
        }
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        if !matches!(trainer.state(), ConnectionState::Connected) {
            return;
        }
        let _ = trainer.send(TrainerCommand::SetGrade { grade_pct: 0.0 });
        self.last_grade_sent = Some(0.0);
        let _ = trainer.send(TrainerCommand::SetRoadFeel {
            surface: RoadSurface::Smooth,
        });
    }

    pub(in crate::session) fn send_road_feel(&mut self) {
        if self.using_trainer && !self.controlling_trainer() {
            return;
        }
        if !self.using_trainer {
            return;
        }
        let connected = self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected));
        if !connected {
            return;
        }
        let to_m = self.telemetry().lap_distance_m;
        let from_m = self.road_feel_lap_distance_m.unwrap_or(to_m);
        let span = self
            .course()
            .and_then(|course| course.surface_over_travel(from_m, to_m));
        let surface = surface_under(self.play_state.lane(), span);
        self.road_feel_lap_distance_m = Some(to_m);
        let Some(trainer) = self.trainer.as_mut() else {
            return;
        };
        let _ = trainer.send(TrainerCommand::SetRoadFeel { surface });
    }

    pub(in crate::session) fn trainer_mode(&self) -> SessionMode {
        if self.settings.control_trainer {
            SessionMode::Control
        } else {
            SessionMode::ReadOnly
        }
    }

    pub(in crate::session) fn resistance_phrase(&self) -> &'static str {
        if self.controlling_trainer() {
            "resistance follows the road"
        } else if self.control_refused() {
            "reports power only and cannot change resistance"
        } else {
            "reading only"
        }
    }

    /// Drop the open trainer and spawn another in the current control mode.
    ///
    /// A trainer the rider had asked to use is connected again. Power stays
    /// on that trainer (0 W until the new link is up) so the keyboard target
    /// does not take over during the swap.
    pub(in crate::session) fn reopen_trainer_for_mode(&mut self) {
        let reconnect = if self.want_trainer || self.using_trainer || self.saw_connected {
            self.requested_id
                .clone()
                .or_else(|| self.settings.last_trainer_id.clone())
        } else {
            None
        };
        let had_trainer = self.trainer.is_some();
        if let Some(trainer) = self.trainer.take() {
            self.defer_drop(trainer);
        }
        if !had_trainer {
            return;
        }
        self.switching_mode = reconnect.is_some();
        self.start_scan();
        let Some(id) = reconnect else {
            return;
        };
        self.requested_id = Some(id.clone());
        self.want_trainer = true;
        self.using_trainer = true;
        let Some(trainer) = self.trainer.as_ref() else {
            return;
        };
        match trainer.connect(&id) {
            Ok(()) => self.connect_error = None,
            Err(err) => self.connect_error = Some(err.to_string()),
        }
    }
}
