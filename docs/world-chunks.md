# World chunks

`pp-world` decides which square chunks of the ground plane should exist
around the rider. It does not build meshes, sample noise, or link Godot.
The Godot side keeps one node per loaded chunk and frees it when the
planner says to unload. Read [performance-decisions.md](performance-decisions.md)
before changing load distances or streaming budgets.

Coordinates match the course: meters, right-handed, Y up, X east, Z
north. The ground plane is X/Z. Distance along a route is meters on the
3D centerline.

## Grid

A chunk is a square of `ChunkGrid::DEFAULT_EDGE_M` (128 m) on the ground
plane. `ChunkCoord { x, z }` is the column and row. Both are `i32`.

`coord_at` uses floor division, including for negative coordinates. The
chunk owns the half-open square `[index * edge, (index + 1) * edge)` on
each axis. A point exactly on the maximum edge belongs to the next chunk.

```text
        z
        ^
        |  (-1, 1) | (0, 1) | (1, 1)
        |----------+--------+--------
        |  (-1, 0) | (0, 0) | (1, 0)
        |----------+--------+--------
        |  (-1,-1) | (0,-1) | (1,-1)
        +----------------------------> x
                 origin
```

Intersection queries (circle, capsule) treat that square as closed, so a
shape that only touches a shared edge hits both chunks. `origin_m` is the
minimum corner. `center_m` is the middle. `bounds` reports the same square.
Query results are sorted by `x`, then `z`.

`i32` chunk indices with a 128 m edge cover world X/Z of about
±2.749×10^11 m. Past that, `coord_at` saturates instead of panicking.
Grid math uses `f64`, which represents every meter in that range exactly.
`Route::position_at` returns `f32`, because that is what `Course` returns.
`f32` spacing is about 0.03 m at 200 km, reaches 1 m near ±8.39×10^6 m
(about 8 400 km), and reaches the 128 m chunk edge near ±1.07×10^9 m.
A 200 km endless ride is safe. An endless road that runs for thousands of
kilometres should feed the planner positions that are still accurate in
`f32`, or the chunk under the rider can land in the wrong square.

## Seeds

```text
chunk_seed(world_seed, coord, layer) -> u64
```

`world_seed` selects the world, `coord` selects the chunk, and `layer`
selects an independent stream inside it. Use layer `0` for the terrain
heightfield and layer `1` for scenery. Neighbouring chunks and different
layers produce uncorrelated seeds.

This function is a compatibility promise. Saved games and shared seeds
depend on the exact bits. The mix will not change in a future version of
this crate; a different mix would be a different function. It is the
SplitMix64 finalizer (Vigna 2015, Stafford constants) applied to the world
seed, the sign-extended chunk indices, and the layer, with fixed odd
multipliers. The arithmetic is wrapping `u64`, so the result is the same
on every platform. The full steps are on `chunk_seed`.

## Planner

`ChunkPlanner` keeps the set of chunks that are loaded. Each update builds
the set the rider needs now and returns a budgeted list of loads and
unloads. The caller is assumed to do that work: the planner records the
chunks as loaded or unloaded immediately and will not ask again.

Three regions, all in meters:

- `near_radius_m` — every chunk that intersects the circle around the
  rider. The rider can see sideways and back down a switchback, so this
  is not a view wedge.
- `lookahead_m` and `corridor_half_width_m` — chunks along the centerline
  ahead of the rider, out to this distance along the route, within this
  half-width of the centerline. This is what keeps the road from popping
  in on a fast descent, past the view circle.
- `lookbehind_m` — the same corridor, shorter, behind the rider.

```text
                         road ahead
                            |
            +---+---+---+---+---+---+
            |   |   | c | c | c |   |
            +---+---+---+---+---+---+
            |   | n | n | c |   |   |
            +---+---+---+---+---+---+
            | n | n | R | n |   |   |     R  rider
            +---+---+---+---+---+---+     n  near radius
            |   | n | n | n |   |   |     c  corridor only
            +---+---+---+---+---+---+
            |   |   | b |   |   |   |
            +---+---+---+---+---+---+
                            |
                         road behind

    The unload margin is a band outside this shape.
    A loaded chunk stays until it is outside that band.
```

