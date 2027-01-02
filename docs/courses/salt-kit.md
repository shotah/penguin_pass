# Salt Basin kit

> **Status:** Implemented and polished (`tools/models/pp_salt_crust.py`,
> `tools/models/pp_playa_cairn.py`, `tools/models/pp_salt_works.py`,
> `tools/models/pp_road_salt.py`,
> `godot/assets/penguin-pass/textures/stone_salt_crust.png`,
> `godot/assets/penguin-pass/textures/road_salt.png`,
> `godot/assets/penguin-pass/textures/road_salt_normal.png`,
> `godot/kits/playa_cairn.json`, `godot/kits/salt_works.json`, and
> `godot/themes/salt.json`).

Salt Basin rides the dedicated `salt` theme (`salt_playa` ground style with
`Field::set_playa_basin` dry-lake flattening and polygonal Voronoi crust shader),
reusing curated desert landmarks (`desert_watertower`, `desert_windmill`,
`abandoned_well`, `temple`, `ruin`, `cactus`) alongside the three Salt Basin
meshes (`pp_salt_crust`, `pp_playa_cairn`, `pp_salt_works`) and two new kits
(`playa_cairn`, `salt_works`). Theme auto-landmarks stay disabled in `salt.json`
so the pinned landmarks remain curated with zero stray arches or towers.

Binding course plan: [salt-basin.md](salt-basin.md). Binding mesh
pipeline: [blender-assets.md](../blender-assets.md),
[art-direction.md](../art-direction.md), [assets.md](../assets.md),
[world.md](../world.md), [contribute-models.md](../contribute-models.md).
Theme stem: [`desert.json`](../../godot/themes/desert.json). Kit
layouts: [`godot/kits/`](../../godot/kits/). Jungle kit structure
this file follows: [jungle-kit.md](jungle-kit.md).

This planning file does not add a generator, route JSON, theme, kit,
mesh, shader, or catalog row. It does not edit [salt-basin.md](salt-basin.md),
[course.md](../course.md), or any other doc.

## Worker rules

> The per-model worker splits in this plan are historical. Current practice
> allows a related family in one pass and shows the user a draft first
> ([`.cursor/rules/do-the-work.mdc`](../../.cursor/rules/do-the-work.mdc)).

Mesh authoring is Grok 5.

- One model or related family per pass; keep draft and final apart.
- Two workers never edit the same script path in the same wave.
- A later mesh worker may import helpers from an earlier sibling
  script read-only. It must not rewrite that sibling file.
- Draft then final: a draft pass exports a previewable glTF and
  turntable. A final pass starts only after that draft is accepted
  or rejected with notes. Final rebuilds the same id in place.
- Mesh workers do not edit manifests, kits, themes, or this file.
  Coding registers an accepted export after the final pass.
- Shared textures load read-only. The first accepted author of a new
  PNG writes it with `if not os.path.exists` (or temp + `os.replace`).
- Keep props outside the `7.5 m` rural corridor
  ([world.md](../world.md)).
- Follow [blender-assets.md](../blender-assets.md): Blender Z-up,
  `Z = 0.0` is the ground line, buried skirts, `origin_at_base: false`,
  `lift_m: 0.0`, smooth shading by default, linear `COLOR_0 >= 0.27`,
  albedo luminance `0.18..0.88`, material-named textures.

## v1 identity decision

v1 needs no new mesh. Salt identity reads from the playa kidney, pale
desert ground, distant mesas, and the pinned desert kits below.

A pale pan does not need a fourth identity mesh. The three optional
ids already cover the missing reads if shots fail:

| Read | Owner |
| --- | --- |
| Luminous polygonal floor | `pp_salt_crust` |
| Human-scale pan beat | `pp_playa_cairn` |
| Harvest architecture off the town kits | `pp_salt_works` |

Leave salt piles, harvest rakes, and extra survey stakes as parts of
those three meshes. Do not mint `pp_salt_pile`, `pp_salt_rock`, or a
pale-rock scatter family. Desert sandstone and granite stay on the
mesa shoulders. Crust patches carry the salt-floor read. A later
`salt` theme or pale ground layer is a theme/engine question in
[salt-basin.md](salt-basin.md), not a new mesh id.

## Reuse: desert kits and meshes Salt Basin pins

v1 pins these kit ids from [salt-basin.md](salt-basin.md). Theme
auto-landmarks stay off because the pack authors its own pins.

### Pinned kits

