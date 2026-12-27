//! Full-viewport ride console board.

use std::borrow::Cow;
use std::f32::consts::TAU;

use godot::builtin::{Rect2, Side, Vector2};
use godot::classes::control::{CursorShape, LayoutPreset, MouseFilter};
use godot::classes::{Control, IControl, InputEvent, InputEventMouseButton, StyleBoxFlat};
use godot::global::MouseButton;
use godot::obj::{Base, Gd};
use godot::prelude::*;
use pp_view::console::{ChipKind, ConsoleModel};
use pp_view::profile::{Chart, Column, Plot, fill_next_km, fill_skyline, fill_window};

use crate::ui_style::{
    self, BAD, DUSK, DesignFrame, GOOD, MIST, RIDDEN, SNOW, Surface, WARN, Weight, design_frame,
    surface,
};

use super::chrome::{RideChrome, paint_chrome};
use super::{PadBadge, TOP_CHIP_H, TOP_ROW_Y};

pub(crate) fn fill_control(control: &mut Gd<ConsoleBoard>) {
    control.set_anchor(Side::LEFT, 0.0);
    control.set_anchor(Side::TOP, 0.0);
    control.set_anchor(Side::RIGHT, 1.0);
    control.set_anchor(Side::BOTTOM, 1.0);
    control.set_offset(Side::LEFT, 0.0);
    control.set_offset(Side::TOP, 0.0);
    control.set_offset(Side::RIGHT, 0.0);
    control.set_offset(Side::BOTTOM, 0.0);
    control.set_anchors_preset(LayoutPreset::FULL_RECT);
    control.set_mouse_filter(MouseFilter::STOP);
    control.set_default_cursor_shape(CursorShape::POINTING_HAND);
}

/// Full-viewport console. The layer positions it; this node draws.
#[derive(GodotClass)]
#[class(base = Control)]
pub(crate) struct ConsoleBoard {
    pub(crate) base: Base<Control>,
    pub(crate) model: ConsoleModel,
    pub(crate) points: Vec<(f64, f32)>,
    pub(crate) ahead: Vec<(f64, f32)>,
    pub(crate) window: Vec<(f64, f32)>,
    pub(crate) skyline: Chart,
    pub(crate) next: Chart,
    pub(crate) length_m: f64,
    pub(crate) marker_m: f64,
    pub(crate) laid_marker: f64,
    pub(crate) laid_size: Vector2,
    pub(crate) geo: u64,
    pub(crate) laid_geo: u64,
    pub(crate) laid_out: bool,
    pub(crate) show_hint: bool,
    pub(crate) show_lane: bool,
    pub(crate) show_brake: bool,
    pub(crate) fish_text: String,
    pub(crate) prompts: pp_view::prompts::RidePrompts,
    pub(crate) chrome: RideChrome,
    pub(crate) pad: PadBadge,
    pub(crate) spin: f32,
    /// Settings → Minimap. When on, the riders card sits below the map.
    pub(crate) minimap_visible: bool,
    pub(crate) panel: Gd<StyleBoxFlat>,
    pub(crate) chip_style: Gd<StyleBoxFlat>,
    pub(crate) seg_style: Gd<StyleBoxFlat>,
    pub(crate) menu_hit: Rect2,
}

#[godot_api]
impl IControl for ConsoleBoard {
    fn init(base: Base<Control>) -> Self {
        Self {
            base,
            model: ConsoleModel::default(),
            points: Vec::new(),
            ahead: Vec::new(),
            window: Vec::new(),
            skyline: Chart::default(),
            next: Chart::default(),
            length_m: 1.0,
            marker_m: 0.0,
            laid_marker: f64::MAX,
            laid_size: Vector2::ZERO,
            geo: 0,
            laid_geo: u64::MAX,
            laid_out: false,
            show_hint: true,
            show_lane: true,
            show_brake: true,
            fish_text: String::new(),
            prompts: pp_view::prompts::ride_prompts(
                pp_view::prompts::InputMode::Keyboard,
                false,
                false,
            ),
            chrome: RideChrome::default(),
            pad: PadBadge::Off,
            spin: 0.0,
            minimap_visible: false,
            panel: surface(Surface::Console),
            chip_style: surface(Surface::Chip),
            seg_style: surface(Surface::Well),
            menu_hit: Rect2::default(),
        }
    }

    fn ready(&mut self) {
        self.base_mut().queue_redraw();
    }

    fn has_point(&self, point: Vector2) -> bool {
        self.menu_hit.size.x > 0.0 && self.menu_hit.contains_point(point)
    }

    fn gui_input(&mut self, event: Gd<InputEvent>) {
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        let pos = button.get_position();
        if self.menu_hit.contains_point(pos) {
            self.base_mut().accept_event();
            self.signals().menu_pressed().emit();
        }
    }

