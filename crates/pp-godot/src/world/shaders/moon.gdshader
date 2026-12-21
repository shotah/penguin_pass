shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, shadows_disabled, fog_disabled;

uniform float opacity = 0.0;
uniform float daylight_blend = 0.0;
uniform vec3 sky_tint : source_color = vec3(0.08, 0.12, 0.22);
uniform vec3 sun_light_dir = vec3(0.68, 0.26, 0.68);

varying vec3 v_local_n;

float hash3(vec3 p) {
	p = fract(p * 0.3183099 + 0.1);
	p *= 17.0;
	return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

vec3 hash33(vec3 p) {
	p = vec3(
		dot(p, vec3(127.1, 311.7, 74.7)),
		dot(p, vec3(269.5, 183.3, 246.1)),
		dot(p, vec3(113.5, 271.9, 124.6))
	);
	return fract(sin(p) * 43758.5453);
}

float noise3(vec3 x) {
	vec3 i = floor(x);
	vec3 f = fract(x);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(
			mix(hash3(i + vec3(0.0, 0.0, 0.0)), hash3(i + vec3(1.0, 0.0, 0.0)), f.x),
			mix(hash3(i + vec3(0.0, 1.0, 0.0)), hash3(i + vec3(1.0, 1.0, 0.0)), f.x),
			f.y
		),
		mix(
			mix(hash3(i + vec3(0.0, 0.0, 1.0)), hash3(i + vec3(1.0, 0.0, 1.0)), f.x),
			mix(hash3(i + vec3(0.0, 1.0, 1.0)), hash3(i + vec3(1.0, 1.0, 1.0)), f.x),
			f.y
		),
		f.z
	);
}

float fbm(vec3 p) {
	float v = 0.0;
	float amp = 0.52;
	for (int i = 0; i < 4; i++) {
		v += amp * noise3(p);
		p = p * 2.07 + vec3(13.1, 7.7, 5.3);
		amp *= 0.5;
	}
	return v;
}

float mare_basin(vec3 n, vec3 center, float radius, float warp) {
	float d = length(n - normalize(center)) + warp;
	return 1.0 - smoothstep(radius * 0.45, radius, d);
}

