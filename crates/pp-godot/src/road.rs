//! Flat road ribbon. Phase 2 feeds it the course centerline; phase 1 uses a straight line.

use godot::classes::{ArrayMesh, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;

/// One centerline sample. `tangent` need not be unit length.
pub struct CenterSample {
    /// Forward centreline distance in metres.
    pub distance_m: f64,
    /// Center of the road, in meters.
    pub position: Vector3,
    /// Direction of travel.
    pub tangent: Vector3,
}

/// Full ribbon width in meters: 4.8 m of asphalt plus shoulders.
pub const RIBBON_WIDTH_M: f32 = 7.2;

/// Gravel and dirt bed on a trail course, at its widest reference.
pub const TRAIL_WIDTH_M: f32 = 1.65;

/// Crown height at the trail centre (metres below the ribbon crown sample).
/// Zero keeps the rideable tread flat with a gentle crown instead of a concave V-rut.
pub const TRAIL_CENTER_DROP_M: f32 = 0.0;

/// Full mesh strip from bank top to bank top (metres right of centre).
pub const TRAIL_STRIP_WIDTH_M: f32 = 2.475;

/// Symmetric vertical drops (metres below the trail crown) across the 9-vertex
/// trail cross-section: outer skirt buried below the sunk terrain, soft shoulder,
/// nearly flat gently-crowned rideable tread.
pub(crate) const TRAIL_CROSS_DROPS: [f32; 9] = [
    0.16,                // -(left_half + skirt): buried 4 cm below the -0.12 m sunk grass bed
    0.07,                // -(left_half + shoulder): soft gravel edge sloping into grass
    0.02,                // -left_half: outer edge of rideable tread
    0.005,               // -left_half * 0.5: flat rideable tread
    TRAIL_CENTER_DROP_M, // 0.0: gentle 2 cm crown at centre (zero V-seam)
    0.005,               // +right_half * 0.5: flat rideable tread
    0.02,                // +right_half: outer edge of rideable tread
    0.07,                // +(right_half + shoulder): soft gravel edge sloping into grass
    0.16,                // +(right_half + skirt): buried 4 cm below the -0.12 m sunk grass bed
];

/// Cross-section: (lateral metres right of centre, drop below side-dirt height).
pub(crate) const TRAIL_CROSS: [(f32, f32); 9] = [
    (-0.94, TRAIL_CROSS_DROPS[0]),
    (-0.78, TRAIL_CROSS_DROPS[1]),
    (-0.64, TRAIL_CROSS_DROPS[2]),
    (-0.32, TRAIL_CROSS_DROPS[3]),
    (0.0, TRAIL_CROSS_DROPS[4]),
    (0.32, TRAIL_CROSS_DROPS[5]),
    (0.64, TRAIL_CROSS_DROPS[6]),
    (0.78, TRAIL_CROSS_DROPS[7]),
    (0.94, TRAIL_CROSS_DROPS[8]),
];

/// Do not stitch ribbon quads when successive centre samples are farther apart than this.
pub const SAMPLE_GAP_M: f32 = 3.0;

/// 9-vertex branch spur cross-section sharing the main road's exact `u` fractions.
///
/// Five flat carriageway vertices (`u = 1/6 .. 5/6`, `drop = 0.0 m`) subdivide wide
/// flared junction mouths so oblique triangles never bridge above a banked main-road
/// edge and cross-slopes hug the terrain cleanly. Outer skirts drop `0.28 m` to bury
/// `22 cm` into `field.height(x, z)` with zero floating edges.
pub(crate) const BRANCH_CROSS_SECTION: [(f32, f32); 9] = [
    (0.0, 0.28),
    (0.95 / 9.0, 0.12),
    (1.5 / 9.0, 0.0),
    (3.0 / 9.0, 0.0),
    (4.5 / 9.0, 0.0),
    (6.0 / 9.0, 0.0),
    (7.5 / 9.0, 0.0),
    (8.05 / 9.0, 0.12),
    (1.0, 0.28),
];

/// Nominal terrain-hugging lift of a branch spur carriageway above `field.height(x, z)`, metres.
pub(crate) const BRANCH_TERRAIN_LIFT_M: f32 = 0.06;
/// Hard minimum distance from the main road centreline for any branch spur vertex or triangle, metres.
/// Keeps branch geometry strictly outside the 4.8 m paved black asphalt carriageway.
pub(crate) const BRANCH_MAIN_EDGE_MIN_M: f32 = 2.25;
/// Exact distance from the main road centreline where the branch spur's leading edge starts,
/// tucked cleanly underneath the outer half of the main road's white edge stripe (`2.16..2.34 m`).
pub(crate) const BRANCH_EDGE_START_M: f32 = 2.32;
/// Spur distance over which the curved T/Y apron flare eases to nominal width, metres.
pub(crate) const BRANCH_FLARE_SPAN_M: f32 = 7.0;
/// Extra ribbon width added to each side at `s = 0` for the curved T/Y junction apron, metres.
pub(crate) const BRANCH_FLARE_SIDE_M: f32 = 1.8;
/// Far-end distance over which the ribbon gently tapers down into the terrain bed, metres.
pub(crate) const BRANCH_TAIL_TAPER_M: f32 = 5.0;
/// Vertical drop applied at the very far tip of the spur, metres.
pub(crate) const BRANCH_TAIL_DROP_M: f32 = 0.25;

/// Paved width. The shader keeps the asphalt inside the middle 4.8 m.
pub const ASPHALT_WIDTH_M: f32 = 4.8;

/// Half-width of the dashed centre line, in metres (`from_center < 0.008`).
pub const CENTER_LINE_HALF_M: f32 = 0.008 * RIBBON_WIDTH_M;

/// Solid edge line, metres from the centre (`from_center` 0.30).
pub const EDGE_LINE_M: f32 = 0.30 * RIBBON_WIDTH_M;

const ROAD_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

uniform sampler2D asphalt_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float asphalt_tile = 3.0;
uniform float gravel_tile = 2.4;
uniform float textured = 0.0;
uniform float snow_cover = 0.0;

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    // 7.2 m ribbon. Asphalt is the middle 4.8 m (from_center < 0.333).
    float shoulder = smoothstep(0.30, 0.36, from_center);
    float side = step(0.5, u);
    float edge_n = vnoise(vec2(along * 0.25, side * 13.7)) * 0.030
        + vnoise(vec2(along * 1.1, side * 29.3 + from_center * 12.0)) * 0.015;
    float verge = smoothstep(0.415, 0.475, from_center + edge_n);
    float grain = hash(floor(vec2(u * 70.0, along * 2.0)));
    float streak = hash(vec2(floor(along * 0.55), floor(u * 12.0)));
    // Albedo is this dark so the ribbon still reads as the climb-chase
    // asphalt once the front face takes the sun. The old values were tuned
    // for a back face that only saw the sky.
    vec3 asphalt = mix(vec3(0.15, 0.15, 0.16), vec3(0.20, 0.195, 0.18), grain);
    asphalt = mix(asphalt, vec3(0.11, 0.11, 0.12), streak * 0.35);
    vec3 gravel = mix(vec3(0.32, 0.27, 0.21), vec3(0.40, 0.34, 0.26), grain);
    vec2 across = vec2((u - 0.5) * 7.2, along);
    vec3 photo_asphalt = texture(asphalt_tex, across / asphalt_tile).rgb * vec3(0.42, 0.42, 0.44);
    vec3 photo_gravel = texture(gravel_tex, across / gravel_tile).rgb * vec3(0.72, 0.68, 0.62);
    asphalt = mix(asphalt, photo_asphalt, textured);
    gravel = mix(gravel, photo_gravel, textured);
    vec3 surface = mix(asphalt, gravel, shoulder);
    vec3 paint = vec3(0.90, 0.90, 0.86);
    float edge = step(0.30, from_center) * step(from_center, 0.325);
    float dash = step(fract(along / 4.2), 0.45);
    float center = step(from_center, 0.008);
    float mark = clamp(edge + dash * center, 0.0, 1.0) * (1.0 - verge);
    ALBEDO = mix(surface, paint, mark);
    ROUGHNESS = mix(0.88, 0.96, shoulder);
    float road_snow_n = vnoise(vec2(along * 0.16, u * 3.5));
    float edge_snow = smoothstep(0.24, 0.36, from_center + (road_snow_n - 0.5) * 0.10);
    float road_snow = clamp(snow_cover, 0.0, 1.0)
        * clamp(shoulder * 0.94 + edge_snow * 0.48, 0.0, 0.92);
    ALBEDO = mix(ALBEDO, vec3(0.66, 0.73, 0.82), road_snow * (1.0 - verge));
    ROUGHNESS = mix(ROUGHNESS, 0.95, road_snow * 0.85);
    ALPHA = 1.0 - verge;
}
"#;

