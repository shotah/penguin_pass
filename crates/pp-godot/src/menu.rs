//! Settings overlay. The ride keeps ticking underneath.
//!
//! The choices live in `pp-view`. This file draws them and applies the result
//! to the session. Keyboard, controller, and a row click all move focus and
//! accept. Escape and Start open and close it. The panel is centred in the
//! viewport: a standard menu over a dim scrim.

use std::path::Path;

use godot::classes::control::{LayoutPreset, MouseFilter, SizeFlags};
use godot::classes::display_server::WindowFlags;
use godot::classes::text_server::AutowrapMode;
use godot::classes::viewport::{Msaa, Scaling3DMode};
use godot::classes::{
    Button, CanvasLayer, ColorRect, DisplayServer, HBoxContainer, Image, ImageTexture, Label,
    Node3D, PanelContainer, RenderingServer, ScrollContainer, StyleBoxFlat, SubViewport,
    TextureRect, VBoxContainer, Viewport,
};
use godot::global::HorizontalAlignment;

use crate::stepper_click;
use crate::ui_rows::{self, settings_row};
use crate::ui_style::{self, Role, Surface};
use godot::obj::Gd;
use godot::prelude::*;
use pp_session::{CastSnapshot, Session, Settings};
use pp_view::menu::{Action, ControllerStatus, Device, MenuState, MenuView, Page, Snapshot};

/// Gap the view uses between a row label and its value.
const VALUE_SPLIT: &str = "    ";

/// Vertical slack kept between a focused row and the scroll edge.
const SCROLL_CLEARANCE: f32 = 12.0;

/// Inner pad between the rounded QR card and the module grid.
const QR_CARD_PAD: f32 = 10.0;

/// What the player just pressed.
pub use pp_view::menu::Command;

/// What the menu asked the game to do.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Effect {
    /// Stay as we are.
    None,
    /// The music-folder row asked for a directory picker.
    ChooseMusicFolder,
    /// Show the rides folder.
    OpenRides,
}

/// The overlay and the row that is selected.
pub struct RideMenu {
    layer: Gd<CanvasLayer>,
    panel: Gd<PanelContainer>,
    shadow: Gd<PanelContainer>,
    close: Gd<Button>,
    title: Gd<Label>,
    /// Left column. Section headers use this label alone.
    rows: Vec<Gd<Label>>,
    /// Accordion arrow on a Settings section header.
    marks: Vec<Gd<Label>>,
    /// Right column. Hidden when the line has no value.
    values: Vec<Gd<Label>>,
    /// Full view line for each row, including the value text.
    row_lines: Vec<String>,
    row_panels: Vec<Gd<PanelContainer>>,
    bars: Vec<[Gd<ColorRect>; 4]>,
    list: Gd<VBoxContainer>,
    scroll: Gd<ScrollContainer>,
    detail: Gd<Label>,
    footer: Gd<Label>,
    /// Rounded card around the companion dashboard QR.
    qr_card: Gd<PanelContainer>,
    /// Companion dashboard QR. Hidden unless Settings is on the main page
    /// and the dashboard is running.
    qr: Gd<TextureRect>,
    qr_grid: Option<pp_view::qr::QrModuleGrid>,
    qr_scale: i32,
    selected: usize,
    state: MenuState,
    last_cast: CastSnapshot,
    music_report: String,
    controller_status: ControllerStatus,
    /// Set by [`Self::bind_pointer`]. Rows created later use the same target.
    pointer_target: Option<Gd<crate::game::Game>>,
}

