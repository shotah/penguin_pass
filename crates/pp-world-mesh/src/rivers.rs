//! Authored river ribbons and flat water-table meshes.

use pp_course::{Course, RiverPoint};

use crate::types::{MeshData, PreparedRiver};

const RIVER_RIBBON_SAMPLE_M: f32 = 3.0;
const RIVER_BANK_TUCK_M: f32 = 1.5;

fn catmull_rom_scalar(p0: f32, p1: f32, p2: f32, p3: f32, t: f32) -> f32 {
    let t2 = t * t;
    let t3 = t2 * t;
    0.5 * ((2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
}

fn catmull_rom_river(
    p0: RiverPoint,
    p1: RiverPoint,
    p2: RiverPoint,
    p3: RiverPoint,
    t: f32,
) -> [f32; 3] {
    [
        catmull_rom_scalar(p0.x, p1.x, p2.x, p3.x, t),
        catmull_rom_scalar(p0.water_y, p1.water_y, p2.water_y, p3.water_y, t),
        catmull_rom_scalar(p0.z, p1.z, p2.z, p3.z, t),
    ]
}

fn resample_river_centerline(points: &[RiverPoint]) -> Vec<[f32; 3]> {
    let count = points.len();
    if count < 2 {
        return Vec::new();
    }
    let mut samples = Vec::new();
    for seg in 0..(count - 1) {
        let p0 = points[seg.saturating_sub(1)];
        let p1 = points[seg];
        let p2 = points[seg + 1];
        let p3 = points[(seg + 2).min(count - 1)];
        let dx = p2.x - p1.x;
        let dz = p2.z - p1.z;
        let seg_len = (dx * dx + dz * dz).sqrt();
        let steps = ((seg_len / RIVER_RIBBON_SAMPLE_M).ceil() as u32).max(1);
        let last_seg = seg + 1 == count - 1;
        let end = if last_seg {
            steps
        } else {
            steps.saturating_sub(1)
        };
        for step in 0..=end {
            let t = step as f32 / steps as f32;
            samples.push(catmull_rom_river(p0, p1, p2, p3, t));
        }
    }
    samples
}

fn build_river_ribbon_mesh(id: &str, width_m: f32, centerline: &[[f32; 3]]) -> PreparedRiver {
    let half_w = width_m * 0.5 + RIVER_BANK_TUCK_M;
    let mut mesh = MeshData::default();
    if centerline.len() < 2 {
        return PreparedRiver {
            id: id.to_owned(),
            mesh,
        };
    }
    let mut chain_m = 0.0_f32;
    for index in 0..centerline.len() {
        let pos = centerline[index];
        let (tan_x, tan_z) = if index == 0 {
            let next = centerline[index + 1];
            let dx = next[0] - pos[0];
            let dz = next[2] - pos[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        } else if index + 1 == centerline.len() {
            let prev = centerline[index - 1];
            let dx = pos[0] - prev[0];
            let dz = pos[2] - prev[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        } else {
            let prev = centerline[index - 1];
            let next = centerline[index + 1];
            let dx = next[0] - prev[0];
            let dz = next[2] - prev[2];
            let len = (dx * dx + dz * dz).sqrt().max(1.0e-6);
            (dx / len, dz / len)
        };
        if index > 0 {
            let prev = centerline[index - 1];
            let dx = pos[0] - prev[0];
            let dy = pos[1] - prev[1];
            let dz = pos[2] - prev[2];
            chain_m += (dx * dx + dy * dy + dz * dz).sqrt();
        }
        let left_x = -tan_z;
        let left_z = tan_x;
        let y = pos[1];
        let base = mesh.positions.len() as i32;
        mesh.positions
            .push([pos[0] - left_x * half_w, y, pos[2] - left_z * half_w]);
        mesh.positions
            .push([pos[0] + left_x * half_w, y, pos[2] + left_z * half_w]);
        mesh.normals.push([0.0, 1.0, 0.0]);
        mesh.normals.push([0.0, 1.0, 0.0]);
        mesh.uvs.push([0.0, chain_m]);
        mesh.uvs.push([1.0, chain_m]);
        mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
        mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
        mesh.tangents
            .extend_from_slice(&[1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0]);
        if index > 0 {
            mesh.indices
                .extend_from_slice(&[base - 2, base, base - 1, base - 1, base, base + 1]);
        }
    }
    PreparedRiver {
        id: id.to_owned(),
        mesh,
    }
}

/// Horizontal padding beyond the union of course and river bounds for a flat water table, metres.
const WATER_TABLE_PAD_M: f32 = 180.0;
/// Target grid cell size for subdividing a flat valley water-table plane, metres.
const WATER_TABLE_CELL_M: f32 = 24.0;

fn build_water_table_mesh(course: &Course, water_y: f32) -> Option<PreparedRiver> {
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_z = f32::INFINITY;
    let mut max_z = f32::NEG_INFINITY;
    let mut flow_dir: Option<(f32, f32)> = None;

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

    for river in course.rivers() {
        if river.points.len() >= 2 && flow_dir.is_none() {
            let first = river.points[0];
            let last = river.points[river.points.len() - 1];
            let dx = last.x - first.x;
            let dz = last.z - first.z;
            let len = dx.hypot(dz);
            if len > 1.0e-3 {
                flow_dir = Some((dx / len, dz / len));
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

    min_x -= WATER_TABLE_PAD_M;
    max_x += WATER_TABLE_PAD_M;
    min_z -= WATER_TABLE_PAD_M;
    max_z += WATER_TABLE_PAD_M;

    let nx = ((max_x - min_x) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let nz = ((max_z - min_z) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let cols = nx + 1;
    let rows = nz + 1;
    let (flow_x, flow_z) = flow_dir.unwrap_or((0.0, 1.0));

    let mut mesh = MeshData::default();
    mesh.positions.reserve(cols * rows);
    mesh.normals.reserve(cols * rows);
    mesh.uvs.reserve(cols * rows);
    mesh.colors.reserve(cols * rows);
    mesh.tangents.reserve(cols * rows * 4);
    mesh.indices.reserve(nx * nz * 6);

    for iz in 0..rows {
        let tz = iz as f32 / nz as f32;
        let z = min_z + (max_z - min_z) * tz;
        for ix in 0..cols {
            let tx = ix as f32 / nx as f32;
            let x = min_x + (max_x - min_x) * tx;
            let along_m = x * flow_x + z * flow_z;
            mesh.positions.push([x, water_y, z]);
            mesh.normals.push([0.0, 1.0, 0.0]);
            mesh.uvs.push([0.5, along_m]);
            mesh.colors.push([1.0, 1.0, 1.0, 1.0]);
            mesh.tangents.extend_from_slice(&[1.0, 0.0, 0.0, 1.0]);
        }
    }

    for iz in 0..nz {
        for ix in 0..nx {
            let a = (iz * cols + ix) as i32;
            let b = a + 1;
            let c = ((iz + 1) * cols + ix) as i32;
            let d = c + 1;
            mesh.indices.extend_from_slice(&[a, b, d, a, d, c]);
        }
    }

    Some(PreparedRiver {
        id: "water_table".to_owned(),
        mesh,
    })
}

/// Continuous water ribbons for authored [`Course::rivers`], or one flat
/// subdivided valley water-table plane when [`Course::water_table_y`] is set.
pub fn plan_rivers(course: &Course) -> Vec<PreparedRiver> {
    if let Some(water_y) = course.water_table_y() {
        return build_water_table_mesh(course, water_y)
            .into_iter()
            .collect();
    }
    course
        .rivers()
        .iter()
        .filter(|river| river.points.len() >= 2)
        .map(|river| {
            let centerline = resample_river_centerline(&river.points);
            build_river_ribbon_mesh(&river.id, river.width_m, &centerline)
        })
        .collect()
}

#[cfg(test)]
#[allow(unused_imports, dead_code)]
mod river_tests {
    use std::str::FromStr;

    use pp_course::Course;
    use pp_theme::Theme;
    use pp_world::Field;

    use crate::terrain::{closed_course_field, sample_centerline};

    use super::plan_rivers;
    use crate::types::MeshData;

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
    fn plan_rivers_builds_upward_ribbon_at_water_y() {
        let json = line_course_json(
            r#",
            "rivers": [{
                "id": "mill",
                "width_m": 10.0,
                "depth_m": 2.0,
                "points": [
                    {"x": 0.0, "z": 40.0, "water_y": 8.0},
                    {"x": 120.0, "z": 40.0, "water_y": 8.5},
                    {"x": 240.0, "z": 40.0, "water_y": 9.0}
                ]
            }]"#,
        );
        let course = Course::from_str(&json).expect("river course");
        let rivers = plan_rivers(&course);
        assert_eq!(rivers.len(), 1);
        let mesh = &rivers[0].mesh;
        assert!(mesh.positions.len() >= 4, "expected a quad strip");
        assert_eq!(mesh.indices.len(), (mesh.positions.len() / 2 - 1) * 6);
        assert!(mesh.normals.iter().all(|n| n[1] > 0.99));
        let mid_index = mesh.positions.len() / 4;
        let y = mesh.positions[mid_index * 2][1];
        assert!((y - 8.25).abs() < 0.6, "water surface y={y}");
    }

    #[test]
    fn plan_rivers_emits_flat_water_table_when_water_table_y_is_set() {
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
        let rivers = plan_rivers(&course);
        assert_eq!(rivers.len(), 1);
        assert_eq!(rivers[0].id, "water_table");
        let mesh = &rivers[0].mesh;
        assert!(!mesh.positions.is_empty());
        assert!(!mesh.indices.is_empty());
        assert!(
            mesh.positions
                .iter()
                .all(|p| (p[1] - (-2.4)).abs() < 1.0e-5)
        );
        assert!(mesh.normals.iter().all(|n| n[1] > 0.99));
        let min_x = mesh
            .positions
            .iter()
            .map(|p| p[0])
            .fold(f32::INFINITY, f32::min);
        let max_x = mesh
            .positions
            .iter()
            .map(|p| p[0])
            .fold(f32::NEG_INFINITY, f32::max);
        let min_z = mesh
            .positions
            .iter()
            .map(|p| p[2])
            .fold(f32::INFINITY, f32::min);
        let max_z = mesh
            .positions
            .iter()
            .map(|p| p[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!((min_x - (-180.0)).abs() < 1.0e-3, "min_x={min_x}");
        assert!((max_x - 420.0).abs() < 1.0e-3, "max_x={max_x}");
        assert!((min_z - (-180.0)).abs() < 1.0e-3, "min_z={min_z}");
        assert!((max_z - 260.0).abs() < 1.0e-3, "max_z={max_z}");
    }
}
