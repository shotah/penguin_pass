# Penguin Pass — Overhaul & Asset To-Do

Master design specification and progress tracker for the **Penguin Pass**
(`penguin_pass`) flagship overhaul: redesigning our signature alpine grand tour
into a **dense, organic 16.5 km (`16 501.2 m`) flagship Alpine Grand Tour**
(`646.8 m` ascent, crest `641.5 m` deep in the alpine snow, `56:24` at 200 W,
max straight `370.0 m`, `41.6%` turn balance, `CV 0.34`, max dead `86.3 s`) up
to the visual, terrain, and world-building standard established by **Millbrook
Crossing** and **Redrock Caldera** — while preserving its distinct high-mountain
grand-loop identity.

Follows [course-design.md](course-design.md),
[course-lessons.md](course-lessons.md), [art-direction.md](art-direction.md),
[blender-assets.md](blender-assets.md), and [alpine-village.md](alpine-village.md).

---

## Locked Design Decisions

| Decision | Choice | Notes |
| --- | --- | --- |
| **Course name / id** | **Penguin Pass** (`penguin_pass`) | Flagship 16.5 km (`16 501.2 m`) high-density alpine grand tour; keeps its sweeping mountain-pass loop topology (distinct from Millbrook Crossing's and Redrock Caldera's Figure-8 circuits — zero biome reskinning) while killing the old 550–940 m ruler straights (`max straight = 370.0 m`) |
| **Theme & Elevation Band** | **`alpine`** (`0 m` valley → `641.5 m` snowy high col, `646.8 m` ascent) | Genuine 3-zone vertical progression: bilateral Swiss resort valley (`0–195 m`) → pine gorge & stone viaducts (`195–510 m`) → snow-blanketed high alpine col, avalanche snowshed, gondola ridge & summit monument (`510–642 m`, well above the `580 m` snowline) |
| **Hero Horizon Peak** | **Rebuilt `pp_mount_penguin`** | Full 2-pass (`gemini-4-neon-high` Draft → High Detail) rebuild fixing the invisible eye & poor horizon blending: cleaved alpine granite massif, valley-facing readable Rushmore eye & brow, proud skyline beak, wide snow shoulder matching `pp_massif_*` |
| **Avalanche Gallery Terrain** | **Millbrook-standard seamless mountain integration** | Fix `Field::with_gallery_mounds` & chunk meshing around `AvalancheGallery` so the snowy mountainside pours **flush onto and over** the cliff-side roof slab (zero floating roof wedge or disconnected snow lump!), plus verify clean `1.0 m` portal cuts on the Act 5 `RockTunnel` |
| **Living World Road Network** | **Fake connecting spur roads (`branch_roads`)** | Add reusable decorative spur/branch roads in `route.json` (`pp-course`, `pp-world`, `pp-godot`) — flared T/Y junctions curving smoothly away into pine woods, village lanes, closed winter passes, and side valleys with alpine road signs & swing gates so Penguin Pass feels like part of a real mountain road network |
| **Resort Village & High-Pass Polish** | **Full showcase upgrade** | Upgrade Km 0 valley village to snug bilateral resort town (`pp_alpine_lodge` + Millbrook village slabs/shops/bunting) and add 11 new alpine/pass/junction models across Tier 1 & Tier 2 |

---

## 6-Act Grand Alpine Tour Layout ("Valley Resort → Clouds → High Snow Col")

