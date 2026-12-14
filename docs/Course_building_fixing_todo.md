# Course Building & Fixing To-Do

Master tracking doc for taking Penguin Pass courses from "okay / robotic" to natural, cyclist-first, unforgettable rides — with codified rules and automated checks for every agent and human authoring or generating courses.

## Why current courses feel robotic (baseline diagnosis)

- **Generated non-mountain roads (`crates/pp-routegen/src/plan.rs` `winding`)** are single-sign convex rounded polygons — zero left/right S-bends or meanders.
- **Generated mountains (`plan.rs` `mountain`)** are rigid parallel ±180° East-West switchback combs with constant climb/descent radii.
- **Abrupt curvature steps (`line → constant arc`)** create a compass-and-ruler camera snap instead of clothoid / compound-arc corner easements.
- **Grade is decoupled from geometry (`grade.rs`)** and repeats one 4-step template regardless of hairpins or vistas.
- **`route.json` carries almost no world logic**, forcing `penguin_pass` village/hut placement to be hardcoded in Rust (`crates/pp-godot/src/world/terrain.rs`), while `pp-world::place_landmarks` ignores `seed` and `rarity` and `pp-godot/src/world/landmarks.rs` ignores `godot/themes/*.json` landmark definitions.
- **Scenery and terrain are blind to the cyclist's eye:** flat `400 m` landmark spacing ignores 200 W speed differences (12 km/h climb vs 70 km/h descent), `relief.rs` uses random sidehill noise instead of directed cuts/drop-offs, and `scatter.rs` crowds trees on the outside of elevated bends.

---

## Execution Waves & Ownership (Zero File Overlap)

| Wave | Win | Owner Crate(s) & Key Files | Status |
| --- | --- | --- | --- |
| **Wave 1** | **Win #1** — Codified Course Design Rules & `./x course-check` Linter | `docs/course-design.md`, `crates/pp-course/src/lint.rs`, `crates/pp-course/src/bin/pp-course-check.rs`, `x` | Done |
| **Wave 2** | **Win #2** — Organic Track Shapes (Compound Easements, Spline Blueprint Compiler, `generate_organic`) | `crates/pp-routegen/src/{easement,blueprint,organic}.rs`, `docs/route-generator.md` | Done |
| **Wave 2** | **Win #4** — Course Logic in `route.json` (`zones`, pinned `landmarks`, `segments`, `cut_side` in `relief.rs`) | `crates/pp-course/src/course.rs`, `crates/pp-course/src/lint.rs`, `crates/pp-view/src/relief.rs`, `crates/pp-world/src/heightfield.rs`, `docs/course.md` | Done |
| **Wave 3** | **Win #3** — Ride-Time Beat Pacing, Outside-of-Bend Vista Clearing & World Wiring | `crates/pp-world/src/landmarks.rs`, `crates/pp-view/src/scatter.rs`, `crates/pp-godot/src/world/{landmarks,scenery,terrain,bake,mod}.rs`, `docs/world.md` | Done |
| **Wave 3** | **Win #5** — Named Segments & Climb Micro-Goals (Hairpin signs, summit countdowns, cheer pockets) | `crates/pp-segments/src/segment.rs`, `crates/pp-world/src/climb_cues.rs`, `crates/pp-godot/src/banners.rs`, `crates/pp-godot/src/world/crowds.rs`, `docs/segments.md` | Done |
| **Wave 4** | **Win #6** — Automated Course Review Sheet (Annotated SVGs + JSON) & Multi-Act `./x shots` Tour | `crates/pp-course/src/{report.rs,bin/pp-course-check.rs}`, `godot/tests/shot.gd`, `x`, `docs/course-design.md` | Done |

---

## Detailed Checklist Across All 6 Wins

