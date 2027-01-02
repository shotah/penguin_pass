use std::f64::consts::{FRAC_PI_2, PI, TAU};
use std::str::FromStr;

use serde_json::{Value, json};

use super::*;

fn sample_arc_end(x: f64, z: f64, heading: f64, radius: f64, angle: f64) -> (f64, f64, f64) {
    let dir = if angle >= 0.0 { 1.0 } else { -1.0 };
    let normal = heading + dir * FRAC_PI_2;
    let cx = x + radius * normal.cos();
    let cz = z + radius * normal.sin();
    let a = heading - dir * FRAC_PI_2 + angle;
    (
        cx + radius * a.cos(),
        cz + radius * a.sin(),
        heading + angle,
    )
}

#[derive(Clone, Copy)]
enum TestStep {
    Line(f64),
    Arc(f64, f64), // radius_m, angle_deg
    ClosureA,
    ClosureB,
}

fn build_closed_course(
    name: &str,
    theme: &str,
    steps: &[TestStep],
    wave_amp_pct: f64,
    wave_cycles: u32,
    flat_start_m: f64,
) -> Course {
    let trace = |la: f64, lb: f64| -> (Vec<Value>, f64, f64, f64, f64, f64, f64) {
        let mut x: f64 = 0.0;
        let mut z: f64 = 0.0;
        let mut h: f64 = 0.0;
        let mut s: f64 = 0.0;
        let mut ha: f64 = 0.0;
        let mut hb: f64 = 0.0;
        let mut segs = Vec::new();
        for &step in steps {
            match step {
                TestStep::Line(len) => {
                    segs.push(json!({"type": "line", "length_m": len}));
                    x += len * h.cos();
                    z += len * h.sin();
                    s += len;
                }
                TestStep::ClosureA => {
                    ha = h;
                    segs.push(json!({"type": "line", "length_m": la}));
                    x += la * h.cos();
                    z += la * h.sin();
                    s += la;
                }
                TestStep::ClosureB => {
                    hb = h;
                    segs.push(json!({"type": "line", "length_m": lb}));
                    x += lb * h.cos();
                    z += lb * h.sin();
                    s += lb;
                }
                TestStep::Arc(radius, deg) => {
                    let angle = deg.to_radians();
                    segs.push(json!({"type": "arc", "radius_m": radius, "angle_rad": angle}));
                    let (nx, nz, nh) = sample_arc_end(x, z, h, radius, angle);
                    x = nx;
                    z = nz;
                    h = nh;
                    s += radius * angle.abs();
                }
            }
        }
        (segs, s, x, z, h, ha, hb)
    };

    let (_, _, ex, ez, eh, ha, hb) = trace(0.0, 0.0);
    assert!(angle_diff(eh, 0.0).abs() < 1e-6, "heading err {eh}");
    let det = ha.cos() * hb.sin() - ha.sin() * hb.cos();
    assert!(det.abs() > 0.2, "ill-conditioned det {det}");
    let la = (-ex * hb.sin() + ez * hb.cos()) / det;
    let lb = (ha.cos() * (-ez) - ha.sin() * (-ex)) / det;
    assert!(la > 20.0 && lb > 20.0, "closure lengths la={la}, lb={lb}");

    let (segs, total_h, fx, fz, _, _, _) = trace(la, lb);
    assert!(fx.hypot(fz) < 1e-5, "gap {}", fx.hypot(fz));

    let grade = if wave_amp_pct.abs() < 1e-6 {
        vec![json!({"type": "hold", "length_m": total_h, "grade_pct": 0.0})]
    } else {
        let flat = flat_start_m.min(total_h * 0.25);
        vec![
            json!({"type": "hold", "length_m": flat, "grade_pct": 0.0}),
            json!({
                "type": "wave",
                "length_m": total_h - flat,
                "amplitude_pct": wave_amp_pct,
                "cycles": wave_cycles,
            }),
        ]
    };

    let doc = json!({
        "name": name,
        "theme": theme,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": segs,
        "grade": grade,
    });
    Course::from_str(&doc.to_string()).expect("synthetic course parses")
}

