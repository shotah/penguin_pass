#[godot_api]
impl Game {
    /// Session distance, in meters.
    #[func]
    pub fn distance_m(&self) -> f64 {
        self.session().telemetry().distance_m
    }

    /// Keyboard power target, in watts.
    #[func]
    pub fn power_w(&self) -> f64 {
        f64::from(self.session().sim_power_w())
    }

    /// Game speed, in kilometers per hour.
    #[func]
    pub fn speed_kph(&self) -> f64 {
        f64::from(self.session().telemetry().speed_kph())
    }

    /// Road grade, in percent.
    #[func]
    pub fn grade_pct(&self) -> f64 {
        f64::from(self.session().telemetry().grade_pct)
    }

    /// Lap length of the loaded course, in meters.
    #[func]
    pub fn course_length_m(&self) -> f64 {
        self.session().path().length_m().unwrap_or(0.0)
    }

    /// Where the course says the rider is, including the same lift as the mesh.
    #[func]
    pub fn course_position(&self) -> Vector3 {
        pose_path(
            self.session().path(),
            self.session().telemetry().lap_distance_m,
        )
        .0
    }

    /// Current lap. The first lap is 1.
    #[func]
    pub fn lap(&self) -> i64 {
        i64::from(self.last.lap.max(1))
    }

    /// `true` when the handlebar camera is active.
    #[func]
    pub fn camera_is_first_person(&self) -> bool {
        self.camera_mode == CameraMode::Handlebar
    }

