//! Flat road ribbon. Phase 2 feeds it the course centerline; phase 1 uses a straight line.

use godot::classes::mesh::PrimitiveType;
use godot::classes::{ArrayMesh, Shader, ShaderMaterial, SurfaceTool};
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

/// Full ribbon width in meters: 6 m of asphalt plus shoulders.
pub const RIBBON_WIDTH_M: f32 = 9.0;

/// Gravel and dirt bed on a trail course, at its widest reference.
pub const TRAIL_WIDTH_M: f32 = 1.65;

/// Centre tread sits this many metres below the sample (concave wear).
pub const TRAIL_CENTER_DROP_M: f32 = 0.28;

/// Terrain triangles closer than this to the centreline are omitted.
/// The trail mesh is the surface there, so the ground cannot rise through it.
pub const TRAIL_GROUND_CUT_M: f32 = 1.15;

/// Full mesh strip from bank top to bank top (metres right of centre).
pub const TRAIL_STRIP_WIDTH_M: f32 = 2.475;

/// Cross-section: (lateral metres right of centre, drop below side-dirt height).
const TRAIL_CROSS: [(f32, f32); 9] = [
    (-0.86, 0.0),
    (-0.74, 0.10),
    (-0.64, 0.20),
    (-0.32, 0.24),
    (0.0, TRAIL_CENTER_DROP_M),
    (0.32, 0.24),
    (0.64, 0.20),
    (0.74, 0.10),
    (0.86, 0.0),
];

/// Do not stitch ribbon quads when successive centre samples are farther apart than this.
pub const SAMPLE_GAP_M: f32 = 3.0;

/// Paved width. The shader keeps the asphalt inside the middle 6 m.
pub const ASPHALT_WIDTH_M: f32 = 6.0;

/// Half-width of the dashed centre line, in metres (`from_center < 0.008`).
pub const CENTER_LINE_HALF_M: f32 = 0.008 * RIBBON_WIDTH_M;

/// Solid edge line, metres from the centre (`from_center` 0.30).
pub const EDGE_LINE_M: f32 = 0.30 * RIBBON_WIDTH_M;

const ROAD_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

uniform sampler2D asphalt_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float asphalt_tile = 4.0;
uniform float gravel_tile = 3.0;
uniform float textured = 0.0;

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    // 9 m ribbon. Asphalt is the middle 6 m (from_center < 0.333).
    float shoulder = smoothstep(0.30, 0.36, from_center);
    float verge = smoothstep(0.44, 0.50, from_center);
    float grain = hash(floor(vec2(u * 70.0, along * 1.4)));
    float streak = hash(vec2(floor(along * 0.35), floor(u * 12.0)));
    // Albedo is this dark so the ribbon still reads as the climb-chase
    // asphalt once the front face takes the sun. The old values were tuned
    // for a back face that only saw the sky.
    vec3 asphalt = mix(vec3(0.15, 0.15, 0.16), vec3(0.20, 0.195, 0.18), grain);
    asphalt = mix(asphalt, vec3(0.11, 0.11, 0.12), streak * 0.35);
    vec3 gravel = mix(vec3(0.32, 0.27, 0.21), vec3(0.40, 0.34, 0.26), grain);
    vec2 across = vec2((u - 0.5) * 9.0, along);
    vec3 photo_asphalt = texture(asphalt_tex, across / asphalt_tile).rgb * vec3(0.42, 0.42, 0.44);
    vec3 photo_gravel = texture(gravel_tex, across / gravel_tile).rgb * vec3(0.72, 0.68, 0.62);
    asphalt = mix(asphalt, photo_asphalt, textured);
    gravel = mix(gravel, photo_gravel, textured);
    vec3 grass = vec3(0.28, 0.40, 0.20);
    vec3 surface = mix(asphalt, gravel, shoulder);
    surface = mix(surface, grass, verge);
    vec3 paint = vec3(0.90, 0.90, 0.86);
    float edge = step(0.30, from_center) * step(from_center, 0.325);
    float dash = step(fract(along / 6.0), 0.45);
    float center = step(from_center, 0.008);
    float mark = clamp(edge + dash * center, 0.0, 1.0) * (1.0 - verge);
    ALBEDO = mix(surface, paint, mark);
    ROUGHNESS = mix(0.88, 0.96, shoulder);
}
"#;

