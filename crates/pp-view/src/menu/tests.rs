use pp_session::{
    CastDeviceInfo, CastPhase, CastQuality, CastSnapshot, DashboardRun, MAX_CAST_DELAY_S,
    MAX_FTP_W, MAX_VIEW_DISTANCE_M, MIN_LTHR_BPM, MIN_RESTING_HR_BPM, MIN_VIEW_DISTANCE_M,
    Settings,
};

use super::rows::signal;
use super::types::SECTIONS;
use super::{
    Action, Command, ControllerStatus, Device, MAIN_ROW_COUNT, MainRow, MenuState, Page,
    RiderOption, Snapshot, display_index, main_display_count, rank,
};

fn snap() -> Snapshot {
    Snapshot {
        settings: Settings::default(),
        status_line: "Simulated rider".to_owned(),
        dashboard: DashboardRun::Off,
        dashboard_urls: Vec::new(),
        dashboard_error: None,
        music_report: String::new(),
        phase: pp_session::LinkPhase::Idle,
        failure_reason: String::new(),
        connected_name: String::new(),
        controller_status: ControllerStatus::default(),
        straps: Vec::new(),
        heart_line: String::new(),
        riders: vec![
            RiderOption {
                id: "nils".to_owned(),
                name: "Nils".to_owned(),
            },
            RiderOption {
                id: "sigrid".to_owned(),
                name: "Sigrid".to_owned(),
            },
        ],
        kits: vec![RiderOption {
            id: "default".to_owned(),
            name: "Default".to_owned(),
        }],
        bikes: vec![RiderOption {
            id: "all-rounder".to_owned(),
            name: "All-Rounder Road".to_owned(),
        }],
        strava: crate::extras::StravaRow::Connect,
        in_group: false,
        steam_invites: false,
        cast: CastSnapshot::default(),
        devices: vec![
            Device {
                id: "FAKE:KICKR".to_owned(),
                name: "Fake Kickr".to_owned(),
                rssi_dbm: Some(-72),
                power_only: false,
                bars: 2,
                ftms: true,
                cycling_power: true,
                fec: false,
                remembered: false,
            },
            Device {
                id: "FAKE:NEO".to_owned(),
                name: "Fake Neo 2T".to_owned(),
                rssi_dbm: Some(-48),
                power_only: true,
                bars: 4,
                ftms: false,
                cycling_power: true,
                fec: false,
                remembered: false,
            },
        ],
    }
}

#[test]
fn cast_delay_is_a_bounded_stepper_right_after_cast() {
    let mut menu = MenuState::default();
    menu.open_main();
    let mut sample = snap();
    menu.index = MainRow::CastTv.index();
    menu.handle(Command::Down, &sample);
    assert_eq!(menu.index, MainRow::CastDelay.index());
    let row = display_index(MainRow::CastDelay);
    assert_eq!(menu.view(&sample).lines[row], "Cast delay    ◀ Off ▶");
    for (command, from, to) in [
        (Command::Left, 0.0, 0.0),
        (Command::Right, 3.0, 3.5),
        (Command::Left, 4.0, 3.5),
        (Command::Right, MAX_CAST_DELAY_S, MAX_CAST_DELAY_S),
    ] {
        sample.settings.cast_delay_s = from;
        let Action::Apply(settings) = menu.handle(command, &sample) else {
            panic!("Cast delay must apply immediately");
        };
        assert_eq!(settings.cast_delay_s, to);
    }
    sample.settings.cast_delay_s = 3.5;
    assert_eq!(menu.view(&sample).lines[row], "Cast delay    ◀ 3.5 s ▶");
}

#[test]
fn grouped_rows_follow_section_order() {
    assert_eq!(MAIN_ROW_COUNT, MainRow::ALL.len());
    assert_eq!(main_display_count(), MAIN_ROW_COUNT + SECTIONS.len());
    let mut flat = Vec::new();
    let mut previous = None;
    for (_, rows) in SECTIONS {
        flat.extend_from_slice(rows);
        for row in *rows {
            if let Some(before) = previous {
                assert!(row.index() > before);
            }
            previous = Some(row.index());
        }
    }
    assert_eq!(flat.as_slice(), MainRow::ALL);
    assert_eq!(previous, Some(MAIN_ROW_COUNT - 1));
    assert!(MainRow::HeartRate.index() > MainRow::TrainerDifficulty.index());
    assert!(MainRow::HeartRate.index() < MainRow::ZwiftControllers.index());
    assert!(MainRow::OpenBikeControl.index() > MainRow::ZwiftControllers.index());
    assert!(MainRow::OpenBikeControl.index() < MainRow::RiderWeight.index());
}