```text
                [Act 4: Col du Pingouin Saddle (~830 m, Deep Snow)]
           (Pass Monument • Gondola Summit Station • Refuge Hut & Ski Terrace •
                     Snow Closed Pass Junction • Mount Penguin Looming)
                     /                                            \
     [Act 3: Above-Clouds Snow Climb]                   [Act 5: Fast Alpine Descent]
    (Compound Hairpins • Viaduct #2                      (Gondola Pylons • Canyon Horseshoe •
     Framing Mount Penguin • Alpine Chapel •              Viaduct #3 over Waterfall Gorge •
     Avalanche Gallery w/ Flush Snow Slope)               Cut-Stone Rock Tunnel • Side-Valley Spur)
                     \                                            /
     [Act 2: Pine Gorge & Viaduct #1]                   [Act 6: Valley Meadow Return]
    (Hay Barns • Forest Tunnel • Old Quarry               (Winery Lane Spur • Meadow S-Bends •
     Closed Spur • Mid-Climb Balcony Viaduct)              Bilateral Village Finish Sprint)
                     \                                            /
                [Act 1: Penguin Valley Resort Village (Km 0, 0 m)]
          (Start Arch • Alpine Lodge • Shops • Plaza • Creek Bridge • Side-Lane Spurs)
```

| Act | Distance | Elevation & Grade | Key Visual Upgrades, Set-Pieces & Fake Connecting Roads |
| --- | --- | --- | --- |
| **1. Penguin Valley Resort Village** | `0.00 – 2.70 km` | `0 → 25 m` (`0%` → `+1.7%`) | Replace empty grey stone walls with a snug bilateral alpine village (`pp_start_arch`, `pp_alpine_lodge`, `pp_shop_bakery`, `pp_shop_bike`, `pp_house_1/2`, `pp_church`, `pp_fountain`, `pp_sidewalk_slab`, `pp_plaza_slab`, `pp_street_lamp`, `pp_bunting_span`). Cross Stone Creek Bridge (`pp_bridge`) with rebuilt **Mount Penguin** framed dead-ahead! **Spurs:** Km `0.38` cobblestone village side-lane (`"Village Square"`); Km `2.25` gravel valley connector (`"Millbrook Valley 18 km"`). |
| **2. Pine Gorge & Viaduct #1 Balcony** | `2.70 – 7.10 km` | `25 → 380 m` (`+6%` → `+9.7%` → `+2%` breather) | Rich alpine pastures with timber `pp_hay_barn`s, grazing herds, dense pine tunnels opening onto panoramic balconies, and **Viaduct #1 (`pp_viaduct`)** over a deep forested gorge. **Spur:** Km `6.85` cobbled old service track turning uphill into pines behind `pp_road_barrier_gate` (`"Old Quarry Rd — Closed"`). |
| **3. Cloud Line, Hairpins & Avalanche Gallery** | `7.10 – 12.20 km` | `380 → 810 m` (`+7.4%` → `+10.9%`) | Climb pierces the `~450 m` valley cloud deck into high snowfields! Two compound-eased hairpins with numbered hairpin markers & cheer pockets, perched `pp_alpine_chapel` overlooking the lower road, **Viaduct #2 (`pp_viaduct`)** framing **Mount Penguin** dead-ahead, `pp_gondola_pylon`s ascending the snowy ridge, `pp_snow_fence` & `pp_snow_pole_marker` verges, and the **72 m Avalanche Gallery** (`~11.8 km`) with the snowy hillside pouring **flush onto its roof**. **Spur:** Km `10.35` snowy lift-access road (`"Gondola Mid-Station 1.2 km"`). |
| **4. Col du Pingouin Summit Saddle** | `12.20 – 15.10 km` | `800 – 835 m` (rolling `±4%` snow ridge) | True high-alpine payoff: iconic **`pp_pass_monument`** ("COL DU PINGOUIN 2420 m") stone obelisk & terrace, **`pp_gondola_station`** terminal with hanging cable cars, **`pp_hut`** summit refuge dressed with `pp_ski_rack_bench` & trail kiosk, timber `pp_snow_fence`s, and sweeping views of Mount Penguin & flanking `pp_massif_*` peaks. **Spur:** Km `13.10` snowy high-pass turnoff gated by `pp_road_barrier_gate` (`"Glacier Pass — Winter Closed"`). |
| **5. High Canyon Descent & Rock Tunnel** | `15.10 – 23.80 km` | `820 → 40 m` (`−6.5%` → `−9.6%`) | Flowing banked snow-to-pine descent, mountain-shoulder horseshoe, **Viaduct #3 (`pp_viaduct`)** soaring over a `pp_waterfall` gorge, and the **64 m `RockTunnel`** (`~22.1 km`) verified to Millbrook's razor-clean `1.0 m` cut-stone portal standard. **Spur:** Km `19.40` paved side-valley connector curving behind a granite spur (`"East Valley 9 km"`). |
| **6. Valley Return & Resort Sprint** | `23.80 – 25.00 km` | `40 → 0 m` (`−4%` → `0%`) | Open alpine meadow return past `pp_winery` and `pp_hay_barn`s, **Spur:** Km `24.10` country lane (`"Winery Lane"`), hammering into the bilateral village finish corridor & cheering crowds under `pp_start_arch`. |

