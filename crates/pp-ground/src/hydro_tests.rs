use super::*;
use crate::heightfield::GroundNotch;
use pp_course::{CourseRiver, RiverPoint};
use pp_theme::Theme;

use crate::field_test_support::river_field;

#[test]
fn ground_notch_drops_the_span_centre() {
    let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
    let mut field = Field::new(&samples, 7);
    field.use_relief(Theme::builtin().relief, 7);
    let centre_x = 0.0_f32;
    let centre_z = 200.0_f32;
    let natural_centre = field.height(centre_x, centre_z);
    let past_along_z = 221.0_f32;
    let natural_past = field.height(centre_x, past_along_z);
    let outside_x = 30.0_f32;
    let natural_outside = field.height(outside_x, centre_z);
    field.set_notches(vec![GroundNotch {
        x: centre_x,
        z: centre_z,
        dir_x: 0.0,
        dir_z: 1.0,
        half_length_m: 20.0,
        half_width_m: 10.0,
        floor_y: 30.0,
        side_blend_m: 8.0,
    }]);
    assert!(
        (field.height(centre_x, centre_z) - 30.0).abs() < 0.05,
        "notch floor at centre"
    );
    assert!(
        (field.height(centre_x, past_along_z) - natural_past).abs() < 0.05,
        "past half_length keeps natural height"
    );
    assert!(
        (field.height(outside_x, centre_z) - natural_outside).abs() < 0.05,
        "outside side blend keeps natural height"
    );
    assert!(
        natural_centre > 30.0,
        "test setup: natural centre should sit above the notch floor ({natural_centre:.3})"
    );
}

