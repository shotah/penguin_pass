//! Headless menu-shot helpers on [`super::Game`].

use godot::prelude::*;
use pp_session::{RideState, ShotLobby};
use pp_view::shell::{Screen, ShellNet, pause_rows};

use super::adapters::menu_snapshot;

impl super::Game {
    pub(crate) fn install_shot_lobby(&mut self) {
        self.session_mut()
            .set_lobby(Some(Box::new(ShotLobby::menu_shots())));
        let together = self.session().together();
        self.last_together_feed = None;
        self.feed_together();
        self.refresh_screens(&together);
    }

    pub(crate) fn prepare_group_ride_for_shot(&mut self, count: i64) {
        let count = count.clamp(0, 15) as u8;
        self.session_mut().host_fake_riders(count);
        for _ in 0..400 {
            self.debug_frame(0.05);
            let status = self.session().together();
            if status.riders.len() > usize::from(count) && status.room_open {
                break;
            }
        }
        self.session_mut().start_together();
        for _ in 0..400 {
            self.debug_frame(0.05);
            let status = self.session().together();
            if status.ride_state == RideState::Riding && self.shell.screen() == Screen::Riding {
                break;
            }
        }
    }

    pub(crate) fn shell_rows_for_script(&mut self) -> Vec<String> {
        if self.shell.screen() == Screen::NetRiders {
            self.refresh_net_rider_rows();
        }
        self.shell_row_labels()
    }

    pub(crate) fn focus_shell_row_for_script(&mut self, label: &str) {
        let together = self.session().together();
        self.refresh_screens(&together);
        if self.shell.screen() == Screen::NetRiders {
            self.refresh_net_rider_rows();
        }
        let rows = self.shell_row_labels();
        let Some(index) = rows.iter().position(|row| row == label) else {
            godot_error!("shell row missing: {label} rows={rows:?}");
            return;
        };
        match self.shell.screen() {
            Screen::Pause => self.shell.set_pause_index(index),
            Screen::NetRiders => self.shell.set_net_riders_index(index),
            Screen::Course => self.shell.hover(index),
            _ => {}
        }
        let together = self.session().together();
        self.refresh_screens(&together);
    }
    pub(crate) fn debug_frame(&mut self, dt: f64) {
        let telemetry = self.step_ride(dt);
        let together = self.session().together();
        self.sync_together(dt, &together);
        self.update_shared_countdown(&together);
        self.present(&telemetry, dt, &together);
        self.refresh_screens(&together);
    }

    fn shell_row_labels(&mut self) -> Vec<String> {
        let snap = menu_snapshot(self.session());
        let net = ShellNet {
            in_group: snap.in_group,
            steam_invites: snap.steam_invites,
        };
        let trainer = self
            .session()
            .connection()
            .trainer_name
            .clone()
            .unwrap_or_else(|| "Not paired".to_owned());
        let heart = self
            .session()
            .heart_rate_name()
            .unwrap_or_else(|| "Not paired".to_owned());
        match self.shell.screen() {
            Screen::Pause => pause_rows(&trainer, &heart, &net, self.shell.workout_active())
                .into_iter()
                .map(|row| row.label)
                .collect(),
            Screen::NetRiders => self
                .shell
                .net_riders_rows()
                .iter()
                .map(|row| row.label.clone())
                .collect(),
            Screen::Course => {
                let cards = self.course_cards();
                let course_label = self.session().active_course_label_with_direction();
                self.shell
                    .view(&course_label, &trainer, "", &cards, "", &heart)
                    .rows
                    .into_iter()
                    .map(|row| row.label)
                    .collect()
            }
            _ => Vec::new(),
        }
    }
}
