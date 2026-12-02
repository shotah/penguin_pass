# Google Cast

Penguin Pass on a TV: the 3D ride, the HUD, and the menus, streamed from
the computer or Steam Deck over the home LAN to a Chromecast, Google TV,
or Android TV stick. The TV shows what you see in the game window, at
16:9, not ride numbers in a browser.

## Status

**Built — Option A (Default Media Receiver `CC1AD845`).** [`pp-cast`](../crates/pp-cast)
browses `_googlecast._tcp.local.` with mDNS, runs a CastV2 session over
TLS (`rust_cast`), and serves a live HLS feed at `/cast/stream.m3u8`
(`ffmpeg` H.264 with VA-API when available, `libx264` fallback).
[`pp-session`](../crates/pp-session) stores **Cast quality** (720p / 1080p)
in `settings.toml`, starts the cast HTTP server on demand, and accepts
encoded frames on a background path. [`pp-view`](../crates/pp-view) adds
**Settings → Cast to TV** (device list, quality, stop). [`pp-godot`](../crates/pp-godot)
renders at TV resolution in an offscreen `SubViewport` (shared
`World3D`, HUD reparented), mirrors the chase camera, captures frames at
30 fps with async GPU readback, and shows single-render **Deck card**
mode on the local screen while the TV is active.

**Verified:** unit and integration tests, `./x lint`, `./x typecheck`, and
`./x smoke` headless on Linux. On this Steam Deck, HLS encoding probes
pass for both VA-API and `libx264` fallbacks.

**Not verified yet:** end-to-end playback on a physical Chromecast or
Google TV over home Wi-Fi, real-world glass latency and thermals during
long rides, and **Option B** (custom Web Receiver / WebRTC) — still
future work.

[`pp-cast`](../crates/pp-cast) also serves the
[companion dashboard](companion-dashboard.md): live telemetry in a browser
on port 7878. That is numbers and the lap profile. Google Cast is the game
picture on a television. The two share the cast HTTP server on the LAN,
but they are different products.