### Win #1 — Automated Course Linter (`./x course-check`) + `docs/course-design.md`
- [x] Write `docs/course-design.md` covering cyclist-first pacing, anti-robot track geometry, grade–curvature coupling, narrative act structure, observer sightlines, and the mandatory review gate.
- [x] Implement `pp_course::lint::lint_course(&Course)` checking:
  - [x] Start/finish flat (`>= 150 m` straddling distance 0)
  - [x] Turn sign balance (ban single-sign convex polygons)
  - [x] Straight-length diversity (CV & biome caps)
  - [x] Anti-comb parallel hairpin detector
  - [x] Compound corner easement check on tight bends
  - [x] Grade–curvature coupling (hairpin breathers; no steep blind drops into tight bends)
  - [x] Crossing deck smoothness & alignment
  - [x] Simulated 200 W ride-time beat pacing (max dead stretch in seconds)
  - [x] Visual stacking (plan clearance + vertical separation on terraced mountain passes)
  - [x] Sustained climb crest/summit payoff
- [x] Add `pp-course-check` CLI binary and `./x course-check` command.
- [x] Run baseline check against `penguin_pass` and `lonely_road`.
- [x] Wire `docs/course-design.md`, `docs/Course_building_fixing_todo.md`, and `./x course-check` into `AGENTS.md` and `.cursor/rules/course-design.mdc`.

### Win #2 — Organic Track Shapes (Compound Easements + Waypoint Blueprint + Organic `pp-routegen`)
- [x] Preserve v1 `pp_routegen::generate()` byte-for-byte (all locked FNV-1a fingerprints remain unchanged).
- [x] Add compound-arc corner easement compiler (`wide entry → apex → wide exit`) to eliminate `line → arc` snaps.
- [x] Add high-level **Course Blueprint** builder (2D control waypoints / macro acts → smooth G1 biarcs + easements + exact closure + 3D length fit + automatic hairpin grade easing).
- [x] Add `generate_organic(&RouteSpec)` producing natural S-meander loops for Flat/Rolling/Desert and asymmetric, skewed-heading hairpin clusters + scenic traverses for Mountain, with varied climb personalities (*progressive*, *staircase*, *false flat + wall*, *punchy rollers*, *steady tempo*).
- [x] Verify generated organic routes pass `pp_course::lint_course` with zero errors across presets and seeds.
- [x] Update `docs/route-generator.md`.

### Win #3 — Ride-Time Beat Pacing + Outside-of-Bend Vista Clearing + World Wiring
- [x] Replace flat `400 m` spacing in `pp-world::place_landmarks` with simulated **200 W ride-time pacing** (~55–85 s between visual beats).
- [x] Properly honor `seed`, `rarity`, theme landmark definitions, `course.landmarks()` pinned set-pieces, and `course.horizon_bearing_rad()`.
- [x] Add automatic **outside-of-bend vista clearing** on elevated bends (`scatter.rs` / `scenery.rs`) so trees open up panoramic views instead of blocking them.
- [x] Wire `course.zones()` (`scatter_density`, `enclosure`, `cut_side`, `furniture`) into `Field` relief, scatter, and roadside props.
- [x] Support `PinnedLandmark` cleanly in `pp-godot/src/world/` so authored courses don't need Rust hardcoding like `penguin_pass_*`.
- [x] Update `docs/world.md`.

### Win #4 — Course Logic in `route.json` (`zones`, `landmarks`, `segments`, `cut_side`)
- [x] Extend `Course` / `route.json` schema (100% optional & backwards-compatible):
  - [x] `zones`: distance ranges with `enclosure` (`open`, `forest-tunnel`, `canyon-cut`, `open-left`, `open-right`, `village-lane`), `cut_side` (`none`, `left`, `right`, `both`), `scatter_density`, `crowds`, and `furniture` (`none`, `stone-wall`, `wood-fence`, `parapet`, `guardrail`).
  - [x] `landmarks`: pinned landmarks (`id`, `distance_m`, `side`, `road_m`, `footprint_m`, `parallel_to_road`).
  - [x] `named_segments`: authored named timed segments (`id`, `name`, `kind`, `start_m`, `end_m`, optional `category`).
  - [x] `horizon_bearing_rad` on `CourseMeta`.
- [x] Extend `crates/pp-view/src/relief.rs` and `crates/pp-world/src/heightfield.rs` to honor directed `cut_side` (reliable rock wall on the inside, valley drop-off on the outside).
- [x] Update `pp_course::lint` to count authored `zones` and `landmarks` as visual beats.
- [x] Update `docs/course.md`.

