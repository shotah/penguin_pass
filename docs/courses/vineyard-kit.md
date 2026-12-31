# Vineyard biome kit

> **Status:** Implemented (`godot/assets/manifests/vineyard.json`, `trees.json`,
> `undergrowth.json`, `godot/themes/vineyard.json`, `godot/kits/vineyard_*.json`,
> and `godot/kits/cypress_allee.json`). All Vineyard meshes are authored in
> Blender under `tools/models/<id>.py` with shared material-named textures,
> buried hillside foundations/roots, and descending doorway sub-stairs.

This kit dresses [Vineyard Terraces](vineyard-terraces.md): a hillside
wine-country loop with a village launch, trellised vine rows, cypress
verticals, a descent chapel, and hillside wineries. Farmland wheat,
Lonely Road barns, and the alpine valley village stay on their own
roads.

Binding references: [art-direction.md](../art-direction.md),
[blender-assets.md](../blender-assets.md),
[alpine-village.md](../alpine-village.md) (craft bar only),
[assets.md](../assets.md), [world.md](../world.md),
[world-building.md](../world-building.md) Section 8,
[jungle-kit.md](jungle-kit.md) (kit-doc shape),
[course-design.md](../course-design.md),
[course-lessons.md](../course-lessons.md) section 8.

This file does not author meshes, kits, a theme, or a generator.

## Purpose and biome identity

**Temperate hillside wine country.** Warm plaster, terracotta roofs,
trellised vine rows on terrace earth, dark Italian cypress, a village
church beacon, and a hillside winery with a cellar arch. The rider
silhouette and charcoal road stay on hierarchy layers 2–3. Vine rows,
village walls, and the far ridge sit behind them.

The shipped alpine kit in [alpine-village.md](../alpine-village.md) is
the craft bar: buried plinths, doorway sub-stairs, real roof thickness,
recessed openings, chamfered stone, and readable mid-tone materials at
1280×800. Copy that craft. Do not copy alpine identity: no slate
chalet roofs, no timber balconies, no hayloft barn wing, no broached
alpine spire, no granite-and-ochre cantina from Penguin Pass.

Draft palette (hex values need a later
[art-direction.md](../art-direction.md) lock; they match
[vineyard-terraces.md](vineyard-terraces.md)):

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Sky zenith | `#3E74A8` | Upper wine-country sky |
| Sky horizon | `#E4D7BE` | Warm hill horizon |
| Vine leaf | `#4F6B38` | Row foliage cushions |
| Vine soil | `#8A6A45` | Terrace earth |
| Cypress | `#2C4A34` | Dark vertical crowns |
| Warm plaster | `#E2D0B0` | Village, church, chapel, winery walls |
| Terracotta roof | `#B0573E` | Village, church, chapel, winery roofs |
| Terrace stone | `#8C8474` | Plinths, chapel, short wall accents |

## Binding docs and worker rules

Until **1 Jan 2027**, mesh authoring is **Grok 4.7 XH**. One mesh id
and one pass per worker.

| Role | Who | Owns |
| --- | --- | --- |
| Meshes, Blender scripts, textures, preview judgement | Grok 4.7 XH | `tools/models/<id>.py`, glTF, shared PNGs, `tools/models/previews/` |
| Manifest rows, kit JSON, theme scatter ids, `assets.md` credits | Coding workers | `godot/assets/manifests/*.json`, `godot/kits/*.json`, `docs/assets.md` |
| This plan | Planning slice | `docs/courses/vineyard-kit.md` |

Rules:

- **One model and one pass per worker.** Do not bundle two mesh ids, or
  a Draft and a Final, in one agent.
- **Draft then Final.** A Draft worker authors the script, export, and
  preview for one id. A later Final worker, on that same id only,
  revises silhouette, grounding, textures, and craft until the preview
  gate passes. Final does not start on an id until that id's Draft
  export exists.
- Two workers never edit the same script path in the same wave. Each
  owned id has its own `tools/models/<id>.py`.
- A later mesh worker may **import** helpers from an earlier sibling
  script read-only. It must not rewrite that sibling file.
- Shared textures are authored once, on the first mesh that needs them,
  then loaded read-only. Guard writes with `if not os.path.exists`.
- Mesh workers do not edit manifests, kits, or theme JSON. Coding
  registers an accepted export after Final.