#[test]
fn viaduct_gorge_carves_sloped_winding_ravine_and_protects_nearby_road() {
    // Main viaduct leg along x = 0 (z = -100..460), then switchback leg along x = 95 (z = 460..40).
    let mut samples = Vec::new();
    for step in 0..=56 {
        samples.push([0.0_f32, 100.0, -100.0 + step as f32 * 10.0]);
    }
    for step in 1..=9 {
        samples.push([step as f32 * 10.0, 100.0, 460.0]);
    }
    samples.push([95.0, 100.0, 460.0]);
    for step in 1..=42 {
        samples.push([95.0_f32, 100.0, 460.0 - step as f32 * 10.0]);
    }

    let mut natural = Field::new(&samples, 13);
    natural.use_relief_reach(Theme::builtin().relief, 13, 512.0);
    let mut field = Field::new(&samples, 13);
    field.use_relief_reach(Theme::builtin().relief, 13, 512.0);

    let centre_z = 200.0_f32;
    let floor_y = 72.5_f32; // ~27.3 m drop under a 44 m stone viaduct
    field.set_notches(vec![GroundNotch {
        x: 0.0,
        z: centre_z,
        dir_x: 0.0,
        dir_z: 1.0,
        half_length_m: 20.85,
        half_width_m: 28.0,
        floor_y,
        side_blend_m: 14.0,
    }]);

    // 1. Gorge floor under the viaduct center and outer creek prop sits cleanly at floor_y.
    assert!(
        (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
        "viaduct gorge floor at centre: {:.3}",
        field.height(0.0, centre_z)
    );
    assert!(
        (field.height(-16.0, centre_z) - floor_y).abs() < 0.05,
        "viaduct gorge floor at outer creek prop: {:.3}",
        field.height(-16.0, centre_z)
    );

    // 2. Approach road past the stone end-abutment stays completely untouched.
    let approach_z = centre_z + 21.5;
    assert!(
        (field.height(0.0, approach_z) - natural.height(0.0, approach_z)).abs() < 0.02,
        "approach road past viaduct abutment drifted: {:.3} vs {:.3}",
        field.height(0.0, approach_z),
        natural.height(0.0, approach_z)
    );

    // 3. Smooth sloped gorge walls along `along` directly under the deck (no 90 deg step).
    let mut prev_h = field.height(0.0, centre_z);
    for step in 1..=24 {
        let z = centre_z + step as f32;
        let h = field.height(0.0, z);
        assert!(
            (h - prev_h).abs() < 4.5,
            "steep step under viaduct at along={step}: {prev_h:.2} -> {h:.2}"
        );
        prev_h = h;
    }
    let mid_wall_h = field.height(0.0, centre_z + 15.0);
    assert!(
        mid_wall_h > floor_y + 4.0 && mid_wall_h < natural.height(0.0, centre_z + 15.0) - 4.0,
        "under-deck gorge wall should slope smoothly through mid-height: {mid_wall_h:.2}"
    );

    // 4. Sweeps far past 60 m across the open valley (-X) with organic meander and gentle walls.
    let mut floor_alongs = Vec::new();
    for &across_x in &[-65.0_f32, -100.0, -140.0] {
        let mut best_carve = 0.0_f32;
        let mut best_along = 0.0_f32;
        let mut prev_canyon_h = field.height(across_x, centre_z - 80.0);
        for step in -39..=40 {
            let along = step as f32 * 2.0;
            let z = centre_z + along;
            let h = field.height(across_x, z);
            let nat = natural.height(across_x, z);
            let carve = nat - h;
            if carve > best_carve {
                best_carve = carve;
                best_along = along;
            }
            assert!(
                (h - prev_canyon_h).abs() < 2.8,
                "canyon wall too steep at x={across_x}, along={along}: {prev_canyon_h:.2} -> {h:.2}"
            );
            prev_canyon_h = h;
        }
        assert!(
            best_carve > 14.0,
            "gorge at across={across_x} should remain a deep alpine ravine (carve={best_carve:.2} m)"
        );
        floor_alongs.push(best_along);
    }
    assert!(
        floor_alongs.iter().any(|&a| a.abs() >= 4.0),
        "gorge centerline should wind organically away from along=0: {floor_alongs:?}"
    );

    // 5. Outer valley fade has no dead-end bathtub cliff and returns to natural past 220 m.
    let mut prev_min_carve: Option<f32> = None;
    for step in 10..=58 {
        let x = -(step as f32) * 4.0;
        let max_carve = (-40..=40)
            .map(|dz| {
                let z = centre_z + dz as f32 * 2.0;
                natural.height(x, z) - field.height(x, z)
            })
            .fold(0.0_f32, f32::max);
        if let Some(prev) = prev_min_carve {
            assert!(
                (max_carve - prev).abs() < 3.5,
                "abrupt lateral bathtub step near x={x}: carve {prev:.2} -> {max_carve:.2}"
            );
        }
        prev_min_carve = Some(max_carve);
    }
    assert!(
        (field.height(-225.0, centre_z) - natural.height(-225.0, centre_z)).abs() < 0.02,
        "past outer gorge fade should match natural terrain"
    );

    // 6. Strictly down-carve only across the entire gorge footprint.
    for ix in -56..=56 {
        let x = ix as f32 * 4.0;
        for iz in -20..=20 {
            let z = centre_z + iz as f32 * 4.0;
            let carved = field.height(x, z);
            let nat = natural.height(x, z);
            assert!(
                carved <= nat + 1.0e-4,
                "viaduct gorge raised terrain at ({x}, {z}): carved={carved:.3} > natural={nat:.3}"
            );
        }
    }

    // 7. Nearby switchback road leg at x = 95.0 (plus both shoulders) stays uncarved.
    for &road_x in &[91.0_f32, 95.0, 99.0] {
        for &dz in &[-20.0_f32, 0.0, 20.0] {
            let z = centre_z + dz;
            let carved = field.height(road_x, z);
            let nat = natural.height(road_x, z);
            assert!(
                (carved - nat).abs() < 0.02,
                "nearby switchback road at ({road_x}, {z}) dropped: carved={carved:.3} vs natural={nat:.3}"
            );
        }
    }
}

#[test]
fn short_creek_bridge_notch_stays_narrow_with_smooth_offroad_banks() {
    let samples = vec![[0.0_f32, 50.0, -100.0], [0.0, 50.0, 500.0]];
    let mut natural = Field::new(&samples, 5);
    natural.use_relief_reach(Theme::builtin().relief, 5, 512.0);
    let mut field = Field::new(&samples, 5);
    field.use_relief_reach(Theme::builtin().relief, 5, 512.0);

    let centre_z = 200.0_f32;
    let floor_y = 47.85_f32; // ~2.15 m creek bridge drop
    field.set_notches(vec![GroundNotch {
        x: 0.0,
        z: centre_z,
        dir_x: 0.0,
        dir_z: 1.0,
        half_length_m: 4.45,
        half_width_m: 8.4,
        floor_y,
        side_blend_m: 3.8,
    }]);

    assert!(
        (field.height(0.0, centre_z) - floor_y).abs() < 0.05,
        "creek floor under bridge"
    );
    // Road deck immediately past abutment stays crisp and untouched.
    let road_past = centre_z + 4.6;
    assert!(
        (field.height(0.0, road_past) - natural.height(0.0, road_past)).abs() < 0.02,
        "approach road immediately past creek abutment must stay natural"
    );
    // Away from the road deck (across = 7.0 m), the creek bank tapers gently past half_length_m.
    let bank_z = centre_z + 5.2;
    let bank_h = field.height(7.0, bank_z);
    let nat_bank = natural.height(7.0, bank_z);
    assert!(
        bank_h < nat_bank - 0.15 && bank_h > floor_y + 0.15,
        "off-road creek bank should slope smoothly instead of a 90 deg drop: {bank_h:.3} vs {nat_bank:.3}"
    );
    // Stays strictly narrow laterally outside half_width_m + side_blend_m = 12.2 m.
    assert!(
        (field.height(14.0, centre_z) - natural.height(14.0, centre_z)).abs() < 0.02,
        "creek bridge notch must stay narrow outside side_blend_m"
    );
}

#[test]
fn sloped_river_resolved_water_y_never_rises_downstream() {
    let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
    let mut field = Field::new(&samples, 9);
    field.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    // Raise uncut bank ground on the downstream half so per-point caps climb along +Z
    // while the authored surface stays high and flat.
    let river_x = 220.0_f32;
    field.set_pads(vec![(river_x, 72.0, 42.0, 118.0)]);

    let mut points = Vec::new();
    for step in 0..=36 {
        let z = -72.0 + step as f32 * 4.0;
        points.push(RiverPoint {
            x: river_x,
            z,
            water_y: 120.0,
        });
    }
    let river = CourseRiver {
        id: "uphill_cap".to_owned(),
        width_m: 18.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points,
    };
    field.set_rivers(vec![river]);
    let resolved = &field.resolved_rivers()[0].points;
    assert!(
        resolved.len() >= 3,
        "subdivided resolve should yield multiple points"
    );

    let upstream_y = resolved[0].water_y;
    let last = resolved.last().expect("resolved points");
    let bank_down = field
        .pre_river_height(last.x, last.z)
        .min(field.relief_height(last.x, last.z));
    let cap_down = bank_down - RIVER_BANK_LIP_ABOVE_WATER_M;
    assert!(
        cap_down > upstream_y + 0.25,
        "downstream bank cap ({cap_down:.2}) should sit above upstream water ({upstream_y:.2})"
    );
    assert!(
        last.water_y < cap_down - 1.0e-3,
        "monotonic ribbon must stay below the rising downstream bank cap ({cap_down:.2}), got {:.3}",
        last.water_y
    );

    let mut prev_y = upstream_y;
    for pt in resolved.iter().skip(1) {
        assert!(
            pt.water_y <= prev_y + 1.0e-5,
            "downstream water_y ({:.3}) must not exceed upstream ({:.3}) at z={:.1}",
            pt.water_y,
            prev_y,
            pt.z
        );
        prev_y = pt.water_y;
    }
}

#[test]
fn river_channel_carves_u_trough_and_blends_to_terrain() {
    let river = CourseRiver {
        id: "test".to_owned(),
        width_m: 24.0,
        depth_m: 4.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 180.0,
                z: -120.0,
                water_y: 62.0,
            },
            RiverPoint {
                x: 180.0,
                z: 120.0,
                water_y: 62.0,
            },
        ],
    };
    let field = river_field(vec![river.clone()]);
    let mut without = Field::new(&[[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]], 9);
    without.use_relief_reach(Theme::builtin().relief, 9, 640.0);
    let natural = without.height_exact(180.0, 0.0);
    assert!(
        natural > 62.0 - 4.0 + 0.5,
        "natural meadow should sit above the river bed ({natural:.2})"
    );
    let center = field.height_exact(180.0, 0.0);
    assert!(
        (center - (62.0 - 4.0)).abs() < 0.08,
        "river centre should reach bed_y, got {center:.3}"
    );
    let off_channel_x = 205.0;
    let far_bank = field.height_exact(off_channel_x, 0.0);
    assert!(
        (far_bank - without.height_exact(off_channel_x, 0.0)).abs() < 0.15,
        "outside bank blend should match natural ({far_bank:.2})"
    );
    let mut prev = field.height_exact(off_channel_x, -40.0);
    for step in (-39..=40).step_by(1) {
        let h = field.height_exact(off_channel_x, step as f32);
        assert!(
            (h - prev).abs() < 0.35,
            "river transect step {}: jump {:.3}",
            step,
            (h - prev).abs()
        );
        prev = h;
    }
    assert_eq!(field.rivers().len(), 1);
    assert_eq!(field.rivers()[0].id, river.id);
}

