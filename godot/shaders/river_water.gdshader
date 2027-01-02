shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx, blend_mix, depth_draw_opaque, cull_disabled;

uniform sampler2D depth_texture : hint_depth_texture, repeat_disable, filter_nearest;
uniform sampler2D screen_texture : hint_screen_texture, repeat_disable, filter_linear;
uniform vec3 center_color : source_color = vec3(0.192, 0.463, 0.533);
uniform vec3 bank_color : source_color = vec3(0.282, 0.557, 0.588);
uniform vec3 foam_color : source_color = vec3(0.90, 0.96, 0.99);
// Automatically driven by Atmosphere::update_terrain_haze when under Terrain/Rivers.
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform vec3 haze_color : source_color = vec3(0.48, 0.60, 0.69);

varying vec3 world_pos;
varying float view_dist;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float reconstruct_water_depth(vec2 suv, float surface_y, mat4 inv_proj, mat4 inv_view) {
	float raw_depth = texture(depth_texture, suv).x;
	#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	if (raw_depth < 0.99999) {
		vec3 ndc = vec3(suv * 2.0 - 1.0, raw_depth * 2.0 - 1.0);
		vec4 view_pos = inv_proj * vec4(ndc, 1.0);
		view_pos.xyz /= view_pos.w;
		vec4 bed_world = inv_view * vec4(view_pos.xyz, 1.0);
		return surface_y - bed_world.y;
	}
	#else
	if (raw_depth > 1.0e-5) {
		vec3 ndc = vec3(suv * 2.0 - 1.0, raw_depth);
		vec4 view_pos = inv_proj * vec4(ndc, 1.0);
		view_pos.xyz /= view_pos.w;
		vec4 bed_world = inv_view * vec4(view_pos.xyz, 1.0);
		return surface_y - bed_world.y;
	}
	#endif
	return 20.0;
}

float ripple_height(vec2 xz, float t, float med_w, float micro_w) {
	// Broad gentle swells that read cleanly at 800p without tile repetition.
	vec2 p0 = vec2(xz.x * 0.24 + xz.y * 0.14, -xz.x * 0.14 + xz.y * 0.24);
	float h = vnoise(p0 + vec2(t * 0.24, -t * 0.32)) * 0.56;

	// Intersecting medium wavelets for lively moving water facets.
	if (med_w > 0.01) {
		vec2 p1 = vec2(xz.x * 0.52 - xz.y * 0.36, xz.x * 0.36 + xz.y * 0.52);
		h += vnoise(p1 + vec2(-t * 0.44, t * 0.36) + vec2(13.7, 7.3)) * 0.30 * med_w;
	}

	// Fine close-range chop faded out before 100 m so distant lakes never boil.
	if (micro_w > 0.01) {
		vec2 p2 = vec2(xz.x * 1.18 + xz.y * 0.72, -xz.x * 0.72 + xz.y * 1.18);
		h += vnoise(p2 + vec2(t * 0.62, -t * 0.58) + vec2(29.1, 41.9)) * 0.14 * micro_w;
	}
	return h;
}

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	view_dist = length((MODELVIEW_MATRIX * vec4(VERTEX, 1.0)).xyz);
}

