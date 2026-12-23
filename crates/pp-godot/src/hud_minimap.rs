//! Corner ride minimap paint. Layout numbers from `docs/ui.md` **Minimap (draft)**.

use std::f32::consts::TAU;

use godot::builtin::Side;
use godot::builtin::{Rect2, Vector2};
use godot::classes::control::{LayoutPreset, MouseFilter};
use godot::classes::{Control, Font, IControl, InputEvent, InputEventMouseButton, StyleBoxFlat};
use godot::global::MouseButton;
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_session::SegmentKind;
use pp_view::elevation::Pt;
use pp_view::minimap::{MapMark, MapRiderDot, MapSegmentTick, MapSplit};

use crate::ui_style::{
    self, DesignFrame, GOOD, INK, MIST, RIDDEN, SNOW, SUN, Surface, Weight, surface,
};

/// Design-frame well for [`pp_view::minimap::MiniMap::build`].
/// Inset 4 px from the panel so the black border stays visible.
pub const MAP_WELL: pp_view::minimap::MapRect = pp_view::minimap::MapRect {
    left: 1108.0,
    top: 84.0,
    width: 136.0,
    height: 136.0,
};

const PANEL_X: f32 = 1104.0;
pub(crate) const PANEL_Y: f32 = 80.0;
pub(crate) const PANEL_SIZE: f32 = 144.0;
const ORIENT_LETTER_PX: f32 = 18.0;
const ORIENT_BUTTON_R: f32 = 13.0;
const ORIENT_BUTTON_NUDGE: f32 = 5.0;

/// Per-frame geometry synced from [`pp_view::minimap::MiniMap`].
#[derive(Clone, PartialEq)]
pub struct HudMinimapDraw {
    /// False when Settings → Minimap is off.
    pub visible: bool,
    /// True: directional (heading-up). False: north-up. Session-only; not in settings.
    pub heading_up: bool,
    /// Fitted centreline in design pixels.
    pub line: Vec<Pt>,
    /// Ridden and ahead polylines at the rider distance.
    pub split: MapSplit,
    pub rider: Option<MapMark>,
    pub start: Option<MapMark>,
    pub finish: Option<MapMark>,
    pub segment_ticks: Vec<MapSegmentTick>,
    pub rider_dots: Vec<MapRiderDot>,
}

impl Default for HudMinimapDraw {
    fn default() -> Self {
        Self {
            visible: false,
            heading_up: true,
            line: Vec::new(),
            split: MapSplit::default(),
            rider: None,
            start: None,
            finish: None,
            segment_ticks: Vec::new(),
            rider_dots: Vec::new(),
        }
    }
}

/// Full-viewport minimap layer. Sits above [`crate::hud::ConsoleBoard`]; only the
/// orient button steals mouse hits.
#[derive(GodotClass)]
#[class(base = Control)]
pub(crate) struct MinimapBoard {
    base: Base<Control>,
    draw: HudMinimapDraw,
    panel: Gd<StyleBoxFlat>,
    well_style: Gd<StyleBoxFlat>,
    orient_hit: Rect2,
}

#[godot_api]
impl IControl for MinimapBoard {
    fn init(base: Base<Control>) -> Self {
        Self {
            base,
            draw: HudMinimapDraw::default(),
            panel: surface(Surface::Console),
            well_style: surface(Surface::Well),
            orient_hit: Rect2::default(),
        }
    }

    fn ready(&mut self) {
        self.base_mut().queue_redraw();
    }

    fn has_point(&self, point: Vector2) -> bool {
        self.orient_hit.size.x > 0.0 && self.orient_hit.contains_point(point)
    }

    fn gui_input(&mut self, event: Gd<InputEvent>) {
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        let pos = button.get_position();
        if self.orient_hit.contains_point(pos) {
            self.base_mut().accept_event();
            self.signals().minimap_orient_toggle().emit();
        }
    }

