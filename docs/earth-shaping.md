# Earth shaping

> **Status:** not closed. E1, E2, E3, E4, E5, and E7 landed. E6 stays
> open. Built-in river **planforms** were re-authored as world-length,
> downhill runs in `route.json` ([course-lessons.md](course-lessons.md)
> section 23); **crevasse/gorge world length** (E8 remainder) is still
> open. **Tunnel continuity** (E9) landed: solid floor deck + front apron on
> `pp_rock_tunnel_*`, exact per-portal `TunnelPortal` frames, post-cliff
> `with_portal_collar_cap`, and `±10.5 m` portal `1 m` subdivision. **Cliff face** (E10) wiring
> landed: optional `cliffs` in course JSON, parse, reverse, and
> `closed_course_field` calls `set_cliffs` after gallery fill. A draft
> face sits on Penguin Pass `cliff-cut-traverse`. **Open:** visual
> review of that face. For large natural cliffs, prefer an authored
> [trough](trough.md) ([section 1.5](#15-authored-troughs)).
> Course load stays non-blocking. `Field::height` stays the ground
> authority.

Yes: land shaping needs a dedicated pass. Rivers, tunnels, bridges,
village terraces, landmark pads, and branch roads already carve or fill
the same heightfield, but each feature owns a private blend, a private
road-keep radius, and in one case a private mesh hole. That is why a
river can read as a raised strip, and why a rock tunnel needed a mound,
a portal hole, a 1 m subdivider, and a roadbed sample mask.

Godot does not ship a course terrain sculptor. Godot draws the mesh
that `pp-world-mesh` bakes from `Field::height`. Earth mapping stays in
`pp-ground`. Water pixels can move toward Godot later; the cut that
exposes that water stays here.

Related specs:

- [world-pipeline.md](world-pipeline.md) — overview of the whole build
- [world.md](world.md) — `Field::height`, rivers, galleries, chunks
- [trough.md](trough.md) — landforms authored before the road
- [bridges.md](bridges.md) — bridge sizes and the cuts under them
- [course-height.md](course-height.md) — stored `[x, y, z]` centreline and derived ride grade
- [course-lessons.md](course-lessons.md) — water tables, tunnels, notches
- [godot-adoption.md](godot-adoption.md) — what Godot can own
- [game.md](game.md#non-blocking-course-loading) — two-phase load
- [world-building.md](world-building.md) — crate owners

Look of banks, portal mouths, and shorelines is visual work and waits
for `grok-5-beta-high`. This plan is the height, tunnel, cliff, and
hole contract.

---

## 1. What is there now

The ride stands on one function, `Field::height`. Near the road that is
the exact formula. Farther out it fades to a coarse bake. Every chunk
detail level is supposed to call that same function.

### 1.1 Height stack

`Field::height` today is a pipeline of special cases, in this order:

```text
relief + road bed + directed cut_bias + village terrace
  -> fjord, playa, or harbour basin
  -> fade to the 48 m bake (96–192 m from the road)
  -> landmark pads
  -> rivers / water table
  -> bridge notches / viaduct gorges
  -> gallery mounds (rock tunnel roof, avalanche cliff)
  -> cliff faces (course JSON)
  -> slope faces (optional tests / future `slopes`)
  -> portal collar cap
  -> branch roads
```

Courses with a `trough` use the separate stack in
[section 1.5](#15-authored-troughs).

**Pre-road base map (M2).** [`relief::base_map_height`](../crates/pp-ground/src/relief.rs)
and [`Field::base_map_height`](../crates/pp-ground/src/heightfield.rs) use the same
sidehill, bowl, ridged far relief, terrace, and detail stack as road relief, anchored at
[`relief::BASE_MAP_DATUM_M`](../crates/pp-ground/src/relief.rs) instead of centreline Y.
Earth operators above stay on live `Field::height`. Ride elevation and grade
come from the stored centreline ([course-height.md](course-height.md)). No
shipped generator reads the base map.

**Alluvial valley floor (theme relief).** When `godot/themes/<stem>.json`
sets optional `relief.valley_floor_m`, both live relief and
[`relief::base_map_height`](../crates/pp-ground/src/relief.rs)
clamp low ground to a flat plain near that elevation and fade bowl, sidehill,
and far ridged relief back in with `relief.foothill_rise_m` metres of vertical
rise above the floor. Near the floor reads as meadow alluvium; mid rise reads as
rolling foothills; full mountain stack returns farther uphill. Biomes without
`valley_floor_m` keep the legacy bowl-and-sidehill stack unchanged.

`bake_surface` now stores pre-feature relief only. `height_exact`
applies pads, rivers, notches, gallery mounds, cliff faces, and branch
roads on that exact relief. `height` fades the relief base to the coarse
bake, then applies the same operators. Near the road the two agree. Farther
out `height` uses the fade; `height_exact` stays on the exact formula.

### 1.2 Operators already in `pp-ground`

| Operator | File | Earth action | Mesh action |
| --- | --- | --- | --- |
| Road bed and banks | `relief.rs`, `roadbed.rs` | Conform to the centreline; cap bank slope | Skip or sink quads under the tread |
| Trail sink | `relief.rs` | Drop the bed under the ribbon | 1 m split near the tread |
| Directed cut / fill | `zones.rs`, `relief.rs` | Raise a hillside or open a valley | None |
| Village terrace | `village.rs` | Level a shelf off the carriageway | None |
| Basins | `zones.rs` | Sink the loop interior for fjord, playa, and harbour themes | None |
| Landmark pads | `village.rs` | Flatten a disk; keep the road | None |
| Rivers | `hydro.rs` | Carve a U-channel; optional water-table basin | None. Water is a separate mesh |
| Bridge notches | `hydro.rs` | Cut under the deck; wide spans become gorges | None |
| Rock tunnel | `gallery.rs` | **Fill** via `Field::fill` (`with_gallery_mounds`) over the road | **Hole** via `Field::in_terrain_hole` at the portal doorway |
| Avalanche gallery | `gallery.rs` | Fill an uphill cliff; keep the roadway | None |
| Cliff face | `cliff.rs` | Authored face via `Field::cliff`: slope limit, toe, crest | Authored `pp_cliff_*` crease meshes |
| Slope face | `slope.rs` | Designed face via `Field::slope`; shares rise math with cliff | None today |
| Portal collar cap | `gallery.rs` | Trim overhanging ground above tunnel portals | None |
| Branch roads | `field_branch.rs` | Grade a side road into the carved ground | Separate ribbon |

Tunnels and rivers are opposite earth jobs. A tunnel **adds** ground
over the road. A river **removes** ground and lays a water surface in
the cut. Both need the same vocabulary: cut, fill, hole, protect,
tunnel, cliff.

`Field::height` is a heightfield: one Y per XZ. It cannot hold a roof
and a floor at the same XZ. A tunnel is a continuous tube — roof,
walls, floor — and that interior is the authored `pp_rock_tunnel_*`
mesh. The heightfield fills the mountain over the road and must meet
the wing-walls. Terrain stays continuous around the portal masonry.
A punched hole is leftover for the doorway the heightfield cannot
close. The tunnel is the continuous tube around that masonry.

### 1.3 Mesh holes today

`build_chunk_mesh` already knows two holes:

- Road and trail: terrain under the tread is left out or sunk so the
  ribbon sits on the bed.
- Rock-tunnel portals: after a local 1 m split, quads inside
  `Field::in_terrain_hole` are skipped so the stone mouth stays open.
  That hole query still uses the same portal doorway as
  `in_tunnel_portal_hole`. Hole is leftover for that doorway, where a
  heightfield cannot express the opening. It is not the tunnel.

Rivers have no mesh hole. The heightfield is carved, and a water mesh
is uploaded on top. If the carve, the water Y, and the 4 m grid
disagree, the rider sees dirt over water, a floating ribbon, or a
raised aqueduct. Tunnel work already learned that a coarse skip leaves
jagged holes; rivers never got that lesson.

### 1.4 Why rivers and tunnels both look unfinished

**Rivers.** Godot draws the water from resolved centreline data. Built-in
river centrelines were re-authored as spatial splines that cross each
bridge and stay downhill through resolve; the remaining length miss is
**crevasses and gorges** that still open and close only around viaduct
decks. A river is course/world owned and must run its natural length
through the land. See [course.md](course.md) and
[course-lessons.md](course-lessons.md).

**Crevasses and gorges.** Bridge notches and viaduct ravines currently
cut a pit around the deck. A crevasse needs its full open and closed
length through the world, so the crossing spans a landform that already
exists.

**Tunnels.** The Figure-8 lessons in [course-lessons.md](course-lessons.md)
are a list of earth exceptions: drop interior tunnel samples from the
roadbed, raise a mound, keep portal masonry clean, subdivide the mouth,
skip only the doorway. Fill is `Field::fill`. Hole is
`Field::in_terrain_hole`. On the paved ribbon (`FLAT_M`), relief uses
nearest-segment road height so a Gaussian blend cannot leap the interior
gap and raise the open portal approach. Approach and gallery road-keeps
stay on `protect.rs`. The tube itself is still the authored
`pp_rock_tunnel_*` mesh. The heightfield cannot be that tube: one Y
per XZ cannot be both roof and floor. E9 closed the gaps around the
portal masonry with exact portal frames and a collar cap.

**Cliffs.** A heightfield cliff is a steep slope. The `cliffs` operator
suits a short rock cutting beside the road. Rows of `pp_cliff_*` meshes
read as props over any real distance, so build large cliffs as terrain
with a [trough](trough.md) ([course-lessons.md](course-lessons.md)
section 26). `Field::cliff` names the face: slope
limit, toe, and crest, applied after gallery mound fill. `Field::slope` owns the same toe-to-crest rise for designed slopes without course JSON. The face
follows the local road, fill stays outside the toe, and terrain quads
beside the face split to 1 m so a coarse triangle cannot climb onto
the carriageway. The face follows an S-curve on a short toe-to-crest
run: low at the road, steep through the cut, then rounded down onto
the packed granite tops.
Past the crest the fill holds a back bench into the hill instead of
dropping to natural ground. Authored faces pack `pp_cliff_granite_a`,
`pp_cliff_granite_b`, and `pp_cliff_granite_c` crease meshes outside
the toe, with varied yaw and height. The same random pack runs
through the along-road taper at both ends, planted at road height and
scaled so the face mesh buries most tops. Avalanche galleries still fill
an uphill cliff through `Field::fill`.

**Interactions.** Order matters. A river under a bridge, a pad beside a
creek, a tunnel over a lower road, a branch road across a bank: each
pair is handled inside one operator’s protect radius. `protect.rs`
owns river road-carve weight, pad road-keep, water-table road-keep,
viaduct road-keep, avalanche gallery road-keeps, and branch main-road
protect. Tunnel mound fill still uses its own approach clearance.

### 1.5 Authored troughs

A route with a `trough` object replaces this stack. The landform is
described in world space first, as channels carved from a highland, and
the road is fitted into it. `Field::height` remains the authority.

```text
landform -> broad grading toward the road -> tunnel spurs -> road bed
  -> bridge openings -> prop pads -> stream gullies
  -> limited tunnel mounds -> portal collar cap -> branch roads
```

`trough.rs` owns the landform and `trough_road.rs` works the road into
it. Zone `cut_side`, village terraces, basins, and `cliffs` have no
effect there. See [trough.md](trough.md).

---

## 2. Target contract

One height function. One hole function. Named earth actions.

### 2.1 Actions

| Action | Meaning | Examples |
| --- | --- | --- |
| **Conform** | Pull ground to a designed surface | Road bed, branch road, village shelf, pad |
| **Cut** | Lower ground; never raise it | River channel, water-table basin, bridge notch, gorge |
| **Fill** | Raise ground; never bury a protected corridor | Tunnel roof, avalanche cliff |
| **Tunnel** | Continuous tube: roof, walls, floor. Fill the mountain over the road. Terrain stays continuous around the portal masonry and meets the wing-walls. The heightfield cannot hold roof and floor at the same XZ; the tube interior is the authored `pp_rock_tunnel_*` mesh | Rock tunnel |
| **Cliff** | Named face: slope limit, toe, crest. A heightfield cliff is a steep slope. `pp_cliff_*` meshes dress short cuttings; large cliffs belong in the landform | Cut hillside, avalanche gallery cliff |
| **Hole** | Leftover: omit terrain triangles only where a heightfield cannot express the opening | Road tread, tunnel doorway the heightfield cannot close, later a river channel if the cut alone cannot expose water |
| **Protect** | A corridor that later actions may not break | Carriageway, tunnel approach, bridge deck |

A new landmark or water feature picks an action. It does not add a
seventh private blend with a new keep radius unless the protect table
cannot express it.

### 2.2 Invariants

1. `Field::height` is the only ground the mesh, scatter, pads, docks,
   and audio may sample. `height_exact` is the same operator stack on
   exact relief, without the far-bake fade.
2. The far bake stores pre-feature relief. `height()` applies every
   operator after the fade.
3. Cut never raises. Fill never drops a protected road. Water never
   sits above the bank that is supposed to contain it, and water never flows
   uphill: from upstream to downstream, resolved `water_y` must not increase.
4. A river is the lowest point in its corridor. Earth is cut down to
   expose a water surface that sits slightly under the bank lip. A
   `water_table_y` lake is one flat surface; inlets join at or above it,
   outlets leave at or below it. Hills in the path are cut so the channel
   stays at or below the upstream water surface (culverts and tunnels only
   when exit height is at or below entry). Per-point bank clamp alone is
   insufficient—the resolved ribbon must stay monotonically non-increasing
   downstream.
5. A tunnel is fill plus continuous terrain around a tube. The tube is
   roof, walls, and floor. Fill raises the mountain over the road.
   Terrain stays continuous around the portal masonry and meets the
   wing-walls. `Field::height` is a heightfield, one Y per XZ, so it
   cannot hold a roof and a floor at the same XZ. The tube interior is
   the authored `pp_rock_tunnel_*` mesh. Hole remains only for the
   doorway the heightfield cannot close. The approach road stays
   protected. Interior tunnel samples stay out of the roadbed when a
   higher road crosses above.
6. Mesh holes are a `Field` query, the same way portal holes are today.
   Coarse quads that touch a hole subdivide first. Hole is leftover for
   an opening the heightfield cannot close.
7. Course pick still bakes on a worker and uploads under the frame
   budget. Earth shaping must not add a blocking load.
8. A cliff is a named `pp-ground` face: slope limit, toe, and crest.
   A heightfield cliff is a steep slope. Keep `pp_cliff_*` meshes to
   short cuttings and shape large cliffs in the landform.

### 2.3 What stays out of this plan

- Godot terrain plugins and editor sculpt tools. The world is generated
  from the course, not painted in the editor.
- Moving `Field::height` into Godot. Scatter, docks, and tests need the
  Godot-free field.
- Rewriting shipped `route.json` bytes, v1 `generate` fingerprints, or
  `chunk_seed`.
- Photoreal water or Forward+ as a requirement for a correct cut.

---

## 3. Slices

One concern per slice. Shared `Field` files run in order. Visual bank
and portal look waits for Grok 5 after the height contract is true.

| Id | Slice | Result | Review |
| --- | --- | --- | --- |
| **E1** | One ground function | **Done.** `bake_surface` stores pre-feature relief. `height_exact` applies the full operator stack on that exact relief. `height` fades relief to the bake, then applies the same operators. | `CRATE=pp-ground ./x test` |
| **E2** | Protect table | **Done.** `protect.rs` owns river road-carve weight, pad road-keep, water-table road-keep, viaduct road-keep, avalanche gallery road-keeps, and branch main-road protect. Operators call that table. | Unit tests for each corridor |
| **E3** | River cut | **Done** for the local channel: resolved `water_y` sits under adjacent ground, the bed is the low point, lakes stay lakes, and the ribbon is monotonically non-increasing downstream (cut hills; do not climb the slope). Re-authored built-in river planforms exercise this; gorge **length** is separate (E8). | Hydro tests; Millbrook / Redrock / Penguin Pass shots |
| **E4** | Water draw | **Done.** `pp-world-mesh` emits plain water descriptors. Godot builds the mesh on upload and shades with `river_water.gdshader`. | `./x smoke`, water shots |
| **E5** | Tunnel fill and hole | **Done.** `Field::fill` names gallery and tunnel mound fill (`with_gallery_mounds`). `Field::in_terrain_hole` is the mesh skip query. Avalanche and gallery road-keeps stay on `protect.rs`. The leftover hole is the doorway only; its along-road span was later tightened. | Existing gallery tests; tunnel shots |
| **E6** | Optional river hole | Open. Add a channel hole only if the cut still leaves dirt over water. | Shots at village creek and bridge mouths |
| **E7** | Cross features | **Done.** Height stack agreement, pad beside creek, river under a bridge notch, tunnel over a lower road, and branch road across a river bank have tests. Interior tunnel samples stay out of the roadbed so the upper road stays clear. The main road stays protected while a branch grades into carved bank ground. | `CRATE=pp-ground ./x test` |
| **E8** | World-length rivers and crevasses | **Partial.** River planforms in built-in `route.json` are re-authored as world-length, downhill centrelines through each crossing. **Open:** crevasse/gorge world length (viaduct notches that still open and close around the abutments). | Course and world docs; crevasse carve work; bridge left/right aerials |
| **E9** | Tunnel continuity | **Done.** `pp_rock_tunnel_bay` and `pp_rock_tunnel_portal` carry a solid weathered-stone floor deck and front threshold apron beneath the alpha-faded road shoulder (`±2.97..3.95 m`). `GalleryMound` stores exact per-portal `TunnelPortal` facade frames; `with_portal_collar_cap` runs after cliffs/slopes so overhanging hills cannot hover above the portal masonry and expose sky; `in_tunnel_portal_subdivide_zone` spans `±10.5 m` across the full wing-walls; overburden fill uses an organic dome instead of a flat `14 m` loaf. | Tunnel shots from outside and inside; gallery tests |
| **E10** | Cliff and slope face | **Partial.** Wiring done: optional `cliffs` on course JSON, parse and reverse in `pp-course`, `cliffs_for_course` and `set_cliffs` in `closed_course_field` after gallery fill. `Field::cliff` names the authored face inside a span band (no distant `base_y` fallback). `Field::slope` and `slope.rs` own the shared S-curve rise. `pp_cliff_*` meshes dress the face. A draft face sits on Penguin Pass `cliff-cut-traverse`. **Open:** visual review of that face. | Cliff shots; ground tests |

Suggested remaining order: **E8** crevasse/gorge length (river planforms
are in `route.json`), then **E10** review of the authored cliff, then
**E6** only if shots still show dirt over water. Hole stays leftover.

Do not start E8 by treating a bridge stub as the river. If a shipped
`water_y` sits above the land, the engine clamps or the cut deepens.

---

## 4. Load and owners

| Job | Owner |
| --- | --- |
| Height, cut, fill, tunnel, cliff, protect, hole queries | `pp-ground` |
| Chunk mesh, portal/road/channel skip | `pp-world-mesh` |
| Water mesh and shader | `pp-godot` |
| Upload under the frame budget | `pp-godot` loader |

Workers still emit `Send` data. Godot nodes still build on the main
thread. A denser portal or channel subdivider stays inside the existing
chunk bake.

---

## 5. Review gate

1. `Field::height` at a river, a tunnel mouth, a bridge notch, and a
   village pad matches the documented stack.
2. No cut raises ground. No fill buries a protected road.
3. Course pick keeps menus, trainer polling, and audio live.
4. `./x typecheck`, `./x lint`, owning crate tests, `./x smoke`.
5. `./x shots` after a carve, hole, or water-draw change.
6. Update [world.md](world.md) and [course-lessons.md](course-lessons.md)
   in the same change as the behaviour.
7. Locked promises stay locked: shipped routes, v1 generate, `chunk_seed`.
