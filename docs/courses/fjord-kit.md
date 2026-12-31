# Fjord biome kit

> **Status:** Implemented (`godot/assets/manifests/fjord.json`, `trees.json`,
> `rocks.json`, `godot/themes/fjord.json`, and `godot/kits/` fjord kits). All
> meshes are authored in Blender under `tools/models/<id>.py` with shared
> material-named textures, buried grounding, descending doorway sub-stairs,
> and `+X` leeward wind alignment on coastal spruces.

Working title **Fjord kit**. Theme stem `fjord`. This file is the model
plan for the cold coastal identity that
[fjord-shelf.md](fjord-shelf.md) already names. It does not author
meshes, Blender scripts, textures, kits, theme JSON, or route JSON.

Binding references: [art-direction.md](../art-direction.md),
[blender-assets.md](../blender-assets.md),
[contribute-models.md](../contribute-models.md),
[assets.md](../assets.md), [world.md](../world.md),
[world-building.md](../world-building.md) Section 8,
[fjord-shelf.md](fjord-shelf.md). Model-plan shape follows
[jungle-kit.md](jungle-kit.md).

## Purpose and biome identity

**Cold fjord shelf, ferry quay, wet slate cliff, turf roof, dark
coastal spruce.** The kit unifies what a later
`godot/themes/fjord.json` must promise: steel fjord water, wet slate
toes, cold turf, wind-flagged spruce, tar-timber harbour work, and a
far-shore wall across the water.

Break alpine meadow soup with wet slate, tar timber, turf roofs, and
dark spruce. The rider silhouette and charcoal road stay on hierarchy
layers 2–3; cliffs, stacks, and the far wall sit behind and above them.

Fjord Shelf (`fjord_shelf`) is the planning loop that uses `fjord`.
[Tidewater Headland](tidewater-headland.md) stays a separate sand and
tide kit. Alpine remains the wrong climate and horizon for this road.

Draft travel-poster hexes live in [fjord-shelf.md](fjord-shelf.md).
They need a later [art-direction.md](../art-direction.md) lock. They
are not theme JSON yet.

## Binding docs and worker rules

Until **1 Jan 2027**, in-repo mesh authoring for this kit is
**Grok 4.7 XH**. One mesh id and one pass per worker.

| Role | Who | Owns |
| --- | --- | --- |
| Meshes, Blender scripts, textures, preview judgement | Grok 4.7 XH | `tools/models/<id>.py`, glTF, pack textures |
| Mechanical JSON, manifest, kit wiring, tests | Coding workers | `godot/assets/manifests/*.json`, `godot/kits/*.json`, later `godot/themes/fjord.json` |
| Docs | Matching slice owner | This file after a mesh lands; [assets.md](../assets.md) credits; [world.md](../world.md) after engine slices |

Rules:

- One mesh id per pass. Do not bundle two mesh ids in one worker.
- One script per id: `tools/models/<id>.py`. Two workers never edit the
  same script path in the same wave.
- Draft then final. A draft pass locks silhouette, buried grounding,
  and the listed parts. A later final pass on the same id adds
  secondary trim, heroic flare, and the 35° slope preview. The final
  worker does not start until that id’s draft is accepted.
- A later mesh worker may **import** helpers from an earlier sibling
  script read-only. It must **not** rewrite that sibling file.
- Texture authors run first. Shared PNGs are named after the material,
  never after the mesh id. Later workers load those PNGs read-only.
- `pp_spruce_1` authors the shared spruce bark and foliage PNGs.
  `pp_spruce_2`, `pp_spruce_3`, and `pp_forest_clump_spruce_a` wait on
  those files.
- Mesh workers do not edit manifests. Coding registers exports after
  acceptance.
- No `theme.name == "fjord"` branches in engine crates. Behaviour reads
  theme fields and catalogue ids.
- A landmark layout that uses existing kit ops does not add a Godot
  composer.
