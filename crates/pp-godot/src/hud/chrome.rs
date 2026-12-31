//! Segment, ghost, powerup, and workout chrome painted on the console.

use std::f32::consts::TAU;

use godot::builtin::{Rect2, Vector2};
use godot::obj::Gd;
use godot::prelude::*;
use pp_view::arcade::powerup_accent_rgb;

use crate::hud_minimap::{PANEL_SIZE, PANEL_Y};
use crate::ui_style::{self, BAD, DUSK, DesignFrame, GOOD, MIST, SNOW, Weight};

use super::console_board::{
    ConsoleBoard, draw_text, draw_text_right, measure, paint_card, paint_pill,
};
use super::{SEGMENT_H, TOP_CHIP_H, TOP_ROW_Y};

/// Segment, ghost, and powerup readouts for one frame.
#[derive(Clone, Debug, PartialEq)]
pub struct RideChrome {
    /// Empty hides the segment panel.
    pub segment_name: String,
    /// Running clock, already formatted.
    pub segment_time: String,
    /// Split text, already formatted.
    pub segment_split: String,
    /// True when the split is ahead of the best, or there is no best yet.
    pub segment_ahead: bool,
    /// 0 at the start line, 1 at the finish.
    pub segment_fraction: f32,
    /// Empty hides the ghost chip.
    pub ghost: String,
    /// Empty hides the powerup slot.
    pub power_name: String,
    /// 1 feather, 2 aero, 3 burst, 0 none.
    pub power_kind: u8,
    /// The effect is running, so the ring drains and boost visuals play.
    pub power_active: bool,
    /// Remaining time over the full duration, 1 full and 0 empty.
    pub power_fill: f32,
    /// Empty hides the finish card.
    pub card_title: String,
    /// Second line of the finish card.
    pub card_line: String,
    /// Empty hides the draft chip.
    pub draft: String,
    /// Empty hides the workout card.
    pub workout_title: String,
    /// Target watts, or Open.
    pub workout_target: String,
    /// 0 hidden, 1 in range, 2 out of range, 3 not judged yet.
    pub workout_range: u8,
    /// Time left in the step.
    pub workout_clock: String,
    /// Next interval. Empty hides the line.
    pub workout_next: String,
    /// `+5%` or empty.
    pub workout_bias: String,
    /// The trainer is holding an ERG target.
    pub workout_erg: bool,
    /// Cue banner. Empty hides it.
    pub workout_cue: String,
    /// Mini profile, FTP fraction at the left of each bar.
    pub workout_bars: Vec<f32>,
    /// Cursor through the plan, 0 to 1.
    pub workout_cursor: f32,
    /// Empty hides the group riders chip.
    pub group_chip_label: String,
    /// Count beside the chip label.
    pub group_chip_detail: String,
    /// Neighbour HUD rows for the riders card.
    pub group_neighbours: Vec<pp_view::together::GroupNeighbour>,
}

impl Default for RideChrome {
    fn default() -> Self {
        Self {
            segment_name: String::new(),
            segment_time: String::new(),
            segment_split: String::new(),
            segment_ahead: true,
            segment_fraction: 0.0,
            ghost: String::new(),
            power_name: String::new(),
            power_kind: 0,
            power_active: false,
            power_fill: 1.0,
            card_title: String::new(),
            card_line: String::new(),
            draft: String::new(),
            workout_title: String::new(),
            workout_target: String::new(),
            workout_range: 0,
            workout_clock: String::new(),
            workout_next: String::new(),
            workout_bias: String::new(),
            workout_erg: false,
            workout_cue: String::new(),
            workout_bars: Vec::new(),
            workout_cursor: 0.0,
            group_chip_label: String::new(),
            group_chip_detail: String::new(),
            group_neighbours: Vec::new(),
        }
    }
}

