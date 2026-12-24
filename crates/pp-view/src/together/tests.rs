use super::super::{
    GROUP_RIDE_HUD_LAYOUT, ListedRide, LobbyModel, LobbyRider, MAX_ADDRESS_CHARS, MAX_BOTS,
    MAX_LAPS, MIN_LAPS, NearbyInput, NearbyLine, NetCaps, NetNotice, NetRole, NetStateLabel,
    NetTraceSnapshot, Page, PeerSample, RaceResultEntry, RosterGapLine, TogetherEffect,
    countdown_seconds, feed_from_status, format_gap_m, format_signed_gap_m, group_ride_hud,
    human_name_tag, nearby, neighbour_line, net_status_line, ordered_result_lines,
    pause_roster_rows, race_finished_toast, result_line, riders_chip, start_line_text, toast,
};
use super::Together;
use crate::format::MISSING;
use crate::menu::{Command, RiderOption};
use pp_session::{RideMode, RideState, Visibility};

const STEAM_DOWN: &str =
    "Steam is not running. You can still host on this network or join an address.";
const ADDRESS_HINT: &str = "Enter an address like 192.168.1.20 or 192.168.1.20:7979.";

fn assert_labels(together: &Together, expected: &[&str]) {
    let view = together.view();
    let found: Vec<&str> = view.rows.iter().map(|row| row.label.as_str()).collect();
    assert_eq!(found, expected);
}

fn detail_of(together: &Together, label: &str) -> String {
    let view = together.view();
    view.rows
        .iter()
        .find(|row| row.label == label)
        .unwrap_or_else(|| panic!("missing row {label}"))
        .detail
        .clone()
}

fn has_row(together: &Together, label: &str) -> bool {
    together.view().rows.iter().any(|row| row.label == label)
}

fn index_of(together: &Together, label: &str) -> usize {
    let view = together.view();
    view.rows
        .iter()
        .position(|row| row.label == label)
        .unwrap_or_else(|| panic!("missing row {label}"))
}

fn focus(together: &mut Together, label: &str) {
    let index = index_of(together, label);
    move_to(together, index);
}

fn move_to(together: &mut Together, index: usize) {
    let selected = together.view().selected;
    if index > selected {
        for _ in selected..index {
            assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        }
    } else {
        for _ in index..selected {
            assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        }
    }
    assert_eq!(together.view().selected, index);
}

fn open_from_hub(caps: NetCaps, label: &str) -> Together {
    let mut together = Together::new(caps);
    let index = index_of(&together, label);
    move_to(&mut together, index);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
    together
}

fn listed(course: &str, mode: RideMode, riders: u32, capacity: u32) -> ListedRide {
    ListedRide {
        course: course.to_owned(),
        mode,
        riders,
        capacity,
    }
}

fn lobby_kits() -> Vec<RiderOption> {
    vec![
        RiderOption {
            id: "default".to_owned(),
            name: "Default".to_owned(),
        },
        RiderOption {
            id: "sunrise".to_owned(),
            name: "Sunrise".to_owned(),
        },
    ]
}

fn group_lobby(host: bool, gathering: bool, mode: RideMode) -> LobbyModel {
    LobbyModel {
        local_is_host: host,
        gathering,
        mode,
        visibility: Visibility::Friends,
        laps: 3,
        bots: 2,
        fish: false,
        powerups: false,
        trainers_only: false,
        course: "Penguin Pass".to_owned(),
        riders: vec![
            LobbyRider {
                name: "Ada".to_owned(),
                local: true,
                real_trainer: false,
                kit_name: "Default".to_owned(),
            },
            LobbyRider {
                name: "Bea".to_owned(),
                local: false,
                real_trainer: false,
                kit_name: "Sunrise".to_owned(),
            },
            LobbyRider {
                name: "Cal".to_owned(),
                local: false,
                real_trainer: true,
                kit_name: "Default".to_owned(),
            },
        ],
        local_kit_id: "default".to_owned(),
        kits: lobby_kits(),
    }
}

#[test]
fn hub_rows_follow_caps() {
    let both = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    assert_labels(
        &both,
        &[
            "Host a ride",
            "Friends riding",
            "Find a ride",
            "Ride now",
            "Join an address",
        ],
    );
    assert_eq!(both.view().title, "Ride together");
    assert_eq!(both.view().detail, "");
    assert_eq!(both.page(), Page::Hub);

    let steam = Together::new(NetCaps {
        steam: true,
        direct: false,
    });
    assert_labels(
        &steam,
        &["Host a ride", "Friends riding", "Find a ride", "Ride now"],
    );
    assert_eq!(steam.view().detail, "");

    let direct = Together::new(NetCaps {
        steam: false,
        direct: true,
    });
    assert_labels(&direct, &["Host on this network", "Join an address"]);
    assert_eq!(direct.view().detail, STEAM_DOWN);

    let neither = Together::new(NetCaps {
        steam: false,
        direct: false,
    });
    assert!(neither.view().rows.is_empty());
    assert_eq!(neither.view().detail, STEAM_DOWN);
}

#[test]
fn empty_hub_closes_without_hosting() {
    let mut together = Together::new(NetCaps {
        steam: false,
        direct: false,
    });
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
    assert_eq!(together.page(), Page::Hub);
    assert_eq!(together.handle(Command::Back), TogetherEffect::Close);
    assert_eq!(together.page(), Page::Hub);
}

