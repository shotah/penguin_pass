shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

varying vec3 world_pos;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

float fbm2(vec2 p) {
    float n0 = vnoise(p);
    vec2 p1 = vec2(p.x * 1.62 - p.y * 1.18, p.x * 1.18 + p.y * 1.62) + vec2(11.7, 23.4);
    return n0 * 0.65 + vnoise(p1) * 0.35;
}

vec3 srgb_to_linear(vec3 c) {
    return pow(max(c, vec3(0.0)), vec3(2.2));
}

float gauss(float x, float w) {
    float t = x / w;
    return exp(-(t * t));
}

// Jittered hand-cut granite block layout along the road (UV.x).
// Returns vec4(block_id, dx_lo_m, dx_hi_m, len_m).
vec4 granite_block_row(float along, float mean_len, float offset_m, float seed) {
    float kp = (along + offset_m) / mean_len;
    float k0 = floor(kp);
    float kb0 = k0 + (hash(vec2(k0, seed)) - 0.5) * 0.30;
    float kb1 = (k0 + 1.0) + (hash(vec2(k0 + 1.0, seed)) - 0.5) * 0.30;
    float k_id = k0;
    float k_lo = kb0;
    float k_hi = kb1;
    if (kp < kb0) {
        k_id = k0 - 1.0;
        k_hi = kb0;
        k_lo = k_id + (hash(vec2(k_id, seed)) - 0.5) * 0.30;
    } else if (kp >= kb1) {
        k_id = k0 + 1.0;
        k_lo = kb1;
        k_hi = (k_id + 1.0) + (hash(vec2(k_id + 1.0, seed)) - 0.5) * 0.30;
    }
    float k_len_m = max((k_hi - k_lo) * mean_len, mean_len * 0.5);
    float k_f = clamp((kp - k_lo) / max(k_hi - k_lo, 0.001), 0.0, 1.0);
    return vec4(k_id, k_f * k_len_m, (1.0 - k_f) * k_len_m, k_len_m);
}

// Weathered hand-cut Alpine granite colour, per-block mineral variation, and grain.
vec3 granite_block_color(float b_id, vec2 uv_m, float macro_n, float near_detail, float hash_salt) {
    float kh1 = hash(vec2(b_id, 29.1 + hash_salt));
    float kh2 = hash(vec2(b_id, 53.7 + hash_salt));
    float k_grain = mix(0.92, 1.08, fbm2(uv_m * 4.5));
    vec3 k_mineral = mix(vec3(0.92, 0.96, 1.03), vec3(1.07, 1.01, 0.93), kh2);
    return srgb_to_linear(vec3(0.455, 0.482, 0.515))
        * k_mineral
        * mix(0.84, 1.16, kh1)
        * mix(1.0, k_grain, 0.45 + 0.55 * near_detail)
        * mix(vec3(0.95, 0.96, 0.99), vec3(1.05, 1.02, 0.98), macro_n);
}

// Recessed mortar joint and chamfered shoulder bevel from distance to edge in metres.
// Returns vec2(joint_mask, bevel_mask).
vec2 granite_joint_mask(float edge_m, float aa_m, float joint_hw, float bevel_w, float mid_detail) {
    float j_aa = clamp(aa_m * 1.25, 0.010, 0.055);
    float j = (1.0 - smoothstep(joint_hw, joint_hw + j_aa, edge_m)) * mix(0.35, 1.0, mid_detail);
    float b = (1.0 - smoothstep(joint_hw, joint_hw + bevel_w, edge_m)) * (1.0 - j * 0.5) * mid_detail;
    return vec2(j, b);
}

