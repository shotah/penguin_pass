//! Applies an [`pp_world::AtmosphereState`] to the sun, sky, fog, road, and rider.
//!
//! [`Atmosphere::default_atmosphere`] is clear noon. [`build_environment`] applies
//! it so a ride that never calls in stays on the theme's daytime look.

use godot::classes::directional_light_3d::SkyMode;
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::mesh::{ArrayType, PrimitiveType};
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{
    ArrayMesh, DirectionalLight3D, Material, Mesh, MeshInstance3D, MultiMesh, MultiMeshInstance3D,
    Node3D, ProceduralSkyMaterial, QuadMesh, Shader, ShaderMaterial, Sky, SphereMesh, SpotLight3D,
    WorldEnvironment,
};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_course::Course;
use pp_world::{
    AtmosphereState, PrecipKind, TimeOfDay, Weather, atmosphere_at, hour_at, rainbow_sun_factor,
};

const PRECIP_COUNT: u32 = 640;
const VOL_X: f32 = 20.0;
const VOL_Y: f32 = 11.0;
const VOL_Z: f32 = 20.0;
const SNOW_VOL_X: f32 = 18.0;
const SNOW_VOL_Y: f32 = 10.0;
const SNOW_VOL_Z: f32 = 18.0;
const CLOUD_DOME_RADIUS_M: f32 = 12_500.0;
const CLOUD_AZIMUTH_SEGS: u32 = 36;
const CLOUD_ELEV_RINGS: u32 = 14;
const WISP_BOX_M: f32 = 6_400.0;
const WISP_COUNT: u32 = 10;
const RAINBOW_DIST_M: f32 = 850.0;
const RAINBOW_INNER_R_M: f32 = 300.0;
const RAINBOW_OUTER_R_M: f32 = 385.0;
const RAINBOW_PRIMARY_R_M: f32 = 325.0;
const RAINBOW_SEGMENTS: u32 = 72;
const SUN_DIST_M: f32 = 14_000.0;
const SUN_DISC_SIZE_M: f32 = 1_450.0;
const SUN_HALO_SIZE_M: f32 = 5_400.0;
const MOON_DIST_M: f32 = 13_500.0;
const MOON_RADIUS_M: f32 = 580.0;
const MOON_HALO_SIZE_M: f32 = 2_850.0;
const STAR_DIST_M: f32 = 14_800.0;
const STAR_COUNT: u32 = 420;
const POST_RAIN_FADE_IN_S: f32 = 4.0;
const POST_RAIN_HOLD_S: f32 = 28.0;
const POST_RAIN_FADE_OUT_S: f32 = 18.0;
const POST_RAIN_TOTAL_S: f32 = POST_RAIN_FADE_IN_S + POST_RAIN_HOLD_S + POST_RAIN_FADE_OUT_S;

const VOLUMETRIC_CLOUD_SHADER: &str = r#"shader_type spatial;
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

float fbm4(vec3 p) {
	float v = 0.0;
	float a = 0.5;
	for (int i = 0; i < 4; i++) {
		v += a * noise3(p);
		p *= 2.03;
		a *= 0.5;
	}
	return v / 0.9375;
}

