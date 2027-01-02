# World-building architecture and biome kit proposal

> **Status:** Crate extraction X1–X7, closeout L1–L9, data slices W1–W3, **N1**
> (`pp-atmosphere`), **N2** (closed streaming for every closed course), and **N4**
> (generator card; route packs own authored picker cards) have landed. Landmark
> kits are kit-only; `pp-view` no longer re-exports ground or scatter. World
> shaders live under `godot/shaders/` and load with `include_str!`. File
> splits **N8–N11** have landed. **N6** (jungle kit) has landed. Open world
> work is **N3**, **N5**, and **N7** finishing. See Section 14. Landed slices keep
> their X / L / W / C labels in history tables; use the slice map when translating
> old W / L ids. Jungle kit detail lives in
> [jungle-kit.md](courses/jungle-kit.md). Shipped routes, v1 `pp_routegen::generate`
> fingerprints, and `chunk_seed` stay locked.

For a short overview of the current pipeline, see
[world-pipeline.md](world-pipeline.md). This document is the world-stack map, the change-isolation rules, and the
closeout plan. Course-pack registration stays in
[course-isolation.md](course-isolation.md). Agent file locks for that
migration stay in [course-isolation-agents.md](course-isolation-agents.md).

A biome tweak, a landmark layout, or a hydrology fix should land in one
owner. Godot draws the result. A new course or mesh must not edit engine
crates when the kit and theme already know the id.

Related specs that remain authoritative:

- [art-direction.md](art-direction.md) — Stylized Graphic Travel-Poster style,
  palettes, and review gate
- [blender-assets.md](blender-assets.md) — Blender-to-Godot glTF, buried-root,
  normal-winding, and shared-texture rules
- [course-design.md](course-design.md) — geometry, physics-coupling, pacing,
  and `./x course-check` review gate
- [course-lessons.md](course-lessons.md) — living retrospective of course bugs
  and fixes
- [world.md](world.md) and [world-chunks.md](world-chunks.md) — heightfield,
  chunk planner, scatter, and atmosphere behaviour