#[test]
fn host_stays_on_the_hub_until_set_lobby() {
    let mut steam = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    assert_eq!(steam.handle(Command::Up), TogetherEffect::None);
    assert_eq!(steam.view().selected, 0);
    assert_eq!(steam.handle(Command::Left), TogetherEffect::None);
    assert_eq!(steam.handle(Command::Right), TogetherEffect::None);
    assert_eq!(steam.handle(Command::Accept), TogetherEffect::Host);
    assert_eq!(steam.page(), Page::Hub);
    assert_eq!(steam.view().detail, "");
    steam.set_lobby(group_lobby(true, true, RideMode::Ride));
    assert_eq!(steam.page(), Page::Lobby);
    assert_eq!(steam.view().selected, 0);

    let mut direct = Together::new(NetCaps {
        steam: false,
        direct: true,
    });
    assert_eq!(direct.view().rows[0].label, "Host on this network");
    assert_eq!(direct.handle(Command::Accept), TogetherEffect::Host);
    assert_eq!(direct.page(), Page::Hub);
    assert_eq!(direct.view().detail, STEAM_DOWN);

    let mut steam_only = Together::new(NetCaps {
        steam: true,
        direct: false,
    });
    let ride_now = index_of(&steam_only, "Ride now");
    move_to(&mut steam_only, ride_now);
    assert_eq!(steam_only.handle(Command::Accept), TogetherEffect::RideNow);
    assert_eq!(steam_only.page(), Page::Hub);
    let last = steam_only.view().rows.len() - 1;
    move_to(&mut steam_only, last);
    assert_eq!(steam_only.handle(Command::Down), TogetherEffect::None);
    assert_eq!(steam_only.view().selected, last);
    assert_eq!(steam_only.handle(Command::Back), TogetherEffect::Close);
}

#[test]
fn friends_empty_and_join_the_second() {
    let mut together = open_from_hub(
        NetCaps {
            steam: true,
            direct: true,
        },
        "Friends riding",
    );
    assert_eq!(together.page(), Page::Friends);
    assert_eq!(together.view().title, "Friends riding");
    assert_eq!(together.view().detail, "No friends are riding.");
    assert!(together.view().rows.is_empty());
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);

    together.set_friends(vec!["Ada".to_owned(), "Bea".to_owned()]);
    assert_eq!(together.view().detail, "");
    assert_labels(&together, &["Ada", "Bea"]);
    move_to(&mut together, 1);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.view().selected, 1);
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::JoinFriend(1)
    );
    assert_eq!(together.page(), Page::Friends);
    together.set_friends(vec!["Cal".to_owned()]);
    assert_labels(&together, &["Cal"]);
    assert_eq!(together.view().selected, 0);
    assert_eq!(together.handle(Command::Back), TogetherEffect::None);
    assert_eq!(together.page(), Page::Hub);
    assert_eq!(together.view().detail, "");
}

#[test]
fn find_empty_and_join_a_listed_ride() {
    let mut together = open_from_hub(
        NetCaps {
            steam: true,
            direct: false,
        },
        "Find a ride",
    );
    assert_eq!(together.page(), Page::Find);
    assert_eq!(together.view().detail, "No open rides.");
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);

    together.set_rides(vec![
        listed("Desert 10 km", RideMode::Race, 4, 16),
        listed("Lonely Road", RideMode::Ride, 1, 16),
    ]);
    assert_eq!(together.view().detail, "");
    let view = together.view();
    assert_eq!(view.rows[0].label, "Desert 10 km");
    assert!(view.rows[0].detail.contains("4/16"));
    assert!(view.rows[0].detail.contains("Race"));
    assert_eq!(view.rows[0].detail, "Race · 4/16");
    move_to(&mut together, 1);
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::JoinListed(1)
    );
    assert_eq!(together.page(), Page::Find);
    assert_eq!(together.handle(Command::Back), TogetherEffect::None);
    assert_eq!(together.page(), Page::Hub);
}

#[test]
fn set_lobby_replaces_the_open_screen() {
    for label in ["Friends riding", "Find a ride", "Join an address"] {
        let mut together = open_from_hub(
            NetCaps {
                steam: true,
                direct: true,
            },
            label,
        );
        together.set_lobby(group_lobby(true, true, RideMode::Ride));
        assert_eq!(together.page(), Page::Lobby);
        assert_eq!(together.view().selected, 0);
        assert_eq!(together.view().title, "Lobby");
    }
}

#[test]
fn address_d_pad_edits_the_line() {
    for steam in [false, true] {
        let mut together = open_from_hub(
            NetCaps {
                steam,
                direct: true,
            },
            "Join an address",
        );
        assert_eq!(together.page(), Page::Address);
        assert_eq!(together.view().rows[0].label, "127.0.0.1");
        assert_eq!(together.view().cursor, Some(0));
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127.0.0.1");
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "227.0.0.1");
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127.0.0.1");
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.view().cursor, Some(1));
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "137.0.0.1");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.view().cursor, Some(0));
        for _ in 0..9 {
            assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        }
        assert_eq!(together.view().cursor, Some(9));
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "137.0.0.10");
        assert_eq!(together.view().cursor, Some(9));
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(together.view().cursor, Some(10));
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "137.0.0.1");
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "137.0.0.0");
        assert_eq!(together.handle(Command::Back), TogetherEffect::None);
        assert_eq!(together.page(), Page::Hub);
        if steam {
            assert_eq!(together.view().detail, "");
        } else {
            assert_eq!(together.view().detail, STEAM_DOWN);
        }
        let index = index_of(&together, "Join an address");
        move_to(&mut together, index);
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(together.view().rows[0].label, "127.0.0.1");
        assert_eq!(together.view().cursor, Some(0));
    }
}

