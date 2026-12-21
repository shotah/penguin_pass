shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform float star_time = 0.0;

varying float v_horizon;
varying vec4 v_color;

void vertex() {
	vec3 center = MODEL_MATRIX[3].xyz;
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 cam_pos = INV_VIEW_MATRIX[3].xyz;
	vec3 ray_dir = normalize(center - cam_pos);
	v_horizon = smoothstep(0.01, 0.16, ray_dir.y);
	v_color = COLOR;
	vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
	vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
	vec3 world_pos = center + cam_right * (VERTEX.x * sx) + cam_up * (VERTEX.y * sy);
	VERTEX = (VIEW_MATRIX * vec4(world_pos, 1.0)).xyz;
}

void fragment() {
	float r = length(UV - vec2(0.5)) * 2.0;
	if (r >= 1.0 || v_horizon <= 0.001) {
		discard;
	}
	float core = exp(-r * r * 7.5) + 0.38 * exp(-r * r * 2.2);
	float twinkle = 0.78 + 0.22 * sin(star_time * (1.5 + v_color.a * 2.5) + v_color.a * 47.0);
	float glow = core * twinkle * v_horizon * opacity;
	ALBEDO = v_color.rgb * glow * 1.35;
	ALPHA = clamp(glow, 0.0, 1.0);
}
