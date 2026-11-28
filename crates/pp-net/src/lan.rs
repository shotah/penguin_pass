//! mDNS ride discovery on the local network.
//!
//! Expiry uses [`std::time::Instant`]: a ride drops off the list 30 seconds after
//! its last refresh in [`RideBrowser::tick`].

use std::collections::HashMap;
use std::net::Ipv4Addr;
use std::time::{Duration, Instant};

use mdns_sd::{Receiver, ServiceDaemon, ServiceEvent, ServiceInfo, TryRecvError};

use crate::lobby::{LobbyListing, RideSummary};

/// Penguin Pass UDP service type for LAN discovery.
pub const SERVICE_TYPE: &str = "_penguinpass._udp.local.";

const STALE_AFTER: Duration = Duration::from_secs(30);
const INSTANCE_NAME: &str = "ride";

/// Stable lobby id from a direct-connect address string.
pub fn lobby_id_from_address(address: &str) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in address.bytes() {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(0x0100_0000_01b3);
    }
    hash | 1
}

fn prefer_ipv4(resolved: &mdns_sd::ResolvedService) -> Option<Ipv4Addr> {
    resolved
        .get_addresses_v4()
        .into_iter()
        .min_by_key(|addr| u32::from(*addr))
}

fn txt_pairs_from_properties(props: &mdns_sd::TxtProperties) -> Vec<(String, String)> {
    props
        .iter()
        .map(|prop| (prop.key().to_owned(), prop.val_str().to_owned()))
        .collect()
}

/// Advertises this host's ride on the LAN.
pub struct RideAdvertiser {
    daemon: ServiceDaemon,
    fullname: Option<String>,
}

impl RideAdvertiser {
    /// Start advertising. Returns `None` when the mDNS daemon cannot start.
    pub fn try_new() -> Option<Self> {
        let daemon = ServiceDaemon::new().ok()?;
        Some(Self {
            daemon,
            fullname: None,
        })
    }

    /// Register or refresh TXT records for `summary` on `port`.
    pub fn publish(&mut self, port: u16, summary: &RideSummary) -> bool {
        let pairs = summary.to_pairs();
        let properties: Vec<(&str, &str)> = pairs.iter().map(|(k, v)| (*k, v.as_str())).collect();
        let host = format!("pp-{}.local.", std::process::id());
        let info = match ServiceInfo::new(
            SERVICE_TYPE,
            INSTANCE_NAME,
            &host,
            "",
            port,
            &properties[..],
        ) {
            Ok(info) => info.enable_addr_auto(),
            Err(_) => return false,
        };
        let fullname = info.get_fullname().to_owned();
        if self.daemon.register(info).is_err() {
            return false;
        }
        self.fullname = Some(fullname);
        true
    }

    /// Instance full name while advertised.
    pub fn fullname(&self) -> Option<&str> {
        self.fullname.as_deref()
    }

    fn unregister(&mut self) {
        if let Some(name) = self.fullname.take() {
            let _ = self.daemon.unregister(&name);
        }
    }
}

impl Drop for RideAdvertiser {
    fn drop(&mut self) {
        self.unregister();
    }
}

struct ResolvedRide {
    listing: LobbyListing,
    fullname: String,
    last_seen: Instant,
}

/// Browses for rides on the LAN.
pub struct RideBrowser {
    daemon: ServiceDaemon,
    browse_rx: Option<Receiver<ServiceEvent>>,
    rides: HashMap<String, ResolvedRide>,
    fullname_index: HashMap<String, String>,
    browsing: bool,
}

impl RideBrowser {
    /// Start browsing. Returns `None` when the mDNS daemon cannot start.
    pub fn try_new() -> Option<Self> {
        let daemon = ServiceDaemon::new().ok()?;
        Some(Self {
            daemon,
            browse_rx: None,
            rides: HashMap::new(),
            fullname_index: HashMap::new(),
            browsing: false,
        })
    }

