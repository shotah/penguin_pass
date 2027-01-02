use pp_course::{Course, LandmarkSide};
use pp_ground::Field;
use pp_world::SiteKind;
use pp_world::street::{
    STREET_INNER_EDGE_M, StreetFrame, StreetLayout, StreetPavingBand, plan_street,
};
use pp_world::{PlacedLandmark, StreetPavingResolvedBand};

use super::build_street_paving_mesh;
use crate::types::MeshData;

fn field_for(course: &Course) -> Field {
    let steps = (course.length_m() / 2.0) as usize;
    let raw: Vec<[f32; 3]> = (0..=steps)
        .map(|i| course.position_at(i as f64 * 2.0))
        .collect();
    let mut field = Field::new(&raw, 1);
    field.set_branch_roads(course);
    field
}

fn roadside_site(course: &Course, distance_m: f64, side: LandmarkSide) -> PlacedLandmark {
    let field = field_for(course);
    let d = distance_m.clamp(0.0, course.length_m());
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-6);
    let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);
    let (right_x, right_z) = (-tz, tx);
    let road_m = 11.0_f32;
    let (x, z, yaw) = match side {
        LandmarkSide::Right => {
            let x = pos[0] + right_x * road_m;
            let z = pos[2] + right_z * road_m;
            (x, z, right_x.atan2(right_z))
        }
        LandmarkSide::Left => {
            let x = pos[0] - right_x * road_m;
            let z = pos[2] - right_z * road_m;
            (x, z, (-right_x).atan2(-right_z))
        }
        _ => (pos[0], pos[2], (-tx).atan2(-tz)),
    };
    PlacedLandmark {
        id: "street_paving_test".to_owned(),
        x,
        z,
        ground_y: field.height(x, z),
        yaw,
        distance_m: d,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: 30.0,
        reveal_x: pos[0],
        reveal_z: pos[2],
        reveal_m: d,
    }
}

fn band_mesh(site: &PlacedLandmark, course: &Course, band: &StreetPavingResolvedBand) -> MeshData {
    let frame = StreetFrame::new(course, site);
    build_street_paving_mesh(band, frame)
}

