# Coast biome kit

> **Status:** Implemented (`tools/models/pp_*.py`, `godot/assets/manifests/coast.json`, `harbour.json`, `undergrowth.json`, `trees.json`, `rocks.json`, `godot/kits/{harbour_front,beach_huts,headland_rocks,lighthouse}.json`, and `godot/themes/coast.json`).

This file is the build-ready model plan for theme stem `coast`.
[Tidewater Headland](tidewater-headland.md) is the course that pins the
new kits. [Harbour Crit](harbour-crit.md) shares one harbour shed.
A later author drafts then finishes each owned mesh from the spec
blocks below. This session does not author meshes, Blender scripts,
themes, kits, or route JSON.

Binding course plan: [tidewater-headland.md](tidewater-headland.md).
Shared warehouse course: [harbour-crit.md](harbour-crit.md). Model-plan
shape: [jungle-kit.md](jungle-kit.md). Pipeline:
[blender-assets.md](../blender-assets.md),
[art-direction.md](../art-direction.md),
[contribute-models.md](../contribute-models.md),
[assets.md](../assets.md), [world.md](../world.md),
[world-building.md](../world-building.md) Section 8.

## Purpose and biome identity

**Temperate beach, tidewater, and working harbour.** Sand, marram,
wind-sculpted pine, headland rock, a lighthouse crest, and a quay
front. The rider silhouette and charcoal road stay on hierarchy
layers 2–3. Scatter, cliffs, and the sea horizon sit behind them.

Draft travel-poster hex values live on
[tidewater-headland.md](tidewater-headland.md). They need a later
[art-direction.md](../art-direction.md) lock. Mesh authors paint toward
those hexes with `COLOR_0` and shared material PNGs. Coding does not
author palettes.

Horizon hero on Tidewater Headland is the lighthouse landmark.
Distant isles sit on the sea skyline.

## Binding docs and worker rules

| Role | Who | Owns |
| --- | --- | --- |
| Meshes, Blender scripts, textures, preview judgement | Until 1 Jan 2027: Grok 4.7 XH, one mesh id and one pass per worker. After that date: follow the repo visual rule | `tools/models/<id>.py`, glTF, shared PNGs, `tools/models/previews/` |
| Mechanical JSON, manifest, kit wiring, theme id lists, tests | Coding workers | `godot/assets/manifests/*.json`, `godot/kits/*.json`, `godot/themes/coast.json`, `docs/assets.md` rows |
| Docs | Matching slice owner | This file when a mesh or kit lands; course geometry stays on [tidewater-headland.md](tidewater-headland.md) |

Rules:

- One mesh id and one pass per worker. Never bundle two ids in one
  agent. Never bundle draft and final in one agent.
- Each owned id owns `tools/models/<id>.py`. Two workers never edit
  the same script path in the same wave.
- A later mesh worker may **import** helpers from an earlier sibling
  script read-only. It must **not** rewrite that sibling file.
- Shared textures use material names (`<material>_<variant>.png`),
  never the mesh id. Check `godot/assets/penguin-pass/textures/` and
  reuse before minting a PNG. Load an existing PNG read-only. Guard a
  new PNG with `if not os.path.exists` or an atomic replace.
- Mesh workers do not edit manifests, kits, themes, or route JSON.
  Coding registers an accepted export after the final pass.
- `Z = 0.0` is the ground line. Buried skirts, roots, and doorway
  sub-stairs land on the **draft** pass. Manifest flags stay
  `origin_at_base: false`, `lift_m: 0.0`.
- Smooth shading by default. Selective sharp creases on masonry,
  eaves, and rock arêtes. Linear `COLOR_0 >= 0.27` (sRGB `>= 0.55`).
  Albedo luminance `0.18..0.88`. Opaque solid foliage; zero hair-thin
  alpha cards.
- Heroic exaggeration from [art-direction.md](../art-direction.md):
  flare, height, and contrast so the silhouette reads at 1280×800 and
  from 300 m.
- `pp_harbour_warehouse` is shared with Harbour Crit. This kit
  **reuses** that id. Harbour kit owns the warehouse spec. Coast kit
  only lists reuse. Do not fork a second warehouse.

## Owned vs reused mesh ids

**Owned by this kit** (draft then final, one id per pass):

| Mesh id | Role |
| --- | --- |
| `pp_dune_grass_a` | Roadside marram / dune grass |
| `pp_dune_grass_b` | Second dune-grass silhouette |
| `pp_marram_clump` | Distant dune clump |
| `pp_coast_pine_a` | Wind-sculpted coastal pine |
| `pp_coast_pine_b` | Second coastal pine |
| `pp_coast_shade_1` | Coastal shade / dock tree (course plan named the role, not the id) |
| `pp_lighthouse` | Headland hero |
| `pp_beach_hut_a` | Strand hut |
| `pp_beach_hut_b` | Second hut colourway / roof |
| `pp_seawall` | Short quay / wall module |
| `pp_boat_fishing` | Harbour fishing boat |
| `pp_boat_skiff` | Small tide skiff |
| `pp_headland_rock_a` | Headland boulder |
| `pp_headland_rock_b` | Second headland boulder |
| `pp_sea_stack_a` | Offshore stack |
| `pp_cliff_coast_a` | Coastal cliff crease |
| `pp_cliff_coast_b` | Second coastal cliff crease |
| `pp_massif_coast_headland` | Distant headland horizon |
| `pp_distant_isle` | Sea-horizon island |