#[test]
fn single_sign_convex_polygon_triggers_turn_balance_error() {
    let r = 100.0;
    let arc_len = r * FRAC_PI_2;
    let total = 2.0 * (600.0 + 400.0) + 4.0 * arc_len;
    let doc = json!({
        "name": "Convex Box",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 600.0},
            {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
            {"type": "line", "length_m": 400.0},
            {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
            {"type": "line", "length_m": 600.0},
            {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2},
            {"type": "line", "length_m": 400.0},
            {"type": "arc", "radius_m": r, "angle_rad": FRAC_PI_2}
        ],
        "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&doc.to_string()).expect("convex box");
    let report = lint_course(&course);
    assert!(!report.is_ok());
    assert_eq!(report.metrics.minority_turn_fraction, 0.0);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "turn-balance" && f.severity == Severity::Error),
        "expected turn-balance error, got {:?}",
        report.findings
    );
}

#[test]
fn parallel_comb_ladder_triggers_anti_comb_error() {
    // 4 alternating 180-deg R=60 m hairpins separated by 300 m parallel straights,
    // closed cleanly on the left side.
    let r_hp = 60.0;
    let segs = vec![
        json!({"type": "line", "length_m": 300.0}),
        json!({"type": "arc", "radius_m": r_hp, "angle_rad": PI}),
        json!({"type": "line", "length_m": 300.0}),
        json!({"type": "arc", "radius_m": r_hp, "angle_rad": -PI}),
        json!({"type": "line", "length_m": 300.0}),
        json!({"type": "arc", "radius_m": r_hp, "angle_rad": PI}),
        json!({"type": "line", "length_m": 300.0}),
        json!({"type": "arc", "radius_m": r_hp, "angle_rad": -PI}),
        json!({"type": "arc", "radius_m": 120.0, "angle_rad": FRAC_PI_2}),
        json!({"type": "arc", "radius_m": 120.0, "angle_rad": FRAC_PI_2}),
        json!({"type": "line", "length_m": 200.0}),
        json!({"type": "arc", "radius_m": 360.0, "angle_rad": PI}),
        json!({"type": "line", "length_m": 200.0}),
    ];
    let total_h = 4.0 * 300.0 + 4.0 * r_hp * PI + 2.0 * 120.0 * FRAC_PI_2 + 400.0 + 360.0 * PI;
    let doc = json!({
        "name": "Switchback Comb",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": segs,
        "grade": [{"type": "hold", "length_m": total_h, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&doc.to_string()).expect("comb loop");
    let report = lint_course(&course);
    assert!(!report.is_ok());
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "anti-comb" && f.severity == Severity::Error),
        "expected anti-comb error, got {:?}",
        report.findings
    );
}

#[test]
fn steep_descent_into_tight_corner_triggers_grade_curvature_error() {
    let arc_len = 40.0 * FRAC_PI_2;
    let doc = json!({
        "name": "Blind Plunge",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 300.0},
            {"type": "arc", "radius_m": 40.0, "angle_rad": FRAC_PI_2},
            {"type": "line", "length_m": 200.0}
        ],
        "grade": [
            {"type": "hold", "length_m": 300.0, "grade_pct": -8.5},
            {"type": "hold", "length_m": arc_len, "grade_pct": -8.5},
            {"type": "hold", "length_m": 200.0, "grade_pct": -2.0}
        ]
    });
    let course = Course::from_str(&doc.to_string()).expect("blind plunge");
    let report = lint_course(&course);
    assert!(!report.is_ok());
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "grade-curvature" && f.severity == Severity::Error),
        "expected grade-curvature error, got {:?}",
        report.findings
    );
}

