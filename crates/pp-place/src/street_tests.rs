use pp_course::{Course, LandmarkSide};
use pp_ground::Field;

use super::{
    STREET_DECK_LIFT_M, STREET_FAN_MIN_OUT_M, STREET_INNER_EDGE_M, STREET_PROP_CLEARANCE_M,
    ShippedPropFootprints, StreetFrame, StreetLayout, StreetPavingBand, StreetProp,
    StreetPropDropReason, plan_street, validate_street_layout,
};
use crate::kits::{KitOp, LandmarkKit};
use crate::landmarks::place_landmarks;
use crate::paving::PavingSurfaces;
use crate::street::record_street_on_paving;

fn field_for(course: &Course) -> Field {
    let steps = (course.length_m() / 2.0) as usize;
    let raw: Vec<[f32; 3]> = (0..=steps)
        .map(|i| course.position_at(i as f64 * 2.0))
        .collect();
    let mut field = Field::new(&raw, 1);
    field.set_branch_roads(course);
    field
}

fn roadside_site(
    course: &Course,
    distance_m: f64,
    side: LandmarkSide,
    road_m: f32,
) -> crate::landmarks::PlacedLandmark {
    let field = field_for(course);
    let d = distance_m.clamp(0.0, course.length_m());
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let tlen = tangent[0].hypot(tangent[2]).max(1.0e-6);
    let (tx, tz) = (tangent[0] / tlen, tangent[2] / tlen);
    let (right_x, right_z) = (-tz, tx);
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
    crate::landmarks::PlacedLandmark {
        id: "street_test".to_owned(),
        x,
        z,
        ground_y: field.height(x, z),
        yaw,
        distance_m: d,
        site: crate::landmarks::SiteKind::Roadside,
        pad: None,
        footprint_m: 30.0,
        reveal_x: pos[0],
        reveal_z: pos[2],
        reveal_m: d,
    }
}

fn placed_pin(
    course: &Course,
    pin: &pp_course::PinnedLandmark,
) -> crate::landmarks::PlacedLandmark {
    let field = field_for(course);
    place_landmarks(course, 1, &[], &field)
        .into_iter()
        .find(|site| site.id == pin.id && (site.distance_m - pin.distance_m).abs() < 1.5)
        .unwrap_or_else(|| panic!("pinned {} near {} m", pin.id, pin.distance_m))
}

fn shop_row_right_pin(course: &Course) -> pp_course::PinnedLandmark {
    course
        .landmarks()
        .iter()
        .find(|pin| pin.id == "shop_row" && (pin.distance_m - 240.0).abs() < 1.5)
        .expect("right shop_row")
        .clone()
}

fn matched_site_on_course(
    anchor: &crate::landmarks::PlacedLandmark,
    course: &Course,
) -> crate::landmarks::PlacedLandmark {
    let field = field_for(course);
    place_landmarks(course, 1, &[], &field)
        .into_iter()
        .min_by(|a, b| {
            let da = (a.x - anchor.x).hypot(a.z - anchor.z);
            let db = (b.x - anchor.x).hypot(b.z - anchor.z);
            da.partial_cmp(&db).unwrap_or(std::cmp::Ordering::Equal)
        })
        .filter(|site| (site.x - anchor.x).hypot(site.z - anchor.z) < 2.0)
        .unwrap_or_else(|| panic!("world-matched site for {}", anchor.id))
}

fn layout_example() -> StreetLayout {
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
        props: vec![StreetProp {
            name: "House".to_owned(),
            id: "pp_house_2".to_owned(),
            along: 4.0,
            out: 10.0,
            turn_deg: 0.0,
            y: 0.0,
            scale: 1.0,
            footprint: Some([4.0, 3.0]),
        }],
        fans: vec![[0.0, STREET_FAN_MIN_OUT_M + 1.0]],
    }
}

#[test]
fn parse_street_op() {
    let kit = LandmarkKit::parse(
        r#"{
  "id": "old_town_example",
  "skip_terrain_pad": true,
  "ops": [{
    "op": "street",
    "paving": [{"from": -30, "to": 30, "inner": 2.4, "outer": 14, "surface": "road_cobble"}],
    "props": [{"name": "House0", "id": "pp_house_2", "along": -20, "out": 11, "turn_deg": 0}],
    "fans": [[-10, 5.0], [4, 5.5]]
  }]
}"#,
    )
    .expect("street kit");
    let KitOp::Street(layout) = &kit.ops[0] else {
        panic!("expected street");
    };
    assert_eq!(layout.paving.len(), 1);
    assert_eq!(layout.props.len(), 1);
    assert_eq!(layout.fans.len(), 2);
}

