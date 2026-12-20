//! Controller events mapped onto the ride and the menus.
//!
//! Zwift buttons and OpenBikeControl IDs both become a [`PadControl`], then
//! [`map_control`] is the one table. A paddle sample and the shift button it
//! also produces must not both change power. The caller passes whether this
//! batch already used a paddle.

use pp_controllers::{
    Button, ControllerEvent, GearSelect, ID_BACK, ID_BRAKE, ID_CAMERA, ID_DECREASE_DIFFICULTY,
    ID_DOWN, ID_GEAR_SET, ID_HOME, ID_HUD_TOGGLE, ID_INCREASE_DIFFICULTY, ID_LEFT, ID_LOOK_AROUND,
    ID_MENU, ID_PAUSE, ID_POWER_UP_1, ID_POWER_UP_3, ID_RESUME, ID_RIGHT, ID_SCREENSHOT, ID_SELECT,
    ID_SHIFT_DOWN, ID_SHIFT_UP, ID_SKIP_INTERVAL, ID_STEER_ANGLE, ID_STEER_LEFT, ID_STEER_RIGHT,
    ID_TAKE_A_BREAK, ID_UP, LookAround, PaddleAxis, RIDE_PADDLE_PRESS, Side, SteerAngle,
    decode_brake, decode_gear_set, decode_look, decode_steer,
};

/// Degrees around centre that analog steer treats as no lane change.
pub const STEER_DEAD_ZONE_DEG: f32 = 5.0;

/// Ride and menu flags the shared table reads.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct PadContext {
    /// True while the ride screen is showing.
    pub riding: bool,
    /// True while a menu, pause, or settings overlay is open.
    pub menu_open: bool,
    /// True while a structured workout is running.
    pub workout: bool,
    /// True while a power-up is held.
    pub powerup_held: bool,
    /// True when the trainer exposes virtual gears.
    pub virtual_shifting: bool,
    /// True when the ride is the keyboard / simulated rider.
    pub sim_rider: bool,
    /// True when this Zwift batch already applied a paddle.
    pub skip_shift: bool,
}

impl PadContext {
    fn menus(self) -> bool {
        self.menu_open || !self.riding
    }
}

/// Semantic control both radios convert into before [`map_control`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PadControl {
    ShiftUp,
    ShiftDown,
    PowerUp,
    PowerDown,
    LaneLeft,
    LaneRight,
    Brake,
    Camera,
    NextTrack,
    Pause,
    MenuUp,
    MenuDown,
    MenuLeft,
    MenuRight,
    Accept,
    Back,
    Activate,
    SkipWorkout,
    WorkoutEasier,
    WorkoutHarder,
}

/// What the game should do with one event.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PadAction {
    /// One slot toward the centre line.
    LaneLeft,
    /// One slot toward the edge line.
    LaneRight,
    /// Simulated power up, or a repeat while held.
    PowerUp,
    /// Simulated power down, or a repeat while held.
    PowerDown,
    /// Virtual gear up on a Zwift `0xFC82` trainer.
    ShiftUp,
    /// Virtual gear down on a Zwift `0xFC82` trainer.
    ShiftDown,
    /// Cycle chase, handlebars, drone, and helicopter cameras.
    Camera,
    /// Next music track.
    NextTrack,
    /// Open or close the pause menu.
    Pause,
    /// Menu highlight up.
    MenuUp,
    /// Menu highlight down.
    MenuDown,
    /// Menu highlight left.
    MenuLeft,
    /// Menu highlight right.
    MenuRight,
    /// Confirm the highlighted row.
    Accept,
    /// Leave the current menu.
    Back,
    /// Use the held powerup.
    Activate,
    /// Hold the bike brake.
    Brake,
    /// Skip the current workout step.
    SkipWorkout,
    /// Nudge workout intensity down.
    WorkoutEasier,
    /// Nudge workout intensity up.
    WorkoutHarder,
    /// Absolute virtual gear from OpenBikeControl Gear Set.
    GearSet(u8),
    /// Write a PNG through the existing screenshot path.
    Screenshot,
    /// Flip the ride HUD visibility `present` already uses.
    ToggleHud,
}

