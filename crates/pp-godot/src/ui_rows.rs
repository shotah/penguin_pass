//! Shared panel, scroll, row-label, and focus paint for settings and shell menus.
//!
//! [`settings_row`] matches [`crate::menu::RideMenu`]. [`shell_row`] matches
//! [`crate::screens::Screens`]. View row types (`ShellRow`, together rows)
//! stay in `pp-view`.

use godot::builtin::Side;
use godot::classes::control::{FocusMode, MouseFilter, SizeFlags};
use godot::classes::scroll_container::ScrollMode;
use godot::classes::text_server::OverrunBehavior;
use godot::classes::{
    Button, Control, Label, PanelContainer, ScrollContainer, StyleBoxEmpty, StyleBoxFlat,
    VBoxContainer,
};
use godot::global::HorizontalAlignment;
use godot::obj::Gd;
use godot::prelude::*;

use crate::ui_style::{self, Role, Surface};

/// Close control hit target, in design pixels.
pub const CLOSE_SIZE: f32 = 40.0;

/// Pointer close control. Same action as Back.
#[must_use]
pub fn close_button(name: &str) -> Gd<Button> {
    let mut button = Button::new_alloc();
    button.set_name(name);
    button.set_text("×");
    button.set_custom_minimum_size(Vector2::new(CLOSE_SIZE, CLOSE_SIZE));
    button.set_focus_mode(FocusMode::NONE);
    button.set_mouse_filter(MouseFilter::STOP);
    style_close_button(&mut button);
    button
}

fn style_close_button(button: &mut Gd<Button>) {
    let mut idle = StyleBoxFlat::new_gd();
    idle.set_bg_color(ui_style::with_alpha(ui_style::INK, 0.0));
    idle.set_corner_radius_all(10);
    let mut hover = idle.clone();
    hover.set_bg_color(ui_style::with_alpha(ui_style::SNOW, 0.12));
    button.add_theme_stylebox_override("normal", &idle);
    button.add_theme_stylebox_override("hover", &hover);
    button.add_theme_stylebox_override("pressed", &hover);
    button.add_theme_stylebox_override("focus", &idle);
    button.add_theme_font_override("font", &ui_style::font_text(ui_style::Weight::SemiBold));
    button.add_theme_font_size_override("font_size", ui_style::size::ROW);
    button.add_theme_color_override("font_color", ui_style::MIST);
    button.add_theme_color_override("font_hover_color", ui_style::SNOW);
    button.add_theme_color_override("font_pressed_color", ui_style::SNOW);
    button.add_theme_color_override("font_focus_color", ui_style::MIST);
}

/// Place the close control at the top-right of `rect`, inset 8 px.
pub fn place_close(button: &mut Gd<Button>, rect_pos: Vector2, rect_size: Vector2) {
    let x = rect_pos.x + rect_size.x - 8.0 - CLOSE_SIZE;
    let y = rect_pos.y + 8.0;
    button.set_position(Vector2::new(x, y));
    button.set_size(Vector2::new(CLOSE_SIZE, CLOSE_SIZE));
    button.set_visible(true);
}

/// Width of the accordion arrow slot.
pub const DISCLOSURE_SLOT: f32 = 16.0;
/// Accordion arrow size. The 18 px floor, smaller than the 32 px title item.
pub const DISCLOSURE_PX: i32 = ui_style::size::MIN;
/// Extra left inset on an accordion child.
pub const DISCLOSURE_INDENT: f32 = 24.0;

/// Collapsed `▶`, expanded `▼`. The game font falls back for these marks,
/// the same path the stepper arrows already use.
#[must_use]
pub fn disclosure_glyph(open: bool) -> &'static str {
    if open { "▼" } else { "▶" }
}

/// Arrow label for an accordion parent.
#[must_use]
pub fn disclosure_label(name: &str) -> Gd<Label> {
    let mut label = ui_style::label("", Role::MenuItem);
    label.set_name(name);
    label.add_theme_font_size_override("font_size", DISCLOSURE_PX);
    label.set_custom_minimum_size(Vector2::new(DISCLOSURE_SLOT, 0.0));
    label.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
    label.set_v_size_flags(SizeFlags::SHRINK_CENTER);
    label.set_horizontal_alignment(HorizontalAlignment::CENTER);
    label.set_visible(false);
    label
}