**Reused, not owned:**

| Id | Use |
| --- | --- |
| `pp_harbour_warehouse` | Working harbour shed. Harbour kit owns the spec. `harbour_front` composes this id. |
| `bridge` / `pp_bridge` | Harbour creek deck |
| `sign` / `pp_milestone` | Harbour and crest milestones |
| `bunting` / `pp_bunting_span` | Harbour start colour |
| `river_dock` | Only if a creek dock is staged; pair with `pp_coast_shade_1`, never a willow |
| `pp_dock_boat` | Harbour waterline only if the lake dock boat still reads beside the new fishing boat and skiff |
| `pp_reeds` | Creek mouths only |
| `pp_quay_wall` | Brief harbour furniture beside `pp_seawall` |
| start / finish arch | Existing gantry |

## Manifest families and kinds

| Family file | Owned ids | Kind |
| --- | --- | --- |
| `undergrowth.json` | `pp_dune_grass_a`, `pp_dune_grass_b`, `pp_marram_clump` | `grass` |
| `trees.json` | `pp_coast_pine_a`, `pp_coast_pine_b` | `tree_conifer` |
| `trees.json` | `pp_coast_shade_1` | `tree_broadleaf` |
| `rocks.json` | `pp_headland_rock_a`, `pp_headland_rock_b`, `pp_sea_stack_a`, `pp_cliff_coast_a`, `pp_cliff_coast_b` | `rock` |
| `rocks.json` | `pp_massif_coast_headland`, `pp_distant_isle` | `landmark` |
| `coast.json` (new architecture family, same job as `jungle.json`) | `pp_lighthouse`, `pp_beach_hut_a`, `pp_beach_hut_b` | `landmark` |
| `coast.json` | `pp_seawall`, `pp_boat_fishing`, `pp_boat_skiff` | `prop` |

`pp_harbour_warehouse` registers in the family Harbour kit names.
Coast kit does not choose that family.

Triangle floors follow [blender-assets.md](../blender-assets.md):
grass 80–450; coastal pines use the alpine-conifer floor 600–1,200 and
may sit at the top of that band for wind-flagged boughs; broadleaf
shade tree 2,200–3,800; rocks and cliffs 300–800 (coastal cliffs and
the sea stack may land at the top of that band); small props
300–1,200; hero architecture and the fishing boat 2,000–8,000; horizon
massifs follow alpine massif craft.

## Shared new textures

Name every new PNG after the surface material. Authors write the PNG
on that id’s **final** pass. Later meshes load it read-only.

| File | Authoring mesh | Reused by |
| --- | --- | --- |
| `foliage_marram.png` | `pp_dune_grass_a` | `pp_dune_grass_b`, `pp_marram_clump` |
| `bark_coast_pine.png` | `pp_coast_pine_a` | `pp_coast_pine_b` |
| `foliage_coast_pine.png` | `pp_coast_pine_a` | `pp_coast_pine_b` |
| `bark_coast_shade.png` | `pp_coast_shade_1` | — |
| `foliage_coast_shade.png` | `pp_coast_shade_1` | — |
| `rock_coast_headland.png` | `pp_cliff_coast_a` | `pp_cliff_coast_b`, `pp_headland_rock_a`, `pp_headland_rock_b`, `pp_sea_stack_a`, `pp_massif_coast_headland`, `pp_distant_isle`, lighthouse plinth, seawall wet toe if needed |
| `stone_coast_seawall.png` | `pp_seawall` | lighthouse plinth courses if the dressed quay stone reads |
| `plaster_coast_lime.png` | `pp_lighthouse` | — |
| `glass_coast_lantern.png` | `pp_lighthouse` | beach-hut windows |
| `wood_coast_weathered.png` | `pp_beach_hut_a` | `pp_beach_hut_b`, lighthouse door and gallery deck, boat thwarts |
| `plaster_coast_hut.png` | `pp_beach_hut_a` | `pp_beach_hut_b` (`COLOR_0` carries the second colourway) |
| `roof_coast_hut_felt.png` | `pp_beach_hut_a` | — |
| `roof_coast_hut_tile.png` | `pp_beach_hut_b` | — |
| `wood_coast_hull.png` | `pp_boat_fishing` | `pp_boat_skiff` |

Reuse existing `mat_forged_iron.png` for lantern cage, gallery rail,
boat fittings, and hut hinges. Do not reuse `pine_bark.png`,
`pine_foliage.png`, `mat_willow_bark.png`, `mat_willow_foliage.png`,
`rock_sandstone.png`, or alpine plaster / roof tiles as the coast
identity.

Warehouse textures belong to Harbour kit. Coast authors do not mint
warehouse PNGs.

## Mesh table

