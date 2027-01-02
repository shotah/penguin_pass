use super::imports::*;
use super::{
    ChaseContextArgs, build_chase_context, chase_curvature_look_ahead, gallery_chase_up_cap,
    human_bot_metas, parse_time, parse_weather, place_ghost, pose, pose_path, power_code,
    preview_fish, ride_chrome, trail_camera_transform,
};

impl super::Game {
    pub(crate) fn present(&mut self, telemetry: &Telemetry, dt: f64, together: &TogetherStatus) {
        self.last = *telemetry;
        let status = self.status_sentence(telemetry);
        let hide_hud = self.launch.as_ref().is_some_and(|launch| launch.no_hud) || self.hud_hidden;
        let show = self.shell.shows_hud() && !hide_hud;
        let hud_node = self.hud.clone();
        if let Some(mut hud_node) = hud_node {
            hud_node.set_visible(show);
            let mut hud = hud_node.bind_mut();
            hud.present_telemetry(telemetry, &status, self.session(), dt);
            if let Some((name, detail)) = self.trainer_preview.clone() {
                hud.debug_trainer_text(&name, &detail);
            }
            // Up for the opening of the ride, and until the first lane change.
            hud.set_lane_hint(!self.lane_moved);
            hud.set_brake_hint(!self.brake_used);
            hud.set_pad_badge(self.pad_badge);
            let fish_line = if self.session().effective_arcade() && self.session().effective_fish()
            {
                pp_view::arcade::fish_counter(self.fish_count, self.fish_combo)
            } else {
                String::new()
            };
            hud.set_fish_text(&fish_line);
        }
        let distance = telemetry.lap_distance_m;
        let lane = self.lane.step(dt as f32);
        let lane_spec = self.lane.spec();
        let _slot = lane_spec.slot_fraction(lane.offset_m);
        self.session_mut()
            .set_lane_position(lane_spec.slot_fraction(lane.offset_m));
        let play = self.session().play();
        let arcade = self.session().effective_arcade();
        let fish_on = self.session().effective_fish();
        self.fish_count = play.fish_count;
        self.fish_combo = play.combo;
        let endless = self.session().endless_route().is_some();
        let lap_length_m = self.session().path().length_m().unwrap_or(0.0);
        let scene_course = Arc::clone(&self.scene_course);
        let course = &*scene_course;
        let (position, tangent) = if endless {
            pose_path(self.session().path(), distance)
        } else {
            pose(course, distance)
        };
        let ahead = if endless {
            self.session().path().tangent_at(distance + 8.0)
        } else {
            course.tangent_at(distance + 8.0)
        };
        let turn = tangent.x * ahead[2] - tangent.z * ahead[0];
        let spots = if self.fish_preview {
            preview_fish(telemetry.distance_m)
        } else if arcade && fish_on {
            play.fish_ahead
                .iter()
                .map(|fish| crate::fish::FishSpot {
                    index: fish.index,
                    distance_m: fish.total_distance_m,
                    slot: fish.slot,
                    golden: fish.golden,
                })
                .collect()
        } else {
            Vec::new()
        };
        let volume = f32::from(self.session().settings().music_volume) / 100.0;
        if !endless {
            if let Some(fish) = self.fish.as_mut() {
                fish.sync(
                    &spots,
                    course,
                    lane_spec,
                    dt as f32,
                    volume,
                    self.fish_combo,
                );
            }
            if let Some(banners) = self.banners.as_mut() {
                let terrain = self
                    .closed_world
                    .as_ref()
                    .map(|world| (world.terrain_field(), &world.prepared.ground_plan));
                if banners.sync(&play.segments, course, terrain) {
                    self.banner_crowd_seat_pending = true;
                    self.voice_hairpin_distances_m =
                        Self::hairpin_distances_for_voice(course, &play.segments);
                }
            }
            place_ghost(
                &mut self.ghost_rider,
                &mut self.ghost_distance_m,
                &play,
                course,
                lane.slot,
                lane_spec,
                dt,
            );
        }
        let mut chrome = ride_chrome(&play, self.session().effective_powerups());
        if let Some(kind) = self.debug_powerup_override {
            chrome.power_name = pp_view::arcade::powerup_name(&format!("{kind:?}")).to_owned();
            chrome.power_kind = power_code(kind);
            chrome.power_active = true;
            chrome.power_fill = 0.78;
        }
        let boost_visual = self.boost_visual.step(
            chrome.power_kind,
            chrome.power_active && self.shell.screen() == Screen::Riding,
            chrome.power_fill,
            dt,
        );
        if let Some(mut hud) = self.hud.clone() {
            const HUMAN_BOT: u32 = 0x8000_0000;
            const MAX_RIDERS: u32 = 16;
            let room_peers = self.session().room_peers();
            let peers: Vec<together::PeerSample> = play
                .bots
                .iter()
                .map(|bot| {
                    let is_computer = (bot.id & HUMAN_BOT) == 0;
                    let stale = room_peers
                        .iter()
                        .find_map(|peer| {
                            let remote_human = bot.id == HUMAN_BOT | u32::from(peer.rider_id);
                            let remote_bot = together.room_open
                                && is_computer
                                && bot.id > MAX_RIDERS
                                && bot.id == u32::from(peer.rider_id);
                            (remote_human || remote_bot).then_some(peer.stale)
                        })
                        .unwrap_or(false);
                    together::PeerSample {
                        name: bot.name.clone(),
                        distance_m: bot.total_distance_m,
                        stale,
                        power_w: if is_computer { Some(bot.power_w) } else { None },
                        bot: is_computer,
                    }
                })
                .collect();
            let group = together::group_ride_hud(
                together.room_open,
                false,
                peers.len(),
                telemetry.distance_m,
                lap_length_m,
                telemetry.power_w,
                &peers,
            );
            chrome.group_chip_label = group.chip_label;
            chrome.group_chip_detail = group.chip_detail;
            chrome.group_neighbours = group.neighbours;
            let mut hud = hud.bind_mut();
            hud.set_chrome(chrome);
            hud.set_boost_visual(boost_visual);
        }
        self.push_prompts();
        let side = crate::road::flat_right(tangent);
        let lateral = lane.offset_m;
        const ROAD_KAPPA_TAU_S: f32 = 0.18;
        let is_trail = !endless && course.is_trail();
        let bank_rad = if endless || is_trail {
            0.0
        } else {
            crate::road::smoothed_road_bank_rad(course, distance)
        };
        let smoothed_kappa = if endless || is_trail {
            0.0
        } else {
            let kappa = course.signed_curvature_at(distance);
            self.road_kappa.follow(kappa, dt, ROAD_KAPPA_TAU_S)
        };
        let lean = if is_trail {
            let filtered = self.trail_turn.follow(turn, dt, TRAIL_TURN_TAU_S);
            camera::trail_corner_lean(filtered, telemetry.speed_mps, lane.lean_rad)
        } else {
            road_corner_lean_rad(smoothed_kappa, telemetry.speed_mps, lane.lean_rad)
        };
        let mut position = position + side * lateral;
        if is_trail {
            position.y += crate::road::trail_tyre_lift_m(lateral);
        } else {
            position.y += crate::road::road_bank_tyre_dy(lateral, bank_rad);
        }
        let ftp_w = f32::from(self.session().settings().ftp_w);
        if let Some(rider) = self.rider.as_mut() {
            let mut rider = rider.bind_mut();
            rider.set_ride_state(
                telemetry.power_w,
                ftp_w,
                telemetry.grade_pct,
                telemetry.speed_mps,
            );
            rider.set_boost_visual(boost_visual);
            rider.place(
                position,
                tangent,
                telemetry.distance_m,
                telemetry.cadence_rpm,
                dt,
                lean,
            );
        }
        let humans = human_bot_metas(self.session());
        if !endless && let Some(bots) = self.bots.as_mut() {
            let input = crate::bots::BotSyncInput {
                bots: &play.bots,
                humans: &humans,
            };
            bots.sync(&input, course, lane_spec, telemetry.distance_m, dt);
        }
        if endless {
            self.tick_endless_world(distance);
        } else if self.closed_world.is_some() {
            self.tick_closed_world(distance);
        }
        self.apply_sky(
            position,
            tangent,
            telemetry.elapsed_s as f32,
            dt as f32,
            distance,
            course,
        );
        let rider_xf = self
            .rider
            .as_ref()
            .map(|rider| rider.get_global_transform());
        let camera_mode = self.camera_mode;
        let flat_heading = Vector3::new(tangent.x, 0.0, tangent.z);
        let (heading_x, heading_z) = if flat_heading.length_squared() > 1.0e-8 {
            let h = flat_heading.normalized();
            (h.x, h.z)
        } else {
            (0.0, -1.0)
        };
        let chase_ctx = build_chase_context(ChaseContextArgs {
            path: self.session().path(),
            course,
            endless,
            telemetry,
            dt,
            distance,
            heading_x,
            heading_z,
            scenic_spots: &self.scenic_spots,
        });
        if let (Some(camera), Some(transform)) = (self.camera.as_mut(), rider_xf) {
            let menu_frame = match self.shell.screen() {
                Screen::Title => MenuFrame::Title,
                Screen::RiderBike => MenuFrame::RiderShowcase,
                _ => MenuFrame::None,
            };
            let trail_camera = is_trail
                && menu_frame == MenuFrame::None
                && matches!(
                    camera_mode,
                    CameraMode::Chase
                        | CameraMode::Scenic
                        | CameraMode::Drone
                        | CameraMode::Helicopter
                        | CameraMode::HelicopterBack
                );
            let camera_transform = if trail_camera {
                let heading = Vector3::new(heading_x, 0.0, heading_z);
                let yaw_target = heading.x.atan2(heading.z);
                let yaw = self
                    .trail_yaw
                    .follow(yaw_target, dt, TRAIL_CAMERA_YAW_TAU_S);
                trail_camera_transform(transform.origin, yaw)
            } else {
                transform
            };
            let mut cam = camera.bind_mut();
            cam.set_boost_fov(boost_visual.fov_boost_deg);
            let dynamics = if is_trail {
                None
            } else {
                let (peak_curvature_abs, look_ahead_dir, gallery_up_cap_m) = if endless {
                    (0.0, None, None)
                } else {
                    let (peak_curvature_abs, look_ahead_dir) =
                        chase_curvature_look_ahead(course, distance);
                    (
                        peak_curvature_abs,
                        look_ahead_dir,
                        gallery_chase_up_cap(course, distance),
                    )
                };
                Some(ChaseDynamics {
                    bank_rad,
                    corner_lean_rad: lean,
                    gallery_up_cap_m,
                    peak_curvature_abs,
                    look_ahead_dir,
                })
            };
            cam.follow(
                camera_transform,
                dt,
                camera_mode,
                menu_frame,
                &chase_ctx,
                dynamics,
            );
        }
        self.sync_pr_celebration(dt);
        self.sync_tv_cast(dt);
    }