#[test]
fn minimap_row_toggles_with_accept_and_arrows() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::Minimap.index();
    let view = menu.view(&snap());
    assert_eq!(view.lines[display_index(MainRow::Minimap)], "Minimap    On");
    assert_eq!(
        view.detail,
        "A small plan of the course and where you are on it."
    );

    let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) else {
        panic!("accept should toggle Minimap");
    };
    assert!(!settings.minimap);

    let mut off = snap();
    off.settings.minimap = false;
    let view = menu.view(&off);
    assert_eq!(
        view.lines[display_index(MainRow::Minimap)],
        "Minimap    Off"
    );

    let Action::Apply(settings) = menu.handle(Command::Right, &off) else {
        panic!("right should toggle Minimap");
    };
    assert!(settings.minimap);
}

#[test]
fn openbikecontrol_row_toggles_with_accept_and_arrows() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::OpenBikeControl.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::OpenBikeControl)],
        "OpenBikeControl    Off"
    );
    assert_eq!(
        view.detail,
        "Look for OpenBikeControl remotes over Bluetooth and the local network. BikeControl can bridge Di2, AXS, and Zwift controllers."
    );

    let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) else {
        panic!("accept should toggle OpenBikeControl");
    };
    assert!(settings.openbikecontrol);

    let mut on = snap();
    on.settings.openbikecontrol = true;
    let view = menu.view(&on);
    assert_eq!(
        view.lines[display_index(MainRow::OpenBikeControl)],
        "OpenBikeControl    On"
    );

    let Action::Apply(settings) = menu.handle(Command::Right, &on) else {
        panic!("right should toggle OpenBikeControl");
    };
    assert!(!settings.openbikecontrol);

    let Action::Apply(settings) = menu.handle(Command::Left, &on) else {
        panic!("left should toggle OpenBikeControl");
    };
    assert!(!settings.openbikecontrol);
}

#[test]
fn controller_rows_show_their_own_status() {
    let mut menu = MenuState::default();
    menu.open_main();
    let mut sample = snap();
    sample.settings.zwift_controllers = true;
    sample.settings.openbikecontrol = true;
    sample.controller_status.zwift = "1 connected".to_owned();
    sample.controller_status.openbike = "2 connected · 80%".to_owned();
    let view = menu.view(&sample);
    assert_eq!(
        view.lines[display_index(MainRow::ZwiftControllers)],
        "Zwift controllers    On  1 connected"
    );
    assert_eq!(
        view.lines[display_index(MainRow::OpenBikeControl)],
        "OpenBikeControl    On  2 connected · 80%"
    );
}

#[test]
fn section_headers_are_skipped_by_focus() {
    let mut menu = MenuState::default();
    menu.open_main();
    assert_eq!(menu.display_row_count(), main_display_count());
    let view = menu.view(&snap());
    assert_eq!(view.headers.len(), view.lines.len());
    let titles: Vec<_> = view
        .lines
        .iter()
        .enumerate()
        .filter(|(index, _)| view.headers[*index])
        .map(|(_, line)| line.as_str())
        .collect();
    assert_eq!(
        titles,
        [
            "Hardware",
            "Rider & zones",
            "World & ride",
            "Audio & display",
            "Connected & files",
        ]
    );
    assert!(!view.headers[view.selected]);
    assert_eq!(view.selected, display_index(MainRow::Trainer));
    assert!(view.lines.iter().all(|line| {
        !line.starts_with("Rider    ") && !line.starts_with("Kit    ") && line != "Quit"
    }));

    menu.hover(0);
    assert_eq!(menu.index, MainRow::Trainer.index());
    menu.hover(display_index(MainRow::Ftp));
    assert_eq!(menu.index, MainRow::Ftp.index());
    menu.hover(0);
    assert_eq!(menu.index, MainRow::Ftp.index());

    menu.index = MainRow::Trainer.index();
    menu.handle(Command::Up, &snap());
    assert_eq!(menu.index, MainRow::Trainer.index());
    for _ in 0..MAIN_ROW_COUNT {
        let view = menu.view(&snap());
        assert!(!view.headers[view.selected]);
        menu.handle(Command::Down, &snap());
    }
    assert_eq!(menu.index, MainRow::OpenRidesFolder.index());
    menu.handle(Command::Down, &snap());
    assert_eq!(menu.index, MainRow::OpenRidesFolder.index());
}

