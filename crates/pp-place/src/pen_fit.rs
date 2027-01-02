//! Keep a whole fenced pen outside the road corridor.

use pp_course::Course;
use pp_ground::Field;

use crate::kits::{KitOp, LandmarkKit};
use crate::landmark_layout::{
    ROAD_CORRIDOR_CLEARANCE_M, child_clears_road_with, child_world_xz, landmark_prop_water_allowed,
};
use crate::landmarks::PlacedLandmark;

/// Length of one `pp_fence` tile, metres.
const FENCE_TILE_M: f32 = 4.0;
/// Half a tile plus a little slack over the manifest `footprint_radius_m`.
const FENCE_TILE_RADIUS_M: f32 = FENCE_TILE_M * 0.5 + 0.25;
/// Farthest a pen may move away from the road to fit, metres.
const PEN_MAX_SHIFT_M: u8 = 30;
/// River clearance for a moved pen, metres.
const PEN_RIVER_MARGIN_M: f32 = 1.0;

impl LandmarkKit {
    /// Turn and shift `site` so every tile of this kit's `fence_pen` clears the
    /// road corridor and the pen spawns closed.
    ///
    /// A site that already fits, a kit without a pen, and a site with no dry
    /// spot in reach stay where they are. Otherwise the pen takes the smallest
    /// shift away from the road, preferring to face it with local `-Z` as
    /// authored pins do.
    pub fn fit_pen_off_road(&self, course: &Course, field: &Field, site: &mut PlacedLandmark) {
        let joints = self.pen_joints();
        let clearance_m = self.clearance_m.unwrap_or(ROAD_CORRIDOR_CLEARANCE_M);
        let clears = |probe: &PlacedLandmark| {
            joints.iter().all(|&(lx, lz)| {
                let (wx, wz) = child_world_xz(probe, lx, lz);
                child_clears_road_with(field, wx, wz, clearance_m, FENCE_TILE_RADIUS_M)
            })
        };
        if self.spans_road || clears(site) {
            return;
        }
        let at = course.position_at(site.distance_m);
        let (dx, dz) = (site.x - at[0], site.z - at[2]);
        let len = dx.hypot(dz);
        if len < 1.0e-3 {
            return;
        }
        let (out_x, out_z) = (dx / len, dz / len);
        let facing_road = out_x.atan2(out_z);
        let dry = |probe: &PlacedLandmark| {
            joints.iter().chain([&(0.0, 0.0)]).all(|&(lx, lz)| {
                let (wx, wz) = child_world_xz(probe, lx, lz);
                !field.is_in_river(wx, wz, PEN_RIVER_MARGIN_M)
                    && landmark_prop_water_allowed(field, "pp_fence", field.height(wx, wz))
            })
        };
        let mut probe = site.clone();
        for shift in 0..=PEN_MAX_SHIFT_M {
            probe.x = site.x + out_x * f32::from(shift);
            probe.z = site.z + out_z * f32::from(shift);
            for yaw in [facing_road, site.yaw] {
                probe.yaw = yaw;
                if clears(&probe) && dry(&probe) {
                    probe.ground_y = field.height(probe.x, probe.z);
                    probe.pad = site
                        .pad
                        .map(|(_, _, radius, _)| (probe.x, probe.z, radius, probe.ground_y));
                    *site = probe;
                    return;
                }
            }
        }
    }

    /// Site-local corners and tile joints around every `fence_pen` in this kit.
    fn pen_joints(&self) -> Vec<(f32, f32)> {
        let mut joints = Vec::new();
        for op in &self.ops {
            let KitOp::FencePen { cols, rows, .. } = *op else {
                continue;
            };
            let half_w = cols as f32 * FENCE_TILE_M * 0.5;
            let half_d = rows as f32 * FENCE_TILE_M * 0.5;
            for col in 0..=cols {
                let x = -half_w + col as f32 * FENCE_TILE_M;
                joints.extend([(x, -half_d), (x, half_d)]);
            }
            for row in 1..rows {
                let z = -half_d + row as f32 * FENCE_TILE_M;
                joints.extend([(-half_w, z), (half_w, z)]);
            }
        }
        joints
    }
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use super::*;
    use crate::kits::KitLibrary;
    use crate::landmarks::{LandmarkRequest, SiteKind, place_landmarks};

