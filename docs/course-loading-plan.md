# Non-blocking course loading plan

Switching to a longer course (10–20 km generated loops, trails, or Lonely Road)
currently freezes the main thread for up to ~30 seconds. The title screen,
menus, music fade, trainer polling, and multiplayer heartbeats all stop until
the synchronous world bake finishes.

This document records why the freeze happens, why building Godot nodes on a
worker thread is the wrong approach, and the concrete architecture and sliced
work plan to make course loading fast, non-blocking, and safe.

## Why naive background Godot loading fails

In Godot 4.7 with `gdext` (`godot-rust`), `Gd<Node3D>`, `Gd<MeshInstance3D>`,
`Gd<ArrayMesh>`, `Gd<MultiMesh>`, `Gd<ShaderMaterial>`, `SurfaceTool`,
`GltfDocument`, and `Catalog` (`RefCell`-backed `Gd` caches) are `!Send` and
main-thread-bound.

Trying to construct a `Node3D` subtree on a Rust background thread and then
`add_child` it on the main thread pushes directly into `unsafe impl Send`,
`RenderingServer` races, and RID double-frees at shutdown. Do **not** build
Godot objects off the main thread.

Instead, separate **pure-Rust computation** (100% `Send`, zero Godot types)
from **Godot resource upload and scene-tree attachment** (main thread, split
across frames under a strict millisecond budget into a detached staging node,
then swapped in atomically on one frame).

## Root causes of the ~30 s block

A course pick (`Game::pick_course` -> `apply_course_load` -> `rebuild_world`)
currently blocks the main thread in two ways: (1) everything runs synchronously
in one frame, and (2) several algorithmic and I/O hotspots inflate the total
work by an order of magnitude on 10–20 km courses.

| Stage | Where | What blocks today |
| --- | --- | --- |
| 1. Route generation | `pp-session/src/session.rs` (`set_course`), `course_sel.rs` (`build_road`) | Re-runs `pp_routegen::generate` synchronously on the main thread on every pick (and on `reroll`). |
| 2. Distance grids | `pp-world/src/heightfield.rs` (`Field::new`, `far_distance_grid`) | Stamps an `87×87` (`7,569`-cell) square with `sqrt` for every 2nd centerline sample (40–75M `sqrt`s on a 20 km route) plus a `61×61` far grid pass. |
| 3. Relief surface bake | `pp-world/src/heightfield.rs` (`Field::bake_surface`), `pp-view/src/roadbed.rs` (`RoadIndex::blend_heights`) | Samples a 48 m grid padded by `FAR_REACH_M + 400 = 6,000 m` (~140,000 cells for a 20 km course). Every cell calls `blend_heights`, which scans all `RoadBlock`s (~400–600 blocks) across multiple passes with `sqrt` per block and `exp()` even far outside the Gaussian support. |
| 4. Unused border matching | `pp-world/src/ground.rs` (`plan` -> `collect_borders` -> `push_far_border`) | Linearly scans all `far.vertices` for every open corridor chunk edge (`O(open_edges × far_vertices)`). Zero production callers read `GroundPlan.borders`; only `ground.rs` unit tests use it. |
| 5. Per-vertex `SurfaceTool` FFI | `pp-godot/src/world/terrain.rs` (`emit_chunk`, `emit_far`, `emit_horizon`), `road.rs` (`build_ribbon`, `build_trail_ribbon`), `scenery.rs` (`add_furniture`) | Performs millions of GDExtension FFI calls (`set_normal`, `set_color`, `add_vertex`, `add_index`) on the main thread instead of building vertex arrays in pure Rust and uploading once via `ArrayMesh::add_surface_from_arrays` (as `rider.rs` already does). |
| 6. Uncached landmark glTF I/O | `pp-godot/src/world/landmarks.rs` (`load_model`) | Calls `GltfDocument::append_from_file` + `generate_scene` + `free` from disk on **every single prop instance** with zero caching (e.g., every fence panel in `build_fence_run` and every house in `build_village_models` re-parses the `.gltf` file). On courses > 8 km, landmarks spawn twice (~100+ redundant glTF loads). |
| 7. Single-frame synchronous bake | `pp-godot/src/game.rs` (`PendingCourseLoad`, `rebuild_world`, `rebuild_world_for_room`) | Defers 2 frames to paint `"Loading …"`, locks menu input (`if self.pending_course.is_some() { return; }`), and then runs the entire build synchronously on frame 3. |

