use super::*;
use crate::DEFAULT_WHEEL_CIRCUMFERENCE_M;
struct FakePeripheral {
    result_code: u8,
    auto_respond: bool,
    respond_limit: Option<usize>,
    responses_sent: usize,
    script: std::collections::VecDeque<u8>,
    events: std::collections::VecDeque<InEvent>,
    subs: Vec<Uuid>,
    writes: Vec<Vec<u8>>,
    fec: Vec<Vec<u8>>,
    wahoo: Vec<Vec<u8>>,
    zwift: Vec<Vec<u8>>,
    wahoo_script: std::collections::VecDeque<u8>,
}

impl FakePeripheral {
    fn new(result_code: u8) -> Self {
        Self {
            result_code,
            auto_respond: true,
            respond_limit: None,
            responses_sent: 0,
            script: std::collections::VecDeque::new(),
            events: std::collections::VecDeque::new(),
            subs: Vec::new(),
            writes: Vec::new(),
            fec: Vec::new(),
            wahoo: Vec::new(),
            zwift: Vec::new(),
            wahoo_script: std::collections::VecDeque::new(),
        }
    }

    fn apply(&mut self, action: &OutAction) {
        match action {
            OutAction::Subscribe(uuid) => self.subs.push(*uuid),
            OutAction::WriteFec(bytes) => self.fec.push(bytes.clone()),
            OutAction::WriteZwift(bytes) => self.zwift.push(bytes.clone()),
            OutAction::WriteWahoo(bytes) => {
                let opcode = bytes.first().copied();
                self.wahoo.push(bytes.clone());
                let allowed = self
                    .respond_limit
                    .is_none_or(|limit| self.responses_sent < limit);
                if self.auto_respond
                    && allowed
                    && let Some(opcode) = opcode
                    && self.subs.contains(&WAHOO_TRAINER_CONTROL_UUID)
                {
                    let code = self.wahoo_script.pop_front().unwrap_or(self.result_code);
                    self.responses_sent += 1;
                    self.events.push_back(InEvent::Value {
                        uuid: WAHOO_TRAINER_CONTROL_UUID,
                        bytes: vec![code, opcode],
                    });
                }
            }
            OutAction::WriteControl(bytes) => {
                let opcode = bytes.first().copied();
                self.writes.push(bytes.clone());
                let allowed = self
                    .respond_limit
                    .is_none_or(|limit| self.responses_sent < limit);
                if self.auto_respond
                    && allowed
                    && let Some(opcode) = opcode
                    && self.subs.contains(&FITNESS_MACHINE_CONTROL_POINT_UUID)
                {
                    let code = self.script.pop_front().unwrap_or(self.result_code);
                    self.responses_sent += 1;
                    self.events.push_back(InEvent::Value {
                        uuid: FITNESS_MACHINE_CONTROL_POINT_UUID,
                        bytes: vec![0x80, opcode, code],
                    });
                }
            }
            OutAction::Disconnect => self.events.push_back(InEvent::LinkLost),
            OutAction::Reconnect => {}
        }
    }

    fn pop(&mut self) -> Option<InEvent> {
        self.events.pop_front()
    }
}

struct Harness {
    engine: Engine,
    fake: FakePeripheral,
    now: u64,
    trace: Vec<OutAction>,
}

impl Harness {
    fn control() -> Self {
        Self::with_result(SessionMode::Control, 0x01)
    }

    fn with_result(mode: SessionMode, result_code: u8) -> Self {
        Self {
            engine: Engine::new(TrainerConfig {
                mode,
                ..TrainerConfig::default()
            }),
            fake: FakePeripheral::new(result_code),
            now: 0,
            trace: Vec::new(),
        }
    }

    fn apply_all(&mut self, actions: Vec<OutAction>) {
        for action in actions {
            self.trace.push(action.clone());
            self.fake.apply(&action);
        }
    }

    fn pump(&mut self) {
        for _ in 0..16 {
            let mut progress = false;
            while let Some(event) = self.fake.pop() {
                progress = true;
                let actions = self.engine.handle(self.now, event);
                self.apply_all(actions);
            }
            let actions = self.engine.poll(self.now);
            if !actions.is_empty() {
                progress = true;
                self.apply_all(actions);
            }
            if !progress {
                break;
            }
        }
    }

    fn connect(&mut self, profile: DeviceProfile) {
        self.engine.start_connect(self.now, "Tacx Neo 2T");
        let actions = self.engine.handle(self.now, InEvent::Ready(profile));
        self.apply_all(actions);
        self.pump();
    }

    fn command(&mut self, command: TrainerCommand) {
        let actions = self.engine.handle(self.now, InEvent::Command(command));
        self.apply_all(actions);
        self.pump();
    }

    fn set_masses(&mut self, rider_mass_kg: Option<f32>, bike_mass_kg: Option<f32>) {
        let actions = self.engine.handle(
            self.now,
            InEvent::SetMasses {
                rider_mass_kg,
                bike_mass_kg,
            },
        );
        self.apply_all(actions);
        self.pump();
    }

    fn notify(&mut self, uuid: Uuid, bytes: Vec<u8>) {
        let actions = self.engine.handle(self.now, InEvent::Value { uuid, bytes });
        self.apply_all(actions);
        self.pump();
    }
}

fn full_profile() -> DeviceProfile {
    DeviceProfile {
        indoor_bike: true,
        cycling_power: true,
        heart_rate: true,
        control_point: true,
        fec_notify: false,
        fec_write: false,
        ..DeviceProfile::default()
    }
}

#[test]
fn handshake_subscribes_then_requests_control_then_starts() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    assert_eq!(
        harness.fake.subs,
        vec![
            INDOOR_BIKE_DATA_UUID,
            HEART_RATE_MEASUREMENT_UUID,
            FITNESS_MACHINE_CONTROL_POINT_UUID,
        ]
    );
    assert_eq!(
        harness.fake.writes,
        vec![vec![OPCODE_REQUEST_CONTROL], vec![OPCODE_START_OR_RESUME]]
    );
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
}

#[test]
fn falls_back_to_cycling_power_when_indoor_bike_is_absent() {
    let profile = DeviceProfile {
        indoor_bike: false,
        cycling_power: true,
        heart_rate: false,
        control_point: true,
        fec_notify: false,
        fec_write: false,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    assert_eq!(
        harness.fake.subs,
        vec![
            CYCLING_POWER_MEASUREMENT_UUID,
            FITNESS_MACHINE_CONTROL_POINT_UUID
        ]
    );
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
}

#[test]
fn read_only_does_not_write_the_control_point() {
    let mut harness = Harness::with_result(SessionMode::ReadOnly, 0x01);
    harness.connect(full_profile());
    assert_eq!(
        harness.fake.subs,
        vec![INDOOR_BIKE_DATA_UUID, HEART_RATE_MEASUREMENT_UUID]
    );
    assert!(harness.fake.writes.is_empty());
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    assert!(harness.fake.writes.is_empty());
}

#[test]
fn control_not_permitted_does_not_send_simulation() {
    let mut harness = Harness::with_result(SessionMode::Control, 0x05);
    harness.connect(full_profile());
    assert_eq!(harness.fake.writes, vec![vec![OPCODE_REQUEST_CONTROL]]);
    match harness.engine.state() {
        ConnectionState::Failed(reason) => {
            assert!(reason.contains("control not permitted"), "{reason}");
        }
        other => panic!("expected failure, got {other:?}"),
    }
    harness.command(TrainerCommand::SetGrade { grade_pct: 8.0 });
    assert_eq!(harness.fake.writes.len(), 1);
    assert!(
        !harness
            .trace
            .iter()
            .any(|action| matches!(action, OutAction::Disconnect | OutAction::Reconnect))
    );
}

#[test]
fn grade_is_coalesced_and_rate_limited() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    harness.now = 100;
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.05 });
    harness.command(TrainerCommand::SetGrade { grade_pct: 6.0 });
    harness.now = 200;
    harness.command(TrainerCommand::SetGrade { grade_pct: 7.5 });
    let grades_before = grade_payloads(&harness.fake.writes);
    assert_eq!(grades_before, vec![grade_bytes(1.0)]);

    harness.now = 500;
    harness.pump();
    let grades = grade_payloads(&harness.fake.writes);
    assert_eq!(grades, vec![grade_bytes(1.0), grade_bytes(7.5)]);
}