`unload_margin_m` is hysteresis. A loaded chunk is unloaded only once it
is outside the desired region by at least this margin (every radius above
is grown by the margin to form the keep set). A rider sitting on a chunk
boundary does not load and unload the same chunk every frame.

`max_loads_per_update` and `max_unloads_per_update` cap one frame. Loads
come out nearest first: the rider's own chunk, then by distance from the
rider to the chunk center. A chunk ahead of the rider is preferred to a
chunk behind it when the two distances are within 32 m (a chunk behind
sorts as if it were 32 m farther). Ties break by `ChunkCoord` order.
Unloads come out farthest first.

`prime` ignores the budgets and returns the whole desired set, in that
same order, for the load screen. It replaces the loaded set. `update` is
the per-frame call. `loaded`, `is_loaded`, and `pending_count` report the
set (`pending_count` is desired chunks not loaded yet). `reset` drops the
set; the caller frees whatever it had spawned.

On a loop (`Route::length_m` is `Some(len)`), lookahead and lookbehind
wrap with `rem_euclid`. Riding at 4950 m on a 5000 m lap looks ahead into
the start of the lap. On an open or endless route (`None`), distances
below 0 clamp to the start and nothing wraps. A teleport or a lap restart
is just a new `rider_distance_m`: the following updates load the new
region and unload the old one, still inside the budgets, without dropping
chunks the caller was not told to free.

`update` and `prime` sample the route only inside the lookahead,
lookbehind, and unload margin. The step is half the chunk edge. The
default config (1024 m view distance) samples the route 39 times per call:

```text
1 + ceil(lookahead / step) + ceil(lookbehind / step) + 2 * ceil(margin / step)
```

That count does not grow with the length of the route. `route_samples_per_update`
returns it.

## Default config

| Field | Default | Why |
| --- | --- | --- |
| Chunk edge | 128 m | A few dozen chunks cover the view. |
| `near_radius_m` | 1024 m | Matches Settings → View distance. Sideways valley views need this circle, not only road lookahead. |
| `lookahead_m` | 1536 m | `(1.5 × view distance).clamp(512, 2560)` — 768 m at 512 m, 1536 m at 1024 m, 2560 m at 2560 m. |
| `lookbehind_m` | 256 m | `(0.25 × view distance).clamp(128, 256)` — 128 m at 512 m, 256 m at 1024 m and above. |
| `corridor_half_width_m` | 96 m | Reaches the neighbouring chunk. A 64 m sample on a 44 m hairpin bows about 11 m off the chord, which this covers. |
| `unload_margin_m` | 64 m | Half a chunk. A few meters of wobble on a boundary stays inside the keep set. |
| `max_loads_per_update` | 6 | 360 chunks per second at 60 fps. The wider window adds more chunks per crossing; six per frame fills it before the rider arrives. `ClosedWorld` caps this at 2 while riding. |
| `max_unloads_per_update` | 6 | Same budget, so a teleport sheds old chunks as fast as it admits new ones. |

Measured with the previous 512 m / 1280 m pair:

| | |
| --- | --- |
| `prime` at the Penguin Pass start line | 85 chunks |
| Updates to stream that prime under the load budget | 15 |
| Route samples per `update` or `prime` | 27 |
| Loaded chunks over a full Penguin Pass lap at 80 km/h and 60 updates per second | at most 98 |
| Loaded chunks over a 200 km straight endless road | at most 88 |

New installs default to 1024 m view distance; the live planner uses
[`PlannerConfig::from_view_distance_m`](../crates/pp-world/src/planner.rs)
from Settings each ride tick (and at course load / title ready prime).

The lap starts from `prime`. After it, the loaded set is the desired set
for that position plus chunks still inside the unload margin. The endless
ride unloads the road behind; the loaded set stays near the rider, including
at chunk index x = 1562 (200 km / 128 m).

## Godot side