| Id | Role | Script | Manifest | Kind |
| --- | --- | --- | --- | --- |
| `pp_dune_grass_a` | Roadside marram | `tools/models/pp_dune_grass_a.py` | `undergrowth.json` | `grass` |
| `pp_dune_grass_b` | Second marram | `tools/models/pp_dune_grass_b.py` | `undergrowth.json` | `grass` |
| `pp_marram_clump` | Distant dune clump | `tools/models/pp_marram_clump.py` | `undergrowth.json` | `grass` |
| `pp_coast_pine_a` | Wind pine A | `tools/models/pp_coast_pine_a.py` | `trees.json` | `tree_conifer` |
| `pp_coast_pine_b` | Wind pine B | `tools/models/pp_coast_pine_b.py` | `trees.json` | `tree_conifer` |
| `pp_coast_shade_1` | Dock / shore shade tree | `tools/models/pp_coast_shade_1.py` | `trees.json` | `tree_broadleaf` |
| `pp_lighthouse` | Headland hero | `tools/models/pp_lighthouse.py` | `coast.json` | `landmark` |
| `pp_beach_hut_a` | Strand hut A | `tools/models/pp_beach_hut_a.py` | `coast.json` | `landmark` |
| `pp_beach_hut_b` | Strand hut B | `tools/models/pp_beach_hut_b.py` | `coast.json` | `landmark` |
| `pp_seawall` | Quay wall module | `tools/models/pp_seawall.py` | `coast.json` | `prop` |
| `pp_boat_fishing` | Fishing boat | `tools/models/pp_boat_fishing.py` | `coast.json` | `prop` |
| `pp_boat_skiff` | Tide skiff | `tools/models/pp_boat_skiff.py` | `coast.json` | `prop` |
| `pp_headland_rock_a` | Headland boulder A | `tools/models/pp_headland_rock_a.py` | `rocks.json` | `rock` |
| `pp_headland_rock_b` | Headland boulder B | `tools/models/pp_headland_rock_b.py` | `rocks.json` | `rock` |
| `pp_sea_stack_a` | Offshore stack | `tools/models/pp_sea_stack_a.py` | `rocks.json` | `rock` |
| `pp_cliff_coast_a` | Cliff crease A | `tools/models/pp_cliff_coast_a.py` | `rocks.json` | `rock` |
| `pp_cliff_coast_b` | Cliff crease B | `tools/models/pp_cliff_coast_b.py` | `rocks.json` | `rock` |
| `pp_massif_coast_headland` | Distant headland | `tools/models/pp_massif_coast_headland.py` | `rocks.json` | `landmark` |
| `pp_distant_isle` | Sea-horizon isle | `tools/models/pp_distant_isle.py` | `rocks.json` | `landmark` |

## Mesh specs

Every owned id has a draft pass and a final pass. Draft blocks the
parts list as readable masses, sets scale, and buries the skirt.
Final finishes trim, bevels, `COLOR_0`, textures, and slope seating.

### `pp_dune_grass_a`

| Field | Spec |
| --- | --- |
| Id | `pp_dune_grass_a` |
| Role | Roadside marram / dune grass on the inland verge and dune toes |
| Script | `tools/models/pp_dune_grass_a.py` |
| Manifest family | `undergrowth.json` |
| Kind | `grass` |
| Target `height_m` | `0.92` above `Z = 0` |
| Target `footprint_m` | `0.85` plan diameter |
| Buried skirt | `-0.12 m` stem collar, closed bottom |
| Triangle budget | `80–450` |
| Silhouette at 1280×800 | A tuft of thick opaque blades that still reads as marram at chase distance; blades wide enough to hold `#7A8F4A` without shimmer |
| Materials / textures | Authors `foliage_marram.png`. Optional dry-tip `COLOR_0` toward `#D8BE8A` |
| Kit or scatter | Scatter on strand and dune zones. `beach_huts` kit filler |
| Parts list | Root collar; primary blade fan; secondary shorter blades; seed-head spikes on a few stems; buried stem skirt |

### `pp_dune_grass_b`

| Field | Spec |
| --- | --- |
| Id | `pp_dune_grass_b` |
| Role | Second dune-grass silhouette so scatter does not stamp one tuft |
| Script | `tools/models/pp_dune_grass_b.py` |
| Manifest family | `undergrowth.json` |
| Kind | `grass` |
| Target `height_m` | `1.10` |
| Target `footprint_m` | `1.05` |
| Buried skirt | `-0.12 m` |
| Triangle budget | `80–450` |
| Silhouette at 1280×800 | Taller, more wind-laid fan than `pp_dune_grass_a`; one side flattened as if the sea breeze combed it |
| Materials / textures | Reuses `foliage_marram.png` from `pp_dune_grass_a` final |
| Kit or scatter | Strand and dune scatter. Not a kit hero |
| Parts list | Root collar; wind-laid primary fan; upright inner blades; two seed heads; buried stem skirt |

### `pp_marram_clump`

