use super::*;

/// Original full-scan `blend_heights` for bit-identical comparison.
fn blend_heights_reference(samples: &[[f32; 3]], x: f32, z: f32) -> Option<(f32, f32, f32)> {
    if samples.is_empty() {
        return None;
    }
    let mut best_d = f32::MAX;
    let mut best_y = 0.0_f32;
    let mut near_w = 0.0_f32;
    let mut near_y = 0.0_f32;
    let mut far_w = 0.0_f32;
    let mut far_y = 0.0_f32;
    let inv_near = 1.0 / (2.0 * 10.0 * 10.0);
    let inv_far = 1.0 / (2.0 * 55.0 * 55.0);
    for sample in samples {
        let dx = sample[0] - x;
        let dz = sample[2] - z;
        let d2 = dx * dx + dz * dz;
        if d2 < best_d {
            best_d = d2;
            best_y = sample[1];
        }
    }
    let reach = best_d + 96_800.0;
    let tight_reach = best_d + 3_200.0;
    for (index, sample) in samples.iter().enumerate() {
        let dx = sample[0] - x;
        let dz = sample[2] - z;
        let d2 = dx * dx + dz * dz;
        if d2 > reach {
            continue;
        }
        if d2 <= tight_reach {
            let wn = (-d2 * inv_near).exp();
            near_w += wn;
            near_y += wn * sample[1];
        }
        if index % 4 == 0 {
            let wf = (-d2 * inv_far).exp();
            far_w += wf;
            far_y += wf * sample[1];
        }
    }
    let wide = if far_w > 1.0e-20 {
        far_y / far_w
    } else {
        best_y
    };
    let tight = if near_w > 1.0e-20 {
        near_y / near_w
    } else {
        wide
    };
    Some((best_d.sqrt(), tight, wide))
}

fn assert_blend_bits_equal(index: &RoadIndex, x: f32, z: f32) {
    let got = index.blend_heights(x, z);
    let expect = blend_heights_reference(&index.samples, x, z);
    match (got, expect) {
        (None, None) => {}
        (Some((gd, gt, gw)), Some((ed, et, ew))) => {
            assert_eq!(gd.to_bits(), ed.to_bits(), "distance at ({x}, {z})");
            assert_eq!(gt.to_bits(), et.to_bits(), "tight at ({x}, {z})");
            assert_eq!(gw.to_bits(), ew.to_bits(), "wide at ({x}, {z})");
        }
        (got, expect) => {
            panic!("option mismatch at ({x}, {z}): got {got:?}, expect {expect:?}");
        }
    }
}

fn winding_20k_samples() -> Vec<[f32; 3]> {
    let mut samples = Vec::with_capacity(20_500);
    let mut x = 0.0_f32;
    let mut z = 0.0_f32;
    let mut y = 0.0_f32;
    let mut step = 0_usize;
    while samples.len() < 20_000 {
        let spacing = 1.0 + (step % 2) as f32;
        let phase = (step / 120) % 4;
        let dz = match phase {
            0 => 0.35_f32,
            1 => -0.35_f32,
            2 => 0.35_f32,
            _ => -0.35_f32,
        };
        if step % 480 == 240 {
            z += 48.0;
            y += 12.0;
        }
        x += spacing;
        z += dz * spacing;
        y += 0.06 + (step % 13) as f32 * 0.001;
        samples.push([x, y, z]);
        step += 1;
    }
    samples
}

fn short_road(len: usize) -> Vec<[f32; 3]> {
    (0..len)
        .map(|i| {
            let t = i as f32;
            [t * 1.5, t * 0.2, (i % 3) as f32 * 0.5]
        })
        .collect()
}

fn lcg_next(state: &mut u64) -> u32 {
    *state = state.wrapping_mul(1_103_515_245).wrapping_add(12_345);
    (*state >> 16) as u32
}

fn ladder() -> RoadIndex {
    let mut samples = Vec::new();
    for step in 0..50 {
        let z = step as f32 * 4.0;
        samples.push([0.0, 0.0, z]);
        samples.push([67.0, 28.0, z]);
    }
    RoadIndex::build(&samples)
}

