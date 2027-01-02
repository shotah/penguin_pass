# Using Godot more

> **Status:** Engine pin is **4.8** (`tools/godot-version`). **G10**
> (Godot **4.8** bump) is done. **G11a** (`Trail3D` wiring) is done.
> **G11b** (`Trail3D` look) is owner-verified and closed. This map covers Godot 4.8
> Mobile features the ride still under-uses. **Agent handoffs, waves, file locks, and model
> slugs:** [godot-adoption-agents.md](godot-adoption-agents.md).
> **G5**, **G9a**, **G9c**, **G9d**, **G2a**, **G2b**, **G6a**, **G6b**,
> **G3**, **G4**, **G10**, **G11a**, **G11b**, **G13**, **G14**, **G15**,
> and **G16** are done. **G12** stays
> skipped: streamed 3D imports now exist, `rendering/textures/streaming/enabled`
> stays off, and **I7** skipped the toggle. No GPU ride showed VRAM
> pressure. The toggle stays off until a later GPU ride shows pressure.
> **G8a** bench numbers are in. Computer builds default to Forward+ with
> TAA off; Android and iOS keep Mobile. Settings → Display can turn TAA
> on. **G8b** accepted the Forward+ TAA shots. An hour-long Deck ride on
> the panel is still the owner check.
> **G9e** lake reflections are skipped. Near-rider scatter shadows are
> owner-verified and closed for every scatter kind inside about `72 m`.
> Remaining fog-range look and clear-day brightness review stay **parked**.
> **G13** keeps mesh LODs on imported scatter and landmarks after catalog
> extract; runtime `GLTFDocument` fallback generates LODs with
> `ImporterMesh.generate_lods`. Procedural terrain, road, and rider meshes
> stay unchanged. **G14** occlusion spike is done; the project setting stays
> off and chunk `ArrayOccluder3D` nodes spawn only with
> `PENGUIN_PASS_OCCLUSION=1`. **G15** adds Settings → Display **3D scale**
> (default Native at bilinear 1.0 so TAA still works). **G16** parents hidden
> `WorldStaging` during budgeted upload for pipeline warmup. Course load stays
> non-blocking: title,
> menus, settings, trainer polling, audio, and room heartbeats keep
> running while a course prepares and uploads.

This document is the adoption map for shipped Godot features Penguin Pass
can take on, and the features the engine does not ship. Penguin Pass
already uses Godot as the window, renderer, audio mixer, input layer, and
exporter. Ride physics, hydrology, world planning, mix curves, and
trainer I/O stay in Godot-free crates so they can be unit-tested without
a GPU.

Related specs that stay authoritative:

