
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(1.00, 0.82, 0.40);
uniform vec3 secondary_color : source_color = vec3(0.94, 0.54, 0.29);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 2.60;

void vertex() {
    float u = UV.x;
    float seed = COLOR.r * 6.2831853;
    VERTEX.x += sin(u * 7.5 - phase * flow_speed * 4.8 + seed) * 0.015 * u;
    VERTEX.y += cos(u * 6.0 - phase * flow_speed * 4.0 + seed) * 0.011 * u;
    VERTEX.x *= 1.0 + pulse * 0.18 * u;
}

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float seed = COLOR.r;

    float across = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 1.5);
    float along = smoothstep(0.0, 0.03, u) * smoothstep(1.0, 0.12, u);

    // High-energy staccato golden-ember comet dashes racing backward.
    float dash_coord = fract(u * 2.2 - phase * flow_speed * 1.45 + seed * 3.7);
    float dash = smoothstep(0.04, 0.24, dash_coord) * smoothstep(0.74, 0.24, dash_coord);
    float core = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 3.0);

    float flow = mix(0.28, 1.0, dash);
    float alpha = across * along * flow * (0.48 + pulse * 0.18) * intensity;

    vec3 col = mix(secondary_color, accent_color, clamp(core * 0.70 + (1.0 - u) * 0.45 + pulse * 0.25, 0.0, 1.0));
    ALBEDO = col * (1.18 + pulse * 0.35);
    ALPHA = clamp(alpha, 0.0, 0.54);
}
