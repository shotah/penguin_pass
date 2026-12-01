//! Chunked heightfield. Near-road chunks are finer than the hills behind them.
//!
//! Each chunk is a function of its coordinates, the course samples, and the
//! theme seed. Chunks do not read each other's meshes.

use crate::assets::Catalog;
use crate::road::CenterSample;
use crate::theme::{Theme, rgb};
use godot::classes::base_material_3d::Flags;
use godot::classes::{MeshInstance3D, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, Crossing, PathSample};
pub use pp_world::Field;
use pp_world::{GroundNotch, GroundPlan, PlacedLandmark, PlannedChunk, SiteKind};

const PENGUIN_PASS_HUT_DISTANCE_M: f64 = 170.0;
const PENGUIN_PASS_HUT_REVEAL_M: f64 = 130.0;
const PENGUIN_PASS_HUT_OFFSET_M: f32 = 10.0;
const PENGUIN_PASS_HUT_FOOTPRINT_M: f32 = 5.5;

pub(crate) const TERRAIN_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_disabled;

varying vec3 world_pos;
varying vec3 world_normal;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    world_normal = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
}

uniform sampler2D layer0 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer1 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer2 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer3 : source_color, repeat_enable, filter_linear_mipmap;
uniform float tile0 = 4.0;
uniform float tile1 = 4.0;
uniform float tile2 = 6.0;
uniform float tile3 = 8.0;
uniform float textured = 0.0;
uniform float farmland = 0.0;
uniform vec3 haze_color = vec3(0.62, 0.74, 0.86);
uniform float haze_start = 600.0;
uniform float haze_end = 7000.0;

vec3 triplanar(sampler2D tex, float tile) {
    vec3 n = abs(world_normal);
    n /= max(n.x + n.y + n.z, 0.001);
    vec3 x = texture(tex, world_pos.zy / tile).rgb;
    vec3 y = texture(tex, world_pos.xz / tile).rgb;
    vec3 z = texture(tex, world_pos.xy / tile).rgb;
    return x * n.x + y * n.y + z * n.z;
}

void fragment() {
    float fine = noise(world_pos.xz * 0.09);
    float macro = noise(world_pos.xz * 0.012);
    vec3 tint = mix(vec3(0.94, 0.97, 0.93), vec3(1.04, 1.0, 0.96), macro);
    tint *= mix(0.92, 1.06, fine);
    vec3 procedural = COLOR.rgb * tint;
    vec4 w = COLOR;
    vec3 snow = mix(triplanar(layer3, tile3), vec3(0.93, 0.95, 0.97), 0.55);
    vec3 sampled = triplanar(layer0, tile0) * w.r
        + triplanar(layer1, tile1) * w.g
        + triplanar(layer2, tile2) * w.b
        + snow * w.a;
    ALBEDO = mix(procedural, sampled * tint, textured);
    if (farmland > 0.5) {
        float cell_x = 260.0;
        float cell_z = 340.0;
        vec2 xz = world_pos.xz;
        float col = floor((xz.x + 17.3) / cell_x);
        float row = floor((xz.y + 23.7) / cell_z);
        float off_x = hash(vec2(row, 19.0)) * 14.0;
        float off_z = hash(vec2(col, 31.0)) * 14.0;
        vec2 cell = vec2(xz.x - col * cell_x - off_x, xz.y - row * cell_z - off_z);
        float pid = floor(hash(vec2(col, row)) * 4.0);
        vec3 plot = vec3(0.74, 0.58, 0.24);
        if (pid > 0.5) plot = vec3(0.68, 0.59, 0.36);
        if (pid > 1.5) plot = vec3(0.36, 0.27, 0.18);
        if (pid > 2.5) plot = vec3(0.35, 0.48, 0.21);
        float ns = mod(col + row, 2.0);
        float coord = ns < 1.0 ? cell.x : cell.y;
        plot += sin(coord * 0.55) * 0.045;
        float edge = min(min(cell.x, cell_x - cell.x), min(cell.y, cell_z - cell.y));
        float border = smoothstep(3.0, 0.8, edge);
        plot = mix(plot * 0.82, plot, border);
        vec3 grain = mix(vec3(1.0), sampled, textured * 0.65);
        vec3 patch = plot * grain * tint;
        ALBEDO = mix(ALBEDO, patch, 0.70);
    }
    float away = smoothstep(haze_start, haze_end, length(VERTEX));
    ALBEDO = mix(ALBEDO, haze_color, away);
    ROUGHNESS = mix(0.94, 0.78, w.a * textured);
}
"#;

