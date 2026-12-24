
shader_type spatial;
render_mode blend_mix, depth_draw_always, cull_back, unshaded;

uniform vec3 rim_color : source_color = vec3(0.55, 0.95, 1.0);
uniform float base_alpha = 0.24;
uniform float rim_alpha = 0.78;
uniform float core_glow = 1.05;
uniform float rim_glow = 3.2;
uniform float fresnel_power = 1.85;

void fragment() {
    vec3 base = clamp(COLOR.rgb, vec3(0.0), vec3(1.0));
    vec3 n = normalize(NORMAL);
    vec3 v = normalize(VIEW);
    float ndotv = clamp(dot(n, v), 0.0, 1.0);
    float fresnel = pow(1.0 - ndotv, fresnel_power);
    // Keep crisp origami facet definition via gentle top-light shading.
    float facet = 0.80 + 0.28 * clamp(n.y * 0.65 + 0.35, 0.0, 1.0);
    float phase = NODE_POSITION_WORLD.x * 0.6 + NODE_POSITION_WORLD.z * 0.6;
    float pulse = 0.90 + 0.10 * sin(TIME * 3.2 + phase);
    vec3 core = base * facet * core_glow;
    vec3 rim = mix(base, rim_color, 0.65) * rim_glow;
    ALBEDO = mix(core, rim, fresnel) * pulse;
    ALPHA = clamp(mix(base_alpha, rim_alpha, fresnel), 0.0, 1.0);
}
