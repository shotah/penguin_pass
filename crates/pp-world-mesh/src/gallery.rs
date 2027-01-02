//! Avalanche galleries and rock tunnel prop placement.

use pp_course::{Course, CourseCliff, GalleryKind, LandmarkSide};
use pp_ground::{CLIFF_ALONG_TAPER_M, Cliff, ROAD_BED_CLEARANCE_M};
use pp_world::{GalleryMound, TunnelPortal};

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
        scale_y: 1.0,
        scale_z,
        distance_m: centre_m,
        is_cliff: false,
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
        scale_y: 1.0,
        scale_z: 1.0,
        distance_m,
        is_cliff: false,
    });
}

// Hash mix for placement, not a cryptographic salt.
fn cliff_crease_unit(distance_m: f64, mix: u32) -> f32 {
    let mut x = (distance_m * 10.0).round() as u32 ^ mix.wrapping_mul(0x9E37_79B9);
    x ^= x >> 16;
    x = x.wrapping_mul(0x7FEB_352D);
    x ^= x >> 15;
    x = x.wrapping_mul(0x846C_A68B);
    x ^= x >> 16;
    (x % 1000) as f32 / 999.0
}

fn cliff_mesh_rise_m(prop_id: &str) -> f32 {
    match prop_id {
        "pp_cliff_granite_a" => 8.2,
        "pp_cliff_granite_b" => 11.2,
        "pp_cliff_coast_a" => 14.8,
        "pp_cliff_coast_b" => 12.2,
        "pp_headland_rock_a" => 3.4,
        "pp_headland_rock_b" => 2.35,
        "pp_crater_rim_rock" => 11.4,
        "pp_basalt_column_a" => 4.6,
        "pp_basalt_column_b" => 3.85,
        "pp_rock_crag_basalt" => 2.8,
        "pp_rock_slab_basalt" => 1.9,
        "pp_cinder_block_a" => 1.78,
        "pp_cinder_block_b" => 1.56,
        _ => 10.4,
    }
}

fn cliff_along_env(start_m: f64, end_m: f64, along: f64) -> f32 {
    let taper = f64::from(CLIFF_ALONG_TAPER_M);
    let t = if along < start_m {
        ((start_m - along) / taper).clamp(0.0, 1.0) as f32
    } else if along > end_m {
        ((along - end_m) / taper).clamp(0.0, 1.0) as f32
    } else {
        0.0
    };
    1.0 - t * t * (3.0 - 2.0 * t)
}

