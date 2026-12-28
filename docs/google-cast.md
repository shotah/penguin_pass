# Google Cast

Stream the 3D ride, HUD and stereo game audio from a computer or Steam Deck
to a Chromecast or Cast-enabled TV. Menus and controls stay on the computer.

1. Put the TV and computer on the same trusted LAN. The game needs `ffmpeg`
   on its PATH with either `h264_vaapi` (Linux) or `libx264`. The game
   includes Opus for mirroring. Only the HLS fallback needs FFmpeg AAC.
   A sandboxed build needs these codecs **inside** the sandbox.
2. Open **Cast to TV** on the title screen or **Settings → Cast to TV**,
   select 1080p or 720p, then pick the TV.
   If the TV is missing, try **Scan for TVs**. Guest Wi-Fi isolation can
   block discovery and media delivery.
3. Look for **Real-time mirroring** in the selected Cast row's detail.
   Keep using the computer's mouse and keyboard. The local picture stays live.
   Music, ambience and effects follow the game volume sliders. Local
   sound stays on; mute the computer's speakers at the system level if
   you hear an echo.
4. Start with **Settings → Cast delay** set to **Off**. In particular,
   remove any multi-second offset saved for the old buffered stream.
5. Choose **Stop casting** on the Cast page to end TV playback.
6. If mirroring fails mid-ride, the main **Cast to TV** row stays on
   **Error** until you recover. Opening or closing Settings during the same
   ride does not clear that failure. Open **Cast to TV** (title or Settings)
   and
   choose **Reset Cast**. That stops any leftover session, clears the error,
   searches the network again, and reconnects the last TV without making
   you pick it from an empty list. You can also select the remembered TV
   directly when it still appears in the list.

Mirroring uses authenticated Cast control and encrypted media. **Buffered
HLS** uses unencrypted HTTP and can be opened by other devices on the LAN
while casting. Neither captures the desktop or microphone.

## Matching hills to the TV

For buffered playback, compare the ride timer on both screens. Start
with the difference, for example **3.5 s** for HLS on the tested Bravia. Use left
or right to adjust in half-second steps up to 12 s. Increase the delay
if resistance arrives before the hill, decrease it if it arrives late.
The setting is saved. It only applies to the game's Google Cast stream.

With a delay set, the trainer gets flat grade until the receiver responds and
there is enough grade history. A reported stall or playback error clears
the history. Confirmation expires after one second without video acknowledgements
in mirroring, or three seconds without playback progress in HLS.
Stopping Cast, **Reset Cast** after a failed session, or setting the delay
to Off restores live grades.