#[test]
fn parallel_river_protects_roadbed_but_bridge_notch_allows_depth() {
    let samples = vec![[0.0_f32, 55.0, -100.0], [0.0, 55.0, 500.0]];
    let river = CourseRiver {
        id: "mill".to_owned(),
        width_m: 28.0,
        depth_m: 5.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: -120.0,
                z: 200.0,
                water_y: 50.0,
            },
            RiverPoint {
                x: 120.0,
                z: 200.0,
                water_y: 50.0,
            },
        ],
    };
    let mut field = Field::new(&samples, 3);
    field.use_relief_reach(Theme::builtin().relief, 3, 512.0);
    field.set_rivers(vec![river]);
    let bed_y = 50.0 - 5.0;
    let natural_beside_road = field.height_exact(4.2, 200.0);
    let channel_mid = field.height_exact(-12.0, 200.0);
    assert!(
        channel_mid <= bed_y + 0.12,
        "open channel should reach bed ({channel_mid:.3})"
    );
    let protected = field.height_exact(3.5, 200.0);
    assert!(
        (protected - natural_beside_road).abs() < 0.08,
        "road shoulder must stay natural ({protected:.3} vs {natural_beside_road:.3})"
    );
    field.set_notches(vec![GroundNotch {
        x: 0.0,
        z: 200.0,
        dir_x: 0.0,
        dir_z: 1.0,
        half_length_m: 26.0,
        half_width_m: 12.0,
        floor_y: bed_y,
        side_blend_m: 6.0,
    }]);
    let under_bridge = field.height(0.0, 200.0);
    assert!(
        under_bridge <= bed_y + 0.08,
        "bridge notch span should allow river bed ({under_bridge:.3})"
    );
    assert!(
        (field.height_exact(3.5, 230.0) - field.height_exact(4.2, 230.0)).abs() < 0.1,
        "past the notch span, road protection should return"
    );
}