| Field | Spec |
| --- | --- |
| Id | `pp_marram_clump` |
| Role | Distant dune clump past the near verge |
| Script | `tools/models/pp_marram_clump.py` |
| Manifest family | `undergrowth.json` |
| Kind | `grass` |
| Target `height_m` | `1.65` |
| Target `footprint_m` | `2.40` |
| Buried skirt | `-0.20 m` merged mound |
| Triangle budget | `280–450` (top of the grass band; still opaque blades, not cards) |
| Silhouette at 1280×800 | A low dune hummock of merged marram masses, readable past `80 m`, quieter than a bush |
| Materials / textures | Reuses `foliage_marram.png` |
| Kit or scatter | Mid-distance dune scatter. Not a landmark pin |
| Parts list | Sand-mound skirt; three overlapping marram masses; windward shaved face; leeward taller blades; buried mound |

### `pp_coast_pine_a`

| Field | Spec |
| --- | --- |
| Id | `pp_coast_pine_a` |
| Role | Wind-sculpted coastal pine on inland dunes |
| Script | `tools/models/pp_coast_pine_a.py` |
| Manifest family | `trees.json` |
| Kind | `tree_conifer` |
| Target `height_m` | `13.8` |
| Target `footprint_m` | `7.2` (asymmetric wind flag) |
| Buried skirt | `-2.20 m` fluted trunk and root buttresses, closed cap |
| Triangle budget | `600–1,200` (top of the alpine-conifer band) |
| Silhouette at 1280×800 | Bare windward trunk, crown flagged inland, scalloped opaque needle shelves; readable from `10 m` to `350 m`. Distinct from alpine Christmas-tree pines |
| Materials / textures | Authors `bark_coast_pine.png` and `foliage_coast_pine.png` |
| Kit or scatter | Inland-dune scatter. Identity tree for theme `coast` |
| Parts list | Buried root flare; leaning fluted trunk; windward dead stubs; primary boughs; secondary flagged needle shelves; closed crown cap |

### `pp_coast_pine_b`

| Field | Spec |
| --- | --- |
| Id | `pp_coast_pine_b` |
| Role | Second coastal pine, shorter and more candelabra |
| Script | `tools/models/pp_coast_pine_b.py` |
| Manifest family | `trees.json` |
| Kind | `tree_conifer` |
| Target `height_m` | `11.4` |
| Target `footprint_m` | `6.4` |
| Buried skirt | `-2.00 m` |
| Triangle budget | `600–1,200` |
| Silhouette at 1280×800 | Twin-leader or candelabra fork, still wind-flagged; pairs with `pp_coast_pine_a` without cloning it |
| Materials / textures | Reuses `bark_coast_pine.png` and `foliage_coast_pine.png` |
| Kit or scatter | Inland-dune scatter |
| Parts list | Buried roots; short trunk; two leaders; flagged bough shelves; lower deadwood collar; closed caps |

### `pp_coast_shade_1`

| Field | Spec |
| --- | --- |
| Id | `pp_coast_shade_1` |
| Role | Coastal shade tree for dock, shore, and harbour yards. Replaces willow identity on `river_dock` and `Theme.water.dock_tree_id` |
| Script | `tools/models/pp_coast_shade_1.py` |
| Manifest family | `trees.json` |
| Kind | `tree_broadleaf` |
| Target `height_m` | `9.6` |
| Target `footprint_m` | `8.4` |
| Buried skirt | `-2.20 m` buttress roots, closed cap |
| Triangle budget | `2,200–3,800` |
| Silhouette at 1280×800 | Low, wide, wind-sheared broadleaf crown on a short trunk; reads as harbour shade from the quay. Distinct from willow weep, alpine broadleaf, and jungle canopy |
| Materials / textures | Authors `bark_coast_shade.png` and `foliage_coast_shade.png` |
| Kit or scatter | Dock / shore tree. Optional `harbour_front` yard tree. Theme `water.dock_tree_id` after the coast theme exists |
| Parts list | Buried buttress roots; short trunk; primary limbs; secondary forks; sculpted `subdivisions=2` leaf cushions; windward shaved crown edge |

### `pp_lighthouse`

| Field | Spec |
| --- | --- |
| Id | `pp_lighthouse` |
| Role | Headland hero and Act 1 / climb / crest weenie |
| Script | `tools/models/pp_lighthouse.py` |
| Manifest family | `coast.json` |
| Kind | `landmark` |
| Target `height_m` | `28.0` to the lantern vent |
| Target `footprint_m` | `8.6` including gallery overhang |
| Buried skirt | `-1.80 m` battered plinth. Door sub-stairs continue to the same depth (`0.18–0.22 m` risers, `0.28–0.34 m` treads) |
| Triangle budget | `2,000–8,000` (showcase landmark; sit high in the band) |
| Silhouette at 1280×800 | White tapered shaft, one red daymark band, dark gallery ring, lantern house with a readable cap. Holds the start forward cone across the headland |
| Materials / textures | Authors `plaster_coast_lime.png` (`#E8EEF2` shaft) and `glass_coast_lantern.png`. Daymark `#C44536` in albedo or `COLOR_0`. Reuses `mat_forged_iron.png`, `wood_coast_weathered.png`, `rock_coast_headland.png` / `stone_coast_seawall.png` on the plinth |
| Kit or scatter | `lighthouse` kit hero. Not scatter |
| Parts list | Battered plinth; tapered shaft; gallery rail; lantern house; daymark band; door + sub-stairs; lantern cap and vent; iron gallery posts; recessed door with jambs |

