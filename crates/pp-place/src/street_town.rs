//! Synthetic ride-through town pinned along a long straight for unpinned closed loops.

use pp_course::{Course, LandmarkSide, PinnedLandmark};

/// Non-seam straights longer than this are preferred when any qualify, metres.
pub const MIN_STREET_STRAIGHT_M: f64 = 280.0;

/// Spacing between bilateral row stations, metres.
const ROW_STATION_GAP_M: f64 = 70.0;

/// Lead-in before the first row on a one-pair cluster, metres.
const STREET_LEAD_IN_ONE_M: f64 = 22.0;

/// Tail after the church on a one-pair cluster, metres.
const TAIL_MARGIN_ONE_M: f64 = 18.0;

/// Lead-in before the first row on a two-pair cluster, metres.
const STREET_LEAD_IN_TWO_M: f64 = 35.0;

/// Tail after the church on a two-pair cluster, metres.
const TAIL_MARGIN_TWO_M: f64 = 30.0;

const SEAM_MARGIN_M: f64 = 75.0;
const SEAM_MERGE_TOL_M: f64 = 20.0;

/// Prefer an interior (non-seam) straight when its best piece reaches this, metres.
const NON_SEAM_PREFER_PIECE_M: f64 = 200.0;

const ROW_ROAD_M: f32 = 10.5;
const ROW_FOOTPRINT_M: f32 = 14.0;
const CIVIC_ROAD_M: f32 = 13.0;
const CIVIC_FOOTPRINT_M: f32 = 18.0;
const MISSION_CHURCH_ROAD_M: f32 = 13.5;

/// Long near-straight interval on the centreline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StraightSpan {
    /// First distance along the lap, metres.
    pub start_m: f64,
    /// Last distance along the lap, metres.
    pub end_m: f64,
    /// True when the straight wraps the start/finish seam on a closed lap.
    pub wraps_seam: bool,
}

impl StraightSpan {
    /// Length of the interval in metres (`lap` required when [`Self::wraps_seam`]).
    #[must_use]
    pub fn length_m(self, lap_m: f64) -> f64 {
        if self.wraps_seam {
            (lap_m - self.start_m + self.end_m).max(0.0)
        } else {
            (self.end_m - self.start_m).max(0.0)
        }
    }

    fn covers_start_finish_seam(self, lap_m: f64) -> bool {
        if self.wraps_seam {
            return true;
        }
        if lap_m <= 0.0 {
            return false;
        }
        self.start_m < SEAM_MARGIN_M || self.end_m > lap_m - SEAM_MARGIN_M
    }
}

struct StreetPlacement {
    base_m: f64,
    row_pairs: u32,
}

/// Build pinned town landmarks for a closed course with no authored pins.
#[must_use]
pub fn synthetic_street_pins(course: &Course, seed: u32) -> Vec<PinnedLandmark> {
    if !course.is_closed() || !course.landmarks().is_empty() {
        return Vec::new();
    }
    let lap = course.length_m();
    let Some(straight) = choose_street_straight(course, seed) else {
        return Vec::new();
    };
    let Some(plan) = plan_cluster_on_straight(straight, lap, seed) else {
        return Vec::new();
    };
    recipe_pins(course.theme(), plan.base_m, plan.row_pairs)
}