- No `theme.name == "vineyard"` branches in engine crates.
- A landmark layout that uses existing kit ops does not add a Godot
  composer.
- Smooth shading by default. Opaque materials. Buried roots,
  foundations, and doorway sub-stairs on the first Draft, not as a
  follow-up. `origin_at_base: false`, `lift_m: 0.0`.
- Leaf cards on vines and cypress crowns are **solid opaque cushions**,
  never alpha-cutout cards.

## Honest reuse decision

[vineyard-terraces.md](vineyard-terraces.md) currently lists
`pp_house_1`, `pp_house_2`, `pp_farmhouse`, `pp_church`, `town_church`,
and `pp_winery` as village fabric. Those meshes ship today. They do
**not** read as a wine village.

| Shipped id | What it is | Why it fails on this road |
| --- | --- | --- |
| `pp_house_1` | Alpine chalet, `8.12 × 6.98 m`, `8.82 m`, slate roof, timber balcony, flower boxes. `alpine.json` notes: "Alpine chalet." Textures `mat_alpine_*`. | Reads as Penguin Pass / Millbrook valley housing. |
| `pp_house_2` | Alpine townhouse / bakery, `6.48 × 8.70 m`, `10.44 m`, steep slate gable, striped awning, dormer. | Same alpine street identity. |
| `pp_farmhouse` | Combined house-and-hayloft barn, `12.74 × 9.99 m`, `10.00 m`, barn doors, hoist beam, woodpile. Kits `barn`, `farmstead`, `silo_row`, `hay_yard` already pin it. | Barn identity. This course forbids prairie farm fabric. |
| `pp_church` | Alpine village church, `22.95 m`, cream plaster, **slate** roof, broached 8-sided alpine spire. | Wrong roof, wrong spire, wrong climate. |
| `town_church` | Kit that places `pp_church`, `pp_fountain`, `pp_broadleaf_1/2`, street lamps, sidewalk, plaza pad, curb lamps. | Alpine / Millbrook town square, not a wine-village beacon. |
| `pp_winery` | "Sunlit Alpine Hillside Winery / Cantina." `11.13 × 8.45 m`, `9.06 m`, granite cellar, alpine plaster / wood / roof-tile maps, alpine-green pergola foliage. Penguin Pass village outskirts already use it. | Cellar arch and barrels help at a glance. Granite, `mat_alpine_*`, and the alpine cantina silhouette still read as the flagship valley, not this wine country. Spec a vineyard winery. |
| `pp_fountain` | Granite village trough, `mat_alpine_stone.png`. | Cool alpine granite beside warm terrace stone and plaster. |
| `mill` kit | Places `pp_winery` plus `pp_broadleaf_1`. Alias `winery`. | Alpine estate plus a temperate broadleaf. |

**Village fabric this kit owns:** `pp_vineyard_house_a`,
`pp_vineyard_house_b`, `pp_vineyard_church`, `pp_vineyard_winery`,
`pp_vineyard_fountain`. Act 1 vista pin becomes kit `vineyard_church`,
not `town_church`. Hillside winery pins become kit `vineyard_winery`,
not `mill`.

## What already exists

- No `vineyard` theme, no vine-row mesh, no cypress mesh, no vineyard
  chapel, no vineyard village kit.
- Alpine village meshes and `mat_alpine_*.png` ship in
  [`godot/assets/manifests/alpine.json`](../../godot/assets/manifests/alpine.json).
- `pp_winery` ships; kit [`mill`](../../godot/kits/mill.json) aliases
  `winery` and places that mesh.
- `pp_stone_wall` ships as a `6.0 m` dry-stone module on
  `mat_alpine_stone.png`. Terrace accents may reuse the **mesh
  silhouette** only after a later pass; this kit does not rebuild it.
  Prefer short `pp_stone_wall` runs tinted by placement rather than a
  new wall id in v1. If Final village shots still read alpine granite,
  a later slice can spec `pp_vineyard_wall`. v1 kits may pin
  `pp_stone_wall` for the short one-sided spans in the course plan.
- `pp_bridge`, `sign`, `bunting`, start / finish arches, and
  `pp_grass_1` / `pp_grass_2` already ship.
- Scatter kinds the engine already accepts: `tree`, `bush`, `grass`,
  `flower`, `rock`, `wheat`, `cactus`, `post`, `clutter`.

