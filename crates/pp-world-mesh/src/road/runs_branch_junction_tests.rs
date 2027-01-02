use std::str::FromStr;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8};

use pp_core::RoadSurface;
use pp_course::{Course, LandmarkSide};
use pp_theme::Theme;
use pp_world::{Field, PlacedLandmark};

use crate::bake::{PrepareLandmarksFn, prepare_closed_world};
use crate::bridges::plan_bridges;
use crate::furniture::{plan_branch_road_furniture, plan_zone_furniture};
use crate::geom::TERRAIN_ROAD_DIST_MAX_M;
use crate::road::ribbon::flat_right;
use crate::road::{
    BRANCH_EDGE_START_M, BRANCH_MAIN_EDGE_MIN_M, BRANCH_SEAM_BLEND_END_M, BRANCH_TAIL_TAPER_M,
    BRANCH_TERRAIN_LIFT_M, RIBBON_WIDTH_M, branch_road_run_kind, build_branch_road_ribbon_data,
    center_points_from_samples, keep_scatter_clear_of_branch_roads, main_road_carriageway_y_at,
    main_road_deck_y_at, plan_branch_road_runs, plan_road_runs, smoothed_road_bank_rad,
};
use crate::terrain::build_chunk_mesh;
use crate::terrain::{closed_course_field, crossing_travel_spans, sample_centerline};
use crate::types::{CenterPoint, MeshData, RoadRunKind};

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
fn branch_roads_build_flared_ribbons_stage_sign_and_gate_and_clear_junction() {
    let json = line_course_json(
        r#",
            "zones": [{
                "id": "village_walls",
                "start_m": 0.0,
                "end_m": 240.0,
                "enclosure": "village-lane",
                "furniture": "stone-wall"
            }],
            "branch_roads": [
                {
                    "at_m": 90.0,
                    "side": "right",
                    "angle_deg": 90.0,
                    "length_m": 55.0,
                    "width_m": 5.8,
                    "surface": "smooth",
                    "grade_pct": 2.0,
                    "closed_gate": true
                },
                {
                    "at_m": 165.0,
                    "side": "left",
                    "angle_deg": 65.0,
                    "length_m": 45.0,
                    "width_m": 4.8,
                    "surface": "gravel",
                    "grade_pct": -1.5,
                    "closed_gate": false
                }
            ]"#,
    );
    let course = Course::from_str(&json).expect("branch road course");
    let field = field_for(&course);
    assert_eq!(field.branch_roads().len(), 2);

    // 1. Flared spur ribbons: one per branch, matching surface kind, tucked under main deck,
    //    wider at the junction mouth (0..7 m), terrain-hugging past the shoulder, and softly
    //    tapered below ground over the last 5 m.
    let runs = plan_branch_road_runs(&field, Some(&course), 10);
    assert_eq!(runs.len(), 2);
    assert_eq!(runs[0].kind, RoadRunKind::Asphalt);
    assert_eq!(runs[0].index, 10);
    assert_eq!(runs[1].kind, RoadRunKind::RoadGravel);
    assert_eq!(runs[1].index, 11);
    for (run, polyline) in runs.iter().zip(field.branch_roads()) {
        assert!(
            !run.mesh.positions.is_empty(),
            "branch run should emit triangles"
        );
        assert_eq!(run.mesh.positions.len(), run.mesh.normals.len());
        assert_eq!(run.mesh.positions.len(), run.mesh.uvs.len());
        assert_eq!(run.mesh.tangents.len(), run.mesh.positions.len() * 4);
        let at_m = polyline.branch.at_m;
        assert_eq!(run.travel_start_m, at_m);
        assert_eq!(run.travel_end_m, at_m);
    }

    // Verify flared apron width, starting tuck below main asphalt, terrain-hugging lift,
    // and far-end soft taper below ground on the 90° right-hand spur.
    let spur0 = &field.branch_roads()[0];
    let mesh0 = &runs[0].mesh;
    let p0 = spur0.samples[0].position;
    let (_, main_deck_y, _) = main_road_deck_y_at(Some(&course), &field, p0[0], p0[2]);

    let span_at_s = |target_s: f32| -> (f32, f32, [f32; 3]) {
        let mut min_lat = f32::INFINITY;
        let mut max_lat = f32::NEG_INFINITY;
        let mut carriage_pos = [f32::NAN; 3];
        let sample = if target_s < 0.0 {
            spur0.samples[0]
        } else {
            spur0.sample_at(target_s)
        };
        let [rx, rz] = sample.right_xz;
        for (pos, uv) in mesh0.positions.iter().zip(&mesh0.uvs) {
            if (uv[1] - target_s).abs() < 0.05 {
                let lat = (pos[0] - sample.position[0]) * rx + (pos[2] - sample.position[2]) * rz;
                min_lat = min_lat.min(lat);
                max_lat = max_lat.max(lat);
                if (uv[0] - 1.5 / 9.0).abs() < 0.02 {
                    carriage_pos = *pos;
                }
            }
        }
        (max_lat - min_lat, carriage_pos[1], carriage_pos)
    };

    let mid_s = spur0
        .samples
        .iter()
        .find(|sample| sample.s_m >= 10.0)
        .expect("mid spur sample")
        .s_m;
    let (mouth_w, seam_y, _) = span_at_s(BRANCH_EDGE_START_M);
    let (mid_w, clear_y, mid_pos) = span_at_s(mid_s);
    let (_, tip_y, tip_pos) = span_at_s(spur0.branch.length_m);
    let mid_ground_y = field.height(mid_pos[0], mid_pos[2]);
    let tip_ground_y = field.height(tip_pos[0], tip_pos[2]);

    assert!(
        (mouth_w - (5.8 + 3.6)).abs() < 0.15,
        "junction mouth should flare by +1.8 m per side: got {mouth_w:.2}"
    );
    assert!(
        (mid_w - 5.8).abs() < 0.15,
        "spur width past flare span should settle to nominal 5.8 m: got {mid_w:.2}"
    );
    assert!(
        seam_y <= main_deck_y - 0.02 && seam_y >= main_deck_y - 0.05,
        "leading edge at main_dist=2.32 m should tuck cleanly under outer white edge stripe: got {seam_y:.4} vs {main_deck_y:.4}"
    );
    assert!(
        (clear_y - (mid_ground_y + BRANCH_TERRAIN_LIFT_M)).abs() < 0.05,
        "clear spur carriageway should hug field.height + 0.06: got {clear_y:.4} vs {:.4}",
        mid_ground_y + BRANCH_TERRAIN_LIFT_M
    );
    // Zero branch vertices inside the black asphalt carriageway (`main_dist < 2.25 m`),
    // and any edge vertex inside `<= 2.42 m` stays strictly tucked below the main deck.
    for run in &runs {
        assert!(run.is_branch, "branch road run must be flagged is_branch");
        for pos in &run.mesh.positions {
            let (main_dist, local_main_deck_y) =
                main_road_carriageway_y_at(Some(&course), &field, pos[0], pos[2]);
            assert!(
                main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                "branch vertex must never enter main black asphalt (< 2.25 m): got main_dist={main_dist:.3}"
            );
            if main_dist <= 2.42 {
                assert!(
                    pos[1] <= local_main_deck_y - 0.02,
                    "branch edge vertex at main_dist={main_dist:.2} must stay under white edge line ({:.4} vs {:.4})",
                    pos[1],
                    local_main_deck_y
                );
            }
        }
    }
    assert!(
        tip_y < tip_ground_y - 0.15,
        "far end should taper cleanly below ground: got {tip_y:.4} vs ground {tip_ground_y:.4}"
    );

    // 2. Auto-staged junction signs (2) and barrier gate (1, only where closed_gate: true).
    let staged = plan_branch_road_furniture(&course, &field);
    let signs: Vec<_> = staged
        .iter()
        .filter(|piece| piece.prop_id == "pp_road_junction_sign")
        .collect();
    let gates: Vec<_> = staged
        .iter()
        .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
        .collect();
    assert_eq!(signs.len(), 2, "every branch road gets one junction sign");
    assert_eq!(gates.len(), 1, "only closed_gate: true gets a barrier gate");
    for sign in &signs {
        let main_dist = field.road(sign.position[0], sign.position[2]).0;
        assert!(
            main_dist >= 4.6,
            "junction sign must sit >= 4.6 m from main road centerline: got {main_dist:.2}"
        );
        let ground = field.height(sign.position[0], sign.position[2]);
        assert!(
            (sign.position[1] - ground).abs() < 1.0e-3,
            "junction sign should be seated on field.height(x, z)"
        );
    }
    let gate = gates[0];
    let gate_sample = spur0.sample_at(16.0);
    assert!(
        (gate.position[0] - gate_sample.position[0]).abs() < 1.0e-3
            && (gate.position[1] - gate_sample.position[1]).abs() < 1.0e-3
            && (gate.position[2] - gate_sample.position[2]).abs() < 1.0e-3,
        "barrier gate should sit on spur centerline at s = 16 m"
    );
    // Verify local X (boom axis) is perpendicular to spur tangent and local -Z faces back toward main road.
    let (sin_y, cos_y) = gate.yaw.sin_cos();
    let boom_x = [cos_y, -sin_y];
    let front_neg_z = [-sin_y, -cos_y];
    let tan_h = spur0.sample_at(16.0).tangent;
    let tan_len = tan_h[0].hypot(tan_h[2]).max(1.0e-5);
    let tx = tan_h[0] / tan_len;
    let tz = tan_h[2] / tan_len;
    assert!(
        (boom_x[0] * tx + boom_x[1] * tz).abs() < 1.0e-3,
        "barrier gate boom must be perpendicular to spur tangent"
    );
    assert!(
        front_neg_z[0] * (-tx) + front_neg_z[1] * (-tz) > 0.999,
        "barrier gate front face (-Z) must face back toward the main road"
    );

    // 3. Roadside furniture opens cleanly across the right-hand junction mouth at s = 90 m
    //    while keeping the opposite (left) side wall intact.
    let zone_furniture = plan_zone_furniture(&course, &field, &[], &[]);
    let at90 = course.position_at(90.0);
    let tan90 = course.tangent_at(90.0);
    let h90 = tan90[0].hypot(tan90[2]).max(1.0e-5);
    let (fx90, fz90) = (tan90[0] / h90, tan90[2] / h90);
    let (rx90, rz90) = (-fz90, fx90);
    let right_mouth_blocks = zone_furniture
        .iter()
        .filter(|piece| {
            let dx = piece.position[0] - at90[0];
            let dz = piece.position[2] - at90[2];
            let along = dx * fx90 + dz * fz90;
            let lateral = dx * rx90 + dz * rz90;
            along.abs() <= 5.5 && lateral > 0.0
        })
        .count();
    let left_opposite_walls = zone_furniture
        .iter()
        .filter(|piece| {
            let dx = piece.position[0] - at90[0];
            let dz = piece.position[2] - at90[2];
            let along = dx * fx90 + dz * fz90;
            let lateral = dx * rx90 + dz * rz90;
            along.abs() <= 6.0 && lateral < 0.0
        })
        .count();
    assert_eq!(
        right_mouth_blocks, 0,
        "stone wall must open cleanly across the right-hand branch road mouth"
    );
    assert!(
        left_opposite_walls > 0,
        "opposite-side stone wall should remain intact across the junction"
    );

    // 4. Scatter clearance rejects every point within half_width + 2.8 m of a branch road.
    let mid_spur = spur0.sample_at(24.0);
    assert!(
        !keep_scatter_clear_of_branch_roads(&field, mid_spur.position[0], mid_spur.position[2]),
        "scatter on branch centerline must be rejected"
    );
    let edge_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 1.5);
    let edge_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 1.5);
    assert!(
        !keep_scatter_clear_of_branch_roads(&field, edge_x, edge_z),
        "scatter inside half_width + 2.8 m must be rejected"
    );
    let far_x = mid_spur.position[0] + mid_spur.right_xz[0] * (5.8 * 0.5 + 4.0);
    let far_z = mid_spur.position[2] + mid_spur.right_xz[1] * (5.8 * 0.5 + 4.0);
    assert!(
        keep_scatter_clear_of_branch_roads(&field, far_x, far_z),
        "scatter outside half_width + 2.8 m should be kept"
    );

    // 5. Full prepare_closed_world wires set_branch_roads, branch ribbons, and staged props.
    let cancel = AtomicBool::new(false);
    let progress = AtomicU8::new(0);
    fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<PlacedLandmark> {
        Vec::new()
    }
    let prepared = prepare_closed_world(
        Arc::new(course),
        Theme::builtin(),
        false,
        &cancel,
        &progress,
        noop_landmarks,
    )
    .expect("prepare closed world with branch roads");
    assert_eq!(prepared.field.branch_roads().len(), 2);
    assert!(
        prepared.road_runs.len() >= 3,
        "main road + 2 branch road ribbons should be present, got {}",
        prepared.road_runs.len()
    );
    assert_eq!(
        prepared
            .furniture
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_junction_sign")
            .count(),
        2
    );
    assert_eq!(
        prepared
            .furniture
            .iter()
            .filter(|piece| piece.prop_id == "pp_road_barrier_gate")
            .count(),
        1
    );
    for chunk in &prepared.scatter_chunks {
        for inst in &chunk.instances {
            assert!(
                keep_scatter_clear_of_branch_roads(
                    &prepared.field,
                    inst.position[0],
                    inst.position[2]
                ),
                "prepared scatter instance landed inside branch road clearance zone"
            );
        }
    }
}

