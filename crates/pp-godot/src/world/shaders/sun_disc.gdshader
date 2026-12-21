shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform vec3 sun_color : source_color = vec3(1.0, 0.96, 0.88);
uniform float horizon_warmth = 0.0;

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
	float disc = 1.0 - smoothstep(0.36, 0.46, r);
	float limb = pow(clamp(1.0 - (r / 0.44) * (r / 0.44), 0.0, 1.0), 0.25);
	float aureole = exp(-r * r * 7.5) * 0.65;
	vec3 core = mix(sun_color, vec3(1.0, 0.99, 0.95), 0.55 - 0.35 * horizon_warmth);
	float lum = 1.32 * (0.85 + 0.15 * limb);
	ALBEDO = core * lum;
	ALPHA = clamp(max(disc, aureole) * opacity, 0.0, 1.0);
}
