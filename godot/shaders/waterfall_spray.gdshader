shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform;

uniform sampler2D depth_texture : hint_depth_texture, repeat_disable, filter_nearest;
uniform vec3 lit_color : source_color = vec3(0.94, 0.98, 0.99);
uniform vec3 shadow_color : source_color = vec3(0.71, 0.84, 0.86);
uniform float opacity = 0.44;
uniform int mode = 0;
uniform float near_fade = 2.0;
uniform float far_fade = 220.0;
uniform float soft_depth_m = 0.85;

varying float v_dist;
varying float v_view_z;
varying float v_age;
varying float v_seed;
varying float v_local_up;

float reconstruct_scene_view_z(vec2 suv, mat4 inv_proj) {
	float raw_depth = texture(depth_texture, suv).x;
	#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	if (raw_depth < 0.99999) {
		vec3 ndc = vec3(suv * 2.0 - 1.0, raw_depth * 2.0 - 1.0);
		vec4 scene_view = inv_proj * vec4(ndc, 1.0);
		return -(scene_view.z / scene_view.w);
	}
	#else
	if (raw_depth > 1.0e-5) {
		vec3 ndc = vec3(suv * 2.0 - 1.0, raw_depth);
		vec4 scene_view = inv_proj * vec4(ndc, 1.0);
		return -(scene_view.z / scene_view.w);
	}
	#endif
	return 10000.0;
}

void vertex() {
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 center = MODEL_MATRIX[3].xyz;

	float age = clamp(INSTANCE_CUSTOM.y, 0.0, 1.0);
	float seed = INSTANCE_CUSTOM.x + float(INSTANCE_ID) * 1.6180339;
	float life_scale = (mode == 0)
		? mix(0.55, 1.48, sqrt(age))
		: mix(0.95, 0.42, age);

	float local_up = clamp(VERTEX.y + 0.5, 0.0, 1.0);
	vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
	vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
	vec3 world_pos = center
		+ cam_right * (VERTEX.x * sx * life_scale)
		+ cam_up * (VERTEX.y * sy * life_scale);

	vec4 view_pos = VIEW_MATRIX * vec4(world_pos, 1.0);
	VERTEX = view_pos.xyz;
	v_dist = length(view_pos.xyz);
	v_view_z = -view_pos.z;
	v_age = age;
	v_seed = seed;
	v_local_up = local_up;
}

void fragment() {
	float dist_fade = smoothstep(near_fade, near_fade + 1.8, v_dist)
		* (1.0 - smoothstep(far_fade * 0.65, far_fade, v_dist));

	float scene_z = reconstruct_scene_view_z(SCREEN_UV, INV_PROJECTION_MATRIX);
	float soft_depth = smoothstep(0.0, max(soft_depth_m, 0.05), scene_z - v_view_z);

	vec2 p = (UV - vec2(0.5)) * 2.0;
	float shape;
	float life_alpha;
	float shade;

	if (mode == 0) {
		float ang = v_seed * 0.72 + v_age * 0.55;
		float ca = cos(ang);
		float sa = sin(ang);
		vec2 rp = vec2(ca * p.x - sa * p.y, sa * p.x + ca * p.y);
		float theta = atan(rp.y, rp.x);
		float lobe = 0.14 * sin(theta * 3.0 + v_seed * 2.1)
			+ 0.08 * cos(theta * 5.0 - v_seed * 1.3);
		float r = length(rp) + lobe;
		float puff = smoothstep(0.96, 0.20, r);
		shape = puff * puff * (3.0 - 2.0 * puff);
		life_alpha = smoothstep(0.0, 0.16, v_age) * (1.0 - smoothstep(0.42, 1.0, v_age));
		shade = clamp(0.28 + v_local_up * 0.62 + (0.5 - r) * 0.22, 0.0, 1.0);
	} else {
		float r = length(vec2(p.x * 1.12, p.y * 0.94));
		shape = smoothstep(0.92, 0.16, r);
		life_alpha = smoothstep(0.0, 0.08, v_age) * (1.0 - smoothstep(0.50, 1.0, v_age));
		shade = clamp(0.55 + v_local_up * 0.35 + (1.0 - r) * 0.25, 0.0, 1.0);
	}

	ALBEDO = mix(shadow_color, lit_color, shade);
	ALPHA = clamp(opacity * shape * life_alpha * soft_depth * dist_fade, 0.0, 1.0);
	if (ALPHA < 0.004) {
		discard;
	}
}
