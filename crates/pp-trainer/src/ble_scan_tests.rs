//! Unit tests for [`crate::ble_scan::AdvertisementTable`] without opening BlueZ.

use std::collections::HashMap;
use std::time::Instant;

use btleplug::api::PeripheralProperties;
use pp_ftms::{
    CYCLING_POWER_SERVICE_UUID, FEC_SERVICE_UUID, FTMS_SERVICE_UUID, HEART_RATE_SERVICE_UUID,
};
use uuid::Uuid;

use crate::ble::advertises_trainer;
use crate::ble_scan::{
    Advertisement, AdvertisementTable, BleScanner, advertisement_device_key,
    advertisement_matches_query, advertisement_matches_query_parts, is_scan_collision_error,
    shutdown_ble_scanner, sort_advertisements_by_rssi,
};
use crate::heart_ble::advertises_heart_rate;

fn addr(hex: &str) -> btleplug::api::BDAddr {
    hex.parse().expect("bd addr")
}

fn props(
    address: &str,
    name: Option<&str>,
    rssi: Option<i16>,
    services: Vec<Uuid>,
    service_data: HashMap<Uuid, Vec<u8>>,
) -> PeripheralProperties {
    PeripheralProperties {
        address: addr(address),
        local_name: name.map(str::to_string),
        rssi,
        services,
        service_data,
        ..PeripheralProperties::default()
    }
}

fn upsert(table: &mut AdvertisementTable, props: &PeripheralProperties, now: Instant) {
    table.upsert_from_properties(props, "unused-platform-id", now);
}

#[test]
fn scan_collision_error_matches_expected_reasons() {
    assert!(is_scan_collision_error("le-connection-abort-by-local"));
    assert!(is_scan_collision_error("Service discovery timed out"));
    assert!(is_scan_collision_error("In Progress"));
    assert!(is_scan_collision_error("Operation already in progress"));
    assert!(!is_scan_collision_error("connection timed out"));
    assert!(!is_scan_collision_error("no bluetooth adapter"));
    assert!(!is_scan_collision_error("missing characteristic"));
}

#[test]
fn scan_pause_guard_pauses_and_restores_scan_wanted_without_clearing_table() {
    let scanner = std::sync::Arc::new(BleScanner::new());
    scanner.bump_scan_need_for_test();
    assert!(scanner.scan_wanted_for_test());

    let now = Instant::now();
    {
        let mut table = scanner.table_for_test();
        upsert(
            &mut table,
            &props(
                "AA:BB:CC:11:22:33",
                Some("Neo"),
                Some(-40),
                vec![FTMS_SERVICE_UUID],
                HashMap::new(),
            ),
            now,
        );
        upsert(
            &mut table,
            &props(
                "AA:BB:CC:11:22:44",
                Some("Strap"),
                Some(-50),
                vec![HEART_RATE_SERVICE_UUID],
                HashMap::new(),
            ),
            now,
        );
        let mut zwift_props = props(
            "AA:BB:CC:11:22:55",
            Some("Zwift Play"),
            Some(-60),
            vec![],
            HashMap::new(),
        );
        zwift_props.manufacturer_data = HashMap::from([(2378u16, vec![0x03])]);
        upsert(&mut table, &zwift_props, now);
    }

    let guard_one = scanner.acquire_scan_pause_for_test();
    assert!(!scanner.scan_wanted_for_test());

    let _guard_two = scanner.acquire_scan_pause_for_test();
    assert!(!scanner.scan_wanted_for_test());
    drop(guard_one);
    assert!(!scanner.scan_wanted_for_test());
    drop(_guard_two);
    assert!(scanner.scan_wanted_for_test());

    assert_eq!(scanner.snapshot_advertisements().len(), 3);
}