impl RideMenu {
    /// Build a hidden overlay on `parent`.
    pub fn new(parent: &mut Gd<Node3D>) -> Self {
        let mut layer = CanvasLayer::new_alloc();
        layer.set_name("Menu");
        layer.set_layer(20);
        layer.set_visible(false);

        let mut scrim = ColorRect::new_alloc();
        scrim.set_name("Scrim");
        scrim.set_anchors_preset(LayoutPreset::FULL_RECT);
        scrim.set_color(ui_style::with_alpha(ui_style::INK, 0.66));
        scrim.set_mouse_filter(MouseFilter::STOP);
        layer.add_child(&scrim);

        let mut shadow = PanelContainer::new_alloc();
        shadow.set_name("Shadow");
        shadow.set_anchors_preset(LayoutPreset::TOP_LEFT);
        shadow.set_mouse_filter(MouseFilter::IGNORE);
        shadow.set_visible(false);
        shadow.add_theme_stylebox_override("panel", &dialog_shadow());

        let mut panel = PanelContainer::new_alloc();
        panel.set_name("Panel");
        panel.set_anchors_preset(LayoutPreset::TOP_LEFT);
        panel.set_mouse_filter(MouseFilter::STOP);
        panel.set_clip_contents(true);
        ui_rows::style_overlay_panel(&mut panel, Surface::Menu);

        let mut box_ = VBoxContainer::new_alloc();
        box_.set_name("Rows");
        box_.add_theme_constant_override("separation", ui_style::space::GAP);
        box_.set_h_size_flags(SizeFlags::EXPAND_FILL);
        box_.set_v_size_flags(SizeFlags::EXPAND_FILL);

        let title = ui_style::label("Settings", Role::Title);
        box_.add_child(&title);

        let (scroll, mut list) = settings_row::row_scroll();

        let pool = pp_view::menu::main_display_count().max(32);
        let mut rows = Vec::with_capacity(pool);
        let mut marks = Vec::with_capacity(pool);
        let mut values = Vec::with_capacity(pool);
        let mut row_lines = Vec::with_capacity(pool);
        let mut row_panels = Vec::with_capacity(pool);
        let mut bars = Vec::with_capacity(pool);
        for index in 0..pool {
            let built = build_row(index);
            list.add_child(&built.panel);
            rows.push(built.left);
            marks.push(built.mark);
            values.push(built.right);
            row_lines.push(String::new());
            bars.push(built.bars);
            row_panels.push(built.panel);
        }

        box_.add_child(&scroll);

        let mut detail = ui_style::label("", Role::Body);
        detail.set_name("Detail");
        detail.add_theme_color_override("font_color", ui_style::MIST);
        detail.set_autowrap_mode(AutowrapMode::WORD_SMART);
        detail.set_max_lines_visible(4);
        detail.set_h_size_flags(SizeFlags::EXPAND_FILL);
        box_.add_child(&detail);

        let mut footer = ui_style::label(
            &pp_view::prompts::menu_footer(pp_view::prompts::InputMode::Keyboard),
            Role::Unit,
        );
        footer.set_name("Footer");
        box_.add_child(&footer);

        panel.add_child(&box_);
        layer.add_child(&shadow);
        layer.add_child(&panel);

        let mut qr_card = PanelContainer::new_alloc();
        qr_card.set_name("DashboardQrCard");
        qr_card.set_mouse_filter(MouseFilter::IGNORE);
        qr_card.set_visible(false);
        qr_card.add_theme_stylebox_override("panel", &qr_card_style());

        let mut qr = TextureRect::new_alloc();
        qr.set_name("DashboardQr");
        qr.set_mouse_filter(MouseFilter::IGNORE);
        qr.set_expand_mode(godot::classes::texture_rect::ExpandMode::IGNORE_SIZE);
        qr.set_stretch_mode(godot::classes::texture_rect::StretchMode::SCALE);
        qr.set_h_size_flags(SizeFlags::EXPAND_FILL);
        qr.set_v_size_flags(SizeFlags::EXPAND_FILL);
        qr_card.add_child(&qr);
        layer.add_child(&qr_card);

        let close = ui_rows::close_button("SettingsClose");
        layer.add_child(&close);

        parent.add_child(&layer);

        Self {
            layer,
            panel,
            shadow,
            close,
            title,
            rows,
            marks,
            values,
            row_lines,
            row_panels,
            bars,
            list,
            scroll,
            detail,
            footer,
            qr_card,
            qr,
            qr_grid: None,
            qr_scale: 0,
            selected: 0,
            state: MenuState::default(),
            last_cast: CastSnapshot::default(),
            music_report: String::new(),
            controller_status: ControllerStatus::default(),
            pointer_target: None,
        }
    }

    /// Footer naming the buttons for the device used last.
    pub fn set_footer(&mut self, text: &str) {
        if self.footer.get_text() != text {
            self.footer.set_text(text);
        }
    }

    /// Whether the overlay is showing.
    pub fn is_open(&self) -> bool {
        self.state.open
    }

    /// Whether the settings panel is actually on screen.
    pub fn is_visible(&self) -> bool {
        self.layer.is_visible()
    }

    /// Move the highlight to the row under the pointer.
    pub fn hover(&mut self, index: usize) {
        self.state.hover(index);
    }

    /// Click a Settings display line. True means a header opened and the
    /// caller must not Accept.
    pub fn click_main_display(&mut self, display_index: usize) -> bool {
        self.state.click_main_display(display_index)
    }

    /// Stepper `◀` / `▶` on the value column, when the click hit an arrow.
    pub fn stepper_command_at_click(
        &self,
        index: usize,
        panel_local_click: Vector2,
    ) -> Option<Command> {
        let panel = self.row_panels.get(index)?;
        let value = self.values.get(index)?;
        stepper_click::stepper_command_for_row_click(
            panel,
            value,
            panel_local_click,
            settings_row::ROW_HEIGHT,
        )
    }

    /// Tell each row to report hover and a left click.
    pub fn bind_pointer(&mut self, game: &Gd<crate::game::Game>) {
        self.pointer_target = Some(game.clone());
        for (index, panel) in self.row_panels.iter().enumerate() {
            bind_row(&mut panel.clone(), index, game);
        }
        let click = Callable::from_object_method(game, "on_menu_close");
        let _ = self.close.connect(&StringName::from("pressed"), &click);
    }

    /// Status words on the Zwift and OpenBikeControl rows.
    pub fn set_controller_status(&mut self, status: ControllerStatus) {
        self.controller_status = status;
    }

