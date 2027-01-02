# Agents

Open this file before searching the tree. It names the crate, the file, and the doc for each part of Penguin Pass.

Penguin Pass is a real indoor workout. The rider pairs a smart trainer, puts down kilometres, and trains. The world and the HUD exist so that ride can last. Keyboard power, `--fake-trainer`, and `--no-bluetooth` are for tests and development. Virtual rides stay unsaved unless a developer flag asked to keep them. See [`.cursor/rules/training-first.mdc`](.cursor/rules/training-first.mdc).

The game is Godot 4.8. The only authored scene is [`godot/main.tscn`](godot/main.tscn): one `Game` node. Rust builds the scene tree, the meshes, and the HUD. The ride logic lives in Godot-free crates, and [`crates/pp-godot`](crates/pp-godot) draws the result.

[`README.md`](README.md) is the player-facing overview. [`CONTRIBUTING.md`](CONTRIBUTING.md) is the setup and the pull-request checklist. [`docs/dev-workflow.md`](docs/dev-workflow.md) is hooks and CI.

## Rules

1. Use the tables below, then the matching doc. Read only what the current pass needs. When the table names a crate and you still need a symbol, search inside that crate. Search the whole repo only for a name this file does not mention.
2. Keep the change in the crate that already owns the behavior. [`pp-view`](crates/pp-view) decides strings, menus, colours, and layout numbers. [`pp-theme`](crates/pp-theme), [`pp-atmosphere`](crates/pp-atmosphere), [`pp-ground`](crates/pp-ground), [`pp-scatter`](crates/pp-scatter), [`pp-place`](crates/pp-place), and [`pp-world-mesh`](crates/pp-world-mesh) own Godot-free theme and world planning. [`pp-world`](crates/pp-world) owns chunk streaming and re-exports ground and placement APIs. [`pp-godot`](crates/pp-godot) draws and holds every Godot handle. [`pp-session`](crates/pp-session) ticks the ride. [`pp-courses`](courses/) owns built-in course generators under `courses/`. [`pp-course`](crates/pp-course) owns centerline, parse, lint, and bike integration. [`pp-ftms`](crates/pp-ftms) is byte codecs. [`pp-trainer`](crates/pp-trainer) and [`pp-controllers`](crates/pp-controllers) own the radio.
3. The frame loop returns immediately. `Session::tick`, `Trainer::latest_sample`, and `Trainer::send` do not wait. Bluetooth, the companion dashboard, Strava, and controller I/O stay on background threads.
4. Tests use `--no-bluetooth` and `--fake-trainer`. A test does not open BlueZ or the public network. Strava tests talk to a local mock. Headless play is `./x play -- --no-bluetooth --fake-trainer --audio-driver Dummy`.
5. Run Cargo through [`./x`](x). Narrow with `CRATE=pp-session ./x test`. `PP_NATIVE=1` is for a host that can link Rust, which is how CI runs. `PROFILE=release ./x build` writes the release library into `godot/bin/`. `STEAM=1 ./x build` enables the `steam` feature on `pp-godot` and copies `libsteam_api.so` when present.
6. A behavior change updates the matching file under [`docs/`](docs/) in the same change. Update [`README.md`](README.md) when the player-facing summary changes.
7. Trust the code when a doc still says the session does not call it yet. FIT recording is already wired on `Session` ([`session_tick.rs`](crates/pp-session/src/session_tick.rs) `record_sample` / `save_ride`, [`session_play.rs`](crates/pp-session/src/session_play.rs) `end_ride`, [`session_files.rs`](crates/pp-session/src/session_files.rs) on restart; [`session.rs`](crates/pp-session/src/session.rs) still flushes on `Drop`). Strava is already in [`group.rs`](crates/pp-session/src/group.rs). [`docs/multiplayer.md`](docs/multiplayer.md) is ride-together design and status. The protocol and room are in [`pp-net`](crates/pp-net); the session owns lobby and room; Godot paints the hub and HUD. Steam matchmaking is in [`pp-steam`](crates/pp-steam) behind `STEAM=1 ./x build` and has not been run against a live Steam client.
8. A generated route is a byte-for-byte promise. The same `RouteSpec` keeps producing the same JSON. Read [`docs/route-generator.md`](docs/route-generator.md) before editing [`pp-routegen`](crates/pp-routegen).
9. New art and audio is CC0, or a licence [`docs/assets.md`](docs/assets.md) already allows. Put `LICENSE.txt` and `SOURCE.md` in the pack directory and add a row to that doc. Gemini-baked coach voice clips ship only after [`docs/assets.md`](docs/assets.md) records that licence class; see [`docs/voice.md`](docs/voice.md). Leave `godot/.godot/` and Godot `.import` files untracked. The game loads assets at runtime from [`godot/assets/manifests/`](godot/assets/manifests/) (sorted family JSON files merged by [`assets.rs`](crates/pp-godot/src/assets.rs)). Contributor entry points: [`docs/contribute-courses.md`](docs/contribute-courses.md) and [`docs/contribute-models.md`](docs/contribute-models.md). A mesh authored in Blender follows [`docs/blender-assets.md`](docs/blender-assets.md). A new or revised course follows [`docs/course-design.md`](docs/course-design.md) and [`docs/course-lessons.md`](docs/course-lessons.md). A missing engine primitive needs an engine slice (C1–C8 or world X/W) before course-pack Rust edits; reviewers follow [docs/course-isolation.md](docs/course-isolation.md) C9. **Visual work** goes to `grok-5-beta-high`: UI look, images, layout, colour, type, HUD and menu appearance, mockups, shot inspection, Blender (`tools/models/*.py`), meshes, textures, shaders, terrain and world aesthetics, buildings, landmarks, course-layout design, rider and bike look (`pp-rider`, `pp_rider_*`, `pp_bike_*`, `pp_riders.py`, rider preview), and human and crowd figure look (`pp_fan_*`, `pp_people_base.py`, `pp_fans_base.py`). Composer (`composer-2.5` / `composer-2.5-fast`) and every other model that is not the assigned one hand visual slices to the assigned slug. Mechanical wiring that reuses existing layout numbers and strings may stay on a coding agent. See [`.cursor/rules/visual-work-models.mdc`](.cursor/rules/visual-work-models.mdc).
10. Units are plain numbers. The field name carries the unit, in [`crates/pp-core`](crates/pp-core/src/lib.rs). The world is right-handed, Y up. A positive arc angle turns the rider right. Older text calls X east and Z north, which mirrors some maps; see [`docs/coordinates.md`](docs/coordinates.md). The bike faces -Z. The rider's left is -X.
11. Make the smallest change that solves the task. The workspace is `crates/*` and [`courses`](courses/) ([`Cargo.toml`](Cargo.toml)), edition 2024. Add a new crate only when none of the ones below already own the job.
12. **Short passes, then discuss.** For work whose look or design is open, build a first pass in a few minutes, look once, and show the user before polishing or running the full checks. See [`.cursor/rules/do-the-work.mdc`](.cursor/rules/do-the-work.mdc). An agent on Grok 5 does visual passes itself. When you do hand work off, give each subagent one focused task and do not bundle unrelated features or fixes (for example water-table physics, tunnel portal holes, and 3D sidewalk placement). A family of related models may share one pass. When two slices touch the same file, run them one after another. Keep `composer-2.5-fast` strictly for small, mechanical, non-visual Rust, JSON, or test slices. All visual work uses `grok-5-beta-high`—never Composer for those slices. Fable, Opus, and other expensive paid slugs do only the slice they are needed for. Composer captures shots and runs lint, tests, and typecheck for those slugs; Grok 5 may run them itself. See [`.cursor/rules/paid-models-limited.mdc`](.cursor/rules/paid-models-limited.mdc).
13. **Module layout.** A long inline test module moves to a sibling `*_tests.rs`. A production file that holds two jobs splits when a change opens it. Do not merge `slope_at` copies, shell/menu/together row types, or the trainer, heart-rate, and controller GATT connection loops (notify, writes, reconnect backoff, and drops). Those are separate Bluetooth sessions. Discovery is one process-wide scanner in [`ble_scan.rs`](crates/pp-trainer/src/ble_scan.rs); links read the advertisement table and must not add per-link `start_scan` or `stop_scan`. `pp-routegen` keeps ChaCha12. Do not delete `pp-net`, `pp-steam`, the session room, or `Together`.

