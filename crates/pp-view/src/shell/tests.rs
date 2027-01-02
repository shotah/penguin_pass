use super::super::rows::{metrics_record_base_name, metrics_route_label, row};
use super::*;
use crate::menu::{Action, Command, MainRow, Snapshot};
use crate::shell::{
    CourseCard, CourseLoadStage, METRICS_ROW_CAP, MetricsEffort, MetricsRecord, MetricsSnapshot,
    Screen, ShellEffect, ShellNet, WorkoutEntry, course_card_facts, course_loading_banner,
    course_picker_blurb_wrap_width, course_picker_columns, course_picker_inner_width_at_design,
    course_picker_name_fits, ftp_test_title, generator_field_row, metrics_rows, plan_workout_rows,
    summary_ftp_offer_w, summary_lap_row, summary_rows, trends_chart, trends_rows,
};
use pp_session::{
    CoachSnapshot, CriticalPower, GeneratorField, HeartProfile, LapRecord, PeakPowerCurve,
    RideLogEntry, RideSummary, Settings, TrendDirection,
};

fn title_view(shell: &Shell) -> crate::shell::ShellView {
    shell.view("Penguin Pass", "Searching", "5.0 km", &[], "", "72 bpm")
}

fn title_labels(shell: &Shell) -> Vec<String> {
    title_view(shell)
        .rows
        .into_iter()
        .map(|row| row.label)
        .collect()
}

fn focused_title_label(shell: &Shell) -> String {
    let view = title_view(shell);
    view.rows
        .get(view.selected)
        .map(|row| row.label.clone())
        .unwrap_or_default()
}

fn title_down_to(shell: &mut Shell, label: &str) {
    let labels = title_labels(shell);
    let target = labels
        .iter()
        .position(|row| row == label)
        .unwrap_or_else(|| panic!("title row {label} missing from {labels:?}"));
    let start = title_view(shell).selected;
    let steps = if target >= start {
        target - start
    } else {
        labels.len() - start + target
    };
    for _ in 0..steps {
        shell.handle(Command::Down, true, &snap(), &[]);
    }
    assert_eq!(focused_title_label(shell), label);
}

fn snap() -> Snapshot {
    Snapshot {
        settings: Settings::default(),
        status_line: "Simulated rider".to_owned(),
        dashboard: pp_session::DashboardRun::Off,
        dashboard_urls: Vec::new(),
        dashboard_error: None,
        devices: Vec::new(),
        music_report: String::new(),
        phase: pp_session::LinkPhase::Idle,
        failure_reason: String::new(),
        connected_name: String::new(),
        controller_status: crate::menu::ControllerStatus::default(),
        straps: Vec::new(),
        heart_line: String::new(),
        heart_radio_expected: true,
        riders: Vec::new(),
        kits: Vec::new(),
        bikes: Vec::new(),
        strava: crate::extras::StravaRow::Connect,
        in_group: false,
        steam_invites: false,
        cast: pp_session::CastSnapshot::default(),
    }
}

#[test]
fn title_starts_the_ride_and_quit_confirms() {
    let mut shell = Shell::new(false);
    assert_eq!(shell.screen(), Screen::Title);
    assert!(!shell.shows_hud());
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::BeginRide
    ));
    assert!(shell.shows_hud());
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    let view = shell.view("Penguin Pass", "Not paired", "", &[], "", "72 bpm");
    assert_eq!(view.rows[0].label, "Resume");
    assert_eq!(view.rows[1].label, "Trainer");
    assert_eq!(view.rows[1].detail, "Not paired");
    assert_eq!(view.rows[2].detail, "72 bpm");
    assert_eq!(view.rows[view.rows.len() - 2].label, "Restart ride");
    assert_eq!(view.rows.last().expect("end").label, "End ride");
    let end = view.rows.len() - 1;
    for _ in 0..end {
        shell.handle(Command::Down, true, &snap(), &[]);
    }
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::ConfirmEnd);
    shell.handle(Command::Right, true, &snap(), &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::EndRide
    ));
    assert_eq!(shell.screen(), Screen::Summary);
    shell.handle(Command::Down, true, &snap(), &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::BackToTitle
    ));
    assert_eq!(shell.screen(), Screen::Title);
    assert!(!shell.shows_hud());
}

#[test]
fn hover_reaches_summary_extra_rows() {
    let mut shell = Shell::new(false);
    shell.screen = Screen::Summary;
    shell.set_summary_extra(true, Some(200));
    shell.hover(3);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 3);
    shell.hover(4);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 4);
}

#[test]
fn a_fresh_press_wraps_and_a_hold_stops() {
    let mut shell = Shell::new(false);
    let last = shell.view("", "", "", &[], "", "").rows.len() - 1;
    shell.title_index = last;
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(shell.title_index, 0);
    shell.title_index = last;
    shell.handle(Command::Down, false, &snap(), &[]);
    assert_eq!(shell.title_index, last);
}

#[test]
fn skip_title_starts_on_the_ride_and_back_does_nothing_on_the_title() {
    let shell = Shell::new(true);
    assert_eq!(shell.screen(), Screen::Riding);
    let mut shell = Shell::new(false);
    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Title);
    let view = shell.view("Penguin Pass", "Searching", "5.0 km", &[], "", "");
    let labels: Vec<&str> = view.rows.iter().map(|row| row.label.as_str()).collect();
    assert_eq!(
        labels,
        [
            "Start ride",
            "Course",
            "Workout",
            "Cast to TV",
            "Trainer",
            "Heart rate",
            "Rider",
            "Ride together",
            "Stats",
            "Settings",
            "Quit",
        ]
    );
    let course = view
        .rows
        .iter()
        .find(|row| row.label == "Course")
        .expect("course");
    assert_eq!(course.detail, "Penguin Pass");
    let rider = view
        .rows
        .iter()
        .find(|row| row.label == "Rider")
        .expect("rider");
    assert_eq!(rider.detail, "Nils · Default");
    let trainer = view
        .rows
        .iter()
        .find(|row| row.label == "Trainer")
        .expect("trainer");
    assert_eq!(trainer.detail, "Searching");
    assert!(view.rows.iter().all(|row| row.label != "Rider & bike"));
    assert_eq!(view.rows.last().expect("quit").label, "Quit");
}

#[test]
fn a_pad_reaches_workout_progress_pause_and_the_summary() {
    let mut shell = Shell::new(false);
    shell.set_workouts(
        "Free ride",
        vec![row("Free ride", ""), row("Easy spin", "30 min")],
        vec![
            WorkoutEntry::FreeRide,
            WorkoutEntry::Workout("easy".to_owned()),
        ],
    );
    title_down_to(&mut shell, "Workout");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Workout);
    shell.handle(Command::Down, true, &snap(), &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::SelectWorkout(Some(id)) if id == "easy"
    ));
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(shell.title_index, 0);
    title_down_to(&mut shell, "Workout");
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Workout);
    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Title);
    assert!(shell.focus_title_label("Progress"));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Progress);
    shell.set_progress(
        vec![row("Rides", "1"), row("First splash", "Earned")],
        vec![String::new(), "Finish a ride.".to_owned()],
    );
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
    shell.handle(Command::Up, true, &snap(), &[]);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 0);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    shell.title_index = 0;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::BeginRide
    ));
    assert!(shell.shows_hud());
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    shell.pause_index = 4;
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Progress);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    shell.set_workout_active(true);
    let workout_pause = shell.view("", "Paired", "", &[], "", "");
    assert_eq!(workout_pause.rows[1].label, "Intensity −5%");
    assert_eq!(workout_pause.rows[2].label, "Intensity +5%");
    assert_eq!(workout_pause.rows[3].label, "Skip interval");
    assert_eq!(workout_pause.rows[4].detail, "Paired");
    shell.pause_index = 1;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::WorkoutBias(-5)
    ));
    shell.pause_index = 2;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::WorkoutBias(5)
    ));
    shell.pause_index = 3;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::SkipWorkout
    ));
    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::Resume
    ));
    assert_eq!(shell.screen(), Screen::Riding);
    shell.screen = Screen::Summary;
    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::BackToTitle
    ));
    assert_eq!(shell.screen(), Screen::Title);
    assert!(!shell.shows_hud());
}

#[test]
fn settings_from_the_title_cycles_the_new_rows_and_back_returns() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Settings");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Settings);
    shell.menu_mut().focus_main_row(MainRow::TimeOfDay);
    let ShellEffect::Menu(Action::Apply(settings)) =
        shell.handle(Command::Right, true, &snap(), &[])
    else {
        panic!("time of day");
    };
    assert_eq!(settings.time_of_day, "day");
    shell.menu_mut().focus_main_row(MainRow::Weather);
    let ShellEffect::Menu(Action::Apply(settings)) =
        shell.handle(Command::Right, true, &snap(), &[])
    else {
        panic!("weather");
    };
    assert_eq!(settings.weather, "auto");
    shell.menu_mut().focus_main_row(MainRow::BotsCount);
    let ShellEffect::Menu(Action::Apply(settings)) =
        shell.handle(Command::Left, true, &snap(), &[])
    else {
        panic!("riders");
    };
    assert_eq!(settings.bots_count, 4);
    shell.menu_mut().focus_main_row(MainRow::Strava);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::Menu(Action::Strava)
    ));
    shell.menu_mut().focus_main_row(MainRow::StravaAutoUpload);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::Menu(Action::Apply(_))
    ));
    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::Menu(Action::None)
    ));
    assert_eq!(shell.screen(), Screen::Title);
    assert!(shell.holds_rider());
}

