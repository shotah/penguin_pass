//! In-memory renet pipe with scripted delay, loss, and reordering.
//!
//! Nothing here binds a socket. Each client repeats a connect announcement
//! until the host has called [`renet::RenetServer::add_connection`] for that
//! generation. The announcement is not a ride packet: it is not delayed,
//! dropped, or reordered. Ride packets are sent only after the client has
//! been admitted, and those packets use [`Faults`].
//!
//! [`MemoryNet::open_client_as`] bumps a generation. The host drops any
//! packets still queued for that id and resets the renet connection, so
//! sequence numbers start clean. That is how a test presents the same
//! [`renet::ClientId`] again.

use std::collections::{HashMap, VecDeque};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Duration;

use renet::{ClientId, RenetClient, RenetServer};

use crate::io::{ClientIo, HostIo};

/// How long a reordered packet may wait alone before it is released in order.
///
/// Two states flushed 100 ms apart still swap. A trailing packet is not stuck
/// for the rest of the ride.
const REORDER_HOLD: Duration = Duration::from_millis(250);

/// xorshift64 seed substituted when [`Faults::seed`] is 0, so the generator
/// does not stick at zero.
const NONZERO_SEED: u64 = 0x9E37_79B9_7F4A_7C15;

/// Scripted faults for [`MemoryNet`].
///
/// `loss_per_mille` of 0, `delay` of zero, and `reorder` false is reliable
/// and immediate: a packet queued on one `tick` is delivered on the peer's
/// next `tick`.
///
/// Loss draws a deterministic xorshift64 (Marsaglia): `x ^= x << 13`,
/// `x ^= x >> 7`, `x ^= x << 17`. The packet is dropped when
/// `x % 1000 < loss_per_mille`. The draw happens once, as the packet enters
/// the pipe. `loss_per_mille` of 0 does not draw. Values of 1000 and above
/// drop every packet. Seed 0 is replaced with `0x9E37_79B9_7F4A_7C15`.
///
/// Reorder keeps one packet per direction. The next packet is queued first
/// and the held packet second, so the pair arrives swapped. A held packet
/// with no partner is released after `delay + 250 ms` of the receiver's
/// ticked time.
///
/// Delay holds a packet until the receiver's pumped time has advanced by
/// `delay` from the moment the packet was queued.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Faults {
    /// One-way hold on the receiver's ticked clock.
    pub delay: Duration,
    /// Drops per thousand packets. `0` keeps every packet. `500` is half.
    pub loss_per_mille: u16,
    /// Swap each packet with the next one on that direction.
    pub reorder: bool,
    /// Seed for the loss generator. `0` is replaced so the stream is not stuck.
    pub seed: u64,
}

impl Faults {
    /// No delay, no loss, no reordering.
    pub fn reliable() -> Self {
        Self {
            delay: Duration::ZERO,
            loss_per_mille: 0,
            reorder: false,
            seed: 1,
        }
    }
}

impl Default for Faults {
    fn default() -> Self {
        Self::reliable()
    }
}

#[derive(Debug)]
struct Due {
    at: Duration,
    bytes: Vec<u8>,
}

#[derive(Debug)]
struct Held {
    since: Duration,
    bytes: Vec<u8>,
}

#[derive(Debug, Default)]
struct ClientLane {
    elapsed: Duration,
    queue: VecDeque<Due>,
    hold: Option<Held>,
}

#[derive(Debug)]
struct HostDue {
    at: Duration,
    from: ClientId,
    bytes: Vec<u8>,
}

#[derive(Debug)]
struct HostHeld {
    since: Duration,
    from: ClientId,
    bytes: Vec<u8>,
}

#[derive(Debug, Default)]
struct HostLane {
    elapsed: Duration,
    queue: VecDeque<HostDue>,
    hold: Option<HostHeld>,
}

struct Shared {
    faults: Faults,
    rng: u64,
    next_id: u64,
    generation: HashMap<ClientId, u64>,
    admitted: HashMap<ClientId, u64>,
    announce: HashMap<ClientId, u64>,
    host_alive: bool,
    host_ios: usize,
    to_host: HostLane,
    to_client: HashMap<ClientId, ClientLane>,
}

/// Shared pipe. Clone is cheap; every handle points at the same queues.
#[derive(Clone)]
pub struct MemoryNet {
    shared: Arc<Mutex<Shared>>,
}

impl MemoryNet {
    /// Build a pipe. `faults.seed` of 0 is replaced before the first draw.
    pub fn new(faults: Faults) -> Self {
        Self {
            shared: Arc::new(Mutex::new(Shared {
                rng: nonzero(faults.seed),
                faults,
                next_id: 0,
                generation: HashMap::new(),
                admitted: HashMap::new(),
                announce: HashMap::new(),
                host_alive: false,
                host_ios: 0,
                to_host: HostLane::default(),
                to_client: HashMap::new(),
            })),
        }
    }

