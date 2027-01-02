use super::imports::*;
use super::{
    RiderBikeField, menu_snapshot, named_option, progress_page, sample_bars, step_named,
    summary_figures, workout_detail,
};

impl super::Game {
    pub(crate) fn nudge_workout(&mut self, delta: i8) {
        let current = self
            .session()
            .play()
            .workout
            .map(|workout| workout.bias_percent)
            .unwrap_or(0);
        let next = (i16::from(current) + i16::from(delta)).clamp(-25, 25) as i8;
        self.session_mut().set_workout_bias(next);
    }

    pub(crate) fn toggle_fullscreen(&mut self) {
        let mut settings = self.session().settings().clone();
        settings.fullscreen = !settings.fullscreen;
        menu::apply_window_mode(settings.fullscreen);
        self.session_mut().apply_settings(settings);
        self.save_settings();
    }

    pub(crate) fn confirm_menu_quit(&mut self) {
        if let Some(launch) = self.launch.as_mut() {
            launch.quit_from_menu = false;
        }
        if self.menu.as_ref().is_some_and(RideMenu::is_open) {
            let mut menu = self.menu.take().expect("menu");
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.shell.open_quit_confirm();
        let together = self.session().together();
        self.refresh_screens(&together);
        self.sync_music();
    }

    /// Back from settings. A direct Trainer or Heart rate page closes the menu.
    pub(crate) fn back_out_of_settings(&mut self) {
        self.menu_command(Command::Back, true);
        if self.settings_direct && self.menu.as_ref().is_some_and(RideMenu::is_open) {
            let mut menu = self.menu.take().expect("menu");
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.leave_settings_if_menu_closed();
    }

    pub(crate) fn leave_settings_if_menu_closed(&mut self) {
        if self.menu.as_ref().is_some_and(|menu| !menu.is_open()) {
            self.shell.leave_settings();
            self.settings_direct = false;
        }
    }

    /// Steam overlay invite while a room is open. Otherwise a short hint.
    pub(crate) fn invite_from_pause(&mut self) {
        let status = self.session().together();
        if status.caps.steam && status.room_open {
            // Peer id 0 opens the Steam invite dialog for the current lobby.
            self.session_mut().together_invite(0);
        } else if let Some(screens) = self.screens.as_mut() {
            screens.toast("Open Steam overlay to invite friends", 2.0);
        }
    }

    /// Step the saved rider, kit, or bike and redraw the parked rider immediately.
    pub(crate) fn apply_rider_step(&mut self, field: RiderBikeField, increase: bool) {
        let snap = menu_snapshot(self.session());
        let mut settings = snap.settings;
        match field {
            RiderBikeField::Rider => {
                settings.rider = step_named(&settings.rider, &snap.riders, increase);
            }
            RiderBikeField::Kit => {
                settings.kit = step_named(&settings.kit, &snap.kits, increase);
            }
            RiderBikeField::Bike => {
                settings.bike = step_named(&settings.bike, &snap.bikes, increase);
            }
        }
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
        self.save_settings();
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn on_menu_key(&mut self) {
        self.mouse_look_drag = false;
        if self.shell.screen() == Screen::Settings {
            self.back_out_of_settings();
            self.sync_music();
            let together = self.session().together();
            self.refresh_screens(&together);
            return;
        }
        if self.together.is_some() {
            self.together_command(Command::Back, true);
            self.sync_music();
            return;
        }
        self.shell_command(Command::Back, true);
        self.sync_music();
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn poll_shell(&mut self, dt: f64) {
        if self.together.is_some() {
            self.poll_together(dt);
            return;
        }
        if self.shell.screen() == Screen::Settings {
            self.poll_menu(dt);
            self.leave_settings_if_menu_closed();
            return;
        }
        let input = Input::singleton();
        let fresh = if input.is_action_just_pressed("menu_accept") {
            Some(Command::Accept)
        } else if input.is_action_just_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_just_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_just_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_just_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        if let Some(command) = fresh {
            self.shell_command(command, true);
            return;
        }
        if let Some(command) = self.held_menu_step(dt) {
            self.shell_command(command, false);
        }
    }

    pub(crate) fn shell_command(&mut self, command: Command, fresh: bool) {
        let before = self.shell.screen();
        let courses = if before == Screen::Course {
            self.course_cards()
        } else {
            Vec::new()
        };
        let snap = menu_snapshot(self.session());
        self.note_ui(command, fresh);
        let effect = self.shell.handle(command, fresh, &snap, &courses);
        let after = self.shell.screen();
        if before == Screen::Riding && after != Screen::Riding {
            self.clear_pr_celebration();
        }
        if before != Screen::Workout && after == Screen::Workout {
            self.invalidate_workout_cache();
        }
        if before != Screen::Course && after == Screen::Course {
            let index = self.active_course_index();
            let reversed = self.session().course_reversed();
            self.shell.open_course_picker(index, reversed);
        }
        if before == Screen::Course && after == Screen::Title && matches!(command, Command::Back) {
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }
        if matches!(command, Command::Back) && after == Screen::Title && self.start_when_ready {
            self.clear_pending_ride_start();
            if let Some(job) = self.course_load.as_ref() {
                let (stage, pct) = job.current_progress();
                self.paint_course_loading_banner(stage, pct);
            }
        }
        self.apply_shell(effect);
    }

    pub(crate) fn begin_ride_from_title(&mut self) {
        self.session_mut().hold_at_start();
        self.session_mut().begin_ride();
        self.shell.enter_ride_screen();
        self.keys.set_target_power(150.0);
        self.session_mut().set_sim_power(150);
        self.restore_power_hint();
    }

    pub(crate) fn clear_pending_ride_start(&mut self) {
        self.start_when_ready = false;
    }

    pub(crate) fn queue_pending_ride_start(&mut self) {
        if !self.start_when_ready
            && self.course_load.is_none()
            && let Some(screens) = self.screens.as_mut()
        {
            screens.toast("Waiting for trainer", 2.5);
        }
        self.start_when_ready = true;
    }

    pub(crate) fn poll_pending_begin_ride(&mut self) {
        if self.shell.screen() != Screen::Title {
            return;
        }
        if self.session().phase() != pp_session::RidePhase::Ready {
            return;
        }
        if self.course_load.is_some() {
            return;
        }
        if !self.start_when_ready {
            return;
        }
        if self.session().ready_to_begin_recorded_ride() {
            self.clear_pending_ride_start();
            self.begin_ride_from_title();
            return;
        }
        if self.session().remembered_trainer_needs_pairing() {
            self.recover_missing_remembered_trainer();
        }
    }

    /// Leave the title wait and open pairing. Does not start on the simulated rider.
    pub(crate) fn recover_missing_remembered_trainer(&mut self) {
        self.clear_pending_ride_start();
        self.shell.stay_on_title();
        let effect = self.shell.open_trainer_pairing();
        if let Some(screens) = self.screens.as_mut() {
            screens.toast("Remembered trainer not found", 3.0);
        }
        self.apply_shell(effect);
        let together = self.session().together();
        self.refresh_screens(&together);
        self.sync_music();
    }

    fn wait_or_recover_title_start(&mut self) {
        self.session_mut().hold_at_start();
        if self.session().remembered_trainer_needs_pairing() {
            self.recover_missing_remembered_trainer();
            return;
        }
        self.queue_pending_ride_start();
        self.shell.stay_on_title();
    }

    pub(crate) fn apply_shell(&mut self, effect: ShellEffect) {
        if matches!(effect, ShellEffect::BeginRide | ShellEffect::RideAgain)
            && self.course_load.is_some()
        {
            self.wait_or_recover_title_start();
            if let Some(job) = self.course_load.as_ref() {
                let (stage, pct) = job.current_progress();
                self.paint_course_loading_banner(stage, pct);
            }
            let together = self.session().together();
            self.refresh_screens(&together);
            self.sync_music();
            return;
        }
        match effect {
            ShellEffect::None => {}
            ShellEffect::BeginRide | ShellEffect::RideAgain => {
                if !self.session().ready_to_begin_recorded_ride() {
                    self.wait_or_recover_title_start();
                } else {
                    self.clear_pending_ride_start();
                    self.begin_ride_from_title();
                }
            }
            ShellEffect::Resume => self.restore_power_hint(),
            ShellEffect::Quit => self.request_quit(),
            ShellEffect::EndRide => {
                self.session_mut().end_ride();
            }
            ShellEffect::BackToTitle => {
                self.session_mut().hold_at_start();
                self.session_mut().set_sim_power(0);
                self.keys.set_target_power(0.0);
            }
            ShellEffect::PickCourse(index) => self.pick_course(index),
            ShellEffect::ToggleCourseDirection => {}
            ShellEffect::Reroll(index) => {
                self.session_mut().reroll(index);
            }
            ShellEffect::OpenGeneratorEditor(index) => {
                if let Some(choice) = self
                    .session_mut()
                    .course_catalog()
                    .get(index)
                    .map(|option| option.choice.clone())
                {
                    self.session_mut().open_generator_preview();
                    self.shell.open_generator_editor(index, choice);
                }
            }
            ShellEffect::RefreshGenerator(choice) => {
                self.session_mut().request_generator_preview(choice);
            }
            ShellEffect::CommitGenerator { choice, .. } => {
                self.session_mut().commit_generator_preview(&choice);
                self.pick_course_choice(choice);
            }
            ShellEffect::OpenRides => self.open_rides_folder(),
            ShellEffect::SelectWorkout(id) => {
                self.session_mut().select_workout(id.as_deref());
                self.invalidate_workout_cache();
            }
            ShellEffect::StartFtpTest => {
                self.session_mut()
                    .select_workout(Some(pp_session::FTP_TEST_WORKOUT_ID));
                let index = self
                    .session_mut()
                    .course_catalog()
                    .iter()
                    .position(|option| {
                        option.choice.route_id() == Some(pp_session::FTP_TEST_ROUTE_ID)
                    });
                if let Some(index) = index {
                    self.pick_course(index);
                }
                self.invalidate_workout_cache();
            }
            ShellEffect::SelectPlan(plan_id) => {
                if let Some(id) = plan_id.as_deref() {
                    if let Some(plan) = pp_session::find_plan(id) {
                        let progress = pp_session::PlanProgress {
                            plan_id: id.to_owned(),
                            completed: self.session().coach_snapshot().completed_plan_sessions,
                        };
                        let next = progress.next_session(plan);
                        self.session_mut().select_training_plan(Some(id));
                        if let Some((_, session)) = next {
                            self.session_mut().select_workout(Some(session.workout_id));
                            let workout_name = self
                                .cached_workout_summaries
                                .iter()
                                .find(|w| w.id == session.workout_id)
                                .map(|w| w.name.as_str())
                                .unwrap_or(session.focus)
                                .to_owned();
                            if let Some(screens) = self.screens.as_mut() {
                                screens.toast(
                                    &format!("Plan: {} · Next: {workout_name}", plan.name),
                                    4.0,
                                );
                            }
                        } else if let Some(screens) = self.screens.as_mut() {
                            screens.toast(&format!("Plan: {}", plan.name), 4.0);
                        }
                    }
                } else {
                    self.session_mut().select_training_plan(None);
                    if let Some(screens) = self.screens.as_mut() {
                        screens.toast("Training plan cleared", 3.0);
                    }
                }
                self.invalidate_workout_cache();
            }
            ShellEffect::WorkoutBias(delta) => self.nudge_workout(delta),
            ShellEffect::SkipWorkout => self.session_mut().skip_workout_step(),
            ShellEffect::UploadStrava => self.session_mut().upload_last_ride_to_strava(),
            ShellEffect::AcceptFtp(watts) => self.session_mut().accept_ramp_ftp(watts),
            ShellEffect::OpenTogether => self.open_together(),
            ShellEffect::OpenNetRiders => {
                self.refresh_net_rider_rows();
            }
            ShellEffect::NetInvite => self.invite_from_pause(),
            ShellEffect::RestartRide => {
                self.session_mut().restart();
                self.ghost_distance_m = 0.0;
                self.boost_visual.reset();
                self.clear_pr_celebration();
                let telemetry = self.session().telemetry();
                let together = self.session().together();
                self.present(&telemetry, 0.0, &together);
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast("Ride restarted", 2.0);
                }
            }
            ShellEffect::StepRider(increase) => {
                self.apply_rider_step(RiderBikeField::Rider, increase)
            }
            ShellEffect::StepKit(increase) => self.apply_rider_step(RiderBikeField::Kit, increase),
            ShellEffect::StepBike(increase) => {
                self.apply_rider_step(RiderBikeField::Bike, increase)
            }
            ShellEffect::LeaveNetGroup => {
                self.session_mut().together_leave();
                self.close_together();
            }
            ShellEffect::Menu(action) => {
                let mut menu = self.menu.take().expect("menu");
                self.settings_direct = matches!(
                    action,
                    pp_view::menu::Action::Scan
                        | pp_view::menu::Action::OpenHeart
                        | pp_view::menu::Action::OpenCast
                );
                match action {
                    pp_view::menu::Action::Scan => {
                        self.session_mut().start_scan();
                        menu.open_pairing(self.session_mut());
                    }
                    pp_view::menu::Action::OpenHeart => {
                        menu.show_heart(self.session_mut());
                    }
                    pp_view::menu::Action::OpenCast => {
                        self.session_mut().start_tv_cast_scan();
                        menu.show_cast(self.session_mut());
                    }
                    _ => menu.open(self.session_mut()),
                }
                self.menu = Some(menu);
            }
        }
        if self.shell.screen() == Screen::Settings
            && self.menu.as_ref().is_some_and(|menu| !menu.is_open())
        {
            let mut menu = self.menu.take().expect("menu");
            menu.open(self.session_mut());
            self.menu = Some(menu);
            self.settings_direct = false;
        }
        self.sync_music();
    }

    pub(crate) fn refresh_screens(&mut self, _together: &TogetherStatus) {
        if self.together.is_some() {
            if self.together_view_dirty
                && let Some(screens) = self.screens.as_mut()
                && let Some(together) = self.together.as_ref()
            {
                screens.show_together(&together.view());
                self.together_view_dirty = false;
            }
            return;
        }
        self.shell
            .set_workout_active(self.session().play().workout.is_some());
        let facts = self.session().course_facts();
        let trainer = self.session().connection().trainer_name.unwrap_or_else(|| {
            if self.session().connection().phase == pp_session::LinkPhase::Searching {
                "Searching".to_owned()
            } else {
                "Not paired".to_owned()
            }
        });
        let detail = format!(
            "{:.1} km · {:.0} m ascent",
            facts.length_m / 1000.0,
            facts.total_ascent_m
        );
        if self.shell.screen() == Screen::Progress {
            let profile = self.session().profile();
            let page = progress_page(&profile);
            let rows = vec![
                pp_view::shell::ShellRow {
                    label: String::new(),
                    detail: String::new(),
                    header: false,
                    disclosure: None,
                    indent: false,
                };
                page.badges.len().max(1)
            ];
            self.shell.set_progress(rows, Vec::new());
            if let Some(screens) = self.screens.as_mut() {
                screens.set_progress_page(page);
            }
        }
        if self.shell.screen() == Screen::Metrics {
            let profile = self.session().profile();
            let snapshot = pp_view::shell::MetricsSnapshot {
                rides: profile.rides,
                distance_m: profile.distance_m,
                ascent_m: profile.ascent_m,
                time_s: profile.time_s,
                fish: profile.fish,
                golden_fish: profile.golden_fish,
                best_combo: profile.best_combo,
                streak_days: profile.streak_days,
                segment_records: profile.segment_records,
                routes: profile.courses,
                records: self
                    .session()
                    .stored_records()
                    .into_iter()
                    .map(|course| pp_view::shell::MetricsRecord {
                        key: course.key,
                        length_m: course.length_m,
                        efforts: course
                            .efforts
                            .into_iter()
                            .map(|effort| pp_view::shell::MetricsEffort {
                                segment_id: effort.segment_id,
                                time_s: effort.time_s,
                                date: effort.date,
                            })
                            .collect(),
                        standing_start_s: course.standing_start_s,
                        standing_start_date: course.standing_start_date,
                    })
                    .collect(),
                coach: Some(self.session().coach_snapshot()),
            };
            let rows = pp_view::shell::metrics_rows(&snapshot);
            self.shell.set_metrics(rows);
        }
        if self.shell.screen() == Screen::Trends {
            let coach = self.session().coach_snapshot();
            let ftp_w = self.session().settings().ftp_w;
            self.shell.set_trends(pp_view::shell::trends_rows(&coach));
            if let Some(screens) = self.screens.as_mut() {
                screens.set_trends_chart(pp_view::shell::trends_chart(&coach, ftp_w));
            }
        }
        let screen = self.shell.screen();
        let needs_workouts = matches!(screen, Screen::Title | Screen::Workout | Screen::Pause);
        if needs_workouts {
            self.ensure_workout_cache();
            let workouts = &self.cached_workout_summaries;
            let plans = &self.cached_workout_plans;
            let ftp_w = self.session().settings().ftp_w;
            let chosen = self.session().selected_workout_id().map(str::to_owned);
            let course_route_id = self.session().course_choice().route_id().map(str::to_owned);
            let coach = self.session().coach_snapshot();
            let workout_catalog: Vec<(String, String, String)> = workouts
                .iter()
                .map(|plan| {
                    (
                        plan.name.clone(),
                        workout_detail(plan, plans, ftp_w),
                        plan.id.clone(),
                    )
                })
                .collect();
            let (workout_rows, workout_entries, plan_title) = pp_view::shell::plan_workout_rows(
                coach.active_plan_id.as_deref(),
                &coach.completed_plan_sessions,
                chosen.as_deref(),
                &workout_catalog,
            );
            let workout_name =
                pp_view::shell::ftp_test_title(chosen.as_deref(), course_route_id.as_deref())
                    .map(str::to_owned)
                    .or(plan_title)
                    .unwrap_or_else(|| {
                        chosen
                            .as_deref()
                            .and_then(|id| workouts.iter().find(|plan| plan.id == id))
                            .map(|plan| plan.name.clone())
                            .unwrap_or_else(|| "Free ride".to_owned())
                    });
            if screen == Screen::Workout {
                let samples = workout_entries
                    .iter()
                    .map(|entry| match entry {
                        pp_view::shell::WorkoutEntry::FtpTest => workouts
                            .iter()
                            .find(|plan| plan.id == pp_session::FTP_TEST_WORKOUT_ID)
                            .map(|plan| sample_bars(&plan.profile))
                            .unwrap_or_default(),
                        pp_view::shell::WorkoutEntry::Workout(id) => workouts
                            .iter()
                            .find(|plan| plan.id == *id)
                            .map(|plan| sample_bars(&plan.profile))
                            .unwrap_or_default(),
                        pp_view::shell::WorkoutEntry::FreeRide
                        | pp_view::shell::WorkoutEntry::Plan(_) => Vec::new(),
                    })
                    .collect();
                if let Some(screens) = self.screens.as_mut() {
                    screens.set_workout_samples(samples);
                }
            }
            self.shell
                .set_workouts(&workout_name, workout_rows, workout_entries);
        }
        let cards = self.course_cards();
        let totals = self.session().summary();
        let upload = matches!(
            self.session().strava_state(),
            pp_session::StravaState::Connected { .. }
        ) && self.ride_file.as_ref().is_some_and(|note| note.saved)
            && !totals.strava_uploaded;
        let ride_saved = self.ride_file.as_ref().is_some_and(|note| note.saved);
        let ftp = pp_view::shell::summary_ftp_offer_w(&totals, ride_saved);
        self.shell.set_summary_extra(upload, ftp);
        let summary_line = format!(
            "{:.0} s · {:.2} km · {:.0} m up · {:.0} W avg",
            totals.elapsed_s,
            totals.distance_m / 1000.0,
            totals.ascent_m,
            totals.average_power_w
        );
        if self.shell.screen() != Screen::Course {
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }
        let course_label = self.session().active_course_label_with_direction();
        let snap = menu_snapshot(self.session());
        self.shell.set_cast_from_snapshot(&snap.cast);
        let rider_name = named_option(&snap.riders, &snap.settings.rider);
        let kit_name = named_option(&snap.kits, &snap.settings.kit);
        let bike_name = named_option(&snap.bikes, &snap.settings.bike);
        self.shell.set_rider_bike(rider_name, kit_name, bike_name);
        let net = pp_view::shell::ShellNet {
            in_group: snap.in_group,
            steam_invites: snap.steam_invites,
        };
        self.shell.set_net(net);
        if self.shell.screen() == Screen::NetRiders {
            self.refresh_net_rider_rows();
        }
        if !self.last_summary_results.is_empty() {
            self.shell
                .set_summary_results(self.last_summary_results.clone());
        }
        let view = self.shell.view(
            &course_label,
            &trainer,
            &detail,
            &cards,
            &summary_line,
            self.session()
                .heart_rate_name()
                .as_deref()
                .unwrap_or("Not paired"),
        );
        let profiles: Vec<Vec<(f32, f32)>> =
            cards.iter().map(|card| card.profile.clone()).collect();
        let figures = if self.shell.screen() == Screen::Summary {
            summary_figures(&totals)
        } else {
            Vec::new()
        };
        let course_previews = self.course_previews();
        let ride_file = self.ride_file.clone();
        if let Some(screens) = self.screens.as_mut() {
            screens.show(&view, &profiles, &figures, &course_previews);
            let note = (self.shell.screen() == Screen::Summary).then_some(ride_file.as_ref());
            screens.set_ride_file(note.flatten());
        }
    }
    pub(crate) fn advance_play_through(&mut self) {
        let armed = self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.play_through);
        if !armed {
            return;
        }
        self.play_step += 1;
        match self.play_step {
            8 => self.shell_command(Command::Accept, true),
            40 => {
                self.shell_command(Command::Back, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Accept, true);
                self.shell_command(Command::Right, true);
                self.shell_command(Command::Accept, true);
            }
            70 => {
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Accept, true);
            }
            90 => {
                for _ in 0..5 {
                    self.shell_command(Command::Down, true);
                }
                self.shell_command(Command::Accept, true);
                self.shell_command(Command::Right, true);
                self.shell_command(Command::Accept, true);
            }
            _ => {}
        }
    }
}