pub(crate) fn paint_chrome(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    mut left_y: f32,
    mut right_y: f32,
) {
    let segment_open = !board.chrome.segment_name.is_empty();
    if segment_open {
        let name = board.chrome.segment_name.clone();
        let time = board.chrome.segment_time.clone();
        let split = board.chrome.segment_split.clone();
        let ahead = board.chrome.segment_ahead;
        let fraction = board.chrome.segment_fraction;
        paint_segment(board, frame, &name, &time, &split, ahead, fraction);
    }
    if !board.chrome.ghost.is_empty() {
        let text = board.chrome.ghost.clone();
        paint_ghost_chip(board, frame, &text, segment_open, &mut right_y);
    }
    if !board.chrome.power_name.is_empty() {
        let name = board.chrome.power_name.clone();
        let kind = board.chrome.power_kind;
        let active = board.chrome.power_active;
        let fill = board.chrome.power_fill;
        paint_power_slot(board, frame, &name, kind, active, fill);
    }
    if !board.chrome.card_title.is_empty() {
        let title = board.chrome.card_title.clone();
        let line = board.chrome.card_line.clone();
        paint_finish_card(board, frame, &title, &line, segment_open);
    }
    if !board.chrome.draft.is_empty() {
        let text = board.chrome.draft.clone();
        paint_draft(board, frame, &text, &mut left_y);
    }
    if !board.chrome.group_chip_label.is_empty() {
        paint_group_ride(board, frame, &mut right_y);
    }
    if !board.chrome.workout_title.is_empty() {
        paint_workout(board, frame, left_y);
    }
    if !board.chrome.workout_cue.is_empty() {
        let text = board.chrome.workout_cue.clone();
        paint_cue(board, frame, &text);
    }
}

fn paint_segment(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    name: &str,
    time: &str,
    split: &str,
    ahead: bool,
    fraction: f32,
) {
    let font = ui_style::font_text(Weight::SemiBold);
    let size = frame.px(18.0);
    let width = frame.len(420.0);
    let height = frame.len(SEGMENT_H);
    let x = (board.base().get_size().x - width) * 0.5;
    let y = frame.y(TOP_ROW_Y);
    let baseline = y + frame.len(26.0);
    let inset = x + width - frame.len(16.0);
    paint_card(board, frame, x, y, width, height);
    draw_text(
        board,
        &font,
        Vector2::new(x + frame.len(16.0), baseline),
        name,
        size,
        SNOW,
    );
    let split_color = if ahead { GOOD } else { BAD };
    if !split.is_empty() {
        draw_text_right(board, &font, inset, baseline, split, size, split_color);
        let split_w = measure(&font, split, size);
        let time_right = inset - split_w - frame.len(12.0);
        draw_text_right(board, &font, time_right, baseline, time, size, SNOW);
    } else {
        draw_text_right(board, &font, inset, baseline, time, size, SNOW);
    }
    let bar_x = x + frame.len(16.0);
    let bar_y = y + frame.len(40.0);
    let bar_w = width - frame.len(32.0);
    let bar_h = frame.len(8.0);
    let radius = frame.px(4.0).max(1);
    let canvas = board.base().get_canvas_item();
    board
        .seg_style
        .set_bg_color(ui_style::with_alpha(SNOW, 0.25));
    board.seg_style.set_corner_radius_all(radius);
    board.seg_style.set_border_width_all(0);
    board.seg_style.draw(
        canvas,
        Rect2::new(Vector2::new(bar_x, bar_y), Vector2::new(bar_w, bar_h)),
    );
    let fill_w = bar_w * fraction.clamp(0.0, 1.0);
    if fill_w > 0.5 {
        board.seg_style.set_bg_color(ui_style::SUN);
        board.seg_style.draw(
            canvas,
            Rect2::new(Vector2::new(bar_x, bar_y), Vector2::new(fill_w, bar_h)),
        );
    }
}

fn paint_ghost_chip(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    text: &str,
    segment_open: bool,
    right_y: &mut f32,
) {
    let font = ui_style::font_text(Weight::SemiBold);
    let word = measure(&font, text, frame.px(16.0));
    let width = word + frame.len(28.0);
    let height = frame.len(TOP_CHIP_H);
    let text_y = |y: f32| y + frame.len(18.0) + frame.len(16.0) * 0.35;
    let (x, y) = if segment_open {
        if board.minimap_visible {
            // The raised map occupies the top-right, so the ghost sits
            // under the climb/sprint panel instead of stacking there.
            (
                (board.base().get_size().x - width) * 0.5,
                frame.y(TOP_ROW_Y + SEGMENT_H + ui_style::space::GAP as f32),
            )
        } else {
            let y = frame.y(*right_y);
            let x = frame.x(1248.0) - width;
            *right_y += TOP_CHIP_H + ui_style::space::GAP as f32;
            (x, y)
        }
    } else {
        (
            (board.base().get_size().x - width) * 0.5,
            frame.y(TOP_ROW_Y),
        )
    };
    paint_pill(board, frame, x, y, width, height);
    draw_text(
        board,
        &font,
        Vector2::new(x + frame.len(14.0), text_y(y)),
        text,
        frame.px(16.0),
        Color::from_rgb(0.7, 0.86, 1.0),
    );
}