// Returns vec4(bowl_darken, relief_shade, bright_ejecta, dark_floor) for one circular crater.
vec4 crater(vec3 n, vec3 center, float radius, vec3 light_dir, float ray_strength, float dark_floor) {
	vec3 c = normalize(center);
	vec3 diff = n - c;
	float d = length(diff) / radius;
	if (d > 5.8 && ray_strength <= 0.01) {
		return vec4(0.0);
	}
	float bowl = 1.0 - smoothstep(0.54, 0.88, d);
	float rim = exp(-pow((d - 0.96) / 0.14, 2.0));
	float peak = (1.0 - smoothstep(0.0, 0.24, d)) * step(0.095, radius);

	// Tangent vector pointing radially outward from crater center across the sphere.
	vec3 radial = diff - n * dot(diff, n);
	float rlen = length(radial);
	vec3 rdir = rlen > 0.0001 ? radial / rlen : vec3(0.0, 1.0, 0.0);
	float sun_align = dot(rdir, light_dir);

	// Concave bowl: sunward inner wall (sun_align > 0) is cast in dark shadow;
	// opposite inner wall (sun_align < 0) catches bright sunlight.
	// Raised rim: sunward outer lip catches bright highlight; far flank drops into shadow.
	float inner_wall = smoothstep(0.18, 0.72, d) * (1.0 - smoothstep(0.76, 0.94, d));
	float outer_flank = smoothstep(0.92, 1.02, d) * (1.0 - smoothstep(1.04, 1.32, d));
	float relief = -sun_align * inner_wall * 0.85
		+ sun_align * rim * 0.58
		- max(-sun_align, 0.0) * outer_flank * 0.28
		+ peak * (0.28 + 0.18 * sun_align);

	float ejecta = exp(-pow(max(d - 0.90, 0.0) / 0.42, 2.0)) * 0.28 * (1.0 - smoothstep(0.0, 0.65, d));
	if (ray_strength > 0.01 && d > 0.72 && d < 5.6) {
		vec3 up_ref = abs(c.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
		vec3 t1 = normalize(cross(up_ref, c));
		vec3 t2 = cross(c, t1);
		float ang = atan(dot(rdir, t2), dot(rdir, t1));
		float rays = pow(0.5 + 0.5 * sin(ang * 7.0 + 0.8), 3.2) * 0.62
			+ pow(0.5 + 0.5 * sin(ang * 13.0 - 1.4), 4.5) * 0.38;
		float ray_falloff = (1.0 - smoothstep(0.95, 5.4, d)) * smoothstep(0.72, 1.08, d);
		ejecta += rays * ray_falloff * ray_strength;
	}
	return vec4(bowl, relief, ejecta, bowl * dark_floor);
}

// 3D cellular field of procedural impact craters at a given spatial scale.
// Returns vec2(bowl_darken, directional_relief).
vec2 crater_field(vec3 n, float scale, vec3 light_dir, float density) {
	vec3 p = n * scale;
	vec3 cell = floor(p);
	float bowl_acc = 0.0;
	float relief_acc = 0.0;
	for (int z = -1; z <= 1; z++) {
		for (int y = -1; y <= 1; y++) {
			for (int x = -1; x <= 1; x++) {
				vec3 g = cell + vec3(float(x), float(y), float(z));
				vec3 h = hash33(g);
				if (h.z > density) {
					continue;
				}
				vec3 center = g + 0.16 + 0.68 * h;
				vec3 diff = p - center;
				float rad = 0.22 + 0.26 * fract(h.x * 13.7 + h.y * 7.3);
				float d = length(diff) / rad;
				if (d >= 1.25) {
					continue;
				}
				float bowl = 1.0 - smoothstep(0.48, 0.86, d);
				float rim = exp(-pow((d - 0.94) / 0.16, 2.0));
				vec3 radial = diff - n * dot(diff, n);
				float rlen = length(radial);
				vec3 rdir = rlen > 0.0001 ? radial / rlen : vec3(0.0, 1.0, 0.0);
				float sun_align = dot(rdir, light_dir);
				float inner_wall = smoothstep(0.16, 0.72, d) * (1.0 - smoothstep(0.76, 0.94, d));
				float rel = -sun_align * inner_wall * 0.78 + sun_align * rim * 0.45;
				bowl_acc = max(bowl_acc, bowl);
				relief_acc += rel;
			}
		}
	}
	return vec2(bowl_acc, clamp(relief_acc, -0.95, 0.95));
}

void vertex() {
	v_local_n = normalize(NORMAL);
}

void fragment() {
	vec3 n = normalize(v_local_n);
	vec3 light_dir = normalize(sun_light_dir);

	float macro = fbm(n * 3.6);
	float detail = fbm(n * 11.5 + vec3(4.2, 1.7, 8.9));
	float micro = fbm(n * 24.0 + vec3(9.1, 3.4, 2.6));
	float warp = (macro - 0.5) * 0.17 + (detail - 0.5) * 0.05;

	// Recognizable near-side lunar maria basins (Oceanus Procellarum, Imbrium, Serenitatis,
	// Tranquillitatis, Fecunditatis, Crisium, Nubium, Humorum).
	float maria = 0.0;
	maria = max(maria, mare_basin(n, vec3(-0.44, 0.05, 0.89), 0.44, warp));        // Oceanus Procellarum
	maria = max(maria, mare_basin(n, vec3(-0.22, 0.40, 0.89), 0.33, warp * 0.85)); // Mare Imbrium
	maria = max(maria, mare_basin(n, vec3(0.20, 0.35, 0.91), 0.25, warp * 0.70));  // Mare Serenitatis
	maria = max(maria, mare_basin(n, vec3(0.36, 0.06, 0.93), 0.28, warp * 0.75));  // Mare Tranquillitatis
	maria = max(maria, mare_basin(n, vec3(0.54, -0.18, 0.82), 0.22, warp * 0.65)); // Mare Fecunditatis
	maria = max(maria, mare_basin(n, vec3(0.69, 0.26, 0.68), 0.17, warp * 0.40));  // Mare Crisium
	maria = max(maria, mare_basin(n, vec3(-0.19, -0.32, 0.93), 0.24, warp * 0.70));// Mare Nubium
	maria = max(maria, mare_basin(n, vec3(-0.48, -0.36, 0.80), 0.17, warp * 0.55));// Mare Humorum
	maria = smoothstep(0.14, 0.84, maria * (0.78 + detail * 0.42));

	// Hand-placed iconic lunar craters (Tycho, Copernicus, Kepler, Plato, Clavius, etc.).
	vec4 c_sum = vec4(0.0);
	c_sum += crater(n, vec3(-0.14, -0.58, 0.80), 0.125, light_dir, 0.52, 0.0); // Tycho (prominent ray star)
	c_sum += crater(n, vec3(-0.30, 0.14, 0.94), 0.115, light_dir, 0.36, 0.0);  // Copernicus
	c_sum += crater(n, vec3(-0.52, 0.10, 0.85), 0.075, light_dir, 0.20, 0.0);  // Kepler
	c_sum += crater(n, vec3(-0.12, 0.66, 0.74), 0.105, light_dir, 0.0, 0.90);  // Plato (dark basalt floor)
	c_sum += crater(n, vec3(-0.08, -0.74, 0.67), 0.145, light_dir, 0.0, 0.15); // Clavius
	c_sum += crater(n, vec3(0.10, -0.26, 0.96), 0.100, light_dir, 0.0, 0.20);  // Ptolemaeus
	c_sum += crater(n, vec3(0.46, -0.44, 0.77), 0.095, light_dir, 0.14, 0.0);  // Petavius
	c_sum += crater(n, vec3(0.28, 0.56, 0.78), 0.088, light_dir, 0.0, 0.10);   // Aristoteles
	c_sum += crater(n, vec3(0.02, 0.08, 0.99), 0.072, light_dir, 0.0, 0.0);    // Central highlands
	c_sum += crater(n, vec3(-0.56, -0.30, 0.77), 0.086, light_dir, 0.0, 0.15); // Gassendi
	c_sum += crater(n, vec3(0.58, 0.02, 0.81), 0.078, light_dir, 0.12, 0.0);   // Langrenus
	c_sum += crater(n, vec3(-0.62, 0.34, 0.71), 0.068, light_dir, 0.26, 0.0);  // Aristarchus (very bright)
	c_sum += crater(n, vec3(-0.74, -0.08, 0.67), 0.095, light_dir, 0.0, 0.95); // Grimaldi (dark floor)

	// Procedural medium & micro cratering (denser on highlands, smoother in basalt maria).
	vec2 med_c = crater_field(n, 6.2, light_dir, 0.56);
	vec2 fine_c = crater_field(n + vec3(1.7, -2.3, 0.9), 13.5, light_dir, 0.48);
	float highland_mask = mix(1.0, 0.38, maria);
	float proc_bowl = clamp(med_c.x * 0.75 + fine_c.x * 0.45, 0.0, 1.0) * highland_mask;
	float proc_relief = (med_c.y * 0.72 + fine_c.y * 0.46) * highland_mask;

	// Calibrated linear-space lunar albedo: deep cool-slate maria vs bright ivory-silver highlands.
	float rock = detail * 0.65 + micro * 0.35;
	vec3 highland = mix(vec3(0.46, 0.46, 0.42), vec3(0.84, 0.82, 0.75), rock);
	vec3 basalt = mix(vec3(0.075, 0.092, 0.135), vec3(0.165, 0.190, 0.245), rock);
	vec3 surface = mix(highland, basalt, maria);
	// Flooded dark crater floors (Plato, Grimaldi).
	surface = mix(surface, basalt * 0.82, clamp(c_sum.w, 0.0, 1.0));
	// Concave crater bowl subtle shading (keep floors natural so directional rim/wall shadows read 3D).
	float all_bowl = clamp(c_sum.x * 0.85 + proc_bowl * 0.55, 0.0, 1.0);
	surface = mix(surface, surface * 0.82, all_bowl * 0.34);
	// Bright ejecta blankets & Tycho / Copernicus ray systems.
	surface = mix(surface, vec3(0.96, 0.96, 0.91), clamp(c_sum.z * 0.78, 0.0, 0.70));

	// Spherical phase illumination & raking-light relief boost along the terminator.
	float ndl = dot(n, light_dir);
	float phase = smoothstep(-0.05, 0.22, ndl);
	float term_boost = 1.0 + 1.15 * (1.0 - smoothstep(0.0, 0.68, max(ndl, 0.0)));
	float total_relief = (c_sum.y * 0.82 + proc_relief * 0.58) * term_boost;
	surface *= clamp(1.0 + total_relief, 0.36, 1.62);

	float limb = pow(clamp(n.z, 0.0, 1.0), 0.18);
	vec3 lit_moon = surface * (0.82 + 0.26 * clamp(ndl, 0.0, 1.0)) * (0.86 + 0.14 * limb);

	// In daytime, atmospheric scattering adds sky light in front of the moon so dark maria
	// tint gently toward the blue sky while bright highlands stay pale ivory-white.
	vec3 day_moon = mix(lit_moon, max(lit_moon, sky_tint * 0.95), daylight_blend * 0.42);
	vec3 earthshine = mix(vec3(0.012, 0.018, 0.034), surface * vec3(0.045, 0.062, 0.098), 0.65);

	// Subtle crisp silver rim on the sunlit edge.
	float rim_glow = pow(1.0 - clamp(n.z, 0.0, 1.0), 3.2) * phase * 0.20;
	vec3 final_col = mix(earthshine, day_moon, phase) + vec3(0.86, 0.91, 1.0) * rim_glow;

	// At night the full sphere (with subtle earthshine) sits cleanly over stars;
	// in daytime/twilight the unlit limb dissolves naturally into the sky.
	float phase_alpha = mix(1.0, smoothstep(0.0, 0.30, phase), daylight_blend);
	ALBEDO = final_col;
	ALPHA = clamp(opacity * phase_alpha, 0.0, 1.0);
	if (ALPHA < 0.005) {
		discard;
	}
}
