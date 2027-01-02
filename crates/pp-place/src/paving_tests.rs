use std::f32::consts::PI;

use super::{PavingSlab, PavingSurfaces, quad_top_y_at_xz};

fn slab(id: &str, origin: [f32; 3], yaw: f32, scale: f32) -> PavingSlab {
    PavingSlab::from_manifest(id, origin, yaw, scale).expect("known id")
}

#[test]
fn sidewalk_deck_apron_and_gutter_heights() {
    let s = slab("pp_sidewalk_slab", [0.0, 10.0, 0.0], 0.0, 1.0);
    assert_eq!(s.top_y_at(0.0, 0.0), Some(10.16));
    assert_eq!(s.top_y_at(4.0, -2.0), Some(10.14));
    assert_eq!(s.top_y_at(0.0, 2.7), Some(10.02));
    assert!(s.top_y_at(0.0, 3.0).is_none());
    assert!(s.top_y_at(6.0, 0.0).is_none());
}

#[test]
fn plaza_and_coast_footprints() {
    let plaza = slab("pp_plaza_slab", [1.0, 2.0, 3.0], 0.0, 1.0);
    assert_eq!(plaza.top_y_at(7.0, 3.0), Some(2.14));
    assert!(plaza.top_y_at(8.0, 3.0).is_none());

    let quay = slab("pp_coast_quay_deck", [0.0, 0.0, 0.0], 0.0, 1.0);
    assert_eq!(quay.top_y_at(5.0, 0.0), Some(0.14));
    assert!(quay.top_y_at(5.5, 0.0).is_none());
}

#[test]
fn jungle_plaza_tiers() {
    let ruin = slab("pp_jungle_ruin_plaza", [0.0, 5.0, 0.0], 0.0, 1.0);
    assert_eq!(ruin.top_y_at(0.0, 0.0), Some(5.15));
    assert_eq!(ruin.top_y_at(4.5, 3.0), Some(5.10));
    assert!(ruin.top_y_at(5.0, 0.0).is_none());
}

#[test]
fn rotated_and_scaled_slab() {
    let s = slab("pp_plaza_slab", [10.0, 0.0, 20.0], PI / 2.0, 2.0);
    assert_eq!(s.top_y_at(10.0, 32.0), Some(0.28));
}

#[test]
fn sidewalk_asymmetric_under_yaw_pi() {
    let s = slab("pp_sidewalk_slab", [0.0, 0.0, 0.0], PI, 1.0);
    assert_eq!(s.top_y_at(-0.5, 2.0), Some(0.14));
    assert_eq!(s.top_y_at(0.5, -2.0), Some(0.16));
    assert_eq!(s.top_y_at(0.0, -2.7), Some(0.02));
}

#[test]
fn overlapping_slabs_highest_wins() {
    let mut paving = PavingSurfaces::default();
    paving.record_site(
        0,
        vec![
            slab("pp_plaza_slab", [0.0, 1.0, 0.0], 0.0, 1.0),
            slab("pp_plaza_slab", [0.0, 1.5, 0.0], 0.0, 1.0),
        ],
    );
    assert_eq!(paving.top_y([0.0, 1.0, 0.0]), Some(1.64));
}

#[test]
fn duplicate_site_ignored() {
    let mut paving = PavingSurfaces::default();
    let first = vec![slab("pp_plaza_slab", [0.0, 0.0, 0.0], 0.0, 1.0)];
    paving.record_site(3, first);
    paving.record_site(3, vec![slab("pp_plaza_slab", [100.0, 0.0, 0.0], 0.0, 1.0)]);
    assert_eq!(paving.top_y([0.0, 0.0, 0.0]), Some(0.14));
    assert!(paving.top_y([100.0, 0.0, 0.0]).is_none());
}

#[test]
fn sloped_quad_interpolates_height_at_center() {
    let flat = [
        [0.0, 5.0, 0.0],
        [10.0, 5.0, 0.0],
        [10.0, 5.0, 10.0],
        [0.0, 5.0, 10.0],
    ];
    assert!((quad_top_y_at_xz(flat, 4.0, 6.0).unwrap() - 5.0).abs() < 1.0e-3);
    let corners = [
        [0.0, 0.0, 0.0],
        [10.0, 10.0, 0.0],
        [10.0, 20.0, 10.0],
        [0.0, 30.0, 10.0],
    ];
    let top = quad_top_y_at_xz(corners, 5.0, 5.0).expect("inside quad");
    assert!((top - 10.0).abs() < 0.1, "top {top}");
}

#[test]
fn overpass_guard_rejects_far_upper_slab() {
    let mut paving = PavingSurfaces::default();
    paving.record_site(0, vec![slab("pp_plaza_slab", [0.0, 12.0, 0.0], 0.0, 1.0)]);
    assert!(paving.top_y([0.0, 8.0, 0.0]).is_none());
    assert_eq!(paving.top_y([0.0, 11.0, 0.0]), Some(12.14));
}