fn choose_street_straight(course: &Course, seed: u32) -> Option<StraightSpan> {
    let lap = course.length_m();
    let mut candidates: Vec<StraightSpan> = placement_straights(course)
        .into_iter()
        .filter(|span| span_can_host_cluster(*span, lap))
        .collect();
    if candidates.is_empty() {
        return None;
    }
    candidates.sort_by(|a, b| {
        best_piece_len(*b, lap)
            .partial_cmp(&best_piece_len(*a, lap))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let non_seam: Vec<StraightSpan> = candidates
        .iter()
        .copied()
        .filter(|span| {
            !span.covers_start_finish_seam(lap)
                && (best_piece_len(*span, lap) >= NON_SEAM_PREFER_PIECE_M
                    || span.length_m(lap) >= MIN_STREET_STRAIGHT_M)
        })
        .collect();
    let pool: &[StraightSpan] = if non_seam.is_empty() {
        &candidates
    } else {
        &non_seam
    };
    let idx = (hash_key(seed, "street_straight", 0) as usize) % pool.len();
    Some(pool[idx])
}

fn span_can_host_cluster(straight: StraightSpan, lap: f64) -> bool {
    straight_pieces(straight, lap)
        .iter()
        .any(|(start, end)| row_pairs_for_piece(end - start).is_some())
}

fn plan_cluster_on_straight(
    straight: StraightSpan,
    lap: f64,
    seed: u32,
) -> Option<StreetPlacement> {
    for (piece_start, piece_end) in straight_pieces(straight, lap) {
        if let Some(plan) = plan_on_piece(piece_start, piece_end, seed) {
            return Some(plan);
        }
    }
    None
}

fn plan_on_piece(piece_start: f64, piece_end: f64, seed: u32) -> Option<StreetPlacement> {
    let piece_len = piece_end - piece_start;
    let row_pairs = row_pairs_for_piece(piece_len)?;
    let church_off = layout_offsets(row_pairs).1;
    let (lead_in, tail) = cluster_margins(row_pairs);
    let need = church_off + lead_in + tail;
    if piece_len < need {
        return None;
    }
    let usable = piece_len - need;
    let jitter = (hash_key(seed, "street_base", 1) as f64 / u32::MAX as f64) * usable;
    let base = piece_start + lead_in + jitter;
    if base + church_off > piece_end - 2.0 {
        return None;
    }
    Some(StreetPlacement {
        base_m: base,
        row_pairs,
    })
}

fn row_pairs_for_piece(piece_len: f64) -> Option<u32> {
    let need_two = cluster_need_m(2);
    let need_one = cluster_need_m(1);
    if piece_len >= need_two {
        Some(2)
    } else if piece_len >= need_one {
        Some(1)
    } else {
        None
    }
}

fn cluster_need_m(row_pairs: u32) -> f64 {
    let church_off = layout_offsets(row_pairs).1;
    let (lead, tail) = cluster_margins(row_pairs);
    church_off + lead + tail
}

fn cluster_margins(row_pairs: u32) -> (f64, f64) {
    match row_pairs {
        2 => (STREET_LEAD_IN_TWO_M, TAIL_MARGIN_TWO_M),
        _ => (STREET_LEAD_IN_ONE_M, TAIL_MARGIN_ONE_M),
    }
}

fn best_piece_len(straight: StraightSpan, lap: f64) -> f64 {
    straight_pieces(straight, lap)
        .iter()
        .map(|(start, end)| end - start)
        .fold(0.0_f64, f64::max)
}

/// Contiguous placement pieces for a straight, longest first (two when seam-wrapped).
fn straight_pieces(straight: StraightSpan, lap: f64) -> Vec<(f64, f64)> {
    let mut pieces = if straight.wraps_seam {
        vec![(straight.start_m, lap), (0.0, straight.end_m)]
    } else {
        vec![(straight.start_m, straight.end_m)]
    };
    pieces.sort_by(|a, b| {
        (b.1 - b.0)
            .partial_cmp(&(a.1 - a.0))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    pieces
}

fn layout_offsets(row_pairs: u32) -> (f64, f64) {
    match row_pairs {
        2 => (140.0, 210.0),
        _ => (70.0, 140.0),
    }
}

fn recipe_pins(theme: &str, base: f64, row_pairs: u32) -> Vec<PinnedLandmark> {
    let desert = theme.eq_ignore_ascii_case("desert");
    let row_id = if desert { "adobe_row" } else { "shop_row" };
    let square_id = if desert {
        "adobe_square"
    } else {
        "town_square"
    };
    let church_id = if desert {
        "mission_church"
    } else {
        "town_church"
    };
    let church_road_m = if desert {
        MISSION_CHURCH_ROAD_M
    } else {
        CIVIC_ROAD_M
    };
    let (square_off, church_off) = layout_offsets(row_pairs);

    let mut pins = Vec::with_capacity(10);
    for row in 0..row_pairs {
        let d = base + f64::from(row) * ROW_STATION_GAP_M;
        push_bilateral_row(&mut pins, d, row_id);
    }
    let square_d = base + square_off;
    push_side(
        &mut pins,
        square_d,
        square_id,
        LandmarkSide::Left,
        CIVIC_ROAD_M,
        CIVIC_FOOTPRINT_M,
    );
    push_side(
        &mut pins,
        square_d,
        row_id,
        LandmarkSide::Right,
        ROW_ROAD_M,
        ROW_FOOTPRINT_M,
    );
    let church_d = base + church_off;
    push_side(
        &mut pins,
        church_d,
        church_id,
        LandmarkSide::Left,
        church_road_m,
        CIVIC_FOOTPRINT_M,
    );
    push_side(
        &mut pins,
        church_d,
        row_id,
        LandmarkSide::Right,
        ROW_ROAD_M,
        ROW_FOOTPRINT_M,
    );
    pins
}

fn push_bilateral_row(out: &mut Vec<PinnedLandmark>, distance_m: f64, id: &str) {
    push_side(
        out,
        distance_m,
        id,
        LandmarkSide::Left,
        ROW_ROAD_M,
        ROW_FOOTPRINT_M,
    );
    push_side(
        out,
        distance_m,
        id,
        LandmarkSide::Right,
        ROW_ROAD_M,
        ROW_FOOTPRINT_M,
    );
}

fn push_side(
    out: &mut Vec<PinnedLandmark>,
    distance_m: f64,
    id: &str,
    side: LandmarkSide,
    road_m: f32,
    footprint_m: f32,
) {
    out.push(PinnedLandmark {
        id: id.to_owned(),
        distance_m,
        side,
        road_m,
        footprint_m,
        parallel_to_road: false,
    });
}

/// Straights used for street picking, with lap-end and lap-start runs merged on closed laps.
#[must_use]
pub fn placement_straights(course: &Course) -> Vec<StraightSpan> {
    let mut spans = straight_spans(course);
    if course.is_closed() {
        spans = merge_seam_straights(spans, course.length_m());
    }
    spans
}

fn merge_seam_straights(mut spans: Vec<StraightSpan>, lap: f64) -> Vec<StraightSpan> {
    let end_idx = spans
        .iter()
        .position(|s| !s.wraps_seam && s.end_m >= lap - SEAM_MERGE_TOL_M);
    let start_idx = spans
        .iter()
        .position(|s| !s.wraps_seam && s.start_m <= SEAM_MERGE_TOL_M);
    if let (Some(end_i), Some(start_i)) = (end_idx, start_idx)
        && end_i != start_i
    {
        let high = spans[end_i];
        let low = spans[start_i];
        let merged = StraightSpan {
            start_m: high.start_m,
            end_m: low.end_m,
            wraps_seam: true,
        };
        let (drop_a, drop_b) = if end_i > start_i {
            (end_i, start_i)
        } else {
            (start_i, end_i)
        };
        spans.remove(drop_a);
        spans.remove(drop_b);
        spans.push(merged);
    }
    spans
}

/// Discover straight intervals by sampling heading change along the lap.
#[must_use]
pub fn straight_spans(course: &Course) -> Vec<StraightSpan> {
    let length = course.length_m();
    if length < 80.0 {
        return Vec::new();
    }
    const STEP_M: f64 = 10.0;
    const LOOK_M: f64 = 35.0;
    const MAX_TURN_RAD: f32 = 0.12;

    let straight_at = |d: f64| -> bool {
        let d = d.clamp(0.0, length);
        let before = course.tangent_at((d - LOOK_M).max(0.0));
        let after = course.tangent_at((d + LOOK_M).min(length));
        heading_delta(before, after).abs() < MAX_TURN_RAD
    };

    let mut spans = Vec::new();
    let mut in_straight = false;
    let mut start = 0.0;
    let mut d = 0.0;
    while d <= length {
        let sample_d = if d >= length { length - 0.5 } else { d };
        let straight = straight_at(sample_d);
        if straight && !in_straight {
            start = sample_d;
            in_straight = true;
        } else if !straight && in_straight {
            spans.push(StraightSpan {
                start_m: start,
                end_m: sample_d,
                wraps_seam: false,
            });
            in_straight = false;
        }
        if d >= length {
            break;
        }
        d += STEP_M;
    }
    if in_straight {
        spans.push(StraightSpan {
            start_m: start,
            end_m: length,
            wraps_seam: false,
        });
    }
    spans
}

fn heading_delta(from: [f32; 3], to: [f32; 3]) -> f32 {
    let cross = from[0] * to[2] - from[2] * to[0];
    let dot = from[0] * to[0] + from[2] * to[2];
    cross.atan2(dot)
}

// Hash mix for placement, not a cryptographic salt.
fn hash_key(seed: u32, id: &str, mix: u32) -> u32 {
    let mut h = seed
        .wrapping_mul(0x9E37_79B1)
        .wrapping_add(mix.wrapping_mul(0x85EB_CA77));
    for byte in id.bytes() {
        h = h.wrapping_mul(0x0100_0193) ^ u32::from(byte);
    }
    h ^= h >> 16;
    h = h.wrapping_mul(0x7FEB_352D);
    h ^= h >> 15;
    h = h.wrapping_mul(0x846C_A68B);
    h ^ (h >> 16)
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::test_fixture::tiny_loop;

    #[test]
    fn tiny_loop_has_no_qualifying_straight() {
        let course = tiny_loop();
        let pins = synthetic_street_pins(&course, 9);
        assert!(pins.is_empty());
    }

    #[test]
    fn desert_recipe_uses_adobe_ids() {
        let pins = recipe_pins("desert", 1_000.0, 2);
        assert!(pins.iter().any(|p| p.id == "adobe_row"));
        assert!(pins.iter().any(|p| p.id == "adobe_square"));
        assert!(!pins.iter().any(|p| p.id == "shop_row"));
    }

    #[test]
    fn alpine_recipe_uses_shop_ids() {
        let pins = recipe_pins("alpine", 500.0, 1);
        assert!(pins.iter().any(|p| p.id == "shop_row"));
        assert!(pins.iter().any(|p| p.id == "town_square"));
        assert!(!pins.iter().any(|p| p.id == "adobe_row"));
    }

    #[test]
    fn compact_recipe_fits_shorter_piece() {
        let pins = recipe_pins("alpine", 100.0, 1);
        let max_d = pins.iter().map(|p| p.distance_m).fold(0.0_f64, f64::max);
        assert!(max_d <= 100.0 + 140.0 + 1.0);
    }

    #[test]
    fn one_pair_cluster_fits_about_180_metre_piece() {
        assert!(row_pairs_for_piece(179.0).is_none());
        assert_eq!(row_pairs_for_piece(180.0), Some(1));
        assert!(plan_on_piece(0.0, 180.0, 3).is_some());
    }

    #[test]
    fn wrapped_straight_tries_both_pieces() {
        let lap = 10_000.0;
        let span = StraightSpan {
            start_m: 9_790.0,
            end_m: 240.0,
            wraps_seam: true,
        };
        let pieces = straight_pieces(span, lap);
        assert_eq!(pieces.len(), 2);
        assert!(plan_cluster_on_straight(span, lap, 1).is_some());
    }
}
