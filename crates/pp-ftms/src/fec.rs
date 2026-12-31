//! Tacx FE-C over Bluetooth.
//!
//! Tacx wraps an ANT+ FE-C data page in a 13-byte ANT serial frame and carries
//! it on a Nordic UART-style service. The layout of each page follows the
//! ANT+ Fitness Equipment profile.
//!
//! Two checksums show up in the wild. The ANT serial spec, GoldenCheetah, and
//! the worked example in Tacx's "FE-C over BLE" how-to XOR every byte,
//! including the sync byte. The how-to's prose and pycycling sum every byte
//! except the sync byte. Incoming frames are accepted when either matches.
//! [`FecMessage::checksum`] records which one did (XOR wins when a byte
//! matches both). Callers send the variant the trainer last used, and
//! [`FecChecksum::Xor`] before any frame has been seen.
//!
//! Service `6e40fec1-b5a3-f393-e0a9-e50e24dcca9e`.
//! Notify (trainer to app): `6e40fec2-…`. Write (app to trainer): `6e40fec3-…`.

use crate::error::FtmsError;

/// Sync byte of an ANT serial frame.
const ANT_SYNC: u8 = 0xA4;
/// Payload length of a broadcast or acknowledged data frame (channel + 8 page bytes).
const ANT_DATA_LENGTH: u8 = 0x09;
/// Broadcast data, trainer to app.
const ANT_BROADCAST: u8 = 0x4E;
/// Acknowledged data, app to trainer.
const ANT_ACKNOWLEDGED: u8 = 0x4F;
/// Channel Tacx uses for FE-C over BLE. The trainer ignores it on writes.
const TACX_CHANNEL: u8 = 0x05;

/// Which checksum closed a FE-C frame.
///
/// [`Self::Xor`] is the ANT serial checksum: the XOR of every byte, including
/// sync. [`Self::Sum`] is the Tacx how-to prose and pycycling: the low 8 bits
/// of the sum of every byte except sync.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FecChecksum {
    /// XOR of every byte, including the sync byte.
    Xor,
    /// Low 8 bits of the sum of every byte except the sync byte.
    Sum,
}

impl FecChecksum {
    /// `xor` or `sum`, for the ride log.
    #[must_use]
    pub const fn label(self) -> &'static str {
        match self {
            Self::Xor => "xor",
            Self::Sum => "sum",
        }
    }

    fn apply(self, frame_without_checksum: &[u8]) -> u8 {
        match self {
            Self::Xor => checksum_xor(frame_without_checksum),
            Self::Sum => checksum_sum(frame_without_checksum),
        }
    }
}

const PAGE_GENERAL: u8 = 0x10;
const PAGE_TRAINER: u8 = 0x19;
const PAGE_TARGET_POWER: u8 = 0x31;
const PAGE_TRACK: u8 = 0x33;
const PAGE_USER: u8 = 0x37;
const PAGE_NEO_ROAD_FEEL: u8 = 0xFC;

/// Neo road-feel intensity for every surface except [`pp_core::RoadSurface::Smooth`].
///
/// pycycling notes 50% is already strong on a Neo and 100% is untested and may
/// damage the trainer, so this crate never sends 100 or the 255 “default” sentinel.
const NEO_ROAD_FEEL_INTENSITY_DEFAULT: u8 = 40;

const SPEED_INVALID: u16 = 0xFFFF;
const HEART_RATE_INVALID: u8 = 0xFF;
const CADENCE_INVALID: u8 = 0xFF;
const POWER_INVALID: u16 = 0x0FFF;
const USER_WEIGHT_INVALID: u16 = 0xFFFF;
const BIKE_WEIGHT_INVALID: u16 = 0x0FFF;
const WHEEL_OFFSET_DEFAULT: u8 = 0x0F;
const GRADE_MIN_PCT: f32 = -200.0;
const GRADE_MAX_PCT: f32 = 200.0;
/// Bicycle weight field tops out at 50 kg in the FE-C profile.
const BIKE_WEIGHT_MAX_KG: f32 = 50.0;
/// User weight field tops out one count below the invalid sentinel.
const USER_WEIGHT_MAX_RAW: u16 = 0xFFFE;