#[allow(clippy::too_many_arguments)]
fn push_cliff_crease(
    pieces: &mut Vec<PreparedGalleryPiece>,
    course: &Course,
    cliff: &CourseCliff,
    side: f32,
    along: f64,
    lateral: f32,
    row: u32,
    salt_key: f64,
) {
    let u_yaw = cliff_crease_unit(salt_key, 26);
    let u_pitch = cliff_crease_unit(salt_key, 30);
    let u_scale = cliff_crease_unit(salt_key, 42);
    let u_height = cliff_crease_unit(salt_key, 48);
    let u_mesh = cliff_crease_unit(salt_key, 56);
    let u_poke = cliff_crease_unit(salt_key, 71);
    let u_sink = cliff_crease_unit(salt_key, 83);
    let at = course.position_at(along);
    let tangent = course.tangent_at(along);
    let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(1.0e-6);
    let dir_x = tangent[0] / horiz;
    let dir_z = tangent[2] / horiz;
    let right_x = -dir_z;
    let right_z = dir_x;
    let x = at[0] + right_x * lateral * side;
    let z = at[2] + right_z * lateral * side;
    let yaw = (-dir_x).atan2(-dir_z)
        + if side < 0.0 {
            0.0
        } else {
            std::f32::consts::PI
        }
        + (u_yaw - 0.5) * std::f32::consts::TAU;
    let is_gorge = course.theme() == "gorge";
    let prop_id = if course.theme() == "volcanic" {
        // Mix scoria talus boulders, hexagonal basalt columns, angular basalt crags, and
        // monumental cleaved buttresses so volcanic cliffs read as organic lava geology
        // rather than a stamped row of one rock.
        if row == 0 {
            if u_mesh < 0.22 {
                "pp_cinder_block_a"
            } else if u_mesh < 0.42 {
                "pp_cinder_block_b"
            } else if u_mesh < 0.58 {
                "pp_basalt_column_a"
            } else if u_mesh < 0.72 {
                "pp_basalt_column_b"
            } else if u_mesh < 0.84 {
                "pp_rock_crag_basalt"
            } else if u_mesh < 0.93 {
                "pp_rock_slab_basalt"
            } else {
                "pp_crater_rim_rock"
            }
        } else if u_mesh < 0.44 {
            "pp_crater_rim_rock"
        } else if u_mesh < 0.66 {
            "pp_basalt_column_a"
        } else if u_mesh < 0.84 {
            "pp_basalt_column_b"
        } else {
            "pp_rock_crag_basalt"
        }
    } else if is_gorge {
        if row == 0 && u_mesh < 0.30 {
            if u_mesh < 0.16 {
                "pp_headland_rock_a"
            } else {
                "pp_headland_rock_b"
            }
        } else if u_mesh < 0.52 {
            "pp_cliff_coast_a"
        } else if u_mesh < 0.74 {
            "pp_cliff_coast_b"
        } else if u_mesh < 0.87 {
            "pp_cliff_granite_a"
        } else {
            "pp_cliff_granite_b"
        }
    } else if u_mesh < 1.0 / 3.0 {
        "pp_cliff_granite_a"
    } else if u_mesh < 2.0 / 3.0 {
        "pp_cliff_granite_b"
    } else {
        "pp_cliff_granite_c"
    };
    let env = cliff_along_env(cliff.start_m, cliff.start_m + cliff.length_m, along);
    let mesh_top = cliff.crest_height_m * env.max(0.18);
    let is_toe_boulder = matches!(
        prop_id,
        "pp_headland_rock_a"
            | "pp_headland_rock_b"
            | "pp_cinder_block_a"
            | "pp_cinder_block_b"
            | "pp_rock_slab_basalt"
    );
    let is_basalt_column = matches!(
        prop_id,
        "pp_basalt_column_a" | "pp_basalt_column_b" | "pp_rock_crag_basalt"
    );
    let target_top = if is_toe_boulder {
        (1.9 + u_height * 2.8) * env.max(0.45)
    } else if is_basalt_column {
        if row == 0 {
            (3.4 + u_height * 3.8) * env.max(0.45)
        } else {
            (6.0 + u_height * 5.2).min(mesh_top * 0.92) * env.max(0.45)
        }
    } else if row == 0 {
        // Lower face buttresses and fractured shoulders: irregular height breakup.
        mesh_top * (0.44 + u_height * 0.44)
    } else if u_poke > 0.86 {
        // Occasional proud crag rib breaking above the rim skyline.
        mesh_top * (1.04 + (u_poke - 0.86) * 0.95)
    } else {
        mesh_top * (0.68 + u_height * 0.34)
    };
    let rise = cliff_mesh_rise_m(prop_id);
    let scale_y = if is_toe_boulder {
        ((target_top + 0.3) / rise).clamp(0.70, 1.65)
    } else if is_basalt_column {
        ((target_top + 0.35) / rise).clamp(0.80, 1.85)
    } else {
        ((target_top + 0.4) / rise).clamp(0.35, 1.38)
    };
    let sink_y = if is_toe_boulder {
        0.25 + u_sink * 0.45
    } else if is_basalt_column && row == 1 {
        // Seat mid-face basalt columns higher up the sloped escarpment face.
        -(1.6 + u_sink * 2.8)
    } else {
        0.4 + u_sink * 1.4
    };
    pieces.push(PreparedGalleryPiece {
        prop_id,
        position: [x, at[1] - sink_y, z],
        yaw,
        pitch: (u_pitch - 0.5) * 0.28,
        scale_y,
        scale_z: 0.76 + u_scale * 0.72,
        distance_m: along,
        is_cliff: true,
    });
}