fn power_accent(kind: u8) -> Color {
    let [r, g, b] = powerup_accent_rgb(kind);
    Color::from_rgb(r, g, b)
}

fn paint_power_slot(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    name: &str,
    kind: u8,
    active: bool,
    fill: f32,
) {
    let font = ui_style::font_text(Weight::SemiBold);
    let width = frame.len(14.0)
        + frame.len(32.0)
        + frame.len(8.0)
        + measure(&font, name, frame.px(18.0))
        + frame.len(18.0);
    let x = frame.x(1248.0) - width;
    let y = frame.y(562.0 + TOP_CHIP_H - 44.0);
    let height = frame.len(44.0);
    let accent = power_accent(kind);
    if active {
        let radius = (height * 0.5).round().max(1.0) as i32;
        let canvas = board.base().get_canvas_item();
        board
            .seg_style
            .set_bg_color(ui_style::with_alpha(ui_style::INK, 0.90));
        board
            .seg_style
            .set_border_color(ui_style::with_alpha(accent, 0.72));
        board.seg_style.set_border_width_all(frame.px(2.0).max(1));
        board.seg_style.set_corner_radius_all(radius);
        board.seg_style.draw(
            canvas,
            Rect2::new(Vector2::new(x, y), Vector2::new(width, height)),
        );
    } else {
        paint_pill(board, frame, x, y, width, height);
    }
    let center = Vector2::new(x + frame.len(30.0), y + frame.len(22.0));
    paint_power_icon(board, frame, center, kind, accent);
    if active {
        let arc_r = frame.len(14.0);
        board
            .base_mut()
            .draw_arc_ex(
                center,
                arc_r,
                0.0,
                TAU,
                32,
                ui_style::with_alpha(accent, 0.24),
            )
            .width(frame.len(2.5).max(1.0))
            .antialiased(true)
            .done();
        board
            .base_mut()
            .draw_arc_ex(
                center,
                arc_r,
                -std::f32::consts::FRAC_PI_2,
                -std::f32::consts::FRAC_PI_2 + TAU * fill.clamp(0.0, 1.0),
                32,
                accent,
            )
            .width(frame.len(2.5).max(1.0))
            .antialiased(true)
            .done();
    }
    draw_text(
        board,
        &font,
        Vector2::new(
            x + frame.len(54.0),
            y + frame.len(22.0) + frame.len(18.0) * 0.35,
        ),
        name,
        frame.px(18.0),
        SNOW,
    );
}

fn paint_power_icon(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    center: Vector2,
    kind: u8,
    color: Color,
) {
    let s = frame.len(10.0);
    match kind {
        1 => {
            let mut plume = PackedVector2Array::new();
            plume.push(center + Vector2::new(-s * 0.65, s * 0.55));
            plume.push(center + Vector2::new(-s * 0.50, -s * 0.25));
            plume.push(center + Vector2::new(s * 0.20, -s * 0.85));
            plume.push(center + Vector2::new(s * 0.85, -s * 0.85));
            plume.push(center + Vector2::new(s * 0.70, -s * 0.05));
            plume.push(center + Vector2::new(s * 0.10, s * 0.50));
            board.base_mut().draw_colored_polygon(&plume, color);
            board
                .base_mut()
                .draw_line_ex(
                    center + Vector2::new(-s * 0.85, s * 0.85),
                    center + Vector2::new(s * 0.65, -s * 0.65),
                    ui_style::with_alpha(ui_style::INK, 0.85),
                )
                .width(frame.len(1.6).max(1.0))
                .antialiased(true)
                .done();
        }
        2 => {
            let mut wing = PackedVector2Array::new();
            wing.push(center + Vector2::new(-s, 0.0));
            wing.push(center + Vector2::new(s, -s * 0.45));
            wing.push(center + Vector2::new(s * 0.2, 0.0));
            wing.push(center + Vector2::new(s, s * 0.45));
            board.base_mut().draw_colored_polygon(&wing, color);
        }
        _ => {
            let mut bolt = PackedVector2Array::new();
            bolt.push(center + Vector2::new(-s * 0.05, -s * 0.95));
            bolt.push(center + Vector2::new(s * 0.55, -s * 0.95));
            bolt.push(center + Vector2::new(s * 0.05, -s * 0.08));
            bolt.push(center + Vector2::new(s * 0.50, -s * 0.08));
            bolt.push(center + Vector2::new(-s * 0.35, s * 0.95));
            bolt.push(center + Vector2::new(-s * 0.02, s * 0.12));
            bolt.push(center + Vector2::new(-s * 0.50, s * 0.12));
            board.base_mut().draw_colored_polygon(&bolt, color);
        }
    }
}