const TRAIL_GRAVEL_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float hash2(vec2 p) {
    return fract(sin(dot(p, vec2(269.5, 183.3))) * 43758.5453);
}

uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float gravel_tile = 3.0;
uniform float textured = 0.0;
uniform float desert = 0.0;

const float STRIP_M = 2.475;

vec2 warp_trail(vec2 across_m) {
    float ax = across_m.x;
    float al = across_m.y;
    float wx = ax + sin(al * 0.37) * 0.14 + sin(ax * 0.17) * 0.09 + sin(al * 0.37 + ax * 0.17) * 0.06;
    float wy = al + sin(ax * 0.23) * 0.16 + sin(al * 0.11) * 0.10 + sin(ax * 0.17 + al * 0.37) * 0.05;
    return vec2(wx, wy);
}

vec2 rotate_trail(vec2 p) {
    float c = cos(0.4);
    float s = sin(0.4);
    return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

float stone_blobs(vec2 p, float cell_m) {
    vec2 q = p / cell_m;
    vec2 id = floor(q);
    vec2 f = fract(q);
    float crevice = 1.0;
    float stone = 0.0;
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            vec2 g = vec2(float(x), float(y));
            vec2 rnd = vec2(hash(id + g), hash2(id + g + 19.0));
            vec2 center = g + rnd * 0.65 + 0.175;
            float d = length(center - f);
            float r = mix(0.28, 0.52, hash2(id + g * 3.0));
            stone = max(stone, 1.0 - smoothstep(r * 0.75, r, d));
            crevice = min(crevice, d);
        }
    }
    float gap = smoothstep(0.08, 0.22, crevice);
    return stone * gap;
}

float pebble_height(vec2 across_m, float desert_f) {
    vec2 w = warp_trail(across_m);
    if (desert_f > 0.5) {
        w += vec2(hash(across_m * 0.41 + 2.1), hash2(across_m * 0.37 + 5.3)) * 0.22
            - 0.11;
    }
    vec2 r = rotate_trail(w);
    float fine_cell = mix(0.09, 0.055, desert_f);
    float coarse_cell = mix(0.23, 0.11, desert_f);
    float fine = stone_blobs(r, fine_cell);
    float coarse = stone_blobs(r + vec2(1.7, 2.3), coarse_cell);
    float sparse = mix(1.0, 0.38, desert_f);
    return clamp(max(fine, coarse * 0.92) * sparse, 0.0, 1.0);
}

void fragment() {
    float along = UV.y;
    float across_m = UV.x * STRIP_M - STRIP_M * 0.5;
    vec2 across = vec2(across_m, along);
    vec2 warped = warp_trail(across);
    float desert_f = step(0.5, desert);

    float drift = sin(along * 0.31) * 0.5 + sin(along * 0.13) * 0.5;
    vec3 forest_base = mix(vec3(0.21, 0.17, 0.13), vec3(0.26, 0.21, 0.16), drift * 0.5 + 0.5);
    vec3 desert_base = mix(vec3(0.62, 0.53, 0.42), vec3(0.70, 0.62, 0.50), drift * 0.5 + 0.5);
    vec3 gravel = mix(forest_base, desert_base, desert_f);
    gravel = mix(gravel, gravel * vec3(0.96, 0.93, 0.90), sin(along * 0.07) * 0.12 * (1.0 - desert_f));

    vec3 photo = texture(gravel_tex, warped / gravel_tile).rgb * vec3(0.72, 0.68, 0.62);
    gravel = mix(gravel, photo, textured);

    float peb = pebble_height(across, desert_f);
    vec3 forest_pebble = mix(gravel * 1.04, gravel * 0.96, hash(warped * 4.7));
    vec3 desert_pebble = mix(vec3(0.74, 0.68, 0.58), vec3(0.82, 0.76, 0.66), hash(warped * 4.7));
    vec3 pebble_col = mix(forest_pebble, desert_pebble, desert_f);
    vec3 crevice = mix(vec3(0.17, 0.14, 0.11), vec3(0.48, 0.41, 0.34), desert_f);
    float peb_mix = mix(0.42, 0.58, desert_f);
    gravel = mix(gravel, mix(crevice, pebble_col, peb), peb_mix);

    float worn_l = exp(-pow((UV.x - 0.333) / 0.085, 2.0));
    float worn_r = exp(-pow((UV.x - 0.667) / 0.085, 2.0));
    float worn = clamp(worn_l + worn_r, 0.0, 1.0);
    gravel = mix(gravel, gravel * 0.80, worn * 0.40 * (1.0 - desert_f * 0.5));

    float bank_edge = smoothstep(0.0, 0.15, UV.x) * smoothstep(0.0, 0.15, 1.0 - UV.x);
    gravel = mix(gravel * vec3(0.82, 0.78, 0.72), gravel, bank_edge);
    ROUGHNESS = mix(0.97, 0.93, bank_edge);

    float eps = 0.015;
    float h0 = pebble_height(across, desert_f);
    float hx = pebble_height(across + vec2(eps, 0.0), desert_f) - h0;
    float hy = pebble_height(across + vec2(0.0, eps), desert_f) - h0;
    // Tangent space: X across, Y along the trail, Z out of the tread.
    vec3 bump = normalize(vec3(-hx * 6.0, -hy * 6.0, 1.0));
    NORMAL_MAP = bump * 0.5 + 0.5;
    NORMAL_MAP_DEPTH = mix(0.32, 0.26, desert_f);

    ALBEDO = gravel;
}
"#;

