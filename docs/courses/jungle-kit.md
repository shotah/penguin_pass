# Jungle biome kit

> **Status:** **Done (N6 + N7 buildout).** Theme, manifests, kits,
> `jungle_canopy` terrain shader, ancient Mayan flagstone Temple Road shader,
> tropical audio (`jungle-canopy`, `jungle-wildlife`, periodic `jungle-bird`
> canopy calls), valley `water_table_y` + R→L bridge inlet, faceted kapok/fig
> umbrella crowns, sharpened karst massifs, bespoke tropical start arch
> (`pp_start_arch_jungle`), and Lost Temple City pieces
> (`pp_jungle_ruin_wall`, `pp_jungle_ruin_sanctuary`, `pp_jungle_ruin_plaza`)
> are wired on Welcome to the Jungle (`welcome_to_the_jungle`), including the
> `"Temple Run"` sprint through a 90° 4-way flagstone Temple Crossroads.

## Purpose and biome identity

**Tropical Rainforest Karst & River Valley.** The kit unifies what
`godot/themes/jungle.json` already promises: teal sky, kapok / palm / fig /
palmetto scatter at roughly 220 m relief, and a humid valley read.

Break green soup with laterite verges, mossy karst, carved ruin stone,
palm thatch, and restrained terracotta blooms. The rider silhouette and
charcoal road stay on hierarchy layers 2–3; canopy, cliffs, and massifs
sit behind and above them.

Welcome to the Jungle (`welcome_to_the_jungle`) is the built-in loop
that uses `jungle`. Kit finishing and visual review of that course
remain open. This spin-off still does not own the flagship layout.

Binding references: [art-direction.md](../art-direction.md),
[blender-assets.md](../blender-assets.md), [assets.md](../assets.md),
[world.md](../world.md) horizon and terrain sections,
[world-building.md](../world-building.md) Section 8 (model and biome kit
rules), [sound.md](../sound.md).

## Binding docs and worker rules

| Role | Who | Owns |
| --- | --- | --- |
| Meshes, Blender scripts, textures, concept art, shader look, terrain look, amphitheatre horizon colours, art-direction palette tables and concept stills, `./x shots` judgement | `grok-5-beta-high` only | `tools/models/*.py`, glTF, pack licences; visual slices on `bake.rs` (amphitheatre colours), `terrain.rs` / `terrain.gdshader`; jungle tables and stills in `art-direction.md` |
| Mechanical JSON, manifest, kit wiring, dock-tree pair plumbing, tropical audio profile plumbing, tests | Coding workers | `godot/assets/manifests/*.json`, `godot/themes/jungle.json`, `godot/kits/*.json`; `upload.rs`, `loader.rs`, `theme.rs`, `kit_ops.rs`, `sound.rs` data paths |
| Docs | Matching slice owner | This file, `world.md`, `sound.md`, `assets.md` (coding); palette embed in `art-direction.md` (Wave 0b, visual worker) |

Rules:

> The per-model worker splits in this plan are historical. Current practice
> allows a related family in one pass and shows the user a draft first
> ([`.cursor/rules/do-the-work.mdc`](../../.cursor/rules/do-the-work.mdc)).

- One model or related family per pass; keep draft and final apart.
- Two workers never edit the same script path in the same wave. Each new mesh id owns one `tools/models/<id>.py` (Wave 1 is the exception: sequential edits to shared `tools/models/pp_jungle.py`). Rebuilds keep the adopted script path (`pp_jungle_clumps.py`, `pp_cliff_moss.py`, `pp_massif_jungle.py`, `pp_jungle_dock.py` for `dock_1` only).
- A later mesh worker may **import** helpers from an earlier sibling script read-only; it must **not** rewrite that sibling file.
- Wave 1 tree revisions are **complete** on `tools/models/pp_jungle.py`: `pp_jungle_1`–`pp_jungle_4` **accepted** (sequential, one id per worker). Wave 2 clump rebuilds may start.
- No `theme.name == "jungle"` branches in engine crates. Behaviour reads theme fields and catalogue ids.
- A landmark layout that uses existing kit ops does not add a Godot composer.
- Keep texture filenames `jungle_bark.png` and `jungle_foliage.png`.

## Adopted catalogue ids

