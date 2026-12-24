
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.75;

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float center_dist = abs(v - 0.5) * 2.0;

    float along = smoothstep(0.0, 0.09, u) * smoothstep(1.0, 0.14, u);
    // Two sleek outer slipstream rails plus a calm translucent center wash.
    float rail = exp(-pow((center_dist - 0.52) * 5.5, 2.0));
    float center_wash = pow(clamp(1.0 - center_dist, 0.0, 1.0), 2.0) * 0.12;
    float glide = 0.72 + 0.28 * sin((u * 2.2 - phase * flow_speed * 1.4) * 6.2831853);

    float alpha = along * (center_wash + rail * glide * (0.20 + pulse * 0.10)) * intensity;
    vec3 col = mix(accent_color, secondary_color, rail * 0.62 + pulse * 0.20);
    ALBEDO = col * 1.1;
    ALPHA = clamp(alpha, 0.0, 0.30);
}
