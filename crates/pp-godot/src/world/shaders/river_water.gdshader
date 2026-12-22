shader_type spatial;
render_mode diffuse_burley, specular_disabled, blend_mix, depth_draw_opaque, cull_disabled;

uniform sampler2D depth_texture : hint_depth_texture, repeat_disable, filter_nearest;
uniform vec3 center_color : source_color = vec3(0.192, 0.463, 0.533);
uniform vec3 bank_color : source_color = vec3(0.282, 0.557, 0.588);
uniform vec3 foam_color : source_color = vec3(0.90, 0.96, 0.99);

varying vec3 world_pos;

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	// Reconstruct opaque riverbed world Y from Mobile DEPTH so shallow bands and
	// shoreline foam hug the exact carved earth cut on both ribbons and valley lakes.
	float raw_depth = texture(depth_texture, SCREEN_UV).x;
	float water_depth = 20.0;
	#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	if (raw_depth < 0.99999) {
		vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, raw_depth * 2.0 - 1.0);
		vec4 view_pos = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
		view_pos.xyz /= view_pos.w;
		vec4 bed_world = INV_VIEW_MATRIX * vec4(view_pos.xyz, 1.0);
		water_depth = clamp(world_pos.y - bed_world.y, 0.0, 20.0);
	}
	#else
	if (raw_depth > 1.0e-5) {
		vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, raw_depth);
		vec4 view_pos = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
		view_pos.xyz /= view_pos.w;
		vec4 bed_world = INV_VIEW_MATRIX * vec4(view_pos.xyz, 1.0);
		water_depth = clamp(world_pos.y - bed_world.y, 0.0, 20.0);
	}
	#endif

	// Matte travel-poster water bands: rich blue channel deepening away from the cut bank.
	float shallow_t = 1.0 - smoothstep(0.08, 1.45, water_depth);
	vec3 base = mix(center_color, bank_color, shallow_t);

	// Subtle downstream graphic flow bands, faded afar so 800p stays calm.
	float dist = length(VERTEX);
	float near_fade = 1.0 - smoothstep(140.0, 440.0, dist);
	float flow_phase = UV.y * 0.072 - TIME * 0.40;
	float wave = sin(world_pos.x * 0.16 + world_pos.z * 0.16) * 0.25;
	float streak = smoothstep(0.56, 0.94, sin((flow_phase + wave) * 6.2831853) * 0.5 + 0.5);
	base = mix(base, mix(center_color, bank_color, 0.6) * 1.08, streak * 0.15 * near_fade);

	// Crisp graphic shoreline foam hugging the earth-water intersection and piers.
	float shore_ripple = 0.035 * sin(UV.y * 0.42 - TIME * 1.3 + world_pos.x * 0.22);
	float foam_band = 1.0 - smoothstep(0.02, 0.26 + shore_ripple, water_depth);
	float foam_break = 0.60 + 0.40 * sin(UV.y * 0.36 - TIME * 1.1 + world_pos.z * 0.26);
	base = mix(base, foam_color, foam_band * foam_break * 0.52 * near_fade);

	// Soft matte sky fresnel at grazing angles.
	float fresnel = pow(1.0 - max(dot(NORMAL, VIEW), 0.0), 2.8);
	base = mix(base, vec3(0.56, 0.76, 0.86), fresnel * 0.16);

	// Gentle edge feather right at the 0..0.07 m terrain intersection.
	float edge_alpha = smoothstep(0.0, 0.07, water_depth);
	ALBEDO = base;
	ALPHA = mix(0.75, 1.0, edge_alpha);
	ROUGHNESS = 0.92;
}
