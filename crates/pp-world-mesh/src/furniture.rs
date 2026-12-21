//! Roadside furniture, posts, and zone barrier queries.

use pp_course::{Course, CourseZone, CutSide, LandmarkSide, RoadFurniture, ZoneEnclosure};
use pp_world::{Field, PlacedLandmark};

use crate::gallery::in_gallery_road_corridor;
use crate::types::{PreparedFurniture, PreparedPost};

fn landmark_spans_road(id: &str) -> bool {
    matches!(id, "arch" | "bunting" | "sandstone_arch")
}

pub(crate) fn furniture_lateral_sides(zone: &CourseZone) -> (bool, bool) {
    match zone.furniture {
        RoadFurniture::Guardrail | RoadFurniture::None => (false, false),
        RoadFurniture::TownLamps | RoadFurniture::QuayWall => (true, true),
        RoadFurniture::SnowPoles => match zone.enclosure {
            ZoneEnclosure::OpenLeft => (true, false),
            ZoneEnclosure::OpenRight => (false, true),
            ZoneEnclosure::Open
            | ZoneEnclosure::VillageLane
            | ZoneEnclosure::ForestTunnel
            | ZoneEnclosure::CanyonCut => match zone.cut_side {
                CutSide::Right => (true, false),
                CutSide::Left | CutSide::None | CutSide::Both => (false, true),
            },
        },
        RoadFurniture::SnowFence => match zone.cut_side {
            CutSide::Left => (true, false),
            CutSide::Right => (false, true),
            CutSide::None | CutSide::Both => match zone.enclosure {
                ZoneEnclosure::OpenLeft => (false, true),
                ZoneEnclosure::OpenRight => (true, false),
                ZoneEnclosure::Open
                | ZoneEnclosure::VillageLane
                | ZoneEnclosure::ForestTunnel
                | ZoneEnclosure::CanyonCut => (false, true),
            },
        },
        RoadFurniture::StoneWall | RoadFurniture::WoodFence | RoadFurniture::Parapet => {
            match zone.enclosure {
                ZoneEnclosure::OpenLeft => (false, true),
                ZoneEnclosure::OpenRight => (true, false),
                ZoneEnclosure::Open
                | ZoneEnclosure::VillageLane
                | ZoneEnclosure::ForestTunnel
                | ZoneEnclosure::CanyonCut => (true, true),
            }
        }
    }
}

/// Returns `true` when the authored zone at `distance_m` places a solid roadside
/// barrier (`StoneWall`, `Parapet`, `WoodFence`, `QuayWall`, or `SnowFence`) on `side`.
///
/// Reused by both [`build_guard_rails_data`] (so guardrails never double-stack in front
/// of walls or fences) and roadside fan crowds (so spectators never spawn inside walls).
#[must_use]
pub fn zone_has_barrier_on_side(course: &Course, distance_m: f64, side: LandmarkSide) -> bool {
    let Some(zone) = course.zone_at(distance_m) else {
        return false;
    };
    if !matches!(
        zone.furniture,
        RoadFurniture::StoneWall
            | RoadFurniture::Parapet
            | RoadFurniture::WoodFence
            | RoadFurniture::QuayWall
            | RoadFurniture::SnowFence
    ) {
        return false;
    }
    let (left, right) = furniture_lateral_sides(&zone);
    match side {
        LandmarkSide::Left => left,
        LandmarkSide::Right => right,
        LandmarkSide::Vista | LandmarkSide::Span => left || right,
    }
}

struct FurnitureRun {
    prop_id: &'static str,
    step_m: f64,
    lateral_m: f32,
    scale: f32,
}

