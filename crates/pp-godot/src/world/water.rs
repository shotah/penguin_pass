//! Godot-owned water surface mesh construction and wet Mobile water shading.
//!
//! `pp-ground` owns terrain carving (`Field::height`) and ground-resolved water
//! elevations. `pp-world-mesh` passes plain [`PreparedRiver`] descriptors off-thread.
//! This module builds the visible Godot `ArrayMesh` surfaces (pure water surface,
//! zero land/bank geometry attached) and binds `river_water.gdshader` during the
//! existing budgeted main-thread staging upload.

use std::collections::HashMap;

use godot::classes::decal::DecalTexture;
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::gpu_particles_3d::TransformAlign;
use godot::classes::image::Format as ImageFormat;
use godot::classes::particle_process_material::{EmissionShape, Parameter};
use godot::classes::{
    ArrayMesh, Decal, GpuParticles3D, Image, ImageTexture, Material, Mesh, MeshInstance3D, Node3D,
    ParticleProcessMaterial, QuadMesh, Shader, ShaderMaterial, Texture2D,
};
use godot::obj::Gd;
use godot::prelude::*;

use crate::mesh_util;
use crate::theme::{Theme, rgb};
use crate::world::bake::{MeshData, PreparedRiver, PreparedWaterKind};

use super::terrain::load_world_shader;

#[cfg(test)]
/// Wet stylized water shader with Mobile DEPTH shoreline bands, foam, animated
/// ripple normals, distance-faded sun glints, and calm shallow refraction.
const RIVER_WATER_SHADER: &str = include_str!("../../../../godot/shaders/river_water.gdshader");
#[cfg(test)]
/// Stylized soft-depth mist and aerated spray shader for waterfall landmarks.
const WATERFALL_SPRAY_SHADER: &str =
    include_str!("../../../../godot/shaders/waterfall_spray.gdshader");

/// Visual layer mask bit reserved for terrain-only water-bank decals (layer 2).
/// Roads, bridges, props, and riders stay on layer 1 so damp decals never touch them.
pub(crate) const BANK_DECAL_CULL_MASK: u32 = 1 << 1;
/// Visual layer mask assigned to terrain chunks (layer 1 standard + layer 2 bank decals).
pub(crate) const TERRAIN_DECAL_RECEIVER_LAYERS: u32 = 1 | BANK_DECAL_CULL_MASK;

/// Target along-stream spacing when smoothing a river ribbon centerline in Godot, metres.
const RIVER_RIBBON_SAMPLE_M: f32 = 3.0;
/// Small hidden lateral tuck under carved earth banks so coarse terrain triangles
/// never open a sky seam along the cut bank, metres.
pub(crate) const RIVER_HIDDEN_TUCK_M: f32 = 0.85;
/// Target grid cell size for a flat valley water-table plane, metres.
const WATER_TABLE_CELL_M: f32 = 24.0;

/// Vertical span of a damp bank decal box (`[water_y - 0.75, water_y + 1.25]`), metres.
const BANK_DECAL_HEIGHT_M: f32 = 2.00;
/// Vertical offset of the decal box centre above `water_y`, metres.
const BANK_DECAL_CENTER_Y_OFFSET_M: f32 = 0.25;
/// Lateral reach beyond each river ribbon bank edge so sloped cutbanks catch the damp collar, metres.
const RIBBON_DECAL_BANK_REACH_M: f32 = 6.0;
/// Target segment length for sloped river ribbon damp bank decals, metres.
const RIBBON_DECAL_STEP_M: f32 = 38.0;
/// Minimum segment length when splitting around a sharp creek bend, metres.
const RIBBON_DECAL_MIN_STEP_M: f32 = 20.0;
/// Along-stream feather overlap between consecutive ribbon decals, metres.
const RIBBON_DECAL_OVERLAP_M: f32 = 5.0;
/// Terrain chunk cell size used to guard Godot Mobile's 8-decals-per-surface budget, metres.
const TERRAIN_CHUNK_SPAN_M: f32 = 128.0;
/// Hard cap on ribbon bank decals overlapping any single terrain chunk surface
/// (leaves headroom under Mobile's 8-per-surface limit even beside a water-table decal).
const MAX_RIBBON_DECALS_PER_CHUNK: u8 = 6;
/// Procedural damp-bank texture resolution for water tables and ribbon segments, pixels.
const WATER_TABLE_DECAL_TEX_PX: u32 = 256;
const RIBBON_DECAL_TEX_PX: u32 = 128;