#[test]
fn branch_road_surface_kind_maps_all_surfaces() {
    assert_eq!(
        branch_road_run_kind(RoadSurface::Smooth),
        RoadRunKind::Asphalt
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::CobblestonesHard),
        RoadRunKind::Cobble
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::CobblestonesSoft),
        RoadRunKind::Cobble
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::BrickRoad),
        RoadRunKind::Brick
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::Gravel),
        RoadRunKind::RoadGravel
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::OffRoad),
        RoadRunKind::RoadDirt
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::SaltFlat),
        RoadRunKind::RoadSalt
    );
    assert_eq!(
        branch_road_run_kind(RoadSurface::WoodenBoards),
        RoadRunKind::TrailPlank
    );
}

#[test]
fn penguin_pass_all_seven_branch_junctions_clear_banked_asphalt_and_hug_terrain() {
    let course = Course::penguin_pass();
    let samples_godot = sample_centerline(&course);
    let samples = center_points_from_samples(&samples_godot);
    let crossing_spans = crossing_travel_spans(&course);
    let main_runs = plan_road_runs(&course, &samples, &crossing_spans, &Default::default());
    assert!(
        main_runs.iter().all(|run| !run.is_branch),
        "main road runs must have is_branch = false so they draw ahead of branch spurs"
    );
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let theme = Theme::builtin();
    let mut field = closed_course_field(&course, &raw, &theme);
    field.set_branch_roads(&course);
    field.set_pads(Vec::new());
    let ground = pp_world::plan(&field);

    let branch_runs = plan_branch_road_runs(&field, Some(&course), 100);
    assert_eq!(
        branch_runs.len(),
        7,
        "Penguin Pass should emit all 7 branch road ribbons"
    );
    assert_eq!(field.branch_roads().len(), 7);

    let sample_max_y = |tris: &[([f32; 3], [f32; 3], [f32; 3])], x: f32, z: f32| -> Option<f32> {
        let mut hit: Option<f32> = None;
        for &(a, b, c) in tris {
            if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                hit = Some(hit.map_or(y, |prev| prev.max(y)));
            }
        }
        hit
    };

    let mut saw_banked_junction = false;
    for (idx, (run, polyline)) in branch_runs.iter().zip(field.branch_roads()).enumerate() {
        assert!(run.is_branch, "branch #{idx} run must be flagged is_branch");
        let label = polyline.branch.label.as_deref().unwrap_or("branch");
        let at_m = polyline.branch.at_m;
        let length_m = polyline.branch.length_m;
        let side_sign = match polyline.branch.side {
            LandmarkSide::Left => -1.0_f32,
            _ => 1.0_f32,
        };
        let bank_deg = smoothed_road_bank_rad(&course, at_m).to_degrees().abs();
        if bank_deg > 1.5 {
            saw_banked_junction = true;
        }

        // Collect actual `build_road_ribbon_data` AND `build_chunk_mesh` triangles
        // overlapping this junction's XZ box.
        let p_at = course.position_at(at_m);
        let mut min_x = p_at[0] - 20.0;
        let mut max_x = p_at[0] + 20.0;
        let mut min_z = p_at[2] - 20.0;
        let mut max_z = p_at[2] + 20.0;
        for pos in &run.mesh.positions {
            min_x = min_x.min(pos[0]);
            max_x = max_x.max(pos[0]);
            min_z = min_z.min(pos[2]);
            max_z = max_z.max(pos[2]);
        }
        min_x -= 8.0;
        max_x += 8.0;
        min_z -= 8.0;
        max_z += 8.0;

        let mut local_main_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
        for main_run in &main_runs {
            for tri in main_run.mesh.positions.as_chunks::<3>().0 {
                let t_min_x = tri[0][0].min(tri[1][0]).min(tri[2][0]);
                let t_max_x = tri[0][0].max(tri[1][0]).max(tri[2][0]);
                let t_min_z = tri[0][2].min(tri[1][2]).min(tri[2][2]);
                let t_max_z = tri[0][2].max(tri[1][2]).max(tri[2][2]);
                if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z {
                    local_main_tris.push((tri[0], tri[1], tri[2]));
                }
            }
        }
        assert!(
            !local_main_tris.is_empty(),
            "branch #{idx} ({label} @ {at_m}m) should overlap main road ribbon"
        );

        let mut local_terrain_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = Vec::new();
        for chunk in &ground.chunks {
            let ox = chunk.cx as f32 * 128.0;
            let oz = chunk.cz as f32 * 128.0;
            let span = chunk.steps as f32 * chunk.cell;
            if ox + span < min_x || ox > max_x || oz + span < min_z || oz > max_z {
                continue;
            }
            let (cmesh, _) = build_chunk_mesh(&field, &theme, chunk, true, false);
            for tri in cmesh.indices.as_chunks::<3>().0 {
                let a = cmesh.positions[tri[0] as usize];
                let b = cmesh.positions[tri[1] as usize];
                let c = cmesh.positions[tri[2] as usize];
                let t_min_x = a[0].min(b[0]).min(c[0]);
                let t_max_x = a[0].max(b[0]).max(c[0]);
                let t_min_z = a[2].min(b[2]).min(c[2]);
                let t_max_z = a[2].max(b[2]).max(c[2]);
                if t_max_x >= min_x && t_min_x <= max_x && t_max_z >= min_z && t_min_z <= max_z {
                    local_terrain_tris.push((a, b, c));
                }
            }
        }
        assert!(
            !local_terrain_tris.is_empty(),
            "branch #{idx} ({label} @ {at_m}m) should overlap terrain chunk mesh"
        );

        let branch_all_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
            .mesh
            .positions
            .as_chunks::<3>()
            .0
            .iter()
            .map(|t| (t[0], t[1], t[2]))
            .collect();
        let branch_carriage_tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = run
            .mesh
            .positions
            .as_chunks::<3>()
            .0
            .iter()
            .zip(run.mesh.uvs.as_chunks::<3>().0.iter())
            .filter(|(_, u)| {
                let u_min = u[0][0].min(u[1][0]).min(u[2][0]);
                let u_max = u[0][0].max(u[1][0]).max(u[2][0]);
                u_min >= 1.5 / 9.0 - 0.01 && u_max <= 7.5 / 9.0 + 0.01
            })
            .map(|(p, _)| (p[0], p[1], p[2]))
            .collect();

        let actual_main_y = |x: f32, z: f32| -> Option<f32> {
            let mut hit: Option<f32> = None;
            for &(a, b, c) in &local_main_tris {
                if let Some(y) = triangle_y_at_xz(a, b, c, x, z) {
                    hit = Some(hit.map_or(y, |prev| prev.min(y)));
                }
            }
            hit
        };

        let mut edge_verts_checked = 0_usize;
        let mut away_carriage_checked = 0_usize;
        let mut tip_verts_checked = 0_usize;
        let mut shoulder_seam_checked = 0_usize;
        let mut lane_terrain_checked = 0_usize;

        // 1. Check every branch vertex: NEVER inside black asphalt (< 2.25 m), tucked cleanly
        //    under the outer white edge line (2.25..2.42 m), and hugging terrain beyond.
        for (pos, uv) in run.mesh.positions.iter().zip(&run.mesh.uvs) {
            let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, pos[0], pos[2]);
            assert!(
                main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                "branch #{idx} ({label} @ {at_m}m) emitted vertex inside main black asphalt: main_dist={main_dist:.3}m"
            );
            if main_dist <= 2.42
                && let Some(main_y) = actual_main_y(pos[0], pos[2])
            {
                edge_verts_checked += 1;
                assert!(
                    pos[1] <= main_y - 0.02,
                    "branch #{idx} ({label} @ {at_m}m, bank={bank_deg:.2}°) edge vertex at main_dist={main_dist:.2}m poked above white edge line: branch_y={:.4} vs actual_main_y={:.4}",
                    pos[1],
                    main_y
                );
            }

            let ground_y = field.height(pos[0], pos[2]);
            let visible_ground_y = sample_max_y(&local_terrain_tris, pos[0], pos[2])
                .map_or(ground_y, |ty| ground_y.max(ty));
            let u = uv[0];
            let s_m = uv[1];
            if main_dist >= BRANCH_SEAM_BLEND_END_M {
                if (1.5 / 9.0 - 0.01..=7.5 / 9.0 + 0.01).contains(&u)
                    && s_m <= length_m - BRANCH_TAIL_TAPER_M
                {
                    away_carriage_checked += 1;
                    let delta = (pos[1] - visible_ground_y).abs();
                    assert!(
                        delta <= 0.12,
                        "branch #{idx} ({label}) carriageway at s={s_m:.1}m u={u:.2} hovered from visible ground: y={:.4} vs visible_ground={:.4} (delta={delta:.4}m)",
                        pos[1],
                        visible_ground_y
                    );
                }
                if u <= 0.01 || u >= 0.99 {
                    assert!(
                        pos[1] <= ground_y - 0.10,
                        "branch #{idx} ({label}) outer skirt at s={s_m:.1}m must bury below ground: y={:.4} vs ground={:.4}",
                        pos[1],
                        ground_y
                    );
                }
            }
            if (s_m - length_m).abs() < 0.05 {
                tip_verts_checked += 1;
                assert!(
                    pos[1] < ground_y - 0.10,
                    "branch #{idx} ({label}) far tip must bury cleanly below ground: y={:.4} vs ground={:.4}",
                    pos[1],
                    ground_y
                );
            }
        }

        // 2. Check triangle edges & centroids so ZERO branch triangles cross into `< 2.25 m`.
        for &(a, b, c) in &branch_all_tris {
            let probes = [
                [
                    (a[0] + b[0]) * 0.5,
                    (a[1] + b[1]) * 0.5,
                    (a[2] + b[2]) * 0.5,
                ],
                [
                    (b[0] + c[0]) * 0.5,
                    (b[1] + c[1]) * 0.5,
                    (b[2] + c[2]) * 0.5,
                ],
                [
                    (c[0] + a[0]) * 0.5,
                    (c[1] + a[1]) * 0.5,
                    (c[2] + a[2]) * 0.5,
                ],
                [
                    (a[0] + b[0] + c[0]) / 3.0,
                    (a[1] + b[1] + c[1]) / 3.0,
                    (a[2] + b[2] + c[2]) / 3.0,
                ],
            ];
            for p in probes {
                let (main_dist, _, _) = main_road_deck_y_at(Some(&course), &field, p[0], p[2]);
                assert!(
                    main_dist >= BRANCH_MAIN_EDGE_MIN_M,
                    "branch #{idx} ({label} @ {at_m}m) triangle probe entered main black asphalt: main_dist={main_dist:.3}m"
                );
            }
        }

        // 3. 3-Mesh verification across the junction (`at_m - 12..=at_m + 12`):
        //    (a) ZERO terrain chunk triangles poke above banked main asphalt inside `|lat| <= 2.40 m`.
        //    (b) ZERO branch triangles overlap the main black asphalt inside `|lat| <= 2.24 m`.
        //    (c) Across the outer shoulder (`2.5..7.0 m`), the branch carriageway stays strictly
        //        above `build_chunk_mesh` terrain triangles so ZERO green-grass gap appears.
        for ds in -12..=12 {
            let s = at_m + ds as f64;
            let p = course.position_at(s);
            let t = course.tangent_at(s);
            let side = flat_right(t);
            for &d_lat in &[-2.4_f32, -2.2, -1.5, -0.5, 0.0, 0.5, 1.5, 2.2, 2.4] {
                let wx = p[0] + side[0] * d_lat;
                let wz = p[2] + side[2] * d_lat;
                if let Some(main_y) = actual_main_y(wx, wz) {
                    if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz) {
                        lane_terrain_checked += 1;
                        assert!(
                            terr_y <= main_y - 0.03,
                            "branch #{idx} ({label} @ {at_m}m) terrain chunk triangle poked into banked main asphalt at s={s:.0} lat={d_lat:+.1}: terr_y={terr_y:.4} vs main_y={main_y:.4}"
                        );
                    }
                    if d_lat.abs() <= 2.24 {
                        assert!(
                            sample_max_y(&branch_all_tris, wx, wz).is_none(),
                            "branch #{idx} ({label} @ {at_m}m) emitted triangle inside main black asphalt at s={s:.0} lat={d_lat:+.1}"
                        );
                    }
                }
            }
            for &out_lat in &[2.5_f32, 2.8, 3.2, 3.6, 4.0, 4.5, 5.5, 7.0] {
                let lat = side_sign * out_lat;
                let wx = p[0] + side[0] * lat;
                let wz = p[2] + side[2] * lat;
                if let Some(terr_y) = sample_max_y(&local_terrain_tris, wx, wz)
                    && let Some(branch_y) = sample_max_y(&branch_carriage_tris, wx, wz)
                {
                    shoulder_seam_checked += 1;
                    assert!(
                        branch_y >= terr_y + 0.01,
                        "branch #{idx} ({label} @ {at_m}m) green-grass gap at s={s:.0} out_lat={out_lat:.1}m: branch_y={branch_y:.4} < terr_y={terr_y:.4}"
                    );
                }
            }
        }

        assert!(
            edge_verts_checked > 0 && lane_terrain_checked > 0 && shoulder_seam_checked > 0,
            "branch #{idx} ({label}) should verify edge verts ({edge_verts_checked}), lane terrain ({lane_terrain_checked}), and shoulder seam ({shoulder_seam_checked})"
        );
        assert!(
            away_carriage_checked > 0 && tip_verts_checked > 0,
            "branch #{idx} ({label}) should have away-from-road carriageway & tip vertices"
        );
    }

    assert!(
        saw_banked_junction,
        "Penguin Pass regression test must cover at least one banked curve junction"
    );
}
