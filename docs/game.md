# Penguin Pass game

The playable scene is a Godot 4.8 project whose only authored scene is
`godot/main.tscn`: one node, the Rust class `Game`. Everything else is
created in `Game.ready`. The `Game` implementation lives under
`crates/pp-godot/src/game/`: `mod.rs` owns the node type; `node.rs` runs the
frame loop (`ready`, `process`, input); `godot_api.rs` exposes every `#[func]`
smoke and shot scripts call. Headless scripts focus a title row with
`debug_focus_title_label`, which expands Rider or Stats when the label is a
child. Course load and world streaming are in `course.rs`;
pads and radios in `pads.rs` and `pads_game.rs`; the ride HUD step in
`present.rs` and session helpers in `session.rs`; title/pause/course chrome in
`shell/`; settings overlay input in `menu_overlay.rs`; toasts and segment
screenshots in `events.rs`; music in `music.rs`; ambience, effects, and coach
voice in `sound.rs` (`sync_sound` ticks the voice director each ride frame);
ride-together glue in `together_glue.rs`; HUD/menu view adapters in
`adapters.rs`; camera chase helpers in `chase.rs`; screenshot encoding in
`screenshot.rs`; personal-record confetti and 3D emblems in `celebrate.rs`.
`node.rs` and `godot_api.rs` are `include!`d next to the
`Game` struct so godot-rust keeps `#[derive(GodotClass)]` and `#[godot_api]` in
one module.

On a stored segment record, `present.rs` ticks [`PrCelebration`](../crates/pp-view/src/celebrate.rs) and [`PrCelebrate`](../crates/pp-godot/src/celebrate.rs) follows the active ride camera each frame so the overlay stays in front of the lens.

**Endless Road** keeps the same `World` node but `rebuild_world` calls
`build_endless` instead of `build_course`: the ride starts at 512 m along
the path while the odometer reads 0; `ChunkPlanner` loads 128 m
terrain pieces around `lap_distance_m`, and the road ribbon is refreshed
as the rider moves. Rider pose uses `Session::path()`, not `Course`.
Closed routes use the same `World` shell and async loading (see below). After
swap, `ClosedWorld` streams 128 m terrain and scatter chunks around
`lap_distance_m` with lap wrap; backdrop and distant meshes stay loaded while
road, bridges, galleries, landmarks, and furniture stream in the same keep
window as terrain.

## Non-blocking course loading

Picking a closed course (or installing the host course in multiplayer) must not
freeze the title screen, menus, trainer polling, audio, or room heartbeats.

`Game::show_events` handles `RideEvent::RoomCourseInstalled` by calling
`rebuild_world_for_room` in `course.rs`. That path runs when a guest installs
the host course and again when the session restores the guest’s solo course
after ride-together **Leave**, pause **Leave group**, or **End ride**
(`together_leave` / `end_ride`). The job bakes from `Session::course()` already
on the session, picks the theme with `active_theme_name`, and `refresh_screens`
refreshes the title course label and reversed flag. Reconnect handshakes that
skip guest restore do not queue a solo reload.

`Game::pick_course` starts a `CourseLoadJob` in
`crates/pp-godot/src/world/loader.rs`:

1. **Background thread** — pure-Rust `prepare_world` in `world/bake.rs` builds a
   `PreparedWorld` (`Send`, zero `Gd<T>` on the worker).
2. **Main thread** — `WorldUploader` fills `staging_world` (`WorldStaging`)
   with a ~5 ms/frame upload budget. `PENGUIN_PASS_WORLD_LOAD` `upload_ms` is
   wall clock across those frames, so the live world's tick still counts.
   Endless Road bakes its sliding `Field` past the rider coverage window (one
   chunk of slack plus travel hysteresis) so a rest pose does not rebuild that
   field every frame. Forward+ and Mobile compile Surface pipelines when 3D
   nodes enter the scene tree. At uploader start, before the budgeted upload,
   empty hidden `WorldStaging` is parented under `Game`, with its
   `WorldEnvironment` parked so the live world's look stays. Staging children
   then enter the tree one node per upload frame so Surface compiles stay off
   the title hitch path. Display MSAA, TAA, and 3D scale are already on the
   viewport from `Game::ready`. Hidden warmup copies of rain, snow, dust,
   waterfall spray, and a tunnel lantern sit in the tree and stay hidden.
   Live rider `Trail3D` wakes attach with the rider, not staging warmup.
   Compatibility is out of scope. Shader baker stays off
   unless an export preset already enables it.
