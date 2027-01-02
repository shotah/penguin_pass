//! The ground height the meshes and the scatter share.
//!
//! Near the centreline this is the exact relief formula. Further out it fades
//! to one baked surface. Every detail level calls [`Field::height`], so a
//! vertex cannot sit on a different formula from its neighbour.

use crate::relief::{self, Relief};
use crate::roadbed::RoadIndex;
use pp_course::CourseRiver;
use pp_theme::Theme;

pub(crate) use crate::zones::build_auto_zone_grid;

use crate::branch::BranchRoadPolyline;

const CORRIDOR_HALF_M: f64 = 288.0;
const GRID_PAD_M: f32 = 360.0;
pub(crate) const GRID_CELL_M: f32 = 8.0;
const FAR_GRID_M: f32 = 48.0;
const FAR_PAD_M: f32 = 1_400.0;
const FAR_REACH_M: f32 = 5_600.0;
/// Within this distance of the centreline the ground is the exact formula.
const EXACT_NEAR_M: f32 = 96.0;
/// Past this distance the ground is the baked surface alone.
const EXACT_FAR_M: f32 = 192.0;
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
pub(crate) struct NotchMeta {
    pub(crate) drop_m: f32,
    pub(crate) is_viaduct_gorge: bool,
    pub(crate) deck_floor_half_m: f32,
    pub(crate) canyon_floor_half_m: f32,
    pub(crate) canyon_extra_m: f32,
    pub(crate) phase: f32,
    pub(crate) max_radius_sq: f32,
}

/// Exact facade frame for one entrance or exit mouth of a rock tunnel.
#[derive(Clone, Copy, Debug)]
pub struct TunnelPortal {
    /// Horizontal east coordinate of the portal front facade (`start_m` / `end_m`), metres.
    pub x: f32,
    /// Horizontal north coordinate of the portal front facade, metres.
    pub z: f32,
    /// Unit horizontal vector pointing outward from the tunnel into the open approach.
    pub out_x: f32,
    /// Unit horizontal vector pointing outward from the tunnel into the open approach.
    pub out_z: f32,
    /// Roadbed elevation (`at[1] - ROAD_BED_CLEARANCE_M`) at the portal facade, metres.
    pub road_y: f32,
    /// Road grade along `(out_x, out_z)` (`dy / d_along_out`) at the portal facade.
    pub slope_out_y: f32,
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
    /// Exact entrance and exit facade frames for a rock tunnel (`cliff_side == 0`).
    /// When `None`, frames are synthesized symmetrically from the midpoint and `half_length_m`.
    pub portals: Option<[TunnelPortal; 2]>,
}

impl GalleryMound {
    /// Entrance and exit portal facade frames for a rock tunnel.
    #[must_use]
    pub fn resolved_portals(&self) -> [TunnelPortal; 2] {
        if let Some(portals) = self.portals {
            return portals;
        }
        // Legacy/test fallback: `half_length_m` sits 3.5 m inside the portal facade.
        let facade_half = self.half_length_m + 3.5;
        let entrance = TunnelPortal {
            x: self.x - self.dir_x * facade_half,
            z: self.z - self.dir_z * facade_half,
            out_x: -self.dir_x,
            out_z: -self.dir_z,
            road_y: self.base_y - facade_half * self.slope_y,
            slope_out_y: -self.slope_y,
        };
        let exit = TunnelPortal {
            x: self.x + self.dir_x * facade_half,
            z: self.z + self.dir_z * facade_half,
            out_x: self.dir_x,
            out_z: self.dir_z,
            road_y: self.base_y + facade_half * self.slope_y,
            slope_out_y: self.slope_y,
        };
        [entrance, exit]
    }
}