    pub(crate) fn clear_pr_celebration(&mut self) {
        self.pr_celebration.clear();
    }

    pub(crate) fn sync_pr_celebration(&mut self, dt: f64) {
        if self.shell.screen() != Screen::Riding {
            self.pr_celebration.clear();
        } else {
            self.pr_celebration.tick(dt as f32);
        }
        let aspect = self
            .base()
            .get_viewport()
            .map(|vp| {
                let size = vp.get_visible_rect().size;
                if size.y > 1.0 {
                    size.x / size.y
                } else {
                    16.0 / 10.0
                }
            })
            .unwrap_or(16.0 / 10.0);
        let celebration = &self.pr_celebration;
        if let (Some(painter), Some(camera)) = (self.pr_celebrate.as_mut(), self.camera.as_ref())
            && let Some((transform, fov_deg, _, _)) = camera.bind().active_camera_state()
        {
            painter.sync(celebration, transform, fov_deg, aspect);
        }
    }

    pub(crate) fn sync_tv_cast(&mut self, dt: f64) {
        let cast = self.session().tv_cast_status();
        if let (Some(menu), Some(session)) = (&mut self.menu, &mut self.session) {
            menu.refresh_if_open(session);
            menu.refresh_cast(&cast, session);
        }
        let camera_state = self
            .camera
            .as_ref()
            .and_then(|camera| camera.bind().active_camera_state());
        let mut game_node = self.base_mut().clone();
        let mut hud = self.hud.clone();
        for frame in self.tv_cast.drain_completed_frames() {
            self.session().push_tv_cast_frame(frame);
        }
        if let Some(frame) =
            self.tv_cast
                .sync(&mut game_node, hud.as_mut(), camera_state, &cast, dt)
        {
            self.session().push_tv_cast_frame(frame);
        }
    }

