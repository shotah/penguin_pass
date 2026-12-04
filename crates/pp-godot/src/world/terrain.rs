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

const PENGUIN_PASS_HUT_OFFSET_M: f32 = 15.0;
const PENGUIN_PASS_HUT_FOOTPRINT_M: f32 = 5.5;
const PENGUIN_PASS_KM0_VILLAGE_DISTANCE_M: f64 = 45.0;
const PENGUIN_PASS_KM0_VILLAGE_OFFSET_M: f32 = 42.0;
const PENGUIN_PASS_KM0_VILLAGE_FOOTPRINT_M: f32 = 42.0;
const PENGUIN_PASS_KM0_VILLAGE_REVEAL_M: f64 = 8.0;
const PENGUIN_PASS_CREST_STEP_M: f64 = 25.0;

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
vec3 srgb_to_linear(vec3 c) {
    return pow(max(c, vec3(0.0)), vec3(2.2));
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
uniform vec3 layer_color0 : source_color = vec3(0.31, 0.43, 0.21);
uniform vec3 layer_color1 : source_color = vec3(0.18, 0.34, 0.22);
uniform vec3 layer_color2 : source_color = vec3(0.49, 0.53, 0.58);
uniform vec3 layer_color3 : source_color = vec3(0.93, 0.95, 0.96);
uniform vec3 accent_color : source_color = vec3(0.43, 0.55, 0.28);
uniform float textured = 0.0;
uniform float farmland = 0.0;
uniform float desert_mode = 0.0;
uniform vec3 haze_color : source_color = vec3(0.48, 0.60, 0.69);
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform float ridge_haze_start = 320.0;
uniform float ridge_haze_end = 2400.0;
uniform float ridge_haze_strength = 0.34;
uniform float haze_start = 1800.0;
uniform float haze_end = 5600.0;
uniform float snow_cover = 0.0;

void fragment() {
    float macro_broad = noise(world_pos.xz * 0.009);
    float macro_mid = noise(world_pos.xz * 0.036 + vec2(17.3, 9.1));
    float patch_t = macro_broad * 0.55 + macro_mid * 0.45;
    float steep = clamp(1.0 - world_normal.y, 0.0, 1.0);

    vec4 w = COLOR;
    float w_sum = max(w.r + w.g + w.b + w.a, 0.001);
    vec4 wn = w / w_sum;
    vec3 weighted = layer_color0 * wn.r
        + layer_color1 * wn.g
        + layer_color2 * wn.b
        + layer_color3 * wn.a;
    vec3 direct = srgb_to_linear(COLOR.rgb);
    vec3 base = mix(direct, weighted, textured);

    float snow_mask = wn.a * textured;
    if (desert_mode > 0.5) {
        float strata = smoothstep(0.28, 0.72, fract(world_pos.y * 0.16 + macro_broad * 1.4));
        vec3 sandstone = mix(layer_color1, accent_color, strata * 0.78 + 0.14);
        float cliff_t = smoothstep(0.12, 0.44, steep) * textured;
        base = mix(base, sandstone, cliff_t * 0.72);
        float drift = smoothstep(0.24, 0.76, patch_t);
        base *= mix(vec3(0.92, 0.91, 0.94), vec3(1.08, 1.03, 0.94), drift);
    } else if (farmland < 0.5) {
        float meadow_sun = smoothstep(0.26, 0.76, patch_t) * (1.0 - smoothstep(0.18, 0.42, steep));
        base = mix(base, accent_color, meadow_sun * wn.r * textured * 0.82);
        float rock_strata = smoothstep(0.28, 0.72, fract(world_pos.y * 0.12 + macro_broad * 1.2));
        float rock_mask = smoothstep(0.24, 0.50, steep);
        vec3 rock_shift = mix(vec3(0.90, 0.93, 0.98), vec3(1.06, 1.05, 1.02), rock_strata);
        base *= mix(vec3(1.0), rock_shift, rock_mask * (1.0 - snow_mask));
        vec3 macro_tint = mix(vec3(0.92, 0.95, 1.0), vec3(1.07, 1.04, 0.95), patch_t);
        base *= mix(macro_tint, vec3(1.0), snow_mask * 0.8);
    } else {
        vec3 macro_tint = mix(vec3(0.94, 0.96, 0.99), vec3(1.05, 1.03, 0.95), patch_t);
        base *= macro_tint;
    }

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
        vec3 plot = srgb_to_linear(vec3(0.84, 0.65, 0.28));
        if (pid > 0.5) plot = srgb_to_linear(vec3(0.77, 0.65, 0.40));
        if (pid > 1.5) plot = srgb_to_linear(vec3(0.36, 0.48, 0.26));
        if (pid > 2.5) plot = srgb_to_linear(vec3(0.23, 0.38, 0.21));
        float ns = mod(col + row, 2.0);
        float coord = ns < 1.0 ? cell.x : cell.y;
        plot *= 1.0 + sin(coord * 0.35) * 0.03;
        float edge = min(min(cell.x, cell_x - cell.x), min(cell.y, cell_z - cell.y));
        float border = smoothstep(3.2, 0.8, edge);
        plot = mix(plot * 0.84, plot, border);
        base = mix(base, plot * mix(vec3(0.96), vec3(1.04), patch_t), 0.72);
    }

    float weather_snow = clamp(snow_cover, 0.0, 1.0) * (1.0 - desert_mode)
        * smoothstep(0.30, 0.72, world_normal.y + (patch_t - 0.5) * 0.28);
    vec3 weather_snow_col = mix(srgb_to_linear(vec3(0.84, 0.89, 0.94)), layer_color3, 0.55);
    base = mix(base, weather_snow_col, weather_snow * 0.86);
    snow_mask = max(snow_mask, weather_snow * 0.85);

    float dist = length(VERTEX);
    float ridge_t = smoothstep(ridge_haze_start, ridge_haze_end, dist);
    float far_t = smoothstep(haze_start, haze_end, dist);
    vec3 graded = mix(base, haze_color, ridge_t * ridge_haze_strength);
    ALBEDO = mix(graded, horizon_color, far_t);
    ROUGHNESS = mix(0.98, 0.94, snow_mask);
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
    for name in [
        "haze_color",
        "horizon_color",
        "ridge_haze_start",
        "ridge_haze_end",
        "ridge_haze_strength",
        "haze_start",
        "haze_end",
        "snow_cover",
    ] {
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
    pub pitch_rad: f32,
    pub floor_y: f32,
    pub flow_x: f32,
    pub flow_z: f32,
    pub flow_yaw: f32,
    pub half_length_m: f32,
    pub length_m: f32,
    pub drop_m: f32,
}

/// Tall multi-arch viaduct vs low valley [`pp_bridge`].
#[must_use]
pub(crate) fn is_viaduct_crossing(length_m: f32, drop_m: f32) -> bool {
    length_m >= 26.0 || drop_m >= 12.0
}

/// Road centre, deck floor, and terrain-driven flow direction for one crossing.
#[must_use]
pub(crate) fn crossing_span(
    course: &Course,
    crossing: &Crossing,
    field: &Field,
) -> Option<CrossingSpan> {
    let start = course.crossing_travel_start(crossing);
    let end = start + crossing.length_m;
    let mid = start + crossing.length_m * 0.5;
    let start_pos = course.position_at(start);
    let end_pos = course.position_at(end);
    let pos = [
        (start_pos[0] + end_pos[0]) * 0.5,
        (start_pos[1] + end_pos[1]) * 0.5,
        (start_pos[2] + end_pos[2]) * 0.5,
    ];
    let mut dir_x = end_pos[0] - start_pos[0];
    let mut dir_z = end_pos[2] - start_pos[2];
    let horiz = (dir_x * dir_x + dir_z * dir_z).sqrt();
    if horiz < 1.0e-4 {
        return None;
    }
    dir_x /= horiz;
    dir_z /= horiz;
    let pitch_rad = (end_pos[1] - start_pos[1]).atan2(horiz);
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
        pitch_rad,
        floor_y,
        flow_x,
        flow_z,
        flow_yaw,
        half_length_m: (crossing.length_m * 0.5) as f32,
        length_m: crossing.length_m as f32,
        drop_m: crossing.drop_m as f32,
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
        let viaduct = is_viaduct_crossing(span.length_m, span.drop_m);
        notches.push(GroundNotch {
            x: span.pos[0],
            z: span.pos[2],
            dir_x: span.dir_x,
            dir_z: span.dir_z,
            half_length_m: span.half_length_m,
            half_width_m: if viaduct { 28.0 } else { 8.4 },
            floor_y: if viaduct {
                span.floor_y - 1.5 - span.half_length_m * span.pitch_rad.sin().abs()
            } else {
                span.floor_y - 0.04
            },
            side_blend_m: if viaduct { 14.0 } else { 3.8 },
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
        if is_viaduct_crossing(span.length_m, span.drop_m) {
            continue;
        }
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
    if is_viaduct_crossing(span.length_m, span.drop_m) {
        return [-16.0_f32, -8.0, 0.0, 8.0, 16.0]
            .into_iter()
            .map(|along_m| ("pp_creek", flow_offset(span, along_m, 0.0), span.flow_yaw))
            .collect();
    }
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

/// Highest along-track distance on Penguin Pass (pass saddle crest).
#[must_use]
pub(crate) fn penguin_pass_crest_distance_m(course: &Course) -> f64 {
    let length = course.length_m();
    let mut best_d = 0.0;
    let mut best_e = f32::MIN;
    let mut d = 0.0;
    while d <= length {
        let elev = course.elevation_at(d);
        if elev > best_e {
            best_e = elev;
            best_d = d;
        }
        d += PENGUIN_PASS_CREST_STEP_M;
    }
    best_d
}

struct RoadsideLandmark<'a> {
    id: &'a str,
    distance_m: f64,
    offset_m: f32,
    footprint_m: f32,
    reveal_m: f64,
    site: SiteKind,
    parallel_to_road: bool,
}

fn landmark_beside_road(
    course: &Course,
    field: &Field,
    spec: RoadsideLandmark<'_>,
) -> Option<PlacedLandmark> {
    let pos = course.position_at(spec.distance_m);
    let tangent = course.tangent_at(spec.distance_m);
    let mut tx = tangent[0];
    let mut tz = tangent[2];
    let len = (tx * tx + tz * tz).sqrt();
    if len < 1.0e-4 {
        return None;
    }
    tx /= len;
    tz /= len;
    let x = pos[0] + tz * spec.offset_m;
    let z = pos[2] - tx * spec.offset_m;
    let ground_y = field.height(x, z);
    let yaw = if spec.parallel_to_road {
        // Align the village lane parallel to the road so church & chalets never project across asphalt.
        (-tx).atan2(-tz)
    } else {
        let face_x = -tz;
        let face_z = tx;
        (-face_x).atan2(-face_z)
    };
    let reveal = course.position_at(spec.reveal_m);
    Some(PlacedLandmark {
        id: spec.id.to_owned(),
        x,
        z,
        ground_y,
        yaw,
        distance_m: spec.distance_m,
        site: spec.site,
        pad: None,
        footprint_m: spec.footprint_m,
        reveal_x: reveal[0],
        reveal_z: reveal[2],
        reveal_m: spec.reveal_m,
    })
}

/// Scatter footprint and checksum hook for the Penguin Pass alpine hut.
#[must_use]
pub(crate) fn penguin_pass_hut_landmark(course: &Course, field: &Field) -> Option<PlacedLandmark> {
    if course.name() != "Penguin Pass" {
        return None;
    }
    let crest_m = penguin_pass_crest_distance_m(course);
    let reveal_m = (crest_m - 55.0).max(0.0);
    landmark_beside_road(
        course,
        field,
        RoadsideLandmark {
            id: "hut",
            distance_m: crest_m,
            offset_m: PENGUIN_PASS_HUT_OFFSET_M,
            footprint_m: PENGUIN_PASS_HUT_FOOTPRINT_M,
            reveal_m,
            site: SiteKind::Summit,
            parallel_to_road: false,
        },
    )
}

/// Km 0 valley village beside the start straight on Penguin Pass.
#[must_use]
pub(crate) fn penguin_pass_km0_village_landmark(
    course: &Course,
    field: &Field,
) -> Option<PlacedLandmark> {
    if course.name() != "Penguin Pass" {
        return None;
    }
    landmark_beside_road(
        course,
        field,
        RoadsideLandmark {
            id: "village",
            distance_m: PENGUIN_PASS_KM0_VILLAGE_DISTANCE_M,
            offset_m: PENGUIN_PASS_KM0_VILLAGE_OFFSET_M,
            footprint_m: PENGUIN_PASS_KM0_VILLAGE_FOOTPRINT_M,
            reveal_m: PENGUIN_PASS_KM0_VILLAGE_REVEAL_M,
            site: SiteKind::Straight,
            parallel_to_road: true,
        },
    )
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
    material.set_shader_parameter("haze_color", &rgb(theme.fog.color).to_variant());
    material.set_shader_parameter("horizon_color", &rgb(theme.sky.horizon).to_variant());
    for index in 0..4 {
        let color = theme
            .ground
            .get(index)
            .or_else(|| theme.ground.last())
            .map(|layer| layer.color)
            .unwrap_or([0.5, 0.5, 0.5]);
        material.set_shader_parameter(&format!("layer_color{index}"), &rgb(color).to_variant());
    }
    let accent = match theme.name.as_str() {
        "desert" => [0.83, 0.59, 0.36],
        "farmland" => [0.23, 0.38, 0.21],
        _ => [0.43, 0.55, 0.28],
    };
    material.set_shader_parameter("accent_color", &rgb(accent).to_variant());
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
    material.set_shader_parameter(
        "desert_mode",
        &(if theme.name == "desert" {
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

#[cfg(test)]
mod crossing_tests {
    use super::*;
    use pp_course::Course;

    #[test]
    fn viaduct_thresholds() {
        assert!(!is_viaduct_crossing(11.6, 2.15));
        assert!(!is_viaduct_crossing(25.9, 11.9));
        assert!(is_viaduct_crossing(26.0, 2.0));
        assert!(is_viaduct_crossing(11.6, 12.0));
        assert!(is_viaduct_crossing(44.0, 28.0));
    }

    #[test]
    fn bridge_notch_stays_narrow() {
        let course = Course::penguin_pass();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position.x, s.position.y, s.position.z])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.use_relief(pp_view::theme::Theme::builtin().relief.clone(), 0);
        let notches = notches_for_crossings(&course, &field);
        assert_eq!(notches.len(), 4);
        assert!((notches[0].half_width_m - 8.4).abs() < 0.01);
        assert!((notches[0].side_blend_m - 3.8).abs() < 0.01);
        for viaduct in &notches[1..] {
            assert!((viaduct.half_width_m - 28.0).abs() < 0.01);
            assert!((viaduct.side_blend_m - 14.0).abs() < 0.01);
        }
    }

    #[test]
    fn viaduct_water_chain_along_gorge_floor() {
        let span = CrossingSpan {
            mid_m: 100.0,
            pos: [0.0, 50.0, 0.0],
            dir_x: 0.0,
            dir_z: 1.0,
            floor_y: 20.0,
            flow_x: 1.0,
            flow_z: 0.0,
            flow_yaw: 0.0,
            half_length_m: 22.0,
            length_m: 44.0,
            drop_m: 26.0,
            pitch_rad: 0.0,
        };
        let water = crossing_water_pieces(&span);
        assert_eq!(water.len(), 5);
        assert!(water.iter().all(|(id, _, _)| *id == "pp_creek"));
        let creek = crossing_water_pieces(&CrossingSpan {
            length_m: 11.6,
            drop_m: 2.15,
            ..span
        });
        assert_eq!(creek.len(), 3);
        assert_eq!(creek[0].0, "pp_creek_tunnel");
    }
}