#[test]
fn compound_eased_organic_loop_passes_cleanly() {
    // Total turn sum = +360 deg:
    //   +45 - 60 + 35 + (25 + 80 + 25) - 55 + 90 + 75 - 40 + 140 = +360 deg
    //   Left = 45 + 35 + 130 + 90 + 75 + 140 = 515 deg; Right = 60 + 55 + 40 = 155 deg
    //   Minority = 155 / 670 = 23.1% (>= 22%)
    //   Tight R=80 m corner is flanked by R=200 m easement arcs on both entry and exit!
    //   Heading at ClosureA: 0 + 45 - 60 + 35 + 130 - 55 = +95 deg (nearly North)
    //   Heading at ClosureB: 95 + 90 = +185 deg (nearly West, orthogonal to ClosureA!)
    let steps = [
        TestStep::Line(240.0),
        TestStep::Arc(220.0, 45.0),
        TestStep::Line(180.0),
        TestStep::Arc(190.0, -60.0),
        TestStep::Line(360.0),
        TestStep::Arc(240.0, 35.0),
        TestStep::Line(140.0),
        // Compound-eased tight corner: 200 m -> 80 m -> 200 m (same sign)
        TestStep::Arc(200.0, 25.0),
        TestStep::Arc(80.0, 80.0),
        TestStep::Arc(200.0, 25.0),
        TestStep::Line(280.0),
        TestStep::Arc(210.0, -55.0),
        TestStep::ClosureA,
        TestStep::Arc(240.0, 90.0),
        TestStep::ClosureB,
        TestStep::Arc(230.0, 75.0),
        TestStep::Line(210.0),
        TestStep::Arc(260.0, -40.0),
        TestStep::Line(420.0),
        TestStep::Arc(220.0, 140.0),
        TestStep::Line(160.0),
    ];
    let course = build_closed_course("Organic Loop", "alpine", &steps, 3.0, 12, 220.0);
    let report = lint_course(&course);
    assert!(
        report.is_ok(),
        "expected zero errors, got:\n{}",
        report.format_summary()
    );
    assert!(
        !report.findings.iter().any(|f| f.rule == "corner-easement"),
        "expected zero corner-easement warnings, got {:?}",
        report.findings
    );
    assert!(report.metrics.min_radius_m <= 80.1);
    assert!(report.metrics.minority_turn_fraction >= 0.22);
}

#[test]
fn shipped_theme_straight_caps_match_theme_pack() {
    assert_eq!(biome_max_straight_m("alpine"), 950.0);
    assert_eq!(biome_max_straight_m("desert"), 2_500.0);
    assert_eq!(biome_max_straight_m("farmland"), 2_500.0);
    assert_eq!(biome_max_straight_m("jungle"), 1_500.0);
    assert_eq!(biome_max_straight_m("missing_biome"), 1_500.0);
    assert_eq!(MISSING_THEME_MAX_STRAIGHT_M, 1_500.0);
}

#[test]
fn built_in_courses_lint_and_report_expected_metrics() {
    let pass = lint_course(&Course::penguin_pass());
    assert_eq!(pass.course_name, "Penguin Pass");
    assert!((pass.metrics.length_m - 16_500.0).abs() < 20.0);
    assert!(pass.metrics.total_ascent_m > 300.0);
    assert!(pass.metrics.sim_lap_time_s > 3_000.0);
    assert!(pass.metrics.minority_turn_fraction > 0.30);
    assert!(pass.metrics.max_straight_m <= 400.0);
    assert!((pass.metrics.min_radius_m - 68.0).abs() < 0.5);
    assert!(pass.metrics.min_clearance_m > 120.0);
    assert!(pass.is_ok(), "{}", pass.format_summary());
    assert_eq!(pass.warning_count(), 0, "{}", pass.format_summary());
    assert_eq!(pass.metrics.crossings_count, 4);
    assert!(!pass.format_summary().is_empty());
    assert!(serde_json::to_string(&pass).is_ok());

    let lonely = lint_course(&Course::lonely_road());
    assert_eq!(lonely.course_name, "Lonely Road");
    assert!(lonely.is_ok(), "{}", lonely.format_summary());
    assert_eq!(lonely.warning_count(), 0, "{}", lonely.format_summary());
    assert!((lonely.metrics.length_m - 18_000.0).abs() < 120.0);
    assert!(lonely.metrics.minority_turn_fraction >= 0.25);
    assert!(lonely.metrics.max_straight_m <= 1_800.0);
    assert_eq!(lonely.metrics.crossings_count, 0);
    assert!(lonely.metrics.sim_lap_time_s > 1_500.0);
    assert!(!lonely.format_summary().is_empty());
    assert!(serde_json::to_string(&lonely).is_ok());
}