const TRAIL_DIRT_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float hash2(vec2 p) {
    return fract(sin(dot(p, vec2(419.2, 371.9))) * 43758.5453);
}

uniform sampler2D duff_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float duff_tile = 3.0;
uniform float textured = 0.0;
uniform float desert = 0.0;

const float STRIP_M = 2.475;

vec2 warp_trail(vec2 across_m) {
    float ax = across_m.x;
    float al = across_m.y;
    float wx = ax + sin(al * 0.37) * 0.14 + sin(ax * 0.17) * 0.09 + sin(al * 0.37 + ax * 0.17) * 0.06;
    float wy = al + sin(ax * 0.23) * 0.16 + sin(al * 0.11) * 0.10 + sin(ax * 0.17 + al * 0.37) * 0.05;
    return vec2(wx, wy);
}

vec2 rotate_trail(vec2 p) {
    float c = cos(0.4);
    float s = sin(0.4);
    return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

float root_strand(vec2 uv, float phase, float y_freq, float x_off) {
    float along = uv.y * y_freq + phase;
    float wobble = sin(along * 6.283) * 0.045 + sin(along * 17.1 + 1.3) * 0.022;
    float x_center = x_off + wobble;
    float gap = step(0.72, fract(along * 0.9 + hash2(vec2(phase, x_off))));
    float band = exp(-pow((uv.x - x_center) / 0.012, 2.0));
    return band * gap;
}

float dirt_stones(vec2 across_m) {
    vec2 w = warp_trail(across_m);
    vec2 r = rotate_trail(w);
    vec2 q = r / 0.23;
    vec2 id = floor(q);
    vec2 f = fract(q);
    float m = 1.0;
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            vec2 g = vec2(float(x), float(y));
            vec2 rnd = vec2(hash(id + g + 3.0), hash2(id + g + 9.0));
            vec2 center = g + rnd * 0.6 + 0.2;
            m = min(m, length(center - f));
        }
    }
    return smoothstep(0.38, 0.16, m);
}

float dirt_bump(vec2 uv) {
    float across_m = uv.x * STRIP_M - STRIP_M * 0.5;
    vec2 across = vec2(across_m, uv.y);
    float speck = dirt_stones(across);
    float root_h = root_strand(uv, 0.2, 0.22, 0.38)
        + root_strand(uv, 1.7, 0.18, 0.52)
        + root_strand(uv, 3.1, 0.25, 0.62);
    return clamp(speck * 0.40 + root_h * 0.55, 0.0, 1.0);
}