## Owned mesh ids

All NEW. One script per id.

| Mesh id | Role | Why it is owned here |
| --- | --- | --- |
| `pp_vine_row` | Roadside trellised vine row | Course plan NEW mesh |
| `pp_vine_clump_a` | Distant vine-row clump | Course plan NEW mesh |
| `pp_cypress_1` | Italian cypress | Course plan NEW mesh |
| `pp_cypress_2` | Second cypress silhouette | Course plan NEW mesh |
| `pp_vineyard_chapel` | Hillside chapel on the descent bend | Course plan NEW mesh; alpine chapel is the wrong climate |
| `pp_vineyard_house_a` | Wine-village house A | Added: alpine `pp_house_1` cannot read as wine village |
| `pp_vineyard_house_b` | Wine-village house B | Added: alpine `pp_house_2` cannot read as wine village |
| `pp_vineyard_church` | Village church / beacon | Added: `town_church` / `pp_church` are the wrong climate |
| `pp_vineyard_winery` | Hillside winery | Added: `pp_winery` still reads alpine cantina |
| `pp_vineyard_fountain` | Village square fountain | Added: alpine granite trough |

Course-plan ids kept: vine row, vine clump, cypress pair, chapel.
Ids added beyond that plan: the two houses, village church, winery,
fountain.

## Shared textures

Name every new tileable map after the **material**, never after the
mesh. Check [`godot/assets/penguin-pass/textures/`](../../godot/assets/penguin-pass/textures/)
first. Standard maps `512×512`. Hero architecture may go to `1024×1024`.
Albedo luminance `0.18..0.88`. `COLOR_0` sRGB `>= 0.55`.

Do **not** reuse `mat_alpine_stone.png`, `mat_alpine_plaster.png`,
`mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, or
`mat_alpine_roof_tile.png` on vineyard architecture. Those maps carry
the alpine village.

| File | Authoring mesh | Used by |
| --- | --- | --- |
| `plaster_warm_wine.png` | `pp_vineyard_house_a` | Houses, church, chapel, winery |
| `roof_terracotta_wine.png` | `pp_vineyard_house_a` | Houses, church, chapel, winery |
| `stone_terrace_ashlar.png` | `pp_vineyard_house_a` | Plinths, church, chapel, winery, fountain |
| `wood_vineyard_oak.png` | `pp_vineyard_house_a` | Doors, shutters, pergola, posts, barrels |
| `glass_warm_wine.png` | `pp_vineyard_house_a` | Recessed windows |
| `foliage_vine_leaf.png` | `pp_vine_row` | Vine row, vine clump, winery pergola |
| `wood_vine_post.png` | `pp_vine_row` | Trellis posts |
| `bark_cypress.png` | `pp_cypress_1` | Cypress pair |
| `foliage_cypress.png` | `pp_cypress_1` | Cypress pair |
| `mat_forged_iron.png` | already ships | Hinges, hoops, fountain spout, chapel iron |

`pp_vineyard_house_b`, church, chapel, winery, fountain, `pp_vine_clump_a`,
and `pp_cypress_2` load those maps read-only.

## Full mesh specs

Heights below are above-ground unless noted. Footprint is the plan
AABB. Buried depth is below Blender `Z = 0.0` / glTF `Y = 0.0`.
Triangle counts are craft floors for first authoring. Manifest numbers
are measured from the accepted Final export.

Every building: real roof slab thickness, recessed door and windows,
chamfered plinth, doorway **sub-stairs** down to the buried foundation,
outward normals, `0` inverted closed shells, opaque single-sided
materials.

### `pp_vine_row`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vine_row.py` |
| Family | `godot/assets/manifests/undergrowth.json` |
| Kind | `wheat` (crop scatter slot; vineyard theme never lists `pp_wheat`) |
| Height | `1.85 m` above ground (posts `1.70 m`, cushion tops `1.85 m`) |
| Footprint | `6.00 m` along local `+X` by `1.40 m` deep; radius `3.10 m` |
| Buried depth | Posts continue to `-0.80 m` |
| Tris | `900–1 600` |
| Silhouette | Low trellis run: three posts, three wires, a continuous opaque leaf cushion that reads as a vine row from `10–80 m`, not a wheat clump and not a hedge blob |
| Textures | `wood_vine_post.png`, `foliage_vine_leaf.png`; wires may use `mat_forged_iron.png` or vertex-coloured iron |
| Kit / scatter | Theme scatter kind `wheat`, ids `["pp_vine_row"]`, `min_road_m` `6.5`, `max_road_m` `72.0`, altitude covering ride `0–303 m`, `random_yaw: false` so rows stay parallel. Not a kit pin. |
| Parts | **Posts:** three chamfered timber posts, `0.10 m` square, spacing `2.40 m`, buried to `-0.80 m`, closed bottom caps. **Wires:** three horizontal wires at `0.55 m`, `1.05 m`, `1.55 m`, thickness `>= 0.025 m` so they read at 800p. **Leaf cards:** solid opaque cushions (`subdivisions=2` puffs), overlapping along the wires, closed undersides, **zero alpha cards**. **Buried posts:** same timber UVs below `Z = 0`, darkened collar AO. |

