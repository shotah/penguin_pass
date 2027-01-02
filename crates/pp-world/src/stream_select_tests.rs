use super::*;
use crate::planner::PlannerConfig;
use crate::shadows::ShadowBounds;
use crate::sightline::{
    SIGHTLINE_VIEW_STEP_M, SightlineBits, SightlineTable, SightlineTarget, SightlineViewpoint,
};

fn bounds_at(x: f32, z: f32) -> ShadowBounds {
    ShadowBounds::around(x, z, 1.0)
}

fn item(span: (f64, f64), x: f32, reach_m: f32, target: StreamTarget, priority: u8) -> StreamItem {
    StreamItem {
        span,
        bounds: bounds_at(x, 0.0),
        reach_m,
        target,
        priority,
        always: false,
    }
}

fn empty_table(lap_m: f32, closed: bool) -> SightlineTable {
    SightlineTable::new(lap_m, closed, SIGHTLINE_VIEW_STEP_M, Vec::new(), Vec::new())
}

fn table_seeing(lap_m: f32, target_count: usize, visible: &[usize]) -> SightlineTable {
    let mut bits = SightlineBits::new(target_count);
    for &i in visible {
        bits.set(i);
    }
    let targets = (0..target_count)
        .map(|cell| SightlineTarget::Road { cell })
        .collect();
    let viewpoints = vec![SightlineViewpoint {
        bits,
        reach_m: 2_000.0,
    }];
    SightlineTable::new(lap_m, true, SIGHTLINE_VIEW_STEP_M, targets, viewpoints)
}

fn cfg_512() -> PlannerConfig {
    PlannerConfig::from_view_distance_m(512)
}

#[test]
fn reach_for_size_clamps() {
    assert_eq!(reach_for_size(0.5), 300.0);
    assert_eq!(reach_for_size(2.0), 600.0);
    assert_eq!(reach_for_size(20.0), 2_560.0);
}

#[test]
fn keep_window_matches_historical_formula() {
    let cfg = PlannerConfig::default();
    let (lo, hi) = cfg.closed_path_keep_window(800.0);
    assert!((lo - 288.0).abs() < 0.5);
    assert!((hi - 2_592.0).abs() < 0.5);
}

#[test]
fn rule_keep_window_wants_overlapping_span() {
    let items = vec![item((100.0, 180.0), 5_000.0, 100.0, StreamTarget::None, 1)];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(
        120.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.0,
    );
    assert_eq!(sel.matched_rule(0), Some(StreamRule::KeepWindow));
    assert_eq!(sel.load_queue(), &[0]);
}

#[test]
fn rule_near_wants_item_inside_min_d_reach() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        200.0,
        512.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(
        0.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.0,
    );
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Near));
}

#[test]
fn rule_sightline_wants_visible_item_within_reach() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        900.0,
        STREAM_REACH_FULL_M,
        StreamTarget::Target(0),
        1,
    )];
    let table = table_seeing(5_000.0, 1, &[0]);
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(0.0, [0.0, 0.0], &cfg_512(), &table, 0.0);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Sightline));
}

#[test]
fn target_none_skips_sightline_rule() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        900.0,
        STREAM_REACH_FULL_M,
        StreamTarget::None,
        1,
    )];
    let table = table_seeing(5_000.0, 1, &[0]);
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(0.0, [0.0, 0.0], &cfg_512(), &table, 0.0);
    assert_eq!(sel.matched_rule(0), None);
    assert!(sel.load_queue().is_empty());
}

#[test]
fn loaded_item_keeps_unload_margin() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        560.0,
        512.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    let table = empty_table(5_000.0, true);
    let cfg = cfg_512();
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 0.0);
    assert_eq!(sel.matched_rule(0), None);
    sel.mark_loaded(0);
    sel.force();
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 0.0);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Near));
}

#[test]
fn unload_waits_two_seconds_even_when_standing_still() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        5_000.0,
        100.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    let table = empty_table(5_000.0, true);
    let cfg = cfg_512();
    sel.mark_loaded(0);
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 10.0);
    assert!(sel.unload_queue().is_empty());
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 11.9);
    assert!(sel.unload_queue().is_empty());
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 12.0);
    assert_eq!(sel.unload_queue(), &[0]);
}

#[test]
fn flush_skips_unload_delay() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        5_000.0,
        100.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.mark_loaded(0);
    sel.set_flush(true);
    sel.update(
        0.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.0,
    );
    assert_eq!(sel.unload_queue(), &[0]);
}

