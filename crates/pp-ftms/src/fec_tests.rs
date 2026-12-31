use super::*;

#[test]
fn flat_grade_with_default_rolling_resistance_matches_the_hand_vector() {
    // Grade 0% → raw (0 + 200) × 100 = 20000 = 0x4E20.
    // Rolling resistance omitted → 0xFF (trainer default).
    // Checksum is the Tacx sum of every byte after 0xA4, computed by hand:
    // 0x09+0x4F+0x05+0x33+4×0xFF+0x20+0x4E+0xFF = 0x5F9, low byte 0xF9.
    // Page layout: ANT+ FE-C page 51. Checksum rule: Tacx "FE-C over BLE"
    // (2015-02-17) and pycycling `tacx_trainer_control.py` `_send_fec_cmd`.
    let bytes = TrackResistance {
        grade_pct: 0.0,
        rolling_resistance: None,
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(
        bytes,
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x4E, 0xFF, 0xF9,
        ]
    );
}

#[test]
fn grade_and_user_configuration_round_trip() {
    let grades = [
        TrackResistance {
            grade_pct: 0.0,
            rolling_resistance: Some(0.004),
        },
        TrackResistance {
            grade_pct: 1.0,
            rolling_resistance: Some(0.004),
        },
        TrackResistance {
            grade_pct: -10.0,
            rolling_resistance: Some(0.004),
        },
        TrackResistance {
            grade_pct: 200.0,
            rolling_resistance: Some(0.0),
        },
    ];
    for page in grades {
        let bytes = page.encode(FecChecksum::Sum).unwrap();
        let parsed = FecMessage::parse(&bytes).unwrap();
        let FecData::TrackResistance(decoded) = parsed.data else {
            panic!("page 51 decoded as {:?}", parsed.data);
        };
        assert!((decoded.grade_pct - page.grade_pct).abs() < 1.0e-3);
        match (page.rolling_resistance, decoded.rolling_resistance) {
            (Some(left), Some(right)) => assert!((left - right).abs() < 1.0e-6),
            (None, None) => {}
            other => panic!("rolling resistance {other:?}"),
        }
        assert_eq!(parsed.message_id, ANT_ACKNOWLEDGED);
        assert_eq!(parsed.channel, TACX_CHANNEL);
    }

    let user = UserConfiguration {
        user_weight_kg: Some(75.0),
        bike_weight_kg: Some(9.0),
        wheel_diameter_offset_mm: None,
        wheel_diameter_m: Some(0.70),
        gear_ratio: None,
    };
    let bytes = user.encode(FecChecksum::Sum).unwrap();
    let parsed = FecMessage::parse(&bytes).unwrap();
    let FecData::UserConfiguration(decoded) = parsed.data else {
        panic!("page 55 decoded as {:?}", parsed.data);
    };
    assert!((decoded.user_weight_kg.unwrap() - 75.0).abs() < 1.0e-3);
    assert!((decoded.bike_weight_kg.unwrap() - 9.0).abs() < 1.0e-3);
    assert!(decoded.wheel_diameter_offset_mm.is_none());
    assert!((decoded.wheel_diameter_m.unwrap() - 0.70).abs() < 1.0e-3);
    assert!(decoded.gear_ratio.is_none());
}

#[test]
fn user_configuration_without_mass_uses_the_invalid_sentinels() {
    // No rider mass and no bike mass. User weight 0xFFFF, bike weight
    // 0xFFF packed with the default wheel offset 0xF, so bytes 4 and 5
    // are both 0xFF. Wheel diameter and gear ratio stay 0 (invalid).
    let bytes = UserConfiguration {
        user_weight_kg: None,
        bike_weight_kg: None,
        wheel_diameter_offset_mm: None,
        wheel_diameter_m: None,
        gear_ratio: None,
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(
        bytes,
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x37, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x8F,
        ]
    );
}