Closed courses use the same async loader as Endless install
([`CourseLoadJob`](../crates/pp-godot/src/world/loader.rs)): pure-Rust
`prepare_closed_world` runs off-thread, then [`ClosedWorld`](../crates/pp-godot/src/world/stream.rs)
primes the ride window through `closed_course_start_window_coords` and
`ChunkPlanner::prime` (lap wrap on loops). `Game::ready` runs the landmark/ground prefix on the main thread, finishes the
mesh bake on a worker while menus and audio wire up, uploads the smaller
`closed_course_sync_ready_coords` terrain disk, and seeds the planner with that
subset. Start-window road ribbons upload with that terrain disk; backdrop,
landmarks, bridges, and other scenery defer to the first `ClosedWorld::tick`
calls. Remaining corridor chunks stream on later ticks.
Async course loads upload the same start window as title ready (400 m
`closed_course_sync_ready_coords` terrain disk plus start-window road ribbons)
into a detached `staging_world`, seed the live planner, and defer backdrop,
bridges, landmarks, and the rest of the ride window until after the atomic
swap and `ClosedWorld::tick` / `EndlessWorld::tick`.
Bridges use the baked crossing travel span; gallery pieces, road slices, posts,
furniture, and guard-rail pieces carry travel distances recorded in the prepare
(same fields as bridge spans). Each roadside crowd group streams on its own
baked distance. Cliff rock batches, posts, and furniture stream as one
`MultiMesh` per model and 128 m of route prepared in the bake. The prepare
bake also fills a per-course [`SightlineTable`](../crates/pp-world/src/sightline.rs)
on ordinary closed loops (trough courses keep an empty table). Scenery and
landmarks stream through [`StreamSelector`](../crates/pp-world/src/stream_select.rs)
(keep window, near distance, or sightline). Distant main-road ribbons upload
once under `FarRoad`; corridor proxies use fitted 8 m heights near the road.
Closed haze and proxy range follow `H = max(D, R)` via
[`HazeEase`](../crates/pp-world/src/haze.rs). Rivers load once after the
backdrop and stay for the ride.
A scenery glTF that was not cached during the load screen can cold-load during
the ride once upload pacing is lifted; streaming retries until the mesh is
ready instead of treating a miss as permanently loaded. See
[game.md](game.md#non-blocking-course-loading). During the ride,
`ClosedWorld::tick` reads `view_distance_m` from settings, updates the planner
config when it changes, applies the same distance live to scatter
`visibility_range_end`, CorridorProxies visibility range, and terrain shader `haze_start` / `haze_end`, then calls
`planner.update` on the live `Course` with `lap_distance_m` so reverse and lap
crossings keep the sliding window around the rider; terrain uploads run before
unloads each frame, and scenery and landmark sites use the selector queues
with a small load/unload budget per frame. `EndlessWorld::tick` uses the same
`view_distance_m` path for the planner, scatter, and haze uniforms.
After the start window, each new coord is queued on
[`ChunkBaker`](../crates/pp-world-mesh/src/chunk_baker.rs): two
`pp-chunk-bake` threads call `PreparedClosedWorld::bake_chunk` (terrain and
scatter) from a shared `Arc<PreparedClosedWorld>`, with at most four jobs in
flight. `ClosedWorld::tick` uploads finished chunks on the frame thread, nearest
first, under the upload cap; `flush_window` and the startup disk still bake
inline. Unloading a coord cancels a pending bake and drops late results.
Backdrop, horizon peaks, massifs, volcano, and rivers stay for the whole lap.
Generated horizon peaks keep the haze range from `world_haze` at every
View distance.

**Endless Road** uses [`EndlessWorld`](../crates/pp-godot/src/world/stream.rs) in
`pp-godot`: one `ChunkPlanner`, a sliding `Field` built from
`sample_path_window` along the active `EndlessRoute`, and one terrain node
per loaded `ChunkCoord`. `Session::endless_route` holds the `Arc` after
course swap. `rebuild_world` calls `build_endless`; each riding frame calls
`EndlessWorld::tick` with `lap_distance_m`, honoring `max_loads_per_update`
and `max_unloads_per_update`. Heavy work is staggered so spikes do not stack
on one frame: a field slide runs bake and plan alone; planner updates and
chunk spawns happen on following frames. When both loads and unloads are due,
loads run first and unloads queue, draining up to two per load frame. The road
ribbon rebuilds about every 256 m (`ROAD_REFRESH_M`); the previous mesh is
freed at the start of the next tick, not the same frame as the new ribbon
build. The field sample window tracks rider coverage: it rebuilds when
lookahead or lookbehind would run past the last baked span (with one chunk of
slack), not only on a fixed 768 m interval (`FIELD_REFRESH_M`, which remains a
backstop). `field_from_samples_streaming` builds a local `Field` with
`use_relief_reach` at about 1.3 km bake pad (enough for the default near radius,
corridor, unload margin, and sample pad). Snow line comes from
`theme.relief.snow_line_m`, not the sliding bake's height span. Terrain haze
follows `endless_haze(view_distance_m)` in `pp-world` (600 m / 2 500 m caps,
not `Field::haze_radius`) and survives field slides because the shared
terrain material is not rebuilt. Mid-ride field slides refresh `Field` and
`GroundPlan`, then enqueue every loaded chunk for a budgeted remesh (up to
two chunks per frame, one when new loads also run) so relief height matches
the road without a full synchronous reprime. New spawns always use the
refreshed plan. The rebuilt road ribbon reuses its registered material.
**Install** still frees every chunk, resets the planner, and primes before
play; the initial primed window is uploaded incrementally into a detached
staging node (same async loader as closed courses) before the world swap.
The session starts endless rides
at **512 m** along the path (`ENDLESS_START_M`: lookbehind plus near radius)
so the odometer reads 0 while `lap_distance_m` leaves road and terrain
behind the camera.
Endless `spawn_chunk` parents terrain and scatter MultiMeshes on one
`Chunk{x}_{z}` node so unload frees both.

Keep one `ChunkPlanner` and one `world_seed: u64` for the route. The grid
on the planner is the grid used to place meshes.

At startup, on the load screen:

```rust
let mut planner = ChunkPlanner::default();
for coord in planner.prime(&course, rider_distance_m) {
    spawn_chunk(&planner, world_seed, coord);
}
```

Each frame, after the ride steps:

```rust
let delta = planner.update(&course, rider_distance_m);
for coord in delta.load {
    spawn_chunk(&planner, world_seed, coord);
}
for coord in delta.unload {
    free_chunk(coord);
}
```

`spawn_chunk` turns the coordinate into geometry:

1. `origin = planner.grid().origin_m(coord)` and `edge = planner.grid().edge_m()`.
   The mesh covers the square from `origin` to `origin + edge` on X and Z.
2. `terrain = chunk_seed(world_seed, coord, 0)` seeds the heightfield for
   that square only.
3. `scatter = chunk_seed(world_seed, coord, 1)` seeds props in the same
   square. The two streams do not match, so trees do not follow the
   height noise.
4. Parent the nodes under one node keyed by `ChunkCoord`, so unload can
   find them.

`free_chunk` frees that node and its meshes. Do not keep generating it.
The planner will ask for the chunk again only if the rider comes back.

Apply every coordinate in the delta. The planner already counts those
chunks as loaded or gone. Skipping one leaves a hole the planner will
not fill.

`pending_count` is the number of desired chunks still waiting on the load
budget. The load screen can use `prime` instead of waiting those frames.
A seek or a restart is the same `update` call with the new distance; the
budgets spread the catch-up over the following frames.

**Authored troughs.** On a course with a `trough`, terrain, water, far forest,
and props are one resident set, and the road, bridges, and tunnels stay loaded
for the whole lap. Streamed chunks carry only near scatter. See [trough.md](trough.md).

## Endless routes

Implement `Route` with `length_m` returning `None`. `position_at` may
return any finite point; the planner will not pass a negative distance.
`StraightRoute` is that shape: an open line along +X from the origin.
A generated road of unbounded length uses the same pair of calls, `prime`
once and `update` every frame. Chunks behind the margin unload, so the
loaded set stays a few dozen chunks no matter how far the rider goes.
The limit on that ride is `f32` position precision, described above, not
the planner's memory.