#[test]
fn address_cycles_dot_colon_and_stops_at_max_length() {
    let mut together = open_from_hub(
        NetCaps {
            steam: true,
            direct: true,
        },
        "Join an address",
    );
    for _ in 0..3 {
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    }
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.view().rows[0].label, "127:0.0.1");
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.view().rows[0].label, "127.0.0.1");
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.view().rows[0].label, "127.:.0.1");

    together.address = "a".to_owned();
    together.address_cursor = 0;
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.address, "1");

    together.address = "1".repeat(MAX_ADDRESS_CHARS);
    together.address_cursor = MAX_ADDRESS_CHARS;
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.address.chars().count(), MAX_ADDRESS_CHARS);

    together.address.clear();
    together.address_cursor = 0;
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert!(together.address.is_empty());
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.address, "0");
}

#[test]
fn address_accept_judges_the_text() {
    let accepted = [
        "127.0.0.1",
        "10.0.0.2:7979",
        "10.0.0.2:65535",
        "10.0.0.2:1",
        "0.0.0.0",
        "255.255.255.255",
    ];
    for text in accepted {
        let (effect, detail, page) = judge(text);
        assert_eq!(
            effect,
            TogetherEffect::JoinAddress(text.to_owned()),
            "{text}"
        );
        assert_eq!(detail, "");
        assert_eq!(page, Page::Address);
    }
    let rejected = [
        "",
        "999.1.1.1",
        ":7979",
        "10.0.0.2:0",
        "10.0.0.2:65536",
        "10.0.0.2:",
        "10.0.0.2:abc",
        "10.0.0",
        "1.2.3.4.5",
        "256.0.0.1",
        "10.0.0.a",
        "10.0.0.1234",
        "027.0.0.1",
    ];
    for text in rejected {
        let (effect, detail, page) = judge(text);
        assert_eq!(effect, TogetherEffect::None, "{text}");
        assert_eq!(detail, ADDRESS_HINT);
        assert_eq!(page, Page::Address);
    }
}

fn judge(text: &str) -> (TogetherEffect, String, Page) {
    let mut together = open_from_hub(
        NetCaps {
            steam: false,
            direct: true,
        },
        "Join an address",
    );
    together.address = text.to_owned();
    together.address_cursor = 0;
    together.address_error = false;
    let effect = together.handle(Command::Accept);
    let detail = together.view().detail;
    (effect, detail, together.page())
}

#[test]
fn address_edit_clears_a_rejection_and_back_does_not_join() {
    let mut together = open_from_hub(
        NetCaps {
            steam: true,
            direct: true,
        },
        "Join an address",
    );
    together.address = "999.1.1.1".to_owned();
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
    assert_eq!(together.view().detail, ADDRESS_HINT);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.view().detail, ADDRESS_HINT);
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.view().detail, "");
    together.address = "10.0.0.2:7979".to_owned();
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::JoinAddress("10.0.0.2:7979".to_owned())
    );
    assert_eq!(together.page(), Page::Address);
    assert_eq!(together.handle(Command::Back), TogetherEffect::None);
    assert_eq!(together.page(), Page::Hub);
}

#[test]
fn host_cycles_mode_visibility_and_laps() {
    assert_eq!(MIN_LAPS, 1);
    assert_eq!(MAX_LAPS, 20);
    assert_eq!(MAX_BOTS, 8);
    let mut together = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    together.set_lobby(group_lobby(true, true, RideMode::Ride));
    assert_labels(
        &together,
        &[
            "Ada",
            "Bea",
            "Cal",
            "Jersey",
            "Course",
            "Mode",
            "Visibility",
            "Bots",
            "Fish",
            "Powerups",
            "Trainers only",
            "Invite",
            "Start",
            "Leave group",
        ],
    );
    assert_eq!(detail_of(&together, "Ada"), "Default · you");
    assert_eq!(detail_of(&together, "Bea"), "Sunrise · keyboard");
    assert_eq!(detail_of(&together, "Cal"), "Default");
    assert_eq!(detail_of(&together, "Course"), "Penguin Pass");
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.view().selected, 0);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    assert_eq!(together.view().selected, 1);

    focus(&mut together, "Mode");
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetMode(RideMode::Race)
    );
    assert_eq!(detail_of(&together, "Mode"), "Race");
    assert!(has_row(&together, "Laps"));
    assert!(has_row(&together, "Trainers only"));
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetMode(RideMode::Ride)
    );
    assert!(!has_row(&together, "Laps"));
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetMode(RideMode::Race)
    );

    focus(&mut together, "Visibility");
    assert_eq!(detail_of(&together, "Visibility"), "Friends");
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetVisibility(Visibility::Open)
    );
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetVisibility(Visibility::Invite)
    );
    assert_eq!(detail_of(&together, "Visibility"), "Invite only");
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetVisibility(Visibility::Friends)
    );
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetVisibility(Visibility::Invite)
    );
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetVisibility(Visibility::Open)
    );
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetVisibility(Visibility::Friends)
    );

    focus(&mut together, "Laps");
    assert_eq!(detail_of(&together, "Laps"), "3");
    assert_eq!(together.handle(Command::Right), TogetherEffect::SetLaps(4));
    assert_eq!(detail_of(&together, "Laps"), "4");
    let at_laps = together.view().selected;
    let mut at_max = group_lobby(true, true, RideMode::Race);
    at_max.laps = 20;
    together.set_lobby(at_max);
    assert_eq!(together.view().selected, at_laps);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(detail_of(&together, "Laps"), "20");
    let mut at_min = group_lobby(true, true, RideMode::Race);
    at_min.laps = 1;
    together.set_lobby(at_min);
    assert_eq!(together.view().selected, at_laps);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::SetLaps(2));
}