Front door faces local `-Z` (glTF), matching other hero architecture.

### `pp_beach_hut_a`

| Field | Spec |
| --- | --- |
| Id | `pp_beach_hut_a` |
| Role | Strand hut, first colourway |
| Script | `tools/models/pp_beach_hut_a.py` |
| Manifest family | `coast.json` |
| Kind | `landmark` |
| Target `height_m` | `4.35` to the ridge |
| Target `footprint_m` | `4.80` including porch |
| Buried skirt | `-1.40 m` timber piles / masonry pads. Door sub-stairs to the same depth |
| Triangle budget | `2,000–8,000` |
| Silhouette at 1280×800 | Small pitched hut on short piles, deep eave, painted door, readable as beach furniture from the strand road |
| Materials / textures | Authors `wood_coast_weathered.png`, `plaster_coast_hut.png`, `roof_coast_hut_felt.png`. Reuses `glass_coast_lantern.png` and `mat_forged_iron.png` |
| Kit or scatter | `beach_huts` kit |
| Parts list | Buried piles / pads; deck; wall box; pitched roof with real slab thickness; door + sub-stairs; window with shutter; porch posts; ridge cap |

### `pp_beach_hut_b`

| Field | Spec |
| --- | --- |
| Id | `pp_beach_hut_b` |
| Role | Second hut colourway and roof so a cluster does not stamp one shed |
| Script | `tools/models/pp_beach_hut_b.py` |
| Manifest family | `coast.json` |
| Kind | `landmark` |
| Target `height_m` | `4.70` |
| Target `footprint_m` | `5.10` |
| Buried skirt | `-1.40 m` plus door sub-stairs |
| Triangle budget | `2,000–8,000` |
| Silhouette at 1280×800 | Slightly taller hut, tile roof `#B85A3C`, different door colour via `COLOR_0` on shared plaster |
| Materials / textures | Authors `roof_coast_hut_tile.png`. Reuses hut A wood, plaster, glass, iron |
| Kit or scatter | `beach_huts` kit |
| Parts list | Buried piles; deck; wall box; tile roof with bargeboards; door + sub-stairs; paired windows; side bench or step cheek; ridge cap |

### `pp_seawall`

| Field | Spec |
| --- | --- |
| Id | `pp_seawall` |
| Role | Short quay / wall module for `harbour_front`. Distinct from furniture `pp_quay_wall` |
| Script | `tools/models/pp_seawall.py` |
| Manifest family | `coast.json` |
| Kind | `prop` |
| Target `height_m` | `1.85` above `Z = 0` (coping included) |
| Target `footprint_m` | `6.40` along the wall run; `1.10` thickness |
| Buried skirt | `-1.20 m` masonry footing, wet toe allowed toward the waterline |
| Triangle budget | `300–1,200` |
| Silhouette at 1280×800 | Dressed coastal wall with a readable coping, weep holes, and a battered sea face; tiles as a short module |
| Materials / textures | Authors `stone_coast_seawall.png`. Wet toe may reuse `rock_coast_headland.png` with darker `COLOR_0` |
| Kit or scatter | `harbour_front` kit. Brief runs only |
| Parts list | Buried footing; battered sea face; land face; coping course; end quoins; weep slots; closed bottom |

Module length is a placement contract: kit authors tile `pp_seawall`
along the quay. The mesh itself is one module.

### `pp_boat_fishing`

| Field | Spec |
| --- | --- |
| Id | `pp_boat_fishing` |
| Role | Harbour fishing boat at the waterline |
| Script | `tools/models/pp_boat_fishing.py` |
| Manifest family | `coast.json` |
| Kind | `prop` |
| Target `height_m` | `4.60` to the masthead / cabin roof |
| Target `footprint_m` | `9.20` length; `3.10` beam |
| Buried skirt | Keel and hull continue `-0.90 m` below the waterline datum so the boat seats in the sea plane. `origin_at_base: false` |
| Triangle budget | `2,000–8,000` |
| Silhouette at 1280×800 | Working hull, raised bow, small cabin, short mast; reads as a harbour boat beside the quay, distinct from `pp_dock_boat` |
| Materials / textures | Authors `wood_coast_hull.png`. Reuses `mat_forged_iron.png` and `wood_coast_weathered.png` |
| Kit or scatter | `harbour_front` waterline. May sit at the tide plane |
| Parts list | Keel; hull strakes; gunwale; cabin; mast and boom stub; rudder; thwarts; bow stem; buried keel |

Waterline `Z = 0` on this mesh is the hull waterline, not a hillside
ground line. Placement still uses `lift_m: 0.0`.

### `pp_boat_skiff`

| Field | Spec |
| --- | --- |
| Id | `pp_boat_skiff` |
| Role | Small tide skiff |
| Script | `tools/models/pp_boat_skiff.py` |
| Manifest family | `coast.json` |
| Kind | `prop` |
| Target `height_m` | `1.35` |
| Target `footprint_m` | `4.40` length; `1.55` beam |
| Buried skirt | Keel `-0.45 m` below waterline datum |
| Triangle budget | `800–2,000` (readable hull above the small-prop floor) |
| Silhouette at 1280×800 | Open lapstrake skiff, pointed bow, two thwarts; small enough to sit on wet sand or beside the fishing boat |
| Materials / textures | Reuses `wood_coast_hull.png` and `mat_forged_iron.png` |
| Kit or scatter | `harbour_front` waterline or wet sand |
| Parts list | Keel; lapstrake hull; gunwale; two thwarts; bow stem; stern transom; buried keel |

