# World transition plan

> **Status:** draft for discussion. Nothing here has started.

Steps for moving from terrain grown outward from the road to one engine that
can also build a landscape first and fit the road into it. Each course is
still one route. The aim is to make courses cheaper to build and rebuild, and
to get ready for rides of 50–100 km.

[world-pipeline.md](world-pipeline.md) describes how the engine works today.

## Scope

**In:** one terrain and scenery pipeline, tools that shorten each build and
review pass, refreshing older courses, and longer single routes.

**Later, after the product has settled:** several routes sharing one world,
road networks, rideable junctions, choosing turns mid-ride, and city blocks.

## Ground rules

- **One course proves each step.** Build a feature because the next course
  needs it. Generalise it when a second course needs the same thing.
- **Existing courses keep working.** New fields are optional. A course that
  does not use them looks and rides the same.
- **Keep what riders depend on stable.** The stored centreline, grade, trainer
  control, and recording stay as they are. `Field::height` stays the only
  ground, and closed courses keep streaming.
- **Let the rest move.** Models, palettes, and scenery may change freely.
  Tests should pin behaviour and limits. Avoid tests that pin exact shader
  lines or exact positions.
- **Short passes.** Each step starts with a draft to look at and discuss.
- **No new side paths.** A new capability goes into the shared engine. It does
  not add another `if trough` branch.

## Target shape

```text
landform source      road-grown relief (today)  |  authored landform
        \                                         /
         +---------------- Field -----------------+
                              |
        shared shaping: road bed, rivers, bridges, tunnels, pads
                              |
        shared scenery: landmarks, props, roadside, scatter, water
                              |
        shared streaming and sightlines
                              |
                           one route
```

## Step 1. Make each pass cheaper

These pay off on every later step.

- [ ] Add a review capture command: chosen stops, free cameras, weather and
      time of day, hidden HUD, and a contact sheet. Let each course keep its
      own list of views.
- [ ] Add `./x course-gen <id>` to regenerate, lint, and draw a shaded map of
      the terrain with the road on it.
- [ ] Load routes from disk in dev builds so a route edit needs no rebuild.
- [ ] Draw the `./x course-check` map and the north-up minimap the right way
      round, and fix the swapped turn labels. See [coordinates.md](coordinates.md).
- [ ] Record baseline load time and frame time for Fjord Shelf and Penguin
      Pass with `tools/perf-bench.sh`.

**Done when** a route edit can be seen in the game in about a minute.

## Step 2. Share the authoring tools

- [ ] Start a shared library in `courses/src/lib.rs`: a closed road through
      named waypoints, grade spread between pinned heights, and named places
      along the road. Lift these from `courses/fjord_shelf/`.
- [ ] Add helpers that find dry, level ground for a building and that trace a
      stream downhill.
- [ ] Make a general Blender kit from `tools/models/pp_fjord_kit.py` for
      geometry, materials, export, manifest rows, and previews.
- [ ] Keep one table of bridge sizes, pier depths, and arch positions in
      `crates/pp-course/src/bridge_span.rs`, used by placement, terrain, and lint.
- [ ] Extend `./x course-check` to catch floating piers, buried or floating
      buildings, and road over open water.

**Done when** the next course starts from shared helpers and copies none.

## Step 3. One terrain source

- [ ] Give `Field` a single landform source. Today's relief is the default,
      and the [trough](trough.md) is the second option.
- [ ] Route both through the same shaping steps for road bed, bridges,
      tunnels, pads, and rivers.
- [ ] Offer the trough's broad grading toward the road, and its gorges and
      tunnel spurs, as shared options.
- [ ] Decide which landform pieces are worth having beyond glacial channels,
      such as ridges, coastlines, and mesas. Add only what the next course uses.

**Done when** Fjord Shelf and one existing course run through the same ground
code and both still look right.

## Step 4. One scenery path

- [ ] Let `landmarks` and kits be placed at a world position as well as along
      the road. Move trough `props` onto that.
- [ ] Bring herds, town lamps, and paved streets to authored landforms.
- [ ] Offer ground-chosen barrier sides and the trough roadside styles on any
      course.
- [ ] Add whitewater, falls, and spray on steep rivers to the shared water.
- [ ] Move the fixed trough palette, tree line, and far forest into theme JSON.
- [ ] Add optional world-space regions for forest, meadow, and town, so
      scenery can follow the land as well as road zones.

**Done when** `bake.rs` has no trough-specific branches for scenery.

## Step 5. Stream authored landforms

- [ ] Build near terrain per chunk on the shared `ChunkBaker`.
- [ ] Keep a coarse copy of the whole landform loaded as the backdrop, in
      place of the separate horizon.
- [ ] Use the shared sightline table and distant road, and drop the
      always-loaded flag for trough scenery.
- [ ] Make View distance apply to authored landforms.
- [ ] Compare against the baseline from step 1.

**Done when** Fjord Shelf streams and its long views hold at the lowest View
distance.

## Step 6. Prove it on a second biome

- [ ] Pick one course in a different biome, ideally one that is hard today,
      such as a coast, canyon, or volcano.
- [ ] Draft the landform and road, and review them.
- [ ] Build it out with only shared features.
- [ ] Write down what was missing and feed it back into steps 3 and 4.

**Done when** that course ships without course-specific engine code.

## Step 7. Clear out the old paths

- [ ] Remove the old fjord basin, fjord horizon, and their shader branch once
      nothing uses them.
- [ ] Remove the unused `base_map_height` path, or adopt it.
- [ ] Decide whether `cliffs` crease meshes and the playa and harbour basins
      stay or become landform pieces.
- [ ] Update [world-pipeline.md](world-pipeline.md), [trough.md](trough.md),
      and [earth-shaping.md](earth-shaping.md).

## Step 8. Refresh older courses

Refresh one course at a time, starting where riders will notice most.

- [ ] Rank the courses by how much they would gain.
- [ ] For each, choose a level:
  - **Redress:** same centreline, newer models and scenery. Records stay valid.
  - **Reshape:** new terrain around the same centreline.
  - **Rebuild:** new landform and new road. Records split by course length
    ([course-lessons.md](course-lessons.md) section 20).
- [ ] Keep a short list of what must survive, such as a signature climb or view.
- [ ] Capture before and after from the same views.

## Step 9. Longer routes

- [ ] Generate a throwaway 50 km and 100 km route and measure load time,
      memory, and frame time.
- [ ] Fix whatever grows fastest with length. Likely candidates are the
      full-course `Field`, the sightline bake, and the road and stand-in
      meshes that stay loaded.
- [ ] Fold long routes into a compact area so the same land serves several legs.
- [ ] If loading is still slow, bake terrain and sightlines ahead of time and
      ship them with the course.
- [ ] Check that automatic landmarks, crowds, and pacing still suit a ride of
      several hours. Automatic landmarks stop at 14 today.
- [ ] Consider more than one biome along a single long route.

**Done when** a 100 km test route loads and runs within an agreed budget on a
Steam Deck.

## Open questions

- Which course should prove step 6?
- Should older courses mostly keep their centrelines, or is a rebuild fine?
- What load time and frame rate should a long route meet on a Steam Deck?
- Is this work before or after the Early Access launch in [roadmap.md](roadmap.md)?
