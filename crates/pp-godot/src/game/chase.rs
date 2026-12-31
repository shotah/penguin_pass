use super::imports::*;

pub(crate) fn lane_spec_for_course(course: Option<&Course>) -> pp_view::lane::LaneSpec {
    if course.is_some_and(Course::is_trail) {
        pp_view::lane::LaneSpec::trail()
    } else {
        pp_view::lane::LaneSpec::right_lane(
            crate::road::ASPHALT_WIDTH_M * 0.5,
            crate::road::CENTER_LINE_HALF_M,
            crate::road::EDGE_LINE_M,
        )
    }
}

/// Flat heading for trail chase cameras: world up, no roll or grade pitch.
fn flat_heading_xz(tangent: [f32; 3]) -> (f32, f32) {
    let len = (tangent[0] * tangent[0] + tangent[2] * tangent[2]).sqrt();
    if len < 1.0e-8 {
        (0.0, -1.0)
    } else {
        (tangent[0] / len, tangent[2] / len)
    }
}

fn signed_flat_turn(from_x: f32, from_z: f32, to_x: f32, to_z: f32) -> f32 {
    let cross = from_x * to_z - from_z * to_x;
    let dot = from_x * to_x + from_z * to_z;
    cross.atan2(dot)
}

pub(crate) struct ChaseContextArgs<'a> {
    pub(crate) path: &'a dyn PathSample,
    pub(crate) course: &'a Course,
    pub(crate) endless: bool,
    pub(crate) telemetry: &'a Telemetry,
    pub(crate) dt: f64,
    pub(crate) distance: f64,
    pub(crate) heading_x: f32,
    pub(crate) heading_z: f32,
    pub(crate) scenic_spots: &'a [ScenicSpot],
}

/// Peak upcoming horizontal curvature and unit chord direction ~16 m ahead for
/// tight-corner chase camera look-ahead.
pub(crate) fn chase_curvature_look_ahead(
    course: &Course,
    distance_m: f64,
) -> (f32, Option<Vector3>) {
    const MID_CURVE_DIST_M: f64 = 8.0;
    const LOOK_AHEAD_DIST_M: f64 = 16.0;

    let k0 = course.signed_curvature_at(distance_m).abs();
    let k1 = course
        .signed_curvature_at(distance_m + MID_CURVE_DIST_M)
        .abs();
    let k2 = course
        .signed_curvature_at(distance_m + LOOK_AHEAD_DIST_M)
        .abs();
    let peak_curvature_abs = k0.max(k1).max(k2);

    let p0 = course.position_at(distance_m);
    let p1 = course.position_at(distance_m + LOOK_AHEAD_DIST_M);
    let dx = p1[0] - p0[0];
    let dz = p1[2] - p0[2];
    let len_sq = dx * dx + dz * dz;
    let look_ahead_dir = if len_sq.is_finite() && len_sq > 1.0e-6 {
        let inv = 1.0 / len_sq.sqrt();
        Some(Vector3::new(dx * inv, 0.0, dz * inv))
    } else {
        None
    };
    (peak_curvature_abs, look_ahead_dir)
}

pub(crate) fn gallery_chase_up_cap(course: &Course, distance_m: f64) -> Option<f32> {
    let near_gallery = |d: f64| course.gallery_at(d).is_some();
    if near_gallery(distance_m)
        || near_gallery(distance_m - 12.0)
        || near_gallery(distance_m + 12.0)
    {
        return Some(3.85);
    }
    const CROSSING_HEADROOM_LEAD_M: f64 = 8.0;
    for crossing in course.crossings() {
        if !matches!(
            crossing.style,
            CrossingStyle::CoveredWood | CrossingStyle::IronTruss
        ) {
            continue;
        }
        let start = course.crossing_travel_start(crossing);
        let end = start + crossing.length_m;
        if distance_m >= start - CROSSING_HEADROOM_LEAD_M
            && distance_m <= end + CROSSING_HEADROOM_LEAD_M
        {
            return Some(3.85);
        }
    }
    None
}

pub(crate) fn build_chase_context(args: ChaseContextArgs<'_>) -> ChaseContext {
    let (ahead_x, ahead_z) = flat_heading_xz(args.path.tangent_at(args.distance + 28.0));
    let look_ahead_turn_rad = signed_flat_turn(args.heading_x, args.heading_z, ahead_x, ahead_z);
    let pos_now = args.path.position_at(args.distance);
    let pos_ahead = args.path.position_at(args.distance + 35.0);
    let look_ahead_rise_m = pos_ahead[1] - pos_now[1];
    let course_len = if args.endless {
        0.0
    } else {
        args.course.length_m()
    };
    let viaduct_weight = if args.endless {
        0.0
    } else {
        let spans: Vec<CrossingSpan> = args
            .course
            .crossings()
            .iter()
            .map(|crossing| CrossingSpan {
                start_m: args.course.crossing_travel_start(crossing),
                length_m: crossing.length_m,
                drop_m: crossing.drop_m as f32,
            })
            .collect();
        CrossingSpan::viaduct_weight_at(args.distance, course_len, &spans)
    };
    let landmark_yaw_rad = ScenicSpot::landmark_glance_yaw(
        pos_now[0],
        pos_now[2],
        args.heading_x,
        args.heading_z,
        args.distance,
        course_len,
        args.scenic_spots,
    );
    ChaseContext {
        grade_pct: args.telemetry.grade_pct,
        look_ahead_turn_rad,
        look_ahead_rise_m,
        speed_mps: args.telemetry.speed_mps,
        is_trail: !args.endless && args.course.is_trail(),
        viaduct_weight,
        landmark_yaw_rad,
        time_s: if args.dt > 0.0 {
            args.telemetry.elapsed_s as f32
        } else {
            0.0
        },
    }
}

pub(crate) fn trail_camera_transform(origin: Vector3, yaw_rad: f32) -> Transform3D {
    let forward = Vector3::new(yaw_rad.sin(), 0.0, yaw_rad.cos());
    let right = Vector3::new(-forward.z, 0.0, forward.x);
    Transform3D::new(Basis::from_cols(right, Vector3::UP, -forward), origin)
}

pub(crate) fn pose(course: &Course, lap_distance_m: f64) -> (Vector3, Vector3) {
    pose_path(course, lap_distance_m)
}

pub(crate) fn pose_path(path: &dyn PathSample, lap_distance_m: f64) -> (Vector3, Vector3) {
    let position = path.position_at(lap_distance_m);
    let tangent = path.tangent_at(lap_distance_m);
    (
        Vector3::new(position[0], position[1] + 0.06, position[2]),
        Vector3::new(tangent[0], tangent[1], tangent[2]),
    )
}