#[test]
fn weight_and_difficulty_step_and_clamp() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.handle(Command::Down, &snap());
    menu.handle(Command::Down, &snap());
    let Action::Apply(settings) = menu.handle(Command::Left, &snap()) else {
        panic!("difficulty");
    };
    assert!((settings.trainer_difficulty - 0.45).abs() < 0.001);
    menu.index = MainRow::RiderWeight.index();
    let mut current = snap();
    current.settings = settings;
    let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
        panic!("weight");
    };
    assert!((settings.rider_mass_kg - 75.5).abs() < 0.01);
    current.settings.ftp_w = MAX_FTP_W;
    menu.index = MainRow::Ftp.index();
    let Action::Apply(settings) = menu.handle(Command::Right, &current) else {
        panic!("ftp");
    };
    assert_eq!(settings.ftp_w, MAX_FTP_W);
    menu.index = MainRow::Trainer.index();
    menu.handle(Command::Up, &current);
    assert_eq!(menu.index, MainRow::Trainer.index());
}

#[test]
fn pairing_lists_the_strongest_first_and_disconnect_is_the_last_row() {
    let ranked = rank(&snap().devices);
    assert_eq!(ranked[0].name, "Fake Neo 2T");
    assert_eq!(ranked[1].name, "Fake Kickr");
    let mut menu = MenuState::default();
    menu.open_main();
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::Scan
    ));
    let view = menu.view(&snap());
    assert_eq!(view.title, "Trainers");
    assert!(view.lines[0].contains("Fake Neo 2T"));
    assert!(view.lines[0].contains("strong"));
    assert!(view.lines[0].contains("power only, no resistance"));
    assert!(view.lines[1].contains("ok"));
    assert!(!view.lines[1].contains("power only"));
    menu.handle(Command::Down, &snap());
    menu.handle(Command::Down, &snap());
    menu.handle(Command::Down, &snap());
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::Disconnect
    ));
}

#[test]
fn bluetooth_failure_has_a_plain_hint() {
    let mut menu = MenuState::default();
    let mut offline = snap();
    offline.status_line = "Bluetooth unavailable: off".to_owned();
    offline.devices.clear();
    menu.open_main();
    menu.handle(Command::Accept, &offline);
    let view = menu.view(&offline);
    assert!(view.detail.contains("Bluetooth is unavailable"));
    menu.save_error = "Could not save settings: denied".to_owned();
    let view = menu.view(&snap());
    assert!(view.detail.contains("Could not save"));
}

#[test]
fn heart_settings_rows_render_and_step_to_auto() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::RestingHr.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::RestingHr)],
        "Resting HR    ◀ Auto ▶"
    );
    assert!(view.detail.contains("Karvonen"));

    let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
        panic!("resting hr");
    };
    assert_eq!(settings.resting_hr_bpm, Some(60));
    let mut next = snap();
    next.settings = settings;
    let view = menu.view(&next);
    assert_eq!(
        view.lines[display_index(MainRow::RestingHr)],
        "Resting HR    ◀ 60 bpm ▶"
    );

    menu.index = MainRow::MaxHr.index();
    let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
        panic!("max hr");
    };
    assert_eq!(settings.max_hr_bpm, Some(185));
    next.settings = settings.clone();
    let view = menu.view(&next);
    assert_eq!(
        view.lines[display_index(MainRow::MaxHr)],
        "Max HR    ◀ 185 bpm ▶"
    );

    menu.index = MainRow::ThresholdHr.index();
    let Action::Apply(settings) = menu.handle(Command::Right, &next) else {
        panic!("lthr");
    };
    assert_eq!(settings.lthr_bpm, Some(165));

    next.settings.resting_hr_bpm = Some(MIN_RESTING_HR_BPM);
    menu.index = MainRow::RestingHr.index();
    let Action::Apply(settings) = menu.handle(Command::Left, &next) else {
        panic!("clear resting");
    };
    assert!(settings.resting_hr_bpm.is_none());

    next.settings.lthr_bpm = Some(MIN_LTHR_BPM);
    menu.index = MainRow::ThresholdHr.index();
    let Action::Apply(settings) = menu.handle(Command::Left, &next) else {
        panic!("clear lthr");
    };
    assert!(settings.lthr_bpm.is_none());
}

