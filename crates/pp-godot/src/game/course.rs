use super::imports::*;
use super::{lane_spec_for_course, mirrored_profile, theme_display_label};

impl super::Game {
    pub(crate) fn sync_scene_course(&mut self) {
        if let Some(course) = self.session().course() {
            self.scene_course = Arc::new(course.clone());
        }
    }

    pub(crate) fn tick_endless_world(&mut self, distance: f64) {
        let view_distance_m = self.session().settings().view_distance_m;
        let Some(mut world_root) = self
            .base()
            .get_node_or_null("World")
            .and_then(|node| node.try_cast::<Node3D>().ok())
        else {
            return;
        };
        let Some(stream) = self.endless_world.as_mut() else {
            return;
        };
        let catalog = self.catalog.as_ref().expect("catalog");
        stream.tick(
            &mut world_root,
            distance,
            view_distance_m,
            &self.active_theme,
            catalog,
        );
    }

    pub(crate) fn tick_closed_world(&mut self, distance: f64) {
        let view_distance_m = self.session().settings().view_distance_m;
        let Some(stream) = self.closed_world.as_mut() else {
            return;
        };
        let catalog = self.catalog.as_ref().expect("catalog");
        stream.tick(distance, view_distance_m, &self.active_theme, catalog);
        self.seat_banner_crowds_on_paving_if_needed();
    }

    pub(crate) fn flush_closed_world(&mut self, distance: f64) {
        let view_distance_m = self.session().settings().view_distance_m;
        let Some(stream) = self.closed_world.as_mut() else {
            return;
        };
        let catalog = self.catalog.as_ref().expect("catalog");
        stream.flush_window(distance, view_distance_m, &self.active_theme, catalog);
        self.seat_banner_crowds_on_paving_if_needed();
    }

    fn seat_banner_crowds_on_paving_if_needed(&mut self) {
        let seat = {
            let Some(world) = self.closed_world.as_mut() else {
                return;
            };
            if self.crowd_seat_world_revision != world.world_revision() {
                self.crowd_seat_world_revision = world.world_revision();
                self.banner_crowd_seat_pending = true;
            }
            let world_pending = world.take_crowd_seat_pending();
            world_pending || self.banner_crowd_seat_pending
        };
        if !seat {
            return;
        }
        self.banner_crowd_seat_pending = false;
        let paving = self.closed_world.as_ref().expect("closed world").paving();
        let Some(mut banners) = self.base().try_get_node_as::<Node3D>("Banners") else {
            return;
        };
        let ancestor = banners.clone();
        crate::world::crowds::seat_crowd_groups_under(&mut banners, paving, &ancestor);
    }
    fn course_option_meta(option: &pp_session::CourseOption) -> String {
        let theme_label = theme_display_label(option.theme.as_str());
        let mood_label = CourseMood::parse(option.mood.as_str())
            .unwrap_or_default()
            .label();
        let bots = if !option.bots { " · No bots" } else { "" };
        format!(
            "{theme_label} · {mood_label}{bots} · +{:.0} m · {:.1}% to {:.1}%",
            option.ascent_m, option.min_grade_pct, option.max_grade_pct,
        )
    }

    fn generator_editor_preview(
        &self,
        draft: &CourseChoice,
        pane: &pp_view::shell::GeneratorPane,
        fallback: &pp_session::CourseOption,
        preview_row: Option<&pp_session::CourseOption>,
        reversed: bool,
    ) -> crate::screens::CoursePreview {
        let theme = draft.theme_name();
        let heading = Some(pane.heading.clone());
        if pane.pending_meta.is_none() {
            let option = preview_row
                .map(|preview| preview.with_generator_choice(draft))
                .unwrap_or_else(|| fallback.with_generator_choice(draft));
            crate::screens::CoursePreview {
                map_points: option.map_points.clone(),
                description: pane.description.clone(),
                meta: Self::course_option_meta(&option),
                theme: theme.to_owned(),
                reversed,
                editor_heading: heading,
            }
        } else {
            crate::screens::CoursePreview {
                map_points: Vec::new(),
                description: pane.description.clone(),
                meta: pane.pending_meta.clone().unwrap_or_default(),
                theme: theme.to_owned(),
                reversed,
                editor_heading: heading,
            }
        }
    }

