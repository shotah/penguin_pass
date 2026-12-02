//! Title, pause, summary, course list, confirm, and toasts.
//!
//! Colours are the `docs/ui.md` tokens. When `ui_style` is present the
//! drawing goes through it.

use godot::classes::control::{LayoutPreset, MouseFilter, SizeFlags};
use godot::classes::text_server::{AutowrapMode, OverrunBehavior};
use godot::classes::{
    CanvasLayer, ColorRect, Control, HBoxContainer, IControl, Image, ImageTexture, Label, Node3D,
    PanelContainer, ScrollContainer, StyleBoxEmpty, StyleBoxFlat, TextureRect, VBoxContainer,
};
use godot::global::HorizontalAlignment;
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_session::TrendDirection;
use pp_view::shell::{METRICS_ROW_CAP, Screen, ShellRow, ShellView};
use pp_view::together::{self, TogetherView};

use crate::ui_style::{self, Role, Surface, Weight};

const ROW_POOL: usize = 32;

/// Expanded course row: map, meta, and description.
#[derive(Clone, Debug, Default)]
pub struct CoursePreview {
    /// Normalized top-down route polyline.
    pub map_points: Vec<(f32, f32)>,
    /// Evocative one-liner.
    pub description: String,
    /// Terrain, ascent, and grade span.
    pub meta: String,
    /// `alpine`, `desert`, or `farmland`.
    pub theme: String,
    /// Direction row toggles the arrow on the map.
    pub reversed: bool,
}

/// Overlay for every screen that is not the settings list.
pub struct Screens {
    layer: Gd<CanvasLayer>,
    scrim: Gd<ColorRect>,
    card: Gd<PanelContainer>,
    logo: Gd<TextureRect>,
    wordmark: Gd<Label>,
    title: Gd<Label>,
    rows: Vec<Gd<Label>>,
    row_panels: Vec<Gd<PanelContainer>>,
    row_scroll: Gd<ScrollContainer>,
    detail: Gd<Label>,
    hints: Gd<Label>,
    figures: Vec<Gd<Label>>,
    saved: Gd<Label>,
    saved_folder: Gd<Label>,
    sparks: Vec<[Gd<ColorRect>; 12]>,
    course_overviews: Vec<Gd<HBoxContainer>>,
    route_maps: Vec<Gd<RouteMap>>,
    course_meta: Vec<Gd<Label>>,
    course_desc: Vec<Gd<Label>>,
    progress_scroll: Gd<ScrollContainer>,
    progress_totals: Gd<Label>,
    progress_badges: Vec<BadgeBlock>,
    progress_page: ProgressPage,
    trend_chart: Gd<TrendChart>,
    metrics_scroll: Gd<ScrollContainer>,
    metrics_blocks: Vec<MetricsRowBlock>,
    workout_samples: Vec<Vec<f32>>,
    toast_panel: Gd<PanelContainer>,
    toast: Gd<Label>,
    toast_s: f64,
    toasts: bool,
    loading_banner: Option<String>,
    countdown: Gd<Label>,
    together_active: bool,
}