A `6.00 m` module keeps scatter instances from becoming a single endless
mesh. Distant fields past `125 m` use `pp_vine_clump_a`, not denser
near-road rows.

### `pp_vine_clump_a`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vine_clump_a.py` |
| Family | `godot/assets/manifests/trees.json` |
| Kind | `forest_clump` |
| Height | `2.40 m` above ground |
| Footprint | `14.0 m × 10.0 m`; radius `8.60 m` |
| Buried depth | `-0.80 m` under the merged posts / soil skirt |
| Tris | `2 200–3 800` |
| Silhouette | Merged midground vineyard: `4–6` parallel row cushions with readable gaps of terrace earth, lower and greener than a forest clump |
| Textures | `foliage_vine_leaf.png`, `wood_vine_post.png` (read-only) |
| Kit / scatter | Theme scatter kind `tree`, ids `["pp_vine_clump_a"]`, past `125 m`, `max_road_m` `520 m`, visibility `1100 m` |
| Parts | Repeated row modules (posts, wires, opaque cushions) merged into one clump; buried skirt; no alpha cards; no cypress inside the clump |

### `pp_cypress_1`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_cypress_1.py` |
| Family | `godot/assets/manifests/trees.json` |
| Kind | `tree` |
| Height | `12.80 m` above ground |
| Footprint | Crown diameter `2.40 m`; radius `1.35 m` |
| Buried depth | Roots to `-2.20 m` |
| Tris | `1 200–2 200` |
| Silhouette | Italian cypress: narrow dark column, slight heroic taper, readable from `30–300 m` as a vertical accent beside vine rows |
| Textures | `bark_cypress.png`, `foliage_cypress.png` |
| Kit / scatter | Kits `cypress_allee`, `vineyard_village`, `vineyard_chapel`, `vineyard_church`, `vineyard_winery`. Theme scatter kind `tree`, sparse, `min_road_m` `8.0` |
| Parts | **Trunk:** fluted `8–10` sided trunk, visible to `1.40 m`, then swallowed by the crown. **Columnar crown:** stacked solid opaque scalloped cushions, closed underside, closed tip, **zero alpha cards**. **Buried roots:** trunk and `4–5` root flares continue to `-2.20 m`, continuous bark UVs, closed bottom cap. |

### `pp_cypress_2`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_cypress_2.py` |
| Family | `godot/assets/manifests/trees.json` |
| Kind | `tree` |
| Height | `10.60 m` above ground |
| Footprint | Crown diameter `2.80 m`; radius `1.55 m` |
| Buried depth | Roots to `-2.00 m` |
| Tris | `1 200–2 200` |
| Silhouette | Second cypress: slightly shorter, a mild wind lean, a touch broader at the shoulder so an allee is not a clone row |
| Textures | `bark_cypress.png`, `foliage_cypress.png` (read-only) |
| Kit / scatter | Same kits and scatter layer as `pp_cypress_1`, paired ids |
| Parts | **Trunk**, **columnar crown**, **buried roots** — same contract as `pp_cypress_1`, different lean and height |

