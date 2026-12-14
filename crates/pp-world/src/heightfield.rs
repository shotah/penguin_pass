//! The ground height the meshes and the scatter share.
//!
//! Near the centreline this is the exact relief formula. Further out it fades
//! to one baked surface. Every detail level calls [`Field::height`], so a
//! vertex cannot sit on a different formula from its neighbour.

use std::f32::consts::PI;

use pp_course::{Course, CutSide};
use pp_view::relief::{self, Relief};
use pp_view::roadbed::RoadIndex;
use pp_view::theme::Theme;

use crate::ChunkGrid;

const CHUNK_M: f32 = 128.0;
const CORRIDOR_HALF_M: f64 = 288.0;
const GRID_PAD_M: f32 = 360.0;
const GRID_CELL_M: f32 = 8.0;
const FAR_GRID_M: f32 = 48.0;
const FAR_PAD_M: f32 = 1_400.0;
const FAR_REACH_M: f32 = 5_600.0;
/// Within this distance of the centreline the ground is the exact formula.
const EXACT_NEAR_M: f32 = 96.0;
/// Past this distance the ground is the baked surface alone.
const EXACT_FAR_M: f32 = 192.0;
/// Chunks whose centre is this close to the road use the 4 m grid.
const NEAR_ROAD_M: f32 = 48.0;
const FINE_M: f32 = 4.0;
const COARSE_M: f32 = 8.0;
/// Spacing along the centerline when pre-sampling directed `cut_side` zones.
const ZONE_STEP_M: f64 = 16.0;
/// Smooth along-track transition half-width at zone boundaries, metres.
const ZONE_FADE_HALF_M: f64 = 50.0;
/// Smooth along-track curvature half-window (~160 m full Hann span), metres.
const AUTO_CURVATURE_HALF_WIN_M: f32 = 80.0;
/// Curvature scale mapping rad/m into `tanh` (~160 m radius reaches ~0.76 of max).
const AUTO_CURVATURE_SCALE_M: f32 = 160.0;
/// Maximum automatic bend-driven sidehill bias (inside spur +, outside valley -).
const AUTO_CURVATURE_MAX_BIAS: f32 = 0.65;
/// Minimum curvature bias magnitude worth indexing into the spatial grid.
const AUTO_CURVATURE_EPS: f32 = 1.0e-3;
/// Spatial grid cell size for directed cut-zone queries, metres.
const ZONE_CELL_M: f32 = 160.0;
/// Search radius for directed cut-zone samples around a world point, metres.
const ZONE_QUERY_RADIUS_M: f32 = 240.0;
/// Maximum search radius beyond the nearest road distance `dist`, metres (~3.6 sigma).
const ZONE_EXCESS_RADIUS_M: f32 = 165.0;
/// Gaussian blend radius across nearby cut-zone centerline samples, metres.
const ZONE_SIGMA_M: f32 = 45.0;
/// Distance from the road where directed cut bias begins fading out, metres.
const ZONE_FADE_START_M: f32 = 160.0;
/// Distance from the road where directed cut bias reaches zero, metres.
const ZONE_FADE_END_M: f32 = 240.0;

#[derive(Clone, Copy, Debug)]
struct CutZoneSample {
    x: f32,
    z: f32,
    right_x: f32,
    right_z: f32,
    asym: f32,
    both: f32,
}

/// Cell spacing of the pre-baked cut-bias lookup grid (`2 * GRID_CELL_M`), metres.
const BIAS_GRID_STRIDE: i32 = 2;
const BIAS_CELL_M: f32 = GRID_CELL_M * BIAS_GRID_STRIDE as f32;

/// Compact flat spatial grid of [`CutZoneSample`]s used to bake the O(1) bias grid.
#[derive(Clone, Debug, Default)]
struct ZoneSpatialGrid {
    origin_x: f32,
    origin_z: f32,
    nx: i32,
    nz: i32,
    cells: Vec<(u32, u32)>,
    samples: Vec<CutZoneSample>,
}