3. **Swap** — one frame commits the prepared road into `Session`, paints the
   title Course row and footer for the loaded course, clears the loading
   banner, then replaces the old `World` and attaches `staging_world`.
   Route generation does not run again. The parked `WorldEnvironment` returns
   to the new `World`, which is shown. Warmup nodes stay hidden.

A new pick increments `course_load_gen`, sets `cancel` on the old worker, and
removes any in-tree `WorldStaging` from `Game` and `free()`s it on cancel,
re-pick, or quit. **Start ride**
while loading sets `start_when_ready` and enters riding when the swap finishes.
The same flag stays set while a real trainer is still connecting, then the ride
begins when [`Session::ready_to_begin_recorded_ride`](../crates/pp-session/src/session_link.rs) is true.
Headless `smoke.gd` / `shot.gd` call `flush_course_load_sync()` for
same-call loads (closed install finishes after the start window, backdrop,
and windowed road/scenery for the start keep set, not every far-side terrain
chunk).
`Game::ready` finishes the default closed course before it returns: landmarks and
the ground plan run on the main thread, the mesh/scatter bake continues on a
worker while menus and audio come up, then the main thread uploads the
`closed_course_sync_ready_coords` terrain disk and defers backdrop plus
start-window scenery to the first `ClosedWorld::tick` calls (title and ride).
Frame-1 smoke still sees a built world and the full scatter report before ride
checks.

Never build Godot nodes on a worker thread. Stack diagram and open follow-ups
(upload frame-budget tightening) live in [world-building.md](world-building.md);
chunk install details are in [world-chunks.md](world-chunks.md).

## Node tree

```text
Game (Node3D)
├── World (Node3D)
│   ├── WorldEnvironment
│   ├── Sun (DirectionalLight3D)
│   ├── Terrain chunks (MeshInstance3D, one per 128 m cell)
│   ├── Distant peaks
│   ├── Road (MeshInstance3D)
│   ├── Scatter chunks (MultiMeshInstance3D, one mesh per chunk)
│   ├── Guard rails, reflector posts, kilometre posts
│   └── StartArch (Node3D)
├── Rider (Node3D)
├── CameraRig (Node3D)
│   └── Camera (Camera3D)
└── Hud (CanvasLayer)
    └── Margin
        └── Column
            ├── Top (PanelContainer)   power, speed, cadence, heart, grade, distance, lap, time, elevation
            ├── Spacer
            └── Bottom (PanelContainer)
                ├── Elevation
                └── StatusRow          trainer status
```

`Hud` and `ElevationStrip` are Rust `Control` classes. The ride screen also
has a corner plan-view minimap on its own `MinimapBoard` control
(`hud_minimap.rs`), drawn above `ConsoleBoard`; Settings → `Minimap` off hides
only that board. The strip draws the lap profile from
`course.profile`. The top band is about 15 % of a 1280x800
frame and the elevation strip about 10 %, both semi-transparent. Power stays
the largest number. The `hud_*_text` accessors are unchanged.

## Controls

The window opens at 1280x800. Stretch mode is `canvas_items` with aspect
`expand`, so the HUD scales up on a 1080p or 4K TV instead of sitting in a
corner. Vsync is on. The ride does not pause while the menu is open.

| Action | Keyboard | Steam Deck | Zwift | OpenBikeControl |
| --- | --- | --- | --- | --- |
| Raise simulated power | Up, W | D-pad up, right trigger | Up, or + / right paddle when that is power | Up, Increase Difficulty, or Shift Up when that is power |
| Lower simulated power | Down, S | D-pad down, left trigger | Down, or − / left paddle when that is power | Down, Decrease Difficulty, or Shift Down when that is power |
| Move one lane slot | Left, A / Right, D | D-pad left / right, left stick | Left / Right | Left / Right, or Steer Left / Steer Right |
| Use a powerup | Space, E | X | A | Select, or Power-up 1–3 |
| Cycle camera (chase, scenic, handlebars, drone, helicopter) | C | Y | Y | Camera |
| Look around | I, J, K, L, or drag in the 3D view | Right stick | | |
| Look behind (hold) | Q | LB | | |
| Recenter camera | V, middle mouse click | Right-stick click (R3) | | |
| Brake (hold) | B | B | B | Brake (hold or analog) |
| Full screen | F11 | | | |
| Open or close the menu | Esc, or click the menu chip | Start | On/Off | Menu, or Pause |
| Move in the menu | Arrows | D-pad or left stick | Arrows | Up / Down, or Shift Up / Shift Down |
| Change a value | Left, Right | D-pad left / right | Left, Right | Left / Right, or Steer Left / Steer Right |
| Select | Enter, Space | A | A | Select |
| Back | Esc | B | B | Back |

