# World-building architecture and biome kit proposal

> **Status:** Crate extraction X1–X7 and world-isolation closeout L1–L9 have
> landed. Landmark kits are kit-only; `pp-view` no longer re-exports ground
> or scatter. World shaders live under `pp-godot/src/world/shaders/` with
> `include_str!`. W3 upload pacing and **N1** (`pp-atmosphere`) are landed.
> Section 13 owner decisions are recorded; open world work uses **N2–N7**
> (optional **N8**) in Section 11.5 and the slice map below. Landed slices keep their X / L / W /
> C labels in history tables; use the map when translating old W / L ids.
> The unfinished `jungle` kit is unchanged. Shipped routes, v1
> `pp_routegen::generate` fingerprints, and `chunk_seed` stay locked.

This document is the world-stack map, the change-isolation rules, and the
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
- [course-isolation.md](course-isolation.md) — course-pack registration
  (C1–C10)
- [assets.md](assets.md) — packs, licences, kit JSON note
- [cleanup_todo.md](cleanup_todo.md) — file-size backlog. This document names
  the files, not the counts.

### Slice ID map

Open and newly decided world work uses one sequential list **N1**, **N2**, …
Course-isolation **C** numbers stay in [course-isolation.md](course-isolation.md);
this map does not rename them. Landed extraction **X1–X7**, closeout **L1–L9**,
and data slices **W1–W3** keep their historical ids in Sections 2 and 11.4.

| New id | Concern | Old id | Status |
| --- | --- | --- | --- |
| **N1** | Extract `pp-atmosphere` (hour, weather, moon, look numbers) | — | **Done** |
| **N2** | Closed streaming for every closed course; backdrop stays loaded | W5 | Open |
| **N3** | Endless solitary cruise: background `Field`, theme, horizon | W6 | Open |
| **N4** | Generator card; route packs own authored picker cards | W4 | Open |
| **N5** | Endless landmarks and climb cues (solitary) | W7 | Open |
| **N6** | Jungle kit spin-off — [jungle-kit.md](jungle-kit.md) | W8 | Open |
| **N7** | Next flagship course | W9 | Open |
| **N8** | Optional `pp-ground` `heightfield.rs` split | L10 | Optional |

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
| Chunks | `pp-world`, Godot `world/stream.rs` | 128 m planner. Closed courses bake through `pp-world-mesh`. Endless streams. |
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

Startup also stopped waiting on the generated course catalog:
`register_routes` skips default pack ids without building every preset
route on the ready path.

---

## 3. What already works and should stay

1. **Single `Field::height`.** Exact roadbed near the corridor, baked relief
   outside 192 m, O(1) zone weights. Crates that evaluate height on the load
   path keep `opt-level = 3` in dev.
2. **Off-thread bake, budgeted upload, `staging_world` swap.**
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

Owns theme parse, defaults, validation, `Theme::builtin`. Godot reads
`res://themes/<name>.json`.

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
layouts. World shader sources live in `world/shaders/*.gdshader`; painters
load them with `include_str!` (terrain, river water, road and trail
variants, atmosphere family, volcano plume). Rider shaders in `rider.rs`
are outside this world slice.

### 5.10 `pp-course`

`parse.rs` owns `route.json` parse and validation. `course.rs` owns
[`Course`](crates/pp-course/src/course.rs) queries and reverse.
`builtin.rs` embeds shipped routes with `include_str!` and the built-in
constructors.

---

## 6. Route vs theme vs kit vs code

### A. `route.json`

Course topology and narrative: segments, grade, theme stem, mood, bots,
hydrology, crossings, surfaces, galleries, branch roads, zones, pinned
landmark ids, named segments. A course that reuses existing kit ids edits
only the pack.

### B. Theme JSON

