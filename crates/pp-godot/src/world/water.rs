//! Godot-owned water surface mesh construction and travel-poster water shading.
//!
//! `pp-ground` owns terrain carving (`Field::height`) and ground-resolved water
//! elevations. `pp-world-mesh` passes plain [`PreparedRiver`] descriptors off-thread.
//! This module builds the visible Godot `ArrayMesh` surfaces (pure blue water,
//! zero land/bank geometry attached) and binds `river_water.gdshader` during the
//! existing budgeted main-thread staging upload.

use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::{ArrayMesh, MeshInstance3D, Node3D, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;

use crate::mesh_util;
use crate::theme::{Theme, rgb};
use crate::world::bake::{MeshData, PreparedRiver, PreparedWaterKind};

/// Matte travel-poster water shader with Mobile DEPTH shoreline fade and foam.
pub(crate) const RIVER_WATER_SHADER: &str = include_str!("shaders/river_water.gdshader");

/// Target along-stream spacing when smoothing a river ribbon centerline in Godot, metres.
const RIVER_RIBBON_SAMPLE_M: f32 = 3.0;
/// Small hidden lateral tuck under carved earth banks so coarse terrain triangles
/// never open a sky seam along the cut bank, metres.
pub(crate) const RIVER_HIDDEN_TUCK_M: f32 = 0.85;
/// Target grid cell size for a flat valley water-table plane, metres.
const WATER_TABLE_CELL_M: f32 = 24.0;

pub(crate) fn river_water_material(theme: &Theme) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(RIVER_WATER_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_shader_parameter("center_color", &rgb(theme.water.deep_color).to_variant());
    material.set_shader_parameter("bank_color", &rgb(theme.water.bank_color).to_variant());
    // Draw before transparent-pass road ribbons (branch = 0, main road = 2).
    material.set_render_priority(-1);
    material
}

pub(crate) fn upload_water_surface(
    terrain_group: &mut Gd<Node3D>,
    river: &PreparedRiver,
    theme: &Theme,
) {
    let Some(mesh) = build_water_array_mesh(&river.kind) else {
        return;
    };
    ensure_rivers_group(terrain_group);
    let material = river_water_material(theme);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("River_{}", river.id));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, &material);
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    if let Some(mut group) = terrain_group.try_get_node_as::<Node3D>("Rivers") {
        group.add_child(&node);
    }
}

fn ensure_rivers_group(terrain_group: &mut Gd<Node3D>) {
    if terrain_group
        .get_node_or_null(&NodePath::from("Rivers"))
        .is_none()
    {
        let mut group = Node3D::new_alloc();
        group.set_name("Rivers");
        terrain_group.add_child(&group);
    }
}

fn build_water_array_mesh(kind: &PreparedWaterKind) -> Option<Gd<ArrayMesh>> {
    match kind {
        PreparedWaterKind::WaterTable {
            water_y,
            bounds_xz,
            flow_dir,
        } => build_water_table_array_mesh(*water_y, *bounds_xz, *flow_dir),
        PreparedWaterKind::Ribbon {
            width_m,
            centerline,
        } => build_ribbon_array_mesh(*width_m, centerline),
    }
}

