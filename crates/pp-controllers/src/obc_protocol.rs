//! OpenBikeControl bytes.
//!
//! Encode and decode the four message types from the OpenBikeControl
//! specification (PROTOCOL.md, BLE.md, MDNS.md, revision 2026-10). No radio
//! and no sockets. Zwift frames stay in [`crate::protocol`].
//!
//! Analog scales live here so a later mapper converts one decoded sample
//! instead of re-reading the spec tables.

use uuid::Uuid;

/// Primary service. Scan filter and advertisement match.
/// `d273f680-d548-419d-b9d1-fa0472345229`.
pub const OBC_SERVICE: Uuid = Uuid::from_u128(0xd273_f680_d548_419d_b9d1_fa04_7234_5229);

/// Button state. Read and notify. `d273f681-d548-419d-b9d1-fa0472345229`.
pub const OBC_BUTTON_STATE_CHAR: Uuid = Uuid::from_u128(0xd273_f681_d548_419d_b9d1_fa04_7234_5229);

/// Haptic feedback. Write. `d273f682-d548-419d-b9d1-fa0472345229`.
pub const OBC_HAPTIC_CHAR: Uuid = Uuid::from_u128(0xd273_f682_d548_419d_b9d1_fa04_7234_5229);

/// App information. Write. `d273f683-d548-419d-b9d1-fa0472345229`.
pub const OBC_APP_INFO_CHAR: Uuid = Uuid::from_u128(0xd273_f683_d548_419d_b9d1_fa04_7234_5229);

/// Button state, device to app.
pub const MSG_BUTTON_STATE: u8 = 0x01;
/// Device status, device to app, mDNS only.
pub const MSG_DEVICE_STATUS: u8 = 0x02;
/// Haptic feedback, app to device.
pub const MSG_HAPTIC: u8 = 0x03;
/// App information, app to device.
pub const MSG_APP_INFO: u8 = 0x04;

/// App-info format version.
pub const APP_INFO_VERSION: u8 = 0x01;
/// App id written in [`encode_penguin_pass_app_info`].
pub const APP_ID: &str = "penguin-pass";
/// Spec cap on app id and app version, in bytes.
pub const MAX_APP_STRING_LEN: usize = 32;
/// Virtual gears Penguin Pass clamps a Gear Set onto.
pub const VIRTUAL_GEAR_MAX: u8 = 24;

/// Released / off.
pub const STATE_RELEASED: u8 = 0x00;
/// Pressed / on. Analog encodings treat this as a digital press or a no-op.
pub const STATE_PRESSED: u8 = 0x01;

/// Battery byte that means the device has no reading.
pub const BATTERY_NONE: u8 = 0xFF;
/// Status `connected` byte: the remote is ready for input.
pub const STATUS_READY: u8 = 0x01;