| Kit id | File | Role on Salt Basin | Meshes the kit places |
| --- | --- | --- | --- |
| `desert_watertower` | [`desert_watertower.json`](../../godot/kits/desert_watertower.json) | Act 1 weenie at `180.0 m` | `pp_desert_watertower`, `pp_rock_block_a_sandstone`, `pp_rock_cluster_sandstone`, `pp_rock_slab_sandstone`, `pp_desert_sage`; `connect_road`, `fence_run` (`pp_fence`, `pp_fence_post`) |
| `cactus` | [`cactus.json`](../../godot/kits/cactus.json) | Pan beats at `1 200.0`, `5 500.0`, `12 500.0`, `17 600.0 m` | `pp_saguaro_1`, `pp_saguaro_2`, `pp_desert_sage`, `pp_rock_block_a_sandstone` |
| `cactus_b` | alias of `cactus` | Pan beats at `2 400.0`, `7 400.0`, `13 600.0`, `18 400.0 m` | same as `cactus` |
| `desert_windmill` | [`desert_windmill.json`](../../godot/kits/desert_windmill.json) | Act 2 east-shore hero at `5 000.0 m` | `pp_windmill_pump`, `pp_rock_block_b_sandstone`, `pp_desert_sage`, `pp_dead_bush_desert_1`; `fence_run` |
| `wreck` | [`wreck.json`](../../godot/kits/wreck.json) | Act 3 north-shore hero at `9 800.0 m` | `pp_rock_block_b_sandstone`, `pp_rock_cluster_sandstone` |
| `abandoned_well` | [`abandoned_well.json`](../../godot/kits/abandoned_well.json) | Act 3 pan-side beat at `10 900.0 m` | `pp_abandoned_well`, `pp_rock_block_a_sandstone`, `pp_dead_bush_desert_1`, `pp_dead_bush_desert_2` |
| `temple` | [`temple.json`](../../godot/kits/temple.json) | Distant vista at `11 800.0 m` | `pp_rock_crag_sandstone`, `pp_rock_slab_sandstone`, `pp_desert_arch`; `stone_wall_run` (`pp_stone_wall`) |
| `ruin` | [`ruin.json`](../../godot/kits/ruin.json) | Act 4 crest hero at `15 080.0 m` | `pp_rock_crag_sandstone`, `pp_cliff_sandstone_a`, `pp_rock_slab_sandstone`, `pp_stone_wall` |

### Pinned and scatter meshes (measured)

Heights and footprints below are the shipped manifest records. Buried
depth is `aabb_min_m` Y.

