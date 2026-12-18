# Flagship Penguin Pass (25 km)

Replace the current 5 km / 169 m dev loop (`godot/routes/penguin_pass/route.json`)
outright with a **25 km flagship alpine pass** (~800 m ascent, ~55–75 min at
200 W), built from the ground up to match [art-direction.md](art-direction.md).

The core ride: start in a warm, charming alpine valley village with Mount
Penguin looming ahead; climb 10 km of switchbacks and soaring high stone viaducts
above wispy valley clouds; crest a dramatic pass saddle nestled *below* taller
snow-capped peaks; plunge down a sweeping descent over a waterfall gorge; and
sprint back through the valley village to the start/finish arch.

## Visual targets (2D concepts, not screenshots)

These files are **2D visual targets, not screenshots of the current game** (same
convention as [art-direction.md](art-direction.md)).

![Valley village at Km 0](img/art/concept-valley-village.jpg)

*Valley village (Km 0):* timber-and-stone start/finish arch, alpine chalets, low
stone walls, solid-tiered matte pines, low stone creek bridge (`pp_bridge`), and
Mount Penguin centred on the horizon.

![High pass viaduct and Mount Penguin](img/art/concept-high-viaduct-mount-penguin.jpg)

*High pass viaduct & Mount Penguin (Km ~12.5):* tall Landwasser-style multi-arch
stone viaduct (`pp_viaduct`) over a deep turquoise gorge and low valley clouds,
framing the monumental faceted granite **Mount Penguin** peak carved directly
into the rock strata, flanked by taller snow peaks.

![Pass saddle and switchbacks](img/art/concept-pass-saddle-overview.jpg)

*Pass saddle & switchbacks (Km ~14):* stone summit refuge hut (`pp_hut`), winding
charcoal switchbacks and viaduct dropping into the cloud sea below, surrounded
by taller jagged alpine peaks.

## Route architecture (25 km closed loop)

| Metric | Target |
| --- | --- |
| Lap length | `25,000 m` (±10 m) closed loop |
| Total ascent | `780–850 m` (equals descent) |
| Elevation range | `0 m` (valley village datum) to `~800–850 m` (pass saddle) |
| Grade envelope | `−10.5%` to `+11.0%` (smooth transitions, no step discontinuities; minimum hairpin radius `>= 36–44 m`; generous plan clearance so stacked switchbacks read cleanly without colliding roadbeds) |
| Estimated ride time at 200 W (75 kg + 9 kg) | ~60–70 minutes |

| Act | Distance (km) | Elevation (m) | Grade | Key visual & gameplay beats |
| --- | --- | --- | --- | --- |
| 1. **Valley Base** | 0.0–3.5 | 0 → 25 | 0–2% | Timber-and-stone start/finish arch, alpine village chalets, low stone walls, meadow grass, valley creek bridge (`pp_bridge` at ~120 m), clear sightline straight toward Mount Penguin. |
| 2. **Lower Forest Switchbacks & Gorge Viaduct** | 3.5–8.0 | 25 → 380 | 6–8.5% with 4% hairpin breathers | Pine-lined switchbacks looking down over the shrinking valley; **Viaduct #1** (~7.0 km, ~350 m elevation, 36–48 m span, 22–28 m gorge drop, gentle 1–2% crossing breather). |
| 3. **Upper Alpine Hairpins & High Pass Viaduct** | 8.0–13.5 | 380 → 820 | 7.5–11% with hairpin breathers | Climb breaks above the treeline and wispy valley cloud layer (~450 m); faceted granite cliff outcrops, scree, and snow patches replace dense forest; **Viaduct #2** (~12.2 km, ~730 m elevation, 45–55 m span, 28–35 m drop) framing **Mount Penguin** dead ahead before the final 10–11% kick. |
| 4. **Pass Saddle & High Ridge** | 13.5–15.5 | 800–840 | rolling ±4–5% | Alpine saddle flanked by peaks rising to `1,300–1,800 m` (mountains always higher than the rider); stone summit refuge (`pp_hut` with warm glowing window), pass marker, sweeping views down the switchbacks and cloud sea. |
| 5. **Sweeping Descent & Valley Sprint** | 15.5–25.0 | 820 → 0 | −6% to −10.5%, then 0% final 2 km | Fast sweeping bends, **Viaduct / Bridge #3** (~19.0 km, ~420 m elevation) crossing a waterfall gorge (`pp_waterfall`), dropping back into the pine forest and flat 2 km valley sprint through the village to the start/finish arch. |