#[test]
fn negative_grade_uses_the_codec_bytes() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    harness.command(TrainerCommand::SetGrade { grade_pct: -10.0 });
    assert_eq!(
        grade_payloads(&harness.fake.writes),
        vec![vec![0x11, 0x00, 0x00, 0x18, 0xFC, 0x28, 0x33]]
    );
}

#[test]
fn control_timeout_fails_and_later_reconnects() {
    let profile = full_profile();
    let mut harness = Harness::with_result(SessionMode::Control, 0x01);
    harness.fake.auto_respond = false;
    harness.connect(profile);
    assert_eq!(harness.fake.writes, vec![vec![OPCODE_REQUEST_CONTROL]]);
    harness.now = 2_000;
    harness.pump();
    match harness.engine.state() {
        ConnectionState::Failed(reason) => assert!(reason.contains("timed out"), "{reason}"),
        other => panic!("expected timeout, got {other:?}"),
    }
    assert!(
        !harness
            .trace
            .iter()
            .any(|action| matches!(action, OutAction::Reconnect))
    );
    harness.now = 2_000 + 1_000;
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Connecting);
    assert!(
        harness
            .trace
            .iter()
            .any(|action| matches!(action, OutAction::Reconnect))
    );
}

#[test]
fn link_loss_waits_out_the_backoff_then_reconnects() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    let actions = harness.engine.handle(harness.now, InEvent::LinkLost);
    harness.apply_all(actions);
    assert_eq!(harness.engine.state(), ConnectionState::Disconnected);
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Disconnected);

    harness.now = 999;
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Disconnected);

    harness.now = 1_000;
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Connecting);
    assert!(
        harness
            .trace
            .iter()
            .any(|action| matches!(action, OutAction::Reconnect))
    );
}

#[test]
fn sample_goes_stale_and_cadence_needs_two_crank_readings() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    // Flags 0x0044: speed, cadence, power. 30.00 km/h, 90.0 rpm, 200 W. Heart rate absent.
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x44, 0x00, 0xB8, 0x0B, 0xB4, 0x00, 0xC8, 0x00],
    );
    let sample = harness.engine.sample(harness.now).unwrap();
    assert_eq!(sample.power_w, Some(200));
    assert_eq!(sample.cadence_rpm, Some(90.0));
    assert!((sample.speed_kph.unwrap() - 30.0).abs() < 0.001);

    harness.notify(HEART_RATE_MEASUREMENT_UUID, vec![0x00, 142]);
    assert_eq!(
        harness.engine.sample(harness.now).unwrap().heart_rate_bpm,
        Some(142)
    );

    harness.now = 3_000;
    assert!(harness.engine.sample(harness.now).is_some());
    harness.now = 3_001;
    assert!(harness.engine.sample(harness.now).is_none());

    let power_profile = DeviceProfile {
        indoor_bike: false,
        cycling_power: true,
        heart_rate: false,
        control_point: true,
        fec_notify: false,
        fec_write: false,
        ..DeviceProfile::default()
    };
    let mut power = Harness::control();
    power.connect(power_profile);
    let first = crank_packet(100, 0);
    let second = crank_packet(110, 1024);
    power.notify(CYCLING_POWER_MEASUREMENT_UUID, first);
    assert_eq!(power.engine.sample(0).unwrap().cadence_rpm, None);
    assert_eq!(power.engine.sample(0).unwrap().power_w, Some(250));
    power.notify(CYCLING_POWER_MEASUREMENT_UUID, second);
    let rpm = power.engine.sample(0).unwrap().cadence_rpm.unwrap();
    assert!((rpm - 600.0).abs() < 0.01, "{rpm}");
}

#[test]
fn split_indoor_bike_notifications_merge_until_each_field_expires() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    // Speed and cadence, no power. Flags 0x0004.
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x04, 0x00, 0xB8, 0x0B, 0xB4, 0x00],
    );
    let early = harness.engine.sample(0).unwrap();
    assert_eq!(early.power_w, None);
    assert_eq!(early.cadence_rpm, Some(90.0));
    assert!((early.speed_kph.unwrap() - 30.0).abs() < 0.001);

    harness.now = 2_000;
    // More Data set, power only. Flags 0x0041, 200 W.
    harness.notify(INDOOR_BIKE_DATA_UUID, vec![0x41, 0x00, 0xC8, 0x00]);
    let merged = harness.engine.sample(harness.now).unwrap();
    assert_eq!(merged.power_w, Some(200));
    assert_eq!(merged.cadence_rpm, Some(90.0));
    assert!((merged.speed_kph.unwrap() - 30.0).abs() < 0.001);

    harness.now = 3_000;
    let still = harness.engine.sample(harness.now).unwrap();
    assert_eq!(still.cadence_rpm, Some(90.0));
    assert_eq!(still.power_w, Some(200));

    harness.now = 3_001;
    let aged = harness.engine.sample(harness.now).unwrap();
    assert_eq!(aged.speed_kph, None);
    assert_eq!(aged.cadence_rpm, None);
    assert_eq!(aged.power_w, Some(200));

    harness.now = 5_001;
    assert!(harness.engine.sample(harness.now).is_none());
}

#[test]
fn cycling_power_keeps_cadence_when_a_later_packet_has_only_power() {
    let profile = DeviceProfile {
        indoor_bike: false,
        cycling_power: true,
        heart_rate: false,
        control_point: true,
        fec_notify: false,
        fec_write: false,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(100, 0));
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(110, 1024));
    let with_cadence = harness.engine.sample(0).unwrap();
    assert_eq!(with_cadence.power_w, Some(250));
    assert!((with_cadence.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    harness.now = 1_000;
    // Power only, flags clear. Cadence from the previous crank pair must stay.
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, vec![0x00, 0x00, 0x64, 0x00]);
    let merged = harness.engine.sample(harness.now).unwrap();
    assert_eq!(merged.power_w, Some(100));
    assert!((merged.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    harness.now = 3_001;
    let aged = harness.engine.sample(harness.now).unwrap();
    assert_eq!(aged.cadence_rpm, None);
    assert_eq!(aged.power_w, Some(100));
}

#[test]
fn start_rejected_still_reaches_connected_and_accepts_grade() {
    let mut harness = Harness::control();
    harness.fake.script = std::collections::VecDeque::from([0x01, 0x04]);
    harness.connect(full_profile());
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    let warning = harness.engine.warning().unwrap();
    assert!(warning.contains("operation failed"), "{warning}");
    harness.command(TrainerCommand::SetGrade { grade_pct: 3.0 });
    assert_eq!(grade_payloads(&harness.fake.writes), vec![grade_bytes(3.0)]);
    assert!(!disconnected(&harness.trace));
}

#[test]
fn start_timeout_still_reaches_connected() {
    let mut harness = Harness::control();
    harness.fake.respond_limit = Some(1);
    harness.connect(full_profile());
    harness.now = 2_000;
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    let warning = harness.engine.warning().unwrap();
    assert!(warning.contains("timed out"), "{warning}");
    assert!(!disconnected(&harness.trace));
}

#[test]
fn rejected_grade_is_not_resent_and_telemetry_continues() {
    let mut harness = Harness::control();
    harness.fake.script = std::collections::VecDeque::from([0x01, 0x01, 0x03]);
    harness.connect(full_profile());
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    harness.now = 500;
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    assert_eq!(grade_payloads(&harness.fake.writes), vec![grade_bytes(4.0)]);
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x40, 0x00, 0x00, 0x00, 0xC8, 0x00],
    );
    assert_eq!(
        harness.engine.sample(harness.now).unwrap().power_w,
        Some(200)
    );
    assert!(!disconnected(&harness.trace));
}

#[test]
fn repeated_command_timeouts_drop_the_link() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    harness.fake.auto_respond = false;
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    harness.now = 2_000;
    harness.pump();
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert!(!disconnected(&harness.trace));

    harness.now = 2_500;
    harness.command(TrainerCommand::SetGrade { grade_pct: 3.0 });
    harness.now = 4_500;
    harness.pump();
    match harness.engine.state() {
        ConnectionState::Failed(reason) => assert!(reason.contains("timed out"), "{reason}"),
        other => panic!("expected failure, got {other:?}"),
    }
    assert!(disconnected(&harness.trace));
}

