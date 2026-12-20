//! An OpenBikeControl link with no radio.
//!
//! Tests and the game's fake mode push events and a discovered list. Nothing
//! here sleeps or opens a socket.
//!
//! [`crate::ControllerLink`] is Zwift-shaped: [`crate::DiscoveredController`]
//! carries [`crate::DeviceKind`] and [`crate::Side`], and [`crate::ControllerEvent`]
//! names Zwift [`crate::Button`] bits. OpenBikeControl discovery has
//! manufacturer, model, and transport, and its controls are semantic button
//! IDs. Widening `ControllerLink` would mix two vocabularies, so this module
//! owns [`OpenBikeLink`], [`DiscoveredOpenBike`], and [`OpenBikeEvent`].
//! [`crate::LinkState`] is reused: Idle / Scanning / Connecting / Connected /
//! Failed / Unavailable already cover both radios.

use crate::{DeviceStatus, HapticCommand, LinkState};

/// At most this many events stay queued. Oldest is dropped past the cap,
/// matching the Zwift BLE queue in `ble.rs`.
pub const MAX_QUEUED_EVENTS: usize = 512;

/// Which path found or holds an OpenBikeControl device.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum OpenBikeTransport {
    /// Bluetooth LE, service `d273f680-d548-419d-b9d1-fa0472345229`.
    Ble,
    /// mDNS `_openbikecontrol._tcp.local.` and a TCP session.
    Mdns,
}

/// An OpenBikeControl device seen while scanning or browsing. Connecting is
/// separate.
///
/// Zwift [`crate::DiscoveredController`] is not reused: that type owns
/// `DeviceKind` and `Side`. OpenBikeControl advertisements carry manufacturer,
/// model, and a transport instead.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiscoveredOpenBike {
    /// Stable device id: Bluetooth address, or the mDNS TXT `id` when present.
    pub id: String,
    /// Advertised name, or the id when the device has none.
    pub name: String,
    /// Received signal strength, in dBm, when the adapter reported it.
    /// mDNS discoveries leave this empty.
    pub rssi_dbm: Option<i16>,
    /// Device Information manufacturer, when the device reported it.
    pub manufacturer: Option<String>,
    /// Device Information model, when the device reported it.
    pub model: Option<String>,
    /// BLE or mDNS.
    pub transport: OpenBikeTransport,
}

/// Something the frame loop should apply from an OpenBikeControl device.
///
/// Zwift [`crate::ControllerEvent`] is not reused: Zwift [`crate::Button`]
/// names bit and field names (`ShiftUpLeft`, `PowerUpRight`). OpenBikeControl
/// IDs are semantic (`0x01` Shift Up). `id` is [`DiscoveredOpenBike::id`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum OpenBikeEvent {
    /// A control went down, or an analog sample arrived.
    ///
    /// `state` is the protocol byte: `0x01` pressed, `0x02`–`0xFF` analog.
    Press {
        /// Device id.
        id: String,
        /// Standard or custom button ID.
        button_id: u8,
        /// Protocol state byte.
        state: u8,
    },
    /// A control came up (`state` `0x00`).
    Release {
        /// Device id.
        id: String,
        /// Standard or custom button ID.
        button_id: u8,
    },
    /// The session is up and button reports can arrive.
    Connected {
        /// Device id.
        id: String,
        /// Name captured when the link came up.
        name: String,
    },
    /// The link dropped, or the game asked to disconnect.
    Disconnected {
        /// Device id.
        id: String,
        /// Name captured when the link came up.
        name: String,
    },
    /// Battery percentage from Battery Service or a later status sample.
    Battery {
        /// Device id.
        id: String,
        /// Device name.
        name: String,
        /// Charge, from 0 to 100.
        percent: u8,
    },
    /// Device status (`0x02`), mDNS only. `ready` false means the bridge is
    /// up but the underlying remote is not; keep the TCP link.
    Status {
        /// Device id.
        id: String,
        /// Decoded status payload.
        status: DeviceStatus,
    },
}

/// What the frame loop needs from OpenBikeControl devices.
///
/// Methods return promptly. They do not wait on a radio, a socket, or a timer.
/// Same contract as [`crate::ControllerLink`]. [`crate::LinkState`] is reused;
/// this trait is separate because discovery and events are OpenBikeControl
/// types, not Zwift ones.
pub trait OpenBikeLink: Send {
    /// The current lifecycle state.
    fn state(&self) -> LinkState;

    /// OpenBikeControl devices seen since the scan started, strongest signal
    /// first when RSSI is known.
    fn discovered(&self) -> Vec<DiscoveredOpenBike>;

    /// Connect every discovered OpenBikeControl device and keep retrying.
    ///
    /// Returns when the request is recorded. Poll [`Self::state`] for
    /// [`LinkState::Connected`] or [`LinkState::Failed`]. A later advertisement
    /// is connected too.
    fn connect_all(&mut self);