#[test]
fn the_title_course_row_shows_reverse_and_the_picker_toggles_it() {
    let mut shell = Shell::new(false);
    let titled = shell.view(
        "Penguin Pass (Reverse)",
        "Not paired",
        "5.0 km",
        &[],
        "",
        "",
    );
    let course = titled
        .rows
        .iter()
        .find(|row| row.label == "Course")
        .expect("course");
    assert_eq!(course.detail, "Penguin Pass (Reverse)");
    assert!(titled.rows.iter().any(|row| row.label == "Ride together"));

    shell.handle(Command::Down, true, &snap(), &course_cards(8));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Course);
    shell.open_course_picker(0, false);
    let cards = course_cards(8);
    let opened = shell.view("Penguin Pass", "", "", &cards, "", "");
    assert_eq!(opened.rows[0].label, "Direction");
    assert_eq!(opened.rows[0].detail, "Forward");
    assert_eq!(opened.selected, 1);
    assert_eq!(opened.rows[1].label, "Course 0");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
        ShellEffect::PickCourse(0)
    ));
    assert_eq!(shell.screen(), Screen::Title);

    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Course);
    shell.open_course_picker(0, false);
    shell.handle(Command::Up, true, &snap(), &course_cards(8));
    let at_direction = shell.view("Penguin Pass", "", "", &cards, "", "");
    assert_eq!(at_direction.selected, 0);
    let direction_row = at_direction
        .rows
        .iter()
        .find(|row| row.label == "Direction")
        .expect("direction");
    assert_eq!(direction_row.detail, "Forward");
    assert_eq!(
        at_direction.detail,
        "Left, right, or accept flips direction for your next pick."
    );
    shell.handle(Command::Up, false, &snap(), &course_cards(8));
    assert_eq!(
        shell.view("Penguin Pass", "", "", &cards, "", "").selected,
        0
    );
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Course);
    assert_eq!(
        shell
            .view("Penguin Pass", "", "", &cards, "", "")
            .rows
            .iter()
            .find(|row| row.label == "Direction")
            .expect("direction")
            .detail,
        "Reverse"
    );
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    assert!(matches!(
        shell.handle(Command::Left, true, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    assert!(matches!(
        shell.handle(Command::Right, false, &snap(), &course_cards(8)),
        ShellEffect::None
    ));
    shell.show_course_reversed(true);
    let reversed = shell.view("Penguin Pass (Reverse)", "", "", &cards, "", "");
    assert_eq!(
        reversed
            .rows
            .iter()
            .find(|row| row.label == "Direction")
            .expect("direction")
            .detail,
        "Reverse"
    );

    shell.course_index = 1;
    shell.handle(Command::Up, true, &snap(), &course_cards(8));
    assert_eq!(
        shell.view("Penguin Pass", "", "", &cards, "", "").selected,
        0
    );
    shell.course_index = 2;
    assert!(matches!(
        shell.handle(Command::Left, true, &snap(), &course_cards(8)),
        ShellEffect::Reroll(1)
    ));
    shell.open_course_picker(3, true);
    assert_eq!(shell.course_index, 4);
    assert!(shell.course_reversed());
}

#[test]
fn the_workout_picker_reaches_every_plan() {
    let mut shell = Shell::new(false);
    let mut rows = vec![row("Free ride", "")];
    let mut entries = vec![WorkoutEntry::FreeRide];
    for index in 0..15 {
        rows.push(row(
            &format!("Workout {index}"),
            "45 min · 58 TSS · IF 0.88 · 540 kJ",
        ));
        entries.push(WorkoutEntry::Workout(format!("w{index}")));
    }
    shell.set_workouts("Free ride", rows, entries);
    for _ in 0..2 {
        shell.handle(Command::Down, true, &snap(), &[]);
    }
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Workout);
    for _ in 0..15 {
        shell.handle(Command::Down, true, &snap(), &[]);
    }
    let view = shell.view("", "", "", &[], "", "");
    assert_eq!(view.rows.len(), 16);
    assert_eq!(view.selected, 15);
    assert_eq!(
        view.detail,
        "Free ride, FTP test, a plan, or a workout. Accept selects it for your next ride."
    );
    assert!(view.rows[15].detail.contains("TSS"));
    assert!(view.rows[15].detail.contains("IF"));
    assert!(view.rows[15].detail.contains("kJ"));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::SelectWorkout(Some(id)) if id == "w14"
    ));
}

#[test]
fn title_ride_together_opens_the_hub() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Ride together");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::OpenTogether
    ));
    assert_eq!(shell.screen(), Screen::Title);
}

#[test]
fn pause_group_rows_and_rider_list() {
    let mut shell = Shell::new(true);
    shell.handle(Command::Back, true, &snap(), &[]);
    let solo = shell.view("", "Not paired", "", &[], "", "72 bpm");
    assert_eq!(solo.detail, "The ride keeps going underneath.");
    assert_eq!(
        solo.rows
            .iter()
            .map(|row| row.label.as_str())
            .collect::<Vec<_>>(),
        [
            "Resume",
            "Trainer",
            "Heart rate",
            "Settings",
            "Progress",
            "Restart ride",
            "End ride",
        ]
    );
    assert_eq!(solo.rows[1].detail, "Not paired");
    assert_eq!(solo.rows[2].detail, "72 bpm");
    let mut snap = snap();
    snap.in_group = true;
    snap.steam_invites = true;
    shell.set_net(ShellNet {
        in_group: true,
        steam_invites: true,
    });
    let grouped = shell.view("", "", "", &[], "", "");
    assert_eq!(
        grouped.detail,
        "The ride keeps going. Other riders do not pause."
    );
    assert_eq!(grouped.rows[1].label, "Riders");
    assert_eq!(grouped.rows[2].label, "Invite");
    assert_eq!(grouped.rows[3].label, "Leave group");
    assert!(grouped.rows.iter().all(|row| row.label != "Restart ride"));
    assert_eq!(grouped.rows.last().expect("end").label, "End ride");
    shell.set_net_riders(vec![row("Ada", "+12 m"), row("Bea", "+40 m")]);
    shell.set_net(ShellNet {
        in_group: snap.in_group,
        steam_invites: snap.steam_invites,
    });
    shell.handle(Command::Down, true, &snap, &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap, &[]),
        ShellEffect::OpenNetRiders
    ));
    assert_eq!(shell.screen(), Screen::NetRiders);
    shell.handle(Command::Down, true, &snap, &[]);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
    let pause_focus = shell.pause_index;
    shell.handle(Command::Back, true, &snap, &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    assert_eq!(shell.pause_index, pause_focus);
    assert_eq!(
        shell.view("", "", "", &[], "", "").rows[shell.pause_index].label,
        "Riders"
    );
    shell.pause_index = 2;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap, &[]),
        ShellEffect::NetInvite
    ));
    shell.pause_index = 3;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap, &[]),
        ShellEffect::LeaveNetGroup
    ));
}

#[test]
fn summary_lists_group_race_results() {
    let mut shell = Shell::new(false);
    shell.set_summary_results(vec![
        "1  Ada  20:03  186 W".to_owned(),
        "2  Bea  20:15".to_owned(),
    ]);
    shell.screen = Screen::Summary;
    let view = shell.view("", "", "", &[], "12 km · 240 W avg", "");
    assert!(view.detail.contains("12 km"));
    assert!(view.detail.contains("1  Ada  20:03  186 W"));
    assert!(view.detail.contains("2  Bea  20:15"));
}

fn course_cards(count: usize) -> Vec<CourseCard> {
    (0..count)
        .map(|index| CourseCard {
            name: format!("Course {index}"),
            length_m: 5_000.0,
            ascent_m: 120.0,
            max_grade_pct: 8.0,
            profile: vec![(0.0, 0.0), (5_000.0, 40.0)],
            rerollable: index > 0,
            endless: false,
            generator: false,
        })
        .collect()
}

#[test]
fn generator_steppers_use_value_gap_rows() {
    let draft = pp_session::CourseChoice::catalog_generator();
    let row = generator_field_row(GeneratorField::Theme, &draft);
    assert_eq!(row.label, "Theme");
    assert_eq!(row.detail, "◀ Alpine ▶");
}