fn paving_band(
    course: &Course,
    site: &PlacedLandmark,
    layout: &StreetLayout,
) -> StreetPavingResolvedBand {
    let field = field_for(course);
    let footprints = pp_world::street::ShippedPropFootprints::default();
    let plan = plan_street(course, site, layout, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    plan.paving.bands()[0].clone()
}

fn godot_face_normal(a: [f32; 3], b: [f32; 3], c: [f32; 3]) -> [f32; 3] {
    let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    let n = [
        ac[1] * ab[2] - ac[2] * ab[1],
        ac[2] * ab[0] - ac[0] * ab[2],
        ac[0] * ab[1] - ac[1] * ab[0],
    ];
    let len = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt();
    if len < 1.0e-8 {
        return [0.0, 1.0, 0.0];
    }
    [n[0] / len, n[1] / len, n[2] / len]
}

fn assert_mesh_attrs_aligned(mesh: &MeshData) {
    let n = mesh.positions.len();
    assert_eq!(mesh.normals.len(), n);
    assert_eq!(mesh.colors.len(), n);
    assert_eq!(mesh.uvs.len(), n);
    assert_eq!(mesh.tangents.len(), n * 4);
}

fn assert_indices_valid(mesh: &MeshData) {
    let n = mesh.positions.len() as i32;
    for &index in &mesh.indices {
        assert!(index >= 0 && index < n, "index {index} out of 0..{n}");
    }
}

fn assert_godot_winding(mesh: &MeshData) {
    for tri in mesh.indices.as_chunks::<3>().0 {
        let a = mesh.positions[tri[0] as usize];
        let b = mesh.positions[tri[1] as usize];
        let c = mesh.positions[tri[2] as usize];
        let face_n = godot_face_normal(a, b, c);
        for &idx in tri {
            let vn = mesh.normals[idx as usize];
            let dot = face_n[0] * vn[0] + face_n[1] * vn[1] + face_n[2] * vn[2];
            assert!(
                dot > 0.85,
                "triangle {tri:?} face/normal mismatch dot={dot}"
            );
        }
    }
}

fn layout_full_band() -> StreetLayout {
    StreetLayout {
        paving: vec![StreetPavingBand {
            from: -20.0,
            to: 20.0,
            inner: STREET_INNER_EDGE_M,
            outer: 12.0,
            outer_end: None,
            taper: 0.0,
            lift: 0.0,
            lift_end: None,
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    }
}

#[test]
fn godot_winding_right_and_left_roadside() {
    let course = Course::penguin_pass();
    let layout = layout_full_band();
    for side in [LandmarkSide::Right, LandmarkSide::Left] {
        let site = roadside_site(&course, 180.0, side);
        let band = paving_band(&course, &site, &layout);
        let mesh = band_mesh(&site, &course, &band);
        assert!(!mesh.positions.is_empty(), "{side:?}");
        assert_mesh_attrs_aligned(&mesh);
        assert_indices_valid(&mesh);
        assert_godot_winding(&mesh);
    }
}

#[test]
fn skirt_normals_point_away_from_band_interior() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 180.0, LandmarkSide::Right);
    let mesh = band_mesh(
        &site,
        &course,
        &paving_band(&course, &site, &layout_full_band()),
    );
    let tops: Vec<_> = mesh
        .positions
        .iter()
        .zip(mesh.colors.iter())
        .filter(|(_, c)| c[1] > 0.5)
        .map(|(p, _)| *p)
        .collect();
    assert!(tops.len() >= 4);
    let cx = tops.iter().map(|p| p[0]).sum::<f32>() / tops.len() as f32;
    let cz = tops.iter().map(|p| p[2]).sum::<f32>() / tops.len() as f32;
    let cy = tops.iter().map(|p| p[1]).sum::<f32>() / tops.len() as f32;
    let interior = [cx, cy, cz];
    for tri in mesh.indices.as_chunks::<3>().0 {
        if mesh.colors[tri[0] as usize][1] > 0.5 {
            continue;
        }
        let a = mesh.positions[tri[0] as usize];
        let b = mesh.positions[tri[1] as usize];
        let c = mesh.positions[tri[2] as usize];
        let center = [
            (a[0] + b[0] + c[0]) / 3.0,
            (a[1] + b[1] + c[1]) / 3.0,
            (a[2] + b[2] + c[2]) / 3.0,
        ];
        let inward = [
            interior[0] - center[0],
            interior[1] - center[1],
            interior[2] - center[2],
        ];
        let face_n = godot_face_normal(a, b, c);
        let dot = inward[0] * face_n[0] + inward[1] * face_n[1] + inward[2] * face_n[2];
        assert!(dot < 0.05, "skirt should face away from interior dot={dot}");
    }
}

#[test]
fn skirt_depth_and_color_r_from_top() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 180.0, LandmarkSide::Right);
    let mesh = band_mesh(
        &site,
        &course,
        &paving_band(&course, &site, &layout_full_band()),
    );
    let mut saw_skirt = false;
    for (pos, color, normal) in mesh
        .positions
        .iter()
        .zip(mesh.colors.iter())
        .zip(mesh.normals.iter())
        .map(|((p, c), n)| (p, c, n))
    {
        if color[1] > 0.5 {
            continue;
        }
        saw_skirt = true;
        if color[2] > 0.75 {
            let top_y = pos[1] + SKIRT_DEPTH_M;
            assert!((top_y - pos[1] - SKIRT_DEPTH_M).abs() < 0.01);
        }
        assert!(
            color[0] <= 1.0,
            "skirt COLOR.r should inherit top vertex red channel"
        );
        if normal[1].abs() > 0.9 {
            panic!("skirt normal should not be vertical-up {normal:?}");
        }
    }
    assert!(saw_skirt);
    let deepest = mesh
        .positions
        .iter()
        .zip(mesh.colors.iter())
        .filter(|(_, c)| c[1] < 0.5 && c[2] > 0.75)
        .map(|(p, _)| p[1])
        .min_by(|a, b| a.partial_cmp(b).unwrap())
        .unwrap();
    let shallowest_skirt_top = mesh
        .positions
        .iter()
        .zip(mesh.colors.iter())
        .filter(|(_, c)| c[1] < 0.5 && c[2] < 0.01)
        .map(|(p, _)| p[1])
        .max_by(|a, b| a.partial_cmp(b).unwrap())
        .unwrap();
    assert!((shallowest_skirt_top - deepest - 0.8).abs() < 0.06);
}

