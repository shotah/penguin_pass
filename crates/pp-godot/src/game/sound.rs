use super::imports::*;

impl super::Game {
    pub(crate) fn start_sound(&mut self) {
        let mut sound = crate::sound::SoundPlayer::new_alloc();
        sound.set_name("Sound");
        self.base_mut().add_child(&sound);
        let settings = self.session().settings().clone();
        let capture = self
            .launch
            .as_ref()
            .and_then(|launch| launch.sound_capture.clone());
        let mute = capture.is_none() && self.launch.as_ref().is_some_and(|launch| launch.no_sound);
        {
            let mut player = sound.bind_mut();
            player.set_volumes(
                if mute { 0 } else { settings.ambient_volume },
                if mute { 0 } else { settings.effects_volume },
                if mute { 0 } else { settings.announcer_volume },
            );
            if let Some(path) = capture.as_ref() {
                player.arm_capture(&path.to_string_lossy());
            }
        }
        self.sound = Some(sound);
    }

    pub(crate) fn apply_sound_settings(&mut self) {
        if self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.sound_capture.is_some())
        {
            return;
        }
        let settings = self.session().settings().clone();
        if let Some(sound) = self.sound.as_mut() {
            sound.bind_mut().set_volumes(
                settings.ambient_volume,
                settings.effects_volume,
                settings.announcer_volume,
            );
        }
    }

    pub(crate) fn sync_sound(&mut self, dt: f64) {
        let input = self.ride_sound_input();
        self.sound_emitter_timer_s += dt;
        let refresh_emitters =
            self.cached_sound_emitters.is_none() || self.sound_emitter_timer_s >= 0.10;
        if refresh_emitters {
            self.cached_sound_emitters = Some(self.world_sound_emitters());
            self.sound_emitter_timer_s = 0.0;
        }
        let emitters = self.cached_sound_emitters.unwrap_or_default();
        let cast = self.session.as_ref().filter(|_| self.tv_cast.is_active());
        let quit = self.sound.as_mut().is_some_and(|sound| {
            let mut player = sound.bind_mut();
            player.set_world_emitters(emitters);
            player.sync(input, dt as f32, cast)
        });
        let voice_duck = if self.launch.as_ref().is_some_and(|launch| launch.no_sound) {
            false
        } else {
            let voice_input = self.ride_voice_input();
            self.sound
                .as_mut()
                .is_some_and(|sound| sound.bind_mut().sync_voice(voice_input, dt as f32))
        };
        if let Some(music) = &mut self.music {
            music.bind_mut().set_voice_ducked(voice_duck);
        }
        if let Some(watts) = self
            .sound
            .as_ref()
            .and_then(|sound| sound.bind().demo_power_w())
        {
            let watts = watts.clamp(0.0, 1500.0).round() as u16;
            self.session_mut().set_sim_power(watts);
            self.keys.set_target_power(f32::from(watts));
        }
        if quit {
            self.request_quit();
        }
    }

    pub(crate) fn note_voice_event(&mut self, event: &pp_session::RideEvent) {
        if self.launch.as_ref().is_some_and(|launch| launch.no_sound) {
            return;
        }
        if let Some(sound) = self.sound.as_mut() {
            sound.bind_mut().note_voice_event(event);
        }
    }

    pub(crate) fn hairpin_distances_for_voice(
        course: &pp_course::Course,
        segments: &[pp_session::SegmentInfo],
    ) -> Vec<f64> {
        use pp_session::SegmentKind;
        use pp_world::{ClimbCueKind, plan_climb_cues};
        let climb_spans: Vec<(f64, f64)> = segments
            .iter()
            .filter(|segment| matches!(segment.kind, SegmentKind::Climb))
            .map(|segment| (segment.start_m, segment.end_m))
            .collect();
        plan_climb_cues(course, &climb_spans)
            .into_iter()
            .filter_map(|cue| match cue.kind {
                ClimbCueKind::Hairpin { .. } => Some(cue.distance_m),
                _ => None,
            })
            .collect()
    }

    pub(crate) fn ride_voice_input(&mut self) -> pp_view::voice::VoiceTickInput {
        use pp_view::voice::VoiceTickInput;
        let telemetry = self.session().telemetry();
        let settings_announcer = self.session().settings().announcer.clone();
        let screen = self.shell.screen();
        let play = self.session().play();
        let riding = matches!(
            screen,
            Screen::Riding | Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart
        );
        let paused = matches!(
            screen,
            Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart | Screen::Settings
        );
        if !riding {
            self.voice_ride_announcer = None;
        }
        let announcer = if settings_announcer == "off" {
            "off".to_owned()
        } else if riding && !paused {
            if self.voice_ride_announcer.is_none() {
                self.voice_ride_announcer = Some(settings_announcer.clone());
            }
            self.voice_ride_announcer
                .clone()
                .unwrap_or(settings_announcer)
        } else {
            settings_announcer
        };
        let session = self.session();
        let endless = session.endless_route().is_some()
            || matches!(
                session.course_choice(),
                pp_session::CourseChoice::Endless { .. }
            );
        let lap_length_m = session.path().length_m().unwrap_or(0.0);
        VoiceTickInput {
            riding,
            paused,
            announcer,
            lap_distance_m: telemetry.lap_distance_m,
            lap_length_m,
            endless,
            grade_pct: telemetry.grade_pct,
            speed_mps: telemetry.speed_mps,
            cadence_rpm: telemetry.cadence_rpm,
            power_w: Some(telemetry.power_w),
            segments: play.segments,
            active_segment: play.active_segment,
            workout: play.workout,
            hairpin_distances_m: self.voice_hairpin_distances_m.clone(),
        }
    }

    pub(crate) fn ride_sound_input(&mut self) -> pp_view::sound::RideInput {
        let telemetry = self.session().telemetry();
        let (ftp_w, rider_breathing) = {
            let settings = self.session().settings();
            (settings.ftp_w, settings.rider_breathing)
        };
        let screen = self.shell.screen();
        let course = self.session().course();
        let rider_pos = course.map(|course| course.position_at(telemetry.distance_m));
        let water_proximity = course
            .map(|course| {
                let rider = course.position_at(telemetry.distance_m);
                let mut crossing_m = f32::INFINITY;
                for crossing in course.crossings() {
                    let mid_m = course.crossing_travel_start(crossing) + crossing.length_m * 0.5;
                    let mid = course.position_at(mid_m);
                    let dx = rider[0] - mid[0];
                    let dz = rider[2] - mid[2];
                    crossing_m = crossing_m.min((dx * dx + dz * dz).sqrt());
                }
                let river_edge_m = self.ride_terrain_field().and_then(|field| {
                    field
                        .river_edge_distance_m(rider[0], rider[2])
                        .map(|d| d.max(0.0))
                });
                if !crossing_m.is_finite() && river_edge_m.is_none() {
                    return 0.0;
                }
                pp_view::sound::stream_water_proximity(crossing_m, river_edge_m)
            })
            .unwrap_or(0.0);
        let crowd_proximity = rider_pos
            .and_then(|rider| self.nearest_crowd_site(rider[0], rider[2]))
            .map(|(distance_m, _)| pp_view::sound::crowd_proximity(distance_m))
            .unwrap_or(0.0);
        pp_view::sound::RideInput {
            speed_mps: telemetry.speed_mps,
            cadence_rpm: telemetry.cadence_rpm,
            power_w: telemetry.power_w,
            zone: pp_session::power_zone(telemetry.power_w, ftp_w).index,
            heart_bpm: telemetry.heart_rate_bpm,
            grade_pct: telemetry.grade_pct,
            elevation_m: telemetry.elevation_m,
            theme: pp_view::sound::ambience_for_theme(&self.active_theme),
            wind_loop_id: self.active_theme.audio.wind_loop.clone(),
            extra_loop_id: self.active_theme.audio.extra_loop.clone(),
            riding: matches!(
                screen,
                Screen::Riding | Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart
            ),
            paused: matches!(
                screen,
                Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart | Screen::Settings
            ),
            breathing: rider_breathing,
            water_proximity,
            crowd_proximity,
        }
    }

    fn ride_terrain_field(&self) -> Option<&pp_world::Field> {
        self.scene_field
            .as_ref()
            .or_else(|| {
                self.closed_world
                    .as_ref()
                    .map(world::stream::ClosedWorld::terrain_field)
            })
            .or_else(|| {
                self.endless_world
                    .as_ref()
                    .map(world::stream::EndlessWorld::terrain_field)
            })
    }

    fn world_sound_emitters(&mut self) -> crate::sound::WorldEmitters {
        let telemetry = self.session().telemetry();
        let rider = self.session().course().map_or_else(
            || {
                let pos = self.session().path().position_at(telemetry.lap_distance_m);
                Vector3::new(pos[0], pos[1], pos[2])
            },
            |course| {
                let pos = course.position_at(telemetry.distance_m);
                Vector3::new(pos[0], pos[1], pos[2])
            },
        );
        crate::sound::WorldEmitters {
            rider: Some(rider),
            stream: self.nearest_stream_origin(rider),
            crowd: self
                .nearest_crowd_site(rider.x, rider.z)
                .map(|(_, origin)| origin),
            cowbell: Some(self.cowbell_origin(rider, telemetry.distance_m)),
        }
    }

    fn nearest_stream_origin(&self, rider: Vector3) -> Option<Vector3> {
        let mut best: Option<(f32, Vector3)> = None;
        if let Some(course) = self.session().course() {
            for crossing in course.crossings() {
                let mid_m = course.crossing_travel_start(crossing) + crossing.length_m * 0.5;
                let mid = course.position_at(mid_m);
                let dx = rider.x - mid[0];
                let dz = rider.z - mid[2];
                let distance_m = (dx * dx + dz * dz).sqrt();
                let origin = Vector3::new(mid[0], mid[1], mid[2]);
                if best.is_none_or(|(best_m, _)| distance_m < best_m) {
                    best = Some((distance_m, origin));
                }
            }
        }
        if let Some(field) = self.ride_terrain_field()
            && let Some((edge_m, origin)) = nearest_river_edge_origin(field, rider.x, rider.z)
            && best.is_none_or(|(best_m, _)| edge_m < best_m)
        {
            best = Some((edge_m, origin));
        }
        best.map(|(_, origin)| origin)
    }

    fn cowbell_origin(&self, rider: Vector3, distance_m: f64) -> Vector3 {
        const ROADSIDE_M: f32 = 12.0;
        let tangent = if let Some(course) = self.session().course() {
            let t = course.tangent_at(distance_m);
            Vector3::new(t[0], 0.0, t[2])
        } else {
            let t = self
                .session()
                .path()
                .tangent_at(self.session().telemetry().lap_distance_m);
            Vector3::new(t[0], 0.0, t[2])
        };
        let right = crate::road::flat_right(tangent);
        rider + right * ROADSIDE_M
    }

    fn crowd_site_cache_key(&self) -> (u64, u64, u64) {
        let world_rev = self
            .closed_world
            .as_ref()
            .map(world::stream::ClosedWorld::world_revision)
            .unwrap_or(0);
        let crowd_rev = self
            .closed_world
            .as_ref()
            .map(world::stream::ClosedWorld::crowd_revision)
            .unwrap_or(0);
        let banner_rev = self
            .banners
            .as_ref()
            .map(crate::banners::Banners::revision)
            .unwrap_or(0);
        (world_rev, crowd_rev, banner_rev)
    }

    fn rebuild_cached_crowd_sites(&mut self) {
        self.cached_crowd_sites.clear();
        if let Some(crowds) = self.base().try_get_node_as::<Node3D>("World/Crowds") {
            let children = crowds.get_children();
            for child in children.iter_shared() {
                let Ok(node) = child.try_cast::<Node3D>() else {
                    continue;
                };
                self.cached_crowd_sites.push(node.get_global_position());
            }
        }
        if let Some(banners) = self.base().try_get_node_as::<Node3D>("Banners") {
            let children = banners.get_children();
            for child in children.iter_shared() {
                let Ok(node) = child.try_cast::<Node3D>() else {
                    continue;
                };
                let name = node.get_name().to_string();
                if !name.starts_with("Finish")
                    && node
                        .try_get_node_as::<godot::classes::Node>("NameFront")
                        .is_some()
                {
                    continue;
                }
                self.cached_crowd_sites.push(node.get_global_position());
            }
        }
    }

    fn nearest_crowd_site(&mut self, rider_x: f32, rider_z: f32) -> Option<(f32, Vector3)> {
        let key = self.crowd_site_cache_key();
        if key != self.cached_crowd_revision_key {
            self.cached_crowd_revision_key = key;
            self.rebuild_cached_crowd_sites();
        }
        let mut nearest: Option<(f32, Vector3)> = None;
        for pos in &self.cached_crowd_sites {
            let dx = rider_x - pos.x;
            let dz = rider_z - pos.z;
            let distance_m = (dx * dx + dz * dz).sqrt();
            if nearest.is_none_or(|(best_m, _)| distance_m < best_m) {
                nearest = Some((distance_m, *pos));
            }
        }
        nearest
    }

    pub(crate) fn note_sound_event(&mut self, event: &pp_session::RideEvent) {
        use pp_session::RideEvent;
        use pp_view::sound::SoundEvent;
        let sound = match event {
            RideEvent::FishCollected { golden, combo } => SoundEvent::Fish {
                golden: *golden,
                combo: *combo,
            },
            RideEvent::FishMissed => SoundEvent::ComboBroken,
            RideEvent::PowerupAwarded { .. } => SoundEvent::PowerupAwarded,
            RideEvent::PowerupActivated { .. } => SoundEvent::PowerupActivated,
            RideEvent::PowerupExpired { .. } => SoundEvent::PowerupExpired,
            RideEvent::SegmentEntered { .. } => SoundEvent::SegmentEntered,
            RideEvent::SegmentFinished { record, .. } => {
                SoundEvent::SegmentFinished { record: *record }
            }
            RideEvent::GhostBeaten { .. } => SoundEvent::GhostBeaten,
            RideEvent::BadgeEarned { .. } => SoundEvent::BadgeEarned,
            RideEvent::LapCompleted { .. } => SoundEvent::LapCompleted,
            RideEvent::RideSaved { .. } => SoundEvent::RideSaved,
            _ => return,
        };
        self.push_sound(sound);
    }

    pub(crate) fn note_ui(&mut self, command: Command, fresh: bool) {
        use pp_view::sound::SoundEvent;
        let event = match command {
            Command::Up | Command::Down | Command::Left | Command::Right if fresh => {
                SoundEvent::MenuMove
            }
            Command::Accept => SoundEvent::MenuSelect,
            Command::Back => SoundEvent::MenuBack,
            _ => return,
        };
        self.push_sound(event);
    }

    pub(crate) fn push_sound(&mut self, event: pp_view::sound::SoundEvent) {
        if let Some(sound) = self.sound.as_mut() {
            sound.bind_mut().push_event(event);
        }
    }
}