## Signature landmarks and world features

### Mount Penguin (Penguin Rushmore)

Monumental faceted granite mountain peak (`tools/models/pp_mount_penguin.py` or
combined horizon/landmark asset) sculpted in the exact angular cleavage grammar of
`pp_rocks`—noble, architectural carved penguin bust emerging naturally from the
rock strata with snow on its crown and shoulders, never a glossy or cartoonish
statue. Placed north/west of the pass saddle (`~1,500–1,700 m` peak elevation) so
it is visible from Km 0 in the valley, grows closer on every switchback, and
looms directly behind Viaduct #2.

### Taller surrounding mountain amphitheatre

Upgrade `build_horizon_mesh` (`crates/pp-godot/src/world/bake.rs`) from a single
alpine snow horn to a multi-peak faceted mountain ring (`1,200–1,800 m` summits)
catching stepped aerial haze bands so the rider is always inside a pass below
higher mountains.

### Two bridge classes (`crossings` contract)

- *Valley Creek Bridge (`pp_bridge`):* existing 11.6 m single stone arch,
  `drop_m = 2.15 m`, with `pp_creek_tunnel → pp_creek → pp_creek_tunnel`.
- *Alpine Stone Viaduct (`pp_viaduct`, new):* 36–55 m multi-arch
  Landwasser-style stone viaduct (3–5 tall arches, tapered stone piers dropping
  20–35 m into a deep notched gorge with turquoise stream/rock floor below).
  Extend bridge selection in `crates/pp-godot/src/world/bake.rs` / `upload.rs`
  (driven by crossing `length_m` and `drop_m`, or an optional crossing style
  field on `Crossing` in `pp-course` if needed) so both bridge classes live
  cleanly in `route.json`.

### Stylized clouds (high sky + valley cloud deck)

- High flat-shaded graphic cloud bands/puffs drifting slowly across the procedural
  gradient sky (zero photoreal HDR panorama).
- Thin translucent valley cloud wisps hovering around `~420–480 m` elevation so
  climbing above mid-pass literally lifts the rider above the clouds.

### Charming valley village (Km 0)

Modular alpine village kit specified in [`alpine-village.md`](alpine-village.md),
sharing `pp_hut`'s stone/timber/plaster matte travel-poster contract:

- Grand timber-and-stone **start/finish arch** (`pp_start_arch`),
- Village houses (`pp_house_1`, `pp_house_2`), alpine chapel/church (`pp_church`),
  valley farmhouse (`pp_farmhouse`), and hillside winery (`pp_winery`),
- Modular dry-stone roadside walls (`pp_stone_wall`) and carved village square
  fountain (`pp_fountain`).

## Prop & shader rework (alignment with `art-direction.md`)

Checklist of visual upgrades needed across the alpine world:

- **Sky & Atmosphere:** disable `kloppenheim_06_puresky` HDR in
  `godot/themes/alpine.json` (`"panorama": "none"`), tune
  `ProceduralSkyMaterial` + `crates/pp-world/src/atmosphere.rs` to the
  [art-direction.md](art-direction.md) Alpine day & golden-hour hex palettes,
  add stylized graphic clouds and cool slate shadow tint.
- **Terrain Shader:** shift `TERRAIN_SHADER` (`crates/pp-godot/src/world/terrain.rs`)
  off tiled photo grass/gravel to matte colour-graded altitude/slope bands with
  soft low-frequency macro variation and stronger stepped aerial haze; keep crisp
  faceted distant hills/peaks.