#[test]
fn host_toggles_rows_and_can_start() {
    let mut together = Together::new(NetCaps {
        steam: true,
        direct: false,
    });
    together.set_lobby(group_lobby(true, true, RideMode::Ride));
    assert!(has_row(&together, "Invite"));
    assert!(has_row(&together, "Trainers only"));

    focus(&mut together, "Course");
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
    assert_eq!(detail_of(&together, "Course"), "Penguin Pass");

    focus(&mut together, "Bots");
    assert_eq!(detail_of(&together, "Bots"), "2");
    assert_eq!(together.handle(Command::Right), TogetherEffect::SetBots(3));
    let at_bots = together.view().selected;
    let mut none = group_lobby(true, true, RideMode::Ride);
    none.bots = 0;
    together.set_lobby(none);
    assert_eq!(together.view().selected, at_bots);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    let mut full = group_lobby(true, true, RideMode::Ride);
    full.bots = 8;
    together.set_lobby(full);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(detail_of(&together, "Bots"), "8");

    focus(&mut together, "Fish");
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(detail_of(&together, "Fish"), "Off");
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::SetFish(true)
    );
    assert_eq!(detail_of(&together, "Fish"), "On");
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::SetFish(false)
    );

    focus(&mut together, "Powerups");
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::SetPowerups(true)
    );
    assert_eq!(detail_of(&together, "Powerups"), "On");

    focus(&mut together, "Trainers only");
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::SetTrainersOnly(true)
    );
    assert_eq!(detail_of(&together, "Trainers only"), "On");

    focus(&mut together, "Invite");
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Accept), TogetherEffect::Invite);

    focus(&mut together, "Start");
    assert_eq!(together.handle(Command::Accept), TogetherEffect::Start);
    assert!(has_row(&together, "Start"));

    focus(&mut together, "Leave group");
    assert_eq!(together.handle(Command::Accept), TogetherEffect::Leave);
    assert_eq!(together.page(), Page::Lobby);
    assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
    assert_eq!(together.page(), Page::Lobby);
}

#[test]
fn host_removes_another_rider_only() {
    let mut together = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    together.set_lobby(group_lobby(true, true, RideMode::Ride));
    move_to(&mut together, 0);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    move_to(&mut together, 1);
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::RemoveRider(1)
    );
    assert!(has_row(&together, "Bea"));
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    move_to(&mut together, 2);
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::RemoveRider(2)
    );
}

#[test]
fn client_cannot_edit_and_back_leaves() {
    for steam in [false, true] {
        let mut together = Together::new(NetCaps {
            steam,
            direct: true,
        });
        together.set_lobby(group_lobby(false, true, RideMode::Ride));
        assert!(!has_row(&together, "Start"));
        assert!(has_row(&together, "Trainers only"));
        if steam {
            assert!(has_row(&together, "Invite"));
            assert_eq!(detail_of(&together, "Visibility"), "Friends");
        } else {
            assert!(!has_row(&together, "Invite"));
            assert_eq!(detail_of(&together, "Visibility"), "This network");
        }
        assert_eq!(together.handle(Command::Up), TogetherEffect::None);
        assert_eq!(together.view().selected, 0);
        assert_eq!(together.handle(Command::Down), TogetherEffect::None);
        focus(&mut together, "Mode");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Mode"), "Ride");
        focus(&mut together, "Visibility");
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        assert_eq!(together.handle(Command::Right), TogetherEffect::None);
        move_to(&mut together, 1);
        assert_eq!(together.handle(Command::Left), TogetherEffect::None);
        focus(&mut together, "Fish");
        assert_eq!(together.handle(Command::Accept), TogetherEffect::None);
        assert_eq!(detail_of(&together, "Fish"), "Off");
        if steam {
            focus(&mut together, "Invite");
            assert_eq!(together.handle(Command::Accept), TogetherEffect::Invite);
        }
        assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
        assert_eq!(together.page(), Page::Lobby);
    }
}

#[test]
fn start_is_hidden_when_the_ride_has_begun() {
    let mut together = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    together.set_lobby(group_lobby(true, false, RideMode::Race));
    assert!(!has_row(&together, "Start"));
    assert!(has_row(&together, "Laps"));
    assert!(has_row(&together, "Trainers only"));
    together.set_lobby(group_lobby(true, true, RideMode::Race));
    assert!(has_row(&together, "Start"));
    together.set_lobby(group_lobby(false, true, RideMode::Race));
    assert!(!has_row(&together, "Start"));
}

#[test]
fn steam_down_host_has_no_steam_rows() {
    let mut together = Together::new(NetCaps {
        steam: false,
        direct: true,
    });
    together.set_lobby(group_lobby(true, true, RideMode::Ride));
    assert!(!has_row(&together, "Invite"));
    assert!(has_row(&together, "Start"));
    assert!(has_row(&together, "Trainers only"));
    assert_eq!(detail_of(&together, "Visibility"), "This network");
    assert_eq!(together.handle(Command::Up), TogetherEffect::None);
    assert_eq!(together.handle(Command::Down), TogetherEffect::None);
    focus(&mut together, "Visibility");
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    assert_eq!(detail_of(&together, "Visibility"), "This network");
    focus(&mut together, "Mode");
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetMode(RideMode::Race)
    );
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetMode(RideMode::Ride)
    );
    move_to(&mut together, 0);
    assert_eq!(together.handle(Command::Left), TogetherEffect::None);
    move_to(&mut together, 1);
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::RemoveRider(1)
    );
    assert_eq!(together.handle(Command::Right), TogetherEffect::None);
    focus(&mut together, "Fish");
    assert_eq!(
        together.handle(Command::Accept),
        TogetherEffect::SetFish(true)
    );
    focus(&mut together, "Start");
    assert_eq!(together.handle(Command::Accept), TogetherEffect::Start);
    assert_eq!(together.handle(Command::Back), TogetherEffect::Leave);
    assert_eq!(together.page(), Page::Lobby);
}

