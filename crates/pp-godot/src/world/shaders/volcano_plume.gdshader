shader_type spatial;
render_mode cull_disabled, blend_mix, depth_draw_opaque, unshaded;
void fragment() {
    float band = fract(UV.y - TIME * 0.08);
    float puff = smoothstep(0.15, 0.7, band);
    ALBEDO = mix(vec3(0.18, 0.16, 0.15), vec3(0.45, 0.40, 0.36), puff);
    ALPHA = (1.0 - UV.y) * 0.45;
}