### `pp_headland_rock_a`

| Field | Spec |
| --- | --- |
| Id | `pp_headland_rock_a` |
| Role | Headland boulder |
| Script | `tools/models/pp_headland_rock_a.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| Target `height_m` | `3.40` |
| Target `footprint_m` | `5.20` |
| Buried skirt | `-1.60 m` bedrock skirt, closed cap |
| Triangle budget | `300–800` |
| Silhouette at 1280×800 | Multi-lobe coastal boulder with stepped cleavage and a wet-dark toe; monumental, not an icosphere |
| Materials / textures | Reuses `rock_coast_headland.png` from `pp_cliff_coast_a` final |
| Kit or scatter | `headland_rocks` and `lighthouse` kits. Headland scatter |
| Parts list | Buried skirt; primary lobe; secondary shoulder; fracture ledge; chamfered arête; closed bottom |

### `pp_headland_rock_b`

| Field | Spec |
| --- | --- |
| Id | `pp_headland_rock_b` |
| Role | Second headland boulder, lower and wider |
| Script | `tools/models/pp_headland_rock_b.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| Target `height_m` | `2.35` |
| Target `footprint_m` | `6.10` |
| Buried skirt | `-1.60 m` |
| Triangle budget | `300–800` |
| Silhouette at 1280×800 | Slab-and-cluster boulder that sits beside rock A without matching its outline |
| Materials / textures | Reuses `rock_coast_headland.png` |
| Kit or scatter | `headland_rocks` kit. Headland scatter |
| Parts list | Buried skirt; long slab lobe; stacked cobble shoulder; wet toe; chamfered lip; closed bottom |

### `pp_sea_stack_a`

| Field | Spec |
| --- | --- |
| Id | `pp_sea_stack_a` |
| Role | Offshore stack on the sea table |
| Script | `tools/models/pp_sea_stack_a.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| Target `height_m` | `16.5` above the placement datum |
| Target `footprint_m` | `9.40` |
| Buried skirt | `-5.50 m` (cliff contract) so the stack seats in water and rock |
| Triangle budget | `300–800` (top of the cliff band) |
| Silhouette at 1280×800 | Isolated sea stack with a narrower waist and a capped crown; readable offshore from the strand |
| Materials / textures | Reuses `rock_coast_headland.png`. Wet lower third darker `COLOR_0` |
| Kit or scatter | `headland_rocks` kit. Offshore scatter on the sea side |
| Parts list | Buried skirt; wet plinth; waisted shaft; crown cap; one fracture ledge; closed bottom |

### `pp_cliff_coast_a`

| Field | Spec |
| --- | --- |
| Id | `pp_cliff_coast_a` |
| Role | Coastal cliff crease on the climb and lighthouse kit |
| Script | `tools/models/pp_cliff_coast_a.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| Target `height_m` | `14.8` |
| Target `footprint_m` | `11.2` |
| Buried skirt | `-5.50 m` flared bedrock skirt |
| Triangle budget | `300–800` (top of the cliff band) |
| Silhouette at 1280×800 | Stratified coastal crease with a sea-cut face and a landward shoulder; reads as headland rock `#8A8176`, not desert sandstone or alpine granite |
| Materials / textures | Authors `rock_coast_headland.png` |
| Kit or scatter | `lighthouse` kit. Climb and descent scatter |
| Parts list | Buried skirt; sea-cut face; landward shoulder; two strata ledges; arête chamfer; closed bottom |

### `pp_cliff_coast_b`

| Field | Spec |
| --- | --- |
| Id | `pp_cliff_coast_b` |
| Role | Second coastal cliff crease, stepped and lower |
| Script | `tools/models/pp_cliff_coast_b.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| Target `height_m` | `12.2` |
| Target `footprint_m` | `12.6` |
| Buried skirt | `-5.50 m` |
| Triangle budget | `300–800` |
| Silhouette at 1280×800 | Stepped coastal shoulder with a broken skyline; pairs with crease A on the climb |
| Materials / textures | Reuses `rock_coast_headland.png` |
| Kit or scatter | Climb, descent, and south-strand scatter |
| Parts list | Buried skirt; lower bench; upper bench; broken skyline teeth; wet toe; closed bottom |

### `pp_massif_coast_headland`

| Field | Spec |
| --- | --- |
| Id | `pp_massif_coast_headland` |
| Role | Distant headland horizon mass |
| Script | `tools/models/pp_massif_coast_headland.py` |
| Manifest family | `rocks.json` |
| Kind | `landmark` |
| Target `height_m` | `108` above `Z = 0` |
| Target `footprint_m` | `520` plan diameter |
| Buried skirt | `-80.0 m` apron, alpine massif contract |
| Triangle budget | Alpine massif craft (shipped massifs sit near `4,800` tris; match that craft, not a rock-band boulder) |
| Silhouette at 1280×800 | Low coastal headland on the sea skyline, cliff lip toward the water, quieter than a mountain peak. Front faces local `-Z` |
| Materials / textures | Reuses `rock_coast_headland.png`. Distance `COLOR_0` toward haze `#8FB4C4` |
| Kit or scatter | Theme horizon / massif id after `coast.json` exists. Outside the course bounding radius |
| Parts list | Buried apron; sea-cliff lip; inland slope; one secondary head; haze-ready crown; closed apron bottom |

