# Harbour kit

> **Status:** Implemented. All owned meshes (`pp_harbour_warehouse`, `pp_harbour_crane`, `pp_fish_market`, `pp_harbour_beacon`, `pp_cargo_bollard`, `pp_harbour_lime_1`) are exported under `godot/assets/penguin-pass/models/`, registered in `godot/assets/manifests/harbour.json` and `trees.json`, and wired into `godot/kits/` and `godot/themes/harbour.json`.

This file owns the working-port mesh and kit set for
[Harbour Crit](harbour-crit.md) (`harbour_crit`, theme stem `harbour`).
[Tidewater Headland](tidewater-headland.md) reuses
`pp_harbour_warehouse` on kit `harbour_front`. Spec the warehouse once
here. Do not author a second warehouse for the coast course.

Binding references: [art-direction.md](../art-direction.md),
[blender-assets.md](../blender-assets.md), [assets.md](../assets.md),
[world.md](../world.md), [course-design.md](../course-design.md),
[jungle-kit.md](jungle-kit.md) as the kit-planning pattern,
[harbour-crit.md](harbour-crit.md),
[tidewater-headland.md](tidewater-headland.md). Millbrook riverside-town
meshes reused on the quay are listed in [assets.md](../assets.md).

This planning file does not add a generator, route JSON, theme, kit,
mesh, shader, or catalog row. It does not edit
[harbour-crit.md](harbour-crit.md),
[tidewater-headland.md](tidewater-headland.md),
[assets.md](../assets.md), or any other doc.

## Purpose and harbour identity

**Working temperate harbour town.** Brick warehouses, a cargo crane
weenie, a covered fish hall, a short mole-head light, quay bollards,
and an upright street lime. The rider stays on quay cobble and brick.
Harbour water sits on the open side. The crane reads from the Inner
Quay start cone. The warehouse reads on the terrace.

Harbour Crit never leaves the port. Tidewater Headland leaves a harbour
and takes the strand; its lighthouse, beach huts, dune grass, and
coastal pines stay on that course. This kit does not author those
coast meshes.

Street trees on this quay are upright temperate shade trees. Willows
(`pp_willow_1`, `pp_willow_2`) and alpine pines (`pp_pine_*`) stay off
harbour streets and the Fish Quay dock.

## Binding docs and worker rules

| Role | Who | Owns |
| --- | --- | --- |
| Meshes, Blender scripts, textures, preview judgement | Mesh author for that pass | `tools/models/<id>.py`, glTF, shared material PNGs, `tools/models/previews/` |
| Manifest rows, kit JSON, theme scatter, `docs/assets.md` credits | Coding workers after a mesh is accepted | `godot/assets/manifests/*.json`, `godot/kits/*.json`, `godot/themes/harbour.json` |
| This planning file | Planning slice | `docs/courses/harbour-kit.md` |

> The per-model worker splits in this plan are historical. Current practice
> allows a related family in one pass and shows the user a draft first
> ([`.cursor/rules/do-the-work.mdc`](../../.cursor/rules/do-the-work.mdc)).

Rules:

- Mesh authoring is **Grok 5**. One model or related family per pass; keep draft and final apart.
- **One id per pass.** Each new mesh owns one
  `tools/models/<id>.py`. A later worker may import helpers from an
  earlier sibling script read-only. It must not rewrite that sibling
  file.
- **Draft, then final.** The draft pass blocks the silhouette, buried
  foundation or roots, required parts, and any new shared texture that
  id authors. The final pass adds lattice, trim, secondary form, and
  weathering on the same id and the same script. A final pass does not
  start until that id's draft is accepted.
- Two workers never edit the same script path in the same wave.
- Mesh workers do not edit manifests, kits, or theme JSON. Coding
  registers an accepted export after the pictures look right.
- A landmark layout that uses existing kit ops does not add a Godot
  composer. Existing ops only: `props`, `connect_road`,
  `connecting_road`, `crowd`, `fence_run`, `reeds_cluster`,
  `prop_variants`, `curb_prop`, `sidewalk_strip`, `plaza_pad`,
  `river_dock`.