#[test]
fn control_lost_retries_request_control_once_then_holds() {
    let mut harness = Harness::control();
    harness.fake.script = std::collections::VecDeque::from([0x01, 0x01, 0x05, 0x05]);
    harness.connect(full_profile());
    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    match harness.engine.state() {
        ConnectionState::Failed(reason) => {
            assert!(reason.contains("control not permitted"), "{reason}");
        }
        other => panic!("expected held failure, got {other:?}"),
    }
    assert_eq!(
        harness
            .fake
            .writes
            .iter()
            .filter(|bytes| bytes.first() == Some(&OPCODE_REQUEST_CONTROL))
            .count(),
        2
    );
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x40, 0x00, 0x00, 0x00, 0x64, 0x00],
    );
    assert_eq!(harness.engine.sample(0).unwrap().power_w, Some(100));
    assert!(!disconnected(&harness.trace));
}

#[test]
fn a_bad_notification_does_not_drop_the_link() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    harness.notify(INDOOR_BIKE_DATA_UUID, vec![0x44]);
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert!(harness.engine.sample(0).is_none());
}

fn fec_profile(cycling_power: bool) -> DeviceProfile {
    DeviceProfile {
        indoor_bike: false,
        cycling_power,
        heart_rate: false,
        control_point: false,
        fec_notify: true,
        fec_write: true,
        ..DeviceProfile::default()
    }
}

#[test]
fn fec_resends_page_55_when_masses_change_after_connect() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
        ],
    );
    harness.fake.fec.clear();
    harness.set_masses(Some(90.0), Some(11.0));
    assert_eq!(
        harness.fake.fec.last().unwrap(),
        &user_configuration(&harness.engine.config)
            .encode(FecChecksum::Sum)
            .unwrap()
    );
    assert_eq!(harness.engine.config.rider_mass_kg, Some(90.0));
    assert_eq!(harness.engine.config.bike_mass_kg, Some(11.0));
}

#[test]
fn read_only_engine_does_not_write_page_55_on_mass_change() {
    let mut harness = Harness::with_result(SessionMode::ReadOnly, 0x01);
    harness.connect(fec_profile(false));
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
        ],
    );
    let fec_before = harness.fake.fec.len();
    harness.set_masses(Some(90.0), Some(11.0));
    assert_eq!(harness.fake.fec.len(), fec_before);
}

#[test]
fn fec_holds_writes_for_a_frame_then_uses_the_observed_checksum() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    assert_eq!(harness.fake.subs, vec![FEC_NOTIFY_UUID]);
    assert_eq!(harness.engine.control_label(), "fec");
    assert!(harness.fake.fec.is_empty());
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    assert!(
        harness.fake.fec.is_empty(),
        "page 55 and page 51 wait for a trainer frame"
    );

    // Page 25 from the trainer. Trailer 0xEB is the Tacx sum.
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
        ],
    );
    assert_eq!(
        harness.fake.fec[0],
        user_configuration(&harness.engine.config)
            .encode(FecChecksum::Sum)
            .unwrap()
    );
    assert_eq!(
        harness.fake.fec[1],
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x84, 0x4E, 0x50, 0xAE,
        ]
    );

    // The next frame uses the ANT XOR (trailer 0x83). The following grade follows it.
    harness.now = 500;
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0x83,
        ],
    );
    harness.command(TrainerCommand::SetGrade { grade_pct: 6.0 });
    let grade = TrackResistance {
        grade_pct: 6.0,
        rolling_resistance: Some(harness.engine.config.crr),
    }
    .encode(FecChecksum::Xor)
    .unwrap();
    assert_eq!(harness.fake.fec.last().unwrap(), &grade);
}

#[test]
fn fec_target_power_is_page_49_and_is_traced() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
        ],
    );
    harness.fake.fec.clear();
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    let expected = TargetPower { watts: 200.0 }
        .encode(FecChecksum::Sum)
        .unwrap();
    assert_eq!(harness.fake.fec.last().unwrap(), &expected);
    assert_eq!(expected[4], 0x31);
}

fn advance_min_command_interval(harness: &mut Harness) {
    harness.now = harness
        .now
        .saturating_add(duration_ms(harness.engine.config.min_command_interval));
}

fn ftms_grade_writes(writes: &[Vec<u8>]) -> Vec<&Vec<u8>> {
    writes
        .iter()
        .filter(|bytes| bytes.first() == Some(&OPCODE_SET_INDOOR_BIKE_SIMULATION))
        .collect()
}

fn ftms_power_writes(writes: &[Vec<u8>]) -> Vec<&Vec<u8>> {
    writes
        .iter()
        .filter(|bytes| bytes.first() == Some(&OPCODE_SET_TARGET_POWER))
        .collect()
}

fn zwift_target_power_writes(zwift: &[Vec<u8>]) -> usize {
    zwift
        .iter()
        .filter(|bytes| bytes.first() == Some(&0x04) && bytes.get(1) == Some(&0x18))
        .count()
}

#[test]
fn fec_mode_switch_re_emits_grade_and_power_and_same_mode_coalesces() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_sum());
    harness.fake.fec.clear();

    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x33).count(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x31).count(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    assert_eq!(
        fec_frames_with_page(&harness.fake.fec, 0x33).count(),
        2,
        "flat grade after ERG must write page 51 again"
    );

    harness.fake.fec.clear();
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    assert_eq!(
        fec_frames_with_page(&harness.fake.fec, 0x31).count(),
        2,
        "target power after grade must write page 49 again"
    );

    harness.fake.fec.clear();
    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x33).count(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 150 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 150 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x31).count(), 1);
}

#[test]
fn ftms_mode_switch_re_emits_grade_and_power_and_same_mode_coalesces() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    harness.fake.writes.clear();

    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    assert_eq!(ftms_grade_writes(&harness.fake.writes).len(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    assert_eq!(ftms_power_writes(&harness.fake.writes).len(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    assert_eq!(
        ftms_grade_writes(&harness.fake.writes).len(),
        2,
        "flat grade after ERG must write simulation again"
    );

    harness.fake.writes.clear();
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 3.0 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 200 });
    assert_eq!(
        ftms_power_writes(&harness.fake.writes).len(),
        2,
        "target power after grade must write again"
    );

    harness.fake.writes.clear();
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    assert_eq!(ftms_grade_writes(&harness.fake.writes).len(), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 180 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 180 });
    assert_eq!(ftms_power_writes(&harness.fake.writes).len(), 1);
}

#[test]
fn wahoo_mode_switch_re_emits_grade_after_erg_round_trip() {
    let mut harness = Harness::control();
    harness.connect(wahoo_profile());
    harness.fake.wahoo.clear();

    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    let grade_writes = harness
        .fake
        .wahoo
        .iter()
        .filter(|b| b.first() == Some(&WAHOO_OP_SET_SIM_GRADE))
        .count();
    assert_eq!(grade_writes, 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 180 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 0.0 });
    let grade_writes = harness
        .fake
        .wahoo
        .iter()
        .filter(|b| b.first() == Some(&WAHOO_OP_SET_SIM_GRADE))
        .count();
    assert_eq!(grade_writes, 2);
}

#[test]
fn zwift_mode_switch_re_emits_power_after_grade_round_trip() {
    let mut harness = Harness::control();
    harness.connect(zwift_profile());
    harness.fake.zwift.clear();

    harness.command(TrainerCommand::SetTargetPower { watts: 160 });
    assert_eq!(zwift_target_power_writes(&harness.fake.zwift), 1);

    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    advance_min_command_interval(&mut harness);
    harness.command(TrainerCommand::SetTargetPower { watts: 160 });
    assert_eq!(zwift_target_power_writes(&harness.fake.zwift), 2);
}

#[test]
fn fec_uses_xor_when_no_frame_arrives_within_two_seconds() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.command(TrainerCommand::SetGrade { grade_pct: 1.0 });
    harness.now = 1_999;
    harness.pump();
    assert!(harness.fake.fec.is_empty());

    harness.now = 2_000;
    harness.pump();
    assert_eq!(
        harness.fake.fec[0],
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x37, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x2F,
        ]
    );
    assert_eq!(
        harness.fake.fec[1],
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x84, 0x4E, 0x50, 0x4E,
        ]
    );
}