const STYLIZED_ROAD_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

uniform sampler2D surface_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D surface_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float surface_tile = 2.5;
uniform float gravel_tile = 2.8;
uniform float textured = 0.0;
uniform float has_normal = 0.0;
uniform float snow_cover = 0.0;
uniform int road_style = 0;

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    vec2 across = vec2((u - 0.5) * 7.2, along);
    vec2 surf_uv = across / surface_tile;
    vec3 photo_surf = texture(surface_tex, surf_uv).rgb;
    vec3 photo_norm = texture(surface_normal, surf_uv).rgb;
    vec3 gravel_base = mix(vec3(0.32, 0.27, 0.21), vec3(0.40, 0.34, 0.26), hash(floor(across * 0.7)));
    vec3 photo_gravel = texture(gravel_tex, across / gravel_tile).rgb * vec3(0.72, 0.68, 0.62);
    gravel_base = mix(gravel_base, photo_gravel, textured);

    float town_shoulder = smoothstep(0.30, 0.36, from_center);
    float full_shoulder = smoothstep(0.38, 0.43, from_center);
    float shoulder = road_style < 2 ? town_shoulder : full_shoulder;
    float side = step(0.5, u);
    float edge_n = vnoise(vec2(along * 0.25, side * 13.7)) * 0.030
        + vnoise(vec2(along * 1.1, side * 29.3 + from_center * 12.0)) * 0.015;
    float verge = smoothstep(0.415, 0.475, from_center + edge_n);

    if (road_style < 2) {
        float kerb = step(0.315, from_center) * step(from_center, 0.355);
        float joint = step(0.92, fract(along / 1.2 + hash(vec2(floor(along / 1.2), side))));
        vec3 kerb_col = mix(vec3(0.49, 0.53, 0.56), vec3(0.42, 0.46, 0.50), joint);
        vec3 carriage = mix(photo_surf, photo_surf * vec3(0.52, 0.52, 0.54), 1.0 - textured);
        float carriage_w = step(from_center, 0.333);
        vec3 surface_col = mix(gravel_base, carriage, carriage_w);
        surface_col = mix(surface_col, kerb_col, kerb);
        surface_col = mix(surface_col, gravel_base, shoulder);
        ALBEDO = surface_col;
        float norm_depth = road_style == 0 ? 0.55 : 0.48;
        float norm_gate = has_normal * (1.0 - shoulder);
        NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, norm_gate);
        NORMAL_MAP_DEPTH = norm_depth * norm_gate;
        ROUGHNESS = mix(0.90, 0.96, shoulder + kerb * 0.15);
    } else {
        vec3 surface_col = mix(photo_surf * 0.85, photo_surf, textured);
        float track_pos = 0.13;
        float track_w = road_style == 2 ? 0.055 : 0.05;
        float track = exp(-pow((from_center - track_pos) / track_w, 2.0))
            + exp(-pow((from_center + track_pos) / track_w, 2.0));
        track *= 0.22;
        float crown = exp(-pow(from_center / 0.07, 2.0)) * 0.06;
        float edge_light = smoothstep(0.34, 0.42, from_center) * 0.05;
        surface_col = mix(surface_col, surface_col * vec3(0.82, 0.80, 0.76), track);
        surface_col = mix(surface_col, surface_col * vec3(1.04, 1.03, 1.01), crown + edge_light);
        ALBEDO = surface_col;
        float norm_depth = road_style == 2 ? 0.42 : 0.38;
        NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, has_normal);
        NORMAL_MAP_DEPTH = norm_depth * has_normal;
        ROUGHNESS = mix(0.92, 0.97, track + shoulder * 0.2);
    }

    float road_snow_n = vnoise(vec2(along * 0.16, u * 3.5));
    float edge_snow = smoothstep(0.24, 0.36, from_center + (road_snow_n - 0.5) * 0.10);
    float road_snow = clamp(snow_cover, 0.0, 1.0)
        * clamp(shoulder * 0.94 + edge_snow * 0.48, 0.0, 0.92);
    ALBEDO = mix(ALBEDO, vec3(0.66, 0.73, 0.82), road_snow * (1.0 - verge));
    ROUGHNESS = mix(ROUGHNESS, 0.95, road_snow * 0.85);
    ALPHA = 1.0 - verge;
}
"#;

