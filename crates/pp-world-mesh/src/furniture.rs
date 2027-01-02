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
        RoadFurniture::TownLamps | RoadFurniture::QuayWall | RoadFurniture::PavedStreet => {
            (true, true)
        }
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
        RoadFurniture::PassBollards | RoadFurniture::TimberRail => match zone.enclosure {
            ZoneEnclosure::OpenLeft => (true, false),
            ZoneEnclosure::OpenRight => (false, true),
            ZoneEnclosure::Open => (true, true),
            ZoneEnclosure::VillageLane | ZoneEnclosure::ForestTunnel | ZoneEnclosure::CanyonCut => {
                (false, false)
            }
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
            | RoadFurniture::PassBollards
            | RoadFurniture::TimberRail
            | RoadFurniture::PavedStreet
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

fn x_tiled_follows_road_grade(furniture: RoadFurniture) -> bool {
    matches!(
        furniture,
        RoadFurniture::PassBollards
            | RoadFurniture::TimberRail
            | RoadFurniture::Parapet
            | RoadFurniture::WoodFence
            | RoadFurniture::StoneWall
    )
}

fn furniture_run(furniture: RoadFurniture) -> Option<FurnitureRun> {
    match furniture {
        RoadFurniture::None | RoadFurniture::Guardrail | RoadFurniture::PavedStreet => None,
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
            prop_id: "pp_alpine_parapet",
            step_m: 4.0,
            lateral_m: 4.7,
            scale: 1.0,
        }),
        RoadFurniture::PassBollards => Some(FurnitureRun {
            prop_id: "pp_pass_bollards",
            step_m: 4.0,
            lateral_m: 4.7,
            scale: 1.0,
        }),
        RoadFurniture::TimberRail => Some(FurnitureRun {
            prop_id: "pp_timber_guardrail",
            step_m: 4.0,
            lateral_m: 4.7,
            scale: 1.0,
        }),
        RoadFurniture::QuayWall => Some(FurnitureRun {
            prop_id: "pp_quay_wall",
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

fn road_lateral_m(course: &Course, distance_m: f64, wx: f32, wz: f32) -> f32 {
    let at = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let right_x = -tangent[2] / horiz;
    let right_z = tangent[0] / horiz;
    (wx - at[0]) * right_x + (wz - at[2]) * right_z
}

fn near_landmark_door(
    course: &Course,
    distance_m: f64,
    wx: f32,
    wz: f32,
    landmarks: &[PlacedLandmark],
) -> bool {
    landmarks.iter().any(|site| {
        if landmark_spans_road(&site.id) {
            return false;
        }
        let dx = wx - site.x;
        let dz = wz - site.z;
        if dx * dx + dz * dz < 5.0_f32 * 5.0_f32 {
            return true;
        }
        if (distance_m - site.distance_m).abs() > f64::from(site.footprint_m) {
            return false;
        }
        let furniture_lat = road_lateral_m(course, distance_m, wx, wz);
        let landmark_lat = road_lateral_m(course, site.distance_m, site.x, site.z);
        if landmark_lat.abs() < 1.0e-3 {
            return false;
        }
        if furniture_lat.signum() != landmark_lat.signum() {
            return false;
        }
        furniture_lat.abs() < landmark_lat.abs()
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
                if near_landmark_door(course, distance, wx, wz, landmarks) {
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
                    RoadFurniture::QuayWall => {
                        // `pp_quay_wall` tiles along glTF X with its battered river-facing
                        // embankment and mooring rings on glTF -Z. Point local -Z outward
                        // toward the water (`side * right`).
                        if side >= 0.0 {
                            (-right_x).atan2(-right_z)
                        } else {
                            right_x.atan2(right_z)
                        }
                    }
                    RoadFurniture::SnowPoles => {
                        // `pp_snow_pole_marker` has its hero reflector plaque on local -Z
                        // (and reverse reflector on +Z); aim local -Z into oncoming riders.
                        tx.atan2(tz)
                    }
                    _ => default_yaw,
                };
                let (wy, roll) = if x_tiled_follows_road_grade(zone.furniture) {
                    let half = (run.step_m * 0.5) as f32;
                    let y_back = field.height(wx - tx * half, wz - tz * half);
                    let y_fwd = field.height(wx + tx * half, wz + tz * half);
                    let wy = 0.5 * (y_back + y_fwd);
                    let roll = -(y_fwd - y_back).atan2(run.step_m as f32).clamp(-0.28, 0.28);
                    (wy, roll)
                } else {
                    (field.height(wx, wz), 0.0)
                };
                out.push(PreparedFurniture {
                    prop_id: run.prop_id,
                    position: [wx, wy, wz],
                    yaw,
                    roll,
                    scale: run.scale,
                    distance_m: distance,
                });
            }
            distance += run.step_m;
        }
    }
    close_open_fence_ends(&mut out);
    out
}

/// World position `along_m` down a tile's local X axis, after its roll and yaw.
fn furniture_point_along(piece: &PreparedFurniture, along_m: f32) -> [f32; 3] {
    let (sin_roll, cos_roll) = piece.roll.sin_cos();
    let (sin_yaw, cos_yaw) = piece.yaw.sin_cos();
    let reach = along_m * cos_roll;
    [
        piece.position[0] + reach * cos_yaw,
        piece.position[1] + along_m * sin_roll,
        piece.position[2] - reach * sin_yaw,
    ]
}

/// `pp_fence` carries one joint post on local -X and leaves local +X bare for
/// the next tile. Cap every bare end that no neighbouring tile closes. Each cap
/// sits beside its tile in `out` so both stream in together.
fn close_open_fence_ends(out: &mut Vec<PreparedFurniture>) {
    const HALF_TILE_M: f32 = 2.0;
    // Wide enough for joints that drift apart on bends, under one tile step.
    const JOIN_REACH_M: f32 = 1.5;
    let joint_posts: Vec<[f32; 3]> = out
        .iter()
        .filter(|p| p.prop_id == "pp_fence")
        .map(|tile| furniture_point_along(tile, -HALF_TILE_M))
        .collect();
    if joint_posts.is_empty() {
        return;
    }
    for piece in std::mem::take(out) {
        let cap = (piece.prop_id == "pp_fence")
            .then(|| furniture_point_along(&piece, HALF_TILE_M))
            .filter(|end| {
                !joint_posts
                    .iter()
                    .any(|post| (post[0] - end[0]).hypot(post[2] - end[2]) < JOIN_REACH_M)
            })
            .map(|position| PreparedFurniture {
                prop_id: "pp_fence_post",
                position,
                yaw: piece.yaw,
                roll: piece.roll,
                scale: piece.scale,
                distance_m: piece.distance_m,
            });
        out.push(piece);
        out.extend(cap);
    }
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
                roll: 0.0,
                scale: 1.0,
                distance_m: polyline.branch.at_m,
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
                roll: 0.0,
                scale: 1.0,
                distance_m: polyline.branch.at_m,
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
        if course
            .zone_at(distance)
            .is_some_and(|zone| zone.furniture == RoadFurniture::PavedStreet)
            || in_gallery_road_corridor(course, distance, 4.0)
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
            distance_m: distance,
        });
        distance += if marker { 480.0 } else { 24.0 };
    }
    posts
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
#[path = "furniture_tests.rs"]
mod furniture_tests;
