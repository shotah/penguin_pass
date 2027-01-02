# Course-Building Lessons Learned

Hard-won lessons from authoring and shipping Penguin Pass, Lonely Road,
**Millbrook Crossing**, and **Redrock Caldera**. Read this alongside
[course-design.md](course-design.md) and [blender-assets.md](blender-assets.md)
**before** designing a new course, editing terrain/water/tunnel meshing, or
authoring course-specific landmarks. Treat this file as a living retrospective:
add new findings at the end of every course build.

---

## 1. Water Tables vs. Rivers (No Floating Levees, No Underwater Trees)

- **Never run a long narrow `river` channel parallel to a road inside a
  `water_table_y` basin.** Raising river bank lips inside a flat valley lake
  creates floating green aqueduct levees in the middle of the water.
- **No viaduct / hillside-slot rivers — pair water with the valley bottom:**
  Running a narrow `river` parallel to a hillside road without `water_table_y`
  carves a perched canal or slot halfway up the slope instead of a real valley
  river. Use one of the two clean engine patterns:
  1. **Flat valley basin / lake (`water_table_y`):** Set a single flat
     `water_table_y` so naturally low terrain fills at the valley floor and
     inlet rivers drop into the table cleanly.
  2. **Sloped mountain-valley river (`valley_width_m`):** When the valley floor
     slopes and `water_table_y` cannot be flat, set `valley_width_m` (for
     example `40–80 m`) on the `rivers` entry so `Field::with_rivers`
     strictly down-carves a broad V/U valley envelope sloping from both
     hillsides into the riverbed while keeping nearby roadbeds and shoulders
     protected.
- **Do instead for a valley lake:** Use a single flat `water_table_y` for the
  basin. Inlet and outlet rivers still belong to the world: they enter the
  lake, pass the bridge, and continue until they leave sight or meet the
  water table. Do **not** author them as short stubs that start and end beside
  the deck. Joining that flat basin counts as a valid river end—the far end
  does not have to run past the road if it opens into the lake. Millbrook
  Crossing and Redrock Caldera keep a flat `water_table_y` with world-length
  inlet/outlet rivers that meet the table. Penguin Pass omits `water_table_y`
  so `village_creek` is a sloped dry-bank ribbon through the resort, not a
  flooded valley lake.
- **Rivers and crevasses are course/world owned.** A watercourse or crevasse
  runs its natural length through the landscape. The road may cross it. The
  feature must still read upstream and downstream after the rider leaves the
  bridge. If the channel or gorge ends while still in view of the road, the
  land looks chopped for the crossing.
- **Down-carve only, and keep water under the earth:**
  When `water_table_y` is `Some(wy)`, `Field::with_rivers` must strictly
  down-carve (`height.min(target)`) and smoothly submerge low valley levee
  strips (`height < wy + 3 m`, away from dry road shoulders) into the water
  table so no dry ribbon floats between the road and the lake. Even when
  `water_table_y` is `None`, never raise artificial floating levee berms above
  natural ground, clamp resolved `water_y` under the adjacent bank, and
  smoothly taper river ends (`river_end_taper`) so creek cuts blend cleanly
  into hillsides. The visible water ribbon is built in Godot from the
  resolved centreline; it carries no land.
- **Water flows downhill only:** Pick a top (source or high lake inlet) for
  each river and author downstream. Along the centreline, `water_y` must never
  increase. A `water_table_y` basin is one flat lake: inlets arrive at or
  above it, outlets leave at or below it and continue down—the lake itself
  does not climb. If the channel must cross a hill, cut the hill so the water
  stays at or below the upstream surface; do not let the ribbon climb the
  slope. A water tunnel or culvert through the hill is fine only when exit
  height is at or below entry height. Per-point bank clamping is not enough:
  after clamp, the resolved ribbon must still be monotonically
  non-increasing downstream.
- **Keep elevated viaduct streams on valley water-table courses:**
  `plan_bridges` omits legacy cul-de-sac creek props only when the bridge's
  gorge floor sits near or below `water_table_y + 2.0 m` (valley lake bridges).
  High mountain viaducts perched hundreds of metres above a valley
  `water_table_y` still keep rushing gorge streams beneath their arches.
- **Keep everything terrestrial out of the water:**
  - `scenery.rs` (`plan_chunk` and `keep_out_of_river`) must reject trees,
    bushes, grass, flowers, rocks, crops, posts, and clutter at or below
    `water_table_y + 0.45 m`.
  - `landmarks.rs` must reject non-aquatic landmark props at or below
    `water_table_y + 0.45 m`, nudge `willow_grove` trunks onto dry shore, and
    keep auto-placed countryside landmarks (`herd`, `animals`, `meadow`, etc.)
    above `water_table_y + 0.60 m`. Only aquatic props (`pp_reeds`,
    `pp_dock_boat`, `pp_watermill`, `pp_quay_wall`) belong at the waterline.
- **Shoreline & waterfront side selection:**
  - `QuayWall` (`bake.rs::river_favors_right`) must only trust `river_edge_distance_m`
    when a river polyline is within `30 m`; otherwise on a `water_table_y`
    course it compares terrain elevation on both sides so the stone quay wall
    always lines the **lake-facing** shore.
  - `river_dock` (`landmarks.rs::build_river_dock`) snaps to an authored river
    within `40 m`, and otherwise marches outward along the lake-side vector to
    the exact `water_table_y` shoreline crossing so `pp_dock_boat`, flanking
    `pp_reeds`, and the dry gravel landing spur sit cleanly on the open lake edge.

---

## 2. Grade-Separated Figure-8 Crossings & Rock Tunnels

- **Give grade-separated crossings real vertical clearance:** Target
  `|Δy| >= 10 m` (ideally `~14–15 m`, e.g., lower `RockTunnel` at `y = +1.5 m`,
  upper ridge road crossing near `80–90°` at `y = +16.0 m`). `lint.rs`
  (`check_visual_stacking`) exempts crossings with `|Δy| >= 10 m` where the
  lower leg is inside a `RockTunnel` or the upper leg is on a `Crossing`, while
  continuing to flag flat self-crossings.