### `pp_vineyard_chapel`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_chapel.py` |
| Family | `godot/assets/manifests/vineyard.json` (new family file) |
| Kind | `landmark` |
| Height | `9.40 m` to the bell-cote cap |
| Footprint | `8.20 m × 6.40 m`; radius `5.20 m` |
| Buried depth | Plinth `-1.40 m`; door sub-stairs to the same depth |
| Tris | `2 400–4 200` |
| Silhouette | Small hillside chapel: plaster nave, terracotta gable, squat open bell cote, round-arched door. No alpine spire, no slate, no pine pairing |
| Textures | `plaster_warm_wine.png`, `roof_terracotta_wine.png`, `stone_terrace_ashlar.png`, `wood_vineyard_oak.png`, `glass_warm_wine.png`, `mat_forged_iron.png` |
| Kit / scatter | Kit `vineyard_chapel` only. Not scatter |
| Parts | Battered terrace-stone plinth; plaster nave; terracotta roof with slab thickness and exposed rafters; recessed arched door with oak leaves and iron straps; two recessed windows; open bell cote with one bell; stone steps and sub-stairs; optional small iron cross on the cote, luminance `>= 0.18` |

### `pp_vineyard_house_a`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_house_a.py` |
| Family | `godot/assets/manifests/vineyard.json` |
| Kind | `building` |
| Height | `7.40 m` to the ridge |
| Footprint | `7.20 m × 6.40 m`; radius `4.85 m` |
| Buried depth | Plinth `-1.20 m`; door sub-stairs to `-1.20 m` |
| Tris | `2 000–3 400` |
| Silhouette | Two-storey wine-village house: warm plaster, terracotta hip or low gable, painted shutters, no timber balcony, no flower-box chalet read, no slate |
| Textures | Authors `plaster_warm_wine.png`, `roof_terracotta_wine.png`, `stone_terrace_ashlar.png`, `wood_vineyard_oak.png`, `glass_warm_wine.png` |
| Kit / scatter | Kit `vineyard_village` |
| Parts | Terrace-stone plinth; plaster walls; terracotta roof with eaves and thickness; recessed oak door; `4–6` shuttered windows; simple chimney; stoop and sub-stairs |

Authors the shared architecture maps. Draft of this id lands before
house B, church, chapel, winery, and fountain Finals that consume those
maps. Those later ids may Draft their own geometry in parallel after
house A Draft has written the PNGs.

### `pp_vineyard_house_b`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_house_b.py` |
| Family | `godot/assets/manifests/vineyard.json` |
| Kind | `building` |
| Height | `8.60 m` to the ridge |
| Footprint | `6.00 m × 8.00 m`; radius `5.05 m` |
| Buried depth | Plinth `-1.20 m`; door sub-stairs to `-1.20 m` |
| Tris | `2 000–3 400` |
| Silhouette | Taller, narrower village house: street loggia or arched ground-floor opening, terracotta roof, plaster, shutters. Not a bakery with a striped alpine awning |
| Textures | Shared architecture maps from house A (read-only) |
| Kit / scatter | Kit `vineyard_village` |
| Parts | Terrace-stone plinth; plaster; terracotta roof; ground-floor loggia or wide arched opening; upper shutters; door; stoop and sub-stairs |

### `pp_vineyard_church`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_church.py` |
| Family | `godot/assets/manifests/vineyard.json` |
| Kind | `building` |
| Height | `19.50 m` to the campanile cap (village beacon from the launch and from the stair balconies) |
| Footprint | Nave `9.00 m × 14.00 m` including porch; radius `8.40 m` |
| Buried depth | Plinth `-1.60 m`; door sub-stairs to `-1.60 m` |
| Tris | `3 200–5 600` |
| Silhouette | Wine-village church: plaster nave, terracotta roof, square campanile with open belfry arches and a low pyramidal terracotta cap. No broached alpine spire, no slate, no clock-tower copy of `pp_church` |
| Textures | Shared architecture maps (read-only) |
| Kit / scatter | Kit `vineyard_church` (Act 1 vista). Also visible from the village lane |
| Parts | Terrace-stone plinth; plaster nave and apse; terracotta roof; square campanile; round-arched west door; recessed windows; oak doors; iron hardware; porch steps and sub-stairs |

Heroic height: the campanile must read from the `0–1 180 m` launch and
from balcony breathers on the Terrace Stair.