void fragment() {
    float along = UV.y;
    float across_m = UV.x * STRIP_M - STRIP_M * 0.5;
    vec2 across = vec2(across_m, along);
    vec2 warped = warp_trail(across);
    float desert_f = step(0.5, desert);

    float drift = sin(along * 0.29) * 0.5 + sin(along * 0.11) * 0.5;
    vec3 forest_base = vec3(0.22, 0.16, 0.10);
    vec3 forest_lift = mix(vec3(0.18, 0.13, 0.08), vec3(0.26, 0.19, 0.12), drift * 0.5 + 0.5);
    vec3 desert_base = vec3(0.58, 0.48, 0.36);
    vec3 desert_lift = mix(vec3(0.52, 0.42, 0.32), vec3(0.66, 0.56, 0.42), drift * 0.5 + 0.5);
    vec3 base = mix(forest_base, desert_base, desert_f);
    vec3 lift = mix(forest_lift, desert_lift, desert_f);
    vec3 duff = texture(duff_tex, warped / duff_tile).rgb * vec3(0.42, 0.36, 0.28);
    vec3 surface = mix(base, lift, 0.35);
    // Forest duff is only a little of the colour. A heavier mix paints the
    // whole tread the green of the ground photo.
    surface = mix(surface, duff, textured * 0.22 * (1.0 - desert_f));
    surface = mix(surface, surface * vec3(0.97, 0.94, 0.91), sin(along * 0.08) * 0.10);

    float track_l = exp(-pow((across_m + 0.21) / 0.08, 2.0));
    float track_r = exp(-pow((across_m - 0.21) / 0.08, 2.0));
    float tracks = clamp(track_l + track_r, 0.0, 1.0);
    vec3 track_col = mix(vec3(0.12, 0.09, 0.06), vec3(0.40, 0.32, 0.22), desert_f);
    surface = mix(surface, track_col, tracks * 0.55);

    float tread = exp(-pow((UV.x - 0.5) / 0.22, 2.0));
    surface = mix(surface, surface * 0.86, tread * 0.45);

    float roots = root_strand(UV, 0.2, 0.22, 0.38)
        + root_strand(UV, 1.7, 0.18, 0.52)
        + root_strand(UV, 3.1, 0.25, 0.62);
    roots = clamp(roots, 0.0, 1.0);
    surface = mix(surface, vec3(0.14, 0.11, 0.08), roots * 0.65 * (1.0 - desert_f));

    float pebble = dirt_stones(across);
    surface = mix(surface, mix(surface, vec3(0.34, 0.30, 0.26), 0.35), pebble * 0.12 * (1.0 - desert_f));

    float crack_n = hash(warped * 6.2 + sin(along * 1.9));
    float crack_g = hash2(warped * 4.3 + vec2(along * 0.07, 1.1));
    float crack = smoothstep(0.94, 0.99, crack_n * crack_g) * desert_f;
    surface = mix(surface, vec3(0.28, 0.22, 0.16), crack);

    float bank_edge = smoothstep(0.0, 0.15, UV.x) * smoothstep(0.0, 0.15, 1.0 - UV.x);
    surface = mix(surface * vec3(0.84, 0.80, 0.74), surface, bank_edge);

    float eps = 0.02;
    float h0 = dirt_bump(UV);
    float hx = dirt_bump(UV + vec2(eps / STRIP_M, 0.0)) - h0;
    float hy = dirt_bump(UV + vec2(0.0, eps)) - h0;
    // Tangent space: X across, Y along the trail, Z out of the tread.
    vec3 bump = normalize(vec3(-hx * 4.5, -hy * 4.5, 1.0));
    NORMAL_MAP = bump * 0.5 + 0.5;
    NORMAL_MAP_DEPTH = 0.22;

    ALBEDO = surface;
    ROUGHNESS = mix(0.97, 0.94, bank_edge);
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
    let tread = TRAIL_CROSS.last().expect("trail cross-section").0.abs();
    let lateral = distance_m.min(tread);
    // Wider than the ribbon, including the wandering banks, so the meadow
    // does not rise through the dirt.
    pp_view::relief::trail_ground_sink_m(distance_m, trail_cross_drop_m(lateral), 2.6)
}