## Where to change it

| Task | Doc | Code |
| --- | --- | --- |
| Frame loop, scene tree, what a ride shows | [game.md](docs/game.md) | [`pp-godot/src/game/`](crates/pp-godot/src/game/), [`godot/main.tscn`](godot/main.tscn) |
| HUD numbers and the bottom console | [ui.md](docs/ui.md) | [`pp-view/src/hud.rs`](crates/pp-view/src/hud.rs), [`pp-view/src/console.rs`](crates/pp-view/src/console.rs), [`pp-godot/src/hud/`](crates/pp-godot/src/hud/) |
| Ride minimap | [minimap.md](docs/minimap.md), [ui.md](docs/ui.md) | [`pp-view/src/minimap.rs`](crates/pp-view/src/minimap.rs), [`pp-godot/src/hud_minimap.rs`](crates/pp-godot/src/hud_minimap.rs). Visual restyle on `grok-5-beta-high`. |
| Title, pause, summary, course list | [ui.md](docs/ui.md) | [`pp-view/src/shell/`](crates/pp-view/src/shell/), [`pp-godot/src/screens/`](crates/pp-godot/src/screens/) |
| Settings menu and pairing screen | [ui.md](docs/ui.md), [session.md](docs/session.md) | [`pp-view/src/menu/`](crates/pp-view/src/menu/), [`pp-godot/src/menu.rs`](crates/pp-godot/src/menu.rs) |
| Menu layout tiers, ordering, focus, scroll | [menu_style_guide.md](docs/menu_style_guide.md) | [`pp-view/src/shell/`](crates/pp-view/src/shell/), [`pp-view/src/menu/`](crates/pp-view/src/menu/), [`pp-godot/src/screens/`](crates/pp-godot/src/screens/), [`pp-godot/src/menu.rs`](crates/pp-godot/src/menu.rs) |
| Button prompts (keyboard, Deck, Zwift) | [ui.md](docs/ui.md), [controllers.md](docs/controllers.md) | [`pp-view/src/prompts.rs`](crates/pp-view/src/prompts.rs) |
| Shared colours, type, panels | [ui.md](docs/ui.md) | [`pp-godot/src/ui_style.rs`](crates/pp-godot/src/ui_style.rs) |
| Launch flags (`--fake-trainer`, `--settings`, `--trace`, `--net-*`, `+connect_lobby`) | [play.md](docs/play.md), [multiplayer.md](docs/multiplayer.md) | [`pp-view/src/launch.rs`](crates/pp-view/src/launch.rs), [`pp-godot/src/launch.rs`](crates/pp-godot/src/launch.rs) |
| Keyboard power and hold-to-repeat | [play.md](docs/play.md) | [`pp-view/src/power.rs`](crates/pp-view/src/power.rs), [`pp-view/src/hold.rs`](crates/pp-view/src/hold.rs), [`pp-godot/src/sim.rs`](crates/pp-godot/src/sim.rs) |
| Key and Steam Deck bindings | [play.md](docs/play.md) | [`pp-godot/src/input_map.rs`](crates/pp-godot/src/input_map.rs) |
| Ride tick, trainer connect, grade send | [session.md](docs/session.md) | [`pp-session/src/session.rs`](crates/pp-session/src/session.rs), [`pp-session/src/link.rs`](crates/pp-session/src/link.rs) |
| Settings file | [session.md](docs/session.md) | [`pp-session/src/settings.rs`](crates/pp-session/src/settings.rs) |
| Power zones | [session.md](docs/session.md) | [`pp-session/src/zones.rs`](crates/pp-session/src/zones.rs) |
| Course list, reverse, generated presets | [course.md](docs/course.md), [route-generator.md](docs/route-generator.md) | [`pp-session/src/course_sel.rs`](crates/pp-session/src/course_sel.rs) |
| Axes, left and right, yaw | [coordinates.md](docs/coordinates.md) | [`pp-course/src/course.rs`](crates/pp-course/src/course.rs) |
| Road geometry and bike physics | [course.md](docs/course.md) | [`pp-course/src/course.rs`](crates/pp-course/src/course.rs), [`physics.rs`](crates/pp-course/src/physics.rs), [`ride.rs`](crates/pp-course/src/ride.rs) |
| Ride speed and distance | [speed-and-distance.md](docs/speed-and-distance.md) | [`pp-course/src/centerline.rs`](crates/pp-course/src/centerline.rs), [`physics.rs`](crates/pp-course/src/physics.rs), [`ride.rs`](crates/pp-course/src/ride.rs), [`pp-session/src/session_tick.rs`](crates/pp-session/src/session_tick.rs), [`pp-core/src/lib.rs`](crates/pp-core/src/lib.rs) |
| Built-in course generators | [course.md](docs/course.md), [course-design.md](docs/course-design.md), [course-lessons.md](docs/course-lessons.md), [course-isolation.md](docs/course-isolation.md) | [`courses/<id>/generate.rs`](courses/penguin_pass/generate.rs), [`courses/<id>/*.rs`](courses/penguin_pass/zones.rs) |
| Authored route JSON | [course.md](docs/course.md), [course-design.md](docs/course-design.md), [course-lessons.md](docs/course-lessons.md), [course-isolation.md](docs/course-isolation.md) | [`courses/<id>/`](courses/penguin_pass/) then regenerate [`godot/routes/<id>/route.json`](godot/routes/penguin_pass/route.json); furniture and zone edits start in the generator, not only in the checked-in JSON |
| Course design rules, sightlines, linter | [course-design.md](docs/course-design.md), [course-lessons.md](docs/course-lessons.md) | [`pp-course/src/lint.rs`](crates/pp-course/src/lint.rs), [`pp-course/src/bin/pp-course-check.rs`](crates/pp-course/src/bin/pp-course-check.rs), [`pp-world-mesh/src/occupancy.rs`](crates/pp-world-mesh/src/occupancy.rs), [`pp-world-mesh/src/bin/pp-world-check.rs`](crates/pp-world-mesh/src/bin/pp-world-check.rs) |
| Course road height and ride grade | [course-height.md](docs/course-height.md), [course.md](docs/course.md) | Route stores `[x, y, z]` `centerline`; ride grade is derived from those points. Bake with `./x route-centerline` (`pp-route-centerline`). |
| Seeded route generator | [route-generator.md](docs/route-generator.md), [course-design.md](docs/course-design.md) | [`pp-routegen/src/`](crates/pp-routegen/src) |
| Overview of how a world is built and what an author controls | [world-pipeline.md](docs/world-pipeline.md) | [`pp-world-mesh/src/bake.rs`](crates/pp-world-mesh/src/bake.rs) |
| Which world chunks exist | [world-chunks.md](docs/world-chunks.md) | [`pp-world/src/`](crates/pp-world/src) |
| Load time, streaming, view distance, sightlines, per-frame cost | [performance-decisions.md](docs/performance-decisions.md) | [`pp-world/src/planner.rs`](crates/pp-world/src/planner.rs), [`pp-world-mesh/src/bake.rs`](crates/pp-world-mesh/src/bake.rs), [`pp-godot/src/world/stream.rs`](crates/pp-godot/src/world/stream.rs) |
| Terrain draw, sky, scenery | [world.md](docs/world.md), [world-chunks.md](docs/world-chunks.md) | [`pp-godot/src/world/`](crates/pp-godot/src/world) |
| Ground relief, roadbed, field | [world.md](docs/world.md) | [`pp-ground/src/`](crates/pp-ground/src) |
| Authored landforms (fjords, valleys) | [trough.md](docs/trough.md) | [`pp-course/src/trough.rs`](crates/pp-course/src/trough.rs), [`pp-ground/src/trough.rs`](crates/pp-ground/src/trough.rs), [`pp-world-mesh/src/trough/`](crates/pp-world-mesh/src/trough/), [`pp-godot/src/world/trough.rs`](crates/pp-godot/src/world/trough.rs) |
| Bridges | [bridges.md](docs/bridges.md) | [`pp-course/src/bridge_span.rs`](crates/pp-course/src/bridge_span.rs), [`pp-world-mesh/src/bridges.rs`](crates/pp-world-mesh/src/bridges.rs) |
| Scatter placement | [world.md](docs/world.md) | [`pp-scatter/src/`](crates/pp-scatter/src) |
| Landmark placement, herds, crowds, climb cues | [world.md](docs/world.md), [assets.md](docs/assets.md) | [`pp-place/src/`](crates/pp-place/src), [`godot/kits/`](godot/kits). Crowd/fan figure look on `grok-5-beta-high`. |
| Pasture animals: models, rig, herd behaviour | [animals.md](docs/animals.md) | [`tools/models/pp_animals_base.py`](tools/models/pp_animals_base.py), `tools/models/pp_animal_<kind>.py`, [`pp-place/src/animals.rs`](crates/pp-place/src/animals.rs), [`animal_rig.rs`](crates/pp-place/src/animal_rig.rs), [`pp-godot/src/world/animals.rs`](crates/pp-godot/src/world/animals.rs) |
| Landmark kit spawn and upload | [world.md](docs/world.md), [assets.md](docs/assets.md) | [`pp-godot/src/world/landmarks/`](crates/pp-godot/src/world/landmarks) |
| Godot-free mesh bake, road runs, horizons | [world.md](docs/world.md) | [`pp-world-mesh/src/`](crates/pp-world-mesh/src) |
| Visual style, palettes, silhouette rules | [art-direction.md](docs/art-direction.md) | [`godot/themes/`](godot/themes), [`tools/models/`](tools/models) |
| Theme JSON | [world.md](docs/world.md) | [`godot/themes/`](godot/themes), [`pp-theme/src/`](crates/pp-theme/src), [`pp-godot/src/theme.rs`](crates/pp-godot/src/theme.rs) |
| Road mesh | [world.md](docs/world.md) | [`pp-godot/src/road.rs`](crates/pp-godot/src/road.rs) |
| Camera | [game.md](docs/game.md) | [`pp-view/src/camera.rs`](crates/pp-view/src/camera.rs), [`pp-godot/src/camera.rs`](crates/pp-godot/src/camera.rs) |
| README / gh-pages ride screenshots | [hero-shots.md](docs/hero-shots.md) | `godot/tests/shot.gd`, checked-in PNGs under `docs/img/shots/` |
| Rider mesh, pose, kits | [rider.md](docs/rider.md) | [`pp-rider/src/`](crates/pp-rider/src), [`pp-godot/src/rider.rs`](crates/pp-godot/src/rider.rs). Rider look on `grok-5-beta-high`. |
| Rider preview (no game library) | [rider.md](docs/rider.md) | [`tools/rider-preview/`](tools/rider-preview). Rider preview look on `grok-5-beta-high`. |
| Lateral paved lanes | [game.md](docs/game.md) | [`pp-view/src/lane.rs`](crates/pp-view/src/lane.rs) |
| Smart trainer protocols | [trainers.md](docs/trainers.md), [bluetooth.md](docs/bluetooth.md) | [`pp-ftms/src/`](crates/pp-ftms/src), [`pp-trainer/src/ble.rs`](crates/pp-trainer/src/ble.rs), [`pp-trainer/src/ble_scan.rs`](crates/pp-trainer/src/ble_scan.rs) |
| Simulated trainer | [bluetooth.md](docs/bluetooth.md) | [`pp-trainer/src/sim.rs`](crates/pp-trainer/src/sim.rs), [`pp-godot/src/fake_trainer.rs`](crates/pp-godot/src/fake_trainer.rs) |
| Trainer scan binary | [trainers.md](docs/trainers.md) | [`pp-trainer/src/bin/pp-scan.rs`](crates/pp-trainer/src/bin/pp-scan.rs) (`./x scan`) |
| Heart-rate strap | [bluetooth.md](docs/bluetooth.md) | [`pp-trainer/src/heart.rs`](crates/pp-trainer/src/heart.rs), [`heart_ble.rs`](crates/pp-trainer/src/heart_ble.rs), [`pp-session/src/heart.rs`](crates/pp-session/src/heart.rs) |
| Hardware traces | [session.md](docs/session.md) (`ride.csv`), [bluetooth.md](docs/bluetooth.md) (`ble.csv`) | [`pp-trainer/src/trace.rs`](crates/pp-trainer/src/trace.rs), [`pp-session/src/trace.rs`](crates/pp-session/src/trace.rs) |
| Zwift Click, Play, Ride | [controllers.md](docs/controllers.md) | [`pp-controllers/src/`](crates/pp-controllers/src), [`pp-view/src/controllers.rs`](crates/pp-view/src/controllers.rs) |
| OpenBikeControl remotes | [controllers.md](docs/controllers.md), [openbikecontrol-implementation.md](docs/openbikecontrol-implementation.md) | [`pp-controllers`](crates/pp-controllers), [`pp-view/src/controllers.rs`](crates/pp-view/src/controllers.rs), [`pp-godot/src/game/`](crates/pp-godot/src/game/) |
| Controller scan binary | [controllers.md](docs/controllers.md) | [`pp-controllers/src/bin/pp-controller-scan.rs`](crates/pp-controllers/src/bin/pp-controller-scan.rs) (`./x controllers`) |
| Cast, draft, and lanes | [bots.md](docs/bots.md), [bot-cast.md](docs/bot-cast.md) | [`pp-bots/src/`](crates/pp-bots/src), [`pp-session/src/group.rs`](crates/pp-session/src/group.rs), [`pp-godot/src/bots.rs`](crates/pp-godot/src/bots.rs) |
| Fish, powerups, badges | [arcade.md](docs/arcade.md) | [`pp-arcade/src/`](crates/pp-arcade/src), [`pp-session/src/play.rs`](crates/pp-session/src/play.rs), [`pp-view/src/arcade.rs`](crates/pp-view/src/arcade.rs), [`pp-godot/src/fish.rs`](crates/pp-godot/src/fish.rs) |
| Timed segments, records, ghost | [segments.md](docs/segments.md) | [`pp-segments/src/`](crates/pp-segments/src), [`pp-session/src/play.rs`](crates/pp-session/src/play.rs) |
| Segment arches | [segments.md](docs/segments.md) | [`pp-godot/src/banners.rs`](crates/pp-godot/src/banners.rs) |
| PR celebration clock and emblem alternation | [segments.md](docs/segments.md) | [`pp-view/src/celebrate.rs`](crates/pp-view/src/celebrate.rs), [`pp-godot/src/celebrate.rs`](crates/pp-godot/src/celebrate.rs) |
| Structured workouts, ERG, `.zwo` | [workouts.md](docs/workouts.md) | [`pp-workout/src/`](crates/pp-workout/src), [`pp-session/src/group.rs`](crates/pp-session/src/group.rs) |
| FIT ride file | [recording.md](docs/recording.md) | [`pp-record/src/`](crates/pp-record/src), [`pp-session/src/session_tick.rs`](crates/pp-session/src/session_tick.rs), [`session_play.rs`](crates/pp-session/src/session_play.rs), [`session_files.rs`](crates/pp-session/src/session_files.rs), [`session.rs`](crates/pp-session/src/session.rs) |
| Strava connect and upload | [strava.md](docs/strava.md) | [`pp-strava/src/`](crates/pp-strava/src), [`pp-session/src/group.rs`](crates/pp-session/src/group.rs) |
| Companion dashboard page | [companion-dashboard.md](docs/companion-dashboard.md), [dashboard.md](docs/dashboard.md) | [`pp-cast/src/server.rs`](crates/pp-cast/src/server.rs), [`status.rs`](crates/pp-cast/src/status.rs), [`dashboard.html`](crates/pp-cast/src/dashboard.html) |
| Music | [music.md](docs/music.md) | [`godot/assets/music/`](godot/assets/music), [`pp-view/src/music/`](crates/pp-view/src/music/), [`pp-godot/src/music.rs`](crates/pp-godot/src/music.rs) |
| Ambience and effects | [sound.md](docs/sound.md) | [`godot/assets/sfx/`](godot/assets/sfx), [`pp-view/src/sound/`](crates/pp-view/src/sound/), [`pp-godot/src/sound.rs`](crates/pp-godot/src/sound.rs) |
| Coach voice | [voice.md](docs/voice.md) | [`godot/assets/sfx/voice/voice-cues.json`](godot/assets/sfx/voice/voice-cues.json), [`pp-view`](crates/pp-view) (director, triggers), [`pp-session/src/settings.rs`](crates/pp-session/src/settings.rs), [`pp-godot/src/sound.rs`](crates/pp-godot/src/sound.rs), [`tools/tts_gemini.py`](tools/tts_gemini.py) (bake only) |
| Time of day and weather | [world.md](docs/world.md) | [`pp-atmosphere/src/lib.rs`](crates/pp-atmosphere/src/lib.rs), [`pp-godot/src/world/atmosphere.rs`](crates/pp-godot/src/world/atmosphere.rs) |
| Asset packs | [assets.md](docs/assets.md) | [`godot/assets/`](godot/assets), [`pp-godot/src/assets.rs`](crates/pp-godot/src/assets.rs) |
| Authored Blender meshes | [blender-assets.md](docs/blender-assets.md), [assets.md](docs/assets.md) | [`tools/models/`](tools/models), [`godot/assets/penguin-pass/`](godot/assets/penguin-pass) |
| Flatpak | [flatpak.md](docs/flatpak.md) | [`packaging/flatpak/`](packaging/flatpak) |
| Steam store and SteamPipe | [steam-release.md](docs/steam-release.md), [steam-assets.md](docs/steam-assets.md) | [`packaging/steam/`](packaging/steam), [`tools/steam/`](tools/steam) |
| Numbered release | [release.md](docs/release.md) | [`./x`](x) `release` |
| Windows and macOS | [cross-platform.md](docs/cross-platform.md) | [`.github/workflows/windows.yml`](.github/workflows/windows.yml), [`macos.yml`](.github/workflows/macos.yml) |
| Android and iOS | [mobile.md](docs/mobile.md) | Plan, gaps, and unverified work; no mobile preset or CI yet |
| Public website | [contribute.html](https://shotah.github.io/penguin_pass/contribute.html), [courses.html](https://shotah.github.io/penguin_pass/courses.html), [models.html](https://shotah.github.io/penguin_pass/models.html), [toolkit.html](https://shotah.github.io/penguin_pass/toolkit.html) | [`site/`](site), [`.github/workflows/pages.yml`](.github/workflows/pages.yml) |
| Other people on the same road | [multiplayer.md](docs/multiplayer.md) | [`pp-net/src/room/`](crates/pp-net/src/room/), [`pp-steam/src/lobby.rs`](crates/pp-steam/src/lobby.rs), [`pp-session/src/room.rs`](crates/pp-session/src/room.rs), [`pp-view/src/together/`](crates/pp-view/src/together/) |

## Crates

Each crate's `src/lib.rs` says what it owns. Read that comment before the rest of the crate.

| Crate | Owns |
| --- | --- |
| [`pp-core`](crates/pp-core) | Shared types: telemetry, units, rider profile. One file, [`src/lib.rs`](crates/pp-core/src/lib.rs). |
| [`pp-ftms`](crates/pp-ftms) | GATT codecs: FTMS, cycling power, FE-C, Wahoo, Zwift, CSC, heart rate. No sockets. Modules: `control`, `csc`, `cycling_power`, `fec`, `heart_rate`, `indoor_bike`, `wahoo`, `wire`, `zwift`, `uuid`. |
| [`pp-course`](crates/pp-course) | Centerline, grade, `Ride::step`, lint, and JSON parse. `include_str!` of shipped routes in `godot/routes/`. No authoring generators. |
| [`pp-courses`](courses/) | Built-in loop generators (`courses/<id>/generate.rs` and helpers). Cargo bins write `godot/routes/<id>/route.json`. |
| [`pp-trainer`](crates/pp-trainer) | `Trainer` trait, BlueZ (`ble.rs`, [`ble_scan.rs`](crates/pp-trainer/src/ble_scan.rs) shared scanner), keyboard rider (`sim.rs`), heart-rate strap, BLE trace. |
| [`pp-controllers`](crates/pp-controllers) | Zwift controller radio (`ble.rs`), OpenBikeControl BLE (`obc_ble.rs`), OpenBikeControl mDNS and TCP (`obc_mdns.rs`), byte layouts (`protocol.rs`, `obc_protocol.rs`), `SimControllers` (`sim.rs`), `SimOpenBike` (`obc_sim.rs`). |
| [`pp-routegen`](crates/pp-routegen) | Seeded courses. `generate` is closed and stable. `endless` is the open-road generator for Endless Road rides. |
| [`pp-theme`](crates/pp-theme) | Parse, defaults, validation, and shipped JSON load (`Theme::from_stem`, `Theme::shipped_json`) for `godot/themes/<name>.json`. No Godot, session, or HUD. |
| [`pp-atmosphere`](crates/pp-atmosphere) | Time of day, weather, and [`AtmosphereState`]. No Godot. |
| [`pp-ground`](crates/pp-ground) | Relief, `RoadIndex`, `Field`, branch roads, and `GroundPlan`. No Godot. |
| [`pp-scatter`](crates/pp-scatter) | Scatter placement rules. Chunk coordinates and ground samples in, instances out. |
| [`pp-place`](crates/pp-place) | Landmark placement, kit JSON parse, `landmark_layout`, crowds, herds, climb cues. |
| [`pp-world-mesh`](crates/pp-world-mesh) | Godot-free terrain bake, road ribbons, rivers, furniture, horizon recipes. |
| [`pp-world`](crates/pp-world) | `ChunkPlanner` and re-exports of `pp-ground`, `pp-place`, and related APIs. No meshes. |
| [`pp-rider`](crates/pp-rider) | Procedural bike and rider meshes, kits, pedalling pose. No engine types. |
| [`pp-view`](crates/pp-view) | Everything the screens decide, with no `Gd` handle. File list below. |
| [`pp-bots`](crates/pp-bots) | Peloton, pinned cast, draft factor. |
| [`pp-workout`](crates/pp-workout) | Workout plan (`model.rs`), built-ins (`builtin.rs`), `.zwo` (`zwo.rs`), ERG target (`erg.rs`). |
| [`pp-arcade`](crates/pp-arcade) | Fish field, powerups, badge profile. Powerups change mass and drag, never the rider's watts. |
| [`pp-segments`](crates/pp-segments) | Segment detection, timer, personal records, best-lap ghost. |
| [`pp-record`](crates/pp-record) | One FIT activity per ride (`fit.rs`, `recorder.rs`). |
| [`pp-strava`](crates/pp-strava) | Keys, token, and FIT upload (`api.rs`, `store.rs`, `pages.rs`). |
| [`pp-cast`](crates/pp-cast) | LAN dashboard: HTTP plus a live telemetry push. HTML is [`dashboard.html`](crates/pp-cast/src/dashboard.html). |
| [`pp-net`](crates/pp-net) | Message codec, [`room/`](crates/pp-net/src/room/) (`host.rs`, `client.rs`), memory pipe, and the `Lobby` trait. No Godot and no Steam. |
| [`pp-steam`](crates/pp-steam) | `libsteam_api`, Steam lobbies, rich presence, and `renet_steam` transports. Implements `Lobby`. |
| [`pp-session`](crates/pp-session) | The Godot-free ride. File list below. |
| [`pp-godot`](crates/pp-godot) | GDExtension. Entry is [`godot/penguin_pass.gdextension`](godot/penguin_pass.gdextension). File list below. |

### `pp-session`

| File | What a tick and a menu find there |
| --- | --- |
| [`session.rs`](crates/pp-session/src/session.rs) | Session shell, physics, dashboard; `Drop` may flush an open FIT. |
| [`session_tick.rs`](crates/pp-session/src/session_tick.rs) | `Session::tick` riding arm, `record_sample`, `save_ride`. |
| [`session_play.rs`](crates/pp-session/src/session_play.rs) | `begin_ride`, `end_ride` (FIT save), ride phase play hooks. |
| [`session_files.rs`](crates/pp-session/src/session_files.rs) | Settings/rides paths, `restart`, recording lifecycle. |
| [`settings.rs`](crates/pp-session/src/settings.rs) | TOML preferences. A missing or broken file loads defaults. |
| [`play.rs`](crates/pp-session/src/play.rs) | Segments, ghost, fish, powerups, badges. Writes `records.toml` and `arcade.toml`. |
| [`group.rs`](crates/pp-session/src/group.rs) | Bots, the workout runner, and the Strava link (`strava.toml`). |
| [`course_sel.rs`](crates/pp-session/src/course_sel.rs) | Ride phase and the picked course, including generated presets. |
| [`zones.rs`](crates/pp-session/src/zones.rs) | Coggan zones for the HUD and the dashboard. |
| [`readout.rs`](crates/pp-session/src/readout.rs) | Live HUD numbers, including the 3-second power average. |
| [`stats.rs`](crates/pp-session/src/stats.rs) | Running totals and the frozen summary. |
| [`heart.rs`](crates/pp-session/src/heart.rs) | Heart-rate strap, separate from the trainer. |
| [`link.rs`](crates/pp-session/src/link.rs) | How the session obtains a trainer without naming BlueZ on the frame. |
| [`connection.rs`](crates/pp-session/src/connection.rs) | Structured link status for the trainer chip and the pairing screen. |
| [`signal.rs`](crates/pp-session/src/signal.rs) | Signal bars for the pairing list. |
| [`events.rs`](crates/pp-session/src/events.rs) | Bounded toast queue. |
| [`trace.rs`](crates/pp-session/src/trace.rs) | Optional per-tick ride log. Idle unless a directory was set. |
| [`room.rs`](crates/pp-session/src/room.rs) | Optional host or client room. Poll, submit, lap alignment, and `TogetherStatus`. |

### `pp-view`

Godot calls these and draws the value. A new HUD string, menu row, or colour rule goes here first, with a unit test, and the matching `pp-godot` file only paints it.

| File | Decides |
| --- | --- |
| [`hud.rs`](crates/pp-view/src/hud.rs) | HUD strings from telemetry. |
| [`camera.rs`](crates/pp-view/src/camera.rs) | Ride-camera mode, drone orbit, and aerial framing. |
| [`console.rs`](crates/pp-view/src/console.rs) | Ride-console strings, zone, trainer chip. |
| [`format.rs`](crates/pp-view/src/format.rs) | Number and grade-colour formatting. |
| [`menu/`](crates/pp-view/src/menu/) | Settings menu state machine. |
| [`shell/`](crates/pp-view/src/shell/) | Title, pause, summary, course screens (`machine.rs`, `rows.rs`, `types.rs`). |
| [`together/`](crates/pp-view/src/together/) | Ride-together hub, lobby rules, address editor, HUD neighbour lines, pause roster, toasts, race result lines. |
| [`prompts.rs`](crates/pp-view/src/prompts.rs) | Button names for the last device the rider used. |
| [`launch.rs`](crates/pp-view/src/launch.rs) | Command-line and environment flags. |
| [`lane.rs`](crates/pp-view/src/lane.rs) | Eight paved road positions and three trail positions. |
| [`power.rs`](crates/pp-view/src/power.rs) | Keyboard power target. |
| [`hold.rs`](crates/pp-view/src/hold.rs) | Hold-to-repeat timing. |
| [`controllers.rs`](crates/pp-view/src/controllers.rs) | Zwift and OpenBikeControl events mapped onto the ride and the menus. |
| [`arcade.rs`](crates/pp-view/src/arcade.rs) | Text for fish, segments, the ghost, powerups, and badges. |
| [`celebrate.rs`](crates/pp-view/src/celebrate.rs) | PR celebration duration, emblem alternation, spin, and fade. |
| [`extras.rs`](crates/pp-view/src/extras.rs) | Text for the sky, the bots, workouts, and Strava. |
| [`music/`](crates/pp-view/src/music/) | Playlist rules. |
| [`sound/`](crates/pp-view/src/sound/) | Ambience and effect levels (`mix`, `director`, `demo`). |
| [`elevation.rs`](crates/pp-view/src/elevation.rs) | Elevation-strip geometry. |
| [`minimap.rs`](crates/pp-view/src/minimap.rs) | Ride minimap plan-view sample, fit, and cache. |
| [`profile.rs`](crates/pp-view/src/profile.rs) | Course skyline and the next-kilometre chart. |
| [`rides.rs`](crates/pp-view/src/rides.rs) | How a saved ride is named on the summary. |

### `pp-godot`

| File | Draws |
| --- | --- |
| [`game/`](crates/pp-godot/src/game/) | The `Game` node. Owns the world, rider, camera, HUD, and menu. |
| [`launch.rs`](crates/pp-godot/src/launch.rs) | Turns process flags into a session. Default settings path is `user://settings.toml`. |
| [`hud/`](crates/pp-godot/src/hud/) | Bottom ride console. |
| [`hud_minimap.rs`](crates/pp-godot/src/hud_minimap.rs) | Corner ride minimap on `ConsoleBoard`. |
| [`screens/`](crates/pp-godot/src/screens/) | Title, pause, summary, course list, confirm, toasts. Course-picker [`route_map.rs`](crates/pp-godot/src/screens/route_map.rs) draws `RouteMap`. |
| [`menu.rs`](crates/pp-godot/src/menu.rs) | Settings overlay. The ride keeps ticking. |
| [`ui_style.rs`](crates/pp-godot/src/ui_style.rs) | Shared colours, type, and surfaces. |
| [`input_map.rs`](crates/pp-godot/src/input_map.rs) | Keyboard and Steam Deck bindings, installed from code. |
| [`sim.rs`](crates/pp-godot/src/sim.rs) | Keyboard stand-in. Power is stored on the session. |
| [`fake_trainer.rs`](crates/pp-godot/src/fake_trainer.rs) | In-process trainers. No Bluetooth adapter. |
| [`camera.rs`](crates/pp-godot/src/camera.rs) | Chase, handlebar, drone, and helicopter cameras. |
| [`rider.rs`](crates/pp-godot/src/rider.rs) | Turns `pp-rider` surfaces into meshes. |
| [`road.rs`](crates/pp-godot/src/road.rs) | Road ribbon from the centerline. |
| [`routes.rs`](crates/pp-godot/src/routes.rs) | Scans `res://routes/` and `user://routes/`. A user route with the same id wins. |
| [`theme.rs`](crates/pp-godot/src/theme.rs) | Reads `res://themes/<name>.json`. |
| [`world/mod.rs`](crates/pp-godot/src/world/mod.rs) | Sky, sun, and `build_course`. |
| [`world/terrain.rs`](crates/pp-godot/src/world/terrain.rs) | Chunked heightfield. |
| [`world/scenery.rs`](crates/pp-godot/src/world/scenery.rs) | Scatter, guard rails, posts, start arch. |
| [`world/landmarks/`](crates/pp-godot/src/world/landmarks) | Loads `godot/kits/`, spawns props, runs kit `ops`, uploads meshes. |
| [`world/atmosphere.rs`](crates/pp-godot/src/world/atmosphere.rs) | Applies time of day and weather to the sun, sky, fog, road, and rider. |
| [`bots.rs`](crates/pp-godot/src/bots.rs) | Computer riders as real rider meshes. |
| [`fish.rs`](crates/pp-godot/src/fish.rs) | Fish meshes. |
| [`banners.rs`](crates/pp-godot/src/banners.rs) | Climb and sprint arches. |
| [`celebrate.rs`](crates/pp-godot/src/celebrate.rs) | Camera-space PR confetti and 3D emblems. |
| [`music.rs`](crates/pp-godot/src/music.rs) | Two players crossfading on the Music bus. |
| [`sound.rs`](crates/pp-godot/src/sound.rs) | Loads sfx, keeps buses, starts one-shots. |
| [`assets.rs`](crates/pp-godot/src/assets.rs) | Runtime library from `res://assets/manifests/*.json`. |
| [`mesh_util.rs`](crates/pp-godot/src/mesh_util.rs) | Shared materials and box meshes. |

## Godot project and player files

| Path | What it is |
| --- | --- |
| [`godot/project.godot`](godot/project.godot) | Project file. Main scene `res://main.tscn`. Viewport 1280×800. Desktop default is Forward+ with TAA off; Android and iOS keep the Mobile renderer. |
| [`godot/main.tscn`](godot/main.tscn) | The one authored scene. |
| [`godot/penguin_pass.gdextension`](godot/penguin_pass.gdextension) | Loads `res://bin/libpp_godot.*` (`.so`, `.dll`, `.dylib`). |
| [`godot/bin/`](godot/bin) | `./x build` output. |
| [`godot/routes/<id>/route.json`](godot/routes/penguin_pass/route.json) | Shipped built-in loops under `godot/routes/` (for example `penguin_pass/route.json`). Extra folders are picked up by [`routes.rs`](crates/pp-godot/src/routes.rs). |
| [`courses/<id>/`](courses/penguin_pass/) | Built-in route generators ([`pp-courses`](courses/Cargo.toml)): `generate.rs` plus optional zone helpers; bins refresh matching `godot/routes/<id>/route.json`. |
| [`godot/themes/`](godot/themes) | Theme JSON files (for example `alpine.json`). `PENGUIN_PASS_THEME` overrides the name. |
| [`godot/kits/`](godot/kits) | Landmark layout JSON (`<id>.json`): static `props` and optional `ops` for kit spawn. |
| [`godot/assets/manifests/`](godot/assets/manifests/) | Asset catalog family files (`{ "assets": [ ... ] }` each). |
| [`godot/assets/penguin-pass/`](godot/assets/penguin-pass) | Original CC0 3D meshes (`LICENSE.txt`, `SOURCE.md`). |
| [`godot/assets/music/music.json`](godot/assets/music/music.json) | Bundled track list. |
| [`godot/assets/sfx/`](godot/assets/sfx) | Ride, UI, and ambience clips. Coach catalog is [`voice-cues.json`](godot/assets/sfx/voice/voice-cues.json). |
| [`godot/tests/smoke.gd`](godot/tests/smoke.gd) | Headless load check. `./x smoke` looks for `PENGUIN_PASS_SMOKE_OK`. |
| [`godot/icon.svg`](godot/icon.svg) | Window icon. |

On a normal `./x play`, Godot resolves `user://` to the project user directory. On this Linux layout that is `~/.local/share/godot/app_userdata/Penguin Pass/`. Override the settings file with `--settings` or `PENGUIN_PASS_SETTINGS`.

| File next to the settings | Written by |
| --- | --- |
| `settings.toml` | [`settings.rs`](crates/pp-session/src/settings.rs) |
| `rides/*.fit` | [`session.rs`](crates/pp-session/src/session.rs). `rides_folder` in settings overrides the directory. |
| `screenshots/*.png` | Written when a climb or sprint finish asks for a shot. The session picks the path with `screenshot_path`; Godot writes the file. |
| `records.toml` | [`play.rs`](crates/pp-session/src/play.rs). Reverse efforts use a `:rev` key. |
| `arcade.toml` | [`play.rs`](crates/pp-session/src/play.rs) |
| `strava.toml` | [`group.rs`](crates/pp-session/src/group.rs) |
| `workouts/` | Extra `.zwo` files, loaded beside the built-in library. |
| `user://routes/<id>/` | Player routes. Same shape as `godot/routes/`. |

`./x play --trace` writes a folder under `target/traces/<date-time>/`. [`ride.csv`](docs/session.md) columns are in [session.md](docs/session.md); link timing and payloads are in [`ble.csv`](docs/bluetooth.md). Re-check after a link or physics change: [speed-and-distance.md](docs/speed-and-distance.md).

## Tools, packaging, CI

| Path | What it is |
| --- | --- |
| [`x`](x) | Command runner. The [`Makefile`](Makefile) calls the same script. |
| [`tools/Containerfile`](tools/Containerfile) | Steam Runtime toolbox image (`./x toolbox`). |
| [`tools/export-linux.sh`](tools/export-linux.sh), [`tools/export-player.sh`](tools/export-player.sh) | Player export used by `./x export`. |
| [`tools/licenses.py`](tools/licenses.py) | Regenerates [`docs/third-party-licenses.md`](docs/third-party-licenses.md) (`./x licenses`). |
| [`tools/tts_gemini.py`](tools/tts_gemini.py) | Developer-only Gemini TTS audition and bake for coach voice; see [`docs/voice.md`](docs/voice.md). Not linked into the game. |
| [`tools/godot-version`](tools/godot-version) | Single-line Godot engine pin; [`tools/godot-env.sh`](tools/godot-env.sh) and `./x` derive paths from it. |
| [`tools/godot/`](tools/godot) | Official editor and templates from `./x fetch` under `<version>/`; `current` symlinks to the pin. Checksums against Godot's `SHA512-SUMS.txt`. |
| [`tools/rider-preview/`](tools/rider-preview) | Standalone Godot project for the rider. It does not load the game library. |
| [`tools/steam/`](tools/steam) | SteamPipe upload templates. Placeholders. |
| [`packaging/flatpak/`](packaging/flatpak) | Manifest, metainfo, install scripts. |
| [`packaging/steam/assets/`](packaging/steam/assets) | Store capsules. [`render-assets.sh`](packaging/steam/render-assets.sh) rebuilds them. |
| [`lefthook.yml`](lefthook.yml) | `pre-commit` runs the staged rustfmt fixer, the whitespace fixer, then `./x clippy`. `pre-push` runs `./x typecheck`, then `./x test`. |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | `lint`, `typecheck`, `test`, `smoke` on Ubuntu, with `PP_NATIVE=1`. |
| [`.github/workflows/flatpak.yml`](.github/workflows/flatpak.yml) | Flatpak bundle. |
| [`.github/workflows/desktop-player.yml`](.github/workflows/desktop-player.yml) | Desktop player export. |
| [`site/`](site) | Public site. [`pages.yml`](.github/workflows/pages.yml) publishes it. |

## Docs

Play and the screen:

- [play.md](docs/play.md) — start the game on this machine, desktop entry, non-Steam shortcut
- [game.md](docs/game.md) — the node tree, cameras, and what the ride screen contains
- [game-review.md](docs/game-review.md) — harsh product review of the trainer, judged for a real workout
- [game-review-work.md](docs/game-review-work.md) — review todos split into code-now, look-later, owner, and later lanes
- [ui.md](docs/ui.md) — interface design, colours, type, and the 1280×800 frame
- [minimap.md](docs/minimap.md) — ride minimap: landed coding, draft HUD widget, remaining Grok 5 restyle and overlays
- [hero-shots.md](docs/hero-shots.md) — planned README and GitHub Pages marketing stands per built-in course
- [menu_style_guide.md](docs/menu_style_guide.md) — menu layout tiers, ordering, focus, scrolling, and the review gate
- [session.md](docs/session.md) — what `Session::tick` does, difficulty, connect, and reconnect
- [multiplayer.md](docs/multiplayer.md) — ride together: direct UDP, mDNS, optional Steam lobbies; verified headless on one machine only

Contribute:

- [contribute-courses.md](docs/contribute-courses.md) — welcome path for new loops, AI-assisted route authoring, and the review gate
- [contribute-models.md](docs/contribute-models.md) — welcome path for CC0 meshes, kits, themes, and AI-assisted Blender scripts

The ride:

- [course.md](docs/course.md) — built-in loop geometry under `godot/routes/`, generators under `courses/<id>/`, and the bike model
- [speed-and-distance.md](docs/speed-and-distance.md) — HUD km and km/h, centreline odometer, trainer wheel speed, verification gaps
- [course-design.md](docs/course-design.md) — course-building rules, anti-robot track shapes, cyclist sightlines, and `./x course-check` review gate
- [course-lessons.md](docs/course-lessons.md) — hard-won course-building lessons learned (water tables vs. rivers, Figure-8 rock tunnels, shell winding, startup perf, Godot shot checks)
- [course-isolation.md](docs/course-isolation.md) — how courses register from route packs, and the migration that got there
- [course-isolation-agents.md](docs/course-isolation-agents.md) — Grok handoffs, waves, and exclusive file locks for that migration
- [coordinates.md](docs/coordinates.md) — axes, turn direction, yaw, and which maps are mirrored
- [course-height.md](docs/course-height.md) — the stored `[x, y, z]` centreline owns height; ride grade is derived from it
- [`docs/courses/`](docs/courses/) — course plans and the jungle kit
- [route-generator.md](docs/route-generator.md) — seeded routes and the stable JSON
- [world-pipeline.md](docs/world-pipeline.md) — start here: how a world is built, step by step, and what an author controls
- [world-transition.md](docs/world-transition.md) — draft steps for merging the world pipelines and preparing longer routes
- [trough.md](docs/trough.md) — landforms authored in world space before the road
- [bridges.md](docs/bridges.md) — bridge lengths, depths, and arch positions
- [world.md](docs/world.md) — ground, themes, kits, time of day, weather
- [world-chunks.md](docs/world-chunks.md) — which chunks load around the rider
- [performance-decisions.md](docs/performance-decisions.md) — how loading, streaming, and per-frame work are meant to behave, the sightlines that must stay built, the shadow rule, and the plan for closing remaining gaps
- [world-building.md](docs/world-building.md) — world stack, biome kit proposal, generated-world gaps, and migration slices
- [godot-adoption.md](docs/godot-adoption.md) — plan to take on more Godot 4.7 and 4.8 features the Mobile ride can use, without blocking course load
- [godot-adoption-agents.md](docs/godot-adoption-agents.md) — adoption slice handoffs, waves, file locks, and agent lanes (G1–G12)
- [importer-migration.md](docs/importer-migration.md) — plan to ship the Godot importer so G12 mip streaming can exist
- [importer-migration-agents.md](docs/importer-migration-agents.md) — importer slice handoffs, waves, file locks, and agent lanes (I0–I7)
- [earth-shaping.md](docs/earth-shaping.md) — plan for one Field height stack, cuts, fills, holes, and protected corridors
- [rider.md](docs/rider.md) — procedural bike and rider
- [people-style.md](docs/people-style.md) — look, build contract, and order of work for organic crowd people and riders
- [animals.md](docs/animals.md) — pasture animals: rebuilding the models, adding a breed or species, and herd behaviour
- [rider-direction.md](docs/rider-direction.md) — future rider cast, unlockable characters, and bike frame variants
- [bots.md](docs/bots.md) — pace riders and the draft
- [arcade.md](docs/arcade.md) — fish, powerups, badges
- [segments.md](docs/segments.md) — climbs, sprints, laps, records, ghost
- [workouts.md](docs/workouts.md) — built-in workouts, `.zwo`, ERG
- [coaching.md](docs/coaching.md) — CP/W′, HR zones, training plans, in-ride cues
- [recording.md](docs/recording.md) — FIT file contents and where `rides/` goes
- [strava.md](docs/strava.md) — player API keys and upload
- [music.md](docs/music.md) — bundled tracks and the player's folder
- [sound.md](docs/sound.md) — ambience, coasting, UI sounds
- [voice.md](docs/voice.md) — coach announcer (catalog in [`godot/assets/sfx/voice/voice-cues.json`](godot/assets/sfx/voice/voice-cues.json), baked clips, Off / Male / Male reduced / Female / Female reduced)
- [assets.md](docs/assets.md) — packs, landmark kits, licences, credits
- [art-direction.md](docs/art-direction.md) — visual style, biome palettes, material rules, and asset review gate
- [alpine-village.md](docs/alpine-village.md) — modular valley village architecture kit (`pp_start_arch`, houses, church, farmhouse, winery, walls, fountain)
- [signs.md](docs/signs.md) — design spec for biome-matched roadside welcome and distance signs (`route.json` `signs`, blank glTF variants, shaded `Label3D`)
- [blender-assets.md](docs/blender-assets.md) — authoring a static mesh in Blender and loading the glTF

Hardware:

- [trainers.md](docs/trainers.md) — which trainers the protocols cover
- [bluetooth.md](docs/bluetooth.md) — FTMS, FE-C, Wahoo, Zwift, CSC, heart rate
- [controllers.md](docs/controllers.md) — Zwift Click, Play, and Ride, and OpenBikeControl over Bluetooth and the local network
- [openbikecontrol-implementation.md](docs/openbikecontrol-implementation.md) — OpenBikeControl remotes over BLE, mDNS, and TCP; first hardware ride pending

The second screen:

- [companion-dashboard.md](docs/companion-dashboard.md) — the LAN page
- [dashboard.md](docs/dashboard.md) — status fields that page shows
- [google-cast.md](docs/google-cast.md) — Settings → Cast to TV: real-time mirroring (1080p/720p), buffered HLS fallback, optional Cast delay for hills

Shipping:

- [roadmap.md](docs/roadmap.md) — 1.0 / Early Access release plan
- [flatpak.md](docs/flatpak.md) — bundle and publish
- [release.md](docs/release.md) — `./x release`
- [steam-release.md](docs/steam-release.md) — Steamworks checklist
- [steam-assets.md](docs/steam-assets.md) — capsule sizes
- [steam-store-copy.md](docs/steam-store-copy.md) — store page text
- [cross-platform.md](docs/cross-platform.md) — Windows and macOS
- [mobile.md](docs/mobile.md) — Android and iOS plan, gaps, and unverified work
- [third-party-licenses.md](docs/third-party-licenses.md) — generated crate list (`./x licenses`)
- [dev-workflow.md](docs/dev-workflow.md) — lefthook and GitHub Actions

Pictures live under [`docs/img/`](docs/img). UI mockups are SVG under `docs/img/ui/src/`, regenerated by `docs/img/ui/render.sh`. They are pictures of the design, not screenshots of the game.

## Commands

`./x` usage: `toolbox`, `build`, `test`, `test-unit`, `test-integration`, `fmt`, `fmt fix`, `clippy`, `lint`, `typecheck`, `course-check`, `route-centerline`, `course-shots`, `smoke`, `shots`, `trailer`, `run`, `scan`, `controllers`, `fetch`, `play`, `export`, `package`, `licenses`, `release`.

| Check | Command |
| --- | --- |
| One crate | `CRATE=pp-view ./x test` |
| Format and clippy | `./x lint` (`./x fmt` checks; `./x fmt fix` rewrites) |
| Typecheck | `./x typecheck` |
| Course quality linter & review sheet | `./x course-check [--report-dir <dir>] <route.json>` or `./x course-check --built-in` (geometry in `pp-course-check`, then road occupancy in `pp-world-check`) |
| Bake `[x, y, z]` centreline and drop stored `grade` | `./x route-centerline [--write] [--built-in] [<route.json\|id>...]` (`pp-route-centerline`) |
| Multi-act course tour shots | `./x course-shots <course> [dir]` — review sheet SVGs/JSON + 6 tour PNGs in `target/shots/course-tour/<slug>/` |
| The game loads | `./x smoke` |
| Visual verification PNGs | `./x shots` — after visual, world, terrain, shader, or UI changes; inspect `target/shots/verify/` |
| Steam + web gameplay trailer | `./x trailer` — renders `target/trailer/trailer.mp4` (1080p60 Steam master) and `docs/img/trailer.mp4` (720p30 web copy) |
| Fast unit tests | `./x test-unit` |
| Integration tests | `./x test-integration` |

Before calling a Rust change finished, run `./x typecheck` and `./x lint`, then the tests for the crate you touched. A draft shown for discussion can skip these (rule 12). `./x test` is the full suite. `./x smoke` after a change that affects loading the extension or the scene. Run `./x shots` after visual, world, terrain, shader, or UI changes and inspect the PNGs in `target/shots/verify/`. Delete `target/` scratch when the job ends; under `target/shots/` only `verify/`, `menus/`, and `course-tour/` may remain. See [`.cursor/rules/target-cleanup.mdc`](.cursor/rules/target-cleanup.mdc) and [dev-workflow.md](docs/dev-workflow.md).
