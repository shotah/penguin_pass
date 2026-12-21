//! Village-lane terrace flattening and landmark pads on [`Field`](crate::Field).

use pp_course::{Course, ZoneEnclosure};

use crate::Field;
use crate::relief;
use crate::zones::{BIAS_CELL_M, BIAS_GRID_STRIDE, CutZoneSample, ZONE_STEP_M, ZoneSpatialGrid};

/// Along-track fade length at `VillageLane` zone boundaries, metres.
pub(crate) const VILLAGE_LANE_FADE_M: f64 = 30.0;
/// Inside this road distance the village terrace leaves the carriageway alone, metres.
pub(crate) const VILLAGE_TERRACE_INNER_M: f32 = 4.0;
/// Full town-building shelf flattening out to this road distance, metres.
pub(crate) const VILLAGE_TERRACE_FULL_M: f32 = 24.0;
/// Outside blend back to natural relief ends here, metres.
pub(crate) const VILLAGE_TERRACE_OUTER_M: f32 = 38.0;
/// Pad effect is zero inside this road distance (paved ribbon + margin), metres.
pub(crate) const PAD_ROAD_KEEP_START_M: f32 = 4.2;
/// Pad effect reaches full strength beyond this road distance, metres.
pub(crate) const PAD_ROAD_KEEP_END_M: f32 = 6.2;
impl Field {
    fn clear_village_terrace_grid(&mut self) {
        self.terrace_nx = 0;
        self.terrace_nz = 0;
        self.village_terrace.clear();
    }

    pub(crate) fn rebuild_village_terrace_grid(&mut self, course: &Course) {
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
    /// Level small pads into the ground. A pad never changes the road bed:
    /// pad strength Hermite-fades from zero within 4.2 m of the centreline to
    /// full beyond 6.2 m so snug town plazas can sit on level ground.
    pub fn set_pads(&mut self, pads: Vec<(f32, f32, f32, f32)>) {
        self.pads = pads;
        self.refresh_branch_road_elevations();
    }
    pub(crate) fn with_village_terrace(
        &self,
        x: f32,
        z: f32,
        dist: f32,
        road_y: f32,
        height: f32,
    ) -> f32 {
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
    pub(crate) fn with_pads(&self, x: f32, z: f32, height: f32) -> f32 {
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
