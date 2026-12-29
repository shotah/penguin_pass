shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

varying vec3 world_pos;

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

float fbm2(vec2 p) {
    float n0 = vnoise(p);
    vec2 p1 = vec2(p.x * 1.62 - p.y * 1.18, p.x * 1.18 + p.y * 1.62) + vec2(11.7, 23.4);
    return n0 * 0.65 + vnoise(p1) * 0.35;
}

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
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
uniform vec3 verge_color : source_color = vec3(0.49, 0.46, 0.39);
uniform vec3 verge_ground_color : source_color = vec3(0.358, 0.478, 0.238);

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    vec2 across = vec2((u - 0.5) * 7.2, along);
    vec2 surf_uv = across / surface_tile;
    vec3 photo_surf = texture(surface_tex, surf_uv).rgb;
    vec3 photo_norm = texture(surface_normal, surf_uv).rgb;

    float side = step(0.5, u);
    float full_shoulder = smoothstep(0.38, 0.43, from_center);
    float shoulder = full_shoulder;
    float edge_n = vnoise(vec2(along * 0.25, side * 13.7)) * 0.030
        + vnoise(vec2(along * 1.1, side * 29.3 + from_center * 12.0)) * 0.015;
    float verge = smoothstep(0.415, 0.475, from_center + edge_n);

    if (road_style < 2) {
        // Town cobble / brick: crisp carriageway -> dressed stone kerb -> calm,
        // low-frequency world-space verge synced with terrain.gdshader Layer E.
        float dist = length(VERTEX);
        float near_detail = 1.0 - smoothstep(16.0, 85.0, dist);
        float verge_macro = fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4));
        float verge_grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));

        float town_shoulder = smoothstep(0.339, 0.347, from_center);
        shoulder = town_shoulder;
        float town_edge_n = (verge_macro - 0.5) * 0.042 - (verge_grit - 0.5) * 0.020;
        verge = smoothstep(0.378, 0.462, from_center + town_edge_n);

        vec3 carriage = mix(photo_surf, photo_surf * vec3(0.52, 0.52, 0.54), 1.0 - textured);
        float kerb_seam = exp(-pow((from_center - 0.314) / 0.007, 2.0)) * 0.16;
        carriage *= 1.0 - kerb_seam;

        float kerb_in = smoothstep(0.310, 0.317, from_center);
        float kerb_out = 1.0 - smoothstep(0.339, 0.346, from_center);
        float kerb = kerb_in * kerb_out;
        float block_pos = along / 1.35 + side * 0.37;
        float block_id = floor(block_pos);
        float block_f = fract(block_pos);
        float joint = 1.0 - smoothstep(0.0, 0.032, min(block_f, 1.0 - block_f));
        float block_var = mix(0.93, 1.07, hash(vec2(block_id, side * 19.3)));
        float kerb_t = clamp((from_center - 0.314) / 0.030, 0.0, 1.0);
        float kerb_bevel = mix(1.04, 0.88, kerb_t);
        vec3 kerb_stone = road_style == 0
            ? vec3(0.28, 0.295, 0.31)
            : vec3(0.32, 0.295, 0.255);
        vec3 kerb_col = kerb_stone * block_var * kerb_bevel;
        kerb_col = mix(kerb_col, kerb_col * 0.55, joint * 0.70);

        vec3 earth_col = verge_color * mix(0.84, 1.06, verge_grit);
        earth_col *= 1.0 + (verge_fine - 0.5) * 0.08 * near_detail;
        float kerb_toe = 1.0 - smoothstep(0.340, 0.372, from_center);
        earth_col *= mix(1.0, 0.84, kerb_toe);

        float turf_warp = (verge_macro - 0.5) * 0.055 - (verge_grit - 0.5) * 0.024;
        float turf_t = smoothstep(0.352, 0.432, from_center + turf_warp);
        vec3 ground_col = verge_ground_color * mix(0.86, 1.02, verge_grit);
        vec3 verge_col = mix(earth_col, ground_col, turf_t * 0.62);

        float toe_dust = smoothstep(0.332, 0.345, from_center) * (0.28 + 0.22 * verge_grit);
        kerb_col = mix(kerb_col, earth_col, toe_dust);

        float carriage_w = 1.0 - smoothstep(0.324, 0.332, from_center);
        vec3 surface_col = mix(verge_col, carriage, carriage_w);
        surface_col = mix(surface_col, kerb_col, kerb);
        ALBEDO = surface_col;

        float norm_depth = road_style == 0 ? 0.55 : 0.48;
        float norm_gate = has_normal * (1.0 - kerb_in);
        NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, norm_gate);
        NORMAL_MAP_DEPTH = norm_depth * norm_gate;
        ROUGHNESS = mix(mix(0.90, 0.98, town_shoulder), 0.88, kerb);
        SPECULAR = mix(0.5, 0.0, town_shoulder);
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