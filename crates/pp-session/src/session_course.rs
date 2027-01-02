#![allow(missing_docs)]

use super::*;

impl Session {
    pub fn course(&self) -> Option<&Course> {
        self.ride.course()
    }

    /// Centerline for the active ride, including endless roads.
    #[must_use]
    pub fn path(&self) -> &dyn PathSample {
        self.ride.path()
    }

    /// Endless route geometry when the menu choice is [`CourseChoice::Endless`].
    #[must_use]
    pub fn endless_route(&self) -> Option<std::sync::Arc<pp_routegen::EndlessRoute>> {
        self.endless_route.clone()
    }

    /// Title, riding, or summary.
    ///
    /// A new session is [`RidePhase::Riding`]. [`Self::hold_at_start`] waits
    /// at the title. [`Self::ride_ended`] is true only in [`RidePhase::Ended`].
    #[must_use]
    pub fn phase(&self) -> RidePhase {
        self.phase
    }

    /// Zero the ride and wait at the title.
    ///
    /// Distance, the ride clock, laps, and the summary go back to zero.
    /// The phase becomes [`RidePhase::Ready`]. The trainer connection and
    /// the simulated power target stay. The next ticks keep trainer I/O,
    /// scanning, pairing, the live readout, and the companion dashboard running,
    /// and they send grade 0 instead of the road grade.
    pub fn hold_at_start(&mut self) {
        self.clear_workout_erg_for_hold();
        self.phase = RidePhase::Ready;
        self.ride_ended = false;
        self.stats.clear();
        self.power.clear();
        self.coach.reset_ride(self.settings.ftp_w);
        self.rebuild_ride();
        self.recorder = None;
    }

    /// Leave [`RidePhase::Ready`] and start the ride clock from zero.
    ///
    /// Does nothing when the phase is [`RidePhase::Riding`] or
    /// [`RidePhase::Ended`].
    pub fn begin_ride(&mut self) {
        if self.phase != RidePhase::Ready {
            return;
        }
        self.phase = RidePhase::Riding;
        self.ride_ended = false;
        self.start_recording();
    }

    /// Open a gathering room and wait on the start line.
    ///
    /// The name is [`Settings::display_name`] when that is not blank, and
    /// `Rider` when it is. The preset and kit come from settings. A simulated
    /// rider is not marked as a real trainer. A JSON route sends the loaded
    /// course JSON and its fingerprint. A generated course sends the offer,
    /// the generated JSON, and the fingerprint.
    ///
    /// Rules are a group ride with no lap limit, [`Settings::bots_count`] bots,
    /// fish and powerups from [`Settings::arcade`], and the stored time of day
    /// and weather, including `auto`.
    ///
    /// An open room is left first. [`Self::hold_at_start`] then holds the bike.
    /// Does nothing when the phase is [`RidePhase::Ended`], and drops `io`.
    pub fn effective_time_of_day(&self) -> &str {
        self.room_sky
            .as_ref()
            .map(|(time, _)| time.as_str())
            .unwrap_or(self.settings.time_of_day.as_str())
    }

    /// Weather for atmosphere while riding in a room.
    #[must_use]
    pub fn effective_weather(&self) -> &str {
        self.room_sky
            .as_ref()
            .map(|(_, weather)| weather.as_str())
            .unwrap_or(self.settings.weather.as_str())
    }

    fn course_allows_arcade(&self) -> bool {
        self.ride.course().is_none_or(Course::arcade)
    }

    /// Fish for arcade while riding in a room.
    #[must_use]
    pub fn effective_fish(&self) -> bool {
        if let Some(seat) = &self.room {
            return seat.room_rules().fish;
        }
        self.settings.arcade && self.course_allows_arcade()
    }

    /// Powerups for arcade while riding in a room.
    #[must_use]
    pub fn effective_powerups(&self) -> bool {
        if let Some(seat) = &self.room {
            return seat.room_rules().powerups;
        }
        self.settings.arcade && self.course_allows_arcade()
    }

    /// Fish or powerups for play and physics while in a room.
    #[must_use]
    pub fn effective_arcade(&self) -> bool {
        self.effective_fish() || self.effective_powerups()
    }

    /// Course currently loaded.
    #[must_use]
    pub fn course_choice(&self) -> &CourseChoice {
        &self.choice
    }