Visual review wired draft ids already present in
`godot/themes/jungle.json`, `godot/kits/*.json`, and
`godot/assets/manifests/*.json`. Rebuild failed exports **in place** (same id,
same manifest row); author only the missing pair mates. Do not edit manifests in
mesh-only waves — coding registers exports after acceptance.

| Adopted id | Script | Status |
| --- | --- | --- |
| `pp_jungle_clump_a` | `tools/models/pp_jungle_clumps.py` | On disk and in `trees.json`; theme scatter past **125 m** |
| `pp_jungle_clump_b` | `tools/models/pp_jungle_clump_b.py` | On disk and in `trees.json`; paired with clump_a in theme scatter |
| `pp_cliff_moss_a` | `tools/models/pp_cliff_moss.py` | On disk and in `rocks.json`; theme cliff scatter |
| `pp_cliff_moss_b` | `tools/models/pp_cliff_moss_b.py` | On disk and in `rocks.json`; paired with clump_a on slopes |
| `pp_jungle_dock_1` | `tools/models/pp_jungle_dock.py` | **PASS** — keep accepted mesh |
| `pp_jungle_dock_2` | `tools/models/pp_jungle_dock_2.py` | On disk; `Theme.water.dock_tree_pair_id` |
| `pp_massif_jungle_ridge` | `tools/models/pp_massif_jungle.py` | On disk; `horizon.massif_ids` |
| `pp_massif_jungle_spire` | `tools/models/pp_massif_jungle_spire.py` | On disk; `horizon.massif_ids` |
| `pp_jungle_hero_peak` | `tools/models/pp_jungle_hero_peak.py` | On disk; `horizon.hero_id` |

Jungle trees, canopy clumps, and dock mangroves register in
`godot/assets/manifests/trees.json`; mossy cliff ribs and horizon massifs
(including jungle ridge meshes) register in `godot/assets/manifests/rocks.json`.

## Visual review status

| Asset | Verdict |
| --- | --- |
| `docs/img/art/concept-jungle-golden.jpg` | **PASS** |
| `docs/img/art/concept-jungle-day.jpg` | **PASS** — regenerated still accepted on independent re-review |
| `pp_jungle_1` (kapok) | **PASS** / accepted (second polish passed independent re-review). `trees.json`: **3508** tris, `height_m` **23.781** (AABB), footprint **10.651 m**, buried **-2.80 m** |
| `pp_jungle_2` (coconut palm) | **PASS** / accepted (independent visual review) |
| `pp_jungle_3` (strangler fig) | **PASS** / accepted (independent visual review) |
| `pp_jungle_4` (palmetto) | **PASS** / accepted (independent visual review) |
| Wave 1 hero trees | **Complete** — `pp_jungle_1`–`pp_jungle_4` accepted; Wave 2 clump rebuilds may start |
| `pp_jungle_dock_1` / `pp_jungle_dock_2` | On disk; theme water table and dock kit use the pair id |
| `pp_jungle_clump_a` / `pp_jungle_clump_b` | On disk; theme distant clump scatter |
| `pp_cliff_moss_a` / `pp_cliff_moss_b`, `pp_massif_jungle_*`, `pp_jungle_hero_peak` | On disk; theme scatter and horizon fields wired |

Alpine `pp_hut` and `pp_stone_wall` must **not** ship in jungle landmark kits.
Current `jungle_stilt_village` and `jungle_ruin` kits are temporary scaffolding
until real architecture meshes replace placeholder props.

## What already exists

- `godot/themes/jungle.json` — full target stem: `climate.base` `hot`,
  `ground_style` `jungle_canopy`, tropical audio, `valley_cloud_opacity` **0.40**,
  amphitheatre horizon with `pp_jungle_hero_peak` and jungle massif ids, water
  dock pair `pp_jungle_dock_1` / `pp_jungle_dock_2`, understory and basalt-only
  scatter whose valley floors reach `-220 m`, and landmark rows for every kit
  under `godot/kits/jungle_*.json`. Mossy slope and cliff moss stay high-only.
- `pp_jungle_1`–`pp_jungle_4` — kapok, coconut palm, strangler fig, palmetto in
  `trees.json` with `jungle_bark.png` / `jungle_foliage.png`.