impl Screens {
    /// Build a hidden overlay on `parent`.
    pub fn new(parent: &mut Gd<Node3D>) -> Self {
        let mut layer = CanvasLayer::new_alloc();
        layer.set_name("Screens");
        layer.set_layer(24);

        let mut scrim = ColorRect::new_alloc();
        scrim.set_name("Scrim");
        scrim.set_anchors_preset(LayoutPreset::FULL_RECT);
        scrim.set_color(ui_style::with_alpha(ui_style::INK, 0.66));
        scrim.set_mouse_filter(MouseFilter::IGNORE);
        layer.add_child(&scrim);

        let mut card = PanelContainer::new_alloc();
        card.set_name("Card");
        card.set_position(Vector2::new(24.0, 24.0));
        card.set_mouse_filter(MouseFilter::IGNORE);
        let mut card_style = ui_style::surface(Surface::Menu);
        ui_style::pad_box(
            &mut card_style,
            ui_style::space::PANEL as f32,
            ui_style::space::PANEL as f32,
        );
        card.add_theme_stylebox_override("panel", &card_style);

        let mut box_ = VBoxContainer::new_alloc();
        box_.set_name("Rows");
        box_.set_custom_minimum_size(Vector2::new(440.0, 0.0));
        box_.add_theme_constant_override("separation", 4);

        let mut lockup = godot::classes::HBoxContainer::new_alloc();
        lockup.set_name("Lockup");
        lockup.add_theme_constant_override("separation", 16);
        lockup.set_h_size_flags(godot::classes::control::SizeFlags::SHRINK_BEGIN);

        let mut logo = TextureRect::new_alloc();
        logo.set_name("Logo");
        logo.set_custom_minimum_size(Vector2::new(84.0, 84.0));
        logo.set_h_size_flags(godot::classes::control::SizeFlags::SHRINK_CENTER);
        logo.set_v_size_flags(godot::classes::control::SizeFlags::SHRINK_CENTER);
        logo.set_expand_mode(godot::classes::texture_rect::ExpandMode::IGNORE_SIZE);
        logo.set_stretch_mode(godot::classes::texture_rect::StretchMode::KEEP_ASPECT_CENTERED);
        if let Some(texture) = load_logo() {
            logo.set_texture(&texture);
        } else {
            logo.set_visible(false);
        }
        lockup.add_child(&logo);

        let mut wordmark = ui_style::label("PENGUIN PASS", Role::Title);
        wordmark.set_name("Wordmark");
        wordmark.add_theme_font_size_override("font_size", 40);
        wordmark.add_theme_color_override("font_color", ui_style::SNOW);
        wordmark.add_theme_color_override("font_outline_color", ui_style::INK);
        wordmark.add_theme_constant_override("outline_size", 10);
        wordmark.add_theme_color_override(
            "font_shadow_color",
            ui_style::with_alpha(ui_style::INK, 0.55),
        );
        wordmark.add_theme_constant_override("shadow_offset_x", 0);
        wordmark.add_theme_constant_override("shadow_offset_y", 4);
        wordmark.add_theme_constant_override("shadow_outline_size", 6);
        wordmark.set_v_size_flags(godot::classes::control::SizeFlags::SHRINK_CENTER);
        lockup.add_child(&wordmark);
        box_.add_child(&lockup);

        let mut title = ui_style::label("", Role::Title);
        title.set_name("ScreenTitle");
        box_.add_child(&title);

        let mut row_scroll = ScrollContainer::new_alloc();
        row_scroll.set_name("RowScroll");
        row_scroll
            .set_horizontal_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        row_scroll
            .set_vertical_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        let mut row_list = VBoxContainer::new_alloc();
        row_list.set_name("RowList");
        row_list.add_theme_constant_override("separation", 4);
        row_list.set_mouse_filter(MouseFilter::PASS);
        let mut rows = Vec::new();
        let mut row_panels = Vec::new();
        let mut sparks = Vec::new();
        let mut course_overviews = Vec::new();
        let mut route_maps = Vec::new();
        let mut course_meta = Vec::new();
        let mut course_desc = Vec::new();
        for index in 0..ROW_POOL {
            let mut row_panel = PanelContainer::new_alloc();
            row_panel.set_name(&format!("ScreenPanel{index}"));
            row_panel.set_custom_minimum_size(Vector2::new(400.0, 40.0));
            row_panel.add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
            let mut row_box = VBoxContainer::new_alloc();
            row_box.add_theme_constant_override("separation", 6);

            let mut row_header = HBoxContainer::new_alloc();
            row_header.set_name(&format!("ScreenRowHeader{index}"));
            let mut label = ui_style::label("", Role::MenuItem);
            label.set_name(&format!("ScreenRow{index}"));
            label.set_h_size_flags(SizeFlags::EXPAND_FILL);
            row_header.add_child(&label);

            let mut spark_box = HBoxContainer::new_alloc();
            spark_box.set_name(&format!("ScreenSparks{index}"));
            spark_box.set_custom_minimum_size(Vector2::new(68.0, 32.0));
            spark_box.set_v_size_flags(SizeFlags::SHRINK_CENTER);
            spark_box.add_theme_constant_override("separation", 2);
            let spark: [Gd<ColorRect>; 12] = std::array::from_fn(|_| {
                let mut mark = ColorRect::new_alloc();
                mark.set_custom_minimum_size(Vector2::new(4.0, 8.0));
                mark.set_color(ui_style::SNOW);
                mark.set_v_size_flags(SizeFlags::SHRINK_END);
                mark.set_visible(false);
                mark
            });
            for mark in &spark {
                spark_box.add_child(mark);
            }
            row_header.add_child(&spark_box);
            row_box.add_child(&row_header);

            let mut overview = HBoxContainer::new_alloc();
            overview.set_name(&format!("ScreenOverview{index}"));
            overview.add_theme_constant_override("separation", 14);
            overview.set_visible(false);
            let mut route_map = RouteMap::new_alloc();
            route_map.set_name(&format!("ScreenRouteMap{index}"));
            overview.add_child(&route_map);

            let mut overview_text = VBoxContainer::new_alloc();
            overview_text.set_h_size_flags(SizeFlags::EXPAND_FILL);
            overview_text.add_theme_constant_override("separation", 4);
            let mut meta_label = ui_style::label("", Role::Unit);
            meta_label.set_name(&format!("ScreenMeta{index}"));
            meta_label
                .add_theme_color_override("font_color", ui_style::with_alpha(ui_style::INK, 0.78));
            let mut desc_label = ui_style::label("", Role::Caption);
            desc_label.set_name(&format!("ScreenDesc{index}"));
            desc_label.add_theme_color_override("font_color", ui_style::INK);
            desc_label.set_autowrap_mode(AutowrapMode::WORD_SMART);
            desc_label.set_custom_minimum_size(Vector2::new(260.0, 0.0));
            overview_text.add_child(&meta_label);
            overview_text.add_child(&desc_label);
            overview.add_child(&overview_text);
            row_box.add_child(&overview);

            row_panel.add_child(&row_box);
            row_panel.set_mouse_filter(MouseFilter::PASS);
            let row: Gd<Control> = row_panel.clone().upcast();
            ui_style::ignore_pointer_descendants(&row);
            row_list.add_child(&row_panel);
            sparks.push(spark);
            course_overviews.push(overview);
            route_maps.push(route_map);
            course_meta.push(meta_label);
            course_desc.push(desc_label);
            rows.push(label);
            row_panels.push(row_panel);
        }
        let mut row_tail = godot::classes::Control::new_alloc();
        row_tail.set_name("RowTail");
        row_tail.set_custom_minimum_size(Vector2::new(0.0, 16.0));
        row_tail.set_mouse_filter(MouseFilter::IGNORE);
        row_list.add_child(&row_tail);
        row_scroll.add_child(&row_list);
        box_.add_child(&row_scroll);

        let mut figures = Vec::new();
        let mut progress_scroll = ScrollContainer::new_alloc();
        progress_scroll.set_name("ProgressScroll");
        progress_scroll.set_custom_minimum_size(Vector2::new(480.0, 520.0));
        progress_scroll.set_visible(false);
        progress_scroll
            .set_horizontal_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        progress_scroll
            .set_vertical_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        let mut progress_list = VBoxContainer::new_alloc();
        progress_list.set_name("ProgressList");
        progress_list.add_theme_constant_override("separation", 10);
        let mut progress_totals = ui_style::label("", Role::Body);
        progress_totals.set_name("ProgressTotals");
        progress_totals.add_theme_color_override("font_color", ui_style::MIST);
        progress_list.add_child(&progress_totals);
        let mut progress_badges = Vec::new();
        for index in 0..24 {
            progress_badges.push(BadgeBlock::new(&mut progress_list, index));
        }
        let mut progress_tail = godot::classes::Control::new_alloc();
        progress_tail.set_name("ProgressTail");
        progress_tail.set_custom_minimum_size(Vector2::new(0.0, 24.0));
        progress_tail.set_mouse_filter(MouseFilter::IGNORE);
        progress_list.add_child(&progress_tail);
        progress_scroll.add_child(&progress_list);
        box_.add_child(&progress_scroll);

        let mut trend_chart = TrendChart::new_alloc();
        trend_chart.set_name("TrendChart");
        trend_chart.set_visible(false);
        box_.add_child(&trend_chart);

        let mut metrics_scroll = ScrollContainer::new_alloc();
        metrics_scroll.set_name("MetricsScroll");
        metrics_scroll.set_custom_minimum_size(Vector2::new(480.0, 520.0));
        metrics_scroll.set_visible(false);
        metrics_scroll
            .set_horizontal_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        metrics_scroll
            .set_vertical_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        let mut metrics_list = VBoxContainer::new_alloc();
        metrics_list.set_name("MetricsList");
        metrics_list.set_h_size_flags(SizeFlags::EXPAND_FILL);
        metrics_list.add_theme_constant_override("separation", 4);
        metrics_list.set_mouse_filter(MouseFilter::PASS);
        let mut metrics_blocks = Vec::new();
        for index in 0..METRICS_ROW_CAP {
            metrics_blocks.push(MetricsRowBlock::new(&mut metrics_list, index));
        }
        let mut metrics_tail = godot::classes::Control::new_alloc();
        metrics_tail.set_name("MetricsTail");
        metrics_tail.set_custom_minimum_size(Vector2::new(0.0, 24.0));
        metrics_tail.set_mouse_filter(MouseFilter::IGNORE);
        metrics_list.add_child(&metrics_tail);
        metrics_scroll.add_child(&metrics_list);
        box_.add_child(&metrics_scroll);

        for index in 0..14 {
            let mut figure = ui_style::label("", Role::ListValue);
            figure.set_name(&format!("Figure{index}"));
            figure.set_visible(false);
            box_.add_child(&figure);
            figures.push(figure);
        }

        let mut saved = ui_style::label("", Role::Caption);
        saved.set_name("SavedRide");
        saved.set_visible(false);
        box_.add_child(&saved);
        let mut saved_folder = ui_style::label("", Role::Unit);
        saved_folder.set_name("SavedFolder");
        saved_folder.set_visible(false);
        box_.add_child(&saved_folder);

        let mut detail = ui_style::label("", Role::Body);
        detail.set_name("ScreenDetail");
        detail.add_theme_color_override("font_color", ui_style::MIST);
        box_.add_child(&detail);

        let mut hints = ui_style::label(
            &pp_view::prompts::menu_footer(pp_view::prompts::InputMode::Keyboard),
            Role::Unit,
        );
        hints.set_name("Hints");
        box_.add_child(&hints);

        card.add_child(&box_);
        layer.add_child(&card);

        let mut toast_panel = PanelContainer::new_alloc();
        toast_panel.set_name("ToastPanel");
        // Top-right, growing left, so it stays off the menu column.
        toast_panel.set_anchor(godot::builtin::Side::LEFT, 1.0);
        toast_panel.set_anchor(godot::builtin::Side::RIGHT, 1.0);
        toast_panel.set_anchor(godot::builtin::Side::TOP, 0.0);
        toast_panel.set_anchor(godot::builtin::Side::BOTTOM, 0.0);
        toast_panel.set_offset(godot::builtin::Side::LEFT, -24.0);
        toast_panel.set_offset(godot::builtin::Side::RIGHT, -24.0);
        toast_panel.set_offset(godot::builtin::Side::TOP, 24.0);
        toast_panel.set_offset(godot::builtin::Side::BOTTOM, 72.0);
        toast_panel.set_h_grow_direction(godot::classes::control::GrowDirection::BEGIN);
        toast_panel.set_v_grow_direction(godot::classes::control::GrowDirection::END);
        let mut toast_style = ui_style::surface(Surface::Dialog);
        ui_style::pad_box(
            &mut toast_style,
            ui_style::space::PANEL as f32,
            ui_style::space::ROW as f32,
        );
        toast_panel.add_theme_stylebox_override("panel", &toast_style);
        toast_panel.set_visible(false);
        let mut toast = ui_style::label("", Role::Body);
        toast.set_name("Toast");
        toast_panel.add_child(&toast);
        layer.add_child(&toast_panel);

        let mut countdown = ui_style::label("", Role::Title);
        countdown.set_name("Countdown");
        countdown.set_anchors_preset(LayoutPreset::FULL_RECT);
        countdown.set_anchor(godot::builtin::Side::BOTTOM, 0.55);
        countdown.set_horizontal_alignment(godot::global::HorizontalAlignment::CENTER);
        countdown.set_vertical_alignment(godot::global::VerticalAlignment::CENTER);
        countdown.add_theme_font_size_override("font_size", 120);
        countdown.add_theme_color_override("font_color", ui_style::SNOW);
        countdown.add_theme_color_override("font_outline_color", ui_style::INK);
        countdown.add_theme_constant_override("outline_size", 12);
        countdown.set_mouse_filter(MouseFilter::IGNORE);
        countdown.set_visible(false);
        layer.add_child(&countdown);

        parent.add_child(&layer);
        Self {
            layer,
            scrim,
            card,
            logo,
            wordmark,
            title,
            rows,
            row_panels,
            row_scroll,
            detail,
            hints,
            figures,
            saved,
            saved_folder,
            sparks,
            course_overviews,
            route_maps,
            course_meta,
            course_desc,
            progress_scroll,
            progress_totals,
            progress_badges,
            progress_page: ProgressPage::default(),
            trend_chart,
            metrics_scroll,
            metrics_blocks,
            workout_samples: Vec::new(),
            toast_panel,
            toast,
            toast_s: 0.0,
            toasts: true,
            loading_banner: None,
            countdown,
            together_active: false,
        }
    }