#[test]
fn load_order_near_keep_then_priority_then_distance() {
    let items = vec![
        item((3_000.0, 3_040.0), 50.0, 512.0, StreamTarget::None, 0),
        item((100.0, 140.0), 450.0, 100.0, StreamTarget::None, 0),
        item((100.0, 140.0), 80.0, 100.0, StreamTarget::None, 2),
        item((100.0, 140.0), 90.0, 100.0, StreamTarget::None, 1),
    ];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(
        120.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.0,
    );
    assert_eq!(sel.load_queue(), &[3, 2, 0, 1]);
}

#[test]
fn recompute_throttles_until_sixteen_meters() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        100.0,
        512.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    let table = empty_table(5_000.0, true);
    let cfg = cfg_512();
    sel.update(0.0, [0.0, 0.0], &cfg, &table, 0.0);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Near));
    sel.update(8.0, [5_000.0, 0.0], &cfg, &table, 0.1);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Near));
    sel.update(16.0, [5_000.0, 0.0], &cfg, &table, 0.2);
    assert_eq!(sel.matched_rule(0), None);
}

#[test]
fn wrapping_span_overlaps_keep_window_across_seam() {
    let items = vec![item((980.0, 20.0), 5_000.0, 100.0, StreamTarget::None, 1)];
    let mut sel = StreamSelector::new(items, 1_000.0, true);
    sel.update(
        0.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(1_000.0, true),
        0.0,
    );
    assert_eq!(sel.matched_rule(0), Some(StreamRule::KeepWindow));
}

#[test]
fn landmark_span_chooses_short_wrap() {
    assert_eq!(
        landmark_route_span(980.0, 20.0, 1_000.0, true),
        (980.0, 20.0)
    );
    assert_eq!(landmark_route_span(20.0, 80.0, 1_000.0, true), (20.0, 80.0));
    assert_eq!(
        landmark_route_span(80.0, 20.0, 1_000.0, false),
        (20.0, 80.0)
    );
}

#[test]
fn startup_query_uses_rule_one_only() {
    let mut pinned = item((3_000.0, 3_040.0), 50.0, 512.0, StreamTarget::None, 0);
    pinned.always = true;
    let items = vec![
        item((50.0, 80.0), 5_000.0, 100.0, StreamTarget::None, 1),
        item((2_000.0, 2_040.0), 10.0, 512.0, StreamTarget::None, 1),
        pinned,
    ];
    let wanted = startup_wanted(&items, 0.0, 5_000.0, true, &cfg_512());
    assert_eq!(wanted, vec![0, 2]);
}

#[test]
fn startup_and_update_wrap_closed_rider_distance() {
    let items = vec![item((50.0, 80.0), 5_000.0, 100.0, StreamTarget::None, 1)];
    let cfg = cfg_512();
    let wanted = startup_wanted(&items, 5_010.0, 5_000.0, true, &cfg);
    assert_eq!(wanted, vec![0]);
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(5_010.0, [0.0, 0.0], &cfg, &empty_table(5_000.0, true), 0.0);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::KeepWindow));
}

#[test]
fn abandon_never_queues_the_item_again() {
    let items = vec![item((100.0, 140.0), 0.0, 100.0, StreamTarget::None, 1)];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    sel.update(
        120.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.0,
    );
    assert_eq!(sel.load_queue(), &[0]);
    sel.abandon(0);
    assert!(!sel.is_loaded(0));
    assert!(sel.load_queue().is_empty());
    sel.force();
    sel.update(
        120.0,
        [0.0, 0.0],
        &cfg_512(),
        &empty_table(5_000.0, true),
        0.1,
    );
    assert!(sel.load_queue().is_empty());
}

#[test]
fn cfg_change_forces_recompute() {
    let items = vec![item(
        (3_000.0, 3_080.0),
        600.0,
        2_560.0,
        StreamTarget::None,
        1,
    )];
    let mut sel = StreamSelector::new(items, 5_000.0, true);
    let table = empty_table(5_000.0, true);
    sel.update(0.0, [0.0, 0.0], &cfg_512(), &table, 0.0);
    assert_eq!(sel.matched_rule(0), None);
    let wide = PlannerConfig::from_view_distance_m(1024);
    sel.update(0.0, [0.0, 0.0], &wide, &table, 0.1);
    assert_eq!(sel.matched_rule(0), Some(StreamRule::Near));
}