    /// Folder scan line shown under the music folder row.
    pub fn set_music_report(&mut self, report: &str) {
        self.music_report = report.to_owned();
    }

    /// Page title, for the smoke test.
    pub fn title(&self) -> String {
        self.title.get_text().to_string()
    }

    /// Explanation under the rows.
    pub fn detail(&self) -> String {
        self.detail.get_text().to_string()
    }

    /// Text of the highlighted row. `selected` is the view's display index.
    pub fn selected_text(&self) -> String {
        self.row_lines
            .get(self.selected)
            .cloned()
            .unwrap_or_default()
    }

    /// Show the heart-rate list.
    pub fn show_heart(&mut self, session: &mut Session) {
        self.open_heart(session);
    }

    /// Show the Cast page from Title or Pause.
    pub fn show_cast(&mut self, session: &mut Session) {
        self.open_cast(session);
    }

    /// Show the main page. Scroll starts at the first header.
    pub fn open(&mut self, session: &mut Session) {
        self.state.open_main();
        self.layer.set_visible(true);
        self.scroll.set_v_scroll(0);
        self.refresh(session);
    }

    /// Show the trainer list from Title or Pause. Scroll starts at the top.
    pub fn open_pairing(&mut self, session: &mut Session) {
        self.state.open_pairing();
        self.layer.set_visible(true);
        self.scroll.set_v_scroll(0);
        self.refresh(session);
    }

    /// Show the heart-rate list from Title or Pause. Scroll starts at the top.
    pub fn open_heart(&mut self, session: &mut Session) {
        self.state.open_heart();
        self.layer.set_visible(true);
        self.scroll.set_v_scroll(0);
        self.refresh(session);
    }

    /// Show the Cast page from Title or Pause. Scroll starts at the top.
    pub fn open_cast(&mut self, session: &mut Session) {
        self.state.open_cast();
        self.layer.set_visible(true);
        self.scroll.set_v_scroll(0);
        self.refresh(session);
    }

    /// Hide the overlay.
    pub fn close(&mut self) {
        self.state.close();
        self.layer.set_visible(false);
    }

    /// Hide the overlay and stop an idle Cast device scan.
    pub fn close_with_session(&mut self, session: &mut Session) {
        self.close();
        session.stop_tv_cast_scan();
    }

    /// Apply one command. Saves when a value changes.
    pub fn handle(&mut self, command: Command, session: &mut Session, path: &Path) -> Effect {
        let was_open = self.state.open;
        let status = self.controller_status.clone();
        let report = self.music_report.clone();
        let snap = snapshot(session, &report, status);
        let action = self.state.handle(command, &snap);
        let effect = self.perform(action, session, path);
        self.refresh(session);
        // Closing the state used to leave the panel drawn. Input had already
        // returned to the ride, so Escape looked like it did nothing.
        if !self.state.open {
            self.layer.set_visible(false);
            if was_open {
                session.stop_tv_cast_scan();
            }
        }
        effect
    }

    /// Redraw from the live session while the overlay is open.
    pub fn refresh_if_open(&mut self, session: &mut Session) {
        if self.is_open() {
            self.refresh(session);
        }
    }

    /// Discovery and receiver replies arrive without a menu key press.
    pub fn refresh_cast(&mut self, cast: &CastSnapshot, session: &mut Session) {
        if self.is_open()
            && matches!(self.state.page(), Page::Main | Page::Cast)
            && self.last_cast != *cast
        {
            self.refresh(session);
        }
    }

    /// Redraw from the live session.
    pub fn refresh(&mut self, session: &mut Session) {
        if !self.state.open {
            self.layer.set_visible(false);
            return;
        }
        let status = self.controller_status.clone();
        let report = self.music_report.clone();
        let snap = snapshot(session, &report, status);
        let view = self.state.view(&snap);
        self.last_cast = snap.cast;
        self.paint(&view);
    }

    fn perform(&mut self, action: Action, session: &mut Session, path: &Path) -> Effect {
        match action {
            Action::None => Effect::None,
            Action::Scan => {
                session.start_scan();
                Effect::None
            }
            Action::Connect(id) => {
                session.connect(&id);
                Effect::None
            }
            Action::Disconnect => {
                session.disconnect();
                self.save(session, path);
                Effect::None
            }
            Action::ChooseMusicFolder => Effect::ChooseMusicFolder,
            Action::OpenRides => Effect::OpenRides,
            Action::Strava => {
                on_strava_click(session);
                Effect::None
            }
            Action::OpenHeart => Effect::None,
            Action::ConnectHeart(id) => {
                session.connect_heart_rate(&id);
                self.save(session, path);
                Effect::None
            }
            Action::RetryHeart => {
                session.retry_heart_rate();
                Effect::None
            }
            Action::ForgetHeart => {
                session.forget_heart_rate();
                self.save(session, path);
                Effect::None
            }
            Action::Apply(settings) => {
                let fullscreen = settings.fullscreen;
                let changed = fullscreen != session.settings().fullscreen;
                session.apply_settings(settings);
                if changed {
                    apply_window_mode(fullscreen);
                }
                apply_anti_aliasing(
                    session.settings().taa,
                    session.settings().msaa,
                    &session.settings().scale_3d,
                );
                self.save(session, path);
                Effect::None
            }
            Action::OpenCast => {
                session.start_tv_cast_scan();
                Effect::None
            }
            Action::CloseCast => {
                session.stop_tv_cast_scan();
                Effect::None
            }
            Action::ScanCast => {
                session.start_tv_cast_scan();
                Effect::None
            }
            Action::StartCast(id) => {
                let rate = godot::classes::AudioServer::singleton().get_mix_rate();
                session.start_tv_cast(&id, rate.round() as u32);
                Effect::None
            }
            Action::StopCast => {
                session.stop_tv_cast();
                Effect::None
            }
            Action::ResetCast => {
                let rate = godot::classes::AudioServer::singleton().get_mix_rate();
                session.reset_tv_cast(rate.round() as u32);
                Effect::None
            }
        }
    }