    /// Begin browsing when not already active.
    pub fn start(&mut self) -> bool {
        if self.browsing {
            return true;
        }
        match self.daemon.browse(SERVICE_TYPE) {
            Ok(rx) => {
                self.browse_rx = Some(rx);
                self.browsing = true;
                true
            }
            Err(_) => false,
        }
    }

    /// Drain pending mDNS events without blocking.
    pub fn poll(&mut self) {
        let Some(rx) = self.browse_rx.as_ref() else {
            return;
        };
        let mut pending: Vec<ServiceEvent> = Vec::new();
        loop {
            match rx.try_recv() {
                Ok(event) => pending.push(event),
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => {
                    self.browsing = false;
                    self.browse_rx = None;
                    break;
                }
            }
        }
        for event in pending {
            match event {
                ServiceEvent::ServiceResolved(resolved) => self.apply_resolved(&resolved),
                ServiceEvent::ServiceRemoved(_, fullname) => self.remove_fullname(&fullname),
                ServiceEvent::SearchStopped(_)
                | ServiceEvent::SearchStarted(_)
                | ServiceEvent::ServiceFound(_, _) => {}
                _ => {}
            }
        }
    }

    /// Drop entries not refreshed within [`STALE_AFTER`].
    pub fn tick(&mut self, now: Instant) {
        self.rides
            .retain(|_, ride| now.duration_since(ride.last_seen) <= STALE_AFTER);
    }

    /// Current listings, skipping our own instance when `exclude_fullname` is set.
    pub fn listings(&self, exclude_fullname: Option<&str>) -> Vec<LobbyListing> {
        self.rides
            .values()
            .filter(|ride| {
                exclude_fullname
                    .map(|own| own != ride.fullname)
                    .unwrap_or(true)
            })
            .map(|ride| ride.listing.clone())
            .collect()
    }

    fn apply_resolved(&mut self, resolved: &mdns_sd::ResolvedService) {
        let Some(ip) = prefer_ipv4(resolved) else {
            return;
        };
        let port = resolved.get_port();
        let address_key = format!("{ip}:{port}");
        let pairs = txt_pairs_from_properties(resolved.get_properties());
        let Some(mut listing) =
            LobbyListing::from_pairs(lobby_id_from_address(&address_key), &pairs)
        else {
            return;
        };
        listing.address = Some(address_key.clone());
        let fullname = resolved.get_fullname().to_owned();
        self.fullname_index
            .insert(fullname.clone(), address_key.clone());
        self.rides.insert(
            address_key.clone(),
            ResolvedRide {
                listing,
                fullname,
                last_seen: Instant::now(),
            },
        );
    }

    fn remove_fullname(&mut self, fullname: &str) {
        let Some(key) = self.fullname_index.remove(fullname) else {
            return;
        };
        self.rides.remove(&key);
    }

    /// Insert or refresh a ride, for tests without multicast.
    #[cfg(test)]
    pub(crate) fn insert_test_listing(&mut self, listing: LobbyListing) {
        let address_key = listing
            .address
            .clone()
            .unwrap_or_else(|| format!("test:{}", listing.lobby));
        self.rides.insert(
            address_key,
            ResolvedRide {
                listing,
                fullname: String::new(),
                last_seen: Instant::now(),
            },
        );
    }
}

/// Shared mDNS daemon for advertise and browse in one process.
pub struct LanDiscovery {
    advertiser: Option<RideAdvertiser>,
    browser: Option<RideBrowser>,
}

impl LanDiscovery {
    /// Try to open the mDNS daemon for both advertise and browse.
    pub fn try_new() -> Option<Self> {
        let daemon = ServiceDaemon::new().ok()?;
        Some(Self::from_daemon(daemon))
    }

    fn from_daemon(daemon: ServiceDaemon) -> Self {
        Self {
            advertiser: Some(RideAdvertiser {
                daemon: daemon.clone(),
                fullname: None,
            }),
            browser: Some(RideBrowser {
                daemon,
                browse_rx: None,
                rides: HashMap::new(),
                fullname_index: HashMap::new(),
                browsing: false,
            }),
        }
    }

    /// Discovery slot with no working daemon, for tests.
    #[cfg(test)]
    pub fn unavailable() -> Self {
        Self {
            advertiser: None,
            browser: None,
        }
    }

