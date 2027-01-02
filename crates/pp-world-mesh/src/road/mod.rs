//! Road ribbon constants and trail ground sink shared by mesh baking.

use pp_ground::trail_ground_sink_m as ground_trail_ground_sink_m;

pub const RIBBON_WIDTH_M: f32 = 7.2;

/// Gravel and dirt bed on a trail course, at its widest reference.
pub const TRAIL_WIDTH_M: f32 = 1.65;

/// Crown height at the trail centre (metres below the ribbon crown sample).
/// Zero keeps the rideable tread flat with a gentle crown instead of a concave V-rut.
pub const TRAIL_CENTER_DROP_M: f32 = 0.0;

/// Full mesh strip from bank top to bank top (metres right of centre).
pub const TRAIL_STRIP_WIDTH_M: f32 = 2.475;

/// Symmetric vertical drops (metres below the trail crown) across the 9-vertex
/// trail cross-section: outer skirt buried below the sunk terrain, soft shoulder,
/// nearly flat gently-crowned rideable tread.
pub const TRAIL_CROSS_DROPS: [f32; 9] = [
    0.16,                // -(left_half + skirt): buried 4 cm below the -0.12 m sunk grass bed
    0.07,                // -(left_half + shoulder): soft gravel edge sloping into grass
    0.02,                // -left_half: outer edge of rideable tread
    0.005,               // -left_half * 0.5: flat rideable tread
    TRAIL_CENTER_DROP_M, // 0.0: gentle 2 cm crown at centre (zero V-seam)
    0.005,               // +right_half * 0.5: flat rideable tread
    0.02,                // +right_half: outer edge of rideable tread
    0.07,                // +(right_half + shoulder): soft gravel edge sloping into grass
    0.16,                // +(right_half + skirt): buried 4 cm below the -0.12 m sunk grass bed
];

/// Cross-section: (lateral metres right of centre, drop below side-dirt height).
pub const TRAIL_CROSS: [(f32, f32); 9] = [
    (-0.94, TRAIL_CROSS_DROPS[0]),
    (-0.78, TRAIL_CROSS_DROPS[1]),
    (-0.64, TRAIL_CROSS_DROPS[2]),
    (-0.32, TRAIL_CROSS_DROPS[3]),
    (0.0, TRAIL_CROSS_DROPS[4]),
    (0.32, TRAIL_CROSS_DROPS[5]),
    (0.64, TRAIL_CROSS_DROPS[6]),
    (0.78, TRAIL_CROSS_DROPS[7]),
    (0.94, TRAIL_CROSS_DROPS[8]),
];

/// Do not stitch ribbon quads when successive centre samples are farther apart than this.
pub const SAMPLE_GAP_M: f32 = 3.0;

/// 9-vertex branch spur cross-section sharing the main road's exact `u` fractions.
///
/// Five flat carriageway vertices (`u = 1/6 .. 5/6`, `drop = 0.0 m`) subdivide wide
/// flared junction mouths so oblique triangles never bridge above a banked main-road
/// edge and cross-slopes hug the terrain cleanly. Outer skirts drop `0.28 m` to bury
/// `22 cm` into `field.height(x, z)` with zero floating edges.
pub const BRANCH_CROSS_SECTION: [(f32, f32); 9] = [
    (0.0, 0.28),
    (0.95 / 9.0, 0.12),
    (1.5 / 9.0, 0.0),
    (3.0 / 9.0, 0.0),
    (4.5 / 9.0, 0.0),
    (6.0 / 9.0, 0.0),
    (7.5 / 9.0, 0.0),
    (8.05 / 9.0, 0.12),
    (1.0, 0.28),
];

/// Nominal terrain-hugging lift of a branch spur carriageway above `field.height(x, z)`, metres.
pub const BRANCH_TERRAIN_LIFT_M: f32 = 0.06;
/// Hard minimum distance from the main road centreline for any branch spur vertex or triangle, metres.
/// Keeps branch geometry strictly outside the 4.8 m paved black asphalt carriageway.
pub const BRANCH_MAIN_EDGE_MIN_M: f32 = 2.25;
/// Exact distance from the main road centreline where the branch spur's leading edge starts,
/// tucked cleanly underneath the outer half of the main road's white edge stripe (`2.16..2.34 m`).
pub const BRANCH_EDGE_START_M: f32 = 2.32;
/// Spur distance over which the curved T/Y apron flare eases to nominal width, metres.
pub const BRANCH_FLARE_SPAN_M: f32 = 7.0;
/// Extra ribbon width added to each side at `s = 0` for the curved T/Y junction apron, metres.
pub const BRANCH_FLARE_SIDE_M: f32 = 1.8;
/// Far-end distance over which the ribbon gently tapers down into the terrain bed, metres.
pub const BRANCH_TAIL_TAPER_M: f32 = 5.0;
/// Vertical drop applied at the very far tip of the spur, metres.
pub const BRANCH_TAIL_DROP_M: f32 = 0.25;

pub fn trail_ground_sink_m(distance_m: f32) -> f32 {
    let tread_drop = if distance_m <= 0.86 {
        TRAIL_CENTER_DROP_M
    } else if distance_m < 1.5 {
        TRAIL_CENTER_DROP_M * (1.0 - (distance_m - 0.86) / (1.5 - 0.86))
    } else {
        0.0
    };
    ground_trail_ground_sink_m(distance_m, tread_drop, 2.6)
}

#[allow(dead_code)]
fn trail_cross_drop_m(lateral_m: f32) -> f32 {
    let edge = TRAIL_CROSS.last().expect("trail cross-section").0.abs();
    if lateral_m >= edge {
        return 0.12;
    }
    let center = TRAIL_CROSS.len() / 2;
    for idx in center..TRAIL_CROSS.len() - 1 {
        let (l0, d0) = TRAIL_CROSS[idx];
        let (l1, d1) = TRAIL_CROSS[idx + 1];
        let a0 = l0.abs();
        let a1 = l1.abs();
        if lateral_m >= a0 && lateral_m <= a1 {
            let span = a1 - a0;
            let t = if span.abs() < f32::EPSILON {
                0.0
            } else {
                (lateral_m - a0) / span
            };
            return d0 + (d1 - d0) * t;
        }
    }
    TRAIL_CROSS[center].1
}

pub mod gutter_cover;
pub mod ribbon;
pub mod runs;
pub mod slices;

pub use gutter_cover::{RoadGutterCoverage, fill_cobble_brick_gutter_kerb_colors};
pub use ribbon::*;
pub use runs::*;
pub use slices::*;
