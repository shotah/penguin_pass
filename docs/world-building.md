# World-building architecture and biome kit proposal

> **Status:** Design proposal only. None of the refactors or new biome kits
> proposed below are implemented yet. Existing shipped routes, v1 route
> generator fingerprints, and `chunk_seed` remain unchanged.

This document gathers the world-building lessons learned from shipping
`penguin_pass`, `millbrook_crossing`, `redrock_caldera`, and `lonely_road`,
and proposes a cleaner boundary between route data, theme data, Rust world
code, and reusable `pp_*` model kits for future handcrafted courses and
generated worlds.

Related specs that remain authoritative:

- [art-direction.md](art-direction.md) — Stylized Graphic Travel-Poster style,
  palettes, and review gate
- [blender-assets.md](blender-assets.md) — Blender-to-Godot glTF, buried-root,
  normal-winding, and shared-texture rules
- [course-design.md](course-design.md) — geometry, physics-coupling, pacing,
  and `./x course-check` review gate
- [course-lessons.md](course-lessons.md) — living retrospective of course bugs
  and fixes
- [world.md](world.md) and [world-chunks.md](world-chunks.md) — current
  heightfield, chunk planner, scatter, and atmosphere behaviour
- [game.md](game.md#non-blocking-course-loading) — two-phase non-blocking
  course loading (`CourseLoadJob`, detached `staging_world`, atomic swap)

---

## 1. Current world stack

Every ride flows through the same core pipeline, splitting into two execution
modes at the Godot world builder (`crates/pp-godot/src/world/mod.rs`):

```text
route.json / pp-routegen
  │
  ▼
pp-course  (Course, PathSample, Crossing, CourseRiver, CourseZone,
            PinnedLandmark, CourseGallery, BranchRoad, NamedSegment, lint)
  │
  ▼
pp-world   (Field::height, GroundNotch, GalleryMound, BranchRoadPolyline,
            ChunkPlanner, GroundPlan, place_landmarks, plan_climb_cues,
            Herd, Crowd, CrowdClimate, atmosphere_at_lunar)
  │
  ▼
pp-view    (Theme schema, relief, roadbed RoadIndex, scatter::plan_chunk,
            VistaWindow, camera headroom/roll)
  │
  ▼
pp-godot   (world/bake.rs -> world/loader.rs -> world/upload.rs)
            ├─ Closed courses: prepare_closed_world (full loop off-thread)
            │    -> detached staging_world budgeted upload -> atomic swap
            └─ Endless Road: EndlessWorld (ChunkPlanner + sliding Field
                 + remesh queue + sliding road ribbon)
```

| Layer | Current owner | What it does today |
| --- | --- | --- |
| Route & physics | `pp-course` | Parses `route.json`, integrates 3D centerline (`position_at`, `grade_pct_at`, `signed_curvature_at`), mirrors directional fields in `Course::reversed`, applies surface `Crr`, runs `./x course-check` linter and SVG review sheets. |
| Heightfield & ground plan | `pp-world` (`Field`, `GroundPlan`), `pp-view` (`relief.rs`, `roadbed.rs`) | One authoritative `Field::height(x, z)` — exact roadbed + directed relief within 96 m, baked sample grid past 192 m, O(1) pre-baked zone weights (`cut_bias`, `village_terrace`), river carving, water-table submersion, bridge notches, gallery cliffs/mounds, branch-road grading, landmark pads. |
| Chunks & streaming | `pp-world` (`ChunkPlanner`, `chunk_seed`), `pp-godot` (`world/stream.rs`) | 128 m square chunks with near-circle + lookahead/lookbehind corridor + hysteresis unload margin. Used live by `EndlessWorld`; closed courses instead bake every corridor chunk from `pp_world::plan` up front. |
| Themes | `godot/themes/*.json` (`alpine`, `desert`, `farmland`, `jungle`), `pp-view/src/theme.rs` | Declares sky, sun, fog, altitude/slope ground layers, relief amplitudes, scatter layers, and optional landmark overrides. Several biome behaviours still branch on `theme.name` strings in Rust (`terrain.rs`, `bake.rs`, `upload.rs`, `landmarks.rs`). |
| Landmarks & life | `pp-world` (`landmarks.rs`, `animals.rs`, `crowds.rs`, `climb_cues.rs`), `pp-godot` (`world/landmarks.rs`, `animals.rs`, `crowds.rs`, `banners.rs`) | Places pinned `route.json` landmarks first, then auto-places theme landmarks on 200 W ride-time cadence (`MIN_BEAT_GAP_S = 55 s`, `MAX_AUTO_LANDMARKS = 14`). Composes `pp_*` manifest meshes with road-corridor clearance, connecting road ribbons, animated herds, climate-matched fan crowds, and climb cues. |
| Scatter | `pp-view/src/scatter.rs`, `pp-godot/src/world/scenery.rs` | Deterministic chunk scatter with noise-warped outer tree taper, outside-of-bend `VistaWindow` clearing, `CourseZone` enclosure/density rules, river/water-table/gallery/branch-road exclusions, and distant `pp_forest_clump_*` layers out to 620 m. |
| Horizon | `pp-godot/src/world/bake.rs`, `upload.rs` | Theme-branched exterior backdrop: alpine annular ridged range + 19 sculpted `pp_massif_*` peaks in two rings + `pp_mount_penguin`; desert sandstone mesa + smoking volcano; farmland open sky. |
| Atmosphere | `pp-world/src/atmosphere.rs`, `pp-godot/src/world/atmosphere.rs` | 30-min solar day + inclined lunar cycle, 8-stage weather cycle, procedural gradient sky, raymarched volumetric cloud dome, valley cloud wisps, stars, moonlight, post-rain rainbow, rain/snow/dust particles, and road wetness/snow shoulders. |
| Async loading | `pp-godot/src/world/{bake,loader,upload}.rs` | Pure-Rust `Send` background bake (`PreparedWorld`) + main-thread time-budgeted upload into a detached `staging_world` + single-frame atomic swap (`generation` + `AtomicBool` cancel). |

---

## 2. What already works and should stay

Do not rewrite these foundations:

1. **Single authoritative `Field::height` with O(1) runtime lookups.** Exact roadbed
   math near the corridor, baked relief outside 192 m, pre-baked `BIAS_CELL_M`
   zone weights, and `opt-level = 3` on `pp-view` / `pp-world` in dev keep
   `./x smoke` inside its `8000 ms` ready budget while guaranteeing zero seam
   cracks between terrain, road ribbons, scatter, and landmarks.
2. **Pure-Rust `bake.rs` → main-thread `loader.rs` + `staging_world` seam.**
   Keeping all heavy geometry and scatter planning `Send` and off the main
   thread, with zero `Gd<T>` objects created on worker threads, is safe and
   eliminates menu lockups.
3. **Deterministic seeds and parity checks.** `chunk_seed` (locked SplitMix64
   contract), `ChunkPlanner` hysteresis and load/unload budgets, and
   `scatter_checksum` / `scatter_road_violations == 0` in `smoke.gd`.
4. **Declarative course logic on `route.json`.** `zones`, `landmarks`,
   `rivers`, `water_table_y`, `galleries`, `crossings` (`style`), `surfaces`,
   `named_segments`, `branch_roads`, and `horizon_bearing_rad` — all optional,
   validated at parse time, and mirrored cleanly by `Course::reversed()`.
5. **Stylized Graphic Travel-Poster art pipeline.** Matte `TERRAIN_SHADER`
   (`diffuse_burley, specular_disabled`, `[road_dist_m, concavity]` UVs,
   drifting cloud shadows, stepped *Firewatch* haze), `tune_prop_materials`
   enforcing full matte props, CC0 `pp_*` Blender kit with buried roots and
   per-shell outward winding checks.
6. **Automated course and visual gates.** `./x course-check --strict`, SVG
   plan/profile review sheets, `./x course-shots`, `./x shots`, and `./x smoke`.
7. **Modular handcrafted course generators.** Thin analytical-closure driver
   (`examples/generate_<id>.rs`) delegating to per-zone modules
   (`examples/<id>/*.rs`), solving loop/Figure-8 closure before scenery tuning.
8. **Living-world primitives.** `CrowdClimate` wardrobes, `PastureHerd`
   animated animals, `plan_climb_cues` hairpin/summit signs, river-proximity
   audio, and surface-aware `Crr`.

---

## 3. World-building rules (promoted from lessons learned)

These lessons from [course-lessons.md](course-lessons.md) and
[course-design.md](course-design.md) should be treated as binding world-building
invariants for every future course, generator, and world-engine change:

| Topic | Binding rule |
| --- | --- |
| **Water tables vs. rivers** | Use one flat `water_table_y` for valley lakes/oases and keep authored `rivers` as short, perpendicular inlet/outlet channels spanning bridges — never run a long narrow river parallel to a road inside a `water_table_y` basin. On `water_table_y` courses, river carving is strictly down-carve-only and submerges low levee strips; even without `water_table_y`, never raise artificial levee berms above natural ground. Reject all terrestrial scatter and non-aquatic landmark props at or below `water_table_y + 0.45 m` (auto landmarks `>= +0.60 m`). Keep rushing gorge creek props under high viaducts perched well above a valley `water_table_y` (`floor > water_table_y + 2.0 m`). |
| **Rock tunnels & Figure-8 crossings** | Grade-separated crossings require `|Δy| >= 10 m` (target `14–20 m`) with the lower leg inside a `RockTunnel` or upper leg on a `Crossing`. Exclude interior `RockTunnel` centerline samples (`start_m + 3 .. end_m - 3`) from `RoadBed` and road banking so the lower leg never pulls the upper hillside down. Never bake fake turf domes onto `pp_rock_tunnel_portal`; let real heightfield terrain wrap the stone wing-walls and cornice. Subdivide only the compact portal ring (`in_tunnel_portal_subdivide_zone`) to `1.0 m` fine sub-quads and cut strictly inside `in_tunnel_portal_hole` — never skip coarse `4 m` quads. |
| **Avalanche galleries** | Place `AvalancheGallery` spans above `snow_full_m` inside continuous `>300 m` cliff zones (`cut_side` + `open-*`), never as an isolated turf lump. Extend the cliff shoulder continuously uphill (`~185 m`) with `~105 m` along-road feathering and `road_segment_distance` switchback protection while leaving the roadway and open valley side untouched. |
| **Viaduct gorges & steep cliffs** | Never cut a deep crossing (`drop_m >= 8 m`) with a 90° vertical `along` cutoff. Sculpt deep viaducts as down-carve-only meandering V/U ravines (`~220 m` perpendicular taper) with `road_segment_distance` protection for neighbouring legs. On steep snow cliffs (`~37°–52°+`), shear snow into triplanar granite using non-periodic FBM — never periodic sine/triangle strata bands that read as zebra stripes. |
| **Branch roads & driveways** | Never emit branch-road or driveway triangles inside the paved main carriageway (`main_dist < 2.25 m`; solve leading edge at `2.32 m`). Keep `render_priority = 2` on main road runs vs `0` on branch spurs so `depth_prepass_alpha` never overdraws main asphalt. Protect `6.0..9.5 m` around banked curves from upward terrain bridging, sample `Field::height` across every spur cross-section with buried tips, and regression-test main ribbon + branch ribbon + chunk mesh together. |
| **Roadside furniture restraint** | Default `>= 60%` of zones to `"furniture": "none"` so the landscape breathes. Keep walls, fences, and parapets brief and single-sided; skip curve guardrails on any side carrying zone furniture; shift roadside crowds to the open side. Place `snow-poles` (slender, airy, single-sided) and `snow-fence` (uphill cut bank) strictly above `snow_full_m` — never in green grass. |
| **Biome climate & clearances** | Audit crowds (`CrowdClimate`), vegetation, furniture, weather (`snow -> dust` in desert), and ambient audio together for every biome so winter parkas never appear in hot climates. Enforce `>= 5.8 m` vertical clearance + chase-camera headroom clamp on covered bridges, truss bridges, tunnels, galleries, and bunting; enforce `>= 12 m` abutment span and `>= 6.5 m` headroom on natural road-spanning arches. Close pasture pens with `pp_fence_gate`. |
| **Horizon framing** | Keep horizon rings strictly exterior to the course bounding radius (`0` interior vertices). Align the hero horizon landmark to `horizon_bearing_rad` (or Km 0 sightline ray) and cradle it with a `±0.22–0.24 rad` saddle/corridor in procedural ridges and massif rings so background peaks frame rather than block the silhouette. |
| **Startup & runtime budget** | Keep `Field::height` O(1) for zone effects (pre-bake onto `BIAS_CELL_M`), gate fine portal/notch meshing behind chunk AABB checks, cap auto landmarks (`MAX_AUTO_LANDMARKS = 14`), cache every glTF through `Catalog`, keep `pp-view`/`pp-world` at `opt-level = 3` in dev, and keep `./x smoke` comfortably under `8000 ms`. |
| **Closed bake vs. endless stream & roster variety** | Closed courses up to ~20 km can bake off-thread cleanly, but long generated routes (`20–100 km`) and endless roads need windowed chunk streaming (see Section 6). Every new built-in course must vary at least **two structural axes** (planform topology, elevation signature, act order) compared with shipped courses — no reskinned Figure-8 clones. |

---

## 4. Proposed world structure: route vs. theme vs. code

Today, several biome-specific choices are split awkwardly across Rust `if theme.name == "..."` checks (`terrain.rs` `farmland`/`desert_mode` uniforms, `bake.rs` alpine/desert/farmland horizon switches, `upload.rs` trail tinting, `landmarks.rs` `is_desert` swaps, and legacy `penguin_pass_*` fallback hooks in `terrain.rs`).

For future courses and biomes, keep ownership strictly separated into three layers:

### A. What `route.json` owns (course-specific topology and narrative)

A route file describes **where the road goes and what happens along it** — never
mesh paths, shader uniforms, or biome asset internals:

- **Geometry & grade:** `segments`, `grade`, `closed`, `kind` (`road` / `trail`).
- **World selectors:** `theme` (biome stem under `godot/themes/`), `mood`, `bots`,
  optional `horizon_bearing_rad`.
- **Hydrology:** optional `water_table_y` and authored `rivers` (short bridge
  channels on water-table basins, or standalone streams).
- **Road engineering:** `crossings` (with `style`), `surfaces`, `galleries`
  (`avalanche-gallery` / `rock-tunnel`), and decorative `branch_roads`.
- **Narrative & pacing:** `zones` (`enclosure`, `cut_side`, `scatter_density`,
  `crowds`, `furniture`), pinned `landmarks` (logical composer ids such as
  `alpine_resort_village`, `shop_row`, `adobe_row`, `lookout_tower`,
  `river_dock`), and `named_segments`.

*Rule of thumb:* If a change only applies to one course's layout or story beats,
it belongs in `route.json` (and its modular generator under
`crates/pp-course/examples/<course>/`), never in a `course.name() == ...` branch
in `pp-godot`.

### B. What Theme JSON (`godot/themes/<biome>.json`) owns (biome look & kit config)

A theme file should be the **single data manifest for a biome**, so adding a new
biome (like `jungle` or a coastal/nordic theme) requires zero hardcoded
`theme.name ==` branches in Rust.

Already in `godot/themes/*.json`:

- `sky`, `sun`, `fog`, `ground` altitude/slope bands, `relief`, `scatter`
  (including distant `pp_forest_clump_*` layers), and `landmarks` (auto-placement
  table).

Proposed additive, backwards-compatible theme fields (all optional with defaults
matching current behaviour):

| Proposed theme block | Replaces current Rust hardcoding in | Example values |
| --- | --- | --- |
| `climate`: `"cold" \| "temperate" \| "hot"` + `snow_becomes_dust: bool` | `CrowdClimate::for_theme_and_elevation`, `atmosphere.rs` desert dust check | `alpine` -> `temperate` (cold above treeline), `desert` -> `hot` + `snow_becomes_dust: true`, `jungle` -> `hot` |
| `ground_style`: `"alpine_meadow" \| "farmland_crops" \| "desert_sand" \| "jungle_canopy"` + `verge_color` + `trail_tint` | `terrain.rs` `farmland` / `desert_mode` uniforms & verge colours; `upload.rs` `desert` trail boolean | Drives `TERRAIN_SHADER` detail branch and verge tint from data instead of theme name |
| `horizon`: `{ kind, hero_id, hero_scale, massif_ids, inner_ring, outer_ring, has_volcano }` | `bake.rs` `if theme.name == "alpine" / "desert" / "farmland"` blocks | `alpine` -> `amphitheatre` + `pp_mount_penguin` + `pp_massif_*`; `desert` -> `mesa_volcano`; `farmland` -> `none` |
| `water`: `{ deep_color, bank_color, dock_tree_id, shore_reed_id }` | `landmarks.rs` `if placer.is_desert { pp_palm_oasis_2 } else { pp_willow_2 }`; hardcoded glacier-teal water shader | Lets desert, alpine, and jungle share one shoreline/dock composer while swapping flora & water tint |
| `audio`: `{ base_ambience, wind_loop, extra_loop }` | Theme-name switches in `pp-view/src/sound.rs` | Keeps biome soundscape declarative beside the palette |

### C. What Rust code owns (engines, composers, and invariants)

Rust owns **generic mechanisms** that read route + theme data:

- `pp-course`: spline math, `Course::reversed`, surface `Crr`, `lint_course`, SVG
  review sheets.
- `pp-world`: `Field`, `GroundPlan`, `ChunkPlanner`, `place_landmarks`,
  `plan_climb_cues`, `Herd`, `Crowd`, `atmosphere`.
- `pp-view`: `Theme` validation, `relief`, `roadbed`, `scatter::plan_chunk`,
  `VistaWindow`, camera/HUD/menu state.
- `pp-godot`: generic `bake.rs` / `loader.rs` / `upload.rs` / `stream.rs`,
  `Catalog` mesh caching, and **data-driven landmark composers** in
  `landmarks.rs` (retiring legacy course fallbacks `penguin_pass_km0_village_landmark`
  and `penguin_pass_hut_landmark` once no route relies on them, and moving
  `desert.json`'s disabled fallback defaults into `desert.json` itself).

---

## 5. Proposed model kit and biome kit rules

All 3D models stay strictly inside [art-direction.md](art-direction.md)
(Stylized Graphic Travel-Poster, matte `roughness >= 0.96`, `specular = 0`,
sRGB albedo `0.18..0.88`, linear `COLOR_0 >= 0.27`, smooth shading by default
with selective `40°–55°` creases, heroic exaggeration) and
[blender-assets.md](blender-assets.md) (Blender 5.3 scripts under
`tools/models/`, buried roots/plinths below `Z = 0`, doorway sub-stairs on new
buildings, `0` inverted closed shells, `origin_at_base: false` and
`lift_m: 0.0`, CC0 in `godot/assets/penguin-pass/`). Do not invent a second art
style.

### Shared material texture discipline

- Reuse the canonical `mat_*.png` / `<material>_<variant>.png` textures in
  `godot/assets/penguin-pass/textures/` (loaded read-only in Blender scripts).
- Vary warmth, weathering, or species tone via smooth `COLOR_0` vertex colours
  instead of minting per-model texture copies.
- Reserve bespoke per-model textures strictly for non-tiling artwork (striped
  awnings, signage, stained glass, road/trail surface decks, or sculpted hero
  heightmaps like `mount_penguin_rock.png`).

### Required `pp_*` kit families per biome

Every biome that ships a handcrafted course or generated preset should satisfy
this checklist before wiring into the course picker:

| Kit family | Contract | Existing alpine kit | Existing desert kit | Existing farmland kit | Gap on `jungle` / future biomes |
| --- | --- | --- | --- | --- | --- |
| **1. Hero trees & mid-flora** | 4–8 opaque silhouettes (zero alpha-card shimmer), buried roots `-1.8..-4.0 m` | `pp_pine_1..8`, `pp_broadleaf_1..5`, `pp_redwood_1..8`, `pp_willow_1..2` | `pp_saguaro_1..2`, `pp_palm_oasis_1..2` | `pp_broadleaf_1..5`, `pp_wheat` | `pp_jungle_1..4` exist; need shoreline/understory variety if a jungle course ships |
| **2. Distant forest clumps** | Ultra-light multi-tree canopy clumps (`125..620 m`, `visibility_m: 1100–1400 m`, buried `-5 m` skirts) to erase the tree-line cutoff | `pp_forest_clump_pine_a/b`, `pp_forest_clump_broadleaf_a` | Not needed (open desert) | `pp_forest_clump_broadleaf_a` | **Missing for `jungle`** (`jungle.json` stops trees at `195 m` with no distant canopy clump) |
| **3. Groundcover & deadwood** | Solid 3D tufts/shrubs (`-0.45 m` roots) + dead snags/bushes | `pp_grass_1..2`, `pp_fern`, `pp_shrub_alpine_a/b`, `pp_shrub_flowering`, `pp_flowers_alpine_a/b`, `pp_dead_tree_alpine_1..2`, `pp_dead_bush_alpine` | `pp_desert_sage`, `pp_dead_tree_desert_1..2`, `pp_dead_bush_desert_1..2` | `pp_grass_1..2`, `pp_wheat`, shared deadwood | `jungle.json` reuses `pp_fern`, `pp_shrub_flowering`, `pp_grass_1..2` |
| **4. Rocks & cliff ribs** | 6 archetypes (`block_a/b`, `crag`, `slab`, `cluster`, `cobble`) + large cliff ribs (`-5.5 m` skirts) | `pp_rock_*_{granite,basalt}`, `pp_cliff_granite_a/b` | `pp_rock_*_{sandstone,granite}`, `pp_cliff_sandstone_a` | Optional sparse rocks | `jungle.json` reuses basalt/granite rocks; no mossy cliff rib yet |
| **5. Water & shoreline kit** | Snappable gorge water (`pp_pond`, `pp_creek`, `pp_waterfall`, `pp_creek_tunnel`) + shoreline (`pp_reeds`, `pp_dock_boat`, `pp_quay_wall`, `pp_watermill`) + biome dock tree | Full alpine + Millbrook water kit (`pp_willow_2` dock tree) | Reuses `pp_reeds`, `pp_dock_boat`, `pp_quay_wall` (`pp_palm_oasis_2` dock tree) | Uses shared creek/bridge kit if authored | Needs theme-driven `water.dock_tree_id` & tint |
| **6. Bridges, tunnels & galleries** | Shared ridable span set (`pp_bridge`, `pp_viaduct`, `pp_bridge_covered`, `pp_bridge_truss`, `pp_rock_tunnel_{portal,bay}`, `pp_avalanche_gallery_bay`); `>= 5.8 m` headroom | Full set | Reuses stone/covered/truss bridges + rock tunnel + `pp_sandstone_arch` (`>= 6.5 m` headroom) | Reuses shared bridge styles | Reuses shared bridge/tunnel set |
| **7. Town & rural architecture** | Snug ride-through slabs (`pp_sidewalk_slab`, `pp_plaza_slab`), 2–4 buildings + hero spire, street furniture (`pp_street_lamp`, `pp_market_stall`, `pp_bench_planter`, `pp_bunting_span`, `pp_fountain`), rural/road-network kit (`pp_fence` + `pp_fence_gate`, `pp_stone_wall`, `pp_road_junction_sign`, `pp_road_barrier_gate`, `pp_snow_fence`, `pp_snow_pole_marker`) | [alpine-village.md](alpine-village.md) + Millbrook town + Pass 2 alpine resort/gondola/chapel/summit kit | Arroyo adobe kit (`pp_adobe_*`, `pp_mission_belltower`, `pp_desert_watertower`, `pp_windmill_pump`, `pp_lookout_tower`) + shared slabs/furniture | `pp_abandoned_*` 7-mesh kit + `pp_farmhouse`, `pp_winery`, `pp_fence` | **Missing for `jungle`** (`jungle.json` has `"landmarks": []`) |
| **8. Horizon kit** | Strictly exterior backdrop + optional hero peak/massifs | Annular ridged range + 19 `pp_massif_*` + `pp_mount_penguin` | Sandstone mesa + smoking volcano | Open sky | **Missing for `jungle`** (falls back to alpine-shaped generic peak unless configured) |
| **9. Climate crowds & herds** | `CrowdClimate` (`Cold` / `Temperate` / `Hot`) across 14 `pp_fan_*` + 4 `pp_cow_*`/`pp_sheep`/`pp_pig` | Cold (above snowline) + Temperate (valley) + alpine herds | Hot/Desert wardrobe | Solitary (`crowds: none`) or Temperate + farmland pastures | Needs `jungle` -> `CrowdClimate::Hot` mapping |

---

## 6. Generated-world gaps

Handcrafted built-in courses have pulled well ahead of generated worlds. Five
concrete gaps remain between the two paths:

1. **Finite generated routes still bake the whole loop up front.**
   `prepare_closed_world` (`crates/pp-godot/src/world/bake.rs`) computes every
   corridor chunk, the full far mesh, and every scatter instance for the entire
   course before the swap. That works for 6–18 km routes, but scales linearly
   with route length — a 40–100 km generated loop builds thousands of chunks
   and stalls memory/bake time unnecessarily, even though `ChunkPlanner` already
   supports wrapped closed loops (`Route::length_m() -> Some(len)`).
2. **Generated picker rows still use v1 robotic geometry.**
   `default_choices()` in `crates/pp-session/src/course_sel.rs` calls v1
   `pp_routegen::generate` (single-sign convex polygons for Flat/Rolling/Desert
   and parallel combs for Mountain). `pp_routegen::generate_organic` already
   exists and passes `./x course-check` with zero errors, but is not yet exposed
   in `CourseChoice` or the picker (while keeping v1 seeds locked).
3. **Endless Road omits landmarks, bots, segments, and horizon polish.**
   `EndlessWorld` (`crates/pp-godot/src/world/stream.rs`) streams terrain,
   scatter, and the road ribbon, but currently skips landmarks, bots/peloton,
   timed segments/arches, climb cues, fish arches, crossings/rivers, and
   exterior horizon silhouettes. In addition:
   - `CourseChoice::Endless` is hardcoded to the `"alpine"` theme
     (`course_sel.rs`), with no biome choice.
   - Mid-ride `Field` slides run `field_from_samples_streaming` + `pp_world::plan`
     synchronously on the main thread (staggered off load/unload frames, but
     still a main-thread CPU spike on Steam Deck).
4. **Course picker uses fixed distances and preset rows.**
   `default_choices()` hardcodes 14 rows (`Rolling 5/10/20 km`, `Desert 10/20 km`,
   `Mountain 10 km`, `Flat 10 km`, two `10 km` trails, one `Endless` row).
   Players can reroll a seed, but cannot choose an arbitrary distance (within
   `pp-routegen`'s `2..=100 km` range), pick a biome (`alpine`, `desert`,
   `farmland`, `jungle`), or toggle organic v2 generation.
5. **Cold upload hitches and unfinished `jungle` biome wiring.**
   - Smoke runs recorded `max_upload_frame_ms = 818` during the first switch to
     `farmland` due to cold glTF parsing inside upload steps; tighter per-model
     budget checks during `WorldUploader::step` are still open (slice W3).
   - `godot/themes/jungle.json` ships scatter for `pp_jungle_1..4`, but has
     `"landmarks": []`, no distant `pp_forest_clump_jungle_*`, no
     `TERRAIN_SHADER` jungle profile, no horizon config, and no `CrowdClimate`
     or picker entry.

---

## 7. Sliced migration plan

Each slice owns one concern and leaves the workspace green (`./x typecheck`,
`./x lint`, crate tests, `./x smoke`, and `./x shots` on visual slices). Follow
`AGENTS.md` rule 12 (one slice per worker; visual/3D/shader/layout slices go to
`gemini-4-neon-high`, small mechanical Rust/JSON slices to a coding worker).

| Slice | Concern | Key files | Worker class | Depends on |
| --- | --- | --- | --- | --- |
| **W1. Data-driven theme metadata** | Add optional `climate`, `ground_style`, `horizon`, `water`, and `audio` blocks to `pp-view/src/theme.rs` with defaults matching current behaviour; populate `alpine.json`, `desert.json`, `farmland.json`, `jungle.json`. | `crates/pp-view/src/theme.rs`, `godot/themes/*.json` | Coding | None |
| **W2. Remove `theme.name` branching in world builders** | Drive `TERRAIN_SHADER` style, `CrowdClimate`, `horizon` selection, `water` dock tree/tint, and trail tint from `Theme` fields instead of `if theme.name == "..."`. Retire legacy `penguin_pass_km0_village_landmark` / `penguin_pass_hut_landmark` once confirmed unused by any route. Move `desert.json` fallback landmark defaults into `desert.json`. | `crates/pp-world/src/crowds.rs`, `crates/pp-godot/src/world/{terrain,bake,upload,landmarks}.rs`, `godot/themes/desert.json` | Coding (visual verify if shader touched) | W1 |
| **W3. Upload frame-budget tightening** | Pace cold `Catalog` glTF loads inside `WorldUploader::step` (one cold mesh load per budget check) so theme switches stay under ~16 ms/frame instead of ~800 ms spikes. | `crates/pp-godot/src/world/loader.rs`, `crates/pp-godot/src/assets.rs` | Coding | None |
| **W4. Opt-in organic v2 generator in `CourseChoice` & picker** | Add an opt-in organic generator mode (keeping v1 `CourseChoice::Generated` / `Trail` seeds and fingerprints locked) plus theme & distance controls in `pp-session` / `pp-view` (`shell.rs`). | `crates/pp-session/src/course_sel.rs`, `crates/pp-view/src/shell.rs`, `crates/pp-godot/src/screens.rs` | Coding (+ Gemini if UI layout changes) | None |
| **W5. Windowed chunk streaming for long closed loops** | Allow closed courses above a length threshold (e.g. `> 20 km`) to drive terrain & scatter through `ChunkPlanner` (which already wraps closed loops) instead of baking all chunks up front, while keeping a lightweight far/horizon shell. | `crates/pp-godot/src/world/{stream,bake,loader,mod}.rs` | Coding | W2 |
| **W6. Background sliding `Field` for `EndlessWorld`** | Move mid-ride `field_from_samples_streaming` + `pp_world::plan` off the main thread in `EndlessWorld` using the same `Send` worker pattern as `loader.rs`, and allow `CourseChoice::Endless` to carry a `theme` field. | `crates/pp-session/src/course_sel.rs`, `crates/pp-godot/src/world/stream.rs` | Coding | W2 |
| **W7. Windowed landmarks, climb cues, & segments on Endless** | Add deterministic section-window landmark placement (`EndlessRoute` 2 km sections), roadside climb cues, optional bots, and rolling sprint/climb beats so Endless Road feels inhabited rather than empty. | `crates/pp-world/src/{landmarks,climb_cues}.rs`, `crates/pp-godot/src/world/stream.rs`, `crates/pp-session/src/session.rs` | Coding | W6 |
| **W8. Complete the `jungle` biome kit (1 model × 1 pass per worker)** | Author missing `pp_forest_clump_jungle_*`, mossy basalt cliff rib, and jungle town/ruin/horizon props under `tools/models/` (following `art-direction.md`, `blender-assets.md`, and `mat_*.png` reuse), then wire into `jungle.json` and `TERRAIN_SHADER`. | `tools/models/*.py`, `godot/assets/manifest.json`, `godot/themes/jungle.json`, `crates/pp-godot/src/world/terrain.rs` | Gemini 4 Neon (1 model × 1 pass per worker) | W1, W2 |
| **W9. Next handcrafted flagship course** | Author a new built-in course (e.g. jungle canopy pass or coastal headland loop) that varies at least two structural axes (topology + elevation signature + act order) from all four shipped routes, passing `./x course-check --strict` and `./x course-shots`. | `crates/pp-course/examples/generate_<id>.rs`, `godot/routes/<id>/route.json`, docs | Gemini 4 Neon (layout/visual) + Coding (wiring) | W2 (and W8 if jungle) |

---

## 8. What this proposal does not change

- **Shipped built-in courses stay byte-stable.** `godot/routes/penguin_pass/route.json`,
  `millbrook_crossing/route.json`, `redrock_caldera/route.json`, and
  `lonely_road/route.json` are not modified by any architecture cleanup unless a
  later task explicitly asks to revise a course.
- **v1 `pp_routegen::generate` stays locked.** Existing shared seeds and the six
  published FNV-1a fingerprints in [route-generator.md](route-generator.md)
  remain byte-for-byte identical.
- **`chunk_seed` stays locked.** The SplitMix64 bit-mix in `pp-world` remains a
  permanent compatibility promise ([world-chunks.md](world-chunks.md)).
- **Art direction and Blender contracts stay unchanged.** All new models follow
  [art-direction.md](art-direction.md) and [blender-assets.md](blender-assets.md)
  as written; this proposal standardizes biome kit coverage without changing the
  visual style.
- **No engine, route, `AGENTS.md`, or `README.md` edits happen in this slice.**

---

## 9. Open decisions for the owner

Before scheduling Slices W4–W9, confirm these product and scope choices:

1. **Course picker UX for generated routes (W4):** Should the picker replace the
   9 fixed generated rows (`Rolling 5/10/20 km`, `Desert 10/20 km`, etc.) with a
   compact generator card (`Terrain` + `Theme` + `Distance 2–100 km` + `Road/Trail`
   + `Seed` + `Organic v2` default), or keep preset rows and add a "Custom
   generated…" entry?
2. **Closed-loop streaming threshold (W5):** Should all closed courses eventually
   stream chunks via `ChunkPlanner` (unifying the closed and endless renderers),
   or only courses longer than ~20 km so the four shipped handcrafted routes keep
   their proven one-shot bake?
3. **Endless Road scope (W7):** Should Endless Road stay strictly solitary
   (no bots, pure endless cruise) or allow optional pace bots and rolling
   auto-segments?
4. **Next biome priority (W8–W9):** Should the next full biome kit and flagship
   course finish `jungle` (`godot/themes/jungle.json` already exists), or target
   a new biome (e.g., coastal headland / Mediterranean or Nordic fjord)?
5. **Retiring `penguin_pass_*` legacy fallback hooks (W2):** `penguin_pass`
   already pins `village` and `hut` in `route.json`. Should the legacy Rust
   fallback hooks in `terrain.rs` be deleted outright, or kept for any older
   third-party `user://routes/` copies of Penguin Pass?