#[test]
fn fec_read_only_never_writes_and_shutdown_sends_flat_only_in_control() {
    let mut harness = Harness::with_result(SessionMode::ReadOnly, 0x01);
    harness.connect(fec_profile(true));
    assert_eq!(
        harness.fake.subs,
        vec![CYCLING_POWER_MEASUREMENT_UUID, FEC_NOTIFY_UUID]
    );
    assert!(harness.fake.fec.is_empty());
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    assert!(harness.fake.fec.is_empty());
    let actions = harness.engine.stop();
    assert!(actions.is_empty());

    let mut control = Harness::control();
    control.connect(fec_profile(false));
    control.command(TrainerCommand::SetGrade { grade_pct: 3.0 });
    let release = control.engine.stop();
    // Nothing has been heard yet, so the held page 55, the flat page 51,
    // and the smooth road-feel page all go out with the ANT XOR.
    assert_eq!(
        release,
        vec![
            OutAction::WriteFec(vec![
                0xA4, 0x09, 0x4F, 0x05, 0x37, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x2F,
            ]),
            OutAction::WriteFec(vec![
                0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x4E, 0x50, 0xEA,
            ]),
            OutAction::WriteFec(
                NeoRoadFeel::from_surface(RoadSurface::Smooth).encode(FecChecksum::Xor),
            ),
        ]
    );
}

fn fec_page_25_sum() -> Vec<u8> {
    fec_page_25_bytes(250, 0x5A)
}

fn fec_page_25_bytes(power: u16, cadence: u8) -> Vec<u8> {
    let mut frame = vec![
        0xA4,
        0x09,
        0x4E,
        0x05,
        0x19,
        0x07,
        cadence,
        0x00,
        0x00,
        (power & 0xFF) as u8,
        ((power >> 8) & 0x0F) as u8,
        0x30,
    ];
    let sum = frame[1..]
        .iter()
        .fold(0u8, |acc, byte| acc.wrapping_add(*byte));
    frame.push(sum);
    frame
}

fn fec_frames_with_page(fec: &[Vec<u8>], page: u8) -> impl Iterator<Item = &Vec<u8>> {
    fec.iter().filter(move |frame| frame.get(4) == Some(&page))
}

#[test]
fn fec_road_feel_waits_for_checksum_hold_and_skips_duplicates() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    assert!(harness.fake.fec.is_empty());

    harness.notify(FEC_NOTIFY_UUID, fec_page_25_sum());
    let gravel = NeoRoadFeel::from_surface(RoadSurface::Gravel).encode(FecChecksum::Sum);
    assert_eq!(harness.fake.fec.last().unwrap(), &gravel);

    let before = harness.fake.fec.len();
    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    assert_eq!(harness.fake.fec.len(), before);

    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Smooth,
    });
    let smooth = NeoRoadFeel::from_surface(RoadSurface::Smooth).encode(FecChecksum::Sum);
    assert_eq!(harness.fake.fec.last().unwrap(), &smooth);
}

#[test]
fn fec_road_feel_and_grade_do_not_share_the_pending_slot() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_sum());
    harness.fake.fec.clear();

    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x33).count(), 1);

    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0xFC).count(), 1);

    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Smooth,
    });
    harness.now = 500;
    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0x33).count(), 2);
    assert_eq!(fec_frames_with_page(&harness.fake.fec, 0xFC).count(), 2);
}

#[test]
fn ftms_ignores_road_feel() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    let writes_before = harness.fake.writes.len();
    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    assert_eq!(harness.fake.writes.len(), writes_before);
    assert!(harness.fake.fec.is_empty());
}

#[test]
fn fec_stop_releases_smooth_road_feel_after_gravel() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_sum());
    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    harness.fake.fec.clear();

    let release = harness.engine.stop();
    let smooth = NeoRoadFeel::from_surface(RoadSurface::Smooth).encode(FecChecksum::Sum);
    assert!(
        release
            .iter()
            .any(|action| matches!(action, OutAction::WriteFec(bytes) if bytes == &smooth))
    );
    assert!(
        release.iter().any(
            |action| matches!(action, OutAction::WriteFec(bytes) if bytes.get(4) == Some(&0x33))
        )
    );
}

#[test]
fn fec_read_only_ignores_road_feel() {
    let mut harness = Harness::with_result(SessionMode::ReadOnly, 0x01);
    harness.connect(fec_profile(true));
    harness.command(TrainerCommand::SetRoadFeel {
        surface: RoadSurface::Gravel,
    });
    assert!(harness.fake.fec.is_empty());
}

#[test]
fn cycling_power_without_a_control_point_stays_up_and_does_not_write() {
    let profile = DeviceProfile {
        indoor_bike: false,
        cycling_power: true,
        heart_rate: false,
        control_point: false,
        fec_notify: false,
        fec_write: false,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert_eq!(harness.engine.control_label(), "none");
    assert_eq!(harness.engine.telemetry_label(), "cps");
    let warning = harness.engine.warning().unwrap();
    assert!(warning.contains("control not permitted"), "{warning}");
    harness.command(TrainerCommand::SetGrade { grade_pct: 5.0 });
    assert!(harness.fake.writes.is_empty());
    assert!(harness.fake.fec.is_empty());
    assert!(harness.engine.stop().is_empty());
}

#[test]
fn fec_page_25_and_cycling_power_follow_the_newer_sample() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(true));
    assert_eq!(harness.engine.telemetry_label(), "cps");
    assert_eq!(harness.engine.control_label(), "fec");

    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(100, 0));
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(110, 1024));
    let cps = harness.engine.sample(0).unwrap();
    assert_eq!(cps.power_w, Some(250));
    assert!((cps.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    harness.now = 100;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(300, 80));
    let fec_power = harness.engine.sample(harness.now).unwrap();
    assert_eq!(fec_power.power_w, Some(300));
    assert!((fec_power.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    harness.now = 200;
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, vec![0x00, 0x00, 0xB4, 0x00]);
    let cps_wins = harness.engine.sample(harness.now).unwrap();
    assert_eq!(cps_wins.power_w, Some(180));
    assert!((cps_wins.cadence_rpm.unwrap() - 600.0).abs() < 0.01);
}

#[test]
fn neo_standing_start_page_25_fills_cps_cadence_gap() {
    let mut harness = Harness::control();
    harness.connect(neo_csc_profile());
    assert_eq!(harness.engine.telemetry_label(), "cps");

    // First crank event: power is live, cadence is still missing.
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(100, 0));
    let first = harness.engine.sample(0).unwrap();
    assert_eq!(first.power_w, Some(250));
    assert_eq!(first.cadence_rpm, None);

    // Same crank counters: CPS cadence stuck at 0 until the second event.
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(100, 0));
    assert_eq!(harness.engine.sample(0).unwrap().cadence_rpm, Some(0.0));

    harness.now = 50;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(250, 0));
    let page_zero = harness.engine.sample(harness.now).unwrap();
    assert_eq!(page_zero.power_w, Some(250));
    assert_eq!(page_zero.cadence_rpm, Some(0.0));

    // 197 rpm is on the wire at launch; it must not become the live sample.
    harness.now = 100;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(250, 197));
    let spike = harness.engine.sample(harness.now).unwrap();
    assert_eq!(spike.power_w, Some(250));
    assert_eq!(spike.cadence_rpm, Some(0.0));

    harness.now = 150;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(280, 90));
    let filled = harness.engine.sample(harness.now).unwrap();
    assert_eq!(filled.power_w, Some(280));
    assert_eq!(filled.cadence_rpm, Some(90.0));

    // CPS still stuck at 0 must not wipe the page 25 fill.
    harness.now = 200;
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(100, 0));
    assert_eq!(
        harness.engine.sample(harness.now).unwrap().cadence_rpm,
        Some(90.0)
    );

    harness.now = 250;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(280, 197));
    assert_eq!(
        harness.engine.sample(harness.now).unwrap().cadence_rpm,
        Some(90.0)
    );

    // A real CPS cadence wins, and a later page 25 value does not overwrite it.
    harness.now = 300;
    harness.notify(CYCLING_POWER_MEASUREMENT_UUID, crank_packet(110, 1024));
    let cps = harness.engine.sample(harness.now).unwrap();
    assert!((cps.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    harness.now = 350;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(300, 80));
    let held = harness.engine.sample(harness.now).unwrap();
    assert_eq!(held.power_w, Some(300));
    assert!((held.cadence_rpm.unwrap() - 600.0).abs() < 0.01);

    // CSC still fills once that CPS cadence is stale.
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(0, 0));
    harness.now = 300 + PRIMARY_CADENCE_STALE_MS;
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(3, 2048));
    let csc = harness.engine.sample(harness.now).unwrap();
    assert!((csc.cadence_rpm.unwrap() - 90.0).abs() < 0.01);
}

