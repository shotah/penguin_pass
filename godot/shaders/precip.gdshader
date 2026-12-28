shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform;

uniform vec4 tint : source_color = vec4(0.76, 0.84, 0.92, 0.36);
uniform int mode = 0;
uniform float slant = 0.10;
uniform float near_fade = 2.0;
uniform float far_fade = 22.0;

varying float v_dist;
varying float v_age;

void vertex() {
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 center = MODEL_MATRIX[3].xyz;
	float seed = float(INSTANCE_ID) * 1.6180339;
	vec3 world_pos;

	if (mode == 0) {
		vec3 cam_right = normalize(vec3(INV_VIEW_MATRIX[0].x, 0.0, INV_VIEW_MATRIX[0].z));
		if (length(cam_right) < 0.001) {
			cam_right = vec3(1.0, 0.0, 0.0);
		}
		vec3 up_dir = normalize(vec3(0.0, 1.0, 0.0) + cam_right * slant);
		vec3 to_cam = normalize(INV_VIEW_MATRIX[3].xyz - center);
		vec3 right_dir = normalize(cross(up_dir, to_cam));
		if (length(right_dir) < 0.001) {
			right_dir = normalize(cross(up_dir, vec3(0.0, 0.0, -1.0)));
		}
		world_pos = center + right_dir * (VERTEX.x * sx) + up_dir * (VERTEX.y * sy);
	} else {
		if (mode == 1) {
			center.x += sin(TIME * 1.35 + seed * 6.2831) * 0.42;
			center.z += cos(TIME * 1.05 + seed * 4.173) * 0.32;
		} else {
			center.y += sin(TIME * 1.6 + seed * 6.2831) * 0.22;
		}
		vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
		vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
		world_pos = center + cam_right * (VERTEX.x * sx) + cam_up * (VERTEX.y * sy);
	}

	VERTEX = (VIEW_MATRIX * vec4(world_pos, 1.0)).xyz;
	v_dist = length(VERTEX);
	v_age = clamp(INSTANCE_CUSTOM.y, 0.0, 1.0);
}

void fragment() {
	float dist_fade = smoothstep(near_fade, near_fade + 2.2, v_dist)
		* (1.0 - smoothstep(far_fade * 0.65, far_fade, v_dist));
	float shape;
	float life_fade;

	if (mode == 0) {
		float dx = (UV.x - 0.5) * 2.0;
		float horiz = exp(-dx * dx * 3.2);
		float vert = smoothstep(0.0, 0.55, UV.y) * smoothstep(1.0, 0.84, UV.y);
		shape = horiz * vert;
		life_fade = smoothstep(0.0, 0.06, v_age) * (1.0 - smoothstep(0.84, 1.0, v_age));
	} else if (mode == 1) {
		float r = length(UV - vec2(0.5)) * 2.0;
		shape = smoothstep(1.0, 0.18, r);
		life_fade = smoothstep(0.0, 0.07, v_age) * (1.0 - smoothstep(0.88, 1.0, v_age));
	} else {
		vec2 d = (UV - vec2(0.5)) * 2.0;
		float r = length(d);
		shape = smoothstep(1.0, 0.1, r) * 0.65;
		life_fade = smoothstep(0.0, 0.12, v_age) * (1.0 - smoothstep(0.82, 1.0, v_age));
	}

	ALBEDO = tint.rgb;
	ALPHA = clamp(tint.a * shape * dist_fade * life_fade, 0.0, 1.0);
	if (ALPHA < 0.004) {
		discard;
	}
}