    fn draw(&mut self) {
        let size = self.base().get_size();
        if size.x < 16.0 || size.y < 16.0 {
            return;
        }
        let frame = design_frame(size);
        self.ensure_layout(frame, size);
        paint_skyline(self, frame);
        paint_panel(self, frame);
        paint_numbers(self, frame);
        paint_next(self, frame);
        let (left_y, right_y) = paint_chips(self, frame);
        paint_chrome(self, frame, left_y, right_y);
    }
}

#[godot_api]
impl ConsoleBoard {
    #[signal]
    fn menu_pressed();
}

impl ConsoleBoard {
    fn ensure_layout(&mut self, frame: DesignFrame, size: Vector2) {
        let moved = !self.laid_out
            || self.laid_geo != self.geo
            || self.laid_size != size
            || (self.marker_m - self.laid_marker).abs() >= 2.5;
        if !moved {
            return;
        }
        self.laid_out = true;
        self.laid_geo = self.geo;
        self.laid_size = size;
        self.laid_marker = self.marker_m;
        let sky = Plot {
            left: frame.x(44.0),
            base_y: frame.y(644.0),
            width: frame.len(1192.0),
            height: frame.len(30.0),
            bin_px: frame.len(4.0).max(1.0),
        };
        fill_skyline(
            &self.points,
            self.length_m,
            self.marker_m,
            sky,
            &mut self.skyline,
        );
        if self.ahead.len() >= 2 {
            fill_next_km(&self.ahead, next_plot(frame), &mut self.next);
        } else {
            fill_window(
                &self.points,
                self.length_m,
                self.marker_m,
                1000.0,
                1000.0 / 48.0,
                &mut self.window,
            );
            fill_next_km(&self.window, next_plot(frame), &mut self.next);
        }
    }
}

fn next_plot(frame: DesignFrame) -> Plot {
    Plot {
        left: frame.x(860.0),
        base_y: frame.y(722.0),
        width: frame.len(190.0),
        height: frame.len(58.0),
        bin_px: frame.len(4.0).max(1.0),
    }
}

fn paint_skyline(board: &mut ConsoleBoard, frame: DesignFrame) {
    if board.skyline.top.len() < 2 {
        return;
    }
    let ink = ui_style::with_alpha(ui_style::INK, 0.88);
    let top = packed(&board.skyline.top);
    let width = frame.len(5.0).max(1.0);
    board
        .base_mut()
        .draw_polyline_ex(&top, ink)
        .width(width)
        .antialiased(true)
        .done();
    let mut fill = PackedVector2Array::new();
    push_unique(
        &mut fill,
        Vector2::new(board.skyline.left, board.skyline.base_y),
    );
    for point in &board.skyline.top {
        push_unique(&mut fill, Vector2::new(point.x, point.y));
    }
    push_unique(
        &mut fill,
        Vector2::new(board.skyline.right, board.skyline.base_y),
    );
    paint_polygon(board, &fill, ink);
    let ridden = packed(&board.skyline.ridden);
    paint_polygon(board, &ridden, RIDDEN);
    let columns = board.skyline.columns.clone();
    let column_base = board.skyline.base_y;
    paint_columns(board, &columns, column_base, 1.0);
    let snow = ui_style::with_alpha(SNOW, 0.75);
    board
        .base_mut()
        .draw_polyline_ex(&top, snow)
        .width(frame.len(1.25).max(1.0))
        .antialiased(true)
        .done();
    if board.skyline.near.len() >= 2 {
        let near = packed(&board.skyline.near);
        board
            .base_mut()
            .draw_polyline_ex(&near, SNOW)
            .width(frame.len(3.0).max(1.0))
            .antialiased(true)
            .done();
    }
    let marker = Vector2::new(board.skyline.marker.x, board.skyline.marker.y);
    let foot = Vector2::new(board.skyline.marker.x, board.skyline.base_y);
    board
        .base_mut()
        .draw_line_ex(foot, marker, ink)
        .width(frame.len(5.0).max(1.0))
        .antialiased(true)
        .done();
    board
        .base_mut()
        .draw_line_ex(foot, marker, SNOW)
        .width(frame.len(2.0).max(1.0))
        .antialiased(true)
        .done();
    let radius = frame.len(6.0);
    board.base_mut().draw_circle(marker, radius, SNOW);
    board
        .base_mut()
        .draw_arc_ex(marker, radius, 0.0, TAU, 24, ui_style::INK)
        .width(frame.len(2.5).max(1.0))
        .antialiased(true)
        .done();
}

fn paint_columns(board: &mut ConsoleBoard, columns: &[Column], base_y: f32, alpha: f32) {
    for column in columns {
        if (column.x1 - column.x0).abs() < 0.25 {
            continue;
        }
        // A quad lying on the baseline has no area and Godot refuses to triangulate it.
        if (base_y - column.y0).abs() < 0.25 && (base_y - column.y1).abs() < 0.25 {
            continue;
        }
        let mut poly = PackedVector2Array::new();
        push_unique(&mut poly, Vector2::new(column.x0, base_y));
        push_unique(&mut poly, Vector2::new(column.x0, column.y0));
        push_unique(&mut poly, Vector2::new(column.x1, column.y1));
        push_unique(&mut poly, Vector2::new(column.x1, base_y));
        let color = ui_style::with_alpha(ui_style::RAMP[usize::from(column.ramp.min(6))], alpha);
        paint_polygon(board, &poly, color);
    }
}