### Win #5 — Named Segments & Climb Micro-Goals
- [x] Update `pp-segments` to honor `course.named_segments()` when declared, falling back seamlessly to auto-detection.
- [x] Add pure-Rust **Climb Cue Planner** (`crates/pp-world/src/climb_cues.rs`) generating:
  - [x] Numbered hairpin markers on sustained climbs
  - [x] Summit distance countdown cues (`2 km`, `1 km`, `500 m`)
  - [x] Climb kick & crest cheer-pocket locations
- [x] Render climb micro-cue signs in `crates/pp-godot/src/banners.rs` and wire zone/climb crowd density into `crates/pp-godot/src/world/crowds.rs`.
- [x] Update `docs/segments.md`.

### Win #6 — Course Review Sheet & Multi-Act `./x shots` Verification
- [x] Extend `pp-course-check` (`--report-dir <dir>`) to generate an annotated **Course Review Sheet**:
  - [x] Top-down SVG map colored by grade with crossings, zones, hairpins, and landmarks marked
  - [x] Elevation profile SVG with simulated 200 W beat markers, named segments, and dead-stretch highlights
  - [x] JSON metrics summary + tour stops file
- [x] Add multi-act rider's-eye course tour mode to `godot/tests/shot.gd` and `./x course-shots <course> [dir]` (Start, Mid-Climb, Tightest Bend, Summit Crest, Fast Descent, Aerial Overview).
- [x] Run end-to-end verification on built-in courses and verify output PNGs & SVGs.
- [x] Update `docs/course-design.md` and `AGENTS.md`.

---

## Phase B — World Immersion, Horizon Overhaul & Release-Ready Courses

Addresses three core visual immersion gaps noticed on rides: (1) the "causeway effect" where ground slopes away on both sides exposing empty far terrain, (2) the sharp 120 m tree cutoff line, and (3) smooth cone-like background mountains lacking alpine facets and layered depth — plus upgrading `penguin_pass` and `lonely_road` so both built-in courses pass `./x course-check` cleanly for release.

| Wave | Task | Owner Files | Status |
| --- | --- | --- | --- |
| **Wave 5** | **B1** — Blender Distant Forest Clumps (`pp_forest_clumps.py`) & Hero Alpine Massif Kit (`pp_massifs.py`) | `tools/models/pp_{forest_clumps,massifs}.py`, `godot/assets/penguin-pass/`, `godot/assets/manifest.json`, `docs/assets.md` | Done |
| **Wave 5** | **B2** — Enclosing Terrain Relief (Auto Bend Sidehill + Valley Bowls), Organic Tree-Line Taper & Canopy-Matched Far Shader | `crates/pp-view/src/{relief,scatter}.rs`, `crates/pp-world/src/heightfield.rs`, `crates/pp-godot/src/world/terrain.rs`, `docs/world.md` | Done |
| **Wave 6** | **B3** — Wire Distant Forest Clumps, Layered Hero Massif Amphitheatre, Upgraded Procedural Horizon & Midground Cliff Ribs | `godot/themes/alpine.json`, `crates/pp-godot/src/world/{bake,upload,mod,scenery}.rs` | Done |
| **Wave 6** | **B4** — Release-Ready Built-In Courses (`penguin_pass` zones/landmarks/segments/easements + organic `lonely_road` rebuild) | `crates/pp-course/examples/generate_penguin_pass.rs`, `godot/routes/{penguin_pass,lonely_road}/route.json` | Done |

### Phase B Checklist

#### B1 — Blender Distant Forest Clumps & Hero Alpine Massif Kit
- [x] Author `tools/models/pp_forest_clumps.py`: `pp_forest_clump_pine_a`, `pp_forest_clump_pine_b`, `pp_forest_clump_broadleaf_a` (ultra-light merged stylized canopy clusters with buried skirts, matte `COLOR_0`, preview renders in `tools/models/previews/`).
- [x] Author `tools/models/pp_massifs.py`: `pp_massif_horn`, `pp_massif_ridge`, `pp_massif_wall`, `pp_massif_cirque` (cleaved granite alpine peaks with sharp arêtes, glacial cirques, snow couloirs vs dark vertical faces, buried skirts, preview renders).
- [x] Export glTFs to `godot/assets/penguin-pass/models/`, register in `godot/assets/manifest.json`, and update `SOURCE.md` + `docs/assets.md`.

