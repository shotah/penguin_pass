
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

    float along = smoothstep(0.0, 0.10, u) * smoothstep(1.0, 0.18, u);
    // Keep top & sides crisp while softly fading the bottom edge above the road wake.
    float top_mask = smoothstep(-0.92, -0.10, cos(v * 6.2831853));

    float ring_coord = fract(u * 2.35 - phase * flow_speed * 1.15);
    float ring = smoothstep(0.04, 0.16, ring_coord) * smoothstep(0.42, 0.16, ring_coord);
    float lead = exp(-pow((ring_coord - 0.16) * 14.0, 2.0));

    float alpha = along * top_mask * (ring * 0.32 + lead * (0.14 + pulse * 0.14)) * intensity;
    vec3 col = mix(secondary_color, accent_color, clamp(lead * 0.85 + 0.25, 0.0, 1.0));
    ALBEDO = col * (1.18 + pulse * 0.35);
    ALPHA = clamp(alpha, 0.0, 0.38);
}