#[test]
fn seventy_five_kilogram_rider_matches_the_hand_vector() {
    // 75.00 kg → 7500 = 0x1D4C. 9.00 kg bike → 180 = 0x00B4 in 0.05 kg units.
    // Byte 4 low nibble is the default offset 0xF, high nibble is 0x4.
    // Byte 5 is 0x0B. Checksum 0x56 is the Tacx sum, computed by hand.
    let bytes = UserConfiguration {
        user_weight_kg: Some(75.0),
        bike_weight_kg: Some(9.0),
        wheel_diameter_offset_mm: None,
        wheel_diameter_m: None,
        gear_ratio: None,
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(
        bytes,
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x37, 0x4C, 0x1D, 0xFF, 0x4F, 0x0B, 0x00, 0x00, 0x56,
        ]
    );
}

#[test]
fn tacx_howto_general_page_uses_the_ant_xor_checksum() {
    // Tacx "FE-C over BLE" shows a page 16 from the trainer. The table's
    // last data byte is 0x24 and the checksum is 0x30. That is the XOR of
    // every preceding byte, including sync (GoldenCheetah `ANTMessage`
    // does the same). The how-to's prose says "sum excluding sync", which
    // would be 0xAC for these bytes, so the worked example wins.
    // Equipment type 0x19 is a trainer, elapsed 0x04 is 1.0 s, speed 0,
    // heart rate 0xFF is invalid, capabilities nibble 0x4, FE state 0x2.
    let bytes = [
        0xA4, 0x09, 0x4E, 0x05, 0x10, 0x19, 0x04, 0x00, 0x00, 0x00, 0xFF, 0x24, 0x30,
    ];
    let parsed = FecMessage::parse(&bytes).unwrap();
    let FecData::General(data) = parsed.data else {
        panic!("page 16 decoded as {:?}", parsed.data);
    };
    assert_eq!(parsed.message_id, ANT_BROADCAST);
    assert_eq!(parsed.checksum, FecChecksum::Xor);
    assert_eq!(parsed.page_number(), 16);
    assert_eq!(data.equipment_type, 25);
    assert!((data.elapsed_s - 1.0).abs() < 1.0e-6);
    assert_eq!(data.distance_m, 0);
    assert_eq!(data.speed_mps, Some(0.0));
    assert_eq!(data.speed_kph(), Some(0.0));
    assert_eq!(data.heart_rate_bpm, None);
    assert_eq!(data.capabilities, 0x4);
    assert_eq!(data.fe_state, 0x2);
}

#[test]
fn specific_trainer_page_decodes_power_and_cadence() {
    // Event 7, cadence 90, accumulated 1000 W, instantaneous 250 W.
    // Checksum 0xEB is the Tacx sum of the bytes after sync.
    let bytes = [
        0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0xEB,
    ];
    let parsed = FecMessage::parse(&bytes).unwrap();
    let FecData::Trainer(data) = parsed.data else {
        panic!("page 25 decoded as {:?}", parsed.data);
    };
    assert_eq!(data.event_count, 7);
    assert_eq!(data.cadence_rpm, Some(90));
    assert_eq!(data.accumulated_power_w, 1000);
    assert_eq!(parsed.checksum, FecChecksum::Sum);
    assert_eq!(parsed.page_number(), 25);
    assert_eq!(data.instantaneous_power_w, Some(250));
    assert_eq!(data.trainer_status, 0);
    assert_eq!(data.flags_and_state, 0x30);
}

#[test]
fn invalid_trainer_fields_are_absent() {
    // Cadence 0xFF, power 0xFFF (byte 5 = 0xFF, low nibble of byte 6 = 0xF).
    let bytes = [
        0xA4, 0x09, 0x4E, 0x05, 0x19, 0x02, 0xFF, 0x10, 0x00, 0xFF, 0x0F, 0x40, 0xD4,
    ];
    let parsed = FecMessage::parse(&bytes).unwrap();
    let FecData::Trainer(data) = parsed.data else {
        panic!("page 25 decoded as {:?}", parsed.data);
    };
    assert_eq!(data.cadence_rpm, None);
    assert_eq!(data.instantaneous_power_w, None);
    assert_eq!(data.accumulated_power_w, 0x0010);
}