    fn draw(&mut self) {
        let size = self.base().get_size();
        if size.x < 16.0 || size.y < 16.0 {
            return;
        }
        let frame = ui_style::design_frame(size);
        let draw = std::mem::take(&mut self.draw);
        self.orient_hit = paint_minimap(self, frame, &draw);
        self.draw = draw;
    }
}

#[godot_api]
impl MinimapBoard {
    #[signal]
    fn minimap_orient_toggle();
}

impl MinimapBoard {
    pub(crate) fn set_draw(&mut self, draw: HudMinimapDraw) {
        self.draw = draw;
    }
}

pub(crate) fn fill_minimap_control(control: &mut Gd<MinimapBoard>) {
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
}

/// Paint the corner map after HUD chrome so it stays above scenery.
fn paint_minimap(board: &mut MinimapBoard, frame: DesignFrame, draw: &HudMinimapDraw) -> Rect2 {
    if !draw.visible || draw.line.len() < 2 {
        return Rect2::default();
    }

    let canvas = board.base().get_canvas_item();
    let panel = Rect2::new(
        Vector2::new(frame.x(PANEL_X), frame.y(PANEL_Y)),
        Vector2::splat(frame.len(PANEL_SIZE)),
    );
    board.panel.set_corner_radius_all(frame.px(12.0));
    board.panel.draw(canvas, panel);

    let well = Rect2::new(
        Vector2::new(frame.x(MAP_WELL.left), frame.y(MAP_WELL.top)),
        Vector2::new(frame.len(MAP_WELL.width), frame.len(MAP_WELL.height)),
    );
    board.well_style.set_corner_radius_all(frame.px(10.0));
    board.well_style.draw(canvas, well);

    let casing_w = frame.len(5.0).max(1.0);
    draw_route_polyline(board, frame, &draw.line, INK, casing_w);

    let ridden_w = frame.len(2.5).max(1.0);
    draw_route_polyline(board, frame, &draw.split.ridden, RIDDEN, ridden_w);
    for run in &draw.split.ahead_grade_runs {
        if run.points.len() < 2 {
            continue;
        }
        let color = ui_style::RAMP[usize::from(run.ramp.min(6))];
        draw_route_polyline(board, frame, &run.points, color, ridden_w);
    }

    let tick_r = frame.len(2.0).max(0.5);
    for tick in &draw.segment_ticks {
        let color = segment_tick_color(tick.kind);
        let center = map_pt(frame, tick.at);
        board.base_mut().draw_circle(center, tick_r, color);
    }

    if let Some(start) = draw.start {
        paint_start(board, frame, start);
    }
    if let Some(finish) = draw.finish {
        paint_finish_square(board, frame, finish);
    }

    let dot_r = frame.len(3.5).max(0.5);
    for dot in &draw.rider_dots {
        board
            .base_mut()
            .draw_circle(map_pt(frame, dot.at), dot_r, MIST);
    }

    if let Some(rider) = draw.rider {
        paint_rider(board, frame, rider);
    }

    let orient_label = if draw.heading_up { "D" } else { "N" };
    let font = ui_style::font_text(Weight::SemiBold);
    let orient_size = frame.px(ORIENT_LETTER_PX);
    let orient_box = font
        .get_string_size_ex(orient_label)
        .font_size(orient_size)
        .done();
    let radius = frame.len(ORIENT_BUTTON_R);
    let center = Vector2::new(
        frame.x(PANEL_X + PANEL_SIZE - ORIENT_BUTTON_NUDGE),
        frame.y(PANEL_Y + ORIENT_BUTTON_NUDGE),
    );
    board.base_mut().draw_circle(center, radius, INK);
    board
        .base_mut()
        .draw_arc_ex(center, radius, 0.0, TAU, 28, SNOW)
        .width(frame.len(1.5).max(1.0))
        .antialiased(true)
        .done();
    draw_string(
        board,
        &font,
        Vector2::new(
            center.x - orient_box.x * 0.5,
            center.y + orient_box.y * 0.35 - frame.len(1.0),
        ),
        orient_label,
        orient_size,
        SNOW,
    );
    Rect2::new(
        Vector2::new(center.x - radius, center.y - radius),
        Vector2::splat(radius * 2.0),
    )
}

