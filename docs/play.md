# Playing Penguin Pass

This is how to start the game on this Steam Deck, from the desktop and as a
non-Steam game. The store build is a later step, described in
`docs/steam-release.md`.

The launcher uses the official Godot editor binary for the version in
[`tools/godot-version`](../tools/godot-version), downloaded into
`tools/godot/<version>/` and checked against Godot's published
`SHA512-SUMS.txt`. Export presets and docs use the stable symlink
`tools/godot/current/`. It is not the flatpak. The flatpak is sandboxed:
every launch needs `--system-talk-name=org.bluez`, it has a private
`/tmp`, and a headless import of this project has already aborted. The
official binary is a normal program, so the system D-Bus (and therefore
BlueZ) is reachable without a flatpak permission, and the same download is
what `./x export` uses. The copy under `tools/godot/` survives a reboot.
A verified zip under `/tmp/godot-<version>/` is only a fetch reuse hint.

`./x fetch` downloads and checks that binary and the export templates.
`./x play` downloads the editor binary if it is missing, builds the debug
library if it is missing or older than the Rust sources, and starts the game.

## First launch

From the repo root:

```bash
./x fetch
./x play
```

`./x fetch` is once, until Godot is upgraded. `./x play` is the game.
The first play builds the library inside the Steam Runtime toolbox, which
takes longer than later plays. The command passes Godot's `--fullscreen`.
On a normal start the game loads your settings, starts the companion dashboard when
that is enabled, and auto-connects to a remembered trainer if there is one.
A remembered heart-rate strap uses the same shared Bluetooth discovery: the
session waits until that strap shows up, including when its random address
changed since the last ride, then connects without opening **Heart rate**.
With no trainer it uses the simulated rider. Flags for a run that must not
touch Bluetooth are below, and the full list is in `docs/game.md`.

A window that does not cover the screen:

```bash
./x play --windowed --resolution 1280x800
```

`--quit-after 90` quits after that many frames. That is a Godot flag, useful
for a short check. Leave it off when you want to ride. Timed checks,
non-interactive launches (stdout is not a terminal), and `./x play
--background` start minimized and do not take keyboard focus. Pass
`--foreground` on a scripted launch when you need to see the window. A
normal `./x play` in a terminal still opens fullscreen (or `--windowed`)
in the foreground.

Automated `./x shots`, `./x course-shots`, menu and HUD shot scripts, trailer
clip capture, and rider-preview picture runs set `PENGUIN_PASS_BACKGROUND=1`,
force `--windowed`, and use `tools/godot-background.sh` to keep the Godot
window minimized for the whole process.

Computer builds default to Forward+ with TAA off. Android and iOS keep the
Mobile renderer. Settings → Display can turn TAA on, set MSAA to
Off, 2x, 4x, or 8x, and set 3D scale. TAA is Forward+ only. 3D scale
defaults to Native. Override at launch with
`--rendering-method mobile` or `--rendering-method forward_plus`. Those
are Godot flags, so they go before `--` when you pass game flags.

`./x play` can be started from any directory. It finds the repo from its own
path.

Anything after a literal `--` is passed to the game:

```bash
./x play --windowed -- --no-bluetooth --settings /tmp/penguin-pass-settings.toml --dashboard-port 0
```

| Flag | Effect |
| --- | --- |
| `--settings <path>` | Settings file, instead of the one under `user://` |
| `--fake-trainer` | Two fake trainers, no radio |
| `--no-bluetooth` | Do not use Bluetooth |
| `--track-simulated` | Store segment records, arcade scores, coach peaks, and FIT files from the simulated rider (off by default) |
| `--dashboard-port <n>` | Companion dashboard port. `0` picks a free port |
| `--dashboard-loopback` | Companion dashboard listens on 127.0.0.1 only |
| `--skip-title` | Start on the road instead of the title screen |
| `--play-through` | Title, Start, a short ride, End ride, then Quit |
| `--no-music` | Start with the music bus muted |
| `--no-sound` | Start with ambience and effects silent |
| `--sound` | Keep ambience and effects on for a smoke, picture, bench, or `--quit-after` run |
| `--sound-capture <file.wav>` | Record a short scripted ride to that wav and quit. Implies `--sound` |
| `--no-hud` | Hide the console, the chips, and toasts |
| `--net-host` | Host a ride on this network at port 7979 |
| `--net-host=<port>` | Host on this network at the given port |
| `--net-join <address>` | Join an IPv4 address, with an optional `:port` |
| `--net-fake-riders <n>` | Put `n` scripted remote riders in a local room (`0` to `15`) |
| `--net-autostart` | Host starts the shared countdown once another rider is in the room, or immediately with `--net-fake-riders` |