### `pp_distant_isle`

| Field | Spec |
| --- | --- |
| Id | `pp_distant_isle` |
| Role | Sea-horizon island |
| Script | `tools/models/pp_distant_isle.py` |
| Manifest family | `rocks.json` |
| Kind | `landmark` |
| Target `height_m` | `46` above `Z = 0` |
| Target `footprint_m` | `280` plan diameter |
| Buried skirt | `-80.0 m` apron so the isle seats in the sea horizon |
| Triangle budget | Alpine massif craft, quieter silhouette than the headland massif |
| Silhouette at 1280×800 | Low island hump on the sea skyline, one high point, no alpine snow. Front faces local `-Z` |
| Materials / textures | Reuses `rock_coast_headland.png`. Stronger haze `COLOR_0` than the near headland |
| Kit or scatter | Theme horizon. Tidewater may leave `horizon.hero_id` empty or point at this isle; the lighthouse stays a course landmark |
| Parts list | Buried apron; waterline skirt; island hump; secondary knob; closed apron bottom |

## Landmark kits

Kits pin on Tidewater Headland. Files land later under `godot/kits/`.
Existing ops only: `props`, `connect_road`, `connecting_road`,
`crowd`, `fence_run`, `reeds_cluster`, `prop_variants`. A layout that
uses existing ops does not add a Godot composer.

| Kit id | Layout | Mesh ids |
| --- | --- | --- |
| `harbour_front` | `straight` | `pp_harbour_warehouse` (reuse; Harbour kit spec), `pp_seawall`, `pp_boat_fishing`, `pp_boat_skiff` |
| `beach_huts` | `roadside` | `pp_beach_hut_a`, `pp_beach_hut_b`, `pp_dune_grass_a` |
| `headland_rocks` | `bend` | `pp_headland_rock_a`, `pp_headland_rock_b`, `pp_sea_stack_a` |
| `lighthouse` | `crest` | `pp_lighthouse`, `pp_headland_rock_a`, `pp_cliff_coast_a` |

Reuse kits: `bridge`, `sign`, `bunting`. `river_dock` only if a creek
dock is staged, with `pp_coast_shade_1` as the dock tree.

Scatter and horizon ids that are not kit pins: `pp_dune_grass_b`,
`pp_marram_clump`, `pp_coast_pine_a`, `pp_coast_pine_b`,
`pp_coast_shade_1`, `pp_cliff_coast_b`, `pp_massif_coast_headland`,
`pp_distant_isle`.

`harbour_front` may add `pp_coast_shade_1` as a yard tree after that
mesh is accepted. It still reuses `pp_harbour_warehouse`.

## Reuse vs do-not-reuse

**Reuse**

- `pp_bridge`, `pp_milestone`, `pp_bunting_span`, start / finish arch
- `pp_quay_wall` as brief harbour furniture
- `pp_reeds` at creek mouths only
- `pp_dock_boat` only if it still reads on this quay
- `river_dock` only with `pp_coast_shade_1`
- `pp_harbour_warehouse` from Harbour kit
- `mat_forged_iron.png`

**Do not reuse**

- `pp_hut`
- `pp_saguaro_*`, `pp_palm_oasis_*`
- `pp_willow_*` as the coastal or dock tree
- Jungle canopy, stilt kits, and jungle dock mangroves
- Alpine pines as the identity scatter
- Sandstone desert cliffs as the headland
- `pp_redwood_*` as the coast pine (redwoods are a different coastal
  giant; Tidewater identity is wind pine, marram, and headland rock)
- A second warehouse id beside `pp_harbour_warehouse`

## Wave plan

Draft pass: silhouette, scale, buried skirt, readable masses from the
parts list. One id per worker.

Final pass: trim, bevels, `COLOR_0`, textures, slope seating. One id
per worker. Final waits on that id’s draft.

Texture-authoring meshes finish before any later mesh that reuses
their PNG. Parallel drafts run only when script paths differ.

`pp_harbour_warehouse` has no wave in this kit.