pub(crate) fn emit_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    chunk: &PlannedChunk,
    textured: bool,
    trail: bool,
) -> i32 {
    let (data, tris) = super::bake::build_chunk_mesh(field, theme, chunk, textured, trail);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{}_{}", chunk.cx, chunk.cz));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn copy_haze(into: &mut Gd<ShaderMaterial>, from: &Gd<ShaderMaterial>) {
    for name in ["haze_color", "haze_start", "haze_end"] {
        into.set_shader_parameter(name, &from.get_shader_parameter(name));
    }
}

pub(crate) fn terrain_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(TERRAIN_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    let _keep_vertex_colors = Flags::ALBEDO_FROM_VERTEX_COLOR;
    material
}

pub(crate) fn ground_color_rgba(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> [f32; 4] {
    let c = ground_color(theme, height, slope, breakup, textured, snow_line);
    [c.r, c.g, c.b, c.a]
}

fn ground_color(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> Color {
    let mut weight_sum = 0.0_f32;
    let mut rgb_sum = [0.0_f32; 3];
    let mut weights = [0.0_f32; 4];
    for (index, layer) in theme.ground.iter().enumerate() {
        let altitude_window = if layer.name == "snow" {
            [snow_line, snow_line + 800.0]
        } else {
            layer.altitude
        };
        let altitude = window_weight(height, altitude_window, layer.blend.max(1.0));
        let slope_w = window_weight(slope, layer.slope, layer.blend.max(0.05));
        let mut weight = altitude * slope_w;
        if layer.name == "snow" {
            weight *= smoothstep(0.25, 0.75, breakup * 0.5 + 0.5);
        }
        weight_sum += weight;
        for (channel, sum) in rgb_sum.iter_mut().enumerate() {
            *sum += layer.color[channel] * weight;
        }
        if index < 4 {
            weights[index] = weight;
        }
    }
    if weight_sum < 1.0e-4 {
        return rgb(theme.ground[0].color);
    }
    if textured {
        return Color::from_rgba(
            weights[0] / weight_sum,
            weights[1] / weight_sum,
            weights[2] / weight_sum,
            weights[3] / weight_sum,
        );
    }
    rgb([
        rgb_sum[0] / weight_sum,
        rgb_sum[1] / weight_sum,
        rgb_sum[2] / weight_sum,
    ])
}

fn window_weight(value: f32, window: [f32; 2], blend: f32) -> f32 {
    let enter = smoothstep(window[0] - blend, window[0] + blend * 0.25, value);
    let leave = 1.0 - smoothstep(window[1] - blend * 0.25, window[1] + blend, value);
    enter * leave
}

/// Ribbon samples along a path window, without wrap. `from_m` is clamped to 0.
#[must_use]
pub(crate) fn sample_path_window(
    path: &dyn PathSample,
    from_m: f64,
    to_m: f64,
) -> Vec<CenterSample> {
    let from_m = from_m.max(0.0);
    if !to_m.is_finite() || to_m <= from_m {
        return Vec::new();
    }
    let mut samples = Vec::new();
    let mut distance = from_m;
    while distance < to_m {
        samples.push(sample_at_path(path, distance));
        let here = path.tangent_at(distance);
        let next = path.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    let tail = samples.last().map(|s| s.position);
    let end = sample_at_path(path, to_m);
    if tail.is_none_or(|tail| (tail - end.position).length() > 0.5) {
        samples.push(end);
    }
    samples
}

pub(crate) fn sample_at_path(path: &dyn PathSample, distance_m: f64) -> CenterSample {
    let position = path.position_at(distance_m);
    let tangent = path.tangent_at(distance_m);
    CenterSample {
        distance_m,
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

/// Shared geometry for a bridge crossing: road frame, deck height, and downhill flow.
#[derive(Clone, Copy, Debug)]
pub(crate) struct CrossingSpan {
    pub mid_m: f64,
    pub pos: [f32; 3],
    pub dir_x: f32,
    pub dir_z: f32,
    pub floor_y: f32,
    pub flow_x: f32,
    pub flow_z: f32,
    pub flow_yaw: f32,
    pub half_length_m: f32,
}

/// Road centre, deck floor, and terrain-driven flow direction for one crossing.
#[must_use]
pub(crate) fn crossing_span(
    course: &Course,
    crossing: &Crossing,
    field: &Field,
) -> Option<CrossingSpan> {
    let start = course.crossing_travel_start(crossing);
    let mid = start + crossing.length_m * 0.5;
    let pos = course.position_at(mid);
    let tangent = course.tangent_at(mid);
    let mut dir_x = tangent[0];
    let mut dir_z = tangent[2];
    let len = (dir_x * dir_x + dir_z * dir_z).sqrt();
    if len < 1.0e-4 {
        return None;
    }
    dir_x /= len;
    dir_z /= len;
    let floor_y = pos[1] + 0.08 - crossing.drop_m as f32;
    let left_x = dir_z;
    let left_z = -dir_x;
    let right_x = -dir_z;
    let right_z = dir_x;
    // Sample far enough off-road to stay outside crossing notches and tarn pads.
    let h_left = field.height(pos[0] + left_x * 42.0, pos[2] + left_z * 42.0);
    let h_right = field.height(pos[0] + right_x * 42.0, pos[2] + right_z * 42.0);
    let (flow_x, flow_z) = if h_left >= h_right {
        (right_x, right_z)
    } else {
        (left_x, left_z)
    };
    let flow_yaw = (-flow_x).atan2(-flow_z);
    Some(CrossingSpan {
        mid_m: mid,
        pos,
        dir_x,
        dir_z,
        floor_y,
        flow_x,
        flow_z,
        flow_yaw,
        half_length_m: (crossing.length_m * 0.5) as f32,
    })
}

fn flow_offset(span: &CrossingSpan, along_m: f32, lift_y: f32) -> [f32; 3] {
    [
        span.pos[0] + span.flow_x * along_m,
        span.floor_y + lift_y,
        span.pos[2] + span.flow_z * along_m,
    ]
}

/// Ground cuts under bridge spans, shared by the live build and scatter checksum.
pub(crate) fn apply_crossing_notches(course: &Course, field: &mut Field) {
    field.set_notches(notches_for_crossings(course, field));
}

pub(crate) fn notches_for_crossings(course: &Course, field: &Field) -> Vec<GroundNotch> {
    let mut notches = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        // Clear only the short open channel under the bridge and into each
        // stone culvert mouth (-8.4..+8.4 m); the banks rise naturally over
        // both tunnel vaults with no basin pads or terrain uplift.
        notches.push(GroundNotch {
            x: span.pos[0],
            z: span.pos[2],
            dir_x: span.dir_x,
            dir_z: span.dir_z,
            half_length_m: span.half_length_m,
            half_width_m: 8.4,
            floor_y: span.floor_y - 0.04,
            side_blend_m: 3.8,
        });
    }
    notches
}

/// Scatter exclusions for modular water beside each bridge (no terrain pads).
#[must_use]
pub(crate) fn crossing_water_landmarks(course: &Course, field: &Field) -> Vec<PlacedLandmark> {
    let mut placed = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let reveal = course.position_at(span.mid_m);
        let reveal_x = reveal[0];
        let reveal_z = reveal[2];
        let upstream = flow_offset(&span, -8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_inlet_tunnel".to_owned(),
            x: upstream[0],
            z: upstream[2],
            ground_y: field.height(upstream[0], upstream[2]),
            yaw: span.flow_yaw,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
        let downstream = flow_offset(&span, 8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_outlet_tunnel".to_owned(),
            x: downstream[0],
            z: downstream[2],
            ground_y: field.height(downstream[0], downstream[2]),
            yaw: span.flow_yaw + std::f32::consts::PI,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
    }
    placed
}

/// Snapped modular water props along the downhill flow under one bridge:
/// `pp_creek_tunnel` (hillside inlet) -> `pp_creek` (bridge) -> `pp_creek_tunnel` (meadow outlet).
#[must_use]
pub(crate) fn crossing_water_pieces(span: &CrossingSpan) -> Vec<(&'static str, [f32; 3], f32)> {
    vec![
        (
            "pp_creek_tunnel",
            flow_offset(span, -8.0, 0.0),
            span.flow_yaw,
        ),
        ("pp_creek", flow_offset(span, 0.0, 0.0), span.flow_yaw),
        (
            "pp_creek_tunnel",
            flow_offset(span, 8.0, 0.0),
            span.flow_yaw + std::f32::consts::PI,
        ),
    ]
}

/// Scatter footprint and checksum hook for the Penguin Pass alpine hut.
#[must_use]
pub(crate) fn penguin_pass_hut_landmark(course: &Course, field: &Field) -> Option<PlacedLandmark> {
    if course.name() != "Penguin Pass" {
        return None;
    }
    let pos = course.position_at(PENGUIN_PASS_HUT_DISTANCE_M);
    let tangent = course.tangent_at(PENGUIN_PASS_HUT_DISTANCE_M);
    let mut tx = tangent[0];
    let mut tz = tangent[2];
    let len = (tx * tx + tz * tz).sqrt();
    if len < 1.0e-4 {
        return None;
    }
    tx /= len;
    tz /= len;
    let x = pos[0] + tz * PENGUIN_PASS_HUT_OFFSET_M;
    let z = pos[2] - tx * PENGUIN_PASS_HUT_OFFSET_M;
    let ground_y = field.height(x, z);
    let face_x = -tz;
    let face_z = tx;
    let yaw = (-face_x).atan2(-face_z);
    let reveal = course.position_at(PENGUIN_PASS_HUT_REVEAL_M);
    Some(PlacedLandmark {
        id: "hut".to_owned(),
        x,
        z,
        ground_y,
        yaw,
        distance_m: PENGUIN_PASS_HUT_DISTANCE_M,
        site: SiteKind::Roadside,
        pad: None,
        footprint_m: PENGUIN_PASS_HUT_FOOTPRINT_M,
        reveal_x: reveal[0],
        reveal_z: reveal[2],
        reveal_m: PENGUIN_PASS_HUT_REVEAL_M,
    })
}

/// Sliding window for endless rides: short bake reach and theme snow line.
pub(crate) fn field_from_samples_streaming(
    samples: &[CenterSample],
    theme: &Theme,
    reach_m: f32,
) -> Field {
    let raw: Vec<[f32; 3]> = samples
        .iter()
        .map(|sample| [sample.position.x, sample.position.y, sample.position.z])
        .collect();
    let mut field = Field::new(&raw, theme.seed as i32);
    field.use_relief_reach(theme.relief.clone(), theme.seed, reach_m);
    field.set_snow_line(theme.relief.snow_line_m);
    field
}

pub(crate) fn terrain_material_for(catalog: &Catalog, theme: &Theme) -> (Gd<ShaderMaterial>, bool) {
    let mut material = terrain_material();
    let haze = Vector3::new(theme.fog.color[0], theme.fog.color[1], theme.fog.color[2]);
    material.set_shader_parameter("haze_color", &haze.to_variant());
    let textured = catalog.bind_ground(&mut material, theme);
    material.set_shader_parameter(
        "farmland",
        &(if theme.name == "farmland" {
            1.0_f32
        } else {
            0.0_f32
        })
        .to_variant(),
    );
    (material, textured)
}

pub(crate) fn emit_field_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    cx: i32,
    cz: i32,
    textured: bool,
) -> i32 {
    let (data, tris) = super::bake::build_field_chunk_mesh(field, theme, cx, cz, textured);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{cx}_{cz}"));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn find_planned_chunk(plan: &GroundPlan, cx: i32, cz: i32) -> Option<&PlannedChunk> {
    plan.chunks
        .iter()
        .find(|chunk| chunk.cx == cx && chunk.cz == cz)
}

pub(crate) fn sample_centerline(course: &Course) -> Vec<CenterSample> {
    let length = course.length_m();
    let mut distances = Vec::new();
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        distances.push(start);
        distances.push(start + crossing.length_m);
    }
    let mut distance = 0.0;
    while distance < length {
        distances.push(distance);
        let here = course.tangent_at(distance);
        let next = course.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    distances.sort_by(|left, right| left.partial_cmp(right).unwrap_or(std::cmp::Ordering::Equal));
    distances.dedup_by(|left, right| (*left - *right).abs() < 1.0e-6);
    let mut samples: Vec<CenterSample> = distances
        .into_iter()
        .filter(|&d| d < length)
        .map(|d| sample_at(course, d))
        .collect();
    samples.push(sample_loop_close(course));
    samples
}

/// Travel-direction `(start_m, end_m)` for each crossing. Used to omit ribbon quads.
#[must_use]
pub(crate) fn crossing_travel_spans(course: &Course) -> Vec<(f64, f64)> {
    course
        .crossings()
        .iter()
        .map(|crossing| {
            let start = course.crossing_travel_start(crossing);
            (start, start + crossing.length_m)
        })
        .collect()
}

fn sample_at(course: &Course, distance: f64) -> CenterSample {
    let position = course.position_at(distance);
    let tangent = course.tangent_at(distance);
    CenterSample {
        distance_m: distance,
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

fn sample_loop_close(course: &Course) -> CenterSample {
    let position = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    CenterSample {
        distance_m: course.length_m(),
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

pub(crate) fn detail_noise(x: f32, z: f32) -> f32 {
    let ix = (x * 0.17).floor();
    let iz = (z * 0.17).floor();
    let fx = (x * 0.17).fract();
    let fz = (z * 0.17).fract();
    let h = |a: f32, b: f32| {
        let n = a.to_bits().wrapping_mul(374761393) ^ b.to_bits().wrapping_mul(668265263);
        (n >> 8) as f32 / 16_777_216.0
    };
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uz = fz * fz * (3.0 - 2.0 * fz);
    let a = h(ix, iz);
    let b = h(ix + 1.0, iz);
    let c = h(ix, iz + 1.0);
    let d = h(ix + 1.0, iz + 1.0);
    (a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz) * 2.0 - 1.0
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}
