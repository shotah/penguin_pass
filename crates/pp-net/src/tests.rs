//! Wire format, pipe, and room tests.
//!
//! Time moves only through `tick`. Nothing here opens a socket or sleeps.

use std::collections::HashSet;
use std::time::Duration;

use proptest::prelude::*;

use crate::smooth::Smoother;
use crate::wire::{physics_ok, seq_is_newer};
use crate::{
    BotDesc, ClientRoom, CourseOffer, CoursePayload, Faults, Hello, HostRoom, LocalIdentity,
    MAX_SPEED_CM_S, MemoryNet, Message, PROTOCOL_VERSION, RefuseReason, RideMode, RiderFlags,
    RiderInfo, RiderQuantities, RiderState, RoomEvent, Rules, Snapshot, SnapshotEntry, decode,
    encode,
};

fn identity(name: &str) -> LocalIdentity {
    LocalIdentity {
        name: name.to_owned(),
        preset: "nils".to_owned(),
        kit: "default".to_owned(),
        real_trainer: false,
    }
}

fn hello(name: &str) -> Hello {
    Hello {
        build: "test".to_owned(),
        name: name.to_owned(),
        preset: "nils".to_owned(),
        kit: "default".to_owned(),
        real_trainer: false,
        previous_rider_id: None,
    }
}

fn course(json: &str) -> CoursePayload {
    CoursePayload {
        offer: CourseOffer::PenguinPass,
        reversed: false,
        route_json: json.to_owned(),
        fingerprint: 0xccb3_998f_bd11_8f27,
        label: "Penguin Pass".to_owned(),
    }
}

fn motion(
    seq: u16,
    clock_ms: u32,
    distance_m: f64,
    speed_mps: f32,
    power_w: f32,
    slot: f32,
) -> RiderState {
    RiderState::from_quantities(RiderQuantities {
        seq,
        clock_ms,
        distance_m,
        speed_mps,
        power_w,
        cadence_rpm: 90.0,
        heart_bpm: 0.0,
        slot,
        flags: RiderFlags::default(),
    })
}

struct Sim {
    net: MemoryNet,
    host: HostRoom,
    clients: Vec<(u64, ClientRoom)>,
}

impl Sim {
    fn new(faults: Faults) -> Self {
        Self::with_rules(faults, Rules::ride(), course("{}"))
    }

    fn with_rules(faults: Faults, rules: Rules, course: CoursePayload) -> Self {
        let net = MemoryNet::new(faults);
        let host = HostRoom::new(rules, course, identity("Host"), net.host_io());
        Self {
            net,
            host,
            clients: Vec::new(),
        }
    }

    fn join(&mut self, name: &str) -> usize {
        self.join_hello(hello(name))
    }

    fn join_hello(&mut self, hello: Hello) -> usize {
        let (id, io) = self.net.open_client();
        self.clients.push((id, ClientRoom::connect(io, hello)));
        self.clients.len() - 1
    }

    fn step(&mut self, dt: f64) {
        self.host.tick(dt);
        for (_, client) in &mut self.clients {
            client.tick(dt);
        }
    }

    fn spin(&mut self, seconds: f64) {
        self.spin_step(seconds, 0.05);
    }

    fn spin_step(&mut self, seconds: f64, step: f64) {
        let mut t = 0.0;
        while t + 1e-9 < seconds {
            let dt = step.min(seconds - t);
            self.step(dt);
            t += dt;
        }
    }
}

fn remote_distance(client: &ClientRoom, rider_id: u8) -> Option<f64> {
    client
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == rider_id)
        .map(|view| view.distance_m)
}

fn sample_hello(previous: Option<u8>) -> Hello {
    Hello {
        build: "0.1.3".to_owned(),
        name: "Ada".to_owned(),
        preset: "nils".to_owned(),
        kit: "default".to_owned(),
        real_trainer: true,
        previous_rider_id: previous,
    }
}

fn sample_welcome() -> Message {
    Message::Welcome(crate::Welcome {
        rider_id: 2,
        rules: Rules::ride(),
        course: CoursePayload {
            offer: CourseOffer::Generated {
                terrain: "desert".to_owned(),
                distance_km: 10,
                seed: 7,
            },
            reversed: true,
            route_json: "{\"points\":[1]}".to_owned(),
            fingerprint: 99,
            label: "Desert 10 km".to_owned(),
        },
        host_clock_ms: 1_500,
        ride_state: crate::RideState::Gathering,
        roster: crate::Roster {
            riders: vec![RiderInfo {
                rider_id: 1,
                peer_id: 0,
                name: "Host".to_owned(),
                preset: "sigrid".to_owned(),
                kit: "default".to_owned(),
                real_trainer: false,
            }],
        },
        results: crate::Results::default(),
        start_at_ms: None,
    })
}

fn sample_snapshot() -> Message {
    Message::Snapshot(Snapshot {
        host_clock_ms: 2_000,
        entries: vec![
            SnapshotEntry {
                rider_id: 1,
                state: motion(1, 2_000, 10.0, 5.0, 180.0, 2.0),
            },
            SnapshotEntry {
                rider_id: 2,
                state: motion(4, 2_000, 12.34, 8.5, 250.0, 3.5),
            },
            SnapshotEntry {
                rider_id: 17,
                state: motion(2, 2_000, 8.0, 4.0, 120.0, 1.0),
            },
        ],
    })
}