// Shared flat-laid cut granite row shader used by gutter rows A/B/C and kerb ramps at COLOR.a = 0.
void shade_flat_granite_block(
    vec2 uv_m,
    vec2 aa_m,
    vec3 detail,
    vec2 surf,
    vec4 row_spec,
    vec2 dy_bounds,
    vec4 tone_rough,
    vec3 band_tint,
    out vec3 out_col,
    out float out_rough,
    out float out_spec,
    out float out_joint,
    out vec3 out_norm
) {
    float macro_n = detail.x;
    float near_detail = detail.y;
    float mid_detail = detail.z;
    float is_top = surf.x;
    float skirt_depth = surf.y;

    vec4 blk = granite_block_row(uv_m.x, row_spec.x, row_spec.y, row_spec.z);
    float b_id = blk.x;
    float dx_lo = blk.y;
    float dx_hi = blk.z;

    vec2 jx = granite_joint_mask(min(dx_lo, dx_hi), aa_m.x, 0.015, 0.047, mid_detail);
    vec2 jy = granite_joint_mask(min(dy_bounds.x, dy_bounds.y), aa_m.y, 0.014, 0.040, mid_detail);
    jy *= is_top;

    float j_all = max(jx.x, jy.x);
    float b_all = max(jx.y, jy.y);

    vec3 col = granite_block_color(b_id, uv_m, macro_n, near_detail, row_spec.w)
        * tone_rough.rgb
        * band_tint;
    col *= mix(1.0, 0.85, b_all * 0.78);

    float s_ao = smoothstep(0.0, 0.16, skirt_depth);
    col *= mix(mix(vec3(0.95, 0.96, 0.98), vec3(0.76, 0.79, 0.84), s_ao), vec3(1.0), is_top);

    col = mix(col, col * 0.38, j_all * 0.86);

    float r = mix(0.88, tone_rough.a, is_top);
    r = mix(r, 0.93, j_all * 0.82);

    vec2 bn = vec2(0.0);
    if (mid_detail > 0.005) {
        float kh1 = hash(vec2(b_id, 29.1 + row_spec.w));
        float kh2 = hash(vec2(b_id, 53.7 + row_spec.w));
        float bx_lo = 1.0 - smoothstep(0.015, 0.062, dx_lo);
        float bx_hi = 1.0 - smoothstep(0.015, 0.062, dx_hi);
        float by_lo = (1.0 - smoothstep(0.014, 0.054, dy_bounds.x)) * is_top;
        float by_hi = (1.0 - smoothstep(0.014, 0.054, dy_bounds.y)) * is_top;
        bn = (vec2(bx_hi - bx_lo, by_hi - by_lo) * 0.34
            + (vec2(kh1, kh2) - 0.5) * 0.09) * (1.0 - j_all) * mid_detail;
    }

    out_col = col;
    out_rough = r;
    out_spec = 0.35;
    out_joint = j_all;
    out_norm = vec3(bn, 0.44 * mix(0.30, 1.0, near_detail));
}

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

uniform sampler2D surface_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D surface_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform float surface_tile = 3.0;
uniform float textured = 0.0;
uniform float has_normal = 0.0;

uniform vec3 tint = vec3(1.0);
uniform float band_lift = 0.0;
uniform float band_inner = 2.4;

uniform float wetness = 0.0;
uniform float snow_cover = 0.0;