/// Rock crease meshes along authored cliff faces, kept outside the toe.
///
/// Clustered buttresses and lower talus boulders with organic gaps, height
/// variation, and lateral stagger so raw cliff rock and sculpted crags break
/// up the silhouette instead of forming a uniform stamped wall.
#[must_use]
pub fn plan_cliff_crease_placements(course: &Course) -> Vec<PreparedGalleryPiece> {
    let mut pieces = Vec::new();
    for cliff in course.cliffs() {
        let side = if cliff.side == LandmarkSide::Left {
            -1.0_f32
        } else {
            1.0
        };
        let taper = f64::from(CLIFF_ALONG_TAPER_M);
        let pack_start = cliff.start_m - taper;
        let pack_end = cliff.start_m + cliff.length_m + taper;
        let mut distance_m = pack_start;
        loop {
            let u_step = cliff_crease_unit(distance_m, 11);
            let u_gap = cliff_crease_unit(distance_m, 19);
            for row in 0..2 {
                let mix = 17 + row * 97;
                let u_skip = cliff_crease_unit(distance_m, mix + 5);
                // Leave natural rocky alcoves where sculpted terrain cliff face reads between crags.
                if (row == 0 && u_skip < 0.22) || (row == 1 && u_skip < 0.28) {
                    continue;
                }
                let u_along = cliff_crease_unit(distance_m, mix);
                let u_lat = cliff_crease_unit(distance_m, mix + 12);
                let along =
                    (distance_m + f64::from(u_along - 0.5) * 2.8).clamp(pack_start, pack_end);
                let run = (cliff.crest_m - cliff.toe_m).max(0.0);
                let lateral = if row == 0 {
                    (cliff.toe_m + 1.6 + u_lat * 2.8).min(cliff.crest_m + 0.8)
                } else {
                    // On wide sloped escarpments (`run > 6 m`), seat mid-face crags partway up
                    // the slope instead of burying them deep behind `crest_m`.
                    let mid_offset = if run > 6.0 {
                        cliff.toe_m + (run * 0.42).clamp(2.8, 6.2)
                    } else {
                        cliff.crest_m - 0.8
                    };
                    (mid_offset + u_lat * 3.2).min(cliff.crest_m + 2.4)
                };
                push_cliff_crease(
                    &mut pieces,
                    course,
                    cliff,
                    side,
                    along,
                    lateral,
                    row,
                    distance_m + f64::from(row) * 0.37,
                );
            }
            if distance_m >= pack_end {
                break;
            }
            // Alternate tighter crag clusters with wider weathered stretches.
            let step = if u_gap > 0.78 {
                8.2 + f64::from(u_step) * 4.2
            } else {
                4.6 + f64::from(u_step) * 3.2
            };
            distance_m = (distance_m + step).min(pack_end);
        }
    }
    pieces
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
        let (cliff_side, half_length_m, peak_height_m, portals) = match gallery.kind {
            GalleryKind::AvalancheGallery => {
                let cliff_side = if gallery.open_side == LandmarkSide::Right {
                    -1
                } else {
                    1
                };
                (cliff_side, gallery.length_m as f32 * 0.5, 16.5_f32, None)
            }
            GalleryKind::RockTunnel => {
                let portal_at = |center_m: f64, outward_sign: f32| -> TunnelPortal {
                    let p = course.position_at(center_m);
                    let t = course.tangent_at(center_m);
                    let h = (t[0] * t[0] + t[2] * t[2]).sqrt().max(1.0e-6);
                    let dx = t[0] / h;
                    let dz = t[2] / h;
                    let sy = t[1] / h;
                    let out_x = dx * outward_sign;
                    let out_z = dz * outward_sign;
                    let slope_out_y = sy * outward_sign;
                    // `pp_rock_tunnel_portal` centre sits 2.0 m behind the carved front facade.
                    TunnelPortal {
                        x: p[0] + out_x * 2.0,
                        z: p[2] + out_z * 2.0,
                        out_x,
                        out_z,
                        road_y: p[1] + slope_out_y * 2.0 - ROAD_BED_CLEARANCE_M,
                        slope_out_y,
                    }
                };
                let entrance = portal_at(gallery.start_m + 2.0, -1.0);
                let exit = portal_at(gallery.start_m + gallery.length_m - 2.0, 1.0);
                (
                    0,
                    (gallery.length_m as f32 * 0.5 - 3.5).max(8.0),
                    13.5_f32,
                    Some([entrance, exit]),
                )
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
            portals,
        });
    }
    mounds
}

