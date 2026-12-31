shader_type spatial;
render_mode cull_disabled, blend_mix, depth_draw_never, unshaded, fog_disabled;

float hash21(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.52;
    for (int i = 0; i < 4; i++) {
        v += a * vnoise(p);
        p = vec2(p.x * 1.72 - p.y * 1.12, p.x * 1.12 + p.y * 1.72) + vec2(13.7, 29.1);
        a *= 0.5;
    }
    return v;
}

void fragment() {
    // UV.y: 1.0 at caldera vent, 0.0 at high sky dissipation.
    float rise = 1.0 - UV.y;
    // Domain-warped rising billowing volcanic ash column.
    vec2 flow_a = vec2(UV.x * 2.5, UV.y * 2.2 + TIME * 0.048);
    vec2 flow_b = vec2(UV.x * 4.6 - TIME * 0.020, UV.y * 3.8 + TIME * 0.078);
    float warp = (vnoise(flow_a * 0.85 + vec2(4.2, 11.3)) - 0.5) * 0.42;
    float billow = fbm(vec2(flow_a.x + warp, flow_a.y)) * 0.65 + fbm(flow_b) * 0.35;

    // Soft organic radial & vertical silhouette mask (zero rectangular billboard edges).
    // Wider column near the upper drifting anvil, tighter emerging out of the caldera throat.
    float half_span = mix(0.28, 0.46, smoothstep(0.0, 0.72, rise));
    float dist_center = abs(UV.x - 0.5);
    float edge_x = 1.0 - smoothstep(half_span * 0.32, half_span, dist_center + (billow - 0.5) * 0.16);
    float edge_y = smoothstep(0.0, 0.11, rise) * smoothstep(1.0, 0.16, rise);
    float core = edge_x * edge_y;
    float cloud = smoothstep(0.18, 0.64, billow * 0.78 + core * 0.62) * core;

    // Deep volcanic charcoal-slate ash bellies + warm sunlit ash-ivory crests so the
    // plume reads clearly against bright desert & volcanic horizon skies at 5-6 km distance.
    vec3 ash_shadow = vec3(0.14, 0.13, 0.16);
    vec3 ash_lit = vec3(0.76, 0.70, 0.63);
    float light_t = smoothstep(0.24, 0.76, billow * 0.72 + (1.0 - UV.x) * 0.24 + rise * 0.24);
    vec3 col = mix(ash_shadow, ash_lit, light_t);
    // Slightly darker carbon-rich ash right at the vent throat, brightening as it rises & mixes.
    float vent_soot = (1.0 - smoothstep(0.0, 0.22, rise)) * 0.35;
    col *= (1.0 - vent_soot);

    ALBEDO = col;
    ALPHA = clamp(cloud * 0.82, 0.0, 0.82);
}