/// Shift Up.
pub const ID_SHIFT_UP: u8 = 0x01;
/// Shift Down.
pub const ID_SHIFT_DOWN: u8 = 0x02;
/// Gear Set, flat 1-based index.
pub const ID_GEAR_SET: u8 = 0x03;
/// Chainring Set.
pub const ID_CHAINRING_SET: u8 = 0x04;
/// Cassette Set.
pub const ID_CASSETTE_SET: u8 = 0x05;
/// Up.
pub const ID_UP: u8 = 0x10;
/// Down.
pub const ID_DOWN: u8 = 0x11;
/// Left.
pub const ID_LEFT: u8 = 0x12;
/// Right.
pub const ID_RIGHT: u8 = 0x13;
/// Select / Confirm.
pub const ID_SELECT: u8 = 0x14;
/// Back / Cancel.
pub const ID_BACK: u8 = 0x15;
/// Menu.
pub const ID_MENU: u8 = 0x16;
/// Home.
pub const ID_HOME: u8 = 0x17;
/// Steer Left.
pub const ID_STEER_LEFT: u8 = 0x18;
/// Steer Right.
pub const ID_STEER_RIGHT: u8 = 0x19;
/// Brake.
pub const ID_BRAKE: u8 = 0x1A;
/// Steering Angle.
pub const ID_STEER_ANGLE: u8 = 0x1B;
/// Look Around.
pub const ID_LOOK_AROUND: u8 = 0x1C;
/// Emote.
pub const ID_EMOTE: u8 = 0x20;
/// Push to Talk.
pub const ID_PUSH_TO_TALK: u8 = 0x21;
/// Screenshot.
pub const ID_SCREENSHOT: u8 = 0x24;
/// Increase Difficulty.
pub const ID_INCREASE_DIFFICULTY: u8 = 0x30;
/// Decrease Difficulty.
pub const ID_DECREASE_DIFFICULTY: u8 = 0x31;
/// Skip Interval.
pub const ID_SKIP_INTERVAL: u8 = 0x32;
/// Pause.
pub const ID_PAUSE: u8 = 0x33;
/// Resume.
pub const ID_RESUME: u8 = 0x34;
/// Lap.
pub const ID_LAP: u8 = 0x35;
/// Previous Interval.
pub const ID_PREVIOUS_INTERVAL: u8 = 0x36;
/// U-Turn.
pub const ID_U_TURN: u8 = 0x37;
/// Change Mode.
pub const ID_CHANGE_MODE: u8 = 0x38;
/// Take a break.
pub const ID_TAKE_A_BREAK: u8 = 0x39;
/// Join another rider.
pub const ID_JOIN_RIDER: u8 = 0x3A;
/// Change route.
pub const ID_CHANGE_ROUTE: u8 = 0x3B;
/// Cruise Control.
pub const ID_CRUISE: u8 = 0x3C;
/// Camera View.
pub const ID_CAMERA: u8 = 0x40;
/// HUD Toggle.
pub const ID_HUD_TOGGLE: u8 = 0x44;
/// Map Toggle.
pub const ID_MAP_TOGGLE: u8 = 0x45;
/// Spectate rider.
pub const ID_SPECTATE: u8 = 0x46;
/// Power-up 1.
pub const ID_POWER_UP_1: u8 = 0x50;
/// Power-up 2.
pub const ID_POWER_UP_2: u8 = 0x51;
/// Power-up 3.
pub const ID_POWER_UP_3: u8 = 0x52;

/// IDs this app lists in App Information.
///
/// Listing an ID tells the device it may send that control. `0x36` stays off
/// the list until the session can step a workout backward.
pub const SUPPORTED_BUTTON_IDS: &[u8] = &[
    ID_SHIFT_UP,
    ID_SHIFT_DOWN,
    ID_GEAR_SET,
    ID_UP,
    ID_DOWN,
    ID_LEFT,
    ID_RIGHT,
    ID_SELECT,
    ID_BACK,
    ID_MENU,
    ID_STEER_LEFT,
    ID_STEER_RIGHT,
    ID_BRAKE,
    ID_STEER_ANGLE,
    ID_LOOK_AROUND,
    ID_SCREENSHOT,
    ID_INCREASE_DIFFICULTY,
    ID_DECREASE_DIFFICULTY,
    ID_SKIP_INTERVAL,
    ID_PAUSE,
    ID_RESUME,
    ID_LAP,
    ID_CAMERA,
    ID_HUD_TOGGLE,
    ID_POWER_UP_1,
    ID_POWER_UP_2,
    ID_POWER_UP_3,
];

/// Haptic pattern: stop.
pub const HAPTIC_STOP: u8 = 0x00;
/// Haptic pattern: single short vibration.
pub const HAPTIC_SHORT: u8 = 0x01;
/// Haptic pattern: error (three short pulses).
pub const HAPTIC_ERROR: u8 = 0x07;

/// One `(id, state)` pair from a button-state message.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ButtonPair {
    /// Standard or custom button ID.
    pub id: u8,
    /// `0x00` released, `0x01` pressed, `0x02`–`0xFF` analog.
    pub state: u8,
}

/// Device status (`0x02`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DeviceStatus {
    /// Charge 0–100, or `None` when the byte was [`BATTERY_NONE`].
    pub battery_percent: Option<u8>,
    /// `true` when the connected byte is [`STATUS_READY`].
    pub ready: bool,
}

/// Haptic command (`0x03`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct HapticCommand {
    /// Pattern `0x00`–`0x07`, or a reserved value the device may ignore.
    pub pattern: u8,
    /// Duration in 10 ms units. `0x00` means the pattern default.
    pub duration: u8,
    /// Intensity. `0x00` means the pattern default.
    pub intensity: u8,
}