#[test]
fn crossing_on_steep_or_curved_deck_triggers_error() {
    let r = 80.0;
    let len = r * TAU;
    let doc = json!({
        "name": "Bad Bridge",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
        "grade": [{"type": "hold", "length_m": len, "grade_pct": 0.0}],
        "crossings": [{
            "start_m": 20.0,
            "length_m": 30.0,
            "drop_m": 4.0,
            "surface": "wooden-boards"
        }]
    });
    let course = Course::from_str(&doc.to_string()).expect("bad bridge");
    let report = lint_course(&course);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "crossing-deck" && f.severity == Severity::Error),
        "expected crossing-deck error, got {:?}",
        report.findings
    );
}

#[test]
fn steep_start_line_triggers_start_flat_error() {
    let r = 80.0;
    let len = r * TAU;
    let doc = json!({
        "name": "Sloped Start",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
        "grade": [{
            "type": "wave",
            "length_m": len,
            "amplitude_pct": 6.0,
            "cycles": 1
        }]
    });
    let course = Course::from_str(&doc.to_string()).expect("sloped start");
    let report = lint_course(&course);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "start-flat" && f.severity == Severity::Error),
        "expected start-flat error, got {:?}",
        report.findings
    );
}

#[test]
fn knife_edge_summit_triggers_climb_crest_payoff_warning() {
    let doc = json!({
        "name": "Knife Edge",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 3_636.0}],
        "grade": [
            {"type": "hold", "length_m": 1_800.0, "grade_pct": 8.0},
            {"type": "smooth", "length_m": 36.0, "to_grade_pct": -8.0},
            {"type": "hold", "length_m": 1_800.0, "grade_pct": -8.0}
        ]
    });
    let course = Course::from_str(&doc.to_string()).expect("knife edge");
    let report = lint_course(&course);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "climb-crest-payoff" && f.severity == Severity::Warning),
        "expected climb-crest-payoff warning, got {:?}",
        report.findings
    );
}

fn figure_eight_crossing_json(peak_grade_pct: f64, rock_tunnel: bool) -> Value {
    let r = 80.0_f64;
    let arc_len = 1.5 * PI * r;
    let half_lap = 2.0 * r + arc_len;
    // Symmetric smooth ramp up over the first half-lap to peak elevation at the
    // upper crossing (`s = half_lap`), then mirrored descent back to 0 m.
    let ramp = 40.0_f64;
    let climb_hold = half_lap - 2.0 * ramp;
    let mut doc = json!({
        "name": "Figure Eight Test",
        "start": {"x": -r, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 2.0 * r},
            {"type": "arc", "radius_m": r, "angle_rad": 1.5 * PI},
            {"type": "line", "length_m": 2.0 * r},
            {"type": "arc", "radius_m": r, "angle_rad": -1.5 * PI}
        ],
        "grade": [
            {"type": "hold", "length_m": r, "grade_pct": 0.0},
            {"type": "smooth", "length_m": ramp, "to_grade_pct": peak_grade_pct},
            {"type": "hold", "length_m": climb_hold - r, "grade_pct": peak_grade_pct},
            {"type": "smooth", "length_m": ramp, "to_grade_pct": 0.0},
            {"type": "hold", "length_m": r, "grade_pct": 0.0},
            {"type": "smooth", "length_m": ramp, "to_grade_pct": -peak_grade_pct},
            {"type": "hold", "length_m": climb_hold - r, "grade_pct": -peak_grade_pct},
            {"type": "smooth", "length_m": ramp, "to_grade_pct": 0.0}
        ]
    });
    if rock_tunnel {
        doc.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            json!([{
                "kind": "rock-tunnel",
                "start_m": r - 35.0,
                "length_m": 70.0
            }]),
        );
    }
    doc
}

