shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled;

uniform vec3 lit_color : source_color = vec3(0.95, 0.97, 0.99);
uniform vec3 shadow_color : source_color = vec3(0.71, 0.80, 0.86);
uniform float opacity = 0.24;

void fragment() {
	float shade = clamp(COLOR.r, 0.0, 1.0);
	ALBEDO = mix(shadow_color, lit_color, shade);
	float soft = smoothstep(0.22, 0.88, shade);
	ALPHA = clamp(opacity * soft * soft, 0.0, 1.0);
}
