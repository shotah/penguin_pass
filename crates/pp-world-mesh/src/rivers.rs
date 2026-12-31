//! Plain-data river and water-table planning for Godot water drawing.
//!
//! `pp-ground` owns terrain carving and ground-clamped water elevations.
//! `pp-godot` builds the visible water `ArrayMesh` and runs `river_water.gdshader`.
//! This module only packages the ground-resolved polylines and valley water-table
//! bounds as `Send` data inside [`PreparedClosedWorld`](crate::types::PreparedClosedWorld).

use pp_course::Course;
use pp_world::Field;

use crate::types::{PreparedRiver, PreparedWaterKind};

/// Horizontal padding beyond the union of course and river bounds for a flat water table, metres.
const WATER_TABLE_PAD_M: f32 = 180.0;
/// Extended horizon water-plane reach for fjord water basins so water meets far fjord walls seamlessly.
const FJORD_WATER_TABLE_PAD_M: f32 = 2_800.0;

fn water_table_descriptor(course: &Course, field: &Field, water_y: f32) -> Option<PreparedRiver> {
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    let mut flow_dir: Option<[f32; 2]> = None;

    let length = course.length_m();
    if length > 0.0 {
        let mut d = 0.0_f64;
        while d < length {
            let at = course.position_at(d);
            min_x = min_x.min(at[0]);
            max_x = max_x.max(at[0]);
            min_z = min_z.min(at[2]);
            max_z = max_z.max(at[2]);
            d += 8.0;
        }
        let end = course.position_at(length);
        min_x = min_x.min(end[0]);
        max_x = max_x.max(end[0]);
        min_z = min_z.min(end[2]);
        max_z = max_z.max(end[2]);
    }

    for river in field.resolved_rivers() {
        if river.points.len() >= 2 && flow_dir.is_none() {
            let first = river.points[0];
            let last = river.points[river.points.len() - 1];
            let dx = last.x - first.x;
            let dz = last.z - first.z;
            let len = dx.hypot(dz);
            if len > 1.0e-3 {
                flow_dir = Some([dx / len, dz / len]);
            }
        }
        for pt in &river.points {
            min_x = min_x.min(pt.x);
            max_x = max_x.max(pt.x);
            min_z = min_z.min(pt.z);
            max_z = max_z.max(pt.z);
        }
    }
    if !min_x.is_finite() || !max_x.is_finite() || !min_z.is_finite() || !max_z.is_finite() {
        return None;
    }

    let pad = if field.has_fjord_basin() || field.has_harbour_basin() {
        FJORD_WATER_TABLE_PAD_M
    } else {
        WATER_TABLE_PAD_M
    };
    Some(PreparedRiver {
        id: "water_table".to_owned(),
        kind: PreparedWaterKind::WaterTable {
            water_y,
            bounds_xz: [min_x - pad, max_x + pad, min_z - pad, max_z + pad],
            flow_dir: flow_dir.unwrap_or([0.0, 1.0]),
        },
    })
}

/// Plain water descriptors for Godot: one flat valley water-table plane when
/// `water_table_y` is set, plus ground-resolved river ribbons for sloped rivers.
#[must_use]
pub fn plan_rivers(course: &Course, field: &Field) -> Vec<PreparedRiver> {
    let mut planned = Vec::new();
    let water_table = field.water_table_y().or_else(|| course.water_table_y());
    if let Some(water_y) = water_table
        && let Some(table) = water_table_descriptor(course, field, water_y)
    {
        planned.push(table);
    }
    for river in field.resolved_rivers() {
        if river.points.len() < 2 {
            continue;
        }
        if water_table.is_some() && field.river_uses_water_table(river) {
            continue;
        }
        planned.push(PreparedRiver {
            id: river.id.clone(),
            kind: PreparedWaterKind::Ribbon {
                width_m: river.width_m,
                centerline: river
                    .points
                    .iter()
                    .map(|pt| [pt.x, pt.water_y, pt.z])
                    .collect(),
            },
        });
    }
    planned
}