#[test]
fn fec_only_page_25_rejects_implausible_cadence() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(250, 90));
    assert_eq!(harness.engine.sample(0).unwrap().cadence_rpm, Some(90.0));

    harness.now = 50;
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(250, 197));
    let held = harness.engine.sample(harness.now).unwrap();
    assert_eq!(held.power_w, Some(250));
    assert_eq!(held.cadence_rpm, Some(90.0));
}

#[test]
fn indoor_bike_cadence_ignores_fec_page_25() {
    let profile = DeviceProfile {
        indoor_bike: true,
        cycling_power: true,
        control_point: true,
        fec_notify: true,
        fec_write: true,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    assert_eq!(harness.engine.telemetry_label(), "ftms");
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x44, 0x00, 0xB8, 0x0B, 0xB4, 0x00, 0xC8, 0x00],
    );
    harness.notify(FEC_NOTIFY_UUID, fec_page_25_bytes(300, 40));
    let sample = harness.engine.sample(0).unwrap();
    assert_eq!(sample.power_w, Some(200));
    assert_eq!(sample.cadence_rpm, Some(90.0));
}

#[test]
fn fec_page_25_supplies_power_when_cycling_power_is_absent() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    // Page 25: cadence 90, power 250. Checksum is the Tacx sum.
    harness.notify(
        FEC_NOTIFY_UUID,
        vec![
            0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
        ],
    );
    let sample = harness.engine.sample(0).unwrap();
    assert_eq!(sample.power_w, Some(250));
    assert_eq!(sample.cadence_rpm, Some(90.0));

    // Page 16: 10.000 m/s = 36 km/h, heart rate 120. Speed raw 10000 = 0x2710.
    // Checksum filled below after a parse in the assertion's sibling vector.
    let mut general = vec![
        0xA4, 0x09, 0x4E, 0x05, 0x10, 0x19, 0x00, 0x00, 0x10, 0x27, 120, 0x20,
    ];
    let sum = general[1..]
        .iter()
        .fold(0u8, |acc, byte| acc.wrapping_add(*byte));
    general.push(sum);
    harness.notify(FEC_NOTIFY_UUID, general);
    let sample = harness.engine.sample(0).unwrap();
    assert!((sample.speed_kph.unwrap() - 36.0).abs() < 1.0e-3);
    assert_eq!(sample.heart_rate_bpm, Some(120));
    assert_eq!(sample.power_w, Some(250));
}

#[test]
fn a_bad_fec_notification_does_not_drop_the_link() {
    let mut harness = Harness::control();
    harness.connect(fec_profile(false));
    harness.notify(FEC_NOTIFY_UUID, vec![0x00, 0x01, 0x02]);
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert!(harness.engine.sample(0).is_none());
}