Biome manifest: sky, sun, fog, ground, relief, scatter, `label`,
`climate`, `ground_style`, `horizon`, `water`, `audio`, `lint`,
`atmosphere`, `landmarks`. Shipped alpine, desert, farmland, and jungle
files already carry these blocks. Jungle still has `"landmarks": []`,
alpine audio, alpine meadow ground, and willow dock trees.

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
| **Water tables vs rivers** | One flat `water_table_y` for basins. Authored rivers are short inlet/outlet channels. Down-carve only. Keep terrestrial scatter and props above `water_table_y + 0.45 m`. | `route.json`, `pp-ground` `hydro.rs`, `pp-scatter`, `pp-place`, `pp-world-mesh` |
| **Rock tunnels and Figure-8** | Grade-separated crossings need `|Δy| >= 10 m`. Exclude interior tunnel samples from roadbed pull. Cut portal holes only in the compact portal ring. | `pp-course`, `pp-ground` `gallery.rs`, `pp-world-mesh` |
| **Avalanche galleries** | Place above `snow_full_m` in continuous cliff zones. Feather the cliff shoulder. | `route.json`, `pp-ground` `gallery.rs` |
| **Viaduct gorges** | Deep crossings use down-carve ravines, not 90° cutoffs. | `pp-ground` `hydro.rs` |
| **Branch roads** | No spur triangles inside the main carriageway. Sample height across the spur. | `pp-ground` `branch.rs`, `pp-world-mesh` |
| **Furniture restraint** | Most zones use `"furniture": "none"`. Snow furniture stays above `snow_full_m`. | `route.json`, `pp-world-mesh` |
| **Climate and clearance** | Crowds, weather, and audio follow theme climate. Covered spans keep camera headroom. | theme JSON, `pp-place`, lint, `pp-view` camera |
| **Horizon framing** | Horizon rings stay outside the course radius. Hero peak follows `horizon_bearing_rad`. | `route.json`, theme `horizon`, `pp-world-mesh`, `pp-place` |
| **Startup budget** | Keep height O(1), cap auto landmarks, cache glTF, keep ground crates optimized in dev, keep smoke under `8000 ms`. | `pp-ground`, `pp-world-mesh`, `pp-place`, Catalog |
| **Change isolation** | Stay inside the Section 4.3 budget. | every slice |

---

## 8. Model kit and biome kit rules

Art direction and Blender contracts stay unchanged. Only
`gemini-4-neon-high` authors meshes, Blender scripts, textures, shaders,
and shot judgement. Coding workers wire manifest rows, theme JSON, and
kit JSON after the mesh exists.

A new mesh lands in this order, one model and one pass per worker:

1. Blender script and preview
2. glTF plus licence files if the pack is new
3. matching `godot/assets/manifests/<family>.json` row
4. Theme JSON id list
5. `godot/kits/<id>.json` when the prop needs a new landmark layout

A new landmark id that uses existing ops does not add a Godot composer.

Jungle still lacks distant canopy clumps, a mossy cliff rib, landmark
kits, and a jungle horizon recipe. Farmland reuses alpine audio.

---

## 9. How a later feature should land

**Finish jungle climate, no new meshes.** Edit `jungle.json` (`climate`,
`ground_style`, `horizon`, `audio`, `landmarks`). No Rust match arms.

**Add a coastal dock tree.** Mesh (Gemini), manifest row, theme
`water.dock_tree_id`. The dock kit op already reads that field.

**Add `ruin_arch` as a pinned landmark.** Add `godot/kits/ruin_arch.json`
and the id on the route or theme table. Add a Rust op only if no existing
op can express the layout.

**Retune Millbrook water-table carve.** `pp-ground` `hydro.rs` and tests.

**Add a 35 km generated loop.** Catalog and generator only, after windowed
closed streaming exists.

**Change chase-camera headroom.** `pp-view` camera plus Godot painter.

---

## 10. Generated-world gaps

Close these using owner decisions in Section 13 and the open slices in
Section 11.5 (ids **N2–N7**).

1. **Long closed loops still bake the whole course up front.**
   `prepare_closed_world` lives in `pp-world-mesh`. `ChunkPlanner` already
   wraps closed loops.
2. **Generated picker rows still use v1 geometry.** `generate_organic`
   exists and is lint-clean. `CourseChoice` still calls v1 `generate`.
   v1 seeds stay locked.
3. **Endless Road is thin.** Streamed terrain, scatter, and ribbon; no
   landmarks, bots, segments, climb cues, or horizon polish. Theme is
   hardcoded `"alpine"`. Mid-ride `Field` slides still run on the main
   thread.
4. **Picker presets are fixed.** Generated Desert maps to desert; every
   other generated preset and Endless map to alpine. Farmland and jungle
   never appear on generated rows. Distance is not free in `2..=100 km`.
5. **Jungle is unfinished.** Scatter exists. Landmarks are empty. Audio
   and ground style still follow alpine. Distant clumps and a jungle
   horizon kit are missing.
6. **Cold upload pacing (W3 landed).** Uncached Catalog glTF loads during
   world upload are limited to one cold mesh per upload step; long loops and
   theme switches still need closed streaming (**N2**) for full relief.

---

## 11. Migration and closeout

Each slice owns one concern and leaves the workspace green. One worker
per slice. Visual, shader-look, mesh, and course-layout slices go to
`gemini-4-neon-high`. Mechanical Rust, JSON, and docs go to a coding
worker. Two workers never edit the same path in the same wave.