#[test]
fn result_line_formats_finishers_and_dropouts() {
    assert_eq!(
        result_line(1, "Ada", Some(1_203.0), Some(186)),
        "1  Ada  20:03  186 W"
    );
    assert_eq!(
        result_line(1, "Ada", Some(3_723.0), Some(186)),
        "1  Ada  1:02:03  186 W"
    );
    assert_eq!(result_line(1, "Ada", None, Some(186)), "—  Ada  —");
    assert_eq!(result_line(2, "Bea", Some(65.0), None), "2  Bea  1:05");
    assert_eq!(result_line(1, "Ada", Some(3_599.0), None), "1  Ada  59:59");
    assert_eq!(
        result_line(1, "Ada", Some(3_600.0), None),
        "1  Ada  1:00:00"
    );
    assert_eq!(result_line(1, "Ada", Some(1_202.4), None), "1  Ada  20:02");
    assert_eq!(result_line(1, "Ada", Some(1_202.6), None), "1  Ada  20:03");
    assert_eq!(result_line(1, "Ada", Some(-5.0), None), "1  Ada  0:00");
    assert_eq!(result_line(1, "Ada", Some(f64::NAN), Some(10)), "—  Ada  —");
    assert_eq!(
        result_line(1, "Ada", Some(f64::INFINITY), None),
        "—  Ada  —"
    );
}

#[test]
fn nearby_wraps_a_full_lap_back_beside_the_rider() {
    let own = 1_000.0;
    let lap = 5_000.0;
    let lines = nearby(
        own,
        lap,
        &[
            NearbyInput {
                name: "Far".to_owned(),
                distance_m: own - 40.0,
                stale: false,
            },
            NearbyInput {
                name: "Lap".to_owned(),
                distance_m: own + lap + 2.0,
                stale: true,
            },
            NearbyInput {
                name: "Near".to_owned(),
                distance_m: own - 8.0,
                stale: false,
            },
        ],
    );
    assert_eq!(lines.len(), 3);
    assert_eq!(lines[0].name, "Lap");
    assert!(lines[0].ahead);
    assert_eq!(lines[0].gap_m, 2.0);
    assert!(lines[0].stale);
    assert_eq!(lines[1].name, "Near");
    assert!(!lines[1].ahead);
    assert_eq!(lines[1].gap_m, 8.0);
    assert_eq!(lines[2].name, "Far");
    assert!(!lines[2].ahead);
    assert_eq!(lines[2].gap_m, 40.0);
}

#[test]
fn nearby_breaks_ties_and_skips_a_useless_lap() {
    assert!(nearby(0.0, 10.0, &[]).is_empty());
    let tied = nearby(
        0.0,
        0.0,
        &[
            NearbyInput {
                name: "First".to_owned(),
                distance_m: 5.0,
                stale: false,
            },
            NearbyInput {
                name: "Second".to_owned(),
                distance_m: 5.0,
                stale: false,
            },
        ],
    );
    assert_eq!(tied.len(), 2);
    assert_eq!(tied[0].name, "First");
    assert!(tied[0].ahead);
    assert_eq!(tied[0].gap_m, 5.0);
    assert_eq!(tied[1].name, "Second");
    assert!(tied[1].ahead);
    assert_eq!(tied[1].gap_m, 5.0);

    let own = 1_000.0;
    let remote = own + 400.0;
    for lap in [0.0, -10.0, f64::NAN, f64::INFINITY] {
        let lines = nearby(
            own,
            lap,
            &[NearbyInput {
                name: "A".to_owned(),
                distance_m: remote,
                stale: false,
            }],
        );
        assert_eq!(lines.len(), 1, "lap {lap}");
        assert_eq!(lines[0].gap_m, 400.0);
    }

    let same = nearby(
        100.0,
        1_000.0,
        &[
            NearbyInput {
                name: "Same".to_owned(),
                distance_m: 100.0,
                stale: false,
            },
            NearbyInput {
                name: "Back".to_owned(),
                distance_m: 90.0,
                stale: false,
            },
        ],
    );
    assert_eq!(same.len(), 1);
    assert_eq!(same[0].name, "Back");

    let skipped = nearby(
        0.0,
        100.0,
        &[
            NearbyInput {
                name: "Nan".to_owned(),
                distance_m: f64::NAN,
                stale: false,
            },
            NearbyInput {
                name: "Ok".to_owned(),
                distance_m: 4.0,
                stale: false,
            },
        ],
    );
    assert_eq!(skipped.len(), 1);
    assert_eq!(skipped[0].name, "Ok");
}

fn nearby_input(name: &str, distance_m: f64) -> NearbyInput {
    NearbyInput {
        name: name.to_owned(),
        distance_m,
        stale: false,
    }
}

