shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform;

#include "res://shaders/trough_common.gdshaderinc"

uniform sampler2D depth_texture : hint_depth_texture, repeat_disable, filter_nearest;

varying vec3 wpos;
varying vec3 cam;
varying float v_age;
varying float v_seed;
varying float v_size;

void vertex() {
	float size = COLOR.g * 128.0;
	float seed = fract(sin(dot(floor(VERTEX.xz), vec2(12.9898, 78.233))) * 43758.5453) + COLOR.r * 7.0;
	float age = fract(TIME * 0.07 + COLOR.r + seed);
	float ang = seed * 6.2831;
	vec3 c = VERTEX + vec3(cos(ang), 0.0, sin(ang)) * size * (0.15 + 0.5 * age);
	c.y += size * (0.15 + 0.75 * age);
	float s = size * (0.5 + 0.7 * age);
	vec2 k = UV * 2.0 - 1.0;
	wpos = c + (INV_VIEW_MATRIX[0].xyz * k.x * 1.2 + INV_VIEW_MATRIX[1].xyz * k.y) * s;
	cam = INV_VIEW_MATRIX[3].xyz;
	v_age = age;
	v_seed = seed;
	v_size = s;
	VERTEX = (VIEW_MATRIX * vec4(wpos, 1.0)).xyz;
}

void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float n = texture(noise_tex, UV * 0.5 + vec2(v_seed, -v_age * 0.3)).r;
	float n2 = texture(noise_tex, UV * 1.1 + vec2(v_seed * 3.0, v_age * 0.2)).g;
	float r = length(p) + (n - 0.5) * 0.7;
	float puff = (1.0 - smoothstep(0.1, 0.95, r)) * (0.6 + 0.8 * n2);
	puff *= 1.0 - smoothstep(0.8, 1.0, length(p));
	float life = smoothstep(0.0, 0.2, v_age) * (1.0 - smoothstep(0.5, 1.0, v_age));

	float raw = texture(depth_texture, SCREEN_UV).x;
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, raw * 2.0 - 1.0);
#else
	vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, raw);
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
	float soft = clamp((VERTEX.z - sv.z / sv.w) / (v_size * 0.5), 0.0, 1.0);
	float dist = length(VERTEX);
	float near = smoothstep(v_size * 0.3, v_size * 1.5 + 5.0, dist);

	ALBEDO = vec3(0.9, 0.94, 0.97) * (ambient_light * 1.3 + sun_light * 0.55);
	ALPHA = clamp(puff * life * soft * near * mix(0.12, 0.3, smoothstep(100.0, 500.0, dist)), 0.0, 1.0);
	FOG = air(wpos, cam);
}