    pub(crate) fn course_previews(&mut self) -> Vec<crate::screens::CoursePreview> {
        if self.shell.screen() != Screen::Course {
            return Vec::new();
        }
        let reversed = self.shell.course_reversed();
        let editing = self.shell.generator_draft().cloned();
        let pane = self.shell.generator_pane();
        let gen_index = self.session().generator_catalog_index();
        let preview_row = self.session().generator_preview().cloned();
        let fallback =
            gen_index.and_then(|gen_i| self.session_mut().course_catalog().get(gen_i).cloned());
        let mut previews: Vec<crate::screens::CoursePreview> = self
            .session_mut()
            .course_catalog()
            .iter()
            .map(|option| crate::screens::CoursePreview {
                map_points: option.map_points.clone(),
                description: option.description.clone(),
                meta: Self::course_option_meta(option),
                theme: option.theme.to_owned(),
                reversed,
                editor_heading: None,
            })
            .collect();
        if let (Some(draft), Some(pane), Some(gen_i), Some(fallback)) = (
            editing.as_ref(),
            pane.as_ref(),
            gen_index,
            fallback.as_ref(),
        ) {
            previews[gen_i] = self.generator_editor_preview(
                draft,
                pane,
                fallback,
                preview_row.as_ref(),
                reversed,
            );
        }
        previews
    }

    fn course_card_from_option(option: &pp_session::CourseOption, reversed: bool) -> CourseCard {
        let profile = if reversed {
            mirrored_profile(&option.profile)
        } else {
            option.profile.clone()
        };
        let max_grade_pct = if reversed {
            (-option.min_grade_pct).max(0.0)
        } else {
            option.max_grade_pct
        };
        CourseCard {
            name: option.name.clone(),
            length_m: option.length_m,
            ascent_m: option.ascent_m as f32,
            max_grade_pct,
            profile,
            rerollable: option.choice.is_rerollable(),
            endless: matches!(option.choice, CourseChoice::Endless { .. }),
            generator: option.generator_card,
        }
    }

    pub(crate) fn course_cards(&mut self) -> Vec<CourseCard> {
        if self.shell.screen() != Screen::Course {
            return Vec::new();
        }
        let reversed = self.shell.course_reversed();
        let draft = self.shell.generator_draft().cloned();
        let preview_current = self.shell.generator_preview_current();
        let gen_index = self.session().generator_catalog_index();
        let preview_row = self.session().generator_preview().cloned();
        let generator_row =
            gen_index.and_then(|gen_i| self.session_mut().course_catalog().get(gen_i).cloned());
        let mut cards: Vec<CourseCard> = self
            .session_mut()
            .course_catalog()
            .iter()
            .map(|option| Self::course_card_from_option(option, reversed))
            .collect();
        if let (Some(draft), Some(gen_i), Some(option)) =
            (draft.as_ref(), gen_index, generator_row.as_ref())
        {
            cards[gen_i] = if preview_current {
                let preview = preview_row
                    .as_ref()
                    .map(|row| row.with_generator_choice(draft))
                    .unwrap_or_else(|| option.with_generator_choice(draft));
                Self::course_card_from_option(&preview, reversed)
            } else {
                let length_m = match draft {
                    CourseChoice::Generated { distance_km, .. } => f64::from(*distance_km) * 1000.0,
                    _ => option.length_m,
                };
                let mut card = Self::course_card_from_option(option, reversed);
                card.name = draft.label();
                card.length_m = length_m;
                card.profile.clear();
                card
            };
        }
        cards
    }

    pub(crate) fn active_course_index(&mut self) -> usize {
        let choice = self.session().course_choice().clone();
        self.session_mut()
            .course_catalog()
            .iter()
            .position(|option| option.choice == choice)
            .unwrap_or(0)
    }

    pub(crate) fn pick_course(&mut self, index: usize) {
        let Some(choice) = self
            .session_mut()
            .course_catalog()
            .get(index)
            .map(|option| option.choice.clone())
        else {
            return;
        };
        self.pick_course_choice(choice);
    }

    pub(crate) fn pick_course_choice(&mut self, choice: CourseChoice) {
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.shell.course_reversed()
        };
        if self.session().course_choice() == &choice && self.session().course_reversed() == reversed
        {
            self.shell
                .show_course_reversed(self.session().course_reversed());
            return;
        }
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.course_load_gen = self.course_load_gen.wrapping_add(1);
        self.clear_pending_ride_start();