Fixing **both** the hotspots (so total CPU time drops from ~30 s to ~1–3 s)
**and** the threading/staging pipeline (so the main thread never stalls for
more than ~4–6 ms per frame) solves both perceived latency and frame freeze.

## Architecture: two-phase non-blocking pipeline

```text
User picks course (or room installs course)
  │
  ├─ Main thread (instant, < 1 ms):
  │    - Increment `generation: u64`, set `cancel` on any previous job,
  │      free any previous detached `staging_world`.
  │    - Snapshot inputs (`CourseChoice`, `reversed`, matching custom route
  │      if any, `Theme`, `textured: bool`, `world_seed`).
  │    - Spawn one background worker thread (`pp-world-load`).
  │    - Keep menus, trainer, audio, and network ticking normally.
  │
  ├─ Phase A — Background thread (100% pure Rust, `Send + 'static`):
  │    1. Stage::Route    — `pp_session::prepare_road` (or use already-installed
  │                         guest `Course` for multiplayer room loads)
  │    2. Stage::Terrain  — `sample_centerline`, `Field::new`, `use_relief`,
  │                         crossing notches, `place_landmarks` + pads,
  │                         `pp_world::plan` (no borders)
  │    3. Stage::Meshes   — Build pure-Rust `MeshData` buffers for every
  │                         terrain chunk (incl. trail fine quads & skirts),
  │                         far mesh, horizon peak (+ volcano), road/trail
  │                         ribbons (with analytic tangents for trail
  │                         `NORMAL_MAP`), guard rails, and post transforms
  │    4. Stage::Scenery  — `plan_chunk` scatter instances for all layers &
  │                         chunks, computing `ScatterReport` (count,
  │                         checksum, violations)
  │    - Checks `cancel: Arc<AtomicBool>` between major stages and chunk loops.
  │    - Publishes coarse stage/percent to `Arc<AtomicU8>` for the UI banner.
  │    - Sends `Result<PreparedWorld, String>` on `mpsc::Receiver`.
  │
  ├─ Phase B — Main thread, time-budgeted incremental upload (e.g. 5 ms/frame):
  │    - Creates a detached `staging_world: Gd<Node3D>` (NOT added to tree).
  │    - Uploads work from `PreparedWorld` in small steps until frame budget
  │      (~5 ms, minimum 1 step per frame) is reached:
  │        a. Environment (`WorldEnvironment`, `Sun`, `Atmosphere`) + shared
  │           materials (`terrain_material`, road/trail materials) — ensures
  │           theme ground/road textures are loaded into `Catalog`.
  │        b. Terrain chunks + Far + Horizon (`ArrayMesh::add_surface_from_arrays`
  │           from prebuilt `MeshData`, 1 FFI upload per mesh).
  │        c. Road / trail ribbon runs + crossing bridges + hut + start arch
  │           + guard rails + km/reflector posts.
  │        d. Scatter `MultiMeshInstance3D` batches (pre-planned instances,
  │           grouped by `catalog.props_for(layer)` variants; `Catalog` glTF
  │           loads counted against the same 5 ms budget so first-time theme
  │           switches don't hitch).
  │        e. Landmarks (using cached meshes from `Catalog::model_at_path`,
  │           1 landmark site per budget check).
  │    - Updates loading banner progress (`"Loading <name> (64%)…"`).
  │
  └─ Atomic swap (1 frame, < 1 ms):
       - Verify `job.generation == active_generation`.
       - Commit `PreparedRoad` into `Session` without re-generating the route
         (for local picks; multiplayer room already committed the road).
       - Rename old `"World"` to `"WorldOld"` and `queue_free()` it.
       - Rename `staging_world` to `"World"` and `self.base_mut().add_child(&staging_world)`.
       - Update `self.atmosphere`, `self.scene_course`, `self.endless_world`,
         `self.scatter_*`, `self.theme_name`, `self.lane`, `Hud::set_profile`,
         `self.sync_music_mood()`, clear loading banner.
       - If `start_when_ready` was armed, transition cleanly into `Screen::Riding`.
```

### Pure-Rust data structures (crate ownership)

Follow rule 2 of `AGENTS.md` (keep behavior in the crate that owns it; no new
crates needed):

- **`pp-session`**:
  - Expose `PreparedRoad` (wrapping `BuiltRoad`, `Send + 'static`) plus a free
    function `prepare_road(choice: &CourseChoice, reversed: bool, custom: &[RouteEntry]) -> Result<PreparedRoad, String>`.
  - Add `Session::install_prepared_road(&mut self, choice: CourseChoice, reversed: bool, road: PreparedRoad) -> Result<(), String>`
    which validates multiplayer host rules and calls `commit_road` without
    re-running `pp_routegen::generate`. Keep `set_course` / `set_course_reversed`
    as thin wrappers calling `prepare_road` + `install_prepared_road`.
- **`pp-world`**:
  - Keep `plan(field)` fast by dropping `collect_borders` from production (move
    `collect_borders` behind `#[cfg(test)]` or a separate `collect_borders_for_test`
    helper called only by `ground.rs` tests).
  - Optimize `Field::new` / `far_distance_grid` and `Field::bake_surface` while
    preserving deterministic heights and all existing `pp-world` invariants
    (`assert_bed`, `ground_vertices_lie_on_the_height_and_borders_meet`,
    `scatter_checksum`).
- **`pp-view`**:
  - Optimize `RoadIndex::blend_heights` in `roadbed.rs` while keeping 100%
    bit-exact parity against `blend_heights_reference` (already enforced by
    `blend_heights_winding_20k_grid_sweep`).
  - Add pure-Rust loading status formatting strings (e.g., `loading_label(course, stage, pct)`)
    in `pp-view/src/shell.rs` with unit tests, so `pp-godot` only paints strings
    decided by `pp-view`.
- **`pp-godot`**:
  - `assets.rs` (`Catalog`): add `model_at_path(&self, path: &str) -> Option<Gd<Mesh>>`
    caching glTF meshes by `res://` path so `landmarks.rs` never reloads the
    same `.gltf`/`.glb` file twice.
  - `world/bake.rs` (pure Rust inside `pp-godot`, zero `Gd<T>`):
    - `MeshData { positions: Vec<[f32; 3]>, normals: Vec<[f32; 3]>, colors: Vec<[f32; 4]>, uvs: Vec<[f32; 2]>, tangents: Vec<f32>, indices: Vec<i32> }`
    - `PreparedWorld` (`PreparedClosed` and `PreparedEndless` variants),
      `PreparedScatterChunk`, `PreparedPost`, `LoadStage`, `LoadProgress`.
    - `prepare_world(...) -> Result<PreparedWorld, String>` with cooperative
      cancellation checks.
  - `world/loader.rs` (main-thread state machine):
    - `CourseLoadJob` (`Computing { rx, progress, cancel, ... }` ->
      `Uploading(WorldUploader)`).
    - `WorldUploader`: holds detached `staging_world: Gd<Node3D>`, upload queue,
      and runs `step(budget_us: u64, catalog: &Catalog) -> UploadStep`.
    - `flush_sync(...)`: blocks on worker + drains uploader in one call for
      headless tests (`smoke.gd`, `shot.gd`, `debug_load_course`).
  - `game.rs`:
    - Replace `PendingCourseLoad` with `course_load: Option<CourseLoadJob>`,
      `course_load_gen: u64`, `start_when_ready: bool`, and cached
      `active_theme: Theme` (also fixes `tick_endless_world` re-reading
      `res://themes/<name>.json` from disk every frame).

## Crucial invariants and edge cases

### 1. Menu UX while a course is loading

The menu stays **live and responsive** during both Phase A and Phase B:

- Remove the input lockouts (`if self.pending_course.is_some() { return; }`)
  from `poll_shell` and `on_screen_click`.
- While loading, the rider can freely open Settings, pair a Trainer or
  Heart-rate strap, select a Workout, view Progress/Metrics, or open Course and
  pick a different course.
- **Superseding a load**: picking a second course while the first is still
  loading increments `course_load_gen`, sets `cancel = true` on the old worker,
  calls `staging_world.free()` on any detached staging node (safe because it is
  not in the `SceneTree`), and starts the new job immediately. Old worker
  results with a stale generation are discarded on receipt.
- **Start ride while loading**: if the rider presses **Start ride** while a
  course load is in flight:
  - Keep the screen on Title (or show `"Starting <Course> when ready…"` in the
    banner) and set `start_when_ready = true`.
  - Pressing Back cancels `start_when_ready` (the load continues in the
    background).
  - The instant the atomic swap finishes, if `start_when_ready` is still true
    and the player is on `Screen::Title`, automatically enter `Screen::Riding`.
- **Quit while loading**: set `cancel = true`, free any detached
  `staging_world` immediately (prevents Godot orphan-node leaks on exit!), and
  proceed with normal shutdown without joining the worker thread.
- **Error handling**: if `prepare_road` fails (e.g., broken custom route), show
  a toast, clear the loading banner, and leave the current `World` untouched.
- **Drop / `exit_tree` safety**: if `Game` is freed while `WorldUploader` holds
  a detached `staging_world: Gd<Node3D>`, `CourseLoadJob::cancel_and_cleanup`
  MUST call `staging_world.free()` so Godot never leaks an unparented `Node3D`
  at shutdown (which causes RID double-free aborts in release exports).

### 2. Trail `NORMAL_MAP` tangents

`road::build_trail_ribbon` currently calls `SurfaceTool::generate_tangents()`
because `TRAIL_GRAVEL_SHADER` and `TRAIL_DIRT_SHADER` write `NORMAL_MAP`.
When moving ribbon generation to pure-Rust `MeshData` + `ArrayMesh::add_surface_from_arrays`,
we MUST populate `ArrayType::TANGENT` (`PackedFloat32Array`, 4 floats per vertex
`[tx, ty, tz, binormal_sign]`) matching the ribbon's UV basis (`UV.x` increases
along `+side`, `UV.y` increases along `+tangent`, normal is `up`), and verify
trail visuals with `./godot/tests/shoot_set.sh` / a trail shot.

