//! Start and finish arches for climbs and sprints. The world crate is not touched.

use godot::classes::label_3d::DrawFlags;
use godot::classes::{Label3D, Mesh, MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_session::{SegmentInfo, SegmentKind};
use pp_world::{ClimbCue, ClimbCueKind, Field, GroundPlan, plan_climb_cues};

use crate::assets::Catalog;
use crate::road::flat_right;
use crate::world::terrain::crossing_travel_spans;

/// Clearance around bridge crossings where climb cue markers are omitted.
const CROSSING_EXCLUSION_M: f64 = 15.0;

/// Banner arches and climb micro-goal signs for one course.
pub struct Banners {
    root: Gd<Node3D>,
    key: String,
    start_mesh: Option<Gd<Mesh>>,
    finish_mesh: Option<Gd<Mesh>>,
    milestone_mesh: Option<Gd<Mesh>>,
    milestone_lift: f32,
    fans: crate::world::crowds::FanMeshSet,
}

impl Banners {
    /// Parent the arches under `parent` and fetch arch/marker glTF meshes from `catalog`.
    pub fn new(parent: &mut Gd<Node3D>, catalog: &Catalog) -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("Banners");
        parent.add_child(&root);
        let milestone = catalog.prop("pp_milestone");
        let milestone_lift = milestone.as_ref().map_or(0.0, |p| p.lift);
        let milestone_mesh = milestone.map(|p| p.mesh);
        Self {
            root,
            key: String::new(),
            start_mesh: catalog.prop("pp_segment_arch").map(|p| p.mesh),
            finish_mesh: catalog.prop("pp_finish_arch").map(|p| p.mesh),
            milestone_mesh,
            milestone_lift,
            fans: crate::world::crowds::FanMeshSet::from_catalog(catalog),
        }
    }

    /// Rebuild when the segment list changes. Laps have no arch.
    pub fn sync(
        &mut self,
        segments: &[SegmentInfo],
        course: &pp_course::Course,
        terrain: Option<(&Field, &GroundPlan)>,
    ) {
        let terrain_ready = u8::from(terrain.is_some());
        let key = format!(
            "{}:{}:{}:{}",
            course.theme(),
            course.is_reversed(),
            terrain_ready,
            segments
                .iter()
                .map(|segment| {
                    format!(
                        "{}:{:?}:{}:{:.1}:{:.1}",
                        segment.id,
                        segment.kind,
                        segment.category.as_deref().unwrap_or(""),
                        segment.start_m,
                        segment.end_m
                    )
                })
                .collect::<Vec<_>>()
                .join("|")
        );
        if key == self.key {
            return;
        }
        self.key = key;
        let children = self.root.get_children();
        for child in children.iter_shared() {
            self.root.remove_child(&child);
            child.free();
        }
        let mut climb_spans = Vec::new();
        for segment in segments {
            if matches!(segment.kind, SegmentKind::Lap) {
                continue;
            }
            if matches!(segment.kind, SegmentKind::Climb) {
                climb_spans.push((segment.start_m, segment.end_m));
            }
            let lap_m = course.length_m();
            let len_m = segment_span_len(segment.start_m, segment.end_m, lap_m);
            let title = match segment
                .category
                .as_deref()
                .map(str::trim)
                .filter(|s| !s.is_empty())
            {
                Some(category) => {
                    format!(
                        "{} · {}",
                        segment.name.to_uppercase(),
                        category.to_uppercase()
                    )
                }
                None => segment.name.to_uppercase(),
            };
            let banner = format!("{title}\n{}", format_banner_length_m(len_m));
            self.arch(course, segment.start_m, Some(&banner), false, terrain);
            self.arch(course, segment.end_m, None, true, terrain);
        }

        let crossings = crossing_travel_spans(course);
        let cues = plan_climb_cues(course, &climb_spans);
        for (idx, cue) in cues.iter().enumerate() {
            if !matches!(
                cue.kind,
                ClimbCueKind::Hairpin { .. } | ClimbCueKind::SummitCountdown { .. }
            ) {
                continue;
            }
            if near_crossing(cue.distance_m, &crossings, course) {
                continue;
            }
            self.climb_cue_sign(course, cue, idx);
        }
    }

    fn arch(
        &mut self,
        course: &pp_course::Course,
        distance_m: f64,
        name: Option<&str>,
        chequer: bool,
        terrain: Option<(&Field, &GroundPlan)>,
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

        if chequer && let Some((field, ground_plan)) = terrain {
            let (theme, _) = crate::theme::load_named(course.theme());
            let climate = pp_world::CrowdClimate::for_theme(&theme, position[1]);
            let seed = distance_m.to_bits().wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ 0x4152_4348;
            crate::world::crowds::spawn_finish_arch_crowd(
                &mut node,
                field,
                ground_plan,
                course.is_trail(),
                origin,
                right,
                forward,
                &self.fans,
                climate,
                seed,
            );
        }

        self.root.add_child(&node);
    }

    fn climb_cue_sign(&mut self, course: &pp_course::Course, cue: &ClimbCue, index: usize) {
        let position = course.position_at(cue.distance_m);
        let tangent = course.tangent_at(cue.distance_m);
        let flat_forward = Vector3::new(tangent[0], 0.0, tangent[2]);
        let forward = if flat_forward.length_squared() > 1.0e-8 {
            flat_forward.normalized()
        } else {
            Vector3::FORWARD
        };
        let right = flat_right(forward);
        let up = Vector3::UP;

        // Place outside the 3.6 m paved ribbon (or narrower trail corridor) on the
        // cue's outside shoulder.
        let lateral = if course.is_trail() { 4.2 } else { 4.5 };
        let side = if cue.outside_right { 1.0_f32 } else { -1.0_f32 };
        let origin = Vector3::new(
            position[0] + right.x * side * lateral,
            position[1],
            position[2] + right.z * side * lateral,
        );

        let mut node = Node3D::new_alloc();
        node.set_name(&format!("ClimbCue_{index}"));
        node.set_transform(Transform3D::new(
            Basis::from_cols(right, up, -forward),
            origin,
        ));

        if let Some(mesh) = self.milestone_mesh.as_ref() {
            let mut instance = MeshInstance3D::new_alloc();
            instance.set_name("Milestone");
            instance.set_mesh(mesh);
            instance.set_position(Vector3::new(0.0, self.milestone_lift, 0.0));
            node.add_child(&instance);
        }

        let tint = match cue.kind {
            ClimbCueKind::Hairpin { .. } => crate::ui_style::SUN,
            _ => crate::ui_style::SNOW,
        };
        add_cue_label(&mut node, &cue.label, tint);
        self.root.add_child(&node);
    }
}

