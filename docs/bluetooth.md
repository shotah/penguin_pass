# Bluetooth trainer

Penguin Pass talks to the trainer over Bluetooth Low Energy. One
process-wide **BLE scanner** owns BlueZ discovery. Each GATT link—the
trainer, a heart-rate strap, Zwift controllers, and OpenBikeControl over
BLE—runs on its own background thread and opens its own connection to the
peripheral. The game thread only reads the latest power, cadence, speed, and
heart rate, and queues a grade when the slope changes. Nothing in the frame
loop waits on the radio.

[`ble_scan.rs`](../crates/pp-trainer/src/ble_scan.rs) holds that scanner and
a mutex-backed **advertisement table** (stable device key, name, RSSI,
service UUIDs from the advertisement and scan response, manufacturer ids
when present, last-seen time). The key is the OS MAC when that address is
real. When the OS hides the MAC (`00:00:00:00:00:00`, as Core Bluetooth
does on macOS and iOS), the key is the btleplug platform PeripheralId
(a UUID on Apple platforms). Linux and Windows keep matching saved MAC
ids such as `C4:AB:D7:28:06:F0`. Only that module calls adapter
`start_scan` and `stop_scan`. Trainer, heart-rate, Zwift, and
OpenBikeControl BLE links read the table for their pairing lists and
connect lookup. Each holds a scan-interest guard while its thread is
running but does not start or stop discovery itself. Snapshot reads from
the shared table are immediate mutex copies and never block the frame
loop.

## Discovery and connect

These rules are the standing spec for Bluetooth discovery and pairing in
the game. A later change that touches discovery should follow them.

1. One process-wide scanner owns BlueZ discovery. Trainer, heart-rate,
   Zwift, and OpenBikeControl BLE links do not call `start_scan` or
   `stop_scan`.
2. Discovery is unfiltered. Trainer, strap, and controller lists are
   software filters on the advertisement table. A UUID-only BlueZ filter
   hides the Neo 2T and can hide a service that arrives only in the scan
   response.
3. Connect while discovery is running. Resolve from the live table. Do not
   call `stop_scan` before connect.
4. Discovery stays on while any needed device is still missing. On Linux
   (Steam Deck / BlueZ), a cold GATT cache can fail with
   `le-connection-abort-by-local`, `Service discovery timed out`, or
   `In Progress` when active discovery runs during `connect` and
   `discover_services`. The first connect attempt still runs while discovery is
   active. Only an immediate retry after one of those scan-collision errors
   calls [`pause_discovery_for_connect`](../crates/pp-trainer/src/ble_scan.rs),
   which pauses discovery only across `connect` and `discover_services`, leaves
   the advertisement table intact, and resumes discovery as soon as that window
   ends so random-address straps and Zwift controllers stay reachable.
   `connection timed out` is not a scan collision (sleeping Zwift Play units
   must not pause discovery).
5. GATT connections stay separate. A strap drop does not touch the
   trainer. A controller drop does not touch the trainer or the strap.
   **Try again** on the Heart rate page does not drop the trainer.
6. Remembered reconnect waits until the device appears. Match the saved
   device key or saved name. The key is the MAC on Linux and Windows, and
   the platform PeripheralId when the OS hides the MAC. Update
   `heart_rate_id` in settings when the name matches and the random
   address changed.
7. The frame loop never waits on Bluetooth. Tests never open BlueZ.
8. Shutdown drops the scanner event stream, waits, stops discovery, then
   drops the adapter. The scanner owns that order. Process exit drops trainer,
   heart-rate, and controller GATT links first, then calls
   [`shutdown_ble_scanner`](../crates/pp-trainer/src/ble_scan.rs) from
   `pp-scan`, `pp-controller-scan`, and Godot `Game::exit_tree`.
9. Discovery helpers live once in the scanner module. Device-key-or-name
   match, advertisement event kinds, and RSSI sort are shared. Trainer,
   strap, Zwift, and OpenBikeControl keep their own match predicates. GATT
   session loops, reconnect backoff, and drops stay separate. Connect
   lookup finds the peripheral by that same stable key.

Do not bring back per-link `start_scan` / `stop_scan`, a separate adapter
scan per device class, or `stop_scan` before connect. That split starved
random-address straps when discovery stopped and let **Try again** on the
Heart rate page drop the trainer.

