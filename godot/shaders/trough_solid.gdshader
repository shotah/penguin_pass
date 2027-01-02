shader_type spatial;
render_mode diffuse_lambert, specular_disabled;

#include "res://shaders/trough_common.gdshaderinc"

varying vec3 wpos;
varying float v_lit;
varying vec3 cam;
varying float v_leaf;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	cam = INV_VIEW_MATRIX[3].xyz;
	v_lit = COLOR.a > 0.5 ? far_shadow(wpos + vec3(0.0, 14.0, 0.0)) : 1.0;
	v_lit *= cloud_shadow(wpos.xz);
	v_leaf = COLOR.a;
}

void fragment() {
	float leaf = COLOR.a;
	vec3 col = lin(COLOR.rgb);
	vec3 n = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	vec2 uv = wpos.xz + wpos.y * vec2(0.7, 0.4);
	float grain = texture(noise_tex, uv / mix(2.5, 9.0, leaf)).g;
	col *= mix(0.86 + 0.28 * grain, 0.7 + 0.6 * grain, leaf);
	col *= 1.0 - wetness * 0.25;
	col = mix(col, lin(vec3(0.9, 0.93, 0.97)), snow_cover * smoothstep(0.4, 0.8, n.y + (grain - 0.5) * 0.4) * 0.85);
	ALBEDO = col;
	ROUGHNESS = 1.0;
	AO = mix(0.55, 1.0, smoothstep(0.3, 0.9, UV.x));
	FOG = air(wpos, cam);
}

void light() {
	float ndl = dot(NORMAL, LIGHT);
	float att = ATTENUATION;
	if (LIGHT_IS_DIRECTIONAL) {
		att = min(att, v_lit);
	}
	// Wrapped light keeps foliage from going black.
	float d = mix(max(ndl, 0.0), max(ndl * 0.6 + 0.4, 0.0) * 0.85, v_leaf);
	DIFFUSE_LIGHT += d * att * LIGHT_COLOR / PI;
}