/// Designed heightfield cliff face (course JSON `cliffs`).
///
/// A cliff is a steep slope on [`Field::height`], not a vertical mesh.
/// The face runs from [`Self::toe_m`] to [`Self::crest_m`] and never exceeds
/// [`Self::slope_limit`]. Authored `pp_cliff_*` crease meshes stay separate.
#[derive(Clone, Debug)]
pub struct Cliff {
    /// Centre of the face on the horizontal plane.
    pub x: f32,
    /// Centre north coordinate.
    pub z: f32,
    /// Unit road forward X.
    pub dir_x: f32,
    /// Unit road forward Z.
    pub dir_z: f32,
    /// Road elevation at centre, metres.
    pub base_y: f32,
    /// Road grade (`dy / d_along`) so the face follows road pitch.
    pub slope_y: f32,
    /// Half length along the road.
    pub half_length_m: f32,
    /// `0` = both sides,
    /// `-1` = left cliff only,
    /// `+1` = right cliff only.
    pub cliff_side: i8,
    /// Lateral distance where the face starts rising, metres.
    pub toe_m: f32,
    /// Lateral distance of the crest, metres.
    pub crest_m: f32,
    /// Crest height above [`Self::base_y`] at full envelope strength, metres.
    pub crest_height_m: f32,
    /// Maximum face slope as rise/run.
    pub slope_limit: f32,
    /// Lateral fade past the crest back to natural ground, metres.
    pub fade_m: f32,
    /// Road `[x, z]` samples along the authored face. Empty falls back to the
    /// straight centre axis used by unit tests.
    pub span_xz: Vec<[f32; 2]>,
}

/// Designed heightfield slope face (tests and future authored `slopes`).
///
/// Uses the same face math as [`Cliff`] via [`Field::slope`]. Course JSON has no
/// `slopes` array today; [`Field::set_slopes`] stays empty on shipped loops.
#[derive(Clone, Debug)]
pub struct Slope {
    /// Centre of the face on the horizontal plane.
    pub x: f32,
    /// Centre north coordinate.
    pub z: f32,
    /// Unit road forward X.
    pub dir_x: f32,
    /// Unit road forward Z.
    pub dir_z: f32,
    /// Road elevation at centre, metres.
    pub base_y: f32,
    /// Road grade (`dy / d_along`) so the face follows road pitch.
    pub slope_y: f32,
    /// Half length along the road.
    pub half_length_m: f32,
    /// `0` = both sides,
    /// `-1` = left cliff only,
    /// `+1` = right cliff only.
    pub cliff_side: i8,
    /// Lateral distance where the face starts rising, metres.
    pub toe_m: f32,
    /// Lateral distance of the crest, metres.
    pub crest_m: f32,
    /// Crest height above [`Self::base_y`] at full envelope strength, metres.
    pub crest_height_m: f32,
    /// Maximum face slope as rise/run.
    pub slope_limit: f32,
    /// Lateral fade past the crest back to natural ground, metres.
    pub fade_m: f32,
    /// Road `[x, z]` samples along the authored face. Empty falls back to the
    /// straight centre axis used by unit tests.
    pub span_xz: Vec<[f32; 2]>,
}

