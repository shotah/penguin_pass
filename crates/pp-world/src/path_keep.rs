//! Path-distance keep windows for closed-course scenery streaming.

/// True when any part of `[span_lo, span_hi]` lies inside the rider keep window
/// `[keep_lo, keep_hi]`.
///
/// Endpoints are meters along the course. `span_lo` may be greater than
/// `span_hi`; the span is normalized. On a closed loop, `keep_lo` and `keep_hi`
/// may fall outside `[0, lap_m)`; the window wraps like
/// [`ChunkPlanner`](crate::ChunkPlanner) lookahead and lookbehind. On an open
/// course the keep window is clamped to `[0, lap_m]`.
#[must_use]
pub fn span_overlaps_path_keep_window(
    span_lo: f64,
    span_hi: f64,
    keep_lo: f64,
    keep_hi: f64,
    lap_m: f64,
    is_closed: bool,
) -> bool {
    let (mut lo, mut hi) = (span_lo, span_hi);
    if lo > hi {
        std::mem::swap(&mut lo, &mut hi);
    }
    if !is_closed {
        let w_lo = keep_lo.max(0.0);
        let w_hi = keep_hi.min(lap_m);
        if w_lo > w_hi {
            return false;
        }
        return intervals_overlap(lo, hi, w_lo, w_hi);
    }
    if keep_lo >= 0.0 && keep_hi <= lap_m {
        return intervals_overlap(lo, hi, keep_lo, keep_hi);
    }
    if keep_lo < 0.0 {
        let tail_lo = keep_lo.rem_euclid(lap_m);
        let head_hi = keep_hi.min(lap_m);
        return intervals_overlap(lo, hi, 0.0, head_hi)
            || intervals_overlap(lo, hi, tail_lo, lap_m);
    }
    // keep_hi > lap_m
    let head_lo = keep_lo;
    let tail_hi = keep_hi.rem_euclid(lap_m);
    intervals_overlap(lo, hi, head_lo, lap_m) || intervals_overlap(lo, hi, 0.0, tail_hi)
}

#[must_use]
fn intervals_overlap(a_lo: f64, a_hi: f64, b_lo: f64, b_hi: f64) -> bool {
    a_lo <= b_hi && a_hi >= b_lo
}

#[cfg(test)]
mod tests {
    use super::span_overlaps_path_keep_window;

    const CLOSED_SCENERY_PAD_M: f64 = 192.0;

    fn keep_window_at(rider_m: f64) -> (f64, f64) {
        let cfg = crate::PlannerConfig::default();
        let pad = CLOSED_SCENERY_PAD_M;
        (
            rider_m - cfg.lookbehind_m - cfg.unload_margin_m - pad,
            rider_m + cfg.lookahead_m + cfg.unload_margin_m + pad,
        )
    }

    #[test]
    fn long_road_run_overlaps_rider_keep_window_without_sampling_endpoints() {
        let rider_m = 800.0;
        let (win_lo, win_hi) = keep_window_at(rider_m);
        assert!((win_lo - 288.0).abs() < 0.5);
        assert!((win_hi - 3104.0).abs() < 0.5);

        let lap_m = 5_000.0;
        assert!(span_overlaps_path_keep_window(
            0.0, 4_000.0, win_lo, win_hi, lap_m, true,
        ));
        assert!(!span_overlaps_path_keep_window(
            3_200.0, 4_000.0, win_lo, win_hi, lap_m, true,
        ));
    }

    #[test]
    fn wrapped_keep_window_overlaps_span_across_lap_seam() {
        let lap_m = 1_000.0;
        let (win_lo, win_hi) = (950.0, 1_050.0);
        assert!(span_overlaps_path_keep_window(
            10.0, 40.0, win_lo, win_hi, lap_m, true,
        ));
        assert!(span_overlaps_path_keep_window(
            980.0, 20.0, win_lo, win_hi, lap_m, true,
        ));
    }

    #[test]
    fn open_course_clamps_keep_window_to_lap() {
        let lap_m = 2_000.0;
        assert!(span_overlaps_path_keep_window(
            100.0, 500.0, -50.0, 800.0, lap_m, false,
        ));
        assert!(!span_overlaps_path_keep_window(
            2_100.0, 2_500.0, 100.0, 900.0, lap_m, false,
        ));
    }
}