fn furniture_run(furniture: RoadFurniture) -> Option<FurnitureRun> {
    match furniture {
        RoadFurniture::None | RoadFurniture::Guardrail => None,
        RoadFurniture::StoneWall => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 6.0,
            lateral_m: 4.8,
            scale: 1.0,
        }),
        RoadFurniture::WoodFence => Some(FurnitureRun {
            prop_id: "pp_fence",
            step_m: 4.0,
            lateral_m: 4.9,
            scale: 1.0,
        }),
        RoadFurniture::Parapet => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 6.0,
            lateral_m: 4.7,
            scale: 1.0,
        }),
        RoadFurniture::QuayWall => Some(FurnitureRun {
            prop_id: "pp_stone_wall",
            step_m: 8.0,
            lateral_m: 5.0,
            scale: 1.0,
        }),
        RoadFurniture::TownLamps => Some(FurnitureRun {
            prop_id: "pp_street_lamp",
            step_m: 20.0,
            lateral_m: 4.3,
            scale: 1.0,
        }),
        RoadFurniture::SnowFence => Some(FurnitureRun {
            prop_id: "pp_snow_fence",
            step_m: 6.0,
            lateral_m: 7.8,
            scale: 1.0,
        }),
        RoadFurniture::SnowPoles => Some(FurnitureRun {
            prop_id: "pp_snow_pole_marker",
            step_m: 42.0,
            lateral_m: 3.95,
            scale: 0.65,
        }),
    }
}

fn inside_crossing_span(distance_m: f64, crossing_spans: &[(f64, f64)], margin_m: f64) -> bool {
    crossing_spans
        .iter()
        .any(|&(start, end)| distance_m >= start - margin_m && distance_m <= end + margin_m)
}

fn near_landmark_door(wx: f32, wz: f32, landmarks: &[PlacedLandmark]) -> bool {
    landmarks.iter().any(|site| {
        !landmark_spans_road(&site.id) && {
            let dx = wx - site.x;
            let dz = wz - site.z;
            dx * dx + dz * dz < 5.0_f32 * 5.0_f32
        }
    })
}

pub(crate) fn river_favors_right(
    field: &Field,
    at_x: f32,
    at_z: f32,
    right_x: f32,
    right_z: f32,
) -> bool {
    const RIVER_NEAR_M: f32 = 30.0;
    let probe = 8.0_f32;
    let dist_right = field.river_edge_distance_m(at_x + right_x * probe, at_z + right_z * probe);
    let dist_left = field.river_edge_distance_m(at_x - right_x * probe, at_z - right_z * probe);
    let near_river = match (dist_left, dist_right) {
        (Some(dl), Some(dr)) => dr.min(dl) <= RIVER_NEAR_M,
        (Some(d), None) | (None, Some(d)) => d <= RIVER_NEAR_M,
        (None, None) => false,
    };
    if !near_river && field.water_table_y().is_some() {
        let h_right = 0.5
            * (field.height(at_x + right_x * 24.0, at_z + right_z * 24.0)
                + field.height(at_x + right_x * 44.0, at_z + right_z * 44.0));
        let h_left = 0.5
            * (field.height(at_x - right_x * 24.0, at_z - right_z * 24.0)
                + field.height(at_x - right_x * 44.0, at_z - right_z * 44.0));
        return h_right <= h_left;
    }
    match (dist_left, dist_right) {
        (Some(dl), Some(dr)) => dr <= dl,
        (None, Some(_)) => true,
        (Some(_), None) => false,
        (None, None) => true,
    }
}