fn generator_card_catalog() -> Vec<CourseCard> {
    vec![CourseCard {
        name: "Random closed loop".to_owned(),
        length_m: 10_000.0,
        ascent_m: 200.0,
        max_grade_pct: 6.0,
        profile: vec![],
        rerollable: true,
        endless: false,
        generator: true,
    }]
}

fn open_generator_shell(catalog_index: usize) -> Shell {
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    let choice = pp_session::CourseChoice::catalog_generator();
    shell.open_generator_editor(catalog_index, choice);
    shell
}

#[test]
fn generator_field_steps_emit_none_and_keep_preview_on_theme() {
    let mut shell = open_generator_shell(0);
    assert!(shell.generator_preview_current());
    let before = shell.generator_draft().unwrap().clone();
    shell.course_index = 1;
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &generator_card_catalog()),
        ShellEffect::None
    ));
    assert!(shell.generator_preview_current());
    assert_ne!(
        shell.generator_draft().unwrap().theme_name(),
        before.theme_name()
    );
    assert!(!matches!(
        shell.handle(Command::Right, false, &snap(), &generator_card_catalog()),
        ShellEffect::RefreshGenerator(_)
    ));
}

#[test]
fn generator_distance_and_seed_accept_held_repeats() {
    let mut shell = open_generator_shell(0);
    shell.course_index = 2;
    let km = match shell.generator_draft().unwrap() {
        pp_session::CourseChoice::Generated { distance_km, .. } => *distance_km,
        _ => panic!("generated"),
    };
    shell.handle(Command::Right, false, &snap(), &generator_card_catalog());
    let after = match shell.generator_draft().unwrap() {
        pp_session::CourseChoice::Generated { distance_km, .. } => *distance_km,
        _ => panic!("generated"),
    };
    assert_ne!(km, after);

    shell.course_index = 3;
    shell.handle(Command::Right, false, &snap(), &generator_card_catalog());
    assert!(matches!(
        shell.handle(Command::Right, false, &snap(), &generator_card_catalog()),
        ShellEffect::None
    ));
}

#[test]
fn generator_terrain_requires_fresh_press() {
    let mut shell = open_generator_shell(0);
    let before = shell.generator_draft().unwrap().clone();
    shell.handle(Command::Right, false, &snap(), &generator_card_catalog());
    assert_eq!(shell.generator_draft().unwrap(), &before);
}

#[test]
fn generator_preview_row_requests_refresh_when_stale() {
    let mut shell = open_generator_shell(0);
    shell.course_index = 3;
    shell.handle(Command::Right, true, &snap(), &generator_card_catalog());
    assert!(!shell.generator_preview_current());
    shell.course_index = 4;
    let effect = shell.handle(Command::Accept, true, &snap(), &generator_card_catalog());
    let ShellEffect::RefreshGenerator(choice) = effect else {
        panic!("expected refresh, got {effect:?}");
    };
    assert_eq!(choice, *shell.generator_draft().unwrap());
    assert!(shell.screen() == Screen::Course && shell.generator_draft().is_some());
}

#[test]
fn generator_preview_skips_when_current_or_building() {
    let mut shell = open_generator_shell(0);
    shell.course_index = 4;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &generator_card_catalog()),
        ShellEffect::None
    ));
    shell.course_index = 3;
    shell.handle(Command::Right, true, &snap(), &generator_card_catalog());
    shell.course_index = 4;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &generator_card_catalog()),
        ShellEffect::RefreshGenerator(_)
    ));
    shell.course_index = 4;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &generator_card_catalog()),
        ShellEffect::None
    ));
}

#[test]
fn generator_build_commits_and_cancel_returns_to_catalog_card() {
    let mut shell = open_generator_shell(2);
    shell.course_index = 5;
    let draft = shell.generator_draft().unwrap().clone();
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &generator_card_catalog()),
        ShellEffect::CommitGenerator { index: 2, choice } if choice == draft
    ));
    assert_eq!(shell.screen(), Screen::Title);

    let mut shell = open_generator_shell(2);
    shell.course_index = 6;
    shell.handle(Command::Accept, true, &snap(), &generator_card_catalog());
    assert!(shell.generator_draft().is_none());
    assert_eq!(shell.screen(), Screen::Course);
    assert_eq!(shell.course_index, 3);

    let mut shell = open_generator_shell(2);
    shell.handle(Command::Back, true, &snap(), &generator_card_catalog());
    assert_eq!(shell.course_index, 3);
}

#[test]
fn generator_editor_rows_and_footer_strings() {
    let shell = open_generator_shell(0);
    let view = shell.view("", "", "", &[], "", "");
    assert_eq!(
        view.rows
            .iter()
            .map(|r| r.label.as_str())
            .collect::<Vec<_>>(),
        [
            "Terrain",
            "Theme",
            "Distance",
            "Seed",
            "Preview route",
            "Build route",
            "Cancel"
        ]
    );
    assert_eq!(view.rows[4].detail, "Up to date");

    let mut shell = open_generator_shell(0);
    shell.course_index = 3;
    shell.handle(Command::Right, true, &snap(), &generator_card_catalog());
    assert_eq!(
        shell.view("", "", "", &[], "", "").detail,
        "Left and right adjust the row. Nothing is built until you preview or build."
    );
    shell.course_index = 4;
    assert_eq!(
        shell.view("", "", "", &[], "", "").detail,
        "Accept shows the map, climbing, and grades for these settings."
    );
    shell.course_index = 5;
    assert_eq!(
        shell.view("", "", "", &[], "", "").detail,
        "Accept builds this closed loop and returns to the title."
    );
    shell.course_index = 6;
    assert_eq!(
        shell.view("", "", "", &[], "", "").detail,
        "Accept discards your changes and returns to the course list."
    );
}

#[test]
fn generator_catalog_card_does_not_reroll_endless_still_does() {
    let cards = generator_card_catalog();
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    shell.course_index = 1;
    assert!(matches!(
        shell.handle(Command::Left, true, &snap(), &cards),
        ShellEffect::None
    ));

    let mut endless = course_cards(1);
    endless[0].endless = true;
    endless[0].rerollable = true;
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    shell.course_index = 1;
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &endless),
        ShellEffect::Reroll(0)
    ));
}

#[test]
fn generator_pane_and_finish_preview() {
    let shell = open_generator_shell(0);
    let pane = shell.generator_pane().expect("pane");
    assert_eq!(pane.heading, "Rolling 10 km");
    assert!(!pane.description.is_empty());
    assert!(pane.pending_meta.is_none());
    assert!(shell.generator_preview_current());

    let mut shell = open_generator_shell(0);
    shell.course_index = 3;
    shell.handle(Command::Right, true, &snap(), &generator_card_catalog());
    let stale = shell.generator_pane().expect("pane");
    assert!(
        stale
            .pending_meta
            .as_ref()
            .unwrap()
            .contains("Not previewed")
    );
    assert!(stale.description.contains("Preview route shows the map"));

    shell.course_index = 4;
    shell.handle(Command::Accept, true, &snap(), &generator_card_catalog());
    let building = shell.generator_pane().expect("pane");
    assert!(
        building
            .pending_meta
            .as_ref()
            .unwrap()
            .contains("Building preview")
    );

    shell.finish_generator_preview(None);
    assert!(shell.generator_draft().is_some());
    let draft = shell.generator_draft().unwrap().clone();
    shell.finish_generator_preview(Some(draft));
    assert!(shell.generator_preview_current());
    let after_building = shell.generator_pane().expect("pane");
    assert!(after_building.pending_meta.is_none());

    let mut shell = open_generator_shell(0);
    shell.open_course_picker(1, false);
    assert!(shell.generator_draft().is_none());
    assert!(shell.generator_pane().is_none());
}

#[test]
fn course_picker_lists_longest_builtin_name_without_trimming_the_label() {
    let inner = course_picker_inner_width_at_design();
    let (list, _preview) = course_picker_columns(inner);
    assert!(course_picker_name_fits(list, "Welcome to the Jungle"));
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    let card = CourseCard {
        name: "Welcome to the Jungle".to_owned(),
        length_m: 12_000.0,
        ascent_m: 280.0,
        max_grade_pct: 8.0,
        profile: vec![],
        rerollable: false,
        endless: false,
        generator: false,
    };
    let view = shell.view("", "", "", std::slice::from_ref(&card), "", "");
    assert_eq!(view.rows[0].label, "Direction");
    assert_eq!(view.rows[1].label, "Welcome to the Jungle");
    assert_eq!(view.rows[1].detail, course_card_facts(&card));
}

#[test]
fn course_picker_blurb_wrap_width_matches_preview_column_at_design() {
    let inner = course_picker_inner_width_at_design();
    let (_list, preview) = course_picker_columns(inner);
    assert!(course_picker_blurb_wrap_width(preview) >= 80.0);
}