/// Course samples arranged so a chunk can ask "how far is the road?" on its own.
pub struct Field {
    pub(crate) origin_x: f32,
    pub(crate) origin_z: f32,
    pub(crate) cell: f32,
    pub(crate) nx: i32,
    pub(crate) nz: i32,
    pub(crate) dist: Vec<f32>,
    pub(crate) road_y: Vec<f32>,
    pub(crate) roads: RoadIndex,
    pub(crate) corridor: Vec<(i32, i32)>,
    pub(crate) span_min_x: f32,
    pub(crate) span_max_x: f32,
    pub(crate) span_min_z: f32,
    pub(crate) span_max_z: f32,
    pub(crate) relief: Relief,
    pub(crate) relief_seed: u32,
    pub(crate) far_origin_x: f32,
    pub(crate) far_origin_z: f32,
    pub(crate) far_cell: f32,
    pub(crate) far_nx: i32,
    pub(crate) far_nz: i32,
    pub(crate) far_dist: Vec<f32>,
    pub(crate) far_y: Vec<f32>,
    pub(crate) datum_y: f32,
    pub(crate) surface_origin_x: f32,
    pub(crate) surface_origin_z: f32,
    pub(crate) surface_cell: f32,
    pub(crate) surface_nx: i32,
    pub(crate) surface_nz: i32,
    pub(crate) surface: Vec<f32>,
    pub(crate) snow_line: f32,
    /// Flat pads for landmarks, `(x, z, radius_m, height_m)`.
    pub(crate) pads: Vec<(f32, f32, f32, f32)>,
    pub(crate) notches: Vec<GroundNotch>,
    pub(crate) notch_meta: Vec<NotchMeta>,
    pub(crate) rivers: Vec<CourseRiver>,
    pub(crate) resolved_rivers: Vec<CourseRiver>,
    pub(crate) river_bounds: Vec<[f32; 4]>,
    pub(crate) water_table_y: Option<f32>,
    pub(crate) gallery_mounds: Vec<GalleryMound>,
    pub(crate) cliffs: Vec<Cliff>,
    pub(crate) cliff_bounds: Vec<[f32; 4]>,
    pub(crate) slopes: Vec<Slope>,
    pub(crate) branch_roads: Vec<BranchRoadPolyline>,
    pub(crate) bias_nx: i32,
    pub(crate) bias_nz: i32,
    pub(crate) cut_bias: Vec<f32>,
    pub(crate) fjord_basin: Vec<f32>,
    pub(crate) fjord_basin_water_y: Option<f32>,
    pub(crate) playa_basin: Vec<f32>,
    pub(crate) playa_basin_y: Option<f32>,
    pub(crate) harbour_basin: Vec<f32>,
    pub(crate) harbour_basin_water_y: Option<f32>,
    pub(crate) has_explicit_zones: bool,
    pub(crate) terrace_nx: i32,
    pub(crate) terrace_nz: i32,
    pub(crate) village_terrace: Vec<f32>,
    pub(crate) baked_reach_m: Option<f32>,
    pub(crate) trough: Option<std::sync::Arc<crate::TroughGround>>,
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
        let corridor = crate::corridor::chunks_along_polyline(&polyline, CORRIDOR_HALF_M);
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
            resolved_rivers: Vec::new(),
            river_bounds: Vec::new(),
            water_table_y: None,
            gallery_mounds: Vec::new(),
            cliffs: Vec::new(),
            cliff_bounds: Vec::new(),
            slopes: Vec::new(),
            branch_roads: Vec::new(),
            bias_nx: 0,
            bias_nz: 0,
            cut_bias: Vec::new(),
            fjord_basin: Vec::new(),
            fjord_basin_water_y: None,
            playa_basin: Vec::new(),
            playa_basin_y: None,
            harbour_basin: Vec::new(),
            harbour_basin_water_y: None,
            has_explicit_zones: false,
            terrace_nx: 0,
            terrace_nz: 0,
            village_terrace: Vec::new(),
            baked_reach_m: None,
            trough: None,
        };
        field.bake_cut_bias_grid(&auto_grid);
        field
    }

    /// Camber per centreline sample (`bank_rad`), matched to ribbon samples in length.
    pub fn set_road_banks(&mut self, bank_rad: &[f32]) {
        self.roads.set_banks(bank_rad);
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
        let reach_m = if self.trough.is_some() {
            reach_m.min(400.0)
        } else {
            reach_m
        };
        self.relief = relief;
        self.relief_seed = seed;
        self.baked_reach_m = Some(reach_m);
        self.bake_surface(reach_m);
        self.rebuild_river_state();
        self.refresh_branch_road_elevations();
    }

    /// Override the snow line after a bake. Closed courses keep the value from
    /// the baked height range; endless streaming sets the theme relief line.
    pub fn set_snow_line(&mut self, meters: f32) {
        self.snow_line = meters;
    }

    pub(crate) fn bake_surface(&mut self, reach: f32) {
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
                let h = self.relief_height(x, z);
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

    /// Exact ground formula with every earth operator, before the far bake fade.
    ///
    /// Near the road this matches [`Self::height`]. Farther out [`Self::height`]
    /// fades the relief base to the coarse bake, then applies the same operators.
    #[must_use]
    pub fn height_exact(&self, x: f32, z: f32) -> f32 {
        if let Some(ground) = &self.trough {
            return self.with_branch_roads(x, z, self.trough_height(ground, x, z));
        }
        let carved = self.with_rivers(x, z, self.with_pads(x, z, self.relief_height(x, z)));
        let stacked = self.with_gallery_mounds(x, z, self.with_notches(x, z, carved));
        let stacked = self.with_cliffs(x, z, stacked);
        let stacked = self.with_slopes(x, z, stacked);
        let capped = self.with_portal_collar_cap(x, z, stacked);
        self.with_branch_roads(x, z, capped)
    }

    pub(crate) fn relief_height(&self, x: f32, z: f32) -> f32 {
        if let Some(ground) = &self.trough {
            return ground.height(x, z, 0.0);
        }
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
        let terraced = self.with_village_terrace(x, z, dist, road_y, height);
        let fjorded = self.with_fjord_basin(x, z, dist, road_y, terraced);
        let playad = self.with_playa_basin(x, z, dist, road_y, fjorded);
        self.with_harbour_basin(x, z, dist, road_y, playad)
    }

    /// Pre-road procedural height at `(x, z)`.
    ///
    /// Theme [`Relief`], [`Self::relief_seed`], and zone [`cut_bias`](crate::zones) only.
    /// Vertical zero is [`relief::BASE_MAP_DATUM_M`], not centreline sample Y or
    /// [`Self::datum_y`]. Rivers, pads, notches, gallery mounds, cliffs, branch
    /// roads, slope faces, village terrace, and the road bed stay on live [`Self::height`].
    #[must_use]
    pub fn base_map_height(&self, x: f32, z: f32) -> f32 {
        if let Some(ground) = &self.trough {
            return ground.land().height(x, z);
        }
        let dist = self.road(x, z).0;
        let cut_bias = self.cut_bias_at(x, z, dist);
        relief::base_map_height_directed(x, z, &self.relief, self.relief_seed, cut_bias)
    }

    pub(crate) fn road_inputs(&self, x: f32, z: f32) -> (f32, f32, f32) {
        // On the paved ribbon, nearest-segment height must drive relief. A
        // Gaussian blend can leap a rock-tunnel interior roadbed gap and raise
        // the open portal approach above the riding surface.
        let (near_dist, near_y) = self.road(x, z);
        if near_dist <= relief::FLAT_M {
            let mut road_y = near_y;
            if near_dist <= 18.0 {
                road_y += self.roads.bank_height_offset(x, z);
            }
            return (near_dist, road_y, road_y);
        }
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

    pub(crate) fn pre_river_height(&self, x: f32, z: f32) -> f32 {
        let base = if self.baked_reach_m.is_none() {
            self.relief_height(x, z)
        } else if self.road(x, z).0 > EXACT_FAR_M + 16.0 {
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
        self.with_pads(x, z, base)
    }

    pub(crate) fn height_before_branch_roads(&self, x: f32, z: f32) -> f32 {
        if let Some(ground) = &self.trough {
            return self.trough_height(ground, x, z);
        }
        let carved = self.with_rivers(x, z, self.pre_river_height(x, z));
        let stacked = self.with_gallery_mounds(x, z, self.with_notches(x, z, carved));
        let stacked = self.with_cliffs(x, z, stacked);
        let stacked = self.with_slopes(x, z, stacked);
        self.with_portal_collar_cap(x, z, stacked)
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
    use crate::ground;
    use pp_course::Course;
    use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
    use pp_theme::Theme;
    use std::time::Instant;

    use crate::field_test_support::assert_bed;

    fn polyline_field(y: f32) -> Field {
        let samples = vec![[0.0_f32, y, 0.0], [800.0, y, 0.0], [1_600.0, y, 400.0]];
        let mut field = Field::new(&samples, 5);
        field.use_relief(Theme::builtin().relief, 11);
        field
    }

    #[test]
    fn base_map_height_is_deterministic_and_finite() {
        let field = polyline_field(120.0);
        for (x, z) in [(120.0, 45.0), (800.0, 220.0), (-50.0, 300.0)] {
            let once = field.base_map_height(x, z);
            let again = field.base_map_height(x, z);
            assert_eq!(once.to_bits(), again.to_bits(), "({x}, {z})");
            assert!(once.is_finite(), "({x}, {z})");
        }
    }

    #[test]
    fn base_map_height_ignores_centreline_sample_y() {
        let low = polyline_field(40.0);
        let high = polyline_field(880.0);
        for (x, z) in [(200.0, -80.0), (400.0, 40.0), (1_200.0, 200.0)] {
            assert_eq!(
                low.base_map_height(x, z).to_bits(),
                high.base_map_height(x, z).to_bits(),
                "base map at ({x}, {z})"
            );
            let live_delta = (low.height(x, z) - high.height(x, z)).abs();
            assert!(
                live_delta > 0.5,
                "live height should differ at ({x}, {z}), delta {live_delta}"
            );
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

    fn rock_tunnel_interior_distance(course: &Course, distance_m: f64) -> bool {
        const PORTAL_MARGIN_M: f64 = 3.0;
        course.galleries().iter().any(|gallery| {
            if gallery.kind != pp_course::GalleryKind::RockTunnel {
                return false;
            }
            let interior_start = gallery.start_m + PORTAL_MARGIN_M;
            let interior_end = gallery.start_m + gallery.length_m - PORTAL_MARGIN_M;
            distance_m > interior_start && distance_m < interior_end
        })
    }

    fn filtered_rock_tunnel_roadbed_samples(course: &Course, step_m: f64) -> Vec<[f32; 3]> {
        let mut raw = Vec::new();
        let mut d = 0.0;
        while d < course.length_m() {
            if !rock_tunnel_interior_distance(course, d) {
                let pos = course.position_at(d);
                raw.push([pos[0], pos[1], pos[2]]);
            }
            d += step_m;
        }
        raw
    }

    #[test]
    fn rock_tunnel_filtered_roadbed_keeps_portal_approach_at_carriageway_height() {
        const TOL_M: f32 = 0.15;
        const CARRIAGEWAY_HALF_M: f32 = 2.4;
        let course = Course::penguin_pass();
        let raw = filtered_rock_tunnel_roadbed_samples(&course, 4.0);
        let mut field = Field::new(&raw, 7);
        field.set_course_zones(&course);
        field.use_relief_reach(Theme::builtin().relief, 7, 512.0);
        field.set_gallery_mounds({
            let mid_m = 11075.0 + 64.0 * 0.5;
            let at = course.position_at(mid_m);
            let tangent = course.tangent_at(mid_m);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            vec![GalleryMound {
                x: at[0],
                z: at[2],
                dir_x: tangent[0] / horiz,
                dir_z: tangent[2] / horiz,
                base_y: at[1] - relief::ROAD_BED_CLEARANCE_M,
                slope_y: tangent[1] / horiz,
                half_length_m: (64.0_f32 * 0.5 - 3.5).max(8.0),
                cliff_side: 0,
                peak_height_m: 13.5,
                portals: None,
            }]
        });
        let tunnel_start = 11075.0;
        let mut distance = tunnel_start - 16.0;
        while distance < tunnel_start + 1.0 {
            let pos = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            let right_x = -tangent[2] / horiz;
            let right_z = tangent[0] / horiz;
            for lat in [0.0_f32, -CARRIAGEWAY_HALF_M, CARRIAGEWAY_HALF_M] {
                let wx = pos[0] + right_x * lat;
                let wz = pos[2] + right_z * lat;
                let ground = field.height(wx, wz);
                let (_, road_y) = field.road(wx, wz);
                assert!(
                    ground <= road_y + TOL_M,
                    "open portal approach at {distance:.0} m, lateral {lat:.1} m: terrain {:.3} m above road ({ground:.3} vs {road_y:.3})",
                    ground - road_y
                );
            }
            distance += 4.0;
        }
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
}