fn paint_panel(board: &mut ConsoleBoard, frame: DesignFrame) {
    let canvas = board.base().get_canvas_item();
    let rect = Rect2::new(
        Vector2::new(frame.x(32.0), frame.y(644.0)),
        Vector2::new(frame.len(1216.0), frame.len(124.0)),
    );
    board.panel.set_corner_radius_all(frame.px(12.0));
    board.panel.draw(canvas, rect);
    let color = ui_style::with_alpha(SNOW, 0.14);
    let top = frame.y(660.0);
    let bottom = frame.y(752.0);
    let width = frame.len(1.0).max(1.0);
    for x in [312.5_f32, 556.5, 1063.5] {
        let x = frame.x(x);
        board
            .base_mut()
            .draw_line_ex(Vector2::new(x, top), Vector2::new(x, bottom), color)
            .width(width)
            .done();
    }
}

fn paint_numbers(board: &mut ConsoleBoard, frame: DesignFrame) {
    paint_ladder(board, frame);
    paint_hero(board, frame);
    paint_body(board, frame);
    paint_list(board, frame);
}

fn paint_hero(board: &mut ConsoleBoard, frame: DesignFrame) {
    let baseline = frame.y(720.0);
    let label_y = frame.y(748.0);
    let hero = board.model.power_hero.clone();
    let zone = board.model.zone_label.clone();
    let missing = hero == "—";
    let hero_color = if missing { DUSK } else { SNOW };
    let zone_color = if board.model.braking {
        BAD
    } else if missing {
        WARN
    } else if board.model.zone_index == 0 {
        MIST
    } else {
        ui_style::zone_color(board.model.zone_index)
    };
    let hero_font = ui_style::font(Weight::Bold);
    let hero_size = frame.px(88.0);
    let x = frame.x(88.0);
    draw_text(
        board,
        &hero_font,
        Vector2::new(x, baseline),
        &hero,
        hero_size,
        hero_color,
    );
    if !missing {
        let advance = measure(&hero_font, &hero, hero_size);
        let unit_font = ui_style::font_text(Weight::Medium);
        draw_text(
            board,
            &unit_font,
            Vector2::new(x + advance + frame.len(8.0), baseline),
            "W",
            frame.px(24.0),
            MIST,
        );
    }
    let caption = ui_style::font_caption();
    draw_text(
        board,
        &caption,
        Vector2::new(x, label_y),
        &zone,
        frame.px(18.0),
        zone_color,
    );
    paint_w_prime_bar(board, frame, x, missing);
}

fn paint_w_prime_bar(board: &mut ConsoleBoard, frame: DesignFrame, x: f32, missing_power: bool) {
    if missing_power || !board.model.w_prime_visible {
        return;
    }
    let pct = board.model.w_prime_pct;
    let frac = f32::from(pct) / 100.0;
    let bar_y = frame.y(756.0);
    let track_w = frame.len(100.0);
    let track_h = frame.len(4.0).max(1.0);
    let track = Rect2::new(Vector2::new(x, bar_y), Vector2::new(track_w, track_h));
    let fill_color = if pct >= 50 {
        GOOD
    } else if pct >= 25 {
        WARN
    } else {
        BAD
    };
    board
        .base_mut()
        .draw_rect(track, ui_style::with_alpha(SNOW, 0.16));
    if frac > 0.0 {
        let fill = Rect2::new(
            Vector2::new(x, bar_y),
            Vector2::new(track_w * frac, track_h),
        );
        board.base_mut().draw_rect(fill, fill_color);
    }
    let label = format!("W′ {pct}%");
    let caption = ui_style::font_caption();
    draw_text(
        board,
        &caption,
        Vector2::new(x + track_w + frame.len(6.0), frame.y(762.0)),
        &label,
        frame.px(13.0),
        MIST,
    );
}

