shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled;

uniform vec3 sun_dir = vec3(0.45, 0.56, 0.69);
uniform vec3 lit_color : source_color = vec3(0.95, 0.97, 0.99);
uniform vec3 shadow_color : source_color = vec3(0.71, 0.80, 0.86);
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform vec3 sun_tint : source_color = vec3(1.0, 0.96, 0.88);
uniform float coverage = 0.20;
uniform float density_scale = 0.45;
uniform float opacity = 0.90;
uniform float sun_scatter_strength = 0.45;
uniform vec2 wind_offset = vec2(0.0, 0.0);
uniform float morph_time = 0.0;
uniform float cloud_seed = 1.0;

varying vec3 v_world_pos;
varying vec3 v_cam_pos;

float hash31(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.yzx + 33.33);
	return fract((p.x + p.y) * p.z);
}

float interleaved_gradient_noise(vec2 pos) {
	return fract(52.9829189 * fract(0.06711056 * pos.x + 0.00583715 * pos.y));
}

float noise3(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	vec3 u = f * f * (3.0 - 2.0 * f);
	float n000 = hash31(i + vec3(0.0, 0.0, 0.0));
	float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
	float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
	float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
	float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
	float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
	float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
	float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
	return mix(
		mix(mix(n000, n100, u.x), mix(n010, n110, u.x), u.y),
		mix(mix(n001, n101, u.x), mix(n011, n111, u.x), u.y),
		u.z);
}

float fbm2(vec3 p) {
	float v = 0.5 * noise3(p) + 0.25 * noise3(p * 2.03);
	return v / 0.75;
}

float fbm3(vec3 p) {
	float v = 0.0;
	float a = 0.5;
	for (int i = 0; i < 3; i++) {
		v += a * noise3(p);
		p *= 2.03;
		a *= 0.5;
	}
	return v / 0.875;
}

float cloud_density(vec3 p, float h) {
	vec3 q = vec3(p.x + wind_offset.x, h * 900.0, p.z + wind_offset.y) * 0.00056
		+ vec3(cloud_seed * 17.3, morph_time * 0.008, cloud_seed * 29.7);
	float macro = fbm3(q);
	float billow = fbm2(q * 2.85 + vec3(
		morph_time * 0.015, -h * 0.65, morph_time * 0.011));
	float bottom = smoothstep(0.0, 0.14, h);
	float top = 1.0 - smoothstep(mix(0.32, 0.64, density_scale), 1.0, h);
	float height_taper = mix(1.0, 0.76, smoothstep(0.25, 0.95, h));
	float shape = macro * height_taper - (1.0 - billow) * mix(0.24, 0.13, coverage);
	float threshold = mix(0.55, 0.17, coverage);
	float edge = mix(0.11, 0.075, coverage);
	return smoothstep(threshold, threshold + edge, shape) * bottom * top;
}

float cloud_light_density(vec3 p, float h) {
	vec3 q = vec3(p.x + wind_offset.x, h * 900.0, p.z + wind_offset.y) * 0.00056
		+ vec3(cloud_seed * 17.3, morph_time * 0.008, cloud_seed * 29.7);
	float macro = fbm2(q);
	float bottom = smoothstep(0.0, 0.14, h);
	float top = 1.0 - smoothstep(mix(0.32, 0.64, density_scale), 1.0, h);
	float height_taper = mix(1.0, 0.76, smoothstep(0.25, 0.95, h));
	float shape = macro * height_taper - 0.5 * mix(0.24, 0.13, coverage);
	float threshold = mix(0.55, 0.17, coverage);
	float edge = mix(0.11, 0.075, coverage);
	return smoothstep(threshold, threshold + edge, shape) * bottom * top;
}

float hg_phase(float cos_theta, float g) {
	float g2 = g * g;
	return (1.0 - g2) / (4.0 * 3.14159265 * pow(1.0 + g2 - 2.0 * g * cos_theta, 1.5));
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_cam_pos = INV_VIEW_MATRIX[3].xyz;
}