The OpenBikeControl column is Bluetooth and the local network. Turn on
**Settings → OpenBikeControl** (default off). The game looks on Bluetooth
and the local network. Guest Wi-Fi can block mDNS. Native Zwift Click,
Play, and Ride stay on the Zwift column. When BikeControl already holds a
Zwift remote, turn Zwift controllers off and use OpenBikeControl, because
one controller accepts one Bluetooth central. BikeControl can bridge Di2,
AXS, and Zwift remotes onto the OpenBikeControl path. A first hardware
ride of this path is still pending.

On a road course, lane left and right step through eight paved positions from
the left asphalt edge to the right asphalt edge; you start in the middle of
the right-hand lane. A trail course uses three positions—left, center, and
right—and starts in the center.

The companion dashboard on the same LAN can send the same lane and powerup
actions with `POST /api/control` while you are riding. Commands tapped on
title, pause, or summary screens are drained and discarded so they do not fire
when you return to the ride.

The powerup chip and the menu chip name the Deck, Zwift, and OpenBikeControl buttons beside the keyboard keys. After a Deck, Zwift, or OpenBikeControl press the chips switch to that device. A left click on the menu chip opens the pause menu, the same as Esc. While riding, hold **B** on the keyboard, Steam Deck, or Zwift, or **Brake** on OpenBikeControl, to brake. On the simulated rider, braking all the way to a stop clears target power to 0 W so releasing the brake leaves the bike parked; a short tap while still rolling scrubs speed without clearing power. Hold a direction and the step repeats. Simulated power stays in 0..1500 W
and only changes while the simulated rider is the source. C (or Y on Deck and
Zwift) cycles the ride camera while you are riding: chase, scenic, handlebars,
drone, then helicopter, and back to chase. Scenic is a calm, hands-free TV
broadcast mode: every 12 s it cuts between five curated angles (wide trailing
left and right three-quarter views, a front three-quarter moto hero shot, low
side tracking, and a high sweeping ridge), each with gentle drift rather than a
continuous orbit. Drag in the 3D view, I/J/K/L, or the right stick to look
around; after 3.5 s without input the view recenters smoothly. Hold Q or LB to
look behind. V, middle mouse click, or R3 recenters the camera. The drone
orbits the rider once every 22 s, 11 m out horizontally and 6.5 m up, looking at
the rider. The helicopter sits 26 m up, 42 m behind, and 7 m to the right,
looking down the road ahead. Fish
sit in the five lane slots.
Steer into one to collect it. The counter is beside the lane hint, and a
collect plays a short blip at the music volume. Settings has `Fish and
powerups`. Off hides the fish and ignores the powerup button. `Ghost` draws a pale,
see-through rider from your best first lap on the same road pose as the player;
its material depth-pre passes and sorts above the road ribbon so the asphalt does
not paint over the wheels.
`Minimap` hides the corner course plan on the ride HUD; off leaves the skyline and next-kilometre chart.
`Progress` on the title and pause menus lists lifetime totals and badges.
The title **Ride together** row opens the ride-together flow from
`pp-view`; Godot paints it with the same screen row list and hands menu
input to `Together::handle` until the hub closes or the shared ride starts.
The title and pause menus cache the workout library and asset catalog
instead of re-scanning `workouts/` or `res://assets/manifests/` every
frame. With ride-together open, `refresh_screens` paints only that overlay
until lobby input or session roster changes (or a 2 Hz timer for drift).
A course switch runs a two-phase load: a background `pp-world-load` thread
bakes pure-Rust meshes, then the main thread uploads into a detached
`WorldStaging` node under a 5 ms/frame budget and swaps it in as `World` on
one frame. The title Course row and footer match the loaded course on that
swap frame. The title and pause menus stay live while loading; `PENGUIN_PASS_WORLD_LOAD`
logs bake and upload timings, and `PENGUIN_PASS_WORLD` still logs triangle counts at swap.
Startup and async installs also print `PENGUIN_PASS_BAKE` (per-stage bake ms) and mid-ride streaming prints `PENGUIN_PASS_STREAM` when chunks or scenery change.
Upload percent on the footer follows completed upload steps. A Lonely Road
pick from Endless Road stays in that budgeted upload; it does not wait on a
full Endless `Field` rebuild each frame.
Settings also has `Time of day`, `Weather`, `Other riders`, `Bot power`, and `Strava`.
`[` and `]` nudge a workout's intensity. The title `Workout` row picks a plan.