- [game.md](game.md#non-blocking-course-loading) — two-phase non-blocking
  course loading
- [godot-adoption.md](godot-adoption.md) — plan to take on more Godot 4.7 and
  4.8 features the Mobile ride can use, without blocking course load
- [godot-adoption-agents.md](godot-adoption-agents.md) — who runs each adoption
  slice, waves, and exclusive file locks
- [earth-shaping.md](earth-shaping.md) — plan for one Field height stack,
  cuts, fills, holes, and protected corridors
- [course-isolation.md](course-isolation.md) — course-pack registration
  (C1–C10)
- [assets.md](assets.md) — packs, licences, kit JSON note
- [AGENTS.md](../AGENTS.md) — crate owners and the module-layout rule.

### Slice ID map

World feature work uses one sequential list **N1**, **N2**, … (open or done).
Course-isolation **C** numbers stay in [course-isolation.md](course-isolation.md);
this map does not rename them. Landed extraction **X1–X7**, closeout **L1–L9**,
and data slices **W1–W3** keep their historical ids in Sections 2 and 11.4.

| New id | Concern | Old id | Status |
| --- | --- | --- | --- |
| **N1** | Extract `pp-atmosphere` (hour, weather, moon, look numbers) | — | **Done** |
| **N2** | Closed streaming for every closed course; backdrop stays loaded | W5 | **Done** |
| **N3** | Endless solitary cruise: background `Field`, theme, horizon | W6 | Open |
| **N4** | Generator card; route packs own authored picker cards | W4 | **Done** |
| **N5** | Endless landmarks and climb cues (solitary) | W7 | Open |
| **N6** | Jungle kit spin-off — [jungle-kit.md](courses/jungle-kit.md) | W8 | **Done** |
| **N7** | Next flagship course | W9 | First pass landed; finishing remains |
| **N8** | Split `pp-ground` `heightfield.rs` | L10 | **Done** |
| **N9** | Split `pp-world-mesh` `bake.rs` | — | **Done** |
| **N10** | Split `pp-godot` `game.rs` | — | **Done** |
| **N11** | Split `pp-session` `session.rs` | — | **Done** |

---

## 1. Current world stack

```text
route.json / pp-routegen
  │
  ▼
pp-course     parse, reverse, physics, lint
  │
  ▼
pp-theme      theme JSON, climate, horizon, water, audio, landmarks
pp-atmosphere hour, weather, moon, look numbers
pp-ground     Field::height, RoadIndex, GroundPlan, hydro, gallery, branch
pp-world      ChunkPlanner, chunk_seed
pp-scatter    plan_chunk, VistaWindow
pp-place      place_landmarks, kits, landmark_layout, herds, crowds, cues
pp-world-mesh bake, road runs, rivers, bridges, horizon, PreparedWorld
  │
  ▼
pp-godot      loader / upload / stream, Catalog, kit spawn, shader bind
pp-view       HUD, menus, camera, sound mix
pp-session    ride tick, catalog, settings
```

| Layer | Owner now | What it does |
| --- | --- | --- |
| Route and physics | `pp-course` | Parses `route.json`, integrates the centerline, reverses directional fields, runs `./x course-check`. |
| Theme JSON | `pp-theme`, `godot/themes/` | Parse, defaults, validation. `Theme.landmarks` is the auto-placement table. Godot `theme.rs` only reads the file. |
| Ground | `pp-ground` | `Field::height`, relief, road index, hydro, gallery, village pads, branch roads, `GroundPlan`. |
| Chunks | `pp-world`, Godot `world/stream.rs` | 128 m `ChunkPlanner`. Closed courses use `ClosedWorld` (start window + backdrop, then tick streaming). Endless uses `EndlessWorld`. Settings `view_distance_m` drives near radius and lookahead on both modes (`PlannerConfig::from_view_distance_m`). |
| Scatter | `pp-scatter`, Godot `world/scenery.rs` | Deterministic chunk instances. Godot uploads MultiMesh. |
| Landmarks and life | `pp-place`, `godot/kits/`, Godot `world/landmarks/` | Placement from `Theme.landmarks` and pinned route ids. Layout is kit `props` plus `ops`. Godot loads `res://kits` and executes ops. |
| Mesh bake | `pp-world-mesh`, Godot `loader.rs` / `upload.rs` | Godot-free `PreparedWorld`. Godot uploads under the frame budget. |
| Atmosphere | `pp-atmosphere`, Godot `world/atmosphere.rs` | Hour, weather, moon, and look numbers. Production and missing-file paths read `Theme` JSON (`Theme::builtin` when the file is absent). Godot paints. |
| Screens and mix | `pp-view`, Godot painters | HUD, menus, camera numbers, sound mix. Theme JSON on screens comes from `pp-theme`; no ground re-exports on `pp-view`. |

`godot/kits/<id>.json` is the landmark layout. A kit names manifest mesh
ids, local poses, and optional ops (fence, wall, road, sidewalk, herd,
crowd, gondola, river snap). Adding a layout that uses existing ops does
not edit `pp-godot`.

---

## 2. What landed

| Slice | Result |
| --- | --- |
| **X1 `pp-theme`** | Theme parse and `Relief` data left `pp-view`. Screens depend on `pp-theme`; legacy `pp-view` re-export modules are gone. |
| **X2 `pp-ground`** | Relief, `RoadIndex`, `Field`, branch roads, `GroundPlan`. `pp-world` no longer depends on `pp-view`. |
| **X3 `Field` modules** | `pp-ground` is split into height, hydro, gallery, village, zones, branch, corridor, roadbed, relief. |
| **X4 `pp-scatter` / `pp-place`** | Scatter and landmark/crowd/herd/cue placement left `pp-view` and `pp-world`. |
| **X5 `pp-world-mesh`** | Godot-free bake. Godot `world/bake.rs` re-exports and applies landmark pads. |
| **X6 kits** | `world/landmarks.rs` became `world/landmarks/`. `kinds_for` and `LandmarkKind` are gone. Layouts moved to `godot/kits/`. |
| **X7 docs** | `AGENTS.md`, `world.md`, and `assets.md` name the new owners. |
| **W1 / C4** | Theme JSON carries `label`, `climate`, `ground_style`, `horizon`, `water`, `audio`, `lint`, `atmosphere`, `landmarks`. |
| **W2 / C5 / C8** | Horizon, ground style, crowds, ambience, labels, lint caps, and auto-landmarks read `Theme` fields. |
| **C7** | Penguin Pass terrain fallbacks are deleted. The shipped route pins `village` and `hut`. |
| **W3** | Godot upload paces uncached Catalog glTF loads (one cold mesh per upload step). |
| **N1** | `pp-atmosphere` owns hour, weather, moon, and look numbers; Godot paints unchanged. |
| **N2** | Every closed course uses `ClosedWorld` and `ChunkPlanner`. Install uploads a short start window and start-window roads; backdrop, bridges, landmarks, and later chunks stream on ticks. Backdrop stays for the lap. `Field::height` stays authoritative. |
| **N4** | Default catalog has one **Random closed loop** card (`CourseChoice::catalog_generator`). New generator rides use `generate_organic`. v1 `generate` stays for saved seeds. Authored route packs own picker cards via pack metadata. |

Startup also stopped waiting on the generated course catalog:
`register_routes` skips default pack ids without building every preset
route on the ready path.

Asset manifests live under `godot/assets/manifests/`. Course packs live under
`courses/<id>/` (generators) and `godot/routes/<id>/` (shipped `route.json`).

---

## 3. What already works and should stay

1. **Single `Field::height`.** Exact roadbed near the corridor, baked relief
   outside 192 m, O(1) zone weights. Crates that evaluate height on the load
   path keep `opt-level = 3` in dev.
2. **Off-thread bake, budgeted upload, `staging_world` swap.** Closed courses
   prime a start window and backdrop, then stream the lap (**N2**). Endless
   `Field` samples cover the rider window plus slack, so `EndlessWorld::tick`
   does not rebuild the field on every title frame.
3. **`chunk_seed`, planner hysteresis, scatter checksum gates.**
4. **Declarative `route.json`.** Zones, landmarks, rivers, water table,
   galleries, crossings, surfaces, named segments, branch roads, horizon
   bearing.
5. **Travel-poster kit and matte shaders.**
6. **`./x course-check`, `./x course-shots`, `./x shots`, `./x smoke`.**
7. **Living-world primitives.** Crowd climate, herds, climb cues, river audio.
8. **Kit spawn.** `KitLibrary` indexes `godot/kits/*.json` by id and alias.
   Unknown ids spawn an empty landmark root.

---

## 4. Change-isolation rules

### 4.1 One owner per job

| Job | Owner | Godot painter |
| --- | --- | --- |
| Route parse, reverse, physics, lint | `pp-course` | none |
| Seeded and endless route bytes | `pp-routegen` | none |
| Theme JSON | `pp-theme` | `pp-godot/src/theme.rs` |
| Ground | `pp-ground` | terrain upload |
| Chunks | `pp-world` | `stream.rs` |
| Atmosphere numbers | `pp-atmosphere` | `world/atmosphere.rs` |
| Scatter placement | `pp-scatter` | `world/scenery.rs` |
| Placement, kits, layout math, herds, crowds, cues | `pp-place` | `world/landmarks/` |
| Mesh bake and horizon recipes | `pp-world-mesh` | `loader.rs`, `upload.rs` |
| HUD, menus, camera numbers, sound mix | `pp-view` | matching painters |
| Ride tick and catalog | `pp-session` | `game.rs` |

### 4.2 Dependency direction

```text
pp-core
  └─ pp-course
       ├─ pp-routegen
       ├─ pp-theme
       │    └─ pp-atmosphere
       └─ pp-ground
            ├─ pp-world
            ├─ pp-scatter
            ├─ pp-place
            └─ pp-world-mesh
                 └─ pp-godot

pp-session  → ride crates
pp-view     → pp-session, pp-theme     (screens; no Field, no ground re-exports)
```

New world code imports `pp-theme`, `pp-ground`, `pp-scatter`, and `pp-place`
directly. Godot landmark code uses `crate::theme` and `pp_ground`.

### 4.3 Blast-radius budget

| Change | Allowed files | Forbidden files |
| --- | --- | --- |
| One course | `godot/routes/<id>/route.json`, `courses/<id>/`, that course's docs | `theme.name` or `course.name()` branches; bake; `game.rs` |
| One biome | `godot/themes/<biome>.json`, kit meshes, manifest, `docs/assets.md` | `if theme.name ==` in production world code |
| One landmark layout | `godot/kits/<id>.json`, theme or route id | Godot composer recipes; other kits |
| New landmark capability | one owner crate, then kits may call the new op | per-course Rust |
| Hydrology, tunnel, gallery, branch | matching `pp-ground` module and tests | scatter, HUD, kits |
| Scatter | `pp-scatter`, `world/scenery.rs` | `Field` internals |
| Horizon | theme `horizon` + `pp-world-mesh` + upload | terrain shader |
| HUD or menu | `pp-view` + painter | world crates |

If a slice needs three or more crates, split it. A mechanical extraction
may touch the old home, the new crate, and the callers.

### 4.4 Data before branches

Biome policy lives in theme JSON. Course policy lives in `route.json`.
Landmark layout lives in kit JSON. A new `if theme.name == "…"` in world
code is a rejected slice.

### 4.5 Tests live with the owner

Godot-free crates carry unit tests. `pp-godot` keeps smoke and shot gates.
Kit parse tests live in `pp-place`. Layout math that moved to
`landmark_layout` should keep tests there.

---

## 5. Crate map after the split

### 5.1 `pp-theme`

Owns theme parse, defaults, validation, shipped JSON embed
([`Theme::shipped_json`](../crates/pp-theme/src/load.rs)),
[`Theme::from_stem`](../crates/pp-theme/src/load.rs), and `Theme::builtin`. No
Godot. The game reads `res://themes/<name>.json` in `pp-godot`.

### 5.2 `pp-ground`

Owns relief, `RoadIndex`, `Field`, hydro, gallery, village pads, branch
roads, `GroundPlan`. Depends on `pp-course` and `pp-theme`.

### 5.3 `pp-atmosphere`

Owns time of day, weather, moon, and look numbers. Depends on `pp-theme`.
Callers import `pp_atmosphere` directly; `pp-world` does not re-export
atmosphere. Godot `world/atmosphere.rs` paints.

### 5.4 `pp-world`

Owns chunk grid, `chunk_seed`, and `ChunkPlanner`. Re-exports `pp-ground` and
`pp-place` at the historical `pp_world::*` paths. `lib.rs` documents the
planner, `chunk_seed`, and those re-exports.

### 5.5 `pp-scatter`

Owns `plan_chunk` and `VistaWindow`. Godot `scenery.rs` instances props.

### 5.6 `pp-place`

Owns placement, kits (`kits.rs`), Godot-free layout math
(`landmark_layout.rs`), herds, crowds, climb cues. Kit JSON lives in
`godot/kits/`. Adding a kit file does not require a crate edit.

### 5.7 `pp-world-mesh`

Owns `MeshData`, road runs, rivers, bridges, furniture, horizon recipes,
`prepare_closed_world`. Godot `loader.rs` and `upload.rs` paint the result.
Terrain and road shader sources live as `.gdshader` files loaded with
`include_str!` in Godot painters (Section 5.8).

### 5.8 `pp-view`

Owns screens, HUD, camera numbers, sound mix. Depends on `pp-theme` for theme
JSON on menus and mix. Ground, scatter, and landmark layout import
`pp-ground`, `pp-scatter`, and `pp-place` (or Godot `crate::theme`) at call
sites.

### 5.9 `pp-godot`

```text
crates/pp-godot/src/world/
  mod.rs, loader.rs, upload.rs, stream.rs
  terrain.rs, scenery.rs, atmosphere.rs
  animals.rs, crowds.rs
  landmarks/
    mod.rs          prepare, spawn, pads
    kits.rs         res://kits load
    requests.rs     Theme.landmarks -> LandmarkRequest
    placer.rs       Catalog spawn helpers
    compose/mod.rs  kit-only spawn_one
    compose/kit_ops.rs
    compose/props.rs  site_seed
```

Godot draws kit props and runs kit ops. It does not invent village
layouts. World shader sources live in `godot/shaders/*.gdshader`; painters
load them with `include_str!` (terrain, river water, road and trail
variants, atmosphere family, volcano plume). Rider shaders in `rider.rs`
are outside this world slice.

### 5.10 `pp-course`

`parse.rs` owns `route.json` parse and validation. `course.rs` owns
[`Course`](../crates/pp-course/src/course.rs) queries and reverse.
`builtin.rs` embeds shipped routes with `include_str!` and the built-in
constructors.

---

## 6. Route vs theme vs kit vs code

### A. `route.json`

Course topology and narrative: segments, centreline, theme stem, mood, bots,
hydrology, crossings, surfaces, galleries, branch roads, zones, pinned
landmark ids, named segments. A course that reuses existing kit ids edits
only the pack.

### B. Theme JSON

Biome manifest: sky, sun, fog, ground, relief, scatter, `label`,
`climate`, `ground_style`, `horizon`, `water`, `audio`, `lint`,
`atmosphere`, `landmarks`. Shipped alpine, desert, farmland, and jungle
files carry these blocks. `jungle.json` uses `ground_style` `jungle_canopy`,
tropical audio, hot climate, full landmark kit ids, jungle horizon hero and
massifs, and `dock_tree_pair_id` `pp_jungle_dock_2` beside `pp_jungle_dock_1`.
Visual shot review still follows [jungle-kit.md](courses/jungle-kit.md).

### C. Kit JSON

`godot/kits/<id>.json` owns which meshes sit where for one landmark id.
Ops call generic engine primitives. A new op is an engine slice. A new
layout that uses existing ops is a kit file.

### D. Rust

Generic mechanisms only. Godot paints. `kit_ops.rs` is the painter for
kit ops. Planning math that does not need a `Gd` handle belongs in
`pp-place::landmark_layout`.

---

## 7. World-building rules

These lessons from [course-lessons.md](course-lessons.md) and
[course-design.md](course-design.md) stay binding.

| Topic | Binding rule | Owner |
| --- | --- | --- |
| **Water tables vs rivers** | One flat `water_table_y` for basins. Rivers are world-length watercourses, not short bridge stubs. Down-carve only. Water does not flow uphill: `water_y` must never increase downstream; inlets meet the lake at or above it, outlets leave at or below it; cut hills to pass water at or below the upstream surface (culverts only when exit ≤ entry); after bank clamp, the resolved ribbon must stay monotonically non-increasing downstream. Keep terrestrial scatter and props above `water_table_y + 0.45 m`. | `route.json`, `pp-ground` `hydro.rs`, `pp-scatter`, `pp-place`, `pp-world-mesh` |
| **Crevasses and gorges** | A crevasse or gorge runs its full open and closed length through the landscape. A bridge notch seats the deck; it does not invent a pit that ends in sight of the road. | `route.json`, `pp-ground` `hydro.rs`, `pp-world-mesh` |
| **Rock tunnels and Figure-8** | Grade-separated crossings need `|Δy| >= 10 m`. Exclude interior tunnel samples from roadbed pull. Cut portal holes only in the compact portal ring. | `pp-course`, `pp-ground` `gallery.rs`, `pp-world-mesh` |
| **Avalanche galleries** | Place above `snow_full_m` in continuous cliff zones. Feather the cliff shoulder. | `route.json`, `pp-ground` `gallery.rs` |
| **Viaduct gorges** | Deep crossings use down-carve ravines, not 90° cutoffs. The ravine continues past the deck as a landscape crevasse. | `pp-ground` `hydro.rs` |
| **Branch roads** | No spur triangles inside the main carriageway. Sample height across the spur. | `pp-ground` `branch.rs`, `pp-world-mesh` |
| **Furniture restraint** | Most zones use `"furniture": "none"`. Snow furniture stays above `snow_full_m`. | `route.json`, `pp-world-mesh` |
| **Climate and clearance** | Crowds, weather, and audio follow theme climate. Covered spans keep camera headroom. | theme JSON, `pp-place`, lint, `pp-view` camera |
| **Horizon framing** | Horizon rings stay outside the course radius. Hero peak follows `horizon_bearing_rad`. | `route.json`, theme `horizon`, `pp-world-mesh`, `pp-place` |
| **Startup budget** | Keep height O(1), cap auto landmarks, cache glTF, keep ground crates optimized in dev, keep smoke under `20000 ms`. | `pp-ground`, `pp-world-mesh`, `pp-place`, Catalog |
| **Change isolation** | Stay inside the Section 4.3 budget. | every slice |

---

## 8. Model kit and biome kit rules

Art direction and Blender contracts stay unchanged. `grok-5-beta-high`
authors meshes, Blender scripts, textures, shaders, and shot judgement,
including rider, human, and crowd scripts (`pp_riders.py`, `pp_people_base.py`,
`pp_fans_base.py`, `pp_rider_*`, `pp_bike_*`, `pp_fan_*`). Coding workers wire
manifest rows, theme JSON, and kit JSON after the mesh exists.

A new mesh, or a family of related meshes, lands in this order. Show the
user the preview before going further:

1. Blender script and preview
2. glTF plus licence files if the pack is new
3. matching `godot/assets/manifests/<family>.json` row
4. Theme JSON id list
5. `godot/kits/<id>.json` when the prop needs a new landmark layout

A new landmark id that uses existing ops does not add a Godot composer.

The jungle kit (**N6**) is wired: canopy ground, tropical audio, karst
horizon, dock pair, and landmark kits. Farmland reuses alpine audio.
Welcome to the Jungle is the **N7** first-pass built-in loop; finishing
passes remain. Detail is in
[jungle-kit.md](courses/jungle-kit.md).

---

## 9. How a later feature should land

**Finish jungle climate, no new meshes.** Edit `jungle.json` (`climate`,
`ground_style`, `horizon`, `audio`, `landmarks`). No Rust match arms.

**Add a coastal dock tree.** Mesh (Grok 5), manifest row, theme
`water.dock_tree_id`. The dock kit op already reads that field.

**Add `ruin_arch` as a pinned landmark.** Add `godot/kits/ruin_arch.json`
and the id on the route or theme table. Add a Rust op only if no existing
op can express the layout.

**Retune Millbrook water-table carve.** `pp-ground` `hydro.rs` and tests.

**Add a long generated loop.** Use the generator card (terrain, theme,
distance, seed). Closed streaming (**N2**) already window-loads the corridor.

**Change chase-camera headroom.** `pp-view` camera plus Godot painter.

---

## 10. Generated-world gaps

Close these using owner decisions in Section 13 and open slices **N3–N7**
(Section 11.5 and Section 14).

1. **Closed streaming (N2 landed).** Every closed course uses `ClosedWorld`
   plus `ChunkPlanner`: start window and backdrop on install, lazy chunks on
   ticks. `Field::height` is unchanged. See [world-chunks.md](world-chunks.md).
2. **Generator card (N4 landed).** Default catalog shows one **Random closed loop**
   card. New rides use `generate_organic`; v1 `generate` rebuilds saved seeds.
   Authored packs register their own cards.
3. **Endless Road is thin (N3, N5).** Streamed terrain, scatter, and ribbon;
   no landmarks, climb cues, or horizon/backdrop. `CourseChoice::Endless`
   still reports theme `alpine`. Mid-ride `Field` slides still run on the
   ride thread (`EndlessWorld::rebuild_field`). The baked sample window
   keeps coverage slack so a title rest pose does not slide the field every
   frame.
4. **Endless and generator theme coverage.** The generator card can pick theme
   and distance; Endless does not yet honour a non-alpine theme or carry a
   horizon recipe.
5. **Jungle kit landed (N6).** Theme, manifests, kits, `jungle_canopy`,
   tropical audio, and the dock pair are wired. `PENGUIN_PASS_THEME=jungle`
   verify shots passed. Welcome to the Jungle is the **N7** first-pass
   built-in loop; finishing and visual review remain.
6. **Cold upload pacing (W3 landed).** Uncached Catalog glTF loads during world
   upload are limited to one cold mesh per upload step. Long loops rely on
   closed streaming rather than a single upfront bake.
7. **File splits N8–N11 landed.** `heightfield.rs`, `bake.rs`, `game.rs`,
   and `session.rs` now keep one job each; sibling modules own the rest.

---

## 11. Migration and closeout

Each slice owns one concern and leaves the workspace green. One worker
per slice. Visual, shader-look, mesh, and course-layout slices go to
`grok-5-beta-high`. Mechanical Rust, JSON, and docs go to a coding worker. Two workers never edit the same path in the same wave.

### 11.1 Extraction — landed

X1–X7 code and docs listed in Section 2 are done. Isolation leftovers
L1–L9 in Section 11.4 are done. **L10** / **N8** is now a required
`heightfield.rs` split.

### 11.2 Data-driven biomes — mostly landed

W1, W2, and W3 landed with course-isolation C4, C5, and C8. L3–L5 closed
the atmosphere, ambience, and crowd-test fallbacks listed in Section 11.4.
`docs/course-isolation.md` may still describe older fallbacks; see the L9
note there without editing that file from this closeout.

### 11.3 Generated worlds and kits

Section 13 decisions are recorded. **N2** and **N4** are landed (Section 2).
Remaining implementation is **N3**, **N5–N7** in Section 11.5 and Section 14.
Isolation leftovers no longer block feature slices.

### 11.4 Closeout leftovers

Isolation slices L1–L9 are closed in code unless marked optional. Open
world feature work lives in Sections 10 and 11.5.

| Slice | Concern | Status |
| --- | --- | --- |
| **L1. Drop `pp-view` world re-exports** | Delete `theme.rs`, `relief.rs`, `roadbed.rs`, `scatter.rs`; `pp-view` depends on `pp-theme` only for theme on screens; landmark callers use `pp_ground` / `crate::theme`. | **Done** |
| **L2. Refresh crate comments** | `pp-view/src/lib.rs` and `pp-world/src/lib.rs` match the split owners. | **Done** |
| **L3. Atmosphere missing-file fallback** | Missing-file path uses `Theme` JSON / `Theme::builtin()`; production uses `look_for_theme`. | **Done** |
| **L4. Ambience as clip ids** | `bed_for_theme` reads `Theme.audio`; see [sound.md](sound.md). | **Done** |
| **L5. Crowd climate test helper** | `CrowdClimate::for_theme_and_elevation` deleted; tests use `Theme` / `for_theme` (and climate helpers). | **Done** |
| **L6. Shader files** | World shaders in `crates/pp-godot/src/world/shaders/*.gdshader`, loaded with `include_str!` (terrain, river water, road/trail family, atmosphere family, volcano plume). Rider shaders in `rider.rs` are out of scope. | **Done** |
| **L7. `pp-course` file split** | `parse.rs`, `course.rs`, `builtin.rs`; route bytes unchanged. Further course isolation is owned by [course-isolation.md](course-isolation.md). | **Done (status note)** |
| **L8. Kit layout tests** | `pp-place` tests parse shipped kits and lock representative layouts, ops, and aliases. | **Done** |
| **L9. Course-isolation C6 status** | [course-isolation.md](course-isolation.md) already records C6 closed / kit-only spawn; this closeout does not edit that doc. **Leftover for the course-isolation owner:** stale rows still mention `pp-view/src/theme.rs` re-export, missing-file `look_for` name tables, and deleted `CrowdClimate::for_theme_and_elevation`. | **Done (doc ownership)** |
| **L10 / N8. `pp-ground` `heightfield.rs` remainder** | Split `heightfield.rs` into owner modules. Open id **N8**. | **Done** |

### 11.5 Feature slices still open

**W3**, **N1**, **N2**, and **N4** landed; see Section 2 and Section 13.

| Slice | Concern | Exclusive files | Worker | Depends on |
| --- | --- | --- | --- | --- |
| **N3. Background endless Field** | Move endless `Field` rebuild off the ride thread. Endless carries picker theme and a horizon/backdrop. | `course_sel.rs`, `pp-ground`, Godot `stream.rs` | Coding | W2 landed |
| **N5. Endless landmarks and cues** | Windowed landmarks and climb cues; solitary (no bots or segments). | `pp-place`, Godot `stream.rs`, `pp-session` | Coding | **N3** |
| **N6. Jungle kit spin-off** | Theme, manifests, kits, canopy shader, dock pair, and jungle-theme verify shots. | `tools/models/`, `godot/assets/manifests/`, `jungle.json`, `godot/kits/` | Visual worker for meshes; coding for JSON | **Done** |
| **N7. Next flagship course** | New loop that varies two structural axes. Welcome to the Jungle first pass landed; finishing remains. | `courses/<id>/`, `godot/routes/<id>/`, docs | Grok 5 for layout; coding for wiring | **N6** if jungle |
| **N9. Split `bake.rs`** | `prepare_*` stays the bake entry; recipes live in sibling modules. | `pp-world-mesh` | Coding | **Done** |
| **N10. Split `game.rs`** | One `Game` node; jobs live under `crates/pp-godot/src/game/`. | `pp-godot` | Coding | **Done** |
| **N11. Split `session.rs`** | `Session::tick` stays the frame API; method groups live in sibling modules. | `pp-session` | Coding | **Done** |

### 11.6 Suggested wave order

See **Section 14** for the current next-steps list. Historical order:

```text
Done    L1–L9, W1–W3, N1, N2, N4, N6, N8–N11
Next    N3 → N5 → N7
```

Do not start **N6** mesh work in the same worker as JSON wiring. Do not
start **N7** until the biome kit it uses exists.

Paste-ready closeout briefs belong in this section. A coordinator copies
one row into a worker prompt with the exclusive file list and the verify
commands: `./x typecheck`, `./x lint`, crate tests, `./x smoke`. Visual
slices also run `./x shots`; Grok 5 inspects the PNGs.

---

## 12. What this plan does not change

- Shipped built-in `route.json` bytes stay locked unless a later task
  revises a course.
- v1 `pp_routegen::generate` fingerprints stay locked.
- `chunk_seed` stays locked.
- `Field::height` stays the ground authority.
- Art direction stays unchanged.
- `pp-godot` stays one GDExtension.

---

## 13. Owner decisions

File splits **N8–N11** do not wait on these answers. Open feature slices
**N3** and **N5–N7** implement the remaining choices (**N1**, **N2**, and
**N4** landed).
Each item below keeps the options that were considered, then records the
owner’s choice, the reason, and the implement brief.

Composer layout is no longer an open decision. Layouts live in
`godot/kits/`. Godot `compose/` is the kit executor, not a per-id recipe
folder.

### What “streaming” means here

Streaming is lazy load of the **playable window**, not a second copy of
the whole course.

Endless Road already works this way. `ChunkPlanner` keeps 128 m terrain
and scatter chunks around the rider: a near circle, a look-ahead corridor,
and a shorter look-behind. Chunks unload after the rider leaves, with a
margin so a boundary does not flicker. The road ribbon and the local
`Field` slide forward as the rider moves.

Closed courses **stream** today (**N2**). `prepare_closed_world` still
builds the full closed `Field` off-thread, but Godot install uploads only
a primed start window and start-window roads, plus backdrop and horizon once.
`ClosedWorld::tick` uses `ChunkPlanner` (lap wrap on loops) to load bridges,
landmarks, terrain, and scatter in the rider window. Menus stay live during
load; smoke may prime the start window without requiring every far chunk.
`settings.view_distance_m` (512–2560 m in 128 m steps, default 1024) sets
planner near radius and lookahead for closed and endless rides.

**Backdrops should load.** They are not the playable level. On a closed
course the backdrop is the coarse far mesh plus the theme horizon: ridge,
mesa, alpine amphitheatre, hero peak, massif rings, and the desert volcano
when the theme asks for them. Those meshes sit kilometres out and stay in
view from most of a lap, so they load once with the start window and stay
for the ride. They are a handful of meshes, not a chunk grid. Farmland
sets `horizon.kind` to `none`, so that biome has no mountain ring.
Endless Road currently has no horizon or backdrop at all; haze is the far
view. A streamed closed course still needs its backdrop. An endless ride
that should feel like a place needs a horizon recipe too (**N3** / **N5**).

Recommended load order for a closed course:

1. Bake and upload the primed window around the start (terrain, scatter,
   nearby road, nearby landmarks).
2. Upload the backdrop and horizon once.
3. Swap in the world and allow the ride to start.
4. Stream later windows as the rider moves; unload chunks that left the
   keep set.

Shots, smoke, and reverse still need the same `Field::height` under the
rider. Streaming changes **which meshes exist**, not the height function.

### 1. Generated picker (N4, was W4)

**Today (N4 landed).** The default catalog is built-in loops, one **Random
closed loop** generator card (`CourseChoice::catalog_generator`), and Endless.
The generator card picks terrain, theme, distance, and seed. New generator
rides call `generate_organic`. Saved generated rides and record replay still
use locked v1 `generate` for seed compatibility. Authored route packs own
their picker cards. `CourseChoice::Endless` still hardcodes theme `alpine`.

| Option | What the rider sees | Tradeoff |
| --- | --- | --- |
| **A. Keep presets only** | Same one-tap rows. | No new UI. Organic routes, extra biomes, and free distance stay unused. |
| **B. Replace presets with one generator card** | Pick terrain, theme, distance, seed. | Flexible. Loses one-tap favourites. Bigger menu change. Existing v1 seeds need a home or they vanish from the list. |
| **C. Keep a short preset list and add a custom card** | One-tap rows stay. A “Random closed loop” card chooses terrain, theme, distance, and seed. | Two generated paths to explain. Preset fingerprints stay locked. Custom rides can use organic geometry. |

**Decision: B, with route-owned cards.** Replace the hardcoded generated
preset rows with one generator card (terrain, theme, distance, seed).
Picker cards for authored routes live on the route pack, not in engine
match arms. A person who adds a route adds that route’s card with the
pack. The engine does not grow a new row type when a course lands.

**Why.** The owner wants many routes, and wants people free to add them,
without those routes touching engine crates. One-tap generated presets
were a POC catalog. Route packs already carry name, description, theme,
and catalog order; that is the card.

**Implement brief (N4).** Landed: default catalog drops hardcoded generated
preset rows in favour of one generator card; v1 `generate` remains for saved
seeds; new card rides use `generate_organic`; `pp-session` owns
`CourseChoice`; `pp-view` owns generator strings; Godot paints the course
list. Authored loops register from `godot/routes/<id>/` and
`user://routes/<id>/` via pack metadata. Do not add a Rust enum arm per route.

### 2. Closed streaming (N2, was W5)

**Today (N2 landed).** Closed install uses `ClosedWorld` and the same
`ChunkPlanner` window model as Endless: start window + backdrop on install,
then tick streaming for the rest of the lap. Endless still lacks horizon and
non-alpine theme (**N3**).

| Option | What loads | Tradeoff |
| --- | --- | --- |
| **A. Stream every closed course** | Start window + backdrop, then lazy chunks for the rest of the lap. | One world path with Endless. Short built-ins also pay streaming complexity (windowed road, landmarks, reverse, lap wrap). |
| **B. Stream only long loops** (about 20 km and up) | Built-ins keep today’s full bake. Long generated loops stream. | Less risk to Penguin Pass / Millbrook / Redrock / Lonely Road. Two closed loaders to keep in sync. A 20 km generated preset still sits near the cut line. |
| **C. Keep full bake, only tighten upload pacing** | Whole level still becomes resident. | W3 already paces cold glTF loads. Memory and bake time still grow with lap length. Does not meet “do not load the entire level.” |

**Decision: A.** Stream every closed course. Load a primed start window,
load the backdrop once, then lazy-load the rest of the lap.

**Why.** Full-course bake was the easy POC path. Endless already streams.
It is time to close that loop. A length cutoff would keep two closed
loaders.

**Implement brief (N2).** Landed:

- `pp-world-mesh` prepares the closed `Field`, start-window meshes, and
  backdrop (far mesh and horizon).
- Godot `loader.rs` uploads the start window and backdrop, swaps, then
  `ClosedWorld::tick` streams terrain, scatter, roads, bridges, and landmarks.
- `ChunkPlanner` handles lap wrap, look-ahead, and unload margins; planner
  config comes from `view_distance_m`.
- `Field::height` stays authoritative.
- Smoke primes the start window; it does not require every far chunk before
  `PENGUIN_PASS_SMOKE_OK`.

Long generator-card loops rely on this window (**N4** landed with it).

### 3. Endless scope (N3 then N5, was W6 / W7)

**Today.** Endless streams terrain, scatter, and ribbon. Theme is alpine.
No landmarks, bots, segments, climb cues, or horizon. Mid-ride `Field`
slides still run on the main thread (**N3**). Endless rides are solitary.

| Option | Ride feel | Tradeoff |
| --- | --- | --- |
| **A. Solitary cruise** | Theme, sliding world, landmarks, climb cues, horizon. No bots or segments. | Matches today’s solitary flag. Smaller session change. Less race/arcade content. |
| **B. Optional bots and segments** | Same as A, plus pace riders and timed efforts. | Needs spawn/despawn windows, segment ends on an open road, and HUD rules. Easy to hitch if windows are wrong. |
| **C. Full closed-course feature set on day one** | Bots, segments, fish, crowds, cues together. | Largest blast radius. Hard to test. Blocks **N3**. |

**Decision: A.** Endless is a solitary cruise: theme, sliding world,
landmarks, climb cues, horizon. No bots or segments in this pass.

**Why.** Iteration matters more than finishing every ride feature now.
Bots and segments can return after the solitary road is over the line.

**Implement brief.**

- **N3:** move endless `Field` rebuild off the ride thread; pass theme
  from the picker instead of hardcoding alpine; add a theme horizon or
  far mesh that stays put while chunks slide.
- **N5:** `pp-place` plans landmarks and cues for the active window;
  Godot spawns and frees them with the same keep set as chunks.
- Bots/segments stay out of **N5** unless the owner later picks B.

### 4. Next biome (N6–N7, was W8–W9)

**Today.** Alpine, desert, and farmland ship as playable biomes with
built-in courses. The jungle kit (**N6**) is wired, and jungle-theme verify
shots passed. Welcome to the Jungle is the **N7** first-pass loop on
`jungle`; finishing and visual review remain.

| Option | What ships next | Tradeoff |
| --- | --- | --- |
| **A. Finish jungle** | Canopy clumps, mossy rib, jungle horizon, kits, audio, ground style, then a jungle course. | Completes a biome already in the tree. Needs Grok 5 meshes. |
| **B. Start a new biome** | Coastal, snow town, or similar. | Jungle stays a half theme. Two unfinished biomes. |
| **C. Author a new flagship on an existing biome** | New loop on alpine, desert, or farmland. | Faster course work. Jungle stays unfinished. |

**Decision: A, as a spin-off.** Finish jungle. Grok 5 still has to author
the missing models. That work leaves this world-isolation track: a
separate master agent and sub-agents own [jungle-kit.md](courses/jungle-kit.md).
This track does not start **N6** meshes.

**Why.** The owner wants jungle, and the kit needs a batch of new models.
That is a full art-and-wiring job, not a leftover isolation slice.

### 5. Atmosphere crate

**Today (landed).** `crates/pp-atmosphere/` owns hour, weather, moon, and
look numbers. `pp-world/src/atmosphere.rs` is gone. `pp-world` no longer
re-exports atmosphere; callers import `pp_atmosphere`. Godot
`world/atmosphere.rs` still paints.

| Option | Tradeoff |
| --- | --- |
| **Keep in `pp-world`** | No move. Fine until a slice needs atmosphere without chunks. |
| **Extract `pp-atmosphere`** | Cleaner owner if HUD, dashboard, and world all grow weather policy. Extra crate and caller churn now. |

**Decision: extract `pp-atmosphere`.** Hour, weather, moon, and look
numbers leave `pp-world`. Godot keeps painting. `pp-world` keeps chunks
and `chunk_seed`. Slice **N1** is **Done**.

**Why.** Atmosphere already has its own job. Leaving it inside the chunk
crate is the leftover coupling this split is meant to remove.

**Implement brief (N1).** Landed: `crates/pp-atmosphere/` owns the
numbers; callers import `pp_atmosphere` directly (`pp-world` does not
re-export atmosphere); Godot `world/atmosphere.rs` behaviour unchanged.

### 6. Slice numbers

**Decision: rename now.** Open world work uses **N1–N11** in the slice map
at the top of this document. Landed **X**, **L**, and **W** history keeps
its old labels; use the map to translate **W4–W9** and **L10**
into **N** ids. Course-isolation **C** numbers stay in
[course-isolation.md](course-isolation.md) until that owner renames them.

### Suggested order after these answers

```text
Done    N1, N2, N4, N6, N8–N11 (slice-number rename — recorded in slice map)
Open    N3 → N5 → N7 finishing
```

Detail and isolation leftovers: Section 14.

---

## 14. Next steps

Use this section when briefing workers. Course-pack registration leftovers
stay in [course-isolation.md](course-isolation.md); this list does not
duplicate that migration.

### 14.1 Feature slices (in order)

| Priority | Slice | Outcome |
| --- | --- | --- |
| 1 | **N3** | Move endless `Field` rebuild off the ride thread (`EndlessWorld::rebuild_field`). Endless honours picker theme instead of hardcoded `alpine`. Add horizon or backdrop that stays put while chunks slide. |
| 2 | **N5** | Windowed landmarks and climb cues on Endless; solitary (no bots or segments). Same planner keep set as terrain and scatter. |
| 3 | **N7** | Welcome to the Jungle first pass landed on the jungle kit (**N6**). Finishing passes and visual review remain. Generator and pack live under `courses/welcome_to_the_jungle/` and `godot/routes/welcome_to_the_jungle/`. |

Verify coding slices with `./x typecheck`, `./x lint`, targeted crate tests,
and `./x smoke`. Visual slices also run `./x shots` and inspect
`target/shots/verify/`.

### 14.2 Required file splits

These files still collect too many jobs. Split them. Do not leave the
split until a later feature happens to open the file. One file per
worker. Behaviour stays the same: no new ride rules, no route-byte
changes, no `Field::height` rewrite.

| Slice | File | Split toward |
| --- | --- | --- |
| **N8** | `crates/pp-ground/src/heightfield.rs` | **Done.** Keep `Field` as the public type. Remaining `Field` jobs live in sibling modules (`hydro`, `gallery`, `village`, `zones`, `field_branch`, `corridor`). `heightfield.rs` keeps construction, `height`, and the road query surface; integration tests sit beside their owners. |
| **N9** | `crates/pp-world-mesh/src/bake.rs` | **Done.** `prepare_closed_world` / `prepare_endless_world` stay the bake entry. Horizon, rivers, bridges, galleries, furniture, road ribbons, terrain meshes, and guard rails live in sibling modules. `pub use bake::*` API stable. |
| **N10** | `crates/pp-godot/src/game.rs` | **Done.** One `Game` node under `crates/pp-godot/src/game/`. Course-load, present, shell, pads, ride-together glue, and view adapters live in sibling files. View strings and numbers stay in `pp-view`. |
| **N11** | `crates/pp-session/src/session.rs` | **Done.** `Session::tick` stays the frame API. Trainer scan/connect helpers live in `link.rs`; course methods in `session_course.rs`; heart in `session_heart.rs`; play/Strava forwarders in `session_play.rs`; dashboard thread state in `dash.rs` with session wiring in `session_dash.rs`; integration tests in `session_tests.rs`. Public `pp_session` API unchanged. |

Each split lands as a mechanical move: same public API, same tests green.
Verify with `./x typecheck`, `./x lint`, the owning crate's tests, and
`./x smoke` when `game.rs` or world bake/load paths move.

These splits can run beside **N3–N7** when the exclusive files do not
overlap. Do not put **N8** and **N3** in the same worker: both open
`pp-ground`.

### 14.3 World isolation leftovers (no new N ids)

These do not block **N3–N7** but remain fair game for small mechanical slices:

- `pp-world` still re-exports `pp-ground` and `pp-place` at historical
  `pp_world::*` paths for older callers.
- Godot `landmarks::prepare` still applies kit pad and snap after
  `pp-place` placement.
- `pp-world-mesh` still imports `pp_view::camera::road_bank_rad` for road
  banking during bake (camera numbers belong in `pp-view`; the dependency
  direction is the leftover).
- `crates/pp-godot/src/world/upload.rs` is still a large painter. Split it
  after **N9**/**N10** if it still holds bake-side policy.

### 14.4 Locked promises (unchanged)

Shipped built-in `route.json` bytes, v1 `generate` fingerprints, and
`chunk_seed` stay locked unless a dedicated task revises them. `Field::height`
remains the sole ground authority on every ride mode.