    /// Replace the script. A different seed reseeds the loss generator.
    pub fn set_faults(&self, faults: Faults) {
        let mut shared = lock(&self.shared);
        if faults.seed != shared.faults.seed {
            shared.rng = nonzero(faults.seed);
        }
        shared.faults = faults;
    }

    /// Host side of the pipe. Dropping the last host handle marks the host gone.
    pub fn host_io(&self) -> Box<dyn HostIo> {
        {
            let mut shared = lock(&self.shared);
            shared.host_ios = shared.host_ios.saturating_add(1);
            shared.host_alive = true;
        }
        Box::new(MemoryHost {
            shared: Arc::clone(&self.shared),
        })
    }

    /// Open a client. The id is non-zero and increases from 1.
    pub fn open_client(&self) -> (ClientId, Box<dyn ClientIo>) {
        let mut shared = lock(&self.shared);
        shared.next_id = shared.next_id.wrapping_add(1);
        if shared.next_id == 0 {
            shared.next_id = 1;
        }
        let id = shared.next_id;
        let generation = bump_generation(&mut shared.generation, id);
        (
            id,
            Box::new(MemoryClient {
                shared: Arc::clone(&self.shared),
                id,
                generation,
            }),
        )
    }

    /// Open a client that presents `id` again.
    ///
    /// The generation increases, so the host resets that renet connection
    /// before the new packets. `id` must be non-zero; `0` is the host's peer
    /// id and is not a client.
    pub fn open_client_as(&self, id: ClientId) -> Box<dyn ClientIo> {
        assert!(id != 0, "client id 0 is reserved for the host");
        let mut shared = lock(&self.shared);
        let generation = bump_generation(&mut shared.generation, id);
        Box::new(MemoryClient {
            shared: Arc::clone(&self.shared),
            id,
            generation,
        })
    }
}

fn bump_generation(map: &mut HashMap<ClientId, u64>, id: ClientId) -> u64 {
    let slot = map.entry(id).or_insert(0);
    *slot = slot.wrapping_add(1);
    if *slot == 0 {
        *slot = 1;
    }
    *slot
}

fn nonzero(seed: u64) -> u64 {
    if seed == 0 { NONZERO_SEED } else { seed }
}

/// Marsaglia xorshift64. The stored state is never zero.
fn xorshift(state: &mut u64) -> u64 {
    let mut x = *state;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    if x == 0 {
        x = NONZERO_SEED;
    }
    *state = x;
    x
}

impl Shared {
    fn dropped(&mut self) -> bool {
        if self.faults.loss_per_mille == 0 {
            return false;
        }
        if self.faults.loss_per_mille >= 1_000 {
            return true;
        }
        let draw = xorshift(&mut self.rng);
        draw % 1_000 < u64::from(self.faults.loss_per_mille)
    }

    fn purge_client(&mut self, id: ClientId) {
        self.to_host.queue.retain(|packet| packet.from != id);
        if self
            .to_host
            .hold
            .as_ref()
            .is_some_and(|held| held.from == id)
        {
            self.to_host.hold = None;
        }
        self.to_client.remove(&id);
    }
}

fn enqueue_client(lane: &mut ClientLane, delay: Duration, reorder: bool, bytes: Vec<u8>) {
    let at = lane.elapsed.saturating_add(delay);
    if !reorder {
        lane.queue.push_back(Due { at, bytes });
        return;
    }
    if let Some(prev) = lane.hold.take() {
        lane.queue.push_back(Due { at, bytes });
        lane.queue.push_back(Due {
            at,
            bytes: prev.bytes,
        });
    } else {
        lane.hold = Some(Held {
            since: lane.elapsed,
            bytes,
        });
    }
}

fn enqueue_host(
    lane: &mut HostLane,
    delay: Duration,
    reorder: bool,
    from: ClientId,
    bytes: Vec<u8>,
) {
    let at = lane.elapsed.saturating_add(delay);
    if !reorder {
        lane.queue.push_back(HostDue { at, from, bytes });
        return;
    }
    if let Some(prev) = lane.hold.take() {
        lane.queue.push_back(HostDue { at, from, bytes });
        lane.queue.push_back(HostDue {
            at,
            from: prev.from,
            bytes: prev.bytes,
        });
    } else {
        lane.hold = Some(HostHeld {
            since: lane.elapsed,
            from,
            bytes,
        });
    }
}

fn release_client_hold(lane: &mut ClientLane, delay: Duration) {
    let limit = delay.saturating_add(REORDER_HOLD);
    let expired = lane
        .hold
        .as_ref()
        .is_some_and(|held| lane.elapsed.saturating_sub(held.since) >= limit);
    if !expired {
        return;
    }
    if let Some(held) = lane.hold.take() {
        lane.queue.push_back(Due {
            at: lane.elapsed,
            bytes: held.bytes,
        });
    }
}