- **Exclude interior rock-tunnel samples from the terrain roadbed:**
  `terrain.rs::closed_course_field` must filter out centerline samples strictly
  inside `(start_m + 3.0)..(start_m + length_m - 3.0)` of any
  `GalleryKind::RockTunnel` (and apply the exact same mask to
  `road_bank_rad_per_centerline_sample`). If you leave the lower tunnel samples
  in `RoadBed`, the lower road pulls the terrain heightfield down right through
  the upper Figure-8 road!
- **A tunnel is a continuous tube:** Roof, walls, and
  floor. The tube interior is the authored `pp_rock_tunnel_*` mesh.
  `Field::height` is a heightfield, one Y per XZ, so it cannot hold a roof
  and a floor at the same XZ. Fill raises the mountain over the road.
  Terrain stays continuous around the portal masonry and meets the
  wing-walls. See [earth-shaping.md](earth-shaping.md) and
  [world.md](world.md).
- **Never bake fake turf domes onto tunnel portal meshes:** Keep
  `pp_rock_tunnel_portal` pure cut-stone masonry (`±8.2 m` stepped wing-walls,
  `+8.80 m` headwall parapet, `-3.0 m` foundation skirt) and let **real
  heightfield terrain** rise cleanly around the wing-walls and right behind the
  headwall cornice (`road_y + 8.15 m` in `Field::with_gallery_mounds`).
- **Solid tunnel floor deck & per-portal collar clamping:** The road ribbon
  fades `ALPHA` to `0.0` across `±2.97..3.41 m` while tunnel curbs begin at
  `±3.95 m`. `pp_rock_tunnel_bay` and `pp_rock_tunnel_portal` therefore carry a
  closed stone floor deck (`Z = -0.27 m` under the road, rising to `-0.10 m`
  into the curbs) plus a buried front threshold apron (`+1.10 m`) so the
  deleted portal terrain hole never opens to the skybox beside the road.
  `GalleryMound` stores exact entrance/exit `TunnelPortal` facade frames so
  curved and sloped bores stay registered, and `Field::with_portal_collar_cap`
  runs after `with_cliffs` / `with_slopes` to hold overhanging hills cleanly
  under the `+8.66 m` headwall parapet and `+4.10..6.10 m` wing-walls.
- **Subdivide avalanche galleries & apply `theme.relief.snow_line_m` on closed
  courses:** `build_chunk_mesh` includes `in_avalanche_gallery_subdivide_zone`
  so the `+9.2 m / 1.85 m` snowshed retaining-wall step meshes at `1 m`
  instead of bridging coarse `4 m` quads, and `closed_course_field` calls
  `field.set_snow_line(theme.relief.snow_line_m)` so alpine snow cover starts
  at the theme snow line (`580 m` / full at `589 m`) instead of the coarse
  bake's `0.78 * span` fallback.

---

## 3. 3D Asset & Town-Building Pitfalls

- **Never rely on global `bmesh.ops.recalc_face_normals` on multi-shell props:**
  Godot renders glTF meshes with `doubleSided: false` (backface culling ON).
  Global normal recalculation can invert closed shells on buildings, roofs,
  plinths, or bridges, making them look see-through in Godot even when they look
  fine in Cycles. Always verify signed volume per connected closed shell (`0`
  inverted shells) before exporting — see [blender-assets.md](blender-assets.md).
- **Use 3D glTF urban slabs for towns, not grassy gaps:** Pair bilateral
  `VillageLane` storefronts with modular `pp_sidewalk_slab` (overlapped flush
  against the road shoulder) and `pp_plaza_slab` tiles under squares and
  churches.
- **Guard vertical clearance and chase camera headroom:** Covered bridges
  (`pp_bridge_covered`), iron truss bridges (`pp_bridge_truss`), rock tunnels,
  and overhead `pp_bunting_span` must leave `>= 5.8 m` vertical clearance and
  engage chase-camera headroom clamping inside covered spans.
- **Sub-stairs on exterior doorways of future buildings:** Any future building
  with an exterior doorway must extend descending sub-stairs below `Z = 0.0`
  down to the buried foundation depth so doors never float above steep slopes
  (see [blender-assets.md](blender-assets.md) *Sub-stairs for exterior doors on
  slopes*, demonstrated on `pp_gondola_station`).
- **Close every pasture pen opening with a real farm gate:** Pair modular
  `4.000 m` `pp_fence` runs with the matching `4.000 m` `pp_fence_gate`
  (`landmarks.rs::build_fence_pen`) so pastures never leave awkward open gaps.

---

## 4. Course-Generator Architecture

- **Split handcrafted course generators into modular per-zone files:** Avoid
  monolithic 1,500-line `courses/<id>/generate.rs` scripts. Keep a thin geometry
  and analytical-closure driver (`courses/<id>/generate.rs`) calling focused
  per-biome or per-act modules (e.g. Millbrook `lake.rs` / `mountain.rs` /
  `countryside.rs` / `cityscape.rs`; Penguin Pass
  `{elevation,zones,features,landmarks,branches}.rs`).
- **Solve closure analytically before populating landmarks:** Lock closed-loop
  or 2-lobe Figure-8 closure (`0.00 m` gap, exact crossing offset `< 0.1 m`,
  `>= 25%` minority turn share, grade/corner rules) and pass
  `./x course-check --strict --built-in` with **0 errors and 0 warnings**
  before tuning scenery.

---

## 4b. Road occupancy in `./x course-check`

- **Earth or a model on the asphalt fails the world lint:** `./x course-check`
  runs geometry lint first, then a Godot-free world bake (`pp-world-check`)
  that samples `Field::height` on the carriageway and checks scatter instances,
  landmark kit model positions, and horizon hero cores against the paved
  strip—not landmark keep-out disks.
- **Read the metre on every finding:** `road-earth` and `road-model` are
  **Errors** with `distance_m` set to the nearest centreline metre (plus
  world `x`/`z` and prop id in the message). Fix the course at that distance;
  do not silence the check.

---

## 5. Startup & Heightfield Performance Budget (`./x smoke`)

[performance-decisions.md](performance-decisions.md) holds the full set of
loading, streaming, and per-frame rules.

- **`Field::height` is the hottest loop at startup:** On the shipped
  16.5 km Penguin Pass flagship (`16 501.2 m`; `1,099` chunks, `837k` terrain
  tris, `36k` scatter instances), `Field::height` runs millions of times
  during `prepare_closed_world`.
