# Redrock Caldera — Course & Asset To-Do

Master design specification and progress tracker for **Redrock Caldera**
(`redrock_caldera`): a shipped **`9.50 km`** (`23:00` lap at 200 W, **`183 m` ascent**) grade-separated
**desert Figure-8** showcase built on `godot/themes/desert.json` with a
turquoise desert oasis lagoon, ride-through Arroyo adobe town, road-spanning
natural sandstone arch, cut-stone rock tunnel, 2-switchback canyon climb to a
*Firewatch*-style caldera lookout tower, and a fast mesa overpass crossing right
over the tunnel.

Follows [course-design.md](course-design.md),
[course-lessons.md](course-lessons.md), [art-direction.md](art-direction.md),
and [blender-assets.md](blender-assets.md).

---

## Locked Design Decisions

| Decision | Choice | Notes |
| --- | --- | --- |
| **Course name / id** | **Redrock Caldera** (`redrock_caldera`) | Fourth built-in route alongside `penguin_pass`, `millbrook_crossing`, and `lonely_road` (first handcrafted `desert` flagship) |
| **Theme** | **`desert`** (terraced sandstone mesas, `0–185 m` band) | Warm ochre/terracotta sandstone, sage & saguaros, cool indigo shadows, smoking horizon volcano |
| **Length & pacing** | **`9.50 km`** (`23:00` lap at 200 W), **`183 m` ascent** | Fills the mid-length threshold gap between Millbrook Crossing (6 km) and Lonely Road (18 km); exact `50.0%` L/R turn balance; passes `./x course-check --strict` with 0 errors, 0 warnings |
| **Centerpiece** | **Figure-8 Over-Tunnel Crossing + Natural Sandstone Arch** | `76 m` cut-stone `RockTunnel` crossed at **`85.0°`** directly overhead by the descending mesa road (`Δy = 20.5 m`) on real terrain + ride straight underneath `pp_sandstone_arch` framing the volcano |
| **Water layout** | **Turquoise desert oasis (`water_table_y = -2.40 m`) + 3 short perpendicular bridge channels** | Strictly follows [course-lessons.md](course-lessons.md): flat valley water table + short perpendicular inlet/outlet `rivers` (`oasis_east`, `canyon_wash`, `oasis_west`) under 3 distinct bridges — zero parallel canals, zero floating levees, zero underwater flora |
| **Surface physics** | **Surface-aware `Crr` across 5 road surfaces** | Smooth asphalt, `brick-road` (Arroyo plaza), `gravel` (oasis shore), `off-road` (red-dirt badlands mining sector), and `concrete-plates` (tunnel approach / mesa bridge decks) |

---

## 4-Act Course Layout

```text
             [Act 3: Sandstone Rock Tunnel → El Mirador Climb (+185 m)]
                      /                                    \
        (Bridge #2: Iron Truss                     (Caldera Overlook Crest
          over Canyon Wash)                         & Lookout Tower)
                   /                                          \
[Act 2: Natural Sandstone Arch +        (Figure-8 X:           [Act 4: Fast Banked
 Red-Dirt Badlands & Water Tower]     Overpass +15.5 m         Mesa Descent + Overpass]
                   \                   over Tunnel)           /
        (Bridge #1: Stone Arch)                   (Bridge #3: Viaduct / Covered)
                      \                                    /
           [Act 1: Start Arch → Arroyo Oasis Town (Adobe Street & Mission Spire)
                            ← Turquoise Oasis Promenade Sprint Finish]
```

