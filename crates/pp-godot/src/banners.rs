//! Start and finish arches for climbs and sprints. The world crate is not touched.

use godot::classes::label_3d::DrawFlags;
use godot::classes::{Label3D, Mesh, MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_session::{SegmentInfo, SegmentKind};

use crate::assets::Catalog;
use crate::road::flat_right;

/// Banner arches for one course.
pub struct Banners {
    root: Gd<Node3D>,
    key: String,
    start_mesh: Option<Gd<Mesh>>,
    finish_mesh: Option<Gd<Mesh>>,
    fans: crate::world::crowds::FanMeshSet,
}

impl Banners {
    /// Parent the arches under `parent` and fetch arch glTF meshes from `catalog`.
    pub fn new(parent: &mut Gd<Node3D>, catalog: &Catalog) -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("Banners");
        parent.add_child(&root);
        Self {
            root,
            key: String::new(),
            start_mesh: catalog.prop("pp_segment_arch").map(|p| p.mesh),
            finish_mesh: catalog.prop("pp_finish_arch").map(|p| p.mesh),
            fans: crate::world::crowds::FanMeshSet::from_catalog(catalog),
        }
    }

    /// Rebuild when the segment list changes. Laps have no arch.
    pub fn sync(&mut self, segments: &[SegmentInfo], course: &pp_course::Course) {
        let key = segments
            .iter()
            .map(|segment| {
                format!(
                    "{}:{:?}:{:.1}:{:.1}",
                    segment.id, segment.kind, segment.start_m, segment.end_m
                )
            })
            .collect::<Vec<_>>()
            .join("|");
        if key == self.key {
            return;
        }
        self.key = key;
        let children = self.root.get_children();
        for child in children.iter_shared() {
            self.root.remove_child(&child);
            child.free();
        }
        for segment in segments {
            if matches!(segment.kind, SegmentKind::Lap) {
                continue;
            }
            let lap_m = course.length_m();
            let len_m = segment_span_len(segment.start_m, segment.end_m, lap_m);
            let banner = format!(
                "{}\n{}",
                segment.name.to_uppercase(),
                format_banner_length_m(len_m)
            );
            self.arch(course, segment.start_m, Some(&banner), false);
            self.arch(course, segment.end_m, None, true);
        }
    }

    fn arch(
        &mut self,
        course: &pp_course::Course,
        distance_m: f64,
        name: Option<&str>,
        chequer: bool,
    ) {
        let position = course.position_at(distance_m);
        let tangent = course.tangent_at(distance_m);
        let flat_forward = Vector3::new(tangent[0], 0.0, tangent[2]);
        let forward = if flat_forward.length_squared() > 1.0e-8 {
            flat_forward.normalized()
        } else {
            Vector3::FORWARD
        };
        let right = flat_right(forward);
        let up = Vector3::UP;

        let mut node = Node3D::new_alloc();
        node.set_name(if chequer { "Finish" } else { "Start" });
        let origin = Vector3::new(position[0], position[1], position[2]);
        node.set_transform(Transform3D::new(
            Basis::from_cols(right, up, -forward),
            origin,
        ));

        let mesh = if chequer {
            self.finish_mesh.as_ref()
        } else {
            self.start_mesh.as_ref()
        };
        if let Some(mesh) = mesh {
            let mut instance = MeshInstance3D::new_alloc();
            instance.set_name("Gantry");
            instance.set_mesh(mesh);
            node.add_child(&instance);
        }

        if !chequer && let Some(text) = name {
            // Centred cleanly inside the Blender signboard fascia (y = 4.10..5.15 m).
            let label_y = 4.62;
            add_sign_label(&mut node, "NameFront", text, label_y, 0.20, 0.0);
            add_sign_label(
                &mut node,
                "NameBack",
                text,
                label_y,
                -0.20,
                std::f32::consts::PI,
            );
        }

        if chequer {
            let seed = distance_m.to_bits().wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ 0x4152_4348;
            crate::world::crowds::spawn_finish_arch_crowd(&mut node, &self.fans, seed);
        }

        self.root.add_child(&node);
    }
}

fn add_sign_label(parent: &mut Gd<Node3D>, node_name: &str, text: &str, y: f32, z: f32, yaw: f32) {
    let mut label = Label3D::new_alloc();
    label.set_name(node_name);
    label.set_text(text);
    let font = crate::ui_style::font_text(crate::ui_style::Weight::Bold);
    label.set_font(&font);
    label.set_font_size(34);
    label.set_pixel_size(0.012);
    label.set_line_spacing(-2.0);
    label.set_width(460.0);
    label.set_autowrap_mode(godot::classes::text_server::AutowrapMode::OFF);
    label.set_horizontal_alignment(godot::global::HorizontalAlignment::CENTER);
    label.set_vertical_alignment(godot::global::VerticalAlignment::CENTER);
    label.set_draw_flag(DrawFlags::DOUBLE_SIDED, false);
    label.set_draw_flag(DrawFlags::SHADED, false);
    label.set_position(Vector3::new(0.0, y, z));
    if yaw != 0.0 {
        label.set_rotation(Vector3::new(0.0, yaw, 0.0));
    }
    label.set_modulate(crate::ui_style::SNOW);
    label.set_outline_modulate(crate::ui_style::INK);
    label.set_outline_size(6);
    parent.add_child(&label);
}

fn segment_span_len(start_m: f64, end_m: f64, lap_m: f64) -> f64 {
    if !start_m.is_finite() || !end_m.is_finite() || !lap_m.is_finite() || lap_m <= 0.0 {
        return 0.0;
    }
    if end_m >= start_m {
        end_m - start_m
    } else {
        (end_m + lap_m - start_m).max(0.0)
    }
}

fn format_banner_length_m(len_m: f64) -> String {
    if len_m < 1000.0 {
        format!("{:.0} m", (len_m / 10.0).round() * 10.0)
    } else {
        format!("{:.1} km", len_m / 1000.0)
    }
}