/// One FE-C page carried in an ANT frame.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum FecData {
    /// Page 16, general fitness equipment data.
    General(GeneralFeData),
    /// Page 25, specific trainer data.
    Trainer(SpecificTrainerData),
    /// Page 51, track resistance. This is the grade command.
    TrackResistance(TrackResistance),
    /// Page 55, user configuration.
    UserConfiguration(UserConfiguration),
}

/// A parsed 13-byte FE-C frame.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FecMessage {
    /// ANT message id. `0x4E` is broadcast data, `0x4F` is acknowledged data.
    pub message_id: u8,
    /// ANT channel. Tacx sends `0x05`. The value is not used for control.
    pub channel: u8,
    /// The checksum variant that matched. XOR wins when a byte matches both.
    pub checksum: FecChecksum,
    /// The data page inside the frame.
    pub data: FecData,
}

impl FecMessage {
    /// Parse one trainer notification.
    ///
    /// A short buffer, a bad sync, a length other than 9, a checksum that
    /// matches neither the Tacx sum nor the ANT XOR, or a page this crate does
    /// not know, is an error. The function does not panic.
    pub fn parse(bytes: &[u8]) -> Result<Self, FtmsError> {
        if bytes.len() < 13 {
            return Err(FtmsError::Truncated {
                what: "fec frame",
                have: bytes.len(),
                need: 13,
            });
        }
        let frame = &bytes[..13];
        if frame[0] != ANT_SYNC {
            return Err(FtmsError::Malformed {
                what: "fec frame",
                detail: "bad sync",
            });
        }
        if frame[1] != ANT_DATA_LENGTH {
            return Err(FtmsError::Malformed {
                what: "fec frame",
                detail: "bad length",
            });
        }
        let message_id = frame[2];
        if message_id != ANT_BROADCAST && message_id != ANT_ACKNOWLEDGED {
            return Err(FtmsError::Malformed {
                what: "fec frame",
                detail: "bad message id",
            });
        }
        let Some(checksum) = classify_checksum(&frame[..12], frame[12]) else {
            return Err(FtmsError::Malformed {
                what: "fec frame",
                detail: "bad checksum",
            });
        };
        let channel = frame[3];
        let data = decode_page(&frame[4..12])?;
        Ok(Self {
            message_id,
            channel,
            checksum,
            data,
        })
    }

    /// Data page number. `16`, `25`, `51`, or `55`.
    #[must_use]
    pub const fn page_number(&self) -> u8 {
        match self.data {
            FecData::General(_) => PAGE_GENERAL,
            FecData::Trainer(_) => PAGE_TRAINER,
            FecData::TrackResistance(_) => PAGE_TRACK,
            FecData::UserConfiguration(_) => PAGE_USER,
        }
    }
}

/// Page 16 (0x10), general fitness equipment data.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GeneralFeData {
    /// Equipment type bit field. `25` is a trainer.
    pub equipment_type: u8,
    /// Elapsed time, in seconds. The wire unit is 0.25 s and the counter rolls over.
    pub elapsed_s: f32,
    /// Distance traveled, in meters. The counter rolls over at 256.
    pub distance_m: u8,
    /// Speed, in meters per second. `None` when the wire value is `0xFFFF`.
    pub speed_mps: Option<f32>,
    /// Heart rate, in beats per minute. `None` when the wire value is `0xFF`.
    pub heart_rate_bpm: Option<u8>,
    /// Capabilities nibble (byte 7, bits 0–3).
    pub capabilities: u8,
    /// FE state nibble (byte 7, bits 4–7), including the lap-toggle bit.
    pub fe_state: u8,
}