#[test]
fn equal_signals_stay_in_name_order() {
    let devices = vec![
        Device {
            id: "b".to_owned(),
            name: "Beta".to_owned(),
            rssi_dbm: Some(-70),
            power_only: false,
            bars: 2,
            ftms: false,
            cycling_power: false,
            fec: false,
            remembered: false,
        },
        Device {
            id: "a".to_owned(),
            name: "Alpha".to_owned(),
            rssi_dbm: Some(-70),
            power_only: false,
            bars: 2,
            ftms: false,
            cycling_power: false,
            fec: false,
            remembered: false,
        },
    ];
    let ranked = rank(&devices);
    assert_eq!(ranked[0].name, "Alpha");
    assert_eq!(signal(None), "no signal");
    assert_eq!(signal(Some(-80)), "weak");
}

#[test]
fn steppers_and_heart_rate_use_the_value_gap() {
    let mut menu = MenuState::default();
    menu.open_main();
    let sample = snap();
    let settings = &sample.settings;
    let view = menu.view(&sample);
    assert_eq!(
        view.lines[display_index(MainRow::TrainerDifficulty)],
        format!(
            "Trainer difficulty    ◀ {}% ▶",
            (settings.trainer_difficulty * 100.0).round() as i32
        )
    );
    assert_eq!(
        view.lines[display_index(MainRow::RiderWeight)],
        format!("Rider weight    ◀ {:.1} kg ▶", settings.rider_mass_kg)
    );
    assert_eq!(
        view.lines[display_index(MainRow::BikeWeight)],
        format!("Bike weight    ◀ {:.1} kg ▶", settings.bike_mass_kg)
    );
    assert_eq!(
        view.lines[display_index(MainRow::Ftp)],
        format!("FTP    ◀ {} W ▶", settings.ftp_w)
    );
    assert_eq!(
        view.lines[display_index(MainRow::ViewDistance)],
        format!("View distance    ◀ {} m ▶", settings.view_distance_m)
    );
    assert_eq!(
        view.lines[display_index(MainRow::MusicVolume)],
        format!("Music volume    ◀ {}% ▶", settings.music_volume)
    );
    assert_eq!(
        view.lines[display_index(MainRow::AmbientVolume)],
        format!("Ambient sound    ◀ {}% ▶", settings.ambient_volume)
    );
    assert_eq!(
        view.lines[display_index(MainRow::EffectsVolume)],
        format!("Sound effects    ◀ {}% ▶", settings.effects_volume)
    );
    assert_eq!(
        view.lines[display_index(MainRow::AnnouncerVolume)],
        format!("Announcer volume    ◀ {}% ▶", settings.announcer_volume)
    );
    assert_eq!(
        view.lines[display_index(MainRow::TimeOfDay)],
        format!(
            "Time of day    ◀ {} ▶",
            crate::extras::time_label(&settings.time_of_day)
        )
    );
    assert_eq!(
        view.lines[display_index(MainRow::Weather)],
        format!(
            "Weather    ◀ {} ▶",
            crate::extras::weather_label(&settings.weather)
        )
    );
    assert_eq!(
        view.lines[display_index(MainRow::BotsCount)],
        format!(
            "Other riders    ◀ {} ▶",
            crate::extras::bots_label(settings.bots_count)
        )
    );
    assert_eq!(
        view.lines[display_index(MainRow::BotRiders)],
        "Bot riders    ◀ Classic ▶"
    );
    assert_eq!(
        view.lines[display_index(MainRow::BotPower)],
        "Bot power    ◀ 50% ▶"
    );
    assert_eq!(
        view.lines[display_index(MainRow::HeartRate)],
        "Heart rate    Pair strap"
    );
    assert_eq!(
        view.lines[display_index(MainRow::ThresholdHr)],
        "Threshold HR    ◀ Auto ▶"
    );

    let mut paired = sample.clone();
    paired.heart_line = "Connected".to_owned();
    let view = menu.view(&paired);
    assert_eq!(
        view.lines[display_index(MainRow::HeartRate)],
        "Heart rate    Connected"
    );
}

