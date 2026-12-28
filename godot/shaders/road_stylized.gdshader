shader_type spatial;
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