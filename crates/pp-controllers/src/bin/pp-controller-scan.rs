//! List nearby Zwift controllers and OpenBikeControl remotes.
//! Does not connect, pair, or write.

use std::env;
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use pp_controllers::{
    DiscoveredController, DiscoveredOpenBike, LinkState, OBC_SERVICE, spawn_ble_controllers,
    spawn_ble_openbike, spawn_mdns_openbike,
};
use pp_trainer::bluez::shutdown_ble_scanner;

fn main() -> ExitCode {
    let seconds = match parse_seconds(env::args().skip(1)) {
        Ok(seconds) => seconds,
        Err(err) => {
            if !err.is_empty() {
                eprintln!("{err}");
            }
            eprintln!("usage: pp-controller-scan [--scan-seconds N]");
            return ExitCode::from(2);
        }
    };

    if let Err(code) = scan_ble(seconds) {
        return code;
    }

    println!();
    match scan_mdns(seconds) {
        Ok(found) => {
            print_mdns(&found);
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("OpenBikeControl mDNS: {err}");
            ExitCode::from(1)
        }
    }
}

fn scan_ble(seconds: u64) -> Result<(), ExitCode> {
    let zwift = match spawn_ble_controllers() {
        Ok(link) => link,
        Err(err) => {
            eprintln!("could not start bluetooth: {err}");
            return Err(ExitCode::from(1));
        }
    };
    let obc = match spawn_ble_openbike() {
        Ok(link) => link,
        Err(err) => {
            eprintln!("OpenBikeControl: {err}");
            drop(zwift);
            shutdown_ble_scanner();
            return Err(ExitCode::from(1));
        }
    };

    let result = (|| {
        wait_ble_links(zwift.as_ref(), obc.as_ref(), seconds)?;

        let zwift_found = zwift.discovered();
        let obc_found = obc.discovered();
        print_zwift(&zwift_found);
        println!();
        print_obc(&obc_found);
        Ok(())
    })();
    drop(zwift);
    drop(obc);
    shutdown_ble_scanner();
    result
}

fn wait_ble_links(
    zwift: &dyn pp_controllers::ControllerLink,
    obc: &dyn pp_controllers::OpenBikeLink,
    seconds: u64,
) -> Result<(), ExitCode> {
    let deadline = Instant::now() + Duration::from_secs(seconds);
    while Instant::now() < deadline {
        fail_on_bad_link(zwift.state())?;
        fail_on_bad_link(obc.state())?;
        thread::sleep(Duration::from_millis(200));
    }
    fail_on_bad_link(zwift.state())?;
    fail_on_bad_link(obc.state())
}

fn fail_on_bad_link(state: LinkState) -> Result<(), ExitCode> {
    match state {
        LinkState::Failed(reason) => {
            eprintln!("bluetooth: {reason}");
            Err(ExitCode::from(1))
        }
        LinkState::Unavailable => {
            eprintln!("bluetooth: no adapter");
            Err(ExitCode::from(1))
        }
        _ => Ok(()),
    }
}

fn print_zwift(found: &[DiscoveredController]) {
    if found.is_empty() {
        println!("no controllers found");
        return;
    }
    println!("{} controllers", found.len());
    for device in found {
        let side = device.side.map_or("unspecified", |side| side.label());
        match device.rssi_dbm {
            Some(rssi) => println!(
                "{}  {rssi} dBm  {}  {}  {side}",
                device.id, device.name, device.kind
            ),
            None => println!("{}  {}  {}  {side}", device.id, device.name, device.kind),
        }
    }
}

fn print_obc(found: &[DiscoveredOpenBike]) {
    println!("OpenBikeControl");
    println!("service {OBC_SERVICE}");
    if found.is_empty() {
        println!("no OpenBikeControl remotes found");
        return;
    }
    println!("{} OpenBikeControl remotes", found.len());
    for device in found {
        match device.rssi_dbm {
            Some(rssi) => println!("{}  {rssi} dBm  {}", device.id, device.name),
            None => println!("{}  {}", device.id, device.name),
        }
    }
}

fn print_mdns(found: &[DiscoveredOpenBike]) {
    println!("OpenBikeControl mDNS");
    println!("service _openbikecontrol._tcp.local.");
    if found.is_empty() {
        println!("no OpenBikeControl mDNS remotes found");
        return;
    }
    println!("{} OpenBikeControl mDNS remotes", found.len());
    for device in found {
        println!("{}  {}", device.id, device.name);
    }
}

fn scan_mdns(seconds: u64) -> Result<Vec<DiscoveredOpenBike>, String> {
    let link = spawn_mdns_openbike()?;
    let deadline = Instant::now() + Duration::from_secs(seconds);
    while Instant::now() < deadline {
        match link.state() {
            LinkState::Failed(reason) => return Err(reason),
            LinkState::Unavailable => return Err("mDNS unavailable".to_string()),
            _ => thread::sleep(Duration::from_millis(200)),
        }
    }
    match link.state() {
        LinkState::Failed(reason) => Err(reason),
        LinkState::Unavailable => Err("mDNS unavailable".to_string()),
        _ => {
            let found = link.discovered();
            drop(link);
            Ok(found)
        }
    }
}

fn parse_seconds(args: impl Iterator<Item = String>) -> Result<u64, String> {
    let mut seconds = 8;
    let mut args = args.peekable();
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--scan-seconds" => {
                let text = args
                    .next()
                    .filter(|value| !value.starts_with("--"))
                    .ok_or_else(|| "--scan-seconds needs a value".to_string())?;
                seconds = text
                    .parse::<u64>()
                    .map_err(|_| format!("--scan-seconds {text} is not a whole number"))?;
            }
            "--help" | "-h" => return Err(String::new()),
            other => return Err(format!("unknown argument {other}")),
        }
    }
    Ok(seconds)
}
