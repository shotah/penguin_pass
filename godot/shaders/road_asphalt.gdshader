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

uniform sampler2D asphalt_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform sampler2D asphalt_normal : hint_normal, repeat_enable, filter_linear_mipmap;
uniform sampler2D stamp_tex : source_color, repeat_disable, filter_linear_mipmap;
uniform sampler2D stamp_normal : hint_normal, repeat_disable, filter_linear_mipmap;
uniform sampler2D gravel_tex : source_color, repeat_enable, filter_linear_mipmap;
uniform float asphalt_tile = 3.0;
uniform float gravel_tile = 2.4;
uniform float textured = 0.0;
uniform float has_normal = 0.0;
uniform float has_stamps = 0.0;
// Normalised 1..10 road wear / sun-baked scale:
// 0.0 (1) = freshly laid dark blacktop, 0.444 (5) = sun-washed mountain pass,
// 0.778 (8) = sun-baked desert/country highway, 1.0 (10) = heavily baked & cracked.
uniform float road_wear = 0.444;
uniform float wetness = 0.0;
uniform float snow_cover = 0.0;
uniform vec3 verge_color : source_color = vec3(0.49, 0.46, 0.39);
uniform vec3 verge_ground_color : source_color = vec3(0.358, 0.478, 0.238);
// 1.0: Norwegian country road. Yellow centre line, dashed edge lines, frost
// repairs, and a narrow gravel shoulder that gives way to turf.
uniform float nordic_style = 0.0;