### `pp_vineyard_winery`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_winery.py` |
| Family | `godot/assets/manifests/vineyard.json` |
| Kind | `building` |
| Height | `8.20 m` to the ridge |
| Footprint | `12.00 m × 9.20 m` including pergola; radius `7.60 m` |
| Buried depth | Plinth `-1.40 m`; door and cellar sub-stairs to `-1.40 m` |
| Tris | `2 800–4 800` |
| Silhouette | Hillside winery: warm plaster and terrace stone, terracotta roof, vaulted cellar arch, oak barrels, timber pergola with **opaque** vine cushions. Not alpine granite cantina, not `mat_alpine_*` |
| Textures | Shared architecture maps; `foliage_vine_leaf.png` on the pergola (read-only) |
| Kit / scatter | Kit `vineyard_winery` at the course `mill` pins (`980 m`, `3 280 m`, `5 480 m`, `13 120 m`) |
| Parts | Terrace-stone cellar storey; plaster upper walls; terracotta roof; arched cellar portal with oak doors; rack of `4` barrels with iron hoops; pergola posts and beams; opaque vine cushions on the pergola; stoop and sub-stairs |

### `pp_vineyard_fountain`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_vineyard_fountain.py` |
| Family | `godot/assets/manifests/vineyard.json` |
| Kind | `village_prop` |
| Height | `1.85 m` |
| Footprint | `2.40 m × 1.70 m`; radius `1.50 m` |
| Buried depth | Footing `-0.80 m` |
| Tris | `300–700` |
| Silhouette | Low terrace-stone trough and pillar spout for the village square. Warm stone, not alpine granite |
| Textures | `stone_terrace_ashlar.png`, `mat_forged_iron.png` |
| Kit / scatter | Kit `vineyard_village` |
| Parts | Buried footing; trough basin; pillar; iron spout; no alpine accent paint |

## Kits

Files under [`godot/kits/`](../../godot/kits/). Existing ops only:
`props`, `connect_road`, `connecting_road`, `crowd`, `stone_wall_run`,
`prop_variants`. No new kit op. `village-lane` enclosure on the launch
and finish stays a zone field; the village kit must not copy alpine
`village_wall_run` both-sides walls.

| Kit id | Layout | footprint_m | road_m | Props | Ops |
| --- | --- | ---: | ---: | --- | --- |
| `vineyard_village` | `straight` | `28` | `18` | `pp_vineyard_house_a`, `pp_vineyard_house_b`, `pp_vineyard_winery` (one estate house, not a second hero), `pp_vineyard_fountain`, `pp_cypress_1`, `pp_cypress_2` | `connect_road`, `connecting_road`, `crowd` |
| `vineyard_church` | `vista` | `16` | `0` | `pp_vineyard_church`, `pp_vineyard_fountain`, `pp_cypress_1`, `pp_cypress_2` | `connect_road` |
| `vineyard_chapel` | `roadside` | `14` | `18` | `pp_vineyard_chapel`, `pp_cypress_1`, `pp_cypress_2`, `pp_stone_wall` | `connect_road`, short `stone_wall_run` |
| `vineyard_winery` | `roadside` | `16` | `26` | `pp_vineyard_winery`, `pp_cypress_1`, `pp_stone_wall` | `connect_road`, short `stone_wall_run` |
| `cypress_allee` | `roadside` | `14` | `16` | `pp_cypress_1`, `pp_cypress_2` | none required |

`vineyard_village` layout (local metres, road along `+X` at the pin;
coding may nudge after shots):

- Houses on the village side, `road_m` clearance, mixed yaw, both house
  ids present.
- Fountain in the small square, not in the road corridor.
- Cypress pair as verticals at the square corners.
- One `pp_vineyard_winery` at the village edge so the launch sees estate
  fabric without turning the lane into a mill yard.
- Crowd climate follows theme `temperate`.

Do not pin `village`, `shop_row`, `town_church`, `alpine_chapel`,
`mill`, `farmstead`, `barn`, `hay_barn`, `pasture`, `silo_row`,
`windmill`, `alpine_resort_village`, `pass_summit`, or
`gondola_terminal`.

Course-plan pin remap when the generator lands:

| Course-plan pin | Kit this plan uses |
| --- | --- |
| `town_church` at `40.0 m` vista | `vineyard_church` |
| `vineyard_village` | `vineyard_village` (new mesh list) |
| `mill` winery pins | `vineyard_winery` |
| `vineyard_chapel` | `vineyard_chapel` |
| `cypress_allee` | `cypress_allee` |

`sign`, `bunting`, and `bridge` stay the shipped kits.

