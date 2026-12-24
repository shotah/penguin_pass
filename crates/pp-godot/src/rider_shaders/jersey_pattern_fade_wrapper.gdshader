shader_type spatial;
render_mode blend_mix, cull_back;

uniform vec3 primary_color : source_color;
uniform vec3 secondary_color : source_color;
uniform vec3 accent_color : source_color;
uniform int pattern_id = 0;
uniform float roughness = 0.82;
uniform float alpha = 1.0;

void fragment() {