- **Trees & Foliage (`tools/models/pp_pines.py` + new valley plants):** rework
  conifers from noisy alpha-cutout needle cards to bold, opaque solid-mesh tiered
  matte boughs (zero alpha-scissor overdraw, zero 800p shimmer); add stylized
  matte meadow grass clumps and valley broadleaf trees to retire remaining
  Quaternius scatter.
- **Rocks (`tools/models/pp_rocks.py`):** keep the existing cleaved fracture-plane
  geometry, tune granite/basalt textures to [art-direction.md](art-direction.md)
  hexes, and add large **cliff-buttress outcrops** (4–12 m tall) for switchback
  cuts and viaduct gorges.

## Phased implementation plan

Each phase is verified with `./x typecheck`, `./x lint`, crate tests,
`./x smoke`, and `./x shots` reviewed against [art-direction.md](art-direction.md).

### Phase 1 — Sky, Matte Terrain & Clouds (Done)

- [x] Procedural gradient sky (`"panorama": "none"`), tuned Alpine/Desert/Farmland palettes (`godot/themes/*.json`, `crates/pp-world/src/atmosphere.rs`).
- [x] Matte colour-graded `TERRAIN_SHADER` with stepped cool aerial haze (`crates/pp-godot/src/world/terrain.rs`).
- [x] Drifting flat-shaded sky clouds + valley cloud wisps (`crates/pp-godot/src/world/atmosphere.rs`) and HDR-only bloom (`crates/pp-godot/src/world/mod.rs`).

### Phase 2 — Alpine Prop, Village & Architecture Rework (Done)

- [x] Solid-tiered matte `pp_pine_1..5`, `pp_broadleaf_1..2`, `pp_grass_1..2`, undergrowth kit (`pp_shrub_*`, `pp_fern`, `pp_flowers_*`, `pp_desert_sage`).
- [x] Tuned `pp_rock_*` + cliff buttresses (`pp_cliff_granite_a/b`, `pp_cliff_sandstone_a`), 44 m `pp_viaduct`, and monumental `pp_mount_penguin`.
- [x] Translucent glowing 3D origami fish (`pp_fish`, `pp_fish_gold`), grounded road props (`pp_milestone`, `pp_delineator`, `pp_segment_arch`, `pp_finish_arch`), and full [`alpine-village.md`](alpine-village.md) kit (`pp_start_arch`, `pp_house_1..2`, `pp_church`, `pp_farmhouse`, `pp_winery`, `pp_stone_wall`, `pp_fountain`).
- [x] Registered in `godot/assets/manifest.json`, wired into `alpine.json` / `desert.json` / `build_village_models`, and fixed Godot 4.7 `GLTFDocument` `surface 0` vertex-colour flag in `crates/pp-godot/src/assets.rs`.

### Cleanup Pass — Remove All External Downloaded 3D Models (Done)

- [x] Author stylized Blender desert flora (`pp_saguaro_1`, `pp_saguaro_2`, `pp_desert_arch` in `tools/models/pp_desert_flora.py`) to retire Quaternius `dead_tree_*` and Kenney `cactus_*`.
- [x] Extend deep buried bedrock skirts below `glTF Y = 0.0 m` (`-0.5 m` cobbles, `-1.6 m` rocks, `-5.5 m` cliffs; `origin_at_base: false`, `lift_m: 0.0`) on all 21 `pp_rock_*` and `pp_cliff_*` meshes in `tools/models/pp_rocks.py` so no undersides or flat edges ever float on steep hillsides.
- [x] Delete `godot/assets/third_party/quaternius-stylized-nature/` and `godot/assets/landmarks/` completely so zero external 3D models remain in the repo or exports (retaining only Polyhaven/AmbientCG ground/asphalt surface textures).
- [x] Remove all deleted external model entries from `godot/assets/manifest.json`, switch `farmland.json` & `desert.json` scatter and all landmark builders in `crates/pp-godot/src/world/landmarks.rs` exclusively to `penguin-pass` `pp_*` models, and update `docs/assets.md`.

