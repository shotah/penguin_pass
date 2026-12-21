//! Corridor chunk indices along a centreline polyline (128 m chunks).
//!
//! Matches `ChunkGrid::chunks_along_polyline` (128 m default edge) so
//! [`crate::heightfield::Field`] corridor coordinates stay identical.

use std::collections::BTreeSet;

const DEFAULT_EDGE_M: f64 = 128.0;

#[derive(Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
struct ChunkCoord {
    x: i32,
    z: i32,
}

#[derive(Clone, Copy, PartialEq)]
struct ChunkBounds {
    min_x_m: f64,
    min_z_m: f64,
    max_x_m: f64,
    max_z_m: f64,
}

/// Chunks whose closed square comes within `half_width_m` of `points` (`[x, z]` metres).
#[must_use]
pub(crate) fn chunks_along_polyline(points: &[[f64; 2]], half_width_m: f64) -> Vec<(i32, i32)> {
    if points.len() < 2 || !half_width_m.is_finite() || half_width_m < 0.0 {
        return Vec::new();
    }
    if points
        .iter()
        .any(|point| !point[0].is_finite() || !point[1].is_finite())
    {
        return Vec::new();
    }
    let mut set = BTreeSet::new();
    let step = DEFAULT_EDGE_M.max(1.0);
    let mut anchor = 0usize;
    let mut travelled = 0.0_f64;
    for index in 1..points.len() {
        let dx = points[index][0] - points[index - 1][0];
        let dz = points[index][1] - points[index - 1][1];
        travelled += (dx * dx + dz * dz).sqrt();
        let last = index + 1 == points.len();
        if travelled >= step || last {
            for coord in chunks_in_capsule(
                points[anchor][0],
                points[anchor][1],
                points[index][0],
                points[index][1],
                half_width_m,
            ) {
                set.insert((coord.x, coord.z));
            }
            anchor = index;
            travelled = 0.0;
        }
    }
    set.into_iter().collect()
}

fn chunks_in_capsule(
    ax_m: f64,
    az_m: f64,
    bx_m: f64,
    bz_m: f64,
    half_width_m: f64,
) -> Vec<ChunkCoord> {
    let mut out = Vec::new();
    visit_capsule(ax_m, az_m, bx_m, bz_m, half_width_m, |coord| {
        out.push(coord)
    });
    out
}

fn visit_capsule(
    ax_m: f64,
    az_m: f64,
    bx_m: f64,
    bz_m: f64,
    half_width_m: f64,
    mut visit: impl FnMut(ChunkCoord),
) {
    if !half_width_m.is_finite()
        || half_width_m < 0.0
        || ![ax_m, az_m, bx_m, bz_m]
            .iter()
            .all(|value| value.is_finite())
    {
        return;
    }
    let min_x = ax_m.min(bx_m) - half_width_m;
    let max_x = ax_m.max(bx_m) + half_width_m;
    let min_z = az_m.min(bz_m) - half_width_m;
    let max_z = az_m.max(bz_m) + half_width_m;
    let limit = half_width_m * half_width_m;
    visit_rect(
        min_x,
        min_z,
        max_x,
        max_z,
        |bounds| segment_aabb_distance_sq(ax_m, az_m, bx_m, bz_m, bounds) <= limit,
        &mut visit,
    );
}

fn visit_rect(
    min_x: f64,
    min_z: f64,
    max_x: f64,
    max_z: f64,
    mut hit: impl FnMut(ChunkBounds) -> bool,
    visit: &mut impl FnMut(ChunkCoord),
) {
    if ![min_x, min_z, max_x, max_z]
        .iter()
        .all(|value| value.is_finite())
    {
        return;
    }
    let x0 = coord_component(min_x).saturating_sub(1);
    let x1 = coord_component(max_x);
    let z0 = coord_component(min_z).saturating_sub(1);
    let z1 = coord_component(max_z);
    for x in x0..=x1 {
        for z in z0..=z1 {
            let coord = ChunkCoord { x, z };
            if hit(bounds(coord)) {
                visit(coord);
            }
        }
    }
}

fn bounds(coord: ChunkCoord) -> ChunkBounds {
    let min_x_m = f64::from(coord.x) * DEFAULT_EDGE_M;
    let min_z_m = f64::from(coord.z) * DEFAULT_EDGE_M;
    ChunkBounds {
        min_x_m,
        min_z_m,
        max_x_m: min_x_m + DEFAULT_EDGE_M,
        max_z_m: min_z_m + DEFAULT_EDGE_M,
    }
}

fn coord_component(value: f64) -> i32 {
    if !value.is_finite() {
        return 0;
    }
    let quotient = (value / DEFAULT_EDGE_M).floor();
    if quotient >= f64::from(i32::MAX) {
        i32::MAX
    } else if quotient <= f64::from(i32::MIN) {
        i32::MIN
    } else {
        quotient as i32
    }
}

