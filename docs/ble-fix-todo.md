# BLE discovery and connect fix

Penguin Pass was slow and unreliable at first-time Bluetooth discovery on
this Steam Deck. Zwift’s pairing screen stays in discovery and paints new
advertisements as they arrive. The game used to open several BlueZ sessions
on one adapter, and a trainer connect stopped discovery for the adapter.

## Status

**B1–B6 landed** in code and standing docs ([bluetooth.md](bluetooth.md)
is the discovery and connect spec). **B7** remains a manual hardware check
on the Deck; agents do not open BlueZ.

This page is the work history. The standing behaviour lives in
[bluetooth.md](bluetooth.md), [session.md](session.md),
[controllers.md](controllers.md), and the other pages named below.
Historical notes below describe the old split-scan path so later work does
not restore separate scanners or `stop_scan` on connect.

## What is broken

The Deck has one Bluetooth adapter. The game currently treats it as
several scanners:

| Link | Scan owner | Filter | Connect |
| --- | --- | --- | --- |
| Trainer | [`ble.rs`](../crates/pp-trainer/src/ble.rs) | empty, then software-filter FTMS / Cycling Power / FE-C | `stop_scan`, then `resolve`, then connect |
| Heart-rate strap | [`heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs) | Heart Rate Service `0x180D` | resolve while scanning, then `stop_scan`, then connect |
| Zwift controllers | [`pp-controllers/src/ble.rs`](../crates/pp-controllers/src/ble.rs) | empty | own BlueZ session |
| OpenBikeControl BLE | [`obc_ble.rs`](../crates/pp-controllers/src/obc_ble.rs) | empty, then software-filter the OBC service | own BlueZ session |

BlueZ merges discovery filters and shares one adapter scan. When the
trainer connect path calls `stop_scan`, discovery can stop for every
session. The HRM 600 uses a random address. BlueZ drops random-address
devices when discovery stops, so the strap vanishes from the cache.

Other failures already seen on this machine:

- First-time discovery of a worn, open-mode HRM 600 can miss an
  eight-second scan that still sees the fridge, microwave, and dryer.
- Remembered reconnect used to call `connect` before the strap was in
  the cache, then fail with `no heart-rate strap matches`.
- **Try again** used to drop the heart BlueZ session and open a new one,
  which knocked the trainer off with `Remote peer disconnected`.
- Opening two D-Bus connections at the same instant can drop one of
  them. Setup is already serialized; the scans after that still fight.
- `./x scan` starts both a trainer scan and a strap scan, so the
  diagnostic tool has the same split.

The pairing screens themselves are not the main delay. The Heart rate
page already redraws while it is open. **Try again** already rescans on
the existing heart link. Remembered straps already wait until they
appear, matching address or saved name.

## Target

One scanner. One live advertisement table. Separate connections.

The scanner owns discovery for the process. It keeps a table of:

- Bluetooth address
- advertised name
- RSSI
- service UUIDs, including UUIDs that arrive in the scan response
- last-seen time

Trainer, heart-rate, and controller code read that table and filter in
software. Each connection still has its own GATT session, its own
reconnect backoff, and its own drop. A dropped strap must not take the
trainer with it. A dropped controller must not take the trainer or the
strap with it.

After the links read the shared table, the old per-link discovery loops
are dead code. Delete them. Do not leave a second `start_scan`,
`refresh_discovered`, or `note_event` beside the scanner.

Discovery stays on while any needed device is still missing. Connect
from the live table while discovery is running. Stop discovery only
after every needed device is connected, or if a connect actually fails
because the adapter cannot scan and connect at once. If that happens,
finish the connect, then start discovery again immediately.

Remembered devices reconnect by saved address or saved name. The HRM 600
can return on a new random address; `HRM600:672582` still identifies it.
If the device is not advertising yet, keep looking.

## What stays

- Frame loop never waits on Bluetooth.
- Trainer GATT choice after connect: FTMS, FE-C, Cycling Power only.
- Heart-rate link stays read-only. The only write is enabling
  notifications on Heart Rate Measurement (`0x2A37`).
- Trainer, heart-rate, and controller GATT sessions stay separate.
  Sharing discovery does not merge those links. [AGENTS.md](../AGENTS.md)
  rule 13 still forbids merging the Bluetooth *sessions* that own a
  connection. The scanner is discovery only.
- Tests still use `--no-bluetooth` and `--fake-trainer`. No test opens
  BlueZ.
- Fake trainer and fake strap paths stay in-process.
- `pp-scan` and `./x controllers` stay the hardware diagnostic tools.
- Settings keys stay `last_trainer_id`, `heart_rate_id`, and
  `heart_rate_name`.

## Stale claims in the standing docs

These sentences describe the path this work replaces. Each code slice
rewrites the matching page in the same change. A later agent that reads
only the standing docs must not restore a per-link scan or a
`stop_scan` before connect.

### [bluetooth.md](bluetooth.md)

- “A background thread owns the BlueZ connection.” After the fix, one
  scanner owns discovery. Each GATT link still has its own thread.
- “The strap scan is a separate BlueZ session from the trainer scan.”
- “The heart thread resolves the peripheral while discovery is still
  running and only stops scanning once the strap is in the BlueZ cache.”
- “If another session stops discovery, the heart link calls `start_scan`
  again while it is still looking.”
- “The strap has its own thread and its own BlueZ session. The trainer
  keeps its session. … after that the scans run together. BlueZ merges
  discovery filters.”
- “The scan drops its D-Bus event stream and waits briefly before the
  adapter is dropped.” Shutdown order stays; the scanner owns that
  shutdown, not each link.

Keep the trainer GATT table, FE-C frames, log lines, heart-rate formats,
**Try again**, and **Forget this strap**. Rewrite only discovery,
connect, and session ownership.

### [session.md](session.md)

- “The session starts on the simulated rider and does not open Bluetooth
  until `start_scan`, `connect`, or `auto_connect`.” The session still
  does not open Bluetooth until those calls. After the fix, those calls
  start or join the shared scanner.
- “`start_scan` builds the trainer through the factory. The real factory
  is `BleTrainer::spawn_with`.”
- “`auto_connect` scans and connects to `last_trainer_id` when that
  address or name shows up in the scan.”
- Heart-rate paragraph: `discovered()`, `retry_heart_rate` on the
  existing link, and “does not drop the BlueZ session” stay true. Add
  that strap `discovered()` reads the shared table, and that **Try
  again** asks the scanner to keep discovering rather than opening a
  second scan.
- “`search_again` drops the current scan and starts a new one.” After
  the fix, search again asks the shared scanner to keep or restart
  discovery. It does not drop the trainer GATT session.

### [controllers.md](controllers.md)

- “`pp-controllers` discovers those controllers over Bluetooth LE.”
- “`spawn_ble_controllers` scans and does not connect.”
- “The scan keeps going until the handle is dropped.”
- OpenBikeControl: “The frame loop starts both links with
  `spawn_ble_openbike` and `spawn_mdns_openbike`.” BLE discovery reads
  the shared table. mDNS stays a separate browse.
- Shutdown: “The scan path drops the adapter event stream, waits, then
  stops the scan.” After the fix, controller links drop their GATT
  handles. The scanner owns discovery shutdown.

Keep protocol, button maps, and the OpenBikeControl section.

### [trainers.md](trainers.md)

- Scan-list sentences can stay: a device is listed as a trainer only
  when it advertises FTMS, Cycling Power, or FE-C. Add that the list is
  a software filter on the shared advertisement table, not a BlueZ scan
  filter.

### [ui.md](ui.md)

- “Try again restarts the strap scan.” After the fix, Try again asks
  the shared scanner to keep discovering and leaves the trainer
  connected. The row labels and layout stay.

### [play.md](play.md)

- Auto-connect on launch can stay. Add that a remembered strap
  reconnects from the same shared discovery, including after a random
  address change.
- `--no-bluetooth` and `--fake-trainer` still open no radio.

### [openbikecontrol-implementation.md](openbikecontrol-implementation.md)

- “BlueZ already runs three scans at once when the rider asks: trainer,
  heart-rate strap, and Zwift controllers. OpenBikeControl BLE is a
  fourth scan of the same adapter.”
- “The Zwift scanner today uses an empty `ScanFilter`… The
  OpenBikeControl scanner can use a filter of the 128-bit service UUID.”
- “Trainer scan stays on Fitness Machine, Cycling Power, and FE-C.
  Controller scan stays on the OpenBikeControl service.”
- Risk rows that say four scans can starve advertisements, and that
  scan policy changes only after a miss. After this work the miss is
  already measured. Replace those rows with the shared-scanner rule.

Keep protocol, mapping, and the remaining hardware-ride notes.

### [AGENTS.md](../AGENTS.md)

- Hardware table: heart-rate strap and trainer rows still point at
  `bluetooth.md`. Add the shared scanner module once B2 names the file.
- Rule 13: keep “do not merge the trainer, heart-rate, and controller
  Bluetooth sessions.” Clarify that those sessions are the GATT links.
  Discovery is one scanner.
- Crate comments in [`pp-trainer/src/lib.rs`](../crates/pp-trainer/src/lib.rs)
  and [`pp-controllers/src/lib.rs`](../crates/pp-controllers/src/lib.rs)
  currently say each link scans. Update those comments with the code
  that stops each link from starting its own scan.

### Other pages

- [README.md](../README.md): update only if the player-facing trainer or
  strap summary changes. `./x scan` as a hardware report stays.
- [roadmap.md](roadmap.md) and [trainer-trace-plan.md](trainer-trace-plan.md):
  first real strap ride is confirmed on a Garmin HRM600, including heart
  rate on the Strava upload.
- [CONTRIBUTING.md](../CONTRIBUTING.md): `./x scan` and “no real
  Bluetooth in automated tests” stay. Change the scan sentence only if
  `./x scan` output changes.

## Standing rules the docs must keep

After the fix, the standing docs state these rules in plain sentences.
A later change that needs Bluetooth discovery follows them.

1. One process-wide scanner owns BlueZ discovery. Trainer, heart-rate,
   Zwift, and OpenBikeControl BLE links do not call `start_scan` or
   `stop_scan`.
2. Discovery is unfiltered. Trainer, strap, and controller lists are
   software filters on the advertisement table. A UUID-only BlueZ filter
   hides the Neo 2T and can hide a service that arrives only in the scan
   response.
3. Connect while discovery is running. Resolve from the live table.
   Do not call `stop_scan` before connect.
4. Discovery stays on while any needed device is still missing. If a
   connect fails because the adapter cannot scan and connect at once,
   finish the connect, then start discovery again immediately. Record
   that fallback in [bluetooth.md](bluetooth.md) if it is required on
   this Deck.
5. GATT connections stay separate. A strap drop does not touch the
   trainer. A controller drop does not touch the trainer or the strap.
   **Try again** does not drop the trainer.
6. Remembered reconnect waits until the device appears. Match saved
   address or saved name. Update `heart_rate_id` when the name matches
   and the random address changed.
7. The frame loop never waits on Bluetooth. Tests never open BlueZ.
8. Shutdown still drops the event stream, waits, then stops scan, then
   drops the adapter. The scanner owns that order.
9. Discovery helpers live once. Address-or-name match, advertisement
   event kinds, and RSSI sort are shared. Trainer, strap, Zwift, and
   OpenBikeControl keep their own match predicates. GATT session loops
   stay separate.

When this work closes, [bluetooth.md](bluetooth.md) is the discovery and
connect spec. This todo stays as the work history. New Bluetooth work
reads the standing docs first.

## Work

Do these in order. Later slices depend on earlier ones. Each code slice
updates the matching standing doc in the same change.

### B1. Stop connect from killing discovery (landed)

Trainer connect in [`ble.rs`](../crates/pp-trainer/src/ble.rs) still
stops scan before resolve. Change it to resolve from the current cache
while discovery is running, then connect. Restart discovery after the
trainer link is up if the strap or a controller is still missing.

Heart connect in [`heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs)
already resolves before `stop_scan`. Stop calling `stop_scan` there too,
unless a Deck connect fails while discovery is on. If that happens,
record the failure in this doc and in [bluetooth.md](bluetooth.md), and
keep the fallback.