- Draft jungle meshes already registered: `pp_jungle_clump_a`, `pp_cliff_moss_a`,
  `pp_jungle_dock_1`, `pp_massif_jungle_ridge` (rebuild list above).
- Shared jungle tree Blender script: `tools/models/pp_jungle.py`.
- Kits on disk: `jungle_stilt_village`, `jungle_ruin`, `jungle_dock` under
  `godot/kits/` — adopt these ids; swap props when architecture meshes land.
- Valley mist wisps require `valley_cloud_opacity` above **0.35**; jungle.json
  currently has **0.22**.

## Palette

Day palette (binding; [art-direction.md](../art-direction.md) still needs these tables and concept stills):

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#2B748C` | Upper tropical sky gradient |
| Sky horizon | `#B4DCCB` | Luminous seafoam mist at horizon |
| Distant karst haze | `#7CB0A2` | Mid- and far-distance jade-teal valley veil |
| Distant karst ridge | `#447574` | Layered misty blue-jade horizon massifs |
| Sunlit canopy crown | `#6BA346` | Warm sunlit upper kapok, fig, and frond caps |
| Mid rainforest canopy | `#3B7A47` | Dominant emerald-jade foliage mass |
| Deep understory shade | `#24543D` | Cool teal-emerald undersides and dense hollows |
| Forest floor loam | `#2F5934` | Mossy shaded ground layer |
| Laterite earth & verge | `#8A6044` | Warm tropical red-brown clay road shoulders and cutbanks |
| Mossy karst / basalt rock | `#546158` | Cliffs, crags, mossy valley outcrops |
| Warm carved ruin stone | `#8C856F` | Weathered limestone ashlar on temples, arches, and monoliths |
| Bamboo & tropical timber | `#9E7648` | Stilt pilings, palapa posts, lookout framing |
| Palm thatch roof | `#B8985C` | Flared golden-straw village and tower roofs |
| Tropical blossom accent | `#D96B43` | Restrained hibiscus / heliconia blooms on roadside shrubs |
| Jungle river jade | `#2A827E` | Deep river channel and lagoon water |
| Jungle shallow bank | `#4DA696` | Luminous turquoise-jade river shallows |
| Cool shadow tint | `#254A54` | Humid blue-teal ambient shadow fill |

Golden hour:

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#385E7A` | Deep tropical dusk cerulean |
| Sky horizon | `#F0C684` | Warm mango-amber humid horizon glow |
| Distant karst haze | `#B89C8C` | Warm peach-violet mist veil |
| Midground karst silhouette | `#375B61` | Backlit blue-teal ridges |
| Sunlit rim canopy | `#B5983E` | Golden-olive sun-grazed leaf crowns |
| Backlit jungle mass | `#1E4D42` | Deep jade-teal forest silhouette |
| Cool humid shadow | `#233A4D` | Slate-indigo shaded floor and cliffs |

Wave 0 delivers concept stills `docs/img/art/concept-jungle-day.jpg` and
`concept-jungle-golden.jpg` (both **PASS** on independent re-review). Wave 0b
(visual worker) writes the jungle palette tables and embeds those stills in
[art-direction.md](../art-direction.md).
Coding does not author palettes.

## Existing trees: Wave 1 complete

Keep species, footprints, and buried-root contract. Wave 1 **`pp_jungle_1`–`_4`**
accepted — Wave 2 clump rebuilds may start. Default to smooth shading. Recalibrate `jungle_foliage.png`
toward `#6BA346` and `jungle_bark.png` toward mossy warm grey-brown.

| Id | Species | Revision |
| --- | --- | --- |
| `pp_jungle_1` | Kapok | **PASS** / accepted (second polish). `trees.json`: **3508** tris, `height_m` **23.781** (AABB), footprint **10.651 m**, buried **-2.80 m** |
| `pp_jungle_2` | Coconut palm | **PASS** / accepted (independent visual review) |
| `pp_jungle_3` | Strangler fig | **PASS** / accepted (independent visual review) |
| `pp_jungle_4` | Palmetto | **PASS** / accepted (independent visual review) |

Triangle budget for jungle trees per [blender-assets.md](../blender-assets.md): **2300–3600** tris each.

## Reuse vs do-not-reuse

**Reuse**