#[test]
fn ble_trace_logs_each_kind_of_row_and_stays_optional() {
    let dir = std::env::temp_dir().join(format!(
        "pp-ble-trace-{}-{}",
        std::process::id(),
        crate::trace::BLE_TRACE_HEADER.len()
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();

    let quiet = Engine::new(TrainerConfig::default());
    assert!(!quiet.trace.is_recording());
    assert!(!dir.join("ble.csv").exists());

    let blocker = dir.join("not-a-directory");
    std::fs::write(&blocker, b"x").unwrap();
    let mut blocked = Engine::new(TrainerConfig::default());
    blocked.set_trace_log(crate::trace::BleTrace::open(&blocker));
    assert!(!blocked.trace.is_recording());
    blocked.start_connect(0, "Tacx");
    let actions = blocked.handle(
        0,
        InEvent::Ready(DeviceProfile {
            indoor_bike: false,
            cycling_power: true,
            heart_rate: false,
            control_point: true,
            fec_notify: false,
            fec_write: false,
            ..DeviceProfile::default()
        }),
    );
    assert!(!actions.is_empty());
    assert_eq!(blocked.state(), ConnectionState::Connecting);

    let mut engine = Engine::new(TrainerConfig::default());
    engine.set_trace_log(crate::trace::BleTrace::open(&dir));
    engine.set_services("1818,6e40fec1");
    engine.start_connect(0, "Tacx Neo 2T");
    let _ = engine.handle(
        0,
        InEvent::Ready(DeviceProfile {
            indoor_bike: false,
            cycling_power: true,
            heart_rate: false,
            control_point: false,
            fec_notify: true,
            fec_write: true,
            ..DeviceProfile::default()
        }),
    );
    engine.handle(
        10,
        InEvent::Value {
            uuid: CYCLING_POWER_MEASUREMENT_UUID,
            bytes: crank_packet(100, 0),
        },
    );
    engine.handle(
        20,
        InEvent::Value {
            uuid: CYCLING_POWER_MEASUREMENT_UUID,
            bytes: crank_packet(110, 1024),
        },
    );
    let page16 = fec_broadcast(0x10, [0x19, 0x00, 0x00, 0x10, 0x27, 0xFF, 0x00]);
    engine.handle(
        30,
        InEvent::Value {
            uuid: FEC_NOTIFY_UUID,
            bytes: page16.clone(),
        },
    );
    let page25 = vec![
        0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
    ];
    engine.handle(
        40,
        InEvent::Value {
            uuid: FEC_NOTIFY_UUID,
            bytes: page25.clone(),
        },
    );
    let mut bad = page25.clone();
    bad[12] ^= 0xFF;
    engine.handle(
        50,
        InEvent::Value {
            uuid: FEC_NOTIFY_UUID,
            bytes: bad.clone(),
        },
    );
    let _ = engine.handle(
        60,
        InEvent::Command(TrainerCommand::SetGrade { grade_pct: 3.5 }),
    );
    let _ = engine.stop();

    let text = std::fs::read_to_string(dir.join("ble.csv")).unwrap();
    let mut lines = text.lines();
    assert_eq!(lines.next().unwrap(), crate::trace::BLE_TRACE_HEADER);
    let rows: Vec<Vec<String>> = lines.map(split_csv).collect();
    assert!(rows.iter().all(|row| row.len() == 10), "{rows:?}");
    let mut previous = 0u64;
    for row in &rows {
        let unix: u64 = row[0].parse().unwrap();
        assert!(unix >= previous);
        previous = unix;
        assert!(!row.iter().any(|cell| cell == "NaN" || cell == "None"));
    }
    let cps = rows
        .iter()
        .find(|row| row[2] == "rx" && row[3] == "cps" && row[6] == "250" && row[7] == "600")
        .expect("cps row");
    assert_eq!(cps[4], crate::trace::hex_bytes(&crank_packet(110, 1024)));
    assert_eq!(cps[1], "20");
    let general = rows
        .iter()
        .find(|row| row[2] == "rx" && row[3] == "fec" && row[5] == "16")
        .expect("page 16");
    assert_eq!(general[4], crate::trace::hex_bytes(&page16));
    assert_eq!(general[8], "36");
    let specific = rows
        .iter()
        .find(|row| row[2] == "rx" && row[3] == "fec" && row[5] == "25" && row[6] == "250")
        .expect("page 25");
    assert_eq!(specific[4], crate::trace::hex_bytes(&page25));
    assert_eq!(specific[7], "90");
    let grade = rows
        .iter()
        .find(|row| row[2] == "tx" && row[9] == "grade=3.5")
        .expect("grade write");
    assert_eq!(grade[3], "fec");
    assert_eq!(grade[5], "51");
    assert!(!grade[4].is_empty());
    let broken = rows
        .iter()
        .find(|row| row[9] == "bad checksum")
        .expect("bad checksum");
    assert_eq!(broken[2], "rx");
    assert_eq!(broken[3], "fec");
    assert_eq!(broken[4], crate::trace::hex_bytes(&bad));
    let state = rows
        .iter()
        .find(|row| row[2] == "state" && row[9].starts_with("connected "))
        .expect("connected");
    assert!(state[9].contains("telemetry=cps"));
    assert!(state[9].contains("control=fec"));
    assert!(state[9].contains("services=[1818,6e40fec1]"));
    assert!(
        rows.iter()
            .any(|row| row[2] == "state" && row[9] == "connecting")
    );
    assert!(
        rows.iter()
            .any(|row| row[2] == "state" && row[9] == "disconnected")
    );

    let _ = std::fs::remove_dir_all(&dir);
}

fn fec_broadcast(page: u8, payload: [u8; 7]) -> Vec<u8> {
    let mut frame = vec![0xA4, 0x09, 0x4E, 0x05, page];
    frame.extend_from_slice(&payload);
    let xor = frame.iter().fold(0u8, |acc, byte| acc ^ byte);
    frame.push(xor);
    frame
}

fn split_csv(line: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cell = String::new();
    let mut quoted = false;
    let mut chars = line.chars().peekable();
    while let Some(ch) = chars.next() {
        match ch {
            '"' if quoted && chars.peek() == Some(&'"') => {
                cell.push('"');
                let _ = chars.next();
            }
            '"' => quoted = !quoted,
            ',' if !quoted => out.push(std::mem::take(&mut cell)),
            _ => cell.push(ch),
        }
    }
    out.push(cell);
    out
}

fn disconnected(trace: &[OutAction]) -> bool {
    trace
        .iter()
        .any(|action| matches!(action, OutAction::Disconnect))
}

fn grade_bytes(grade_pct: f32) -> Vec<u8> {
    ControlPointRequest::SetIndoorBikeSimulation(IndoorBikeSimulation::standard(grade_pct))
        .encode()
        .unwrap()
}

fn grade_payloads(writes: &[Vec<u8>]) -> Vec<Vec<u8>> {
    writes
        .iter()
        .filter(|bytes| bytes.first() == Some(&0x11))
        .cloned()
        .collect()
}

fn crank_packet(revolutions: u16, event: u16) -> Vec<u8> {
    let mut bytes = vec![0x20, 0x00, 0xFA, 0x00];
    bytes.extend_from_slice(&revolutions.to_le_bytes());
    bytes.extend_from_slice(&event.to_le_bytes());
    bytes
}

fn csc_crank(revolutions: u16, event: u16) -> Vec<u8> {
    let mut bytes = vec![0x02];
    bytes.extend_from_slice(&revolutions.to_le_bytes());
    bytes.extend_from_slice(&event.to_le_bytes());
    bytes
}

fn csc_wheel_crank(
    wheel_revolutions: u32,
    wheel_event: u16,
    crank_revolutions: u16,
    crank_event: u16,
) -> Vec<u8> {
    let mut bytes = vec![0x03];
    bytes.extend_from_slice(&wheel_revolutions.to_le_bytes());
    bytes.extend_from_slice(&wheel_event.to_le_bytes());
    bytes.extend_from_slice(&crank_revolutions.to_le_bytes());
    bytes.extend_from_slice(&crank_event.to_le_bytes());
    bytes
}

fn neo_csc_profile() -> DeviceProfile {
    DeviceProfile {
        indoor_bike: false,
        cycling_power: true,
        heart_rate: false,
        control_point: false,
        fec_notify: true,
        fec_write: true,
        csc: true,
        ..DeviceProfile::default()
    }
}

fn wahoo_profile() -> DeviceProfile {
    DeviceProfile {
        cycling_power: true,
        wahoo_control: true,
        ..DeviceProfile::default()
    }
}

fn zwift_profile() -> DeviceProfile {
    DeviceProfile {
        zwift_notify: true,
        zwift_write: true,
        zwift_response: true,
        ..DeviceProfile::default()
    }
}

fn set_masses(harness: &mut Harness) {
    harness.engine.config.rider_mass_kg = Some(75.0);
    harness.engine.config.bike_mass_kg = Some(8.0);
}

#[test]
fn legacy_wahoo_kickr_unlocks_then_sets_grade_power_and_flat() {
    let dir = std::env::temp_dir().join(format!("pp-wahoo-wire-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let mut harness = Harness::control();
    set_masses(&mut harness);
    harness
        .engine
        .set_trace_log(crate::trace::BleTrace::open(&dir));
    harness.connect(wahoo_profile());
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert_eq!(harness.engine.telemetry_label(), "cps");
    assert_eq!(harness.engine.control_label(), "wahoo");
    assert_eq!(
        harness.fake.subs,
        vec![CYCLING_POWER_MEASUREMENT_UUID, WAHOO_TRAINER_CONTROL_UUID,]
    );
    assert!(harness.fake.writes.is_empty());
    assert!(harness.fake.zwift.is_empty());
    let parameters = WahooCommand::SetSimParameters(WahooSimParameters {
        weight_kg: total_mass_kg(&harness.engine.config),
        crr: harness.engine.config.crr,
        wind_resistance_kg_per_m: harness.engine.config.cw_kg_per_m,
    })
    .encode()
    .unwrap();
    assert_eq!(parameters[0], WAHOO_OP_SET_SIM_PARAMETERS);
    assert_eq!(
        harness.fake.wahoo,
        vec![vec![0x20, 0xEE, 0xFC], parameters.clone()]
    );

    harness.command(TrainerCommand::SetGrade { grade_pct: 6.0 });
    let grade = WahooCommand::SetSimGrade { grade_pct: 6.0 }
        .encode()
        .unwrap();
    assert_eq!(grade[0], WAHOO_OP_SET_SIM_GRADE);
    harness.now = 500;
    harness.command(TrainerCommand::SetTargetPower { watts: 180 });
    let power = WahooCommand::SetErgPower { watts: 180 }.encode().unwrap();
    assert_eq!(power[0], WAHOO_OP_SET_ERG_POWER);
    assert_eq!(
        harness.fake.wahoo,
        vec![vec![0x20, 0xEE, 0xFC], parameters, grade, power]
    );

    let release = harness.engine.stop();
    let flat = WahooCommand::SetSimGrade { grade_pct: 0.0 }
        .encode()
        .unwrap();
    assert_eq!(flat, vec![0x46, 0x00, 0x80]);
    assert_eq!(release, vec![OutAction::WriteWahoo(flat)]);

    let text = std::fs::read_to_string(dir.join("ble.csv")).unwrap();
    assert!(text.contains("tx,wahoo,20eefc,,,,,unlock"), "{text}");
    assert!(text.contains("tx,wahoo,460080,,,,,grade=0"), "{text}");
    assert!(text.contains("rx,wahoo,"));
    assert!(text.contains("unlock ok"));
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn wahoo_unlock_failure_disconnects_and_a_sim_rejection_still_connects() {
    let mut failed = Harness::with_result(SessionMode::Control, 0x00);
    failed.connect(wahoo_profile());
    match failed.engine.state() {
        ConnectionState::Failed(reason) => assert!(reason.contains("unlock"), "{reason}"),
        other => panic!("expected unlock failure, got {other:?}"),
    }
    assert_eq!(failed.fake.wahoo, vec![vec![0x20, 0xEE, 0xFC]]);
    assert!(disconnected(&failed.trace));

    let mut harness = Harness::control();
    harness.fake.wahoo_script = std::collections::VecDeque::from([0x01, 0x00]);
    harness.connect(wahoo_profile());
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    let warning = harness.engine.warning().unwrap();
    assert!(warning.contains("sim parameters"), "{warning}");
    harness.command(TrainerCommand::SetGrade { grade_pct: 2.0 });
    assert_eq!(
        harness.fake.wahoo.last().unwrap(),
        &WahooCommand::SetSimGrade { grade_pct: 2.0 }
            .encode()
            .unwrap()
    );
    assert!(!disconnected(&harness.trace));
}

#[test]
fn zwift_hub_falls_back_when_ftms_fec_and_wahoo_are_absent() {
    let dir = std::env::temp_dir().join(format!("pp-zwift-wire-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let mut harness = Harness::control();
    set_masses(&mut harness);
    harness
        .engine
        .set_trace_log(crate::trace::BleTrace::open(&dir));
    harness.connect(zwift_profile());
    assert_eq!(harness.engine.state(), ConnectionState::Connected);
    assert_eq!(harness.engine.telemetry_label(), "zwift");
    assert_eq!(harness.engine.control_label(), "zwift");
    assert_eq!(
        harness.fake.subs,
        vec![ZWIFT_TRAINER_NOTIFY_UUID, ZWIFT_TRAINER_RESPONSE_UUID]
    );
    assert!(harness.fake.writes.is_empty());
    assert!(harness.fake.wahoo.is_empty());
    let physical = ZwiftHubCommand::SetPhysical(ZwiftPhysical {
        gear_ratio_x10000: None,
        bike_weight_kg: Some(8.0),
        rider_weight_kg: Some(75.0),
    })
    .encode()
    .unwrap();
    assert_eq!(
        harness.fake.zwift,
        vec![ZWIFT_HANDSHAKE.to_vec(), physical.clone()]
    );

    harness.command(TrainerCommand::SetGrade { grade_pct: 5.0 });
    let grade = zwift_simulation(5.0, &harness.engine.config)
        .encode()
        .unwrap();
    harness.now = 500;
    harness.command(TrainerCommand::SetTargetPower { watts: 160 });
    let power = ZwiftHubCommand::SetTargetPower { watts: 160 }
        .encode()
        .unwrap();
    assert_eq!(power, vec![0x04, 0x18, 0xA0, 0x01]);
    assert_eq!(
        harness.fake.zwift,
        vec![ZWIFT_HANDSHAKE.to_vec(), physical, grade, power]
    );

    // Power 100, cadence 90, speed 30.00 km/h, heart rate 140.
    let riding = vec![
        0x03, 0x08, 0x64, 0x10, 0x5A, 0x18, 0xB8, 0x17, 0x20, 0x8C, 0x01,
    ];
    harness.notify(ZWIFT_TRAINER_NOTIFY_UUID, riding);
    let sample = harness.engine.sample(harness.now).unwrap();
    assert_eq!(sample.power_w, Some(100));
    assert_eq!(sample.cadence_rpm, Some(90.0));
    assert_eq!(sample.heart_rate_bpm, Some(140));
    assert!((sample.speed_kph.unwrap() - 30.0).abs() < 1.0e-3);

    let release = harness.engine.stop();
    let flat = zwift_simulation(0.0, &harness.engine.config)
        .encode()
        .unwrap();
    assert_eq!(release, vec![OutAction::WriteZwift(flat)]);

    let text = std::fs::read_to_string(dir.join("ble.csv")).unwrap();
    assert!(text.contains("tx,zwift,526964654f6e,,,,,RideOn"), "{text}");
    assert!(text.contains("rx,zwift,"));
    assert!(text.contains("100,90,30,hr=140"), "{text}");
    assert!(text.contains("grade=0"));
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn csc_fills_cadence_when_indoor_bike_has_power_only() {
    let profile = DeviceProfile {
        indoor_bike: true,
        control_point: true,
        csc: true,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    assert_eq!(harness.engine.control_label(), "ftms");
    assert_eq!(harness.engine.telemetry_label(), "ftms");
    assert_eq!(
        harness.fake.subs,
        vec![
            INDOOR_BIKE_DATA_UUID,
            CSC_MEASUREMENT_UUID,
            FITNESS_MACHINE_CONTROL_POINT_UUID,
        ]
    );
    // More Data set, power only, 200 W.
    harness.notify(INDOOR_BIKE_DATA_UUID, vec![0x41, 0x00, 0xC8, 0x00]);
    let power_only = harness.engine.sample(0).unwrap();
    assert_eq!(power_only.power_w, Some(200));
    assert_eq!(power_only.cadence_rpm, None);

    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(0, 0));
    assert_eq!(harness.engine.sample(0).unwrap().cadence_rpm, None);
    // 3 revolutions in 2048 ticks (2 s) is 90 rpm.
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(3, 2048));
    let live = harness.engine.sample(0).unwrap();
    assert_eq!(live.power_w, Some(200));
    assert!((live.cadence_rpm.unwrap() - 90.0).abs() < 0.01);

    // Speed, cadence 80 rpm, power 200 W. Primary cadence wins immediately.
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x44, 0x00, 0xB8, 0x0B, 0xA0, 0x00, 0xC8, 0x00],
    );
    assert_eq!(harness.engine.sample(0).unwrap().cadence_rpm, Some(80.0));
    // One revolution in 1024 ticks is 60 rpm, and the primary sample is fresh.
    harness.now = 100;
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(4, 3072));
    assert_eq!(
        harness.engine.sample(harness.now).unwrap().cadence_rpm,
        Some(80.0)
    );

    harness.now = PRIMARY_CADENCE_STALE_MS;
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(5, 4096));
    let filled = harness.engine.sample(harness.now).unwrap();
    assert_eq!(filled.power_w, Some(200));
    assert!((filled.cadence_rpm.unwrap() - 60.0).abs() < 0.01);

    // A later CSC packet still updates. The primary stamp was not refreshed.
    harness.now = 3_500;
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(8, 6144));
    let again = harness
        .engine
        .sample(harness.now)
        .unwrap()
        .cadence_rpm
        .unwrap();
    assert!((again - 90.0).abs() < 0.01, "{again}");
}

#[test]
fn ftms_wins_when_wahoo_and_zwift_are_also_present() {
    let profile = DeviceProfile {
        indoor_bike: true,
        cycling_power: true,
        control_point: true,
        csc: true,
        wahoo_control: true,
        zwift_notify: true,
        zwift_write: true,
        zwift_response: true,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    assert_eq!(harness.engine.telemetry_label(), "ftms");
    assert_eq!(harness.engine.control_label(), "ftms");
    assert_eq!(
        harness.fake.subs,
        vec![
            INDOOR_BIKE_DATA_UUID,
            CSC_MEASUREMENT_UUID,
            FITNESS_MACHINE_CONTROL_POINT_UUID,
        ]
    );
    assert!(harness.fake.wahoo.is_empty());
    assert!(harness.fake.zwift.is_empty());
    assert_eq!(
        harness.fake.writes,
        vec![vec![OPCODE_REQUEST_CONTROL], vec![OPCODE_START_OR_RESUME]]
    );

    harness.notify(INDOOR_BIKE_DATA_UUID, vec![0x41, 0x00, 0xC8, 0x00]);
    let riding = vec![
        0x03, 0x08, 0x64, 0x10, 0x5A, 0x18, 0xB8, 0x17, 0x20, 0x8C, 0x01,
    ];
    harness.notify(ZWIFT_TRAINER_NOTIFY_UUID, riding);
    let sample = harness.engine.sample(0).unwrap();
    assert_eq!(sample.power_w, Some(200));
    assert_eq!(sample.cadence_rpm, None);
    assert_eq!(sample.speed_kph, None);
    assert_eq!(sample.heart_rate_bpm, None);
}

fn ftms_zwift_profile() -> DeviceProfile {
    DeviceProfile {
        indoor_bike: true,
        control_point: true,
        zwift_write: true,
        zwift_response: true,
        ..DeviceProfile::default()
    }
}

fn encoded_gear(gear: u8, config: &TrainerConfig) -> Vec<u8> {
    let ratio = ZWIFT_VIRTUAL_GEAR_RATIOS[(gear - 1) as usize];
    ZwiftHubCommand::SetPhysical(ZwiftPhysical {
        gear_ratio_x10000: Some(ratio),
        bike_weight_kg: finite_kg(config.bike_mass_kg),
        rider_weight_kg: finite_kg(config.rider_mass_kg),
    })
    .encode()
    .unwrap()
}

#[test]
fn virtual_gear_on_ftms_plus_zwift_writes_fc82_without_blocking_grade() {
    let mut harness = Harness::control();
    set_masses(&mut harness);
    harness.connect(ftms_zwift_profile());
    assert!(harness.engine.supports_virtual_shifting());
    assert_eq!(harness.engine.control_label(), "ftms");
    assert!(harness.fake.zwift.is_empty());

    harness.command(TrainerCommand::SetVirtualGear { gear: 12 });
    let gear12 = encoded_gear(12, &harness.engine.config);
    assert_eq!(
        harness.fake.zwift,
        vec![ZWIFT_HANDSHAKE.to_vec(), gear12.clone()]
    );

    harness.command(TrainerCommand::SetVirtualGear { gear: 15 });
    let gear15 = encoded_gear(15, &harness.engine.config);
    assert_eq!(
        harness.fake.zwift,
        vec![ZWIFT_HANDSHAKE.to_vec(), gear12, gear15]
    );

    harness.command(TrainerCommand::SetVirtualGear { gear: 15 });
    assert_eq!(harness.fake.zwift.len(), 3);

    harness.command(TrainerCommand::SetGrade { grade_pct: 4.0 });
    assert_eq!(harness.fake.writes.len(), 3);
    assert!(
        harness
            .fake
            .writes
            .last()
            .unwrap()
            .first()
            .copied()
            .unwrap()
            == OPCODE_SET_INDOOR_BIKE_SIMULATION
    );
}

#[test]
fn pure_zwift_hub_skips_second_ride_on_for_first_gear_shift() {
    let mut harness = Harness::control();
    set_masses(&mut harness);
    harness.connect(zwift_profile());
    assert!(harness.engine.supports_virtual_shifting());
    let initial = harness.fake.zwift.len();
    assert_eq!(initial, 2);

    harness.command(TrainerCommand::SetVirtualGear { gear: 1 });
    let gear1 = encoded_gear(1, &harness.engine.config);
    assert_eq!(*harness.fake.zwift.last().unwrap(), gear1);
    assert_eq!(harness.fake.zwift.len(), initial + 1);
    assert_eq!(harness.fake.zwift[0], ZWIFT_HANDSHAKE.to_vec());
}

#[test]
fn virtual_gear_clamps_to_one_and_twenty_four() {
    let mut harness = Harness::control();
    harness.connect(zwift_profile());
    harness.command(TrainerCommand::SetVirtualGear { gear: 0 });
    assert_eq!(
        harness.fake.zwift.last().unwrap(),
        &encoded_gear(1, &harness.engine.config)
    );
    harness.command(TrainerCommand::SetVirtualGear { gear: 99 });
    assert_eq!(
        harness.fake.zwift.last().unwrap(),
        &encoded_gear(24, &harness.engine.config)
    );
}

#[test]
fn virtual_gear_without_zwift_write_emits_nothing() {
    let mut harness = Harness::control();
    harness.connect(full_profile());
    assert!(!harness.engine.supports_virtual_shifting());
    harness.command(TrainerCommand::SetVirtualGear { gear: 10 });
    assert!(harness.fake.zwift.is_empty());
}

#[test]
fn read_only_virtual_gear_emits_nothing() {
    let mut harness = Harness::with_result(SessionMode::ReadOnly, 0x01);
    harness.connect(ftms_zwift_profile());
    harness.command(TrainerCommand::SetVirtualGear { gear: 10 });
    assert!(harness.fake.zwift.is_empty());
}

#[test]
fn csc_wheel_and_crank_fill_speed_and_increasing_distance() {
    let dir = std::env::temp_dir().join(format!(
        "pp-csc-wheel-{}-{}",
        std::process::id(),
        crate::trace::BLE_TRACE_HEADER.len()
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();

    let mut harness = Harness::control();
    harness
        .engine
        .set_trace_log(crate::trace::BleTrace::open(&dir));
    harness.connect(neo_csc_profile());
    assert_eq!(harness.engine.telemetry_label(), "cps");
    assert_eq!(harness.engine.control_label(), "fec");
    assert!(harness.fake.subs.contains(&CSC_MEASUREMENT_UUID));

    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(100, 0, 0, 0));
    let first = harness.engine.sample(0).unwrap();
    assert_eq!(first.speed_kph, None);
    assert_eq!(first.distance_m, Some(0.0));

    // 10 wheel revolutions in 1024 ticks (1 s) of a 2.105 m wheel.
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(110, 1024, 3, 2048));
    let second = harness.engine.sample(0).unwrap();
    let speed = second.speed_kph.expect("csc wheel speed");
    assert!(speed.is_finite(), "{speed}");
    let expected = 10.0 * DEFAULT_WHEEL_CIRCUMFERENCE_M * 3.6;
    assert!((speed - expected).abs() < 0.01, "{speed}");
    let distance = second.distance_m.expect("csc wheel distance");
    assert!(
        (distance - 10.0 * f64::from(DEFAULT_WHEEL_CIRCUMFERENCE_M)).abs() < 1.0e-6,
        "{distance}"
    );

    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(125, 2048, 6, 4096));
    let third = harness.engine.sample(0).unwrap();
    let later = third.distance_m.expect("csc wheel distance");
    assert!(later > distance, "{later} then {distance}");

    harness.engine.stop();
    let text = std::fs::read_to_string(dir.join("ble.csv")).unwrap();
    let rows: Vec<Vec<String>> = text.lines().skip(1).map(split_csv).collect();
    let wheel = rows
        .iter()
        .find(|row| {
            row[2] == "rx"
                && row[3] == "csc"
                && row[4] == crate::trace::hex_bytes(&csc_wheel_crank(110, 1024, 3, 2048))
        })
        .expect("csc wheel row");
    let traced: f32 = wheel[8].parse().expect("csc speed_kph");
    assert!((traced - expected).abs() < 0.01, "{}", wheel[8]);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn csc_wheel_circumference_follows_config() {
    let mut harness = Harness::control();
    harness.connect(neo_csc_profile());
    harness
        .engine
        .handle(0, InEvent::SetWheelCircumference(2.4));
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(100, 0, 0, 0));
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(110, 1024, 3, 2048));
    let sample = harness.engine.sample(0).unwrap();
    let speed = sample.speed_kph.expect("csc wheel speed");
    let expected = 10.0 * 2.4 * 3.6;
    assert!((speed - expected).abs() < 0.01, "{speed}");
    let distance = sample.distance_m.expect("csc wheel distance");
    assert!((distance - 24.0).abs() < 1.0e-6, "{distance}");
}

#[test]
fn fec_zero_speed_yields_to_moving_csc_wheel() {
    let mut harness = Harness::control();
    harness.connect(neo_csc_profile());
    // Page 16 speed 0 m/s, the Neo 2T mid-ride reading. Heart rate absent.
    harness.notify(
        FEC_NOTIFY_UUID,
        fec_broadcast(0x10, [0x19, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x00]),
    );
    assert_eq!(harness.engine.sample(0).unwrap().speed_kph, Some(0.0));

    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(100, 0, 0, 0));
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(110, 1024, 3, 2048));
    let moving = harness.engine.sample(0).unwrap();
    let speed = moving.speed_kph.expect("csc wheel speed");
    let expected = 10.0 * DEFAULT_WHEEL_CIRCUMFERENCE_M * 3.6;
    assert!((speed - expected).abs() < 0.01, "{speed}");
    assert!(speed > 0.0, "{speed}");

    harness.notify(
        FEC_NOTIFY_UUID,
        fec_broadcast(0x10, [0x19, 0x01, 0x00, 0x00, 0x00, 0xFF, 0x00]),
    );
    let held = harness.engine.sample(0).unwrap().speed_kph.unwrap();
    assert!((held - expected).abs() < 0.01, "{held}");
}