    /// Drop every link and stop retrying. Scanning continues on a BLE link.
    fn disconnect(&mut self);

    /// Events queued since the last call, in arrival order.
    ///
    /// Non-blocking. The queue keeps at most [`MAX_QUEUED_EVENTS`] events and
    /// drops the oldest past that, so a stalled frame loop cannot grow it
    /// without bound.
    fn drain_events(&mut self) -> Vec<OpenBikeEvent>;

    /// Queue a haptic write for `id`. Returns immediately. The background
    /// link thread performs the write. A missing motor still accepts it.
    ///
    /// Default is a no-op so a stand-in that does not record haptics still
    /// compiles. Object-safe: no `Self` in the signature.
    fn send_haptic(&mut self, id: &str, command: HapticCommand) {
        let _ = (id, command);
    }
}

/// Scripted stand-in for a later OpenBikeControl BLE or mDNS link.
///
/// Starts [`LinkState::Idle`]. [`OpenBikeLink::connect_all`] marks every
/// discovered device connected and queues an [`OpenBikeEvent::Connected`] for
/// each one that was not already up. [`OpenBikeLink::disconnect`] queues the
/// matching [`OpenBikeEvent::Disconnected`] events.
#[derive(Debug, Clone)]
pub struct SimOpenBike {
    state: LinkState,
    discovered: Vec<DiscoveredOpenBike>,
    connected: Vec<DiscoveredOpenBike>,
    events: std::collections::VecDeque<OpenBikeEvent>,
    last_haptic: Option<(String, HapticCommand)>,
}

impl SimOpenBike {
    /// An idle link with nothing discovered.
    #[must_use]
    pub fn new() -> Self {
        Self {
            state: LinkState::Idle,
            discovered: Vec::new(),
            connected: Vec::new(),
            events: std::collections::VecDeque::new(),
            last_haptic: None,
        }
    }

    /// Last [`OpenBikeLink::send_haptic`] call, for tests.
    #[must_use]
    pub fn last_haptic(&self) -> Option<(&str, HapticCommand)> {
        self.last_haptic
            .as_ref()
            .map(|(id, command)| (id.as_str(), *command))
    }

    /// Queue an event for the next [`OpenBikeLink::drain_events`] call.
    ///
    /// Drops the oldest event when the queue already holds
    /// [`MAX_QUEUED_EVENTS`].
    pub fn push(&mut self, event: OpenBikeEvent) {
        enqueue(&mut self.events, event);
    }

    /// Replace the discovered list. Does not connect or disconnect by itself.
    pub fn set_discovered(&mut self, found: Vec<DiscoveredOpenBike>) {
        self.discovered = found;
    }

    /// [`LinkState::Failed`]. Later `connect_all` calls do nothing.
    pub fn fail(&mut self, reason: impl Into<String>) {
        self.state = LinkState::Failed(reason.into());
    }

    /// [`LinkState::Unavailable`]. Later `connect_all` calls do nothing.
    pub fn unavailable(&mut self) {
        self.state = LinkState::Unavailable;
    }
}

impl Default for SimOpenBike {
    fn default() -> Self {
        Self::new()
    }
}

impl OpenBikeLink for SimOpenBike {
    fn state(&self) -> LinkState {
        self.state.clone()
    }

    fn discovered(&self) -> Vec<DiscoveredOpenBike> {
        self.discovered.clone()
    }

    fn connect_all(&mut self) {
        if matches!(self.state, LinkState::Failed(_) | LinkState::Unavailable) {
            return;
        }
        if self.discovered.is_empty() {
            self.state = LinkState::Scanning;
            return;
        }
        for device in &self.discovered {
            if self.connected.iter().any(|live| live.id == device.id) {
                continue;
            }
            enqueue(
                &mut self.events,
                OpenBikeEvent::Connected {
                    id: device.id.clone(),
                    name: device.name.clone(),
                },
            );
            self.connected.push(device.clone());
        }
        self.state = LinkState::Connected(self.connected.len());
    }

    fn disconnect(&mut self) {
        for device in self.connected.drain(..) {
            enqueue(
                &mut self.events,
                OpenBikeEvent::Disconnected {
                    id: device.id,
                    name: device.name,
                },
            );
        }
        if !matches!(self.state, LinkState::Failed(_) | LinkState::Unavailable) {
            self.state = LinkState::Idle;
        }
    }

    fn drain_events(&mut self) -> Vec<OpenBikeEvent> {
        self.events.drain(..).collect()
    }

    fn send_haptic(&mut self, id: &str, command: HapticCommand) {
        self.last_haptic = Some((id.to_string(), command));
    }
}