fn paint_body(board: &mut ConsoleBoard, frame: DesignFrame) {
    let number = ui_style::font(Weight::Bold);
    let unit = ui_style::font_text(Weight::Medium);
    let cadence = board.model.cadence.clone();
    let heart = board.model.heart.clone();
    let speed = board.model.speed.clone();
    let grade = board.model.grade.clone();
    let fonts = (&number, &unit);
    let heart_color = if board.model.heart_zone > 0 {
        ui_style::zone_color(board.model.heart_zone)
    } else {
        SNOW
    };
    let heart_label = if board.model.heart_zone_tag.is_empty() || heart == "—" {
        "bpm".to_owned()
    } else {
        format!("bpm · {}", board.model.heart_zone_tag)
    };
    cell(
        board,
        frame,
        fonts,
        Cell {
            x: 336.0,
            value: &cadence,
            label: "rpm",
            missing: cadence == "—",
            color: SNOW,
        },
    );
    cell(
        board,
        frame,
        fonts,
        Cell {
            x: 452.0,
            value: &heart,
            label: &heart_label,
            missing: heart == "—",
            color: heart_color,
        },
    );
    cell(
        board,
        frame,
        fonts,
        Cell {
            x: 580.0,
            value: &speed,
            label: "km/h",
            missing: false,
            color: SNOW,
        },
    );
    let grade_color = ui_style::grade_color(grade_value(&board.model.grade_ascii));
    cell(
        board,
        frame,
        fonts,
        Cell {
            x: 712.0,
            value: &grade,
            label: "% grade",
            missing: false,
            color: grade_color,
        },
    );
}

fn paint_list(board: &mut ConsoleBoard, frame: DesignFrame) {
    let caption = ui_style::font_caption();
    let unit = ui_style::font_text(Weight::Medium);
    let value_font = ui_style::font(Weight::SemiBold);
    let rows = [
        ("TIME", board.model.elapsed.clone(), String::new()),
        ("DIST", board.model.distance.clone(), "km".to_owned()),
        ("ELEV", board.model.elevation.clone(), "m".to_owned()),
        (
            box_caption(&board.model.last_caption),
            board.model.last_value.clone(),
            board.model.last_unit.clone(),
        ),
    ];
    let ys = [673.0_f32, 698.0, 723.0, 748.0];
    for (index, (caption_text, value, value_unit)) in rows.iter().enumerate() {
        let y = frame.y(ys[index]);
        draw_text(
            board,
            &caption,
            Vector2::new(frame.x(1078.0), y),
            caption_text,
            frame.px(18.0),
            MIST,
        );
        draw_value_right(
            board,
            frame,
            frame.x(1228.0),
            y,
            (&value_font, &unit),
            value,
            value_unit,
        );
    }
}

fn box_caption(caption: &str) -> &'static str {
    match caption {
        "LEFT" => "LEFT",
        _ => "LAP",
    }
}

struct Cell<'a> {
    x: f32,
    value: &'a str,
    label: &'a str,
    missing: bool,
    color: Color,
}

fn cell(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    fonts: (&Gd<godot::classes::Font>, &Gd<godot::classes::Font>),
    cell: Cell<'_>,
) {
    let (number, unit) = fonts;
    let Cell {
        x,
        value,
        label,
        missing,
        color,
    } = cell;
    let value_color = if missing { DUSK } else { color };
    let label_color = if missing { DUSK } else { MIST };
    draw_text(
        board,
        number,
        Vector2::new(frame.x(x), frame.y(720.0)),
        value,
        frame.px(52.0),
        value_color,
    );
    draw_text(
        board,
        unit,
        Vector2::new(frame.x(x), frame.y(748.0)),
        label,
        frame.px(18.0),
        label_color,
    );
}

fn paint_ladder(board: &mut ConsoleBoard, frame: DesignFrame) {
    let canvas = board.base().get_canvas_item();
    let zone = board.model.zone_index;
    let radius = frame.px(2.0).max(1);
    for index in 0..7 {
        let y = frame.y(658.0) + (6 - index) as f32 * frame.len(14.0);
        let active = zone == index as u8 + 1;
        let width = frame.len(if active { 22.0 } else { 16.0 });
        let color = if active {
            ui_style::RAMP[index]
        } else {
            ui_style::with_alpha(ui_style::RAMP[index], 0.34)
        };
        let rect = Rect2::new(
            Vector2::new(frame.x(52.0), y),
            Vector2::new(width, frame.len(12.0)),
        );
        board.seg_style.set_bg_color(color);
        board.seg_style.set_corner_radius_all(radius);
        board.seg_style.set_border_width_all(0);
        board.seg_style.draw(canvas, rect);
    }
}

fn paint_next(board: &mut ConsoleBoard, frame: DesignFrame) {
    if board.next.columns.is_empty() {
        return;
    }
    let base_y = board.next.base_y;
    let columns = board.next.columns.clone();
    paint_columns(board, &columns, base_y, 0.92);
    if board.next.top.len() >= 2 {
        let top = packed(&board.next.top);
        board
            .base_mut()
            .draw_polyline_ex(&top, SNOW)
            .width(frame.len(2.0).max(1.0))
            .antialiased(true)
            .done();
    }
    let tick = ui_style::with_alpha(ui_style::INK, 0.55);
    for step in 1..4 {
        let x = frame.x(860.0) + frame.len(190.0) * step as f32 / 4.0;
        board
            .base_mut()
            .draw_line_ex(
                Vector2::new(x, frame.y(664.0)),
                Vector2::new(x, base_y),
                tick,
            )
            .width(frame.len(1.5).max(1.0))
            .done();
    }
    let left = board.next.left;
    let right = board.next.right;
    board
        .base_mut()
        .draw_line_ex(
            Vector2::new(left, base_y),
            Vector2::new(right, base_y),
            ui_style::with_alpha(SNOW, 0.3),
        )
        .width(frame.len(1.0).max(1.0))
        .done();
    let dot = Vector2::new(board.next.marker.x + frame.len(1.0), board.next.marker.y);
    let radius = frame.len(5.0);
    board.base_mut().draw_circle(dot, radius, SNOW);
    board
        .base_mut()
        .draw_arc_ex(dot, radius, 0.0, TAU, 20, ui_style::INK)
        .width(frame.len(2.0).max(1.0))
        .antialiased(true)
        .done();
    let font = ui_style::font_text(Weight::Medium);
    draw_text(
        board,
        &font,
        Vector2::new(frame.x(860.0), frame.y(748.0)),
        "next 1 km",
        frame.px(18.0),
        MIST,
    );
}

