//! Native bridge deck spans and short stone-arch tiling shared by lint and placement.

use crate::course::{Crossing, CrossingStyle};

/// Native span of [`pp_bridge`] at scale `1.0`, metres.
pub const STONE_ARCH_SPAN_M: f64 = 11.6;
/// Native span of `pp_bridge_half` at scale `1.0`, metres.
pub const STONE_ARCH_HALF_SPAN_M: f64 = 5.8;
/// Minimum longitudinal overlap between adjacent stone-arch pieces on one crossing.
pub const STONE_ARCH_OVERLAP_M: f64 = 0.6;

/// Native covered-bridge span at scale `1.0`, metres.
pub const COVERED_WOOD_NATIVE_SPAN_M: f64 = 18.0;
/// Native truss span at scale `1.0`, metres.
pub const IRON_TRUSS_NATIVE_SPAN_M: f64 = 32.0;
/// Native viaduct span at scale `1.0`, metres.
pub const VIADUCT_NATIVE_SPAN_M: f64 = 44.0;

/// Minimum uniform mesh scale (matches `bridge_placement` in `pp-world-mesh`).
pub const BRIDGE_SCALE_MIN: f64 = 0.75;
/// Maximum uniform mesh scale (matches `bridge_placement` in `pp-world-mesh`).
pub const BRIDGE_SCALE_MAX: f64 = 1.45;

/// Tall multi-arch viaduct vs low valley `pp_bridge` (matches `pp-world-mesh` placement).
#[must_use]
pub fn is_viaduct_crossing(length_m: f64, drop_m: f64) -> bool {
    length_m >= 26.0 || drop_m >= 12.0
}

/// One full or half stone-arch mesh along a crossing deck axis.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StoneArchPiece {
    /// Full `pp_bridge` (11.6 m).
    Full,
    /// Half `pp_bridge_half` (5.8 m).
    Half,
}

impl StoneArchPiece {
    #[must_use]
    fn span_m(self) -> f64 {
        match self {
            Self::Full => STONE_ARCH_SPAN_M,
            Self::Half => STONE_ARCH_HALF_SPAN_M,
        }
    }
}

/// Placement of one stone-arch piece along crossing-local deck axis `[0, length_m]`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StoneArchTile {
    /// Deck-axis start, metres (first piece is always `0.0`).
    pub start_m: f64,
    /// Which native mesh to spawn.
    pub piece: StoneArchPiece,
}

const LENGTH_EPS_M: f64 = 1.0e-3;

/// Tile a short stone-arch crossing with full and half native spans at scale `1.0` only.
///
/// Returns `None` when `length_m` cannot be covered with overlap [`STONE_ARCH_OVERLAP_M`].
#[must_use]
pub fn tile_short_stone_arch(length_m: f64) -> Option<Vec<StoneArchTile>> {
    if !length_m.is_finite() || length_m <= LENGTH_EPS_M {
        return None;
    }
    if is_viaduct_crossing(length_m, 0.0) {
        return None;
    }

    let mut best: Option<Vec<StoneArchTile>> = None;
    let mut work = Vec::new();
    dfs_tile(&mut work, length_m, &mut best);
    best
}

fn total_piece_span_m(tiles: &[StoneArchTile]) -> f64 {
    tiles.iter().map(|t| t.piece.span_m()).sum()
}

fn prefer_tiles(candidate: Vec<StoneArchTile>, best: &mut Option<Vec<StoneArchTile>>) {
    let replace = match best {
        None => true,
        Some(prev) if candidate.len() < prev.len() => true,
        Some(prev) if candidate.len() > prev.len() => false,
        Some(prev) => total_piece_span_m(&candidate) < total_piece_span_m(prev) - LENGTH_EPS_M,
    };
    if replace {
        *best = Some(candidate);
    }
}

