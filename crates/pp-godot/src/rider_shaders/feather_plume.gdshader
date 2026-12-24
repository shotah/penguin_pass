
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, fog_disabled;

uniform vec3 accent_color : source_color = vec3(0.24, 0.84, 0.55);
uniform vec3 secondary_color : source_color = vec3(0.83, 1.00, 0.91);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 0.95;

void vertex() {
    float u = UV.x;
    float seed = COLOR.r * 6.2831853;
    float sway = sin(u * 4.5 - phase * flow_speed * 2.6 + seed) * 0.024 * u;
    VERTEX.x += sway;
    VERTEX.z += cos(u * 3.8 - phase * flow_speed * 2.1 + seed) * 0.014 * u;
    VERTEX.y += pulse * 0.06 * u;
}

void fragment() {
    float u = UV.x;
    float v = UV.y;
    float seed = COLOR.r;

    float across = pow(sin(clamp(v, 0.0, 1.0) * 3.14159265), 1.5);
    float along = smoothstep(0.0, 0.045, u) * smoothstep(1.0, 0.16, u);

    // Rising airy wisps and tiny ascending luminous motes.
    float rise = fract(u * 1.8 - phase * flow_speed * 0.95 + seed * 4.3);
    float wisp = smoothstep(0.04, 0.32, rise) * smoothstep(0.86, 0.32, rise);
    float mote_u = fract(u * 3.6 - phase * flow_speed * 1.35 + seed * 7.1);
    float mote = exp(-pow((mote_u - 0.5) * 9.0, 2.0)) * pow(across, 2.2);

    float flow = mix(0.32, 0.95, wisp) + mote * 0.55;
    float alpha = across * along * flow * (0.40 + pulse * 0.14) * intensity;

    vec3 col = mix(accent_color, secondary_color, clamp(wisp * 0.45 + mote * 0.75 + pulse * 0.25, 0.0, 1.0));
    ALBEDO = col * (1.12 + pulse * 0.25);
    ALPHA = clamp(alpha, 0.0, 0.50);
}