/// App information (`0x04`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppInfo {
    /// Format version. Encode writes [`APP_INFO_VERSION`].
    pub version: u8,
    /// UTF-8 app id, at most [`MAX_APP_STRING_LEN`] bytes.
    pub app_id: String,
    /// UTF-8 app version, at most [`MAX_APP_STRING_LEN`] bytes.
    pub app_version: String,
    /// Supported button IDs. Empty means the spec's "all buttons" (`count` 0).
    pub button_ids: Vec<u8>,
}

/// Gear Set / Chainring Set / Cassette Set sample.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GearSelect {
    /// `0x00` no change, or `0x01` no-op.
    NoChange,
    /// 1-based index. Gear Set is clamped to `1..=`[`VIRTUAL_GEAR_MAX`].
    Index(u8),
}

/// Steering Angle sample.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum SteerAngle {
    /// `0x00`: angle unavailable; fall back to digital steer.
    Unavailable,
    /// `0x01` or `0xFF`: ignore this sample.
    NoOp,
    /// Degrees, right positive, clamped to ±63°.
    Degrees(f32),
}

/// Look Around sample.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum LookAround {
    /// `0x00`: not looking.
    Released,
    /// `0x01` or `0xFF`: ignore this sample.
    NoOp,
    /// Share of the look range, `-1.0..=1.0`, right positive.
    Amount(f32),
}

/// Camera View sample. Names match the ride cameras.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CameraSelect {
    /// `0x00`: no change.
    NoChange,
    /// `0x01`, or any value the plan does not name: cycle.
    Cycle,
    /// `0x02`.
    Chase,
    /// `0x03`.
    Scenic,
    /// `0x04`.
    Handlebars,
    /// `0x05`.
    Drone,
    /// `0x06`.
    Helicopter,
}

/// Cruise Control sample. Decode only; the first slice does not act on it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CruiseControl {
    /// `0x00`.
    Released,
    /// `0x01`: toggle at the rider's current power.
    Toggle,
    /// `0x02`–`0x09`.
    NoOp,
    /// `0x0A`–`0xFF`: absolute target, `state * 5` watts.
    TargetWatts(u16),
}

/// Named OpenBikeControl button IDs from the spec tables.
///
/// Gaps, `0x00`, and `0x60`–`0xFF` are unknown. The codec drops those pairs
/// and keeps the rest of the message.
#[must_use]
pub fn is_known_button_id(id: u8) -> bool {
    matches!(
        id,
        ID_SHIFT_UP
            | ID_SHIFT_DOWN
            | ID_GEAR_SET
            | ID_CHAINRING_SET
            | ID_CASSETTE_SET
            | ID_UP
            | ID_DOWN
            | ID_LEFT
            | ID_RIGHT
            | ID_SELECT
            | ID_BACK
            | ID_MENU
            | ID_HOME
            | ID_STEER_LEFT
            | ID_STEER_RIGHT
            | ID_BRAKE
            | ID_STEER_ANGLE
            | ID_LOOK_AROUND
            | ID_EMOTE
            | ID_PUSH_TO_TALK
            | ID_SCREENSHOT
            | ID_INCREASE_DIFFICULTY
            | ID_DECREASE_DIFFICULTY
            | ID_SKIP_INTERVAL
            | ID_PAUSE
            | ID_RESUME
            | ID_LAP
            | ID_PREVIOUS_INTERVAL
            | ID_U_TURN
            | ID_CHANGE_MODE
            | ID_TAKE_A_BREAK
            | ID_JOIN_RIDER
            | ID_CHANGE_ROUTE
            | ID_CRUISE
            | ID_CAMERA
            | ID_HUD_TOGGLE
            | ID_MAP_TOGGLE
            | ID_SPECTATE
            | ID_POWER_UP_1
            | ID_POWER_UP_2
            | ID_POWER_UP_3
    )
}