fn paint_chips(board: &mut ConsoleBoard, frame: DesignFrame) -> (f32, f32) {
    board.menu_hit = Rect2::default();
    let kind = board.model.chip.kind;
    let name = board.model.chip.name.clone();
    let detail = board.model.chip.detail.clone();
    let y = frame.y(TOP_ROW_Y);
    let stack = TOP_ROW_Y + TOP_CHIP_H + ui_style::space::GAP as f32;
    let mut left_y = stack;
    let right_y = stack;
    let trainer_w = paint_trainer(board, frame, frame.x(32.0), y, kind, &name, &detail);
    let menu_w = paint_menu(
        board,
        frame,
        frame.x(1248.0),
        y,
        kind == ChipKind::Simulated,
    );
    let gap = frame.len(ui_style::space::GAP as f32);
    if board.pad != PadBadge::Off {
        let pad_w = pad_width(frame, board.pad);
        let menu_left = frame.x(1248.0) - menu_w;
        let right_limit = if board.chrome.segment_name.is_empty() {
            menu_left
        } else {
            ((board.base().get_size().x - frame.len(420.0)) * 0.5).min(menu_left)
        };
        let mut pad_x = frame.x(32.0) + trainer_w + gap;
        let mut pad_y = y;
        if pad_x + pad_w > right_limit - gap {
            pad_x = frame.x(32.0);
            pad_y = frame.y(left_y);
            left_y += TOP_CHIP_H + ui_style::space::GAP as f32;
        }
        paint_pad(board, frame, pad_x, pad_y, board.pad);
    }
    let mut hint_x = frame.x(32.0);
    if board.show_hint {
        hint_x += paint_hint(board, frame, hint_x) + gap;
    }
    if board.show_lane {
        let lane_w = paint_lane_hint(board, frame, hint_x);
        hint_x += lane_w + gap;
    }
    if board.show_brake {
        hint_x += paint_brake_hint(board, frame, hint_x) + gap;
    }
    if !board.prompts.powerup.is_empty() {
        let text = board.prompts.powerup.clone();
        hint_x += paint_prompt(board, frame, hint_x, frame.y(562.0), &text) + gap;
    }
    if !board.prompts.workout.is_empty() {
        let text = board.prompts.workout.clone();
        hint_x += paint_prompt(board, frame, hint_x, frame.y(562.0), &text) + gap;
    }
    if !board.fish_text.is_empty() {
        paint_fish_chip(board, frame, hint_x, &board.fish_text.clone());
    }
    (left_y, right_y)
}

fn paint_trainer(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    x: f32,
    y: f32,
    kind: ChipKind,
    name: &str,
    detail: &str,
) -> f32 {
    let name_font = ui_style::font_text(Weight::SemiBold);
    let detail_font = ui_style::font_text(Weight::Medium);
    let name_size = frame.px(20.0);
    let detail_size = frame.px(18.0);
    let icon = frame.len(icon_design(kind));
    let mut width = frame.len(14.0) + icon + frame.len(8.0) + measure(&name_font, name, name_size);
    if !detail.is_empty() {
        width += frame.len(8.0) + measure(&detail_font, detail, detail_size);
    }
    width += frame.len(14.0);
    paint_pill(board, frame, x, y, width, frame.len(36.0));
    let mark = Vector2::new(x + frame.len(14.0) + icon * 0.5, y + frame.len(18.0));
    paint_mark(board, frame, mark, kind);
    let text_x = x + frame.len(14.0) + icon + frame.len(8.0);
    let baseline = y + frame.len(18.0) + frame.len(20.0) * 0.35;
    draw_text(
        board,
        &name_font,
        Vector2::new(text_x, baseline),
        name,
        name_size,
        SNOW,
    );
    if !detail.is_empty() {
        let color = match kind {
            ChipKind::Reconnecting | ChipKind::Searching => WARN,
            ChipKind::Failed => BAD,
            _ => MIST,
        };
        let dx = measure(&name_font, name, name_size) + frame.len(8.0);
        draw_text(
            board,
            &detail_font,
            Vector2::new(text_x + dx, baseline),
            detail,
            detail_size,
            color,
        );
    }
    width
}