## Scatter (theme stem, later)

Theme `godot/themes/vineyard.json` is a later slice. Target layers:

| Kind | Ids | Role |
| --- | --- | --- |
| `wheat` | `pp_vine_row` | Near and mid vine rows; never `pp_wheat` |
| `tree` | `pp_vine_clump_a` | Distant vineyard past `125 m` |
| `tree` | `pp_cypress_1`, `pp_cypress_2` | Sparse verticals |
| `grass` | `pp_grass_1`, `pp_grass_2` | Verge only |

No dead desert trees, no farmland broadleaf forest clumps, no wheat, no
alpine shrubs as the wine-country read.

## Reuse vs do-not-reuse

**Reuse**

- `pp_bridge` / kit `bridge` — mill-race deck
- `sign` / `pp_milestone` — course milestones
- `bunting` — village start colour
- Start / segment / finish arches
- `pp_grass_1`, `pp_grass_2` — verge
- `pp_stone_wall` — short one-sided terrace, chapel, and mill accents
  only (`150 m`, `140 m`, `160 m` in the course plan)
- `mat_forged_iron.png` — shared iron
- Road props that already sit on every paved loop

**Do not reuse**

- `pp_wheat` and farmland `ground_style` `farmland_crops`
- Barn identity: `pp_farmhouse`, `pp_hay_barn`, kits `barn`,
  `hay_barn`, `hay_yard`, `farmstead`, `silo_row`, `pasture`,
  `windmill`
- Alpine chapel: `pp_alpine_chapel`, kit `alpine_chapel`
- Alpine village fabric: `pp_house_1`, `pp_house_2`, `pp_church`,
  `pp_winery`, `pp_fountain`, kits `village`, `town_church`, `mill`,
  `shop_row`, `alpine_resort_village`
- `pp_hut`, `pp_pine_*`, `pp_broadleaf_*` as the wine-country tree
  read, `pp_alpine_lodge`, `pass_summit`, `gondola_terminal`
- Lonely Road `pp_abandoned_*`
- Jungle, desert adobe, and redrock mission meshes
- `mat_alpine_*.png` on new vineyard architecture
- Alpha-cutout leaf cards, including the old sage / wheat cutout path

## Draft then Final wave plan

One id per worker. Exclusive writable path is that id's script, plus
preview PNGs and the glTF export for that id. Texture writes only on
the authoring mesh named in the shared-texture table.

Draft waves may run in parallel when scripts and texture authors do not
collide. Final on an id waits for that id's Draft. Architecture Finals
that only consume maps wait for `pp_vineyard_house_a` Draft textures.
Vine clump Final waits for `pp_vine_row` Draft foliage. `pp_cypress_2`
Final waits for `pp_cypress_1` Draft bark and foliage.

| Wave | Pass | Worker | Exclusive id | Depends on |
| --- | --- | --- | --- | --- |
| D1 | Draft | Grok 4.7 XH | `pp_vineyard_house_a` (authors plaster, terracotta, terrace stone, oak, glass) | — |
| D2 | Draft | Grok 4.7 XH | `pp_vine_row` (authors vine leaf and post maps) | — |
| D3 | Draft | Grok 4.7 XH | `pp_cypress_1` (authors cypress bark and foliage) | — |
| D4 | Draft | Grok 4.7 XH | `pp_vineyard_house_b` | D1 textures on disk |
| D5 | Draft | Grok 4.7 XH | `pp_vineyard_church` | D1 textures on disk |
| D6 | Draft | Grok 4.7 XH | `pp_vineyard_chapel` | D1 textures on disk |
| D7 | Draft | Grok 4.7 XH | `pp_vineyard_winery` | D1 textures; D2 vine leaf on disk |
| D8 | Draft | Grok 4.7 XH | `pp_vineyard_fountain` | D1 stone on disk |
| D9 | Draft | Grok 4.7 XH | `pp_vine_clump_a` | D2 vine maps on disk |
| D10 | Draft | Grok 4.7 XH | `pp_cypress_2` | D3 cypress maps on disk |
| F1 | Final | Grok 4.7 XH | `pp_vineyard_house_a` | D1 |
| F2 | Final | Grok 4.7 XH | `pp_vine_row` | D2 |
| F3 | Final | Grok 4.7 XH | `pp_cypress_1` | D3 |
| F4 | Final | Grok 4.7 XH | `pp_vineyard_house_b` | D4, F1 maps accepted |
| F5 | Final | Grok 4.7 XH | `pp_vineyard_church` | D5, F1 maps accepted |
| F6 | Final | Grok 4.7 XH | `pp_vineyard_chapel` | D6, F1 maps accepted |
| F7 | Final | Grok 4.7 XH | `pp_vineyard_winery` | D7, F1 maps, F2 vine leaf |
| F8 | Final | Grok 4.7 XH | `pp_vineyard_fountain` | D8, F1 stone accepted |
| F9 | Final | Grok 4.7 XH | `pp_vine_clump_a` | D9, F2 vine maps |
| F10 | Final | Grok 4.7 XH | `pp_cypress_2` | D10, F3 cypress maps |
| M | Coding | manifests | New `vineyard.json` family; rows in `trees.json` and `undergrowth.json`; `docs/assets.md` | Matching Final accepted |
| K | Coding | kits | One `godot/kits/<id>.json` per kit above | Meshes registered |
| T | Coding | theme | `godot/themes/vineyard.json` scatter and landmark ids | Kits, meshes, engine gaps in the course plan |