#[test]
fn non_water_table_river_never_raises_floating_berms_on_low_terrain() {
    let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
    let mut without = Field::new(&samples, 9);
    without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    // Case 1: water surface sits well above natural terrain (even bed_y > natural).
    // Non-water-table rivers must NEVER lift low terrain into raised aqueduct levees.
    let natural_at_lip = without.height_exact(192.0, 0.0);
    let high_water_y = natural_at_lip + 6.0;
    let depth_m = 3.5;
    let elevated = CourseRiver {
        id: "elevated_flume".to_owned(),
        width_m: 24.0,
        depth_m,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 180.0,
                z: -120.0,
                water_y: high_water_y,
            },
            RiverPoint {
                x: 180.0,
                z: 120.0,
                water_y: high_water_y,
            },
        ],
    };
    let high_field = river_field(vec![elevated]);
    assert!(
        natural_at_lip < high_water_y - 1.0,
        "test setup: natural terrain ({natural_at_lip:.2}) must sit below water_y ({high_water_y:.2})"
    );
    // Resolved water surface must clamp strictly below the lowest adjacent bank ground
    // so the river never floats as a raised aqueduct/viaduct.
    let high_resolved = high_field.resolved_rivers()[0]
        .closest_sample(180.0, 0.0)
        .expect("resolved elevated river")
        .water_y;
    assert!(
        high_resolved <= natural_at_lip - RIVER_BANK_LIP_ABOVE_WATER_M + 1.0e-3,
        "resolved water_y ({high_resolved:.3}) must sit at least {RIVER_BANK_LIP_ABOVE_WATER_M} m below bank ({natural_at_lip:.3})"
    );
    for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
        let nat = without.height_exact(x, 0.0);
        let h = high_field.height_exact(x, 0.0);
        assert!(
            h <= nat + 1.0e-4,
            "non-water-table river raised terrain into a berm at x={x}: {h:.3} > natural {nat:.3}"
        );
    }
    assert!(
        high_field.height_exact(180.0, 0.0) < high_resolved - depth_m + 0.08,
        "even when authored high, river centre must carve below resolved water_y as the low point"
    );

    // Case 2: authored water_y sits slightly above natural terrain.
    // The resolved water surface drops under the surrounding earth, the bed carves to the
    // lowest point, and the cut bank rises above the water surface without raising any berm.
    let natural_center = without.height_exact(180.0, 0.0);
    let mid_water_y = natural_center.max(natural_at_lip) + 1.0;
    let shallow_bank = CourseRiver {
        id: "low_bank_river".to_owned(),
        width_m: 24.0,
        depth_m: 4.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 180.0,
                z: -120.0,
                water_y: mid_water_y,
            },
            RiverPoint {
                x: 180.0,
                z: 120.0,
                water_y: mid_water_y,
            },
        ],
    };
    let low_bank_field = river_field(vec![shallow_bank]);
    let resolved_mid_y = low_bank_field.resolved_rivers()[0]
        .closest_sample(180.0, 0.0)
        .expect("resolved low-bank river")
        .water_y;
    assert!(
        resolved_mid_y <= natural_at_lip - RIVER_BANK_LIP_ABOVE_WATER_M + 1.0e-3,
        "resolved water_y ({resolved_mid_y:.3}) must sit below natural bank ({natural_at_lip:.3})"
    );
    let expected_bed = resolved_mid_y - 4.0;
    let center_y = low_bank_field.height_exact(180.0, 0.0);
    assert!(
        (center_y - expected_bed).abs() < 0.08,
        "channel centre should carve down to {expected_bed:.2}, got {center_y:.3}"
    );
    for x in [160.0_f32, 168.0, 174.0, 180.0, 186.0, 192.0, 197.0, 205.0] {
        let nat = without.height_exact(x, 0.0);
        let h = low_bank_field.height_exact(x, 0.0);
        assert!(
            h <= nat + 1.0e-4,
            "low-bank river raised terrain above natural relief at x={x}: {h:.3} > {nat:.3}"
        );
    }
    assert!(
        low_bank_field.height_exact(193.5, 0.0) > resolved_mid_y,
        "cut bank outside half_width must sit above resolved water_y to overlap ribbon edge"
    );
}