/// Paint or hide the accordion arrow. `reserve` keeps a blank 16 px column so
/// title labels line up.
pub fn paint_disclosure(
    label: &mut Gd<Label>,
    disclosure: Option<bool>,
    focused: bool,
    outline: i32,
    reserve: bool,
) {
    if let Some(open) = disclosure {
        label.set_text(disclosure_glyph(open));
        label.set_visible(true);
        label.add_theme_font_size_override("font_size", DISCLOSURE_PX);
        label.set_custom_minimum_size(Vector2::new(DISCLOSURE_SLOT, 0.0));
        label.add_theme_color_override(
            "font_color",
            if focused {
                ui_style::INK
            } else {
                ui_style::SNOW
            },
        );
        label.add_theme_color_override("font_outline_color", ui_style::INK);
        // A 6 px title outline swallows an 18 px mark. Keep a thin halo.
        label.add_theme_constant_override("outline_size", outline.min(3));
    } else {
        label.set_text("");
        label.set_visible(reserve);
        label.set_custom_minimum_size(Vector2::new(
            if reserve { DISCLOSURE_SLOT } else { 0.0 },
            0.0,
        ));
    }
}

/// Menu or dialog card surface with the standard panel inset.
#[must_use]
pub fn overlay_surface(kind: Surface) -> Gd<StyleBoxFlat> {
    let mut style = ui_style::surface(kind);
    ui_style::pad_box(
        &mut style,
        ui_style::space::PANEL as f32,
        ui_style::space::PANEL as f32,
    );
    style
}

/// Apply a padded menu or dialog surface to a panel.
pub fn style_overlay_panel(panel: &mut Gd<PanelContainer>, kind: Surface) {
    panel.add_theme_stylebox_override("panel", &overlay_surface(kind));
}

/// Settings overlay row list.
pub mod settings_row {
    use super::*;

    /// Row band height on settings pages.
    pub const ROW_HEIGHT: f32 = 48.0;
    /// Section header band height.
    pub const HEADER_HEIGHT: f32 = 32.0;
    /// Gap between rows in the settings scroller.
    pub const LIST_SEPARATION: i32 = 2;
    /// Gap between the label and the value inside a row.
    pub const INNER_SEPARATION: i32 = 8;

    const PAD_LEFT: f32 = ui_style::space::ROW as f32;
    const PAD_RIGHT: f32 = 16.0;
    const PAD_BOTTOM: f32 = 4.0;

    /// Vertical scroll for the settings row list.
    #[must_use]
    pub fn row_scroll() -> (Gd<ScrollContainer>, Gd<VBoxContainer>) {
        let mut scroll = ScrollContainer::new_alloc();
        scroll.set_name("RowScroll");
        scroll.set_h_size_flags(SizeFlags::EXPAND_FILL);
        scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
        scroll.set_horizontal_scroll_mode(ScrollMode::SHOW_NEVER);
        scroll.set_follow_focus(false);
        let mut list = VBoxContainer::new_alloc();
        list.set_name("RowList");
        list.add_theme_constant_override("separation", LIST_SEPARATION);
        list.set_h_size_flags(SizeFlags::EXPAND_FILL);
        list.set_mouse_filter(MouseFilter::PASS);
        scroll.add_child(&list);
        (scroll, list)
    }

    /// Unfocused settings row: extra right inset clears the scrollbar.
    #[must_use]
    pub fn idle_style() -> Gd<StyleBoxEmpty> {
        idle_style_indent(false)
    }

    /// Unfocused settings row, indented when it sits under an open header.
    #[must_use]
    pub fn idle_style_indent(indent: bool) -> Gd<StyleBoxEmpty> {
        let left = if indent {
            PAD_LEFT + super::DISCLOSURE_INDENT
        } else {
            PAD_LEFT
        };
        empty_padded(left, PAD_RIGHT, 4.0, PAD_BOTTOM)
    }

    /// Section header row. The first header sits flush; later ones breathe.
    #[must_use]
    pub fn header_style(index: usize) -> Gd<StyleBoxEmpty> {
        let top = if index == 0 { 0.0 } else { 10.0 };
        empty_padded(PAD_LEFT, PAD_RIGHT, top, PAD_BOTTOM)
    }

    /// Focused settings row: shared focus fill plus the settings inset.
    #[must_use]
    pub fn focused_style() -> Gd<StyleBoxFlat> {
        focused_style_indent(false)
    }