- Smooth shading by default. Buried roots, skirts, foundations, and
  doorway sub-stairs on the first pass. `origin_at_base: false`,
  `lift_m: 0.0`. `Z = 0.0` is the ground line.

## Identity meshes that are already listed

Quay shade on Fjord Shelf is `pp_spruce_2`. That id is already in the
NEW mesh table below. Theme water later sets `dock_tree_id` to
`pp_spruce_2`. No extra quay-shade tree is required.

`pp_quay_wall` is reuse furniture on the brief ferry span. It is not a
new identity mesh.

`pp_reeds` stay at beck mouths only. They are not quay shade and not
identity scatter.

## Required new meshes

Polygon floors from [blender-assets.md](../blender-assets.md):
architecture and hero landmarks **2 000–8 000**; rocks and cliffs
**300–800** (fjord cliffs may land at the top of that band, and stacks
may sit above it when the silhouette earns the extra); alpine-conifer
craft is the wrong floor for identity spruce — coastal spruce follows
the jungle-tree craft band **2 300–3 600**; distant clumps sit above
the old pine-clump floor; massifs follow alpine massif craft.

Every grounded hillside prop extends buried geometry below Blender
`Z = 0.0`. Buildings carry doorway sub-stairs to the foundation depth
(`~0.18–0.22 m` risers, `~0.28–0.34 m` treads). Boats and pier decks
may meet the waterline; pile toes still bury.

`height_m` below is above-ground visual height. `footprint_m` is the
plan AABB width × depth. Manifest `height_m` and `footprint_radius_m`
are measured from the exported glTF after acceptance.

### Shared new textures

Check `godot/assets/penguin-pass/textures/` first. Reuse
`mat_forged_iron.png` for bollards, lamp iron, and boat fittings.
Reuse `rock_basalt.png` only as a dark talus helper, not as the wet
slate identity. Do not reuse `pine_bark.png`, `pine_foliage.png`,
`mat_willow_bark.png`, `mat_willow_foliage.png`, `mat_alpine_stone.png`,
or `mat_alpine_roof_slate.png` as fjord identity.

| File | Authoring mesh |
| --- | --- |
| `bark_spruce_coastal.png` | `pp_spruce_1` |
| `foliage_spruce_coastal.png` | `pp_spruce_1` |
| `rock_slate_wet.png` | `pp_cliff_fjord_a` |
| `stone_fjord_ashlar.png` | `pp_turf_house_a` |
| `roof_turf_sod.png` | `pp_turf_house_a` |
| `wood_tar_timber.png` | `pp_boathouse` |
| `paint_hull_coastal.png` | `pp_ferry_boat` |
| `glass_harbour_lamp.png` | `pp_harbour_light` |
| `plaster_fjord_lime.png` | `pp_turf_house_a` |

Standard tileable maps stay `512×512`. Albedo luminance `0.18..0.88`.
`COLOR_0` sRGB `>= 0.55`.

### `pp_spruce_1`

| Field | Spec |
| --- | --- |
| Role | Dark coastal spruce, roadside hero |
| Script | `tools/models/pp_spruce_1.py` |
| Manifest family | `trees.json` |
| Kind | `tree_spruce` |
| `height_m` | `12.4` |
| `footprint_m` | `5.2 × 4.8` |
| Buried depth | `-2.20 m` |
| Triangle budget | `2 300–3 200` |
| Silhouette | Narrow wind-flag crown, inland lean, dense dark mass readable at `300 m` |
| Materials | `bark_spruce_coastal.png`, `foliage_spruce_coastal.png` |
| Kit / scatter | `turf_hamlet`; theme roadside spruce; not alpine pine |

Parts, draft: fluted trunk; primary boughs; solid opaque wind-flag
crown (zero alpha cards); buried root buttresses with closed bottom
cap.

Parts, final: secondary boughs; lower deadwood stubs; bark furrow
relief; sunlit crown vs shaded underside `COLOR_0`; 35° slope preview
of the buried roots.