#[test]
fn postcard_kind_round_trip_and_version_refusal() {
    let state = RiderState::from_quantities(RiderQuantities {
        seq: 7,
        clock_ms: 1_000,
        distance_m: 12.34,
        speed_mps: 8.5,
        power_w: 250.0,
        cadence_rpm: 90.0,
        heart_bpm: 0.0,
        slot: 3.5,
        flags: RiderFlags {
            standing: true,
            coasting: false,
            powerup: false,
            finished: false,
            trainer_down: false,
        },
    });
    assert_eq!(state.distance_cm, 1_234);
    assert_eq!(state.speed_cm_s, 850);
    assert_eq!(state.power_w, 250);
    assert_eq!(state.cadence_rpm, 90);
    assert_eq!(state.heart_bpm, 0);
    assert_eq!(state.lane_q, 56);
    assert_eq!(state.flags, RiderFlags::STANDING);
    assert!((state.distance_m() - 12.34).abs() < 1e-9);
    assert!((state.speed_mps() - 8.5).abs() < 1e-4);
    assert_eq!(state.power_watts(), 250);
    assert_eq!(state.cadence(), 90);
    assert_eq!(state.heart(), 0);
    assert!((state.slot() - 3.5).abs() < 1e-6);
    assert!(state.rider_flags().standing);

    let saturated = RiderState::from_quantities(RiderQuantities {
        seq: 0,
        clock_ms: 0,
        distance_m: -5.0,
        speed_mps: 1.0e9,
        power_w: f32::NAN,
        cadence_rpm: -1.0,
        heart_bpm: 300.0,
        slot: 9.0,
        flags: RiderFlags::default(),
    });
    assert_eq!(saturated.distance_cm, 0);
    assert_eq!(saturated.speed_cm_s, u16::MAX);
    assert_eq!(saturated.power_w, 0);
    assert_eq!(saturated.cadence_rpm, 0);
    assert_eq!(saturated.heart_bpm, u8::MAX);
    assert_eq!(saturated.lane_q, 128);

    for hello in [sample_hello(None), sample_hello(Some(4))] {
        let message = Message::Hello(hello);
        let bytes = encode(&message).unwrap();
        assert_eq!(&bytes[..2], &[1, PROTOCOL_VERSION]);
        assert_eq!(decode(&bytes).unwrap(), message);
    }

    let welcome = sample_welcome();
    let bytes = encode(&welcome).unwrap();
    assert_eq!(&bytes[..2], &[2, PROTOCOL_VERSION]);
    let Message::Welcome(body) = decode(&bytes).unwrap() else {
        panic!("welcome");
    };
    assert!(!body.course.route_json.is_empty());
    assert_eq!(Message::Welcome(body), welcome);

    let snapshot = sample_snapshot();
    let bytes = encode(&snapshot).unwrap();
    assert_eq!(decode(&bytes).unwrap(), snapshot);
    let Message::Snapshot(body) = snapshot else {
        unreachable!();
    };
    assert!(body.entries.len() > 1);

    let bye = encode(&Message::Bye).unwrap();
    assert_eq!(bye, vec![13, PROTOCOL_VERSION]);
    assert_eq!(decode(&bye).unwrap(), Message::Bye);

    let mut flipped = encode(&Message::Hello(sample_hello(None))).unwrap();
    flipped[1] = 9;
    match decode(&flipped) {
        Err(crate::WireError::Version { local, remote }) => {
            assert_eq!(local, PROTOCOL_VERSION);
            assert_eq!(remote, 9);
        }
        other => panic!("version byte must not produce a message: {other:?}"),
    }

    assert!(matches!(decode(&[]), Err(crate::WireError::Empty)));
    assert!(matches!(decode(&[1]), Err(crate::WireError::Truncated)));
    assert!(matches!(
        decode(&[1, PROTOCOL_VERSION]),
        Err(crate::WireError::Truncated)
    ));
    assert!(matches!(
        decode(&[99, PROTOCOL_VERSION]),
        Err(crate::WireError::UnknownKind(99))
    ));
}

fn short_string() -> impl Strategy<Value = String> {
    "[a-z0-9]{0,6}"
}

fn arb_hello() -> impl Strategy<Value = Hello> {
    (
        short_string(),
        short_string(),
        short_string(),
        short_string(),
        any::<bool>(),
        prop::option::of(1u8..=16u8),
    )
        .prop_map(
            |(build, name, preset, kit, real_trainer, previous_rider_id)| Hello {
                build,
                name,
                preset,
                kit,
                real_trainer,
                previous_rider_id,
            },
        )
}

fn arb_rules() -> impl Strategy<Value = Rules> {
    (
        prop::bool::ANY,
        any::<u8>(),
        any::<u8>(),
        any::<bool>(),
        any::<bool>(),
        any::<bool>(),
        short_string(),
        short_string(),
    )
        .prop_map(
            |(race, laps, bot_count, fish, powerups, trainers_only, time_of_day, weather)| Rules {
                mode: if race { RideMode::Race } else { RideMode::Ride },
                laps,
                bot_count,
                fish,
                powerups,
                trainers_only,
                time_of_day,
                weather,
            },
        )
}

fn arb_state() -> impl Strategy<Value = RiderState> {
    (
        any::<u16>(),
        any::<u32>(),
        any::<u32>(),
        any::<u16>(),
        any::<u16>(),
        any::<u8>(),
        any::<u8>(),
        0u8..=128u8,
        any::<u8>(),
    )
        .prop_map(
            |(
                seq,
                clock_ms,
                distance_cm,
                speed_cm_s,
                power_w,
                cadence_rpm,
                heart_bpm,
                lane_q,
                flags,
            )| {
                RiderState {
                    seq,
                    clock_ms,
                    distance_cm,
                    speed_cm_s,
                    power_w,
                    cadence_rpm,
                    heart_bpm,
                    lane_q,
                    flags,
                }
            },
        )
}

fn arb_message() -> impl Strategy<Value = Message> {
    let hello = arb_hello().prop_map(Message::Hello);
    let welcome = (
        1u8..=16,
        arb_rules(),
        "[a-z]{1,8}",
        any::<bool>(),
        any::<u32>(),
        prop::bool::ANY,
    )
        .prop_map(
            |(rider_id, rules, route_json, reversed, host_clock_ms, riding)| {
                Message::Welcome(crate::Welcome {
                    rider_id,
                    rules,
                    course: CoursePayload {
                        offer: CourseOffer::LonelyRoad,
                        reversed,
                        route_json,
                        fingerprint: 3,
                        label: "road".to_owned(),
                    },
                    host_clock_ms,
                    ride_state: if riding {
                        crate::RideState::Riding
                    } else {
                        crate::RideState::Gathering
                    },
                    roster: crate::Roster { riders: Vec::new() },
                    results: crate::Results::default(),
                    start_at_ms: None,
                })
            },
        );
    let refuse = prop_oneof![
        Just(RefuseReason::Full),
        Just(RefuseReason::RaceStarted),
        Just(RefuseReason::Removed),
        (any::<u8>(), any::<u8>())
            .prop_map(|(local, remote)| RefuseReason::Version { local, remote }),
    ]
    .prop_map(|reason| Message::Refuse(crate::Refuse { reason }));
    let roster = prop::collection::vec(
        (
            1u8..=16,
            any::<u64>(),
            short_string(),
            short_string(),
            short_string(),
            any::<bool>(),
        ),
        0..3,
    )
    .prop_map(|rows| {
        Message::Roster(crate::Roster {
            riders: rows
                .into_iter()
                .map(
                    |(rider_id, peer_id, name, preset, kit, real_trainer)| RiderInfo {
                        rider_id,
                        peer_id,
                        name,
                        preset,
                        kit,
                        real_trainer,
                    },
                )
                .collect(),
        })
    });
    let rules = arb_rules().prop_map(Message::Rules);
    let countdown =
        any::<u32>().prop_map(|start_at_ms| Message::Countdown(crate::Countdown { start_at_ms }));
    let state = arb_state().prop_map(Message::State);
    let snapshot = (
        any::<u32>(),
        prop::collection::vec((1u8..=24, arb_state()), 1..4),
    )
        .prop_map(|(host_clock_ms, entries)| {
            Message::Snapshot(Snapshot {
                host_clock_ms,
                entries: entries
                    .into_iter()
                    .map(|(rider_id, state)| SnapshotEntry { rider_id, state })
                    .collect(),
            })
        });
    let ping = any::<u32>().prop_map(|client_ms| Message::Ping(crate::Ping { client_ms }));
    let pong = (any::<u32>(), any::<u32>())
        .prop_map(|(client_ms, host_ms)| Message::Pong(crate::Pong { client_ms, host_ms }));
    let finish = (any::<u32>(), any::<u32>(), any::<u16>()).prop_map(
        |(elapsed_ms, distance_cm, avg_power_w)| {
            Message::Finish(crate::Finish {
                elapsed_ms,
                distance_cm,
                avg_power_w,
            })
        },
    );
    let results = prop::collection::vec(
        (
            1u8..=16,
            short_string(),
            prop::option::of(any::<u32>()),
            any::<u16>(),
        ),
        0..3,
    )
    .prop_map(|rows| {
        Message::Results(crate::Results {
            rows: rows
                .into_iter()
                .map(
                    |(rider_id, name, elapsed_ms, avg_power_w)| crate::ResultRow {
                        rider_id,
                        name,
                        elapsed_ms,
                        avg_power_w,
                    },
                )
                .collect(),
            ride_state: crate::RideState::Gathering,
        })
    });
    let bots = prop::collection::vec(
        (
            17u8..=24,
            short_string(),
            short_string(),
            short_string(),
            prop::option::of(-2.0f32..6.0f32),
        ),
        0..3,
    )
    .prop_map(|rows| {
        Message::BotRoster(crate::BotRoster {
            bots: rows
                .into_iter()
                .map(|(id, name, preset, kit, pace_wkg)| BotDesc {
                    id,
                    name,
                    preset,
                    kit,
                    pace_wkg,
                })
                .collect(),
        })
    });

    prop_oneof![
        hello,
        welcome,
        refuse,
        roster,
        rules,
        countdown,
        state,
        snapshot,
        ping,
        pong,
        finish,
        results,
        Just(Message::Bye),
        bots,
    ]
}