float cloud_density(vec3 p, float h) {
	vec3 q = vec3(p.x + wind_offset.x, h * 900.0, p.z + wind_offset.y) * 0.00056
		+ vec3(cloud_seed * 17.3, morph_time * 0.008, cloud_seed * 29.7);
	vec2 warp = vec2(
		noise3(q * 0.7) - 0.5,
		noise3(q * 0.7 + vec3(11.4, 3.2, 7.8)) - 0.5) * 0.35;
	float macro = fbm4(q + vec3(warp.x, 0.0, warp.y));
	float billow = fbm3(q * 2.85 + vec3(
		morph_time * 0.015, -h * 0.65, morph_time * 0.011));
	float bottom = smoothstep(0.0, 0.14, h);
	float top = 1.0 - smoothstep(mix(0.32, 0.64, density_scale), 1.0, h);
	float height_taper = mix(1.0, 0.76, smoothstep(0.25, 0.95, h));
	float shape = macro * height_taper - (1.0 - billow) * mix(0.24, 0.13, coverage);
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
	float dt = (t_max - t_min) / 16.0;
	float t = t_min + jitter * dt;

	vec3 accum_col = vec3(0.0);
	float transmittance = 1.0;
	vec3 sun_d = normalize(sun_dir);
	vec3 base_shadow = max(shadow_color, horizon_color * 0.68);

	for (int i = 0; i < 16; i++) {
		vec3 p = rd * t;
		float h = clamp((length(p + vec3(0.0, R_E, 0.0)) - R_E - H_MIN) / (H_MAX - H_MIN), 0.0, 1.0);
		float d = cloud_density(p, h);
		if (d > 0.004) {
			vec3 p_l1 = p + sun_d * 140.0;
			float h_l1 = clamp(h + sun_d.y * 0.12, 0.0, 1.0);
			float d_l1 = cloud_density(p_l1, h_l1);
			vec3 p_l2 = p + sun_d * 380.0;
			float h_l2 = clamp(h + sun_d.y * 0.32, 0.0, 1.0);
			float d_l2 = cloud_density(p_l2, h_l2);
			vec3 p_l3 = p + sun_d * 820.0;
			float h_l3 = clamp(h + sun_d.y * 0.68, 0.0, 1.0);
			float d_l3 = cloud_density(p_l3, h_l3);
			float shadow_od = (d_l1 * 0.45 + d_l2 * 0.65 + d_l3 * 0.85)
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
"#;

const WISP_SHADER: &str = r#"shader_type spatial;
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
"#;

const PRECIP_SHADER: &str = r#"shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform;

uniform vec4 tint : source_color = vec4(0.76, 0.84, 0.92, 0.36);
uniform int mode = 0;
uniform float slant = 0.10;
uniform float near_fade = 2.0;
uniform float far_fade = 22.0;

varying float v_dist;

void vertex() {
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 center = MODEL_MATRIX[3].xyz;
	vec3 world_pos;

	if (mode == 0) {
		vec3 cam_right = normalize(vec3(INV_VIEW_MATRIX[0].x, 0.0, INV_VIEW_MATRIX[0].z));
		if (length(cam_right) < 0.001) {
			cam_right = vec3(1.0, 0.0, 0.0);
		}
		vec3 up_dir = normalize(vec3(0.0, 1.0, 0.0) + cam_right * slant);
		vec3 to_cam = normalize(INV_VIEW_MATRIX[3].xyz - center);
		vec3 right_dir = normalize(cross(up_dir, to_cam));
		if (length(right_dir) < 0.001) {
			right_dir = normalize(cross(up_dir, vec3(0.0, 0.0, -1.0)));
		}
		world_pos = center + right_dir * (VERTEX.x * sx) + up_dir * (VERTEX.y * sy);
	} else {
		vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
		vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
		world_pos = center + cam_right * (VERTEX.x * sx) + cam_up * (VERTEX.y * sy);
	}

	VERTEX = (VIEW_MATRIX * vec4(world_pos, 1.0)).xyz;
	v_dist = length(VERTEX);
}

void fragment() {
	float dist_fade = smoothstep(near_fade, near_fade + 2.2, v_dist)
		* (1.0 - smoothstep(far_fade * 0.65, far_fade, v_dist));
	float shape;

	if (mode == 0) {
		float dx = (UV.x - 0.5) * 2.0;
		float horiz = exp(-dx * dx * 3.2);
		float vert = smoothstep(0.0, 0.55, UV.y) * smoothstep(1.0, 0.84, UV.y);
		shape = horiz * vert;
	} else if (mode == 1) {
		float r = length(UV - vec2(0.5)) * 2.0;
		shape = smoothstep(1.0, 0.18, r);
	} else {
		vec2 d = (UV - vec2(0.5)) * 2.0;
		float r = length(d);
		shape = smoothstep(1.0, 0.1, r) * 0.65;
	}

	ALBEDO = tint.rgb;
	ALPHA = clamp(tint.a * shape * dist_fade, 0.0, 1.0);
	if (ALPHA < 0.004) {
		discard;
	}
}
"#;

const RAINBOW_SHADER: &str = r#"shader_type spatial;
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
"#;

const MOON_SHADER: &str = r#"shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, shadows_disabled, fog_disabled;

uniform float opacity = 0.0;
uniform float daylight_blend = 0.0;
uniform vec3 sky_tint : source_color = vec3(0.08, 0.12, 0.22);
uniform vec3 sun_light_dir = vec3(0.68, 0.26, 0.68);

varying vec3 v_local_n;

float hash3(vec3 p) {
	p = fract(p * 0.3183099 + 0.1);
	p *= 17.0;
	return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

vec3 hash33(vec3 p) {
	p = vec3(
		dot(p, vec3(127.1, 311.7, 74.7)),
		dot(p, vec3(269.5, 183.3, 246.1)),
		dot(p, vec3(113.5, 271.9, 124.6))
	);
	return fract(sin(p) * 43758.5453);
}

float noise3(vec3 x) {
	vec3 i = floor(x);
	vec3 f = fract(x);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(
			mix(hash3(i + vec3(0.0, 0.0, 0.0)), hash3(i + vec3(1.0, 0.0, 0.0)), f.x),
			mix(hash3(i + vec3(0.0, 1.0, 0.0)), hash3(i + vec3(1.0, 1.0, 0.0)), f.x),
			f.y
		),
		mix(
			mix(hash3(i + vec3(0.0, 0.0, 1.0)), hash3(i + vec3(1.0, 0.0, 1.0)), f.x),
			mix(hash3(i + vec3(0.0, 1.0, 1.0)), hash3(i + vec3(1.0, 1.0, 1.0)), f.x),
			f.y
		),
		f.z
	);
}

float fbm(vec3 p) {
	float v = 0.0;
	float amp = 0.52;
	for (int i = 0; i < 4; i++) {
		v += amp * noise3(p);
		p = p * 2.07 + vec3(13.1, 7.7, 5.3);
		amp *= 0.5;
	}
	return v;
}

float mare_basin(vec3 n, vec3 center, float radius, float warp) {
	float d = length(n - normalize(center)) + warp;
	return 1.0 - smoothstep(radius * 0.45, radius, d);
}

// Returns vec4(bowl_darken, relief_shade, bright_ejecta, dark_floor) for one circular crater.
vec4 crater(vec3 n, vec3 center, float radius, vec3 light_dir, float ray_strength, float dark_floor) {
	vec3 c = normalize(center);
	vec3 diff = n - c;
	float d = length(diff) / radius;
	if (d > 5.8 && ray_strength <= 0.01) {
		return vec4(0.0);
	}
	float bowl = 1.0 - smoothstep(0.54, 0.88, d);
	float rim = exp(-pow((d - 0.96) / 0.14, 2.0));
	float peak = (1.0 - smoothstep(0.0, 0.24, d)) * step(0.095, radius);

	// Tangent vector pointing radially outward from crater center across the sphere.
	vec3 radial = diff - n * dot(diff, n);
	float rlen = length(radial);
	vec3 rdir = rlen > 0.0001 ? radial / rlen : vec3(0.0, 1.0, 0.0);
	float sun_align = dot(rdir, light_dir);

	// Concave bowl: sunward inner wall (sun_align > 0) is cast in dark shadow;
	// opposite inner wall (sun_align < 0) catches bright sunlight.
	// Raised rim: sunward outer lip catches bright highlight; far flank drops into shadow.
	float inner_wall = smoothstep(0.18, 0.72, d) * (1.0 - smoothstep(0.76, 0.94, d));
	float outer_flank = smoothstep(0.92, 1.02, d) * (1.0 - smoothstep(1.04, 1.32, d));
	float relief = -sun_align * inner_wall * 0.85
		+ sun_align * rim * 0.58
		- max(-sun_align, 0.0) * outer_flank * 0.28
		+ peak * (0.28 + 0.18 * sun_align);

	float ejecta = exp(-pow(max(d - 0.90, 0.0) / 0.42, 2.0)) * 0.28 * (1.0 - smoothstep(0.0, 0.65, d));
	if (ray_strength > 0.01 && d > 0.72 && d < 5.6) {
		vec3 up_ref = abs(c.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
		vec3 t1 = normalize(cross(up_ref, c));
		vec3 t2 = cross(c, t1);
		float ang = atan(dot(rdir, t2), dot(rdir, t1));
		float rays = pow(0.5 + 0.5 * sin(ang * 7.0 + 0.8), 3.2) * 0.62
			+ pow(0.5 + 0.5 * sin(ang * 13.0 - 1.4), 4.5) * 0.38;
		float ray_falloff = (1.0 - smoothstep(0.95, 5.4, d)) * smoothstep(0.72, 1.08, d);
		ejecta += rays * ray_falloff * ray_strength;
	}
	return vec4(bowl, relief, ejecta, bowl * dark_floor);
}

// 3D cellular field of procedural impact craters at a given spatial scale.
// Returns vec2(bowl_darken, directional_relief).
vec2 crater_field(vec3 n, float scale, vec3 light_dir, float density) {
	vec3 p = n * scale;
	vec3 cell = floor(p);
	float bowl_acc = 0.0;
	float relief_acc = 0.0;
	for (int z = -1; z <= 1; z++) {
		for (int y = -1; y <= 1; y++) {
			for (int x = -1; x <= 1; x++) {
				vec3 g = cell + vec3(float(x), float(y), float(z));
				vec3 h = hash33(g);
				if (h.z > density) {
					continue;
				}
				vec3 center = g + 0.16 + 0.68 * h;
				vec3 diff = p - center;
				float rad = 0.22 + 0.26 * fract(h.x * 13.7 + h.y * 7.3);
				float d = length(diff) / rad;
				if (d >= 1.25) {
					continue;
				}
				float bowl = 1.0 - smoothstep(0.48, 0.86, d);
				float rim = exp(-pow((d - 0.94) / 0.16, 2.0));
				vec3 radial = diff - n * dot(diff, n);
				float rlen = length(radial);
				vec3 rdir = rlen > 0.0001 ? radial / rlen : vec3(0.0, 1.0, 0.0);
				float sun_align = dot(rdir, light_dir);
				float inner_wall = smoothstep(0.16, 0.72, d) * (1.0 - smoothstep(0.76, 0.94, d));
				float rel = -sun_align * inner_wall * 0.78 + sun_align * rim * 0.45;
				bowl_acc = max(bowl_acc, bowl);
				relief_acc += rel;
			}
		}
	}
	return vec2(bowl_acc, clamp(relief_acc, -0.95, 0.95));
}

void vertex() {
	v_local_n = normalize(NORMAL);
}

void fragment() {
	vec3 n = normalize(v_local_n);
	vec3 light_dir = normalize(sun_light_dir);

	float macro = fbm(n * 3.6);
	float detail = fbm(n * 11.5 + vec3(4.2, 1.7, 8.9));
	float micro = fbm(n * 24.0 + vec3(9.1, 3.4, 2.6));
	float warp = (macro - 0.5) * 0.17 + (detail - 0.5) * 0.05;

	// Recognizable near-side lunar maria basins (Oceanus Procellarum, Imbrium, Serenitatis,
	// Tranquillitatis, Fecunditatis, Crisium, Nubium, Humorum).
	float maria = 0.0;
	maria = max(maria, mare_basin(n, vec3(-0.44, 0.05, 0.89), 0.44, warp));        // Oceanus Procellarum
	maria = max(maria, mare_basin(n, vec3(-0.22, 0.40, 0.89), 0.33, warp * 0.85)); // Mare Imbrium
	maria = max(maria, mare_basin(n, vec3(0.20, 0.35, 0.91), 0.25, warp * 0.70));  // Mare Serenitatis
	maria = max(maria, mare_basin(n, vec3(0.36, 0.06, 0.93), 0.28, warp * 0.75));  // Mare Tranquillitatis
	maria = max(maria, mare_basin(n, vec3(0.54, -0.18, 0.82), 0.22, warp * 0.65)); // Mare Fecunditatis
	maria = max(maria, mare_basin(n, vec3(0.69, 0.26, 0.68), 0.17, warp * 0.40));  // Mare Crisium
	maria = max(maria, mare_basin(n, vec3(-0.19, -0.32, 0.93), 0.24, warp * 0.70));// Mare Nubium
	maria = max(maria, mare_basin(n, vec3(-0.48, -0.36, 0.80), 0.17, warp * 0.55));// Mare Humorum
	maria = smoothstep(0.14, 0.84, maria * (0.78 + detail * 0.42));

	// Hand-placed iconic lunar craters (Tycho, Copernicus, Kepler, Plato, Clavius, etc.).
	vec4 c_sum = vec4(0.0);
	c_sum += crater(n, vec3(-0.14, -0.58, 0.80), 0.125, light_dir, 0.52, 0.0); // Tycho (prominent ray star)
	c_sum += crater(n, vec3(-0.30, 0.14, 0.94), 0.115, light_dir, 0.36, 0.0);  // Copernicus
	c_sum += crater(n, vec3(-0.52, 0.10, 0.85), 0.075, light_dir, 0.20, 0.0);  // Kepler
	c_sum += crater(n, vec3(-0.12, 0.66, 0.74), 0.105, light_dir, 0.0, 0.90);  // Plato (dark basalt floor)
	c_sum += crater(n, vec3(-0.08, -0.74, 0.67), 0.145, light_dir, 0.0, 0.15); // Clavius
	c_sum += crater(n, vec3(0.10, -0.26, 0.96), 0.100, light_dir, 0.0, 0.20);  // Ptolemaeus
	c_sum += crater(n, vec3(0.46, -0.44, 0.77), 0.095, light_dir, 0.14, 0.0);  // Petavius
	c_sum += crater(n, vec3(0.28, 0.56, 0.78), 0.088, light_dir, 0.0, 0.10);   // Aristoteles
	c_sum += crater(n, vec3(0.02, 0.08, 0.99), 0.072, light_dir, 0.0, 0.0);    // Central highlands
	c_sum += crater(n, vec3(-0.56, -0.30, 0.77), 0.086, light_dir, 0.0, 0.15); // Gassendi
	c_sum += crater(n, vec3(0.58, 0.02, 0.81), 0.078, light_dir, 0.12, 0.0);   // Langrenus
	c_sum += crater(n, vec3(-0.62, 0.34, 0.71), 0.068, light_dir, 0.26, 0.0);  // Aristarchus (very bright)
	c_sum += crater(n, vec3(-0.74, -0.08, 0.67), 0.095, light_dir, 0.0, 0.95); // Grimaldi (dark floor)

	// Procedural medium & micro cratering (denser on highlands, smoother in basalt maria).
	vec2 med_c = crater_field(n, 6.2, light_dir, 0.56);
	vec2 fine_c = crater_field(n + vec3(1.7, -2.3, 0.9), 13.5, light_dir, 0.48);
	float highland_mask = mix(1.0, 0.38, maria);
	float proc_bowl = clamp(med_c.x * 0.75 + fine_c.x * 0.45, 0.0, 1.0) * highland_mask;
	float proc_relief = (med_c.y * 0.72 + fine_c.y * 0.46) * highland_mask;

	// Calibrated linear-space lunar albedo: deep cool-slate maria vs bright ivory-silver highlands.
	float rock = detail * 0.65 + micro * 0.35;
	vec3 highland = mix(vec3(0.46, 0.46, 0.42), vec3(0.84, 0.82, 0.75), rock);
	vec3 basalt = mix(vec3(0.075, 0.092, 0.135), vec3(0.165, 0.190, 0.245), rock);
	vec3 surface = mix(highland, basalt, maria);
	// Flooded dark crater floors (Plato, Grimaldi).
	surface = mix(surface, basalt * 0.82, clamp(c_sum.w, 0.0, 1.0));
	// Concave crater bowl subtle shading (keep floors natural so directional rim/wall shadows read 3D).
	float all_bowl = clamp(c_sum.x * 0.85 + proc_bowl * 0.55, 0.0, 1.0);
	surface = mix(surface, surface * 0.82, all_bowl * 0.34);
	// Bright ejecta blankets & Tycho / Copernicus ray systems.
	surface = mix(surface, vec3(0.96, 0.96, 0.91), clamp(c_sum.z * 0.78, 0.0, 0.70));

	// Spherical phase illumination & raking-light relief boost along the terminator.
	float ndl = dot(n, light_dir);
	float phase = smoothstep(-0.05, 0.22, ndl);
	float term_boost = 1.0 + 1.15 * (1.0 - smoothstep(0.0, 0.68, max(ndl, 0.0)));
	float total_relief = (c_sum.y * 0.82 + proc_relief * 0.58) * term_boost;
	surface *= clamp(1.0 + total_relief, 0.36, 1.62);

	float limb = pow(clamp(n.z, 0.0, 1.0), 0.18);
	vec3 lit_moon = surface * (0.82 + 0.26 * clamp(ndl, 0.0, 1.0)) * (0.86 + 0.14 * limb);

	// In daytime, atmospheric scattering adds sky light in front of the moon so dark maria
	// tint gently toward the blue sky while bright highlands stay pale ivory-white.
	vec3 day_moon = mix(lit_moon, max(lit_moon, sky_tint * 0.95), daylight_blend * 0.42);
	vec3 earthshine = mix(vec3(0.012, 0.018, 0.034), surface * vec3(0.045, 0.062, 0.098), 0.65);

	// Subtle crisp silver rim on the sunlit edge.
	float rim_glow = pow(1.0 - clamp(n.z, 0.0, 1.0), 3.2) * phase * 0.20;
	vec3 final_col = mix(earthshine, day_moon, phase) + vec3(0.86, 0.91, 1.0) * rim_glow;

	// At night the full sphere (with subtle earthshine) sits cleanly over stars;
	// in daytime/twilight the unlit limb dissolves naturally into the sky.
	float phase_alpha = mix(1.0, smoothstep(0.0, 0.30, phase), daylight_blend);
	ALBEDO = final_col;
	ALPHA = clamp(opacity * phase_alpha, 0.0, 1.0);
	if (ALPHA < 0.005) {
		discard;
	}
}
"#;

const MOON_HALO_SHADER: &str = r#"shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform vec3 halo_color : source_color = vec3(0.56, 0.70, 0.92);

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
	// Ring-peaked glow around the moon edge so the halo frames the disk without washing out craters.
	float outer_ring = smoothstep(0.16, 0.40, r);
	float inner = exp(-r * r * 5.8) * 0.24 * outer_ring;
	float outer = exp(-r * r * 1.8) * 0.11 * (1.0 - smoothstep(0.68, 1.0, r));
	float glow = (inner + outer) * opacity;
	ALBEDO = halo_color * glow;
	ALPHA = clamp(glow, 0.0, 1.0);
}
"#;

const SUN_DISC_SHADER: &str = r#"shader_type spatial;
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
"#;

const SUN_HALO_SHADER: &str = r#"shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform vec3 halo_color : source_color = vec3(1.0, 0.88, 0.68);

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
	float glow = exp(-r * r * 4.2) * 0.34
		+ exp(-r * r * 1.4) * 0.14 * (1.0 - smoothstep(0.65, 1.0, r));
	ALBEDO = halo_color * glow * opacity;
	ALPHA = clamp(glow * opacity, 0.0, 1.0);
}
"#;

const STAR_SHADER: &str = r#"shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, fog_disabled, skip_vertex_transform;

uniform float opacity = 0.0;
uniform float star_time = 0.0;

varying float v_horizon;
varying vec4 v_color;

void vertex() {
	vec3 center = MODEL_MATRIX[3].xyz;
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 cam_pos = INV_VIEW_MATRIX[3].xyz;
	vec3 ray_dir = normalize(center - cam_pos);
	v_horizon = smoothstep(0.01, 0.16, ray_dir.y);
	v_color = COLOR;
	vec3 cam_right = INV_VIEW_MATRIX[0].xyz;
	vec3 cam_up = INV_VIEW_MATRIX[1].xyz;
	vec3 world_pos = center + cam_right * (VERTEX.x * sx) + cam_up * (VERTEX.y * sy);
	VERTEX = (VIEW_MATRIX * vec4(world_pos, 1.0)).xyz;
}

void fragment() {
	float r = length(UV - vec2(0.5)) * 2.0;
	if (r >= 1.0 || v_horizon <= 0.001) {
		discard;
	}
	float core = exp(-r * r * 7.5) + 0.38 * exp(-r * r * 2.2);
	float twinkle = 0.78 + 0.22 * sin(star_time * (1.5 + v_color.a * 2.5) + v_color.a * 47.0);
	float glow = core * twinkle * v_horizon * opacity;
	ALBEDO = v_color.rgb * glow * 1.35;
	ALPHA = clamp(glow, 0.0, 1.0);
}
"#;

/// Sky, sun, headlight, clouds, rainbow, and precipitation for one course.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct Atmosphere {
    base: Base<Node3D>,
    procedural: Option<Gd<ProceduralSkyMaterial>>,
    saved_sky: Option<Gd<Material>>,
    patched_roads: Vec<godot::obj::InstanceId>,
    shown_wet: f32,
    shown_snow_cover: f32,
    shown_precip: f32,
    shown_rainbow: f32,
    rainbow_dir: Option<Vector3>,
    was_raining: bool,
    post_rain_elapsed: Option<f32>,
    precip_time: f32,
    cloud_time: f32,
    shown_cloud_coverage: f32,
    shown_cloud_density: f32,
    cloud_wind_offset: Vector2,
    cloud_seed: f32,
    last_haze: Option<([f32; 3], [f32; 3], f32)>,
    effects_ready: bool,
    valley_wisp_deck_y: f32,
}

#[godot_api]
impl INode3D for Atmosphere {
    fn init(base: Base<Node3D>) -> Self {
        let cloud_seed = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(42.0, |duration| {
                let nanos = duration.as_nanos() as u64;
                let hash = nanos.wrapping_mul(747_796_405).wrapping_add(2_891_336_453);
                let mixed = (hash >> 16) ^ hash;
                1.0 + (mixed % 996_000) as f32 / 1_000.0
            });
        Self {
            base,
            procedural: None,
            saved_sky: None,
            patched_roads: Vec::new(),
            shown_wet: 0.0,
            shown_snow_cover: 0.0,
            shown_precip: 0.0,
            shown_rainbow: 0.0,
            rainbow_dir: None,
            was_raining: false,
            post_rain_elapsed: None,
            precip_time: 0.0,
            cloud_time: 0.0,
            shown_cloud_coverage: 0.16,
            shown_cloud_density: 0.34,
            cloud_wind_offset: Vector2::ZERO,
            cloud_seed,
            last_haze: None,
            effects_ready: false,
            valley_wisp_deck_y: 445.0,
        }
    }
}

#[godot_api]
impl Atmosphere {
    /// Drive the look from the inspection script.
    ///
    /// `weather` is `clear`, `cloudy`, `rain`, `snow`, `fog`, `auto`, or
    /// `rainbow` / `after-rain` (post-rain clearing with rainbow).
    /// A call snaps. The rider vectors are world space.
    #[func]
    #[allow(clippy::too_many_arguments)]
    fn apply_named(
        &mut self,
        theme: GString,
        hour: f64,
        weather: GString,
        x: f32,
        y: f32,
        z: f32,
        fx: f32,
        fy: f32,
        fz: f32,
    ) {
        let weather_str = weather.to_string();
        let mut state = atmosphere_at(
            theme.to_string().as_str(),
            hour as f32,
            parse_weather(&weather_str),
        );
        if matches!(weather_str.as_str(), "rainbow" | "after-rain") {
            state.wetness = 0.42;
            state.rainbow = 0.92 * rainbow_sun_factor(state.sun_elevation_deg);
        }
        self.apply_atmosphere(&state, Vector3::new(x, y, z), Vector3::new(fx, fy, fz), 0.0);
    }
}

impl Atmosphere {
    /// Clear alpine noon. Matches the built-in daytime theme.
    #[must_use]
    pub fn default_atmosphere() -> AtmosphereState {
        atmosphere_at("alpine", hour_at(TimeOfDay::Day, 0.0), Weather::Clear)
    }

    /// World-space altitude for the valley cloud deck (~445 m on high passes).
    #[must_use]
    pub fn valley_wisp_deck_world_y(max_course_elevation_m: f32) -> f32 {
        if max_course_elevation_m < 300.0 {
            let blend = (max_course_elevation_m / 300.0).clamp(0.0, 1.0);
            return 120.0 + blend * 180.0;
        }
        445.0
    }

    fn course_peak_elevation_m(course: &Course) -> f32 {
        let steps = (course.length_m() / 50.0).ceil().max(1.0) as i32;
        (0..=steps)
            .map(|index| {
                let distance = course.length_m() * f64::from(index) / f64::from(steps.max(1));
                course.elevation_at(distance)
            })
            .fold(0.0_f32, f32::max)
    }

    /// Tune wispy valley clouds from course elevation range.
    pub fn configure_valley_clouds_for_course(&mut self, course: &Course) {
        self.valley_wisp_deck_y =
            Self::valley_wisp_deck_world_y(Self::course_peak_elevation_m(course));
    }

    /// Push `state` onto the sun, sky, fog, wet road, headlight, and precipitation.
    ///
    /// `dt_s` eases wetness and precipitation. Zero snaps, which is what the
    /// world build and the inspection pictures use.
    pub fn apply_atmosphere(
        &mut self,
        state: &AtmosphereState,
        rider_pos: Vector3,
        rider_forward: Vector3,
        dt_s: f32,
    ) {
        let blend = if dt_s <= 0.0 {
            1.0
        } else {
            (dt_s * 2.5).clamp(0.0, 1.0)
        };
        let snow_blend = if dt_s <= 0.0 {
            1.0
        } else {
            (dt_s * 1.2).clamp(0.0, 1.0)
        };
        let dt_clamped = dt_s.clamp(0.0, 0.1);
        self.shown_wet += (state.wetness - self.shown_wet) * blend;
        self.shown_snow_cover += (state.snow_cover - self.shown_snow_cover) * snow_blend;
        self.shown_precip += (state.precip_intensity - self.shown_precip) * blend;
        self.shown_cloud_coverage += (state.cloud_coverage - self.shown_cloud_coverage) * blend;
        self.shown_cloud_density += (state.cloud_density - self.shown_cloud_density) * blend;
        self.cloud_wind_offset +=
            Vector2::new(state.cloud_wind_mps[0], state.cloud_wind_mps[1]) * dt_clamped;
        let manual_rainbow = self.step_post_rain_rainbow(state, dt_s, dt_clamped);
        let target_rainbow = state.rainbow.max(manual_rainbow);
        self.shown_rainbow += (target_rainbow - self.shown_rainbow) * blend;
        self.precip_time += dt_clamped;
        self.cloud_time += dt_clamped;
        self.ensure_effects();
        let forward = unit(rider_forward, Vector3::new(0.0, 0.0, -1.0));
        if self.base().is_inside_tree() {
            self.base_mut().set_global_position(rider_pos);
        }
        self.update_sun(state);
        self.update_sun_visual(state);
        self.update_sky(state);
        self.update_terrain_haze(state);
        self.update_clouds(state, rider_pos);
        self.update_rainbow(state, forward);
        self.update_headlight(state, rider_pos, forward);
        self.update_precip(state, rider_pos, forward);
        self.update_stars(state);
        self.update_moon(state);
        self.update_road();
    }

    fn step_post_rain_rainbow(
        &mut self,
        state: &AtmosphereState,
        dt_s: f32,
        dt_clamped: f32,
    ) -> f32 {
        if dt_s <= 0.0 {
            self.was_raining =
                state.precipitation == PrecipKind::Rain && state.precip_intensity > 0.25;
            self.post_rain_elapsed = None;
            return 0.0;
        }
        if state.precipitation == PrecipKind::Rain && state.precip_intensity > 0.25 {
            self.was_raining = true;
            self.post_rain_elapsed = None;
            return 0.0;
        }
        if state.precipitation == PrecipKind::None {
            if self.was_raining {
                self.was_raining = false;
                self.post_rain_elapsed = Some(0.0);
            }
            if let Some(elapsed) = self.post_rain_elapsed.as_mut() {
                *elapsed += dt_clamped;
                if *elapsed >= POST_RAIN_TOTAL_S {
                    self.post_rain_elapsed = None;
                }
            }
            post_rain_envelope(self.post_rain_elapsed)
                * 0.92
                * rainbow_sun_factor(state.sun_elevation_deg)
        } else {
            self.was_raining = false;
            self.post_rain_elapsed = None;
            0.0
        }
    }

    fn ensure_effects(&mut self) {
        if self.effects_ready {
            return;
        }
        self.effects_ready = true;
        let mut root = self.base_mut();
        let mut headlight = SpotLight3D::new_alloc();
        headlight.set_name("Headlight");
        headlight.set_shadow(false);
        headlight.set_param(LightParam::SPOT_ANGLE, 34.0);
        headlight.set_param(LightParam::SPOT_ATTENUATION, 0.7);
        headlight.set_param(LightParam::RANGE, 42.0);
        headlight.set_param(LightParam::ENERGY, 0.0);
        headlight.set_color(Color::from_rgb(1.0, 0.94, 0.82));
        headlight.set_visible(false);
        root.add_child(&headlight);

        root.add_child(&build_starfield());

        let sun_disc = build_sun_disc();
        root.add_child(&sun_disc);

        let sun_halo = build_sun_halo();
        root.add_child(&sun_halo);

        let moon = build_moon();
        root.add_child(&moon);

        let moon_halo = build_moon_halo();
        root.add_child(&moon_halo);

        let mut quad = QuadMesh::new_gd();
        quad.set_size(Vector2::new(1.0, 1.0));
        let mut multi = MultiMesh::new_gd();
        multi.set_transform_format(TransformFormat::TRANSFORM_3D);
        multi.set_mesh(&quad.upcast::<Mesh>());
        multi.set_instance_count(PRECIP_COUNT as i32);

        let mut precip = MultiMeshInstance3D::new_alloc();
        precip.set_name("Precip");
        precip.set_multimesh(&multi);
        precip.set_material_override(&precip_shader_material().upcast::<Material>());
        precip.set_cast_shadows_setting(ShadowCastingSetting::OFF);
        precip.set_extra_cull_margin(64.0);
        precip.set_visible(false);
        root.add_child(&precip);

        let clouds = build_cloud_dome();
        root.add_child(&clouds);

        let wisps = build_wisp_ring();
        root.add_child(&wisps);

        let rainbow = build_rainbow();
        root.add_child(&rainbow);
    }

    fn update_sun(&self, state: &AtmosphereState) {
        let Some(mut sun) = child_as::<DirectionalLight3D>(self.base().get_parent(), "Sun") else {
            return;
        };
        sun.set_sky_mode(SkyMode::LIGHT_ONLY);
        if state.sun_energy > 0.001 {
            sun.set_rotation_degrees(Vector3::new(
                -state.sun_elevation_deg,
                state.sun_azimuth_deg,
                0.0,
            ));
            sun.set_color(rgb(state.sun_color));
            sun.set_param(LightParam::ENERGY, state.sun_energy);
        } else if state.moon_energy > 0.001 {
            sun.set_rotation_degrees(Vector3::new(
                -state.moon_elevation_deg,
                state.moon_azimuth_deg,
                0.0,
            ));
            sun.set_color(Color::from_rgb(0.64, 0.76, 0.96));
            sun.set_param(LightParam::ENERGY, state.moon_energy);
        } else {
            sun.set_param(LightParam::ENERGY, 0.0);
        }
    }

    fn update_sun_visual(&self, state: &AtmosphereState) {
        let Some(mut disc) = self.base().try_get_node_as::<MeshInstance3D>("SunDisc") else {
            return;
        };
        let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
        let horizon_fade = smoothstep(-2.5, 2.0, state.sun_elevation_deg);
        let weather_clear = (1.0 - (state.fog_density * 700.0).clamp(0.0, 0.85))
            * (1.0 - state.precip_intensity * 0.78);
        let disc_opacity = (horizon_fade * weather_clear).clamp(0.0, 1.0);
        let horizon_warmth = 1.0 - smoothstep(2.0, 22.0, state.sun_elevation_deg);
        let show_disc = disc_opacity > 0.01;
        disc.set_visible(show_disc);
        if show_disc {
            disc.set_position(sun_dir * SUN_DIST_M);
            if let Some(material) = disc.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("opacity", &disc_opacity.to_variant());
                shader_mat.set_shader_parameter("sun_color", &rgb(state.sun_color).to_variant());
                shader_mat.set_shader_parameter("horizon_warmth", &horizon_warmth.to_variant());
            }
        }
        let Some(mut halo) = self.base().try_get_node_as::<MeshInstance3D>("SunHalo") else {
            return;
        };
        let halo_opacity =
            (horizon_fade * weather_clear * (0.42 + 0.55 * horizon_warmth)).clamp(0.0, 1.0);
        let show_halo = halo_opacity > 0.01;
        halo.set_visible(show_halo);
        if show_halo {
            halo.set_position(sun_dir * (SUN_DIST_M + 150.0));
            if let Some(material) = halo.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("opacity", &halo_opacity.to_variant());
                let warm = rgb(state.sun_color);
                let halo_color = Color::from_rgb(
                    (warm.r * 0.92 + 0.08).min(1.0),
                    (warm.g * 0.88 + 0.04).min(1.0),
                    (warm.b * 0.72).max(0.0),
                );
                shader_mat.set_shader_parameter("halo_color", &halo_color.to_variant());
            }
        }
    }

    fn update_sky(&mut self, state: &AtmosphereState) {
        let Some(mut env_node) =
            child_as::<WorldEnvironment>(self.base().get_parent(), "WorldEnvironment")
        else {
            return;
        };
        let Some(mut env) = env_node.get_environment() else {
            return;
        };
        env.set_fog_light_color(rgb(state.fog_color));
        env.set_fog_light_energy(state.fog_energy);
        env.set_fog_density(state.fog_density);
        env.set_fog_aerial_perspective(state.fog_aerial);
        env.set_ambient_light_color(rgb(state.ambient_color));
        env.set_ambient_light_sky_contribution(0.55);
        env.set_ambient_light_energy(state.ambient_energy);
        env.set_tonemap_exposure(0.96 + 0.14 * state.headlight);
        let Some(mut sky) = env.get_sky() else {
            return;
        };
        let clear_day = state.headlight < 0.02
            && state.precip_intensity < 0.02
            && state.wetness < 0.02
            && state.stars < 0.02
            && state.sun_elevation_deg > 28.0
            && state.sun_energy > 1.0;
        if clear_day {
            if let Some(saved) = &self.saved_sky {
                sky.set_material(saved);
            }
            if let Some(material) = sky.get_material()
                && let Ok(mut procedural) = material.try_cast::<ProceduralSkyMaterial>()
            {
                paint_sky(&mut procedural, state);
            }
        } else {
            let mut procedural = self.procedural_sky(&mut sky);
            paint_sky(&mut procedural, state);
        }
        env.set_sky(&sky);
        env_node.set_environment(&env);
    }

    fn procedural_sky(&mut self, sky: &mut Gd<Sky>) -> Gd<ProceduralSkyMaterial> {
        if self.procedural.is_none() {
            if self.saved_sky.is_none() {
                self.saved_sky = sky.get_material();
            }
            let mut created = ProceduralSkyMaterial::new_gd();
            created.set_sun_angle_max(6.0);
            created.set_sun_curve(0.16);
            created.set_ground_curve(0.05);
            created.set_use_debanding(true);
            self.procedural = Some(created);
        }
        let procedural = self.procedural.clone().expect("procedural sky");
        sky.set_material(&procedural.clone().upcast::<Material>());
        procedural
    }

    fn update_headlight(&self, state: &AtmosphereState, rider_pos: Vector3, forward: Vector3) {
        let Some(mut light) = self.base().try_get_node_as::<SpotLight3D>("Headlight") else {
            return;
        };
        let on = state.headlight > 0.05;
        light.set_visible(on);
        light.set_param(LightParam::ENERGY, state.headlight * 14.0);
        if !on {
            return;
        }
        let right = unit(Vector3::UP.cross(forward), Vector3::RIGHT);
        let up = unit(forward.cross(right), Vector3::UP);
        let pos = rider_pos + up * 1.2 + forward * 0.7;
        let aim = pos + forward * 14.0 - up * 1.6;
        light.look_at_from_position(pos, aim);
    }

    fn update_precip(&mut self, state: &AtmosphereState, rider_pos: Vector3, forward: Vector3) {
        let Some(mut precip) = self.base().try_get_node_as::<MultiMeshInstance3D>("Precip") else {
            return;
        };
        let intensity = self.shown_precip;
        let show = intensity > 0.04 && state.precipitation != PrecipKind::None;
        precip.set_visible(show);
        if !show {
            return;
        }
        let intensity_scale = intensity.clamp(0.35, 1.0);
        let (shader_mode, tint) = match state.precipitation {
            PrecipKind::Snow => (1, Color::from_rgba(0.95, 0.97, 1.0, 0.86 * intensity_scale)),
            PrecipKind::Dust => (
                2,
                Color::from_rgba(0.76, 0.62, 0.42, 0.24 * intensity_scale),
            ),
            _ => (
                0,
                Color::from_rgba(0.85, 0.91, 0.97, 0.56 * intensity_scale),
            ),
        };
        if let Some(material) = precip.get_material_override()
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("tint", &tint.to_variant());
            shader_mat.set_shader_parameter("mode", &shader_mode.to_variant());
        }
        let Some(mut multi) = precip.get_multimesh() else {
            return;
        };
        let right = unit(Vector3::UP.cross(forward), Vector3::RIGHT);
        let up = unit(forward.cross(right), Vector3::UP);
        let (vol, center) = if state.precipitation == PrecipKind::Snow {
            (
                Vector3::new(SNOW_VOL_X, SNOW_VOL_Y, SNOW_VOL_Z),
                rider_pos + forward * 5.8 + up * 3.8,
            )
        } else {
            (
                Vector3::new(VOL_X, VOL_Y, VOL_Z),
                rider_pos + forward * 6.5 + up * 4.2,
            )
        };
        let half = vol * 0.5;
        let t = self.precip_time;
        for index in 0..PRECIP_COUNT {
            let speed_mul = 0.85 + hash01(index.wrapping_add(7)) * 0.4;
            let size_mul = 0.65 + hash01(index.wrapping_add(23)) * 0.85;
            let phase = hash01(index.wrapping_add(59)) * std::f32::consts::TAU;
            let bx = hash01(index) * 2_000.0;
            let by = rider_pos.y - 1.5 + hash01(index.wrapping_add(17)) * vol.y;
            let bz = hash01(index.wrapping_add(41)) * 2_000.0;
            let base = Vector3::new(bx, by, bz);
            let drift = match state.precipitation {
                PrecipKind::Snow => {
                    let fall_speed = 1.75 * speed_mul;
                    let sway_x =
                        (t * 1.25 + phase).sin() * 0.85 + (t * 0.52 + phase * 1.7).cos() * 0.35;
                    let sway_z = (t * 0.90 + phase * 1.3).cos() * 0.50;
                    Vector3::new(sway_x, fall_speed * t, sway_z)
                }
                PrecipKind::Dust => Vector3::new(5.0 * speed_mul * t, 0.3 * t, 0.0),
                _ => {
                    let fall_speed = 17.5 * speed_mul;
                    Vector3::new(1.6 * t, fall_speed * t, 0.8 * t)
                }
            };
            let raw = base - drift - center + half;
            let wrapped_local = Vector3::new(
                raw.x.rem_euclid(vol.x) - half.x,
                raw.y.rem_euclid(vol.y) - half.y,
                raw.z.rem_euclid(vol.z) - half.z,
            );
            let world = center + wrapped_local;
            let local = world - rider_pos;
            let (sx, sy) = match state.precipitation {
                PrecipKind::Snow => {
                    let s = 0.068 * size_mul;
                    (s, s)
                }
                PrecipKind::Dust => (0.35 * size_mul, 0.18 * size_mul),
                _ => (0.018 * size_mul, 0.72 * size_mul),
            };
            let basis = Basis::from_scale(Vector3::new(sx, sy, 1.0));
            multi.set_instance_transform(index as i32, Transform3D::new(basis, local));
        }
    }

    fn update_stars(&self, state: &AtmosphereState) {
        let Some(mut stars) = self.base().try_get_node_as::<MultiMeshInstance3D>("Stars") else {
            return;
        };
        let storm_clear = (1.0 - (state.fog_density * 700.0).clamp(0.0, 0.90))
            * (1.0 - state.precip_intensity * 0.85);
        let opacity = (state.stars * 0.95 * storm_clear).clamp(0.0, 1.0);
        let show = opacity > 0.02;
        stars.set_visible(show);
        if !show {
            return;
        }
        let pole = celestial_direction(56.0, 118.0);
        let angle = -((state.hour - 12.0) / 24.0) * std::f32::consts::TAU;
        stars.set_basis(Basis::from_axis_angle(pole, angle));
        if let Some(material) = stars.get_material_override()
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("star_time", &self.cloud_time.to_variant());
        }
    }

    fn update_moon(&self, state: &AtmosphereState) {
        let Some(mut moon) = self.base().try_get_node_as::<MeshInstance3D>("Moon") else {
            return;
        };
        let moon_dir = celestial_direction(state.moon_elevation_deg, state.moon_azimuth_deg);
        let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
        let horizon_fade = smoothstep(-2.5, 2.0, state.moon_elevation_deg);
        let night = state.stars.clamp(0.0, 1.0);
        let twilight = smoothstep(22.0, 2.0, state.sun_elevation_deg);
        let storm_clear = (1.0 - (state.fog_density * 650.0).clamp(0.0, 0.88))
            * (1.0 - state.precip_intensity * 0.85);
        let day_vis = 0.42 * (0.25 + 0.75 * state.moon_illumination.clamp(0.0, 1.0));
        let base_opacity = (day_vis + (0.78 - day_vis) * twilight + 0.22 * night).clamp(0.0, 1.0);
        let opacity = (base_opacity * horizon_fade * storm_clear).clamp(0.0, 1.0);
        let show = state.moon_elevation_deg > -3.5 && opacity > 0.02;
        moon.set_visible(show);
        if let Some(mut halo) = self.base().try_get_node_as::<MeshInstance3D>("MoonHalo") {
            let halo_opacity = ((night * 0.85 + twilight * 0.30)
                * horizon_fade
                * storm_clear
                * (0.15 + 0.85 * state.moon_illumination.clamp(0.0, 1.0)))
            .clamp(0.0, 1.0);
            let show_halo = show && halo_opacity > 0.02;
            halo.set_visible(show_halo);
            if show_halo {
                halo.set_position(moon_dir * (MOON_DIST_M + 150.0));
                if let Some(material) = halo.get_surface_override_material(0)
                    && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
                {
                    shader_mat.set_shader_parameter("opacity", &halo_opacity.to_variant());
                }
            } else {
                halo.set_visible(false);
            }
        }
        if !show {
            return;
        }
        let pos = moon_dir * MOON_DIST_M;
        let z_axis = -moon_dir;
        let x_axis = unit(Vector3::UP.cross(z_axis), Vector3::RIGHT);
        let y_ortho = unit(z_axis.cross(x_axis), Vector3::UP);
        moon.set_transform(Transform3D::new(
            Basis::from_cols(x_axis, y_ortho, z_axis),
            pos,
        ));
        let local_sun = unit(
            Vector3::new(
                sun_dir.dot(x_axis),
                sun_dir.dot(y_ortho),
                sun_dir.dot(z_axis),
            ),
            Vector3::new(0.68, 0.26, 0.68),
        );
        let daylight_blend = (1.0 - night).clamp(0.0, 1.0);
        if let Some(material) = moon.get_surface_override_material(0)
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("daylight_blend", &daylight_blend.to_variant());
            shader_mat.set_shader_parameter("sky_tint", &rgb(state.sky_zenith).to_variant());
            shader_mat.set_shader_parameter("sun_light_dir", &local_sun.to_variant());
        }
    }

    fn update_road(&mut self) {
        let Some(parent) = self.base().get_parent() else {
            return;
        };
        let wet = self.shown_wet.to_variant();
        let snow = self.shown_snow_cover.to_variant();
        let count = parent.get_child_count();
        for index in 0..count {
            let Some(child) = parent.get_child(index) else {
                continue;
            };
            let name = child.get_name().to_string();
            let is_road = name.starts_with("Road");
            let is_trail = name.starts_with("Trail");
            if !is_road && !is_trail {
                continue;
            }
            let Ok(mesh) = child.try_cast::<MeshInstance3D>() else {
                continue;
            };
            let Some(material) = mesh.get_surface_override_material(0) else {
                continue;
            };
            let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>() else {
                continue;
            };
            if is_road {
                let id = shader_mat.instance_id();
                if !self.patched_roads.contains(&id) {
                    patch_wetness(&mut shader_mat);
                    self.patched_roads.push(id);
                }
                shader_mat.set_shader_parameter("wetness", &wet);
            }
            shader_mat.set_shader_parameter("snow_cover", &snow);
        }
    }

    fn update_terrain_haze(&mut self, state: &AtmosphereState) {
        if let Some((prev_fog, prev_hor, prev_snow)) = self.last_haze
            && colors_close(prev_fog, state.fog_color)
            && colors_close(prev_hor, state.sky_horizon)
            && (prev_snow - self.shown_snow_cover).abs() < 0.002
        {
            return;
        }
        let Some(terrain) = child_as::<Node3D>(self.base().get_parent(), "Terrain") else {
            return;
        };
        let haze = rgb(state.fog_color).to_variant();
        let horizon = rgb(state.sky_horizon).to_variant();
        let snow_cover = self.shown_snow_cover.to_variant();
        let mut applied = false;
        let mut seen = Vec::new();
        let count = terrain.get_child_count();
        for index in 0..count {
            let Some(child) = terrain.get_child(index) else {
                continue;
            };
            if let Ok(mesh) = child.clone().try_cast::<MeshInstance3D>() {
                applied |= apply_haze_to_mesh(&mesh, &haze, &horizon, &snow_cover, &mut seen);
            } else if let Ok(group) = child.try_cast::<Node3D>() {
                let nested = group.get_child_count();
                for sub in 0..nested {
                    if let Some(sub_node) = group.get_child(sub)
                        && let Ok(mesh) = sub_node.try_cast::<MeshInstance3D>()
                    {
                        applied |=
                            apply_haze_to_mesh(&mesh, &haze, &horizon, &snow_cover, &mut seen);
                    }
                }
            }
        }
        if applied {
            self.last_haze = Some((state.fog_color, state.sky_horizon, self.shown_snow_cover));
        }
    }

    fn update_rainbow(&mut self, state: &AtmosphereState, forward: Vector3) {
        let Some(mut rainbow) = self.base().try_get_node_as::<MeshInstance3D>("Rainbow") else {
            return;
        };
        let opacity = self.shown_rainbow.clamp(0.0, 1.0);
        let show = opacity > 0.01;
        rainbow.set_visible(show);
        if !show {
            self.rainbow_dir = None;
            return;
        }
        let dir = match self.rainbow_dir {
            Some(saved) => saved,
            None => {
                let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
                let anti_horiz = unit(
                    Vector3::new(-sun_dir.x, 0.0, -sun_dir.z),
                    Vector3::new(0.7, 0.0, -0.7),
                );
                let fwd_horiz = unit(
                    Vector3::new(forward.x, 0.0, forward.z),
                    Vector3::new(0.0, 0.0, -1.0),
                );
                let chosen = if anti_horiz.dot(fwd_horiz) >= 0.65 {
                    anti_horiz
                } else {
                    let right = unit(Vector3::UP.cross(fwd_horiz), Vector3::RIGHT);
                    let side_sign = if anti_horiz.dot(right) >= 0.0 {
                        1.0
                    } else {
                        -1.0
                    };
                    unit(fwd_horiz + right * (0.20 * side_sign), fwd_horiz)
                };
                self.rainbow_dir = Some(chosen);
                chosen
            }
        };
        let apex_elev_deg = (30.0 - state.sun_elevation_deg * 0.35).clamp(14.0, 19.0);
        let apex_y = RAINBOW_DIST_M * apex_elev_deg.to_radians().tan();
        let center_y = apex_y - RAINBOW_PRIMARY_R_M;
        let pos = dir * RAINBOW_DIST_M + Vector3::new(0.0, center_y, 0.0);
        let z_axis = -dir;
        let y_axis = Vector3::UP;
        let x_axis = unit(y_axis.cross(z_axis), Vector3::RIGHT);
        rainbow.set_transform(Transform3D::new(
            Basis::from_cols(x_axis, y_axis, z_axis),
            pos,
        ));
        if let Some(material) = rainbow.get_surface_override_material(0)
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("sun_tint", &rgb(state.sun_color).to_variant());
        }
    }

    fn update_clouds(&mut self, state: &AtmosphereState, rider_pos: Vector3) {
        let sun_dir = if state.sun_energy <= 0.001 && state.moon_energy > 0.001 {
            celestial_direction(state.moon_elevation_deg, state.moon_azimuth_deg)
        } else {
            celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg)
        };
        let lit = rgb(state.cloud_lit).to_variant();
        let shadow = rgb(state.cloud_shadow).to_variant();
        let horizon = rgb(state.sky_horizon).to_variant();

        let (sun_tint, sun_scatter_strength) =
            if state.sun_energy <= 0.001 && state.moon_energy > 0.001 {
                (
                    Color::from_rgb(0.68, 0.80, 1.0),
                    0.28 * state.moon_illumination,
                )
            } else if state.sun_energy > 0.001 {
                let horizon_warmth = 1.0 - smoothstep(2.0, 22.0, state.sun_elevation_deg);
                let scatter =
                    (0.36 + 0.62 * horizon_warmth) * smoothstep(-3.0, 6.0, state.sun_elevation_deg);
                (rgb(state.sun_color), scatter)
            } else {
                (Color::from_rgb(1.0, 0.96, 0.88), 0.0)
            };

        let effective_wind = Vector2::new(
            rider_pos.x * 0.65 - self.cloud_wind_offset.x,
            rider_pos.z * 0.65 - self.cloud_wind_offset.y,
        );

        if let Some(mut clouds) = self.base().try_get_node_as::<MeshInstance3D>("Clouds") {
            let show = state.cloud_opacity > 0.02;
            clouds.set_visible(show);
            if show
                && let Some(material) = clouds.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("sun_dir", &sun_dir.to_variant());
                shader_mat.set_shader_parameter("lit_color", &lit);
                shader_mat.set_shader_parameter("shadow_color", &shadow);
                shader_mat.set_shader_parameter("horizon_color", &horizon);
                shader_mat.set_shader_parameter("sun_tint", &sun_tint.to_variant());
                shader_mat
                    .set_shader_parameter("coverage", &self.shown_cloud_coverage.to_variant());
                shader_mat
                    .set_shader_parameter("density_scale", &self.shown_cloud_density.to_variant());
                shader_mat.set_shader_parameter("opacity", &state.cloud_opacity.to_variant());
                shader_mat.set_shader_parameter(
                    "sun_scatter_strength",
                    &sun_scatter_strength.to_variant(),
                );
                shader_mat.set_shader_parameter("wind_offset", &effective_wind.to_variant());
                shader_mat.set_shader_parameter("morph_time", &self.cloud_time.to_variant());
                shader_mat.set_shader_parameter("cloud_seed", &self.cloud_seed.to_variant());
            }
        }

        if let Some(mut wisps) = self
            .base()
            .try_get_node_as::<MultiMeshInstance3D>("CloudWisps")
        {
            let show = state.valley_cloud_opacity > 0.35;
            wisps.set_visible(show);
            if show {
                wisps.set_rotation(Vector3::ZERO);
                update_valley_wisp_instances(
                    &mut wisps,
                    state,
                    rider_pos,
                    self.valley_wisp_deck_y,
                    self.cloud_wind_offset,
                );
                if let Some(material) = wisps.get_material_override()
                    && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
                {
                    shader_mat.set_shader_parameter("lit_color", &lit);
                    shader_mat.set_shader_parameter("shadow_color", &shadow);
                    shader_mat
                        .set_shader_parameter("opacity", &state.valley_cloud_opacity.to_variant());
                }
            }
        }
    }
}