/// One OpenBikeControl `(id, state)` pair.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ObcButton {
    /// Protocol button ID.
    pub id: u8,
    /// `0x00` released, `0x01` pressed, `0x02`–`0xFF` analog.
    pub state: u8,
}

impl ObcButton {
    /// Semantic control for this ID in `context`, or none when the ID is
    /// ignored or the button is released.
    #[must_use]
    pub fn control(self, context: &PadContext) -> Option<PadControl> {
        if self.state == 0 {
            return None;
        }
        obc_id_control(self.id, context)
    }
}

/// One OpenBikeControl press, which may carry several IDs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ObcPress<'a> {
    pairs: &'a [(u8, u8)],
}

impl<'a> ObcPress<'a> {
    #[must_use]
    pub fn new(pairs: &'a [(u8, u8)]) -> Self {
        Self { pairs }
    }

    /// Pick one ID by context priority, convert it, then run [`map_control`].
    #[must_use]
    pub fn map(self, context: &PadContext) -> Option<PadAction> {
        let button = self.pick(context)?;
        if button.id == ID_GEAR_SET {
            return gear_set_action(button.state, context);
        }
        if button.id == ID_SCREENSHOT && context.riding && !context.menus() {
            return Some(PadAction::Screenshot);
        }
        if button.id == ID_HUD_TOGGLE && context.riding && !context.menus() {
            return Some(PadAction::ToggleHud);
        }
        let control = button.control(context)?;
        map_control(&control, context)
    }

    /// Analog or digital brake from [`ID_BRAKE`] in this press, if present.
    #[must_use]
    pub fn brake_amount(self) -> Option<f32> {
        self.pairs
            .iter()
            .find(|(id, _)| *id == ID_BRAKE)
            .map(|(_, state)| brake_amount(*state))
    }

    /// Analog steer sample from [`ID_STEER_ANGLE`] in this press, if present.
    #[must_use]
    pub fn steer_angle(self) -> Option<SteerAngle> {
        self.pairs
            .iter()
            .find(|(id, _)| *id == ID_STEER_ANGLE)
            .map(|(_, state)| decode_steer(*state))
    }

    /// Analog look sample from [`ID_LOOK_AROUND`] in this press, if present.
    #[must_use]
    pub fn look_around(self) -> Option<LookAround> {
        self.pairs
            .iter()
            .find(|(id, _)| *id == ID_LOOK_AROUND)
            .map(|(_, state)| decode_look(*state))
    }

    fn pick(self, context: &PadContext) -> Option<ObcButton> {
        let angle_available = self
            .pairs
            .iter()
            .any(|(id, state)| *id == ID_STEER_ANGLE && *state != 0);
        self.pairs
            .iter()
            .copied()
            .filter(|(id, state)| {
                if *state == 0 {
                    return false;
                }
                if angle_available && matches!(*id, ID_STEER_LEFT | ID_STEER_RIGHT) {
                    return false;
                }
                true
            })
            .filter_map(|(id, state)| obc_rank(id, context).map(|rank| (rank, id, state)))
            .min_by_key(|(rank, _, _)| *rank)
            .map(|(_, id, state)| ObcButton { id, state })
    }
}

/// Map one semantic control through the shared riding / menu table.
#[must_use]
pub fn map_control(control: &PadControl, context: &PadContext) -> Option<PadAction> {
    if context.menus() {
        map_menu_control(*control, context)
    } else {
        map_riding_control(*control)
    }
}

/// Map one Zwift controller event with a full [`PadContext`].
#[must_use]
pub fn map_event_with_context(event: &ControllerEvent, context: &PadContext) -> Option<PadAction> {
    match event {
        ControllerEvent::Pressed { button, .. } => {
            if context.skip_shift && is_shift(*button) {
                return None;
            }
            let control = zwift_control(*button, context)?;
            map_control(&control, context)
        }
        ControllerEvent::Paddle {
            side, axis, raw, ..
        } => {
            if !context.riding || *axis != PaddleAxis::Lateral || raw.abs() < RIDE_PADDLE_PRESS {
                return None;
            }
            let control = if *side == Side::Right {
                PadControl::ShiftUp
            } else {
                PadControl::ShiftDown
            };
            map_control(&control, context)
        }
        _ => None,
    }
}