#[test]
fn direct_hardware_pages_close_and_settings_pages_return() {
    let mut menu = MenuState::default();
    menu.open_pairing();
    assert!(matches!(menu.handle(Command::Back, &snap()), Action::None));
    assert!(!menu.open);

    menu.open_heart();
    menu.handle(Command::Back, &snap());
    assert!(!menu.open);

    menu.open_main();
    menu.index = MainRow::Trainer.index();
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::Scan
    ));
    menu.handle(Command::Back, &snap());
    assert!(menu.open);
    assert_eq!(menu.page(), Page::Main);
    assert_eq!(menu.index, MainRow::Trainer.index());

    menu.index = MainRow::HeartRate.index();
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::OpenHeart
    ));
    menu.handle(Command::Back, &snap());
    assert!(menu.open);
    assert_eq!(menu.page(), Page::Main);
    assert_eq!(menu.index, MainRow::HeartRate.index());
}

#[test]
fn bot_power_row_steps_with_arrows() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::BotPower.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::BotPower)],
        "Bot power    ◀ 50% ▶"
    );

    if let Action::Apply(settings) = menu.handle(Command::Right, &snap()) {
        assert_eq!(settings.bot_power_pct, 55);
    } else {
        panic!("right from 50 should apply 55");
    }

    let mut at_min = snap();
    at_min.settings.bot_power_pct = pp_session::MIN_BOT_POWER_PCT;
    menu.index = MainRow::BotPower.index();
    if let Action::Apply(settings) = menu.handle(Command::Left, &at_min) {
        assert_eq!(settings.bot_power_pct, pp_session::MIN_BOT_POWER_PCT);
    } else {
        panic!("left from 1 should stay 1");
    }

    let mut at_five = snap();
    at_five.settings.bot_power_pct = 5;
    menu.index = MainRow::BotPower.index();
    if let Action::Apply(settings) = menu.handle(Command::Left, &at_five) {
        assert_eq!(settings.bot_power_pct, 1);
    } else {
        panic!("left from 5 should land on 1");
    }

    let mut at_max = snap();
    at_max.settings.bot_power_pct = pp_session::MAX_BOT_POWER_PCT;
    menu.index = MainRow::BotPower.index();
    if let Action::Apply(settings) = menu.handle(Command::Right, &at_max) {
        assert_eq!(settings.bot_power_pct, pp_session::MAX_BOT_POWER_PCT);
    } else {
        panic!("right from 100 should stay 100");
    }

    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::None
    ));
}

#[test]
fn bot_riders_row_toggles_with_accept_and_arrows() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::BotRiders.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::BotRiders)],
        "Bot riders    ◀ Classic ▶"
    );
    assert!(view.detail.contains("Penguin, Goblin"));

    if let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) {
        assert_eq!(settings.bot_riders, "all");
    } else {
        panic!("accept should apply all riders");
    }

    let mut snap_all = snap();
    snap_all.settings.bot_riders = "all".to_owned();
    if let Action::Apply(settings) = menu.handle(Command::Right, &snap_all) {
        assert_eq!(settings.bot_riders, "classic");
    } else {
        panic!("right should toggle bot riders");
    }
}

#[test]
fn announcer_row_cycles_with_accept_and_arrows() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::Announcer.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::Announcer)],
        "Announcer    ◀ Male ▶"
    );
    assert!(view.detail.contains("Puck"));
    assert!(view.detail.contains("Zephyr"));
    assert!(view.detail.contains("Reduced"));

    if let Action::Apply(settings) = menu.handle(Command::Accept, &snap()) {
        assert_eq!(settings.announcer, "male_reduced");
    } else {
        panic!("accept should step announcer to male reduced");
    }

    let mut snap_male = snap();
    snap_male.settings.announcer = "male".to_owned();
    if let Action::Apply(settings) = menu.handle(Command::Right, &snap_male) {
        assert_eq!(settings.announcer, "male_reduced");
    } else {
        panic!("right should step announcer to male reduced");
    }

    let mut snap_female = snap();
    snap_female.settings.announcer = "female_reduced".to_owned();
    menu.index = MainRow::Announcer.index();
    if let Action::Apply(settings) = menu.handle(Command::Left, &snap_female) {
        assert_eq!(settings.announcer, "female");
    } else {
        panic!("left should step announcer back to female");
    }
}

