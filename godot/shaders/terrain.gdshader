shader_type spatial;
render_mode diffuse_burley, specular_disabled;

varying vec3 world_pos;
varying vec3 world_normal;
varying float cam_y;
varying float v_road_dist;
varying float v_concavity;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float fbm2(vec2 p) {
    float n0 = noise(p);
    vec2 p1 = vec2(p.x * 1.62 - p.y * 1.18, p.x * 1.18 + p.y * 1.62) + vec2(11.7, 23.4);
    return n0 * 0.65 + noise(p1) * 0.35;
}
vec2 noise_grad(vec2 p, float eps) {
    float c = noise(p);
    float gx = (noise(p + vec2(eps, 0.0)) - c) / eps;
    float gz = (noise(p + vec2(0.0, eps)) - c) / eps;
    return vec2(gx, gz);
}
vec3 srgb_to_linear(vec3 c) {
    return pow(max(c, vec3(0.0)), vec3(2.2));
}
vec2 hash22(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}
vec2 salt_voronoi(vec2 p) {
    vec2 n = floor(p);
    vec2 f = fract(p);
    float d1 = 8.0;
    float d2 = 8.0;
    float cid = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 g = vec2(float(i), float(j));
            vec2 o = 0.14 + 0.72 * hash22(n + g);
            vec2 r = g + o - f;
            float d = dot(r, r);
            if (d < d1) {
                d2 = d1;
                d1 = d;
                cid = o.x;
            } else if (d < d2) {
                d2 = d;
            }
        }
    }
    return vec2(sqrt(d2) - sqrt(d1), cid);
}

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    world_normal = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
    cam_y = INV_VIEW_MATRIX[3].y;
    v_road_dist = UV.x;
    v_concavity = UV.y;
}

uniform sampler2D layer0 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer1 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer2 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D layer3 : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D cliff_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D cliff_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform float has_cliff_tex = 0.0;
uniform float cliff_tile_m = 14.0;
uniform float tile0 = 4.0;
uniform float tile1 = 4.0;
uniform float tile2 = 6.0;
uniform float tile3 = 8.0;
uniform vec3 layer_color0 : source_color = vec3(0.31, 0.43, 0.21);
uniform vec3 layer_color1 : source_color = vec3(0.18, 0.34, 0.22);
uniform vec3 layer_color2 : source_color = vec3(0.49, 0.53, 0.58);
uniform vec3 layer_color3 : source_color = vec3(0.93, 0.95, 0.96);
uniform vec3 accent_color : source_color = vec3(0.43, 0.55, 0.28);
uniform vec3 verge_color : source_color = vec3(0.49, 0.46, 0.39);
uniform float textured = 0.0;
uniform float farmland = 0.0;
uniform float desert_mode = 0.0;
uniform float jungle_mode = 0.0;
uniform float volcanic_mode = 0.0;
uniform float coast_mode = 0.0;
uniform float gorge_mode = 0.0;
uniform float fjord_mode = 0.0;
uniform float vineyard_mode = 0.0;
uniform float salt_mode = 0.0;
uniform float harbour_mode = 0.0;
uniform vec3 haze_color : source_color = vec3(0.48, 0.60, 0.69);
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform float ridge_haze_start = 240.0;
uniform float ridge_haze_end = 2000.0;
uniform float ridge_haze_strength = 0.42;
uniform float haze_start = 1800.0;
uniform float haze_end = 5600.0;
uniform float snow_cover = 0.0;

