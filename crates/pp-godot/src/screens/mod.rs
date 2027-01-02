//! Title, pause, summary, course list, confirm, and toasts.
//!
//! Colours and surfaces come from `ui_style`. Each shell screen uses one
//! layout tier: title rail, rider panel, standard menu, wide data card, or
//! confirm dialog.

use godot::builtin::Side;
use godot::classes::control::{LayoutPreset, MouseFilter, SizeFlags};
use godot::classes::scroll_container::ScrollMode;
use godot::classes::text_server::{AutowrapMode, OverrunBehavior};
use godot::classes::{
    Button, CanvasLayer, ColorRect, Control, HBoxContainer, IControl, Image, ImageTexture, Label,
    MarginContainer, Node, Node3D, PanelContainer, ScrollContainer, StyleBoxEmpty, StyleBoxFlat,
    TextureRect, VBoxContainer,
};
use godot::global::HorizontalAlignment;
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_session::TrendDirection;
use pp_view::shell::{METRICS_ROW_CAP, Screen, ShellRow, ShellView};
use pp_view::together::{self, Page, TogetherView};

use crate::stepper_click;
use crate::ui_rows::{self, shell_row};
use crate::ui_style::{self, Role, Surface, Weight};
use pp_view::menu::Command;

mod route_map;

use route_map::{COURSE_MAP_H, RouteMap};

const TREND_CHART_H: f32 = 184.0;
const SCROLL_GUTTER: i32 = 16;

/// Expanded course preview for the course picker's right pane.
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
    /// Generator editor pins the preview pane heading; `None` on normal picks.
    pub editor_heading: Option<String>,
}

/// Which overlay was painted last, so scroll resets on a real screen change.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Shown {
    Shell(Screen),
    Together(Page),
}

/// Overlay for every screen that is not the settings list.
pub struct Screens {
    layer: Gd<CanvasLayer>,
    scrim: Gd<ColorRect>,
    card: Gd<PanelContainer>,
    close: Gd<Button>,
    split: Gd<HBoxContainer>,
    column: Gd<VBoxContainer>,
    lockup: Gd<HBoxContainer>,
    logo: Gd<TextureRect>,
    wordmark: Gd<Label>,
    title: Gd<Label>,
    rows: Vec<Gd<Label>>,
    row_details: Vec<Gd<Label>>,
    row_marks: Vec<Gd<Label>>,
    row_panels: Vec<Gd<PanelContainer>>,
    spark_pills: Vec<Gd<PanelContainer>>,
    row_scroll: Gd<ScrollContainer>,
    row_list: Gd<VBoxContainer>,
    row_tail: Gd<Control>,
    course_list: Gd<VBoxContainer>,
    course_pin: Gd<MarginContainer>,
    detail: Gd<Label>,
    hints: Gd<Label>,
    figures: Vec<FigureLine>,
    figure_scroll: Gd<ScrollContainer>,
    figure_list: Gd<VBoxContainer>,
    figure_tail: Gd<Control>,
    saved: Gd<Label>,
    saved_folder: Gd<Label>,
    sparks: Vec<[Gd<ColorRect>; 12]>,
    course_pane: Gd<PanelContainer>,
    course_scroll: Gd<ScrollContainer>,
    course_box: Gd<VBoxContainer>,
    course_heading: Gd<Label>,
    course_meta: Gd<Label>,
    course_map: Gd<RouteMap>,
    course_elev: Gd<Label>,
    course_sparks: Vec<Gd<ColorRect>>,
    course_desc: Gd<Label>,
    course_shown: usize,
    progress_scroll: Gd<ScrollContainer>,
    progress_list: Gd<VBoxContainer>,
    progress_totals: Gd<Label>,
    progress_tail: Gd<Control>,
    progress_badges: Vec<BadgeBlock>,
    progress_page: ProgressPage,
    trend_chart: Gd<TrendChart>,
    metrics_scroll: Gd<ScrollContainer>,
    metrics_list: Gd<VBoxContainer>,
    metrics_tail: Gd<Control>,
    metrics_blocks: Vec<MetricsRowBlock>,
    workout_samples: Vec<Vec<f32>>,
    toast_panel: Gd<PanelContainer>,
    toast: Gd<Label>,
    toast_s: f64,
    toasts: bool,
    loading_banner: Option<String>,
    countdown: Gd<Label>,
    together_active: bool,
    pointer_target: Option<Gd<crate::game::Game>>,
    shown: Option<Shown>,
    layout_screen: Screen,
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
        card.set_position(Vector2::new(48.0, 24.0));
        card.set_mouse_filter(MouseFilter::IGNORE);
        style_card(&mut card, None);

        let mut column = VBoxContainer::new_alloc();
        column.set_name("Rows");
        column.add_theme_constant_override("separation", 4);
        column.set_h_size_flags(SizeFlags::EXPAND_FILL);
        column.set_v_size_flags(SizeFlags::EXPAND_FILL);

        let mut lockup = HBoxContainer::new_alloc();
        lockup.set_name("Lockup");
        lockup.add_theme_constant_override("separation", 16);
        lockup.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
        lockup.set_mouse_filter(MouseFilter::IGNORE);

        let mut logo = TextureRect::new_alloc();
        logo.set_name("Logo");
        logo.set_custom_minimum_size(Vector2::new(84.0, 84.0));
        logo.set_h_size_flags(SizeFlags::SHRINK_CENTER);
        logo.set_v_size_flags(SizeFlags::SHRINK_CENTER);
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
        wordmark.set_v_size_flags(SizeFlags::SHRINK_CENTER);
        lockup.add_child(&wordmark);
        column.add_child(&lockup);

        let mut title = ui_style::label("", Role::Title);
        title.set_name("ScreenTitle");
        title.set_autowrap_mode(AutowrapMode::WORD_SMART);
        column.add_child(&title);

        let (mut figure_scroll, mut figure_list) = scrolling("SummaryScroll", 6);
        figure_scroll.set_visible(false);
        let figure_tail = tail("SummaryTail", 8.0);
        figure_list.add_child(&figure_tail);
        column.add_child(&figure_scroll);

        let mut saved = ui_style::label("", Role::Caption);
        saved.set_name("SavedRide");
        saved.set_visible(false);
        saved.set_autowrap_mode(AutowrapMode::WORD_SMART);
        column.add_child(&saved);
        let mut saved_folder = ui_style::label("", Role::Unit);
        saved_folder.set_name("SavedFolder");
        saved_folder.set_visible(false);
        saved_folder.set_autowrap_mode(AutowrapMode::WORD_SMART);
        column.add_child(&saved_folder);

        let mut split = HBoxContainer::new_alloc();
        split.set_name("Split");
        split.add_theme_constant_override("separation", 16);
        split.set_h_size_flags(SizeFlags::EXPAND_FILL);

        let (row_scroll, mut row_list) = scrolling("RowScroll", 4);
        let row_tail = tail("RowTail", 16.0);
        row_list.add_child(&row_tail);
        let mut course_list = VBoxContainer::new_alloc();
        course_list.set_name("CourseList");
        course_list.add_theme_constant_override("separation", 4);
        course_list.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
        course_list.set_v_size_flags(SizeFlags::EXPAND_FILL);
        course_list.set_mouse_filter(MouseFilter::PASS);
        course_list.set_clip_contents(true);
        course_list.set_visible(false);
        let mut course_pin = MarginContainer::new_alloc();
        course_pin.set_name("CourseDirectionPin");
        course_pin.add_theme_constant_override("margin_right", SCROLL_GUTTER);
        course_pin.set_h_size_flags(SizeFlags::EXPAND_FILL);
        course_pin.set_mouse_filter(MouseFilter::IGNORE);
        course_pin.set_visible(false);
        course_list.add_child(&course_pin);
        split.add_child(&row_scroll);

        let mut course_pane = PanelContainer::new_alloc();
        course_pane.set_name("CoursePane");
        course_pane.set_visible(false);
        course_pane.set_mouse_filter(MouseFilter::IGNORE);
        course_pane.set_clip_contents(true);
        let mut course_style = ui_style::surface(Surface::Well);
        ui_style::pad_box(&mut course_style, 16.0, 16.0);
        course_pane.add_theme_stylebox_override("panel", &course_style);
        course_pane.set_h_size_flags(SizeFlags::EXPAND_FILL);
        course_pane.set_v_size_flags(SizeFlags::EXPAND_FILL);

        let mut course_scroll = ScrollContainer::new_alloc();
        course_scroll.set_name("CoursePreviewScroll");
        course_scroll.set_horizontal_scroll_mode(ScrollMode::SHOW_NEVER);
        course_scroll.set_vertical_scroll_mode(ScrollMode::AUTO);
        course_scroll.set_h_size_flags(SizeFlags::EXPAND_FILL);
        course_scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
        let mut course_box = VBoxContainer::new_alloc();
        course_box.set_name("CoursePreview");
        course_box.add_theme_constant_override("separation", 8);
        course_box.set_h_size_flags(SizeFlags::EXPAND_FILL);
        course_box.set_mouse_filter(MouseFilter::IGNORE);