On a **Steam build** (`STEAM=1 ./x build`), Steam may start the game with
`+connect_lobby <64-bit lobby id>` when the player accepts an invite or
presses Join Game. That is not a user argument after `--`; Godot passes it
in the engine command line. The game parses it like a lobby join and opens
the ride-together screen. It cannot be combined with `--net-host` or
`--net-join`.

`PENGUIN_PASS_NET_HOST`, `PENGUIN_PASS_NET_JOIN`, and `PENGUIN_PASS_NET_FAKE_RIDERS` mirror the flags. `PENGUIN_PASS_TRACK_SIMULATED` mirrors `--track-simulated`. You cannot pass `--net-host` and `--net-join` together; the game reports that as a launch error.

When any net flag is set, the game prints `PENGUIN_PASS_NET role=… riders=… state=… peers_drawn=…` to stdout whenever the rider count, ride state, or drawn peers change.

## Steam multiplayer builds

Steam lobbies and relay are optional. The default `./x build` does not link
`libsteam_api`. A Steam depot build uses `STEAM=1 ./x build`, which enables
the `steam` feature on `pp-godot`, copies `libsteam_api.so` into
`godot/bin/`, and tries `SteamLobby` at start-up. When Steam is not
running, the game prints one sentence to stderr and keeps the direct UDP
lobby. Set `PENGUIN_PASS_STEAM_APP_ID` to override the test app (default
**480**). Local dev can also use `steam_appid.txt` with `480` beside the
game binary; do not ship that file in a depot.

## Riding together without Steam

On the same home network, a build with LAN discovery can list open rides
without typing an address. The host advertises over mDNS; other copies on
that network see them under **Find a ride** in the ride-together hub.
Traffic is plain UDP on port **7979** by default (`--net-host` and
`--net-host=<port>`).

Joining by address always works. Enter the host's IPv4 address in the
address row, with `:port` when the host did not use 7979.

**Tailscale** gives each machine a reachable tailnet address. Use the other
rider's Tailscale IP in the address row the same way you would a LAN
address. Tailscale does not carry multicast, so mDNS discovery usually does
not show rides across a tailnet; one rider reads out their address and the
others type it.

### Two copies on one machine

This is the check run on 28 November 2026. It needs a built library and the
Godot binary from `./x fetch`:

```bash
ROOT=$PWD
# shellcheck source=tools/godot-env.sh
source tools/godot-env.sh
mkdir -p /tmp/pp-host /tmp/pp-guest
echo 'dashboard_enabled = false' > /tmp/pp-host/settings.toml
echo 'dashboard_enabled = false' > /tmp/pp-guest/settings.toml
"$GODOT_BIN" --path godot --headless --audio-driver Dummy -- \
  --no-bluetooth --fake-trainer --settings /tmp/pp-host/settings.toml --net-host --net-autostart &
sleep 3
"$GODOT_BIN" --path godot --headless --audio-driver Dummy -- \
  --no-bluetooth --fake-trainer --settings /tmp/pp-guest/settings.toml --net-join 127.0.0.1
```

Both copies print `PENGUIN_PASS_NET role=... riders=2 state=riding peers_drawn=1`.

The Audio section holds Music volume, Ambient sound, Sound effects, Rider
breathing, and Music folder. Ambient sound and Sound effects are 0–100
sliders, the same curve as the music volume. Rider breathing is On or Off,
and it starts Off.
Ambience keeps playing quietly on the title screen. Effects cover the bike,
the wind in your ears, and the short cues.

Smoke, picture scripts, bench runs, and `--quit-after` start with ambience
and effects off, so a check does not come out of the speakers. Pass
`--sound` when that run should play them. `--quit-after` also selects
Godot's dummy audio driver unless `--sound` or `--sound-capture` is present.
`./x smoke` and the picture scripts always use that dummy driver.

