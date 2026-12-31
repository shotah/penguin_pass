# Android and iOS

Planning note dated 28 December 2026. Mobile is outside the current 1.0
scope ([Linux/Deck/Windows/macOS](cross-platform.md)). This document
lists steps, gaps, and what remains unverified ahead of any mobile
release commitment.

## Rust is not the product blocker

The workspace is edition 2024 Rust. Ride physics, FIT recording, FTMS
codecs, session logic, view decisions, and world planning live in
Godot-free crates. The language and those crates are portable. Nobody
has compiled this workspace for Android or iOS yet, so the first
`pp-godot` cross-compile is the proof that portable crates link.

`pp-godot` is already `crate-type = ["cdylib"]` with library name
`pp_godot`. That is the artifact Godot loads on every platform. Binding
is gdext git `api-4-8` (crates.io `godot` 0.5.6 still tops out at
`api-4-7`). The [godot-rust Android export
guide](https://godot-rust.github.io/book/toolchain/export-android.html)
and [macOS/iOS
guide](https://godot-rust.github.io/book/toolchain/export-mac-and-ios.html)
document mobile GDExtension. The gdext README still labels Android and
iOS experimental; treat mobile GDExtension as supported-in-docs,
unproven in this tree.

Remaining Rust-adjacent work is toolchain setup, GDExtension packaging
per ABI, and a handful of platform-sensitive dependencies. The real
blockers for a trainer ride are Bluetooth identity and permissions,
export and native library wiring, compile risks in Cast/opus and
desktop-tied workflows, saddle UI and thermal budget on device, and
store packaging. Judge mobile the same way as desktop: pair a smart
trainer, see power and grade on the road, trainer follows the hill,
honest FIT distance and effort. Keyboard power and `--fake-trainer` stay
for development; virtual rides stay unsaved unless a developer flag asked
([play.md](play.md), [session.md](session.md)).

## What "done" means for a trainer

- Pair the trainer (and optionally a heart-rate strap) from the app.
- Read power and cadence on the HUD; road and grade visible while
  working hard.
- Send simulated grade so the trainer follows the hill.
- Record an honest FIT under `user://` when the ride is real hardware,
  not keyboard or fake trainer ([recording.md](recording.md)).
- Survive an hour on device: screen awake, reconnect after drop, FIT
  flush on background or lock where the product requires it.

## Product stance

Penguin Pass is an indoor workout first ([AGENTS.md](../AGENTS.md),
training-first rule). Phone as companion browser already works via the
[companion dashboard](companion-dashboard.md). The first honest 3D client
is a landscape tablet on the bars at the existing 1280×800 design frame.
Phone as primary 3D client is a later, harder layout problem. Store
builds have no shell `--fake-trainer`; bring-up needs a debug switch or
internal build.

## What already helps

Godot pin is 4.8 ([`tools/godot-version`](../tools/godot-version)).
Computer builds default to Forward+ with TAA off. Android and iOS keep the
Mobile renderer (`renderer/rendering_method.mobile="mobile"`),
`import_etc2_astc=true`, viewport 1280×800, and
`window/handheld/orientation=1` (landscape). That matches the Steam
Deck frame and suits a handlebar tablet.

The trainer sits behind a trait; `--fake-trainer` and `--no-bluetooth`
support headless and dev bring-up ([play.md](play.md),
[bluetooth.md](bluetooth.md)). Protocol codecs in `pp-ftms` have no
sockets ([trainers.md](trainers.md)). Bluetooth uses `btleplug` 0.13,
which documents Linux, Windows, macOS, Android, and iOS. Comments here
still say BlueZ because that is the only radio this tree has ridden.

`user://` settings, rides, and routes already exist; Godot maps
`user://` on mobile to app storage. Android is Unix, so the existing
`#[cfg(unix)]` owner-only mode on `strava.toml` still applies.
`pp-godot`, `pp-view`, and `pp-session` do not import `std::os::unix`.
Steam is an optional `pp-godot` feature and stays off for mobile.

## Verified today

Facts already in the tree that mobile can lean on:

- Mobile renderer on the Android/iOS override, ETC2/ASTC import, landscape
  handheld orientation, 1280×800 viewport ([game.md](game.md), [ui.md](ui.md)).
  Computer builds default to Forward+ with TAA off.
- `pp_godot` cdylib layout and `godot/penguin_pass.gdextension` entries
  for linux, windows, and macos only (no android or ios lines yet).
- `godot/export_presets.cfg` presets for Linux, Windows Desktop, and
  macOS only.
- `btleplug` crate claims mobile OS support; desktop BlueZ path is what
  ships and tests today.
- Companion dashboard HTTP on the LAN ([companion-dashboard.md](companion-dashboard.md)).

## Not verified

Nothing in this repository has been compiled, exported, installed, or
run on Android or iOS hardware or emulators. That includes:

- Cross-compiling `pp_godot` for `aarch64-linux-android` or
  `aarch64-apple-ios`.
- Godot Android or iOS export presets, APK/AAB, or `.ipa`.
- btleplug JNI init, permissions, scan, connect, FTMS grade send.
- A real trainer ride on phone or tablet.
- Thermal and frame-time budget on device.
- Google Play or App Store submission.
- iOS local-network permission for mDNS discovery.
- Strava OAuth redirect on mobile ([strava.md](strava.md)).

Mobile also inherits desktop holes: macOS export unrun on hardware
([cross-platform.md](cross-platform.md)), Windows Bluetooth unverified,
Deck Game Mode unverified, OpenBikeControl first hardware ride pending.

## Toolchain and export (facts)

### Godot and project

Follow [exporting for
Android](https://docs.godotengine.org/en/4.8/tutorials/export/exporting_for_android.html)
and [exporting for
iOS](https://docs.godotengine.org/en/4.8/tutorials/export/exporting_for_ios.html).
Godot 4.8 Android docs ask for JDK 17 (newer JDKs are supported), SDK,
and NDK.

On the Linux dev host used to write this note: `rustc` has the host and
wasm targets only; OpenJDK 21 is present; Android SDK includes
platform-tools, build-tools, and platforms android-35 and android-37.0;
NDK, SDK cmake, and cmdline-tools are not installed yet. Install NDK
matching Godot 4.8 and add `rustup target add aarch64-linux-android`
before the first Android library build.

Android APK/AAB can be produced from Linux once NDK and the Rust Android
target exist. First ABI target: arm64 (`aarch64-linux-android` /
`android.*.arm64`). iOS `.ipa`, signing, and App Store need macOS and
Xcode. Linux Godot can emit an Xcode project with export-project-only;
the signed package still needs a Mac.

Google Play ships AAB. Native code must support 16 KB page size; from
1 February 2027, updates without that support cannot ship. Build with a
current NDK (r28+ aligns 16 KB by default).

### GDExtension packaging

Add android and ios library lines to `godot/penguin_pass.gdextension`.
Cross-compile `pp_godot` per ABI. Android: NDK linker, copy `.so` into
the export, use Godot Android templates. iOS: wrap the dylib as a
`.framework` per the godot-rust book; point `.gdextension` at the
framework.

CI today covers Linux, Windows, and macOS desktop only. `./x` has no
mobile build or export command yet.

## Gaps

### Bluetooth (blocks a real ride)

Scanner, pairing, and connect lookup key each peripheral on a stable
device key. When the OS address is a real MAC, that MAC stays the key, so
existing Linux and Windows `last_trainer_id` and `heart_rate_id` values
keep matching. When the OS hides the MAC, the key is the btleplug
platform PeripheralId. Settings store that same key. Connect lookup
(`peripheral_for_address`) finds the peripheral by the key.

On iOS and macOS, Core Bluetooth hides MAC addresses. btleplug
`address()` returns a zero BDAddr and identity is an opaque UUID. The
advertisement table keys those peripherals on the UUID, so each device
keeps its own row. A zero MAC `00:00:00:00:00:00` is never the table key.
Name matching remains the reconnect fallback. macOS has not been run on
hardware.

Android: MAC addresses usually work. Need btleplug JNI initialization,
Java sources, ProGuard/R8 keep rules, and Gradle export (btleplug Android
is half Java).

Android 12+ Nearby devices: `BLUETOOTH_SCAN` and `BLUETOOTH_CONNECT`.
Godot 4.8 export preset has legacy `permissions/bluetooth` toggles; new
permissions belong in `permissions/custom_permissions`. Request at
runtime. When scan is not used for location, assert never-for-location.

iOS: `NSBluetoothAlwaysUsageDescription` (macOS export already writes
Bluetooth usage strings into additional plist content; iOS needs the same
class of key). Background ride with screen lock may need
`bluetooth-central` background mode if the product requires it.

Four separate GATT sessions today: trainer, heart-rate strap, Zwift
controllers, OpenBikeControl BLE. Keep them separate ([AGENTS.md](../AGENTS.md)).
Android scan-while-connect quirks and concurrent connection limits vary
by device. Discovery rules in [bluetooth.md](bluetooth.md) were written
for BlueZ; mobile must keep one process-wide scanner and must not add
per-link `start_scan`.

Trainer grants control to one client, same as desktop. Windows and
macOS Bluetooth remain unverified on hardware.

### Export and native library

See toolchain section. No android/ios lines in `.gdextension` yet. No
Android or iOS export preset in `export_presets.cfg`.

### Native and desktop-tied crates (compile risks)

`pp-session` always depends on `pp-cast`. Cast mirroring uses the `opus`
crate (native libopus via opusic-sys) and HLS fallback
`Command::new("ffmpeg")`. The first full `pp-godot` Android or iOS link
may fail on opus until Cast is feature-gated or opus is built for the
NDK or iOS. Companion dashboard HTTP does not need ffmpeg
([google-cast.md](google-cast.md)).

`pp-steam` links steamworks; leave the steam feature off for mobile.

`pp-cast` and `pp-net` use `mdns-sd`. iOS local-network permission and
multicast entitlement may be required for dashboard discovery,
ride-together LAN, and OpenBikeControl mDNS.

Strava OAuth listens on `http://127.0.0.1:{port}/callback`. That is fine
on desktop and awkward in a mobile browser. Later: custom URL scheme or
in-app browser. Upload itself is HTTPS.

**Open rides folder** uses `Os.shell_open` on a filesystem path. Mobile
needs a share sheet or Files export.

Custom routes, music folder, and extra `.zwo` files are desktop
folder-drop workflows.

### Ride on phone or tablet

World streams large chunks, volumetric cloud raymarch, and directional
shadow maps aimed at Deck and desktop ([game.md](game.md)). Need a
quality tier and a thermal and frame-time budget. Deck 800p frame rate is
itself unverified.

Screen must stay on for the hour (`keep_screen_on` /
`DisplayServer.screen_set_keep_on`).

Backgrounding, lock, and incoming calls: FIT must flush; BLE must
reconnect; grade must not stick on the trainer.

### UI and input

Menus assume D-pad, keyboard, and Steam Deck. Close `×` is
pointer-only. No touch ride controls, no safe-area layout, no phone
layout ([ui.md](ui.md)).

HUD spec is 1280×800, readable from the saddle. Tablet landscape can
reuse that frame. Phone cannot without a separate layout pass.

Keyboard power is development-only. Mobile still needs a real trainer, or
an on-screen stand-in that does not save FIT.

UI look, layout, and type changes wait for `gemini-4-neon-high`
(project visual rule). Mechanical wiring reusing existing strings and
layout numbers can land on a coding agent after the ride works.

### Stores and later features

Google Play developer account. Apple Developer Program (yearly fee).
Privacy copy for Bluetooth, local network, heart rate, and FIT files.

Steam lobbies need the Steam client; phones do not ship that.

Google Cast needs ffmpeg; defer on mobile.

Ride-together UDP and mDNS are possible later with LAN permission
([roadmap.md](roadmap.md) multiplayer status).

ANT+ stays out of scope; Bluetooth only, same as desktop.

## Phases

Each phase has a goal, concrete steps, and a done-when gate. Later
phases assume earlier ones unless noted.

### 1. Toolchain on Linux

**Goal:** Host can build Godot Android exports and Rust arm64 Android
libraries.

**Steps:**

- Install Android NDK version Godot 4.8 expects; add SDK cmake and
  cmdline-tools if the editor import wizard needs them.
- `rustup target add aarch64-linux-android`.
- Install Godot Android export templates. `./x fetch` downloads the
  official templates `.tpz` under `tools/godot/` but unpacks only
  `templates/linux_release.x86_64`, `templates/linux_debug.x86_64`, and
  `templates/version.txt`. Unpack Android template binaries from that
  same archive into `tools/godot/<version>/templates/`, or install
  through the editor export-templates manager. iOS templates follow the
  same pattern when phase 6 starts.
- Confirm JDK (17+; this host has 21).

**Done when:** Godot export dialog can see a valid Android SDK/NDK and
`cargo build --target aarch64-linux-android` can be invoked for a crate
(with linker env documented in godot-rust Android guide).

### 2. Boot spike (Android)

**Goal:** APK opens the title with Bluetooth off or fake trainer.

**Steps:**

- Cross-compile `pp_godot` for `aarch64-linux-android`. If Cast/opus
  blocks the link, temporarily feature-gate Cast in `pp-session` or
  `pp-godot` for mobile bring-up.
- Add android library lines to `godot/penguin_pass.gdextension`.
- Add Android export preset; arm64 ABI first.
- Launch to title with `--no-bluetooth` and development fake trainer
  path (debug build or internal flag; store builds lack CLI
  `--fake-trainer`).

**Done when:** APK installs and opens the title screen on a real arm64
device or emulator. No claim of trainer ride yet.

### 3. One tablet, one trainer (Android)

**Goal:** Real FTMS ride with honest watts and grade.

**Steps:**

- Android BLE runtime permissions and never-for-location as needed.
- btleplug Android JNI init, Gradle Java sources, ProGuard keep rules.
- FTMS scan and connect; HUD power and cadence; grade to trainer.
- Keep the stable device-key path: real MAC when the OS exposes one,
  platform PeripheralId when it does not.

**Done when:** A real smart trainer ride shows honest power on the HUD
and the trainer follows road grade on a landscape tablet.

### 4. Hour-long ride (Android)

**Goal:** Training session quality on device.

**Steps:**

- Keep screen awake during ride.
- Reconnect policy when BLE drops; grade must clear when disconnected.
- FIT save and flush on pause, background, and end ride.
- Heart-rate strap as a second GATT link.
- First quality tier: reduce shadow resolution, cloud cost, or chunk
  budget until frame time and thermals stay acceptable.

**Done when:** One hour on a tablet with a real trainer completes with
saved FIT, stable HUD, and no stuck grade.

### 5. Saddle UI (Android tablet)

**Goal:** Usable touch pairing, pause, and ride chrome at 1280×800.

**Steps:**

- Touch targets for pairing flow, pause, and essential ride controls.
- Safe-area insets if notches matter on chosen hardware.
- Schedule visual pass with `gemini-4-neon-high` after mechanics work;
  do not block phase 4 on HUD restyle.

**Done when:** A rider can pair and finish a workout without keyboard or
Deck bindings.

### 6. iOS

**Goal:** Same trainer ride on iPad.

**Steps:**

- Mac with Xcode; `rustup target add aarch64-apple-ios` (and simulator
  targets as needed).
- Build `pp_godot` as iOS framework; update `.gdextension` ios entries.
- Platform device ids (UUID) in settings and scanner; unblocks Mac
  identity too.
- Bluetooth usage strings and entitlements; TestFlight internal build.
- Repeat phases 3–5 on iPad.

**Done when:** Same trainer ride criteria as phase 3 on a physical iPad
via TestFlight or dev install.

### 7. Stores and the rest

**Goal:** Shippable mobile product and deferred desktop parity features.

**Steps:**

- Play AAB with 16 KB page-size compliant native libs before February
  2027 deadline.
- App Store privacy nutrition labels and review.
- Share sheet for FIT export; Strava redirect UX.
- Zwift and OpenBikeControl BLE on mobile if product wants them.
- File picking for routes, music, and workouts instead of folder drop.
- Ride-together LAN, Cast, multiplayer as later slices.

**Done when:** Public store listing or agreed internal beta with trainer
ride as the reviewed core, plus documented deferrals for Cast and Steam.

## Related docs

- [cross-platform.md](cross-platform.md) — Windows and macOS
- [bluetooth.md](bluetooth.md) — protocols and discovery rules
- [trainers.md](trainers.md) — FTMS and vendor protocols
- [play.md](play.md) — launch flags and fake trainer
- [ui.md](ui.md) — 1280×800 frame and HUD
- [session.md](session.md) — tick, connect, settings
- [recording.md](recording.md) — FIT and rides folder
- [strava.md](strava.md) — OAuth and upload
- [companion-dashboard.md](companion-dashboard.md) — LAN second screen
- [google-cast.md](google-cast.md) — Cast and ffmpeg
- [game.md](game.md) — world and cameras
- [roadmap.md](roadmap.md) — release scope
- [AGENTS.md](../AGENTS.md) — crate map and rules