#[test]
fn endless_course_card_shows_endless_instead_of_preview_kilometres() {
    let card = CourseCard {
        name: "Endless Road".to_owned(),
        length_m: 10_000.0,
        ascent_m: 420.0,
        max_grade_pct: 6.0,
        profile: vec![],
        rerollable: true,
        endless: true,
        generator: false,
    };
    assert_eq!(course_card_facts(&card), "Endless · 420 m up · 6%");
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    let view = shell.view("", "", "", std::slice::from_ref(&card), "", "");
    assert_eq!(view.rows.len(), 2);
    assert_eq!(view.rows[0].label, "Direction");
    assert_eq!(view.rows[0].detail, "Forward");
    assert_eq!(view.rows[1].detail, "Endless · 420 m up · 6%");
}

#[test]
fn endless_course_picker_keeps_direction_row() {
    let mut cards = course_cards(8);
    cards.push(CourseCard {
        name: "Endless Road".to_owned(),
        length_m: 10_000.0,
        ascent_m: 100.0,
        max_grade_pct: 5.0,
        profile: vec![],
        rerollable: true,
        endless: true,
        generator: false,
    });
    let mut shell = Shell::new(false);
    shell.screen = Screen::Course;
    shell.course_index = 9;
    let focused = shell.view("", "", "", &cards, "", "");
    assert_eq!(focused.rows.len(), 10);
    assert_eq!(focused.rows[0].label, "Direction");
    assert_eq!(focused.rows[0].detail, "Forward");
    assert!(focused.detail.contains("forward only"));
    shell.course_index = 0;
    let other = shell.view("", "", "", &cards, "", "");
    assert_eq!(other.rows.len(), focused.rows.len());
    assert_eq!(other.rows[0].label, "Direction");
}

fn coach_from_rides(rides: Vec<RideLogEntry>) -> CoachSnapshot {
    CoachSnapshot {
        peaks: PeakPowerCurve::default(),
        ride_peaks: PeakPowerCurve::default(),
        cp: CriticalPower {
            cp_w: 200,
            w_prime_j: 20_000,
            estimated_from_curve: true,
        },
        phenotype: pp_session::RiderPhenotype::AllRounder,
        observed_max_hr_bpm: None,
        heart_profile: HeartProfile::default(),
        w_prime_fraction: 1.0,
        active_plan_id: None,
        completed_plan_sessions: Vec::new(),
        recent_rides: rides.clone(),
        trends: pp_session::compute_trends(&rides),
    }
}

fn sample_log_ride(
    date: &str,
    course: &str,
    power: f32,
    hr: Option<f32>,
    ef: Option<f32>,
    tss: Option<f32>,
) -> RideLogEntry {
    RideLogEntry {
        date: date.to_owned(),
        course: course.to_owned(),
        moving_s: 2_880.0,
        distance_m: 24_800.0,
        ascent_m: 320.0,
        average_power_w: power,
        max_power_w: power + 40.0,
        average_heart_rate_bpm: hr,
        tss,
        efficiency_factor: ef,
        ..RideLogEntry::default()
    }
}

#[test]
fn title_trends_opens_and_back_returns() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Trends"));
    assert_eq!(focused_title_label(&shell), "Trends");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Trends);
    assert!(shell.holds_rider());
    let view = shell.view("", "", "", &[], "", "");
    assert_eq!(view.title, "Trends");
    assert_eq!(view.detail, "Back returns to the title.");
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
}

#[test]
fn trends_chart_empty_and_six_rides() {
    let empty = trends_chart(&coach_from_rides(vec![]), 200);
    assert!(empty.bars.is_empty());
    assert_eq!(empty.direction, TrendDirection::NeedMoreRides);
    assert!(empty.max_power_w >= 100.0);

    let rides = (0..6)
        .map(|index| {
            sample_log_ride(
                &format!("2026-11-{:02}", index + 1),
                "Penguin Pass",
                180.0 + index as f32 * 8.0,
                Some(140.0 + index as f32),
                Some(1.2 + index as f32 * 0.02),
                Some(60.0 + index as f32 * 3.0),
            )
        })
        .collect();
    let chart = trends_chart(&coach_from_rides(rides), 200);
    assert_eq!(chart.bars.len(), 6);
    assert_eq!(chart.bars[0].date_short, "11/01");
    assert_eq!(chart.bars[5].date_short, "11/06");
    assert!(
        chart
            .bars
            .iter()
            .all(|bar| (0.0..=1.0).contains(&bar.power_frac))
    );
    assert!(chart.ftp_frac.is_some());
    let ftp_frac = chart.ftp_frac.unwrap();
    assert!((0.05..=0.95).contains(&ftp_frac));
    assert!(
        chart
            .bars
            .iter()
            .all(|bar| (1..=7).contains(&bar.zone_index))
    );
    assert!(chart.bars[5].ef_frac.is_some());
    let ef_fracs: Vec<f32> = chart.bars.iter().filter_map(|bar| bar.ef_frac).collect();
    assert_eq!(ef_fracs.len(), 6);
    assert!(ef_fracs.iter().all(|frac| (0.25..=0.85).contains(frac)));
}

#[test]
fn trends_rows_empty_one_and_six_rides() {
    let zero = trends_rows(&coach_from_rides(vec![]));
    assert_eq!(zero[0].label, "Trend summary");
    assert_eq!(zero[2].label, "Status");
    let recent = zero
        .iter()
        .position(|line| line.label == "Recent rides")
        .unwrap();
    assert_eq!(zero[recent + 1].label, "No rides yet");

    let one = trends_rows(&coach_from_rides(vec![sample_log_ride(
        "2026-12-01",
        "Lonely Road",
        210.0,
        Some(148.0),
        Some(1.42),
        Some(72.0),
    )]));
    assert_eq!(one[2].label, "Avg power");
    assert_eq!(one[2].detail, "210 W");
    let recent_one = one
        .iter()
        .position(|line| line.label == "Recent rides")
        .unwrap();
    assert!(one[recent_one + 1].label.starts_with("12/01 · Lonely Road"));
    assert_eq!(one[recent_one + 1].detail, "210W · 148bpm · 24.8km");

    let six_rides: Vec<_> = (0..6)
        .map(|index| {
            sample_log_ride(
                &format!("2026-11-{:02}", 20 + index),
                "Test course",
                200.0 + index as f32 * 5.0,
                Some(145.0),
                Some(1.35),
                Some(65.0),
            )
        })
        .collect();
    let coach = coach_from_rides(six_rides);
    let rows = trends_rows(&coach);
    assert_eq!(rows[0].label, "Trend summary");
    assert_eq!(rows[1].detail, coach.trends.direction.label());
    assert!(rows.iter().any(|line| line.label == "Avg power"));
    let recent_six = rows
        .iter()
        .position(|line| line.label == "Recent rides")
        .unwrap();
    assert!(rows[recent_six + 1].label.starts_with("11/25"));
    assert_eq!(rows[recent_six + 1].detail, "225W · 145bpm · 24.8km");
    assert!(rows[recent_six + 2].label.starts_with("11/24"));
    assert!(rows.iter().all(|line| line.label != "Last HR zones"));
    assert!(
        rows.iter()
            .find(|line| line.label == "Recent volume")
            .unwrap()
            .detail
            .starts_with("148.8 km ·")
    );
}

#[test]
fn trends_and_metrics_show_strap_hr_and_zone_time() {
    let mut ride = sample_log_ride(
        "2026-12-02",
        "Penguin Pass",
        198.0,
        Some(146.0),
        Some(1.36),
        Some(70.0),
    );
    ride.max_heart_rate_bpm = Some(171);
    ride.heart_zone_s = Some([30.0, 1_200.0, 480.0, 90.0, 0.0]);
    let coach = coach_from_rides(vec![ride]);
    let trends = trends_rows(&coach);
    let recent = trends
        .iter()
        .position(|line| line.label == "Recent rides")
        .unwrap();
    assert_eq!(trends[recent + 1].detail, "198W · 146/171bpm · 24.8km");
    assert_eq!(
        trends
            .iter()
            .find(|line| line.label == "Last HR zones")
            .unwrap()
            .detail,
        "Z1 0:30 · Z2 20:00 · Z3 8:00 · Z4 1:30"
    );

    let snapshot = MetricsSnapshot {
        coach: Some(coach),
        ..Default::default()
    };
    let metrics = metrics_rows(&snapshot);
    assert_eq!(
        metrics
            .iter()
            .find(|line| line.label == "Last HR zones")
            .unwrap()
            .detail,
        "Z1 0:30 · Z2 20:00 · Z3 8:00 · Z4 1:30"
    );
}

#[test]
fn title_metrics_opens_and_back_returns() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Metrics"));
    assert_eq!(focused_title_label(&shell), "Metrics");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Metrics);
    assert!(shell.holds_rider());
    let view = shell.view("", "", "", &[], "", "");
    assert_eq!(view.title, "Metrics");
    assert_eq!(view.detail, "Back returns to the title.");
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
}

