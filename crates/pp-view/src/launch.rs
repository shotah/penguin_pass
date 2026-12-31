//! Command-line and environment flags. The engine path is resolved by the caller.

use std::path::PathBuf;

use crate::together::{self, DEFAULT_NET_PORT};

/// Which trainer factory this process is allowed to build.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TrainerMode {
    /// The player's Bluetooth trainer. Tests must not use this.
    Real,
    /// Two named fakes. No radio.
    Fake,
    /// Scan and connect report that Bluetooth is off.
    Off,
}

/// What the process asked for, before the default settings path is filled in.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LaunchFlags {
    /// Trainer factory to install.
    pub mode: TrainerMode,
    /// Settings file from `--settings` or the environment. `None` means the default.
    pub settings_path: Option<PathBuf>,
    /// `Some(0)` asks the OS for a free dashboard port.
    pub dashboard_port: Option<u16>,
    /// Bind the dashboard on loopback instead of every interface.
    pub dashboard_loopback: bool,
    /// Open the menu and confirm Quit. For the release-export exit check.
    pub quit_from_menu: bool,
    /// Skip the title screen and start the ride. Scripted shots and smoke use this.
    pub skip_title: bool,
    /// Title, start, ride, end, then quit. The release exit check.
    pub play_through: bool,
    /// Start silent. A settings change can still raise the volume.
    pub no_music: bool,
    /// Start with ambience and effects silent. A settings change can raise them.
    ///
    /// Also set for smoke, pictures, bench runs, and `--quit-after`, unless
    /// `--sound` or `--sound-capture` was given.
    pub no_sound: bool,
    /// Write a mix of a scripted ride to this wav, then quit.
    pub sound_capture: Option<PathBuf>,
    /// Hide the console, chips, and toasts. World screenshots use this.
    pub no_hud: bool,
    /// Forced prompts. `None` follows the last real button.
    pub input_mode: Option<crate::prompts::InputMode>,
    /// Host on this network at this UDP port. `None` means do not host.
    pub net_host_port: Option<u16>,
    /// Join this address, as accepted by [`together::valid_address`].
    pub net_join: Option<String>,
    /// Steam lobby id from `+connect_lobby` on the process command line.
    pub net_steam_lobby: Option<u64>,
    /// Scripted remote riders for a local room test.
    pub net_fake_riders: Option<u8>,
    /// Host starts once another rider is in the room (or fake riders were requested).
    pub net_autostart: bool,
    /// Persist segment records, arcade, coach, and FIT from the simulated rider.
    pub track_simulated: bool,
    /// Unusable flag combination or bad value.
    pub launch_error: Option<String>,
}

/// Environment values the game already read. Empty strings count as unset.
#[derive(Clone, Debug, Default)]
pub struct LaunchEnv {
    /// `PENGUIN_PASS_FAKE_TRAINER`.
    pub fake_trainer: Option<String>,
    /// `PENGUIN_PASS_NO_BLUETOOTH`.
    pub no_bluetooth: Option<String>,
    /// `PENGUIN_PASS_SETTINGS`.
    pub settings: Option<String>,
    /// `PENGUIN_PASS_DASHBOARD_PORT`.
    pub dashboard_port: Option<String>,
    /// `PENGUIN_PASS_DASHBOARD_LOOPBACK`.
    pub dashboard_loopback: Option<String>,
    /// `PENGUIN_PASS_NO_MUSIC`.
    pub no_music: Option<String>,
    /// `PENGUIN_PASS_NO_SOUND`.
    pub no_sound: Option<String>,
    /// `PENGUIN_PASS_NO_HUD`.
    pub no_hud: Option<String>,
    /// `PENGUIN_PASS_NET_HOST` as a port number, or `1` for the default.
    pub net_host: Option<String>,
    /// `PENGUIN_PASS_NET_JOIN` address.
    pub net_join: Option<String>,
    /// `PENGUIN_PASS_NET_FAKE_RIDERS` count.
    pub net_fake_riders: Option<String>,
    /// `PENGUIN_PASS_TRACK_SIMULATED`.
    pub track_simulated: Option<String>,
    /// `PENGUIN_PASS_BACKGROUND`. Automated launches stay minimized off-focus.
    pub background: Option<String>,
}