- `pp_fern`, `pp_grass_1`, `pp_grass_2`, `pp_reeds`
- Basalt rocks only (`pp_rock_*` basalt family)
- `pp_dock_boat`, `pp_waterfall`, pond / creek water furniture, bridges
- Road props, start / segment / finish arches
- `pp_market_stall`, `pp_bench_planter`
- Hot-climate crowd pool after `climate.base` becomes `hot`

**Do not reuse**

- Willows, desert oasis palms (`pp_palm_oasis_*`)
- `pp_shrub_flowering` (replace with `pp_jungle_shrub_bloom`)
- Granite rocks / cliffs, sandstone cliffs
- Alpine / desert deadwood
- Alpine, adobe, and farmland buildings; **`pp_hut`** and **`pp_stone_wall`** in jungle kits (replace scaffolding props)
- Pasture herds, saguaros, desert arch

## Required new meshes

Polygon floors from [blender-assets.md](../blender-assets.md): jungle trees
2300–3600; bushes 900–1800; grass / ferns 80–450 (giant fern may sit higher
as a bush-scale plant); rocks / cliffs 300–800 (jungle cliffs may land at
the top of that band); architecture 2000–8000; massifs follow alpine
massif craft.

### Shared new textures

| File | Authoring mesh |
| --- | --- |
| `stone_karst_mossy.png` | First accepted `pp_cliff_moss_a` rebuild export |
| `stone_ruin_carved.png` | `pp_jungle_ruin_temple` |
| `wood_bamboo_timber.png` | `pp_jungle_stilt_house` |
| `roof_palm_thatch.png` | `pp_jungle_stilt_house` |
| `plaster_woven_cane.png` | `pp_jungle_stilt_house` |

Reuse `jungle_bark.png` and `jungle_foliage.png` on revised trees.

### Mesh table

| Id | Role | Script | Notes |
| --- | --- | --- | --- |
| `pp_jungle_clump_a` | Distant canopy clump A | `tools/models/pp_jungle_clumps.py` | **Rebuild in place** (Wave 2 **may start**); kapok / fig / palmetto read |
| `pp_jungle_clump_b` | Distant canopy clump B | `tools/models/pp_jungle_clump_b.py` | Palm / fig / palmetto mix; one script per id |
| `pp_cliff_moss_a` | Mossy karst rib | `tools/models/pp_cliff_moss.py` | **Rebuild in place**; authors `stone_karst_mossy.png`; buried skirt **-5.5 m** |
| `pp_cliff_moss_b` | Stepped karst shoulder | `tools/models/pp_cliff_moss_b.py` | Reuses `stone_karst_mossy.png` |
| `pp_jungle_fern_giant` | Tree-fern understory | `tools/models/pp_jungle_fern_giant.py` | ~**2.3 m**; buried **-0.45 m** |
| `pp_jungle_shrub_bloom` | Tropical bloom shrub | `tools/models/pp_jungle_shrub_bloom.py` | Replaces `pp_shrub_flowering` in scatter |
| `pp_jungle_log_mossy` | Mossy nurse log | `tools/models/pp_jungle_log_mossy.py` | Sparse scatter |
| `pp_jungle_dock_1` | Dock primary riverbank tree | `tools/models/pp_jungle_dock.py` | **KEEP** accepted mesh; `Theme.water.dock_tree_id` |
| `pp_jungle_dock_2` | Dock companion bank tree | `tools/models/pp_jungle_dock_2.py` | Pair mate for `dock_tree_pair_id`; prop roots buried **-2.4 m** |
| `pp_massif_jungle_ridge` | Serrated sierra massif | `tools/models/pp_massif_jungle.py` | **Rebuild in place**; **-80 m** apron |
| `pp_massif_jungle_spire` | Karst sugarloaf massif | `tools/models/pp_massif_jungle_spire.py` | **-80 m** apron |
| `pp_jungle_hero_peak` | Twin-fang karst tepui | `tools/models/pp_jungle_hero_peak.py` | **-100 m** apron; front faces local **-Z** |
| `pp_jungle_stilt_house` | Stilt village house | `tools/models/pp_jungle_stilt_house.py` | Pilings **-1.8 m** plus sub-stairs; authors timber / thatch / cane textures |
| `pp_jungle_palapa_pavilion` | Market / rest palapa | `tools/models/pp_jungle_palapa.py` | Reuses bamboo / thatch textures |
| `pp_jungle_canopy_tower` | Lookout tower | `tools/models/pp_jungle_canopy_tower.py` | Footings **-1.8 m** plus sub-stairs |
| `pp_jungle_ruin_temple` | Stepped shrine | `tools/models/pp_jungle_ruin_temple.py` | Authors `stone_ruin_carved.png`; plinth **-2.0 m** plus sub-stairs |
| `pp_jungle_ruin_arch` | Road-spanning gateway | `tools/models/pp_jungle_ruin_arch.py` | Clear width **≥ 6.4 m**; headroom **≥ 5.6 m** |
| `pp_jungle_ruin_pillar` | Modular monolith | `tools/models/pp_jungle_ruin_pillar.py` | Kit filler |