#[test]
fn authored_river_is_lowest_point_with_water_under_bank_lip() {
    let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
    let mut baseline = Field::new(&samples, 9);
    baseline.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    let river = CourseRiver {
        id: "cut_channel".to_owned(),
        width_m: 20.0,
        depth_m: 3.2,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 160.0,
                z: -100.0,
                water_y: 62.0,
            },
            RiverPoint {
                x: 160.0,
                z: 100.0,
                water_y: 62.0,
            },
        ],
    };
    let field = river_field(vec![river]);
    let water_y = field.resolved_rivers()[0]
        .closest_sample(160.0, 0.0)
        .expect("resolved")
        .water_y;
    let center_y = field.height(160.0, 0.0);

    // Centre is strictly the lowest point across the entire corridor transect.
    for dx in -24..=24 {
        let x = 160.0 + dx as f32;
        let h = field.height(x, 0.0);
        let nat = baseline.height(x, 0.0);
        assert!(
            h >= center_y - 1.0e-3,
            "river centre ({center_y:.3}) must be the lowest point in its corridor, got {h:.3} at dx={dx}"
        );
        assert!(
            h <= nat + 1.0e-4,
            "river must never raise terrain above natural at dx={dx}: {h:.3} > {nat:.3}"
        );
    }

    // Full authored width_m (|dx| < 10 m) sits strictly below water_y so the earth
    // cut exposes the full blue ribbon.
    for dx in -9..=9 {
        let x = 160.0 + dx as f32;
        let h = field.height(x, 0.0);
        assert!(
            h < water_y,
            "inside river width at dx={dx}, bed ({h:.3}) must sit below water_y ({water_y:.3})"
        );
    }

    // Outside half_width (|dx| >= 11 m), the carved earth rises strictly above water_y
    // so the water ribbon sits tucked slightly under the surrounding earth.
    for dx in [-12_i32, -11, 11, 12] {
        let x = 160.0 + dx as f32;
        let h = field.height(x, 0.0);
        assert!(
            h > water_y,
            "cut bank at dx={dx} ({h:.3}) must sit above water_y ({water_y:.3})"
        );
    }
}

#[test]
fn non_water_table_river_tapers_channel_ends_while_water_table_stays_full_depth() {
    let samples = vec![[0.0_f32, 80.0, -200.0], [0.0, 80.0, 600.0]];
    let mut without = Field::new(&samples, 9);
    without.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    let water_y = 62.0_f32;
    let depth_m = 4.0_f32;
    let bed_y = water_y - depth_m;
    let river = CourseRiver {
        id: "tapered_creek".to_owned(),
        width_m: 24.0,
        depth_m,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 180.0,
                z: -120.0,
                water_y,
            },
            RiverPoint {
                x: 180.0,
                z: 120.0,
                water_y,
            },
        ],
    };

    // Without water_table_y: endpoints taper smoothly to natural terrain over 10 m,
    // eliminating vertical dead-end ditches and craters past the polyline ends.
    let non_wt = river_field(vec![river.clone()]);
    for z in [-126.0_f32, -120.0, 120.0, 126.0] {
        let nat = without.height_exact(180.0, z);
        let h = non_wt.height_exact(180.0, z);
        assert!(
            (h - nat).abs() < 1.0e-3,
            "non-water-table river end at z={z} should match natural terrain ({h:.3} vs {nat:.3})"
        );
    }
    for z in [-115.0_f32, 115.0] {
        let nat = without.height_exact(180.0, z);
        let h = non_wt.height_exact(180.0, z);
        assert!(
            h > bed_y + 0.5 && h < nat - 0.5,
            "mid-taper at z={z} should smoothly ramp between bed ({bed_y:.2}) and natural ({nat:.2}), got {h:.3}"
        );
    }
    for z in [-108.0_f32, 0.0, 108.0] {
        let h = non_wt.height_exact(180.0, z);
        assert!(
            (h - bed_y).abs() < 0.08,
            "interior channel at z={z} must keep full depth ({h:.3} vs {bed_y:.2})"
        );
    }

    // With water_table_y: inlets stay full depth right to their endpoints so they
    // open seamlessly into the valley lake.
    let mut wt = river_field(vec![river]);
    wt.set_water_table_y(Some(water_y));
    for z in [-120.0_f32, 120.0] {
        let h = wt.height_exact(180.0, z);
        assert!(
            (h - bed_y).abs() < 0.08,
            "water-table river inlet at z={z} must remain full depth ({h:.3} vs {bed_y:.2})"
        );
    }
}

