// Shared atmosphere and map lookups for trough scenery.

uniform sampler2D noise_tex : repeat_enable, filter_linear_mipmap;
// r: height, g: forest, b: ice, a: sky visibility.
uniform sampler2D map_tex : repeat_disable, filter_linear;
// xy: origin, z: 1 / span, w: cell size.
uniform vec4 map_rect = vec4(0.0, 0.0, 0.0001, 32.0);
uniform float water_y = 0.0;
uniform float snow_line = 700.0;

uniform vec3 haze_color : source_color = vec3(0.6, 0.72, 0.85);
uniform vec3 horizon_color : source_color = vec3(0.75, 0.85, 0.95);
uniform vec3 zenith_color : source_color = vec3(0.25, 0.5, 0.8);
uniform vec3 sun_dir = vec3(0.4, 0.6, 0.6);
// Linear sun radiance and ambient fill.
uniform vec3 sun_light = vec3(1.4);
uniform vec3 ambient_light = vec3(0.35, 0.42, 0.5);
uniform float fog_density = 0.00016;
uniform float fog_energy = 1.0;
uniform float cloud_cover = 0.3;
uniform float snow_cover = 0.0;
uniform float wetness = 0.0;

vec3 lin(vec3 c) {
	return c * c * (c * 0.3 + 0.7);
}

vec4 map_at(vec2 xz) {
	return textureLod(map_tex, (xz - map_rect.xy) * map_rect.z, 0.0);
}

// Soft shadow cast by the far walls, beyond the reach of the shadow map.
float far_shadow(vec3 p) {
	float lit = 1.0;
	float t = map_rect.w * 1.5;
	for (int i = 0; i < 10; i++) {
		vec3 q = p + sun_dir * t;
		float h = map_at(q.xz).r;
		lit = min(lit, clamp(0.5 + (q.y - h) / (t * 0.12 + 6.0), 0.0, 1.0));
		t *= 1.5;
	}
	return lit;
}

float cloud_shadow(vec2 xz) {
	vec2 uv = xz / 5200.0 + vec2(TIME * 0.0022, TIME * 0.0009);
	float c = textureLod(noise_tex, uv, 0.0).r;
	float edge = 0.62 - cloud_cover * 0.35;
	return 1.0 - smoothstep(edge - 0.08, edge + 0.1, c) * 0.55;
}

// Weather thickens the haze, but the far walls keep their form through it.
float haze_density() {
	float clear = 0.00018;
	return min(fog_density, clear) + max(fog_density - clear, 0.0) * 0.4;
}

// Aerial perspective: clear nearby, blue depth between receding headlands.
vec4 air(vec3 p, vec3 cam) {
	vec3 d = p - cam;
	float dist = length(d);
	vec3 dir = d / max(dist, 0.001);
	float h0 = max(cam.y - water_y, 0.0);
	float h1 = max(p.y - water_y, 0.0);
	float hm = 0.5 * (h0 + h1);
	float thick = exp(-hm / 700.0);
	float dens = haze_density() * mix(0.5, 1.1, thick);
	float amount = 1.0 - exp(-max(dist - 80.0, 0.0) * dens);
	amount = max(amount, smoothstep(6500.0, 11000.0, dist));
	vec3 col = mix(haze_color * vec3(0.82, 0.9, 1.0), horizon_color, clamp(amount * amount * 1.2, 0.0, 1.0));
	float toward = pow(max(dot(dir, sun_dir), 0.0), 8.0);
	col = col * fog_energy + sun_light * toward * 0.06;
	return vec4(col, clamp(amount, 0.0, 1.0));
}