    /// Focused settings row, indented when it sits under an open header.
    #[must_use]
    pub fn focused_style_indent(indent: bool) -> Gd<StyleBoxFlat> {
        let mut style = ui_style::focus_style();
        let left = if indent {
            PAD_LEFT + super::DISCLOSURE_INDENT
        } else {
            PAD_LEFT
        };
        pad_flat_margins(&mut style, left, PAD_RIGHT, 4.0, PAD_BOTTOM);
        style
    }

    /// Paint the panel style for one settings row.
    pub fn apply_panel_style(
        panel: &mut Gd<PanelContainer>,
        focused: bool,
        header_index: Option<usize>,
    ) {
        apply_panel_style_indent(panel, focused, header_index, false);
    }

    /// Paint the panel style for one settings row, with optional child indent.
    pub fn apply_panel_style_indent(
        panel: &mut Gd<PanelContainer>,
        focused: bool,
        header_index: Option<usize>,
        indent: bool,
    ) {
        let style: Gd<godot::classes::StyleBox> = if let Some(index) = header_index {
            if focused {
                focused_style_indent(false).upcast()
            } else {
                header_style(index).upcast()
            }
        } else if focused {
            focused_style_indent(indent).upcast()
        } else {
            idle_style_indent(indent).upcast()
        };
        panel.add_theme_stylebox_override("panel", &style);
    }

    /// Primary label on the left of a settings row.
    #[must_use]
    pub fn primary_label(name: &str) -> Gd<Label> {
        let mut label = ui_style::label("", Role::Row);
        label.set_name(name);
        label.set_h_size_flags(SizeFlags::EXPAND_FILL);
        label.set_v_size_flags(SizeFlags::SHRINK_CENTER);
        label.set_clip_text(true);
        label.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
        label
    }

    /// Value column on the right of a settings row.
    #[must_use]
    pub fn value_label(name: &str) -> Gd<Label> {
        let mut label = ui_style::label("", Role::ListValue);
        label.set_name(name);
        label.set_h_size_flags(SizeFlags::SHRINK_END);
        label.set_v_size_flags(SizeFlags::SHRINK_CENTER);
        label.set_horizontal_alignment(HorizontalAlignment::RIGHT);
        label.set_visible(false);
        label
    }

    /// Row panel shell used on every settings line.
    #[must_use]
    pub fn row_panel(name: &str) -> Gd<PanelContainer> {
        let mut panel = PanelContainer::new_alloc();
        panel.set_name(name);
        panel.set_custom_minimum_size(Vector2::new(0.0, ROW_HEIGHT));
        panel.set_h_size_flags(SizeFlags::EXPAND_FILL);
        panel.set_focus_mode(FocusMode::NONE);
        panel.set_mouse_filter(MouseFilter::PASS);
        panel.add_theme_stylebox_override("panel", &idle_style());
        panel
    }
}

/// Title, pause, course list, and confirm row list.
pub mod shell_row {
    use super::*;

    /// Row band height on shell menus.
    pub const ROW_HEIGHT: f32 = 44.0;

    const PAD_SIDE: f32 = ui_style::space::ROW as f32;
    const PAD_VERTICAL: f32 = 4.0;

    /// Unfocused shell menu row.
    #[must_use]
    pub fn idle_style() -> Gd<StyleBoxEmpty> {
        idle_style_indent(false)
    }

    /// Unfocused shell menu row, indented when it is an accordion child.
    #[must_use]
    pub fn idle_style_indent(indent: bool) -> Gd<StyleBoxEmpty> {
        let left = if indent {
            PAD_SIDE + super::DISCLOSURE_INDENT
        } else {
            PAD_SIDE
        };
        empty_padded(left, PAD_SIDE, PAD_VERTICAL, PAD_VERTICAL)
    }

    /// Section header before the next group of choices.
    #[must_use]
    pub fn header_style() -> Gd<StyleBoxEmpty> {
        let mut style = idle_style_indent(false);
        style.set_content_margin(Side::TOP, 16.0);
        style
    }

    /// Focused shell row uses the shared focus style unchanged.
    #[must_use]
    pub fn focused_style() -> Gd<StyleBoxFlat> {
        focused_style_indent(false)
    }

    /// Focused shell row, indented when it is an accordion child.
    #[must_use]
    pub fn focused_style_indent(indent: bool) -> Gd<StyleBoxFlat> {
        let mut style = ui_style::focus_style();
        if indent {
            let left = ui_style::space::ROW as f32 + super::DISCLOSURE_INDENT;
            style.set_content_margin(Side::LEFT, left);
        }
        style
    }

