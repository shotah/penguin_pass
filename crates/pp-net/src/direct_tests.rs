//! Direct UDP transport and lobby tests. Loopback only.

use crate::{
    ClientRoom, CourseOffer, CoursePayload, DirectLobby, Hello, HostRoom, Lobby, LobbyEvent,
    LocalIdentity, RoomEvent, Rules, Visibility, direct_host, direct_join,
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

fn course() -> CoursePayload {
    CoursePayload {
        offer: CourseOffer::PenguinPass,
        reversed: false,
        route_json: "{}".to_owned(),
        fingerprint: 0xccb3_998f_bd11_8f27,
        label: "Penguin Pass".to_owned(),
    }
}

fn motion(clock_ms: u32, distance_m: f64) -> crate::RiderState {
    crate::RiderState::from_quantities(crate::RiderQuantities {
        seq: 1,
        clock_ms,
        distance_m,
        speed_mps: 5.0,
        power_w: 150.0,
        cadence_rpm: 90.0,
        heart_bpm: 0.0,
        slot: 2.0,
        flags: crate::RiderFlags::default(),
    })
}

fn step(host: &mut HostRoom, client: &mut ClientRoom, dt: f64) {
    host.tick(dt);
    client.tick(dt);
    std::thread::sleep(std::time::Duration::from_millis(1));
}

fn spin(host: &mut HostRoom, clients: &mut [ClientRoom], seconds: f64) {
    let step = 0.05_f64;
    let mut t = 0.0;
    while t + 1e-9 < seconds {
        let dt = step.min(seconds - t);
        host.tick(dt);
        for client in clients.iter_mut() {
            client.tick(dt);
        }
        t += dt;
        std::thread::sleep(std::time::Duration::from_millis(1));
    }
}

fn remote_distance(client: &ClientRoom, rider_id: u8) -> Option<f64> {
    client
        .remotes()
        .into_iter()
        .find(|view| view.rider_id == rider_id)
        .map(|view| view.distance_m)
}

#[test]
fn direct_host_and_client_exchange_states() {
    let (host_io, addr) = direct_host(0).expect("host");
    let client_io = direct_join(addr).expect("join");
    let mut host = HostRoom::new(Rules::ride(), course(), identity("Host"), host_io);
    let mut client = ClientRoom::connect(client_io, hello("Ada"));
    for _ in 0..400 {
        step(&mut host, &mut client, 0.05);
        if client.rider_id().is_some() {
            break;
        }
    }
    assert_eq!(client.rider_id(), Some(2));

    host.submit(motion(0, 12.0));
    client.submit(motion(0, 8.0));
    spin(&mut host, std::slice::from_mut(&mut client), 0.5);

    let client_id = client.rider_id().unwrap();
    assert!(remote_distance(&client, 1).is_some());
    assert!(host.remotes().iter().any(|view| view.rider_id == client_id));

    client.bye();
    spin(&mut host, std::slice::from_mut(&mut client), 0.6);
    assert!(
        host.roster()
            .iter()
            .all(|rider| rider.rider_id != client_id)
    );
}

#[test]
fn two_clients_in_one_process_get_distinct_rider_ids() {
    let (host_io, addr) = direct_host(0).expect("host");
    let mut host = HostRoom::new(Rules::ride(), course(), identity("Host"), host_io);
    let mut clients = [
        ClientRoom::connect(direct_join(addr).expect("join a"), hello("A")),
        ClientRoom::connect(direct_join(addr).expect("join b"), hello("B")),
    ];
    spin(&mut host, &mut clients, 2.0);
    let a = clients[0].rider_id().expect("a joined");
    let b = clients[1].rider_id().expect("b joined");
    assert_ne!(a, b);
}

#[test]
fn host_io_drop_marks_host_gone() {
    let (host_io, addr) = direct_host(0).expect("host");
    let client_io = direct_join(addr).expect("join");
    let mut host = HostRoom::new(Rules::ride(), course(), identity("Host"), host_io);
    let mut client = ClientRoom::connect(client_io, hello("Ada"));
    spin(&mut host, std::slice::from_mut(&mut client), 1.0);
    assert!(client.rider_id().is_some());
    host.close();
    let mut seen = false;
    for _ in 0..1500 {
        client.tick(0.25);
        seen |= client
            .events()
            .iter()
            .any(|event| matches!(event, RoomEvent::HostGone));
        if seen {
            break;
        }
    }
    assert!(seen, "client should report host gone after netcode timeout");
}

#[test]
fn direct_lobby_host_join_and_failures() {
    let mut host_lobby = DirectLobby::new(0);
    host_lobby.host(&Rules::ride(), Visibility::Friends);
    assert!(matches!(host_lobby.poll().as_slice(), [LobbyEvent::Joined]));
    let first = host_lobby.take_host_io();
    assert!(first.is_some());
    assert!(host_lobby.take_host_io().is_none());

    let (io, addr) = direct_host(0).expect("bind");
    drop(io);
    let port = addr.port();

    let mut client_lobby = DirectLobby::new(0);
    client_lobby.join(crate::JoinTarget::Address(format!("127.0.0.1:{port}")));
    let events = client_lobby.poll();
    assert!(events.iter().any(|e| matches!(e, LobbyEvent::Joined)));
    assert!(client_lobby.take_client_io().is_some());
    assert!(client_lobby.take_client_io().is_none());

    let mut bad = DirectLobby::new(0);
    bad.join(crate::JoinTarget::Address("not-an-address".into()));
    assert!(
        bad.poll()
            .iter()
            .any(|e| matches!(e, LobbyEvent::Failed(_)))
    );

    let clash_port = 39_879_u16;
    let mut clash = DirectLobby::new(clash_port);
    let held = direct_host(clash_port).expect("hold port");
    clash.host(&Rules::ride(), Visibility::Open);
    assert!(
        clash
            .poll()
            .iter()
            .any(|e| matches!(e, LobbyEvent::Failed(_)))
    );
    drop(held);
}