| Mesh id | Family | Kind | Height (m) | Footprint radius (m) | Buried (m) | Tris | Salt Basin use |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `pp_desert_watertower` | `redrock.json` | `building` | `14.3` | `4.362` | `-1.8` | `3884` | Act 1 kit hero |
| `pp_windmill_pump` | `redrock.json` | `prop` | `13.09` | `2.42` | `-1.6` | `2708` | Act 2 kit hero |
| `pp_abandoned_well` | `lonely_road.json` | `village_prop` | `4.727` | `1.879` | `-1.2` | `4942` | Act 3 kit beat |
| `pp_desert_arch` | `rocks.json` | `rock` | `11.0` | `7.195` | `-1.5` | `486` | `temple` vista |
| `pp_cliff_sandstone_a` | `rocks.json` | `rock` | `14.7` | `5.402` | `-5.5` | `632` | `ruin` kit; theme cliff scatter |
| `pp_stone_wall` | `alpine.json` | `village_prop` | `2.5` | `3.029` | `-1.2` | `372` | `temple` walls; `ruin` accent |
| `pp_saguaro_1` | `undergrowth.json` | `cactus` | `4.8` | `1.433` | `0.0` | `384` | `cactus` kit; theme scatter |
| `pp_saguaro_2` | `undergrowth.json` | `cactus` | `3.401` | `1.337` | `0.0` | `384` | `cactus` kit; theme scatter |
| `pp_desert_sage` | `undergrowth.json` | `bush` | `1.274` | `0.715` | `-0.45` | `1392` | kit filler; theme scatter |
| `pp_dead_tree_desert_1` | `trees.json` | `tree_dead` | `7.378` | `2.947` | `-1.9` | `1536` | theme scatter |
| `pp_dead_tree_desert_2` | `trees.json` | `tree_dead` | `6.119` | `2.78` | `-1.8` | `1270` | theme scatter |
| `pp_dead_bush_desert_1` | `undergrowth.json` | `bush` | `1.552` | `1.009` | `-0.45` | `1748` | windmill / well kits; theme scatter |
| `pp_dead_bush_desert_2` | `undergrowth.json` | `bush` | `1.427` | `1.11` | `-0.45` | `1138` | well kit; theme scatter |
| `pp_rock_crag_sandstone` | `rocks.json` | `rock` | `4.1` | `1.553` | `-1.60` | `262` | temple / ruin; theme scatter |
| `pp_rock_slab_sandstone` | `rocks.json` | `rock` | `2.78` | `1.828` | `-1.60` | `386` | watertower / temple / ruin; theme scatter |
| `pp_rock_crag_granite` | `rocks.json` | `rock` | `4.1` | `1.553` | `-1.60` | `262` | theme scatter |
| `pp_rock_slab_granite` | `rocks.json` | `rock` | `2.78` | `1.828` | `-1.60` | `386` | theme scatter |
| `pp_rock_block_a_sandstone` | `rocks.json` | `rock` | `3.05` | `1.166` | `-1.60` | `298` | cactus / watertower / well kits; theme scatter |
| `pp_rock_block_b_sandstone` | `rocks.json` | `rock` | `2.88` | `1.492` | `-1.60` | `342` | windmill / wreck kits; theme scatter |
| `pp_rock_cluster_sandstone` | `rocks.json` | `rock` | `2.72` | `1.221` | `-1.60` | `450` | watertower / wreck kits; theme scatter |
| `pp_rock_block_a_granite` | `rocks.json` | `rock` | `3.05` | `1.166` | `-1.60` | `298` | theme scatter |
| `pp_rock_cluster_granite` | `rocks.json` | `rock` | `2.72` | `1.221` | `-1.60` | `450` | theme scatter |
| `pp_rock_cobble_sandstone` | `rocks.json` | `rock` | `0.92` | `0.491` | `-0.50` | `258` | theme scatter |
| `pp_rock_cobble_granite` | `rocks.json` | `rock` | `0.92` | `0.491` | `-0.50` | `258` | theme scatter |
| `pp_fence` | `alpine.json` | `fence` | `1.92` | `2.081` | `-0.8` | `316` | watertower / windmill `fence_run` |
| `pp_fence_post` | `alpine.json` | `fence` | `2.02` | `0.134` | `-0.8` | `78` | same `fence_run` |

Theme scatter densities, altitudes, and road bands stay as
[`desert.json`](../../godot/themes/desert.json) ships them. Zone
`scatter_density` on the crust already drops so the salt floor stays
luminous ([salt-basin.md](salt-basin.md)).

### Desert kits this pack leaves unused

| Kit id | Why unused |
| --- | --- |
| `lookout_tower` | Redrock mesa lookout; Salt Basin crest payoff is `ruin` |
| `sandstone_arch` | Redrock ride-under arch |
| `oasis_palms` | Oasis language; the lake is dry |
| `adobe_row` / `adobe_square` | Desert town kits |
| `mission_church` | Desert town kit |
| `arch` | Theme auto row; pack does not pin it |
| `tower` | Theme auto row (`pp_cliff_granite_*`); pack does not pin it |
| `abandoned_shed` | Lonely Road prairie shed; salt harvest uses optional `pp_salt_works` later |

## Optional later meshes

Author these only if `./x course-shots salt_basin`
(or desert-theme ride shots on the baked loop) show the pan still
reads as tan sand. v1 does not depend on them.

Craft floors from [blender-assets.md](../blender-assets.md): rocks
`300–800` tris; small roadside props `300–1 200`; architecture
`2 000–8 000`. Salt crust is a ground plate, so its triangle band
sits with rocks. Cairn sits with small roadside props. Salt works
sits with architecture.

Draft palette for the optional meshes (desert day table in
[art-direction.md](../art-direction.md) stays binding for sky, mesa,
and road). Hex values are planning targets:

| Role | Hex | Use |
| --- | --- | --- |
| Salt plate sunlit | `#E8E2D4` | Crust tops, cairn dusting, harvest pile |
| Salt plate shade | `#C9C2B2` | Crack seams, plate undersides |
| Brine stain | `#B7A48A` | Plate edges, shed splash zone |
| Weathered harvest timber | `#8C6A4A` | Shed boards, lip, stairs |
| Mesa sandstone (reuse) | `#D4965C` | Cairn stones under salt dust |