- Follow [blender-assets.md](../blender-assets.md): Blender Z-up,
  1 unit = 1 m, `Z = 0.0` is the ground line, buried skirts,
  doorway sub-stairs, smooth shading by default, shared
  material-named textures, `origin_at_base: false`, `lift_m: 0.0`.
- Keep linear `COLOR_0 >= 0.27` (sRGB `>= 0.55`) and albedo luminance
  `0.18..0.88` per [art-direction.md](../art-direction.md).

## Owned mesh ids

Harbour kit owns these ids. Tidewater Headland may pin
`pp_harbour_warehouse`. It does not own that mesh.

| Id | Role | Script | Family | Kind |
| --- | --- | --- | --- | --- |
| `pp_harbour_warehouse` | Working quay shed, brick and timber | `tools/models/pp_harbour_warehouse.py` | `harbour.json` (new) | `building` |
| `pp_harbour_crane` | Cargo crane weenie on the mole | `tools/models/pp_harbour_crane.py` | `harbour.json` | `prop` |
| `pp_fish_market` | Covered market hall on the west quay | `tools/models/pp_fish_market.py` | `harbour.json` | `building` |
| `pp_harbour_beacon` | Working harbour light on the mole head | `tools/models/pp_harbour_beacon.py` | `harbour.json` | `prop` |
| `pp_cargo_bollard` | Quay furniture beside `pp_quay_wall` | `tools/models/pp_cargo_bollard.py` | `harbour.json` | `prop` |
| `pp_harbour_lime_1` | Harbour shade / dock / street tree | `tools/models/pp_harbour_lime_1.py` | `trees.json` | `tree_broadleaf` |

`pp_harbour_lime_1` is the missing harbour shade tree that
[harbour-crit.md](harbour-crit.md) names only as “harbour shade tree”.
It is a temperate small-leaved lime: upright oval crown, visible
trunk, no weeping habit. Rejected alternate id: `pp_plane_1`.

## Draft harbour palette

Hex values are draft mesh targets. They are not theme JSON and not an
[art-direction.md](../art-direction.md) lock.

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Harbour brick | `#8E4A3A` | Warehouse and fish-hall walls |
| Brick grout | `#C4B09A` | Mortar joints, readable at 1280×800 |
| Quay stone | `#8A8478` | Plinths, dock cheeks, beacon footing |
| Harbour timber | `#8A6238` | Warehouse doors, hall posts, dock boards |
| Corrugated roof | `#6E767C` | Warehouse and hall roofs |
| Forged iron | `#4A5056` | Crane, beacon gallery, bollard, straps |
| Lamp glass | `#E6D7A8` | Beacon lamp house |
| Lime bark | `#8B8174` | `pp_harbour_lime_1` trunk |
| Lime foliage | `#5E8A3E` | Lime crown cushions |
| Cool shadow tint | `#314556` | Eaves, crane undersides, quay shade |

## Shared textures

Name every new tileable PNG after the surface material. Check
`godot/assets/penguin-pass/textures/` first. Reuse an existing PNG
when the surface already matches. Load reused files read-only. Guard
new files with `if not os.path.exists`. Standard maps stay `512×512`.

### Author on first accepted draft

| File | Authoring mesh | Used by |
| --- | --- | --- |
| `stone_harbour_brick.png` | `pp_harbour_warehouse` draft | Warehouse, fish market |
| `stone_harbour_quay.png` | `pp_harbour_warehouse` draft | Warehouse plinth and dock, fish-market plinth, beacon footing |
| `wood_harbour_timber.png` | `pp_harbour_warehouse` draft | Warehouse doors and dock, fish-market posts and boards |
| `roof_harbour_corrugated.png` | `pp_harbour_warehouse` draft | Warehouse roof, fish-market roof |
| `bark_lime.png` | `pp_harbour_lime_1` draft | Lime trunk and roots |
| `foliage_lime.png` | `pp_harbour_lime_1` draft | Lime crown cushions |

### Reuse existing material PNGs