## Landmark kits

Files under `godot/kits/`. Existing ops only: `props`, `connect_road`,
`connecting_road`, `crowd`, `fence_run`, `reeds_cluster`, `prop_variants`.
No new kit op type.

**On disk today (adopt these ids in the spec and theme):** `jungle_stilt_village`,
`jungle_ruin`, `jungle_dock`. They already wire in `jungle.json` `landmarks`.
Replace temporary alpine / placeholder props when architecture meshes exist; never
ship `pp_hut` or `pp_stone_wall` in jungle kits.

| Kit id | Layout | footprint_m | road_m | Props (new + reuse) | Ops |
| --- | --- | ---: | ---: | --- | --- |
| `jungle_stilt_village` | straight | 38 | 44 | Stilt house, palapa, giant fern, bloom shrub; kapok, palm, market stall, bench planter (swap placeholders) | `connect_road`, `connecting_road`, `crowd` |
| `jungle_ruin` | vista | 26 | 58 | Temple, pillar, giant fern, mossy log; fig, basalt rocks, fern (swap placeholders) | `connect_road` (optional), `prop_variants` |
| `jungle_dock` | bend | 14 | 34 | `pp_jungle_dock_1` hero; bank trees; dock pair via `Theme.water` after slice | Existing kit ops |
| `jungle_arch` | straight, spans road | 10 | 10 | Ruin arch, pillar, giant fern; basalt block, fern | Static `props` like `sandstone_arch.json` |
| `jungle_lookout` | crest | 14 | 24 | Canopy tower, giant fern, bloom shrub; fence posts, basalt | `connect_road`, `fence_run` like `lookout_tower.json` |
| `jungle_shrine` | roadside | 10 | 16 | Pillar, palapa, mossy log, bloom shrub; bench, basalt cluster, fern | `prop_variants`, `connect_road` |
| `jungle_waterfall` | bend | 14 | 34 | `pp_cliff_moss_a`, giant fern, bloom shrub; waterfall, pond, basalt crag, reeds | `reeds_cluster` |
| `jungle_grove` | roadside | 14 | 18 | Giant fern, mossy log, bloom shrub; kapok, fig, basalt cluster, fern | `prop_variants` |

Planned display names (`jungle_village`, `jungle_temple`) map to the adopted kit
ids above — do not fork duplicate kit files. Wire full prop lists after meshes land.

## Horizon, ground, dock, audio, climate targets

### Horizon

Engine horizon kinds today: `amphitheatre`, `mesa_volcano`, `ridge`, `none`.
`ridge` paints a snow-capped generic cone in `pp-world-mesh` bake.
`amphitheatre` paints alpine slate / snow with hardcoded snow height
**290–620 m**, ignoring `theme.relief.snow_line_m`.

`plan_mount_penguin` returns `None` unless `theme.horizon.hero_id ==
"pp_mount_penguin"`. Massifs upload only through `upload_mount_penguin`
with hardcoded catalogue id `pp_mount_penguin`. Jungle needs the horizon
engine slice before non-empty `hero_id` / `massif_ids` work.

**Theme today (`jungle.json`):**

| Field | Value |
| --- | --- |
| `kind` | `amphitheatre` (colours from theme ground + `snow_line_m` after slice) |
| `hero_id` | `pp_jungle_hero_peak` |
| `hero_scale` | 3.8 |
| `massif_ids` | `pp_massif_jungle_spire`, `pp_massif_jungle_ridge` |
| `inner_ring` | 7 |
| `outer_ring` | 8 |
| `has_volcano` | false |
| `bearing_rad` | 1.2 |