Power, steering, braking, road vibration, workout targets and the game
clock stay live. This is a fixed offset, not automatic synchronization.
Recheck after buffering. For fast feedback from the picture itself, use
[Steam Link](play.md#playing-on-a-tv-steam-link-and-remote-play).

## Status

**Real-time mirroring is the default.** [`pp-cast`](../crates/pp-cast)
uses [chromiacast](https://docs.rs/chromiacast/) to speak the
[Open Screen/libcast streaming protocol](https://chromium.googlesource.com/openscreen/+/HEAD/cast/protocol/streaming_session_protocol.md)
in Rust. It does not embed Google's C++ library, install a TV app, or
require a custom Web Receiver. We reuse the game's own GPU and mixer
capture, not a desktop capture or the standalone libcast file sender.
[`pp-session`](../crates/pp-session) stores **Cast quality** (720p / 1080p)
in `settings.toml` and accepts
raw frames and samples for background encoding. [`pp-view`](../crates/pp-view) adds
title **Cast to TV** and **Settings → Cast to TV** (device list, quality,
stop, **Reset Cast** on error).
[`pp-godot`](../crates/pp-godot)
renders at TV resolution in an offscreen `SubViewport` (shared
`World3D`, HUD reparented), mirrors the chase camera, captures frames at
30 fps with async GPU readback, and displays the same viewport locally
without encoding or decoding the local picture. That Cast viewport uses
the same AA as the local ride: the Display MSAA and TAA settings,
debanding, and TAA only when the current renderer is Forward+.

**Verified on Linux:** the Sony BRAVIA 4K VH21 accepted 1080p H.264
and stereo Opus. In a two-minute simulated ride it acknowledged 3,529
video frames and 6,357 audio packets and reported 150 ms playout delay.
That is receiver feedback, not a measurement of glass-to-glass latency,
speaker output or physical trainer timing.

**Rider use (2026-12-26):** Cast to TV is in the game and in active use
on this setup. The hardware checklist below stays as a re-check after a
Cast change.

**HLS comparison:** a loopback Cast receiver fetched 720p and 1080p
segments from the running game. Both decoded to H.264 video and non-silent
stereo AAC. A Sony BRAVIA 4K VH21 discovered through the game picker
stalled with the original four-second playlist. With the longer playlist
it initially reported `PLAYING` at speed zero, then sustained normal
playback speed about ten seconds behind at 1080p before catch-up. In a
simulated ride the automatic seek moved playback from 24.3 s to 32.0 s.
The receiver subsequently reported 53.8 s at normal speed when FFmpeg
had run for about 57 s. That still leaves roughly 3–4 s of delay.

[`pp-cast`](../crates/pp-cast) also serves the
[companion dashboard](companion-dashboard.md): live telemetry in a browser
on port 7878. That is numbers and the lap profile. Google Cast is the game
picture on a television. Only HLS shares the dashboard HTTP server.

For streaming the whole desktop or game window to a TV, use Steam Link or
Remote Play. The steps are in [Playing on a TV (Steam Link and Remote Play)](play.md#playing-on-a-tv-steam-link-and-remote-play).

## The short version

- **Discovery.** The game browses `_googlecast._tcp.local.` on the LAN,
  reusing `mdns-sd` (already in [`pp-net`](../crates/pp-net) for ride
  together).
- **Control.** CastV2 over TLS on TCP port 8009: authenticate the TV,
  launch its mirroring app (`0F5096E8`) and negotiate both tracks.
- **Media.** Encrypted RTP over the negotiated UDP port, with RTCP
  receiver feedback. No segment files or HTTP player in mirroring mode.
- **Picture.** An offscreen `SubViewport` in [`pp-godot`](../crates/pp-godot)
  renders the shared `World3D` and HUD at the TV target resolution
  (16:9, typically 1920×1080), not at the Deck's 1280×800 window.
- **Frame loop.** GPU frames are read with
  `RenderingDevice::texture_get_data_async` when available, otherwise
  synchronous `texture.get_image()` on the sub-viewport. The async callback
  lands on a dedicated `TvCastReadbackSink` node (not [`Game`](../crates/pp-godot/src/game/mod.rs)),
  so readback completion cannot re-enter `Game` while `process` holds a
  mutable bind. Completed texels wait in a queue; [`TvCastRig`](../crates/pp-godot/src/tv_cast.rs)
  drains them on the next cast sync and hands frames to the encoder. At most
  three readbacks are in flight. Stopping Cast clears in-flight readbacks and
  the queue so a later session can capture again. Only the latest completed
  frame waits for the background encoder.

## Receiver compatibility

If the TV reports that mirroring is unavailable or declines the audio/video
offer, the worker tries the Default Media Receiver (`CC1AD845`) with HLS.
This requires TCP access back to the game. When the dashboard is off the
worker starts a temporary HTTP server. To force this compatibility path,
run `PENGUIN_PASS_CAST_HLS=1 ./x play`. A failed device authentication,
user stop or loss of an active stream does not trigger a second launch.

## Rendering at the TV's resolution

The main window on Steam Deck is **1280×800** (16:10). Capturing that
viewport and stretching it to a 16:9 TV letterboxes or softens the image.
Pillarboxing on a 1080p or 4K panel wastes pixels and makes HUD text
small.

**Dedicated offscreen `SubViewport`**

- Size the sub-viewport to the cast target: **1920×1080** by default, or
  **1280×720**.
- Call `set_world_3d` so it shares the ride's existing `World3D`.
- Each frame, copy the active `Camera3D` transform and field of view from
  the main chase (or drone) camera.
- Draw the HUD on a `CanvasLayer` inside the sub-viewport. Godot
  already uses `window/stretch/mode="canvas_items"` and
  `window/stretch/aspect="expand"` in `godot/project.godot`; the HUD
  layout scales the same way inside the sub-viewport.

**Single render on both screens**

The GPU renders the world once at TV resolution. A `SubViewportContainer`
displays that render in the local window and forwards pointer input to the
HUD. At 1280×800, the 16:9 ride occupies 1280×720, centred vertically.
Pause and settings remain on local layers above it. Stopping restores the
original viewport and HUD without restarting the ride.

**4K TVs**

Default 3D render size stays **1920×1080**. The TV upscales. An optional
quality setting may raise internal resolution later; the design caps
default output on Deck so rides stay smooth.

## Capture, encoding, and audio

**Capture.** After the sub-viewport renders, `pp-godot` requests an async
readback from the viewport texture via `RenderingDevice::texture_get_data_async`,
mirroring `save_segment_screenshot` in
[`crates/pp-godot/src/game.rs`](../crates/pp-godot/src/game.rs). Completed
buffers replace the pending frame in `pp-cast`. Mirroring skips stale
frames and frames over the receiver's in-flight budget before encoding.
If an encoded frame is lost, dependent frames wait for a new key frame.
FFmpeg produces an IDR every 15 encoded frames. Only HLS repeats pictures.

**Video.** Prefer hardware H.264 through VA-API on Linux and Steam Deck.
The Flatpak manifest already grants `--device=dri` and `--share=network` in
[`packaging/flatpak/io.github.shotah.PenguinPass.yml`](../packaging/flatpak/io.github.shotah.PenguinPass.yml).
Software H.264 (`libx264`) is the fallback when VA-API is
missing. VideoToolbox and MediaFoundation are platform follow-ups for
macOS and Windows exports.

**Audio.** `SoundPlayer` taps the Master bus with `AudioEffectCapture`
while connecting or casting. It removes the effect on stop, failure or
exit. The game hands off stereo floats at the actual Godot mix rate, even
between video readbacks. The queue holds at most 125 ms; a stall drops old
samples and an underrun produces silence. Mirroring uses 20 ms stereo
Opus packets (48 kHz, 96 kb/s), resampling other rates with `rubato`.
The reader keeps at most two further packets of mixer jitter. Both tracks
use the same monotonic clock. `PENGUIN_PASS_CAST_TRACE=1 ./x play` logs
acknowledgements, skipped frames, round-trip time and receiver playout.

World 3D audio is heard from the ride camera's `AudioListener3D`. The Cast
`SubViewport` camera copies that same pose each frame, so the TV mix follows
the picture. Cast still captures the mixed Master bus; local speakers stay
on, and muting them at the system level remains the echo control.

### Buffered HLS only

Two pipe writers use the same
clock so FFmpeg can read either input first. It resamples to 48 kHz and
encodes stereo AAC at 128 kb/s alongside the H.264 picture in MPEG-TS.

**Server.** FFmpeg publishes one-second segments. Wait for five complete
segments before loading the receiver, advertise the most recent twelve,
and retain four more for late requests. Video targets 4 Mb/s at 1080p or
2.5 Mb/s at 720p. `PENGUIN_PASS_CAST_TRACE=1 ./x play` logs segment
requests and prints playback time and rate. The Cast worker polls once
per second, even without tracing. Check for a
clock advancing at speed 1, not just the `PLAYING` label.

**Catch-up.** Once playback moves at positive speed, compare the receiver's
position with the end of the newest complete segment. If more than five
seconds behind, request one seek to three seconds behind that end. The
older segments stay available for recovery. The receiver chooses whether
to accept the seek; it is not a guarantee of a particular latency.

## Crate ownership and UI

Boundaries match [AGENTS.md](../AGENTS.md).

| Crate | Owns |
| --- | --- |
| [`pp-cast`](../crates/pp-cast) | mDNS discovery, Cast Streaming and HLS fallback, encoding and Cast I/O on background threads |
| [`pp-session`](../crates/pp-session) | Discovered Cast devices, active session state, start/stop commands, cast quality in `settings.toml` |
| [`pp-view`](../crates/pp-view) | Settings rows: **Cast to TV**, device list, **720p / 1080p**, **Stop casting** and connection feedback |
| [`pp-godot`](../crates/pp-godot) | Shared `SubViewport`, local mirror, camera and HUD, async readback and Master bus capture |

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

After `CRATE=pp-cast ./x test`, on a host with FFmpeg, `libx264` and AAC run the
`pp_cast-…` unit-test binary printed by the runner on that host with
`--ignored`. This checks the single-frame H.264 pipe and decodes an HLS
segment. Regular tests cover stereo Opus at 44.1 and 48 kHz input, offer
timing and keeping only the newest video frame.

### Real hardware checklist

Re-check after a Cast change. On a home Wi-Fi network, from a Steam Deck
(Flatpak and `./x play`) to a Chromecast or Google TV:

- Picture fills 16:9 with no unintended pillarboxing; HUD readable from
  the bike.
- Listen for music, ambience and a short cue. Check cue timing against
  the TV picture, change the game volume, then stop and reconnect.
- Glass-to-glass latency measured for the chosen receiver option (buffer
  vs mirroring).
- GPU temperature and frame rate during a 20+ minute ride with
  single-render Deck mode.
- Stop casting restores the normal 1280×800 3D view without restarting the
  session.

Companion dashboard behaviour stays covered by existing `pp-cast` tests
and [companion-dashboard.md](companion-dashboard.md); this checklist is
only for Cast video and audio.