/// True when `events` already contains a paddle pull that changes power.
#[must_use]
pub fn batch_has_paddle(events: &[ControllerEvent]) -> bool {
    events.iter().any(|event| {
        matches!(
            event,
            ControllerEvent::Paddle {
                axis: PaddleAxis::Lateral,
                raw,
                ..
            } if raw.abs() >= RIDE_PADDLE_PRESS
        )
    })
}

/// Analog brake from OpenBikeControl [`ID_BRAKE`] state, `0.0..=1.0`.
///
/// The scale lives in [`decode_brake`].
#[must_use]
pub fn brake_amount(state: u8) -> f32 {
    decode_brake(state)
}

/// Lane nudge from analog steer degrees, or none inside the dead zone.
#[must_use]
pub fn steer_lane(degrees: f32) -> Option<PadAction> {
    if degrees > STEER_DEAD_ZONE_DEG {
        Some(PadAction::LaneRight)
    } else if degrees < -STEER_DEAD_ZONE_DEG {
        Some(PadAction::LaneLeft)
    } else {
        None
    }
}

fn gear_set_action(state: u8, context: &PadContext) -> Option<PadAction> {
    if !context.riding || context.menus() || !context.virtual_shifting {
        return None;
    }
    match decode_gear_set(state) {
        GearSelect::Index(gear) => Some(PadAction::GearSet(gear)),
        GearSelect::NoChange => None,
    }
}

fn is_shift(button: Button) -> bool {
    matches!(
        button,
        Button::ShiftUp
            | Button::ShiftDown
            | Button::ShiftUpLeft
            | Button::ShiftDownLeft
            | Button::ShiftUpRight
            | Button::ShiftDownRight
            | Button::PowerUpLeft
            | Button::PowerUpRight
            | Button::Plus
            | Button::Minus
    )
}

fn zwift_control(button: Button, context: &PadContext) -> Option<PadControl> {
    if context.riding && !context.menu_open {
        return Some(match button {
            Button::Left => PadControl::LaneLeft,
            Button::Right => PadControl::LaneRight,
            Button::Up => PadControl::PowerUp,
            Button::Down => PadControl::PowerDown,
            Button::Y => PadControl::Camera,
            Button::Z => PadControl::NextTrack,
            Button::OnOff | Button::OnOffLeft | Button::OnOffRight => PadControl::Pause,
            Button::Plus
            | Button::ShiftUp
            | Button::ShiftUpRight
            | Button::ShiftDownRight
            | Button::PowerUpRight => PadControl::ShiftUp,
            Button::Minus
            | Button::ShiftDown
            | Button::ShiftDownLeft
            | Button::ShiftUpLeft
            | Button::PowerUpLeft => PadControl::ShiftDown,
            Button::A => PadControl::Activate,
            Button::B => PadControl::Brake,
        });
    }
    Some(match button {
        Button::Up => PadControl::MenuUp,
        Button::Down => PadControl::MenuDown,
        Button::Left => PadControl::MenuLeft,
        Button::Right => PadControl::MenuRight,
        Button::A => PadControl::Accept,
        Button::B => PadControl::Back,
        _ => return None,
    })
}

fn map_riding_control(control: PadControl) -> Option<PadAction> {
    Some(match control {
        PadControl::LaneLeft => PadAction::LaneLeft,
        PadControl::LaneRight => PadAction::LaneRight,
        PadControl::PowerUp => PadAction::PowerUp,
        PadControl::PowerDown => PadAction::PowerDown,
        PadControl::ShiftUp => PadAction::ShiftUp,
        PadControl::ShiftDown => PadAction::ShiftDown,
        PadControl::Camera => PadAction::Camera,
        PadControl::NextTrack => PadAction::NextTrack,
        PadControl::Pause => PadAction::Pause,
        PadControl::Activate => PadAction::Activate,
        PadControl::Brake => PadAction::Brake,
        PadControl::SkipWorkout => PadAction::SkipWorkout,
        PadControl::WorkoutEasier => PadAction::WorkoutEasier,
        PadControl::WorkoutHarder => PadAction::WorkoutHarder,
        PadControl::MenuUp
        | PadControl::MenuDown
        | PadControl::MenuLeft
        | PadControl::MenuRight
        | PadControl::Accept
        | PadControl::Back => return None,
    })
}