#[test]
fn grade_separated_rock_tunnel_crossing_passes_visual_stacking() {
    let doc = figure_eight_crossing_json(3.5, true);
    let course = Course::from_str(&doc.to_string()).expect("figure-eight rock tunnel");
    let report = lint_course(&course);
    assert!(
        !report
            .findings
            .iter()
            .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
        "expected no visual-stacking error for grade-separated rock tunnel, got {:?}",
        report.findings
    );
}

#[test]
fn flat_pinch_without_rock_tunnel_still_triggers_visual_stacking_error() {
    let doc = figure_eight_crossing_json(0.5, false);
    let course = Course::from_str(&doc.to_string()).expect("flat figure-eight");
    let report = lint_course(&course);
    assert!(report.metrics.min_clearance_m < 25.0);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
        "expected visual-stacking error without grade-separated tunnel, got {:?}",
        report.findings
    );
}

#[test]
fn narrow_hairpin_pinch_triggers_visual_stacking_error() {
    // Two parallel legs 16 m apart (R = 8 m U-turn) violate the 25 m clearance floor.
    let r = 8.0;
    let total = 2.0 * 400.0 + 2.0 * r * PI;
    let doc = json!({
        "name": "Pinched Paperclip",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [
            {"type": "line", "length_m": 400.0},
            {"type": "arc", "radius_m": r, "angle_rad": PI},
            {"type": "line", "length_m": 400.0},
            {"type": "arc", "radius_m": r, "angle_rad": PI}
        ],
        "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
    });
    let course = Course::from_str(&doc.to_string()).expect("pinched");
    let report = lint_course(&course);
    assert!(report.metrics.min_clearance_m < 25.0);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "visual-stacking" && f.severity == Severity::Error),
        "expected visual-stacking error, got {:?}",
        report.findings
    );
}

#[test]
fn authored_zones_and_landmarks_register_as_pacing_beats() {
    let base_doc = json!({
        "name": "Flat Straight",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 2_400.0}],
        "grade": [{"type": "hold", "length_m": 2_400.0, "grade_pct": 0.0}]
    });
    let plain = Course::from_str(&base_doc.to_string()).expect("plain straight");
    let plain_report = lint_course(&plain);
    assert!(
        plain_report.metrics.max_dead_stretch_s > 180.0,
        "expected long dead stretch without beats, got {:.1} s",
        plain_report.metrics.max_dead_stretch_s
    );

    let mut with_beats = base_doc.clone();
    with_beats.as_object_mut().unwrap().insert(
        "zones".to_owned(),
        json!([
            {"id": "village", "start_m": 0.0, "end_m": 600.0},
            {"id": "forest", "start_m": 600.0, "end_m": 1_200.0}
        ]),
    );
    with_beats.as_object_mut().unwrap().insert(
        "landmarks".to_owned(),
        json!([
            {"id": "hut", "distance_m": 1_800.0}
        ]),
    );
    let beat_course = Course::from_str(&with_beats.to_string()).expect("beats course");
    let beat_report = lint_course(&beat_course);
    assert!(
        beat_report.metrics.max_dead_stretch_s < 90.0,
        "expected zone & landmark beats to drop dead stretch below 90 s, got {:.1} s",
        beat_report.metrics.max_dead_stretch_s
    );
    assert!(
        !beat_report
            .findings
            .iter()
            .any(|f| f.rule == "ride-time-pacing"),
        "unexpected ride-time-pacing finding: {:?}",
        beat_report.findings
    );
}

