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