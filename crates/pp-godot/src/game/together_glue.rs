use super::imports::*;

impl super::Game {
    pub(crate) fn net_caps(&self) -> pp_view::together::NetCaps {
        let status = self.session().together();
        pp_view::together::NetCaps {
            steam: status.caps.steam,
            direct: status.caps.direct,
        }
    }

    pub(crate) fn open_together(&mut self) {
        let caps = self.net_caps();
        self.together = Some(Together::new(caps));
        self.together_page = Page::Hub;
        self.find_refresh_s = 0.0;
        self.last_together_feed = None;
        self.together_feed_s = 0.0;
        self.feed_together();
        self.together_view_dirty = true;
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn close_together(&mut self) {
        self.together = None;
        self.last_together_feed = None;
        self.together_feed_s = 0.0;
        self.together_view_dirty = false;
        if let Some(screens) = self.screens.as_mut() {
            screens.end_together();
        }
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    pub(crate) fn together_kits(&self) -> Vec<pp_view::menu::RiderOption> {
        crate::menu::kit_options(self.session())
    }

    pub(crate) fn feed_together(&mut self) {
        let kits = self.together_kits();
        let kit = self.session().settings().kit.clone();
        let feed = feed_from_status(&self.session().together(), &kits, &kit);
        if let Some(together) = self.together.as_mut() {
            together.set_friends(feed.friends);
            together.set_rides(feed.rides);
            if let Some(model) = feed.lobby {
                together.set_lobby(model);
            }
        }
    }

    pub(crate) fn sync_together(&mut self, dt: f64, status: &TogetherStatus) {
        if self.together.is_some() {
            let changed = self.last_together_feed.as_ref() != Some(status);
            self.together_feed_s += dt;
            let periodic = self.together_feed_s >= 0.5;
            if changed || periodic {
                if periodic {
                    self.together_feed_s = 0.0;
                }
                self.last_together_feed = Some(status.clone());
                self.feed_together();
                self.together_view_dirty = true;
            }
            let page = self.together.as_ref().map_or(Page::Hub, Together::page);
            if page == Page::Find {
                if self.together_page != Page::Find {
                    self.session_mut().together_refresh_list();
                    self.find_refresh_s = 0.0;
                }
                self.find_refresh_s += dt;
                if self.find_refresh_s >= 2.0 {
                    self.find_refresh_s = 0.0;
                    self.session_mut().together_refresh_list();
                }
            }
            if page == Page::Find && self.together_page != Page::Find {
                self.session_mut().together_refresh_list();
            }
            self.together_page = page;
        }
    }

    pub(crate) fn poll_together(&mut self, dt: f64) {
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
            self.together_command(command, true);
            return;
        }
        if let Some(command) = self.held_menu_step(dt) {
            self.together_command(command, false);
        }
    }

    pub(crate) fn together_command(&mut self, command: Command, fresh: bool) {
        let Some(mut together) = self.together.take() else {
            return;
        };
        let before = together.page();
        self.note_ui(command, fresh);
        let effect = together.handle(command);
        self.together = Some(together);
        if before == Page::Find && effect == TogetherEffect::None && command == Command::Accept {
            let page = self.together.as_ref().map_or(Page::Hub, Together::page);
            if page == Page::Find {
                self.session_mut().together_refresh_list();
            }
        }
        self.apply_together_effect(effect);
        self.feed_together();
        let together = self.session().together();
        self.last_together_feed = Some(together.clone());
        self.together_view_dirty = true;
        self.refresh_screens(&together);
    }

    pub(crate) fn apply_together_effect(&mut self, effect: TogetherEffect) {
        match effect {
            TogetherEffect::None => {}
            TogetherEffect::Close => self.close_together(),
            TogetherEffect::Host => {
                let caps = self.net_caps();
                let visibility = if caps.steam {
                    NetVisibility::Friends
                } else {
                    NetVisibility::Open
                };
                self.session_mut().together_host(visibility);
            }
            TogetherEffect::RideNow => self.net_ride_now(),
            TogetherEffect::JoinFriend(index) => {
                let status = self.session().together();
                if let Some(friend) = status.friends.get(index) {
                    self.session_mut()
                        .together_join(JoinTarget::Friend(friend.id));
                }
            }
            TogetherEffect::JoinListed(index) => {
                let status = self.session().together();
                if let Some(row) = status.ride_list.get(index) {
                    self.session_mut()
                        .together_join(JoinTarget::Lobby(row.lobby));
                }
            }
            TogetherEffect::JoinAddress(address) => {
                self.session_mut()
                    .together_join(JoinTarget::Address(address));
            }
            TogetherEffect::Start => self.session_mut().start_together(),
            TogetherEffect::Invite => {
                let status = self.session().together();
                if let Some(friend) = status.friends.first() {
                    self.session_mut().together_invite(friend.id);
                }
            }
            TogetherEffect::Leave => {
                self.session_mut().together_leave();
                self.close_together();
            }
            TogetherEffect::SetMode(mode) => {
                self.patch_lobby_rules(|model| {
                    model.mode = mode;
                });
            }
            TogetherEffect::SetVisibility(visibility) => {
                self.session_mut().together_set_visibility(visibility);
            }
            TogetherEffect::SetLaps(laps) => {
                self.patch_lobby_rules(|model| model.laps = laps);
            }
            TogetherEffect::SetBots(bots) => {
                self.patch_lobby_rules(|model| model.bots = bots);
            }
            TogetherEffect::SetFish(fish) => {
                self.patch_lobby_rules(|model| model.fish = fish);
            }
            TogetherEffect::SetPowerups(on) => {
                self.patch_lobby_rules(|model| model.powerups = on);
            }
            TogetherEffect::SetTrainersOnly(on) => {
                self.patch_lobby_rules(|model| model.trainers_only = on);
            }
            TogetherEffect::RemoveRider(index) => {
                let status = self.session().together();
                if let Some(rider) = status.riders.get(index)
                    && let Err(reason) = self.session_mut().together_kick(rider.rider_id)
                {
                    self.net_toast_err(&reason);
                }
            }
            TogetherEffect::SetJersey(id) => {
                let mut settings = self.session().settings().clone();
                settings.kit = id;
                self.session_mut().apply_settings(settings);
                self.sync_rider_preset();
                self.save_settings();
            }
        }
    }

    pub(crate) fn patch_lobby_rules(
        &mut self,
        edit: impl FnOnce(&mut pp_view::together::LobbyModel),
    ) {
        let base = self.session().together().rules;
        let kits = self.together_kits();
        let kit = self.session().settings().kit.clone();
        let Some(mut model) = feed_from_status(&self.session().together(), &kits, &kit).lobby
        else {
            return;
        };
        edit(&mut model);
        let rules = rules_from_lobby(&model, &base);
        if let Err(reason) = self.session_mut().together_set_rules(rules) {
            self.net_toast_err(&reason);
        }
    }

    pub(crate) fn net_ride_now(&mut self) {
        let status = self.session().together();
        if let Some(row) = status.ride_list.first() {
            self.session_mut()
                .together_join(JoinTarget::Lobby(row.lobby));
            return;
        }
        self.session_mut().together_host(NetVisibility::Open);
    }

    pub(crate) fn net_toast_err(&mut self, reason: &str) {
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(reason, 6.0);
        }
    }