The trainer is used through whichever control path its GATT table actually
has. The choice is made after connecting, not from the advertisement.

| GATT contents | Telemetry | Resistance |
| --- | --- | --- |
| Fitness Machine control point (0x2AD9) | Indoor Bike Data when that characteristic is present, otherwise Cycling Power | FTMS indoor-bike simulation, unchanged |
| No FTMS control point, but the Tacx FE-C service is present | Cycling Power when present, otherwise FE-C pages 25 and 16 | FE-C page 51 (track resistance) |
| Cycling Power only | Cycling Power (power, and cadence once two crank readings have arrived) | None. The session stays connected and reports `control not permitted`, which the UI already treats as reading only |

FE-C notifications (page 16) still contribute speed and heart rate when the
link is not using Indoor Bike Data. When `telemetry` is Cycling Power or
FE-C-only, page 25 and Cycling Power both update power; the sample keeps
whichever power arrived last (`remember` in `pp-trainer`). Cadence is
stricter. Page 25 cadence above 180 rpm is ignored (`0xFF` remains the
only FE-C invalid sentinel; a Neo standing-start trace
`target/traces/20261226-114933` put 197 rpm on the wire while the bike
was stopped). On a Cycling Power link, CPS cadence needs two crank
events, so it stays missing or 0 at launch. A plausible page 25 cadence
may fill that gap. A stuck CPS 0 does not wipe that fill. Page 25 does
not overwrite a good CPS cadence. Cycling Power remains the fallback
when page 25 is absent. When `telemetry` is Indoor Bike Data or Zwift
riding data, page 25 does not override those primary streams.

When CSC Measurement (`0x2A5B`) is present, the trainer session subscribes.
Crank cadence from it fills the sample only when the primary cadence is
missing or older than 2.5 seconds. Wheel revolutions fill trainer speed and
trainer distance once two wheel readings exist, using
`wheel_circumference_m` from [`settings.toml`](session.md) (default
`DEFAULT_WHEEL_CIRCUMFERENCE_M`, 2.105 m for a 700×25 tyre). Settings →
**Wheel circumference** changes that value without a code edit. A fresh CSC
wheel speed wins over FTMS, FE-C, and Zwift speed. A Garmin Tacx Neo 2T ride
showed FE-C page 16 speed at **0 m/s** while CSC wheel ticks were still
advancing. That page-16 zero is not a usable trainer speed. If the CSC packet
has no wheel field, the FTMS / FE-C / Zwift speed path stays as it was. HUD
speed, ride distance, and FIT distance still come from game physics. FE-C page
55 still sends no wheel diameter.

Read-only mode (`SessionMode::ReadOnly`, the "control trainer" setting off)
never writes, on either path. On disconnect or exit, an FE-C control session
writes grade 0% before it drops the link. The game also sends grade 0%
itself; the trainer crate repeats it so a shutdown cannot leave the last
climb loaded.

Grade simulation and ERG target power are separate control modes in the
trainer engine. Switching modes always emits the next command, even when the
watt or grade number matches the last write from the previous mode.
Repeated identical commands still coalesce while the session stays in one mode.

## Scan and connect

Wake the trainer (plug it in, or turn the pedals), then:

```text
./x scan
```

That builds `pp-scan` and runs it on the host for about eight seconds. It
holds one interest in the process-wide scanner and reads trainers and
straps from the shared advertisement table. It does not open a second
discovery session for the strap list. It prints trainers that advertise
any of these:

- Fitness Machine Service, `0x1826`
- Cycling Power, `0x1818`
- Tacx FE-C, `6e40fec1-b5a3-f393-e0a9-e50e24dcca9e`

Each line has the device key, signal, name, and which of `ftms`, `power`,
and `fe-c` the advertisement carried. A dishwasher, washer, fridge, CPAP,
or headphones does not advertise those services and is not listed. The scan
filter itself is empty, because a filter of only `0x1826` hides a Tacx Neo
2T: that trainer advertises Cycling Power and FE-C, and does not advertise
FTMS.

