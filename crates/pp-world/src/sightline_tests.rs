use super::*;

fn flat_grid(height: f32, extent_m: f32) -> SightlineGrid {
    let cell = SIGHTLINE_GRID_M;
    let n = (extent_m / cell).ceil() as usize + 1;
    SightlineGrid::new([0.0, 0.0], cell, n, n, vec![height; n * n])
}

fn raise_band(grid: &mut SightlineGrid, x_lo: f32, x_hi: f32, height: f32) {
    for z in 0..grid.depth {
        for x in 0..grid.width {
            let wx = grid.origin[0] + x as f32 * grid.cell_m;
            if wx >= x_lo && wx <= x_hi {
                let i = z * grid.width + x;
                grid.heights[i] = height;
            }
        }
    }
}

fn bits_from(len: usize, set: &[usize]) -> SightlineBits {
    let mut bits = SightlineBits::new(len);
    for &i in set {
        bits.set(i);
    }
    bits
}

fn road_targets(cells: usize) -> Vec<SightlineTarget> {
    (0..cells)
        .map(|cell| SightlineTarget::Road { cell })
        .collect()
}

fn viewpoint(len: usize, set: &[usize], reach_m: f32) -> SightlineViewpoint {
    SightlineViewpoint {
        bits: bits_from(len, set),
        reach_m,
    }
}

#[test]
fn flat_ground_is_visible() {
    let grid = flat_grid(0.0, 512.0);
    assert!(grid.ray_clear(
        [0.0, SIGHTLINE_EYE_M, 8.0],
        [400.0, SIGHTLINE_ROAD_TARGET_M, 8.0]
    ));
    assert!((grid.height_at(32.0, 32.0) - 0.0).abs() < 1e-5);
}

#[test]
fn ridge_blocks_the_ray() {
    let mut grid = flat_grid(0.0, 512.0);
    raise_band(&mut grid, 180.0, 220.0, 40.0);
    assert!(!grid.ray_clear(
        [0.0, SIGHTLINE_EYE_M, 8.0],
        [400.0, SIGHTLINE_ROAD_TARGET_M, 8.0]
    ));
}

#[test]
fn ray_beyond_limit_is_blocked() {
    let grid = flat_grid(0.0, SIGHTLINE_LIMIT_M + 64.0);
    assert!(grid.ray_clear(
        [0.0, SIGHTLINE_EYE_M, 8.0],
        [SIGHTLINE_LIMIT_M, SIGHTLINE_ROAD_TARGET_M, 8.0]
    ));
    assert!(!grid.ray_clear(
        [0.0, SIGHTLINE_EYE_M, 8.0],
        [SIGHTLINE_LIMIT_M + 1.0, SIGHTLINE_ROAD_TARGET_M, 8.0]
    ));
}

#[test]
fn ray_ignores_first_and_last_margins() {
    let from = [0.0, SIGHTLINE_EYE_M, 8.0];
    let to = [200.0, SIGHTLINE_ROAD_TARGET_M, 8.0];

    let mut near = flat_grid(0.0, 256.0);
    raise_band(&mut near, 0.0, 16.0, 40.0);
    assert!(near.ray_clear(from, to));

    let mut far = flat_grid(0.0, 256.0);
    raise_band(&mut far, 184.0, 200.0, 40.0);
    assert!(far.ray_clear(from, to));

    let mut mid = flat_grid(0.0, 256.0);
    raise_band(&mut mid, 96.0, 112.0, 40.0);
    assert!(!mid.ray_clear(from, to));
}

#[test]
fn fill_road_gaps_fills_single_hidden_cell() {
    let mut bits = bits_from(5, &[0, 2, 4]);
    fill_road_gaps(&mut bits, 5, false);
    assert!(bits.get(1));
    assert!(bits.get(3));
    assert!(bits.get(0) && bits.get(2) && bits.get(4));
}

#[test]
fn fill_road_gaps_does_not_cascade_or_open_ends() {
    let mut bits = bits_from(4, &[0, 3]);
    fill_road_gaps(&mut bits, 4, false);
    assert!(!bits.get(1));
    assert!(!bits.get(2));

    let mut ends = bits_from(3, &[1]);
    fill_road_gaps(&mut ends, 3, false);
    assert!(!ends.get(0));
    assert!(!ends.get(2));
}

#[test]
fn fill_road_gaps_wraps_when_closed() {
    // Cell 0 is hidden between visible cells 4 and 1 across the seam.
    let mut bits = bits_from(5, &[1, 4]);
    fill_road_gaps(&mut bits, 5, true);
    assert!(bits.get(0));
    assert!(!bits.get(2));
    assert!(!bits.get(3));
    assert!(bits.get(1) && bits.get(4));
}

#[test]
fn visible_unions_the_window() {
    let targets = road_targets(8);
    let viewpoints = vec![
        viewpoint(8, &[0], 100.0),
        viewpoint(8, &[1], 200.0),
        viewpoint(8, &[2], 300.0),
        viewpoint(8, &[3], 400.0),
        viewpoint(8, &[4], 500.0),
        viewpoint(8, &[5], 50.0),
    ];
    let table = SightlineTable::new(768.0, false, SIGHTLINE_VIEW_STEP_M, targets, viewpoints);
    // Rider at 256 m: window [128, 512] → viewpoints 1..=4.
    let view = table.visible(256.0);
    assert!(!view.contains(0));
    assert!(view.contains(1));
    assert!(view.contains(2));
    assert!(view.contains(3));
    assert!(view.contains(4));
    assert!(!view.contains(5));
}

