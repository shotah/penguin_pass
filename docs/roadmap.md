# Roadmap

Milestone checklist for Penguin Pass. Player-facing status lives in
[README.md](../README.md); hardware traces in [trainer-trace-plan.md](trainer-trace-plan.md).
A checked box means the work is in the game. A line that still needs a
real ride, a second machine, or a live Steam client says so.

## Foundation

- [x] M0: workspace, build container, Godot loads the Rust extension
- [x] M1: FTMS codec, course data, bike physics, all with tests
- [x] M2: simulated trainer
- [x] M2: BLE trainer connection, over FTMS, Tacx FE-C, Wahoo proprietary
  control (WCPS), the Zwift trainer service (`0xFC82`), or CSC cadence as a
  fallback (see `docs/trainers.md`). Confirmed on a real Tacx Neo 2T so far:
  reads power and controls hill resistance
- [x] M2: standing-start trace on the real trainer (`target/traces/20261226-114933`;
  `docs/trainer-trace-plan.md`) — capture done; **0.5 m/s** low-speed floor and
  Tacx cadence merge landed from it
- [x] M2: standing-start **launch feel** confirmed on the Neo after those fixes
  (rider confirmed on the bike by feel; no new trace for confirmation)
- [x] M3: ride session, HUD, and the first mountain loop (Penguin Pass
  is now the 16.5 km flagship)
- [x] M4: companion dashboard (used from a phone on the LAN, as well as in a
  desktop browser)
- [x] M4: settings menu (rider and bike weight, FTP, trainer difficulty,
  trainer pairing, companion dashboard on or off), saved between sessions

## Shipping kit

- [x] M5: Steam export presets, release checklist, Steam store & library
  art kit (`packaging/steam/assets/`, `docs/steam-assets.md`), and
  Windows/macOS cross-platform CI + SteamPipe depots (`docs/cross-platform.md`;
  Windows run on a physical desktop; macOS on a real Mac still untested)
- [x] M5: 1920×1080 gameplay trailer (`./x trailer` writes the 1080p60
  Steam master to `target/trailer/trailer.mp4` and the 720p30 web copy
  to `docs/img/trailer.mp4`)
- [x] M5: Flatpak bundle built by GitHub Actions and published to GitHub
  Releases for numbered versions (`docs/flatpak.md`, `docs/release.md`).
  A Flathub listing is a separate, later step with its own rules
- [x] M5: 1920×1080 Steam screenshots in `docs/img/shots/steam/`

## World, courses, and look

- [x] M6: free CC0 art assets, textured terrain and road, a real rider
- [x] M7: themes as data (JSON under `godot/themes/`) and a course picker
- [x] M7: natural hillsides beside the road, with the road cut into them,
  and real pine/broadleaf forests out to 400 m
- [x] M7: horizon mountains (alpine snow horn, desert sandstone mesa and
  volcano)
- [x] M8: generated routes from a seed (Rolling, Mountain, Desert, Flat,
  and gravel trails; generator accepts 2–100 km)
- [x] M8: endless centerline ride with chunked terrain streaming
- [x] M8: non-blocking course load, so picking a long route does not
  freeze the title screen (`docs/game.md`, `docs/world-chunks.md`)
- [ ] M8: any chosen distance in the course picker, with finite generated
  routes streamed in chunks (the picker still lists fixed presets and
  rerolls the seed; endless mode already streams; closed routes still
  bake at load)
- [x] Built-in showcase courses: Penguin Pass 16.5 km alpine grand tour,
  Millbrook Crossing 6.0 km Figure-8 town, Redrock Caldera 9.5 km desert
  Figure-8, Lonely Road 18 km farmland, plus gravel trails
  (`docs/course.md`)
- [x] Stylized Graphic Travel-Poster world: matte `pp_*` meshes, procedural
  sky, volumetric clouds, live day-and-night with Sun, Moon, and stars,
  and the travel-poster ground shader (`docs/art-direction.md`,
  `docs/world.md`). The shipped flagship is the 16.5 km Penguin Pass
  overhaul
- [x] Course linter, organic generator, named segments, climb cues, and
  `./x course-shots` (`docs/course-design.md`)

## Screens, sound, and riders

- [x] M9: title screen, pause menu, ride summary, and a console HUD with
  power zones
- [x] M9: menus restyled with the shared style: title, pause, settings,
  pairing, course picker, and summary (with dynamic keyboard/gamepad/Zwift
  prompts)
- [x] M9: two-pane Course picker, grouped Settings, Metrics, Trends,
  Progress, and the Rider & bike screen (`docs/menu_style_guide.md`)
- [x] M9: music. Bundled CC0 tracks, or the player's own folder
  of mp3, ogg, or wav, and a volume setting
- [x] M11: rider cast and cosmetic bikes — Nils, Sigrid, Henrik, Maya,
  Tomas, plus unlockable characters and frame variants on Rider & bike
  (`docs/rider-direction.md`)
- [x] M14: ambient nature, bike coasting, breathing, and UI sound effects
  (CC0 sounds wired with volume sliders; first real listen pending —
  see `docs/trainer-trace-plan.md`)
- [x] Coach voice: baked announcer one-shots, Off / Male / Male reduced / Female / Female reduced setting
  (`docs/voice.md`). Confirmed on a real ride.

## Hardware and second screens

- [x] M11: heart-rate straps over Bluetooth (Garmin HRM and others).
  Confirmed on a real Garmin HRM600 ride; live bpm on the HUD and in
  the FIT, and heart rate uploaded to Strava