impl ZoneSpatialGrid {
    fn build(raw: Vec<CutZoneSample>) -> Self {
        if raw.is_empty() {
            return Self::default();
        }
        let mut min_x = f32::MAX;
        let mut max_x = f32::MIN;
        let mut min_z = f32::MAX;
        let mut max_z = f32::MIN;
        for sample in &raw {
            min_x = min_x.min(sample.x);
            max_x = max_x.max(sample.x);
            min_z = min_z.min(sample.z);
            max_z = max_z.max(sample.z);
        }
        let origin_x = (min_x / ZONE_CELL_M).floor() * ZONE_CELL_M;
        let origin_z = (min_z / ZONE_CELL_M).floor() * ZONE_CELL_M;
        let nx = (((max_x - origin_x) / ZONE_CELL_M).floor() as i32 + 1).max(1);
        let nz = (((max_z - origin_z) / ZONE_CELL_M).floor() as i32 + 1).max(1);
        let total_cells = (nx as usize).saturating_mul(nz as usize);
        let mut counts = vec![0_u32; total_cells];
        for sample in &raw {
            let ix = ((sample.x - origin_x) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nx - 1) as f32) as usize;
            let iz = ((sample.z - origin_z) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nz - 1) as f32) as usize;
            counts[iz * nx as usize + ix] += 1;
        }
        let mut cells = Vec::with_capacity(total_cells);
        let mut cursors = Vec::with_capacity(total_cells);
        let mut offset = 0_u32;
        for count in counts {
            cells.push((offset, count));
            cursors.push(offset);
            offset += count;
        }
        let mut samples = vec![
            CutZoneSample {
                x: 0.0,
                z: 0.0,
                right_x: 0.0,
                right_z: 1.0,
                asym: 0.0,
                both: 0.0,
            };
            raw.len()
        ];
        for sample in raw {
            let ix = ((sample.x - origin_x) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nx - 1) as f32) as usize;
            let iz = ((sample.z - origin_z) / ZONE_CELL_M)
                .floor()
                .clamp(0.0, (nz - 1) as f32) as usize;
            let cell_idx = iz * nx as usize + ix;
            let dst = cursors[cell_idx] as usize;
            cursors[cell_idx] += 1;
            samples[dst] = sample;
        }
        Self {
            origin_x,
            origin_z,
            nx,
            nz,
            cells,
            samples,
        }
    }

    fn cut_bias_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.samples.is_empty() || dist <= relief::FLAT_M || dist >= ZONE_FADE_END_M {
            return 0.0;
        }
        let search_r = (dist + ZONE_EXCESS_RADIUS_M).min(ZONE_QUERY_RADIUS_M);
        let min_ix = (((x - search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).max(0);
        let max_ix =
            (((x + search_r - self.origin_x) / ZONE_CELL_M).floor() as i32).min(self.nx - 1);
        let min_iz = (((z - search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).max(0);
        let max_iz =
            (((z + search_r - self.origin_z) / ZONE_CELL_M).floor() as i32).min(self.nz - 1);
        if min_ix > max_ix || min_iz > max_iz {
            return 0.0;
        }
        let max_d2 = search_r * search_r;
        let radial_start = search_r * 0.75;
        let dist2 = dist * dist;
        let inv_two_sigma2 = 1.0 / (2.0 * ZONE_SIGMA_M * ZONE_SIGMA_M);
        let mut sum_w = 0.0_f32;
        let mut sum_bias = 0.0_f32;
        let nx = self.nx as usize;
        for iz in min_iz..=max_iz {
            let row = iz as usize * nx;
            for ix in min_ix..=max_ix {
                let (start, len) = self.cells[row + ix as usize];
                if len == 0 {
                    continue;
                }
                let slice = &self.samples[start as usize..(start + len) as usize];
                for sample in slice {
                    let dx = x - sample.x;
                    let dz = z - sample.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 >= max_d2 {
                        continue;
                    }
                    let d = d2.sqrt();
                    let side_signed = dx * sample.right_x + dz * sample.right_z;
                    let lat = (side_signed / d.max(relief::FLAT_M)).clamp(-1.0, 1.0);
                    let local = (sample.asym * lat + sample.both).clamp(-1.0, 1.0);
                    let radial = 1.0 - relief::smoothstep(radial_start, search_r, d);
                    let excess_d2 = (d2 - dist2).max(0.0);
                    let w = (-excess_d2 * inv_two_sigma2).exp() * radial;
                    sum_w += w;
                    sum_bias += w * local;
                }
            }
        }
        if sum_w <= 1.0e-20 {
            return 0.0;
        }
        let far_fade = 1.0 - relief::smoothstep(ZONE_FADE_START_M, ZONE_FADE_END_M, dist);
        ((sum_bias / sum_w) * far_fade).clamp(-1.0, 1.0)
    }
}

/// Cuts the meadow under a bridge span. Blends only to the sides of the road.
#[derive(Clone, Debug)]
pub struct GroundNotch {
    /// Centre of the span on the horizontal plane.
    pub x: f32,
    /// Centre north coordinate.
    pub z: f32,
    /// Unit direction along the road, horizontal.
    pub dir_x: f32,
    /// Unit direction along the road, horizontal.
    pub dir_z: f32,
    /// Half the span length along the road.
    pub half_length_m: f32,
    /// Half the deck width perpendicular to the road.
    pub half_width_m: f32,
    /// Ground height inside the flat floor.
    pub floor_y: f32,
    /// Blend only sideways, outside `half_width_m`. No blend along the road.
    pub side_blend_m: f32,
}

/// Swells mountainside terrain beside an avalanche gallery or rock tunnel.
#[derive(Clone, Copy, Debug)]
pub struct GalleryMound {
    /// Centre of the structure on the horizontal plane.
    pub x: f32,
    /// Centre north coordinate.
    pub z: f32,
    /// Unit road forward X.
    pub dir_x: f32,
    /// Unit road forward Z.
    pub dir_z: f32,
    /// Road elevation at centre, metres.
    pub base_y: f32,
    /// Road grade (`dy / d_along`) so the spur follows road pitch.
    pub slope_y: f32,
    /// Half length along the road.
    pub half_length_m: f32,
    /// `0` = both sides (rock tunnel spur),
    /// `-1` = left cliff only (open right colonnade),
    /// `+1` = right cliff only (open left colonnade).
    pub cliff_side: i8,
    /// Peak height above the local road elevation at full envelope strength.
    pub peak_height_m: f32,
}

/// Course samples arranged so a chunk can ask "how far is the road?" on its own.
pub struct Field {
    origin_x: f32,
    origin_z: f32,
    cell: f32,
    nx: i32,
    nz: i32,
    dist: Vec<f32>,
    road_y: Vec<f32>,
    roads: RoadIndex,
    corridor: Vec<(i32, i32)>,
    span_min_x: f32,
    span_max_x: f32,
    span_min_z: f32,
    span_max_z: f32,
    relief: Relief,
    relief_seed: u32,
    far_origin_x: f32,
    far_origin_z: f32,
    far_cell: f32,
    far_nx: i32,
    far_nz: i32,
    far_dist: Vec<f32>,
    far_y: Vec<f32>,
    datum_y: f32,
    surface_origin_x: f32,
    surface_origin_z: f32,
    surface_cell: f32,
    surface_nx: i32,
    surface_nz: i32,
    surface: Vec<f32>,
    snow_line: f32,
    /// Flat pads for landmarks, `(x, z, radius_m, height_m)`.
    pads: Vec<(f32, f32, f32, f32)>,
    notches: Vec<GroundNotch>,
    gallery_mounds: Vec<GalleryMound>,
    bias_nx: i32,
    bias_nz: i32,
    cut_bias: Vec<f32>,
    has_explicit_zones: bool,
    baked_reach_m: Option<f32>,
}

impl Field {
    /// Build the distance grids from ribbon samples.
    ///
    /// Callers pass the ribbon samples, which sit 0.08 m above the course.
    /// The ground under the asphalt is lower by [`relief::ROAD_BED_CLEARANCE_M`] so the
    /// two surfaces do not fight.
    #[must_use]
    pub fn new(samples: &[[f32; 3]], seed: i32) -> Self {
        let lowered: Vec<[f32; 3]> = samples
            .iter()
            .map(|sample| {
                [
                    sample[0],
                    sample[1] - relief::ROAD_BED_CLEARANCE_M,
                    sample[2],
                ]
            })
            .collect();
        let samples = lowered.as_slice();
        let (min_x, max_x, min_z, max_z) = tight_bounds(samples);
        let cell = GRID_CELL_M;
        let origin_x = min_x - GRID_PAD_M;
        let origin_z = min_z - GRID_PAD_M;
        let nx = ((max_x + GRID_PAD_M - origin_x) / cell).ceil() as i32 + 1;
        let nz = ((max_z + GRID_PAD_M - origin_z) / cell).ceil() as i32 + 1;
        let nx = nx.max(1);
        let nz = nz.max(1);
        let mut dist = vec![f32::INFINITY; (nx * nz) as usize];
        let mut road_y = vec![0.0_f32; (nx * nz) as usize];
        let reach = (340.0 / cell).ceil() as i32;
        for (step, sample) in samples.iter().enumerate() {
            if step % 2 != 0 && step + 1 != samples.len() {
                continue;
            }
            let cx = ((sample[0] - origin_x) / cell).round() as i32;
            let cz = ((sample[2] - origin_z) / cell).round() as i32;
            for dz in -reach..=reach {
                for dx in -reach..=reach {
                    let ix = cx + dx;
                    let iz = cz + dz;
                    if ix < 0 || iz < 0 || ix >= nx || iz >= nz {
                        continue;
                    }
                    let x = origin_x + ix as f32 * cell;
                    let z = origin_z + iz as f32 * cell;
                    let d2 = (sample[0] - x).powi(2) + (sample[2] - z).powi(2);
                    let index = (iz * nx + ix) as usize;
                    if d2 < dist[index] {
                        dist[index] = d2;
                        road_y[index] = sample[1];
                    }
                }
            }
        }
        for value in &mut dist {
            if value.is_finite() {
                *value = value.sqrt();
            } else {
                *value = 1.0e9_f32;
            }
        }
        let polyline: Vec<[f64; 2]> = samples
            .iter()
            .map(|sample| [f64::from(sample[0]), f64::from(sample[2])])
            .collect();
        let corridor = ChunkGrid::default()
            .chunks_along_polyline(&polyline, CORRIDOR_HALF_M)
            .into_iter()
            .map(|coord| (coord.x, coord.z))
            .collect();
        let (far_origin_x, far_origin_z, far_nx, far_nz, far_dist, far_y) =
            far_distance_grid(samples, min_x, max_x, min_z, max_z);
        let datum_y = samples
            .get(samples.len() / 2)
            .map(|sample| sample[1])
            .unwrap_or(0.0);
        let auto_grid = build_auto_zone_grid(samples);
        let mut field = Self {
            origin_x,
            origin_z,
            cell,
            nx,
            nz,
            dist,
            road_y,
            roads: RoadIndex::build(samples),
            corridor,
            span_min_x: min_x,
            span_max_x: max_x,
            span_min_z: min_z,
            span_max_z: max_z,
            relief: Theme::builtin().relief,
            relief_seed: seed as u32,
            far_origin_x,
            far_origin_z,
            far_cell: FAR_GRID_M,
            far_nx,
            far_nz,
            far_dist,
            far_y,
            datum_y,
            surface_origin_x: 0.0,
            surface_origin_z: 0.0,
            surface_cell: 32.0,
            surface_nx: 1,
            surface_nz: 1,
            surface: vec![0.0],
            snow_line: 200.0,
            pads: Vec::new(),
            notches: Vec::new(),
            gallery_mounds: Vec::new(),
            bias_nx: 0,
            bias_nz: 0,
            cut_bias: Vec::new(),
            has_explicit_zones: false,
            baked_reach_m: None,
        };
        field.bake_cut_bias_grid(&auto_grid);
        field
    }

    /// Apply directed `cut_side` hillside relief from `course`'s authored zones.
    ///
    /// Explicit zones (`CutSide::Left`, `Right`, `Both`) take full priority over
    /// automatic bend-driven curvature sidehill, while unzoned spans keep the
    /// natural inside-spur / outside-valley bias. Transitions are smoothed over
    /// roughly 50 m along the centerline so zone boundaries never create terrain
    /// steps. May be called either before or after [`Self::use_relief`] /
    /// [`Self::use_relief_reach`]; if the surface has already been baked, it is
    /// re-baked with the new zones.
    pub fn set_course_zones(&mut self, course: &Course) {
        let length = course.length_m();
        let has_cut = course.zones().iter().any(|z| z.cut_side != CutSide::None);
        if length <= 0.0 {
            if self.has_explicit_zones {
                self.clear_cut_bias_grid();
                self.has_explicit_zones = false;
                if let Some(reach_m) = self.baked_reach_m {
                    self.bake_surface(reach_m);
                }
            }
            return;
        }
        if !has_cut && !self.has_explicit_zones {
            return;
        }

        let n = ((length / ZONE_STEP_M).ceil() as usize).max(1);
        let step = length / n as f64;
        let closed = course.is_closed();
        let mut positions = Vec::with_capacity(n);
        let mut exp_asym = Vec::with_capacity(n);
        let mut exp_both = Vec::with_capacity(n);
        let mut exp_weight = Vec::with_capacity(n);
        for i in 0..n {
            let d = (i as f64 + 0.5) * step;
            let pos = course.position_at(d);
            positions.push((pos[0], pos[2]));
            let (asym, both, w) = match course.zone_at(d).map(|z| z.cut_side) {
                Some(CutSide::Left) => (-1.0_f32, 0.0_f32, 1.0_f32),
                Some(CutSide::Right) => (1.0_f32, 0.0_f32, 1.0_f32),
                Some(CutSide::Both) => (0.0_f32, 1.0_f32, 1.0_f32),
                Some(CutSide::None) | None => (0.0_f32, 0.0_f32, 0.0_f32),
            };
            exp_asym.push(asym);
            exp_both.push(both);
            exp_weight.push(w);
        }

        let (_, auto_asym) = compute_auto_curvature_asym(&positions, closed, step as f32);
        let has_auto = auto_asym.iter().any(|&a| a.abs() > AUTO_CURVATURE_EPS);
        if !has_cut && !has_auto {
            self.clear_cut_bias_grid();
            self.has_explicit_zones = false;
            if let Some(reach_m) = self.baked_reach_m {
                self.bake_surface(reach_m);
            }
            return;
        }

        // Smooth explicit zone overrides along-track over ±ZONE_FADE_HALF_M with
        // a Hann bell so boundaries stay C1-continuous, then blend with automatic
        // bend-driven curvature bias where no explicit zone applies.
        let half_win = (ZONE_FADE_HALF_M / step).round() as isize;
        let denom = (half_win + 1).max(1) as f32;
        let mut raw_samples = Vec::with_capacity(n);
        for i in 0..n {
            let mut sum_w = 0.0_f32;
            let mut sum_asym = 0.0_f32;
            let mut sum_both = 0.0_f32;
            let mut sum_exp = 0.0_f32;
            for k in -half_win..=half_win {
                let w = 0.5 * (1.0 + (PI * k as f32 / denom).cos());
                let j = if closed {
                    (i as isize + k).rem_euclid(n as isize) as usize
                } else {
                    (i as isize + k).clamp(0, n as isize - 1) as usize
                };
                sum_w += w;
                sum_asym += w * exp_asym[j];
                sum_both += w * exp_both[j];
                sum_exp += w * exp_weight[j];
            }
            let inv_w = if sum_w > 0.0 { 1.0 / sum_w } else { 0.0 };
            let exp_frac = (sum_exp * inv_w).clamp(0.0, 1.0);
            let asym = sum_asym * inv_w + (1.0 - exp_frac) * auto_asym[i];
            let both = sum_both * inv_w;

            let d = (i as f64 + 0.5) * step;
            let tangent = course.tangent_at(d);
            let mut right_x = -tangent[2];
            let mut right_z = tangent[0];
            let span = right_x.hypot(right_z);
            if span > 1.0e-4 {
                right_x /= span;
                right_z /= span;
            } else {
                right_x = 0.0;
                right_z = 1.0;
            }
            raw_samples.push(CutZoneSample {
                x: positions[i].0,
                z: positions[i].1,
                right_x,
                right_z,
                asym,
                both,
            });
        }

        let zone_grid = ZoneSpatialGrid::build(raw_samples);
        self.bake_cut_bias_grid(&zone_grid);
        self.has_explicit_zones = has_cut;
        if let Some(reach_m) = self.baked_reach_m {
            self.bake_surface(reach_m);
        }
    }

    fn clear_cut_bias_grid(&mut self) {
        self.bias_nx = 0;
        self.bias_nz = 0;
        self.cut_bias.clear();
    }

    /// Pre-bake the smooth Gaussian sidehill bias onto a 16 m corridor grid so
    /// every per-vertex height lookup runs in O(1) (4 array reads + bilinear blend).
    fn bake_cut_bias_grid(&mut self, zone_grid: &ZoneSpatialGrid) {
        if zone_grid.samples.is_empty() {
            self.clear_cut_bias_grid();
            return;
        }
        let bias_nx = ((self.nx - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let bias_nz = ((self.nz - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let mut grid = vec![0.0_f32; (bias_nx * bias_nz) as usize];
        let limit_m = ZONE_FADE_END_M + BIAS_CELL_M;
        for bz in 0..bias_nz {
            let gz = (bz * BIAS_GRID_STRIDE).min(self.nz - 1);
            let z = self.origin_z + gz as f32 * self.cell;
            let dist_row = (gz * self.nx) as usize;
            let bias_row = (bz * bias_nx) as usize;
            for bx in 0..bias_nx {
                let gx = (bx * BIAS_GRID_STRIDE).min(self.nx - 1);
                let grid_dist = self.dist[dist_row + gx as usize];
                if grid_dist >= limit_m {
                    continue;
                }
                let x = self.origin_x + gx as f32 * self.cell;
                // Sample with dist clamped above FLAT_M so points right beside the
                // road still populate the bilinear stencil cleanly.
                let query_dist = grid_dist.max(relief::FLAT_M + 0.1);
                grid[bias_row + bx as usize] = zone_grid.cut_bias_at(x, z, query_dist);
            }
        }
        self.bias_nx = bias_nx;
        self.bias_nz = bias_nz;
        self.cut_bias = grid;
    }

    /// Level small pads into the ground. A pad never changes the road bed:
    /// inside 12 m of the centreline the height is left alone.
    pub fn set_pads(&mut self, pads: Vec<(f32, f32, f32, f32)>) {
        self.pads = pads;
    }

    /// Bridge and crossing cuts under the span. Applied after landmark pads.
    pub fn set_notches(&mut self, notches: Vec<GroundNotch>) {
        self.notches = notches;
    }

    /// Camber per centreline sample (`bank_rad`), matched to ribbon samples in length.
    pub fn set_road_banks(&mut self, bank_rad: &[f32]) {
        self.roads.set_banks(bank_rad);
    }

    /// Mountainside spurs for galleries and rock tunnels. Applied after bridge notches.
    pub fn set_gallery_mounds(&mut self, mounds: Vec<GalleryMound>) {
        self.gallery_mounds = mounds;
    }

    /// Mountains for this theme, then one baked surface every level samples.
    pub fn use_relief(&mut self, relief: Relief, seed: u32) {
        self.use_relief_reach(relief, seed, FAR_REACH_M + 400.0);
    }

    /// Like [`Self::use_relief`], but pads the sample bounds by `reach_m` instead
    /// of the full-course reach. Endless streaming passes roughly the near
    /// radius plus corridor, unload margin, and field pad (~1 km) so the bake
    /// stays on the frame thread without sampling a continent-wide grid.
    pub fn use_relief_reach(&mut self, relief: Relief, seed: u32, reach_m: f32) {
        self.relief = relief;
        self.relief_seed = seed;
        self.baked_reach_m = Some(reach_m);
        self.bake_surface(reach_m);
    }

    /// Override the snow line after a bake. Closed courses keep the value from
    /// the baked height range; endless streaming sets the theme relief line.
    pub fn set_snow_line(&mut self, meters: f32) {
        self.snow_line = meters;
    }

    fn bake_surface(&mut self, reach: f32) {
        let cell = 48.0;
        let origin_x = ((self.span_min_x - reach) / cell).floor() * cell;
        let origin_z = ((self.span_min_z - reach) / cell).floor() * cell;
        let max_x = self.span_max_x + reach;
        let max_z = self.span_max_z + reach;
        let nx = ((max_x - origin_x) / cell).ceil() as i32 + 1;
        let nz = ((max_z - origin_z) / cell).ceil() as i32 + 1;
        let nx = nx.max(2);
        let nz = nz.max(2);
        let mut surface = vec![0.0_f32; (nx * nz) as usize];
        let mut elev_min = f32::MAX;
        let mut elev_max = f32::MIN;
        for iz in 0..nz {
            for ix in 0..nx {
                let x = origin_x + ix as f32 * cell;
                let z = origin_z + iz as f32 * cell;
                let h = self.height_exact(x, z);
                surface[(iz * nx + ix) as usize] = h;
                elev_min = elev_min.min(h);
                elev_max = elev_max.max(h);
            }
        }
        let span = (elev_max - elev_min).max(80.0);
        self.snow_line = elev_min + span * 0.78;
        self.surface_origin_x = origin_x;
        self.surface_origin_z = origin_z;
        self.surface_cell = cell;
        self.surface_nx = nx;
        self.surface_nz = nz;
        self.surface = surface;
    }

    /// The exact relief formula, before the far bake is blended in.
    #[must_use]
    pub fn height_exact(&self, x: f32, z: f32) -> f32 {
        let (dist, road_y, field_y) = self.road_inputs(x, z);
        let cut_bias = self.cut_bias_at(x, z, dist);
        relief::compose_directed(
            x,
            z,
            dist,
            road_y,
            field_y,
            &self.relief,
            self.relief_seed,
            cut_bias,
        )
    }

    fn cut_bias_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.cut_bias.is_empty() || dist <= relief::FLAT_M || dist >= ZONE_FADE_END_M {
            return 0.0;
        }
        let fx = (x - self.origin_x) / BIAS_CELL_M;
        let fz = (z - self.origin_z) / BIAS_CELL_M;
        let x0 = fx.floor() as i32;
        let z0 = fz.floor() as i32;
        if x0 < 0 || z0 < 0 || x0 + 1 >= self.bias_nx || z0 + 1 >= self.bias_nz {
            return 0.0;
        }
        let tx = fx - x0 as f32;
        let tz = fz - z0 as f32;
        let nx = self.bias_nx as usize;
        let row0 = z0 as usize * nx + x0 as usize;
        let row1 = row0 + nx;
        let a = self.cut_bias[row0] + (self.cut_bias[row0 + 1] - self.cut_bias[row0]) * tx;
        let b = self.cut_bias[row1] + (self.cut_bias[row1 + 1] - self.cut_bias[row1]) * tx;
        (a + (b - a) * tz).clamp(-1.0, 1.0)
    }

    fn road_inputs(&self, x: f32, z: f32) -> (f32, f32, f32) {
        let Some((dist, tight, wide)) = self.roads.blend_heights(x, z) else {
            return (3_000.0, self.datum_y, self.datum_y);
        };
        let mix = relief::smoothstep(6.0, 30.0, dist);
        let mut road_y = tight * (1.0 - mix) + wide * mix;
        if dist <= 18.0 {
            road_y += self.roads.bank_height_offset(x, z);
        }
        (dist, road_y, wide)
    }

    /// Horizontal distance to the centreline and that sample's height.
    ///
    /// Inside the road bed the distance is measured against every sample, not
    /// the 8 m grid, so a parallel leg cannot hide the nearer one.
    #[must_use]
    pub fn road(&self, x: f32, z: f32) -> (f32, f32) {
        let (grid_distance, grid_height) = self.grid_road(x, z);
        if grid_distance <= 24.0 {
            return self
                .roads
                .nearest(x, z, 48.0)
                .unwrap_or((grid_distance, grid_height));
        }
        if grid_distance < 1.0e8 {
            return (grid_distance, grid_height);
        }
        let (far_distance, far_height) = self.far_road(x, z);
        if far_distance < 1.0e8 {
            return (far_distance, far_height);
        }
        (2_000.0, self.datum_y)
    }

    /// Horizontal distance to the nearest centreline segment, for trail meshing.
    #[must_use]
    pub fn road_segment_distance(&self, x: f32, z: f32) -> f32 {
        if self.grid_road(x, z).0 <= 24.0
            && let Some(dist) = self.roads.nearest_segment_distance(x, z, 24.0)
        {
            return dist;
        }
        self.road(x, z).0
    }

    /// Terrain height at a world position.
    ///
    /// The 48 m bake cannot hold the road bed or its banks, so near the road
    /// the height is the exact formula. It fades to the bake between
    /// [`EXACT_NEAR_M`] and [`EXACT_FAR_M`] from the centreline. The fade is a
    /// function of position only, so every level still agrees.
    #[must_use]
    pub fn height(&self, x: f32, z: f32) -> f32 {
        let base = if self.road(x, z).0 > EXACT_FAR_M + 16.0 {
            self.sample_surface(x, z)
        } else {
            let (dist, road_y, field_y) = self.road_inputs(x, z);
            let cut_bias = self.cut_bias_at(x, z, dist);
            let exact = relief::compose_directed(
                x,
                z,
                dist,
                road_y,
                field_y,
                &self.relief,
                self.relief_seed,
                cut_bias,
            );
            let fade = relief::smoothstep(EXACT_NEAR_M, EXACT_FAR_M, dist);
            if fade <= 0.0 {
                exact
            } else {
                exact + (self.sample_surface(x, z) - exact) * fade
            }
        };
        self.with_gallery_mounds(x, z, self.with_notches(x, z, self.with_pads(x, z, base)))
    }

    fn with_notches(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.notches.is_empty() {
            return height;
        }
        let mut out = height;
        for notch in &self.notches {
            let along = (x - notch.x) * notch.dir_x + (z - notch.z) * notch.dir_z;
            if along.abs() > notch.half_length_m {
                continue;
            }
            let perp_x = -notch.dir_z;
            let perp_z = notch.dir_x;
            let across = ((x - notch.x) * perp_x + (z - notch.z) * perp_z).abs();
            if across <= notch.half_width_m {
                out = notch.floor_y;
            } else if across < notch.half_width_m + notch.side_blend_m {
                let edge = relief::smoothstep(
                    notch.half_width_m,
                    notch.half_width_m + notch.side_blend_m,
                    across,
                );
                out = notch.floor_y * (1.0 - edge) + height * edge;
            }
        }
        out
    }

    fn with_gallery_mounds(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.gallery_mounds.is_empty() {
            return height;
        }
        let mut out = height;
        for mound in &self.gallery_mounds {
            let along = (x - mound.x) * mound.dir_x + (z - mound.z) * mound.dir_z;
            let abs_along = along.abs();
            let taper_end = mound.half_length_m + 22.0;
            if abs_along > taper_end {
                continue;
            }
            let env_along = if abs_along <= mound.half_length_m {
                1.0
            } else {
                1.0 - relief::smoothstep(mound.half_length_m, taper_end, abs_along)
            };
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            let env_across = if mound.cliff_side == 0 {
                let d = across.abs();
                if d <= 8.2 {
                    0.0
                } else {
                    let rise = relief::smoothstep(8.2, 15.5, d);
                    let outer = 1.0 - relief::smoothstep(18.0, 48.0, d);
                    let undulation = 0.82 + 0.18 * (along * 0.11 + d * 0.09).sin();
                    rise * outer * undulation
                }
            } else {
                let d = across * (mound.cliff_side as f32);
                if d <= 7.2 {
                    0.0
                } else {
                    let rise = relief::smoothstep(7.2, 13.5, d);
                    let outer = 1.0 - relief::smoothstep(20.0, 54.0, d);
                    rise * outer
                }
            };
            if env_along <= 0.0 || env_across <= 0.0 {
                continue;
            }
            let road_y_here = mound.base_y + along * mound.slope_y;
            let target_y = road_y_here + mound.peak_height_m * env_along * env_across;
            out = out.max(target_y);
        }
        out
    }

    fn with_pads(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.pads.is_empty() || self.road(x, z).0 < 12.0 {
            return height;
        }
        let mut out = height;
        for &(px, pz, radius, flat) in &self.pads {
            let distance = (x - px).hypot(z - pz);
            if distance >= radius {
                continue;
            }
            let edge = relief::smoothstep(radius * 0.45, radius, distance);
            out = flat * (1.0 - edge) + height * edge;
        }
        out
    }

    fn sample_surface(&self, x: f32, z: f32) -> f32 {
        let cell = self.surface_cell;
        let fx = (x - self.surface_origin_x) / cell;
        let fz = (z - self.surface_origin_z) / cell;
        let x0 = fx.floor() as i32;
        let z0 = fz.floor() as i32;
        let tx = fx - x0 as f32;
        let tz = fz - z0 as f32;
        let h00 = self.surface_at(x0, z0);
        let h10 = self.surface_at(x0 + 1, z0);
        let h01 = self.surface_at(x0, z0 + 1);
        let h11 = self.surface_at(x0 + 1, z0 + 1);
        let a = h00 + (h10 - h00) * tx;
        let b = h01 + (h11 - h01) * tx;
        a + (b - a) * tz
    }

    fn surface_at(&self, ix: i32, iz: i32) -> f32 {
        if self.surface.is_empty() {
            return self.datum_y;
        }
        let ix = ix.clamp(0, self.surface_nx - 1);
        let iz = iz.clamp(0, self.surface_nz - 1);
        self.surface[(iz * self.surface_nx + ix) as usize]
    }

    fn grid_road(&self, x: f32, z: f32) -> (f32, f32) {
        let ix = ((x - self.origin_x) / self.cell).round() as i32;
        let iz = ((z - self.origin_z) / self.cell).round() as i32;
        if ix < 0 || iz < 0 || ix >= self.nx || iz >= self.nz {
            return (1.0e9, 0.0);
        }
        let index = (iz * self.nx + ix) as usize;
        (self.dist[index], self.road_y[index])
    }

    fn far_road(&self, x: f32, z: f32) -> (f32, f32) {
        let ix = ((x - self.far_origin_x) / self.far_cell).round() as i32;
        let iz = ((z - self.far_origin_z) / self.far_cell).round() as i32;
        if ix < 0 || iz < 0 || ix >= self.far_nx || iz >= self.far_nz {
            return (1.0e9, self.datum_y);
        }
        let index = (iz * self.far_nx + ix) as usize;
        (self.far_dist[index], self.far_y[index])
    }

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

    /// Snow line for this course, relative to the baked height range.
    #[must_use]
    pub fn snow_line(&self) -> f32 {
        self.snow_line
    }

    /// Axis-aligned bounds of the centreline samples, in meters.
    #[must_use]
    pub fn spans(&self) -> (f32, f32, f32, f32) {
        (
            self.span_min_x,
            self.span_max_x,
            self.span_min_z,
            self.span_max_z,
        )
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

/// Build automatic bend-driven sidehill samples directly from a centerline polyline.
///
/// Resamples the polyline uniformly along horizontal arc length, computes low-frequency
/// signed curvature smoothed over a ~160 m Hann window, and biases the inside of each
/// bend upward (mountain spur) and the outside downward (open valley view).
fn build_auto_zone_grid(samples: &[[f32; 3]]) -> ZoneSpatialGrid {
    if samples.len() < 3 {
        return ZoneSpatialGrid::default();
    }
    let mut pts: Vec<(f32, f32)> = Vec::with_capacity(samples.len());
    let mut cum_s: Vec<f32> = Vec::with_capacity(samples.len());
    for sample in samples {
        let p = (sample[0], sample[2]);
        if let Some(&prev) = pts.last() {
            let seg = (p.0 - prev.0).hypot(p.1 - prev.1);
            if seg < 1.0e-4 {
                continue;
            }
            let next_s = cum_s.last().copied().unwrap_or(0.0) + seg;
            pts.push(p);
            cum_s.push(next_s);
        } else {
            pts.push(p);
            cum_s.push(0.0);
        }
    }
    if pts.len() < 3 {
        return ZoneSpatialGrid::default();
    }
    let mut total_len = *cum_s.last().unwrap_or(&0.0);
    if total_len < 24.0 {
        return ZoneSpatialGrid::default();
    }
    let first = pts[0];
    let last = *pts.last().unwrap_or(&first);
    let seam = (last.0 - first.0).hypot(last.1 - first.1);
    let closed = total_len >= 40.0 && seam <= 12.0;
    if closed && seam > 1.0e-4 {
        total_len += seam;
        pts.push(first);
        cum_s.push(total_len);
    }

    let n = ((total_len / ZONE_STEP_M as f32).round() as usize).max(3);
    let step = total_len / n as f32;
    let mut positions = Vec::with_capacity(n);
    let mut seg_idx = 0_usize;
    let last_seg = pts.len().saturating_sub(2);
    for i in 0..n {
        let target_s = (i as f32 + 0.5) * step;
        while seg_idx < last_seg && cum_s[seg_idx + 1] < target_s {
            seg_idx += 1;
        }
        let s0 = cum_s[seg_idx];
        let s1 = cum_s[seg_idx + 1];
        let denom = (s1 - s0).max(1.0e-6);
        let t = ((target_s - s0) / denom).clamp(0.0, 1.0);
        let p0 = pts[seg_idx];
        let p1 = pts[seg_idx + 1];
        positions.push((p0.0 + (p1.0 - p0.0) * t, p0.1 + (p1.1 - p0.1) * t));
    }

    let (rights, auto_asym) = compute_auto_curvature_asym(&positions, closed, step);
    if !auto_asym.iter().any(|&a| a.abs() > AUTO_CURVATURE_EPS) {
        return ZoneSpatialGrid::default();
    }
    let raw: Vec<CutZoneSample> = positions
        .into_iter()
        .zip(rights)
        .zip(auto_asym)
        .map(|(((x, z), (right_x, right_z)), asym)| CutZoneSample {
            x,
            z,
            right_x,
            right_z,
            asym,
            both: 0.0,
        })
        .collect();
    ZoneSpatialGrid::build(raw)
}

/// Unit right-hand vectors and Hann-smoothed curvature sidehill bias (`-0.65..=0.65`)
/// along evenly spaced centerline `(x, z)` points.
fn compute_auto_curvature_asym(
    positions: &[(f32, f32)],
    closed: bool,
    step_m: f32,
) -> (Vec<(f32, f32)>, Vec<f32>) {
    let n = positions.len();
    if n < 3 || !step_m.is_finite() || step_m <= 1.0e-3 {
        return (vec![(0.0, 1.0); n], vec![0.0; n]);
    }
    let mut rights = Vec::with_capacity(n);
    let mut raw_kappa = Vec::with_capacity(n);
    for i in 0..n {
        let prev = if closed {
            (i + n - 1) % n
        } else {
            i.saturating_sub(1)
        };
        let next = if closed {
            (i + 1) % n
        } else {
            (i + 1).min(n - 1)
        };
        let p_prev = positions[prev];
        let p_cur = positions[i];
        let p_next = positions[next];
        let t_in = unit_xz(p_cur.0 - p_prev.0, p_cur.1 - p_prev.1);
        let t_out = unit_xz(p_next.0 - p_cur.0, p_next.1 - p_cur.1);
        let (t_in, t_out) = match (t_in, t_out) {
            (Some(a), Some(b)) => (a, b),
            (Some(a), None) => (a, a),
            (None, Some(b)) => (b, b),
            (None, None) => ((1.0, 0.0), (1.0, 0.0)),
        };
        let t_mid = unit_xz(t_in.0 + t_out.0, t_in.1 + t_out.1).unwrap_or(t_out);
        rights.push((-t_mid.1, t_mid.0));
        // Right turn (toward +right) has positive cross = t_in.x * t_out.z - t_in.z * t_out.x,
        // so positive asym lifts the inside (+lat) and drops the outside (-lat).
        let cross = t_in.0 * t_out.1 - t_in.1 * t_out.0;
        let dot = t_in.0 * t_out.0 + t_in.1 * t_out.1;
        raw_kappa.push(cross.atan2(dot) / step_m);
    }

    let half_win = (AUTO_CURVATURE_HALF_WIN_M / step_m).round().max(1.0) as isize;
    let denom = (half_win + 1) as f32;
    let mut asym = Vec::with_capacity(n);
    for i in 0..n {
        let mut sum_w = 0.0_f32;
        let mut sum_k = 0.0_f32;
        for k in -half_win..=half_win {
            let w = 0.5 * (1.0 + (PI * k as f32 / denom).cos());
            let j = if closed {
                (i as isize + k).rem_euclid(n as isize) as usize
            } else {
                (i as isize + k).clamp(0, n as isize - 1) as usize
            };
            sum_w += w;
            sum_k += w * raw_kappa[j];
        }
        let k_smooth = if sum_w > 0.0 { sum_k / sum_w } else { 0.0 };
        asym.push((k_smooth * AUTO_CURVATURE_SCALE_M).tanh() * AUTO_CURVATURE_MAX_BIAS);
    }
    (rights, asym)
}

fn unit_xz(dx: f32, dz: f32) -> Option<(f32, f32)> {
    let len = dx.hypot(dz);
    (len > 1.0e-4).then_some((dx / len, dz / len))
}

fn tight_bounds(samples: &[[f32; 3]]) -> (f32, f32, f32, f32) {
    let mut min_x = f32::MAX;
    let mut max_x = f32::MIN;
    let mut min_z = f32::MAX;
    let mut max_z = f32::MIN;
    for sample in samples {
        min_x = min_x.min(sample[0]);
        max_x = max_x.max(sample[0]);
        min_z = min_z.min(sample[2]);
        max_z = max_z.max(sample[2]);
    }
    if samples.is_empty() {
        (0.0, 0.0, 0.0, 0.0)
    } else {
        (min_x, max_x, min_z, max_z)
    }
}

fn far_distance_grid(
    samples: &[[f32; 3]],
    min_x: f32,
    max_x: f32,
    min_z: f32,
    max_z: f32,
) -> (f32, f32, i32, i32, Vec<f32>, Vec<f32>) {
    let origin_x = min_x - FAR_PAD_M;
    let origin_z = min_z - FAR_PAD_M;
    let nx = ((max_x + FAR_PAD_M - origin_x) / FAR_GRID_M).ceil() as i32 + 1;
    let nz = ((max_z + FAR_PAD_M - origin_z) / FAR_GRID_M).ceil() as i32 + 1;
    let nx = nx.max(1);
    let nz = nz.max(1);
    let mut dist = vec![f32::INFINITY; (nx * nz) as usize];
    let mut road_y = vec![0.0_f32; (nx * nz) as usize];
    let reach = (FAR_PAD_M / FAR_GRID_M).ceil() as i32;
    for (step, sample) in samples.iter().enumerate() {
        if step % 4 != 0 && step + 1 != samples.len() {
            continue;
        }
        let cx = ((sample[0] - origin_x) / FAR_GRID_M).round() as i32;
        let cz = ((sample[2] - origin_z) / FAR_GRID_M).round() as i32;
        for dz in -reach..=reach {
            for dx in -reach..=reach {
                let ix = cx + dx;
                let iz = cz + dz;
                if ix < 0 || iz < 0 || ix >= nx || iz >= nz {
                    continue;
                }
                let x = origin_x + ix as f32 * FAR_GRID_M;
                let z = origin_z + iz as f32 * FAR_GRID_M;
                let d2 = (sample[0] - x).powi(2) + (sample[2] - z).powi(2);
                let index = (iz * nx + ix) as usize;
                if d2 < dist[index] {
                    dist[index] = d2;
                    road_y[index] = sample[1];
                }
            }
        }
    }
    for value in &mut dist {
        if value.is_finite() {
            *value = value.sqrt();
        } else {
            *value = 1.0e9_f32;
        }
    }
    (origin_x, origin_z, nx, nz, dist, road_y)
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
    use pp_view::theme::Theme;
    use std::time::Instant;

    use crate::ground;

    fn field_for(course: &Course) -> Field {
        let mut raw = Vec::new();
        let mut distance = 0.0;
        let length = course.length_m();
        while distance < length {
            let position = course.position_at(distance);
            raw.push([position[0], position[1] + 0.08, position[2]]);
            distance += 2.0;
        }
        raw.push({
            let position = course.position_at(0.0);
            [position[0], position[1] + 0.08, position[2]]
        });
        let mut field = Field::new(&raw, 7);
        field.use_relief(Theme::builtin().relief, 7);
        field
    }

    fn assert_bed(course: &Course) {
        let field = field_for(course);
        let mut distance = 0.0;
        let length = course.length_m();
        while distance < length {
            let position = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let mut right_x = -tangent[2];
            let mut right_z = tangent[0];
            let span = (right_x * right_x + right_z * right_z).sqrt();
            if span > 1.0e-4 {
                right_x /= span;
                right_z /= span;
            }
            let road_surface = position[1] + 0.08;
            for offset in [-3.0_f32, 0.0, 3.0] {
                let x = position[0] + right_x * offset;
                let z = position[2] + right_z * offset;
                let height = field.height(x, z);
                let formula = field.height_exact(x, z);
                assert!(
                    (height - formula).abs() < 0.05,
                    "bed drift {height:.3} vs formula {formula:.3} at {distance:.0} m offset {offset}"
                );
                assert!(
                    height <= road_surface + 0.005,
                    "ground {height:.3} rises above the road {road_surface:.3} at {distance:.0} m offset {offset}"
                );
            }
            distance += 2.0;
        }
    }

    #[test]
    fn streaming_reach_bakes_a_smaller_surface() {
        let samples = vec![[0.0_f32, 100.0, 0.0], [2_000.0, 180.0, 0.0]];
        let relief = Theme::builtin().relief;
        let mut full = Field::new(&samples, 1);
        full.use_relief(relief.clone(), 7);
        let mut short = Field::new(&samples, 1);
        short.use_relief_reach(relief, 7, 512.0);
        assert!(
            short.surface_nx * short.surface_nz < full.surface_nx * full.surface_nz,
            "streaming bake should sample fewer cells"
        );
    }

    #[test]
    fn set_snow_line_overrides_the_baked_default() {
        let samples = vec![[0.0_f32, 80.0, 0.0], [400.0, 220.0, 0.0]];
        let mut field = Field::new(&samples, 1);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field.set_snow_line(150.0);
        assert_eq!(field.snow_line(), 150.0);
    }

    #[test]
    fn the_road_bed_stays_under_the_pavement() {
        assert_bed(&Course::penguin_pass());
        let spec = RouteSpec::new(
            "mountain",
            11,
            10_000.0,
            Terrain::Preset(TerrainPreset::Mountain),
        );
        let course = generate(&spec).expect("mountain").course().clone();
        assert_bed(&course);
    }

    #[test]
    fn twenty_km_field_build_and_plan_stay_within_sane_time() {
        let spec = RouteSpec::new(
            "rolling20",
            42,
            20_000.0,
            Terrain::Preset(TerrainPreset::Rolling),
        );
        let course = generate(&spec).expect("20 km rolling").course().clone();
        let mut raw = Vec::new();
        let mut distance = 0.0;
        while distance < course.length_m() {
            let position = course.position_at(distance);
            raw.push([position[0], position[1] + 0.08, position[2]]);
            distance += 2.0;
        }
        raw.push({
            let position = course.position_at(0.0);
            [position[0], position[1] + 0.08, position[2]]
        });
        let t0 = Instant::now();
        let mut field = Field::new(&raw, 42);
        let field_ms = t0.elapsed().as_secs_f64() * 1000.0;
        let t1 = Instant::now();
        field.use_relief(Theme::builtin().relief.clone(), 42);
        let relief_ms = t1.elapsed().as_secs_f64() * 1000.0;
        let t2 = Instant::now();
        let _ = ground::plan(&field);
        let plan_ms = t2.elapsed().as_secs_f64() * 1000.0;
        eprintln!(
            "20 km Field::new {:.1} ms, use_relief {:.1} ms, plan {:.1} ms",
            field_ms, relief_ms, plan_ms
        );
        assert!(
            field_ms + relief_ms + plan_ms < 60_000.0,
            "20 km build took {:.1} ms total",
            field_ms + relief_ms + plan_ms
        );
        assert_bed(&course);
    }

    #[test]
    fn road_segment_distance_beats_sample_midpoint() {
        let samples = vec![[0.0_f32, 10.0, 0.0], [2.0, 10.0, 0.0], [4.0, 10.0, 0.0]];
        let field = Field::new(&samples, 1);
        let seg = field.road_segment_distance(1.0, 0.0);
        let point = field.road(1.0, 0.0).0;
        assert!(seg < 1.0e-4, "segment distance {seg}");
        assert!(
            (point - 1.0).abs() < 0.05,
            "point distance still ~1 m: {point}"
        );
    }

    #[test]
    fn ground_notch_drops_the_span_centre() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut field = Field::new(&samples, 7);
        field.use_relief(Theme::builtin().relief, 7);
        let centre_x = 0.0_f32;
        let centre_z = 200.0_f32;
        let natural_centre = field.height(centre_x, centre_z);
        let past_along_z = 221.0_f32;
        let natural_past = field.height(centre_x, past_along_z);
        let outside_x = 30.0_f32;
        let natural_outside = field.height(outside_x, centre_z);
        field.set_notches(vec![GroundNotch {
            x: centre_x,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 20.0,
            half_width_m: 10.0,
            floor_y: 30.0,
            side_blend_m: 8.0,
        }]);
        assert!(
            (field.height(centre_x, centre_z) - 30.0).abs() < 0.05,
            "notch floor at centre"
        );
        assert!(
            (field.height(centre_x, past_along_z) - natural_past).abs() < 0.05,
            "past half_length keeps natural height"
        );
        assert!(
            (field.height(outside_x, centre_z) - natural_outside).abs() < 0.05,
            "outside side blend keeps natural height"
        );
        assert!(
            natural_centre > 30.0,
            "test setup: natural centre should sit above the notch floor ({natural_centre:.3})"
        );
    }

    #[test]
    fn banked_roadbed_follows_camber_at_lane_edges() {
        let center_y = 50.0_f32;
        let samples: Vec<[f32; 3]> = (0..=50)
            .map(|step| [0.0_f32, center_y, step as f32 * 4.0])
            .collect();
        let mut field = Field::new(&samples, 11);
        field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let bank = 0.105_f32;
        let sin_b = bank.sin();
        let banks = vec![bank; samples.len()];
        field.set_road_banks(&banks);
        let z = 100.0_f32;
        // Rider right is -X when traveling +Z.
        let right_x = -3.0_f32;
        let left_x = 3.0_f32;
        let bed_right = field.height(right_x, z);
        let bed_left = field.height(left_x, z);
        let road_surface_right = center_y - 3.0 * sin_b;
        let road_surface_left = center_y + 3.0 * sin_b;
        let clearance = relief::ROAD_BED_CLEARANCE_M;
        assert!(
            bed_right <= road_surface_right - (clearance - 0.01),
            "lowered inside bed {bed_right:.4} should sit under road {road_surface_right:.4}"
        );
        assert!(
            (bed_left - (road_surface_left - clearance)).abs() < 0.02,
            "raised outside bed {bed_left:.4} should match {:.4}",
            road_surface_left - clearance
        );
    }

    #[test]
    fn gallery_mound_never_raises_road_or_tunnel_interior() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        let natural_centre = field.height(0.0, centre_z);
        let natural_interior = field.height(4.0, centre_z);
        let natural_left = field.height(-4.0, centre_z);
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: 40.0,
            cliff_side: 0,
            peak_height_m: 15.0,
        }]);
        assert!(
            (field.height(0.0, centre_z) - natural_centre).abs() < 0.05,
            "road centre must not rise"
        );
        assert!(
            (field.height(4.0, centre_z) - natural_interior).abs() < 0.05,
            "tunnel interior right must not rise"
        );
        assert!(
            (field.height(-4.0, centre_z) - natural_left).abs() < 0.05,
            "tunnel interior left must not rise"
        );
        let (_, road_y) = field.road(0.0, centre_z);
        let flank = field.height(22.0, centre_z);
        assert!(
            flank >= road_y + 10.0,
            "rock tunnel flank should rise >= 10 m above road ({flank:.2} vs {road_y:.2})"
        );
    }

    #[test]
    fn gallery_mound_avalanche_open_side_stays_clear() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        // Forward +Z: rider's right is -X; open right colonnade leaves -X clear.
        let open_x = -25.0_f32;
        let cliff_x = 25.0_f32;
        let natural_open = field.height(open_x, centre_z);
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        // Open right colonnade: cliff on rider's left (+X).
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: 40.0,
            cliff_side: -1,
            peak_height_m: 13.5,
        }]);
        assert!(
            (field.height(open_x, centre_z) - natural_open).abs() < 0.05,
            "open valley side must stay natural"
        );
        let (_, road_y) = field.road(cliff_x, centre_z);
        let cliff = field.height(cliff_x, centre_z);
        assert!(
            cliff >= road_y + 10.0,
            "avalanche cliff side should rise >= 10 m above road ({cliff:.2} vs {road_y:.2})"
        );
    }

    #[test]
    fn course_zones_direct_left_right_and_canyon_relief_without_steps() {
        use std::str::FromStr;

        // Open straight road along +X (right vector is +Z, left vector is -Z):
        //   0..600 m:   cut_side = "left"  -> -Z rises, +Z drops
        //   600..1200 m: cut_side = "right" -> +Z rises, -Z drops
        //   1200..1800 m: cut_side = "both" -> both -Z and +Z rise above road
        let doc = r#"{
            "name": "Cut Zone Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1800.0}],
            "grade": [{"type": "hold", "length_m": 1800.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "balcony_left", "start_m": 0.0, "end_m": 600.0, "cut_side": "left"},
                {"id": "balcony_right", "start_m": 600.0, "end_m": 1200.0, "cut_side": "right"},
                {"id": "canyon", "start_m": 1200.0, "end_m": 1800.0, "cut_side": "both"}
            ]
        }"#;
        let course = Course::from_str(doc).expect("cut zone course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        // Calling set_course_zones BEFORE use_relief vs AFTER use_relief must agree.
        let mut before = Field::new(&raw, 7);
        before.set_course_zones(&course);
        before.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut after = Field::new(&raw, 7);
        after.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        after.set_course_zones(&course);

        for x in [300.0_f32, 900.0, 1500.0] {
            for z in [-80.0_f32, 0.0, 80.0] {
                assert!(
                    (before.height(x, z) - after.height(x, z)).abs() < 1.0e-4,
                    "before/after mismatch at ({x}, {z})"
                );
            }
        }

        // CutSide::Left at x = 300: left (-Z) rises, right (+Z) drops.
        let left_bank = after.height(300.0, -70.0);
        let right_bank = after.height(300.0, 70.0);
        assert!(
            left_bank > right_bank + 15.0,
            "CutSide::Left expected left ({left_bank:.2}) > right ({right_bank:.2}) + 15"
        );

        // CutSide::Right at x = 900: right (+Z) rises, left (-Z) drops.
        let left_bank_r = after.height(900.0, -70.0);
        let right_bank_r = after.height(900.0, 70.0);
        assert!(
            right_bank_r > left_bank_r + 15.0,
            "CutSide::Right expected right ({right_bank_r:.2}) > left ({left_bank_r:.2}) + 15"
        );

        // CutSide::Both at x = 1500: both sides rise cleanly above road datum (~ -0.14 m).
        let canyon_left = after.height(1500.0, -70.0);
        let canyon_right = after.height(1500.0, 70.0);
        assert!(
            canyon_left > 5.0 && canyon_right > 5.0,
            "CutSide::Both expected both banks > 5 m, got left {canyon_left:.2}, right {canyon_right:.2}"
        );

        // Reversed course preserves the exact physical world mountain sides.
        let rev = course.reversed();
        let mut rev_field = Field::new(&raw, 7);
        rev_field.set_course_zones(&rev);
        rev_field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        for x in [300.0_f32, 900.0, 1500.0] {
            for z in [-70.0_f32, 70.0] {
                let fwd_h = after.height(x, z);
                let rev_h = rev_field.height(x, z);
                assert!(
                    (fwd_h - rev_h).abs() < 0.25,
                    "reversed physical mismatch at ({x}, {z}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
                );
            }
        }

        // Smoothness (no terrain steps) across the Left->Right (600 m) and Right->Both (1200 m)
        // transitions, plus BANK_TAN slope invariant across all zones.
        for z in [-60.0_f32, 60.0] {
            let mut prev = after.height(50.0, z);
            for step in 51..=1750 {
                let x = step as f32;
                let h = after.height(x, z);
                let jump = (h - prev).abs();
                assert!(
                    jump <= 1.5,
                    "terrain step of {jump:.2} m along transition at ({x}, {z})"
                );
                prev = h;
            }
        }
        for x in [300.0_f32, 600.0, 900.0, 1200.0, 1500.0] {
            let road_y = after.height_exact(x, 0.0);
            for step in 0..=20 {
                let offset = relief::FLAT_M + step as f32 * 3.0;
                let allowance = (offset - relief::FLAT_M) * relief::BANK_TAN + 0.05;
                for sign in [-1.0_f32, 1.0] {
                    let h = after.height_exact(x, sign * offset);
                    assert!(
                        (h - road_y).abs() <= allowance,
                        "BANK_TAN violated at ({x}, {}) delta {:.2} > {allowance:.2}",
                        sign * offset,
                        (h - road_y).abs()
                    );
                }
            }
        }
    }

    #[test]
    fn curved_road_raises_inside_mountain_spur_and_drops_outside_valley() {
        // Right-hand circular loop (radius 180 m, length ~1131 m): inside of bend
        // is toward the circle centre (+right), outside is away from the centre (-right).
        let radius = 180.0_f32;
        let steps = 566_usize;
        let mut raw = Vec::with_capacity(steps + 1);
        for i in 0..=steps {
            let theta = (i as f32 / steps as f32) * std::f32::consts::TAU;
            // Clockwise in (X east, Z north) so travel tangent turns toward +right (inward).
            let x = radius * theta.cos();
            let z = radius * theta.sin();
            raw.push([x, 100.08, z]);
        }
        let mut field = Field::new(&raw, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut inside_sum = 0.0_f32;
        let mut outside_sum = 0.0_f32;
        let probe_n = 24_usize;
        for i in 0..probe_n {
            let theta = (i as f32 / probe_n as f32) * std::f32::consts::TAU;
            let cos_t = theta.cos();
            let sin_t = theta.sin();
            let inside_h = field.height((radius - 60.0) * cos_t, (radius - 60.0) * sin_t);
            let outside_h = field.height((radius + 60.0) * cos_t, (radius + 60.0) * sin_t);
            inside_sum += inside_h;
            outside_sum += outside_h;
        }
        let inside_mean = inside_sum / probe_n as f32;
        let outside_mean = outside_sum / probe_n as f32;
        assert!(
            inside_mean > outside_mean + 14.0,
            "expected inside spur ({inside_mean:.2}) > outside valley ({outside_mean:.2}) + 14 m"
        );

        // Reversed sample order must lift the exact same physical interior spur.
        let mut rev_raw = raw.clone();
        rev_raw.reverse();
        let mut rev_field = Field::new(&rev_raw, 7);
        rev_field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        for i in 0..8 {
            let theta = (i as f32 / 8.0) * std::f32::consts::TAU;
            let ix = (radius - 60.0) * theta.cos();
            let iz = (radius - 60.0) * theta.sin();
            let fwd_h = field.height(ix, iz);
            let rev_h = rev_field.height(ix, iz);
            assert!(
                (fwd_h - rev_h).abs() < 0.25,
                "reversed auto curvature mismatch at ({ix:.1}, {iz:.1}): fwd {fwd_h:.2} vs rev {rev_h:.2}"
            );
        }
    }

    #[test]
    fn explicit_course_zone_overrides_automatic_curvature_bias() {
        use std::str::FromStr;

        // Constant right-hand arc (radius 160 m, turn +90° over ~251 m, plus entry/exit
        // straights). Automatic curvature would lift the RIGHT (inside) side; an explicit
        // CutSide::Left zone over the bend must flip it so LEFT rises higher than RIGHT!
        let doc = r#"{
            "name": "Override Bend",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 250.0},
                {"type": "arc", "radius_m": 160.0, "angle_rad": 1.57079632679},
                {"type": "line", "length_m": 250.0}
            ],
            "grade": [{"type": "hold", "length_m": 751.3274122864, "grade_pct": 0.0}],
            "zones": [
                {"id": "override_left", "start_m": 180.0, "end_m": 580.0, "cut_side": "left"}
            ]
        }"#;
        let course = Course::from_str(doc).expect("override bend course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        let mid_d = 250.0 + 160.0 * std::f64::consts::FRAC_PI_4;
        let mid_p = course.position_at(mid_d);
        let mid_t = course.tangent_at(mid_d);
        let mut rx = -mid_t[2];
        let mut rz = mid_t[0];
        let span = rx.hypot(rz).max(1.0e-4);
        rx /= span;
        rz /= span;

        let left_x = mid_p[0] - rx * 65.0;
        let left_z = mid_p[2] - rz * 65.0;
        let right_x = mid_p[0] + rx * 65.0;
        let right_z = mid_p[2] + rz * 65.0;

        // Without set_course_zones, automatic curvature raises the inside of the arc.
        let mut auto_only = Field::new(&raw, 7);
        auto_only.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let auto_left = auto_only.height(left_x, left_z);
        let auto_right = auto_only.height(right_x, right_z);

        // With set_course_zones, explicit CutSide::Left takes full priority over auto curvature.
        let mut overridden = Field::new(&raw, 7);
        overridden.set_course_zones(&course);
        overridden.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let ov_left = overridden.height(left_x, left_z);
        let ov_right = overridden.height(right_x, right_z);

        assert!(
            ov_left > ov_right + 15.0,
            "explicit CutSide::Left should raise left ({ov_left:.2}) > right ({ov_right:.2}) + 15 m (auto was left {auto_left:.2}, right {auto_right:.2})"
        );
        assert!(
            (ov_left - ov_right) > (auto_left - auto_right) + 10.0,
            "explicit override should decisively shift bias over auto curvature"
        );
    }

    #[test]
    fn penguin_pass_and_generated_mountain_keep_bank_tan_and_no_steps_with_auto_sidehill() {
        let courses = [
            Course::penguin_pass(),
            generate(&RouteSpec::new(
                "mountain",
                11,
                10_000.0,
                Terrain::Preset(TerrainPreset::Mountain),
            ))
            .expect("mountain")
            .course()
            .clone(),
        ];
        for course in &courses {
            let mut raw = Vec::new();
            let mut d = 0.0;
            while d < course.length_m() {
                let pos = course.position_at(d);
                raw.push([pos[0], pos[1] + 0.08, pos[2]]);
                d += 2.0;
            }
            raw.push({
                let pos = course.position_at(0.0);
                [pos[0], pos[1] + 0.08, pos[2]]
            });
            let mut field = Field::new(&raw, 7);
            field.set_course_zones(course);
            field.use_relief_reach(Theme::builtin().relief, 7, 512.0);

            // Check BANK_TAN slope cap along the road.
            let mut d = 0.0;
            while d < course.length_m() {
                let p = course.position_at(d);
                let t = course.tangent_at(d);
                let mut rx = -t[2];
                let mut rz = t[0];
                let span = rx.hypot(rz).max(1.0e-4);
                rx /= span;
                rz /= span;
                for step in 0..=16 {
                    let offset = relief::FLAT_M + step as f32 * 3.0;
                    for sign in [-1.0_f32, 1.0] {
                        let x = p[0] + rx * sign * offset;
                        let z = p[2] + rz * sign * offset;
                        let h = field.height_exact(x, z);
                        let (dist, road_y, _) = field.road_inputs(x, z);
                        let allowance = (dist - relief::FLAT_M).max(0.0) * relief::BANK_TAN + 0.05;
                        assert!(
                            (h - road_y).abs() <= allowance,
                            "{} BANK_TAN violated at d={d:.0} offset={offset:.1}: delta {:.2} > {allowance:.2}",
                            course.name(),
                            (h - road_y).abs()
                        );
                    }
                }
                d += 120.0;
            }

            // Check zero terrain steps along 3 transects through the course.
            let origin = course.position_at(course.length_m() * 0.25);
            for (x0, z0, dx, dz) in [
                (origin[0], origin[2], 1.0_f32, 0.0_f32),
                (origin[0], origin[2], 0.0, 1.0),
                (origin[0] - 300.0, origin[2] - 300.0, 0.7, 0.7),
            ] {
                let mut prev = field.height(x0, z0);
                for step in 1..600 {
                    let x = x0 + dx * step as f32;
                    let z = z0 + dz * step as f32;
                    let h = field.height(x, z);
                    let jump = (h - prev).abs();
                    assert!(
                        jump <= 2.5,
                        "{} step of {jump:.2} m at ({x:.0}, {z:.0})",
                        course.name()
                    );
                    prev = h;
                }
            }
        }
    }
}