fn release_host_hold(lane: &mut HostLane, delay: Duration) {
    let limit = delay.saturating_add(REORDER_HOLD);
    let expired = lane
        .hold
        .as_ref()
        .is_some_and(|held| lane.elapsed.saturating_sub(held.since) >= limit);
    if !expired {
        return;
    }
    if let Some(held) = lane.hold.take() {
        lane.queue.push_back(HostDue {
            at: lane.elapsed,
            from: held.from,
            bytes: held.bytes,
        });
    }
}

struct MemoryHost {
    shared: Arc<Mutex<Shared>>,
}

impl HostIo for MemoryHost {
    fn pump(&mut self, server: &mut RenetServer, dt: Duration) {
        let (resets, incoming) = {
            let mut shared = lock(&self.shared);
            shared.to_host.elapsed = shared.to_host.elapsed.saturating_add(dt);
            let announces: Vec<(ClientId, u64)> = shared.announce.drain().collect();
            let mut resets = Vec::new();
            for (id, generation) in announces {
                if shared.admitted.get(&id) == Some(&generation) {
                    continue;
                }
                shared.purge_client(id);
                shared.admitted.insert(id, generation);
                resets.push(id);
            }
            let delay = shared.faults.delay;
            release_host_hold(&mut shared.to_host, delay);
            let mut incoming = Vec::new();
            loop {
                let ready = shared
                    .to_host
                    .queue
                    .front()
                    .is_some_and(|packet| packet.at <= shared.to_host.elapsed);
                if !ready {
                    break;
                }
                if let Some(packet) = shared.to_host.queue.pop_front() {
                    incoming.push((packet.from, packet.bytes));
                }
            }
            (resets, incoming)
        };

        for id in resets {
            server.remove_connection(id);
            server.add_connection(id);
        }
        for (id, bytes) in incoming {
            if !server.is_connected(id) {
                server.add_connection(id);
            }
            let _ = server.process_packet_from(&bytes, id);
        }

        let mut outgoing = Vec::new();
        for id in server.clients_id() {
            if let Ok(packets) = server.get_packets_to_send(id)
                && !packets.is_empty()
            {
                outgoing.push((id, packets));
            }
        }
        if outgoing.is_empty() {
            return;
        }

        let mut shared = lock(&self.shared);
        for (id, packets) in outgoing {
            for packet in packets {
                if packet.is_empty() || shared.dropped() {
                    continue;
                }
                let delay = shared.faults.delay;
                let reorder = shared.faults.reorder;
                let lane = shared.to_client.entry(id).or_default();
                enqueue_client(lane, delay, reorder, packet);
            }
        }
    }
}

impl Drop for MemoryHost {
    fn drop(&mut self) {
        let mut shared = lock(&self.shared);
        shared.host_ios = shared.host_ios.saturating_sub(1);
        if shared.host_ios == 0 {
            shared.host_alive = false;
        }
    }
}

struct MemoryClient {
    shared: Arc<Mutex<Shared>>,
    id: ClientId,
    generation: u64,
}

impl ClientIo for MemoryClient {
    fn pump(&mut self, client: &mut RenetClient, dt: Duration) {
        let (alive, admitted, incoming) = {
            let mut shared = lock(&self.shared);
            let alive = shared.host_alive;
            let admitted = shared.admitted.get(&self.id) == Some(&self.generation);
            if !admitted {
                shared.announce.insert(self.id, self.generation);
            }
            let delay = shared.faults.delay;
            let lane = shared.to_client.entry(self.id).or_default();
            lane.elapsed = lane.elapsed.saturating_add(dt);
            release_client_hold(lane, delay);
            let mut incoming = Vec::new();
            loop {
                let ready = lane
                    .queue
                    .front()
                    .is_some_and(|packet| packet.at <= lane.elapsed);
                if !ready {
                    break;
                }
                if let Some(packet) = lane.queue.pop_front() {
                    incoming.push(packet.bytes);
                }
            }
            (alive, admitted, incoming)
        };

        if !alive && !client.is_disconnected() {
            client.disconnect_due_to_transport();
        }
        if admitted {
            client.set_connected();
        }
        for packet in incoming {
            client.process_packet(&packet);
        }
        if !admitted || client.is_disconnected() {
            return;
        }

        let packets = client.get_packets_to_send();
        if packets.is_empty() {
            return;
        }
        let mut shared = lock(&self.shared);
        for packet in packets {
            if packet.is_empty() || shared.dropped() {
                continue;
            }
            let delay = shared.faults.delay;
            let reorder = shared.faults.reorder;
            enqueue_host(&mut shared.to_host, delay, reorder, self.id, packet);
        }
    }
}

fn lock(shared: &Mutex<Shared>) -> MutexGuard<'_, Shared> {
    shared.lock().unwrap_or_else(|poison| poison.into_inner())
}
