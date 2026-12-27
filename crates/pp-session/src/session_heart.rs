#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn set_heart_rate_factory(&mut self, factory: Option<Box<dyn HeartRateFactory>>) {
        self.disconnect_heart();
        self.heart_factory = factory;
        self.open_heart();
    }

    /// Straps in the shared advertisement table, strongest first.
    ///
    /// Empty when no strap link is installed. `remembered` matches
    /// [`Settings::heart_rate_id`] or [`Settings::heart_rate_name`].
    /// [`crate::signal_bars`] is the same rule as the trainer pairing list.
    #[must_use]
    pub fn heart_rate_entries(&self) -> Vec<SensorEntry> {
        let Some(link) = self.heart.as_ref() else {
            return Vec::new();
        };
        let saved_id = self.settings.heart_rate_id.as_deref();
        let saved_name = self.settings.heart_rate_name.as_deref();
        let mut entries: Vec<SensorEntry> = link
            .discovered()
            .iter()
            .map(|sensor| heart::entry(sensor, saved_id, saved_name))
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

    /// Connect the strap link to `id` and remember it.
    ///
    /// `id` is a Bluetooth address or a name fragment. Does nothing when no
    /// strap link is installed. The trainer is left as it is.
    pub fn connect_heart_rate(&mut self, id: &str) {
        let query = id.trim();
        if query.is_empty() || self.heart.is_none() {
            return;
        }
        let matched = self.heart.as_ref().and_then(|link| {
            link.discovered().into_iter().find(|sensor| {
                sensor.id.eq_ignore_ascii_case(query)
                    || sensor
                        .name
                        .to_ascii_lowercase()
                        .contains(&query.to_ascii_lowercase())
            })
        });
        if self.heart_was_connected {
            let name = self
                .heart
                .as_ref()
                .and_then(|link| link.name())
                .or_else(|| self.settings.heart_rate_name.clone())
                .unwrap_or_else(|| "Heart rate".to_owned());
            self.events.push(RideEvent::HeartRateLost { name });
            self.heart_was_connected = false;
        }
        if let Some(sensor) = matched {
            self.settings.heart_rate_id = Some(sensor.id);
            self.settings.heart_rate_name = Some(sensor.name);
            self.heart_auto_query = None;
        } else {
            self.settings.heart_rate_id = Some(query.to_owned());
            self.heart_auto_query = Some(query.to_owned());
        }
        if let Some(link) = self.heart.as_mut() {
            link.connect(query);
        }
        self.note_heart_events();
    }

    /// Ask the shared scanner to keep discovering on the existing heart link.
    ///
    /// Does nothing while a strap is connected. When a link is already open,
    /// [`pp_trainer::HeartRateLink::rescan`] runs instead of dropping the
    /// heart GATT session. The remembered `heart_rate_id` and `heart_rate_name`
    /// stay set and auto-connect runs when the id appears in
    /// [`HeartRateLink::discovered`]. The trainer link is not touched.
    pub fn retry_heart_rate(&mut self) {
        if !self.heart_radio_enabled {
            return;
        }
        if self
            .heart
            .as_ref()
            .is_some_and(|link| heart::is_connected(&link.state()))
        {
            return;
        }
        if let Some(link) = self.heart.as_mut() {
            link.rescan();
            self.heart_auto_query = self
                .settings
                .heart_rate_id
                .clone()
                .filter(|id| !id.trim().is_empty());
            self.poll_heart_auto();
            self.note_heart_events();
        } else {
            self.open_heart();
        }
    }

    /// Forget the remembered strap and disconnect it.
    ///
    /// Later launches do not reconnect. The trainer link stays up.
    pub fn forget_heart_rate(&mut self) {
        self.settings.heart_rate_id = None;
        self.settings.heart_rate_name = None;
        self.heart_auto_query = None;
        if let Some(link) = self.heart.as_mut() {
            link.disconnect();
        }
        self.note_heart_events();
    }

    /// Lifecycle of the strap link.
    ///
    /// [`ConnectionState::Disconnected`] when no link was installed.
    #[must_use]
    pub fn heart_rate_state(&self) -> ConnectionState {
        if let Some(link) = self.heart.as_ref() {
            return link.state();
        }
        if let Some(err) = &self.heart_error {
            return ConnectionState::Failed(err.clone());
        }
        ConnectionState::Disconnected
    }

    /// Name of the connected strap, or the remembered name when the link is down.
    #[must_use]
    pub fn heart_rate_name(&self) -> Option<String> {
        self.heart
            .as_ref()
            .and_then(|link| link.name())
            .or_else(|| self.settings.heart_rate_name.clone())
    }

    /// Heart-rate row on Settings, Title, and Pause.
    #[must_use]
    pub fn heart_rate_menu_line(&self) -> String {
        heart::menu_line(
            self.heart_rate_state(),
            self.heart_rate_name().as_deref(),
            self.heart_radio_enabled,
        )
    }

    /// Advance the ride by `dt_s` seconds and return the new telemetry.
    ///
    /// A zero, negative, or non-finite `dt_s` does not move the bike. The
    /// rest of the tick still runs: a trainer that has just connected becomes
    /// the active source, a grade is sent when the link is up and
    /// [`Settings::control_trainer`] is set, and telemetry is published when
    /// the dashboard is already listening. The call does not sleep, join, or
    /// wait on the network. A dashboard that is still starting receives nothing.
    ///
    /// When a room is open, the tick polls it first and passes `dt_s` through.
    /// The room caps a long frame. That poll does not sleep. After the phase
    /// is [`RidePhase::Ended`] the room is not polled; [`Self::leave_room`]
    /// still works.
    ///
    /// Power comes from the active source. A real trainer with no fresh
    /// sample, or a link that is not [`ConnectionState::Connected`], counts
    /// as 0 W. The last wattage is not reused.
    pub(in crate::session) fn with_strap_heart(&self, mut observed: Observation) -> Observation {
        if let Some(bpm) = self
            .heart
            .as_ref()
            .and_then(|link| heart::strap_bpm_u8(link.as_ref()))
        {
            observed.heart_rate_bpm = Some(bpm);
            observed.physics.heart_rate_bpm = Some(bpm);
        }
        observed
    }

    pub(in crate::session) fn open_heart(&mut self) {
        if !self.heart_radio_enabled {
            self.disconnect_heart();
            return;
        }
        let Some(factory) = self.heart_factory.as_mut() else {
            return;
        };
        match factory.spawn() {
            Ok(link) => {
                self.heart = Some(link);
                self.heart_error = None;
                self.heart_auto_query = self
                    .settings
                    .heart_rate_id
                    .clone()
                    .filter(|id| !id.trim().is_empty());
                self.poll_heart_auto();
                self.note_heart_events();
            }
            Err(err) => {
                self.heart = None;
                self.heart_error = Some(err);
            }
        }
    }

    pub(in crate::session) fn disconnect_heart(&mut self) {
        if let Some(mut link) = self.heart.take() {
            link.disconnect();
        }
        self.heart_error = None;
        self.note_heart_events();
    }

    /// Connect a remembered strap once it appears in the shared discovery list.
    ///
    /// Same matching rule as [`Self::connect_heart_rate`]: address, remembered
    /// name, or a name fragment. Updates [`Settings::heart_rate_id`] when the
    /// saved name matches and the address changed. Does not connect nearby
    /// straps the rider has not saved.
    pub(in crate::session) fn poll_heart_auto(&mut self) {
        let Some(query) = self.heart_auto_query.clone() else {
            return;
        };
        let Some(link) = self.heart.as_ref() else {
            return;
        };
        if heart::is_connected(&link.state()) {
            self.heart_auto_query = None;
            return;
        }
        let saved_id = self.settings.heart_rate_id.as_deref();
        let saved_name = self.settings.heart_rate_name.as_deref();
        let needle = query.to_ascii_lowercase();
        let matched = link.discovered().into_iter().find(|sensor| {
            heart::remembered(&sensor.id, &sensor.name, saved_id, saved_name)
                || sensor.id.eq_ignore_ascii_case(&query)
                || sensor.name.to_ascii_lowercase().contains(&needle)
        });
        let Some(sensor) = matched else {
            return;
        };
        self.heart_auto_query = None;
        self.settings.heart_rate_id = Some(sensor.id.clone());
        self.settings.heart_rate_name = Some(sensor.name.clone());
        if let Some(link) = self.heart.as_mut() {
            link.connect(&sensor.id);
        }
        self.note_heart_events();
    }

    pub(in crate::session) fn note_heart_events(&mut self) {
        let connected = self
            .heart
            .as_ref()
            .is_some_and(|link| heart::is_connected(&link.state()));
        if connected && !self.heart_was_connected {
            let name = self
                .heart
                .as_ref()
                .and_then(|link| link.name())
                .or_else(|| self.settings.heart_rate_name.clone())
                .unwrap_or_else(|| "Heart rate".to_owned());
            if self.settings.heart_rate_name.is_none() {
                self.settings.heart_rate_name = Some(name.clone());
            }
            self.events.push(RideEvent::HeartRateConnected { name });
            self.heart_was_connected = true;
        } else if !connected && self.heart_was_connected {
            let name = self
                .settings
                .heart_rate_name
                .clone()
                .or_else(|| self.heart.as_ref().and_then(|link| link.name()))
                .unwrap_or_else(|| "Heart rate".to_owned());
            self.events.push(RideEvent::HeartRateLost { name });
            self.heart_was_connected = false;
        }
    }
}