The bottom line is the session status: the simulated rider and the Up/Down
hint, or the trainer's name and whether resistance follows the road. Until a
trainer has been paired, the first few seconds say how to open the menu.
Heart rate appears when the trainer sends it. The companion dashboard
address is not shown on the ride HUD.

## Session

`Game` owns one `pp_session::Session`. Each frame still goes through the
three seams: read the keyboard sample, `Session::tick` (which reads the
active trainer, steps the ride, sends grade times difficulty, and publishes
the dashboard), then remember the snapshot. Up and Down call
`nudge_sim_power` while no trainer is the source.

Settings load from `user://settings.toml` unless `--settings <path>` is
passed. A warning from a bad file is shown on the status line for the first
10 seconds. `auto_connect` runs once at startup. Full screen follows the
saved setting.

| Flag | Effect |
| --- | --- |
| `--settings <path>` | Read and write this file instead of `user://settings.toml` |
| `--fake-trainer` | Discover two named fakes. No Bluetooth |
| `--no-bluetooth` | Scanning reports that Bluetooth is off. The ride continues |
| `--track-simulated` | Persist progress from the simulated rider. Off by default so course previews do not overwrite real-trainer PRs |
| `--dashboard-port <n>` | Bind the companion dashboard on this port. `0` picks a free port |
| `--dashboard-loopback` | Bind the companion dashboard on 127.0.0.1 only |
| `--quit-from-menu` | On the first frame, open the shell quit confirm. For the export exit check |
| `--skip-title` | Start already riding. Shots and scripted checks use this |
| `--play-through` | Title, Start, ride, End ride, then Quit. The release exit check |
| `--no-hud` | Hide the console, the chips, and toasts. World screenshots use this |

Tests and `./godot/tests/shoot_set.sh` always pass `--fake-trainer` or
`--no-bluetooth`, a temporary settings file, and `--dashboard-port 0`.
`./x smoke` does not forward arguments, so `smoke.gd` sets the same switches
in the environment before the scene loads.

The menu is Esc / Start. It changes rider weight, bike weight, FTP, trainer
difficulty, whether resistance follows the road, the companion dashboard, and full
screen. Changes apply immediately and are saved. Restart, end ride, and
quit from the title or pause each open a confirm on the shell, not
inside Settings. A failed save shows a message and leaves the ride running.

A finished ride of at least 60 seconds and 100 metres is written as a FIT
file in a `rides` folder next to the settings file. A normal launch uses
`user://rides`. The summary screen names the file, and **Open rides folder**
there and at the bottom of settings opens that folder. To upload one to
Strava by hand, open strava.com, press the + button, choose Upload activity,
and pick the file. The file format is described in `docs/recording.md`.

## World