Casting works the same no matter how you launched Penguin Pass: Flatpak,
`./x play`, a desktop export, or the Steam non-Steam shortcut. For
streaming the whole desktop or game window to a TV today, use Steam Link or
Remote Play. The steps are in [Playing on a TV (Steam Link and Remote Play)](play.md#playing-on-a-tv-steam-link-and-remote-play).

## The short version

- **Discovery.** The game browses `_googlecast._tcp.local.` on the LAN,
  reusing `mdns-sd` (already in [`pp-net`](../crates/pp-net) for ride
  together).
- **Control.** CastV2 over TLS on TCP port 8009: load a receiver, start
  playback, pause, stop.
- **Media.** `pp-cast` serves a live H.264 stream over HTTP (default
  receiver) or a WebRTC track (custom receiver), on the same host that
  already serves the companion dashboard. URLs come from
  `CastServer::urls()` plus new cast paths.
- **Picture.** An offscreen `SubViewport` in [`pp-godot`](../crates/pp-godot)
  renders the shared `World3D` and HUD at the TV target resolution
  (16:9, typically 1920×1080), not at the Deck's 1280×800 window.
- **Frame loop.** GPU frames are read with
  `RenderingDevice::texture_get_data_async` (same path as segment
  screenshots in `game.rs`). Encoding runs on a background thread. A
  bounded one- or two-slot channel drops frames on backpressure so
  `Session::tick` and `_process` never wait.

## Receiver options

| | Option A: Default Media Receiver | Option B: Custom Web Receiver |
| --- | --- | --- |
| App ID | `CC1AD845` (Google's stock player) | Your own Cast app (Developer Console) |
| Registration cost | $0 | $5 one-time |
| Internet on the TV | Not required after cast session starts | Tiny receiver HTML once (can cache); video stays LAN |
| Transport | HTTP live H.264 (fragmented MP4 or low-latency HLS) from `pp-cast` | WebRTC video/audio on the LAN |
| Typical latency | ~2–4 s buffer | ~100–250 ms |
| TV resolution | CastV2 `GET_STATUS` does not expose raw panel pixels; game defaults 1920×1080 16:9, with a **720p / 1080p** setting | Receiver JS uses `cast.framework.CastReceiverContext.getInstance().getDeviceCapabilities()` and viewport size to report real display size back to the game |
| Companion dashboard on TV | Separate: open the browser URL, or cast a tab | Same receiver page can show dashboard-only mode without re-encoding 3D |
| Offline LAN | Fully offline on home Wi-Fi | Video/audio offline; first load of receiver page needs GitHub Pages or a cached copy |

**Option A** fits steady riding and workouts where a few seconds of glass
latency is acceptable. **Option B** fits lanes, fish, powerups, and menu
navigation where the TV should feel like a second screen.

**Open decision before implementation:** ship Phase 1 with `CC1AD845`
only (no Google developer account, zero recurring cost) or go straight to
the custom Web Receiver on
[`site/`](https://shotah.github.io/penguin_pass/) for low latency.

## Rendering at the TV's resolution

The main window on Steam Deck is **1280×800** (16:10). Capturing that
viewport and stretching it to a 16:9 TV letterboxes or softens the image.
Pillarboxing on a 1080p or 4K panel wastes pixels and makes HUD text
small.

**Dedicated offscreen `SubViewport`**

- Size the sub-viewport to the cast target: **1920×1080** by default, or
  **1280×720**, or dimensions reported by a custom receiver / user
  setting.
- Call `set_world_3d` so it shares the ride's existing `World3D`.
- Each frame, copy the active `Camera3D` transform and field of view from
  the main chase (or drone) camera.
- Draw HUD and menus on a `CanvasLayer` inside the sub-viewport. Godot
  already uses `window/stretch/mode="canvas_items"` and
  `window/stretch/aspect="expand"` in `godot/project.godot`; the HUD
  layout scales the same way inside the sub-viewport.

**Single-render Deck mode**

While casting, stop drawing the 3D world on the local 1280×800 viewport.
Show a lightweight card instead: `Casting to <TV> · 1080p`, live watts,
and the usual pause/menu controls. The GPU renders the scene once, at TV
resolution, which keeps frame rate and thermals under control on Deck
hardware.

**4K TVs**

Default 3D render size stays **1920×1080**. The TV upscales. An optional
quality setting may raise internal resolution later; the design caps
default output on Deck so rides stay smooth.

## Capture, encoding, and audio

**Capture.** After the sub-viewport renders, `pp-godot` requests an async
readback from the viewport texture via `RenderingDevice::texture_get_data_async`,
mirroring `save_segment_screenshot` in
[`crates/pp-godot/src/game.rs`](../crates/pp-godot/src/game.rs). Completed
buffers go to `pp-cast` through a channel with capacity 1–2. If the encoder
falls behind, drop the oldest pending frame.

**Video.** Prefer hardware H.264 through VA-API on Linux and Steam Deck.
The Flatpak manifest already grants `--device=dri` and `--share=network` in
[`packaging/flatpak/io.github.shotah.PenguinPass.yml`](../packaging/flatpak/io.github.shotah.PenguinPass.yml).
Software H.264 (`openh264` or `x264`) is the fallback when VA-API is
missing. VideoToolbox and MediaFoundation are platform follow-ups for
macOS and Windows exports.

**Audio.** Tap the Master bus with Godot `AudioEffectCapture`. Encode to
Opus for the WebRTC receiver or AAC for fragmented MP4 / HLS. Video-only
casting is an acceptable first milestone.

**Server.** Extend the existing `axum` router in `pp-cast` with stream
endpoints (and signaling for WebRTC when Option B is enabled). The
companion dashboard keeps its current routes; cast media is additional.

## Crate ownership and UI

Boundaries match [AGENTS.md](../AGENTS.md).

| Crate | Owns |
| --- | --- |
| [`pp-cast`](../crates/pp-cast) | mDNS browse for `_googlecast._tcp.local.`; CastV2 TLS client and Protobuf framing; HTTP stream and WebRTC endpoints; encoder and cast I/O on background threads |
| [`pp-session`](../crates/pp-session) | Discovered Cast devices, active session state, start/stop commands, cast quality in `settings.toml` |
| [`pp-view`](../crates/pp-view) | Settings rows: **Cast to TV**, device list, **720p / 1080p**, **Stop casting**; strings for local "Casting to &lt;TV&gt;" status |
| [`pp-godot`](../crates/pp-godot) | Offscreen `SubViewport`, camera and HUD mirroring, async readback, Deck casting card while the main view is idle |

The frame loop rule still applies: discovery, CastV2, encode, and network
send do not block `Session::tick`, `Trainer::latest_sample`, or Godot
`_process`.

## Testing and verification plan

### Automated (no Cast hardware, no LAN discovery against real TVs)

Use the same headless flags as the rest of the project:
`--no-bluetooth` and `--fake-trainer`.

| Area | What to test |
| --- | --- |
| `pp-cast` | CastV2 message framing, mDNS TXT record parsing, session state machine, stream URL construction |
| `pp-session` | Device list updates, start/stop idempotency, settings round-trip for 720p/1080p |
| `pp-view` | Menu strings and selection rules (unit tests, no Godot) |
| Godot | `./x smoke` after sub-viewport capture exists; optional headless check that a loopback fMP4 or test pattern is served |

Tests must not open the public internet or require a physical Chromecast
in CI.

### Real hardware checklist

On a home Wi-Fi network, from a Steam Deck (Flatpak and `./x play`) to a
Chromecast or Google TV:

- Picture fills 16:9 with no unintended pillarboxing; HUD readable from
  the bike.
- Glass-to-glass latency measured for the chosen receiver option (buffer
  vs WebRTC).
- GPU temperature and frame rate during a 20+ minute ride with
  single-render Deck mode.
- Stop casting restores the normal 1280×800 3D view without restarting the
  session.

Companion dashboard behaviour stays covered by existing `pp-cast` tests
and [companion-dashboard.md](companion-dashboard.md); this checklist is
only for Cast video.