        let mut course_heading = ui_style::label("", Role::Headline);
        course_heading.set_name("CourseHeading");
        course_heading.set_autowrap_mode(AutowrapMode::WORD_SMART);
        course_box.add_child(&course_heading);

        let mut course_meta = ui_style::label("", Role::Unit);
        course_meta.set_name("CourseMeta");
        course_meta.set_autowrap_mode(AutowrapMode::WORD_SMART);
        course_box.add_child(&course_meta);

        let mut course_map = RouteMap::new_alloc();
        course_map.set_name("CourseRouteMap");
        course_box.add_child(&course_map);

        let mut course_elev = ui_style::label("Elevation", Role::Caption);
        course_elev.set_name("CourseElevation");
        course_box.add_child(&course_elev);

        let mut course_spark_row = HBoxContainer::new_alloc();
        course_spark_row.set_name("CourseSparks");
        course_spark_row.add_theme_constant_override("separation", 3);
        course_spark_row.set_custom_minimum_size(Vector2::new(0.0, 48.0));
        let mut course_sparks = Vec::with_capacity(12);
        for _ in 0..12 {
            let mut mark = ColorRect::new_alloc();
            mark.set_custom_minimum_size(Vector2::new(10.0, 8.0));
            mark.set_color(ui_style::with_alpha(ui_style::SNOW, 0.86));
            mark.set_v_size_flags(SizeFlags::SHRINK_END);
            mark.set_mouse_filter(MouseFilter::IGNORE);
            mark.set_visible(false);
            course_spark_row.add_child(&mark);
            course_sparks.push(mark);
        }
        course_box.add_child(&course_spark_row);

        let mut course_desc = ui_style::label("", Role::Body);
        course_desc.set_name("CourseDescription");
        course_desc.set_autowrap_mode(AutowrapMode::WORD_SMART);
        course_desc.set_clip_text(false);
        course_desc.set_text_overrun_behavior(OverrunBehavior::NO_TRIMMING);
        course_desc.set_h_size_flags(SizeFlags::EXPAND_FILL);
        course_desc.add_theme_color_override("font_color", ui_style::MIST);
        course_box.add_child(&course_desc);

        course_scroll.add_child(&course_box);
        course_pane.add_child(&course_scroll);
        split.add_child(&course_pane);
        column.add_child(&split);

        let (mut progress_scroll, mut progress_list) = scrolling("ProgressScroll", 10);
        progress_scroll.set_visible(false);
        let mut progress_totals = ui_style::label("", Role::Body);
        progress_totals.set_name("ProgressTotals");
        progress_totals.add_theme_color_override("font_color", ui_style::MIST);
        progress_totals.set_autowrap_mode(AutowrapMode::WORD_SMART);
        progress_list.add_child(&progress_totals);
        let progress_tail = tail("ProgressTail", 16.0);
        progress_list.add_child(&progress_tail);
        column.add_child(&progress_scroll);

        let mut trend_chart = TrendChart::new_alloc();
        trend_chart.set_name("TrendChart");
        trend_chart.set_visible(false);
        trend_chart.set_h_size_flags(SizeFlags::EXPAND_FILL);
        column.add_child(&trend_chart);

        let (mut metrics_scroll, mut metrics_list) = scrolling("MetricsScroll", 4);
        metrics_scroll.set_visible(false);
        let mut metrics_blocks = Vec::with_capacity(METRICS_ROW_CAP);
        for index in 0..METRICS_ROW_CAP {
            metrics_blocks.push(MetricsRowBlock::new(&mut metrics_list, index));
        }
        let metrics_tail = tail("MetricsTail", 16.0);
        metrics_list.add_child(&metrics_tail);
        column.add_child(&metrics_scroll);

        let mut detail = ui_style::label("", Role::Body);
        detail.set_name("ScreenDetail");
        detail.add_theme_color_override("font_color", ui_style::MIST);
        detail.set_autowrap_mode(AutowrapMode::WORD_SMART);
        column.add_child(&detail);

        let mut hints = ui_style::label(
            &pp_view::prompts::menu_footer(pp_view::prompts::InputMode::Keyboard),
            Role::Unit,
        );
        hints.set_name("Hints");
        hints.set_autowrap_mode(AutowrapMode::WORD_SMART);
        column.add_child(&hints);

        card.add_child(&column);
        layer.add_child(&card);

        let mut toast_panel = PanelContainer::new_alloc();
        toast_panel.set_name("ToastPanel");
        toast_panel.set_anchor(Side::LEFT, 1.0);
        toast_panel.set_anchor(Side::RIGHT, 1.0);
        toast_panel.set_anchor(Side::TOP, 0.0);
        toast_panel.set_anchor(Side::BOTTOM, 0.0);
        toast_panel.set_offset(Side::LEFT, -24.0);
        toast_panel.set_offset(Side::RIGHT, -24.0);
        toast_panel.set_offset(Side::TOP, 24.0);
        toast_panel.set_offset(Side::BOTTOM, 72.0);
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
        countdown.set_anchor(Side::BOTTOM, 0.55);
        countdown.set_horizontal_alignment(HorizontalAlignment::CENTER);
        countdown.set_vertical_alignment(godot::global::VerticalAlignment::CENTER);
        countdown.add_theme_font_size_override("font_size", 120);
        countdown.add_theme_color_override("font_color", ui_style::SNOW);
        countdown.add_theme_color_override("font_outline_color", ui_style::INK);
        countdown.add_theme_constant_override("outline_size", 12);
        countdown.set_mouse_filter(MouseFilter::IGNORE);
        countdown.set_visible(false);
        layer.add_child(&countdown);

        let close = ui_rows::close_button("MenuClose");
        layer.add_child(&close);

