//! Button names for the device the rider used last.

/// Which device the prompts should name.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum InputMode {
    /// Keyboard and mouse.
    #[default]
    Keyboard,
    /// A gamepad or a Steam Deck.
    Gamepad,
    /// A Zwift Play, Click, or Ride.
    Zwift,
    /// An OpenBikeControl remote.
    OpenBike,
}

/// Parse `--input-mode`. Unknown text is `None`.
#[must_use]
pub fn parse_input_mode(text: &str) -> Option<InputMode> {
    match text.trim().to_ascii_lowercase().as_str() {
        "keyboard" | "keys" => Some(InputMode::Keyboard),
        "gamepad" | "pad" | "deck" => Some(InputMode::Gamepad),
        "zwift" => Some(InputMode::Zwift),
        "openbike" | "obc" => Some(InputMode::OpenBike),
        _ => None,
    }
}

/// Opening power, lane, and brake chips hide after this many seconds of ride time.
pub const CONTROL_HINTS_HIDE_AFTER_S: f64 = 60.0;

/// Whether the opening control-hint chips should still paint.
#[must_use]
pub fn show_control_hints(elapsed_s: f64) -> bool {
    elapsed_s < CONTROL_HINTS_HIDE_AFTER_S
}

/// The ride chips. Powerup and the workout nudge are empty when they do not apply.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RidePrompts {
    /// Power chip.
    pub power: String,
    /// Lane chip.
    pub lane: String,
    /// Menu chip.
    pub menu: String,
    /// Shown only while a powerup is held.
    pub powerup: String,
    /// Shown only while a workout is running.
    pub workout: String,
    /// Brake chip.
    pub brake: String,
}

/// Prompts for one mode.
#[must_use]
pub fn ride_prompts(mode: InputMode, powerup_held: bool, workout: bool) -> RidePrompts {
    let (power, lane, powerup, menu, workout_hint) = match mode {
        InputMode::Keyboard => (
            "[Up/Down] Power ±25 W",
            "[Left/Right A/D] Lane",
            "[Space \u{00B7} Deck X \u{00B7} Zwift A] Powerup",
            "[Esc \u{00B7} Deck Start \u{00B7} Zwift On/Off] Menu",
            "[ / ] Intensity",
        ),
        InputMode::Gamepad => (
            "[LT/RT] Power",
            "[D-Pad] Lane",
            "[X] Powerup",
            "[Start] Menu",
            "Pause menu",
        ),
        InputMode::Zwift => (
            "[+/-] Power",
            "[Left/Right] Lane",
            "[A] Powerup",
            "[On/Off] Menu",
            "Pause menu",
        ),
        InputMode::OpenBike => (
            "[Shift] Gear",
            "[Steer] Lane",
            "[Select] Powerup",
            "[Menu] Menu",
            "[Difficulty] Intensity",
        ),
    };
    RidePrompts {
        power: power.to_owned(),
        lane: lane.to_owned(),
        menu: menu.to_owned(),
        powerup: if powerup_held {
            powerup.to_owned()
        } else {
            String::new()
        },
        workout: if workout {
            workout_hint.to_owned()
        } else {
            String::new()
        },
        brake: match mode {
            InputMode::Keyboard | InputMode::Gamepad | InputMode::Zwift => "[B] Brake",
            InputMode::OpenBike => "[Brake] Brake",
        }
        .to_owned(),
    }
}

/// Footer under a menu.
#[must_use]
pub fn menu_footer(mode: InputMode) -> String {
    match mode {
        InputMode::Keyboard => "Arrows Move · Enter Select · Esc Back".to_owned(),
        InputMode::Gamepad => "D-Pad Move · A Select · B Back".to_owned(),
        InputMode::Zwift => "Arrows Move · A Select · B Back".to_owned(),
        InputMode::OpenBike => "Arrows Move · Select Accept · Back".to_owned(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_device_names_its_own_buttons() {
        let keys = ride_prompts(InputMode::Keyboard, true, true);
        assert_eq!(keys.power, "[Up/Down] Power ±25 W");
        assert_eq!(keys.lane, "[Left/Right A/D] Lane");
        assert_eq!(
            keys.powerup,
            "[Space \u{00B7} Deck X \u{00B7} Zwift A] Powerup"
        );
        assert_eq!(
            keys.menu,
            "[Esc \u{00B7} Deck Start \u{00B7} Zwift On/Off] Menu"
        );
        assert_eq!(keys.workout, "[ / ] Intensity");
        assert_eq!(keys.brake, "[B] Brake");
        let pad = ride_prompts(InputMode::Gamepad, false, true);
        assert_eq!(pad.power, "[LT/RT] Power");
        assert_eq!(pad.lane, "[D-Pad] Lane");
        assert!(pad.powerup.is_empty());
        assert_eq!(pad.menu, "[Start] Menu");
        assert_eq!(pad.workout, "Pause menu");
        assert_eq!(pad.brake, "[B] Brake");
        let zwift = ride_prompts(InputMode::Zwift, true, false);
        assert_eq!(zwift.power, "[+/-] Power");
        assert_eq!(zwift.lane, "[Left/Right] Lane");
        assert_eq!(zwift.powerup, "[A] Powerup");
        assert_eq!(zwift.menu, "[On/Off] Menu");
        assert!(zwift.workout.is_empty());
        assert_eq!(zwift.brake, "[B] Brake");
        let openbike = ride_prompts(InputMode::OpenBike, true, true);
        assert_eq!(openbike.power, "[Shift] Gear");
        assert_eq!(openbike.lane, "[Steer] Lane");
        assert_eq!(openbike.powerup, "[Select] Powerup");
        assert_eq!(openbike.menu, "[Menu] Menu");
        assert_eq!(openbike.workout, "[Difficulty] Intensity");
        assert_eq!(openbike.brake, "[Brake] Brake");
        let openbike_idle = ride_prompts(InputMode::OpenBike, false, false);
        assert!(openbike_idle.powerup.is_empty());
        assert!(openbike_idle.workout.is_empty());
    }

    #[test]
    fn control_hints_drop_after_one_minute() {
        assert!(show_control_hints(0.0));
        assert!(show_control_hints(59.9));
        assert!(!show_control_hints(60.0));
        assert!(!show_control_hints(600.0));
    }

    #[test]
    fn menu_footers_and_the_flag() {
        assert_eq!(
            menu_footer(InputMode::Keyboard),
            "Arrows Move · Enter Select · Esc Back"
        );
        assert_eq!(
            menu_footer(InputMode::Gamepad),
            "D-Pad Move · A Select · B Back"
        );
        assert_eq!(
            menu_footer(InputMode::Zwift),
            "Arrows Move · A Select · B Back"
        );
        assert_eq!(
            menu_footer(InputMode::OpenBike),
            "Arrows Move · Select Accept · Back"
        );
        assert_eq!(parse_input_mode("Gamepad"), Some(InputMode::Gamepad));
        assert_eq!(parse_input_mode("deck"), Some(InputMode::Gamepad));
        assert_eq!(parse_input_mode("openbike"), Some(InputMode::OpenBike));
        assert_eq!(parse_input_mode("OBC"), Some(InputMode::OpenBike));
        assert_eq!(parse_input_mode("nope"), None);
    }
}
