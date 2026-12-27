# OpenBikeControl

Penguin Pass takes OpenBikeControl remotes over Bluetooth and the
local network. Turn on **Settings → OpenBikeControl**. The default is
off. Native Zwift Click, Play, and Ride stay on their own path through
`pp-controllers`.

What shipped:

- Bluetooth LE scan, connect, and button reports (`spawn_ble_openbike`)
- mDNS browse of `_openbikecontrol._tcp.local.` and a TCP session
  (`spawn_mdns_openbike`)
- Mapping through `PadContext`, `PadControl`, and `map_control`. Zwift
  events go through `map_event_with_context`
- The Hardware setting, default off
- Haptic writes after a shift
- Battery on the settings status when the remote reports charge
- Later IDs: Gear Set (`0x03`), Steering Angle (`0x1B`), Look Around
  (`0x1C`), Screenshot (`0x24`), and HUD Toggle (`0x44`)

Still open:

- A first hardware ride of this path
- A live BikeControl TCP capture, so concatenated frames are proven
  against a real peer. The TCP reader still uses the conservative
  parser on this page

The rest of this page is the implementation record: protocol, mapping,
and the slices that landed.

The protocol is a specification, free to implement under the MIT
licence. It is published at [openbikecontrol.org](https://openbikecontrol.org/)
and [OpenBikeControl/openbikecontrol-protocol](https://github.com/OpenBikeControl/openbikecontrol-protocol).
There is no npm package and no crates.io crate. BikeControl
([bikecontrol.app](https://bikecontrol.app/)) is the companion app that
reads Di2, AXS, Zwift remotes, and gamepads and then speaks
OpenBikeControl, or types keys for apps that do not. Penguin Pass
implements the app side of the protocol. It does not embed BikeControl
and it does not take BikeControl as a library.

## Rules this plan follows

These are the same rules as [`AGENTS.md`](../AGENTS.md) and the
workspace reuse rule.

1. Keep the change in the crate that already owns the behaviour. No
   new crate.
2. The frame loop returns immediately. Radio, mDNS, and TCP stay on
   background threads.
3. Tests use `--no-bluetooth` and `--fake-trainer`.
4. A behaviour change updates the matching doc in the same slice.
5. Least change. Do not rewrite the Zwift radio to land OpenBikeControl.
6. DRY. One mapping table, one `apply_pad`, one hold object, one
   status formatter. A second function that differs by a flag is a
   duplicate.
7. Objects over parameters. A mapper takes one context object. A
   function does not grow a new argument for each ride flag.
8. Expand, do not duplicate. Widen `PadAction`, `Settings`,
   `Snapshot`, `LinkState`, `PadBadge`, and `InputMode` when those
   types already own the job. Add a new type only when the existing
   one cannot own it, and name the type that was checked.

## What the protocol is

A controller reports every press, release, and analog change as a short
binary message. Each control maps to a standard button ID, so the app
decides what Shift Up or Pause means. Two transports carry the same
bytes:

| Transport | Discovery | Session |
| --- | --- | --- |
| Bluetooth LE | Advertise service `d273f680-d548-419d-b9d1-fa0472345229` | GATT notify on `d273f681-…`; optional writes for haptics and app info |
| Local network | mDNS `_openbikecontrol._tcp.local.` | TCP to the advertised address and port |

Message types:

| Type | Direction | Meaning |
| --- | --- | --- |
| `0x01` | Device to app | Button state: type byte, then `(id, state)` pairs |
| `0x02` | Device to app | Device status, mDNS only: battery, connected |
| `0x03` | App to device | Haptic feedback: pattern, duration in 10 ms units, intensity |
| `0x04` | App to device | App information: id, version, supported button IDs |

Button state values: `0x00` released, `0x01` pressed, `0x02`–`0xFF`
analog. Analog encoding is per button ID. See Analog encodings below.

The spec also says a smart trainer may speak OpenBikeControl later.
That is out of scope. Trainer resistance stays on FTMS, FE-C, Wahoo,
and the Zwift trainer service, as [trainers.md](trainers.md) already
describes.

## What the game already has

Trust the code. [`controllers.md`](controllers.md) still opens with
"Nothing in the game calls it yet." The game does call it. That stale
sentence is cleanup in the first doc slice that touches the file.

| Piece | Where | What it does today |
| --- | --- | --- |
| Zwift radio | [`pp-controllers`](../crates/pp-controllers) | Scan, `RideOn` handshake, protobuf buttons, `SimControllers` |
| Mapping | [`pp-view/src/controllers.rs`](../crates/pp-view/src/controllers.rs) | Zwift `Button` to `PadAction`. `map_event` already takes three arguments |
| Frame loop | [`game.rs`](../crates/pp-godot/src/game.rs) `sync_zwift`, `poll_zwift`, `apply_pad` | Drain events, hold power and brake, toast connect |
| Holds | `Game.pad_up`, `pad_down`, `pad_brake` | Loose bools. Release matching is a hardcoded Zwift button list in `poll_zwift` |
| Setting | `settings.zwift_controllers`, default `false` | Hardware row "Zwift controllers" |
| Menu snapshot | `pp-view` `Snapshot.controller_status` | One string. Filled by `pp-godot` `menu.rs` `snapshot`. `game.rs` `menu_snapshot` leaves it empty |
| Prompts | [`prompts.rs`](../crates/pp-view/src/prompts.rs) | `InputMode::Zwift`. `--input-mode zwift` |
| HUD badge | `hud.rs` `PadBadge` | Comment says Zwift-controller chip. `pad_label` paints every `Count` above 1 as `"2"` |
| Virtual gears | `Session::shift_virtual_gear` | 24 gears when the trainer exposes Zwift `0xFC82`. No absolute `set_virtual_gear` |
| Workout nudge | `[` / `]` and `Game::nudge_workout(±5)` | Bias −25..=25 while a workout is running. `Session::set_workout_bias` |
| Skip step | Pause menu `ShellEffect::SkipWorkout` | `Session::skip_workout_step`. No ride-key skip today |
| Brake | `Session::set_brake(0.0..=1.0)` | Hold B. Keyboard and pad are on/off |
| Lanes | `lane.nudge` | Eight paved road slots, three on a trail. Keyboard lane is `just_pressed`, one slot per tap |
| Camera | `cycle_camera`, free look, look behind | C / Y cycles. IJKL or right stick looks. Q / LB looks behind |
| Music | `music_next` | N / right shoulder. Zwift Z already maps to `PadAction::NextTrack` |
| Screenshot | segment finish only | `screenshot_path`. No manual ride screenshot key |
| HUD hide | `--no-hud` launch flag | No runtime HUD toggle |
| `--no-bluetooth` / `--fake-trainer` | Launch | Controllers stay off because `TrainerMode` is not `Real` |
| Smoke menu walk | [`godot/tests/smoke.gd`](../godot/tests/smoke.gd) | Hardcoded downs: difficulty is row 2; heart rate 3 and Zwift 4 sit above rider weight 5 |

The frame loop already returns immediately. `drain_events` does not
wait on the radio. Bluetooth stays on the `pp-controllers` thread.
That rule stays for OpenBikeControl.

Trainer, heart-rate strap, Zwift controllers, and OpenBikeControl BLE
share one process-wide discovery table on BlueZ. Each list is a software
filter on that table, not a separate adapter scan. mDNS is already used for ride-together
(`_penguinpass._udp.local.`) and Cast. A browse for
`_openbikecontrol._tcp.local.` is another service type on the same
`mdns-sd` crate (`0.22.0`, already in `pp-net` and `pp-cast`).

## Goals

1. A rider can turn on OpenBikeControl and use a device or bridge that
   speaks the protocol for shift, steer, brake, menus, pause, camera,
   power-up, workout intensity, skip, and music.
2. Native Zwift Click / Play / Ride keeps working with the existing
   setting. A rider who wants BikeControl on the same Click turns the
   Zwift row off, because one controller accepts one BLE central.
3. BikeControl on the Steam Deck (AppImage) or on a phone on the same
   LAN can drive the game over OpenBikeControl, so Di2, AXS, and
   gamepads work without mapping every key by hand.
4. Native OpenBikeControl hardware, starting with the Stages SB200,
   connects over BLE or Wi-Fi without a vendor SDK.
5. Tests stay on `--no-bluetooth` and `--fake-trainer`. No test opens
   BlueZ or the public network. The codec and the mapping have unit
   tests with captured or hand-built byte vectors.
6. The frame loop never waits on BLE, mDNS, or TCP.
7. Zwift and OpenBikeControl share one apply path, one hold object,
   and one mapping table after each radio has been converted to a
   semantic control.

## Out of scope for the first ship

- Replacing the native Zwift controller path.
- OpenBikeControl as a trainer or resistance protocol.
- Custom button remapping UI. Defaults follow the tables below.
- Emotes, push-to-talk, map toggle, spectate, U-turn, join rider,
  change route, cruise control, take a break. Ignore those IDs.
- Certification with OpenBikeControl UG.
- Shipping BikeControl inside the game or the Flatpak.
- BikeControl Pro sitting in front of the trainer. Penguin Pass keeps
  its own trainer link.

Later slices, still in this plan: analog look-around, proportional
steering, direct gear set, runtime HUD toggle, manual screenshot,
previous workout interval if the session grows that call.

## Ownership

| Job | Crate | Existing symbol | Why this one |
| --- | --- | --- | --- |
| Byte codec, BLE, mDNS, TCP, sim | `pp-controllers` | `protocol.rs`, `ble.rs`, `sim.rs`, `ControllerLink`, `LinkState` | Already owns controller radio. `pp-ftms` is trainer GATT. |
| Semantic mapping | `pp-view` | `controllers.rs` `PadAction`, `map_event` | Already maps pads. Godot only paints and applies. |
| Settings key | `pp-session` | `Settings.zwift_controllers` | Same struct, same TOML load and save. |
| Drain, apply, toasts, prompts | `pp-godot` | `Game`, `apply_pad`, `PadBadge` | Already owns the controller link. |
| Player docs | `docs/` | `controllers.md`, `game.md`, `play.md` | Behaviour change updates the matching doc. |

`pp-controllers` today depends on `btleplug`, `tokio`, `uuid`, and
`futures-util`. The mDNS slice adds `mdns-sd = "=0.22.0"` to match
the rest of the workspace, and tokio `net` if it is not already on.
Do not add a second mDNS crate.

## DRY and objects

The first draft of this plan proposed `OpenBikeLink`, `SimOpenBike`,
`OpenBikeEvent`, a second `Game` field, and a second mapper. That
duplicates jobs the Zwift path already owns. The implementation
widens the existing objects instead.

### What to widen

| Existing | Widen how | Why a new parallel type is wrong |
| --- | --- | --- |
| `LinkState` | Reuse as-is for the OpenBikeControl radio | Idle / Scanning / Connecting / Connected / Failed / Unavailable already cover both radios. |
| `PadAction` | Add `SkipWorkout`, `WorkoutEasier`, `WorkoutHarder`, `NextTrack` already exists, later `Screenshot`, `ToggleHud`, `LookBehind`, `LookAround` | `apply_pad` already switches on this enum. A second action enum would need a second apply. |
| `map_event` | Take `&PadContext` instead of `riding` and `skip_shift` | The call already has three arguments. Workout, virtual shifting, and sim rider would make five. |
| `Settings` | Add `openbikecontrol: bool` | Same file, same default-false load. |
| `Snapshot` | Replace `controller_status: String` with `controller_status: ControllerStatus` holding Zwift and OpenBikeControl lines | A second string field on `Snapshot` is a near-copy. `Snapshot` already owns menu hardware status. |
| `InputMode` | Add `OpenBike` | Prompts already switch on this enum. Reusing `Zwift` would name the wrong buttons. |
| `PadBadge` | Drive it from either radio. Paint `Count(n)` as the real count | The HUD chip already means "a pad is linked". A second chip is clutter. |
| `PadBadge` count paint | `pad_label` currently maps `Count(_)` to `"2"` because Zwift is a pair | OpenBikeControl can connect more than two devices. Show the real count. |
| `apply_pad` | Handle the new `PadAction` variants | Both radios already end here. |
| `zwift_word` | Rename or widen to `link_word(&LinkState)` | The strings are not Zwift-specific. |
| `sync_zwift` / `poll_zwift` | Become `sync_pads` / `poll_pads` and drain both radios | Two poll functions would copy toast, input-mode, and hold logic. |

### What stays separate, and why

| New or kept | Checked | Why it stays |
| --- | --- | --- |
| Zwift `Button` | `pp_controllers::Button` | Names are Zwift bit names (`ShiftUpLeft`, `PowerUpRight`). OpenBikeControl IDs are semantic. Folding IDs into `Button` would mix two vocabularies. |
| Zwift `ControllerEvent` | same | Radio decode stays Zwift-shaped. Convert to `PadControl` in `pp-view`. |
| OpenBikeControl codec types | `protocol.rs` | Zwift frames are protobuf. OpenBikeControl frames are `(id, state)` pairs. One decoder cannot own both. |
| `ControllerLink` | Zwift trait | `discovered()` returns `DiscoveredController` with `DeviceKind` and `Side`. OpenBikeControl discovery has manufacturer, model, and transport. Widen `DiscoveredController` only if the scan list can show both without optional soup. Prefer `ControllerHub` on `Game` that owns the Zwift link and the OpenBikeControl link. `Game.controllers` today is one Zwift link. The hub is the object that owns both radios so `Game` does not grow a second loose field plus more bools. |
| OpenBikeControl sim | `SimControllers` | Same shape: no radio, `push`, `set_discovered`, `connect_all`. A second sim is justified because the event type differs. Share `LinkState` and the 512-event cap. Do not copy the queue logic; extract the cap into the existing queue helper if `ble.rs` `Shared` can be reused. |

### Objects the mapper and the frame loop need

`PadContext` lives in `pp-view`. `map_event` and the OpenBikeControl
mapper both take it.

| Field | Source today |
| --- | --- |
| `riding` | `shell.screen() == Screen::Riding` |
| `menu_open` | the inverse, plus pause and settings |
| `workout` | `session.play().workout.is_some()` |
| `powerup_held` | `session.play().powerup_held.is_some()` |
| `virtual_shifting` | `session.virtual_shifting_available()` |
| `sim_rider` | `session` has no connected trainer (`trainer` is none; status line `Simulated rider`) |
| `skip_shift` | `batch_has_paddle` for Zwift batches |

`PadHolds` lives on `Game` and replaces `pad_up`, `pad_down`,
`pad_brake`.

| Field | Meaning |
| --- | --- |
| `up` | Power or shift-up hold |
| `down` | Power or shift-down hold |
| `brake` | Digital brake hold, `0.0` or `1.0` |
| `brake_amount` | Analog brake `0.0..=1.0` when `0x1A` sends a strength |
| `lane_left` / `lane_right` | Held steer, for later hold-to-repeat |
| `look` | Look-behind or analog look, later slice |

`PadControl` is the semantic control both radios convert into before
the shared table runs: `ShiftUp`, `ShiftDown`, `PowerUp`, `PowerDown`,
`LaneLeft`, `LaneRight`, `Brake`, `Camera`, `NextTrack`, `Pause`,
`MenuUp`, `MenuDown`, `MenuLeft`, `MenuRight`, `Accept`, `Back`,
`Activate`, `SkipWorkout`, `WorkoutEasier`, `WorkoutHarder`.

Zwift conversion stays in `controllers.rs` and keeps the paddle /
shift-button rule. OpenBikeControl conversion maps IDs, then the same
`map_control(&PadControl, &PadContext)` produces `PadAction`. One
table. Two converters.

`ControllerHub` on `Game` owns:

- the Zwift `ControllerLink`
- the OpenBikeControl link
- `PadHolds`
- combined `LinkState` for the badge

`sync_pads` starts or stops each radio from its own setting and
`TrainerMode::Real`. `poll_pads` drains both, converts, maps, applies,
toasts, and releases holds.

### Cleanup that belongs in the same work

Do these when the slice already opens the file. Do not start a
drive-by rewrite of `game.rs`.

| Cleanup | Where | Why |
| --- | --- | --- |
| Stale "Nothing in the game calls it yet" | `docs/controllers.md` lines 4–6 | The game already polls Zwift controllers. |
| `map_event` argument list | `pp-view` `controllers.rs` | Fold `riding` and `skip_shift` into `PadContext` before adding OpenBikeControl flags. |
| Hardcoded release lists | `game.rs` `poll_zwift` | `PadHolds` clears from `PadAction` / release of the semantic control, not from a Zwift button match. |
| Loose hold bools | `Game` | One `PadHolds` object. |
| `zwift_word` | `game.rs` | Shared `link_word`. |
| `pad_label` `"2"` cap | `hud.rs` | Real count. |
| `PadBadge` comment "Zwift-controller chip" | `hud.rs` | The chip is any pad. |
| Two snapshot builders | `game.rs` `menu_snapshot`, `pp-godot` `menu.rs` `snapshot`, test snaps in `menu.rs` and `shell/tests.rs` | All of them construct `controller_status`. Widen the field in one place; update every constructor. |
| Smoke row index | `godot/tests/smoke.gd` | Adding a Hardware row shifts rider weight from 5 to 6. Update the comment and the extra `down`. |
| Menu order tests | `pp-view` `menu/` `grouped_rows_follow_section_order` | Assert OpenBikeControl sits under Zwift controllers. |
| `docs/menu_style_guide.md` | Menu layout and review gate. Hardware rows live in Settings, not a cleanup backlog. |
| `InputMode` parse | `prompts.rs` | `--input-mode openbike` for shots. |
| Shot helper | `debug_show_controllers` | Keep for Zwift shots. Add a sim path for the OpenBikeControl badge, or widen the helper to take which radio. |

## Architecture

```text
Settings: zwift_controllers and/or openbikecontrol, TrainerMode::Real
        │
        ├─ ControllerHub on Game
        │    ├─ Zwift ControllerLink (existing)
        │    └─ OpenBikeControl link
        │         BLE thread and, later, mDNS + TCP thread
        │
        └─ Game frame
             hub.drain both queues
             convert to PadControl
             map_control with PadContext
             apply_pad, PadHolds, set_brake
             optional haptic write queued back to the link
```

`--no-bluetooth` and `--fake-trainer` skip both OpenBikeControl
transports, the same way Zwift controllers already stay off unless
`TrainerMode::Real`. Headless smoke does not browse mDNS.

One physical device that advertises both BLE and mDNS is one logical
controller. Prefer BLE when both are up, because latency is lower.
Key the logical device by the mDNS TXT `id` when present, otherwise
by Bluetooth address. If BikeControl on this same machine advertises
mDNS, that is a valid path and does not need BLE.

Reconnect: a dropped BLE link is tried again about a second after the
device advertises, matching Zwift controllers. A dropped TCP link is
tried again while the mDNS record is still present. The scan and the
browse keep going until the handle is dropped.

Event queue: at most 512 events, drop the oldest, matching
`pp-controllers`.

Shutdown: BLE controller links drop their GATT sessions and release
scanner interest. The process-wide scanner in `ble_scan.rs` owns
discovery shutdown (drop the event stream, wait, stop discovery, drop
the adapter). TCP closes the socket on the background thread. Dropping
the game handle must not block the frame; if a join can stall, move
the drop onto a short helper thread the way `Session` drops a
`BleTrainer`.

## Codec

Put encode and decode in `pp-controllers`, with unit tests and no
I/O. Suggested files: `obc_protocol.rs`, `obc_ble.rs`, `obc_mdns.rs`.
Keep `protocol.rs` as the Zwift codec. Share `LinkState` and the
queue cap.

### Button state (`0x01`)

Input: one complete message. Output: a list of `(id, state)`.

Reject a message that is empty, whose first byte is not `0x01`, or
whose remaining length is odd. Ignore an unknown button ID. Do not
fail the rest of the message.

A notification is a full state snapshot of the controls that changed,
not an edge list. The decoder keeps the last state of each ID per
device and emits:

- digital press when state goes from `0x00` to `0x01`
- digital release when state goes to `0x00`
- analog sample when state is `0x02` or above, including repeats
- analog release when an analog ID returns to `0x00`

Held digital buttons do not repeat. `PadHolds` keeps the held set.

BikeControl and some firmware send several IDs in one press
(`0x01` Shift Up, `0x30` Increase Difficulty, `0x14` Select). The
codec emits every pair. The mapper picks one action from
`PadContext`. See Mapping.

### Device status (`0x02`)

Three bytes. Battery `0xFF` means no battery reading. `connected`
`0x00` means the bridge is up but the underlying remote is not ready;
treat that as a toast, keep the TCP link.

### App information (`0x04`)

Send immediately after BLE subscribe or TCP connect.

| Field | Value |
| --- | --- |
| Version | `0x01` |
| App ID | `penguin-pass` |
| App version | workspace `version` in the root `Cargo.toml`, truncated to 32 bytes |
| Button count | length of the supported list below, never `0` |

Supported IDs for the first playable slice:

`0x01` `0x02` `0x10` `0x11` `0x12` `0x13` `0x14` `0x15` `0x16`
`0x18` `0x19` `0x1A` `0x30` `0x31` `0x32` `0x33` `0x34` `0x35`
`0x40` `0x50` `0x51` `0x52`

Add `0x03`, `0x1B`, `0x1C`, `0x24`, `0x36`, `0x44` when those slices
land. Listing an ID tells the device it may send that control.
Devices that never receive app info assume every ID is supported, so
sending the list is worth doing.

Keep App ID plus version short. The spec warns that a full app-info
payload can exceed the default 23-byte ATT MTU. If a write fails,
retry after the connection settles; a missing app-info write must not
drop the button subscription.

### Haptics (`0x03`)

Optional. After a successful shift, send pattern `0x01` (short),
duration `0`, intensity `0` (device defaults). After a refused action,
pattern `0x07` (error) is allowed. Writes go on the background
thread. The frame loop only queues the request. A device without a
motor still accepts the write.

### BLE GATT

| UUID | Role |
| --- | --- |
| `d273f680-d548-419d-b9d1-fa0472345229` | Service. Software match on the shared advertisement table. |
| `d273f681-d548-419d-b9d1-fa0472345229` | Button state, read and notify. Subscribe. |
| `d273f682-d548-419d-b9d1-fa0472345229` | Haptics, write. Optional. |
| `d273f683-d548-419d-b9d1-fa0472345229` | App info, write. Optional. |

Discovery uses the service UUID. The spec forbids relying on
manufacturer data. The Zwift scan matches manufacturer id 2378. A
device that advertises the OpenBikeControl service is an
OpenBikeControl device even when the name is empty.

Also read Battery Service `0x180F` / `0x2A19` when present, and
Device Information `0x180A` for manufacturer and model, for the scan
list and the toast. Missing DIS fields are fine.

No `RideOn` handshake. Connect, discover, subscribe, write app info.

One BLE central per peripheral. If BikeControl already holds a Zwift
Click, Penguin Pass will not see that Click on the Zwift scan. That
is expected.

Zwift controllers and OpenBikeControl BLE each read the shared table
and match in software: Zwift manufacturer id 2378, and the
OpenBikeControl service in services or service data (including scan
response). A UUID-only BlueZ filter is not used; it can hide a device
that only puts the UUID in the scan response.

A Stages SB200 may advertise OpenBikeControl and also look like a
trainer. The trainer list still requires Fitness Machine, Cycling Power,
or FE-C. The OpenBikeControl list still requires the OpenBikeControl
service. The two lists can show the same address for two different jobs.

### mDNS TXT

| Key | Use |
| --- | --- |
| `version` | Protocol version, expect `1` |
| `id` | Stable device id |
| `name` | Display name |
| `service-uuids` | Capability list |
| `manufacturer` | Display |
| `model` | Display |

Connect to the resolved IPv4 address and port. Prefer IPv4, matching
Cast. Tailscale does not carry multicast, so a rider on a tailnet
has no address editor in the first slice. If LAN discovery fails,
BLE remains. An address row can come later if riders need it.

Guest Wi-Fi isolation blocks mDNS. The settings detail line should
say the remote and the Deck need the same trusted LAN.

### TCP framing

BLE notifications are already framed. TCP is a byte stream, and the
published spec has no length prefix and no delimiter. Button IDs
overlap message type bytes (`0x02` is both Device Status and Shift
Down), so a concatenated stream cannot be split by looking at the
next type byte.

The official Python example reads a type byte and then a fixed extra
chunk. That is not safe for production.

Implementation rule until a capture proves otherwise:

1. Buffer inbound bytes on the TCP thread.
2. Parse one message from the front when the type and length are
   known: `0x02` is 3 bytes; `0x04` is length-prefixed; `0x03` is 4
   bytes if it ever arrives from a device.
3. For `0x01`, treat one TCP read that starts with `0x01` and has
   odd length as one button-state message. That matches a peer that
   writes one message per send.
4. If a read concatenates two messages, log the bytes, drop the
   buffer, and keep the connection. Do not guess.
5. Before calling mDNS done, capture BikeControl Linux AppImage
   traffic on localhost and a Stages SB200 if one is available.
   Record whether each write is one message. If BikeControl length-
   prefixes or otherwise frames, follow the capture and update this
   page.

This is the main protocol risk. BLE can ship before TCP framing is
proven. mDNS stays behind the same setting but can land in a later
slice.

## Analog encodings

The mapper converts these to game units. The codec only splits bytes.

| ID | `0x00` | `0x01` | Analog |
| --- | --- | --- | --- |
| `0x03` Gear Set | no change | no-op | `state - 1` is the 1-based gear. Clamp to `1..=24`. |
| `0x04` Chainring Set | no change | no-op | Front ring index. First slice ignores; flat `0x03` is enough if the device also sends it. |
| `0x05` Cassette Set | no change | no-op | Rear cog index. Same as chainring. |
| `0x1A` Brake | release | full brake `1.0` | `(state - 1) / 100`, clamp to `1.0`. Values above `0xC9` count as `1.0`. Two-lever 200% still clamps to one brake. |
| `0x1B` Steering Angle | unavailable, fall back to digital steer | no-op | `(state - 0x80) * 0.5` degrees, right positive, clamp ±63°. Later slice maps angle onto lane slots. |
| `0x1C` Look Around | not looking | no-op | `(state - 0x80) / 126` in `-1..=1`. Later slice feeds camera free look. |
| `0x20` Emote | ignore | ignore | ignore |
| `0x3C` Cruise | ignore | ignore | ignore |
| `0x40` Camera | no change | cycle | Map `0x02`..=`0x06` onto chase, scenic, handlebars, drone, helicopter. Unknown values cycle. |

Digital IDs treat any state other than `0x00` as down for hold
tracking, and fire the action on the press edge.

## Mapping

`pp-view` owns the mapping. Input is one semantic control plus
`PadContext`. Output is zero or one `PadAction`. Analog brake writes
`PadHolds.brake_amount` and does not need a new action if `apply_pad`
already sets brake from holds. Prefer: mapper returns `PadAction::Brake`
for digital, and a small `PadAnalog` on the same result object for
brake amount, steer angle, and look. Do not add `map_event_with_brake`
as a second function.

When one press carries several IDs, apply this priority and ignore
the rest of that press:

1. Menu open: Select, Back, Up, Down, Left, Right, Menu, Pause,
   Shift as menu up/down.
2. Riding, virtual shifting available: Shift Up / Shift Down / Gear
   Set.
3. Riding, workout running: Increase / Decrease Difficulty, Skip
   Interval, Pause, Resume.
4. Riding, simulated rider: Increase / Decrease Difficulty as power
   up / down.
5. Riding: Steer, Brake, Camera, Power-up, Music, Screenshot, HUD.

That priority is why a BikeControl plus-button that sends Shift Up
and Increase Difficulty and Select still does the right thing in
each screen.

If both `0x1B` and `0x18`/`0x19` arrive from the same device while
the angle is available, use the angle and ignore the digital steer
for that sample. First playable slice can ignore `0x1B` and keep
digital steer.

### Riding, OpenBikeControl IDs

| ID | Name | `PadControl` / action |
| --- | --- | --- |
| `0x01` | Shift Up | Virtual gear up when `virtual_shifting`; otherwise power up when `sim_rider`; otherwise workout harder when `workout`; otherwise no-op |
| `0x02` | Shift Down | Same, opposite |
| `0x03` | Gear Set | Later: absolute gear. First slice: ignore unless it is easy to add `Session` set-gear by widening `shift_virtual_gear` into a set that already clamps |
| `0x04` | Chainring Set | Ignore in first slice |
| `0x05` | Cassette Set | Ignore in first slice |
| `0x10` | Up | Power up when `sim_rider`; workout harder when `workout`; otherwise no-op |
| `0x11` | Down | Power down / workout easier, same rule |
| `0x12` | Left | Lane left while riding. Spec also says look left; lanes win, matching Zwift Left |
| `0x13` | Right | Lane right |
| `0x14` | Select | `Activate` when a power-up is held; otherwise no-op while riding |
| `0x15` | Back | No-op while riding. Brake is `0x1A` |
| `0x16` | Menu | Pause menu |
| `0x17` | Home | Open pause menu, same as Menu. A later slice can jump to title if that is useful |
| `0x18` | Steer Left | Lane left |
| `0x19` | Steer Right | Lane right |
| `0x1A` | Brake | Analog or digital brake through `PadHolds` |
| `0x1B` | Steering Angle | Later: lane from angle. First slice: ignore |
| `0x1C` | Look Around | Later: camera yaw. First slice: ignore |
| `0x20` | Emote | Ignore |
| `0x21` | Push to Talk | Ignore |
| `0x24` | Screenshot | Later: write a PNG through the existing screenshot path. First slice: ignore |
| `0x30` | Increase Difficulty | Workout `+5` when `workout`; otherwise power up when `sim_rider` |
| `0x31` | Decrease Difficulty | Workout `−5` or power down |
| `0x32` | Skip Interval | `skip_workout_step` when `workout` |
| `0x33` | Pause | Pause menu |
| `0x34` | Resume | Close pause if it is open |
| `0x35` | Lap | No-op. Laps are automatic on closed courses |
| `0x36` | Previous Interval | No-op until `Session` can step backward |
| `0x37` | U-Turn | No-op. Reverse is a course pick, not a ride action |
| `0x38` | Change Mode | No-op. ERG follows the workout |
| `0x39` | Take a break | Pause menu |
| `0x3A` | Join another rider | No-op |
| `0x3B` | Change route | No-op while riding. Pause already has course pick |
| `0x3C` | Cruise Control | No-op |
| `0x40` | Camera View | Cycle, or pick a view from the analog value |
| `0x44` | HUD Toggle | Later: flip the same visibility `present` already uses. First slice: ignore |
| `0x45` | Map Toggle | No-op. No ride map overlay |
| `0x46` | Spectate | No-op |
| `0x50` | Power-up 1 | Activate held power-up |
| `0x51` | Power-up 2 | Same activate. One held slot |
| `0x52` | Power-up 3 | Same activate |
| `0x60`–`0xFF` | Reserved / custom | Ignore |

Music: the protocol has no Next Track ID. Zwift Z already skips a
track. Map OpenBikeControl `0x12`/`0x13` to lanes, not music. A
device can send a custom ID in `0x80`–`0x9F` later. First slice does
not invent a music mapping. If BikeControl users need next track,
document that they can bind a key in BikeControl Local mode, or add
a custom ID after riders ask.

Look behind: no standard ID. Ignore until a custom mapping exists.
Keyboard Q and Deck LB stay.

### Menus, title, pause, settings, pairing, summary

`riding` is false on every shell screen. The same table runs.

| ID | Action |
| --- | --- |
| `0x10` / `0x01` / `0x30` | Menu up |
| `0x11` / `0x02` / `0x31` | Menu down |
| `0x12` / `0x18` | Menu left |
| `0x13` / `0x19` | Menu right |
| `0x14` | Accept |
| `0x15` | Back |
| `0x16` / `0x17` / `0x33` / `0x34` | Open or close the menu. Resume closes pause |
| `0x1A` | No-op in menus |
| `0x32` | No-op in menus. Skip stays a pause-menu row as well |
| `0x40` | No-op in menus |
| `0x50`–`0x52` | No-op in menus |

Title, course list, workout picker, ride-together hub, and summary
all use this menu table. Pairing lists use up / down / accept / back.

### Pause menu extras

Skip workout is a pause row today. `0x32` while riding skips without
opening pause. `0x32` while pause is open can still skip if the
workout is running, because that matches the pause action. Prefer
that over a no-op.

### Zwift mapping stays

Do not rewrite the Zwift table in the first OpenBikeControl slice
except to feed it `PadContext` and `PadControl`. Current Zwift
behaviour, for the shared table to preserve:

| Zwift control | Riding | Menu |
| --- | --- | --- |
| Left / Right | Lane | Menu left / right |
| Up / Down | Power | Menu up / down |
| A | Power-up | Accept |
| B | Brake hold | Back |
| Y | Camera | |
| Z | Next track | |
| On/Off | Pause | |
| Plus, right shifts, right paddle | Gear up, else power up | |
| Minus, left shifts, left paddle | Gear down, else power down | |

A Play paddle at exactly ±100 also emits a shift button. Apply the
paddle or the button, not both. That rule stays on the Zwift
converter, not on the shared table.

### Keyboard, Deck, Zwift, OpenBikeControl

| Action | Keyboard | Steam Deck | Zwift | OpenBikeControl |
| --- | --- | --- | --- | --- |
| Power up / down | Up, W / Down, S | D-pad, triggers | Up / Down, or +/− when that is power | `0x10`/`0x11`, or `0x30`/`0x31`, or shift when that is power |
| Lane | Left, A / Right, D | D-pad, left stick | Left / Right | `0x12`/`0x13` or `0x18`/`0x19` |
| Gear | `,` / `.` | | Shift buttons and paddles | `0x01`/`0x02`, later `0x03` |
| Power-up | Space, E | X | A | `0x14` or `0x50`–`0x52` |
| Camera | C | Y | Y | `0x40` |
| Next track | N | Right shoulder | Z | none in first slice |
| Brake | B hold | B hold | B hold | `0x1A` hold or analog |
| Menu | Esc | Start | On/Off | `0x16` or `0x33` |
| Workout intensity | `[` / `]` | | | `0x30`/`0x31` |
| Skip workout step | Pause row | Pause row | | `0x32` |
| Look around | IJKL, drag | Right stick | | later `0x1C` |
| Look behind | Q | LB | | none |
| Menu move / select / back | Arrows, Enter, Esc | D-pad, A, B | Pad, A, B | `0x10`–`0x15` |

### Holds, brake, disconnect

Digital power and shift set `PadHolds.up` / `down` on press and clear
them on release, matching today. Analog brake writes
`brake_amount` until release or disconnect. Digital brake writes
`1.0`.

`Game` already does, each riding frame:

```text
braking = keyboard brake OR pad_brake
set_brake(1.0 or 0.0)
```

Widen that to `set_brake(max(keyboard, PadHolds.brake_amount))` so
analog OpenBikeControl brake and digital B share one call.

On OpenBikeControl disconnect, clear that device's holds. If another
pad is still holding brake, keep brake. `PadHolds` should count
holders or key holds by device id. A single bool is enough for the
first slice if only one OpenBikeControl device is typical; document
the multi-device case and use a small held-set if two devices can
connect in slice 5.

Leaving the riding screen already clears `pad_brake` and
`set_brake(0.0)`. Clear `PadHolds` on the same path.

### Edges and repeats

Digital press fires once. Lane on keyboard is one slot per
`just_pressed`. Zwift lane is one slot per press. OpenBikeControl
lane matches that. Hold-to-repeat for lanes can come later through
`MenuHold` / the existing hold timer; do not invent a second timer.

Workout and power nudges fire on press. Power hold-to-repeat already
lives in `poll_keys` through `pad_up` / `pad_down`. Point those at
`PadHolds`.

`0x30` / `0x31` must honour every press. The spec forbids coalescing
rapid difficulty presses. The mapper does not debounce them.

## Settings and screens

Add `openbikecontrol` beside `zwift_controllers` on `Settings`.
Default `false` until a real device has been ridden. A missing key
loads `false` through `#[serde(default)]`. Save already writes the
whole struct with `toml::to_string_pretty`. Load also walks keys in
`notes_from`; add an `expect_bool` arm next to `zwift_controllers`.
Update the header comment block, `Default`, and the round-trip tests
that mention `zwift_controllers`.

Settings Hardware section, immediately under Zwift controllers:

```text
OpenBikeControl    On/Off
```

Detail line: `Look for OpenBikeControl remotes over Bluetooth and the local network. BikeControl can bridge Di2, AXS, and Zwift controllers.`

When the row is on, show a short status under it, same pattern as
today's Zwift note: `scanning`, `1 connected`, `unavailable`.
`ControllerStatus` on `Snapshot` carries both lines. `zwift_note`
becomes a shared note helper that reads the matching field.

`--no-bluetooth` shows `unavailable`. The first slice can treat the
whole row as unavailable in that mode, even after mDNS exists, so
tests stay quiet.

Toasts: `{name} connected` / `{name} disconnected`, three seconds,
same as Zwift. One toast helper on `poll_pads`.

HUD pad badge: `PadBadge` already means a pad. Combine both radios:
Off only when both settings are off; Unavailable when the enabled
radios cannot start; Count is the sum of connected devices; Scanning
otherwise. `debug_show_controllers` still drives the Zwift sim for
shots. Shot tests that assume a Zwift pair still pass if the badge
count paint is fixed to show the real number: two devices still
read `"2"`.

Prompts: `InputMode::OpenBike` with chips such as `[Shift] Gear`,
`[Steer] Lane`, `[Brake] Brake`, `[Menu] Menu`. Keyboard chips that
currently mention Zwift can add OpenBikeControl in a later copy
pass. After an OpenBikeControl press, set `input_mode` to
`OpenBike`, the same way a Zwift press sets `Zwift`.

`--input-mode` parse gains `openbike`.

Menu layout follows [menu_style_guide.md](menu_style_guide.md):
Hardware section, row height 48, status as secondary text, review
gate before calling the menu done. Adding a row changes
`MAIN_ROW_COUNT` automatically. Smoke and any hardcoded down-counts
do not.

## What and where to change

Every path below is a real call site found in this checkout. A slice
touches only the rows it owns.

### `pp-controllers`

| File | Change |
| --- | --- |
| `src/lib.rs` | Crate comment. Export codec, spawn, hub types. Keep Zwift exports. |
| `src/protocol.rs` | Unchanged Zwift codec. |
| `src/obc_protocol.rs` | New codec. Tests. |
| `src/ble.rs` | Zwift radio stays. Shared queue helper if extracted. |
| `src/obc_ble.rs` | OpenBikeControl BLE. Same shutdown order. |
| `src/obc_mdns.rs` | Slice 6. |
| `src/sim.rs` | Zwift sim stays. OpenBikeControl sim beside it, sharing `LinkState`. |
| `src/bin/pp-controller-scan.rs` | Also list OpenBikeControl advertisements. |
| `Cargo.toml` | `mdns-sd` on the mDNS slice only. |

### `pp-view`

| File | Change |
| --- | --- |
| `src/controllers.rs` | `PadContext`, `PadControl`, widen `PadAction`, `map_event` takes context, OpenBikeControl converter, shared `map_control`. Tests. |
| `src/menu.rs` | `MainRow` for OpenBikeControl, `SECTIONS`, toggle, line, detail, `Snapshot.controller_status` widened, tests, every `Snapshot { ... }` literal. |
| `src/prompts.rs` | `InputMode::OpenBike`, chips, footer, parse, tests. |
| `src/shell/tests.rs` | Test `Snapshot` constructor. |
| `src/launch.rs` | `--input-mode openbike` through existing parse. |
| `src/lib.rs` | Comment only if the module blurb changes. |
| `src/hold.rs` | Reuse for later lane hold. No change in slice 5 unless lane hold ships. |

### `pp-session`

| File | Change |
| --- | --- |
| `src/settings.rs` | Field, default, header comment, `notes_from`, tests. |
| `src/session.rs` | Optional later: absolute gear set by widening `shift_virtual_gear`. `skip_workout_step` and `set_workout_bias` already exist. `set_brake` already takes `0.0..=1.0`. |
| `src/play.rs` | No change. `PlayView` already has `workout` and `powerup_held`. |

### `pp-godot`

| File | Change |
| --- | --- |
| `src/game.rs` | `ControllerHub`, `PadHolds`, `sync_pads`, `poll_pads`, widen `apply_pad`, analog brake in the ride frame, `PadContext` from session and shell, input mode, badge, `debug_show_controllers`, both snapshot builders. |
| `src/menu.rs` | Pass widened `controller_status` into `Snapshot`. |
| `src/hud.rs` | `PadBadge` comment, `pad_label` real count, `pad_width` if the label grows. |
| `src/launch.rs` | No new flag required. `--no-bluetooth` already forces controllers off through `TrainerMode`. |
| `src/input_map.rs` | No OpenBikeControl keys. Radio is not Godot input. |

### Tests and tools

| File | Change |
| --- | --- |
| `godot/tests/smoke.gd` | Extra `down` after the new Hardware row. Comment on rider weight index. |
| `godot/tests/shot.gd` | Badge shot still uses `debug_show_controllers("2")`. |
| `./x` `controllers` | Scan binary prints the new lines. Usage text if the binary help changes. |

### Docs, same slice as the behaviour

| File | Change |
| --- | --- |
| `docs/controllers.md` | Fix stale intro. Add OpenBikeControl section or point here. |
| `docs/openbikecontrol-implementation.md` | Record hardware results. |
| `docs/game.md` | Action table column. |
| `docs/play.md` | Controls paragraph and table. |
| `docs/session.md` | Settings table and missing-key sentence. |
| `docs/ui.md` | Menu chip prompt strings if they change. |
| `docs/trainers.md` | Pointer under the Zwift controllers bullet. |
| `docs/bluetooth.md` | One sentence: controller scan also watches the OpenBikeControl service. |
| `docs/roadmap.md` | Checklist item. |
| `docs/menu_style_guide.md` | Menu layout and review gate. |
| `AGENTS.md` | Crate blurbs, `controllers.rs` line, table row. |
| `README.md` | Player summary when the feature ships. |
| `docs/steam-store-copy.md` | After hardware is confirmed. |

## Scan tool

`./x controllers` today lists Zwift advertisements. Extend
`pp-controller-scan` so it also prints peripherals that advertise
`d273f680-…` and, after slice 6, mDNS names for
`_openbikecontrol._tcp.local.`. Read-only: list, do not connect,
unless `--connect` is passed later. Tests do not run this binary
against a real adapter.

## Coexistence

| Rider setup | What to turn on |
| --- | --- |
| Zwift Click / Play / Ride, no BikeControl | Zwift controllers. OpenBikeControl optional. |
| BikeControl holding the Click, talking OpenBikeControl to the game | OpenBikeControl. Zwift controllers off, so two centrals do not fight. |
| BikeControl Local mode typing keys | Neither row required. Keys already work. Native OpenBikeControl still avoids window focus and uses semantic IDs. |
| Stages SB200 | OpenBikeControl. Trainer row still pairs the bike as a trainer if it speaks FTMS. |
| Di2 or AXS through BikeControl | OpenBikeControl. |
| Trainer | Unchanged. |

Discovery contention is handled by one shared scanner with one empty
BlueZ filter. Lists are software filters on the live table. mDNS browse
for OpenBikeControl stays separate from BLE discovery.

## Agent chunks

One focused task per agent. Two agents never edit the same file in
the same wave. A later wave starts only after the waves it depends
on have landed. Each agent gets the goal, the files it may touch,
the files it must not touch, and the test command.

Mechanical Rust, tests, and docs can go to a fast coding agent.
BLE bring-up on the Deck stays with whoever can run the radio.
Visual work is not in this plan.

### Wave 1 — start together

These six chunks share no files.

| Chunk | Agent job | Touch only | Depends on | Verify |
| --- | --- | --- | --- | --- |
| W1-A Codec | Decode and encode `0x01`–`0x04` and the analog scales. Unit tests. No radio. | `crates/pp-controllers/src/obc_protocol.rs` (new), `crates/pp-controllers/src/lib.rs` (mod + exports only) | nothing | `CRATE=pp-controllers ./x test` |
| W1-B Mapping | `PadContext`, `PadControl`, widen `PadAction`, `map_event` takes context, OpenBikeControl converter, `map_control`. Keep Zwift tests passing. | `crates/pp-view/src/controllers.rs` | nothing | `CRATE=pp-view ./x test` |
| W1-C Settings key | Add `openbikecontrol` default false, load, save, `notes_from`, tests. | `crates/pp-session/src/settings.rs`, `docs/session.md` | nothing | `CRATE=pp-session ./x test` |
| W1-D Prompts | `InputMode::OpenBike`, chips, footer, `--input-mode openbike`. | `crates/pp-view/src/prompts.rs`, `crates/pp-view/src/launch.rs` | nothing | `CRATE=pp-view ./x test` |
| W1-E HUD badge paint | Paint `PadBadge::Count(n)` as the real count. Fix the Zwift-only comment. | `crates/pp-godot/src/hud.rs` | nothing | `./x typecheck` |
| W1-F Stale controllers intro | Replace "Nothing in the game calls it yet" with the current Zwift wiring. | `docs/controllers.md` | nothing | read the page |

W1-B and W1-D both live in `pp-view` but different files, so they
can run together. Do not let either agent open `menu.rs`.

W1-A owns `pp-controllers/src/lib.rs` in this wave. No other wave-1
agent touches that crate.

### Wave 2 — after wave 1

These four chunks share no files. W2-A needs W1-A. W2-C needs W1-C.

| Chunk | Agent job | Touch only | Depends on | Verify |
| --- | --- | --- | --- | --- |
| W2-A Sim | OpenBikeControl sim, reuse `LinkState`, queue cap, tests. | `crates/pp-controllers/src/obc_sim.rs` (new), `lib.rs`, `sim.rs` only if a shared helper is extracted | W1-A | `CRATE=pp-controllers ./x test` |
| W2-B Scan list | Print OpenBikeControl BLE advertisements from the existing scan binary. Read-only. | `crates/pp-controllers/src/bin/pp-controller-scan.rs` | W1-A for the service UUID constant | build the bin |
| W2-C Settings row | Hardware row, toggle, detail, widen `Snapshot.controller_status` to `ControllerStatus`, update every `Snapshot { ... }` in `pp-view`. | `crates/pp-view/src/menu/`, `crates/pp-view/src/shell/tests.rs` | W1-C | `CRATE=pp-view ./x test` |
| W2-D Player docs draft | Add the OpenBikeControl column and paragraphs, marked as landing with the BLE path. | `docs/game.md`, `docs/play.md`, `docs/ui.md`, `docs/trainers.md`, `docs/bluetooth.md` | nothing, but ship with wave 3 | read the pages |

W2-B must not edit `lib.rs` if W2-A is still running. If the UUID
is already exported by W1-A, W2-B can run beside W2-A. If W2-A
still holds `lib.rs`, run W2-B after W2-A.

W2-C must not edit `settings.rs`. The field already exists.

### Wave 3 — BLE radio, then stop

One agent. This is the first chunk that opens BlueZ.

| Chunk | Agent job | Touch only | Depends on | Verify |
| --- | --- | --- | --- | --- |
| W3-A BLE | Scan, connect, subscribe, app-info write, reconnect, BlueZ shutdown order. No game wiring. | `crates/pp-controllers/src/obc_ble.rs` (new), `lib.rs`, `Cargo.toml` only if a dependency is missing | W1-A, W2-A | `CRATE=pp-controllers ./x test`. Manual Deck scan is separate. |

### Wave 4 — Godot wiring, sequential

`game.rs` is one file. These run one after another, not in parallel.

| Chunk | Agent job | Touch only | Depends on | Verify |
| --- | --- | --- | --- | --- |
| W4-A Hub and holds | `ControllerHub`, `PadHolds`, `sync_pads`, `poll_pads`, widen `apply_pad`, analog brake, `PadContext` from session and shell, input mode, badge combine, `--no-bluetooth` stays off. | `crates/pp-godot/src/game.rs` | W1-B, W1-D, W1-E, W2-A, W3-A | `./x typecheck`, `./x smoke` |
| W4-B Godot menu snapshot | Pass `ControllerStatus` into the settings snapshot. | `crates/pp-godot/src/menu.rs` | W2-C | `./x typecheck` |
| W4-C Smoke row walk | Extra Settings `down` after the new Hardware row. | `godot/tests/smoke.gd` | W2-C | `./x smoke` |

W4-B and W4-C do not touch `game.rs`, so they can run beside each
other after W4-A if W4-A did not already edit those files. Prefer
W4-A first so smoke sees the live row.

### Wave 5 — mDNS, after BLE works

| Chunk | Agent job | Touch only | Depends on | Verify |
| --- | --- | --- | --- | --- |
| W5-A Capture | Capture BikeControl TCP writes on localhost. Record framing. Update this plan. No production code. | this doc, a capture note | W3-A | capture exists |
| W5-B mDNS + TCP | Browse, connect, framed read, localhost mock tests. | `obc_mdns.rs` (new), `lib.rs`, `Cargo.toml` (`mdns-sd`) | W5-A, W3-A | `CRATE=pp-controllers ./x test` |
| W5-C Scan mDNS | Print `_openbikecontrol._tcp.local.` names. | `pp-controller-scan.rs` | W5-B | build the bin |

W5-B and W5-C both want the scan binary or `lib.rs`. Run W5-C after
W5-B.

### Wave 6 — after the playable BLE path

One concern each. `game.rs` chunks stay sequential.

| Chunk | Agent job | Touch only | Depends on |
| --- | --- | --- | --- |
| W6-A Haptics | Queue `0x03` writes after a shift. | `obc_ble.rs`, later `obc_mdns.rs`, `game.rs` | W4-A |
| W6-B Battery | Show battery on `ControllerStatus`. | codec already decoded; `game.rs`, `menu.rs` | W4-A, W2-C |
| W6-C Direct gear | Widen `shift_virtual_gear` into an absolute set. Map `0x03`. | `session.rs`, `controllers.rs`, `game.rs` | W4-A |
| W6-D Steer angle | Map `0x1B` onto lane slots. | `controllers.rs`, `game.rs` | W4-A |
| W6-E Look around | Map `0x1C` onto camera free look. | `controllers.rs`, `game.rs` | W4-A |
| W6-F Screenshot | Map `0x24` onto the existing PNG path. | `game.rs` | W4-A |
| W6-G HUD toggle | Map `0x44` onto the visibility `present` already uses. | `game.rs` | W4-A |
| W6-H Ship docs | `README.md`, `roadmap.md`, `AGENTS.md`, store copy after hardware checks. | those docs | W4-A and hardware notes |

W6-C through W6-G all touch `game.rs` or `controllers.rs`. Run them
one at a time.

### What cannot go in parallel

- Any two agents on `game.rs`
- Any two agents on `pp-controllers/src/lib.rs`
- Menu row and settings key, until the key exists
- BLE wiring in `game.rs` before the BLE link exists
- mDNS before TCP framing is captured
- Docs that describe shipped behaviour before wave 4 lands, except
  the W2-D draft marked as pending

### Suggested first handoff

Start wave 1 now: W1-A, W1-B, W1-C, W1-D, W1-E, and W1-F together.
That is six agents, six disjoint file sets, no radio, no `game.rs`.

## Implementation slices

One concern per slice. Slices that touch `game.rs` or `settings.rs`
run one after another. Each slice updates the matching doc. Agent
waves above are the handoff form of these slices.

Cleanup that a slice opens rides with that slice. Slice 4 folds
`map_event` onto `PadContext` because that file is already open.
Slice 5 folds holds, poll, badge count, and smoke index because
those files are already open.

### Slice 1 — Codec

`pp-controllers`: decode and encode `0x01`–`0x04`, analog scales for
brake, gear set, steer angle, look-around, cruise, camera. Unit
tests with the examples from the spec, including a multi-ID press
`[0x01, 0x01, 0x01, 0x30, 0x01, 0x14, 0x01]`, a truncated pair, and
an unknown ID. No radio.

### Slice 2 — OpenBikeControl sim and link shape

Reuse `LinkState`. Sim with `push` and `drain_events`. Tests for
connect, drain, queue cap. Still no radio. Do not add a second
lifecycle enum.

### Slice 3 — BLE

Background scan, connect, subscribe, app-info write, reconnect,
BlueZ shutdown order. Scan binary lists OpenBikeControl
advertisements. Manual check on the Deck with BikeControl or a
phone simulator.

### Slice 4 — Mapping

Widen `PadAction`. Add `PadContext` and `PadControl`. Change
`map_event` to take `&PadContext`. Add the OpenBikeControl
converter and `map_control`. Unit tests for riding, menu, workout,
virtual shifting, simulated rider, brake analog, multi-ID plus
button, and the existing Zwift cases still passing through the
widened `map_event`.

### Slice 5 — Setting, hub, frame loop, prompts, cleanup

`openbikecontrol` in settings. Hardware row. `ControllerHub`.
`PadHolds`. `sync_pads` / `poll_pads`. Analog brake. New input
mode. Badge count paint. Smoke row walk. `--no-bluetooth` leaves
both radios unspawned.

This slice is the first playable BLE path.

### Slice 6 — mDNS and TCP

Browse, connect, framed read, status messages, reconnect. Capture
BikeControl TCP writes first. Local mock for tests: a thread that
listens on localhost and writes scripted frames. No public network.

### Slice 7 — Haptics and battery

Queue haptic writes. Show battery on the status line when `0x02` or
`0x2A19` reports it. Widen `ControllerStatus`, do not add a second
menu field.

### Slice 8 — Later controls

Each is its own slice: direct gear set, steering angle to lane,
look-around, screenshot, HUD toggle, previous interval if the
session grows it.

### Slice 9 — Docs and store copy

When slice 5 ships, update the doc list in "What and where to
change". Store copy waits until hardware is confirmed.

## Tests

| Check | Command |
| --- | --- |
| Codec and sim | `CRATE=pp-controllers ./x test` |
| Mapping and menu row | `CRATE=pp-view ./x test` |
| Settings load | `CRATE=pp-session ./x test` |
| Format and clippy | `./x lint` |
| Types | `./x typecheck` |
| Game still loads | `./x smoke` with `--no-bluetooth --fake-trainer` |
| Menu row walk | smoke already opens Settings and steps rows |

A mapping test names the button ID and the `PadContext` fields. A
codec test names the spec example bytes. A Zwift mapping test still
passes after `map_event` takes `PadContext`.

No test calls `spawn` of the real BLE or mDNS link.

## Hardware checks

Do these on the Steam Deck after slice 5, and again after slice 6.
Record the result on this page.

1. BikeControl Linux AppImage, Network or OpenBikeControl method,
   Deck as the trainer app. Shift, steer, brake, pause, menu.
2. BikeControl on a phone, same LAN, mDNS. Same buttons.
3. Native Zwift Click with Zwift controllers on and OpenBikeControl
   off. Unchanged.
4. Same Click with BikeControl holding it and OpenBikeControl on.
   Zwift row off. Buttons arrive once.
5. Trainer still connects and grade still follows the road while
   OpenBikeControl is scanning.
6. Heart-rate strap still connects.
7. `--no-bluetooth --fake-trainer` never opens a scan.
8. Drop the remote: toast, brake released, reconnect when it
   advertises again.
9. Stages SB200, if one is available: shifters, brakes, buttons.
   Trainer pairing still works.
10. Flatpak: Bluetooth and LAN still allowed. Note any missing
    permission in [flatpak.md](flatpak.md).
11. Settings smoke: rider weight still steps after the new row.
12. Analog brake, if the device sends `0x1A` strength, scales
    `set_brake`.

## Risks

| Risk | What to do |
| --- | --- |
| TCP has no length prefix | BLE first. Capture BikeControl. Do not guess concatenated frames. |
| Shared discovery table | Trainer, strap, Zwift, and OpenBikeControl BLE lists read one scanner table. mDNS stays separate. |
| One central per Zwift remote | Document the two settings. Do not auto-connect both paths to the same Click. |
| Multi-ID presses | Context priority in the mapper. Tests for the three-ID plus button. |
| App-info larger than default MTU | Short app id. Button notify must survive a failed app-info write. |
| BikeControl Pro sitting on the trainer | Out of scope. Penguin Pass keeps its own trainer link. |
| Spec drift | Pin the protocol repo revision in `controllers.md` when the codec lands, the same way the Zwift layout pins a commit. |
| `controllers.md` stale intro | Fix that sentence when touching the file. |
| Smoke hardcoded row index | Update `smoke.gd` in the settings slice. |
| `PadBadge` count paint | Fix `"2"` cap in the HUD slice. |
| Duplicate mapper / link / holds | Follow the DRY table. Review rejects a second `apply_*` or a second status string. |

## Done when

Shipped in the game:

- Codec, sim, mapping, and settings tests
- Zwift mapping through `PadContext` and `map_event_with_context`
- Bluetooth LE OpenBikeControl (`spawn_ble_openbike`)
- mDNS and TCP (`spawn_mdns_openbike`)
- Hardware setting, default off
- Shared holds, badge, and apply path with the Zwift radios
- Haptic writes after a shift
- Battery on the settings status when the remote reports charge
- Later IDs: Gear Set, Steering Angle, Look Around, Screenshot, HUD
  Toggle
- Player docs name the setting, both transports, and that a first
  hardware ride is still pending

Still open:

- A first hardware ride. Hardware checks 1–12 on this page are not
  recorded yet
- A live BikeControl TCP capture

The game speaks OpenBikeControl in code. A real remote ride has not
been recorded on this page.
