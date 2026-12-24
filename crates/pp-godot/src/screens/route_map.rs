//! GPU-drawn top-down route preview for the course pane.

use godot::classes::control::MouseFilter;
use godot::classes::{Control, IControl};
use godot::obj::Base;
use godot::prelude::*;

use crate::ui_style;

pub(super) const COURSE_MAP_H: f32 = 192.0;

/// GPU-drawn top-down route preview for the course pane.
#[derive(GodotClass)]
#[class(base = Control)]
pub(crate) struct RouteMap {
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
            .set_custom_minimum_size(Vector2::new(480.0, COURSE_MAP_H));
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
    pub(crate) fn set_route(&mut self, points: &[(f32, f32)], theme: &str, reversed: bool) {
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

fn route_accent(theme: &str) -> Color {
    match theme {
        "farmland" => Color::from_rgb(0.95, 0.78, 0.32),
        "desert" => Color::from_rgb(0.96, 0.56, 0.34),
        _ => Color::from_rgb(0.48, 0.82, 0.98),
    }
}