| File | Use |
| --- | --- |
| `mat_forged_iron.png` | Crane iron, beacon gallery and lamp cage, bollard, warehouse straps and dock fittings |
| `street_lamp_glass.png` | Beacon lamp panes, warehouse and hall windows |
| `mat_granite_flagstone.png` | Optional yard slabs inside kits, not a warehouse wall |
| `mat_granite_curb.png` | Kit paving edges if a later kit wants Millbrook curb |
| `road_cobble.png` | Kit connecting roads only; not a mesh albedo |
| `road_brick.png` | Kit connecting roads only |
| `reeds_foliage.png` / `reeds_cattail.png` | `pp_reeds` at the dock; no new reed mesh |
| `dock_boat_hull.png` | `pp_dock_boat` if the lake boat still reads |

Do not mint `pp_harbour_warehouse_brick.png` or any other per-asset
texture name. Do not reuse `mat_alpine_stone.png`,
`mat_alpine_roof_slate.png`, `mat_willow_bark.png`,
`mat_willow_foliage.png`, `pine_bark.png`, or `pine_foliage.png` as
harbour identity surfaces.

## Mesh specs

Planning targets below are the authoring contract. After export,
coding pastes measured AABB, triangles, height, and footprint from
the glTF. Do not guess those measured fields.

Hero architecture floor: **2,000–8,000** triangles. Broadleaf trees:
**2,200–3,800**. Small roadside props: **300–1,200**. Buildings bury
plinths **−1.20 m to −2.00 m** and carry doorway sub-stairs. Tall
trees bury roots **−2.00 m to −2.40 m**. Small props bury footings
**−0.80 m**. See [blender-assets.md](../blender-assets.md).

### `pp_harbour_warehouse`

Harbour kit **owns** this mesh. Tidewater `harbour_front` reuses the
same export. Spec it once here.

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_harbour_warehouse.py` |
| Family | `godot/assets/manifests/harbour.json` |
| Kind | `building` |
| Height | `13.40 m` ridge above `Z = 0` (heroic working shed; Millbrook shops sit near `10.4 m`) |
| Footprint | radius `9.20 m`; plan about `16.4 m` along the quay by `11.2 m` deep |
| Buried depth | plinth `−1.80 m`; loading-dock cheeks and sub-stairs to the same plane |
| Tris | draft `4,800–5,800`; final `5,800–7,200` |
| Silhouette | Long brick shed, deep eaves, raised loading dock on the quay face, timber sliding doors, low corrugated roof. Reads as a working store, not a shopfront and not Millbrook `pp_town_hall`. |
| Textures | Authors `stone_harbour_brick.png`, `stone_harbour_quay.png`, `wood_harbour_timber.png`, `roof_harbour_corrugated.png`. Reuses `mat_forged_iron.png`, `street_lamp_glass.png`. |
| Kit use | Harbour Crit kit `harbour_warehouse` at `1 360 m` and `1 720 m`. Tidewater kit `harbour_front` after the warehouse **draft** is accepted. |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Plinth | Battered quay-stone base from `Z = 0` down to `−1.80 m`, closed bottom, continuous stone UVs | Chamfered cap, damp-base `COLOR_0`, worn corners |
| Brick walls | Four walls with readable brick/grout scale, recessed openings | Quoins, lintels, sills, iron wall ties, weathering |
| Timber doors | Quay-face sliding cargo doors and one street door, timber grain along the boards | Iron straps, rollers, recessed jambs, threshold |
| Roof | Corrugated slab with real thickness, ridge, and eaves | Exposed rafters, bargeboards, gutter, ridge cap |
| Loading dock | Raised timber deck on the quay face, stone cheeks | Fenders, bollard stubs on the dock lip, worn board edges |
| Sub-stairs | Street door and dock steps continue below `Z = 0` to `−1.80 m` (`0.18–0.22 m` risers, `0.28–0.34 m` treads) | Cheek walls / stringers, continuous UVs |

Draft must already sit on a 35° test slope with the quay door facing
downhill. Final does not invent a new footprint.

### `pp_harbour_crane`

Act 1 weenie. `horizon_bearing_rad` on Harbour Crit points at the
East Mole crane. The silhouette must read from the Inner Quay start.

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_harbour_crane.py` |
| Family | `godot/assets/manifests/harbour.json` |
| Kind | `prop` |
| Height | `28.50 m` to the jib head above `Z = 0` |
| Footprint | radius `8.40 m` including counterweight swing; base pad about `6.4 m` square |
| Buried depth | base pad and footings `−2.00 m` |
| Tris | draft `2,400–3,600` blocking masses; final `5,200–7,400` lattice and trim |
| Silhouette | Portal or slewing cargo crane: heavy base, vertical mast, long jib over the water, hanging hook/cable mass, rear counterweight. Not a lattice radio mast and not a lighthouse. |
| Textures | Reuses `mat_forged_iron.png`, `stone_harbour_quay.png`. Optional `wood_harbour_timber.png` on the cab floor. |
| Kit use | Harbour Crit kit `harbour_crane` at `40 m` vista and `980 m` mole hero |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Base | Solid quay-stone / iron pad from `Z = 0` to `−2.00 m`, closed footing | Chamfered pad, rail stubs, access ladder mass |
| Mast | Vertical iron tower, readable width at 300 m | Lattice members, platforms, cab box |
| Jib | Long boom with a clear harbour reach | Lattice boom, sheaves, trolley |
| Hook / cable mass | Visible cable drop and hook block so the crane reads as cargo gear | Hook, block, short cable coil; no hair-thin wire |
| Counterweight | Rear mass opposite the jib | Iron box with ribs and a walkway |