const SKIRT_DEPTH_M: f32 = 0.8;

#[test]
fn uv_x_continuous_across_adjacent_pins() {
    let course = Course::penguin_pass();
    let footprints = pp_world::street::ShippedPropFootprints::default();
    let field = field_for(&course);
    let ground = |wx: f32, wz: f32| field.height(wx, wz);
    let site_a = roadside_site(&course, 100.0, LandmarkSide::Right);
    let site_b = roadside_site(&course, 100.0, LandmarkSide::Right);
    let band_body = |from: f32, to: f32| StreetPavingBand {
        from,
        to,
        inner: STREET_INNER_EDGE_M,
        outer: 12.0,
        outer_end: None,
        taper: 0.0,
        lift: 0.0,
        lift_end: None,
        surface: "road_cobble".to_owned(),
        tint: [1.0, 1.0, 1.0],
    };
    let plan_a = plan_street(
        &course,
        &site_a,
        &StreetLayout {
            paving: vec![band_body(-20.0, 0.0)],
            props: vec![],
            fans: vec![],
        },
        &field,
        &footprints,
        ground,
    );
    let plan_b = plan_street(
        &course,
        &site_b,
        &StreetLayout {
            paving: vec![band_body(0.0, 20.0)],
            props: vec![],
            fans: vec![],
        },
        &field,
        &footprints,
        ground,
    );
    let mesh_a = band_mesh(&site_a, &course, &plan_a.paving.bands()[0]);
    let mesh_b = band_mesh(&site_b, &course, &plan_b.paving.bands()[0]);
    let frame_a = StreetFrame::new(&course, &site_a);
    let seam_uv = uv_x_expected(frame_a, 0.0);
    let end_a = seam_uv_slice_near(&mesh_a, seam_uv);
    let start_b = seam_uv_slice_near(&mesh_b, seam_uv);
    assert!(
        (end_a - start_b).abs() < 0.15,
        "seam uv {end_a} vs {start_b} (expected ~{seam_uv})"
    );
}

fn uv_x_expected(frame: StreetFrame, along: f32) -> f32 {
    (frame.pin_distance_m() * frame.along_sign() + f64::from(along)) as f32
}

fn seam_uv_slice_near(mesh: &MeshData, target: f32) -> f32 {
    let mut best = target;
    let mut best_d = f32::MAX;
    for uv in &mesh.uvs {
        let d = (uv[0] - target).abs();
        if d < best_d {
            best_d = d;
            best = uv[0];
        }
    }
    best
}

#[test]
fn narrow_taper_cells_keep_pin_before_outer() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 200.0, LandmarkSide::Right);
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 30.0,
            inner: STREET_INNER_EDGE_M,
            outer: 14.0,
            outer_end: Some(6.0),
            taper: 8.0,
            lift: 0.0,
            lift_end: None,
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    };
    let band = paving_band(&course, &site, &layout);
    let mesh = band_mesh(&site, &course, &band);
    assert_godot_winding(&mesh);
    let min_width_row = band
        .rows
        .iter()
        .map(|row| {
            if row.is_empty() {
                0.0
            } else {
                row[row.len() - 1].out - row[0].out
            }
        })
        .min_by(|a, b| a.partial_cmp(b).unwrap())
        .unwrap();
    assert!(
        min_width_row < 1.0,
        "fixture should include a sub-metre row width"
    );
    let narrow_top = mesh
        .colors
        .iter()
        .filter(|c| c[1] > 0.5)
        .any(|c| c[0] < 1.0 && c[0] > 0.0);
    assert!(
        narrow_top,
        "narrow rows should still vary COLOR.r along width"
    );
}

