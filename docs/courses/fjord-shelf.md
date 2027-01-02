# Fjord Shelf

Fjord Shelf (`fjord_shelf`) is a paved loop along one side of a deep Norwegian
fjord. The landform is authored first and the road is fitted to it, so the
walls, water, and waterfalls hold together from any point on the lap.

| | |
| --- | --- |
| Generator | [`courses/fjord_shelf/`](../../courses/fjord_shelf/) (`generate_fjord_shelf`) |
| Route | [`godot/routes/fjord_shelf/route.json`](../../godot/routes/fjord_shelf/route.json) |
| Theme | [`godot/themes/fjord.json`](../../godot/themes/fjord.json) |
| Models | [fjord-kit.md](fjord-kit.md) |
| Terrain | [trough.md](../trough.md) |
| Length and ascent | 17.1 km, 302 m |
| Lap at 200 W | about 38 minutes |
| Grade | about −7.4% to +6.6% over 100 m |
| Water table | `water_table_y` −3.0 m, with the quay road at 0 m |
| Pack fields | `catalog.order` 19, `records_key` `route:fjord_shelf`, `badge_id` `fjord_shelf`, `layout_seed` 41, mood `energetic` |

Regenerate after any edit under `courses/fjord_shelf/`, then rebuild:

```sh
cargo run -p pp-courses --bin generate_fjord_shelf
./x course-check godot/routes/fjord_shelf/route.json
```

## The ride

The fjord runs inland toward +Z. The road stays on its +X side: out
low along the shore with the water on the right, and home high on the shelf
with the water on the left.

| From | Act | What the rider gets |
| --- | --- | --- |
| 0.0 km | Skarvvik quay | Flat timber quay, the ferry at its berth, painted houses, a hotel, a white church, and a stave church |
| 0.4 km | Shore farms | Gentle rise past a fishing hamlet, red barns, hay racks, and a campsite |
| 1.7 km | Birch shore | Woodland beside the water and a cascade under a stone arch |
| 2.3 km | The Narrows | A steady 3–4% ledge under the cliff, through a rock tunnel |
| 3.8 km | Shelf Stair | The main climb, three hairpins up the flank at the head of the fjord |
| 7.6 km | Eagle Balcony | Summit café and a lookout over the fjord and the falls opposite |
| 8.4 km | High shelf | Easy descent over a stone viaduct and through a second tunnel |
| 10.1 km | Huldrebotn | A hanging corrie with turf-roofed summer farms |
| 11.5 km | Shelf pastures | Rolling descent past farms, with the fjord below on the left |
| 13.7 km | Kverndalen | Down the wooded glen wall, over a covered bridge, and past two water mills |
| 16.1 km | Delta return | Across an iron truss and back onto the quay |

## Timed segments

| Id | Name | Kind | Span |
| --- | --- | --- | --- |
| `ferry_quay_sprint` | Ferry Quay Sprint | sprint | 80–380 m |
| `shelf_stair` | Shelf Stair | climb, Cat 2 | 3.79–7.63 km, about 207 m at 5.4% |
| `quay_return_sprint` | Quay Return Sprint | sprint | 330–130 m before the finish |

The approach is a long warm-up that stiffens through the Narrows. The Shelf
Stair is the one sustained effort, eased through each hairpin. The way home
descends gently enough to keep pedalling until the steeper run down the glen.

## Generator

| File | Job |
| --- | --- |
| `land.rs` | The fjord: main channel, side glen, corrie, side arm, hanging valleys, peaks, skerries, glaciers, and the ramp under the Shelf Stair. `harbour()` adds the quay terrace, the dredged basin, the delta, and the summit lay-by |
| `road.rs` | Closed road through waypoints, with filleted corners and a grade spread between pinned heights |
| `route.rs` | Waypoints. Most sit on a contour of the land, so cuts and fills stay modest. Tags name places for the later passes |
| `features.rs` | Bridges, tunnels, streams, zones, signs, and segments |
| `dress.rs` | Settlements, farms, lookouts, hamlets across the water, and boats, each checked against the finished ground |
| `generate.rs` | Runs the passes, stores the solved stream heights, lints, and writes the route |

### Bridges and tunnels

| At | Structure | Length | Drop | Carries |
| --- | --- | ---: | ---: | --- |
| 1.42 km | stone arch | 11.6 m | 2.2 m | `farm_beck` |
| 2.13 km | stone arch | 11.6 m | 2.2 m | `corrie_stream` |
| 2.72 km | rock tunnel | 90 m | | |
| 3.67 km | stone arch | 16.8 m | 2.2 m | `gorge_falls` |
| 8.64 km | viaduct | 52 m | 26 m | `gorge_falls` |
| 9.46 km | rock tunnel | 80 m | | |
| 11.02 km | stone arch | 11.6 m | 2.2 m | `corrie_stream` |
| 12.34 km | stone arch | 11.6 m | 2.2 m | `farm_beck` |
| 15.17 km | covered wood | 18 m | 3.2 m | `glen_river` |
| 16.60 km | iron truss | 32 m | 4.2 m | `glen_river` |

Each `drop_m` matches the depth of its bridge mesh. The falls on the far shore
and at the head of the fjord are ordinary `rivers` that walk downhill from the
hanging valleys.

## Authored troughs

The landform, settlements, and roadside use the shared trough path described
in [trough.md](../trough.md). Bridge sizes are in [bridges.md](../bridges.md).

## Limits

- There are no pasture animals on this course.
- Boats are static.
- The view distance setting affects near scatter; the resident terrain and
  road are always present.
