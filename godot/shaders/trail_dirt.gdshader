shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

#include "res://shaders/road_haze.gdshaderinc"

varying vec3 world_pos;
varying float cam_y;

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    cam_y = INV_VIEW_MATRIX[3].y;
}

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

    float rough = mix(0.97, 0.94, centre + edge_t * 0.10);

    float snow_f = snow_cover * (1.0 - desert_f);
    if (snow_f > 0.001) {
        float snow_n = vnoise(vec2(along * 0.16, side * 7.1));
        float edge_snow = smoothstep(0.16, 0.70, edge_t + (snow_n - 0.5) * 0.13);
        float trail_snow = clamp(snow_f * (edge_snow * 0.90 + (1.0 - centre) * 0.20), 0.0, 0.90);
        col = mix(col, vec3(0.66, 0.73, 0.82), trail_snow * 0.86);
        rough = mix(rough, 0.94, trail_snow * 0.78);
    }

    if (haze_start < 100000.0) {
        float spec = 0.5;
        apply_road_haze(length(VERTEX), world_pos.y, cam_y, col, rough, spec);
        SPECULAR = spec;
    }

    ALBEDO = col;
    ROUGHNESS = rough;
    ALPHA = 1.0 - verge;
}