    /// Title-screen line while a course swap is pending.
    pub fn set_loading_banner(&mut self, text: &str) {
        self.loading_banner = Some(text.to_owned());
    }

    /// Clear the pending course banner after the world has rebuilt.
    pub fn clear_loading_banner(&mut self) {
        self.loading_banner = None;
    }

    /// `--no-hud` suppresses toasts.
    pub fn set_toasts(&mut self, enabled: bool) {
        self.toasts = enabled;
        if !enabled {
            self.toast_panel.set_visible(false);
            self.toast_s = 0.0;
        }
    }

    /// Tell each row to report hover and a left click.
    pub fn bind_pointer(&mut self, game: &Gd<crate::game::Game>) {
        for (index, panel) in self.row_panels.iter().enumerate() {
            let mut panel = panel.clone();
            let index = Variant::from(index as i64);
            let hover = Callable::from_object_method(game, "on_screen_hover")
                .bind(std::slice::from_ref(&index));
            let click = Callable::from_object_method(game, "on_screen_click").bind(&[index]);
            let _ = panel.connect(&StringName::from("mouse_entered"), &hover);
            let _ = panel.connect(&StringName::from("gui_input"), &click);
        }
        for (index, block) in self.metrics_blocks.iter().enumerate() {
            let mut panel = block.panel.clone();
            let index = Variant::from(index as i64);
            let hover = Callable::from_object_method(game, "on_screen_hover")
                .bind(std::slice::from_ref(&index));
            let click = Callable::from_object_method(game, "on_screen_click").bind(&[index]);
            let _ = panel.connect(&StringName::from("mouse_entered"), &hover);
            let _ = panel.connect(&StringName::from("gui_input"), &click);
        }
    }

    /// Large centre digits during the shared start countdown.
    pub fn set_countdown_center(&mut self, text: Option<&str>) {
        match text {
            Some(line) => {
                self.countdown.set_text(line);
                self.countdown.set_visible(true);
            }
            None => {
                self.countdown.set_visible(false);
            }
        }
    }

    /// Draw the ride-together screens with the same row list as the shell.
    pub fn show_together(&mut self, view: &TogetherView) {
        self.together_active = true;
        self.layer.set_visible(true);
        self.scrim
            .set_color(ui_style::with_alpha(ui_style::INK, 0.66));
        let mut card_style = ui_style::surface(Surface::Menu);
        ui_style::pad_box(
            &mut card_style,
            ui_style::space::PANEL as f32,
            ui_style::space::PANEL as f32,
        );
        self.card.add_theme_stylebox_override("panel", &card_style);
        self.logo.set_visible(false);
        self.wordmark.set_visible(false);
        self.title.set_text(&view.title);
        self.title.set_visible(!view.title.is_empty());
        let address = view.page == together::Page::Address;
        for (index, label) in self.rows.iter_mut().enumerate() {
            let Some(row) = view.rows.get(index) else {
                label.set_visible(false);
                if let Some(panel) = self.row_panels.get_mut(index) {
                    panel.set_visible(false);
                }
                continue;
            };
            let text = if address {
                let cursor = view.cursor.unwrap_or(0);
                together::address_row_label(&row.label, cursor)
            } else if row.detail.is_empty() {
                row.label.clone()
            } else {
                format!("{}    {}", row.label, row.detail)
            };
            let focused = index == view.selected;
            label.set_text(&text);
            label.set_visible(true);
            label.add_theme_color_override(
                "font_color",
                if focused {
                    ui_style::INK
                } else {
                    ui_style::SNOW
                },
            );
            label.add_theme_color_override("font_outline_color", ui_style::INK);
            label.add_theme_constant_override("outline_size", 0);
            if let Some(panel) = self.row_panels.get_mut(index) {
                panel.set_visible(true);
                if focused {
                    panel.add_theme_stylebox_override("panel", &ui_style::focus_style());
                } else {
                    panel.add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
                }
            }
        }
        self.row_scroll.set_visible(true);
        self.progress_scroll.set_visible(false);
        self.metrics_scroll.set_visible(false);
        self.trend_chart.set_visible(false);
        self.detail.set_text(&view.detail);
        self.detail.set_visible(!view.detail.is_empty());
        self.detail
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.detail.add_theme_constant_override("outline_size", 0);
        self.hints
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.hints.add_theme_constant_override("outline_size", 0);
        self.hints.set_visible(true);
        self.paint_profiles(
            &ShellView {
                screen: Screen::Title,
                title: String::new(),
                rows: Vec::new(),
                selected: 0,
                detail: String::new(),
            },
            &[],
        );
        self.paint_course_overviews(
            &ShellView {
                screen: Screen::Title,
                title: String::new(),
                rows: Vec::new(),
                selected: 0,
                detail: String::new(),
            },
            &[],
        );
        self.paint_workout_bars(Screen::Title);
        self.paint_figures(Screen::Title, &[]);
        self.saved.set_visible(false);
        self.saved_folder.set_visible(false);
        self.fit_together_scroll(view);
        self.fit_card();
    }

