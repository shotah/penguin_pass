//! Bridge deck placement and start-arch aim.

use pp_course::{Course, Crossing, CrossingStyle};
use pp_world::Field;

use crate::terrain::{
    crossing_over_authored_river, crossing_span, crossing_water_pieces, is_viaduct_crossing,
};
use crate::types::{PreparedArch, PreparedBridge, PreparedWaterPiece};

fn bridge_placement(
    crossing: &Crossing,
    span: &crate::terrain::CrossingSpan,
) -> (&'static str, f32, f32, f32) {
    match crossing.style {
        CrossingStyle::StoneArch => {
            let viaduct = is_viaduct_crossing(span.length_m, span.drop_m);
            if viaduct {
                let scale_z = (span.length_m / 44.0).clamp(0.75, 1.45);
                let scale_y = (span.drop_m / 26.0).clamp(0.75, 1.45);
                ("pp_viaduct", scale_z, scale_y, 26.0 * scale_y)
            } else {
                ("pp_bridge", 1.0, 1.0, 2.15)
            }
        }
        CrossingStyle::Viaduct => {
            let scale_z = (span.length_m / 44.0).clamp(0.75, 1.45);
            let scale_y = (span.drop_m / 26.0).clamp(0.75, 1.45);
            ("pp_viaduct", scale_z, scale_y, 26.0 * scale_y)
        }
        CrossingStyle::CoveredWood => (
            "pp_bridge_covered",
            (span.length_m / 18.0).clamp(0.75, 1.45),
            1.0,
            3.0,
        ),
        CrossingStyle::IronTruss => (
            "pp_bridge_truss",
            (span.length_m / 32.0).clamp(0.75, 1.45),
            1.0,
            4.0,
        ),
    }
}

pub fn plan_bridges(course: &Course, field: &Field) -> Vec<PreparedBridge> {
    let mut bridges = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let yaw = (-span.dir_x).atan2(-span.dir_z);
        let water = if course
            .water_table_y()
            .is_some_and(|wy| span.pos[1] - span.drop_m <= wy + 2.0)
            || crossing_over_authored_river(field, &span)
        {
            Vec::new()
        } else {
            crossing_water_pieces(&span)
                .into_iter()
                .map(|(prop_id, position, piece_yaw)| PreparedWaterPiece {
                    prop_id,
                    position,
                    yaw: piece_yaw,
                })
                .collect()
        };
        let (prop_id, scale_z, scale_y, deck_h) = bridge_placement(crossing, &span);
        let pitch = span.pitch_rad;
        let base_x = span.pos[0] + span.dir_x * deck_h * pitch.sin();
        let base_y = span.pos[1] + 0.08 - deck_h * pitch.cos();
        let base_z = span.pos[2] + span.dir_z * deck_h * pitch.sin();
        let travel_start_m = course.crossing_travel_start(crossing);
        bridges.push(PreparedBridge {
            position: [base_x, base_y, base_z],
            yaw,
            pitch,
            prop_id,
            scale_y,
            scale_z,
            water,
            travel_start_m,
            travel_end_m: travel_start_m + crossing.length_m,
        });
    }
    bridges
}