### Ground

Terrain shader: only `desert_sand` and `farmland_crops` leave the
`alpine_meadow` branch today. `alpine_meadow` paints dry ochre knolls and
gold / lavender wildflower washes.

`ground_style` **`jungle_canopy`** with laterite `verge_color` **[0.54, 0.38, 0.27]**.
Ground layer colours follow forest floor `#2F5934`, mossy slope `#24543D`, rock `#546158`.

### Water and dock

| Field | Target |
| --- | --- |
| `water.deep` | `#2A827E` |
| `water.bank` | `#4DA696` |
| `water.dock_tree_id` | `pp_jungle_dock_1` (accepted mesh today) |
| `water.dock_tree_pair_id` | `pp_jungle_dock_2` (after Theme.water slice) |
| `water.shore_reed_id` | `pp_reeds` |

Today `jungle_dock` and generic dock kits use `Theme.water.dock_tree_id`
for one tree; the partner is hardcoded: palm oasis pair if `dock_tree_id`
is `pp_palm_oasis_2`, otherwise willow pair. Dry-bank placement also keys
off willow ids.

**Fallback pair** if `pp_jungle_dock_2` slips schedule: palm `pp_jungle_2`
+ fig `pp_jungle_3` — still needs the pair-id engine slice.

### Climate and atmosphere

| Field | Target |
| --- | --- |
| `climate.base` | `hot` (`CrowdClimate::Hot` follows `climate.base == "hot"`; jungle is temperate today) |
| `climate.snow_becomes_dust` | false |
| `sky.top` | toward `#2B748C` |
| `sky.horizon` | `#B4DCCB` |
| `fog` | `#7CB0A2` |
| `ambient` | `#254A54` |
| `valley_cloud_opacity` | **0.40** (mist wisps above **0.35** threshold) |

### Scatter (theme stem adjustments)

- Keep near / mid jungle tree ids (`pp_jungle_1`–`_4` Wave 1 **complete**).
- Add `pp_jungle_clump_a` / `pp_jungle_clump_b` past **125 m** (Wave 2 clump rebuilds **may start**).
- Add cliff ribs on slopes.
- Replace flowering shrub with giant fern, bloom shrub, fern.
- Sparse mossy logs.
- Basalt rocks only; drop granite / flowering shrub entries when
  replacements exist in the family manifests.

### Audio

| Field | Target |
| --- | --- |
| `audio.ambience` | `tropical` |
| `audio.wind_loop` | `jungle-canopy` |
| `audio.extra_loop` | `jungle-wildlife` |

CC0 clips: `jungle-canopy.ogg`, `jungle-wildlife.ogg`, optional
`jungle-bird.ogg` under `godot/assets/sfx/` per [sound.md](../sound.md).

`bed_profile_from_ambience_id` maps anything other than `"desert"` to
Alpine today, which schedules cowbell. Engine target: **`BedProfile::Tropical`**
for jungle ambience — alpine rides keep the cowbell; jungle rides use the
tropical bed without it.

## Engine slices

Data-driven slices. No `theme.name == "jungle"`. Slices **1–3** run in the
fixed order below because `bake.rs`, `terrain.rs`, and `docs/world.md`
have single-writer locks. **Slice 4** may run anytime (no shared files).
Mesh waves may overlap slice 4 only; do not overlap two engine steps that
touch the same path.

### 1. Horizon hero and massif plan + upload; amphitheatre colours (sequential)

Hero and massif **planning** lives in `bake.rs`, so coding workers and Grok 5 cannot
edit that file in parallel.

| Step | Worker | Exclusive writable | Notes |
| --- | --- | --- | --- |
| 1a | Coding | `crates/pp-world-mesh/src/bake.rs`, `crates/pp-godot/src/world/upload.rs`, `crates/pp-godot/src/world/loader.rs` | Generalize any non-empty `hero_id` and `massif_ids` plan and upload. Keep current alpine `amphitheatre` colours. |
| 1b | Grok 5 | `crates/pp-world-mesh/src/bake.rs` | Retune `amphitheatre` colour and snow-line look from theme ground colours and `theme.relief.snow_line_m`. |
| 1c | Grok 5 | `docs/world.md` | Once per slice: document data-driven hero/massif behaviour and the snow-free colour rule. |

