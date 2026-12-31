use super::*;
use pp_theme::{ScatterLayer, Theme};

fn open_ground(_: f32, _: f32) -> Ground {
    Ground {
        road_m: 20.0,
        height: 40.0,
        slope: 0.1,
    }
}

fn synthetic_roadside_layer(altitude: [f32; 2]) -> ScatterLayer {
    let mut layer = Theme::builtin().scatter[0].clone();
    layer.kind = "grass".to_owned();
    layer.density_per_ha = 120.0;
    layer.min_road_m = 8.0;
    layer.max_road_m = 45.0;
    layer.altitude = altitude;
    layer.max_slope = 1.0;
    layer.cluster = 0.0;
    layer
}

fn chunk_placement_count(layer: &ScatterLayer, height: f32) -> usize {
    plan_chunk(42, layer, 0, 0, |_, _| Ground {
        road_m: 20.0,
        height,
        slope: 0.05,
    })
    .len()
}

#[test]
fn the_same_chunk_places_the_same_props_and_keeps_off_the_road() {
    let theme = Theme::builtin();
    let layer = &theme.scatter[0];
    let once = plan_chunk(theme.seed, layer, 1, -2, open_ground);
    let twice = plan_chunk(theme.seed, layer, 1, -2, open_ground);
    assert_eq!(once.len(), twice.len());
    assert!(
        once.iter()
            .all(|prop| prop.x.is_finite() && prop.scale > 0.0)
    );
    let blocked = plan_chunk(theme.seed, layer, 1, -2, |_, _| Ground {
        road_m: 1.0,
        height: 40.0,
        slope: 0.1,
    });
    assert!(blocked.is_empty());
}

#[test]
fn variant_and_hash_are_stable() {
    assert_eq!(variant_index(1.5, 2.5, 3), variant_index(1.5, 2.5, 3));
    assert!(variant_index(1.5, 2.5, 3) < 3);
    assert_eq!(variant_index(1.0, 2.0, 0), 0);
    assert_eq!(
        instance_hash("tree", 1.0, 2.0, 3.0),
        instance_hash("tree", 1.0, 2.0, 3.0)
    );
    assert_ne!(
        instance_hash("tree", 1.0, 2.0, 3.0),
        instance_hash("rock", 1.0, 2.0, 3.0)
    );
}

#[test]
fn rock_scale_jitter_and_slope_sink_are_bounded_and_stable() {
    let a = rock_scale_xyz(12.5, -44.25, 1.5);
    let b = rock_scale_xyz(12.5, -44.25, 1.5);
    assert_eq!(a, b);
    assert!(a[0] >= 1.5 * 0.84 && a[0] <= 1.5 * 1.16);
    assert!(a[1] >= 1.5 * 0.86 && a[1] <= 1.5 * 1.14);
    assert!(a[2] >= 1.5 * 0.84 && a[2] <= 1.5 * 1.16);

    let flat = rock_slope_sink_m(0.0, 1.0);
    let steep = rock_slope_sink_m(0.8, 1.0);
    assert!(flat > 0.0 && steep > flat);
    assert_eq!(rock_slope_sink_m(0.5, 0.0), 0.0);
}

#[test]
fn keeps_vista_open_clears_outside_trees_but_preserves_inside_and_low_props() {
    let vistas = [VistaWindow {
        x: 100.0,
        z: 200.0,
        out_x: 1.0,
        out_z: 0.0,
        radius_m: 80.0,
    }];
    let mut outside_kept = 0usize;
    let mut outside_total = 0usize;
    for iz in -5..=5 {
        for ix in 1..=10 {
            let x = 100.0 + ix as f32 * 6.0;
            let z = 200.0 + iz as f32 * 6.0;
            if (x - 100.0).hypot(z - 200.0) >= 80.0 {
                continue;
            }
            outside_total += 1;
            let keep = keeps_vista_open("tree", x, z, &vistas);
            assert_eq!(keep, keeps_vista_open("tree", x, z, &vistas));
            if keep {
                outside_kept += 1;
            }
            assert!(keeps_vista_open("grass", x, z, &vistas));
            assert!(keeps_vista_open("flower", x, z, &vistas));
            assert!(keeps_vista_open("rock", x, z, &vistas));
            assert!(keeps_vista_open("bush", x, z, &vistas));
        }
    }
    let cleared_ratio = 1.0 - (outside_kept as f32 / outside_total as f32);
    assert!(
        (0.70..=0.98).contains(&cleared_ratio),
        "expected ~85% of outside trees cleared, got {:.1}% ({outside_kept}/{outside_total} kept)",
        cleared_ratio * 100.0
    );
    for i in 1..=20 {
        assert!(keeps_vista_open(
            "tree",
            100.0 - i as f32 * 3.0,
            200.0,
            &vistas
        ));
    }
    assert!(keeps_vista_open("tree", 250.0, 200.0, &vistas));
}