#### B2 — Enclosing Terrain Relief, Tapered Tree Line & Canopy Far Shader
- [x] Add automatic bend-driven inside-spur / outside-valley sidehill and gentle valley-bowl enclosure in `pp-view/src/relief.rs` & `pp-world/src/heightfield.rs` (killing the causeway effect while strictly obeying `BANK_TAN` and zero-step invariants).
- [x] Add noise-warped organic outer density taper (`0.65 * max_road_m .. max_road_m`) for `tree` layers in `pp-view/src/scatter.rs` to erase straight mowed tree cutoffs.
- [x] Upgrade `TERRAIN_SHADER` in `crates/pp-godot/src/world/terrain.rs` with canopy-matched mottled deep-forest colour on distant wooded hillsides and crisper stepped *Firewatch* atmospheric haze planes (`ridge_haze_start ~240 m`).

#### B3 — Layered Alpine Horizon, Forest Clump & Midground Cliff Wiring
- [x] Wire `pp_forest_clump_*` (rebuilt from composed hero `pp_pine_*` & `pp_broadleaf_*` glTFs) into `godot/themes/alpine.json` (`125..620 m`, `visibility_m: 1200–1400 m`) and `farmland.json` overlapping tapered hero trees (`7.5..175 m`) to completely hide the forest render boundary.
- [x] Add steep-slope midground granite cliff ribs (`pp_cliff_granite_*`) out to `260 m`.
- [x] Upgrade `build_horizon_mesh` (`128 × 24` sharp ridged arêtes + slope-driven snow/granite bands) and place 2 overlapping depth rings (19 peaks) of smooth-sculpted Blender `pp_massif_*` peaks around the amphitheatre framing `pp_mount_penguin`.
- [x] Verify `./x smoke` stays under the `8000 ms` ready budget (`PENGUIN_PASS_READY_MS 6820`) and visually inspect `./x shots`.

#### B4 — Release-Ready Built-In Courses (`penguin_pass` & `lonely_road`)
- [x] Upgrade `penguin_pass` (`generate_penguin_pass.rs` + `route.json`): add 3-arc compound easements to both signature hairpins, break straights under 950 m, author full 6-act `zones` (enclosures + directed `cut_side` + `furniture` + `crowds`), pin 7 iconic `landmarks` (`village`, `hut`, vistas), and author `named_segments` (`Village Creek Sprint`, `Forest Gorge Climb` Cat 2, `Col du Pingouin` Cat 1). Confirmed **0 errors and 0 warnings** on `./x course-check --strict`.
- [x] Rebuild `lonely_road` (`generate_lonely_road.rs` + `godot/routes/lonely_road/route.json`) into an organic 18 km wandering solitary farmland highway with sweeping L/R S-bends (`30.0%` minority turn share), varied straights (`CV 0.53`), solitary farmland `zones` (`crowds: "none"`), 23 pinned rural landmarks, and named segments (`Prairie Flats Sprint`, `Wheatfield Rise`). Confirmed **0 errors and 0 warnings** on `./x course-check --strict`.
- [x] Run `./x course-shots` on both courses and visually inspect all tour frames.

---

## Phase C — Ground Surface & Roadside Verge Overhaul

Eliminates flat single-color green meadows, flat yellow farmland planes, and flat white snowfields using a 5-layer stylized travel-poster ground stack (no photo-scan tiling grids, zero plastic specular glare):

| Wave | Task | Owner Files | Status |
| --- | --- | --- | --- |
| **Wave 7** | **C1** — Stylized Multi-Scale Ground Shader (Cloud Shadows, Perturbed Normals, Ecological Meadow Washes, 6-Crop Furrowed Farmland, Wind-Carved Snow Sastrugi, Organic Roadside Verge) + Closer Ground Cover | `crates/pp-godot/src/world/{terrain,bake}.rs`, `godot/themes/{alpine,farmland}.json`, `docs/world.md` | Done |

