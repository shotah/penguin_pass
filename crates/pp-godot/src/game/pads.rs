use super::imports::*;

/// Which radio wrote a hold. One radio dropping must not clear the other.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PadSource {
    Zwift,
    OpenBike,
}

/// Hold a radio can keep. Both radios release through this.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PadHold {
    Up,
    Down,
    Brake,
    Steer,
    Look,
}

/// One radio's held power, brake, look, and steer.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct PadSide {
    up: bool,
    down: bool,
    brake: bool,
    brake_amount: f32,
    /// Analog look yaw, `-1..=1`. Applied each riding frame.
    look: f32,
    /// Last analog steer side: `-1` left, `1` right, `0` dead zone.
    steer_dir: i8,
}

/// Held pad power and brake. Zwift and OpenBikeControl each keep a side.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct PadHolds {
    zwift: PadSide,
    openbike: PadSide,
}

impl PadHolds {
    pub(crate) fn side(&self, source: PadSource) -> &PadSide {
        match source {
            PadSource::Zwift => &self.zwift,
            PadSource::OpenBike => &self.openbike,
        }
    }

    pub(crate) fn side_mut(&mut self, source: PadSource) -> &mut PadSide {
        match source {
            PadSource::Zwift => &mut self.zwift,
            PadSource::OpenBike => &mut self.openbike,
        }
    }

    pub(crate) fn up(&self) -> bool {
        self.zwift.up || self.openbike.up
    }

    pub(crate) fn down(&self) -> bool {
        self.zwift.down || self.openbike.down
    }

    pub(crate) fn brake(&self) -> bool {
        self.zwift.brake || self.openbike.brake
    }

    pub(crate) fn brake_amount(&self) -> f32 {
        self.zwift.brake_amount.max(self.openbike.brake_amount)
    }

    pub(crate) fn look(&self) -> f32 {
        if self.openbike.look != 0.0 {
            self.openbike.look
        } else {
            self.zwift.look
        }
    }

    pub(crate) fn steer_dir(&self, source: PadSource) -> i8 {
        self.side(source).steer_dir
    }

    pub(crate) fn set_up(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).up = held;
    }

    pub(crate) fn set_down(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).down = held;
    }

    pub(crate) fn set_brake(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).brake = held;
    }

    pub(crate) fn set_brake_amount(&mut self, source: PadSource, amount: f32) {
        self.side_mut(source).brake_amount = amount;
    }

    pub(crate) fn set_look(&mut self, source: PadSource, look: f32) {
        self.side_mut(source).look = look;
    }

    pub(crate) fn set_steer_dir(&mut self, source: PadSource, dir: i8) {
        self.side_mut(source).steer_dir = dir;
    }

    pub(crate) fn clear(&mut self) {
        *self = Self::default();
    }

    pub(crate) fn clear_source(&mut self, source: PadSource) {
        *self.side_mut(source) = PadSide::default();
    }

    pub(crate) fn clear_brake(&mut self) {
        self.zwift.brake = false;
        self.zwift.brake_amount = 0.0;
        self.openbike.brake = false;
        self.openbike.brake_amount = 0.0;
    }

    pub(crate) fn clear_look_and_steer(&mut self) {
        self.zwift.look = 0.0;
        self.zwift.steer_dir = 0;
        self.openbike.look = 0.0;
        self.openbike.steer_dir = 0;
    }

    pub(crate) fn release_hold(&mut self, source: PadSource, hold: PadHold) {
        match hold {
            PadHold::Up => self.set_up(source, false),
            PadHold::Down => self.set_down(source, false),
            PadHold::Brake => {
                self.set_brake(source, false);
                self.set_brake_amount(source, 0.0);
            }
            PadHold::Steer => self.set_steer_dir(source, 0),
            PadHold::Look => self.set_look(source, 0.0),
        }
    }

    /// Release the hold this Zwift button was keeping.
    pub(crate) fn release_zwift(&mut self, button: pp_controllers::Button) {
        if matches!(
            button,
            pp_controllers::Button::Up
                | pp_controllers::Button::Plus
                | pp_controllers::Button::ShiftUp
                | pp_controllers::Button::ShiftUpRight
                | pp_controllers::Button::ShiftDownRight
                | pp_controllers::Button::PowerUpRight
        ) {
            self.release_hold(PadSource::Zwift, PadHold::Up);
        }
        if matches!(
            button,
            pp_controllers::Button::Down
                | pp_controllers::Button::Minus
                | pp_controllers::Button::ShiftDown
                | pp_controllers::Button::ShiftDownLeft
                | pp_controllers::Button::ShiftUpLeft
                | pp_controllers::Button::PowerUpLeft
        ) {
            self.release_hold(PadSource::Zwift, PadHold::Down);
        }
        if matches!(button, pp_controllers::Button::B) {
            self.release_hold(PadSource::Zwift, PadHold::Brake);
        }
    }

    /// Release the hold this OpenBikeControl ID was keeping.
    pub(crate) fn release_openbike(&mut self, button_id: u8) {
        if matches!(
            button_id,
            pp_controllers::ID_SHIFT_UP
                | pp_controllers::ID_UP
                | pp_controllers::ID_INCREASE_DIFFICULTY
        ) {
            self.release_hold(PadSource::OpenBike, PadHold::Up);
        }
        if matches!(
            button_id,
            pp_controllers::ID_SHIFT_DOWN
                | pp_controllers::ID_DOWN
                | pp_controllers::ID_DECREASE_DIFFICULTY
        ) {
            self.release_hold(PadSource::OpenBike, PadHold::Down);
        }
        if button_id == pp_controllers::ID_BRAKE {
            self.release_hold(PadSource::OpenBike, PadHold::Brake);
        }
        if button_id == pp_controllers::ID_STEER_ANGLE {
            self.release_hold(PadSource::OpenBike, PadHold::Steer);
        }
        if button_id == pp_controllers::ID_LOOK_AROUND {
            self.release_hold(PadSource::OpenBike, PadHold::Look);
        }
    }
}