proptest! {
    #[test]
    fn proptest_arbitrary_messages_round_trip(msg in arb_message()) {
        let bytes = encode(&msg).unwrap();
        let back = decode(&bytes).unwrap();
        prop_assert_eq!(back, msg);
    }
}

#[test]
fn two_clients_see_each_others_submitted_distance() {
    let mut sim = Sim::new(Faults::reliable());
    let a = sim.join("Ada");
    let b = sim.join("Bea");
    sim.spin(0.5);
    let a_id = sim.clients[a].1.rider_id().expect("ada welcomed");
    let b_id = sim.clients[b].1.rider_id().expect("bea welcomed");
    sim.clients[a]
        .1
        .submit(motion(1, 0, 12.34, 0.0, 200.0, 2.0));
    sim.clients[b].1.submit(motion(1, 0, 40.0, 0.0, 180.0, 3.0));
    sim.spin(0.6);
    let ada_sees = remote_distance(&sim.clients[a].1, b_id).expect("ada sees bea");
    let bea_sees = remote_distance(&sim.clients[b].1, a_id).expect("bea sees ada");
    assert!((ada_sees - 40.0).abs() < 0.05, "ada sees {ada_sees}");
    assert!((bea_sees - 12.34).abs() < 0.05, "bea sees {bea_sees}");
}

#[test]
fn state_is_flushed_at_10_hz_not_once_per_submit() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Bea");
    sim.spin(0.5);
    let id = sim.clients[index].1.rider_id().unwrap();
    sim.clients[index]
        .1
        .submit(motion(1, 0, 10.0, 0.0, 100.0, 1.0));
    sim.clients[index]
        .1
        .submit(motion(1, 0, 20.0, 0.0, 100.0, 1.0));
    sim.clients[index]
        .1
        .submit(motion(1, 0, 30.0, 0.0, 100.0, 1.0));
    sim.spin(0.05);
    assert_eq!(sim.host.accepted_distance_cm(id), None);

    let mut seen = HashSet::new();
    for _ in 0..12 {
        sim.step(0.05);
        if let Some(cm) = sim.host.accepted_distance_cm(id) {
            seen.insert(cm);
        }
    }
    assert!(
        seen.contains(&3_000),
        "latest submit should arrive, saw {seen:?}"
    );
    assert!(!seen.contains(&1_000) && !seen.contains(&2_000), "{seen:?}");

    sim.clients[index]
        .1
        .submit(motion(2, 5_000, 40.0, 0.0, 100.0, 1.0));
    sim.clients[index]
        .1
        .submit(motion(2, 5_000, 50.0, 0.0, 100.0, 1.0));
    sim.spin(0.05);
    assert_eq!(sim.host.accepted_distance_cm(id), Some(3_000));
    sim.spin(0.4);
    assert_eq!(sim.host.accepted_distance_cm(id), Some(5_000));
}

#[test]
fn draft_is_not_computed_here() {
    // Remote speed is the speed that was submitted. This crate does not
    // depend on pp-bots and does not scale anyone for draft.
    let mut sim = Sim::new(Faults::reliable());
    let a = sim.join("Ada");
    let b = sim.join("Bea");
    sim.spin(0.5);
    let b_id = sim.clients[b].1.rider_id().unwrap();
    sim.clients[b].1.submit(motion(1, 0, 10.0, 8.5, 250.0, 2.0));
    sim.spin(0.6);
    let view = sim.clients[a]
        .1
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == b_id)
        .expect("ada sees bea");
    assert!((view.speed_mps - 8.5).abs() < 0.02, "{}", view.speed_mps);
}

#[test]
fn seq_wrap_and_stale_seq() {
    assert!(seq_is_newer(65535, 0));
    assert!(!seq_is_newer(0, 65535));
    assert!(!seq_is_newer(5, 5));

    let mut smoother = Smoother::new();
    smoother.set_rider(&RiderInfo {
        rider_id: 2,
        peer_id: 9,
        name: "Bea".to_owned(),
        preset: "nils".to_owned(),
        kit: "default".to_owned(),
        real_trainer: false,
    });
    assert!(smoother.apply(2, motion(65535, 0, 1.0, 0.0, 0.0, 0.0), 0));
    assert!(smoother.apply(2, motion(0, 0, 2.0, 0.0, 0.0, 0.0), 0));
    smoother.advance(0.25, 0);
    let distance = smoother.views()[0].distance_m;
    assert!((distance - 2.0).abs() < 0.05, "{distance}");
    assert!(!smoother.apply(2, motion(65535, 0, 9.0, 0.0, 0.0, 0.0), 0));
    smoother.advance(0.25, 0);
    let distance = smoother.views()[0].distance_m;
    assert!((distance - 2.0).abs() < 0.05, "{distance}");
}

#[test]
fn over_power_clamped_over_speed_dropped() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Bea");
    sim.spin(0.5);
    let id = sim.clients[index].1.rider_id().unwrap();
    sim.clients[index]
        .1
        .submit(motion(1, 1_000, 100.0, 0.0, 200.0, 3.5));
    sim.spin(0.4);
    assert_eq!(sim.host.accepted_distance_cm(id), Some(10_000));

    let mut over_power = motion(2, 1_100, 100.0, 0.0, 200.0, 3.5);
    over_power.power_w = 2_600;
    sim.clients[index].1.submit(over_power);
    sim.spin(0.4);
    let view = sim
        .host
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == id)
        .expect("kept");
    assert_eq!(view.power_w, crate::MAX_POWER_W);

    let mut over_speed = motion(3, 1_200, 100.0, 0.0, 200.0, 3.5);
    over_speed.speed_cm_s = MAX_SPEED_CM_S + 1;
    sim.clients[index].1.submit(over_speed);
    sim.spin(0.4);
    assert_eq!(sim.host.accepted_distance_cm(id), Some(10_000));

    let mut over_lane = motion(4, 1_300, 100.0, 0.0, 200.0, 3.5);
    over_lane.lane_q = 129;
    sim.clients[index].1.submit(over_lane);
    sim.spin(0.4);
    assert_eq!(sim.host.accepted_distance_cm(id), Some(10_000));

    let mut teleport = motion(5, 1_400, 100.0, 0.0, 200.0, 3.5);
    teleport.distance_cm = 10_000 + 50_000;
    assert!(!physics_ok(
        Some(&motion(1, 1_000, 100.0, 0.0, 200.0, 3.5)),
        &teleport
    ));
    sim.clients[index].1.submit(teleport);
    sim.spin(0.4);
    assert_eq!(
        sim.host.accepted_distance_cm(id),
        Some(10_000),
        "over-speed advance must leave the previous distance"
    );
}