#[test]
fn keeps_zone_scatter_enforces_enclosure_and_density() {
    assert!(!keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        -12.0,
        ScatterEnclosure::OpenLeft,
        1.0
    ));
    assert!(keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        12.0,
        ScatterEnclosure::OpenLeft,
        1.0
    ));
    assert!(keeps_zone_scatter(
        "rock",
        10.0,
        20.0,
        -12.0,
        ScatterEnclosure::OpenLeft,
        1.0
    ));

    assert!(!keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        15.0,
        ScatterEnclosure::OpenRight,
        1.0
    ));
    assert!(keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        -15.0,
        ScatterEnclosure::OpenRight,
        1.0
    ));

    assert!(!keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        12.0,
        ScatterEnclosure::VillageLane,
        1.0
    ));
    assert!(!keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        -15.9,
        ScatterEnclosure::VillageLane,
        1.0
    ));
    assert!(keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        16.5,
        ScatterEnclosure::VillageLane,
        1.0
    ));
    assert!(keeps_zone_scatter(
        "flower",
        10.0,
        20.0,
        7.0,
        ScatterEnclosure::VillageLane,
        1.0
    ));

    assert!(keeps_zone_scatter(
        "tree",
        10.0,
        20.0,
        8.0,
        ScatterEnclosure::ForestTunnel,
        1.0
    ));

    assert!(!keeps_zone_scatter(
        "grass",
        10.0,
        20.0,
        8.0,
        ScatterEnclosure::Open,
        0.0
    ));

    let mut kept = 0usize;
    let total = 400usize;
    for i in 0..total {
        let x = i as f32 * 3.7;
        let z = (i % 19) as f32 * 5.3;
        let keep = keeps_zone_scatter("tree", x, z, 20.0, ScatterEnclosure::Open, 0.35);
        assert_eq!(
            keep,
            keeps_zone_scatter("tree", x, z, 20.0, ScatterEnclosure::Open, 0.35)
        );
        if keep {
            kept += 1;
        }
    }
    let ratio = kept as f32 / total as f32;
    assert!(
        (0.25..=0.45).contains(&ratio),
        "expected ~35% kept at scatter_density=0.35, got {:.1}%",
        ratio * 100.0
    );
}

#[test]
fn tree_layers_taper_organically_across_outer_span_and_stay_deterministic() {
    let mut tree = Theme::builtin().scatter[0].clone();
    tree.kind = "tree".to_owned();
    tree.density_per_ha = 88.0;
    tree.min_road_m = 10.0;
    tree.max_road_m = 110.0;
    tree.cluster = 0.0;
    tree.altitude = [-50.0, 500.0];
    tree.max_slope = 1.0;

    let count_at = |layer: &ScatterLayer, road_m: f32| -> usize {
        let mut total = 0_usize;
        for cz in -1..=1 {
            for cx in -1..=1 {
                total += plan_chunk(7, layer, cx, cz, |_, _| Ground {
                    road_m,
                    height: 50.0,
                    slope: 0.1,
                })
                .len();
            }
        }
        total
    };

    assert_eq!(count_at(&tree, 9.9), 0);

    let inner_near = count_at(&tree, 20.0);
    let inner_mid = count_at(&tree, 45.0);
    assert!(
        inner_near > 500,
        "expected dense inner forest, got {inner_near}"
    );
    assert_eq!(
        inner_near, inner_mid,
        "inner forest before taper band should stay at full density"
    );

    let at_85 = count_at(&tree, 85.0);
    let at_100 = count_at(&tree, 100.0);
    let at_115 = count_at(&tree, 115.0);
    let past_edge = count_at(&tree, 130.0);
    assert!(
        inner_mid > at_85 && at_85 > at_100 && at_100 > at_115 && at_115 > 0,
        "expected smooth monotonic outer tree taper: inner={inner_mid}, 85m={at_85}, 100m={at_100}, 115m={at_115}"
    );
    assert_eq!(past_edge, 0, "no trees past warped outer bound");

    let mut rock = tree.clone();
    rock.kind = "rock".to_owned();
    assert_eq!(count_at(&rock, 20.0), count_at(&rock, 109.5));
    assert_eq!(count_at(&rock, 110.5), 0);

    let sample = |x: f32, z: f32| Ground {
        road_m: 70.0 + ((x + z) * 0.05).sin() * 40.0,
        height: 50.0,
        slope: 0.1,
    };
    let first = plan_chunk(7, &tree, 2, -1, sample);
    let second = plan_chunk(7, &tree, 2, -1, sample);
    assert_eq!(first.len(), second.len());
    for (a, b) in first.iter().zip(second.iter()) {
        assert_eq!(a.x.to_bits(), b.x.to_bits());
        assert_eq!(a.z.to_bits(), b.z.to_bits());
        assert_eq!(a.scale.to_bits(), b.scale.to_bits());
    }
}

#[test]
fn scatter_places_when_ground_height_inside_altitude_and_skips_outside() {
    let band = synthetic_roadside_layer([-10.0, 80.0]);
    let inside = chunk_placement_count(&band, 25.0);
    assert!(
        inside > 0,
        "expected placements inside altitude band, got {inside}"
    );

    let below = synthetic_roadside_layer([30.0, 80.0]);
    assert_eq!(chunk_placement_count(&below, 5.0), 0);

    let above = synthetic_roadside_layer([-10.0, 20.0]);
    assert_eq!(chunk_placement_count(&above, 90.0), 0);
}

#[test]
fn prevailing_wind_yaw_bounds_jitter_when_random_yaw_is_false() {
    let mut layer = synthetic_roadside_layer([-10.0, 100.0]);
    layer.random_yaw = false;
    layer.wind_yaw_deg = 25.0;
    layer.yaw_jitter_deg = 12.0;
    let items = plan_chunk(23, &layer, 0, 0, open_ground);
    assert!(items.len() > 10, "expected wind-aligned scatter items");
    let min_rad = (25.0_f32 - 12.0).to_radians() - 1e-4;
    let max_rad = (25.0_f32 + 12.0).to_radians() + 1e-4;
    let mut spread_min = f32::INFINITY;
    let mut spread_max = f32::NEG_INFINITY;
    for item in &items {
        assert!(
            item.yaw >= min_rad && item.yaw <= max_rad,
            "wind-blown yaw {:.3} rad outside [{min_rad:.3}, {max_rad:.3}]",
            item.yaw
        );
        spread_min = spread_min.min(item.yaw);
        spread_max = spread_max.max(item.yaw);
    }
    assert!(
        spread_max - spread_min > 5.0_f32.to_radians(),
        "expected natural jitter spread inside ±12 deg band"
    );
}
