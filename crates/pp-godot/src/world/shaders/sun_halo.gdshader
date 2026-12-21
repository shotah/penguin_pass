shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform vec3 halo_color : source_color = vec3(1.0, 0.88, 0.68);

void vertex() {
	vec3 center = MODEL_MATRIX[3].xyz;
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
	vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
	vec3 world_pos = center + cam_right * (VERTEX.x * sx) + cam_up * (VERTEX.y * sy);
	VERTEX = (VIEW_MATRIX * vec4(world_pos, 1.0)).xyz;
}

void fragment() {
	float r = length(UV - vec2(0.5)) * 2.0;
	if (r >= 1.0) {
		discard;
	}
	float glow = exp(-r * r * 4.2) * 0.34
		+ exp(-r * r * 1.4) * 0.14 * (1.0 - smoothstep(0.65, 1.0, r));
	ALBEDO = halo_color * glow * opacity;
	ALPHA = clamp(glow * opacity, 0.0, 1.0);
}