| Act | Distance | Grade | Road Surfaces | Set-Pieces, Framing & Sightlines |
| --- | --- | --- | --- | --- |
| **1. Arroyo Oasis Town** | `0.00 – 1.80 km` | `0%` → `+1.0%` | Smooth Asphalt → `brick-road` → Smooth | Flat launch (`>= 150 m` straddling `0 m`) under `pp_start_arch` straight through bilateral **Arroyo Adobe Town** (`VillageLane`, `crowds: high`): `pp_adobe_house_1/2`, `pp_adobe_cantina`, `pp_mission_belltower` spire, `pp_fountain` plaza (`pp_plaza_slab` + `pp_sidewalk_slab`), `pp_market_stall`, `pp_street_lamp`, `pp_bunting_span`, and `pp_palm_oasis_1/2` framing the turquoise oasis lagoon on the left. Crosses `oasis_east` on **Bridge #1 (`pp_bridge`, Stone Arch)** past a lakeside `river_dock`. |
| **2. Sandstone Arch & Badlands Sector** | `1.80 – 4.30 km` | `+0.5%` → `+3.5%` | `gravel` → `off-road` → Smooth | Sweeps along the palm-lined oasis shore then climbs gently into red-rock badlands. Rides directly **under `pp_sandstone_arch`** spanning the road with the smoking horizon volcano framed dead-ahead! Launches into the **Badlands Mining Sector** (`off-road` red dirt) past `pp_desert_watertower`, `pp_windmill_pump`, and weathered ruins (`pp_abandoned_barn`, `pp_abandoned_well`). Crosses the red-rock canyon wash on **Bridge #2 (`pp_bridge_truss`, Iron Truss)**. |
| **3. Sandstone Tunnel & El Mirador Climb** | `4.30 – 6.80 km` | `+0.5%` → `+8.5%` → `0%` crest | Smooth Asphalt (`StoneWall` & `Parapet`) | Approaches and dives into the **`76 m` `RockTunnel`** (`y = +2.0 m`, real mesa hillside wrapping the stone wing-walls & cornice). Exits straight onto **El Mirador** — a dramatic 2-switchback canyon shelf climb (`+185 m` ascent) with open outside sightlines overlooking the turquoise oasis lagoon and Arroyo Mission belltower below. Rewards with a `>= 120 m` flat summit breather (`|grade| <= 1.5%`) beside the *Firewatch*-style **`pp_lookout_tower`** facing the volcano. |
| **4. Mesa Overpass & Oasis Sprint** | `6.80 – 9.50 km` | `−5.5%` swoop → `0%` | Smooth Asphalt | Flowing banked mesa descent (eased `>= 60 m` before every bend, never steeper than `−6.0%`). **Crosses `85.0°` directly OVER the `76 m` `RockTunnel` (`Δy = 20.5 m`)** on seamless real terrain! Sweeps back down to oasis level across **Bridge #3 (`pp_bridge_covered`, Covered Timber)** over `oasis_west`, then hammers the flat **Oasis Promenade Sprint** (`QuayWall` on the lake-facing shore, oasis palms, bilateral adobe finish corridor & crowds) back under `pp_start_arch`. |

### Named Segments
1. **Badlands Gravel Sector** (`~2.10 – 3.70 km`, Sprint / Sector)
2. **El Mirador** (`~4.75 – 6.55 km`, Climb Cat 3)
3. **Oasis Promenade Sprint** (`~8.55 – 9.50 km`, Sprint into Finish Arch)

---

## Mandatory 3D Model Authoring Workflow

Every model below follows [art-direction.md](art-direction.md),
[blender-assets.md](blender-assets.md), and [course-lessons.md](course-lessons.md):