#[test]
fn announcer_volume_steps_and_defaults_loud() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::AnnouncerVolume.index();
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[display_index(MainRow::AnnouncerVolume)],
        "Announcer volume    ◀ 95% ▶"
    );
    if let Action::Apply(settings) = menu.handle(Command::Left, &snap()) {
        assert_eq!(settings.announcer_volume, 90);
    } else {
        panic!("left should lower announcer volume");
    }
}

#[test]
fn cast_row_uses_the_four_space_gap() {
    let mut menu = MenuState::default();
    menu.open_main();
    let view = menu.view(&snap());
    let line = &view.lines[display_index(MainRow::CastTv)];
    assert_eq!(line, "Cast to TV    Off");
    assert!(!line.contains(':'));

    let mut connecting = snap();
    connecting.cast.phase = CastPhase::Connecting {
        device_name: "Kitchen TV".to_owned(),
    };
    let view = menu.view(&connecting);
    assert_eq!(
        view.lines[display_index(MainRow::CastTv)],
        "Cast to TV    Connecting to Kitchen TV…"
    );

    let mut casting = snap();
    casting.cast.phase = CastPhase::Casting {
        device_name: "Living Room TV".to_owned(),
        width: 1920,
        height: 1080,
    };
    let view = menu.view(&casting);
    assert_eq!(
        view.lines[display_index(MainRow::CastTv)],
        "Cast to TV    Living Room TV (1080p)"
    );

    let mut failed = snap();
    failed.cast.phase = CastPhase::Error("no route".to_owned());
    let view = menu.view(&failed);
    assert_eq!(
        view.lines[display_index(MainRow::CastTv)],
        "Cast to TV    Error"
    );

    menu.index = MainRow::CastTv.index();
    menu.handle(Command::Accept, &snap());
    let view = menu.view(&snap());
    assert_eq!(
        view.lines[0],
        format!("Cast quality    {}", CastQuality::default().label())
    );
    assert!(view.lines[0].starts_with("Cast quality    "));
    assert!(!view.lines[0].contains("Cast quality:"));
}

#[test]
fn cast_page_opens_toggles_quality_and_controls_devices() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.index = MainRow::CastTv.index();
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::OpenCast
    ));
    assert_eq!(menu.page(), Page::Cast);

    let Action::Apply(settings) = menu.handle(Command::Right, &snap()) else {
        panic!("cast quality");
    };
    assert_eq!(settings.cast_quality, "720p");

    let mut with_720 = snap();
    with_720.settings.cast_quality = "720p".to_owned();
    let Action::Apply(settings) = menu.handle(Command::Accept, &with_720) else {
        panic!("cast quality accept");
    };
    assert_eq!(settings.cast_quality, "1080p");

    menu.index = 1;
    assert!(matches!(
        menu.handle(Command::Accept, &snap()),
        Action::ScanCast
    ));

    let mut discovered = snap();
    discovered.cast.devices.push(CastDeviceInfo {
        id: "cast-living-room".to_owned(),
        name: "Living Room TV".to_owned(),
        model: "Chromecast".to_owned(),
        host: "192.168.1.50".to_owned(),
        port: 8009,
    });
    menu.handle(Command::Down, &discovered);
    let Action::StartCast(id) = menu.handle(Command::Accept, &discovered) else {
        panic!("start cast");
    };
    assert_eq!(id, "cast-living-room");

    let mut failed = discovered.clone();
    failed.cast.phase = CastPhase::Error("TV stopped playback".to_owned());
    failed.cast.last_device = Some(failed.cast.devices[0].clone());
    failed.cast.devices.clear();
    let view = menu.view(&failed);
    assert!(view.warn);
    assert_eq!(view.detail, "TV stopped playback");
    assert_eq!(view.lines[1], "Reset Cast");
    assert!(
        view.lines
            .iter()
            .any(|line| line.contains("Living Room TV"))
    );
    menu.page = Page::Cast;
    menu.index = 1;
    assert!(matches!(
        menu.handle(Command::Accept, &failed),
        Action::ResetCast
    ));
    let mut after_settings = failed.clone();
    after_settings.cast.phase = CastPhase::Error("sender session is closed".to_owned());
    after_settings.cast.error = Some("sender session is closed".to_owned());
    after_settings.cast.devices.clear();
    after_settings.cast.last_device = Some(CastDeviceInfo {
        id: "cast-living-room".to_owned(),
        name: "Living Room TV".to_owned(),
        model: "Chromecast".to_owned(),
        host: "192.168.1.50".to_owned(),
        port: 8009,
    });
    menu.page = Page::Cast;
    menu.index = 1;
    let view = menu.view(&after_settings);
    assert_eq!(view.lines[1], "Reset Cast");
    menu.index = 2;
    let Action::StartCast(id) = menu.handle(Command::Accept, &failed) else {
        panic!("start cast after error with empty scan");
    };
    assert_eq!(id, "cast-living-room");

    let mut casting = discovered.clone();
    casting.cast.phase = CastPhase::Casting {
        device_name: "Living Room TV".to_owned(),
        width: 1920,
        height: 1080,
    };
    menu.page = Page::Cast;
    menu.index = 1;
    assert!(menu.view(&casting).detail.contains("Real-time mirroring"));
    casting.cast.stream_url = Some("http://localhost/cast/stream.m3u8".into());
    assert!(menu.view(&casting).detail.contains("local screen"));
    assert!(matches!(
        menu.handle(Command::Accept, &casting),
        Action::StopCast
    ));

    menu.page = Page::Cast;
    menu.index = 0;
    assert!(matches!(
        menu.handle(Command::Back, &casting),
        Action::CloseCast
    ));
    assert_eq!(menu.page(), Page::Main);
    assert_eq!(menu.index, MainRow::CastTv.index());
}