- [x] M11: Zwift controllers for lanes, power, and menus (confirmed on
  real controllers)
- [x] M11: OpenBikeControl remotes over Bluetooth and mDNS/TCP on the
  local network (setting default off; first hardware ride pending — see
  `docs/openbikecontrol-implementation.md`)
- [x] M11: full road-width lateral lane movement — 9 positions from the
  left asphalt edge out onto the gravel right shoulder (fish and pace
  riders stay on the paved road)
- [x] Google Cast video: Settings → Cast to TV streams the ride, HUD, and
  stereo audio to a Chromecast or Google TV (`docs/google-cast.md`).
  Verified on a Sony BRAVIA; a 20+ minute Steam Deck soak is still on
  that doc's hardware checklist
- [x] M12: save each ride as a FIT activity file for Strava and other
  sites
- [x] M12: push rides to Strava with the rider's own API keys. A real
  ride FIT has been uploaded (`docs/strava.md`)

## Ride features

- [x] M13: fish to collect in the lanes, with a combo count
- [x] M13: timed climb, sprint, and lap segments with a ghost of the
  best first lap
- [x] M13: powerups (Feather, Aero, Burst) earned from fish and segments
- [x] M13: badges, a Progress screen, and unlockable kits
- [x] M13: roadside landmarks, villages, galleries, tunnels, waterfalls,
  and the showcase towns on Millbrook, Redrock, and Penguin Pass
- [x] M13: ridden on a real trainer (Tacx Neo 2T)
- [x] M14: computer pace riders and drafting (`pp-bots`)
- [x] M14: time of day (dawn, day, sunset, night with headlight, auto)
  and weather (clear, cloudy, rain, snow/dust, fog, auto), including the
  live day-and-night cycle
- [x] M14: ride any course in reverse (Forward / Reverse toggle in the
  Course picker, with separate `:rev` personal bests and ghost)
- [x] M14: companion dashboard upgraded with live workout, timed segment,
  drafting, fish/combo, powerup, and reverse status widgets
- [x] M14: built-in structured workouts (with TSS, IF, and kJ),
  Zwift `.zwo` import, and ERG mode (real ERG on the Neo 2T; Tuning Loop
  `--trace` campaign on this setup complete — `docs/trainer-trace-plan.md`)
- [x] Coaching: peak-power curve, Critical Power and W′, personal heart-
  rate zones, 4-week training plans, and the Trends screen
  (`docs/coaching.md`)
- [x] M15: ride together on direct UDP and LAN discovery (headless
  two-copy check on one machine; see `docs/multiplayer.md`)
- [x] Ride minimap: corner plan-view progress map (`docs/minimap.md`)

## Steam launch (still open)

Partner review, the store page, and a live Steam client are the remaining
gate. Details stay in [steam-release.md](steam-release.md) and
[steam-store-copy.md](steam-store-copy.md). Price plan: **$4.99 USD**
Early Access, moving toward **$9.99 USD** at 1.0.

- [ ] Steamworks partner tax, bank, and identity review (submitted;
  typically 15–30 days), then the **$100** Steam Direct fee and the App ID
- [ ] Public Coming Soon page up for at least 14 days, Early Access
  enabled, and the Early Access questionnaire filled in
- [ ] Store page live with capsules, 1920×1080 screenshots, and the
  1080p60 gameplay trailer uploaded (Steam will not release while a
  trailer is still encoding)
- [ ] Refresh store copy so Penguin Pass reads as the 16.5 km flagship
  and the course list includes Millbrook Crossing and Redrock Caldera
- [ ] First upload to the `beta` branch from `STEAM=1` depots (Linux,
  Windows, macOS), then promote `beta` → `default` after a Deck install
- [ ] Steam Cloud for `settings.toml`, `records.toml`, `arcade.toml`,
  and `rides/*.fit` (never `strava.toml`)
- [ ] M10: first ride through Steam: Game Mode, Steam Link, and a real
  trainer over Bluetooth from inside Steam Linux Runtime 4.0 (read-only
  BlueZ and a fake-trainer launch already work)
- [ ] Steam Deck / Steam Machine compatibility review after the normal
  build review
- [ ] M15: Steam lobbies, overlay invites, relay, `+connect_lobby`, and
  host hand-over against two real Steam accounts (the `pp-steam` crate
  is built; it has not run against a live client)
- [ ] Paid Early Access launch

## Still waiting on hardware or a second machine

These features are in the game. They stay listed until someone rides or
opens them on the real setup named here.

- [x] Companion dashboard from a phone or tablet on the LAN
- [x] First real heart-rate strap ride (Garmin HRM600; Strava upload includes heart rate)
- [x] First real ERG workout on the Neo 2T
- [ ] First OpenBikeControl hardware ride
- [ ] First real listen of the ride mix
- [ ] Ride together between two machines on a real LAN
- [ ] macOS build on a physical desktop (Windows has been run on a real desktop)

## Later

- [ ] ANT+ radios (Bluetooth is the path that ships today)
- [ ] Flathub listing
- [ ] Outrun Light-Cycle bike and a hidden Synthwave course
  (`docs/rider-direction.md`)
- [ ] Unlock badges tied to summit, sprint, and course milestones
- [ ] Organic (v2) generator as an opt-in course-picker mode
- [ ] Optional Steam leaderboards and friend ghosts
  (`docs/multiplayer.md`)