### Phase C Checklist
- [x] Encode `[road_dist_m, concavity]` into unused terrain chunk `UV` in `crates/pp-godot/src/world/bake.rs` (zero extra field queries on far chunks).
- [x] Upgrade `TERRAIN_SHADER` in `crates/pp-godot/src/world/terrain.rs` with drifting cloud shadows, distance-faded multi-scale painterly detail & diffuse normal perturbation, 4-tone alpine meadow/wildflower washes, 6-crop furrowed farmland (including rich dark plowed loam & hedgerow ditches), wind-carved snow sastrugi + exposed rock ridges, and organic roadside earth/gravel verge blending.
- [x] Pull farmland wheat & roadside grass/wildflower carpets closer to the shoulder in `godot/themes/{farmland,alpine}.json` while keeping `./x smoke` under `8000 ms` (`PENGUIN_PASS_READY_MS 5403`).
- [x] Verify with `./x build`, `./x smoke`, `./x shots`, and `./x course-shots` on both `penguin_pass` and `lonely_road` and visually inspect all ground surfaces (green, gold, white).

---

## Phase D — Alpine Galleries, Rock Tunnels, Road Banking & Speed-Coupled Lean

Adds iconic alpine pass architecture and visceral cornering feel on fast sweeping curves:

| Wave | Task | Owner Files | Status |
| --- | --- | --- | --- |
| **Wave 8** | **D1** — Blender Modular Alpine Gallery & Rock Tunnel Kit (`pp_gallery.py`: `pp_avalanche_gallery_bay`, `pp_rock_tunnel_bay`, `pp_rock_tunnel_portal`) | `tools/models/pp_gallery.py`, `godot/assets/penguin-pass/`, `godot/assets/manifest.json`, `docs/assets.md` | Done |
| **Wave 8** | **D2** — `route.json` `galleries` Schema & Signed Curvature (`pp-course`) + Road Banking, Speed-Coupled Lean & Chase Camera Roll Math (`pp-view`) | `crates/pp-course/src/{course,lint}.rs`, `crates/pp-view/src/camera.rs`, `docs/{course,game}.md` | Done |
| **Wave 9** | **D3** — Wire Banked Road Ribbon, Tyre Contact, Speed-Coupled Rider/Camera Roll, Modular Galleries/Tunnels (`pp-godot`), Mountain Spur Terrain (`pp-world`) & Penguin Pass Showcase | `crates/pp-godot/src/{game,camera,bots}.rs`, `crates/pp-godot/src/world/{bake,upload,scenery}.rs`, `crates/pp-world/src/heightfield.rs`, `generate_penguin_pass.rs`, `penguin_pass/route.json` | Done |

### Phase D Checklist
- [x] Author & visually verify `pp_avalanche_gallery_bay`, `pp_rock_tunnel_bay`, and `pp_rock_tunnel_portal` in Blender (`tools/models/pp_gallery.py`), matching `pp_bridge` stone/timber textures and chase-camera headroom.
- [x] Add backwards-compatible `galleries` (`avalanche-gallery` / `rock-tunnel`, `open_side`) + `signed_curvature_at` in `pp-course`, and `road_bank_rad` / `road_corner_lean_rad` / `chase_corner_roll_rad` / `AerialFrame.roll_rad` in `pp-view`.
- [x] Bank curved paved road ribbons smoothly in `bake.rs` (flat on straights, bridges, and galleries; buried skirts) with banked tyre contact on rider & bots, speed-coupled rider lean, and subtle chase-camera roll.
- [x] Wire modular gallery & tunnel placement + terrain mountain spurs (`GalleryMound`) + warm shadowless tunnel lantern pools + scatter/guardrail clearance + camera headroom into `pp-godot`, showcase an avalanche gallery (`11,774 m`) and rock tunnel (`22,070 m`) on `penguin_pass`, and verify `--strict` course-check, `./x smoke`, `./x shots`, and visual captures.

---

## Future Follow-Ups (Post-Release Backlog)

- [ ] Optional `clothoid` / cubic spline native segment type in `pp-course` if biarcs + compound easements ever need higher-order continuity.
- [ ] Variable road width (`width_m` per zone).
- [ ] Wire `generate_organic` into the in-game course picker as an opt-in "Organic (v2)" generator mode (keeping v1 seed compatibility intact).

---

## Progress Log