#[test]
fn river_proximity_queries_match_geometry() {
    let river = CourseRiver {
        id: "q".to_owned(),
        width_m: 20.0,
        depth_m: 3.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 300.0,
                z: -50.0,
                water_y: 40.0,
            },
            RiverPoint {
                x: 300.0,
                z: 50.0,
                water_y: 40.0,
            },
        ],
    };
    let field = river_field(vec![river]);
    let centre = field.river_edge_distance_m(300.0, 0.0).expect("river");
    let on_lip = field.river_edge_distance_m(310.0, 0.0).expect("river");
    let outside = field.river_edge_distance_m(325.0, 0.0).expect("river");
    assert!(centre < -5.0, "inside water {centre:.3}");
    assert!(on_lip.abs() < 0.05, "on lip {on_lip:.3}");
    assert!((outside - 15.0).abs() < 0.05, "outside {outside:.3}");
    assert!(field.is_in_river(300.0, 0.0, 0.0));
    assert!(field.is_in_river(309.0, 0.0, 1.0));
    assert!(!field.is_in_river(325.0, 0.0, 0.0));
    assert_eq!(field.river_distance_m(300.0, 0.0), Some(centre));
}

#[test]
fn water_table_y_down_carves_river_without_raising_low_valley_or_touching_roadbed() {
    let samples: Vec<[f32; 3]> = (-50..=150)
        .map(|step| [0.0_f32, 4.0, step as f32 * 4.0])
        .collect();
    let mut baseline = Field::new(&samples, 9);
    baseline.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    // Pick a water table that sits above a natural valley depression at (140, 0)
    // while staying below the roadbed, proving down-carve-only never lifts berms.
    let natural_valley = baseline.height(140.0, 0.0);
    let natural_channel = baseline.height(80.0, 0.0);
    let water_y = natural_valley.min(natural_channel) + 1.5;
    let depth_m = 3.4_f32;
    let river_high = CourseRiver {
        id: "valley_river".to_owned(),
        width_m: 16.0,
        depth_m,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 80.0,
                z: -150.0,
                water_y,
            },
            RiverPoint {
                x: 80.0,
                z: 150.0,
                water_y,
            },
        ],
    };
    let river_crossing_road = CourseRiver {
        id: "near_road".to_owned(),
        width_m: 16.0,
        depth_m,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: -60.0,
                z: 240.0,
                water_y,
            },
            RiverPoint {
                x: 60.0,
                z: 240.0,
                water_y,
            },
        ],
    };
    let mut field = Field::new(&samples, 9);
    field.use_relief_reach(Theme::builtin().relief, 9, 640.0);
    field.set_rivers(vec![river_high, river_crossing_road]);
    field.set_water_table_y(Some(water_y));
    assert_eq!(field.water_table_y(), Some(water_y));

    // Channel centre carves down to water_y - depth_m (never above natural ground).
    let center_y = field.height(80.0, 0.0);
    let expected_bed = (water_y - depth_m).min(natural_channel);
    assert!(
        (center_y - expected_bed).abs() < 0.08,
        "riverbed should carve down to {expected_bed:.2}, got {center_y:.3}"
    );

    // Down-carve-only invariant: terrain is NEVER pushed upward into a raised levee/berm,
    // and natural valley basins dipping below water_y stay untouched!
    for &(x, z) in &[
        (72.0_f32, 0.0_f32),
        (88.0, 0.0),
        (94.0, 0.0),
        (140.0, 0.0),
        (-120.0, 0.0),
        (200.0, 100.0),
    ] {
        let nat = baseline.height(x, z);
        let h = field.height(x, z);
        assert!(
            h <= nat + 1.0e-4,
            "water_table_y raised terrain into a berm at ({x}, {z}): {h:.3} > natural {nat:.3}"
        );
    }
    assert!(
        (field.height(140.0, 0.0) - natural_valley).abs() < 1.0e-4,
        "natural valley floor below water_y must remain at natural height ({:.3} vs {:.3})",
        field.height(140.0, 0.0),
        natural_valley
    );

    // Non-bridge roadbed stays protected even where a river crosses the corridor.
    let natural_road = baseline.height(0.0, 240.0);
    let road_h = field.height(0.0, 240.0);
    assert!(
        (road_h - natural_road).abs() < 0.05,
        "non-bridge roadbed must stay protected ({road_h:.3} vs {natural_road:.3})"
    );
}

