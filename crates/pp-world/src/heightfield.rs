//! The ground height the meshes and the scatter share.
//!
//! Near the centreline this is the exact relief formula. Further out it fades
//! to one baked surface. Every detail level calls [`Field::height`], so a
//! vertex cannot sit on a different formula from its neighbour.

use std::f32::consts::PI;

use pp_course::{Course, CourseRiver, CutSide, LandmarkSide, RiverSample, ZoneEnclosure};
use pp_view::relief::{self, Relief};
use pp_view::roadbed::RoadIndex;
use pp_view::theme::Theme;

use crate::ChunkGrid;
use crate::branch::{
    BRANCH_SIDE_BLEND_M, BRANCH_TIP_FADE_HALF_M, BranchRoadPolyline,
    branch_road_polyline_with_ground,
};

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
/// Length over which non-water-table river channels taper cleanly to natural terrain at both ends, metres.
const RIVER_END_TAPER_M: f32 = 10.0;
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
/// Distance along a branch road over which main-road bed protection fades out, metres.
const BRANCH_JUNCTION_BLEND_M: f32 = 5.0;
/// Main carriageway distance inside which a branch road never lifts terrain upward, metres.
const BRANCH_MAIN_ROAD_PROTECT_START_M: f32 = 6.0;
/// Main carriageway distance beyond which full upward branch grading applies, metres.
const BRANCH_MAIN_ROAD_PROTECT_END_M: f32 = 9.5;
/// Minimum drop below road level to carve a sweeping alpine viaduct gorge, metres.
const VIADUCT_GORGE_MIN_DROP_M: f32 = 8.0;
/// Minimum notch half-width for a full viaduct gorge (narrow bridge notches keep
/// their explicit `half_width_m + side_blend_m` footprint), metres.
const VIADUCT_GORGE_MIN_HALF_WIDTH_M: f32 = 16.0;
/// Road-deck half-width inside which a viaduct canyon rim stays pinned at `half_length_m`, metres.
const VIADUCT_DECK_HALF_M: f32 = 4.5;
/// Lateral distance where a viaduct canyon reaches its full widened valley cross-section, metres.
const VIADUCT_WIDEN_END_M: f32 = 48.0;
/// Lateral distance where a viaduct gorge begins its outer fade into natural terrain, metres.
const VIADUCT_GORGE_FADE_START_M: f32 = 135.0;
/// Total perpendicular reach of a viaduct gorge on each side of the road, metres.
const VIADUCT_GORGE_OUTER_M: f32 = 220.0;
/// Fraction of gorge depth retained at `VIADUCT_GORGE_FADE_START_M` before the outer fade.
const VIADUCT_GORGE_MID_DEPTH_KEEP: f32 = 0.82;
/// Lateral distance where main-road protection guard begins blending in, metres.
const VIADUCT_ROAD_GUARD_ACROSS_START_M: f32 = 10.0;
/// Lateral distance where main-road protection guard reaches full strength, metres.
const VIADUCT_ROAD_GUARD_ACROSS_END_M: f32 = 14.0;
/// Road distance inside which another course road leg stays uncarved by a viaduct gorge, metres.
const VIADUCT_ROAD_KEEP_START_M: f32 = 5.6;
/// Road distance beyond which full viaduct gorge carving resumes beside another road leg, metres.
const VIADUCT_ROAD_KEEP_END_M: f32 = 11.2;
/// Lateral band over which gorge floor shifts from fixed `floor_y` to terrain-following depth, metres.
const VIADUCT_REL_FLOOR_START_M: f32 = 24.0;
const VIADUCT_REL_FLOOR_END_M: f32 = 90.0;
/// Concave exponent on smoothstep canyon walls (`> 1.0` opens lower gorge and outer arches
/// while preserving zero-slope tangents at both floor and rim).
const VIADUCT_WALL_POWER: f32 = 1.25;
/// Maximum deterministic canyon centerline meander amplitude, metres.
const VIADUCT_MEANDER_MAX_M: f32 = 23.5;
/// Maximum deterministic canyon rim-width wobble amplitude, metres.
const VIADUCT_RIM_WOBBLE_MAX_M: f32 = 10.0;
/// Subtle off-road bank extension along `along` for short creek / narrow bridge notches, metres.
const NARROW_OFF_ROAD_BANK_M: f32 = 3.0;
/// Inner bank slope inset inside `half_length_m` for short creek / narrow bridge notches, metres.
const NARROW_INNER_BANK_M: f32 = 1.5;
/// Avalanche gallery: lateral distance behind the `+4.25 m` inner retaining wall face where
/// cliff terrain begins rising inside the gallery (`d <= 4.35 m` stays strictly untouched), metres.
const AVALANCHE_WALL_START_M: f32 = 4.55;
/// Avalanche gallery: pulled-back cliff toe distance outside the gallery ends, metres.
const AVALANCHE_OPEN_TOE_START_M: f32 = 6.8;
/// Avalanche gallery: lateral distance where terrain meets the snow-talus roof lip flush, metres.
const AVALANCHE_ROOF_LIP_M: f32 = 6.40;
/// Avalanche gallery: outer edge of the widened snow-talus roof apron (`X = -9.20 m`), metres.
const AVALANCHE_APRON_END_M: f32 = 9.50;
/// Avalanche gallery: natural rocky cliff toe ramp end outside the gallery ends, metres.
const AVALANCHE_OPEN_TOE_KNEE_M: f32 = 16.0;
/// Avalanche gallery: lateral distance where the steep rocky avalanche chute climbs to ridge crest, metres.
const AVALANCHE_CLIMB_END_M: f32 = 42.0;
/// Avalanche gallery: lateral distance where the broad mountain ridge begins fading into natural relief, metres.
const AVALANCHE_FADE_START_M: f32 = 95.0;
/// Avalanche gallery: outer lateral reach of the mountainside shoulder, metres.
const AVALANCHE_OUTER_M: f32 = 185.0;
/// Avalanche gallery: along-road feather length past both gallery ends for cliff continuity, metres.
const AVALANCHE_ALONG_TAPER_M: f32 = 105.0;
/// Avalanche gallery: cheek overlap past `half_length_m` before pulling back the cliff toe, metres.
const AVALANCHE_CHEEK_HOLD_M: f32 = 1.5;
/// Avalanche gallery: distance past `half_length_m` where the open cliff toe reaches `6.8 m`, metres.
const AVALANCHE_TOE_SHIFT_END_M: f32 = 16.0;
/// Avalanche gallery: lateral band over which multi-frequency granite crags blend in, metres.
const AVALANCHE_CRAG_START_M: f32 = 12.0;
const AVALANCHE_CRAG_FULL_M: f32 = 28.0;
/// Avalanche gallery: peak alpine rock/ridge crag relief amplitude on the upper chute, metres.
const AVALANCHE_CRAG_AMP_M: f32 = 3.0;
/// Avalanche gallery: lateral band where the outer switchback road-leg guard blends in, metres.
const AVALANCHE_ROAD_GUARD_START_M: f32 = 14.0;
const AVALANCHE_ROAD_GUARD_END_M: f32 = 18.0;
/// Avalanche gallery: road distance inside which another switchback leg stays unburied, metres.
const AVALANCHE_ROAD_KEEP_START_M: f32 = 6.5;
/// Avalanche gallery: road distance beyond which full outer mountainside lift resumes, metres.
const AVALANCHE_ROAD_KEEP_END_M: f32 = 14.0;
/// Avalanche gallery: road distance guard outside gallery ends to protect curving approaches, metres.
const AVALANCHE_OUTSIDE_ROAD_KEEP_START_M: f32 = 5.2;
const AVALANCHE_OUTSIDE_ROAD_KEEP_END_M: f32 = 9.5;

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

/// Cuts the ground under a bridge span.
///
/// Short creek bridges stay crisp and narrow with gentle off-road banks; deep
/// viaduct spans (`drop_m >= 8.0 m` and wide footprint) carve a sweeping,
/// organically winding V/U-shaped alpine gorge across the valley.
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
    /// Sideways blend outside `half_width_m` for narrow bridge notches.
    pub side_blend_m: f32,
}