Keep linear `COLOR_0 >= 0.27`. Pale salt still needs a readable
shade step so plates do not blow out to paper white.

### `pp_salt_crust`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_salt_crust.py` |
| Family | [`rocks.json`](../../godot/assets/manifests/rocks.json) |
| Kind | `rock` |
| Height | `0.08 m` above `Z = 0.0` (hard cap `0.10 m`) |
| Footprint | `6.40 m` radius; plate field about `12.8 m` across |
| Buried depth | `-0.18 m` closed skirt |
| Tris | `480–760` |
| Silhouette | Low cracked pan tile. From the saddle it reads as a pale polygon field, not a boulder and not a raised pad. |
| Textures | Authors `stone_salt_crust.png`. Optional reuse of `rock_sandstone.png` only on the buried skirt underside via `COLOR_0`. |
| Scatter / kit use | Later desert or salt scatter row, `kind: rock`, `min_road_m: 8.0`, `max_road_m: 90.0`, `max_slope: 0.18`, `tilt_to_slope: false`, `scale: [0.85, 1.25]`. Never a kit pin on the asphalt. Never inside the `7.5 m` corridor. |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

Parts list:

1. **Polygonal plates.** `11–16` unequal salt plates, each `1.4–3.2 m`
   across, `0.04–0.07 m` thick above `Z = 0.0`. Plates sit in one
   field with `0.03–0.08 m` gaps. No two plates share the same
   outline. Tops stay within `0.02 m` of each other so the patch
   reads as one crust, not a rock pile.
2. **Crack seams.** Recessed seams `0.012–0.022 m` deep and
   `0.04–0.09 m` wide between plates. Seam floors use salt-shade
   `#C9C2B2`. Seams are geometry, not a dark texture stamp.
3. **Low relief.** Combined above-ground height `<= 0.08 m` so a
   stray instance cannot lift the road ribbon or hide the charcoal
   deck. No plate lip, berm, or curb.
4. **Buried skirt.** Continuous closed skirt from `Z = 0.0` to
   `-0.18 m`, slightly wider than the plate field, with a closed
   bottom cap. Skirt keeps the patch seated on pan swells.
5. **Edge fade.** Outer plates taper `0.01–0.02 m` so the patch
   meets desert sand without a hard disc.

Smooth-shade plate tops. Keep selective sharp creases on plate
rims (`~40–55°`). Zero alpha cards.

### `pp_playa_cairn`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_playa_cairn.py` |
| Family | [`rocks.json`](../../godot/assets/manifests/rocks.json) |
| Kind | `rock` |
| Height | `1.65 m` above `Z = 0.0` (band `1.55–1.75 m`) |
| Footprint | `0.72 m` radius |
| Buried depth | `-0.80 m` |
| Tris | `520–780` |
| Silhouette | Tapered stacked-stone survey cairn. Reads as a vertical tick on the empty pan at `80–180 m`. Shorter than a saguaro, taller than sage. |
| Textures | Reuse `rock_sandstone.png` on stones. Reuse `stone_salt_crust.png` as a dusting overlay via `COLOR_0` after the crust final pass. |
| Scatter / kit use | Optional later kit `playa_cairn` (`roadside`, `footprint_m: 8.0`, `road_m: 16.0`) as a pan beat. Sparse scatter allowed at `density_per_ha: 1.4`, `min_road_m: 12.0`. Do not replace the Act 1 watertower or Act 2 windmill. |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

Parts list:

1. **Stacked stones.** `7–9` unequal sandstone stones, largest at
   the base (`0.55–0.70 m` wide), smallest at the cap
   (`0.18–0.28 m`). Each stone is a fractured hull with cleavage
   planes, not an icosphere. Overlap `0.04–0.08 m` so no sky gap
   shows through the stack.
2. **Buried base.** The lowest stone and a closed rubble collar
   continue to `-0.80 m`. Collar radius `0.78–0.90 m`. Closed
   bottom cap. Continuous stone UVs below `Z = 0.0`.
3. **Salt dusting.** Thin salt wash on upward faces only, stronger
   on the cap. Shade faces stay sandstone.
4. **Cap stone.** One flatter cap, slightly proud, so the cairn
   reads as a survey mark rather than a random pile.

No timber pole, flag, or paint band. The cairn stays a stone stack.

### `pp_salt_works`