Draft blocks the weenie silhouette with those five masses. Final adds
lattice and trim on the same silhouette. Do not change height or
footprint on the final pass unless the draft failed the start-cone
read.

### `pp_fish_market`

Covered hall on the west quay / Fish Quay. Distinct from Millbrook
`pp_market_stall`, which stays a kit filler.

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_fish_market.py` |
| Family | `godot/assets/manifests/harbour.json` |
| Kind | `building` |
| Height | `9.80 m` ridge above `Z = 0` |
| Footprint | radius `10.40 m`; plan about `18.0 m` by `12.4 m` |
| Buried depth | plinth `−1.60 m`; sub-stairs to the same plane |
| Tris | draft `4,200–5,200`; final `5,200–6,800` |
| Silhouette | Open-sided brick and timber hall, deep roof, quay-facing bays. Reads as a market building, not a row of stalls. |
| Textures | Reuses warehouse maps: `stone_harbour_brick.png`, `stone_harbour_quay.png`, `wood_harbour_timber.png`, `roof_harbour_corrugated.png`, `mat_forged_iron.png`, `street_lamp_glass.png` |
| Kit use | Harbour Crit kit `fish_market` at `5 040 m` |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Plinth | Quay-stone base to `−1.60 m` | Worn cap, damp `COLOR_0` |
| Hall walls | Brick end walls and a solid rear wall | Openings, lintels, iron ties |
| Timber posts | Quay-face posts carrying the roof | Brackets, iron shoes, chamfers |
| Roof | Corrugated slab with thickness and eaves | Rafters, ridge, gutter |
| Open bays | Clear market bays facing the quay | Hanging rails, stall curb inside the hall |
| Sub-stairs | Entry steps below `Z = 0` to `−1.60 m` | Cheek walls, continuous UVs |

### `pp_harbour_beacon`

Working mole-head light. Short and utilitarian. This is **not** the
Tidewater headland lighthouse (`pp_lighthouse` on
[tidewater-headland.md](tidewater-headland.md)).

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_harbour_beacon.py` |
| Family | `godot/assets/manifests/harbour.json` |
| Kind | `prop` |
| Height | `9.60 m` to the lamp-house cap above `Z = 0` |
| Footprint | radius `3.40 m` including gallery |
| Buried depth | footing `−1.40 m` |
| Tris | draft `2,200–2,800`; final `2,800–3,800` |
| Silhouette | Short shaft, lamp house, gallery rail. No tall daymark tower, no keeper cottage, no candy-stripe lighthouse shaft. |
| Textures | Reuses `stone_harbour_quay.png`, `mat_forged_iron.png`, `street_lamp_glass.png`. Shaft may tint quay stone with `COLOR_0`. |
| Kit use | Harbour Crit kit `harbour_beacon` at `760 m`, harbour side of the mole |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Shaft | Short utilitarian stone or iron shaft on a buried footing | Door, small window, iron bands |
| Lamp house | Glazed lantern with a readable cap | Mullions, vent, roof cap |
| Gallery | Walk ring around the lamp house | Iron rail, brackets, access ladder mass |