#[test]
fn csc_crank_only_leaves_primary_speed_and_distance() {
    let profile = DeviceProfile {
        indoor_bike: true,
        control_point: true,
        csc: true,
        ..DeviceProfile::default()
    };
    let mut harness = Harness::control();
    harness.connect(profile);
    // Speed and power, no cadence. Flags 0x0040, 30.00 km/h, 200 W.
    harness.notify(
        INDOOR_BIKE_DATA_UUID,
        vec![0x40, 0x00, 0xB8, 0x0B, 0xC8, 0x00],
    );
    let primary = harness.engine.sample(0).unwrap();
    assert_eq!(primary.power_w, Some(200));
    assert_eq!(primary.cadence_rpm, None);
    assert!((primary.speed_kph.unwrap() - 30.0).abs() < 0.001);
    assert_eq!(primary.distance_m, None);

    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(0, 0));
    harness.notify(CSC_MEASUREMENT_UUID, csc_crank(3, 2048));
    let filled = harness.engine.sample(0).unwrap();
    assert!((filled.cadence_rpm.unwrap() - 90.0).abs() < 0.01);
    assert!((filled.speed_kph.unwrap() - 30.0).abs() < 0.001);
    assert_eq!(filled.distance_m, None);
}

#[test]
fn csc_wheel_history_resets_on_reconnect() {
    let mut harness = Harness::control();
    harness.connect(neo_csc_profile());
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(100, 0, 0, 0));
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(110, 1024, 3, 2048));
    assert!(harness.engine.sample(0).unwrap().speed_kph.is_some());

    harness.engine.start_connect(0, "Tacx Neo 2T");
    let actions = harness.engine.handle(0, InEvent::Ready(neo_csc_profile()));
    harness.apply_all(actions);
    harness.pump();
    harness.notify(CSC_MEASUREMENT_UUID, csc_wheel_crank(200, 0, 0, 0));
    let restarted = harness.engine.sample(0).unwrap();
    assert_eq!(restarted.speed_kph, None);
    assert_eq!(restarted.distance_m, Some(0.0));
}