/// User arguments win over the environment. Later flags win over earlier ones.
pub fn parse_launch(args: &[String], env: &LaunchEnv) -> LaunchFlags {
    parse_launch_in(args, env, &[])
}

/// [`parse_launch`] plus Godot's own arguments (`--headless`, `--quit-after`, the script).
pub fn parse_launch_in(args: &[String], env: &LaunchEnv, engine_args: &[String]) -> LaunchFlags {
    let mut mode = env_mode(env);
    let mut settings_path = nonempty(&env.settings).map(PathBuf::from);
    let mut dashboard_port = nonempty(&env.dashboard_port).and_then(|value| value.parse().ok());
    let mut dashboard_loopback = is_flag(env.dashboard_loopback.as_deref());
    let mut quit_from_menu = false;
    let mut skip_title = false;
    let mut play_through = false;
    let mut no_music = is_flag(env.no_music.as_deref());
    let mut no_sound = is_flag(env.no_sound.as_deref());
    let mut sound_explicit = false;
    let mut sound_capture = None;
    let mut no_hud = is_flag(env.no_hud.as_deref());
    let mut input_mode = None;
    let mut net_host_port = env_net_host(env);
    let mut net_join = nonempty(&env.net_join).map(str::to_owned);
    let mut net_fake_riders = env_net_fake_riders(env);
    let mut net_autostart = false;
    let mut track_simulated = is_flag(env.track_simulated.as_deref());
    let mut launch_error = None;
    let mut index = 0;
    while index < args.len() {
        let arg = args[index].as_str();
        if let Some(port) = arg.strip_prefix("--net-host=") {
            match parse_net_host_value(port) {
                Ok(value) => net_host_port = Some(value),
                Err(reason) => launch_error = Some(reason),
            }
            index += 1;
            continue;
        }
        if let Some(address) = arg.strip_prefix("--net-join=") {
            net_join = Some(address.to_owned());
            index += 1;
            continue;
        }
        if let Some(count) = arg.strip_prefix("--net-fake-riders=") {
            match parse_net_fake_riders(count) {
                Ok(value) => net_fake_riders = Some(value),
                Err(reason) => launch_error = Some(reason),
            }
            index += 1;
            continue;
        }
        match arg {
            "--fake-trainer" => mode = TrainerMode::Fake,
            "--no-bluetooth" => mode = TrainerMode::Off,
            "--dashboard-loopback" => dashboard_loopback = true,
            "--quit-from-menu" => quit_from_menu = true,
            "--skip-title" => skip_title = true,
            "--play-through" => play_through = true,
            "--net-autostart" => net_autostart = true,
            "--track-simulated" => track_simulated = true,
            "--no-music" => no_music = true,
            "--no-sound" => {
                no_sound = true;
                sound_explicit = false;
            }
            "--sound" => {
                no_sound = false;
                sound_explicit = true;
            }
            "--no-hud" => no_hud = true,
            "--input-mode" => {
                if let Some(value) = args.get(index + 1) {
                    input_mode = crate::prompts::parse_input_mode(value);
                    index += 1;
                }
            }
            "--sound-capture" => {
                if let Some(value) = args.get(index + 1) {
                    sound_capture = Some(PathBuf::from(value));
                    no_sound = false;
                    sound_explicit = true;
                    index += 1;
                }
            }
            "--settings" => {
                if let Some(value) = args.get(index + 1) {
                    settings_path = Some(PathBuf::from(value));
                    index += 1;
                }
            }
            "--dashboard-port" => {
                if let Some(value) = args.get(index + 1) {
                    if let Ok(port) = value.parse::<u16>() {
                        dashboard_port = Some(port);
                    }
                    index += 1;
                }
            }
            "--net-host" => {
                if let Some(value) = args.get(index + 1)
                    && let Ok(port) = value.parse::<u16>()
                {
                    net_host_port = Some(port);
                    index += 1;
                } else {
                    net_host_port = Some(DEFAULT_NET_PORT);
                }
            }
            "--net-join" => {
                if let Some(value) = args.get(index + 1) {
                    net_join = Some(value.clone());
                    index += 1;
                }
            }
            "--net-fake-riders" => {
                if let Some(value) = args.get(index + 1) {
                    match parse_net_fake_riders(value) {
                        Ok(parsed) => net_fake_riders = Some(parsed),
                        Err(reason) => launch_error = Some(reason),
                    }
                    index += 1;
                }
            }
            _ => {}
        }
        index += 1;
    }
    let net_steam_lobby = scan_connect_lobby(args).or_else(|| scan_connect_lobby(engine_args));
    if launch_error.is_none() {
        if net_host_port.is_some() && net_join.is_some() {
            launch_error = Some("Use either --net-host or --net-join, not both.".to_owned());
        } else if net_host_port.is_some() && net_steam_lobby.is_some() {
            launch_error =
                Some("Use either --net-host or a Steam lobby join, not both.".to_owned());
        } else if net_join.is_some() && net_steam_lobby.is_some() {
            launch_error =
                Some("Use either --net-join or a Steam lobby join, not both.".to_owned());
        } else if let Some(address) = net_join.as_deref()
            && !together::valid_address(address)
        {
            launch_error =
                Some("Use an IPv4 address like 192.168.1.20 or 192.168.1.20:7979.".to_owned());
        }
    }
    if !sound_explicit && (automated(args) || automated(engine_args)) {
        no_sound = true;
    }
    LaunchFlags {
        mode,
        settings_path,
        dashboard_port,
        dashboard_loopback,
        quit_from_menu,
        skip_title,
        play_through,
        no_music,
        no_sound,
        sound_capture,
        no_hud,
        input_mode,
        net_host_port,
        net_join,
        net_steam_lobby,
        net_fake_riders,
        net_autostart,
        track_simulated,
        launch_error,
    }
}