pub fn plan_zone_furniture(
    course: &Course,
    field: &Field,
    crossing_spans: &[(f64, f64)],
    landmarks: &[PlacedLandmark],
) -> Vec<PreparedFurniture> {
    let mut out = Vec::new();
    for zone in course.zones() {
        let Some(run) = furniture_run(zone.furniture) else {
            continue;
        };
        let (mut place_left, mut place_right) = furniture_lateral_sides(zone);
        if zone.furniture == RoadFurniture::QuayWall {
            place_left = true;
            place_right = true;
        }
        let mut distance = zone.start_m;
        let mut lamp_on_right = false;
        while distance < zone.end_m - 0.5 {
            if inside_crossing_span(distance, crossing_spans, 4.0)
                || in_gallery_road_corridor(course, distance, 4.0)
            {
                distance += run.step_m;
                continue;
            }
            let at = course.position_at(distance);
            let tangent = course.tangent_at(distance);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            let tx = tangent[0] / horiz;
            let tz = tangent[2] / horiz;
            let right_x = -tz;
            let right_z = tx;
            let default_yaw = (-right_x).atan2(-right_z);
            let mut sides = Vec::new();
            if zone.furniture == RoadFurniture::TownLamps {
                let sign = if lamp_on_right { 1.0_f32 } else { -1.0_f32 };
                lamp_on_right = !lamp_on_right;
                sides.push(sign);
            } else if zone.furniture == RoadFurniture::QuayWall {
                let on_right = river_favors_right(field, at[0], at[2], right_x, right_z);
                sides.push(if on_right { 1.0 } else { -1.0 });
            } else {
                if place_left {
                    sides.push(-1.0);
                }
                if place_right {
                    sides.push(1.0);
                }
            }
            for side in sides {
                let landmark_side = if side < 0.0 {
                    LandmarkSide::Left
                } else {
                    LandmarkSide::Right
                };
                if !field.branch_road_clear_at_s(course, distance, landmark_side) {
                    continue;
                }
                let wx = at[0] + right_x * run.lateral_m * side;
                let wz = at[2] + right_z * run.lateral_m * side;
                if near_landmark_door(wx, wz, landmarks) {
                    continue;
                }
                let in_water = field.is_in_river(wx, wz, 0.2);
                if in_water && zone.furniture != RoadFurniture::QuayWall {
                    continue;
                }
                if zone.furniture == RoadFurniture::QuayWall && field.is_in_river(wx, wz, -0.5) {
                    continue;
                }
                let yaw = match zone.furniture {
                    RoadFurniture::SnowFence => {
                        // `pp_snow_fence` chains its 6.0 m tile along local Z, with its
                        // slatted front face on local -X leaning 18 deg toward local +X.
                        // Point local +X away from the road (`side * right`) so the slats
                        // run parallel to the road and tilt cleanly outward from the verge.
                        if side >= 0.0 {
                            (-tx).atan2(-tz)
                        } else {
                            tx.atan2(tz)
                        }
                    }
                    RoadFurniture::SnowPoles => {
                        // `pp_snow_pole_marker` has its hero reflector plaque on local -Z
                        // (and reverse reflector on +Z); aim local -Z into oncoming riders.
                        tx.atan2(tz)
                    }
                    _ => default_yaw,
                };
                let wy = field.height(wx, wz);
                out.push(PreparedFurniture {
                    prop_id: run.prop_id,
                    position: [wx, wy, wz],
                    yaw,
                    scale: run.scale,
                });
            }
            distance += run.step_m;
        }
    }
    out
}