#[test]
fn full_lobby_refuses_the_17th() {
    let mut sim = Sim::new(Faults::reliable());
    for i in 0..16 {
        sim.join(&format!("r{i}"));
    }
    sim.spin(2.0);
    assert_eq!(sim.host.roster().len(), 16, "host plus 15 guests");
    let mut welcomed = 0;
    let mut refused = 0;
    for (_, client) in &mut sim.clients {
        let events = client.events();
        if client.rider_id().is_some() {
            welcomed += 1;
        }
        if events
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::Full)))
        {
            refused += 1;
            assert!(client.rider_id().is_none());
        }
    }
    assert_eq!(welcomed, 15);
    assert_eq!(refused, 1);
    assert_eq!(RefuseReason::Full.to_string(), "The ride is full.");
}

#[test]
fn race_already_started_refuses() {
    let mut rules = Rules::ride();
    rules.mode = RideMode::Race;
    let mut sim = Sim::with_rules(Faults::reliable(), rules, course("{}"));
    sim.host.start();
    sim.spin_step(10.0, 0.25);
    assert_eq!(sim.host.ride_state(), crate::RideState::Riding);
    let index = sim.join("Late");
    sim.spin(1.0);
    let events = sim.clients[index].1.events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::RaceStarted))),
        "{events:?}"
    );
    assert_eq!(
        RefuseReason::RaceStarted.to_string(),
        "That race has already started."
    );
}

#[test]
fn version_mismatch_sentence_contains_both_numbers() {
    let sentence = RefuseReason::Version {
        local: PROTOCOL_VERSION,
        remote: 7,
    }
    .to_string();
    assert!(sentence.contains('1'), "{sentence}");
    assert!(sentence.contains('7'), "{sentence}");

    let net = MemoryNet::new(Faults::reliable());
    let mut host = HostRoom::new(Rules::ride(), course("{}"), identity("Host"), net.host_io());
    let (_id, io) = net.open_client();
    let mut client = ClientRoom::connect_with_version(io, hello("Ada"), 7);
    for _ in 0..40 {
        host.tick(0.05);
        client.tick(0.05);
    }
    let events = client.events();
    let Some(RoomEvent::Refused(reason)) = events
        .iter()
        .find(|event| matches!(event, RoomEvent::Refused(RefuseReason::Version { .. })))
    else {
        panic!("missing version refusal: {events:?}");
    };
    let text = reason.to_string();
    assert!(text.contains('1') && text.contains('7'), "{text}");
}

#[test]
fn reconnect_same_client_id_keeps_rider_id() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Bea");
    sim.spin(0.5);
    let rider_id = sim.clients[index].1.rider_id().unwrap();
    let client_id = sim.clients[index].0;
    sim.clients.remove(index);
    let io = sim.net.open_client_as(client_id);
    let mut again = ClientRoom::connect(io, hello("Bea"));
    for _ in 0..40 {
        sim.host.tick(0.05);
        again.tick(0.05);
    }
    assert_eq!(again.rider_id(), Some(rider_id));
}

#[test]
fn previous_rider_id_restores_free_id_and_does_not_steal() {
    let mut sim = Sim::new(Faults::reliable());
    let live = sim.join("Live");
    let gone = sim.join("Gone");
    sim.spin(0.5);
    let live_id = sim.clients[live].1.rider_id().unwrap();
    let gone_id = sim.clients[gone].1.rider_id().unwrap();
    sim.clients[gone].1.bye();
    sim.spin(0.5);
    assert!(
        sim.host
            .roster()
            .iter()
            .all(|rider| rider.rider_id != gone_id)
    );

    let mut claim = hello("Heir");
    claim.previous_rider_id = Some(gone_id);
    let claim_index = sim.join_hello(claim);
    sim.spin(0.6);
    assert_eq!(sim.clients[claim_index].1.rider_id(), Some(gone_id));

    let mut steal = hello("Thief");
    steal.previous_rider_id = Some(live_id);
    let steal_index = sim.join_hello(steal);
    sim.spin(0.6);
    let thief_id = sim.clients[steal_index].1.rider_id().expect("thief joined");
    assert_ne!(thief_id, live_id);
    assert_ne!(thief_id, gone_id);
    assert_eq!(sim.clients[live].1.rider_id(), Some(live_id));
    assert_eq!(sim.clients[claim_index].1.rider_id(), Some(gone_id));
}

#[test]
fn reliable_roster_arrives_under_50_percent_loss() {
    let mut sim = Sim::new(Faults {
        delay: Duration::ZERO,
        loss_per_mille: 500,
        reorder: false,
        seed: 1,
    });
    let index = sim.join("Bea");
    let mut arrived = false;
    for _ in 0..200 {
        sim.step(0.1);
        if sim.clients[index].1.roster().len() >= 2 {
            arrived = true;
            break;
        }
    }
    assert!(arrived, "roster did not arrive under 50% loss");
    assert!(
        sim.clients[index]
            .1
            .roster()
            .iter()
            .any(|rider| rider.name == "Bea")
    );
}

#[test]
fn reorder_does_not_rewind_distance() {
    let mut sim = Sim::new(Faults {
        delay: Duration::ZERO,
        loss_per_mille: 0,
        reorder: true,
        seed: 2,
    });
    let index = sim.join("Bea");
    sim.spin(1.0);
    let id = sim.clients[index]
        .1
        .rider_id()
        .expect("welcomed under reorder");
    sim.clients[index]
        .1
        .submit(motion(1, 0, 100.0, 0.0, 100.0, 1.0));
    sim.spin(0.12);
    sim.clients[index]
        .1
        .submit(motion(2, 10_000, 200.0, 0.0, 100.0, 1.0));
    let mut seen = Vec::new();
    for _ in 0..30 {
        sim.step(0.05);
        if let Some(cm) = sim.host.accepted_distance_cm(id) {
            seen.push(cm);
        }
    }
    assert!(
        seen.windows(2).all(|pair| pair[1] >= pair[0]),
        "distance rewound: {seen:?}"
    );
    assert_eq!(seen.last().copied(), Some(20_000), "{seen:?}");
}