        parent.add_child(&layer);
        Self {
            layer,
            scrim,
            card,
            close,
            split,
            column,
            lockup,
            logo,
            wordmark,
            title,
            rows: Vec::new(),
            row_details: Vec::new(),
            row_marks: Vec::new(),
            row_panels: Vec::new(),
            spark_pills: Vec::new(),
            row_scroll,
            row_list,
            row_tail,
            course_list,
            course_pin,
            detail,
            hints,
            figures: Vec::new(),
            figure_scroll,
            figure_list,
            figure_tail,
            saved,
            saved_folder,
            sparks: Vec::new(),
            course_pane,
            course_scroll,
            course_box,
            course_heading,
            course_meta,
            course_map,
            course_elev,
            course_sparks,
            course_desc,
            course_shown: 0,
            progress_scroll,
            progress_list,
            progress_totals,
            progress_tail,
            progress_badges: Vec::new(),
            progress_page: ProgressPage::default(),
            trend_chart,
            metrics_scroll,
            metrics_list,
            metrics_tail,
            metrics_blocks,
            workout_samples: Vec::new(),
            toast_panel,
            toast,
            toast_s: 0.0,
            toasts: true,
            loading_banner: None,
            countdown,
            together_active: false,
            pointer_target: None,
            shown: None,
            layout_screen: Screen::Title,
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
    ///
    /// The target is kept so rows created after this call (the pool grows with
    /// the view) connect the same way.
    pub fn bind_pointer(&mut self, game: &Gd<crate::game::Game>) {
        self.pointer_target = Some(game.clone());
        for (index, panel) in self.row_panels.iter().enumerate() {
            self.connect_screen_row(panel, index);
        }
        for (index, block) in self.metrics_blocks.iter().enumerate() {
            self.connect_screen_row(&block.panel, index);
        }
        let click = Callable::from_object_method(game, "on_menu_close");
        let _ = self.close.connect(&StringName::from("pressed"), &click);
    }

    /// Stepper `◀` / `▶` on a shell list row when the click hit an arrow.
    pub fn stepper_command_at_click(
        &self,
        index: usize,
        panel_local_click: Vector2,
    ) -> Option<Command> {
        let panel = self.row_panels.get(index)?;
        let detail = self.row_details.get(index)?;
        stepper_click::stepper_command_for_row_click(
            panel,
            detail,
            panel_local_click,
            shell_row::ROW_HEIGHT,
        )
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
        self.layout_screen = Screen::Pause;
        self.layer.set_visible(true);
        self.lockup.set_visible(false);
        self.logo.set_visible(false);
        self.wordmark.set_visible(false);
        self.title.set_text(&view.title);
        self.title.set_visible(!view.title.is_empty());
        let address = view.page == Page::Address;
        self.ensure_rows(view.rows.len());
        for (index, row) in view.rows.iter().enumerate() {
            let focused = index == view.selected;
            let painted = ShellRow {
                label: if address {
                    let cursor = view.cursor.unwrap_or(0);
                    together::address_row_label(&row.label, cursor)
                } else {
                    row.label.clone()
                },
                detail: if address {
                    String::new()
                } else {
                    row.detail.clone()
                },
                header: false,
                disclosure: None,
                indent: false,
            };
            self.style_row(index, focused, false, false, &painted);
        }
        self.hide_unused_rows(view.rows.len());
        self.row_scroll.set_visible(true);
        self.progress_scroll.set_visible(false);
        self.metrics_scroll.set_visible(false);
        self.trend_chart.set_visible(false);
        self.figure_scroll.set_visible(false);
        self.course_pane.set_visible(false);
        self.detail.set_text(&view.detail);
        self.detail.set_visible(!view.detail.is_empty());
        self.detail
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.detail.add_theme_constant_override("outline_size", 0);
        self.hints
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.hints.add_theme_constant_override("outline_size", 0);
        self.hints.set_visible(true);
        self.paint_workout_bars(Screen::Title);
        self.saved.set_visible(false);
        self.saved_folder.set_visible(false);
        self.sync_course_direction_pin(false);
        self.apply_layout();
        self.finish_open(Shown::Together(view.page), view.selected);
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
        self.layout_screen = view.screen;
        let on_title = view.screen == Screen::Title;
        self.lockup.set_visible(on_title);
        let show_logo = on_title && self.logo.get_texture().is_some();
        self.logo.set_visible(show_logo);
        self.wordmark.set_visible(on_title);
        self.title.set_text(&view.title);
        self.title.set_visible(!view.title.is_empty());

        let list_screen = !matches!(
            view.screen,
            Screen::Progress | Screen::Metrics | Screen::Trends
        );
        if list_screen {
            self.show_shell_rows(
                &view.rows,
                view.selected,
                on_title,
                view.screen == Screen::Course,
            );
        } else {
            self.hide_unused_rows(0);
        }
        self.row_scroll.set_visible(list_screen);

        let progress = view.screen == Screen::Progress;
        let trends = view.screen == Screen::Trends;
        let metrics_like = view.screen == Screen::Metrics || trends;
        self.progress_scroll.set_visible(progress);
        self.trend_chart.set_visible(trends);
        self.metrics_scroll.set_visible(metrics_like);
        if progress {
            self.paint_progress(view.selected);
        } else if metrics_like {
            self.paint_metrics(&view.rows, view.selected);
        }
        let detail = self
            .loading_banner
            .as_deref()
            .filter(|_| on_title)
            .unwrap_or(view.detail.as_str());
        self.detail.set_text(detail);
        self.detail.set_visible(!detail.is_empty());
        let outline = if on_title { 6 } else { 0 };
        self.detail
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.detail
            .add_theme_constant_override("outline_size", outline);
        self.hints
            .add_theme_color_override("font_outline_color", ui_style::INK);
        self.hints
            .add_theme_constant_override("outline_size", outline);
        self.hints.set_visible(true);
        self.paint_course_pane(view, profiles, course_previews);
        self.paint_workout_bars(view.screen);
        self.paint_figures(view.screen, figures);
        if view.screen != Screen::Summary {
            self.saved.set_visible(false);
            self.saved_folder.set_visible(false);
        }
        let pin_direction = view.screen == Screen::Course
            && view
                .rows
                .first()
                .is_some_and(|row| row.label == "Direction");
        self.sync_course_direction_pin(pin_direction);
        self.apply_layout();
        self.finish_open(Shown::Shell(view.screen), view.selected);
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

    fn connect_screen_row(&self, panel: &Gd<PanelContainer>, index: usize) {
        let Some(game) = self.pointer_target.clone() else {
            return;
        };
        let mut panel = panel.clone();
        let index = Variant::from(index as i64);
        let hover = Callable::from_object_method(&game, "on_screen_hover")
            .bind(std::slice::from_ref(&index));
        let click = Callable::from_object_method(&game, "on_screen_click").bind(&[index]);
        let _ = panel.connect(&StringName::from("mouse_entered"), &hover);
        let _ = panel.connect(&StringName::from("gui_input"), &click);
    }

    fn ensure_rows(&mut self, count: usize) {
        while self.rows.len() < count {
            let index = self.rows.len();
            let built = make_row(index);
            self.row_list.add_child(&built.panel);
            let at = self.row_tail.get_index();
            self.row_list
                .move_child(&built.panel.clone().upcast::<Node>(), at);
            self.connect_screen_row(&built.panel, index);
            self.rows.push(built.label);
            self.row_details.push(built.detail);
            self.row_marks.push(built.mark);
            self.row_panels.push(built.panel);
            self.spark_pills.push(built.pill);
            self.sparks.push(built.sparks);
        }
    }

    fn ensure_metrics(&mut self, count: usize) {
        while self.metrics_blocks.len() < count {
            let index = self.metrics_blocks.len();
            let block = MetricsRowBlock::new(&mut self.metrics_list, index);
            let at = self.metrics_tail.get_index();
            self.metrics_list
                .move_child(&block.panel.clone().upcast::<Node>(), at);
            self.connect_screen_row(&block.panel, index);
            self.metrics_blocks.push(block);
        }
    }

    fn ensure_badges(&mut self, count: usize) {
        while self.progress_badges.len() < count {
            let index = self.progress_badges.len();
            let block = BadgeBlock::new(index);
            self.progress_list.add_child(&block.panel);
            let at = self.progress_tail.get_index();
            self.progress_list
                .move_child(&block.panel.clone().upcast::<Node>(), at);
            self.progress_badges.push(block);
        }
    }

    fn ensure_figures(&mut self, count: usize) {
        while self.figures.len() < count {
            let index = self.figures.len();
            let line = make_figure(index);
            self.figure_list.add_child(&line.row);
            let at = self.figure_tail.get_index();
            self.figure_list
                .move_child(&line.row.clone().upcast::<Node>(), at);
            self.figures.push(line);
        }
    }

    fn node_parent_is<T>(&self, node: &Gd<T>, parent: &Gd<impl Inherits<Node>>) -> bool
    where
        T: Inherits<Node>,
    {
        node.clone()
            .upcast::<Node>()
            .get_parent()
            .is_some_and(|current| current == parent.clone().upcast::<Node>())
    }

    fn reparent_node<T>(&self, node: &Gd<T>, parent: &Gd<impl Inherits<Node>>)
    where
        T: Inherits<Node>,
    {
        if self.node_parent_is(node, parent) {
            return;
        }
        let mut child = node.clone().upcast::<Node>();
        let mut parent_node = parent.clone().upcast::<Node>();
        if child.get_parent().is_some() {
            child.reparent(&parent_node);
        } else {
            parent_node.add_child(&child);
        }
    }

    fn mount_course_list(&mut self) {
        self.reparent_node(&self.course_list, &self.split);
        self.split
            .move_child(&self.course_list.clone().upcast::<Node>(), 0);
        self.reparent_node(&self.row_scroll, &self.course_list);
        self.course_list
            .move_child(&self.course_pin.clone().upcast::<Node>(), 0);
        self.course_list
            .move_child(&self.row_scroll.clone().upcast::<Node>(), 1);
        self.course_list.set_visible(true);
    }

    fn unmount_course_list(&mut self) {
        self.reparent_node(&self.row_scroll, &self.split);
        self.split
            .move_child(&self.row_scroll.clone().upcast::<Node>(), 0);
        if self.node_parent_is(&self.course_list, &self.split) {
            self.split
                .remove_child(&self.course_list.clone().upcast::<Node>());
        }
        self.course_pin.set_visible(false);
        self.course_list.set_visible(false);
    }

    fn pin_direction_row(&mut self) {
        let Some(panel) = self.row_panels.first().cloned() else {
            return;
        };
        self.course_pin.set_visible(true);
        self.reparent_node(&panel, &self.course_pin);
        self.course_list
            .move_child(&self.course_pin.clone().upcast::<Node>(), 0);
        self.course_list
            .move_child(&self.row_scroll.clone().upcast::<Node>(), 1);
    }

    fn unpin_direction_row(&mut self) {
        if let Some(panel) = self.row_panels.first().cloned() {
            self.reparent_node(&panel, &self.row_list);
            self.row_list.move_child(&panel.clone().upcast::<Node>(), 0);
        }
        self.course_pin.set_visible(false);
    }

    /// Pin Direction above the catalog scroll, or restore the shared row list.
    fn sync_course_direction_pin(&mut self, pin: bool) {
        let on_course = self.layout_screen == Screen::Course && !self.together_active;
        if on_course {
            self.mount_course_list();
            if pin {
                self.pin_direction_row();
            } else {
                self.unpin_direction_row();
            }
        } else {
            self.unpin_direction_row();
            self.unmount_course_list();
        }
    }

    fn show_shell_rows(
        &mut self,
        rows: &[ShellRow],
        selected: usize,
        on_title: bool,
        on_course: bool,
    ) {
        self.ensure_rows(rows.len());
        for (index, row) in rows.iter().enumerate() {
            self.style_row(index, index == selected, on_title, on_course, row);
        }
        self.hide_unused_rows(rows.len());
    }

    fn hide_unused_rows(&mut self, used: usize) {
        for index in used..self.rows.len() {
            self.row_panels[index].set_visible(false);
            self.rows[index].set_visible(false);
            self.row_details[index].set_visible(false);
            self.spark_pills[index].set_visible(false);
            if let Some(mark) = self.row_marks.get_mut(index) {
                mark.set_visible(false);
            }
        }
    }

    fn style_row(
        &mut self,
        index: usize,
        focused: bool,
        on_title: bool,
        on_course: bool,
        row: &ShellRow,
    ) {
        let header = row.header;
        let hot = focused && !header;
        let mut panel = self.row_panels[index].clone();
        let mut label = self.rows[index].clone();
        let mut value = self.row_details[index].clone();
        panel.set_visible(true);
        label.set_visible(true);
        label.set_text(&row.label);
        if header {
            ui_style::style_label(&mut label, Role::Caption);
        } else {
            ui_style::style_label(&mut label, Role::MenuItem);
        }
        let label_color = if header {
            ui_style::MIST
        } else if hot {
            ui_style::INK
        } else {
            ui_style::SNOW
        };
        label.add_theme_color_override("font_color", label_color);
        let outline = if on_title && !hot { 6 } else { 0 };
        label.add_theme_color_override("font_outline_color", ui_style::INK);
        label.add_theme_constant_override("outline_size", outline);
        if let Some(mark) = self.row_marks.get_mut(index) {
            ui_rows::paint_disclosure(mark, row.disclosure, hot, outline, on_title);
        }
        let course_name_row = on_course && !header && !row.detail.is_empty();
        if course_name_row {
            shell_row::style_course_picker_name_row(&mut label, &mut value);
            value.set_custom_minimum_size(Vector2::new(
                pp_view::shell::COURSE_PICKER_FACTS_RESERVE_PX,
                0.0,
            ));
        } else {
            shell_row::style_default_name_row(&mut label, &mut value);
            value.set_custom_minimum_size(Vector2::ZERO);
        }
        if row.detail.is_empty() || header {
            value.set_visible(false);
        } else {
            value.set_text(&row.detail);
            value.set_visible(true);
            value.add_theme_color_override(
                "font_color",
                if hot { ui_style::INK } else { ui_style::MIST },
            );
            value.add_theme_color_override("font_outline_color", ui_style::INK);
            value.add_theme_constant_override("outline_size", outline);
        }
        shell_row::apply_panel_style_indent(&mut panel, hot, header, row.indent);
    }

    fn paint_metrics(&mut self, rows: &[ShellRow], selected: usize) {
        self.ensure_metrics(rows.len());
        for index in 0..self.metrics_blocks.len() {
            let Some(row) = rows.get(index) else {
                self.metrics_blocks[index].panel.set_visible(false);
                continue;
            };
            let focused = index == selected && !row.header;
            let mut panel = self.metrics_blocks[index].panel.clone();
            let mut label = self.metrics_blocks[index].label.clone();
            let mut detail = self.metrics_blocks[index].detail.clone();
            panel.set_visible(true);
            label.set_visible(true);
            if row.header {
                label.set_text(&row.label);
                ui_style::style_label(&mut label, Role::Caption);
                label.add_theme_color_override("font_color", ui_style::MIST);
                shell_row::apply_panel_style(&mut panel, false, true);
                panel.set_custom_minimum_size(Vector2::new(0.0, 32.0));
                panel.set_mouse_filter(MouseFilter::IGNORE);
                if row.detail.is_empty() {
                    detail.set_visible(false);
                } else {
                    detail.set_text(&row.detail);
                    detail.set_visible(true);
                    detail.add_theme_color_override("font_color", ui_style::MIST);
                }
            } else {
                label.set_text(&row.label);
                ui_style::style_label(&mut label, Role::MenuItem);
                detail.set_text(&row.detail);
                detail.set_visible(!row.detail.is_empty());
                panel.set_mouse_filter(MouseFilter::PASS);
                let label_color = if focused {
                    ui_style::INK
                } else {
                    ui_style::SNOW
                };
                let detail_color = if focused {
                    ui_style::INK
                } else {
                    ui_style::MIST
                };
                label.add_theme_color_override("font_color", label_color);
                detail.add_theme_color_override("font_color", detail_color);
                shell_row::apply_panel_style(&mut panel, focused, false);
                panel.set_custom_minimum_size(Vector2::new(0.0, shell_row::ROW_HEIGHT));
            }
        }
    }

    fn paint_progress(&mut self, selected: usize) {
        self.progress_totals.set_text(&self.progress_page.totals);
        let badges = self.progress_page.badges.clone();
        self.ensure_badges(badges.len());
        let wrap = (self.content_width(Screen::Progress) - SCROLL_GUTTER as f32 - 24.0).max(80.0);
        for index in 0..self.progress_badges.len() {
            let Some(badge) = badges.get(index) else {
                self.progress_badges[index].panel.set_visible(false);
                continue;
            };
            let focused = index == selected;
            let mut panel = self.progress_badges[index].panel.clone();
            let mut title = self.progress_badges[index].title.clone();
            let mut blurb = self.progress_badges[index].blurb.clone();
            let mut track = self.progress_badges[index].track.clone();
            let mut fill = self.progress_badges[index].fill.clone();
            let mut kit = self.progress_badges[index].kit.clone();
            panel.set_visible(true);
            let mark = if badge.earned { "    ✓" } else { "" };
            title.set_text(&format!("{}{mark}", badge.name));
            blurb.set_text(&badge.description);
            blurb.set_visible(!badge.description.is_empty());
            blurb.set_custom_minimum_size(Vector2::new(wrap, 0.0));
            let fraction = badge.fraction.clamp(0.0, 1.0);
            fill.set_anchor(Side::RIGHT, fraction);
            fill.set_visible(fraction > 0.01);
            if badge.kit.is_empty() {
                kit.set_visible(false);
            } else {
                kit.set_text(&badge.kit);
                kit.set_visible(true);
            }
            if focused {
                shell_row::apply_panel_style(&mut panel, true, false);
                title.add_theme_color_override("font_color", ui_style::INK);
                blurb.add_theme_color_override("font_color", ui_style::INK);
                kit.add_theme_color_override("font_color", ui_style::INK);
                track.set_color(ui_style::with_alpha(ui_style::INK, 0.35));
                fill.set_color(ui_style::NIGHT);
            } else {
                shell_row::apply_panel_style(&mut panel, false, false);
                title.add_theme_color_override(
                    "font_color",
                    if badge.earned {
                        ui_style::GOOD
                    } else {
                        ui_style::SNOW
                    },
                );
                blurb.add_theme_color_override("font_color", ui_style::MIST);
                kit.add_theme_color_override("font_color", ui_style::MIST);
                track.set_color(ui_style::with_alpha(ui_style::SNOW, 0.22));
                fill.set_color(ui_style::SUN);
            }
        }
    }

    fn paint_course_pane(
        &mut self,
        view: &ShellView,
        profiles: &[Vec<(f32, f32)>],
        previews: &[CoursePreview],
    ) {
        let on_course = view.screen == Screen::Course;
        self.course_pane.set_visible(on_course);
        if !on_course {
            return;
        }
        if let Some(pin) = previews
            .iter()
            .position(|preview| preview.editor_heading.is_some())
        {
            self.course_shown = pin;
        } else if view.selected > 0 {
            let catalog = view.selected - 1;
            if catalog < previews.len() {
                self.course_shown = catalog;
            }
        }
        if previews.is_empty() {
            self.course_heading.set_text("");
            self.course_meta.set_text("");
            self.course_desc.set_text("");
            self.course_elev.set_visible(false);
            self.course_map.set_visible(false);
            self.course_map.bind_mut().set_route(&[], "", false);
            for mark in &mut self.course_sparks {
                mark.set_visible(false);
            }
            return;
        }
        let index = self.course_shown.min(previews.len() - 1);
        let preview = &previews[index];
        let list_row = index + 1;
        let heading = preview
            .editor_heading
            .clone()
            .or_else(|| view.rows.get(list_row).map(|row| row.label.clone()))
            .unwrap_or_default();
        let meta = preview.meta.clone();
        let description = preview.description.clone();
        let points = preview.map_points.clone();
        let theme = preview.theme.clone();
        let reversed = preview.reversed;
        let heights = profiles
            .get(index)
            .filter(|profile| profile.len() >= 2)
            .map(|profile| spark_heights(profile));
        self.course_heading.set_text(&heading);
        self.course_meta.set_text(&meta);
        self.course_desc.set_text(&description);
        let show_profile = heights.is_some();
        let show_map = !points.is_empty();
        self.course_elev.set_visible(show_profile);
        if let Some(mut row) = self
            .course_sparks
            .first()
            .and_then(|mark| mark.get_parent())
            .and_then(|node| node.try_cast::<HBoxContainer>().ok())
        {
            row.set_visible(show_profile);
        }
        self.course_map.set_visible(show_map);
        self.course_map
            .bind_mut()
            .set_route(&points, &theme, reversed);
        for (bar, mark) in self.course_sparks.iter_mut().enumerate() {
            let Some(heights) = heights else {
                mark.set_visible(false);
                continue;
            };
            mark.set_visible(true);
            let height = 8.0 + heights[bar] * 36.0;
            mark.set_custom_minimum_size(Vector2::new(10.0, height));
            mark.set_color(ui_style::with_alpha(ui_style::SNOW, 0.86));
        }
    }

    fn paint_workout_bars(&mut self, screen: Screen) {
        let show = screen == Screen::Workout;
        for index in 0..self.sparks.len() {
            let row_visible = self
                .row_panels
                .get(index)
                .is_some_and(|panel| panel.is_visible());
            let samples = if show && row_visible {
                self.workout_samples.get(index).cloned()
            } else {
                None
            };
            let active = samples.as_ref().is_some_and(|row| !row.is_empty());
            self.spark_pills[index].set_visible(show && row_visible && active);
            for (bar, mark) in self.sparks[index].iter_mut().enumerate() {
                let Some(value) = samples.as_ref().and_then(|row| row.get(bar)).copied() else {
                    mark.set_visible(false);
                    continue;
                };
                mark.set_visible(true);
                mark.set_custom_minimum_size(Vector2::new(5.0, workout_bar_height(value)));
                mark.set_color(workout_bar_color(value));
            }
        }
    }

    fn paint_figures(&mut self, screen: Screen, figures: &[(String, String)]) {
        let show = screen == Screen::Summary && !figures.is_empty();
        self.figure_scroll.set_visible(show);
        if !show {
            return;
        }
        self.ensure_figures(figures.len());
        for index in 0..self.figures.len() {
            if let Some((caption, value)) = figures.get(index) {
                self.figures[index].row.set_visible(true);
                self.figures[index].caption.set_text(caption);
                self.figures[index].value.set_text(value);
            } else {
                self.figures[index].row.set_visible(false);
            }
        }
    }

    /// Resize after the saved-file line appears.
    fn fit_card(&mut self) {
        if self.layer.is_visible() {
            self.apply_layout();
        }
    }

    fn content_width(&self, screen: Screen) -> f32 {
        let outer = panel_width(screen, self.viewport_size());
        if screen == Screen::Title {
            outer
        } else {
            (outer - ui_style::space::PANEL as f32 * 2.0).max(160.0)
        }
    }

    fn apply_layout(&mut self) {
        let screen = if self.together_active {
            Screen::Pause
        } else {
            self.layout_screen
        };
        let vp = self.viewport_size();
        self.reset_flex();
        self.paint_card_chrome(screen);
        let width = panel_width(screen, vp);
        let x = panel_x(screen, vp, width);
        let inner = if screen == Screen::Title {
            width
        } else {
            (width - ui_style::space::PANEL as f32 * 2.0).max(160.0)
        };
        self.apply_wrap_width(inner);
        self.column
            .set_custom_minimum_size(Vector2::new(inner, 0.0));
        match screen {
            Screen::Title => {
                // The collapsed title rail fits in 800 px. AUTO still draws a track
                // when the list is only a pixel taller than the viewport.
                self.row_scroll
                    .set_vertical_scroll_mode(ScrollMode::SHOW_NEVER);
                self.layout_fit(width, x, vp, title_y, (vp.y - 40.0).max(200.0));
            }
            Screen::RiderBike => self.layout_fit(width, x, vp, rider_y, (vp.y - 124.0).max(200.0)),
            Screen::Pause | Screen::NetRiders => {
                self.layout_fit(width, x, vp, standard_y, standard_max(vp.y))
            }
            Screen::ConfirmEnd | Screen::ConfirmQuit | Screen::ConfirmRestart => {
                self.layout_fit(width, x, vp, confirm_y, (vp.y - 96.0).max(180.0));
            }
            Screen::Course => self.layout_course(width, vp, inner),
            Screen::Summary => self.layout_summary(width, vp),
            Screen::Trends => self.layout_trends(width, vp, inner),
            Screen::Metrics => self.layout_fill(width, vp, screen, Fill::Metrics),
            Screen::Progress => self.layout_fill(width, vp, screen, Fill::Progress),
            Screen::Workout => self.layout_fill(width, vp, screen, Fill::Rows),
            Screen::Riding | Screen::Settings => {}
        }
        self.place_close(screen);
    }

    fn place_close(&mut self, screen: Screen) {
        if screen == Screen::Title && !self.together_active {
            self.close.set_visible(false);
            return;
        }
        ui_rows::place_close(
            &mut self.close,
            self.card.get_position(),
            self.card.get_size(),
        );
    }

    fn reset_flex(&mut self) {
        let shrink = SizeFlags::SHRINK_BEGIN;
        self.split.set_v_size_flags(shrink);
        self.row_scroll.set_h_size_flags(SizeFlags::EXPAND_FILL);
        self.row_scroll.set_v_size_flags(shrink);
        self.row_scroll.set_vertical_scroll_mode(ScrollMode::AUTO);
        self.row_scroll.set_custom_minimum_size(Vector2::ZERO);
        self.course_list.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
        self.course_list.set_v_size_flags(shrink);
        self.course_list.set_custom_minimum_size(Vector2::ZERO);
        self.course_pin.set_custom_minimum_size(Vector2::ZERO);
        self.figure_scroll.set_v_size_flags(shrink);
        self.figure_scroll.set_custom_minimum_size(Vector2::ZERO);
        self.progress_scroll.set_v_size_flags(shrink);
        self.progress_scroll.set_custom_minimum_size(Vector2::ZERO);
        self.metrics_scroll.set_v_size_flags(shrink);
        self.metrics_scroll.set_custom_minimum_size(Vector2::ZERO);
        self.trend_chart.set_v_size_flags(shrink);
        if !self.trend_chart.is_visible() {
            self.trend_chart.set_custom_minimum_size(Vector2::ZERO);
        }
        self.course_pane.set_v_size_flags(shrink);
        self.course_pane.set_h_size_flags(SizeFlags::EXPAND_FILL);
        self.course_pane.set_custom_minimum_size(Vector2::ZERO);
        self.course_scroll.set_v_size_flags(shrink);
        self.course_scroll.set_custom_minimum_size(Vector2::ZERO);
    }

    fn paint_card_chrome(&mut self, screen: Screen) {
        self.scrim
            .set_color(ui_style::with_alpha(ui_style::INK, scrim_alpha(screen)));
        let surface = match screen {
            Screen::Title => None,
            Screen::ConfirmEnd | Screen::ConfirmQuit | Screen::ConfirmRestart => {
                Some(Surface::Dialog)
            }
            _ => Some(Surface::Menu),
        };
        style_card(&mut self.card, surface);
    }

    fn apply_wrap_width(&mut self, width: f32) {
        let wide = Vector2::new(width, 0.0);
        self.title.set_custom_minimum_size(wide);
        self.detail.set_custom_minimum_size(wide);
        self.hints.set_custom_minimum_size(wide);
        self.saved.set_custom_minimum_size(wide);
        self.saved_folder.set_custom_minimum_size(wide);
        let totals = (width - SCROLL_GUTTER as f32).max(80.0);
        self.progress_totals
            .set_custom_minimum_size(Vector2::new(totals, 0.0));
    }

    fn layout_fit(
        &mut self,
        width: f32,
        x: f32,
        vp: Vector2,
        y_of: fn(f32, f32) -> f32,
        max_h: f32,
    ) {
        let height = self.fit_height(width, max_h);
        let y = pin_y(vp.y, y_of(vp.y, height), height);
        self.place(x, y, width, height);
    }

    /// Card hugs the row list, then the list scrolls once the tier max is hit.
    fn fit_height(&mut self, width: f32, max_h: f32) -> f32 {
        let content = self.row_list.get_combined_minimum_size().y;
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(0.0, content));
        self.card.set_custom_minimum_size(Vector2::new(width, 0.0));
        let measured = self.card.get_combined_minimum_size().y.max(120.0);
        if measured <= max_h {
            return measured;
        }
        let scroll_h = (content - (measured - max_h)).max(72.0);
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(0.0, scroll_h));
        max_h
    }