/// Read `+connect_lobby <id>` tokens from Godot or Steam launch arguments.
pub fn scan_connect_lobby(args: &[String]) -> Option<u64> {
    let mut index = 0;
    while index < args.len() {
        let arg = args[index].as_str();
        if let Some(id) = parse_connect_lobby_token(arg) {
            return Some(id);
        }
        if arg == "+connect_lobby" || arg.eq_ignore_ascii_case("connect_lobby") {
            if let Some(next) = args.get(index + 1) {
                if let Ok(id) = next.trim().parse::<u64>() {
                    return Some(id);
                }
                return None;
            }
            return None;
        }
        index += 1;
    }
    None
}

fn parse_connect_lobby_token(arg: &str) -> Option<u64> {
    let trimmed = arg.trim();
    for prefix in ["+connect_lobby=", "+connect_lobby ", "connect_lobby="] {
        if let Some(rest) = trimmed.strip_prefix(prefix) {
            return rest.trim().parse().ok();
        }
    }
    None
}

fn env_net_host(env: &LaunchEnv) -> Option<u16> {
    parse_net_host_value(nonempty(&env.net_host)?).ok()
}

fn env_net_fake_riders(env: &LaunchEnv) -> Option<u8> {
    parse_net_fake_riders(nonempty(&env.net_fake_riders)?).ok()
}

fn parse_net_host_value(text: &str) -> Result<u16, String> {
    let trimmed = text.trim();
    if trimmed.is_empty() || trimmed == "1" || trimmed.eq_ignore_ascii_case("true") {
        return Ok(DEFAULT_NET_PORT);
    }
    trimmed
        .parse::<u16>()
        .map_err(|_| "Use --net-host with an optional port from 1 to 65535.".to_owned())
}

fn parse_net_fake_riders(text: &str) -> Result<u8, String> {
    let parsed = text
        .trim()
        .parse::<u16>()
        .map_err(|_| "Use --net-fake-riders with a count from 0 to 15.".to_owned())?;
    if parsed > 15 {
        return Err("Use --net-fake-riders with a count from 0 to 15.".to_owned());
    }
    Ok(parsed as u8)
}