| Wave | Pass | Exclusive writable (one path per agent) | Depends on |
| --- | --- | --- | --- |
| 1 | Draft, parallel | `tools/models/pp_dune_grass_a.py`, `tools/models/pp_coast_pine_a.py`, `tools/models/pp_coast_shade_1.py`, `tools/models/pp_cliff_coast_a.py`, `tools/models/pp_lighthouse.py`, `tools/models/pp_beach_hut_a.py`, `tools/models/pp_seawall.py`, `tools/models/pp_boat_fishing.py` | — |
| 1F-a | Final, parallel | `tools/models/pp_dune_grass_a.py`, `tools/models/pp_coast_pine_a.py`, `tools/models/pp_coast_shade_1.py`, `tools/models/pp_cliff_coast_a.py`, `tools/models/pp_seawall.py`, `tools/models/pp_boat_fishing.py` | Matching wave 1 draft for that id |
| 1F-b | Final | `tools/models/pp_lighthouse.py` | Lighthouse draft; `pp_cliff_coast_a` final (`rock_coast_headland.png`); `pp_seawall` final (`stone_coast_seawall.png`) |
| 1F-c | Final | `tools/models/pp_beach_hut_a.py` | Hut A draft; `pp_lighthouse` final (`glass_coast_lantern.png`) |
| 2 | Draft, parallel | `tools/models/pp_dune_grass_b.py`, `tools/models/pp_marram_clump.py` | `pp_dune_grass_a` final (`foliage_marram.png`) |
| 2F | Final | Same paths as wave 2 | Matching wave 2 draft |
| 3 | Draft | `tools/models/pp_coast_pine_b.py` | `pp_coast_pine_a` final (pine bark and foliage) |
| 3F | Final | `tools/models/pp_coast_pine_b.py` | Wave 3 draft |
| 4 | Draft, parallel | `tools/models/pp_cliff_coast_b.py`, `tools/models/pp_headland_rock_a.py`, `tools/models/pp_headland_rock_b.py`, `tools/models/pp_sea_stack_a.py`, `tools/models/pp_massif_coast_headland.py`, `tools/models/pp_distant_isle.py` | `pp_cliff_coast_a` final (`rock_coast_headland.png`) |
| 4F | Final | Same paths as wave 4 | Matching wave 4 draft |
| 5 | Draft | `tools/models/pp_beach_hut_b.py` | `pp_beach_hut_a` final (hut wood, plaster, glass) |
| 5F | Final | `tools/models/pp_beach_hut_b.py` | Wave 5 draft |
| 6 | Draft | `tools/models/pp_boat_skiff.py` | `pp_boat_fishing` final (`wood_coast_hull.png`) |
| 6F | Final | `tools/models/pp_boat_skiff.py` | Wave 6 draft |
| Manifest | Coding after each accepted final | Matching family file; `docs/assets.md` | Mesh export. Mesh workers do not edit manifests |
| Kits | Coding | One `godot/kits/<id>.json` per kit when props exist | Owned finals, plus Harbour warehouse when that mesh exists |
| Theme | Coding last among data wiring | `godot/themes/coast.json` | Meshes, kits, sea-table and `sea` horizon slices from the course plan |
| Shots | Visual worker for the date rule above | Inspect `./x shots` | Theme + meshes |

Wave 1 drafts may run together: each id owns a different script.
A reuse mesh never starts its draft until the authoring mesh’s
**final** has written the shared PNG. Lighthouse draft may block
plinth stone as a mass before the shared rock and seawall PNGs exist.

## Implementation order (later)

This file does not start that work.

1. Coastal sea-table and `sea` horizon engine slices from
   [tidewater-headland.md](tidewater-headland.md).
2. Mesh waves in the table above, one id and one pass per worker.
3. Manifest rows, `coast.json` family file, kits, then theme `coast`.
4. Harbour warehouse stays on the Harbour kit schedule. Coast kits
   wait on that shared id before `harbour_front` is complete.
5. Course generator and `./x course-check --strict` stay on the
   Tidewater plan.

## Done criteria

- Every owned id has an accepted draft and an accepted final, with
  the parts list finished, buried skirt or keel in place, and
  measured manifest bounds.
- Shared PNGs exist under material names and later meshes load them
  read-only.
- `pp_harbour_warehouse` is the Harbour kit mesh. No second warehouse
  id exists.
- `pp_coast_shade_1` is the dock / shore tree. Willows stay off the
  coast theme.
- Kits `harbour_front`, `beach_huts`, `headland_rocks`, and
  `lighthouse` compose the mesh ids in the kit table.
- Previews sit under `tools/models/previews/`. Turntable floor stays
  at `Z = 0`. Buildings and trees also show a 35° slope check.
- [art-direction.md](../art-direction.md) review checklist holds on
  preview frames and, after theme wiring, on `./x shots`.

## Verify commands

No mesh work runs in this planning session. Later authors use:

```bash
flatpak run org.blender.Blender --background --python "$PWD/tools/models/<id>.py"
```

Pass `-- --export` when the script supports it. Inspect
`tools/models/previews/` before calling a pass done. Open a glTF with
`tools/models/open_gltf.py`.

After wiring:

```bash
./x typecheck
./x lint
CRATE=pp-theme ./x test
CRATE=pp-place ./x test
CRATE=pp-godot ./x test
./x smoke
```

After look changes, once theme `coast` exists:

```bash
PENGUIN_PASS_THEME=coast ./x shots
```

Inspect PNGs under `target/shots/verify/`. Course shots wait on the
Tidewater generator.

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, texture, or catalog row. It does not
edit [tidewater-headland.md](tidewater-headland.md),
[harbour-crit.md](harbour-crit.md), [art-direction.md](../art-direction.md),
or any other doc. It does not author `pp_harbour_warehouse`.