pub fn plan_arch(course: &Course) -> PreparedArch {
    let at = course.position_at(18.0);
    let tangent = course.tangent_at(18.0);
    let origin = [at[0], at[1] + 0.08, at[2]];
    let forward = [tangent[0], 0.0, tangent[2]];
    let len_sq = forward[0] * forward[0] + forward[2] * forward[2];
    let aim = if len_sq < 1.0e-6 {
        [origin[0], origin[1], origin[2] - 1.0]
    } else {
        let len = len_sq.sqrt();
        [
            origin[0] + forward[0] / len,
            origin[1],
            origin[2] + forward[2] / len,
        ]
    };
    PreparedArch { origin, aim }
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod bridge_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::plan_bridges;
    use crate::terrain::{crossing_over_authored_river, crossing_span, crossing_travel_spans};

    fn line_course_json(extra: &str) -> String {
        format!(
            r#"{{
            "name": "River test",
            "closed": false,
            "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
            "segments": [{{"type": "line", "length_m": 240.0}}],
            "grade": [{{"type": "hold", "length_m": 240.0, "grade_pct": 0.0}}]
            {extra}
        }}"#
        )
    }

    fn field_for(course: &Course) -> Field {
        let samples = sample_centerline(course);
        let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
        let mut field = closed_course_field(course, &raw, &Theme::builtin());
        field.set_branch_roads(course);
        field
    }

    fn triangle_y_at_xz(a: [f32; 3], b: [f32; 3], c: [f32; 3], x: f32, z: f32) -> Option<f32> {
        let v0x = b[0] - a[0];
        let v0z = b[2] - a[2];
        let v1x = c[0] - a[0];
        let v1z = c[2] - a[2];
        let denom = v0x * v1z - v1x * v0z;
        if denom.abs() < 1.0e-7 {
            return None;
        }
        let v2x = x - a[0];
        let v2z = z - a[2];
        let u = (v2x * v1z - v1x * v2z) / denom;
        let v = (v0x * v2z - v2x * v0z) / denom;
        let w = 1.0 - u - v;
        if u >= -1.0e-4 && v >= -1.0e-4 && w >= -1.0e-4 {
            Some(a[1] * w + b[1] * u + c[1] * v)
        } else {
            None
        }
    }

    #[test]
    fn plan_bridges_uses_covered_and_truss_meshes_with_deck_heights() {
        for (style, prop, deck_h) in [
            ("covered-wood", "pp_bridge_covered", 3.0_f32),
            ("iron-truss", "pp_bridge_truss", 4.0_f32),
        ] {
            let json = line_course_json(&format!(
                r#",
            "crossings": [{{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.0,
                "surface": "wooden-boards",
                "style": "{style}"
            }}]"#
            ));
            let course = Course::from_str(&json).expect("crossing course");
            let field = field_for(&course);
            let bridges = plan_bridges(&course, &field);
            assert_eq!(bridges.len(), 1, "{style}");
            assert_eq!(bridges[0].prop_id, prop);
            let crossing = &course.crossings()[0];
            let span = crossing_span(&course, crossing, &field).expect("span");
            let pitch = span.pitch_rad;
            let expect_y = span.pos[1] + 0.08 - deck_h * pitch.cos();
            assert!(
                (bridges[0].position[1] - expect_y).abs() < 1.0e-3,
                "{prop} deck pivot y"
            );
        }
    }

    #[test]
    fn millbrook_bridge_travel_spans_match_crossings() {
        let course = Course::millbrook_crossing();
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        let crossings = course.crossings();
        assert_eq!(
            bridges.len(),
            crossings.len(),
            "one prepared bridge per crossing"
        );
        for (bridge, crossing) in bridges.iter().zip(crossings.iter()) {
            let start = course.crossing_travel_start(crossing);
            assert!((bridge.travel_start_m - start).abs() < 1.0e-6);
            assert!((bridge.travel_end_m - start - crossing.length_m).abs() < 1.0e-6);
        }
    }

    #[test]
    fn plan_bridges_skips_creek_pieces_on_authored_river() {
        let crossing_only = line_course_json(
            r#",
            "crossings": [{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }]"#,
        );
        let probe = Course::from_str(&crossing_only).expect("crossing layout");
        let probe_field = field_for(&probe);
        let span = crossing_span(&probe, &probe.crossings()[0], &probe_field).expect("span");
        let water_y = span.pos[1] - 0.5;
        let json = line_course_json(&format!(
            r#",
            "crossings": [{{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }}],
            "rivers": [{{
                "id": "brook",
                "width_m": 24.0,
                "depth_m": 2.0,
                "points": [
                    {{"x": {}, "z": {}, "water_y": {water_y}}},
                    {{"x": {}, "z": {}, "water_y": {water_y}}}
                ]
            }}]"#,
            span.pos[0] - 50.0,
            span.pos[2],
            span.pos[0] + 50.0,
            span.pos[2],
        ));
        let course = Course::from_str(&json).expect("river crossing");
        let field = field_for(&course);
        let crossing = &course.crossings()[0];
        let span = crossing_span(&course, crossing, &field).expect("span");
        assert!(crossing_over_authored_river(&field, &span));
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 1);
        assert!(bridges[0].water.is_empty());
    }

    #[test]
    fn plan_bridges_skips_creek_pieces_on_water_table_course() {
        let json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "crossings": [{
                "start_m": 40.0,
                "length_m": 14.0,
                "drop_m": 2.15,
                "surface": "wooden-boards"
            }]"#,
        );
        let course = Course::from_str(&json).expect("water table crossing");
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 1);
        assert!(bridges[0].water.is_empty());
    }

    #[test]
    fn plan_bridges_keeps_high_viaduct_gorge_water_on_water_table_course() {
        let json = r#"{
            "name": "Alpine water table + high viaduct",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1400.0}],
            "grade": [
                {"type": "hold", "length_m": 120.0, "grade_pct": 0.0},
                {"type": "hold", "length_m": 1000.0, "grade_pct": 10.0},
                {"type": "hold", "length_m": 280.0, "grade_pct": 0.0}
            ],
            "water_table_y": -1.55,
            "crossings": [
                {
                    "start_m": 40.0,
                    "length_m": 14.0,
                    "drop_m": 2.15,
                    "surface": "wooden-boards",
                    "style": "stone-arch"
                },
                {
                    "start_m": 1200.0,
                    "length_m": 44.0,
                    "drop_m": 26.0,
                    "surface": "smooth",
                    "style": "stone-arch"
                }
            ]
        }"#;
        let course = Course::from_str(json).expect("alpine water table course");
        let field = field_for(&course);
        let bridges = plan_bridges(&course, &field);
        assert_eq!(bridges.len(), 2);

        // Valley bridge sits at the water table (gorge floor ≈ -2.15 <= -1.55 + 2.0):
        // skip legacy modular creek props.
        assert!(
            bridges[0].water.is_empty(),
            "valley bridge near water_table_y should omit legacy creek water"
        );

        // Elevated mountain viaduct sits far above the valley water table
        // (deck ≈ +100 m, gorge floor ≈ +74 m >> -1.55 + 2.0): keep gorge stream pieces.
        assert_eq!(bridges[1].prop_id, "pp_viaduct");
        assert_eq!(
            bridges[1].water.len(),
            5,
            "elevated mountain viaduct must keep all 5 gorge stream pieces"
        );
        assert!(bridges[1].water.iter().all(|w| w.prop_id == "pp_creek"));
    }
}