fn height_at(index: &RoadIndex, x: f32, z: f32) -> f32 {
    let (distance, road_y) = index.nearest(x, z, 80.0).unwrap();
    let mut height = conform_height(distance, road_y, 90.0);
    index.visit_within(x, z, 80.0, |leg_distance, leg_y| {
        if let Some(cap) = leg_cap(leg_distance, leg_y) {
            height = height.min(cap);
        }
    });
    height
}

#[test]
fn blend_heights_empty_index() {
    let index = RoadIndex::build(&[]);
    assert!(index.blend_heights(0.0, 0.0).is_none());
    assert!(blend_heights_reference(&index.samples, 0.0, 0.0).is_none());
}

#[test]
fn blend_heights_fewer_than_one_block() {
    let index = RoadIndex::build(&short_road(10));
    let probes = [(0.0, 0.0), (5.0, 0.0), (50.0, 50.0), (500.0, 500.0)];
    for (x, z) in probes {
        assert_blend_bits_equal(&index, x, z);
    }
}

#[test]
fn blend_heights_non_multiple_block_length() {
    let index = RoadIndex::build(&short_road(BLOCK_LEN * 3 + 7));
    assert_blend_bits_equal(&index, 12.0, 3.0);
    assert_blend_bits_equal(&index, 300.0, 1_000.0);
}

#[test]
fn blend_heights_ladder_reference_points() {
    let index = ladder();
    let probes = [
        (0.0, 100.0),
        (67.0, 100.0),
        (33.5, 100.0),
        (3.0, 80.0),
        (64.0, 80.0),
        (50.0, 50.0),
        (300.0, 0.0),
        (5_000.0, 5_000.0),
    ];
    for (x, z) in probes {
        assert_blend_bits_equal(&index, x, z);
    }
}

#[test]
fn blend_heights_winding_20k_fixed_probes() {
    let samples = winding_20k_samples();
    let index = RoadIndex::build(&samples);
    let mid = samples[samples.len() / 2];
    let probes = [
        (mid[0], mid[2]),
        (mid[0] + 3.0, mid[2] + 4.0),
        (mid[0] + 50.0, mid[2]),
        (mid[0], mid[2] + 300.0),
        (mid[0] + 1_000.0, mid[2] + 1_000.0),
        (mid[0] + 5_000.0, mid[2] - 5_000.0),
        (samples[0][0], samples[0][2]),
        (samples.last().unwrap()[0], samples.last().unwrap()[2]),
    ];
    for (x, z) in probes {
        assert_blend_bits_equal(&index, x, z);
    }
}

#[test]
fn blend_heights_winding_20k_grid_sweep() {
    let samples = winding_20k_samples();
    let index = RoadIndex::build(&samples);
    let (mut min_x, mut max_x, mut min_z, mut max_z) = (f32::MAX, f32::MIN, f32::MAX, f32::MIN);
    for s in &samples {
        min_x = min_x.min(s[0]);
        max_x = max_x.max(s[0]);
        min_z = min_z.min(s[2]);
        max_z = max_z.max(s[2]);
    }
    let margin = 800.0_f32;
    min_x -= margin;
    max_x += margin;
    min_z -= margin;
    max_z += margin;
    let mut state = 0xC0FFEE_u64;
    for _ in 0..4_096 {
        let ux = lcg_next(&mut state);
        let uz = lcg_next(&mut state);
        let fx = ux as f32 / u32::MAX as f32;
        let fz = uz as f32 / u32::MAX as f32;
        let x = min_x + (max_x - min_x) * fx;
        let z = min_z + (max_z - min_z) * fz;
        assert_blend_bits_equal(&index, x, z);
    }
}