#[test]
fn reject_invalid_street_band() {
    let err = LandmarkKit::parse(
        r#"{
  "id": "bad",
  "props": [{"name": "A", "id": "pp_hut", "x": 0, "y": 0, "z": 0, "yaw": 0, "scale": 1}],
  "ops": [{"op": "street", "paving": [{"from": 10, "to": 5, "outer": 12}]}]
}"#,
    )
    .expect_err("from < to");
    assert!(err.contains("from must be less than to"), "{err}");
}

#[test]
fn reject_two_street_ops() {
    let err = LandmarkKit::parse(
        r#"{
  "id": "bad",
  "props": [{"name": "A", "id": "pp_hut", "x": 0, "y": 0, "z": 0, "yaw": 0, "scale": 1}],
  "ops": [
    {"op": "street", "paving": [{"from": -1, "to": 1, "outer": 8}]},
    {"op": "street", "paving": [{"from": -2, "to": 2, "outer": 8}]}
  ]
}"#,
    )
    .expect_err("one street");
    assert!(err.contains("at most one street"), "{err}");
}

#[test]
fn frame_handedness_right_and_left() {
    let course = Course::penguin_pass();
    let right_pin = course
        .landmarks()
        .iter()
        .find(|pin| pin.id == "shop_row" && (pin.distance_m - 240.0).abs() < 1.5)
        .expect("right shop_row");
    let left_pin = course
        .landmarks()
        .iter()
        .find(|pin| pin.id == "shop_row" && (pin.distance_m - 52.0).abs() < 1.5)
        .expect("left shop_row");
    let right = placed_pin(&course, right_pin);
    let left = placed_pin(&course, left_pin);
    let right_frame = StreetFrame::new(&course, &right);
    let left_frame = StreetFrame::new(&course, &left);
    assert!(right_frame.along_sign() > 0.0);
    assert!(left_frame.along_sign() < 0.0);
    let (rx0, rz0) = right_frame.world_xz_at(&course, 5.0, 10.0);
    let (lx0, lz0) = left_frame.world_xz_at(&course, 5.0, 10.0);
    let (rx1, rz1) = right_frame.world_xz_at(&course, -5.0, 10.0);
    let (lx1, lz1) = left_frame.world_xz_at(&course, -5.0, 10.0);
    assert!((rx1 - rx0).hypot(rz1 - rz0) > 1.0);
    assert!((lx1 - lx0).hypot(lz1 - lz0) > 1.0);
}

#[test]
fn reversed_course_same_world_positions_right_and_left() {
    let forward = Course::penguin_pass();
    let reversed = forward.reversed();
    let layout = layout_example();
    let footprints = ShippedPropFootprints::default();
    let ground = |_: f32, _: f32| -> f32 { 0.0 };
    let pairs = [
        ("shop_row", 240.0_f64, LandmarkSide::Right),
        ("shop_row", 52.0_f64, LandmarkSide::Left),
    ];
    for (id, distance_m, side) in pairs {
        let pin = forward
            .landmarks()
            .iter()
            .find(|pin| {
                pin.id == id && (pin.distance_m - distance_m).abs() < 1.5 && pin.side == side
            })
            .expect("roadside pin");
        let site_f = placed_pin(&forward, pin);
        let site_r = matched_site_on_course(&site_f, &reversed);
        let field_f = field_for(&forward);
        let field_r = field_for(&reversed);
        let frame_f = StreetFrame::new(&forward, &site_f);
        let frame_r = StreetFrame::new(&reversed, &site_r);
        let (xf, zf) = frame_f.world_xz_at(&forward, 4.0, 10.0);
        let (xr, zr) = frame_r.world_xz_at(&reversed, 4.0, 10.0);
        assert!(
            (xf - xr).hypot(zf - zr) < 0.2,
            "{id} frame ({xf},{zf}) vs ({xr},{zr})"
        );
        if side != LandmarkSide::Right {
            continue;
        }
        let plan_f = plan_street(&forward, &site_f, &layout, &field_f, &footprints, ground);
        let plan_r = plan_street(&reversed, &site_r, &layout, &field_r, &footprints, ground);
        assert_eq!(plan_f.props.len(), plan_r.props.len(), "{id}");
        for (a, b) in plan_f.props.iter().zip(&plan_r.props) {
            assert!(
                (a.position[0] - b.position[0]).hypot(a.position[2] - b.position[2]) < 0.2,
                "{id} props {:?} vs {:?}",
                a.position,
                b.position
            );
            assert!((a.yaw - b.yaw).abs() < 0.05);
        }
        assert_eq!(plan_f.paving.bands().len(), plan_r.paving.bands().len());
    }
}