#[test]
fn nearby_keeps_three_ahead_furthest_first() {
    let lines = nearby(
        1_000.0,
        5_000.0,
        &[
            nearby_input("Close", 1_100.0),
            nearby_input("Mid", 1_200.0),
            nearby_input("Far", 1_400.0),
        ],
    );
    assert_eq!(
        lines
            .iter()
            .map(|line| line.name.as_str())
            .collect::<Vec<_>>(),
        ["Far", "Mid", "Close"]
    );
    assert!(lines.iter().all(|line| line.ahead));
}

#[test]
fn nearby_includes_1500_m_and_drops_1501_m() {
    let inside = nearby(0.0, 10_000.0, &[nearby_input("Edge", 1_500.0)]);
    assert_eq!(inside.len(), 1);
    assert_eq!(inside[0].name, "Edge");
    assert_eq!(inside[0].gap_m, 1_500.0);

    let outside = nearby(0.0, 10_000.0, &[nearby_input("Past", 1_501.0)]);
    assert!(outside.is_empty());
}

#[test]
fn nearby_caps_at_eight_nearest() {
    let riders: Vec<NearbyInput> = (1..=9)
        .map(|n| nearby_input(&format!("R{n}"), f64::from(n) * 100.0))
        .collect();
    let lines = nearby(0.0, 10_000.0, &riders);
    assert_eq!(lines.len(), 8);
    assert_eq!(
        lines
            .iter()
            .map(|line| line.name.as_str())
            .collect::<Vec<_>>(),
        ["R8", "R7", "R6", "R5", "R4", "R3", "R2", "R1"]
    );
    assert!(lines.iter().all(|line| line.name != "R9"));
}

#[test]
fn riders_chip_is_solo_or_a_count() {
    assert_eq!(riders_chip(0, false), ("Solo".to_owned(), String::new()));
    assert_eq!(riders_chip(0, true), ("Solo".to_owned(), String::new()));
    assert_eq!(riders_chip(3, true), ("Solo".to_owned(), String::new()));
    assert_eq!(riders_chip(3, false), ("Riders".to_owned(), "3".to_owned()));
}

#[test]
fn toast_sentences_are_exact() {
    assert_eq!(toast("Ada", &NetNotice::Joined), "Ada joined");
    assert_eq!(toast("Ada", &NetNotice::JoinedRide), "Joined the ride");
    assert_eq!(toast("Ada", &NetNotice::Left), "Ada left");
    assert_eq!(toast("Ada", &NetNotice::Lost), "Ada lost connection");
    assert_eq!(
        toast("Ada", &NetNotice::HostLost),
        "The host lost connection"
    );
    assert_eq!(toast("Ada", &NetNotice::NewHost), "Ada is the host");
    assert_eq!(
        toast("Ada", &NetNotice::Countdown { seconds: 10 }),
        "Starting in 10 s"
    );
    assert_eq!(toast("Ada", &NetNotice::Finished), "Ada finished");
    assert_eq!(toast("Ada", &NetNotice::RidingSolo), "Riding solo");
    assert_eq!(
        toast(
            "Ada",
            &NetNotice::Refused("race already started".to_owned())
        ),
        "race already started"
    );
}

#[test]
fn gap_neighbour_tag_and_roster_lines() {
    assert_eq!(format_gap_m(12.0, true), "+12 m");
    assert_eq!(format_gap_m(8.0, false), "−8 m");
    assert_eq!(format_gap_m(1_200.0, true), "+1.2 km");
    assert_eq!(format_gap_m(f64::NAN, true), MISSING);
    assert_eq!(format_signed_gap_m(-8.0), "−8 m");
    let line = NearbyLine {
        peer_index: 0,
        name: "Bea".to_owned(),
        ahead: true,
        gap_m: 12.0,
        stale: false,
    };
    assert_eq!(neighbour_line(&line), "Bea  +12 m");
    let tag = human_name_tag("Ada", false, true);
    assert_eq!(tag.text, "Ada keyboard");
    assert!(tag.stale);
    let rows = pause_roster_rows(&[
        RosterGapLine {
            name: "Near".to_owned(),
            gap_m: -5.0,
            stale: false,
        },
        RosterGapLine {
            name: "Far".to_owned(),
            gap_m: 40.0,
            stale: true,
        },
    ]);
    assert_eq!(rows[0].label, "Far");
    assert_eq!(rows[0].detail, "+40 m · weak");
    assert_eq!(rows[1].label, "Near");
    assert_eq!(rows[1].detail, "−5 m");
}

#[test]
fn group_hud_hides_when_the_room_is_closed() {
    let hud = group_ride_hud(false, false, 2, 100.0, 1_000.0, 180.0, &[]);
    assert!(hud.chip_label.is_empty());
    assert!(hud.neighbours.is_empty());
}

#[test]
fn group_ride_hud_returns_structured_neighbours() {
    let hud = group_ride_hud(
        true,
        false,
        2,
        1_000.0,
        5_000.0,
        180.0,
        &[
            PeerSample {
                name: "Ahead".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: None,
                bot: false,
            },
            PeerSample {
                name: "Behind".to_owned(),
                distance_m: 992.0,
                stale: true,
                power_w: None,
                bot: false,
            },
        ],
    );
    assert_eq!(hud.chip_label, "Riders");
    assert_eq!(hud.chip_detail, "2");
    assert_eq!(hud.neighbours.len(), 3);
    assert_eq!(hud.neighbours[0].name, "Ahead");
    assert_eq!(hud.neighbours[0].gap, "+12 m");
    assert!(!hud.neighbours[0].stale);
    assert_eq!(hud.neighbours[1].name, "You");
    assert_eq!(hud.neighbours[1].gap, "180 W");
    assert!(!hud.neighbours[1].stale);
    assert_eq!(hud.neighbours[2].name, "Behind");
    assert_eq!(hud.neighbours[2].gap, "−8 m");
    assert!(hud.neighbours[2].stale);

    let no_peers = group_ride_hud(true, false, 0, 100.0, 1_000.0, 180.0, &[]);
    assert!(no_peers.neighbours.is_empty());

    let solo = group_ride_hud(true, true, 0, 100.0, 1_000.0, 180.0, &[]);
    assert!(solo.neighbours.is_empty());

    let closed = group_ride_hud(false, false, 2, 100.0, 1_000.0, 180.0, &[]);
    assert!(closed.neighbours.is_empty());
}

