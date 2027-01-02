//! Computer riders on the road. Each one is a real rider mesh in that bot's kit.

use std::rc::Rc;

use godot::classes::{Label3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_session::BotState;
use pp_view::camera::road_corner_lean_rad;
use pp_view::extras::{rider_gap_m, rider_pose_step, rider_visible};

use crate::assets::Catalog;
use crate::rider::Rider;
use crate::road::flat_right;

const HUMAN_BOT: u32 = 0x8000_0000;

/// Remote human draw hints passed into [`BotField::sync`].
#[derive(Clone, Debug, PartialEq)]
pub struct BotHumanMeta {
    /// Bot id (`REMOTE_HUMAN_ID | rider_id`).
    pub bot_id: u32,
    /// Trainer power, not keyboard.
    pub real_trainer: bool,
    /// The network sample is stale.
    pub stale: bool,
    /// Tag and mesh opacity from [`pp_view::together::human_draw_alpha`].
    pub draw_alpha: f32,
}

/// Bots on the road plus human tag metadata.
pub struct BotSyncInput<'a> {
    /// Bot states from the session.
    pub bots: &'a [BotState],
    /// One row per remote human being drawn.
    pub humans: &'a [BotHumanMeta],
}

/// Player pose and timing sampled once per [`BotField::sync`].
struct BotPlayerFrame {
    player_position: [f32; 3],
    rider_distance_m: f64,
    dt: f64,
}

struct Live {
    id: u32,
    node: Gd<Rider>,
    tag: Gd<Label3D>,
    preset: String,
    kit: String,
    bike: String,
    mesh_alpha: f32,
    tag_text: String,
    tag_alpha: f32,
    tag_visible: bool,
    node_visible: bool,
    casts_shadow: bool,
    pose_accum_s: f64,
}

/// The bots currently on the course.
pub struct BotField {
    root: Gd<Node3D>,
    catalog: Rc<Catalog>,
    live: Vec<Live>,
}

impl BotField {
    /// Parent the field under `parent`.
    pub fn new(parent: &mut Gd<Node3D>, catalog: Rc<Catalog>) -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("Bots");
        parent.add_child(&root);
        Self {
            root,
            catalog,
            live: Vec::new(),
        }
    }

    /// Move the bots that are still in the session's list.
    pub fn sync(
        &mut self,
        input: &BotSyncInput<'_>,
        course: &pp_course::Course,
        lane: pp_view::lane::LaneSpec,
        rider_distance_m: f64,
        dt: f64,
    ) {
        let frame = BotPlayerFrame {
            player_position: course.position_at(rider_distance_m),
            rider_distance_m,
            dt,
        };
        let mut keep = Vec::new();
        for bot in input.bots {
            if let Some(pos) = self.live.iter().position(|live| live.id == bot.id) {
                let mut live = self.live.swap_remove(pos);
                if live.preset != bot.preset {
                    live.node.bind_mut().set_preset(&bot.preset);
                    live.preset.clone_from(&bot.preset);
                }
                if live.kit != bot.kit {
                    live.node.bind_mut().set_kit(&bot.kit);
                    live.kit.clone_from(&bot.kit);
                }
                if live.bike != bot.bike {
                    live.node.bind_mut().set_bike(&bot.bike);
                    live.bike.clone_from(&bot.bike);
                }
                place(&mut live, bot, input.humans, course, lane, &frame);
                keep.push(live);
            } else {
                keep.push(self.spawn(bot, input.humans, course, lane, &frame));
            }
        }
        for mut old in std::mem::take(&mut self.live) {
            old.node.queue_free();
        }
        self.live = keep;
    }

    fn spawn(
        &mut self,
        bot: &BotState,
        humans: &[BotHumanMeta],
        course: &pp_course::Course,
        lane: pp_view::lane::LaneSpec,
        frame: &BotPlayerFrame,
    ) -> Live {
        let mut node = Rider::new_alloc();
        node.set_name(&format!("Bot{}", bot.id));
        node.set_visible(false);
        {
            let mut rider = node.bind_mut();
            rider.set_catalog(Rc::clone(&self.catalog));
            rider.set_preset(&bot.preset);
            rider.set_kit(&bot.kit);
            rider.set_bike(&bot.bike);
        }
        let mut tag = Label3D::new_alloc();
        tag.set_name("Tag");
        tag.set_font_size(36);
        tag.set_pixel_size(0.0085);
        tag.set_position(Vector3::new(0.0, 2.02, 0.0));
        tag.set_billboard_mode(godot::classes::base_material_3d::BillboardMode::ENABLED);
        tag.set_modulate(crate::ui_style::SNOW);
        tag.set_outline_modulate(crate::ui_style::INK);
        tag.set_outline_size(8);
        tag.set_visible(false);
        node.add_child(&tag);
        self.root.add_child(&node);
        let mut live = Live {
            id: bot.id,
            node,
            tag,
            preset: bot.preset.clone(),
            kit: bot.kit.clone(),
            bike: bot.bike.clone(),
            mesh_alpha: 1.0,
            tag_text: String::new(),
            tag_alpha: -1.0,
            tag_visible: false,
            node_visible: false,
            casts_shadow: true,
            pose_accum_s: 0.0,
        };
        place(&mut live, bot, humans, course, lane, frame);
        live
    }
}

