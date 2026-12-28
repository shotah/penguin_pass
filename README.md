# Penguin Pass

<img src="docs/img/banner.svg" alt="Penguin Pass. A penguin in a red headband and cycling glasses beside a sunny green mountain pass road, and the words: Native indoor cycling. Smart trainers, mountains, Strava-ready." width="1280">

Penguin Pass is a free, open-source alternative to Zwift and MyWhoosh that
runs natively on Linux and Steam Deck. Pair your smart trainer, pick a
course, and put down the miles — the game tracks every ride, with no
subscription and no account.

**We are looking for contributors.** Level designers, course authors,
model makers, riders on other trainers, and anyone with feedback are
welcome. You do not need to land a pull request to help: a GitHub issue,
a ride report, or a note on a course idea is useful. Start at
[Contribute](#contribute).

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/logos/godot/logo_large_color_dark.png">
    <img src="docs/img/logos/godot/logo_large_color_light.png" alt="Godot Engine" width="139" height="56">
  </picture>
  &nbsp;&nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/logos/rust/rust-logo-white-outline.svg">
    <img src="docs/img/logos/rust/rust-logo.png" alt="Rust" width="56" height="56">
  </picture>
</p>

Written in Rust. Built with Godot Engine. Compiled for Windows, macOS, and Linux.

[Website](https://shotah.github.io/penguin_pass/) ·
[Trailer](https://shotah.github.io/penguin_pass/#trailer) ·
[Download](https://github.com/shotah/penguin_pass/releases/latest) ·
[Go deeper](#go-deeper) ·
[Contribute](CONTRIBUTING.md) ·
[Follow me on Strava](https://www.strava.com/athletes/110584666)

[![Latest release](https://img.shields.io/github/v/release/shotah/penguin_pass)](https://github.com/shotah/penguin_pass/releases/latest)
[![CI](https://github.com/shotah/penguin_pass/actions/workflows/ci.yml/badge.svg)](https://github.com/shotah/penguin_pass/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

<img src="docs/img/shots/showcase/ride-together.png" alt="Chase view riding together through Millbrook Market Square with Drew, Casey, Blake, and Alex ahead, the Riders card, the corner minimap, Town Hall, church spire, and Mount Penguin behind." width="800">

## Gameplay trailer

<a href="https://shotah.github.io/penguin_pass/#trailer"><img src="docs/img/trailer-poster.jpg" alt="Penguin Pass gameplay trailer — click to watch on the website." width="800"></a>

▶ [Watch the 44-second gameplay trailer on the website](https://shotah.github.io/penguin_pass/#trailer) (or open [docs/img/trailer.mp4](docs/img/trailer.mp4) directly). Regenerated with `./x trailer`.

## What's new

### Godot 4.8, Forward+, shadows & Display settings

The ride now runs on Godot 4.8. Computer builds use Forward+ with TAA
off; **Settings → Display** can turn TAA on, set MSAA, and set **3D
scale**. Nearby scatter and landmarks cast shadows. Aero and Burst leave
a road wake. Rivers and crowds play as 3D sound. Details are in
[docs/play.md](docs/play.md), [docs/ui.md](docs/ui.md), and
[docs/world.md](docs/world.md).

### Ride minimap, riders list & coach announcer

The ride HUD has a corner plan-view minimap, on by default. It shows where
you are on the loop, paints the road ahead by grade, and marks other riders
as dots. The map faces your direction; click **D** or **N** in the corner to
toggle north-up for the session. Turn the map off with **Settings →
Minimap**. Below the map, a **Riders** chip lists nearby pace bots on solo
rides and neighbours in ride-together, with signed gaps; your row shows
local watts, and computer riders also show watts. A coach announcer speaks
sparse ride cues — not voice chat. Pick **Settings → Announcer**: Off, Male,
Male reduced, Female, or Female reduced (default Male). Workout steps can
get spoken prompts; workout text still appears on the console. Details are
in [docs/minimap.md](docs/minimap.md) and [docs/voice.md](docs/voice.md).

### Live day & night, Sun, Moon, volumetric clouds & weather

Rides default to a live day-and-night cycle (`auto`): a sky-anchored Sun arcs
across 24 hours every 30 minutes of ride time, rising and setting behind alpine
peaks and desert mesas. A cratered Moon orbits on its own schedule with real
Sun-lit phases, earthshine, and a soft halo; clear nights wheel a rotating
starfield around the celestial pole. Each ride seeds traveling random 3D
volumetric cumulus clouds; cloud decks run Sunny, Light, Medium, or Heavy, with
fog, snowfall, rain, and post-rain double rainbows. Details are in
[docs/world.md](docs/world.md).

<table>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-dawn.png" alt="Dawn by the Millbrook Crossing watermill and river, with Mount Penguin ahead." width="400">
<br>
Dawn by the Millbrook watermill and river, with Mount Penguin ahead.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-sunset.png" alt="Sunset in Millbrook Market Square with glowing street lamps, Town Hall, church spire, Mount Penguin, and the rising Moon." width="400">
<br>
Sunset in Millbrook Market Square with glowing lamps, Mount Penguin, and the rising Moon.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/desert-sunset.png" alt="Sunset on Redrock Caldera with the cratered Moon perched above the Natural Sandstone Arch and caldera dome." width="400">
<br>
Sunset on Redrock Caldera with the Moon perched above the Natural Sandstone Arch.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/moon-night.png" alt="Moonlit night ride on Millbrook Crossing with the cratered Moon, silver halo, starry sky, alpine peaks, and bike headlight." width="400">
<br>
Moonlit night ride on Millbrook Crossing with the cratered Moon, silver halo, stars, and headlight.
</td>
</tr>
</table>

### Redesigned menus & Rider & bike

The title menu is a set of dedicated screens. The Course picker is two
panes: the route list on one side, a live map and elevation profile on
the other. Settings is grouped into x count sections. Metrics, Trends, and
Progress are full-width panels. **Rider & bike** is its own screen, with
a live 3D preview of your rider, kit, and bike, ready for upcoming bike
frames and unlockable characters. Layout rules are in
[docs/menu_style_guide.md](docs/menu_style_guide.md); the character and
frame plan is in [docs/rider-direction.md](docs/rider-direction.md).

<img src="docs/img/shots/showcase/rider-bike.png" alt="Rider and bike screen over a live 3D rider, with kit and bike choices in the left panel." width="400">

### Ride together

Host a ride on your home network, join by address, or pick a session that
appears on the LAN. Group ride and race modes welcome up to sixteen riders,
and their wheels give you a draft — with no servers and no account. The
**Riders** chip under the minimap lists neighbours with signed gaps. Details
are in [docs/multiplayer.md](docs/multiplayer.md). So far this has
been checked between two copies of the game on one machine; riding
together across two different machines on a real network has not been
verified yet.

### Gravel rides

Leave the tarmac. Gravel courses follow dirt trails through pine
forest or open desert, a little steeper than the road version and with
sharper descents. Course notes and themes are in
[docs/course.md](docs/course.md).

<img src="docs/img/shots/showcase/gravel-ride.png" alt="Rider on a gravel trail through alpine meadows, climbing toward Climb 2 with the corner minimap." width="400">

### Personal physiology, HR zones & trends

The game tracks your lifetime 5 s to 60 min peak power curve, fits
Critical Power and W′, personalizes high-intensity workout intervals to
your curve, colours your live heart rate by personal LTHR, Karvonen
HRR, or auto-observed max HR zones, and charts your last rides on a
Trends screen with average power, TSS load, and aerobic efficiency (EF).
Details are in [docs/coaching.md](docs/coaching.md).

<img src="docs/img/shots/showcase/coaching-trends.png" alt="Trends screen showing a bar and efficiency sparkline chart of recent rides with FTP reference line and trend summary." width="400">

## What you get

- **Built-in loops** — Penguin Pass (16.5 km alpine flagship), Millbrook Crossing (6.0 km alpine village Figure-8), Redrock Caldera (9.5 km desert Figure-8), Lonely Road (18 km solitary farmland), Welcome to the Jungle (12 km tropical karst), Tuning Loop (2 km true-flat farmland), plus rolling and mountain
  routes, desert and flat roads, gravel trails, and Endless Road where
  the world streams in and never laps.
- **Structured training** — Built-in workouts with ERG mode, Zwift
  `.zwo` import, 4-week training plans, an **FTP test** that pairs the
  Ramp test with Tuning Loop, personalized sprint and VO₂
  intervals from your peak curve, and TSS, IF, and kJ on the summary.
- **Live numbers** — The ride console shows power with its training zone,
  cadence, heart rate, speed, grade, a profile of the next kilometre, and
  time, distance, elevation, and lap; a corner plan-view map shows where you
  are on the course, paints the road ahead by grade, and marks other riders
  as dots (**Settings → Minimap** to hide it); a **Riders** listing under
  the map shows nearby pace bots or ride-together neighbours with signed
  gaps and watts on your row (computer rows show watts too); a coach
  announcer speaks sparse cues (**Settings → Announcer**, default Male —
  see [docs/voice.md](docs/voice.md)); the end-of-ride summary lists time,
  distance, climbing, average power, best power, average speed, and laps.
- **Metrics & Trends** — From the title **Stats** group, view lifetime totals, your
  Physiology block (peak curve, Critical Power, W′, personal HR zone
  boundaries), saved segment bests forward and reverse, and a Trends page
  charting recent power, TSS load, and aerobic efficiency across your
  latest rides.
- **Rider & bike** — Preview your rider, kit, and bike on a live 3D model
  from the title **Rider** group.
- **Your ride, your data** — Every outing saves as a FIT file with a
  course map and elevation; Strava upload uses your own API keys, sends
  virtual rides, and links to [the game](https://shotah.github.io/penguin_pass/).
- **Companion dashboard** — A web page on your LAN with live power, course
  position, and more for a phone or tablet. Scan the QR in the top-right of
  Settings to open it.
- **Play on a TV** — Choose **Cast to TV** on the title screen or **Settings → Cast to TV** to stream the ride,
  HUD and stereo game audio to a Chromecast or Google TV on your LAN.
  [Google Cast](docs/google-cast.md) uses real-time mirroring and requires FFmpeg.
  Start with **Cast delay** off. For TVs that need buffered HLS, adjust it
  to match trainer resistance to hills on the TV.
  [Steam Link and Remote Play](docs/play.md) are also available.
- **Ride together** — Host or join on your LAN, group or race, draft from
  other riders, and see neighbours on the **Riders** listing, no account
  required.
- **Pace riders and draft** — Computer riders on the road whose slipstream
  you can use, like a small peloton.
- **Segments and ghosts** — Timed climbs, sprints, and laps with a personal-
  best ghost on the next attempt.
- **Gravel trails** — Forest and desert dirt courses, a little steeper than
  the road with sharper descents.
- **Sky and weather** — Live day-and-night cycle (default `auto`) with a
  sky-anchored Sun, an independently orbiting cratered Moon with real phases,
  and a rotating starry night sky, plus dawn, day, sunset, and night presets,
  a headlight, traveling volumetric cumulus clouds, Sunny / Light / Medium /
  Heavy cloud decks, rain with post-rain double rainbows, snowfall (or desert
  dust), and fog.
- **Cameras and lanes** — Chase, handlebar, drone, and helicopter views, and
  eight paved positions from the left asphalt edge to the right edge.
- **Fish and powerups** — Collect fish for combos, earn Feather, Aero, and
  Burst, and unlock badges and kits.
- **Music** — Bundled CC0 tracks or a folder of your own files, with
  volume in settings.
- **OpenBikeControl remotes** — Turn on **Settings → OpenBikeControl** to
  take remotes over Bluetooth and the local network. BikeControl can bridge
  Di2, AXS, and other remotes onto that path. Guest Wi-Fi can block mDNS.

## Screenshots

<table>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/millbrook-ride.png" alt="Millbrook Crossing Market Square with brick plaza, Town Hall clock tower, market stalls, church spire, Mount Penguin ahead, the corner minimap, and the Riders card." width="400"><br>
Millbrook Crossing rolling through Market Square past Town Hall and Mount Penguin, with the corner minimap and Riders card.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/desert-ride.png" alt="Redrock Caldera approaching the Natural Sandstone Arch with redrock mesas, saguaros, the caldera dome behind, the corner minimap, and the Riders card." width="400"><br>
Redrock Caldera approaching the Natural Sandstone Arch with stratified mesas, the caldera dome, the corner minimap, and the Riders card.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/penguin-pass-ride.png" alt="Penguin Pass 16.5 km flagship climbing Col du Pingouin at 10.9% through snowfields toward the stone Avalanche Gallery, with the corner minimap and Riders card." width="400"><br>
Penguin Pass (16.5 km) climbing Col du Pingouin through alpine snowfields toward the Avalanche Gallery, with the corner minimap and Riders card.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/lonely-road-ride.png" alt="Lonely Road riding between golden wheatfields past a weathered abandoned barn, with the corner minimap." width="400"><br>
Lonely Road across open golden wheatfields past a weathered abandoned barn, with the corner minimap.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/steam/desert-volcano-1080.png" alt="Arroyo Oasis Town on Redrock Caldera with adobe cantinas, oasis palms, bunting, the caldera volcano, the corner minimap, and the Riders card." width="400"><br>
Arroyo Oasis Town on Redrock Caldera — adobe cantinas, oasis palms, caldera volcano, the corner minimap, and the Riders card.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/steam/workout-1080.png" alt="Structured ERG Sweet Spot workout holding 182 W on target while climbing the cobbled Millbrook Koppenberg at 6.7%, with the corner minimap and Riders card." width="400"><br>
Structured ERG Sweet Spot workout (182 W on target) climbing the cobbled Millbrook Koppenberg, with the corner minimap.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-clouds.png" alt="Volumetric clouds drifting over the Millbrook watermill, river, and Mount Penguin." width="400"><br>
Volumetric clouds drifting over the Millbrook watermill and Mount Penguin.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-fog.png" alt="Valley fog wrapping the Millbrook iron-truss river bridge and distant peaks." width="400"><br>
Valley fog wrapping the Millbrook iron-truss river bridge and peaks.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-snow.png" alt="Snow falling across Millbrook Market Square, Town Hall, and Mount Penguin." width="400"><br>
Snowfall blanketing Millbrook Market Square and Mount Penguin.
</td>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-rainbow.png" alt="Post-rain double rainbow arcing over the Millbrook river valley, watermill, and Mount Penguin." width="400"><br>
Post-rain double rainbow arcing across the Millbrook river valley and Mount Penguin.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/world/atmosphere/alpine-rain.png" alt="Rain streaks over wet gleaming cobblestones in Millbrook Old Town." width="400"><br>
Rain over wet cobblestones in Millbrook Old Town.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/companion-dashboard.png" alt="Companion dashboard web page showing live Millbrook Crossing Koppenberg power, grade, heart rate, and course profiles." width="400"><br>
The companion dashboard in a browser with live power, grade, heart rate, and course profiles.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/coaching-hr-zone.png" alt="Climbing Millbrook Koppenberg with Fake Neo 2T connected, showing 142 bpm · Z2 heart rate, climb progress, the corner minimap, and the Riders card." width="400"><br>
Climbing Millbrook Koppenberg with live heart rate coloured by your personal zone, segment progress, the corner minimap, and the Riders card.
</td>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/coaching-metrics.png" alt="Metrics screen listing Critical Power, peak watts, and LTHR heart-rate zone boundaries." width="400"><br>
The Metrics screen with Critical Power, peak watts, and personal heart-rate zone boundaries.
</td>
</tr>
<tr>
<td width="400" valign="top">
<img src="docs/img/shots/showcase/course-picker.png" alt="Two-pane Course picker showing Penguin Pass, Millbrook Crossing, Redrock Caldera, route map, and elevation chart." width="400"><br>
Two-pane Course picker with route list, Figure-8 map preview, and elevation chart.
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
<img src="docs/img/shots/showcase/settings.png" alt="Settings menu showing Minimap On, audio and display rows, and Announcer set to Male." width="400"><br>
Settings with the Minimap toggle and the Announcer voice.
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

Windows and macOS zip files are built by CI. The Windows zip has been run
on a real desktop; the macOS zip is still untried on a real Mac. Reports
are welcome, especially on macOS.
Steam Early Access ($4.99 USD) is coming soon.
Partner review, the App ID, and the Coming Soon page are done; the
remaining wait is Valve's hold and validation. The Steam edition adds automatic
updates, Steam Cloud, and Steam multiplayer lobbies; details are in
[docs/steam-release.md](docs/steam-release.md).

To build from source on Linux with podman, run `./x fetch` once, then
`./x play`. Setup and commands are in [CONTRIBUTING.md](CONTRIBUTING.md);
playing locally is covered in [docs/play.md](docs/play.md).

## What you need

The game is built for a Bluetooth smart trainer. It speaks FTMS, Tacx FE-C,
Wahoo legacy control, and the Zwift trainer service. So far we have ridden a
real Tacx Neo 2T for power and hill resistance and used real Zwift
controllers for lanes and menus. OpenBikeControl remotes work when that
setting is on. The game looks on Bluetooth and the local network.
BikeControl can bridge other remotes. Guest Wi-Fi can block mDNS. Other
brands in the protocol list are
implemented and waiting on a first real ride. A real Garmin HRM600 strap
ride is confirmed, including heart rate on the Strava upload. The model list and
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
Right change a value, and Enter or Space confirms a choice. Zwift Click,
Play, and Ride keep their own setting. OpenBikeControl remotes work when
**Settings → OpenBikeControl** is on. The game looks on Bluetooth and the
local network.

## Where it stands

The game has been ridden for real on a Tacx Neo 2T, with power and hill
resistance working, and steered with real Zwift controllers. Numbered
builds are published on GitHub, and the companion dashboard has been used
from a phone on the LAN as well as in a desktop browser. A real ERG
workout has been ridden on the Neo 2T.

A real ride FIT has been uploaded to Strava from this Tacx Neo 2T setup,
including standing-start capture, CSC confirming rides, ERG, and strap checks
(see [`docs/speed-and-distance.md`](docs/speed-and-distance.md) and
[`docs/trainers.md`](docs/trainers.md)). **0.5 m/s** low-speed floor and Tacx
cadence merge landed from trace evidence. Neo **launch feel** after those fixes
is confirmed on the bike by feel.
Still waiting on ride together
between two machines on a real network, Steam lobbies against a live
client, a first OpenBikeControl hardware ride,
and a macOS build on a physical desktop (Windows has been run on a real
desktop).
The release plan is in
[docs/roadmap.md](docs/roadmap.md).

## Go deeper

| Topic | Doc |
| --- | --- |
| Play, launch flags | [docs/play.md](docs/play.md) |
| Ride HUD, minimap | [docs/ui.md](docs/ui.md), [docs/minimap.md](docs/minimap.md) |
| Coach announcer | [docs/voice.md](docs/voice.md) |
| Coaching, physiology, trends | [docs/coaching.md](docs/coaching.md) |
| Courses, world, routes | [docs/course.md](docs/course.md), [docs/world.md](docs/world.md) |
| Workouts | [docs/workouts.md](docs/workouts.md) |
| Trainers, Bluetooth, controllers | [docs/trainers.md](docs/trainers.md), [docs/bluetooth.md](docs/bluetooth.md), [docs/controllers.md](docs/controllers.md) |
| Multiplayer | [docs/multiplayer.md](docs/multiplayer.md) |
| Second screen, TV | [docs/companion-dashboard.md](docs/companion-dashboard.md), [docs/play.md](docs/play.md) (Steam Link / Remote Play), [docs/google-cast.md](docs/google-cast.md) |
| FIT, Strava, segments, arcade | [docs/recording.md](docs/recording.md), [docs/strava.md](docs/strava.md), [docs/segments.md](docs/segments.md), [docs/arcade.md](docs/arcade.md) |
| Art and asset credits | [docs/assets.md](docs/assets.md) |
| Contribute courses and models | [docs/contribute-courses.md](docs/contribute-courses.md), [docs/contribute-models.md](docs/contribute-models.md) — [Contribute](https://shotah.github.io/penguin_pass/contribute.html), [Courses](https://shotah.github.io/penguin_pass/courses.html), [Models](https://shotah.github.io/penguin_pass/models.html) |
| Build and contribute | [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) |
| Flatpak, release, Steam | [docs/flatpak.md](docs/flatpak.md), [docs/release.md](docs/release.md), [docs/steam-release.md](docs/steam-release.md) |
| Roadmap | [docs/roadmap.md](docs/roadmap.md) |

## Contribute

Penguin Pass is open source, and we want more people in it. Level
designers, course authors, model and scene makers, trainer riders, and
anyone interested in the game are welcome. Feedback counts even when it
is not a patch: tell us what felt wrong, what you want to ride, or what
hardware you have.

You can pair with an AI coding assistant for routes and Blender scripts.
You still run the review commands and look at the pictures before a PR.
Start at [docs/contribute-courses.md](docs/contribute-courses.md) and
[docs/contribute-models.md](docs/contribute-models.md), or the website
hub: [Contribute](https://shotah.github.io/penguin_pass/contribute.html)
([Courses](https://shotah.github.io/penguin_pass/courses.html),
[Models](https://shotah.github.io/penguin_pass/models.html),
[toolkit](https://shotah.github.io/penguin_pass/toolkit.html)).
Open an issue at
[github.com/shotah/penguin_pass/issues](https://github.com/shotah/penguin_pass/issues)
when you have a report, a course idea, or a question.

Help that moves the game forward:

- **Level design and courses** — New loops, route shapes, and scenery.
  Ride a custom `route.json` locally, or propose a built-in course. See
  [docs/contribute-courses.md](docs/contribute-courses.md).
- **Art and landmarks** — CC0 models and props that fit the world; see
  [docs/contribute-models.md](docs/contribute-models.md) and
  [docs/blender-assets.md](docs/blender-assets.md).
- **Sound and music** — Recordings and tracks that fit riding, under the
  licences in [docs/assets.md](docs/assets.md).
- **Trainer reports** — Ride another brand or a heart-rate strap and share
  what works; `./x scan` and `./x play --trace` produce traces we can use.
- **Windows and macOS** — Try the CI zip on a real desktop and tell us how
  pairing, audio, and full screen behave.
- **Ride feedback** — Pairing, hills, HUD, courses, Cast, or anything
  that felt off. A short issue is enough.

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and pull requests. The
repo lives at
[github.com/shotah/penguin_pass](https://github.com/shotah/penguin_pass).

## License

Penguin Pass code is licensed under the MIT License (see `LICENSE`). Bundled art, audio, and fonts keep their respective licenses (CC0 1.0 and SIL OFL 1.1; see `docs/assets.md` and `docs/third-party-licenses.md`). The Godot Engine and Rust logos in `docs/img/logos/` are CC BY 4.0 and remain trademarks of their owners.