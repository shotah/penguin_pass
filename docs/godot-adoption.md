# Using Godot more

> **Status:** **G5** (Godot-owned water drawing and Mobile `DEPTH` shader)
> has landed; other slices remain planned. Course load stays non-blocking:
> title, menus, settings, trainer polling, audio, and room heartbeats keep
> running while a course prepares and uploads.

This document is the adoption map for Godot 4.7 features the ride can
take on, and the features the engine does not ship. Penguin Pass already
uses Godot as the window, renderer, audio mixer, input layer, and
exporter. Ride physics, hydrology, world planning, mix curves, and
trainer I/O stay in Godot-free crates so they can be unit-tested without
a GPU.

Related specs that stay authoritative:

- [game.md](game.md#non-blocking-course-loading) — two-phase course load
- [world.md](world.md) — water tables, rivers, atmosphere paint
- [world-building.md](world-building.md) — crate owners and isolation
- [art-direction.md](art-direction.md) — travel-poster look, Mobile renderer
- [sound.md](sound.md) and [music.md](music.md) — mix, buses, clips
- [assets.md](assets.md) — runtime `GLTFDocument` library
- [course-lessons.md](course-lessons.md) — water-table and river lessons

Look, colour, shader appearance, particle appearance, and shot judgement
are visual work. A coding slice may wire an existing Godot node. A slice
that changes how water, clouds, rain, or the sky look waits for
`gemini-4-neon-high`.

---

## 1. Non-negotiable load contract

Picking a course must not freeze the title, menus, settings, trainer
polling, audio, or ride-together heartbeats. That property is why world
prepare left the scene tree: a worker builds a Godot-free
`PreparedWorld`, the main thread uploads into a detached `staging_world`
under the existing frame budget, and one frame swaps the finished world
in.

Godot 4.7 still has no off-tree scene graph that a worker may fill with
live nodes. `Gd<T>` handles stay on the main thread. Instantiating
`MeshInstance3D`, `GPUParticles3D`, `AudioStreamPlayer3D`, or a
`PackedScene` still happens on the main thread. The engine features that
help are:

| Godot tool | What it can do | What it cannot do |
| --- | --- | --- |
| Worker thread + `Send` bake | Plan meshes, scatter, water, kits | Touch `Gd<T>` |
| Detached `staging_world` | Upload under the frame budget, then swap | Skip the main-thread upload |
| `ResourceLoader.load_threaded_request` | Decode imported resources off the idle wait | Author the current raw glTF library, which loads through `GLTFDocument` |
| Chunk streaming (`ClosedWorld` / `EndlessWorld`) | Keep a playable window live | Load the whole lap on the pick frame |

Every slice below keeps that contract. A slice that needs a blocking
`load()`, a full-lap upload on pick, or node creation on a worker is
rejected.

`Game::ready` still finishes the default closed course far enough for
frame-1 smoke. Headless `flush_course_load_sync()` stays the test path.
A player pick keeps the live menu.

---

## 2. What Godot 4.7 actually ships

The project runs the **Mobile** renderer. That choice is in
[art-direction.md](art-direction.md): Steam Deck 1280×800, long indoor
rides, calm readability. Godot’s renderer table for 4.7:

| Feature | Mobile (current) | Forward+ |
| --- | --- | --- |
| Depth / height fog | Yes | Yes |
| Volumetric fog and `FogVolume` | No | Yes |
| SSAO | No | Yes |
| SSIL, SDFGI, SSR, TAA, FSR2 | No | Yes |
| `GPUParticles3D` | Yes | Yes |
| Decals | Yes | Yes |
| Depth texture in shaders | Yes | Yes |
| Screen-space normal/roughness buffer | No | Yes |
| `AudioStreamPlayer3D` | Yes | Yes |

Godot 4.7 does **not** ship:

- A water or ocean node. The official path is a mesh plus a spatial
  shader.
- Built-in volumetric clouds. `ProceduralSkyMaterial` and
  `PhysicalSkyMaterial` draw a sky and a sun. Clouds need a sky shader,
  a mesh shader, or a third-party addon.
- A bicycle, trainer, or indoor-cycling physics model.
- Worker-thread scene-tree construction.

`PhysicalSkyMaterial` is a Preetham daylight sky. It fights the
travel-poster gradient sky. Keep `ProceduralSkyMaterial` (or the current
panorama path) unless a visual slice revises [art-direction.md](art-direction.md).

Third-party water, sky, or cloud addons are allowed only when the
licence is one [assets.md](assets.md) already accepts, the look matches
the travel-poster contract, and the addon runs on the Mobile renderer.
A photoreal ocean or HDR cloud pack is out.

---

## 3. What stays in Rust

These owners stay Godot-free. Godot keeps drawing the result.

| Concern | Owner | Why it stays |
| --- | --- | --- |
| Bike forces, grade, surface | `pp-course` | Trainer-driven 1D ride; deterministic tests |
| `Field::height`, river carve, water table | `pp-ground` | Ground authority for scatter, docks, audio proximity |
| River and lake descriptors | `pp-world-mesh` `plan_rivers` | Plain `Send` data in `PreparedWorld`; Godot builds the water `ArrayMesh` |
| Hour, weather, moon, cloud numbers | `pp-atmosphere` | Look numbers without Godot |
| Scatter, landmarks, herds, crowds | `pp-scatter`, `pp-place` | Deterministic placement |
| Chunk keep-sets | `pp-world` | Streaming policy |
| Mix curves, proximity fades, coast gate | `pp-view` `sound` | Unit tests; Godot applies the mix |
| Trainer, Bluetooth, ride-together | `pp-session`, `pp-trainer`, `pp-net` | Frame loop never waits |

Water **placement** is hydrology. Water **pixels** are a Godot shader on
the uploaded mesh. Cloud **coverage, density, wind, seed** stay in
`pp-atmosphere`. Cloud **draw** stays a Godot shader on the dome the
atmosphere node already owns.

---

## 4. System by system

### 4.1 Water

**Today.** `pp-ground` resolves river `water_y`, carves the bed, keeps
props dry, and answers `river_edge_distance_m`. `plan_rivers` emits plain
water-table or ribbon descriptors. Godot builds the visible mesh on the
budgeted upload and shades it with `river_water.gdshader`.

**Godot can take.**

- Depth-texture shoreline foam and a soft fade where water meets the
  carved bed. Mobile shaders can read `DEPTH`.
- Optional screen-space refraction is a poor fit: the look is matte, and
  Mobile has no normal/roughness buffer.
- `StandardMaterial3D` water would drop flow, foam, and the glacier-teal
  contract. Keep a shader.

**Godot cannot take.** River polylines, water-table fill, bank lips,
bridge notches, dock snaps, underwater-prop rejection. Those are
[course-lessons.md](course-lessons.md) rules on `Field`.

**Load.** Plain water descriptors stay inside `PreparedWorld`. Godot builds
the water `ArrayMesh` and binds `river_water.gdshader` during the budgeted
main-thread staging upload with the rest of the start window. A water slice
must not load the lake on the pick frame as a blocking extra pass.

**Landed.** Godot builds the water mesh from plain descriptors. `Field`
still owns the cut—and the downhill contract: water does not flow uphill,
resolved `water_y` is monotonically non-increasing downstream, a
`water_table_y` lake stays flat while inlets join at or above and outlets
leave at or below it, hills are cut (culverts only when exit ≤ entry), and
per-point bank clamp cannot be the only guard against a climbing ribbon.
`river_water.gdshader` uses Mobile `DEPTH` for shoreline bands, foam, and a
short edge fade.

### 4.2 Clouds, wisps, rainbow, sun, moon, stars

**Today.** `pp-atmosphere` owns coverage, density, wind, seed, valley
mist, and rainbow strength. `Atmosphere` in `pp-godot` paints:

- A 12.5 km raymarched cloud dome (`volumetric_cloud.gdshader`)
- Valley wisp MultiMeshes
- Sun and moon discs and halos
- A star MultiMesh
- Exponential fog on `WorldEnvironment`

The dome exists because Mobile has no volumetric fog, and because the
ride needs graphic cumulus that travel with a seeded wind.

**Godot can take.**

- Height fog, which Mobile already supports, as a valley-mist helper
  beside the current exponential fog. Exponential fog stays the distance
  haze.
- A custom **sky** shader for high cloud cover, if a visual slice finds
  the dome too heavy. That is a look change.
- `CompositorEffect` for a fullscreen pass. Mobile supports compositor
  effects. Use this only if a shader on the dome cannot hit the look.

**Godot cannot take, on the current renderer.** `FogVolume` and
Environment volumetric fog. Those need Forward+. Switching renderer is
slice **G8**, and it needs a Steam Deck frame-time bench plus a visual
pass. Do not start cloud work by flipping to Forward+.

**Load.** Atmosphere nodes are built with the world. Recreating the
cloud dome, wisps, or star MultiMesh during a course swap stays inside
the same staging upload. Shader compile on first draw must not hitch the
menu: compile or bind materials during the budgeted upload, the same way
terrain and road materials bind today.

**First slice.** Keep the dome and `pp-atmosphere` numbers. Optional
later visual slice: height fog for valley mist. Forward+ volumetric
clouds wait on **G8**.

### 4.3 Rain, snow, dust

**Today.** One `MultiMeshInstance3D` of camera-facing quads. Each
atmosphere tick rewrites every instance transform on the CPU (wrap a
volume around the rider, fall, sway, slant). The precip shader billboards
and fades.

**Godot can take.** `GPUParticles3D` with `ParticleProcessMaterial` (or a
particle shader). Mobile supports GPU particles. The CPU then sets
emitting, amount ratio, gravity, and colour from `AtmosphereState`, and
stops writing per-drop transforms.

**Keep.** Weather kind, wetness, snow cover, and when precip is visible
stay in `pp-atmosphere` / the atmosphere node. Particle **look** is
visual work.

**Load.** Create the particle nodes once under `Atmosphere` during world
upload. Do not spawn a new emitter per chunk. Course swap replaces the
world; the new atmosphere brings its own emitters.

**First slice.** **G2.** Replace the precip MultiMesh CPU loop with
`GPUParticles3D`. Match rain, snow, and desert dust. Keep `--no-hud`
shots in rain and snow.

### 4.4 Audio

**Today.** Godot already decodes Ogg/MP3, owns the Music / Ambient /
Effects buses, and plays loops and one-shots through 2D
`AudioStreamPlayer`s. `pp-view` computes levels: water proximity from
`Field`, crowd proximity, wind, freewheel, breathing. Music already
reads the next file on a worker and decodes on the main thread. Cast
captures the mixed stereo output.

**Godot can take.**

- `AudioStreamPlayer3D` for world sources: stream loop, crowd bed, crowd
  cheers, cowbell, hawk. Godot then owns distance attenuation, panning,
  and the optional distant low-pass.
- An `AudioListener3D` on the ride camera, made current, so chase,
  handlebar, drone, and helicopter hear from the active view. Cast’s
  `SubViewport` camera needs the same listener policy or TV audio stays
  on the local camera.
- `AudioStreamPolyphonic` for overlapping one-shots, if the current
  one-shot pool becomes the limit.

**Keep in `pp-view`.** Which layer is allowed, pause ducking, title vs
ride, coast gate, breathing on/off, volume sliders. 3D attenuation is
the spatial half. Game rules stay tested without Godot.

**Placement.** One stream player can follow the nearest water point each
tick (`Field::river_edge_distance_m` already exists). Crowd players sit
on streamed landmark or cue nodes and free with those chunks. Bike
layers (wind, freewheel, breath) stay 2D: they are on the rider.

**Load.** Audio nodes are cheap. Still create world emitters during
staging upload, not in a blocking burst on pick. Clip decode stays off
the hitch path: keep the music worker read; apply the same pattern to
large ambience files if a load ever shows up in a frame trace.

**Cast.** After 3D audio lands, confirm the TV mix still follows the
volume sliders and that local speakers plus TV do not invent a new echo
path. [google-cast.md](google-cast.md) stays the Cast contract.

**First slice.** **G1.** Stream and crowd as `AudioStreamPlayer3D`.
Leave bike and UI cues 2D. Keep `pp-view` tests; add a smoke check that
the 3D players exist and that `--no-sound` stays silent.

### 4.5 Asset load

**Today.** Manifest JSON plus runtime `GLTFDocument` and `Image.load`.
`.import` files stay untracked. Upload paces one cold mesh per step
(**W3**). That path exists so the library can ship as raw files and so
the editor import cache is not part of the repo.

**Godot can take.** The importer, VRAM compression, generated mesh LODs,
and `ResourceLoader.load_threaded_request` — **if** the project starts
shipping imported resources. That is a packaging change, not a look
change. It can shorten first-load decode. It does not remove the
main-thread instantiate step.

**Risk.** Importer defaults can change vertex colour, tangents, and
materials. `tune_prop_materials` and the buried-root contract in
[blender-assets.md](blender-assets.md) still apply. Export presets must
include the imported set. A failed import must still fall back to the
procedural placeholder.

**Load.** Threaded resource load is compatible with the menu staying
live. Instantiating the mesh into `staging_world` stays budgeted.
Do not switch the library to `load()` on the pick frame.

**First slice.** **G4**, after audio and particles. Spike: import one
tree and one landmark, threaded-load them, compare shots and load
timings against the current `GLTFDocument` path. Land the importer only
if shots match and course pick stays live.

### 4.6 Shaders as Godot resources

**Today.** World shaders live under
`crates/pp-godot/src/world/shaders/` and enter the process through
`include_str!`. That works in export. The Godot editor cannot hot-reload
them as `res://` shaders.

**Godot can take.** The same `.gdshader` files under `godot/` (for
example `godot/shaders/`), loaded with `load()` / `ResourceLoader`.
Look stays identical. Export include filters must ship the files.

**Load.** Shader load is small. Bind materials during staging upload.

**First slice.** **G3.** Mechanical move, same shader code, same
uniforms. Smoke plus one shot set.

### 4.7 Animation, physics, multiplayer, UI

Leave these where they are.

| Area | Keep | Reason |
| --- | --- | --- |
| Rider, ghost, bots | `pp-rider` pose + named parts | Cadence, lean, and kit swaps are ride data |
| Herds and crowds | `pp-world` poses + part transforms | Deterministic, distance-gated ticks |
| Godot physics bodies | Unused | The bike is on a centerline |
| `MultiplayerAPI` | Unused | Ride-together is `pp-net` / Steam |
| HUD and menus | `pp-view` decides, Godot paints | Strings and layout stay testable |

`Skeleton3D` / `AnimationPlayer` would be a rider-direction look change,
not an engine-adoption shortcut.

### 4.8 Renderer upgrade (optional, later)

Forward+ would unlock volumetric fog, SSAO, SSR, and TAA. Those can
help water reflections and valley mist. They also cost Deck frame time
and change the travel-poster lighting contract. SSAO is absent on
Mobile; turning it on is a visual revision of every shot.

**G8** is a spike, not a feature: Forward+ on the Deck and a 1080p TV,
same courses, `./x shots` and a 240-frame bench. Land Forward+ only if
frame time holds and Gemini accepts the look. Until then, plan water
and clouds for Mobile.

---

## 5. Slices

One concern per slice. Shared files run in order. Visual slices use
`gemini-4-neon-high`. Mechanical wiring may stay on a coding agent.

| Id | Slice | Godot takes | Stays | Load rule | Review |
| --- | --- | --- | --- | --- | --- |
| **G1** | Spatial world audio | `AudioStreamPlayer3D`, camera `AudioListener3D` | `pp-view` mix, buses, Cast volume | Emitters upload with the world | `CRATE=pp-view ./x test`, `./x smoke`, listen on a river and a crowd |
| **G2** | GPU precip | `GPUParticles3D` | `pp-atmosphere` weather | Emitters created with `Atmosphere` | Rain, snow, dust shots; smoke |
| **G3** | `res://` shaders | Godot shader resources | Shader code and uniforms | Bind during staging upload | `./x smoke`, `./x shots` |
| **G4** | Importer / threaded load spike | `ResourceLoader` threaded, optional LODs | Manifest ids, matte tune, fallbacks | Threaded decode; budgeted instantiate | Shot match vs today; pick a course while the menu stays live |
| **G5** | Water mesh & depth fade | **Done.** Godot `water.rs` `ArrayMesh` + Mobile `DEPTH` in `river_water.gdshader` | Plain `plan_rivers` descriptors, `Field` carve | Descriptors in `PreparedWorld`; budgeted Godot upload | Penguin Pass, Millbrook, Redrock, sloped-ribbon shots |
| **G6** | Valley height fog | Environment height fog | Exponential distance fog, `pp-atmosphere` | Environment builds with the world | Fog and mist shots |
| **G7** | Cloud draw experiment | Sky shader or compositor, only if needed | Dome numbers in `pp-atmosphere` | No blocking shader hitch on pick | Visual only; skip if the dome already holds |
| **G8** | Forward+ spike | Volumetric fog, optional SSAO/SSR | Mobile remains default until the spike passes | Same load path | Deck bench + Gemini shot review |

Suggested order: **G1**, **G2**, **G3**, then **G5** / **G6** as visual
passes, **G4** as a load spike, **G7** only if clouds still need work,
**G8** last.

**G1** and **G2** are the slices that retire custom playback and
custom per-drop simulation. **G5** and **G6** use Godot shading and fog
the Mobile renderer already has. **G4** is the honest answer to “Godot
needs lazy loading”: threaded resource decode plus the staging upload
the game already uses.

---

## 6. Review gate for every slice

1. Course pick keeps the title and settings live. Trainer polling and
   audio continue. A second pick cancels the first load.
2. No `Gd<T>` on a worker. No full-lap blocking upload.
3. `./x typecheck`, `./x lint`, and the tests for the crate that moved.
4. `./x smoke` after a load-path or scene-tree change.
5. `./x shots` after a visual, shader, particle, fog, or water change.
   Gemini inspects `target/shots/verify/`.
6. Matching behaviour doc updates in the same change: [sound.md](sound.md),
   [world.md](world.md), [game.md](game.md), [assets.md](assets.md),
   [art-direction.md](art-direction.md) as the slice requires.
7. Locked promises stay locked: shipped `route.json` bytes, v1
   `pp_routegen::generate` fingerprints, `chunk_seed`, `Field::height`.

---

## 7. Out of scope

- Moving bike physics into `CharacterBody3D` or `VehicleBody3D`
- Authoring courses as Godot scenes
- Replacing `pp-net` with Godot multiplayer
- Photoreal water, HDR cloud panoramas, or uncurated asset-store worlds
- Blocking loads, including a “simpler” `load()` of the whole course
- Editor-only workflow that the exported player cannot run