    fn fit_together_scroll(&mut self, view: &TogetherView) {
        let content = self.row_list_size();
        let budget = self.list_budget(Screen::Title);
        let viewport = self.viewport_size();
        let max_width = (viewport.x - 96.0).max(440.0);
        let width = content.x.max(440.0).min(max_width);
        let height = content.y.min(budget).max(0.0);
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(width, height));
        let scroll_mode = if content.y > budget + 1.0 {
            godot::classes::scroll_container::ScrollMode::AUTO
        } else {
            godot::classes::scroll_container::ScrollMode::SHOW_NEVER
        };
        self.row_scroll.set_vertical_scroll_mode(scroll_mode);
        if let Some(panel) = self
            .row_panels
            .get(view.selected)
            .filter(|panel| panel.is_visible())
        {
            scroll_clearance(&mut self.row_scroll, panel, 8.0);
        }
    }

    /// Leave the ride-together row list so the shell can paint again.
    pub fn end_together(&mut self) {
        self.together_active = false;
    }

    /// Draw the current shell view. The ride itself hides this layer.
    pub fn show(
        &mut self,
        view: &ShellView,
        profiles: &[Vec<(f32, f32)>],
        figures: &[(String, String)],
        course_previews: &[CoursePreview],
    ) {
        if self.together_active {
            return;
        }
        let visible = !matches!(view.screen, Screen::Riding | Screen::Settings);
        self.layer.set_visible(visible);
        if !visible {
            return;
        }
        let scrim = match view.screen {
            Screen::Title => 0.0,
            Screen::Summary | Screen::Course => 0.74,
            Screen::ConfirmEnd | Screen::ConfirmQuit => 0.6,
            _ => 0.66,
        };
        self.scrim
            .set_color(ui_style::with_alpha(ui_style::INK, scrim));
        let on_title = view.screen == Screen::Title;
        if on_title {
            self.card.set_position(Vector2::new(24.0, 24.0));
            self.card
                .add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
        } else {
            self.card.set_position(Vector2::new(24.0, 24.0));
            let mut card_style = ui_style::surface(Surface::Menu);
            ui_style::pad_box(
                &mut card_style,
                ui_style::space::PANEL as f32,
                ui_style::space::PANEL as f32,
            );
            self.card.add_theme_stylebox_override("panel", &card_style);
        }
        let show_logo = on_title && self.logo.get_texture().is_some();
        self.logo.set_visible(show_logo);
        self.wordmark.set_visible(on_title);
        self.title.set_text(&view.title);
        self.title.set_visible(!view.title.is_empty());
        for (index, label) in self.rows.iter_mut().enumerate() {
            let Some(row) = view.rows.get(index) else {
                label.set_visible(false);
                if let Some(panel) = self.row_panels.get_mut(index) {
                    panel.set_visible(false);
                }
                continue;
            };
            let text = if row.detail.is_empty() {
                row.label.clone()
            } else {
                format!("{}    {}", row.label, row.detail)
            };
            let focused = index == view.selected;
            label.set_text(&text);
            label.set_visible(true);
            label.add_theme_color_override(
                "font_color",
                if focused {
                    ui_style::INK
                } else {
                    ui_style::SNOW
                },
            );
            label.add_theme_color_override("font_outline_color", ui_style::INK);
            label.add_theme_constant_override(
                "outline_size",
                if on_title && !focused { 6 } else { 0 },
            );
            if let Some(panel) = self.row_panels.get_mut(index) {
                panel.set_visible(true);
                if focused {
                    panel.add_theme_stylebox_override("panel", &ui_style::focus_style());
                } else {
                    panel.add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
                }
            }
        }
        let progress = view.screen == Screen::Progress;
        let trends = view.screen == Screen::Trends;
        let metrics_like = view.screen == Screen::Metrics || trends;
        self.row_scroll.set_visible(!progress && !metrics_like);
        self.progress_scroll.set_visible(progress);
        self.trend_chart.set_visible(trends);
        self.metrics_scroll.set_visible(metrics_like);
        if progress {
            for panel in &mut self.row_panels {
                panel.set_visible(false);
            }
            self.paint_progress(view.selected);
        } else if metrics_like {
            for panel in &mut self.row_panels {
                panel.set_visible(false);
            }
            self.paint_metrics(&view.rows, view.selected);
        }
        let detail = self
            .loading_banner
            .as_deref()
            .filter(|_| on_title)
            .unwrap_or(view.detail.as_str());
        self.detail.set_text(detail);
        let outline = if on_title { 6 } else { 0 };
        self.detail
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.detail
            .add_theme_constant_override("outline_size", outline);
        self.hints
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.hints
            .add_theme_constant_override("outline_size", outline);
        self.hints
            .set_visible(!matches!(view.screen, Screen::Riding | Screen::Settings));
        self.paint_profiles(view, profiles);
        self.paint_course_overviews(view, course_previews);
        self.paint_workout_bars(view.screen);
        self.paint_figures(view.screen, figures);
        if view.screen != Screen::Summary {
            self.saved.set_visible(false);
            self.saved_folder.set_visible(false);
        }
        self.fit_scrolls(view);
        self.fit_card();
    }

    /// Keep the focused row on screen, and stop the progress list in the gap
    /// under a full row so the bottom line is not sliced.
    fn fit_scrolls(&mut self, view: &ShellView) {
        if view.screen == Screen::Progress {
            self.fit_progress(view.selected);
            return;
        }
        if matches!(view.screen, Screen::Metrics | Screen::Trends) {
            self.fit_metrics(view);
            return;
        }
        self.row_scroll
            .set_vertical_scroll_mode(godot::classes::scroll_container::ScrollMode::SHOW_NEVER);
        let content = self.row_list_size();
        let budget = self.list_budget(view.screen);
        let viewport = self.viewport_size();
        let max_width = (viewport.x - 96.0).max(440.0);
        let width = if view.screen == Screen::Course {
            content.x.clamp(560.0, 640.0).min(max_width)
        } else {
            content.x.max(440.0).min(max_width)
        };
        let height = content.y.min(budget).max(0.0);
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(width, height));
        if let Some(panel) = self
            .row_panels
            .get(view.selected)
            .filter(|panel| panel.is_visible())
        {
            scroll_clearance(&mut self.row_scroll, panel, 8.0);
        }
    }

    fn fit_progress(&mut self, selected: usize) {
        const SEP: f32 = 10.0;
        // Shorter than the row gap, so the clip lands in the gap, not the text.
        const CLEARANCE: f32 = 8.0;
        let available = self.list_budget(Screen::Progress);
        let mut bottom = self.progress_totals.get_combined_minimum_size().y;
        for block in &self.progress_badges {
            if !block.box_.is_visible() {
                break;
            }
            let next = bottom + SEP + block.box_.get_combined_minimum_size().y;
            if next + CLEARANCE > available && bottom > 1.0 {
                break;
            }
            bottom = next;
        }
        let height = (bottom + CLEARANCE).min(available).max(160.0);
        self.progress_scroll
            .set_custom_minimum_size(Vector2::new(480.0, height));
        if let Some(block) = self
            .progress_badges
            .get(selected)
            .filter(|block| block.box_.is_visible())
        {
            scroll_clearance(&mut self.progress_scroll, &block.box_, CLEARANCE);
        }
    }

    fn row_list_size(&self) -> Vector2 {
        self.row_scroll
            .get_child(0)
            .and_then(|child| child.try_cast::<VBoxContainer>().ok())
            .map(|list| list.get_combined_minimum_size())
            .unwrap_or(Vector2::new(440.0, 0.0))
    }

    fn list_budget(&self, screen: Screen) -> f32 {
        let mut chrome = 24.0 + 20.0 + (ui_style::space::PANEL as f32) * 2.0;
        if screen == Screen::Title && self.logo.is_visible() {
            chrome += 84.0;
        }
        if self.title.is_visible() {
            chrome += 44.0;
        }
        chrome += 32.0 + 28.0 + 24.0;
        if screen == Screen::Summary
            && self
                .figures
                .first()
                .is_some_and(|figure| figure.is_visible())
        {
            chrome += 36.0 * 6.0;
        }
        let mut budget = (self.viewport_size().y - chrome).max(180.0);
        if screen == Screen::Trends {
            budget = (budget - 168.0).max(120.0);
        }
        budget
    }

    fn viewport_size(&self) -> Vector2 {
        self.layer
            .get_viewport()
            .map(|viewport| viewport.get_visible_rect().size)
            .filter(|size| size.x > 1.0 && size.y > 1.0)
            .unwrap_or(Vector2::new(1280.0, 800.0))
    }

    /// Twelve samples per workout row. Empty means no bars.
    pub fn set_workout_samples(&mut self, samples: Vec<Vec<f32>>) {
        self.workout_samples = samples;
    }

    /// Footer naming the buttons for the device used last.
    pub fn set_footer(&mut self, text: &str) {
        if self.hints.get_text() != text {
            self.hints.set_text(text);
        }
    }

    /// Totals and badges for the Progress screen.
    pub fn set_progress_page(&mut self, page: ProgressPage) {
        self.progress_page = page;
    }

    /// Power bars and EF sparkline for the Trends screen.
    pub fn set_trends_chart(&mut self, data: pp_view::shell::TrendsChartData) {
        self.trend_chart.bind_mut().set_data(data);
    }

    fn paint_metrics(&mut self, rows: &[ShellRow], selected: usize) {
        for (index, block) in self.metrics_blocks.iter_mut().enumerate() {
            let Some(row) = rows.get(index) else {
                block.panel.set_visible(false);
                continue;
            };
            block.panel.set_visible(true);
            let focused = index == selected;
            let section = row.header && metrics_section_header(&row.label);
            if section {
                block.label.set_text(&row.label.to_uppercase());
                ui_style::style_label(&mut block.label, Role::Caption);
                if row.detail.is_empty() {
                    block.detail.set_visible(false);
                } else {
                    block.detail.set_text(&row.detail);
                    block.detail.set_visible(true);
                }
                if focused {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &ui_style::focus_style());
                } else {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::MIST);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::MIST);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
                }
            } else if row.header {
                block.label.set_text(&row.label);
                ui_style::style_label(&mut block.label, Role::MenuItem);
                block.detail.set_text(&row.detail);
                block.detail.set_visible(!row.detail.is_empty());
                if focused {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &ui_style::focus_style());
                } else {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::MIST);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::MIST);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
                }
            } else {
                block.label.set_text(&row.label);
                ui_style::style_label(&mut block.label, Role::MenuItem);
                block.detail.set_text(&row.detail);
                block.detail.set_visible(!row.detail.is_empty());
                if focused {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::INK);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &ui_style::focus_style());
                } else {
                    block
                        .label
                        .add_theme_color_override("font_color", ui_style::SNOW);
                    block
                        .detail
                        .add_theme_color_override("font_color", ui_style::MIST);
                    block
                        .panel
                        .add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
                }
            }
        }
    }

    fn fit_metrics(&mut self, view: &ShellView) {
        let content = self
            .metrics_scroll
            .get_child(0)
            .and_then(|child| child.try_cast::<VBoxContainer>().ok())
            .map(|list| list.get_combined_minimum_size())
            .unwrap_or(Vector2::new(480.0, 0.0));
        let budget = self.list_budget(view.screen);
        let height = content.y.min(budget).max(0.0);
        self.metrics_scroll
            .set_custom_minimum_size(Vector2::new(480.0, height));
        let scroll_mode = if content.y > budget + 1.0 {
            godot::classes::scroll_container::ScrollMode::AUTO
        } else {
            godot::classes::scroll_container::ScrollMode::SHOW_NEVER
        };
        self.metrics_scroll.set_vertical_scroll_mode(scroll_mode);
        self.metrics_scroll.set_h_scroll(0);
        if let Some(block) = self
            .metrics_blocks
            .get(view.selected)
            .filter(|block| block.panel.is_visible())
        {
            scroll_clearance(&mut self.metrics_scroll, &block.panel, 8.0);
        }
    }

    fn paint_progress(&mut self, selected: usize) {
        self.progress_totals.set_text(&self.progress_page.totals);
        let badges = self.progress_page.badges.clone();
        for (index, block) in self.progress_badges.iter_mut().enumerate() {
            let Some(badge) = badges.get(index) else {
                block.box_.set_visible(false);
                continue;
            };
            block.box_.set_visible(true);
            let mark = if badge.earned { "    ✓" } else { "" };
            block.title.set_text(&format!("{}{mark}", badge.name));
            block.title.add_theme_color_override(
                "font_color",
                if badge.earned {
                    ui_style::GOOD
                } else if index == selected {
                    ui_style::SUN
                } else {
                    ui_style::SNOW
                },
            );
            block.blurb.set_text(&badge.description);
            block.blurb.set_visible(!badge.description.is_empty());
            let width = 440.0 * badge.fraction.clamp(0.0, 1.0);
            block.fill.set_size(Vector2::new(width, 8.0));
            block.fill.set_visible(width > 1.0);
            if badge.kit.is_empty() {
                block.kit.set_visible(false);
            } else {
                block.kit.set_text(&badge.kit);
                block.kit.set_visible(true);
            }
        }
    }

    /// Drop any leftover height from the previous screen.
    fn fit_card(&mut self) {
        let minimum = self.card.get_combined_minimum_size();
        self.card.set_size(minimum);
    }

    /// The file line under the summary figures. `None` hides it.
    pub fn set_ride_file(&mut self, note: Option<&pp_view::rides::RideFileNote>) {
        let Some(note) = note else {
            self.saved.set_visible(false);
            self.saved_folder.set_visible(false);
            return;
        };
        self.saved.set_text(&note.headline);
        self.saved.add_theme_color_override(
            "font_color",
            if note.saved {
                ui_style::MIST
            } else {
                ui_style::DUSK
            },
        );
        self.saved.set_visible(true);
        if note.folder.is_empty() {
            self.saved_folder.set_visible(false);
        } else {
            self.saved_folder.set_text(&note.folder);
            self.saved_folder.set_visible(true);
        }
        self.fit_card();
    }

    fn paint_profiles(&mut self, view: &ShellView, profiles: &[Vec<(f32, f32)>]) {
        let show = view.screen == Screen::Course;
        for (index, group) in self.sparks.iter_mut().enumerate() {
            let profile = if show { profiles.get(index) } else { None };
            let heights = profile.map(|profile| spark_heights(profile));
            let focused = index == view.selected;
            let bar_color = if focused {
                ui_style::with_alpha(ui_style::INK, 0.78)
            } else {
                ui_style::with_alpha(ui_style::SNOW, 0.78)
            };
            for (bar, mark) in group.iter_mut().enumerate() {
                let Some(heights) = heights else {
                    mark.set_visible(false);
                    continue;
                };
                mark.set_visible(true);
                let height = 6.0 + heights[bar] * 28.0;
                mark.set_custom_minimum_size(Vector2::new(4.0, height));
                mark.set_color(bar_color);
            }
        }
    }

    fn paint_course_overviews(&mut self, view: &ShellView, course_previews: &[CoursePreview]) {
        let on_course = view.screen == Screen::Course;
        for index in 0..self.course_overviews.len() {
            let show = on_course && index == view.selected && course_previews.get(index).is_some();
            self.course_overviews[index].set_visible(show);
            if !show {
                continue;
            }
            let Some(preview) = course_previews.get(index) else {
                continue;
            };
            self.route_maps[index].bind_mut().set_route(
                &preview.map_points,
                &preview.theme,
                preview.reversed,
            );
            self.course_meta[index].set_text(&preview.meta);
            self.course_desc[index].set_text(&preview.description);
        }
    }

    fn paint_workout_bars(&mut self, screen: Screen) {
        let show = screen == Screen::Workout;
        for (index, group) in self.sparks.iter_mut().enumerate() {
            let samples = if show {
                self.workout_samples.get(index)
            } else {
                None
            };
            for (bar, mark) in group.iter_mut().enumerate() {
                let Some(value) = samples.and_then(|row| row.get(bar)).copied() else {
                    if show {
                        mark.set_visible(false);
                    }
                    continue;
                };
                mark.set_visible(true);
                let height = if value < 0.0 {
                    8.0
                } else {
                    8.0 + value.clamp(0.15, 1.5) * 20.0
                };
                mark.set_custom_minimum_size(Vector2::new(6.0, height));
                mark.set_color(if value < 0.0 {
                    ui_style::MIST
                } else if value < 0.76 {
                    ui_style::GOOD
                } else if value < 0.91 {
                    ui_style::WARN
                } else if value < 1.06 {
                    ui_style::SUN
                } else {
                    ui_style::BAD
                });
            }
        }
    }

    fn paint_figures(&mut self, screen: Screen, figures: &[(String, String)]) {
        let show = screen == Screen::Summary && !figures.is_empty();
        for (index, label) in self.figures.iter_mut().enumerate() {
            if let Some((caption, value)) = figures.get(index).filter(|_| show) {
                label.set_text(&format!("{caption}    {value}"));
                label.set_visible(true);
            } else {
                label.set_visible(false);
            }
        }
    }

    /// Show one toast. A later call replaces it. `--no-hud` leaves this silent.
    pub fn toast(&mut self, text: &str, seconds: f64) {
        if !self.toasts {
            return;
        }
        self.toast.set_text(text);
        self.toast_panel.set_visible(true);
        self.toast_s = seconds;
    }

    /// Count down the toast.
    pub fn tick_toast(&mut self, dt: f64) {
        if self.toast_s <= 0.0 {
            return;
        }
        self.toast_s -= dt;
        if self.toast_s <= 0.0 {
            self.toast_panel.set_visible(false);
        }
    }
}