    fn course_card_chrome_height(&self) -> f32 {
        let mut h = 0.0;
        let mut slots = 0u32;
        for height in [
            label_slot(&self.title),
            label_slot(&self.detail),
            label_slot(&self.hints),
        ] {
            if height > 0.0 {
                h += height;
                slots += 1;
            }
        }
        if slots > 0 {
            slots += 1;
        }
        h + column_separation_gaps(slots)
    }

    fn layout_course(&mut self, width: f32, vp: Vector2, inner: f32) {
        let height = wide_height(Screen::Course, vp.y);
        let (left, right) = course_columns(inner);
        let inner_h = inner_menu_height(height);
        let chrome = self.course_card_chrome_height();
        let split_h = (inner_h - chrome).max(MIN_SCROLL_VIEWPORT);
        self.split.set_v_size_flags(SizeFlags::EXPAND_FILL);
        self.split
            .set_custom_minimum_size(Vector2::new(0.0, split_h));
        self.course_list.set_h_size_flags(SizeFlags::SHRINK_BEGIN);
        self.course_list.set_v_size_flags(SizeFlags::EXPAND_FILL);
        self.course_list
            .set_custom_minimum_size(Vector2::new(left, 0.0));
        self.course_pin
            .set_custom_minimum_size(Vector2::new(left, 0.0));
        let pin_h = if self.course_pin.is_visible() {
            self.row_panels
                .first()
                .map(|panel| {
                    panel
                        .get_combined_minimum_size()
                        .y
                        .max(shell_row::ROW_HEIGHT)
                })
                .unwrap_or(shell_row::ROW_HEIGHT)
        } else {
            0.0
        };
        let pin_gap = if pin_h > 0.0 { 4.0 } else { 0.0 };
        let list_h = (split_h - pin_h - pin_gap).max(MIN_SCROLL_VIEWPORT);
        self.row_scroll.set_h_size_flags(SizeFlags::EXPAND_FILL);
        self.row_scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(0.0, list_h));
        self.course_pane.set_h_size_flags(SizeFlags::EXPAND_FILL);
        self.course_pane.set_v_size_flags(SizeFlags::EXPAND_FILL);
        self.course_pane
            .set_custom_minimum_size(Vector2::new(right, 0.0));
        let blurb_wrap = pp_view::shell::course_picker_blurb_wrap_width(right);
        let preview_w = blurb_wrap.clamp(140.0, 480.0);
        self.course_box
            .set_custom_minimum_size(Vector2::new(blurb_wrap, 0.0));
        self.course_map
            .set_custom_minimum_size(Vector2::new(preview_w, COURSE_MAP_H));
        self.course_map
            .set_size(Vector2::new(preview_w, COURSE_MAP_H));
        self.course_desc
            .set_custom_minimum_size(Vector2::new(blurb_wrap, 0.0));
        self.course_meta
            .set_custom_minimum_size(Vector2::new(blurb_wrap, 0.0));
        self.course_heading
            .set_custom_minimum_size(Vector2::new(blurb_wrap, 0.0));
        let scroll_h =
            (split_h - pp_view::shell::COURSE_PICKER_PREVIEW_WELL_PAD_PX).max(MIN_SCROLL_VIEWPORT);
        budget_scroll_viewport(&mut self.course_scroll, &self.course_box, scroll_h, 0.0);
        self.course_scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
        self.course_map.queue_redraw();
        let y = pin_y(vp.y, (vp.y - height) * 0.5, height);
        self.place(panel_x(Screen::Course, vp, width), y, width, height);
    }

    fn layout_summary(&mut self, width: f32, vp: Vector2) {
        let height = wide_height(Screen::Summary, vp.y);
        let actions = self.row_list.get_combined_minimum_size().y;
        let action_h = actions.min(240.0);
        self.row_scroll
            .set_custom_minimum_size(Vector2::new(0.0, action_h));
        self.row_scroll.set_v_size_flags(SizeFlags::SHRINK_BEGIN);
        let reserved = self.summary_chrome_height(action_h);
        budget_scroll_viewport(
            &mut self.figure_scroll,
            &self.figure_list,
            inner_menu_height(height),
            reserved,
        );
        let y = pin_y(vp.y, (vp.y - height) * 0.5, height);
        self.place(panel_x(Screen::Summary, vp, width), y, width, height);
    }

    fn layout_trends(&mut self, width: f32, vp: Vector2, inner: f32) {
        let height = wide_height(Screen::Trends, vp.y);
        self.trend_chart
            .set_custom_minimum_size(Vector2::new(inner, TREND_CHART_H));
        self.trend_chart
            .set_size(Vector2::new(inner, TREND_CHART_H));
        self.trend_chart.set_h_size_flags(SizeFlags::EXPAND_FILL);
        self.trend_chart.set_v_size_flags(SizeFlags::SHRINK_BEGIN);
        self.trend_chart.queue_redraw();
        let reserved = self.trends_chrome_height();
        budget_scroll_viewport(
            &mut self.metrics_scroll,
            &self.metrics_list,
            inner_menu_height(height),
            reserved,
        );
        let y = pin_y(vp.y, (vp.y - height) * 0.5, height);
        self.place(panel_x(Screen::Trends, vp, width), y, width, height);
    }

    fn summary_chrome_height(&self, action_h: f32) -> f32 {
        let mut h = 0.0;
        let mut slots = 0u32;
        for height in [
            label_slot(&self.title),
            label_slot(&self.saved),
            label_slot(&self.saved_folder),
            if self.row_scroll.is_visible() {
                action_h
            } else {
                0.0
            },
            label_slot(&self.detail),
            label_slot(&self.hints),
        ] {
            if height > 0.0 {
                h += height;
                slots += 1;
            }
        }
        if self.figure_scroll.is_visible() {
            slots += 1;
        }
        h += column_separation_gaps(slots);
        h
    }

    fn trends_chrome_height(&self) -> f32 {
        let mut h = 0.0;
        let mut slots = 0u32;
        for height in [
            label_slot(&self.title),
            if self.trend_chart.is_visible() {
                TREND_CHART_H
            } else {
                0.0
            },
            label_slot(&self.detail),
            label_slot(&self.hints),
        ] {
            if height > 0.0 {
                h += height;
                slots += 1;
            }
        }
        if self.metrics_scroll.is_visible() {
            slots += 1;
        }
        h += column_separation_gaps(slots);
        h
    }

    fn layout_fill(&mut self, width: f32, vp: Vector2, screen: Screen, fill: Fill) {
        let height = wide_height(screen, vp.y);
        match fill {
            Fill::Metrics => {
                self.metrics_scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
            }
            Fill::Progress => {
                self.progress_scroll
                    .set_v_size_flags(SizeFlags::EXPAND_FILL);
            }
            Fill::Rows => {
                self.split.set_v_size_flags(SizeFlags::EXPAND_FILL);
                self.row_scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
            }
        }
        let y = pin_y(vp.y, (vp.y - height) * 0.5, height);
        self.place(panel_x(screen, vp, width), y, width, height);
    }

    fn place(&mut self, x: f32, y: f32, width: f32, height: f32) {
        self.card.set_position(Vector2::new(x, y));
        self.card.set_size(Vector2::new(width, height));
        self.card
            .set_custom_minimum_size(Vector2::new(width, height));
    }

    fn finish_open(&mut self, shown: Shown, selected: usize) {
        let reset = self.shown != Some(shown) || selected == 0;
        self.shown = Some(shown);
        if reset {
            self.zero_scrolls();
        }
        if selected == 0 {
            return;
        }
        match shown {
            Shown::Shell(Screen::Progress) => {
                if let Some(panel) = self
                    .progress_badges
                    .get(selected)
                    .map(|block| block.panel.clone())
                {
                    scroll_clearance(&mut self.progress_scroll, &panel, 8.0);
                }
            }
            Shown::Shell(Screen::Metrics) | Shown::Shell(Screen::Trends) => {
                if let Some(panel) = self
                    .metrics_blocks
                    .get(selected)
                    .map(|block| block.panel.clone())
                {
                    scroll_clearance(&mut self.metrics_scroll, &panel, 8.0);
                }
            }
            _ => {
                if let Some(panel) = self
                    .row_panels
                    .get(selected)
                    .cloned()
                    .filter(|panel| panel.is_visible())
                {
                    scroll_clearance(&mut self.row_scroll, &panel, 8.0);
                }
            }
        }
    }

    fn zero_scrolls(&mut self) {
        self.row_scroll.set_v_scroll(0);
        self.row_scroll.set_h_scroll(0);
        self.metrics_scroll.set_v_scroll(0);
        self.metrics_scroll.set_h_scroll(0);
        self.progress_scroll.set_v_scroll(0);
        self.progress_scroll.set_h_scroll(0);
        self.figure_scroll.set_v_scroll(0);
        self.figure_scroll.set_h_scroll(0);
        self.course_scroll.set_v_scroll(0);
        self.course_scroll.set_h_scroll(0);
    }

    fn viewport_size(&self) -> Vector2 {
        self.layer
            .get_viewport()
            .map(|viewport| viewport.get_visible_rect().size)
            .filter(|size| size.x > 1.0 && size.y > 1.0)
            .unwrap_or(Vector2::new(1280.0, 800.0))
    }
}

