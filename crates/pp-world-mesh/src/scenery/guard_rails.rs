//! Procedural guard-rail mesh along outside bends.

use pp_core::RoadSurface;
use pp_course::{Course, LandmarkSide};
use pp_world::Field;

use crate::furniture::zone_has_barrier_on_side;
use crate::gallery::in_gallery_road_corridor;
use crate::geom::{vec3_add, vec3_cross, vec3_dot, vec3_len, vec3_normalize, vec3_scale, vec3_sub};
use crate::types::{MeshData, PreparedGuardRail};

pub fn build_guard_rails_data(course: &Course, field: &Field) -> Vec<PreparedGuardRail> {
    struct RailPost {
        pos: [f32; 3],
        inward: [f32; 3],
        distance_m: f64,
    }

    let length = course.length_m();
    let mut posts: Vec<RailPost> = Vec::new();
    let mut distance = 0.0;
    while distance < length {
        if in_gallery_road_corridor(course, distance, 4.0)
            || matches!(
                course.surface_at(distance),
                Some(
                    RoadSurface::CobblestonesSoft
                        | RoadSurface::CobblestonesHard
                        | RoadSurface::BrickRoad
                )
            )
        {
            distance += 4.0;
            continue;
        }
        let here = course.tangent_at(distance);
        let ahead = course.tangent_at(distance + 10.0);
        let turn = here[0] * ahead[2] - here[2] * ahead[0];
        let at = course.position_at(distance);
        let mut outward = [-here[2], 0.0, here[0]];
        let span = (outward[0] * outward[0] + outward[2] * outward[2]).sqrt();
        if span < 1.0e-4 {
            distance += 4.0;
            continue;
        }
        outward = vec3_scale(outward, 1.0 / span);
        let rail_side = if turn >= 0.0 {
            outward = vec3_scale(outward, -1.0);
            LandmarkSide::Left
        } else {
            LandmarkSide::Right
        };
        if !field.branch_road_clear_at_s(course, distance, rail_side)
            || zone_has_barrier_on_side(course, distance, rail_side)
        {
            distance += 4.0;
            continue;
        }
        let place = vec3_add([at[0], 0.0, at[2]], vec3_scale(outward, 3.85));
        let ground = field.height(place[0], place[2]);
        let drop = at[1] - ground;
        if turn.abs() > 0.045 || drop > 1.3 {
            posts.push(RailPost {
                pos: [place[0], ground, place[2]],
                inward: vec3_scale(outward, -1.0),
                distance_m: distance,
            });
        }
        distance += 4.0;
    }
    if posts.len() < 2 {
        return Vec::new();
    }

    // Matte alpine timber-and-steel curve barrier palette (sRGB, matching docs/art-direction.md).
    let post_colour = rail_hex_srgb(0x3F_46_52);
    let post_cap_colour = rail_hex_srgb(0x9A_76_54);
    let timber_colour = rail_hex_srgb(0x8C_6A_4A);
    let channel_colour = rail_hex_srgb(0x4A_52_5E);
    let rub_rail_colour = rail_hex_srgb(0x58_62_70);
    let reflector_backing = rail_hex_srgb(0x0B_12_20);
    let reflector_gold = rail_hex_srgb(0xFF_D1_66);

    struct BucketPiece {
        mesh: MeshData,
        travel_start_m: f64,
        travel_end_m: f64,
    }

    let mut buckets: std::collections::BTreeMap<u64, BucketPiece> =
        std::collections::BTreeMap::new();
    let mut previous: Option<&RailPost> = None;
    for (index, post) in posts.iter().enumerate() {
        let bucket = (post.distance_m / 128.0).floor() as u64;
        let piece = buckets.entry(bucket).or_insert_with(|| BucketPiece {
            mesh: MeshData::default(),
            travel_start_m: post.distance_m,
            travel_end_m: post.distance_m,
        });
        push_rail_post(
            &mut piece.mesh,
            post.pos,
            post.inward,
            post_colour,
            post_cap_colour,
            index % 3 == 0,
            reflector_backing,
            reflector_gold,
        );
        if let Some(before) = previous {
            let gap = vec3_len(vec3_sub(before.pos, post.pos));
            let same_side = vec3_dot(before.inward, post.inward) > 0.3;
            if gap < 6.5 && same_side {
                let mid_inward = vec3_normalize(vec3_add(before.inward, post.inward), post.inward);
                push_rail_beam(
                    &mut piece.mesh,
                    before.pos,
                    post.pos,
                    mid_inward,
                    timber_colour,
                    channel_colour,
                    rub_rail_colour,
                );
                piece.travel_start_m = piece.travel_start_m.min(before.distance_m);
            }
        }
        piece.travel_end_m = post.distance_m;
        previous = Some(post);
    }
    buckets
        .into_values()
        .map(|piece| PreparedGuardRail {
            travel_start_m: piece.travel_start_m,
            travel_end_m: piece.travel_end_m,
            mesh: piece.mesh,
        })
        .collect()
}

