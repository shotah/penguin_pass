shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled;

uniform float opacity = 0.0;
uniform vec3 sun_tint : source_color = vec3(1.0, 0.96, 0.88);

vec3 spectral(float t) {
	// Smooth overlapping spectral bands: violet (0) -> blue -> cyan -> green -> yellow -> orange -> red (1).
	vec3 c = vec3(0.0);
	c += vec3(0.46, 0.22, 0.82) * exp(-pow((t - 0.08) / 0.12, 2.0));
	c += vec3(0.18, 0.44, 0.96) * exp(-pow((t - 0.24) / 0.13, 2.0));
	c += vec3(0.12, 0.78, 0.86) * exp(-pow((t - 0.39) / 0.12, 2.0));
	c += vec3(0.28, 0.86, 0.36) * exp(-pow((t - 0.54) / 0.13, 2.0));
	c += vec3(0.98, 0.88, 0.20) * exp(-pow((t - 0.70) / 0.13, 2.0));
	c += vec3(0.98, 0.50, 0.14) * exp(-pow((t - 0.83) / 0.12, 2.0));
	c += vec3(0.92, 0.18, 0.20) * exp(-pow((t - 0.94) / 0.12, 2.0));
	return clamp(c, 0.0, 1.0);
}

void fragment() {
	float u = UV.x;
	// Primary bow occupies inner band (0.06..0.48), violet inside -> red outside.
	float p_t = (u - 0.06) / 0.42;
	float p_in = step(0.0, p_t) * step(p_t, 1.0);
	float p_env = pow(sin(clamp(p_t, 0.0, 1.0) * 3.14159265), 1.25) * p_in;
	vec3 p_col = spectral(clamp(p_t, 0.0, 1.0));

	// Subtle reversed secondary bow on outer band (0.72..0.96), red inside -> violet outside.
	float s_t = 1.0 - (u - 0.72) / 0.24;
	float s_in = step(0.0, s_t) * step(s_t, 1.0);
	float s_env = pow(sin(clamp(s_t, 0.0, 1.0) * 3.14159265), 1.4) * s_in * 0.22;
	vec3 s_col = spectral(clamp(s_t, 0.0, 1.0));

	float arc_fade = smoothstep(0.02, 0.18, UV.y) * smoothstep(0.98, 0.82, UV.y);
	float band = p_env + s_env;
	if (band < 0.002) {
		discard;
	}
	vec3 col = (p_col * p_env + s_col * s_env) / max(band, 0.0001);
	// Softly blend with warm sun tint for travel-poster atmospheric cohesion.
	col = mix(col, col * mix(vec3(1.0), sun_tint, 0.45), 0.70);
	ALBEDO = col;
	ALPHA = clamp(band * arc_fade * opacity * 0.58, 0.0, 0.68);
	if (ALPHA < 0.003) {
		discard;
	}
}