`pp_course::Course::penguin_pass` is the 16.5 km loop (16501.2 m). At startup the game
samples the centerline about every 2 m, and every 1 m where the tangent
turns. On a road course that polyline becomes a 7.2 m ribbon: 4.8 m of mid-grey
asphalt with a dashed centre line and solid edge lines, gravel shoulders, and a
grass verge. On a trail course it becomes a 1.65 m gravel and dirt ribbon with no
paint and no shoulders; gravel and dirt spans share one material each, and a
wooden crossing is a short plank-brown strip. The three lane positions sit
closer together on that width. The riding tread is about 1.65 m where it is
widest and narrower on straights, where the two edges stay closer to the
middle. Each edge wanders on its own, more so on the straights, and a bend pushes the outside edge out
while the inside edge tucks in, so the path is not a constant ribbon. The bike stays on the chosen lane through the bends. Ground triangles under the tread are left out, and the dirt sits lower in that slot, so the meadow cannot rise through the path. It sits about
11 cm below the side dirt, with short ramps up to that dirt; the center is worn a
little deeper. The bank tops sit on the terrain bed—the bed is 0.22 m under
the ribbon sample so the paved ribbon does not fight the ground—and the ground
under the tread is lowered with that cross-section, so the gravel is the
surface and the tyres sit on it rather than above it. In the desert
theme the dirt reads as pale cracked hard-pack with sparse light gravel; in
alpine and farmland themes the dirt is dark mud with low-contrast gravel and
darker tyre tracks. Grass on those trails is the real tuft meshes on the
shoulders, not a green colour painted on the tread. Smooth asphalt banks
into the bends; the 7.2 m ribbon stays continuous through those banked
joints.
On a road course, where the course names a crossing, the ribbon stops
and the `pp_bridge` mesh is drawn with its deck on the road instead. Penguin
Pass also places `pp_hut` at 170 m, 10 m left of the road, door toward the
asphalt. A trail
course still gets terrain, scatter, and landmarks, but not the start arch,
guard rails, or reflector posts.

The chase camera sits about 3.45 m back and 1.38 m up with a horizon-biased pitch
and a dynamic field of view that runs about 65°–75° as speed rises, so the rider
stays cleanly above the bottom console while the mountains, sky, and roadside
scenery open up. It reads the road ahead: on steep descents the pitch eases
toward the horizon instead of diving at the pavement; on climbs the lens keeps
most of that horizon bias and follows only a fraction of the bike pitch, so the
rider and the rising road still read as a climb while the road ahead stays in
frame; in bends it swings
slightly toward the outside while looking into the corner or switchback; over
tall viaducts and bridges it pulls back and widens; it glances subtly at
revealed roadside landmarks; and it widens the FOV smoothly with speed. The
handlebar camera uses a wider about 72°–78° FOV so the road and shoulders fill
the forward view. Paved road curves also compute a smooth superelevation
bank angle (`road_bank_rad`, deadzoned on near-straights, ramping to ±6° on
medium/fast sweepers, and easing back toward ±2.6° on tight climbing hairpins),
a centripetal speed-coupled bike lean (`road_corner_lean_rad`, clamped to
±26.4°), and a subtle zero-nausea chase-camera horizon roll
(`chase_corner_roll_rad` / `AerialFrame::roll_rad`, ramping in above 4 m/s and
clamped to ±4.9°). An earlier framing sat lower, closer, and nearly level,
which turned the 4.8 m carriageway into a flat black wedge; the tighter,
horizon-biased chase view keeps shoulders and scenery readable.
On a gravel trail the bike leans less into corners, and the chase, scenic, drone,
and helicopter cameras ease their heading over about a second so a weaving
path does not whip the view; the handlebar camera stays on the bike.
Road courses keep the full lean and camera motion.

Terrain is chunked on a 128 m grid. Cells within about 80 m of the road use
4 m quads; the rest use 16 m, and chunks far from both the origin and the
road are skipped. A painted 8 m distance grid keeps height lookups cheap.
Within about 5 m of the centreline the ground sits just under the road, then
blends out with a slope cap. Vertex colours come from the theme's ground
layers (meadow, forest floor, rock on steep faces, patchy then solid snow).
A world-space noise in the shader breaks the bands up. UVs are world-space
so a real albedo can replace the colour later. There is no lifted edge wall.
Three rings of ridged silhouettes stand just outside the playable terrain.
Each ring is a closed wall of flat-shaded facets with an irregular skyline,
snow above a wobbling snowline, and a lighter, bluer colour as it recedes.
The skirt starts below the outer terrain so the chunks cover the join. A
theme can ask for mesas instead of ridges. The section is optional; a file
without it uses the alpine defaults.

`PENGUIN_PASS_THEME`, when set, replaces the theme file stem for this process.
Unset uses the course's theme. A bad stem, a missing file, or a rejected
theme falls back to the built-in alpine theme. `./x shots`, `./x smoke`, and
`./x course-shots` forward that variable into the Flatpak Godot launch.