#[test]
fn clock_offset_under_known_delay() {
    let net = MemoryNet::new(Faults {
        delay: Duration::from_millis(40),
        loss_per_mille: 0,
        reorder: false,
        seed: 3,
    });
    let mut host = HostRoom::new(Rules::ride(), course("{}"), identity("Host"), net.host_io());
    let (_id, io) = net.open_client();
    let mut client = ClientRoom::connect(io, hello("Ada"));
    let mut welcomed = false;
    for _ in 0..400 {
        host.tick(0.01);
        client.tick(0.01);
        if client.rider_id().is_some() {
            welcomed = true;
            break;
        }
    }
    assert!(welcomed, "hello did not complete under 40 ms delay");
    let mut synced = false;
    for _ in 0..800 {
        host.tick(0.01);
        client.tick(0.01);
        if client.best_rtt_ms().is_some() {
            synced = true;
            break;
        }
    }
    assert!(synced, "no pong");
    let error = client.host_clock_ms() as i64 - host.host_clock_ms() as i64;
    assert!(
        error.abs() <= 15,
        "offset error {error} ms, rtt {:?}, window {:?}",
        client.best_rtt_ms(),
        client.rtt_window_ms()
    );
}

#[test]
fn worse_later_ping_keeps_short_sample() {
    let net = MemoryNet::new(Faults {
        delay: Duration::from_millis(40),
        loss_per_mille: 0,
        reorder: false,
        seed: 4,
    });
    let mut host = HostRoom::new(Rules::ride(), course("{}"), identity("Host"), net.host_io());
    let (_id, io) = net.open_client();
    let mut client = ClientRoom::connect(io, hello("Ada"));
    for _ in 0..1_200 {
        host.tick(0.01);
        client.tick(0.01);
        if client.best_rtt_ms().is_some() {
            break;
        }
    }
    let short = client.best_rtt_ms().expect("short sample");
    net.set_faults(Faults {
        delay: Duration::from_millis(200),
        loss_per_mille: 0,
        reorder: false,
        seed: 4,
    });
    for _ in 0..500 {
        host.tick(0.01);
        client.tick(0.01);
    }
    let window = client.rtt_window_ms();
    assert!(
        window.iter().any(|rtt| *rtt > short.saturating_add(50)),
        "expected a worse sample in {window:?}"
    );
    assert_eq!(client.best_rtt_ms(), Some(short), "{window:?}");
}

#[test]
fn smoothing_blends_a_10m_disagreement() {
    let mut smoother = Smoother::new();
    smoother.set_rider(&RiderInfo {
        rider_id: 2,
        peer_id: 4,
        name: "Bea".to_owned(),
        preset: "nils".to_owned(),
        kit: "default".to_owned(),
        real_trainer: true,
    });
    smoother.apply(2, motion(1, 0, 0.0, 0.0, 0.0, 0.0), 0);
    smoother.apply(2, motion(2, 0, 10.0, 0.0, 0.0, 4.0), 0);
    let just = &smoother.views()[0];
    assert!(
        (just.distance_m - 0.0).abs() < 0.01,
        "snapped to {}",
        just.distance_m
    );
    assert!(
        (just.lane - 0.0).abs() < 0.01,
        "lane snapped to {}",
        just.lane
    );
    smoother.advance(0.25, 0);
    let done = &smoother.views()[0];
    assert!(
        (done.distance_m - 10.0).abs() < 0.05,
        "error {}",
        done.distance_m - 10.0
    );
    assert!((done.lane - 4.0).abs() < 0.05, "lane {}", done.lane);
}

#[test]
fn stale_at_1_5s_removed_at_10s_with_lost() {
    let mut sim = Sim::new(Faults::reliable());
    let watch = sim.join("Ada");
    let rider = sim.join("Bea");
    sim.spin(0.4);
    let bea = sim.clients[rider].1.rider_id().unwrap();
    sim.clients[rider]
        .1
        .submit(motion(1, 0, 20.0, 0.0, 100.0, 1.0));
    let mut appeared_at = None;
    for _ in 0..40 {
        sim.step(0.05);
        if remote_distance(&sim.clients[watch].1, bea).is_some() {
            appeared_at = Some(sim.clients[watch].1.host_clock_ms());
            break;
        }
    }
    let appeared_at = appeared_at.expect("bea never appeared");
    assert!(
        appeared_at < 1_000,
        "sample arrived already stale at {appeared_at}"
    );

    while sim.clients[watch].1.host_clock_ms() < 1_500 {
        sim.step(0.05);
    }
    let view = sim.clients[watch]
        .1
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == bea)
        .expect("still present at 1.5 s");
    assert!(
        view.stale,
        "not stale at {}",
        sim.clients[watch].1.host_clock_ms()
    );

    let mut lost = false;
    let mut at = 0;
    while sim.clients[watch].1.host_clock_ms() < 11_000 {
        sim.step(0.25);
        at = sim.clients[watch].1.host_clock_ms();
        let events = sim.clients[watch].1.events();
        if events
            .iter()
            .any(|event| matches!(event, RoomEvent::Lost { name } if name == "Bea"))
        {
            lost = true;
            break;
        }
    }
    assert!(lost, "no Lost by {at}");
    assert!(at >= 10_000, "removed early at {at}");
    assert!(
        remote_distance(&sim.clients[watch].1, bea).is_none(),
        "bea still in the remote list"
    );
}

#[test]
fn countdown_fires_riding_at_plus_10s() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Ada");
    sim.spin(0.4);
    let start_clock = sim.host.host_clock_ms();
    sim.host.start();
    sim.spin(0.3);
    let start_at = sim.clients[index].1.start_at_ms().expect("countdown");
    assert!((start_clock.wrapping_add(10_000) as i64 - start_at as i64).abs() <= 1);
    assert_eq!(sim.host.ride_state(), crate::RideState::Gathering);
    sim.spin_step(10.0, 0.25);
    assert_eq!(sim.host.ride_state(), crate::RideState::Riding);
    assert_eq!(sim.clients[index].1.ride_state(), crate::RideState::Riding);
    let _late = sim.host.host_clock_ms();
    sim.host.start();
    sim.spin(0.2);
    assert!(
        (sim.host.host_clock_ms() as i64 - (_late + 200) as i64).abs() <= 1,
        "host clock {}",
        sim.host.host_clock_ms()
    );
    assert_eq!(sim.host.ride_state(), crate::RideState::Riding);
}

#[test]
fn finish_produces_a_results_row() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Bea");
    sim.spin(0.5);
    let id = sim.clients[index].1.rider_id().unwrap();
    sim.clients[index].1.finish(65_000, 12_340, 214);
    sim.spin(0.5);
    let row = sim
        .host
        .results()
        .rows
        .iter()
        .find(|row| row.rider_id == id)
        .expect("row");
    assert_eq!(row.elapsed_ms, Some(65_000));
    assert_eq!(row.avg_power_w, 214);
    assert_eq!(row.name, "Bea");
    assert!(sim.clients[index].1.results().rows.iter().any(|row| {
        row.rider_id == id && row.elapsed_ms == Some(65_000) && row.avg_power_w == 214
    }));

    sim.host.finish(70_000, 1_000, 180);
    sim.spin(0.4);
    assert!(sim.host.results().rows.iter().any(|row| {
        row.rider_id == sim.host.rider_id()
            && row.elapsed_ms == Some(70_000)
            && row.avg_power_w == 180
    }));
    sim.host.note_dropout(id);
    sim.spin(0.4);
    let dropped = sim
        .host
        .results()
        .rows
        .iter()
        .find(|row| row.rider_id == id)
        .unwrap();
    assert_eq!(dropped.elapsed_ms, None);
}

