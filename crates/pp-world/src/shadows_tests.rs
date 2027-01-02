use super::*;

#[test]
fn shadow_class_every_kind() {
    assert_eq!(shadow_class(ShadowKind::Scatter, 0.0), ShadowClass::Near);
    assert_eq!(shadow_class(ShadowKind::Figures, 99.0), ShadowClass::Near);
    assert_eq!(shadow_class(ShadowKind::Rail, 0.0), ShadowClass::Near);
    assert_eq!(
        shadow_class(ShadowKind::Prop, SHADOW_LARGE_HEIGHT_M - 0.01),
        ShadowClass::Near
    );
    assert_eq!(
        shadow_class(ShadowKind::Prop, SHADOW_LARGE_HEIGHT_M),
        ShadowClass::Large
    );
    assert_eq!(shadow_class(ShadowKind::Structure, 0.0), ShadowClass::Large);
    assert_eq!(shadow_class(ShadowKind::Terrain, 0.0), ShadowClass::Large);
    assert_eq!(shadow_class(ShadowKind::Road, 0.0), ShadowClass::Never);
    assert_eq!(shadow_class(ShadowKind::Water, 0.0), ShadowClass::Never);
    assert_eq!(shadow_class(ShadowKind::Backdrop, 0.0), ShadowClass::Never);
    assert_eq!(
        shadow_class(ShadowKind::Atmosphere, 0.0),
        ShadowClass::Never
    );
}

#[test]
fn prop_shadow_kind_pond_and_unknown() {
    assert_eq!(prop_shadow_kind("pp_pond"), ShadowKind::Water);
    assert_eq!(prop_shadow_kind("pp_waterfall"), ShadowKind::Prop);
    assert_eq!(
        shadow_class(prop_shadow_kind("pp_misc_prop"), 2.0),
        ShadowClass::Near
    );
}

#[test]
fn shadow_bounds_distance_and_within() {
    let b = ShadowBounds {
        min_x: 10.0,
        min_z: 20.0,
        max_x: 14.0,
        max_z: 24.0,
    };
    assert_eq!(b.distance_sq(12.0, 22.0), 0.0);
    assert_eq!(b.distance_sq(14.0, 22.0), 0.0);
    assert!((b.distance_sq(16.0, 22.0) - 4.0).abs() < 1e-5);
    assert!(b.within(15.0, 22.0, 2.0));
    assert!(!b.within(17.0, 22.0, 2.0));
    assert!(b.within(12.0, 22.0, 0.0));

    let a = ShadowBounds::around(0.0, 0.0, 1.0);
    let c = ShadowBounds::around(3.0, 0.0, 1.0);
    let u = a.union(c);
    assert_eq!(u.min_x, -1.0);
    assert_eq!(u.max_x, 4.0);
}

#[test]
fn shadow_refresh_due_and_mark() {
    let mut refresh = ShadowRefresh::new();
    assert!(refresh.due(0.0, 0.0));
    assert_eq!(refresh.last(), None);
    refresh.mark(0.0, 0.0);
    assert!(!refresh.due(5.0, 0.0));
    assert!(refresh.due(12.0, 0.0));
    assert_eq!(refresh.last(), Some([0.0, 0.0]));
}

#[test]
fn rider_shadow_hysteresis() {
    assert!(rider_casts_shadow(83.9, false));
    assert!(!rider_casts_shadow(96.1, true));
    assert!(rider_casts_shadow(90.0, true));
    assert!(!rider_casts_shadow(90.0, false));
}

#[test]
fn walk_near_objects_stay_inside_select_radius() {
    let mut refresh = ShadowRefresh::new();
    let mut rider_x = 0.0_f32;
    let mut rider_z = 0.0_f32;
    let steps = [
        (0.4_f32, 0.0_f32),
        (0.0, 0.35),
        (-0.3, 0.25),
        (0.2, -0.4),
        (0.5, 0.1),
        (-0.15, -0.45),
        (0.3, 0.3),
        (-0.4, 0.15),
        (0.1, -0.2),
        (0.25, 0.4),
        (-0.35, -0.1),
        (0.45, -0.35),
        (0.0, 0.5),
        (-0.5, 0.0),
        (0.15, 0.15),
    ];
    for (dx, dz) in steps {
        rider_x += dx;
        rider_z += dz;
        if refresh.due(rider_x, rider_z) {
            refresh.mark(rider_x, rider_z);
        }
        let Some([rx, rz]) = refresh.last() else {
            continue;
        };
        for obj_dx in [-60.0_f32, 0.0, 60.0] {
            for obj_dz in [-60.0_f32, 0.0, 60.0] {
                let ox = rider_x + obj_dx;
                let oz = rider_z + obj_dz;
                let to_rider_sq = obj_dx * obj_dx + obj_dz * obj_dz;
                if to_rider_sq > SHADOW_RADIUS_M * SHADOW_RADIUS_M {
                    continue;
                }
                let ddx = ox - rx;
                let ddz = oz - rz;
                let to_refresh_sq = ddx * ddx + ddz * ddz;
                assert!(
                    to_refresh_sq <= SHADOW_SELECT_M * SHADOW_SELECT_M + 1e-3,
                    "object ({ox},{oz}) rider ({rider_x},{rider_z}) refresh ({rx},{rz})"
                );
            }
        }
    }
}