    pub(crate) fn apply_sky(
        &mut self,
        position: Vector3,
        forward: Vector3,
        ride_s: f32,
        dt: f32,
        distance_m: f64,
        course: &Course,
    ) {
        let Some(mut atmosphere) = self.atmosphere.clone() else {
            return;
        };
        let pinned = self.debug_sky.clone();
        let session = self.session();
        let (time_id, weather_id) = match pinned.as_ref() {
            Some((time, weather)) => (time.as_str(), weather.as_str()),
            None => (session.effective_time_of_day(), session.effective_weather()),
        };
        let rainbow = matches!(weather_id, "rainbow" | "after-rain");
        let mut state = pp_atmosphere::ride_atmosphere_theme(
            &self.active_theme,
            parse_time(time_id),
            parse_weather(if rainbow { "clear" } else { weather_id }),
            ride_s,
            1,
        );
        if rainbow {
            state.wetness = 0.42;
            state.rainbow = 0.92 * pp_atmosphere::rainbow_sun_factor(state.sun_elevation_deg);
        }
        let covered = session.endless_route().is_none() && course.covered_at(distance_m);
        let mut atmosphere = atmosphere.bind_mut();
        atmosphere.set_rider_covered(covered);
        atmosphere.apply_atmosphere(&state, position, forward, dt);
    }
}