In the game, the trainer pairing list is a software filter on the shared
advertisement table (FTMS, Cycling Power, or Tacx FE-C). Pairing rows,
`DiscoveredTrainer.id`, `DiscoveredSensor.id`, and controller `device.id`
carry the same stable key as the table. The trainer link matches that key
or name on the table, then takes the peripheral from the scanner adapter
by the same key while discovery stays on. Connect, reconnect, and a connect
miss that logs `pp-trainer: connect failed` do not stop the adapter scan;
discovery keeps running so other devices can keep advertising on the same
adapter.

Under that list, a second heading shows heart-rate straps that advertise the
Heart Rate Service (`0x180D`). In the game, that list is a software filter on
the shared advertisement table, like the trainer list. A strap only advertises
while it is worn, and an ANT+-only strap (some older Garmin HRMs) does not
appear.

The controller scan also watches the OpenBikeControl service
(`d273f680-d548-419d-b9d1-fa0472345229`) and browses
`_openbikecontrol._tcp.local.` on the local network. `./x controllers`
lists BLE and mDNS. When **Settings → OpenBikeControl** is on, the game
looks on Bluetooth and the local network. Guest Wi-Fi can block mDNS.

To watch live data without changing resistance:

```text
./x scan --connect "Neo" --seconds 10
```

The argument can be the device key or part of the trainer name.
This path only subscribes to measurements. It does not request control and
does not write FE-C.

```text
./x scan --connect "Neo" --grade 2.5
```

does request control and sets a 2.5% grade, then sets the grade back to
0% before it disconnects. Leave that for a ride, not for a quick check.

On a successful connect the game logs one line to stderr:

```text
pp-trainer: connected "<name>" services=[1826,1818,6e40fec1] telemetry=cps control=fec
```

`services` is the GATT table, shortened (`1826` is FTMS, `6e40fec1` is the
Tacx service). `telemetry` is `ftms`, `cps`, or `fec`. `control` is `ftms`,
`fec`, or `none`. A failure is one line, `pp-trainer: connect failed "<name>": <reason>`.

## FE-C frames

Tacx carries ANT+ FE-C pages on a Nordic UART-style service. This is the
layout the codec implements. On this room's Tacx Neo 2T it matches live
notifications from `./x play --trace` Tuning Loop campaign traces (for example
`target/traces/20261226-102313`, `20261226-104313`, `20261226-120418`, and
`20261226-114933`; aborted ready-only folders `20261226-114204` and
`20261226-114618` never entered riding): connect line `telemetry=cps control=fec`, services include
Cycling Power and `6e40fec1`, no FTMS and no Heart Rate service on the
trainer, FE-C pages 16, 25, 51, 55, 71, and 252, notification checksum
matching ANT XOR (example page 16
`a4094e051019dc7e0000ff2496`), writes for user configuration page 55,
grade page 51 at 0%, and road-feel page 252, and every page 16 heart-rate
byte `0xFF` (invalid on the trainer; live bpm in `ride.csv` came from the
strap).

Service `6e40fec1-b5a3-f393-e0a9-e50e24dcca9e`. Notifications (trainer to
app) are `6e40fec2-…`. Writes (app to trainer) are `6e40fec3-…`, without
response when the characteristic allows it.

Each message is 13 bytes: sync `0xA4`, length `0x09`, message id (`0x4E`
broadcast from the trainer, `0x4F` acknowledged to the trainer), channel
`0x05`, an 8-byte data page, and a checksum. Two checksums are in use, and
they disagree:

- ANT Message Protocol, GoldenCheetah's `ANTMessage`, and the worked example
  in Tacx's "FE-C over BLE" how-to (a page 16 the trainer itself sends,
  checksum `0x30`) XOR every byte, including the sync byte.
- The how-to's prose and pycycling sum every byte except the sync byte.
  qdomyos-zwift's Neo 2T grade command uses that sum plus one, and message
  id `0x4E`.

The trainer almost certainly checks incoming commands with the same routine
it uses to build the frames it sends. Penguin Pass accepts either checksum
on the way in and remembers which one matched. Writes use the variant from
the latest valid frame. Before any frame has been seen, writes use the ANT
XOR. Message id stays `0x4F` and the channel stays `0x05`. The first page 55
and the first page 51 wait until a frame arrives or 2 seconds pass,
whichever is first, so that first write already uses the observed variant.
The first decoded frame logs `pp-trainer: fe-c checksum=<xor|sum> first-page=<n>`.
A frame that fails both checksums logs once:
`pp-trainer: fe-c checksum failed bytes=<hex>`.

