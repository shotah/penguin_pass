//! Resident scenery for courses built on an authored [`pp_course::Trough`].
//!
//! The whole fjord is baked once: terrain, open water, streams and falls, and
//! the authored props. Streamed chunks then carry only near scatter.

mod forest;
mod roadside;
mod solid;
mod terrain;
#[cfg(test)]
mod tests;
mod textures;
mod water;

use pp_course::Course;
use pp_ground::{TroughGround, trough_hash};
use pp_theme::ScatterLayer;
use pp_world::Field;
use rayon::prelude::*;

use crate::types::MeshData;

pub use terrain::drawn_y;
pub use textures::TroughImage;

/// Height above the water where forest gives out.
pub const TREE_LINE_M: f32 = 560.0;

/// One terrain tile. `COLOR` holds forest, meadow, ice, and sky visibility;
/// `UV` holds distance to the road and to the nearest stream edge.
#[derive(Clone, Debug, Default)]
pub struct TroughTile {
    pub mesh: MeshData,
    /// Coarser twin shown from afar. Empty when the tile has one level.
    pub coarse: MeshData,
}

/// Coarse square map of the whole trough: `[height, forest, ice, sky visibility]`.
#[derive(Clone, Debug, Default)]
pub struct TroughMap {
    pub origin: [f32; 2],
    pub cell: f32,
    pub n: usize,
    pub data: Vec<[f32; 4]>,
    road: Vec<[f32; 2]>,
}

impl TroughMap {
    /// Side length in metres.
    #[must_use]
    pub fn span(&self) -> f32 {
        self.cell * self.n as f32
    }

    /// Bilinear sample at `(x, z)`.
    #[must_use]
    pub fn sample(&self, x: f32, z: f32) -> [f32; 4] {
        let max = (self.n - 1) as f32 - 0.001;
        let fx = ((x - self.origin[0]) / self.cell - 0.5).clamp(0.0, max);
        let fz = ((z - self.origin[1]) / self.cell - 0.5).clamp(0.0, max);
        let (i, j) = (fx as usize, fz as usize);
        let (tx, tz) = (fx - i as f32, fz - j as f32);
        let k = j * self.n + i;
        let d = &self.data;
        std::array::from_fn(|c| {
            let a = d[k][c] + (d[k + 1][c] - d[k][c]) * tx;
            let b = d[k + self.n][c] + (d[k + self.n + 1][c] - d[k + self.n][c]) * tx;
            a + (b - a) * tz
        })
    }

    fn slope(&self, x: f32, z: f32) -> f32 {
        let e = self.cell * 0.5;
        let dx = self.sample(x + e, z)[0] - self.sample(x - e, z)[0];
        let dz = self.sample(x, z + e)[0] - self.sample(x, z - e)[0];
        dx.hypot(dz) / (2.0 * e)
    }

    /// Approximate distance to the road at any range.
    fn road_far(&self, x: f32, z: f32) -> f32 {
        self.road
            .iter()
            .map(|p| (p[0] - x).powi(2) + (p[1] - z).powi(2))
            .fold(f32::MAX, f32::min)
            .sqrt()
    }

    fn build(course: &Course, field: &Field, ground: &TroughGround) -> Self {
        let (min_x, max_x, min_z, max_z) = field.spans();
        let span = (max_x - min_x).max(max_z - min_z) + 2.0 * (terrain::REACH_M as f32 + 2_048.0);
        let n = 768_usize;
        let cell = span / n as f32;
        let origin = [
            (min_x + max_x) * 0.5 - span * 0.5,
            (min_z + max_z) * 0.5 - span * 0.5,
        ];
        let pos = |k: usize| {
            (
                origin[0] + ((k % n) as f32 + 0.5) * cell,
                origin[1] + ((k / n) as f32 + 0.5) * cell,
            )
        };
        let heights: Vec<f32> = (0..n * n)
            .into_par_iter()
            .map(|k| {
                let (x, z) = pos(k);
                field.height(x, z)
            })
            .collect();
        let land = ground.land();
        let water = land.water_y();
        let at = |i: i32, j: i32| {
            let c = |v: i32| v.clamp(0, n as i32 - 1) as usize;
            heights[c(j) * n + c(i)]
        };
        let data = (0..n * n)
            .into_par_iter()
            .map(|k| {
                let (i, j) = ((k % n) as i32, (k / n) as i32);
                let (x, z) = pos(k);
                let h = heights[k];
                let dx = at(i + 1, j) - at(i - 1, j);
                let dz = at(i, j + 1) - at(i, j - 1);
                let slope = dx.hypot(dz) / (2.0 * cell);
                let forest = if h > water {
                    land.forest(x, z, h, slope, TREE_LINE_M)
                } else {
                    0.0
                };
                let mut open = 0.0;
                for d in 0..8 {
                    let (sa, ca) = (d as f32 * std::f32::consts::FRAC_PI_4 + 0.3).sin_cos();
                    let mut top = 0.0_f32;
                    for r in [1.5_f32, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0] {
                        let o = at(i + (ca * r).round() as i32, j + (sa * r).round() as i32);
                        top = top.max((o.max(water) - h.max(water)) / (r * cell));
                    }
                    open += 1.0 - top / (1.0 + top * top).sqrt();
                }
                [h, forest, land.glacier(x, z), open / 8.0]
            })
            .collect();
        let count = (course.length_m() / 60.0).ceil().max(1.0) as usize;
        let road = (0..count)
            .map(|i| {
                let p = course.position_at(i as f64 * 60.0);
                [p[0], p[2]]
            })
            .collect();
        Self {
            origin,
            cell,
            n,
            data,
            road,
        }
    }
}