#[test]
fn group_ride_hud_solo_bots_show_chip_and_bot_watts() {
    let hud = group_ride_hud(
        false,
        true,
        2,
        1_000.0,
        5_000.0,
        175.0,
        &[
            PeerSample {
                name: "BotAhead".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: Some(186.4),
                bot: true,
            },
            PeerSample {
                name: "BotBehind".to_owned(),
                distance_m: 992.0,
                stale: false,
                power_w: Some(210.0),
                bot: true,
            },
        ],
    );
    assert_eq!(hud.chip_label, "Riders");
    assert_eq!(hud.chip_detail, "2");
    let ahead = hud
        .neighbours
        .iter()
        .find(|row| row.name == "BotAhead")
        .expect("BotAhead");
    let behind = hud
        .neighbours
        .iter()
        .find(|row| row.name == "BotBehind")
        .expect("BotBehind");
    assert_eq!(ahead.gap, "+12 m  186 W");
    assert_eq!(behind.gap, "−8 m  210 W");
    let you = hud
        .neighbours
        .iter()
        .find(|row| row.name == "You")
        .expect("You");
    assert_eq!(you.gap, "175 W");
}

#[test]
fn group_ride_hud_human_neighbour_gap_only() {
    let hud = group_ride_hud(
        true,
        false,
        1,
        1_000.0,
        5_000.0,
        180.0,
        &[PeerSample {
            name: "Human".to_owned(),
            distance_m: 1_012.0,
            stale: false,
            power_w: Some(200.0),
            bot: false,
        }],
    );
    let human = hud
        .neighbours
        .iter()
        .find(|row| row.name == "Human")
        .expect("Human");
    assert_eq!(human.gap, "+12 m");
}

#[test]
fn group_ride_hud_duplicate_name_bot_watts_not_human() {
    let hud = group_ride_hud(
        false,
        false,
        2,
        1_000.0,
        5_000.0,
        180.0,
        &[
            PeerSample {
                name: "Signe".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: Some(186.0),
                bot: true,
            },
            PeerSample {
                name: "Signe".to_owned(),
                distance_m: 992.0,
                stale: false,
                power_w: Some(200.0),
                bot: false,
            },
        ],
    );
    assert_eq!(hud.neighbours[0].name, "Signe");
    assert_eq!(hud.neighbours[0].gap, "+12 m  186 W");
    assert_eq!(hud.neighbours[1].name, "You");
    assert_eq!(hud.neighbours[2].name, "Signe");
    assert_eq!(hud.neighbours[2].gap, "−8 m");
}

#[test]
fn group_ride_hud_mixed_nearest_bot_watts_human_gap_only() {
    let hud = group_ride_hud(
        false,
        false,
        2,
        1_000.0,
        5_000.0,
        180.0,
        &[
            PeerSample {
                name: "Bot".to_owned(),
                distance_m: 1_012.0,
                stale: false,
                power_w: Some(150.0),
                bot: true,
            },
            PeerSample {
                name: "Human".to_owned(),
                distance_m: 992.0,
                stale: false,
                power_w: Some(220.0),
                bot: false,
            },
        ],
    );
    let bot = hud
        .neighbours
        .iter()
        .find(|row| row.name == "Bot")
        .expect("Bot");
    let human = hud
        .neighbours
        .iter()
        .find(|row| row.name == "Human")
        .expect("Human");
    assert_eq!(bot.gap, "+12 m  150 W");
    assert_eq!(human.gap, "−8 m");
}

#[test]
fn group_ride_hud_bot_missing_power_keeps_gap_only() {
    let hud = group_ride_hud(
        false,
        false,
        1,
        1_000.0,
        5_000.0,
        180.0,
        &[PeerSample {
            name: "Bot".to_owned(),
            distance_m: 1_012.0,
            stale: false,
            power_w: None,
            bot: true,
        }],
    );
    let bot = hud
        .neighbours
        .iter()
        .find(|row| row.name == "Bot")
        .expect("Bot");
    assert_eq!(bot.gap, "+12 m");
}

#[test]
fn group_ride_hud_room_open_no_peers_still_solo() {
    let hud = group_ride_hud(true, false, 0, 100.0, 1_000.0, 180.0, &[]);
    assert_eq!(hud.chip_label, "Solo");
    assert!(hud.chip_detail.is_empty());
}

fn peer_sample(name: &str, distance_m: f64) -> PeerSample {
    PeerSample {
        name: name.to_owned(),
        distance_m,
        stale: false,
        power_w: None,
        bot: false,
    }
}

#[test]
fn group_ride_hud_you_sits_between_ahead_and_behind() {
    let hud = group_ride_hud(
        true,
        false,
        2,
        1_000.0,
        5_000.0,
        186.4,
        &[peer_sample("Ahead", 1_040.0), peer_sample("Behind", 980.0)],
    );
    assert_eq!(
        hud.neighbours
            .iter()
            .map(|row| row.name.as_str())
            .collect::<Vec<_>>(),
        ["Ahead", "You", "Behind"]
    );
    assert_eq!(hud.neighbours[1].gap, "186 W");
    assert!(!hud.neighbours[1].stale);
}

