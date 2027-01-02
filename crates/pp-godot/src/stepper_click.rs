//! Map a row-panel click onto stepper `◀` / `▶` when the value column shows arrows.

use godot::classes::{Label, PanelContainer};
use godot::prelude::*;
use pp_view::menu::Command;
use pp_view::stepper_pointer::{
    self, ARROW_EDGE_PAD_PX, StepperHitTest, StepperMetrics, StepperPointerHit,
};

pub(crate) fn stepper_command_for_row_click(
    panel: &Gd<PanelContainer>,
    value: &Gd<Label>,
    panel_local_click: Vector2,
    row_height: f32,
) -> Option<Command> {
    if !value.is_visible() {
        return None;
    }
    let text = value.get_text().to_string();
    if !stepper_pointer::is_stepper_display(&text) {
        return None;
    }
    let value_rect = value_rect_in_panel(panel, value);
    let click_x = panel_local_click.x - value_rect.position.x;
    let click_y = panel_local_click.y - value_rect.position.y;
    if click_x < 0.0 || click_y < 0.0 || click_x > value_rect.size.x || click_y > value_rect.size.y
    {
        return None;
    }
    let metrics = stepper_metrics(value, &text)?;
    let hit = stepper_pointer::stepper_pointer_hit(
        &text,
        click_x,
        click_y,
        &StepperHitTest {
            label_width: value_rect.size.x,
            label_height: value_rect.size.y,
            row_height,
            edge_pad: ARROW_EDGE_PAD_PX,
            metrics,
        },
    );
    match hit {
        StepperPointerHit::Left => Some(Command::Left),
        StepperPointerHit::Right => Some(Command::Right),
        StepperPointerHit::Other => None,
    }
}

fn value_rect_in_panel(panel: &Gd<PanelContainer>, value: &Gd<Label>) -> Rect2 {
    let panel_global = panel.get_global_rect();
    let value_global = value.get_global_rect();
    Rect2::new(
        value_global.position - panel_global.position,
        value_global.size,
    )
}

fn stepper_metrics(value: &Gd<Label>, text: &str) -> Option<StepperMetrics> {
    Some(StepperMetrics {
        full_width: label_string_width(value, text)?,
        left_glyph_width: label_string_width(value, "◀")?,
        right_glyph_width: label_string_width(value, "▶")?,
    })
}

fn label_string_width(label: &Gd<Label>, text: &str) -> Option<f32> {
    let font = label.get_theme_font(&StringName::from("font"))?;
    let size = label.get_theme_font_size(&StringName::from("font_size"));
    Some(font.get_string_size_ex(text).font_size(size).done().x)
}
