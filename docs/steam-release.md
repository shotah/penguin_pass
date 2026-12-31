# Steam release checklist

Penguin Pass is a native Linux game. The player build is
`dist/penguin-pass-linux-x86_64/`, made by `./x export` and packed by
`./x package`. Nothing in this repo uploads to Steam or stores a password.

Pages below were opened while writing this list. A line marked unverified
was not checked against a Valve or Godot page in that pass.

## 1. Steamworks account and the app fee

**Current status.** Partner review is done. The **$100** Steam Direct fee
is paid and the App ID exists. The Coming Soon page and Early Access
questionnaire are done. The remaining wait is Valve's 45-day hold and
validation.

1. Sign up at [Steamworks](https://partner.steamgames.com/steamdirect).
   The paperwork asks for bank and tax details and identity verification.
   Valve says that review takes 15 to 30 days.
2. Pay the Steam Direct fee: **$100 USD** (or the local equivalent) for each
   app you want to sell. Valve's [fee page](https://partner.steamgames.com/doc/gettingstarted/appfee)
   says the fee is not refundable, and that it is paid back in the payment
   after the product has at least **$1,000** adjusted gross revenue from
   Steam store sales or in-app purchases. Steam Wallet cannot pay the fee.
   VAT or GST may be added. The invoice is issued to the personal Steam
   account that paid.
3. Two waits, from the [Steam Direct signup page](https://partner.steamgames.com/steamdirect):
   21 days after the fee before the first release, and a public Coming Soon
   page up for at least two weeks before release.

### Release model: Paid Early Access ($4.99)

- **Price.** **$4.99 USD** during Early Access. Plan to move the base price
  toward **$9.99 USD** at 1.0. Steam's minimum base price is **$0.99 USD**.
- **Pricing cooldown.** After any price increase, Valve enforces a **30-day
  cooldown** during which no discount can run, including a 1.0 launch discount.
- **Early Access requirements.** Enable Early Access before release. Complete
  the Early Access Q&A in [`docs/steam-store-copy.md`](steam-store-copy.md).
  Ship a playable build and a **gameplay trailer**. Keep the public Coming Soon
  page up for at least **14 days**. Steam shows a stale-game warning if more
  than **12 months** pass without both a `default` branch build update and an
  update announcement.
- **Store page links and off-Steam binaries.** Valve's store page guidelines
  forbid external links inside the written description. Do not promote or link
  to off-Steam free downloadable binaries from the Steam store page. Be
  cautious about setting the Steamworks Website field to a page that pushes
  free competing downloads during Early Access review. GitHub Pages and
  GitHub Releases live outside what SteamPipe uploads.

## 2. App ID and depots

Follow [Uploading to Steam](https://partner.steamgames.com/doc/sdk/uploading)
and [Platforms](https://partner.steamgames.com/doc/store/application/platforms).

1. On the app's Steamworks home, copy the **app ID**.
2. Open **SteamPipe → Depots**. Name the depot (for example "Linux content").
   Set the OS to Linux if this depot is Linux-only. Save, then publish those
   changes.
3. Add the depot to the Developer Comp package so your own accounts can
   install it. The page for that is Associated Packages & DLC.
4. Do not tick the public "Supported Operating Systems" Linux box until you
   are ready to release. Valve's platforms page says to leave that until
   release, then set it, set the store page system requirements, and move
   the build to the Default branch.

`tools/steam/app_build.vdf` and `tools/steam/depot_build_linux.vdf` are the
upload scripts. Replace every `YOUR_APP_ID` and `YOUR_LINUX_DEPOT_ID`.
`tools/steam/build.sh` only prints the steamcmd line. It does not log in.

```text
steamcmd +login YOUR_BUILD_ACCOUNT +run_app_build /absolute/path/tools/steam/app_build.vdf +quit
```

Use a dedicated build account with "Edit App Metadata" and "Publish App
Changes To Steam", as the uploading page describes. Set `Preview` to `1`
in `app_build.vdf` the first time. Valve says a preview build writes a local
manifest and does not upload. The content root is `dist/`, and each
depot takes one player folder. The executable in the Linux depot is
`penguin-pass.x86_64`.

Windows and macOS are two more depots. `tools/steam/app_build.vdf` lists
`depot_build_linux.vdf`, `depot_build_windows.vdf`, and
`depot_build_macos.vdf`. The content root is `dist/`. Replace
`YOUR_WINDOWS_DEPOT_ID` and `YOUR_MACOS_DEPOT_ID` the same way as the
Linux id. In Steamworks, set the Windows depot's OS to Windows and the
macOS depot's OS to macOS.

| Depot | Folder under `dist/` | Player file |
| --- | --- | --- |
| Linux | `penguin-pass-linux-x86_64` | `penguin-pass.x86_64` |
| Windows | `penguin-pass-windows-x86_64` | `penguin-pass.exe` |
| macOS | `penguin-pass-macos` | `penguin-pass.app` |

### Automated SteamPipe upload (GitHub Actions)

[`.github/workflows/steam.yml`](../.github/workflows/steam.yml) builds all
three Steam depots, checks the layout, renders SteamPipe VDFs, and optionally
uploads with `steamcmd`. It is aimed at maintainers who do not already use
Steamworks every day.

**What the workflow does**

1. **Linux** on `ubuntu-24.04`: builds with `STEAM=1` (`pp-godot/steam`),
   exports the Linux player, and checks the release library against
   **GLIBC_2.41** so the binary matches **Steam Linux Runtime 4.0** (section
   3).
2. **Windows** on `windows-latest` and **macOS** universal on `macos-latest`:
   same `STEAM=1` Rust build and Godot export via
   `tools/export-player.sh`.
3. **Verification** (every run): all three folders under `dist/` match the
   depot table above; Steam API redistributables are present on each platform;
   **`steam_appid.txt` is absent** from every export (see Steam API
   redistributable below).
4. **VDF render**: `tools/steam/render-vdf.sh` writes filled
   `app_build.vdf` and depot VDFs into a temp directory (committed templates
   under `tools/steam/` stay placeholders).
5. **Upload** (unless dry run): `steamcmd +run_app_build` on the rendered
   `app_build.vdf`.

**GitHub repository configuration**

Set these under **Settings → Secrets and variables → Actions**:

| Kind | Name | Purpose |
| --- | --- | --- |
| Variable | `STEAM_APP_ID` | Steamworks app ID |
| Variable | `STEAM_LINUX_DEPOT_ID` | Linux depot ID |
| Variable | `STEAM_WINDOWS_DEPOT_ID` | Windows depot ID |
| Variable | `STEAM_MACOS_DEPOT_ID` | macOS depot ID |
| Secret | `STEAM_USERNAME` | Dedicated Steamworks **Build Account** username with only **Edit App Metadata** and **Publish App Changes To Steam** |
| Secret | `STEAM_CONFIG_VDF` | Base64-encoded Steam Guard cache from a one-time local login |

Generate `STEAM_CONFIG_VDF` on a machine where you can complete Steam Guard
once:

```bash
steamcmd +login YOUR_BUILD_USER +quit
base64 -w 0 ~/.local/share/Steam/config/config.vdf
# or, if Steam lives under ~/.steam:
base64 -w 0 ~/.steam/steam/config/config.vdf
```

Paste the single line into the secret. The workflow decodes it before
`steamcmd` runs.

**How to run it**

| Mode | Trigger | Behaviour |
| --- | --- | --- |
| **Dry run** | `workflow_dispatch` with **`dry_run: true`** | Builds and verifies all three depots and runs `render-vdf.sh`. Does **not** call `steamcmd`. Works even **before** Steamworks approves the app—use this to prove CI exports. |
| **Preview** | `workflow_dispatch` with **`preview: true`** | Runs `steamcmd` with **`Preview = 1`**: writes a local manifest, uploads nothing to Steam. |
| **Upload to `beta`** | `workflow_dispatch` (default branch input **`beta`**) or a push of a **`v*`** tag once **`STEAM_APP_ID`** is set | Uploads a build to the **`beta`** branch. CI **never** sets **`default`** live. After testing, promote **`beta` → `default`** in the Steamworks web UI. |

Manual uploads with the templates in `tools/steam/` still work; see
`tools/steam/README.md` and `build.sh`.

`.github/actions/godot-export` and `tools/export-player.sh` write all three
desktop folders (`dist/penguin-pass-linux-x86_64`,
`dist/penguin-pass-windows-x86_64`, `dist/penguin-pass-macos`). Each
includes `licenses/` (on macOS, alongside `penguin-pass.app` so the signed
`.app` bundle stays untouched). Linux comes from `./x export` on this
machine or from `.github/workflows/flatpak.yml`. Windows and macOS zips come
from `.github/workflows/windows.yml` and `.github/workflows/macos.yml` on a
`v*` tag or a manual run. To upload all three from one `dist/` tree, unpack
the release zips next to the Linux export output, then run steamcmd:

```bash
unzip -qo penguin-pass-windows-x86_64.zip -d dist
mkdir -p dist/penguin-pass-macos
unzip -qo penguin-pass-macos-universal.zip -d dist/penguin-pass-macos
```

The macOS app is ad-hoc signed by Godot's Testing export and is not
notarized. Verified bundle executable:
`penguin-pass.app/Contents/MacOS/Penguin Pass`. Steam launch options:

| OS | Executable (depot-relative) | Arguments |
| --- | --- | --- |
| Windows | `penguin-pass.exe` | `--fullscreen` |
| macOS | `penguin-pass.app` | `--fullscreen` |

More export and codesign detail is in `docs/cross-platform.md`.

## Steam API redistributable

Multiplayer links `libsteam_api` through the `pp-steam` crate and the
[`steamworks-sys`](https://crates.io/crates/steamworks-sys) build script.
During `cargo build`, `steamworks-sys` copies the Valve redistributable from
`lib/steam/redistributable_bin/<platform>/` inside the crate into that
crate's `OUT_DIR` and adds a `rustc-link-search` entry for the linker.

| OS | Redistributable (from `steamworks-sys`) |
| --- | --- |
| Linux x86_64 | `libsteam_api.so` from `.../linux64/` |
| Linux arm64 | `libsteam_api.so` from `.../linuxarm64/` |
| Windows | `steam_api64.dll` from `.../win64/` |
| macOS | `libsteam_api.dylib` from `.../osx/` |

Build the Steam-enabled library with `STEAM=1 ./x build` or
`PROFILE=release STEAM=1 ./x build`. That passes `--features pp-godot/steam`,
links `pp-steam`, and copies the platform API library into `godot/bin/` (on
Linux, `libsteam_api.so`). A plain `./x build` removes `godot/bin/libsteam_api.so`
if it was left there.

`tools/export-player.sh` ships the Steam API in the player export when the
platform library is present in `godot/bin/` (`libsteam_api.so`,
`steam_api64.dll`, or `libsteam_api.dylib`—no `STEAM=1` env var required):

| OS | Shipped in the player folder |
| --- | --- |
| Linux | `libsteam_api.so` beside `libpp_godot.release.so` (under `bin/` or the depot root, matching the export layout) |
| Windows | `steam_api64.dll` beside `penguin-pass.exe` |
| macOS | `libsteam_api.dylib` in `penguin-pass.app/Contents/Frameworks/` |

The script copies [`godot/penguin_pass.gdextension`](../godot/penguin_pass.gdextension)
into a temporary export stage and **appends** a `[dependencies]` entry for the
platform key (`linux.release.x86_64`, `windows.release.x86_64`, or
`macos.release`). The committed gdextension file is unchanged, so Flatpak and
non-Steam CI builds never list a missing `libsteam_api`. On macOS, Godot copies
`libsteam_api.dylib` into `Contents/Frameworks/` before ad-hoc codesign; the
export step errors if that library was staged from `godot/bin/` but is missing
from the signed `.app` bundle.

[`crates/pp-godot/build.rs`](../crates/pp-godot/build.rs) adds linker rpath when
the `steam` feature is enabled: `$ORIGIN` on Linux and `@loader_path` on macOS
so the loader finds `libsteam_api` next to `libpp_godot`.

App ID resolution in
[`pp_view::launch::resolve_steam_app_id`](../crates/pp-view/src/launch.rs), in
order:

1. Runtime environment `PENGUIN_PASS_STEAM_APP_ID`
2. `SteamAppId` set by the Steam client
3. Compile-time `PENGUIN_PASS_STEAM_APP_ID` (GitHub Actions sets this from
   `vars.STEAM_APP_ID` on `STEAM=1` builds)
4. Fallback **`480`** (Spacewar test app)

Until the game has its own app id, local runs can use `steam_appid.txt` with
`480` or `PENGUIN_PASS_STEAM_APP_ID=480` beside the binary; that file must
not go into an uploaded depot. `tools/export-player.sh` fails the export if
`steam_appid.txt` appears in the output tree.

Extra Rust crates when `STEAM=1` (not in the default `./x licenses` table):
`steamworks`, `steamworks-sys`, `renet_steam`, and `paste`. The Rust crate
licences are MIT or Apache-2.0. The Steamworks SDK files inside
`steamworks-sys` remain Valve's SDK terms; shipping `libsteam_api` means
accepting Valve's redistributable agreement.

### Steam multiplayer smoke checklist (owner, live Steam)

On two accounts with app **480** (or the real app id once it exists):

1. **Invite** — host opens overlay invite or in-game invite; guest joins.
2. **Friend join** — join from the friends list while the host is in a ride.
3. **Cold start** — accept invite with the game closed; verify `+connect_lobby`
   reaches the together screen.
4. **Ride list** — Find a ride returns other open lobbies on `pp=1`.
5. **Host hand-over** — host leaves; another rider becomes owner and the room
   stays up.
6. **Race lock** — after a race starts, late joins are refused in the lobby.

## Steam Cloud

Auto-Cloud should sync the Godot user-data folder for the project name
`Penguin Pass`, and only the files a new machine needs to resume:

| Root | Path | Files |
| --- | --- | --- |
| LinuxXdgDataHome | `godot/app_userdata/Penguin Pass` | `settings.toml`, `records.toml`, `arcade.toml`, `rides/*.fit` |
| WinAppData | `Godot/app_userdata/Penguin Pass` | the same names |
| MacAppSupport | `Godot/app_userdata/Penguin Pass` | the same names |

Do not sync `strava.toml`. It holds the Strava client secret and the
OAuth access and refresh tokens. A cloud copy would put those secrets
on every machine signed into the Steam account.

These paths are the desktop layout described for Linux in `docs/play.md`
and `docs/game.md`. The Windows and macOS roots are Valve's Auto-Cloud
names for `%APPDATA%` and `~/Library/Application Support`. They were not
checked on those systems. Godot's exported `user://` directory name was
not confirmed on Windows or macOS.

## 3. Which Steam Linux Runtime

The library is compiled in the Steam Runtime 4 SDK image named in
`tools/Containerfile`. Valve's [Steam Runtime README](https://github.com/ValveSoftware/steam-runtime/blob/master/README.md)
says new native Linux games should be built in that SDK, then selected as
**Steam Linux Runtime 4.0** in Steamworks under **Installation → Linux
Runtime**. The same page says the default for a newly published native Linux
game is still the old scout runtime, and that Steam Linux Runtime 4.0 is
installed with `steam steam://install/4183110` (app ID 4183110).

After `PROFILE=release ./x build` on this machine, `objdump -T` on
`godot/bin/libpp_godot.release.so` shows **GLIBC_2.35** as the newest glibc
symbol. This machine's glibc is 2.43 (`ldd --version`). A player whose
system glibc is older than 2.35 cannot load the `.so` unless Steam runs it
inside a runtime that has a new enough glibc.

Valve's steamrt4 platform source list
([source-required list](https://repo.steampowered.com/steamrt4/images/latest-public-beta/com.valvesoftware.SteamRuntime.Platform-amd64%2Ci386-steamrt4.source-required.txt))
includes glibc 2.41, which is newer than GLIBC_2.35. That is the runtime to
select. Leaving the default scout runtime (the README places Steam Runtime 1
under `ubuntu12_32`) will not provide GLIBC_2.35.

What `readelf -d` reports for the release library just built, and for the
Godot template from the earlier export:

| File | NEEDED |
| --- | --- |
| `libpp_godot.release.so` | `libdbus-1.so.3`, `libgcc_s.so.1`, `libm.so.6`, `libc.so.6`, `ld-linux-x86-64.so.2` |
| `penguin-pass.x86_64` (Godot 4.7.2 release template) | `librt.so.1`, `libpthread.so.0`, `libdl.so.2`, `libm.so.6`, `libc.so.6`, `ld-linux-x86-64.so.2` |

`ldd` on this SteamOS resolves every direct dependency of the `.so`,
including `libdbus-1.so.3` to `/usr/lib/libdbus-1.so.3`. That copy of
libdbus also needs `libsystemd.so.0` (`readelf -d` on the system library).
The same steamrt4 source list includes `dbus` 1.16.2 (which ships
`libdbus-1.so.3`), `systemd` 257 (which ships `libsystemd.so.0`), `glibc`
2.41, and `gcc-14` (which ships `libgcc_s.so.1`). The runtime container
itself was not booted here.

The Godot template's list is short because the official binary loads
Wayland, X11, and Vulkan with `dlopen`. An earlier exported run printed a
Vulkan line for the Radeon 890M, so those libraries were found on this
machine. That run was before this library linked D-Bus.

## 4. Launch options

In Steamworks, add one Linux launch option. Valve's uploading page says the
executable path is relative to the depot root, with no leading slash.

| Field | Value |
| --- | --- |
| Executable | `penguin-pass.x86_64` |
| Arguments | `--fullscreen` |
| Working directory | empty |

`--fullscreen` is accepted by the release export template (`--help` marks
it available on release templates). The project file still opens a 1280x800
window, so without that argument a double-clicked binary is windowed.
Setting full screen in `project.godot` is described at the end of this file.

Do not point the store launch option at `tools/penguin-pass.sh` or at the
flatpak. Those are the desktop proof of concept.

## 5. Steam Deck and Steam Machine review

Valve's checklist is [Steam Deck and Steam Machine Compatibility Review](https://partner.steamgames.com/doc/steamdeck/compat).
A native Linux build is what they test when one exists. Proton is the
fallback if the native build fails. Items that apply here:

- **Controller.** The ride is playable with Deck buttons: D-pad and the
  triggers change power, Y switches camera, Start pauses and a second Start
  quits. Those bindings are installed in code (`crates/pp-godot/src/input_map.rs`).
  The game does not call the Steam Input API. The review page says glyphs
  must match the controller in use, and recommends the Steam Input API for
  that. There is no on-screen button prompt in the current HUD. A later
  prompt that draws keyboard letters would fail this check.
- **Text input.** The review requires an on-screen keyboard, via Steamworks
  or a built-in one, if the game asks the player to type. The settings menu
  is not built, so there is no text field yet. Adding a rider name or an FTP
  field later has to meet this.
- **Default controller config.** Players must not change an in-game setting
  to enable the gamepad. The bindings are installed at startup, which matches
  that rule. It was not submitted for review.
- **Resolution and text.** The project is 1280x800, which the review page
  lists as the preferred Deck resolution. The smallest text must be at least
  9 pixels high at 1280x800, and they recommend 12. That height was not
  measured here.
- **Frame rate.** The review wants a default that holds 30 fps at 800p on
  Deck and 1080p on Steam Machine. `docs/game.md` records about 7 ms frames
  on this machine's desktop GPU. Deck and Machine were not tested.
- **Launcher.** The review says a launcher must itself be navigable with a
  controller, and recommends not having one. The store build should start
  `penguin-pass.x86_64` directly.
- **No "unsupported hardware" dialog.** The game does not show one.

Request the review from the app's Technical Tools page after a normal build
review has passed. The compat page says that order is required.

## 6. Bluetooth inside the runtime

Penguin Pass talks to trainers through BlueZ on the **system** D-Bus
(`org.bluez`), the same bus `./x scan` uses on the host. Steam Linux
Runtime 4.0 is a `pressure-vessel` container; the question is whether that
container can reach the host's BlueZ without calling `Connect` or setting
grade.

**Verified on this SteamOS machine (2026-11-21).**

Steam Linux Runtime 4.0 is installed from app ID **4183110**
(`appmanifest_4183110.acf`) at:

`~/.local/share/Steam/steamapps/common/SteamLinuxRuntime_4`

Recorded versions: **steamrt4** `4.0.20261021.265997`, **pressure-vessel**
`0.20261007.0`, container glibc **2.43**.

Inside `SteamLinuxRuntime_4/run`:

| Check | Result |
| --- | --- |
| `dbus-send` on `PATH` | **Not installed** (`No such file or directory`) |
| `python3` | Present |
| `libdbus-1.so.3` | Present at `/lib/x86_64-linux-gnu/libdbus-1.so.3` |
| `/run/dbus/system_bus_socket` | Bind-mounted into the container |
| `/var/run/dbus/system_bus_socket` | Bind-mounted into the container |

Read-only D-Bus probe (no trainer control). `dbus-send` is absent from the
runtime image, so this uses `python3` and `ctypes` against `libdbus-1.so.3`:

```bash
RUN=~/.local/share/Steam/steamapps/common/SteamLinuxRuntime_4/run
$RUN -- python3 - <<'PY'
import ctypes
from ctypes import c_char_p, c_int, c_void_p, byref

lib = ctypes.CDLL("libdbus-1.so.3")
DBUS_BUS_SYSTEM = 1
dbus_bus_get = lib.dbus_bus_get
dbus_bus_get.argtypes = [c_int, c_void_p]
dbus_bus_get.restype = c_void_p
conn = dbus_bus_get(DBUS_BUS_SYSTEM, None)
if not conn:
    raise SystemExit("SYSTEM_BUS_CONNECTED: FAIL")
print("SYSTEM_BUS_CONNECTED: OK")

# Introspect org.bluez at / and /org/bluez (read-only; no Connect).
dbus_connection_send_with_reply_and_block = lib.dbus_connection_send_with_reply_and_block
# … call org.freedesktop.DBus.Introspectable.Introspect on each path …
PY
```

The message-send helpers are a short `ctypes` wrapper around
`dbus_connection_send_with_reply_and_block` (same harness as the 2026-11-21
run). Do not use `dbus-send` here; it is not in the runtime image.

That read-only probe exited **0** with:

- `SYSTEM_BUS_CONNECTED: OK`
- `Introspect /` on `org.bluez` → `<node name="org"/>` (705 bytes)
- `Introspect /org/bluez` → `<node name="hci0"/>` (999 bytes)

So the system bus and BlueZ's object tree are visible from inside the
runtime container. Do not call `Connect` or set resistance in this check.

**Release binary inside the runtime.** The exported player also starts
cleanly under the same `run` wrapper:

```bash
RUN=~/.local/share/Steam/steamapps/common/SteamLinuxRuntime_4/run
DIST=dist/penguin-pass-linux-x86_64/penguin-pass.x86_64
$RUN -- "$DIST" \
  --no-bluetooth --fake-trainer --audio-driver Dummy --no-music --no-sound \
  --dashboard-port 0 --quit-after 2 --settings /tmp/pp-steamrt-settings
```

Observed (2026-11-21): Vulkan **1.4.350** (`AMD Radeon 890M Graphics (RADV
STRIX1)`), `PENGUIN_PASS_ASSETS models=11 textures=7 sky=1`,
`PENGUIN_PASS_SOUND files=26 missing=0`, `PENGUIN_PASS_READY_MS 3929`, exit **0**.

**Still to verify:** an interactive ride that opens a real BLE connection to
a trainer from inside the runtime (and from Steam Game Mode), not just
read-only Introspect and a fake-trainer launch.

## 7. Store assets and trailers

Sizes are from [Graphical Assets](https://partner.steamgames.com/doc/store/assets)
(the page says the larger capsules have been required since August 2024).

Required:

| Asset | Size |
| --- | --- |
| Header capsule | 920 x 430 |
| Small capsule | 462 x 174 |
| Main capsule | 1232 x 706 |
| Vertical capsule | 748 x 896 |
| Screenshots | at least 1920 x 1080, 16:9 |
| Shortcut icon | 256 x 256, png or ico |
| App icon | 184 x 184 jpg |
| Library capsule | 600 x 900 |
| Library hero | 3840 x 1240 png |
| Library logo | 1280 wide and/or 720 tall, png |
| Library header | 920 x 430 |

`docs/img/shots/` already has 1280x800 pictures and one 1920x1080 TV shot.
The store screenshots need to be at least 1920x1080.

A trailer is required for the Steam release process. Early Access
specifically requires a **gameplay** trailer. Rules are on Valve's
[Trailer](https://partner.steamgames.com/doc/store/trailer) page.

| Topic | Requirement |
| --- | --- |
| Resolution | Up to **1920 × 1080**; **16:9** preferred |
| Frame rate | **30/29.97** or **60/59.94** fps |
| Bitrate | **5,000+ Kbps** |
| Container | `.mp4`, `.mov`, or `.wmv` |
| Steam preset | **H.264** video (**20 Mbps**), **AAC** stereo audio (**192 Kbps**, **44.1 kHz** or **48 kHz**) |

Categorize the first trailer as **Gameplay** and keep the in-game HUD visible.
Upload ahead of release: Steam will not allow releasing while a trailer is
still in the encoding queue.

For repeatable 1920×1080 60 fps gameplay clips, run `./x trailer` (calls
`tools/steam/make-trailer.sh`, `tools/steam/trailer-script.json`,
`tools/tts_gemini.py`, and `godot/tests/clip.gd`). It synthesizes and caches
narration clips under `target/trailer/vo/` (set `VO=0` for music-only or
`VOICE=Zephyr` to switch voices; set `REUSE_CLIPS=1` to remux existing scene
clips), writes the full **1080p60** Steam upload master to
`target/trailer/trailer.mp4` (gitignored), plus a smaller **720p30** web copy
at `docs/img/trailer.mp4`, a branded poster frame at
`docs/img/trailer-poster.jpg` for the README and GitHub Pages, and YouTube
thumbnail variants at `docs/img/trailer-thumb-*.jpg` (built by
`tools/steam/make-thumbnails.py`). Set `WRITE_WEB=0` to skip updating
`docs/img/`. The default cut showcases Penguin Pass, Harbour Crit, Fjord
Shelf, Welcome to the Jungle, Salt Basin, Vineyard Terraces, Cinder
Corkscrew, Double Crossover, a structured ERG workout, a ride-together group
in Millbrook Crossing, a 3D PR celebration, and a starlit Redrock night ride.
`./x trailer penguin harbour` captures just those two. Desktop capture or Godot
`--write-movie` still works; encode to the H.264/AAC preset above.

## 8. Licences and credits

The game's own code is licensed under the MIT License (`LICENSE` at the
repo root). `./x export` copies `LICENSE` into `licenses/LICENSE`.

**Art.** Every file under `godot/assets/` is CC0 1.0, as recorded in
`docs/assets.md` and in each pack's `LICENSE.txt`. The Quaternius file
points at <https://creativecommons.org/publicdomain/zero/1.0/>. CC0 does
not require credit. The credits table in `docs/assets.md` is still the
text to put on the store page. `./x export` copies `docs/assets.md` to
`licenses/assets.md` and copies each pack's `LICENSE.txt` and `SOURCE.md`
to `licenses/assets/...`.

When coach announcer clips ship (`docs/voice.md`), complete Steam's content
survey pre-generated AI disclosure for that synthetic voice before release.

**Godot.** Godot is MIT. The engine's [licence compliance page](https://docs.godotengine.org/en/stable/about/complying_with_licenses.html)
says the MIT notice has to ship with the game, and that third-party code
inside Godot is listed in `COPYRIGHT.txt`, which should be included and
renamed so it is not confused with the game's own licence. `./x export`
writes `licenses/GODOT-LICENSE.txt` and `licenses/GODOT-COPYRIGHT.txt`,
taken from the Godot release tag matching
[`tools/godot-version`](../tools/godot-version) (`<version>-stable`). Those
two text files are not in Godot's `SHA512-SUMS.txt`. Their SHA-256 is in
`tools/godot/<version>/license-sha256.txt` after `./x fetch`. The export
templates and the editor zip are checked against `SHA512-SUMS.txt`.

**Rust crates.** Do not type licence terms from memory. From the toolbox
image, print the `license` field of every crate the workspace builds:

```bash
podman run --rm \
  -v "$PWD:/src" \
  -v penguin-pass-cargo:/usr/local/cargo/registry \
  -v penguin-pass-git:/usr/local/cargo/git \
  -w /src \
  -e CARGO_HOME=/usr/local/cargo \
  penguin-pass-toolbox \
  cargo tree --workspace --prefix none -f '{p} {l}'
```

That field is the SPDX string from each crate's `Cargo.toml`. The text you
must ship is the `LICENSE` file in that crate (cargo registry, or the
crate's repository), not a paraphrase. `pp-godot` is what the game library
links today. `pp-trainer` brings `btleplug` and `dbus` when the trainer is
wired into the scene. Re-run the command after that change and copy any
new notices into `licenses/`.

This session did not finish that `cargo tree` run. The builds used the
toolbox image, and a later `podman image exists penguin-pass-toolbox`
failed, so the list was not captured. Run the command above rather than
pasting a guessed table into the store page.

## 9. Still unverified

- Game Mode, Steam Link, and Remote Play.
- A real-trainer BLE session from inside Steam Linux Runtime 4.0 / Game Mode
  (section 6 verified read-only BlueZ Introspect and a fake-trainer launch
  only).
- Deck frame rate at 800p and Steam Machine at 1080p defaults (section 5).
- Release-export shutdown. An earlier export printed `PENGUIN_PASS_READY_MS`,
  then glibc reported `double free or corruption` and died with signal ABRT
  (exit 134). A debug export of that project exited 0.
  `GLTFDocument::generate_scene` returns a node that is not in the tree.
  Dropping the `Gd` does not free it, so the mesh, materials, and textures
  stayed alive until shutdown. The renderer freed those leftover RIDs, and
  ObjectDB then freed the nodes, which freed the same RIDs again. That
  second free is the abort, and it showed up in the release template.
  `load_gltf` (`crates/pp-godot/src/assets.rs`) and `load_model`
  (`crates/pp-godot/src/world/landmarks.rs`) keep the mesh and call `free()`
  on the generated scene while the engine is still up. Checked on this
  tree's `./x export`: multiple windowed `--quit-after 3` runs exited 0, menu
  Quit exited 0, and several runs with the companion dashboard bound to an ephemeral
  port exited 0. A `--verbose` quit printed no ObjectDB line and no glibc
  double-free line. Those runs passed `--no-bluetooth --fake-trainer`,
  `--audio-driver Dummy`, and a temp `--settings` file.
- Deck text height and any future text entry in settings.
- A full third-party Rust licence list (the command is above).
- Whether this Steam Deck's host glibc, rather than the runtime container,
  is what a store install will use. On this machine the host glibc is 2.43
  and the binary ran without the container.

## Changes in files this packaging does not own

`godot/project.godot`, under `[display]`, so a double-clicked export starts
full screen without a launch argument. In the editor that is
Display → Window → Size → Mode → Fullscreen. The integer written for that
mode was not checked against a Godot class page in this session, so set it
from the editor rather than by typing a number. Until it lands, the Steam
launch option `--fullscreen` covers the store build, and `./x play` passes
`--fullscreen` itself.

[`CONTRIBUTING.md`](../CONTRIBUTING.md) `./x` workflow table lists `./x fetch`,
`./x play`, and `./x export`; `./x package` is in [release.md](release.md) and
the [AGENTS.md](../AGENTS.md) command list.

The Godot crate, one log line after assets load, so an export log can prove
the counts instead of only the absence of errors:

```text
PENGUIN_PASS_ASSETS models=<n> textures=<n> sky=<0 or 1>
```

The release-only shutdown abort in section 9 is the unfreed glTF scene
described there. Freeing that scene while the engine is up stops the
abort. This tree's release export exits 0 on quit. A debug export and
`./x play` already exited 0.

Players do not need CI to launch the game locally. Optional Steam uploads use
[`.github/workflows/steam.yml`](../.github/workflows/steam.yml) (section 2)
when repository variables and secrets are set.
