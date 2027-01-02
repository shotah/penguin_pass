shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled;

#include "res://shaders/trough_common.gdshaderinc"

varying vec3 wpos;
varying vec3 wnrm;
varying vec3 cam;
varying float v_shadow;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	wnrm = NORMAL;
	cam = INV_VIEW_MATRIX[3].xyz;
	v_shadow = far_shadow(wpos + NORMAL * 20.0 + vec3(0.0, 10.0, 0.0));
}

void fragment() {
	float white = clamp(COLOR.r, 0.0, 1.0);
	float fade = clamp(COLOR.g, 0.0, 1.0);
	float half_w = max(COLOR.b * 48.0, 1.0);
	float plunge = clamp(COLOR.a, 0.0, 1.0);
	float across = UV.x * 2.0 - 1.0;
	float x = across * half_w;
	float y = UV.y;
	vec3 to_cam = cam - wpos;
	float dist = length(to_cam);
	vec3 v = to_cam / dist;

	// Two flow speeds cross-faded so streaks never stretch with steepness.
	vec2 slow_uv = vec2(x / 9.0, y / 22.0 - TIME * 0.12);
	float s1 = texture(noise_tex, slow_uv).r;
	float s2 = texture(noise_tex, vec2(x / 4.0 + 0.3, y / 10.0 - TIME * 0.3)).g;

	float scale = 1.0 + half_w / 8.0;
	float far = smoothstep(150.0, 600.0, dist);
	// Strands wander and pinch as the water picks its way down the rock.
	float wander = (texture(noise_tex, vec2(0.37, y / (700.0 * scale))).r - 0.5) * 0.7 * plunge;
	float pinch = texture(noise_tex, vec2(0.71, y / (500.0 * scale))).g;
	float ac = across + wander;
	vec2 f_uv = vec2(ac * 0.9 + 0.2, y / (160.0 * scale));
	float f1 = texture(noise_tex, f_uv - vec2(0.0, TIME * 0.16)).r;
	float f2 = texture(noise_tex, f_uv * vec2(2.3, 1.7) - vec2(0.4, TIME * 0.42)).g;
	float f3 = texture(noise_tex, vec2(ac * 0.8 + 0.5, y / (1400.0 * scale))).r;
	float strands = f1 * 0.4 + f2 * 0.3 + f3 * 0.3;

	float edge_n = (s1 - 0.5) * 0.5 + (f3 - 0.5) * 0.6 * white + (pinch - 0.5) * 0.9 * plunge;
	float edge = 1.0 - smoothstep(mix(0.6, 0.3, plunge), 1.0, abs(ac) + edge_n * mix(0.6, 1.0, plunge));
	edge *= 1.0 - smoothstep(0.8, 1.0, abs(across));

	vec3 n = normalize(wnrm);
	float lit = v_shadow * cloud_shadow(wpos.xz);
	vec3 light = ambient_light * 1.15 + sun_light * (0.35 + 0.55 * max(dot(n, sun_dir), 0.0)) * mix(0.3, 0.85, lit);

	// Calm glacial water.
	vec3 rn = normalize(n + vec3(s1 - 0.5, 0.0, s2 - 0.5) * 0.5);
	float fres = 0.04 + 0.96 * pow(1.0 - max(dot(rn, v), 0.0), 4.0);
	vec3 body = lin(vec3(0.16, 0.36, 0.36)) * light * (0.8 + 0.4 * s2);
	vec3 calm = mix(body, mix(horizon_color, zenith_color, 0.4), fres * 0.7);

	float rapids = smoothstep(0.64 - white * 0.3, 0.82 - white * 0.25, s1 * 0.5 + s2 * 0.5) * smoothstep(0.02, 0.3, white);
	float core = clamp(1.0 - abs(ac), 0.0, 1.0);
	float sheet = smoothstep(0.36, 0.62, strands + core * 0.2);
	float foam = mix(rapids, mix(0.45, 0.65, far) + 0.4 * sheet, plunge);
	vec3 foam_c = mix(vec3(0.5, 0.6, 0.66), vec3(1.0), sheet) * light;

	ALBEDO = mix(calm, foam_c, clamp(foam, 0.0, 1.0));
	float a_calm = 0.72 + 0.25 * max(fres, rapids);
	float a_fall = clamp(mix(0.15, 0.3, far) + 0.9 * sheet + core * 0.25, 0.0, 1.0);
	ALPHA = clamp(mix(a_calm, a_fall, plunge) * edge * fade, 0.0, 1.0);
	FOG = air(wpos, cam);
}
