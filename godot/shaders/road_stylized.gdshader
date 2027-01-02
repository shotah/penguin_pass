shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, depth_prepass_alpha;

#include "res://shaders/road_haze.gdshaderinc"

varying vec3 world_pos;
varying float cam_y;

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

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    cam_y = INV_VIEW_MATRIX[3].y;
}

uniform sampler2D surface_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D surface_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float surface_tile = 2.5;
uniform float gravel_tile = 2.8;
uniform float textured = 0.0;
uniform float has_normal = 0.0;
uniform float wetness = 0.0;
uniform float snow_cover = 0.0;
uniform int road_style = 0;
uniform float temple_weather = 0.0;
uniform vec3 verge_color : source_color = vec3(0.49, 0.46, 0.39);
uniform vec3 verge_ground_color : source_color = vec3(0.358, 0.478, 0.238);

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    vec2 across = vec2((u - 0.5) * 7.2, along);
    vec2 surf_uv = across / surface_tile;
    vec3 photo_surf = texture(surface_tex, surf_uv).rgb;
    vec3 photo_norm = vec3(0.5, 0.5, 1.0);
    if (road_style != 0 || temple_weather <= 0.5) {
        photo_norm = texture(surface_normal, surf_uv).rgb;
    }

    float side = step(0.5, u);
    float full_shoulder = smoothstep(0.38, 0.43, from_center);
    float shoulder = full_shoulder;
    float edge_n = vnoise(vec2(along * 0.25, side * 13.7)) * 0.030
        + vnoise(vec2(along * 1.1, side * 29.3 + from_center * 12.0)) * 0.015;
    float verge = smoothstep(0.415, 0.475, from_center + edge_n);

    if (road_style == 0 && temple_weather > 0.5) {
        // Ancient Mayan mossy limestone flagstone causeway (Jungle Temple Road):
        // hand-fitted irregular ashlar & trapezoidal Maya karst limestone blocks,
        // worn twin wheel tracks, soft mossy-humus crevices, encroaching moss &
        // laterite clay, and broken mossy edging stones seamlessly melting into verge.
        float dist = length(VERTEX);
        float near_detail = 1.0 - smoothstep(16.0, 85.0, dist);
        float mid_detail = 1.0 - smoothstep(26.0, 140.0, dist);
        float verge_macro = fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4));
        float verge_grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float verge_fine = 0.5;
        if (near_detail > 0.005) {
            verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));
        }

        float town_shoulder = smoothstep(0.336, 0.350, from_center);
        shoulder = town_shoulder;
        float town_edge_n = (verge_macro - 0.5) * 0.042 - (verge_grit - 0.5) * 0.020;
        verge = smoothstep(0.378, 0.462, from_center + town_edge_n);

        // 1. Hand-fitted irregular ashlar & trapezoidal Mayan paving stones:
        // varied course depths (~0.42-0.72 m along-road), varied stone widths
        // (~0.50-1.05 m across-road), slanted joints, and occasional stacked half-stones.
        vec2 warp_macro = vec2(
            fbm2(across * 0.42 + vec2(4.2, 11.7)) - 0.5,
            fbm2(across * 0.42 + vec2(23.8, 7.3)) - 0.5
        ) * 0.11;
        vec2 warp_chisel = vec2(
            vnoise(across * 2.6 + vec2(17.1, 3.9)) - 0.5,
            vnoise(across * 2.6 + vec2(5.4, 29.2)) - 0.5
        ) * 0.032;
        vec2 slab_p = across + warp_macro + warp_chisel;

        // Variable-height courses via jittered monotonic row boundaries
        float mean_row = 0.56;
        float ry = slab_p.y / mean_row;
        float r0 = floor(ry);
        float rb0 = r0 + (hash(vec2(r0, 13.71)) - 0.5) * 0.38;
        float rb1 = (r0 + 1.0) + (hash(vec2(r0 + 1.0, 13.71)) - 0.5) * 0.38;
        float row_id = r0;
        float y_lo = rb0;
        float y_hi = rb1;
        if (ry < rb0) {
            row_id = r0 - 1.0;
            y_hi = rb0;
            y_lo = row_id + (hash(vec2(row_id, 13.71)) - 0.5) * 0.38;
        } else if (ry >= rb1) {
            row_id = r0 + 1.0;
            y_lo = rb1;
            y_hi = (row_id + 1.0) + (hash(vec2(row_id + 1.0, 13.71)) - 0.5) * 0.38;
        }
        float row_h_m = (y_hi - y_lo) * mean_row;
        float row_f = clamp((ry - y_lo) / max(y_hi - y_lo, 0.001), 0.0, 1.0);

        // Variable-width stones with subtle trapezoidal joint tilt within each course
        float row_h = hash(vec2(row_id, 7.13));
        float row_h2 = hash(vec2(row_id, 19.47));
        float mean_col = mix(0.68, 0.84, row_h);
        float row_stagger = row_h2 * 5.37 + row_h * 1.91;
        float cx = slab_p.x / mean_col + row_stagger;
        float c0 = floor(cx);

        float r_cent = row_f - 0.5;
        float cj0 = (hash(vec2(c0, row_id * 17.3 + 5.1)) - 0.5) * 0.42;
        float ct0 = (hash(vec2(c0, row_id * 31.7 + 9.4)) - 0.5) * 0.28;
        float cb0 = c0 + cj0 + ct0 * r_cent;

        float cj1 = (hash(vec2(c0 + 1.0, row_id * 17.3 + 5.1)) - 0.5) * 0.42;
        float ct1 = (hash(vec2(c0 + 1.0, row_id * 31.7 + 9.4)) - 0.5) * 0.28;
        float cb1 = (c0 + 1.0) + cj1 + ct1 * r_cent;

        float col_id = c0;
        float x_lo = cb0;
        float x_hi = cb1;
        float tilt_lo = ct0;
        float tilt_hi = ct1;
        if (cx < cb0) {
            col_id = c0 - 1.0;
            x_hi = cb0;
            tilt_hi = ct0;
            float cj_p = (hash(vec2(col_id, row_id * 17.3 + 5.1)) - 0.5) * 0.42;
            tilt_lo = (hash(vec2(col_id, row_id * 31.7 + 9.4)) - 0.5) * 0.28;
            x_lo = col_id + cj_p + tilt_lo * r_cent;
        } else if (cx >= cb1) {
            col_id = c0 + 1.0;
            x_lo = cb1;
            tilt_lo = ct1;
            float cj_n = (hash(vec2(col_id + 1.0, row_id * 17.3 + 5.1)) - 0.5) * 0.42;
            tilt_hi = (hash(vec2(col_id + 1.0, row_id * 31.7 + 9.4)) - 0.5) * 0.28;
            x_hi = (col_id + 1.0) + cj_n + tilt_hi * r_cent;
        }
        float col_w_m = (x_hi - x_lo) * mean_col;
        float col_f = clamp((cx - x_lo) / max(x_hi - x_lo, 0.001), 0.0, 1.0);

        // Occasional horizontal sub-split on taller stones into stacked smaller pavers
        float orig_row_h_m = row_h_m;
        vec2 stone_id = vec2(col_id, row_id);
        float split_rng = hash(stone_id + vec2(71.3, 19.1));
        if (row_h_m > 0.54 && split_rng > 0.68) {
            float split_pos = mix(0.40, 0.60, hash(stone_id + vec2(14.2, 83.7)))
                + (col_f - 0.5) * (hash(stone_id + vec2(51.9, 6.4)) - 0.5) * 0.16;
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

        float stone_h1 = hash(stone_id + vec2(3.1, 17.7));
        float stone_h2 = hash(stone_id + vec2(41.3, 9.2));
        float stone_h3 = hash(stone_id + vec2(11.9, 53.4));
        float stone_h4 = hash(stone_id + vec2(29.7, 67.1));

        // Perpendicular distance to slanted joints + worn rounded/chipped corners
        float slope_lo = (tilt_lo * mean_col) / max(orig_row_h_m, 0.15);
        float slope_hi = (tilt_hi * mean_col) / max(orig_row_h_m, 0.15);
        float dx_lo_m = col_f * col_w_m * inversesqrt(1.0 + slope_lo * slope_lo);
        float dx_hi_m = (1.0 - col_f) * col_w_m * inversesqrt(1.0 + slope_hi * slope_hi);
        float dx_m = min(dx_lo_m, dx_hi_m);
        float dy_m = min(row_f, 1.0 - row_f) * row_h_m;

        float r_corner = mix(0.036, 0.072, stone_h3);
        float d_round = (dx_m < r_corner && dy_m < r_corner)
            ? (r_corner - length(vec2(r_corner - dx_m, r_corner - dy_m)))
            : min(dx_m, dy_m);
        float edge_chip = 0.0;
        if (near_detail > 0.005) {
            edge_chip = (vnoise(across * 6.4 + stone_id * 5.7) - 0.5) * 0.016 * near_detail;
        }
        float d_stone = d_round + edge_chip;

        // Central twin riding tracks vs. damp eroded outer third
        float track_wander = (fbm2(vec2(along * 0.032, 4.7)) - 0.5) * 0.022;
        float fc_t = abs(u - 0.5 + track_wander);
        float track_in = exp(-pow((fc_t - 0.085) / 0.058, 2.0));
        float track_out = exp(-pow((fc_t - 0.175) / 0.052, 2.0));
        float riding_track = clamp(track_in + track_out * 0.85, 0.0, 1.0);
        float center_clean = smoothstep(0.26, 0.05, from_center) * 0.55 + riding_track * 0.45;
        float shoulder_erosion = smoothstep(0.18, 0.335, from_center);

        // Uneven recessed mortar gap width (tighter in worn tracks, wider near shoulders)
        float seam_noise = fbm2(across * 2.4 + vec2(12.3, 4.7));
        float seam_fine = vnoise(across * 6.8 + vec2(3.1, 19.4));
        float seam_hw = mix(0.010, 0.025, seam_noise * 0.72 + seam_fine * 0.28)
            - center_clean * 0.003
            + shoulder_erosion * 0.015;
        seam_hw = max(seam_hw, 0.007);
        float seam_aa = mix(0.011, 0.044, 1.0 - mid_detail);
        float mortar = 1.0 - smoothstep(seam_hw, seam_hw + seam_aa, d_stone);
        float mortar_vis = mortar * mix(0.45, 1.0, mid_detail);
        float bevel_shadow = 0.0;
        float bevel_lip = 0.0;
        float crack = 0.0;
        if (mid_detail > 0.005) {
            bevel_shadow = (1.0 - smoothstep(seam_hw, seam_hw + 0.068, d_stone)) * (1.0 - mortar * 0.5);
            bevel_lip = smoothstep(seam_hw + 0.020, seam_hw + 0.062, d_stone)
                * (1.0 - smoothstep(seam_hw + 0.068, seam_hw + 0.145, d_stone));

            // Occasional diagonal split crack on ~26% of stones (soft weathered fissure)
            float crack_sel = step(0.74, stone_h4);
            float crack_ang = mix(0.55, 1.25, stone_h2) * (stone_h1 > 0.5 ? 1.0 : -1.0);
            float crack_off = (stone_h3 - 0.5) * 0.24;
            float crack_warp = (fbm2(across * 4.2 + stone_id * 3.7) - 0.5) * 0.16;
            float crack_line = abs((col_f - 0.5) + (row_f - 0.5) * crack_ang + crack_off + crack_warp);
            crack = crack_sel
                * (1.0 - smoothstep(0.007, 0.026, crack_line))
                * (1.0 - mortar)
                * mid_detail;
        }

        // 2. Cohesive weathered cool-warm Maya limestone (~#68685E..#8E8878 sRGB)
        // Harmonizes directly with pp_jungle_ruin_temple & pp_jungle_ruin_wall karst stone
        // while keeping calm value contrast under the cyclist and jungle canopy.
        vec3 lime_cool_deep = srgb_to_linear(vec3(0.408, 0.408, 0.369));
        vec3 lime_mid = srgb_to_linear(vec3(0.467, 0.459, 0.408));
        vec3 lime_warm = srgb_to_linear(vec3(0.514, 0.494, 0.431));
        vec3 lime_sun = srgb_to_linear(vec3(0.557, 0.533, 0.471));

        vec3 base_a = mix(lime_cool_deep, lime_mid, stone_h1);
        vec3 base_b = mix(lime_mid, lime_sun, stone_h2 * 0.85);
        vec3 stone_col = mix(base_a, base_b, smoothstep(0.18, 0.84, stone_h3 * 0.65 + stone_h1 * 0.35));
        stone_col = mix(stone_col, lime_warm, stone_h4 * 0.32);

        // Broad tropical weathering wash + central twin-track wear vs. damp outer patina
        float macro_wash = fbm2(world_pos.xz * 0.10 + vec2(3.1, 14.7));
        stone_col *= mix(vec3(0.90, 0.92, 0.90), vec3(1.06, 1.04, 1.00), macro_wash);
        stone_col = mix(stone_col, stone_col * vec3(1.07, 1.06, 1.02), center_clean * 0.72);
        float damp_outer = smoothstep(0.18, 0.33, from_center + (macro_wash - 0.5) * 0.09);
        stone_col *= mix(vec3(1.0), vec3(0.84, 0.88, 0.81), damp_outer * 0.65);

        // Layer photo_surf scalar stone grain + sedimentary pitting (no cool cobble hue)
        float surf_luma = dot(photo_surf, vec3(0.2126, 0.7152, 0.0722));
        float tex_grain = mix(1.0, mix(0.91, 1.09, clamp(surf_luma * 1.45, 0.0, 1.0)), textured * 0.60);
        float stone_pit = fbm2(across * 3.1 + vec2(stone_h1 * 13.7, stone_h2 * 19.3));
        float fine_grain = 0.5;
        if (near_detail > 0.005) {
            fine_grain = vnoise(across * 8.2 + vec2(5.1, 11.4));
        }
        stone_col *= tex_grain * mix(0.93, 1.06, stone_pit);
        stone_col *= 1.0 + (fine_grain - 0.5) * 0.07 * near_detail;

        // Crisp chiseled bevel shading + soft diagonal age cracks (boosted in foreground)
        stone_col *= mix(1.0, 0.83, bevel_shadow * (0.62 * mid_detail + 0.24 * near_detail));
        stone_col *= 1.0 + bevel_lip * (0.065 * mid_detail + 0.050 * near_detail);
        stone_col *= 1.0 - crack * (0.20 + 0.08 * near_detail);

        // 3. Soft mossy-humus mortar crevices + creeping jungle moss
        float moss_macro = fbm2(world_pos.xz * 0.26 + vec2(7.4, 19.2));
        float moss_mid = fbm2(world_pos.xz * 0.92 + vec2(31.1, 5.8));
        float moss_fine = vnoise(world_pos.xz * 3.2 + vec2(13.7, 27.3));
        float moss_field = moss_macro * 0.56 + moss_mid * 0.30 + moss_fine * 0.14;

        vec3 mortar_dust = srgb_to_linear(vec3(0.355, 0.342, 0.295));
        vec3 mortar_humus = srgb_to_linear(vec3(0.285, 0.265, 0.215));
        vec3 mortar_moss = srgb_to_linear(vec3(0.225, 0.290, 0.175));
        vec3 earth_base = verge_color * mix(0.84, 1.05, verge_grit);
        vec3 seam_col = mix(
            mix(mortar_humus, mortar_dust, center_clean * 0.65),
            mortar_moss,
            clamp(0.28 + shoulder_erosion * 0.52 + (moss_field - 0.46) * 0.65, 0.0, 1.0)
        );
        float seam_clay_t = smoothstep(0.18, 0.34, from_center) * (1.0 - moss_field * 0.55) * 0.45;
        seam_col = mix(seam_col, earth_base * 0.78, seam_clay_t);
        float mortar_strength = mix(0.68, 0.86, shoulder_erosion);
        vec3 carriage = mix(stone_col, seam_col, clamp(mortar_vis * mortar_strength + crack * 0.22, 0.0, 0.88));

        vec3 moss_deep = srgb_to_linear(vec3(0.165, 0.275, 0.145));
        vec3 moss_lush = srgb_to_linear(vec3(0.265, 0.385, 0.170));
        vec3 moss_col = mix(
            moss_deep,
            moss_lush,
            smoothstep(0.30, 0.78, moss_mid * 0.65 + moss_fine * 0.35)
        );

        // Moss stays clear of worn central wheel tracks, creeps across outer third & crevices
        float edge_moss_reach = smoothstep(
            0.19,
            0.345,
            from_center + (moss_macro - 0.5) * 0.15 + (moss_mid - 0.5) * 0.07
        );
        float edge_moss = smoothstep(0.40, 0.70, edge_moss_reach * 0.82 + moss_field * 0.44)
            * (1.0 - riding_track * 0.72);
        float crevice_pool = (1.0 - smoothstep(seam_hw, seam_hw + 0.11, d_stone))
            * smoothstep(0.44, 0.72, moss_field)
            * mix(0.14, 0.90, smoothstep(0.12, 0.31, from_center))
            * (1.0 - riding_track * 0.65);
        float moss_cov = clamp(max(edge_moss * 0.86, crevice_pool), 0.0, 0.92);

        // Damp lichen halo where moss meets weathered limestone
        float moss_halo = smoothstep(0.16, 0.52, edge_moss_reach * 0.70 + moss_field * 0.40)
            * (1.0 - moss_cov);
        carriage = mix(carriage, carriage * vec3(0.84, 0.90, 0.78), moss_halo * 0.38);
        carriage = mix(carriage, moss_col, moss_cov);

        // 4. Warm terracotta laterite soil dusting & organic clay bleed across outer flagstones
        vec3 earth_col = earth_base * (1.0 + (verge_fine - 0.5) * 0.08 * near_detail);

        float clay_macro = fbm2(world_pos.xz * 0.28 + vec2(43.2, 11.9));
        float clay_detail = fbm2(world_pos.xz * 1.15 + vec2(17.4, 61.3));
        float clay_noise = clay_macro * 0.68 + clay_detail * 0.32;
        float clay_reach = smoothstep(
            0.19,
            0.348,
            from_center + (clay_macro - 0.5) * 0.15 + (clay_detail - 0.5) * 0.05
        );
        float clay_dust = clay_reach
            * mix(0.22, 0.64, clay_noise)
            * (1.0 - moss_cov * 0.60)
            * (1.0 - riding_track * 0.65);
        float clay_crevice = mortar_vis
            * smoothstep(0.16, 0.32, from_center)
            * 0.44
            * (1.0 - moss_cov * 0.55);
        carriage = mix(carriage, earth_col, clamp(clay_dust + clay_crevice, 0.0, 0.76));

        // 5. Broken mossy limestone edging stones matching flagstone scale & tone,
        // with organic fBM laterite clay & moss spilling seamlessly into the verge.
        float edg_macro = fbm2(world_pos.xz * 0.17 + vec2(side * 19.7 + 4.1, 13.3));
        float edg_mean = 0.72;
        float ey = (along + warp_macro.y * 0.8) / edg_mean + side * 0.41;
        float e0 = floor(ey);
        float eb0 = e0 + (hash(vec2(e0, side * 23.1 + 4.3)) - 0.5) * 0.36;
        float eb1 = (e0 + 1.0) + (hash(vec2(e0 + 1.0, side * 23.1 + 4.3)) - 0.5) * 0.36;
        float edg_id = e0;
        float ey_lo = eb0;
        float ey_hi = eb1;
        if (ey < eb0) {
            edg_id = e0 - 1.0;
            ey_hi = eb0;
            ey_lo = edg_id + (hash(vec2(edg_id, side * 23.1 + 4.3)) - 0.5) * 0.36;
        } else if (ey >= eb1) {
            edg_id = e0 + 1.0;
            ey_lo = eb1;
            ey_hi = (edg_id + 1.0) + (hash(vec2(edg_id + 1.0, side * 23.1 + 4.3)) - 0.5) * 0.36;
        }
        float edg_f = clamp((ey - ey_lo) / max(ey_hi - ey_lo, 0.001), 0.0, 1.0);
        float edg_h1 = hash(vec2(edg_id, side * 19.3 + 2.7));
        float edg_h2 = hash(vec2(edg_id, side * 37.1 + 8.3));

        float block_intact = smoothstep(0.46, 0.68, edg_macro * 0.72 + edg_h1 * 0.38);
        float edg_slip = (edg_h2 - 0.5) * 0.018;
        float edg_chip = (fbm2(world_pos.xz * 1.9 + vec2(9.1, 3.7)) - 0.5) * 0.018;
        float edg_in = smoothstep(
            0.296 + edg_slip + edg_chip * 0.6,
            0.310 + edg_slip + edg_chip * 0.6,
            from_center
        );
        float edg_out = 1.0 - smoothstep(
            0.330 + edg_slip + edg_chip * 1.1,
            0.348 + edg_slip + edg_chip * 1.1,
            from_center
        );
        float edg_end_dist = min(edg_f, 1.0 - edg_f);
        float edg_joint = 1.0 - smoothstep(0.030, 0.095, edg_end_dist + edg_chip * 1.5);
        float kerb = edg_in * edg_out * block_intact * (1.0 - edg_joint * 0.85);

        float kerb_seam = exp(-pow((from_center - (0.303 + edg_slip)) / 0.011, 2.0))
            * 0.14
            * block_intact;
        carriage *= 1.0 - kerb_seam;

        float kerb_toe = (1.0 - smoothstep(0.332, 0.372, from_center)) * block_intact;
        vec3 verge_earth = earth_col * mix(1.0, 0.86, kerb_toe);
        float verge_moss_patch = smoothstep(0.46, 0.76, moss_field) * smoothstep(0.30, 0.39, from_center);
        verge_earth = mix(verge_earth, moss_col * 0.92, verge_moss_patch * 0.52);
        float turf_warp = (verge_macro - 0.5) * 0.062 - (verge_grit - 0.5) * 0.026;
        float turf_t = smoothstep(0.345, 0.430, from_center + turf_warp);
        vec3 ground_col = verge_ground_color * mix(0.86, 1.02, verge_grit);
        vec3 verge_col = mix(verge_earth, ground_col, turf_t * 0.66);

        float kerb_t = clamp((from_center - (0.302 + edg_slip)) / 0.038, 0.0, 1.0);
        float kerb_bevel = mix(1.03, 0.86, kerb_t);
        vec3 kerb_col = mix(lime_cool_deep, lime_warm, edg_h1) * mix(0.92, 1.06, stone_pit) * kerb_bevel;
        kerb_col = mix(kerb_col, mortar_moss, edg_joint * 0.60);
        float kerb_moss = smoothstep(0.34, 0.70, moss_field * 0.82 + edg_h2 * 0.30);
        kerb_col = mix(kerb_col, moss_col, kerb_moss * 0.78);
        float toe_dust = smoothstep(0.314, 0.346, from_center) * (0.38 + 0.34 * clay_noise);
        kerb_col = mix(kerb_col, verge_earth, clamp(toe_dust, 0.0, 0.82));

        // Organic broken carriageway edge so terracotta clay & moss spill seamlessly over outer stones
        float edge_break_w = (verge_macro - 0.5) * 0.048
            + (verge_grit - 0.5) * 0.022
            + (moss_mid - 0.5) * 0.016;
        float carriage_w = 1.0 - smoothstep(0.296, 0.340, from_center + edge_break_w);
        vec3 surface_col = mix(verge_col, carriage, carriage_w);
        surface_col = mix(surface_col, kerb_col, kerb);
        float edge_veil = smoothstep(0.285, 0.355, from_center + (clay_macro - 0.5) * 0.08)
            * (1.0 - smoothstep(0.355, 0.410, from_center))
            * smoothstep(0.45, 0.78, clay_noise * 0.65 + moss_field * 0.35);
        surface_col = mix(
            surface_col,
            mix(verge_earth, moss_col, smoothstep(0.45, 0.70, moss_field)),
            edge_veil * 0.35
        );
        ALBEDO = surface_col;

        // 6. Chiseled flagstone bevel normal + subtle stone tilt, matte dry-stone response
        vec2 proc_n = vec2(0.0);
        if (mid_detail > 0.005) {
            float bx_lo = 1.0 - smoothstep(seam_hw, seam_hw + 0.062, dx_lo_m);
            float bx_hi = 1.0 - smoothstep(seam_hw, seam_hw + 0.062, dx_hi_m);
            float bx = bx_hi - bx_lo;
            float by_lo = 1.0 - smoothstep(seam_hw, seam_hw + 0.062, row_f * row_h_m);
            float by_hi = 1.0 - smoothstep(seam_hw, seam_hw + 0.062, (1.0 - row_f) * row_h_m);
            float by = by_hi - by_lo;
            float bevel_mask = (1.0 - mortar) * (1.0 - moss_cov * 0.65) * carriage_w * mid_detail;
            vec2 stone_tilt = (vec2(stone_h1, stone_h2) - 0.5) * (0.15 + 0.06 * near_detail) * bevel_mask;
            proc_n = vec2(bx, by) * (0.28 + 0.16 * near_detail) * bevel_mask + stone_tilt;
            proc_n.x += kerb * (side * 2.0 - 1.0) * 0.20 * mid_detail;
        }
        vec2 surf_dx = dFdx(surf_uv);
        vec2 surf_dy = dFdy(surf_uv);
        vec2 tex_n = vec2(0.0);
        if (near_detail > 0.005) {
            photo_norm = textureGrad(surface_normal, surf_uv, surf_dx, surf_dy).rgb;
            tex_n = (photo_norm.xy * 2.0 - 1.0) * 0.22 * has_normal * carriage_w * near_detail;
        }
        vec3 temple_norm = normalize(vec3(proc_n + tex_n, 1.0));
        NORMAL_MAP = temple_norm * 0.5 + 0.5;
        NORMAL_MAP_DEPTH = mix(0.52, 0.72, near_detail);

        float dry_stone_rough = mix(0.93, 0.90, center_clean * 0.75);
        float matte_rough = mix(
            dry_stone_rough,
            0.97,
            clamp(moss_cov * 0.85 + mortar_vis * 0.75 + clay_dust * 0.65, 0.0, 1.0)
        );
        float wet = clamp(wetness, 0.0, 1.0);
        ALBEDO = mix(ALBEDO, ALBEDO * vec3(0.56, 0.60, 0.64), wet * (1.0 - verge));
        float dry_rough = mix(mix(matte_rough, 0.98, town_shoulder), 0.95, kerb);
        ROUGHNESS = mix(dry_rough, mix(0.36, 0.68, town_shoulder), wet);
        float dry_spec = mix(
            mix(0.09, 0.12, center_clean * 0.75),
            0.03,
            clamp(town_shoulder + moss_cov * 0.75 + mortar_vis * 0.80 + clay_dust * 0.65, 0.0, 1.0)
        );
        SPECULAR = mix(dry_spec, 0.44, wet * (1.0 - town_shoulder));
    } else if (road_style < 2) {
        // Town cobble / brick: weathered carriageway with subtle polished wheel tracks,
        // gutter patina, dressed stone kerb, and calm biome-matched verge synced with
        // terrain.gdshader Layer E.
        float dist = length(VERTEX);
        float near_detail = 1.0 - smoothstep(16.0, 85.0, dist);
        float mid_detail = 1.0 - smoothstep(28.0, 145.0, dist);
        float verge_macro = fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4));
        float verge_grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float verge_fine = 0.5;
        if (near_detail > 0.005) {
            verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));
        }

        float town_shoulder = smoothstep(0.339, 0.347, from_center);
        shoulder = town_shoulder;
        float town_edge_n = (verge_macro - 0.5) * 0.042 - (verge_grit - 0.5) * 0.020;
        verge = smoothstep(0.378, 0.462, from_center + town_edge_n);

        vec3 carriage = mix(photo_surf, photo_surf * vec3(0.52, 0.52, 0.54), 1.0 - textured);
        // Gentle stone-batch weathering so long town streets stay calm without stamping.
        float macro_wash = fbm2(world_pos.xz * 0.055 + vec2(9.1, 23.4));
        carriage *= mix(vec3(0.95, 0.96, 0.98), vec3(1.05, 1.03, 1.00), macro_wash);

        // Subtle worn/polished wheel tracks in each lane + light kerb-gutter dust.
        float track_in = exp(-pow((from_center - 0.105) / 0.046, 2.0));
        float track_out = exp(-pow((from_center - 0.225) / 0.046, 2.0));
        float wheel_wear = clamp(track_in + track_out, 0.0, 1.0) * (1.0 - town_shoulder);
        carriage *= mix(1.0, 1.05, wheel_wear * 0.50);

        float paved_street = 1.0 - COLOR.r;

        float gutter_band = smoothstep(0.265, 0.314, from_center) * (1.0 - town_shoulder);
        float gutter_dust = gutter_band * mix(0.14, 0.38, verge_grit) * (1.0 - paved_street);
        carriage = mix(carriage, verge_color * 0.88, gutter_dust * 0.45);

        float kerb_seam = exp(-pow((from_center - 0.314) / 0.007, 2.0)) * 0.18 * (1.0 - paved_street);
        carriage *= 1.0 - kerb_seam;

        float paved_edge = smoothstep(0.285, 0.340, from_center) * paved_street;
        carriage *= 1.0 - paved_edge * 0.08;

        float kerb_in = smoothstep(0.310, 0.317, from_center);
        float kerb_out = 1.0 - smoothstep(0.339, 0.346, from_center);
        float kerb = kerb_in * kerb_out * (1.0 - paved_street);
        float block_pos = along / 1.35 + side * 0.37;
        float block_id = floor(block_pos);
        float block_f = fract(block_pos);
        float joint = 1.0 - smoothstep(0.0, 0.032, min(block_f, 1.0 - block_f));
        float block_var = mix(0.93, 1.07, hash(vec2(block_id, side * 19.3)));
        float kerb_t = clamp((from_center - 0.314) / 0.030, 0.0, 1.0);
        float kerb_bevel = mix(1.04, 0.88, kerb_t);
        vec3 kerb_stone = road_style == 0
            ? vec3(0.28, 0.295, 0.31)
            : vec3(0.32, 0.295, 0.255);
        vec3 kerb_col = kerb_stone * block_var * kerb_bevel;
        kerb_col = mix(kerb_col, kerb_col * 0.55, joint * 0.70);

        vec3 earth_col = verge_color * mix(0.84, 1.06, verge_grit);
        earth_col *= 1.0 + (verge_fine - 0.5) * 0.08 * near_detail;
        float kerb_toe = 1.0 - smoothstep(0.340, 0.372, from_center);
        earth_col *= mix(1.0, 0.84, kerb_toe);

        float turf_warp = (verge_macro - 0.5) * 0.055 - (verge_grit - 0.5) * 0.024;
        float turf_t = smoothstep(0.352, 0.432, from_center + turf_warp);
        vec3 ground_col = verge_ground_color * mix(0.86, 1.02, verge_grit);
        vec3 verge_col = mix(earth_col, ground_col, turf_t * 0.62);

        float toe_dust = smoothstep(0.332, 0.345, from_center) * (0.28 + 0.22 * verge_grit);
        kerb_col = mix(kerb_col, earth_col, toe_dust);

        float paved_carriage_w = 1.0 - smoothstep(0.344, 0.360, from_center);
        float carriage_w = mix(1.0 - smoothstep(0.324, 0.332, from_center), paved_carriage_w, paved_street);
        vec3 surface_col = mix(verge_col, carriage, carriage_w);
        surface_col = mix(surface_col, kerb_col, kerb);

        float wet = clamp(wetness, 0.0, 1.0);
        surface_col = mix(surface_col, surface_col * vec3(0.55, 0.58, 0.63), wet * (1.0 - verge));
        ALBEDO = surface_col;

        float norm_depth = (road_style == 0 ? 0.55 : 0.48) * mix(0.45, 1.0, mid_detail);
        float norm_gate = has_normal * mix(1.0 - kerb_in, paved_carriage_w, paved_street);
        NORMAL_MAP = mix(vec3(0.5, 0.5, 1.0), photo_norm, norm_gate);
        NORMAL_MAP_DEPTH = norm_depth * norm_gate;

        float stone_rough = mix(0.88, 0.70, wheel_wear * 0.75);
        stone_rough = mix(stone_rough, 0.94, gutter_dust * 0.60);
        float dry_rough = mix(mix(stone_rough, 0.98, town_shoulder), 0.88, kerb);
        ROUGHNESS = mix(dry_rough, mix(0.28, 0.66, town_shoulder), wet);
        SPECULAR = mix(mix(0.46, 0.08, town_shoulder), 0.56, wet * (1.0 - town_shoulder));
    } else if (road_style == 4) {
        // Compacted Bonneville / Salar de Uyuni salt-flats track (road_style == 4):
        // luminous pressed salt crust carved with layered, weaving vehicle & bike
        // tire tracks, subtle raised powdery salt windrows, and organic dissolve
        // directly into the polygonal playa terrain (no harsh asphalt border).
        float dist = length(VERTEX);
        float near_detail = 1.0 - smoothstep(16.0, 82.0, dist);
        float mid_detail = 1.0 - smoothstep(32.0, 175.0, dist);
        float verge_macro = fbm2(world_pos.xz * 0.14 + vec2(17.1, 29.4));
        float verge_grit = fbm2(world_pos.xz * 0.82 + vec2(3.7, 11.2));
        float verge_fine = 0.5;
        if (near_detail > 0.005) {
            verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));
        }

        // Wider organic salt-edge dissolve so the track melts into the dry lake bed.
        float salt_edge_n = (verge_macro - 0.5) * 0.068 - (verge_grit - 0.5) * 0.024;
        verge = smoothstep(0.390, 0.478, from_center + salt_edge_n);
        shoulder = smoothstep(0.34, 0.42, from_center + salt_edge_n * 0.45);

        // Anti-tiled compacted salt crust base albedo & normal.
        vec2 surf_uv_b = across / (surface_tile * 2.35) + vec2(0.37, 0.61);
        float tile_mix = smoothstep(0.25, 0.75, fbm2(across * 0.12 + vec2(11.2, 6.8)));
        vec3 tex_col = mix(photo_surf, texture(surface_tex, surf_uv_b).rgb, tile_mix * 0.48);
        vec3 salt_fallback = srgb_to_linear(vec3(0.875, 0.848, 0.790));
        vec3 surface_col = mix(salt_fallback, tex_col, textured);

        float macro_tone = fbm2(world_pos.xz * 0.032 + vec2(6.3, 21.1));
        surface_col *= mix(vec3(0.95, 0.94, 0.93), vec3(1.04, 1.03, 1.00), macro_tone);
        surface_col *= 1.0 + (verge_fine - 0.5) * 0.05 * near_detail;

        // Primary twin vehicle/support-truck tire tracks weaving gently along the track,
        // each with subtle inner twin-tread compaction so ruts read crisply at 800p.
        float main_drift = (fbm2(vec2(along * 0.022, 4.3)) - 0.5) * 0.044;
        float u_main = u - 0.5 + main_drift;
        float d_pL = u_main + 0.165;
        float d_pR = u_main - 0.165;
        float rut_pL = exp(-pow(d_pL / 0.044, 2.0));
        float rut_pR = exp(-pow(d_pR / 0.044, 2.0));
        float groove_L = exp(-pow((abs(d_pL) - 0.018) / 0.012, 2.0));
        float groove_R = exp(-pow((abs(d_pR) - 0.018) / 0.012, 2.0));
        float primary_ruts = clamp(rut_pL + rut_pR, 0.0, 1.0);
        float primary_grooves = clamp(groove_L + groove_R, 0.0, 1.0);

        // Raised crushed-salt berms flanking the primary wheel ruts.
        float berm_L = exp(-pow((abs(d_pL) - 0.064) / 0.022, 2.0));
        float berm_R = exp(-pow((abs(d_pR) - 0.064) / 0.022, 2.0));
        float rut_berms = clamp(berm_L + berm_R, 0.0, 1.0) * (1.0 - primary_ruts * 0.70);

        // Layered secondary vehicle & braided cyclist tire tracks crossing the salt corridor.
        float w1 = (fbm2(vec2(along * 0.031, 12.7)) - 0.5) * 0.072;
        float w2 = (fbm2(vec2(along * 0.037, 29.4)) - 0.5) * 0.066;
        float w3 = (fbm2(vec2(along * 0.028, 47.1)) - 0.5) * 0.082;
        float w4 = (fbm2(vec2(along * 0.044, 63.8)) - 0.5) * 0.056;

        float d_s1 = (u - 0.5) + 0.255 + w1;
        float d_s2 = (u - 0.5) - 0.250 + w2;
        float d_s3 = (u - 0.5) + 0.082 + w3;
        float d_s4 = (u - 0.5) - 0.074 + w4;
        float d_b1 = (u - 0.5) + 0.018 + sin(along * 0.048 + 1.1) * 0.028 + w2 * 0.35;
        float d_b2 = (u - 0.5) - 0.118 + sin(along * 0.039 + 3.7) * 0.030 + w1 * 0.35;
        float d_b3 = (u - 0.5) + 0.125 + sin(along * 0.043 + 5.2) * 0.026 + w4 * 0.35;
        float d_b4 = (u - 0.5) - 0.022 + sin(along * 0.055 + 2.4) * 0.024 + w3 * 0.35;

        float fade1 = 0.56 + 0.44 * fbm2(vec2(along * 0.019, 8.1));
        float fade2 = 0.54 + 0.46 * fbm2(vec2(along * 0.023, 21.6));
        float fade3 = 0.52 + 0.48 * fbm2(vec2(along * 0.027, 35.9));
        float fade4 = 0.55 + 0.45 * fbm2(vec2(along * 0.031, 51.2));

        float sec_tracks = clamp(
            exp(-pow(d_s1 / 0.028, 2.0)) * fade1 * 0.88
            + exp(-pow(d_s2 / 0.028, 2.0)) * fade2 * 0.86
            + exp(-pow(d_s3 / 0.024, 2.0)) * fade3 * 0.82
            + exp(-pow(d_s4 / 0.024, 2.0)) * fade4 * 0.80
            + exp(-pow(d_b1 / 0.013, 2.0)) * 0.72
            + exp(-pow(d_b2 / 0.013, 2.0)) * 0.68
            + exp(-pow(d_b3 / 0.012, 2.0)) * 0.65
            + exp(-pow(d_b4 / 0.012, 2.0)) * 0.64,
            0.0,
            1.0
        );

        float track_gate = 1.0 - shoulder;
        float all_tracks = clamp(primary_ruts * 0.96 + sec_tracks * 0.76, 0.0, 1.0) * track_gate;
        // Broad packed corridor base under the wheel tracks so the driven path reads
        // clearly from 200 m ahead and from aerial overviews without looking like asphalt.
        float corridor_pack = (1.0 - smoothstep(0.24, 0.34, from_center)) * 0.24;
        // Subtle along-track mineral dust & pressed-tread streaking inside the wheel ruts.
        float rut_streak = fbm2(vec2(u * 30.0, along * 0.18 + 3.7));
        float track_depth = clamp(all_tracks * mix(0.82, 1.16, rut_streak) + primary_grooves * 0.26 * track_gate, 0.0, 1.0);

        // Warm dusty alkali/brine mineral clay pressed up through the salt crust inside
        // the tire tracks — bold contrast against the pale salt pan while keeping the cyclist crisp.
        vec3 track_mineral = srgb_to_linear(vec3(0.495, 0.442, 0.372));
        vec3 track_deep = srgb_to_linear(vec3(0.365, 0.320, 0.268));
        vec3 rut_col = mix(track_mineral, track_deep, clamp(primary_ruts * 0.72 + primary_grooves * 0.35, 0.0, 1.0));
        surface_col = mix(surface_col, track_mineral, corridor_pack);
        surface_col = mix(surface_col, rut_col, clamp(track_depth * 0.80, 0.0, 0.84));

        // Pale crushed-salt windrows beside the ruts and outer track shoulder.
        vec3 salt_powder = srgb_to_linear(vec3(0.915, 0.892, 0.842));
        float outer_windrow = exp(-pow((from_center - 0.320) / 0.030, 2.0)) * (1.0 - verge);
        surface_col = mix(surface_col, salt_powder, clamp(rut_berms * 0.44 + outer_windrow * 0.46, 0.0, 0.56));

        // Soft organic verge transition synced by altitude with terrain.gdshader Layer B8
        // (white salt crust on the flat pan < 2 m, alkali beach 2..18 m, warm desert sand > 18 m).
        float verge_t = smoothstep(0.335, 0.450, from_center + salt_edge_n);
        float salt_pan_t = 1.0 - smoothstep(-0.4, 3.0, world_pos.y);
        float salt_rim_t = smoothstep(0.0, 22.0, world_pos.y);
        vec3 pan_ground = srgb_to_linear(vec3(0.890, 0.866, 0.814));
        vec3 alkali_ground = srgb_to_linear(vec3(0.820, 0.750, 0.642));
        vec3 shore_ground = mix(alkali_ground, verge_ground_color, smoothstep(0.18, 0.82, salt_rim_t));
        vec3 ground_col = mix(shore_ground, pan_ground, salt_pan_t) * mix(0.94, 1.03, verge_grit);
        surface_col = mix(surface_col, ground_col, verge_t * 0.82);

        // Wet weather turns salt flats into a damp mirror-sheen brine pan.
        float wet = clamp(wetness, 0.0, 1.0);
        float brine_pool = 0.0;
        if (wetness > 0.001) {
            brine_pool = smoothstep(0.42, 0.74, fbm2(world_pos.xz * 0.18 + vec2(3.1, 17.8)) + all_tracks * 0.36)
                * smoothstep(0.14, 0.82, wet) * track_gate;
        }
        surface_col = mix(surface_col, surface_col * vec3(0.68, 0.69, 0.72), wet * (1.0 - verge));
        ALBEDO = surface_col;

        // Crisp normal relief: salt crust fractures + depressed tire rut walls.
        vec3 norm_b = texture(surface_normal, surf_uv_b).rgb;
        vec3 tex_n = normalize(mix(photo_norm * 2.0 - 1.0, norm_b * 2.0 - 1.0, tile_mix * 0.42));
        float slope_p = 0.0;
        float slope_s = 0.0;
        if (mid_detail > 0.005) {
            slope_p = (d_pL * rut_pL + d_pR * rut_pR) * 8.5;
            slope_s = (d_s1 * exp(-pow(d_s1 / 0.028, 2.0)) * fade1
                + d_s2 * exp(-pow(d_s2 / 0.028, 2.0)) * fade2
                + d_s3 * exp(-pow(d_s3 / 0.024, 2.0)) * fade3
                + d_s4 * exp(-pow(d_s4 / 0.024, 2.0)) * fade4) * 6.5;
        }
        vec2 combined_n = tex_n.xy * has_normal * (1.0 - brine_pool * 0.72)
            + vec2((slope_p + slope_s * 0.70) * track_gate * mid_detail, 0.0) * 0.36;
        vec3 final_n = normalize(vec3(combined_n, 1.0));
        NORMAL_MAP = final_n * 0.5 + 0.5;
        NORMAL_MAP_DEPTH = 0.54 * mix(0.48, 1.0, near_detail);

        float dry_rough = mix(0.92, 0.76, all_tracks * 0.72);
        dry_rough = mix(dry_rough, 0.96, shoulder * 0.60);
        ROUGHNESS = mix(dry_rough, mix(0.38, 0.16, brine_pool), wet);
        SPECULAR = mix(mix(0.18, 0.28, all_tracks), 0.58, wet * (0.45 + 0.55 * brine_pool));
    } else {
        // Full-width compacted gravel (road_style == 2) or dirt road (road_style == 3):
        // anti-tiling texture, subtle broad tonal variation, gentle wheel ruts,
        // biome-harmonized verge, and native rain wetness.
        float dist = length(VERTEX);
        float near_detail = 1.0 - smoothstep(14.0, 72.0, dist);
        float mid_detail = 1.0 - smoothstep(28.0, 145.0, dist);
        float verge_macro = fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4));
        float verge_grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float verge_fine = 0.5;
        if (near_detail > 0.005) {
            verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));
        }

        vec2 surf_uv_b = across / (surface_tile * 2.1) + vec2(0.41, 0.67);
        float tile_mix = smoothstep(0.28, 0.72, fbm2(across * 0.14 + vec2(13.4, 5.9)));
        vec3 tex_col = mix(photo_surf, texture(surface_tex, surf_uv_b).rgb, tile_mix * 0.45);
        vec3 surface_col = mix(tex_col * 0.85, tex_col, textured);

        float macro_tone = fbm2(world_pos.xz * 0.045 + vec2(6.3, 21.1));
        surface_col *= mix(vec3(0.94, 0.93, 0.92), vec3(1.06, 1.04, 1.01), macro_tone);
        surface_col *= 1.0 + (verge_fine - 0.5) * 0.07 * near_detail;

        float rut_wander = (fbm2(vec2(along * 0.04, side * 9.3 + 2.1)) - 0.5) * 0.022;
        float fc_r = from_center + rut_wander;
        float track_pos = 0.14;
        float track_w = road_style == 2 ? 0.056 : 0.050;
        float track_l = exp(-pow((fc_r - track_pos) / track_w, 2.0));
        float track_r = exp(-pow((fc_r + track_pos) / track_w, 2.0));
        float track = clamp(track_l + track_r, 0.0, 1.0) * (1.0 - shoulder);

        float crown = exp(-pow(fc_r / 0.068, 2.0)) * 0.08;
        float edge_light = smoothstep(0.32, 0.40, from_center) * 0.05;

        surface_col = mix(surface_col, surface_col * vec3(0.84, 0.82, 0.78), track * 0.36);
        surface_col = mix(surface_col, surface_col * vec3(1.05, 1.04, 1.01), crown + edge_light);

        float turf_warp = (verge_macro - 0.5) * 0.052 - (verge_grit - 0.5) * 0.020;
        float turf_t = smoothstep(0.34, 0.44, from_center + turf_warp);
        vec3 verge_earth = verge_color * mix(0.88, 1.06, verge_grit);
        vec3 ground_col = verge_ground_color * mix(0.88, 1.03, verge_grit);
        vec3 edge_blend = mix(verge_earth, ground_col, turf_t * 0.60);
        surface_col = mix(surface_col, edge_blend, smoothstep(0.34, 0.43, from_center + turf_warp) * 0.64);

        float wet = clamp(wetness, 0.0, 1.0);
        float mud_pool = 0.0;
        if (wetness > 0.001) {
            mud_pool = smoothstep(0.45, 0.75, fbm2(world_pos.xz * 0.22 + vec2(3.1, 17.8)) + track * 0.32)
                * smoothstep(0.18, 0.85, wet) * (1.0 - shoulder);
        }
        surface_col = mix(surface_col, surface_col * vec3(0.58, 0.57, 0.56), wet * (1.0 - verge));
        ALBEDO = surface_col;

        vec3 norm_b = texture(surface_normal, surf_uv_b).rgb;
        vec3 tex_n = normalize(mix(photo_norm * 2.0 - 1.0, norm_b * 2.0 - 1.0, tile_mix * 0.40));
        float rut_dir = side * 2.0 - 1.0;
        float rut_slope = (fc_r - track_pos) * track_l * 2.0 * mid_detail;
        vec2 combined_n = tex_n.xy * has_normal * (1.0 - mud_pool * 0.60)
            + vec2(rut_slope * rut_dir, 0.0) * 0.24;
        vec3 final_n = normalize(vec3(combined_n, 1.0));
        NORMAL_MAP = final_n * 0.5 + 0.5;
        float norm_depth = (road_style == 2 ? 0.44 : 0.40) * mix(0.42, 1.0, near_detail);
        NORMAL_MAP_DEPTH = norm_depth;

        float dry_rough = mix(0.95, 0.84, track * 0.65);
        dry_rough = mix(dry_rough, 0.98, shoulder * 0.60);
        ROUGHNESS = mix(dry_rough, mix(0.48, 0.24, mud_pool), wet);
        SPECULAR = mix(0.24, 0.54, mud_pool * 0.60);
    }

    if (snow_cover > 0.001) {
        float road_snow_n = vnoise(vec2(along * 0.16, u * 3.5));
        float edge_snow = smoothstep(0.24, 0.36, from_center + (road_snow_n - 0.5) * 0.10);
        float road_snow = clamp(snow_cover, 0.0, 1.0)
            * clamp(shoulder * 0.94 + edge_snow * 0.48, 0.0, 0.92);
        ALBEDO = mix(ALBEDO, vec3(0.66, 0.73, 0.82), road_snow * (1.0 - verge));
        ROUGHNESS = mix(ROUGHNESS, 0.95, road_snow * 0.85);
    }
    if (haze_start < 100000.0) {
        vec3 haze_col = ALBEDO;
        float haze_rough = ROUGHNESS;
        float haze_spec = SPECULAR;
        apply_road_haze(length(VERTEX), world_pos.y, cam_y, haze_col, haze_rough, haze_spec);
        ALBEDO = haze_col;
        ROUGHNESS = haze_rough;
        SPECULAR = haze_spec;
    }
    ALPHA = 1.0 - verge;
}