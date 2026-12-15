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
- **Down-carve only on water-table courses:** When `water_table_y` is `Some(wy)`,
  `Field::with_rivers` must strictly down-carve (`height.min(target)`) and
  smoothly submerge low valley levee strips (`height < wy + 3 m`, away from dry
  road shoulders) into the water table so no dry ribbon floats between the road
  and the lake.
- **Skip legacy creek props on water-table courses:** `plan_bridges` omits
  cul-de-sac creek water pieces whenever `course.water_table_y().is_some()`.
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