fn point_aabb_distance_sq(x: f64, z: f64, bounds: ChunkBounds) -> f64 {
    let dx = axis_distance(x, bounds.min_x_m, bounds.max_x_m);
    let dz = axis_distance(z, bounds.min_z_m, bounds.max_z_m);
    dx * dx + dz * dz
}

fn axis_distance(value: f64, min: f64, max: f64) -> f64 {
    if value < min {
        min - value
    } else if value > max {
        value - max
    } else {
        0.0
    }
}

fn segment_aabb_distance_sq(ax: f64, az: f64, bx: f64, bz: f64, bounds: ChunkBounds) -> f64 {
    if segment_intersects_aabb(ax, az, bx, bz, bounds) {
        return 0.0;
    }
    let mut best =
        point_aabb_distance_sq(ax, az, bounds).min(point_aabb_distance_sq(bx, bz, bounds));
    let corners = [
        (bounds.min_x_m, bounds.min_z_m),
        (bounds.min_x_m, bounds.max_z_m),
        (bounds.max_x_m, bounds.min_z_m),
        (bounds.max_x_m, bounds.max_z_m),
    ];
    for (cx, cz) in corners {
        best = best.min(point_segment_distance_sq(cx, cz, ax, az, bx, bz));
    }
    best
}

fn segment_intersects_aabb(ax: f64, az: f64, bx: f64, bz: f64, bounds: ChunkBounds) -> bool {
    let mut t0: f64 = 0.0;
    let mut t1: f64 = 1.0;
    let dx = bx - ax;
    let dz = bz - az;
    let mins = [bounds.min_x_m, bounds.min_z_m];
    let maxs = [bounds.max_x_m, bounds.max_z_m];
    let origin = [ax, az];
    let delta = [dx, dz];
    for axis in 0..2 {
        if delta[axis] == 0.0 {
            if origin[axis] < mins[axis] || origin[axis] > maxs[axis] {
                return false;
            }
            continue;
        }
        let inv = 1.0 / delta[axis];
        let mut near = (mins[axis] - origin[axis]) * inv;
        let mut far = (maxs[axis] - origin[axis]) * inv;
        if near > far {
            std::mem::swap(&mut near, &mut far);
        }
        t0 = t0.max(near);
        t1 = t1.min(far);
        if t0 > t1 {
            return false;
        }
    }
    true
}

fn point_segment_distance_sq(px: f64, pz: f64, ax: f64, az: f64, bx: f64, bz: f64) -> f64 {
    let dx = bx - ax;
    let dz = bz - az;
    let len_sq = dx * dx + dz * dz;
    if len_sq == 0.0 {
        let ox = px - ax;
        let oz = pz - az;
        return ox * ox + oz * oz;
    }
    let t = (((px - ax) * dx + (pz - az) * dz) / len_sq).clamp(0.0, 1.0);
    let cx = ax + dx * t;
    let cz = az + dz * t;
    let ox = px - cx;
    let oz = pz - cz;
    ox * ox + oz * oz
}

const CHUNK_M: f32 = 128.0;
const NEAR_ROAD_M: f32 = 48.0;
const FINE_M: f32 = 4.0;
const COARSE_M: f32 = 8.0;
/// Matches [`crate::heightfield`] far bake reach for shader haze.
const FAR_REACH_M: f32 = 5_600.0;

impl crate::Field {
    /// Visit each corridor chunk coordinate.
    pub fn each_corridor_chunk(&self, mut visit: impl FnMut(i32, i32)) {
        for &(cx, cz) in &self.corridor {
            visit(cx, cz);
        }
    }

    /// Corridor chunk coordinates, x then z.
    #[must_use]
    pub fn corridor(&self) -> &[(i32, i32)] {
        &self.corridor
    }

    /// Cell size of one corridor chunk: 4 m beside the road, 8 m further out.
    #[must_use]
    pub fn chunk_cell(&self, cx: i32, cz: i32) -> f32 {
        let center_x = cx as f32 * CHUNK_M + CHUNK_M * 0.5;
        let center_z = cz as f32 * CHUNK_M + CHUNK_M * 0.5;
        if self.road(center_x, center_z).0 < NEAR_ROAD_M {
            FINE_M
        } else {
            COARSE_M
        }
    }

    /// Distance from the world origin to the outer corner of the far grid.
    ///
    /// The shader hazes the last fifth of this distance so the mesh edge is
    /// not a hard line.
    #[must_use]
    pub fn haze_radius(&self) -> f32 {
        let reach = FAR_REACH_M;
        let min_x = self.span_min_x - reach;
        let max_x = self.span_max_x + reach;
        let min_z = self.span_min_z - reach;
        let max_z = self.span_max_z + reach;
        let corners = [
            (min_x, min_z),
            (min_x, max_z),
            (max_x, min_z),
            (max_x, max_z),
        ];
        corners
            .into_iter()
            .map(|(x, z)| x.hypot(z))
            .fold(1_000.0_f32, f32::max)
    }
}