#[test]
fn metrics_rows_zero_snapshot() {
    let rows = metrics_rows(&MetricsSnapshot::default());
    assert_eq!(rows[0].label, "Totals");
    assert!(rows[0].header);
    assert_eq!(rows[1].label, "Rides");
    assert_eq!(rows[1].detail, "0");
    assert_eq!(rows[2].label, "Distance");
    assert_eq!(rows[2].detail, "0.00 km");
    assert_eq!(rows[3].label, "Time");
    assert_eq!(rows[3].detail, "0:00:00");
    assert_eq!(rows[4].label, "Ascent");
    assert_eq!(rows[4].detail, "0 m");
    assert_eq!(rows[5].detail, "0");
    assert_eq!(rows[6].label, "Golden fish");
    assert_eq!(rows[8].label, "Streak");
    assert_eq!(rows[8].detail, "0 days");
    assert_eq!(rows[9].label, "Record rides");
    let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
    assert!(rows[routes].header);
    assert_eq!(rows[routes + 1].label, "None yet");
    let records = rows
        .iter()
        .position(|line| line.label == "Records")
        .unwrap();
    assert!(rows[records].header);
    assert_eq!(rows[records + 1].label, "None yet");
}

#[test]
fn metrics_rows_names_efforts_and_order() {
    let snapshot = MetricsSnapshot {
        routes: vec!["penguin_pass".to_owned(), "desert".to_owned()],
        records: vec![MetricsRecord {
            key: "penguin_pass:rev".to_owned(),
            length_m: 5_000.0,
            efforts: vec![
                MetricsEffort {
                    segment_id: "sprint".to_owned(),
                    time_s: 120.0,
                    date: "2025-01-01".to_owned(),
                },
                MetricsEffort {
                    segment_id: "lap".to_owned(),
                    time_s: 600.0,
                    date: String::new(),
                },
                MetricsEffort {
                    segment_id: "climb-273".to_owned(),
                    time_s: 90.0,
                    date: "Jan 2".to_owned(),
                },
            ],
            standing_start_s: Some(45.0),
            standing_start_date: "Jan 3".to_owned(),
        }],
        ..Default::default()
    };
    let rows = metrics_rows(&snapshot);
    let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
    assert_eq!(rows[routes + 1].label, "Penguin Pass");
    assert_eq!(rows[routes + 2].label, "Desert");
    let records = rows
        .iter()
        .position(|line| line.label == "Records")
        .unwrap();
    assert_eq!(rows[records + 1].label, "Penguin Pass, reverse");
    assert!(rows[records + 1].header);
    assert_eq!(rows[records + 1].detail, "5.0 km");
    assert_eq!(rows[records + 2].label, "Lap");
    assert_eq!(rows[records + 2].detail, "10:00");
    assert_eq!(rows[records + 3].label, "Sprint");
    assert_eq!(rows[records + 3].detail, "2:00 · 2025-01-01");
    assert_eq!(rows[records + 4].label, "Climb at 273 m");
    assert_eq!(rows[records + 4].detail, "1:30 · Jan 2");
    assert_eq!(rows[records + 5].label, "Standing start");
    assert_eq!(rows[records + 5].detail, "0:45 · Jan 3");
}

#[test]
fn metrics_route_label_uses_theme_pack_for_biomes() {
    assert_eq!(metrics_route_label("alpine"), "Alpine");
    assert_eq!(metrics_route_label("desert"), "Desert");
    assert_eq!(metrics_route_label("farmland"), "Farmland");
    assert_eq!(metrics_route_label("jungle"), "Jungle");
    assert_eq!(metrics_route_label("flat"), "Flat");
    assert_eq!(metrics_route_label("rolling"), "Rolling");
    assert_eq!(metrics_route_label("mountain"), "Mountain");
    assert_eq!(metrics_route_label("endless"), "Endless Road");
    assert_eq!(metrics_route_label("penguin_pass"), "Penguin Pass");
}

#[test]
fn metrics_record_base_name_keeps_generated_terrain_and_biomes() {
    assert_eq!(metrics_record_base_name("flat-10-1"), "Flat 10 km");
    assert_eq!(metrics_record_base_name("rolling-20-1"), "Rolling 20 km");
    assert_eq!(metrics_record_base_name("mountain-30-1"), "Mountain 30 km");
    assert_eq!(metrics_record_base_name("desert-20-7"), "Desert 20 km");
    assert_eq!(metrics_record_base_name("farmland-20-1"), "Farmland 20 km");
    assert_eq!(metrics_record_base_name("alpine-20-1"), "Alpine 20 km");
    assert_eq!(metrics_record_base_name("jungle-20-1"), "Jungle 20 km");
    assert_eq!(metrics_record_base_name("endless-1"), "Endless Road");
    assert_eq!(
        metrics_record_base_name("route:penguin_pass"),
        "Penguin Pass"
    );
}

#[test]
fn metrics_rows_physiology_when_coach_loaded() {
    let coach = CoachSnapshot {
        peaks: PeakPowerCurve {
            peak_5s_w: Some(820),
            peak_1m_w: Some(410),
            peak_5m_w: Some(290),
            peak_20m_w: Some(245),
            ..PeakPowerCurve::default()
        },
        ride_peaks: PeakPowerCurve::default(),
        cp: CriticalPower {
            cp_w: 240,
            w_prime_j: 20_000,
            estimated_from_curve: true,
        },
        phenotype: pp_session::RiderPhenotype::Sprinter,
        observed_max_hr_bpm: None,
        heart_profile: HeartProfile {
            resting_bpm: None,
            max_bpm: Some(180),
            lthr_bpm: None,
        },
        w_prime_fraction: 1.0,
        active_plan_id: None,
        completed_plan_sessions: Vec::new(),
        recent_rides: Vec::new(),
        trends: pp_session::compute_trends(&[]),
    };
    let snapshot = MetricsSnapshot {
        coach: Some(coach),
        ..Default::default()
    };
    let rows = metrics_rows(&snapshot);
    let physiology = rows
        .iter()
        .position(|line| line.label == "Physiology")
        .unwrap();
    assert!(rows[physiology].header);
    assert_eq!(rows[physiology + 1].label, "Profile");
    assert_eq!(rows[physiology + 1].detail, "Sprinter");
    assert_eq!(rows[physiology + 2].label, "Critical power");
    assert!(rows[physiology + 2].detail.contains("240 W"));
    assert_eq!(rows[physiology + 3].label, "Peaks 5s / 1m");
    assert_eq!(rows[physiology + 3].detail, "820 W · 410 W");
    assert_eq!(rows[physiology + 4].label, "Peaks 5m / 20m");
    assert_eq!(rows[physiology + 4].detail, "290 W · 245 W");
    assert_eq!(rows[physiology + 5].label, "Heart zones");
    assert!(rows[physiology + 5].detail.starts_with("Max HR ("));
    assert!(rows.iter().all(|line| line.label != "Last HR zones"));
    let routes = rows.iter().position(|line| line.label == "Routes").unwrap();
    assert!(routes > physiology + 5);
}

#[test]
fn metrics_rows_skips_physiology_without_coach() {
    let rows = metrics_rows(&MetricsSnapshot::default());
    assert!(rows.iter().all(|line| line.label != "Physiology"));
}

#[test]
fn summary_ftp_offer_waits_for_saved_ride() {
    let summary = RideSummary {
        elapsed_s: 120.0,
        moving_s: 120.0,
        distance_m: 2_000.0,
        ascent_m: 0.0,
        average_power_w: 226.0,
        energy_j: 0.0,
        max_power_w: 280.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: Some(226),
    };
    assert_eq!(summary_ftp_offer_w(&summary, false), None);
    assert_eq!(summary_ftp_offer_w(&summary, true), Some(226));
}

#[test]
fn saved_ramp_test_offers_the_ramp_ftp() {
    let summary = RideSummary {
        elapsed_s: 1_740.0,
        moving_s: 1_740.0,
        distance_m: 12_000.0,
        ascent_m: 0.0,
        average_power_w: 210.0,
        energy_j: 0.0,
        max_power_w: 320.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: Some(pp_session::WorkoutResult {
            completed_s: 1_740.0,
            planned_s: 1_740.0,
            in_range_fraction: 0.9,
            average_power_w: 210.0,
            steps: Vec::new(),
            ramp_test_ftp_w: Some(240.0),
        }),
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: Some(200),
    };
    assert_eq!(summary_ftp_offer_w(&summary, false), None);
    assert_eq!(summary_ftp_offer_w(&summary, true), Some(240));
    let rows = summary_rows(&summary);
    let estimated = rows
        .iter()
        .find(|line| line.label == "Estimated FTP")
        .expect("ramp estimate");
    assert_eq!(estimated.detail, "240 W");
}