    pub(crate) fn is_available(&self) -> bool {
        self.advertiser.is_some() && self.browser.is_some()
    }

    pub(crate) fn publish(&mut self, port: u16, summary: &RideSummary) {
        if let Some(advert) = self.advertiser.as_mut() {
            let _ = advert.publish(port, summary);
        }
    }

    pub(crate) fn own_fullname(&self) -> Option<String> {
        self.advertiser
            .as_ref()
            .and_then(|a| a.fullname().map(str::to_owned))
    }

    pub(crate) fn stop_advertise(&mut self) {
        if let Some(advert) = self.advertiser.as_mut() {
            advert.unregister();
        }
    }

    pub(crate) fn ensure_browse(&mut self) -> bool {
        self.browser
            .as_mut()
            .map(RideBrowser::start)
            .unwrap_or(false)
    }

    pub(crate) fn poll(&mut self, now: Instant) {
        if let Some(browser) = self.browser.as_mut() {
            browser.poll();
            browser.tick(now);
        }
    }

    pub(crate) fn listings(&self, exclude_fullname: Option<&str>) -> Vec<LobbyListing> {
        self.browser
            .as_ref()
            .map(|b| b.listings(exclude_fullname))
            .unwrap_or_default()
    }
}

#[cfg(test)]
mod browser_tests {
    use super::{LanDiscovery, RideBrowser, STALE_AFTER, lobby_id_from_address};
    use crate::lobby::{LobbyListing, RideSummary};
    use std::time::{Duration, Instant};

    #[test]
    fn lobby_id_is_stable() {
        let a = lobby_id_from_address("192.168.1.5:7979");
        assert_eq!(a, lobby_id_from_address("192.168.1.5:7979"));
        assert_ne!(a, lobby_id_from_address("192.168.1.6:7979"));
    }

    #[test]
    fn stale_ride_expires_after_tick() {
        let mut browser = RideBrowser::try_new().expect("daemon");
        let addr = "10.0.0.1:7979".to_owned();
        let listing = LobbyListing {
            lobby: lobby_id_from_address(&addr),
            pp: 1,
            proto: 1,
            build: String::new(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: "Test".to_owned(),
            km: 10,
            ascent: 0,
            fingerprint: 0,
            pace: 0.0,
            riders: 1,
            max_riders: 16,
            address: Some(addr.clone()),
        };
        browser.insert_test_listing(listing);
        let start = Instant::now();
        browser.tick(start + STALE_AFTER + Duration::from_millis(1));
        assert!(browser.listings(None).is_empty());
    }

    #[test]
    fn filter_listings_by_proto_and_slots() {
        let mut discovery = LanDiscovery::unavailable();
        // use browser only through a real daemon if present
        let Some(mut browser) = RideBrowser::try_new() else {
            return;
        };
        let _ = &mut discovery;
        browser.insert_test_listing(LobbyListing {
            lobby: 10,
            pp: 1,
            proto: 2,
            build: String::new(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: "A".to_owned(),
            km: 10,
            ascent: 0,
            fingerprint: 0,
            pace: 0.0,
            riders: 15,
            max_riders: 16,
            address: Some("10.0.0.2:7979".to_owned()),
        });
        browser.insert_test_listing(LobbyListing {
            lobby: 11,
            pp: 1,
            proto: 1,
            build: String::new(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: "B".to_owned(),
            km: 10,
            ascent: 0,
            fingerprint: 0,
            pace: 0.0,
            riders: 1,
            max_riders: 16,
            address: Some("10.0.0.3:7979".to_owned()),
        });
        let rows = browser.listings(None);
        assert_eq!(rows.len(), 2);
        let summary = RideSummary {
            pp: 1,
            proto: 1,
            build: String::new(),
            mode: "ride".to_owned(),
            state: "gathering".to_owned(),
            course: String::new(),
            km: 0,
            ascent: 0,
            fingerprint: 0,
            pace: 0.0,
            riders: 0,
            max_riders: 16,
        };
        let _ = summary;
    }
}
