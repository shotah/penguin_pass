# Zwift controllers

Penguin Pass can take steering, menus, and a few ride actions from a Zwift
Click, Play, or Ride. `pp-controllers` discovers those controllers over
Bluetooth LE and turns their reports into plain events. The frame loop
starts the radio with `spawn_ble_controllers`, polls the link with
`drain_events`, and maps each event through `pp-view`
(`map_event_with_context`) onto ride and menu actions. OpenBikeControl
is a second path over Bluetooth and the local network; see the section
at the end of this page.

The byte layout is the one in the owner's bridge,
[zwift-to-mywhoosh-rust](https://github.com/shotah/zwift-to-mywhoosh-rust)
commit `26c0dabac2cad065d2ec741f33df0aafa1a7bbd8`, files `src/zwift.rs` and
`src/ble.rs`. That repository is an application (it types MyWhoosh
shortcuts). It is not a library, it has no licence file, and it depends on
`btleplug` 0.11 plus `enigo`. This workspace is on `btleplug` 0.13. A git
dependency would pull the keyboard bridge into the game, so the protocol is
reimplemented here. No new crates were added. Bluetooth uses the same
`btleplug`, `tokio`, `uuid`, and `futures-util` versions as `pp-trainer`.
The four protobuf messages are decoded in `crates/pp-controllers/src/protocol.rs`
instead of taking `prost`.

## Supported devices

`src/zwift.rs` names the devices and the first manufacturer-data byte.
Company id `2378`.

| Device | Byte | Owner's README |
| --- | --- | --- |
| Zwift Click v1 | `0x09` | Supported. No side. |
| Zwift Play, right | `0x02` | Supported |
| Zwift Play, left | `0x03` | Supported |
| Zwift Ride, right | `0x07` | Supported |
| Zwift Ride, left | `0x08` | Supported |
| Zwift Click v2, right | `0x0A` | Partial. Needs an unlock from the Zwift app first |
| Zwift Click v2, left | `0x0B` | Same |

Click v2 is parsed with the Ride message, which is what `parse_notification`
does. Two controllers, a left and a right, can be connected together.

## How a connection will work

Wake the controller. It must not already be connected to Zwift, Companion,
or the MyWhoosh bridge. One controller accepts one BLE central.

`spawn_ble_controllers` holds a interest in the process-wide BLE scanner and
software-filters the live advertisement table for Zwift manufacturer id 2378.
It does not connect by itself. `connect_all` connects every Zwift controller
on the list, and any that show up later, while discovery keeps running on the
shared scanner. Connect does not stop discovery. A dropped link is tried again
about a second after the controller is advertising again. `disconnect` drops
the GATT sessions and stops retrying but leaves the shared discovery on.
Dropping the handle releases that scanner interest and tears down GATT only.

The frame loop calls `drain_events` once per frame. That call does not wait
on the radio. The queue holds at most 512 events and drops the oldest past
that.

The owner's code never bonds and never writes anything except the six-byte
handshake. Whether BlueZ still pops a pairing dialog on the first connect
has not been tried.

List what is nearby without connecting:

```text
./x controllers
./x controllers --scan-seconds 8
```

`pp-controller-scan` keeps both BLE links alive for one scan window: one
through `spawn_ble_controllers` for Zwift remotes and one through
`spawn_ble_openbike` for OpenBikeControl BLE. It then prints both lists from
the shared advertisement table; the binary does not start its own BlueZ
discovery. A third section still browses `_openbikecontrol._tcp.local.` over
mDNS. Nothing connects.

## Protocol

There is no key exchange and no encryption in `src/zwift.rs` or `src/ble.rs`.
The handshake is the ASCII bytes `RideOn` (`52 69 64 65 4F 6E`), written to
the sync RX characteristic, without response when the characteristic allows
it. Other public notes on Zwift Play describe an RC4 handshake after that.
This crate does not send it. The owner's bridge, which they use with this
hardware, does not either.

Service `00000001-19ca-4651-86e5-fa29dcdd09d1`:

| Characteristic | UUID | Role |
| --- | --- | --- |
| Async | `00000002-19ca-4651-86e5-fa29dcdd09d1` | Notify. Button reports |
| Sync RX | `00000003-19ca-4651-86e5-fa29dcdd09d1` | Write `RideOn` |
| Sync TX | `00000004-19ca-4651-86e5-fa29dcdd09d1` | Notify. Subscribed, then ignored |

`src/zwift.rs` also defines Ride service
`0000fc82-0000-1000-8000-00805f9b34fb`. The scanner does not filter on it.
A device is Zwift when manufacturer id 2378 carries one of the type bytes
above.

A report's first byte is the message type. The rest is protobuf. Integers
are active-low: `0` means pressed. A Ride bitmask bit that is clear is
pressed.

| Device | Type | Body, from the `prost` structs in `src/zwift.rs` |
| --- | --- | --- |
| Click v1 | `0x37` | `ClickKeyPadStatus`: `button_plus` = 1, `button_minus` = 2, both `int32` |
| Play | `0x07` | `PlayKeyPadStatus`: `right_pad` = 1 (`0` is the right controller), `button_y_up` = 2, `button_z_left` = 3, `button_a_right` = 4, `button_b_down` = 5, `button_shift` = 6, `button_on` = 7, `analog_lr` = 8 (`sint32`), `analog_ud` = 9 (`sint32`) |
| Ride, Click v2 | `0x07` | `RideKeyPadStatus`: `button_map` = 1 (`uint32`), repeated `analog_paddles` = 3. Each paddle is `location` = 1 (`0` left, `1` right) and `analog_value` = 2 (`sint32`) |

Play maps the face fields by side, matching `parse_play`:

| Field | Left (`right_pad != 0`) | Right (`right_pad == 0`) |
| --- | --- | --- |
| `button_y_up` | `Up` | `Y` |
| `button_z_left` | `Left` | `Z` |
| `button_a_right` | `Right` | `A` |
| `button_b_down` | `Down` | `B` |
| `button_shift` | `ShiftDown` | `ShiftUp` |
| `button_on` | `OnOff` | `OnOff` |
| `analog_lr` absolute value 100 | same shift button | same shift button |

`analog_ud` is emitted as `Paddle` on the vertical axis. `parse_play` reads
the field and does not use it.

Ride masks from `ride_mask` in `src/zwift.rs`:

| Bit | Mask | Button |
| --- | --- | --- |
| `LEFT` | `0x00001` | `Left` |
| `UP` | `0x00002` | `Up` |
| `RIGHT` | `0x00004` | `Right` |
| `DOWN` | `0x00008` | `Down` |
| `A` | `0x00010` | `A` |
| `B` | `0x00020` | `B` |
| `Y` | `0x00040` | `Y` |
| `Z` | `0x00080` | `Z` |
| `SHFT_UP_L` | `0x00100` | `ShiftUpLeft` |
| `SHFT_DN_L` | `0x00200` | `ShiftDownLeft` |
| `POWERUP_L` | `0x00400` | `PowerUpLeft` |
| `ONOFF_L` | `0x00800` | `OnOffLeft` |
| `SHFT_UP_R` | `0x01000` | `ShiftUpRight` |
| `SHFT_DN_R` | `0x02000` | `ShiftDownRight` |
| `POWERUP_R` | `0x04000` | `PowerUpRight` |
| `ONOFF_R` | `0x08000` | `OnOffRight` |

The owner's MyWhoosh map sends both left shift bits, the left power-up bit,
and a left paddle as gear down, and the right-hand set as gear up. The
names above follow the bit names, not that collapse. Their paddle threshold
is an absolute value of at least 25 (`ANALOG_PADDLE_THRESHOLD`). They do
not say what full scale is. A paddle sample is `ControllerEvent::Paddle`
and is not also a button, so a wiring layer that honors both the bits and
the paddle for one pull will step power twice.

`Connected.side` is the manufacturer byte. Play button events take their
side from `right_pad`, which is what `parse_play` does.

A body that is not valid protobuf is ignored, and buttons that were held
stay held. The owner's `prost` error path would instead look like every
button was released. An empty body of a known type is valid protobuf, so
every field is `0` and every button looks pressed. Their comment says idle
and battery frames are other message types, and those are ignored. Battery
is not decoded. `ControllerEvent::Battery` is on the enum so the wiring
code can match it; the radio link does not emit it. `SimControllers` can.

The owner's repository has no captured packets and no protocol tests. The
vectors in `crates/pp-controllers/src/protocol.rs` are the protobuf encoding
of the field numbers above, and each test names the source file.

## Buttons

`Up`, `Down`, `Left`, `Right`, `A`, `B`, `Y`, `Z`, `Plus`, `Minus`,
`ShiftUp`, `ShiftDown`, `ShiftUpLeft`, `ShiftDownLeft`, `ShiftUpRight`,
`ShiftDownRight`, `PowerUpLeft`, `PowerUpRight`, `OnOff`, `OnOffLeft`,
`OnOffRight`.

`Plus` and `Minus` are the Click v1 keys. `ShiftUp` and `ShiftDown` are the
Play paddles. The suffixed names are Ride bits. `OnOff` is the Play power
button; the event's `side` says which controller.

Press and release are edges. A held pad does not repeat. Steer and
simulated power, if they should keep applying while the button is down,
are tracked by the wiring code from `Pressed` until `Released`.

There is no analog steer. Left and right are digital. The analog samples
are the shift paddles.

## Proposed mapping

Implemented in `crates/pp-view/src/controllers.rs` and wired through
`crates/pp-godot/src/input_map.rs`. Ride actions include `lane_left`,
`lane_right`, `power_up`, `power_down`, `pause_menu`, `toggle_camera`,
`music_next`, `activate_powerup`, and `brake`. Menu actions are `menu_up`,
`menu_down`, `menu_left`, `menu_right`, `menu_accept`, and `menu_back`. The
ride chips name keyboard, Deck, and Zwift keys from `ride_prompts` in
`crates/pp-view/src/prompts.rs`.

Use the pad as a menu while a menu is open, and as lane, power, and
powerup while riding. That is how the Deck d-pad already shares `power_up`
with `menu_up`.

| Control | Riding | Menu |
| --- | --- | --- |
| `Left`, Ride `LEFT` | steer left | `menu_left` |
| `Right`, Ride `RIGHT` | steer right | `menu_right` |
| `Up`, Ride `UP` | `power_up` | `menu_up` |
| `Down`, Ride `DOWN` | `power_down` | `menu_down` |
| `A`, Ride `A` | `activate_powerup` | `menu_accept` |
| `B`, Ride `B` | `brake` (hold) | `menu_back` |
| `Y`, Ride `Y` | `toggle_camera` | |
| `Z`, Ride `Z` | `music_next` | |
| `OnOff`, `OnOffLeft`, `OnOffRight` | `pause_menu` (opens the pause menu while riding) | |
| `Plus`, `ShiftUp`, `ShiftUpRight`, `ShiftDownRight`, `PowerUpRight`, right paddle past the owner's threshold | virtual gear up on trainers with Zwift `0xFC82`; otherwise `power_up` | |
| `Minus`, `ShiftDown`, `ShiftDownLeft`, `ShiftUpLeft`, `PowerUpLeft`, left paddle | virtual gear down on `0xFC82` trainers; otherwise `power_down` | |

While riding, On/Off opens the pause menu and `B` brakes; with a menu open,
`B` backs out.
The left shift row follows the owner's working gear-down map,
including `ShiftUpLeft`, and should be checked on the hardware before anyone
trusts the `UP` in the bit name.

A Play paddle at exactly ±100 also emits `ShiftUp` or `ShiftDown`. Apply
the button or the `Paddle` sample, not both.

Click v1 only has `Plus` and `Minus`, so it can change power and nothing else.

`SimControllers` is the link to drive this from tests and the fake rider.
`set_discovered` plus `connect_all` queues `Connected`. `push` queues
anything else, including `Battery`.

## What a scan shows now

A read-only `bluetoothctl --timeout 12 scan on` on 20 Nov 2026 saw the Tacx
Neo 2T (`C4:AB:D7:28:06:F0`), a Samsung Family Hub, a microwave, a range, a
washer, a dryer, a Govee light, and a few unnamed addresses. No name
contained Zwift, Play, Click, or Ride. The controllers were not awake, or
not in the room. `pp-controller-scan` is the filtered check; it does not
connect.

## Unverified on the real controllers

- The scan lists each controller with the right name, side, and kind.
- `RideOn` by itself starts button reports. If a Play stays silent, it may
  want the RC4 handshake this crate does not send.
- Click v2 reports after the Zwift app has unlocked it, and the Ride layout
  is the right one.
- Edges match the table, in particular Ride `SHFT_UP_L` against the owner's
  gear-down mapping.
- `analog_ud` is unused, noise, or a second axis.
- Ride paddle full-scale, and whether one pull sets both the bit and the
  analog sample.
- Idle frames are not an empty `0x07` or `0x37`. An empty body looks like
  every button is down.
- The battery frame layout, if `Battery` should come from the radio.
- Both controllers stay up together, a dropped one comes back, and BlueZ
  does not demand a bond the owner's code never creates.
- Shutdown with a live link does not trip the BlueZ "no match" panic. A live
  connect does not stop shared discovery. When the link shuts down, the BLE
  path drops GATT sessions and releases its scanner interest only.

## OpenBikeControl

Penguin Pass can also take OpenBikeControl remotes over Bluetooth and
the local network when **Settings → OpenBikeControl** is on. The default
is off. The frame loop starts both links with `spawn_ble_openbike` and
`spawn_mdns_openbike`, polls both with `poll_pads`, and maps each button
through `pp-view` onto the same ride and menu actions as Zwift. The BLE
path reads the same shared advertisement table as Zwift controllers and
software-matches the OpenBikeControl service in services or service data.
Connect does not stop discovery. mDNS browse stays a separate path.
BikeControl can bridge Di2, AXS, Zwift remotes, and gamepads onto this
path. mDNS browses `_openbikecontrol._tcp.local.` and opens a TCP
session. Guest Wi-Fi can block mDNS. `./x controllers` lists BLE and
mDNS. When a connected remote reports charge, the settings status
appends it, for example `1 connected · 85%`. Bluetooth reads Battery
Service `0x2A19` when the remote has it. mDNS takes the percent from
device status `0x02`. Native Zwift Click, Play, and Ride stay on the
path above. The protocol, mapping, and remaining slices are in
[openbikecontrol-implementation.md](openbikecontrol-implementation.md).
A first hardware ride of this path is still pending.