/// Vertical gap below the active segment bar when the finish card stacks beneath it.
const FINISH_CARD_GAP: f32 = 10.0;

fn finish_card_top_y(segment_open: bool) -> f32 {
    if segment_open {
        TOP_ROW_Y + SEGMENT_H + FINISH_CARD_GAP
    } else {
        TOP_ROW_Y
    }
}

fn paint_finish_card(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    title: &str,
    line: &str,
    segment_open: bool,
) {
    let font = ui_style::font_text(Weight::SemiBold);
    let width = (measure(&font, title, frame.px(22.0)).max(measure(&font, line, frame.px(18.0)))
        + frame.len(40.0))
    .clamp(frame.len(260.0), frame.len(520.0));
    let height = frame.len(88.0);
    let x = (board.base().get_size().x - width) * 0.5;
    let y = frame.y(finish_card_top_y(segment_open));
    paint_card(board, frame, x, y, width, height);
    draw_text(
        board,
        &font,
        Vector2::new(x + frame.len(20.0), y + frame.len(36.0)),
        title,
        frame.px(22.0),
        SNOW,
    );
    draw_text(
        board,
        &font,
        Vector2::new(x + frame.len(20.0), y + frame.len(66.0)),
        line,
        frame.px(18.0),
        if line.starts_with('+') { BAD } else { GOOD },
    );
}

fn paint_group_ride(board: &mut ConsoleBoard, frame: DesignFrame, right_y: &mut f32) {
    let layout = pp_view::together::GROUP_RIDE_HUD_LAYOUT;
    let label = board.chrome.group_chip_label.clone();
    let detail = board.chrome.group_chip_detail.clone();
    let neighbours = board.chrome.group_neighbours.clone();
    let top_y = if board.minimap_visible {
        PANEL_Y + PANEL_SIZE + ui_style::space::GAP as f32
    } else {
        layout.min_y.max(*right_y)
    };
    let right = frame.x(layout.right_x);
    let pad_x = frame.len(layout.pad_x);
    let font_size = frame.px(layout.font_size);
    let header_font = ui_style::font_text(Weight::SemiBold);
    let name_font = ui_style::font_text(Weight::Medium);
    let num_font = ui_style::font(Weight::SemiBold);

    if neighbours.is_empty() {
        let label_w = measure(&header_font, &label, font_size);
        let detail_w = if detail.is_empty() {
            0.0
        } else {
            measure(&num_font, &detail, font_size) + frame.len(8.0)
        };
        let width = label_w + detail_w + pad_x * 2.0;
        let x = right - width;
        let y = frame.y(top_y);
        let height = frame.len(layout.pill_h);
        let baseline = frame.y(layout.header_baseline_y(top_y, false));
        paint_pill(board, frame, x, y, width, height);
        draw_text(
            board,
            &header_font,
            Vector2::new(x + pad_x, baseline),
            &label,
            font_size,
            SNOW,
        );
        if !detail.is_empty() {
            draw_text(
                board,
                &num_font,
                Vector2::new(x + pad_x + label_w + frame.len(8.0), baseline),
                &detail,
                font_size,
                MIST,
            );
        }
    } else {
        let col_gap = frame.len(layout.column_gap);
        let label_w = measure(&header_font, &label, font_size);
        let detail_w = if detail.is_empty() {
            0.0
        } else {
            measure(&num_font, &detail, font_size)
        };
        let header_w = label_w
            + if detail.is_empty() {
                0.0
            } else {
                col_gap + detail_w
            };
        let mut content_w = header_w;
        for row in &neighbours {
            let row_w = measure(&name_font, &row.name, font_size)
                + col_gap
                + measure(&num_font, &row.gap, font_size);
            content_w = content_w.max(row_w);
        }
        let width = (content_w + pad_x * 2.0)
            .clamp(frame.len(layout.min_card_w), frame.len(layout.max_card_w));
        let x = right - width;
        let y = frame.y(top_y);
        let height = frame.len(layout.height(neighbours.len()));
        paint_card(board, frame, x, y, width, height);
        let header_y = frame.y(layout.header_baseline_y(top_y, true));
        draw_text(
            board,
            &header_font,
            Vector2::new(x + pad_x, header_y),
            &label,
            font_size,
            SNOW,
        );
        if !detail.is_empty() {
            draw_text_right(
                board,
                &num_font,
                x + width - pad_x,
                header_y,
                &detail,
                font_size,
                MIST,
            );
        }
        let div_y = frame.y(layout.divider_y(top_y));
        board
            .base_mut()
            .draw_line_ex(
                Vector2::new(x + pad_x, div_y),
                Vector2::new(x + width - pad_x, div_y),
                ui_style::with_alpha(SNOW, 0.14),
            )
            .width(frame.len(1.0).max(1.0))
            .done();
        for (index, row) in neighbours.iter().enumerate() {
            let row_y = frame.y(layout.row_baseline_y(top_y, index));
            let name_color = if row.stale { DUSK } else { SNOW };
            let gap_color = if row.stale { DUSK } else { MIST };
            let gap_w = measure(&num_font, &row.gap, font_size);
            draw_text_right(
                board,
                &num_font,
                x + width - pad_x,
                row_y,
                &row.gap,
                font_size,
                gap_color,
            );
            let avail = (width - pad_x * 2.0 - gap_w - col_gap).max(0.0);
            let shown_name = ellipsize(&name_font, &row.name, font_size, avail);
            draw_text(
                board,
                &name_font,
                Vector2::new(x + pad_x, row_y),
                &shown_name,
                font_size,
                name_color,
            );
        }
    }
    *right_y = top_y + layout.height(neighbours.len()) + ui_style::space::GAP as f32;
}