fn enqueue(events: &mut std::collections::VecDeque<OpenBikeEvent>, event: OpenBikeEvent) {
    if events.len() >= MAX_QUEUED_EVENTS {
        events.pop_front();
    }
    events.push_back(event);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{HAPTIC_SHORT, ID_SHIFT_UP, STATE_PRESSED};

    fn remote(id: &str) -> DiscoveredOpenBike {
        DiscoveredOpenBike {
            id: id.to_string(),
            name: format!("Remote {id}"),
            rssi_dbm: Some(-50),
            manufacturer: Some("Stages".into()),
            model: Some("SB200".into()),
            transport: OpenBikeTransport::Ble,
        }
    }

    #[test]
    fn connect_all_then_disconnect_is_scripted() {
        let mut sim = SimOpenBike::new();
        assert_eq!(sim.state(), LinkState::Idle);
        assert!(sim.drain_events().is_empty());

        sim.set_discovered(vec![remote("AA"), remote("BB")]);
        sim.connect_all();
        assert_eq!(sim.state(), LinkState::Connected(2));
        let events = sim.drain_events();
        assert!(matches!(
            &events[0],
            OpenBikeEvent::Connected { id, name }
                if id == "AA" && name == "Remote AA"
        ));
        assert!(matches!(
            &events[1],
            OpenBikeEvent::Connected { id, name }
                if id == "BB" && name == "Remote BB"
        ));

        sim.connect_all();
        assert!(sim.drain_events().is_empty());

        sim.disconnect();
        assert_eq!(sim.state(), LinkState::Idle);
        let events = sim.drain_events();
        assert_eq!(events.len(), 2);
        assert!(matches!(events[0], OpenBikeEvent::Disconnected { .. }));
    }

    #[test]
    fn drain_returns_queued_events_in_order() {
        let mut sim = SimOpenBike::new();
        sim.push(OpenBikeEvent::Press {
            id: "AA".into(),
            button_id: ID_SHIFT_UP,
            state: STATE_PRESSED,
        });
        sim.push(OpenBikeEvent::Release {
            id: "AA".into(),
            button_id: ID_SHIFT_UP,
        });
        sim.push(OpenBikeEvent::Battery {
            id: "AA".into(),
            name: "Remote AA".into(),
            percent: 80,
        });
        sim.push(OpenBikeEvent::Status {
            id: "AA".into(),
            status: DeviceStatus {
                battery_percent: Some(80),
                ready: true,
            },
        });
        let events = sim.drain_events();
        assert_eq!(events.len(), 4);
        assert!(matches!(
            &events[0],
            OpenBikeEvent::Press {
                button_id: ID_SHIFT_UP,
                state: STATE_PRESSED,
                ..
            }
        ));
        assert!(matches!(&events[1], OpenBikeEvent::Release { .. }));
        assert!(matches!(
            &events[2],
            OpenBikeEvent::Battery { percent: 80, .. }
        ));
        assert!(matches!(
            &events[3],
            OpenBikeEvent::Status {
                status: DeviceStatus { ready: true, .. },
                ..
            }
        ));
        assert!(sim.drain_events().is_empty());
    }

    #[test]
    fn queue_drops_the_oldest_past_the_cap() {
        let mut sim = SimOpenBike::new();
        for i in 0..=MAX_QUEUED_EVENTS {
            sim.push(OpenBikeEvent::Press {
                id: format!("{i}"),
                button_id: ID_SHIFT_UP,
                state: STATE_PRESSED,
            });
        }
        let events = sim.drain_events();
        assert_eq!(events.len(), MAX_QUEUED_EVENTS);
        assert!(matches!(
            &events[0],
            OpenBikeEvent::Press { id, .. } if id == "1"
        ));
        assert!(matches!(
            events.last(),
            Some(OpenBikeEvent::Press { id, .. }) if id == &MAX_QUEUED_EVENTS.to_string()
        ));
        assert!(sim.drain_events().is_empty());
    }

    #[test]
    fn a_failed_link_does_not_connect() {
        let mut sim = SimOpenBike::new();
        sim.set_discovered(vec![remote("AA")]);
        sim.fail("radio off");
        sim.connect_all();
        assert_eq!(sim.state(), LinkState::Failed("radio off".into()));
        assert!(sim.drain_events().is_empty());
        sim.unavailable();
        sim.connect_all();
        assert_eq!(sim.state(), LinkState::Unavailable);
    }

    #[test]
    fn connect_with_nothing_in_range_scans() {
        let mut sim = SimOpenBike::new();
        sim.connect_all();
        assert_eq!(sim.state(), LinkState::Scanning);
    }

    #[test]
    fn send_haptic_records_the_last_command() {
        let mut sim = SimOpenBike::new();
        assert!(sim.last_haptic().is_none());
        let short = HapticCommand {
            pattern: HAPTIC_SHORT,
            duration: 0,
            intensity: 0,
        };
        sim.send_haptic("AA", short);
        assert_eq!(sim.last_haptic(), Some(("AA", short)));
        sim.send_haptic("BB", short);
        assert_eq!(sim.last_haptic(), Some(("BB", short)));
    }
}