/// Decode one complete button-state message into `(id, state)` pairs.
///
/// Rejects an empty buffer, a first byte other than [`MSG_BUTTON_STATE`], a
/// message with no pairs, or an odd remaining length. Unknown IDs are
/// dropped; the other pairs stay.
#[must_use]
pub fn decode_button_state(raw: &[u8]) -> Option<Vec<ButtonPair>> {
    let (&kind, rest) = raw.split_first()?;
    if kind != MSG_BUTTON_STATE || rest.is_empty() || rest.len() % 2 != 0 {
        return None;
    }
    let mut pairs = Vec::with_capacity(rest.len() / 2);
    for &[id, state] in rest.as_chunks::<2>().0 {
        if is_known_button_id(id) {
            pairs.push(ButtonPair { id, state });
        }
    }
    Some(pairs)
}

/// Encode a button-state message. Does not filter IDs.
#[must_use]
pub fn encode_button_state(pairs: &[ButtonPair]) -> Vec<u8> {
    let mut out = Vec::with_capacity(1 + pairs.len() * 2);
    out.push(MSG_BUTTON_STATE);
    for pair in pairs {
        out.push(pair.id);
        out.push(pair.state);
    }
    out
}

/// Decode a three-byte device-status message.
#[must_use]
pub fn decode_device_status(raw: &[u8]) -> Option<DeviceStatus> {
    match raw {
        [MSG_DEVICE_STATUS, battery, connected] => Some(DeviceStatus {
            battery_percent: (*battery != BATTERY_NONE).then_some(*battery),
            ready: *connected == STATUS_READY,
        }),
        _ => None,
    }
}

/// Encode a device-status message.
#[must_use]
pub fn encode_device_status(status: DeviceStatus) -> [u8; 3] {
    [
        MSG_DEVICE_STATUS,
        status.battery_percent.unwrap_or(BATTERY_NONE),
        if status.ready {
            STATUS_READY
        } else {
            STATE_RELEASED
        },
    ]
}

/// Decode a four-byte haptic command.
#[must_use]
pub fn decode_haptic(raw: &[u8]) -> Option<HapticCommand> {
    match raw {
        [MSG_HAPTIC, pattern, duration, intensity] => Some(HapticCommand {
            pattern: *pattern,
            duration: *duration,
            intensity: *intensity,
        }),
        _ => None,
    }
}

/// Encode a haptic command.
#[must_use]
pub fn encode_haptic(command: HapticCommand) -> [u8; 4] {
    [
        MSG_HAPTIC,
        command.pattern,
        command.duration,
        command.intensity,
    ]
}

/// Decode an app-information message.
///
/// Rejects a truncated payload, a version other than [`APP_INFO_VERSION`],
/// a string longer than [`MAX_APP_STRING_LEN`], invalid UTF-8, or a button
/// count that does not match the remaining bytes.
#[must_use]
pub fn decode_app_info(raw: &[u8]) -> Option<AppInfo> {
    let (&kind, rest) = raw.split_first()?;
    if kind != MSG_APP_INFO {
        return None;
    }
    let (&version, rest) = rest.split_first()?;
    if version != APP_INFO_VERSION {
        return None;
    }
    let (app_id, rest) = take_utf8(rest)?;
    let (app_version, rest) = take_utf8(rest)?;
    let (&count, rest) = rest.split_first()?;
    if rest.len() != usize::from(count) {
        return None;
    }
    Some(AppInfo {
        version,
        app_id,
        app_version,
        button_ids: rest.to_vec(),
    })
}

/// Encode an app-information message.
///
/// Strings longer than [`MAX_APP_STRING_LEN`] are truncated on a UTF-8
/// boundary. At most 255 button IDs are written.
#[must_use]
pub fn encode_app_info(info: &AppInfo) -> Vec<u8> {
    let app_id = truncate_utf8(&info.app_id, MAX_APP_STRING_LEN);
    let app_version = truncate_utf8(&info.app_version, MAX_APP_STRING_LEN);
    let count = info.button_ids.len().min(255);
    let mut out = Vec::with_capacity(5 + app_id.len() + app_version.len() + count);
    out.push(MSG_APP_INFO);
    out.push(APP_INFO_VERSION);
    push_len_prefixed(&mut out, app_id);
    push_len_prefixed(&mut out, app_version);
    out.push(u8::try_from(count).unwrap_or(255));
    out.extend_from_slice(&info.button_ids[..count]);
    out
}

