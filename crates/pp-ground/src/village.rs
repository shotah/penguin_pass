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
        self.rebuild_river_state();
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
        let road_keep = crate::protect::pad_road_keep(self.road_segment_distance(x, z));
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

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::{Course, CourseRiver, RiverPoint};
    use pp_theme::{Relief, Theme};

    fn relief_without_valley_floor() -> Relief {
        let mut r = Theme::builtin().relief.clone();
        r.valley_floor_m = None;
        r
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
            valley_width_m: 0.0,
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

        let relief = relief_without_valley_floor();
        let mut town = Field::new(&raw, 4);
        town.set_course_zones(&course);
        town.use_relief_reach(relief.clone(), 4, 512.0);
        town.set_rivers(vec![river]);

        let mut hills = Field::new(&raw, 4);
        hills.set_course_zones(&cut_only);
        hills.use_relief_reach(relief, 4, 512.0);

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
}