impl GeneralFeData {
    /// Speed in kilometers per hour, when the trainer reported one.
    #[must_use]
    pub fn speed_kph(&self) -> Option<f32> {
        self.speed_mps.map(|mps| mps * 3.6)
    }
}

/// Page 25 (0x19), specific trainer data.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SpecificTrainerData {
    /// Update event counter. It rolls over at 256.
    pub event_count: u8,
    /// Cadence, in revolutions per minute. `None` when the wire value is `0xFF`.
    pub cadence_rpm: Option<u8>,
    /// Accumulated power, in watts. The counter rolls over at 65536.
    pub accumulated_power_w: u16,
    /// Instantaneous power, in watts. `None` when the 12-bit field is `0xFFF`.
    pub instantaneous_power_w: Option<u16>,
    /// Trainer status nibble (byte 6, bits 4–7).
    pub trainer_status: u8,
    /// Flags and FE state (byte 7). Bits 0–3 are flags, bits 4–7 are FE state.
    pub flags_and_state: u8,
}

/// Page 49 (0x31), target power. The ERG command.
///
/// The ANT+ FE-C profile puts the page number in byte 0, reserved `0xFF` in
/// bytes 1–5, and the target in bytes 6–7. The target is little-endian, in
/// units of 0.25 W, from 0 W to 4000 W. `0xFFFF` is the invalid value and is
/// never sent. This type only encodes. It is not part of [`FecData`], so a
/// frame the trainer sends back still has to be a page this crate already
/// parses.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TargetPower {
    /// Target power, in watts.
    pub watts: f32,
}

/// Page 252 (0xFC), Tacx Neo road feel. Encode-only; not part of [`FecData`].
///
/// Layout follows pycycling `set_neo_modes` with isokinetic mode off.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NeoRoadFeel {
    /// Surface pattern, 0..=9.
    pub pattern: u8,
    /// Shake intensity, 0..=100.
    pub intensity: u8,
}

impl NeoRoadFeel {
    /// Map a game surface onto the Neo pattern and intensity.
    #[must_use]
    pub const fn from_surface(surface: pp_core::RoadSurface) -> Self {
        let pattern = match surface {
            pp_core::RoadSurface::Smooth => 0,
            pp_core::RoadSurface::ConcretePlates | pp_core::RoadSurface::SaltFlat => 1,
            pp_core::RoadSurface::CattleGrid => 2,
            pp_core::RoadSurface::CobblestonesHard => 3,
            pp_core::RoadSurface::CobblestonesSoft => 4,
            pp_core::RoadSurface::BrickRoad => 5,
            pp_core::RoadSurface::OffRoad => 6,
            pp_core::RoadSurface::Gravel => 7,
            pp_core::RoadSurface::Ice => 8,
            pp_core::RoadSurface::WoodenBoards => 9,
        };
        let intensity = if matches!(surface, pp_core::RoadSurface::Smooth) {
            0
        } else {
            NEO_ROAD_FEEL_INTENSITY_DEFAULT
        };
        Self { pattern, intensity }
    }

    /// Clamp pattern to 0..=9 and intensity to 0..=100, then encode.
    #[must_use]
    pub fn encode(self, checksum: FecChecksum) -> Vec<u8> {
        let pattern = self.pattern.min(9);
        let intensity = self.intensity.min(100);
        command_frame(
            PAGE_NEO_ROAD_FEEL,
            [0x00, 0x00, 0x00, 0x00, pattern, intensity, 0x00],
            checksum,
        )
    }
}

impl TargetPower {
    /// Highest target the page can express, in watts.
    pub const MAX_W: f32 = 4000.0;