pub(crate) fn river_water_material(theme: &Theme) -> Gd<ShaderMaterial> {
    let shader = load_world_shader("river_water.gdshader");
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
    attach_bank_decals(&mut node.clone().upcast::<Node3D>(), &river.kind, theme);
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

#[derive(Clone, Copy, Debug)]
struct BankDecalPlan {
    center: [f32; 3],
    size: [f32; 3],
    pitch: f32,
    yaw: f32,
    is_water_table: bool,
}

fn bank_decal_chunk_bounds(plan: &BankDecalPlan) -> (i32, i32, i32, i32) {
    let cos_y = plan.yaw.cos().abs();
    let sin_y = plan.yaw.sin().abs();
    let half_x = 0.5 * (plan.size[0] * cos_y + plan.size[2] * sin_y);
    let half_z = 0.5 * (plan.size[0] * sin_y + plan.size[2] * cos_y);
    let min_cx = ((plan.center[0] - half_x) / TERRAIN_CHUNK_SPAN_M).floor() as i32;
    let max_cx = ((plan.center[0] + half_x) / TERRAIN_CHUNK_SPAN_M).floor() as i32;
    let min_cz = ((plan.center[2] - half_z) / TERRAIN_CHUNK_SPAN_M).floor() as i32;
    let max_cz = ((plan.center[2] + half_z) / TERRAIN_CHUNK_SPAN_M).floor() as i32;
    (min_cx, max_cx, min_cz, max_cz)
}

fn chunk_budget_allows(counts: &HashMap<(i32, i32), u8>, plan: &BankDecalPlan, cap: u8) -> bool {
    let (min_cx, max_cx, min_cz, max_cz) = bank_decal_chunk_bounds(plan);
    for cz in min_cz..=max_cz {
        for cx in min_cx..=max_cx {
            if counts.get(&(cx, cz)).copied().unwrap_or(0) >= cap {
                return false;
            }
        }
    }
    true
}

fn chunk_budget_record(counts: &mut HashMap<(i32, i32), u8>, plan: &BankDecalPlan) {
    let (min_cx, max_cx, min_cz, max_cz) = bank_decal_chunk_bounds(plan);
    for cz in min_cz..=max_cz {
        for cx in min_cx..=max_cx {
            *counts.entry((cx, cz)).or_insert(0) += 1;
        }
    }
}

/// Plan Mobile-safe damp-bank `Decal` boxes for a prepared water surface.
///
/// A flat valley `WaterTable` emits one seamless shoreline collar decal (1 per
/// terrain chunk surface). A sloped `Ribbon` emits a compact chain of oriented
/// decals along the centerline, strictly capped below Godot Mobile's 8-per-surface
/// decal limit.
fn plan_bank_decals(kind: &PreparedWaterKind) -> Vec<BankDecalPlan> {
    match kind {
        PreparedWaterKind::WaterTable {
            water_y, bounds_xz, ..
        } => {
            let [min_x, max_x, min_z, max_z] = *bounds_xz;
            if !(min_x.is_finite()
                && max_x.is_finite()
                && min_z.is_finite()
                && max_z.is_finite()
                && max_x > min_x
                && max_z > min_z)
            {
                return Vec::new();
            }
            vec![BankDecalPlan {
                center: [
                    0.5 * (min_x + max_x),
                    *water_y + BANK_DECAL_CENTER_Y_OFFSET_M,
                    0.5 * (min_z + max_z),
                ],
                size: [max_x - min_x, BANK_DECAL_HEIGHT_M, max_z - min_z],
                pitch: 0.0,
                yaw: 0.0,
                is_water_table: true,
            }]
        }
        PreparedWaterKind::Ribbon {
            width_m,
            centerline,
        } => plan_ribbon_bank_decals(*width_m, centerline),
    }
}

fn plan_ribbon_bank_decals(width_m: f32, centerline: &[[f32; 3]]) -> Vec<BankDecalPlan> {
    let smoothed = resample_river_centerline(centerline);
    if smoothed.len() < 2 {
        return Vec::new();
    }
    let decal_width = width_m + 2.0 * RIBBON_DECAL_BANK_REACH_M;
    let mut plans = Vec::new();
    let mut chunk_counts: HashMap<(i32, i32), u8> = HashMap::new();

    let mut seg_start = 0usize;
    while seg_start + 1 < smoothed.len() {
        let p_start = smoothed[seg_start];
        let mut seg_end = seg_start + 1;
        let mut accum_m = 0.0_f32;
        let mut init_dir: Option<[f32; 2]> = None;

        while seg_end < smoothed.len() {
            let prev = smoothed[seg_end - 1];
            let curr = smoothed[seg_end];
            let dx = curr[0] - prev[0];
            let dz = curr[2] - prev[2];
            let step = dx.hypot(dz);
            accum_m += step;
            if step > 1.0e-3 {
                let dir = [dx / step, dz / step];
                if let Some(first) = init_dir {
                    let dot = (first[0] * dir[0] + first[1] * dir[1]).clamp(-1.0, 1.0);
                    // Break early on strong creek bends (~28 deg) once past min length.
                    if accum_m >= RIBBON_DECAL_MIN_STEP_M && dot < 0.88 {
                        break;
                    }
                } else {
                    init_dir = Some(dir);
                }
            }
            if accum_m >= RIBBON_DECAL_STEP_M || seg_end + 1 == smoothed.len() {
                break;
            }
            seg_end += 1;
        }

        let p_end = smoothed[seg_end];
        let dx = p_end[0] - p_start[0];
        let dy = p_end[1] - p_start[1];
        let dz = p_end[2] - p_start[2];
        let horiz = dx.hypot(dz);
        if horiz > 1.0 {
            let span_len = (horiz * horiz + dy * dy).sqrt();
            let yaw = (-dx).atan2(-dz);
            let pitch = dy.atan2(horiz).clamp(-0.35, 0.35);
            let plan = BankDecalPlan {
                center: [
                    0.5 * (p_start[0] + p_end[0]),
                    0.5 * (p_start[1] + p_end[1]) + BANK_DECAL_CENTER_Y_OFFSET_M,
                    0.5 * (p_start[2] + p_end[2]),
                ],
                size: [
                    decal_width,
                    BANK_DECAL_HEIGHT_M,
                    span_len + 2.0 * RIBBON_DECAL_OVERLAP_M,
                ],
                pitch,
                yaw,
                is_water_table: false,
            };
            if chunk_budget_allows(&chunk_counts, &plan, MAX_RIBBON_DECALS_PER_CHUNK) {
                chunk_budget_record(&mut chunk_counts, &plan);
                plans.push(plan);
            }
        }
        seg_start = seg_end;
    }

    plans
}

/// Biome-harmonized damp-earth sRGB colour for wet shoreline bands immediately above
/// the waterline, keeping luminance >= 0.18 sRGB per art-direction guardrails.
fn damp_bank_color(theme: &Theme) -> [f32; 3] {
    match theme.ground_style.as_str() {
        "desert_sand" => [
            (theme.verge_color[0] * 0.54).clamp(0.24, 0.44),
            (theme.verge_color[1] * 0.48).clamp(0.19, 0.35),
            (theme.verge_color[2] * 0.44).clamp(0.14, 0.26),
        ],
        "jungle_canopy" => [0.22, 0.18, 0.14],
        "cinder_ash" => [0.20, 0.21, 0.23],
        "farmland_crops" => [0.23, 0.20, 0.15],
        "coast_strand" => [0.58, 0.49, 0.36],
        "gorge_limestone" => [0.36, 0.35, 0.31],
        "fjord_turf" => [0.40, 0.44, 0.47],
        "vineyard_rows" => [0.34, 0.27, 0.20],
        "salt_playa" => [0.68, 0.61, 0.50],
        "harbour_quay" => [0.38, 0.39, 0.36],
        _ => {
            // Warm-dark damp riverbank earth/silt (R > G > B) so it contrasts naturally
            // against sunlit green alpine meadow without crushing below 0.18 sRGB.
            let verge = theme.verge_color;
            [
                (verge[0] * 0.46).clamp(0.20, 0.30),
                (verge[1] * 0.43).clamp(0.18, 0.27),
                (verge[2] * 0.38).clamp(0.14, 0.22),
            ]
        }
    }
}

fn bank_hash(ix: i32, iy: i32) -> f32 {
    let n = (ix.wrapping_mul(374_761_393))
        .wrapping_add(iy.wrapping_mul(668_265_263))
        .wrapping_mul(1_274_126_177);
    let m = (n ^ (n >> 13)).wrapping_mul(1_103_515_245);
    ((m ^ (m >> 16)) as u32 & 0x00ff_ffff) as f32 / 16_777_215.0
}

fn bank_periodic_noise(u: f32, v: f32, period: i32) -> f32 {
    let x = u * period as f32;
    let y = v * period as f32;
    let ix = x.floor() as i32;
    let iy = y.floor() as i32;
    let fx = x - ix as f32;
    let fy = y - iy as f32;
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uy = fy * fy * (3.0 - 2.0 * fy);
    let x0 = ix.rem_euclid(period);
    let x1 = (ix + 1).rem_euclid(period);
    let y0 = iy.rem_euclid(period);
    let y1 = (iy + 1).rem_euclid(period);
    let a = bank_hash(x0, y0);
    let b = bank_hash(x1, y0);
    let c = bank_hash(x0, y1);
    let d = bank_hash(x1, y1);
    let ab = a + (b - a) * ux;
    let cd = c + (d - c) * ux;
    ab + (cd - ab) * uy
}

fn bank_smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn bank_decal_rgba(px: u32, base_rgb: [f32; 3], is_water_table: bool) -> Vec<u8> {
    let mut data = Vec::with_capacity((px * px * 4) as usize);
    let inv = 1.0 / (px.saturating_sub(1).max(1) as f32);
    for iy in 0..px {
        let v = iy as f32 * inv;
        for ix in 0..px {
            let u = ix as f32 * inv;
            let n_broad = if is_water_table {
                bank_periodic_noise(u, v, 24)
            } else {
                bank_periodic_noise(u, v, 6)
            };
            let n_mid = if is_water_table {
                bank_periodic_noise(u + 0.37, v + 0.19, 56)
            } else {
                bank_periodic_noise(u + 0.37, v + 0.19, 14)
            };
            let mottle = n_broad * 0.62 + n_mid * 0.38;

            // Gentle damp-loam vs cool-moss hue/value variation without noisy grit.
            let tone = 0.88 + mottle * 0.24;
            let moss_shift = (mottle - 0.5) * 0.04;
            let r = (base_rgb[0] * tone - moss_shift * 0.4).clamp(0.14, 0.72);
            let g = (base_rgb[1] * tone + moss_shift * 0.6).clamp(0.15, 0.72);
            let b = (base_rgb[2] * tone - moss_shift * 0.2).clamp(0.12, 0.62);

            let alpha = if is_water_table {
                let border = u.min(1.0 - u).min(v.min(1.0 - v));
                let edge_fade = bank_smoothstep(0.0, 0.025, border);
                edge_fade * (0.76 + mottle * 0.24)
            } else {
                let warp = (mottle - 0.5) * 0.10;
                let u_edge = (u.min(1.0 - u) + warp).max(0.0);
                let u_fade = bank_smoothstep(0.02, 0.22, u_edge);
                let v_edge = v.min(1.0 - v);
                let v_fade = bank_smoothstep(0.0, 0.15, v_edge);
                u_fade * v_fade * (0.78 + mottle * 0.22)
            };

            data.push((r * 255.0).round() as u8);
            data.push((g * 255.0).round() as u8);
            data.push((b * 255.0).round() as u8);
            data.push((alpha.clamp(0.0, 1.0) * 255.0).round() as u8);
        }
    }
    data
}

fn build_bank_decal_texture(theme: &Theme, is_water_table: bool) -> Option<Gd<ImageTexture>> {
    let px = if is_water_table {
        WATER_TABLE_DECAL_TEX_PX
    } else {
        RIBBON_DECAL_TEX_PX
    };
    let bytes = bank_decal_rgba(px, damp_bank_color(theme), is_water_table);
    let mut image = Image::create_from_data(
        px as i32,
        px as i32,
        false,
        ImageFormat::RGBA8,
        &PackedByteArray::from(bytes.as_slice()),
    )?;
    image.generate_mipmaps();
    ImageTexture::create_from_image(&image)
}

/// Attach Mobile damp-bank `Decal` nodes as a `"BankDecals"` child of `River_<id>`,
/// so shoreline decals stream and free automatically with their water surface.
fn attach_bank_decals(river_node: &mut Gd<Node3D>, kind: &PreparedWaterKind, theme: &Theme) {
    let plans = plan_bank_decals(kind);
    if plans.is_empty() {
        return;
    }
    let is_water_table = plans[0].is_water_table;
    let Some(texture) = build_bank_decal_texture(theme, is_water_table) else {
        return;
    };
    let tex_2d = texture.upcast::<Texture2D>();
    let albedo_mix = match theme.ground_style.as_str() {
        "desert_sand" => 0.72_f32,
        "jungle_canopy" => 0.70_f32,
        "cinder_ash" | "coast_strand" | "harbour_quay" => 0.68_f32,
        _ => 0.76_f32,
    };

    let mut group = Node3D::new_alloc();
    group.set_name("BankDecals");
    for (index, plan) in plans.iter().enumerate() {
        let mut decal = Decal::new_alloc();
        decal.set_name(&format!("BankDecal_{index}"));
        decal.set_position(Vector3::new(plan.center[0], plan.center[1], plan.center[2]));
        decal.set_rotation(Vector3::new(plan.pitch, plan.yaw, 0.0));
        decal.set_size(Vector3::new(plan.size[0], plan.size[1], plan.size[2]));
        decal.set_texture(DecalTexture::ALBEDO, &tex_2d);
        decal.set_albedo_mix(albedo_mix);
        decal.set_upper_fade(0.42);
        decal.set_lower_fade(0.35);
        decal.set_normal_fade(0.20);
        decal.set_cull_mask(BANK_DECAL_CULL_MASK);
        if plan.is_water_table {
            decal.set_enable_distance_fade(false);
        } else {
            decal.set_enable_distance_fade(true);
            decal.set_distance_fade_begin(185.0);
            decal.set_distance_fade_length(75.0);
        }
        group.add_child(&decal);
    }
    river_node.add_child(&group);
}

fn waterfall_spray_colors(theme: &Theme) -> (Color, Color) {
    let horizon = theme.sky.horizon;
    let bank = theme.water.bank_color;
    let fog = theme.fog.color;
    let lit = Color::from_rgb(
        (0.94 * 0.88 + horizon[0] * 0.12).clamp(0.84, 0.99),
        (0.97 * 0.88 + horizon[1] * 0.12).clamp(0.86, 0.99),
        (0.99 * 0.88 + horizon[2] * 0.12).clamp(0.88, 1.00),
    );
    let mist_tint = [
        bank[0] * 0.45 + fog[0] * 0.55,
        bank[1] * 0.45 + fog[1] * 0.55,
        bank[2] * 0.45 + fog[2] * 0.55,
    ];
    let shadow = Color::from_rgb(
        (0.86 * 0.70 + mist_tint[0] * 0.30).clamp(0.62, 0.88),
        (0.92 * 0.70 + mist_tint[1] * 0.30).clamp(0.68, 0.92),
        (0.95 * 0.70 + mist_tint[2] * 0.30).clamp(0.72, 0.94),
    );
    (lit, shadow)
}

fn waterfall_spray_material(
    shader: &Gd<Shader>,
    lit: Color,
    shadow: Color,
    mode: i32,
    opacity: f32,
    far_fade: f32,
    soft_depth_m: f32,
) -> Gd<ShaderMaterial> {
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(shader);
    material.set_shader_parameter("lit_color", &lit.to_variant());
    material.set_shader_parameter("shadow_color", &shadow.to_variant());
    material.set_shader_parameter("mode", &mode.to_variant());
    material.set_shader_parameter("opacity", &opacity.to_variant());
    material.set_shader_parameter("near_fade", &2.0_f32.to_variant());
    material.set_shader_parameter("far_fade", &far_fade.to_variant());
    material.set_shader_parameter("soft_depth_m", &soft_depth_m.to_variant());
    // Draw cleanly over water (-1) and prop water (0) without fighting main road (2).
    material.set_render_priority(1);
    material
}

/// Build the single `WaterfallSpray` `GPUParticles3D` emitter family for a `pp_waterfall`
/// prop (`WaterfallMist` billowing from the plunge pool + `WaterfallDroplets` kicking off
/// the cascade chute). Attached as a child of the waterfall mesh so it inherits landmark
/// transform and streams/frees with the landmark window (zero per-chunk spam).
pub(crate) fn build_waterfall_spray(theme: &Theme) -> Gd<Node3D> {
    let mut root = Node3D::new_alloc();
    root.set_name("WaterfallSpray");

    let shader = load_world_shader("waterfall_spray.gdshader");
    let (lit, shadow) = waterfall_spray_colors(theme);

    let mist = build_waterfall_mist_emitter(&shader, lit, shadow);
    let droplets = build_waterfall_droplet_emitter(&shader, lit, shadow);
    root.add_child(&mist);
    root.add_child(&droplets);
    root
}

/// Hidden spray copy so Forward+/Mobile can compile waterfall particle pipelines
/// before a `pp_waterfall` landmark streams in. Leaves the live spray look alone.
pub(crate) fn build_waterfall_spray_warmup(theme: &Theme) -> Gd<Node3D> {
    let mut root = build_waterfall_spray(theme);
    root.set_name("WaterfallSprayWarmup");
    root.set_visible(false);
    for name in ["WaterfallMist", "WaterfallDroplets"] {
        if let Some(mut particles) = root.try_get_node_as::<GpuParticles3D>(name) {
            particles.set_emitting(false);
            particles.set_visible(false);
        }
    }
    root
}

fn build_waterfall_mist_emitter(
    shader: &Gd<Shader>,
    lit: Color,
    shadow: Color,
) -> Gd<GpuParticles3D> {
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(1.0, 1.0));
    let mat = waterfall_spray_material(shader, lit, shadow, 0, 0.44, 230.0, 0.80);
    quad.set_material(&mat.clone().upcast::<Material>());

    let mut process = ParticleProcessMaterial::new_gd();
    process.set_emission_shape(EmissionShape::BOX);
    process.set_emission_box_extents(Vector3::new(2.05, 0.75, 0.90));
    process.set_direction(Vector3::new(0.0, 0.78, -0.62));
    process.set_spread(38.0);
    process.set_flatness(0.0);
    process.set_gravity(Vector3::new(0.0, -0.05, -0.15));
    process.set_param(Parameter::INITIAL_LINEAR_VELOCITY, Vector2::new(1.55, 2.75));
    process.set_param(Parameter::DAMPING, Vector2::new(0.55, 0.95));
    process.set_use_scale_3d(true);
    process.set_scale_3d_min(Vector3::new(2.15, 1.90, 1.0));
    process.set_scale_3d_max(Vector3::new(3.35, 2.85, 1.0));
    process.set_turbulence_enabled(true);
    process.set_turbulence_noise_strength(0.90);
    process.set_turbulence_noise_scale(2.6);
    process.set_turbulence_noise_speed(Vector3::new(0.28, 0.30, 0.28));
    process.set_param(Parameter::TURB_VEL_INFLUENCE, Vector2::new(0.16, 0.28));

    let mut particles = GpuParticles3D::new_alloc();
    particles.set_name("WaterfallMist");
    // Plunge impact & lower cascade chute (glTF X ∈ [-2, +2], Y ≈ 0.6..2.2, Z ≈ -0.45).
    particles.set_position(Vector3::new(0.0, 1.35, -0.45));
    particles.set_amount(44);
    particles.set_lifetime(2.9);
    particles.set_pre_process_time(2.9);
    particles.set_one_shot(false);
    particles.set_explosiveness_ratio(0.0);
    particles.set_randomness_ratio(0.35);
    particles.set_use_local_coordinates(true);
    particles.set_interpolate(true);
    particles.set_transform_align(TransformAlign::DISABLED);
    particles.set_draw_passes(1);
    particles.set_draw_pass_mesh(0, &quad.upcast::<Mesh>());
    particles.set_process_material(&process.upcast::<Material>());
    particles.set_material_override(&mat.upcast::<Material>());
    particles.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    particles.set_visibility_aabb(Aabb::new(
        Vector3::new(-6.5, -2.0, -7.0),
        Vector3::new(13.0, 14.0, 12.0),
    ));
    particles.set_extra_cull_margin(4.0);
    particles.set_emitting(true);
    particles
}

