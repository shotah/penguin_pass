# Millbrook Crossing — Course & Asset To-Do

Master design specification and progress tracker for **Millbrook Crossing**
(`millbrook_crossing`): a tightly packed, feature-dense ~5.8 km riverside town
circuit that breaks away from long rolling-hill loops to showcase a continuous
winding river, three visually distinct bridges, five road surfaces, and a snug
ride-through town.

## Locked Design Decisions

| Decision | Choice | Notes |
| --- | --- | --- |
| **Course name / id** | **Millbrook Crossing** (`millbrook_crossing`) | First-class built-in route alongside `penguin_pass` and `lonely_road` |
| **Theme** | **`alpine`** (low valley band, `~0–71 m`) | Lush 4-tone meadow & wildflower shader, broadleafs, ferns, granite, distant mountain amphitheatre, zero barren scree or snow |
| **Length & pacing** | **`6.00 km`** (`13:14` at 200 W), **`71.0 m` ascent** | Grade-separated **Figure-8** Classics circuit (`50.0%` L/R turn balance `443° L / 443° R`); passes `./x course-check --strict` with 0 errors, 0 warnings |
| **Centerpiece** | **Figure-8 Over-Tunnel Crossing** | `72 m` cut-stone `RockTunnel` (`y = +1.50 m`) crossed at `85°` directly overhead by the descending upper ridge road (`y = +16.00 m`, `Δy = 14.50 m`) on real terrain |
| **Water layout** | **Alpine valley lake + 3 perpendicular bridge channels** | Flat valley `water_table_y = -2.40 m` + 3 short inlet/outlet `rivers` (`mill_outlet`, `north_inlet`, `west_outlet`) under the 3 distinct bridges (zero floating canal levees) |
| **Scope** | **Full showcase** | All 15+ new Blender models (Tier 1 + Tier 2 + `pp_sidewalk_slab` & `pp_plaza_slab`) + all 7 engine gaps |
| **Surface physics** | **Surface-aware `Crr` enabled** | Cobbles, brick, gravel, packed dirt, and concrete plates add realistic rolling resistance (`Crr`) alongside smart-trainer `RoadFeel` vibration |

---

## 4-Act Course Layout ("The River Is the Spine")

A continuous winding river cuts right through the middle of the course map. The
road hugs the banks, crosses the river **three times** on **three distinct
bridges**, threads straight through Millbrook Old Town on cobbles and brick,
ducks through a short rock cut/tunnel, punches up a cobbled town kicker with a
valley overlook, and blasts back along a waterfront promenade sprint.

```text
          [Act 3: Quarry Gorge + Rock Tunnel + Cobble Kicker (~+45 m)]
                    /                                        \
         (Bridge #2: Covered Wood)                  (Crest Overlook & Winery)
                 /                                                \
[Act 2: Gravel River Towpath +      ~~~~ WINDING RIVER ~~~~      [Act 4: Fast Banked
 Redwood Dirt Hollow + Ruin]                                      Descent + Meadows]
                 \                                                /
         (Bridge #1: Stone Arch)                    (Bridge #3: Iron Truss Bridge)
                    \                                        /
           [Act 1: Start Arch → Millbrook Old Town (Cobble & Brick Market Square)
                         ← Waterfront Promenade Sprint Finish]
```