#[test]
fn visible_wraps_on_a_closed_loop() {
    let targets = road_targets(8);
    let viewpoints = vec![
        viewpoint(8, &[0], 10.0),
        viewpoint(8, &[1], 20.0),
        viewpoint(8, &[2], 30.0),
        viewpoint(8, &[3], 40.0),
        viewpoint(8, &[4], 50.0),
        viewpoint(8, &[5], 60.0),
        viewpoint(8, &[6], 70.0),
        viewpoint(8, &[7], 80.0),
    ];
    // 8 viewpoints × 128 m = 1024 m lap.
    let table = SightlineTable::new(1024.0, true, SIGHTLINE_VIEW_STEP_M, targets, viewpoints);
    // Rider at 0: behind 128 m is viewpoint 7; ahead 256 m is viewpoints 1 and 2.
    let view = table.visible(0.0);
    assert!(view.contains(0));
    assert!(view.contains(1));
    assert!(view.contains(2));
    assert!(!view.contains(3));
    assert!(!view.contains(6));
    assert!(view.contains(7));
}

#[test]
fn visible_reach_is_the_max() {
    let targets = road_targets(4);
    let viewpoints = vec![
        viewpoint(4, &[0], 100.0),
        viewpoint(4, &[1], 900.0),
        viewpoint(4, &[2], 400.0),
        viewpoint(4, &[3], 50.0),
    ];
    let table = SightlineTable::new(512.0, false, SIGHTLINE_VIEW_STEP_M, targets, viewpoints);
    let view = table.visible(128.0);
    assert_eq!(view.reach_m(), 900.0);
}

#[test]
fn empty_table_answers_safely() {
    let table = SightlineTable::default();
    let view = table.visible(0.0);
    assert!(!view.contains(0));
    assert_eq!(view.reach_m(), 0.0);
    assert!(!view.any_in_span(&table, 0.0, 64.0));
    assert_eq!(table.road_target(0.0), None);
    assert_eq!(table.target_of(SightlineTarget::Arch), None);
    assert_eq!(table.road_targets_in_span(0.0, 128.0).count(), 0);

    let grid = SightlineGrid::default();
    assert_eq!(grid.height_at(10.0, 10.0), 0.0);
}

#[test]
fn span_lookup_across_the_lap_seam() {
    let mut targets = road_targets(8);
    targets.push(SightlineTarget::Landmark(0));
    targets.push(SightlineTarget::Arch);
    let viewpoints = vec![viewpoint(10, &[0, 7, 8], 1200.0); 8];
    let table = SightlineTable::new(512.0, true, SIGHTLINE_VIEW_STEP_M, targets, viewpoints);

    let wrapped: Vec<usize> = table.road_targets_in_span(480.0, 32.0).collect();
    assert_eq!(wrapped, vec![7, 0]);

    let view = table.visible(0.0);
    assert!(view.any_in_span(&table, 480.0, 32.0));
    assert!(!view.any_in_span(&table, 128.0, 192.0));

    assert_eq!(table.road_target(500.0), Some(7));
    assert_eq!(table.road_target(10.0), Some(0));
    assert_eq!(table.target_of(SightlineTarget::Landmark(0)), Some(8));
    assert_eq!(table.target_of(SightlineTarget::Arch), Some(9));
    assert_eq!(table.target_of(SightlineTarget::Road { cell: 3 }), Some(3));
}

#[test]
fn bits_get_set_union_and_iter() {
    let mut a = SightlineBits::new(70);
    a.set(1);
    a.set(69);
    let mut b = SightlineBits::new(70);
    b.set(2);
    a.union(&b);
    assert!(a.get(1) && a.get(2) && a.get(69));
    assert!(!a.get(0));
    let set: Vec<usize> = a.iter().collect();
    assert_eq!(set, vec![1, 2, 69]);
}

#[test]
fn height_at_clamps_and_interpolates() {
    let grid = SightlineGrid::new([0.0, 0.0], 16.0, 2, 2, vec![0.0, 10.0, 20.0, 30.0]);
    assert!((grid.height_at(0.0, 0.0) - 0.0).abs() < 1e-5);
    assert!((grid.height_at(16.0, 0.0) - 10.0).abs() < 1e-5);
    assert!((grid.height_at(8.0, 0.0) - 5.0).abs() < 1e-5);
    assert!((grid.height_at(-40.0, -40.0) - 0.0).abs() < 1e-5);
    assert!((grid.height_at(80.0, 80.0) - 30.0).abs() < 1e-5);
}

#[test]
fn visible_includes_nearest_when_window_misses() {
    let targets = road_targets(2);
    let viewpoints = vec![viewpoint(2, &[1], 640.0)];
    let table = SightlineTable::new(128.0, false, 1_000.0, targets, viewpoints);
    let view = table.visible(500.0);
    assert!(view.contains(1));
    assert_eq!(view.reach_m(), 640.0);
}