| Field | Spec |
| --- | --- |
| Script | `tools/models/pp_salt_works.py` |
| Family | [`redrock.json`](../../godot/assets/manifests/redrock.json) |
| Kind | `building` |
| Height | `5.40 m` to the ridge (band `5.20–5.60 m`) |
| Footprint | `5.80 m` radius; shed body about `7.20 m × 5.40 m` plus lip |
| Buried depth | `-1.40 m` foundation |
| Tris | `2 800–4 200` |
| Silhouette | Low weathered harvest shed with a side loading lip and a pale salt heap. Reads as pan industry, not adobe town and not a Lonely Road barn. |
| Textures | Reuse `mat_desert_wood.png`, `mat_abandoned_wood.png`, `mat_abandoned_roof.png`, `mat_desert_sandstone.png`, `mat_forged_iron.png`. Reuse `stone_salt_crust.png` on the harvest pile and splash zone. |
| Scatter / kit use | Optional later kit `salt_works` (`roadside`, `footprint_m: 16.0`, `road_m: 22.0`). Keep it off `adobe_row`, `adobe_square`, and `mission_church`. One pin on the east or north pan shore if shots need a harvest beat. Not a v1 pin. |
| Manifest flags | `origin_at_base: false`, `lift_m: 0.0` |

Parts list:

1. **Shed.** Single-storey timber shed, wall height `3.20 m`, ridge
   `5.40 m`. Real roof thickness `0.12–0.16 m`, open eave
   overhang `0.35–0.45 m`, one sliding door `2.20 m` wide by
   `2.40 m` tall facing local `-Z` (glTF `-Z` after export).
   Recessed door, two small shuttered openings, no glass cards.
2. **Loading lip.** Raised timber lip on the door side, deck
   `0.85 m` above `Z = 0.0`, depth `1.40 m`, width matching the
   door plus `0.40 m` cheeks. Lip underside stays open. A salt
   heap `0.55–0.75 m` tall sits beside the lip, inside the
   footprint, using crust texture.
3. **Weathered timber.** Boards, posts, lip deck, and stair
   stringers use weathered desert / abandoned wood. Sun-bleach
   and brine splash live in `COLOR_0`, not a second wood PNG.
   Iron straps and door hardware reuse `mat_forged_iron.png`.
4. **Sub-stairs.** Exterior door and loading lip both continue
   down below `Z = 0.0` to the `-1.40 m` foundation as solid
   closed sub-stairs: risers `0.18–0.22 m`, treads `0.28–0.34 m`,
   cheek walls to the same buried plane. On flat pan ground the
   terrain buries the sub-stairs. On a swell the steps meet the
   slope.
5. **Foundation.** Battered timber-and-sandstone plinth from
   `Z = 0.0` to `-1.40 m`, closed bottom, continuous UVs.
6. **Roof.** Weathered shake or boarded roof via
   `mat_abandoned_roof.png`. No terracotta town tile.

Front faces local `-Z`. Preview on a `35°` test slope with the
door downhill ([blender-assets.md](../blender-assets.md)).

## Shared textures

Check [`godot/assets/penguin-pass/textures/`](../../godot/assets/penguin-pass/textures/)
before writing a new PNG. Name new files after the material.

| File | Status | Used by |
| --- | --- | --- |
| `rock_sandstone.png` | reuse | Cairn stones; crust skirt underside if needed |
| `mat_desert_sandstone.png` | reuse | Salt-works plinth |
| `mat_desert_wood.png` | reuse | Salt-works posts and lip |
| `mat_abandoned_wood.png` | reuse | Weathered shed boards |
| `mat_abandoned_roof.png` | reuse | Salt-works roof |
| `mat_forged_iron.png` | reuse | Shed straps and door hardware |
| `stone_salt_crust.png` | new, `512×512` seamless matte | Authored on the `pp_salt_crust` final pass. Cairn dusting and salt-works pile load it read-only. |

`stone_salt_crust.png` is a pale polygonal salt plate with broad
value steps, readable crack joints, and no photo-scan grit. Albedo
luminance stays inside `0.18..0.88`. Do not mint `pp_salt_crust.png`,
`cairn_stone.png`, or `salt_works_wood.png`.

Existing desert kit textures (`desert_watertower_*.png`,
`windmill_pump_*.png`, `deadwood_desert.png`, cactus materials)
stay on the reused meshes. Optional salt meshes do not rewrite them.

## Optional later kits

Wire these only after the matching mesh final pass is accepted.
Existing kit ops only. No new kit op.