Page 16 (0x10), general data, trainer to app. Byte 0 is the page number.

| Byte | Field |
| --- | --- |
| 1 | Equipment type. `25` is a trainer |
| 2 | Elapsed time, 0.25 s, rolls over |
| 3 | Distance, meters, rolls over at 256 |
| 4–5 | Speed, little-endian, 0.001 m/s. `0xFFFF` is invalid |
| 6 | Heart rate, bpm. `0xFF` is invalid |
| 7 | Low nibble capabilities, high nibble FE state |

Page 25 (0x19), specific trainer data.

| Byte | Field |
| --- | --- |
| 1 | Event count |
| 2 | Cadence, rpm. `0xFF` is invalid |
| 3–4 | Accumulated power, little-endian watts |
| 5 and the low nibble of 6 | Instantaneous power, 12 bits. `0xFFF` is invalid |
| 6 high nibble | Trainer status |
| 7 | Low nibble flags, high nibble FE state |

Page 51 (0x33), track resistance. This is the grade command. Bytes 1–4 are
`0xFF`. Bytes 5–6 are grade, little-endian, in 0.01% with a −200% offset:
`raw = (grade_pct + 200) × 100`. The value is clamped to −200%…+200% so
`0xFFFF` (invalid) is never sent. Byte 7 is the rolling-resistance
coefficient in units of `5e-5`; `0xFF` means the trainer's default. The
game's coefficient (default 0.004) is sent. Grade writes use the same 0.1
percentage-point delta and the same 500 ms rate limit as FTMS.

Page 55 (0x37), user configuration, sent when an FE-C control session
connects and again when rider or bike mass changes in settings while the
link stays up. Byte 3 is `0xFF`.

| Bytes | Field |
| --- | --- |
| 1–2 | Rider mass, little-endian, 0.01 kg. `0xFFFF` when the config has no mass |
| 4 low nibble | Wheel-diameter offset, millimeters. `0xF` is the default |
| 4 high nibble and byte 5 | Bicycle mass, 12 bits, 0.05 kg. `0xFFF` when the config has no mass |
| 6 | Wheel diameter, 0.01 m. `0` when unknown |
| 7 | Gear ratio, 0.03. `0` is invalid |

Page 252 (0xFC), Tacx Neo road feel. This is not an ANT+ FE-C profile page; it
is pycycling's `set_neo_modes` with isokinetic mode off. Byte 0 is `0xFC`.
Byte 1 is `0x00`. Byte 2 is the isokinetic flag (`0`). Byte 3 is isokinetic
speed (`0`). Byte 4 is `0x00`. Byte 5 is the surface pattern. Byte 6 is
intensity, 0–100. Byte 7 is `0x00`.

Surface pattern numbers match pycycling's `RoadSurface`: smooth `0`,
concrete plates `1`, cattle grid `2`, hard cobblestones `3`, soft cobblestones
`4`, brick road `5`, off-road `6`, gravel `7`, ice `8`, wooden boards `9`.
Intensity is `0` for smooth and `40` for every other surface. This crate
never sends `100` or the `255` default sentinel: pycycling notes 50% is already
strong on a Neo and 100% is untested and may damage the trainer. The checksum
rule is the same as page 51: XOR of every byte including sync, or the low 8
bits of the sum of every byte except sync. Road feel does not change grade. The FE-C control session
writes the page when the surface changes, and writes surface 0 when the link
releases. FTMS, Wahoo, and Zwift ignore the command. It does not use the
grade rate limit.

`TrainerConfig` carries `rider_mass_kg` and `bike_mass_kg` when the session
has them. An absent mass is the invalid sentinel, and the trainer keeps its
own value for that field. Grade control does not depend on the page.

When settings change masses mid-ride, a connected controlled link resends the
same weight the connect handshake used: page 55 on FE-C, Wahoo simulation
parameters (total mass plus rolling resistance and wind), and the Zwift hub
physical command. FTMS indoor-bike simulation parameters carry grade and
rolling resistance only, not rider weight, so on-screen physics still update
but FTMS does not receive a live mass write. Read-only mode never sends those
writes.