const TRAIL_GRAVEL_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

uniform sampler2D surface_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D surface_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform float surface_tile = 2.0;
uniform float textured = 0.0;
uniform float has_normal = 0.0;
uniform float desert = 0.0;
uniform float snow_cover = 0.0;

const float STRIP_M = 2.475;

void fragment() {
    float across_m = (UV.x - 0.5) * STRIP_M;
    float along = UV.y;
    vec2 surf_uv = vec2(across_m, along) / surface_tile;
    float desert_f = step(0.5, desert);

    float macro = 1.0 + (sin(along * 0.21) * 0.5 + sin(along * 0.09) * 0.5) * 0.05;
    vec3 proc = mix(vec3(0.56, 0.48, 0.37), vec3(0.62, 0.53, 0.42), desert_f);
    proc *= macro;
    proc = mix(proc, proc * vec3(0.94, 0.92, 0.90), hash(floor(surf_uv * 4.0)) * 0.08);

    vec3 photo = texture(surface_tex, surf_uv).rgb;
    vec3 col = mix(proc, photo * macro, step(0.5, textured));

    float centre = exp(-pow(across_m / 0.26, 2.0));
    col = mix(col, col * vec3(0.86, 0.84, 0.82), centre * 0.38);

    if (desert_f > 0.5) {
        vec3 desert_col = col * vec3(1.18, 1.06, 0.88);
        col = mix(col, desert_col, desert_f);
    }

    float edge_t = 1.0 - COLOR.r;
    float side = COLOR.g;
    float edge_n = (vnoise(vec2(along * 0.22, side * 14.1)) - 0.5) * 0.10
        + (vnoise(vec2(along * 0.95, side * 31.7 + edge_t * 6.0)) - 0.5) * 0.05;
    float verge = smoothstep(0.32, 0.92, edge_t + edge_n);
    col = mix(col, col * vec3(0.80, 0.76, 0.70), smoothstep(0.12, 0.62, edge_t) * 0.42);

    vec3 photo_norm = texture(surface_normal, surf_uv).rgb;
    NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, has_normal);
    NORMAL_MAP_DEPTH = mix(0.45, 0.36, desert_f) * has_normal;

    ROUGHNESS = mix(0.97, 0.93, centre + edge_t * 0.12);

    float snow_f = snow_cover * (1.0 - desert_f);
    float snow_n = vnoise(vec2(along * 0.17, side * 8.3));
    float edge_snow = smoothstep(0.18, 0.72, edge_t + (snow_n - 0.5) * 0.14);
    float trail_snow = clamp(snow_f * (edge_snow * 0.88 + (1.0 - centre) * 0.22), 0.0, 0.92);
    col = mix(col, vec3(0.66, 0.73, 0.82), trail_snow * 0.86);
    ROUGHNESS = mix(ROUGHNESS, 0.95, trail_snow * 0.80);

    ALBEDO = col;
    ALPHA = 1.0 - verge;
}
"#;