    fn paint(&mut self, view: &MenuView) {
        self.title.set_text(&view.title);
        ui_style::style_label(&mut self.title, Role::Title);
        self.selected = view.selected;
        self.ensure_rows(view.lines.len());
        let mut section_open = false;
        for index in 0..self.row_panels.len() {
            let Some(line) = view.lines.get(index) else {
                self.row_panels[index].set_visible(false);
                self.rows[index].set_visible(false);
                self.values[index].set_visible(false);
                if let Some(mark) = self.marks.get_mut(index) {
                    mark.set_visible(false);
                }
                if let Some(stored) = self.row_lines.get_mut(index) {
                    stored.clear();
                }
                hide_bars(&mut self.bars[index]);
                continue;
            };
            if let Some(stored) = self.row_lines.get_mut(index) {
                *stored = line.clone();
            }
            let is_header = view.headers.get(index).copied().unwrap_or(false);
            let disclosure = view.disclosure.get(index).copied().flatten();
            let focused = index == view.selected;
            let (left_text, right_text) = split_line(line);
            let mut label = self.rows[index].clone();
            let mut value = self.values[index].clone();
            let mut panel = self.row_panels[index].clone();
            panel.set_visible(true);
            label.set_visible(true);
            if is_header {
                section_open = disclosure.unwrap_or(false);
                label.set_text(left_text);
                ui_style::style_label(&mut label, Role::Caption);
                label.add_theme_color_override(
                    "font_color",
                    if focused {
                        ui_style::INK
                    } else {
                        ui_style::MIST
                    },
                );
                value.set_text("");
                value.set_visible(false);
                settings_row::apply_panel_style(&mut panel, focused, Some(index));
                panel.set_custom_minimum_size(Vector2::new(0.0, settings_row::HEADER_HEIGHT));
                panel.set_mouse_filter(MouseFilter::PASS);
                hide_bars(&mut self.bars[index]);
                if let Some(mark) = self.marks.get_mut(index) {
                    ui_rows::paint_disclosure(mark, disclosure, focused, 0, true);
                }
            } else {
                label.set_text(left_text);
                ui_style::style_label(&mut label, Role::Row);
                label.add_theme_color_override(
                    "font_color",
                    if focused {
                        ui_style::INK
                    } else {
                        ui_style::SNOW
                    },
                );
                if let Some(right_text) = right_text {
                    value.set_text(right_text);
                    value.set_visible(true);
                    ui_style::style_label(&mut value, Role::ListValue);
                    value.set_horizontal_alignment(HorizontalAlignment::RIGHT);
                    value.add_theme_color_override(
                        "font_color",
                        if focused {
                            ui_style::INK
                        } else {
                            ui_style::SNOW
                        },
                    );
                } else {
                    value.set_text("");
                    value.set_visible(false);
                }
                settings_row::apply_panel_style_indent(&mut panel, focused, None, section_open);
                panel.set_custom_minimum_size(Vector2::new(0.0, settings_row::ROW_HEIGHT));
                panel.set_mouse_filter(MouseFilter::PASS);
                let level = view.bars.get(index).copied().flatten();
                paint_bars(&mut self.bars[index], level, focused);
                if let Some(mark) = self.marks.get_mut(index) {
                    ui_rows::paint_disclosure(mark, None, focused, 0, false);
                }
            }
        }
        self.detail.set_text(&view.detail);
        self.detail.add_theme_color_override(
            "font_color",
            if view.warn {
                ui_style::WARN
            } else {
                ui_style::MIST
            },
        );
        // Place after the row list is shown or hidden. A minimum left over
        // from Settings (640) otherwise keeps Pairing and Cast that tall
        // while their top moves to the short-page centre.
        self.place_panel(view);
        self.paint_qr(view);
        self.place_close();
        self.reveal_focus(view.selected);
    }