- [game.md](game.md#non-blocking-course-loading) — two-phase course load
- [world.md](world.md) — water tables, rivers, atmosphere paint
- [world-building.md](world-building.md) — crate owners and isolation
- [art-direction.md](art-direction.md) — travel-poster look, Forward+ desktop renderer
- [sound.md](sound.md) and [music.md](music.md) — mix, buses, clips
- [assets.md](assets.md) — runtime `GLTFDocument` library
- [course-lessons.md](course-lessons.md) — water-table and river lessons
- [godot-adoption-agents.md](godot-adoption-agents.md) — who runs each slice, in which wave
- [importer-migration.md](importer-migration.md) — shipping importer before G12 streaming

Look, colour, shader appearance, particle appearance, and shot judgement
are visual work (`grok-5-beta-high`). A coding slice may wire an existing
Godot node (`grok-4.7-xhigh`). Small mechanical ticks may use Composer.
See the agents doc lane table.

### Where to look

- **Shipped feature catalog:** [List of features](https://docs.godotengine.org/en/4.8/about/list_of_features.html) (stable docs currently track 4.8)
- **Mobile vs Forward+:** [Renderers](https://docs.godotengine.org/en/4.8/tutorials/rendering/renderers.html)
- **3D how-tos:** [3D tutorials](https://docs.godotengine.org/en/4.8/tutorials/3d/)
- **4.8 release:** [Godot 4.8](https://godotengine.org/releases/4.8/)
- **4.7 → 4.8 migration:** [Upgrading to 4.8](https://docs.godotengine.org/en/4.8/tutorials/migrating/upgrading_to_godot_4.8.html)
- **Engine wishlist (future work, not a game checklist):** [Priorities](https://godotengine.org/priorities/) — unfinished engine goals, not a catalog of what ships today

---

## 1. Non-negotiable load contract

Picking a course must not freeze the title, menus, settings, trainer
polling, audio, or ride-together heartbeats. That property is why world
prepare left the scene tree: a worker builds a Godot-free
`PreparedWorld`, the main thread uploads into a detached `staging_world`
under the existing frame budget, and one frame swaps the finished world
in.

Godot 4.7 and **4.8** still have no off-tree scene graph that a worker
may fill with live nodes. `Gd<T>` handles stay on the main thread.
Instantiating `MeshInstance3D`, `GPUParticles3D`, `AudioStreamPlayer3D`,
or a `PackedScene` still happens on the main thread. OpenXR Spatial
Container is XR windowing between apps. It is **not** a course streaming
or loading system. The engine features that help are:

| Godot tool | What it can do | What it cannot do |
| --- | --- | --- |
| Worker thread + `Send` bake | Plan meshes, scatter, water, kits | Touch `Gd<T>` |
| Detached `staging_world` | Upload under the frame budget, then swap | Skip the main-thread upload |
| `ResourceLoader.load_threaded_request` | Decode imported resources off the idle wait | Author the current raw glTF library, which loads through `GLTFDocument` |
| Chunk streaming (`ClosedWorld` / `EndlessWorld`) | Keep a playable window live (`ChunkPlanner` 128 m window) | Load the whole lap on the pick frame |

4.8 speeds up removing many child nodes. That helps chunk/world teardown
cost. It does not replace `ChunkPlanner` policy. Experimental texture
mip streaming in 4.8 needs imported streamed textures. I6 now writes
Texture2D Streamed sidecars for 3D/world maps. **G12** stays skipped:
the streaming toggle stays off, and **I7** skipped it. No GPU ride
showed VRAM pressure. The toggle stays off until a later GPU ride
shows pressure.

Every slice below keeps that contract. A slice that needs a blocking
`load()`, a full-lap upload on pick, or node creation on a worker is
rejected.

`Game::ready` still finishes the default closed course far enough for
frame-1 smoke. Headless `flush_course_load_sync()` stays the test path.
A player pick keeps the live menu.

---

## 2. What Godot ships (4.8 today)

Computer builds run **Forward+** with TAA off (`godot/project.godot`,
`renderer/rendering_method="forward_plus"`,
`anti_aliasing/quality/use_taa=false`). Settings → Display can turn TAA
on. Android and iOS keep **Mobile**
(`renderer/rendering_method.mobile="mobile"`). Runtime override stays
`--rendering-method mobile` or `--rendering-method forward_plus`. MSAA
2x and debanding stay on. SSAO, SSR, volumetric fog, SDFGI, and contact
shadows stay off. GDExtension uses gdext `api-4-8` against pin
4.8 (`tools/godot-version`). crates.io `godot` 0.5.6 still tops out at
`api-4-7`, so the crate is pinned to the gdext merge that enabled
`api-4-8`.

Godot’s renderer table for **Mobile vs Forward+** (4.8 docs; Forward+
is the computer default, Mobile stays on Android and iOS):

| Feature | Mobile | Forward+ (desktop default) |
| --- | --- | --- |
| Depth / height fog | Yes | Yes |
| Volumetric fog / `FogVolume` | No | Yes |
| SSAO, SSIL | No | Yes |
| SDFGI, SSR, TAA, FSR2 | No | Yes |
| `GPUParticles3D` | Yes | Yes |
| Particle trails (`GPUParticles3D`) | Yes | Yes |
| Particle SDF collision | Yes | Yes |
| `Trail3D` (world-space wake node; 4.8, all renderers) | Yes | Yes |
| Decals (8 per surface on Mobile) | Yes | Yes |
| `DEPTH` texture in shaders | Yes | Yes |
| `SCREEN_TEXTURE` in shaders | Yes | Yes |
| Screen-space normal/roughness buffer | No | Yes |
| Roughness limiter, glow, compositor effects | Yes | Yes |
| FXAA / SMAA, debanding | Yes | Yes |
| `ReflectionProbe` (8 per mesh on Mobile) | Yes | Yes |
| PCSS for Omni / Spot | Yes | Yes |
| Contact shadows | No | Yes |
| VoxelGI | No | Yes |
| Texture mip streaming (4.8, experimental) | Yes | Yes |

Godot does **not** ship:

- A water or ocean node. The official path is a mesh plus a spatial
  shader.
- Built-in volumetric clouds. `ProceduralSkyMaterial` and
  `PhysicalSkyMaterial` draw a sky and a sun. Clouds need a sky shader,
  a mesh shader, or a third-party addon.
- A bicycle, trainer, or indoor-cycling physics model.
- Worker-thread scene-tree construction.
- Hydrology: river polylines, water-table fill, bank lips, or `Field`
  carve. Those stay in Rust.

`PhysicalSkyMaterial` is a Preetham daylight sky. It fights the
travel-poster gradient sky. Keep `ProceduralSkyMaterial` (or the current
panorama path) unless a visual slice revises [art-direction.md](art-direction.md).

Third-party water, sky, or cloud addons are allowed only when the
licence is one [assets.md](assets.md) already accepts, the look matches
the travel-poster contract, and the addon runs on Forward+ and on the
Mobile renderer Android and iOS keep. A photoreal ocean or HDR cloud
pack is out.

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

**Today.** Hydrology and mesh upload match **G5**, and the wet surface shader
matches **G9a**: `pp-ground` resolves river `water_y`, carves the bed, keeps
props dry, and answers `river_edge_distance_m`. `plan_rivers` emits plain
descriptors. Godot builds the visible `ArrayMesh` and shades it with
`river_water.gdshader` (`diffuse_burley`, `specular_schlick_ggx`, roughness
**0.12–0.30**, animated procedural ripple `NORMAL_MAP`, distance-faded sun
glints, Mobile `DEPTH` shoreline bands and organic foam, calm depth-gated
`SCREEN_TEXTURE` shallow refraction with damp-bank darkening, subtle downstream
flow streaks, and sky fresnel harmonized with `ReflectionSource::SKY`). That
meets the core wet-water target in [art-direction.md](art-direction.md).
Waterfall spray emitters (**G9c**) and damp bank decals (**G9d**) are
landed. Hero-lake `ReflectionProbe` (**G9e**) stays skipped.

**Godot can take on 4.7 Mobile** (do not wait for 4.8):

- Re-enable specular on the water shader; pull `ROUGHNESS` toward the
  art-direction water band.
- Animated ripple normals in the existing spatial shader.
- Distance-faded sun glints.
- Stronger readable foam and flow if shots at 800p show the current mix
  is too quiet.
- `SCREEN_TEXTURE` refraction is available on Mobile. The travel-poster
  world stays matte; refraction is optional and must stay calm. There is
  no normal/roughness buffer on Mobile, so roughness-blurred refraction
  is a Forward+ extra.
- `GPUParticles3D` spray or mist at waterfalls and maybe shoreline
  flecks—one emitter family, not per-chunk spam.
- `Decal` for damp darkened banks (Mobile: 8 decals per surface).
- `ReflectionProbe` on a hero lake only if sky fresnel is too weak in
  review. Costly if overused.

**Godot cannot take.** River polylines, water-table fill, bank lips,
bridge notches, dock snaps, underwater-prop rejection. Those are
[course-lessons.md](course-lessons.md) rules on `Field`.

**Load.** Plain water descriptors stay inside `PreparedWorld`. Godot builds
the water `ArrayMesh` and binds `river_water.gdshader` during the budgeted
main-thread staging upload with the rest of the start window. A water slice
must not load the lake on the pick frame as a blocking extra pass.

**Landed (G5, G9a).** Godot builds the water mesh from plain descriptors.
`Field` still owns the cut and the downhill contract. `river_water.gdshader`
now uses `specular_schlick_ggx`, roughness `0.12–0.30`, animated ripple
`NORMAL_MAP`, distance-faded sun glints, calm depth-gated `SCREEN_TEXTURE`
shallow refraction with damp shoreline darkening, and Mobile `DEPTH` colour
bands, organic shoreline foam, flow streaks, and edge fade. **G9c** and **G9d**
landed on top of that shader. **G9e** stays skipped.

**Next water slices.** None required; **G9e** stays skipped unless fresnel
review reopens. Owner **`grok-5-beta-high`** for any reopen.
Training first: water must stay readable beside power, grade, and the road on
an hour-long effort.

### 4.2 Clouds, wisps, rainbow, sun, moon, stars

**Today.** `pp-atmosphere` owns coverage, density, wind, seed, valley
mist, and rainbow strength. `Atmosphere` in `pp-godot` paints:

- A 12.5 km raymarched cloud dome (`volumetric_cloud.gdshader`)
- Valley wisp MultiMeshes
- Sun and moon discs and halos
- A star MultiMesh
- Exponential fog on `WorldEnvironment`
- Glow / bloom on the environment

The dome exists because Mobile has no volumetric fog, and because the
ride needs graphic cumulus that travel with a seeded wind.

**Godot can take.**

- Height fog, which Mobile already supports, as a valley-mist helper
  beside the current exponential fog. Exponential fog stays the distance
  haze. **G6a** / **G6b** wired this. Further fog-range look and
  clear-day brightness review stay parked until after **G11**.
- A custom **sky** shader for high cloud cover, if a visual slice finds
  the dome too heavy. That is a look change.
- `CompositorEffect` for a fullscreen pass. Mobile supports compositor
  effects. Use this only if a shader on the dome cannot hit the look.

**Godot cannot take, on the current renderer.** `FogVolume` and
Environment volumetric fog. Those need Forward+. Switching renderer is
slices **G8a** / **G8b**, and they need a Steam Deck frame-time bench plus
a visual pass. Do not start cloud work by flipping to Forward+.

**Load.** Atmosphere nodes are built with the world. Recreating the
cloud dome, wisps, or star MultiMesh during a course swap stays inside
the same staging upload. Shader compile on first draw must not hitch the
menu: compile or bind materials during the budgeted upload, the same way
terrain and road materials bind today.

**First slice.** Keep the dome and `pp-atmosphere` numbers. Height fog
is wired. Further weather look stays parked until after **G11**. Forward+
volumetric clouds wait on **G8a** / **G8b**.

### 4.3 Rain, snow, dust

**Today.** **G2a** replaced the CPU `MultiMeshInstance3D` drop loop with a
`GPUParticles3D` family under `Atmosphere` (`PrecipRain`, `PrecipSnow`,
`PrecipDust`), and **G2b** inspected and refined the particle look. Each
emitter configures its ceiling or upwind box slab, locked `QuadMesh` aspect
ratio, uniform scalar scale, and `pre_process_time` once on creation; the CPU
updates emitting, intensity-scaled `amount_ratio`, tint, position, and
visibility from `AtmosphereState`. Local coordinates keep the volume on the
rider, and `precip.gdshader` billboards each drop with gentle snow/dust sway,
distance fade, and `INSTANCE_CUSTOM.y` birth/death fade.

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

**Landed (G2a, G2b).** Rain, snow, and desert dust emit from `GPUParticles3D`
created with the world. Weather kind, wetness, snow cover, and the
`intensity > 0.04` visibility gate stay on `pp-atmosphere` /
`shown_precip`. **G2b** revised ceiling/upwind slab emission, uniform `QuadMesh`
aspect ratios, shader-driven snow/dust sway (avoiding turbulence velocity
damping), sunlit desert dust visibility, and `INSTANCE_CUSTOM.y` life fades,
and verified rain, snow, desert dust, HUD-on, and default clear shots.

**First slice.** **G2a** wires `GPUParticles3D`; **G2b** inspects and
revises precip look if needed. Match rain, snow, and desert dust. Keep
`--no-hud` shots in rain and snow.

### 4.4 Audio

**Today.** Godot already decodes Ogg/MP3, owns the Music / Ambient /
Effects buses, and plays loops and one-shots. **G1** wired
`AudioStreamPlayer3D` for the stream loop, crowd bed, crowd cheers, and
cowbell, plus an `AudioListener3D` on the ride camera. Bike layers and UI
cues stay 2D. `pp-view` computes levels: water proximity from
`Field`, crowd proximity, wind, freewheel, breathing. Music already
reads the next file on a worker and decodes on the main thread. Cast
captures the mixed stereo output. A person still needs to hear a river
and a crowd on a ride.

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

**Landed (G1).** Stream, crowd, and cowbell play as `AudioStreamPlayer3D`.
Bike and UI cues stay 2D. `pp-view` mix tests stay. `--no-sound` stays
silent. Owner listen on a river and a crowd is confirmed.

### 4.5 Asset load

**Today.** Manifest JSON plus runtime `GLTFDocument` and `Image.load`.
`.import` files stay untracked. Upload paces one cold mesh per step
(**W3**). That path exists so the library can ship as raw files and so
the editor import cache is not part of the repo.

**Godot can take.** The importer, VRAM compression, generated mesh LODs,
`ResourceLoader.load_threaded_request`, and **4.8** experimental texture
mip streaming — **if** the project starts shipping imported resources.
Streaming needs streamed imports. I6 writes those 3D/world `.stex`
imports. **G12** stays skipped while
`rendering/textures/streaming/enabled` stays off. **I7** skipped the
toggle. 4.8 **ASTC 6×6** is packaging/import, after a shipping importer.
None of that removes the main-thread instantiate step.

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

**G12 skipped.** I6 imports 3D/world maps as Texture2D Streamed
(`importer="streamed_texture_2d"`, `StreamedTexture2D`, `.stex`). UI/2D
stays regular Texture2D. Export still converts the stage copy through
the same helper. Godot 4.8 names the toggle
`rendering/textures/streaming/enabled` (default off). Leave that setting
unset. Streamed 3D imports now exist; the toggle stays off. **I7**
skipped the toggle: no GPU ride showed VRAM pressure. The toggle stays
off until a later GPU ride shows pressure. Catalog treats
`importer="streamed_texture_2d"` as a ready texture import and binds
`StreamedTexture2D` as `Texture2D`. A missing streamed sidecar still
falls back to `Image.load`. Fallback and course pick stay live. Headless
dummy rendering reports texture memory as zero, so this skip does not
rest on a VRAM reading. The conversion plan is
[importer-migration.md](importer-migration.md).

**Landed (G13).** Imported scatter and landmark meshes keep Godot LODs
after catalog extract from shipped scene imports.
`tools/import-assets.sh` pins `meshes/generate_lods=true` on scene
sidecars. When the runtime `GLTFDocument` path still loads a mesh without
LODs, `ImporterMesh.generate_lods` builds them on the main-thread load
path (default mesh LOD threshold unchanged). Procedural terrain, road, and
rider meshes are unchanged.

### 4.6 Shaders as Godot resources

**Today.** **G3** moved world shaders to [`godot/shaders/`](../godot/shaders/).
`pp-godot` loads them with `load()` from `res://shaders/*.gdshader` and
binds materials during staging upload. Shader code and uniforms stay the
same. Rider, HUD, and fish shaders stay on `include_str!`. Export include
filters ship `shaders/*`.

**Load.** Shader load is small. Bind materials during staging upload.

**Landed (G3).** World shaders live under `godot/shaders/` and load as
`res://` resources. Look slices that still need shader edits use that
path.

### 4.7 Animation, physics, multiplayer, UI, powerup FX

Leave these where they are unless a slice says otherwise.

| Area | Keep | Reason |
| --- | --- | --- |
| Rider, ghost, bots | `pp-rider` pose + named parts | Cadence, lean, and kit swaps are ride data |
| Herds and crowds | `pp-world` poses + part transforms | Deterministic, distance-gated ticks |
| Godot physics bodies | Unused | The bike is on a centerline |
| `MultiplayerAPI` | Unused on purpose | Ride-together is `pp-net` / Steam |
| `CharacterBody3D`, `GridMap`, CSG | Unused on purpose | Not this product |
| HUD and menus | `pp-view` decides, Godot paints | Strings and layout stay testable |

**Powerup trails.** Arcade powerup FX in `rider.rs` are body-anchored
meshes on shoulders, hips, back, and dropouts. Keep those ribbons.
**`Trail3D`** (4.8) records world-space motion behind the bike—a better
fit for a wake on the road (Burst / Aero). **G11a** wired those nodes;
**G11b** owns look. Arcade stays optional; trails must not hide the road.

`Skeleton3D` / `AnimationPlayer` would be a rider-direction look change,
not an engine-adoption shortcut. 4.8 theme sounds on Control nodes are
optional menu juice only; ride UI audio already lives in Rust.

### 4.8 Renderer upgrade

Godot 4 ships three renderers. Computer builds default to **Forward+**
with TAA off (`renderer/rendering_method="forward_plus"`,
`anti_aliasing/quality/use_taa=false`). Settings → Display can turn TAA
on. Android and iOS keep **Mobile**
(`renderer/rendering_method.mobile="mobile"`). **Compatibility** is
OpenGL and is out of scope. Runtime override stays
`--rendering-method mobile` or `--rendering-method forward_plus`.

Forward+ unlocks features Mobile does not have: volumetric fog, SSAO,
SSIL, SSR, SDFGI, TAA, FSR2, contact shadows, VoxelGI, a
normal/roughness buffer, and more decals / reflection probes. TAA is
available on Forward+ and off by default. SSAO, SSR, volumetric fog,
SDFGI, and contact shadows stay off. TAA is Forward+ only; Mobile
ignores it. Godot itself marks Forward+ as desktop-first and poorly
optimized for mobile / handheld class hardware, which is why Android
and iOS keep Mobile.

**G8 history (bench, then owner default):**

1. **G8a** benched Mobile vs Forward+ on this Steam Deck with a launch
   override (`--rendering-method forward_plus`) while the project
   default was still Mobile. First pass measured renderer cost only.
   Second pass turned on TAA. Capture shots were for later look review.
   Grok did not judge PNGs.
2. The owner rides the Deck on Forward+ and on Mobile. Hour-long
   readability and frame time both have to hold.
3. **G8b** inspects the Forward+ shots. Owner direction landed
   Forward+ as the computer default. TAA stays available and is now off
   unless the rider turns it on. Android and iOS keep Mobile. Look work
   still does not start by turning on extra Forward+ features.

Water, clouds, fog, and trails stay on the current shaders until a look
slice revises them. Do not start look work by enabling SSAO, SSR,
volumetric fog, SDFGI, or contact shadows.

**G8a numbers (Steam Deck, docked 2560×1080 @ 144 Hz HDMI, Radeon 890M,
Godot 4.8 pin, debug library, 1280×800 `shot.gd --bench --frames 240`,
Penguin Pass chase at 1200 m).** Forward+ was launched with
`--rendering-method forward_plus`. At bench time `godot/project.godot`
was still `renderer/rendering_method="mobile"`. First pass kept the
current environment (no SSAO, SSR, volumetric fog, or TAA). Baseline
Forward+ sat close to Mobile, so a second pass turned on TAA only.
Project `use_taa` does not reach `shot.gd`'s SubViewport, so that pass
used a scratch bench that set `SubViewport.use_taa`. Shot and Cast
SubViewports now set `use_taa` when the current renderer is Forward+.
`--disable-vsync` is the GPU-cost pair; project vsync stayed on for the
ride-feel pair. The owner Deck ride and **G8b** look review stay open.

| Pass | min ms | avg ms | p95 ms | max ms |
| --- | --- | --- | --- | --- |
| Mobile, vsync off | 11.56 | 14.29 | 20.93 | 49.58 |
| Forward+ baseline, vsync off | 11.84 | 14.88 | 22.60 | 51.05 |
| Forward+ TAA, vsync off | 11.76 | 16.36 | 23.87 | 51.21 |
| Mobile, vsync on | 10.39 | 12.61 | 15.77 | 47.64 |
| Forward+ baseline, vsync on | 10.49 | 13.88 | 22.58 | 47.73 |

Earlier vsync-off repeats sat in the same band (Mobile avg 13.41–15.00,
Forward+ avg 14.73–15.33). A first TAA SubViewport run averaged 13.74 ms;
the later 16.36 ms run is the one in the table. Compare shots for later
look review: `target/shots/g8a-forward/mobile/` and
`target/shots/g8a-forward/forward-plus/` (`millbrook-ride`,
`gravel-ride`, `gravel-title`, `desert-ride`, plus the Penguin Pass
bench chase). Bench logs: `target/shots/g8a-forward/logs/`. Next the
owner rides the Deck panel on Mobile and on Forward+ for an hour-long
effort. **G8b** inspects the PNGs. Computer default is now Forward+
with TAA off; Android and iOS keep Mobile.

**G14 (occlusion).** Spike done. `rendering/occlusion_culling/use_occlusion_culling`
stays off in `godot/project.godot`. Penguin Pass chase bench was slower
with occlusion on (avg 11.36→12.98 ms; repeat 11.11→12.00 ms). Chunk
`ArrayOccluder3D` nodes upload only when `PENGUIN_PASS_OCCLUSION=1`. The
road, rider, and start-window furniture ignore occlusion culling so the
training read stays stable.

**G15 (3D scale / FSR).** Settings → Display → **3D scale**. Default
**Native** (bilinear 1.0) keeps full 3D resolution so Forward+ TAA still
works. Other presets: Ultra Quality 0.77, Quality 0.67, Balanced 0.59,
Performance 0.5. Forward+ uses FSR 2.2; Mobile uses bilinear. The HUD
stays native. Cast copies the ride viewport scale.

**G16 (pipeline warmup).** During budgeted upload, hidden `WorldStaging`
enters the tree under `Game` so Surface and particle pipelines compile off
the title hitch path. Hidden warmup copies cover rain, snow, dust,
waterfall spray, and a tunnel lantern. Cancel unparents in-tree staging
before `free()`. Closed-loop `ClosedSceneryMeta` builds on the load
worker. Compatibility renderer is out of scope. Shader baker stays off.

### Under-used shipped features

Already in use: `WorldEnvironment`, exponential fog, glow/bloom,
`ProceduralSkyMaterial`, directional sun/moon, `SpotLight3D` headlight,
tunnel `OmniLight3D`, `MultiMeshInstance3D` scatter/wisps/stars,
`GPUParticles3D` precip, **visibility ranges** on scatter
(`set_visibility_range_end`), custom spatial shaders, Mobile `DEPTH` on
water, 2D `AudioStreamPlayer`.

Not found in `pp-godot` today: hero-lake `ReflectionProbe` (**G9e**
skipped), compositor wiring, debanding toggle review. `AudioStreamPlayer3D`
and camera `AudioListener3D` landed with **G1**. Precip `GPUParticles3D`
landed with **G2a**; waterfall spray with **G9c**. Damp bank `Decal` with
**G9d**. Height fog with **G6a** / **G6b**. `Trail3D` road wakes with
**G11a** / **G11b**. Mesh LOD on imported props with **G13**. Viewport 3D
scale / FSR with **G15**. Staging pipeline warmup with **G16**.

| Feature | Mobile? | Used today? | Ride value (training first) | Slice |
| --- | --- | --- | --- | --- |
| Water specular / `NORMAL_MAP` / glints | Yes | Yes (`river_water.gdshader`) | Wet readable water without hiding grade/road | **G9a** (Done) |
| `SCREEN_TEXTURE` refraction (calm) | Yes | Yes (`river_water.gdshader`, depth-gated) | Shallow depth & wet-bank cue; stays calm | **G9a** (Done) |
| `GPUParticles3D` (precip, spray) | Yes | Yes (**G2a** / **G2b**, **G9c**) | Less CPU; mist at falls | Done |
| `Decal` (damp banks) | Yes (8/surface) | Yes (**G9d**) | Bank read at speed | Done |
| `ReflectionProbe` | Yes (8/mesh) | No | Hero lake only if fresnel weak | **G9e** skipped |
| `AudioStreamPlayer3D` | Yes | Stream, crowd, cowbell | Stream and crowd locate without clutter | **G1** |
| Height fog | Yes | Yes (**G6a** / **G6b**) | Valley mist beside exponential haze | Done; further look parked until after **G11** |
| Compositor / debanding | Yes | Partial (glow) | Polish; verify Mobile cost | **G7** / review |
| GPUParticles3D particle trails | Yes | No | Particle VFX if needed | Visual only |
| `Trail3D` | Yes (4.8) | Yes (**G11a** / **G11b** Done) | Optional arcade wake on road | Done |
| Texture mip streaming | Yes (4.8 exp.) | No | VRAM after importer | **G12** skipped; **I7** skipped; streamed 3D imports exist, toggle off |
| Visibility ranges | Yes | Yes on scatter | LOD-style drop for distant props | Keep |
| Mesh LOD (imported props) | Yes | Yes (**G13**) | Cheaper distant scatter/landmarks | Done |
| Occlusion culling | Yes | Evaluated; project off (**G14**) | Chase bench slower on; env opt-in occluders | Done (off) |
| Viewport 3D scale / FSR2 | Forward+ | Yes (**G15**); default Native | Deck perf without losing HUD/TAA default | Done |
| Staging pipeline warmup | Yes | Yes (**G16**) | Compile shaders/particles during upload | Done |
| XR / OpenXR Spatial Container | N/A | No | XR multi-app windowing, not course load | Out of scope |

---

## 5. Slices

One concern per slice. Shared files run in order. **Waves, file locks, and
paste-ready briefs:** [godot-adoption-agents.md](godot-adoption-agents.md).

| Id | Slice | Owner | Godot takes | Stays | Load rule | Review |
| --- | --- | --- | --- | --- | --- | --- |
| **G1** | Spatial world audio | Grok 4.7 XH (**Done**; owner listen confirmed) | `AudioStreamPlayer3D`, camera `AudioListener3D` | `pp-view` mix, buses, Cast volume | Emitters upload with the world | `CRATE=pp-view ./x test`, `./x smoke`; owner listens river + crowd |
| **G2a** | GPU precip wiring | Grok 4.7 XH (**Done**) | `GPUParticles3D` | `pp-atmosphere` weather | Emitters created with `Atmosphere` | Rain/snow/dust shots; smoke; Coding worker does not judge PNGs |
| **G2b** | Precip look | Visual worker (**Done**) | Ceiling/upwind slab fill, locked `QuadMesh` aspect ratios, shader sway + `INSTANCE_CUSTOM.y` life fade, sunlit desert dust | G2a wiring & `pp-atmosphere` numbers | Same | Rain, snow, desert dust (`--no-hud`), HUD-on rain/snow, and `./x shots` PNGs inspected |
| **G3** | `res://` shaders | Grok 4.7 XH (**Done**) | Godot shader resources under `godot/shaders/` | Shader code and uniforms | Bind during staging upload | `./x smoke`, `./x shots` after look slices on old paths |
| **G4** | Importer / threaded load spike | Grok 4.7 XH (**Done**; keep `GLTFDocument` default) | `ResourceLoader` threaded, optional LODs | Manifest ids, matte tune, fallbacks | Threaded decode; budgeted instantiate | Shot match vs today; pick stays live |
| **G5** | Water mesh & depth fade | — (**Done**) | Godot `water.rs` `ArrayMesh` + Mobile `DEPTH` in `river_water.gdshader` | Plain `plan_rivers` descriptors, `Field` carve | Descriptors in `PreparedWorld`; budgeted Godot upload | Built-in water courses + sloped ribbon |
| **G6a** | Height fog wiring | Grok 4.7 XH (**Done**) | Environment height fog | Exponential fog, `pp-atmosphere` | Environment builds with the world | Fog shots; Coding worker does not judge PNGs |
| **G6b** | Height fog look | Visual worker (**Done**; further fog/sunny look parked) | Mist read at ride speed | G6a toggles | Same | Visual review inspected shots |
| **G7** | Cloud draw experiment | Visual worker (**Skipped**; dome holds) | Sky shader or compositor, only if needed | Dome numbers in `pp-atmosphere` | No blocking shader hitch on pick | Skip if dome holds |
| **G8a** | Forward+ bench | Grok 4.7 XH (**bench captured**; owner Deck ride still open) | Renderer spike | Computer default is Forward+ with TAA off; Android/iOS keep Mobile | Same load path | Frame-time numbers in §4.8; owner rides; Coding worker does not judge PNGs |
| **G8b** | Forward+ look review | Visual worker (**Accepted** Forward+ TAA shots) | Lighting contract | G8a spike; TAA on, extra Forward+ features off | Same | Visual review inspected shots |
| **G9a** | Water shader wet look | Visual worker (**Done**) | Specular, ripples, glints, calm depth-gated refraction | Hydrology; **G5** mesh | Same budgeted upload | `./x typecheck`, `./x lint`, `./x smoke`; `./x shots` + creek, lake, waterfall tours inspected (`water.rs` contract updated; `pp-godot` has `test = false`) |
| **G9c** | Waterfall spray / shoreline flecks | Visual worker (**Done**) | `GPUParticles3D` look | One emitter family | After **G9a** | Shots; optional skip if shader enough |
| **G9d** | Damp bank decals | Visual worker (**Done**) | `Decal` (≤ 8/surface) | After **G9a** | Same | Optional; skip if banks read |
| **G9e** | Hero-lake reflection probe | Visual worker (**Skipped**; owner: not a priority) | `ReflectionProbe` | After **G9a** | Same | Skip; scatter shadows first |
| **G10** | Godot 4.8 bump spike | Grok 4.7 XH (**Done**) | Pin, fetch, `godot` crate API bump, migration | No look change | Same load contract; **exclusive wave** | `./x smoke`; GDExtension shadowing |
| **G11a** | `Trail3D` wiring | Grok 4.7 XH (**Done**) | Trail nodes after **G10** | Body-anchored ribbons in `rider.rs` | One trail policy | Smoke |
| **G11b** | `Trail3D` look | Visual worker (**Done**; owner verified) | Colour, width, lifetime, shader (`render_priority` above road) | G11a wiring | Arcade optional | Road stays readable |
| **G12** | Texture streaming | Grok 4.7 XH (**Skipped**; **I7** skipped, streamed 3D imports exist, toggle off) | 4.8 experimental mip streaming | After I6 streamed maps | Streamed imports only | Skip: no GPU ride showed VRAM pressure |
| **G13** | Mesh LOD | Grok 4.7 XH (**Done**) | Import + runtime `generate_lods` on catalog meshes | Procedural terrain/road/rider unchanged | Same budgeted upload | Importer pin + fallback path |
| **G14** | Occlusion culling spike | Grok 4.7 XH (**Done**; project setting off) | Optional chunk `ArrayOccluder3D` | Road, rider, start furniture ignore cull | Opt-in via env | Chase bench slower on; leave off |
| **G15** | 3D scale / FSR | Grok 4.7 XH (**Done**) | Settings → Display presets | HUD native; Cast matches ride scale | `Game::ready` + menu apply | Default Native for TAA |
| **G16** | Pipeline warmup | Grok 4.7 XH (**Done**) | Hidden `WorldStaging` in-tree during upload | Closed scenery meta on worker | Cancel unparents staging | Precip/spray/lantern warmup copies |

Suggested order now: importer shot-match stays with the importer
coordinator. **G12** stays skipped. **I7** skipped the streaming toggle:
no GPU ride showed VRAM pressure. Streamed 3D imports already exist.
The toggle stays off until a later GPU ride shows pressure. **G9e**
stays skipped. **G13**–**G16** are done: imported mesh LODs, occlusion
left off after the spike, Display **3D scale** (default Native), and
in-tree `WorldStaging` pipeline warmup during upload.
Near-rider scatter shadows are owner-verified and closed for every
scatter kind (about `72 m`, two sun splits). Landmark kit meshes cast.
The road, water, and horizon peaks stay shadowless.
Remaining fog-range look and clear-day brightness review stay parked.

**G1** and **G2a** retire custom playback and custom per-drop simulation.
**G5** landed mesh and DEPTH shading; **G9a**, **G9c**, and **G9d** close
the art-direction water gap (**G9e** skipped). **G4** is the honest answer
to “Godot needs lazy loading”: threaded resource decode plus the staging
upload the game already uses. **G10** unlocks **G11** (`Trail3D`).
**G13**–**G16** land Deck-oriented engine knobs without breaking the load
contract. **G12** stays skipped: streamed 3D imports exist, **I7** skipped
the toggle, and the streaming toggle stays off until a later GPU ride
shows VRAM pressure.

---

## 6. Review gate for every slice

1. Course pick keeps the title and settings live. Trainer polling and
   audio continue. A second pick cancels the first load.
2. No `Gd<T>` on a worker. No full-lap blocking upload.
3. `./x typecheck`, `./x lint`, and the tests for the crate that moved.
   The slice owner runs these (coding lanes: **Grok 4.7** or **Composer**;
   look lanes: **Grok 5**).
4. `./x smoke` after a load-path or scene-tree change. The coding slice owner runs this.
5. After a visual, shader, particle, fog, or water change, run `./x shots`
   (or named `course-shots`) and judge `target/shots/verify/`. **Grok 5** on a
   look slice does both; a coding slice captures first, then **Grok 5** inspects.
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
- OpenXR Spatial Container and other XR multi-app windowing (not course
  streaming or chunk loading)
- Hydrology and water-table fill in Godot nodes
- Further fog-range look, pea-soup mist review, and clear-day brightness
  passes. Those stay wanted; they are not the current adoption work.