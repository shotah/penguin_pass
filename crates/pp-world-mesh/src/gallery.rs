//! Avalanche galleries and rock tunnel prop placement.

use pp_course::{Course, GalleryKind, LandmarkSide};
use pp_ground::ROAD_BED_CLEARANCE_M;
use pp_world::GalleryMound;

use crate::types::PreparedGalleryPiece;

pub fn in_gallery_road_corridor(course: &Course, distance_m: f64, margin_m: f64) -> bool {
    if !distance_m.is_finite() || margin_m <= 0.0 {
        return false;
    }
    course.galleries().iter().any(|gallery| {
        distance_m >= gallery.start_m - margin_m
            && distance_m <= gallery.start_m + gallery.length_m + margin_m
    })
}

fn road_deck_frame(course: &Course, distance_m: f64) -> ([f32; 3], f32, f32) {
    let at = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let dir_x = tangent[0] / horiz;
    let dir_z = tangent[2] / horiz;
    let yaw = (-dir_x).atan2(-dir_z);
    let pitch = tangent[1].atan2(horiz);
    let position = [at[0], at[1] + 0.08, at[2]];
    (position, yaw, pitch)
}

fn push_gallery_bay(
    out: &mut Vec<PreparedGalleryPiece>,
    course: &Course,
    centre_m: f64,
    step_m: f32,
    open_side: LandmarkSide,
    prop_id: &'static str,
) {
    let (position, mut yaw, mut pitch) = road_deck_frame(course, centre_m);
    if open_side == LandmarkSide::Left {
        yaw += std::f32::consts::PI;
        pitch = -pitch;
    }
    let scale_z = (step_m / 8.0).max(0.5);
    out.push(PreparedGalleryPiece {
        prop_id,
        position,
        yaw,
        pitch,
        scale_z,
        distance_m: centre_m,
    });
}

fn push_tunnel_portal(
    out: &mut Vec<PreparedGalleryPiece>,
    course: &Course,
    distance_m: f64,
    face_forward: bool,
) {
    let (position, mut yaw, mut pitch) = road_deck_frame(course, distance_m);
    if face_forward {
        // Carved facade points along travel (+forward / local +Z).
    } else {
        // Entrance: carved facade faces backward toward the approaching rider.
        yaw += std::f32::consts::PI;
        pitch = -pitch;
    }
    out.push(PreparedGalleryPiece {
        prop_id: "pp_rock_tunnel_portal",
        position,
        yaw,
        pitch,
        scale_z: 1.0,
        distance_m,
    });
}

/// Tile avalanche galleries and rock tunnels along authored `course.galleries()`.
#[must_use]
pub fn plan_gallery_placements(course: &Course) -> Vec<PreparedGalleryPiece> {
    let mut pieces = Vec::new();
    for gallery in course.galleries() {
        match gallery.kind {
            GalleryKind::AvalancheGallery => {
                let n = ((gallery.length_m / 8.0).round().max(1.0)) as usize;
                let step = (gallery.length_m / n as f64) as f32;
                for i in 0..n {
                    let centre = gallery.start_m + (i as f64 + 0.5) * step as f64;
                    push_gallery_bay(
                        &mut pieces,
                        course,
                        centre,
                        step,
                        gallery.open_side,
                        "pp_avalanche_gallery_bay",
                    );
                }
            }
            GalleryKind::RockTunnel => {
                push_tunnel_portal(&mut pieces, course, gallery.start_m + 2.0, false);
                let inner_start = gallery.start_m + 4.0;
                let inner_end = gallery.start_m + gallery.length_m - 4.0;
                let inner_len = (inner_end - inner_start).max(0.0);
                if inner_len > 0.5 {
                    let n = ((inner_len / 8.0).round().max(1.0)) as usize;
                    let step = (inner_len / n as f64) as f32;
                    for i in 0..n {
                        let centre = inner_start + (i as f64 + 0.5) * step as f64;
                        push_gallery_bay(
                            &mut pieces,
                            course,
                            centre,
                            step,
                            gallery.open_side,
                            "pp_rock_tunnel_bay",
                        );
                    }
                }
                push_tunnel_portal(
                    &mut pieces,
                    course,
                    gallery.start_m + gallery.length_m - 2.0,
                    true,
                );
            }
        }
    }
    pieces
}

/// Mountainside spurs anchoring authored galleries and rock tunnels into terrain.
#[must_use]
pub fn gallery_mounds_for_course(course: &Course) -> Vec<GalleryMound> {
    let mut mounds = Vec::new();
    for gallery in course.galleries() {
        let mid_m = gallery.start_m + gallery.length_m * 0.5;
        let at = course.position_at(mid_m);
        let tangent = course.tangent_at(mid_m);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let dir_x = tangent[0] / horiz;
        let dir_z = tangent[2] / horiz;
        let slope_y = tangent[1] / horiz;
        let base_y = at[1] - ROAD_BED_CLEARANCE_M;
        let (cliff_side, half_length_m, peak_height_m) = match gallery.kind {
            GalleryKind::AvalancheGallery => {
                let cliff_side = if gallery.open_side == LandmarkSide::Right {
                    -1
                } else {
                    1
                };
                (cliff_side, gallery.length_m as f32 * 0.5, 16.5_f32)
            }
            GalleryKind::RockTunnel => {
                (0, (gallery.length_m as f32 * 0.5 - 3.5).max(8.0), 13.5_f32)
            }
        };
        mounds.push(GalleryMound {
            x: at[0],
            z: at[2],
            dir_x,
            dir_z,
            base_y,
            slope_y,
            half_length_m,
            cliff_side,
            peak_height_m,
        });
    }
    mounds
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod gallery_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::plan_gallery_placements;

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
    fn millbrook_rock_tunnel_gallery_distances_stay_on_tunnel_path() {
        let course = Course::millbrook_crossing();
        let pieces = plan_gallery_placements(&course);
        let rock_tunnel: Vec<_> = pieces
            .iter()
            .filter(|piece| {
                piece.prop_id == "pp_rock_tunnel_bay" || piece.prop_id == "pp_rock_tunnel_portal"
            })
            .collect();
        assert!(
            !rock_tunnel.is_empty(),
            "Millbrook should place rock tunnel galleries"
        );
        for piece in rock_tunnel {
            assert!(
                piece.distance_m > 2_100.0 && piece.distance_m < 2_220.0,
                "tunnel piece should map near ~2127–2199 m, got {}",
                piece.distance_m
            );
            assert!(
                (piece.distance_m - 4_512.0).abs() > 100.0,
                "XZ-nearest overpass snap would land near ~4512 m"
            );
        }
    }
}