#[test]
fn running_dashboard_url_exposes_menu_qr() {
    let mut menu = MenuState::default();
    menu.open_main();
    let mut sample = snap();
    sample.dashboard = DashboardRun::Running;
    sample.dashboard_urls = vec!["http://192.168.1.20:7878/".to_owned()];
    let view = menu.view(&sample);
    let grid = view.dashboard_qr.expect("dashboard QR");
    assert!(grid.modules_per_side > 21);
    assert!(crate::qr::symbol_has_finder_corners(&grid));
}

#[test]
fn dashboard_menu_qr_only_when_running_with_url() {
    let mut menu = MenuState::default();
    menu.open_main();
    let url = "http://192.168.1.20:7878/".to_owned();

    let mut off = snap();
    off.dashboard_urls = vec![url.clone()];
    off.dashboard = DashboardRun::Off;
    assert!(menu.view(&off).dashboard_qr.is_none());

    let mut starting = snap();
    starting.dashboard = DashboardRun::Starting;
    starting.dashboard_urls = vec![url.clone()];
    assert!(menu.view(&starting).dashboard_qr.is_none());

    let mut failed = snap();
    failed.dashboard = DashboardRun::Failed;
    failed.dashboard_urls = vec![url.clone()];
    assert!(menu.view(&failed).dashboard_qr.is_none());

    let mut running_empty = snap();
    running_empty.dashboard = DashboardRun::Running;
    assert!(menu.view(&running_empty).dashboard_qr.is_none());

    let mut running = snap();
    running.dashboard = DashboardRun::Running;
    running.dashboard_urls = vec![url];
    assert!(menu.view(&running).dashboard_qr.is_some());
}

#[test]
fn view_distance_steps_by_128_and_clamps() {
    let mut menu = MenuState::default();
    menu.open_main();
    menu.hover(display_index(MainRow::ViewDistance));

    let mut sample = snap();
    sample.settings.view_distance_m = 1024;
    assert_eq!(
        menu.view(&sample).lines[display_index(MainRow::ViewDistance)],
        "View distance    ◀ 1024 m ▶"
    );

    let right = menu.handle(Command::Right, &sample);
    let settings = match right {
        Action::Apply(settings) => settings,
        other => panic!("expected apply, got {other:?}"),
    };
    assert_eq!(settings.view_distance_m, 1152);

    sample.settings.view_distance_m = MIN_VIEW_DISTANCE_M;
    let left = menu.handle(Command::Left, &sample);
    let settings = match left {
        Action::Apply(settings) => settings,
        other => panic!("expected apply, got {other:?}"),
    };
    assert_eq!(settings.view_distance_m, MIN_VIEW_DISTANCE_M);

    sample.settings.view_distance_m = MAX_VIEW_DISTANCE_M;
    let right = menu.handle(Command::Right, &sample);
    assert!(
        matches!(right, Action::Apply(settings) if settings.view_distance_m == MAX_VIEW_DISTANCE_M)
    );
}