### Phase 3 — Mount Penguin, Mountain Amphitheatre & High Viaducts (Done)

- [x] Place `pp_mount_penguin` prominently on the alpine horizon and upgrade `build_horizon_mesh` (`crates/pp-godot/src/world/bake.rs`, `upload.rs`) into a multi-peak faceted mountain amphitheatre rising to `1,200–1,800 m`.
- [x] Extend `PreparedBridge` / `upload_bridge` / `notches_for_crossings` / `crossing_water_pieces` (`bake.rs`, `upload.rs`, `terrain.rs`) to auto-select `pp_viaduct` for tall/long crossings (`length_m >= 26.0` or `drop_m >= 12.0`) with deep notched gorges and open canyon water instead of low creek culverts.
- [x] Tune the `~450 m` valley cloud wisps (`crates/pp-godot/src/world/atmosphere.rs`) so climbing above mid-pass rises above the clouds.

### Phase 4 — 25 km Flagship `penguin_pass` Route & Multi-Section Shot Validation (Next)

`crates/pp-course/examples/generate_penguin_pass.rs`,
`godot/routes/penguin_pass/route.json`, `crates/pp-course`, `crates/pp-session`,
`crates/pp-godot`:

- [x] Replace `godot/routes/penguin_pass/route.json` with the 25 km closed loop
  (valley village + 7-leg switchback climb + valley bridge + 3 high stone
  viaducts + rolling pass saddle + 5-leg sweeping descent + valley return;
  24 992.7 m, 823.5 m ascent, 60 m / 84 m hairpins, 120 m plan clearance).
- [x] Place the charming Km 0 valley village cluster (`pp_house_1..2`, `pp_church`,
  `pp_farmhouse`, `pp_winery`, `pp_fountain`, `pp_stone_wall`) and summit refuge
  (`pp_hut`) at the pass saddle, enforce the hard per-child road-corridor
  clearance invariant (`>= 7.5 m + footprint_radius * scale`), restore wooden
  pasture fences (`pp_fence`, `pp_fence_post`), keep alpine `HorizonPeak`
  strictly outside the course radius, and pitch viaduct decks flush with sloped
  crossings.
- [x] Confirm chunk build/streaming performance on a 25 km closed loop (`446`
  chunks, `ready = 7.6 s` debug, `avg = 6.9 ms` / ~145 FPS on AMD RADV,
  `PENGUIN_PASS_SMOKE_OK` clean).
- [x] Update affected unit tests and docs:
  - `crates/pp-course/src/course.rs` length/grade/ascent/crossing/clearance tests
    updated to 25 km / 823.5 m / 120 m plan clearance,
  - `crates/pp-segments/src/segment.rs` and `crates/pp-session/src/play.rs`
    climb segment tests updated to `6 744–11 322 m`,
  - `crates/pp-world/src/{route,planner}.rs` and [world-chunks.md](world-chunks.md)
    updated to 25 km (`prime = 50`, `max_loaded = 59`),
  - Verify `records.toml` stays safe across the length change
    (`Records::efforts("penguin_pass", length_m)` keys efforts against course
    length so old 5 km records do not corrupt 25 km PRs),
  - Update [course.md](course.md), [segments.md](segments.md), and
    [README.md](../README.md) player summary.
- [x] Capture and visually validate screenshots across multiple sections of the
  25 km track (Km 0 Valley Village & Start Arch, Valley Creek Bridge, Mid-Climb
  Viaduct #1, Upper Climb Snowfield, Summit Viaduct #2, Pass Saddle & `pp_hut`,
  and Sweeping Descent Gorge Viaduct #3) plus `./x shots` (`millbrook-ride`,
  `gravel-title`, `gravel-ride`, `desert-ride`).