fn trail_cross_drop_m(lateral_m: f32) -> f32 {
    let edge = TRAIL_CROSS.last().expect("trail cross-section").0.abs();
    if lateral_m >= edge {
        return 0.0;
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

/// Build a ribbon `width_m` wide. The surface stays flat across its width (no banking).
pub fn build_ribbon(samples: &[CenterSample], width_m: f32) -> Gd<ArrayMesh> {
    if samples.len() < 2 {
        return ArrayMesh::new_gd();
    }
    let half = width_m * 0.5;
    let mut left = Vec::with_capacity(samples.len());
    let mut right = Vec::with_capacity(samples.len());
    let mut normal = Vec::with_capacity(samples.len());
    let mut distance = Vec::with_capacity(samples.len());
    let mut travelled = 0.0_f32;
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            travelled += samples[index - 1].position.distance_to(sample.position);
        }
        let tangent = unit_or(sample.tangent, Vector3::FORWARD);
        let side = flat_right(tangent);
        let mut up = side.cross(tangent);
        if up.length_squared() < 1.0e-8 {
            up = Vector3::UP;
        } else {
            up = up.normalized();
            if up.y < 0.0 {
                up = -up;
            }
        }
        // `side` points to the rider's right. Left is the minus side.
        left.push(sample.position - side * half);
        right.push(sample.position + side * half);
        normal.push(up);
        distance.push(travelled);
    }

    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    // Godot's front face is clockwise. Seen from above with the road running
    // away, left-near, left-far, right-near is clockwise, so the top of the
    // ribbon is the lit side and takes shadows.
    for index in 0..samples.len() - 1 {
        let next = index + 1;
        let corners = [
            (left[index], index, 0.0),
            (left[next], next, 0.0),
            (right[index], index, 1.0),
            (left[next], next, 0.0),
            (right[next], next, 1.0),
            (right[index], index, 1.0),
        ];
        for (position, at, u) in corners {
            push_vertex(
                &mut tool,
                position,
                normal[at],
                Vector2::new(u, distance[at]),
            );
        }
    }
    tool.commit().unwrap_or_else(ArrayMesh::new_gd)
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
    let edges = smoothed_trail_edges(samples);
    let cross_count = TRAIL_CROSS.len();
    let mut ring_pos = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_nrm = Vec::with_capacity(samples.len() * cross_count);
    let mut ring_uv = Vec::with_capacity(samples.len() * cross_count);
    let mut travelled = 0.0_f32;
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            travelled += samples[index - 1].position.distance_to(sample.position);
        }
        let tangent = unit_or(sample.tangent, Vector3::FORWARD);
        let side = flat_right(tangent);
        let mut up = side.cross(tangent);
        if up.length_squared() < 1.0e-8 {
            up = Vector3::UP;
        } else {
            up = up.normalized();
            if up.y < 0.0 {
                up = -up;
            }
        }
        let profile = trail_profile(edges[index].0, edges[index].1);
        for (point, &(lateral, drop)) in profile.iter().enumerate() {
            let position = sample.position + side * lateral - up * drop;
            let (prev_lat, prev_drop) = if point == 0 {
                profile[0]
            } else {
                profile[point - 1]
            };
            let (next_lat, next_drop) = if point + 1 == cross_count {
                profile[cross_count - 1]
            } else {
                profile[point + 1]
            };
            let span = next_lat - prev_lat;
            let slope = if span.abs() < 1.0e-4 {
                0.0
            } else {
                (next_drop - prev_drop) / span
            };
            let mut normal = (up - side * slope).normalized();
            if normal.y < 0.0 {
                normal = -normal;
            }
            // Centre of the tread stays at UV 0.5 so the worn tracks do not
            // slide when one edge is wider than the other.
            let uv_x = lateral / TRAIL_STRIP_WIDTH_M + 0.5;
            ring_pos.push(position);
            ring_nrm.push(normal);
            ring_uv.push(Vector2::new(uv_x, travelled));
        }
    }

    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    for index in 0..samples.len() - 1 {
        let next = index + 1;
        let cross = cross_count;
        let base = index * cross;
        let base_next = next * cross;
        for col in 0..cross - 1 {
            let corners = [
                (
                    ring_pos[base + col],
                    ring_nrm[base + col],
                    ring_uv[base + col],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
                (
                    ring_pos[base_next + col],
                    ring_nrm[base_next + col],
                    ring_uv[base_next + col],
                ),
                (
                    ring_pos[base_next + col + 1],
                    ring_nrm[base_next + col + 1],
                    ring_uv[base_next + col + 1],
                ),
                (
                    ring_pos[base + col + 1],
                    ring_nrm[base + col + 1],
                    ring_uv[base + col + 1],
                ),
            ];
            for (position, normal, uv) in corners {
                push_vertex(&mut tool, position, normal, uv);
            }
        }
    }
    tool.generate_tangents();
    tool.commit().unwrap_or_else(ArrayMesh::new_gd)
}

