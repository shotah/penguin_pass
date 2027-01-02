shader_type spatial;
render_mode diffuse_lambert, specular_disabled;

#include "res://shaders/trough_common.gdshaderinc"

// rg: slope, b: tone, a: height.
uniform sampler2D rock_tex : repeat_enable, filter_linear_mipmap_anisotropic;
uniform sampler2D grass_tex : source_color, repeat_enable, filter_linear_mipmap_anisotropic;
uniform sampler2D scree_tex : source_color, repeat_enable, filter_linear_mipmap_anisotropic;
uniform float textured = 1.0;

varying vec3 wpos;
varying vec3 wnrm;
varying vec3 cam;
varying float v_shadow;
varying float v_lit;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	wnrm = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
	cam = INV_VIEW_MATRIX[3].xyz;
	v_shadow = far_shadow(wpos + wnrm * 12.0 + vec3(0.0, 8.0, 0.0));
}

float lum(vec3 c) {
	return dot(c, vec3(0.3, 0.59, 0.11));
}

// Two-sided projection for walls. Returns slope offset in world space.
vec4 wall_rock(vec3 p, vec2 w, vec2 scale, vec2 shift, out vec3 off) {
	vec4 a = vec4(0.0);
	off = vec3(0.0);
	if (w.x > 0.02) {
		vec4 s = texture(rock_tex, vec2(p.z, -p.y) / scale + shift);
		off += vec3(0.0, s.g - 0.5, s.r - 0.5) * w.x;
		a += s * w.x;
	}
	if (w.y > 0.02) {
		vec4 s = texture(rock_tex, vec2(p.x, -p.y) / scale + shift + 0.37);
		off += vec3(s.r - 0.5, s.g - 0.5, 0.0) * w.y;
		a += s * w.y;
	}
	return a / max((w.x > 0.02 ? w.x : 0.0) + (w.y > 0.02 ? w.y : 0.0), 0.001);
}

vec4 wall_noise(vec3 p, vec2 w, vec2 scale) {
	vec4 a = texture(noise_tex, vec2(p.z, p.y) / scale);
	vec4 b = texture(noise_tex, vec2(p.x, p.y) / scale + 0.41);
	return a * w.x + b * w.y;
}