#[test]
fn the_same_page_is_accepted_with_either_checksum() {
    let mut xor = [
        0xA4, 0x09, 0x4E, 0x05, 0x19, 0x07, 0x5A, 0xE8, 0x03, 0xFA, 0x00, 0x30, 0x00,
    ];
    xor[12] = checksum_xor(&xor[..12]);
    let parsed = FecMessage::parse(&xor).unwrap();
    let FecData::Trainer(data) = parsed.data else {
        panic!("xor frame decoded as {:?}", parsed.data);
    };
    assert_eq!(parsed.checksum, FecChecksum::Xor);
    assert_eq!(data.instantaneous_power_w, Some(250));

    let summed = TrackResistance {
        grade_pct: 0.0,
        rolling_resistance: None,
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(
        FecMessage::parse(&summed).unwrap().checksum,
        FecChecksum::Sum
    );
}

#[test]
fn both_checksums_are_byte_exact() {
    // Grade 0%, rolling resistance omitted. The body is the same; only
    // the trailer changes. Sum 0xF9 is the Tacx/pycycling rule. XOR 0x45
    // is the ANT serial rule used by the Tacx how-to's trainer frame.
    let page = TrackResistance {
        grade_pct: 0.0,
        rolling_resistance: None,
    };
    assert_eq!(
        page.encode(FecChecksum::Xor).unwrap(),
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x4E, 0xFF, 0x45,
        ]
    );
    assert_eq!(
        page.encode(FecChecksum::Sum).unwrap(),
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x33, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x4E, 0xFF, 0xF9,
        ]
    );
    // Tacx "FE-C over BLE" trainer frame. Checksum 0x30 is the XOR of
    // every preceding byte, including sync. The sum of the bytes after
    // sync is 0xAC, so this frame is XOR and not the sum.
    let tacx = [
        0xA4, 0x09, 0x4E, 0x05, 0x10, 0x19, 0x04, 0x00, 0x00, 0x00, 0xFF, 0x24, 0x30,
    ];
    assert_eq!(checksum_xor(&tacx[..12]), 0x30);
    assert_eq!(FecMessage::parse(&tacx).unwrap().checksum, FecChecksum::Xor);
}

#[test]
fn grade_saturates_instead_of_sending_the_invalid_sentinel() {
    let high = TrackResistance {
        grade_pct: 10_000.0,
        rolling_resistance: Some(1.0),
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(high[9], 0x40);
    assert_eq!(high[10], 0x9C);
    assert_eq!(high[11], 254);
    let low = TrackResistance {
        grade_pct: -10_000.0,
        rolling_resistance: Some(-1.0),
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    assert_eq!(low[9], 0x00);
    assert_eq!(low[10], 0x00);
    assert_eq!(low[11], 0);
}

#[test]
fn page_49_target_power_matches_the_hand_vector() {
    // 200 W → 800 counts of 0.25 W = 0x0320, little-endian in bytes 6–7.
    // Reserved bytes 1–5 are 0xFF. Page layout: ANT+ FE-C page 49.
    // Tacx sum of the bytes after sync, by hand:
    // 0x09+0x4F+0x05+0x31+5×0xFF+0x20+0x03 = 0x5AC, low byte 0xAC.
    // XOR of every byte including sync is 0x0A.
    let page = TargetPower { watts: 200.0 };
    assert_eq!(
        page.encode(FecChecksum::Sum).unwrap(),
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x31, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x03, 0xAC,
        ]
    );
    assert_eq!(
        page.encode(FecChecksum::Xor).unwrap(),
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0x31, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x03, 0x0A,
        ]
    );
}

#[test]
fn page_49_rounds_to_a_quarter_watt_and_clamps() {
    // 200.25 W is 801 counts (0x0321). 200.125 W is 800.5 counts, which
    // rounds to 801.
    let quarter = TargetPower { watts: 200.25 }
        .encode(FecChecksum::Sum)
        .unwrap();
    assert_eq!(quarter[10], 0x21);
    assert_eq!(quarter[11], 0x03);
    let half_up = TargetPower { watts: 200.125 }
        .encode(FecChecksum::Sum)
        .unwrap();
    assert_eq!(half_up[10], 0x21);
    assert_eq!(half_up[11], 0x03);
    let high = TargetPower { watts: 10_000.0 }
        .encode(FecChecksum::Sum)
        .unwrap();
    // 4000 W → 16000 = 0x3E80.
    assert_eq!(high[10], 0x80);
    assert_eq!(high[11], 0x3E);
    let low = TargetPower { watts: -50.0 }
        .encode(FecChecksum::Sum)
        .unwrap();
    assert_eq!(low[10], 0x00);
    assert_eq!(low[11], 0x00);
    assert!(
        TargetPower { watts: f32::NAN }
            .encode(FecChecksum::Sum)
            .is_err()
    );
    assert!(
        TargetPower {
            watts: f32::INFINITY
        }
        .encode(FecChecksum::Xor)
        .is_err()
    );
}