#[test]
fn water_table_y_submerges_low_valley_levee_while_keeping_hills_and_road_dry() {
    let samples: Vec<[f32; 3]> = (-25..=150)
        .map(|step| {
            let z = step as f32 * 4.0;
            let y = 1.0 + 9.0 * relief::smoothstep(100.0, 300.0, z);
            [0.0_f32, y, z]
        })
        .collect();
    let mut flat_relief = Theme::builtin().relief;
    flat_relief.amplitude_m = 0.0;
    flat_relief.side_m = 0.0;

    let mut baseline = Field::new(&samples, 9);
    baseline.use_relief_reach(flat_relief.clone(), 9, 640.0);

    // River runs parallel to the road at x = 24 m (half_width = 8 m).
    // At x = 42 m (18 m from river centerline, 42 m from road), place water_y
    // 0.8 m below the natural valley shoulder so it would otherwise form an
    // isolated green levee outside half_width + bank_blend_m (14.8 m).
    let low_x = 42.0_f32;
    let low_z = 0.0_f32;
    let baseline_low = baseline.height(low_x, low_z);
    let water_y = baseline_low - 0.8;

    let hill_x = 42.0_f32;
    let hill_z = 450.0_f32;
    let baseline_hill = baseline.height(hill_x, hill_z);
    assert!(
        baseline_hill >= water_y + 4.5,
        "test setup expects hillside >= water_y + 4.5 m ({baseline_hill:.2} vs {water_y:.2})"
    );

    let river = CourseRiver {
        id: "valley_canal".to_owned(),
        width_m: 16.0,
        depth_m: 3.4,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 24.0,
                z: -80.0,
                water_y,
            },
            RiverPoint {
                x: 24.0,
                z: 520.0,
                water_y,
            },
        ],
    };

    let mut field = Field::new(&samples, 9);
    field.use_relief_reach(flat_relief, 9, 640.0);
    // Set rivers before water_table_y (matching production course setup) to verify
    // river_bounds expands to cover the outer basin blend.
    field.set_rivers(vec![river]);
    field.set_water_table_y(Some(water_y));

    // Low valley shoulder 18 m outside river centerline is submerged cleanly below water_y.
    let submerged_h = field.height(low_x, low_z);
    let submerged_exact = field.height_exact(low_x, low_z);
    assert!(
        submerged_h < water_y - 1.0,
        "low valley shoulder must submerge below water_y ({submerged_h:.3} vs {water_y:.3})"
    );
    assert!(
        (submerged_h - submerged_exact).abs() < 1.0e-4,
        "height ({submerged_h:.3}) and height_exact ({submerged_exact:.3}) should agree"
    );

    // Channel centerline keeps its full authored depth.
    let center_y = field.height(24.0, low_z);
    let expected_bed = (water_y - 3.4).min(baseline.height(24.0, low_z));
    assert!(
        (center_y - expected_bed).abs() < 0.08,
        "river channel centre must preserve depth ({center_y:.3} vs {expected_bed:.3})"
    );

    // Higher hillside (>= water_y + 4.5 m) at the same 18 m lateral offset stays untouched.
    let hill_h = field.height(hill_x, hill_z);
    assert!(
        (hill_h - baseline_hill).abs() < 1.0e-4,
        "higher hillside must stay untouched ({hill_h:.3} vs {baseline_hill:.3})"
    );

    // Roadbed and dry shoulder (road_dist <= 8 m) remain untouched.
    for &(x, z) in &[(0.0_f32, 0.0_f32), (7.5, 0.0), (0.0, 450.0)] {
        let nat = baseline.height(x, z);
        let h = field.height(x, z);
        assert!(
            (h - nat).abs() < 1.0e-4,
            "road/shoulder at ({x}, {z}) must stay dry ({h:.3} vs {nat:.3})"
        );
    }
}

#[test]
fn height_exact_matches_height_on_a_carved_river_near_the_road() {
    let river = CourseRiver {
        id: "stack".to_owned(),
        width_m: 16.0,
        depth_m: 2.5,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: 40.0,
                z: -80.0,
                water_y: 70.0,
            },
            RiverPoint {
                x: 40.0,
                z: 80.0,
                water_y: 70.0,
            },
        ],
    };
    let mut field = river_field(vec![river]);
    field.set_pads(vec![(48.0, 0.0, 10.0, 78.0)]);
    for &(x, z) in &[(40.0_f32, 0.0), (48.0, 0.0), (0.0, 0.0)] {
        let height = field.height(x, z);
        let exact = field.height_exact(x, z);
        assert!(
            (height - exact).abs() < 0.05,
            "height ({height:.3}) and height_exact ({exact:.3}) must agree at ({x}, {z})"
        );
    }
}