1. **Gemini 4 Neon (`gemini-4-neon-high`) ONLY — strictly ONE model & ONE pass per worker.**
2. **Two passes per model:**
   - **Pass 1 (Draft / Blockout):** Exact real-world dimensions, crisp matte silhouette, buried root/plinth skirt, road/camera clearance check, glTF export, fast Cycles preview `tools/models/previews/<id>_draft.png`.
   - **Pass 2 (Detail, Winding Audit & Manifest):** Smooth shading with crisp bevels, recessed architectural depth, linear `COLOR_0 >= 0.27` AO, shared material-named matte 512×512 seamless textures (`<material>_<variant>.png` per [blender-assets.md](blender-assets.md#textures) — reuse existing material PNGs and retire per-asset draft duplicates; `roughness >= 0.96`, `specularFactor = 0.0`, luminance `0.18..0.88`), **per-shell signed-volume outward winding verification (`0` inverted closed shells)**, 35° slope-grounding check, final Cycles preview `tools/models/previews/<id>.png`.
3. **Manifest & Credits registration:** Single clean sequential pass updating `godot/assets/manifest.json`, `godot/assets/penguin-pass/SOURCE.md`, and `docs/assets.md` after models finish Pass 2 (prevents parallel merge conflicts on `manifest.json`).

---

## Model Checklist (10 New Desert & Oasis Models)

> **Texture rule:** Pass 1 drafts created per-asset `*.png` textures; Pass 2 (and
> `pp_mission_belltower` from Pass 1 onward) must use shared material-named
> textures (`<material>_<variant>.png`, e.g. `stone_sandstone_coursed.png`,
> `adobe_terracotta.png`, `adobe_sand_buff.png`, `wood_weathered_cedar.png`,
> `bark_palm_date.png`, `foliage_palm_frond.png`, `metal_galvanized_steel.png`,
> `roof_terracotta_tile.png`) per [blender-assets.md](blender-assets.md#textures)
> and remove unreferenced per-asset duplicate PNGs.

### Tier 1 — Arroyo Town & Oasis Architecture (5 Models)

| # | Model ID | Script | Target Material Textures | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail) | Manifest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `pp_adobe_house_1` | `tools/models/pp_adobe_house_1.py` | `adobe_sand_buff.png`, `adobe_terracotta.png`, `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `fabric_awning_stripe.png` | `~7.8 × 6.8 m`, `~7.2 m` tall; terracotta/sand adobe, cedar vigas, deep-set windows, striped shade awning; plinth to `-1.2 m` | 2,000–3,800 | [x] | [x] | [x] |
| 2 | `pp_adobe_house_2` | `tools/models/pp_adobe_house_2.py` | `adobe_sand_buff.png`, `adobe_terracotta.png`, `stone_sandstone_coursed.png`, `wood_weathered_cedar.png` | `~8.2 × 7.0 m`, `~8.6 m` tall; stepped two-story pueblo terrace, timber balustrade, wooden ladder, clay pots; plinth to `-1.2 m` | 2,200–4,200 | [x] | [x] | [x] |
| 3 | `pp_adobe_cantina` | `tools/models/pp_adobe_cantina.py` | `adobe_sand_buff.png`, `roof_terracotta_tile.png`, `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `fabric_awning_stripe.png` | `~9.2 × 7.4 m`, `~8.4 m` tall; arched front arcade, turquoise/terracotta awning, outdoor tables & lantern; plinth to `-1.2 m` | 2,400–4,500 | [x] | [x] | [x] |
| 4 | `pp_mission_belltower` | `tools/models/pp_mission_belltower.py` | `adobe_sand_buff.png`, `roof_terracotta_tile.png`, `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `metal_patina_bronze.png` | `~11.0 × 9.8 m`, `~16.5 m` tall hero spire; curved mission gable, twin-arch open belfry w/ bronze bells, carved doors; plinth to `-1.6 m` | 3,000–5,500 | [x] | [x] | [x] |
| 5 | `pp_palm_oasis_1` | `tools/models/pp_palm_oasis_1.py` | `bark_palm_date.png`, `foliage_palm_frond.png`, `fruit_palm_dates.png` | `~10.5 m` tall gracefully curved ringed date palm w/ bold sculpted opaque arched fronds (zero alpha cards); roots to `-2.0 m` | 1,800–3,400 | [x] | [x] | [x] |

### Tier 2 — Desert Hero Set-Pieces & Oasis Flora (5 Models)

| # | Model ID | Script | Target Material Textures | Footprint / Clearance / Buried Root | Target Tris | Pass 1 (Draft) | Pass 2 (Detail) | Manifest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 6 | `pp_sandstone_arch` | `tools/models/pp_sandstone_arch.py` | `rock_sandstone.png` / `stone_sandstone_strata.png`, `stone_sandstone_talus.png` | **Spans road:** `~18.0 m` outer width, `>= 10.5 m` clear road opening, `>= 7.5 m` interior headroom, `~15.5 m` crown height; stratified red sandstone piers to `-3.5 m` | 2,800–5,200 | [x] | [x] | [x] |
| 7 | `pp_desert_watertower` | `tools/models/pp_desert_watertower.py` | `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `wood_redwood_stave.png`, `roof_cedar_shake.png`, `metal_galvanized_steel.png` | `~5.6 × 5.6 m` footprint, `~12.5 m` tall; heavy cross-braced timber trestle, banded redwood tank, conical roof, steel spout; footings to `-1.8 m` | 2,200–4,200 | [x] | [x] | [x] |
| 8 | `pp_windmill_pump` | `tools/models/pp_windmill_pump.py` | `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `metal_galvanized_steel.png`, `water_creek.png` | `~3.4 × 3.4 m` base, `~11.5 m` tall; timber lattice tower, 12-blade matte turbine wheel, tail vane, stone trough; footings to `-1.5 m` | 1,800–3,400 | [x] | [x] | [x] |
| 9 | `pp_lookout_tower` | `tools/models/pp_lookout_tower.py` | `stone_sandstone_coursed.png`, `wood_weathered_cedar.png`, `wood_painted_siding.png`, `roof_cedar_shake.png`, `glass_warm_window.png` | `~6.0 × 6.0 m` base, `~13.5 m` tall; *Firewatch*-inspired timber trestle, switchback stairs, wraparound catwalk, glazed cab, pyramidal roof; piers to `-2.0 m` | 2,800–5,200 | [x] | [x] | [x] |
| 10 | `pp_palm_oasis_2` | `tools/models/pp_palm_oasis_2.py` | `bark_palm_date.png`, `foliage_palm_frond.png`, `fruit_palm_dates.png` | `~8.5 m` tall twin-trunk leaning desert palm cluster (complementary to `pp_palm_oasis_1`, zero alpha cards); roots to `-2.0 m` | 1,800–3,400 | [x] | [x] | [x] |

---

## Implementation Plan (Small, Single-Concern Slices)

### Phase 1 — Tier 1 & Tier 2 Blender Models (1 Model × 1 Pass per `gemini-4-neon-high` Worker)
- [x] Wave 1A (Pass 1 drafts): `pp_adobe_house_1`, `pp_adobe_house_2`, `pp_adobe_cantina`, `pp_mission_belltower`, `pp_palm_oasis_1` (parallel, zero file overlap)
- [x] Wave 1B (Pass 1 drafts): `pp_sandstone_arch`, `pp_desert_watertower`, `pp_windmill_pump`, `pp_lookout_tower`, `pp_palm_oasis_2` (parallel, zero file overlap)
- [x] Visual review of all 10 Pass 1 draft previews
- [x] Wave 2A & 2B (Pass 2 detail + outward winding audit): 1 model per worker + visual review of all 10 final Cycles previews — **10 desert models at `0` inverted closed shells**
- [x] Manifest registration slice: register all 10 models in `godot/assets/manifest.json`, `SOURCE.md`, and `docs/assets.md` + run closed-shell winding verifier across all 10 glTFs
- [x] Texture deduplication sweep: retire per-asset draft PNG duplicates under `godot/assets/penguin-pass/textures/` — **`187 → 97` PNGs** (shared material-named textures per [blender-assets.md](blender-assets.md#textures))

### Phase 2 — Desert Landmarks & Built-In Course Wiring
- [x] Register desert landmark composers in `crates/pp-godot/src/world/landmarks.rs`:
  - `adobe_row` (bilateral Arroyo storefronts + `pp_sidewalk_slab` + `pp_street_lamp` + `pp_bench_planter` + `pp_palm_oasis_1/2`)
  - `adobe_square` (`pp_adobe_cantina` + `pp_fountain` + `pp_market_stall` + `pp_plaza_slab` + palms)
  - `mission_church` (`pp_mission_belltower` + `pp_plaza_slab` + courtyard wall + palms)
  - `sandstone_arch` (road-spanning `pp_sandstone_arch`, `spans_road: true`, centered cleanly on the carriageway)
  - `desert_watertower` (`pp_desert_watertower` + timber fence/crate siding)
  - `desert_windmill` (`pp_windmill_pump` + dry pasture/trough)
  - `lookout_tower` (`pp_lookout_tower` perched on the El Mirador summit crest)
  - `oasis_palms` (shoreline `pp_palm_oasis_1/2` + `pp_reeds`, strictly above `water_table_y + 0.45 m`)
- [x] Wire `Course::redrock_caldera()`, `CourseChoice::RedrockCaldera`, menu/shell display (`pp-course`, `pp-session`, `pp-view`, `pp-godot`, `pp-course-check --built-in`).

### Phase 3 — Modular 9.5 km Figure-8 Route Generator
- [x] Build `crates/pp-course/examples/generate_redrock_caldera.rs` (analytical 2-lobe Figure-8 closure, `0.00 m` gap, **`85.0°`** over-tunnel crossing with **`Δy = 20.5 m`** over the **`76 m` `RockTunnel`**)
- [x] Build modular per-zone files under `crates/pp-course/examples/redrock_caldera/`:
  - `oasis.rs` (3 short perpendicular bridge rivers, oasis shore, `river_dock`, `oasis_palms`, `QuayWall`, `oasis-sprint`)
  - `town.rs` (Arroyo Oasis Town `village-lane` zones, `brick-road` square, `adobe_row`, `adobe_square`, `mission_church`, `bunting`)
  - `badlands.rs` (`sandstone_arch`, `gravel` & `off-road` badlands sector, `desert_watertower`, `desert_windmill`, ruins)
  - `canyon.rs` (`76 m` `RockTunnel`, El Mirador 2-switchback climb, `lookout_tower` crest, Figure-8 mesa overpass descent)
- [x] Generate `godot/routes/redrock_caldera/route.json` — shipped lap **`9.50 km`**, **`183 m` ascent**, **`50.0%` L/R turn balance**, **`23:00`** at 200 W, **3 distinct bridge crossings** — and pass `./x course-check --strict --built-in` with **0 errors, 0 warnings**.

### Phase 4 — Visual & Engine Verification Gate
- [x] `./x typecheck && ./x lint && ./x test` — 100% green
- [x] `./x build && ./x smoke` — `PENGUIN_PASS_SMOKE_OK` within `8000 ms` ready budget
- [x] `./x course-shots redrock_caldera` — inspect top-down Figure-8 map SVG, elevation profile SVG, and all 6 tour PNGs
- [x] **14** targeted Godot verification shots (`target/shots/redrock-verify/`): Arroyo Adobe Town, Mission Plaza & Oasis, Stone Arch Bridge #1, **Riding Under `pp_sandstone_arch` framing Volcano**, Badlands Water Tower & Windpump, Iron Truss Bridge #2, **Rock Tunnel Portal (Outside + Inside)**, El Mirador Switchbacks + Lookout Tower, **Figure-8 Mesa Overpass (Chase + Helicopter)**, and Oasis Promenade Sprint!
- [x] Update `docs/course.md`, `docs/world.md`, `README.md`, and mark this tracker complete.