const fn rail_hex_srgb(hex: u32) -> [f32; 4] {
    [
        ((hex >> 16) & 0xFF) as f32 / 255.0,
        ((hex >> 8) & 0xFF) as f32 / 255.0,
        (hex & 0xFF) as f32 / 255.0,
        1.0,
    ]
}

fn push_rail_quad(
    mesh: &mut MeshData,
    p0: [f32; 3],
    p1: [f32; 3],
    p2: [f32; 3],
    p3: [f32; 3],
    color: [f32; 4],
) {
    // CW front faces when viewed from outside => (p2 - p0) x (p1 - p0) is outward.
    let normal = vec3_normalize(
        vec3_cross(vec3_sub(p2, p0), vec3_sub(p1, p0)),
        [0.0, 1.0, 0.0],
    );
    for vertex in [p0, p1, p2, p0, p2, p3] {
        mesh.positions.push(vertex);
        mesh.normals.push(normal);
        mesh.colors.push(color);
    }
}

/// Oriented box in right-handed basis `(u, [0,1,0], w)` where `u x up = w`.
#[allow(clippy::too_many_arguments)]
fn push_oriented_box(
    mesh: &mut MeshData,
    origin: [f32; 3],
    u: [f32; 3],
    w: [f32; 3],
    u_range: [f32; 2],
    y_range: [f32; 2],
    w_range: [f32; 2],
    color: [f32; 4],
) {
    let pt = |du: f32, dy: f32, dw: f32| -> [f32; 3] {
        [
            origin[0] + u[0] * du + w[0] * dw,
            origin[1] + dy,
            origin[2] + u[2] * du + w[2] * dw,
        ]
    };
    let [u0, u1] = u_range;
    let [y0, y1] = y_range;
    let [w0, w1] = w_range;

    let f0 = pt(u0, y0, w1);
    let f1 = pt(u0, y1, w1);
    let f2 = pt(u1, y1, w1);
    let f3 = pt(u1, y0, w1);
    let b0 = pt(u0, y0, w0);
    let b1 = pt(u0, y1, w0);
    let b2 = pt(u1, y1, w0);
    let b3 = pt(u1, y0, w0);

    push_rail_quad(mesh, f0, f1, f2, f3, color); // +w
    push_rail_quad(mesh, b3, b2, b1, b0, color); // -w
    push_rail_quad(mesh, f1, b1, b2, f2, color); // +y
    push_rail_quad(mesh, b0, f0, f3, b3, color); // -y
    push_rail_quad(mesh, f3, f2, b2, b3, color); // +u
    push_rail_quad(mesh, b0, b1, f1, f0, color); // -u
}