Controller connect paths that call `stop_scan` get the same change.

Docs in the same change: [bluetooth.md](bluetooth.md) connect sentences,
[controllers.md](controllers.md) connect and scan-lifetime sentences.

Done when: with the game running, `bluetoothctl show` stays
`Discovering: yes` while the Heart rate page is open and the Neo is
connecting or connected, and a worn HRM 600 appears in that same window.
The standing docs no longer say connect stops discovery.

### B2. One discovery owner and one advertisement table (landed)

Add a process-wide scanner. [`ble_radio.rs`](../crates/pp-trainer/src/ble_radio.rs)
already holds the shared BlueZ helpers used by `pp-controllers`. The
scanner can live next to those helpers, or in a small module those
crates already share. Do not add a crate for this.

The scanner:

- opens one BlueZ manager, one adapter, one event stream
- starts one unfiltered scan
- updates the advertisement table from discovery events
- exposes snapshots: all advertisements, trainers, straps, Zwift
  controllers, OpenBikeControl BLE remotes
- starts discovery again if the adapter is not discovering and a client
  still needs a scan
- shuts down cleanly: drop the event stream, wait, then stop scan, same
  order the current threads already use to avoid the bluez-async panic

`BleTrainer`, `BleHeartRate`, Zwift controllers, and OpenBikeControl BLE
stop calling `start_scan` themselves. They subscribe to the shared
table. Their connect, GATT, notify, and write paths stay in their
current files.