#[test]
fn summary_lap_row_labels_unfinished_vs_completed() {
    let partial = RideSummary {
        elapsed_s: 300.0,
        moving_s: 280.0,
        distance_m: 800.0,
        ascent_m: 10.0,
        average_power_w: 150.0,
        energy_j: 0.0,
        max_power_w: 200.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: vec![LapRecord {
            lap: 1,
            time_s: 300.0,
            distance_m: 800.0,
            average_power_w: 150.0,
            average_speed_mps: 2.5,
        }],
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let row = summary_lap_row(&partial);
    assert_eq!(row.label, "Current lap");
    assert_eq!(row.detail, "1");

    let finished_one = RideSummary {
        completed_laps: 1,
        ..partial.clone()
    };
    let row = summary_lap_row(&finished_one);
    assert_eq!(row.label, "Laps");
    assert_eq!(row.detail, "1 · best 5:00");

    let on_lap_three = RideSummary {
        completed_laps: 2,
        laps: vec![
            LapRecord {
                lap: 1,
                time_s: 754.0,
                distance_m: 5_000.0,
                average_power_w: 180.0,
                average_speed_mps: 6.0,
            },
            LapRecord {
                lap: 2,
                time_s: 740.0,
                distance_m: 5_000.0,
                average_power_w: 185.0,
                average_speed_mps: 6.2,
            },
            LapRecord {
                lap: 3,
                time_s: 120.0,
                distance_m: 900.0,
                average_power_w: 170.0,
                average_speed_mps: 7.0,
            },
        ],
        ..partial
    };
    let rows = summary_rows(&on_lap_three);
    let lap_row = rows.iter().find(|line| line.label == "Laps").unwrap();
    assert_eq!(lap_row.detail, "2 · best 12:20");
}

#[test]
fn summary_rows_average_speed_uses_moving_time() {
    let summary = RideSummary {
        elapsed_s: 3600.0,
        moving_s: 1800.0,
        distance_m: 10_000.0,
        ascent_m: 0.0,
        average_power_w: 150.0,
        energy_j: 0.0,
        max_power_w: 250.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let rows = summary_rows(&summary);
    let speed = rows
        .iter()
        .find(|line| line.label == "Average speed")
        .unwrap();
    assert_eq!(speed.detail, "20.0 km/h");

    let tiny_moving = RideSummary {
        moving_s: 0.1,
        ..summary
    };
    let rows = summary_rows(&tiny_moving);
    let speed = rows
        .iter()
        .find(|line| line.label == "Average speed")
        .unwrap();
    assert_eq!(speed.detail, "— km/h");
}

#[test]
fn summary_rows_show_energy_as_kcal() {
    let summary = RideSummary {
        elapsed_s: 3600.0,
        moving_s: 3600.0,
        distance_m: 40_000.0,
        ascent_m: 400.0,
        average_power_w: 200.0,
        energy_j: 720_000.0,
        max_power_w: 400.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let rows = summary_rows(&summary);
    let energy = rows.iter().find(|line| line.label == "Energy").unwrap();
    assert_eq!(energy.detail, "720 kcal");
    assert!(rows.iter().any(|line| line.label == "Average power"));
    assert!(rows.iter().any(|line| line.label == "Current lap"));
}

#[test]
fn summary_rows_show_heart_rate_when_strap_totals_present() {
    let summary = RideSummary {
        elapsed_s: 120.0,
        moving_s: 120.0,
        distance_m: 5_000.0,
        ascent_m: 50.0,
        average_power_w: 180.0,
        energy_j: 21_600.0,
        max_power_w: 300.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: Some(142.0),
        max_heart_rate_bpm: Some(168),
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let rows = summary_rows(&summary);
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "Avg heart rate")
            .unwrap()
            .detail,
        "142 bpm"
    );
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "Max heart rate")
            .unwrap()
            .detail,
        "168 bpm"
    );
    assert!(rows.iter().all(|line| line.label != "HR time in zone"));
}

#[test]
fn summary_rows_show_heart_zone_time_when_present() {
    let summary = RideSummary {
        elapsed_s: 120.0,
        moving_s: 120.0,
        distance_m: 5_000.0,
        ascent_m: 50.0,
        average_power_w: 180.0,
        energy_j: 21_600.0,
        max_power_w: 300.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: Some(142.0),
        max_heart_rate_bpm: Some(168),
        heart_zone_s: Some([0.0, 72.0, 48.0, 0.0, 0.0]),
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let rows = summary_rows(&summary);
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "Avg heart rate")
            .unwrap()
            .detail,
        "142 bpm"
    );
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "HR time in zone")
            .unwrap()
            .detail,
        "Z2 1:12 · Z3 0:48"
    );
}

#[test]
fn summary_rows_omit_heart_rate_without_strap_totals() {
    let summary = RideSummary {
        elapsed_s: 120.0,
        moving_s: 120.0,
        distance_m: 5_000.0,
        ascent_m: 50.0,
        average_power_w: 180.0,
        energy_j: 21_600.0,
        max_power_w: 300.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    let rows = summary_rows(&summary);
    assert!(rows.iter().all(|line| line.label != "Avg heart rate"));
    assert!(rows.iter().all(|line| line.label != "Max heart rate"));
    assert!(rows.iter().all(|line| line.label != "HR time in zone"));
}

#[test]
fn summary_rows_cardiac_drift_thresholds() {
    let mut summary = RideSummary {
        elapsed_s: 3600.0,
        moving_s: 3600.0,
        distance_m: 40_000.0,
        ascent_m: 500.0,
        average_power_w: 180.0,
        energy_j: 0.0,
        max_power_w: 400.0,
        average_cadence_rpm: None,
        average_heart_rate_bpm: None,
        max_heart_rate_bpm: None,
        heart_zone_s: None,
        laps: Vec::new(),
        completed_laps: 0,
        fish: 0,
        best_combo: 0,
        segments: Vec::new(),
        workout_result: None,
        strava_uploaded: false,
        decoupling_pct: None,
        suggested_ftp_w: None,
    };
    summary.decoupling_pct = Some(3.0);
    let rows = summary_rows(&summary);
    let drift = rows
        .iter()
        .find(|line| line.label == "Cardiac drift")
        .unwrap();
    assert_eq!(drift.detail, "+3.0% (steady)");

    summary.decoupling_pct = Some(7.0);
    let rows = summary_rows(&summary);
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "Cardiac drift")
            .unwrap()
            .detail,
        "+7.0% (moderate)"
    );

    summary.decoupling_pct = Some(12.0);
    let rows = summary_rows(&summary);
    assert_eq!(
        rows.iter()
            .find(|line| line.label == "Cardiac drift")
            .unwrap()
            .detail,
        "+12.0% (high)"
    );

    summary.decoupling_pct = None;
    let rows = summary_rows(&summary);
    assert!(rows.iter().all(|line| line.label != "Cardiac drift"));
}

#[test]
fn metrics_rows_cap_appends_more_line() {
    let mut efforts = Vec::new();
    for index in 0..40 {
        efforts.push(MetricsEffort {
            segment_id: format!("extra-{index}"),
            time_s: 60.0,
            date: String::new(),
        });
    }
    let snapshot = MetricsSnapshot {
        records: vec![MetricsRecord {
            key: "penguin_pass".to_owned(),
            length_m: 5_000.0,
            efforts,
            standing_start_s: None,
            standing_start_date: String::new(),
        }],
        ..Default::default()
    };
    let rows = metrics_rows(&snapshot);
    assert_eq!(rows.len(), METRICS_ROW_CAP);
    assert_eq!(rows[METRICS_ROW_CAP - 1].label, "More");
    assert_eq!(
        rows[METRICS_ROW_CAP - 1].detail,
        "Some saved lines are not shown."
    );
    assert!(!rows[METRICS_ROW_CAP - 1].header);
}

#[test]
fn course_loading_banner_stages() {
    assert_eq!(
        course_loading_banner("Desert 20 km", CourseLoadStage::Route, 0, false),
        "Loading Desert 20 km — generating route…"
    );
    assert_eq!(
        course_loading_banner("Penguin Pass", CourseLoadStage::Terrain, 0, false),
        "Loading Penguin Pass — shaping terrain…"
    );
    assert_eq!(
        course_loading_banner("Lonely Road", CourseLoadStage::Meshes, 0, false),
        "Loading Lonely Road — building meshes…"
    );
    assert_eq!(
        course_loading_banner("Rolling 10 km", CourseLoadStage::Scenery, 0, false),
        "Loading Rolling 10 km — placing scenery…"
    );
    assert_eq!(
        course_loading_banner("Endless Road", CourseLoadStage::Uploading, 64, false),
        "Loading Endless Road (64%)…"
    );
}

#[test]
fn course_loading_banner_starting_when_ready() {
    assert_eq!(
        course_loading_banner("Penguin Pass", CourseLoadStage::Uploading, 12, true),
        "Loading Penguin Pass (12%)… Starting when ready."
    );
    assert_eq!(
        course_loading_banner("Penguin Pass", CourseLoadStage::Meshes, 0, true),
        "Loading Penguin Pass — building meshes… Starting when ready."
    );
}

