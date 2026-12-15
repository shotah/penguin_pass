//! The ground height the meshes and the scatter share.
//!
//! Near the centreline this is the exact relief formula. Further out it fades
//! to one baked surface. Every detail level calls [`Field::height`], so a
//! vertex cannot sit on a different formula from its neighbour.

use std::f32::consts::PI;

use pp_course::{Course, CourseRiver, CutSide, RiverSample, ZoneEnclosure};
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
/// Full roadbed protection from parallel river carving, metres.
const RIVER_ROAD_PROTECT_M: f32 = 4.5;
/// River carve begins fading in beyond this road distance, metres.
const RIVER_ROAD_CARVE_START_M: f32 = 4.6;
/// Full river carve strength beyond this road distance, metres.
const RIVER_ROAD_CARVE_END_M: f32 = 7.5;
/// Along-track fade length at `VillageLane` zone boundaries, metres.
const VILLAGE_LANE_FADE_M: f64 = 30.0;
/// Inside this road distance the village terrace leaves the carriageway alone, metres.
const VILLAGE_TERRACE_INNER_M: f32 = 4.0;
/// Full town-building shelf flattening out to this road distance, metres.
const VILLAGE_TERRACE_FULL_M: f32 = 24.0;
/// Outside blend back to natural relief ends here, metres.
const VILLAGE_TERRACE_OUTER_M: f32 = 38.0;
/// Pad effect is zero inside this road distance (paved ribbon + margin), metres.
const PAD_ROAD_KEEP_START_M: f32 = 4.2;
/// Pad effect reaches full strength beyond this road distance, metres.
const PAD_ROAD_KEEP_END_M: f32 = 6.2;
/// Muddy bank rise above the water surface at the channel lip, metres.
const RIVER_BANK_LIP_ABOVE_WATER_M: f32 = 0.35;
/// Extra reach beyond `half_width` for the valley water-table basin blend, metres.
const WATER_TABLE_OUTER_BASIN_EXTRA_M: f32 = 44.0;
/// Distance beyond `half_width` where the water-table basin blend begins fading out, metres.
const WATER_TABLE_OUTER_FADE_START_M: f32 = 26.0;
/// Target basin floor depth below `water_table_y` across submerged low-valley flats, metres.
const WATER_TABLE_BASIN_DEPTH_M: f32 = 1.6;
/// Natural terrain height above `water_table_y` up to which full basin carving applies, metres.
const WATER_TABLE_LOW_VALLEY_FULL_M: f32 = 1.4;
/// Natural terrain height above `water_table_y` where basin carving fades to zero, metres.
const WATER_TABLE_LOW_VALLEY_ZERO_M: f32 = 3.0;
/// Road distance inside which the dry shoulder stays protected from outer basin carving, metres.
const WATER_TABLE_ROAD_KEEP_START_M: f32 = 8.0;
/// Road distance where outer basin carving reaches full strength, metres.
const WATER_TABLE_ROAD_KEEP_END_M: f32 = 15.0;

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

    fn terrace_strength_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.samples.is_empty()
            || dist <= VILLAGE_TERRACE_INNER_M
            || dist >= VILLAGE_TERRACE_OUTER_M
        {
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
        let mut sum_strength = 0.0_f32;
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
                    let radial = 1.0 - relief::smoothstep(radial_start, search_r, d);
                    let excess_d2 = (d2 - dist2).max(0.0);
                    let w = (-excess_d2 * inv_two_sigma2).exp() * radial;
                    sum_w += w;
                    sum_strength += w * sample.both;
                }
            }
        }
        if sum_w <= 1.0e-20 {
            return 0.0;
        }
        (sum_strength / sum_w).clamp(0.0, 1.0)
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
    rivers: Vec<CourseRiver>,
    river_bounds: Vec<[f32; 4]>,
    water_table_y: Option<f32>,
    gallery_mounds: Vec<GalleryMound>,
    bias_nx: i32,
    bias_nz: i32,
    cut_bias: Vec<f32>,
    has_explicit_zones: bool,
    terrace_nx: i32,
    terrace_nz: i32,
    village_terrace: Vec<f32>,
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
            rivers: Vec::new(),
            river_bounds: Vec::new(),
            water_table_y: None,
            gallery_mounds: Vec::new(),
            bias_nx: 0,
            bias_nz: 0,
            cut_bias: Vec::new(),
            has_explicit_zones: false,
            terrace_nx: 0,
            terrace_nz: 0,
            village_terrace: Vec::new(),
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
        self.rebuild_village_terrace_grid(course);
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
            if let Some(reach_m) = self.baked_reach_m {
                self.bake_surface(reach_m);
            }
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

    fn clear_village_terrace_grid(&mut self) {
        self.terrace_nx = 0;
        self.terrace_nz = 0;
        self.village_terrace.clear();
    }

    fn rebuild_village_terrace_grid(&mut self, course: &Course) {
        let length = course.length_m();
        if length <= 0.0
            || !course
                .zones()
                .iter()
                .any(|z| z.enclosure == ZoneEnclosure::VillageLane)
        {
            self.clear_village_terrace_grid();
            return;
        }
        let n = ((length / ZONE_STEP_M).ceil() as usize).max(1);
        let step = length / n as f64;
        let mut raw_samples = Vec::new();
        for i in 0..n {
            let d = (i as f64 + 0.5) * step;
            let strength = village_lane_along_strength(course, d);
            if strength <= 1.0e-5 {
                continue;
            }
            let pos = course.position_at(d);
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
                x: pos[0],
                z: pos[2],
                right_x,
                right_z,
                asym: 0.0,
                both: strength,
            });
        }
        if raw_samples.is_empty() {
            self.clear_village_terrace_grid();
            return;
        }
        let zone_grid = ZoneSpatialGrid::build(raw_samples);
        let terrace_nx = ((self.nx - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let terrace_nz = ((self.nz - 1) / BIAS_GRID_STRIDE + 1).max(1);
        let mut grid = vec![0.0_f32; (terrace_nx * terrace_nz) as usize];
        let limit_m = VILLAGE_TERRACE_OUTER_M + BIAS_CELL_M;
        for bz in 0..terrace_nz {
            let gz = (bz * BIAS_GRID_STRIDE).min(self.nz - 1);
            let z = self.origin_z + gz as f32 * self.cell;
            let dist_row = (gz * self.nx) as usize;
            let terrace_row = (bz * terrace_nx) as usize;
            for bx in 0..terrace_nx {
                let gx = (bx * BIAS_GRID_STRIDE).min(self.nx - 1);
                let grid_dist = self.dist[dist_row + gx as usize];
                if grid_dist >= limit_m {
                    continue;
                }
                let x = self.origin_x + gx as f32 * self.cell;
                let query_dist = grid_dist.max(VILLAGE_TERRACE_INNER_M + 0.1);
                grid[terrace_row + bx as usize] = zone_grid.terrace_strength_at(x, z, query_dist);
            }
        }
        self.terrace_nx = terrace_nx;
        self.terrace_nz = terrace_nz;
        self.village_terrace = grid;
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
    /// pad strength Hermite-fades from zero within 4.2 m of the centreline to
    /// full beyond 6.2 m so snug town plazas can sit on level ground.
    pub fn set_pads(&mut self, pads: Vec<(f32, f32, f32, f32)>) {
        self.pads = pads;
    }

    /// Bridge and crossing cuts under the span. Applied after landmark pads.
    pub fn set_notches(&mut self, notches: Vec<GroundNotch>) {
        self.notches = notches;
    }

    /// Authored river centerlines for terrain carving.
    pub fn set_rivers(&mut self, rivers: Vec<CourseRiver>) {
        self.rivers = rivers;
        self.rebuild_river_bounds();
    }

    fn rebuild_river_bounds(&mut self) {
        let has_water_table = self.water_table_y.is_some();
        self.river_bounds = self
            .rivers
            .iter()
            .map(|river| {
                let half_w = river.width_m * 0.5;
                let bank_reach = half_w + (half_w * 0.85).clamp(4.0, 12.0);
                let reach = if has_water_table {
                    bank_reach.max(half_w + WATER_TABLE_OUTER_BASIN_EXTRA_M)
                } else {
                    bank_reach
                };
                let pad = reach + 1.0;
                let mut min_x = f32::INFINITY;
                let mut max_x = f32::NEG_INFINITY;
                let mut min_z = f32::INFINITY;
                let mut max_z = f32::NEG_INFINITY;
                for pt in &river.points {
                    min_x = min_x.min(pt.x);
                    max_x = max_x.max(pt.x);
                    min_z = min_z.min(pt.z);
                    max_z = max_z.max(pt.z);
                }
                [min_x - pad, max_x + pad, min_z - pad, max_z + pad]
            })
            .collect();
    }

    /// River paths currently driving [`Self::height`] carving.
    #[must_use]
    pub fn rivers(&self) -> &[CourseRiver] {
        &self.rivers
    }

    /// Set an optional constant valley water-table elevation, in metres.
    ///
    /// When `Some(wy)`, river carving is strictly down-carve only (`height.min(target)`):
    /// terrain is never pushed upward into an artificial levee or berm, so both
    /// carved riverbeds and naturally low valley basins fill cleanly at `wy`.
    pub fn set_water_table_y(&mut self, water_table_y: Option<f32>) {
        self.water_table_y = water_table_y.filter(|y| y.is_finite());
        self.rebuild_river_bounds();
    }

    /// Constant valley water-table elevation, when configured.
    #[must_use]
    pub fn water_table_y(&self) -> Option<f32> {
        self.water_table_y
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
        self.with_rivers(x, z, self.relief_height(x, z))
    }

    fn relief_height(&self, x: f32, z: f32) -> f32 {
        let (dist, road_y, field_y) = self.road_inputs(x, z);
        let cut_bias = self.cut_bias_at(x, z, dist);
        let height = relief::compose_directed(
            x,
            z,
            dist,
            road_y,
            field_y,
            &self.relief,
            self.relief_seed,
            cut_bias,
        );
        self.with_village_terrace(x, z, dist, road_y, height)
    }

    fn with_village_terrace(&self, x: f32, z: f32, dist: f32, road_y: f32, height: f32) -> f32 {
        let along = self.village_terrace_at(x, z, dist);
        if along <= 0.0 {
            return height;
        }
        let lateral = village_terrace_lateral_blend(dist);
        if lateral <= 0.0 {
            return height;
        }
        let blend = along * lateral;
        height * (1.0 - blend) + road_y * blend
    }

    fn village_terrace_at(&self, x: f32, z: f32, dist: f32) -> f32 {
        if self.village_terrace.is_empty()
            || dist <= VILLAGE_TERRACE_INNER_M
            || dist >= VILLAGE_TERRACE_OUTER_M
        {
            return 0.0;
        }
        let fx = (x - self.origin_x) / BIAS_CELL_M;
        let fz = (z - self.origin_z) / BIAS_CELL_M;
        let x0 = fx.floor() as i32;
        let z0 = fz.floor() as i32;
        if x0 < 0 || z0 < 0 || x0 + 1 >= self.terrace_nx || z0 + 1 >= self.terrace_nz {
            return 0.0;
        }
        let tx = fx - x0 as f32;
        let tz = fz - z0 as f32;
        let nx = self.terrace_nx as usize;
        let row0 = z0 as usize * nx + x0 as usize;
        let row1 = row0 + nx;
        let a = self.village_terrace[row0]
            + (self.village_terrace[row0 + 1] - self.village_terrace[row0]) * tx;
        let b = self.village_terrace[row1]
            + (self.village_terrace[row1 + 1] - self.village_terrace[row1]) * tx;
        (a + (b - a) * tz).clamp(0.0, 1.0)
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
            let (dist, _, _) = self.road_inputs(x, z);
            let exact = self.relief_height(x, z);
            let fade = relief::smoothstep(EXACT_NEAR_M, EXACT_FAR_M, dist);
            if fade <= 0.0 {
                exact
            } else {
                exact + (self.sample_surface(x, z) - exact) * fade
            }
        };
        let carved = self.with_rivers(x, z, self.with_pads(x, z, base));
        self.with_gallery_mounds(x, z, self.with_notches(x, z, carved))
    }

    /// Signed distance to the nearest river water edge. Negative inside the water surface,
    /// positive outside, and `None` when no rivers are configured.
    #[must_use]
    pub fn river_edge_distance_m(&self, x: f32, z: f32) -> Option<f32> {
        self.closest_river_query(x, z)
            .map(|(sample, river)| sample.lateral_distance_m - river.width_m * 0.5)
    }

    /// Horizontal distance from the water edge (zero on the lip). Alias of [`Self::river_edge_distance_m`].
    #[must_use]
    pub fn river_distance_m(&self, x: f32, z: f32) -> Option<f32> {
        self.river_edge_distance_m(x, z)
    }

    /// Whether `(x, z)` sits inside the river water plus `margin_m` outside the banks.
    #[must_use]
    pub fn is_in_river(&self, x: f32, z: f32, margin_m: f32) -> bool {
        self.river_edge_distance_m(x, z)
            .is_some_and(|edge| edge <= margin_m)
    }

    fn closest_river_query(&self, x: f32, z: f32) -> Option<(RiverSample, &CourseRiver)> {
        let mut best: Option<(RiverSample, usize)> = None;
        for (index, river) in self.rivers.iter().enumerate() {
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            if best.is_none_or(|(b, _)| sample.lateral_distance_m < b.lateral_distance_m) {
                best = Some((sample, index));
            }
        }
        best.map(|(sample, index)| (sample, &self.rivers[index]))
    }

    fn with_rivers(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.rivers.is_empty() {
            return height;
        }
        let down_carve_only = self.water_table_y.is_some();
        let mut carved: Option<f32> = None;
        let mut cached_road_dist: Option<f32> = None;
        for (index, river) in self.rivers.iter().enumerate() {
            if let Some(&[min_x, max_x, min_z, max_z]) = self.river_bounds.get(index)
                && (x < min_x || x > max_x || z < min_z || z > max_z)
            {
                continue;
            }
            let Some(sample) = river.closest_sample(x, z) else {
                continue;
            };
            let half_width = river.width_m * 0.5;
            let bank_blend_m = (half_width * 0.85).clamp(4.0, 12.0);
            let outer_basin_m = half_width + WATER_TABLE_OUTER_BASIN_EXTRA_M;
            let reach_m = if down_carve_only {
                outer_basin_m.max(half_width + bank_blend_m)
            } else {
                half_width + bank_blend_m
            };
            if sample.lateral_distance_m > reach_m {
                continue;
            }
            let target = if let Some(wy) = self.water_table_y {
                // Down-carve only: never lift natural valley ground into a raised
                // aqueduct berm above natural relief, and smoothly submerge low
                // valley strips between the river channel and the natural lake.
                let bed_y = wy - river.depth_m;
                let lip_y = (wy + RIVER_BANK_LIP_ABOVE_WATER_M).min(height);
                let raw = if sample.lateral_distance_m <= half_width {
                    if half_width <= 1.0e-3 {
                        bed_y
                    } else {
                        let t = (sample.lateral_distance_m / half_width).clamp(0.0, 1.0);
                        let bowl = t * t * (3.0 - 2.0 * t);
                        bed_y + (lip_y - bed_y) * bowl
                    }
                } else if sample.lateral_distance_m < half_width + bank_blend_m {
                    let bank_t = relief::smoothstep(
                        half_width,
                        half_width + bank_blend_m,
                        sample.lateral_distance_m,
                    );
                    lip_y * (1.0 - bank_t) + height * bank_t
                } else {
                    height
                };
                let basin_y = wy - WATER_TABLE_BASIN_DEPTH_M;
                let low_valley = 1.0
                    - relief::smoothstep(
                        wy + WATER_TABLE_LOW_VALLEY_FULL_M,
                        wy + WATER_TABLE_LOW_VALLEY_ZERO_M,
                        height,
                    );
                let road_dist =
                    *cached_road_dist.get_or_insert_with(|| self.road_segment_distance(x, z));
                let away_from_road = relief::smoothstep(
                    WATER_TABLE_ROAD_KEEP_START_M,
                    WATER_TABLE_ROAD_KEEP_END_M,
                    road_dist,
                );
                let outer_fade = 1.0
                    - relief::smoothstep(
                        half_width + WATER_TABLE_OUTER_FADE_START_M,
                        outer_basin_m,
                        sample.lateral_distance_m,
                    );
                let basin_w = low_valley * away_from_road * outer_fade;
                let basin_raw = if basin_w > 0.0 && raw > basin_y {
                    raw + (basin_y - raw) * basin_w
                } else {
                    raw
                };
                height.min(basin_raw)
            } else if sample.lateral_distance_m <= half_width {
                river_channel_height(
                    sample.lateral_distance_m,
                    half_width,
                    sample.water_y,
                    river.depth_m,
                )
            } else {
                let lip_y =
                    river_channel_height(half_width, half_width, sample.water_y, river.depth_m);
                let bank_t = relief::smoothstep(
                    half_width,
                    half_width + bank_blend_m,
                    sample.lateral_distance_m,
                );
                lip_y * (1.0 - bank_t) + height * bank_t
            };
            carved = Some(match carved {
                Some(prev) => prev.min(target),
                None => target,
            });
        }
        let Some(carved) = carved else {
            return height;
        };
        let carved = if down_carve_only {
            height.min(carved)
        } else {
            carved
        };
        let road_dist = cached_road_dist.unwrap_or_else(|| self.road_segment_distance(x, z));
        let carve_weight = river_carve_weight(road_dist, self.in_bridge_notch_span(x, z));
        height + (carved - height) * carve_weight
    }

    fn in_bridge_notch_span(&self, x: f32, z: f32) -> bool {
        self.notches.iter().any(|notch| {
            let along = (x - notch.x) * notch.dir_x + (z - notch.z) * notch.dir_z;
            along.abs() <= notch.half_length_m
        })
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

    /// Fast chunk-level AABB test for whether any `RockTunnel` portal doorway
    /// can intersect `[min_x, max_x] × [min_z, max_z]`.
    #[must_use]
    pub fn box_intersects_tunnel_portal_hole(
        &self,
        min_x: f32,
        max_x: f32,
        min_z: f32,
        max_z: f32,
    ) -> bool {
        for mound in &self.gallery_mounds {
            if mound.cliff_side != 0 {
                continue;
            }
            let r = mound.half_length_m + 12.0;
            if mound.x + r >= min_x
                && mound.x - r <= max_x
                && mound.z + r >= min_z
                && mound.z - r <= max_z
            {
                return true;
            }
        }
        false
    }

    fn in_tunnel_portal_box(
        &self,
        x: f32,
        z: f32,
        inner_m: f32,
        outer_m: f32,
        half_width_m: f32,
    ) -> bool {
        for mound in &self.gallery_mounds {
            if mound.cliff_side != 0 {
                continue;
            }
            let along = (x - mound.x) * mound.dir_x + (z - mound.z) * mound.dir_z;
            let abs_along = along.abs();
            let hole_inner = (mound.half_length_m - inner_m).max(0.0);
            let hole_outer = mound.half_length_m + outer_m;
            if abs_along < hole_inner || abs_along > hole_outer {
                continue;
            }
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            if across.abs() <= half_width_m {
                return true;
            }
        }
        false
    }

    /// Returns `true` strictly inside the entrance and exit doorway openings of
    /// any `RockTunnel` (`cliff_side == 0`) mound so terrain chunk meshing cuts
    /// cleanly through the rising earth curtain without exposing sky past the
    /// `±8.2 m` stone wing-walls or above the `+8.80 m` stone portal cornice.
    #[must_use]
    pub fn in_tunnel_portal_hole(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(x, z, 2.2, 3.2, 4.15)
    }

    /// Returns `true` in a compact ring around the entrance and exit doorways
    /// of any `RockTunnel` (`cliff_side == 0`) mound so chunk meshing can
    /// subdivide only those portal quads into `1 m` sub-quads for a razor-clean
    /// `±4.15 m` doorway cutout at any tunnel angle.
    #[must_use]
    pub fn in_tunnel_portal_subdivide_zone(&self, x: f32, z: f32) -> bool {
        self.in_tunnel_portal_box(x, z, 6.0, 6.0, 6.5)
    }

    fn with_gallery_mounds(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.gallery_mounds.is_empty() {
            return height;
        }
        let mut out = height;
        for mound in &self.gallery_mounds {
            let along = (x - mound.x) * mound.dir_x + (z - mound.z) * mound.dir_z;
            let abs_along = along.abs();
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            let rise_m = if mound.cliff_side == 0 {
                let d = across.abs();
                if d >= 46.0 || abs_along > mound.half_length_m + 12.0 {
                    continue;
                }
                let env_across = if d <= 14.0 {
                    1.0
                } else {
                    1.0 - relief::smoothstep(14.0, 46.0, d)
                };
                // Centerline roof over the tunnel barrel: sits at +8.15 m right behind
                // the stone headwall (half_length_m - 2.2 m) — +1.0 m above the +7.15 m
                // outer barrel vault and -0.65 m below the +8.80 m stone parapet cornice —
                // then climbs smoothly inward to full peak_height_m by half_length_m - 14.0 m,
                // while clearing down to road level by half_length_m + 3.0 m.
                let peak = mound.peak_height_m;
                let portal_roof_m = 8.15_f32.min(peak);
                let peak_start = (mound.half_length_m - 14.0).max(0.0);
                let portal_back = (mound.half_length_m - 2.2).max(0.0);
                let road_clear = mound.half_length_m + 3.0;
                let roof_m = if abs_along <= peak_start {
                    peak
                } else if abs_along <= portal_back {
                    let t = relief::smoothstep(peak_start, portal_back, abs_along);
                    peak + (portal_roof_m - peak) * t
                } else if abs_along < road_clear {
                    let t = relief::smoothstep(portal_back, road_clear, abs_along);
                    portal_roof_m * (1.0 - t)
                } else {
                    0.0
                };
                // Mountain flanks outside the doorway rise smoothly over
                // half_length_m + 12.0 -> half_length_m - 6.0 into and behind the
                // ±8.2 m stepped stone wing-walls while keeping the open approach road
                // (|across| <= 4.5, abs_along >= half_length_m + 3.0) clear at road level.
                let flank_peak = (mound.half_length_m - 6.0).max(0.0);
                let flank_end = mound.half_length_m + 12.0;
                let flank_env = if abs_along <= flank_peak {
                    1.0
                } else {
                    1.0 - relief::smoothstep(flank_peak, flank_end, abs_along)
                };
                let flank_m = peak * flank_env;
                let flank_blend = relief::smoothstep(4.5, 8.2, d);
                (roof_m * (1.0 - flank_blend) + flank_m * flank_blend) * env_across
            } else {
                let taper_end = mound.half_length_m + 22.0;
                if abs_along > taper_end {
                    continue;
                }
                let env_along = if abs_along <= mound.half_length_m {
                    1.0
                } else {
                    1.0 - relief::smoothstep(mound.half_length_m, taper_end, abs_along)
                };
                let d = across * (mound.cliff_side as f32);
                let env_across = if d <= 7.2 {
                    0.0
                } else {
                    let rise = relief::smoothstep(7.2, 13.5, d);
                    let outer = 1.0 - relief::smoothstep(20.0, 54.0, d);
                    rise * outer
                };
                mound.peak_height_m * env_along * env_across
            };
            if rise_m <= 0.0 {
                continue;
            }
            let road_y_here = mound.base_y + along * mound.slope_y;
            let target_y = road_y_here + rise_m;
            out = out.max(target_y);
        }
        out
    }

    fn with_pads(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.pads.is_empty() {
            return height;
        }
        let mut padded = height;
        let mut hit = false;
        for &(px, pz, radius, flat) in &self.pads {
            let dx = x - px;
            let dz = z - pz;
            if dx * dx + dz * dz >= radius * radius {
                continue;
            }
            let distance = dx.hypot(dz);
            let edge = relief::smoothstep(radius * 0.45, radius, distance);
            padded = flat * (1.0 - edge) + height * edge;
            hit = true;
        }
        if !hit {
            return height;
        }
        let road_keep = relief::smoothstep(
            PAD_ROAD_KEEP_START_M,
            PAD_ROAD_KEEP_END_M,
            self.road_segment_distance(x, z),
        );
        if road_keep <= 0.0 {
            return height;
        }
        height + (padded - height) * road_keep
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

fn village_lane_along_strength(course: &Course, distance_m: f64) -> f32 {
    let mut strength = 0.0_f32;
    for zone in course.zones() {
        if zone.enclosure != ZoneEnclosure::VillageLane {
            continue;
        }
        if distance_m < zone.start_m || distance_m > zone.end_m {
            continue;
        }
        let fade = VILLAGE_LANE_FADE_M as f32;
        let start = relief::smoothstep(
            zone.start_m as f32,
            zone.start_m as f32 + fade,
            distance_m as f32,
        );
        let end = 1.0
            - relief::smoothstep(
                zone.end_m as f32 - fade,
                zone.end_m as f32,
                distance_m as f32,
            );
        strength = strength.max(start * end);
    }
    strength
}

fn village_terrace_lateral_blend(road_dist: f32) -> f32 {
    if road_dist <= VILLAGE_TERRACE_INNER_M || road_dist >= VILLAGE_TERRACE_OUTER_M {
        return 0.0;
    }
    if road_dist <= VILLAGE_TERRACE_FULL_M {
        return 1.0;
    }
    1.0 - relief::smoothstep(VILLAGE_TERRACE_FULL_M, VILLAGE_TERRACE_OUTER_M, road_dist)
}

fn river_carve_weight(road_dist: f32, in_bridge_span: bool) -> f32 {
    if in_bridge_span {
        return 1.0;
    }
    if road_dist <= RIVER_ROAD_PROTECT_M {
        0.0
    } else if road_dist >= RIVER_ROAD_CARVE_END_M {
        1.0
    } else {
        relief::smoothstep(RIVER_ROAD_CARVE_START_M, RIVER_ROAD_CARVE_END_M, road_dist)
    }
}

/// Curved U-trough elevation inside the water channel (0 at centreline, `half_width` at lip).
fn river_channel_height(lateral: f32, half_width: f32, water_y: f32, depth_m: f32) -> f32 {
    let bed_y = water_y - depth_m;
    if half_width <= 1.0e-3 {
        return bed_y;
    }
    let t = (lateral / half_width).clamp(0.0, 1.0);
    let bowl = t * t * (3.0 - 2.0 * t);
    let lip_y = water_y + RIVER_BANK_LIP_ABOVE_WATER_M;
    bed_y + (lip_y - bed_y) * bowl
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
    use pp_course::{Course, CourseRiver, RiverPoint};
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
    fn rock_tunnel_mound_arches_real_mountain_over_tunnel_with_portal_holes() {
        let samples: Vec<[f32; 3]> = (-100..=500)
            .step_by(4)
            .map(|z| [0.0_f32, 50.0, z as f32])
            .collect();
        let mut field = Field::new(&samples, 7);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        let centre_z = 200.0_f32;
        let half_len = 40.0_f32;
        let peak_h = 13.5_f32;
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        let natural_approach = field.height(0.0, centre_z + half_len + 10.0);
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: 0,
            peak_height_m: peak_h,
        }]);
        let (_, road_y) = field.road(0.0, centre_z);
        // Center of tunnel (along = 0) has real mountain roof >= road_y + 12 m.
        for across in [-12.0_f32, -4.0, 0.0, 4.0, 12.0] {
            let roof_h = field.height(across, centre_z);
            assert!(
                roof_h >= road_y + 12.0,
                "rock tunnel roof at across={across} should rise >= 12 m above road ({roof_h:.2} vs {road_y:.2})"
            );
        }
        // Right behind the portal headwall (abs_along = half_length_m - 2.5, across = 0):
        // clears the +7.15 m outer vault AND tucks under the +8.80 m stone parapet cornice.
        for portal_z in [centre_z - half_len + 2.5, centre_z + half_len - 2.5] {
            let portal_roof_h = field.height(0.0, portal_z);
            assert!(
                (road_y + 7.4..=road_y + 8.7).contains(&portal_roof_h),
                "roof behind portal at z={portal_z} should sit in [road_y+7.4, road_y+8.7] ({portal_roof_h:.2} vs road_y {road_y:.2})"
            );
        }
        // Flank behind the stepped wing-wall (abs_along = half_length_m - 1.0, across = 6.0):
        // never deleted and rises solidly behind the ±8.2 m wing-walls.
        let flank_z = centre_z + half_len - 1.0;
        assert!(
            !field.in_tunnel_portal_hole(6.0, flank_z),
            "flank behind wing-wall must not be deleted by portal hole"
        );
        let flank_h = field.height(6.0, flank_z);
        assert!(
            flank_h > road_y + 4.0,
            "flank behind wing-wall should rise > 4 m above road ({flank_h:.2} vs {road_y:.2})"
        );
        // Center of doorway (abs_along = half_length_m, across = 0.0):
        // inside both portal hole and portal subdivide zone.
        for doorway_z in [centre_z - half_len, centre_z + half_len] {
            assert!(field.in_tunnel_portal_hole(0.0, doorway_z));
            assert!(field.in_tunnel_portal_subdivide_zone(0.0, doorway_z));
        }
        assert!(
            !field.in_tunnel_portal_hole(0.0, centre_z),
            "tunnel center must keep solid mountain roof"
        );
        assert!(
            !field.in_tunnel_portal_subdivide_zone(0.0, centre_z),
            "tunnel center should not trigger portal subdivision"
        );
        assert!(
            !field.in_tunnel_portal_hole(4.25, centre_z + half_len),
            "flanks at |across| >= 4.25 m must never be deleted"
        );
        // Approach road well outside portal (abs_along = half_length_m + 10.0, across = 0.0):
        // outside portal hole and stays clear at road level.
        let approach_z = centre_z + half_len + 10.0;
        assert!(
            !field.in_tunnel_portal_hole(0.0, approach_z),
            "approach road past portal must not be inside portal hole"
        );
        let approach_h = field.height(0.0, approach_z);
        assert!(
            (approach_h - natural_approach).abs() < 0.05,
            "open approach road should stay at road level ({approach_h:.2} vs {natural_approach:.2})"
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

    fn river_field(rivers: Vec<CourseRiver>) -> Field {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(Theme::builtin().relief, 9, 640.0);
        field.set_rivers(rivers);
        field
    }

    #[test]
    fn river_channel_carves_u_trough_and_blends_to_terrain() {
        let river = CourseRiver {
            id: "test".to_owned(),
            width_m: 24.0,
            depth_m: 4.0,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: 62.0,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: 62.0,
                },
            ],
        };
        let field = river_field(vec![river.clone()]);
        let mut without = Field::new(&[[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]], 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);
        let natural = without.height_exact(180.0, 0.0);
        assert!(
            natural > 62.0 - 4.0 + 0.5,
            "natural meadow should sit above the river bed ({natural:.2})"
        );
        let center = field.height_exact(180.0, 0.0);
        assert!(
            (center - (62.0 - 4.0)).abs() < 0.08,
            "river centre should reach bed_y, got {center:.3}"
        );
        let off_channel_x = 205.0;
        let far_bank = field.height_exact(off_channel_x, 0.0);
        assert!(
            (far_bank - without.height_exact(off_channel_x, 0.0)).abs() < 0.15,
            "outside bank blend should match natural ({far_bank:.2})"
        );
        let mut prev = field.height_exact(off_channel_x, -40.0);
        for step in (-39..=40).step_by(1) {
            let h = field.height_exact(off_channel_x, step as f32);
            assert!(
                (h - prev).abs() < 0.35,
                "river transect step {}: jump {:.3}",
                step,
                (h - prev).abs()
            );
            prev = h;
        }
        assert_eq!(field.rivers().len(), 1);
        assert_eq!(field.rivers()[0].id, river.id);
    }

    #[test]
    fn parallel_river_protects_roadbed_but_bridge_notch_allows_depth() {
        let samples = vec![[0.0_f32, 55.0, -100.0], [0.0, 55.0, 500.0]];
        let river = CourseRiver {
            id: "mill".to_owned(),
            width_m: 28.0,
            depth_m: 5.0,
            points: vec![
                RiverPoint {
                    x: -120.0,
                    z: 200.0,
                    water_y: 50.0,
                },
                RiverPoint {
                    x: 120.0,
                    z: 200.0,
                    water_y: 50.0,
                },
            ],
        };
        let mut field = Field::new(&samples, 3);
        field.use_relief_reach(Theme::builtin().relief, 3, 512.0);
        field.set_rivers(vec![river]);
        let bed_y = 50.0 - 5.0;
        let natural_beside_road = field.height_exact(4.2, 200.0);
        let channel_mid = field.height_exact(-12.0, 200.0);
        assert!(
            channel_mid <= bed_y + 0.12,
            "open channel should reach bed ({channel_mid:.3})"
        );
        let protected = field.height_exact(3.5, 200.0);
        assert!(
            (protected - natural_beside_road).abs() < 0.08,
            "road shoulder must stay natural ({protected:.3} vs {natural_beside_road:.3})"
        );
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: 200.0,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 26.0,
            half_width_m: 12.0,
            floor_y: bed_y,
            side_blend_m: 6.0,
        }]);
        let under_bridge = field.height(0.0, 200.0);
        assert!(
            under_bridge <= bed_y + 0.08,
            "bridge notch span should allow river bed ({under_bridge:.3})"
        );
        assert!(
            (field.height_exact(3.5, 230.0) - field.height_exact(4.2, 230.0)).abs() < 0.1,
            "past the notch span, road protection should return"
        );
    }

    #[test]
    fn snug_landmark_pad_levels_at_9m_without_touching_roadbed() {
        let mut samples = Vec::new();
        let mut z = -100.0_f32;
        while z <= 500.0 {
            samples.push([0.0, 70.0, z]);
            z += 25.0;
        }
        let mut baseline = Field::new(&samples, 5);
        baseline.use_relief_reach(Theme::builtin().relief, 5, 512.0);
        let mut padded = Field::new(&samples, 5);
        padded.use_relief_reach(Theme::builtin().relief, 5, 512.0);
        let z = 200.0_f32;
        let (_, road_y) = padded.road(9.0, z);
        padded.set_pads(vec![(9.0, z, 18.0, road_y)]);
        for step in 0..=8 {
            let x = step as f32 * 0.5;
            if x <= 4.0 {
                assert!(
                    (baseline.height(x, z) - padded.height(x, z)).abs() < 0.02,
                    "road corridor at x={x:.1} drifted {:.3}",
                    (padded.height(x, z) - baseline.height(x, z)).abs()
                );
            }
        }
        let at_pad = padded.height(9.0, z);
        assert!(
            (at_pad - road_y).abs() < 0.15,
            "pad centre should level to target ({at_pad:.3} vs {road_y:.3})"
        );
    }

    #[test]
    fn village_lane_terrace_levels_building_shelf_and_keeps_river_carve() {
        use std::str::FromStr;

        let course = Course::from_str(
            r#"{
            "name": "Village Terrace",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 500.0}],
            "grade": [{"type": "hold", "length_m": 500.0, "grade_pct": 0.0}],
            "zones": [
                {
                    "id": "town",
                    "start_m": 100.0,
                    "end_m": 400.0,
                    "enclosure": "village-lane",
                    "cut_side": "left"
                }
            ]
        }"#,
        )
        .expect("village terrace course");
        let cut_only = Course::from_str(
            r#"{
            "name": "Hillside Shelf",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 500.0}],
            "grade": [{"type": "hold", "length_m": 500.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "town", "start_m": 100.0, "end_m": 400.0, "cut_side": "left"}
            ]
        }"#,
        )
        .expect("hillside shelf course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let river = CourseRiver {
            id: "town_creek".to_owned(),
            width_m: 28.0,
            depth_m: 5.0,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: -2.0,
                },
                RiverPoint {
                    x: 220.0,
                    z: 120.0,
                    water_y: -2.0,
                },
            ],
        };
        let bed_y = -2.0 - 5.0;

        let mut town = Field::new(&raw, 4);
        town.set_course_zones(&course);
        town.use_relief_reach(Theme::builtin().relief, 4, 512.0);
        town.set_rivers(vec![river]);

        let mut hills = Field::new(&raw, 4);
        hills.set_course_zones(&cut_only);
        hills.use_relief_reach(Theme::builtin().relief, 4, 512.0);

        let along_m = 300.0_f64;
        let tangent = course.tangent_at(along_m);
        let mut right_x = -tangent[2];
        let mut right_z = tangent[0];
        let span = right_x.hypot(right_z).max(1.0e-4);
        right_x /= span;
        right_z /= span;
        let pos = course.position_at(along_m);
        let lot_offset_m = 15.0_f32;
        let lot_x = pos[0] + right_x * lot_offset_m;
        let lot_z = pos[2] + right_z * lot_offset_m;
        let (_, road_y) = town.road(lot_x, lot_z);
        let hillside_lot = hills.height_exact(lot_x, lot_z);
        let terraced_lot = town.height_exact(lot_x, lot_z);
        assert!(
            (terraced_lot - road_y).abs() < 0.2,
            "VillageLane terrace should level lot near road ({terraced_lot:.2} vs {road_y:.2})"
        );
        assert!(
            (terraced_lot - road_y).abs() + 0.05 < (hillside_lot - road_y).abs(),
            "terrace should pull shelf closer to road than cut bias alone (hillside {hillside_lot:.2}, terraced {terraced_lot:.2}, road {road_y:.2})"
        );
        let channel = town.height_exact(198.0, -12.0);
        assert!(
            channel <= bed_y + 0.15,
            "river beside town must stay fully carved ({channel:.3} vs bed {bed_y:.2})"
        );
    }

    #[test]
    fn river_raises_low_valley_bank_lip_above_water_with_no_floating_edges() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut without = Field::new(&samples, 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Place a river whose water surface sits well ABOVE the natural terrain at x = 180, z = 0
        // so we prove banks never drop under the water ribbon and leave floating water edges.
        let natural_at_lip = without.height_exact(192.0, 0.0);
        let water_y = natural_at_lip + 6.0;
        let depth_m = 3.5;
        let river = CourseRiver {
            id: "elevated_flume".to_owned(),
            width_m: 24.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y,
                },
            ],
        };
        let field = river_field(vec![river]);

        assert!(
            natural_at_lip < water_y - 1.0,
            "test setup: natural terrain ({natural_at_lip:.2}) must sit below water_y ({water_y:.2})"
        );
        let center_y = field.height_exact(180.0, 0.0);
        assert!(
            (center_y - (water_y - depth_m)).abs() < 0.05,
            "channel centre should sit at water_y - depth_m ({:.2}), got {center_y:.3}",
            water_y - depth_m
        );
        let expected_lip_y = water_y + RIVER_BANK_LIP_ABOVE_WATER_M;
        let lip_right = field.height_exact(192.0, 0.0);
        let lip_left = field.height_exact(168.0, 0.0);
        assert!(
            (lip_right - expected_lip_y).abs() < 0.05,
            "right bank lip must rise to water_y + lip ({expected_lip_y:.2}), got {lip_right:.3}"
        );
        assert!(
            (lip_left - expected_lip_y).abs() < 0.05,
            "left bank lip must rise to water_y + lip ({expected_lip_y:.2}), got {lip_left:.3}"
        );
        // Outside the bank blend, terrain returns cleanly to natural relief.
        let far_x = 205.0;
        assert!(
            (field.height_exact(far_x, 0.0) - without.height_exact(far_x, 0.0)).abs() < 0.05,
            "terrain past bank blend should return to natural height"
        );
        // Mid-blend sits strictly between natural terrain and lip_y.
        let mid_x = 197.0;
        let mid_y = field.height_exact(mid_x, 0.0);
        let mid_nat = without.height_exact(mid_x, 0.0);
        assert!(
            mid_y > mid_nat && mid_y < expected_lip_y,
            "bank transition at x={mid_x} should smoothly blend ({mid_nat:.2} < {mid_y:.2} < {expected_lip_y:.2})"
        );
    }

    #[test]
    fn river_proximity_queries_match_geometry() {
        let river = CourseRiver {
            id: "q".to_owned(),
            width_m: 20.0,
            depth_m: 3.0,
            points: vec![
                RiverPoint {
                    x: 300.0,
                    z: -50.0,
                    water_y: 40.0,
                },
                RiverPoint {
                    x: 300.0,
                    z: 50.0,
                    water_y: 40.0,
                },
            ],
        };
        let field = river_field(vec![river]);
        let centre = field.river_edge_distance_m(300.0, 0.0).expect("river");
        let on_lip = field.river_edge_distance_m(310.0, 0.0).expect("river");
        let outside = field.river_edge_distance_m(325.0, 0.0).expect("river");
        assert!(centre < -5.0, "inside water {centre:.3}");
        assert!(on_lip.abs() < 0.05, "on lip {on_lip:.3}");
        assert!((outside - 15.0).abs() < 0.05, "outside {outside:.3}");
        assert!(field.is_in_river(300.0, 0.0, 0.0));
        assert!(field.is_in_river(309.0, 0.0, 1.0));
        assert!(!field.is_in_river(325.0, 0.0, 0.0));
        assert_eq!(field.river_distance_m(300.0, 0.0), Some(centre));
    }

    #[test]
    fn water_table_y_down_carves_river_without_raising_low_valley_or_touching_roadbed() {
        let samples: Vec<[f32; 3]> = (-50..=150)
            .map(|step| [0.0_f32, 4.0, step as f32 * 4.0])
            .collect();
        let mut baseline = Field::new(&samples, 9);
        baseline.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Pick a water table that sits above a natural valley depression at (140, 0)
        // while staying below the roadbed, proving down-carve-only never lifts berms.
        let natural_valley = baseline.height(140.0, 0.0);
        let natural_channel = baseline.height(80.0, 0.0);
        let water_y = natural_valley.min(natural_channel) + 1.5;
        let depth_m = 3.4_f32;
        let river_high = CourseRiver {
            id: "valley_river".to_owned(),
            width_m: 16.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 80.0,
                    z: -150.0,
                    water_y,
                },
                RiverPoint {
                    x: 80.0,
                    z: 150.0,
                    water_y,
                },
            ],
        };
        let river_crossing_road = CourseRiver {
            id: "near_road".to_owned(),
            width_m: 16.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: -60.0,
                    z: 240.0,
                    water_y,
                },
                RiverPoint {
                    x: 60.0,
                    z: 240.0,
                    water_y,
                },
            ],
        };
        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(Theme::builtin().relief, 9, 640.0);
        field.set_rivers(vec![river_high, river_crossing_road]);
        field.set_water_table_y(Some(water_y));
        assert_eq!(field.water_table_y(), Some(water_y));

        // Channel centre carves down to water_y - depth_m (never above natural ground).
        let center_y = field.height(80.0, 0.0);
        let expected_bed = (water_y - depth_m).min(natural_channel);
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "riverbed should carve down to {expected_bed:.2}, got {center_y:.3}"
        );

        // Down-carve-only invariant: terrain is NEVER pushed upward into a raised levee/berm,
        // and natural valley basins dipping below water_y stay untouched!
        for &(x, z) in &[
            (72.0_f32, 0.0_f32),
            (88.0, 0.0),
            (94.0, 0.0),
            (140.0, 0.0),
            (-120.0, 0.0),
            (200.0, 100.0),
        ] {
            let nat = baseline.height(x, z);
            let h = field.height(x, z);
            assert!(
                h <= nat + 1.0e-4,
                "water_table_y raised terrain into a berm at ({x}, {z}): {h:.3} > natural {nat:.3}"
            );
        }
        assert!(
            (field.height(140.0, 0.0) - natural_valley).abs() < 1.0e-4,
            "natural valley floor below water_y must remain at natural height ({:.3} vs {:.3})",
            field.height(140.0, 0.0),
            natural_valley
        );

        // Non-bridge roadbed stays protected even where a river crosses the corridor.
        let natural_road = baseline.height(0.0, 240.0);
        let road_h = field.height(0.0, 240.0);
        assert!(
            (road_h - natural_road).abs() < 0.05,
            "non-bridge roadbed must stay protected ({road_h:.3} vs {natural_road:.3})"
        );
    }

    #[test]
    fn water_table_y_submerges_low_valley_levee_while_keeping_hills_and_road_dry() {
        let samples: Vec<[f32; 3]> = (-25..=150)
            .map(|step| {
                let z = step as f32 * 4.0;
                let y = 1.0 + 9.0 * relief::smoothstep(100.0, 300.0, z);
                [0.0_f32, y, z]
            })
            .collect();
        let mut flat_relief = Theme::builtin().relief;
        flat_relief.amplitude_m = 0.0;
        flat_relief.side_m = 0.0;

        let mut baseline = Field::new(&samples, 9);
        baseline.use_relief_reach(flat_relief.clone(), 9, 640.0);

        // River runs parallel to the road at x = 24 m (half_width = 8 m).
        // At x = 42 m (18 m from river centerline, 42 m from road), place water_y
        // 0.8 m below the natural valley shoulder so it would otherwise form an
        // isolated green levee outside half_width + bank_blend_m (14.8 m).
        let low_x = 42.0_f32;
        let low_z = 0.0_f32;
        let baseline_low = baseline.height(low_x, low_z);
        let water_y = baseline_low - 0.8;

        let hill_x = 42.0_f32;
        let hill_z = 450.0_f32;
        let baseline_hill = baseline.height(hill_x, hill_z);
        assert!(
            baseline_hill >= water_y + 4.5,
            "test setup expects hillside >= water_y + 4.5 m ({baseline_hill:.2} vs {water_y:.2})"
        );

        let river = CourseRiver {
            id: "valley_canal".to_owned(),
            width_m: 16.0,
            depth_m: 3.4,
            points: vec![
                RiverPoint {
                    x: 24.0,
                    z: -80.0,
                    water_y,
                },
                RiverPoint {
                    x: 24.0,
                    z: 520.0,
                    water_y,
                },
            ],
        };

        let mut field = Field::new(&samples, 9);
        field.use_relief_reach(flat_relief, 9, 640.0);
        // Set rivers before water_table_y (matching production course setup) to verify
        // river_bounds expands to cover the outer basin blend.
        field.set_rivers(vec![river]);
        field.set_water_table_y(Some(water_y));

        // Low valley shoulder 18 m outside river centerline is submerged cleanly below water_y.
        let submerged_h = field.height(low_x, low_z);
        let submerged_exact = field.height_exact(low_x, low_z);
        assert!(
            submerged_h < water_y - 1.0,
            "low valley shoulder must submerge below water_y ({submerged_h:.3} vs {water_y:.3})"
        );
        assert!(
            (submerged_h - submerged_exact).abs() < 1.0e-4,
            "height ({submerged_h:.3}) and height_exact ({submerged_exact:.3}) should agree"
        );

        // Channel centerline keeps its full authored depth.
        let center_y = field.height(24.0, low_z);
        let expected_bed = (water_y - 3.4).min(baseline.height(24.0, low_z));
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "river channel centre must preserve depth ({center_y:.3} vs {expected_bed:.3})"
        );

        // Higher hillside (>= water_y + 4.5 m) at the same 18 m lateral offset stays untouched.
        let hill_h = field.height(hill_x, hill_z);
        assert!(
            (hill_h - baseline_hill).abs() < 1.0e-4,
            "higher hillside must stay untouched ({hill_h:.3} vs {baseline_hill:.3})"
        );

        // Roadbed and dry shoulder (road_dist <= 8 m) remain untouched.
        for &(x, z) in &[(0.0_f32, 0.0_f32), (7.5, 0.0), (0.0, 450.0)] {
            let nat = baseline.height(x, z);
            let h = field.height(x, z);
            assert!(
                (h - nat).abs() < 1.0e-4,
                "road/shoulder at ({x}, {z}) must stay dry ({h:.3} vs {nat:.3})"
            );
        }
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