    /// Encode an acknowledged command on Tacx channel 5.
    ///
    /// Watts are rounded to the nearest 0.25 W and saturated into 0 W…4000 W.
    /// A non-finite target is [`FtmsError::NonFinite`]. `checksum` selects the
    /// trailer byte.
    pub fn encode(&self, checksum: FecChecksum) -> Result<Vec<u8>, FtmsError> {
        if !self.watts.is_finite() {
            return Err(FtmsError::NonFinite);
        }
        let raw = encode_target_power(self.watts);
        Ok(command_frame(
            PAGE_TARGET_POWER,
            [
                0xFF,
                0xFF,
                0xFF,
                0xFF,
                0xFF,
                raw.to_le_bytes()[0],
                raw.to_le_bytes()[1],
            ],
            checksum,
        ))
    }
}

/// Page 51 (0x33), track resistance. The grade command.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TrackResistance {
    /// Grade, in percent. Positive is uphill. The wire range is −200% to +200%.
    pub grade_pct: f32,
    /// Coefficient of rolling resistance.
    ///
    /// `None` sends `0xFF`, which tells the trainer to use its own default.
    /// The wire unit is `5e-5`.
    pub rolling_resistance: Option<f32>,
}

impl TrackResistance {
    /// Encode an acknowledged command on Tacx channel 5.
    ///
    /// Grade is saturated into −200%…+200% so the reserved invalid value
    /// `0xFFFF` is never sent. A non-finite grade or rolling resistance is
    /// [`FtmsError::NonFinite`]. `checksum` selects the trailer byte.
    pub fn encode(&self, checksum: FecChecksum) -> Result<Vec<u8>, FtmsError> {
        if !self.grade_pct.is_finite() {
            return Err(FtmsError::NonFinite);
        }
        let grade = self.grade_pct.clamp(GRADE_MIN_PCT, GRADE_MAX_PCT);
        let scaled = ((grade - GRADE_MIN_PCT) * 100.0).round();
        let raw = saturate_u16_unit(scaled, 0xFFFE);
        let crr = encode_crr(self.rolling_resistance)?;
        Ok(command_frame(
            PAGE_TRACK,
            [
                0xFF,
                0xFF,
                0xFF,
                0xFF,
                raw.to_le_bytes()[0],
                raw.to_le_bytes()[1],
                crr,
            ],
            checksum,
        ))
    }
}

/// Page 55 (0x37), user configuration.
///
/// Absent fields are sent as the profile's invalid or default value: user
/// weight `0xFFFF`, bicycle weight `0xFFF`, wheel-diameter offset `0xF`,
/// wheel diameter `0`, gear ratio `0`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct UserConfiguration {
    /// Rider mass, in kilograms. `None` sends the invalid weight.
    pub user_weight_kg: Option<f32>,
    /// Bicycle mass, in kilograms, not including the rider. `None` sends invalid.
    pub bike_weight_kg: Option<f32>,
    /// Extra millimeters below the centimeter wheel diameter. `None` sends `0xF`.
    pub wheel_diameter_offset_mm: Option<u8>,
    /// Wheel diameter, in meters. `None` sends `0`.
    pub wheel_diameter_m: Option<f32>,
    /// Gear ratio. The wire unit is 0.03. `None` or `0` sends invalid (`0`).
    pub gear_ratio: Option<f32>,
}

impl UserConfiguration {
    /// Encode an acknowledged command on Tacx channel 5.
    ///
    /// A present but non-finite mass, diameter, or gear ratio is
    /// [`FtmsError::NonFinite`]. `checksum` selects the trailer byte.
    pub fn encode(&self, checksum: FecChecksum) -> Result<Vec<u8>, FtmsError> {
        let user = encode_user_weight(self.user_weight_kg)?;
        let bike = encode_bike_weight(self.bike_weight_kg)?;
        let offset = match self.wheel_diameter_offset_mm {
            Some(offset) => offset & 0x0F,
            None => WHEEL_OFFSET_DEFAULT,
        };
        let diameter = encode_wheel_diameter(self.wheel_diameter_m)?;
        let gear = encode_gear(self.gear_ratio)?;
        let weight_lsn = (bike & 0x0F) as u8;
        Ok(command_frame(
            PAGE_USER,
            [
                user.to_le_bytes()[0],
                user.to_le_bytes()[1],
                0xFF,
                offset | (weight_lsn << 4),
                (bike >> 4) as u8,
                diameter,
                gear,
            ],
            checksum,
        ))
    }
}