#[cfg(test)]
mod river_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};
    use crate::types::PreparedWaterKind;

    use super::plan_rivers;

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

    #[test]
    fn plan_rivers_emits_ground_resolved_ribbon_below_cut_banks() {
        let json = line_course_json(
            r#",
            "rivers": [{
                "id": "mill",
                "width_m": 16.0,
                "depth_m": 3.0,
                "points": [
                    {"x": 0.0, "z": 40.0, "water_y": -2.0},
                    {"x": 120.0, "z": 40.0, "water_y": -2.2},
                    {"x": 240.0, "z": 40.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("river course");
        let field = field_for(&course);
        let rivers = plan_rivers(&course, &field);
        assert_eq!(rivers.len(), 1);
        assert_eq!(rivers[0].id, "mill");
        let PreparedWaterKind::Ribbon {
            width_m,
            ref centerline,
        } = rivers[0].kind
        else {
            panic!("expected ribbon descriptor");
        };
        assert!((width_m - 16.0).abs() < 1.0e-5);
        assert!(centerline.len() >= 3);
        let mid = centerline[centerline.len() / 2];
        assert!(
            field.height(mid[0], mid[2]) < mid[1],
            "riverbed must sit below water surface ({:.3} vs {:.3})",
            field.height(mid[0], mid[2]),
            mid[1]
        );
        let left_bank = field.height(mid[0], mid[2] + width_m * 0.5 + 1.5);
        let right_bank = field.height(mid[0], mid[2] - width_m * 0.5 - 1.5);
        assert!(
            left_bank > mid[1] && right_bank > mid[1],
            "water_y ({:.3}) must sit below both cut banks ({left_bank:.3}, {right_bank:.3})",
            mid[1]
        );
    }

    #[test]
    fn plan_rivers_clamps_high_authored_water_below_adjacent_ground() {
        let json = line_course_json(
            r#",
            "rivers": [{
                "id": "aqueduct_guard",
                "width_m": 18.0,
                "depth_m": 3.0,
                "points": [
                    {"x": 40.0, "z": 60.0, "water_y": 25.0},
                    {"x": 200.0, "z": 60.0, "water_y": 25.0}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("high river course");
        let field = field_for(&course);
        let rivers = plan_rivers(&course, &field);
        assert_eq!(rivers.len(), 1);
        let PreparedWaterKind::Ribbon {
            width_m,
            ref centerline,
        } = rivers[0].kind
        else {
            panic!("expected ribbon descriptor");
        };
        let half_w = width_m * 0.5;
        for pt in centerline {
            let north_bank = field.height(pt[0], pt[2] + half_w + 1.5);
            let south_bank = field.height(pt[0], pt[2] - half_w - 1.5);
            assert!(
                pt[1] < north_bank && pt[1] < south_bank,
                "resolved water_y ({:.3}) must never float above banks ({north_bank:.3}, {south_bank:.3})",
                pt[1]
            );
        }
    }

    #[test]
    fn plan_rivers_emits_water_table_descriptor_when_water_table_y_is_set() {
        let json = line_course_json(
            r#",
            "water_table_y": -2.4,
            "rivers": [{
                "id": "mill",
                "width_m": 16.0,
                "depth_m": 3.4,
                "points": [
                    {"x": 10.0, "z": 20.0, "water_y": -2.4},
                    {"x": 110.0, "z": 80.0, "water_y": -2.4}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("water table course");
        let field = field_for(&course);
        let rivers = plan_rivers(&course, &field);
        assert_eq!(rivers.len(), 1);
        assert_eq!(rivers[0].id, "water_table");
        let PreparedWaterKind::WaterTable {
            water_y,
            bounds_xz: [min_x, max_x, min_z, max_z],
            flow_dir,
        } = rivers[0].kind
        else {
            panic!("expected water-table descriptor");
        };
        assert!((water_y - (-2.4)).abs() < 1.0e-5);
        assert!((min_x - (-180.0)).abs() < 1.0e-3, "min_x={min_x}");
        assert!((max_x - 420.0).abs() < 1.0e-3, "max_x={max_x}");
        assert!((min_z - (-180.0)).abs() < 1.0e-3, "min_z={min_z}");
        assert!((max_z - 260.0).abs() < 1.0e-3, "max_z={max_z}");
        let flow_len = flow_dir[0].hypot(flow_dir[1]);
        assert!((flow_len - 1.0).abs() < 1.0e-4);
    }

    #[test]
    fn plan_rivers_keeps_elevated_mountain_ribbon_alongside_valley_water_table() {
        let json = r#"{
            "name": "Valley lake plus mountain creek",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 600.0}],
            "grade": [
                {"type": "hold", "length_m": 100.0, "grade_pct": 0.0},
                {"type": "hold", "length_m": 400.0, "grade_pct": 8.0},
                {"type": "hold", "length_m": 100.0, "grade_pct": 0.0}
            ],
            "water_table_y": -2.4,
            "rivers": [
                {
                    "id": "valley_inlet",
                    "width_m": 18.0,
                    "depth_m": 3.0,
                    "points": [
                        {"x": 40.0, "z": -40.0, "water_y": -2.4},
                        {"x": 40.0, "z": 40.0, "water_y": -2.4}
                    ]
                },
                {
                    "id": "high_creek",
                    "width_m": 12.0,
                    "depth_m": 2.5,
                    "points": [
                        {"x": 520.0, "z": 40.0, "water_y": 28.0},
                        {"x": 580.0, "z": 40.0, "water_y": 27.5}
                    ]
                }
            ]
        }"#;
        let course = Course::from_str(json).expect("mixed water course");
        let field = field_for(&course);
        let rivers = plan_rivers(&course, &field);
        assert_eq!(rivers.len(), 2);
        assert_eq!(rivers[0].id, "water_table");
        assert!(matches!(
            rivers[0].kind,
            PreparedWaterKind::WaterTable { .. }
        ));
        assert_eq!(rivers[1].id, "high_creek");
        assert!(matches!(rivers[1].kind, PreparedWaterKind::Ribbon { .. }));
    }
}