void fragment() {
    float u = UV.x;
    float along = UV.y;
    float from_center = abs(u - 0.5);
    float side = step(0.5, u);
    vec2 across = vec2((u - 0.5) * 7.2, along);
    float w = clamp(road_wear, 0.0, 1.0);

    // Distance fades keep close-up asphalt tactile while preventing 800p shimmer at speed.
    float dist = length(VERTEX);
    float near_detail = 1.0 - smoothstep(14.0, 66.0, dist);
    float mid_detail = 1.0 - smoothstep(32.0, 160.0, dist);

    // World-space verge noise synced with terrain.gdshader Layer E.
    float verge_macro = fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4));
    float verge_grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
    float verge_fine = 0.5;
    if (near_detail > 0.005 || nordic_style > 0.5) {
        verge_fine = vnoise(world_pos.xz * 2.4 + vec2(9.3, 21.7));
    }

    // 7.2 m ribbon. Asphalt is the middle 4.8 m (from_center < 0.333).
    // Fresh roads have crisp edges; heavily sun-baked roads fray slightly at the lip.
    float edge_amp = mix(0.004, 0.022, w * w);
    float edge_soft = (fbm2(vec2(along * 0.45, side * 19.3)) - 0.5) * edge_amp
        + (vnoise(vec2(along * 1.8, side * 37.1)) - 0.5) * edge_amp * 0.35;
    float shoulder = smoothstep(0.320 + edge_soft, 0.346 + edge_soft, from_center);
    float verge_edge_n = (verge_macro - 0.5) * 0.040 - (verge_grit - 0.5) * 0.016;
    float verge = smoothstep(0.412, 0.474, from_center + verge_edge_n);
    if (nordic_style > 0.5) {
        float fray = (verge_macro - 0.5) * 0.07 + (verge_grit - 0.5) * 0.05 + (verge_fine - 0.5) * 0.025;
        verge = smoothstep(0.375, 0.43, from_center + fray);
    }

    // 1. Clean, calm anti-tiled asphalt base scaled along the 1..10 sun-baked curve.
    vec2 uv_a = across / asphalt_tile;
    vec2 uv_b = across / (asphalt_tile * 2.15) + vec2(0.37, 0.71);
    float tile_mix = smoothstep(0.28, 0.72, fbm2(across * 0.12 + vec2(7.3, 19.1)));

    vec3 tex_a = texture(asphalt_tex, uv_a).rgb;
    vec3 tex_b = texture(asphalt_tex, uv_b).rgb;
    // Fresh (w=0): dark oil-rich charcoal (0.42). Mid (w=0.44): warm sun-washed grey (0.64).
    // Baked (w=1.0): sun-bleached pale dusty grey-taupe (0.98, 0.94, 0.89).
    vec3 fresh_tint = vec3(0.42, 0.425, 0.445);
    vec3 baked_tint = vec3(0.98, 0.94, 0.89);
    vec3 asphalt_tint = mix(fresh_tint, baked_tint, pow(w, 0.88));
    vec3 photo_asphalt = mix(tex_a, tex_b, tile_mix * 0.50) * asphalt_tint;

    vec3 norm_a = texture(asphalt_normal, uv_a).rgb;
    vec3 norm_b = texture(asphalt_normal, uv_b).rgb;
    vec3 photo_norm = normalize(mix(norm_a * 2.0 - 1.0, norm_b * 2.0 - 1.0, tile_mix * 0.45));

    float fine_grain = fbm2(across * 3.8 + vec2(11.3, 27.9));
    float macro_age = fbm2(world_pos.xz * 0.032 + vec2(4.1, 13.7));

    vec3 proc_base = mix(vec3(0.145, 0.148, 0.158), vec3(0.31, 0.30, 0.285), pow(w, 0.88));
    vec3 proc_asphalt = proc_base * mix(0.92, 1.08, fine_grain);
    vec3 asphalt = mix(proc_asphalt, photo_asphalt, textured);

    // Broad sun-weathering wash scales gently from almost uniform on fresh roads to
    // natural sun-bleached tonal variation on aged roads.
    float wash_amp = mix(0.025, 0.095, w);
    vec3 cool_wash = vec3(1.0 - wash_amp, 1.0 - wash_amp * 0.7, 1.0 + wash_amp * 0.2);
    vec3 warm_wash = vec3(1.0 + wash_amp * 1.1, 1.0 + wash_amp * 0.8, 1.0 + wash_amp * 0.2);
    asphalt *= mix(cool_wash, warm_wash, macro_age);
    asphalt *= mix(1.0 - mix(0.02, 0.06, w), 1.0 + mix(0.02, 0.06, w), fine_grain);

    // 2. Subtle wheel-track wear in each lane (faint on brand-new tarmac, clearer with age).
    float track_in = exp(-pow((from_center - 0.105) / 0.045, 2.0));
    float track_out = exp(-pow((from_center - 0.230) / 0.045, 2.0));
    float wheel_track = clamp(track_in + track_out, 0.0, 1.0) * (1.0 - shoulder);
    float track_amt = mix(0.18, 0.88, smoothstep(0.0, 0.75, w));
    asphalt = mix(asphalt, asphalt * vec3(0.90, 0.91, 0.93), wheel_track * track_amt);

    // 3. Lane-centered authored road-wear stamps (car skid tracks, alligator crack web,
    // repair patch, branching tar snakes).
    // Slot spacing scales smoothly with road_wear:
    //   wear 1 (~1600 m avg), wear 5 (~1000 m avg, 500 m..1.5 km), wear 10 (~360 m avg).
    float slot_len_m = mix(1600.0, 360.0, pow(w, 1.15));
    float stamp_slot = floor(along / slot_len_m);
    float st_h1 = fract(stamp_slot * 0.618034 + 0.273);
    float st_h2 = fract(stamp_slot * 0.754878 + 0.419);
    float st_h3 = fract(stamp_slot * 0.569840 + 0.191);

    float stamp_center_m = (stamp_slot + 0.25 + st_h1 * 0.50) * slot_len_m;
    float stamp_len_m = mix(13.0, 17.0, st_h2);
    // Size each stamp to a single 2.35 m traffic lane and center it on either the left
    // (-1.18 m) or right (+1.18 m) lane so car wear sits realistically in traffic lanes.
    float stamp_w_m = 2.35;
    float lane_sign = (st_h3 < 0.5) ? -1.0 : 1.0;
    float lat_shift_m = lane_sign * 1.18 + (fract(st_h3 * 7.13) - 0.5) * 0.16;

    float local_y = (along - stamp_center_m) / stamp_len_m + 0.5;
    float local_x = (across.x - lat_shift_m) / stamp_w_m + 0.5;
    float flip_x = step(0.5, st_h2);
    float sample_x = mix(local_x, 1.0 - local_x, flip_x);

    float in_box = smoothstep(0.0, 0.05, local_x)
        * (1.0 - smoothstep(0.95, 1.0, local_x))
        * smoothstep(0.0, 0.05, local_y)
        * (1.0 - smoothstep(0.95, 1.0, local_y));

    float stamp_alpha = 0.0;
    float stamp_rough_target = 0.78;
    vec2 stamp_n = vec2(0.0);
    vec2 q_dx = dFdx(vec2(sample_x, local_y)) * 0.5;
    vec2 q_dy = dFdy(vec2(sample_x, local_y)) * 0.5;
    if (has_stamps > 0.5 && in_box > 0.001 && mid_detail > 0.005) {
        // Brand-new roads (wear 1-2) only pick skid marks; worn roads cycle all 4 stamps.
        float quad = (w < 0.16) ? 0.0 : mod(stamp_slot, 4.0);
        vec2 q_off = vec2(mod(quad, 2.0), floor(quad * 0.5)) * 0.5;
        vec2 q_uv = q_off + clamp(vec2(sample_x, local_y), vec2(0.02), vec2(0.98)) * 0.5;
        vec4 st_col = textureGrad(stamp_tex, q_uv, q_dx, q_dy);
        vec3 st_norm = textureGrad(stamp_normal, q_uv, q_dx, q_dy).rgb * 2.0 - 1.0;
        st_norm.x *= mix(1.0, -1.0, flip_x);

        float wear_stamp_gain = mix(0.65, 1.0, smoothstep(0.0, 0.5, w));
        stamp_alpha = st_col.a * in_box * (1.0 - shoulder) * mid_detail * wear_stamp_gain;
        // The Nordic road draws its own frost repairs.
        stamp_alpha *= 1.0 - nordic_style;
        // Keep bright mineral crack edges bright against pale sun-baked tarmac, dark cores dark.
        float st_luma = dot(st_col.rgb, vec3(0.2126, 0.7152, 0.0722));
        vec3 st_rgb = st_col.rgb * mix(1.0, 1.32, smoothstep(0.10, 0.28, st_luma) * w);
        asphalt = mix(asphalt, st_rgb, stamp_alpha);
        stamp_n = st_norm.xy * stamp_alpha;
        stamp_rough_target = (quad < 0.5) ? 0.50 : ((quad < 1.5) ? 0.88 : ((quad < 2.5) ? 0.64 : 0.34));
    }

    // 3B. High-wear sun-baked surface cracking (only engages above wear ~7 -> 10).
    float baked_crack_w = smoothstep(0.64, 1.0, w);
    float baked_crack = 0.0;
    vec2 baked_crack_n = vec2(0.0);
    if (baked_crack_w > 0.005 && mid_detail > 0.005) {
        float crack_pocket = smoothstep(0.36, 0.72, fbm2(world_pos.xz * 0.055 + vec2(27.1, 11.4)));
        vec2 cp = vec2(across.x * 0.58, across.y * 0.28);
        vec2 cw = vec2(
            fbm2(cp * 0.85 + vec2(5.1, 13.7)) - 0.5,
            fbm2(cp * 0.85 + vec2(21.4, 4.3)) - 0.5
        ) * 1.15;
        float ridge = abs(fbm2(cp + cw) - 0.5);
        float c_aa = mix(0.012, 0.044, 1.0 - mid_detail);
        float c_line = (1.0 - smoothstep(0.007, 0.007 + c_aa, ridge))
            * crack_pocket * baked_crack_w * (1.0 - shoulder) * mid_detail;
        float c_lip = (1.0 - smoothstep(0.015, 0.040, ridge)) * (1.0 - c_line)
            * crack_pocket * baked_crack_w * (1.0 - shoulder) * mid_detail;
        asphalt *= 1.0 + c_lip * 0.10;
        asphalt = mix(asphalt, srgb_to_linear(vec3(0.14, 0.145, 0.16)), c_line * 0.84);
        baked_crack = c_line;
        float cdx = (abs(fbm2(cp + cw + vec2(0.03, 0.0)) - 0.5) - ridge) * 9.0;
        float cdy = (abs(fbm2(cp + cw + vec2(0.0, 0.03)) - 0.5) - ridge) * 9.0;
        baked_crack_n = vec2(cdx, cdy) * c_line * 0.28;
    }

    if (nordic_style > 0.5) {
        // Cool grey granite aggregate.
        float l = dot(asphalt, vec3(0.3, 0.59, 0.11));
        asphalt = mix(asphalt, vec3(l) * vec3(0.97, 1.0, 1.05), 0.7) * 1.12;
        // Resurfaced stretches and saw-cut frost repairs.
        float seg = floor(along / 140.0);
        float seg_h = hash(vec2(seg, 3.1));
        asphalt *= mix(0.93, 1.07, seg_h);
        float cell = floor(along / 37.0);
        float ph = hash(vec2(cell, 7.7));
        if (ph < 0.3) {
            float pc = (cell + 0.5) * 37.0 + (hash(vec2(cell, 1.3)) - 0.5) * 8.0;
            float pl = mix(1.5, 7.0, hash(vec2(cell, 2.9)));
            float px = (hash(vec2(cell, 4.4)) - 0.5) * 3.0;
            float pw = mix(0.5, 1.3, hash(vec2(cell, 5.5)));
            vec2 q = abs(vec2(across.x - px, along - pc)) - vec2(pw, pl);
            float sd = max(q.x, q.y) + (fine_grain - 0.5) * 0.08;
            float inside = 1.0 - smoothstep(-0.06, 0.06, sd);
            float seam = (1.0 - smoothstep(0.0, 0.05, abs(sd))) * mid_detail;
            asphalt *= mix(1.0, mix(0.88, 1.08, step(0.7, hash(vec2(cell, 8.8)))), inside);
            asphalt *= 1.0 - seam * 0.15;
        }
        if (mid_detail > 0.005) {
            // Longitudinal frost crack sealed with tar.
            float crack_on = smoothstep(0.55, 0.7, vnoise(vec2(along * 0.02, 9.0)));
            float cx = 1.3 * (vnoise(vec2(along * 0.05, 4.0)) - 0.5) * 2.4 + (vnoise(vec2(along * 1.3, 1.0)) - 0.5) * 0.12;
            float crack = (1.0 - smoothstep(0.015, 0.04, abs(across.x - cx))) * crack_on * mid_detail;
            asphalt *= 1.0 - crack * 0.25;
            // Cross joint between paving runs.
            float joint = (1.0 - smoothstep(0.03, 0.1, abs(fract(along / 140.0 + 0.5) - 0.5) * 140.0)) * mid_detail;
            asphalt *= 1.0 - joint * 0.3;
        }
    }

    // 4. Biome-matched gravel & earth shoulder + sun-baked roadside dust creep.
    float gravel_luma = dot(
        texture(gravel_tex, across / gravel_tile).rgb,
        vec3(0.2126, 0.7152, 0.0722)
    );
    float gravel_tex_mod = mix(1.0, mix(0.80, 1.20, clamp(gravel_luma * 1.35, 0.0, 1.0)), textured * 0.70);
    vec3 shoulder_earth = verge_color * mix(0.84, 1.10, verge_grit) * gravel_tex_mod;
    shoulder_earth *= 1.0 + (verge_fine - 0.5) * 0.09 * near_detail;

    // Gentle biome dust drift onto the outer asphalt edge (absent on fresh 1, clear on baked 8-10).
    float dust_drift = fbm2(world_pos.xz * 0.34 + vec2(41.2, 13.8));
    float dust_start = mix(0.315, 0.245, w);
    float edge_dust = smoothstep(dust_start, 0.340, from_center + (dust_drift - 0.5) * 0.065)
        * mix(0.0, 0.56, pow(w, 1.1))
        * mix(0.45, 1.0, dust_drift)
        * (1.0 - shoulder * 0.85);
    asphalt = mix(asphalt, shoulder_earth * 0.96, edge_dust);

    float lip_ao = exp(-pow((from_center - (0.336 + edge_soft)) / 0.011, 2.0)) * 0.16;
    shoulder_earth *= 1.0 - lip_ao;

    float turf_warp = (verge_macro - 0.5) * 0.050 - (verge_grit - 0.5) * 0.020;
    float turf_t = smoothstep(0.358, 0.438, from_center + turf_warp);
    vec3 ground_col = verge_ground_color * mix(0.86, 1.04, verge_grit);
    vec3 shoulder_col = mix(shoulder_earth, ground_col, turf_t * 0.62);
    if (nordic_style > 0.5) {
        float grit = mix(1.0, clamp(gravel_luma * 2.2, 0.6, 1.4), textured * near_detail);
        float tufts = smoothstep(0.35, 0.45, from_center + (verge_grit - 0.5) * 0.12 + (verge_fine - 0.5) * 0.06);
        shoulder_col = mix(verge_color * grit * mix(0.85, 1.1, verge_grit), ground_col, tufts * 0.8);
    }

    vec3 surface = mix(asphalt, shoulder_col, shoulder);

    // 5. Anti-aliased off-white lane markings that sun-fade smoothly with road_wear.
    float aa_u = mix(0.0018, 0.0055, 1.0 - near_detail);
    float aa_along = mix(0.012, 0.045, 1.0 - near_detail);
    float edge_line = smoothstep(0.298 - aa_u, 0.298 + aa_u, from_center)
        * (1.0 - smoothstep(0.321 - aa_u, 0.321 + aa_u, from_center))
        * (1.0 - shoulder);

    float dash_f = fract(along / 4.2);
    float dash = smoothstep(0.0, aa_along, dash_f)
        * (1.0 - smoothstep(0.45 - aa_along, 0.45 + aa_along, dash_f));
    float center_line = 1.0 - smoothstep(0.008 - aa_u, 0.008 + aa_u, from_center);
    if (nordic_style > 0.5) {
        // 3 m dash, 9 m gap, turning solid through some stretches.
        float solid_run = step(0.72, hash(vec2(floor(along / 220.0), 6.1)));
        float nd = fract(along / 12.0);
        float na = aa_along * 0.35;
        dash = max(solid_run, smoothstep(0.0, na, nd) * (1.0 - smoothstep(0.25 - na, 0.25 + na, nd)));
        dash = mix(max(solid_run, 0.25), dash, 1.0 - smoothstep(120.0, 300.0, dist));
        center_line = 1.0 - smoothstep(0.009 - aa_u, 0.009 + aa_u, from_center);
        float ed = fract(along / 4.0);
        float edge_dash = smoothstep(0.0, aa_along, ed) * (1.0 - smoothstep(0.5 - aa_along, 0.5 + aa_along, ed));
        edge_dash = mix(0.5, edge_dash, 1.0 - smoothstep(60.0, 180.0, dist));
        edge_line = smoothstep(0.300 - aa_u, 0.300 + aa_u, from_center)
            * (1.0 - smoothstep(0.316 - aa_u, 0.316 + aa_u, from_center)) * edge_dash * (1.0 - shoulder);
    }

    float paint_wear_noise = fbm2(vec2(along * 0.16, u * 5.0 + 2.3));
    float paint_strength = mix(0.98, 0.54, w * w)
        * mix(1.0 - w * 0.38, 1.0, paint_wear_noise)
        * mix(1.0 - w * 0.26, 1.0, fine_grain);
    float mark = clamp(edge_line + dash * center_line, 0.0, 1.0)
        * paint_strength
        * (1.0 - stamp_alpha * 0.55)
        * (1.0 - baked_crack * 0.65)
        * (1.0 - edge_dust * 0.65)
        * (1.0 - verge);
    vec3 paint_col = srgb_to_linear(mix(vec3(0.92, 0.92, 0.89), vec3(0.84, 0.82, 0.76), w));
    if (nordic_style > 0.5) {
        paint_col = mix(paint_col, srgb_to_linear(vec3(0.95, 0.72, 0.16)), center_line);
        mark = clamp(mark * 1.25, 0.0, 1.0);
    }
    vec3 col = mix(surface, paint_col, mark);

    // 6. Distance-faded tactile normal relief (asphalt grain + stamp + baked cracks + shoulder grit).
    vec2 gravel_n = vec2(0.0);
    if (near_detail > 0.005) {
        float g_dx = (fbm2((world_pos.xz + vec2(0.18, 0.0)) * 0.88 + vec2(3.7, 11.2)) - verge_grit);
        float g_dy = (fbm2((world_pos.xz + vec2(0.0, 0.18)) * 0.88 + vec2(3.7, 11.2)) - verge_grit);
        gravel_n = vec2(g_dx, g_dy) * 0.75 * shoulder * near_detail;
    }

    vec2 base_tex_n = photo_norm.xy * has_normal * (1.0 - shoulder * 0.75) * (1.0 - mark * 0.45);
    vec2 combined_n = base_tex_n * mix(0.45, 0.68, w) + stamp_n * 0.85 + baked_crack_n + gravel_n;

    // 7. Wear-scaled dry roughness + native rain wetness & wheel-track puddles.
    float base_rough = mix(0.78, 0.92, w);
    float asphalt_rough = base_rough + (fine_grain - 0.5) * 0.05;
    asphalt_rough = mix(asphalt_rough, mix(0.68, 0.78, w), wheel_track * track_amt * 0.80);
    asphalt_rough = mix(asphalt_rough, stamp_rough_target, stamp_alpha * 0.85);
    asphalt_rough = mix(asphalt_rough, 0.36, baked_crack * 0.80);
    asphalt_rough = mix(asphalt_rough, 0.94, edge_dust * 0.85);
    asphalt_rough = mix(asphalt_rough, 0.82, mark * 0.75);
    float rough = mix(asphalt_rough, 0.96, shoulder);
    float spec = mix(mix(0.48, 0.32, w), 0.16, shoulder);
    if (nordic_style > 0.5) {
        rough = mix(max(rough, 0.88), 1.0, shoulder);
        spec = mix(0.2, 0.0, shoulder);
    }

    if (wetness > 0.001) {
        float wet = clamp(wetness, 0.0, 1.0);
        float puddle_noise = fbm2(world_pos.xz * 0.22 + vec2(9.4, 21.7));
        float puddle = smoothstep(0.45, 0.75, puddle_noise + wheel_track * 0.30)
            * (1.0 - shoulder)
            * smoothstep(0.15, 0.85, wet);

        col = mix(col, col * vec3(0.52, 0.55, 0.60), wet * (1.0 - verge));
        float wet_rough = mix(0.36, 0.18, puddle);
        rough = mix(rough, mix(wet_rough, 0.66, shoulder), wet);
        spec = mix(spec, 0.64, puddle * 0.55);
        combined_n *= 1.0 - puddle * 0.75;
    }

    vec3 final_norm = normalize(vec3(combined_n, 1.0));
    NORMAL_MAP = final_norm * 0.5 + 0.5;
    NORMAL_MAP_DEPTH = mix(0.16, mix(0.38, 0.54, w), near_detail);

    // 8. Winter snow clings to shoulders and edges while wheel tracks stay clearer.
    if (snow_cover > 0.001) {
        float road_snow_n = vnoise(vec2(along * 0.16, u * 3.5));
        float edge_snow = smoothstep(0.24, 0.36, from_center + (road_snow_n - 0.5) * 0.10);
        float track_clear = 1.0 - wheel_track * 0.40;
        float road_snow = clamp(snow_cover, 0.0, 1.0)
            * clamp(shoulder * 0.94 + edge_snow * 0.48, 0.0, 0.92)
            * mix(1.0, track_clear, 1.0 - shoulder);
        col = mix(col, vec3(0.66, 0.73, 0.82), road_snow * (1.0 - verge));
        rough = mix(rough, 0.95, road_snow * 0.85);
    }

    apply_road_haze(dist, world_pos.y, cam_y, col, rough, spec);

    ALBEDO = col;
    ROUGHNESS = rough;
    SPECULAR = spec;
    ALPHA = 1.0 - verge;
}