void fragment() {
    float along = UV.x;
    float out_m = UV.y;
    float d_in = out_m - band_inner;
    float d_out = clamp(COLOR.r, 0.0, 1.0);
    float is_top = clamp(COLOR.g, 0.0, 1.0);
    float skirt_depth = clamp(COLOR.b, 0.0, 1.0);
    float lift_t = clamp(COLOR.a, 0.0, 1.0);

    // Screen-space derivatives computed unconditionally for shimmer-free AA at 800p.
    float aa_along = fwidth(along);
    float aa_in = fwidth(d_in);
    float aa_out = fwidth(d_out);

    float dist = length(VERTEX);
    float near_detail = 1.0 - smoothstep(14.0, 62.0, dist);
    float mid_detail = 1.0 - smoothstep(26.0, 115.0, dist);

    bool is_gutter_band = (band_inner < 2.5 && band_lift <= 0.01);

    // World-space macro breakup (+/-5.5% over ~9 m) + medium weathering drift.
    float macro_n = fbm2(world_pos.xz * 0.11 + vec2(7.3, 19.1));
    float patch_n = 0.0;
    if (!is_gutter_band || snow_cover > 0.001) {
        patch_n = vnoise(world_pos.xz * 0.34 + vec2(23.7, 5.4));
    }

    vec3 photo_norm = vec3(0.5, 0.5, 1.0);
    vec3 albedo = vec3(0.0);
    float joint_mask = 0.0;
    vec2 proc_n = vec2(0.0);
    float proc_n_depth = 0.0;
    float ped_wear = 0.0;
    float rough = 0.78;
    float spec = 0.30;
    float norm_mask = 1.0;

    if (!is_gutter_band) {
        float tile = max(surface_tile, 0.25);
        vec2 surf_uv = vec2(along, out_m) / tile;
        vec3 photo_surf = texture(surface_tex, surf_uv).rgb;
        if (has_normal > 0.5) {
            photo_norm = texture(surface_normal, surf_uv).rgb;
        }

        float tex_w = clamp(textured, 0.0, 1.0);

        if (has_normal > 0.5 && tex_w > 0.5) {
            // Already-detailed stone surface (e.g. road_cobble with normal map):
            // preserve its setts and add gentle old-town weathering & macro drift.
            albedo = photo_surf * tint;
            albedo *= mix(vec3(0.94, 0.95, 0.97), vec3(1.06, 1.03, 0.99), macro_n);
            albedo *= mix(0.97, 1.03, patch_n);
            float surf_luma = dot(photo_surf, vec3(0.2126, 0.7152, 0.0722));
            joint_mask = 1.0 - smoothstep(0.09, 0.34, surf_luma);
        } else {
            // Smooth slab textures (plaza_flagstone, plaza_granite, has_normal = 0) or
            // untextured fallback: build aged, irregular old-town hand-laid stone paving
            // tinted from the bound surface's mip-averaged tone so any surface/tint works
            // without clashing against oversized modern slab grid lines.
            vec3 fallback_avg = srgb_to_linear(vec3(0.64, 0.60, 0.54));
            vec3 avg_surf = mix(fallback_avg, textureLod(surface_tex, surf_uv, 6.5).rgb, tex_w);

            // Tame chalky pale slab brightness into warmer, grounded old-town stone while
            // keeping cooler/darker stone textures (e.g. granite inlay) naturally distinct.
            vec3 raw_base = avg_surf * tint;
            float avg_luma = dot(raw_base, vec3(0.2126, 0.7152, 0.0722));
            float chalk_tame = smoothstep(0.24, 0.50, avg_luma);
            vec3 stone_base = raw_base * mix(vec3(0.95, 0.94, 0.92), vec3(0.81, 0.76, 0.68), chalk_tame);

            // Gentle settled-stone bed warp so courses feel centuries old, not CAD-straight.
            vec2 warp = vec2(
                vnoise(vec2(along, out_m) * 0.52 + vec2(4.1, 11.7)) - 0.5,
                vnoise(vec2(along, out_m) * 0.52 + vec2(23.3, 7.9)) - 0.5
            ) * 0.042;
            vec2 sp = vec2(along, out_m) + warp;

            // Irregular hand-cut courses running parallel to the street (~0.26..0.46 m across).
            float mean_course = 0.36;
            float cy = sp.y / mean_course;
            float r0 = floor(cy);
            float rb0 = r0 + (hash(vec2(r0, 13.71)) - 0.5) * 0.32;
            float rb1 = (r0 + 1.0) + (hash(vec2(r0 + 1.0, 13.71)) - 0.5) * 0.32;
            float row_id = r0;
            float y_lo = rb0;
            float y_hi = rb1;
            if (cy < rb0) {
                row_id = r0 - 1.0;
                y_hi = rb0;
                y_lo = row_id + (hash(vec2(row_id, 13.71)) - 0.5) * 0.32;
            } else if (cy >= rb1) {
                row_id = r0 + 1.0;
                y_lo = rb1;
                y_hi = (row_id + 1.0) + (hash(vec2(row_id + 1.0, 13.71)) - 0.5) * 0.32;
            }
            float row_h_m = max((y_hi - y_lo) * mean_course, 0.18);
            float row_f = clamp((cy - y_lo) / max(y_hi - y_lo, 0.001), 0.0, 1.0);

            // Variable stone lengths along the street (~0.32..0.64 m) with staggered slanted joints.
            float row_h = hash(vec2(row_id, 7.13));
            float row_h2 = hash(vec2(row_id, 19.47));
            float mean_col = mix(0.42, 0.56, row_h);
            float cx = sp.x / mean_col + row_h2 * 4.73 + row_id * 0.618;
            float c0 = floor(cx);
            float r_cent = row_f - 0.5;

            float cj0 = (hash(vec2(c0, row_id * 17.3 + 5.1)) - 0.5) * 0.34;
            float ct0 = (hash(vec2(c0, row_id * 31.7 + 9.4)) - 0.5) * 0.14;
            float cb0 = c0 + cj0 + ct0 * r_cent;

            float cj1 = (hash(vec2(c0 + 1.0, row_id * 17.3 + 5.1)) - 0.5) * 0.34;
            float ct1 = (hash(vec2(c0 + 1.0, row_id * 31.7 + 9.4)) - 0.5) * 0.14;
            float cb1 = (c0 + 1.0) + cj1 + ct1 * r_cent;

            float col_id = c0;
            float x_lo = cb0;
            float x_hi = cb1;
            if (cx < cb0) {
                col_id = c0 - 1.0;
                x_hi = cb0;
                float cjp = (hash(vec2(col_id, row_id * 17.3 + 5.1)) - 0.5) * 0.34;
                float ctp = (hash(vec2(col_id, row_id * 31.7 + 9.4)) - 0.5) * 0.14;
                x_lo = col_id + cjp + ctp * r_cent;
            } else if (cx >= cb1) {
                col_id = c0 + 1.0;
                x_lo = cb1;
                float cjn = (hash(vec2(col_id + 1.0, row_id * 17.3 + 5.1)) - 0.5) * 0.34;
                float ctn = (hash(vec2(col_id + 1.0, row_id * 31.7 + 9.4)) - 0.5) * 0.14;
                x_hi = (col_id + 1.0) + cjn + ctn * r_cent;
            }
            float col_w_m = max((x_hi - x_lo) * mean_col, 0.20);
            float col_f = clamp((cx - x_lo) / max(x_hi - x_lo, 0.001), 0.0, 1.0);

            // Occasional split on wider stones into two smaller nestled setts.
            vec2 stone_id = vec2(col_id, row_id);
            float split_rng = hash(stone_id + vec2(71.3, 19.1));
            if (row_h_m > 0.35 && split_rng > 0.72) {
                float split_pos = mix(0.42, 0.58, hash(stone_id + vec2(14.2, 83.7)));
                if (row_f < split_pos) {
                    row_f = row_f / max(split_pos, 0.001);
                    row_h_m *= split_pos;
                    stone_id.y += 0.25;
                } else {
                    row_f = (row_f - split_pos) / max(1.0 - split_pos, 0.001);
                    row_h_m *= (1.0 - split_pos);
                    stone_id.y += 0.75;
                }
            }

            float sh1 = hash(stone_id + vec2(3.1, 17.7));
            float sh2 = hash(stone_id + vec2(41.3, 9.2));
            float sh3 = hash(stone_id + vec2(11.9, 53.4));

            // Worn rounded corners & hand-chiseled edge wobble in metres.
            float dx_lo_m = col_f * col_w_m;
            float dx_hi_m = (1.0 - col_f) * col_w_m;
            float dy_lo_m = row_f * row_h_m;
            float dy_hi_m = (1.0 - row_f) * row_h_m;
            float dx_m = min(dx_lo_m, dx_hi_m);
            float dy_m = min(dy_lo_m, dy_hi_m);

            float r_corner = mix(0.026, 0.048, sh3);
            float d_stone = (dx_m < r_corner && dy_m < r_corner)
                ? (r_corner - length(vec2(r_corner - dx_m, r_corner - dy_m)))
                : min(dx_m, dy_m);
            float edge_chip = 0.0;
            if (near_detail > 0.005) {
                edge_chip = (vnoise(vec2(along, out_m) * 7.2 + stone_id * 3.7) - 0.5) * 0.011 * near_detail;
            }
            d_stone += edge_chip;

            // Visible recessed old-town mortar joints, smoothly anti-aliased & calmed at distance.
            float joint_hw = mix(0.012, 0.018, sh2);
            float joint_aa = clamp(max(aa_along, aa_in) * 1.25, 0.010, 0.055);
            float stone_mortar = (1.0 - smoothstep(joint_hw, joint_hw + joint_aa, d_stone))
                * mix(0.32, 1.0, mid_detail);
            float bevel_shadow = (1.0 - smoothstep(joint_hw, joint_hw + 0.046, d_stone))
                * (1.0 - stone_mortar * 0.5)
                * mid_detail;
            float bevel_lip = smoothstep(joint_hw + 0.016, joint_hw + 0.045, d_stone)
                * (1.0 - smoothstep(joint_hw + 0.048, joint_hw + 0.095, d_stone))
                * mid_detail;

            // Per-stone aged colour variety (warm sandstone-buff to cool weathered alpine stone).
            vec3 stone_var = mix(vec3(0.92, 0.95, 1.02), vec3(1.08, 1.01, 0.91), sh2);
            float stone_val = mix(0.84, 1.15, sh1);
            float stone_pit = vnoise(vec2(along, out_m) * 3.2 + vec2(sh1 * 13.7, sh3 * 19.3));
            vec3 stone_col = stone_base * stone_var * stone_val * mix(0.94, 1.06, stone_pit);

            // Retain subtle scalar texture nuance without letting large square slab lines dominate.
            float raw_luma = dot(photo_surf, vec3(0.2126, 0.7152, 0.0722));
            float avg_raw_luma = max(dot(avg_surf, vec3(0.2126, 0.7152, 0.0722)), 0.05);
            float subtle_tex = clamp(raw_luma / avg_raw_luma, 0.85, 1.15);
            stone_col *= mix(1.0, subtle_tex, tex_w * 0.18);

            // Macro tonal wash & chiseled edge bevels.
            stone_col *= mix(vec3(0.94, 0.95, 0.98), vec3(1.06, 1.03, 0.98), macro_n);
            stone_col *= mix(0.97, 1.03, patch_n);
            stone_col *= mix(1.0, 0.84, bevel_shadow * 0.85);
            stone_col *= 1.0 + bevel_lip * 0.055;

            // Deep weathered mortar with subtle earthy/damp patina near edges.
            float edge_patina = clamp((1.0 - smoothstep(0.0, 0.75, d_out)) + (1.0 - smoothstep(0.28, 0.85, d_in)), 0.0, 1.0);
            vec3 mortar_col = stone_base * mix(vec3(0.44, 0.43, 0.41), vec3(0.36, 0.38, 0.34), edge_patina * 0.55);
            albedo = mix(stone_col, mortar_col, clamp(stone_mortar * 0.86, 0.0, 0.88));
            joint_mask = stone_mortar;

            // Tactile procedural stone-bevel & subtle per-stone tilt normal (fades calmly with distance).
            if (mid_detail > 0.005) {
                float bx_lo = 1.0 - smoothstep(joint_hw, joint_hw + 0.048, dx_lo_m);
                float bx_hi = 1.0 - smoothstep(joint_hw, joint_hw + 0.048, dx_hi_m);
                float by_lo = 1.0 - smoothstep(joint_hw, joint_hw + 0.048, dy_lo_m);
                float by_hi = 1.0 - smoothstep(joint_hw, joint_hw + 0.048, dy_hi_m);
                float b_mask = (1.0 - stone_mortar) * mid_detail;
                proc_n = (vec2(bx_hi - bx_lo, by_hi - by_lo) * 0.34
                    + (vec2(sh1, sh2) - 0.5) * 0.12) * b_mask;
            }
            proc_n_depth = 0.42 * mix(0.28, 1.0, near_detail);
        }

        // Worn pedestrian centre vs matte stone joints (0.68..0.88 roughness).
        float walk_band = gauss(d_in - 1.45, 1.25);
        float plaza_interior = smoothstep(0.35, 1.6, d_in) * smoothstep(0.30, 1.0, d_out) * 0.55;
        ped_wear = clamp(max(walk_band, plaza_interior), 0.0, 1.0) * is_top;
        albedo *= mix(1.0, 1.03, ped_wear * 0.45 * (1.0 - joint_mask));
        float face_rough = mix(0.79, 0.68, clamp(ped_wear * 0.80 + (macro_n - 0.35) * 0.35, 0.0, 1.0));
        rough = mix(face_rough, 0.88, joint_mask * (0.45 + 0.55 * mid_detail));
    }

    // 1. Chunky hand-cut granite kerb stones (only when band_inner < 4.0 and band_lift > 0.05).
    // At COLOR.a = 1.0 ordinary kerbs look unchanged; ramping COLOR.a -> 0.0 eases seamlessly into gutter row C.
    float kerb_mask = 0.0;
    if (band_inner < 4.0 && band_lift > 0.05) {
        float k_wobble = 0.0;
        if (mid_detail > 0.005) {
            k_wobble = (vnoise(vec2(along * 2.2, 5.7)) - 0.5) * 0.016 * mid_detail;
        }
        float k_width = 0.34 + k_wobble;
        float kerb_aa = clamp(aa_in * 1.2, 0.010, 0.08);
        float kerb_top = is_top * (1.0 - smoothstep(k_width - kerb_aa, k_width + kerb_aa, d_in));
        // Inner vertical riser skirt on wide footways; narrow kerb-only ramps cover top + both skirts.
        float kerb_skirt = (1.0 - is_top)
            * smoothstep(0.10, 0.25, d_out)
            * (1.0 - smoothstep(0.28, 0.38, d_in - skirt_depth));
        float kerb_only = 1.0 - smoothstep(0.45, 0.55, max(d_in - skirt_depth, 0.0) + d_out);
        kerb_mask = clamp(max(kerb_top + kerb_skirt, kerb_only), 0.0, 1.0);

        // Deep mortar & grit trench where footway stones butt against the back of the kerb.
        float back_seam = gauss(d_in - (k_width + 0.008), 0.026) * 0.24 * is_top * mid_detail * lift_t;
        albedo *= 1.0 - back_seam;

        // Shared row-C granite block layout (~0.46..0.82 m) continuous along UV.x.
        vec4 k_blk = granite_block_row(along, 0.64, 0.0, 17.3);
        float k_id = k_blk.x;
        float k_dx_lo = k_blk.y;
        float k_dx_hi = k_blk.z;
        vec2 k_jm = granite_joint_mask(min(k_dx_lo, k_dx_hi), aa_along, 0.015, 0.047, mid_detail);
        float k_joint = k_jm.x;
        float k_end_bevel = k_jm.y;

        float kh3 = hash(vec2(k_id, 81.3));
        vec3 kerb_col = granite_block_color(k_id, vec2(along, out_m), macro_n, near_detail, 0.0);

        // Worn top cross-fall + broken per-block arris highlight (dips cleanly at joints).
        float top_grad = mix(1.04, 0.92, clamp(d_in / 0.34, 0.0, 1.0));
        float arris = gauss(d_in - 0.036, 0.030)
            * is_top
            * mix(0.60, 1.25, kh3)
            * (1.0 - k_joint)
            * mix(0.35, 1.0, mid_detail);
        kerb_col *= mix(1.0, top_grad, is_top);
        kerb_col *= 1.0 + arris * 0.14;
        kerb_col *= mix(1.0, 0.84, k_end_bevel * 0.80);

        // Cool-slate grounding AO down the vertical riser skirt where it meets the gutter.
        float riser_ao = smoothstep(0.0, 0.15, skirt_depth);
        vec3 riser_tint = mix(vec3(0.94, 0.96, 0.99), vec3(0.58, 0.63, 0.72), riser_ao);
        kerb_col *= mix(riser_tint, vec3(1.0), is_top);

        // Deep recessed mortar cuts between kerb blocks (continues across top & riser).
        kerb_col = mix(kerb_col, kerb_col * 0.38, k_joint * 0.86);

        float kerb_rough = mix(0.88, mix(0.80, 0.70, clamp(arris, 0.0, 1.0)), is_top);
        kerb_rough = mix(kerb_rough, 0.93, k_joint * 0.82);
        float kerb_spec = 0.34;
        float k_joint_out = k_joint;

        vec2 kerb_n = vec2(0.0);
        if (mid_detail > 0.005) {
            float kh1 = hash(vec2(k_id, 29.1));
            float kh2 = hash(vec2(k_id, 53.7));
            float kb_lo = 1.0 - smoothstep(0.015, 0.062, k_dx_lo);
            float kb_hi = 1.0 - smoothstep(0.015, 0.062, k_dx_hi);
            kerb_n = (vec2(kb_hi - kb_lo, 0.0) * 0.36
                + (vec2(kh1, kh2) - 0.5) * 0.10) * (1.0 - k_joint) * mid_detail;
        }
        float kerb_n_depth = 0.46 * mix(0.30, 1.0, near_detail);

        if (lift_t < 0.999) {
            vec3 flat_col;
            float flat_rough;
            float flat_spec;
            float flat_joint;
            vec3 flat_norm;
            vec2 row_c_dy = vec2(abs(out_m - 3.0), (out_m <= 3.34) ? (3.34 - out_m) : 1.0);
            shade_flat_granite_block(
                vec2(along, out_m),
                vec2(aa_along, aa_in),
                vec3(macro_n, near_detail, mid_detail),
                vec2(is_top, skirt_depth),
                vec4(0.64, 0.0, 17.3, 0.0),
                row_c_dy,
                vec4(0.88, 0.89, 0.91, 0.72),
                tint,
                flat_col,
                flat_rough,
                flat_spec,
                flat_joint,
                flat_norm
            );
            kerb_col = mix(flat_col, kerb_col, lift_t);
            kerb_rough = mix(flat_rough, kerb_rough, lift_t);
            kerb_spec = mix(flat_spec, kerb_spec, lift_t);
            k_joint_out = mix(flat_joint, k_joint, lift_t);
            kerb_n = mix(flat_norm.xy, kerb_n, lift_t);
            kerb_n_depth = mix(flat_norm.z, kerb_n_depth, lift_t);
        }

        albedo = mix(albedo, kerb_col, kerb_mask);
        rough = mix(rough, kerb_rough, kerb_mask);
        spec = mix(spec, kerb_spec, kerb_mask);
        joint_mask = mix(joint_mask, k_joint_out, kerb_mask);
        ped_wear *= (1.0 - kerb_mask);
        proc_n = mix(proc_n, kerb_n, kerb_mask);
        proc_n_depth = mix(proc_n_depth, kerb_n_depth, kerb_mask);
        norm_mask *= (1.0 - kerb_mask);
    } else if (band_inner >= 4.0 && band_lift > 0.05) {
        // Subtle dressed inner border course on raised civic square inlays (e.g. Market Square).
        float in_aa = clamp(aa_in * 1.2, 0.010, 0.08);
        float inlay_edge = is_top * (1.0 - smoothstep(0.24 - in_aa, 0.24 + in_aa, d_in));
        float inlay_seam = gauss(d_in - 0.24, 0.020) * 0.16 * is_top * mid_detail;
        albedo *= 1.0 - inlay_seam;
        albedo = mix(albedo, albedo * vec3(0.91, 0.92, 0.94), inlay_edge * 0.72);
        rough = mix(rough, 0.82, inlay_edge * 0.65);
    }

    // 2. Flat-laid cut granite gutter (rows A/B/C keyed on absolute out_m) & storm grates.
    float gutter_dish = 0.0;
    if (is_gutter_band) {
        vec4 row_spec;
        vec2 row_dy;
        vec4 row_tone_rough;

        if (out_m < 2.7) {
            // Row A (2.4..2.7): longer cut granite runners with clean joint against the road.
            row_spec = vec4(0.88, 0.27, 31.7, 11.4);
            row_dy = vec2(abs(out_m - 2.4), 2.7 - out_m);
            row_tone_rough = vec4(0.84, 0.85, 0.88, 0.68);
        } else if (out_m < 3.0) {
            // Row B (2.7..3.0): half-bond offset longer runners beside the kerb line.
            row_spec = vec4(0.88, 0.71, 47.9, 23.8);
            row_dy = vec2(out_m - 2.7, 3.0 - out_m);
            row_tone_rough = vec4(0.84, 0.85, 0.88, 0.66);
        } else {
            // Row C (3.0..3.34+): matches ramped kerb at COLOR.a = 0 identically.
            row_spec = vec4(0.64, 0.0, 17.3, 0.0);
            row_dy = vec2(abs(out_m - 3.0), (out_m <= 3.34) ? (3.34 - out_m) : 1.0);
            row_tone_rough = vec4(0.88, 0.89, 0.91, 0.72);
        }

        vec3 g_col;
        float g_rough;
        float g_spec;
        float g_joint;
        vec3 g_norm;
        shade_flat_granite_block(
            vec2(along, out_m),
            vec2(aa_along, aa_in),
            vec3(macro_n, near_detail, mid_detail),
            vec2(is_top, skirt_depth),
            row_spec,
            row_dy,
            row_tone_rough,
            tint,
            g_col,
            g_rough,
            g_spec,
            g_joint,
            g_norm
        );

        albedo = g_col;
        rough = g_rough;
        spec = g_spec;
        joint_mask = g_joint;
        proc_n = g_norm.xy;
        proc_n_depth = g_norm.z;
        norm_mask = 0.0;
        ped_wear = 0.0;

        // Subtle shallow drainage dish across rows A & B (out_m in 2.4..3.0).
        gutter_dish = smoothstep(2.42, 2.58, out_m)
            * (1.0 - smoothstep(2.86, 3.00, out_m))
            * is_top;
        albedo *= mix(vec3(1.0), vec3(0.90, 0.91, 0.93), gutter_dish);
        rough = mix(rough, 0.60, gutter_dish * 0.65 * (1.0 - g_joint));

        // Kerb-toe shadow anchored to out = 3.0; drops where gutter includes flush row C
        // (width > 0.85) or narrows below full width (< 0.56).
        float gutter_w = d_in + d_out;
        float has_kerb_beside = smoothstep(0.56, 0.72, gutter_w)
            * (1.0 - smoothstep(0.78, 0.85, gutter_w));
        float toe_band = (1.0 - smoothstep(0.0, 0.14, max(3.0 - out_m, 0.0)))
            * step(out_m, 3.001)
            * is_top;
        albedo *= mix(1.0, 0.85, toe_band * has_kerb_beside);

        // Forged-iron storm grates every 14 m along UV.x, seated inside row B and hidden
        // wherever the gutter narrows below full width (width = d_in + d_out).
        float grate_fit = smoothstep(0.57, 0.60, gutter_w);
        float g_period = 14.0;
        float g_u = fract((along + 5.0) / g_period) * g_period - 0.5 * g_period;
        float g_v = out_m - 2.84;

        float g_half_u = 0.31;
        float g_half_v = 0.13;
        float g_frame = 0.040;

        float du = abs(g_u);
        float dv = abs(g_v);
        float g_aa_u = clamp(aa_along * 1.15, 0.008, 0.14);
        float g_aa_v = clamp(aa_in * 1.15, 0.008, 0.03);

        float grate_outer = grate_fit * is_top
            * (1.0 - smoothstep(g_half_u - g_aa_u, g_half_u + g_aa_u, du))
            * (1.0 - smoothstep(g_half_v - g_aa_v, g_half_v + g_aa_v, dv));
        float grate_inner = grate_fit * is_top
            * (1.0 - smoothstep(g_half_u - g_frame - g_aa_u, g_half_u - g_frame + g_aa_u, du))
            * (1.0 - smoothstep(g_half_v - g_frame - g_aa_v, g_half_v - g_frame + g_aa_v, dv));

        // Six bold transverse forged-iron bars (~0.092 m pitch), settled cleanly at distance.
        float bar_coord = g_u / 0.092;
        float bar_edge = abs(fract(bar_coord + 0.5) - 0.5);
        float bar_aa = clamp((aa_along / 0.092) * 1.25, 0.04, 0.24);
        float slot = grate_inner * smoothstep(0.23 - bar_aa, 0.23 + bar_aa, bar_edge) * mid_detail;

        float grate_ao = grate_fit * is_top * step(out_m, 3.0)
            * (1.0 - smoothstep(g_half_u, g_half_u + 0.045, du))
            * (1.0 - smoothstep(g_half_v, g_half_v + 0.030, dv))
            * (1.0 - grate_outer)
            * mid_detail;
        albedo *= 1.0 - grate_ao * 0.18;

        vec3 iron_col = srgb_to_linear(vec3(0.185, 0.215, 0.265));
        vec3 slot_col = srgb_to_linear(vec3(0.105, 0.125, 0.155));
        vec3 grate_col = mix(
            mix(iron_col, slot_col, 0.42),
            mix(iron_col, slot_col, slot),
            mid_detail
        );

        albedo = mix(albedo, grate_col, grate_outer);
        rough = mix(rough, mix(0.48, 0.94, slot), grate_outer);
        spec = mix(spec, mix(0.45, 0.05, slot), grate_outer);
        joint_mask = mix(joint_mask, slot, grate_outer);
        proc_n *= (1.0 - grate_outer);
        proc_n_depth *= (1.0 - grate_outer);
    }

    // 3. Outer header stone trim line (d_out < 0.26 m on raised bands) & base skirt contact AO.
    if (band_lift > 0.01) {
        float header_aa = clamp(aa_out * 1.2, 0.010, 0.08);
        float header_band = is_top
            * (1.0 - smoothstep(0.26 - header_aa, 0.26 + header_aa, d_out))
            * (1.0 - kerb_mask);

        float header_seam = gauss(d_out - 0.26, 0.020) * 0.18 * is_top * (1.0 - kerb_mask) * mid_detail;
        albedo *= 1.0 - header_seam;

        float h_pos = along / 0.56;
        float h_id = floor(h_pos);
        float h_f = fract(h_pos);
        float h_aa = clamp((aa_along / 0.56) * 1.25, 0.016, 0.22);
        float h_joint = (1.0 - smoothstep(0.014, 0.014 + h_aa, min(h_f, 1.0 - h_f))) * mid_detail;
        float h_var = mix(0.92, 1.08, hash(vec2(h_id, 41.7)));

        vec3 header_col = albedo * vec3(0.91, 0.92, 0.94) * h_var;
        header_col = mix(header_col, header_col * 0.56, h_joint * 0.78);
        // Grounding plinth/terrain contact darkening right at the outer rim.
        float outer_contact = 1.0 - smoothstep(0.0, 0.16, d_out);
        header_col *= mix(1.0, 0.89, outer_contact);

        albedo = mix(albedo, header_col, header_band * 0.82);
        rough = mix(rough, mix(0.81, 0.90, h_joint), header_band * 0.78);
    }

    // Damp contact AO (-14%) on non-kerb, non-gutter vertical skirts meeting terrain or plinths.
    if (!is_gutter_band) {
        float other_skirt = (1.0 - is_top) * (1.0 - kerb_mask);
        float skirt_ao = smoothstep(0.0, 0.18, skirt_depth);
        albedo *= mix(vec3(1.0), mix(vec3(0.96, 0.96, 0.98), vec3(0.83, 0.85, 0.89), skirt_ao), other_skirt);
        rough = mix(rough, 0.88, other_skirt * 0.70);
    }

    // 4. Weather response synced with road_stylized.gdshader (rain wetness & snow cover).
    if (wetness > 0.001) {
        float wet = clamp(wetness, 0.0, 1.0);
        float wet_top = wet * mix(0.75, 1.0, is_top);
        albedo = mix(albedo, albedo * vec3(0.55, 0.58, 0.63), wet_top);
        float wet_rough_top = mix(0.34, 0.25, smoothstep(0.30, 0.72, macro_n));
        wet_rough_top = mix(wet_rough_top, 0.44, joint_mask * 0.60);
        wet_rough_top = mix(wet_rough_top, 0.20, gutter_dish * 0.75);
        float wet_rough = mix(0.48, wet_rough_top, is_top);
        rough = mix(rough, wet_rough, wet);
        spec = mix(spec, mix(0.44, 0.56, is_top), wet);
    }

    float paving_snow = 0.0;
    if (snow_cover > 0.001) {
        float snow_amt = clamp(snow_cover, 0.0, 1.0);
        float snow_n = mix(macro_n, patch_n, 0.35);
        float top_snow = mix(0.62, 0.92, snow_n) * (1.0 - ped_wear * 0.25) * (1.0 - gutter_dish * 0.20);
        paving_snow = snow_amt * mix(0.18, top_snow, is_top);
        albedo = mix(albedo, vec3(0.66, 0.73, 0.82), paving_snow);
        rough = mix(rough, 0.95, paving_snow * 0.88);
        spec = mix(spec, 0.18, paving_snow * 0.80);
    }

    ALBEDO = albedo;
    ROUGHNESS = clamp(rough, 0.14, 0.98);
    SPECULAR = clamp(spec, 0.04, 0.60);

    float tex_norm_gate = clamp(has_normal, 0.0, 1.0) * norm_mask;
    vec3 proc_norm_enc = normalize(vec3(proc_n, 1.0)) * 0.5 + 0.5;
    NORMAL_MAP = mix(proc_norm_enc, photo_norm, tex_norm_gate);
    float base_norm_depth = mix(proc_n_depth, 0.52 * mix(0.42, 1.0, mid_detail), tex_norm_gate);
    NORMAL_MAP_DEPTH = base_norm_depth * (1.0 - paving_snow * 0.75);
}