#[test]
fn bridge_notch_still_carves_a_river_under_the_deck() {
    let river = CourseRiver {
        id: "under_bridge".to_owned(),
        width_m: 12.0,
        depth_m: 2.0,
        valley_width_m: 0.0,
        points: vec![
            RiverPoint {
                x: -40.0,
                z: 0.0,
                water_y: 76.0,
            },
            RiverPoint {
                x: 40.0,
                z: 0.0,
                water_y: 76.0,
            },
        ],
    };
    let mut field = river_field(vec![river]);
    let road_y = field.height(0.0, 0.0);
    field.set_notches(vec![GroundNotch {
        x: 0.0,
        z: 0.0,
        dir_x: 0.0,
        dir_z: 1.0,
        half_length_m: 8.0,
        half_width_m: 10.0,
        floor_y: road_y - 3.0,
        side_blend_m: 3.0,
    }]);
    let under = field.height(0.0, 0.0);
    assert!(
        under < road_y - 0.4,
        "bridge notch must still cut the river corridor under the deck ({under:.3} vs road {road_y:.3})"
    );
    let bank = field.height(0.0, 18.0);
    assert!(
        bank > under,
        "cut bank away from the deck must sit above the carved floor ({bank:.3} vs {under:.3})"
    );
}

#[test]
fn sloped_river_valley_width_carves_broad_valley_and_protects_road() {
    let samples: Vec<[f32; 3]> = (-50..=150)
        .map(|step| [0.0_f32, 80.0, step as f32 * 4.0])
        .collect();
    let mut natural = Field::new(&samples, 9);
    natural.use_relief_reach(Theme::builtin().relief, 9, 640.0);

    let river_x = 40.0_f32;
    let width_m = 10.0_f32; // half_width = 5.0 -> banks at x = 35 and x = 45
    let depth_m = 3.0_f32;
    let points = vec![
        RiverPoint {
            x: river_x,
            z: -120.0,
            water_y: 66.0,
        },
        RiverPoint {
            x: river_x,
            z: 120.0,
            water_y: 58.0,
        },
    ];

    let mut narrow = Field::new(&samples, 9);
    narrow.use_relief_reach(Theme::builtin().relief, 9, 640.0);
    narrow.set_rivers(vec![CourseRiver {
        id: "narrow_slot".to_owned(),
        width_m,
        depth_m,
        valley_width_m: 0.0,
        points: points.clone(),
    }]);

    let mut valley = Field::new(&samples, 9);
    valley.use_relief_reach(Theme::builtin().relief, 9, 640.0);
    valley.set_rivers(vec![CourseRiver {
        id: "broad_valley".to_owned(),
        width_m,
        depth_m,
        valley_width_m: 50.0,
        points,
    }]);

    // 25 m beyond each bank edge (x = 10.0 on the road side, x = 70.0 on the far hillside):
    // narrow default carving leaves terrain untouched, while valley_width_m = 50.0 down-carves both walls.
    for &x in &[10.0_f32, 70.0] {
        let nat = natural.height(x, 0.0);
        let nar = narrow.height(x, 0.0);
        let val = valley.height(x, 0.0);
        assert!(
            (nar - nat).abs() < 1.0e-4,
            "narrow default river should leave terrain 25 m from bank untouched at x={x}: {nar:.3} vs {nat:.3}"
        );
        assert!(
            val < nat - 1.0,
            "valley_width_m=50.0 should down-carve broad valley slope at x={x}: {val:.3} vs natural {nat:.3}"
        );
        assert!(
            (val - valley.height_exact(x, 0.0)).abs() < 1.0e-4,
            "height and height_exact should agree on valley wall at x={x}"
        );
    }

    // Broad valley slopes smoothly downward from both hillsides into the riverbed.
    let water_y = valley.resolved_rivers()[0]
        .closest_sample(river_x, 0.0)
        .expect("resolved valley river")
        .water_y;
    assert!(
        valley.height(70.0, 0.0) > valley.height(55.0, 0.0)
            && valley.height(55.0, 0.0) > valley.height(45.0, 0.0)
            && valley.height(45.0, 0.0) >= water_y - 0.05,
        "far hillside should slope smoothly down into right bank"
    );
    assert!(
        valley.height(10.0, 0.0) > valley.height(25.0, 0.0)
            && valley.height(25.0, 0.0) > valley.height(35.0, 0.0)
            && valley.height(35.0, 0.0) >= water_y - 0.05,
        "road-side hillside should slope smoothly down into left bank"
    );

    // Strictly down-carved only across the entire valley envelope (zero raised berms).
    for ix in -20..=100 {
        let x = ix as f32;
        let nat = natural.height(x, 0.0);
        let val = valley.height(x, 0.0);
        assert!(
            val <= nat + 1.0e-4,
            "valley_width_m raised terrain above natural at x={x}: {val:.3} > {nat:.3}"
        );
    }

    // Nearby parallel roadbed (x = 0.0) and shoulders (x = -4.0..=4.0) stay 100% protected
    // even though the 50 m valley envelope reaches x = -15.0 past the road.
    for &road_x in &[-4.0_f32, 0.0, 4.0] {
        let nat = natural.height(road_x, 0.0);
        let val = valley.height(road_x, 0.0);
        assert!(
            (val - nat).abs() < 1.0e-4,
            "parallel road at x={road_x} must stay 100% uncarved ({val:.3} vs {nat:.3})"
        );
    }
}
