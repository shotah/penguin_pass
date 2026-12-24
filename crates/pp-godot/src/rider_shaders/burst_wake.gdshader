
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(1.00, 0.82, 0.40);
uniform vec3 secondary_color : source_color = vec3(0.94, 0.54, 0.29);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 2.60;

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float center_dist = abs(v - 0.5) * 2.0;

    float across = pow(clamp(1.0 - center_dist, 0.0, 1.0), 1.6);
    float along = smoothstep(0.0, 0.08, u) * smoothstep(1.0, 0.14, u);

    float chevron_u = u - center_dist * 0.30;
    float wave = fract(chevron_u * 2.8 - phase * flow_speed * 1.45);
    float ripple = smoothstep(0.0, 0.24, wave) * smoothstep(0.62, 0.24, wave);

    float alpha = across * along * (0.12 + ripple * 0.24 + pulse * 0.12) * intensity;
    vec3 col = mix(secondary_color, accent_color, ripple * 0.72 + pulse * 0.20);
    ALBEDO = col * 1.15;
    ALPHA = clamp(alpha, 0.0, 0.36);
}