- **Keep `Field::height` O(1) for zone effects:** Never linearly scan course
  zones or polygons per vertex inside `Field::height`. Pre-bake continuous zone
  weights (such as `cut_bias` and `village_terrace`) onto the `BIAS_CELL_M`
  grid once during field construction.
- **Cull per-chunk before fine meshing:** Gate portal subdivision or notch work
  with a fast chunk AABB check (`chunk_overlaps_tunnel_portal`) so 99.8% of
  chunks pay zero overhead.
- **Keep `pp-view` and `pp-world` optimized in dev builds:** Both crates are
  pure terrain/view math and stay at `opt-level = 3` in `[profile.dev.package.*]`
  in `Cargo.toml`; `godot/tests/smoke.gd` still allows `20000 ms` for
  `Game::_ready` while debug world build times vary.
- **Cap auto-placed landmarks:** Uncapped ride-time pacing once spawned `52`
  auto landmarks and pushed the world build to `16.8 s`. `place_landmarks`
  now stops at `MAX_AUTO_LANDMARKS = 14` with per-footprint repeat caps, and
  empty zone/vista scatter chunks take a fast path.

---

## 6. Visual Verification & Subagent Discipline

- **Linter + Blender turntables are not enough — always inspect Godot frames:**
  After building a course or editing terrain/water/tunnels/landmarks, capture
  and visually inspect BOTH:
  1. `./x course-shots <course_id>` (map SVG, profile SVG, and 6 tour PNGs), and
  2. Targeted chase + helicopter shots at every hero set-piece: town street,
     every bridge, lake shoreline, tunnel portal **from outside AND inside**,
     and any Figure-8 overpass from chase and helicopter views.
- **Pass an absolute `--dir` path to `res://tests/shot.gd`:** Godot resolves
  relative `--dir` paths against `--path godot` (which otherwise writes into
  `godot/target/...`). On Flatpak Godot, `/tmp` is not writable—always write
  review PNGs under the repo `target/` tree (for example `target/shots/`) so
  captures stay in the workspace and can be un-ignored.
- **A chase frame cannot prove a world-length river.** River and bridge
  review needs helicopter shots looking **left and right** of every crossing,
  plus a village/bridge aerial where the creek meets the resort. The default
  `./x course-shots` six-stop tour often misses bridges; capture dedicated
  bridge aerials. Recapture after any hydrology rewrite—old
  `target/shots/water-verify/` frames go stale. Rebuild the GDExtension after
  regenerating `godot/routes/<id>/route.json` because built-in routes are
  `include_str!` into the library.
- **Short passes, then discuss:** Show the user a rough map, profile, or a
  few shots early, before dressing and polishing ([`.cursor/rules/do-the-work.mdc`](../.cursor/rules/do-the-work.mdc)).
- **One focused slice per subagent:** Never bundle multiple unrelated fixes
  (e.g., water-table carving + tunnel portals + sidewalk placement) into one
  worker prompt. A family of related 3D models may share one pass. `grok-5-beta-high` takes all visual work,
  including UI look, images, 3D modeling, terrain, shaders, landmarks,
  course-layout, riders, humans, and crowds. Composer and every other model
  that is not the assigned one stay off those slices. Keep
  `composer-2.5-fast` strictly for small, mechanical non-visual Rust/test slices.

---

## 7. Shared `mat_*.png` Textures (No Per-Model Duplicates)

Always reuse canonical shared `mat_*.png` textures in
`godot/assets/penguin-pass/textures/` for common materials (stone, timber,
plaster, roof, iron, desert adobe/sandstone, palm/willow); create per-model
textures ONLY for unique artwork (striped awnings, signage, road surfaces,
stained glass). Before adding a new PNG, list the texture directory and point
existing glTFs at an existing `mat_*.png` plus `COLOR_0` variation when
warmth or weathering differs.

---

## 8. Course Silhouette & Structural Distinctness (No Reskinned Templates)

- **Do not repeat the same layout skeleton across biomes:** Millbrook Crossing
  and Redrock Caldera ended up sharing a very similar grade-separated Figure-8
  rock-tunnel layout and `town → water → climb → return` act flow. Leave
  shipped routes stable, **but never clone an earlier course's template for the
  next build** — riders should feel a genuinely different road, not a reskinned
  level.
- **Vary at least two structural axes on every new built-in course:**
  1. **Planform topology:** e.g., coastal headland loop, terraced canyon
     out-and-back / lollipop, multi-lobed valley circuit, fast urban/harbour
     criterium, or asymmetric mountain-ring rather than another symmetric
     Figure-8.
  2. **Elevation & effort signature:** e.g., punchy sawtooth rollers, a fast
     flat/false-flat sprint circuit, a dual-peak double-col stage, or a long
     progressive plateau climb instead of repeating the same single-hump
     profile.
  3. **Act order & arrival beats:** vary where the signature landmark, biggest
     effort, and village/crowd climax land (early punchy climb vs. late summit
     finish vs. mid-lap coastal viaduct).
- **Check the roster side by side before coding geometry:** Compare the new
  course's sketched plan view and 200 W elevation profile against every existing
  built-in course's `-map.svg` and `-profile.svg` before writing the generator.

---

## 9. Biome Coherence, Over-Road Set-Pieces & Retrospectives

- **Audit crowds, props, and audio for climate fit:** Every new biome must
  verify that spectators (`CrowdClimate::Cold / Temperate / Hot`), road
  furniture, vegetation, and ambient audio belong in that climate. Redrock
  Caldera exposed winter parkas and pom-pom beanies standing in the desert
  until `CrowdClimate` separated cold, temperate, and hot wardrobes by theme
  and elevation.
- **Give natural over-road arches generous camera clearance:** Spanning hero
  props (such as `pp_sandstone_arch`) need wide abutment piers (`>= 12 m`
  inner span outside the road corridor) and `>= 6.5 m` vertical headroom so the
  chase camera passes smoothly without dipping or clipping terrain.
- **Keep iterating this doc after every course:** Before closing a course
  build, append what worked, what broke in Godot, and any new engine or design
  rules to this file (and promote binding rules into
  [course-design.md](course-design.md)).
- **On desert docks, swap the alpine willow for a palm:** `river_dock` on a
  `desert` theme seats `pp_palm_oasis_2` as the shade tree. An alpine
  `pp_willow_2` standing on a turquoise oasis shore reads as the wrong climate
  even when the dock mesh itself is fine.

---