fn covered_end(tiles: &[StoneArchTile]) -> f64 {
    tiles
        .iter()
        .map(|t| t.start_m + t.piece.span_m())
        .fold(0.0_f64, f64::max)
}

/// Latest start so the new piece still overlaps the previous one by at least [`STONE_ARCH_OVERLAP_M`].
fn max_next_start_for_overlap(tiles: &[StoneArchTile]) -> f64 {
    if tiles.is_empty() {
        return 0.0;
    }
    let last = tiles.last().expect("non-empty");
    let prev_end = last.start_m + last.piece.span_m();
    prev_end - STONE_ARCH_OVERLAP_M
}

fn overlaps_previous(tiles: &[StoneArchTile], start_m: f64) -> bool {
    let Some(last) = tiles.last() else {
        return start_m.abs() <= LENGTH_EPS_M;
    };
    let prev_end = last.start_m + last.piece.span_m();
    prev_end - start_m + LENGTH_EPS_M >= STONE_ARCH_OVERLAP_M
}

fn dfs_tile(tiles: &mut Vec<StoneArchTile>, length_m: f64, best: &mut Option<Vec<StoneArchTile>>) {
    let end = covered_end(tiles);
    if !tiles.is_empty()
        && (end - length_m).abs() <= LENGTH_EPS_M
        && tiles_are_valid(tiles, length_m)
    {
        prefer_tiles(tiles.clone(), best);
        return;
    }
    if end > length_m + LENGTH_EPS_M {
        return;
    }

    let max_next_start = max_next_start_for_overlap(tiles);

    if tiles.is_empty() {
        for piece in [StoneArchPiece::Full, StoneArchPiece::Half] {
            let span = piece.span_m();
            if span > length_m + LENGTH_EPS_M {
                continue;
            }
            tiles.push(StoneArchTile {
                start_m: 0.0,
                piece,
            });
            dfs_tile(tiles, length_m, best);
            tiles.pop();
        }
        return;
    }

    for piece in [StoneArchPiece::Full, StoneArchPiece::Half] {
        let span = piece.span_m();
        let terminal_start = length_m - span;
        if terminal_start <= max_next_start + LENGTH_EPS_M
            && terminal_start >= -LENGTH_EPS_M
            && overlaps_previous(tiles, terminal_start)
            && (terminal_start + span - length_m).abs() <= LENGTH_EPS_M
        {
            tiles.push(StoneArchTile {
                start_m: terminal_start.max(0.0),
                piece,
            });
            if tiles_are_valid(tiles, length_m) {
                prefer_tiles(tiles.clone(), best);
            }
            tiles.pop();
            continue;
        }
        let start = max_next_start;
        if !overlaps_previous(tiles, start) {
            continue;
        }
        let piece_end = start + span;
        if piece_end + LENGTH_EPS_M < length_m {
            tiles.push(StoneArchTile {
                start_m: start,
                piece,
            });
            dfs_tile(tiles, length_m, best);
            tiles.pop();
        }
    }
}

/// Union coverage along `[0, length_m]` has no gaps and adjacent pieces overlap enough.
#[must_use]
pub fn tiles_are_valid(tiles: &[StoneArchTile], length_m: f64) -> bool {
    if tiles.is_empty() || !length_m.is_finite() {
        return false;
    }
    if tiles[0].start_m.abs() > LENGTH_EPS_M {
        return false;
    }
    let mut covered_to = 0.0_f64;
    for (idx, tile) in tiles.iter().enumerate() {
        let end = tile.start_m + tile.piece.span_m();
        if idx > 0 {
            let prev = &tiles[idx - 1];
            let prev_end = prev.start_m + prev.piece.span_m();
            if prev_end - tile.start_m + LENGTH_EPS_M < STONE_ARCH_OVERLAP_M {
                return false;
            }
        }
        if tile.start_m > covered_to + LENGTH_EPS_M {
            return false;
        }
        covered_to = covered_to.max(end);
    }
    (covered_to - length_m).abs() <= LENGTH_EPS_M
}