/// Authored course `cliffs` converted to [`Cliff`] operators on a closed course field.
#[must_use]
pub fn cliffs_for_course(course: &Course) -> Vec<Cliff> {
    let mut cliffs = Vec::new();
    for cliff in course.cliffs() {
        let mid_m = cliff.start_m + cliff.length_m * 0.5;
        let at = course.position_at(mid_m);
        let tangent = course.tangent_at(mid_m);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let dir_x = tangent[0] / horiz;
        let dir_z = tangent[2] / horiz;
        let slope_y = tangent[1] / horiz;
        let base_y = at[1] - ROAD_BED_CLEARANCE_M;
        let cliff_side = match cliff.side {
            LandmarkSide::Left => -1,
            LandmarkSide::Right => 1,
            _ => continue,
        };
        let mut span_xz = Vec::new();
        let mut sample_m = cliff.start_m;
        let end_m = cliff.start_m + cliff.length_m;
        while sample_m < end_m {
            let p = course.position_at(sample_m);
            span_xz.push([p[0], p[2]]);
            sample_m += 4.0;
        }
        let end = course.position_at(end_m);
        span_xz.push([end[0], end[2]]);
        cliffs.push(Cliff {
            x: at[0],
            z: at[2],
            dir_x,
            dir_z,
            base_y,
            slope_y,
            half_length_m: cliff.length_m as f32 * 0.5,
            cliff_side,
            toe_m: cliff.toe_m,
            crest_m: cliff.crest_m,
            crest_height_m: cliff.crest_height_m,
            slope_limit: cliff.slope_limit,
            fade_m: cliff.fade_m,
            span_xz,
        });
    }
    cliffs
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod gallery_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::{cliffs_for_course, plan_cliff_crease_placements, plan_gallery_placements};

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
    fn closed_course_field_raises_authored_cliff_and_protects_carriageway() {
        use std::str::FromStr;

        use pp_course::LandmarkSide;

        let plain_json = line_course_json("");
        let cliff_json = line_course_json(
            r#",
            "cliffs": [{"start_m": 100.0, "length_m": 40.0, "side": "left"}]
        "#,
        );
        let plain = Course::from_str(&plain_json).expect("plain line");
        let with_cliff = Course::from_str(&cliff_json).expect("line with cliff");
        assert_eq!(with_cliff.cliffs().len(), 1);

        let samples = sample_centerline(&with_cliff);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let theme = Theme::builtin();
        let field_plain = closed_course_field(&plain, &raw, &theme);
        let field_cliff = closed_course_field(&with_cliff, &raw, &theme);

        let cliff = &with_cliff.cliffs()[0];
        let mid_m = cliff.start_m + cliff.length_m * 0.5;
        let at = with_cliff.position_at(mid_m);
        let tangent = with_cliff.tangent_at(mid_m);
        let horiz = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
            .sqrt()
            .max(1.0e-6);
        let dir_x = tangent[0] / horiz;
        let dir_z = tangent[2] / horiz;
        let right_x = -dir_z;
        let right_z = dir_x;
        let cliff_side = if cliff.side == LandmarkSide::Left {
            -1_f32
        } else {
            1.0
        };
        let across_crest = cliff.crest_m * cliff_side;
        let crest_x = at[0] + right_x * across_crest;
        let crest_z = at[2] + right_z * across_crest;

        let plain_crest = field_plain.height(crest_x, crest_z);
        let cliff_crest = field_cliff.height(crest_x, crest_z);
        assert!(
            cliff_crest > plain_crest + 0.5,
            "cliff crest must rise ({cliff_crest:.2} vs {plain_crest:.2})"
        );

        let plain_road = field_plain.height(at[0], at[2]);
        let cliff_road = field_cliff.height(at[0], at[2]);
        assert!(
            (cliff_road - plain_road).abs() < 0.05,
            "carriageway unchanged ({cliff_road:.4} vs {plain_road:.4})"
        );

        let built = cliffs_for_course(&with_cliff);
        assert_eq!(built.len(), 1);
        assert_eq!(built[0].cliff_side, -1);

        let penguin = Course::penguin_pass();
        let creases = plan_cliff_crease_placements(&penguin);
        assert!(
            creases.len() >= 3,
            "Penguin Pass cliff should place crease meshes"
        );
        assert!(
            creases.iter().all(|piece| piece.is_cliff),
            "cliff crease pieces should be marked is_cliff"
        );
        assert!(
            plan_gallery_placements(&penguin)
                .iter()
                .all(|piece| !piece.is_cliff),
            "tunnel and gallery pieces should stay is_cliff false"
        );
        let cliff = &penguin.cliffs()[0];
        let end_m = cliff.start_m + cliff.length_m;
        let taper = f64::from(pp_ground::CLIFF_ALONG_TAPER_M);
        assert!(
            creases
                .iter()
                .any(|piece| piece.distance_m <= cliff.start_m - taper + 2.0),
            "opening taper should keep the same random crease pack"
        );
        assert!(
            creases
                .iter()
                .any(|piece| piece.distance_m >= end_m + taper - 2.0),
            "closing taper should keep the same random crease pack"
        );
        let gaps: Vec<f64> = creases
            .windows(2)
            .map(|pair| pair[1].distance_m - pair[0].distance_m)
            .collect();
        assert!(
            gaps.iter().any(|gap| (gap - gaps[0]).abs() > 0.4),
            "crease spacing should vary, got {gaps:?}"
        );
        assert!(
            gaps.iter().any(|gap| gap.abs() < 1.0),
            "crease rows should pack beside each other, got {gaps:?}"
        );
        let yaws: Vec<f32> = creases.iter().map(|piece| piece.yaw).collect();
        assert!(
            yaws.windows(2).any(|pair| (pair[1] - pair[0]).abs() > 0.80),
            "neighbouring crease yaw should jump, got {yaws:?}"
        );
        let mut run = 1usize;
        let mut longest = 1usize;
        for pair in creases.windows(2) {
            if pair[0].prop_id == pair[1].prop_id {
                run += 1;
                longest = longest.max(run);
            } else {
                run = 1;
            }
        }
        assert!(
            longest <= 5,
            "crease mesh choice should not stamp a long run, longest={longest}"
        );
        let mut saw_a = false;
        let mut saw_b = false;
        let mut saw_c = false;
        let mut heights = Vec::new();
        for piece in &creases {
            match piece.prop_id {
                "pp_cliff_granite_a" => saw_a = true,
                "pp_cliff_granite_b" => saw_b = true,
                "pp_cliff_granite_c" => saw_c = true,
                other => panic!("unexpected crease mesh {other}"),
            }
            heights.push(piece.scale_y);
        }
        assert!(
            saw_a && saw_b && saw_c,
            "crease meshes should mix granite cliff shapes a, b, and c"
        );
        assert!(
            heights
                .iter()
                .any(|height| (height - heights[0]).abs() > 0.05),
            "crease heights should vary, got {heights:?}"
        );
        let crest = cliff.crest_height_m;
        let mut buried = 0usize;
        let mut poked = 0usize;
        for piece in &creases {
            let rise = match piece.prop_id {
                "pp_cliff_granite_a" => 8.2,
                "pp_cliff_granite_b" => 11.2,
                _ => 10.4,
            };
            let top = -0.4 + rise * piece.scale_y;
            if top <= crest * 1.05 {
                buried += 1;
            } else {
                poked += 1;
            }
        }
        assert!(
            buried > poked * 4,
            "most crease tops should stay under the face mesh, buried={buried} poked={poked}"
        );
    }

    #[test]
    fn volcanic_cliff_creases_use_crater_rim_rock() {
        let course: Course = include_str!("../../../godot/routes/crater_bore/route.json")
            .parse()
            .expect("crater_bore route");
        assert_eq!(course.theme(), "volcanic");
        let creases = plan_cliff_crease_placements(&course);
        assert!(
            !creases.is_empty(),
            "crater_bore authored cliffs should emit volcanic crease meshes"
        );
        let mut distinct = std::collections::HashSet::new();
        for piece in &creases {
            assert!(
                matches!(
                    piece.prop_id,
                    "pp_crater_rim_rock"
                        | "pp_basalt_column_a"
                        | "pp_basalt_column_b"
                        | "pp_cinder_block_a"
                        | "pp_cinder_block_b"
                        | "pp_rock_crag_basalt"
                        | "pp_rock_slab_basalt"
                ),
                "volcanic cliffs should use volcanic basalt/scoria family instead of alpine granite, got {}",
                piece.prop_id
            );
            distinct.insert(piece.prop_id);
        }
        assert!(
            distinct.contains("pp_crater_rim_rock") && distinct.len() >= 4,
            "volcanic cliffs should mix multiple volcanic rock silhouettes, got {distinct:?}"
        );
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