## 10. Avalanche Galleries Belong on Real Cliffs, Not Isolated Dirt Mounds

- **Never sculpt an avalanche gallery mound as a small isolated loaf:**
  Peaking at `+16 m` and dropping back down at `d = 60 m` (with an `18 m`
  along-road cutoff) creates an artificial round green turf bubble stuck to the
  roadside.
- **Place avalanche galleries high in real snow on continuous cliff zones:**
  Anchor `AvalancheGallery` spans above `snow_full_m` (`589 m` on `alpine`,
  e.g. `7,930..8,002 m` at `599–607 m` on Penguin Pass) framed by `>300 m` of
  continuous `cut_side` + `open-*` cliff zones before and after so the mountain
  flank never drops away next to the snowshed.
- **Extend the cliff shoulder continuously uphill (`avalanche_gallery_cliff_height`):**
  Lock the terrain flush behind the retaining wall (`d = 4.55..9.5 m`) into the
  widened uphill snow-talus roof apron (`X = -9.20 m` on
  `pp_avalanche_gallery_bay`), then climb continuously uphill across
  `d = 9.5..185 m` with cragged alpine ridge relief and `105 m` along-road
  feathering (pulling the open toe back to `6.8 m` outside the gallery ends).
  Always guard the wide flank with `road_segment_distance` so it never buries
  a nearby switchback leg, and keep the clear roadway (`|d| <= 4.35 m`) and
  open valley side (`d < 0`) strictly untouched (`0.0` lift).
- **A course cliff is a named `pp-ground` operator (`cliff.rs`):** slope limit, toe, and crest.
  A heightfield cliff is a steep slope. Sharp `pp_cliff_*` meshes stay the
  authored crease. Optional `cliffs` on course JSON reach `set_cliffs` on
  closed-course load after gallery mound fill. `slope.rs` owns the S-curve
  toe-to-crest rise; cliffs call that math. **`Field::slope`** is the separate
  designed-slope operator (no shipped `slopes` array). The face follows the local
  road. Fill stays outside the toe, and the toe band splits to 1 m so a
  coarse triangle cannot climb onto the carriageway. The toe-to-crest
  run is short and the face follows an S-curve: low at the road, steep
  through the cut, then rounded down onto the granite tops. Crest
  height stays above most packed tops, and the fill holds a back bench
  into the hill instead of dropping off the crest. Authored faces pack
  `pp_cliff_granite_a`, `pp_cliff_granite_b`, and `pp_cliff_granite_c`
  crease meshes outside the toe, with independent spacing, yaw, depth,
  and height so a helicopter view does not read as a stamped row. The
  same random pack runs through the along-road taper at both ends.
  Pieces stay at road height, sit back into the cut, and are scaled a
  touch taller so the rounded mesh meets most tops, with only a few
  poking through.
  Alpine faces stay granite. The look is a blasted cut:
  the road went through the buttress, and the remaining rock is the cliff.
  Avalanche gallery
  fill through `Field::fill` still raises the uphill cliff beside the
  snowshed.

---

## 11. Viaduct Gorges & Steep-Cliff Terrain Shading (No Square Cuts or Zebra Stripes)

- **Never cut a viaduct notch with a 90° vertical `along` cutoff:**
  `if along.abs() > half_length_m { continue; }` punches a rectangular
  flat-bottomed quarry pit straight into flat snow or meadow.
- **Sculpt deep viaducts (`drop_m >= 8 m`) as sweeping V/U-shaped ravines:**
  Slope smoothly down from the stone abutments (`~10–14 m` under-deck slope so
  piers bury solidly), widen organically outside the deck into `35°–45°` canyon
  walls with S-curve centerline meander and asymmetric rim wobble, stretch the
  ravine `~220 m` perpendicular across the valley (fading gently into natural
  terrain with zero abrupt bathtub walls), down-carve only (`height.min`), and
  apply a `road_segment_distance` guard so long ravines never drop another leg
  of the course. Keep short creek bridges (`drop_m < 8 m`) narrow with gentle
  off-road bank tapers (`~3 m`).
- **Expose slate granite on steep snow cliffs without periodic striping:**
  In `TERRAIN_SHADER`, transition true steep cliffs (`~37°–52°+`,
  `smoothstep(0.20, 0.38, cliff_slope)`) from snow into triplanar-textured
  blue-slate granite so vertical gorge walls never look like stretched white
  frosting. **Never** use periodic vertical `sin` / triangle-wave strata bands
  (`strata_phase` / `ledge_phase`) — at mountain distance they read as harsh
  horizontal barcode/zebra stripes. Use non-periodic multi-scale triplanar FBM
  and softly tilted cleaved granite facets instead.

---

## 12. Branch Roads, Connecting Driveways & Transparent Pass Overdraw