#[test]
fn summit_landmark_satisfies_climb_crest_payoff() {
    let doc = json!({
        "name": "Summit Hut",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 3_636.0}],
        "grade": [
            {"type": "hold", "length_m": 1_800.0, "grade_pct": 8.0},
            {"type": "smooth", "length_m": 36.0, "to_grade_pct": -8.0},
            {"type": "hold", "length_m": 1_800.0, "grade_pct": -8.0}
        ],
        "landmarks": [
            {"id": "hut", "distance_m": 1_820.0}
        ]
    });
    let course = Course::from_str(&doc.to_string()).expect("summit hut");
    let report = lint_course(&course);
    assert!(
        !report
            .findings
            .iter()
            .any(|f| f.rule == "climb-crest-payoff"),
        "summit landmark should satisfy climb-crest-payoff, got {:?}",
        report.findings
    );
}

#[test]
fn authored_galleries_register_as_pacing_beats() {
    let base_doc = json!({
        "name": "Gallery Straight",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 2_400.0}],
        "grade": [{"type": "hold", "length_m": 2_400.0, "grade_pct": 0.0}]
    });
    let plain = Course::from_str(&base_doc.to_string()).expect("plain straight");
    let plain_report = lint_course(&plain);
    assert!(plain_report.metrics.max_dead_stretch_s > 180.0);

    let mut with_galleries = base_doc.clone();
    with_galleries.as_object_mut().unwrap().insert(
        "galleries".to_owned(),
        json!([
            {"start_m": 600.0, "length_m": 60.0, "kind": "avalanche-gallery", "open_side": "right"},
            {"start_m": 1_260.0, "length_m": 80.0, "kind": "rock-tunnel"},
            {"start_m": 1_850.0, "length_m": 50.0, "kind": "avalanche-gallery", "open_side": "left"}
        ]),
    );
    let gallery_course = Course::from_str(&with_galleries.to_string()).expect("gallery straight");
    let report = lint_course(&gallery_course);
    assert!(
        report.metrics.max_dead_stretch_s < 90.0,
        "expected gallery entrance/exit beats to drop dead stretch below 90 s, got {:.1} s",
        report.metrics.max_dead_stretch_s
    );
    assert!(
        !report.findings.iter().any(|f| f.rule == "ride-time-pacing"),
        "unexpected ride-time-pacing finding: {:?}",
        report.findings
    );
}

#[test]
fn unknown_pinned_landmark_id_warns() {
    let r = 80.0;
    let len = r * TAU;
    let doc = json!({
        "name": "Bad Landmark",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
        "grade": [{"type": "hold", "length_m": len, "grade_pct": 0.0}],
        "landmarks": [{
            "id": "unknown_placeholder_id",
            "distance_m": 120.0,
            "side": "right",
            "road_m": 12.0,
            "footprint_m": 10.0,
            "parallel_to_road": false
        }]
    });
    let course = Course::from_str(&doc.to_string()).expect("bad landmark");
    let report = lint_course(&course);
    let finding = report
        .findings
        .iter()
        .find(|f| f.rule == "landmark-id")
        .expect("expected landmark-id finding");
    assert_eq!(finding.severity, Severity::Warning);
    assert!(finding.message.contains("unknown_placeholder_id"));
}

#[test]
fn known_pinned_landmark_composer_and_kit_ids_pass_landmark_id() {
    assert!(is_known_pinned_landmark_id("village"));
    assert!(is_known_pinned_landmark_id("hut"));
    assert!(is_known_pinned_landmark_id("winery"));
    assert!(!is_known_pinned_landmark_id("unknown_placeholder_id"));
}