- **Wave 1 completed:** `docs/course-design.md`, `pp_course::lint` (10 rules, 9 unit tests), `pp-course-check`, `./x course-check`, `AGENTS.md`, `.cursor/rules/course-design.mdc`, and `.cursor/rules/blender-models.mdc` all landed cleanly (`pp-course`: 72 unit + 1 doc tests passing, fmt & clippy clean).
  - Baseline `./x course-check --built-in`:
    - `Penguin Pass`: 1 error (`ride-time-pacing` 575 s dead stretch @ 9420 m), 3 warnings (`straight-diversity` 1685 m, `corner-easement` on two hairpins @ 8530 m & 10131 m).
    - `Lonely Road`: 2 errors (`turn-balance` 5.6% minority share, `ride-time-pacing` 1974 s dead stretch), 1 warning (`straight-diversity` 4800 m).
- **Wave 2 completed:**
  - Win #2 (`pp-routegen`): Added `easement.rs`, `blueprint.rs`, and `organic.rs` (`generate_organic`). All 27 unit tests pass, v1 locked FNV-1a fingerprints unchanged, 36/36 organic routes pass `lint_course` with 0 errors, and all four 10 km reference seeds pass with 0 errors and 0 warnings.
  - Win #4 (`pp-course`, `pp-view`, `pp-world`): Added optional `zones`, `landmarks`, `named_segments`, and `horizon_bearing_rad` with `reversed()` mirroring, linter beat/summit integration, and directed `cut_side` relief (`Field::set_course_zones`). All tests/lint clean across `pp-course` (77), `pp-view` (223), `pp-world` (71), and `pp-session`.
- **Wave 3 completed:**
  - Win #3 (`pp-world`, `pp-view`, `pp-godot`): Implemented simulated 200 W ride-time landmark pacing (`MIN_BEAT_GAP_S = 55 s`, `MIN_SPATIAL_GAP_M = 160 m`), deterministic `seed`/`rarity` rolls, `PinnedLandmark` + `horizon_bearing_rad` support, automatic outside-of-bend vista clearing (`VistaWindow` / `keeps_vista_open`), `CourseZone` scatter/enclosure rules, `Field::set_course_zones` wiring, and theme JSON landmark merging.
  - Win #5 (`pp-segments`, `pp-session`, `pp-world`, `pp-godot`): Wired authored `named_segments` with optional climb `category` and reverse handling, built `pp_world::plan_climb_cues` (11 cues on Penguin Pass: 2 numbered hairpins, 5 summit countdowns, 4 kick cheers), rendered roadside `pp_milestone` + `Label3D` signs in `banners.rs`, and wired `CrowdDensity` + climb kick pockets into `crowds.rs`.
  - Verified full workspace `./x typecheck`, `./x lint`, `CRATE=pp-world ./x test` (80 unit + 1 doc), and `CRATE=pp-godot ./x test` — all exit 0.
- **Wave 4 completed:**
  - Win #6 (`pp-course`, `godot/tests/shot.gd`, `x`, `Makefile`): Implemented `pp_course::report` (`plan_tour_stops`, grade-coloured `render_map_svg`, 200 W ride-time `render_profile_svg`, `write_review_sheet`), `--report-dir` in `pp-course-check`, and multi-act rider's-eye + aerial tour captures via `./x course-shots <course> [dir]`.
  - Caught & fixed a `./x smoke` build-time regression from Win #3 (52 uncapped auto-landmarks pushed `world` build to 16.8 s); capped auto-placed landmarks to `MAX_AUTO_LANDMARKS = 14` with per-footprint repeat limits and fast-pathed empty zone/vista scatter chunks, bringing `world` back down to `6806 ms` (`PENGUIN_PASS_SMOKE_OK`).
  - **All 6 wins complete!**