fn paint_menu(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    right: f32,
    y: f32,
    _keyboard: bool,
) -> f32 {
    let text = if board.prompts.menu.is_empty() {
        pp_view::prompts::ride_prompts(pp_view::prompts::InputMode::Keyboard, false, false).menu
    } else {
        board.prompts.menu.clone()
    };
    let x = right - prompt_width(frame, &text);
    let height = frame.len(TOP_CHIP_H);
    let width = paint_prompt(board, frame, x, y, &text);
    board.menu_hit = Rect2::new(Vector2::new(x, y), Vector2::new(width, height));
    width
}

fn paint_hint(board: &mut ConsoleBoard, frame: DesignFrame, x: f32) -> f32 {
    let text = if board.prompts.power.is_empty() {
        "Power".to_owned()
    } else {
        board.prompts.power.clone()
    };
    paint_prompt(board, frame, x, frame.y(562.0), &text)
}

fn paint_lane_hint(board: &mut ConsoleBoard, frame: DesignFrame, x: f32) -> f32 {
    let text = if board.prompts.lane.is_empty() {
        "Lane".to_owned()
    } else {
        board.prompts.lane.clone()
    };
    paint_prompt(board, frame, x, frame.y(562.0), &text)
}

fn paint_brake_hint(board: &mut ConsoleBoard, frame: DesignFrame, x: f32) -> f32 {
    let text = if board.prompts.brake.is_empty() {
        "Brake".to_owned()
    } else {
        board.prompts.brake.clone()
    };
    paint_prompt(board, frame, x, frame.y(562.0), &text)
}

fn paint_prompt(board: &mut ConsoleBoard, frame: DesignFrame, x: f32, y: f32, text: &str) -> f32 {
    let font = ui_style::font_text(Weight::SemiBold);
    let size = frame.px(16.0);
    let width = prompt_width(frame, text);
    paint_pill(board, frame, x, y, width, frame.len(36.0));
    draw_text(
        board,
        &font,
        Vector2::new(
            x + frame.len(14.0),
            y + frame.len(18.0) + frame.len(16.0) * 0.35,
        ),
        text,
        size,
        SNOW,
    );
    width
}

fn prompt_width(frame: DesignFrame, text: &str) -> f32 {
    let font = ui_style::font_text(Weight::SemiBold);
    frame.len(28.0) + measure(&font, text, frame.px(16.0))
}

fn paint_fish_chip(board: &mut ConsoleBoard, frame: DesignFrame, x: f32, text: &str) {
    let font = ui_style::font_text(Weight::SemiBold);
    let word = measure(&font, text, frame.px(18.0));
    let width = frame.len(14.0) + frame.len(18.0) + frame.len(8.0) + word + frame.len(14.0);
    let y = frame.y(562.0);
    paint_pill(board, frame, x, y, width, frame.len(TOP_CHIP_H));
    let mid = y + frame.len(18.0);
    paint_fish_mark(
        board,
        frame,
        Vector2::new(x + frame.len(14.0) + frame.len(8.0), mid),
    );
    draw_text(
        board,
        &font,
        Vector2::new(
            x + frame.len(14.0) + frame.len(18.0) + frame.len(8.0),
            mid + frame.len(18.0) * 0.35,
        ),
        text,
        frame.px(18.0),
        ui_style::SUN,
    );
}

fn paint_fish_mark(board: &mut ConsoleBoard, frame: DesignFrame, center: Vector2) {
    let mut body = PackedVector2Array::new();
    body.push(center + Vector2::new(-frame.len(8.0), 0.0));
    body.push(center + Vector2::new(frame.len(2.0), -frame.len(4.0)));
    body.push(center + Vector2::new(frame.len(6.0), 0.0));
    body.push(center + Vector2::new(frame.len(2.0), frame.len(4.0)));
    paint_polygon(board, &body, ui_style::SUN);
    board.base_mut().draw_line(
        center + Vector2::new(frame.len(6.0), 0.0),
        center + Vector2::new(frame.len(10.0), -frame.len(4.0)),
        ui_style::SUN,
    );
    board.base_mut().draw_line(
        center + Vector2::new(frame.len(6.0), 0.0),
        center + Vector2::new(frame.len(10.0), frame.len(4.0)),
        ui_style::SUN,
    );
}

/// Maximum controller count painted as an exact decimal; higher counts show `"99+"`.
const MAX_PAD_COUNT_LABEL: u8 = 99;

fn pad_width(frame: DesignFrame, badge: PadBadge) -> f32 {
    let font = ui_style::font_text(Weight::SemiBold);
    let label = pad_label(badge);
    frame.len(14.0)
        + frame.len(22.0)
        + frame.len(8.0)
        + measure(&font, &label, frame.px(18.0))
        + frame.len(14.0)
}