        let label = choice.label_with_direction(reversed);
        let theme_stem = self.theme_stem_for_choice(&choice);
        let (theme, fallback) = crate::theme::load_named(&theme_stem);
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        let textured = catalog.has_ground_textures(&theme);
        let custom = self.session().custom_route_for(&choice);
        let rider_distance_m = if matches!(choice, CourseChoice::Endless { .. }) {
            pp_session::ENDLESS_START_M
        } else if self.shell.screen() == Screen::Riding {
            self.session().telemetry().lap_distance_m
        } else {
            // Title and pause start a closed loop at 0 m. Endless title
            // `lap_distance_m` is 512 m, which would prime the new loop
            // away from the start arch.
            0.0
        };
        let load_gen = self.course_load_gen;
        self.course_load = Some(world::loader::CourseLoadJob::start_local(
            load_gen,
            label.clone(),
            theme.name.clone(),
            theme,
            fallback,
            choice,
            reversed,
            textured,
            custom,
            rider_distance_m,
            self.session().settings().view_distance_m,
        ));
        self.paint_course_loading_banner(CourseLoadStage::Route, 0);
    }

    fn close_generator_preview_if_editor_closed(&mut self) -> bool {
        if self.shell.generator_draft().is_none() || self.shell.screen() != Screen::Course {
            if self.session().generator_preview().is_some() {
                self.session_mut().close_generator_preview();
            }
            return true;
        }
        false
    }

    fn finish_generator_preview_poll(&mut self, result: Result<CourseChoice, String>) {
        match result {
            Ok(choice) => self.shell.finish_generator_preview(Some(choice)),
            Err(err) => {
                godot_error!("Penguin Pass: {err}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                }
                self.shell.finish_generator_preview(None);
            }
        }
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn advance_generator_preview(&mut self) {
        if self.close_generator_preview_if_editor_closed() {
            return;
        }
        let Some(result) = self.session_mut().poll_generator_preview() else {
            return;
        };
        self.finish_generator_preview_poll(result);
    }

    pub(crate) fn drain_generator_preview_sync(&mut self) {
        if self.close_generator_preview_if_editor_closed() {
            return;
        }
        let Some(result) = self.session_mut().wait_generator_preview() else {
            return;
        };
        self.finish_generator_preview_poll(result);
    }

    pub(crate) fn theme_stem_for_choice(&self, choice: &CourseChoice) -> String {
        if let Some(id) = choice.route_id() {
            if self.session().course_choice().route_id() == Some(id) {
                if let Some(course) = self.session().course() {
                    return CourseChoice::theme_from_course(course).to_owned();
                }
                return self.session().active_theme_name().to_owned();
            }
            let custom = self.session().custom_route_for(choice);
            if let Ok(prepared) = pp_session::prepare_road(choice, false, &custom) {
                return prepared.theme_name().to_owned();
            }
        }
        choice.theme_name().to_owned()
    }

    pub(crate) fn paint_course_loading_banner(&mut self, stage: CourseLoadStage, percent: u8) {
        let label = self
            .course_load
            .as_ref()
            .map(|job| job.label().to_owned())
            .unwrap_or_default();
        let text = course_loading_banner(&label, stage, percent, self.start_when_ready);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_loading_banner(&text);
        }
    }

    pub(crate) fn advance_course_load(&mut self) {
        let generation = self.course_load_gen;
        let Some(mut job) = self.course_load.take() else {
            return;
        };
        if job.generation() != generation {
            job.cancel_and_cleanup();
            return;
        }
        self.ensure_catalog_loaded();
        self.attach_staging_pipeline_warmup(&job);
        let catalog = self.catalog.as_ref().expect("catalog");
        let result = job.poll(catalog, world::loader::UPLOAD_BUDGET_US);
        match result {
            world::loader::PollResult::Idle => {
                self.course_load = Some(job);
            }
            world::loader::PollResult::InProgress(stage, pct) => {
                self.attach_staging_pipeline_warmup(&job);
                self.course_load = Some(job);
                self.paint_course_loading_banner(stage, pct);
                let together = self.session().together();
                self.refresh_screens(&together);
            }
            world::loader::PollResult::Ready(completed) => {
                self.finish_course_load(*completed);
            }
            world::loader::PollResult::Failed(err) => {
                job.cancel_and_cleanup();
                godot_error!("Penguin Pass: {err}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                    screens.clear_loading_banner();
                }
                self.clear_pending_ride_start();
            }
            world::loader::PollResult::Cancelled => {
                job.cancel_and_cleanup();
                if let Some(screens) = self.screens.as_mut() {
                    screens.clear_loading_banner();
                }
            }
        }
    }

    pub(crate) fn flush_course_load_sync(&mut self) {
        let Some(mut job) = self.course_load.take() else {
            return;
        };
        self.ensure_catalog_loaded();
        let wait = {
            let catalog = self.catalog.as_ref().expect("catalog");
            job.block_until_uploading(catalog)
        };
        if let Err(err) = wait {
            job.cancel_and_cleanup();
            godot_error!("Penguin Pass: {err}");
            if let Some(screens) = self.screens.as_mut() {
                screens.toast(&err, 5.0);
                screens.clear_loading_banner();
            }
            self.clear_pending_ride_start();
            return;
        }
        self.attach_staging_pipeline_warmup(&job);
        let catalog = self.catalog.as_ref().expect("catalog");
        match job.flush_sync(catalog) {
            Ok(completed) => self.finish_course_load(completed),
            Err(err) => {
                godot_error!("Penguin Pass: {err}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                    screens.clear_loading_banner();
                }
                self.clear_pending_ride_start();
            }
        }
    }

    pub(crate) fn finish_course_load(&mut self, mut completed: world::loader::CompletedWorld) {
        if let Some(catalog) = self.catalog.as_ref() {
            catalog.begin_upload_step_unlimited();
        }
        if let world::loader::CourseLoadSource::LocalPick { choice, reversed } = &completed.source {
            if let Some(road) = completed.prepared_road.take() {
                let store = matches!(choice, CourseChoice::Generated { .. }).then(|| road.clone());
                if let Err(err) =
                    self.session_mut()
                        .install_prepared_road(choice.clone(), *reversed, road)
                {
                    world::loader::free_load_nodes(
                        completed.staging_world,
                        completed.parked_world_environment,
                    );
                    if let Some(screens) = self.screens.as_mut() {
                        screens.toast(&err, 5.0);
                    }
                    self.course_load = None;
                    if let Some(screens) = self.screens.as_mut() {
                        screens.clear_loading_banner();
                    }
                    self.clear_pending_ride_start();
                    return;
                }
                if let Some(stored) = store {
                    self.session_mut().store_generator_road(choice, &stored);
                }
            }
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }

        // Paint the loaded course before the World swap. Adding the new World
        // can redraw immediately; the Course row and footer must already match.
        self.course_load = None;
        if let Some(screens) = self.screens.as_mut() {
            screens.clear_loading_banner();
        }
        let together = self.session().together();
        self.refresh_screens(&together);

        if let Some(mut node) = self
            .base()
            .get_node_or_null("World")
            .and_then(|n| n.try_cast::<Node3D>().ok())
        {
            node.set_name("WorldOld");
            node.queue_free();
        }
        self.endless_world = None;
        self.closed_world = None;
        self.scene_field = None;
        let mut staging = completed.staging_world;
        if let Some(world_env) = completed.parked_world_environment {
            staging.add_child(&world_env);
        }
        staging.set_visible(true);
        staging.set_name("World");
        if !staging.is_inside_tree() {
            self.base_mut().add_child(&staging);
        }
        if let Some(mut atmosphere) =
            staging.try_get_node_as::<crate::world::Atmosphere>("Atmosphere")
        {
            atmosphere.bind_mut().warm_hidden_precip();
        }

        self.active_theme = completed.theme;
        self.theme_name = completed.theme_name;
        self.theme_fallback = completed.theme_fallback;
        self.scatter_count = completed.scatter_count;
        self.scatter_checksum = completed.scatter_checksum;
        self.scatter_violations = completed.scatter_violations;
        self.endless_world = completed.endless_world;
        self.closed_world = completed.closed_world;
        self.scenic_spots = completed.scenic_spots;
        self.scene_field = completed.scene_field;
        if let Some(course) = completed.scene_course {
            let length_m = course.length_m();
            let profile: Vec<(f64, f32)> = course
                .profile(20.0)
                .iter()
                .map(|point| (point.distance_m, point.elevation_m))
                .collect();
            self.reset_lane_for_course(Some(&course));
            self.scene_course = course;
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&profile, length_m);
            }
        } else if self.endless_world.is_some() {
            self.reset_lane_for_course(None);
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            let points = world::stream::endless_profile_points(self.session().path());
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&points, 0.0);
            }
            self.sync_scene_course();
        }
        self.atmosphere = staging.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        self.clear_pr_celebration();
        self.sync_music_mood();
        self.reset_music_zones();
        if self.music_scene == MusicScene::Ride {
            self.sync_music_zone(0.0);
        }
        self.course_load = None;
        if let Some(screens) = self.screens.as_mut() {
            screens.clear_loading_banner();
        }

        if self.start_when_ready && self.shell.screen() == Screen::Title {
            if self.session().ready_to_begin_recorded_ride() {
                self.clear_pending_ride_start();
                self.begin_ride_from_title();
            } else if self.session().remembered_trainer_needs_pairing() {
                self.recover_missing_remembered_trainer();
            } else if let Some(screens) = self.screens.as_mut() {
                screens.toast("Waiting for trainer", 2.5);
            }
        }

        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn load_choice(&mut self, choice: pp_session::CourseChoice) -> bool {
        if let Err(err) = self.session_mut().set_course(choice) {
            godot_error!("Penguin Pass: {err}");
            return false;
        }
        let theme = self.session().active_theme_name().to_owned();
        self.rebuild_world(&theme);
        true
    }

    pub(crate) fn reset_lane_for_course(&mut self, course: Option<&Course>) {
        self.lane = pp_view::lane::Lane::new(lane_spec_for_course(course));
        self.trail_turn.reset();
        self.road_kappa.reset();
        self.trail_yaw.reset();
    }

    pub(crate) fn rebuild_world(&mut self, theme_name: &str) {
        if let Some(node) = self.base().get_node_or_null("World") {
            node.free();
        }
        self.endless_world = None;
        self.closed_world = None;
        let mut world_root = Node3D::new_alloc();
        world_root.set_name("World");
        let (mut theme, fallback) = crate::theme::load_named(theme_name);
        self.ensure_catalog_loaded();
        self.theme_name = theme.name.clone();
        self.theme_fallback = fallback;
        let closed_course = if self.session().endless_route().is_some() {
            None
        } else {
            self.session().course().cloned()
        };
        if let Some(course) = closed_course.as_ref()
            && let Some(wear) = course.road_wear()
        {
            theme.road_wear = wear;
        }
        self.reset_lane_for_course(closed_course.as_ref());
        self.active_theme = theme.clone();
        let catalog = self.catalog.as_ref().expect("catalog");
        world::build_environment(&mut world_root, &theme, catalog);
        let lap_m = self.session().telemetry().lap_distance_m;
        if let Some(route) = self.session().endless_route() {
            self.endless_world = Some(world::build_endless(
                &mut world_root,
                route,
                &theme,
                catalog,
                lap_m,
                self.session().settings().view_distance_m,
            ));
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            self.scenic_spots.clear();
            let points = world::stream::endless_profile_points(self.session().path());
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&points, 0.0);
            }
        } else {
            let course = closed_course.expect("course");
            let (report, scenic_spots, closed) = world::build_course(
                &mut world_root,
                &course,
                &theme,
                catalog,
                lap_m,
                self.session().settings().view_distance_m,
            );
            self.closed_world = Some(closed);
            self.scatter_count = report.count;
            self.scatter_checksum = report.checksum;
            self.scatter_violations = report.violations;
            self.scenic_spots = scenic_spots;
            let profile: Vec<(f64, f32)> = course
                .profile(20.0)
                .iter()
                .map(|point| (point.distance_m, point.elevation_m))
                .collect();
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&profile, course.length_m());
            }
            self.sync_scene_course();
        }
        self.atmosphere = world_root.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        self.base_mut().add_child(&world_root);
        self.clear_pr_celebration();
        self.sync_music_mood();
        self.reset_music_zones();
        if self.music_scene == MusicScene::Ride {
            self.sync_music_zone(0.0);
        }
    }

    pub(crate) fn rebuild_world_for_room(&mut self) {
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.course_load_gen = self.course_load_gen.wrapping_add(1);
        self.clear_pending_ride_start();
        let Some(course) = self.session().course().cloned() else {
            return;
        };
        let theme_stem = self.session().active_theme_name().to_owned();
        let (mut theme, fallback) = crate::theme::load_named(&theme_stem);
        if let Some(wear) = course.road_wear() {
            theme.road_wear = wear;
        }
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        let textured = catalog.has_ground_textures(&theme);
        let label = self.session().active_course_label_with_direction();
        let load_gen = self.course_load_gen;
        self.course_load = Some(world::loader::CourseLoadJob::start_room(
            load_gen,
            label,
            theme.name.clone(),
            theme,
            fallback,
            textured,
            Arc::new(course),
            self.session().settings().view_distance_m,
        ));
        self.paint_course_loading_banner(CourseLoadStage::Terrain, 0);
        self.shell
            .show_course_reversed(self.session().course_reversed());
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn attach_staging_pipeline_warmup(&mut self, job: &world::loader::CourseLoadJob) {
        let Some(mut staging) = job.staging_world() else {
            return;
        };
        if staging.is_inside_tree() {
            return;
        }
        staging.set_visible(false);
        self.base_mut().add_child(&staging);
        if let Some(mut atmosphere) =
            staging.try_get_node_as::<crate::world::Atmosphere>("Atmosphere")
        {
            atmosphere.bind_mut().warm_hidden_precip();
        }
    }
}