### 11.1 Extraction — landed

X1–X7 code and docs listed in Section 2 are done. Isolation leftovers
L1–L9 in Section 11.4 are done. Optional **L10** / **N8** remains.

### 11.2 Data-driven biomes — mostly landed

W1, W2, and W3 landed with course-isolation C4, C5, and C8. L3–L5 closed
the atmosphere, ambience, and crowd-test fallbacks listed in Section 11.4.
`docs/course-isolation.md` may still describe older fallbacks; see the L9
note there without editing that file from this closeout.

### 11.3 Generated worlds and kits — open

Section 13 decisions are recorded. Implementation uses **N2–N7** in
Section 11.5 (see slice map). Isolation leftovers no longer block them.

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
| **L10 / N8. `pp-ground` `heightfield.rs` remainder** | Split `heightfield.rs` further only when a feature opens it. Open id **N8**. | **Optional** |

### 11.5 Feature slices still open

**W3** (upload frame budget) and **N1** (`pp-atmosphere`) landed; see
Section 2, gap item 6 in Section 10, and Section 13 §5.

| Slice | Concern | Exclusive files | Worker | Depends on |
| --- | --- | --- | --- | --- |
| **N2. Windowed closed streaming** | Every closed course streams through `ChunkPlanner`; backdrop loads once and stays. | `pp-world`, `pp-world-mesh`, Godot `stream.rs` / `loader.rs` / `mod.rs` | Coding | Section 13 §2 |
| **N3. Background endless Field** | Move endless field slides off the main thread. Endless carries a theme and horizon. | `course_sel.rs`, `pp-ground`, Godot `stream.rs` | Coding | W2 landed |
| **N4. Generator card** | One generator card (terrain, theme, distance, seed); route packs own authored cards. Keep v1 seeds locked for save/load. | `pp-session/src/course_sel.rs`, `pp-view/src/shell.rs`, Godot screens | Coding; Gemini if picker layout changes | **N2** for long-loop distance |
| **N5. Endless landmarks and cues** | Windowed landmarks and climb cues; solitary (no bots or segments). | `pp-place`, Godot `stream.rs`, `pp-session` | Coding | **N3** |
| **N6. Jungle kit spin-off** | Meshes and JSON per [jungle-kit.md](jungle-kit.md). | `tools/models/`, manifest, `jungle.json`, new kit files | Gemini for meshes; coding for JSON | Section 13 §4 |
| **N7. Next flagship course** | New loop that varies two structural axes. | `courses/<id>/`, `godot/routes/<id>/`, docs | Gemini for layout; coding for wiring | **N6** if jungle |
| **N8. `heightfield.rs` (optional)** | Split `heightfield.rs` further only when a feature opens it. Was **L10**. | `pp-ground` | Coding | optional |

### 11.6 Suggested wave order

```text
Done    L1–L9, W3, N1; N-series ids in slice map
Next    N2  closed streaming + backdrop
        N3  endless Field, theme, horizon
        N4  generator card (after N2 if distance is long)
        N5  endless landmarks and cues (after N3)
        N6  jungle spin-off — jungle-kit.md
        N7  next flagship (after biome kit, e.g. N6)
Optional N8  heightfield split
```

Do not start **N6** mesh work in the same worker as JSON wiring. Do not
start **N7** until the biome kit it uses exists.

Paste-ready closeout briefs belong in this section. A coordinator copies
one row into a worker prompt with the exclusive file list and the verify
commands: `./x typecheck`, `./x lint`, crate tests, `./x smoke`. Visual
slices also run `./x shots`; Gemini inspects the PNGs.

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

Optional **N8** (`L10`) does not wait on these answers. Open feature
slices **N2–N7** implement the choices below (**N1** landed).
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

Closed courses do **not** stream today. `prepare_closed_world` bakes every
corridor chunk, the far mesh, horizon, road, scatter, and landmarks up
front. The loader uploads that full set into `staging_world`, then swaps.
Menus stay live during the load, but start still waits on the whole loop.
A longer generated course makes that wait and the resident mesh set grow
with lap length.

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

**Today.** The picker has built-in loops plus a fixed generated set
(rolling, mountain, desert, flat, trail, and Endless). Generated rows call
locked v1 `generate`. `generate_organic` already exists and is lint-clean,
but the picker does not use it. Desert maps to the desert theme; every
other generated row and Endless map to alpine. Farmland and jungle never
appear on generated rows. Distance is a preset, not a free `2..=100 km`
choice. Left/right on a generated row rerolls the seed.