Keep the beacon under `11.0 m`. A taller shaft starts to compete with
Tidewater's lighthouse identity.

### `pp_cargo_bollard`

Quay furniture. Small roadside-prop budget.

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_cargo_bollard.py` |
| Family | `godot/assets/manifests/harbour.json` |
| Kind | `prop` |
| Height | `1.05 m` above `Z = 0` |
| Footprint | radius `0.42 m` |
| Buried depth | footing `−0.80 m` |
| Tris | draft `420–620`; final `620–900` |
| Silhouette | Stout iron or iron-capped stone bollard with a rope groove. Reads beside `pp_quay_wall`. |
| Textures | Reuses `mat_forged_iron.png` and `stone_harbour_quay.png` |
| Kit use | `harbour_warehouse`, `harbour_crane`, `fish_market`, `harbour_beacon` |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Cap | Rounded or mushroom head | Chamfer, worn crown |
| Shaft | Tapered body with a rope groove | Cast ribs |
| Collar | Base ring at `Z = 0` | Bolt heads |
| Footing | Solid buried stem to `−0.80 m`, closed bottom | Continuous UVs |

### `pp_harbour_lime_1`

Harbour shade, dock, and street tree. Replaces willow identity on
`river_dock` and on `godot/themes/harbour.json`
`water.dock_tree_id`. Not a willow. Not an alpine pine. Not a
Tidewater coastal pine (`pp_coast_pine_*`).

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_harbour_lime_1.py` |
| Family | `godot/assets/manifests/trees.json` |
| Kind | `tree_broadleaf` |
| Height | `12.80 m` crown above `Z = 0` (heroic street lime) |
| Footprint | radius `5.20 m` |
| Buried depth | roots `−2.20 m` |
| Tris | draft `2,400–3,000`; final `2,800–3,600` |
| Silhouette | Straight trunk, upright oval crown of overlapping leaf cushions, visible primary branches. No weeping trails. No conical alpine tiers. |
| Textures | Authors `bark_lime.png` and `foliage_lime.png`. Opaque solid cushions; zero alpha-cutout cards. |
| Kit use | Theme scatter and `water.dock_tree_id` on stem `harbour`. Fish Quay `river_dock` uses this id instead of `pp_willow_*`. Optional street pin beside `shop_row` after the theme exists. |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

**Parts list**

| Part | Draft | Final |
| --- | --- | --- |
| Trunk | Fluted 10–12-sided trunk, continuous bark UVs | Bark breakup, slight lean |
| Root buttresses | 5–6 roots flaring below `Z = 0` to `−2.20 m`, closed bottom cap | Wider flare, dark-bark AO `>= 0.58` sRGB |
| Primary branches | Readable forks into the crown | Extra forks, taper |
| Secondary branches | Enough wood that the crown is not a lollipop | Finer branching inside the cushions |
| Leaf cushions | 11–16 overlapping `subdivisions=2` cushions | Sunlit-top vs shaded-underside `COLOR_0` |

A later pair mate `pp_harbour_lime_2` is out of this kit's first
mesh list. Dock pairing can wait on the `Theme.water.dock_tree_pair_id`
slice. Until then, one lime id is the harbour dock tree.

## Kits

Courses pin kit ids. Landmark pins on
[harbour-crit.md](harbour-crit.md) already use the four new kit ids
below. `clearance_m` on town kits stays `3.8`. Existing ops only.

| Kit id | Layout | footprint_m | road_m | Mesh ids | Ops |
| --- | --- | ---: | ---: | --- | --- |
| `harbour_warehouse` | `straight` | 18.0 | 20.0 | `pp_harbour_warehouse`, `pp_cargo_bollard`, `pp_street_lamp` | `connect_road`, `crowd` |
| `harbour_crane` | `roadside` | 18.0 | 22.0 | `pp_harbour_crane`, `pp_cargo_bollard` | `prop_variants` optional |
| `fish_market` | `straight` | 20.0 | 18.0 | `pp_fish_market`, `pp_market_stall`, `pp_cargo_bollard` | `connect_road`, `crowd` |
| `harbour_beacon` | `bend` | 10.0 | 18.0 | `pp_harbour_beacon`, `pp_cargo_bollard` | none required |