/// GPU-drawn top-down route preview for one course row.
#[derive(GodotClass)]
#[class(base = Control)]
struct RouteMap {
    base: Base<Control>,
    points: Vec<Vector2>,
    theme: String,
    reversed: bool,
}

#[godot_api]
impl IControl for RouteMap {
    fn init(base: Base<Control>) -> Self {
        Self {
            base,
            points: Vec::new(),
            theme: String::new(),
            reversed: false,
        }
    }

    fn ready(&mut self) {
        self.base_mut()
            .set_custom_minimum_size(Vector2::new(168.0, 102.0));
        self.base_mut().set_mouse_filter(MouseFilter::IGNORE);
    }

    fn draw(&mut self) {
        let size = self.base().get_size();
        if size.x < 8.0 || size.y < 8.0 {
            return;
        }
        self.base_mut().draw_rect(
            Rect2::new(Vector2::ZERO, size),
            ui_style::with_alpha(ui_style::INK, 0.88),
        );
        self.base_mut()
            .draw_rect_ex(
                Rect2::new(Vector2::ZERO, size),
                ui_style::with_alpha(ui_style::SNOW, 0.18),
            )
            .filled(false)
            .width(1.0)
            .done();
        if self.points.len() < 2 {
            return;
        }
        let pad = 12.0;
        let inner = Rect2::new(
            Vector2::new(pad, pad),
            Vector2::new((size.x - pad * 2.0).max(1.0), (size.y - pad * 2.0).max(1.0)),
        );
        let mut line = PackedVector2Array::new();
        for point in &self.points {
            line.push(Vector2::new(
                inner.position.x + point.x * inner.size.x,
                inner.position.y + point.y * inner.size.y,
            ));
        }
        if line.is_empty() {
            return;
        }
        line.push(line[0]);
        let accent = route_accent(&self.theme);
        self.base_mut()
            .draw_polyline_ex(&line, ui_style::with_alpha(accent, 0.25))
            .width(5.5)
            .antialiased(true)
            .done();
        self.base_mut()
            .draw_polyline_ex(&line, accent)
            .width(2.6)
            .antialiased(true)
            .done();
        let start = line[0];
        self.base_mut().draw_circle(start, 4.5, ui_style::SNOW);
        self.base_mut().draw_circle(start, 3.0, ui_style::GOOD);
        let toward_index = if self.reversed {
            self.points.len().saturating_sub(1)
        } else {
            1.min(self.points.len() - 1)
        };
        let toward = Vector2::new(
            inner.position.x + self.points[toward_index].x * inner.size.x,
            inner.position.y + self.points[toward_index].y * inner.size.y,
        );
        let direction = (toward - start).normalized();
        if direction.length_squared() > 1.0e-4 {
            let tip = start + direction * 12.0;
            self.base_mut().draw_line(start, tip, accent);
            let side = Vector2::new(-direction.y, direction.x) * 3.0;
            self.base_mut()
                .draw_line(tip, tip - direction * 5.0 + side, accent);
            self.base_mut()
                .draw_line(tip, tip - direction * 5.0 - side, accent);
        }
    }
}

