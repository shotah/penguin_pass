# Performance decisions

How Penguin Pass is supposed to load, stream, and draw the world, and why
each choice was made. Read this before changing course loading, chunk
streaming, view distance, haze, shadows, shaders, or anything that runs
every frame.

Some of these savings have already been undone or lost when later work
changed the code around them. When you rewrite a system named here, carry
its rule over. When you change a rule on purpose, update this file in the
same change.

Sections 1 to 9 describe the behaviour the code follows now. All steps in
the plan have landed. [Section 10](#10-implementation-plan) keeps the
design and build order that got there, and [section 11](#11-status) records
status and measurements.

Related docs: [world-pipeline.md](world-pipeline.md) (overview),
[world-chunks.md](world-chunks.md) (planner mechanics),
[world.md](world.md) (how the world looks),
[game.md](game.md#non-blocking-course-loading) (load sequence),
[world-building.md](world-building.md) (why closed courses stream),
[course-lessons.md](course-lessons.md) (earlier startup and load lessons),
[godot-adoption.md](godot-adoption.md) (renderer choices).

## 1. Ground rules

1. **The workout comes first.** The frame loop never waits on Bluetooth,
   the network, or disk. Performance work must not change trainer control,
   distance, timing, or recording.
2. **A ride lasts an hour.** Memory, node counts, and per-frame cost stay
   flat for the whole ride. Anything that grows with distance ridden or
   with the rider's saved history is a bug.
3. **Remove waste before removing picture.** Look first for repeated work,
   leaks, work nobody sees, and work done on the wrong thread. Cutting
   distance or detail comes after that.
4. **What the rider can see must be there.** Some views are expensive by
   nature. [Section 2](#2-sightlines-come-before-culling) covers them.
5. **The rider chooses the budget.** Settings → Display holds View
   distance, TAA, MSAA, and 3D scale so a handheld and a desktop can each
   pick their own balance. Every one of those settings has to take effect,
   including when it changes mid-ride.
6. **Measure before and after.** See [section 9](#9-measuring-and-reviewing).

## 2. Sightlines come before culling

Courses are designed around long views. [course-design.md](course-design.md)
asks for hero landmarks in the forward sightline minutes before arrival and
for climbs that overlook the road below. A performance change that empties
those views undoes the course design.

**Rule.** Where the rider has an open line of sight, the world along that
line is built. Save cost there by drawing it more cheaply. Do not save cost
by leaving it out. A review that finds "too much of the course loaded" on
one of these stretches should check what is visible from the saddle before
shrinking the window.

### Long straight roads

A long straight shows the road, the ground beside it, and whatever stands
at its end, all at once. Lonely Road was made for exactly this: open
farmland with a road that runs straight as far as the eye can see. Salt
Basin has straights of similar length, and the course linter allows up to
2,500 m on desert and farmland.

- The road ahead is built out along the straight. The rider should not see
  it end, and should not watch it appear.
- The ground on both sides of that road is built with it, so the ribbon
  never floats over a gap.
- A landmark placed at the end of a straight as a target is present while
  the rider looks at it.
- Loading a lot of road ahead on a straight is expected. It is the reason
  the planner has a lookahead corridor that reaches past the near circle.

### Across open water and valleys

On Fjord Shelf the rider looks across about a kilometre of open water at
the opposite wall, and down from the high shelf onto the shore road below.
Nothing stands in between, so there is no way to hide missing terrain there.
Courses built on an authored `trough` therefore keep the whole landform, the
road, and its structures resident, and stream only near scatter. See [trough.md](trough.md).

- The far shore is present and reads as land. The rider should not see
  holes, a cut-off edge, or a blank band where the shore belongs.
- Water reaches the far walls. On the shared path, harbour and older fjord
  basin water extends 2,800 m past the course bounds
  (`FJORD_WATER_TABLE_PAD_M`) and the horizon sits in that water. Shortening
  the water to save triangles brings back floating scenery.
- Landmarks the course plan names as seen across the water, such as the
  hamlets and waterfalls opposite the road on
  [Fjord Shelf](courses/fjord-shelf.md), belong in that view.
- The same applies to harbours, bays, gorges, and valley overlooks.

### Other places the rule applies

- **Switchbacks and overlooks.** Road above and below the rider is close in
  space even when it is far along the route. Riders, buildings, and road on
  those legs stay visible.
- **Hero peaks and backdrops.** They stay loaded and readable for the whole
  lap. See [course-lessons.md](course-lessons.md) section 17.
- **Rivers and gorges.** They continue out of sight. See
  [course-lessons.md](course-lessons.md) section 22.

### How far a sightline is guaranteed

- **The engine finds sightlines.** During the course bake it tests lines of
  sight over the terrain from points all along the road and stores the
  result. Course authors place no markers, and `route.json` gains no field
  for this. Custom and generated courses get the same treatment.
- **The guarantee is 2,560 m in a straight line, at every View distance.**
  That is the top of the View distance setting. It covers the longest
  straight the linter allows (2,500 m) and the views across Fjord Shelf. A
  course author who wants a target seen from a given spot keeps it within
  2,560 m of that spot.
- **View distance sets how far full detail reaches.** It does not decide
  whether a visible road, bridge, or landmark exists. Lowering it swaps
  distant content for cheaper forms and shortens scatter and small props.
- **Sightlines cover every direction.** Riders look around freely and use
  the drone camera, so the test is a full circle.
- **Haze opens up for a long view.** Where the rider can see farther than
  the haze would normally allow, the haze moves out to keep that view
  readable, and the ground under it is drawn at least as far.
- **Small things stop where they become too small to see.** An object's
  reach is 300 times its largest dimension, between 300 m and 2,560 m. At
  that distance it is about three pixels tall on an 800 px screen. Road,
  rivers, bridges, tunnels, arches, and landmark sites always use the full
  2,560 m.

### How to meet it cheaply

- Decide visibility by straight-line distance and what is in view. Distance
  along the route alone is wrong on any course that doubles back.
- Use a coarse stand-in for distant ground, merged clumps for distant
  forest, and mesh LODs for distant models.
- Keep distant stand-ins out of the shadow pass and skip fine shader detail
  on them.
- Solve it once in the engine. When square holes appeared across the
  original Fjord Shelf, the fix was corridor proxies for every closed course, so authors do
  not place markers to pin parts of a course in memory.
- Haze softens distance. It is not a substitute for building a view the
  course was designed around.
- Endless Road has no fixed course to test in advance and no designed views.
  Its terrain window and haze follow View distance alone.

## 3. Course loading

### Sequence

1. A worker thread builds a pure-Rust `PreparedWorld`
   ([`bake.rs`](../crates/pp-world-mesh/src/bake.rs)). No Godot object is
   created there.
2. The main thread uploads into a hidden `WorldStaging` node under a 5 ms
   per frame budget (`UPLOAD_BUDGET_US` in
   [`loader.rs`](../crates/pp-godot/src/world/loader.rs)). Hidden warmup
   copies compile weather and effect pipelines here.
3. One frame swaps the staged world in.
4. Menus, trainer polling, audio, and room heartbeats keep running
   throughout. A new pick cancels the old job.

`Game::ready` is the one blocking path. It builds the ground plan on the
main thread, bakes the rest on a worker while menus and audio start, and
uploads only the start window and its road.

### What is built when

| Stage | Work |
| --- | --- |
| Once per course, in the bake | Full `Field`, landmark placement, `GroundPlan` heights, far mesh, horizon, main-road slices and `far_mesh` (`slice_road_runs`), fitted corridor-proxy heights (`bake_proxy_fits`), rivers, bridges, galleries, guard-rail pieces (`build_guard_rails_data`), posts, furniture, roadside crowd placement (`plan_course_crowds`), sightline table (`SightlineTable`) |
| Once per course, in the bake | `CourseScatterRules` and `scatter_sites`, stored on `PreparedClosedWorld` |
| In the bake, start window only | Scatter for the 400 m start disk (`SYNC_READY_RADIUS_M`) |
| Before the world is shown | Terrain and scatter for that 400 m disk, and the road in it |
| First frames after | Backdrop, distant road, then corridor proxies and nearby scenery |
| While riding, on demand | Terrain meshes and scatter for every other chunk, on `ChunkBaker` worker threads |
| Only when a test asks | Full-course scatter checksum |

### Rules

- **Build course-wide data once per course.** `CourseScatterRules` used to
  be rebuilt for every scatter layer of every streamed chunk, which walked
  the whole course many times in one frame. Anything derived only from the
  course, theme, or landmark list lives on `PreparedClosedWorld`.
- **Do not plan scatter for the whole course at load.** The bake used to
  plan every chunk to compute a checksum and then discard the result. The
  bake now leaves `checksum` at 0, and `Game::scatter_checksum` computes it
  when a test calls it. Placement stays deterministic either way.
- **Bake the relief surface once.** `closed_course_field` sets the fjord,
  playa, or harbour basin before `use_relief`. A basin setter rebakes only
  if a surface already exists (`rebake_surface_if_already_baked`). New
  terrain features that shape the whole surface go in before `use_relief`
  too.
- **Fill basin masks by scanline.** `rasterize_interior_mask` finds edge
  crossings once per row. Do not test every polygon edge for every cell.
- **Keep per-point queries local.** `drawn_terrain_y` looks at the quad
  under the point and its neighbours. `Field::height` stays constant time
  for zone effects.
- **Carry course distances through the bake.** Every builder stores its span
  or distance (`travel_start_m`/`travel_end_m` on `PreparedRoadRun`,
  `PreparedBridge`, `PreparedGuardRail`; `distance_m` on posts, furniture,
  galleries; branch roads and their furniture use the junction
  `branch.at_m`), and `build_closed_scenery_meta` only copies them.
  Recovering them by search once cost about 10 s on Penguin Pass.
- **Bound every settling loop.** A loop that repeats until values converge
  gets at most four passes, followed by one fixed-cost pass that guarantees
  a valid result. `slew_limit_banks` in `road/ribbon.rs` finishes with the
  average of a lower and an upper envelope, each swept twice around a
  closed loop. The unbounded loop once
  cost about 6.5 s on Double Crossover.
- **Report real costs.** Triangle counts come from
  `MeshData::triangle_count()` on the built meshes, load timings include the
  bake, and a new bake stage gets its own field in `BakeTimings`.
- **Keep the start window small.** Raising View distance must not grow the
  400 m disk that blocks startup.
- **Keep heavy maths in optimized crates.** The world crates build at
  `opt-level = 3` in dev (`Cargo.toml`). `pp-godot` does not, so a hot loop
  there is several times slower in a debug build. A new world crate gets
  the same profile entry.
- **Find the cause before raising the smoke budget.** The `Game::ready`
  budget in `godot/tests/smoke.gd` went from 8 s to 30 s, and most of that
  growth turned out to be one avoidable lookup. After that lookup was
  removed the budget came down to 20 s. Size it from GitHub Actions, where
  the check runs on every push and shared runners take up to three times as long
  as the development desktop: twice the slowest CI run, rounded up to the
  next 5 s.
- Load each glTF once, upload meshes from arrays, and cap auto-placed
  landmarks. See [course-lessons.md](course-lessons.md) sections 5 and 19.

## 4. Streaming while riding

Every closed course streams, using the same `ChunkPlanner` as Endless Road.
The owner chose this over loading whole levels
([world-building.md](world-building.md) section 13). Streaming changes which
meshes exist. It never changes `Field::height` or the ride.

### What stays and what streams

| Content | Lifetime | Chosen by |
| --- | --- | --- |
| Far terrain, horizon, hero peak, massifs, volcano | Whole ride | Loaded once, right after the world appears |
| Flat water table and rivers | Whole ride | Loaded once after the backdrop, never unloaded |
| Distant road (`FarRoad`) | Whole ride | One coarse slice per main-road slice; hidden while its full-detail twin is loaded |
| Corridor proxies | Whole ride | One per corridor chunk, shown when the chunk is absent |
| Terrain chunks and their scatter | Streamed | Circle around the rider plus road corridor |
| Road slices, bridges, galleries, rails, posts, furniture, crowds | Streamed | [`StreamSelector`](../crates/pp-world/src/stream_select.rs): keep window, near distance, or sightline |
| Landmark sites | Streamed | Same selector; route span `reveal_m`–`distance_m` |

### View distance

`view_distance_m` runs from 512 to 2,560 m in 128 m steps and defaults to
1,024 m. The owner asked for it so stronger machines can show the sweeping
views courses were built with. `D` below is that setting. Closed courses
also use `R`, the largest `reach_m` in the active sightline union, and
`H = max(D, R)` from [`haze.rs`](../crates/pp-world/src/haze.rs). Terrain
haze and corridor-proxy / distant-road visibility follow `H`, not `D`
alone.

| What follows it | Formula | At 512 (`H = D`) | At 1,024 | At 2,560 |
| --- | --- | ---: | ---: | ---: |
| Near circle | `D` | 512 | 1,024 | 2,560 |
| Lookahead along road | `1.5 × D`, 512 to 2,560 | 768 | 1,536 | 2,560 |
| Lookbehind along road | `0.25 × D`, 128 to 256 | 128 | 256 | 256 |
| Scenery reach ahead | lookahead + 64 + min(192, `0.25 × D`) | 960 | 1,792 | 2,816 |
| Scatter visibility | min(theme value, `D`) | ≤ 512 | ≤ 1,024 | ≤ 2,560 |
| Proxy and distant road visibility | max(`1.45 × H`, 768) + 256 | 1,024 | 1,741 | 3,968 |
| Terrain haze start | min(`0.56 ×` end, `0.78 × H`) | 399 | 799 | 1,997 |
| Terrain haze end | max(420, min(`1.4 × H`, `0.8 ×` haze radius)) | 717 | 1,434 | 3,584 |

When a long view pushes `R` above `D`, `H` opens haze and extends proxies
so designed sightlines stay readable. [`HazeEase`](../crates/pp-world/src/haze.rs)
eases applied `H` toward its target at 300 m/s, snaps on `flush_window`,
writes terrain and road haze uniforms only after `H` moves 8 m, and sets
proxy / `FarRoad` node range from the larger of the current and target `H`
once per target change.

Generated horizon peaks always keep the world's own range from `world_haze`
in `pp-world`: `0.45 ×` to `0.80 ×` the field's haze radius.

- The near region is a circle because riders look sideways and back.
- One function, `PlannerConfig::from_view_distance_m`, derives the window.
  Do not add a separate hard-coded distance for streamed content. The
  fixed reaches for sightlines and object size live together beside it in
  `pp-world`.
- A change mid-ride applies on the next tick to the planner, terrain
  scatter ranges, [`HazeEase`](../crates/pp-world/src/haze.rs), and chunks
  or proxies that already exist.
- Scatter remembers its theme distance in `pp_base_vis_m`, so lowering and
  raising the setting restores the original range.
- Any new distance-limited world content follows the same setting, within
  the limits of [section 2](#2-sightlines-come-before-culling).

### Per-frame budgets

Set in [`stream.rs`](../crates/pp-godot/src/world/stream.rs).

| Work on a closed course | Per frame |
| --- | --- |
| Terrain chunks uploaded | 2, stopping after 3 ms |
| Terrain chunks unloaded | 6, or 2 on a frame that loaded |
| Scenery pieces loaded | 2, or 1 on a frame that loaded a chunk |
| Landmark sites loaded | Same as scenery |
| Scenery and landmark unloads | 2 each |
| Uncached models loaded for scenery | 2 |
| Far road slices uploaded | 8 |
| Corridor proxies built | 16 |

- Loads go nearest first. The 64 m unload margin stops a chunk on the
  boundary from flickering in and out.
- Unloads keep moving on load frames. Skipping them entirely let old chunks
  pile up during fast riding and after lowering View distance.
- Apply everything the planner returns. It has already recorded the change,
  so a skipped load is a permanent hole.
- `debug_seek` calls `flush_window` to finish the window at once, so review
  shots never capture half-loaded ground. `flush_window` lifts per-frame load
  caps (terrain, scenery, landmarks, far road), snaps `HazeEase`, and skips
  the 2 s scenery unload delay. "Finish" covers terrain, scenery, landmarks,
  corridor proxies, and distant road.
- [`ChunkBaker`](../crates/pp-world-mesh/src/chunk_baker.rs) builds terrain
  meshes and scatter on two `pp-chunk-bake` threads from a shared
  `Arc<PreparedClosedWorld>`. Planner loads queue in order with at most four
  in flight. The main thread only uploads finished chunks, nearest first. The
  proxy stays visible until upload. An unload cancels a pending chunk and late
  results are dropped. Dropping the world never joins the threads.
  `flush_window` and the startup disk build inline.
- Main-road ribbons and guard rails are baked as ~128 m slices
  (`slice_road_runs`, `build_guard_rails_data`). Branch roads stay whole.

### Scenery along the route

Closed-course scenery and landmarks share
[`StreamSelector`](../crates/pp-world/src/stream_select.rs). Item lists come
from [`stream_items.rs`](../crates/pp-godot/src/world/stream_items.rs);
`sync_closed_scenery_window` drains each selector's queues under the per-frame
budget.

An item is wanted when any rule matches:

1. Its route span overlaps `PlannerConfig::closed_path_keep_window`.
2. Horizontal distance to the rider is within `min(D, reach)` (plus the 64 m
   unload margin while loaded).
3. Its sightline target is visible and distance is within `reach` (plus
   margin while loaded).

| Item | Reach | Sightline |
| --- | --- | --- |
| Full-detail road slice | 512 m | Rules 1 and 2 only |
| Bridges, tunnels, galleries, start arch | 2,560 m | All three rules |
| Landmark sites | 2,560 m | All three; span `reveal_m`–`distance_m` |
| Cliff batches, furniture, posts, guard rails | `reach_for_size` | All three; batches use road span |
| Crowds | 300 m | Rules 1 and 2 |

Segment arches and `Banners` signs stay for the whole ride. Authored trough
courses pin matching scenery with `always` so it stays resident.
Recompute the wanted set after 16 m of travel or a View distance change.
Load order: keep-window items within 400 m first, then category priority
(road, bridge, gallery, rails, river, arch, crowd, post, furniture), nearest
in space within a category. Unload after 2 s unwanted, or immediately while
`flush_window` runs. When a full-detail road slice loads, hide its distant
`FarRoad` twin in the same frame. The startup disk uses rule 1 only through
`startup_wanted` and the 400 m window. Inside a spawned site,
[`apply_site_ranges`](../crates/pp-godot/src/world/landmarks/visibility.rs)
sets per-prop visibility from the same size formula.

- **Test overlap of the whole span.** `span_overlaps_path_keep_window`
  handles lap wrap. Testing only a run's ends and midpoint once removed the
  road under the rider.
- **Use authored distances where roads cross.** Every streamed piece carries
  its own course distance. Snapping to the nearest point attached tunnel
  pieces to the road overhead. Do not add a nearest-point lookup for
  streaming.
- **A missing model is retried.** A piece counts as loaded only after its
  mesh spawned. Marking a miss as done left bridges and tunnels absent.
- **Cap uncached model loads only where a retry exists.** That cap lives in
  `sync_closed_scenery_window`. Chunks and landmark sites load uncapped.
- **Each group streams on its own position.** Content spread along the
  course must not be tied to one point such as the start line. When
  placement depends on one shared random sequence, plan the whole course
  once in the bake and stream the planned groups one by one. For crowds,
  `plan_course_crowds` plans every group in the bake and each streams on
  its own `distance_m`.

### Corridor proxies

The far mesh leaves out every cell of the road corridor. A proxy fills each
of those cells while its detailed chunk is unloaded.

- Every closed course gets them. They are what keeps opposite shores and
  distant valleys solid.
- A proxy is normally a 32 m grid with skirts from `GroundPlan` heights
  (`build_corridor_proxy_mesh_from_chunk`). Chunks on or near the main road
  use an 8 m fitted grid from `bake_proxy_fits` and
  `build_fitted_corridor_proxy_mesh`; vertices that would sit above the road
  are lowered in one pass to 0.3 m below the ribbon (tunnels, galleries, and
  bridges skipped).
- They are built a few per frame after the backdrop. Building them all on
  the first frame froze the start of the ride.
- They share the terrain material and cast no shadows.
- A proxy hides when its chunk loads and returns when the chunk unloads.
- A proxy is never culled inside the haze. Its visibility range follows
  `distant_range(H)` from [`haze.rs`](../crates/pp-world/src/haze.rs).

### Endless Road

- The ride starts 512 m along the path so there is road behind the camera.
- Heavy jobs land on different frames. A field rebuild takes a frame to
  itself, and the replaced road mesh is freed on the next tick.
- The field is rebuilt only when the window nears its edge, with 768 m as a
  backstop. Loaded chunks are then remeshed one or two per frame.
- The road is rebuilt every 256 m and reaches past the lookahead.
- Terrain and road materials survive field and road rebuilds. Endless haze
  comes only from `endless_haze(view_distance_m)` (start capped at 600 m,
  end capped at 2,500 m, with a 420 m floor). `rebuild_field` does not
  rewrite haze; weather stays on registered materials.
- Its terrain chunks are still meshed on the main thread because the
  `Field` is replaced during the ride.

### Sightline table

Closed courses bake a [`SightlineTable`](../crates/pp-world/src/sightline.rs)
in `pp-world-mesh/src/sightline.rs` at the end of
`prepare_closed_world_continue`. It is stored on `PreparedClosedWorld`, does
not depend on View distance, and feeds `StreamSelector` rule 3. Authored
**trough** courses such as Fjord Shelf keep
[`SightlineTable::default()`](../crates/pp-world/src/sightline.rs) because
the whole landform stays resident.

- **Grid.** 16 m height samples over the course bounds plus 256 m.
  Corridor chunks read `GroundPlan` heights; outside samples use
  `Field::height`. Cells rise to the water table where it applies.
- **Viewpoints.** Every 128 m along the route, eye 3 m above the road.
- **Targets.** Midpoint of each 64 m road cell at 2 m; landmarks at 4 m and
  12 m (either height counts); bridges, non-cliff gallery and tunnel pieces,
  the start arch, and rivers every 64 m along the ribbon. Cliff crease
  rocks have no gallery target; cliff batches use `StreamTarget::RoadSpan`
  for that stretch.
- **Ray.** Terrain samples every 16 m along the horizontal ray, ignoring
  the first and last 32 m. Ground more than 1 m above the ray blocks it.
  Only terrain blocks; trees and buildings are ignored.
- **Limit.** 2,560 m horizontal distance.
- **Tunnels.** A viewpoint inside a rock tunnel unions the viewpoints
  outside its two portals. Road inside a tunnel is not a target.
- **Gap fill.** A hidden road cell between two visible neighbours counts as
  visible (`fill_road_gaps`).
- **Per viewpoint.** One bit per target and `reach_m`, the farthest visible
  target in meters.
- **Runtime.** `SightlineTable::visible(rider_m)` unions viewpoints from
  128 m behind to 256 m ahead of the rider.
- **Timings.** `BakeTimings.sightline_ms` records the bake stage;
  `PENGUIN_PASS_BAKE` prints it beside the other stage times.

## 5. Leaks and slow growth

These caused rides to slow down over about ten minutes until the game froze
or crashed.

- **Detach before freeing.** Streamed nodes call `remove_child` before
  `queue_free`. A dying node that keeps its name until the end of the frame
  makes Godot rename its replacement, and the replacement is then orphaned.
- **Replacing a named node:** rename and detach the old one first, keep the
  handle, and check `is_instance_valid` before freeing it. The Endless road
  leaked a mesh every 256 m this way.
- **Share shaders.** `load_world_shader` returns one cached shader per file.
  A caller that edits shader code makes its own copy, as
  `horizon_peak_material` does.
- **Declare uniforms in the shader file.** Road shaders declare `wetness`.
  Do not patch shader code at runtime.
- **Shared road materials.** Each world keeps one road material per surface
  kind and per main or branch priority (`RoadMaterials` in `upload.rs`).
  Endless `refresh_road` reuses those instances instead of building new ones.
- **Do not keep per-node lists that only grow.** Drop entries when the node
  unloads.

## 6. Per-frame work

The general rules: compute course-wide data when the course changes, push a
value to Godot only when it changed, run slow-changing work on a timer, and
give per-frame readers a narrow getter.

| System | Rule | Where |
| --- | --- | --- |
| HUD | One refresh per frame through `present_telemetry`. The spinner advances only while it is shown. | `hud/mod.rs` |
| W′ balance | `Session::w_prime_fraction` reads one number. `coach_snapshot` copies ride history and is for menus. | `session_play.rs` |
| Minimap | Route cached per course, drawn on its own layer, redrawn on visible movement. | `hud_minimap.rs` |
| Coach hairpins | Found again only when `Banners::sync` reports a change. | `game/present.rs` |
| Other riders | Tag text, opacity, and visibility are written on change. Meshes appear inside 350 m straight-line gap, hide beyond 380 m. Beyond 150 m the transform updates every frame; posing runs at 20 Hz. | `bots.rs` |
| World sound | Emitter positions refresh at 10 Hz. Crowd sites are cached on the crowd and banner revision counters. | `game/sound.rs` |
| Herds | Full rate within 45 m, 20 Hz to 115 m, stopped beyond. | `world/animals.rs` |
| Crowds | Full rate within 65 m, 20 Hz to 165 m, stopped beyond. | `world/crowds.rs` |
| Sky and fog | Skipped when unchanged. The environment is edited in place and the sky material swaps only when the sky mode changes. | `world/atmosphere.rs` |
| Sun, moon, cloud light | Written only on change. Cloud drift updates at 30 Hz. | `world/atmosphere.rs` |
| Road wetness and snow | Written on change to every material added through `register_weather_material`. A new material takes the current wetness and snow when it registers. | `world/atmosphere.rs` |
| Terrain haze colour | Written on change, once per shared material. | `world/atmosphere.rs` |
| Segment screenshots | Asynchronous GPU readback and PNG encoding on `pp-screenshot`. | `game/events.rs`, `game/screenshot.rs` |
| Records | Mid-ride saves go to the `pp-records-saver` thread. | `pp-session/src/play.rs` |

Most paths are under `crates/pp-godot/src/`.

- **Every cache has a reset.** `invalidate_mesh_shader_caches` clears the
  atmosphere caches when a course is configured. A new cache joins it.
- **Do not key a cache on a child count.** Replacing one node with another
  leaves the count unchanged. Either the code that creates the object
  registers it, or the owner keeps a revision counter that goes up on every
  add and removal.
- **Throttle by accumulating time** and passing the total on, so slowed
  animation keeps its speed.
- **Hiding a rider is visual only.** Bots, drafting, and results carry on.

## 7. Rendering

### Renderer

Desktop builds use Forward+ and mobile builds use Mobile. TAA is off by
default and the rider can turn it on. SSAO, SSR, volumetric fog, SDFGI, and
contact shadows stay off; see [godot-adoption.md](godot-adoption.md).
Occlusion culling is off because it measured slower
([world.md](world.md)).

### Shadows

**Rule.** Every solid object within 72 m of the rider casts a shadow. The
owner set this rule: things have shadows where the rider can see them, with
no exceptions by kind, size, or density. Trees, bushes, cacti, grass,
flowers, wheat, rocks of every size, props, people, animals, and riders are
all included. A new scatter kind or prop casts by default.

- The sun uses two shadow splits and a 4096 map. The map size stays, because
  thin shadows from grass, posts, and spokes need the resolution.
- 72 m is horizontal distance from the rider to the nearest edge of the
  object's bounds. It does not change with View distance. Shadowing all
  nearby trees once tripled frame time, which is why the guaranteed radius
  stays close to the rider.
- Membership refreshes after 12 m of travel. Each refresh selects everything
  within 84 m, so nothing inside 72 m is missed before the next refresh.
- If shadows cost too much, make each shadow cheaper. Never drop a kind of
  object and never shrink the radius without asking the owner.

| Content | Casts shadows |
| --- | --- |
| All scatter, including distant forest clumps that fall inside the radius | Within 72 m |
| Other riders, crowds, herds | Within 72 m |
| Props, posts, furniture, rails, and signs under 4 m tall | Within 72 m |
| The player's rider | Always, including in first person |
| Buildings, bridges, tunnels, galleries, cliff rocks, arches, and any prop 4 m or taller | Out to the theme `shadow_distance` |
| Detailed terrain chunks and the far terrain mesh | Out to the theme `shadow_distance` |

Large structures and terrain keep the longer range they have today. Their
shadows shape a street or a hillside from farther away, and a tunnel or
overhang outside 72 m can still shade the road ahead.

These are the only things that do not cast. Each one either is the ground,
or is light or air:

| Content | Why it does not cast |
| --- | --- |
| Road, trails, driveways, street paving | They lie on the ground and receive shadows. Casting would only speckle their own surface. |
| Water, including water under bridges | It is a surface that receives shadows. |
| Corridor proxies, distant road, horizon peaks, massifs, volcano | They are distant stand-ins. |
| Sky, sun, moon, stars, clouds, rainbow, rain, snow, spray, smoke | Light and atmosphere. |
| Rider boost effects and celebration effects | Light and camera-attached effects. |
| Ghost rider and fish pickups | Translucent, glowing holograms. |

Anything not in that list casts. `shadow_class(kind, height_m)` in
`pp-world/src/shadows.rs` owns the class table. Every world spawn site
goes through `pp-godot/src/world/shadows.rs` (`apply`, `apply_prop`,
`register_group`, `register_batch`) and never sets casting itself.
`NearShadowState` builds a scatter layer's near `MultiMesh` only while
that layer is in range and writes buffers only when membership changes.
A crowd or herd switches as one group. Other riders cast inside 84 m and
stop beyond 96 m (`Rider::set_casts_shadow`). The authored trough world on
Fjord Shelf keeps its own shadow settings for now.

### Models and scatter

- Scatter is one `MultiMesh` per layer, variant, and chunk, with a
  visibility range from the theme.
- Imported scatter and landmark models keep generated LODs. Procedural
  terrain, road, and rider meshes do not have them.
- Distant forest uses light clump models that overlap the fade of single
  trees, so hillsides stay wooded without a visible cutoff.
- Foliage is opaque geometry. Models share `mat_*.png` textures. Distant
  scenery relies on shape and colour and needs no detailed texture.
- Landmark props are recorded and flushed when the site is built. A model
  used four or more times in a site becomes one `MultiMesh` per 64 m cell.
  Cliff rocks, posts, and furniture are grouped in the bake per model and
  128 m of route and stream as one piece. Tunnel and gallery pieces and
  props with children stay single. Every batch goes through
  `spawn_batched_multimesh`, which also registers its shadows.

### Shaders

- When a shader fades an effect out with distance, the work behind that
  effect sits inside an `if` on the same fade. Multiplying by zero still
  costs the full price.
- An effect driven by a weather value, such as wetness or snow, is skipped
  when that value is zero.
- Texture reads inside a branch use `textureGrad` with derivatives taken
  before the branch, so mip selection stays correct at the boundary.
- Skipping work must not change the picture. An input that still contributes
  at distance stays.
- Distance guards use `> 0.005`; weather guards use `> 0.001`. Before you
  guard a read, check every use of that value: many terms keep partial
  strength at distance (asphalt normal map keeps 0.16 depth, asphalt
  `fine_grain` and `verge_grit` are unfaded, most stylized road normal maps
  and mortar lines keep some strength), and those stay outside the guard.
- `terrain.gdshader` skips its body once `far_t` reaches 1 and outputs
  `horizon_color`, keeping snow-driven roughness. Cloud shadows and distant
  canopy layers are guarded when their fade is zero.
- `road_asphalt.gdshader`, `road_stylized.gdshader`, trail shaders, and
  `street_paving.gdshader` guard only the detail and weather noise that
  actually fades out. Stamps, cracks, puddle noise, and snow noise sit
  behind the weather and distance thresholds above.

### Water

The owner chose depth-based water with refraction and shoreline foam. Keep
that look near the rider and save cost with distance
(`river_water.gdshader`).

| Effect | Limit |
| --- | --- |
| Fine ripples | Fade out by about 90 m |
| Refraction and its second depth read | Fade out by 155 m, shallow water only |
| Ripple normals, streaks, foam | Fade out by 420 m; foam only in the shallows |
| Scene depth read | Stops at 900 m |

- The screen texture is sampled without mipmaps (`filter_linear`).
- A flat water table uses a 128 m grid (`WATER_TABLE_CELL_M`). Wave detail
  comes from the shader, so a finer grid adds triangles and nothing else.
- A flat water table has no damp-bank decal. One decal across a whole basin
  was costly. Sloped rivers keep their small capped decals.

### Clouds

`volumetric_cloud.gdshader` covers much of the screen on every frame. It
marches 10 steps with two light samples, uses a cheaper density function
for light, and stops early once the cloud is opaque. Check frame time
before adding steps or octaves.

### Road surface

Banked asphalt is sampled every 0.25 m with camber limited to 0.5° per
metre (`BANKED_RIBBON_STEP_M`, `BANK_SLEW_RAD_PER_M`). That fixed jagged
joints the owner could see, so keep the smoothing. The bank profile is
cached per course. Any code that walks road vertices has to assume this
density on full-detail slices.

After the ribbon is built, `slice_road_runs` cuts each main-road run into
~128 m slices (a tail under 32 m joins the previous piece). Each slice keeps
its travel span and also gets `far_mesh`: a coarse indexed ribbon with 8 m
rings, outer edges dropped 1.5 m, reusing the slice UVs and shared road
material. All distant slices upload under `FarRoad` after the backdrop and
stay for the ride; `hide_far_slice` / `show_far_slice` swap against the
full-detail twin. Guard rails follow the same 128 m route grouping.

Closed-course road materials take terrain-matching haze through
`road_haze.gdshaderinc` (`set_haze_range` on `RoadMaterials`). Endless Road
and authored trough worlds leave `haze_start` at the default so
`apply_road_haze` is a no-op there.

## 8. Non-performance fixes from the same pass

These landed alongside the performance work and are easy to lose the same
way. Their own docs hold the detail.

- **Bluetooth connect retry.** After a BlueZ scan collision, one retry runs
  with discovery paused. It covers trainers, heart-rate straps, and Zwift
  controllers, and `ble_scan.rs` stays the only owner of scanning. See
  [bluetooth.md](bluetooth.md).
- **Clickable stepper arrows.** `◀` and `▶` respond to the mouse in
  Settings and on the shell screens. Hit testing is in
  `pp-view/src/stepper_pointer.rs`. See
  [menu_style_guide.md](menu_style_guide.md).

## 9. Measuring and reviewing

| Signal | What it tells you |
| --- | --- |
| `PENGUIN_PASS_READY_PARTS world=` | Full world build at startup |
| `PENGUIN_PASS_WORLD` | `ms=` is install only at startup; `bake_ms=` is the bake; `road_tris` counts real triangles |
| `PENGUIN_PASS_WORLD_LOAD` | `bake_ms` and `upload_ms` for a course switch. `upload_ms` is wall time across frames. |
| `PENGUIN_PASS_FRAME_MS` | Frame times from `godot/tests/shot.gd --bench --frames 240`. It has the same minimized-window limits as `./x course-shots` below. |
| `PENGUIN_PASS_TOUR_BENCH` / `PENGUIN_PASS_TOUR_STOP` | Frame time per tour stop, plus draw calls and GPU time for the course, from `tools/perf-bench.sh` |
| `PENGUIN_PASS_BAKE` | Time per bake stage |
| `PENGUIN_PASS_STREAM` | Worst streaming frame and loaded counts; printed every 10 s when streaming did work. `Game::debug_stream_stats` returns loaded counts, landmark ids, `far_road`, `sightline_landmarks`, `haze_h`, `haze_end`, and `shadow_missing` in tests |

`tools/perf-bench.sh [--views "512 1024"] [--frames N] [--out FILE] [course
...]` runs the course tour with vsync off against the installed debug
library. Save logs under `target/traces/perf/`. `./x course-shots` frame
times are not usable for comparison: a minimized Godot window sleeps about
6.9 ms per frame and presenting it can stall for hundreds of milliseconds,
so the benchmark draws each frame itself with
`RenderingServer.force_draw(false)`.

`tools/penguin-pass.sh` appends each run to
`~/.local/state/penguin-pass/play.log`. Compare against an earlier run of
the same course, build profile, and view distance. `./x` builds a debug
library unless `PROFILE=release` is set.

Frame times on one machine can drift by up to about 20% between sessions.
Compare builds back to back on the same day and alternate old and new
libraries.

Before handing over a change in this area:

- Compare load time on a long course such as Penguin Pass. Short courses
  hide costs that grow with length.
- Look at a long straight (`lonely_road`, `salt_basin`), across the water
  (`fjord_shelf`), and over switchbacks (`penguin_pass`), at the default
  and at the lowest View distance.
- Change View distance mid-ride in both directions.
- Ride or simulate long enough to cross many chunks, and on Endless Road
  several road and field rebuilds. Check that node counts level off.
- Look at shadows in a wheat field (`lonely_road`), dense undergrowth
  (`welcome_to_the_jungle`), and a village street.
- Confirm the caches and throttles in section 6 still exist in any file you
  rewrote.

## 10. Implementation plan

This is the full design for closing every gap between the code and the rules
above. Each step names the problem, the solution, where it goes, and how to
tell it is done. Names of new types and functions are proposals. Existing
names stay.

### How to run the plan

- Build the steps in order. Each step is its own change. Steps 11, 12, and
  13 are built separately but ship together, because cutting Lonely Road's
  single road run into pieces before sightline streaming exists would
  shorten the visible road.
- Record a run with `tools/perf-bench.sh` before a step and compare against
  it afterwards.
- Decisions live in Godot-free crates with unit tests: streaming choices in
  `pp-world`, mesh and sightline baking in `pp-world-mesh`, rider visibility
  in `pp-view`. `pp-godot` applies the result.
- Shader and haze appearance (steps 11, 13, and 14) and any shadow stand-in
  mesh (step 7) get a visual review on the model assigned to world visuals.
- When a step lands, move its lasting rules into sections 3 to 9, update
  [world-chunks.md](world-chunks.md) or [world.md](world.md) where they
  describe the old behaviour, and mark the step done in [section
  11](#11-status).
- Timing targets below are checked by measurement on the development
  machine. They are not assertions in unit tests.
- If a measurement misses its target, apply the fallback written in that
  step. If there is none or it also misses, stop and report the numbers to
  the owner.

### Step 1: Measure honestly

**Problem.** `road_tris` is estimated from centerline samples, which hid the
growth of the road mesh. `PENGUIN_PASS_WORLD ms=` at startup times only the
install. Nothing reports time per bake stage or the cost of streaming during
a ride.

**Solution.**

- Add `MeshData::triangle_count()` in `pp-world-mesh/src/types.rs`: index
  count divided by 3, or vertex count divided by 3 for unindexed meshes.
  Both `road_tris` sites (`upload.rs`, `loader.rs`) sum it over `road_runs`.
- Add a `BakeTimings` field to `PreparedClosedWorld`, filled in `bake.rs`
  with milliseconds for ground, backdrop, road, scenery, and scatter. Later
  steps add their own stage. Print it once per course as `PENGUIN_PASS_BAKE
  total_ms= ground_ms= road_ms= ...`.
- Keep `ms=` on the startup line and add the bake total beside it as
  `bake_ms=`. `PENGUIN_PASS_READY_PARTS world=` remains the full startup
  figure.
- `ClosedWorld` and `EndlessWorld` time their own `tick`. Every 10 s, and
  only when streaming did work, print `PENGUIN_PASS_STREAM worst_ms= avg_ms=
  chunks= scenery= landmarks= pending=`.
- Add `Game::debug_stream_stats`, returning the same counts plus the ids of
  loaded landmarks, for `godot/tests`.

**Baseline.** On one machine and one build profile, record load time and
`tools/perf-bench.sh` frame times for `penguin_pass`, `double_crossover`,
`lonely_road`, `fjord_shelf`, `harbour_crit`, and `welcome_to_the_jungle` at
View distance 512 and 1,024.

**Done when** a unit test covers `triangle_count` for both mesh layouts and
the new lines appear in the log.

### Step 2: Store course distances in the bake

**Problem.** `build_closed_scenery_meta` finds each piece's place on the
course by comparing vertices with every centerline sample. On Penguin Pass
that was estimated at about 10 s in a debug build, against under 2 s for the
bake. A piece near the lap seam can also come out spanning the whole lap.

**Solution.** Every builder records the distance it already knows.

| Type | New field | Source |
| --- | --- | --- |
| `PreparedRoadRun` | `travel_start_m`, `travel_end_m` | First and last `run_points` in `flush_road_run` and the trail loop in `road/runs.rs` |
| `PreparedRoadRun` for a branch | Same, both equal | `branch.at_m`, the junction |
| `PreparedPost`, `PreparedFurniture` | `distance_m` | The `distance` each loop in `furniture.rs` walks. Joint posts copy their neighbour's value. Branch furniture uses `branch.at_m`. |
| Guard rails | `travel_start_m`, `travel_end_m` on a new `PreparedGuardRail` | `RailPost` keeps its `distance`. `guard_rails` is a list of ~128 m pieces from `build_guard_rails_data`. |

- Field names match `PreparedBridge` and `PreparedGalleryPiece`.
- `build_closed_scenery_meta` only copies these fields. Delete
  `mesh_path_span`, `points_path_span`, `river_path_span`, and
  `nearest_center_distance`.
- Rivers stop using a route span. Each river loads once after the backdrop
  and stays for the ride. Courses have few rivers, and this keeps them
  continuous out of sight.
- Remove `PreparedHut` and its streaming path. The bake always sets it to
  `None`, and huts spawn as landmarks.

**Done when** tests show every run's span matches its samples, a run ending
at the lap seam keeps a short span, and building the scenery table for
Penguin Pass takes under 10 ms.

### Step 3: Bound the bank smoothing loop

**Problem.** `slew_limit_banks` in `road/ribbon.rs` alternates forward and
backward clamping. On some closed loops the two directions undo each other
at the seam and the loop runs once per sample. That cost about 6.5 s on
Double Crossover.

**Solution.**

1. Run the existing passes at most four times. Courses that settle within
   four passes keep exactly the profile they have today.
2. If the fourth pass still changed something, finish with an envelope pass
   over the current values:
   - Lower envelope: sweep forward and backward, setting each value to
     `min(value, neighbour + max_delta)`.
   - Upper envelope: the same sweeps with `max(value, neighbour -
     max_delta)`.
   - Result: the average of the two. Both envelopes obey the limit, so their
     average does too, and the error is shared between peaks and dips.
3. On a closed loop each sweep goes around twice, which carries any
   correction across the seam.

The cost is now fixed at a handful of sweeps whatever the course.

**Done when** the existing S-bend test passes unchanged, a new test with a
jump at the seam meets the 0.5° per metre limit everywhere including the
seam, and the bank profile for Double Crossover builds in about the same
time as for other courses of that length.

**After steps 2 and 3,** lower the `ready_budget_ms` in
`godot/tests/smoke.gd`. Measure `debug_ready_ms` three times in a debug
build on the Steam Deck and set the budget to twice the slowest run, rounded
up to the next 5 s and never above today's 30 s. The budget was instead
sized from GitHub Actions logs, because shared runners are the slowest place
the check runs. Startup there is estimated at 5 to 9 s after these fixes,
giving 20 s.

### Step 4: Stream each crowd on its own

**Problem.** The start crowd and every roadside climb crowd share one
`Crowds` node that is tied to the start line. A few hundred metres into the
lap they are all freed. Crowds also lost their reduced update rate when they
moved to rigged models.

**Solution.**

- Move the placement half of `spawn_course_crowds` into
  `pp-world-mesh/src/scenery/crowds.rs` as `plan_course_crowds`. It needs
  `drawn_terrain_y` and `zone_has_barrier_on_side`, which live in that
  crate. Keep the same random sequence and order so crowds stand where they
  do today.
- The result is a list of `PreparedCrowd` on `PreparedClosedWorld`: name,
  `distance_m`, origin, seed, and fan placements. Trail courses keep their
  crowds, as before.
- Split `ClosedSceneryTask::ArchCrowds` into `StartArch` and `Crowd(index)`.
  `Crowds` becomes a permanent parent, and each group loads and unloads on
  its own `distance_m`.
- Load the fan models once per world and keep the `FanMeshSet` on
  `ClosedWorld`.
- `reconcile_crowd_paving` runs whenever any crowd group appears. Replace
  `arch_crowds_loaded` with a `crowd_revision` counter on `ClosedWorld` that
  goes up on every crowd load and unload.
- `game/sound.rs` keys its emitter cache on `crowd_revision` and a matching
  counter on `Banners`, bumped when `Banners::sync` changes anything.
- Print `PENGUIN_PASS_CROWDS` once per course from the plan.
- Restore throttling in `CrowdGroup::process` with the same `lod_accum_s`
  pattern `PastureHerd` uses: every frame within 65 m
  (`RIDER_AWARENESS_DISTANCE_M`), 20 Hz out to 165 m, stopped beyond. This
  covers village, street, and finish arch crowds too.

**Done when** a unit test shows the plan is repeatable and respects spacing,
and a smoke check that seeks to a climb crowd far from the start finds that
group loaded.

### Step 5: Keep haze and weather across rebuilds

**Problem.** Endless Road resets haze to fixed values on every field
rebuild. A rebuilt road can lose its wetness because `update_road` watches
the child count. The generated horizon copies the shortened haze.

**Solution.**

- **Endless haze.** Move the formula in
  `EndlessWorld::apply_live_view_distance` into one function,
  `endless_haze(view_distance_m)`. `rebuild_field` stops writing haze, since
  the material survives the rebuild and the values depend only on View
  distance. `loader.rs` and `from_prepared` call the same function.
- **Weather registry.** Widen the street paving registry in `atmosphere.rs`
  into one registry for every material that takes weather.
  `register_weather_material(material, takes_wetness)` applies the current
  wetness and snow at once and remembers the material. Road runs,
  `add_road`, `add_trail`, and street paving all register. Trails take snow
  only, as today.
- `update_road` then writes to the registry only when the values change.
  Delete the walk over child nodes and `last_road_parent_children`. Freed
  materials drop out as they do now.
- **Shared road materials.** `ClosedWorld` keeps one material per road kind
  and per main or branch priority, created on first use. `refresh_road` on
  Endless Road reuses its material.
- **Horizon haze.** `horizon_peak_material` takes the field's haze radius
  and sets `haze_start` to `0.45 ×` and `haze_end` to `0.80 ×` that radius,
  the world's own range. It still copies colours and snow. Both callers
  (`upload_closed_backdrop`, `loader.rs`) pass the radius. A shared helper
  computes the pair for `terrain_shader_material` too.

**Done when** unit tests cover `endless_haze`, and a check in rain on
Endless Road confirms a road rebuilt after 256 m has the same `wetness` and
the same haze as before.

### Step 6: Show other riders by straight-line distance

**Problem.** `bots.rs` hides riders more than 350 m away along the route,
which removes riders on the next switchback.

**Solution.**

- Add `rider_visible(gap_m, was_visible)` to `pp-view/src/extras.rs`. A
  hidden rider appears inside 350 m and a visible one hides beyond 380 m, so
  a rider on the boundary does not flicker.
- `gap_m` is the 3D distance between the two course positions. Compute the
  player's position once per frame and pass it in.
- Beyond 150 m, pose a rider at 20 Hz using accumulated time. Name tags keep
  their current fade.

**Done when** unit tests cover the thresholds and a rider 600 m along the
route but 80 m away in space is shown.

### Step 7: Give everything near the rider a shadow

**Problem.** `layer_casts_near_scatter_shadows` admits only trees and larger
rocks. Every chunk also carries an empty near `MultiMesh`, and transforms
are read and written one call at a time.

**Solution.** One owner for the rule, in a new
`pp-godot/src/world/shadows.rs`.

- `ShadowClass` has three values: `Near` (72 m), `Large` (theme range), and
  `Never`. `shadow_class(kind, height_m)` in `pp-world` implements the
  tables in [section 7](#shadows). Every spawn site asks it. Spawn code for
  world content goes through this module and does not choose a shadow
  setting itself.
- `NearTreeShadowState` grows into `NearShadowState` and handles scatter,
  single props, and moving groups. The 72 m radius, 84 m selection, and 12 m
  refresh are constants in `pp-world`.

Scatter:

- Delete `layer_casts_near_scatter_shadows`. Every layer takes part.
- `spawn_chunk` creates only the far `MultiMesh`. The chunk upload returns
  each layer's transforms with the node, so nothing is read back from Godot.
  The near `MultiMesh` is created the first time the chunk comes within
  range and freed when it leaves.
- Write transforms with one `set_buffer` call per `MultiMesh`. Skip the
  write when membership did not change.
- The near `MultiMesh` gets the same visibility range as its far twin.

Props, crowds, and herds:

- On spawn, a `Near` object registers its node and bounds. On each refresh
  its shadow setting is written only if it changed. Unloading unregisters
  it.
- A crowd or herd registers as one group and switches all its figures
  together.
- A batch from step 9 uses the same near and far pair as scatter.

Riders:

- Add `Rider::set_casts_shadow(bool)`. `bots.rs` turns it on inside 84 m and
  off beyond 96 m. The setting survives kit and model swaps and never
  enables shadows on the ghost or on boost effects.

Corrections: turn casting off for `Volcano` and `BridgeWater`.

**Budget.** Average frame time on the baseline courses may rise by at most
10% over the step before. If it rises more, apply these in order and measure
after each:

1. For layers denser than 200 per hectare, attach a simplified shadow-only
   mesh with `ArrayMesh.set_shadow_mesh`, built from the coarsest generated
   LOD.
2. If that is not enough for a layer, give it a purpose-made stand-in of at
   most 24 triangles with the same outline. Every instance still casts.

**Done when** unit tests cover the class table and show that an object 72 m
away is always selected between refreshes, and `debug_stream_stats` reports
zero non-casting solid objects inside 72 m on the baseline courses.

### Step 8: Build chunks on worker threads

**Problem.** Each streamed terrain chunk is meshed and its scatter planned
inside the frame. The worst chunk measured about 50 ms.

**Solution.** A `ChunkBaker` in `pp-world-mesh` owns the background work for
closed courses.

- `ClosedWorld` holds `Arc<PreparedClosedWorld>` so workers can read it.
  Remove the always-empty `chunks` field.
- `ChunkBaker` starts two threads named `pp-chunk-bake`. A job is a chunk
  coordinate. The result is the `PreparedChunkMesh` and its scatter from the
  existing `terrain_chunk_at` and `scatter_chunks_at`.
- Loads from the planner enter a queue in planner order. At most four jobs
  are in flight.
- Each frame the main thread collects finished results without waiting and
  uploads them nearest first: at most two, stopping after 3 ms.
  `upload_closed_coord` is split so it can take ready data.
- The proxy stays visible until the detailed chunk is uploaded.
- An unload for a queued or running chunk cancels it, and a late result is
  dropped. Every planner load therefore ends as a chunk or a cancellation.
- Dropping `ClosedWorld` closes the queue without joining on the frame
  thread. Workers exit after their current job.
- `flush_window` and the startup disk build on the calling thread as before.
- Endless Road keeps its current path. Its field is replaced during the ride
  and would need its own design. Revisit it only if `PENGUIN_PASS_STREAM`
  shows the same stalls there.

**Done when** unit tests cover ordering, cancellation, and shutdown, worker
output equals inline output, and the worst `ClosedWorld::tick` during a ride
on Penguin Pass is under 8 ms in a release build.

### Step 9: Batch repeated models

**Problem.** Every fence tile, wheat tuft, and cliff rock is its own node.
The earlier Fjord Shelf alone placed over two thousand cliff rocks, each
streamed separately.

**Solution.**

- **Landmarks.** `LandmarkPlacer` records each prop's mesh and transform and
  adds no node yet. When `spawn_one` finishes, props that share a mesh four
  or more times become one `MultiMeshInstance3D` per 64 m cell. The rest
  spawn as single nodes. Props with children, such as the waterfall with its
  spray, stay single. `spawn_street_prop` goes through the same path.
- **Cliff rocks.** Mark pieces from `plan_cliff_crease_placements` with
  `is_cliff` on `PreparedGalleryPiece`. Group them by model and 128 m of
  route into one streaming task and one `MultiMesh` per model. Tunnel and
  gallery pieces stay single because they carry lanterns.
- **Roadside furniture and posts** use the same grouping.
- One helper in `scenery.rs` writes every `MultiMesh` buffer.

**Done when** a test of the grouping function shows no instance lost or
moved, and loaded node counts and frame time on `double_crossover` and
`millbrook_crossing` are no worse than before. Fjord Shelf no longer places
cliff rocks; it is an authored trough.

### Step 10: Bake the sightline table

**Problem.** Nothing in the engine knows what the rider can see.

**Solution.** `SightlineTable`, stored and queried in
`pp-world/src/sightline.rs` and baked in `pp-world-mesh/src/sightline.rs` at
the end of `prepare_closed_world_continue`. It is stored on
`PreparedClosedWorld` and does not depend on View distance.

| Input | Value |
| --- | --- |
| Height grid | 16 m cells over the course bounds plus 256 m. Inside the corridor, read `GroundPlan` heights. Outside, sample `Field::height`. Raise cells to the water table. |
| Viewpoints | Every 128 m along the route, eye 3 m above the road |
| Road targets | The midpoint of each 64 m cell of route, 2 m above the road |
| Landmark targets | 4 m and 12 m above the site origin. Either one visible counts. |
| Other targets | Bridges, tunnel portals, gallery pieces, the start arch, and each river every 64 m |
| Ray | Steps of 16 m, ignoring the first and last 32 m. Blocked when ground is more than 1 m above the ray. |
| Limit | 2,560 m |

- Only terrain blocks a ray. Trees and buildings are ignored, so a doubtful
  case loads.
- A viewpoint inside a rock tunnel takes the union of the viewpoints outside
  its two portals. Road inside a tunnel is not a target.
- Fill single-cell gaps: a hidden road cell between two visible ones counts
  as visible.
- For each viewpoint store one bit per target and `reach_m`, the distance to
  the farthest visible target.
- Run viewpoints in parallel with rayon and check for cancellation between
  them.
- At run time, `SightlineTable::visible(rider_m)` is the union of the
  viewpoints from 128 m behind to 256 m ahead. Content is ready before the
  rider arrives and does not flicker between viewpoints. The same lookup
  works in reverse.

A trial of this method on every built-in course took under 0.2 s per course
on one core.

**Done when** these tests pass in `pp-world-mesh`:

- On flat ground every target in range is visible, and a ridge between hides
  it.
- On `lonely_road` and `salt_basin`, from the start of the longest straight,
  the road is visible for at least 1,200 m ahead.
- On `harbour_crit`, viewpoint 0 at the start sees `harbour_warehouse`
  across the harbour water.
- On `penguin_pass`, terrain hides a nearby road cell from the start.
- Fjord Shelf is an authored trough and keeps an empty sightline table.
- The bake adds under 300 ms on Penguin Pass.

### Step 11: Split long meshes and add distant road

**Problem.** One road run can be the whole lap and all guard rails are one
mesh, so each uploads in a single step and cannot be streamed finely.
Full-detail road is too heavy to draw for kilometres, and the 32 m proxy
buries much of the road on steep courses.

**Solution.**

Fixed-length pieces:

- Build each road run whole, then slice the finished `MeshData` at the ring
  nearest every 128 m. Slicing after the build keeps normals, UVs, and
  gutter colours continuous, so no seam shows. A tail under 32 m joins the
  piece before it.
- Each slice is a `PreparedRoadRun` with its own span and index. The first
  keeps the name `Road`. Branch roads stay whole.
- Guard rails are emitted into one mesh per 128 m of route. The reflector
  rhythm keeps counting across pieces, and a beam belongs to the piece of
  its second post.

Distant road:

- Each main-road slice also gets `far_mesh`: an indexed ribbon with a ring
  every 8 m, taken from the same centerline and bank, at true road height.
  Its cross-section has the two carriageway edges and two outer edges
  dropped 1.5 m, which hides any gap to the ground.
- It reuses the slice's UVs and the shared road material, so colour and
  markings line up.
- All distant slices upload a few per frame after the backdrop and stay for
  the ride under one `FarRoad` parent. A slice is hidden while its
  full-detail twin is loaded. The whole lap costs a few tens of thousands of
  triangles, so the road is complete in every direction with no selection
  logic.
- The road and trail shaders gain the terrain's `haze_start`, `haze_end`,
  and `horizon_color`, applied the same way, so distant road fades with the
  ground.

Ground under distant road:

- A proxy chunk crossed by road, or within 8 m of it, uses an 8 m grid. In a
  trial on Fjord Shelf the 32 m grid sat about 12 m above the road at the
  90th percentile, and the 8 m grid stayed just below it. Other chunks keep
  32 m, and the existing skirts cover the joins.
- Where the 8 m surface still rises above the road, lower the vertices of
  that cell until the surface is 0.3 m below it. Skip road inside tunnels
  and galleries. Vertices on a shared chunk edge get the same value on both
  sides.
- Bake these fitted heights with the rest of the course.

**Done when** concatenating the slices reproduces the original vertices
exactly, no main-road slice exceeds 170 m, and on every built-in course the
proxy surface is below the road at 99% of samples outside tunnels,
galleries, and bridges.

### Step 12: Stream by sightline

**Problem.** Scenery and landmarks load only by distance along the route.

**Solution.** One selector in `pp-world/src/stream_select.rs` replaces the
separate keep-window tests. Each streamable item is described once in
`stream_items.rs` by its route span, world bounds, reach, and sightline
target.

An item is wanted when any of these holds:

1. Its span overlaps the route keep window, as today.
2. It is within `min(D, reach)` of the rider in a straight line.
3. It is visible in the sightline table and within its reach.

| Item | Reach | Beyond the keep window |
| --- | --- | --- |
| Full-detail road | 512 m | Rules 1 and 2 only. Road shader detail has faded out well before 512 m, and distant road covers the rest. |
| Bridges, tunnels, galleries, start arch | 2,560 m | All three rules |
| Landmark sites | 2,560 m | All three rules. The route test uses the span from `reveal_m` to `distance_m`. |
| Cliff rock batches, furniture, posts, rails | 300 × largest model dimension, 300 to 2,560 m | All three rules |
| Crowds | 300 m | Rules 1 and 2 |

Segment arches and roadside signs under `Banners` already stay for the whole
ride and are left alone. An item without its own target, such as a batch of
posts, uses the road target for its stretch of route.

- Every landmark site gets the full reach, so no hero can be misjudged from
  its kit data. Inside a site, each prop or batch gets a Godot visibility
  range from the same size formula. Buildings stay and benches, fences, and
  crops drop out. Crowds and herds inside a site hide beyond 300 m.
- Model sizes come from the manifest bounds the `Catalog` already holds.
  `pp-godot` fills in item reach when it builds the item list.
- Recompute the wanted set after 16 m of travel or a change of View
  distance. Other frames only drain the queues.
- Load order: items in the keep window within 400 m first, then the existing
  category order, nearest in space first within a category.
- For an item already loaded, add the 64 m unload margin to each distance
  test. Unload it once it has been unwanted for 2 s.
- When a full-detail road slice replaces its distant twin, swap both in the
  same frame.
- The startup disk uses rule 1 only, with its own 400 m window. Everything
  else streams in after the world appears.
- `flush_window` lifts the per-frame limits and returns when the queues are
  empty.
- Terrain chunks and their scatter keep following `D`. Past that, the proxy
  and the terrain shader's distant canopy colour carry the hillside.

**Done when:**

- Selector unit tests cover each rule, the margin, and lap wrap.
- At View distance 512 on `harbour_crit`, `debug_stream_stats` shows
  `harbour_warehouse` and `town_church` loaded from the start.
- Average frame time at 512 on `double_crossover` and `harbour_crit` stays
  below today's
  average at 1,024. If not, halve the reach of props inside landmark sites
  that are loaded only by rule 3, keeping props 8 m and larger at full
  reach.

### Step 13: Open haze for long views

**Problem.** At low View distance the haze hides views the course was built
around, and proxies end just behind it.

**Solution.** Put the formulas in one function in `pp-world`, used by
`ClosedWorld`.

- `R` is the largest `reach_m` among the active viewpoints.
- `H = max(D, R)`.
- `haze_end = max(420, min(1.4 × H, 0.8 × haze_radius))` and `haze_start =
  min(0.56 × haze_end, 0.78 × H)`. These are today's formulas with `H` in
  place of `D`, so an enclosed stretch looks as it does now. When `R` sets
  `H`, the far haze at distance `R` is under a third.
- Ease the applied `H` toward its target at 300 m per second. `flush_window`
  jumps straight to it. Write the uniforms only when `H` has moved at least
  8 m.
- Proxy and distant road range is `max(1.45 × H, 768) + 256`, with no fade.
  The extra 256 m covers the chunk's own size, so nothing is culled before
  the haze is complete. To avoid touching every node while easing, set the
  range for the larger of the current and target `H` once per target change.

On open courses such as Salt Basin and Fjord Shelf, `R` is near the limit
for most of the lap, so haze there will look much the same at every setting.
That is intended. View distance still controls detailed terrain, scatter,
and full-detail road.

**Done when** unit tests pin the formulas and show the proxy range always
exceeds `haze_end`, and shots at 512 from the step 10 viewpoints show the
far shore and the end of the straight clearly.

### Step 14: Skip shader work that has faded out

**Problem.** The road shaders compute detail and then multiply it by a fade
of zero. Parts of the terrain shader do the same.

**Solution.** Apply the shader rules in [section 7](#shaders).

- `road_asphalt.gdshader` and `road_stylized.gdshader`: guard normal map
  reads, fine grain, and grit behind `near_detail > 0.005`, and stamps and
  cracks behind `mid_detail > 0.005`. Guard puddle noise behind `wetness >
  0.001` and snow noise behind `snow_cover > 0.001`. Terms that keep some
  strength at distance, such as mortar lines, stay.
- `terrain.gdshader`: compute `cloud_fade` first and skip both cloud noise
  reads when it is zero. Skip the body of the shader and output
  `horizon_color` once `far_t` has reached 1, keeping the same roughness.
  Guard the remaining ungated terms that are scaled only by `near_detail` or
  `mid_detail`.
- Apply the same pass to the trail shaders and `street_paving.gdshader`.
- Before editing, capture fixed shots. After editing, compare the same shots
  at the same time of day.

**Done when** the compared shots show no visible difference and frame time
on `lonely_road` and `double_crossover` is equal or lower. Revert any single
guard that measures slower.

### Ideas considered and rejected

| Idea | Reason |
| --- | --- |
| A fixed minimum lookahead for every course | Tried at 1,280 m. It made the setting feel dead and still missed sideways views. |
| Author-placed markers that pin areas in memory | Every course would need upkeep, and generated and custom courses would miss out. |
| Loading full-detail terrain along sightlines | Several kilometres of extra chunks. Fitted proxies and distant road give the same view for far less. |
| Draping distant road over the 32 m proxy | The road would climb and drop by metres on steep ground and miss its bridges. |
| Turning off shadows on small props near the rider | Against the owner's shadow rule. |
| A smaller shadow map | Thin nearby shadows would break up. |
| A cap on the number of visible landmarks | It would drop landmarks from designed views. Cheaper distant props do that job. |

## 11. Status

| Step | Change | Status |
| --- | --- | --- |
| 1 | Measure honestly | Done |
| 2 | Store course distances in the bake | Done |
| 3 | Bound the bank smoothing loop | Done |
| 4 | Stream each crowd on its own | Done |
| 5 | Keep haze and weather across rebuilds | Done |
| 6 | Show other riders by straight-line distance | Done |
| 7 | Give everything near the rider a shadow | Done |
| 8 | Build chunks on worker threads | Done |
| 9 | Batch repeated models | Done |
| 10 | Bake the sightline table | Done |
| 11 | Split long meshes and add distant road | Done |
| 12 | Stream by sightline | Done |
| 13 | Open haze for long views | Done |
| 14 | Skip shader work that has faded out | Done |

### Measured results

Debug build on a Ryzen AI 9 HX 470 desktop, View distance 1,024. Startup
time (`PENGUIN_PASS_READY_MS`) before and after steps 2 and 3. The
`fjord_shelf` rows in this section predate its trough rebuild:

| Course | Before | After |
| --- | ---: | ---: |
| `penguin_pass` | 13.0 s | 2.8 s |
| `double_crossover` | 19.2 s | 2.2 s |
| `lonely_road` | 13.4 s | 2.4 s |
| `fjord_shelf` | 10.1 s | 2.7 s |
| `harbour_crit` | 2.2 s | 1.3 s |
| `welcome_to_the_jungle` | 7.1 s | 2.0 s |

The first baseline's frame times were taken before the benchmark drew frames
properly, so the run after step 3 is the frame-time reference for later steps.

Shadows for everything near the rider (step 7), average frame time in ms,
measured back to back:

| Course | Before | After |
| --- | ---: | ---: |
| `penguin_pass` | 10.1 | 10.7 |
| `lonely_road` | 7.5 | 7.4 |
| `welcome_to_the_jungle` | 13.6 | 14.0 |
| `harbour_crit` | 11.1 | 11.5 |
| `millbrook_crossing` | 11.1 | 11.0 |

Every course stayed inside the 10% budget, so neither fallback was needed.

Background chunk baking (step 8), release build, 3 km ride on Penguin Pass:
uploading a chunk takes about 0.2 ms on the frame thread, and most 10 s
windows peak near 3–4 ms. Occasional ticks of 12–14 ms remain, from
spawning roadside scenery and landmark sites.

Batching repeated models (step 9) removed up to about 800 nodes at one stop
on `double_crossover` and fewer elsewhere. Frame time was unchanged within
1%.

Sightline table bake (step 10) takes about 12 ms on Penguin Pass in a
release build.

Steps 11–13 together add roughly 0.1 s to the bake on long courses in a
debug build (road slicing and distant road about 50–70 ms, fitted proxies
about 15 ms). The distant road for all of Penguin Pass is about 12,000
triangles. Fitted proxies sit below the road at more than 99.8% of samples
on every built-in course.

At View distance 512 from the start of `harbour_crit`, 18 of 31 loaded
landmark sites come from sightlines, including `harbour_warehouse` at about
1,360 m and `town_church` at about 2,400 m.

Sightline streaming and open haze (steps 11–13), average frame time in ms:

| Course | Before at 512 | Before at 1,024 | After at 512 | After at 1,024 |
| --- | ---: | ---: | ---: | ---: |
| `harbour_crit` | 8.7 | 10.8 | 10.9 | 11.1 |
| `double_crossover` | 7.7 | 8.8 | 6.3 | 7.5 |
| `lonely_road` | 6.6 | 7.1 | 5.2 | 5.6 |
| `penguin_pass` | 9.5 | 9.7 | 9.0 | 10.1 |

The drops on `double_crossover` and `lonely_road` are mostly machine drift.
The first `harbour_crit` run was borderline, so it was repeated three times
alternating builds with 240 frames per stop: 10.5 ms after at 512 against
11.2 ms before at 1,024. The target was met and the fallback was not needed.
At 512 on `harbour_crit` draw calls rose from about 810 to about 1,170
because much more of the harbour is now drawn.

Shader guards (step 14): swapping old and new shaders on the same frame
across every biome that uses these shaders, with rain and snow on some, changed no pixel by more than
3 of 255. Mean GPU time in ms, alternating in one run: `lonely_road` 3.92
to 3.90, `double_crossover` 5.20 to 5.16, `penguin_pass` 4.11 to 4.04. No
shader measured slower on its own. The saving is small because the terrain
shader already guarded most of its detail and much road detail stays partly
visible at distance.
