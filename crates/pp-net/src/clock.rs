//! Shortest-round-trip clock offset.
//!
//! The client sends `Ping` every two seconds of its own ticked clock. The
//! offset is `host_ms - (send_ms + rtt / 2)` from the pong with the shortest
//! round trip in the last eight.

use std::collections::VecDeque;

use crate::limits::PING_WINDOW;
use crate::wire::Pong;

#[derive(Debug, Clone, Copy)]
struct Sample {
    rtt_ms: u32,
    offset_ms: i64,
}

#[derive(Debug, Default)]
pub(crate) struct ClockSync {
    local_ms: u32,
    since_ping_ms: u32,
    live: bool,
    offset_ms: i64,
    window: VecDeque<Sample>,
}

impl ClockSync {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    /// Seed the host clock estimate before the first ping returns.
    pub(crate) fn seed_host_clock(&mut self, host_clock_ms: u32) {
        self.live = true;
        self.local_ms = 0;
        self.offset_ms = i64::from(host_clock_ms);
        self.since_ping_ms = crate::limits::PING_PERIOD_MS;
    }

    pub(crate) fn local_ms(&self) -> u32 {
        self.local_ms
    }

    /// Advance the local clock. When two seconds have accrued, returns the
    /// `client_ms` to put in a ping.
    pub(crate) fn advance(&mut self, ms: u32) -> Option<u32> {
        self.local_ms = self.local_ms.wrapping_add(ms);
        if !self.live || ms == 0 {
            return None;
        }
        self.since_ping_ms = self.since_ping_ms.saturating_add(ms);
        if self.since_ping_ms < crate::limits::PING_PERIOD_MS {
            return None;
        }
        self.since_ping_ms = 0;
        Some(self.local_ms)
    }

    pub(crate) fn observe(&mut self, pong: Pong) {
        let rtt = self.local_ms.wrapping_sub(pong.client_ms);
        if rtt > 30_000 {
            return;
        }
        let offset = i64::from(pong.host_ms) - (i64::from(pong.client_ms) + i64::from(rtt / 2));
        self.window.push_back(Sample {
            rtt_ms: rtt,
            offset_ms: offset,
        });
        while self.window.len() > PING_WINDOW {
            self.window.pop_front();
        }
        let Some(best_rtt) = self.window.iter().map(|sample| sample.rtt_ms).min() else {
            return;
        };
        let pick = self
            .window
            .iter()
            .rev()
            .find(|sample| sample.rtt_ms <= best_rtt.saturating_add(5))
            .or_else(|| self.window.iter().min_by_key(|sample| sample.rtt_ms));
        if let Some(best) = pick {
            self.offset_ms = best.offset_ms;
        }
    }

    pub(crate) fn host_now(&self) -> u32 {
        let now = i64::from(self.local_ms) + self.offset_ms;
        if now <= 0 {
            0
        } else if now >= i64::from(u32::MAX) {
            u32::MAX
        } else {
            now as u32
        }
    }

    pub(crate) fn best_rtt_ms(&self) -> Option<u32> {
        self.window.iter().map(|sample| sample.rtt_ms).min()
    }

    pub(crate) fn rtt_window_ms(&self) -> Vec<u32> {
        self.window.iter().map(|sample| sample.rtt_ms).collect()
    }
}