fn apply_haze_to_mesh(
    mesh: &Gd<MeshInstance3D>,
    haze: &Variant,
    horizon: &Variant,
    snow_cover: &Variant,
    seen: &mut Vec<godot::obj::InstanceId>,
) -> bool {
    let Some(material) = mesh.get_surface_override_material(0) else {
        return false;
    };
    let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>() else {
        return false;
    };
    let id = shader_mat.instance_id();
    if seen.contains(&id) {
        return true;
    }
    seen.push(id);
    shader_mat.set_shader_parameter("haze_color", haze);
    shader_mat.set_shader_parameter("horizon_color", horizon);
    shader_mat.set_shader_parameter("snow_cover", snow_cover);
    true
}

fn build_rainbow() -> Gd<MeshInstance3D> {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Rainbow");
    node.set_mesh(&build_rainbow_mesh());
    node.set_surface_override_material(0, &rainbow_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(4_000.0);
    node.set_visible(false);
    node
}

fn build_rainbow_mesh() -> Gd<ArrayMesh> {
    let mut positions = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();
    let half_arc = 98.0_f32.to_radians();
    for step in 0..=RAINBOW_SEGMENTS {
        let v = step as f32 / RAINBOW_SEGMENTS as f32;
        let theta = -half_arc + v * (2.0 * half_arc);
        let sin_t = theta.sin();
        let cos_t = theta.cos();
        positions.push(Vector3::new(
            RAINBOW_INNER_R_M * sin_t,
            RAINBOW_INNER_R_M * cos_t,
            0.0,
        ));
        uvs.push(Vector2::new(0.0, v));
        positions.push(Vector3::new(
            RAINBOW_OUTER_R_M * sin_t,
            RAINBOW_OUTER_R_M * cos_t,
            0.0,
        ));
        uvs.push(Vector2::new(1.0, v));
        if step < RAINBOW_SEGMENTS {
            let base = (step * 2) as i32;
            indices.push(base);
            indices.push(base + 1);
            indices.push(base + 2);
            indices.push(base + 1);
            indices.push(base + 3);
            indices.push(base + 2);
        }
    }
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn rainbow_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(RAINBOW_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn post_rain_envelope(elapsed: Option<f32>) -> f32 {
    let Some(t) = elapsed else {
        return 0.0;
    };
    if t <= 0.0 || t >= POST_RAIN_TOTAL_S {
        return 0.0;
    }
    if t < POST_RAIN_FADE_IN_S {
        let u = (t / POST_RAIN_FADE_IN_S).clamp(0.0, 1.0);
        u * u * (3.0 - 2.0 * u)
    } else if t < POST_RAIN_FADE_IN_S + POST_RAIN_HOLD_S {
        1.0
    } else {
        let u =
            ((t - POST_RAIN_FADE_IN_S - POST_RAIN_HOLD_S) / POST_RAIN_FADE_OUT_S).clamp(0.0, 1.0);
        1.0 - u * u * (3.0 - 2.0 * u)
    }
}

fn build_cloud_dome() -> Gd<MeshInstance3D> {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Clouds");
    node.set_mesh(&build_cloud_dome_mesh());
    node.set_surface_override_material(0, &volumetric_cloud_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(16_000.0);
    node
}

fn build_cloud_dome_mesh() -> Gd<ArrayMesh> {
    let elev_min = -4.0_f32.to_radians();
    let elev_max = std::f32::consts::FRAC_PI_2;
    let radius = CLOUD_DOME_RADIUS_M;

    let mut positions = PackedVector3Array::new();
    let mut indices = PackedInt32Array::new();

    let azimuth_count = CLOUD_AZIMUTH_SEGS + 1;
    let ring_count = CLOUD_ELEV_RINGS + 1;

    for ring in 0..ring_count {
        let t = ring as f32 / CLOUD_ELEV_RINGS as f32;
        let elev = elev_min + t * (elev_max - elev_min);
        let cos_e = elev.cos();
        let sin_e = elev.sin();
        for seg in 0..azimuth_count {
            let azim = seg as f32 / CLOUD_AZIMUTH_SEGS as f32 * std::f32::consts::TAU;
            let cos_a = azim.cos();
            let sin_a = azim.sin();
            positions.push(Vector3::new(
                radius * cos_e * sin_a,
                radius * sin_e,
                radius * cos_e * cos_a,
            ));
        }
    }

    for ring in 0..CLOUD_ELEV_RINGS {
        for seg in 0..CLOUD_AZIMUTH_SEGS {
            let current = (ring * azimuth_count + seg) as i32;
            let next = (ring * azimuth_count + seg + 1) as i32;
            let below = ((ring + 1) * azimuth_count + seg) as i32;
            let below_next = ((ring + 1) * azimuth_count + seg + 1) as i32;
            indices.push(current);
            indices.push(below);
            indices.push(next);
            indices.push(next);
            indices.push(below);
            indices.push(below_next);
        }
    }

    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn volumetric_cloud_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(VOLUMETRIC_CLOUD_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(0);
    material
}

fn wrap_wisp_offset(offset: f32, span: f32) -> f32 {
    let half = span * 0.5;
    ((offset + half).rem_euclid(span)) - half
}

fn update_valley_wisp_instances(
    wisps: &mut Gd<MultiMeshInstance3D>,
    state: &AtmosphereState,
    rider_pos: Vector3,
    valley_wisp_deck_y: f32,
    cloud_wind_offset: Vector2,
) {
    let Some(mut multi) = wisps.get_multimesh() else {
        return;
    };
    let drift = cloud_wind_offset * 0.55;
    let wind = Vector2::new(state.cloud_wind_mps[0], state.cloud_wind_mps[1]);
    let wind_len = wind.length();
    let wind_dir = if wind_len > 0.01 {
        wind / wind_len
    } else {
        Vector2::new(1.0, 0.0)
    };
    let base_yaw = wind_dir.x.atan2(wind_dir.y) + std::f32::consts::FRAC_PI_2;
    let heavy_fog = state.valley_cloud_opacity > 0.5;
    let min_clearance = if heavy_fog { 900.0 } else { 1_650.0 };
    let half_box = WISP_BOX_M * 0.5;

    for index in 0..WISP_COUNT {
        let seed_x = hash01(index.wrapping_add(211));
        let seed_z = hash01(index.wrapping_add(227));
        let mut local_x = wrap_wisp_offset(seed_x * WISP_BOX_M - half_box + drift.x, WISP_BOX_M);
        let mut local_z = wrap_wisp_offset(seed_z * WISP_BOX_M - half_box + drift.y, WISP_BOX_M);
        let planar_dist = (local_x * local_x + local_z * local_z).sqrt();
        if planar_dist < min_clearance && planar_dist > 0.01 {
            let push = min_clearance / planar_dist;
            local_x *= push;
            local_z *= push;
        }
        let y_jitter = (hash01(index.wrapping_add(241)) - 0.5) * 50.0;
        let y = valley_wisp_deck_y - rider_pos.y + y_jitter;

        let width = 460.0 + hash01(index.wrapping_add(257)) * 340.0;
        let tall = 70.0 + hash01(index.wrapping_add(271)) * 40.0;
        let depth = 160.0 + hash01(index.wrapping_add(283)) * 110.0;
        let yaw = base_yaw + (hash01(index.wrapping_add(301)) - 0.5) * 0.35;
        let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, yaw, 0.0))
            * Basis::from_scale(Vector3::new(width, tall, depth));
        multi.set_instance_transform(
            index as i32,
            Transform3D::new(basis, Vector3::new(local_x, y, local_z)),
        );
    }
}

fn build_wisp_ring() -> Gd<MultiMeshInstance3D> {
    let mesh = build_wisp_mesh();
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(&mesh.upcast::<Mesh>());
    multi.set_instance_count(WISP_COUNT as i32);

    for index in 0..WISP_COUNT {
        let frac = index as f32 / WISP_COUNT as f32;
        let angle =
            frac * std::f32::consts::TAU + 0.35 + (hash01(index.wrapping_add(211)) - 0.5) * 0.3;
        let radius = 1_850.0 + hash01(index.wrapping_add(227)) * 1_350.0;
        let height = -25.0 + hash01(index.wrapping_add(241)) * 50.0;
        let pos = Vector3::new(angle.sin() * radius, height, angle.cos() * radius);

        let width = 460.0 + hash01(index.wrapping_add(257)) * 340.0;
        let tall = 70.0 + hash01(index.wrapping_add(271)) * 40.0;
        let depth = 160.0 + hash01(index.wrapping_add(283)) * 110.0;
        let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, angle, 0.0))
            * Basis::from_scale(Vector3::new(width, tall, depth));
        multi.set_instance_transform(index as i32, Transform3D::new(basis, pos));
    }

    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name("CloudWisps");
    node.set_multimesh(&multi);
    node.set_material_override(&wisp_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(5_000.0);
    node
}

/// Thin elongated faceted cloud band for distant valley wisps.
fn build_wisp_mesh() -> Gd<ArrayMesh> {
    let base = [
        (Vector3::new(-0.55, 0.0, 0.0), 0.15_f32),
        (Vector3::new(-0.18, 0.0, -0.14), 0.25),
        (Vector3::new(0.22, 0.0, -0.12), 0.25),
        (Vector3::new(0.55, 0.0, 0.0), 0.15),
        (Vector3::new(0.20, 0.0, 0.14), 0.25),
        (Vector3::new(-0.20, 0.0, 0.14), 0.25),
    ];
    let apex = (Vector3::new(0.0, 0.065, 0.0), 0.95_f32);
    let bottom = (Vector3::new(0.0, -0.015, 0.0), 0.05_f32);
    let center = Vector3::new(0.0, 0.02, 0.0);

    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut colors = PackedColorArray::new();
    for i in 0..base.len() {
        let next = (i + 1) % base.len();
        push_outward_tri(
            &mut positions,
            &mut normals,
            &mut colors,
            apex,
            base[i],
            base[next],
            center,
        );
        push_outward_tri(
            &mut positions,
            &mut normals,
            &mut colors,
            bottom,
            base[next],
            base[i],
            center,
        );
    }
    upload_cloud_arrays(positions, normals, colors)
}

fn push_outward_tri(
    positions: &mut PackedVector3Array,
    normals: &mut PackedVector3Array,
    colors: &mut PackedColorArray,
    a: (Vector3, f32),
    mut b: (Vector3, f32),
    mut c: (Vector3, f32),
    center: Vector3,
) {
    let centroid = (a.0 + b.0 + c.0) / 3.0;
    let mut normal = (c.0 - a.0).cross(b.0 - a.0);
    if normal.dot(centroid - center) < 0.0 {
        std::mem::swap(&mut b, &mut c);
        normal = -normal;
    }
    let normal = unit(normal, Vector3::UP);
    for (pos, shade) in [a, b, c] {
        positions.push(pos);
        normals.push(normal);
        colors.push(Color::from_rgba(shade, shade, shade, 1.0));
    }
}

fn upload_cloud_arrays(
    positions: PackedVector3Array,
    normals: PackedVector3Array,
    colors: PackedColorArray,
) -> Gd<ArrayMesh> {
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    arrays.set(ArrayType::COLOR.ord() as usize, &colors.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn wisp_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(WISP_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn celestial_direction(elevation_deg: f32, azimuth_deg: f32) -> Vector3 {
    let elev = elevation_deg.to_radians();
    let azim = azimuth_deg.to_radians();
    unit(
        Vector3::new(elev.cos() * azim.sin(), elev.sin(), elev.cos() * azim.cos()),
        Vector3::new(0.45, 0.56, 0.69),
    )
}

fn colors_close(a: [f32; 3], b: [f32; 3]) -> bool {
    (a[0] - b[0]).abs() < 0.002 && (a[1] - b[1]).abs() < 0.002 && (a[2] - b[2]).abs() < 0.002
}

fn paint_sky(sky: &mut Gd<ProceduralSkyMaterial>, state: &AtmosphereState) {
    sky.set_sky_top_color(rgb(state.sky_zenith));
    sky.set_sky_horizon_color(rgb(state.sky_horizon));
    sky.set_ground_horizon_color(rgb(state.sky_ground));
    sky.set_ground_bottom_color(rgb(state.ground_bottom));
    sky.set_sky_curve(state.sky_curve);
    sky.set_energy_multiplier(state.sky_energy);
}

fn patch_wetness(material: &mut Gd<ShaderMaterial>) {
    let Some(mut shader) = material.get_shader() else {
        return;
    };
    let code = shader.get_code().to_string();
    if code.contains("uniform float wetness") {
        return;
    }
    let patched = code
        .replacen(
            "uniform float textured = 0.0;",
            "uniform float textured = 0.0;\nuniform float wetness = 0.0;",
            1,
        )
        .replacen(
            "ALBEDO = mix(surface, paint, mark);",
            "ALBEDO = mix(surface, paint, mark);\n    ALBEDO = mix(ALBEDO, ALBEDO * vec3(0.55, 0.58, 0.62), wetness * (1.0 - verge));",
            1,
        )
        .replacen(
            "ROUGHNESS = mix(0.88, 0.96, shoulder);",
            "ROUGHNESS = mix(mix(0.88, 0.96, shoulder), 0.32, wetness * (1.0 - shoulder));",
            1,
        );
    shader.set_code(patched.as_str());
}

fn build_sun_disc() -> Gd<MeshInstance3D> {
    let mut disc = MeshInstance3D::new_alloc();
    disc.set_name("SunDisc");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(SUN_DISC_SIZE_M, SUN_DISC_SIZE_M));
    disc.set_mesh(&quad);
    disc.set_surface_override_material(0, &sun_disc_shader_material().upcast::<Material>());
    disc.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    disc.set_extra_cull_margin(16_000.0);
    disc.set_visible(false);
    disc
}

fn build_sun_halo() -> Gd<MeshInstance3D> {
    let mut halo = MeshInstance3D::new_alloc();
    halo.set_name("SunHalo");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(SUN_HALO_SIZE_M, SUN_HALO_SIZE_M));
    halo.set_mesh(&quad);
    halo.set_surface_override_material(0, &sun_halo_shader_material().upcast::<Material>());
    halo.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    halo.set_extra_cull_margin(16_000.0);
    halo.set_visible(false);
    halo
}

fn sun_disc_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(SUN_DISC_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-2);
    material
}

fn sun_halo_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(SUN_HALO_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-3);
    material
}

fn build_starfield() -> Gd<MultiMeshInstance3D> {
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(1.0, 1.0));
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_use_colors(true);
    multi.set_mesh(&quad.upcast::<Mesh>());
    multi.set_instance_count(STAR_COUNT as i32);

    let golden = std::f32::consts::PI * (3.0 - 5.0_f32.sqrt());
    for index in 0..STAR_COUNT {
        let fi = index as f32;
        let y = 1.0 - (fi + 0.5) / STAR_COUNT as f32 * 2.0;
        let ring = (1.0 - y * y).max(0.0).sqrt();
        let theta = golden * fi + (hash01(index.wrapping_add(19)) - 0.5) * 0.38;
        let dir = unit(
            Vector3::new(ring * theta.cos(), y, ring * theta.sin()),
            Vector3::UP,
        );
        let mut scale = 70.0 + hash01(index.wrapping_add(37)) * 95.0;
        if hash01(index.wrapping_add(3)) > 0.93 {
            scale = 165.0 + hash01(index.wrapping_add(41)) * 30.0;
        }
        let basis = Basis::from_scale(Vector3::new(scale, scale, scale));
        multi.set_instance_transform(index as i32, Transform3D::new(basis, dir * STAR_DIST_M));

        let hue = hash01(index.wrapping_add(5));
        let (r, g, b) = if hue < 0.55 {
            (0.98, 0.97, 0.94)
        } else if hue < 0.82 {
            (0.88, 0.92, 1.0)
        } else {
            (1.0, 0.92, 0.78)
        };
        let twinkle_seed = 0.2 + hash01(index.wrapping_add(11)) * 0.8;
        multi.set_instance_color(index as i32, Color::from_rgba(r, g, b, twinkle_seed));
    }

    let mut stars = MultiMeshInstance3D::new_alloc();
    stars.set_name("Stars");
    stars.set_multimesh(&multi);
    let mut star_mat = star_shader_material();
    star_mat.set_render_priority(-4);
    stars.set_material_override(&star_mat.upcast::<Material>());
    stars.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    stars.set_extra_cull_margin(16_000.0);
    stars.set_visible(false);
    stars
}

