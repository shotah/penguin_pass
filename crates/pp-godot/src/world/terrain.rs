//! Chunked heightfield. Near-road chunks are finer than the hills behind them.
//!
//! Each chunk is a function of its coordinates, the course samples, and the
//! theme seed. Chunks do not read each other's meshes.

use crate::assets::Catalog;
use crate::road::CenterSample;
use crate::theme::{Theme, rgb};
use godot::classes::base_material_3d::Flags;
use godot::classes::{MeshInstance3D, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, Crossing, CrossingStyle, GalleryKind, PathSample};
pub use pp_world::Field;
use pp_world::{GroundNotch, GroundPlan, PlacedLandmark, PlannedChunk, SiteKind};

const PENGUIN_PASS_HUT_OFFSET_M: f32 = 15.0;
const PENGUIN_PASS_HUT_FOOTPRINT_M: f32 = 5.5;
const PENGUIN_PASS_KM0_VILLAGE_DISTANCE_M: f64 = 45.0;
const PENGUIN_PASS_KM0_VILLAGE_OFFSET_M: f32 = 42.0;
const PENGUIN_PASS_KM0_VILLAGE_FOOTPRINT_M: f32 = 42.0;
const PENGUIN_PASS_KM0_VILLAGE_REVEAL_M: f64 = 8.0;
const PENGUIN_PASS_CREST_STEP_M: f64 = 25.0;
const ROCK_TUNNEL_PORTAL_MARGIN_M: f64 = 3.0;