impl RouteMap {
    fn set_route(&mut self, points: &[(f32, f32)], theme: &str, reversed: bool) {
        let unchanged =
            self.theme == theme
                && self.reversed == reversed
                && self.points.len() == points.len()
                && self.points.iter().zip(points).all(|(left, &(x, z))| {
                    (left.x - x).abs() < 1.0e-5 && (left.y - z).abs() < 1.0e-5
                });
        if unchanged {
            return;
        }
        self.points = points.iter().map(|&(x, z)| Vector2::new(x, z)).collect();
        self.theme = theme.to_owned();
        self.reversed = reversed;
        self.base_mut().queue_redraw();
    }
}

/// GPU-drawn power bars and EF sparkline for the Trends screen.
#[derive(GodotClass)]
#[class(base = Control)]
struct TrendChart {
    base: Base<Control>,
    data: pp_view::shell::TrendsChartData,
}

#[godot_api]
impl IControl for TrendChart {
    fn init(base: Base<Control>) -> Self {
        Self {
            base,
            data: pp_view::shell::TrendsChartData::default(),
        }
    }

    fn ready(&mut self) {
        self.base_mut()
            .set_custom_minimum_size(Vector2::new(480.0, 156.0));
        self.base_mut().set_mouse_filter(MouseFilter::IGNORE);
    }

