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
uniform vec3 haze_color : source_color = vec3(0.48, 0.60, 0.69);
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform float ridge_haze_start = 240.0;
uniform float ridge_haze_end = 2000.0;
uniform float ridge_haze_strength = 0.42;
uniform float haze_start = 1800.0;
uniform float haze_end = 5600.0;
uniform float snow_cover = 0.0;

void fragment() {
    float macro_broad = noise(world_pos.xz * 0.009);
    float macro_mid = noise(world_pos.xz * 0.036 + vec2(17.3, 9.1));
    float patch_t = macro_broad * 0.55 + macro_mid * 0.45;
    float n_len = length(world_normal);
    vec3 wn_dir = n_len > 0.0001 ? (world_normal / n_len) : vec3(0.0, 1.0, 0.0);
    float ny = clamp(wn_dir.y, -1.0, 1.0);
    float steep = clamp(1.0 - ny, 0.0, 1.0);
    float dist = length(VERTEX);
    float near_detail = 1.0 - smoothstep(18.0, 110.0, dist);
    float mid_detail = 1.0 - smoothstep(60.0, 280.0, dist);
    float conc = clamp(v_concavity, -1.0, 1.0);
    vec3 n_pert = vec3(0.0);

    // MSAA evaluates varyings at the pixel center, which can extrapolate COLOR
    // outside [0, 1] on grazing sub-pixel triangles; clamp before splatting.
    vec4 w = clamp(COLOR, vec4(0.0), vec4(1.0));
    float w_sum = max(w.r + w.g + w.b + w.a, 0.001);
    vec4 wn = clamp(w / w_sum, vec4(0.0), vec4(1.0));
    vec3 weighted = layer_color0 * wn.r
        + layer_color1 * wn.g
        + layer_color2 * wn.b
        + layer_color3 * wn.a;
    vec3 direct = srgb_to_linear(w.rgb);
    float tex_t = clamp(textured, 0.0, 1.0);
    vec3 base = mix(direct, weighted, tex_t);

    float snow_mask = clamp(wn.a * tex_t, 0.0, 1.0) * (1.0 - jungle_mode);
    if (desert_mode > 0.5) {
        float strata = smoothstep(0.28, 0.72, fract(world_pos.y * 0.16 + macro_broad * 1.4));
        vec3 sandstone = mix(layer_color1, accent_color, strata * 0.78 + 0.14);
        float cliff_t = smoothstep(0.12, 0.44, steep) * tex_t;
        base = mix(base, sandstone, cliff_t * 0.72);
        float drift = smoothstep(0.24, 0.76, patch_t);
        base *= mix(vec3(0.92, 0.91, 0.94), vec3(1.08, 1.03, 0.94), drift);
    } else if (jungle_mode > 0.5) {
        // Layer B2 — Snow-free tropical rainforest floor (#2F5934), mossy slopes (#24543D),
        // mossy karst rock (#546158), laterite bank peeks, and distant canopy carpet.
        vec3 j_floor = srgb_to_linear(vec3(0.184, 0.349, 0.204)); // #2F5934 forest floor loam
        vec3 j_moss = srgb_to_linear(vec3(0.141, 0.329, 0.239));  // #24543D mossy slope / understory
        vec3 j_rock = srgb_to_linear(vec3(0.329, 0.380, 0.345));  // #546158 mossy karst rock
        vec3 j_shade = srgb_to_linear(vec3(0.145, 0.290, 0.329)); // #254A54 cool humid shadow tint
        vec3 j_crown = srgb_to_linear(vec3(0.420, 0.639, 0.275)); // #6BA346 sunlit canopy crown

        float jw_sum = max(wn.r + wn.g + wn.b, 0.001);
        vec3 jw = wn.rgb / jw_sum;
        vec3 jungle_splat = j_floor * jw.r + j_moss * jw.g + j_rock * jw.b;
        base = mix(base, jungle_splat, tex_t);

        float veg_flat = 1.0 - smoothstep(0.18, 0.44, steep);
        float veg_mask = clamp(jw.r + jw.g * 0.92, 0.0, 1.0) * tex_t * veg_flat;

        // Broad sunlit emerald canopy dapples across flatter ridges and clearings.
        float canopy_sun = smoothstep(0.28, 0.78, patch_t) * veg_mask;
        base = mix(base, accent_color, canopy_sun * 0.52);

        // Cool humid teal-emerald hollows and shaded understory gullies.
        float moss_n = fbm2(world_pos.xz * 0.026 + vec2(27.3, 49.1));
        float hollow_t = smoothstep(0.05, 0.50, conc + (0.5 - macro_mid) * 0.32) * veg_mask;
        float shade_mix = clamp(
            hollow_t * 0.62 + smoothstep(0.52, 0.80, moss_n) * veg_mask * 0.28,
            0.0,
            0.72
        );
        base = mix(base, mix(j_moss, j_shade, 0.34), shade_mix);

        // Restrained warm laterite clay peeks on convex cutbanks near moderate slopes.
        float bank_slope = smoothstep(0.10, 0.26, steep) * (1.0 - smoothstep(0.28, 0.42, steep));
        float bank_n = fbm2(world_pos.xz * 0.052 + vec2(11.4, 37.8));
        float laterite_bank = smoothstep(0.46, 0.76, bank_n - conc * 0.45) * bank_slope * veg_mask;
        base = mix(base, verge_color, laterite_bank * 0.26);

        // Near-field painterly loam & mossy humus grain + soft micro-normal.
        if (near_detail > 0.005 && veg_mask > 0.05) {
            float loam_broad = fbm2(world_pos.xz * 0.12 + vec2(7.1, 19.4));
            vec2 loam_rot = vec2(
                world_pos.x * 0.31 - world_pos.z * 0.19,
                world_pos.x * 0.19 + world_pos.z * 0.31
            );
            float loam_fine = noise(loam_rot);
            float loam_grain = loam_broad * 0.55 + loam_fine * 0.45 - 0.5;
            base *= 1.0 + loam_grain * 0.18 * near_detail * veg_mask;
            vec2 g_loam = noise_grad(world_pos.xz * 0.30 + vec2(13.6, 6.2), 0.28);
            n_pert += vec3(-g_loam.x, 0.0, -g_loam.y) * (0.12 * near_detail * veg_mask);
        }

        // Gentle warm-sun vs cool-humid macro value roll.
        vec3 j_macro_tint = mix(vec3(0.90, 0.96, 1.0), vec3(1.06, 1.04, 0.94), patch_t);
        base *= mix(vec3(1.0), j_macro_tint, tex_t);

        // Distant rainforest canopy carpet past the 3D tree taper (95..230 m)
        // so far ridges read as layered tropical crowns rather than bare turf.
        float far_canopy_dist = smoothstep(95.0, 230.0, dist);
        float canopy_slope = 1.0 - smoothstep(0.28, 0.56, steep);
        float canopy_band = clamp(jw.r + jw.g * 0.85, 0.0, 1.0) * tex_t;
        float crown_coarse = noise(world_pos.xz * 0.075 + vec2(4.9, 15.2));
        float crown_fine = noise(world_pos.xz * 0.19 + vec2(33.4, 8.7));
        float crown_mottle = crown_coarse * 0.62 + crown_fine * 0.38;
        vec3 canopy_col = mix(j_moss, accent_color, smoothstep(0.22, 0.66, crown_mottle));
        canopy_col = mix(canopy_col, j_crown, smoothstep(0.62, 0.90, crown_mottle) * 0.32);
        base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.76);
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
        float canopy_slope = 1.0 - smoothstep(0.28, 0.56, steep);
        float canopy_band = clamp(wn.g + wn.r * 0.65, 0.0, 1.0) * (1.0 - snow_mask) * tex_t;
        float crown_coarse = noise(world_pos.xz * 0.085 + vec2(3.7, 11.4));
        float crown_fine = noise(world_pos.xz * 0.21 + vec2(29.1, 6.3));
        float crown_mottle = crown_coarse * 0.62 + crown_fine * 0.38;
        vec3 canopy_dark = layer_color1 * 0.78;
        vec3 canopy_lit = mix(layer_color1, accent_color * 0.82, 0.36);
        vec3 canopy_col = mix(canopy_dark, canopy_lit, smoothstep(0.24, 0.78, crown_mottle));
        base = mix(base, canopy_col, far_canopy_dist * canopy_slope * canopy_band * 0.74);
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
        float furrow_shade = sin(fine_phase) * near_detail * furrow_amp
            + sin(track_phase) * mid_detail * 0.032;
        plot *= 1.0 + furrow_shade * (1.0 - hedge_mask);

        if (mid_detail > 0.005) {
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

    float weather_snow = clamp(snow_cover, 0.0, 1.0) * (1.0 - desert_mode) * (1.0 - jungle_mode)
        * smoothstep(0.72, 0.88, ny + (patch_t - 0.5) * 0.10);
    vec3 weather_snow_col = mix(srgb_to_linear(vec3(0.84, 0.89, 0.94)), layer_color3, 0.55);
    base = mix(base, weather_snow_col, weather_snow * 0.86);
    snow_mask = clamp(max(snow_mask, weather_snow * 0.85), 0.0, 1.0);

    // Layer D — Slope-driven alpine granite cliffs & wind-carved snow sastrugi ripples,
    // plus fluted mossy karst cliffs (#546158) in jungle_canopy mode.
    // Gentle meadows and snow slopes (< ~36 deg) stay lush green or bright sunlit snow;
    // true steep gorge walls, avalanche cliffs, and sheer rock cuts (~37..52+ deg) shear
    // crisply to painterly, faceted rock with multi-scale triplanar FBM shading (zero XZ
    // stretch and zero periodic horizontal striping).
    float alpine_cliff_mask = 0.0;
    float jungle_cliff_mask = 0.0;
    float rock_expose = 0.0;
    vec3 alpine_granite = vec3(0.0);
    vec3 jungle_karst = vec3(0.0);
    vec2 tri_w = vec2(0.5, 0.5);
    if (desert_mode < 0.5 && farmland < 0.5 && jungle_mode < 0.5 && tex_t > 0.01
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
    } else if (jungle_mode > 0.5 && tex_t > 0.01 && steep > 0.14) {
        tri_w = abs(wn_dir.xz);
        float tri_sum = tri_w.x + tri_w.y;
        tri_w = tri_sum > 0.001 ? (tri_w / tri_sum) : vec2(0.5, 0.5);

        // Broad karst rock massing + vertical fluting so steep walls read as tropical karst.
        float kb_xy = fbm2(vec2(world_pos.x * 0.018, world_pos.y * 0.014) + vec2(6.3, 19.7));
        float kb_zy = fbm2(vec2(world_pos.z * 0.018, world_pos.y * 0.014) + vec2(31.2, 11.4));
        float k_broad = kb_xy * tri_w.y + kb_zy * tri_w.x;

        float kr_xy = fbm2(vec2(world_pos.x * 0.075, world_pos.y * 0.032) + vec2(15.4, 8.9));
        float kr_zy = fbm2(vec2(world_pos.z * 0.075, world_pos.y * 0.032) + vec2(41.8, 22.1));
        float k_rib = smoothstep(0.24, 0.76, kr_xy * tri_w.y + kr_zy * tri_w.x);

        float k_detail = 0.5;
        if (mid_detail > 0.005) {
            float kf_xy = noise(vec2(world_pos.x * 0.20, world_pos.y * 0.18) + vec2(9.1, 27.3));
            float kf_zy = noise(vec2(world_pos.z * 0.20, world_pos.y * 0.18) + vec2(44.6, 13.8));
            k_detail = mix(0.5, kf_xy * tri_w.y + kf_zy * tri_w.x, mid_detail);
        }

        float edge_breakup = (k_broad - 0.5) * 0.045 + (k_rib - 0.5) * 0.025;
        float k_slope = steep + edge_breakup * smoothstep(0.14, 0.26, steep);
        jungle_cliff_mask = smoothstep(0.20, 0.36, k_slope) * tex_t;
        rock_expose = jungle_cliff_mask;

        float k_tone = clamp(k_broad * 0.42 + k_rib * 0.42 + k_detail * 0.16, 0.0, 1.0);
        k_tone = mix(k_tone, smoothstep(0.18, 0.82, k_tone), 0.42);
        vec3 karst_dark = srgb_to_linear(vec3(0.235, 0.294, 0.282));
        vec3 karst_mid = srgb_to_linear(vec3(0.329, 0.380, 0.345));  // #546158 mossy karst rock
        vec3 karst_lit = srgb_to_linear(vec3(0.427, 0.471, 0.424));
        jungle_karst = k_tone < 0.5
            ? mix(karst_dark, karst_mid, k_tone * 2.0)
            : mix(karst_mid, karst_lit, (k_tone - 0.5) * 2.0);

        // Clinging moss ledges (#24543D / #2F5934) on upper karst shoulders and damp crevices.
        float moss_ledge = (1.0 - smoothstep(0.24, 0.46, steep))
            * smoothstep(0.34, 0.72, k_broad * 0.55 + macro_mid * 0.45);
        float moss_crevice = smoothstep(0.06, 0.58, conc) * 0.55;
        vec3 moss_cap_col = mix(
            srgb_to_linear(vec3(0.141, 0.329, 0.239)), // #24543D mossy slope
            srgb_to_linear(vec3(0.184, 0.349, 0.204)), // #2F5934 forest floor
            smoothstep(0.30, 0.75, macro_broad)
        );
        jungle_karst = mix(
            jungle_karst,
            moss_cap_col,
            clamp(moss_ledge * 0.68 + moss_crevice * 0.42, 0.0, 0.72)
        );
    }

    float effective_snow_mask = snow_mask * (1.0 - alpine_cliff_mask);
    if (effective_snow_mask > 0.05 && desert_mode < 0.5 && jungle_mode < 0.5) {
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
        } else {
            base = mix(base, alpine_granite, rock_expose);
        }
        if (mid_detail > 0.005 && rock_expose > 0.05) {
            vec2 gb_xy = noise_grad(vec2(world_pos.x * 0.062, world_pos.y * 0.078) + vec2(17.4, 9.2), 0.26);
            vec2 gb_zy = noise_grad(vec2(world_pos.z * 0.062, world_pos.y * 0.078) + vec2(23.8, 14.5), 0.26);
            vec2 g_xy = noise_grad(world_pos.xy * 0.16 + vec2(3.1, 7.4), 0.24);
            vec2 g_zy = noise_grad(world_pos.zy * 0.16 + vec2(11.3, 5.2), 0.24);
            float fine_w = 0.09 * near_detail;
            vec3 rock_p = vec3(
                -(gb_xy.x * 0.15 + g_xy.x * fine_w) * tri_w.y,
                -((gb_xy.y * tri_w.y + gb_zy.y * tri_w.x) * 0.13 + (g_xy.y * tri_w.y + g_zy.y * tri_w.x) * fine_w),
                -(gb_zy.x * 0.15 + g_zy.x * fine_w) * tri_w.x
            );
            n_pert += rock_p * (mid_detail * rock_expose * tex_t);
        }
    }

    // Layer E — Organic noise-warped roadside earth/gravel/laterite verge.
    float cliff_mask = max(alpine_cliff_mask, jungle_cliff_mask);
    if (near_detail > 0.005 && tex_t > 0.05 && v_road_dist < 9.5) {
        float verge_warp = (fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4)) - 0.5) * 3.0;
        float verge_edge = 1.0 - smoothstep(2.6, 5.4, v_road_dist + verge_warp);
        float grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float tuft_breakup = mix(0.65, 1.0, smoothstep(0.24, 0.72, grit));
        float verge_mask = verge_edge * tuft_breakup * near_detail * tex_t * (1.0 - cliff_mask);
        if (verge_mask > 0.005) {
            vec3 verge_col = verge_color;
            verge_col = mix(verge_col, srgb_to_linear(vec3(0.68, 0.72, 0.77)), effective_snow_mask);
            verge_col *= mix(0.88, 1.12, grit);
            base = mix(base, verge_col, verge_mask * mix(0.62, 0.78, jungle_mode));
            vec2 g_grit = noise_grad(world_pos.xz * 0.85 + vec2(5.1, 8.9), 0.26);
            n_pert += vec3(-g_grit.x, 0.0, -g_grit.y) * (0.14 * verge_mask);
        }
    }

    // Layer A — Drifting large-scale cloud shadows across all biomes.
    vec2 cloud_uv0 = world_pos.xz * 0.0028 + vec2(TIME * 0.012, TIME * 0.006);
    vec2 cloud_uv1 = world_pos.xz * 0.0062 + vec2(TIME * 0.018, -TIME * 0.009) + vec2(41.2, 19.8);
    float cloud = noise(cloud_uv0) * 0.65 + noise(cloud_uv1) * 0.35;
    float sun_lit = smoothstep(0.36, 0.68, cloud);
    float cloud_fade = (1.0 - smoothstep(haze_start * 0.55, haze_start * 1.15, dist)) * tex_t;
    vec3 cloud_shadow_tint = mix(vec3(0.81, 0.85, 0.92), vec3(0.78, 0.88, 0.90), jungle_mode);
    vec3 cloud_sun_tint = mix(vec3(1.04, 1.02, 0.98), vec3(1.05, 1.03, 0.96), jungle_mode);
    vec3 cloud_tint = mix(cloud_shadow_tint, cloud_sun_tint, sun_lit);
    base *= mix(vec3(1.0), cloud_tint, cloud_fade);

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
    float far_t = smoothstep(haze_start, haze_end, dist);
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
    ROUGHNESS = mix(0.98, 0.94, effective_snow_mask);
}