Authors `bark_spruce_coastal.png` and `foliage_spruce_coastal.png`.

### `pp_spruce_2`

| Field | Spec |
| --- | --- |
| Role | Second spruce silhouette; quay shade |
| Script | `tools/models/pp_spruce_2.py` |
| Manifest family | `trees.json` |
| Kind | `tree_spruce` |
| `height_m` | `10.6` |
| `footprint_m` | `5.6 × 5.0` |
| Buried depth | `-2.00 m` |
| Triangle budget | `2 300–3 200` |
| Silhouette | Broader quay crown, shorter bole, still wind-flagged |
| Materials | Shared spruce bark and foliage from `pp_spruce_1` |
| Kit / scatter | `fjord_boathouse`; `turf_bothy`; `Theme.water.dock_tree_id` |

Parts, draft: trunk; wind-flag crown; buried roots.

Parts, final: quay-side crown breakup; darker wet-base `COLOR_0`;
slope preview. Does not rewrite `pp_spruce_1.py`.

### `pp_spruce_3`

| Field | Spec |
| --- | --- |
| Role | Third spruce silhouette |
| Script | `tools/models/pp_spruce_3.py` |
| Manifest family | `trees.json` |
| Kind | `tree_spruce` |
| `height_m` | `14.2` |
| `footprint_m` | `4.8 × 4.4` |
| Buried depth | `-2.40 m` |
| Triangle budget | `2 400–3 400` |
| Silhouette | Taller hamlet spire, tighter flag, distinct from `_1` and `_2` |
| Materials | Shared spruce bark and foliage from `pp_spruce_1` |
| Kit / scatter | `turf_hamlet`; mid-slope spruce scatter |

Parts, draft: trunk; wind-flag crown; buried roots.

Parts, final: secondary branching; heroic height already in the draft
target; slope preview.

### `pp_forest_clump_spruce_a`

| Field | Spec |
| --- | --- |
| Role | Distant spruce clump |
| Script | `tools/models/pp_forest_clump_spruce_a.py` |
| Manifest family | `trees.json` |
| Kind | `forest_clump` |
| `height_m` | `16.8` |
| `footprint_m` | `18.4 × 14.6` |
| Buried depth | `-5.20 m` |
| Triangle budget | `2 400–4 800` |
| Silhouette | Merged dark spruce grove, closed hillside skirt, readable past `125 m` |
| Materials | Shared spruce bark and foliage from `pp_spruce_1` |
| Kit / scatter | Theme distant clump scatter; not a kit pin |

Parts, draft: merged trunks; grove crown mass; buried hillside skirt.

Parts, final: crown gaps that still read as spruce, not pine tiers;
skirt closed on a 35° slope.

### `pp_cliff_fjord_a`

| Field | Spec |
| --- | --- |
| Role | Wet slate cliff crease |
| Script | `tools/models/pp_cliff_fjord_a.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| `height_m` | `16.4` |
| `footprint_m` | `9.2 × 7.0` |
| Buried depth | `-5.50 m` |
| Triangle budget | `500–800` |
| Silhouette | Stepped wet-slate crease, sharp arêtes, damp toe |
| Materials | `rock_slate_wet.png` |
| Kit / scatter | `turf_bothy`; `fjord_stacks`; cut-slope scatter |

Parts, draft: primary cleavage planes; secondary ledges; buried
bedrock skirt with closed bottom cap.

Parts, final: chamfer bevels on sharp ridges; wet-toe darkening in
`COLOR_0`; 35° slope preview.

Authors `rock_slate_wet.png`.

### `pp_cliff_fjord_b`

| Field | Spec |
| --- | --- |
| Role | Second fjord cliff crease |
| Script | `tools/models/pp_cliff_fjord_b.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| `height_m` | `14.8` |
| `footprint_m` | `10.4 × 6.4` |
| Buried depth | `-5.50 m` |
| Triangle budget | `500–800` |
| Silhouette | Longer shoulder crease, distinct from `_a` |
| Materials | Shared `rock_slate_wet.png` |
| Kit / scatter | `harbour_light`; cut-slope scatter |