| Option | What the rider sees | Tradeoff |
| --- | --- | --- |
| **A. Keep presets only** | Same one-tap rows. | No new UI. Organic routes, extra biomes, and free distance stay unused. |
| **B. Replace presets with one generator card** | Pick terrain, theme, distance, seed. | Flexible. Loses one-tap favourites. Bigger menu change. Existing v1 seeds need a home or they vanish from the list. |
| **C. Keep a short preset list and add a custom card** | One-tap rows stay. A “New route” card chooses terrain, theme, distance, and seed. | Two generated paths to explain. Preset fingerprints stay locked. Custom rides can use organic geometry. |

**Decision: B, with route-owned cards.** Replace the hardcoded generated
preset rows with one generator card (terrain, theme, distance, seed).
Picker cards for authored routes live on the route pack, not in engine
match arms. A person who adds a route adds that route’s card with the
pack. The engine does not grow a new row type when a course lands.

**Why.** The owner wants many routes, and wants people free to add them,
without those routes touching engine crates. One-tap generated presets
were a POC catalog. Route packs already carry name, description, theme,
and catalog order; that is the card.

**Implement brief (N4).** Drop `preset_choices()` generated rows from the
default catalog. Keep v1 `generate` able to rebuild a saved generated
ride so old seeds and records still load. New generator-card rides use
`generate_organic`. `pp-session` owns the generated choice shape.
`pp-view` owns generator-card strings. Godot paints. Gemini reviews the
picker if layout changes. Authored loops keep coming from
`godot/routes/<id>/` and `user://routes/<id>/` with their own card fields.
Do not add a Rust enum arm per route.

### 2. Closed streaming (N2, was W5)

**Today.** Closed install bakes and uploads the whole corridor. Endless
already streams a window. `ChunkPlanner` can wrap a closed loop; the
closed Godot path does not use that window after install.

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

**Implement brief (N2).**

- `pp-world-mesh` prepares the closed `Field` and a start window, not every
  corridor mesh. Far mesh and horizon stay in the prepared backdrop.
- Godot `loader.rs` uploads the start window and backdrop, swaps, then
  hands the ride to a closed streamer that reuses `ChunkPlanner` wrap.
- `stream.rs` (or a closed twin) loads/unloads terrain and scatter, slides
  the road ribbon, and spawns landmarks that enter the window.
- Reverse, lap wrap, and look-ahead on a descent use the same planner
  corridor Endless already uses.
- `Field::height` stays authoritative. Do not invent a second height path.
- Smoke may still `flush_sync` the start window; it must not require every
  far-side chunk to exist before `PENGUIN_PASS_SMOKE_OK`.

**N2** lands before any long generated loop. **N4** custom distance is
unsafe until this window exists.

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
built-in courses. Jungle exists as theme JSON and scatter, but landmarks
are empty, audio and ground style still follow alpine, dock trees are
still willow, and there is no jungle horizon kit. No built-in loop uses
`jungle` yet.

| Option | What ships next | Tradeoff |
| --- | --- | --- |
| **A. Finish jungle** | Canopy clumps, mossy rib, jungle horizon, kits, audio, ground style, then a jungle course. | Completes a biome already in the tree. Needs Gemini meshes, one model and one pass per worker. |
| **B. Start a new biome** | Coastal, snow town, or similar. | Jungle stays a half theme. Two unfinished biomes. |
| **C. Author a new flagship on an existing biome** | New loop on alpine, desert, or farmland. | Faster course work. Jungle stays unfinished. |

**Decision: A, as a spin-off.** Finish jungle. Gemini still has to author
the missing models. That work leaves this world-isolation track: a
separate master agent and sub-agents own [jungle-kit.md](jungle-kit.md).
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

**Decision: rename now.** Open world work uses **N1–N8** in the slice map
at the top of this document. Landed **X**, **L**, and **W** history keeps
its old labels; use the map to translate **W4–W9** and optional **L10**
into **N** ids. Course-isolation **C** numbers stay in
[course-isolation.md](course-isolation.md) until that owner renames them.

### Suggested order after these answers

```text
Done    N1  atmosphere crate extract
(slice-number rename — recorded in slice map)
N2  closed streaming + backdrop stays loaded
N3  endless Field off-thread, theme, horizon
N4  generator card; route packs own authored cards
N5  endless landmarks and cues (solitary)
N6  jungle kit spin-off (jungle-kit.md)
N7  next flagship once its biome kit exists
N8  optional heightfield split (was L10)
```

A generator card that can pick a long loop waits on **N2**.