/// Half-widths of the tread, `(left, right)`, smoothed along the path.
///
/// Left and right are positive metres from the centre. A straight sits near
/// 0.62 m and each edge wanders on its own. A left turn grows the right
/// (outside) edge and tucks the left.
fn smoothed_trail_edges(samples: &[CenterSample]) -> Vec<(f32, f32)> {
    let mut distance = 0.0_f32;
    let mut raw = Vec::with_capacity(samples.len());
    for (index, sample) in samples.iter().enumerate() {
        if index > 0 {
            distance += samples[index - 1].position.distance_to(sample.position);
        }
        raw.push(raw_trail_edges(signed_curvature(samples, index), distance));
    }
    if raw.len() < 3 {
        return raw;
    }
    let source = raw.clone();
    for (index, edge) in raw.iter_mut().enumerate() {
        let mut left = 0.0;
        let mut right = 0.0;
        let mut weight = 0.0;
        let start = index.saturating_sub(2);
        let end = (index + 2).min(source.len() - 1);
        for (cursor, sample) in source.iter().enumerate().take(end + 1).skip(start) {
            let tap = 3.0 - (cursor as isize - index as isize).unsigned_abs() as f32;
            left += sample.0 * tap;
            right += sample.1 * tap;
            weight += tap;
        }
        *edge = (
            (left / weight).clamp(0.56, 0.82),
            (right / weight).clamp(0.56, 0.82),
        );
    }
    raw
}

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
fn edge_wander(distance_m: f32, seed: f32) -> f32 {
    let along = distance_m;
    let a = (along * 0.37 + seed).sin();
    let b = (along * 0.13 + seed * 1.7).sin();
    let c = (along * 0.71 + seed * 0.41).sin();
    a * b * 0.65 + c * 0.35
}

/// Positive when the path is turning to the rider's left, in radians per metre.
fn signed_curvature(samples: &[CenterSample], index: usize) -> f32 {
    let prev = index.saturating_sub(1);
    let next = (index + 1).min(samples.len() - 1);
    if prev == next {
        return 0.0;
    }
    let before = flat_heading(samples[prev].tangent);
    let after = flat_heading(samples[next].tangent);
    let turn = before.x * after.z - before.z * after.x;
    let run = samples[prev]
        .position
        .distance_to(samples[next].position)
        .max(0.5);
    turn / run
}

fn flat_heading(tangent: Vector3) -> Vector3 {
    unit_or(Vector3::new(tangent.x, 0.0, tangent.z), Vector3::FORWARD)
}

fn trail_profile(left_half: f32, right_half: f32) -> [(f32, f32); 9] {
    let bank = 0.20;
    [
        (-(left_half + bank), 0.0),
        (-(left_half + bank * 0.45), 0.04),
        (-left_half, 0.11),
        (-left_half * 0.5, 0.14),
        (0.0, TRAIL_CENTER_DROP_M),
        (right_half * 0.5, 0.14),
        (right_half, 0.11),
        (right_half + bank * 0.45, 0.04),
        (right_half + bank, 0.0),
    ]
}

fn push_vertex(tool: &mut Gd<SurfaceTool>, position: Vector3, normal: Vector3, uv: Vector2) {
    tool.set_normal(normal);
    tool.set_uv(uv);
    tool.add_vertex(position);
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
        assert!((trail_tyre_lift_m(0.0) - (-0.50)).abs() < 1.0e-5);
        assert!((trail_tyre_lift_m(1.65) - (-0.22)).abs() < 1.0e-5);
    }
}