### Named Segments (Preserved & Polished)
1. **Village Creek Sprint** (`0 – 300 m`, Sprint)
2. **Forest Gorge Climb** (`~2.6 – 5.9 km`, Cat 2)
3. **Col du Pingouin** (`~7.1 – 12.2 km`, Cat 1)

---

## Mandatory 3D Model Authoring Workflow

Every model below follows [art-direction.md](art-direction.md),
[blender-assets.md](blender-assets.md), and [course-lessons.md](course-lessons.md):

1. **Gemini 4 Neon (`gemini-4-neon-high`) ONLY — strictly ONE model & ONE pass per worker.**
2. **Two passes per model:**
   - **Pass 1 (Draft / Blockout):** Exact real-world dimensions, crisp matte silhouette, buried root/plinth skirt below `Z = 0.0`, road/camera clearance check, glTF export, fast Cycles preview `tools/models/previews/<id>_draft.png`. Visually inspect before Pass 2.
   - **Pass 2 (High Detail, Winding Audit & Polish):** Smooth shading by default (`face.smooth = True`) with clean bevels and selective `40–55°` creases, recessed architectural depth, smooth linear `COLOR_0 >= 0.27` AO, reuse canonical shared `mat_*.png` textures in `godot/assets/penguin-pass/textures/` (`mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_plaster.png`, `mat_alpine_roof_slate.png`, `mat_alpine_roof_tile.png`, `mat_forged_iron.png`, `mount_penguin_rock.png`, `rock_granite.png`; zero per-model duplicate textures!), **per-shell signed-volume outward winding verification (`0` inverted closed shells)**, 35° slope-grounding check, final Cycles preview `tools/models/previews/<id>.png`.
3. **Manifest & Credits registration:** Single clean sequential pass updating `godot/assets/manifest.json`, `godot/assets/penguin-pass/SOURCE.md`, and `docs/assets.md` after Pass 2 finishes (zero parallel merge conflicts on `manifest.json`).

---

## Model Checklist (12 Models — 1 Hero Rebuild + 11 New Alpine Showcase Models)

### Hero Horizon Rebuild (1 Model)

| # | Model ID | Script | Shared Material Textures | Footprint / Grounding / Key Fix | Target Tris | Pass 1 (Draft) | Pass 2 (Detail) | Manifest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `pp_mount_penguin` | `tools/models/pp_mount_penguin.py` | `mount_penguin_rock.png` (read-only shared w/ `pp_massifs`) | `~500 m` span, `+185 m` snow crown, `-100 m` concave buried apron; **bold valley-readable Rushmore eye & brow**, proud right-skyline beak, cleaved granite faces matching `pp_massif_*` | 12,000–24,000 | [x] | [x] | [x] |

### Tier 1 — High-Alpine Pass, Snow & Village Heroes (6 Models)