B2 adds the scanner. B3 rewires each list. The leftover per-link scan
loops are not deleted until those rewires land. Do not keep both paths.

Docs in the same change: [bluetooth.md](bluetooth.md) names the scanner
and the advertisement table. [AGENTS.md](../AGENTS.md) names the scanner
file. Crate `lib.rs` comments stop saying each link scans.

Done when: only the scanner starts or stops discovery, the Heart rate
list can fill while the trainer is connected, and the standing docs say
so.

### B3. Software filters on the shared table (landed)

Move advertisement matching out of BlueZ scan filters:

- Trainer: FTMS, Cycling Power, or Tacx FE-C, same as [`is_trainer`](../crates/pp-trainer/src/ble.rs).
- Strap: Heart Rate Service `0x180D` in services or service data.
- Zwift Click, Play, Ride: the existing controller advertisement rules.
- OpenBikeControl BLE: the existing OBC service UUID.

A UUID-only BlueZ filter already hid the Neo. OpenBikeControl already
scans unfiltered for the same reason. The heart scan is the remaining
UUID filter.

Docs in the same change: [bluetooth.md](bluetooth.md),
[trainers.md](trainers.md), [controllers.md](controllers.md), and
[openbikecontrol-implementation.md](openbikecontrol-implementation.md)
say the lists are software filters on one unfiltered scan.