#[test]
fn host_remove_refuses_that_peer() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Bea");
    sim.spin(0.5);
    let id = sim.clients[index].1.rider_id().unwrap();
    let client_id = sim.clients[index].0;
    sim.host.remove(id);
    sim.spin(0.5);
    let events = sim.clients[index].1.events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::Removed))),
        "{events:?}"
    );
    assert_eq!(RefuseReason::Removed.to_string(), "The host removed you.");
    assert!(sim.host.roster().iter().all(|rider| rider.rider_id != id));

    let io = sim.net.open_client_as(client_id);
    let mut again = ClientRoom::connect(io, hello("Bea"));
    for _ in 0..40 {
        sim.host.tick(0.05);
        again.tick(0.05);
    }
    let events = again.events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::Removed))),
        "{events:?}"
    );
}

#[test]
fn handover_keeps_both_rider_ids() {
    let mut sim = Sim::new(Faults::reliable());
    let ada = sim.join("Ada");
    let bea = sim.join("Bea");
    sim.spin(0.5);
    let ada_id = sim.clients[ada].1.rider_id().unwrap();
    let bea_id = sim.clients[bea].1.rider_id().unwrap();
    sim.clients[bea]
        .1
        .submit(motion(1, 0, 80.0, 0.0, 150.0, 2.0));
    sim.spin(0.5);
    assert_eq!(sim.host.accepted_distance_cm(bea_id), Some(8_000));
    sim.host.set_bots(vec![BotDesc {
        id: 17,
        name: "Pacer".to_owned(),
        preset: "sigrid".to_owned(),
        kit: "default".to_owned(),
        pace_wkg: Some(2.5),
    }]);
    sim.spin(0.3);

    let handover = sim.host.handover();
    drop(sim.host);
    let net = MemoryNet::new(Faults::reliable());
    let ada_room = sim.clients.remove(ada).1;
    let mut host = ada_room.become_host(handover, net.host_io());
    let events = host.events();
    assert_eq!(
        events
            .iter()
            .filter(|event| matches!(event, RoomEvent::BotsReset))
            .count(),
        1,
        "{events:?}"
    );
    assert!(host.events().is_empty());
    assert_eq!(host.rider_id(), ada_id);
    assert_eq!(host.bots().len(), 1);
    assert_eq!(host.accepted_distance_cm(bea_id), Some(8_000));

    let mut hello_b = hello("Bea");
    hello_b.previous_rider_id = Some(bea_id);
    let (_id, io) = net.open_client();
    let mut bea_room = ClientRoom::connect(io, hello_b);
    for _ in 0..40 {
        host.tick(0.05);
        bea_room.tick(0.05);
    }
    assert_eq!(bea_room.rider_id(), Some(bea_id));
    assert_eq!(host.rider_id(), ada_id);
    assert_eq!(host.accepted_distance_cm(bea_id), Some(8_000));
    let seen = host
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == bea_id)
        .map(|view| view.distance_m);
    assert!(
        seen.is_some_and(|distance| (distance - 80.0).abs() < 0.05),
        "{seen:?}"
    );
}

#[test]
fn bot_roster_names_the_remote_and_clearing_removes_it() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Ada");
    sim.spin(0.5);
    sim.host.set_bots(vec![BotDesc {
        id: 17,
        name: "Pia".to_owned(),
        preset: "sigrid".to_owned(),
        kit: "kit-glacier".to_owned(),
        pace_wkg: Some(2.5),
    }]);
    sim.host.submit_bot(17, motion(1, 0, 12.0, 4.0, 180.0, 2.0));
    let mut named = false;
    for _ in 0..40 {
        sim.step(0.05);
        let Some(view) = sim.clients[index]
            .1
            .remotes()
            .into_iter()
            .find(|view| view.rider_id == 17)
        else {
            continue;
        };
        if view.name == "Pia" && view.preset == "sigrid" && view.kit == "kit-glacier" {
            assert!(!view.real_trainer);
            assert!(
                sim.clients[index]
                    .1
                    .roster()
                    .iter()
                    .all(|rider| rider.rider_id != 17)
            );
            named = true;
            break;
        }
    }
    assert!(named, "bot 17 never appeared with Pia's name");

    sim.host.set_bots(Vec::new());
    let mut gone = false;
    for _ in 0..40 {
        sim.step(0.05);
        if sim.clients[index]
            .1
            .remotes()
            .iter()
            .all(|view| view.rider_id != 17)
        {
            gone = true;
            break;
        }
    }
    assert!(
        gone,
        "bot 17 stayed in remotes after the bot list was cleared"
    );
}

#[test]
fn welcome_carries_an_8kib_route() {
    let route = "x".repeat(8 * 1024);
    let mut sim = Sim::with_rules(Faults::reliable(), Rules::ride(), course(&route));
    let index = sim.join("Ada");
    sim.spin(1.0);
    let got = sim.clients[index]
        .1
        .course()
        .expect("welcome")
        .route_json
        .clone();
    assert_eq!(got.len(), 8 * 1024);
    assert_eq!(got, route);
}

#[test]
fn bye_removes_without_the_10s_wait() {
    let mut sim = Sim::new(Faults::reliable());
    let ada = sim.join("Ada");
    let bea = sim.join("Bea");
    sim.spin(0.5);
    let bea_id = sim.clients[bea].1.rider_id().unwrap();
    sim.clients[bea]
        .1
        .submit(motion(1, 0, 15.0, 0.0, 100.0, 1.0));
    sim.spin(0.4);
    assert!(remote_distance(&sim.clients[ada].1, bea_id).is_some());
    let _ = sim.clients[ada].1.events();
    sim.clients[bea].1.bye();
    // Well under the 10 s silence timeout.
    sim.spin(0.5);
    assert!(
        sim.host
            .roster()
            .iter()
            .all(|rider| rider.rider_id != bea_id)
    );
    assert!(
        sim.clients[ada]
            .1
            .roster()
            .iter()
            .all(|rider| rider.rider_id != bea_id)
    );
    assert!(remote_distance(&sim.clients[ada].1, bea_id).is_none());
    let events = sim.clients[ada].1.events();
    assert!(events.iter().any(|event| {
        matches!(event, RoomEvent::PeerLeft { rider_id, name } if *rider_id == bea_id && name == "Bea")
    }));
    assert!(
        !events
            .iter()
            .any(|event| matches!(event, RoomEvent::Lost { .. }))
    );
}

#[test]
fn host_gone_then_riding_solo_after_10s() {
    let mut sim = Sim::new(Faults::reliable());
    let index = sim.join("Ada");
    sim.spin(0.5);
    assert!(sim.clients[index].1.rider_id().is_some());
    sim.host.close();
    let mut events = Vec::new();
    for _ in 0..20 {
        sim.clients[index].1.tick(0.05);
        events.extend(sim.clients[index].1.events());
        if events
            .iter()
            .any(|event| matches!(event, RoomEvent::HostGone))
        {
            break;
        }
    }
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::HostGone)),
        "{events:?}"
    );
    assert!(
        !events
            .iter()
            .any(|event| matches!(event, RoomEvent::RidingSolo))
    );
    for _ in 0..40 {
        sim.clients[index].1.tick(0.25);
        events.extend(sim.clients[index].1.events());
    }
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::RidingSolo)),
        "{events:?}"
    );
}

