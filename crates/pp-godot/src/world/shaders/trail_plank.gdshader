shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

void fragment() {
    float plank = step(0.5, fract(UV.y * 0.45));
    float grain = hash(floor(vec2(UV.x * 30.0, UV.y * 2.0)));
    vec3 wood = mix(vec3(0.40, 0.29, 0.17), vec3(0.48, 0.36, 0.22), grain);
    wood = mix(wood, vec3(0.34, 0.25, 0.15), plank * 0.12);
    ALBEDO = wood;
    ROUGHNESS = 0.90;
}