void fragment() {
	vec3 n = normalize(wnrm);
	vec4 m = clamp(COLOR, 0.0, 1.0);
	float forest = m.r;
	float meadow = m.g;
	float ice = m.b;
	float sky = m.a;
	float road = UV.x;
	float stream = UV.y;
	float dist = length(VERTEX);
	float h = wpos.y - water_y;
	float steep = 1.0 - clamp(n.y, 0.0, 1.0);

	vec2 w2 = abs(n.xz);
	w2 = w2 * w2 * w2;
	w2 /= max(w2.x + w2.y, 1e-4);

	vec4 n_big = texture(noise_tex, wpos.xz / 2600.0);
	vec4 n_mid = texture(noise_tex, wpos.xz / 420.0 + 0.3);
	vec4 n_small = texture(noise_tex, wpos.xz / 61.0 + 0.7);
	vec4 n_fine = texture(noise_tex, wpos.xz / 9.0 + 0.1);
	float near = 1.0 - smoothstep(40.0, 220.0, dist);
	float far = smoothstep(150.0, 700.0, dist);

	// Rock structure at three scales.
	vec3 o1;
	vec3 o2;
	vec3 o0;
	// Tall buttresses and couloirs carry the wall from across the fjord.
	vec4 r0 = wall_rock(wpos, w2, vec2(620.0, 1300.0), vec2(0.13, 0.71), o0);
	vec4 r1 = wall_rock(wpos, w2, vec2(170.0, 300.0), vec2(0.0), o1);
	vec4 r2 = wall_rock(wpos, w2, vec2(47.0), vec2(0.21, 0.63), o2);
	vec4 top = texture(rock_tex, wpos.xz / 38.0);
	float topw = smoothstep(0.55, 0.85, n.y);
	vec4 rk = mix(r2, top, topw);
	vec3 off = mix(o0 * 2.6 * far + o1 * 1.8 + o2 * 1.4, vec3(top.r - 0.5, 0.0, top.g - 0.5) * 0.9 + o1 * 0.6, topw);
	if (near > 0.0) {
		vec3 o3;
		vec4 r3 = wall_rock(wpos, w2, vec2(8.5), vec2(0.5, 0.1), o3);
		vec4 t3 = texture(rock_tex, wpos.xz / 7.0 + 0.4);
		r3 = mix(r3, t3, topw);
		o3 = mix(o3, vec3(t3.r - 0.5, 0.0, t3.g - 0.5), topw);
		rk = mix(rk, (rk + r3) * 0.5, near);
		off += o3 * near * 1.4;
	}
	float tone = mix(r1.b * 0.55 + rk.b * 0.45, r0.b * 0.5 + r1.b * 0.3 + rk.b * 0.2, far);

	// Vertical water staining down the walls.
	vec4 streak_n = wall_noise(wpos + vec3(n_big.r * 60.0), w2, vec2(260.0, 2200.0));
	vec4 streak_f = wall_noise(wpos + vec3(streak_n.r * 20.0), w2, vec2(60.0, 700.0));
	float streak = smoothstep(0.48, 0.68, streak_n.r * 0.6 + streak_f.g * 0.4);

	vec3 rock_dark = lin(vec3(0.17, 0.175, 0.185));
	vec3 rock_mid = lin(vec3(0.37, 0.365, 0.36));
	vec3 rock_pale = lin(vec3(0.62, 0.60, 0.56));
	// Close up, keep the tone from washing out to chalk.
	tone = mix(0.5 + (tone - 0.5) * 0.7 - 0.03, tone, far);
	float t = smoothstep(0.3, 0.72, tone + (n_big.g - 0.5) * 0.35 * mix(0.5, 1.0, far) + (streak_n.g - 0.5) * 0.3 * far);
	vec3 rock = t < 0.5 ? mix(rock_dark, rock_mid, t * 2.0) : mix(rock_mid, rock_pale, t * 2.0 - 1.0);
	// Warm iron and lichen patches.
	rock *= mix(vec3(1.0), vec3(1.16, 1.0, 0.84), smoothstep(0.5, 0.72, n_mid.r * 0.6 + r0.a * 0.4) * 0.8);
	rock *= mix(1.0, 0.4, streak * (1.0 - topw) * 0.9);

	// Vegetation.
	float alt = h + (n_big.r - 0.5) * 300.0;
	float high = smoothstep(450.0, 900.0, alt);
	vec3 grass_a = lin(vec3(0.25, 0.37, 0.12));
	vec3 grass_b = lin(vec3(0.38, 0.45, 0.16));
	vec3 grass = mix(grass_a, grass_b, smoothstep(0.35, 0.65, n_mid.g * 0.6 + n_small.r * 0.4));
	// Mown hay fields with faint swathes.
	float swathe = sin((wpos.x * 0.8 + wpos.z * 0.6) * 1.3 + n_mid.r * 6.0) * 0.5 + 0.5;
	vec3 hay = mix(lin(vec3(0.40, 0.52, 0.17)), lin(vec3(0.50, 0.56, 0.22)), smoothstep(0.4, 0.6, n_mid.r));
	hay *= 1.0 + (swathe - 0.5) * 0.12 * (1.0 - smoothstep(60.0, 250.0, dist));
	grass = mix(grass, hay, meadow * 0.85);
	vec3 heath = mix(lin(vec3(0.40, 0.38, 0.22)), lin(vec3(0.47, 0.36, 0.24)), smoothstep(0.4, 0.6, n_mid.r));
	grass = mix(grass, heath, high * (1.0 - meadow));
	grass *= 0.75 + 0.5 * n_small.g;
	grass *= mix(vec3(1.0), vec3(0.72, 0.8, 0.7), smoothstep(0.55, 0.7, n_small.r) * (1.0 - meadow));
	if (near > 0.0) {
		float g = lum(texture(grass_tex, wpos.xz / 3.2).rgb);
		float g2 = lum(texture(grass_tex, wpos.zx / 11.0).rgb);
		float detail = mix(1.0, clamp((g * 0.6 + g2 * 0.4) / 0.075, 0.55, 1.5), textured);
		grass *= mix(1.0, detail * (0.78 + 0.44 * n_fine.g), near);
	}

	// Forest floor up close, canopy from afar.
	vec4 crown = texture(noise_tex, wpos.xz / 150.0 + 0.2);
	vec4 crown2 = texture(noise_tex, wpos.zx / 97.0);
	float crowns = clamp(crown.a * 0.7 + crown2.a * 0.6, 0.0, 1.2);
	vec3 canopy = mix(lin(vec3(0.08, 0.15, 0.08)), lin(vec3(0.18, 0.29, 0.12)), smoothstep(0.1, 0.9, crowns));
	canopy = mix(canopy, lin(vec3(0.27, 0.38, 0.13)) * (0.6 + 0.6 * crowns), smoothstep(0.5, 0.7, n_mid.r) * 0.6);
	vec3 floor_c = mix(grass * 0.8, lin(vec3(0.27, 0.30, 0.15)), 0.45);
	float fmask = smoothstep(0.25, 0.6, forest + (n_small.r - 0.5) * 0.4 + (crown.a - 0.4) * 0.3);
	vec3 green = mix(grass, mix(floor_c, canopy, smoothstep(120.0, 500.0, dist)), fmask);

	// Where rock shows through.
	vec3 pn = normalize(n + off * 0.5);
	float breakup = (n_mid.r - 0.5) * 0.22 + (r1.a - 0.5) * 0.35 + (rk.a - 0.5) * 0.2 + (n_small.g - 0.5) * 0.12;
	float thresh = mix(0.42, 0.26, high);
	// Blasted cuttings beside the road stay bare.
	float cutting = 1.0 - smoothstep(10.0, 23.0, road + (n_small.r - 0.5) * 8.0);
	thresh = mix(thresh, 0.27, cutting);
	float rock_m = smoothstep(thresh - 0.04, thresh + 0.06, steep + breakup);
	// Bare slabs on open high ground.
	rock_m = max(rock_m, smoothstep(0.55, 0.68, n_mid.g * 0.6 + r1.a * 0.4 + high * 0.12) * high * 0.9);
	rock_m *= 1.0 - meadow * 0.9 * (1.0 - smoothstep(0.3, 0.5, steep)) * (1.0 - cutting * 0.7);
	// Scrub and moss cling in gullies and along ledges of the lower walls.
	vec4 ledge_n = wall_noise(wpos + vec3(0.0, n_mid.r * 80.0, 0.0), w2, vec2(700.0, 160.0));
	float gully = smoothstep(0.52, 0.66, streak_n.g * 0.6 + streak_f.r * 0.4);
	float ledge = smoothstep(0.56, 0.68, ledge_n.r * 0.6 + r1.a * 0.4);
	float cling = max(gully, ledge) * (1.0 - smoothstep(250.0, 850.0, alt)) * (1.0 - smoothstep(0.6, 0.85, steep + (r1.a - 0.5) * 0.2));
	cling = smoothstep(0.25, 0.6, cling + (n_small.g - 0.5) * 0.4) * (1.0 - cutting);
	green = mix(green, mix(grass * 0.85, canopy * 1.25, 0.55 * far), cling * rock_m);
	rock_m *= 1.0 - cling * 0.85;
	// Shoreline rock.
	float shore = 1.0 - smoothstep(0.4, 1.6 + n_small.r * 1.6, h + (rk.a - 0.5) * 1.5);
	rock_m = max(rock_m, shore);

	vec3 col = mix(green, rock, rock_m);

	// Scree and gravel.
	float scree_d = 1.0;
	if (near > 0.0) {
		scree_d = mix(1.0, clamp(lum(texture(scree_tex, wpos.xz / 3.0).rgb) / 0.16, 0.5, 1.6), near * textured);
	}
	vec3 gravel = lin(vec3(0.43, 0.41, 0.38)) * scree_d;
	float talus = smoothstep(0.16, 0.26, steep) * (1.0 - rock_m) * smoothstep(0.5, 0.65, streak_n.g + high * 0.15) * (1.0 - meadow);
	col = mix(col, gravel * 0.9, talus * 0.8);
	float verge = 1.0 - smoothstep(2.9, 3.9, road + (n_small.g - 0.5) * 1.6 + (n_fine.r - 0.5) * 0.9);
	// Rubble gathers in the ditch under a cutting.
	float ditch = (1.0 - smoothstep(5.0, 7.5, road + (n_small.r - 0.5) * 3.0)) * smoothstep(0.45, 0.6, n_mid.g + 0.1) * 0.5;
	col = mix(col, gravel * 0.8, max(verge, ditch) * (1.0 - rock_m * 0.7));

	// Stream beds and wet rock.
	float bed = 1.0 - smoothstep(0.5, 3.5, stream + (n_small.g - 0.5) * 4.0);
	col = mix(col, mix(gravel * 0.7, rock * 0.6, rock_m), bed);
	float damp = (1.0 - smoothstep(1.0, 14.0, stream + (n_small.r - 0.5) * 8.0)) * 0.55 + (1.0 - smoothstep(0.0, 1.4, h + (n_small.r - 0.5))) * 0.6;
	col *= 1.0 - clamp(damp + wetness * 0.3, 0.0, 0.6);

	// Snow holds in gullies and on ledges.
	float hold = (0.5 - r1.a) * 320.0 + (n_mid.r - 0.5) * 300.0 + (n_big.g - 0.5) * 200.0 + (0.8 - sky) * 350.0 + streak * 120.0;
	float snow = smoothstep(-20.0, 30.0, wpos.y + hold - snow_line);
	snow *= 1.0 - smoothstep(0.28, 0.46, (1.0 - pn.y) + (rk.a - 0.5) * 0.2 - 0.05);
	snow = max(snow, snow_cover * (1.0 - smoothstep(0.3, 0.5, 1.0 - pn.y)) * smoothstep(0.5, 2.0, h));
	vec3 snow_c = lin(vec3(0.93, 0.95, 0.98));

	// Glacier ice with crevasses.
	float ice_m = smoothstep(0.35, 0.6, ice + (n_mid.g - 0.5) * 0.4);
	if (ice_m > 0.0) {
		vec4 cr = texture(noise_tex, vec2(wpos.x / 500.0, wpos.z / 140.0) + n_mid.r * 0.2);
		float crev = smoothstep(0.62, 0.85, cr.b) * smoothstep(0.02, 0.15, steep + 0.05);
		vec3 ice_c = mix(lin(vec3(0.80, 0.90, 0.96)), lin(vec3(0.30, 0.55, 0.75)), crev * 0.8);
		ice_c = mix(ice_c, snow_c, smoothstep(0.6, 1.0, ice) * 0.6);
		col = mix(col, ice_c, ice_m);
		rock_m *= 1.0 - ice_m;
	}
	col = mix(col, snow_c, snow);

	float bump = mix(0.25, 1.0, rock_m) * (1.0 - snow * 0.6) * (1.0 - ice_m * 0.7);
	vec3 fn = normalize(n + off * bump);
	if (fmask > 0.0) {
		fn = normalize(fn + vec3(crown.r - 0.5, 0.0, crown2.g - 0.5) * fmask * far * 1.2);
	}

	float ao = mix(0.55, 1.05, smoothstep(0.3, 0.9, sky));
	ao *= mix(1.0, 0.65 + 0.55 * rk.a, rock_m);
	col *= mix(1.0, 0.65 + 0.65 * (r0.a * 0.6 + r1.a * 0.4), rock_m * far);
	ao *= mix(1.0, 0.75 + 0.35 * crowns, fmask * far);

	ALBEDO = col;
	ROUGHNESS = 1.0;
	AO = clamp(ao, 0.3, 1.0);
	AO_LIGHT_AFFECT = 0.3;
	NORMAL = normalize((VIEW_MATRIX * vec4(fn, 0.0)).xyz);
	v_lit = v_shadow * cloud_shadow(wpos.xz);
	FOG = air(wpos, cam);
}

void light() {
	float ndl = max(dot(NORMAL, LIGHT), 0.0);
	float att = ATTENUATION;
	if (LIGHT_IS_DIRECTIONAL) {
		att = min(att, v_lit);
	}
	DIFFUSE_LIGHT += ndl * att * LIGHT_COLOR / PI;
}
