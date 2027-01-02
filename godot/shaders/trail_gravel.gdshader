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

    float rough = mix(0.97, 0.93, centre + edge_t * 0.12);

    float snow_f = snow_cover * (1.0 - desert_f);
    if (snow_f > 0.001) {
        float snow_n = vnoise(vec2(along * 0.17, side * 8.3));
        float edge_snow = smoothstep(0.18, 0.72, edge_t + (snow_n - 0.5) * 0.14);
        float trail_snow = clamp(snow_f * (edge_snow * 0.88 + (1.0 - centre) * 0.22), 0.0, 0.92);
        col = mix(col, vec3(0.66, 0.73, 0.82), trail_snow * 0.86);
        rough = mix(rough, 0.95, trail_snow * 0.80);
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