enum Fill {
    Metrics,
    Progress,
    Rows,
}

fn title_y(_: f32, _: f32) -> f32 {
    24.0
}

fn rider_y(_: f32, _: f32) -> f32 {
    92.0
}

fn standard_y(vp_y: f32, height: f32) -> f32 {
    if height < 420.0 {
        (vp_y - height) * 0.5
    } else {
        72.0
    }
}

fn confirm_y(vp_y: f32, height: f32) -> f32 {
    (vp_y - height) * 0.5 - 16.0
}

fn pin_y(vp_y: f32, y: f32, height: f32) -> f32 {
    let floor = 16.0;
    let ceil = (vp_y - height - 16.0).max(floor);
    if ceil <= floor {
        return floor;
    }
    y.clamp(floor, ceil)
}

fn standard_max(vp_y: f32) -> f32 {
    656.0_f32.min((vp_y - 48.0).max(200.0))
}

fn wide_height(screen: Screen, vp_y: f32) -> f32 {
    let cap: f32 = if screen == Screen::Course {
        668.0
    } else {
        660.0
    };
    cap.min((vp_y - 96.0).max(200.0))
}

const MIN_SCROLL_VIEWPORT: f32 = 72.0;

fn inner_menu_height(card_h: f32) -> f32 {
    (card_h - ui_style::space::PANEL as f32 * 2.0).max(120.0)
}

