# How a world is built

A one-page map from `route.json` to the picture on screen, and what an author
controls at each step. This page describes the code as it is now. The linked
docs hold the detail and the plans. Proposed next steps are in
[world-transition.md](world-transition.md).

## Overview

```text
route.json + theme JSON + kits
        |
        v
1. Route        parse the centreline and features           pp-course
2. Ground       build Field::height around the road         pp-ground
3. Landmarks    place sites and level pads under them       pp-place
4. Bake         plan meshes, structures, and sightlines     pp-world-mesh
5. Upload       turn plain data into Godot nodes            pp-godot
6. Stream       keep nearby and visible content loaded      pp-world, pp-godot
```

The road comes first. The ground grows outward from it, and nearly everything
else is placed by distance along it and offset to one side. A route with a
`trough` takes a separate path from step 2, described in [trough.md](trough.md).
Endless Road has its own sliding window ([world-chunks.md](world-chunks.md#endless-routes)).

## Steps and controls

| Step | What happens | Route controls | Theme and kit controls |
| --- | --- | --- | --- |
| 1. Route | `Course` parses the file. The stored `centerline` sets elevation and grade | `centerline`, `closed`, `kind`, `theme`, `named_segments` | `lint.max_straight_m` for the linter |
| 2. Ground | `closed_course_field` builds one height function for the whole course | `centerline`, zone `cut_side` and `enclosure`, `rivers`, `water_table_y`, `crossings`, `galleries`, `cliffs`, `branch_roads` | `seed`, `relief`, and the basin styles below |
| 3. Landmarks | Pinned sites go first, then up to 14 automatic ones. Each may flatten a pad | `landmarks` | Theme `landmarks`; kit `pad_radius_m`, `skip_terrain_pad`, `spans_road`, `snap_to_centerline` |
| 4a. Backdrop | Coarse far terrain and the skyline | `horizon_bearing_rad` | `horizon` |
| 4b. Road | Ribbon slices, banking, and surfaces | `kind`, `surfaces`, `road_wear`, `branch_roads` | `road_wear`, `ground_style` |
| 4c. Structures | Water, bridges, tunnels, rails, posts, furniture, crowds, start arch | `rivers`, `water_table_y`, `crossings`, `galleries`, `cliffs`, zone `furniture` and `crowds`, `signs` | `water`, `climate`, `start_arch_id`, `sign_style` |
| 4d. Scatter | Trees, rocks, and grass per 128 m chunk | Zone `scatter_density`, `enclosure`, and `furniture`; landmark `footprint_m` | `scatter` layers |
| 4e. Sightlines | The engine tests what is visible from the road | None. Keep a target within 2,560 m of where it should be seen | None |
| 5. Upload | Nodes are built 5 ms per frame in a hidden tree, then swapped in | None | `ground` colours, `ground_style`, `verge_color`, `sky`, `sun`, `fog`, `atmosphere`, `audio`; kit `props` and `ops` |
| 6. Stream | Chunks and scenery load and unload around the rider | None | Scatter visibility distances |

Field reference: [course.md](course.md), [bridges.md](bridges.md),
[signs.md](signs.md), [coordinates.md](coordinates.md). Theme and kit detail:
[world.md](world.md) and [assets.md](assets.md).

## Ground

`Field::height` is the only ground. Meshes, props, and scatter all sample it.
Later steps override earlier ones.

```text
relief around the road + zone cut_side
  -> village terrace            zone enclosure "village-lane"
  -> basin                      chosen by theme
  -> fade to a 48 m bake        between 96 and 192 m from the road
  -> landmark pads
  -> rivers and water table
  -> bridge notches
  -> tunnel and gallery mounds
  -> cliff faces
  -> portal collar cap
  -> branch roads
```

- `relief` sets hill height, spacing, terracing, snow line, and how far from
  the road the hills rise. `valley_floor_m` adds a flat valley floor.
- Basins are fixed recipes. `ground_style: "salt_playa"` makes a salt flat,
  `"harbour_quay"` with a `water_table_y` makes a harbour, and horizon kind
  `fjord` with a `water_table_y` makes the older fjord basin.
- `ground_style` picks one of the shader branches listed in
  `crates/pp-godot/src/world/terrain.rs`. A new style is an engine change.

See [earth-shaping.md](earth-shaping.md).

## Detail by distance from the road

| Distance | What is there |
| --- | --- |
| Chunks centred within 48 m | 4 m terrain grid |
| Up to 150 m | Pinned landmarks |
| Up to 250 m | Branch road spurs, which cannot be ridden |
| About 288 m | Corridor of detailed chunks, on an 8 m grid farther out |
| 1,200 m past the course bounds | Far terrain on a 64 m grid |
| 5,600 m past the course bounds | Far terrain on a 256 m grid |

Rivers are the one shared feature authored freely in world space.

## Kits

Each file in `godot/kits/` is one landmark. `props` lists models from
`godot/assets/manifests/`. `ops` adds generated content such as fences, walls,
herds, crowds, paving, and `street` frontages. A kit id is what `landmarks`
refers to.

## What stays loaded

| Always loaded | Streamed |
| --- | --- |
| Far terrain, horizon, water, a coarse copy of the road, coarse stand-ins for unloaded chunks, segment arches, signs | Terrain chunks and scatter, full-detail road, bridges, tunnels, rails, furniture, crowds, landmarks |

View distance runs from 512 to 2,560 m and defaults to 1,024 m. It sets how
far full detail reaches. Visible road, bridges, and landmarks stay present out
to 2,560 m at any setting. See [performance-decisions.md](performance-decisions.md).

## Where to look

| Question | Code |
| --- | --- |
| Which route fields exist | `crates/pp-course/src/parse.rs` |
| Which theme fields exist | `crates/pp-theme/src/theme.rs`, `relief.rs` |
| Order of the bake | `crates/pp-world-mesh/src/bake.rs` |
| How the ground is set up | `closed_course_field` in `crates/pp-world-mesh/src/terrain/mod.rs` |
| Height stack | `crates/pp-ground/src/heightfield.rs` |
| Landmark placement and kit ops | `crates/pp-place/src/landmarks.rs`, `kits.rs` |
| Upload and streaming | `crates/pp-godot/src/world/loader.rs`, `upload.rs`, `stream.rs` |
| Shaders | `godot/shaders/` |

If a course needs something this table cannot express, that is an engine
change first. See C9 in [course-isolation.md](course-isolation.md).
