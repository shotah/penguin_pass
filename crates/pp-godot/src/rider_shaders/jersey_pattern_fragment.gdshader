
    float u = fract(UV.x);
    // glTF V=0 is top while Blender V=0 is bottom (waist); invert so v=0 is waist, v=1 is collar.
    float v = 1.0 - clamp(UV.y, 0.0, 1.0);
    vec3 col = primary_color;
    if (pattern_id == 0) {
        if (v > 0.56 && v < 0.72) {
            col = secondary_color;
        } else if (v > 0.50 && v <= 0.56) {
            col = accent_color;
        }
    } else if (pattern_id == 1) {
        float chev = abs(u - 0.5) * 2.0;
        if (v > 0.25 + chev * 0.35 && v < 0.55 + chev * 0.15) {
            col = secondary_color;
        }
        if (v > 0.40 + chev * 0.25 && v < 0.48 + chev * 0.12) {
            col = accent_color;
        }
    } else if (pattern_id == 2) {
        float diag = u + v;
        if (diag > 0.85 && diag < 1.05) {
            col = secondary_color;
        }
        if (diag > 0.95 && diag < 1.02) {
            col = accent_color;
        }
    } else if (pattern_id == 3) {
        float band = fract(v * 6.0);
        if (band < 0.18) {
            col = secondary_color;
        } else if (fract(v * 6.0 + 0.5) < 0.10) {
            col = accent_color;
        }
    } else if (pattern_id == 4) {
        vec2 cell = fract(vec2(u * 12.0, v * 10.0)) - 0.5;
        if (length(cell) < 0.22) {
            col = accent_color;
        }
        if (v < 0.25) {
            col = mix(col, secondary_color, 0.35);
        }
    }
    ALBEDO = col;
    ROUGHNESS = roughness;
    METALLIC = 0.0;