Scatter is one `MultiMeshInstance3D` per mesh per chunk. Each chunk is
generated from its coordinates, the theme seed, and the layer seed, so a
neighbour's contents do not change it and the order chunks are visited does
not matter. Grass and flowers stop drawing a few tens of metres out. Nothing
is placed inside 5 m of the centreline. Guard rails sit on the outside of
bends and where the ground drops beside the road. Reflector posts stand
every 24 m, with a taller post near each 500 m. The start/finish arch is
about 18 m down the road so the chase camera rides toward it and under it.

The look lives in `godot/themes/alpine.json`. A bad or missing file is logged
and the built-in copy of that same file is used. `Game` always loads alpine
for now.

When `res://assets/manifests/` is present, scatter ids and ground texture ids
resolve through the merged family catalog. The live catalog imports as
real `scene` sidecars, UI/2D `texture` sidecars, and 3D/world
`streamed_texture_2d` sidecars. `Catalog` prefers an imported
`PackedScene` or texture when a real `.import` sidecar is ready. A missing
sidecar, `importer="keep"`, or a failed import falls back to `GLTFDocument`
and `Image.load`, which is the method in `docs/assets.md`. Decode may be
threaded; instantiate stays on the main thread. The scene graph is freed
after the mesh is taken, so those nodes are not still alive at shutdown.
Course pick stays live. Mip streaming stays off.
A missing library, a broken file, or an unknown id is logged once and that
kind falls back to the procedural mesh or the flat colour.
After the world is built the game prints
`PENGUIN_PASS_ASSETS models=<n> textures=<n> sky=<0 or 1>` for the files that
actually loaded. The rider stays procedural: the library has no road bicycle.
Guard rails, posts, and the arch stay procedural too.

The menu, HUD strings, theme checks, scatter rules, and mountain relief are plain
Rust in `crates/pp-view`. `pp-godot` draws them. Simulated power steps by 25 W.
Holding Up or Down, after a short delay, adds about 100 W per second.

### Theme schema

```text
name, seed
sky:    top, horizon, ground_horizon, ground_bottom, curve, energy   (RGB 0..1)
sun:    pitch, yaw, energy, color, shadow_distance
fog:    density, aerial, color, energy
relief (optional; a leftover backdrop section is ignored):
  amplitude_m, wavelength_m, octaves, snow_line_m,
  terraced (flat steps for desert mesas), terrace_m
ground[]:
  name, color, texture, normal, altitude[min,max], slope[min,max], blend
scatter[]:
  kind, ids[], density_per_ha, altitude[min,max], max_slope,
  min_road_m, max_road_m, scale[min,max], random_yaw, tilt_to_slope,
  cluster (0 even .. 1 peaks only), cluster_frequency, seed, visibility_m
```

`texture` and `normal` are optional. `ids` names library meshes. An empty
list uses every manifest entry of that `kind`. `kind` also selects the
built-in placeholder (`tree`, `bush`, `grass`, `rock`) when no library mesh
loads. Farmland wheat is `pp_wheat`. Alpine and desert rocks are the
tiered `pp_rock_*` meshes (large outcrops, medium boulders/clusters, and
roadside cobbles), with deterministic per-axis scale jitter and slope-based
ground embedding so downhill edges stay rooted. `min_road_m` is clamped to 5 m.
Placement is deterministic for a given course, theme, and seed.

## Ride

`Game` owns a `pp_session::Session`. Each frame:

1. `read_trainer_sample` notes the keyboard target.
2. `integrate_ride` calls `Session::tick`, which reads the active trainer, steps the course, sends the scaled grade, and polls the lobby and room when one is open.
3. `publish_telemetry` keeps the latest snapshot. The dashboard publish is inside the tick.
4. `Session::together()` is read once. That drives the title and lobby UI,
   shared countdown overlay, network toasts, race lines on the summary,
   `PENGUIN_PASS_NET` when a `--net-*` flag is set, and `try_net_autostart`
   on the host. Remote humans are merged into `play.bots` with id
   `0x8000_0000`; `BotField::sync` draws them with name tags and dims meshes
   when the network sample is stale. The together overlay repaints from that
   snapshot only when it changes, on menu input, or on the slow roster timer;
   it does not rebuild the full title shell each frame.