/// True when the north-up rider mark or travel heading changed enough to refresh paint.
///
/// Compare only to [`pp_view::minimap::MiniMap::project`] marks, not heading-up geometry.
pub(crate) fn rider_map_needs_refresh(
    prev: Option<MapMark>,
    path: &dyn pp_session::PathSample,
    minimap: &pp_view::minimap::MiniMap,
    lap_distance_m: f64,
) -> bool {
    let Some(cur) = minimap.project(path, lap_distance_m) else {
        return prev.is_some();
    };
    let Some(prev) = prev else {
        return true;
    };
    if (prev.at.x - cur.at.x).abs() >= 1.0 || (prev.at.y - cur.at.y).abs() >= 1.0 {
        return true;
    }
    let dot = prev.heading_x * cur.heading_x + prev.heading_y * cur.heading_y;
    const COS_ONE_DEG: f32 = 0.999_847_7;
    dot < COS_ONE_DEG
}

fn segment_tick_color(kind: SegmentKind) -> Color {
    match kind {
        SegmentKind::Climb => ui_style::RAMP[5],
        SegmentKind::Sprint => SUN,
        SegmentKind::Lap => MIST,
    }
}

fn paint_start(board: &mut MinimapBoard, frame: DesignFrame, mark: MapMark) {
    let center = map_pt(frame, mark.at);
    let r = frame.len(3.5).max(0.5);
    board.base_mut().draw_circle(center, r, GOOD);
    board
        .base_mut()
        .draw_arc_ex(center, r, 0.0, TAU, 24, SNOW)
        .width(frame.len(1.5).max(1.0))
        .antialiased(true)
        .done();
}

fn paint_finish_square(board: &mut MinimapBoard, frame: DesignFrame, mark: MapMark) {
    let center = map_pt(frame, mark.at);
    let half = frame.len(3.0).max(0.5);
    board.base_mut().draw_rect(
        Rect2::new(
            Vector2::new(center.x - half, center.y - half),
            Vector2::splat(half * 2.0),
        ),
        SNOW,
    );
}

fn paint_rider(board: &mut MinimapBoard, frame: DesignFrame, mark: MapMark) {
    let center = map_pt(frame, mark.at);
    let hx = mark.heading_x;
    let hy = mark.heading_y;
    let hlen = (hx * hx + hy * hy).sqrt();
    let (dx, dy) = if hlen > 1e-6 {
        (hx / hlen, hy / hlen)
    } else {
        (0.0, -1.0)
    };
    paint_heading_triangle(board, frame, center, dx, dy);
}

/// Snow heading triangle with ink outline; distances are design pixels from `center`.
fn paint_heading_triangle(
    board: &mut MinimapBoard,
    frame: DesignFrame,
    center: Vector2,
    dx: f32,
    dy: f32,
) {
    const TIP: f32 = 8.0;
    const BASE: f32 = 5.0;
    const HALF_WIDTH: f32 = 5.0;
    const OUTLINE: f32 = 1.5;

    let along = |dist: f32| {
        let d = frame.len(dist);
        Vector2::new(center.x + dx * d, center.y + dy * d)
    };
    let perp = |dist: f32| Vector2::new(-dy * dist, dx * dist);

    let tip = along(TIP);
    let base_c = along(-BASE);
    let half_w = frame.len(HALF_WIDTH);
    let p = perp(half_w);
    let snow = triangle(tip, base_c + p, base_c - p);
    let outline_px = frame.len(OUTLINE).max(1.0);
    let ink = expand_triangle(&snow, center, outline_px);

    board.base_mut().draw_colored_polygon(&ink, INK);
    board.base_mut().draw_colored_polygon(&snow, SNOW);
}