    fn place_close(&mut self) {
        ui_rows::place_close(
            &mut self.close,
            self.panel.get_position(),
            self.panel.get_size(),
        );
        if !self.qr_card.is_visible() {
            return;
        }
        let close_pos = self.close.get_position();
        let close_end = close_pos.x + ui_rows::CLOSE_SIZE;
        let qr_pos = self.qr_card.get_position();
        let qr_end = qr_pos.x + self.qr_card.get_size().x;
        let overlap_x = close_pos.x < qr_end && close_end > qr_pos.x;
        let overlap_y = close_pos.y < qr_pos.y + self.qr_card.get_size().y
            && close_pos.y + ui_rows::CLOSE_SIZE > qr_pos.y;
        if overlap_x && overlap_y {
            self.close.set_position(Vector2::new(
                qr_pos.x - 8.0 - ui_rows::CLOSE_SIZE,
                close_pos.y,
            ));
        }
    }

    /// Grow the row pool when a page has more lines than the panels built so far.
    fn ensure_rows(&mut self, count: usize) {
        while self.row_panels.len() < count {
            let index = self.row_panels.len();
            let built = build_row(index);
            self.list.add_child(&built.panel);
            if let Some(game) = &self.pointer_target {
                bind_row(&mut built.panel.clone(), index, game);
            }
            self.rows.push(built.left);
            self.marks.push(built.mark);
            self.values.push(built.right);
            self.row_lines.push(String::new());
            self.bars.push(built.bars);
            self.row_panels.push(built.panel);
        }
    }

    /// Size and centre the panel for this page. Both 1280×800 and 1920×1080.
    fn place_panel(&mut self, view: &MenuView) {
        let vp = viewport_size(&self.layer);
        let page = self.state.page();
        let (width, height) = if page == Page::Main {
            let width = 840.0_f32.min((vp.x - 64.0).max(280.0));
            let height = 640.0_f32.min((vp.y - 120.0).max(240.0));
            (width, height)
        } else {
            let width = 840.0_f32.min((vp.x - 64.0).max(280.0));
            let max_h = 640.0_f32.min((vp.y - 120.0).max(240.0));
            let min_h = 360.0_f32.min(max_h);
            (width, subpage_height(view).clamp(min_h, max_h))
        };
        let x = (vp.x - width) / 2.0;
        let y = ((vp.y - height) / 2.0).max(32.0);
        // The scroller fills whatever the panel gives it. A minimum carried
        // over from the settings list would force this page past `height`.
        self.scroll.set_custom_minimum_size(Vector2::ZERO);
        place_rect(&mut self.panel, x, y, width, height);
        self.shadow.set_visible(false);
    }

    /// Show the companion QR in the top-right of Settings, with a panel gap
    /// on every side. Hidden on every other page.
    fn paint_qr(&mut self, view: &MenuView) {
        let on_settings = self.state.page() == Page::Main;
        let Some(grid) = view.dashboard_qr.as_ref().filter(|_| on_settings) else {
            self.qr_card.set_visible(false);
            self.qr_grid = None;
            self.qr_scale = 0;
            return;
        };
        let vp = viewport_size(&self.layer);
        let panel_pos = self.panel.get_position();
        let panel_size = self.panel.get_size();
        let gap = ui_style::space::PANEL as f32;
        let pad = QR_CARD_PAD;
        let right_room = (vp.x - (panel_pos.x + panel_size.x) - gap * 2.0).max(0.0);
        let modules = grid.modules_per_side.max(1) as f32;
        let qr_room = (right_room - pad * 2.0).max(0.0);
        let scale = if qr_room >= modules * 3.0 {
            ((qr_room / modules).floor() as i32).clamp(3, 6)
        } else {
            4
        };
        if self.qr_grid.as_ref() != Some(grid) || self.qr_scale != scale {
            let Some(texture) = qr_texture(grid, scale) else {
                self.qr_card.set_visible(false);
                return;
            };
            self.qr.set_texture(&texture);
            self.qr_grid = Some(grid.clone());
            self.qr_scale = scale;
        }
        let side = (grid.modules_per_side as i32 * scale) as f32;
        let card = side + pad * 2.0;
        let (x, y) = if right_room >= card {
            (panel_pos.x + panel_size.x + gap, panel_pos.y)
        } else {
            (panel_pos.x + panel_size.x - gap - card, panel_pos.y + gap)
        };
        self.qr.set_custom_minimum_size(Vector2::new(side, side));
        self.qr_card
            .set_custom_minimum_size(Vector2::new(card, card));
        self.qr_card.set_position(Vector2::new(x, y));
        self.qr_card.set_size(Vector2::new(card, card));
        self.qr_card.set_visible(true);
    }

    /// Keep the focused row on screen without jumping on an unlaid-out frame.
    fn reveal_focus(&mut self, selected: usize) {
        if selected <= 1 {
            self.scroll.set_v_scroll(0);
            return;
        }
        let Some(panel) = self.row_panels.get(selected) else {
            return;
        };
        if !panel.is_visible() {
            return;
        }
        let top = panel.get_position().y;
        let height = panel.get_size().y.max(panel.get_combined_minimum_size().y);
        // Before the first layout every row reports y = 0. Leave the scroll alone.
        if height < 1.0 || top < 1.0 {
            return;
        }
        let view = self.scroll.get_size().y;
        if view < 1.0 {
            return;
        }
        let offset = self.scroll.get_v_scroll() as f32;
        let bottom = top + height;
        if top < offset {
            let next = (top - SCROLL_CLEARANCE).max(0.0).round() as i32;
            self.scroll.set_v_scroll(next);
        } else if bottom > offset + view {
            let next = (bottom + SCROLL_CLEARANCE - view).max(0.0).round() as i32;
            self.scroll.set_v_scroll(next);
        }
    }