pub(crate) const TERRAIN_SHADER: &str = r#"shader_type spatial;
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
uniform float textured = 0.0;
uniform float farmland = 0.0;
uniform float desert_mode = 0.0;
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

    float snow_mask = clamp(wn.a * tex_t, 0.0, 1.0);
    if (desert_mode > 0.5) {
        float strata = smoothstep(0.28, 0.72, fract(world_pos.y * 0.16 + macro_broad * 1.4));
        vec3 sandstone = mix(layer_color1, accent_color, strata * 0.78 + 0.14);
        float cliff_t = smoothstep(0.12, 0.44, steep) * tex_t;
        base = mix(base, sandstone, cliff_t * 0.72);
        float drift = smoothstep(0.24, 0.76, patch_t);
        base *= mix(vec3(0.92, 0.91, 0.94), vec3(1.08, 1.03, 0.94), drift);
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

    float weather_snow = clamp(snow_cover, 0.0, 1.0) * (1.0 - desert_mode)
        * smoothstep(0.72, 0.88, ny + (patch_t - 0.5) * 0.10);
    vec3 weather_snow_col = mix(srgb_to_linear(vec3(0.84, 0.89, 0.94)), layer_color3, 0.55);
    base = mix(base, weather_snow_col, weather_snow * 0.86);
    snow_mask = clamp(max(snow_mask, weather_snow * 0.85), 0.0, 1.0);

    // Layer D — Slope-driven alpine granite cliffs & wind-carved snow sastrugi ripples.
    // Gentle meadows and snow slopes (< ~36 deg) stay lush green or bright sunlit snow;
    // true steep gorge walls, avalanche cliffs, and sheer rock cuts (~37..52+ deg) shear
    // crisply to painterly, faceted cool blue-slate granite with multi-scale triplanar
    // FBM shading (zero XZ stretch and zero periodic horizontal striping).
    float alpine_cliff_mask = 0.0;
    float rock_expose = 0.0;
    vec3 alpine_granite = vec3(0.0);
    vec2 tri_w = vec2(0.5, 0.5);
    if (desert_mode < 0.5 && farmland < 0.5 && tex_t > 0.01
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
    }

    float effective_snow_mask = snow_mask * (1.0 - alpine_cliff_mask);
    if (effective_snow_mask > 0.05 && desert_mode < 0.5) {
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
        base = mix(base, alpine_granite, rock_expose);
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

    // Layer E — Organic noise-warped roadside earth/gravel verge.
    if (near_detail > 0.005 && tex_t > 0.05 && v_road_dist < 9.5) {
        float verge_warp = (fbm2(world_pos.xz * 0.16 + vec2(17.1, 29.4)) - 0.5) * 3.0;
        float verge_edge = 1.0 - smoothstep(2.6, 5.4, v_road_dist + verge_warp);
        float grit = fbm2(world_pos.xz * 0.88 + vec2(3.7, 11.2));
        float tuft_breakup = mix(0.65, 1.0, smoothstep(0.24, 0.72, grit));
        float verge_mask = verge_edge * tuft_breakup * near_detail * tex_t * (1.0 - alpine_cliff_mask);
        if (verge_mask > 0.005) {
            vec3 verge_col = srgb_to_linear(vec3(0.49, 0.46, 0.39));
            if (farmland > 0.5) {
                verge_col = srgb_to_linear(vec3(0.55, 0.47, 0.35));
            } else if (desert_mode > 0.5) {
                verge_col = srgb_to_linear(vec3(0.66, 0.53, 0.39));
            }
            verge_col = mix(verge_col, srgb_to_linear(vec3(0.68, 0.72, 0.77)), effective_snow_mask);
            verge_col *= mix(0.88, 1.12, grit);
            base = mix(base, verge_col, verge_mask * 0.62);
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
    vec3 cloud_tint = mix(vec3(0.81, 0.85, 0.92), vec3(1.04, 1.02, 0.98), sun_lit);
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
        ridge_t * ridge_haze_strength + valley_mist * (1.0 - desert_mode * 0.45),
        0.0,
        0.78
    );
    vec3 mist_col = mix(haze_color, horizon_color, clamp(valley_drop * 0.45 + far_t * 0.35, 0.0, 1.0));
    vec3 graded = mix(base, mist_col, mist_t);
    ALBEDO = mix(graded, horizon_color, clamp(far_t + valley_drop * far_t * 0.12, 0.0, 1.0));
    ROUGHNESS = mix(0.98, 0.94, effective_snow_mask);
}
"#;

pub(crate) fn emit_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    chunk: &PlannedChunk,
    textured: bool,
    trail: bool,
) -> i32 {
    let (data, tris) = super::bake::build_chunk_mesh(field, theme, chunk, textured, trail);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{}_{}", chunk.cx, chunk.cz));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn copy_haze(into: &mut Gd<ShaderMaterial>, from: &Gd<ShaderMaterial>) {
    for name in [
        "haze_color",
        "horizon_color",
        "ridge_haze_start",
        "ridge_haze_end",
        "ridge_haze_strength",
        "haze_start",
        "haze_end",
        "snow_cover",
    ] {
        into.set_shader_parameter(name, &from.get_shader_parameter(name));
    }
}

pub(crate) fn terrain_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(TERRAIN_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    let _keep_vertex_colors = Flags::ALBEDO_FROM_VERTEX_COLOR;
    material
}

/// Matte travel-poster water for authored river ribbons (`#317688` → `#488E96`).
pub(crate) const RIVER_WATER_SHADER: &str = r#"shader_type spatial;
render_mode diffuse_burley, specular_disabled, cull_disabled;

uniform vec3 center_color : source_color = vec3(0.192, 0.463, 0.533);
uniform vec3 bank_color : source_color = vec3(0.282, 0.557, 0.588);

void fragment() {
	float bank_t = abs(UV.x - 0.5) * 2.0;
	vec3 base = mix(center_color, bank_color, smoothstep(0.32, 1.0, bank_t));
	float flow = UV.y * 0.07 - TIME * 0.42;
	float streak = smoothstep(0.58, 0.94, sin(flow * 6.2831853) * 0.5 + 0.5);
	base = mix(base, center_color * 1.06, streak * 0.14);
	float foam = smoothstep(0.8, 1.0, bank_t)
		* (0.32 + 0.18 * sin(UV.y * 0.38 - TIME * 1.35));
	base = mix(base, vec3(0.91, 0.96, 0.98), foam * 0.5);
	float fresnel = pow(1.0 - max(dot(NORMAL, VIEW), 0.0), 2.8);
	base = mix(base, vec3(0.58, 0.74, 0.8), fresnel * 0.16);
	ALBEDO = base;
	ROUGHNESS = 0.9;
}
"#;

pub(crate) fn river_water_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(RIVER_WATER_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

pub(crate) fn ground_color_rgba(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> [f32; 4] {
    let c = ground_color(theme, height, slope, breakup, textured, snow_line);
    [c.r, c.g, c.b, c.a]
}

fn ground_color(
    theme: &Theme,
    height: f32,
    slope: f32,
    breakup: f32,
    textured: bool,
    snow_line: f32,
) -> Color {
    let mut weight_sum = 0.0_f32;
    let mut rgb_sum = [0.0_f32; 3];
    let mut weights = [0.0_f32; 4];
    for (index, layer) in theme.ground.iter().enumerate() {
        let altitude_window = if layer.name == "snow" {
            [snow_line, snow_line + 800.0]
        } else {
            layer.altitude
        };
        let altitude = window_weight(height, altitude_window, layer.blend.max(1.0));
        let slope_w = window_weight(slope, layer.slope, layer.blend.max(0.05));
        let mut weight = altitude * slope_w;
        if layer.name == "snow" {
            weight *= smoothstep(0.25, 0.75, breakup * 0.5 + 0.5);
        }
        weight_sum += weight;
        for (channel, sum) in rgb_sum.iter_mut().enumerate() {
            *sum += layer.color[channel] * weight;
        }
        if index < 4 {
            weights[index] = weight;
        }
    }
    if weight_sum < 1.0e-4 {
        return rgb(theme.ground[0].color);
    }
    if textured {
        return Color::from_rgba(
            weights[0] / weight_sum,
            weights[1] / weight_sum,
            weights[2] / weight_sum,
            weights[3] / weight_sum,
        );
    }
    rgb([
        rgb_sum[0] / weight_sum,
        rgb_sum[1] / weight_sum,
        rgb_sum[2] / weight_sum,
    ])
}

fn window_weight(value: f32, window: [f32; 2], blend: f32) -> f32 {
    let enter = smoothstep(window[0] - blend, window[0] + blend * 0.25, value);
    let leave = 1.0 - smoothstep(window[1] - blend * 0.25, window[1] + blend, value);
    enter * leave
}

/// Ribbon samples along a path window, without wrap. `from_m` is clamped to 0.
#[must_use]
pub(crate) fn sample_path_window(
    path: &dyn PathSample,
    from_m: f64,
    to_m: f64,
) -> Vec<CenterSample> {
    let from_m = from_m.max(0.0);
    if !to_m.is_finite() || to_m <= from_m {
        return Vec::new();
    }
    let mut samples = Vec::new();
    let mut distance = from_m;
    while distance < to_m {
        samples.push(sample_at_path(path, distance));
        let here = path.tangent_at(distance);
        let next = path.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    let tail = samples.last().map(|s| s.position);
    let end = sample_at_path(path, to_m);
    if tail.is_none_or(|tail| (tail - end.position).length() > 0.5) {
        samples.push(end);
    }
    samples
}

pub(crate) fn sample_at_path(path: &dyn PathSample, distance_m: f64) -> CenterSample {
    let position = path.position_at(distance_m);
    let tangent = path.tangent_at(distance_m);
    CenterSample {
        distance_m,
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

/// Shared geometry for a bridge crossing: road frame, deck height, and downhill flow.
#[derive(Clone, Copy, Debug)]
pub(crate) struct CrossingSpan {
    pub mid_m: f64,
    pub pos: [f32; 3],
    pub dir_x: f32,
    pub dir_z: f32,
    pub pitch_rad: f32,
    pub floor_y: f32,
    pub flow_x: f32,
    pub flow_z: f32,
    pub flow_yaw: f32,
    pub half_length_m: f32,
    pub length_m: f32,
    pub drop_m: f32,
}

/// Tall multi-arch viaduct vs low valley [`pp_bridge`].
#[must_use]
pub(crate) fn is_viaduct_crossing(length_m: f32, drop_m: f32) -> bool {
    length_m >= 26.0 || drop_m >= 12.0
}

/// Road centre, deck floor, and terrain-driven flow direction for one crossing.
#[must_use]
pub(crate) fn crossing_span(
    course: &Course,
    crossing: &Crossing,
    field: &Field,
) -> Option<CrossingSpan> {
    let start = course.crossing_travel_start(crossing);
    let end = start + crossing.length_m;
    let mid = start + crossing.length_m * 0.5;
    let start_pos = course.position_at(start);
    let end_pos = course.position_at(end);
    let pos = [
        (start_pos[0] + end_pos[0]) * 0.5,
        (start_pos[1] + end_pos[1]) * 0.5,
        (start_pos[2] + end_pos[2]) * 0.5,
    ];
    let mut dir_x = end_pos[0] - start_pos[0];
    let mut dir_z = end_pos[2] - start_pos[2];
    let horiz = (dir_x * dir_x + dir_z * dir_z).sqrt();
    if horiz < 1.0e-4 {
        return None;
    }
    dir_x /= horiz;
    dir_z /= horiz;
    let pitch_rad = (end_pos[1] - start_pos[1]).atan2(horiz);
    let floor_y = pos[1] + 0.08 - crossing.drop_m as f32;
    let left_x = dir_z;
    let left_z = -dir_x;
    let right_x = -dir_z;
    let right_z = dir_x;
    // Sample far enough off-road to stay outside crossing notches and tarn pads.
    let h_left = field.height(pos[0] + left_x * 42.0, pos[2] + left_z * 42.0);
    let h_right = field.height(pos[0] + right_x * 42.0, pos[2] + right_z * 42.0);
    let (flow_x, flow_z) = if h_left >= h_right {
        (right_x, right_z)
    } else {
        (left_x, left_z)
    };
    let flow_yaw = (-flow_x).atan2(-flow_z);
    Some(CrossingSpan {
        mid_m: mid,
        pos,
        dir_x,
        dir_z,
        pitch_rad,
        floor_y,
        flow_x,
        flow_z,
        flow_yaw,
        half_length_m: (crossing.length_m * 0.5) as f32,
        length_m: crossing.length_m as f32,
        drop_m: crossing.drop_m as f32,
    })
}

fn flow_offset(span: &CrossingSpan, along_m: f32, lift_y: f32) -> [f32; 3] {
    [
        span.pos[0] + span.flow_x * along_m,
        span.floor_y + lift_y,
        span.pos[2] + span.flow_z * along_m,
    ]
}

/// Ground cuts under bridge spans, shared by the live build and scatter checksum.
pub(crate) fn apply_crossing_notches(course: &Course, field: &mut Field) {
    field.set_notches(notches_for_crossings(course, field));
}

fn crossing_uses_viaduct_notch(crossing: &Crossing, span: &CrossingSpan) -> bool {
    match crossing.style {
        CrossingStyle::Viaduct => true,
        CrossingStyle::StoneArch => is_viaduct_crossing(span.length_m, span.drop_m),
        CrossingStyle::CoveredWood | CrossingStyle::IronTruss => false,
    }
}

/// True when a crossing sits on an authored river ribbon (skip modular creek kits).
#[must_use]
pub(crate) fn crossing_over_authored_river(field: &Field, span: &CrossingSpan) -> bool {
    field.is_in_river(span.pos[0], span.pos[2], 6.0)
}

pub(crate) fn notches_for_crossings(course: &Course, field: &Field) -> Vec<GroundNotch> {
    let mut notches = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        let viaduct = crossing_uses_viaduct_notch(crossing, &span);
        // Inset the terrain cut cleanly inside the solid stone abutments / end piers
        // so the 4 m terrain grid does not slope down into a pit outside the bridge.
        let half_length_m = if viaduct {
            (span.half_length_m - 1.15).max(8.0)
        } else {
            match crossing.style {
                CrossingStyle::CoveredWood => (span.half_length_m - 1.85).max(4.0),
                CrossingStyle::IronTruss => (span.half_length_m - 2.25).max(8.0),
                CrossingStyle::StoneArch | CrossingStyle::Viaduct => {
                    (span.half_length_m - 1.35).max(2.0)
                }
            }
        };
        notches.push(GroundNotch {
            x: span.pos[0],
            z: span.pos[2],
            dir_x: span.dir_x,
            dir_z: span.dir_z,
            half_length_m,
            half_width_m: if viaduct { 28.0 } else { 8.4 },
            floor_y: if viaduct {
                span.floor_y - 1.5 - span.half_length_m * span.pitch_rad.sin().abs()
            } else {
                span.floor_y - 0.04
            },
            side_blend_m: if viaduct { 14.0 } else { 3.8 },
        });
    }
    notches
}

/// Scatter exclusions for modular water beside each bridge (no terrain pads).
#[must_use]
pub(crate) fn crossing_water_landmarks(course: &Course, field: &Field) -> Vec<PlacedLandmark> {
    let mut placed = Vec::new();
    for crossing in course.crossings() {
        let Some(span) = crossing_span(course, crossing, field) else {
            continue;
        };
        if is_viaduct_crossing(span.length_m, span.drop_m)
            || crossing_over_authored_river(field, &span)
        {
            continue;
        }
        let reveal = course.position_at(span.mid_m);
        let reveal_x = reveal[0];
        let reveal_z = reveal[2];
        let upstream = flow_offset(&span, -8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_inlet_tunnel".to_owned(),
            x: upstream[0],
            z: upstream[2],
            ground_y: field.height(upstream[0], upstream[2]),
            yaw: span.flow_yaw,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
        let downstream = flow_offset(&span, 8.0, 0.0);
        placed.push(PlacedLandmark {
            id: "crossing_outlet_tunnel".to_owned(),
            x: downstream[0],
            z: downstream[2],
            ground_y: field.height(downstream[0], downstream[2]),
            yaw: span.flow_yaw + std::f32::consts::PI,
            distance_m: span.mid_m,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 6.0,
            reveal_x,
            reveal_z,
            reveal_m: span.mid_m,
        });
    }
    placed
}

/// Snapped modular water props along the downhill flow under one bridge:
/// `pp_creek_tunnel` (hillside inlet) -> `pp_creek` (bridge) -> `pp_creek_tunnel` (meadow outlet).
#[must_use]
pub(crate) fn crossing_water_pieces(span: &CrossingSpan) -> Vec<(&'static str, [f32; 3], f32)> {
    if is_viaduct_crossing(span.length_m, span.drop_m) {
        return [-16.0_f32, -8.0, 0.0, 8.0, 16.0]
            .into_iter()
            .map(|along_m| ("pp_creek", flow_offset(span, along_m, 0.0), span.flow_yaw))
            .collect();
    }
    vec![
        (
            "pp_creek_tunnel",
            flow_offset(span, -8.0, 0.0),
            span.flow_yaw,
        ),
        ("pp_creek", flow_offset(span, 0.0, 0.0), span.flow_yaw),
        (
            "pp_creek_tunnel",
            flow_offset(span, 8.0, 0.0),
            span.flow_yaw + std::f32::consts::PI,
        ),
    ]
}

/// Highest along-track distance on Penguin Pass (pass saddle crest).
#[must_use]
pub(crate) fn penguin_pass_crest_distance_m(course: &Course) -> f64 {
    let length = course.length_m();
    let mut best_d = 0.0;
    let mut best_e = f32::MIN;
    let mut d = 0.0;
    while d <= length {
        let elev = course.elevation_at(d);
        if elev > best_e {
            best_e = elev;
            best_d = d;
        }
        d += PENGUIN_PASS_CREST_STEP_M;
    }
    best_d
}

struct RoadsideLandmark<'a> {
    id: &'a str,
    distance_m: f64,
    offset_m: f32,
    footprint_m: f32,
    reveal_m: f64,
    site: SiteKind,
    parallel_to_road: bool,
}

fn landmark_beside_road(
    course: &Course,
    field: &Field,
    spec: RoadsideLandmark<'_>,
) -> Option<PlacedLandmark> {
    let pos = course.position_at(spec.distance_m);
    let tangent = course.tangent_at(spec.distance_m);
    let mut tx = tangent[0];
    let mut tz = tangent[2];
    let len = (tx * tx + tz * tz).sqrt();
    if len < 1.0e-4 {
        return None;
    }
    tx /= len;
    tz /= len;
    let x = pos[0] + tz * spec.offset_m;
    let z = pos[2] - tx * spec.offset_m;
    let ground_y = field.height(x, z);
    let yaw = if spec.parallel_to_road {
        // Align the village lane parallel to the road so church & chalets never project across asphalt.
        (-tx).atan2(-tz)
    } else {
        let face_x = -tz;
        let face_z = tx;
        (-face_x).atan2(-face_z)
    };
    let reveal = course.position_at(spec.reveal_m);
    Some(PlacedLandmark {
        id: spec.id.to_owned(),
        x,
        z,
        ground_y,
        yaw,
        distance_m: spec.distance_m,
        site: spec.site,
        pad: None,
        footprint_m: spec.footprint_m,
        reveal_x: reveal[0],
        reveal_z: reveal[2],
        reveal_m: spec.reveal_m,
    })
}

/// Scatter footprint and landmark hook for the Penguin Pass alpine hut.
///
/// Suppressed when the course already pins a `"hut"` via `course.landmarks()`.
#[must_use]
pub(crate) fn penguin_pass_hut_landmark(course: &Course, field: &Field) -> Option<PlacedLandmark> {
    if course.name() != "Penguin Pass" || course.landmarks().iter().any(|site| site.id == "hut") {
        return None;
    }
    let crest_m = penguin_pass_crest_distance_m(course);
    let reveal_m = (crest_m - 55.0).max(0.0);
    landmark_beside_road(
        course,
        field,
        RoadsideLandmark {
            id: "hut",
            distance_m: crest_m,
            offset_m: PENGUIN_PASS_HUT_OFFSET_M,
            footprint_m: PENGUIN_PASS_HUT_FOOTPRINT_M,
            reveal_m,
            site: SiteKind::Summit,
            parallel_to_road: false,
        },
    )
}

/// Km 0 valley village beside the start straight on Penguin Pass.
///
/// Suppressed when the course already pins a `"village"` via `course.landmarks()`.
#[must_use]
pub(crate) fn penguin_pass_km0_village_landmark(
    course: &Course,
    field: &Field,
) -> Option<PlacedLandmark> {
    if course.name() != "Penguin Pass" || course.landmarks().iter().any(|site| site.id == "village")
    {
        return None;
    }
    landmark_beside_road(
        course,
        field,
        RoadsideLandmark {
            id: "village",
            distance_m: PENGUIN_PASS_KM0_VILLAGE_DISTANCE_M,
            offset_m: PENGUIN_PASS_KM0_VILLAGE_OFFSET_M,
            footprint_m: PENGUIN_PASS_KM0_VILLAGE_FOOTPRINT_M,
            reveal_m: PENGUIN_PASS_KM0_VILLAGE_REVEAL_M,
            site: SiteKind::Straight,
            parallel_to_road: true,
        },
    )
}

fn in_rock_tunnel_interior(course: &Course, distance_m: f64) -> bool {
    course.galleries().iter().any(|gallery| {
        if gallery.kind != GalleryKind::RockTunnel {
            return false;
        }
        let interior_start = gallery.start_m + ROCK_TUNNEL_PORTAL_MARGIN_M;
        let interior_end = gallery.start_m + gallery.length_m - ROCK_TUNNEL_PORTAL_MARGIN_M;
        distance_m > interior_start && distance_m < interior_end
    })
}

fn rock_tunnel_roadbed_keep_mask(course: &Course, sample_count: usize) -> Vec<bool> {
    let centerline = sample_centerline(course);
    if sample_count == centerline.len() {
        return centerline
            .iter()
            .map(|sample| !in_rock_tunnel_interior(course, sample.distance_m))
            .collect();
    }
    let denom = sample_count.saturating_sub(1).max(1) as f64;
    let length = course.length_m();
    (0..sample_count)
        .map(|i| !in_rock_tunnel_interior(course, length * (i as f64) / denom))
        .collect()
}

/// Closed-course [`Field`] with directed authored zones, theme relief, and bridge notches.
#[must_use]
pub(crate) fn closed_course_field(course: &Course, raw: &[[f32; 3]], theme: &Theme) -> Field {
    let has_rock_tunnel = course
        .galleries()
        .iter()
        .any(|gallery| gallery.kind == GalleryKind::RockTunnel);
    let banks = super::bake::road_bank_rad_per_centerline_sample(course);
    let (mut field, field_banks) = if has_rock_tunnel {
        let keep_mask = rock_tunnel_roadbed_keep_mask(course, raw.len());
        let filtered_raw: Vec<[f32; 3]> = raw
            .iter()
            .zip(&keep_mask)
            .filter_map(|(&sample, &keep)| keep.then_some(sample))
            .collect();
        let filtered_banks: Vec<f32> = if banks.len() == keep_mask.len() {
            banks
                .iter()
                .zip(&keep_mask)
                .filter_map(|(&bank, &keep)| keep.then_some(bank))
                .collect()
        } else {
            Vec::new()
        };
        (Field::new(&filtered_raw, theme.seed as i32), filtered_banks)
    } else {
        (Field::new(raw, theme.seed as i32), banks)
    };
    field.set_course_zones(course);
    field.use_relief(theme.relief.clone(), theme.seed);
    apply_crossing_notches(course, &mut field);
    field.set_rivers(course.rivers().to_vec());
    field.set_water_table_y(course.water_table_y());
    field.set_gallery_mounds(super::bake::gallery_mounds_for_course(course));
    field.set_road_banks(&field_banks);
    field
}

/// Sliding window for endless rides: short bake reach and theme snow line.
pub(crate) fn field_from_samples_streaming(
    samples: &[CenterSample],
    theme: &Theme,
    reach_m: f32,
) -> Field {
    let raw: Vec<[f32; 3]> = samples
        .iter()
        .map(|sample| [sample.position.x, sample.position.y, sample.position.z])
        .collect();
    let mut field = Field::new(&raw, theme.seed as i32);
    field.use_relief_reach(theme.relief.clone(), theme.seed, reach_m);
    field.set_snow_line(theme.relief.snow_line_m);
    field
}

pub(crate) fn terrain_material_for(catalog: &Catalog, theme: &Theme) -> (Gd<ShaderMaterial>, bool) {
    let mut material = terrain_material();
    material.set_shader_parameter("haze_color", &rgb(theme.fog.color).to_variant());
    material.set_shader_parameter("horizon_color", &rgb(theme.sky.horizon).to_variant());
    for index in 0..4 {
        let color = theme
            .ground
            .get(index)
            .or_else(|| theme.ground.last())
            .map(|layer| layer.color)
            .unwrap_or([0.5, 0.5, 0.5]);
        material.set_shader_parameter(&format!("layer_color{index}"), &rgb(color).to_variant());
    }
    let accent = match theme.name.as_str() {
        "desert" => [0.83, 0.59, 0.36],
        "farmland" => [0.23, 0.38, 0.21],
        _ => [0.43, 0.55, 0.28],
    };
    material.set_shader_parameter("accent_color", &rgb(accent).to_variant());
    let textured = catalog.bind_ground(&mut material, theme);
    material.set_shader_parameter(
        "farmland",
        &(if theme.name == "farmland" {
            1.0_f32
        } else {
            0.0_f32
        })
        .to_variant(),
    );
    material.set_shader_parameter(
        "desert_mode",
        &(if theme.name == "desert" {
            1.0_f32
        } else {
            0.0_f32
        })
        .to_variant(),
    );
    (material, textured)
}

pub(crate) fn emit_field_chunk(
    parent: &mut Gd<Node3D>,
    field: &Field,
    theme: &Theme,
    material: &Gd<ShaderMaterial>,
    cx: i32,
    cz: i32,
    textured: bool,
) -> i32 {
    let (data, tris) = super::bake::build_field_chunk_mesh(field, theme, cx, cz, textured);
    let mesh = crate::mesh_util::upload_mesh(&data);
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(&format!("Chunk{cx}_{cz}"));
    node.set_mesh(&mesh);
    node.set_surface_override_material(0, material);
    parent.add_child(&node);
    tris
}

pub(crate) fn find_planned_chunk(plan: &GroundPlan, cx: i32, cz: i32) -> Option<&PlannedChunk> {
    plan.chunks
        .iter()
        .find(|chunk| chunk.cx == cx && chunk.cz == cz)
}

pub(crate) fn sample_centerline(course: &Course) -> Vec<CenterSample> {
    let length = course.length_m();
    let mut distances = Vec::new();
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        distances.push(start);
        distances.push(start + crossing.length_m);
    }
    let mut distance = 0.0;
    while distance < length {
        distances.push(distance);
        let here = course.tangent_at(distance);
        let next = course.tangent_at(distance + 2.0);
        let dot = here[0] * next[0] + here[1] * next[1] + here[2] * next[2];
        let step = if dot < 0.985 { 1.0 } else { 2.0 };
        distance += step;
    }
    distances.sort_by(|left, right| left.partial_cmp(right).unwrap_or(std::cmp::Ordering::Equal));
    distances.dedup_by(|left, right| (*left - *right).abs() < 1.0e-6);
    let mut samples: Vec<CenterSample> = distances
        .into_iter()
        .filter(|&d| d < length)
        .map(|d| sample_at(course, d))
        .collect();
    samples.push(sample_loop_close(course));
    samples
}

/// Travel-direction `(start_m, end_m)` for each crossing. Used to omit ribbon quads.
#[must_use]
pub(crate) fn crossing_travel_spans(course: &Course) -> Vec<(f64, f64)> {
    course
        .crossings()
        .iter()
        .map(|crossing| {
            let start = course.crossing_travel_start(crossing);
            (start, start + crossing.length_m)
        })
        .collect()
}

fn sample_at(course: &Course, distance: f64) -> CenterSample {
    let position = course.position_at(distance);
    let tangent = course.tangent_at(distance);
    CenterSample {
        distance_m: distance,
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

fn sample_loop_close(course: &Course) -> CenterSample {
    let position = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    CenterSample {
        distance_m: course.length_m(),
        position: Vector3::new(position[0], position[1] + 0.08, position[2]),
        tangent: Vector3::new(tangent[0], tangent[1], tangent[2]),
    }
}

pub(crate) fn detail_noise(x: f32, z: f32) -> f32 {
    let ix = (x * 0.17).floor();
    let iz = (z * 0.17).floor();
    let fx = (x * 0.17).fract();
    let fz = (z * 0.17).fract();
    let h = |a: f32, b: f32| {
        let n = a.to_bits().wrapping_mul(374761393) ^ b.to_bits().wrapping_mul(668265263);
        (n >> 8) as f32 / 16_777_216.0
    };
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uz = fz * fz * (3.0 - 2.0 * fz);
    let a = h(ix, iz);
    let b = h(ix + 1.0, iz);
    let c = h(ix, iz + 1.0);
    let d = h(ix + 1.0, iz + 1.0);
    (a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz) * 2.0 - 1.0
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[cfg(test)]
mod crossing_tests {
    use std::str::FromStr;

    use super::*;
    use pp_course::Course;

    #[test]
    fn viaduct_thresholds() {
        assert!(!is_viaduct_crossing(11.6, 2.15));
        assert!(!is_viaduct_crossing(25.9, 11.9));
        assert!(is_viaduct_crossing(26.0, 2.0));
        assert!(is_viaduct_crossing(11.6, 12.0));
        assert!(is_viaduct_crossing(44.0, 28.0));
    }

    #[test]
    fn bridge_notch_stays_narrow() {
        let course = Course::penguin_pass();
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position.x, s.position.y, s.position.z])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.use_relief(pp_view::theme::Theme::builtin().relief.clone(), 0);
        let notches = notches_for_crossings(&course, &field);
        assert_eq!(notches.len(), 4);
        assert!(
            notches[0].half_length_m > 4.35 && notches[0].half_length_m < 5.0,
            "bridge notch should clear the 4.35 m arch while staying inside the 5.80 m abutments: {}",
            notches[0].half_length_m
        );
        assert!((notches[0].half_width_m - 8.4).abs() < 0.01);
        assert!((notches[0].side_blend_m - 3.8).abs() < 0.01);
        for viaduct in &notches[1..] {
            assert!(
                viaduct.half_length_m > 20.8 && viaduct.half_length_m < 21.5,
                "viaduct notch should clear the outer arches while staying inside end piers: {}",
                viaduct.half_length_m
            );
            assert!((viaduct.half_width_m - 28.0).abs() < 0.01);
            assert!((viaduct.side_blend_m - 14.0).abs() < 0.01);
        }
    }

    #[test]
    fn covered_wood_notch_insets_inside_abutments() {
        let json = r#"{
            "name": "Wood",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 120.0}],
            "grade": [{"type": "hold", "length_m": 120.0, "grade_pct": 0.0}],
            "crossings": [{
                "start_m": 30.0,
                "length_m": 12.0,
                "drop_m": 2.0,
                "surface": "wooden-boards",
                "style": "covered-wood"
            }]
        }"#;
        let course = Course::from_str(json).expect("covered");
        let samples = sample_centerline(&course);
        let raw: Vec<[f32; 3]> = samples
            .iter()
            .map(|s| [s.position.x, s.position.y, s.position.z])
            .collect();
        let mut field = Field::new(&raw, 0);
        field.use_relief(pp_view::theme::Theme::builtin().relief.clone(), 0);
        let notches = notches_for_crossings(&course, &field);
        assert_eq!(notches.len(), 1);
        let half_span = (course.crossings()[0].length_m * 0.5) as f32;
        assert!((notches[0].half_length_m - (half_span - 1.85).max(4.0)).abs() < 0.01);
    }

    #[test]
    fn viaduct_water_chain_along_gorge_floor() {
        let span = CrossingSpan {
            mid_m: 100.0,
            pos: [0.0, 50.0, 0.0],
            dir_x: 0.0,
            dir_z: 1.0,
            floor_y: 20.0,
            flow_x: 1.0,
            flow_z: 0.0,
            flow_yaw: 0.0,
            half_length_m: 22.0,
            length_m: 44.0,
            drop_m: 26.0,
            pitch_rad: 0.0,
        };
        let water = crossing_water_pieces(&span);
        assert_eq!(water.len(), 5);
        assert!(water.iter().all(|(id, _, _)| *id == "pp_creek"));
        let creek = crossing_water_pieces(&CrossingSpan {
            length_m: 11.6,
            drop_m: 2.15,
            ..span
        });
        assert_eq!(creek.len(), 3);
        assert_eq!(creek[0].0, "pp_creek_tunnel");
    }

    #[test]
    fn closed_course_field_excludes_rock_tunnel_interior_under_overpass() {
        let arc_angle = 1.5 * std::f64::consts::PI;
        let arc_len = 100.0 * arc_angle;
        let climb_len = 280.0;
        let upper_flat_len = arc_len - climb_len + 200.0;
        let json = format!(
            r#"{{
                "name": "OverpassTunnel",
                "closed": false,
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": 200.0}},
                    {{"type": "arc", "radius_m": 100.0, "angle_rad": {arc_angle:.15}}},
                    {{"type": "line", "length_m": 200.0}}
                ],
                "grade": [
                    {{"type": "hold", "length_m": 200.0, "grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {climb_len:.1}, "grade_pct": 5.0}},
                    {{"type": "hold", "length_m": {upper_flat_len:.15}, "grade_pct": 0.0}}
                ],
                "galleries": [
                    {{"start_m": 10.0, "length_m": 20.0, "kind": "avalanche-gallery", "open_side": "right"}},
                    {{"start_m": 65.0, "length_m": 70.0, "kind": "rock-tunnel"}}
                ]
            }}"#
        );
        let course = Course::from_str(&json).expect("self-crossing tunnel course");
        let theme = Theme::builtin();

        assert!(!in_rock_tunnel_interior(&course, 20.0));
        assert!(!in_rock_tunnel_interior(&course, 65.0));
        assert!(!in_rock_tunnel_interior(&course, 68.0));
        assert!(in_rock_tunnel_interior(&course, 68.1));
        assert!(in_rock_tunnel_interior(&course, 100.0));
        assert!(in_rock_tunnel_interior(&course, 131.9));
        assert!(!in_rock_tunnel_interior(&course, 132.0));
        assert!(!in_rock_tunnel_interior(&course, 135.0));

        for variant in [course.clone(), course.reversed()] {
            let samples = sample_centerline(&variant);
            let raw: Vec<[f32; 3]> = samples
                .iter()
                .map(|s| [s.position.x, s.position.y, s.position.z])
                .collect();
            let keep_mask = rock_tunnel_roadbed_keep_mask(&variant, raw.len());
            let banks = crate::world::bake::road_bank_rad_per_centerline_sample(&variant);
            assert_eq!(keep_mask.len(), raw.len());
            assert_eq!(keep_mask.len(), banks.len());
            assert!(
                keep_mask.iter().filter(|&&k| !k).count() >= 25,
                "expected ~64 m tunnel interior to omit samples"
            );

            let field = closed_course_field(&variant, &raw, &theme);

            let crossing_h = field.height(100.0, 0.0);
            assert!(
                (13.7..=14.1).contains(&crossing_h),
                "expected overpass crossing height near upper road (~13.86 m), got {crossing_h} (reversed={})",
                variant.is_reversed()
            );
            let (crossing_road_dist, crossing_road_y) = field.road(100.0, 0.0);
            assert!(
                crossing_road_dist < 1.5 && (13.7..=14.1).contains(&crossing_road_y),
                "expected roadbed at crossing to match upper road, got dist={crossing_road_dist}, y={crossing_road_y}"
            );

            for approach_x in [55.0_f32, 145.0_f32] {
                let approach_h = field.height(approach_x, 0.0);
                assert!(
                    (-0.4..=0.2).contains(&approach_h),
                    "expected approach at x={approach_x} near 0 m, got {approach_h} (reversed={})",
                    variant.is_reversed()
                );
            }

            for portal_x in [66.0_f32, 134.0_f32] {
                let (dist, road_y) = field.road(portal_x, 0.0);
                assert!(
                    dist < 1.5 && (-0.4..=0.2).contains(&road_y),
                    "expected portal threshold at x={portal_x} kept in roadbed, got dist={dist}, y={road_y}"
                );
            }
        }
    }
}

#[cfg(test)]
mod terrain_shader_tests {
    use super::TERRAIN_SHADER;

    #[test]
    fn terrain_shader_clamps_vertex_color_before_splat() {
        assert!(
            TERRAIN_SHADER.contains("clamp(COLOR, vec4(0.0), vec4(1.0))"),
            "terrain fragment should clamp COLOR for MSAA extrapolation"
        );
        assert!(
            !TERRAIN_SHADER.contains("srgb_to_linear(COLOR.rgb)"),
            "terrain should not pass raw COLOR.rgb to srgb_to_linear"
        );
    }

    #[test]
    fn terrain_shader_has_stylized_surface_layers() {
        assert!(
            TERRAIN_SHADER.contains("render_mode diffuse_burley, specular_disabled;"),
            "terrain must stay matte travel-poster (and keep horizon_peak_material replace target)"
        );
        assert!(TERRAIN_SHADER.contains("v_road_dist = UV.x;"));
        assert!(TERRAIN_SHADER.contains("v_concavity = UV.y;"));
        assert!(TERRAIN_SHADER.contains("TIME * 0.012"));
        assert!(TERRAIN_SHADER.contains("VIEW_MATRIX * vec4(perturbed_world, 0.0)"));
        assert!(TERRAIN_SHADER.contains("near_detail"));
        assert!(TERRAIN_SHADER.contains("mid_detail"));
    }

    #[test]
    fn terrain_shader_exposes_alpine_granite_on_steep_snow_cliffs() {
        assert!(
            TERRAIN_SHADER.contains("alpine_cliff_mask = smoothstep(0.20, 0.38, cliff_slope)"),
            "only true steep slopes (~37..52+ deg) must transition into exposed alpine granite"
        );
        assert!(
            TERRAIN_SHADER.contains("effective_snow_mask = snow_mask * (1.0 - alpine_cliff_mask)"),
            "snow must shear off steep alpine cliffs instead of plastering gorge walls"
        );
        assert!(
            TERRAIN_SHADER.contains("world_pos.x * 0.055, world_pos.y * 0.095")
                && TERRAIN_SHADER.contains("world_pos.z * 0.055, world_pos.y * 0.095"),
            "cliff granite should sample triplanar vertical coordinates so walls do not stretch"
        );
        assert!(
            !TERRAIN_SHADER.contains("strata_phase") && !TERRAIN_SHADER.contains("ledge_phase"),
            "alpine cliffs must not use periodic horizontal sine/triangle zebra stripes"
        );
        assert!(
            TERRAIN_SHADER.contains("vec3(0.24, 0.29, 0.36)")
                && TERRAIN_SHADER.contains("vec3(0.36, 0.41, 0.48)")
                && TERRAIN_SHADER.contains("vec3(0.46, 0.50, 0.56)"),
            "exposed granite should stay in rich cool slate tones without washing out afar"
        );
        assert!(
            TERRAIN_SHADER.contains("base = mix(base, alpine_granite, rock_expose);"),
            "exposed granite must override snow albedo on steep alpine cliffs"
        );
    }
}