/// Uniform mesh scale for scaled crossing styles (Z / length axis).
#[must_use]
pub fn crossing_length_scale(style: CrossingStyle, length_m: f64, drop_m: f64) -> Option<f64> {
    let native = match style {
        CrossingStyle::StoneArch if is_viaduct_crossing(length_m, drop_m) => VIADUCT_NATIVE_SPAN_M,
        CrossingStyle::Viaduct => VIADUCT_NATIVE_SPAN_M,
        CrossingStyle::CoveredWood => COVERED_WOOD_NATIVE_SPAN_M,
        CrossingStyle::IronTruss => IRON_TRUSS_NATIVE_SPAN_M,
        CrossingStyle::StoneArch => return None,
    };
    if !length_m.is_finite() || native <= 0.0 {
        return None;
    }
    Some((length_m / native).clamp(BRIDGE_SCALE_MIN, BRIDGE_SCALE_MAX))
}

/// Effective deck length the placed scaled mesh would occupy along the crossing, metres.
///
/// Short stone-arch crossings use [`tile_short_stone_arch`] instead of scaling.
#[must_use]
pub fn scaled_mesh_length_m(style: CrossingStyle, length_m: f64, drop_m: f64) -> Option<f64> {
    let scale = crossing_length_scale(style, length_m, drop_m)?;
    let native = match style {
        CrossingStyle::StoneArch | CrossingStyle::Viaduct => VIADUCT_NATIVE_SPAN_M,
        CrossingStyle::CoveredWood => COVERED_WOOD_NATIVE_SPAN_M,
        CrossingStyle::IronTruss => IRON_TRUSS_NATIVE_SPAN_M,
    };
    Some(native * scale)
}