#[test]
fn page_fc_gravel_matches_pycycling_vector() {
    let page = NeoRoadFeel::from_surface(pp_core::RoadSurface::Gravel);
    assert_eq!(
        page.encode(FecChecksum::Xor),
        vec![
            0xA4, 0x09, 0x4F, 0x05, 0xFC, 0x00, 0x00, 0x00, 0x00, 0x07, 0x28, 0x00, 0x34,
        ]
    );
    let mut sum_page = page.encode(FecChecksum::Sum);
    assert_eq!(sum_page[12], 0x88);
    sum_page[12] = 0x34;
    assert_eq!(sum_page, page.encode(FecChecksum::Xor));
}

#[test]
fn page_fc_from_surface_sets_pattern_and_intensity() {
    let smooth = NeoRoadFeel::from_surface(pp_core::RoadSurface::Smooth);
    assert_eq!(smooth.pattern, 0);
    assert_eq!(smooth.intensity, 0);
    let boards = NeoRoadFeel::from_surface(pp_core::RoadSurface::WoodenBoards);
    assert_eq!(boards.pattern, 9);
    assert_eq!(boards.intensity, 40);
}

#[test]
fn page_fc_clamps_pattern_and_intensity() {
    let page = NeoRoadFeel {
        pattern: 99,
        intensity: 255,
    };
    let encoded = page.encode(FecChecksum::Xor);
    assert_eq!(encoded[9], 9);
    assert_eq!(encoded[10], 100);
    assert_ne!(encoded[10], 255);
}

#[test]
fn page_fc_maps_every_road_surface_pattern() {
    let surfaces = [
        (pp_core::RoadSurface::Smooth, 0),
        (pp_core::RoadSurface::ConcretePlates, 1),
        (pp_core::RoadSurface::CattleGrid, 2),
        (pp_core::RoadSurface::CobblestonesHard, 3),
        (pp_core::RoadSurface::CobblestonesSoft, 4),
        (pp_core::RoadSurface::BrickRoad, 5),
        (pp_core::RoadSurface::OffRoad, 6),
        (pp_core::RoadSurface::Gravel, 7),
        (pp_core::RoadSurface::SaltFlat, 1),
        (pp_core::RoadSurface::Ice, 8),
        (pp_core::RoadSurface::WoodenBoards, 9),
    ];
    for (surface, pattern) in surfaces {
        assert_eq!(NeoRoadFeel::from_surface(surface).pattern, pattern);
    }
}

#[test]
fn a_bad_frame_is_rejected() {
    let ok = TrackResistance {
        grade_pct: 0.0,
        rolling_resistance: None,
    }
    .encode(FecChecksum::Sum)
    .unwrap();
    let mut bad_sync = ok.clone();
    bad_sync[0] = 0x00;
    assert!(FecMessage::parse(&bad_sync).is_err());
    let mut bad_length = ok.clone();
    bad_length[1] = 0x08;
    assert!(FecMessage::parse(&bad_length).is_err());
    let mut bad_sum = ok.clone();
    bad_sum[12] ^= 0xFF;
    assert!(FecMessage::parse(&bad_sum).is_err());
    let mut unknown = ok.clone();
    unknown[4] = 0x01;
    unknown[12] = checksum_sum(&unknown[..12]);
    assert!(FecMessage::parse(&unknown).is_err());
    assert!(FecMessage::parse(&ok[..12]).is_err());
    assert!(
        TrackResistance {
            grade_pct: f32::NAN,
            rolling_resistance: None,
        }
        .encode(FecChecksum::Sum)
        .is_err()
    );
}