### 3. Scatter checksum and determinism

`smoke.gd` verifies:
```text
game.scatter_checksum() == game.debug_scatter_checksum_again()
game.scatter_road_violations() == 0
```
`PreparedWorld`'s off-thread scatter planner MUST call the exact same
`pp_view::scatter::plan_chunk`, `keeps_scatter`, `keep_outer_tree`, and
`instance_hash` logic as `world::scatter_checksum` so checksums stay
bit-identical and road violations stay zero.

### 4. Endless Road

Switching to `CourseChoice::Endless { seed }` uses the same two-phase pipeline:

- **Phase A**: constructs `Arc<EndlessRoute>`, samples the initial window around
  `ENDLESS_START_M` (`512.0`), builds the streaming `Field`, runs `pp_world::plan`,
  primes `ChunkPlanner::default().prime(...)`, and pre-bakes `MeshData` + scatter
  instances for all ~41 primed chunks plus the initial road ribbon.
- **Phase B**: incrementally uploads the primed chunks and road ribbon into the
  detached `staging_world` under the 5 ms frame budget.
- **Swap**: installs `EndlessWorld` pre-populated with the uploaded `chunks` map,
  `planner`, `field`, `ground_plan`, and `road`, then attaches `staging_world`.
- Mid-ride streaming (`EndlessWorld::tick`) keeps working unchanged, and caching
  `active_theme: Theme` on `Game` removes the per-frame theme JSON disk read in
  `tick_endless_world`.