fn sync_tag_appearance(live: &mut Live, visible: bool, text: Option<&str>, alpha: f32) {
    if visible != live.tag_visible {
        live.tag.set_visible(visible);
        live.tag_visible = visible;
    }
    if !visible {
        return;
    }
    if let Some(text) = text
        && live.tag_text != text
    {
        live.tag.set_text(text);
        live.tag_text = text.to_string();
    }
    if (alpha - live.tag_alpha).abs() >= 0.02 {
        live.tag
            .set_modulate(crate::ui_style::with_alpha(crate::ui_style::SNOW, alpha));
        live.tag
            .set_outline_modulate(crate::ui_style::with_alpha(crate::ui_style::INK, alpha));
        live.tag_alpha = alpha;
    }
}

fn place(
    live: &mut Live,
    bot: &BotState,
    humans: &[BotHumanMeta],
    course: &pp_course::Course,
    lane: pp_view::lane::LaneSpec,
    frame: &BotPlayerFrame,
) {
    let raw_gap = (bot.total_distance_m - frame.rider_distance_m).abs();
    let bot_position = course.position_at(bot.total_distance_m);
    let gap_m = rider_gap_m(frame.player_position, bot_position);
    if !rider_visible(gap_m, live.node_visible) {
        if live.node_visible {
            live.node.set_visible(false);
            live.node_visible = false;
        }
        if live.tag_visible {
            live.tag.set_visible(false);
            live.tag_visible = false;
        }
        return;
    }
    let became_visible = !live.node_visible;
    if !live.node_visible {
        live.node.set_visible(true);
        live.node_visible = true;
    }

    let offset = lane.offset_for_slot_fraction(bot.slot);
    let tangent = course.tangent_at(bot.total_distance_m);
    let forward = Vector3::new(tangent[0], tangent[1], tangent[2]);
    let mut origin = Vector3::new(bot_position[0], bot_position[1], bot_position[2])
        + flat_right(forward) * offset;
    let lean = if course.is_trail() {
        0.0
    } else {
        let kappa = course.signed_curvature_at(bot.total_distance_m);
        road_corner_lean_rad(kappa, bot.speed_mps, 0.0)
    };
    if course.is_trail() {
        origin.y += 0.06 + crate::road::trail_tyre_lift_m(offset);
    } else {
        let bank = crate::road::smoothed_road_bank_rad(course, bot.total_distance_m);
        origin.y += 0.06 + crate::road::road_bank_tyre_dy(offset, bank);
    }
    let grade = if bot.standing { 9.0 } else { 0.0 };
    let cadence = if bot.standing {
        bot.cadence_rpm.min(60.0)
    } else {
        bot.cadence_rpm
    };

    let pose_dt = if became_visible {
        live.pose_accum_s = 0.0;
        Some(frame.dt)
    } else {
        rider_pose_step(gap_m, &mut live.pose_accum_s, frame.dt)
    };

    {
        let mut rider = live.node.bind_mut();
        let wants_shadow = pp_world::rider_casts_shadow(gap_m as f32, live.casts_shadow);
        if wants_shadow != live.casts_shadow {
            live.casts_shadow = wants_shadow;
            rider.set_casts_shadow(wants_shadow);
        }
        if let Some(step_dt) = pose_dt {
            rider.set_ride_state(bot.power_w, 200.0, grade, bot.speed_mps);
            rider.place(
                origin,
                forward,
                bot.total_distance_m,
                Some(cadence),
                step_dt,
                lean,
            );
        } else {
            rider.move_to(origin, forward, lean);
        }
    }
    let dist_alpha = pp_view::extras::rider_tag_alpha(raw_gap);
    if bot.id & HUMAN_BOT != 0 {
        let Some(meta) = humans.iter().find(|human| human.bot_id == bot.id) else {
            let visible = dist_alpha > 0.01;
            sync_tag_appearance(live, visible, None, dist_alpha);
            return;
        };
        let tag_alpha = dist_alpha * meta.draw_alpha;
        let visible = tag_alpha > 0.01;
        if visible {
            let label =
                pp_view::together::human_name_tag(&bot.name, meta.real_trainer, meta.stale).text;
            sync_tag_appearance(live, true, Some(&label), tag_alpha);
        } else {
            sync_tag_appearance(live, false, None, tag_alpha);
        }
        if (live.mesh_alpha - meta.draw_alpha).abs() > f32::EPSILON {
            live.mesh_alpha = meta.draw_alpha;
            live.node.bind_mut().set_draw_alpha(meta.draw_alpha);
        }
    } else {
        let visible = dist_alpha > 0.01;
        if visible {
            let label = pp_view::extras::bot_tag(&bot.name, bot.pace_wkg);
            sync_tag_appearance(live, true, Some(&label), dist_alpha);
        } else {
            sync_tag_appearance(live, false, None, dist_alpha);
        }
        if live.mesh_alpha < 1.0 - f32::EPSILON {
            live.mesh_alpha = 1.0;
            live.node.bind_mut().set_draw_alpha(1.0);
        }
    }
}
