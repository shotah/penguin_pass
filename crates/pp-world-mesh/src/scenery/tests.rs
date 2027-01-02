use std::str::FromStr;

use pp_course::Course;

use super::{CourseScatterRules, PAVED_STREET_SAMPLE_STEP_M, point_segment_distance};

#[test]
fn paved_street_scatter_rules_clear_corridor_along_centreline() {
    let json = r#"{
        "name": "Paved main street",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 200.0}],
        "grade": [{"type": "hold", "length_m": 200.0, "grade_pct": 0.0}],
        "zones": [{
            "id": "high_street",
            "start_m": 0.0,
            "end_m": 200.0,
            "furniture": "paved-street"
        }]
    }"#;
    let course = Course::from_str(json).expect("paved-street course");
    let rules = CourseScatterRules::from_course(&course);
    assert!(
        rules.has_paved_street_clearance(),
        "expected paved-street centreline samples"
    );

    assert!(
        !rules.test_keeps("tree", 100.0, 0.0),
        "on-centreline scatter should be cleared"
    );
    assert!(
        !rules.test_keeps("tree", 100.0, 25.0),
        "25 m lateral should still be inside the 30 m paved-street clear band"
    );
    assert!(
        rules.test_keeps("tree", 100.0, 35.0),
        "35 m lateral should be outside the paved-street clear band on a straight"
    );

    let mid_z = PAVED_STREET_SAMPLE_STEP_M as f32 * 0.5;
    assert!(
        !rules.test_keeps("bush", 100.0, mid_z + 20.0),
        "dense polyline sampling should keep the lateral edge even between samples"
    );
}

#[test]
fn paved_street_scatter_clearance_matches_forward_and_reversed() {
    let json = r#"{
        "name": "Town strip",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 300.0}],
        "grade": [{"type": "hold", "length_m": 300.0, "grade_pct": 0.0}],
        "zones": [
            {
                "id": "approach",
                "start_m": 0.0,
                "end_m": 80.0,
                "furniture": "none"
            },
            {
                "id": "main_street",
                "start_m": 80.0,
                "end_m": 220.0,
                "furniture": "paved-street"
            },
            {
                "id": "departure",
                "start_m": 220.0,
                "end_m": 300.0,
                "furniture": "none"
            }
        ]
    }"#;
    let forward = Course::from_str(json).expect("forward course");
    let reversed = forward.reversed();
    let travel_m = 150.0;
    let pos = forward.position_at(travel_m);
    let wx = pos[0];
    let wz = pos[2] + 25.0;

    let forward_rules = CourseScatterRules::from_course(&forward);
    let reversed_rules = CourseScatterRules::from_course(&reversed);

    assert!(
        !forward_rules.test_keeps("tree", wx, wz),
        "forward ride should clear scatter beside the paved-street zone"
    );
    assert!(
        !reversed_rules.test_keeps("tree", wx, wz),
        "reversed ride should clear the same world point when travel hits paved-street"
    );
}

#[test]
fn paved_street_scatter_rules_leave_other_zones_unchanged() {
    let json = r#"{
        "name": "Open field",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 120.0}],
        "grade": [{"type": "hold", "length_m": 120.0, "grade_pct": 0.0}],
        "zones": [{
            "id": "meadow",
            "start_m": 0.0,
            "end_m": 120.0,
            "furniture": "none"
        }]
    }"#;
    let course = Course::from_str(json).expect("open zone");
    let rules = CourseScatterRules::from_course(&course);
    assert!(!rules.has_paved_street_clearance());
    assert!(rules.test_keeps("tree", 60.0, 12.0));
}

#[test]
fn point_segment_distance_handles_degenerate_segment() {
    let dist = point_segment_distance(3.0, 4.0, 0.0, 0.0, 0.0, 0.0);
    assert!((dist - 5.0).abs() < 1.0e-4);
}