/// Penguin Pass app-info bytes: id [`APP_ID`], the given version, and
/// [`SUPPORTED_BUTTON_IDS`].
#[must_use]
pub fn encode_penguin_pass_app_info(app_version: &str) -> Vec<u8> {
    encode_app_info(&AppInfo {
        version: APP_INFO_VERSION,
        app_id: APP_ID.to_owned(),
        app_version: app_version.to_owned(),
        button_ids: SUPPORTED_BUTTON_IDS.to_vec(),
    })
}

/// Gear Set (`0x03`). `state - 1` is the 1-based gear, clamped to `1..=24`.
#[must_use]
pub fn decode_gear_set(state: u8) -> GearSelect {
    match decode_gear_index(state) {
        GearSelect::NoChange => GearSelect::NoChange,
        GearSelect::Index(index) => GearSelect::Index(index.clamp(1, VIRTUAL_GEAR_MAX)),
    }
}

/// Chainring Set (`0x04`) or Cassette Set (`0x05`). Same offset as Gear Set,
/// without the 24-gear clamp.
#[must_use]
pub fn decode_gear_index(state: u8) -> GearSelect {
    match state {
        STATE_RELEASED | STATE_PRESSED => GearSelect::NoChange,
        _ => GearSelect::Index(state - 1),
    }
}

/// Brake (`0x1A`) as `0.0..=1.0`.
///
/// `0x00` releases, `0x01` is full, otherwise `(state - 1) / 100`, clamped
/// to `1.0`. Values above `0xC9` are `1.0`.
#[must_use]
pub fn decode_brake(state: u8) -> f32 {
    match state {
        STATE_RELEASED => 0.0,
        STATE_PRESSED => 1.0,
        _ if state > 0xC9 => 1.0,
        _ => (f32::from(state - 1) / 100.0).min(1.0),
    }
}

/// Steering Angle (`0x1B`).
#[must_use]
pub fn decode_steer(state: u8) -> SteerAngle {
    match state {
        STATE_RELEASED => SteerAngle::Unavailable,
        STATE_PRESSED | 0xFF => SteerAngle::NoOp,
        _ => {
            let degrees = (f32::from(state) - 128.0) * 0.5;
            SteerAngle::Degrees(degrees.clamp(-63.0, 63.0))
        }
    }
}

/// Look Around (`0x1C`).
#[must_use]
pub fn decode_look(state: u8) -> LookAround {
    match state {
        STATE_RELEASED => LookAround::Released,
        STATE_PRESSED | 0xFF => LookAround::NoOp,
        _ => {
            let amount = (f32::from(state) - 128.0) / 126.0;
            LookAround::Amount(amount.clamp(-1.0, 1.0))
        }
    }
}

/// Camera View (`0x40`). Unknown analog values cycle.
#[must_use]
pub fn decode_camera(state: u8) -> CameraSelect {
    match state {
        STATE_RELEASED => CameraSelect::NoChange,
        STATE_PRESSED => CameraSelect::Cycle,
        0x02 => CameraSelect::Chase,
        0x03 => CameraSelect::Scenic,
        0x04 => CameraSelect::Handlebars,
        0x05 => CameraSelect::Drone,
        0x06 => CameraSelect::Helicopter,
        _ => CameraSelect::Cycle,
    }
}

/// Cruise Control (`0x3C`). Decode only.
#[must_use]
pub fn decode_cruise(state: u8) -> CruiseControl {
    match state {
        STATE_RELEASED => CruiseControl::Released,
        STATE_PRESSED => CruiseControl::Toggle,
        0x02..=0x09 => CruiseControl::NoOp,
        _ => CruiseControl::TargetWatts(u16::from(state) * 5),
    }
}

fn take_utf8(raw: &[u8]) -> Option<(String, &[u8])> {
    let (&len, rest) = raw.split_first()?;
    let len = usize::from(len);
    if len > MAX_APP_STRING_LEN || rest.len() < len {
        return None;
    }
    let (bytes, rest) = rest.split_at(len);
    let text = std::str::from_utf8(bytes).ok()?.to_owned();
    Some((text, rest))
}