fn map_menu_control(control: PadControl, context: &PadContext) -> Option<PadAction> {
    Some(match control {
        PadControl::MenuUp
        | PadControl::ShiftUp
        | PadControl::PowerUp
        | PadControl::WorkoutHarder => PadAction::MenuUp,
        PadControl::MenuDown
        | PadControl::ShiftDown
        | PadControl::PowerDown
        | PadControl::WorkoutEasier => PadAction::MenuDown,
        PadControl::MenuLeft | PadControl::LaneLeft => PadAction::MenuLeft,
        PadControl::MenuRight | PadControl::LaneRight => PadAction::MenuRight,
        PadControl::Accept | PadControl::Activate => PadAction::Accept,
        PadControl::Back => PadAction::Back,
        PadControl::Pause => PadAction::Pause,
        PadControl::SkipWorkout if context.workout => PadAction::SkipWorkout,
        PadControl::SkipWorkout
        | PadControl::Brake
        | PadControl::Camera
        | PadControl::NextTrack => return None,
    })
}

fn obc_id_control(id: u8, context: &PadContext) -> Option<PadControl> {
    if context.menus() {
        return obc_menu_control(id, context);
    }
    obc_riding_control(id, context)
}

fn obc_riding_control(id: u8, context: &PadContext) -> Option<PadControl> {
    match id {
        ID_SHIFT_UP => obc_shift_up(context),
        ID_SHIFT_DOWN => obc_shift_down(context),
        ID_UP => obc_up(context),
        ID_DOWN => obc_down(context),
        ID_LEFT | ID_STEER_LEFT => Some(PadControl::LaneLeft),
        ID_RIGHT | ID_STEER_RIGHT => Some(PadControl::LaneRight),
        ID_SELECT if context.powerup_held => Some(PadControl::Activate),
        ID_MENU | ID_HOME | ID_PAUSE | ID_TAKE_A_BREAK => Some(PadControl::Pause),
        ID_BRAKE => Some(PadControl::Brake),
        ID_INCREASE_DIFFICULTY if context.workout => Some(PadControl::WorkoutHarder),
        ID_INCREASE_DIFFICULTY if context.sim_rider => Some(PadControl::PowerUp),
        ID_DECREASE_DIFFICULTY if context.workout => Some(PadControl::WorkoutEasier),
        ID_DECREASE_DIFFICULTY if context.sim_rider => Some(PadControl::PowerDown),
        ID_SKIP_INTERVAL if context.workout => Some(PadControl::SkipWorkout),
        ID_RESUME => None,
        ID_CAMERA => Some(PadControl::Camera),
        ID_POWER_UP_1..=ID_POWER_UP_3 => Some(PadControl::Activate),
        // Look around, screenshot, HUD toggle, and gear set are applied from
        // the press itself. No-op IDs stay ignored.
        _ => None,
    }
}

fn obc_menu_control(id: u8, context: &PadContext) -> Option<PadControl> {
    match id {
        ID_SHIFT_UP | ID_UP | ID_INCREASE_DIFFICULTY => Some(PadControl::MenuUp),
        ID_SHIFT_DOWN | ID_DOWN | ID_DECREASE_DIFFICULTY => Some(PadControl::MenuDown),
        ID_LEFT | ID_STEER_LEFT => Some(PadControl::MenuLeft),
        ID_RIGHT | ID_STEER_RIGHT => Some(PadControl::MenuRight),
        ID_SELECT => Some(PadControl::Accept),
        ID_BACK => Some(PadControl::Back),
        ID_MENU | ID_HOME | ID_PAUSE | ID_RESUME | ID_TAKE_A_BREAK => Some(PadControl::Pause),
        ID_SKIP_INTERVAL if context.workout => Some(PadControl::SkipWorkout),
        _ => None,
    }
}

fn obc_shift_up(context: &PadContext) -> Option<PadControl> {
    if context.virtual_shifting {
        Some(PadControl::ShiftUp)
    } else if context.sim_rider {
        Some(PadControl::PowerUp)
    } else if context.workout {
        Some(PadControl::WorkoutHarder)
    } else {
        None
    }
}

