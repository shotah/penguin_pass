use super::imports::*;
use super::{PadSource, combined_pad_badge, link_word, pad_badge, pad_status};

impl super::Game {
    pub(crate) fn sync_rider_preset(&mut self) {
        let id = self.session().settings().rider.clone();
        let kit = self.session().settings().kit.clone();
        let bike = self.session().settings().bike.clone();
        if let Some(rider) = self.rider.as_mut() {
            let mut rider = rider.bind_mut();
            if rider.preset_id() != id {
                rider.set_preset(&id);
            }
            rider.set_kit(&kit);
            if rider.bike_id() != bike {
                rider.set_bike(&bike);
            }
        }
    }

    pub(crate) fn sync_pads(&mut self) {
        if self.pad_preview {
            let state = self.controllers.as_ref().map(|link| link.state());
            self.pad_badge = pad_badge(true, state.as_ref());
            let status = pp_view::menu::ControllerStatus {
                zwift: state.as_ref().map(link_word).unwrap_or_default(),
                openbike: String::new(),
            };
            if let Some(menu) = self.menu.as_mut() {
                menu.set_controller_status(status);
            }
            return;
        }
        let zwift_on = self.session().settings().zwift_controllers;
        let openbike_on = self.session().settings().openbikecontrol;
        let real = self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.mode == crate::launch::TrainerMode::Real);
        if zwift_on
            && real
            && self.controllers.is_none()
            && let Ok(mut link) = pp_controllers::spawn_ble_controllers()
        {
            link.connect_all();
            self.controllers = Some(link);
        }
        if real && openbike_on {
            self.openbike.start();
        }
        let mut zwift_dropped = false;
        let mut openbike_dropped = false;
        if (!zwift_on || !real)
            && let Some(mut link) = self.controllers.take()
        {
            link.disconnect();
            zwift_dropped = true;
        }
        if (!openbike_on || !real) && !self.openbike.is_idle() {
            openbike_dropped = self.openbike.stop();
        }
        if !real || (!zwift_on && !openbike_on) {
            self.clear_pad_holds();
        } else {
            if zwift_dropped {
                self.pads.clear_source(PadSource::Zwift);
            }
            if openbike_dropped {
                self.pads.clear_source(PadSource::OpenBike);
            }
        }
        let zwift_state = self.controllers.as_ref().map(|link| link.state());
        let openbike_state = self.openbike.state();
        self.pad_badge = combined_pad_badge(
            zwift_on,
            zwift_state.as_ref(),
            openbike_on,
            openbike_state.as_ref(),
            real,
        );
        let status = pad_status(
            zwift_on,
            zwift_state.as_ref(),
            openbike_on,
            openbike_state.as_ref(),
            real,
            self.openbike.battery_percent(),
        );
        if let Some(menu) = self.menu.as_mut() {
            menu.set_controller_status(status);
        }
    }

    pub(crate) fn note_device(&mut self, event: &Gd<InputEvent>) {
        if self.input_locked || event.is_echo() {
            return;
        }
        if event.clone().try_cast::<InputEventKey>().is_ok() {
            self.input_mode = pp_view::prompts::InputMode::Keyboard;
        } else if event.clone().try_cast::<InputEventJoypadButton>().is_ok() {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        } else if let Ok(motion) = event.clone().try_cast::<InputEventJoypadMotion>()
            && motion.get_axis_value().abs() >= 0.5
        {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        }
    }

    pub(crate) fn push_prompts(&mut self) {
        let play = self.session().play();
        let prompts = pp_view::prompts::ride_prompts(
            self.input_mode,
            play.powerup_held.is_some(),
            play.workout.is_some(),
        );
        if let Some(mut hud) = self.hud.clone() {
            hud.bind_mut().set_prompts(prompts);
        }
        let footer = pp_view::prompts::menu_footer(self.input_mode);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_footer(&footer);
        }
        if let Some(menu) = self.menu.as_mut() {
            menu.set_footer(&footer);
        }
    }

    pub(crate) fn poll_pads(&mut self) {
        let mut toasts = Vec::new();
        if let Some(link) = self.controllers.as_mut() {
            let events = link.drain_events();
            if !self.input_locked
                && events
                    .iter()
                    .any(|event| matches!(event, pp_controllers::ControllerEvent::Pressed { .. }))
            {
                self.input_mode = pp_view::prompts::InputMode::Zwift;
            }
            let skip_shift = pp_view::controllers::batch_has_paddle(&events);
            let context = self.pad_context(skip_shift);
            toasts.extend(events.iter().filter_map(|event| {
                if let pp_controllers::ControllerEvent::Connected { name, .. } = event {
                    return Some(format!("{name} connected"));
                }
                if let pp_controllers::ControllerEvent::Disconnected { name, .. } = event {
                    return Some(format!("{name} disconnected"));
                }
                None
            }));
            for event in &events {
                if let pp_controllers::ControllerEvent::Released { button, .. } = event {
                    self.pads.release_zwift(*button);
                    continue;
                }
                let Some(action) = pp_view::controllers::map_event_with_context(event, &context)
                else {
                    continue;
                };
                self.apply_pad(action, PadSource::Zwift);
            }
        }
        let events = self.openbike.drain_events();
        if !self.input_locked
            && events
                .iter()
                .any(|event| matches!(event, pp_controllers::OpenBikeEvent::Press { .. }))
        {
            self.input_mode = pp_view::prompts::InputMode::OpenBike;
        }
        let context = self.pad_context(false);
        let mut index = 0;
        while index < events.len() {
            match &events[index] {
                pp_controllers::OpenBikeEvent::Connected { name, .. } => {
                    toasts.push(format!("{name} connected"));
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Disconnected { name, .. } => {
                    toasts.push(format!("{name} disconnected"));
                    self.pads.clear_source(PadSource::OpenBike);
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Release { button_id, .. } => {
                    self.pads.release_openbike(*button_id);
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Press { id, .. } => {
                    let device = id.clone();
                    let mut pairs = Vec::new();
                    while index < events.len() {
                        match &events[index] {
                            pp_controllers::OpenBikeEvent::Press {
                                id,
                                button_id,
                                state,
                            } if id == &device => {
                                pairs.push((*button_id, *state));
                                index += 1;
                            }
                            _ => break,
                        }
                    }
                    self.apply_openbike_press(&device, &pairs, &context);
                }
                _ => index += 1,
            }
        }
        for text in toasts {
            if let Some(screens) = self.screens.as_mut() {
                screens.toast(&text, 3.0);
            }
        }
    }

    pub(crate) fn pad_context(&self, skip_shift: bool) -> pp_view::controllers::PadContext {
        let riding = self.shell.screen() == Screen::Riding;
        let play = self.session().play();
        pp_view::controllers::PadContext {
            riding,
            menu_open: !riding,
            workout: play.workout.is_some(),
            powerup_held: play.powerup_held.is_some(),
            virtual_shifting: self.session().virtual_shifting_available(),
            sim_rider: matches!(
                self.session().status().source,
                pp_session::ActiveSource::Simulated
            ),
            skip_shift,
        }
    }

    pub(crate) fn apply_openbike_press(
        &mut self,
        device: &str,
        pairs: &[(u8, u8)],
        context: &pp_view::controllers::PadContext,
    ) {
        let press = pp_view::controllers::ObcPress::new(pairs);
        if let Some(amount) = press.brake_amount() {
            self.pads.set_brake_amount(PadSource::OpenBike, amount);
        }
        if pairs
            .iter()
            .any(|(id, state)| *id == pp_controllers::ID_BRAKE && *state == 0x01)
        {
            self.pads.set_brake(PadSource::OpenBike, true);
        }
        if context.riding && !context.menu_open {
            self.apply_openbike_steer(press.steer_angle());
            self.apply_openbike_look(press.look_around());
        }
        let Some(action) = press.map(context) else {
            return;
        };
        if action == pp_view::controllers::PadAction::Brake {
            return;
        }
        let shift = match action {
            pp_view::controllers::PadAction::ShiftUp if context.virtual_shifting => Some(1),
            pp_view::controllers::PadAction::ShiftDown if context.virtual_shifting => Some(-1),
            _ => None,
        };
        if let Some(delta) = shift {
            if self.shift_virtual_gear(delta) {
                self.openbike.send_haptic(
                    device,
                    pp_controllers::HapticCommand {
                        pattern: pp_controllers::HAPTIC_SHORT,
                        duration: 0,
                        intensity: 0,
                    },
                );
            }
            return;
        }
        if let pp_view::controllers::PadAction::GearSet(gear) = action {
            if self.set_virtual_gear(gear) {
                self.openbike.send_haptic(
                    device,
                    pp_controllers::HapticCommand {
                        pattern: pp_controllers::HAPTIC_SHORT,
                        duration: 0,
                        intensity: 0,
                    },
                );
            }
            return;
        }
        self.apply_pad(action, PadSource::OpenBike);
    }

    pub(crate) fn apply_openbike_steer(&mut self, angle: Option<pp_controllers::SteerAngle>) {
        let Some(angle) = angle else {
            return;
        };
        let dir = match angle {
            pp_controllers::SteerAngle::Unavailable | pp_controllers::SteerAngle::NoOp => 0,
            pp_controllers::SteerAngle::Degrees(degrees) => {
                match pp_view::controllers::steer_lane(degrees) {
                    Some(pp_view::controllers::PadAction::LaneLeft) => -1,
                    Some(pp_view::controllers::PadAction::LaneRight) => 1,
                    _ => 0,
                }
            }
        };
        if dir != 0 && dir != self.pads.steer_dir(PadSource::OpenBike) {
            if dir < 0 {
                self.apply_pad(
                    pp_view::controllers::PadAction::LaneLeft,
                    PadSource::OpenBike,
                );
            } else {
                self.apply_pad(
                    pp_view::controllers::PadAction::LaneRight,
                    PadSource::OpenBike,
                );
            }
        }
        self.pads.set_steer_dir(PadSource::OpenBike, dir);
    }

    pub(crate) fn apply_openbike_look(&mut self, look: Option<pp_controllers::LookAround>) {
        let Some(look) = look else {
            return;
        };
        match look {
            pp_controllers::LookAround::Released => self.pads.set_look(PadSource::OpenBike, 0.0),
            pp_controllers::LookAround::NoOp => {}
            pp_controllers::LookAround::Amount(amount) => {
                self.pads.set_look(PadSource::OpenBike, amount);
            }
        }
    }

    pub(crate) fn clear_pad_holds(&mut self) {
        self.pads.clear();
    }

    pub(crate) fn shift_virtual_gear(&mut self, delta: i8) -> bool {
        let Some(gear) = self.session_mut().shift_virtual_gear(delta) else {
            return false;
        };
        self.note_virtual_gear(gear);
        true
    }

    pub(crate) fn set_virtual_gear(&mut self, gear: u8) -> bool {
        let Some(gear) = self.session_mut().set_virtual_gear(gear) else {
            return false;
        };
        self.note_virtual_gear(gear);
        true
    }

    pub(crate) fn note_virtual_gear(&mut self, gear: u8) {
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(&format!("Gear {gear} / 24"), 1.8);
        }
    }

    pub(crate) fn cycle_camera(&mut self) {
        self.camera_mode = self.camera_mode.next();
        if self.shell.screen() == Screen::Riding
            && let Some(screens) = self.screens.as_mut()
        {
            screens.toast(&format!("Camera: {}", self.camera_mode.label()), 1.8);
        }
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    pub(crate) fn apply_pad(&mut self, action: pp_view::controllers::PadAction, source: PadSource) {
        use pp_view::controllers::PadAction;
        match action {
            PadAction::LaneLeft => {
                self.lane.nudge(false);
                self.lane_moved = true;
            }
            PadAction::LaneRight => {
                self.lane.nudge(true);
                self.lane_moved = true;
            }
            PadAction::ShiftUp => {
                if self.session().virtual_shifting_available() {
                    self.shift_virtual_gear(1);
                } else {
                    self.pads.set_up(source, true);
                }
            }
            PadAction::ShiftDown => {
                if self.session().virtual_shifting_available() {
                    self.shift_virtual_gear(-1);
                } else {
                    self.pads.set_down(source, true);
                }
            }
            PadAction::PowerUp => self.pads.set_up(source, true),
            PadAction::PowerDown => self.pads.set_down(source, true),
            PadAction::Brake => self.pads.set_brake(source, true),
            PadAction::Camera => self.cycle_camera(),
            PadAction::NextTrack => self.skip_track(),
            PadAction::Pause => self.on_menu_key(),
            PadAction::MenuUp => self.shell_command(Command::Up, true),
            PadAction::MenuDown => self.shell_command(Command::Down, true),
            PadAction::MenuLeft => self.shell_command(Command::Left, true),
            PadAction::MenuRight => self.shell_command(Command::Right, true),
            PadAction::Accept => self.shell_command(Command::Accept, true),
            PadAction::Back => self.on_menu_key(),
            PadAction::Activate => self.activate_powerup(),
            PadAction::SkipWorkout => self.session_mut().skip_workout_step(),
            PadAction::WorkoutEasier => self.nudge_workout(-5),
            PadAction::WorkoutHarder => self.nudge_workout(5),
            PadAction::GearSet(gear) => {
                self.set_virtual_gear(gear);
            }
            PadAction::Screenshot => self.save_segment_screenshot("openbike"),
            PadAction::ToggleHud => self.hud_hidden = !self.hud_hidden,
        }
    }
}
