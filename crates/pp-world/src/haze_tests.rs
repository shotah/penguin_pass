use super::*;

/// Radius large enough that `0.80 × radius` does not cap the table rows.
const OPEN_RADIUS_M: f32 = 10_000.0;

#[test]
fn closed_haze_matches_view_distance_table() {
    let (start_512, end_512) = closed_haze(512.0, OPEN_RADIUS_M);
    let (start_1024, end_1024) = closed_haze(1024.0, OPEN_RADIUS_M);
    let (start_2560, end_2560) = closed_haze(2560.0, OPEN_RADIUS_M);
    assert!((end_512 - 717.0).abs() < 1.0, "end 512 {end_512}");
    assert!((end_1024 - 1_434.0).abs() < 1.0, "end 1024 {end_1024}");
    assert!((end_2560 - 3_584.0).abs() < 1.0, "end 2560 {end_2560}");
    assert!((start_512 - 399.0).abs() < 1.0, "start 512 {start_512}");
    assert!((start_1024 - 799.0).abs() < 1.0, "start 1024 {start_1024}");
    assert!(
        (start_2560 - 1_997.0).abs() < 1.0,
        "start 2560 {start_2560}"
    );
}

#[test]
fn closed_haze_matches_live_formula() {
    let h = 800.0_f32;
    let radius = 2_000.0_f32;
    let (_, base_end) = crate::world_haze(radius);
    let end = (h * 1.40).min(base_end).max(420.0);
    let start = (end * 0.56).min(h * 0.78);
    assert_eq!(closed_haze(h, radius), (start, end));
}

#[test]
fn distant_range_exceeds_haze_end_across_d_and_r() {
    let distances = [512.0_f32, 768.0, 1024.0, 1536.0, 2048.0, 2560.0];
    let reaches = [0.0_f32, 512.0, 1200.0, 2000.0, 2560.0];
    let radii = [1_200.0_f32, 4_000.0, 10_000.0];
    for d in distances {
        for r in reaches {
            let h = d.max(r);
            let range = distant_range(h);
            for radius in radii {
                let (_, end) = closed_haze(h, radius);
                assert!(
                    range > end,
                    "range {range} must exceed haze_end {end} at D={d} R={r} radius={radius}"
                );
            }
        }
    }
}

#[test]
fn first_target_snaps_and_requests_writes() {
    let mut ease = HazeEase::new(OPEN_RADIUS_M);
    ease.set_target(512.0, 0.0);
    assert_eq!(ease.current_h(), 512.0);
    assert!(ease.should_write_uniforms());
    assert!(ease.should_update_range());
    ease.mark_uniforms_written();
    ease.mark_range_applied();
    assert!(!ease.should_write_uniforms());
    assert!(!ease.should_update_range());
}

#[test]
fn ease_moves_at_300_m_per_second_and_writes_every_8_m() {
    let mut ease = HazeEase::new(OPEN_RADIUS_M);
    ease.set_target(512.0, 0.0);
    ease.mark_uniforms_written();
    ease.mark_range_applied();
    ease.set_target(1024.0, 0.0);
    assert!(ease.should_update_range());
    ease.mark_range_applied();
    ease.step(0.02);
    assert!((ease.current_h() - 518.0).abs() < 0.01);
    assert!(!ease.should_write_uniforms());
    ease.step(0.02);
    assert!((ease.current_h() - 524.0).abs() < 0.01);
    assert!(ease.should_write_uniforms());
}

#[test]
fn snap_jumps_to_target_and_writes_if_changed() {
    let mut ease = HazeEase::new(OPEN_RADIUS_M);
    ease.set_target(512.0, 800.0);
    ease.mark_uniforms_written();
    ease.set_target(512.0, 0.0);
    ease.snap();
    assert_eq!(ease.current_h(), 512.0);
    assert!(ease.should_write_uniforms());
}

#[test]
fn range_holds_high_while_easing_down_then_shrinks() {
    let mut ease = HazeEase::new(OPEN_RADIUS_M);
    ease.set_target(1024.0, 0.0);
    ease.mark_range_applied();
    let high = distant_range(1024.0);
    ease.set_target(512.0, 0.0);
    assert!((ease.pending_range() - high).abs() < 0.01);
    ease.mark_range_applied();
    ease.step(10.0);
    assert_eq!(ease.current_h(), 512.0);
    assert!(ease.should_update_range());
    assert!((ease.pending_range() - distant_range(512.0)).abs() < 0.01);
}

#[test]
fn easing_down_changes_range_at_most_once() {
    let mut ease = HazeEase::new(OPEN_RADIUS_M);
    ease.set_target(1024.0, 0.0);
    ease.mark_range_applied();
    ease.set_target(512.0, 0.0);
    let mut changes = 0usize;
    if ease.should_update_range() {
        changes += 1;
        ease.mark_range_applied();
    }
    for _ in 0..40 {
        ease.step(0.02);
        if ease.should_update_range() {
            changes += 1;
            ease.mark_range_applied();
        }
    }
    ease.step(10.0);
    if ease.should_update_range() {
        changes += 1;
        ease.mark_range_applied();
    }
    assert!(
        changes <= 1,
        "easing down changed the range {changes} times"
    );
    assert!((ease.pending_range() - distant_range(512.0)).abs() < 0.01);
}