const TRAIL_DIRT_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

uniform sampler2D surface_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D surface_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform float surface_tile = 2.2;
uniform float textured = 0.0;
uniform float has_normal = 0.0;
uniform float desert = 0.0;
uniform float snow_cover = 0.0;

const float STRIP_M = 2.475;

void fragment() {
    float across_m = (UV.x - 0.5) * STRIP_M;
    float along = UV.y;
    vec2 surf_uv = vec2(across_m, along) / surface_tile;
    float desert_f = step(0.5, desert);

    float macro = 1.0 + (sin(along * 0.19) * 0.5 + sin(along * 0.08) * 0.5) * 0.06;
    vec3 proc_lo = vec3(0.38, 0.28, 0.18);
    vec3 proc_hi = vec3(0.46, 0.34, 0.22);
    vec3 proc = mix(proc_lo, proc_hi, hash(floor(surf_uv * 3.5)));
    proc *= macro;

    vec3 photo = texture(surface_tex, surf_uv).rgb;
    vec3 col = mix(proc, photo * macro, step(0.5, textured));

    float centre = exp(-pow(across_m / 0.24, 2.0));
    col = mix(col, col * vec3(0.84, 0.80, 0.74), centre * 0.42);

    if (desert_f > 0.5) {
        vec3 desert_col = clamp(col * vec3(1.38, 1.18, 0.94) + vec3(0.08, 0.04, 0.01), 0.0, 0.85);
        col = mix(col, desert_col, desert_f);
    }

    float edge_t = 1.0 - COLOR.r;
    float side = COLOR.g;
    float edge_n = (vnoise(vec2(along * 0.24, side * 12.9)) - 0.5) * 0.11
        + (vnoise(vec2(along * 1.02, side * 28.4 + edge_t * 5.0)) - 0.5) * 0.05;
    float verge = smoothstep(0.32, 0.92, edge_t + edge_n);
    col = mix(col, col * vec3(0.78, 0.72, 0.64), smoothstep(0.10, 0.58, edge_t) * 0.40);

    vec3 photo_norm = texture(surface_normal, surf_uv).rgb;
    NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, has_normal);
    NORMAL_MAP_DEPTH = 0.42 * has_normal;

    ROUGHNESS = mix(0.97, 0.94, centre + edge_t * 0.10);

    float snow_f = snow_cover * (1.0 - desert_f);
    float snow_n = vnoise(vec2(along * 0.16, side * 7.1));
    float edge_snow = smoothstep(0.16, 0.70, edge_t + (snow_n - 0.5) * 0.13);
    float trail_snow = clamp(snow_f * (edge_snow * 0.90 + (1.0 - centre) * 0.20), 0.0, 0.90);
    col = mix(col, vec3(0.66, 0.73, 0.82), trail_snow * 0.86);
    ROUGHNESS = mix(ROUGHNESS, 0.94, trail_snow * 0.78);

    ALBEDO = col;
    ALPHA = 1.0 - verge;
}
"#;