fn triangle(a: Vector2, b: Vector2, c: Vector2) -> PackedVector2Array {
    let mut poly = PackedVector2Array::new();
    poly.push(a);
    poly.push(b);
    poly.push(c);
    poly
}

fn expand_triangle(poly: &PackedVector2Array, center: Vector2, amount: f32) -> PackedVector2Array {
    let mut out = PackedVector2Array::new();
    for i in 0..poly.len() {
        let p = poly[i];
        let dx = p.x - center.x;
        let dy = p.y - center.y;
        let len = (dx * dx + dy * dy).sqrt();
        if len < 1e-6 {
            out.push(p);
        } else {
            out.push(Vector2::new(
                p.x + dx / len * amount,
                p.y + dy / len * amount,
            ));
        }
    }
    out
}

fn map_pt(frame: DesignFrame, pt: Pt) -> Vector2 {
    Vector2::new(frame.x(pt.x), frame.y(pt.y))
}

fn draw_route_polyline(
    board: &mut MinimapBoard,
    frame: DesignFrame,
    points: &[Pt],
    color: Color,
    width: f32,
) {
    let clip = well_screen_rect(frame);
    let polyline = clipped_design_polyline(frame, points, clip);
    if polyline.len() < 2 {
        return;
    }
    board
        .base_mut()
        .draw_polyline_ex(&polyline, color)
        .width(width)
        .antialiased(true)
        .done();
}

fn well_screen_rect(frame: DesignFrame) -> Rect2 {
    Rect2::new(
        Vector2::new(frame.x(MAP_WELL.left), frame.y(MAP_WELL.top)),
        Vector2::new(frame.len(MAP_WELL.width), frame.len(MAP_WELL.height)),
    )
}

fn clipped_design_polyline(frame: DesignFrame, points: &[Pt], clip: Rect2) -> PackedVector2Array {
    let mut out = PackedVector2Array::new();
    let mut prev: Option<Vector2> = None;
    for point in points {
        let cur = map_pt(frame, *point);
        if let Some(p0) = prev
            && let Some((a, b)) = clip_segment(p0, cur, clip)
        {
            push_unique(&mut out, a);
            push_unique(&mut out, b);
        }
        prev = Some(cur);
    }
    out
}

fn clip_segment(a: Vector2, b: Vector2, rect: Rect2) -> Option<(Vector2, Vector2)> {
    let x0 = a.x;
    let y0 = a.y;
    let x1 = b.x;
    let y1 = b.y;
    let dx = x1 - x0;
    let dy = y1 - y0;
    let left = rect.position.x;
    let right = rect.position.x + rect.size.x;
    let top = rect.position.y;
    let bottom = rect.position.y + rect.size.y;

    let mut t0 = 0.0f32;
    let mut t1 = 1.0f32;

    for edge in [
        (-dx, x0 - left),
        (dx, right - x0),
        (-dy, y0 - top),
        (dy, bottom - y0),
    ] {
        let (p, q) = edge;
        if p.abs() < 1e-9 {
            if q < 0.0 {
                return None;
            }
        } else {
            let t = q / p;
            if p < 0.0 {
                if t > t1 {
                    return None;
                }
                if t > t0 {
                    t0 = t;
                }
            } else if t < t0 {
                return None;
            } else if t < t1 {
                t1 = t;
            }
        }
    }

    Some((
        Vector2::new(x0 + dx * t0, y0 + dy * t0),
        Vector2::new(x0 + dx * t1, y0 + dy * t1),
    ))
}

fn push_unique(poly: &mut PackedVector2Array, point: Vector2) {
    if let Some(prev) = poly.get(poly.len().saturating_sub(1))
        && prev.distance_to(point) < 0.35
    {
        return;
    }
    poly.push(point);
}

fn draw_string(
    board: &mut MinimapBoard,
    font: &Gd<Font>,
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