#[test]
fn millbrook_bend_props_keep_clearance() {
    let course = Course::millbrook_crossing();
    let field = field_for(&course);
    let site = roadside_site(&course, 200.0, LandmarkSide::Right, 11.0);
    let layout = StreetLayout {
        paving: vec![],
        props: vec![StreetProp {
            name: "Shop".to_owned(),
            id: "pp_shop_bakery".to_owned(),
            along: 0.0,
            out: 11.0,
            turn_deg: 0.0,
            y: 0.0,
            scale: 1.0,
            footprint: Some([5.0, 4.0]),
        }],
        fans: vec![],
    };
    let footprints = ShippedPropFootprints::load_shipped();
    let plan = plan_street(&course, &site, &layout, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    assert_eq!(plan.props.len(), 1);
    let prop = &plan.props[0];
    assert!(prop.push_out_m <= 3.0, "push {} m", prop.push_out_m);
    assert!(!prop.footprint_perimeter.is_empty());
    for [px, pz] in &prop.footprint_perimeter {
        assert!(
            field.road_segment_distance(*px, *pz) >= STREET_PROP_CLEARANCE_M - 0.05,
            "road dist {}",
            field.road_segment_distance(*px, *pz)
        );
    }
}

#[test]
fn prop_push_and_drop() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let huge = StreetLayout {
        paving: vec![],
        props: vec![StreetProp {
            name: "TooClose".to_owned(),
            id: "pp_town_hall".to_owned(),
            along: 0.0,
            out: 3.0,
            turn_deg: 0.0,
            y: 0.0,
            scale: 1.0,
            footprint: Some([8.0, 8.0]),
        }],
        fans: vec![],
    };
    let footprints = ShippedPropFootprints::default();
    let plan = plan_street(&course, &site, &huge, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    assert!(plan.props.is_empty());
    assert_eq!(plan.dropped_props.len(), 1);
    assert_eq!(
        plan.dropped_props[0].reason,
        StreetPropDropReason::RoadClearance
    );
    assert_eq!(plan.dropped_props[0].id, "pp_town_hall");
}

#[test]
fn flush_paving_inner_meets_deck() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 10.0,
            inner: STREET_INNER_EDGE_M,
            outer: 8.0,
            outer_end: None,
            taper: 0.0,
            lift: 0.0,
            lift_end: None,
            surface: "road_cobble".to_owned(),
            tint: [1.0, 1.0, 1.0],
        }],
        props: vec![],
        fans: vec![],
    };
    let footprints = ShippedPropFootprints::default();
    let plan = plan_street(&course, &site, &layout, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    let (wx, wz) =
        StreetFrame::new(&course, &site).world_xz_at(&course, 5.0, f64::from(STREET_INNER_EDGE_M));
    let d = StreetFrame::new(&course, &site).resolve_distance_m(&course, 5.0);
    let deck = course.position_at(d)[1] + STREET_DECK_LIFT_M;
    let top = plan.paving.top_y_at(wx, wz).expect("inner top");
    assert!((top - deck).abs() < 0.02, "top {top} deck {deck}");
}

#[test]
fn paving_surfaces_lookup() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let layout = layout_example();
    let footprints = ShippedPropFootprints::default();
    let plan = plan_street(&course, &site, &layout, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    let prop = &plan.props[0];
    let mut paving = PavingSurfaces::default();
    record_street_on_paving(&mut paving, 0, &plan);
    let floor = prop.position[1] - 0.5;
    assert!(
        paving
            .top_y([prop.position[0], floor, prop.position[2]])
            .is_some()
    );
}

#[test]
fn closed_course_seam_wrap() {
    let course = Course::penguin_pass();
    let lap = course.length_m();
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let frame = StreetFrame::new(&course, &site);
    let d_pos = frame.resolve_distance_m(&course, 20.0);
    let d_neg = frame.resolve_distance_m(&course, -20.0);
    assert!(d_pos < lap && d_pos >= 0.0);
    assert!(d_neg < lap && d_neg >= 0.0);
    let (x1, z1) = frame.world_xz_at(&course, 20.0, 10.0);
    validate_street_layout("seam", &layout_example()).expect("valid");
    assert!(x1.is_finite() && z1.is_finite());
}