fn column_separation_gaps(visible_children: u32) -> f32 {
    let gaps = visible_children.saturating_sub(1);
    gaps as f32 * 4.0
}

fn label_slot(label: &Gd<Label>) -> f32 {
    if label.is_visible() {
        label.get_combined_minimum_size().y
    } else {
        0.0
    }
}

fn budget_scroll_viewport(
    scroll: &mut Gd<ScrollContainer>,
    list: &Gd<VBoxContainer>,
    inner_h: f32,
    reserved_h: f32,
) {
    let content = list.get_combined_minimum_size().y;
    let available = (inner_h - reserved_h).max(MIN_SCROLL_VIEWPORT);
    let viewport_h = content.min(available);
    scroll.set_custom_minimum_size(Vector2::new(0.0, viewport_h));
    scroll.set_v_size_flags(SizeFlags::EXPAND_FILL);
}

fn panel_width(screen: Screen, vp: Vector2) -> f32 {
    let limit = (vp.x - 64.0).max(240.0);
    match screen {
        Screen::Title => 430.0_f32.min(limit),
        Screen::RiderBike => 460.0_f32.min(limit),
        Screen::Pause | Screen::NetRiders => 840.0_f32.min(limit),
        Screen::Course => 1100.0_f32.min(limit),
        Screen::ConfirmEnd | Screen::ConfirmQuit | Screen::ConfirmRestart => 560.0_f32.min(limit),
        _ => 960.0_f32.min(limit),
    }
}