const TRAIL_PLANK_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

void fragment() {
    float plank = step(0.5, fract(UV.y * 0.45));
    float grain = hash(floor(vec2(UV.x * 30.0, UV.y * 2.0)));
    vec3 wood = mix(vec3(0.40, 0.29, 0.17), vec3(0.48, 0.36, 0.22), grain);
    wood = mix(wood, vec3(0.34, 0.25, 0.15), plank * 0.12);
    ALBEDO = wood;
    ROUGHNESS = 0.90;
}
"#;

/// Gravel trail bed: full width, no lane paint.
pub fn trail_gravel_material(catalog: &crate::assets::Catalog, desert: bool) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(TRAIL_GRAVEL_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_trail_gravel(&mut material);
    set_trail_desert(&mut material, desert);
    material
}

/// Dirt and duff under trees: full width, no lane paint.
pub fn trail_dirt_material(catalog: &crate::assets::Catalog, desert: bool) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(TRAIL_DIRT_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_trail_duff(&mut material);
    set_trail_desert(&mut material, desert);
    material
}

fn set_trail_desert(material: &mut Gd<ShaderMaterial>, desert: bool) {
    material.set_shader_parameter(
        "desert",
        &(if desert { 1.0_f32 } else { 0.0_f32 }).to_variant(),
    );
}

/// Added to the paved pose (`course_y + 0.06`); tyre contact is the node plus 0.02 m.
#[must_use]
pub fn trail_tyre_lift_m(offset_m: f32) -> f32 {
    pp_view::relief::trail_contact_lift_m(trail_cross_drop_m(offset_m.abs()))
}

/// How far to lower ground under the trail ribbon at this centreline distance.
#[must_use]
pub fn trail_ground_sink_m(distance_m: f32) -> f32 {
    let tread_drop = if distance_m <= 0.86 {
        TRAIL_CENTER_DROP_M
    } else if distance_m < 1.5 {
        TRAIL_CENTER_DROP_M * (1.0 - (distance_m - 0.86) / (1.5 - 0.86))
    } else {
        0.0
    };
    pp_view::relief::trail_ground_sink_m(distance_m, tread_drop, 2.6)
}

