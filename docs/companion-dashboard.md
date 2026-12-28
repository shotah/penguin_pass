# Companion dashboard

Penguin Pass serves a live ride page on the home network. A phone or
tablet on the same Wi-Fi opens it in a browser. The page is ride telemetry:
power, speed, cadence, heart rate, grade, and where you are on the lap.
It is not the game picture.

## Open it on a phone or tablet

1. Start a ride, or start the demo below. The companion dashboard listens
   on the home network.
2. Put the phone or tablet on the same Wi-Fi as the computer running the
   game.
3. Open Settings and scan the QR code in the top-right corner. A phone
   camera opens the companion page. The default port is 7878.

The numbers update about four times a second. The page always polls
`GET /api/telemetry`, `GET /api/status`, and `GET /api/course` every
250 ms so a phone keeps moving even when `EventSource` connects but never
delivers telemetry. API polls append a cache-busting query so a phone
browser does not reuse a stale empty response from before the ride
started. When the browser supports it, the page also listens on
`EventSource` and paints snapshots as soon as they arrive; a new stream
gets the latest status and one telemetry snapshot immediately, then
coalesced updates. `Live` means the stream is open and has not errored,
or a telemetry poll loaded within the last 1.5 s (including when polling
alone). Unchanged ride numbers on the start line, pause, or after a
finish do not flip the page to `Reconnecting`. `Reconnecting` is only for
a missing, errored, or closed stream with no fresh poll (or the
`?preview=reconnecting` mock); the page dims the numbers but keeps
polling. When the tab returns to the foreground, the phone comes back
online, or the page is restored from the back-forward cache, the page
polls at once, restarts the poll timer, and rebuilds `EventSource` if
the stream had errored. That
is separate from the trainer losing its link: the game can report the
trainer as reconnecting while the page itself stays live.
A missing sensor is an em dash, not a zero.

When the companion dashboard is running, Settings shows a square QR code of
the first `http://` address in the top-right corner, on a snow card with
rounded corners and 24 px spacing on each side. Scan it with a phone camera
to open the page.

## What the page shows

The layout matches the game UI. Three large buttons sit at the top of
the page on a phone held upright and on a wide or tablet landscape
screen: `<` moves a lane left, `use` uses a powerup, and `>` moves a
lane right. A tap posts `lane_left`, `use_powerup`, or `lane_right` to
`/api/control`. Power is the large number on the left, coloured by zone
once the game has sent an FTP. Speed, grade, cadence, and heart rate
sit beside it. Time, distance, elevation, lap, and energy in kcal are
across the top on a wide screen and along the bottom on a phone. Power
stays the large number. Under the numbers is the
lap profile, ridden in grey and ahead coloured by gradient, plus the
next kilometre.

The page serves its own copy of Barlow Semi Condensed. Nothing is loaded
from the internet. The font licence is at `/fonts/OFL.txt`.

## Ride status

The game can publish a status alongside each telemetry snapshot. Until
the first one arrives, zones stay off and the trainer chip stays hidden.

`CastServer::publish_status` takes a `RideStatus`:

| Field | JSON | Meaning |
| --- | --- | --- |
| `ftp_w` | number or null | FTP in watts. Null means no zone colours. |
| `source` | `unknown`, `simulated`, or `trainer` | Where the watts come from. |
| `trainer_name` | string or null | Name when the source is a trainer. |
| `link` | `unknown`, `connected`, `reconnecting`, or `searching` | The trainer link, not the browser stream. |
| `resistance` | `controlled`, `reading_only`, or null | Whether the trainer is being told a grade. |
| `power_3s_w` | number or null | Three-second average power. The hero number uses this when it is present. |
| `energy_kcal` | number or null | Live ride work in kcal. 1 kJ of mechanical work is about 1 kcal. |

`GET /api/status` returns that object. The event stream sends it as an
`event: status` message. `GET /api/telemetry` is unchanged. `GET /api/zones`
is the power-zone and gradient table the page colours from.

## Ride control

A companion page can queue rider inputs for the game over HTTP. The game
drains them on the frame loop with `CastServer::take_commands`; nothing
blocks waiting on the network. The dashboard page uses this contract
from the three buttons at the top.

`POST /api/control` accepts JSON:

```json
{ "action": "lane_left" }
```

`action` must be one of `lane_left`, `lane_right`, or `use_powerup`. A
missing or unknown `action` returns `400` with `Cache-Control: no-store`.
A valid command returns `204 No Content` with the same cache header. `GET
/api/control` returns `405 Method Not Allowed`.

The same LAN and no-password limits in [Limits](#limits) apply to control
posts: anyone who can open the dashboard URL can queue commands.

## Try it without the game

Build the demo in the container (SteamOS has no compiler on the host),
then run the binary on the host. The container network cannot see other
devices on the LAN. From the repo root:

```bash
podman run --rm \
  -v "$PWD:/src" \
  -v penguin-pass-cargo:/usr/local/cargo/registry \
  -v penguin-pass-git:/usr/local/cargo/git \
  -w /src \
  -e CARGO_HOME=/usr/local/cargo \
  -e CARGO_TERM_COLOR=always \
  penguin-pass-toolbox \
  cargo build -p pp-cast --example demo
target/debug/examples/demo
```

The demo rides a synthetic 5 km hilly loop and prints the addresses.
Ctrl-C stops it.

To open the page on this computer instead of a phone or tablet on the
LAN, bind loopback:

```bash
target/debug/examples/demo 127.0.0.1:7878
```

Then open `http://127.0.0.1:7878/`.

To hold the sample numbers from the design mockup (345 W, +10.0 % grade)
instead of a moving ride:

```bash
target/debug/examples/demo --sample 127.0.0.1:7878
```

Open `http://127.0.0.1:7878/?preview=reconnecting` to see the dimmed
page the browser shows when the stream drops.

## Limits

The browser shows ride numbers and the lap profile. It does not show the
game view. Casting that video is a later milestone. The planned Google Cast design is in
[google-cast.md](google-cast.md). To put the game picture on a TV today, use
Steam Link or Remote Play; see [play.md](play.md).

There is no password. Anyone on the same LAN who has the address can open
the page and can `POST` ride-control commands to `/api/control`. Do not
forward the port onto the internet.