#[test]
fn discovery_query_matches_address_ignore_case() {
    assert!(advertisement_matches_query_parts(
        "aa:bb:cc:11:22:33",
        "AA:BB:CC:11:22:33",
        "Neo"
    ));
    assert!(!advertisement_matches_query_parts(
        "AA:BB:CC:11:22:34",
        "AA:BB:CC:11:22:33",
        "Neo"
    ));
}

#[test]
fn discovery_query_matches_name_substring() {
    assert!(advertisement_matches_query_parts(
        "672582",
        "AA:BB:CC:11:22:33",
        "HRM600:672582"
    ));
    assert!(advertisement_matches_query_parts(
        "hrm600",
        "AA:BB:CC:11:22:33",
        "HRM600:672582"
    ));
    assert!(!advertisement_matches_query_parts(
        "999999",
        "AA:BB:CC:11:22:33",
        "HRM600:672582"
    ));
}

#[test]
fn discovery_query_on_advertisement_row() {
    let row = Advertisement {
        address: "DD:EE:FF:00:11:22".into(),
        name: "Zwift Neo 2T".into(),
        rssi_dbm: Some(-50),
        services: vec![],
        service_data: vec![],
        manufacturer_ids: vec![],
        manufacturer_data: HashMap::new(),
        last_seen: Instant::now(),
    };
    assert!(advertisement_matches_query("neo 2t", &row));
    assert!(advertisement_matches_query("DD:EE:FF:00:11:22", &row));
}

#[test]
fn sort_advertisements_by_rssi_strongest_first() {
    let mut rows = vec![
        Advertisement {
            address: "AA:AA:AA:AA:AA:01".into(),
            name: String::new(),
            rssi_dbm: Some(-80),
            services: vec![],
            service_data: vec![],
            manufacturer_ids: vec![],
            manufacturer_data: HashMap::new(),
            last_seen: Instant::now(),
        },
        Advertisement {
            address: "AA:AA:AA:AA:AA:02".into(),
            name: String::new(),
            rssi_dbm: Some(-50),
            services: vec![],
            service_data: vec![],
            manufacturer_ids: vec![],
            manufacturer_data: HashMap::new(),
            last_seen: Instant::now(),
        },
    ];
    sort_advertisements_by_rssi(&mut rows);
    assert_eq!(rows[0].address, "AA:AA:AA:AA:AA:02");
}

#[test]
fn insert_and_update_by_address() {
    let mut table = AdvertisementTable::default();
    let t0 = Instant::now();
    upsert(
        &mut table,
        &props(
            "AA:BB:CC:11:22:33",
            Some("Neo"),
            Some(-55),
            vec![FTMS_SERVICE_UUID],
            HashMap::new(),
        ),
        t0,
    );
    let snap = table.snapshot_all();
    assert_eq!(snap.len(), 1);
    assert_eq!(snap[0].address, "AA:BB:CC:11:22:33");
    assert_eq!(snap[0].name, "Neo");
    assert_eq!(snap[0].rssi_dbm, Some(-55));
    assert_eq!(snap[0].last_seen, t0);

    let t1 = t0 + std::time::Duration::from_secs(1);
    upsert(
        &mut table,
        &props(
            "AA:BB:CC:11:22:33",
            Some("Neo 2T"),
            Some(-48),
            vec![FTMS_SERVICE_UUID, CYCLING_POWER_SERVICE_UUID],
            HashMap::new(),
        ),
        t1,
    );
    let snap = table.snapshot_all();
    assert_eq!(snap.len(), 1);
    assert_eq!(snap[0].name, "Neo 2T");
    assert_eq!(snap[0].rssi_dbm, Some(-48));
    assert_eq!(snap[0].last_seen, t1);
    assert!(snap[0].services.contains(&CYCLING_POWER_SERVICE_UUID));
}

#[test]
fn trainer_service_in_services_list() {
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    upsert(
        &mut table,
        &props(
            "AA:BB:CC:11:22:44",
            None,
            None,
            vec![FEC_SERVICE_UUID],
            HashMap::new(),
        ),
        now,
    );
    let trainers: Vec<_> = table
        .snapshot_all()
        .into_iter()
        .filter(|row| advertises_trainer(&row.services, &row.service_data))
        .collect();
    assert_eq!(trainers.len(), 1);
}

