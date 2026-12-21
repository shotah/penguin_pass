shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform vec3 halo_color : source_color = vec3(0.56, 0.70, 0.92);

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
	// Ring-peaked glow around the moon edge so the halo frames the disk without washing out craters.
	float outer_ring = smoothstep(0.16, 0.40, r);
	float inner = exp(-r * r * 5.8) * 0.24 * outer_ring;
	float outer = exp(-r * r * 1.8) * 0.11 * (1.0 - smoothstep(0.68, 1.0, r));
	float glow = (inner + outer) * opacity;
	ALBEDO = halo_color * glow;
	ALPHA = clamp(glow, 0.0, 1.0);
}