fn star_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(STAR_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn build_moon() -> Gd<MeshInstance3D> {
    let mut moon = MeshInstance3D::new_alloc();
    moon.set_name("Moon");
    let mut sphere = SphereMesh::new_gd();
    sphere.set_radius(MOON_RADIUS_M);
    sphere.set_height(MOON_RADIUS_M * 2.0);
    sphere.set_radial_segments(48);
    sphere.set_rings(24);
    moon.set_mesh(&sphere);
    moon.set_surface_override_material(0, &moon_shader_material().upcast::<Material>());
    moon.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    moon.set_extra_cull_margin(16_000.0);
    moon.set_visible(false);
    moon
}

fn build_moon_halo() -> Gd<MeshInstance3D> {
    let mut halo = MeshInstance3D::new_alloc();
    halo.set_name("MoonHalo");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(MOON_HALO_SIZE_M, MOON_HALO_SIZE_M));
    halo.set_mesh(&quad);
    halo.set_surface_override_material(0, &moon_halo_shader_material().upcast::<Material>());
    halo.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    halo.set_extra_cull_margin(16_000.0);
    halo.set_visible(false);
    halo
}

fn moon_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(MOON_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-1);
    material
}

fn moon_halo_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(MOON_HALO_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-2);
    material
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn precip_shader_material() -> Gd<ShaderMaterial> {
    let mut shader = Shader::new_gd();
    shader.set_code(PRECIP_SHADER);
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn hash01(index: u32) -> f32 {
    let mut value = index.wrapping_mul(747796405).wrapping_add(2_891_336_453);
    value = (value >> 16) ^ value;
    (value % 10_000) as f32 / 10_000.0
}

fn unit(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

fn rgb(color: [f32; 3]) -> Color {
    Color::from_rgb(color[0], color[1], color[2])
}

fn parse_weather(name: &str) -> Weather {
    match name {
        "auto" => Weather::Auto,
        "clear" | "sunny" => Weather::Clear,
        "light-clouds" | "light" => Weather::LightClouds,
        "cloudy" | "medium-clouds" | "medium" => Weather::Cloudy,
        "heavy-clouds" | "heavy" | "overcast" => Weather::HeavyClouds,
        "rain" => Weather::Rain,
        "snow" => Weather::Snow,
        "fog" => Weather::Fog,
        _ => Weather::Clear,
    }
}

fn child_as<T>(parent: Option<Gd<Node>>, name: &str) -> Option<Gd<T>>
where
    T: GodotClass + Inherits<Node>,
{
    let parent = parent?;
    let node = parent.get_node_or_null(name)?;
    node.try_cast::<T>().ok()
}