#[test]
fn blend_heights_far_underflow_matches_reference() {
    let samples = winding_20k_samples();
    let index = RoadIndex::build(&samples);
    let mid = samples[samples.len() / 2];
    let offsets = [0.0_f32, 50.0, 200.0, 800.0, 2_000.0, 4_000.0, 6_000.0];
    for offset in offsets {
        assert_blend_bits_equal(&index, mid[0] + offset, mid[2] + offset);
        assert_blend_bits_equal(&index, mid[0] - offset, mid[2] - offset);
    }
    let inv_far = 1.0_f32 / (2.0 * 55.0 * 55.0);
    let mut probe_d2 = 600_000.0_f32;
    while (-probe_d2 * inv_far).exp() != 0.0_f32 {
        probe_d2 += 10_000.0;
    }
    let probe_d = probe_d2.sqrt();
    assert_blend_bits_equal(&index, mid[0] + probe_d, mid[2]);
    assert_blend_bits_equal(&index, mid[0], mid[2] + probe_d);
}

#[test]
fn blend_heights_pass2_visits_few_samples_near_road() {
    let samples = winding_20k_samples();
    let index = RoadIndex::build(&samples);
    let mid = samples[samples.len() / 2];
    let examined = index.pass2_samples_examined(mid[0] + 2.0, mid[2] + 1.0);
    let total = samples.len();
    assert!(
        examined < total / 4,
        "examined {examined} of {total} (need < {})",
        total / 4
    );
}

#[test]
fn parallel_legs_keep_their_own_height() {
    let index = ladder();
    let low = height_at(&index, 0.0, 100.0);
    let high = height_at(&index, 67.0, 100.0);
    assert!(low < 1.0, "lower leg buried at {low}");
    assert!(high > 26.0, "upper leg dropped to {high}");
}

#[test]
fn a_point_on_either_leg_is_inside_the_keep_out() {
    let index = ladder();
    let (low, _) = index.nearest(3.0, 80.0, 40.0).unwrap();
    let (high, _) = index.nearest(64.0, 80.0, 40.0).unwrap();
    let (middle, _) = index.nearest(33.5, 80.0, 40.0).unwrap();
    assert!(low < 5.0, "{low}");
    assert!(high < 5.0, "{high}");
    assert!(middle > 30.0, "{middle}");
}

#[test]
fn nearest_segment_distance_on_straight_spaced_samples() {
    let samples = vec![[0.0_f32, 0.0, 0.0], [2.0, 0.0, 0.0], [4.0, 0.0, 0.0]];
    let index = RoadIndex::build(&samples);
    let mid = index.nearest_segment_distance(1.0, 0.0, 2.0).unwrap();
    assert!(mid.abs() < 1.0e-5, "midpoint distance {mid}");
    let lateral = index.nearest_segment_distance(1.0, 0.5, 2.0).unwrap();
    assert!((lateral - 0.5).abs() < 1.0e-5, "lateral {lateral}");
    assert!(index.nearest_segment_distance(1.0, 5.0, 1.0).is_none());
    let point = index.nearest(1.0, 0.0, 2.0).unwrap().0;
    assert!(
        (point - 1.0).abs() < 1.0e-5,
        "nearest sample still ~1 m: {point}"
    );
}

#[test]
fn bank_height_offset_zero_on_flat_road() {
    let samples = vec![[0.0_f32, 10.0, 0.0], [0.0, 10.0, 50.0], [0.0, 10.0, 100.0]];
    let mut index = RoadIndex::build(&samples);
    index.set_banks(&[0.0, 0.0, 0.0]);
    assert_eq!(index.bank_height_offset(0.0, 25.0), 0.0);
    index.set_banks(&[0.0, 0.0]); // length mismatch clears banks
    assert_eq!(index.bank_height_offset(-3.0, 25.0), 0.0);
}

#[test]
fn bank_height_offset_right_bank_lowers_right_raises_left() {
    let samples = vec![[0.0_f32, 10.0, 0.0], [0.0, 10.0, 100.0]];
    let mut index = RoadIndex::build(&samples);
    let bank = 0.105_f32;
    let sin_b = bank.sin();
    index.set_banks(&[bank, bank]);
    // Travel +Z: rider right is -X (lateral +3 at x = -3).
    let right = index.bank_height_offset(-3.0, 0.5);
    let left = index.bank_height_offset(3.0, 0.5);
    assert!(
        (right - (-3.0 * sin_b)).abs() < 1.0e-4,
        "right inside should drop bed: {right}"
    );
    assert!(
        (left - (3.0 * sin_b)).abs() < 1.0e-4,
        "left outside should raise bed: {left}"
    );
}