void fragment() {
	float dist = length(VERTEX);
	float near_fade = 1.0 - smoothstep(130.0, 420.0, dist);
	float med_ripple_w = 1.0 - smoothstep(75.0, 230.0, dist);
	float micro_ripple_w = 1.0 - smoothstep(24.0, 92.0, dist);
	float refract_fade = 1.0 - smoothstep(55.0, 155.0, dist);

	// Reconstruct opaque riverbed world Y from DEPTH inside mid-range so shallow bands,
	// calm refraction, and shoreline foam hug the carved earth cut; skip matrix depth
	// reconstruction on far open water where depth is sub-pixel.
	float water_depth = 8.0;
	if (dist < 900.0) {
		float raw_water_depth = reconstruct_water_depth(
			SCREEN_UV, world_pos.y, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX
		);
		water_depth = clamp(raw_water_depth, 0.0, 20.0);
	}

	// Procedural animated ripple normal in tangent space (T = +X, B = -Z, N = +Y).
	float dhdx = 0.0;
	float dhdz = 0.0;
	vec3 tangent_n = vec3(0.0, 0.0, 1.0);
	if (near_fade > 0.005) {
		float eps = 0.16;
		float h0 = ripple_height(world_pos.xz, TIME, med_ripple_w, micro_ripple_w);
		float hx = ripple_height(world_pos.xz + vec2(eps, 0.0), TIME, med_ripple_w, micro_ripple_w);
		float hz = ripple_height(world_pos.xz + vec2(0.0, eps), TIME, med_ripple_w, micro_ripple_w);
		float slope_scale = mix(0.0, 0.84, near_fade * 0.30 + med_ripple_w * 0.70);
		dhdx = (hx - h0) / eps * slope_scale;
		dhdz = (hz - h0) / eps * slope_scale;
		tangent_n = normalize(vec3(-dhdx, dhdz, 1.0));
	}
	NORMAL_MAP = tangent_n * 0.5 + 0.5;
	NORMAL_MAP_DEPTH = mix(0.0, 0.96, near_fade);

	// Depth-rich water absorption: luminous shallows deepening into rich channel water.
	float shallow_t = exp(-water_depth * 1.25);
	float deep_t = smoothstep(1.25, 3.40, water_depth);
	vec3 body_col = mix(center_color, bank_color, shallow_t);
	body_col = mix(body_col, center_color * 0.66, deep_t * 0.72);

	// Subtle downstream current streaks along UV.y, faded afar so 800p stays calm.
	if (near_fade > 0.005) {
		float flow_warp = vnoise(world_pos.xz * 0.18 + vec2(0.0, -TIME * 0.25)) * 1.8;
		float flow_phase = UV.y * 0.085 - TIME * 0.46;
		float streak_wave = sin((flow_phase + flow_warp * 0.22) * 6.2831853) * 0.5 + 0.5;
		float streak_mask = vnoise(vec2(world_pos.x * 0.22 + world_pos.z * 0.16, UV.y * 0.04 - TIME * 0.22));
		float streak = smoothstep(0.56, 0.94, streak_wave) * smoothstep(0.30, 0.80, streak_mask);
		vec3 current_tint = mix(center_color, bank_color, 0.55) * 1.12;
		body_col = mix(body_col, current_tint, streak * 0.11 * near_fade);
	}

	// Calm SCREEN_TEXTURE underwater refraction in the shallows, depth-gated so
	// piers and banks above the water surface never ghost into the water.
	float transmittance = 0.0;
	vec3 transmitted_bed = vec3(0.0);
	if (refract_fade > 0.005 && water_depth < 3.5) {
		vec2 refract_offset = vec2(-dhdx, dhdz) * 0.009 * refract_fade * smoothstep(0.02, 0.40, water_depth);
		vec2 refract_uv = clamp(SCREEN_UV + refract_offset, vec2(0.002), vec2(0.998));
		float refract_depth = reconstruct_water_depth(
			refract_uv, world_pos.y, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX
		);
		vec2 sample_uv = refract_depth > 0.02 ? refract_uv : SCREEN_UV;
		float effective_depth = refract_depth > 0.02 ? clamp(refract_depth, 0.0, 20.0) : water_depth;
		vec3 bed_col = texture(screen_texture, sample_uv).rgb;

		// Damp darkened shoreline transition right where earth meets water, fading cleanly
		// into opaque deep water by ~1.5 m depth.
		float wet_darken = mix(0.56, 0.86, smoothstep(0.0, 0.26, effective_depth));
		transmittance = exp(-effective_depth * 1.65) * refract_fade * smoothstep(0.0, 0.02, effective_depth);
		vec3 shallow_filter = clamp(mix(vec3(0.82, 0.92, 0.94), bank_color * 1.55, 0.42), vec3(0.0), vec3(0.95));
		transmitted_bed = bed_col * wet_darken * shallow_filter * transmittance;
	}

	// Crisp organic shoreline foam hugging cut banks, rocks, and bridge piers
	// without washing out narrow mountain creeks.
	float foam_mask = 0.0;
	if (near_fade > 0.005 && water_depth < 0.45) {
		float foam_noise = vnoise(vec2(world_pos.x * 0.54 + world_pos.z * 0.38, UV.y * 0.20 - TIME * 0.55));
		float shore_pulse = 0.038 * sin(UV.y * 0.40 - TIME * 1.35 + foam_noise * 4.5);
		float primary_foam = (1.0 - smoothstep(0.015, 0.21 + shore_pulse, water_depth))
			* smoothstep(0.28, 0.74, foam_noise);
		float outer_ring = smoothstep(0.17, 0.25, water_depth)
			* (1.0 - smoothstep(0.25, 0.36 + shore_pulse, water_depth))
			* smoothstep(0.46, 0.84, foam_noise) * 0.24;
		foam_mask = clamp((primary_foam * 0.64 + outer_ring) * near_fade, 0.0, 0.76);
	}

	// Subtle grazing sky tint harmonized with Godot Mobile's ReflectionSource::SKY
	// so distant lakes keep rich dark-teal vs sky contrast without milky washout.
	vec3 perturbed_vnorm = normalize(
		NORMAL * tangent_n.z + TANGENT * (tangent_n.x * NORMAL_MAP_DEPTH) + BINORMAL * (tangent_n.y * NORMAL_MAP_DEPTH)
	);
	float fresnel = pow(1.0 - max(dot(perturbed_vnorm, VIEW), 0.0), 3.8);
	vec3 sky_reflect = mix(haze_color, horizon_color, 0.60);
	vec3 lit_water = mix(body_col, sky_reflect, fresnel * 0.14 * (1.0 - foam_mask * 0.75));
	lit_water = mix(lit_water, foam_color, foam_mask);

	// Keep transmitted bed light in EMISSION (already lit in opaque pass) so shallow
	// banks never double-darken, while body scattering stays in ALBEDO.
	float body_opacity = clamp(1.0 - transmittance * (1.0 - foam_mask), 0.14, 1.0);
	ALBEDO = lit_water;
	EMISSION = transmitted_bed * (1.0 - foam_mask) * (1.0 - fresnel * 0.50);
	ALBEDO *= mix(1.0, body_opacity, 0.72);

	// Art-direction water roughness band (0.12..0.30): glossy-wet near the rider,
	// calmer satin on distant lakes, matte-soft on aerated shoreline foam.
	float dist_rough = mix(0.13, 0.25, smoothstep(65.0, 320.0, dist));
	ROUGHNESS = clamp(mix(dist_rough, 0.30, foam_mask), 0.12, 0.30);
	METALLIC = 0.0;
	SPECULAR = 0.64;

	// Clean feather right at the 0..0.05 m shoreline contact.
	float edge_alpha = smoothstep(0.0, 0.05, water_depth);
	ALPHA = edge_alpha;
}