    fn draw(&mut self) {
        let size = self.base().get_size();
        let w = size.x;
        let h = size.y;
        if w < 8.0 || h < 8.0 {
            return;
        }
        let data = self.data.clone();
        let mut well = StyleBoxFlat::new_gd();
        well.set_bg_color(ui_style::NIGHT);
        well.set_corner_radius_all(10);
        well.set_border_width_all(1);
        well.set_border_color(ui_style::with_alpha(ui_style::SNOW, 0.12));
        self.base_mut()
            .draw_style_box(&well, Rect2::new(Vector2::ZERO, size));

        let headline_font = ui_style::font_text(Weight::SemiBold);
        let headline_color = match data.direction {
            TrendDirection::Building => ui_style::GOOD,
            TrendDirection::Steady => ui_style::SNOW,
            TrendDirection::Easing => ui_style::WARN,
            TrendDirection::NeedMoreRides => ui_style::MIST,
        };
        draw_chart_text(
            self,
            &headline_font,
            Vector2::new(14.0, 22.0),
            &data.headline,
            15,
            headline_color,
            HorizontalAlignment::LEFT,
        );

        let has_ef = data.bars.iter().any(|bar| bar.ef_frac.is_some());
        if has_ef {
            let legend_font = ui_style::font_text(Weight::Medium);
            draw_chart_text(
                self,
                &legend_font,
                Vector2::new(w - 14.0, 22.0),
                "Bars: W · Line: EF",
                12,
                ui_style::MIST,
                HorizontalAlignment::RIGHT,
            );
        }

        if data.bars.is_empty() {
            let empty_font = ui_style::font_text(Weight::Medium);
            draw_chart_text(
                self,
                &empty_font,
                Vector2::new(w * 0.5, h * 0.5),
                "Finish 2+ rides to chart power & efficiency trends",
                15,
                ui_style::MIST,
                HorizontalAlignment::CENTER,
            );
            return;
        }

        let left = 14.0;
        let right = w - 14.0;
        let top = 48.0;
        let bottom = 128.0;
        let plot_h = bottom - top;

        self.base_mut()
            .draw_line_ex(
                Vector2::new(left, bottom),
                Vector2::new(right, bottom),
                ui_style::with_alpha(ui_style::SNOW, 0.16),
            )
            .width(1.0)
            .antialiased(true)
            .done();

        if let Some(ftp_frac) = data.ftp_frac {
            let ftp_y = bottom - ftp_frac * plot_h;
            draw_dashed_hline(
                self,
                ftp_y,
                left,
                right,
                ui_style::with_alpha(ui_style::SUN, 0.45),
                1.5,
            );
            let ftp_font = ui_style::font_text(Weight::Medium);
            let label = format!("FTP {}", data.ftp_w);
            draw_chart_text(
                self,
                &ftp_font,
                Vector2::new(left + 2.0, ftp_y - 3.0),
                &label,
                11,
                ui_style::with_alpha(ui_style::SUN, 0.78),
                HorizontalAlignment::LEFT,
            );
        }

        let n = data.bars.len();
        let slot = (right - left) / (n.max(1) as f32);
        let bar_w = (slot * 0.56).clamp(12.0, 34.0);
        let tallest = data
            .bars
            .iter()
            .enumerate()
            .max_by(|a, b| {
                a.1.power_frac
                    .partial_cmp(&b.1.power_frac)
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
            .map(|(index, _)| index);
        let latest = n.saturating_sub(1);
        let label_font = ui_style::font_text(Weight::Medium);
        let watts_font = ui_style::font_text(Weight::SemiBold);

        for (i, bar) in data.bars.iter().enumerate() {
            let cx = left + slot * (i as f32 + 0.5);
            let bh = (bar.power_frac * plot_h).max(4.0);
            let fill_alpha = if i == latest { 1.0 } else { 0.88 };
            let mut zone = ui_style::zone_color(bar.zone_index);
            zone.a *= fill_alpha;
            let x0 = cx - bar_w * 0.5;
            let y0 = bottom - bh;
            self.base_mut().draw_rect(
                Rect2::new(Vector2::new(x0, y0), Vector2::new(bar_w, bh)),
                zone,
            );

            let date_color = if i == latest {
                ui_style::SNOW
            } else {
                ui_style::MIST
            };
            draw_chart_text(
                self,
                &label_font,
                Vector2::new(cx, 144.0),
                &bar.date_short,
                12,
                date_color,
                HorizontalAlignment::CENTER,
            );

            let show_watts = i == latest || Some(i) == tallest;
            if show_watts {
                let watts = format!("{}", bar.power_w.round() as u16);
                draw_chart_text(
                    self,
                    &watts_font,
                    Vector2::new(cx, y0 - 4.0),
                    &watts,
                    12,
                    ui_style::SNOW,
                    HorizontalAlignment::CENTER,
                );
            }
        }

        let mut points: Vec<Vector2> = Vec::new();
        for (i, bar) in data.bars.iter().enumerate() {
            if let Some(ef_frac) = bar.ef_frac {
                let cx = left + slot * (i as f32 + 0.5);
                points.push(Vector2::new(cx, bottom - ef_frac * plot_h));
            }
        }
        for window in points.windows(2) {
            self.base_mut()
                .draw_line_ex(window[0], window[1], ui_style::SNOW)
                .width(2.0)
                .antialiased(true)
                .done();
        }
        for point in points {
            self.base_mut().draw_circle(point, 3.5, ui_style::SUN);
            self.base_mut().draw_circle(point, 1.5, ui_style::INK);
        }
    }
}

impl TrendChart {
    pub fn set_data(&mut self, data: pp_view::shell::TrendsChartData) {
        if self.data != data {
            self.data = data;
            self.base_mut().queue_redraw();
        }
    }
}

fn draw_chart_text(
    chart: &mut TrendChart,
    font: &Gd<godot::classes::Font>,
    anchor: Vector2,
    text: &str,
    size: i32,
    color: Color,
    align: HorizontalAlignment,
) {
    let width = chart_text_width(font, text, size);
    let pos = match align {
        HorizontalAlignment::LEFT => anchor,
        HorizontalAlignment::CENTER => Vector2::new(anchor.x - width * 0.5, anchor.y),
        HorizontalAlignment::RIGHT => Vector2::new(anchor.x - width, anchor.y),
        _ => anchor,
    };
    chart
        .base_mut()
        .draw_string_ex(font, pos, text)
        .font_size(size)
        .modulate(color)
        .done();
}

fn chart_text_width(font: &Gd<godot::classes::Font>, text: &str, size: i32) -> f32 {
    font.get_string_size_ex(text).font_size(size).done().x
}

fn draw_dashed_hline(
    chart: &mut TrendChart,
    y: f32,
    left: f32,
    right: f32,
    color: Color,
    width: f32,
) {
    let dash = 6.0;
    let gap = 4.0;
    let mut x = left;
    while x < right {
        let end = (x + dash).min(right);
        chart
            .base_mut()
            .draw_line_ex(Vector2::new(x, y), Vector2::new(end, y), color)
            .width(width)
            .antialiased(true)
            .done();
        x += dash + gap;
    }
}

fn route_accent(theme: &str) -> Color {
    match theme {
        "farmland" => Color::from_rgb(0.95, 0.78, 0.32),
        "desert" => Color::from_rgb(0.96, 0.56, 0.34),
        _ => Color::from_rgb(0.48, 0.82, 0.98),
    }
}

fn scroll_clearance<T>(scroll: &mut Gd<ScrollContainer>, control: &Gd<T>, clearance: f32)
where
    T: godot::obj::Inherits<godot::classes::Control>,
{
    scroll.ensure_control_visible(control);
    let node = control.clone().upcast::<godot::classes::Control>();
    let height = node.get_size().y.max(node.get_combined_minimum_size().y);
    if height < 1.0 {
        return;
    }
    let bottom = node.get_position().y + height;
    let view = scroll.get_size().y.max(scroll.get_custom_minimum_size().y);
    if view < 1.0 {
        return;
    }
    let shown_bottom = scroll.get_v_scroll() as f32 + view;
    let overlap = bottom - (shown_bottom - clearance);
    if overlap > 0.5 {
        let extra = overlap.ceil() as i32;
        let next = scroll.get_v_scroll().saturating_add(extra);
        scroll.set_v_scroll(next);
    }
}

fn spark_heights(profile: &[(f32, f32)]) -> [f32; 12] {
    let mut heights = [0.0; 12];
    if profile.len() < 2 {
        return heights;
    }
    let min = profile.iter().map(|point| point.1).fold(f32::MAX, f32::min);
    let max = profile.iter().map(|point| point.1).fold(f32::MIN, f32::max);
    let span = (max - min).max(30.0);
    let start = profile[0].0;
    let end = profile[profile.len() - 1].0;
    for (index, height) in heights.iter_mut().enumerate() {
        let distance = start + (end - start) * (index as f32) / 11.0;
        let mut elevation = profile[0].1;
        for window in profile.windows(2) {
            if distance <= window[1].0 {
                let width = (window[1].0 - window[0].0).max(0.001);
                let t = (distance - window[0].0) / width;
                elevation = window[0].1 + (window[1].1 - window[0].1) * t;
                break;
            }
            elevation = window[1].1;
        }
        *height = (elevation - min) / span;
    }
    heights
}

/// Load the title badge. `None` when the SVG cannot be read at run time.
pub fn load_logo() -> Option<Gd<ImageTexture>> {
    let root = godot::classes::ProjectSettings::singleton()
        .globalize_path("res://")
        .to_string();
    let path = format!("{root}assets/logo-mark.svg");
    let mut image = Image::new_gd();
    if image.load(&GString::from(path.as_str())) != godot::global::Error::OK {
        return None;
    }
    let mut texture = ImageTexture::new_gd();
    texture.set_image(&image);
    Some(texture)
}

/// Lifetime totals and the badge list for the Progress screen.
#[derive(Clone, Debug, Default)]
pub struct ProgressPage {
    /// Two short lines, not a column of menu rows.
    pub totals: String,
    /// Every badge, earned or not.
    pub badges: Vec<ProgressBadge>,
}

/// One badge on the Progress screen.
#[derive(Clone, Debug)]
pub struct ProgressBadge {
    /// Badge name.
    pub name: String,
    /// One sentence, drawn in the muted colour.
    pub description: String,
    /// The rider has earned it.
    pub earned: bool,
    /// 0 to 1. Earned badges are full.
    pub fraction: f32,
    /// `Unlocks KOM dots kit`, or empty.
    pub kit: String,
}

fn metrics_section_header(label: &str) -> bool {
    matches!(
        label,
        "Totals" | "Routes" | "Records" | "Physiology" | "Trend summary" | "Recent rides"
    )
}

fn style_metrics_label(label: &mut Gd<Label>) {
    label.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
}

fn style_metrics_detail(detail: &mut Gd<Label>) {
    detail.set_clip_text(true);
    detail.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
    detail.set_h_size_flags(SizeFlags::EXPAND_FILL);
    detail.set_horizontal_alignment(godot::global::HorizontalAlignment::RIGHT);
}

struct MetricsRowBlock {
    panel: Gd<PanelContainer>,
    label: Gd<Label>,
    detail: Gd<Label>,
}

impl MetricsRowBlock {
    fn new(parent: &mut Gd<VBoxContainer>, index: usize) -> Self {
        let mut panel = PanelContainer::new_alloc();
        panel.set_name(&format!("MetricsPanel{index}"));
        panel.set_h_size_flags(SizeFlags::EXPAND_FILL);
        panel.set_custom_minimum_size(Vector2::new(0.0, 40.0));
        panel.add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
        let mut row_box = HBoxContainer::new_alloc();
        row_box.set_h_size_flags(SizeFlags::EXPAND_FILL);
        row_box.add_theme_constant_override("separation", 8);
        let mut label = ui_style::label("", Role::MenuItem);
        label.set_name(&format!("MetricsLabel{index}"));
        style_metrics_label(&mut label);
        let mut detail = ui_style::label("", Role::ListValue);
        detail.set_name(&format!("MetricsDetail{index}"));
        detail.add_theme_color_override("font_color", ui_style::MIST);
        style_metrics_detail(&mut detail);
        row_box.add_child(&label);
        row_box.add_child(&detail);
        panel.add_child(&row_box);
        panel.set_mouse_filter(MouseFilter::PASS);
        let row: Gd<Control> = panel.clone().upcast();
        ui_style::ignore_pointer_descendants(&row);
        parent.add_child(&panel);
        Self {
            panel,
            label,
            detail,
        }
    }
}

struct BadgeBlock {
    box_: Gd<VBoxContainer>,
    title: Gd<Label>,
    blurb: Gd<Label>,
    fill: Gd<ColorRect>,
    kit: Gd<Label>,
}

impl BadgeBlock {
    fn new(parent: &mut Gd<VBoxContainer>, index: usize) -> Self {
        let mut box_ = VBoxContainer::new_alloc();
        box_.set_name(&format!("Badge{index}"));
        box_.add_theme_constant_override("separation", 2);
        let title = ui_style::label("", Role::MenuItem);
        let mut blurb = ui_style::label("", Role::Caption);
        blurb.add_theme_color_override("font_color", ui_style::MIST);
        let mut track = ColorRect::new_alloc();
        track.set_custom_minimum_size(Vector2::new(440.0, 8.0));
        track.set_color(ui_style::with_alpha(ui_style::SNOW, 0.22));
        let mut fill = ColorRect::new_alloc();
        fill.set_color(ui_style::SUN);
        fill.set_size(Vector2::new(0.0, 8.0));
        track.add_child(&fill);
        let mut kit = ui_style::label("", Role::Unit);
        kit.add_theme_color_override("font_color", ui_style::MIST);
        box_.add_child(&title);
        box_.add_child(&blurb);
        box_.add_child(&track);
        box_.add_child(&kit);
        parent.add_child(&box_);
        Self {
            box_,
            title,
            blurb,
            fill,
            kit,
        }
    }
}