    /// The proof-of-concept course list.
    ///
    /// Computed once per process and cached on this session. The first call
    /// waits if the background build started in [`Self::new`] is still running.
    /// Headless rows come from the default catalog. Scanned extras with
    /// `catalog.builtin` insert by `catalog.order`; other scanned routes append.
    #[must_use]
    pub fn course_catalog(&mut self) -> &[CourseOption] {
        if self.catalog.is_none() {
            let mut catalog = course_sel::shared_catalog();
            let mut builtins = Vec::new();
            let mut extras = Vec::new();
            for entry in &self.custom_routes {
                if pp_course::catalog_builtin_for(&entry.id, entry.course.meta()) {
                    builtins.push(entry);
                } else {
                    extras.push(entry);
                }
            }
            builtins.sort_by(|left, right| {
                let left_order = pp_course::catalog_order_for(&left.id, left.course.meta());
                let right_order = pp_course::catalog_order_for(&right.id, right.course.meta());
                left_order
                    .cmp(&right_order)
                    .then_with(|| left.id.cmp(&right.id))
            });
            for entry in builtins {
                let option = course_sel::option_from_course(
                    CourseChoice::json_route(entry.id.clone()),
                    &entry.course,
                    false,
                );
                match pp_course::catalog_order_for(&entry.id, entry.course.meta()) {
                    Some(order) if order >= 0 => {
                        let index = (order as usize).min(catalog.len());
                        catalog.insert(index, option);
                    }
                    _ => catalog.push(option),
                }
            }
            for entry in extras {
                catalog.push(course_sel::option_from_course(
                    CourseChoice::json_route(entry.id.clone()),
                    &entry.course,
                    false,
                ));
            }
            self.catalog = Some(catalog);
        }
        self.catalog.as_deref().unwrap_or(&[])
    }

    /// Register JSON routes from Godot (`res://routes/` and `user://routes/`).
    ///
    /// Ids already placed by the default catalog are ignored, including the
    /// shipped loops already on that catalog. Duplicate ids keep the first
    /// entry. The course catalog is rebuilt. When the saved course is a custom
    /// route that was not loaded yet, it is activated here.
    pub fn register_routes(&mut self, routes: Vec<RouteEntry>) {
        let default_ids = course_sel::default_catalog_route_ids();
        let mut seen = std::collections::HashSet::new();
        self.custom_routes.clear();
        for route in routes {
            if !pp_course::is_route_id(&route.id) {
                continue;
            }
            if default_ids.contains(&route.id) {
                continue;
            }
            if !seen.insert(route.id.clone()) {
                continue;
            }
            self.custom_routes.push(route);
        }
        self.custom_routes
            .sort_by(|left, right| left.id.cmp(&right.id));
        self.catalog = None;
        if let Some(id) = self.settings.course.route_id()
            && self.custom_routes.iter().any(|entry| entry.id == id)
        {
            let _ = self.set_course(self.settings.course.clone());
        }
    }

    /// Theme file stem for the loaded course.
    #[must_use]
    pub fn active_theme_name(&self) -> &str {
        &self.ride.meta().theme
    }

    /// Ride-music mood id for the loaded course.
    #[must_use]
    pub fn active_mood_name(&self) -> &str {
        &self.ride.meta().mood
    }

    /// True when the loaded course rides without pacing bots.
    #[must_use]
    pub fn active_is_solitary(&self) -> bool {
        !self.ride.meta().bots
    }

    /// Display name of the loaded course.
    #[must_use]
    pub fn active_course_label(&self) -> String {
        self.ride.name().to_owned()
    }

    /// Display name with ` (Reverse)` when the course is ridden backward.
    #[must_use]
    pub fn active_course_label_with_direction(&self) -> String {
        let name = self.active_course_label();
        if self.settings.course_reversed {
            format!("{name} (Reverse)")
        } else {
            name
        }
    }

    /// Ids of custom routes currently registered on this session.
    #[must_use]
    pub fn custom_route_ids(&self) -> Vec<&str> {
        self.custom_routes
            .iter()
            .map(|entry| entry.id.as_str())
            .collect()
    }