## Sources

Checked before encoding:

- Tacx, "FE-C over BLE", 17 February 2015 (the how-to distributed with the
  public Tacx BLE examples). It names the three UUIDs, channel 5, the 13-byte
  ANT frame, and the checksum as the sum of every byte except `0xA4`. Its
  worked page-16 example (`…10 19 04 00 00 00 FF 24`, checksum `30`) does
  not match that sum; `0x30` is the XOR of every preceding byte, including
  sync. Outgoing frames follow that example until a live frame says otherwise.
- ANT+ Fitness Equipment profile, for the page 16, 25, 51, and 55 field
  widths, the −200% grade offset, and the invalid sentinels.
- ANT Message Protocol and Usage, for the serial frame (sync, length, id,
  data, XOR checksum). GoldenCheetah's `ANTMessage` constructor implements
  that XOR and its `fecSetTrackResistance` is what GoldenCheetah writes to
  `6e40fec3-…`.
- pycycling `tacx_trainer_control.py` (`_send_fec_cmd`, `set_track_resistance`,
  `set_user_configuration`, `set_neo_modes`, `RoadSurface`). The checksum is
  the Tacx sum. Page 55 puts the
  wheel-diameter offset in the low nibble of byte 4 and the bicycle-weight
  low nibble in the high nibble. That matches the notes for this change.
- qdomyos-zwift `tacxneo2.cpp`. Grade uses the sum excluding sync, plus one.
  Target power and user configuration in that file use XOR, and the message
  id is `0x4E` rather than `0x4F`. This crate sends `0x4F` and whichever of
  the XOR and the Tacx sum the trainer's own frames use.

## What is verified on this hardware

Verified on this room's Tacx Neo 2T ([speed-and-distance.md](speed-and-distance.md),
[trainers.md](trainers.md)), including hill and ERG sessions on this setup:

- Advertises Cycling Power and FE-C, not FTMS. After connect, GATT matches
  that: `control=fec`, `telemetry=cps` (or `fec` when Cycling Power is
  absent on another bike).
- Page 51 grade and page 252 road feel are written on the FE-C control link;
  hill resistance was felt on real rides. Gravel on an earlier ride confirmed
  the page 252 path; wooden boards use the same writes, with
  `Course::surface_over_travel` so a short deck is not skipped
  ([trainers.md](trainers.md), [session.md](session.md)).
- FE-C notification checksum is ANT XOR on frames from this trainer; writes
  use the variant learned from incoming notifications.
- Page 16 heart rate on the trainer is always invalid (`0xFF`); use a strap.
- Page 16 speed was **0 m/s** while CSC wheel ticks still advanced; CSC is
  the useful trainer speed on this bike when wheel revolutions are present.
- CSC circumference **confirming ride** done (`target/traces/20261226-120418`;
  see [speed-and-distance.md](speed-and-distance.md)). Default **2.105 m**
  unchanged — trace speed/distance diagnostic only. Standing-start capture
  `target/traces/20261226-114933` done; cadence merge rules above landed from
  that evidence. Low-speed floor **0.5 m/s** landed in physics
  ([course.md](course.md)). Neo launch feel **confirmed on the bike by feel**
  after the floor and cadence fixes ([speed-and-distance.md](speed-and-distance.md);
  no new `--trace` for that confirmation).
- Process shutdown: quitting the game after a Neo 2T + Garmin HRM600 ride
  returned to the shell with no bluez-async panic (`./x play --trace`,
  2026-12-26). `./x scan` exited 0 with no shutdown panic; it printed
  `no heart-rate straps found` because the HRM600 was not worn (straps
  advertise only while worn).

## Heart-rate strap

The trainer and a chest strap are two devices. The Neo 2T does not report
heart rate, so the strap connects on its own and can drop or reconnect
without disturbing the trainer. A real Garmin HRM600 ride confirmed live
bpm on the HUD and in the FIT, and Strava received that heart rate. The strap link is read-only: the only radio
write is enabling notifications on Heart Rate Measurement (`0x2A37`).