/// Closest river-edge point and horizontal distance, using the same rivers as
/// [`pp_world::Field::river_edge_distance_m`].
fn nearest_river_edge_origin(field: &pp_world::Field, x: f32, z: f32) -> Option<(f32, Vector3)> {
    let rivers = {
        let resolved = field.resolved_rivers();
        if resolved.is_empty() {
            field.rivers()
        } else {
            resolved
        }
    };
    let mut best: Option<(f32, Vector3)> = None;
    for river in rivers {
        let Some(sample) = river.closest_sample(x, z) else {
            continue;
        };
        let half = river.width_m * 0.5;
        let edge_m = (sample.lateral_distance_m - half).max(0.0);
        let (flow_x, flow_z) = sample.flow_tangent_xz;
        let left_x = -flow_z;
        let left_z = flow_x;
        let centre_x = x - sample.signed_offset_m * left_x;
        let centre_z = z - sample.signed_offset_m * left_z;
        let (edge_x, edge_z) = if sample.lateral_distance_m <= half.max(1.0e-4) {
            (x, z)
        } else {
            let scale = half / sample.lateral_distance_m;
            (
                centre_x + (x - centre_x) * scale,
                centre_z + (z - centre_z) * scale,
            )
        };
        let origin = Vector3::new(edge_x, sample.water_y, edge_z);
        if best.is_none_or(|(best_m, _)| edge_m < best_m) {
            best = Some((edge_m, origin));
        }
    }
    best
}