/// An authored prop seated in the world.
#[derive(Clone, Debug)]
pub struct PlacedTroughProp {
    pub id: String,
    pub position: [f32; 3],
    pub yaw: f32,
    pub scale: f32,
}

/// Everything resident for a trough course.
#[derive(Clone, Debug, Default)]
pub struct PreparedTrough {
    pub water_y: f32,
    pub snow_line: f32,
    pub map: TroughMap,
    pub tiles: Vec<TroughTile>,
    pub water: MeshData,
    pub streams: MeshData,
    pub spray: MeshData,
    /// Distant forest beyond the streamed scatter.
    pub forest: Vec<MeshData>,
    /// Guardrails, fences, walls, and posts along the road.
    pub roadside: Vec<MeshData>,
    pub props: Vec<PlacedTroughProp>,
    /// Tileable noise: two fractal channels, ridges, clumps.
    pub noise: TroughImage,
    /// Tileable fractured rock: slope in R and G, tone in B, height in A.
    pub rock: TroughImage,
}

impl PreparedTrough {
    /// Triangles in the full-detail terrain.
    #[must_use]
    pub fn triangle_count(&self) -> i32 {
        self.tiles.iter().map(|t| t.mesh.triangle_count()).sum()
    }
}

/// Bakes the resident scenery when `field` carries a trough.
#[must_use]
pub fn prepare(course: &Course, field: &Field) -> Option<PreparedTrough> {
    let ground = field.trough()?;
    let map = TroughMap::build(course, field, ground);
    let land = ground.land();
    let ((tiles, (streams, spray)), ((noise, rock), (forest, roadside))) = rayon::join(
        || {
            rayon::join(
                || terrain::build(field, ground, &map),
                || water::streams(field, ground, &map),
            )
        },
        || {
            rayon::join(
                || rayon::join(textures::noise, textures::rock),
                || {
                    rayon::join(
                        || forest::build(field, ground, &map),
                        || roadside::build(course, field, ground),
                    )
                },
            )
        },
    );
    let props = land
        .spec()
        .props
        .iter()
        .map(|p| {
            let y =
                p.y.map_or_else(|| drawn_y(field, ground, p.x, p.z), |y| land.water_y() + y);
            PlacedTroughProp {
                id: p.id.clone(),
                position: [p.x, y, p.z],
                yaw: p.yaw_deg.to_radians(),
                scale: p.scale,
            }
        })
        .collect();
    Some(PreparedTrough {
        water_y: land.water_y(),
        snow_line: field.snow_line(),
        water: water::surface(&map, land.water_y()),
        map,
        tiles,
        streams,
        spray,
        forest,
        roadside,
        props,
        noise,
        rock,
    })
}

/// Whether a scatter candidate belongs on the trough ground.
pub(crate) fn keeps_scatter(
    ground: &TroughGround,
    layer: &ScatterLayer,
    x: f32,
    y: f32,
    z: f32,
    slope: f32,
) -> bool {
    let kind = layer.kind.as_str();
    let tree = kind == "tree";
    if ground.cleared(x, z) && kind != "grass" {
        return false;
    }
    if ground.in_structure(x, z, if tree { 6.0 } else { 2.0 }) {
        return false;
    }
    if kind != "rock"
        && ground
            .stream_edge(x, z)
            .is_some_and(|e| e < if tree { 4.0 } else { 1.0 })
    {
        return false;
    }
    // Keep crowns off the carriageway on banks above the road.
    if tree && ground.road_distance(x, z, 12.0) < 11.0 {
        return false;
    }
    let land = ground.land();
    let roll = trough_hash((x * 8.0) as i32, (z * 8.0) as i32, layer.seed);
    let cover = || land.forest(x, z, y, slope, TREE_LINE_M);
    match kind {
        "tree" => {
            // Broadleaf and conifer layers share the same stands as the far forest.
            let share = forest::birch_share(x, z, y - land.water_y());
            let broad = layer.ids.first().is_some_and(|id| id.contains("birch"));
            let share = if broad { share } else { 1.0 - share };
            roll < cover() * 1.6 * share
        }
        "rock" => roll > land.meadow(x, z),
        "bush" => roll > land.meadow(x, z) * 0.9 && roll < 0.35 + cover(),
        "flower" => roll < 0.3 + land.meadow(x, z) - cover() * 0.25,
        _ => true,
    }
}