    /// Paint the panel style for one shell list row.
    pub fn apply_panel_style(panel: &mut Gd<PanelContainer>, focused: bool, header: bool) {
        apply_panel_style_indent(panel, focused, header, false);
    }

    /// Paint the panel style for one shell list row, with optional child indent.
    pub fn apply_panel_style_indent(
        panel: &mut Gd<PanelContainer>,
        focused: bool,
        header: bool,
        indent: bool,
    ) {
        if header {
            panel.add_theme_stylebox_override("panel", &header_style());
        } else if focused {
            panel.add_theme_stylebox_override("panel", &focused_style_indent(indent));
        } else {
            panel.add_theme_stylebox_override("panel", &idle_style_indent(indent));
        }
    }

    /// Primary label on a shell menu row.
    #[must_use]
    pub fn primary_label(name: &str) -> Gd<Label> {
        let mut label = ui_style::label("", Role::MenuItem);
        label.set_name(name);
        label.set_h_size_flags(SizeFlags::EXPAND_FILL);
        label.set_clip_text(true);
        label.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
        label
    }

    /// Course picker list row: full course name; facts ellipsize on the right.
    ///
    /// `clip_text` drops a label's minimum width to 1 px. The caller reserves
    /// a fact-column width so the trailing value can ellipsize without vanishing.
    pub fn style_course_picker_name_row(label: &mut Gd<Label>, detail: &mut Gd<Label>) {
        label.set_clip_text(false);
        label.set_text_overrun_behavior(OverrunBehavior::NO_TRIMMING);
        detail.set_clip_text(true);
        detail.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
        detail.set_h_size_flags(SizeFlags::SHRINK_END);
        detail.set_horizontal_alignment(HorizontalAlignment::RIGHT);
    }

    /// Default shell list row: primary label ellipsize, trailing detail intact.
    pub fn style_default_name_row(label: &mut Gd<Label>, detail: &mut Gd<Label>) {
        label.set_clip_text(true);
        label.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
        detail.set_clip_text(false);
        detail.set_text_overrun_behavior(OverrunBehavior::NO_TRIMMING);
    }

    /// Trailing detail on a shell menu row.
    #[must_use]
    pub fn detail_label(name: &str) -> Gd<Label> {
        let mut label = ui_style::label("", Role::ListValue);
        label.set_name(name);
        label.set_h_size_flags(SizeFlags::SHRINK_END);
        label.set_v_size_flags(SizeFlags::SHRINK_CENTER);
        label.set_horizontal_alignment(HorizontalAlignment::RIGHT);
        label.add_theme_color_override("font_color", ui_style::MIST);
        label.set_visible(false);
        label
    }

    /// Row panel shell for title, pause, and course lists.
    #[must_use]
    pub fn row_panel(name: &str) -> Gd<PanelContainer> {
        let mut panel = PanelContainer::new_alloc();
        panel.set_name(name);
        panel.set_h_size_flags(SizeFlags::EXPAND_FILL);
        panel.set_custom_minimum_size(Vector2::new(0.0, ROW_HEIGHT));
        panel.add_theme_stylebox_override("panel", &idle_style());
        panel.set_mouse_filter(MouseFilter::PASS);
        panel
    }

    /// Ignore pointer hits on every row descendant so the row panel receives them.
    pub fn wire_row_pointer(panel: &Gd<PanelContainer>) {
        let row: Gd<Control> = panel.clone().upcast();
        ui_style::ignore_pointer_descendants(&row);
    }
}

fn empty_padded(left: f32, right: f32, top: f32, bottom: f32) -> Gd<StyleBoxEmpty> {
    let mut style = StyleBoxEmpty::new_gd();
    pad_empty_margins(&mut style, left, right, top, bottom);
    style
}

fn pad_empty_margins(style: &mut Gd<StyleBoxEmpty>, left: f32, right: f32, top: f32, bottom: f32) {
    style.set_content_margin(Side::LEFT, left);
    style.set_content_margin(Side::RIGHT, right);
    style.set_content_margin(Side::TOP, top);
    style.set_content_margin(Side::BOTTOM, bottom);
}

fn pad_flat_margins(style: &mut Gd<StyleBoxFlat>, left: f32, right: f32, top: f32, bottom: f32) {
    style.set_content_margin(Side::LEFT, left);
    style.set_content_margin(Side::RIGHT, right);
    style.set_content_margin(Side::TOP, top);
    style.set_content_margin(Side::BOTTOM, bottom);
}