fn catmull_rom_scalar(p0: f32, p1: f32, p2: f32, p3: f32, t: f32) -> f32 {
    let t2 = t * t;
    let t3 = t2 * t;
    0.5 * ((2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
}

/// Resample a ground-resolved river centerline for Godot ribbon geometry.
///
/// Horizontal `(x, z)` uses Catmull-Rom smoothing while `y` interpolates linearly
/// between ground-clamped samples so spline overshoot can never lift water above
/// the carved earth bank.
fn resample_river_centerline(points: &[[f32; 3]]) -> Vec<[f32; 3]> {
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
        let seg_len = (p2[0] - p1[0]).hypot(p2[2] - p1[2]);
        let steps = ((seg_len / RIVER_RIBBON_SAMPLE_M).ceil() as u32).max(1);
        let last_seg = seg + 1 == count - 1;
        let end = if last_seg {
            steps
        } else {
            steps.saturating_sub(1)
        };
        for step in 0..=end {
            let t = step as f32 / steps as f32;
            samples.push([
                catmull_rom_scalar(p0[0], p1[0], p2[0], p3[0], t),
                p1[1] + (p2[1] - p1[1]) * t,
                catmull_rom_scalar(p0[2], p1[2], p2[2], p3[2], t),
            ]);
        }
    }
    samples
}

#[derive(Debug, Default)]
struct WaterBuffers {
    positions: Vec<[f32; 3]>,
    uvs: Vec<[f32; 2]>,
    indices: Vec<i32>,
}

fn ribbon_water_buffers(width_m: f32, centerline: &[[f32; 3]]) -> WaterBuffers {
    let smoothed = resample_river_centerline(centerline);
    if smoothed.len() < 2 {
        return WaterBuffers::default();
    }
    let half_w = width_m * 0.5 + RIVER_HIDDEN_TUCK_M;
    let mut out = WaterBuffers {
        positions: Vec::with_capacity(smoothed.len() * 2),
        uvs: Vec::with_capacity(smoothed.len() * 2),
        indices: Vec::with_capacity((smoothed.len() - 1) * 6),
    };
    let mut chain_m = 0.0_f32;
    for index in 0..smoothed.len() {
        let pos = smoothed[index];
        let (dx, dz) = if index == 0 {
            let next = smoothed[index + 1];
            (next[0] - pos[0], next[2] - pos[2])
        } else if index + 1 == smoothed.len() {
            let prev = smoothed[index - 1];
            (pos[0] - prev[0], pos[2] - prev[2])
        } else {
            let prev = smoothed[index - 1];
            let next = smoothed[index + 1];
            (next[0] - prev[0], next[2] - prev[2])
        };
        let len = dx.hypot(dz).max(1.0e-6);
        let tan_x = dx / len;
        let tan_z = dz / len;
        if index > 0 {
            let prev = smoothed[index - 1];
            let sx = pos[0] - prev[0];
            let sy = pos[1] - prev[1];
            let sz = pos[2] - prev[2];
            chain_m += (sx * sx + sy * sy + sz * sz).sqrt();
        }
        let side_x = -tan_z;
        let side_z = tan_x;
        let y = pos[1];
        let base = out.positions.len() as i32;
        out.positions
            .push([pos[0] - side_x * half_w, y, pos[2] - side_z * half_w]);
        out.positions
            .push([pos[0] + side_x * half_w, y, pos[2] + side_z * half_w]);
        out.uvs.push([0.0, chain_m]);
        out.uvs.push([1.0, chain_m]);
        if index > 0 {
            out.indices
                .extend_from_slice(&[base - 2, base, base - 1, base - 1, base, base + 1]);
        }
    }
    out
}

fn water_table_buffers(water_y: f32, bounds_xz: [f32; 4], flow_dir: [f32; 2]) -> WaterBuffers {
    let [min_x, max_x, min_z, max_z] = bounds_xz;
    if !(min_x.is_finite()
        && max_x.is_finite()
        && min_z.is_finite()
        && max_z.is_finite()
        && max_x > min_x
        && max_z > min_z)
    {
        return WaterBuffers::default();
    }
    let nx = ((max_x - min_x) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let nz = ((max_z - min_z) / WATER_TABLE_CELL_M).ceil().max(1.0) as usize;
    let cols = nx + 1;
    let rows = nz + 1;
    let [flow_x, flow_z] = flow_dir;

    let mut out = WaterBuffers {
        positions: Vec::with_capacity(cols * rows),
        uvs: Vec::with_capacity(cols * rows),
        indices: Vec::with_capacity(nx * nz * 6),
    };
    for iz in 0..rows {
        let tz = iz as f32 / nz as f32;
        let z = min_z + (max_z - min_z) * tz;
        for ix in 0..cols {
            let tx = ix as f32 / nx as f32;
            let x = min_x + (max_x - min_x) * tx;
            out.positions.push([x, water_y, z]);
            out.uvs.push([0.5, x * flow_x + z * flow_z]);
        }
    }
    for iz in 0..nz {
        for ix in 0..nx {
            let a = (iz * cols + ix) as i32;
            let b = a + 1;
            let c = ((iz + 1) * cols + ix) as i32;
            let d = c + 1;
            out.indices.extend_from_slice(&[a, b, d, a, d, c]);
        }
    }
    out
}

fn water_mesh_data(buffers: &WaterBuffers) -> Option<MeshData> {
    if buffers.positions.len() < 3 || buffers.indices.len() < 3 {
        return None;
    }
    let mut mesh = MeshData {
        positions: buffers.positions.clone(),
        uvs: buffers.uvs.clone(),
        indices: buffers.indices.clone(),
        ..MeshData::default()
    };
    mesh.normals = vec![[0.0, 1.0, 0.0]; mesh.positions.len()];
    mesh.colors = vec![[1.0, 1.0, 1.0, 1.0]; mesh.positions.len()];
    mesh.tangents = Vec::with_capacity(mesh.positions.len() * 4);
    for _ in 0..mesh.positions.len() {
        mesh.tangents.extend_from_slice(&[1.0, 0.0, 0.0, 1.0]);
    }
    Some(mesh)
}

fn build_ribbon_array_mesh(width_m: f32, centerline: &[[f32; 3]]) -> Option<Gd<ArrayMesh>> {
    let buffers = ribbon_water_buffers(width_m, centerline);
    water_mesh_data(&buffers).map(|data| mesh_util::upload_mesh(&data))
}

fn build_water_table_array_mesh(
    water_y: f32,
    bounds_xz: [f32; 4],
    flow_dir: [f32; 2],
) -> Option<Gd<ArrayMesh>> {
    let buffers = water_table_buffers(water_y, bounds_xz, flow_dir);
    water_mesh_data(&buffers).map(|data| mesh_util::upload_mesh(&data))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn river_ribbon_keeps_water_only_width_without_y_overshoot() {
        let centerline = vec![
            [0.0, 10.0, 0.0],
            [20.0, 8.0, 20.0],
            [40.0, 8.0, 0.0],
            [60.0, 6.0, 20.0],
        ];
        let buffers = ribbon_water_buffers(16.0, &centerline);
        assert!(buffers.positions.len() >= 8);
        assert_eq!(buffers.positions.len() % 2, 0);
        assert_eq!(buffers.indices.len(), (buffers.positions.len() / 2 - 1) * 6);

        // Two vertices per cross-section: flat water surface only, zero attached land berms.
        let expected_width = 16.0 + 2.0 * RIVER_HIDDEN_TUCK_M;
        for [a, b] in buffers.positions.as_chunks::<2>().0 {
            assert!(
                (a[1] - b[1]).abs() < 1.0e-5,
                "water cross-section must be flat across the ribbon"
            );
            assert!(
                a[1] <= 10.0 + 1.0e-5 && a[1] >= 6.0 - 1.0e-5,
                "linear Y resampling must never overshoot ground-clamped water_y ({:.3})",
                a[1]
            );
            let span = (b[0] - a[0]).hypot(b[2] - a[2]);
            assert!(
                (span - expected_width).abs() < 1.0e-3,
                "ribbon span {span:.3} should match width_m + hidden tuck ({expected_width:.3})"
            );
        }
    }

    #[test]
    fn water_table_buffers_fill_bounds_at_constant_water_y() {
        let buffers = water_table_buffers(-2.4, [-100.0, 140.0, -80.0, 160.0], [1.0, 0.0]);
        assert!(!buffers.positions.is_empty());
        assert!(!buffers.indices.is_empty());
        assert!(
            buffers
                .positions
                .iter()
                .all(|p| (p[1] - (-2.4)).abs() < 1.0e-5)
        );
    }

    #[test]
    fn river_water_shader_uses_matte_mobile_depth_contract() {
        assert!(RIVER_WATER_SHADER.contains("diffuse_burley"));
        assert!(RIVER_WATER_SHADER.contains("specular_disabled"));
        assert!(RIVER_WATER_SHADER.contains("hint_depth_texture"));
        assert!(RIVER_WATER_SHADER.contains("water_depth"));
    }
}