    fn library() -> KitLibrary {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/kits");
        KitLibrary::load_dir(&dir).expect("godot/kits")
    }

    fn field_for(course: &Course) -> Field {
        let steps = (course.length_m() / 2.0) as usize;
        let raw: Vec<[f32; 3]> = (0..=steps)
            .map(|i| course.position_at(i as f64 * 2.0))
            .collect();
        let mut field = Field::new(&raw, 1);
        field.set_branch_roads(course);
        field
    }

    fn nearest_fence_m(kit: &LandmarkKit, field: &Field, site: &PlacedLandmark) -> f32 {
        kit.pen_joints()
            .into_iter()
            .map(|(lx, lz)| {
                let (wx, wz) = child_world_xz(site, lx, lz);
                field.road_segment_distance(wx, wz)
            })
            .fold(f32::INFINITY, f32::min)
    }

    fn assert_closed(kit: &LandmarkKit, field: &Field, site: &PlacedLandmark) {
        for (lx, lz) in kit.pen_joints() {
            let (wx, wz) = child_world_xz(site, lx, lz);
            assert!(
                child_clears_road_with(field, wx, wz, ROAD_CORRIDOR_CLEARANCE_M, 2.01),
                "{} pen at {:.0} m loses fence at local ({lx}, {lz})",
                site.id,
                site.distance_m
            );
        }
    }

    #[test]
    fn pens_on_shipped_courses_keep_every_fence_tile() {
        let kits = library();
        let request = |id: &str, road_m: f32, site| LandmarkRequest {
            id: id.to_owned(),
            footprint_m: 12.0,
            road_m,
            site,
            rarity: 1.0,
            spans_road: false,
        };
        let requests = [
            request("animals", 20.0, SiteKind::Straight),
            request("herd", 24.0, SiteKind::Roadside),
            request("pasture", 18.0, SiteKind::Roadside),
        ];
        let mut refitted = 0;
        for course in [Course::penguin_pass(), Course::millbrook_crossing()] {
            let field = field_for(&course);
            for mut site in place_landmarks(&course, 1, &requests, &field) {
                let Some(kit) = kits.get(&site.id) else {
                    continue;
                };
                if kit.pen_joints().is_empty() {
                    continue;
                }
                let before = site.clone();
                kit.fit_pen_off_road(&course, &field, &mut site);
                assert_closed(kit, &field, &site);
                if nearest_fence_m(kit, &field, &before) < ROAD_CORRIDOR_CLEARANCE_M + 2.0 {
                    refitted += 1;
                }
                let fitted = site.clone();
                kit.fit_pen_off_road(&course, &field, &mut site);
                assert_eq!(
                    (site.x, site.z, site.yaw),
                    (fitted.x, fitted.z, fitted.yaw),
                    "a pen that fits stays put"
                );
            }
        }
        assert!(refitted > 0, "test needs a pen that crowded the road");
    }

    #[test]
    fn moved_pen_takes_its_pad_along() {
        let kits = library();
        let kit = kits.get("pasture").expect("pasture");
        let course = Course::penguin_pass();
        let field = field_for(&course);
        let mut site = place_landmarks(&course, 1, &[], &field)
            .into_iter()
            .find(|site| site.id == "pasture")
            .expect("pinned pasture");
        let at = course.position_at(site.distance_m);
        site.x = at[0] + (site.x - at[0]) * 0.6;
        site.z = at[2] + (site.z - at[2]) * 0.6;
        site.pad = Some((site.x, site.z, 10.0, 0.0));
        let before = (site.x, site.z);
        kit.fit_pen_off_road(&course, &field, &mut site);
        assert_ne!((site.x, site.z), before);
        assert_closed(kit, &field, &site);
        assert_eq!(site.pad, Some((site.x, site.z, 10.0, site.ground_y)));
    }
}