void light() {
	float ndotl = max(dot(NORMAL, LIGHT), 0.0);
	float ndotv = max(dot(NORMAL, VIEW), 0.001);
	DIFFUSE_LIGHT += ndotl * ATTENUATION * LIGHT_COLOR / PI;

	vec3 h = normalize(LIGHT + VIEW);
	float ndoth = max(dot(NORMAL, h), 0.0);
	float vdoth = max(dot(VIEW, h), 0.0);
	float cam_dist = view_dist;

	// Distance-faded wet sheen and crisp sunlit wave glints; distant lakes settle into
	// a smooth satin reflection with zero 800p sparkle-boil.
	float glint_fade = 1.0 - smoothstep(65.0, 235.0, cam_dist);
	float sheen_fade = 1.0 - smoothstep(180.0, 620.0, cam_dist);
	float foam_damp = 1.0 - smoothstep(0.25, 0.30, ROUGHNESS) * 0.78;

	float fresnel = 0.04 + 0.96 * pow(1.0 - vdoth, 5.0);

	// Broad GGX wet sheen driven by ROUGHNESS (0.12..0.30).
	float a = max(ROUGHNESS * ROUGHNESS, 0.016);
	float a2 = a * a;
	float denom = ndoth * ndoth * (a2 - 1.0) + 1.0;
	float d_ggx = a2 / (PI * denom * denom + 1.0e-5);
	float k = (ROUGHNESS + 1.0);
	k = (k * k) * 0.125;
	float g_v = ndotv / (ndotv * (1.0 - k) + k);
	float g_l = ndotl / (ndotl * (1.0 - k) + k);
	float ggx = (d_ggx * g_v * g_l * fresnel) / max(4.0 * ndotv * ndotl, 0.05);

	// Two-stage sunlit wave-crest glint (broad shimmer + crisp kiss), faded afar.
	float broad_glint = pow(ndoth, 58.0) * (0.35 + 0.65 * fresnel) * glint_fade;
	float crest_glint = pow(ndoth, 160.0) * (0.50 + 0.50 * fresnel) * glint_fade;

	float light_scale = LIGHT_IS_DIRECTIONAL ? 1.0 : SPECULAR_AMOUNT;
	vec3 raw_spec = (ggx * 0.62 * sheen_fade + broad_glint * 0.28 + crest_glint * 0.95)
		* ndotl * foam_damp * light_scale * ATTENUATION * LIGHT_COLOR;
	// Soft-knee shoulder keeps sunlit glints lively without excessive HDR bloom.
	vec3 soft_spec = (raw_spec * 1.40) / (vec3(1.0) + raw_spec * 0.95);
	SPECULAR_LIGHT += soft_spec;
}