/// Auto-stage a junction signpost (`pp_road_junction_sign`) and optional winter-closed
/// barrier gate (`pp_road_barrier_gate`) for every fake connecting branch road on `field`.
#[must_use]
pub fn plan_branch_road_furniture(course: &Course, field: &Field) -> Vec<PreparedFurniture> {
    const SIGN_MIN_MAIN_ROAD_M: f32 = 4.6;
    const SIGN_SIDE_MARGIN_M: f32 = 1.35;
    const SIGN_DEFAULT_S_M: f32 = 5.5;
    const GATE_TARGET_S_M: f32 = 16.0;

    let mut out = Vec::new();
    let course_len = course.length_m();
    let closed = course.is_closed();

    for polyline in field.branch_roads() {
        let half_w = polyline.branch.width_m * 0.5;
        let lateral_offset = half_w + SIGN_SIDE_MARGIN_M;
        let main_tan = course.tangent_at(polyline.branch.at_m);
        let main_h = main_tan[0].hypot(main_tan[2]).max(1.0e-5);
        let mtx = main_tan[0] / main_h;
        let mtz = main_tan[2] / main_h;

        let base_s = SIGN_DEFAULT_S_M.min((polyline.branch.length_m * 0.5).max(1.0));
        let base_sample = polyline.sample_at(base_s);
        // Prefer the near shoulder corner facing oncoming riders approaching from `-main_tan`.
        let near_dot = -(base_sample.right_xz[0] * mtx + base_sample.right_xz[1] * mtz);
        let near_sign = if near_dot >= 0.0 { 1.0_f32 } else { -1.0_f32 };

        let mut sign_xz: Option<(f32, f32)> = None;
        'find_sign: for corner_sign in [near_sign, -near_sign] {
            let mut s_try = base_s;
            let max_s = (polyline.branch.length_m - 2.0).max(base_s).min(14.5);
            for _ in 0..8 {
                let sample = polyline.sample_at(s_try);
                let sx = sample.position[0] + sample.right_xz[0] * lateral_offset * corner_sign;
                let sz = sample.position[2] + sample.right_xz[1] * lateral_offset * corner_sign;
                if field.road(sx, sz).0 >= SIGN_MIN_MAIN_ROAD_M {
                    sign_xz = Some((sx, sz));
                    break 'find_sign;
                }
                if s_try >= max_s {
                    break;
                }
                s_try = (s_try + 1.5).min(max_s);
            }
        }

        if let Some((sx, sz)) = sign_xz {
            let sy = field.height(sx, sz);
            let approach_s = if closed && course_len > 0.0 {
                (polyline.branch.at_m - 18.0).rem_euclid(course_len)
            } else {
                (polyline.branch.at_m - 18.0).max(0.0)
            };
            let approach = course.position_at(approach_s);
            let face_x = approach[0] - sx;
            let face_z = approach[2] - sz;
            let yaw = if face_x.hypot(face_z) > 1.0e-3 {
                (-face_x).atan2(-face_z)
            } else {
                mtx.atan2(mtz)
            };
            out.push(PreparedFurniture {
                prop_id: "pp_road_junction_sign",
                position: [sx, sy, sz],
                yaw,
                scale: 1.0,
            });
        }

        if polyline.branch.closed_gate {
            let gate_s = GATE_TARGET_S_M.min((polyline.branch.length_m - 2.0).max(4.0));
            let sample = polyline.sample_at(gate_s);
            // `pp_road_barrier_gate` spans across local X and its front diamond sign faces local -Z.
            // Rotating local -Z to `(-tx, -tz)` (back toward the main road) aligns the boom cleanly
            // perpendicular to the spur tangent: `yaw = (-(-tx)).atan2(-(-tz)) = tx.atan2(tz)`.
            let yaw = sample.tangent[0].atan2(sample.tangent[2]);
            out.push(PreparedFurniture {
                prop_id: "pp_road_barrier_gate",
                position: sample.position,
                yaw,
                scale: 1.0,
            });
        }
    }
    out
}

