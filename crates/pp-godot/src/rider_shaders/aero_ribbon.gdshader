
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.75;

void vertex() {
    float u = UV.x;
    float seed = COLOR.r * 6.2831853;
    // Ultra-calm silk-like laminar glide with minimal flutter.
    VERTEX.x += sin(u * 4.2 - phase * flow_speed * 3.0 + seed) * 0.010 * u;
    VERTEX.y += cos(u * 3.6 - phase * flow_speed * 2.4 + seed) * 0.008 * u;
}

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float seed = COLOR.r;
    float weight = COLOR.g;

    float across = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 1.8);
    float along = smoothstep(0.0, 0.035, u) * smoothstep(1.0, 0.16, u);

    float travel = u * 1.8 - phase * flow_speed * 1.35 + seed * 5.0;
    float glide = 0.68 + 0.32 * sin(travel * 6.2831853);
    float core = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 3.6);

    float alpha = across * along * glide * weight * (0.50 + pulse * 0.14) * intensity;
    vec3 col = mix(accent_color, secondary_color, clamp(core * 0.85 + pulse * 0.25, 0.0, 1.0));
    ALBEDO = col * (1.15 + pulse * 0.25);
    ALPHA = clamp(alpha, 0.0, 0.54);
}