#[test]
fn prop_yaw_faces_road() {
    let course = Course::penguin_pass();
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let frame = StreetFrame::new(&course, &site);
    let yaw = frame.prop_yaw_rad(&course, 0.0, 0.0);
    let (ox, oz) = frame.outward_dir_at(&course, 0.0);
    let face_x = yaw.sin();
    let face_z = yaw.cos();
    let dot = face_x * (-ox) + face_z * (-oz);
    assert!(dot > 0.95, "model +Z should face the road, dot={dot}");
}

#[test]
fn fan_yaw_faces_road() {
    let course = Course::penguin_pass();
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let frame = StreetFrame::new(&course, &site);
    let yaw = frame.fan_yaw_rad(&course, 0.0);
    let (ox, oz) = frame.outward_dir_at(&course, 0.0);
    let face_x = -yaw.sin();
    let face_z = -yaw.cos();
    let dot = face_x * (-ox) + face_z * (-oz);
    assert!(dot > 0.95, "fan -Z should face the road, dot={dot}");
}

#[test]
fn fan_accepts_out_at_minimum() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
    let layout = StreetLayout {
        paving: vec![],
        props: vec![],
        fans: vec![[0.0, STREET_FAN_MIN_OUT_M]],
    };
    let footprints = ShippedPropFootprints::default();
    let plan = plan_street(&course, &site, &layout, &field, &footprints, |wx, wz| {
        field.height(wx, wz)
    });
    assert_eq!(plan.fans.len(), 1);
    assert_eq!(plan.dropped_fans, 0);
}

#[test]
fn tapered_band_keeps_fixed_column_count() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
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
    let plan = plan_street(
        &course,
        &site,
        &layout,
        &field,
        &ShippedPropFootprints::default(),
        |wx, wz| field.height(wx, wz),
    );
    let band = &plan.paving.bands()[0];
    assert!(band.column_count >= 2);
    assert!(!band.rows.is_empty());
    assert!(band.rows.iter().all(|row| row.len() == band.column_count));
    assert_eq!(band.surface, "road_cobble");
}

#[test]
fn lift_end_ramp_heights_and_top_lookup() {
    let course = Course::penguin_pass();
    let field = field_for(&course);
    let site = placed_pin(&course, &shop_row_right_pin(&course));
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
    let plan = plan_street(
        &course,
        &site,
        &layout,
        &field,
        &ShippedPropFootprints::default(),
        |_, _| 0.0,
    );
    let band = &plan.paving.bands()[0];
    assert!((band.lift - 0.12).abs() < 1.0e-4);
    let frame = StreetFrame::new(&course, &site);
    let d0 = frame.resolve_distance_m(&course, 0.0);
    let d10 = frame.resolve_distance_m(&course, 10.0);
    let deck0 = course.position_at(d0)[1] + STREET_DECK_LIFT_M;
    let deck10 = course.position_at(d10)[1] + STREET_DECK_LIFT_M;
    let first = &band.rows[0][0];
    let last = band.rows.last().expect("rows")[0];
    assert!(
        (first.lift_fraction - 1.0).abs() < 0.02,
        "{}",
        first.lift_fraction
    );
    assert!(last.lift_fraction < 0.05, "{}", last.lift_fraction);
    assert!((first.position[1] - (deck0 + 0.12)).abs() < 0.03);
    assert!((last.position[1] - deck10).abs() < 0.05);
    let (wx, wz) = frame.world_xz_at(&course, 5.0, f64::from(STREET_INNER_EDGE_M));
    let mid_top = plan.paving.top_y_at(wx, wz).expect("mid top");
    assert!(mid_top > deck10 + 0.02 && mid_top < deck0 + 0.12);
}

#[test]
fn one_sided_zero_width_end_accepted() {
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 20.0,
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
    validate_street_layout("one_sided", &layout).expect("valid one-sided taper");
}

#[test]
fn fully_zero_width_band_rejected() {
    let layout = StreetLayout {
        paving: vec![StreetPavingBand {
            from: 0.0,
            to: 20.0,
            inner: STREET_INNER_EDGE_M,
            outer: STREET_INNER_EDGE_M,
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
    let err = validate_street_layout("zero", &layout).expect_err("both ends flush");
    assert!(err.contains("wider than inner"), "{err}");
}

mod pin_helpers {
    use super::*;
    use crate::street::StreetPropFootprint;

    #[test]
    fn manifest_footprint_loader() {
        let meta = ShippedPropFootprints::load_shipped();
        let rect = meta.footprint_rect("pp_house_2");
        assert!(rect.max_x > rect.min_x);
    }
}
