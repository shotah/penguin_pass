shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_always, cull_back, shadows_disabled;

#include "res://shaders/trough_common.gdshaderinc"

uniform sampler2D depth_texture : hint_depth_texture, repeat_disable, filter_nearest;
uniform vec3 deep_color : source_color = vec3(0.05, 0.20, 0.24);
uniform vec3 shallow_color : source_color = vec3(0.16, 0.45, 0.42);

varying vec3 wpos;
varying vec3 cam;
varying float v_shadow;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	cam = INV_VIEW_MATRIX[3].xyz;
	v_shadow = far_shadow(wpos + vec3(0.0, 4.0, 0.0));
}

float depth_below(vec2 uv, mat4 inv_proj, mat4 inv_view) {
	float raw = texture(depth_texture, uv).x;
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	if (raw > 0.99999) {
		return 100.0;
	}
	vec3 ndc = vec3(uv * 2.0 - 1.0, raw * 2.0 - 1.0);
#else
	if (raw < 1e-6) {
		return 100.0;
	}
	vec3 ndc = vec3(uv * 2.0 - 1.0, raw);
#endif
	vec4 v = inv_proj * vec4(ndc, 1.0);
	vec3 w = (inv_view * vec4(v.xyz / v.w, 1.0)).xyz;
	return wpos.y - w.y;
}

vec3 sky_at(vec3 d) {
	float up = clamp(d.y, 0.0, 1.0);
	vec3 c = mix(horizon_color, zenith_color, pow(up, 0.45)) * 1.15;
	vec2 uv = d.xz / (up + 0.12) * 0.12 + vec2(TIME * 0.002, 0.0);
	float cl = smoothstep(0.62 - cloud_cover * 0.3, 0.8, textureLod(noise_tex, uv, 1.0).r);
	vec3 cloud_c = horizon_color * 0.8 + sun_light * 0.35;
	return mix(c, cloud_c, cl * smoothstep(0.02, 0.2, up) * 0.7);
}

// Reflection of the surrounding walls, marched through the height map.
vec3 reflection(vec3 o, vec3 d, float view_dist) {
	float t = 12.0;
	float prev = 0.0;
	bool hit = false;
	for (int i = 0; i < 28; i++) {
		vec3 q = o + d * t;
		if (q.y - water_y > 1900.0) {
			break;
		}
		if (map_at(q.xz).r > q.y) {
			hit = true;
			break;
		}
		prev = t;
		t = t * 1.22 + 10.0;
	}
	if (!hit) {
		return sky_at(d);
	}
	for (int i = 0; i < 4; i++) {
		float mid = 0.5 * (prev + t);
		vec3 q = o + d * mid;
		if (map_at(q.xz).r > q.y) {
			t = mid;
		} else {
			prev = mid;
		}
	}
	vec3 q = o + d * t;
	vec4 m = map_at(q.xz);
	float e = map_rect.w;
	vec3 n = normalize(vec3(map_at(q.xz - vec2(e, 0.0)).r - map_at(q.xz + vec2(e, 0.0)).r, 2.0 * e,
		map_at(q.xz - vec2(0.0, e)).r - map_at(q.xz + vec2(0.0, e)).r));
	float steep = 1.0 - n.y;
	float grain = textureLod(noise_tex, vec2(q.x + q.z, q.y) / 700.0, 1.0).g;
	vec3 alb = mix(lin(vec3(0.30, 0.40, 0.14)), lin(vec3(0.13, 0.22, 0.10)), m.g);
	alb = mix(alb, lin(vec3(0.40, 0.40, 0.40)), smoothstep(0.32, 0.48, steep + (grain - 0.5) * 0.2));
	float snow = max(max(m.b, snow_cover * 0.8), smoothstep(snow_line - 50.0, snow_line + 100.0, q.y)) * (1.0 - smoothstep(0.3, 0.5, steep));
	alb = mix(alb, lin(vec3(0.92)), snow) * (0.75 + 0.5 * grain);
	vec3 c = alb * (ambient_light * (0.6 + 0.6 * m.a) + sun_light * max(dot(n, sun_dir), 0.0));
	float amount = 1.0 - exp(-t * haze_density());
	return mix(c, mix(haze_color, horizon_color, amount) * fog_energy, amount);
}