#[test]
fn plan_workout_rows_show_active_progress_and_title() {
    let workouts = vec![(
        "Easy spin".to_owned(),
        "30 min".to_owned(),
        "easy-spin".to_owned(),
    )];
    let (rows, entries, title) =
        plan_workout_rows(Some("base-builder"), &[0], Some("endurance-20"), &workouts);
    assert_eq!(rows[0].label, "Free ride");
    assert_eq!(rows[1].label, "FTP test");
    assert_eq!(entries[1], WorkoutEntry::FtpTest);
    assert!(rows[2].label.starts_with("Plan · "));
    assert!(rows[2].detail.contains("Active · Wk"));
    assert!(matches!(
        &entries[2],
        WorkoutEntry::Plan(Some(id)) if id == "base-builder"
    ));
    assert!(rows.iter().any(|r| r.label == "Leave training plan"));
    assert!(title.is_some());
    assert!(title.unwrap().contains("Base Builder"));
}

#[test]
fn workout_picker_plan_selection_emits_select_plan() {
    let mut shell = Shell::new(false);
    let workouts = vec![(
        "Easy spin".to_owned(),
        String::new(),
        "easy-spin".to_owned(),
    )];
    let (rows, entries, _) = plan_workout_rows(None, &[], None, &workouts);
    shell.set_workouts("Free ride", rows, entries);
    shell.screen = Screen::Workout;
    shell.course_index = 4;
    shell.workout_index = 2;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::SelectPlan(Some(id)) if id == "base-builder"
    ));
    assert_eq!(shell.course_index, 4);
}

#[test]
fn workout_picker_leave_plan_emits_select_plan_none() {
    let mut shell = Shell::new(false);
    let workouts = vec![(
        "Easy spin".to_owned(),
        String::new(),
        "easy-spin".to_owned(),
    )];
    let (rows, entries, _) = plan_workout_rows(Some("base-builder"), &[], None, &workouts);
    let leave = entries
        .iter()
        .position(|e| *e == WorkoutEntry::Plan(None))
        .expect("leave");
    shell.set_workouts("Free ride", rows, entries);
    shell.screen = Screen::Workout;
    shell.course_index = 2;
    shell.workout_index = leave;
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::SelectPlan(None)
    ));
    assert_eq!(shell.course_index, 2);
}

#[test]
fn workout_picker_ftp_test_starts_the_paired_protocol() {
    let mut shell = Shell::new(false);
    let workouts = vec![(
        "Ramp test".to_owned(),
        "29 min".to_owned(),
        "ramp-test".to_owned(),
    )];
    let (rows, entries, _) = plan_workout_rows(None, &[], None, &workouts);
    assert_eq!(rows[1].label, "FTP test");
    assert_eq!(rows[1].detail, "Ramp test · Tuning Loop");
    assert_eq!(entries[1], WorkoutEntry::FtpTest);
    assert_eq!(
        ftp_test_title(Some("ramp-test"), Some("tuning_loop")),
        Some("FTP test")
    );
    assert_eq!(
        ftp_test_title(Some("ramp-test"), Some("penguin_pass")),
        None
    );
    shell.set_workouts("Free ride", rows, entries);
    title_down_to(&mut shell, "Workout");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Workout);
    shell.handle(Command::Down, true, &snap(), &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::StartFtpTest
    ));
    let title = title_view(&shell);
    let labels: Vec<&str> = title.rows.iter().map(|row| row.label.as_str()).collect();
    assert!(labels.contains(&"Trainer"));
    assert!(labels.contains(&"Heart rate"));
}

#[test]
fn rider_bike_steps_and_back_keeps_the_title_row() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Rider");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    title_down_to(&mut shell, "Rider & bike");
    let title = shell.view("", "", "", &[], "", "");
    let rider_bike = title
        .rows
        .iter()
        .find(|row| row.label == "Rider & bike")
        .expect("rider bike");
    assert_eq!(rider_bike.detail, "Nils · Default");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::RiderBike);
    assert!(shell.holds_rider());
    let view = shell.view("", "", "", &[], "", "");
    assert_eq!(view.title, "Rider & bike");
    assert_eq!(view.rows[0].detail, "◀ Nils ▶");
    assert_eq!(view.rows[1].detail, "◀ Default ▶");
    assert_eq!(view.rows[2].detail, "◀ All-Rounder Road ▶");
    assert!(view.detail.contains("Left and right"));
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &[]),
        ShellEffect::StepRider(true)
    ));
    assert!(matches!(
        shell.handle(Command::Left, true, &snap(), &[]),
        ShellEffect::StepRider(false)
    ));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::StepRider(true)
    ));
    shell.handle(Command::Down, true, &snap(), &[]);
    let kit = shell.view("", "", "", &[], "", "");
    assert!(kit.detail.contains("polka-dot"));
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &[]),
        ShellEffect::StepKit(true)
    ));
    shell.handle(Command::Down, true, &snap(), &[]);
    let bike = shell.view("", "", "", &[], "", "");
    assert!(
        bike.detail
            .contains("Cosmetic bike frame: All-Rounder, Aero, Gravel")
    );
    assert!(matches!(
        shell.handle(Command::Right, true, &snap(), &[]),
        ShellEffect::StepBike(true)
    ));
    assert!(matches!(
        shell.handle(Command::Left, true, &snap(), &[]),
        ShellEffect::StepBike(false)
    ));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::StepBike(true)
    ));
    shell.set_rider_bike("Ada", "Polka", "Aero");
    let named = shell.view("", "", "", &[], "", "");
    assert_eq!(named.rows[0].detail, "◀ Ada ▶");
    assert_eq!(named.rows[1].detail, "◀ Polka ▶");
    assert_eq!(named.rows[2].detail, "◀ Aero ▶");
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Rider & bike");
    let back = shell.view("", "", "", &[], "", "");
    assert!(back.rows.iter().any(|row| row.label == "Rider"));
    assert_eq!(
        back.rows
            .iter()
            .find(|row| row.label == "Rider & bike")
            .expect("rider bike")
            .detail,
        "Ada · Polka"
    );
}

#[test]
fn confirm_restart_keeps_riding_first() {
    let mut shell = Shell::new(true);
    shell.handle(Command::Back, true, &snap(), &[]);
    let pause = shell.view("", "", "", &[], "", "");
    let restart = pause
        .rows
        .iter()
        .position(|row| row.label == "Restart ride")
        .expect("restart");
    for _ in 0..restart {
        shell.handle(Command::Down, true, &snap(), &[]);
    }
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::ConfirmRestart);
    let confirm = shell.view("", "", "", &[], "", "");
    assert_eq!(confirm.title, "Restart this ride?");
    assert_eq!(confirm.rows[0].label, "Keep riding");
    assert_eq!(confirm.rows[1].label, "Restart ride");
    assert_eq!(confirm.selected, 0);
    assert_eq!(confirm.detail, "Distance and time go back to zero.");
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::ConfirmRestart);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Pause);
    shell.handle(Command::Accept, true, &snap(), &[]);
    shell.handle(Command::Right, true, &snap(), &[]);
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::RestartRide
    ));
    assert_eq!(shell.screen(), Screen::Riding);
}

#[test]
fn open_quit_confirm_from_title_ride_and_pause() {
    let mut shell = Shell::new(false);
    shell.open_quit_confirm();
    assert_eq!(shell.screen(), Screen::ConfirmQuit);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 0);
    shell.screen = Screen::Riding;
    shell.open_quit_confirm();
    assert_eq!(shell.screen(), Screen::ConfirmEnd);
    shell.screen = Screen::Pause;
    shell.open_quit_confirm();
    assert_eq!(shell.screen(), Screen::ConfirmEnd);
    shell.screen = Screen::Settings;
    shell.open_quit_confirm();
    assert_eq!(shell.screen(), Screen::ConfirmQuit);
    shell.screen = Screen::Summary;
    shell.open_quit_confirm();
    assert_eq!(shell.screen(), Screen::Summary);
}

#[test]
fn metrics_and_trends_skip_header_rows() {
    let mut shell = Shell::new(false);
    let metrics = metrics_rows(&MetricsSnapshot::default());
    assert!(metrics[0].header);
    shell.metrics_index = 0;
    shell.set_metrics(metrics);
    assert_eq!(shell.metrics_index, 1);
    shell.screen = Screen::Title;
    assert!(shell.focus_title_label("Metrics"));
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Metrics);
    let opened = shell.view("", "", "", &[], "", "");
    assert_eq!(opened.selected, 1);
    assert!(!opened.rows[opened.selected].header);
    shell.hover(0);
    assert_eq!(shell.view("", "", "", &[], "", "").selected, 1);
    let last = shell
        .metrics_rows
        .iter()
        .rposition(|row| !row.header)
        .expect("selectable");
    shell.metrics_index = last;
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(shell.metrics_index, 1);
    shell.handle(Command::Up, false, &snap(), &[]);
    assert_eq!(shell.metrics_index, 1);

    let trends = trends_rows(&coach_from_rides(Vec::new()));
    assert!(trends[0].header);
    shell.set_trends(trends);
    shell.screen = Screen::Title;
    shell.settings_from_title = true;
    assert!(shell.focus_title_label("Trends"));
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Trends);
    assert_eq!(shell.trends_index, 1);
    assert!(!shell.trends_rows[shell.trends_index].header);
    shell.hover(0);
    assert_eq!(shell.trends_index, 1);
    shell.handle(Command::Down, true, &snap(), &[]);
    assert!(!shell.trends_rows[shell.trends_index].header);
}