    /// Rider origin, for a headless position check.
    #[func]
    pub fn rider_position(&mut self) -> Vector3 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().rider_origin())
            .unwrap_or(Vector3::ZERO)
    }

    /// Power digits on the HUD.
    #[func]
    pub fn hud_power_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.power_text())
    }

    /// Speed digits on the HUD.
    #[func]
    pub fn hud_speed_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.speed_text())
    }

    /// Cadence digits on the HUD.
    #[func]
    pub fn hud_cadence_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.cadence_text())
    }

    /// Heart-rate digits on the HUD.
    #[func]
    pub fn hud_heart_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.heart_text())
    }

    /// Grade digits on the HUD.
    #[func]
    pub fn hud_grade_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.grade_text())
    }

    /// Distance digits on the HUD.
    #[func]
    pub fn hud_distance_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.distance_text())
    }

    /// Lap digits on the HUD.
    #[func]
    pub fn hud_lap_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.lap_text())
    }

    /// Elapsed-time text on the HUD.
    #[func]
    pub fn hud_elapsed_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.elapsed_text())
    }

    /// Elevation digits on the HUD.
    #[func]
    pub fn hud_elevation_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.elevation_text())
    }

    /// Status line.
    #[func]
    pub fn hud_status_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.status_text())
    }

    /// Samples loaded into the elevation strip.
    #[func]
    pub fn profile_point_count(&self) -> i32 {
        self.hud
            .as_ref()
            .map(|hud| hud.bind().profile_point_count())
            .unwrap_or(0)
    }

    /// Clamp and store the keyboard power target.
    #[func]
    pub fn debug_set_target_power(&mut self, watts: f64) {
        let clamped = (watts as f32).clamp(0.0, 1500.0);
        self.keys.set_target_power(clamped);
        self.session_mut().set_sim_power(clamped.round() as u16);
    }

    /// Step the ride by `seconds` in fixed 1/60 s ticks, without drawing.
    #[func]
    pub fn debug_advance(&mut self, seconds: f64) {
        let mut left = seconds.max(0.0);
        while left > 0.0 {
            let dt = left.min(1.0 / 60.0);
            let telemetry = self.step_ride(dt);
            let together = self.session().together();
            self.present(&telemetry, dt, &together);
            left -= dt;
        }
    }

    /// Preview the camera-space PR celebration (`letters` or `trophy`).
    #[func]
    pub fn debug_celebrate_pr(&mut self, kind: GString) {
        let emblem = match kind.to_string().to_ascii_lowercase().as_str() {
            "letters" | "letter" | "pr" => pp_view::celebrate::PrEmblem::Letters,
            "trophy" | "cup" => pp_view::celebrate::PrEmblem::Trophy,
            _ => {
                godot_error!("debug_celebrate_pr: use letters or trophy");
                return;
            }
        };
        self.pr_celebration.preview(emblem);
        self.sync_pr_celebration(0.0);
    }

    /// Step physics, without drawing, until session distance reaches `distance_m`.
    ///
    /// `elapsed_s` is unused: the ride clock is whatever the steps accumulate.
    /// Power is the keyboard target used for every step.
    #[func]
    pub fn debug_seek(&mut self, distance_m: f64, power_w: f64, _elapsed_s: f64) {
        if let Some(mut hud) = self.hud.clone() {
            hud.bind_mut().clear_finish();
        }
        self.clear_pr_celebration();
        self.debug_set_target_power(power_w);
        let target = distance_m.max(0.0);
        if self.session().telemetry().distance_m > target + 0.5 {
            self.session_mut().restart();
            self.boost_visual.reset();
        }
        let mut guard = 0;
        while self.session().telemetry().distance_m + 0.4 < target && guard < 20_000 {
            self.integrate_ride(0.5, &self.keys.sample());
            guard += 1;
        }
        if self.session().telemetry().distance_m < 0.05 {
            self.integrate_ride(0.05, &self.keys.sample());
        }
        let telemetry = self.session().telemetry();
        let together = self.session().together();
        self.flush_closed_world(telemetry.distance_m);
        self.present(&telemetry, 0.0, &together);
    }

    /// Switch camera mode. `enabled` selects the handlebar view.
    #[func]
    pub fn debug_set_first_person(&mut self, enabled: bool) {
        self.camera_mode = if enabled {
            CameraMode::Handlebar
        } else {
            CameraMode::Chase
        };
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    /// Set the ride camera by name (`chase`, `first`, `drone`, `helicopter`, …).
    #[func]
    pub fn debug_set_camera(&mut self, name: GString) {
        let Some(mode) = CameraMode::from_name(&name.to_string()) else {
            return;
        };
        self.camera_mode = mode;
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    /// Push a snapshot whose cadence and heart rate are missing.
    #[func]
    pub fn debug_show_missing_cadence(&mut self) {
        let mut telemetry = self.session().telemetry();
        telemetry.cadence_rpm = None;
        telemetry.heart_rate_bpm = None;
        let together = self.session().together();
        self.present(&telemetry, 0.0, &together);
    }

    /// Loaded theme name.
    #[func]
    pub fn theme_name(&self) -> GString {
        GString::from(&self.theme_name)
    }

    /// glTF files that loaded. Zero when `godot/assets/` is absent.
    #[func]
    pub fn asset_model_count(&self) -> i32 {
        self.asset_models
    }

    /// The `PENGUIN_PASS_ASSETS` line, so the smoke test can read it back.
    #[func]
    pub fn asset_line(&self) -> GString {
        GString::from(
            format!(
                "PENGUIN_PASS_ASSETS models={} textures={} sky={}",
                self.asset_models, self.asset_textures, self.asset_sky
            )
            .as_str(),
        )
    }

    /// The `PENGUIN_PASS_SOUND` line, so the smoke test can read it back.
    #[func]
    pub fn sound_line(&self) -> GString {
        let line = self
            .sound
            .as_ref()
            .map(|sound| sound.bind().report_line())
            .unwrap_or_else(|| "PENGUIN_PASS_SOUND files=0 missing=1".to_owned());
        GString::from(line.as_str())
    }

    /// An unknown scatter kind names no library mesh, so the placeholder is used.
    #[func]
    pub fn unknown_kind_is_empty(&self) -> bool {
        self.unknown_kind_empty
    }

    /// True when the theme file was missing or rejected.
    #[func]
    pub fn theme_fell_back(&self) -> bool {
        self.theme_fallback
    }

    /// True when a broken theme document is rejected by the parser.
    #[func]
    pub fn debug_bad_theme_falls_back(&self) -> bool {
        crate::theme::parse("{").is_err()
    }

    /// Scatter instances placed beside the road.
    #[func]
    pub fn scatter_count(&self) -> i64 {
        i64::from(self.scatter_count)
    }

    /// Checksum of scatter transforms.
    #[func]
    pub fn scatter_checksum(&self) -> i64 {
        if self.scatter_checksum != 0 {
            self.scatter_checksum
        } else {
            self.debug_scatter_checksum_again()
        }
    }

    /// Recompute the checksum from the theme and course. Same seed, same value.
    #[func]
    pub fn debug_scatter_checksum_again(&self) -> i64 {
        let theme = if self.theme_fallback {
            crate::theme::Theme::builtin()
        } else {
            crate::theme::load_named(&self.theme_name).0
        };
        let session = self.session();
        if let Some(course) = session.course() {
            crate::world::scatter_checksum(course, &theme)
        } else {
            0
        }
    }

    /// Scatter instances that landed inside the road keep-out.
    #[func]
    pub fn scatter_road_violations(&self) -> i64 {
        i64::from(self.scatter_violations)
    }

    /// Wheel rotation in radians.
    #[func]
    pub fn wheel_angle(&mut self) -> f64 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().wheel_angle())
            .unwrap_or(0.0)
    }

    /// Crank rotation in radians.
    #[func]
    pub fn crank_angle(&mut self) -> f64 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().crank_angle())
            .unwrap_or(0.0)
    }

    /// Warning from the settings file, or empty when the file was fine.
    #[func]
    pub fn settings_warning(&self) -> GString {
        GString::from(self.settings_warning.as_str())
    }

    /// Absolute settings path this process is using.
    #[func]
    pub fn settings_file(&self) -> GString {
        GString::from(self.settings_path().display().to_string().as_str())
    }

    /// Open the settings menu.
    #[func]
    pub fn debug_menu_open(&mut self) {
        self.shell.open_settings();
        let mut menu = self.menu.take().expect("menu");
        menu.open(self.session_mut());
        self.menu = Some(menu);
    }

    /// Close the settings menu and return to the ride.
    #[func]
    pub fn debug_menu_close(&mut self) {
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.shell.close_menus();
        self.restore_power_hint();
        self.save_settings();
    }

    /// Which screen is up: title, ride, pause, settings, summary, course.
    #[func]
    pub fn debug_screen(&self) -> GString {
        let name = match self.shell.screen() {
            Screen::Title => "title",
            Screen::Riding => "ride",
            Screen::Pause => "pause",
            Screen::Settings => "settings",
            Screen::ConfirmEnd => "confirm-end",
            Screen::ConfirmQuit => "confirm-quit",
            Screen::Summary => "summary",
            Screen::Course => "course",
            Screen::Progress => "progress",
            Screen::Metrics => "metrics",
            Screen::Trends => "trends",
            Screen::Workout => "workout",
            Screen::NetRiders => "net-riders",
            Screen::RiderBike => "rider-bike",
            Screen::ConfirmRestart => "confirm-restart",
        };
        GString::from(name)
    }

    /// Whether the ride-together overlay is up.
    #[func]
    pub fn debug_together_open(&self) -> bool {
        self.together.is_some()
    }

    /// Ride-together screen title while the overlay is open.
    #[func]
    pub fn debug_together_title(&self) -> GString {
        self.together
            .as_ref()
            .map(|overlay| GString::from(overlay.view().title.as_str()))
            .unwrap_or_default()
    }

    /// Row labels on the ride-together screen.
    #[func]
    pub fn debug_together_rows(&self) -> PackedStringArray {
        let mut out = PackedStringArray::new();
        if let Some(overlay) = self.together.as_ref() {
            for row in &overlay.view().rows {
                out.push(&row.label);
            }
        }
        out
    }

    /// Return to the title at the start line.
    #[func]
    pub fn debug_show_title(&mut self) {
        self.session_mut().hold_at_start();
        self.session_mut().set_sim_power(0);
        self.fish_preview = false;
        self.shell = Shell::new(false);
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.sync_music();
    }

    /// Show the title menu without sending the rider back to the start.
    #[func]
    pub fn debug_park_title(&mut self) {
        self.fish_preview = false;
        self.shell = Shell::new(false);
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.sync_music();
    }

    /// Select a built-in workout by list index. Negative clears it.
    #[func]
    pub fn debug_select_workout(&mut self, index: i64) {
        if index < 0 {
            self.session_mut().select_workout(None);
            return;
        }
        let plans = self.session().workouts();
        if let Some(plan) = plans.get(index as usize) {
            let id = plan.id.clone();
            self.session_mut().select_workout(Some(&id));
        }
    }

    /// Wear this kit on the current rider. The id is saved with the settings.
    #[func]
    pub fn debug_set_kit(&mut self, id: GString) {
        let mut settings = self.session().settings().clone();
        settings.kit = id.to_string();
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
    }

    /// Finish one fast lap so the next ride has a ghost and segment bests.
    #[func]
    pub fn debug_bank_best(&mut self) {
        self.debug_start_ride();
        self.debug_set_target_power(260.0);
        self.debug_seek(5300.0, 260.0, 0.0);
        self.session_mut().restart();
        self.ghost_distance_m = 0.0;
        self.boost_visual.reset();
        self.clear_pr_celebration();
        self.shell = pp_view::shell::Shell::new(true);
    }

    /// Use the held powerup. No menu.
    #[func]
    pub fn debug_activate_powerup(&mut self) {
        self.session_mut().activate_powerup();
    }

    /// Preview a specific powerup's visual state (`feather`, `aero`, `burst`, or empty to clear).
    #[func]
    pub fn debug_preview_powerup(&mut self, kind: GString) {
        let name = kind.to_string();
        self.debug_powerup_override = match name.as_str() {
            "feather" | "Feather" => Some(pp_session::PowerupKind::Feather),
            "aero" | "Aero" => Some(pp_session::PowerupKind::Aero),
            "burst" | "Burst" => Some(pp_session::PowerupKind::Burst),
            _ => None,
        };
        if self.debug_powerup_override.is_none() {
            self.boost_visual.reset();
        }
    }

    /// Leave the title and start the ride.
    #[func]
    pub fn debug_start_ride(&mut self) {
        if self.shell.screen() == Screen::Title {
            self.shell = Shell::new(false);
            self.shell_command(Command::Accept, true);
        }
    }

    /// Pin the sky for screenshot captures. `weather` may be `rainbow`.
    #[func]
    pub fn debug_set_sky(&mut self, time_of_day: GString, weather: GString) {
        self.debug_sky = Some((time_of_day.to_string(), weather.to_string()));
    }

    /// Load a generated course. Returns false until the session can swap courses.
    #[func]
    pub fn debug_load_course(&mut self, terrain: GString, distance_km: i64, seed: i64) -> bool {
        let terrain_name = terrain.to_string();
        if is_route_id(&terrain_name) {
            let choice = CourseChoice::json_route(&terrain_name);
            let custom = self.session().custom_route_for(&choice);
            if pp_session::prepare_road(&choice, false, &custom).is_ok() {
                return self.load_choice(choice);
            }
        }
        let Ok(distance_km) = u16::try_from(distance_km) else {
            return false;
        };
        let Ok(seed) = u64::try_from(seed) else {
            return false;
        };
        let choice = if terrain_name == "gravel" {
            pp_session::CourseChoice::trail_v1(
                pp_session::TerrainPreset::Rolling,
                distance_km,
                seed,
            )
        } else {
            let Some(preset) = pp_session::TerrainPreset::parse(terrain_name.as_str()) else {
                return false;
            };
            pp_session::CourseChoice::generated_v1(preset, distance_km, seed)
        };
        self.load_choice(choice)
    }

    /// One menu command: up, down, left, right, accept, back.
    #[func]
    pub fn debug_menu_action(&mut self, action: GString) {
        let command = match action.to_string().as_str() {
            "up" => Command::Up,
            "down" => Command::Down,
            "left" => Command::Left,
            "right" => Command::Right,
            "accept" => Command::Accept,
            "back" => Command::Back,
            _ => return,
        };
        if self.menu.as_ref().is_some_and(RideMenu::is_open) {
            if command == Command::Back {
                self.back_out_of_settings();
            } else {
                self.menu_command(command, true);
                self.leave_settings_if_menu_closed();
            }
        } else if self.together.is_some() {
            self.together_command(command, true);
        } else {
            self.shell_command(command, true);
            self.flush_course_load_sync();
            self.drain_generator_preview_sync();
        }
        if self.together.is_none() {
            let together = self.session().together();
            self.refresh_screens(&together);
        }
    }

    #[func]
    pub fn debug_is_course_loading(&self) -> bool {
        self.course_load.is_some()
    }

    #[func]
    pub fn debug_pick_course_async(&mut self, index: i64) {
        if index >= 0 {
            self.pick_course(index as usize);
        }
    }

    /// Title of the open menu page.
    #[func]
    pub fn debug_menu_title(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.title().as_str()))
            .unwrap_or_default()
    }

    /// Explanation line under the menu rows.
    #[func]
    pub fn debug_menu_detail(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.detail().as_str()))
            .unwrap_or_default()
    }

    /// Highlighted menu row.
    #[func]
    pub fn debug_menu_row(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.selected_text().as_str()))
            .unwrap_or_default()
    }

    /// Whether the menu overlay is showing.
    #[func]
    pub fn debug_menu_open_state(&self) -> bool {
        self.menu.as_ref().is_some_and(RideMenu::is_open)
    }

    /// Whether the settings panel node is actually visible.
    #[func]
    pub fn debug_settings_visible(&self) -> bool {
        self.menu.as_ref().is_some_and(RideMenu::is_visible)
    }

    /// Drop a scan the trainer panel started, so the ride returns to the simulated rider.
    #[func]
    pub fn debug_clear_trainer(&mut self) {
        self.session_mut().disconnect();
    }

    /// Escape and the pad's B button both take this path.
    #[func]
    pub fn debug_press_back(&mut self) {
        self.on_menu_key();
    }

    /// Left click on the ride menu chip.
    #[func]
    fn on_menu_chip(&mut self) {
        if self.shell.screen() != Screen::Riding {
            return;
        }
        self.on_menu_key();
    }

    /// Left click on the minimap `D`/`N` orientation letter.
    #[func]
    fn on_minimap_orient_toggle(&mut self) {
        if self.shell.screen() != Screen::Riding {
            return;
        }
        if let Some(hud) = self.hud.as_mut() {
            hud.bind_mut().flip_minimap_orientation();
        }
        let together = self.session().together();
        let telemetry = self.last;
        self.present(&telemetry, 0.0, &together);
    }

    /// The pointer moved onto a title, pause, course, or summary row.
    #[func]
    fn on_screen_hover(&mut self, index: i64) {
        if index >= 0 {
            if self.together.is_some() {
                return;
            }
            self.shell.hover(index as usize);
            let together = self.session().together();
            self.refresh_screens(&together);
        }
    }

    /// The pointer moved onto a settings row.
    #[func]
    fn on_menu_hover(&mut self, index: i64) {
        if index < 0 {
            return;
        }
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        menu.hover(index as usize);
        menu.refresh(self.session_mut());
        self.menu = Some(menu);
    }

    /// Close control on a menu. Same action as Back.
    #[func]
    fn on_menu_close(&mut self) {
        self.on_menu_key();
    }

    /// A left click on a title, pause, course, or summary row.
    #[func]
    fn on_screen_click(&mut self, event: Gd<InputEvent>, index: i64) {
        if index < 0 {
            return;
        }
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        let screen = self.shell.screen();
        if matches!(screen, Screen::Riding | Screen::Settings) {
            return;
        }
        if self.together.is_some() {
            return;
        }
        let idx = index as usize;
        self.shell.hover(idx);
        let click = button.get_position();
        let command = self
            .screens
            .as_ref()
            .and_then(|screens| screens.stepper_command_at_click(idx, click))
            .unwrap_or(Command::Accept);
        self.shell_command(command, true);
        let together = self.session().together();
        self.refresh_screens(&together);
        self.stop_pointer_click();
    }

    /// A left click on a settings row or accordion header.
    #[func]
    fn on_menu_click(&mut self, event: Gd<InputEvent>, index: i64) {
        if index < 0 {
            return;
        }
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        if self.shell.screen() != Screen::Settings {
            return;
        }
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        // Header click toggles that section and must not Accept the row
        // that was focused before. Pairing, Heart, and Cast return false.
        if menu.click_main_display(index as usize) {
            menu.refresh(self.session_mut());
            self.menu = Some(menu);
            self.stop_pointer_click();
            return;
        }
        let idx = index as usize;
        menu.hover(idx);
        let click = button.get_position();
        let command = menu
            .stepper_command_at_click(idx, click)
            .unwrap_or(Command::Accept);
        menu.refresh(self.session_mut());
        self.menu = Some(menu);
        self.menu_command(command, true);
        self.stop_pointer_click();
    }

    /// Lay a pattern of fish ahead of the rider, for pictures. No session field.
    #[func]
    pub fn debug_show_fish(&mut self) {
        self.fish_preview = true;
        self.fish_count = 7;
        self.fish_combo = 3;
    }

    /// Show a controller chip from [`pp_controllers::SimControllers`]. No radio.
    ///
    /// `mode` is `scanning`, `1`, `2`, or `unavailable`.
    #[func]
    pub fn debug_show_controllers(&mut self, mode: GString) {
        use pp_controllers::{
            ControllerLink, DeviceKind, DiscoveredController, Side, SimControllers,
        };
        let mut sim = SimControllers::new();
        let mode = mode.to_string();
        match mode.as_str() {
            "1" | "2" => {
                let count = if mode == "2" { 2 } else { 1 };
                let found = (0..count)
                    .map(|index| DiscoveredController {
                        id: format!("SIM:{index}"),
                        name: format!("Play {index}"),
                        rssi_dbm: Some(-40),
                        kind: DeviceKind::Play,
                        side: Some(if index == 0 { Side::Left } else { Side::Right }),
                    })
                    .collect();
                sim.set_discovered(found);
                sim.connect_all();
            }
            "unavailable" => sim.unavailable(),
            _ => {
                sim.connect_all();
            }
        }
        self.controllers = Some(Box::new(sim));
        self.pad_preview = true;
        self.sync_pads();
    }

    /// Trainer chip text for a screenshot of a long name.
    #[func]
    pub fn debug_trainer_label(&mut self, name: GString, detail: GString) {
        self.trainer_preview = Some((name.to_string(), detail.to_string()));
    }

    /// Put the rider in a lane slot and finish the ease.
    ///
    /// `0` is the left asphalt edge and `7` is the right asphalt edge.
    #[func]
    pub fn debug_set_lane(&mut self, slot: i64) {
        let last = i64::from(pp_view::lane::SLOTS - 1);
        let target = slot.clamp(0, last) as u8;
        for _ in 0..pp_view::lane::SLOTS {
            self.lane.nudge(false);
        }
        for _ in 0..target {
            self.lane.nudge(true);
        }
        self.lane_moved = true;
        for _ in 0..12 {
            self.lane.step(0.05);
        }
    }

    /// Apply or release the bike brake (`0.0` to `1.0`), for smoke checks.
    #[func]
    pub fn debug_set_brake(&mut self, amount: f32) {
        if amount > 0.0 {
            self.brake_used = true;
        }
        self.session_mut().set_brake(amount);
    }

    /// Show the named rider preset.
    #[func]
    pub fn debug_set_rider(&mut self, id: GString) {
        let mut settings = self.session().settings().clone();
        settings.rider = id.to_string();
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
    }

    /// Show the named cosmetic bicycle frame.
    #[func]
    pub fn debug_set_bike(&mut self, id: GString) -> bool {
        let id = id.to_string();
        if pp_rider::BikeKind::get(&id).id() != id {
            return false;
        }
        let mut settings = self.session().settings().clone();
        settings.bike = id;
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
        true
    }

    /// Milliseconds spent in `ready`, matching `PENGUIN_PASS_READY_MS`.
    #[func]
    pub fn debug_ready_ms(&self) -> i64 {
        i64::try_from(self.ready_ms).unwrap_or(i64::MAX)
    }

    /// Loaded streaming counts for `godot/tests` (closed course when present).
    #[func]
    pub fn debug_stream_stats(&self) -> VarDictionary {
        let mut dict = VarDictionary::new();
        if let Some(closed) = self.closed_world.as_ref() {
            let (counts, worst_ms, ids) = closed.stream_debug_stats();
            dict.set("chunks", counts.chunks as i64);
            dict.set("scenery", counts.scenery as i64);
            dict.set("landmarks", counts.landmarks as i64);
            dict.set("pending", counts.pending as i64);
            dict.set("far_road", closed.far_road_visible_count() as i64);
            dict.set(
                "sightline_landmarks",
                closed.sightline_landmark_count() as i64,
            );
            dict.set("haze_h", f64::from(closed.haze_h()));
            dict.set("haze_end", f64::from(closed.haze_end()));
            dict.set("worst_ms", worst_ms);
            let mut packed = PackedStringArray::new();
            for id in ids {
                packed.push(&id);
            }
            dict.set("landmark_ids", &packed);
            let mut crowds = Dictionary::<GString, f64>::new();
            for crowd in &closed.prepared.crowds {
                crowds.set(&GString::from(crowd.name.as_str()), crowd.distance_m);
            }
            dict.set("crowds", &crowds);
            let mut loaded_crowds = PackedStringArray::new();
            for name in closed.loaded_crowd_names() {
                loaded_crowds.push(&name);
            }
            dict.set("loaded_crowds", &loaded_crowds);
            fill_shadow_audit(&mut dict, closed.shadow_audit());
        } else if let Some(endless) = self.endless_world.as_ref() {
            let (counts, worst_ms) = endless.stream_debug_stats();
            dict.set("chunks", counts.chunks as i64);
            dict.set("scenery", counts.scenery as i64);
            dict.set("landmarks", counts.landmarks as i64);
            dict.set("pending", counts.pending as i64);
            dict.set("far_road", 0_i64);
            dict.set("sightline_landmarks", 0_i64);
            dict.set("haze_h", 0.0_f64);
            dict.set("haze_end", 0.0_f64);
            dict.set("worst_ms", worst_ms);
            let empty_ids = PackedStringArray::new();
            dict.set("landmark_ids", &empty_ids);
            fill_shadow_audit(&mut dict, endless.shadow_audit());
        } else {
            dict.set("chunks", 0_i64);
            dict.set("scenery", 0_i64);
            dict.set("landmarks", 0_i64);
            dict.set("pending", 0_i64);
            dict.set("far_road", 0_i64);
            dict.set("sightline_landmarks", 0_i64);
            dict.set("haze_h", 0.0_f64);
            dict.set("haze_end", 0.0_f64);
            dict.set("worst_ms", 0.0_f64);
            let empty_ids = PackedStringArray::new();
            dict.set("landmark_ids", &empty_ids);
            dict.set("shadow_missing", 0_i64);
            dict.set("shadow_casting", 0_i64);
            dict.set("shadow_missing_names", &PackedStringArray::new());
        }
        dict
    }

    /// `title` or `ride`.
    #[func]
    pub fn debug_music_scene(&self) -> GString {
        GString::from(match self.music_scene {
            MusicScene::Title => "title",
            MusicScene::Ride => "ride",
        })
    }

    /// Ride tracks the player can start. Zero when the node is missing.
    #[func]
    pub fn debug_music_tracks(&self) -> i64 {
        self.music
            .as_ref()
            .map(|music| music.bind().track_count() as i64)
            .unwrap_or(0)
    }

    /// Music bus gain, in decibels.
    #[func]
    pub fn debug_music_bus_db(&self) -> f64 {
        let server = godot::classes::AudioServer::singleton();
        let index = server.get_bus_index("Music");
        if index < 0 {
            return -80.0;
        }
        f64::from(server.get_bus_volume_db(index))
    }

    /// Async GPU readback for a segment screenshot delivered the raw texels.
    #[func]
    fn on_screenshot_data(&mut self, data: PackedByteArray) {
        let Some(pending) = self.pending_screenshots.pop_front() else {
            return;
        };
        if data.len() < pending.expected_bytes() {
            return;
        }
        let raw = data.to_vec();
        spawn_png_write(
            pending.path,
            pending.width,
            pending.height,
            pending.layout,
            raw,
        );
        if let Some(screens) = self.screens.as_mut() {
            screens.toast("Screenshot saved", 2.5);
        }
    }

    /// The folder picker chose a directory.
    #[func]
    fn on_music_dir(&mut self, dir: GString) {
        let mut settings = self.session().settings().clone();
        settings.music_folder = Some(std::path::PathBuf::from(dir.to_string()));
        self.session_mut().apply_settings(settings);
        self.apply_music_settings();
        let path = self.settings_path().clone();
        let _ = self.session_mut().save_settings(&path);
    }

    /// Last grade sent to the fake trainer, or -1 when none has been sent.
    #[func]
    pub fn debug_fake_grade(&self) -> f64 {
        self.hub
            .as_ref()
            .and_then(|hub| hub.last_grade())
            .map(f64::from)
            .unwrap_or(-1.0)
    }

    /// How many grade commands the fake trainer has recorded.
    #[func]
    pub fn debug_fake_grade_count(&self) -> i64 {
        self.hub
            .as_ref()
            .map(|hub| i64::from(hub.grade_commands()))
            .unwrap_or(0)
    }

    /// Session status line, without the keyboard hint.
    #[func]
    pub fn debug_status_line(&self) -> GString {
        GString::from(self.session().status().line.as_str())
    }

    /// Names of discovered trainers, strongest first, separated by `|`.
    #[func]
    pub fn debug_discovered(&self) -> GString {
        let mut devices = self.session().discovered();
        devices.sort_by(|left, right| {
            right
                .rssi_dbm
                .unwrap_or(i16::MIN)
                .cmp(&left.rssi_dbm.unwrap_or(i16::MIN))
        });
        let names: Vec<String> = devices.into_iter().map(|device| device.name).collect();
        GString::from(names.join("|").as_str())
    }

    /// Rider mass the physics are using, in kilograms.
    #[func]
    pub fn debug_rider_mass_kg(&self) -> f64 {
        f64::from(self.session().rider().rider_mass_kg)
    }

    /// Trainer difficulty currently stored, as a fraction.
    #[func]
    pub fn debug_difficulty(&self) -> f64 {
        f64::from(self.session().settings().trainer_difficulty)
    }

    /// Whether resistance commands are enabled.
    #[func]
    pub fn debug_control_trainer(&self) -> bool {
        self.session().settings().control_trainer
    }

    /// Build a fresh session from the settings file, the way a second launch would.
    #[func]
    pub fn debug_reload_settings(&mut self) -> f64 {
        let launch = self.launch.clone().expect("launch");
        let loaded = Settings::load(&launch.settings_path);
        let (mut session, hub) = launch::open_session(&launch, loaded.settings);
        session.set_sim_power(self.keys.target_power_w().round() as u16);
        let mass = f64::from(session.rider().rider_mass_kg);
        self.session = Some(session);
        self.hub = hub;
        mass
    }

    /// Replace the session with one whose Bluetooth factory always fails.
    ///
    /// The world stays. The ride continues on the simulated rider.
    #[func]
    pub fn debug_use_no_bluetooth(&mut self) {
        let mut launch = self.launch.clone().expect("launch");
        launch.mode = TrainerMode::Off;
        let settings = self.session().settings().clone();
        let (session, _) = launch::open_session(&launch, settings);
        self.session = Some(session);
        self.hub = None;
        self.launch = Some(launch);
    }

    /// Point saves at `path` so a test can force a failed save.
    #[func]
    pub fn debug_set_settings_path(&mut self, path: GString) {
        if let Some(launch) = self.launch.as_mut() {
            launch.settings_path = PathBuf::from(path.to_string());
        }
    }

    /// Shot lobby with Steam hub caps and canned friends or listings.
    #[func]
    pub fn debug_install_shot_lobby(&mut self) {
        self.install_shot_lobby();
    }

    /// Scripted group ride for in-group menu shots.
    #[func]
    pub fn debug_prepare_group_ride(&mut self, count: i64) {
        self.prepare_group_ride_for_shot(count);
    }

    /// Row labels on the active shell list (pause, net riders, …).
    #[func]
    pub fn debug_shell_rows(&mut self) -> PackedStringArray {
        let mut out = PackedStringArray::new();
        for row in self.shell_rows_for_script() {
            out.push(&row);
        }
        out
    }

    /// Focus a pause or net-riders row by label.
    #[func]
    pub fn debug_focus_shell_row(&mut self, label: GString) {
        self.focus_shell_row_for_script(&label.to_string());
    }

    /// Expand the owning title group if needed and focus that visible label.
    #[func]
    pub fn debug_focus_title_label(&mut self, label: GString) -> bool {
        let focused = self.shell.focus_title_label(&label.to_string());
        let together = self.session().together();
        self.refresh_screens(&together);
        focused
    }
}

fn fill_shadow_audit(dict: &mut VarDictionary, audit: crate::world::shadows::ShadowAudit) {
    dict.set("shadow_missing", audit.missing);
    dict.set("shadow_casting", audit.casting);
    let mut names = PackedStringArray::new();
    for name in audit.missing_names {
        names.push(&name);
    }
    dict.set("shadow_missing_names", &names);
}