| Kit id | Layout | footprint_m | road_m | Props |
| --- | --- | ---: | ---: | --- |
| `playa_cairn` | roadside | `8.0` | `16.0` | `pp_playa_cairn`; reuse `pp_rock_cobble_sandstone`, `pp_desert_sage` |
| `salt_works` | roadside | `16.0` | `22.0` | `pp_salt_works`; reuse `pp_rock_block_a_sandstone`, `pp_dead_bush_desert_1`; optional `connect_road` spur `3.6 m` wide |

`pp_salt_crust` stays scatter. It does not get a kit id.

If a later pack revision pins these kits, keep one hero per act and
leave `adobe_*`, `mission_church`, `oasis_palms`, `sandstone_arch`,
and `lookout_tower` off Salt Basin.

## Draft then Final waves

Each cell is one worker, one mesh id, one pass. Parallel rows use
different script paths. A final wave starts only after that id's
draft is accepted or returned with notes.

| Wave | Pass | Worker | Exclusive writable | Depends on |
| --- | --- | --- | --- | --- |
| D1 | Draft | Grok 5 | `tools/models/pp_salt_crust.py` (authors draft `stone_salt_crust.png`) | Shots show the pan cannot read as salt |
| F1 | Final | Grok 5 | `tools/models/pp_salt_crust.py` | D1 accepted or noted |
| D2 | Draft | Grok 5 | `tools/models/pp_playa_cairn.py` | F1 (`stone_salt_crust.png` on disk) |
| F2 | Final | Grok 5 | `tools/models/pp_playa_cairn.py` | D2 accepted or noted |
| D3 | Draft | Grok 5 | `tools/models/pp_salt_works.py` | F1 |
| F3 | Final | Grok 5 | `tools/models/pp_salt_works.py` | D3 accepted or noted |

D2 and D3 may run in parallel after F1. F2 and F3 may run in
parallel after their own drafts. Do not start D2 or D3 before F1,
because both reuse `stone_salt_crust.png`.

After each final pass:

| Step | Worker | Exclusive writable |
| --- | --- | --- |
| Preview inspect | Grok 5 | `tools/models/previews/` for that id only |
| Manifest row | Coding | matching family file under `godot/assets/manifests/`; [assets.md](../assets.md) credit row |
| Kit JSON | Coding | `godot/kits/playa_cairn.json` or `godot/kits/salt_works.json` when that mesh exists |
| Scatter / pin | Coding | theme scatter row for `pp_salt_crust`; optional pack pin only after a later [salt-basin.md](salt-basin.md) revision |
| Shots | Coding runs; Grok 5 inspects | `./x shots` and `./x course-shots salt_basin` |

Skip every wave in this table when v1 desert shots already read as
salt.

## Done criteria

Planning for this file is done when the reuse table, the three
optional specs, the shared-texture list, and the draft/final waves
are written. Implementation stays later.

v1 kit done (no new mesh):

- Salt Basin pins only the desert kits in the reuse table.
- Scatter stays on [`desert.json`](../../godot/themes/desert.json).
- Course shots exist for the baked loop, or the course is still
  unimplemented and this kit plan remains the contract.
- No `pp_salt_*` or `pp_playa_cairn` row is required for v1.

Optional mesh done, only if shots asked for them:

- `pp_salt_crust` final: height `<= 0.10 m`, buried `-0.18 m`,
  polygonal plates and crack seams, does not lift the road,
  `stone_salt_crust.png` accepted.
- `pp_playa_cairn` final: stacked stones, buried base `-0.80 m`,
  height `1.55–1.75 m`.
- `pp_salt_works` final: shed, loading lip, weathered timber,
  sub-stairs to `-1.40 m`.
- Manifest rows, `LICENSE.txt`, `SOURCE.md`, and
  [assets.md](../assets.md) updated in the coding slice.
- Preview turntables inspected. `./x shots` inspected under
  `target/shots/verify/`.
- `./x typecheck`, `./x lint`, and crate tests for touched crates
  clean.

Verify commands after a later mesh or kit slice:

```bash
./x typecheck
./x lint
CRATE=pp-place ./x test
CRATE=pp-godot ./x test
./x smoke
```

After look changes:

```bash
./x shots
./x course-shots salt_basin
```

## Out of scope

Do not implement. This planning file does not author meshes, kits,
manifests, or theme JSON. It does not register `salt_basin`. It does
not add a fourth identity mesh. It does not change
[salt-basin.md](salt-basin.md) pins.