`./x play --trace` records the ride for diagnosis. It makes
`target/traces/<date-time>/` and sets `PENGUIN_PASS_TRACE_DIR` to it. The
game writes `ride.csv` there, one row per frame (`docs/session.md`). A real
trainer also writes `ble.csv`, one row per Bluetooth message
(`docs/bluetooth.md`). Both start with `unix_ms`, so they line up.

`--scratch-data` (or `PENGUIN_PASS_SCRATCH_DATA=1`) points Godot's XDG
directories at `dist/xdg/` so a check does not read or write your settings.
A normal `./x play` does not set those variables. Settings then live in the
usual place for the official Godot binary on this machine:

`/home/deck/.local/share/godot/app_userdata/Penguin Pass/settings.toml`

That is not the Flatpak path in `docs/game.md`. This launcher does not use
the Flatpak.

## Desktop entry

`tools/penguin-pass.desktop` is not installed. It points at
`tools/penguin-pass.sh` and uses `godot/icon.svg`. The script does not build
and does not need a terminal. Run `./x play` once so the library exists,
then either:

- In the file manager, open `tools/penguin-pass.desktop` (KDE may ask you to
  trust it the first time), or
- Copy that file to `~/.local/share/applications/` yourself if you want it in
  the application menu.

If the repo moves, edit the `Exec` and `Icon` lines. They are absolute paths
for this checkout. The script itself finds the repo from its own location.

The script returns the game's exit code. Settings and the log use your
normal directories, described below. `--scratch-data` is the switch that
keeps a test run inside `dist/xdg/`.

## Playing on a TV (Steam Link and Remote Play)

### Add Penguin Pass as a non-Steam game

This puts the game in the library so Game Mode can see it and Steam Link or
Remote Play can send it to a TV. These clicks were not run in Game Mode here.
They are the desktop-client steps.

1. In Desktop Mode, open Steam.
2. Menu **Games**, then **Add a Non-Steam Game to My Library**.
3. **Browse**, and choose `/home/deck/repos/training_game/tools/penguin-pass.sh`.
4. Name it Penguin Pass. In the shortcut's properties you can set the icon
   to `/home/deck/repos/training_game/godot/icon.svg`.
5. Switch to Game Mode. The shortcut is in your library with the other games.
6. On the TV, install Steam Link (or use Remote Play) and start Penguin Pass
   from the library. Steam streams a non-Steam shortcut the same way it
   streams a store game.

The shortcut runs the last build. It does not compile. After you change the
game, run `./x play` or `./x build` on the desktop before you go back to
Game Mode.

Game Mode, Steam Link, and Remote Play were not tested from this session.
What was tested is the desktop launch, written up at the bottom.

### Matching the TV's resolution

By default the Steam Deck runs games at **1280×800** (16:10). On a 16:9 TV
that usually means letterboxing and a softer picture than the TV's native
panel.

In Steam Game Mode, open Penguin Pass → **Properties** → **General** →
**Game Resolution** and set it to **Native** (or **1920×1080**). In Steam's
**Remote Play** host settings, turn on **Change desktop resolution to match
streaming client** so the Deck adopts the TV's size while you stream.

`godot/project.godot` already sets `window/stretch/mode="canvas_items"` and
`window/stretch/aspect="expand"`, so when the game runs at 1080p on a 16:9 TV
the 3D view and HUD fill the screen without squashing the image.

### Google Cast without Steam

On the same home network as your Chromecast or Google TV, open **Cast to TV**
on the title screen or **Settings → Cast to TV**, pick 720p or 1080p, then
select your TV. The game sends the
ride, HUD and stereo audio. The Cast row shows **Real-time mirroring** or
**Buffered HLS**. Mirroring skips old pictures to keep up. Start with
**Settings → Cast delay** off, especially if switching from HLS. Increase
it only if trainer resistance arrives before the hill. It has no effect
on Steam Link. Use **Stop casting** on the Cast page to switch back. If Cast
errors mid-ride, open the Cast page again and use **Reset Cast** to reconnect
the last TV without ending the ride.
This requires FFmpeg; see [Google Cast](google-cast.md) for codecs,
network requirements and playback delay.

## Controls

The simulated rider is the keyboard, the Steam Deck gamepad, a Zwift
controller, or an OpenBikeControl remote. Hold the power keys and the 25 W
step repeats. Esc, a click on the menu chip, Start, Zwift On/Off, or
OpenBikeControl Menu opens the menu (rider and bike weight, FTP, trainer
difficulty, the companion dashboard, full screen, restart, quit). The
powerup chip and the menu chip name the Deck, Zwift, and OpenBikeControl
buttons beside the keyboard keys. The bindings and the menu are written
up in `docs/game.md`.