    fn save(&mut self, session: &Session, path: &Path) {
        match session.settings().save(path) {
            Ok(()) => self.state.save_error.clear(),
            Err(err) => self.state.save_error = format!("Could not save settings: {err}"),
        }
    }
}

struct BuiltRow {
    panel: Gd<PanelContainer>,
    mark: Gd<Label>,
    left: Gd<Label>,
    right: Gd<Label>,
    bars: [Gd<ColorRect>; 4],
}

fn build_row(index: usize) -> BuiltRow {
    let mut panel = settings_row::row_panel(&format!("RowPanel{index}"));

    let mut row_box = HBoxContainer::new_alloc();
    row_box.set_h_size_flags(SizeFlags::EXPAND_FILL);
    row_box.add_theme_constant_override("separation", settings_row::INNER_SEPARATION);

    let mark = ui_rows::disclosure_label(&format!("RowMark{index}"));
    row_box.add_child(&mark);

    let left = settings_row::primary_label(&format!("Row{index}"));
    row_box.add_child(&left);

    let right = settings_row::value_label(&format!("Value{index}"));
    row_box.add_child(&right);

    let bars: [Gd<ColorRect>; 4] = std::array::from_fn(|bar| {
        let mut mark = ColorRect::new_alloc();
        let height = 8.0 + (bar as f32) * 4.0;
        mark.set_custom_minimum_size(Vector2::new(5.0, height));
        mark.set_v_size_flags(SizeFlags::SHRINK_CENTER);
        mark.set_color(ui_style::with_alpha(ui_style::SNOW, 0.25));
        mark.set_visible(false);
        mark
    });
    for mark in &bars {
        row_box.add_child(mark);
    }

    panel.add_child(&row_box);
    let row: Gd<godot::classes::Control> = panel.clone().upcast();
    ui_style::ignore_pointer_descendants(&row);
    BuiltRow {
        panel,
        mark,
        left,
        right,
        bars,
    }
}

fn bind_row(panel: &mut Gd<PanelContainer>, index: usize, game: &Gd<crate::game::Game>) {
    let index = Variant::from(index as i64);
    let hover =
        Callable::from_object_method(game, "on_menu_hover").bind(std::slice::from_ref(&index));
    let click = Callable::from_object_method(game, "on_menu_click").bind(&[index]);
    let _ = panel.connect(&StringName::from("mouse_entered"), &hover);
    let _ = panel.connect(&StringName::from("gui_input"), &click);
}

fn split_line(line: &str) -> (&str, Option<&str>) {
    match line.split_once(VALUE_SPLIT) {
        Some((left, right)) => (left, Some(right)),
        None => (line, None),
    }
}

fn hide_bars(group: &mut [Gd<ColorRect>; 4]) {
    for mark in group {
        mark.set_visible(false);
    }
}

fn paint_bars(group: &mut [Gd<ColorRect>; 4], level: Option<u8>, focused: bool) {
    for (bar, mark) in group.iter_mut().enumerate() {
        let Some(level) = level else {
            mark.set_visible(false);
            continue;
        };
        mark.set_visible(true);
        let lit = bar < usize::from(level);
        let color = if focused {
            if lit {
                ui_style::INK
            } else {
                ui_style::with_alpha(ui_style::INK, 0.28)
            }
        } else if lit {
            ui_style::GOOD
        } else {
            ui_style::with_alpha(ui_style::SNOW, 0.25)
        };
        mark.set_color(color);
    }
}

fn qr_card_style() -> Gd<StyleBoxFlat> {
    let mut style = StyleBoxFlat::new_gd();
    style.set_bg_color(ui_style::SNOW);
    style.set_border_width_all(1);
    style.set_border_color(ui_style::with_alpha(ui_style::INK, 0.16));
    style.set_corner_radius_all(16);
    style.set_anti_aliased(true);
    ui_style::pad_box(&mut style, QR_CARD_PAD, QR_CARD_PAD);
    style
}

fn dialog_shadow() -> Gd<StyleBoxFlat> {
    let mut style = StyleBoxFlat::new_gd();
    style.set_bg_color(Color::from_rgba(0.0, 0.0, 0.0, 0.35));
    style.set_corner_radius_all(20);
    style.set_anti_aliased(true);
    style.set_content_margin_all(0.0);
    style
}