### 2. `ground_style` `jungle_canopy` (sequential; after step 1c)

| Step | Worker | Exclusive writable | Notes |
| --- | --- | --- | --- |
| 2a | Grok 5 | `godot/shaders/terrain.gdshader`, `crates/pp-godot/src/world/terrain.rs` | Author `jungle_canopy` look (accents / uniforms + shader). |
| 2b | Coding | `crates/pp-godot/src/world/terrain.rs` | Leftover `ground_style` string plumbing and tests. |
| 2c | Coding | `docs/world.md` | `jungle_canopy` section only after step **1c** has landed. |

### 3. `Theme.water.dock_tree_pair_id` and dry-bank placement (coding; after step 2c)

Generalize dock partner and dry-bank rules for any dock tree id pair.

| Step | Worker | Exclusive writable |
| --- | --- | --- |
| 3 | Coding | `crates/pp-theme/src/theme.rs`, `crates/pp-godot/src/world/landmarks/compose/kit_ops.rs`, `docs/world.md` (dock pair; after steps **1c** and **2c**) |

### 4. `BedProfile::Tropical` (coding; anytime)

No file overlap with slices 1–3. May run in parallel with mesh waves or
any other engine step.

| Step | Worker | Exclusive writable |
| --- | --- | --- |
| 4 | Coding | `crates/pp-view/src/sound/`, `docs/sound.md` |

## Interim JSON that can land before meshes

Safe early `jungle.json` edits:

- `horizon.kind` **`none`**
- `verge_color` laterite **[0.54, 0.38, 0.27]**
- Water deep / bank hex targets
- Sky / fog / ambient toward palette; `valley_cloud_opacity` **0.40**
- Remove or defer granite / `pp_shrub_flowering` scatter entries when
  replacements are in the family manifests

## Wave plan

Exclusive writable is that id’s script path only.
Parallel waves run different paths at the same time; sequential waves gate
on the listed dependency.

| Wave | Worker | Exclusive writable (one path per agent) | Depends on |
| --- | --- | --- | --- |
| 0 | Visual worker | Concept JPGs under `docs/img/art/` | — |
| 0b | Visual worker | `art-direction.md` jungle palette tables + concept still embed | Wave 0 |
| 1 | Visual worker sequential | Shared `tools/models/pp_jungle.py`, one tree id per agent | **Complete** — `pp_jungle_1`–`_4` accepted |
| 2 | Grok 5 parallel | `tools/models/pp_jungle_clumps.py` (**rebuild `pp_jungle_clump_a` in place**), `tools/models/pp_jungle_clump_b.py` | **May start** (Wave 1 complete) |
| 3 | Grok 5 sequential | `tools/models/pp_cliff_moss.py` (**rebuild `pp_cliff_moss_a`; authors `stone_karst_mossy.png`**), then `tools/models/pp_cliff_moss_b.py` | — |
| 4 | Grok 5 parallel | `tools/models/pp_jungle_fern_giant.py`, `tools/models/pp_jungle_shrub_bloom.py`, `tools/models/pp_jungle_log_mossy.py` | — |
| 5 | Grok 5 | `tools/models/pp_jungle_dock_2.py` (`pp_jungle_dock_1` **KEEP** — no rebuild wave) | — |
| 6 | Grok 5 parallel | `tools/models/pp_massif_jungle.py` (**rebuild `pp_massif_jungle_ridge` in place**), `tools/models/pp_massif_jungle_spire.py`, `tools/models/pp_jungle_hero_peak.py` | `stone_karst_mossy.png` |
| 7 | Grok 5 | **`tools/models/pp_jungle_stilt_house.py` first** (timber / thatch / cane textures), then `tools/models/pp_jungle_palapa.py` and `tools/models/pp_jungle_canopy_tower.py` in parallel | Textures from stilt house |
| 8 | Grok 5 | **`tools/models/pp_jungle_ruin_temple.py` first** (`stone_ruin_carved.png`), then `tools/models/pp_jungle_ruin_arch.py` and `tools/models/pp_jungle_ruin_pillar.py` in parallel | — |
| Engine 1a | Coding | `bake.rs`, `upload.rs`, `loader.rs` (hero / massif plan) | — |
| Engine 1b | Grok 5 | `bake.rs` (`amphitheatre` look) | Engine 1a |
| Engine 1c | Grok 5 | `docs/world.md` (horizon + snow-free colour) | Engine 1b |
| Engine 2a | Grok 5 | `terrain.gdshader`, `terrain.rs` (`jungle_canopy` look) | Engine 1c |
| Engine 2b | Coding | `terrain.rs` (plumbing + tests) | Engine 2a |
| Engine 2c | Coding | `docs/world.md` (`jungle_canopy`) | Engine 2b |
| Engine 3 | Coding | `theme.rs`, `kit_ops.rs`, `docs/world.md` (dock pair) | Engine 2c |
| Engine 4 | Coding | `sound.rs`, `sound.md` (anytime; no shared files) | — |
| Manifest | Coding after each accepted mesh | `godot/assets/manifests/trees.json`, `rocks.json`, or massif family in `rocks.json`; `docs/assets.md` | Mesh export; mesh workers do not edit manifests |
| Kits | Coding | One `godot/kits/<id>.json` per kit when props exist | Meshes |
| Theme | Coding last among data wiring | `godot/themes/jungle.json` full target | Meshes, slices, audio clips |
| Shots | Grok 5 | Inspect `./x shots` with `PENGUIN_PASS_THEME=jungle` | Theme + meshes |

