# Authored troughs

A route may carry a `trough` object that describes a glacial landform in world
space, independent of the road. Use it for a fjord or any other landscape whose
walls, valleys, and water have to hold together from across the map. Any course
can use one. [Fjord Shelf](courses/fjord-shelf.md) is the worked example, and
[world-pipeline.md](world-pipeline.md) shows where this path branches off the
shared one.

- Positions are world `x` and `z`. Left, right, and angles follow
  [coordinates.md](coordinates.md).
- Trough heights are metres above `water_table_y`, or above 0 when that is
  absent. The centreline and river points keep their usual absolute heights.
- Open water covers all ground below the waterline.
- The landform is the same in both riding directions.
- Unknown fields are rejected.

## Fields

| Field | Meaning |
| --- | --- |
| `seed` | Seed for shoreline, gully, and highland noise |
| `channels[]` | U-shaped channels, at least one. Each has two or more `stations[]` |
| `peaks[]` | `x`, `z`, `radius_m`, `top_m`. Below 80 m a peak is a rounded skerry. Taller peaks stand only on the plateau outside the main channel |
| `terraces[]` | Levelled ground for villages, farms, quays, and ramps |
| `glaciers[]` | Discs (`x`, `z`, `radius_m`) of ice |
| `meadows[]` | Discs (`x`, `z`, `radius_m`) of open grass kept clear of forest |
| `props[]` | Models placed anywhere on the map |

### Channels

The first channel is the main one. The highland beyond its rim fills the rest
of the map. Later channels only cut into that land, as side arms, glens, and
hanging valleys. Channel ends are rounded, so carry the main channel well out
of view if it should look open to the sea.

| Station field | Meaning |
| --- | --- |
| `x`, `z` | Point on the smoothed channel centreline |
| `half_width_m` | Distance from the centreline to each channel edge |
| `floor_m` | Floor at the centreline. Negative is under water; positive is a dry or hanging valley |
| `left`, `right` | Wall on each side, as seen travelling along the stations |

```text
                                  rim ________ highland
                                /
                               / face
                   shelf     /
                  __________/
                /
               / face
 edge  ______/
    /   apron
 floor
```

| Wall field | Meaning |
| --- | --- |
| `apron_m` | Width of the gentle foot. Must be positive |
| `apron_rise_m` | Height gained over the apron |
| `run_m` | Combined width of the steep face. Must be positive |
| `rim_m` | Height of the rim above the channel edge. At least `apron_rise_m` |
| `shelf_m` | Optional width of a bench partway up the face |
| `shelf_rise_m` | Height of that bench above the channel edge |

The channel edge is near the waterline for a deep floor and about 4 m above a
dry floor. Noise moves the shoreline and varies the rim height, so fit the road
to the sampled land with `TroughLand` in `crates/pp-ground/src/trough.rs`.

### Terraces

| Field | Meaning |
| --- | --- |
| `x`, `z` | Centre |
| `half_length_m`, `half_width_m` | Half size along and across the axis |
| `heading_deg` | Direction of the long axis, from +X toward +Z |
| `top_m` | Surface height |
| `blend_m` | Width of the blend back into the land |
| `tilt` | Optional rise per metre across the axis, toward the right of the heading |
| `fill_only` | Only raise low ground, as a river delta does |

### Props

| Field | Meaning |
| --- | --- |
| `id` | Asset id from `godot/assets/manifests/` |
| `x`, `z` | Position, at any distance from the road |
| `yaw_deg` | Rotation about +Y |
| `scale` | Uniform scale, default 1 |
| `y` | Optional fixed height. Without it the prop sits on the ground |
| `clear_m` | Radius kept clear of scattered trees and rocks |
| `pad_m` | Radius of ground levelled under the prop |

## Engine path

| Stage | Code | Behaviour |
| --- | --- | --- |
| Parse | `crates/pp-course/src/trough.rs` | Validates the object; `Course::trough()` exposes it |
| Landform | `crates/pp-ground/src/trough.rs` | `TroughLand` carves the channels from a highland and adds buttresses, couloirs, ledges, and forest cover |
| Road and streams | `crates/pp-ground/src/trough_road.rs` | `TroughGround` bends the land toward the road, cuts the bed, opens gorges under bridges, throws a rock spur over each tunnel, and settles every river into a gully |
| Bake | `crates/pp-world-mesh/src/trough/` | One resident set: adaptive terrain, water, streams and spray, far forest, roadside furniture, seated props, and detail textures |
| Draw | `crates/pp-godot/src/world/trough.rs` | Uploads that set under `Terrain/Trough` and feeds the live sky to its shaders |
| Shaders | `godot/shaders/trough_*` | Rock, turf, snow, and ice; water that reflects the walls; flowing streams and falls; shared haze and far shadows |

Ground height is built in this order:

```text
landform -> broad grading toward the road -> tunnel spurs -> road bed
  -> bridge openings -> prop pads -> stream gullies
  -> limited tunnel mounds -> portal collar cap -> branch roads
```

## How other route and theme fields behave

| Input | On a trough course |
| --- | --- |
| `crossings`, `galleries`, `signs`, segments, zone `crowds` | Shared with other courses. See [bridges.md](bridges.md) for ground under decks |
| `rivers` | Settled onto the ground and cut into gullies. `water_y` is an upper limit. `valley_width_m` sets the gully width. Steep reaches become whitewater and falls with spray |
| `branch_roads` | Graded and drawn, without their furniture |
| Zone `furniture` | Picks a trough roadside style, listed below |
| Zone `enclosure`, `cut_side` | Do not shape the ground |
| `landmarks` and theme landmarks | Skipped, including herds. Use `props` |
| `cliffs` | Do not shape the ground, but their crease meshes are still placed. Leave them out |
| `horizon_bearing_rad` and theme `horizon` | Skipped. The landform is the horizon |
| Theme `relief` | Only `snow_line_m` is used |
| Theme `scatter` | Near scatter, filtered by forest cover, clearings, streams, and structures |
| Theme `water` | `deep_color` and `bank_color` tint the water |
| `ground_style: "fjord_turf"` | Turns on `nordic_style` in `road_asphalt.gdshader`: grey granite asphalt, a yellow centre line, dashed edge lines, frost repairs, and a narrow gravel shoulder |

The terrain palette, far forest, and the tree line at 560 m are
fixed in code and shaders. A different biome needs changes there.

## Roadside

Zone `furniture` picks the style and the ground picks the side.

| `furniture` | Drawn as |
| --- | --- |
| `guardrail` | Steel W-beam rail |
| `timber-rail` | Timber rail |
| `pass-bollards` | Upright granite guard stones on a rubble kerb |
| `parapet` | Coursed granite wall with coping |
| `stone-wall`, `snow-fence` | Dry-stone wall |
| `wood-fence` | Roundpole fence (skigard) |
| `quay-wall` | Timber quay deck over a granite wall, with a paved footway opposite |
| `snow-poles` | Snow poles |
| `town-lamps`, `paved-street` | Nothing |

Barriers stand on the downhill side and only where the ground drops away.
Fences and walls stand on the uphill side on gentle ground. The quay faces the
water. Open stretches get delineator posts.

## Loading

The whole terrain, water, forest, props, road, and structures are baked at load
and stay resident, because other legs of the route remain in view. Streamed
chunks carry only near scatter, so the view distance setting affects only that.
Cost grows with the size of the map. Lessons from building with this path are
in [course-lessons.md](course-lessons.md) section 26.