fn pad_label(badge: PadBadge) -> Cow<'static, str> {
    match badge {
        PadBadge::Off => Cow::Borrowed(""),
        PadBadge::Scanning => Cow::Borrowed("…"),
        PadBadge::Count(n) => match n {
            0 => Cow::Borrowed("0"),
            1 => Cow::Borrowed("1"),
            2 => Cow::Borrowed("2"),
            3 => Cow::Borrowed("3"),
            4 => Cow::Borrowed("4"),
            5 => Cow::Borrowed("5"),
            6 => Cow::Borrowed("6"),
            7 => Cow::Borrowed("7"),
            8 => Cow::Borrowed("8"),
            9 => Cow::Borrowed("9"),
            10..=MAX_PAD_COUNT_LABEL => Cow::Owned(n.to_string()),
            _ => Cow::Borrowed("99+"),
        },
        PadBadge::Unavailable => Cow::Borrowed("!"),
    }
}

fn paint_pad(board: &mut ConsoleBoard, frame: DesignFrame, x: f32, y: f32, badge: PadBadge) {
    let font = ui_style::font_text(Weight::SemiBold);
    let label = pad_label(badge);
    let color = match badge {
        PadBadge::Count(_) => ui_style::GOOD,
        PadBadge::Unavailable => ui_style::WARN,
        _ => ui_style::DUSK,
    };
    let width = pad_width(frame, badge);
    paint_pill(board, frame, x, y, width, frame.len(36.0));
    let mid = Vector2::new(x + frame.len(14.0) + frame.len(11.0), y + frame.len(18.0));
    paint_gamepad(board, frame, mid, color);
    draw_text(
        board,
        &font,
        Vector2::new(
            x + frame.len(14.0) + frame.len(22.0) + frame.len(8.0),
            mid.y + frame.len(18.0) * 0.35,
        ),
        &label,
        frame.px(18.0),
        color,
    );
}

fn paint_gamepad(board: &mut ConsoleBoard, frame: DesignFrame, center: Vector2, color: Color) {
    let body = Rect2::new(
        center - Vector2::new(frame.len(9.0), frame.len(6.0)),
        Vector2::new(frame.len(18.0), frame.len(12.0)),
    );
    board
        .base_mut()
        .draw_rect_ex(body, color)
        .filled(false)
        .width(frame.len(1.5).max(1.0))
        .done();
    let arm = frame.len(3.0);
    board.base_mut().draw_line(
        center + Vector2::new(-frame.len(4.0), 0.0),
        center + Vector2::new(-frame.len(4.0) + arm, 0.0),
        color,
    );
    board.base_mut().draw_line(
        center + Vector2::new(-frame.len(2.5), -frame.len(1.5)),
        center + Vector2::new(-frame.len(2.5), frame.len(1.5)),
        color,
    );
    board.base_mut().draw_circle(
        center + Vector2::new(frame.len(3.5), -frame.len(1.5)),
        frame.len(1.2),
        color,
    );
    board.base_mut().draw_circle(
        center + Vector2::new(frame.len(5.5), frame.len(1.2)),
        frame.len(1.2),
        color,
    );
}

pub(crate) fn paint_box(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    x: f32,
    y: f32,
    width: f32,
    height: f32,
    radius: i32,
) {
    let canvas = board.base().get_canvas_item();
    board.chip_style.set_corner_radius_all(radius);
    board.chip_style.set_border_width_all(frame.px(1.0).max(1));
    board.chip_style.draw(
        canvas,
        Rect2::new(Vector2::new(x, y), Vector2::new(width, height)),
    );
}

pub(crate) fn paint_card(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    x: f32,
    y: f32,
    width: f32,
    height: f32,
) {
    paint_box(board, frame, x, y, width, height, frame.px(12.0).max(1));
}

pub(crate) fn paint_pill(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    x: f32,
    y: f32,
    width: f32,
    height: f32,
) {
    let radius = (height * 0.5).round().max(1.0) as i32;
    paint_box(board, frame, x, y, width, height, radius);
}

fn paint_mark(board: &mut ConsoleBoard, frame: DesignFrame, center: Vector2, kind: ChipKind) {
    let radius = frame.len(7.0);
    match kind {
        ChipKind::Controlled => board.base_mut().draw_circle(center, radius, GOOD),
        ChipKind::ReadingOnly => {
            board
                .base_mut()
                .draw_arc_ex(center, frame.len(5.5), 0.0, TAU, 24, GOOD)
                .width(frame.len(3.0).max(1.0))
                .antialiased(true)
                .done();
        }
        ChipKind::Reconnecting | ChipKind::Searching => {
            let spin_radius = frame.len(6.5);
            board
                .base_mut()
                .draw_arc_ex(
                    center,
                    spin_radius,
                    0.0,
                    TAU,
                    24,
                    ui_style::with_alpha(WARN, 0.25),
                )
                .width(frame.len(3.0).max(1.0))
                .antialiased(true)
                .done();
            let sweep = 100.0_f32.to_radians();
            let spin = board.spin;
            board
                .base_mut()
                .draw_arc_ex(center, spin_radius, spin, spin + sweep, 16, WARN)
                .width(frame.len(3.0).max(1.0))
                .antialiased(true)
                .done();
        }
        ChipKind::Failed => board.base_mut().draw_circle(center, radius, BAD),
        ChipKind::Simulated => paint_keyboard(board, frame, center),
    }
}