| Act | Distance | Grade | Road Surfaces | Set-Pieces, Framing & Sightlines |
| --- | --- | --- | --- | --- |
| **1. Old Town & Market Square** | `0.00 – 1.20 km` | `0%` → `+1.5%` | Smooth Asphalt → `cobblestones-hard` → `brick-road` | Flat launch (`>= 150 m` straddling `0 m`) under `pp_start_arch` with river on the left. Ride **through** Millbrook Old Town (`VillageLane`, `crowds: high`): bilateral storefronts (`pp_shop_bakery`, `pp_shop_bike`, `pp_house_1/2`), `pp_town_hall`, `pp_church` spire, `pp_fountain` square, `pp_market_stall`s, `pp_street_lamp`s, `pp_bench_planter`s, and overhead `pp_bunting_span`. Exit past `pp_watermill` onto **Bridge #1 (`pp_bridge`, Stone Arch)**. |
| **2. Riverside Towpath & Hollow** | `1.20 – 2.70 km` | `+1%` to `+3.5%` | `gravel` → `off-road` (packed dirt) → Asphalt | Fast `gravel` towpath along the opposite riverbank (`cut_side: right`, open to the river on the left) lined with `pp_willow_1/2`, `pp_reeds`, `pp_dock_boat`, wooden pasture fences (`WoodFence`), and animated grazing herds (`pp_cow_*`, `pp_sheep`). Curves into a shaded **redwood/broadleaf hollow** (`ForestTunnel`) on packed dirt (`off-road`) past a weathered ruin (`pp_abandoned_barn`, `pp_abandoned_well`). Crosses back over the river via **Bridge #2 (`pp_bridge_covered`, Covered Timber Bridge)** on `WoodenBoards`. |
| **3. Gorge Cut & Church Hill Kicker** | `2.70 – 4.30 km` | `+4%` → `+9%` staircase → `1%` crest | Asphalt → `cobblestones-soft` → Asphalt | Rocky gorge cut (`CanyonCut`) with a short **Rock Tunnel** (`pp_rock_tunnel_portal` + `pp_rock_tunnel_bay`) and cliff `pp_waterfall` tumbling toward the river. Launches into **"Millbrook Koppenberg"** (punchy 650 m cobbled climb with `StoneWall` furniture, cheering cheer pockets, and open outside sightline overlooking the town roofs, church spire, and river). Rewards with a `>= 100 m` crest breather (`|grade| <= 2%`) beside `pp_winery` / lookout. |
| **4. Iron Bridge & Waterfront Sprint** | `4.30 – 5.80 km` | `−5.5%` swoop → `0%` | Smooth Asphalt | Flowing banked asphalt descent (eased `>= 60 m` before every tight bend, never steeper than `−6.5%`) back to valley level through open meadows. Crosses the wide lower river bend on **Bridge #3 (`pp_bridge_truss`, Iron Truss Bridge, ~32 m span)** with `pp_church` spire and `pp_start_arch` framed dead-ahead. Finishes with a flat **Waterfront Promenade Sprint** (`QuayWall` + river on the right, town facades & `pp_street_lamp`s on the left, high finish crowds). |

### Named Segments
1. **Towpath Gravel Sector** (`~1.25 – 2.50 km`, Sprint / Sector)
2. **Millbrook Koppenberg** (`~3.30 – 3.95 km`, Climb Cat 4)
3. **Waterfront Sprint** (`~5.25 – 5.80 km`, Sprint into Finish Arch)

### Existing `pp_*` Library Models Showcased
- **Architecture:** `pp_start_arch`, `pp_house_1`, `pp_house_2`, `pp_church`, `pp_farmhouse`, `pp_winery`, `pp_hut`, `pp_stone_wall`, `pp_fountain`, `pp_fence`, `pp_fence_post`
- **Forest Ruin:** `pp_abandoned_barn`, `pp_abandoned_shed`, `pp_abandoned_well`, `pp_abandoned_wall`, `pp_abandoned_fence`
- **Bridges, Tunnels & Water:** `pp_bridge`, `pp_rock_tunnel_portal`, `pp_rock_tunnel_bay`, `pp_waterfall`
- **Flora & Stone:** `pp_broadleaf_1..5`, `pp_pine_1..8`, `pp_redwood_1..8`, `pp_forest_clump_*`, `pp_fern`, `pp_shrub_flowering`, `pp_flowers_alpine_a/b`, `pp_grass_1/2`, `pp_rock_*_granite/basalt`, `pp_cliff_granite_a/b`
- **Living World & Props:** All 10 `pp_fan_*` spectators, all 4 animated pasture animals (`pp_cow_holstein`, `pp_cow_brown`, `pp_sheep`, `pp_pig`), `pp_segment_arch`, `pp_finish_arch`, `pp_milestone`, `pp_delineator`
- **Road Surfaces:** `road_cobble`, `road_brick`, `road_gravel`, `road_dirt`, smooth asphalt

---

## Mandatory 3D Model Authoring Workflow (Read Before Starting Any Model!)

Every new Blender model below MUST follow [`docs/art-direction.md`](art-direction.md),
[`docs/blender-assets.md`](blender-assets.md), [`docs/alpine-village.md`](alpine-village.md),
and these operational rules:

1. **Gemini 4 Neon ONLY:** Never delegate 3D models (`tools/models/*.py`, meshes,
   or textures) to Composer (`composer-2.5` / `composer-2.5-fast`). Always run
   on Gemini 4 Neon (`gemini-4-neon-*`).
