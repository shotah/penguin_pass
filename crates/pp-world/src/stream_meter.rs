//! Streaming tick timing for `PENGUIN_PASS_STREAM` (Godot-free, unit-testable).

use std::time::{Duration, Instant};

const WINDOW: Duration = Duration::from_secs(10);

/// Loaded streaming counts at the end of a tick.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct StreamCounts {
    /// Terrain chunk nodes currently parented under the world.
    pub chunks: usize,
    /// Closed-course scenery pieces uploaded (roads, rivers, bridges, and similar).
    pub scenery: usize,
    /// Landmark kit sites spawned for the active window.
    pub landmarks: usize,
    /// Planner queue plus chunk coords waiting to unload.
    pub pending: usize,
}

/// One 10 s window of streaming ticks that did work.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StreamWindowReport {
    /// Slowest tick in the window.
    pub worst_ms: f64,
    /// Mean tick duration over every tick in the window.
    pub avg_ms: f64,
    /// Loaded counts from the last tick in the window.
    pub counts: StreamCounts,
}

impl StreamWindowReport {
    /// `PENGUIN_PASS_STREAM worst_ms=… avg_ms=… chunks=… scenery=… landmarks=… pending=…`
    #[must_use]
    pub fn log_line(&self) -> String {
        format!(
            "PENGUIN_PASS_STREAM worst_ms={:.1} avg_ms={:.1} chunks={} scenery={} landmarks={} pending={}",
            self.worst_ms,
            self.avg_ms,
            self.counts.chunks,
            self.counts.scenery,
            self.counts.landmarks,
            self.counts.pending,
        )
    }
}

/// Accumulates per-tick timings and emits a report every 10 s when work happened.
#[derive(Debug)]
pub struct StreamMeter {
    window_start: Instant,
    tick_ms_sum: f64,
    tick_count: u32,
    window_worst_ms: f64,
    lifetime_worst_ms: f64,
    work_in_window: bool,
    last_counts: StreamCounts,
}

impl Default for StreamMeter {
    fn default() -> Self {
        Self::new()
    }
}

impl StreamMeter {
    /// New meter; the first reporting window starts now.
    #[must_use]
    pub fn new() -> Self {
        Self {
            window_start: Instant::now(),
            tick_ms_sum: 0.0,
            tick_count: 0,
            window_worst_ms: 0.0,
            lifetime_worst_ms: 0.0,
            work_in_window: false,
            last_counts: StreamCounts::default(),
        }
    }

    /// Worst streaming tick duration since the world was installed.
    #[must_use]
    pub fn lifetime_worst_ms(&self) -> f64 {
        self.lifetime_worst_ms
    }

    /// Counts from the most recent recorded tick.
    #[must_use]
    pub fn last_counts(&self) -> StreamCounts {
        self.last_counts
    }

    /// Record one streaming tick; `did_work` is true when a load, unload, or rebuild ran.
    pub fn record_tick(&mut self, tick_ms: f64, counts: StreamCounts, did_work: bool) {
        self.last_counts = counts;
        self.tick_ms_sum += tick_ms;
        self.tick_count = self.tick_count.saturating_add(1);
        if tick_ms > self.window_worst_ms {
            self.window_worst_ms = tick_ms;
        }
        if tick_ms > self.lifetime_worst_ms {
            self.lifetime_worst_ms = tick_ms;
        }
        if did_work {
            self.work_in_window = true;
        }
    }

    /// After [`Self::record_tick`], call each frame; returns a report when the window ends with work.
    #[must_use]
    pub fn finish_window_if_due(&mut self) -> Option<StreamWindowReport> {
        if self.window_start.elapsed() < WINDOW {
            return None;
        }
        let report = if self.work_in_window && self.tick_count > 0 {
            Some(StreamWindowReport {
                worst_ms: self.window_worst_ms,
                avg_ms: self.tick_ms_sum / f64::from(self.tick_count),
                counts: self.last_counts,
            })
        } else {
            None
        };
        self.reset_window();
        report
    }

    fn reset_window(&mut self) {
        self.window_start = Instant::now();
        self.tick_ms_sum = 0.0;
        self.tick_count = 0;
        self.window_worst_ms = 0.0;
        self.work_in_window = false;
    }
}

#[cfg(test)]
mod stream_meter_tests {
    use super::*;

    #[test]
    fn window_avg_and_log_line() {
        let mut meter = StreamMeter::new();
        let counts = StreamCounts {
            chunks: 4,
            scenery: 2,
            landmarks: 1,
            pending: 3,
        };
        meter.record_tick(2.0, counts, true);
        meter.record_tick(4.0, counts, true);
        meter.window_start = Instant::now() - WINDOW;
        let report = meter.finish_window_if_due().expect("report");
        assert!((report.worst_ms - 4.0).abs() < f64::EPSILON);
        assert!((report.avg_ms - 3.0).abs() < f64::EPSILON);
        assert_eq!(
            report.log_line(),
            "PENGUIN_PASS_STREAM worst_ms=4.0 avg_ms=3.0 chunks=4 scenery=2 landmarks=1 pending=3"
        );
    }

    #[test]
    fn idle_window_emits_nothing() {
        let mut meter = StreamMeter::new();
        meter.record_tick(1.0, StreamCounts::default(), false);
        meter.window_start = Instant::now() - WINDOW;
        assert!(meter.finish_window_if_due().is_none());
    }
}
