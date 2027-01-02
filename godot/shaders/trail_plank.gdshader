shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

#include "res://shaders/road_haze.gdshaderinc"

varying vec3 world_pos;
varying float cam_y;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

void vertex() {
    world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
    cam_y = INV_VIEW_MATRIX[3].y;
}

void fragment() {
    float plank = step(0.5, fract(UV.y * 0.45));
    float grain = hash(floor(vec2(UV.x * 30.0, UV.y * 2.0)));
    vec3 wood = mix(vec3(0.40, 0.29, 0.17), vec3(0.48, 0.36, 0.22), grain);
    wood = mix(wood, vec3(0.34, 0.25, 0.15), plank * 0.12);
    float rough = 0.90;
    if (haze_start < 100000.0) {
        float spec = 0.5;
        apply_road_haze(length(VERTEX), world_pos.y, cam_y, wood, rough, spec);
        SPECULAR = spec;
    }
    ALBEDO = wood;
    ROUGHNESS = rough;
}