5. The rider node is placed at `position_at(lap_distance)` along `tangent_at`.
   The active `Course` is borrowed for placement; it is not cloned each frame.
   `group_ride_hud` fills the riders chip and neighbour lines from
   `play.bots` (pace bots and ride-together riders). Other riders whose
   lap-wrapped gap is within 1.5 km ahead or behind appear on the card,
   at most 8 others, furthest ahead at the top and furthest behind at
   the bottom, with a You row in the middle. If nobody is inside 1.5 km,
   the chip stays a pill and the card rows hide. The chip stays hidden
   when the road is empty and no room is open.

Lap 0 means the bike has not moved yet. The first movement starts lap 1. Settings are saved when a menu value changes and when the menu closes. On this machine, with the Flatpak Godot, that file is
`/home/deck/.var/app/org.godotengine.Godot/data/godot/app_userdata/Penguin Pass/settings.toml`.

## Renderer and timing

Computer builds (Steam, SteamOS, Linux, Windows, macOS) default to the
Forward+ renderer (`Forward+` in the Godot log). TAA is off unless
Settings → Display turns it on. Android and iOS keep the Mobile
renderer. Default MSAA is 2x and debanding stays on.
Settings → Display can turn TAA on, set MSAA to Off, 2x, 4x, or 8x,
and set 3D scale. Default 3D scale is Native.
Runtime override is `--rendering-method mobile` or `--rendering-method forward_plus`.
TAA is Forward+ only; the Mobile renderer ignores it. MSAA still applies
on Mobile. Cast `SubViewport`s and `godot/tests/shot.gd` follow the same
TAA, MSAA, and 3D scale settings as the local ride.

On this machine (Radeon 890M), before this graphics pass, a 1280x800 run
measured scene build about 0.5–0.8 s and, over 240 frames, average 7.0 ms,
95th percentile 7.7 ms, max 8.5 ms.

After the procedural pass, `PENGUIN_PASS_READY_MS` was about 0.3–0.5 s and a
240-frame switchback sample averaged 6.95 ms (95th percentile 7.33 ms).
With the asset library loaded, world build is about 1.0–1.8 s. Over 240
frames at the switchback the average was 6.95 ms, the 95th percentile
7.70 ms, and the max 8.81 ms. Short samples at the other viewpoints,
including 1920x1080, stayed in that band. The script run does not sit on vsync.

## Screenshots

Per-course marketing stands for README and GitHub Pages live in
[hero-shots.md](hero-shots.md); the capture notes below still apply.

`godot/tests/shot.gd` loads the main scene, steps the ride to a distance,
waits, and writes a PNG. Godot's flatpak has its own `/tmp`, so pass a path
on the host home directory:

```text
flatpak run org.godotengine.Godot \
  --path /home/deck/repos/training_game/godot \
  --script res://tests/shot.gd -- \
  --out /home/deck/penguin-pass.png \
  --width 1280 --height 800 \
  --distance 340 --power 250 --camera chase
```

`--camera first` is the handlebar view. `--camera scenic`, `tv`, or
`broadcast` pick the TV scenic mode. `--camera drone` and
`--camera helicopter` pick the aerial views. `--camera helicopter-back`
keeps the helicopter height and looks back down the road. The same names
work in `godot/tests/clip.gd`. `--bench` prints
`PENGUIN_PASS_FRAME_MS` after 240 frames.

The standard set is one process and one world build. It writes stable names
under `docs/img/shots/` and overwrites the previous iteration. It does not
touch the earlier pictures in `docs/img/`.

```text
./godot/tests/shoot_set.sh
```

That writes `start-chase`, `start-fp`, `switchback-chase`, `switchback-fp`,
`climb-chase`, `climb-fp`, `summit-chase`, `summit-fp`, `descent-chase`,
`descent-fp` at 1280x800, and `tv-1080` at 1920x1080. Each line
`PENGUIN_PASS_VIEW` is that viewpoint's frame time.

## Rough edges

The rider is still a procedural cyclist: a strong jersey and a readable bike,
with box limbs and a ball helmet. The library has no road bicycle. The front
wheel in first person is only a sliver under the stem because the elevation
strip covers the bottom of the frame. Distant peaks are cones, not a range.
Ground textures are photographs next to painted trees, so the meadow is
quieter than the foliage. Snow is an altitude blend of the snow photo, lifted
toward white so it does not go brown, and it is not a climate. Guard rails
are boxes. On the steep descent the physics speed tops out at 80 km/h.