## Tests and docs each wiring slice must update

Tests that currently lock unfinished jungle JSON — update in the **matching**
wiring slice, in the **same change** as the behaviour change:

| Test location | What changes |
| --- | --- |
| `crates/pp-theme/src/theme.rs` — `the_jungle_file_parses_and_keeps_the_road_clear` | Parsed fields, scatter, horizon interim |
| `crates/pp-place/src/crowds.rs` | Jungle crowd climate **Hot** after `climate.base` hot |
| `crates/pp-godot/src/world/landmarks/tests.rs` | Empty jungle landmarks → kit ids |
| `crates/pp-view/src/sound/` | Jungle **Tropical** bed profile |

Docs: `art-direction.md` jungle checklist (Wave 0b visual worker + later Grok 5
visual slices), `assets.md` per mesh,
`world.md` per engine slice, `sound.md` for Tropical bed, this file when
milestones land.

## Out of scope

- Closed-course streaming and generator card (world-building **N2** / **N4**)
- Atmosphere crate extract
- Course-isolation registration work
- Editing `crates/pp-course/` or shipped built-in `route.json`
- **N7** finishing passes and visual review of Welcome to the Jungle

## Done criteria

- Distant canopy closed with `pp_jungle_clump_a` / `pp_jungle_clump_b` past 125 m
- Mossy karst cliffs (`pp_cliff_moss_a` / `pp_cliff_moss_b`) on slopes; snow-free karst skyline with `pp_jungle_hero_peak` and `pp_massif_jungle_*`
- `jungle_canopy` ground shader live
- Revised `pp_jungle_1`–`4` and recalibrated bark / foliage textures
- Understory set: giant fern, bloom shrub, mossy logs
- All landmark kits listed above wired in theme
- Dock tree pair `pp_jungle_dock_1` / `pp_jungle_dock_2` on `jungle_dock` and `Theme.water`
- Tropical audio (`BedProfile::Tropical`): alpine rides keep cowbell; jungle uses tropical bed without it
- [art-direction.md](../art-direction.md) jungle checklist complete with concept stills
- `./x typecheck`, `./x lint`, crate tests for touched crates, `./x smoke` clean

## Verify commands

```bash
./x typecheck
./x lint
CRATE=pp-theme ./x test    # when theme changes
CRATE=pp-place ./x test    # when kits / crowds change
CRATE=pp-godot ./x test    # when landmarks / terrain change
CRATE=pp-view ./x test     # when sound profile changes
./x smoke
```

After look changes:

```bash
PENGUIN_PASS_THEME=jungle ./x shots
```

Grok 5 inspects PNGs under `target/shots/verify/`. Course-shot review
of Welcome to the Jungle remains open.