/// BLE and mDNS OpenBikeControl links. The frame loop drains both.
pub(crate) struct OpenBikeHub {
    ble: Option<Box<dyn pp_controllers::OpenBikeLink>>,
    mdns: Option<Box<dyn pp_controllers::OpenBikeLink>>,
    /// Last battery percent reported by each connected remote.
    battery: HashMap<String, u8>,
}

impl OpenBikeHub {
    pub(crate) fn new() -> Self {
        Self {
            ble: None,
            mdns: None,
            battery: HashMap::new(),
        }
    }

    pub(crate) fn is_idle(&self) -> bool {
        self.ble.is_none() && self.mdns.is_none()
    }

    pub(crate) fn start(&mut self) {
        if self.ble.is_none()
            && let Ok(mut link) = pp_controllers::spawn_ble_openbike()
        {
            link.connect_all();
            self.ble = Some(link);
        }
        if self.mdns.is_none()
            && let Ok(mut link) = pp_controllers::spawn_mdns_openbike()
        {
            link.connect_all();
            self.mdns = Some(link);
        }
    }

    pub(crate) fn stop(&mut self) -> bool {
        let mut dropped = false;
        if let Some(mut link) = self.ble.take() {
            link.disconnect();
            dropped = true;
        }
        if let Some(mut link) = self.mdns.take() {
            link.disconnect();
            dropped = true;
        }
        self.battery.clear();
        dropped
    }

    pub(crate) fn state(&self) -> Option<pp_controllers::LinkState> {
        let ble = self.ble.as_ref().map(|link| link.state());
        let mdns = self.mdns.as_ref().map(|link| link.state());
        combine_link_state(ble.as_ref(), mdns.as_ref())
    }

    pub(crate) fn drain_events(&mut self) -> Vec<pp_controllers::OpenBikeEvent> {
        let mut events = Vec::new();
        if let Some(link) = self.ble.as_mut() {
            events.extend(link.drain_events());
        }
        if let Some(link) = self.mdns.as_mut() {
            events.extend(link.drain_events());
        }
        for event in &events {
            match event {
                pp_controllers::OpenBikeEvent::Battery { id, percent, .. } => {
                    self.battery.insert(id.clone(), *percent);
                }
                pp_controllers::OpenBikeEvent::Status { id, status } => {
                    if let Some(percent) = status.battery_percent {
                        self.battery.insert(id.clone(), percent);
                    }
                }
                pp_controllers::OpenBikeEvent::Disconnected { id, .. } => {
                    self.battery.remove(id);
                }
                _ => {}
            }
        }
        events
    }

    /// Lowest reported charge among connected remotes, when any have reported.
    pub(crate) fn battery_percent(&self) -> Option<u8> {
        self.battery.values().copied().min()
    }

    pub(crate) fn send_haptic(&mut self, id: &str, command: pp_controllers::HapticCommand) {
        if let Some(link) = self.ble.as_mut() {
            link.send_haptic(id, command);
        }
        if let Some(link) = self.mdns.as_mut() {
            link.send_haptic(id, command);
        }
    }
}
fn combine_link_state(
    left: Option<&pp_controllers::LinkState>,
    right: Option<&pp_controllers::LinkState>,
) -> Option<pp_controllers::LinkState> {
    match (left, right) {
        (None, None) => None,
        (Some(state), None) | (None, Some(state)) => Some(state.clone()),
        (Some(left), Some(right)) => Some(merge_link_state(left, right)),
    }
}

fn merge_link_state(
    left: &pp_controllers::LinkState,
    right: &pp_controllers::LinkState,
) -> pp_controllers::LinkState {
    let count = connected_count(left) + connected_count(right);
    if count > 0 {
        return pp_controllers::LinkState::Connected(count);
    }
    if link_live(left) || link_live(right) {
        return pp_controllers::LinkState::Scanning;
    }
    if matches!(left, pp_controllers::LinkState::Unavailable)
        || matches!(right, pp_controllers::LinkState::Unavailable)
    {
        return pp_controllers::LinkState::Unavailable;
    }
    match (left, right) {
        (pp_controllers::LinkState::Failed(reason), _)
        | (_, pp_controllers::LinkState::Failed(reason)) => {
            pp_controllers::LinkState::Failed(reason.clone())
        }
        _ => pp_controllers::LinkState::Unavailable,
    }
}

fn connected_count(state: &pp_controllers::LinkState) -> usize {
    match state {
        pp_controllers::LinkState::Connected(count) => *count,
        _ => 0,
    }
}

fn link_live(state: &pp_controllers::LinkState) -> bool {
    matches!(
        state,
        pp_controllers::LinkState::Idle
            | pp_controllers::LinkState::Scanning
            | pp_controllers::LinkState::Connecting
    )
}