#[test]
fn group_ride_hud_nobody_inside_window_keeps_the_pill() {
    let hud = group_ride_hud(
        true,
        false,
        1,
        1_000.0,
        10_000.0,
        180.0,
        &[peer_sample("Far", 2_600.0)],
    );
    assert_eq!(hud.chip_label, "Riders");
    assert_eq!(hud.chip_detail, "1");
    assert!(hud.neighbours.is_empty());
}

#[test]
fn group_ride_hud_layout_geometry() {
    let layout = GROUP_RIDE_HUD_LAYOUT;
    assert_eq!(layout.right_x, 1248.0);
    assert!(layout.right_x - layout.max_card_w > 850.0 + 32.0);
    assert!(layout.min_y >= 76.0);
    assert_eq!(layout.height(0), layout.pill_h);

    let top_y = layout.min_y;
    for count in [1_usize, 2, 9] {
        let height = layout.height(count);
        let divider = layout.divider_y(top_y);
        let first_cap_top = layout.row_baseline_y(top_y, 0) - 0.70 * layout.font_size;
        assert!(first_cap_top > divider);
        let last_baseline = layout.row_baseline_y(top_y, count - 1);
        assert!(last_baseline < top_y + height);
        assert!(last_baseline > top_y);
    }
}

#[test]
fn race_finished_toast_formats_elapsed_time() {
    assert_eq!(race_finished_toast(1_203_000), "Race finished in 20:03");
}

#[test]
fn ordered_results_and_countdown() {
    let lines = ordered_result_lines(&[
        RaceResultEntry {
            name: "Bea".to_owned(),
            elapsed_s: Some(1_200.0),
            avg_power_w: None,
            local: false,
        },
        RaceResultEntry {
            name: "Ada".to_owned(),
            elapsed_s: Some(1_203.0),
            avg_power_w: Some(186),
            local: true,
        },
        RaceResultEntry {
            name: "Cal".to_owned(),
            elapsed_s: None,
            avg_power_w: None,
            local: false,
        },
    ]);
    assert_eq!(lines[0], "1  Bea  20:00");
    assert_eq!(lines[1], "2  Ada  20:03  186 W");
    assert_eq!(lines[2], "—  Cal  —");
    assert_eq!(start_line_text(10.5), Some("10".to_owned()));
    assert_eq!(start_line_text(10.0), Some("10".to_owned()));
    assert_eq!(start_line_text(1.2), Some("1".to_owned()));
    assert_eq!(start_line_text(0.8), Some("Go".to_owned()));
    assert_eq!(start_line_text(0.0), None);
    assert_eq!(countdown_seconds(10.4), Some(10));
}

#[test]
fn jersey_cycles_for_any_rider() {
    let mut together = Together::new(NetCaps {
        steam: true,
        direct: true,
    });
    together.set_lobby(group_lobby(false, true, RideMode::Ride));
    focus(&mut together, "Jersey");
    assert_eq!(detail_of(&together, "Jersey"), "Default");
    assert_eq!(
        together.handle(Command::Right),
        TogetherEffect::SetJersey("sunrise".to_owned())
    );
    assert_eq!(detail_of(&together, "Jersey"), "Sunrise");
    assert_eq!(
        together.handle(Command::Left),
        TogetherEffect::SetJersey("default".to_owned())
    );
}

#[test]
fn net_status_line_matches_script_contract() {
    let snapshot = NetTraceSnapshot {
        role: NetRole::Host,
        riders: 2,
        state: NetStateLabel::Riding,
        peers_drawn: 1,
        peer_nearby: true,
    };
    assert_eq!(
        net_status_line(&snapshot),
        "PENGUIN_PASS_NET role=host riders=2 state=riding peers_drawn=1"
    );
}

#[test]
fn feed_from_status_maps_room_and_lists() {
    use pp_session::{LobbyCaps, Rules, TogetherRider, TogetherStatus};

    let kits = lobby_kits();
    let status = TogetherStatus {
        caps: LobbyCaps {
            steam: false,
            direct: true,
        },
        lobby_ready: true,
        room_open: true,
        hosting: true,
        ride_state: RideState::Gathering,
        visibility: Visibility::Open,
        rules: Rules {
            mode: pp_session::RideMode::Ride,
            laps: 0,
            bot_count: 2,
            fish: true,
            powerups: false,
            trainers_only: false,
            time_of_day: "auto".to_owned(),
            weather: "clear".to_owned(),
        },
        course_label: "Penguin Pass".to_owned(),
        riders: vec![TogetherRider {
            rider_id: 1,
            name: "Ada".to_owned(),
            preset: "default".to_owned(),
            kit: "default".to_owned(),
            real_trainer: true,
            local: true,
            host: true,
        }],
        ride_list: vec![],
        friends: vec![pp_session::Friend {
            id: 7,
            name: "Bea".to_owned(),
        }],
        results: vec![],
        local_rider_id: Some(1),
        start_in_s: None,
    };
    let feed = feed_from_status(&status, &kits, "default");
    assert!(feed.caps.direct);
    assert_eq!(feed.friends, vec!["Bea".to_owned()]);
    let lobby = feed.lobby.expect("lobby");
    assert!(lobby.local_is_host);
    assert_eq!(lobby.bots, 2);
    assert!(lobby.fish);
}
