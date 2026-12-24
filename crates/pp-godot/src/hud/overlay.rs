//! Under-HUD active-boost periphery overlay.

use godot::classes::control::{LayoutPreset, MouseFilter};
use godot::classes::{ColorRect, Material, Shader, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;

const BOOST_OVERLAY_SHADER: &str = include_str!("boost_overlay.gdshader");

/// Build the boost overlay node pair. The HUD layer parents it behind the console.
pub(crate) fn make_boost_overlay() -> (Gd<ColorRect>, Gd<ShaderMaterial>) {
    let mut boost_shader = Shader::new_gd();
    boost_shader.set_code(BOOST_OVERLAY_SHADER);
    let mut boost_mat = ShaderMaterial::new_gd();
    boost_mat.set_shader(&boost_shader);

    let mut overlay = ColorRect::new_alloc();
    overlay.set_name("BoostOverlay");
    overlay.set_anchors_preset(LayoutPreset::FULL_RECT);
    overlay.set_mouse_filter(MouseFilter::IGNORE);
    overlay.set_color(Color::WHITE);
    overlay.set_material(&boost_mat.clone().upcast::<Material>());
    overlay.set_visible(false);
    (overlay, boost_mat)
}