- **Never emit branch-road ribbon triangles inside the paved main carriageway
  (`main_dist < 2.25 m`):**
  Both `ROAD_SHADER` (main asphalt) and `STYLIZED_ROAD_SHADER` (gravel/dirt
  spurs) use `depth_prepass_alpha` (Godot's transparent render pass) on nodes
  at world origin `(0, 0, 0)`. At equal `render_priority`, a branch ribbon
  added after the main road depth-tests only against opaque `Terrain` — so
  even when a branch vertex sits `16 cm` *below* the main asphalt, anywhere it
  sits *above* opaque `Terrain` it still overdraws right on top of the black
  asphalt lane!
- **Start branch spurs cleanly along the outer edge of the white line:**
  Solve every cross-section column's exact start along `main_dist = 2.32 m`
  (hard floor `>= 2.25 m`, zero geometry inside the black asphalt), set
  `material.set_render_priority(2)` on main road runs vs `0` on branch spurs
  (`upload.rs::upload_road_run`), match exact banked main-road elevations via
  `RoadIndex::nearest_segment_deck`, and keep shoulder vertices above the exact
  interpolated `4 m / 8 m` chunk triangulation (`chunk_grid_y`) so no ugly
  green-grass strip separates the spur from the white edge stripe.
- **Hug terrain across cross-slopes & protect banked curves from chunk bridging:**
  Sample `field.height(x, z)` at every spur/driveway cross-section vertex so
  downhill edges never hover and far tips bury cleanly below ground. Keep
  `with_branch_roads` upward terrain protection wide (`6.0..9.5 m` from the
  main centerline) so `4 m` terrain chunk triangles never bridge upward through
  the lowered inside edge of a banked curve.
- **Always regression-test all three meshes together:**
  Verify `build_road_ribbon_data`, `build_branch_road_ribbon_data`, and
  `build_chunk_mesh` together at every junction — testing ribbon height alone
  misses both Godot transparent-pass overdraw and coarse terrain-chunk bridging.

---

## 13. Roadside Furniture Restraint, Snow Stakes & Hero Horizon Framing

- **Default zones to `"furniture": "none"` (let the landscape breathe):**
  Kilometres of continuous stone walls, fences, or stakes turn alpine views
  into claustrophobic corridors. Target `>= 60%` open `"none"` zones (see
  [course-design.md](course-design.md) *Roadside furniture restraint*), reserve
  walls/fences/parapets for brief single-sided accents, skip guardrails on any
  side that already carries zone furniture (`zone_has_barrier_on_side`), and
  shift roadside cheer pockets to the open side so spectators never spawn
  inside walls or fences.
- **Keep snow poles delicate, sparse, single-sided, and strictly in white snow:**
  Never place `"snow-poles"` or `"snow-fence"` below `snow_full_m` (`589 m` on
  `alpine`, never in green grass!). Keep `pp_snow_pole_marker` slender
  (`scale = 0.65`), airy (`step_m = 42.0 m`), and **single-sided** on the outer
  verge so they accent the snowpack rather than cluttering the skyline. Pull
  `pp_snow_fence` back up onto the snowy uphill bank (`lateral_m = 7.8 m`,
  strictly single-sided on `cut_side`).
- **Cradle hero horizon peaks on the Km 0 sightline:**
  Intersect the Km 0 forward sightline ray directly with the hero peak's ring
  radius (`alpine_mount_penguin_angle`) and dip the procedural horizon ridge
  into a `165..235 m` saddle cradle within `±0.22 rad` (`alpine_peak_envelope`)
  so procedural horizon pyramids never block a hero mountain's silhouette or face
  from the start straight.

---

## 14. Anti-Robot Track Shapes (Pointer + the Baseline That Taught Them)

Binding geometry, grade, pacing, and roster rules live in
[course-design.md](course-design.md). This section records the failure modes
that made those rules necessary.

- **v1 generated roads felt like compass-and-ruler loops:** Flat/rolling
  `pp-routegen` `winding` produced single-sign convex polygons. Mountain
  `plan.rs` stacked rigid parallel `±180°` East-West hairpin combs. `line →
  constant arc` curvature steps snapped the chase camera. Grade in `grade.rs`
  ignored hairpins and vistas and reused one 4-step template.
- **The first built-in linter run made the cost concrete:** Penguin Pass
  failed `ride-time-pacing` with a `575 s` dead stretch and warned on a
  `1,685 m` straight plus two hairpins with no easements. Lonely Road failed
  `turn-balance` at `5.6%` minority share and a `1,974 s` dead stretch, and
  warned on a `4,800 m` straight.
- **Do instead:** Author mixed L/R meanders, compound easements on tight
  bends, grade–curvature coupling, and 200 W ride-time beats as specified in
  [course-design.md](course-design.md). Handcrafted generators and
  `generate_organic` must pass `./x course-check --strict` with **0 errors
  and 0 warnings** before scenery work. Keep v1 `pp_routegen::generate()`
  byte-for-byte locked so shared seeds keep their JSON
  ([route-generator.md](route-generator.md)).

---

## 15. Put Course Logic in `route.json`, Not Rust Hardcoding

- **Never hardcode village, hut, or landmark sites in world Rust:** Early
  Penguin Pass baked village/hut placement into
  `crates/pp-godot/src/world/terrain.rs`. `pp-world::place_landmarks` ignored
  `seed` and `rarity`, and `landmarks.rs` ignored `godot/themes/*.json`
  landmark definitions, so every new course needed a Rust edit.
- **Do instead:** Author optional `zones` (`enclosure`, `cut_side`,
  `scatter_density`, `crowds`, `furniture`), pinned `landmarks`,
  `named_segments`, `horizon_bearing_rad`, `rivers`, `water_table_y`,
  `galleries`, and `branch_roads` on the course. `Field::set_course_zones`
  honours directed `cut_side`. Terrain has no name-based fallback sites.
- **Pace auto landmarks by 200 W ride-time, not a flat `400 m` grid:** A
  uniform metre spacing felt sparse on a `12 km/h` climb and cramped on a
  `70 km/h` descent. `place_landmarks` uses `MIN_BEAT_GAP_S = 55 s` and
  `MIN_SPATIAL_GAP_M = 160 m` (see [world.md](world.md) and
  [course-design.md](course-design.md) *Ride-time beat cadence*).
- **Registration lives in `route.json`:** `catalog`, `records_key`,
  `badge_id`, and `layout_seed` on the pack drive the picker, records, and
  arcade layout. See [course-isolation.md](course-isolation.md).

---

## 16. World Immersion: Causeway Roads, Tree Cutoffs & Cone Horizons

These mechanisms are specified in [world.md](world.md). The rides that
exposed them:

- **Kill the causeway effect:** Random sidehill noise in `relief.rs` left
  the road sitting on a raised ribbon with ground dropping away on both
  shoulders and empty far terrain showing through. `compose_directed` now
  wraps inside spurs, opens outside valley views, and frames gentle
  valley bowls (`45–260 m`) while still obeying `BANK_TAN`.
- **Erase the hard `120 m` tree cutoff:** A straight mowed forest edge read
  as a game boundary. Hero trees taper organically; distant
  `pp_forest_clump_*` layers overlap from `125 m` out to `560–620 m`.
  Rebuild those clumps from the real hero `pp_pine_*` / `pp_broadleaf_*`
  glTFs. Early ultra-light blob canopies did not match the near-road trees.
- **Keep outsides of elevated bends open:** Trees crowded the downhill
  side of mountain corners and blocked the panorama
  ([course-design.md](course-design.md) *Open outsides, anchored insides*).
  `VistaWindow` / `keeps_vista_open` clears ~85% of outside-hemisphere
  trees on elevated bends (`elev >= 140 m`, heading change `>= 32°` over
  `100 m`) and leaves grass, rocks, and inside forest in place.
- **Replace smooth cone horizons with faceted massifs:** A single snow
  horn plus cone-like procedural peaks lacked alpine facets and layered
  depth. `build_horizon_mesh` uses `128 × 24` ridged arêtes, and two
  overlapping rings of `pp_massif_*` (19 peaks) step back into haze.
  Keep `HorizonPeak` / massif rings strictly outside the course bounding
  radius, and keep surrounding summits higher than the rider on a pass
  saddle.

---

## 17. Hero Peak Readability Through Fog

- **A horizon hero must read at several kilometres through alpine fog:**
  The first `pp_mount_penguin` eye was an occluded grey dimple on a smooth
  vertical-taffy silhouette, washed out by `~3.5 km` distance fog. Rebuild
  it as a cleaved granite massif matching `pp_massif_*`, with a
  valley-readable eye and brow, a proud skyline beak, and a wide snow
  shoulder. Seat it with the Km 0 saddle cradle in section 13
  (`plan_mount_penguin`, `scale = 4.2..4.6`, buried `-100 m` concave apron).
- **Give the valley a vertical beacon:** `pp_church` (or the biome
  equivalent, such as `pp_mission_belltower`) should stand tall enough
  that its spire stays a spatial reference from the upper switchbacks.

---

## 18. Two-Pass Models, Family Manifests, Opaque Foliage

Binding mesh, texture, winding, and sub-stair rules live in
[blender-assets.md](blender-assets.md) and [art-direction.md](art-direction.md).
The course builds taught these process failures:

- **Draft first, finish after approval:** Pass 1 is a quick blockout with a
  preview for the user. Pass 2 starts once the user approves it and adds
  smooth shading, recessed depth, linear `COLOR_0 >= 0.27`, shared
  `mat_*.png` textures, and a per-shell signed-volume winding audit (`0`
  inverted closed shells). Bundling unrelated models once mixed unfinished
  drafts with finished exports. A related family built on one shared helper
  kit, such as `tools/models/pp_fjord_kit.py`, works well in a single pass.
- **Register family manifests after Pass 2:** Parallel workers may edit
  different files under `godot/assets/manifests/`; two workers still must not
  edit the same family file (the game used to collide on one
  `godot/assets/manifest.json`). Finish Pass 2 first, then update the matching
  `*.json` row, `SOURCE.md`, and [assets.md](assets.md) once.
- **Retire Pass 1 per-asset PNGs:** Redrock Caldera drafts minted
  per-model textures and grew the pack from a shared set to `187` PNGs.
  Pass 2 pointed glTFs at shared material-named files and cut the
  directory to `97`. Check the texture folder before adding a PNG
  (section 7).
- **Use opaque sculpted foliage, never alpha cards:** Needle cards,
  willow drapes, reeds, and palm fronds shimmered at 800p and ride speed.
  `pp_pine_*`, `pp_willow_*`, `pp_reeds`, and `pp_palm_oasis_*` are solid
  meshes with buried roots.
- **Bury rock and cliff skirts:** Flat undersides on `pp_rock_*` and
  `pp_cliff_*` floated on steep hillsides until the meshes carried deep
  bedrock skirts below `glTF Y = 0.0 m` (`origin_at_base: false`,
  `lift_m: 0.0`).
- **Turn on albedo-from-vertex-color after glTF import:** Godot 4.7
  `GLTFDocument` leaves `vertex_color_use_as_albedo` false on surface `0`.
  `tune_prop_materials` in `assets.rs` must enable
  `Flags::ALBEDO_FROM_VERTEX_COLOR` or painted `COLOR_0` never reaches
  the ride.

---

## 19. Non-Blocking Course Load (Never Build Godot Nodes Off-Thread)

- **Never construct `Gd<Node3D>` / mesh / material objects on a worker
  thread:** Godot 4.7 `gdext` handles are `!Send` and main-thread-bound.
  Building a subtree off-thread and `add_child` on the main thread races
  `RenderingServer` and double-frees RIDs at shutdown.
- **Do instead:** Compute a pure-Rust `PreparedWorld` on `pp-world-load`
  (`prepare_world` in `world/bake.rs`), then upload on the main thread
  under a millisecond budget into a detached `staging_world` and swap it
  in on one frame (`world/loader.rs`). See [game.md](game.md#non-blocking-course-loading),
  [world-chunks.md](world-chunks.md), and [world-building.md](world-building.md).
- **Cache landmark glTFs by path:** `landmarks.rs::load_model` used to
  call `GltfDocument::append_from_file` for every fence panel and every
  house. Courses longer than `8 km` also spawned landmarks twice.
  `Catalog::model_at_path` loads each `.gltf` once.
- **Upload world meshes from arrays, not per-vertex `SurfaceTool` FFI:**
  `emit_chunk` / `build_ribbon` made millions of GDExtension calls on the
  main thread. Build `MeshData` in Rust and call
  `ArrayMesh::add_surface_from_arrays` once per mesh, as `rider.rs`
  already did. Trail ribbons whose shaders write `NORMAL_MAP` must fill
  `ArrayType::TANGENT` to match the UV basis.
- **Keep menus, trainer, and room heartbeats alive during a pick:** A
  synchronous `rebuild_world` froze the title screen for up to `~30 s` on
  10–20 km courses. Increment `course_load_gen`, cancel the old worker,
  discard stale generations, and `staging_world.free()` any detached node
  on cancel, re-pick, or quit so Godot never leaks an unparented `Node3D`.
- **Keep scatter checksums bit-identical:** Off-thread planning must call
  the same `plan_chunk` / `keeps_scatter` / `instance_hash` path as
  `world::scatter_checksum`. Headless tests still use
  `flush_course_load_sync`; `Game::ready` stays synchronous so `smoke.gd`
  can inspect frame 1.
- **Cache the active theme:** `tick_endless_world` used to re-read
  `res://themes/<name>.json` from disk every frame.

---

## 20. Changing Lap Length, Records & Vertical Biome Progression

- **Key personal records to course length:** `pp_segments::Records::efforts`
  keys efforts against `length_m`, so a 5 km Penguin Pass PR stays
  separate from a later 16.5 km effort. After any length change, update
  course tests, segment windows, and [world-chunks.md](world-chunks.md)
  prime counts in the same change. The shipped flagship is **16.5 km**
  (`16 501.2 m`, `646.8 m` ascent). Older revisions briefly shipped a 5 km dev
  loop and explored a 25 km flagship; neither is the current route (see
  [course.md](course.md)).
- **Give a long alpine lap a real vertical story:** Penguin Pass reads as
  three climate bands — valley resort, pine gorge and viaducts, then snow
  col above `snow_full_m` — with a valley cloud deck near `~445–450 m` so
  the climb literally rises above the clouds. A single green meadow from
  Km 0 to the summit feels like one biome stretched thin.
- **Pitch viaduct decks to the crossing grade:** A long `pp_viaduct` whose
  deck stays world-horizontal on a gently sloped crossing leaves a step
  at the abutments. `upload_bridge` pitches the deck to the crossing's
  start-to-end road grade. Short valley spans keep `pp_bridge`.
- **Vary road surfaces, and let `Crr` follow them:** Millbrook Crossing
  and Redrock Caldera ride asphalt, cobble, brick, gravel, dirt, and
  concrete plates. `surface_crr_multiplier` in `pp-course` applies the
  matching rolling resistance in `Ride::step`. Drive `stream.ogg` from
  distance to the nearest authored river so a waterside course is audible
  as well as visible.

---

## 21. Road-Corridor Clearance on Dense Landmark Courses

- **Every non-spanning landmark child must clear the carriageway:**
  Dense village and town kits used to plant walls, lamps, and house
  corners on the asphalt. `landmarks.rs` enforces
  `road_segment_distance >= clearance_m + footprint_radius_m * scale`
  (`ROAD_CORRIDOR_CLEARANCE_M = 7.5 m` rural,
  `URBAN_CORRIDOR_CLEARANCE_M = 3.8 m` for ride-through town kits). See
  [art-direction.md](art-direction.md) and [world.md](world.md).
- **Stage spanning props on the centreline after the first `700 m`:** A
  road-spanning arch (`pp_sandstone_arch`, start/finish gantry) belongs
  on the centreline so the rider goes through it, with the camera
  headroom in section 9.
- **Pin streetfront plaza kits with `parallel_to_road: false`:** Kits whose
  front facade, `connect_road` (`dir_z: -1.0`), `sidewalk_strip`, and
  `plaza_pad` open along local `-Z` (such as `alpine_resort_village` and
  `shop_row`) must be pinned with `parallel_to_road: false` so local `+Z`
  recedes away from the road. Setting `parallel_to_road: true` rotates local
  `±X` across the carriageway, throwing wide flanking shops and trees onto
  the asphalt while breaking curb and driveway probes; reserve
  `parallel_to_road: true` for deep side-street layouts (such as `village`)
  set well back from the road.
- **On bends, use the `street` op instead of straight sidewalk slabs:** Rigid
  `pp_sidewalk_slab` strips and curb props laid as kit `sidewalk_strip` chords
  cut across curvature—the inner edge can drop bollards and furniture into the
  carriageway while outer ends swing into grass. A continuous town on a curved
  centreline should use one `street` op per side (`along`, `out`, `turn_deg`),
  curve-following `paving` bands, and props kept ≥ 3.0 m from the road (see
  [world.md](world.md)). Set matching zones to `"furniture": "paved-street"`.

## 22. Rivers and crevasses must outrun the road view

- **Do not author a river as a bridge accessory.** A polyline that starts
  and stops beside the deck still reads as a prop set from the chase camera,
  even when the centreline is long enough to lint. The bridge crosses an
  already-planned watercourse; do not retune the road to fit the water.
- **Place bridge crossings on the baked ride centreline.** Built-in
  generators that still author `segments` and `grade` bake a `[x, y, z]`
  centreline before ship. River splines must take deck centres and road
  tangents from `position_at` / `tangent_at` on that baked course at the
  crossing `start_m` + `length_m` / 2—not on the pre-bake skeleton curve.
- **Run the watercourse through the world.** Continue upstream and
  downstream until the channel leaves sight, joins a `water_table_y`
  lake or oasis basin, or reaches the world edge. Opening into that flat
  table counts as a valid end—you do not need to march past the road if the
  ribbon already meets the basin. A stub that merely stops beside the deck
  still fails.
- **Give crevasses and gorges their full length.** A viaduct notch that
  opens and closes around the abutments looks chopped. Author the
  crevasse as a landform: open mouth, run, and close or fade beyond the
  road view.
- **Keep the lake rule.** A `water_table_y` basin still uses one flat
  water surface. Inlet and outlet rivers feed that lake; they do not
  replace a world-length channel with a stub.
- **Water flows downhill only:** From upstream to downstream, `water_y`
  must never increase. Inlets meet the lake at or above `water_table_y`;
  outlets leave at or below it and keep falling. Cut hills so the channel
  stays at or below the upstream water surface (culverts only when exit
  height ≤ entry). Per-point bank clamp must not be the only guard against
  a ribbon that climbs a hillside—the resolved profile must stay
  monotonically non-increasing downstream. Check both authored JSON and
  `Field::resolved_rivers()`; `Field::resolve_river` caps each point to the
  previous resolved height after bank clamp.
- **Crevasses and gorges:** Viaduct notches that open and close only around
  the abutments are still open work—full world-length crevasse runs remain
  on the earth-shaping backlog ([earth-shaping.md](earth-shaping.md) E8
  remainder).

---

## 23. Spatial river authoring and village hydrology (Penguin Pass rewrite)

Retrospective from re-authoring `village_creek` and the Millbrook / Redrock
inlet–outlet planforms. Spatial layout, sightlines, and river planforms are
`grok-5-beta-high` work—coding agents stay off spatial course edits.

- **Author rivers on the valley floor, not with a tracer.** A
  heading-search, compass-ray, degree-flip, or ruler-straight walk is not a
  river. Lengthening a bridge stub by marching until `1024 m` from the road
  produced a north–south canal on Penguin Pass, folded scribbles on Redrock,
  and panic turns over `100°`. Place waypoints on the valley floor and
  interpolate a smooth spline. Cross the existing bridge; do not retune the
  road to fit the water.
- **Water does not flow uphill.** The first polyline point is the top.
  Authored and resolved `water_y` must be monotonically non-increasing
  downstream. `Field::resolve_river` caps each point to the previous resolved
  height after bank clamp. Verify authored JSON and `Field::resolved_rivers()`.
- **Per-point bank clamp is not enough.** If the path drops into a hollow and
  climbs the far rim, clamp-to-local-ground makes the ribbon climb. Skirt the
  hollow on a shoulder that keeps falling, or cut the rim so the channel stays
  at or below the upstream surface. A culvert is allowed only when exit height
  is `<=` entry height. Culverts are documented; no new water-tunnel system
  shipped.
- **Penguin Pass village hydrology:** The `village-lane` terrace sits over deep
  natural hollows north and south of the wooden bridge. A flat `water_table_y`
  at village height floods the resort into islands with hard canal banks.
  Walking `village_creek` through those pit centres makes resolve dip, then
  climb back to the bridge. The creek must skirt the shallower shoulders, stay
  downhill, and keep the chalets dry. After the rewrite Penguin Pass omits
  `water_table_y` so the creek is a sloped dry-bank ribbon. Millbrook and
  Redrock still use a flat lake/oasis `water_table_y`; inlets and outlets join
  that table.
- **Joining a `water_table_y` lake or oasis is a valid river end.** The far
  end does not have to run `1024 m` past the road when it opens into the
  basin. A stub beside the deck still fails.
- **Keep the lake rule** from section 1: do not run a long narrow channel
  parallel to the road inside a water-table basin. Lakes stay one flat surface.
- **Still open** (record as open, not done):
  - World-length **crevasse/gorge** carving (E8 remainder).
  - Optional **river mesh hole** (E6) if dirt still covers water after the cut.
  - **Course-authored cliff placement** (E10 remainder): wiring from
    optional `cliffs` in course JSON to `set_cliffs` is done. A draft
    face sits on Penguin Pass `cliff-cut-traverse`; visual review of
    that face is still open.
  - **Grass/terrain shader seams** visible as long lines in aerial grass shots.
  - A possible small **water-table pocket** near the Millbrook watermill from
    the outer basin (investigate; do not claim fixed until shots prove it).

---

## 24. True-flat built-in for trainer speed and distance

- **Generated Flat is not a 0% road.** Seeded Flat presets allow a small
  grade band, so HUD km / km/h versus trainer wheel speed needs a built-in
  whose stored `[x, y, z]` centreline holds constant `y`. Bake with the
  generator or `./x route-centerline --write`, and do not store `grade`
  beside that centreline.
- **Keep pacing bots off a tuning loop.** Draft changes CdA and spoils the
  force balance the rider is trying to check.
- **Keep arcade off on Tuning Loop.** Fish and powerups change mass or CdA;
  set `arcade: false` on the pack so Settings cannot turn them on for that
  course.
- **A 2 km mixed-turn loop needs compact radii.** Fit length by scaling the
  plan, ease tight bends, and keep a start/finish straight plus one cruise
  straight for standing starts and steady pedalling.

---

## 25. Grade-Separated Viaduct Overpasses & Pier Alignment (Double Crossover)

- **Exclude overpass viaduct interiors from `RoadIndex`:** Just as rock-tunnel
  interior samples must stay out of `RoadIndex` so the lower bore does not pull
  the upper road down, interior samples of a grade-separated viaduct overpass
  (`closed_course_field` in `pp-world-mesh`) must stay out of `RoadIndex` so
  the elevated viaduct deck does not pull terrain upward through the lower
  underpass road. Clamp the crossing notch floor to the lower roadbed so the
  gorge stays open under the arches without trenching the lower carriageway.
- **Align `pp_viaduct` arches — never centre a lower road on the middle pier:**
  `pp_viaduct` is a 4-arch / 5-pier span with a solid central pier at local
  `Z = 0` and open arches at `±5.40 m` and `±16.20 m` (scaled by `scale_z`).
  Offset the viaduct centre between the lower road and the river so the lower
  road and watercourse each pass cleanly through adjacent open arches while the
  central pier stands on dry valley ground between them, and set `drop_m` to
  ground the pier plinths solidly into the valley floor.
- **Never pin a `pp_viaduct` landmark on top of a viaduct crossing:** Crossings
  already build and pitch `pp_viaduct` with its deck height (`deck_h`) below
  the road. Pinning a `pp_viaduct` landmark on the same span places a second
  viaduct with its pier base on the asphalt and its deck towering `26 m` above
  the carriageway.
- **Keep theme asset & audio ids strictly verified against disk:** Add a unit
  test in `pp-theme` asserting that every scatter, horizon, water, audio loop,
  and kit id resolves to an existing manifest entry and file on disk so Godot
  never falls back to placeholder meshes or silent ambient beds.

---

## 26. Author the Landform Before the Road (Fjord Shelf rebuild)

- **Cliffs are terrain.** Rows of cliff meshes along a road read as props
  however many are placed, and relief grown out from the road cannot make a
  fjord. Describe the landform in world space first (`trough` in
  `route.json`), then fit the road to its contours. See
  [trough.md](trough.md) and [courses/fjord-shelf.md](courses/fjord-shelf.md).
- **Bend the land before cutting it.** Spreading the mismatch between road and
  land over a wide, soft correction leaves only a modest cutting or
  embankment at the edge. A second, tighter pass takes up what the first
  leaves. Take a tunnel through a spur of the hillside; driving it across a
  ridge leaves a deep trench at both portals.
- **Match `drop_m` to the bridge mesh.** A drop deeper than the mesh leaves
  piers hanging over a pit. Hold the ground under the deck at the foot of the
  piers, fade stream gullies out near bridges, and let a deep opening run out
  as a widening gorge. Pass water through an arch beside the viaduct's central
  pier. Sizes are in [bridges.md](bridges.md).
- **Let the ground choose the side for barriers.** The authored side is wrong
  wherever the cross fall reverses. Guardrails belong only where the ground
  really drops away. A quay should run unbroken through the start line and
  past signs, and segment arches should stand clear of its ends.
- **Settle buildings against the finished ground.** Search for a spot that is
  dry, gentle, and clear of the road, then level a pad under it. A mill on a
  stream bank needs its pad to hold back the gully, or the gully buries it.
  Fill low ground behind a shoreline road with a `fill_only` terrace so the
  road does not cross open water on a causeway.
- **Keep a long valley resident.** When other legs of the route and the far
  shore stay in view, stream only near scatter and keep terrain, water, and
  road loaded. An adaptive mesh, fine at the road and coarse on far peaks,
  keeps that affordable.
- **Review from the saddle and from the air.** Chase frames show the ride;
  free cameras across the water and beside each bridge show floating piers,
  buried buildings, and flooded road.