fn trail_cross_drop_m(lateral_m: f32) -> f32 {
    let edge = TRAIL_CROSS.last().expect("trail cross-section").0.abs();
    if lateral_m >= edge {
        return 0.12;
    }
    let center = TRAIL_CROSS.len() / 2;
    for idx in center..TRAIL_CROSS.len() - 1 {
        let (l0, d0) = TRAIL_CROSS[idx];
        let (l1, d1) = TRAIL_CROSS[idx + 1];
        let a0 = l0.abs();
        let a1 = l1.abs();
        if lateral_m >= a0 && lateral_m <= a1 {
            let span = a1 - a0;
            let t = if span.abs() < f32::EPSILON {
                0.0
            } else {
                (lateral_m - a0) / span
            };
            return d0 + (d1 - d0) * t;
        }
    }
    TRAIL_CROSS[center].1
}

/// Short bridge decks on trail routes.
pub fn trail_plank_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(TRAIL_PLANK_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn stylized_road_material(
    catalog: &crate::assets::Catalog,
    road_style: i32,
    surface_id: &str,
) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(STYLIZED_ROAD_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_shader_parameter("road_style", &road_style.to_variant());
    catalog.bind_road_surface(&mut material, surface_id);
    material
}

/// Town cobble carriageway with granite kerbs and gravel shoulders.
pub fn road_cobble_material(catalog: &crate::assets::Catalog) -> Gd<ShaderMaterial> {
    stylized_road_material(catalog, 0, "road_cobble")
}

/// Brick-paved town street with kerbs and gravel shoulders.
pub fn road_brick_material(catalog: &crate::assets::Catalog) -> Gd<ShaderMaterial> {
    stylized_road_material(catalog, 1, "road_brick")
}

/// Full-width compacted gravel road with twin wheel tracks.
pub fn road_gravel_material(catalog: &crate::assets::Catalog) -> Gd<ShaderMaterial> {
    stylized_road_material(catalog, 2, "road_gravel")
}

/// Full-width dirt road with organic wheel ruts.
pub fn road_dirt_material(catalog: &crate::assets::Catalog) -> Gd<ShaderMaterial> {
    stylized_road_material(catalog, 3, "road_dirt")
}

/// Asphalt shader with a dashed center line and solid edges.
///
/// `UV.x` runs across the road (0 left, 1 right). `UV.y` is distance in meters.
pub fn road_material(catalog: &crate::assets::Catalog) -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(ROAD_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_road(&mut material);
    material
}

/// Build a ribbon `width_m` wide. The paved carriageway stays flat across its width
/// while the outer gravel shoulders slope down to meet the terrain bed.
/// Re-export for rider/bot tyre contact and chase camera framing.
pub use crate::world::bake::{road_bank_tyre_dy, smoothed_road_bank_rad};

pub fn build_ribbon(
    samples: &[CenterSample],
    width_m: f32,
    course: Option<&pp_course::Course>,
) -> Gd<ArrayMesh> {
    if samples.len() < 2 {
        return ArrayMesh::new_gd();
    }
    let points: Vec<crate::world::bake::CenterPoint> = samples
        .iter()
        .map(|s| crate::world::bake::CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect();
    let data = crate::world::bake::build_road_ribbon_data(&points, width_m, course);
    crate::mesh_util::upload_mesh(&data)
}

/// Build a trail ribbon: tread at `TRAIL_WIDTH_M`, banks out to [`TRAIL_STRIP_WIDTH_M`].
///
/// The two edges move on their own. Straights stay narrower. The outside of a
/// bend pushes out and the inside tucks in, with a lumpy offset so the shape
/// is not a smooth blob.
pub fn build_trail_ribbon(samples: &[CenterSample], width_m: f32) -> Gd<ArrayMesh> {
    if samples.len() < 2 {
        return ArrayMesh::new_gd();
    }
    debug_assert!((width_m - TRAIL_WIDTH_M).abs() < f32::EPSILON);
    let points: Vec<crate::world::bake::CenterPoint> = samples
        .iter()
        .map(|s| crate::world::bake::CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect();
    let data = crate::world::bake::build_trail_ribbon_data(&points, width_m);
    crate::mesh_util::upload_mesh(&data)
}

#[cfg(test)]
fn raw_trail_edges(curvature: f32, distance_m: f32) -> (f32, f32) {
    let corner = (curvature.abs() / 0.035).clamp(0.0, 1.0);
    let base = 0.62 + corner * 0.02;
    let outside = corner * 0.14;
    let inside = corner * 0.02;
    let (mut left, mut right) = if curvature > 0.0 {
        (base - inside, base + outside)
    } else {
        (base + outside, base - inside)
    };
    let wander = 0.08 + corner * 0.02;
    left += wander * edge_wander(distance_m, 1.3);
    right += wander * edge_wander(distance_m, 4.9);
    (left.clamp(0.56, 0.82), right.clamp(0.56, 0.82))
}

/// Lumpy offset in about `-1..=1`. The two sines are not a single wave, so
/// the edge does not swell and shrink on a regular beat.
#[cfg(test)]
fn edge_wander(distance_m: f32, seed: f32) -> f32 {
    let along = distance_m;
    let a = (along * 0.37 + seed).sin();
    let b = (along * 0.13 + seed * 1.7).sin();
    let c = (along * 0.71 + seed * 0.41).sin();
    a * b * 0.65 + c * 0.35
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

/// True when two centre samples should not share one ribbon strip.
#[must_use]
pub fn samples_gap(left: &CenterSample, right: &CenterSample) -> bool {
    left.position.distance_to(right.position) > SAMPLE_GAP_M
}

/// Horizontal perpendicular to `tangent`, pointing to the rider's right.
pub fn flat_right(tangent: Vector3) -> Vector3 {
    let flat = Vector3::new(tangent.x, 0.0, tangent.z);
    let forward = unit_or(flat, Vector3::FORWARD);
    // forward × up, with up = +Y.
    Vector3::new(-forward.z, 0.0, forward.x)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sample_gap_splits_when_far_apart() {
        let left = CenterSample {
            distance_m: 0.0,
            position: Vector3::ZERO,
            tangent: Vector3::FORWARD,
        };
        let right = CenterSample {
            distance_m: 4.0,
            position: Vector3::new(4.0, 0.0, 0.0),
            tangent: Vector3::FORWARD,
        };
        assert!(samples_gap(&left, &right));
        let near = CenterSample {
            distance_m: 2.0,
            position: Vector3::new(2.0, 0.0, 0.0),
            tangent: Vector3::FORWARD,
        };
        assert!(!samples_gap(&left, &near));
    }

    #[test]
    fn trail_edges_narrow_on_a_straight_and_flare_outside_a_bend() {
        let (left, right) = raw_trail_edges(0.0, 40.0);
        assert!(left < 1.0 && right < 1.0, "straight {left} {right}");
        assert!((left - right).abs() > 0.01, "edges should not match");
        let (inside, outside) = raw_trail_edges(0.05, 40.0);
        assert!(outside > inside, "left turn should widen the right edge");
        let (wide_left, tight_right) = raw_trail_edges(-0.05, 40.0);
        assert!(
            wide_left > tight_right,
            "right turn should widen the left edge"
        );
    }

    #[test]
    fn trail_tyre_lift_centre_matches_tread() {
        assert!((trail_tyre_lift_m(0.0) - (-0.22)).abs() < 1.0e-5);
        assert!(
            (trail_tyre_lift_m(0.48) - (-0.22)).abs() < 0.02,
            "flat tread lift {}",
            trail_tyre_lift_m(0.48)
        );
        assert!((trail_tyre_lift_m(1.65) - (-0.34)).abs() < 1.0e-5);
    }

    #[test]
    fn trail_ground_sink_covers_segment_midpoint_and_fades_out() {
        let bank = trail_ground_sink_m(0.707);
        assert!((bank - 0.12).abs() < 0.02, "bank sink {bank}");
        assert!(trail_ground_sink_m(5.0).abs() < 1.0e-5);
        assert!(trail_ground_sink_m(6.0).abs() < 1.0e-5);
    }

    #[test]
    fn trail_cross_section_is_gently_crowned_not_v_shaped() {
        let center = trail_cross_drop_m(0.0);
        let mid_tread = trail_cross_drop_m(0.32);
        let tread_edge = trail_cross_drop_m(0.64);
        assert!(
            center <= mid_tread && mid_tread <= tread_edge,
            "crown ordering center={center} mid={mid_tread} edge={tread_edge}"
        );
        let mut min_drop = f32::MAX;
        let mut max_drop = f32::MIN;
        for step in 0..=24 {
            let lateral = step as f32 * 0.02;
            let drop = trail_cross_drop_m(lateral);
            min_drop = min_drop.min(drop);
            max_drop = max_drop.max(drop);
        }
        assert!(
            max_drop - min_drop < 0.02,
            "rideable tread variation {}",
            max_drop - min_drop
        );
    }
}