Turn on **Settings → OpenBikeControl** to take remotes over Bluetooth
and the local network. The default is off. The game looks on Bluetooth
and the local network. Guest Wi-Fi can block mDNS. BikeControl can
bridge Di2, AXS, and Zwift remotes onto that path. Native Zwift Click,
Play, and Ride keep their own setting. When BikeControl already holds a
Zwift remote, turn Zwift controllers off so the two Bluetooth centrals
do not fight. A first hardware ride of this path is still pending.

| Action | Keyboard | Steam Deck | Zwift | OpenBikeControl |
| --- | --- | --- | --- | --- |
| More power | Up, W | D-pad up, right trigger | Up, or + / right paddle when that is power | Up, Increase Difficulty, or Shift Up when that is power |
| Less power | Down, S | D-pad down, left trigger | Down, or − / left paddle when that is power | Down, Decrease Difficulty, or Shift Down when that is power |
| Move one lane slot | Left, A / Right, D | D-pad left / right | Left / Right | Left / Right, or Steer Left / Steer Right |
| Use a powerup | Space, E | X | A | Select, or Power-up 1–3 |
| Cycle camera (chase, scenic, handlebars, drone, helicopter) | C | Y | Y | Camera |
| Look around | I, J, K, L, or drag in the 3D view | Right stick | | |
| Look behind (hold) | Q | LB | | |
| Recenter camera | V, middle mouse click | Right-stick click (R3) | | |
| Brake (hold) | B | B | B | Brake (hold or analog) |
| Full screen | F11 | | | |
| Menu | Esc | Start | On/Off | Menu, or Pause |

Power stays between 0 and 1500 W. Closing the window also leaves the game.

## Where settings and the log are

A normal launch does not redirect `XDG_DATA_HOME`, `XDG_CONFIG_HOME`,
`XDG_CACHE_HOME`, or `XDG_STATE_HOME`. Godot then stores `user://` for the
official binary at:

`/home/deck/.local/share/godot/app_userdata/Penguin Pass/`

The settings file there is `settings.toml`, unless you pass `--settings`.

The log is under the XDG state directory, not under `dist/`. `dist/` is
build output and is wiped without warning, and a player's log should
outlive that. On this machine, with `XDG_STATE_HOME` unset, the file is:

`/home/deck/.local/state/penguin-pass/play.log`

Each launch appends a header with the working directory and the Godot
arguments, then the game's output, then an exit line. A line
`PENGUIN_PASS_READY_MS` followed by a number means the scene finished
starting. That number is milliseconds.

`--scratch-data` sets the four XDG variables to `dist/xdg/{data,config,cache,state}`.
The log for that run is `dist/xdg/state/penguin-pass/play.log`.
`tools/penguin-pass.sh --print-paths` prints the paths it would use and
does not start the game.

## What is not working yet

- The store package is `./x export`, not this launcher. See
  `docs/steam-release.md`. The release export starts, then aborts during
  shutdown (exit 134). `./x play` exits 0.
- Pairing a trainer from inside Steam's Linux runtime container has not
  been tested. `./x play` does not connect to a trainer.
- Game Mode and streaming to a TV were not tested here.
- A Sony Bravia reported Google Cast playback at 1080p. See the
  [Cast verification notes](google-cast.md#status).
- The project window mode is still 1280x800 windowed. `./x play` asks
  Godot for full screen on the command line. A double-clicked export does
  not, until `project.godot` sets the window mode or the Steam launch
  options pass `--fullscreen`.

## What was run on this machine

`./x smoke` printed `PENGUIN_PASS_SMOKE_OK 0.1.0` and exited 0.

`./x play --windowed --resolution 1280x800 --quit-after 90` was run twice
from the repo, then once as `/home/deck/repos/training_game/x play` from
`/tmp`. Each printed `PENGUIN_PASS_READY_MS` and exited 0. The launcher
script was also started from `/tmp`; its log line recorded `cwd=/tmp` and
it exited 0. A full-screen session was not left up. The default `./x play`
passes Godot's `--fullscreen` and was not the run used for those checks.