fn ellipsize(font: &Gd<godot::classes::Font>, text: &str, size: i32, max_width: f32) -> String {
    if max_width <= 0.0 {
        return String::new();
    }
    if measure(font, text, size) <= max_width {
        return text.to_owned();
    }
    let mut prefix = text.to_owned();
    while !prefix.is_empty() {
        prefix.pop();
        while !prefix.is_empty() && !prefix.is_char_boundary(prefix.len()) {
            prefix.pop();
        }
        let candidate = if prefix.is_empty() {
            "…".to_owned()
        } else {
            format!("{prefix}…")
        };
        if measure(font, &candidate, size) <= max_width {
            return candidate;
        }
    }
    if measure(font, "…", size) <= max_width {
        "…".to_owned()
    } else {
        String::new()
    }
}

fn paint_draft(board: &mut ConsoleBoard, frame: DesignFrame, text: &str, left_y: &mut f32) {
    let font = ui_style::font_text(Weight::SemiBold);
    let word = measure(&font, text, frame.px(16.0));
    let width = word + frame.len(28.0);
    let x = frame.x(32.0);
    let y = frame.y(*left_y);
    let height = frame.len(TOP_CHIP_H);
    paint_pill(board, frame, x, y, width, height);
    draw_text(
        board,
        &font,
        Vector2::new(
            x + frame.len(14.0),
            y + frame.len(18.0) + frame.len(16.0) * 0.35,
        ),
        text,
        frame.px(16.0),
        ui_style::GOOD,
    );
    *left_y += TOP_CHIP_H + ui_style::space::GAP as f32;
}