fn obc_shift_down(context: &PadContext) -> Option<PadControl> {
    if context.virtual_shifting {
        Some(PadControl::ShiftDown)
    } else if context.sim_rider {
        Some(PadControl::PowerDown)
    } else if context.workout {
        Some(PadControl::WorkoutEasier)
    } else {
        None
    }
}

fn obc_up(context: &PadContext) -> Option<PadControl> {
    if context.sim_rider {
        Some(PadControl::PowerUp)
    } else if context.workout {
        Some(PadControl::WorkoutHarder)
    } else {
        None
    }
}

fn obc_down(context: &PadContext) -> Option<PadControl> {
    if context.sim_rider {
        Some(PadControl::PowerDown)
    } else if context.workout {
        Some(PadControl::WorkoutEasier)
    } else {
        None
    }
}

/// Lower rank wins when one press carries several IDs.
fn obc_rank(id: u8, context: &PadContext) -> Option<u8> {
    if matches!(id, ID_STEER_ANGLE | ID_LOOK_AROUND) {
        return None;
    }
    if context.menus() {
        return match id {
            ID_SELECT => Some(0),
            ID_BACK => Some(1),
            ID_UP | ID_SHIFT_UP | ID_INCREASE_DIFFICULTY => Some(2),
            ID_DOWN | ID_SHIFT_DOWN | ID_DECREASE_DIFFICULTY => Some(3),
            ID_LEFT | ID_STEER_LEFT => Some(4),
            ID_RIGHT | ID_STEER_RIGHT => Some(5),
            ID_MENU | ID_HOME => Some(6),
            ID_PAUSE | ID_RESUME | ID_TAKE_A_BREAK => Some(7),
            ID_SKIP_INTERVAL if context.workout => Some(8),
            _ => None,
        };
    }
    if context.virtual_shifting && matches!(id, ID_SHIFT_UP | ID_SHIFT_DOWN | ID_GEAR_SET) {
        return Some(0);
    }
    if context.workout && matches!(id, ID_INCREASE_DIFFICULTY..=ID_RESUME) {
        return Some(10);
    }
    if context.sim_rider && matches!(id, ID_INCREASE_DIFFICULTY | ID_DECREASE_DIFFICULTY) {
        return Some(20);
    }
    match id {
        ID_LEFT | ID_RIGHT | ID_STEER_LEFT | ID_STEER_RIGHT => Some(30),
        ID_BRAKE => Some(31),
        ID_CAMERA => Some(32),
        ID_SELECT | ID_POWER_UP_1..=ID_POWER_UP_3 => Some(33),
        ID_SCREENSHOT => Some(34),
        ID_HUD_TOGGLE => Some(35),
        ID_SHIFT_UP | ID_SHIFT_DOWN | ID_UP | ID_DOWN | ID_MENU | ID_HOME | ID_PAUSE
        | ID_TAKE_A_BREAK => Some(40),
        ID_INCREASE_DIFFICULTY..=ID_SKIP_INTERVAL => Some(41),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_controllers::ControllerEvent;

    fn press(button: Button) -> ControllerEvent {
        ControllerEvent::Pressed {
            id: "AA".to_owned(),
            side: Some(Side::Left),
            button,
        }
    }

    fn riding() -> PadContext {
        PadContext {
            riding: true,
            ..PadContext::default()
        }
    }

    fn menu() -> PadContext {
        PadContext {
            menu_open: true,
            ..PadContext::default()
        }
    }

    fn map_obc(id: u8, context: &PadContext) -> Option<PadAction> {
        ObcPress::new(&[(id, 0x01)]).map(context)
    }

    #[test]
    fn riding_and_menus_use_the_pad_differently() {
        assert_eq!(
            map_event_with_context(&press(Button::Left), &riding()),
            Some(PadAction::LaneLeft)
        );
        assert_eq!(
            map_event_with_context(&press(Button::Left), &menu()),
            Some(PadAction::MenuLeft)
        );
        assert_eq!(
            map_event_with_context(&press(Button::Y), &riding()),
            Some(PadAction::Camera)
        );
        assert_eq!(map_event_with_context(&press(Button::Y), &menu()), None);
        assert_eq!(
            map_event_with_context(&press(Button::A), &menu()),
            Some(PadAction::Accept)
        );
        assert_eq!(
            map_event_with_context(&press(Button::A), &riding()),
            Some(PadAction::Activate)
        );
        assert_eq!(
            map_event_with_context(&press(Button::OnOff), &riding()),
            Some(PadAction::Pause)
        );
        assert_eq!(
            map_event_with_context(&press(Button::B), &riding()),
            Some(PadAction::Brake)
        );
        assert_eq!(
            map_event_with_context(&press(Button::B), &menu()),
            Some(PadAction::Back)
        );
    }

    #[test]
    fn a_paddle_suppresses_the_shift_button() {
        let paddle = ControllerEvent::Paddle {
            id: "AA".to_owned(),
            side: Side::Right,
            axis: PaddleAxis::Lateral,
            raw: RIDE_PADDLE_PRESS,
        };
        let batch = [paddle.clone(), press(Button::ShiftUp)];
        assert!(batch_has_paddle(&batch));
        assert_eq!(
            map_event_with_context(&paddle, &riding()),
            Some(PadAction::ShiftUp)
        );
        let mut skip = riding();
        skip.skip_shift = true;
        assert_eq!(map_event_with_context(&press(Button::ShiftUp), &skip), None);
        assert_eq!(
            map_event_with_context(&press(Button::ShiftUp), &riding()),
            Some(PadAction::ShiftUp)
        );
        assert_eq!(
            map_event_with_context(&press(Button::Up), &riding()),
            Some(PadAction::PowerUp)
        );
        assert_eq!(
            map_event_with_context(&press(Button::Down), &riding()),
            Some(PadAction::PowerDown)
        );
    }

    #[test]
    fn zwift_shift_stays_shift_up_without_virtual_gears() {
        assert_eq!(
            map_event_with_context(&press(Button::Plus), &riding()),
            Some(PadAction::ShiftUp)
        );
        assert_eq!(
            map_event_with_context(&press(Button::ShiftUp), &menu()),
            None
        );
    }

    #[test]
    fn openbike_riding_shift_follows_virtual_gears() {
        let mut context = riding();
        context.virtual_shifting = true;
        assert_eq!(map_obc(ID_SHIFT_UP, &context), Some(PadAction::ShiftUp));
        assert_eq!(map_obc(ID_SHIFT_DOWN, &context), Some(PadAction::ShiftDown));
        assert_eq!(map_obc(ID_SHIFT_UP, &riding()), None);
    }

    #[test]
    fn openbike_menu_select_accepts() {
        assert_eq!(map_obc(ID_SELECT, &menu()), Some(PadAction::Accept));
        assert_eq!(map_obc(ID_BACK, &menu()), Some(PadAction::Back));
        assert_eq!(map_obc(ID_UP, &menu()), Some(PadAction::MenuUp));
        assert_eq!(map_obc(ID_SHIFT_UP, &menu()), Some(PadAction::MenuUp));
    }

    #[test]
    fn openbike_workout_difficulty() {
        let mut context = riding();
        context.workout = true;
        assert_eq!(
            map_obc(ID_INCREASE_DIFFICULTY, &context),
            Some(PadAction::WorkoutHarder)
        );
        assert_eq!(
            map_obc(ID_DECREASE_DIFFICULTY, &context),
            Some(PadAction::WorkoutEasier)
        );
        assert_eq!(
            map_obc(ID_SKIP_INTERVAL, &context),
            Some(PadAction::SkipWorkout)
        );
        assert_eq!(
            map_obc(ID_SHIFT_UP, &context),
            Some(PadAction::WorkoutHarder)
        );
    }

    #[test]
    fn openbike_sim_rider_power() {
        let mut context = riding();
        context.sim_rider = true;
        assert_eq!(map_obc(ID_UP, &context), Some(PadAction::PowerUp));
        assert_eq!(map_obc(ID_DOWN, &context), Some(PadAction::PowerDown));
        assert_eq!(
            map_obc(ID_INCREASE_DIFFICULTY, &context),
            Some(PadAction::PowerUp)
        );
        assert_eq!(map_obc(ID_SHIFT_UP, &context), Some(PadAction::PowerUp));
    }

    #[test]
    fn openbike_virtual_shifting_beats_workout() {
        let mut context = riding();
        context.virtual_shifting = true;
        context.workout = true;
        context.sim_rider = true;
        assert_eq!(map_obc(ID_SHIFT_UP, &context), Some(PadAction::ShiftUp));
        let plus = [
            (ID_SHIFT_UP, 0x01),
            (ID_INCREASE_DIFFICULTY, 0x01),
            (ID_SELECT, 0x01),
        ];
        assert_eq!(ObcPress::new(&plus).map(&context), Some(PadAction::ShiftUp));
    }

    #[test]
    fn openbike_brake_analog() {
        assert_eq!(brake_amount(0x00), 0.0);
        assert_eq!(brake_amount(0x01), 1.0);
        assert!((brake_amount(0x33) - 0.5).abs() < f32::EPSILON);
        assert_eq!(brake_amount(0xC9), 1.0);
        assert_eq!(brake_amount(0xFF), 1.0);
        assert_eq!(
            ObcPress::new(&[(ID_BRAKE, 0x33)]).brake_amount(),
            Some(brake_amount(0x33))
        );
        assert_eq!(map_obc(ID_BRAKE, &riding()), Some(PadAction::Brake));
        assert_eq!(map_obc(ID_BRAKE, &menu()), None);
    }

    #[test]
    fn openbike_plus_button_three_ids() {
        let plus = [
            (ID_SHIFT_UP, 0x01),
            (ID_INCREASE_DIFFICULTY, 0x01),
            (ID_SELECT, 0x01),
        ];
        assert_eq!(ObcPress::new(&plus).map(&menu()), Some(PadAction::Accept));

        let mut shift = riding();
        shift.virtual_shifting = true;
        assert_eq!(ObcPress::new(&plus).map(&shift), Some(PadAction::ShiftUp));

        let mut workout = riding();
        workout.workout = true;
        assert_eq!(
            ObcPress::new(&plus).map(&workout),
            Some(PadAction::WorkoutHarder)
        );

        let mut sim = riding();
        sim.sim_rider = true;
        assert_eq!(ObcPress::new(&plus).map(&sim), Some(PadAction::PowerUp));
    }

    #[test]
    fn later_ids_map_gear_steer_look_shot_and_hud() {
        let mut context = riding();
        context.virtual_shifting = true;
        assert_eq!(map_obc(ID_GEAR_SET, &context), None);
        assert_eq!(
            ObcPress::new(&[(ID_GEAR_SET, 0x05)]).map(&context),
            Some(PadAction::GearSet(4))
        );
        assert_eq!(
            ObcPress::new(&[(ID_GEAR_SET, 0x1A)]).map(&context),
            Some(PadAction::GearSet(24))
        );
        assert_eq!(ObcPress::new(&[(ID_GEAR_SET, 0x05)]).map(&riding()), None);

        assert_eq!(map_obc(ID_STEER_ANGLE, &context), None);
        assert_eq!(steer_lane(0.0), None);
        assert_eq!(steer_lane(4.0), None);
        assert_eq!(steer_lane(10.0), Some(PadAction::LaneRight));
        assert_eq!(steer_lane(-10.0), Some(PadAction::LaneLeft));
        assert_eq!(
            ObcPress::new(&[(ID_STEER_ANGLE, 0x94)]).steer_angle(),
            Some(SteerAngle::Degrees(10.0))
        );
        assert_eq!(map_obc(ID_STEER_LEFT, &context), Some(PadAction::LaneLeft));
        let angle_and_digital = [(ID_STEER_ANGLE, 0x80), (ID_STEER_LEFT, 0x01)];
        assert_eq!(ObcPress::new(&angle_and_digital).map(&context), None);

        assert_eq!(map_obc(ID_LOOK_AROUND, &context), None);
        assert_eq!(
            ObcPress::new(&[(ID_LOOK_AROUND, 0xBF)]).look_around(),
            Some(LookAround::Amount((0xBF as f32 - 128.0) / 126.0))
        );

        assert_eq!(
            map_obc(ID_SCREENSHOT, &context),
            Some(PadAction::Screenshot)
        );
        assert_eq!(map_obc(ID_SCREENSHOT, &menu()), None);
        assert_eq!(map_obc(ID_HUD_TOGGLE, &context), Some(PadAction::ToggleHud));
        assert_eq!(map_obc(ID_HUD_TOGGLE, &menu()), None);
    }
}