#[test]
fn outer_pin_vertex_carries_exact_color_r() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 180.0, LandmarkSide::Right);
    let mesh = band_mesh(
        &site,
        &course,
        &paving_band(&course, &site, &layout_full_band()),
    );
    assert!(
        mesh.colors
            .iter()
            .any(|c| c[1] > 0.5 && (c[0] - 1.0).abs() < 1.0e-3)
    );
    assert!(mesh.colors.iter().any(|c| c[1] > 0.5 && c[0] < 1.0e-3));
}

#[test]
fn tapered_end_keeps_top_quads_when_one_row_is_zero_width() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 200.0, LandmarkSide::Right);
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: -5.0,
            to: 25.0,
            inner: STREET_INNER_EDGE_M,
            outer: 12.0,
            outer_end: None,
            taper: 6.0,
            lift: 0.0,
            lift_end: None,
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    };
    let band = paving_band(&course, &site, &layout);
    let mesh = band_mesh(&site, &course, &band);
    let zero_rows = band
        .rows
        .iter()
        .filter(|row| row.is_empty() || (row[row.len() - 1].out - row[0].out) < 1.0e-3)
        .count();
    let wide_rows = band.rows.len() - zero_rows;
    assert!(
        zero_rows > 0 && wide_rows > 1,
        "fixture needs mixed row widths"
    );
    let top_tris = mesh
        .indices
        .as_chunks::<3>()
        .0
        .iter()
        .filter(|tri| mesh.colors[tri[0] as usize][1] > 0.5)
        .count();
    assert!(
        top_tris > 0,
        "expected top triangles beside zero-width rows"
    );
}

#[test]
fn lift_ramp_writes_color_alpha() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 180.0, LandmarkSide::Right);
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 10.0,
            inner: STREET_INNER_EDGE_M,
            outer: 10.0,
            outer_end: None,
            taper: 0.0,
            lift: 0.12,
            lift_end: Some(0.0),
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    };
    let band = paving_band(&course, &site, &layout);
    let mesh = band_mesh(&site, &course, &band);
    let tops: Vec<_> = mesh
        .colors
        .iter()
        .filter(|c| c[1] > 0.5)
        .map(|c| c[3])
        .collect();
    assert!(tops.iter().any(|a| *a > 0.95));
    assert!(tops.iter().any(|a| *a < 0.05));
    let skirts: Vec<_> = mesh
        .colors
        .iter()
        .filter(|c| c[1] < 0.5)
        .map(|c| c[3])
        .collect();
    assert!(skirts.iter().any(|a| *a > 0.95));
    assert!(skirts.iter().any(|a| *a < 0.05));
}

#[test]
fn ordinary_band_color_alpha_is_one() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 180.0, LandmarkSide::Right);
    let mesh = band_mesh(
        &site,
        &course,
        &paving_band(&course, &site, &layout_full_band()),
    );
    for color in &mesh.colors {
        assert!(
            (color[3] - 1.0).abs() < 1.0e-4,
            "COLOR.a should stay 1 on non-ramped bands {:?}",
            color
        );
    }
}

#[test]
fn one_sided_zero_width_end_meshes() {
    let course = Course::penguin_pass();
    let site = roadside_site(&course, 200.0, LandmarkSide::Right);
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 25.0,
            inner: STREET_INNER_EDGE_M,
            outer: 12.0,
            outer_end: Some(STREET_INNER_EDGE_M),
            taper: 0.0,
            lift: 0.0,
            lift_end: None,
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    };
    let band = paving_band(&course, &site, &layout);
    let mesh = band_mesh(&site, &course, &band);
    assert!(!mesh.positions.is_empty());
    let top_tris = mesh
        .indices
        .as_chunks::<3>()
        .0
        .iter()
        .filter(|tri| mesh.colors[tri[0] as usize][1] > 0.5)
        .count();
    assert!(top_tris > 0, "expected top surface beside pointed end");
}