A remembered strap waits until it appears in the scan list before the game
calls `connect`, the same idea as trainer auto-connect. The heart thread
resolves the strap from the shared table while discovery stays on, connects
without stopping the adapter scan, and leaves discovery running while the
strap stays connected. Straps that use a random address need that: BlueZ
drops them from the cache when discovery stops. A connect attempt that runs
before the strap advertises keeps scanning instead of failing with "no match".

Both the 8-bit and 16-bit heart-rate formats are accepted. When the strap
says it supports skin contact and none is detected, the bpm goes blank
immediately. Otherwise a reading stays for 3 seconds, the same window as
trainer power. After a drop the link reconnects to the same strap, with the
same backoff as the trainer. An explicit disconnect does not reconnect.

On connect the log line is `pp-trainer: heart-rate connected "<name>"`.
A failure is `pp-trainer: heart-rate connect failed "<name>": <reason>`.

The strap has its own thread and its own GATT session. The trainer keeps
its session. Discovery is the shared scanner; each link opens its own
connection to the peripheral.

Wear the strap before scanning. Take it off and it stops advertising, and
a contact-aware strap blanks the bpm while it is still connected.

Settings → Heart rate lists straps that advertise the Heart Rate service
(`0x180D`), sorted by signal like the trainer list. Each row is the
advertised name. **Try again** asks the shared scanner to keep discovering on
the existing heart session and leaves the trainer connected; it does not clear
the remembered strap. **Forget this strap** is
the only control that clears `heart_rate_id` and `heart_rate_name` in
`settings.toml`.

## Trace

`./x play --trace` creates a directory and sets `PENGUIN_PASS_TRACE_DIR`.
The trainer link reads that variable once, when it is spawned. Unset or
empty means no file and no work on a packet. The file is `<dir>/ble.csv`.
On open the link prints `pp-trainer: trace <absolute path>`. If the file
cannot be opened it prints one warning and the ride continues.

`ride.csv` and `ble.csv` share `unix_ms`, wall-clock milliseconds since the
Unix epoch, as the first column. Each row is one trainer-link event: a
notification (`rx`), a write (`tx`), or a connection change (`state`).
`mono_ms` is the link's own clock. `channel` is `ibd`, `cps`, `fec`,
`ftms-cp`, `ftms-status`, `hr`, `csc`, or the characteristic UUID. `bytes_hex`
is the raw payload. `fec_page` is the FE-C page number. `power_w`,
`cadence_rpm`, and `speed_kph` are filled when that one message carries
them, including FE-C page 25 on Tacx links that also subscribe to Cycling
Power. A CSC row fills `speed_kph` when two wheel readings
can produce a speed, and still keeps the raw `bytes_hex`. `note` is the state summary, `bad checksum`, or a
short write description such as `grade=3.5`. Rows are buffered, flushed
about once a second, and flushed again when the link stops. The heart-rate
strap is not traced.

## One controller at a time

The trainer grants control to one client. If another app already has it,
the control-point response is "Control Not Permitted". Penguin Pass asks
for control once more, and if that is refused it stops sending grades
while it keeps reading telemetry. Quit Zwift, MyWhoosh, or any other
training app before connecting. The trainer also keeps a single Bluetooth
link; a second app often will not see it until the first one disconnects.

## When the trainer is not in the list

- The trainer is awake and within a few metres of the deck.
- `bluetoothctl show` reports `Powered: yes`. Penguin Pass does not turn
  the adapter on or off. (btleplug's own discovery call can power an
  adapter that is already off; this program does not add another power
  change.)
- No other app is connected to it.
- The advertisement includes FTMS, Cycling Power, or the Tacx FE-C service.
  A unit stuck in a phone-app pairing screen may not show up until that
  screen is cleared.
- Pairing is not required for a normal session. If the deck has already
  paired the trainer, leave that pairing alone.

## Godot flatpak

The game process has to be allowed to talk to BlueZ on the system bus.
`./x run` already launches Godot with `--system-talk-name=org.bluez`.
The player Flatpak grants that finish-arg and `--allow=bluetooth` for
`AF_BLUETOOTH` sockets; see `docs/flatpak.md`. A flatpak launch that
omits BlueZ talk can scan nothing and cannot connect.