Reuse kits on Harbour Crit: `shop_row`, `town_square`, `town_church`,
`river_dock`, `bunting`, `bridge`, `sign`. `river_dock` keeps the
existing `river_dock` op; the theme dock tree becomes
`pp_harbour_lime_1`.

Tidewater kit `harbour_front` is owned by that course plan. It may
list `pp_harbour_warehouse` after the warehouse draft is accepted.
This kit does not author `pp_seawall`, `pp_boat_fishing`, or
`pp_boat_skiff`.

Streetfront kits use `parallel_to_road: false` on the course pins.
Warehouse yards, crane pads, and beacon footings stay above
`water_table_y + 0.45 m`. Bollards and quay walls may sit at the
waterline.

## Reuse vs do-not-reuse

Reuse only what still reads as a working port. Millbrook
riverside-town meshes are listed in [assets.md](../assets.md).

**Reuse**

| Id | Use |
| --- | --- |
| `shop_row` | Inner Quay, Old Town, Outer Quay shops |
| `town_square` | Old Town square |
| `town_church` | Crest and church terrace |
| `pp_shop_bakery`, `pp_shop_bike`, `pp_town_hall` | Inside those Millbrook kits |
| `pp_church`, `pp_fountain` | `town_church` / `town_square` |
| `river_dock` | Fish Quay dock, with `pp_harbour_lime_1` as the shade tree |
| `bunting` / `pp_bunting_span` | Launch, Old Town, finish colour |
| `bridge` / `pp_bridge_truss` | Lock-cut deck |
| `sign` / `pp_milestone` | Crest and finish milestones |
| `pp_quay_wall` | Brief harbour furniture |
| `pp_street_lamp` | Town lamps |
| `pp_market_stall` | Fish-market filler and town stalls |
| `pp_bench_planter` | Town kits |
| `pp_dock_boat` | Harbour waterline, if the lake boat still reads |
| `pp_reeds` | Dock only |
| `pp_sidewalk_slab`, `pp_plaza_slab` | Town paving inside reuse kits |
| start / finish / segment arches | Existing gantries |
| `pp_broadleaf_1`, `pp_broadleaf_2` | Only inside reused `shop_row` / `town_church` until harbour scatter swaps to `pp_harbour_lime_1` |

**Do not reuse**

| Id | Why |
| --- | --- |
| `pp_willow_1`, `pp_willow_2` | Lake willow identity; harbour streets and dock use `pp_harbour_lime_1` |
| `pp_pine_1`–`pp_pine_8` | Alpine conifers; not harbour street trees |
| `pp_hut`, `pp_house_1`, `pp_house_2` as harbour identity | Alpine village; shops may still appear inside reused `shop_row` |
| `pp_saguaro_*`, `pp_palm_oasis_*`, `cactus`, `oasis_palms` | Desert / oasis |
| Jungle stilt kits, `pp_jungle_*` | Wrong climate |
| `pp_abandoned_*` | Lonely Road farmsteads |
| `pp_coast_pine_*`, `pp_lighthouse`, `pp_beach_hut_*`, dune grass | Tidewater coast identity; not this port kit |
| `pp_redwood_*` | Coastal giants, not a quay street tree |
| A second warehouse mesh for Tidewater | `pp_harbour_warehouse` is owned here |

## Draft then final waves

Draft waves finish before that id's final wave.
Warehouse **draft** lands before any Tidewater reuse of
`pp_harbour_warehouse`. Architecture drafts after the warehouse draft
reuse its textures read-only.

