use std::time::Duration;

use renet::{ChannelConfig, ConnectionConfig, RenetClient, RenetServer, SendType};

use crate::io::{ClientIo, HostIo};
use crate::limits::MAX_TICK_S;
use crate::smooth::RemoteView;
use crate::wire::{
    CHANNEL_CLOCK, CHANNEL_RELIABLE, CHANNEL_STATE, RiderFlags, RiderQuantities, RiderState,
};

pub(super) struct NullIo;

pub(super) struct NullClient;

impl HostIo for NullIo {
    fn pump(&mut self, _server: &mut RenetServer, _dt: Duration) {}
}

impl ClientIo for NullClient {
    fn pump(&mut self, _client: &mut RenetClient, _dt: Duration) {}
}

pub(super) fn accept_tick(dt_s: f64, remainder_ms: &mut f64) -> (u32, Duration) {
    if !dt_s.is_finite() || dt_s <= 0.0 {
        return (0, Duration::ZERO);
    }
    let capped = dt_s.min(MAX_TICK_S);
    *remainder_ms += capped * 1000.0;
    let ms_f = remainder_ms.floor();
    if ms_f <= 0.0 {
        return (0, Duration::ZERO);
    }
    let ms = if ms_f >= f64::from(u32::MAX) {
        u32::MAX
    } else {
        ms_f as u32
    };
    *remainder_ms -= f64::from(ms);
    (ms, Duration::from_millis(u64::from(ms)))
}

pub(super) fn state_from_view(view: &RemoteView, clock_ms: u32) -> RiderState {
    RiderState::from_quantities(RiderQuantities {
        seq: 0,
        clock_ms,
        distance_m: view.distance_m,
        speed_mps: view.speed_mps,
        power_w: f32::from(view.power_w),
        cadence_rpm: view.cadence_rpm,
        heart_bpm: f32::from(view.heart_bpm),
        slot: view.lane,
        flags: RiderFlags::unpack(view.flags),
    })
}

pub(super) fn connection_config() -> ConnectionConfig {
    ConnectionConfig {
        // A 64 KiB route, sliced, fits in one tick with room for the ack.
        available_bytes_per_tick: 512 * 1024,
        server_channels_config: channels(),
        client_channels_config: channels(),
    }
}

fn channels() -> Vec<ChannelConfig> {
    vec![
        ChannelConfig {
            channel_id: CHANNEL_RELIABLE,
            max_memory_usage_bytes: 1024 * 1024,
            send_type: SendType::ReliableOrdered {
                resend_time: Duration::from_millis(100),
            },
        },
        ChannelConfig {
            channel_id: CHANNEL_STATE,
            max_memory_usage_bytes: 256 * 1024,
            send_type: SendType::Unreliable,
        },
        ChannelConfig {
            channel_id: CHANNEL_CLOCK,
            max_memory_usage_bytes: 64 * 1024,
            send_type: SendType::Unreliable,
        },
    ]
}