#[allow(clippy::too_many_arguments)]
fn push_rail_post(
    mesh: &mut MeshData,
    base: [f32; 3],
    inward: [f32; 3],
    post_color: [f32; 4],
    cap_color: [f32; 4],
    has_reflector: bool,
    reflector_backing: [f32; 4],
    reflector_gold: [f32; 4],
) {
    // Right-handed basis: u = inward (toward road), up = +Y, w = u x up.
    let u = vec3_normalize([inward[0], 0.0, inward[2]], [1.0, 0.0, 0.0]);
    let w = vec3_cross(u, [0.0, 1.0, 0.0]);

    // Deep-rooted sturdy dark iron/slate post: -0.75 m into the slope up to +0.82 m.
    push_oriented_box(
        mesh,
        base,
        u,
        w,
        [-0.065, 0.065],
        [-0.75, 0.82],
        [-0.065, 0.065],
        post_color,
    );
    // Warm timber cap block topping the post.
    push_oriented_box(
        mesh,
        base,
        u,
        w,
        [-0.082, 0.082],
        [0.82, 0.875],
        [-0.082, 0.082],
        cap_color,
    );

    if has_reflector {
        // Road-facing reflector tab mounted proud of the upper guard beam channel.
        push_oriented_box(
            mesh,
            base,
            u,
            w,
            [0.128, 0.148],
            [0.605, 0.715],
            [-0.065, 0.065],
            reflector_backing,
        );
        push_oriented_box(
            mesh,
            base,
            u,
            w,
            [0.148, 0.162],
            [0.625, 0.695],
            [-0.048, 0.048],
            reflector_gold,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn push_rail_strip(
    mesh: &mut MeshData,
    from: [f32; 3],
    to: [f32; 3],
    side: [f32; 3],
    d_min: f32,
    d_max: f32,
    y0: f32,
    y1: f32,
    color: [f32; 4],
) {
    let pt = |base: [f32; 3], d: f32, y: f32| -> [f32; 3] {
        [base[0] + side[0] * d, base[1] + y, base[2] + side[2] * d]
    };

    // Basis (u = side, v = +Y, w = -along) is right-handed because side = along x up.
    // `from` sits at +w and `to` sits at -w.
    let f0 = pt(from, d_min, y0);
    let f1 = pt(from, d_min, y1);
    let f2 = pt(from, d_max, y1);
    let f3 = pt(from, d_max, y0);
    let t0 = pt(to, d_min, y0);
    let t1 = pt(to, d_min, y1);
    let t2 = pt(to, d_max, y1);
    let t3 = pt(to, d_max, y0);

    push_rail_quad(mesh, f0, f1, f2, f3, color); // from cap (+w)
    push_rail_quad(mesh, t3, t2, t1, t0, color); // to cap (-w)
    push_rail_quad(mesh, f1, t1, t2, f2, color); // top (+y)
    push_rail_quad(mesh, t0, f0, f3, t3, color); // bottom (-y)
    push_rail_quad(mesh, f3, f2, t2, t3, color); // +side
    push_rail_quad(mesh, t0, t1, f1, f0, color); // -side
}

fn push_rail_beam(
    mesh: &mut MeshData,
    from: [f32; 3],
    to: [f32; 3],
    inward: [f32; 3],
    timber_color: [f32; 4],
    channel_color: [f32; 4],
    rub_rail_color: [f32; 4],
) {
    let mut along = vec3_sub(to, from);
    along[1] = 0.0;
    let length = vec3_len(along);
    if length < 0.2 {
        return;
    }
    along = vec3_scale(along, 1.0 / length);
    // side = along x up; (side, up, -along) is right-handed.
    let side = [-along[2], 0.0, along[0]];
    let in_sign = if vec3_dot(inward, side) >= 0.0 {
        1.0_f32
    } else {
        -1.0_f32
    };
    let span = |near_in: f32, far_in: f32| -> (f32, f32) {
        let a = near_in * in_sign;
        let b = far_in * in_sign;
        if a <= b { (a, b) } else { (b, a) }
    };

    // Upper timber flange (y = 0.70..0.78 m, 0.11 m thick on the road-facing side).
    let (d0, d1) = span(0.02, 0.13);
    push_rail_strip(mesh, from, to, side, d0, d1, 0.70, 0.78, timber_color);
    // Recessed middle dark steel shadow channel (y = 0.62..0.70 m, 2.5 cm recessed).
    let (c0, c1) = span(0.02, 0.105);
    push_rail_strip(mesh, from, to, side, c0, c1, 0.62, 0.70, channel_color);
    // Lower timber flange (y = 0.54..0.62 m, 0.11 m thick).
    push_rail_strip(mesh, from, to, side, d0, d1, 0.54, 0.62, timber_color);
    // Slim lower steel rub-rail bar centred at y = 0.34 m.
    let (r0, r1) = span(0.04, 0.10);
    push_rail_strip(mesh, from, to, side, r0, r1, 0.30, 0.38, rub_rail_color);
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use super::*;

    fn tight_curve_course(surface: &str) -> (Course, Field) {
        let radius = 40.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = serde_json::json!({
            "name": "Tight curve guardrail test",
            "kind": "road",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": lap_m, "grade_pct": 0.0}],
            "surfaces": [
                {"start_m": 0.0, "length_m": lap_m, "surface": surface}
            ]
        });
        let course = Course::from_str(&json.to_string()).expect("curve course");
        let raw: Vec<[f32; 3]> = (0..64)
            .map(|i| course.position_at((i as f64 / 64.0) * course.length_m()))
            .collect();
        let field = Field::new(&raw, 1);
        (course, field)
    }

    #[test]
    fn guard_rails_skip_cobblestones_soft_curves_but_keep_smooth_asphalt() {
        let (smooth_course, smooth_field) = tight_curve_course("smooth");
        let smooth_mesh = build_guard_rails_data(&smooth_course, &smooth_field);
        assert!(
            smooth_mesh
                .iter()
                .any(|rails| !rails.mesh.positions.is_empty()),
            "expected highway guardrails on a tight smooth-asphalt curve"
        );

        let (cobble_course, cobble_field) = tight_curve_course("cobblestones-soft");
        let cobble_mesh = build_guard_rails_data(&cobble_course, &cobble_field);
        assert!(
            cobble_mesh.is_empty(),
            "expected no highway guardrails on a cobblestones-soft curve"
        );
    }

    #[test]
    fn long_curved_course_splits_guard_rails_into_ordered_route_buckets() {
        let radius = 220.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = serde_json::json!({
            "name": "Long curve guardrail buckets",
            "kind": "road",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": lap_m, "grade_pct": 0.0}],
            "surfaces": [
                {"start_m": 0.0, "length_m": lap_m, "surface": "smooth"}
            ]
        });
        let course = Course::from_str(&json.to_string()).expect("long arc");
        let raw: Vec<[f32; 3]> = (0..96)
            .map(|i| course.position_at((i as f64 / 96.0) * course.length_m()))
            .collect();
        let field = Field::new(&raw, 1);
        let pieces = build_guard_rails_data(&course, &field);
        assert!(
            pieces.len() >= 3,
            "expected several guard-rail pieces along a {:.0} m lap, got {}",
            lap_m,
            pieces.len()
        );
        let mut prev_end = -1.0_f64;
        for piece in &pieces {
            assert!(piece.travel_start_m <= piece.travel_end_m);
            let span = piece.travel_end_m - piece.travel_start_m;
            assert!(
                span <= 132.0,
                "piece span {span:.1} m should stay within one 128 m bucket plus beam carry"
            );
            assert!(
                piece.travel_start_m >= prev_end - 0.01,
                "pieces should follow route order"
            );
            prev_end = piece.travel_end_m;
            assert!(!piece.mesh.positions.is_empty());
        }
    }
}
