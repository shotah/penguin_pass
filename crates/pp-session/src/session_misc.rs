#![allow(missing_docs)]

use super::*;

impl Session {
    pub(in crate::session) fn begin_host_reconnect(&mut self) {
        if self.join_target.is_none() {
            return;
        }
        if self.reconnect_deadline_s.is_none() {
            self.reconnect_deadline_s = Some(self.clock_s + 30.0);
            self.reconnect_next_s = self.clock_s;
        }
        self.reconnect_rider_id = self.room_rider_id();
        self.leave_room_internal(false);
    }

    pub(in crate::session) fn poll_room_reconnect(&mut self) {
        let Some(deadline) = self.reconnect_deadline_s else {
            return;
        };
        if self.clock_s < self.reconnect_next_s {
            return;
        }
        self.reconnect_next_s = self.clock_s + 5.0;
        if self.clock_s >= deadline {
            self.reconnect_deadline_s = None;
            if !self.solo_after_reconnect {
                self.events.push(RideEvent::RidingSolo);
                self.solo_after_reconnect = true;
            }
            return;
        }
        let Some(target) = self.join_target.clone() else {
            return;
        };
        if let Some(lobby) = self.lobby.as_mut() {
            lobby.leave();
            self.lobby_role = Some(LobbyRole::Join);
            lobby.join(target);
        }
    }

    pub(in crate::session) fn reconnect_expired(&self) -> bool {
        self.reconnect_deadline_s
            .is_some_and(|deadline| self.clock_s >= deadline)
    }

    pub(in crate::session) fn accept_welcome(&mut self) -> bool {
        let Some((payload, rules)) = self.room.as_ref().and_then(crate::room::Seat::welcome) else {
            return false;
        };
        let keep_id = self.reconnect_rider_id.or(self.join_previous_rider_id);
        if keep_id.is_some() && self.phase == RidePhase::Riding {
            self.apply_room_rules(&rules);
            self.room_course_fp = Some(payload.fingerprint);
            self.join_previous_rider_id = None;
            return true;
        }
        if !self.accept_payload(&payload) {
            return false;
        }
        self.apply_room_rules(&rules);
        true
    }

    pub(in crate::session) fn accept_payload(&mut self, payload: &pp_net::CoursePayload) -> bool {
        if self.guest_prefs.is_some()
            && self.room_course_fp == Some(payload.fingerprint)
            && payload.fingerprint != 0
        {
            return true;
        }
        let Some(course) = self.build_course_from_payload(payload) else {
            return false;
        };
        let choice = self.choice_from_offer(&payload.offer, &course);
        self.apply_host_course(choice, payload.reversed, course);
        self.room_course_fp = Some(payload.fingerprint);
        true
    }