- **Wave 5 & Wave 6 (Phase B — World Immersion & Release-Ready Courses) completed:**
  - **B1 (Blender Asset Kits, upgraded after visual review):** Rebuilt `tools/models/pp_forest_clumps.py` by directly composing our real hero `pp_pine_*.gltf` and `pp_broadleaf_*.gltf` models (`3,464–7,364` tris, shared textures, `-5.0 m` buried hillside roots), and upgraded `tools/models/pp_massifs.py` (`pp_massif_{horn,ridge,wall,cirque}`) to smooth-sculpted `4,836`-tri alpine granite & snow couloirs with selective `48°` ridge creases. Registered in `godot/assets/manifest.json` + `docs/assets.md`.
  - **B2 (Terrain Relief, Tapered Tree Line & Far Canopy Shader):** Added automatic bend-driven inside-spur / outside-valley sidehill and valley-bowl framing in `pp-view/src/relief.rs` & `pp-world/src/heightfield.rs`, noise-warped organic outer density taper for `tree` layers in `pp-view/src/scatter.rs`, and canopy-matched distant hillside tint + stepped *Firewatch* haze in `pp-godot/src/world/terrain.rs`.
  - **B3 (World Wiring):** Wired `pp_forest_clump_*` into `alpine.json` (`125–620 m`) & `farmland.json`, widened midground granite cliff ribs (`260 m`), added 19 sculpted `pp_massif_*` peaks in two staggered amphitheatre rings framing Mount Penguin, upgraded `build_horizon_mesh` to `128 × 24` ridged arêtes, and added a scatter early-out keeping `./x smoke` under budget (`PENGUIN_PASS_READY_MS 6820`).
  - **B4 (Release-Ready Built-In Courses):** Upgraded `penguin_pass` (`generate_penguin_pass.rs`) and rebuilt `lonely_road` (`generate_lonely_road.rs`) with organic S-bends, compound easements, `zones`, pinned `landmarks`, and `named_segments`. Both pass `./x course-check --strict --built-in` with **0 errors and 0 warnings** and were visually verified via `./x shots` and `./x course-shots`.
- **Wave 7 (Phase C — Stylized Ground Surface & Roadside Verge Overhaul) completed:**
  - Encoded `[road_dist_m, concavity]` into terrain chunk `UV`s in `crates/pp-godot/src/world/bake.rs`, upgraded `TERRAIN_SHADER` in `crates/pp-godot/src/world/terrain.rs` (drifting cloud shadows, distance-faded painterly detail & matte diffuse normal perturbation, 4-tone alpine meadow/wildflower washes, 6-crop furrowed farmland with plowed loam & hedgerow ditches, wind-carved snow sastrugi + exposed granite ridges, organic roadside earth/gravel/slush verge), pulled roadside wheat/grass/wildflower carpets closer in `godot/themes/{farmland,alpine}.json`, and verified across `./x build`, `./x smoke` (`PENGUIN_PASS_READY_MS 5403`), `./x shots`, and `./x course-shots`.
- **Wave 8 & Wave 9 (Phase D — Alpine Galleries, Rock Tunnels, Road Banking & Speed-Coupled Lean) completed:**
  - **D1 (`tools/models/pp_gallery.py`):** Authored 3 CC0 modular alpine glTF assets (`pp_avalanche_gallery_bay` 764 tris, `pp_rock_tunnel_bay` 1,236 tris, `pp_rock_tunnel_portal` 1,424 tris) reusing existing stone/timber/granite textures with `-3.0 m` buried skirts, `±4.25 m` clearance, `>= 5.65 m` chase headroom, and glowing amber wall sconces. Registered in `godot/assets/manifest.json`, `SOURCE.md`, and `docs/assets.md`.
  - **D2 (`pp-course`, `pp-view`):** Added `GalleryKind::{AvalancheGallery, RockTunnel}`, `CourseGallery`, `Course::signed_curvature_at`, gallery pacing beats in `lint.rs`, and `road_bank_rad` / `road_corner_lean_rad` / `chase_corner_roll_rad` / `AerialFrame.roll_rad` in `pp-view/src/camera.rs`.
  - **D3 (`pp-world`, `pp-godot`, `penguin_pass`):** Wired smoothed road banking (`smoothed_road_bank_rad`), tilted 6-vertex paved road ribbons, banked tyre contact + speed-coupled rider/bot lean + chase camera roll & gallery headroom clamp, modular gallery/tunnel placement with scatter/guardrail exclusions, mountain-spur terrain anchoring (`GalleryMound`), warm shadowless tunnel lantern pools, and showcased an alpine avalanche gallery (`11,774 m`, 72 m, right-open valley colonnade) and rock tunnel (`22,070 m`, 64 m) on `penguin_pass`. Verified clean across `./x lint`, `./x typecheck`, `./x test-unit`, `./x course-check --strict --built-in`, `./x build`, `./x smoke`, and visual tour captures.