    pub(crate) fn apply_net_boot(&mut self) {
        if self.net_boot_applied {
            return;
        }
        let Some(launch) = self.launch.clone() else {
            return;
        };
        if launch.launch_error.is_some() {
            self.net_boot_applied = true;
            return;
        }
        if launch.net_fake_riders.is_some()
            || launch.net_host_port.is_some()
            || launch.net_join.is_some()
            || launch.net_steam_lobby.is_some()
        {
            self.net_boot_applied = true;
        }
        if let Some(count) = launch.net_fake_riders {
            self.session_mut().host_fake_riders(count);
            self.open_together();
        }
        if launch.net_host_port.is_some() {
            self.session_mut().together_host(NetVisibility::Open);
            self.open_together();
        }
        if let Some(address) = launch.net_join {
            self.session_mut()
                .together_join(JoinTarget::Address(address));
            self.open_together();
        }
        if let Some(lobby) = launch.net_steam_lobby {
            self.session_mut().together_join(JoinTarget::Lobby(lobby));
            self.open_together();
        }
    }

    pub(crate) fn try_net_autostart(&mut self) {
        let Some(launch) = self.launch.as_ref() else {
            return;
        };
        if !launch.net_autostart {
            return;
        }
        let status = self.session().together();
        if status.ride_state != RideState::Gathering || !status.room_open {
            return;
        }
        if !status.hosting {
            return;
        }
        let ready = status.riders.len() > 1 || launch.net_fake_riders.is_some();
        if ready {
            self.session_mut().start_together();
        }
    }