#[test]
fn trainer_service_only_in_service_data() {
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    let mut service_data = HashMap::new();
    service_data.insert(FTMS_SERVICE_UUID, vec![0x00]);
    upsert(
        &mut table,
        &props("AA:BB:CC:11:22:55", None, None, vec![], service_data),
        now,
    );
    let trainers: Vec<_> = table
        .snapshot_all()
        .into_iter()
        .filter(|row| advertises_trainer(&row.services, &row.service_data))
        .collect();
    assert_eq!(trainers.len(), 1);
    assert!(trainers[0].service_data.contains(&FTMS_SERVICE_UUID));
}

#[test]
fn heart_rate_in_service_data_only() {
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    let mut service_data = HashMap::new();
    service_data.insert(HEART_RATE_SERVICE_UUID, vec![]);
    upsert(
        &mut table,
        &props(
            "AA:BB:CC:11:22:66",
            Some("HRM600:1"),
            None,
            vec![],
            service_data,
        ),
        now,
    );
    let straps: Vec<_> = table
        .snapshot_all()
        .into_iter()
        .filter(|row| advertises_heart_rate(&row.services, &row.service_data))
        .collect();
    assert_eq!(straps.len(), 1);
}

#[test]
fn rssi_update_changes_row() {
    let mut table = AdvertisementTable::default();
    let t0 = Instant::now();
    let address = "BB:CC:DD:EE:FF:00";
    upsert(
        &mut table,
        &props(
            address,
            Some("Strap"),
            Some(-70),
            vec![HEART_RATE_SERVICE_UUID],
            HashMap::new(),
        ),
        t0,
    );
    let t1 = t0 + std::time::Duration::from_millis(500);
    upsert(
        &mut table,
        &props(
            address,
            Some("Strap"),
            Some(-52),
            vec![HEART_RATE_SERVICE_UUID],
            HashMap::new(),
        ),
        t1,
    );
    let snap = table.snapshot_all();
    assert_eq!(snap[0].rssi_dbm, Some(-52));
    assert_eq!(snap[0].last_seen, t1);
}

#[test]
fn scan_response_services_merge_on_later_upsert() {
    let mut table = AdvertisementTable::default();
    let t0 = Instant::now();
    let address = "CC:DD:EE:FF:00:11";
    upsert(
        &mut table,
        &props(address, Some("Device"), None, vec![], HashMap::new()),
        t0,
    );
    let t1 = t0 + std::time::Duration::from_millis(100);
    upsert(
        &mut table,
        &props(
            address,
            Some("Device"),
            None,
            vec![CYCLING_POWER_SERVICE_UUID],
            HashMap::new(),
        ),
        t1,
    );
    let snap = table.snapshot_all();
    assert!(snap[0].services.contains(&CYCLING_POWER_SERVICE_UUID));
    assert_eq!(snap[0].last_seen, t1);
}

#[test]
fn snapshot_sorts_by_rssi() {
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    upsert(
        &mut table,
        &props("AA:AA:AA:AA:AA:01", None, Some(-80), vec![], HashMap::new()),
        now,
    );
    upsert(
        &mut table,
        &props("AA:AA:AA:AA:AA:02", None, Some(-50), vec![], HashMap::new()),
        now,
    );
    let snap = table.snapshot_all();
    assert_eq!(snap[0].address, "AA:AA:AA:AA:AA:02");
}

