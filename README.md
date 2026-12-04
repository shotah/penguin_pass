# Penguin Pass

<img src="docs/img/banner.svg" alt="Penguin Pass. A penguin in a red headband and cycling glasses beside a sunny green mountain pass road, and the words: Native indoor cycling. Smart trainers, mountains, Strava-ready." width="1280">

Penguin Pass is a free, open-source alternative to Zwift and MyWhoosh that
runs natively on Linux and Steam Deck. Pair your smart trainer, pick a
course, and put down the miles — the game tracks every ride, with no
subscription and no account.

[Website](https://shotah.github.io/penguin_pass/) ·
[Trailer](https://shotah.github.io/penguin_pass/#trailer) ·
[Download](https://github.com/shotah/penguin_pass/releases/latest) ·
[Go deeper](#go-deeper) ·
[Contribute](CONTRIBUTING.md)

[![Latest release](https://img.shields.io/github/v/release/shotah/penguin_pass)](https://github.com/shotah/penguin_pass/releases/latest)
[![CI](https://github.com/shotah/penguin_pass/actions/workflows/ci.yml/badge.svg)](https://github.com/shotah/penguin_pass/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

<img src="docs/img/shots/showcase/ride-together.png" alt="Chase view on Penguin Pass with other riders ahead carrying name tags, a Riders chip, the stone hut, and conifers beside the road." width="800">

## Gameplay trailer

<a href="https://shotah.github.io/penguin_pass/#trailer"><img src="docs/img/trailer-poster.jpg" alt="Penguin Pass gameplay trailer — click to watch on the website." width="800"></a>

▶ [Watch the 38-second gameplay trailer on the website](https://shotah.github.io/penguin_pass/#trailer) (or open [docs/img/trailer.mp4](docs/img/trailer.mp4) directly). Regenerated with `./x trailer`.

## What's new

### Detailed moon, snowfall & post-rain rainbows

The sky now features a high-detail waxing gibbous Moon with recognizable
lunar maria, sculpted craters, Tycho ejecta rays, cool night earthshine,
and a soft silver halo — glowing brightly at night, crisp at dusk, and
faintly visible against clear daytime skies. Snow weather blankets the
terrain and road shoulders under swirling flakes, and clearing rain in
daylight draws a double rainbow across the horizon. Details are in
[docs/world.md](docs/world.md).

<table>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/moon-night.png" alt="Night ride with bike headlight on the road and a detailed cratered moon with earthshine and a soft halo in the sky." width="400">
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/desert-sunset.png" alt="Desert road at sunset with red-rock mesas and the detailed cratered moon in the twilight sky." width="400">
</td>
</tr>
</table>

### Redesigned menus & Rider & bike

The title menu is a set of dedicated screens. The Course picker is two
panes: the route list on one side, a live map and elevation profile on
the other. Settings is grouped into five sections. Metrics, Trends, and
Progress are full-width panels. **Rider & bike** is its own screen, with
a live 3D preview of your rider, kit, and bike, ready for upcoming bike
frames and unlockable characters. Layout rules are in
[docs/menu_style_guide.md](docs/menu_style_guide.md); the character and
frame plan is in [docs/rider-direction.md](docs/rider-direction.md).

<img src="docs/img/shots/showcase/rider-bike.png" alt="Rider and bike screen over a live 3D rider, with kit and bike choices in the left panel." width="400">

### Ride together

Host a ride on your home network, join by address, or pick a session that
appears on the LAN. Group ride and race modes welcome up to sixteen riders,
and their wheels give you a draft — with no servers and no account.
Details are in [docs/multiplayer.md](docs/multiplayer.md). So far this has
been checked between two copies of the game on one machine; riding
together across two different machines on a real network has not been
verified yet.

### Gravel rides

Leave the tarmac. The two gravel courses follow dirt trails through pine
forest or open desert, a little steeper than the road version and with
sharper descents. Course notes and themes are in
[docs/course.md](docs/course.md).

<img src="docs/img/shots/showcase/gravel-ride.png" alt="Rider on a gravel trail through pine forest, heading for an arch over the trail." width="400">

### Personal physiology, HR zones & trends

The game tracks your lifetime 5 s to 60 min peak power curve, fits
Critical Power and W′, personalizes high-intensity workout intervals to
your curve, colours your live heart rate by personal LTHR, Karvonen
HRR, or auto-observed max HR zones, and charts your last rides on a
Trends screen with average power, TSS load, and aerobic efficiency (EF).
Details are in [docs/coaching.md](docs/coaching.md).

<img src="docs/img/shots/showcase/coaching-trends.png" alt="Trends screen showing a bar and efficiency sparkline chart of recent rides with FTP reference line and trend summary." width="400">

## What you get

- **Twelve courses** — Penguin Pass (25 km alpine flagship), Lonely Road, rolling and mountain
  routes, desert and flat roads, two gravel trails, and Endless Road where
  the world streams in and never laps.
- **Structured training** — Fifteen built-in workouts with ERG mode, Zwift
  `.zwo` import, four 4-week training plans, personalized sprint and VO₂
  intervals from your peak curve, and TSS, IF, and kJ on the summary.
- **Live numbers** — The ride console shows power with its training zone,
  cadence, heart rate, speed, grade, a profile of the next kilometre, and
  time, distance, elevation, and lap; the end-of-ride summary lists time,
  distance, climbing, average power, best power, average speed, and laps.
- **Metrics & Trends** — From the title menu, view lifetime totals, your
  Physiology block (peak curve, Critical Power, W′, personal HR zone
  boundaries), saved segment bests forward and reverse, and a Trends page
  charting recent power, TSS load, and aerobic efficiency across your
  latest rides.
- **Rider & bike** — Preview your rider, kit, and bike on a live 3D model
  from the title menu.
- **Your ride, your data** — Every outing saves as a FIT file; Strava
  upload uses your own API keys.
- **Companion dashboard** — A web page on your LAN with live power, course
  position, and more for a phone or tablet.
- **Play on a TV** — Stream the game to a television with Steam Link or Remote
  Play from Game Mode ([docs/play.md](docs/play.md)). The companion dashboard is
  telemetry only; it is not the game video.
- **Ride together** — Host or join on your LAN, group or race, draft from
  other riders, no account required.
- **Pace riders and draft** — Computer riders on the road whose slipstream
  you can use, like a small peloton.
- **Segments and ghosts** — Timed climbs, sprints, and laps with a personal-
  best ghost on the next attempt.
- **Gravel trails** — Forest and desert dirt courses, a little steeper than
  the road with sharper descents.
- **Sky and weather** — Dawn, day, sunset, and night with a headlight and
  a detailed cratered Moon, plus clear, cloudy, rain with post-rain double
  rainbows, accumulating snow (or desert dust), and fog.
- **Cameras and lanes** — Chase, handlebar, drone, and helicopter views, and
  nine positions from the left edge out onto the gravel shoulder.
- **Fish and powerups** — Collect fish for combos, earn Feather, Aero, and
  Burst, and unlock badges and three kits.
- **Music** — Seven bundled CC0 tracks or a folder of your own files, with
  volume in settings.

## Screenshots

<table>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/alpine-ride.png" alt="Alpine road with yellow fish pickups, the stone hut, and conifers." width="400"><br>
An alpine road with fish to collect, the stone hut, and conifers.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/desert-ride.png" alt="Desert road curving past red rock mesas and cacti toward a volcano cone under a faint daytime moon." width="400"><br>
A desert road curving past mesas and cacti toward the volcano under a daytime moon.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/steam/workout-1080.png" alt="Workout panel reading Warm up 1 of 3 with a coloured interval bar." width="400"><br>
A structured workout with the interval bar and countdown on screen.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/moon-night.png" alt="Night ride with the bike headlight on the road and the detailed cratered moon glowing above." width="400"><br>
A night ride with the headlight on the road under the detailed cratered moon.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-snow.png" alt="Alpine road blanketed in fresh snow under falling snowflakes." width="400"><br>
Snowfall blanketing the alpine valley and road verges in white.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-rainbow.png" alt="Double rainbow arching over an alpine climb as rain clears." width="400"><br>
A post-rain double rainbow arching over the alpine climb.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/arcade/power-active.png" alt="Active Aero powerup and a segment finish card on the HUD." width="400"><br>
An Aero powerup in full flow and a segment finish card on the HUD.
</td>
<td width="400" valign="top">
<img src="docs/img/tv/round3-1080.png" alt="Companion dashboard web page with power, speed, grade, and the course profile." width="400"><br>
The companion dashboard in a browser with power, grade, and the course
profile.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/coaching-hr-zone.png" alt="Alpine climb with the ride console showing heart rate in zone colour and bpm · Z2 beside climb progress." width="400"><br>
The ride console on a climb with live heart rate coloured by your personal zone and climb progress on the profile.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/coaching-metrics.png" alt="Metrics screen with Critical Power, W-prime, peak power curve, and LTHR heart-rate zone boundaries." width="400"><br>
The Metrics screen with Critical Power, W′, your peak power curve, and personal heart-rate zone boundaries.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/course-picker.png" alt="Two-pane Course picker with a route map, elevation sparkline, and a list of courses." width="400"><br>
Two-pane Course picker with route map, elevation sparkline, and direction toggle.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/workout-picker.png" alt="Workout picker listing 4-week plans and ERG workouts with colour-coded zone sparklines." width="400"><br>
Workout picker with 4-week training plans and colour-coded zone profiles.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/progress.png" alt="Full-width Progress screen with badges, elapsed time, and a highlighted focus row." width="400"><br>
Progress screen tracking lifetime totals, badges, and unlock milestones.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/settings.png" alt="Centered Settings menu grouped into five sections." width="400"><br>
Grouped Settings menu for smart trainers, rider zones, weather, audio, and Strava.
</td>
</tr>
</table>

## Get it

Download the latest build from
[GitHub Releases](https://github.com/shotah/penguin_pass/releases/latest).
On Linux or SteamOS, save the `.flatpak` file from that page, then install
and run:

```bash
flatpak install --user ./penguin-pass-<version>-x86_64.flatpak
flatpak run io.github.shotah.PenguinPass
```

Windows and macOS zip files are built by CI. We have not run them on real
Windows or macOS hardware; if you try one, we would love a short report.
Steam Early Access ($4.99 USD) is coming soon
(Steamworks partner review is in progress). The Steam edition adds automatic
updates, Steam Cloud, and Steam multiplayer lobbies; details are in
[docs/steam-release.md](docs/steam-release.md).

To build from source on Linux with podman, run `./x fetch` once, then
`./x play`. Setup and commands are in [CONTRIBUTING.md](CONTRIBUTING.md);
playing locally is covered in [docs/play.md](docs/play.md).

## What you need

The game is built for a Bluetooth smart trainer. It speaks FTMS, Tacx FE-C,
Wahoo legacy control, and the Zwift trainer service. So far we have ridden a
real Tacx Neo 2T for power and hill resistance and used real Zwift
controllers for lanes and menus. Other brands in the protocol list are
implemented and waiting on a first real ride; heart-rate straps are built
and tested, with a first strap ride still pending. The model list and
protocol notes are in [docs/trainers.md](docs/trainers.md).

## Controls

| Action | Keyboard | Steam Deck |
| --- | --- | --- |
| Move one lane | Left, A / Right, D | D-pad left / right |
| Use a powerup | Space, E | X |
| Cycle camera (chase, handlebars, drone, helicopter) | C | Y |
| Full screen | F11 | |
| Menu | Esc | Start |

Esc or Start opens the pause menu. Arrows move the highlight, Left and
Right change a value, and Enter or Space confirms a choice.

## Where it stands

The game has been ridden for real on a Tacx Neo 2T, with power and hill
resistance working, and steered with real Zwift controllers. Numbered
builds are published on GitHub, and the companion dashboard has been
checked in a desktop browser.

Still waiting on confirmation: standing-start feel tuned from a traced ride,
a first real Strava upload, ERG on the Neo 2T, the dashboard from a phone
on the LAN, ride together between two machines on a real network, Steam
lobbies against a live client, heart-rate on a real strap, and Windows or
macOS on physical desktops. The milestone list is in
[docs/roadmap.md](docs/roadmap.md).

## Go deeper

| Topic | Doc |
| --- | --- |
| Play, launch flags | [docs/play.md](docs/play.md) |
| Courses, world, routes | [docs/course.md](docs/course.md), [docs/world.md](docs/world.md) |
| Workouts | [docs/workouts.md](docs/workouts.md) |
| Trainers, Bluetooth, controllers | [docs/trainers.md](docs/trainers.md), [docs/bluetooth.md](docs/bluetooth.md), [docs/controllers.md](docs/controllers.md) |
| Multiplayer | [docs/multiplayer.md](docs/multiplayer.md) |
| Second screen, TV | [docs/companion-dashboard.md](docs/companion-dashboard.md), [docs/play.md](docs/play.md) (Steam Link / Remote Play), [docs/google-cast.md](docs/google-cast.md) (planned Cast) |
| FIT, Strava, segments, arcade | [docs/recording.md](docs/recording.md), [docs/strava.md](docs/strava.md), [docs/segments.md](docs/segments.md), [docs/arcade.md](docs/arcade.md) |
| Art and asset credits | [docs/assets.md](docs/assets.md) |
| Build and contribute | [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) |
| Flatpak, release, Steam | [docs/flatpak.md](docs/flatpak.md), [docs/release.md](docs/release.md), [docs/steam-release.md](docs/steam-release.md) |
| Roadmap | [docs/roadmap.md](docs/roadmap.md) |

## Contribute

Penguin Pass is open source, and several areas still benefit from a human
eye, ear, or ride:

- **Art and landmarks** — CC0 models and props that fit the world, following
  the guide in [docs/blender-assets.md](docs/blender-assets.md). The
  [asset toolkit page](https://shotah.github.io/penguin_pass/toolkit.html)
  shows the library and the tooling so far.
- **Sound and music** — Recordings and tracks that fit riding, under the
  licences in [docs/assets.md](docs/assets.md).
- **Courses and themes** — New route shapes and scenery beyond what ships
  today.
- **Trainer reports** — Ride another brand or a heart-rate strap and share
  what works; `./x scan` and `./x play --trace` produce traces we can use.
- **Windows and macOS** — Try the CI zip on a real desktop and tell us how
  pairing, audio, and full screen behave.

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and pull requests. The
repo lives at
[github.com/shotah/penguin_pass](https://github.com/shotah/penguin_pass).

## License

Penguin Pass code is licensed under the MIT License (see `LICENSE`). Bundled art, audio, and fonts keep their respective licenses (CC0 1.0 and SIL OFL 1.1; see `docs/assets.md` and `docs/third-party-licenses.md`).