#[test]
fn bank_height_offset_linear_in_shoulder_and_fades_by_18m() {
    let samples: Vec<[f32; 3]> = (0..=20)
        .map(|step| [0.0_f32, 10.0, step as f32 * 2.0])
        .collect();
    let mut index = RoadIndex::build(&samples);
    let bank = 0.08_f32;
    let sin_b = bank.sin();
    let banks = vec![bank; samples.len()];
    index.set_banks(&banks);
    let query_z = 20.0_f32;
    for lateral in [-4.6_f32, -2.4, 0.0, 2.4, 4.6] {
        let x = -lateral;
        let y = index.bank_height_offset(x, query_z);
        let expect = -lateral.clamp(-4.6, 4.6) * sin_b;
        assert!(
            (y - expect).abs() < 1.0e-4,
            "lateral {lateral}: got {y}, expect {expect}"
        );
    }
    let at_flat_edge = index.bank_height_offset(-20.0, query_z);
    assert!(
        at_flat_edge.abs() < 1.0e-4,
        "fade to zero by 18 m: {at_flat_edge}"
    );
}

#[test]
fn a_hairpin_uses_the_near_end_not_the_far_one() {
    let mut samples = Vec::new();
    let steps = 24;
    for step in 0..=steps {
        let turns = step as f32 / steps as f32;
        let angle = turns * std::f32::consts::PI;
        let radius = 34.0;
        samples.push([angle.cos() * radius, turns * 16.0, angle.sin() * radius]);
    }
    let index = RoadIndex::build(&samples);
    let (distance, height) = index.nearest(34.0, 2.0, 50.0).unwrap();
    assert!(distance < 4.0, "{distance}");
    assert!(height < 3.0, "low end took the high end's height {height}");
    let (distance, height) = index.nearest(-34.0, 2.0, 50.0).unwrap();
    assert!(distance < 4.0, "{distance}");
    assert!(height > 13.0, "high end took the low end's height {height}");
}

#[test]
fn nearest_segment_deck_interpolates_height_lateral_and_bank_sin() {
    // Road heading along -Z (north), climbing +10% (y = 10.0 - 0.10 * z), banked left->right.
    let samples: Vec<[f32; 3]> = (0..=10)
        .map(|i| {
            let z = -(i as f32) * 2.0;
            [0.0, 10.0 - 0.10 * z, z]
        })
        .collect();
    let mut index = RoadIndex::build(&samples);
    // Without banks set, bank_sin is None while bed_y interpolates midway between z = -4 and z = -6.
    let (dist, bed_y, lat, bank_sin) = index.nearest_segment_deck(2.0, -5.0, 24.0).unwrap();
    assert!((dist - 2.0).abs() < 1.0e-4, "dist={dist}");
    assert!((bed_y - 10.5).abs() < 1.0e-4, "bed_y={bed_y}");
    assert!((lat - 2.0).abs() < 1.0e-4, "right=+2.0, got lat={lat}");
    assert!(bank_sin.is_none());

    let banks: Vec<f32> = (0..=10).map(|i| 0.01 * i as f32).collect();
    index.set_banks(&banks);
    let (_, _, lat_left, bank_left) = index.nearest_segment_deck(-2.4, -5.0, 24.0).unwrap();
    assert!(
        (lat_left - (-2.4)).abs() < 1.0e-4,
        "left=-2.4, got {lat_left}"
    );
    let expect_sin = 0.5 * (0.02_f32.sin() + 0.03_f32.sin());
    assert!(
        (bank_left.unwrap() - expect_sin).abs() < 1.0e-5,
        "bank_sin={:?} vs {expect_sin}",
        bank_left
    );
}