fn build_waterfall_droplet_emitter(
    shader: &Gd<Shader>,
    lit: Color,
    shadow: Color,
) -> Gd<GpuParticles3D> {
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(1.0, 1.0));
    let mat = waterfall_spray_material(shader, lit, shadow, 1, 0.76, 150.0, 0.30);
    quad.set_material(&mat.clone().upcast::<Material>());

    let mut process = ParticleProcessMaterial::new_gd();
    process.set_emission_shape(EmissionShape::BOX);
    process.set_emission_box_extents(Vector3::new(1.85, 1.45, 0.95));
    process.set_direction(Vector3::new(0.0, 0.64, -0.77));
    process.set_spread(42.0);
    process.set_flatness(0.0);
    process.set_gravity(Vector3::new(0.0, -7.2, 0.0));
    process.set_param(Parameter::INITIAL_LINEAR_VELOCITY, Vector2::new(2.50, 4.60));
    process.set_use_scale_3d(true);
    process.set_scale_3d_min(Vector3::new(0.20, 0.20, 1.0));
    process.set_scale_3d_max(Vector3::new(0.40, 0.40, 1.0));

    let mut particles = GpuParticles3D::new_alloc();
    particles.set_name("WaterfallDroplets");
    // Mid-cliff rock shelf bounce down to plunge pool impact.
    particles.set_position(Vector3::new(0.0, 2.05, 0.25));
    particles.set_amount(64);
    particles.set_lifetime(0.95);
    particles.set_pre_process_time(1.0);
    particles.set_one_shot(false);
    particles.set_explosiveness_ratio(0.0);
    particles.set_randomness_ratio(0.40);
    particles.set_use_local_coordinates(true);
    particles.set_interpolate(true);
    particles.set_transform_align(TransformAlign::DISABLED);
    particles.set_draw_passes(1);
    particles.set_draw_pass_mesh(0, &quad.upcast::<Mesh>());
    particles.set_process_material(&process.upcast::<Material>());
    particles.set_material_override(&mat.upcast::<Material>());
    particles.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    particles.set_visibility_aabb(Aabb::new(
        Vector3::new(-5.5, -2.5, -6.0),
        Vector3::new(11.0, 9.5, 10.0),
    ));
    particles.set_extra_cull_margin(3.0);
    particles.set_emitting(true);
    particles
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
    fn river_water_shader_uses_wet_mobile_depth_contract() {
        assert!(RIVER_WATER_SHADER.contains("diffuse_burley"));
        assert!(RIVER_WATER_SHADER.contains("specular_schlick_ggx"));
        assert!(!RIVER_WATER_SHADER.contains("specular_disabled"));
        assert!(RIVER_WATER_SHADER.contains("hint_depth_texture"));
        assert!(RIVER_WATER_SHADER.contains("water_depth"));
        assert!(RIVER_WATER_SHADER.contains("NORMAL_MAP"));
        assert!(RIVER_WATER_SHADER.contains("ROUGHNESS"));
    }

    #[test]
    fn waterfall_spray_shader_uses_soft_mobile_particle_contract() {
        assert!(WATERFALL_SPRAY_SHADER.contains("blend_mix"));
        assert!(WATERFALL_SPRAY_SHADER.contains("depth_draw_never"));
        assert!(WATERFALL_SPRAY_SHADER.contains("hint_depth_texture"));
        assert!(WATERFALL_SPRAY_SHADER.contains("INSTANCE_CUSTOM"));
        assert!(WATERFALL_SPRAY_SHADER.contains("soft_depth"));
    }

    #[test]
    fn bank_decals_stay_within_mobile_per_surface_budget_and_terrain_layer() {
        assert_eq!(BANK_DECAL_CULL_MASK & 1, 0);
        assert_eq!(TERRAIN_DECAL_RECEIVER_LAYERS, 1 | BANK_DECAL_CULL_MASK);

        let table = PreparedWaterKind::WaterTable {
            water_y: -2.4,
            bounds_xz: [-400.0, 400.0, -500.0, 500.0],
            flow_dir: [1.0, 0.0],
        };
        let table_plans = plan_bank_decals(&table);
        assert_eq!(table_plans.len(), 1);
        assert!(table_plans[0].is_water_table);
        assert!((table_plans[0].center[1] - (-2.4 + BANK_DECAL_CENTER_Y_OFFSET_M)).abs() < 1.0e-5);

        // Dense meandering creek inside a single 128 m chunk must stay strictly <= 8/surface.
        let mut meander = Vec::new();
        for i in 0..24 {
            let t = i as f32 * 0.45;
            meander.push([
                20.0 + (t * 2.0).sin() * 32.0,
                4.0 - i as f32 * 0.05,
                10.0 + i as f32 * 5.0,
            ]);
        }
        let ribbon = PreparedWaterKind::Ribbon {
            width_m: 12.0,
            centerline: meander,
        };
        let ribbon_plans = plan_bank_decals(&ribbon);
        assert!(!ribbon_plans.is_empty());
        let mut counts = HashMap::new();
        for plan in &ribbon_plans {
            chunk_budget_record(&mut counts, plan);
        }
        let max_per_chunk = counts.values().copied().max().unwrap_or(0);
        assert!(
            max_per_chunk <= MAX_RIBBON_DECALS_PER_CHUNK,
            "ribbon bank decals exceeded Mobile 8/surface limit: {max_per_chunk}"
        );
    }
}
