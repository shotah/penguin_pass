
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.24, 0.84, 0.55);
uniform vec3 secondary_color : source_color = vec3(0.83, 1.00, 0.91);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 0.95;

void fragment() {
    vec2 p = (UV - vec2(0.5)) * 2.0;
    float r = length(p);
    if (r > 1.0) {
        discard;
    }

    float cushion = pow(clamp(1.0 - r, 0.0, 1.0), 2.0) * 0.18;
    float ring_wave = fract(r * 1.75 - phase * flow_speed * 0.70);
    float ring = smoothstep(0.06, 0.22, ring_wave) * smoothstep(0.46, 0.22, ring_wave);
    float edge_fade = smoothstep(1.0, 0.55, r) * smoothstep(0.04, 0.22, r);

    float alpha = (cushion + ring * edge_fade * (0.24 + pulse * 0.14)) * intensity;
    vec3 col = mix(accent_color, secondary_color, ring * 0.65 + pulse * 0.25);
    ALBEDO = col * 1.1;
    ALPHA = clamp(alpha, 0.0, 0.34);
}
