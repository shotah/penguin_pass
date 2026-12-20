//! List nearby Zwift controllers and OpenBikeControl remotes.
//! Does not connect, pair, or write.

use std::env;
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use btleplug::api::{Central, Manager as _, Peripheral as _, ScanFilter};
use btleplug::platform::Manager;
use pp_controllers::{
    DiscoveredController, DiscoveredOpenBike, LinkState, OBC_SERVICE, spawn_ble_controllers,
    spawn_mdns_openbike,
};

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

    let link = match spawn_ble_controllers() {
        Ok(link) => link,
        Err(err) => {
            eprintln!("could not start bluetooth: {err}");
            return ExitCode::from(1);
        }
    };

    let deadline = Instant::now() + Duration::from_secs(seconds);
    while Instant::now() < deadline {
        match link.state() {
            LinkState::Failed(reason) => {
                eprintln!("bluetooth: {reason}");
                return ExitCode::from(1);
            }
            LinkState::Unavailable => {
                eprintln!("bluetooth: no adapter");
                return ExitCode::from(1);
            }
            _ => thread::sleep(Duration::from_millis(200)),
        }
    }
    match link.state() {
        LinkState::Failed(reason) => {
            eprintln!("bluetooth: {reason}");
            return ExitCode::from(1);
        }
        LinkState::Unavailable => {
            eprintln!("bluetooth: no adapter");
            return ExitCode::from(1);
        }
        _ => {}
    }

    let found = link.discovered();
    drop(link);
    print_zwift(&found);

    println!();
    match scan_obc(seconds) {
        Ok(obc) => print_obc(&obc),
        Err(err) => {
            eprintln!("OpenBikeControl: {err}");
            return ExitCode::from(1);
        }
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

fn print_obc(found: &[ObcAdvert]) {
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

struct ObcAdvert {
    id: String,
    name: String,
    rssi_dbm: Option<i16>,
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

fn scan_obc(seconds: u64) -> Result<Vec<ObcAdvert>, String> {
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .thread_name("pp-controller-scan-obc")
        .build()
        .map_err(|err| err.to_string())?;
    runtime.block_on(scan_obc_async(seconds))
}

async fn scan_obc_async(seconds: u64) -> Result<Vec<ObcAdvert>, String> {
    let manager = Manager::new().await.map_err(|err| err.to_string())?;
    let mut adapters = manager.adapters().await.map_err(|err| err.to_string())?;
    let adapter = adapters
        .pop()
        .ok_or_else(|| "no bluetooth adapter".to_string())?;
    // Scan everything, then keep peripherals that advertised OBC_SERVICE.
    adapter
        .start_scan(ScanFilter::default())
        .await
        .map_err(|err| err.to_string())?;
    tokio::time::sleep(Duration::from_secs(seconds)).await;
    let peripherals = adapter.peripherals().await.map_err(|err| err.to_string())?;
    let mut found = Vec::new();
    for peripheral in peripherals {
        let Ok(Some(props)) = peripheral.properties().await else {
            continue;
        };
        if !advertises_obc(&props) {
            continue;
        }
        let id = props.address.to_string();
        found.push(ObcAdvert {
            name: device_name(&props, &id),
            id,
            rssi_dbm: props.rssi,
        });
    }
    found.sort_by(|left, right| {
        let rssi = right
            .rssi_dbm
            .unwrap_or(i16::MIN)
            .cmp(&left.rssi_dbm.unwrap_or(i16::MIN));
        rssi.then_with(|| left.id.cmp(&right.id))
    });
    let _ = adapter.stop_scan().await;
    Ok(found)
}

fn advertises_obc(props: &btleplug::api::PeripheralProperties) -> bool {
    props.services.contains(&OBC_SERVICE) || props.service_data.contains_key(&OBC_SERVICE)
}

fn device_name(props: &btleplug::api::PeripheralProperties, id: &str) -> String {
    props
        .local_name
        .clone()
        .filter(|name| !name.is_empty())
        .or_else(|| {
            props
                .advertisement_name
                .clone()
                .filter(|name| !name.is_empty())
        })
        .unwrap_or_else(|| id.to_string())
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
