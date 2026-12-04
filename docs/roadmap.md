# Roadmap

Milestone checklist for Penguin Pass. Player-facing status lives in
[README.md](../README.md); hardware traces in [trainer-trace-plan.md](trainer-trace-plan.md).

- [x] M0: workspace, build container, Godot loads the Rust extension
- [x] M1: FTMS codec, course data, bike physics, all with tests
- [x] M2: simulated trainer
- [x] M2: BLE trainer connection, over FTMS, Tacx FE-C, Wahoo proprietary
  control (WCPS), the Zwift trainer service (`0xFC82`), or CSC cadence as a
  fallback (see `docs/trainers.md`). Confirmed on a real Tacx Neo 2T so far:
  reads power and controls hill resistance
- [ ] M2: standing-start acceleration tuned from a traced ride on the
  real trainer (see `docs/trainer-trace-plan.md`)
- [x] M3: 5 km mountain loop, HUD, ride session
- [x] M4: companion dashboard (checked in a desktop browser, not yet from a
  phone or tablet on the LAN)
- [x] M4: settings menu (rider and bike weight, FTP, trainer difficulty,
  trainer pairing, companion dashboard on or off), saved between sessions
- [x] M5: Steam export presets, release checklist, Steam store & library
  art kit (`packaging/steam/assets/`, `docs/steam-assets.md`), and
  Windows/macOS cross-platform CI + SteamPipe depots (`docs/cross-platform.md`,
  untested on Windows/macOS hardware yet)
- [ ] M5: Paid Early Access ($4.99) launch (`docs/steam-release.md`,
  `docs/steam-store-copy.md`); Steamworks partner tax/bank review in progress
  (15–30 days)
- [ ] M5: 1920×1080 gameplay trailer
- [x] M5: Flatpak bundle built by GitHub Actions and published to GitHub
  Releases for numbered versions (`docs/flatpak.md`, `docs/release.md`).
  A Flathub listing is a separate, later step with its own rules
- [x] M6: free CC0 art assets, textured terrain and road, a real rider
- [x] M7: themes as data (alpine, desert) and a course picker
- [x] M7: natural hillsides beside the road, with the road cut into them,
  and real pine/broadleaf forests out to 400 m
- [x] M7: horizon mountains (alpine snow horn, desert sandstone mesa and
  volcano)
- [x] M8: generated routes from a seed, in nine fixed presets up to 20 km
- [ ] M8: any chosen distance, with the world streamed in chunks (endless
  mode uses streaming; finite generated routes still build at load)
- [x] M8: endless centerline ride with chunked terrain streaming
- [x] M9: title screen, pause menu, ride summary, and a console HUD with
  power zones
- [x] M9: menus restyled with the shared style: title, pause, settings,
  pairing, course picker, and summary (with dynamic keyboard/gamepad/Zwift
  prompts)
- [x] M9: music. Seven bundled CC0 tracks, or the player's own folder
  of mp3, ogg, or wav, and a volume setting
- [ ] M10: first ride through Steam: Game Mode, Steam Link, and Bluetooth
  from inside the Steam runtime
- [x] M11: a second rider (Sigrid) and a rider choice in settings
- [x] M11: heart-rate straps over Bluetooth (Garmin HRM and others).
  Built and tested; first real strap ride pending (see
  `docs/trainer-trace-plan.md`)
- [x] M11: Zwift controllers for lanes, power, and menus (confirmed on
  real controllers)
- [x] M11: full road-width lateral lane movement — 9 positions from the
  left asphalt edge out onto the gravel right shoulder (fish and pace
  riders stay on the paved road)
- [x] M12: save each ride as a FIT activity file for Strava and other
  sites
- [x] M12: push rides to Strava with the rider's own API keys (built and
  tested against a local mock; first real Strava upload pending — see
  `docs/strava.md` and `docs/trainer-trace-plan.md`)
- [x] M13: fish to collect in the lanes, with a combo count
- [x] M13: timed climb, sprint, and lap segments with a ghost of the
  best first lap
- [x] M13: powerups (Feather, Aero, Burst) earned from fish and segments
- [x] M13: badges, a Progress screen, and three unlockable kits
- [x] M13: roadside landmarks (alpine village, windmill, pastures, camp,
  gate, castle keep; desert temple ruins, cacti, wagon wreck; waterfalls
  and statues still open for better CC0 models)
- [x] M13: ridden on a real trainer (Tacx Neo 2T)
- [x] M14: computer pace riders and drafting (`pp-bots`)
- [x] M14: time of day (dawn, day, sunset, night with headlight, auto)
  and weather (clear, cloudy, rain, snow/dust, fog, auto)
- [x] M14: ride any course in reverse (Forward / Reverse toggle in the
  Course picker, with separate `:rev` personal bests and ghost)
- [x] M14: companion dashboard upgraded with live workout, timed segment,
  drafting, fish/combo, powerup, and reverse status widgets
- [x] M14: 15 built-in structured workouts (with TSS, IF, and kJ),
  Zwift `.zwo` import, and ERG mode (built and tested; first real ERG
  ride on the Neo 2T pending — see `docs/trainer-trace-plan.md`)
- [x] M14: ambient nature, bike coasting, breathing, and UI sound effects
  (26 CC0 sounds wired with volume sliders; first real listen pending —
  see `docs/trainer-trace-plan.md`)
- [x] M15: ride together on direct UDP (headless two-copy check on one
  machine; see `docs/multiplayer.md`)
- [ ] M15: Steam lobbies and relay against real Steam accounts
- [ ] Later: Stylized Graphic Travel-Poster visual overhaul and 25 km flagship
  Penguin Pass ([art-direction.md](art-direction.md),
  [flagship-penguin-pass.md](flagship-penguin-pass.md))
- [ ] Later: [Google Cast video](google-cast.md), ANT+, Windows/macOS hardware testing