pub fn plan_posts(course: &Course, field: &Field) -> Vec<PreparedPost> {
    let mut posts = Vec::new();
    let length = course.length_m();
    let mut distance = 20.0;
    while distance < length - 10.0 {
        if in_gallery_road_corridor(course, distance, 4.0)
            || !field.branch_road_clear_at_s(course, distance, LandmarkSide::Right)
        {
            distance += 24.0;
            continue;
        }
        let at = course.position_at(distance);
        let tangent = course.tangent_at(distance);
        let len = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / len;
        let right_z = tangent[0] / len;
        let marker = (distance % 500.0) < 20.0;
        let height = if marker { 1.5 } else { 0.7 };
        posts.push(PreparedPost {
            position: [
                at[0] + right_x * 4.6,
                at[1] + 0.08 + height * 0.5,
                at[2] + right_z * 4.6,
            ],
            kind: if marker { "marker" } else { "reflector" },
        });
        distance += if marker { 480.0 } else { 24.0 };
    }
    posts
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod furniture_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::{furniture_lateral_sides, plan_zone_furniture, river_favors_right};
    use crate::terrain::crossing_travel_spans;
    use pp_course::{CourseZone, CutSide, LandmarkSide, RoadFurniture, ZoneEnclosure};
    use pp_world::PlacedLandmark;

    fn line_course_json(extra: &str) -> String {
        format!(
            r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
        )
    }

    fn field_for(course: &Course) -> Field {
        let samples = sample_centerline(course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(course, &raw, &Theme::builtin());
        field.set_branch_roads(course);
        field
    }

    fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
        let v0x = b[0] - a[0];
        let v0z = b[2] - a[2];
        let v1x = c[0] - a[0];
        let v1z = c[2] - a[2];
        let denom = v0x * v1z - v1x * v0z;
        if denom.abs() < 1.0e-7 {
            return None;
        }
        let v2x = x - a[0];
        let v2z = z - a[2];
        let u = (v2x * v1z - v1x * v2z) / denom;
        let v = (v0x * v2z - v2x * v0z) / denom;
        let w = 1.0 - u - v;
        if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
            Some(a[1] * w + b[1] * u + c[1] * v)
        } else {
            None
        }
    }

    #[test]
    fn plan_zone_furniture_places_stone_walls_and_town_lamps() {
        let json = line_course_json(
            r#",
            "zones": [
                {
                    "id": "wall_lane",
                    "start_m": 20.0,
                    "end_m": 80.0,
                    "enclosure": "village-lane",
                    "furniture": "stone-wall"
                },
                {
                    "id": "lamps",
                    "start_m": 100.0,
                    "end_m": 160.0,
                    "furniture": "town-lamps"
                }
            ]"#,
        );
        let course = Course::from_str(&json).expect("zoned course");
        let field = field_for(&course);
        let spans = crossing_travel_spans(&course);
        let furniture = plan_zone_furniture(&course, &field, &spans, &[]);
        assert!(
            furniture.iter().any(|item| item.prop_id == "pp_stone_wall"),
            "expected stone wall segments"
        );
        let lamps: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_street_lamp")
            .collect();
        assert!(!lamps.is_empty(), "expected street lamps");
        assert!(
            lamps.len() <= furniture.len() / 2 + 2,
            "lamps should alternate one side at a time"
        );
    }

    #[test]
    fn plan_zone_furniture_open_right_puts_walls_on_left_only() {
        let json = line_course_json(
            r#",
            "zones": [{
                "id": "balcony",
                "start_m": 30.0,
                "end_m": 90.0,
                "enclosure": "open-right",
                "furniture": "parapet"
            }]"#,
        );
        let course = Course::from_str(&json).expect("open-right zone");
        let field = field_for(&course);
        let furniture = plan_zone_furniture(&course, &field, &[], &[]);
        assert!(!furniture.is_empty());
        for piece in &furniture {
            let dist = (piece.position[0] as f64).clamp(30.0, 89.0);
            let at = course.position_at(dist);
            let tangent = course.tangent_at(dist);
            let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
                .sqrt()
                .max(1.0e-6);
            let right_x = -tangent[2] / horiz;
            let right_z = tangent[0] / horiz;
            let side =
                (piece.position[0] - at[0]) * right_x + (piece.position[2] - at[2]) * right_z;
            assert!(
                side < 0.0,
                "parapet should sit on rider's left when open-right (side={side:.2})"
            );
        }
    }

    #[test]
    fn plan_zone_furniture_places_snow_fence_and_snow_poles_and_skips_hazards() {
        let json = line_course_json(
            r#",
            "zones": [
                {
                    "id": "windward_ridge",
                    "start_m": 10.0,
                    "end_m": 70.0,
                    "enclosure": "open",
                    "cut_side": "left",
                    "furniture": "snow-fence"
                },
                {
                    "id": "snow_bends",
                    "start_m": 80.0,
                    "end_m": 236.0,
                    "enclosure": "open-left",
                    "furniture": "snow-poles"
                }
            ],
            "crossings": [
                {"start_m": 30.0, "length_m": 16.0, "drop_m": 6.0, "surface": "wooden-boards", "style": "stone-arch"}
            ],
            "galleries": [
                {"start_m": 154.0, "length_m": 20.0, "open_side": "right", "kind": "avalanche-gallery"}
            ],
            "branch_roads": [
                {"at_m": 206.0, "side": "left", "angle_deg": 45.0, "length_m": 40.0, "width_m": 5.0}
            ]"#,
        );
        let course = Course::from_str(&json).expect("alpine furniture course");
        let field = field_for(&course);
        let spans = crossing_travel_spans(&course);
        let furniture = plan_zone_furniture(&course, &field, &spans, &[]);

        let fences: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_snow_fence")
            .collect();
        let poles: Vec<_> = furniture
            .iter()
            .filter(|item| item.prop_id == "pp_snow_pole_marker")
            .collect();
        assert!(!fences.is_empty(), "expected pp_snow_fence segments");
        assert!(!poles.is_empty(), "expected pp_snow_pole_marker poles");

        // `line_course_json` runs along +X (`tx = 1, tz = 0`, so `right = (0, 1)` = +Z).
        // With `cut_side: "left"`, snow fence sits strictly single-sided up on the left (-Z)
        // uphill bank at 7.8 m offset, chains at 6.0 m intervals, keeps scale 1.0, aligns
        // local Z parallel to +X, and leans local +X outward away from the road (-Z).
        for fence in &fences {
            let x = f64::from(fence.position[0]);
            assert!(
                !(26.0..=50.0).contains(&x),
                "snow fence at x={x:.1} should skip bridge crossing span"
            );
            assert!(
                (fence.position[2] - (-7.8)).abs() < 0.05,
                "snow fence should sit on left uphill bank at z=-7.8, got {:.2}",
                fence.position[2]
            );
            assert!(
                (fence.scale - 1.0).abs() < 1.0e-5,
                "snow fence scale should remain 1.0, got {}",
                fence.scale
            );
            let (sin_y, cos_y) = fence.yaw.sin_cos();
            // Local Z = (sin_y, cos_y) parallel to road tangent (+X = (1, 0)).
            assert!(
                sin_y.abs() > 0.999 && cos_y.abs() < 1.0e-3,
                "snow fence 6m Z-tile must run parallel to road (sin={sin_y:.3}, cos={cos_y:.3})"
            );
            // Local +X = (cos_y, -sin_y) leans away from road toward -Z (left verge outward).
            assert!(
                -sin_y < -0.999,
                "snow fence local +X lean must tilt away from road (-Z), got ({cos_y:.3}, {:.3})",
                -sin_y
            );
        }
        // Adjacent uninterrupted snow fence tiles space cleanly by 6.0 m.
        assert!(
            fences
                .windows(2)
                .any(|w| (w[1].position[0] - w[0].position[0] - 6.0).abs() < 0.05),
            "expected 6.0 m snow fence tile spacing"
        );

        // With `enclosure: "open-left"`, snow poles sit strictly single-sided on the outer/valley
        // left verge (-3.95 m) at slender 0.65 scale and airy 42.0 m spacing, skipping the
        // avalanche gallery (150..178 m) and the left branch road mouth (~206 m).
        let left_poles: Vec<_> = poles.iter().filter(|p| p.position[2] < 0.0).collect();
        let right_poles: Vec<_> = poles.iter().filter(|p| p.position[2] > 0.0).collect();
        assert!(
            !left_poles.is_empty(),
            "expected left valley-verge snow poles"
        );
        assert!(
            right_poles.is_empty(),
            "open-left snow poles must stay strictly single-sided on the valley verge"
        );
        for pole in &poles {
            let x = f64::from(pole.position[0]);
            assert!(
                !(150.0..=178.0).contains(&x),
                "snow pole at x={x:.1} should skip avalanche gallery corridor"
            );
            assert!(
                (pole.position[2] - (-3.95)).abs() < 0.05,
                "snow pole should sit at -3.95 m valley verge offset, got {:.2}",
                pole.position[2]
            );
            assert!(
                (pole.scale - 0.65).abs() < 1.0e-5,
                "snow pole scale should be slender 0.65, got {}",
                pole.scale
            );
            // Local -Z reflector plaque = (-sin_y, -cos_y) faces oncoming riders (-X).
            let (sin_y, cos_y) = pole.yaw.sin_cos();
            assert!(
                -sin_y < -0.999 && cos_y.abs() < 1.0e-3,
                "snow pole reflector (-Z) should face oncoming riders (-X)"
            );
        }
        // Left branch road at 206 m clears the left-side snow pole at 206 m.
        assert!(
            !left_poles
                .iter()
                .any(|p| (p.position[0] - 206.0).abs() < 3.0),
            "left snow pole should clear branch road mouth at 206 m"
        );
        assert!(
            left_poles
                .windows(2)
                .any(|w| (w[1].position[0] - w[0].position[0] - 42.0).abs() < 0.05),
            "expected 42.0 m snow pole spacing"
        );

        // Open-right and fully open zones also place snow poles on ONE outer verge only.
        let sample_zone = |enclosure, cut_side, furniture| CourseZone {
            id: "check".to_owned(),
            start_m: 0.0,
            end_m: 100.0,
            enclosure,
            cut_side,
            furniture,
            scatter_density: 1.0,
            crowds: pp_course::CrowdDensity::Low,
        };
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::OpenRight,
                CutSide::Left,
                RoadFurniture::SnowPoles,
            )),
            (false, true)
        );
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::Open,
                CutSide::None,
                RoadFurniture::SnowPoles,
            )),
            (false, true)
        );
        assert_eq!(
            furniture_lateral_sides(&sample_zone(
                ZoneEnclosure::CanyonCut,
                CutSide::Right,
                RoadFurniture::SnowFence,
            )),
            (false, true)
        );
    }

    #[test]
    fn river_favors_right_picks_lower_water_table_shore_when_no_river_within_30m() {
        // Distant river on the dry right hillside (> 30 m away) while cut_side "right"
        // drops the left side into the valley lake (water_table_y).
        let left_lake_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 120.0, "water_y": -2.4},
                    {"x": 240.0, "z": 120.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let left_course = Course::from_str(&left_lake_json).expect("left lake course");
        let left_field = field_for(&left_course);
        let at = left_course.position_at(120.0);
        let tangent = left_course.tangent_at(120.0);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let right_x = -tangent[2] / horiz;
        let right_z = tangent[0] / horiz;
        assert!(
            left_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0)
                < left_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0),
            "expected left lake shore to sit lower than right hillside"
        );
        assert!(
            !river_favors_right(&left_field, at[0], at[2], right_x, right_z),
            "quay wall should pick lower left water-table shore over distant right river"
        );

        // Mirror: cut_side "left" drops the right side into the valley lake while
        // a distant river sits on the dry left hillside.
        let right_lake_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "left",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "distant_left",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": -120.0, "water_y": -2.4},
                    {"x": 240.0, "z": -120.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let right_course = Course::from_str(&right_lake_json).expect("right lake course");
        let right_field = field_for(&right_course);
        assert!(
            right_field.height(at[0] + right_x * 44.0, at[2] + right_z * 44.0)
                < right_field.height(at[0] - right_x * 44.0, at[2] - right_z * 44.0),
            "expected right lake shore to sit lower than left hillside"
        );
        assert!(
            river_favors_right(&right_field, at[0], at[2], right_x, right_z),
            "quay wall should pick lower right water-table shore over distant left river"
        );

        // Nearby river (<= 30 m) still takes precedence over terrain slope.
        let near_river_json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "zones": [{
                "id": "waterfront",
                "start_m": 0.0,
                "end_m": 240.0,
                "cut_side": "right",
                "furniture": "quay-wall"
            }],
            "rivers": [{
                "id": "near_right",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 22.0, "water_y": -2.4},
                    {"x": 240.0, "z": 22.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let near_course = Course::from_str(&near_river_json).expect("near river course");
        let near_field = field_for(&near_course);
        assert!(
            river_favors_right(&near_field, at[0], at[2], right_x, right_z),
            "river within 30 m on the right should still favor the right side"
        );
    }
}