fn panel_x(screen: Screen, vp: Vector2, width: f32) -> f32 {
    match screen {
        Screen::Title => 48.0,
        Screen::RiderBike => 40.0,
        _ => (vp.x - width) * 0.5,
    }
}

fn scrim_alpha(screen: Screen) -> f32 {
    match screen {
        Screen::Title => 0.0,
        Screen::RiderBike => 0.12,
        Screen::Pause | Screen::NetRiders => 0.66,
        Screen::ConfirmEnd | Screen::ConfirmQuit | Screen::ConfirmRestart => 0.60,
        Screen::Course | Screen::Summary => 0.74,
        Screen::Trends => 0.70,
        Screen::Workout | Screen::Metrics | Screen::Progress => 0.72,
        Screen::Riding | Screen::Settings => 0.0,
    }
}

fn course_columns(inner: f32) -> (f32, f32) {
    pp_view::shell::course_picker_columns(inner)
}

fn style_card(card: &mut Gd<PanelContainer>, surface: Option<Surface>) {
    match surface {
        None => {
            card.add_theme_stylebox_override("panel", &StyleBoxEmpty::new_gd());
        }
        Some(kind) => {
            ui_rows::style_overlay_panel(card, kind);
        }
    }
}

fn scrolling(name: &str, separation: i32) -> (Gd<ScrollContainer>, Gd<VBoxContainer>) {
    let mut scroll = ScrollContainer::new_alloc();
    scroll.set_name(name);
    scroll.set_horizontal_scroll_mode(ScrollMode::SHOW_NEVER);
    scroll.set_vertical_scroll_mode(ScrollMode::AUTO);
    scroll.set_h_size_flags(SizeFlags::EXPAND_FILL);
    let mut margin = MarginContainer::new_alloc();
    margin.set_name(&format!("{name}Gutter"));
    margin.add_theme_constant_override("margin_right", SCROLL_GUTTER);
    margin.set_h_size_flags(SizeFlags::EXPAND_FILL);
    margin.set_v_size_flags(SizeFlags::SHRINK_BEGIN);
    margin.set_mouse_filter(MouseFilter::IGNORE);
    let mut list = VBoxContainer::new_alloc();
    list.set_name(&format!("{name}List"));
    list.add_theme_constant_override("separation", separation);
    list.set_h_size_flags(SizeFlags::EXPAND_FILL);
    list.set_v_size_flags(SizeFlags::SHRINK_BEGIN);
    list.set_mouse_filter(MouseFilter::PASS);
    margin.add_child(&list);
    scroll.add_child(&margin);
    (scroll, list)
}

fn tail(name: &str, height: f32) -> Gd<Control> {
    let mut tail = Control::new_alloc();
    tail.set_name(name);
    tail.set_custom_minimum_size(Vector2::new(0.0, height));
    tail.set_mouse_filter(MouseFilter::IGNORE);
    tail
}

struct BuiltRow {
    panel: Gd<PanelContainer>,
    mark: Gd<Label>,
    label: Gd<Label>,
    detail: Gd<Label>,
    pill: Gd<PanelContainer>,
    sparks: [Gd<ColorRect>; 12],
}

fn make_row(index: usize) -> BuiltRow {
    let mut panel = shell_row::row_panel(&format!("ScreenPanel{index}"));

    let mut header = HBoxContainer::new_alloc();
    header.set_name(&format!("ScreenRowHeader{index}"));
    header.add_theme_constant_override("separation", 12);
    header.set_mouse_filter(MouseFilter::IGNORE);

    let mark = ui_rows::disclosure_label(&format!("ScreenRowMark{index}"));
    header.add_child(&mark);

    let label = shell_row::primary_label(&format!("ScreenRow{index}"));
    header.add_child(&label);

    let mut pill = PanelContainer::new_alloc();
    pill.set_name(&format!("ScreenSparkPill{index}"));
    pill.set_custom_minimum_size(Vector2::new(98.0, 30.0));
    pill.set_v_size_flags(SizeFlags::SHRINK_CENTER);
    pill.set_h_size_flags(SizeFlags::SHRINK_CENTER);
    pill.add_theme_stylebox_override("panel", &spark_pill_style());
    pill.set_mouse_filter(MouseFilter::IGNORE);
    pill.set_visible(false);
    let mut spark_box = HBoxContainer::new_alloc();
    spark_box.add_theme_constant_override("separation", 2);
    spark_box.set_mouse_filter(MouseFilter::IGNORE);
    let sparks = std::array::from_fn(|_| {
        let mut mark = ColorRect::new_alloc();
        mark.set_custom_minimum_size(Vector2::new(5.0, 4.0));
        mark.set_color(ui_style::SNOW);
        mark.set_v_size_flags(SizeFlags::SHRINK_END);
        mark.set_mouse_filter(MouseFilter::IGNORE);
        mark.set_visible(false);
        spark_box.add_child(&mark);
        mark
    });
    pill.add_child(&spark_box);
    header.add_child(&pill);

    let detail = shell_row::detail_label(&format!("ScreenRowDetail{index}"));
    header.add_child(&detail);

    panel.add_child(&header);
    shell_row::wire_row_pointer(&panel);
    BuiltRow {
        panel,
        mark,
        label,
        detail,
        pill,
        sparks,
    }
}

fn spark_pill_style() -> Gd<StyleBoxFlat> {
    let mut style = ui_style::surface(Surface::Well);
    style.set_corner_radius_all(6);
    ui_style::pad_box(&mut style, 4.0, 4.0);
    style
}

fn workout_bar_height(value: f32) -> f32 {
    if value < 0.0 {
        return 4.0;
    }
    let t = (value / 1.5).clamp(0.0, 1.0);
    (4.0 + t * 18.0).clamp(4.0, 22.0)
}

fn workout_bar_color(value: f32) -> Color {
    if value < 0.0 {
        ui_style::MIST
    } else if value < 0.76 {
        ui_style::GOOD
    } else if value < 0.91 {
        ui_style::WARN
    } else if value < 1.06 {
        ui_style::SUN
    } else {
        ui_style::BAD
    }
}

struct FigureLine {
    row: Gd<HBoxContainer>,
    caption: Gd<Label>,
    value: Gd<Label>,
}

