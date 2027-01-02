// Shared distance haze and ridge mist for road and trail shaders, matching terrain.gdshader.

uniform vec3 haze_color : source_color = vec3(0.48, 0.60, 0.69);
uniform vec3 horizon_color : source_color = vec3(0.62, 0.73, 0.78);
uniform float ridge_haze_start = 240.0;
uniform float ridge_haze_strength = 0.0;
uniform float haze_start = 100000.0;
uniform float haze_end = 200000.0;

void apply_road_haze(
    float dist,
    float world_y,
    float cam_y,
    inout vec3 albedo,
    inout float roughness,
    inout float specular
) {
    if (haze_start >= 100000.0) {
        return;
    }
    float ridge_end = max(ridge_haze_start + 1.0, 2000.0);
    float ridge_t = smoothstep(ridge_haze_start, ridge_end, dist);
    float far_t = smoothstep(haze_start, max(haze_start + 1.0, haze_end), dist);
    float valley_drop = clamp((cam_y - world_y) / 280.0, 0.0, 1.0);
    float valley_start = ridge_haze_start * 0.85;
    float valley_mist = valley_drop * smoothstep(valley_start, max(valley_start + 1.0, haze_start), dist) * 0.22
        + valley_drop * far_t * 0.16;
    float mist_t = clamp(ridge_t * ridge_haze_strength + valley_mist, 0.0, 0.78);
    vec3 mist_col = mix(haze_color, horizon_color, clamp(valley_drop * 0.45 + far_t * 0.35, 0.0, 1.0));
    vec3 graded = mix(albedo, mist_col, mist_t);
    float horizon_t = clamp(far_t + valley_drop * far_t * 0.12, 0.0, 1.0);
    albedo = mix(graded, horizon_color, horizon_t);
    float haze_t = clamp(1.0 - (1.0 - mist_t) * (1.0 - horizon_t), 0.0, 1.0);
    roughness = mix(roughness, 0.98, haze_t);
    specular *= 1.0 - haze_t;
}