fn qr_texture(grid: &pp_view::qr::QrModuleGrid, scale: i32) -> Option<Gd<ImageTexture>> {
    let side = i32::try_from(grid.modules_per_side).ok()?;
    let scale = scale.max(1);
    if side <= 0 || grid.modules.len() != (side * side) as usize {
        return None;
    }
    let px = side.saturating_mul(scale);
    let mut image = Image::create_empty(px, px, false, godot::classes::image::Format::RGB8)?;
    for y in 0..side {
        for x in 0..side {
            let dark = grid.modules[(y * side + x) as usize];
            let color = if dark { ui_style::INK } else { ui_style::SNOW };
            for dy in 0..scale {
                for dx in 0..scale {
                    image.set_pixel(x * scale + dx, y * scale + dy, color);
                }
            }
        }
    }
    ImageTexture::create_from_image(&image)
}

fn place_rect(control: &mut Gd<PanelContainer>, x: f32, y: f32, width: f32, height: f32) {
    // Minimum first. `set_size` will not shrink below the current minimum,
    // so a 640 px Settings card would stay 640 px tall on a 360 px page.
    control.set_custom_minimum_size(Vector2::new(width, height));
    control.set_position(Vector2::new(x, y));
    control.set_size(Vector2::new(width, height));
}

fn viewport_size(layer: &Gd<CanvasLayer>) -> Vector2 {
    layer
        .get_viewport()
        .map(|viewport| viewport.get_visible_rect().size)
        .filter(|size| size.x > 1.0 && size.y > 1.0)
        .unwrap_or(Vector2::new(1280.0, 800.0))
}

/// Chrome plus the rows, before the 360–640 clamp.
fn subpage_height(view: &MenuView) -> f32 {
    let mut rows = 0.0;
    for (index, _) in view.lines.iter().enumerate() {
        let header = view.headers.get(index).copied().unwrap_or(false);
        rows += if header {
            if index == 0 { 34.0 } else { 44.0 }
        } else {
            50.0
        };
    }
    let chrome = (ui_style::space::PANEL as f32) * 2.0 + 44.0 + 8.0 * 3.0 + 48.0 + 24.0;
    chrome + rows
}

fn heart_line(session: &Session) -> String {
    session.heart_rate_menu_line()
}

pub(crate) fn strava_row(state: &pp_session::StravaState) -> pp_view::extras::StravaRow {
    match state {
        pp_session::StravaState::NoKeys | pp_session::StravaState::NotConnected => {
            pp_view::extras::StravaRow::Connect
        }
        pp_session::StravaState::Connecting { .. } => pp_view::extras::StravaRow::Waiting,
        pp_session::StravaState::Connected { athlete } => {
            pp_view::extras::StravaRow::Connected(athlete.clone())
        }
        pp_session::StravaState::Error(reason) => {
            pp_view::extras::StravaRow::Failed(reason.clone())
        }
    }
}

fn on_strava_click(session: &mut Session) {
    match session.strava_state() {
        pp_session::StravaState::Connecting { .. } => session.cancel_strava_connect(),
        pp_session::StravaState::Connected { .. } => session.disconnect_strava(),
        pp_session::StravaState::NoKeys
        | pp_session::StravaState::NotConnected
        | pp_session::StravaState::Error(_) => {
            if let Some(url) = session.begin_strava_connect() {
                let _ = godot::classes::Os::singleton().shell_open(&GString::from(url.as_str()));
            }
        }
    }
}

pub fn kit_options(session: &Session) -> Vec<pp_view::menu::RiderOption> {
    let unlocked = &session.profile().unlocked_kits;
    pp_rider::Kit::all()
        .iter()
        .copied()
        .filter(|kit| !kit.badge_gated() || unlocked.iter().any(|id| id == kit.id))
        .map(|kit| pp_view::menu::RiderOption {
            id: kit.id.to_owned(),
            name: kit.name.to_owned(),
        })
        .collect()
}

/// Menu rows for each cosmetic [`pp_rider::BikeKind`].
pub(crate) fn bike_options() -> Vec<pp_view::menu::RiderOption> {
    pp_rider::BikeKind::all()
        .iter()
        .copied()
        .map(|kind| pp_view::menu::RiderOption {
            id: kind.id().to_owned(),
            name: kind.name().to_owned(),
        })
        .collect()
}

fn snapshot(
    session: &mut Session,
    music_report: &str,
    controller_status: ControllerStatus,
) -> Snapshot {
    let status = session.status();
    let connection = session.connection();
    let settings: Settings = session.settings().clone();
    Snapshot {
        settings,
        status_line: status.line,
        dashboard: status.dashboard,
        dashboard_urls: status.dashboard_urls,
        dashboard_error: status.dashboard_error,
        music_report: music_report.to_owned(),
        phase: connection.phase,
        failure_reason: connection.failure_reason.unwrap_or_default(),
        connected_name: connection.trainer_name.unwrap_or_default(),
        controller_status,
        straps: session
            .heart_rate_entries()
            .into_iter()
            .map(|sensor| Device {
                id: sensor.id,
                name: sensor.name,
                rssi_dbm: sensor.rssi_dbm,
                power_only: false,
                bars: sensor.bars,
                ftms: false,
                cycling_power: false,
                fec: false,
                remembered: sensor.remembered,
            })
            .collect(),
        heart_line: heart_line(session),
        heart_radio_expected: session.heart_radio_enabled(),
        riders: pp_rider::RiderPreset::all()
            .into_iter()
            .map(|preset| pp_view::menu::RiderOption {
                id: preset.id.to_owned(),
                name: preset.name.to_owned(),
            })
            .collect(),
        kits: kit_options(session),
        bikes: bike_options(),
        strava: strava_row(&session.strava_state()),
        cast: session.tv_cast_status(),
        in_group: false,
        steam_invites: false,
        devices: session
            .pairing()
            .into_iter()
            .map(|device| Device {
                id: device.id,
                name: device.name,
                rssi_dbm: device.rssi_dbm,
                power_only: !device.ftms && !device.fec,
                bars: device.bars,
                ftms: device.ftms,
                cycling_power: device.cycling_power,
                fec: device.fec,
                remembered: device.remembered,
            })
            .collect(),
    }
}