fn automated(args: &[String]) -> bool {
    args.iter().any(|arg| {
        arg == "--quit-after"
            || arg == "--headless"
            || arg == "--bench"
            || arg.ends_with("smoke.gd")
            || arg.ends_with("shot.gd")
            || arg.ends_with("hud_shot.gd")
            || arg.ends_with("ingame.gd")
            || arg.ends_with("world.gd")
    })
}

fn env_mode(env: &LaunchEnv) -> TrainerMode {
    if is_flag(env.fake_trainer.as_deref()) {
        TrainerMode::Fake
    } else if is_flag(env.no_bluetooth.as_deref()) {
        TrainerMode::Off
    } else {
        TrainerMode::Real
    }
}

fn is_flag(value: Option<&str>) -> bool {
    matches!(value, Some("1") | Some("true") | Some("yes"))
}

/// Whether this process should keep the game window minimized and off-focus.
pub fn background_requested(env: &LaunchEnv) -> bool {
    is_flag(env.background.as_deref())
}

fn nonempty(value: &Option<String>) -> Option<&str> {
    value
        .as_deref()
        .map(str::trim)
        .filter(|text| !text.is_empty())
}

/// Steam App ID used when no override is set at runtime, by the client, or at build time.
pub const DEFAULT_STEAM_APP_ID: u32 = 480;

/// Pick the Steam App ID. Runtime `PENGUIN_PASS_STEAM_APP_ID` wins, then `SteamAppId`, then
/// compile-time `PENGUIN_PASS_STEAM_APP_ID`, then [`DEFAULT_STEAM_APP_ID`]. Empty, invalid, and
/// `0` values are skipped.
pub fn resolve_steam_app_id(
    runtime_override: Option<&str>,
    steam_env: Option<&str>,
    build_time: Option<&str>,
) -> u32 {
    parse_steam_app_id(runtime_override)
        .or_else(|| parse_steam_app_id(steam_env))
        .or_else(|| parse_steam_app_id(build_time))
        .unwrap_or(DEFAULT_STEAM_APP_ID)
}