Done when: `./x scan` still hides household devices, still lists the
Neo, and lists a worn HRM 600 under heart-rate straps. The standing docs
no longer describe a separate strap scan or a `0x180D` BlueZ filter.

Each B3 slice also deletes that link's private discovery loop once the
list reads the shared table: `start_scan`, `stop_scan` except scanner
shutdown, `refresh_discovered` walking `adapter.peripherals()`,
`note_event` / `advertisement_matters`, and the heart `0x180D`
`ScanFilter`. Resolve walks the shared table, then takes the
`Peripheral` from the scanner adapter.

### B4. Remembered reconnect from the shared table (landed)

Trainer auto-connect already waits until the remembered trainer appears.
Heart auto-connect already waits until the remembered strap appears,
matching address or saved name.

After B2, both waits read the shared table. Keep looking until the
device appears. Update the saved heart-rate address when the name
matches and the random address changed.

Docs in the same change: [session.md](session.md) auto-connect and
heart-rate paragraphs, [play.md](play.md) launch auto-connect.

Done when: a remembered HRM 600 reconnects on the next launch without
opening **Heart rate**, including after the random address changes. The
standing docs describe that wait.

### B5. Pairing tools and session wiring (landed)

[`pp-scan`](../crates/pp-trainer/src/bin/pp-scan.rs) should use the same
scanner and print trainers and straps from the shared table.

Session and Godot keep their current APIs: `start_scan`, `discovered`,
`heart_rate_entries`, `connect`, `connect_heart_rate`, `retry_heart_rate`.
The factories spawn links that read the shared scanner instead of
starting their own scans.

Godot still starts the heart factory on a real launch, and still starts
controller scans only when those settings are on.

Docs in the same change: [bluetooth.md](bluetooth.md) `./x scan`,
[session.md](session.md) `start_scan` and `search_again`,
[ui.md](ui.md) Try again, [controllers.md](controllers.md) `./x
controllers`.

Done when: the public session and menu APIs are unchanged, fake /
`--no-bluetooth` launches still never open BlueZ, and the standing docs
match the tools.

### B5b. Dead scan code and duplicate discovery logic (landed)

B3 and B5 switch the lists onto the shared table. This slice removes
what those switches leave behind.

Delete, once nothing calls them:

- per-link `Manager::new`, `first_adapter`, discovery `events()`,
  `start_scan`, and `stop_scan` in [`ble.rs`](../crates/pp-trainer/src/ble.rs),
  [`heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs),
  [`pp-controllers/src/ble.rs`](../crates/pp-controllers/src/ble.rs), and
  [`obc_ble.rs`](../crates/pp-controllers/src/obc_ble.rs)
- per-link `refresh_discovered`, `note_event`, and
  `advertisement_matters`
- heart `restart_scan` and the safety `start_scan` calls that existed
  because another session could stop discovery
- the heart `ScanFilter { services: [0x180D] }`
- `./x scan` spawning both `BleTrainer` and a heart link only to fill
  two lists
- `pp-controller-scan` opening its own `Manager` and `start_scan`,
  including the private `device_name` copy in that binary
- [`enter_bluetooth_setup`](../crates/pp-trainer/src/lib.rs) if the
  scanner is the only remaining D-Bus opener. Keep it if GATT connect
  still needs serialized setup.

Collapse duplicates onto the scanner module:

- trainer `resolve` in `ble.rs` and heart `resolve` in `heart_ble.rs`
  become one address-or-name match on the advertisement table
- RSSI-strongest sort used by trainer, strap, Zwift, and
  OpenBikeControl lists
- advertisement-event matching currently copied in trainer, heart,
  Zwift, and OpenBikeControl

Keep separate, because they are different jobs:

- `is_trainer`, `advertises_heart_rate`, Zwift manufacturer identity,
  and OpenBikeControl service match. Call those predicates from the
  shared table. Do not merge them into one “is interesting device”
  function.
- Trainer, heart-rate, Zwift, and OpenBikeControl GATT session loops,
  reconnect backoff, and drops. [AGENTS.md](../AGENTS.md) rule 13 still
  forbids merging those Bluetooth sessions.
- OpenBikeControl mDNS browse. That is not BLE discovery.

Docs in the same change: standing pages must not describe a leftover
per-link scan helper as if it still runs.

Done when: a search of `crates/pp-trainer` and `crates/pp-controllers`
finds `start_scan` and discovery `stop_scan` only in the scanner, scan
binaries read the shared table, and the four list filters still hide
household devices.

### B6. Standing-doc closeout (landed)

B1 through B5b already updated the page each slice touched. B6 audited
that the old path is gone from standing docs.

Read every page in **Stale claims in the standing docs**. Rewrite any
leftover sentence that still describes a per-link scan, a BlueZ UUID
filter for straps, `stop_scan` before connect, or four scans on one
adapter. Write the standing rules above into [bluetooth.md](bluetooth.md)
as the discovery and connect spec.

Also confirm the dead discovery helpers named in B5b are gone from the
code, not only from the docs.

Also check:

- [AGENTS.md](../AGENTS.md) rule 13 still keeps GATT sessions separate
  and now names the shared scanner
- crate `lib.rs` comments
- [openbikecontrol-implementation.md](openbikecontrol-implementation.md)
  scan-contention notes
- this todo: mark the work landed, and leave the standing docs as the
  path later agents follow

Done when: a search of `docs/` for “separate BlueZ session”, “strap scan”,
“stop_scan”, and “four scans” finds only historical notes in this todo,
or none.

### B7. Hardware check

**Partial evidence (not a B7 close):** After the shared-scanner rewrite,
Tuning Loop `--trace` rides on this Deck connected the Tacx Neo 2T and recorded
Garmin HRM600 bpm live in `ride.csv` and FIT. That supports reconnect and
strap coexistence on real rides but does not replace the formal checklist
below (including `./x scan` exit without the bluez-async shutdown panic).

No agent opens BlueZ. After the code and docs land, a person on the Deck:

1. Wear the HRM 600, confirm three LED blinks, leave the Garmin watch
   and phone from holding it.
2. Start the game. Confirm the Neo connects and stays connected.
3. Open **Settings → Heart rate**. `HRM600:672582` should appear within
   a few seconds, without pairing mode.
4. Connect the strap. Confirm bpm on the ride console. Confirm the Neo
   stays connected.
5. Press **Try again** only if the strap is not connected. The Neo must
   stay connected.
6. Quit and relaunch. The remembered strap should reconnect without
   opening the Heart rate page.
7. If Zwift controllers are on, confirm they still connect and that
   scanning for them does not drop the trainer or the strap.
8. Confirm [bluetooth.md](bluetooth.md) still matches what the Deck did.
   If a connect-during-discovery fallback was required, that fallback is
   written there.

## Subagent slices

One worker, one slice, exclusive files. Later slices wait for earlier
ones. The parent reviews each return before launching the next.

Each worker updates the standing doc for the behaviour it changed.
A slice that edits radio code and leaves the old scan sentences in place
is not done.

| Slice | Depends on | Writable files | Worker does |
| --- | --- | --- | --- |
| **B1 trainer connect** | none | [`crates/pp-trainer/src/ble.rs`](../crates/pp-trainer/src/ble.rs), trainer tests in that crate, [bluetooth.md](bluetooth.md) trainer connect sentences | Stop trainer connect from calling `stop_scan` before resolve. Keep discovery running across trainer connect. Rewrite the matching `bluetooth.md` sentences. Add or adjust unit tests that do not open BlueZ. |
| **B1 heart connect** | B1 trainer connect, because both change discovery lifetime | [`crates/pp-trainer/src/heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs), [`heart.rs`](../crates/pp-trainer/src/heart.rs) if needed, heart tests, [bluetooth.md](bluetooth.md) heart connect sentences | Stop heart connect from calling `stop_scan` unless a measured Deck connect fails during discovery. Keep the retry/`rescan` path. Rewrite the heart connect sentences in `bluetooth.md`. |
| **B1 controller connect** | B1 trainer connect | [`crates/pp-controllers/src/ble.rs`](../crates/pp-controllers/src/ble.rs), [`obc_ble.rs`](../crates/pp-controllers/src/obc_ble.rs), controller tests, [controllers.md](controllers.md) connect sentences | Same connect-without-stop-scan change for Zwift controllers and OpenBikeControl BLE. Rewrite the matching `controllers.md` sentences. |
| **B2 scanner** | B1 | new scanner module next to [`ble_radio.rs`](../crates/pp-trainer/src/ble_radio.rs), [`lib.rs`](../crates/pp-trainer/src/lib.rs) exports and crate comment, scanner unit tests with a fake advertisement feed, [bluetooth.md](bluetooth.md) discovery ownership, [AGENTS.md](../AGENTS.md) scanner file name | Build the one discovery owner and the advertisement table. Document that only the scanner starts or stops discovery. No trainer GATT, no heart notify, no controller protocol. |
| **B3 trainer list** | B2 | [`ble.rs`](../crates/pp-trainer/src/ble.rs) discovery/list only, [bluetooth.md](bluetooth.md) and [trainers.md](trainers.md) trainer list sentences | Trainer `discovered()` reads the shared table and keeps `is_trainer`. Trainer thread no longer starts its own scan. Delete the trainer `refresh_discovered` / `note_event` loop once the table feeds the list. Docs say the trainer list is a software filter. |
| **B3 heart list** | B2 | [`heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs) discovery/list only, [bluetooth.md](bluetooth.md) strap list sentences | Drop the `0x180D` BlueZ filter. Strap `discovered()` reads the shared table and keeps `advertises_heart_rate`. Delete the heart `refresh_discovered` / `note_event` / `restart_scan` path once the table feeds the list. Docs stop saying the strap scan is a separate BlueZ session. |
| **B3 controller lists** | B2 | [`pp-controllers/src/ble.rs`](../crates/pp-controllers/src/ble.rs), [`obc_ble.rs`](../crates/pp-controllers/src/obc_ble.rs) discovery/list only, [`pp-controllers/src/lib.rs`](../crates/pp-controllers/src/lib.rs) crate comment, [controllers.md](controllers.md), [openbikecontrol-implementation.md](openbikecontrol-implementation.md) scan sentences | Controller discovery reads the shared table. Delete each controller `refresh_discovered` / `advertisement_matters` loop once the table feeds the list. Connection threads stay. Docs stop describing a fourth adapter scan. |
| **B4 session reconnect** | B3 | [`session_heart.rs`](../crates/pp-session/src/session_heart.rs), [`session_link.rs`](../crates/pp-session/src/session_link.rs), [`session_tick.rs`](../crates/pp-session/src/session_tick.rs), [`session_tests.rs`](../crates/pp-session/src/session_tests.rs), [session.md](session.md), [play.md](play.md) auto-connect | Auto-connect reads the shared discovered lists. Name match still updates a changed heart-rate address. Fake factories stay in-process. Docs describe the wait. |
| **B5 tools and launch** | B4 | [`pp-scan.rs`](../crates/pp-trainer/src/bin/pp-scan.rs), [`pp-controller-scan.rs`](../crates/pp-controllers/src/bin/pp-controller-scan.rs), [`launch.rs`](../crates/pp-godot/src/launch.rs), [`pads_game.rs`](../crates/pp-godot/src/game/pads_game.rs), [bluetooth.md](bluetooth.md) `./x scan`, [session.md](session.md) `start_scan` / `search_again`, [ui.md](ui.md) Try again, [controllers.md](controllers.md) `./x controllers` | Scan binaries and game launch use the shared scanner. `--no-bluetooth` and `--fake-trainer` still open no radio. Docs match the tools and Try again. |
| **B5b dead scan code** | B5 | leftover discovery helpers in [`ble.rs`](../crates/pp-trainer/src/ble.rs), [`heart_ble.rs`](../crates/pp-trainer/src/heart_ble.rs), [`pp-controllers/src/ble.rs`](../crates/pp-controllers/src/ble.rs), [`obc_ble.rs`](../crates/pp-controllers/src/obc_ble.rs), scan binaries, scanner module for shared match/sort, [bluetooth.md](bluetooth.md) if a deleted helper is still named | Delete unused per-link scan loops. Collapse duplicate resolve, event match, and RSSI sort onto the scanner. Keep the four list predicates and the separate GATT sessions. |
| **B6 standing-doc closeout** | B5b | [bluetooth.md](bluetooth.md), [session.md](session.md), [controllers.md](controllers.md), [trainers.md](trainers.md), [ui.md](ui.md), [play.md](play.md), [openbikecontrol-implementation.md](openbikecontrol-implementation.md), [AGENTS.md](../AGENTS.md), crate `lib.rs` comments if still stale, this todo | Audit every stale claim listed above. Confirm dead discovery helpers are gone. Write the standing rules into `bluetooth.md`. Leave no standing page describing the old split-scan path. No inventory counts. |
| **B7 hardware** | B6 | none, except [bluetooth.md](bluetooth.md) if the Deck required a connect fallback | Human on the Deck. Agents do not connect to real Bluetooth devices. |

B3 trainer, heart, and controller list slices can run together after B2
if they do not edit the same file. Those three slices must not all edit
[bluetooth.md](bluetooth.md) at once: B3 trainer writes the trainer list
sentences, B3 heart writes the strap list sentences, and the parent
serializes those two `bluetooth.md` edits. B3 controller lists write
`controllers.md` and the OpenBikeControl implementation page.

B1 heart and B1 controller can run together after B1 trainer connect.
B1 heart writes heart sentences in `bluetooth.md`. B1 trainer writes
trainer connect sentences in the same file, so those two stay sequential.

Do not give one worker B1 through B5. Do not combine scanner work with
GATT or FE-C changes. Do not restyle the Heart rate or trainer pairing
screens in this job. Do not leave documentation for a later cleanup
after the code has landed. Do not leave unused per-link scan loops in
place after the shared table feeds that list.

B5b touches trainer, heart, and controller files. Run it as sequential
single-file workers if more than one of those files still has leftover
discovery helpers: trainer `ble.rs`, then `heart_ble.rs`, then
controller `ble.rs` and `obc_ble.rs`. The shared match/sort helpers land
in the scanner module first, in their own worker, before those deletions.

## Checks

After each code slice:

```text
CRATE=pp-trainer ./x test
CRATE=pp-session ./x test
CRATE=pp-controllers ./x test
./x typecheck
./x lint
```

Run only the crates that slice touched, plus typecheck and lint. After
B5, `./x smoke` as well.

After each slice, read the standing doc that slice was supposed to
update. The old sentences listed above must be gone from that page, or
rewritten to the new path.

After B3 and B5b, search the radio crates for leftover `start_scan`,
`refresh_discovered`, `note_event`, `advertisement_matters`, and
`restart_scan`. Those names belong on the scanner, or they are gone.

Hardware checks in B7 stay manual. `./x scan` after B5 should list the
Neo and a worn HRM 600 in one run, with the adapter still discovering
after the scan tool exits only if the game is not holding the adapter.

## Out of scope

- ANT+ support
- OS Bluetooth pairing UI
- Garmin secure-mode / Multi-Link / running dynamics
- Pairing-screen visual restyle
- Changing FIT, HUD, or zone behaviour
- Merging trainer, heart-rate, and controller GATT connections into one
  link object
- Merging the trainer, strap, Zwift, and OpenBikeControl match
  predicates into one filter