void fragment() {
    float dist = length(VERTEX);
    float far_t = smoothstep(haze_start, haze_end, dist);
    float n_len = length(world_normal);
    vec3 wn_dir = n_len > 0.0001 ? (world_normal / n_len) : vec3(0.0, 1.0, 0.0);
    float ny = clamp(wn_dir.y, -1.0, 1.0);
    float steep = clamp(1.0 - ny, 0.0, 1.0);

    // MSAA evaluates varyings at the pixel center, which can extrapolate COLOR
    // outside [0, 1] on grazing sub-pixel triangles; clamp before splatting.
    vec4 w = clamp(COLOR, vec4(0.0), vec4(1.0));
    float w_sum = max(w.r + w.g + w.b + w.a, 0.001);
    vec4 wn = clamp(w / w_sum, vec4(0.0), vec4(1.0));
    float tex_t = clamp(textured, 0.0, 1.0);
    float snow_mask = clamp(wn.a * tex_t, 0.0, 1.0) * (1.0 - jungle_mode) * (1.0 - volcanic_mode) * (1.0 - coast_mode) * (1.0 - gorge_mode) * (1.0 - vineyard_mode) * (1.0 - salt_mode) * (1.0 - harbour_mode);
    float effective_snow_mask = 0.0;

    // Past haze_end ALBEDO is fully horizon_color, so skip the body and keep only
    // the snow roughness. The cliff masks drop their edge noise here; the residual
    // cliff normal map perturbation is too small to see at this distance.
    if (far_t >= 1.0) {
        ALBEDO = horizon_color;
        if (snow_cover > 0.001) {
            float macro_broad = noise(world_pos.xz * 0.009);
            float macro_mid = noise(world_pos.xz * 0.036 + vec2(17.3, 9.1));
            float patch_t = macro_broad * 0.55 + macro_mid * 0.45;
            float weather_snow = clamp(snow_cover, 0.0, 1.0) * (1.0 - desert_mode) * (1.0 - jungle_mode) * (1.0 - volcanic_mode) * (1.0 - vineyard_mode) * (1.0 - salt_mode) * (1.0 - harbour_mode)
                * smoothstep(0.72, 0.88, ny + (patch_t - 0.5) * 0.10);
            snow_mask = clamp(max(snow_mask, weather_snow * 0.85), 0.0, 1.0);
        }
        float alpine_cliff_mask = 0.0;
        float fjord_cliff_mask = 0.0;
        if (desert_mode < 0.5 && farmland < 0.5 && jungle_mode < 0.5 && volcanic_mode < 0.5 && coast_mode < 0.5 && gorge_mode < 0.5 && fjord_mode < 0.5 && vineyard_mode < 0.5 && salt_mode < 0.5 && harbour_mode < 0.5 && tex_t > 0.01
            && steep > 0.15) {
            alpine_cliff_mask = smoothstep(0.20, 0.38, steep) * tex_t;
        } else if (fjord_mode > 0.5 && tex_t > 0.01 && steep > 0.22) {
            fjord_cliff_mask = smoothstep(0.28, 0.44, steep) * tex_t;
        }
        effective_snow_mask = snow_mask * (1.0 - max(alpine_cliff_mask, fjord_cliff_mask));
    } else {
    float macro_broad = noise(world_pos.xz * 0.009);
    float macro_mid = noise(world_pos.xz * 0.036 + vec2(17.3, 9.1));
    float patch_t = macro_broad * 0.55 + macro_mid * 0.45;
    float near_detail = 1.0 - smoothstep(18.0, 110.0, dist);
    float mid_detail = 1.0 - smoothstep(60.0, 280.0, dist);
    float conc = clamp(v_concavity, -1.0, 1.0);
    vec3 n_pert = vec3(0.0);

    vec3 weighted = layer_color0 * wn.r
        + layer_color1 * wn.g
        + layer_color2 * wn.b
        + layer_color3 * wn.a;
    vec3 direct = srgb_to_linear(w.rgb);
    vec3 base = mix(direct, weighted, tex_t);

    float desert_cliff_mask = 0.0;
    if (desert_mode > 0.5) {
        float strata = smoothstep(0.28, 0.72, fract(world_pos.y * 0.16 + macro_broad * 1.4));
        vec3 sandstone = mix(layer_color1, accent_color, strata * 0.78 + 0.14);
        float cliff_t = smoothstep(0.12, 0.44, steep) * tex_t;
        desert_cliff_mask = cliff_t;
        base = mix(base, sandstone, cliff_t * 0.72);
        float drift = smoothstep(0.24, 0.76, patch_t);
        base *= mix(vec3(0.92, 0.91, 0.94), vec3(1.08, 1.03, 0.94), drift);
    } else if (jungle_mode > 0.5) {
        // Layer B2 — Snow-free tropical rainforest floor (#2F5934), mossy slopes (#24543D),
        // mossy karst rock (#546158), domain-warped dark mossy loam vs sunlit warm fern-green
        // breakup, rich convex laterite cutbanks, and distant rainforest canopy carpet.
        vec3 j_floor = srgb_to_linear(vec3(0.184, 0.349, 0.204)); // #2F5934 forest floor loam
        vec3 j_moss = srgb_to_linear(vec3(0.141, 0.329, 0.239));  // #24543D mossy slope / understory
        vec3 j_rock = srgb_to_linear(vec3(0.329, 0.380, 0.345));  // #546158 mossy karst rock
        vec3 j_loam_dark = srgb_to_linear(vec3(0.168, 0.242, 0.162)); // #2B3E29 deep mossy humus
        vec3 j_earth_loam = srgb_to_linear(vec3(0.280, 0.248, 0.162)); // #473F29 warm leaf-litter loam
        vec3 j_olive_mid = srgb_to_linear(vec3(0.195, 0.338, 0.198)); // #325632 deep emerald-olive moss
        vec3 j_fern_sun = srgb_to_linear(vec3(0.275, 0.420, 0.215));  // #466B37 muted sunlit olive-fern
        vec3 j_shade = srgb_to_linear(vec3(0.145, 0.260, 0.195)); // #254232 humid understory shadow
        vec3 j_crown = srgb_to_linear(vec3(0.285, 0.435, 0.225)); // #496F39 sunlit tropical canopy crown

        float jw_sum = max(wn.r + wn.g + wn.b, 0.001);
        vec3 jw = wn.rgb / jw_sum;
        vec3 jungle_splat = j_floor * jw.r + j_moss * jw.g + j_rock * jw.b;
        base = mix(base, jungle_splat, tex_t);

        float veg_flat = 1.0 - smoothstep(0.13, 0.27, steep);
        float veg_band = clamp(jw.r + jw.g, 0.0, 1.0) * tex_t;
        float veg_mask = clamp(jw.r + jw.g * 0.92, 0.0, 1.0) * tex_t * veg_flat;

        // Domain-warped macro- and mid-scale mossy humus, emerald undergrowth, and dappled
        // canopy shade so open clearings read as lush rainforest floor rather than bright lawn.
        vec2 j_warp = vec2(
            noise(world_pos.xz * 0.014 + vec2(3.1, 11.7)) - 0.5,
            noise(world_pos.xz * 0.014 + vec2(29.4, 7.2)) - 0.5
        ) * 18.0;
        vec2 j_p = world_pos.xz + j_warp;
        float j_macro = fbm2(j_p * 0.018 + vec2(4.3, 17.9));
        float j_mid = fbm2(j_p * 0.052 + vec2(27.3, 49.1));
        float j_dapple = fbm2(j_p * 0.068 + vec2(53.2, 19.6));
        float j_clump = fbm2(world_pos.xz * 0.105 + vec2(61.4, 13.7));

        float floor_t = smoothstep(0.32, 0.68, j_macro * 0.72 + j_mid * 0.28 - conc * 0.22);
        vec3 humus_bed = mix(j_loam_dark, j_earth_loam, smoothstep(0.32, 0.68, j_clump) * 0.72);
        vec3 moss_bed = mix(j_moss, j_olive_mid, smoothstep(0.30, 0.70, j_mid));
        float sun_fern_t = smoothstep(0.46, 0.78, j_mid * 0.60 + j_clump * 0.40);
        vec3 clearing_bed = mix(moss_bed, j_fern_sun, sun_fern_t * 0.78);
        vec3 jungle_floor_col = mix(humus_bed, clearing_bed, floor_t);
        base = mix(base, jungle_floor_col, veg_mask * 0.90);

        // Mid-scale dark mossy humus mottling & warm leaf-litter fringe outside the laterite verge.
        float mid_loam = smoothstep(
            0.44,
            0.70,
            j_mid * 0.58 + j_clump * 0.42 + conc * 0.24
        ) * veg_mask;
        float road_humus = (1.0 - smoothstep(5.5, 16.0, v_road_dist))
            * smoothstep(0.28, 0.66, j_clump) * veg_mask;
        base = mix(base, humus_bed, clamp(mid_loam * 0.64 + road_humus * 0.48, 0.0, 0.80));

        // Organic canopy shadow-dapple across flat open clearings + damp mossy hollows.
        float dapple_t = smoothstep(0.42, 0.72, j_dapple * 0.65 + (1.0 - j_macro) * 0.35) * veg_mask;
        float hollow_t = smoothstep(0.05, 0.44, conc + (0.5 - j_mid) * 0.24) * veg_mask;
        vec3 shade_moss = mix(j_shade, j_loam_dark, 0.42);
        base = mix(base, shade_moss, clamp(dapple_t * 0.54 + hollow_t * 0.48, 0.0, 0.74));

        // Rich warm laterite clay exposure on convex hillsides and uphill roadside cutbanks.
        float bank_slope = smoothstep(0.045, 0.15, steep) * (1.0 - smoothstep(0.24, 0.40, steep));
        float road_bank_boost = (1.0 - smoothstep(6.0, 26.0, v_road_dist)) * 0.24;
        float bank_n = fbm2(world_pos.xz * 0.044 + vec2(11.4, 37.8));
        float bank_detail = noise(world_pos.xz * 0.18 + vec2(3.2, 21.7));
        float laterite_bank = smoothstep(
            0.30,
            0.66,
            bank_n - conc * 0.72 + road_bank_boost
        ) * bank_slope * veg_band;
        vec3 bank_clay = verge_color * mix(vec3(0.76, 0.65, 0.58), vec3(1.18, 0.98, 0.84), bank_detail);
        float bank_strength = clamp(0.52 + road_bank_boost * 0.60, 0.52, 0.66);
        base = mix(base, bank_clay, laterite_bank * bank_strength);
        if (near_detail > 0.005 && laterite_bank > 0.05) {
            vec2 g_bank = noise_grad(world_pos.xz * 0.38 + vec2(19.3, 11.7), 0.26);
            n_pert += vec3(-g_bank.x, 0.0, -g_bank.y) * (0.16 * laterite_bank * near_detail);
        }

        // Near-field painterly loam & mossy humus grain + soft micro-normal.
        if (near_detail > 0.005 && veg_mask > 0.05) {
            float loam_broad = fbm2(world_pos.xz * 0.12 + vec2(7.1, 19.4));
            vec2 loam_rot = vec2(
                world_pos.x * 0.31 - world_pos.z * 0.19,
                world_pos.x * 0.19 + world_pos.z * 0.31
            );
            float loam_fine = noise(loam_rot);
            float loam_grain = loam_broad * 0.55 + loam_fine * 0.45 - 0.5;
            base *= 1.0 + loam_grain * 0.28 * near_detail * veg_mask;
            vec2 g_loam = noise_grad(world_pos.xz * 0.30 + vec2(13.6, 6.2), 0.28);
            n_pert += vec3(-g_loam.x, 0.0, -g_loam.y) * (0.14 * near_detail * veg_mask);
        }

        // Gentle cool-shaded forest vs balanced sunlit macro value roll (no yellow-chartreuse push).
        vec3 j_macro_tint = mix(
            vec3(0.86, 0.94, 0.96),
            vec3(1.02, 1.03, 0.95),
            smoothstep(0.26, 0.74, patch_t)
        );
        base *= mix(vec3(1.0), j_macro_tint, tex_t);

        // Distant rainforest canopy carpet past the 3D tree taper (95..230 m)
        // so far ridges read as layered tropical crowns rather than bare turf.
        float far_canopy_dist = smoothstep(95.0, 230.0, dist);
        if (far_canopy_dist > 0.005) {
            float canopy_slope = 1.0 - smoothstep(0.22, 0.46, steep);
            float canopy_band = clamp(jw.r + jw.g * 0.85, 0.0, 1.0) * tex_t;
            float crown_macro = noise(world_pos.xz * 0.022 + vec2(12.1, 27.6));
            float crown_coarse = noise(world_pos.xz * 0.075 + vec2(4.9, 15.2));
            float crown_fine = noise(world_pos.xz * 0.19 + vec2(33.4, 8.7));
            float crown_mottle = smoothstep(0.24, 0.76, crown_coarse * 0.62 + crown_fine * 0.38);
            vec3 canopy_dark = mix(j_loam_dark, j_shade, 0.48);
            vec3 canopy_mid = mix(j_moss, j_olive_mid, smoothstep(0.28, 0.74, crown_macro));
            vec3 canopy_col = mix(canopy_dark, canopy_mid, crown_mottle);
            canopy_col = mix(canopy_col, j_crown, smoothstep(0.64, 0.90, crown_mottle) * 0.36);
            base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.80);
        }
    } else if (volcanic_mode > 0.5) {
        // Volcanic cinder ash (#4A4548), oxidized scoria (#6B5348), dark slate basalt (#3E444C),
        // and subtle high-rim mineral/sulphur weathering (#C4B45A) with zero green meadow or snow.
        vec3 v_cinder_dark = srgb_to_linear(vec3(0.245, 0.232, 0.244));
        vec3 v_cinder_mid = srgb_to_linear(vec3(0.290, 0.271, 0.282));
        vec3 v_scoria = srgb_to_linear(vec3(0.420, 0.325, 0.282));
        vec3 v_ash_lit = srgb_to_linear(vec3(0.392, 0.365, 0.356));
        vec3 v_sulphur = srgb_to_linear(vec3(0.769, 0.706, 0.353));

        vec2 v_warp = vec2(
            noise(world_pos.xz * 0.012 + vec2(5.7, 13.2)) - 0.5,
            noise(world_pos.xz * 0.012 + vec2(23.1, 8.9)) - 0.5
        ) * 20.0;
        vec2 v_p = world_pos.xz + v_warp;
        float v_macro = fbm2(v_p * 0.016 + vec2(9.1, 21.4));
        float v_mid = fbm2(v_p * 0.048 + vec2(33.7, 11.8));
        float v_scoria_band = smoothstep(0.36, 0.74, v_macro * 0.65 + v_mid * 0.35 - conc * 0.28);

        vec3 ash_floor = mix(v_cinder_dark, v_cinder_mid, smoothstep(0.24, 0.76, patch_t));
        ash_floor = mix(ash_floor, v_ash_lit, smoothstep(0.54, 0.84, v_mid) * 0.38);
        vec3 volcanic_ground = mix(ash_floor, v_scoria, v_scoria_band * 0.72);

        // Restrained mineral/sulphur dust trace near high volcanic rim shoulders (> 75 m).
        float rim_alt = smoothstep(72.0, 128.0, world_pos.y);
        float sulphur_patch = rim_alt * smoothstep(0.68, 0.88, fbm2(world_pos.xz * 0.032 + vec2(41.3, 7.6)))
            * (1.0 - smoothstep(0.20, 0.45, steep));
        volcanic_ground = mix(volcanic_ground, v_sulphur, sulphur_patch * 0.24);

        base = mix(base, volcanic_ground, tex_t * 0.90);

        if (near_detail > 0.005) {
            float ash_grain = fbm2(world_pos.xz * 0.22 + vec2(11.3, 27.9)) * 0.6
                + noise(world_pos.xz * 0.68 + vec2(3.7, 19.1)) * 0.4 - 0.5;
            base *= 1.0 + ash_grain * 0.22 * near_detail * tex_t;
            vec2 g_ash = noise_grad(world_pos.xz * 0.42 + vec2(14.8, 7.3), 0.26);
            n_pert += vec3(-g_ash.x, 0.0, -g_ash.y) * (0.15 * near_detail * tex_t);
        }
    } else if (coast_mode > 0.5) {
        // Coastal strand & headland: wet tide sand (#C2A57A), wind-rippled dry dune sand (#D8BE8A),
        // marram dune turf (#7A8F4A), and weathered headland rock (#8A8176) with zero snow or pine carpet.
        float sand_mask = clamp(wn.r + wn.g, 0.0, 1.0) * (1.0 - smoothstep(0.24, 0.48, steep)) * tex_t;
        float turf_mask = clamp(wn.b, 0.0, 1.0) * (1.0 - smoothstep(0.28, 0.52, steep)) * tex_t;

        vec3 c_macro_tint = mix(
            vec3(0.93, 0.95, 0.98),
            vec3(1.07, 1.03, 0.94),
            smoothstep(0.22, 0.78, patch_t)
        );
        base *= mix(vec3(1.0), c_macro_tint, tex_t);

        // Wind-rippled dune sand micro-shading & soft coastal grass turf variation.
        if (near_detail > 0.005 && sand_mask > 0.04) {
            vec2 dune_p = vec2(world_pos.x * 0.16 + world_pos.z * 0.07, world_pos.z * 0.42 - world_pos.x * 0.12);
            float ripple = sin(dune_p.y * 2.6 + fbm2(dune_p * 0.45) * 2.4) * 0.5 + 0.5;
            float grain = fbm2(world_pos.xz * 0.36 + vec2(7.1, 19.3)) - 0.5;
            base *= 1.0 + ((ripple - 0.5) * 0.10 + grain * 0.14) * near_detail * sand_mask;
            vec2 g_sand = noise_grad(dune_p * 0.85, 0.24);
            n_pert += vec3(-g_sand.x, 0.0, -g_sand.y) * (0.11 * near_detail * sand_mask);
        }
        if (near_detail > 0.005 && turf_mask > 0.04) {
            float turf_grain = fbm2(world_pos.xz * 0.14 + vec2(4.2, 16.5)) - 0.5;
            base *= 1.0 + turf_grain * 0.20 * near_detail * turf_mask;
            vec2 g_turf = noise_grad(world_pos.xz * 0.30 + vec2(8.4, 3.9), 0.28);
            n_pert += vec3(-g_turf.x, 0.0, -g_turf.y) * (0.12 * near_detail * turf_mask);
        }
    } else if (gorge_mode > 0.5) {
        // Temperate limestone river gorge: oak/hornbeam bench turf (#3F5A34), pale limestone
        // bench gravel/scree (#C4B8A4), and cool gorge shade (#2C3C44) with zero alpine snow or wildflowers.
        vec3 g_turf_dark = srgb_to_linear(vec3(0.204, 0.310, 0.180));
        vec3 g_turf_mid = srgb_to_linear(vec3(0.247, 0.353, 0.204));   // #3F5A34 oak bench turf
        vec3 g_turf_sun = srgb_to_linear(vec3(0.322, 0.435, 0.239));   // sunlit clearing grass
        vec3 g_scree_pale = srgb_to_linear(vec3(0.769, 0.722, 0.643)); // #C4B8A4 pale limestone bench
        vec3 g_scree_warm = srgb_to_linear(vec3(0.690, 0.643, 0.561)); // weathered limestone talus
        vec3 g_shade = srgb_to_linear(vec3(0.173, 0.235, 0.267));      // #2C3C44 cool gorge shadow

        float bench_flat = 1.0 - smoothstep(0.16, 0.36, steep);
        float turf_band = clamp(wn.r + wn.g * 0.65, 0.0, 1.0) * tex_t * bench_flat;

        vec2 g_warp = vec2(
            noise(world_pos.xz * 0.015 + vec2(4.1, 16.3)) - 0.5,
            noise(world_pos.xz * 0.015 + vec2(27.8, 9.4)) - 0.5
        ) * 16.0;
        vec2 g_p = world_pos.xz + g_warp;
        float g_macro = fbm2(g_p * 0.020 + vec2(7.2, 19.8));
        float g_mid = fbm2(g_p * 0.056 + vec2(31.4, 13.1));

        vec3 bench_col = mix(g_turf_dark, g_turf_mid, smoothstep(0.28, 0.72, g_macro));
        bench_col = mix(bench_col, g_turf_sun, smoothstep(0.46, 0.78, patch_t * 0.65 + g_mid * 0.35) * 0.68);
        // Pale limestone talus/scree exposure on convex knolls and moderate bench shoulders.
        float scree_slope = smoothstep(0.06, 0.22, steep) * (1.0 - smoothstep(0.26, 0.42, steep));
        float scree_t = smoothstep(0.36, 0.72, g_mid - conc * 0.55 + scree_slope * 0.45) * tex_t;
        vec3 scree_col = mix(g_scree_warm, g_scree_pale, smoothstep(0.30, 0.74, g_macro));
        bench_col = mix(bench_col, scree_col, scree_t * 0.52);

        // Cool gorge shade in concave valley hollows.
        float hollow_t = smoothstep(0.06, 0.48, conc + (0.5 - g_mid) * 0.24) * turf_band;
        bench_col = mix(bench_col, mix(g_turf_dark, g_shade, 0.42), hollow_t * 0.50);
        base = mix(base, bench_col, clamp(turf_band * 0.88 + scree_t * 0.36, 0.0, 0.92));

        if (near_detail > 0.005 && turf_band > 0.04) {
            float g_grain = fbm2(world_pos.xz * 0.14 + vec2(6.3, 18.2)) * 0.6
                + noise(world_pos.xz * 0.42 + vec2(19.1, 5.4)) * 0.4 - 0.5;
            base *= 1.0 + g_grain * 0.22 * near_detail * turf_band;
            vec2 g_n = noise_grad(world_pos.xz * 0.34 + vec2(11.2, 7.6), 0.26);
            n_pert += vec3(-g_n.x, 0.0, -g_n.y) * (0.14 * near_detail * turf_band);
        }

        // Far oak/hornbeam canopy carpet past 3D tree taper (95..230 m).
        float far_canopy_dist = smoothstep(95.0, 230.0, dist);
        if (far_canopy_dist > 0.005) {
            float canopy_slope = 1.0 - smoothstep(0.24, 0.48, steep);
            float canopy_band = clamp(wn.r + wn.g * 0.55, 0.0, 1.0) * tex_t;
            float crown_coarse = noise(world_pos.xz * 0.075 + vec2(5.1, 14.3));
            float crown_fine = noise(world_pos.xz * 0.19 + vec2(27.4, 9.2));
            float crown_mottle = smoothstep(0.24, 0.76, crown_coarse * 0.62 + crown_fine * 0.38);
            vec3 canopy_col = mix(g_turf_dark, g_turf_mid, crown_mottle);
            canopy_col = mix(canopy_col, g_turf_sun, smoothstep(0.62, 0.88, crown_mottle) * 0.34);
            base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.72);
        }
    } else if (fjord_mode > 0.5) {
        // Bright summer Norwegian fjord: vibrant emerald-moss slopes (#4A7836), deep coastal
        // spruce & birch woodland (#2C5832), warm sunlit turf & lichen (#6E8F44), and luminous
        // pale silver-grey gneiss/granite talus (#949BA1) — zero dark cave crush or wildflowers.
        vec3 f_turf_dark = srgb_to_linear(vec3(0.205, 0.380, 0.215));  // lush deep birch-spruce green
        vec3 f_turf_mid = srgb_to_linear(vec3(0.310, 0.495, 0.235));   // vibrant Norwegian fjord green
        vec3 f_turf_sun = srgb_to_linear(vec3(0.455, 0.595, 0.285));   // sunlit highland moss & grass
        vec3 f_heather = srgb_to_linear(vec3(0.495, 0.485, 0.345));    // bright alpine lichen & sedge
        vec3 f_granite_scree = srgb_to_linear(vec3(0.585, 0.610, 0.625)); // pale silver-grey fjord granite scree
        vec3 f_shadow = srgb_to_linear(vec3(0.265, 0.385, 0.435));     // luminous blue-green coastal shade

        // Keep lush Nordic green clinging even onto 35-45 deg fjord drop walls (matching real fjords!)
        float shelf_flat = 1.0 - smoothstep(0.28, 0.52, steep);
        float turf_band = clamp(wn.r + wn.g * 0.90, 0.0, 1.0) * (1.0 - snow_mask) * tex_t * shelf_flat;

        vec2 f_warp = vec2(
            noise(world_pos.xz * 0.014 + vec2(6.3, 19.1)) - 0.5,
            noise(world_pos.xz * 0.014 + vec2(31.2, 7.8)) - 0.5
        ) * 20.0;
        vec2 f_p = world_pos.xz + f_warp;
        float f_macro = fbm2(f_p * 0.018 + vec2(4.7, 13.4));
        float f_mid = fbm2(f_p * 0.056 + vec2(27.9, 16.2));

        // Lower fjord slopes are richer birch/spruce emerald; upper plateau ridges catch pale moss/lichen
        float high_plateau = smoothstep(210.0, 340.0, world_pos.y + (f_macro - 0.5) * 45.0);
        vec3 turf_col = mix(f_turf_dark, f_turf_mid, smoothstep(0.24, 0.72, f_macro));
        turf_col = mix(turf_col, f_turf_sun, smoothstep(0.42, 0.78, patch_t * 0.62 + f_mid * 0.38) * 0.68);
        // Bright highland lichen & weathered scree patches on the 250-320 m fjell plateau
        float heather_t = smoothstep(0.40, 0.76, f_mid - conc * 0.42 + high_plateau * 0.36) * turf_band;
        turf_col = mix(turf_col, f_heather, heather_t * 0.46);
        // Pale silver-grey granite talus fans & scree pockets on steeper shoulders
        float scree_slope = smoothstep(0.16, 0.34, steep) * (1.0 - smoothstep(0.42, 0.58, steep));
        float scree_t = smoothstep(0.38, 0.74, f_mid - conc * 0.45 + scree_slope * 0.42) * (1.0 - snow_mask) * tex_t;
        turf_col = mix(turf_col, f_granite_scree, scree_t * 0.42);
        // Soft blue-green cool fill in concave gullies (luminous, never dark)
        float hollow_t = smoothstep(0.08, 0.52, conc + (0.5 - f_mid) * 0.24) * turf_band;
        turf_col = mix(turf_col, mix(f_turf_dark, f_shadow, 0.32), hollow_t * 0.38);
        base = mix(base, turf_col, clamp(turf_band * 0.92 + scree_t * 0.36, 0.0, 0.94));

        // Natural pale coastal granite shoreline edge right at fjord water level (y < 0.6 m)
        float shore_band = (1.0 - smoothstep(-1.4, 0.55, world_pos.y + (f_mid - 0.5) * 0.8))
            * smoothstep(5.0, 9.5, v_road_dist) * tex_t;
        vec3 wet_shore_col = mix(
            srgb_to_linear(vec3(0.42, 0.47, 0.50)),
            f_granite_scree,
            smoothstep(0.25, 0.78, f_mid)
        );
        base = mix(base, wet_shore_col, shore_band * 0.78);

        if (near_detail > 0.005 && turf_band > 0.04) {
            float f_grain = fbm2(world_pos.xz * 0.14 + vec2(8.1, 15.7)) * 0.58
                + noise(world_pos.xz * 0.40 + vec2(21.3, 6.2)) * 0.42 - 0.5;
            base *= 1.0 + f_grain * 0.20 * near_detail * turf_band;
            vec2 g_f = noise_grad(world_pos.xz * 0.34 + vec2(9.8, 5.1), 0.26);
            n_pert += vec3(-g_f.x, 0.0, -g_f.y) * (0.14 * near_detail * turf_band);
        }

        // Far vibrant emerald birch/spruce canopy carpet clinging to lower/mid fjord walls
        float far_canopy_dist = smoothstep(95.0, 240.0, dist);
        if (far_canopy_dist > 0.005) {
            float canopy_slope = 1.0 - smoothstep(0.32, 0.58, steep);
            float canopy_band = clamp(wn.g + wn.r * 0.68, 0.0, 1.0) * (1.0 - snow_mask) * tex_t;
            float crown_coarse = noise(world_pos.xz * 0.080 + vec2(6.4, 15.2));
            float crown_fine = noise(world_pos.xz * 0.20 + vec2(28.3, 7.9));
            float crown_mottle = smoothstep(0.22, 0.78, crown_coarse * 0.62 + crown_fine * 0.38);
            vec3 sp_dark = srgb_to_linear(vec3(0.195, 0.365, 0.215));
            vec3 sp_lit = srgb_to_linear(vec3(0.345, 0.515, 0.255));
            vec3 canopy_col = mix(sp_dark, sp_lit, crown_mottle);
            base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.72);
        }
    } else if (vineyard_mode > 0.5) {
        // Layer B7 — Tuscan / Piedmont quilted hillside wine country (`vineyard_rows`):
        // warm tilled terracotta loam (#8A6A45), sunlit chalk-ochre terrace earth (#A48862),
        // lush olive vine cover (#4F6B38), and gentle directional vine-row contour striping.
        vec3 v_soil = srgb_to_linear(vec3(0.541, 0.416, 0.271));   // #8A6A45 terrace earth
        vec3 v_chalk = srgb_to_linear(vec3(0.643, 0.533, 0.384));  // #A48862 warm sunlit loam
        vec3 v_leaf = srgb_to_linear(vec3(0.310, 0.420, 0.220));   // #4F6B38 vine leaf green
        vec3 v_sage = srgb_to_linear(vec3(0.412, 0.494, 0.275));   // #697E46 sunlit hillside sage
        vec3 v_terracotta = srgb_to_linear(vec3(0.510, 0.365, 0.235)); // warm clay hollow
        vec3 v_stone = srgb_to_linear(vec3(0.549, 0.518, 0.455));  // #8C8474 terrace stone

        float vw_sum = max(wn.r + wn.g + wn.b, 0.001);
        vec3 vw = wn.rgb / vw_sum;
        vec3 vine_splat = v_soil * vw.r + v_leaf * vw.g + v_stone * vw.b;
        base = mix(base, vine_splat, tex_t);

        float slope_soft = 1.0 - smoothstep(0.18, 0.44, steep);
        float vine_band = clamp(vw.r + vw.g, 0.0, 1.0) * tex_t * slope_soft;

        // Organic hillside vineyard parcels with contour-friendly vine rows and earth headlands.
        float p_w = 128.0;
        float p_h = 152.0;
        vec2 v_warp = vec2(
            fbm2(world_pos.xz * 0.0075 + vec2(4.2, 11.8)) - 0.5,
            fbm2(world_pos.xz * 0.0075 + vec2(23.1, 6.7)) - 0.5
        ) * 16.0;
        vec2 vxz = world_pos.xz + v_warp;
        float prow = floor((vxz.y + 19.4) / p_h);
        float pshift = hash(vec2(prow, 29.0)) * p_w * 0.42;
        float pcol = floor((vxz.x + 13.7 + pshift) / p_w);
        vec2 pcell = vec2(
            (vxz.x + 13.7 + pshift) - pcol * p_w,
            (vxz.y + 19.4) - prow * p_h
        );
        float pid = floor(hash(vec2(pcol * 1.73 + 4.3, prow * 2.41 + 9.1)) * 4.0);
        vec3 parcel_soil = v_soil;
        vec3 parcel_row = v_leaf;
        if (pid > 0.5) {
            parcel_soil = v_chalk;
            parcel_row = mix(v_leaf, v_sage, 0.55);
        }
        if (pid > 1.5) {
            parcel_soil = v_terracotta;
            parcel_row = v_leaf;
        }
        if (pid > 2.5) {
            parcel_soil = mix(v_soil, v_sage, 0.45);
            parcel_row = mix(v_leaf, v_sage, 0.35);
        }

        float pedge_x = min(pcell.x, p_w - pcell.x);
        float pedge_z = min(pcell.y, p_h - pcell.y);
        float headland = 1.0 - smoothstep(1.8, 6.2, min(pedge_x, pedge_z));

        // Gentle parcel row orientation (mostly E-W or gentle diagonal, never harsh checkerboard).
        float orient = hash(vec2(pcol * 3.1 + 1.7, prow * 1.9 + 5.3));
        vec2 rdir = orient < 0.55 ? vec2(0.0, 1.0) : normalize(vec2(0.35, 0.93));
        float row_coord = dot(pcell, rdir);
        float alley_wave = sin(row_coord * 1.38) * 0.5 + 0.5;
        float row_stripe = smoothstep(0.26, 0.74, alley_wave) * (1.0 - headland);
        vec3 parcel_col = mix(parcel_soil, parcel_row, row_stripe * (0.58 + 0.24 * mid_detail));
        // Headland cart track / stone-earth border between vineyard blocks
        vec3 headland_col = mix(v_chalk, v_stone, smoothstep(0.30, 0.72, macro_mid) * 0.45);
        parcel_col = mix(parcel_col, headland_col, headland * 0.78);

        // Convex sunlit warm knolls vs lush shaded hollows
        float knoll_t = smoothstep(0.04, 0.46, -conc + (macro_broad - 0.5) * 0.44);
        parcel_col = mix(parcel_col, mix(v_chalk, v_sage, 0.42), knoll_t * 0.28);
        base = mix(base, parcel_col * mix(vec3(0.94, 0.95, 0.98), vec3(1.06, 1.03, 0.95), patch_t), vine_band * 0.88);

        if (mid_detail > 0.005 && vine_band > 0.04) {
            float ridge_slope = cos(row_coord * 1.38) * (1.0 - headland);
            n_pert += vec3(-rdir.x, 0.0, -rdir.y) * (ridge_slope * 0.13 * mid_detail * vine_band);
            if (near_detail > 0.005) {
                float v_grain = fbm2(world_pos.xz * 0.16 + vec2(7.3, 14.9)) * 0.55
                    + noise(world_pos.xz * 0.42 + vec2(19.2, 5.8)) * 0.45 - 0.5;
                base *= 1.0 + v_grain * 0.18 * near_detail * vine_band;
            }
        }

        // Distant quilted wine-country hillside carpet past 3D vine taper (115..260 m).
        float far_vine_dist = smoothstep(115.0, 260.0, dist);
        if (far_vine_dist > 0.005) {
            float far_mottle = smoothstep(0.24, 0.76, fbm2(world_pos.xz * 0.045 + vec2(9.2, 21.4)));
            vec3 far_quilt = mix(mix(v_leaf, v_soil, 0.36), mix(v_sage, v_chalk, 0.40), far_mottle);
            base = mix(base, far_quilt, far_vine_dist * vine_band * 0.58);
        }
    } else if (salt_mode > 0.5) {
        // Layer B8 — Luminous dry-lake salt playa (`salt_playa`):
        // polygonal ivory evaporite crust (#E8E2D4) with mineral crack ridges (#BEB099)
        // across the flat basin floor, dusty alkali shore rim (#D8C7AD), and warm
        // ochre-terracotta desert sandstone (#C4854E) on the outer mesa rim & shelf climb.
        vec3 s_plate = srgb_to_linear(vec3(0.895, 0.872, 0.820));  // luminous salt plate #E4DEC8
        vec3 s_sheen = srgb_to_linear(vec3(0.922, 0.905, 0.862));  // sunlit evaporite highlight
        vec3 s_brine = srgb_to_linear(vec3(0.790, 0.735, 0.648));  // faint mineral brine wash
        vec3 s_ridge = srgb_to_linear(vec3(0.710, 0.662, 0.588));  // polygonal salt-crust seam
        vec3 s_alkali = srgb_to_linear(vec3(0.825, 0.758, 0.652)); // dusty alkali pan rim
        vec3 s_mesa_sand = srgb_to_linear(vec3(0.765, 0.595, 0.425)); // warm outer desert sand
        vec3 s_mesa_rock = srgb_to_linear(vec3(0.680, 0.435, 0.275)); // stratified mesa sandstone

        float sw_sum = max(wn.r + wn.g + wn.b, 0.001);
        vec3 sw = wn.rgb / sw_sum;
        vec3 salt_splat = s_plate * sw.r + s_alkali * sw.g + s_mesa_rock * sw.b;
        base = mix(base, salt_splat, tex_t);

        float flat_t = 1.0 - smoothstep(0.06, 0.24, steep);
        float alt_warp = (macro_broad - 0.5) * 2.2 + (macro_mid - 0.5) * 0.9;
        // Flat dry-lake floor sits below y ~ 0.6 m; alkali rim transitions cleanly up to ~20 m.
        float pan_mask = (1.0 - smoothstep(-0.6, 2.8, world_pos.y + alt_warp)) * flat_t * tex_t;
        float rim_t = smoothstep(-0.4, 24.0, world_pos.y + alt_warp);

        // Outer rim & Mesa Shelf ground: dusty alkali beach fading into warm desert sand.
        vec3 shore_col = mix(s_alkali, s_mesa_sand, smoothstep(0.18, 0.82, rim_t));
        float drift = smoothstep(0.24, 0.76, patch_t);
        shore_col *= mix(vec3(0.93, 0.92, 0.94), vec3(1.06, 1.02, 0.95), drift);
        base = mix(base, shore_col, flat_t * tex_t * (1.0 - pan_mask * 0.94));

        if (pan_mask > 0.01) {
            // Two-scale warped Voronoi polygonal salt crust: broad 9 m plates readable from
            // the 136 m Mesa Shelf overlook + crisp 2.6 m evaporite polygons near the road.
            vec2 s_warp = vec2(
                fbm2(world_pos.xz * 0.018 + vec2(4.1, 13.7)) - 0.5,
                fbm2(world_pos.xz * 0.018 + vec2(27.3, 6.2)) - 0.5
            ) * 1.8;
            vec2 v_macro = salt_voronoi((world_pos.xz + s_warp) * 0.115);
            float ridge_macro = 1.0 - smoothstep(0.025, 0.105, v_macro.x);
            float plate_tint = (v_macro.y - 0.5) * 0.055;

            float brine_n = fbm2(world_pos.xz * 0.0055 + vec2(11.3, 29.7));
            float evaporite = smoothstep(0.32, 0.74, brine_n);
            vec3 pan_col = mix(s_plate, s_sheen, evaporite * 0.58) * (1.0 + plate_tint);
            pan_col = mix(pan_col, s_brine, smoothstep(0.58, 0.86, patch_t) * 0.26);

            float ridge_strength = ridge_macro * (0.42 + 0.34 * mid_detail);
            if (mid_detail > 0.01) {
                vec2 v_fine = salt_voronoi((world_pos.xz + s_warp * 0.45) * 0.37);
                float ridge_fine = 1.0 - smoothstep(0.030, 0.125, v_fine.x);
                ridge_strength = max(ridge_strength, ridge_fine * 0.64 * mid_detail);
                if (near_detail > 0.01) {
                    vec2 g_salt = noise_grad(world_pos.xz * 0.46 + vec2(7.3, 19.1), 0.24);
                    n_pert += vec3(-g_salt.x, 0.0, -g_salt.y) * (0.09 * ridge_fine * near_detail * pan_mask);
                }
            }
            pan_col = mix(pan_col, s_ridge, clamp(ridge_strength, 0.0, 0.78));
            base = mix(base, pan_col, pan_mask * 0.96);
        }
    } else if (harbour_mode > 0.5) {
        // Layer B9 — Working temperate harbour town (`harbour_quay`):
        // warm weathered quay granite/gravel apron (#8A8478 / #9D9689) along the low waterfront,
        // maritime coastal downs turf (#4A6A38 / #637E44) with warm sandy-loam knolls on the
        // hillside above the quay, and cool sea-mist slate shade (#314556) in hollows — zero snow.
        vec3 h_quay_light = srgb_to_linear(vec3(0.615, 0.588, 0.535)); // sun-bleached quay gravel
        vec3 h_quay_mid = srgb_to_linear(vec3(0.541, 0.518, 0.471));   // #8A8478 harbour quay stone
        vec3 h_turf_dark = srgb_to_linear(vec3(0.245, 0.365, 0.210));  // rich coastal shade grass
        vec3 h_turf_mid = srgb_to_linear(vec3(0.320, 0.455, 0.255));   // maritime downs turf
        vec3 h_turf_sun = srgb_to_linear(vec3(0.455, 0.555, 0.295));   // sunlit harbour clover
        vec3 h_loam = srgb_to_linear(vec3(0.545, 0.490, 0.375));       // dry coastal terrace earth
        vec3 h_shade = srgb_to_linear(vec3(0.192, 0.271, 0.337));      // #314556 cool maritime shade

        float flat_t = 1.0 - smoothstep(0.18, 0.40, steep);
        vec2 h_warp = vec2(
            noise(world_pos.xz * 0.016 + vec2(5.2, 17.8)) - 0.5,
            noise(world_pos.xz * 0.016 + vec2(29.1, 8.4)) - 0.5
        ) * 14.0;
        vec2 h_p = world_pos.xz + h_warp;
        float h_macro = fbm2(h_p * 0.022 + vec2(6.4, 15.9));
        float h_mid = fbm2(h_p * 0.064 + vec2(23.1, 11.7));

        // Low quay apron (below ~7 m, plus roadside shoulder) reads as dressed harbour stone & gravel;
        // upper hillside terraces transition into lush coastal downs turf.
        float quay_elev = 1.0 - smoothstep(2.5, 9.5, world_pos.y + (h_macro - 0.5) * 3.5);
        float road_apron = 1.0 - smoothstep(5.5, 16.0, v_road_dist);
        float quay_mask = clamp(max(quay_elev, road_apron * 0.55 * (1.0 - smoothstep(8.0, 22.0, world_pos.y))), 0.0, 1.0);

        vec3 quay_col = mix(h_quay_mid, h_quay_light, smoothstep(0.28, 0.74, h_mid * 0.6 + patch_t * 0.4));
        vec3 turf_col = mix(h_turf_dark, h_turf_mid, smoothstep(0.24, 0.74, h_macro));
        turf_col = mix(turf_col, h_turf_sun, smoothstep(0.44, 0.78, patch_t * 0.62 + h_mid * 0.38) * 0.62);
        float loam_t = smoothstep(0.08, 0.44, -conc + (h_mid - 0.5) * 0.38);
        turf_col = mix(turf_col, h_loam, loam_t * 0.34);
        float hollow_t = smoothstep(0.06, 0.48, conc + (0.5 - h_mid) * 0.24);
        turf_col = mix(turf_col, mix(h_turf_dark, h_shade, 0.38), hollow_t * 0.44);

        vec3 harbour_col = mix(turf_col, quay_col, quay_mask);
        base = mix(base, harbour_col, flat_t * tex_t * 0.90);

        if (near_detail > 0.005 && flat_t > 0.05) {
            float h_grain = fbm2(world_pos.xz * 0.18 + vec2(4.9, 13.3)) * 0.6
                + noise(world_pos.xz * 0.48 + vec2(17.2, 6.8)) * 0.4 - 0.5;
            base *= 1.0 + h_grain * 0.20 * near_detail * flat_t * tex_t;
            vec2 g_h = noise_grad(world_pos.xz * 0.36 + vec2(9.1, 4.7), 0.25);
            n_pert += vec3(-g_h.x, 0.0, -g_h.y) * (0.13 * near_detail * flat_t * tex_t);
        }
    } else if (farmland < 0.5) {
        // Layer B — 4-tone stylized alpine meadow & forest floor, wildflowers, turf grain, and rock strata.
        float meadow_flat = 1.0 - smoothstep(0.18, 0.44, steep);
        float eco_mask = clamp(wn.r + wn.g * 0.85, 0.0, 1.0) * tex_t * meadow_flat * (1.0 - snow_mask);
        float meadow_sun = smoothstep(0.24, 0.76, patch_t) * meadow_flat;
        base = mix(base, accent_color, meadow_sun * clamp(wn.r + wn.g * 0.48, 0.0, 1.0) * tex_t * 0.78);

        float fern_n = fbm2(world_pos.xz * 0.024 + vec2(31.7, 53.2));
        vec3 sage_fern = srgb_to_linear(vec3(0.19, 0.34, 0.21));
        base = mix(base, sage_fern, smoothstep(0.48, 0.76, fern_n) * eco_mask * 0.64);

        vec3 dry_knoll = mix(
            srgb_to_linear(vec3(0.46, 0.44, 0.25)),
            srgb_to_linear(vec3(0.56, 0.54, 0.29)),
            wn.r
        );
        float knoll_t = smoothstep(0.04, 0.46, -conc + (macro_broad - 0.5) * 0.48) * eco_mask;
        base = mix(base, dry_knoll, knoll_t * 0.62);

        vec3 damp_moss = srgb_to_linear(vec3(0.16, 0.31, 0.18));
        float hollow_t = smoothstep(0.06, 0.52, conc + (0.5 - macro_mid) * 0.30) * eco_mask;
        base = mix(base, damp_moss, hollow_t * 0.58);

        // Subtle painterly wildflower washes on sunny low-altitude flats.
        float wf_zone = smoothstep(0.45, 0.68, wn.r)
            * (1.0 - smoothstep(0.14, 0.23, steep))
            * (1.0 - smoothstep(0.02, 0.10, snow_mask))
            * tex_t * mid_detail;
        if (wf_zone > 0.01) {
            float wf_patch = smoothstep(0.50, 0.76, noise(world_pos.xz * 0.044 + vec2(61.3, 14.9)));
            float wf_gold = smoothstep(0.66, 0.86, noise(world_pos.xz * 0.24 + vec2(7.1, 19.3)))
                * wf_patch * wf_zone;
            float wf_lav = smoothstep(0.70, 0.88, noise(world_pos.xz * 0.19 + vec2(43.8, 27.6)))
                * (1.0 - wf_patch * 0.45) * smoothstep(0.46, 0.72, macro_mid) * wf_zone;
            base = mix(base, srgb_to_linear(vec3(0.84, 0.73, 0.30)), wf_gold * 0.38);
            base = mix(base, srgb_to_linear(vec3(0.62, 0.56, 0.76)), wf_lav * 0.32);
        }

        // Multi-scale painterly turf grain + soft brushy micro-normal (faded by near_detail).
        float grass_ground = clamp(wn.r + wn.g, 0.0, 1.0) * (1.0 - snow_mask) * meadow_flat * tex_t;
        if (near_detail > 0.005 && grass_ground > 0.05) {
            float turf_broad = fbm2(world_pos.xz * 0.11 + vec2(5.4, 13.8));
            vec2 turf_rot = vec2(
                world_pos.x * 0.34 - world_pos.z * 0.21,
                world_pos.x * 0.21 + world_pos.z * 0.34
            );
            float turf_fine = noise(turf_rot);
            float turf_grain = turf_broad * 0.55 + turf_fine * 0.45 - 0.5;
            base *= 1.0 + turf_grain * 0.23 * near_detail * grass_ground;
            vec2 g_turf = noise_grad(world_pos.xz * 0.32 + vec2(9.2, 4.7), 0.28);
            n_pert += vec3(-g_turf.x, 0.0, -g_turf.y) * (0.14 * near_detail * grass_ground);
        }

        vec3 macro_tint = mix(vec3(0.92, 0.95, 1.0), vec3(1.07, 1.04, 0.95), patch_t);
        base *= mix(macro_tint, vec3(1.0), snow_mask * 0.8);

        // Canopy-matched far forest floor: beyond the 3D tree taper (95..230 m),
        // blend gentle-to-moderate wooded slopes toward a dappled pine-canopy tone
        // so distant ridges read as continuous alpine conifer forest instead of lawn.
        float far_canopy_dist = smoothstep(95.0, 230.0, dist);
        if (far_canopy_dist > 0.005) {
            float canopy_slope = 1.0 - smoothstep(0.28, 0.56, steep);
            float canopy_band = clamp(wn.g + wn.r * 0.65, 0.0, 1.0) * (1.0 - snow_mask) * tex_t;
            float crown_coarse = noise(world_pos.xz * 0.085 + vec2(3.7, 11.4));
            float crown_fine = noise(world_pos.xz * 0.21 + vec2(29.1, 6.3));
            float crown_mottle = crown_coarse * 0.62 + crown_fine * 0.38;
            vec3 canopy_dark = layer_color1 * 0.78;
            vec3 canopy_lit = mix(layer_color1, accent_color * 0.82, 0.36);
            vec3 canopy_col = mix(canopy_dark, canopy_lit, smoothstep(0.24, 0.78, crown_mottle));
            base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.74);
        }
    } else {
        // Layer C — 6-crop furrowed farmland with normal-shaded plow ridges and hedgerow ditches.
        vec3 macro_tint = mix(vec3(0.94, 0.96, 0.99), vec3(1.05, 1.03, 0.95), patch_t);
        base *= macro_tint;

        float cell_x = 190.0;
        float cell_z = 250.0;
        vec2 warp = vec2(
            noise(world_pos.xz * 0.0065 + vec2(3.1, 8.4)) - 0.5,
            noise(world_pos.xz * 0.0065 + vec2(21.7, 5.2)) - 0.5
        ) * 10.0;
        vec2 xz = world_pos.xz + warp;
        float row = floor((xz.y + 23.7) / cell_z);
        float row_shift = hash(vec2(row, 19.0)) * cell_x * 0.45;
        float col = floor((xz.x + 17.3 + row_shift) / cell_x);
        vec2 cell = vec2(
            (xz.x + 17.3 + row_shift) - col * cell_x,
            (xz.y + 23.7) - row * cell_z
        );

        float pid = floor(hash(vec2(col * 1.37 + 5.1, row * 2.13 + 3.7)) * 6.0);
        vec3 plot = srgb_to_linear(vec3(0.76, 0.62, 0.34)); // 0: sun-bleached golden wheat
        float furrow_amp = 0.085;
        float furrow_n_str = 0.14;
        if (pid > 0.5) {
            plot = srgb_to_linear(vec3(0.68, 0.61, 0.46)); // 1: pale harvested stubble
            furrow_amp = 0.08;
            furrow_n_str = 0.15;
        }
        if (pid > 1.5) {
            plot = srgb_to_linear(vec3(0.34, 0.27, 0.20)); // 2: freshly plowed dark loam
            furrow_amp = 0.105;
            furrow_n_str = 0.28;
        }
        if (pid > 2.5) {
            plot = srgb_to_linear(vec3(0.38, 0.40, 0.26)); // 3: dusty late-autumn olive cover
            furrow_amp = 0.07;
            furrow_n_str = 0.12;
        }
        if (pid > 3.5) {
            plot = srgb_to_linear(vec3(0.54, 0.50, 0.33)); // 4: dry weathered prairie grass
            furrow_amp = 0.055;
            furrow_n_str = 0.09;
        }
        if (pid > 4.5) {
            plot = srgb_to_linear(vec3(0.63, 0.49, 0.30)); // 5: weathered ochre-russet fallow
            furrow_amp = 0.085;
            furrow_n_str = 0.15;
        }

        float edge_x = min(cell.x, cell_x - cell.x);
        float edge_z = min(cell.y, cell_z - cell.y);
        float edge = min(edge_x, edge_z);
        float hedge_mask = 1.0 - smoothstep(1.2, 5.5, edge);

        float ns = mod(col + row, 2.0);
        float coord = ns < 1.0 ? cell.x : cell.y;
        vec2 furrow_dir = ns < 1.0 ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
        float fine_phase = coord * 1.15;
        float track_phase = coord * 0.36;
        if (mid_detail > 0.005) {
            float furrow_shade = sin(fine_phase) * near_detail * furrow_amp
                + sin(track_phase) * mid_detail * 0.032;
            plot *= 1.0 + furrow_shade * (1.0 - hedge_mask);
            float furrow_slope = cos(fine_phase) * near_detail * furrow_n_str
                + cos(track_phase) * mid_detail * (furrow_n_str * 0.26);
            n_pert += vec3(-furrow_dir.x, 0.0, -furrow_dir.y)
                * (furrow_slope * tex_t * (1.0 - hedge_mask));
        }

        vec3 hedge_col = mix(
            srgb_to_linear(vec3(0.31, 0.32, 0.22)),
            srgb_to_linear(vec3(0.45, 0.41, 0.28)),
            fbm2(world_pos.xz * 0.18)
        );
        plot = mix(plot, hedge_col, hedge_mask * 0.88);
        if (mid_detail > 0.005 && hedge_mask > 0.02) {
            vec2 edge_dir = edge_x < edge_z
                ? vec2(cell.x < cell_x * 0.5 ? 1.0 : -1.0, 0.0)
                : vec2(0.0, cell.y < cell_z * 0.5 ? 1.0 : -1.0);
            float ditch_ridge = sin(clamp(edge / 5.5, 0.0, 1.0) * 3.14159265);
            n_pert += vec3(edge_dir.x, 0.0, edge_dir.y)
                * (ditch_ridge * 0.18 * hedge_mask * mid_detail * tex_t);
        }

        base = mix(base, plot * mix(vec3(0.94), vec3(1.05), patch_t), 0.86 * tex_t);
    }

    float weather_snow = clamp(snow_cover, 0.0, 1.0) * (1.0 - desert_mode) * (1.0 - jungle_mode) * (1.0 - volcanic_mode) * (1.0 - vineyard_mode) * (1.0 - salt_mode) * (1.0 - harbour_mode)
        * smoothstep(0.72, 0.88, ny + (patch_t - 0.5) * 0.10);
    vec3 weather_snow_col = mix(srgb_to_linear(vec3(0.84, 0.89, 0.94)), layer_color3, 0.55);
    base = mix(base, weather_snow_col, weather_snow * 0.86);
    snow_mask = clamp(max(snow_mask, weather_snow * 0.85), 0.0, 1.0);

    // Layer D — Slope-driven alpine granite cliffs & wind-carved snow sastrugi ripples,
    // plus fluted mossy karst cliffs (#546158) in jungle_canopy mode and cleaved dark
    // basalt cliffs (#3E444C) in volcanic cinder_ash mode.
    float alpine_cliff_mask = 0.0;
    float jungle_cliff_mask = 0.0;
    float volcanic_cliff_mask = 0.0;
    float coast_cliff_mask = 0.0;
    float gorge_cliff_mask = 0.0;
    float fjord_cliff_mask = 0.0;
    float vineyard_cliff_mask = 0.0;
    float salt_cliff_mask = 0.0;
    float harbour_cliff_mask = 0.0;
    float rock_expose = 0.0;
    vec3 alpine_granite = vec3(0.0);
    vec3 jungle_karst = vec3(0.0);
    vec3 volcanic_basalt = vec3(0.0);
    vec3 coast_headland_rock = vec3(0.0);
    vec3 gorge_limestone_rock = vec3(0.0);
    vec3 fjord_slate_rock = vec3(0.0);
    vec3 vineyard_terrace_rock = vec3(0.0);
    vec3 salt_mesa_rock = vec3(0.0);
    vec3 harbour_quay_rock = vec3(0.0);
    vec2 tri_w = vec2(0.5, 0.5);
    if (desert_mode < 0.5 && farmland < 0.5 && jungle_mode < 0.5 && volcanic_mode < 0.5 && coast_mode < 0.5 && gorge_mode < 0.5 && fjord_mode < 0.5 && vineyard_mode < 0.5 && salt_mode < 0.5 && harbour_mode < 0.5 && tex_t > 0.01
        && (steep > 0.15 || (snow_mask > 0.05 && conc < -0.12))) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Broad low-frequency geological massing (~55..75 m) for calm distant cliff planes.
        float broad_xy = fbm2(vec2(world_pos.x * 0.015, world_pos.y * 0.019) + vec2(3.7, 15.2));
        float broad_zy = fbm2(vec2(world_pos.z * 0.015, world_pos.y * 0.019) + vec2(29.4, 8.6));
        float wall_broad = broad_xy * tri_w.y + broad_zy * tri_w.x;

        // Mid-scale triplanar granite structure (~12..18 m), zero XZ stretch on vertical walls.
        float wall_xy = fbm2(vec2(world_pos.x * 0.055, world_pos.y * 0.095) + vec2(13.1, 7.4));
        float wall_zy = fbm2(vec2(world_pos.z * 0.055, world_pos.y * 0.095) + vec2(37.9, 19.2));
        float wall_macro = wall_xy * tri_w.y + wall_zy * tri_w.x;

        // Tilted (~26 deg) cleaved granite facets for painterly Swiss alpine rock planes.
        vec2 f_xy_p = vec2(
            world_pos.x * 0.030 - world_pos.y * 0.015,
            world_pos.x * 0.015 + world_pos.y * 0.036
        );
        vec2 f_zy_p = vec2(
            world_pos.z * 0.030 - world_pos.y * 0.015,
            world_pos.z * 0.015 + world_pos.y * 0.036
        );
        float facet_xy = fbm2(f_xy_p + vec2(51.3, 17.8));
        float facet_zy = fbm2(f_zy_p + vec2(19.6, 43.1));
        float wall_facet = smoothstep(0.24, 0.76, facet_xy * tri_w.y + facet_zy * tri_w.x);

        // Close/mid-range granite grain, faded cleanly with distance so far walls stay calm.
        float wall_detail = 0.5;
        if (mid_detail > 0.005) {
            float fine_xy = noise(vec2(world_pos.x * 0.19, world_pos.y * 0.26) + vec2(5.7, 23.8));
            float fine_zy = noise(vec2(world_pos.z * 0.19, world_pos.y * 0.26) + vec2(41.3, 11.6));
            wall_detail = mix(0.5, fine_xy * tri_w.y + fine_zy * tri_w.x, mid_detail);
        }

        float edge_breakup = (wall_broad - 0.5) * 0.040 + (wall_macro - 0.5) * 0.026;
        float cliff_slope = steep + edge_breakup * smoothstep(0.14, 0.26, steep);
        alpine_cliff_mask = smoothstep(0.20, 0.38, cliff_slope) * tex_t;

        float convex_expose = smoothstep(-0.15, -0.58, conc)
            * smoothstep(0.36, 0.68, wall_macro)
            * snow_mask * tex_t * 0.72;
        rock_expose = clamp(max(alpine_cliff_mask, convex_expose), 0.0, 1.0);

        float cliff_tone = clamp(
            wall_broad * 0.38 + wall_facet * 0.32 + wall_macro * 0.20 + wall_detail * 0.10,
            0.0,
            1.0
        );
        cliff_tone = mix(cliff_tone, smoothstep(0.18, 0.82, cliff_tone), 0.45);
        vec3 granite_dark = srgb_to_linear(vec3(0.24, 0.29, 0.36));
        vec3 granite_mid = srgb_to_linear(vec3(0.36, 0.41, 0.48));
        vec3 granite_lit = srgb_to_linear(vec3(0.46, 0.50, 0.56));
        alpine_granite = cliff_tone < 0.5
            ? mix(granite_dark, granite_mid, cliff_tone * 2.0)
            : mix(granite_mid, granite_lit, (cliff_tone - 0.5) * 2.0);
        float crevice_shade = smoothstep(0.05, 0.65, conc) * alpine_cliff_mask;
        alpine_granite *= mix(vec3(1.0), vec3(0.76, 0.81, 0.90), crevice_shade * 0.55);
    } else if (jungle_mode > 0.5 && tex_t > 0.01 && steep > 0.12) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Broad karst rock massing + cleaved facets + vertical fluting so moderate-to-steep
        // slopes break cleanly into weathered tropical karst rock with mossy crest ledges.
        float kb_xy = fbm2(vec2(world_pos.x * 0.018, world_pos.y * 0.015) + vec2(6.3, 19.7));
        float kb_zy = fbm2(vec2(world_pos.z * 0.018, world_pos.y * 0.015) + vec2(31.2, 11.4));
        float k_broad = kb_xy * tri_w.y + kb_zy * tri_w.x;

        vec2 kf_xy_p = vec2(
            world_pos.x * 0.036 - world_pos.y * 0.016,
            world_pos.x * 0.016 + world_pos.y * 0.038
        );
        vec2 kf_zy_p = vec2(
            world_pos.z * 0.036 - world_pos.y * 0.016,
            world_pos.z * 0.016 + world_pos.y * 0.038
        );
        float k_facet = smoothstep(
            0.26,
            0.74,
            fbm2(kf_xy_p + vec2(47.2, 13.5)) * tri_w.y + fbm2(kf_zy_p + vec2(17.9, 39.4)) * tri_w.x
        );

        float kr_xy = fbm2(vec2(world_pos.x * 0.075, world_pos.y * 0.032) + vec2(15.4, 8.9));
        float kr_zy = fbm2(vec2(world_pos.z * 0.075, world_pos.y * 0.032) + vec2(41.8, 22.1));
        float k_rib = smoothstep(0.24, 0.76, kr_xy * tri_w.y + kr_zy * tri_w.x);

        float k_detail = 0.5;
        if (mid_detail > 0.005) {
            float kf_xy = noise(vec2(world_pos.x * 0.20, world_pos.y * 0.18) + vec2(9.1, 27.3));
            float kf_zy = noise(vec2(world_pos.z * 0.20, world_pos.y * 0.18) + vec2(44.6, 13.8));
            k_detail = mix(0.5, kf_xy * tri_w.y + kf_zy * tri_w.x, mid_detail);
        }

        float edge_breakup = (k_broad - 0.5) * 0.048 + (k_facet - 0.5) * 0.024;
        float convex_outcrop = clamp(-conc, 0.0, 0.55) * 0.055;
        float k_slope = steep + (edge_breakup + convex_outcrop) * smoothstep(0.12, 0.22, steep);
        jungle_cliff_mask = smoothstep(0.16, 0.27, k_slope) * tex_t;
        rock_expose = jungle_cliff_mask;

        float k_tone = clamp(
            k_broad * 0.34 + k_facet * 0.32 + k_rib * 0.22 + k_detail * 0.12,
            0.0,
            1.0
        );
        k_tone = mix(k_tone, smoothstep(0.16, 0.84, k_tone), 0.52);
        vec3 karst_dark = srgb_to_linear(vec3(0.240, 0.278, 0.268));
        vec3 karst_mid = srgb_to_linear(vec3(0.329, 0.380, 0.345));  // #546158 mossy karst rock
        vec3 karst_lit = srgb_to_linear(vec3(0.490, 0.522, 0.472));
        jungle_karst = k_tone < 0.5
            ? mix(karst_dark, karst_mid, k_tone * 2.0)
            : mix(karst_mid, karst_lit, (k_tone - 0.5) * 2.0);

        // Subtle mossy crest ledges on upper rock shoulders and horizontal limestone shelves.
        float crest_band = 1.0 - smoothstep(0.18, 0.31, steep);
        float moss_crest = crest_band * smoothstep(0.44, 0.74, k_broad * 0.55 + macro_mid * 0.45);
        float ledge_shelf = smoothstep(0.72, 0.92, fract(world_pos.y * 0.20 + k_broad * 1.4))
            * (1.0 - smoothstep(0.24, 0.44, steep)) * 0.55;
        float moss_crevice = smoothstep(0.12, 0.62, conc) * 0.32;
        vec3 moss_cap_col = mix(
            srgb_to_linear(vec3(0.175, 0.325, 0.195)),
            srgb_to_linear(vec3(0.260, 0.400, 0.212)),
            smoothstep(0.30, 0.75, macro_broad)
        );
        jungle_karst = mix(
            jungle_karst,
            moss_cap_col,
            clamp(moss_crest * 0.52 + ledge_shelf * 0.42 + moss_crevice, 0.0, 0.46)
        );
    } else if (volcanic_mode > 0.5 && tex_t > 0.01 && steep > 0.12) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // 4-scale organic volcanic geology: broad lava-flow lobes, tilted cleaved basalt
        // fracture planes, vertical columnar fluting, and fine vesicular scoria grain.
        float vb_xy = fbm2(vec2(world_pos.x * 0.018, world_pos.y * 0.015) + vec2(4.2, 18.7));
        float vb_zy = fbm2(vec2(world_pos.z * 0.018, world_pos.y * 0.015) + vec2(27.5, 9.3));
        float v_broad = vb_xy * tri_w.y + vb_zy * tri_w.x;

        vec2 vf_xy_p = vec2(
            world_pos.x * 0.038 - world_pos.y * 0.020,
            world_pos.x * 0.020 + world_pos.y * 0.044
        );
        vec2 vf_zy_p = vec2(
            world_pos.z * 0.038 - world_pos.y * 0.020,
            world_pos.z * 0.020 + world_pos.y * 0.044
        );
        float v_facet = smoothstep(
            0.22,
            0.78,
            fbm2(vf_xy_p + vec2(49.1, 14.3)) * tri_w.y + fbm2(vf_zy_p + vec2(18.6, 41.2)) * tri_w.x
        );

        float vc_xy = fbm2(vec2(world_pos.x * 0.105, world_pos.y * 0.022) + vec2(17.1, 6.2));
        float vc_zy = fbm2(vec2(world_pos.z * 0.105, world_pos.y * 0.022) + vec2(39.4, 21.8));
        float v_col = smoothstep(0.22, 0.78, vc_xy * tri_w.y + vc_zy * tri_w.x);

        float v_detail = 0.5;
        if (mid_detail > 0.005) {
            float vd_xy = noise(vec2(world_pos.x * 0.22, world_pos.y * 0.18) + vec2(8.3, 25.4));
            float vd_zy = noise(vec2(world_pos.z * 0.22, world_pos.y * 0.18) + vec2(43.2, 12.1));
            v_detail = mix(0.5, vd_xy * tri_w.y + vd_zy * tri_w.x, mid_detail);
        }

        // Organic jagged rock transition where steep basalt breaks out of ash & scoria slopes.
        float v_edge = (v_broad - 0.5) * 0.064 + (v_facet - 0.5) * 0.034 + (v_col - 0.5) * 0.022;
        float v_convex = clamp(-conc, 0.0, 0.55) * 0.055;
        float v_slope = steep + (v_edge + v_convex) * smoothstep(0.12, 0.24, steep);
        volcanic_cliff_mask = smoothstep(0.16, 0.30, v_slope) * tex_t;
        rock_expose = volcanic_cliff_mask;

        float v_tone = clamp(
            v_broad * 0.30 + v_facet * 0.32 + v_col * 0.24 + v_detail * 0.14,
            0.0,
            1.0
        );
        v_tone = mix(v_tone, smoothstep(0.16, 0.84, v_tone), 0.48);
        vec3 basalt_dark = srgb_to_linear(vec3(0.168, 0.182, 0.212)); // deep obsidian-slate cleft
        vec3 basalt_mid = srgb_to_linear(vec3(0.270, 0.288, 0.320));  // weathered columnar basalt
        vec3 basalt_lit = srgb_to_linear(vec3(0.415, 0.388, 0.384));  // sunlit ash-dusted rib
        volcanic_basalt = v_tone < 0.5
            ? mix(basalt_dark, basalt_mid, v_tone * 2.0)
            : mix(basalt_mid, basalt_lit, (v_tone - 0.5) * 2.0);

        // Weathered rust-oxidized scoria seams & ash-dusted rock shelves break up large slabs.
        float scoria_seam = smoothstep(0.52, 0.84, v_broad * 0.60 + v_facet * 0.40);
        vec3 scoria_rust = srgb_to_linear(vec3(0.475, 0.318, 0.262));
        volcanic_basalt = mix(volcanic_basalt, scoria_rust, scoria_seam * 0.42);

        float ash_shelf = (1.0 - smoothstep(0.19, 0.34, steep))
            * smoothstep(0.42, 0.76, macro_mid * 0.60 + v_broad * 0.40);
        vec3 ash_dust = srgb_to_linear(vec3(0.435, 0.408, 0.398));
        volcanic_basalt = mix(volcanic_basalt, ash_dust, ash_shelf * 0.45);

        // Subtle hydrothermal sulphur mineral streaks on high crater walls (> 65 m).
        float rim_sulphur = smoothstep(65.0, 120.0, world_pos.y)
            * smoothstep(0.66, 0.88, v_col * 0.55 + macro_broad * 0.45);
        volcanic_basalt = mix(
            volcanic_basalt,
            srgb_to_linear(vec3(0.760, 0.690, 0.340)),
            rim_sulphur * 0.26
        );

        // Concavity crevice AO in recessed alcoves + subtle rim highlight on convex spurs.
        float v_crevice = smoothstep(0.05, 0.60, conc) * volcanic_cliff_mask;
        float v_spur = smoothstep(0.05, 0.50, -conc) * volcanic_cliff_mask;
        volcanic_basalt *= mix(vec3(1.0), vec3(0.66, 0.70, 0.78), v_crevice * 0.56);
        volcanic_basalt *= mix(vec3(1.0), vec3(1.14, 1.10, 1.06), v_spur * 0.34);
    } else if (coast_mode > 0.5 && tex_t > 0.01 && steep > 0.14) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Stratified coastal headland cliff rock (#8A8176) with cool sea-spray shade (#2C4558).
        float cb_xy = fbm2(vec2(world_pos.x * 0.019, world_pos.y * 0.026) + vec2(7.3, 14.1));
        float cb_zy = fbm2(vec2(world_pos.z * 0.019, world_pos.y * 0.026) + vec2(31.8, 11.2));
        float c_broad = cb_xy * tri_w.y + cb_zy * tri_w.x;

        float cs_xy = fbm2(vec2(world_pos.x * 0.042, world_pos.y * 0.095) + vec2(19.4, 5.8));
        float cs_zy = fbm2(vec2(world_pos.z * 0.042, world_pos.y * 0.095) + vec2(43.1, 16.9));
        float c_strata = smoothstep(0.24, 0.76, cs_xy * tri_w.y + cs_zy * tri_w.x);

        float c_detail = 0.5;
        if (mid_detail > 0.005) {
            float cf_xy = noise(vec2(world_pos.x * 0.20, world_pos.y * 0.24) + vec2(6.2, 22.9));
            float cf_zy = noise(vec2(world_pos.z * 0.20, world_pos.y * 0.24) + vec2(38.7, 13.4));
            c_detail = mix(0.5, cf_xy * tri_w.y + cf_zy * tri_w.x, mid_detail);
        }

        float c_edge = (c_broad - 0.5) * 0.044 + (c_strata - 0.5) * 0.024;
        float c_slope = steep + c_edge * smoothstep(0.14, 0.26, steep);
        coast_cliff_mask = smoothstep(0.18, 0.34, c_slope) * tex_t;
        rock_expose = coast_cliff_mask;

        float c_tone = clamp(c_broad * 0.42 + c_strata * 0.38 + c_detail * 0.20, 0.0, 1.0);
        vec3 coast_dark = srgb_to_linear(vec3(0.320, 0.365, 0.405)); // cool sea-spray cliff shadow
        vec3 coast_mid = srgb_to_linear(vec3(0.541, 0.506, 0.463));  // #8A8176 headland rock
        vec3 coast_lit = srgb_to_linear(vec3(0.680, 0.635, 0.570));  // sunlit coastal face
        coast_headland_rock = c_tone < 0.5
            ? mix(coast_dark, coast_mid, c_tone * 2.0)
            : mix(coast_mid, coast_lit, (c_tone - 0.5) * 2.0);
        float crevice = smoothstep(0.08, 0.62, conc) * coast_cliff_mask;
        coast_headland_rock *= mix(vec3(1.0), vec3(0.74, 0.80, 0.88), crevice * 0.48);
    } else if (gorge_mode > 0.5 && tex_t > 0.01 && steep > 0.12) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Pale warm bedded limestone gorge walls (#C4B8A4) with weathered fissures & cool shade (#2C3C44).
        float lb_xy = fbm2(vec2(world_pos.x * 0.017, world_pos.y * 0.022) + vec2(5.4, 17.8));
        float lb_zy = fbm2(vec2(world_pos.z * 0.017, world_pos.y * 0.022) + vec2(29.3, 12.1));
        float l_broad = lb_xy * tri_w.y + lb_zy * tri_w.x;

        // Non-periodic bedded limestone planes + diagonal tectonic fracture joints (zero zebra stripes).
        float ls_xy = fbm2(vec2(world_pos.x * 0.032, world_pos.y * 0.115) + vec2(14.7, 6.2));
        float ls_zy = fbm2(vec2(world_pos.z * 0.032, world_pos.y * 0.115) + vec2(38.9, 21.4));
        float l_bed = smoothstep(0.22, 0.78, ls_xy * tri_w.y + ls_zy * tri_w.x);

        vec2 lj_xy_p = vec2(
            world_pos.x * 0.055 - world_pos.y * 0.028,
            world_pos.x * 0.028 + world_pos.y * 0.062
        );
        vec2 lj_zy_p = vec2(
            world_pos.z * 0.055 - world_pos.y * 0.028,
            world_pos.z * 0.028 + world_pos.y * 0.062
        );
        float l_joint = smoothstep(
            0.24,
            0.76,
            fbm2(lj_xy_p + vec2(52.1, 16.4)) * tri_w.y + fbm2(lj_zy_p + vec2(19.3, 44.7)) * tri_w.x
        );

        // Weathered vertical mineral/water-seep streaks staining older limestone alcoves.
        float seep_xy = fbm2(vec2(world_pos.x * 0.11, world_pos.y * 0.018) + vec2(9.4, 31.7));
        float seep_zy = fbm2(vec2(world_pos.z * 0.11, world_pos.y * 0.018) + vec2(37.2, 13.5));
        float l_seep = smoothstep(0.56, 0.84, seep_xy * tri_w.y + seep_zy * tri_w.x);

        float l_detail = 0.5;
        if (mid_detail > 0.005) {
            float lf_xy = noise(vec2(world_pos.x * 0.18, world_pos.y * 0.24) + vec2(8.1, 24.6));
            float lf_zy = noise(vec2(world_pos.z * 0.18, world_pos.y * 0.24) + vec2(41.5, 11.9));
            l_detail = mix(0.5, lf_xy * tri_w.y + lf_zy * tri_w.x, mid_detail);
        }

        float l_edge = (l_broad - 0.5) * 0.062 + (l_joint - 0.5) * 0.036 + (l_bed - 0.5) * 0.024;
        float l_slope = steep + l_edge * smoothstep(0.12, 0.24, steep);
        gorge_cliff_mask = smoothstep(0.16, 0.30, l_slope) * tex_t;
        rock_expose = gorge_cliff_mask;

        float l_tone = clamp(
            l_broad * 0.30 + l_bed * 0.30 + l_joint * 0.24 + l_detail * 0.16,
            0.0,
            1.0
        );
        l_tone = mix(l_tone, smoothstep(0.16, 0.84, l_tone), 0.48);
        vec3 lime_dark = srgb_to_linear(vec3(0.415, 0.402, 0.382)); // weathered grey-buff fissure
        vec3 lime_mid = srgb_to_linear(vec3(0.769, 0.722, 0.643));  // #C4B8A4 pale limestone wall
        vec3 lime_lit = srgb_to_linear(vec3(0.867, 0.831, 0.765));  // #DDD4C3 sunlit limestone cornice
        gorge_limestone_rock = l_tone < 0.5
            ? mix(lime_dark, lime_mid, l_tone * 2.0)
            : mix(lime_mid, lime_lit, (l_tone - 0.5) * 2.0);
        // Mineral seepage & cool crevice weathering break up large rock slabs.
        gorge_limestone_rock *= mix(vec3(1.0), vec3(0.72, 0.75, 0.78), l_seep * 0.42);
        float crevice = smoothstep(0.06, 0.62, conc) * gorge_cliff_mask;
        gorge_limestone_rock *= mix(vec3(1.0), vec3(0.66, 0.74, 0.82), crevice * 0.52);

        // Restrained mossy bench ledges & ochre lichen pockets on gentler cliff shoulders.
        float shelf_moss = (1.0 - smoothstep(0.18, 0.34, steep))
            * smoothstep(0.44, 0.76, l_broad * 0.55 + macro_mid * 0.45);
        gorge_limestone_rock = mix(
            gorge_limestone_rock,
            srgb_to_linear(vec3(0.247, 0.353, 0.204)),
            shelf_moss * 0.46
        );
    } else if (fjord_mode > 0.5 && tex_t > 0.01 && steep > 0.22) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Luminous pale silver-grey Norwegian granite & gneiss fjord cliffs (#90989F / #B8BFC4)
        // with green moss/birch ledges clinging across mid-steep ribs (matching real fjords!).
        float fb_xy = fbm2(vec2(world_pos.x * 0.015, world_pos.y * 0.019) + vec2(7.3, 14.2));
        float fb_zy = fbm2(vec2(world_pos.z * 0.015, world_pos.y * 0.019) + vec2(33.1, 9.8));
        float f_broad = fb_xy * tri_w.y + fb_zy * tri_w.x;

        vec2 fj_xy_p = vec2(
            world_pos.x * 0.042 - world_pos.y * 0.022,
            world_pos.x * 0.022 + world_pos.y * 0.054
        );
        vec2 fj_zy_p = vec2(
            world_pos.z * 0.042 - world_pos.y * 0.022,
            world_pos.z * 0.022 + world_pos.y * 0.054
        );
        float f_cleave = smoothstep(
            0.22,
            0.78,
            fbm2(fj_xy_p + vec2(41.7, 13.9)) * tri_w.y + fbm2(fj_zy_p + vec2(17.4, 37.2)) * tri_w.x
        );

        float fs_xy = fbm2(vec2(world_pos.x * 0.110, world_pos.y * 0.018) + vec2(12.6, 28.4));
        float fs_zy = fbm2(vec2(world_pos.z * 0.110, world_pos.y * 0.018) + vec2(39.1, 11.7));
        float f_seep = smoothstep(0.54, 0.84, fs_xy * tri_w.y + fs_zy * tri_w.x);

        float f_detail = 0.5;
        if (mid_detail > 0.005) {
            float fd_xy = noise(vec2(world_pos.x * 0.20, world_pos.y * 0.24) + vec2(6.8, 22.1));
            float fd_zy = noise(vec2(world_pos.z * 0.20, world_pos.y * 0.24) + vec2(44.2, 14.3));
            f_detail = mix(0.5, fd_xy * tri_w.y + fd_zy * tri_w.x, mid_detail);
        }

        // Let lush green turf & birch cling up to ~40 deg; expose bright pale granite ribs above
        float f_edge = (f_broad - 0.5) * 0.070 + (f_cleave - 0.5) * 0.036;
        float f_slope = steep + f_edge * smoothstep(0.22, 0.36, steep);
        fjord_cliff_mask = smoothstep(0.28, 0.44, f_slope) * tex_t;
        rock_expose = fjord_cliff_mask;

        float f_tone = clamp(f_broad * 0.34 + f_cleave * 0.38 + f_detail * 0.28, 0.0, 1.0);
        f_tone = mix(f_tone, smoothstep(0.16, 0.84, f_tone), 0.46);
        vec3 slate_dark = srgb_to_linear(vec3(0.395, 0.435, 0.480)); // luminous cool granite shadow
        vec3 slate_mid = srgb_to_linear(vec3(0.565, 0.595, 0.618));  // silver-grey Norwegian gneiss
        vec3 slate_lit = srgb_to_linear(vec3(0.745, 0.768, 0.762));  // sunlit pale glacial granite
        fjord_slate_rock = f_tone < 0.5
            ? mix(slate_dark, slate_mid, f_tone * 2.0)
            : mix(slate_mid, slate_lit, (f_tone - 0.5) * 2.0);
        // Subtle water-seep mineral streaks & cool sunlit-sky crevices (never black!)
        fjord_slate_rock *= mix(vec3(1.0), vec3(0.78, 0.82, 0.87), f_seep * 0.36);
        float crevice = smoothstep(0.08, 0.64, conc) * fjord_cliff_mask;
        fjord_slate_rock *= mix(vec3(1.0), vec3(0.76, 0.83, 0.90), crevice * 0.38);

        // Generous lush emerald moss & birch vegetation clinging across granite benches & gullies
        float shelf_turf = (1.0 - smoothstep(0.30, 0.56, steep))
            * smoothstep(0.34, 0.72, f_broad * 0.55 + macro_mid * 0.45)
            * (1.0 - snow_mask);
        vec3 ledge_green = mix(
            srgb_to_linear(vec3(0.245, 0.445, 0.220)),
            srgb_to_linear(vec3(0.380, 0.545, 0.255)),
            smoothstep(0.25, 0.75, macro_broad)
        );
        fjord_slate_rock = mix(fjord_slate_rock, ledge_green, shelf_turf * 0.68);
    } else if (vineyard_mode > 0.5 && tex_t > 0.01 && steep > 0.14) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Warm Mediterranean bedded terrace limestone/sandstone (#8C8474) with sunlit buff
        // ledges (#B0A48C) and hillside olive-scrub pockets on cut slopes.
        float vb_xy = fbm2(vec2(world_pos.x * 0.018, world_pos.y * 0.025) + vec2(6.1, 14.9));
        float vb_zy = fbm2(vec2(world_pos.z * 0.018, world_pos.y * 0.025) + vec2(27.8, 9.4));
        float v_broad = vb_xy * tri_w.y + vb_zy * tri_w.x;

        float vs_xy = fbm2(vec2(world_pos.x * 0.036, world_pos.y * 0.11) + vec2(15.2, 5.4));
        float vs_zy = fbm2(vec2(world_pos.z * 0.036, world_pos.y * 0.11) + vec2(37.6, 18.3));
        float v_bed = smoothstep(0.22, 0.78, vs_xy * tri_w.y + vs_zy * tri_w.x);

        float v_detail = 0.5;
        if (mid_detail > 0.005) {
            float vd_xy = noise(vec2(world_pos.x * 0.18, world_pos.y * 0.22) + vec2(7.5, 21.8));
            float vd_zy = noise(vec2(world_pos.z * 0.18, world_pos.y * 0.22) + vec2(40.1, 12.6));
            v_detail = mix(0.5, vd_xy * tri_w.y + vd_zy * tri_w.x, mid_detail);
        }

        float v_edge = (v_broad - 0.5) * 0.052 + (v_bed - 0.5) * 0.028;
        float v_slope = steep + v_edge * smoothstep(0.14, 0.28, steep);
        vineyard_cliff_mask = smoothstep(0.20, 0.36, v_slope) * tex_t;
        rock_expose = vineyard_cliff_mask;

        float v_tone = clamp(v_broad * 0.36 + v_bed * 0.40 + v_detail * 0.24, 0.0, 1.0);
        vec3 terr_dark = srgb_to_linear(vec3(0.380, 0.348, 0.305)); // warm umber terrace shadow
        vec3 terr_mid = srgb_to_linear(vec3(0.549, 0.518, 0.455));  // #8C8474 terrace stone
        vec3 terr_lit = srgb_to_linear(vec3(0.710, 0.658, 0.562));  // sunlit buff hillside rock
        vineyard_terrace_rock = v_tone < 0.5
            ? mix(terr_dark, terr_mid, v_tone * 2.0)
            : mix(terr_mid, terr_lit, (v_tone - 0.5) * 2.0);
        float crevice = smoothstep(0.08, 0.60, conc) * vineyard_cliff_mask;
        vineyard_terrace_rock *= mix(vec3(1.0), vec3(0.76, 0.78, 0.82), crevice * 0.44);

        float shelf_olive = (1.0 - smoothstep(0.20, 0.38, steep))
            * smoothstep(0.44, 0.76, v_broad * 0.55 + macro_mid * 0.45);
        vineyard_terrace_rock = mix(
            vineyard_terrace_rock,
            srgb_to_linear(vec3(0.310, 0.420, 0.220)),
            shelf_olive * 0.44
        );
    } else if (salt_mode > 0.5 && tex_t > 0.01 && steep > 0.13) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Stratified desert mesa sandstone cliffs framing the luminous salt basin.
        float sb_xy = fbm2(vec2(world_pos.x * 0.016, world_pos.y * 0.024) + vec2(9.2, 17.3));
        float sb_zy = fbm2(vec2(world_pos.z * 0.016, world_pos.y * 0.024) + vec2(31.4, 8.7));
        float s_broad = sb_xy * tri_w.y + sb_zy * tri_w.x;

        float strata_y = world_pos.y * 0.18 + s_broad * 1.65;
        float strata_band = smoothstep(0.24, 0.76, fract(strata_y));
        float strata_thick = smoothstep(0.20, 0.80, fract(world_pos.y * 0.055 + s_broad * 0.8));

        float s_edge = (s_broad - 0.5) * 0.050 + (strata_band - 0.5) * 0.024;
        float s_slope = steep + s_edge * smoothstep(0.12, 0.26, steep);
        salt_cliff_mask = smoothstep(0.16, 0.34, s_slope) * tex_t;
        rock_expose = salt_cliff_mask;

        vec3 mesa_deep = srgb_to_linear(vec3(0.545, 0.325, 0.205)); // terracotta canyon shadow
        vec3 mesa_mid = srgb_to_linear(vec3(0.755, 0.515, 0.325));  // sunlit ochre mesa sandstone
        vec3 mesa_cap = srgb_to_linear(vec3(0.845, 0.742, 0.595));  // pale alkali caprock band
        salt_mesa_rock = mix(mesa_deep, mesa_mid, strata_band * 0.76 + 0.16);
        salt_mesa_rock = mix(salt_mesa_rock, mesa_cap, strata_thick * 0.36);
        float crevice = smoothstep(0.08, 0.58, conc) * salt_cliff_mask;
        salt_mesa_rock *= mix(vec3(1.0), vec3(0.76, 0.74, 0.82), crevice * 0.42);
    } else if (harbour_mode > 0.5 && tex_t > 0.01 && steep > 0.15) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Weathered coastal harbour granite & retaining-cut stone on steep embankments.
        float hb_xy = fbm2(vec2(world_pos.x * 0.024, world_pos.y * 0.032) + vec2(7.4, 13.8));
        float hb_zy = fbm2(vec2(world_pos.z * 0.024, world_pos.y * 0.032) + vec2(27.2, 6.5));
        float h_broad = hb_xy * tri_w.y + hb_zy * tri_w.x;

        float hm_xy = fbm2(vec2(world_pos.x * 0.072, world_pos.y * 0.095) + vec2(15.1, 21.4));
        float hm_zy = fbm2(vec2(world_pos.z * 0.072, world_pos.y * 0.095) + vec2(33.7, 9.8));
        float h_mid_r = hm_xy * tri_w.y + hm_zy * tri_w.x;

        float h_slope = steep + (h_broad - 0.5) * 0.055 * smoothstep(0.14, 0.28, steep);
        harbour_cliff_mask = smoothstep(0.18, 0.36, h_slope) * tex_t;
        rock_expose = harbour_cliff_mask;

        vec3 h_rock_deep = srgb_to_linear(vec3(0.325, 0.355, 0.382)); // damp coastal granite shadow
        vec3 h_rock_mid = srgb_to_linear(vec3(0.475, 0.482, 0.472));  // weathered harbour granite
        vec3 h_rock_sun = srgb_to_linear(vec3(0.605, 0.585, 0.542));  // warm sunlit quaystone ledge
        harbour_quay_rock = mix(h_rock_deep, h_rock_mid, smoothstep(0.24, 0.74, h_broad * 0.6 + h_mid_r * 0.4));
        harbour_quay_rock = mix(harbour_quay_rock, h_rock_sun, smoothstep(0.54, 0.84, h_mid_r) * 0.48);
        float crevice = smoothstep(0.08, 0.58, conc) * harbour_cliff_mask;
        harbour_quay_rock *= mix(vec3(1.0), vec3(0.74, 0.78, 0.84), crevice * 0.42);
    }

    effective_snow_mask = snow_mask * (1.0 - max(alpine_cliff_mask, fjord_cliff_mask));
    if (effective_snow_mask > 0.05 && desert_mode < 0.5 && jungle_mode < 0.5 && volcanic_mode < 0.5 && coast_mode < 0.5 && gorge_mode < 0.5 && vineyard_mode < 0.5 && salt_mode < 0.5 && harbour_mode < 0.5) {
        float ca = 0.8660254;
        float sa = 0.5;
        vec2 rot_p = vec2(
            world_pos.x * ca - world_pos.z * sa,
            world_pos.x * sa + world_pos.z * ca
        );
        vec2 sastrugi_p = vec2(rot_p.x * 0.065, rot_p.y * 0.228);
        float sas_broad = fbm2(sastrugi_p);
        float sas_fine = noise(sastrugi_p * 2.1 + vec2(13.4, 7.9));
        float ripple = smoothstep(0.24, 0.78, sas_broad * 0.68 + sas_fine * 0.32);
        float hollow_shadow = smoothstep(-0.10, 0.65, conc);
        vec3 snow_crest = srgb_to_linear(vec3(0.96, 0.95, 0.91));
        vec3 snow_trough = srgb_to_linear(vec3(0.74, 0.82, 0.90));
        float trough_t = clamp((1.0 - ripple) * 0.72 + hollow_shadow * 0.38, 0.0, 1.0);
        vec3 snow_col = mix(snow_crest, snow_trough, trough_t * (0.45 + 0.55 * mid_detail));
        base = mix(base, snow_col, effective_snow_mask * 0.88);

        if (mid_detail > 0.005) {
            vec2 g_sas = noise_grad(sastrugi_p, 0.24);
            vec2 g_rot = vec2(g_sas.x * 0.065, g_sas.y * 0.228) * 3.8;
            vec2 g_world = vec2(
                g_rot.x * ca + g_rot.y * sa,
                -g_rot.x * sa + g_rot.y * ca
            );
            n_pert += vec3(-g_world.x, 0.0, -g_world.y) * (0.34 * effective_snow_mask * mid_detail * tex_t);
        }
    }

    if (rock_expose > 0.005) {
        if (jungle_mode > 0.5) {
            base = mix(base, jungle_karst, rock_expose);
        } else if (volcanic_mode > 0.5) {
            base = mix(base, volcanic_basalt, rock_expose);
        } else if (coast_mode > 0.5) {
            base = mix(base, coast_headland_rock, rock_expose);
        } else if (gorge_mode > 0.5) {
            base = mix(base, gorge_limestone_rock, rock_expose);
        } else if (fjord_mode > 0.5) {
            base = mix(base, fjord_slate_rock, rock_expose);
        } else if (vineyard_mode > 0.5) {
            base = mix(base, vineyard_terrace_rock, rock_expose);
        } else if (salt_mode > 0.5) {
            base = mix(base, salt_mesa_rock, rock_expose);
        } else if (harbour_mode > 0.5) {
            base = mix(base, harbour_quay_rock, rock_expose);
        } else {
            base = mix(base, alpine_granite, rock_expose);
        }
        if (mid_detail > 0.005 && rock_expose > 0.05) {
            vec2 gb_xy = noise_grad(vec2(world_pos.x * 0.062, world_pos.y * 0.078) + vec2(17.4, 9.2), 0.26);
            vec2 gb_zy = noise_grad(vec2(world_pos.z * 0.062, world_pos.y * 0.078) + vec2(23.8, 14.5), 0.26);
            vec2 g_xy = vec2(0.0);
            vec2 g_zy = vec2(0.0);
            if (near_detail > 0.005) {
                g_xy = noise_grad(world_pos.xy * 0.16 + vec2(3.1, 7.4), 0.24);
                g_zy = noise_grad(world_pos.zy * 0.16 + vec2(11.3, 5.2), 0.24);
            }
            float fine_w = 0.09 * near_detail;
            vec3 rock_p = vec3(
                -(gb_xy.x * 0.15 + g_xy.x * fine_w) * tri_w.y,
                -((gb_xy.y * tri_w.y + gb_zy.y * tri_w.x) * 0.13 + (g_xy.y * tri_w.y + g_zy.y * tri_w.x) * fine_w),
                -(gb_zy.x * 0.15 + g_zy.x * fine_w) * tri_w.x
            );
            n_pert += rock_p * (mid_detail * rock_expose * tex_t);
        }
    }

    // Layer D2 — Real dual-scale triplanar rock albedo & normal mapping on steep cliffs across all biomes.
    // Eliminates vertical UV stretch on sheer cuts while keeping distant walls calm at 1280x800.
    float any_cliff = max(rock_expose, desert_cliff_mask);
    if (has_cliff_tex > 0.5 && any_cliff > 0.01 && tex_t > 0.01) {
        vec3 tri3 = pow(abs(wn_dir), vec3(4.0));
        tri3 /= max(tri3.x + tri3.y + tri3.z, 0.0001);
        float inv_macro = 1.0 / max(cliff_tile_m, 2.0);
        float inv_med = 1.0 / max(cliff_tile_m * 0.36, 1.2);
        // Gentle low-frequency UV warp breaks up periodic tile rhythm across long cliff runs.
        vec2 cliff_warp = vec2(
            fbm2(world_pos.xz * 0.017 + vec2(3.1, 11.4)) - 0.5,
            fbm2(world_pos.xz * 0.017 + vec2(19.7, 5.8)) - 0.5
        ) * 0.24;
        vec2 uv_zy = world_pos.zy * inv_macro + cliff_warp;
        vec2 uv_xz = world_pos.xz * inv_macro + cliff_warp;
        vec2 uv_xy = world_pos.xy * inv_macro + cliff_warp;

        vec3 alb_macro = texture(cliff_tex, uv_zy).rgb * tri3.x
            + texture(cliff_tex, uv_xz).rgb * tri3.y
            + texture(cliff_tex, uv_xy).rgb * tri3.z;
        vec3 alb_tri = alb_macro;
        if (mid_detail > 0.01) {
            vec2 med_warp = cliff_warp * 0.65;
            vec3 alb_med = texture(cliff_tex, world_pos.zy * inv_med + vec2(0.37, 0.19) + med_warp).rgb * tri3.x
                + texture(cliff_tex, world_pos.xz * inv_med + vec2(0.13, 0.41) + med_warp).rgb * tri3.y
                + texture(cliff_tex, world_pos.xy * inv_med + vec2(0.29, 0.61) + med_warp).rgb * tri3.z;
            alb_tri = mix(alb_macro, alb_macro * 0.54 + alb_med * 0.46, mid_detail * 0.82);
        }
        // Modulate biome cliff albedo by stylized cleaved rock fracture & block contrast
        // (texture is sRGB -> linear already via source_color; normalize around neutral ~0.26 linear).
        float rock_lum = dot(alb_tri, vec3(0.299, 0.587, 0.114));
        float rock_mod = clamp(mix(0.52, 1.48, smoothstep(0.05, 0.52, rock_lum)), 0.54, 1.44);
        vec3 rock_tinted = base * rock_mod;
        // Blend subtle hue nuance from the stylized rock texture itself without breaking biome palette.
        vec3 hue_bias = alb_tri / max(rock_lum, 0.04);
        rock_tinted *= mix(vec3(1.0), clamp(hue_bias, vec3(0.75), vec3(1.25)), 0.34);
        base = mix(base, rock_tinted, any_cliff * (0.72 + 0.24 * mid_detail));

        // World-space triplanar normal perturbation from OpenGL tangent-space cliff normal map.
        float n_fade = 0.32 + 0.68 * mid_detail;
        vec3 nx_m = texture(cliff_normal, uv_zy).xyz * 2.0 - 1.0;
        vec3 ny_m = texture(cliff_normal, uv_xz).xyz * 2.0 - 1.0;
        vec3 nz_m = texture(cliff_normal, uv_xy).xyz * 2.0 - 1.0;
        if (mid_detail > 0.01) {
            vec2 med_warp = cliff_warp * 0.65;
            vec3 nx_d = texture(cliff_normal, world_pos.zy * inv_med + vec2(0.37, 0.19) + med_warp).xyz * 2.0 - 1.0;
            vec3 ny_d = texture(cliff_normal, world_pos.xz * inv_med + vec2(0.13, 0.41) + med_warp).xyz * 2.0 - 1.0;
            vec3 nz_d = texture(cliff_normal, world_pos.xy * inv_med + vec2(0.29, 0.61) + med_warp).xyz * 2.0 - 1.0;
            float dw = 0.52 * mid_detail;
            nx_m = normalize(vec3(nx_m.xy + nx_d.xy * dw, nx_m.z));
            ny_m = normalize(vec3(ny_m.xy + ny_d.xy * dw, ny_m.z));
            nz_m = normalize(vec3(nz_m.xy + nz_d.xy * dw, nz_m.z));
        }
        vec3 sgn = sign(wn_dir);
        vec3 world_nx = vec3(0.0, nx_m.y, nx_m.x * sgn.x);
        vec3 world_ny = vec3(ny_m.x, 0.0, ny_m.y * sgn.y);
        vec3 world_nz = vec3(nz_m.x * sgn.z, nz_m.y, 0.0);
        vec3 tri_n_pert = world_nx * tri3.x + world_ny * tri3.y + world_nz * tri3.z;
        n_pert += tri_n_pert * (0.54 * any_cliff * n_fade);
    }

    // Layer E — Organic noise-warped roadside earth/gravel/laterite verge.
    float cliff_mask = max(
        max(alpine_cliff_mask, jungle_cliff_mask),
        max(
            max(volcanic_cliff_mask, coast_cliff_mask),
            max(
                max(gorge_cliff_mask, fjord_cliff_mask),
                max(max(vineyard_cliff_mask, salt_cliff_mask), harbour_cliff_mask)
            )
        )
    );
    if (jungle_mode > 0.5) {
        float verge_dist_fade = 1.0 - smoothstep(90.0, 260.0, dist);
        if (verge_dist_fade > 0.005 && tex_t > 0.05 && v_road_dist < 11.5) {
            float verge_warp_broad = (fbm2(world_pos.xz * 0.11 + vec2(17.1, 29.4)) - 0.5) * 2.8;
            float verge_warp_fine = (noise(world_pos.xz * 0.34 + vec2(5.3, 41.2)) - 0.5) * 0.9;
            float warp_t = smoothstep(2.5, 4.4, v_road_dist);
            float verge_edge = 1.0 - smoothstep(
                2.6,
                6.8,
                v_road_dist + (verge_warp_broad + verge_warp_fine) * warp_t
            );
            float grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
            float clay_patch = fbm2(world_pos.xz * 0.14 + vec2(31.2, 8.7));
            float outer_tuft = mix(0.58, 1.0, smoothstep(0.22, 0.74, grit));
            float tuft_breakup = mix(outer_tuft, 1.0, smoothstep(0.42, 0.86, verge_edge));
            float verge_mask = verge_edge * tuft_breakup * verge_dist_fade * tex_t * (1.0 - cliff_mask * 0.85);
            if (verge_mask > 0.005) {
                vec3 clay_deep = verge_color * vec3(0.84, 0.72, 0.64);
                vec3 clay_warm = verge_color * vec3(1.16, 0.98, 0.84);
                vec3 verge_col = mix(clay_deep, clay_warm, smoothstep(0.25, 0.75, clay_patch));
                verge_col *= mix(1.0, mix(0.86, 1.12, grit), near_detail);
                base = mix(base, verge_col, verge_mask * 0.89);
                if (near_detail > 0.005) {
                    vec2 g_grit = noise_grad(world_pos.xz * 0.72 + vec2(5.1, 8.9), 0.26);
                    n_pert += vec3(-g_grit.x, 0.0, -g_grit.y) * (0.16 * verge_mask * near_detail);
                }
            }
        }
    } else if (near_detail > 0.005 && tex_t > 0.05 && v_road_dist < 9.5) {
        float verge_warp = (fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4)) - 0.5) * 3.0;
        float verge_edge = 1.0 - smoothstep(2.6, 5.4, v_road_dist + verge_warp);
        float grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float tuft_breakup = mix(0.65, 1.0, smoothstep(0.24, 0.72, grit));
        float verge_mask = verge_edge * tuft_breakup * near_detail * tex_t * (1.0 - cliff_mask);
        if (verge_mask > 0.005) {
            vec3 verge_col = verge_color;
            if (salt_mode > 0.5) {
                float pan_verge_t = 1.0 - smoothstep(-0.4, 3.2, world_pos.y);
                verge_col = mix(verge_col, srgb_to_linear(vec3(0.865, 0.835, 0.775)), pan_verge_t);
            }
            verge_col = mix(verge_col, srgb_to_linear(vec3(0.68, 0.72, 0.77)), effective_snow_mask);
            verge_col *= mix(0.88, 1.12, grit);
            base = mix(base, verge_col, verge_mask * 0.62);
            vec2 g_grit = noise_grad(world_pos.xz * 0.85 + vec2(5.1, 8.9), 0.26);
            n_pert += vec3(-g_grit.x, 0.0, -g_grit.y) * (0.14 * verge_mask);
        }
    }

    // Layer A — Drifting large-scale cloud shadows across all biomes.
    float cloud_fade = (1.0 - smoothstep(haze_start * 0.55, haze_start * 1.15, dist)) * tex_t;
    if (cloud_fade > 0.005) {
        vec2 cloud_uv0 = world_pos.xz * 0.0028 + vec2(TIME * 0.012, TIME * 0.006);
        vec2 cloud_uv1 = world_pos.xz * 0.0062 + vec2(TIME * 0.018, -TIME * 0.009) + vec2(41.2, 19.8);
        float cloud = noise(cloud_uv0) * 0.65 + noise(cloud_uv1) * 0.35;
        float sun_lit = smoothstep(0.36, 0.68, cloud);
        vec3 cloud_shadow_tint = mix(vec3(0.81, 0.85, 0.92), vec3(0.78, 0.88, 0.90), jungle_mode);
        vec3 cloud_sun_tint = mix(vec3(1.04, 1.02, 0.98), vec3(1.05, 1.03, 0.96), jungle_mode);
        vec3 cloud_tint = mix(cloud_shadow_tint, cloud_sun_tint, sun_lit);
        base *= mix(vec3(1.0), cloud_tint, cloud_fade);
    }

    float np_len_sq = dot(n_pert, n_pert);
    if (np_len_sq > 1.0e-6) {
        if (np_len_sq > 0.3025) {
            n_pert *= 0.55 * inversesqrt(np_len_sq);
        }
        vec3 perturbed_world = normalize(wn_dir + n_pert);
        if (!FRONT_FACING) {
            perturbed_world = -perturbed_world;
        }
        NORMAL = normalize((VIEW_MATRIX * vec4(perturbed_world, 0.0)).xyz);
    }

    float ridge_t = smoothstep(ridge_haze_start, ridge_haze_end, dist);
    float valley_drop = clamp((cam_y - world_pos.y) / 280.0, 0.0, 1.0);
    float valley_mist = valley_drop * smoothstep(ridge_haze_start * 0.85, haze_start, dist) * 0.22
        + valley_drop * far_t * 0.16;
    float mist_t = clamp(
        ridge_t * ridge_haze_strength + valley_mist * (1.0 - desert_mode * 0.45 + jungle_mode * 0.18),
        0.0,
        0.78
    );
    vec3 mist_col = mix(haze_color, horizon_color, clamp(valley_drop * 0.45 + far_t * 0.35, 0.0, 1.0));
    vec3 graded = mix(base, mist_col, mist_t);
    ALBEDO = mix(graded, horizon_color, clamp(far_t + valley_drop * far_t * 0.12, 0.0, 1.0));
    } // end far_t < 1.0
    ROUGHNESS = mix(0.98, 0.94, effective_snow_mask);
}