#[test]
fn clock_fraction_carry_60_and_90_hz() {
    let mut sim = Sim::new(Faults::reliable());
    for _ in 0..600 {
        sim.host.tick(1.0 / 60.0);
    }
    let host_ms = sim.host.host_clock_ms();
    assert!(
        (9_999..=10_001).contains(&host_ms),
        "60 Hz host at {host_ms}"
    );
    let mut sim90 = Sim::new(Faults::reliable());
    for _ in 0..900 {
        sim90.host.tick(1.0 / 90.0);
    }
    let h = sim90.host.host_clock_ms();
    assert!((9_999..=10_001).contains(&h), "90 Hz host at {h}");
}

#[test]
fn welcome_seeds_clock_and_first_state_quickly() {
    let mut sim = Sim::new(Faults::reliable());
    let guest = sim.join("Ada");
    for _ in 0..20 {
        sim.step(0.05);
        if sim.clients[guest].1.rider_id().is_some() {
            break;
        }
    }
    let host_clock = sim.host.host_clock_ms();
    let guest_clock = sim.clients[guest].1.host_clock_ms();
    assert!(
        (guest_clock as i64 - host_clock as i64).abs() <= 50,
        "guest {guest_clock} host {host_clock}"
    );
    let id = sim.clients[guest].1.rider_id().unwrap();
    sim.clients[guest]
        .1
        .submit(motion(1, guest_clock, 5.0, 0.0, 150.0, 1.0));
    sim.spin_step(0.3, 0.05);
    assert!(
        sim.host.remotes().iter().any(|view| view.rider_id == id),
        "host did not accept first state within 300 ms"
    );
}

#[test]
fn countdown_on_late_welcome() {
    let mut sim = Sim::new(Faults::reliable());
    let early = sim.join("Early");
    sim.spin(0.4);
    sim.host.start();
    sim.spin_step(4.0, 0.1);
    let start_at = sim.host.start_at_ms().unwrap();
    let late = sim.join("Late");
    sim.spin(0.5);
    let events = sim.clients[late].1.events();
    assert!(events.iter().any(
        |event| matches!(event, RoomEvent::Countdown { start_at_ms } if *start_at_ms == start_at)
    ));
    sim.spin_step(6.5, 0.1);
    assert_eq!(sim.host.ride_state(), crate::RideState::Riding);
    assert_eq!(sim.clients[late].1.ride_state(), crate::RideState::Riding);
    assert_eq!(sim.clients[early].1.ride_state(), crate::RideState::Riding);
}

#[test]
fn host_wrong_version_refused_on_client_read() {
    let net = MemoryNet::new(Faults::reliable());
    let mut host = HostRoom::new(Rules::ride(), course("{}"), identity("Host"), net.host_io());
    host.set_wire_version_for_test(9);
    let (_id, io) = net.open_client();
    let mut client = ClientRoom::connect(io, hello("Ada"));
    for _ in 0..40 {
        host.tick(0.05);
        client.tick(0.05);
    }
    let events = client.events();
    assert!(events.iter().any(|event| matches!(
        event,
        RoomEvent::Refused(RefuseReason::Version {
            local: 1,
            remote: 9
        })
    )));
}

#[test]
fn race_reconnect_keeps_id_new_rider_refused() {
    let mut rules = Rules::ride();
    rules.mode = RideMode::Race;
    let mut sim = Sim::with_rules(Faults::reliable(), rules, course("{}"));
    let rider = sim.join("Racer");
    sim.spin(0.4);
    let rider_id = sim.clients[rider].1.rider_id().unwrap();
    let peer = sim.clients[rider].0;
    sim.host.start();
    sim.spin_step(10.5, 0.1);
    sim.clients.remove(rider);
    let io = sim.net.open_client_as(peer);
    let mut again = ClientRoom::connect(io, hello("Racer"));
    for _ in 0..60 {
        sim.host.tick(0.05);
        again.tick(0.05);
    }
    assert_eq!(again.rider_id(), Some(rider_id));
    let fresh = sim.join("New");
    sim.spin(1.0);
    assert!(
        sim.clients[fresh]
            .1
            .events()
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::RaceStarted)))
    );
}

#[test]
fn trainers_only_refuses_keyboard() {
    let mut rules = Rules::ride();
    rules.trainers_only = true;
    let mut sim = Sim::with_rules(Faults::reliable(), rules, course("{}"));
    let index = sim.join("Keys");
    sim.spin(1.0);
    assert!(
        sim.clients[index]
            .1
            .events()
            .iter()
            .any(|event| matches!(event, RoomEvent::Refused(RefuseReason::TrainersOnly)))
    );
}

#[test]
fn welcome_roster_does_not_flood_peer_joined() {
    let mut sim = Sim::new(Faults::reliable());
    sim.join("HostFriend");
    // The friend is on the roster before the guest says hello. Two hellos in
    // one host tick are handled in no fixed order.
    sim.spin(0.5);
    let guest = sim.join("Guest");
    sim.spin(0.5);
    let join_count = sim.clients[guest]
        .1
        .events()
        .iter()
        .filter(|event| matches!(event, RoomEvent::PeerJoined { .. }))
        .count();
    assert_eq!(
        join_count, 0,
        "welcome roster should not toast existing riders"
    );
    let _ = sim.clients[guest].1.events();
    let _ = sim.host.events();
    let third = sim.join("Third");
    sim.spin(1.0);
    let third_id = sim.clients[third].1.rider_id().expect("third joined");
    assert!(
        sim.host.events().iter().any(|event| matches!(
            event,
            RoomEvent::PeerJoined { rider_id, .. } if *rider_id == third_id
        )),
        "host should see third join"
    );
    assert!(
        sim.clients[guest]
            .1
            .roster()
            .iter()
            .any(|rider| rider.rider_id == third_id),
        "guest roster missing third"
    );
    assert!(
        sim.clients[guest].1.events().iter().any(|event| matches!(
            event,
            RoomEvent::PeerJoined { rider_id, .. } if *rider_id == third_id
        )),
        "late join should toast"
    );
}

#[test]
fn silent_disconnect_drops_from_roster_after_10s() {
    let mut sim = Sim::new(Faults::reliable());
    let ada = sim.join("Ada");
    let bea = sim.join("Bea");
    sim.spin(0.4);
    let bea_id = sim.clients[bea].1.rider_id().unwrap();
    sim.clients[bea]
        .1
        .submit(motion(1, 0, 15.0, 0.0, 100.0, 1.0));
    sim.spin(0.6);
    let _ = sim.clients[ada].1.events();
    for _ in 0..45 {
        sim.host.tick(0.25);
        sim.clients[ada].1.tick(0.25);
    }
    assert!(sim.host.roster().iter().all(|r| r.rider_id != bea_id));
    let events = sim.clients[ada].1.events();
    assert!(
        events
            .iter()
            .any(|event| matches!(event, RoomEvent::Lost { name } if name == "Bea"))
    );
}

