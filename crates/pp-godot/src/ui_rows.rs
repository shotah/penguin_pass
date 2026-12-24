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
    Control, Label, PanelContainer, ScrollContainer, StyleBoxEmpty, StyleBoxFlat, VBoxContainer,
};
use godot::global::HorizontalAlignment;
use godot::obj::Gd;
use godot::prelude::*;

use crate::ui_style::{self, Role, Surface};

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
        empty_padded(PAD_LEFT, PAD_RIGHT, 4.0, PAD_BOTTOM)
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
        let mut style = ui_style::focus_style();
        pad_flat_margins(&mut style, PAD_LEFT, PAD_RIGHT, 4.0, PAD_BOTTOM);
        style
    }

    /// Paint the panel style for one settings row.
    pub fn apply_panel_style(
        panel: &mut Gd<PanelContainer>,
        focused: bool,
        header_index: Option<usize>,
    ) {
        let style: Gd<godot::classes::StyleBox> = if let Some(index) = header_index {
            header_style(index).upcast()
        } else if focused {
            focused_style().upcast()
        } else {
            idle_style().upcast()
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
        empty_padded(PAD_SIDE, PAD_SIDE, PAD_VERTICAL, PAD_VERTICAL)
    }

    /// Section header before the next group of choices.
    #[must_use]
    pub fn header_style() -> Gd<StyleBoxEmpty> {
        let mut style = idle_style();
        style.set_content_margin(Side::TOP, 16.0);
        style
    }

    /// Focused shell row uses the shared focus style unchanged.
    #[must_use]
    pub fn focused_style() -> Gd<StyleBoxFlat> {
        ui_style::focus_style()
    }

    /// Paint the panel style for one shell list row.
    pub fn apply_panel_style(panel: &mut Gd<PanelContainer>, focused: bool, header: bool) {
        if header {
            panel.add_theme_stylebox_override("panel", &header_style());
        } else if focused {
            panel.add_theme_stylebox_override("panel", &focused_style());
        } else {
            panel.add_theme_stylebox_override("panel", &idle_style());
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