#[derive(Clone, Copy, Debug)]
struct NotchMeta {
    drop_m: f32,
    is_viaduct_gorge: bool,
    deck_floor_half_m: f32,
    canyon_floor_half_m: f32,
    canyon_extra_m: f32,
    phase: f32,
    max_radius_sq: f32,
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
    notch_meta: Vec<NotchMeta>,
    rivers: Vec<CourseRiver>,
    river_bounds: Vec<[f32; 4]>,
    water_table_y: Option<f32>,
    gallery_mounds: Vec<GalleryMound>,
    branch_roads: Vec<BranchRoadPolyline>,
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
            notch_meta: Vec::new(),
            rivers: Vec::new(),
            river_bounds: Vec::new(),
            water_table_y: None,
            gallery_mounds: Vec::new(),
            branch_roads: Vec::new(),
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
        self.refresh_branch_road_elevations();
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
        self.refresh_branch_road_elevations();
    }

    /// Bridge and crossing cuts under the span. Applied after landmark pads.
    pub fn set_notches(&mut self, notches: Vec<GroundNotch>) {
        self.notch_meta = notches
            .iter()
            .map(|notch| {
                let (_, road_y) = self.road(notch.x, notch.z);
                let drop_m = (road_y - notch.floor_y).max(0.0);
                let is_viaduct_gorge = drop_m >= VIADUCT_GORGE_MIN_DROP_M
                    && notch.half_width_m >= VIADUCT_GORGE_MIN_HALF_WIDTH_M;
                let deck_slope_run_m = (notch.half_length_m * 0.58).clamp(9.0, 13.5);
                let deck_floor_half_m = (notch.half_length_m - deck_slope_run_m).max(2.0);
                let canyon_floor_half_m = (deck_floor_half_m * 0.62).clamp(4.0, 6.2);
                let canyon_extra_m = (drop_m * 1.18).clamp(24.0, 38.0);
                let (max_along, max_across) = if is_viaduct_gorge {
                    (
                        notch.half_length_m
                            + canyon_extra_m
                            + VIADUCT_RIM_WOBBLE_MAX_M
                            + VIADUCT_MEANDER_MAX_M
                            + 2.0,
                        VIADUCT_GORGE_OUTER_M + 2.0,
                    )
                } else {
                    (
                        notch.half_length_m + NARROW_OFF_ROAD_BANK_M + 1.0,
                        notch.half_width_m + notch.side_blend_m + 1.0,
                    )
                };
                NotchMeta {
                    drop_m,
                    is_viaduct_gorge,
                    deck_floor_half_m,
                    canyon_floor_half_m,
                    canyon_extra_m,
                    phase: notch_phase(notch),
                    max_radius_sq: max_along * max_along + max_across * max_across,
                }
            })
            .collect();
        self.notches = notches;
        self.refresh_branch_road_elevations();
    }

    /// Authored river centerlines for terrain carving.
    pub fn set_rivers(&mut self, rivers: Vec<CourseRiver>) {
        self.rivers = rivers;
        self.rebuild_river_bounds();
        self.refresh_branch_road_elevations();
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
        self.refresh_branch_road_elevations();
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
        self.refresh_branch_road_elevations();
    }

    /// Grade fake connecting side-roads (`course.branch_roads()`) into the terrain.
    ///
    /// Computes deterministic 3D polylines whose final 35% smoothly blends into
    /// this field's uncarved ground height, so [`Self::branch_roads`] exposes the
    /// exact centerline geometry used by [`Self::height`].
    pub fn set_branch_roads(&mut self, course: &Course) {
        self.branch_roads = course
            .branch_roads()
            .iter()
            .map(|branch| {
                branch_road_polyline_with_ground(course, branch, |x, z| {
                    self.height_before_branch_roads(x, z)
                })
            })
            .collect();
    }

    /// Deterministic 3D polylines for the fake connecting branch roads loaded on this field.
    #[must_use]
    pub fn branch_roads(&self) -> &[BranchRoadPolyline] {
        &self.branch_roads
    }

    fn refresh_branch_road_elevations(&mut self) {
        if self.branch_roads.is_empty() {
            return;
        }
        let mut updated = std::mem::take(&mut self.branch_roads);
        for branch in &mut updated {
            branch.apply_ground_tail_blend(|x, z| self.height_before_branch_roads(x, z));
        }
        self.branch_roads = updated;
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
        self.refresh_branch_road_elevations();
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

    /// Closest main-road centreline segment at `(x, z)` within `24 m`:
    /// `(distance_m, bed_y, signed_lateral_m, bank_sin)`.
    ///
    /// `bed_y` is the interpolated lowered ribbon height (`ribbon_y - ROAD_BED_CLEARANCE_M`),
    /// `signed_lateral_m` is positive to the rider's right, and `bank_sin` is `Some(sin(bank_rad))`
    /// when road camber was configured via [`Self::set_road_banks`].
    #[must_use]
    pub fn road_segment_deck(&self, x: f32, z: f32) -> Option<(f32, f32, f32, Option<f32>)> {
        if self.grid_road(x, z).0 <= 24.0 {
            return self.roads.nearest_segment_deck(x, z, 24.0);
        }
        None
    }

    fn height_before_branch_roads(&self, x: f32, z: f32) -> f32 {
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

    /// Terrain height at a world position.
    ///
    /// The 48 m bake cannot hold the road bed or its banks, so near the road
    /// the height is the exact formula. It fades to the bake between
    /// [`EXACT_NEAR_M`] and [`EXACT_FAR_M`] from the centreline. The fade is a
    /// function of position only, so every level still agrees.
    #[must_use]
    pub fn height(&self, x: f32, z: f32) -> f32 {
        let base = self.height_before_branch_roads(x, z);
        self.with_branch_roads(x, z, base)
    }

    /// Horizontal distance from `(x, z)` to the nearest fake connecting branch
    /// road centerline, in metres.
    ///
    /// Returns [`f32::INFINITY`] when no branch roads are configured on this field.
    #[must_use]
    pub fn branch_road_distance(&self, x: f32, z: f32) -> f32 {
        if self.branch_roads.is_empty() {
            return f32::INFINITY;
        }
        let mut best = f32::INFINITY;
        for branch in &self.branch_roads {
            if best.is_finite() {
                let [min_x, max_x, min_z, max_z] = branch.bounds;
                let dx = if x < min_x {
                    min_x - x
                } else if x > max_x {
                    x - max_x
                } else {
                    0.0
                };
                let dz = if z < min_z {
                    min_z - z
                } else if z > max_z {
                    z - max_z
                } else {
                    0.0
                };
                if dx * dx + dz * dz >= best * best {
                    continue;
                }
            }
            best = best.min(branch.distance_to_centerline(x, z));
        }
        best
    }

    /// Returns `true` when distance `s_m` along `course` on `side` is clear of
    /// every branch road junction mouth (so roadside guardrails, walls, fences,
    /// and posts can open cleanly across connecting roads).
    #[must_use]
    pub fn branch_road_clear_at_s(&self, course: &Course, s_m: f64, side: LandmarkSide) -> bool {
        if self.branch_roads.is_empty() {
            return true;
        }
        let length = course.length_m();
        let closed = course.is_closed();
        !self
            .branch_roads
            .iter()
            .any(|branch| branch.blocks_junction_at(s_m, side, length, closed))
    }

    fn with_branch_roads(&self, x: f32, z: f32, height: f32) -> f32 {
        if self.branch_roads.is_empty() {
            return height;
        }
        let mut sum_w = 0.0_f32;
        let mut sum_wy = 0.0_f32;
        let mut max_w = 0.0_f32;
        let mut cached_road_dist: Option<f32> = None;
        for branch in &self.branch_roads {
            let [min_x, max_x, min_z, max_z] = branch.bounds;
            if x < min_x || x > max_x || z < min_z || z > max_z {
                continue;
            }
            let Some(proj) = branch.closest_point(x, z) else {
                continue;
            };
            if proj.s_m <= 0.0 {
                continue;
            }
            let half_w = branch.branch.width_m * 0.5;
            let outer_w = half_w + BRANCH_SIDE_BLEND_M;
            if proj.lateral_distance_m >= outer_w {
                continue;
            }
            let tip_end = branch.branch.length_m + BRANCH_TIP_FADE_HALF_M;
            if proj.s_extended_m >= tip_end {
                continue;
            }
            let lateral_w = 1.0 - relief::smoothstep(half_w, outer_w, proj.lateral_distance_m);
            let tip_start =
                (branch.branch.length_m - BRANCH_TIP_FADE_HALF_M).max(BRANCH_JUNCTION_BLEND_M);
            let tip_w = 1.0 - relief::smoothstep(tip_start, tip_end, proj.s_extended_m);
            let junction_w = relief::smoothstep(0.0, BRANCH_JUNCTION_BLEND_M, proj.s_m);
            let mut w = lateral_w * tip_w * junction_w;
            if w <= 0.0 {
                continue;
            }
            let target_y = proj.road_y - relief::ROAD_BED_CLEARANCE_M;
            // Keep the main road deck and junction mouth free of upward ridge bumps.
            if target_y > height {
                let road_dist =
                    *cached_road_dist.get_or_insert_with(|| self.road_segment_distance(x, z));
                let away_from_main = relief::smoothstep(
                    BRANCH_MAIN_ROAD_PROTECT_START_M,
                    BRANCH_MAIN_ROAD_PROTECT_END_M,
                    road_dist,
                );
                w *= away_from_main;
                if w <= 0.0 {
                    continue;
                }
            }
            sum_w += w;
            sum_wy += w * target_y;
            max_w = max_w.max(w);
        }
        if sum_w <= 1.0e-6 {
            return height;
        }
        let target = sum_wy / sum_w;
        height + (target - height) * max_w.clamp(0.0, 1.0)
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
            let water_y = self.water_table_y.unwrap_or(sample.water_y);
            // Strictly down-carve: never lift natural valley ground into a raised
            // aqueduct berm above natural relief.
            let raw = if sample.lateral_distance_m <= half_width {
                river_channel_height(
                    sample.lateral_distance_m,
                    half_width,
                    water_y,
                    river.depth_m,
                    height,
                )
            } else if sample.lateral_distance_m < half_width + bank_blend_m {
                let lip_y =
                    river_channel_height(half_width, half_width, water_y, river.depth_m, height);
                let bank_t = relief::smoothstep(
                    half_width,
                    half_width + bank_blend_m,
                    sample.lateral_distance_m,
                );
                lip_y * (1.0 - bank_t) + height * bank_t
            } else {
                height
            };
            let target = if let Some(wy) = self.water_table_y {
                // Smoothly submerge low valley strips between the river channel
                // and the natural lake while keeping road shoulders and hills dry.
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
            } else {
                let down_carved = height.min(raw);
                let end_taper = river_end_taper(river, x, z, reach_m);
                height + (down_carved - height) * end_taper
            };
            carved = Some(match carved {
                Some(prev) => prev.min(target),
                None => target,
            });
        }
        let Some(carved) = carved else {
            return height;
        };
        let carved = height.min(carved);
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
        for (notch, meta) in self.notches.iter().zip(&self.notch_meta) {
            let dx = x - notch.x;
            let dz = z - notch.z;
            if dx * dx + dz * dz >= meta.max_radius_sq {
                continue;
            }
            let along = dx * notch.dir_x + dz * notch.dir_z;
            let perp_x = -notch.dir_z;
            let perp_z = notch.dir_x;
            let across_signed = dx * perp_x + dz * perp_z;
            let target = if meta.is_viaduct_gorge {
                self.viaduct_gorge_target(notch, meta, [x, z], [along, across_signed], height)
            } else {
                narrow_notch_target(notch, along.abs(), across_signed.abs(), height)
            };
            if let Some(target_y) = target {
                out = out.min(target_y);
            }
        }
        out
    }

    fn viaduct_gorge_target(
        &self,
        notch: &GroundNotch,
        meta: &NotchMeta,
        pos: [f32; 2],
        local: [f32; 2],
        height: f32,
    ) -> Option<f32> {
        let [along, across_signed] = local;
        let across = across_signed.abs();
        if across >= VIADUCT_GORGE_OUTER_M {
            return None;
        }

        // Subtle deterministic S-curve meander of the gorge floor away from the viaduct.
        let meander_env = relief::smoothstep(8.0, 52.0, across);
        let meander_m = meander_env
            * (16.0 * (across_signed * 0.017 + meta.phase).sin()
                + 7.5 * (across_signed * 0.041 + meta.phase * 1.73 + 1.1).sin());
        let shifted_along = along - meander_m;
        let abs_shifted_along = shifted_along.abs();

        // Smooth C1 rim-width wobble (asymmetric between +along and -along canyon walls).
        let rim_warp_env = relief::smoothstep(10.0, 48.0, across);
        let pos_wobble = 6.5 * (across_signed * 0.023 + meta.phase * 2.1 + 0.85).sin()
            + 3.5 * (across_signed * 0.059 + meta.phase * 0.9 - 1.4).sin();
        let neg_wobble = 6.5 * (across_signed * 0.023 + meta.phase * 2.1 - 0.85).sin()
            + 3.5 * (across_signed * 0.059 + meta.phase * 0.9 + 1.4).sin();
        let wall_mix = relief::smoothstep(-6.0, 6.0, shifted_along);
        let rim_wobble = rim_warp_env * (neg_wobble + (pos_wobble - neg_wobble) * wall_mix);

        // Under the bridge deck (|across| <= 4.5 m), rim stays pinned at `half_length_m`
        // so the approach road and stone end-abutments embed solidly; beyond the deck,
        // widen smoothly into a 35-48 deg V/U-shaped alpine canyon cross-section.
        let widen_t = relief::smoothstep(VIADUCT_DECK_HALF_M, VIADUCT_WIDEN_END_M, across);
        let floor_half_m =
            meta.deck_floor_half_m + (meta.canyon_floor_half_m - meta.deck_floor_half_m) * widen_t;
        let rim_half_m = (notch.half_length_m + meta.canyon_extra_m * widen_t + rim_wobble)
            .max(floor_half_m + 6.0);
        if abs_shifted_along >= rim_half_m {
            return None;
        }

        let along_w = if abs_shifted_along <= floor_half_m {
            1.0
        } else {
            let wall = relief::smoothstep(floor_half_m, rim_half_m, abs_shifted_along);
            1.0 - wall.powf(VIADUCT_WALL_POWER)
        };
        if along_w <= 0.0 {
            return None;
        }

        // Sweep across the valley out to 220 m with a gentle 85 m outer fade into
        // natural alpine terrain (no dead-end bathtub walls).
        let full_hold_m = notch
            .half_width_m
            .clamp(28.0, VIADUCT_GORGE_FADE_START_M - 10.0);
        let across_w = if across <= full_hold_m {
            1.0
        } else if across < VIADUCT_GORGE_FADE_START_M {
            let mid_t = relief::smoothstep(full_hold_m, VIADUCT_GORGE_FADE_START_M, across);
            1.0 - (1.0 - VIADUCT_GORGE_MID_DEPTH_KEEP) * mid_t
        } else {
            let outer_t =
                relief::smoothstep(VIADUCT_GORGE_FADE_START_M, VIADUCT_GORGE_OUTER_M, across);
            VIADUCT_GORGE_MID_DEPTH_KEEP * (1.0 - outer_t)
        };
        if across_w <= 0.0 {
            return None;
        }

        // Protect any nearby switchback leg of the course road once clear of the viaduct deck.
        let road_guard = if across > VIADUCT_ROAD_GUARD_ACROSS_START_M {
            let road_dist = self.road_segment_distance(pos[0], pos[1]);
            let protect = relief::smoothstep(
                VIADUCT_ROAD_KEEP_START_M,
                VIADUCT_ROAD_KEEP_END_M,
                road_dist,
            );
            let guard_mix = relief::smoothstep(
                VIADUCT_ROAD_GUARD_ACROSS_START_M,
                VIADUCT_ROAD_GUARD_ACROSS_END_M,
                across,
            );
            1.0 - guard_mix * (1.0 - protect)
        } else {
            1.0
        };
        if road_guard <= 0.0 {
            return None;
        }

        // Pin exact `floor_y` under the viaduct and creek props (|across| <= 24 m),
        // then smoothly follow the surrounding mountain slope at `height - drop_m`
        // so the ravine climbs naturally uphill and tumbles naturally downhill.
        let rel_t = relief::smoothstep(VIADUCT_REL_FLOOR_START_M, VIADUCT_REL_FLOOR_END_M, across);
        let local_floor_y = notch.floor_y + ((height - meta.drop_m) - notch.floor_y) * rel_t;
        let w = along_w * across_w * road_guard;
        Some(height + (local_floor_y - height) * w)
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
            let right_x = -mound.dir_z;
            let right_z = mound.dir_x;
            let across = (x - mound.x) * right_x + (z - mound.z) * right_z;
            if mound.cliff_side != 0 {
                out = self.avalanche_gallery_cliff_height(mound, x, z, along, across, out);
                continue;
            }
            let abs_along = along.abs();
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
            let rise_m = (roof_m * (1.0 - flank_blend) + flank_m * flank_blend) * env_across;
            if rise_m <= 0.0 {
                continue;
            }
            let road_y_here = mound.base_y + along * mound.slope_y;
            let target_y = road_y_here + rise_m;
            out = out.max(target_y);
        }
        out
    }

    /// Broad, continuous alpine mountainside cliff anchoring an avalanche gallery.
    ///
    /// Keeps the entire clear roadway (`|d| <= 4.35 m`) and open valley side (`d < 0`)
    /// 100% untouched, locks flush with the uphill snow-talus roof apron (`d = 4.55..9.5 m`),
    /// climbs continuously up a steep cragged alpine avalanche chute (`d = 9.5..42 m` to
    /// `+28..33 m`), holds a broad mountain ridge (`d = 42..95 m`) before blending very
    /// gradually into the surrounding alpine massif (`d = 95..185 m`), and feathers
    /// smoothly along the road for `105 m` past both ends with a pulled-back open toe
    /// (`d_start = 6.8 m`) and a `road_segment_distance` switchback guard.
    fn avalanche_gallery_cliff_height(
        &self,
        mound: &GalleryMound,
        x: f32,
        z: f32,
        along: f32,
        across: f32,
        height: f32,
    ) -> f32 {
        let abs_along = along.abs();
        let taper_end = mound.half_length_m + AVALANCHE_ALONG_TAPER_M;
        if abs_along >= taper_end {
            return height;
        }
        let d = across * (mound.cliff_side as f32);
        if d <= AVALANCHE_WALL_START_M || d >= AVALANCHE_OUTER_M {
            return height;
        }

        let env_along = if abs_along <= mound.half_length_m {
            1.0
        } else {
            1.0 - relief::smoothstep(mound.half_length_m, taper_end, abs_along)
        };
        let outside_t = relief::smoothstep(
            mound.half_length_m + AVALANCHE_CHEEK_HOLD_M,
            mound.half_length_m + AVALANCHE_TOE_SHIFT_END_M,
            abs_along,
        );
        let d_start = AVALANCHE_WALL_START_M
            + (AVALANCHE_OPEN_TOE_START_M - AVALANCHE_WALL_START_M) * outside_t;
        if d <= d_start {
            return height;
        }
        let d_knee =
            AVALANCHE_ROOF_LIP_M + (AVALANCHE_OPEN_TOE_KNEE_M - AVALANCHE_ROOF_LIP_M) * outside_t;
        let toe = relief::smoothstep(d_start, d_knee, d);

        let peak = mound.peak_height_m;
        let roof_lip_m = 9.2_f32.min(peak);
        let apron_outer_m = 10.65_f32.min(peak);
        let chute_crest_m = (peak * 1.82).max(peak + 11.5);
        let ridge_top_m = chute_crest_m + (peak * 0.20).min(3.5);

        let base_m = if d <= AVALANCHE_ROOF_LIP_M {
            roof_lip_m
        } else if d <= AVALANCHE_APRON_END_M {
            let u = (d - AVALANCHE_ROOF_LIP_M) / (AVALANCHE_APRON_END_M - AVALANCHE_ROOF_LIP_M);
            roof_lip_m + (apron_outer_m - roof_lip_m) * u
        } else if d <= AVALANCHE_CLIMB_END_M {
            let u = (d - AVALANCHE_APRON_END_M) / (AVALANCHE_CLIMB_END_M - AVALANCHE_APRON_END_M);
            let t = u * (1.42 - 0.42 * u);
            apron_outer_m + (chute_crest_m - apron_outer_m) * t
        } else if d <= AVALANCHE_FADE_START_M {
            let v = (d - AVALANCHE_CLIMB_END_M) / (AVALANCHE_FADE_START_M - AVALANCHE_CLIMB_END_M);
            chute_crest_m + (ridge_top_m - chute_crest_m) * (v * (2.0 - v))
        } else {
            ridge_top_m
        };

        // Subtle multi-frequency cleaved granite & snow couloir crags above the roof apron.
        let crag_env = relief::smoothstep(AVALANCHE_CRAG_START_M, AVALANCHE_CRAG_FULL_M, d);
        let crag_m = if crag_env > 0.0 {
            let phase = structure_phase(mound.x, mound.z, mound.dir_x, mound.dir_z);
            let rib1 = (along * 0.055 + d * 0.022 + phase).sin();
            let s2 = (along * 0.115 - d * 0.048 + phase * 1.7 + 0.9).sin();
            let rib2 = 0.65 - 1.30 * s2.abs();
            let ledge = (d * 0.19 + along * 0.042 + phase * 2.3).sin()
                * (along * 0.083 - d * 0.031 + phase).cos();
            let crag_amp_m = AVALANCHE_CRAG_AMP_M * (peak / 16.5).clamp(0.4, 1.5);
            crag_env * crag_amp_m * (0.50 * rib1 + 0.34 * rib2 + 0.16 * ledge)
        } else {
            0.0
        };
        let raw_height_m = (base_m + crag_m).max(0.0);

        let outer_fade = if d <= AVALANCHE_FADE_START_M {
            1.0
        } else {
            1.0 - relief::smoothstep(AVALANCHE_FADE_START_M, AVALANCHE_OUTER_M, d)
        };

        // Guard any switchback road leg beyond d > 14 m, plus curving approach/exit road
        // carriageways outside the gallery ends.
        let mut road_guard = 1.0_f32;
        let outer_guard_mix =
            relief::smoothstep(AVALANCHE_ROAD_GUARD_START_M, AVALANCHE_ROAD_GUARD_END_M, d);
        let outside_guard_mix = relief::smoothstep(
            mound.half_length_m + 3.0,
            mound.half_length_m + 12.0,
            abs_along,
        );
        if outer_guard_mix > 0.0 || outside_guard_mix > 0.0 {
            let road_dist = self.road_segment_distance(x, z);
            if outer_guard_mix > 0.0 {
                let protect = relief::smoothstep(
                    AVALANCHE_ROAD_KEEP_START_M,
                    AVALANCHE_ROAD_KEEP_END_M,
                    road_dist,
                );
                road_guard = road_guard.min(1.0 - outer_guard_mix * (1.0 - protect));
            }
            if outside_guard_mix > 0.0 {
                let protect = relief::smoothstep(
                    AVALANCHE_OUTSIDE_ROAD_KEEP_START_M,
                    AVALANCHE_OUTSIDE_ROAD_KEEP_END_M,
                    road_dist,
                );
                road_guard = road_guard.min(1.0 - outside_guard_mix * (1.0 - protect));
            }
        }

        let w = env_along * toe * outer_fade * road_guard;
        if w <= 0.0 {
            return height;
        }
        let road_y_here = mound.base_y + along * mound.slope_y;
        let full_target_y = road_y_here + raw_height_m;
        if full_target_y <= height {
            return height;
        }
        height + (full_target_y - height) * w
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

fn structure_phase(x: f32, z: f32, dir_x: f32, dir_z: f32) -> f32 {
    let mut h = x.to_bits().wrapping_mul(0x9E37_79B1)
        ^ z.to_bits().wrapping_mul(0x85EB_CA77)
        ^ dir_x.to_bits().wrapping_mul(0xC2B2_AE35)
        ^ dir_z.to_bits().wrapping_mul(0x27D4_EB2F);
    h ^= h >> 15;
    h = h.wrapping_mul(0x2C1B_3C6D);
    h ^= h >> 12;
    (h & 0x00FF_FFFF) as f32 * (std::f32::consts::TAU / 16_777_216.0)
}

fn notch_phase(notch: &GroundNotch) -> f32 {
    structure_phase(notch.x, notch.z, notch.dir_x, notch.dir_z)
}

fn narrow_notch_target(
    notch: &GroundNotch,
    abs_along: f32,
    across: f32,
    height: f32,
) -> Option<f32> {
    let outer_across = notch.half_width_m + notch.side_blend_m;
    if across >= outer_across {
        return None;
    }
    // Keep the road approach crisp at `half_length_m` under the deck (|across| <= 4.5 m),
    // and add a subtle 3.0 m smooth bank transition away from the deck so creek banks
    // never drop as razor 90-degree vertical walls.
    let off_road = relief::smoothstep(4.5, 6.5, across);
    let outer_along = notch.half_length_m + NARROW_OFF_ROAD_BANK_M * off_road;
    if abs_along >= outer_along {
        return None;
    }
    let inner_along = (notch.half_length_m - NARROW_INNER_BANK_M).max(0.0);
    let along_w = if abs_along <= inner_along {
        1.0
    } else {
        1.0 - relief::smoothstep(inner_along, outer_along, abs_along)
    };
    let across_w = if across <= notch.half_width_m {
        1.0
    } else {
        1.0 - relief::smoothstep(notch.half_width_m, outer_across, across)
    };
    let w = along_w * across_w;
    if w <= 0.0 {
        return None;
    }
    Some(height + (notch.floor_y - height) * w)
}

/// Curved U-trough elevation inside the water channel (0 at centreline, `half_width` at lip),
/// clamped below `natural_height` so rivers never raise artificial levee berms on low ground.
fn river_channel_height(
    lateral: f32,
    half_width: f32,
    water_y: f32,
    depth_m: f32,
    natural_height: f32,
) -> f32 {
    let lip_y = (water_y + RIVER_BANK_LIP_ABOVE_WATER_M).min(natural_height);
    let bed_y = (water_y - depth_m).min(lip_y);
    if half_width <= 1.0e-3 {
        return bed_y;
    }
    let t = (lateral / half_width).clamp(0.0, 1.0);
    let bowl = t * t * (3.0 - 2.0 * t);
    bed_y + (lip_y - bed_y) * bowl
}

/// Smooth `[0, 1]` taper fading river channel carving cleanly to natural terrain
/// over the first and last [`RIVER_END_TAPER_M`] of an authored river polyline.
///
/// Only applied when `water_table_y` is `None` so water-table inlets stay full
/// depth all the way into the lake basin.
fn river_end_taper(river: &CourseRiver, x: f32, z: f32, reach_m: f32) -> f32 {
    let (Some(first), Some(last)) = (river.points.first(), river.points.last()) else {
        return 0.0;
    };
    let bound = reach_m + RIVER_END_TAPER_M;
    let bound_sq = bound * bound;
    let d0_sq = (x - first.x) * (x - first.x) + (z - first.z) * (z - first.z);
    let d1_sq = (x - last.x) * (x - last.x) + (z - last.z) * (z - last.z);
    if d0_sq >= bound_sq && d1_sq >= bound_sq {
        return 1.0;
    }

    let mut total_len = 0.0_f32;
    let mut best_dist_sq = f32::INFINITY;
    let mut best_s = 0.0_f32;
    for window in river.points.windows(2) {
        let p0 = window[0];
        let p1 = window[1];
        let ax = p1.x - p0.x;
        let az = p1.z - p0.z;
        let len_sq = ax * ax + az * az;
        if len_sq <= 1.0e-12 || !len_sq.is_finite() {
            continue;
        }
        let seg_len = len_sq.sqrt();
        let apx = x - p0.x;
        let apz = z - p0.z;
        let t = ((apx * ax + apz * az) / len_sq).clamp(0.0, 1.0);
        let cx = p0.x + t * ax;
        let cz = p0.z + t * az;
        let dx = x - cx;
        let dz = z - cz;
        let dist_sq = dx * dx + dz * dz;
        if dist_sq < best_dist_sq {
            best_dist_sq = dist_sq;
            best_s = total_len + t * seg_len;
        }
        total_len += seg_len;
    }
    let taper_m = RIVER_END_TAPER_M.min(total_len * 0.5);
    if taper_m <= 1.0e-3 || !best_dist_sq.is_finite() {
        return 0.0;
    }
    let end_dist = best_s.min((total_len - best_s).max(0.0));
    relief::smoothstep(0.0, taper_m, end_dist)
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
    fn viaduct_gorge_carves_sloped_winding_ravine_and_protects_nearby_road() {
        // Main viaduct leg along x = 0 (z = -100..460), then switchback leg along x = 95 (z = 460..40).
        let mut samples = Vec::new();
        for step in 0..=56 {
            samples.push([0.0_f32, 100.0, -100.0 + step as f32 * 10.0]);
        }
        for step in 1..=9 {
            samples.push([step as f32 * 10.0, 100.0, 460.0]);
        }
        samples.push([95.0, 100.0, 460.0]);
        for step in 1..=42 {
            samples.push([95.0_f32, 100.0, 460.0 - step as f32 * 10.0]);
        }

        let mut natural = Field::new(&samples, 13);
        natural.use_relief_reach(Theme::builtin().relief, 13, 512.0);
        let mut field = Field::new(&samples, 13);
        field.use_relief_reach(Theme::builtin().relief, 13, 512.0);

        let centre_z = 200.0_f32;
        let floor_y = 72.5_f32; // ~27.3 m drop under a 44 m stone viaduct
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 20.85,
            half_width_m: 28.0,
            floor_y,
            side_blend_m: 14.0,
        }]);

        // 1. Gorge floor under the viaduct center and outer creek prop sits cleanly at floor_y.
        assert!(
            (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
            "viaduct gorge floor at centre: {:.3}",
            field.height(0.0, centre_z)
        );
        assert!(
            (field.height(-16.0, centre_z) - floor_y).abs() < 0.05,
            "viaduct gorge floor at outer creek prop: {:.3}",
            field.height(-16.0, centre_z)
        );

        // 2. Approach road past the stone end-abutment stays completely untouched.
        let approach_z = centre_z + 21.5;
        assert!(
            (field.height(0.0, approach_z) - natural.height(0.0, approach_z)).abs() < 0.02,
            "approach road past viaduct abutment drifted: {:.3} vs {:.3}",
            field.height(0.0, approach_z),
            natural.height(0.0, approach_z)
        );

        // 3. Smooth sloped gorge walls along `along` directly under the deck (no 90 deg step).
        let mut prev_h = field.height(0.0, centre_z);
        for step in 1..=24 {
            let z = centre_z + step as f32;
            let h = field.height(0.0, z);
            assert!(
                (h - prev_h).abs() < 4.5,
                "steep step under viaduct at along={step}: {prev_h:.2} -> {h:.2}"
            );
            prev_h = h;
        }
        let mid_wall_h = field.height(0.0, centre_z + 15.0);
        assert!(
            mid_wall_h > floor_y + 4.0 && mid_wall_h < natural.height(0.0, centre_z + 15.0) - 4.0,
            "under-deck gorge wall should slope smoothly through mid-height: {mid_wall_h:.2}"
        );

        // 4. Sweeps far past 60 m across the open valley (-X) with organic meander and gentle walls.
        let mut floor_alongs = Vec::new();
        for &across_x in &[-65.0_f32, -100.0, -140.0] {
            let mut best_carve = 0.0_f32;
            let mut best_along = 0.0_f32;
            let mut prev_canyon_h = field.height(across_x, centre_z - 80.0);
            for step in -39..=40 {
                let along = step as f32 * 2.0;
                let z = centre_z + along;
                let h = field.height(across_x, z);
                let nat = natural.height(across_x, z);
                let carve = nat - h;
                if carve > best_carve {
                    best_carve = carve;
                    best_along = along;
                }
                assert!(
                    (h - prev_canyon_h).abs() < 2.8,
                    "canyon wall too steep at x={across_x}, along={along}: {prev_canyon_h:.2} -> {h:.2}"
                );
                prev_canyon_h = h;
            }
            assert!(
                best_carve > 14.0,
                "gorge at across={across_x} should remain a deep alpine ravine (carve={best_carve:.2} m)"
            );
            floor_alongs.push(best_along);
        }
        assert!(
            floor_alongs.iter().any(|&a| a.abs() >= 4.0),
            "gorge centerline should wind organically away from along=0: {floor_alongs:?}"
        );

        // 5. Outer valley fade has no dead-end bathtub cliff and returns to natural past 220 m.
        let mut prev_min_carve: Option<f32> = None;
        for step in 10..=58 {
            let x = -(step as f32) * 4.0;
            let max_carve = (-40..=40)
                .map(|dz| {
                    let z = centre_z + dz as f32 * 2.0;
                    natural.height(x, z) - field.height(x, z)
                })
                .fold(0.0_f32, f32::max);
            if let Some(prev) = prev_min_carve {
                assert!(
                    (max_carve - prev).abs() < 3.5,
                    "abrupt lateral bathtub step near x={x}: carve {prev:.2} -> {max_carve:.2}"
                );
            }
            prev_min_carve = Some(max_carve);
        }
        assert!(
            (field.height(-225.0, centre_z) - natural.height(-225.0, centre_z)).abs() < 0.02,
            "past outer gorge fade should match natural terrain"
        );

        // 6. Strictly down-carve only across the entire gorge footprint.
        for ix in -56..=56 {
            let x = ix as f32 * 4.0;
            for iz in -20..=20 {
                let z = centre_z + iz as f32 * 4.0;
                let carved = field.height(x, z);
                let nat = natural.height(x, z);
                assert!(
                    carved <= nat + 1.0e-4,
                    "viaduct gorge raised terrain at ({x}, {z}): carved={carved:.3} > natural={nat:.3}"
                );
            }
        }

        // 7. Nearby switchback road leg at x = 95.0 (plus both shoulders) stays uncarved.
        for &road_x in &[91.0_f32, 95.0, 99.0] {
            for &dz in &[-20.0_f32, 0.0, 20.0] {
                let z = centre_z + dz;
                let carved = field.height(road_x, z);
                let nat = natural.height(road_x, z);
                assert!(
                    (carved - nat).abs() < 0.02,
                    "nearby switchback road at ({road_x}, {z}) dropped: carved={carved:.3} vs natural={nat:.3}"
                );
            }
        }
    }

    #[test]
    fn short_creek_bridge_notch_stays_narrow_with_smooth_offroad_banks() {
        let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
        let mut natural = Field::new(&samples, 5);
        natural.use_relief_reach(Theme::builtin().relief, 5, 512.0);
        let mut field = Field::new(&samples, 5);
        field.use_relief_reach(Theme::builtin().relief, 5, 512.0);

        let centre_z = 200.0_f32;
        let floor_y = 47.85_f32; // ~2.15 m creek bridge drop
        field.set_notches(vec![GroundNotch {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            half_length_m: 4.45,
            half_width_m: 8.4,
            floor_y,
            side_blend_m: 3.8,
        }]);

        assert!(
            (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
            "creek floor under bridge"
        );
        // Road deck immediately past abutment stays crisp and untouched.
        let road_past = centre_z + 4.6;
        assert!(
            (field.height(0.0, road_past) - natural.height(0.0, road_past)).abs() < 0.02,
            "approach road immediately past creek abutment must stay natural"
        );
        // Away from the road deck (across = 7.0 m), the creek bank tapers gently past half_length_m.
        let bank_z = centre_z + 5.2;
        let bank_h = field.height(7.0, bank_z);
        let nat_bank = natural.height(7.0, bank_z);
        assert!(
            bank_h < nat_bank - 0.15 && bank_h > floor_y + 0.15,
            "off-road creek bank should slope smoothly instead of a 90 deg drop: {bank_h:.3} vs {nat_bank:.3}"
        );
        // Stays strictly narrow laterally outside half_width_m + side_blend_m = 12.2 m.
        assert!(
            (field.height(14.0, centre_z) - natural.height(14.0, centre_z)).abs() < 0.02,
            "creek bridge notch must stay narrow outside side_blend_m"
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
        // Forward +Z: rider's right is -X (`across > 0`), rider's left is +X (`across < 0`).
        // Open right colonnade (`cliff_side = -1`) puts cliff at `d = -across = +X` and valley at `-X`.
        let open_samples = [-25.0_f32, -8.0, -4.25, 0.0, 4.25];
        let natural: Vec<f32> = open_samples
            .iter()
            .map(|&x| field.height(x, centre_z))
            .collect();
        let base_y = samples[1][1] - relief::ROAD_BED_CLEARANCE_M;
        field.set_gallery_mounds(vec![GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: 36.0,
            cliff_side: -1,
            peak_height_m: 16.5,
        }]);
        // Open valley side (d < 0) and entire clear roadway (|d| <= 4.25 m) stay untouched.
        for (&x, &nat) in open_samples.iter().zip(&natural) {
            let h = field.height(x, centre_z);
            assert!(
                (h - nat).abs() < 0.05,
                "valley / clear roadway at x={x} must stay untouched ({h:.2} vs {nat:.2})"
            );
        }
        // Cliffside edge right behind solid retaining wall (d = +6.4 m) meets gallery roof talus flush.
        let (_, road_y) = field.road(6.4, centre_z);
        let roof_lip = field.height(6.4, centre_z);
        assert!(
            roof_lip >= road_y + 8.5,
            "cliffside edge at d=+6.4 m should rise >= 8.5 m above road ({roof_lip:.2} vs {road_y:.2})"
        );
        // Uphill mountainside (d = +16..+22 m) rises smoothly above the gallery roof.
        for d in [16.0_f32, 19.0, 22.0] {
            let (_, ry) = field.road(d, centre_z);
            let cliff = field.height(d, centre_z);
            assert!(
                cliff >= ry + 14.5,
                "uphill mountainside at d=+{d} m should rise >= 14.5 m above road ({cliff:.2} vs {ry:.2})"
            );
        }
    }

    #[test]
    fn avalanche_gallery_forms_continuous_mountainside_cliff_and_protects_switchbacks() {
        // Straight road along +Z plus a parallel switchback leg on the cliff side at x = +52 m.
        let mut samples = Vec::new();
        for z in (-100..=500).step_by(4) {
            samples.push([0.0_f32, 50.0, z as f32]);
        }
        // Separate switchback leg 52 m uphill (at lower elevation 35 m) to verify road protection.
        let mut samples_with_switchback = samples.clone();
        for z in (120..=280).step_by(4) {
            samples_with_switchback.push([52.0_f32, 35.0, z as f32]);
        }

        let mut field = Field::new(&samples, 11);
        field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let centre_z = 200.0_f32;
        let half_len = 36.0_f32;
        let base_y = 50.0 - relief::ROAD_BED_CLEARANCE_M;

        let clear_xs = [-30.0_f32, -8.0, -4.35, 0.0, 4.35];
        let nat_clear: Vec<f32> = clear_xs
            .iter()
            .map(|&x| field.height(x, centre_z))
            .collect();
        let nat_outside_verge = field.height(6.0, centre_z + half_len + 30.0);

        let mound = GalleryMound {
            x: 0.0,
            z: centre_z,
            dir_x: 0.0,
            dir_z: 1.0,
            base_y,
            slope_y: 0.0,
            half_length_m: half_len,
            cliff_side: -1,
            peak_height_m: 16.5,
        };
        field.set_gallery_mounds(vec![mound]);

        // 1. Roadway (|d| <= 4.35 m) and open valley side (d < 0) stay 100% untouched.
        for (&x, &nat) in clear_xs.iter().zip(&nat_clear) {
            let h = field.height(x, centre_z);
            assert!(
                (h - nat).abs() < 1.0e-4,
                "open valley / clear roadway at d={x} must remain untouched ({h:.4} vs {nat:.4})"
            );
        }

        // 2. Uphill mountainside keeps climbing past d = 30 m (no 60 m isolated pimple drop-off!).
        let h_20 = field.height(20.0, centre_z);
        let h_30 = field.height(30.0, centre_z);
        let h_45 = field.height(45.0, centre_z);
        let h_60 = field.height(60.0, centre_z);
        assert!(
            h_30 > h_20 + 2.0,
            "cliff should climb cleanly past d=20..30 m ({h_30:.2} vs {h_20:.2})"
        );
        assert!(
            h_45 > h_30 + 1.5,
            "cliff should keep climbing past d=30 m into the massif ({h_45:.2} vs {h_30:.2})"
        );
        assert!(
            h_60 >= base_y + 24.0,
            "broad mountain ridge at d=60 m must stay high (no 60 m pimple drop-off: {h_60:.2} vs base {base_y:.2})"
        );

        // 3. Long along-road cliff continuity past half_length_m + 30 m with pulled-back toe (6.8 m).
        let past_z = centre_z + half_len + 35.0;
        let past_verge = field.height(6.0, centre_z + half_len + 30.0);
        assert!(
            (past_verge - nat_outside_verge).abs() < 1.0e-4,
            "pulled-back toe outside gallery ends must keep d=6.0 m verge clear ({past_verge:.3} vs {nat_outside_verge:.3})"
        );
        let past_cliff = field.height(45.0, past_z);
        assert!(
            past_cliff >= base_y + 18.0,
            "mountainside cliff must continue cleanly past half_length_m + 35 m ({past_cliff:.2} vs base {base_y:.2})"
        );

        // 4. Nearby switchback road leg on the cliff side (d = 52 m) is never buried.
        let mut sw_field = Field::new(&samples_with_switchback, 11);
        sw_field.use_relief_reach(Theme::builtin().relief, 11, 512.0);
        let nat_switchback = sw_field.height(52.0, centre_z);
        sw_field.set_gallery_mounds(vec![mound]);
        let guarded_switchback = sw_field.height(52.0, centre_z);
        assert!(
            (guarded_switchback - nat_switchback).abs() < 1.0e-4,
            "outer mountainside lift must never bury a nearby switchback road leg ({guarded_switchback:.3} vs {nat_switchback:.3})"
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
    fn non_water_table_river_never_raises_floating_berms_on_low_terrain() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut without = Field::new(&samples, 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        // Case 1: water surface sits well above natural terrain (even bed_y > natural).
        // Non-water-table rivers must NEVER lift low terrain into raised aqueduct levees.
        let natural_at_lip = without.height_exact(192.0, 0.0);
        let high_water_y = natural_at_lip + 6.0;
        let depth_m = 3.5;
        let elevated = CourseRiver {
            id: "elevated_flume".to_owned(),
            width_m: 24.0,
            depth_m,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: high_water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: high_water_y,
                },
            ],
        };
        let high_field = river_field(vec![elevated]);
        assert!(
            natural_at_lip < high_water_y - 1.0,
            "test setup: natural terrain ({natural_at_lip:.2}) must sit below water_y ({high_water_y:.2})"
        );
        for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
            let nat = without.height_exact(x, 0.0);
            let h = high_field.height_exact(x, 0.0);
            assert!(
                h <= nat + 1.0e-4,
                "non-water-table river raised terrain into a berm at x={x}: {h:.3} > natural {nat:.3}"
            );
        }

        // Case 2: bed_y sits below natural terrain while water_y + lip sits above natural terrain.
        // The channel centre carves down to bed_y while bank lips stay clamped at natural relief
        // (zero raised berm and zero seam at the lip).
        let natural_center = without.height_exact(180.0, 0.0);
        let mid_water_y = natural_center.max(natural_at_lip) + 1.0;
        let shallow_bank = CourseRiver {
            id: "low_bank_river".to_owned(),
            width_m: 24.0,
            depth_m: 4.0,
            points: vec![
                RiverPoint {
                    x: 180.0,
                    z: -120.0,
                    water_y: mid_water_y,
                },
                RiverPoint {
                    x: 180.0,
                    z: 120.0,
                    water_y: mid_water_y,
                },
            ],
        };
        let low_bank_field = river_field(vec![shallow_bank]);
        let expected_bed = mid_water_y - 4.0;
        assert!(
            expected_bed < natural_center - 1.0,
            "test setup expects riverbed below natural centre"
        );
        let center_y = low_bank_field.height_exact(180.0, 0.0);
        assert!(
            (center_y - expected_bed).abs() < 0.08,
            "channel centre should carve down to {expected_bed:.2}, got {center_y:.3}"
        );
        for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
            let nat = without.height_exact(x, 0.0);
            let h = low_bank_field.height_exact(x, 0.0);
            assert!(
                h <= nat + 1.0e-4,
                "low-bank river raised terrain above natural relief at x={x}: {h:.3} > {nat:.3}"
            );
        }
        assert!(
            (low_bank_field.height_exact(192.0, 0.0) - natural_at_lip).abs() < 1.0e-3,
            "bank lip below water_y + lip must clamp cleanly to natural terrain"
        );
    }

    #[test]
    fn non_water_table_river_tapers_channel_ends_while_water_table_stays_full_depth() {
        let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
        let mut without = Field::new(&samples, 9);
        without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

        let water_y = 62.0_f32;
        let depth_m = 4.0_f32;
        let bed_y = water_y - depth_m;
        let river = CourseRiver {
            id: "tapered_creek".to_owned(),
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

        // Without water_table_y: endpoints taper smoothly to natural terrain over 10 m,
        // eliminating vertical dead-end ditches and craters past the polyline ends.
        let non_wt = river_field(vec![river.clone()]);
        for z in [-126.0_f32, -120.0, 120.0, 126.0] {
            let nat = without.height_exact(180.0, z);
            let h = non_wt.height_exact(180.0, z);
            assert!(
                (h - nat).abs() < 1.0e-3,
                "non-water-table river end at z={z} should match natural terrain ({h:.3} vs {nat:.3})"
            );
        }
        for z in [-115.0_f32, 115.0] {
            let nat = without.height_exact(180.0, z);
            let h = non_wt.height_exact(180.0, z);
            assert!(
                h > bed_y + 0.5 && h < nat - 0.5,
                "mid-taper at z={z} should smoothly ramp between bed ({bed_y:.2}) and natural ({nat:.2}), got {h:.3}"
            );
        }
        for z in [-108.0_f32, 0.0, 108.0] {
            let h = non_wt.height_exact(180.0, z);
            assert!(
                (h - bed_y).abs() < 0.08,
                "interior channel at z={z} must keep full depth ({h:.3} vs {bed_y:.2})"
            );
        }

        // With water_table_y: inlets stay full depth right to their endpoints so they
        // open seamlessly into the valley lake.
        let mut wt = river_field(vec![river]);
        wt.set_water_table_y(Some(water_y));
        for z in [-120.0_f32, 120.0] {
            let h = wt.height_exact(180.0, z);
            assert!(
                (h - bed_y).abs() < 0.08,
                "water-table river inlet at z={z} must remain full depth ({h:.3} vs {bed_y:.2})"
            );
        }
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

    fn branch_test_field(course: &Course) -> Field {
        let mut raw = Vec::new();
        let mut d = 0.0;
        let step = 2.0;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += step;
        }
        if course.is_closed() {
            let p = course.position_at(0.0);
            raw.push([p[0], p[1] + 0.08, p[2]]);
        } else {
            let p = course.position_at(course.length_m());
            raw.push([p[0], p[1] + 0.08, p[2]]);
        }
        let mut field = Field::new(&raw, 7);
        field.set_course_zones(course);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field
    }

    #[test]
    fn branch_road_grades_bed_protects_junction_and_fades_smoothly() {
        use std::str::FromStr;

        // Open straight road along +X with a steep right-side hillside (`cut_side = "right"`),
        // plus a fake connecting spur climbing into that hillside at 65° to the right.
        let doc = r#"{
            "name": "Branch Road Grade Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 600.0}],
            "grade": [{"type": "hold", "length_m": 600.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "hill", "start_m": 0.0, "end_m": 600.0, "cut_side": "right"}
            ],
            "branch_roads": [
                {
                    "at_m": 250.0,
                    "side": "right",
                    "angle_deg": 65.0,
                    "length_m": 70.0,
                    "width_m": 5.8,
                    "grade_pct": 5.0,
                    "closed_gate": true,
                    "label": "Col du Lac"
                }
            ]
        }"#;
        let course = Course::from_str(doc).expect("branch course");
        let plain = branch_test_field(&course);
        let mut graded = branch_test_field(&course);
        graded.set_branch_roads(&course);

        // Plain field without branch roads reports INFINITY distance and clear junctions.
        assert!(plain.branch_road_distance(250.0, 20.0).is_infinite());
        assert!(plain.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Right));

        assert_eq!(graded.branch_roads().len(), 1);
        let spur = &graded.branch_roads()[0];
        let p0 = course.position_at(250.0);
        let s0 = spur.sample_at(0.0);
        for (axis, (&got, &want)) in s0.position.iter().zip(&p0).enumerate() {
            assert!(
                (got - want).abs() < 1.0e-4,
                "spur start axis {axis}: {got} vs main {want}"
            );
        }

        // Subtle organic curve: heading bends gently (~9°–14°) rather than a stiff ruler line.
        let s_end = spur.sample_at(spur.branch.length_m);
        let h0 = s0.tangent[2].atan2(s0.tangent[0]);
        let h1 = s_end.tangent[2].atan2(s_end.tangent[0]);
        let bend_deg = (h1 - h0).abs().to_degrees();
        assert!(
            (8.0..=15.0).contains(&bend_deg),
            "expected gentle 8..=15 deg organic bend, got {bend_deg:.2} deg"
        );

        // Along the first 65% of the spur (outside the main carriageway), the centerline
        // follows nominal grade and terrain grades cleanly to `y_spur - ROAD_BED_CLEARANCE_M`
        // across the entire spur ribbon half-width.
        let half_w = spur.branch.width_m * 0.5;
        for &s in &[12.0_f32, 22.0, 32.0, 42.0] {
            let sample = spur.sample_at(s);
            let expect_y = p0[1] + s * 0.05;
            assert!(
                (sample.position[1] - expect_y).abs() < 1.0e-3,
                "s={s}: nominal elevation {} vs {expect_y}",
                sample.position[1]
            );
            let expect_bed = sample.position[1] - relief::ROAD_BED_CLEARANCE_M;
            for &lat in &[-half_w * 0.85, 0.0, half_w * 0.85] {
                let x = sample.position[0] + sample.right_xz[0] * lat;
                let z = sample.position[2] + sample.right_xz[1] * lat;
                let h = graded.height(x, z);
                assert!(
                    (h - expect_bed).abs() < 0.02,
                    "s={s} lat={lat:.2}: bed {h:.3} != expected {expect_bed:.3}"
                );
            }
        }

        // Main road junction mouth stays 100% flush with zero ridge bump above main asphalt,
        // and the opposite side of the main road is untouched.
        let main_asphalt_y = p0[1] + 0.08;
        assert!(
            (graded.height(p0[0], p0[2]) - plain.height(p0[0], p0[2])).abs() < 1.0e-4,
            "main centerline at s=0 must stay unchanged"
        );
        for ds in -6..=10 {
            let mx = p0[0] + ds as f32;
            for &lat in &[-3.2_f32, -1.5, 0.0, 1.5, 3.2] {
                let h = graded.height(mx, lat);
                assert!(
                    h <= main_asphalt_y - 0.05,
                    "main asphalt bump at ({mx:.1}, {lat:.1}): ground {h:.3} vs asphalt {main_asphalt_y:.3}"
                );
            }
        }
        // Opposite side of the main road (`z = -10.0`) must be completely untouched.
        assert!(
            (graded.height(p0[0], -10.0) - plain.height(p0[0], -10.0)).abs() < 1.0e-4,
            "opposite shoulder must stay untouched"
        );

        // Lateral fade back to natural terrain across `[width/2, width/2 + 8.5 m]`.
        let mid = spur.sample_at(28.0);
        let far_lat = half_w + crate::BRANCH_SIDE_BLEND_M + 0.5;
        for &sign in &[-1.0_f32, 1.0] {
            let fx = mid.position[0] + mid.right_xz[0] * sign * far_lat;
            let fz = mid.position[2] + mid.right_xz[1] * sign * far_lat;
            assert!(
                (graded.height(fx, fz) - plain.height(fx, fz)).abs() < 1.0e-4,
                "beyond width/2 + 8.5 m must match natural terrain"
            );
        }
        // Mid-bank point sits strictly between graded bed and natural terrain when they differ.
        let bank_lat = half_w + crate::BRANCH_SIDE_BLEND_M * 0.5;
        let bx = mid.position[0] + mid.right_xz[0] * bank_lat;
        let bz = mid.position[2] + mid.right_xz[1] * bank_lat;
        let bank_nat = plain.height(bx, bz);
        let bank_bed = mid.position[1] - relief::ROAD_BED_CLEARANCE_M;
        let bank_h = graded.height(bx, bz);
        if (bank_nat - bank_bed).abs() > 0.5 {
            let lo = bank_nat.min(bank_bed);
            let hi = bank_nat.max(bank_bed);
            assert!(
                bank_h > lo + 0.05 && bank_h < hi - 0.05,
                "mid-bank {bank_h:.3} should blend smoothly between {lo:.3} and {hi:.3}"
            );
        }

        // Far tip fades smoothly back to natural terrain past `length_m + 6.0 m`.
        let end_dir_len = s_end.tangent[0].hypot(s_end.tangent[2]).max(1.0e-5);
        let etx = s_end.tangent[0] / end_dir_len;
        let etz = s_end.tangent[2] / end_dir_len;
        let past_x = s_end.position[0] + etx * (crate::BRANCH_TIP_FADE_HALF_M + 1.0);
        let past_z = s_end.position[2] + etz * (crate::BRANCH_TIP_FADE_HALF_M + 1.0);
        assert!(
            (graded.height(past_x, past_z) - plain.height(past_x, past_z)).abs() < 1.0e-4,
            "past length_m + 6.0 m must match natural terrain"
        );

        // Accurate branch_road_distance(x, z) for scatter clearance.
        assert!(
            graded.branch_road_distance(mid.position[0], mid.position[2]) < 1.0e-3,
            "centerline distance should be ~0"
        );
        let off_x = mid.position[0] + mid.right_xz[0] * 6.0;
        let off_z = mid.position[2] + mid.right_xz[1] * 6.0;
        let off_dist = graded.branch_road_distance(off_x, off_z);
        assert!(
            (off_dist - 6.0).abs() < 0.15,
            "expected ~6.0 m perpendicular distance, got {off_dist:.3}"
        );
        let tip10_x = s_end.position[0] + etx * 10.0;
        let tip10_z = s_end.position[2] + etz * 10.0;
        let tip10_dist = graded.branch_road_distance(tip10_x, tip10_z);
        assert!(
            (tip10_dist - 10.0).abs() < 0.15,
            "expected ~10.0 m past-tip distance, got {tip10_dist:.3}"
        );

        // Junction mouth furniture gap helper.
        assert!(!graded.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Right));
        assert!(graded.branch_road_clear_at_s(&course, 250.0, LandmarkSide::Left));
        assert!(graded.branch_road_clear_at_s(&course, 220.0, LandmarkSide::Right));
        assert!(graded.branch_road_clear_at_s(&course, 280.0, LandmarkSide::Right));
    }

    #[test]
    fn branch_road_reversed_course_produces_exact_same_3d_world_geometry() {
        use std::str::FromStr;

        // Closed stadium loop with two branch roads (an acute Right fork and a 90° Left spur).
        let doc = r#"{
            "name": "Branch Reverse Loop",
            "closed": true,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": 120.0, "angle_rad": 3.141592653589793},
                {"type": "line", "length_m": 400.0},
                {"type": "arc", "radius_m": 120.0, "angle_rad": 3.141592653589793}
            ],
            "grade": [{"type": "hold", "length_m": 1553.9822368615505, "grade_pct": 0.0}],
            "branch_roads": [
                {
                    "at_m": 180.0,
                    "side": "right",
                    "angle_deg": 60.0,
                    "length_m": 80.0,
                    "width_m": 6.0,
                    "grade_pct": 4.0,
                    "closed_gate": true,
                    "label": "Pass Fork"
                },
                {
                    "at_m": 920.0,
                    "side": "left",
                    "angle_deg": 90.0,
                    "length_m": 65.0,
                    "width_m": 5.4,
                    "surface": "gravel",
                    "grade_pct": -5.0,
                    "label": "Valley Lane"
                }
            ]
        }"#;
        let fwd = Course::from_str(doc).expect("forward loop");
        let rev = fwd.reversed();
        assert_eq!(fwd.branch_roads().len(), 2);
        assert_eq!(rev.branch_roads().len(), 2);

        // Pure polylines must match bit-close in 3D world space for every branch.
        for fwd_branch in fwd.branch_roads() {
            let rev_branch = rev
                .branch_roads()
                .iter()
                .find(|b| b.label == fwd_branch.label)
                .expect("matching reversed branch");
            let poly_fwd = crate::branch_road_polyline(&fwd, fwd_branch);
            let poly_rev = crate::branch_road_polyline(&rev, rev_branch);
            assert_eq!(poly_fwd.samples.len(), poly_rev.samples.len());
            for (sf, sr) in poly_fwd.samples.iter().zip(&poly_rev.samples) {
                for axis in 0..3 {
                    assert!(
                        (sf.position[axis] - sr.position[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} pos[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.position[axis],
                        sr.position[axis]
                    );
                    assert!(
                        (sf.tangent[axis] - sr.tangent[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} tan[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.tangent[axis],
                        sr.tangent[axis]
                    );
                }
                for axis in 0..2 {
                    assert!(
                        (sf.right_xz[axis] - sr.right_xz[axis]).abs() < 1.0e-3,
                        "{:?} s={:.1} right[{axis}]: fwd {} vs rev {}",
                        fwd_branch.label,
                        sf.s_m,
                        sf.right_xz[axis],
                        sr.right_xz[axis]
                    );
                }
            }
        }

        // Field-graded polylines (including the terrain-blended final 35%) and queries
        // must also match in world space when built from the same world centerline.
        let mut raw_world = Vec::new();
        let n = 800_usize;
        for i in 0..=n {
            let d = fwd.length_m() * (i as f64 / n as f64);
            let p = fwd.position_at(d);
            raw_world.push([p[0], p[1] + 0.08, p[2]]);
        }
        let mut field_fwd = Field::new(&raw_world, 7);
        field_fwd.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field_fwd.set_branch_roads(&fwd);

        let mut field_rev = Field::new(&raw_world, 7);
        field_rev.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field_rev.set_branch_roads(&rev);

        for poly_fwd in field_fwd.branch_roads() {
            let poly_rev = field_rev
                .branch_roads()
                .iter()
                .find(|b| b.branch.label == poly_fwd.branch.label)
                .expect("matching field branch");
            for (sf, sr) in poly_fwd.samples.iter().zip(&poly_rev.samples) {
                for axis in 0..3 {
                    assert!(
                        (sf.position[axis] - sr.position[axis]).abs() < 1.0e-3,
                        "field {:?} s={:.1} pos[{axis}]: fwd {} vs rev {}",
                        poly_fwd.branch.label,
                        sf.s_m,
                        sf.position[axis],
                        sr.position[axis]
                    );
                }
                let hf = field_fwd.height(sf.position[0], sf.position[2]);
                let hr = field_rev.height(sf.position[0], sf.position[2]);
                assert!(
                    (hf - hr).abs() < 1.0e-3,
                    "field height mismatch along {:?} at s={:.1}: {hf:.4} vs {hr:.4}",
                    poly_fwd.branch.label,
                    sf.s_m
                );
                let df = field_fwd.branch_road_distance(sf.position[0] + 4.0, sf.position[2] - 3.0);
                let dr = field_rev.branch_road_distance(sf.position[0] + 4.0, sf.position[2] - 3.0);
                assert!(
                    (df - dr).abs() < 1.0e-3,
                    "branch_road_distance mismatch: {df:.4} vs {dr:.4}"
                );
            }
        }

        // Furniture clearance helper agrees between forward and reversed travel order.
        let lap = fwd.length_m();
        for &anchor in &[180.0_f64, 920.0] {
            for offset in -25..=25 {
                let s_fwd = (anchor + offset as f64).rem_euclid(lap);
                let s_rev = (lap - s_fwd).rem_euclid(lap);
                for side in [LandmarkSide::Left, LandmarkSide::Right] {
                    assert_eq!(
                        field_fwd.branch_road_clear_at_s(&fwd, s_fwd, side),
                        field_rev.branch_road_clear_at_s(&rev, s_rev, side.flipped()),
                        "clear_at_s mismatch at fwd s={s_fwd:.1} side={side:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn branch_road_tail_blends_into_natural_ground_and_refreshes_after_relief() {
        use std::str::FromStr;

        let doc = r#"{
            "name": "Branch Tail Blend Test",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 400.0}],
            "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 0.0}],
            "zones": [
                {"id": "valley_wall", "start_m": 0.0, "end_m": 400.0, "cut_side": "right"}
            ],
            "branch_roads": [
                {
                    "at_m": 200.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 80.0,
                    "width_m": 5.8,
                    "grade_pct": 0.0
                }
            ]
        }"#;
        let course = Course::from_str(doc).expect("tail blend course");
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d <= course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }

        // Calling set_branch_roads BEFORE use_relief must match calling it AFTER use_relief.
        let mut before = Field::new(&raw, 7);
        before.set_course_zones(&course);
        before.set_branch_roads(&course);
        before.use_relief_reach(Theme::builtin().relief, 7, 512.0);

        let mut after = Field::new(&raw, 7);
        after.set_course_zones(&course);
        after.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        after.set_branch_roads(&course);

        let pb = &before.branch_roads()[0];
        let pa = &after.branch_roads()[0];
        assert_eq!(pb.samples.len(), pa.samples.len());
        for (sb, sa) in pb.samples.iter().zip(&pa.samples) {
            assert!(
                (sb.position[1] - sa.position[1]).abs() < 1.0e-3,
                "order sensitivity at s={:.1}: before {} vs after {}",
                sb.s_m,
                sb.position[1],
                sa.position[1]
            );
        }

        // At s = length_m, the blended tail has moved away from the flat nominal 0 m grade
        // toward the rising natural right-side hillside rather than leaving a sheer cliff.
        let end = pa.sample_at(pa.branch.length_m);
        let nominal_end_y = end.nominal_y;
        assert!(
            end.position[1] > nominal_end_y + 1.0,
            "expected tail elevation ({:.2}) to rise toward right hillside above nominal ({nominal_end_y:.2})",
            end.position[1]
        );
    }
}