| # | Model ID | Script | Shared Material Textures | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail) | Manifest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | `pp_alpine_lodge` | `tools/models/pp_alpine_lodge.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_plaster.png`, `mat_alpine_roof_slate.png`, `lookout_tower_glass.png` | `~14.0 × 10.5 m`, `~13.5 m` tall grand 3-story alpine resort hotel/lodge; stone ground arcade, wraparound carved timber balconies, flower boxes, steep snow-dusted eaves, glowing windows; plinth to `-1.6 m` | 3,500–6,000 | [x] | [x] | [x] |
| 3 | `pp_pass_monument` | `tools/models/pp_pass_monument.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_granite_flagstone.png`, `mat_forged_iron.png` | `~5.2 × 4.6 m` stepped stone terrace, `~6.8 m` tall sculpted granite **Col du Pingouin** summit obelisk w/ carved crest medallion, bronze elevation plaque & timber pass boards; plinth to `-1.4 m` | 1,600–3,000 | [x] | [x] | [x] |
| 4 | `pp_gondola_station` | `tools/models/pp_gondola_station.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `mat_forged_iron.png`, `bridge_covered_red.png` | `~12.5 × 9.0 m`, `~11.0 m` tall timber-and-stone alpine cable-car terminal; cantilevered boarding gantry, exposed bullwheel truss, hanging retro matte-red & sun-yellow gondola cabin; plinth to `-2.0 m` | 3,200–5,500 | [x] | [x] | [x] |
| 5 | `pp_gondola_pylon` | `tools/models/pp_gondola_pylon.py` | `mat_alpine_stone.png`, `mat_forged_iron.png`, `bridge_covered_red.png` | `~4.4 × 4.4 m` concrete/stone footing, `~18.5 m` tall tapered steel-lattice ski-lift tower w/ dual cross-arm sheave batteries & suspended passing gondola cabin; footing to `-2.5 m` | 1,800–3,200 | [x] | [x] | [x] |
| 6 | `pp_snow_fence` | `tools/models/pp_snow_fence.py` | `mat_alpine_wood.png`, `mat_forged_iron.png` | Modular `6.0 m` long × `1.8 m` deep, `~2.2 m` tall angled slatted-timber alpine avalanche/drift snow fence w/ rear A-frame braces & iron bolts; struts buried to `-0.9 m` | 450–950 | [x] | [x] | [x] |
| 7 | `pp_alpine_chapel` | `tools/models/pp_alpine_chapel.py` | `mat_alpine_plaster.png`, `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `town_hall_copper.png` | `~7.0 × 9.5 m`, `~13.8 m` tall crisp high-mountain Dolomites/Swiss whitewashed chapel w/ steep pitched roof, slender copper-capped bellcote spire, arched timber porch; plinth to `-1.8 m` | 2,400–4,200 | [x] | [x] | [x] |

### Tier 2 — Road Network, Living Pass & Alpine Meadow Props (5 Models)

