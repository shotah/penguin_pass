#[godot_api]
impl INode3D for Game {
    fn exit_tree(&mut self) {
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        let mut game_node = self.base_mut().clone();
        let mut hud = self.hud.clone();
        self.tv_cast.deactivate(&mut game_node, hud.as_mut());
        self.controllers.take();
        self.openbike.stop();
        self.session.take();
        pp_trainer::bluez::shutdown_ble_scanner();
    }

    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            session: None,
            keys: SimRider::default(),
            hub: None,
            launch: None,
            menu: None,
            settings_direct: false,
            shell: Shell::new(false),
            screens: None,
            music: None,
            music_dialog: None,
            music_scene: MusicScene::Title,
            music_zones: pp_view::music::ZoneMusicTracker::default(),
            music_report: String::new(),
            last_announced: None,
            play_step: 0,
            settings_warning: String::new(),
            hud: None,
            hud_hidden: false,
            rider: None,
            camera: None,
            camera_mode: CameraMode::default(),
            trail_turn: ExpFollow::new(),
            road_kappa: ExpFollow::new(),
            trail_yaw: YawFollow::new(),
            lane: pp_view::lane::Lane::new(pp_view::lane::LaneSpec::right_lane(
                crate::road::ASPHALT_WIDTH_M * 0.5,
                crate::road::CENTER_LINE_HALF_M,
                crate::road::EDGE_LINE_M,
            )),
            controllers: None,
            openbike: OpenBikeHub::new(),
            pads: PadHolds::default(),
            lane_moved: false,
            brake_used: false,
            pad_badge: crate::hud::PadBadge::Off,
            input_mode: pp_view::prompts::InputMode::Keyboard,
            input_locked: false,
            pad_preview: false,
            trainer_preview: None,
            ride_file: None,
            fish: None,
            fish_preview: false,
            fish_count: 0,
            fish_combo: 0,
            banners: None,
            atmosphere: None,
            bots: None,
            ghost_rider: None,
            ghost_distance_m: 0.0,
            last: Telemetry::default(),
            theme_name: String::new(),
            active_theme: crate::theme::Theme::builtin(),
            theme_fallback: false,
            scatter_count: 0,
            scatter_checksum: 0,
            scatter_violations: 0,
            asset_models: 0,
            asset_textures: 0,
            asset_sky: 0,
            unknown_kind_empty: true,
            menu_hold: pp_view::hold::MenuHold::default(),
            started: false,
            ready_ms: 0,
            quit_at_ms: 0,
            sound: None,
            sound_emitter_timer_s: 0.0,
            cached_sound_emitters: None,
            cached_crowd_sites: Vec::new(),
            cached_crowd_revision_key: (0, 0, 0),
            voice_ride_announcer: None,
            voice_hairpin_distances_m: Vec::new(),
            course_load: None,
            course_load_gen: 0,
            start_when_ready: false,
            together: None,
            find_refresh_s: 0.0,
            together_page: Page::Hub,
            net_script_active: false,
            last_net_trace: None,
            net_boot_applied: false,
            last_summary_results: Vec::new(),
            catalog: None,
            cached_workout_plans: Vec::new(),
            cached_workout_summaries: Vec::new(),
            workout_cache_valid: false,
            last_together_feed: None,
            together_feed_s: 0.0,
            together_view_dirty: false,
            scene_course: Arc::new(Course::penguin_pass()),
            scene_field: None,
            scenic_spots: Vec::new(),
            mouse_look_drag: false,
            endless_world: None,
            closed_world: None,
            banner_crowd_seat_pending: false,
            crowd_seat_world_revision: 0,
            pending_screenshots: VecDeque::new(),
            tv_cast: crate::tv_cast::TvCastRig::default(),
            boost_visual: pp_view::arcade::BoostVisualState::default(),
            pr_celebration: pp_view::celebrate::PrCelebration::default(),
            pr_celebrate: None,
            debug_powerup_override: None,
            debug_sky: None,
        }
    }

    fn ready(&mut self) {
        if self.started {
            return;
        }
        self.started = true;
        let started_ms = Time::singleton().get_ticks_msec();
        let stamp = |mark: u64| Time::singleton().get_ticks_msec() - mark;
        input_map::install();
        self.base_mut().set_process_mode(ProcessMode::ALWAYS);
        if let Some(mut window) = self.base().get_window() {
            window.set_title("Penguin Pass");
        }
        Input::singleton().set_mouse_mode(MouseMode::VISIBLE);
        let preamble_ms = stamp(started_ms);

        let session_mark = Time::singleton().get_ticks_msec();
        let launch = Launch::from_engine();
        let skip_title = launch.skip_title;
        let loaded = Settings::load(&launch.settings_path);
        let load_warning = loaded.warning.clone();
        self.settings_warning = loaded.warning.clone().unwrap_or_default();
        if let Some(warning) = &loaded.warning {
            godot_warn!("Penguin Pass: {warning}");
        }
        let (mut session, hub) = launch::open_session(&launch, loaded.settings);
        self.shell = Shell::new(skip_title);
        if skip_title {
            session.set_sim_power(150);
            self.keys.set_target_power(150.0);
        } else {
            session.hold_at_start();
            session.set_sim_power(0);
            self.keys.set_target_power(0.0);
        }
        session.note_settings_load(&pp_session::LoadedSettings {
            settings: session.settings().clone(),
            warning: load_warning,
        });
        session.auto_connect();
        session.register_routes(crate::routes::load_all());
        menu::apply_window_mode(session.settings().fullscreen);
        menu::apply_anti_aliasing(
            session.settings().taa,
            session.settings().msaa,
            &session.settings().scale_3d,
        );
        if let Some(mut viewport) = self.base().get_viewport() {
            menu::apply_viewport_aa(
                &mut viewport,
                session.settings().taa,
                session.settings().msaa,
                &session.settings().scale_3d,
            );
        }
        let theme_stem = session.active_theme_name().to_owned();
        let course = session.course().cloned();
        let endless_route = session.endless_route();
        self.hub = hub;
        if let Some(mode) = launch.input_mode {
            self.input_mode = mode;
            self.input_locked = true;
        } else if !Input::singleton().get_connected_joypads().is_empty() {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        }
        self.launch = Some(launch);
        self.session = Some(session);
        godot_print!("PENGUIN_PASS_SETTINGS {}", self.settings_path().display());
        let session_ms = stamp(session_mark);

        let assets_mark = Time::singleton().get_ticks_msec();
        let mut world_root = Node3D::new_alloc();
        world_root.set_name("World");
        self.ensure_catalog_loaded();
        let assets_ms = stamp(assets_mark);
        let world_mark = Time::singleton().get_ticks_msec();
        let (mut theme, fallback) = crate::theme::load_named(&theme_stem);
        if let Some(course) = course.as_ref()
            && let Some(wear) = course.road_wear()
        {
            theme.road_wear = wear;
        }
        self.reset_lane_for_course(course.as_ref());
        self.active_theme = theme.clone();
        let catalog = Rc::clone(self.catalog.as_ref().expect("catalog"));
        self.unknown_kind_empty = !catalog.has_models("not-a-real-kind", &[]);
        self.theme_name = theme.name.clone();
        self.theme_fallback = fallback;
        world::build_environment(&mut world_root, &theme, catalog.as_ref());
        let mut closed_prepare = None;
        if let Some(route) = endless_route {
            let lap_m = self.session().telemetry().lap_distance_m;
            self.endless_world = Some(world::build_endless(
                &mut world_root,
                route,
                &theme,
                catalog.as_ref(),
                lap_m,
                self.session().settings().view_distance_m,
            ));
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            self.scenic_spots.clear();
        } else {
            self.endless_world = None;
            let course = course.expect("course");
            let lap_m = self.session().telemetry().lap_distance_m;
            let prefix =
                world::bake::prepare_closed_world_prefix(&course, &theme, catalog.as_ref());
            let handle = world::bake::spawn_closed_world_prepare_continue(prefix);
            closed_prepare = Some((handle, lap_m));
            self.scene_course = Arc::new(course);
        }

        let hud_mark = Time::singleton().get_ticks_msec();
        let catalog_rc = Rc::clone(self.catalog.as_ref().expect("catalog"));
        let mut rider = Rider::new_alloc();
        rider.set_name("Rider");
        rider.set_physics_interpolation_mode(PhysicsInterpolationMode::OFF);
        rider.bind_mut().set_catalog(Rc::clone(&catalog_rc));
        self.base_mut().add_child(&rider);
        let mut root = self.base_mut().clone();
        let (school, banners) = {
            let catalog = self.catalog.as_ref().expect("catalog");
            (
                crate::fish::FishSchool::new(&mut root, catalog),
                crate::banners::Banners::new(&mut root, catalog),
            )
        };
        self.fish = Some(school);
        self.banners = Some(banners);
        self.bots = Some(crate::bots::BotField::new(
            &mut root,
            Rc::clone(&catalog_rc),
        ));
        let mut ghost = Rider::new_alloc();
        ghost.set_name("Ghost");
        {
            let mut ghost = ghost.bind_mut();
            ghost.set_catalog(Rc::clone(&catalog_rc));
            ghost.mark_ghost();
        }
        ghost.set_visible(false);
        self.base_mut().add_child(&ghost);
        self.ghost_rider = Some(ghost);

        let mut camera = CameraRig::new_alloc();
        camera.set_name("CameraRig");
        camera.set_physics_interpolation_mode(PhysicsInterpolationMode::OFF);
        self.base_mut().add_child(&camera);

        let mut hud = Hud::new_alloc();
        hud.set_name("Hud");
        self.base_mut().add_child(&hud);

        {
            let mut hud = hud.bind_mut();
            if let Some(course) = self.session().course() {
                let profile: Vec<(f64, f32)> = course
                    .profile(20.0)
                    .iter()
                    .map(|point| (point.distance_m, point.elevation_m))
                    .collect();
                hud.set_profile(&profile, course.length_m());
            } else {
                let points = world::stream::endless_profile_points(self.session().path());
                hud.set_profile(&points, 0.0);
            }
            hud.set_status(sim::STATUS);
        }

        if !skip_title {
            hud.set_visible(false);
        }
        self.rider = Some(rider);
        self.camera = Some(camera);
        {
            let mut game_root = self.base_mut().clone();
            self.pr_celebrate = Some(crate::celebrate::PrCelebrate::new(&mut game_root));
        }
        self.hud = Some(hud);
        let hud_ms = stamp(hud_mark);

        let title_mark = Time::singleton().get_ticks_msec();
        let mut parent = self.base_mut().clone();
        self.menu = Some(RideMenu::new(&mut parent));
        self.screens = Some(Screens::new(&mut parent));
        let game = self.to_gd();
        if let Some(menu) = self.menu.as_mut() {
            menu.bind_pointer(&game);
        }
        let no_hud = self.launch.as_ref().is_some_and(|launch| launch.no_hud);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_toasts(!no_hud);
            screens.bind_pointer(&game);
        }
        if let Some(hud) = self.hud.as_mut() {
            hud.bind_mut().bind_menu_chip(&game);
        }
        let together = self.session().together();
        self.refresh_screens(&together);
        if let Some(launch) = self.launch.as_ref() {
            self.net_script_active = launch.net_host_port.is_some()
                || launch.net_join.is_some()
                || launch.net_fake_riders.is_some();
            if let Some(reason) = &launch.launch_error {
                godot_error!("Penguin Pass: {reason}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(reason, 8.0);
                }
            }
        }
        let title_ms = stamp(title_mark);

        let music_mark = Time::singleton().get_ticks_msec();
        self.start_music(skip_title);
        self.start_sound();
        let music_ms = stamp(music_mark);

        if let Some((handle, lap_m)) = closed_prepare {
            let prepared = handle
                .join()
                .expect("prepare thread")
                .expect("prepare closed world");
            let course = self.scene_course.clone();
            let (report, scenic_spots, closed) = world::install_prepared_closed_course(
                &mut world_root,
                prepared,
                course.as_ref(),
                catalog.as_ref(),
                &theme,
                lap_m,
                self.session().settings().view_distance_m,
                true,
            );
            self.closed_world = Some(closed);
            self.scatter_count = report.count;
            self.scatter_checksum = report.checksum;
            self.scatter_violations = report.violations;
            self.scenic_spots = scenic_spots;
        }
        self.atmosphere = world_root.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        let asset_models = catalog.loaded_models();
        let asset_textures = catalog.loaded_textures();
        let asset_sky = catalog.loaded_sky();
        self.base_mut().add_child(&world_root);
        self.asset_models = asset_models;
        self.asset_textures = asset_textures;
        self.asset_sky = asset_sky;
        godot_print!(
            "PENGUIN_PASS_ASSETS models={} textures={} sky={}",
            self.asset_models,
            self.asset_textures,
            self.asset_sky
        );
        let world_ms = stamp(world_mark);

        let tail_mark = Time::singleton().get_ticks_msec();
        let telemetry = self.session().telemetry();
        let together = self.session().together();
        self.present(&telemetry, 0.0, &together);
        let tail_ms = stamp(tail_mark);
        let ready_ms = Time::singleton().get_ticks_msec() - started_ms;
        self.ready_ms = ready_ms;
        let other_ms = preamble_ms + tail_ms;
        godot_print!("PENGUIN_PASS_READY_MS {ready_ms}");
        godot_print!(
            "PENGUIN_PASS_READY_PARTS session={session_ms} assets={assets_ms} world={world_ms} hud={hud_ms} music={music_ms} title={title_ms} other={other_ms}"
        );
    }

    fn process(&mut self, delta: f64) {
        if self.quit_at_ms > 0 {
            if Time::singleton().get_ticks_msec() >= self.quit_at_ms {
                self.base().get_tree().quit();
            }
            return;
        }
        if self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.quit_from_menu)
        {
            self.confirm_menu_quit();
            return;
        }
        self.advance_course_load();
        self.advance_generator_preview();
        self.advance_play_through();
        self.apply_net_boot();
        // A stalled frame should not fling the bike. Hold-to-repeat uses the same cap.
        let dt = delta.clamp(0.0, 0.1);
        let riding = self.shell.screen() == Screen::Riding;
        for command in self.session_mut().take_dashboard_commands() {
            if !riding {
                continue;
            }
            match command {
                RideCommand::LaneLeft => {
                    self.lane.nudge(false);
                    self.lane_moved = true;
                }
                RideCommand::LaneRight => {
                    self.lane.nudge(true);
                    self.lane_moved = true;
                }
                RideCommand::UsePowerup => self.activate_powerup(),
            }
        }
        if riding {
            let up = Input::singleton().is_action_pressed("power_up");
            let down = Input::singleton().is_action_pressed("power_down");
            self.keys
                .poll_keys(dt, up || self.pads.up(), down || self.pads.down());
            if Input::singleton().is_action_just_pressed("lane_left") {
                self.lane.nudge(false);
                self.lane_moved = true;
            }
            if Input::singleton().is_action_just_pressed("lane_right") {
                self.lane.nudge(true);
                self.lane_moved = true;
            }
            if Input::singleton().is_action_just_pressed("activate_powerup") {
                self.activate_powerup();
            }
            if Input::singleton().is_action_just_pressed("gear_down") {
                self.shift_virtual_gear(-1);
            }
            if Input::singleton().is_action_just_pressed("gear_up") {
                self.shift_virtual_gear(1);
            }
            if self.session().play().workout.is_some() {
                if Input::singleton().is_action_just_pressed("workout_easier") {
                    self.nudge_workout(-5);
                }
                if Input::singleton().is_action_just_pressed("workout_harder") {
                    self.nudge_workout(5);
                }
            }
            let watts = self.keys.target_power_w().round() as u16;
            self.session_mut().set_sim_power(watts);
            let input = Input::singleton();
            let axis_x = input.get_axis("look_left", "look_right");
            let axis_y = input.get_axis("look_down", "look_up");
            let look_x = axis_x + self.pads.look();
            if (look_x != 0.0 || axis_y != 0.0)
                && let Some(camera) = self.camera.as_mut()
            {
                let yaw_delta = look_x * 2.1 * dt as f32;
                let pitch_delta = axis_y * 1.4 * dt as f32;
                camera.bind_mut().add_free_look(yaw_delta, pitch_delta);
            }
            if input.is_action_just_pressed("camera_reset")
                && let Some(camera) = self.camera.as_mut()
            {
                camera.bind_mut().reset_free_look();
            }
            if let Some(camera) = self.camera.as_mut() {
                camera
                    .bind_mut()
                    .set_looking_back(input.is_action_pressed("camera_look_back"));
            }
            let keyboard = Input::singleton().is_action_pressed("brake");
            let amount = f32::from(keyboard)
                .max(f32::from(self.pads.brake()))
                .max(self.pads.brake_amount())
                .clamp(0.0, 1.0);
            if amount > 0.0 {
                self.brake_used = true;
            }
            self.session_mut().set_brake(amount);
        } else {
            self.mouse_look_drag = false;
            if let Some(camera) = self.camera.as_mut() {
                camera.bind_mut().set_looking_back(false);
            }
            self.pads.clear_brake();
            self.pads.clear_look_and_steer();
            self.session_mut().set_brake(0.0);
            self.poll_shell(dt);
            if self.shell.holds_rider() {
                self.session_mut().set_sim_power(0);
            }
        }
        self.sync_rider_preset();
        self.sync_pads();
        self.poll_pads();
        self.show_events();
        let telemetry = self.step_ride(dt);
        self.poll_pending_begin_ride();
        if self.session().is_braking() && telemetry.speed_mps <= 0.0 {
            self.keys.set_target_power(0.0);
            self.session_mut().set_sim_power(0);
        }
        // After the tick so countdown, HUD neighbours, and lobby feed see this frame.
        let together = self.session().together();
        self.sync_together(dt, &together);
        self.try_net_autostart();
        self.update_shared_countdown(&together);
        self.maybe_print_net_line(&together);
        self.note_summary_results(&together);
        self.present(&telemetry, dt, &together);
        self.refresh_screens(&together);
        self.sync_music();
        if self.shell.screen() == Screen::Riding {
            self.sync_music_zone(dt as f32);
        }
        self.sync_sound(dt);
        self.announce_track();
        if let Some(screens) = self.screens.as_mut() {
            screens.tick_toast(dt);
        }
    }

    fn unhandled_input(&mut self, event: Gd<InputEvent>) {
        self.note_device(&event);
        if event.is_echo() {
            return;
        }
        let riding = self.shell.screen() == Screen::Riding;
        if riding {
            if let Ok(button) = event.clone().try_cast::<InputEventMouseButton>() {
                let index = button.get_button_index();
                if button.is_pressed() {
                    if index == MouseButton::LEFT || index == MouseButton::RIGHT {
                        self.mouse_look_drag = true;
                    } else if index == MouseButton::MIDDLE
                        && let Some(camera) = self.camera.as_mut()
                    {
                        camera.bind_mut().reset_free_look();
                    }
                } else if index == MouseButton::LEFT || index == MouseButton::RIGHT {
                    self.mouse_look_drag = false;
                }
                if matches!(
                    index,
                    MouseButton::LEFT | MouseButton::RIGHT | MouseButton::MIDDLE
                ) {
                    if let Some(mut viewport) = self.base().get_viewport() {
                        viewport.set_input_as_handled();
                    }
                    return;
                }
            }
            if let Ok(motion) = event.clone().try_cast::<InputEventMouseMotion>()
                && self.mouse_look_drag
            {
                let rel = motion.get_relative();
                if let Some(camera) = self.camera.as_mut() {
                    camera
                        .bind_mut()
                        .add_free_look(rel.x * 0.0055, -rel.y * 0.0045);
                }
                if let Some(mut viewport) = self.base().get_viewport() {
                    viewport.set_input_as_handled();
                }
                return;
            }
        }
        if event.is_action_pressed("pause_menu")
            || (!riding && event.is_action_pressed("menu_back"))
        {
            self.on_menu_key();
        } else if event.is_action_pressed("toggle_camera") {
            if !riding {
                return;
            }
            self.cycle_camera();
        } else if event.is_action_pressed("toggle_fullscreen") {
            self.toggle_fullscreen();
        } else if event.is_action_pressed("music_next") && riding {
            self.skip_track();
        } else {
            return;
        }
        if let Some(mut viewport) = self.base().get_viewport() {
            viewport.set_input_as_handled();
        }
    }
}