#[test]
fn second_finish_ignored_and_race_finishes() {
    let mut rules = Rules::ride();
    rules.mode = RideMode::Race;
    let mut sim = Sim::with_rules(Faults::reliable(), rules, course("{}"));
    let a = sim.join("A");
    let b = sim.join("B");
    sim.spin(0.4);
    sim.host.start();
    sim.spin_step(10.2, 0.1);
    let a_id = sim.clients[a].1.rider_id().unwrap();
    let b_id = sim.clients[b].1.rider_id().unwrap();
    sim.clients[a].1.finish(60_000, 1, 200);
    sim.clients[b].1.finish(61_000, 1, 190);
    sim.host.finish(62_000, 1, 180);
    sim.spin(0.5);
    sim.clients[a].1.finish(1, 1, 1);
    sim.spin(0.5);
    let rows = &sim.host.results().rows;
    assert_eq!(rows[0].rider_id, a_id);
    assert_eq!(rows[1].rider_id, b_id);
    assert_eq!(sim.host.ride_state(), crate::RideState::Finished);
    assert_eq!(sim.clients[a].1.ride_state(), crate::RideState::Finished);
}

#[test]
fn set_identity_updates_remote_kit() {
    let mut sim = Sim::new(Faults::reliable());
    let a = sim.join("A");
    let b = sim.join("B");
    sim.spin(0.5);
    sim.clients[b].1.set_identity(LocalIdentity {
        name: "B".to_owned(),
        preset: "nils".to_owned(),
        kit: "kit-glacier".to_owned(),
        real_trainer: false,
    });
    sim.spin(1.0);
    let b_id = sim.clients[b].1.rider_id().unwrap();
    let kit = sim.clients[a]
        .1
        .roster()
        .iter()
        .find(|rider| rider.rider_id == b_id)
        .map(|rider| rider.kit.as_str());
    assert_eq!(kit, Some("kit-glacier"));
}

#[test]
fn client_handover_without_host_cooperation() {
    let mut sim = Sim::new(Faults::reliable());
    let a = sim.join("A");
    let b = sim.join("B");
    sim.spin(0.5);
    let a_id = sim.clients[a].1.rider_id().unwrap();
    let b_id = sim.clients[b].1.rider_id().unwrap();
    drop(sim.host);
    let handover = sim.clients[a].1.handover().expect("handover");
    let net = MemoryNet::new(Faults::reliable());
    let mut host = sim.clients.remove(a).1.become_host(handover, net.host_io());
    let mut hello_b = hello("B");
    hello_b.previous_rider_id = Some(b_id);
    let (_id, io) = net.open_client();
    let mut client_b = ClientRoom::connect(io, hello_b);
    for _ in 0..40 {
        host.tick(0.05);
        client_b.tick(0.05);
    }
    assert_eq!(host.rider_id(), a_id);
    assert_eq!(client_b.rider_id(), Some(b_id));
    assert_eq!(host.rules().mode, RideMode::Ride);
}

#[test]
fn client_handover_mid_race_riding() {
    let mut rules = Rules::ride();
    rules.mode = RideMode::Race;
    let mut sim = Sim::with_rules(Faults::reliable(), rules, course("{}"));
    let a = sim.join("A");
    let b = sim.join("B");
    sim.spin(0.4);
    sim.host.start();
    sim.spin_step(10.5, 0.1);
    assert_eq!(sim.host.ride_state(), crate::RideState::Riding);
    let b_id = sim.clients[b].1.rider_id().unwrap();
    drop(sim.host);
    let handover = sim.clients[a].1.handover().expect("handover");
    let net = MemoryNet::new(Faults::reliable());
    let mut host = sim.clients.remove(a).1.become_host(handover, net.host_io());
    assert_eq!(host.ride_state(), crate::RideState::Riding);
    let mut hello_b = hello("B");
    hello_b.previous_rider_id = Some(b_id);
    let (_id, io) = net.open_client();
    let mut client_b = ClientRoom::connect(io, hello_b);
    for _ in 0..40 {
        host.tick(0.05);
        client_b.tick(0.05);
    }
    assert_eq!(client_b.rider_id(), Some(b_id));
}

#[test]
fn set_course_while_gathering() {
    let mut sim = Sim::new(Faults::reliable());
    let guest = sim.join("Ada");
    sim.spin(0.4);
    let next = course("{\"v\":2}");
    assert!(sim.host.set_course(next.clone()));
    sim.spin(0.4);
    assert!(sim.clients[guest].1.events().iter().any(
        |event| matches!(event, RoomEvent::Course(course) if course.route_json == "{\"v\":2}")
    ));
    let later = sim.join("Late");
    sim.spin(0.5);
    assert_eq!(
        sim.clients[later].1.course().unwrap().route_json,
        "{\"v\":2}"
    );
}

#[test]
fn late_group_joiner_sees_riding_welcome() {
    let mut sim = Sim::new(Faults::reliable());
    sim.join("Early");
    sim.spin(0.4);
    sim.host.start();
    sim.spin_step(10.5, 0.1);
    let late = sim.join("Late");
    sim.spin(0.5);
    assert_eq!(sim.clients[late].1.ride_state(), crate::RideState::Riding);
}

#[test]
fn snapshot_24_entries_fits_1200_bytes() {
    let entries: Vec<SnapshotEntry> = (1..=24u8)
        .map(|rider_id| SnapshotEntry {
            rider_id,
            state: motion(1, 0, 1.0, 1.0, 100.0, 1.0),
        })
        .collect();
    let bytes = encode(&Message::Snapshot(Snapshot {
        host_clock_ms: 1,
        entries,
    }))
    .unwrap();
    assert!(bytes.len() <= 1200, "snapshot {} bytes", bytes.len());
}

proptest! {
    #[test]
    fn proptest_decode_never_panics(bytes in prop::collection::vec(any::<u8>(), 0..256)) {
        let _ = decode(&bytes);
    }
}

#[test]
fn string_limits_sanitise_on_wire() {
    let nasty = " \t\nAda\x01\x02";
    let hello = Hello {
        build: "test".to_owned(),
        name: nasty.to_owned(),
        preset: nasty.to_owned(),
        kit: nasty.to_owned(),
        real_trainer: false,
        previous_rider_id: None,
    };
    let mut sim = Sim::new(Faults::reliable());
    sim.join_hello(hello);
    sim.spin(0.5);
    let name = sim
        .host
        .roster()
        .iter()
        .find(|rider| rider.rider_id == 2)
        .map(|rider| rider.name.clone())
        .expect("guest");
    assert_eq!(name, "Ada");
}

#[test]
fn go_solo_emits_riding_solo_immediately() {
    let net = MemoryNet::new(Faults::reliable());
    let (_id, io) = net.open_client();
    let mut client = ClientRoom::connect(io, hello("Ada"));
    client.go_solo();
    assert_eq!(client.events(), vec![RoomEvent::RidingSolo]);
    assert!(client.events().is_empty());
}

#[test]
fn negative_and_nan_dt_do_not_move_the_clock() {
    let mut sim = Sim::new(Faults::reliable());
    sim.spin(0.2);
    let host_clock = sim.host.host_clock_ms();
    let index = sim.join("Ada");
    for dt in [f64::NAN, f64::NEG_INFINITY, f64::INFINITY, -1.0, -0.0] {
        sim.host.tick(dt);
        sim.clients[index].1.tick(dt);
    }
    assert_eq!(sim.host.host_clock_ms(), host_clock);
}
