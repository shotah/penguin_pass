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
        let cast = self.session.as_ref().filter(|_| self.tv_cast.is_active());
        let quit = self
            .sound
            .as_mut()
            .is_some_and(|sound| sound.bind_mut().sync(input, dt as f32, cast));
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

    pub(crate) fn ride_sound_input(&self) -> pp_view::sound::RideInput {
        let telemetry = self.session().telemetry();
        let settings = self.session().settings();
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
                let river_edge_m = self
                    .scene_field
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
                    .and_then(|field| {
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
            .map(|rider| self.nearest_crowd_distance_m(rider[0], rider[2]))
            .map(pp_view::sound::crowd_proximity)
            .unwrap_or(0.0);
        pp_view::sound::RideInput {
            speed_mps: telemetry.speed_mps,
            cadence_rpm: telemetry.cadence_rpm,
            power_w: telemetry.power_w,
            zone: pp_session::power_zone(telemetry.power_w, settings.ftp_w).index,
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
            breathing: settings.rider_breathing,
            water_proximity,
            crowd_proximity,
        }
    }

    pub(crate) fn nearest_crowd_distance_m(&self, rider_x: f32, rider_z: f32) -> f32 {
        let mut nearest_m = f32::INFINITY;
        if let Some(crowds) = self.base().try_get_node_as::<Node3D>("World/Crowds") {
            let children = crowds.get_children();
            for child in children.iter_shared() {
                let Ok(node) = child.try_cast::<Node3D>() else {
                    continue;
                };
                let pos = node.get_global_position();
                let dx = rider_x - pos.x;
                let dz = rider_z - pos.z;
                nearest_m = nearest_m.min((dx * dx + dz * dz).sqrt());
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
                let pos = node.get_global_position();
                let dx = rider_x - pos.x;
                let dz = rider_z - pos.z;
                nearest_m = nearest_m.min((dx * dx + dz * dz).sqrt());
            }
        }
        nearest_m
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