fn paint_keyboard(board: &mut ConsoleBoard, frame: DesignFrame, center: Vector2) {
    let rect = Rect2::new(
        center - Vector2::new(frame.len(11.0), frame.len(7.0)),
        Vector2::new(frame.len(22.0), frame.len(14.0)),
    );
    board
        .base_mut()
        .draw_rect_ex(rect, MIST)
        .filled(false)
        .width(frame.len(1.5).max(1.0))
        .done();
    for row in 0..2 {
        for col in 0..3 {
            let key = Rect2::new(
                center
                    + Vector2::new(
                        frame.len(-6.75) + col as f32 * frame.len(5.0),
                        frame.len(-3.25) + row as f32 * frame.len(4.0),
                    ),
                Vector2::new(frame.len(3.5), frame.len(2.5)),
            );
            board.base_mut().draw_rect(key, MIST);
        }
    }
}

fn draw_value_right(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    right: f32,
    baseline: f32,
    fonts: (&Gd<godot::classes::Font>, &Gd<godot::classes::Font>),
    value: &str,
    unit: &str,
) {
    let (value_font, unit_font) = fonts;
    let value_size = frame.px(22.0);
    let unit_size = frame.px(18.0);
    let value_w = measure(value_font, value, value_size);
    let unit_w = if unit.is_empty() {
        0.0
    } else {
        measure(unit_font, unit, unit_size)
    };
    let gap = if unit.is_empty() { 0.0 } else { frame.len(4.0) };
    let x = right - value_w - gap - unit_w;
    draw_text(
        board,
        value_font,
        Vector2::new(x, baseline),
        value,
        value_size,
        SNOW,
    );
    if !unit.is_empty() {
        draw_text(
            board,
            unit_font,
            Vector2::new(x + value_w + gap, baseline),
            unit,
            unit_size,
            MIST,
        );
    }
}

pub(crate) fn draw_text(
    board: &mut ConsoleBoard,
    font: &Gd<godot::classes::Font>,
    pos: Vector2,
    text: &str,
    size: i32,
    color: Color,
) {
    board
        .base_mut()
        .draw_string_ex(font, pos, text)
        .font_size(size)
        .modulate(color)
        .done();
}

pub(crate) fn draw_text_right(
    board: &mut ConsoleBoard,
    font: &Gd<godot::classes::Font>,
    right: f32,
    baseline: f32,
    text: &str,
    size: i32,
    color: Color,
) {
    let width = measure(font, text, size);
    draw_text(
        board,
        font,
        Vector2::new(right - width, baseline),
        text,
        size,
        color,
    );
}

pub(crate) fn measure(font: &Gd<godot::classes::Font>, text: &str, size: i32) -> f32 {
    font.get_string_size_ex(text).font_size(size).done().x
}

fn packed(points: &[pp_view::elevation::Pt]) -> PackedVector2Array {
    let mut out = PackedVector2Array::new();
    for point in points {
        push_unique(&mut out, Vector2::new(point.x, point.y));
    }
    out
}

fn push_unique(poly: &mut PackedVector2Array, point: Vector2) {
    if let Some(prev) = poly.get(poly.len().saturating_sub(1))
        && prev.distance_to(point) < 0.35
    {
        return;
    }
    poly.push(point);
}

/// Godot `draw_colored_polygon` logs `Invalid polygon data, triangulation failed`
/// when the ring has no area. At the start line the ridden skyline is three
/// collinear points on the left edge, so skip those fills.
fn paint_polygon(board: &mut ConsoleBoard, poly: &PackedVector2Array, color: Color) {
    if !polygon_can_fill(poly) {
        return;
    }
    board.base_mut().draw_colored_polygon(poly, color);
}

fn polygon_can_fill(poly: &PackedVector2Array) -> bool {
    let mut n = poly.len();
    if n >= 2 && poly[0].distance_to(poly[n - 1]) < 0.35 {
        n -= 1;
    }
    if n < 3 {
        return false;
    }
    let mut sum = 0.0;
    for i in 0..n {
        let a = poly[i];
        let b = poly[(i + 1) % n];
        sum += a.x * b.y - b.x * a.y;
    }
    (sum * 0.5).abs() >= 0.5
}

fn grade_value(ascii: &str) -> f32 {
    ascii.parse().unwrap_or(0.0)
}

fn icon_design(kind: ChipKind) -> f32 {
    match kind {
        ChipKind::Simulated => 22.0,
        ChipKind::Reconnecting | ChipKind::Searching => 16.0,
        _ => 14.0,
    }
}