fn add_cue_label(parent: &mut Gd<Node3D>, text: &str, tint: Color) {
    let mut label = Label3D::new_alloc();
    label.set_name("CueLabel");
    label.set_text(text);
    let font = crate::ui_style::font_text(crate::ui_style::Weight::Bold);
    label.set_font(&font);
    label.set_font_size(28);
    label.set_pixel_size(0.011);
    label.set_line_spacing(-2.0);
    label.set_width(380.0);
    label.set_autowrap_mode(godot::classes::text_server::AutowrapMode::OFF);
    label.set_horizontal_alignment(godot::global::HorizontalAlignment::CENTER);
    label.set_vertical_alignment(godot::global::VerticalAlignment::CENTER);
    label.set_draw_flag(DrawFlags::DOUBLE_SIDED, false);
    label.set_draw_flag(DrawFlags::SHADED, false);
    // Above the 1.18 m milestone cap, facing +Z (= -forward, back toward the approaching rider).
    label.set_position(Vector3::new(0.0, 1.72, 0.16));
    label.set_modulate(tint);
    label.set_outline_modulate(crate::ui_style::INK);
    label.set_outline_size(8);
    parent.add_child(&label);
}

fn near_crossing(distance_m: f64, spans: &[(f64, f64)], course: &pp_course::Course) -> bool {
    let lap = course.length_m();
    let closed = course.is_closed();
    spans.iter().any(|&(start, end)| {
        let lo = start - CROSSING_EXCLUSION_M;
        let hi = end + CROSSING_EXCLUSION_M;
        if distance_m >= lo && distance_m <= hi {
            return true;
        }
        if closed && lap > 0.0 {
            if lo < 0.0 && distance_m >= lap + lo {
                return true;
            }
            if hi > lap && distance_m <= hi - lap {
                return true;
            }
        }
        false
    })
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
        format!("{:.0} M", (len_m / 10.0).round() * 10.0)
    } else {
        format!("{:.1} KM", len_m / 1000.0)
    }
}
