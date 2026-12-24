
shader_type canvas_item;
render_mode unshaded, blend_mix;

uniform vec3 accent_color : source_color = vec3(0.31, 0.66, 1.0);
uniform vec3 secondary_color : source_color = vec3(0.86, 0.94, 1.0);
uniform float intensity = 0.0;
uniform float pulse = 0.0;
uniform float phase = 0.0;
uniform float flow_speed = 1.8;
uniform float vignette_alpha = 0.13;
uniform float streak_alpha = 0.26;
uniform int mode = 2;

float hash11(float p) {
    p = fract(p * 0.1031);
    p *= p + 33.33;
    p *= p + p;
    return fract(p);
}

void fragment() {
    if (intensity <= 0.001) {
        discard;
    }

    vec2 uv = UV;
    // Slightly above center toward the road vanishing point.
    vec2 centered = uv - vec2(0.5, 0.44);
    vec2 scaled = centered * 2.0;
    float r = length(scaled);

    // Keep the bottom HUD console band clean and crisp.
    float console_clear = smoothstep(0.84, 0.62, uv.y);

    // Soft outer-corner atmospheric glow with zero hard edges or corner overlap.
    float breath = 0.90 + 0.10 * sin(phase * 3.0);
    float edge_glow = smoothstep(0.76, 1.48, r) * vignette_alpha * breath;

    // Brief outward shimmer ring on activation (strongest on Burst, gentle on Aero/Feather).
    float ring_r = 0.35 + (1.0 - pulse) * 0.95;
    float ring_gain = (mode == 3) ? 0.16 : ((mode == 2) ? 0.09 : 0.06);
    float pulse_ring = exp(-pow((r - ring_r) * 7.0, 2.0)) * pulse * ring_gain;

    float streaks = 0.0;
    if (mode == 1) {
        // Feather: gentle upward-drifting air wisps along the far left/right margins.
        float side_mask = smoothstep(0.66, 0.98, abs(uv.x - 0.5) * 2.0);
        float vertical_fade = smoothstep(0.04, 0.20, uv.y) * console_clear;
        float lanes = 20.0;
        float lane_id = floor(uv.x * lanes);
        float lane_f = fract(uv.x * lanes);
        float h = hash11(lane_id * 17.3 + 3.1);
        float sway = 0.5 + 0.18 * sin(uv.y * 8.0 + phase * 2.0 + h * 6.2831853);
        float width_mask = smoothstep(0.22, 0.0, abs(lane_f - sway));
        float scroll_pos = uv.y * 1.3 + phase * flow_speed * (0.35 + 0.30 * h) + h * 4.0;
        float scroll_cell = floor(scroll_pos);
        float scroll = fract(scroll_pos);
        float wisp = smoothstep(0.0, 0.25, scroll) * smoothstep(0.80, 0.25, scroll);
        float sparse = step(0.46, hash11(lane_id * 31.7 + scroll_cell * 13.1));
        streaks = side_mask * vertical_fade * width_mask * wisp * sparse * streak_alpha;
    } else if (mode == 2) {
        // Aero: smooth, fine laminar wind needles strictly at the far outer edges.
        float outer_mask = smoothstep(0.80, 1.22, r) * mix(0.30, 1.0, console_clear);
        float angle = atan(scaled.y, scaled.x);
        float sectors = 42.0;
        float sector_pos = (angle / 6.2831853 + 0.5) * sectors;
        float sector_id = floor(sector_pos);
        float sector_f = fract(sector_pos) - 0.5;
        float h1 = hash11(sector_id * 19.7 + 1.7);
        float h2 = hash11(sector_id * 43.1 + 7.3);

        float half_w = mix(0.042, 0.088, h1) * smoothstep(0.76, 1.30, r);
        float needle = smoothstep(half_w, 0.0, abs(sector_f));

        float speed = flow_speed * (0.85 + 0.35 * h2);
        float radial_coord = r * 1.25 - phase * speed + h1 * 8.0;
        float cell_id = floor(radial_coord);
        float cell_f = fract(radial_coord);
        float keep = step(0.52, hash11(sector_id * 11.3 + cell_id * 29.9));
        float dash = smoothstep(0.04, 0.40, cell_f) * smoothstep(0.96, 0.40, cell_f);

        streaks = outer_mask * needle * dash * keep * streak_alpha;
    } else {
        // Burst: punchy, staccato ember-gold radial surge dashes at the outer periphery.
        float outer_mask = smoothstep(0.76, 1.16, r) * mix(0.35, 1.0, console_clear);
        float angle = atan(scaled.y, scaled.x);
        float sectors = 58.0;
        float sector_pos = (angle / 6.2831853 + 0.5) * sectors;
        float sector_id = floor(sector_pos);
        float sector_f = fract(sector_pos) - 0.5;
        float h1 = hash11(sector_id * 23.3 + 2.1);
        float h2 = hash11(sector_id * 47.9 + 5.7);

        float half_w = mix(0.055, 0.120, h1) * smoothstep(0.72, 1.24, r);
        float needle = smoothstep(half_w, 0.0, abs(sector_f));

        float speed = flow_speed * (0.95 + 0.55 * h2);
        float radial_coord = r * 2.1 - phase * speed + h1 * 8.0;
        float cell_id = floor(radial_coord);
        float cell_f = fract(radial_coord);
        float keep = step(0.42, hash11(sector_id * 13.7 + cell_id * 31.3));
        float dash = smoothstep(0.03, 0.22, cell_f) * smoothstep(0.76, 0.22, cell_f);

        streaks = outer_mask * needle * dash * keep * streak_alpha;
    }

    float glow_alpha = (edge_glow + pulse_ring) * mix(0.30, 1.0, console_clear);
    float total_alpha = clamp((glow_alpha + streaks) * intensity, 0.0, 0.40);
    float streak_ratio = clamp(streaks / max(glow_alpha + streaks, 0.0001), 0.0, 1.0);
    vec3 col = mix(accent_color, mix(accent_color, secondary_color, 0.72), streak_ratio);
    COLOR = vec4(col, total_alpha);
}