/// Whether [`Crossing`] deck length is realizable with native meshes (tiling or scaled span).
#[must_use]
pub fn crossing_mesh_matches_length(crossing: &Crossing) -> bool {
    let len = crossing.length_m;
    let drop = crossing.drop_m;
    match crossing.style {
        CrossingStyle::StoneArch if !is_viaduct_crossing(len, drop) => {
            tile_short_stone_arch(len).is_some()
        }
        CrossingStyle::StoneArch
        | CrossingStyle::Viaduct
        | CrossingStyle::CoveredWood
        | CrossingStyle::IronTruss => scaled_mesh_length_m(crossing.style, len, drop)
            .is_some_and(|mesh_len| (mesh_len - len).abs() <= LENGTH_EPS_M),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_full_covers_native_stone_arch_span() {
        let tiles = tile_short_stone_arch(STONE_ARCH_SPAN_M).expect("11.6 m");
        assert_eq!(tiles.len(), 1);
        assert_eq!(tiles[0].piece, StoneArchPiece::Full);
        assert!((tiles[0].start_m).abs() < 1.0e-6);
    }

    #[test]
    fn five_point_eight_metre_is_one_half() {
        let tiles = tile_short_stone_arch(STONE_ARCH_HALF_SPAN_M).expect("5.8 m");
        assert_tiling_valid(STONE_ARCH_HALF_SPAN_M, &tiles);
        assert_eq!(tiles.len(), 1);
        assert_eq!(tiles[0].piece, StoneArchPiece::Half);
    }

    #[test]
    fn fourteen_and_sixteen_metre_prefer_full_plus_half() {
        for (len, half_start) in [(14.0, 8.2), (16.0, 10.2)] {
            let tiles = tile_short_stone_arch(len).unwrap_or_else(|| panic!("{len} m"));
            assert_tiling_valid(len, &tiles);
            assert_eq!(tiles.len(), 2);
            assert_eq!(tiles[0].piece, StoneArchPiece::Full);
            assert_eq!(tiles[1].piece, StoneArchPiece::Half);
            assert!(
                (tiles[1].start_m - half_start).abs() < LENGTH_EPS_M,
                "{tiles:?}"
            );
        }
    }

    #[test]
    fn scaled_covered_length_matches_when_in_clamp_range() {
        let mesh = scaled_mesh_length_m(CrossingStyle::CoveredWood, 18.0, 2.0).expect("mesh");
        assert!((mesh - 18.0).abs() < 1.0e-6);
    }

    #[test]
    fn viaduct_threshold_matches_world_mesh() {
        assert!(!is_viaduct_crossing(25.9, 11.9));
        assert!(is_viaduct_crossing(26.0, 2.0));
        assert!(is_viaduct_crossing(11.6, 12.0));
    }

    fn assert_tiling_valid(len: f64, tiles: &[StoneArchTile]) {
        assert!(
            tiles_are_valid(tiles, len),
            "invalid tiling for {len} m: {tiles:?}"
        );
        for window in tiles.windows(2) {
            let prev_end = window[0].start_m + window[0].piece.span_m();
            let overlap = prev_end - window[1].start_m;
            assert!(
                overlap + LENGTH_EPS_M >= STONE_ARCH_OVERLAP_M,
                "overlap {overlap} < {} for {tiles:?}",
                STONE_ARCH_OVERLAP_M
            );
        }
    }

    #[test]
    fn eighteen_metre_tiles_two_full_arches_with_overlap() {
        let len = 18.0;
        let tiles = tile_short_stone_arch(len).expect("18 m");
        assert_tiling_valid(len, &tiles);
        assert_eq!(tiles.len(), 2);
        assert_eq!(tiles[0].piece, StoneArchPiece::Full);
        assert_eq!(tiles[1].piece, StoneArchPiece::Full);
        assert!((tiles[1].start_m - 6.4).abs() < 0.05, "{:?}", tiles);
    }

    #[test]
    fn sixteen_point_eight_is_longest_full_plus_half() {
        let max_full_half = STONE_ARCH_SPAN_M + STONE_ARCH_HALF_SPAN_M - STONE_ARCH_OVERLAP_M;
        assert!((max_full_half - 16.8).abs() < LENGTH_EPS_M);
        let full_half = [
            StoneArchTile {
                start_m: 0.0,
                piece: StoneArchPiece::Full,
            },
            StoneArchTile {
                start_m: 11.0,
                piece: StoneArchPiece::Half,
            },
        ];
        assert_tiling_valid(16.8, &full_half);
        let tiles = tile_short_stone_arch(16.8).expect("16.8 m");
        assert_tiling_valid(16.8, &tiles);
        assert_eq!(tiles.len(), 2);
        assert_eq!(tiles[0].piece, StoneArchPiece::Full);
        assert_eq!(tiles[1].piece, StoneArchPiece::Half);
        assert!((tiles[1].start_m - 11.0).abs() < LENGTH_EPS_M);
        let over = tile_short_stone_arch(16.9).expect("16.9 m uses another layout");
        assert_tiling_valid(16.9, &over);
        assert!(
            !(over.len() == 2
                && over[0].piece == StoneArchPiece::Full
                && over[1].piece == StoneArchPiece::Half),
            "full+half pair cannot cover 16.9 m without a gap: {over:?}"
        );
    }

    #[test]
    fn every_successful_length_yields_gapless_valid_tiles() {
        let mut lengths = vec![
            5.8,
            11.6,
            14.0,
            16.0,
            16.8,
            18.0,
            22.0,
            STONE_ARCH_SPAN_M * 2.0 - STONE_ARCH_OVERLAP_M,
        ];
        lengths.sort_by(|a, b| a.partial_cmp(b).unwrap());
        lengths.dedup_by(|a, b| (*a - *b).abs() < LENGTH_EPS_M);
        for len in lengths {
            let tiles = tile_short_stone_arch(len).unwrap_or_else(|| panic!("{len} m"));
            assert_tiling_valid(len, &tiles);
        }
    }
}