    pub(in crate::session) fn build_course_from_payload(
        &self,
        payload: &pp_net::CoursePayload,
    ) -> Option<Course> {
        if let pp_net::CourseOffer::Generated {
            terrain,
            distance_km,
            seed,
        } = &payload.offer
        {
            let terrain = pp_routegen::TerrainPreset::parse(terrain)?;
            let choice = CourseChoice::generated_v1(terrain, *distance_km, *seed);
            if let Ok((_, fp)) = self.generated_wire(&choice)
                && fp == payload.fingerprint
            {
                return course_sel::build_course_dir(
                    &choice,
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
        }
        if let Some(choice) = builtin_course(&payload.offer) {
            let json = choice
                .route_id()
                .and_then(|id| route_json_for_id(id, &self.custom_routes))
                .unwrap_or_default();
            let local = pp_routegen::fingerprint(&json);
            if !json.is_empty() && local == payload.fingerprint {
                return course_sel::build_course_dir(
                    &choice,
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
            eprintln!(
                "pp-session: built-in course fingerprint {local:x} does not match the host {:x}",
                payload.fingerprint
            );
        }
        if let pp_net::CourseOffer::Custom { id } = &payload.offer {
            let json = route_json_for_id(id, &self.custom_routes).unwrap_or_default();
            if !json.is_empty() && pp_routegen::fingerprint(&json) == payload.fingerprint {
                return course_sel::build_course_dir(
                    &CourseChoice::json_route(id.clone()),
                    payload.reversed,
                    &self.custom_routes,
                )
                .ok();
            }
        }
        if payload.route_json.is_empty() {
            return None;
        }
        let parsed = <Course as std::str::FromStr>::from_str(&payload.route_json).ok()?;
        Some(if payload.reversed {
            parsed.reversed()
        } else {
            parsed
        })
    }

    pub(in crate::session) fn choice_from_offer(
        &self,
        offer: &pp_net::CourseOffer,
        _course: &Course,
    ) -> CourseChoice {
        match offer {
            pp_net::CourseOffer::PenguinPass => CourseChoice::json_route("penguin_pass"),
            pp_net::CourseOffer::LonelyRoad => CourseChoice::json_route("lonely_road"),
            pp_net::CourseOffer::Custom { id } => CourseChoice::json_route(id.clone()),
            pp_net::CourseOffer::Generated {
                terrain,
                distance_km,
                seed,
            } => {
                let terrain = pp_routegen::TerrainPreset::parse(terrain)
                    .unwrap_or(pp_routegen::TerrainPreset::Rolling);
                CourseChoice::generated_v1(terrain, *distance_km, *seed)
            }
        }
    }

    pub(in crate::session) fn apply_host_course(
        &mut self,
        choice: CourseChoice,
        reversed: bool,
        course: Course,
    ) {
        let name = if reversed {
            format!("{} (Reverse)", course.name())
        } else {
            course.name().to_owned()
        };
        if self.guest_prefs.is_some() {
            self.install_guest_course(course);
            self.choice = choice;
            self.events.push(RideEvent::RoomCourseInstalled { name });
        } else {
            self.settings.course_reversed = reversed;
            self.commit_course(course, choice);
            self.events.push(RideEvent::RoomCourseInstalled { name });
        }
    }

    pub(in crate::session) fn generated_wire(
        &self,
        choice: &CourseChoice,
    ) -> Result<(String, u64), String> {
        let spec = course_sel::route_spec_for_choice(choice)?;
        let route = pp_routegen::generate(&spec).map_err(|err| err.to_string())?;
        Ok((
            route.json().to_owned(),
            pp_routegen::fingerprint(route.json()),
        ))
    }

    pub(in crate::session) fn apply_shared_sky(&mut self, rules: &pp_net::Rules) {
        self.room_sky = Some((rules.time_of_day.clone(), rules.weather.clone()));
        if self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            self.settings.time_of_day = rules.time_of_day.clone();
            self.settings.weather = rules.weather.clone();
        }
    }

    pub(in crate::session) fn apply_room_rules(&mut self, rules: &pp_net::Rules) {
        self.apply_shared_sky(rules);
        if self.room.as_ref().is_some_and(crate::room::Seat::is_host) {
            let count = rules.bot_count;
            let choice = self.choice.clone();
            if let Some(course) = self.ride.course() {
                self.group
                    .sync_count(course, &choice, self.bot_config(count));
            }
        }
    }

    pub(in crate::session) fn note_room_results(&mut self, results: &pp_net::Results) {
        let local_id = self.room_rider_id();
        for row in &results.rows {
            if row.elapsed_ms.is_none() {
                continue;
            }
            if !self.room_finish_announced.insert(row.rider_id) {
                continue;
            }
            if local_id == Some(row.rider_id) {
                continue;
            }
            self.events.push(RideEvent::RiderFinished {
                name: row.name.clone(),
            });
        }
    }

    /// Player-visible reason when the local pick is Endless Road and together
    /// host or join would run before a wire payload exists.
    pub(in crate::session) const ENDLESS_TOGETHER_REFUSE: &'static str =
        "Endless Road is not available in multiplayer yet.";

    pub(in crate::session) fn endless_together_refuse_reason(&self) -> Option<&'static str> {
        if matches!(self.choice, CourseChoice::Endless { .. }) {
            Some(Self::ENDLESS_TOGETHER_REFUSE)
        } else {
            None
        }
    }

    /// Queue [`RideEvent::RoomRefused`] when the active course is Endless Road.
    pub(in crate::session) fn refuse_endless_together(&mut self) -> bool {
        if let Some(reason) = self.endless_together_refuse_reason() {
            self.events.push(RideEvent::RoomRefused {
                reason: reason.to_owned(),
            });
            true
        } else {
            false
        }
    }

    pub(in crate::session) fn room_rules(&self) -> pp_net::Rules {
        let course_arcade = self.ride.course().is_none_or(Course::arcade);
        let arcade_on = self.settings.arcade && course_arcade;
        pp_net::Rules {
            mode: pp_net::RideMode::Ride,
            laps: 0,
            bot_count: self.settings.bots_count,
            fish: arcade_on,
            powerups: arcade_on,
            trainers_only: false,
            time_of_day: self.settings.time_of_day.clone(),
            weather: self.settings.weather.clone(),
        }
    }

    pub(in crate::session) fn course_payload(&self) -> pp_net::CoursePayload {
        let reversed = self.ride.course().is_some_and(Course::is_reversed);
        let label = self.active_course_label();
        if let Some(id) = self.choice.route_id() {
            let json = route_json_for_id(id, &self.custom_routes).unwrap_or_default();
            return pp_net::CoursePayload {
                offer: offer_for_route_id(id),
                reversed,
                fingerprint: pp_routegen::fingerprint(&json),
                route_json: json,
                label,
            };
        }
        match &self.choice {
            CourseChoice::Endless { .. } => pp_net::CoursePayload {
                offer: pp_net::CourseOffer::Custom {
                    id: "endless_unsupported".to_owned(),
                },
                reversed: false,
                route_json: String::new(),
                fingerprint: 0,
                label,
            },
            CourseChoice::Generated {
                terrain,
                distance_km,
                seed,
                ..
            }
            | CourseChoice::Trail {
                terrain,
                distance_km,
                seed,
                ..
            } => {
                let (json, fingerprint) = self
                    .generated_wire(&self.choice)
                    .unwrap_or_else(|_| (String::new(), 0));
                pp_net::CoursePayload {
                    offer: pp_net::CourseOffer::Generated {
                        terrain: terrain.as_str().to_owned(),
                        distance_km: *distance_km,
                        seed: *seed,
                    },
                    reversed,
                    route_json: json,
                    fingerprint,
                    label,
                }
            }
            _ => pp_net::CoursePayload {
                offer: pp_net::CourseOffer::Custom { id: String::new() },
                reversed,
                route_json: String::new(),
                fingerprint: 0,
                label,
            },
        }
    }

    pub(in crate::session) fn local_identity(&self) -> pp_net::LocalIdentity {
        pp_net::LocalIdentity {
            name: self.public_name(),
            preset: self.settings.rider.clone(),
            kit: self.settings.kit.clone(),
            real_trainer: self.using_trainer,
        }
    }

    pub(in crate::session) fn hello(&self, previous_rider_id: Option<u8>) -> pp_net::Hello {
        let identity = self.local_identity();
        pp_net::Hello {
            build: env!("CARGO_PKG_VERSION").to_owned(),
            name: identity.name,
            preset: identity.preset,
            kit: identity.kit,
            real_trainer: identity.real_trainer,
            previous_rider_id,
        }
    }

    pub(in crate::session) fn public_name(&self) -> String {
        let name = self.settings.display_name.trim();
        if name.is_empty() {
            "Rider".to_owned()
        } else {
            name.to_owned()
        }
    }

    pub(in crate::session) fn peers_as_bots(&self, include_bots: bool) -> Vec<pp_bots::BotState> {
        let own = self.ride.telemetry().distance_m;
        let lap = self.ride.path().length_m().unwrap_or(0.0);
        let descs = self
            .room
            .as_ref()
            .map(crate::room::Seat::bot_descs)
            .unwrap_or_default();
        let mut out = Vec::new();
        for remote in self.room_peers() {
            let listed = descs.iter().find(|bot| bot.id == remote.rider_id);
            let is_bot = listed.is_some() || remote.rider_id > pp_net::MAX_RIDERS;
            if is_bot && !include_bots {
                continue;
            }
            let mut name = remote.name.clone();
            if name.is_empty()
                && let Some(bot) = listed
            {
                name = bot.name.clone();
            }
            let flags = pp_net::RiderFlags::unpack(remote.flags);
            out.push(pp_bots::BotState {
                id: if is_bot {
                    u32::from(remote.rider_id)
                } else {
                    REMOTE_HUMAN_ID | u32::from(remote.rider_id)
                },
                name,
                preset: remote.preset.clone(),
                kit: remote.kit.clone(),
                bike: "all-rounder".to_owned(),
                total_distance_m: crate::room::align_distance(remote.distance_m, own, lap),
                speed_mps: remote.speed_mps,
                power_w: f32::from(remote.power_w),
                cadence_rpm: remote.cadence_rpm,
                slot: remote.lane,
                standing: flags.standing,
                pace_wkg: if is_bot {
                    listed.and_then(|bot| bot.pace_wkg)
                } else {
                    None
                },
            });
        }
        out
    }

    pub(in crate::session) fn combined_draft(&self, player: &PlayerInput) -> f32 {
        let local = self.group.draft_factor(player);
        let lap = self.ride.path().length_m().unwrap_or(0.0);
        let mut remote = 1.0_f32;
        for view in self.room_peers() {
            let aligned =
                crate::room::align_distance(view.distance_m, player.total_distance_m, lap);
            let gap = aligned - player.total_distance_m;
            remote = remote.min(pp_bots::draft(gap, (view.lane - player.slot).abs()));
        }
        local.min(remote)
    }

    pub(in crate::session) fn powerup_active(&self) -> bool {
        self.effective_powerups()
            && self.play_state.modifiers() != pp_arcade::PhysicsModifiers::IDENTITY
    }

    pub(in crate::session) fn trainer_down(&self) -> bool {
        if !self.using_trainer {
            return false;
        }
        !self
            .trainer
            .as_ref()
            .is_some_and(|trainer| matches!(trainer.state(), ConnectionState::Connected))
    }

    pub(in crate::session) fn persist_ride_progress(&self) -> bool {
        !self.ride_virtual || self.track_simulated
    }

    pub(in crate::session) fn ride_strava_eligible(&self) -> bool {
        !self.ride_virtual && self.trainer_source_real
    }

    pub(in crate::session) fn note_ride_power_source(&mut self) {
        if !self.using_trainer {
            self.ride_virtual = true;
        }
    }

    pub(in crate::session) fn send_target_power(&mut self, watts: u16) -> bool {
        if self.using_trainer && !self.controlling_trainer() {
            return false;
        }
        let command = TrainerCommand::SetTargetPower { watts };
        if self.using_trainer {
            let Some(trainer) = self.trainer.as_mut() else {
                return false;
            };
            if !matches!(trainer.state(), ConnectionState::Connected) {
                return false;
            }
            let _ = trainer.send(command);
            return true;
        }
        let _ = self.sim.send(command);
        true
    }
}
