//! Heart-rate strap link, separate from the trainer.

use pp_trainer::{ConnectionState, DiscoveredSensor, HeartRateLink};

/// One row of the heart-rate strap list.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SensorEntry {
    /// Bluetooth address or the id the strap reported.
    pub id: String,
    /// Advertised name.
    pub name: String,
    /// Received signal strength, in dBm, when the adapter reported it.
    pub rssi_dbm: Option<i16>,
    /// Signal bars, from 0 to 4. See [`crate::signal_bars`].
    pub bars: u8,
    /// `true` when this row matches the remembered strap.
    pub remembered: bool,
}

/// Builds the strap link a [`crate::Session`] keeps beside the trainer.
///
/// The session spawns at most one link. With no factory, nothing is spawned.
pub trait HeartRateFactory: Send {
    /// Start scanning for heart-rate straps.
    ///
    /// # Errors
    ///
    /// The string is a short reason the link could not be started. The ride
    /// continues with no strap.
    fn spawn(&mut self) -> Result<Box<dyn HeartRateLink>, String>;
}

/// Opens a real Bluetooth heart-rate strap.
///
/// The trainer link is left alone. [`pp_trainer::spawn_ble_heart_rate`] runs
/// on its own background thread.
#[derive(Debug, Default, Clone, Copy)]
pub struct BleHeartRateFactory;

impl HeartRateFactory for BleHeartRateFactory {
    fn spawn(&mut self) -> Result<Box<dyn HeartRateLink>, String> {
        pp_trainer::spawn_ble_heart_rate()
    }
}

pub(crate) fn remembered(
    id: &str,
    name: &str,
    saved_id: Option<&str>,
    saved_name: Option<&str>,
) -> bool {
    if let Some(saved) = saved_id.map(str::trim).filter(|saved| !saved.is_empty())
        && (id.eq_ignore_ascii_case(saved)
            || name
                .to_ascii_lowercase()
                .contains(&saved.to_ascii_lowercase()))
    {
        return true;
    }
    if let Some(saved) = saved_name.map(str::trim).filter(|saved| !saved.is_empty()) {
        return name.eq_ignore_ascii_case(saved) || id.eq_ignore_ascii_case(saved);
    }
    false
}

pub(crate) fn entry(
    sensor: &DiscoveredSensor,
    saved_id: Option<&str>,
    saved_name: Option<&str>,
) -> SensorEntry {
    SensorEntry {
        id: sensor.id.clone(),
        name: sensor.name.clone(),
        rssi_dbm: sensor.rssi_dbm,
        bars: crate::signal::signal_bars(sensor.rssi_dbm),
        remembered: remembered(&sensor.id, &sensor.name, saved_id, saved_name),
    }
}

pub(crate) fn strap_bpm_u8(link: &dyn HeartRateLink) -> Option<u8> {
    let bpm = link.bpm()?;
    Some(u8::try_from(bpm).unwrap_or(u8::MAX))
}

pub(crate) fn is_connected(state: &ConnectionState) -> bool {
    matches!(state, ConnectionState::Connected)
}

/// Settings menu line for the heart-rate row and strap list header.
///
/// When `radio_expected` is false (`--no-bluetooth`), the UI must not claim a
/// scan is in progress.
#[must_use]
pub fn menu_line(state: ConnectionState, name: Option<&str>, radio_expected: bool) -> String {
    if !radio_expected {
        return match state {
            ConnectionState::Connected => name
                .map(ToOwned::to_owned)
                .unwrap_or_else(|| "Connected".to_owned()),
            ConnectionState::Failed(reason) => reason,
            _ => "Bluetooth unavailable".to_owned(),
        };
    }
    match state {
        ConnectionState::Scanning => "Scanning".to_owned(),
        ConnectionState::Connecting => "Connecting".to_owned(),
        ConnectionState::Connected => name
            .map(ToOwned::to_owned)
            .unwrap_or_else(|| "Connected".to_owned()),
        ConnectionState::Failed(reason) => reason,
        ConnectionState::Disconnected => "Not paired".to_owned(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_trainer::ConnectionState;

    #[test]
    fn menu_line_without_radio_never_claims_scan() {
        assert_eq!(
            menu_line(ConnectionState::Scanning, None, false),
            "Bluetooth unavailable"
        );
        assert_eq!(
            menu_line(ConnectionState::Connecting, None, false),
            "Bluetooth unavailable"
        );
        assert_eq!(
            menu_line(ConnectionState::Disconnected, None, false),
            "Bluetooth unavailable"
        );
    }

    #[test]
    fn menu_line_keeps_connected_strap_name_without_radio() {
        assert_eq!(
            menu_line(ConnectionState::Connected, Some("HRM-Dual"), false),
            "HRM-Dual"
        );
    }

    #[test]
    fn menu_line_with_radio_reports_scanning() {
        assert_eq!(menu_line(ConnectionState::Scanning, None, true), "Scanning");
    }
}