| # | Model ID | Script | Shared Material Textures | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail) | Manifest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | `pp_road_junction_sign` | `tools/models/pp_road_junction_sign.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_forged_iron.png`, `road_props_paint.png` | `~0.9 × 0.9 m` stone cairn base, `~3.8 m` tall alpine timber/iron junction post w/ 3 angled European directional arrow blades & iron finial cap; footing to `-0.9 m` | 500–1,000 | [x] | [x] | [x] |
| 9 | `pp_road_barrier_gate` | `tools/models/pp_road_barrier_gate.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_forged_iron.png`, `bridge_covered_red.png` | Spans `~7.6 m` across a fake connecting spur road (`~1.25 m` bar height); stone/timber pivot piers, striped red-and-cream alpine pass-closure boom arm + warning diamond plate; piers to `-1.2 m` | 650–1,300 | [x] | [x] | [x] |
| 10 | `pp_ski_rack_bench` | `tools/models/pp_ski_rack_bench.py` | `mat_alpine_wood.png`, `mat_alpine_stone.png`, `bridge_covered_red.png`, `road_props_paint.png` | `~4.4 × 1.8 m`, `~2.4 m` tall summit refuge terrace set: heavy larch bench, timber ski rack holding colorful retro alpine skis, & roofed trail-map board; footings to `-0.8 m` | 900–1,800 | [x] | [x] | [x] |
| 11 | `pp_hay_barn` | `tools/models/pp_hay_barn.py` | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png` | `~8.4 × 6.6 m`, `~7.2 m` tall traditional weathered dark-larch alpine meadow *stadel* hay barn raised on stone staddle piers w/ timber ramp & split-shingle roof; piers to `-1.6 m` | 1,800–3,200 | [x] | [x] | [x] |
| 12 | `pp_snow_pole_marker` | `tools/models/pp_snow_pole_marker.py` | `mat_alpine_wood.png`, `road_props_paint.png` | `~0.25 × 0.25 m` base, `~3.2 m` tall orange-and-black banded alpine winter snow-depth road marker pole w/ angled reflector cap; buried to `-0.8 m` | 180–400 | [x] | [x] | [x] |

### Existing `pp_*` Library Models Reused on Penguin Pass
- **Village & Resort:** `pp_start_arch`, `pp_shop_bakery`, `pp_shop_bike`, `pp_town_hall`, `pp_house_1/2`, `pp_church`, `pp_fountain`, `pp_farmhouse`, `pp_winery`, `pp_market_stall`, `pp_street_lamp`, `pp_bench_planter`, `pp_bunting_span`, `pp_sidewalk_slab`, `pp_plaza_slab`
- **Bridges, Galleries & Water:** `pp_bridge`, `pp_viaduct`, `pp_avalanche_gallery_bay`, `pp_rock_tunnel_portal`, `pp_rock_tunnel_bay`, `pp_waterfall`, `pp_pond`, `pp_creek`
- **Summits, Flora & Life:** `pp_hut`, `pp_massif_{horn,ridge,wall,cirque}`, `pp_pine_1..8`, `pp_broadleaf_1..5`, `pp_forest_clump_*`, `pp_dead_tree_alpine_1/2`, `pp_rock_*`, `pp_cliff_granite_*`, all 10 `pp_fan_*` spectators (cold/temperate wardrobes), animated pasture herds (`pp_cow_*`, `pp_sheep`)

---

## Engine & World-Building Gaps Checklist (4 Focused Slices)

### Gap 1 — Mount Penguin Seating & Horizon Readability (`pp-godot`)
- [x] Review `plan_mount_penguin` & `alpine_peak_envelope` in `crates/pp-godot/src/world/bake.rs` after Pass 2 of `pp_mount_penguin` lands so the new wider/taller massif seats naturally into the mountain amphitheatre (`165..235 m` horizon saddle cradle on the exact Km 0 sightline ray, `scale = 4.2..4.6`, buried `-100 m` concave apron).

### Gap 2 — Avalanche Gallery Landscape Integration (`pp-world`, `pp-godot`, `tools/models/pp_gallery.py`)
- [x] Fix `Field::with_gallery_mounds` (`avalanche_gallery_cliff_height` continuous `d = 4.55..185 m` rocky/snowy mountainside cliff with `105 m` along-road feathering and switchback protection), widen `pp_avalanche_gallery_bay` uphill snow-talus roof apron to `X = -9.20 m`, relocate the gallery into true snow (`599–607 m` on Summit Kick), and verify clean Act 5 `RockTunnel` portals.

### Gap 3 — Fake Connecting Roads (`branch_roads` System: `pp-course`, `pp-world`, `pp-godot`)
- [x] **Schema (`pp-course/src/course.rs`):** Backwards-compatible `branch_roads: Vec<BranchRoad>` with full `Course::reversed()` mirroring.
- [x] **Terrain & Scatter Clearance (`pp-world`, `pp-godot/src/world/scenery.rs`, `landmarks.rs`):** Smooth roadbed grading (`6.0..9.5 m` banked-curve protection), scatter/furniture/guardrail/prop breaks, and auto-placed pasture clearance.
- [x] **Junction Ribbon Mesh & Props (`pp-godot/src/world/bake.rs`, `upload.rs`, `road.rs`):** Outer-edge-clipped (`>= 2.25 m`, `2.32 m` leading edge) flared spur ribbons, `render_priority = 2` vs `0`, terrain-hugging cross-sections with buried tips, and auto-staged `pp_road_junction_sign` + `pp_road_barrier_gate`.

### Gap 4 — High-Alpine Furniture, Landmarks & Modular `penguin_pass` Rebuild (`pp-course`, `pp-godot`)
- [x] Extended `RoadFurniture` with `SnowFence` (`7.8 m` uphill, single-sided) and `SnowPoles` (`42 m`, `0.65×` single-sided, strictly above `snow_full_m = 589 m`).
- [x] Registered all 5 new landmark composers (`alpine_resort_village`, `pass_summit`, `gondola_terminal`, `alpine_chapel`, `hay_barn`) and wired `pp_fence_gate` into `build_fence_pen`.
- [x] Modularized `crates/pp-course/examples/generate_penguin_pass.rs` under `crates/pp-course/examples/penguin_pass/` and rebuilt the 16.5 km `route.json` with `--strict` zero-warning compliance.

---

## Phased Execution Plan (Single-Concern Slices)

### Phase 1 — Mount Penguin Rebuild (2-Pass `gemini-4-neon-high`)
- [x] **1A:** Pass 1 Draft of `pp_mount_penguin` (`tools/models/pp_mount_penguin.py`) + visual inspection of `pp_mount_penguin_draft.png`
- [x] **1B:** Pass 2 High-Detail Polish of `pp_mount_penguin` + winding audit + `manifest.json` update + visual inspection of `pp_mount_penguin.png`
- [x] **1C:** Tune `plan_mount_penguin` & `alpine_peak_envelope` horizon saddle cradle in `bake.rs` + verify in-game Km 0 framing!

### Phase 2 — Tier 1 & Tier 2 Alpine Models (1 Model × 1 Pass per `gemini-4-neon-high` Worker)
- [x] Wave 2A (Pass 1 drafts, parallel): `pp_alpine_lodge`, `pp_pass_monument`, `pp_gondola_station`, `pp_gondola_pylon`, `pp_snow_fence`, `pp_alpine_chapel`
- [x] Wave 2B (Pass 1 drafts, parallel): `pp_road_junction_sign`, `pp_road_barrier_gate`, `pp_ski_rack_bench`, `pp_hay_barn`, `pp_snow_pole_marker` (+ bonus `pp_fence_gate`)
- [x] Visual review of all 11 Pass 1 draft previews
- [x] Wave 3A & 3B (Pass 2 detail + outward winding audit, 1 model per worker) + visual review of all final previews
- [x] Sequential manifest registration slice (`manifest.json`, `SOURCE.md`, `docs/assets.md`) + `0` inverted closed-shell check across all models

### Phase 3 — Engine Slices (Sequential / Zero-Overlap)
- [x] **3A — Avalanche Gallery Landscape Fix:** `Field::with_gallery_mounds` (`avalanche_gallery_cliff_height` continuous `185 m` mountainside cliff) + widened uphill snow-talus apron on `pp_avalanche_gallery_bay` + V-shaped meandering viaduct gorges & steep-cliff triplanar granite shader
- [x] **3B — Fake Connecting Roads (`branch_roads`):** `pp-course` schema & reverse support → `pp-world` terrain grading (`6.0..9.5 m` banked-curve protection) & scatter/furniture breaks → `pp-godot` outer-edge-clipped flared spur ribbons (`>= 2.25 m`, `render_priority = 2` vs `0`), terrain-hugging skirts, and junction sign/gate placement
- [x] **3C — High-Alpine Furniture & Landmark Composers:** `SnowFence` (`7.8 m` uphill) / `SnowPoles` (`42 m`, `0.65×` single-sided, snow-only) furniture + `alpine_resort_village`, `pass_summit`, `gondola_terminal`, `alpine_chapel`, `hay_barn` + `pp_fence_gate` pen wiring + guardrail & fan barrier-clearance fixes

### Phase 4 — Modular Penguin Pass Route Upgrade & Verification Gate
- [x] Modularize `generate_penguin_pass.rs` (`examples/penguin_pass/{elevation,zones,features,landmarks,branches}.rs`) + emit redesigned 16.5 km `godot/routes/penguin_pass/route.json` with bilateral resort village, `"water_table_y": -1.55` + `village_creek`, high-snow set-pieces, restrained furniture (`33/53` zones `"none"`), snow-only poles/fences, cliffside snowy Avalanche Gallery, and 7 fake connecting roads
- [x] `./x course-check --strict --built-in` — **0 errors, 0 warnings** across all built-in courses
- [x] `./x typecheck && ./x lint && ./x test-unit` — 100% green across all 20 crates
- [x] `./x build && ./x smoke` — `PENGUIN_PASS_SMOKE_OK 0.1.20` inside `8000 ms` ready budget (`~5.0–6.5 s`)
- [x] `./x course-shots penguin_pass` + targeted Godot verification shots (Km 0 Mount Penguin, banked gravel branch junction, high-snow viaduct V-gorge, snowy cliffside Avalanche Gallery, Col du Pingouin summit crest & snow poles, Act 5 Rock Tunnel)
- [x] Update `docs/course.md`, `docs/course-design.md`, `docs/blender-assets.md`, `docs/course-lessons.md`, and `docs/penguin-pass-todo.md`.

---

## Progress Log

- **2026-12-18 — Overhaul Plan Created & Mount Penguin Pass 1 Launched:**
  - Audited baseline `penguin_pass` shots (`01-start.png`, `04-summit-crest.png`, `docs/img/shots/showcase/penguin-pass-ride.png`).
  - Confirmed root causes: Mount Penguin's eye was an occluded grey dimple washed out by 3.5 km distance fog on a smooth vertical-taffy silhouette; Avalanche Gallery stopped the terrain mound at `d = 7.2 m` leaving a floating roof gap; Km 0 village and high snow col were sparse compared to Millbrook Crossing and Redrock Caldera.
  - Locked 12-model roster (rebuilt `pp_mount_penguin` + 11 new alpine/pass/junction models), Millbrook-standard avalanche gallery terrain fix, and reusable `branch_roads` fake connecting road network.
  - Launched Pass 1 (Draft) of `pp_mount_penguin` on Gemini 4 Neon.
- **2026-12-18 — Overhaul Complete & Live-Ride Polish Verified:**
  - Completed Pass 2 of `pp_mount_penguin`, all 11 alpine showcase models, `pp_fence_gate`, and widened `pp_avalanche_gallery_bay` (`0` inverted shells, shared read-only `mat_*.png` textures).
  - Shipped redesigned 16.5 km (`16 501.2 m`, `646.8 m` ascent) Penguin Pass with `"water_table_y": -1.55`, perpendicular `village_creek`, 7 `branch_roads`, snow-only `snow-poles` (`42 m`, `0.65×`, single-sided) and `snow-fence` (`7.8 m` uphill), restrained roadside furniture (`33/53` zones `"none"`), and high-snow cliffside Avalanche Gallery.
  - Resolved every live-ride visual issue: outer-edge-clipped branch spurs + `render_priority = 2` vs `0` transparent ordering + `6.0..9.5 m` banked-curve protection, V-shaped meandering `220 m` viaduct gorges + non-periodic triplanar granite cliff shading, continuous `185 m` Avalanche Gallery mountainside cliff, and Km 0 Mount Penguin horizon saddle cradle.
  - Passed full `./x fmt`, `./x lint`, `./x typecheck`, `./x test-unit`, `./x course-check --strict --built-in`, `./x build`, `./x smoke`, `./x course-shots penguin_pass`, and 5 targeted spot-check captures; captured all lessons in `docs/course-lessons.md`.