| Wave | Pass | Worker writes (one path) | Depends on |
| --- | --- | --- | --- |
| D1 | Draft | `tools/models/pp_harbour_warehouse.py` plus the four warehouse material PNGs | — |
| D2 | Draft | `tools/models/pp_harbour_crane.py` | D1 quay-stone PNG |
| D3 | Draft | `tools/models/pp_fish_market.py` | D1 textures |
| D4 | Draft | `tools/models/pp_harbour_beacon.py` | D1 quay-stone PNG |
| D5 | Draft | `tools/models/pp_cargo_bollard.py` | D1 quay-stone PNG |
| D6 | Draft | `tools/models/pp_harbour_lime_1.py` plus `bark_lime.png` and `foliage_lime.png` | — (may run beside D1; different paths) |
| Coast reuse | Coding / Tidewater | `harbour_front` may pin `pp_harbour_warehouse` | D1 accepted |
| F1 | Final | `tools/models/pp_harbour_warehouse.py` | D1 accepted |
| F2 | Final | `tools/models/pp_harbour_crane.py` | D2 accepted |
| F3 | Final | `tools/models/pp_fish_market.py` | D3 accepted |
| F4 | Final | `tools/models/pp_harbour_beacon.py` | D4 accepted |
| F5 | Final | `tools/models/pp_cargo_bollard.py` | D5 accepted |
| F6 | Final | `tools/models/pp_harbour_lime_1.py` | D6 accepted |
| Manifest | Coding | `harbour.json` rows for architecture and props; `trees.json` row for the lime; [assets.md](../assets.md) credits | Matching final accepted |
| Kits | Coding | One `godot/kits/<id>.json` per new kit | Manifest rows |
| Theme | Coding | `godot/themes/harbour.json` scatter and `water.dock_tree_id` `pp_harbour_lime_1` | Lime final, kits |

D2–D5 may run in parallel after D1. D6 may run in parallel with D1.
Final waves F1–F6 may run in parallel after their own drafts. Never
assign two ids, or a draft and a final, to one worker.

Each mesh wave is a Grok 5 worker.

Preview gate for every draft and every final: EEVEE turntable under
`tools/models/previews/`, 35° slope check for buried plinths, roots,
and sub-stairs, then [art-direction.md](../art-direction.md) review.
Do not add a theme row until the pictures look right.

## Implementation order (later)

This file does not start that work. When a later session implements
the kit, the order is:

1. Warehouse draft (D1), including shared harbour material PNGs.
2. Remaining drafts (D2–D6).
3. Tidewater may reuse the warehouse draft on `harbour_front`.
4. Finals F1–F6.
5. Manifest rows, credits, kits, then theme `harbour`.
6. Harbour Crit generator work stays on
   [harbour-crit.md](harbour-crit.md) after kits exist on disk.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not author meshes, kits,
theme JSON, or catalog rows. It does not edit
[harbour-crit.md](harbour-crit.md) or
[tidewater-headland.md](tidewater-headland.md). Tidewater coast
meshes (`pp_lighthouse`, boats, seawall, dune grass, coastal pines)
stay on that course. Harbour Crit geometry, theme climate, audio, and
the harbour-basin water slice stay on the course plan.

## Done criteria

- Status of this file can move off Planning only after the meshes
  below exist as accepted exports.
- `pp_harbour_warehouse` is authored once, owned here, and reused by
  Tidewater `harbour_front`.
- Crane draft shows base, mast, jib, hook/cable mass, and
  counterweight; crane final adds lattice and trim.
- Warehouse shows plinth, brick walls, timber doors, roof, loading
  dock, and sub-stairs.
- Beacon is a short utilitarian shaft, lamp house, and gallery, and
  does not read as a Tidewater lighthouse.
- `pp_harbour_lime_1` is the harbour shade / dock / street tree.
  Willows and alpine pines are not harbour street trees.
- Shared textures use material names and are reused across the kit.
- Kits `harbour_warehouse`, `harbour_crane`, `fish_market`, and
  `harbour_beacon` exist under `godot/kits/`.
- Manifest rows live in `harbour.json` and `trees.json` with measured
  numbers, `origin_at_base: false`, `lift_m: 0.0`.
- [assets.md](../assets.md) carries credits rows.
- Preview PNGs and, after theme wiring, `./x shots` pass the
  art-direction checklist.

## Verify commands

Mesh workers inspect Blender previews. After coding wires manifests
and kits:

```bash
./x typecheck
./x lint
CRATE=pp-place ./x test
CRATE=pp-godot ./x test
./x smoke
```

After theme wiring:

```bash
PENGUIN_PASS_THEME=harbour ./x shots
```