fn truncate_utf8(text: &str, max_bytes: usize) -> &str {
    if text.len() <= max_bytes {
        return text;
    }
    let mut end = max_bytes;
    while end > 0 && !text.is_char_boundary(end) {
        end -= 1;
    }
    &text[..end]
}

fn push_len_prefixed(out: &mut Vec<u8>, text: &str) {
    out.push(u8::try_from(text.len()).unwrap_or(0));
    out.extend_from_slice(text.as_bytes());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spec_example_shift_up_pressed() {
        // BLE.md / PROTOCOL.md: `[0x01, 0x01, 0x01]` = Shift Up pressed.
        const SHIFT_UP: &[u8] = &[0x01, 0x01, 0x01];
        assert_eq!(
            decode_button_state(SHIFT_UP),
            Some(vec![ButtonPair {
                id: ID_SHIFT_UP,
                state: STATE_PRESSED,
            }])
        );
        assert_eq!(
            encode_button_state(&[ButtonPair {
                id: ID_SHIFT_UP,
                state: STATE_PRESSED,
            }]),
            SHIFT_UP
        );
    }

    #[test]
    fn spec_example_press_and_release() {
        // BLE.md: `[0x01, 0x01, 0x01, 0x02, 0x00]` = Shift Up pressed, Shift Down released.
        const PRESS_AND_RELEASE: &[u8] = &[0x01, 0x01, 0x01, 0x02, 0x00];
        assert_eq!(
            decode_button_state(PRESS_AND_RELEASE),
            Some(vec![
                ButtonPair {
                    id: ID_SHIFT_UP,
                    state: STATE_PRESSED,
                },
                ButtonPair {
                    id: ID_SHIFT_DOWN,
                    state: STATE_RELEASED,
                },
            ])
        );
    }

    #[test]
    fn spec_example_analog_up() {
        // BLE.md: `[0x01, 0x10, 0x80]` = button 0x10 at analog 0x80.
        const ANALOG_UP: &[u8] = &[0x01, 0x10, 0x80];
        assert_eq!(
            decode_button_state(ANALOG_UP),
            Some(vec![ButtonPair {
                id: ID_UP,
                state: 0x80,
            }])
        );
    }

    #[test]
    fn multi_id_plus_button() {
        // PROTOCOL.md Multiple Actions Per Button:
        // `[0x01, 0x01, 0x01, 0x30, 0x01, 0x14, 0x01]`.
        const PLUS: &[u8] = &[0x01, 0x01, 0x01, 0x30, 0x01, 0x14, 0x01];
        assert_eq!(
            decode_button_state(PLUS),
            Some(vec![
                ButtonPair {
                    id: ID_SHIFT_UP,
                    state: STATE_PRESSED,
                },
                ButtonPair {
                    id: ID_INCREASE_DIFFICULTY,
                    state: STATE_PRESSED,
                },
                ButtonPair {
                    id: ID_SELECT,
                    state: STATE_PRESSED,
                },
            ])
        );
    }

    #[test]
    fn truncated_pair_is_rejected() {
        // Type plus one leftover id byte: remaining length is odd.
        const TRUNCATED: &[u8] = &[0x01, 0x01];
        assert_eq!(decode_button_state(TRUNCATED), None);
        const EMPTY: &[u8] = &[];
        assert_eq!(decode_button_state(EMPTY), None);
        const TYPE_ONLY: &[u8] = &[0x01];
        assert_eq!(decode_button_state(TYPE_ONLY), None);
        const WRONG_TYPE: &[u8] = &[0x02, 0x01, 0x01];
        assert_eq!(decode_button_state(WRONG_TYPE), None);
    }

    #[test]
    fn unknown_id_is_ignored_and_other_pairs_kept() {
        // 0x99 is not a named spec ID. Shift Up still comes through.
        const MIXED: &[u8] = &[0x01, 0x01, 0x01, 0x99, 0x01, 0x14, 0x01];
        assert_eq!(
            decode_button_state(MIXED),
            Some(vec![
                ButtonPair {
                    id: ID_SHIFT_UP,
                    state: STATE_PRESSED,
                },
                ButtonPair {
                    id: ID_SELECT,
                    state: STATE_PRESSED,
                },
            ])
        );
        const ONLY_UNKNOWN: &[u8] = &[0x01, 0x99, 0x01];
        assert_eq!(decode_button_state(ONLY_UNKNOWN), Some(Vec::new()));
    }

    #[test]
    fn analog_brake_scales() {
        // PROTOCOL.md Brake Analog Values.
        assert_eq!(decode_brake(0x00), 0.0);
        assert_eq!(decode_brake(0x01), 1.0);
        assert!((decode_brake(0x02) - 0.01).abs() < f32::EPSILON);
        assert!((decode_brake(0x65) - 1.0).abs() < f32::EPSILON);
        // 0xC9 is 200% on the wire; this app clamps to one brake.
        assert_eq!(decode_brake(0xC9), 1.0);
        assert_eq!(decode_brake(0xCA), 1.0);
        const BRAKE_HALF: &[u8] = &[0x01, 0x1A, 0x33];
        let pairs = decode_button_state(BRAKE_HALF).expect("brake pair");
        assert_eq!(pairs[0].id, ID_BRAKE);
        assert!((decode_brake(pairs[0].state) - 0.50).abs() < f32::EPSILON);
    }

    #[test]
    fn analog_gear_set_scales() {
        // PROTOCOL.md Gear Selection Analog Values.
        assert_eq!(decode_gear_set(0x00), GearSelect::NoChange);
        assert_eq!(decode_gear_set(0x01), GearSelect::NoChange);
        assert_eq!(decode_gear_set(0x02), GearSelect::Index(1));
        assert_eq!(decode_gear_set(0x03), GearSelect::Index(2));
        assert_eq!(decode_gear_set(0x19), GearSelect::Index(24));
        assert_eq!(decode_gear_set(0x1A), GearSelect::Index(24));
        assert_eq!(decode_gear_index(0x04), GearSelect::Index(3));
        const GEAR_SET: &[u8] = &[0x01, 0x03, 0x05];
        let pairs = decode_button_state(GEAR_SET).expect("gear set pair");
        assert_eq!(decode_gear_set(pairs[0].state), GearSelect::Index(4));
    }

    #[test]
    fn analog_steer_look_camera_cruise() {
        // PROTOCOL.md examples: 10° right `[0x01, 0x1B, 0x94]`, look `[0x01, 0x1C, 0xBF]`.
        assert_eq!(decode_steer(0x00), SteerAngle::Unavailable);
        assert_eq!(decode_steer(0x01), SteerAngle::NoOp);
        assert_eq!(decode_steer(0xFF), SteerAngle::NoOp);
        assert_eq!(decode_steer(0x80), SteerAngle::Degrees(0.0));
        assert_eq!(decode_steer(0x94), SteerAngle::Degrees(10.0));
        assert_eq!(decode_steer(0x77), SteerAngle::Degrees(-4.5));
        assert_eq!(decode_look(0x00), LookAround::Released);
        assert_eq!(decode_look(0x80), LookAround::Amount(0.0));
        assert_eq!(decode_look(0x02), LookAround::Amount(-1.0));
        assert_eq!(decode_look(0xFE), LookAround::Amount(1.0));
        assert_eq!(decode_camera(0x00), CameraSelect::NoChange);
        assert_eq!(decode_camera(0x01), CameraSelect::Cycle);
        assert_eq!(decode_camera(0x02), CameraSelect::Chase);
        assert_eq!(decode_camera(0x06), CameraSelect::Helicopter);
        assert_eq!(decode_camera(0x07), CameraSelect::Cycle);
        assert_eq!(decode_cruise(0x00), CruiseControl::Released);
        assert_eq!(decode_cruise(0x01), CruiseControl::Toggle);
        assert_eq!(decode_cruise(0x02), CruiseControl::NoOp);
        assert_eq!(decode_cruise(0x64), CruiseControl::TargetWatts(500));
        assert_eq!(decode_cruise(0xFF), CruiseControl::TargetWatts(1275));
    }

    #[test]
    fn device_status_spec_examples() {
        // MDNS.md: `[0x02, 0x55, 0x01]` 85% ready; `[0x02, 0xFF, 0x01]` no battery.
        const WITH_BATTERY: &[u8] = &[0x02, 0x55, 0x01];
        const NO_BATTERY: &[u8] = &[0x02, 0xFF, 0x01];
        const NOT_READY: &[u8] = &[0x02, 0x55, 0x00];
        assert_eq!(
            decode_device_status(WITH_BATTERY),
            Some(DeviceStatus {
                battery_percent: Some(0x55),
                ready: true,
            })
        );
        assert_eq!(
            decode_device_status(NO_BATTERY),
            Some(DeviceStatus {
                battery_percent: None,
                ready: true,
            })
        );
        assert_eq!(
            decode_device_status(NOT_READY),
            Some(DeviceStatus {
                battery_percent: Some(0x55),
                ready: false,
            })
        );
        assert_eq!(
            encode_device_status(DeviceStatus {
                battery_percent: None,
                ready: true,
            }),
            [0x02, 0xFF, 0x01]
        );
        assert_eq!(decode_device_status(&[0x02, 0x55]), None);
    }

    #[test]
    fn haptic_spec_examples() {
        // BLE.md: `[0x03, 0x01, 0x00, 0x00]` short default; stop `[0x03, 0x00, 0x00, 0x00]`.
        const SHORT: &[u8] = &[0x03, 0x01, 0x00, 0x00];
        const STOP: &[u8] = &[0x03, 0x00, 0x00, 0x00];
        const DOUBLE: &[u8] = &[0x03, 0x02, 0x14, 0x80];
        assert_eq!(
            decode_haptic(SHORT),
            Some(HapticCommand {
                pattern: HAPTIC_SHORT,
                duration: 0,
                intensity: 0,
            })
        );
        assert_eq!(encode_haptic(decode_haptic(SHORT).unwrap()), SHORT);
        assert_eq!(encode_haptic(decode_haptic(STOP).unwrap()), STOP);
        assert_eq!(encode_haptic(decode_haptic(DOUBLE).unwrap()), DOUBLE);
        assert_eq!(decode_haptic(&[0x03, 0x01, 0x00]), None);
    }

    #[test]
    fn app_info_spec_example_and_penguin_pass_round_trip() {
        // BLE.md: zwift / 1.52.0 / buttons 0x01, 0x02, 0x10, 0x14.
        const ZWIFT: &[u8] = &[
            0x04, 0x01, 0x05, b'z', b'w', b'i', b'f', b't', 0x06, b'1', b'.', b'5', b'2', b'.',
            b'0', 0x04, 0x01, 0x02, 0x10, 0x14,
        ];
        let decoded = decode_app_info(ZWIFT).expect("spec app info");
        assert_eq!(decoded.app_id, "zwift");
        assert_eq!(decoded.app_version, "1.52.0");
        assert_eq!(decoded.button_ids, vec![0x01, 0x02, 0x10, 0x14]);
        assert_eq!(encode_app_info(&decoded), ZWIFT);

        let encoded = encode_penguin_pass_app_info("0.1.21");
        let round = decode_app_info(&encoded).expect("penguin-pass app info");
        assert_eq!(round.app_id, APP_ID);
        assert_eq!(round.app_version, "0.1.21");
        assert_eq!(round.button_ids, SUPPORTED_BUTTON_IDS);
        assert!(!round.button_ids.is_empty());
        assert_eq!(encode_app_info(&round), encoded);

        const TRUNCATED: &[u8] = &[0x04, 0x01, 0x05, b'z', b'w'];
        assert_eq!(decode_app_info(TRUNCATED), None);
    }

    #[test]
    fn uuid_constants_match_the_spec() {
        assert_eq!(
            OBC_SERVICE,
            Uuid::parse_str("d273f680-d548-419d-b9d1-fa0472345229").unwrap()
        );
        assert_eq!(
            OBC_BUTTON_STATE_CHAR,
            Uuid::parse_str("d273f681-d548-419d-b9d1-fa0472345229").unwrap()
        );
        assert_eq!(
            OBC_HAPTIC_CHAR,
            Uuid::parse_str("d273f682-d548-419d-b9d1-fa0472345229").unwrap()
        );
        assert_eq!(
            OBC_APP_INFO_CHAR,
            Uuid::parse_str("d273f683-d548-419d-b9d1-fa0472345229").unwrap()
        );
    }
}