fn make_figure(index: usize) -> FigureLine {
    let mut row = HBoxContainer::new_alloc();
    row.set_name(&format!("Figure{index}"));
    row.add_theme_constant_override("separation", 12);
    row.set_mouse_filter(MouseFilter::IGNORE);
    let mut caption = ui_style::label("", Role::Row);
    caption.set_name(&format!("FigureCaption{index}"));
    caption.set_h_size_flags(SizeFlags::EXPAND_FILL);
    caption.set_clip_text(true);
    caption.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
    let mut value = ui_style::label("", Role::ListValue);
    value.set_name(&format!("FigureValue{index}"));
    value.set_h_size_flags(SizeFlags::SHRINK_END);
    value.set_horizontal_alignment(HorizontalAlignment::RIGHT);
    row.add_child(&caption);
    row.add_child(&value);
    FigureLine {
        row,
        caption,
        value,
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
            .set_custom_minimum_size(Vector2::new(0.0, TREND_CHART_H));
        self.base_mut().set_h_size_flags(SizeFlags::EXPAND_FILL);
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
            Vector2::new(12.0, 20.0),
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
                Vector2::new(w - 12.0, 20.0),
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
                Vector2::new(w * 0.5, h * 0.55),
                "Finish 2+ rides to chart power & efficiency trends",
                15,
                ui_style::MIST,
                HorizontalAlignment::CENTER,
            );
            return;
        }

        // Headline sits at y = 20. The plot starts at 58 so watt labels
        // have a gap under that line, and dates sit on the bottom edge.
        let plot_top = 58.0_f32.min((h - 48.0).max(36.0));
        let plot_bottom = (h - 28.0).max(plot_top + 32.0);
        let date_y = h - 10.0;
        let plot_h = (plot_bottom - plot_top).max(1.0);
        let bar_span = (plot_h - 16.0).max(4.0);

        let ftp_font = ui_style::font_text(Weight::Medium);
        let ftp_text = data.ftp_frac.map(|_| format!("FTP {}", data.ftp_w));
        let ftp_text_w = ftp_text
            .as_deref()
            .map(|text| chart_text_width(&ftp_font, text, 11))
            .unwrap_or(0.0);
        let left = if ftp_text_w > 0.0 {
            12.0 + ftp_text_w + 10.0
        } else {
            14.0
        };
        let right = (w - 14.0).max(left + 24.0);
        let ftp_y = data
            .ftp_frac
            .map(|frac| plot_bottom - frac.clamp(0.0, 1.0) * plot_h);

        self.base_mut()
            .draw_line_ex(
                Vector2::new(left, plot_bottom),
                Vector2::new(right, plot_bottom),
                ui_style::with_alpha(ui_style::SNOW, 0.16),
            )
            .width(1.0)
            .antialiased(true)
            .done();

        if let (Some(text), Some(line)) = (ftp_text.as_deref(), ftp_y) {
            draw_dashed_hline(
                self,
                line,
                left,
                right,
                ui_style::with_alpha(ui_style::SUN, 0.45),
                1.5,
            );
            let above = line - 14.0;
            let label_y = if above >= plot_top + 2.0 {
                above
            } else {
                (line + 14.0).min(plot_bottom - 2.0)
            };
            draw_chart_text(
                self,
                &ftp_font,
                Vector2::new(12.0, label_y),
                text,
                11,
                ui_style::with_alpha(ui_style::SUN, 0.9),
                HorizontalAlignment::LEFT,
            );
        }

        let n = data.bars.len();
        let slot = (right - left) / (n.max(1) as f32);
        let bar_w = (slot * 0.56).clamp(8.0, 34.0);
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
            let bh = (bar.power_frac.clamp(0.0, 1.0) * bar_span).max(4.0);
            let fill_alpha = if i == latest { 1.0 } else { 0.88 };
            let mut zone = ui_style::zone_color(bar.zone_index);
            zone.a *= fill_alpha;
            let x0 = cx - bar_w * 0.5;
            let y0 = plot_bottom - bh;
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
                Vector2::new(cx, date_y),
                &bar.date_short,
                12,
                date_color,
                HorizontalAlignment::CENTER,
            );

            let show_watts = i == latest || Some(i) == tallest;
            if show_watts {
                let watts = format!("{}", bar.power_w.round() as u16);
                let baseline = watt_baseline(y0, ftp_y, plot_top, plot_bottom);
                let color = if baseline > y0 {
                    ui_style::INK
                } else {
                    ui_style::SNOW
                };
                draw_chart_text(
                    self,
                    &watts_font,
                    Vector2::new(cx, baseline),
                    &watts,
                    12,
                    color,
                    HorizontalAlignment::CENTER,
                );
            }
        }

        let mut points: Vec<Vector2> = Vec::new();
        for (i, bar) in data.bars.iter().enumerate() {
            if let Some(ef_frac) = bar.ef_frac {
                let cx = left + slot * (i as f32 + 0.5);
                points.push(Vector2::new(
                    cx,
                    plot_bottom - ef_frac.clamp(0.0, 1.0) * plot_h,
                ));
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
    fn set_data(&mut self, data: pp_view::shell::TrendsChartData) {
        if self.data != data {
            self.data = data;
            self.base_mut().queue_redraw();
        }
    }
}

/// Watt-label baseline. Stays under `plot_top`, and steps off the FTP line.
fn watt_baseline(bar_top: f32, ftp_y: Option<f32>, plot_top: f32, plot_bottom: f32) -> f32 {
    let mut baseline = bar_top - 4.0;
    if let Some(line) = ftp_y
        && (baseline - line).abs() < 14.0
    {
        let above = line - 16.0;
        if above >= plot_top + 12.0 {
            baseline = above;
        } else {
            baseline = (bar_top + 14.0).min(plot_bottom - 4.0);
        }
    }
    if baseline < plot_top + 12.0 {
        baseline = (bar_top + 14.0).min(plot_bottom - 4.0);
    }
    baseline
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

fn style_metrics_label(label: &mut Gd<Label>) {
    // `clip_text` reports a zero minimum width. SHRINK_BEGIN then gives the
    // label no space and only the right-hand value stays visible.
    label.set_h_size_flags(SizeFlags::EXPAND_FILL);
    label.set_v_size_flags(SizeFlags::SHRINK_CENTER);
    label.set_clip_text(true);
    label.set_text_overrun_behavior(OverrunBehavior::TRIM_ELLIPSIS);
}

fn style_metrics_detail(detail: &mut Gd<Label>) {
    detail.set_clip_text(false);
    detail.set_h_size_flags(SizeFlags::SHRINK_END);
    detail.set_v_size_flags(SizeFlags::SHRINK_CENTER);
    detail.set_horizontal_alignment(HorizontalAlignment::RIGHT);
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
    panel: Gd<PanelContainer>,
    title: Gd<Label>,
    blurb: Gd<Label>,
    track: Gd<ColorRect>,
    fill: Gd<ColorRect>,
    kit: Gd<Label>,
}

impl BadgeBlock {
    fn new(index: usize) -> Self {
        let mut panel = PanelContainer::new_alloc();
        panel.set_name(&format!("Badge{index}"));
        panel.set_h_size_flags(SizeFlags::EXPAND_FILL);
        panel.add_theme_stylebox_override("panel", &shell_row::idle_style());
        panel.set_mouse_filter(MouseFilter::IGNORE);
        let mut box_ = VBoxContainer::new_alloc();
        box_.add_theme_constant_override("separation", 2);
        box_.set_h_size_flags(SizeFlags::EXPAND_FILL);
        let mut title = ui_style::label("", Role::MenuItem);
        title.set_h_size_flags(SizeFlags::EXPAND_FILL);
        let mut blurb = ui_style::label("", Role::Caption);
        blurb.add_theme_color_override("font_color", ui_style::MIST);
        blurb.set_autowrap_mode(AutowrapMode::WORD_SMART);
        blurb.set_h_size_flags(SizeFlags::EXPAND_FILL);
        let mut track = ColorRect::new_alloc();
        track.set_custom_minimum_size(Vector2::new(0.0, 8.0));
        track.set_h_size_flags(SizeFlags::EXPAND_FILL);
        track.set_color(ui_style::with_alpha(ui_style::SNOW, 0.22));
        track.set_mouse_filter(MouseFilter::IGNORE);
        let mut fill = ColorRect::new_alloc();
        fill.set_color(ui_style::SUN);
        fill.set_mouse_filter(MouseFilter::IGNORE);
        fill.set_anchor(Side::LEFT, 0.0);
        fill.set_anchor(Side::TOP, 0.0);
        fill.set_anchor(Side::BOTTOM, 1.0);
        fill.set_anchor(Side::RIGHT, 0.0);
        fill.set_offset(Side::LEFT, 0.0);
        fill.set_offset(Side::TOP, 0.0);
        fill.set_offset(Side::BOTTOM, 0.0);
        fill.set_offset(Side::RIGHT, 0.0);
        track.add_child(&fill);
        let mut kit = ui_style::label("", Role::Unit);
        kit.add_theme_color_override("font_color", ui_style::MIST);
        kit.set_autowrap_mode(AutowrapMode::WORD_SMART);
        box_.add_child(&title);
        box_.add_child(&blurb);
        box_.add_child(&track);
        box_.add_child(&kit);
        panel.add_child(&box_);
        Self {
            panel,
            title,
            blurb,
            track,
            fill,
            kit,
        }
    }
}
