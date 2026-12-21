shader_type spatial;
render_mode diffuse_burley, specular_disabled, cull_disabled;

uniform vec3 center_color : source_color = vec3(0.192, 0.463, 0.533);
uniform vec3 bank_color : source_color = vec3(0.282, 0.557, 0.588);

void fragment() {
	float bank_t = abs(UV.x - 0.5) * 2.0;
	vec3 base = mix(center_color, bank_color, smoothstep(0.32, 1.0, bank_t));
	float flow = UV.y * 0.07 - TIME * 0.42;
	float streak = smoothstep(0.58, 0.94, sin(flow * 6.2831853) * 0.5 + 0.5);
	base = mix(base, center_color * 1.06, streak * 0.14);
	float foam = smoothstep(0.8, 1.0, bank_t)
		* (0.32 + 0.18 * sin(UV.y * 0.38 - TIME * 1.35));
	base = mix(base, vec3(0.91, 0.96, 0.98), foam * 0.5);
	float fresnel = pow(1.0 - max(dot(NORMAL, VIEW), 0.0), 2.8);
	base = mix(base, vec3(0.58, 0.74, 0.8), fresnel * 0.16);
	ALBEDO = base;
	ROUGHNESS = 0.9;
}