#[test]
fn manufacturer_data_bytes_survive_snapshot() {
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    let mut manufacturer_data = HashMap::new();
    manufacturer_data.insert(2378u16, vec![0x03]);
    let props = PeripheralProperties {
        address: addr("AA:BB:CC:DD:EE:FF"),
        local_name: Some("Zwift Play".into()),
        rssi: Some(-50),
        services: vec![],
        service_data: HashMap::new(),
        manufacturer_data,
        ..PeripheralProperties::default()
    };
    upsert(&mut table, &props, now);
    let snap = table.snapshot_all();
    assert_eq!(snap.len(), 1);
    assert!(snap[0].manufacturer_ids.contains(&2378));
    assert_eq!(snap[0].manufacturer_data.get(&2378), Some(&vec![0x03]));
}

#[test]
fn ble_scanner_snapshot_methods() {
    let scanner = std::sync::Arc::new(BleScanner::new());
    {
        let mut table = scanner.table_for_test();
        let now = Instant::now();
        upsert(
            &mut table,
            &props(
                "DD:EE:FF:00:11:22",
                Some("Trainer"),
                Some(-40),
                vec![FTMS_SERVICE_UUID],
                HashMap::new(),
            ),
            now,
        );
        upsert(
            &mut table,
            &props(
                "DD:EE:FF:00:11:33",
                Some("Strap"),
                Some(-60),
                vec![],
                HashMap::from([(HEART_RATE_SERVICE_UUID, vec![])]),
            ),
            now,
        );
    }
    assert_eq!(scanner.snapshot_trainers().len(), 1);
    assert_eq!(scanner.snapshot_straps().len(), 1);
    assert_eq!(scanner.snapshot_advertisements().len(), 2);
}

#[test]
fn shutdown_ble_scanner_without_shared_start_is_no_op() {
    shutdown_ble_scanner();
    shutdown_ble_scanner();
}

#[test]
fn real_mac_key_is_unchanged() {
    assert_eq!(
        advertisement_device_key("C4:AB:D7:28:06:F0", "platform-uuid").as_deref(),
        Some("C4:AB:D7:28:06:F0")
    );
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    table.upsert_from_properties(
        &props(
            "C4:AB:D7:28:06:F0",
            Some("Neo 2T"),
            Some(-40),
            vec![FTMS_SERVICE_UUID],
            HashMap::new(),
        ),
        "platform-uuid",
        now,
    );
    let snap = table.snapshot_all();
    assert_eq!(snap.len(), 1);
    assert_eq!(snap[0].address, "C4:AB:D7:28:06:F0");
    assert!(advertisement_matches_query("C4:AB:D7:28:06:F0", &snap[0]));
}

#[test]
fn zero_mac_peripherals_with_different_platform_ids_stay_distinct() {
    assert_eq!(
        advertisement_device_key("00:00:00:00:00:00", "11111111-1111-1111-1111-111111111111")
            .as_deref(),
        Some("11111111-1111-1111-1111-111111111111")
    );
    let mut table = AdvertisementTable::default();
    let now = Instant::now();
    table.upsert_from_properties(
        &props(
            "00:00:00:00:00:00",
            Some("Neo"),
            Some(-40),
            vec![FTMS_SERVICE_UUID],
            HashMap::new(),
        ),
        "11111111-1111-1111-1111-111111111111",
        now,
    );
    table.upsert_from_properties(
        &props(
            "00:00:00:00:00:00",
            Some("Kickr"),
            Some(-50),
            vec![FTMS_SERVICE_UUID],
            HashMap::new(),
        ),
        "22222222-2222-2222-2222-222222222222",
        now,
    );
    let mut snap = table.snapshot_all();
    snap.sort_by(|left, right| left.address.cmp(&right.address));
    assert_eq!(snap.len(), 2);
    assert_eq!(snap[0].address, "11111111-1111-1111-1111-111111111111");
    assert_eq!(snap[0].name, "Neo");
    assert_eq!(snap[1].address, "22222222-2222-2222-2222-222222222222");
    assert_eq!(snap[1].name, "Kickr");
    assert!(advertisement_matches_query(
        "11111111-1111-1111-1111-111111111111",
        &snap[0]
    ));
    assert!(!advertisement_matches_query("00:00:00:00:00:00", &snap[0]));
}