fn decode_page(page: &[u8]) -> Result<FecData, FtmsError> {
    match page[0] {
        PAGE_GENERAL => Ok(FecData::General(decode_general(page))),
        PAGE_TRAINER => Ok(FecData::Trainer(decode_trainer(page))),
        PAGE_TRACK => Ok(FecData::TrackResistance(decode_track(page)?)),
        PAGE_USER => Ok(FecData::UserConfiguration(decode_user(page))),
        _ => Err(FtmsError::Malformed {
            what: "fec page",
            detail: "unknown page",
        }),
    }
}

fn decode_general(page: &[u8]) -> GeneralFeData {
    let speed_raw = u16::from_le_bytes([page[4], page[5]]);
    GeneralFeData {
        equipment_type: page[1],
        elapsed_s: f32::from(page[2]) * 0.25,
        distance_m: page[3],
        speed_mps: (speed_raw != SPEED_INVALID).then_some(f32::from(speed_raw) * 0.001),
        heart_rate_bpm: (page[6] != HEART_RATE_INVALID).then_some(page[6]),
        capabilities: page[7] & 0x0F,
        fe_state: page[7] >> 4,
    }
}

fn decode_trainer(page: &[u8]) -> SpecificTrainerData {
    let power_raw = u16::from(page[5]) | (u16::from(page[6] & 0x0F) << 8);
    SpecificTrainerData {
        event_count: page[1],
        cadence_rpm: (page[2] != CADENCE_INVALID).then_some(page[2]),
        accumulated_power_w: u16::from_le_bytes([page[3], page[4]]),
        instantaneous_power_w: (power_raw != POWER_INVALID).then_some(power_raw),
        trainer_status: page[6] >> 4,
        flags_and_state: page[7],
    }
}

fn decode_track(page: &[u8]) -> Result<TrackResistance, FtmsError> {
    let raw = u16::from_le_bytes([page[5], page[6]]);
    if raw == SPEED_INVALID {
        return Err(FtmsError::Malformed {
            what: "fec grade",
            detail: "invalid grade",
        });
    }
    Ok(TrackResistance {
        grade_pct: f32::from(raw) * 0.01 + GRADE_MIN_PCT,
        rolling_resistance: (page[7] != 0xFF).then_some(f32::from(page[7]) * 5.0e-5),
    })
}

fn decode_user(page: &[u8]) -> UserConfiguration {
    let user_raw = u16::from_le_bytes([page[1], page[2]]);
    let bike_raw = (u16::from(page[5]) << 4) | u16::from(page[4] >> 4);
    let offset = page[4] & 0x0F;
    UserConfiguration {
        user_weight_kg: (user_raw != USER_WEIGHT_INVALID).then_some(f32::from(user_raw) * 0.01),
        bike_weight_kg: (bike_raw != BIKE_WEIGHT_INVALID).then_some(f32::from(bike_raw) * 0.05),
        wheel_diameter_offset_mm: (offset != WHEEL_OFFSET_DEFAULT).then_some(offset),
        wheel_diameter_m: (page[6] != 0).then_some(f32::from(page[6]) * 0.01),
        gear_ratio: (page[7] != 0).then_some(f32::from(page[7]) * 0.03),
    }
}

fn command_frame(page: u8, payload: [u8; 7], checksum: FecChecksum) -> Vec<u8> {
    let mut frame = Vec::with_capacity(13);
    frame.extend_from_slice(&[
        ANT_SYNC,
        ANT_DATA_LENGTH,
        ANT_ACKNOWLEDGED,
        TACX_CHANNEL,
        page,
    ]);
    frame.extend_from_slice(&payload);
    let trailer = checksum.apply(&frame);
    frame.push(trailer);
    frame
}

