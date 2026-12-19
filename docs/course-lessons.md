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
- **Do instead:** Use a single flat `water_table_y` for the valley lake, and
  keep authored `rivers` as **short, perpendicular inlet/outlet channels
  strictly spanning each bridge** (e.g., `mill_outlet`, `north_inlet`,
  `west_outlet` on Millbrook Crossing).
- **Down-carve only on water-table courses (and no levee berms on non-water-table rivers):**
  When `water_table_y` is `Some(wy)`, `Field::with_rivers` must strictly
  down-carve (`height.min(target)`) and smoothly submerge low valley levee
  strips (`height < wy + 3 m`, away from dry road shoulders) into the water
  table so no dry ribbon floats between the road and the lake. Even when
  `water_table_y` is `None`, never raise artificial floating levee berms above
  natural ground (`lip_y <= natural_height`), and smoothly taper river ends
  (`river_end_taper`, `~10 m`) so creek cuts blend cleanly into hillsides.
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
- **Never bake fake turf domes onto tunnel portal meshes:** Keep
  `pp_rock_tunnel_portal` pure cut-stone masonry (`±8.2 m` stepped wing-walls,
  `+8.80 m` headwall parapet, `-3.0 m` foundation skirt) and let **real
  heightfield terrain** rise cleanly around the wing-walls and right behind the
  headwall cornice (`road_y + 8.15 m` in `Field::with_gallery_mounds`).
- **Subdivide portal doorways to `1.0 m` — never skip coarse `4 m` quads:**
  Skipping coarse `4 m` terrain quads around a tunnel entrance leaves jagged
  holes and sky gaps above the portal headwall. Instead, `bake.rs::build_chunk_mesh`
  subdivides only the compact portal ring (`in_tunnel_portal_subdivide_zone`,
  `±6.5 m × ±6.0 m`) into `4×4` fine `1.0 m` sub-quads (with crack-free border
  snapping) and cuts strictly inside `in_tunnel_portal_hole` (`±4.15 m`).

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
  monolithic 1,500-line `examples/generate_*.rs` scripts. Keep a thin geometry
  and analytical-closure driver (`examples/generate_<id>.rs`) calling focused
  per-biome modules (e.g. `lake.rs`, `mountain.rs`, `countryside.rs`,
  `cityscape.rs`).
- **Solve closure analytically before populating landmarks:** Lock closed-loop
  or 2-lobe Figure-8 closure (`0.00 m` gap, exact crossing offset `< 0.1 m`,
  `>= 25%` minority turn share, grade/corner rules) and pass
  `./x course-check --strict --built-in` with **0 errors and 0 warnings**
  before tuning scenery.

---

## 5. Startup & Heightfield Performance Budget (`./x smoke`)

- **`Field::height` is the hottest loop at startup:** On a 25 km course
  (Penguin Pass: `1,099` chunks, `837k` terrain tris, `36k` scatter instances),
  `Field::height` runs millions of times during `prepare_closed_world`.
- **Keep `Field::height` O(1) for zone effects:** Never linearly scan course
  zones or polygons per vertex inside `Field::height`. Pre-bake continuous zone
  weights (such as `cut_bias` and `village_terrace`) onto the `BIAS_CELL_M`
  grid once during field construction.
- **Cull per-chunk before fine meshing:** Gate portal subdivision or notch work
  with a fast chunk AABB check (`chunk_overlaps_tunnel_portal`) so 99.8% of
  chunks pay zero overhead.
- **Keep `pp-view` and `pp-world` optimized in dev builds:** Both crates are
  pure terrain/view math and stay at `opt-level = 3` in `[profile.dev.package.*]`
  in `Cargo.toml` so `./x smoke` stays comfortably inside its `8000 ms` ready
  budget (around `~5.1 s` on Penguin Pass).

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
  `godot/target/...`).
- **One focused slice per subagent:** Never bundle multiple unrelated fixes
  (e.g., water-table carving + tunnel portals + sidewalk placement) or multiple
  3D models into one worker prompt. Use `gemini-4-neon-high` for all visual, 3D
  modeling, terrain, shader, landmark, and course-layout work; keep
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
