use super::imports::*;

impl super::Game {
    pub(crate) fn poll_menu(&mut self, dt: f64) {
        let input = Input::singleton();
        let pressed = if input.is_action_just_pressed("menu_accept") {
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
        if let Some(command) = pressed {
            self.menu_command(command, true);
        } else if let Some(command) = self.held_menu_step(dt) {
            self.menu_command(command, false);
        }
    }

    pub(crate) fn held_menu_step(&mut self, dt: f64) -> Option<Command> {
        let input = Input::singleton();
        let held = if input.is_action_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        let Some(command) = held else {
            self.menu_hold.poll(dt, false);
            return None;
        };
        self.menu_hold.poll(dt, true).then_some(command)
    }

    pub(crate) fn restore_power_hint(&mut self) {
        if let Some(hud) = self.hud.as_mut() {
            hud.bind_mut().restore_power_hint();
        }
    }
    pub(crate) fn stop_pointer_click(&mut self) {
        if let Some(mut viewport) = self.base().get_viewport() {
            if let Some(mut hovered) = viewport.gui_get_hovered_control() {
                hovered.accept_event();
            } else {
                viewport.set_input_as_handled();
            }
        }
    }

    pub(crate) fn menu_command(&mut self, command: Command, fresh: bool) {
        self.note_ui(command, fresh);
        let path = self.settings_path().clone();
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        let effect = menu.handle(command, self.session_mut(), &path);
        self.menu = Some(menu);
        if effect == Effect::Quit {
            self.request_quit();
        }
        if effect == Effect::Restarted {
            let telemetry = self.session().telemetry();
            let together = self.session().together();
            self.present(&telemetry, 0.0, &together);
        }
        if effect == Effect::ChooseMusicFolder {
            self.open_music_dialog();
        }
        if effect == Effect::OpenRides {
            self.open_rides_folder();
        }
        self.apply_music_settings();
    }

    pub(crate) fn activate_powerup(&mut self) {
        if self.shell.screen() != Screen::Riding {
            return;
        }
        self.session_mut().activate_powerup();
    }

    pub(crate) fn open_rides_folder(&mut self) {
        let dir = self.session().rides_dir();
        if let Err(err) = std::fs::create_dir_all(&dir) {
            godot_error!("Penguin Pass: could not create the rides folder: {err}");
            return;
        }
        let path = dir.display().to_string();
        let error = godot::classes::Os::singleton().shell_open(&GString::from(path.as_str()));
        if error != godot::global::Error::OK {
            godot_error!("Penguin Pass: could not open the rides folder");
        }
    }

    pub(crate) fn save_settings(&mut self) {
        let path = self.settings_path().clone();
        if let Err(err) = self.session().settings().save(&path) {
            godot_error!("Penguin Pass: could not save settings: {err}");
        }
    }

    pub(crate) fn hud_mut(&mut self, read: impl FnOnce(&mut Hud) -> GString) -> GString {
        match self.hud.as_mut() {
            Some(hud) => read(&mut hud.bind_mut()),
            None => GString::new(),
        }
    }
}