/// XOR wins a tie: the trailer byte is then identical either way, and XOR is
/// the checksum on the frame Tacx's how-to shows the trainer sending.
fn classify_checksum(frame_without_checksum: &[u8], trailer: u8) -> Option<FecChecksum> {
    if trailer == checksum_xor(frame_without_checksum) {
        Some(FecChecksum::Xor)
    } else if trailer == checksum_sum(frame_without_checksum) {
        Some(FecChecksum::Sum)
    } else {
        None
    }
}

/// Tacx FE-C over BLE: sum of every byte except sync, low 8 bits.
fn checksum_sum(frame_without_checksum: &[u8]) -> u8 {
    frame_without_checksum
        .iter()
        .skip(1)
        .fold(0u8, |acc, byte| acc.wrapping_add(*byte))
}

/// ANT serial checksum: XOR of every byte, including sync.
fn checksum_xor(frame_without_checksum: &[u8]) -> u8 {
    frame_without_checksum
        .iter()
        .fold(0u8, |acc, byte| acc ^ *byte)
}

fn encode_crr(crr: Option<f32>) -> Result<u8, FtmsError> {
    let Some(crr) = crr else {
        return Ok(0xFF);
    };
    if !crr.is_finite() {
        return Err(FtmsError::NonFinite);
    }
    if crr <= 0.0 {
        return Ok(0);
    }
    let scaled = (crr / 5.0e-5).round();
    if scaled >= 254.0 {
        Ok(254)
    } else {
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        Ok(scaled as u8)
    }
}

fn encode_user_weight(kg: Option<f32>) -> Result<u16, FtmsError> {
    let Some(kg) = kg else {
        return Ok(USER_WEIGHT_INVALID);
    };
    if !kg.is_finite() {
        return Err(FtmsError::NonFinite);
    }
    Ok(saturate_u16_unit((kg * 100.0).round(), USER_WEIGHT_MAX_RAW))
}

fn encode_bike_weight(kg: Option<f32>) -> Result<u16, FtmsError> {
    let Some(kg) = kg else {
        return Ok(BIKE_WEIGHT_INVALID);
    };
    if !kg.is_finite() {
        return Err(FtmsError::NonFinite);
    }
    let capped = kg.clamp(0.0, BIKE_WEIGHT_MAX_KG);
    Ok(saturate_u16_unit((capped / 0.05).round(), 1000))
}

fn encode_wheel_diameter(meters: Option<f32>) -> Result<u8, FtmsError> {
    let Some(meters) = meters else {
        return Ok(0);
    };
    if !meters.is_finite() {
        return Err(FtmsError::NonFinite);
    }
    if meters <= 0.0 {
        return Ok(0);
    }
    let scaled = (meters * 100.0).round();
    if scaled >= 254.0 {
        Ok(254)
    } else {
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        Ok(scaled as u8)
    }
}

fn encode_gear(ratio: Option<f32>) -> Result<u8, FtmsError> {
    let Some(ratio) = ratio else {
        return Ok(0);
    };
    if !ratio.is_finite() {
        return Err(FtmsError::NonFinite);
    }
    if ratio <= 0.0 {
        return Ok(0);
    }
    let scaled = (ratio / 0.03).round();
    if scaled >= 255.0 {
        Ok(255)
    } else {
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        Ok(scaled as u8)
    }
}

fn encode_target_power(watts: f32) -> u16 {
    let capped = watts.clamp(0.0, TargetPower::MAX_W);
    saturate_u16_unit((capped * 4.0).round(), 16_000)
}

fn saturate_u16_unit(scaled: f32, max: u16) -> u16 {
    if scaled <= 0.0 {
        0
    } else if scaled >= f32::from(max) {
        max
    } else {
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        {
            scaled as u16
        }
    }
}

#[cfg(test)]
#[path = "fec_tests.rs"]
mod tests;