#[test]
fn furniture_run_flags_overlong_contiguous_wall_and_fence_corridors() {
    let doc = serde_json::json!({
        "name": "Long Wall Test",
        "closed": false,
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 1500.0}],
        "grade": [{"type": "hold", "length_m": 1500.0, "grade_pct": 0.0}],
        "zones": [
            {"id": "wall_a", "start_m": 0.0, "end_m": 400.0, "furniture": "stone-wall"},
            {"id": "wall_b", "start_m": 400.0, "end_m": 750.0, "furniture": "stone-wall"},
            {"id": "fence_warn", "start_m": 900.0, "end_m": 1300.0, "furniture": "wood-fence"}
        ]
    });
    let course = Course::from_str(&doc.to_string()).expect("long wall course");
    let report = lint_course(&course);
    let findings: Vec<_> = report
        .findings
        .iter()
        .filter(|f| f.rule == "furniture-run")
        .collect();
    assert_eq!(findings.len(), 2, "expected 1 error + 1 warning");
    assert_eq!(findings[0].severity, Severity::Error);
    assert!(findings[0].message.contains("stone-wall"));
    assert_eq!(findings[1].severity, Severity::Warning);
    assert!(findings[1].message.contains("wood-fence"));
}

fn signs_loop_with(signs: serde_json::Value, crossings: Option<serde_json::Value>) -> Course {
    let r = 40.0;
    let len = r * TAU;
    let mut doc = json!({
        "name": "Sign Lint",
        "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
        "segments": [{"type": "arc", "radius_m": r, "angle_rad": TAU}],
        "grade": [{"type": "hold", "length_m": len, "grade_pct": 0.0}],
        "signs": signs,
    });
    if let Some(cross) = crossings {
        doc.as_object_mut()
            .unwrap()
            .insert("crossings".to_owned(), cross);
    }
    Course::from_str(&doc.to_string()).expect("sign lint course")
}

#[test]
fn sign_road_clearance_errors_when_too_close() {
    let course = signs_loop_with(
        json!([{
            "distance_m": 60.0,
            "title": "Tight",
            "road_m": 3.5
        }]),
        None,
    );
    let report = lint_course(&course);
    let err = report
        .findings
        .iter()
        .find(|f| f.rule == "sign-road-clearance")
        .expect("clearance error");
    assert_eq!(err.severity, Severity::Error);
}

#[test]
fn sign_crossing_warns_within_margin() {
    let course = signs_loop_with(
        json!([{
            "distance_m": 130.0,
            "title": "Bridge",
            "road_m": 6.0
        }]),
        Some(json!([{
            "start_m": 120.0,
            "length_m": 10.0,
            "drop_m": 2.0,
            "surface": "wooden-boards"
        }])),
    );
    let report = lint_course(&course);
    assert!(
        report
            .findings
            .iter()
            .any(|f| f.rule == "sign-crossing" && f.severity == Severity::Warning)
    );
}

#[test]
fn sign_crowding_warns_same_side_close() {
    let course = signs_loop_with(
        json!([
            {"distance_m": 40.0, "side": "right", "title": "A", "road_m": 6.0},
            {"distance_m": 55.0, "side": "right", "title": "B", "road_m": 6.0}
        ]),
        None,
    );
    let report = lint_course(&course);
    let warn = report
        .findings
        .iter()
        .find(|f| f.rule == "sign-crowding")
        .expect("crowding");
    assert_eq!(warn.severity, Severity::Warning);
}

#[test]
fn sign_copy_length_warns_long_combined_title() {
    let course = signs_loop_with(
        json!([{
            "distance_m": 80.0,
            "title": "ABCDEFGHIJKLMNOPQRSTUVWXY",
            "subtitle": "ABCDEFGHIJKLMNOPQRSTUVWXYZZ",
            "road_m": 6.0
        }]),
        None,
    );
    let report = lint_course(&course);
    let warn = report
        .findings
        .iter()
        .find(|f| f.rule == "sign-copy-length")
        .expect("copy length");
    assert_eq!(warn.severity, Severity::Warning);
}