fn msaa_from_setting(msaa: u8) -> Msaa {
    match msaa {
        0 => Msaa::DISABLED,
        4 => Msaa::MSAA_4X,
        8 => Msaa::MSAA_8X,
        _ => Msaa::MSAA_2X,
    }
}

fn scale_3d_from_setting(scale_3d: &str) -> f32 {
    match scale_3d.trim().to_ascii_lowercase().as_str() {
        "ultra_quality" => 0.77,
        "quality" => 0.67,
        "balanced" => 0.59,
        "performance" => 0.5,
        _ => 1.0,
    }
}

/// Write MSAA, TAA, and 3D scale onto one viewport. TAA stays off unless Forward+ is current.
/// Native keeps bilinear at 1.0 so TAA still applies. Other presets use FSR2 on Forward+
/// and bilinear on Mobile. Only the 3D buffer scales.
pub fn apply_viewport_aa(viewport: &mut Gd<Viewport>, taa: bool, msaa: u8, scale_3d: &str) {
    viewport.set_msaa_3d(msaa_from_setting(msaa));
    let forward_plus =
        RenderingServer::singleton().get_current_rendering_method() == "forward_plus";
    viewport.set_use_taa(forward_plus && taa);
    let scale = scale_3d_from_setting(scale_3d);
    if scale < 1.0 {
        let mode = if forward_plus {
            Scaling3DMode::FSR2
        } else {
            Scaling3DMode::BILINEAR
        };
        viewport.set_scaling_3d_mode(mode);
        viewport.set_scaling_3d_scale(scale);
    } else {
        viewport.set_scaling_3d_mode(Scaling3DMode::BILINEAR);
        viewport.set_scaling_3d_scale(1.0);
    }
}

fn apply_named_sub_viewport(
    root: &Gd<godot::classes::Window>,
    name: &str,
    taa: bool,
    msaa: u8,
    scale_3d: &str,
) {
    let Some(node) = root.find_child(name) else {
        return;
    };
    let Ok(sub) = node.try_cast::<SubViewport>() else {
        return;
    };
    let mut viewport: Gd<Viewport> = sub.upcast();
    apply_viewport_aa(&mut viewport, taa, msaa, scale_3d);
}

/// Apply TAA, MSAA, and 3D scale to the ride viewport and any Cast or shot SubViewport.
///
/// Project `use_taa` is startup-only, so this writes [`Viewport::set_use_taa`].
/// TAA is Forward+ only. Debanding stays as the project and Cast already set it.
/// Native 3D scale stays bilinear at 1.0. The HUD is 2D and stays native.
pub fn apply_anti_aliasing(taa: bool, msaa: u8, scale_3d: &str) {
    let Some(loop_) = godot::classes::Engine::singleton().get_main_loop() else {
        return;
    };
    let Ok(tree) = loop_.try_cast::<godot::classes::SceneTree>() else {
        return;
    };
    let root = tree.get_root();
    let mut ride: Gd<Viewport> = root.clone().upcast();
    apply_viewport_aa(&mut ride, taa, msaa, scale_3d);
    apply_named_sub_viewport(&root, "ShotViewport", taa, msaa, scale_3d);
    apply_named_sub_viewport(&root, "TvCastViewport", taa, msaa, scale_3d);
}

/// Apply the fullscreen flag to the game window.
pub fn apply_window_mode(fullscreen: bool) {
    let Some(loop_) = godot::classes::Engine::singleton().get_main_loop() else {
        return;
    };
    let Ok(tree) = loop_.try_cast::<godot::classes::SceneTree>() else {
        return;
    };
    let mut window = tree.get_root();
    if crate::launch::background_launch() {
        use godot::classes::window::Mode;
        DisplayServer::singleton().window_set_flag(WindowFlags::NO_FOCUS, true);
        window.set_mode(Mode::WINDOWED);
        window.set_mode(Mode::MINIMIZED);
        return;
    }
    let mode = if fullscreen {
        godot::classes::window::Mode::FULLSCREEN
    } else {
        godot::classes::window::Mode::WINDOWED
    };
    window.set_mode(mode);
}