fn paint_workout(board: &mut ConsoleBoard, frame: DesignFrame, left_y: f32) {
    let font = ui_style::font_text(Weight::SemiBold);
    let chrome = board.chrome.clone();
    let x = frame.x(32.0);
    let y = frame.y(left_y);
    let width = frame.len(360.0);
    let height = frame.len(118.0);
    paint_card(board, frame, x, y, width, height);
    let inset_l = x + frame.len(16.0);
    let inset_r = x + width - frame.len(16.0);
    let bars_w = width - frame.len(32.0);
    draw_text(
        board,
        &font,
        Vector2::new(inset_l, y + frame.len(26.0)),
        &chrome.workout_title,
        frame.px(16.0),
        SNOW,
    );
    let range = match chrome.workout_range {
        1 => ui_style::GOOD,
        2 => ui_style::BAD,
        _ => ui_style::WARN,
    };
    draw_text(
        board,
        &font,
        Vector2::new(inset_l, y + frame.len(50.0)),
        &chrome.workout_target,
        frame.px(22.0),
        range,
    );
    draw_text(
        board,
        &font,
        Vector2::new(inset_l + frame.len(126.0), y + frame.len(50.0)),
        &chrome.workout_clock,
        frame.px(18.0),
        SNOW,
    );
    if chrome.workout_erg {
        draw_text(
            board,
            &font,
            Vector2::new(inset_l + frame.len(216.0), y + frame.len(50.0)),
            "ERG",
            frame.px(16.0),
            ui_style::SUN,
        );
    }
    if !chrome.workout_bias.is_empty() {
        draw_text_right(
            board,
            &font,
            inset_r,
            y + frame.len(26.0),
            &chrome.workout_bias,
            frame.px(16.0),
            ui_style::SUN,
        );
    }
    if !chrome.workout_next.is_empty() {
        draw_text(
            board,
            &font,
            Vector2::new(inset_l, y + frame.len(72.0)),
            &chrome.workout_next,
            frame.px(16.0),
            ui_style::MIST,
        );
    }
    paint_workout_bars(
        board,
        frame,
        inset_l,
        y + frame.len(88.0),
        bars_w,
        &chrome.workout_bars,
        chrome.workout_cursor,
    );
}

fn paint_workout_bars(
    board: &mut ConsoleBoard,
    frame: DesignFrame,
    x: f32,
    y: f32,
    width: f32,
    bars: &[f32],
    cursor: f32,
) {
    if bars.is_empty() || width <= 1.0 {
        return;
    }
    let slot = width / bars.len() as f32;
    let h = frame.len(16.0);
    for (index, ftp) in bars.iter().enumerate() {
        let color = if *ftp < 0.0 {
            ui_style::MIST
        } else if *ftp < 0.6 {
            Color::from_rgb(0.45, 0.7, 0.95)
        } else if *ftp < 0.76 {
            ui_style::GOOD
        } else if *ftp < 0.91 {
            ui_style::WARN
        } else if *ftp < 1.06 {
            ui_style::SUN
        } else {
            ui_style::BAD
        };
        let bar_h = (h * ftp.clamp(0.15, 1.4) / 1.4).max(frame.len(3.0));
        board.base_mut().draw_rect(
            Rect2::new(
                Vector2::new(x + slot * index as f32, y + h - bar_h),
                Vector2::new((slot - frame.len(2.0)).max(1.0), bar_h),
            ),
            color,
        );
    }
    let mark = x + width * cursor.clamp(0.0, 1.0);
    board.base_mut().draw_line(
        Vector2::new(mark, y - frame.len(2.0)),
        Vector2::new(mark, y + h + frame.len(2.0)),
        SNOW,
    );
}

fn paint_cue(board: &mut ConsoleBoard, frame: DesignFrame, text: &str) {
    let font = ui_style::font_text(Weight::SemiBold);
    let word = measure(&font, text, frame.px(20.0));
    let width = word + frame.len(36.0);
    let x = (board.base().get_size().x - width) * 0.5;
    let y = frame.y(220.0);
    paint_pill(board, frame, x, y, width, frame.len(44.0));
    draw_text(
        board,
        &font,
        Vector2::new(x + frame.len(18.0), y + frame.len(28.0)),
        text,
        frame.px(20.0),
        SNOW,
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finish_card_stacks_cleanly_below_active_segment() {
        assert_eq!(finish_card_top_y(false), TOP_ROW_Y);
        let stacked_y = finish_card_top_y(true);
        let segment_bottom = TOP_ROW_Y + SEGMENT_H;
        assert!(
            stacked_y >= segment_bottom + 8.0,
            "finish card top {stacked_y} must clear segment bottom {segment_bottom}"
        );
        assert_eq!(stacked_y, segment_bottom + FINISH_CARD_GAP);
        // Must also stay clear of the workout cue banner at y = 220.
        assert!(stacked_y + 88.0 < 220.0);
    }
}