Parts, draft: cleavage planes; ledges; buried skirt.

Parts, final: bevels; wet-toe `COLOR_0`; slope preview.

### `pp_fjord_stack_a`

| Field | Spec |
| --- | --- |
| Role | Cold fjord sea stack |
| Script | `tools/models/pp_fjord_stack_a.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| `height_m` | `18.6` |
| `footprint_m` | `7.4 × 6.2` |
| Buried depth | `-6.40 m` (seats below `water_table_y` `-2.20 m`) |
| Triangle budget | `600–1 200` |
| Silhouette | Isolated basin stack, heroic vertical, wet collar at the waterline |
| Materials | `rock_slate_wet.png` |
| Kit / scatter | `fjord_stacks`; basin scatter |

Parts, draft: stack shaft; crown; waterline collar; buried skirt into
the fjord bed.

Parts, final: fracture ledges; wet collar `COLOR_0`; preview with the
water plane at `-2.20 m`.

### `pp_fjord_stack_b`

| Field | Spec |
| --- | --- |
| Role | Second fjord stack |
| Script | `tools/models/pp_fjord_stack_b.py` |
| Manifest family | `rocks.json` |
| Kind | `rock` |
| `height_m` | `14.2` |
| `footprint_m` | `8.8 × 5.6` |
| Buried depth | `-6.40 m` |
| Triangle budget | `600–1 200` |
| Silhouette | Broader twin-shoulder stack, distinct from `_a` |
| Materials | Shared `rock_slate_wet.png` |
| Kit / scatter | `fjord_stacks`; basin scatter |

Parts, draft: shaft; shoulders; waterline collar; buried skirt.

Parts, final: ledges; wet collar; water-plane preview.

### `pp_massif_fjord_wall`

| Field | Spec |
| --- | --- |
| Role | Far-shore fjord wall |
| Script | `tools/models/pp_massif_fjord_wall.py` |
| Manifest family | `rocks.json` |
| Kind | `landmark` |
| `height_m` | `428.0` |
| `footprint_m` | `620 × 280` |
| Buried depth | `-80.0 m` apron |
| Triangle budget | `4 200–5 400` |
| Silhouette | Long far-shore wall, turf and slate below, snow only on distant tops above `720 m` |
| Materials | `rock_slate_wet.png`; snow via `COLOR_0` or a later snowline map if the art lock asks |
| Kit / scatter | `horizon.massif_ids`; not a kit pin |

Parts, draft: wall crest; far-shore face; buried apron.

Parts, final: strata breakup; haze-ready mid values; apron closed.

### `pp_fjord_hero_wall`

| Field | Spec |
| --- | --- |
| Role | Horizon hero wall across the water |
| Script | `tools/models/pp_fjord_hero_wall.py` |
| Manifest family | `rocks.json` |
| Kind | `landmark` |
| `height_m` | `512.0` |
| `footprint_m` | `740 × 320` |
| Buried depth | `-100.0 m` apron |
| Triangle budget | `8 000–16 000` |
| Silhouette | Start-cone far wall, front faces local `-Z`, readable from the ferry quay |
| Materials | `rock_slate_wet.png` |
| Kit / scatter | `horizon.hero_id`; not a kit pin |

Parts, draft: hero face toward `-Z`; flanking shoulders; buried apron.

Parts, final: heroic height and contrast; snow only on distant tops;
apron closed.

### `pp_turf_house_a`

| Field | Spec |
| --- | --- |
| Role | Turf-roof cottage |
| Script | `tools/models/pp_turf_house_a.py` |
| Manifest family | `fjord.json` (new family file, later coding) |
| Kind | `building` |
| `height_m` | `6.4` |
| `footprint_m` | `8.2 × 6.6` |
| Buried depth | `-1.40 m` |
| Triangle budget | `2 800–5 200` |
| Silhouette | Low stone cottage, thick turf roof, squat chimney, deep eaves |
| Materials | `stone_fjord_ashlar.png`, `plaster_fjord_lime.png`, `roof_turf_sod.png`, `wood_tar_timber.png`, `mat_forged_iron.png` |
| Kit / scatter | `ferry_village`; `turf_hamlet` |

Parts, draft: plinth; walls; turf roof; chimney; door + sub-stairs to
`-1.40 m`.

Parts, final: recessed door and windows; shutters; turf overhang with
real slab thickness; chimney cap; continuous stone UVs; 35° slope
preview with the door downhill.

Authors `stone_fjord_ashlar.png`, `roof_turf_sod.png`, and
`plaster_fjord_lime.png`.

### `pp_turf_house_b`

| Field | Spec |
| --- | --- |
| Role | Second turf-roof cottage |
| Script | `tools/models/pp_turf_house_b.py` |
| Manifest family | `fjord.json` |
| Kind | `building` |
| `height_m` | `7.1` |
| `footprint_m` | `7.4 × 7.8` |
| Buried depth | `-1.40 m` |
| Triangle budget | `2 800–5 200` |
| Silhouette | Taller gable, offset chimney, distinct from `_a` |
| Materials | Shared turf-house textures from `pp_turf_house_a`; tar timber from `pp_boathouse` |
| Kit / scatter | `ferry_village`; `turf_hamlet` |

Parts, draft: plinth; walls; turf roof; chimney; door + sub-stairs.

Parts, final: openings, shutters, overhang, slope preview.

### `pp_turf_bothy`

| Field | Spec |
| --- | --- |
| Role | High-shelf bothy on the crest |
| Script | `tools/models/pp_turf_bothy.py` |
| Manifest family | `fjord.json` |
| Kind | `building` |
| `height_m` | `5.2` |
| `footprint_m` | `6.4 × 5.2` |
| Buried depth | `-1.40 m` |
| Triangle budget | `2 400–4 800` |
| Silhouette | Small crest bothy, turf roof, one chimney, windward stone |
| Materials | Shared turf-house textures; wet slate optional on the windward plinth |
| Kit / scatter | `turf_bothy` |

Parts, draft: plinth; walls; turf roof; chimney; door + sub-stairs.

Parts, final: crest-scale trim; slope preview. This is not `pp_hut`.

### `pp_boathouse`

| Field | Spec |
| --- | --- |
| Role | Ferry-village boathouse on the quay |
| Script | `tools/models/pp_boathouse.py` |
| Manifest family | `fjord.json` |
| Kind | `building` |
| `height_m` | `8.6` |
| `footprint_m` | `14.2 × 9.4` |
| Buried depth | `-1.60 m` landward plinth; water-side posts to `-4.40 m` |
| Triangle budget | `3 200–6 400` |
| Silhouette | Tar-timber shed, boat door toward the water, steep roof |
| Materials | `wood_tar_timber.png`, `stone_fjord_ashlar.png`, `mat_forged_iron.png` |
| Kit / scatter | `fjord_boathouse` |

Parts, draft: plinth; walls; roof; boat door; landward door +
sub-stairs; water-side posts.

Parts, final: recessed boat opening; iron straps; tar-timber grain;
35° slope on the landward door; water-plane preview on the posts.

Authors `wood_tar_timber.png`.

### `pp_ferry_pier`

| Field | Spec |
| --- | --- |
| Role | Timber ferry pier and piles |
| Script | `tools/models/pp_ferry_pier.py` |
| Manifest family | `fjord.json` |
| Kind | `prop` |
| `height_m` | `2.8` deck above `Z = 0`; piles continue below |
| `footprint_m` | `16.0 × 4.4` |
| Buried depth | Pile toes `-4.40 m` |
| Triangle budget | `2 000–4 800` |
| Silhouette | Straight timber pier, readable piles, bollard rhythm |
| Materials | `wood_tar_timber.png`, `mat_forged_iron.png` |
| Kit / scatter | `ferry_village`; `fjord_boathouse` |

Parts, draft: piles; deck; bollards; buried pile toes.

Parts, final: deck plank thickness; iron caps; wet-pile `COLOR_0`;
water-plane preview at `-2.20 m`. Piles may sit at the waterline.

### `pp_ferry_boat`

| Field | Spec |
| --- | --- |
| Role | Working ferry hull at the pier |
| Script | `tools/models/pp_ferry_boat.py` |
| Manifest family | `fjord.json` |
| Kind | `prop` |
| `height_m` | `5.4` (keel to cabin crown) |
| `footprint_m` | `12.8 × 4.2` |
| Buried depth | Keel `-1.80 m` below the waterline rest pose (not a hillside skirt) |
| Triangle budget | `2 400–5 600` |
| Silhouette | Working ferry, cabin, ramp or bow door, distinct from `pp_dock_boat` |
| Materials | `paint_hull_coastal.png`, `wood_tar_timber.png`, `mat_forged_iron.png` |
| Kit / scatter | `ferry_village` |

Parts, draft: hull; cabin; rails; keel.

Parts, final: ramp or bow door; iron fittings; painted hull breakup;
waterline preview. The hull may sit at the waterline.

Authors `paint_hull_coastal.png`.

### `pp_harbour_light`

| Field | Spec |
| --- | --- |
| Role | Quay light, start weenie |
| Script | `tools/models/pp_harbour_light.py` |
| Manifest family | `fjord.json` |
| Kind | `landmark` |
| `height_m` | `14.8` |
| `footprint_m` | `4.6 × 4.6` |
| Buried depth | `-1.60 m` |
| Triangle budget | `2 000–4 000` |
| Silhouette | Pale shaft, lamp room, readable in the start forward cone; not a Tidewater lighthouse crest |
| Materials | `stone_fjord_ashlar.png`, `mat_forged_iron.png`, `glass_harbour_lamp.png` |
| Kit / scatter | `harbour_light` |

Parts, draft: plinth; shaft; lamp room; door + sub-stairs to
`-1.60 m`.

Parts, final: gallery rail; lamp glass; iron hardware; slope preview.

Authors `glass_harbour_lamp.png`.

## Landmark kits

Files under `godot/kits/`. Existing ops only: `props`, `connect_road`,
`connecting_road`, `crowd`, `fence_run`, `reeds_cluster`,
`prop_variants`. No new kit op type.

Kit ids match [fjord-shelf.md](fjord-shelf.md). Courses pin kit ids,
not raw mesh ids.

| Kit id | Layout | `footprint_m` | `road_m` | Props (new + reuse) | Ops |
| --- | --- | ---: | ---: | --- | --- |
| `ferry_village` | `straight` | `28` | `16` | `pp_turf_house_a`, `pp_turf_house_b`, `pp_ferry_pier`, `pp_ferry_boat`, `pp_quay_wall`; `pp_street_lamp`; `pp_spruce_2` as quay shade | `connect_road`, `connecting_road`, `crowd` |
| `fjord_boathouse` | `roadside` | `18` | `22` | `pp_boathouse`, `pp_ferry_pier`, `pp_spruce_2` | `connect_road` |
| `turf_hamlet` | `roadside` | `20` | `24` | `pp_turf_house_a`, `pp_turf_house_b`, `pp_spruce_1`, `pp_spruce_3` | `connect_road`, `prop_variants` |
| `turf_bothy` | `crest` | `12` | `22` | `pp_turf_bothy`, `pp_spruce_2`, `pp_cliff_fjord_a` | `connect_road` |
| `harbour_light` | `straight` | `8` | `0` | `pp_harbour_light`, `pp_cliff_fjord_b` | static `props` (vista pin) |
| `fjord_stacks` | `bend` | `16` | `36` | `pp_fjord_stack_a`, `pp_fjord_stack_b`, `pp_cliff_fjord_a` | static `props` |

Scatter and horizon meshes that are not kit pins: `pp_spruce_1`,
`pp_spruce_2`, `pp_spruce_3`, `pp_forest_clump_spruce_a`,
`pp_cliff_fjord_b`, `pp_massif_fjord_wall`, `pp_fjord_hero_wall`.

`pp_spruce_2` is both kit shade and `Theme.water.dock_tree_id`.

## Reuse vs do-not-reuse

**Reuse**

- `pp_rock_tunnel_portal`, `pp_rock_tunnel_bay` — headland bore
- `pp_cliff_granite_a` / `b` / `c` — temporary cliff crease until
  `pp_cliff_fjord_*` ships
- `pp_bridge`, `pp_viaduct` — brook, beck, crest gill
- `pp_quay_wall` — brief ferry furniture
- `pp_dock_boat` — quay waterline only if the lake boat still reads;
  identity ferry is `pp_ferry_boat`
- `pp_reeds` — beck mouths only
- `pp_street_lamp` — ferry street
- `pp_finish_arch`, `pp_segment_arch` — start/finish and named segments
- `pp_rock_*` granite / basalt — shore and cut talus
- `sign`, `bridge`, `bunting` — existing kit pins

**Do not reuse as identity**

- Alpine hut: `pp_hut` is not the turf bothy
- Willow: `pp_willow_*` is not quay shade
- Pine identity: `pp_pine_*` is not the coastal tree
- Beach hut: Tidewater `pp_beach_hut_*` stays off this road
- Sand: no strand, dunes, marram, or `desert_sand`
- `pp_house_1` / `pp_house_2` slate chalets
- `pp_church` alpine spire
- `pp_mount_penguin`
- Snow fences, ski benches, palms, jungle canopy, sandstone desert
  cliffs
- `alpine_resort_village`, `pass_summit`, `gondola_terminal`,
  `hay_barn`, `alpine_chapel`

## Wave plan

One mesh id per worker. Exclusive writable is that id’s script path
only. Draft then final. Texture authors first. `pp_spruce_1` before
`pp_spruce_2` / `pp_spruce_3` because they share bark and foliage PNGs.

Mesh author on every Draft and Final row: Grok 4.7 XH.

| Wave | Pass | Exclusive writable (one path per worker) | Depends on |
| --- | --- | --- | --- |
| D1 | Draft | `tools/models/pp_spruce_1.py` (authors bark + foliage) | — |
| D2 | Draft | `tools/models/pp_cliff_fjord_a.py` (authors `rock_slate_wet.png`) | — |
| D3 | Draft | `tools/models/pp_turf_house_a.py` (authors stone, turf, lime plaster) | — |
| D4 | Draft | `tools/models/pp_boathouse.py` (authors `wood_tar_timber.png`) | — |
| D5 | Draft | `tools/models/pp_ferry_boat.py` (authors `paint_hull_coastal.png`) | D4 timber PNG |
| D6 | Draft | `tools/models/pp_harbour_light.py` (authors `glass_harbour_lamp.png`) | D3 stone PNG |
| D7 | Draft | `tools/models/pp_spruce_2.py` | D1 textures |
| D8 | Draft | `tools/models/pp_spruce_3.py` | D1 textures |
| D9 | Draft | `tools/models/pp_forest_clump_spruce_a.py` | D1 textures |
| D10 | Draft | `tools/models/pp_cliff_fjord_b.py` | D2 slate PNG |
| D11 | Draft | `tools/models/pp_fjord_stack_a.py` | D2 slate PNG |
| D12 | Draft | `tools/models/pp_fjord_stack_b.py` | D2 slate PNG |
| D13 | Draft | `tools/models/pp_massif_fjord_wall.py` | D2 slate PNG |
| D14 | Draft | `tools/models/pp_fjord_hero_wall.py` | D2 slate PNG |
| D15 | Draft | `tools/models/pp_turf_house_b.py` | D3 + D4 textures |
| D16 | Draft | `tools/models/pp_turf_bothy.py` | D3 + D4 textures |
| D17 | Draft | `tools/models/pp_ferry_pier.py` | D4 timber PNG |
| F1 | Final | `tools/models/pp_spruce_1.py` | D1 accepted |
| F2 | Final | `tools/models/pp_cliff_fjord_a.py` | D2 accepted |
| F3 | Final | `tools/models/pp_turf_house_a.py` | D3 accepted |
| F4 | Final | `tools/models/pp_boathouse.py` | D4 accepted |
| F5 | Final | `tools/models/pp_ferry_boat.py` | D5 accepted |
| F6 | Final | `tools/models/pp_harbour_light.py` | D6 accepted |
| F7 | Final | `tools/models/pp_spruce_2.py` | D7 accepted |
| F8 | Final | `tools/models/pp_spruce_3.py` | D8 accepted |
| F9 | Final | `tools/models/pp_forest_clump_spruce_a.py` | D9 accepted |
| F10 | Final | `tools/models/pp_cliff_fjord_b.py` | D10 accepted |
| F11 | Final | `tools/models/pp_fjord_stack_a.py` | D11 accepted |
| F12 | Final | `tools/models/pp_fjord_stack_b.py` | D12 accepted |
| F13 | Final | `tools/models/pp_massif_fjord_wall.py` | D13 accepted |
| F14 | Final | `tools/models/pp_fjord_hero_wall.py` | D14 accepted |
| F15 | Final | `tools/models/pp_turf_house_b.py` | D15 accepted |
| F16 | Final | `tools/models/pp_turf_bothy.py` | D16 accepted |
| F17 | Final | `tools/models/pp_ferry_pier.py` | D17 accepted |
| Manifest | Coding after each accepted final | `trees.json`, `rocks.json`, or new `fjord.json`; [assets.md](../assets.md) | Final export |
| Kits | Coding | One `godot/kits/<id>.json` per kit when props exist | Meshes |
| Theme | Coding last among data wiring | later `godot/themes/fjord.json` | Meshes, engine slices |

D1–D4 may run in parallel: different scripts, and D1–D4 each author a
disjoint texture set. D5 waits on tar timber. D6 waits on fjord stone.
D7–D9 wait on spruce PNGs. D10–D14 wait on wet slate. D15–D17 wait on
architecture textures.

A final wave starts only after that same id’s draft is accepted. Final
waves may run in parallel when the script paths differ.

Engine slices named in [fjord-shelf.md](fjord-shelf.md) (fjord water
table, `fjord` horizon, `fjord_turf` ground) land before a strict
course pass. They are not mesh waves.

## Done criteria

- Every NEW mesh in [fjord-shelf.md](fjord-shelf.md) has an accepted
  final export, a measured manifest row, and a preview under
  `tools/models/previews/`
- Quay shade is `pp_spruce_2`; no willow and no pine identity
- Shared material PNGs exist and later meshes load them read-only
- Kits listed above exist under `godot/kits/` and use only existing ops
- Buried roots, skirts, foundations, pile toes, and doorway sub-stairs
  hold on a 35° slope preview
- Triangle budgets and heroic silhouettes meet
  [art-direction.md](../art-direction.md) and
  [blender-assets.md](../blender-assets.md)
- Alpine hut, willow, pine identity, beach hut, and sand stay off this
  kit
- `./x typecheck`, `./x lint`, crate tests for touched crates, and
  `./x smoke` clean after wiring
- After theme wiring: `PENGUIN_PASS_THEME=fjord ./x shots` and inspect
  `target/shots/verify/`

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[fjord-shelf.md](fjord-shelf.md), [course.md](../course.md),
[art-direction.md](../art-direction.md), or any other doc. It does not
register `fjord_shelf` in the picker.