D1, D2, and D3 may start together. D4–D8 may start after D1 has written
the architecture PNGs, still one id per worker. D9 waits on D2 maps.
D10 waits on D3 maps.

Each Draft and Final worker:

1. Reads [art-direction.md](../art-direction.md) and
   [blender-assets.md](../blender-assets.md).
2. Authors or revises only its script.
3. Renders turntable, three-quarter, and buried-root / 35° slope
   previews under `tools/models/previews/`.
4. Returns measured height, footprint, buried depth, tris, texture
   list, and preview paths.

Coding does not start kit wiring until Final acceptance.

## Preview and review gate

Apply the [art-direction.md](../art-direction.md) checklist on the
Blender frame. Keep the studio floor at `Z = 0.0`. Verify buried
posts, roots, plinths, and sub-stairs on a 35° test slope.

Reject:

- Alpine chalet, barn, or slate-spire silhouettes
- Alpha leaf cards or hair-thin wires
- Floating posts or doors on the slope test
- `mat_alpine_*` on new vineyard buildings
- Wheat-gold crop colour on vine cushions

## Done criteria

- Status of this kit moves off Planning only after the items below land
  in later slices. This file stays Planning until then.
- All owned ids exported, Final-accepted, and registered:
  `pp_vine_row`, `pp_vine_clump_a`, `pp_cypress_1`, `pp_cypress_2`,
  `pp_vineyard_chapel`, `pp_vineyard_house_a`, `pp_vineyard_house_b`,
  `pp_vineyard_church`, `pp_vineyard_winery`, `pp_vineyard_fountain`
- Vine rows show posts, readable wires, opaque leaf cushions, and
  buried posts
- Cypress pair shows trunk, columnar crown, and buried roots
- Village kits use vineyard houses, church, winery, and fountain; they
  do not pin `pp_house_1`, `pp_house_2`, `pp_farmhouse`, `pp_church`,
  or `pp_winery`
- `vineyard_church` replaces `town_church` as the Act 1 beacon
- `vineyard_winery` replaces alpine `mill` on this course
- Shared material-named textures exist; no per-mesh duplicate PNGs
- No wheat, barn kits, or alpine chapel on the vineyard theme
- `LICENSE.txt` / `SOURCE.md` / [assets.md](../assets.md) rows for the
  new meshes
- `./x typecheck`, `./x lint`, crate tests for touched crates, and
  `./x smoke` clean after wiring
- After theme wiring: `PENGUIN_PASS_THEME=vineyard ./x shots` and
  inspect `target/shots/verify/`

## Verify commands (later wiring)

```bash
./x typecheck
./x lint
CRATE=pp-theme ./x test
CRATE=pp-place ./x test
CRATE=pp-godot ./x test
./x smoke
```

After look changes:

```bash
PENGUIN_PASS_THEME=vineyard ./x shots
```

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[vineyard-terraces.md](vineyard-terraces.md),
[course.md](../course.md), [art-direction.md](../art-direction.md),
[assets.md](../assets.md), or any other doc. Prairie wheat, abandoned
farmsteads, alpine village fabric, alpine chapel, and a slate church
spire stay off this road.