fn parse_steam_app_id(candidate: Option<&str>) -> Option<u32> {
    let text = candidate?.trim();
    if text.is_empty() {
        return None;
    }
    let parsed = text.parse::<u32>().ok()?;
    (parsed != 0).then_some(parsed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn arguments_override_the_environment_and_the_later_flag_wins() {
        let env = LaunchEnv {
            fake_trainer: Some("1".to_owned()),
            settings: Some("/tmp/env.toml".to_owned()),
            dashboard_port: Some("9".to_owned()),
            ..LaunchEnv::default()
        };
        let args = vec![
            "--no-bluetooth".to_owned(),
            "--settings".to_owned(),
            "/tmp/args.toml".to_owned(),
            "--dashboard-port".to_owned(),
            "0".to_owned(),
            "--dashboard-loopback".to_owned(),
            "--fake-trainer".to_owned(),
            "--quit-from-menu".to_owned(),
            "--skip-title".to_owned(),
            "--play-through".to_owned(),
            "--no-music".to_owned(),
            "--no-hud".to_owned(),
        ];
        let flags = parse_launch(&args, &env);
        assert_eq!(flags.mode, TrainerMode::Fake);
        assert_eq!(
            flags.settings_path.unwrap(),
            PathBuf::from("/tmp/args.toml")
        );
        assert_eq!(flags.dashboard_port, Some(0));
        assert!(flags.dashboard_loopback);
        assert!(flags.quit_from_menu);
        assert!(flags.skip_title);
        assert!(flags.play_through);
        assert!(flags.no_music);
        assert!(flags.no_hud);
        assert_eq!(
            parse_launch(
                &["--input-mode".to_owned(), "gamepad".to_owned()],
                &LaunchEnv::default()
            )
            .input_mode,
            Some(crate::prompts::InputMode::Gamepad)
        );
    }

    #[test]
    fn a_bare_launch_is_the_real_trainer_and_the_default_path() {
        let flags = parse_launch(&[], &LaunchEnv::default());
        assert_eq!(flags.mode, TrainerMode::Real);
        assert!(!flags.quit_from_menu);
        assert!(!flags.skip_title);
        assert!(!flags.play_through);
        assert!(!flags.net_autostart);
        assert!(!flags.no_music);
        assert!(!flags.no_sound);
        assert!(flags.sound_capture.is_none());
        assert!(!flags.no_hud);
        assert!(flags.input_mode.is_none());
        assert!(flags.settings_path.is_none());
        assert!(flags.dashboard_port.is_none());
        assert!(!flags.dashboard_loopback);
        assert!(flags.net_host_port.is_none());
        assert!(flags.net_join.is_none());
        assert!(flags.net_steam_lobby.is_none());
        assert!(flags.net_fake_riders.is_none());
        assert!(!flags.track_simulated);
        assert!(flags.launch_error.is_none());
    }

    #[test]
    fn track_simulated_from_flag_and_environment() {
        let from_env = parse_launch(
            &[],
            &LaunchEnv {
                track_simulated: Some("1".to_owned()),
                ..LaunchEnv::default()
            },
        );
        assert!(from_env.track_simulated);
        let from_arg = parse_launch(&["--track-simulated".to_owned()], &LaunchEnv::default());
        assert!(from_arg.track_simulated);
    }

    #[test]
    fn connect_lobby_parses_and_rejects_bad_values() {
        let ok = parse_launch_in(
            &[],
            &LaunchEnv::default(),
            &["+connect_lobby".to_owned(), "109775241953497114".to_owned()],
        );
        assert_eq!(ok.net_steam_lobby, Some(109775241953497114));
        let equals = parse_launch_in(
            &["+connect_lobby=42".to_owned()],
            &LaunchEnv::default(),
            &[],
        );
        assert_eq!(equals.net_steam_lobby, Some(42));
        let missing = parse_launch_in(&["+connect_lobby".to_owned()], &LaunchEnv::default(), &[]);
        assert!(missing.net_steam_lobby.is_none());
        let bad = parse_launch_in(
            &["+connect_lobby".to_owned(), "not-a-id".to_owned()],
            &LaunchEnv::default(),
            &[],
        );
        assert!(bad.net_steam_lobby.is_none());
        let conflict = parse_launch_in(
            &["--net-join".to_owned(), "127.0.0.1".to_owned()],
            &LaunchEnv::default(),
            &["+connect_lobby".to_owned(), "9".to_owned()],
        );
        assert_eq!(
            conflict.launch_error.as_deref(),
            Some("Use either --net-join or a Steam lobby join, not both.")
        );
    }

    #[test]
    fn a_bad_port_is_ignored_and_blank_env_is_unset() {
        let env = LaunchEnv {
            no_bluetooth: Some("yes".to_owned()),
            settings: Some("  ".to_owned()),
            dashboard_port: Some("nope".to_owned()),
            ..LaunchEnv::default()
        };
        let flags = parse_launch(&["--dashboard-port".to_owned(), "lots".to_owned()], &env);
        assert_eq!(flags.mode, TrainerMode::Off);
        assert!(flags.settings_path.is_none());
        assert!(flags.dashboard_port.is_none());
    }

    #[test]
    fn automated_runs_are_silent_until_sound_is_asked_for() {
        let engine = vec!["--headless".to_owned(), "res://tests/smoke.gd".to_owned()];
        let flags = parse_launch_in(&[], &LaunchEnv::default(), &engine);
        assert!(flags.no_sound);
        let flags = parse_launch_in(
            &["--sound".to_owned()],
            &LaunchEnv::default(),
            &["--quit-after".to_owned(), "90".to_owned()],
        );
        assert!(!flags.no_sound);
        let flags = parse_launch(
            &[
                "--bench".to_owned(),
                "--no-sound".to_owned(),
                "--sound".to_owned(),
            ],
            &LaunchEnv::default(),
        );
        assert!(!flags.no_sound);
        let flags = parse_launch_in(
            &["--sound-capture".to_owned(), "mix.wav".to_owned()],
            &LaunchEnv::default(),
            &["--headless".to_owned()],
        );
        assert!(!flags.no_sound);
        assert_eq!(flags.sound_capture.unwrap(), PathBuf::from("mix.wav"));
        let env = LaunchEnv {
            no_sound: Some("1".to_owned()),
            ..LaunchEnv::default()
        };
        assert!(parse_launch(&[], &env).no_sound);
    }

    #[test]
    fn net_flags_host_join_and_fake_riders() {
        let host = parse_launch(&["--net-host".to_owned()], &LaunchEnv::default());
        assert_eq!(host.net_host_port, Some(DEFAULT_NET_PORT));
        assert!(host.launch_error.is_none());
        let host_port = parse_launch(
            &["--net-host".to_owned(), "8080".to_owned()],
            &LaunchEnv::default(),
        );
        assert_eq!(host_port.net_host_port, Some(8080));
        let join = parse_launch(
            &["--net-join".to_owned(), "127.0.0.1:7979".to_owned()],
            &LaunchEnv::default(),
        );
        assert_eq!(join.net_join.as_deref(), Some("127.0.0.1:7979"));
        let fake = parse_launch(
            &["--net-fake-riders".to_owned(), "3".to_owned()],
            &LaunchEnv::default(),
        );
        assert_eq!(fake.net_fake_riders, Some(3));
        let conflict = parse_launch(
            &[
                "--net-host".to_owned(),
                "--net-join".to_owned(),
                "10.0.0.2".to_owned(),
            ],
            &LaunchEnv::default(),
        );
        assert_eq!(
            conflict.launch_error.as_deref(),
            Some("Use either --net-host or --net-join, not both.")
        );
        let bad_join = parse_launch(
            &["--net-join".to_owned(), "nope".to_owned()],
            &LaunchEnv::default(),
        );
        assert!(bad_join.launch_error.is_some());
        let bad_fake = parse_launch(
            &["--net-fake-riders".to_owned(), "20".to_owned()],
            &LaunchEnv::default(),
        );
        assert!(bad_fake.launch_error.is_some());
        let env = LaunchEnv {
            net_host: Some("1".to_owned()),
            net_join: Some("192.168.0.4".to_owned()),
            ..LaunchEnv::default()
        };
        let from_env = parse_launch(&[], &env);
        assert_eq!(from_env.net_host_port, Some(DEFAULT_NET_PORT));
        assert_eq!(from_env.net_join.as_deref(), Some("192.168.0.4"));
    }

    #[test]
    fn background_env_stays_minimized_unless_set() {
        assert!(!background_requested(&LaunchEnv::default()));
        assert!(background_requested(&LaunchEnv {
            background: Some("1".to_owned()),
            ..LaunchEnv::default()
        }));
        assert!(!background_requested(&LaunchEnv {
            background: Some("0".to_owned()),
            ..LaunchEnv::default()
        }));
    }

    #[test]
    fn steam_app_id_resolution_priority_and_fallback() {
        assert_eq!(
            resolve_steam_app_id(Some("100"), Some("200"), Some("300")),
            100
        );
        assert_eq!(resolve_steam_app_id(None, Some("200"), Some("300")), 200);
        assert_eq!(resolve_steam_app_id(None, None, Some("300")), 300);
        assert_eq!(resolve_steam_app_id(None, None, None), DEFAULT_STEAM_APP_ID);
        assert_eq!(
            resolve_steam_app_id(Some(""), Some(""), Some("")),
            DEFAULT_STEAM_APP_ID
        );
        assert_eq!(
            resolve_steam_app_id(Some("nope"), Some("0"), Some("also-nope")),
            DEFAULT_STEAM_APP_ID
        );
        assert_eq!(
            resolve_steam_app_id(Some("0"), Some("0"), Some("0")),
            DEFAULT_STEAM_APP_ID
        );
        assert_eq!(resolve_steam_app_id(Some("  42  "), None, Some("99")), 42);
        assert_eq!(resolve_steam_app_id(None, Some(" 77 "), Some("99")), 77);
    }
}