    /// Replace one generated catalog row with the next seed.
    ///
    /// Index 0 is Penguin Pass and returns `None`. An index past the end
    /// returns `None`. The ride stays on [`Self::course_choice`] until
    /// [`Self::set_course`].
    pub fn reroll(&mut self, index: usize) -> Option<&CourseOption> {
        if self.catalog.is_none() {
            self.catalog = Some(course_sel::shared_catalog());
        }
        let generator_card = self.catalog.as_ref()?.get(index)?.generator_card;
        let bumped = match self.catalog.as_ref()?.get(index)?.choice.clone() {
            CourseChoice::Generated {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => CourseChoice::Generated {
                terrain,
                distance_km,
                seed: seed.wrapping_add(1),
                theme,
                geometry,
            },
            CourseChoice::Trail {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => CourseChoice::Trail {
                terrain,
                distance_km,
                seed: seed.wrapping_add(1),
                theme,
                geometry,
            },
            CourseChoice::Endless { seed } => CourseChoice::Endless {
                seed: seed.wrapping_add(1),
            },
            _ => return None,
        };
        let choice = bumped;
        let option =
            course_sel::course_option(&choice, &self.custom_routes, generator_card).ok()?;
        self.catalog.as_mut()?[index] = option;
        self.catalog.as_ref()?.get(index)
    }

    /// Index of the generator-card row in [`Self::course_catalog`].
    #[must_use]
    pub fn generator_catalog_index(&self) -> Option<usize> {
        self.catalog
            .as_ref()?
            .iter()
            .position(|row| row.generator_card)
    }

    /// Open generator preview editing from the current catalog row.
    pub fn open_generator_preview(&mut self) {
        self.generator_preview.close();
        let _ = self.course_catalog();
        if let Some(index) = self.generator_catalog_index()
            && let Some(option) = self
                .catalog
                .as_ref()
                .and_then(|rows| rows.get(index).cloned())
        {
            self.generator_preview.open(option);
        }
    }

    /// Last successfully previewed generator row, when preview editing is open.
    #[must_use]
    pub fn generator_preview(&self) -> Option<&CourseOption> {
        self.generator_preview.previewed()
    }

    /// Queue a background rebuild of `choice` for the picker preview.
    ///
    /// Does not block or change the catalog.
    pub fn request_generator_preview(&mut self, choice: CourseChoice) {
        self.generator_preview.request(choice, &self.custom_routes);
    }

    /// Non-blocking completion check for the latest preview request.
    pub fn poll_generator_preview(&mut self) -> Option<Result<CourseChoice, String>> {
        self.generator_preview.poll(&self.custom_routes)
    }

    /// Blocking completion wait for tests and debug scripts.
    pub fn wait_generator_preview(&mut self) -> Option<Result<CourseChoice, String>> {
        self.generator_preview.wait(&self.custom_routes)
    }

    /// Drop preview interest and clear the previewed row.
    pub fn close_generator_preview(&mut self) {
        self.generator_preview.close();
    }

    /// Write the previewed shape into the catalog when it matches `choice`, then close preview.
    pub fn commit_generator_preview(&mut self, choice: &CourseChoice) {
        if let Some(preview) = self.generator_preview.previewed().cloned()
            && preview.choice.same_generator_shape(choice)
            && let Some(index) = self.generator_catalog_index()
        {
            let option = preview.with_generator_choice(choice);
            if let Some(rows) = self.catalog.as_mut() {
                rows[index] = option;
            }
        }
        self.generator_preview.close();
    }

    /// Replace the generator catalog row from prepared geometry without generating.
    pub fn store_generator_road(&mut self, choice: &CourseChoice, road: &course_sel::PreparedRoad) {
        let CourseChoice::Generated {
            geometry: course_sel::GeneratedGeometry::Organic,
            ..
        } = choice
        else {
            return;
        };
        let Some(course) = road.course() else {
            return;
        };
        let Some(index) = self.generator_catalog_index() else {
            return;
        };
        let row_choice = self
            .catalog
            .as_ref()
            .and_then(|rows| rows.get(index))
            .map(|row| row.choice.clone());
        let Some(row_choice) = row_choice else {
            return;
        };
        if row_choice == *choice {
            return;
        }
        let forward = if course.is_reversed() {
            course.reversed()
        } else {
            course.clone()
        };
        let option = course_sel::option_from_course(choice.clone(), &forward, true);
        if let Some(rows) = self.catalog.as_mut() {
            rows[index] = option;
        }
    }

    /// Build `choice`, swap it in, and reset the ride to zero.
    ///
    /// The phase, the trainer connection, and the other settings stay.
    /// [`Settings::course_reversed`] is honored, so a reversed session stays
    /// reversed. Course facts, the road ahead, the summary, and the lap
    /// length follow the new course. The companion dashboard is told, and
    /// [`RideEvent::CourseSelected`] is queued. The event name ends with
    /// ` (Reverse)` when the course is ridden backward. On failure the old
    /// course stays and the string is a plain sentence.
    ///
    /// # Errors
    ///
    /// Returns a sentence when the route cannot be generated. Penguin Pass
    /// does not fail.
    pub fn set_course(&mut self, choice: CourseChoice) -> Result<(), String> {
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        let road = course_sel::prepare_road(&choice, reversed, &self.custom_routes)?;
        self.install_prepared_road(choice, reversed, road)
    }

    /// Custom [`RouteEntry`] when `choice` is [`CourseChoice::Custom`].
    #[must_use]
    pub fn custom_route_for(&self, choice: &CourseChoice) -> Vec<RouteEntry> {
        match choice {
            CourseChoice::Custom { id } => self
                .custom_routes
                .iter()
                .filter(|entry| entry.id == *id)
                .cloned()
                .collect(),
            _ => Vec::new(),
        }
    }

    /// Install geometry from [`course_sel::prepare_road`] without regenerating the route.
    ///
    /// # Errors
    ///
    /// Same multiplayer and endless rules as [`Self::set_course`].
    pub fn install_prepared_road(
        &mut self,
        choice: CourseChoice,
        reversed: bool,
        road: course_sel::PreparedRoad,
    ) -> Result<(), String> {
        if matches!(choice, CourseChoice::Endless { .. }) && self.room.is_some() {
            return Err("Endless Road is not available in multiplayer yet.".to_owned());
        }
        let applied_reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            reversed
        };
        if let Some(seat) = self.room.as_ref() {
            if seat.ride_state() == pp_net::RideState::Gathering && seat.is_host() {
                let direction_changed = self.settings.course_reversed != applied_reversed;
                self.settings.course_reversed = applied_reversed;
                self.commit_road(road.0, choice.clone());
                if direction_changed && let Some(path) = self.settings_path.clone() {
                    let _ = self.save_settings(&path);
                }
                let payload = self.course_payload();
                if let Some(seat) = self.room.as_mut() {
                    let _ = seat.set_course(payload);
                }
                return Ok(());
            }
            if self.room.is_some() {
                return Err("Only the host can change the course while gathering.".to_owned());
            }
        }
        let direction_changed = self.settings.course_reversed != applied_reversed;
        self.settings.course_reversed = applied_reversed;
        self.commit_road(road.0, choice);
        if direction_changed && let Some(path) = self.settings_path.clone() {
            let _ = self.save_settings(&path);
        }
        Ok(())
    }

    /// Whether the loaded course is ridden backward.
    #[must_use]
    pub fn course_reversed(&self) -> bool {
        self.settings.course_reversed
    }

    /// Ride the current course forward or backward.
    ///
    /// `Ok(())` and no event when `reversed` already matches. Otherwise the
    /// course is rebuilt from [`Self::course_choice`], the ride returns to
    /// the start line, segment records use a `:rev` key when `reversed` is
    /// true, the dashboard course profile is refreshed, and settings are saved when
    /// a settings path is known. [`RideEvent::CourseSelected`] carries
    /// [`Self::active_course_label_with_direction`], so the toast ends with
    /// ` (Reverse)` when `reversed` is true.
    ///
    /// # Errors
    ///
    /// Returns a sentence when the route cannot be generated. The previous
    /// direction stays loaded.
    pub fn set_course_reversed(&mut self, reversed: bool) -> Result<(), String> {
        if matches!(self.choice, CourseChoice::Endless { .. }) {
            return Ok(());
        }
        if self.settings.course_reversed == reversed {
            return Ok(());
        }
        let choice = self.choice.clone();
        let road = course_sel::prepare_road(&choice, reversed, &self.custom_routes)?;
        self.install_prepared_road(choice, reversed, road)?;
        Ok(())
    }

    pub(in crate::session) fn reload_course_direction(&mut self) -> Result<(), String> {
        let choice = self.choice.clone();
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        let road = course_sel::build_road(&choice, reversed, &self.custom_routes)?;
        self.commit_road(road, choice);
        Ok(())
    }

    pub(in crate::session) fn commit_course(&mut self, course: Course, choice: CourseChoice) {
        self.swap_road(BuiltRoad::Course(Box::new(course)), Some(choice));
    }

    pub(in crate::session) fn commit_road(&mut self, road: BuiltRoad, choice: CourseChoice) {
        self.swap_road(road, Some(choice));
    }

    pub(in crate::session) fn install_guest_course(&mut self, course: Course) {
        self.swap_road(BuiltRoad::Course(Box::new(course)), None);
    }

    pub(in crate::session) fn swap_road(&mut self, road: BuiltRoad, choice: Option<CourseChoice>) {
        self.cast_grades.clear();
        self.road_feel_lap_distance_m = None;
        let riding = self.phase == RidePhase::Riding;
        if riding {
            self.finish_play();
            self.save_ride();
        }
        let (steepest_up_pct, steepest_down_pct) = grade_extremes_road(&road);
        self.endless_route = endless_route_from_road(&road);
        self.ride = ride_from_built(road, self.settings.rider_profile());
        self.steepest_up_pct = steepest_up_pct;
        self.steepest_down_pct = steepest_down_pct;
        self.stats.clear();
        self.power.clear();
        if let Some(choice) = choice {
            self.choice = choice.clone();
            self.settings.course = choice;
            if matches!(self.settings.course, CourseChoice::Endless { .. }) {
                self.settings.course_reversed = false;
            }
            let name = self.active_course_label_with_direction();
            self.events.push(RideEvent::CourseSelected { name });
        }
        self.push_dashboard_course();
        if riding {
            self.start_recording();
        } else {
            self.open_play();
        }
    }

    /// Rider profile the physics are using right now.
    ///
    /// [`Session::apply_settings`] updates this immediately. [`Session::restart`]
    /// builds a new ride from the same profile and returns the bike to the
    /// start line.
    #[must_use]
    pub fn course_facts(&self) -> CourseFacts {
        let course = self.ride.course();
        CourseFacts {
            name: self.ride.name().to_owned(),
            length_m: self.ride.path().length_m().unwrap_or(0.0),
            total_ascent_m: course.map(Course::total_ascent_m).unwrap_or(0.0),
            steepest_up_pct: self.steepest_up_pct,
            steepest_down_pct: self.steepest_down_pct,
            is_loop: self.ride.path().wraps(),
        }
    }

    /// Distance still to ride, in meters.
    ///
    /// On a wrapping loop this is the distance left in the current lap. On a
    /// finite open course it is distance left to the end. Endless roads report 0.
    #[must_use]
    pub fn distance_left_m(&self) -> f64 {
        let Some(length) = self.ride.path().length_m() else {
            return 0.0;
        };
        let at = self.ride.telemetry().lap_distance_m;
        (length - at).clamp(0.0, length)
    }

    /// Fill `out` with the road from the rider through `window_m` ahead.
    ///
    /// `step_m` is the spacing, in meters. The first sample is the rider and
    /// the last is the end of the window. Distance wraps at the lap. `out`
    /// is cleared and its capacity is reused, so a steady window does not
    /// allocate again. A bad step or window clears `out`. At most 4096
    /// samples are written.
    pub fn fill_ahead(&self, window_m: f64, step_m: f64, out: &mut Vec<AheadPoint>) {
        out.clear();
        if !window_m.is_finite() || window_m < 0.0 || !step_m.is_finite() || step_m < 1.0e-3 {
            return;
        }
        let path = self.ride.path();
        let length = path.length_m();
        let wraps = path.wraps();
        let origin = self.ride.telemetry().lap_distance_m;
        let mut ahead = 0.0;
        loop {
            let raw = origin + ahead;
            let distance = match length {
                Some(len) if wraps && len > 0.0 => raw.rem_euclid(len),
                Some(len) => raw.clamp(0.0, len),
                None => raw.max(0.0),
            };
            out.push(AheadPoint {
                ahead_m: ahead,
                distance_m: distance,
                elevation_m: path.elevation_at(distance) as f32,
                grade_pct: path.grade_pct_at(distance) as f32,
            });
            if ahead >= window_m - 1.0e-9 || out.len() >= 4096 {
                break;
            }
            let mut next = ahead + step_m;
            if next > window_m {
                next = window_m;
            }
            if next <= ahead {
                break;
            }
            ahead = next;
        }
    }

    /// Take the toasts queued since the last drain.
    ///
    /// The queue keeps at most [`crate::EVENT_QUEUE_CAP`] events and drops
    /// the oldest when it is full.
    pub(in crate::session) fn push_dashboard_course(&self) {
        let profile = self.dashboard_profile();
        let mut dash = lock_dash(&self.dash);
        if dash.phase == crate::dash::DashboardRun::Running {
            if let Some(server) = dash.server.as_ref() {
                server.set_course(profile);
            } else {
                dash.pending_course = Some(profile);
                return;
            }
            dash.pending_course = None;
        } else {
            dash.pending_course = Some(profile);
        }
    }

    pub(in crate::session) fn rebuild_ride(&mut self) {
        self.cast_grades.clear();
        self.road_feel_lap_distance_m = None;
        let reversed = if matches!(self.choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.settings.course_reversed
        };
        if let Ok(road) = course_sel::build_road(&self.choice, reversed, &self.custom_routes) {
            self.endless_route = endless_route_from_road(&road);
            self.ride = ride_from_built(road, self.settings.rider_profile());
        }
    }
}