2. **Strictly ONE model per Gemini 4 Neon worker:** Never assign two or more
   models to the same subagent task. Each model gets its own dedicated script
   under `tools/models/`, and references shared material-named textures
   (`<material>_<variant>.png`, read-only if already present) per
   [`docs/blender-assets.md`](blender-assets.md#textures) instead of creating
   per-asset duplicate PNGs.
3. **Two-Pass Authoring Per Model (Reduces runtime & prevents timeouts):**
   - **Pass 1 — Rough Draft / Blockout:**
     - Create `tools/models/<model_id>.py` with exact real-world dimensions,
       silhouette proportions, buried foundation/root skirt below `Z = 0.0`,
       verified road/chase-camera clearances (for bridges & overhead bunting),
       clean UV unwrapping, base matte palette materials, glTF export, and a
       fast Cycles preview PNG under `tools/models/previews/<model_id>_draft.png`.
     - Visually inspect the draft preview before moving to Pass 2.
   - **Pass 2 — Details & Final Polish:**
     - Upgrade geometry to target craftsmanship budget: default smooth shading
       (`face.smooth = True`) with clean bevels and selective `40–55°` creases,
       recessed openings/mullions/shutters/trim, secondary hero details, smooth
       linear `COLOR_0 >= 0.27` AO, crisp 512×512 seamless textures (luminance
       `0.18..0.88`, `roughness >= 0.96`, `specularFactor = 0.0`, `metallic = 0.0`),
       35° slope-grounding check, final Cycles turntable preview
       `tools/models/previews/<model_id>.png`.
     - Register in `godot/assets/manifest.json` (measured bounds, `origin_at_base: false`,
       `lift_m: 0.0` unless datum-contract bridge), `godot/assets/penguin-pass/SOURCE.md`,
       and `docs/assets.md`.

---

## Model Checklist (15 New Models — 1 Model Per Gemini 4 Neon Worker)

### Tier 1 — Core Showcase Models (11 Models)

| # | Model ID | Script | Texture Prefix | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail & Manifest) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `pp_bridge_covered` | `tools/models/pp_bridge_covered.py` | `bridge_covered_*.png` | `~18.0 m` span × `7.6 m` wide; `>= 5.8 m` interior chase-cam headroom; deck at `Z = 3.0 m`, stone piers to `-3.5 m` | 2,400–4,500 | [x] | [x] |
| 2 | `pp_bridge_truss` | `tools/models/pp_bridge_truss.py` | `bridge_truss_*.png` | `~32.0 m` span × `8.0 m` wide; `>= 5.8 m` overhead truss clearance; deck at `Z = 4.0 m`, stone piers to `-4.5 m` | 3,000–5,500 | [x] | [x] |
| 3 | `pp_shop_bakery` | `tools/models/pp_shop_bakery.py` | `shop_bakery_*.png` | `~7.6 × 6.8 m`, `~8.4 m` tall; striped awning, display window, upper stucco flat; stone plinth to `-1.2 m` | 2,200–4,200 | [x] | [x] |
| 4 | `pp_shop_bike` | `tools/models/pp_shop_bike.py` | `shop_bike_*.png` | `~7.4 × 6.6 m`, `~8.2 m` tall; timber storefront, hanging bicycle sign, flower boxes; plinth to `-1.2 m` | 2,200–4,200 | [x] | [x] |
| 5 | `pp_town_hall` | `tools/models/pp_town_hall.py` | `town_hall_*.png` | `~11.5 × 9.5 m`, `~16.5 m` tall w/ clock cupola; arched ground arcade, brass clock face; plinth to `-1.4 m` | 3,200–5,800 | [x] | [x] |
| 6 | `pp_watermill` | `tools/models/pp_watermill.py` | `watermill_*.png` | `~10.5 × 8.5 m`, `~9.2 m` tall; stone base, timber upper story, large side paddlewheel & race; buried to `-2.5 m` | 2,800–5,000 | [x] | [x] |
| 7 | `pp_quay_wall` | `tools/models/pp_quay_wall.py` | `quay_wall_*.png` | Modular `8.0 m` long × `1.2 m` thick granite riverbank embankment wall + low iron railing & bollards; buried to `-3.0 m` | 500–1,100 | [x] | [x] |
| 8 | `pp_dock_boat` | `tools/models/pp_dock_boat.py` | `dock_boat_*.png` | `~6.0 × 3.2 m` weathered timber riverside dock on pilings (buried to `-2.5 m`) + moored wooden rowboat | 1,200–2,400 | [x] | [x] |
| 9 | `pp_street_lamp` | `tools/models/pp_street_lamp.py` | `street_lamp_*.png` | `~0.6 × 0.6 m` base, `~4.2 m` tall forged-iron town streetlamp w/ warm matte amber lantern head; footing to `-0.8 m` | 450–950 | [x] | [x] |
| 10 | `pp_market_stall` | `tools/models/pp_market_stall.py` | `market_stall_*.png` | `~3.6 × 2.4 m`, `~2.9 m` tall timber stall w/ striped canvas canopy & stacked produce/bread crates; footing to `-0.6 m` | 700–1,400 | [x] | [x] |
| 11 | `pp_bench_planter` | `tools/models/pp_bench_planter.py` | `bench_planter_*.png` | `~3.2 × 1.1 m`, `~1.0 m` tall timber-and-iron bench paired with carved stone flower planter; footing to `-0.6 m` | 500–1,100 | [x] | [x] |

### Tier 2 — Polish & Atmosphere Models (4 Models + 2 Urban Slab Models)

| # | Model ID | Script | Texture Prefix | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail & Manifest) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 12 | `pp_bunting_span` | `tools/models/pp_bunting_span.py` | `bunting_span_*.png` | Spans `~12.0 m` across town road (`>= 5.8 m` vertical clearance at lowest sag); timber end-poles buried to `-1.2 m`, bold matte pennant flags | 600–1,200 | [x] | [x] |
| 13 | `pp_willow_1` | `tools/models/pp_willow_1.py` | `willow_1_*.png` | `~10–12 m` tall leaning riverbank weeping willow w/ sculpted opaque cascading foliage drapes (zero alpha cards); buried roots to `-2.2 m` | 2,200–3,600 | [x] | [x] |
| 14 | `pp_willow_2` | `tools/models/pp_willow_2.py` | `willow_2_*.png` | `~8–10 m` tall multi-stem twin-trunk riverside willow silhouette (complementary to `pp_willow_1`); buried roots to `-2.2 m` | 2,200–3,600 | [x] | [x] |
| 15 | `pp_reeds` | `tools/models/pp_reeds.py` | `reeds_*.png` | `~1.6 × 1.6 m` clump, `~1.4–1.8 m` tall sculpted 3D cattails & curved reed blades (zero alpha shimmer); buried root mat to `-0.45 m` | 300–650 | [x] | [x] |
| 16 | `pp_sidewalk_slab` | `tools/models/pp_sidewalk_slab.py` | `sidewalk_slab_*.png` | `10.0 m × 4.6 m` raised stone curb sidewalk + iron bollards for `VillageLane` street fronts | 600–1,200 | [x] | [x] |
| 17 | `pp_plaza_slab` | `tools/models/pp_plaza_slab.py` | `plaza_slab_*.png` | `12.0 m × 12.0 m` interlocking stone civic plaza apron for town squares & churches | 300–700 | [x] | [x] |

---

## Engine & Code Gaps Checklist (7 Gaps — All Complete)

### Wave A — Schema & Physics (`pp-course`, `pp-core`, `pp-session`)
- [x] **Gap 1a — `rivers` & `water_table_y` Schema in `route.json` (`pp-course`):**
  - Optional backwards-compatible `rivers` array and `water_table_y` on `Course` with smooth centerline sampling, distance/signed-offset queries, and `reversed()` preservation.
- [x] **Gap 2a — `Crossing.style` Schema (`pp-course`):**
  - Optional `CrossingStyle` (`StoneArch` default, `Viaduct`, `CoveredWood`, `IronTruss`) on `Crossing` + `lint.rs` checks (including grade-separated Figure-8 over-tunnel crossing exemption in `check_visual_stacking`).
- [x] **Gap 4a — `RoadFurniture` Expansion (`pp-course`):**
  - Extended `RoadFurniture` with `QuayWall` and `TownLamps` alongside `StoneWall`, `WoodFence`, `Parapet`, and `Guardrail`.
- [x] **Gap 5 — Surface-Aware Rolling Resistance (`pp-course`, `pp-session`):**
  - Mapped `RoadSurface` to realistic `Crr` rolling-resistance multipliers in `pp-course` and applied in `Ride::step` / `Session::tick` with unit tests.

### Wave B — Terrain Riverbed, Over-Tunnel Crossing & Scatter (`pp-world`, `pp-view`)
- [x] **Gap 1b — Riverbed Carving, Water-Table Submersion & Portal Terrain in `Field` (`pp-world`):**
  - Down-carve-only `Field::with_rivers` on `water_table_y` courses (smoothly submerging low levee strips into the lake), O(1) pre-baked `village_terrace`, `1.0 m` portal-zone subdivision for razor-clean tunnel doorways, and exclusion of rock-tunnel interior road samples from `closed_course_field` so the Figure-8 upper road owns the hillside over the tunnel vault.
  - Terrestrial scatter and non-aquatic landmarks strictly excluded from rivers and ground at or below `water_table_y + 0.45 m`.

### Wave C — Godot Rendering, Bridges, Town & Audio (`pp-godot`)
- [x] **Gap 1c — Flat Valley Water Table & Stylized Water Shader (`pp-godot`):**
  - Flat subdivided valley water plane at exact `water_table_y` with matte travel-poster water shader; skips legacy creek cul-de-sac water pieces on `water_table_y` courses.
- [x] **Gap 2b — Multi-Style Bridge Spawning & Headroom Clamp (`pp-godot`):**
  - Spawns `pp_bridge`, `pp_viaduct`, `pp_bridge_covered`, and `pp_bridge_truss` from `Crossing.style` with chase-camera headroom clamping.
- [x] **Gap 3 — Snug Bilateral Ride-Through Town & Lake Shoreline Placement (`pp-godot`):**
  - Bilateral street-front town compositions (`shop_row`, `town_square`, `town_church`, `bunting`, `pp_sidewalk_slab`, `pp_plaza_slab`) + `watermill` river-bank snapping + `river_dock` snapping onto authored rivers or open `water_table_y` lake shorelines.
- [x] **Gap 4b — Render `CourseZone.furniture` (`pp-godot`):**
  - Tiles `pp_stone_wall`, `pp_fence`, `pp_quay_wall` (automatically choosing the lower lake-facing shore on `water_table_y` courses), and `pp_street_lamp` along authored zones.
- [x] **Gap 7 — River Proximity Audio (`pp-godot` / `pp-view`):**
  - Drives `godot/assets/sfx/stream.ogg` volume smoothly from the rider's distance to the nearest authored river and bridges.

### Wave D — Author & Ship **Millbrook Crossing** (`pp-course`, `pp-session`, `godot/routes/`)
- [x] **Gap 6 — Author Modular Figure-8 `millbrook_crossing` Route & Wire Built-In:**
  - Modular generator `crates/pp-course/examples/generate_millbrook_crossing.rs` + `millbrook_crossing/{lake,mountain,countryside,cityscape}.rs` producing a `6,001.4 m` grade-separated Figure-8 circuit (`71.0 m` ascent, `50.0%` L/R turn balance, `85°` over-tunnel crossing with `Δy = 14.50 m`).
  - Emitted `godot/routes/millbrook_crossing/route.json`.
  - Wired `Course::millbrook_crossing()`, `CourseChoice::MillbrookCrossing`, `pp-course-check --built-in`, and synced docs (`docs/course.md`, `docs/world.md`, `docs/course-design.md`, `docs/blender-assets.md`, `docs/assets.md`).

---

## Mandatory Review & Verification Gate

- [x] All 22 building/bridge/sidewalk/prop glTFs verified at `0` inverted closed shells (`ALL_22_CLEAN: True`) and visually inspected in Blender & Godot (`pp_rock_tunnel_{bay,portal}` rebuilt with clean cut-stone alpine masonry and zero sky gaps).
- [x] `./x course-check --strict godot/routes/millbrook_crossing/route.json` — **0 errors, 0 warnings**.
- [x] `./x course-check --strict --built-in` — all 3 built-in courses **0 errors, 0 warnings**.
- [x] `./x typecheck`, `./x lint`, and full workspace `./x test` — **100% green, 0 failures**.
- [x] `./x build` and `./x smoke` — **`PENGUIN_PASS_SMOKE_OK 0.1.18`** (`ready = 5161 ms`, well under `8000 ms` budget).
- [x] `./x course-shots millbrook_crossing` + 10 targeted Figure-8 verification shots (`target/shots/fig8-verify/`) visually inspected: solid Old Town storefronts & 3D sidewalks, 3 distinct bridges over clean lake channels, zero floating canal levees, zero underwater trees, lake-facing `QuayWall`, seamless alpine hillside wrapping the Rock Tunnel portal, clear glowing barrel vault interior, and seamless Figure-8 upper ridge crossing directly overhead.

---

## Progress Log

- **2026-12-14 — Plan Locked & Tracking Doc Created:**
  - Locked name (**Millbrook Crossing** / `millbrook_crossing`), theme (`alpine` valley band 12–95 m), full-showcase scope (15 new Blender models across Tier 1 & Tier 2 + all 7 engine gaps), and surface-aware `Crr` rolling resistance.
  - Documented strict **1 model per Gemini 4 Neon worker, 2-pass (draft → detail)** authoring rule.
  - Ready to begin model generation and Wave A–D implementation.