#[test]
fn collapsed_title_hides_accordion_children() {
    let shell = Shell::new(false);
    let labels = title_labels(&shell);
    assert_eq!(
        labels,
        [
            "Start ride",
            "Course",
            "Workout",
            "Cast to TV",
            "Trainer",
            "Heart rate",
            "Rider",
            "Ride together",
            "Stats",
            "Settings",
            "Quit",
        ]
    );
    let view = title_view(&shell);
    let trainer = view
        .rows
        .iter()
        .find(|row| row.label == "Trainer")
        .expect("trainer");
    let rider = view
        .rows
        .iter()
        .find(|row| row.label == "Rider")
        .expect("rider");
    let stats = view
        .rows
        .iter()
        .find(|row| row.label == "Stats")
        .expect("stats");
    assert!(!trainer.indent);
    assert_eq!(rider.disclosure, Some(false));
    assert_eq!(stats.disclosure, Some(false));
    assert!(!rider.indent);
    for hidden in ["Rider & bike", "Progress", "Metrics", "Trends"] {
        assert!(
            labels.iter().all(|label| label != hidden),
            "{hidden} should stay hidden while its group is collapsed"
        );
    }
    assert_eq!(rider.detail, "Nils · Default");
}

#[test]
fn accept_on_rider_expands_and_collapses_children() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Rider");
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Rider");
    let expanded = title_labels(&shell);
    assert!(expanded.iter().any(|label| label == "Rider & bike"));
    assert!(expanded.iter().any(|label| label == "Trainer"));
    assert!(expanded.iter().any(|label| label == "Heart rate"));
    let view = title_view(&shell);
    assert_eq!(
        view.rows
            .iter()
            .find(|row| row.label == "Rider")
            .expect("rider")
            .disclosure,
        Some(true)
    );
    assert!(
        view.rows
            .iter()
            .find(|row| row.label == "Rider & bike")
            .expect("rider bike")
            .indent
    );
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Rider");
    let collapsed = title_labels(&shell);
    assert!(collapsed.iter().all(|label| label != "Rider & bike"));
    assert!(collapsed.iter().any(|label| label == "Trainer"));
}

#[test]
fn accept_on_rider_and_bike_opens_the_cosmetics_screen() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Rider & bike"));
    assert_eq!(focused_title_label(&shell), "Rider & bike");
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::RiderBike);
}

#[test]
fn back_from_rider_and_bike_keeps_rider_expanded() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Rider & bike"));
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::RiderBike);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Rider & bike");
    let labels = title_labels(&shell);
    assert!(labels.iter().any(|label| label == "Rider"));
    assert!(labels.iter().any(|label| label == "Trainer"));
    assert!(labels.iter().any(|label| label == "Heart rate"));
}

#[test]
fn accept_on_stats_then_progress_opens_progress() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Stats");
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Stats");
    title_down_to(&mut shell, "Progress");
    shell.handle(Command::Accept, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Progress);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Progress");
    assert!(title_labels(&shell).iter().any(|label| label == "Metrics"));
}

#[test]
fn title_left_right_and_back_collapse_groups() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Rider");
    shell.handle(Command::Right, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Rider");
    assert!(
        title_labels(&shell)
            .iter()
            .any(|label| label == "Rider & bike")
    );
    title_down_to(&mut shell, "Rider & bike");
    shell.handle(Command::Left, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Rider");
    assert!(
        title_labels(&shell)
            .iter()
            .all(|label| label != "Rider & bike")
    );

    title_down_to(&mut shell, "Trainer");
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Trainer");

    title_down_to(&mut shell, "Stats");
    shell.handle(Command::Accept, true, &snap(), &[]);
    title_down_to(&mut shell, "Metrics");
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Stats");
    assert!(title_labels(&shell).iter().all(|label| label != "Metrics"));

    assert!(matches!(
        shell.handle(Command::Back, true, &snap(), &[]),
        ShellEffect::None
    ));
    assert_eq!(shell.screen(), Screen::Title);
}

#[test]
fn title_auto_collapses_when_focus_leaves_the_group() {
    let mut shell = Shell::new(false);
    title_down_to(&mut shell, "Rider");
    shell.handle(Command::Accept, true, &snap(), &[]);
    title_down_to(&mut shell, "Rider & bike");
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Ride together");
    assert!(
        title_labels(&shell)
            .iter()
            .all(|label| label != "Rider & bike")
    );

    title_down_to(&mut shell, "Rider");
    shell.handle(Command::Accept, true, &snap(), &[]);
    shell.handle(Command::Up, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Heart rate");
    assert!(
        title_labels(&shell)
            .iter()
            .all(|label| label != "Rider & bike")
    );

    title_down_to(&mut shell, "Stats");
    shell.handle(Command::Accept, true, &snap(), &[]);
    title_down_to(&mut shell, "Trends");
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Settings");
    assert!(title_labels(&shell).iter().all(|label| label != "Progress"));

    title_down_to(&mut shell, "Quit");
    shell.handle(Command::Down, true, &snap(), &[]);
    assert_eq!(focused_title_label(&shell), "Start ride");
}

#[test]
fn focus_title_label_reaches_trainer_without_expanding_rider() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Trainer"));
    assert_eq!(focused_title_label(&shell), "Trainer");
    let labels = title_labels(&shell);
    assert!(labels.iter().all(|label| label != "Rider & bike"));
    assert!(labels.iter().any(|label| label == "Heart rate"));
    let trainer = title_view(&shell)
        .rows
        .into_iter()
        .find(|row| row.label == "Trainer")
        .expect("trainer");
    assert_eq!(trainer.detail, "Searching");
    assert!(!trainer.indent);
    assert!(!shell.focus_title_label("Missing row"));
}

#[test]
fn title_hover_clamps_to_visible_rows() {
    let mut shell = Shell::new(false);
    let last = title_labels(&shell).len() - 1;
    shell.hover(last + 4);
    assert_eq!(title_view(&shell).selected, last);
    assert_eq!(focused_title_label(&shell), "Quit");
}

#[test]
fn title_hover_collapses_a_group_the_pointer_leaves() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Rider"));
    shell.handle(Command::Accept, true, &snap(), &[]);
    let ride_together = title_labels(&shell)
        .iter()
        .position(|label| label == "Ride together")
        .expect("ride together");
    shell.hover(ride_together);
    assert_eq!(focused_title_label(&shell), "Ride together");
    let labels = title_labels(&shell);
    assert!(labels.iter().all(|label| label != "Rider & bike"));
    assert!(labels.iter().any(|label| label == "Trainer"));
    assert!(labels.iter().any(|label| label == "Heart rate"));
}

#[test]
fn cast_to_tv_on_collapsed_title_shows_glance() {
    let shell = Shell::new(false);
    let cast = title_view(&shell)
        .rows
        .into_iter()
        .find(|row| row.label == "Cast to TV")
        .expect("cast");
    assert_eq!(cast.detail, "Off");
}

#[test]
fn cast_to_tv_from_title_opens_cast_and_returns_focused() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Cast to TV"));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::Menu(Action::OpenCast)
    ));
    assert_eq!(shell.screen(), Screen::Settings);
    assert_eq!(shell.menu_mut().page(), crate::menu::Page::Cast);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Cast to TV");
}

#[test]
fn missing_remembered_trainer_opens_pairing_from_title() {
    let mut shell = Shell::new(false);
    assert!(matches!(
        shell.open_trainer_pairing(),
        ShellEffect::Menu(Action::Scan)
    ));
    assert_eq!(shell.screen(), Screen::Settings);
    assert_eq!(shell.menu_mut().page(), crate::menu::Page::Pairing);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Trainer");
}

#[test]
fn trainer_and_heart_from_title_return_to_the_child_row() {
    let mut shell = Shell::new(false);
    assert!(shell.focus_title_label("Trainer"));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::Menu(Action::Scan)
    ));
    assert_eq!(shell.screen(), Screen::Settings);
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Trainer");

    assert!(shell.focus_title_label("Heart rate"));
    assert!(matches!(
        shell.handle(Command::Accept, true, &snap(), &[]),
        ShellEffect::Menu(Action::OpenHeart)
    ));
    shell.handle(Command::Back, true, &snap(), &[]);
    assert_eq!(shell.screen(), Screen::Title);
    assert_eq!(focused_title_label(&shell), "Heart rate");
}