vec2 wave(vec2 p, float s, vec2 drift) {
	vec2 uv = p / s + drift * TIME;
	float e = 0.02;
	float a = texture(noise_tex, uv).r;
	float b = texture(noise_tex, uv + vec2(e, 0.0)).r;
	float c = texture(noise_tex, uv + vec2(0.0, e)).r;
	return vec2(b - a, c - a);
}

void fragment() {
	vec3 to_cam = cam - wpos;
	float dist = length(to_cam);
	vec3 v = to_cam / dist;

	// Calm slicks and ruffled patches.
	float gust = texture(noise_tex, wpos.xz / vec2(1400.0, 900.0) + vec2(TIME * 0.004, 0.0)).r;
	float rough = smoothstep(0.38, 0.65, gust);
	vec2 g = wave(wpos.xz, 90.0, vec2(0.006, 0.011)) * 1.0;
	g += wave(wpos.zx, 23.0, vec2(-0.02, 0.015)).yx * (1.0 - smoothstep(200.0, 900.0, dist)) * 0.9;
	g += wave(wpos.xz + 3.0, 6.0, vec2(0.05, -0.04)) * (1.0 - smoothstep(30.0, 150.0, dist)) * 0.8;
	float amp = mix(0.035, 0.22, rough) * mix(1.0, 0.5, smoothstep(100.0, 2500.0, dist));
	vec3 n = normalize(vec3(-g.x * amp, 1.0, -g.y * amp));

	vec3 r = reflect(-v, n);
	r.y = abs(r.y) + 0.004;
	r = normalize(r);
	float fres = 0.02 + 0.98 * pow(1.0 - max(dot(n, v), 0.0), 5.0);
	fres = clamp(fres * 1.25 + 0.06, 0.0, 0.94) * mix(1.0, 0.8, rough);

	float depth = dist < 1500.0 ? depth_below(SCREEN_UV, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX) : 100.0;
	depth = max(depth, 0.0);
	float lit = v_shadow * cloud_shadow(wpos.xz);
	vec3 light = ambient_light + sun_light * max(sun_dir.y, 0.0) * lit;
	float deep = max(depth, (water_y - map_at(wpos.xz).r) * smoothstep(200.0, 600.0, dist));
	vec3 body = mix(shallow_color, deep_color, 1.0 - exp(-deep / 6.0)) * light;
	body *= 0.9 + 0.2 * gust;

	vec3 col = mix(body, reflection(wpos + vec3(0.0, 1.0, 0.0), r, dist) * 0.9, fres);
	// Sun glitter.
	float sd = max(dot(r, sun_dir), 0.0);
	col += sun_light * (pow(sd, 600.0) * 6.0 + pow(sd, 60.0) * 0.08) * lit;

	// Lapping at the shore.
	float lap = texture(noise_tex, wpos.xz / 14.0 + TIME * 0.02).g;
	float foam = (1.0 - smoothstep(0.0, 0.35 + 0.15 * sin(TIME * 1.2 + lap * 9.0), depth)) * smoothstep(0.35, 0.65, lap);
	foam *= 1.0 - smoothstep(150.0, 500.0, dist);
	col = mix(col, vec3(0.8) * light, foam * 0.6);

	ALBEDO = col;
	ALPHA = clamp(smoothstep(0.0, 0.5, depth) * 0.75 + 0.25 * smoothstep(0.0, 0.1, depth) + fres * smoothstep(0.0, 0.2, depth), 0.0, 1.0);
	FOG = air(wpos, cam);
}