    pub(crate) fn update_shared_countdown(&mut self, status: &TogetherStatus) {
        let text = status
            .start_in_s
            .and_then(|seconds| start_line_text(seconds as f32));
        if let Some(screens) = self.screens.as_mut() {
            screens.set_countdown_center(text.as_deref());
        }
        if status.ride_state == RideState::Riding {
            if self.together.is_some() {
                self.close_together();
            }
            if self.course_load.is_some() {
                self.flush_course_load_sync();
            }
            if self.shell.screen() == Screen::Title {
                self.shell.enter_ride_screen();
                self.keys.set_target_power(150.0);
                self.session_mut().set_sim_power(150);
                self.restore_power_hint();
            }
        }
    }

    pub(crate) fn maybe_print_net_line(&mut self, status: &TogetherStatus) {
        if !self.net_script_active {
            return;
        }
        let bot_ids: Vec<u32> = self
            .session()
            .play()
            .bots
            .iter()
            .map(|bot| bot.id)
            .collect();
        let peer_nearby = together::peers_drawn(&bot_ids) > 0;
        let mut snapshot = net_trace_snapshot(status, &bot_ids, peer_nearby);
        if let Some(launch) = self.launch.as_ref() {
            if launch.net_host_port.is_some() || launch.net_fake_riders.is_some() {
                snapshot.role = together::NetRole::Host;
            } else if launch.net_join.is_some() {
                snapshot.role = together::NetRole::Guest;
            }
        }
        let changed = self
            .last_net_trace
            .as_ref()
            .is_none_or(|last| last != &snapshot);
        if !changed {
            return;
        }
        self.last_net_trace = Some(snapshot.clone());
        godot_print!("{}", net_status_line(&snapshot));
    }
    pub(crate) fn note_summary_results(&mut self, status: &TogetherStatus) {
        if status.results.is_empty() {
            return;
        }
        let lines = together::ordered_result_lines(&together::race_entries(&status.results));
        if lines != self.last_summary_results {
            self.last_summary_results = lines.clone();
            self.shell.set_summary_results(lines);
        }
    }

    pub(crate) fn refresh_net_rider_rows(&mut self) {
        let telemetry = self.session().telemetry();
        let lap_m = self.session().path().length_m().unwrap_or(0.0);
        let peers: Vec<together::PeerSample> = self
            .session()
            .room_peers()
            .iter()
            .map(|peer| together::PeerSample {
                name: peer.name.clone(),
                distance_m: peer.distance_m,
                stale: peer.stale,
                power_w: None,
                bot: false,
            })
            .collect();
        let gaps = together::roster_gap_lines(telemetry.distance_m, lap_m, &peers);
        let rows = together::pause_roster_rows(&gaps)
            .into_iter()
            .map(|row| pp_view::shell::ShellRow {
                label: row.label,
                detail: row.detail,
                header: false,
                disclosure: None,
                indent: false,
            })
            .collect();
        self.shell.set_net_riders(rows);
    }
}