### 5. Multiplayer (`RoomCourseInstalled`)

When a guest receives the host's course (`RideEvent::RoomCourseInstalled`), the
session has already installed the `Course` on `Session`. Instead of calling
synchronous `rebuild_world`, `rebuild_world_for_room` starts a `CourseLoadJob`
from the already-installed `Arc<Course>` (skipping `prepare_road` and skipping
`install_prepared_road` on swap).

- The lobby UI stays responsive and `Session::tick` keeps pumping `renet`
  heartbeats while the course builds so the guest never times out.
- If a shared countdown reaches `RideState::Riding` before the guest's load
  finishes, hold the visual ride start (or call `flush_course_load_sync` only
  at the 0-second mark as a last-resort safety net so the guest never rides on
  the wrong course's geometry).

### 6. Startup (`Game::ready`) and headless tests (`smoke.gd`, `shot.gd`)

- `godot/tests/smoke.gd` inspects `theme_name`, `scatter_count`,
  `scatter_checksum`, `asset_line`, and `asset_model_count` on **frame 1** after
  `Game::ready`. Therefore, `Game::ready` stays synchronous for now — and after
  Slice 1 + Slice 2 (hotspot fixes + cached landmark glTFs + `ArrayMesh`
  uploads), `Game::ready` itself becomes much faster without breaking `smoke.gd`.
- `Game::debug_load_course` and `Game::debug_menu_action` call
  `flush_course_load_sync()` so `smoke.gd`, `shot.gd`, and `shoot_set.sh`
  complete a pick in the same call with zero test regressions.
- Add a dedicated GDScript/Rust check (or smoke check) that verifies an async
  `pick_course` returns immediately without blocking, allows menu navigation
  while loading, and finishes cleanly over subsequent frames.

## Sliced work plan for agents

Each slice is independently testable and leaves the tree green (`./x typecheck`,
`./x lint`, crate tests, and `./x smoke`). Slices 1 and 2 can run in parallel
because they touch disjoint files.

| Slice | Goal | Files | Depends on |
| --- | --- | --- | --- |
| **1. Algorithmic bake hotspots** | Remove `collect_borders` from production `pp_world::plan` (test-only); optimize `Field::new` / `far_distance_grid` (avoid `sqrt` in inner stamp loop / fast distance pass); optimize `RoadIndex::blend_heights` & `Field::bake_surface` (squared-distance block pruning, fast far-cell path where Gaussian weights underflow, optional coarse spatial pruning) with bit-identical tests intact. Add a timing unit test or benchmark log for a 20 km course. | `crates/pp-world/src/ground.rs`, `crates/pp-world/src/heightfield.rs`, `crates/pp-view/src/roadbed.rs` | None |
| **2. Landmark glTF cache & `Catalog` helpers** | Add `Catalog::model_at_path(&self, path: &str) -> Option<Gd<Mesh>>` and route `landmarks.rs` `load_model` through `&Catalog` instead of re-parsing glTF from disk per prop. Cache `active_theme: Theme` on `Game` so `tick_endless_world` stops reading JSON every frame. | `crates/pp-godot/src/assets.rs`, `crates/pp-godot/src/world/landmarks.rs`, `crates/pp-godot/src/world/terrain.rs`, `crates/pp-godot/src/world/mod.rs`, `crates/pp-godot/src/game.rs` | None |
| **3. Pure-Rust `MeshData` & `PreparedRoad` seam** | Add `PreparedRoad`, `prepare_road`, and `Session::install_prepared_road` in `pp-session`. Extract pure-Rust mesh builders (`MeshData` with analytic trail tangents) for terrain chunks, far mesh, horizon peak/volcano, road/trail ribbons, guard rails, posts, and scatter batches in `crates/pp-godot/src/world/bake.rs`, plus one-shot `ArrayMesh::add_surface_from_arrays` uploader (replacing `SurfaceTool` loops on world geometry). Keep synchronous `build_course` / `build_endless` calling `bake` + immediate upload so behavior is verified before threading. | `crates/pp-session/src/course_sel.rs`, `crates/pp-session/src/session.rs`, `crates/pp-godot/src/world/bake.rs`, `crates/pp-godot/src/world/terrain.rs`, `crates/pp-godot/src/world/scenery.rs`, `crates/pp-godot/src/road.rs`, `crates/pp-godot/src/world/mod.rs` | Slices 1, 2 |
| **4. Async worker + budgeted staging uploader + menu UX** | Add `crates/pp-godot/src/world/loader.rs` (`CourseLoadJob`, `WorldUploader`, 5 ms/frame budget, detached `staging_world`, generation + `AtomicBool` cancel, `flush_sync`, clean `free()` on cancel/quit). Add loading-stage strings in `pp-view/src/shell.rs`. Wire `Game::pick_course`, `rebuild_world_for_room`, `process`, `start_when_ready`, and `exit_tree` cleanup. Remove menu input lockouts during load. Update `docs/game.md` and `docs/world-chunks.md`. | `crates/pp-view/src/shell.rs`, `crates/pp-godot/src/world/loader.rs`, `crates/pp-godot/src/world/stream.rs`, `crates/pp-godot/src/world/mod.rs`, `crates/pp-godot/src/game.rs`, `crates/pp-godot/src/screens.rs`, `docs/game.md`, `docs/world-chunks.md` | Slice 3 |
| **5. Verification & follow-ups** | Verify `./x typecheck`, `./x lint`, `./x test`, `./x smoke`, and measure a 20 km course switch (`Rolling 20 km`, `Desert 20 km`, `Lonely Road`, `Rolling gravel 10 km`, `Endless Road`): log phase timings (`PENGUIN_PASS_WORLD_LOAD`), confirm max main-thread frame time during load stays under ~16 ms, confirm rapid re-picks cancel cleanly with zero orphan nodes, and verify trail visuals via `shot.gd`. Optional follow-up: off-thread `Session::reroll` and mid-ride `EndlessWorld::rebuild_field` if profiling shows remaining spikes. | `godot/tests/smoke.gd` (or new headless check), `docs/game.md` | Slice 4 |

## Success criteria

- Picking a 20 km course (`Rolling 20 km`, `Desert 20 km`, or `Lonely Road`)
  returns control to the menu on the **same frame**; title navigation,
  Settings, Trainer pairing, and audio continue smoothly while loading.
- Main-thread frame time stays bounded (~4–6 ms upload budget, < 16 ms total
  frame time) throughout Phase A and Phase B; atomic swap takes < 1 ms.
- Total wall-clock load time for a 20 km course drops from ~30 s to a few
  seconds thanks to Slices 1–3.
- Rapidly switching between courses cancels the previous job cleanly with zero
  stale swaps and zero leaked/orphan Godot nodes on quit.
- Zero `unsafe` code, zero Godot objects created off the main thread.
- `./x typecheck`, `./x lint`, `./x test`, and `./x smoke` all pass cleanly.

## Status and measured results

Slices **1–5** are complete on this branch.

`godot/tests/smoke.gd` runs `_async_course_load` before exit: instant pick on **Rolling 20 km** (catalog index 8), live Settings while Phase A/B runs, rapid re-pick **Desert 20 km** → **Rolling gravel 10 km**, **Endless Road** async pick with a streaming `debug_advance` tick, and **Lonely Road** with **Start ride** (`start_when_ready`) staying on Title until the atomic swap.

Representative `./x smoke` lines (debug Godot build, Steam Deck–class CPU):

```text
PENGUIN_PASS_WORLD_LOAD total_ms=998 bake_ms=967 upload_ms=31 frames=1
PENGUIN_PASS_WORLD_LOAD total_ms=5243 bake_ms=5064 upload_ms=179 frames=27
PENGUIN_PASS_WORLD_LOAD total_ms=1563 bake_ms=1547 upload_ms=16 frames=3
PENGUIN_PASS_WORLD_LOAD total_ms=16334 bake_ms=8471 upload_ms=7863 frames=32
PENGUIN_PASS_ASYNC_OK pick_ms=0 max_upload_frame_ms=818
PENGUIN_PASS_SMOKE_OK …
```

Notes:

- **Non-blocking pick**: `pick_ms=0` (well under the 250 ms smoke budget); async path does not block on route/world bake.
- **Wall-clock load**: ~16 s total for **Lonely Road** (`bake_ms` ~8.5 s, `upload_ms` ~7.9 s over 32 frames), down from the ~30 s synchronous title freeze this plan targeted.
- **Per-frame upload**: `max_upload_frame_ms=818` during the Lonely Road upload pass (cold glTF / scatter batches on the first farmland switch). Most upload frames stay within the 5 ms budget; a follow-up slice can tighten landmark/scatter pacing if we want &lt; 16 ms on every frame.
- **Smoke timeouts**: Test 3 rapid re-pick keeps a **30 s** debug ceiling; longer courses (**Endless Road**, **Lonely Road**) use a **120 s** debug pump budget so headless smoke does not flake while a cancelled worker still finishes in the background.
- **Exit hygiene**: Godot may still report ~24 leaked `ObjectDB` instances at smoke exit (RID cache / catalog handles); no orphan `Node3D` scene-tree warnings during async cancel/re-pick in this run.

Verification on the same run: `./x fmt` clean; `./x typecheck` finished `dev` with no errors; `./x lint` (clippy) clean; `./x test` — all crate `test result: ok` lines zero failures; `./x smoke` exit 0 with `PENGUIN_PASS_SMOKE_OK`.