void fragment() {
	vec3 rd = normalize(v_world_pos - v_cam_pos);
	if (rd.y <= 0.015 || coverage <= 0.01 || opacity <= 0.01) {
		discard;
	}

	const float R_E = 60000.0;
	const float H_MIN = 950.0;
	const float H_MAX = 2150.0;
	float b = R_E * rd.y;
	float t_min = -b + sqrt(b * b + H_MIN * (2.0 * R_E + H_MIN));
	float t_max = -b + sqrt(b * b + H_MAX * (2.0 * R_E + H_MAX));
	if (t_max <= t_min) {
		discard;
	}

	float jitter = interleaved_gradient_noise(FRAGCOORD.xy);
	float dt = (t_max - t_min) / 10.0;
	float t = t_min + jitter * dt;

	vec3 accum_col = vec3(0.0);
	float transmittance = 1.0;
	vec3 sun_d = normalize(sun_dir);
	vec3 base_shadow = max(shadow_color, horizon_color * 0.68);

	for (int i = 0; i < 10; i++) {
		vec3 p = rd * t;
		float h = clamp((length(p + vec3(0.0, R_E, 0.0)) - R_E - H_MIN) / (H_MAX - H_MIN), 0.0, 1.0);
		float d = cloud_density(p, h);
		if (d > 0.004) {
			vec3 p_l1 = p + sun_d * 180.0;
			float h_l1 = clamp(h + sun_d.y * 0.15, 0.0, 1.0);
			float d_l1 = cloud_light_density(p_l1, h_l1);
			vec3 p_l2 = p + sun_d * 560.0;
			float h_l2 = clamp(h + sun_d.y * 0.46, 0.0, 1.0);
			float d_l2 = cloud_light_density(p_l2, h_l2);
			float shadow_od = (d_l1 * 0.72 + d_l2 * 1.15)
				* (1.35 + density_scale * 1.55);
			float beer = exp(-shadow_od * 1.75);
			float powder = 1.0 - 0.65 * exp(-d * 3.2);
			float direct = mix(beer, beer * powder * 1.45, 0.5);
			float top_amb = mix(0.18, 0.92, pow(h, 0.72));
			float cos_th = dot(rd, sun_d);
			float hg = hg_phase(cos_th, 0.62) * 0.65 + hg_phase(cos_th, -0.20) * 0.35;
			float silver = pow(max(cos_th, 0.0), 5.0) * exp(-shadow_od * 0.85) * sun_scatter_strength;
			float shade = clamp(mix(top_amb * 0.62, 1.0, direct * (0.62 + 0.38 * hg)), 0.0, 1.0);
			vec3 col = mix(base_shadow, lit_color, smoothstep(0.06, 0.90, shade));
			col += sun_tint * silver * (0.50 + 0.50 * direct);
			float low_sun = (1.0 - smoothstep(0.02, 0.32, sun_d.y))
				* smoothstep(-0.08, 0.04, sun_d.y);
			col += sun_tint * low_sun * (1.0 - h) * 0.24 * sun_scatter_strength;
			float sigma = d * (0.0046 + 0.0068 * density_scale);
			float step_a = 1.0 - exp(-sigma * dt);
			accum_col += transmittance * col * step_a;
			transmittance *= (1.0 - step_a);
			if (transmittance < 0.02) {
				break;
			}
		}
		t += dt;
	}

	float total_a = 1.0 - transmittance;
	float alpha = clamp(total_a * opacity, 0.0, 1.0);
	if (alpha < 0.004) {
		discard;
	}
	vec3 final_col = accum_col / max(total_a, 0.0001);
	float horiz_fade = smoothstep(0.015, 0.16, rd.y);
	final_col = mix(horizon_color, final_col, 0.22 + 0.78 * horiz_fade);
	alpha *= smoothstep(0.015, 0.08, rd.y);
	ALBEDO = final_col;
	ALPHA = alpha;
}
