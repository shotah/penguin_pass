# Penguin Pass original meshes

- Author: Penguin Pass (generated assets)
- Licence: CC0 1.0 Universal, https://creativecommons.org/publicdomain/zero/1.0/
- The pack's own notice is `LICENSE.txt` in this directory.
- Generated: 2026-11-29

## `pp_pine_1` .. `pp_pine_8` (8 alpine conifers)

`tools/models/pp_pines.py` (Blender 5.3, regenerated 2026-12-03) builds eight
stylized alpine conifers with **solid matte scalloped tier foliage** (no alpha
cutout) and deep buried root buttresses so trunks never float on 35° slopes:
`pp_pine_1` compact 9.1 m (root −2.2 m), `pp_pine_2` 8.2 m (−2.2 m), `pp_pine_3`
8.8 m (−2.2 m), `pp_pine_4` hero 10.9 m (−2.6 m), `pp_pine_5` wind-swept 7.1 m
(−1.8 m), `pp_pine_6` timberline flag pine 10.9 m (−2.3 m), `pp_pine_7` golden
alpine larch 11.7 m (−2.3 m), `pp_pine_8` twin-trunk mountain fir 14.4 m
(−2.6 m), 396–1,156 triangles each (`origin_at_base: false`, `lift_m: 0.0`):

- `textures/pine_bark.png` (512×512 seamless furrowed reddish-cinnamon bark).
- `textures/pine_foliage.png` (512×512 matte pine foliage — exported OPAQUE).

Both textures are self-contained procedural CC0 images. Trunks and tier stacks
use opaque single-sided `Bark_Pine` and `Leaves_Pine` with per-vertex `COLOR_0`
inner-crown AO. Scattered on `alpine.json` (with `pp_broadleaf_1`–`pp_broadleaf_5`).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pines.py" -- --export
```

Previews: `tools/models/previews/pp_pines_lineup.png`,
`tools/models/previews/pp_pines_detail.png`, and
`tools/models/previews/pp_pines_roots.png`.

## `pp_rock_*` (6 shapes × granite, sandstone, basalt)

`tools/models/pp_rocks.py` (Blender 5.3, regenerated 2026-12-03) builds six
angular fracture-plane rock archetypes (`block_a`, `block_b`, `crag`, `slab`,
`cluster`, `cobble`) and exports each in three biome textures (18 glTFs total,
258–450 triangles with buried bedrock skirts: cobbles to −0.5 m, rocks to
−1.6 m, cliffs to −5.5 m; manifest `origin_at_base: false`, `lift_m: 0.0`):

- `textures/rock_granite.png` (512×512 seamless alpine granite with mineral flecks and soft lichen).
- `textures/rock_sandstone.png` (512×512 seamless desert strata, mapped horizontally by world Z).
- `textures/rock_basalt.png` (512×512 seamless dark volcanic slate/charcoal with soft vesicles).

All three textures are self-contained procedural CC0 images (no dependency on
Quaternius `Rocks_Diffuse.png`). Vertex colours (`COLOR_0`) carry biome-aware
base AO and subtle chamfer ridge highlights. Scattered in three tiers (outcrops,
boulders/clusters, cobbles) on alpine and desert.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_rocks.py"
```

Previews: `tools/models/previews/pp_rocks_shapes.png` and
`tools/models/previews/pp_rocks_matrix.png`.

## Foliage (`pp_grass_1` .. `pp_grass_2`, `pp_broadleaf_1` .. `pp_broadleaf_5`)

`tools/models/pp_foliage.py` (Blender 5.3, regenerated 2026-12-03) authors low
meadow grass tufts (`54–72` triangles, ground origin) and five higher-detail
alpine broadleaf roadside trees (`pp_broadleaf_1`: 2,334 triangles, 11 sculpted
`subdivisions=2` leaf cushions, 10-sided fluted trunk + 5 root buttresses buried
to −2.0 m; `pp_broadleaf_2`: 2,748 triangles, 13 cushions, 12-sided fluted trunk
+ 6 root buttresses buried to −2.4 m; `pp_broadleaf_3`: silver birch clump,
2,940 triangles, `Bark_Birch` + chartreuse cushions, roots −2.1 m;
`pp_broadleaf_4`: autumn maple, 2,844 triangles, `Foliage_Autumn`, roots
−2.2 m; `pp_broadleaf_5`: spreading oak, 3,304 triangles, roots −2.5 m;
`origin_at_base: false`, `lift_m: 0.0`):

- `textures/foliage_broadleaf.png` (512×512 summer broadleaf cushions).
- `textures/foliage_birch_bark.png` (512×512 pale lenticel-banded birch bark).
- `textures/foliage_autumn.png` (512×512 gold-ochre autumn foliage).

`alpine.json` and `farmland.json` scatter grass, broadleafs, and pines.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_foliage.py"
```

## Jungle trees (`pp_jungle_1` .. `pp_jungle_4`)

`tools/models/pp_jungle.py` (Blender 5.3) authors four tropical hero trees for
jungle or warm-coast themes (`kind: tree_jungle` in `godot/assets/manifests/trees.json`):
`pp_jungle_1` emergent buttressed kapok (polished 2026-12-20: smooth-shaded with
selective sharp plank-buttress spines, 3,508 triangles, 20.981 m above ground,
buried roots −2.80 m, footprint radius 10.651 m, unified multi-tier sculpted
18–26-seg rainforest umbrella canopy masses, bold tapering 0.16–0.24 m
tangential trunk-wrapping woody lianas, all branch tips tucked inside foliage),
`pp_jungle_2` curved coconut palm (revised 2026-12-20: smooth-shaded with
selective outer-margin leaf creases, 3,508 triangles, 10.856 m above ground,
buried swollen root bulb −2.20 m, total AABB height 13.056 m, footprint radius
6.144 m, 14 sculpted horizontal leaf-scar rings along S-curved trunk, 6 smooth
ovoid coconuts, 15 gracefully arched V-folded fronds calibrated to `#6BA346`
sunlit emerald),
`pp_jungle_3` strangler fig / banyan (revised 2026-12-20: smooth-shaded with
selective buried bottom-cap creases, 3,472 triangles, 10.621 m above ground,
buried central strangler lattice and 8 descending aerial prop roots to −2.80 m
with smooth inward taper below Z = 0, total AABB height 13.421 m, footprint
radius 6.631 m, 5 gnarled Catmull-Rom primary boughs and 7 visible secondary
limbs beneath 10 varied multi-scale smooth organic canopy masses),
`pp_jungle_4` banana-palmetto understory (revised 2026-12-20: smooth-shaded
with selective sharp central midrib, underside keel, outer leaf-margin, and
buried bottom-cap creases, 3,552 triangles, 5.729 m above ground, buried roots
−1.80 m, total AABB height 7.529 m, footprint radius 4.079 m, 4 splayed
herbaceous pseudostems including an offset low basal sucker stem with clasping
green leaf-sheath crown collars, 2 furled central cigar shoots, and 20 broad
arching emerald banana-palmetto blades calibrated to the kapok/palm/fig
palette);
all `origin_at_base: false`, `lift_m: 0.0`.

- `textures/jungle_bark.png` (512×512 matte mossy warm grey-brown tropical bark).
- `textures/jungle_foliage.png` (512×512 matte sunlit tropical emerald `#6BA346` / jade canopy foliage).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle.py"
```

Previews: `tools/models/previews/pp_jungle_lineup.png`,
`tools/models/previews/pp_jungle_detail.png`,
`tools/models/previews/pp_jungle_roots.png`,
`tools/models/previews/pp_jungle_1_turntable.png`,
`tools/models/previews/pp_jungle_1_closeup.png`,
`tools/models/previews/pp_jungle_2_turntable.png`,
`tools/models/previews/pp_jungle_2_closeup.png`,
`tools/models/previews/pp_jungle_3_turntable.png`,
`tools/models/previews/pp_jungle_3_closeup.png`,
`tools/models/previews/pp_jungle_4_turntable.png`, and
`tools/models/previews/pp_jungle_4_closeup.png`.

## Jungle dock tree (`pp_jungle_dock_1`)

`tools/models/pp_jungle_dock.py` (Blender 5.3, 2026-12-20, CC0 1.0) authors one
smooth-shaded tropical riverbank mangrove (`pp_jungle_dock_1`: 3,510 triangles,
10.747 m above ground, arching stilt-root cage, forked knee-braces, central
taproot core, and outer aerial drop-roots buried to −2.60 m, `origin_at_base:
false`, `lift_m: 0.0`, AABB `10.501 × 13.347 × 7.582 m`, footprint radius
`5.629 m`), reusing `textures/jungle_bark.png` and `textures/jungle_foliage.png`
read-only.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_dock.py"
```

Preview: `tools/models/previews/pp_jungle_dock_1.png`.

## Giant redwoods (pp_redwood_1 .. pp_redwood_8)

`tools/models/pp_redwoods.py` (Blender 5.3, 2026-12-13) builds eight stylized
solid-mesh coastal giant redwoods with deeply fluted buttress trunks, bare
cathedral lower boles, and opaque layered high-canopy bough shelves (no alpha
cutout), all `kind: tree_redwood`, `origin_at_base: false`, `lift_m: 0.0`:

- `pp_redwood_1` Cathedral Spire Giant — 3,020 triangles, 37.0 m above ground,
  roots buried to −3.6 m (40.6 m AABB height).
- `pp_redwood_2` Heroic Monarch Giant — 3,265 triangles, 43.0 m above ground,
  roots buried to −4.0 m (47.0 m AABB height).
- `pp_redwood_3` Lightning-Crowned Ancient — 2,504 triangles, 33.0 m above
  ground, roots buried to −3.6 m (36.6 m AABB height).
- `pp_redwood_4` Twin-Trunk Cathedral Giant — 3,488 triangles, 30.0 m above
  ground, fused twin boles, roots buried to −3.4 m (33.4 m AABB height).
- `pp_redwood_5` Coastal Windswept Banner Giant — 1,971 triangles, 34.0 m above
  ground, roots buried to −3.6 m (37.6 m AABB height).
- `pp_redwood_6` Old-Growth Burl & Broad-Crown Titan — 3,052 triangles, 39.0 m
  above ground, roots buried to −4.0 m (43.0 m AABB height).
- `pp_redwood_7` Candelabra Forked Giant — 3,233 triangles, 35.0 m above
  ground, roots buried to −3.8 m (38.824 m AABB height).
- `pp_redwood_8` Standing Dead Ancient Redwood Snag — 2,319 triangles, 29.0 m
  above ground, zero foliage, roots buried to −3.6 m (32.6 m AABB height);
  surface `Bark_Redwood_Dead` uses `redwood_dead_bark.png`.

Shared 512×512 seamless matte OPAQUE textures:

- `textures/redwood_bark.png` (furrowed cinnamon-red sequoia bark).
- `textures/redwood_foliage.png` (dense evergreen high-canopy cushions).
- `textures/redwood_dead_bark.png` (weathered gray snag bark for `pp_redwood_8`).

Surfaces `Bark_Redwood`, `Leaves_Redwood`, and `Bark_Redwood_Dead` carry
per-vertex `COLOR_0` AO.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_redwoods.py" -- --export
```

Previews: `tools/models/previews/pp_redwoods_lineup.png`,
`tools/models/previews/pp_redwoods_detail.png`,
`tools/models/previews/pp_redwoods_roots.png`, plus the four new variants in
`tools/models/previews/pp_redwoods_new_lineup.png`,
`pp_redwoods_new_detail.png`, and `pp_redwoods_new_roots.png`.

## Undergrowth (`pp_shrub_*`, `pp_fern`, `pp_flowers_*`, `pp_desert_sage`)

`tools/models/pp_undergrowth.py` (Blender 5.3, regenerated 2026-12-03) builds
higher-detail sculpted alpine shrubs (`pp_shrub_alpine_a`: 1,308 tris,
`pp_shrub_alpine_b`: 1,316 tris, `pp_shrub_flowering`: 1,492 tris with 19
5-petal blossoms) and `pp_desert_sage` (1,392 tris with gnarled branching
rootstock), all four carrying solid buried root-skirts to −0.45 m
(`origin_at_base: false`, `lift_m: 0.0`), plus ferns and wildflower patches
(`216–272` tris, ground origin). Alpine scatters shrubs, ferns, grass, and
flowers; desert scatters `pp_desert_sage` as low scrub.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_undergrowth.py"
```

## Deadwood (`pp_dead_tree_*`, `pp_dead_bush_*`)

`tools/models/pp_deadwood.py` (Blender 5.3, 2026-12-04) authors four standing
dead trees (`kind: tree_dead`, `origin_at_base: false`, `lift_m: 0.0`, solid
fluted trunks and buried root buttresses to `-1.80`..`-2.40 m`, `1,270`–`1,804`
triangles) and three dead woody shrubs (`kind: bush`, same manifest flags,
pure three-generation branching skeletons with buried rootstocks to `-0.45 m`,
zero alpha cards, `1,138`–`1,748` triangles):

- `pp_dead_tree_alpine_1` — wind-sculpted timberline bristlecone / krummholz snag
  (6.9 m above ground, root −2.10 m, 1,738 tris).
- `pp_dead_tree_alpine_2` — tall lightning-split standing alpine pine snag (9.7 m,
  root −2.40 m, 1,804 tris).
- `pp_dead_tree_desert_1` — sun-bleached gnarled desert juniper / ironwood snag
  (5.5 m, root −1.90 m, 1,536 tris).
- `pp_dead_tree_desert_2` — leaning weathered canyon snag with fractured companion
  stump (4.3 m, root −1.80 m, 1,270 tris).
- `pp_dead_bush_desert_1` — arid desert tumbleweed / dry bramble tangle (1.10 m,
  root −0.45 m, 1,748 tris).
- `pp_dead_bush_desert_2` — sprawling sun-bleached desert creosote / dry sage
  skeleton (0.98 m, root −0.45 m, 1,138 tris).
- `pp_dead_bush_alpine` — wind-blasted silver-grey mountain-top krummholz dead
  shrub (0.99 m, root −0.45 m, 1,160 tris).

- `textures/deadwood_alpine.png` (512×512 seamless weathered silver-grey mountain
  timberline bark and pale heartwood grain).
- `textures/deadwood_desert.png` (512×512 seamless sun-bleached warm bone-ochre /
  canyon-taupe cracked juniper and arid driftwood).

Both textures are self-contained procedural CC0 images. Scattered on `desert.json`
(desert dead trees and dry scrub), `alpine.json` (high mountain-top / timberline
dead trees and dead shrubs plus sparse forest snags), and `farmland.json` (sparse
weathered field-edge snags and dry roadside scrub).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_deadwood.py"
```

Previews: `tools/models/previews/pp_deadwood_lineup.png`,
`tools/models/previews/pp_deadwood_detail.png`, and
`tools/models/previews/pp_deadwood_roots.png`.

## Cliff outcrops (`pp_cliff_granite_a`, `pp_cliff_granite_b`, `pp_cliff_granite_c`, `pp_cliff_sandstone_a`)

Exported from `tools/models/pp_rocks.py` as large buttress shapes
(−5.5 m buried skirts). `pp_cliff_granite_c` is a granite clone of
`pp_cliff_granite_b` with a split-crown silhouette. Alpine and desert
themes place the original outcrops on sparse high-slope cliff scatter
layers.

## Desert flora (`pp_saguaro_1`, `pp_saguaro_2`, `pp_desert_arch`)

`tools/models/pp_desert_flora.py` (Blender 5.3, 2026-12-03) authors faceted
saguaro cacti (`pp_saguaro_1`, `pp_saguaro_2`, `kind: cactus`, ground origin)
and a stratified sandstone desert arch (`pp_desert_arch`, buried rock feet to
−1.5 m). Desert scatter uses the saguaros instead of Quaternius dead trees;
landmark builders use the arch on desert `"arch"` sites.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_desert_flora.py"
```

## `pp_viaduct`

`tools/models/pp_viaduct.py` — tall stone viaduct landmark segment (~2,414
triangles, 27 m tall). Authored for future course placement; registered in
`godot/assets/manifests/road.json` as `kind: bridge`.

## `pp_mount_penguin`

`tools/models/pp_mount_penguin.py` (Blender 5.3, 2026-12-18, CC0 1.0) —
19,740 triangles, +226 m crown, −100 m buried apron. A shaded hollow and
snow-covered overhang in the summit rock suggest a penguin from the valley.
The script generates `rock_snowline.png` (512×512) from the grain of the
pack's original `mount_penguin_rock.png`. All five mountains share the new texture.
`kind: landmark`; `origin_at_base: false`, `lift_m: 0.0`; measured AABB
`683.4 × 326.0 × 546.9 m`, footprint radius `364.5 m`.

## Penguin Pass Pass 2 alpine showcase kit (11 models)

Flatpak Blender 5.3 scripts (authored 2026-12-18, CC0 1.0), one glTF per
`tools/models/<id>.py`. Meshes bury stone plinths, pier footings, or fence
struts below grade where noted (`origin_at_base: false`, `lift_m: 0.0`).
Shared material-named textures under `textures/` (`mat_alpine_stone.png`,
`mat_alpine_wood.png`, `mat_alpine_plaster.png`, `mat_alpine_roof_slate.png`,
`mat_forged_iron.png`, `mat_granite_flagstone.png`, `mount_penguin_rock.png`,
`road_props_paint.png`, `town_hall_copper.png`, `lookout_tower_glass.png`,
`bridge_covered_red.png`); per-shell outward winding verified with **0**
inverted closed shells on export.

| id | triangles | height_m | kind | textures / notes |
| --- | ---: | ---: | --- | --- |
| `pp_alpine_lodge` | 5,788 | 13.96 | landmark | `mat_alpine_stone.png`, `mat_alpine_plaster.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `lookout_tower_glass.png` — plinth to Y = −3.8 m |
| `pp_pass_monument` | 2,970 | 6.82 | landmark | `mat_alpine_stone.png`, `mat_granite_flagstone.png`, `mat_alpine_wood.png`, `mat_forged_iron.png` — plinth to Y = −1.95 m |
| `pp_gondola_station` | 4,668 | 11.261 | landmark | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `mat_forged_iron.png`, `bridge_covered_red.png` — plinth to Y = −3.3 m |
| `pp_gondola_pylon` | 3,172 | 18.5 | landmark | `mat_alpine_stone.png`, `mat_forged_iron.png`, `bridge_covered_red.png` — footing to Y = −2.51 m |
| `pp_gondola_pylon_bare` | 2,780 | 21.01 | landmark | same tower lattice without passing cabin; footing to Y = −2.51 m (`pp_gondola_pylon.py`) |
| `pp_snow_fence` (`_drifted`, `_weathered` drop-in variants) | 928–968 | 2.299 | prop | `mat_alpine_wood.png`, `mat_forged_iron.png`, `mount_penguin_rock.png` — 6.0 m module, struts to Y = −0.9 m (weighted variant pool, non-flippable) |
| `pp_alpine_chapel` | 4,200 | 13.82 | landmark | `mat_alpine_plaster.png`, `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `town_hall_copper.png` — plinth to Y = −2.5 m |
| `pp_road_junction_sign` | 992 | 3.82 | prop | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_forged_iron.png`, `road_props_paint.png` — footing to Y = −0.9 m |
| `pp_road_barrier_gate` | 1,280 | 2.15 | prop | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_forged_iron.png`, `bridge_covered_red.png` — piers to Y = −1.2 m |
| `pp_ski_rack_bench` | 1,892 | 2.539 | prop | `mat_alpine_wood.png`, `mat_alpine_stone.png`, `bridge_covered_red.png`, `road_props_paint.png` — footings to Y = −0.8 m |
| `pp_hay_barn` | 3,372 | 7.414 | landmark | `mat_alpine_stone.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png` — staddle piers to Y = −2.5 m |
| `pp_snow_pole_marker` | 448 | 3.2 | prop | `mat_alpine_wood.png`, `road_props_paint.png`, `mat_forged_iron.png` — buried to Y = −0.8 m |

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_alpine_lodge.py"
# …repeat per id under tools/models/
```

Previews: `tools/models/previews/pp_alpine_lodge.png`, `pp_pass_monument.png`,
`pp_gondola_station.png`, `pp_gondola_pylon.png`, `pp_snow_fence.png`,
`pp_alpine_chapel.png`, `pp_road_junction_sign.png`, `pp_road_barrier_gate.png`,
`pp_ski_rack_bench.png`, `pp_hay_barn.png`, `pp_snow_pole_marker.png`.

## Arcade fish (`pp_fish`, `pp_fish_gold`)

`tools/models/pp_fish.py` — faceted origami collectible meshes (162 and 226
triangles) with `vertex_color_use_as_albedo: true`. Loaded by `FishSchool` via
`catalog.prop`.

## Road props and segment arches

`tools/models/pp_road_props.py` — `pp_milestone`, `pp_delineator`,
`pp_segment_arch`, and `pp_finish_arch` (buried footings, `origin_at_base:
false`, `lift_m: 0.0`). Segment arches pair with `pp-godot/src/banners.rs`;
posts upload via `upload_posts` in `world/upload.rs`.

## Biome roadside signboards

Blank biome-matched welcome, pass, and distance boards for runtime `Label3D`
copy — see [`docs/signs.md`](../../docs/signs.md). One Blender script per
variant (`tools/models/pp_sign_*.py`), registered in `road.json` as
`kind: road_prop`, buried footings to **Y = −0.90 m** (`origin_at_base: false`,
`lift_m: 0.0`):

- `pp_sign_wood` (`pp_sign_wood.py`) — double-sided alpine honey-larch welcome
  board; blank faces at glTF **Z = ±0.040 m**.
- `pp_sign_bamboo` (`pp_sign_bamboo.py`) — double-sided tropical bamboo
  signboard with palm-thatch cap; blank cream plaque at **Z = ±0.048 m**.
- `pp_sign_rock` (`pp_sign_rock.py`) — single-sided carved stone stele with
  recessed granite plaque facing glTF **+Z** at **Z = +0.210 m**.
- `pp_sign_coast` (`pp_sign_coast.py`) — double-sided coastal pier-and-rope
  boardwalk sign; salt-bleached plank faces at **Z = ±0.042 m**.
- `pp_sign_wayfinder` (`pp_sign_wayfinder.py`) — double-sided forged-iron arrow
  distance wayfinder; blank blade faces at **Z = ±0.105 m**, tip toward **+X**.

## Alpine village kit

Modular 1:1 m Blender village from `pp_houses.py`, `pp_church.py`,
`pp_farmhouse.py`, `pp_winery.py`, `pp_village_props.py`, and `pp_start_arch.py`:

- `pp_start_arch` — course start gantry (also on Penguin Pass km 0).
- `pp_house_1`, `pp_house_2`, `pp_house_3` — lane houses (`pp_house_3.py`, stone plinth to **Y = −3.4 m**).
- `pp_log_cabin` — hewn-log alpine cabin (`pp_log_cabin.py`, buried sill to **Y = −3.2 m**).
- `pp_snowman` (`pp_snowman_b` drop-in variant) — village snowmen with knit scarves (buried base to **Y = −0.65 m**).
- `pp_alpine_parapet`, `pp_pass_bollards`, `pp_timber_guardrail` — 4.0 m alpine roadside railing kit (`_b` weighted variants, 180° flippable) with footing to **Y = −1.25 m**; `tools/models/pp_alpine_railings.py`.
- `pp_church`, `pp_farmhouse`, `pp_winery` — square anchor and farm buildings.
- `pp_stone_wall` (`_continuous`, `_mossy` drop-in variants) — 6.0 m tileable wall module pool (256–372 tris, weighted, 180° flippable).
- `pp_fountain` — plaza centrepiece.

The `village` landmark in `landmarks.rs` lays a lane along Z = −24..+24 m with
alternating houses at ±12.5 m, church at Z = 32 m, fountain at Z = 4 m, and
stone-wall flanks at X = ±5.5 m.

## Lonely Road abandoned building kit

Flatpak Blender 5.3 scripts (`tools/models/pp_abandoned_barn.py`,
`pp_abandoned_house.py`, `pp_abandoned_wooden_house.py`, `pp_abandoned_shed.py`,
`pp_abandoned_fence.py`, `pp_abandoned_wall.py`, `pp_abandoned_well.py`),
authored 2026-12-13, CC0 1.0. Building meshes bury a battered fieldstone foundation
to **Y = −1.20 m**; the fence buries post roots to **Y = −0.80 m**
(`origin_at_base: false`, `lift_m: 0.0`).

| id | triangles | height_m | textures |
| --- | ---: | ---: | --- |
| `pp_abandoned_barn` | 6,100 | 12.718 | `abandoned_barn_stone.png`, `abandoned_barn_red.png`, `abandoned_barn_wood.png`, `abandoned_barn_roof.png`, `abandoned_barn_trim.png` |
| `pp_abandoned_house` | 5,988 | 10.069 | `abandoned_house_stone.png`, `abandoned_house_plaster.png`, `abandoned_house_wood.png`, `abandoned_house_roof.png` |
| `pp_abandoned_wooden_house` | 7,008 | 8.548 | `abandoned_wooden_stone.png`, `abandoned_wooden_wood.png`, `abandoned_wooden_roof.png`, `abandoned_wooden_trim.png` |
| `pp_abandoned_shed` | 3,548 | 5.118 | `abandoned_shed_stone.png`, `abandoned_shed_wood.png`, `abandoned_shed_red.png`, `abandoned_shed_roof.png` |
| `pp_abandoned_fence` (`_intact`, `_sagging` drop-in variants) | 720–1,424 | 1.89 | `abandoned_fence_wood.png` — 4.00 m tile along glTF X (weighted variant pool, 180° flippable) |
| `pp_abandoned_wall` (`_intact`, `_weathered` drop-in variants) | 450–2,978 | 2.38–2.46 | `abandoned_wall_stone.png` — 6.00 m tile along glTF X (weighted variant pool, 180° flippable) |
| `pp_abandoned_well` | 4,942 | 4.727 | `abandoned_well_stone.png`, `abandoned_well_wood.png`, `abandoned_well_roof.png` |

Previews: `tools/models/previews/pp_abandoned_barn.png`,
`pp_abandoned_house.png`, `pp_abandoned_wooden_house.png`, `pp_abandoned_shed.png`,
`pp_abandoned_fence.png`, `pp_abandoned_wall.png`, `pp_abandoned_well.png`.

Lonely Road pins five composed landmark ids in `landmarks.rs`
(`abandoned_farmstead`, `abandoned_barn`, `abandoned_house`, `abandoned_wooden_house`,
`abandoned_shed`) with `pp_abandoned_fence` / `pp_abandoned_wall` runs,
`pp_abandoned_well` yard props, `pp_dead_tree_*`, and
`pp_dead_bush_desert_*` accents — no livestock or fountains.

## `pp_bush_forest` and `pp_bush_desert`

`tools/models/pp_bush.py` builds one sage and writes it twice. The trunks
fork, and each fork is thinner, until the wood ends inside three to five
larger leaves. The lower half stays open wood. `textures/bush_forest.png` is the darker green.
`textures/bush_desert.png` is the pale gray-green. Both leaves are a narrow
blade with three teeth, transparent outside the blade. About 1.55 m tall
and 1.4 m across. Not scattered.

```text
flatpak run org.blender.Blender --background --python tools/models/pp_bush.py
```

Previews: `tools/models/previews/pp_bush_forest.png`,
`pp_bush_desert.png`, and `pp_bush_types.png`.

## `pp_wheat`

`tools/models/pp_wheat.py` builds one ripe wheat clump. Six stalks, wide
enough to show their face, coloured the same gold as the ear, with a small
shared lean. Each stalk ends in one ear: two
crossed cards and `textures/wheat_ear.png`, a beaded head with a few awns.
About 1 m tall and 0.6 m across, six stalks. Farmland scatters copies in field-sized patches and scales them up.

```text
flatpak run org.blender.Blender --background --python tools/models/pp_wheat.py
```

Previews: `tools/models/previews/pp_wheat.png` and `pp_wheat_field.png`.

## `pp_bridge`

`tools/models/pp_bridge.py` (Blender 5.3, updated 2026-12-01) builds a ridable
alpine stone-arch bridge placed on Penguin Pass at 80 m (1,228 triangles: 684
stone + 544 timber). The arch feet sit on Z = 0, the flush timber plank deck
(over a solid dark sub-deck with longitudinal wheel-guard curbs) sits at
Z = 2.15 m matching the crossing `drop_m`, the clear roadway is 6.4 m wide
between the parapets, and the span runs 11.6 m along Blender Y (glTF Z).
Features projecting radial arch voussoirs and keystone, stepped ground plinths,
deck-level belt course, chamfered coping slabs, and four corner entrance piers
with pyramidal caps. `textures/bridge_stone.png` (512×512 seamless 4×4
running-bond weathered alpine granite, also shared by `pp_hut`) and
`textures/bridge_plank.png` (512×512 weathered alpine larch planks) pair with
`COLOR_0` architectural AO. Faces are wound directly outward CCW and verified
in glTF Y-up space.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge.py"
```

Previews: `tools/models/previews/pp_bridge.png` and
`tools/models/previews/pp_bridge_deck.png`.

## `pp_bridge_half`

`tools/models/pp_bridge_half.py` (Blender 5.3, 2026-12-29, CC0 1.0) builds the
half-span ridable alpine stone-arch closer (868 triangles: 552 stone + 316
timber). Same origin and deck contract as `pp_bridge`: feet on Z = 0, flush
timber plank deck at Z = 2.15 m, clear roadway 6.4 m. Span is 5.8 m along
Blender Y (glTF Z), from −2.9 m to 2.9 m. Both ends stay flush and the riding
surface carries a 0.06 m tongue past each span end so a neighbour overlapping
by about 0.6 m has no daylight slit. Reuses `textures/bridge_stone.png` and
`textures/bridge_plank.png` read-only. `origin_at_base: true`, `lift_m: 0.0`.
Measured AABB `7.68 × 3.49 × 5.92 m`, footprint radius `4.842 m`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge_half.py"
```

Previews: `tools/models/previews/pp_bridge_half.png`,
`tools/models/previews/pp_bridge_half_deck.png`, and
`tools/models/previews/pp_bridge_half_end.png`.

## `pp_hut`

`tools/models/pp_hut.py` (Blender 5.3, updated 2026-12-01) builds a small alpine
refuge hut beside the road. Stone walls, gables, stepped plinth, doorstep, and
corbelled chimney reuse `textures/bridge_stone.png` with world-aligned 4×4 block
UVs. Shingles are `textures/hut_roof.png` (512×512 seamless cedar/larch shakes),
door/frames/shutters/purlins/soffits use `textures/hut_door.png` (512×512 warm
weathered oak planks), and the 2×2 mullioned windows use `textures/hut_window.png`
(256×256 alpine glass with sky reflection and warm interior tone). Faces are
wound directly outward without post-hoc reversal and checked against the glTF
Y-up axes (door on Blender `+Y` → glTF `-Z`, approaching gable on `+X`). About
1,222 triangles, 5.24 m × 4.11 m footprint (radius 2.62 m), 4.73 m tall. Origin
at ground centre, Z = 0 in Blender.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_hut.py"
```

Preview: `tools/models/previews/pp_hut.png`.

## Modular water kit (`pp_pond`, `pp_creek`, `pp_waterfall`, `pp_creek_tunnel`)

`tools/models/pp_water.py` (Blender 5.3, created 2026-12-01) builds four
snappable alpine water components sharing an exact symmetric creek port
cross-section (6.9 m bank width, 0.46 m low natural bank crest, water surface at
Z = 0.36 m, base skirt at Z = 0.0 m) so they chain seamlessly and pass cleanly
under `pp_bridge`'s arch opening (±4.35 m width, 1.62 m crown, 7.68 m depth).

- `pp_pond` (2,658 triangles): alpine mountain tarn ringed with faceted granite
  boulders and a single creek port at Blender Y = +5.0 m (glTF Z = -5.0 m). Place
  at 0° yaw to start a creek or 180° to end one.
- `pp_creek` (2,690 triangles): straight 8.0 m creek connector (Blender
  Y = -4.0 m .. +4.0 m, < 0.75 m tall) with faceted bank boulders and submerged
  river cobbles; chains end-to-end and fits directly underneath `pp_bridge`.
- `pp_waterfall` (3,487 triangles): 10.0 m granite cliff cascade dropping
  exactly 4.0 m from its upper creek inlet port (Blender Y = -5.0 m, Z = +4.0 m)
  over a foaming whitewater sheet into a boulder-ringed plunge pool and lower
  creek outlet port (Blender Y = +5.0 m, Z = 0.0 m).
- `pp_creek_tunnel` (3,147 triangles): alpine stone-arch culvert tunnel with a
  single creek port at Blender Y = +4.0 m (glTF Z = -4.0 m). Dressed stone
  headwall, radial voussoirs, coping, flared wing walls, and recessed dark
  barrel vault reuse `textures/bridge_stone.png` (`Stone`, opaque) under a
  granite embankment hood. Place at 180° yaw so a creek flows into the tunnel
  and vanishes underground without carving a wide meadow basin.

All pieces reuse `textures/rock_granite.png` (opaque `Rock`) alongside two
self-contained 512×512 seamless RGBA water textures (`textures/water_creek.png`
and `textures/water_fall.png`, alpha-blended `Water` and `Waterfall` with
downstream-aligned `UV.y` for future scrolling shaders) and linear `COLOR_0`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_water.py"
```

Previews: `tools/models/previews/pp_pond.png`, `pp_creek.png`,
`pp_waterfall.png`, `pp_creek_tunnel.png`, and `pp_water_chain.png` (full
assembled chain with `pp_bridge`).

## `pp_fence` and `pp_fence_post` (alpine wooden fence kit)

`tools/models/pp_fence.py` (Blender 5.3, 2026-12-03) builds the stylized
post-and-rail pasture fence kit so meadows, pastures, barns, and hay yards use
weathered alpine timber fences while `pp_stone_wall` stays on village walls and
courtyards:

- `pp_fence` (`_plain`, `_rustic` drop-in variants; 284–316 triangles, exact `4.00 m` modular X span `-2.00..+2.00 m` with one joint post centred on `X = -2.00 m` and a matching middle post, weighted variant pool, non-flippable so the next tile or a `pp_fence_post` closes `X = +2.00 m`,
  `+1.12 m` above ground, `-0.80 m` buried post roots, `origin_at_base: false`,
  `lift_m: 0.0`).
- `pp_fence_post` (78 triangles, `~0.20 × 0.20 m` chamfered corner/gateway post,
  `+1.22 m` pyramid cap, `-0.80 m` buried root, `origin_at_base: false`,
  `lift_m: 0.0`).
- `pp_fence_gate` (`tools/models/pp_fence_gate.py`, 1,032 triangles, exact
  `4.00 m` modular X span `-2.00..+2.00 m`, `+1.40 m` chamfered gate posts,
  `-0.80 m` buried post roots, twin-leaf cross-braced alpine timber farm gate
  with forged-iron strap hinges and drop-latch, `origin_at_base: false`,
  `lift_m: 0.0`, reusing shared `mat_alpine_wood.png` and `mat_forged_iron.png`).
- `textures/fence_timber.png` (256×256 seamless matte weathered larch/cedar).

## Stylized road ribbon textures (`road_cobble`, `road_brick`, `road_gravel`, `road_dirt`)

`tools/models/pp_road_cobble.py`, `pp_road_brick.py`, `pp_road_gravel.py`, and
`pp_road_dirt.py` (Blender 5.3) each export a 1024×1024 seamless albedo +
OpenGL normal pair for the 9 m road ribbon shader (`tile_m` 3.0 for cobble and
brick, 3.5 for gravel, 4.0 for dirt). Registered in `godot/assets/manifests/ground.json` as
`road_texture` entries. Previews live under `tools/models/previews/pp_road_*.png`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_cobble.py"
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_brick.py"
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_gravel.py"
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_dirt.py"
```

Previews: `tools/models/previews/pp_road_*.png`.

`tools/models/pp_road_stamps.py` (Blender 5.3) exports a 1024×1024 RGBA 2×2
road-wear stamp atlas (`textures/road_asphalt_stamps.png`) and matching OpenGL
normal map (`textures/road_asphalt_stamps_normal.png`) containing four
isolated ~10–14 m asphalt events (car skid tracks, alligator crack web,
hand-laid repair patch, branching tar snakes) placed sparsely once every
500 m to 1.5 km by `road_asphalt.gdshader`. Registered in
`godot/assets/manifests/ground.json` as `road_asphalt_stamps`.

```text
flatpak run --filesystem="$PWD" org.blender.Blender --background --python "$PWD/tools/models/pp_road_stamps.py"
```

## Stylized singletrack trail textures (`trail_gravel`, `trail_dirt`)

`tools/models/pp_trail_gravel.py` (`tile_m` 2.0, compact pea-gravel and sandy-silt
screening for 1.65 m trails) and `tools/models/pp_trail_dirt.py` (`tile_m` 2.2,
woodland hero-dirt loam, subtle dirt-dusted roots, and pine needles for 1.65 m
trails) (Blender 5.3) each export a 1024×1024 seamless albedo + OpenGL normal pair
for the narrow singletrack ribbon shader. Registered in `godot/assets/manifests/ground.json` as
`road_texture` entries. Previews live under `tools/models/previews/pp_trail_*.png`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_trail_gravel.py"
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_trail_dirt.py"
```

Previews: `tools/models/previews/pp_trail_*.png`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fence.py"
```

Preview: `tools/models/previews/pp_fence.png`.
## Farm & alpine animals (`pp_cow_holstein`, `pp_cow_brown`, `pp_sheep`, `pp_pig`)

Each `tools/models/pp_animal_<kind>.py` (Blender 5.3, 2027-01-01) sculpts one
kind of pasture animal on the shared code in `tools/models/pp_animals_base.py`.
Every animal is one smooth-shaded skinned mesh on one armature, with no clips,
because the game poses the bones live (facing glTF `-Z`, standing hooves at
`Y = 0.0`, `origin_at_base: true`, `lift_m: 0.0`). Guide: `docs/animals.md`.

- `pp_cow_holstein` — Holstein dairy cow (10,474 triangles, `0.69 × 1.46 × 2.48 m`):
  crisp charcoal patches on cream, short horns, udder.
- `pp_cow_brown` — Simmental mountain cow (10,720 triangles,
  `0.75 × 1.50 × 2.48 m`): heavier build, red-brown hide, white face, leather
  collar and brass cowbell.
- `pp_sheep` — alpine sheep (8,256 triangles, `0.56 × 0.93 × 1.48 m`): full
  cream fleece, dark face and legs.
- `pp_pig` — farm pig (8,232 triangles, `0.56 × 0.82 × 1.57 m`):
  forward-folding ears, curly tail, muddy trotters.
- `textures/animal_coat.png` (512×512 shared subtle neutral matte coat grain).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py"
```

Previews: `tools/models/previews/pp_animals_lineup.png`,
`pp_animals_detail.png`, `pp_animals_poses.png`.

## Roadside cheering people (`pp_fan_*`)

`tools/models/pp_fan_<name>.py` on top of `tools/models/pp_people_base.py`
(Blender 5.3, 2027-01-01, CC0-1.0). Each person is one smooth skinned mesh on one
armature with `Idle`, `Wave`, and `Cheer` clips, facing glTF `-Z`, soles at
`Y = 0.0` (`kind: crowd`, `origin_at_base: true`, `lift_m: 0.0`). Triangle counts
and sizes are in `godot/assets/manifests/cast.json`. They replace the rigid
seven-part fans that used the same ids.

- `pp_fan_alpine`: blonde side braid, snowflake sweater, ringing a cowbell.
- `pp_fan_casual`: lanky teenager, shaggy ginger hair, hoodie, calling through cupped hands.
- `pp_fan_cheer_a`: ponytail, ringer tee, rolled jeans.
- `pp_fan_cyclist_offbike`: club rider in helmet, jersey and bib shorts, rolling her arm to go go go.
- `pp_fan_desert_local`: weathered older man, straw hat, grey moustache, leather vest.
- `pp_fan_hiker`: bearded man, beanie, shell jacket, daypack.
- `pp_fan_jersey`: stocky man, moustache, cycling cap, polka-dot jersey.
- `pp_fan_kid`: curly-haired child, striped socks, jumping cheer.
- `pp_fan_nordic`: tall man, long blond beard, patterned sweater, overhead thunder clap.
- `pp_fan_photographer`: slim man, glasses, pocket vest, camera.
- `pp_fan_summer_dress`: big natural curls, sundress, swaying with both arms up.
- `pp_fan_summer_runner`: fun runner in visor, singlet and race number, fist pull.
- `pp_fan_tourist`: cheerful round-bellied man, flowered shirt, sun hat, sunglasses.
- `pp_fan_villager`: grandmother, silver bun, cardigan, long skirt.
- `pp_fan_winter`: long parka with fur ruff, bobble hat, mittens, snow boots.
- `textures/fan_fabric.png` (512×512 shared subtle neutral matte fabric/knit
  grain).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_alpine.py"
```

Previews: `tools/models/previews/pp_fan_<name>.png`.

## Cosmetic road bikes (`pp_bike_*`, 5 variants)

`tools/models/pp_bikes.py` (Blender 5.3, CC0-1.0) authors five multi-part rigid
glTF bike presets (`kind: bike` in `godot/assets/manifests/cast.json`), each nine named meshes
with joint pivots preserved in glTF Y-up space (`mesh_count: 9`,
`origin_at_base: true`, `lift_m: 0.0`, hooves/wheels at ground contact):

- `pp_bike_all_rounder.glb` — All-Rounder road bike (7,636 tris).
- `pp_bike_aero.glb` — Aero Race road bike (7,672 tris).
- `pp_bike_gravel.glb` — Gravel / Adventure bike (9,564 tris).
- `pp_bike_classic_steel.glb` — Classic Steel road bike (7,904 tris).
- `pp_bike_tt.glb` — TT / Triathlon bike (7,240 tris).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bikes.py"
```

## Cosmetic riders (`pp_rider_*`, 10 presets)

`tools/models/pp_riders.py` (Blender 5.3, CC0-1.0) authors ten multi-part rigid
glTF rider presets (`kind: rider` in `godot/assets/manifests/cast.json`), each fifteen named meshes
with joint pivots preserved in glTF Y-up space (`mesh_count: 15`,
`origin_at_base: false`, `lift_m: 0.0`):

**Tier-1 humans:** `pp_rider_nils.glb` (18,762 tris), `pp_rider_sigrid.glb`
(20,716 tris), `pp_rider_henrik.glb` (19,642 tris), `pp_rider_maya.glb`
(17,988 tris), `pp_rider_tomas.glb` (18,762 tris).

**Tier-2 characters:** `pp_rider_penguin.glb` (17,776 tris), `pp_rider_goblin.glb`
(18,334 tris), `pp_rider_orc.glb` (18,494 tris), `pp_rider_yeti.glb` (18,374 tris),
`pp_rider_cyber.glb` (14,616 tris).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_riders.py"
```

## Distant forest clumps (`pp_forest_clump_pine_a`, `pp_forest_clump_pine_b`, `pp_forest_clump_broadleaf_a`)

`tools/models/pp_forest_clumps.py` (Blender 5.3, 2026-12-13) builds three
ultra-light merged stylized canopy cluster glTFs (`kind: forest_clump`,
`origin_at_base: false`, `lift_m: 0.0`) designed to tile across midground
hillsides (95–620 m from the road) via MultiMesh at minimal GPU cost, reusing
`textures/undergrowth_matte.png` (single opaque `Foliage_Clump` surface,
`LAMBERT_WRAP`, flat-shaded linear `COLOR_0`):

- `pp_forest_clump_pine_a` — 7 asymmetric solid-tiered alpine conifers (154
  triangles, `23.39 × 23.50 × 21.19 m`, 11–18 m above ground, buried skirt to
  `−5.5 m`).
- `pp_forest_clump_pine_b` — 7 cooler blue-spruce conifers with twin tall hero
  spires (148 triangles, `26.41 × 24.50 × 19.55 m`, 10–19 m above ground,
  buried skirt to `−5.5 m`).
- `pp_forest_clump_broadleaf_a` — 6 merged rounded-faceted valley broadleaf
  crowns in olive-sage + golden-autumn accent (168 triangles,
  `21.63 × 19.30 × 21.80 m`, 9–15 m above ground, buried skirt to `−4.5 m`).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_forest_clumps.py"
```

Preview: `tools/models/previews/pp_forest_clumps.png`.

## Distant jungle canopy clump (`pp_jungle_clump_a`)

`tools/models/pp_jungle_clumps.py` (Blender 5.3, 2026-12-20, CC0 1.0) composes
one smooth-shaded distant tropical canopy grove (`kind: forest_clump`,
`origin_at_base: false`, `lift_m: 0.0`) directly from the exported jungle hero
glTFs (`pp_jungle_1`–`pp_jungle_4`: emergent kapok, interlocking strangler figs,
outward-sweeping coconut palms, and banana-palmetto understory) for midground
and distant jungle slopes (300 m+):

- `pp_jungle_clump_a` — 7,494 triangles (`23.328 × 24.099 × 19.206 m`, `+17.974 m`
  emergent crown, buried hillside root skirt to `−6.125 m`, footprint radius
  `12.742 m`), deduplicated opaque single-sided `Bark_Jungle` and
  `Foliage_Jungle` surfaces reusing `textures/jungle_bark.png` and
  `textures/jungle_foliage.png` with smooth continuous `COLOR_0`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_clumps.py" -- --export
```

Previews: `tools/models/previews/pp_jungle_clumps.png` and
`tools/models/previews/pp_jungle_clump_distant.png`.

## Hero alpine mountain massifs (`pp_massif_horn`, `pp_massif_ridge`, `pp_massif_wall`, `pp_massif_cirque`)

`tools/models/pp_massifs.py` (Blender 5.3, revised 2026-12-18, CC0 1.0) builds
four smooth-shaded alpine landmarks, each with 4,836 triangles and a closed
−80 m skirt (`origin_at_base: false`, `lift_m: 0.0`). They use Mount Penguin's
`textures/rock_snowline.png` on one opaque `Rock` surface. UVs follow the snow
depth and `COLOR_0` carries ambient occlusion.

- `pp_massif_horn` — pyramidal spire with snow gullies, +456 m summit.
- `pp_massif_ridge` — three stepped needles and snowy saddles, +438 m summit.
- `pp_massif_wall` — broad cliff with a diagonal cornice, +424 m summit.
- `pp_massif_cirque` — twin shoulders enclosing a glacier bowl, +416 m summit.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massifs.py"
```

Preview: `tools/models/previews/pp_massifs.png`.

## Alpine avalanche galleries & rock tunnels (`pp_avalanche_gallery_bay`, `pp_rock_tunnel_bay`, `pp_rock_tunnel_portal`)

`tools/models/pp_gallery.py` (Blender 5.3, 2026-12-13) builds three modular
alpine cliffside gallery and stone barrel-vault tunnel glTFs (`kind: gallery`,
`origin_at_base: false`, `lift_m: 0.0`, road deck at `Y = 0.0`, buried `−3.0 m`
foundation skirts, `±4.25 m` clear envelope, `>= 5.65 m` headroom), reusing
`textures/bridge_stone.png`, `textures/bridge_plank.png`, and
`textures/rock_granite.png` plus warm emissive `Tunnel_Lantern` sconces:

- `pp_avalanche_gallery_bay` — 8.0 m Swiss alpine avalanche snow-shed bay:
  solid cliff retaining wall (`−X`), sloped timber-rafter roof + snow-dusted
  granite talus cap, open chamfered stone colonnade + parapet (`+X`) (960
  triangles, `14.92 × 13.60 × 8.06 m`, footprint radius `10.0 m`).
- `pp_rock_tunnel_bay` — 8.0 m stone barrel-vault tunnel bay with projecting
  interior stone rib arches, raised drainage curbs, warm glowing amber wall
  sconces, and sculpted granite outer rock hood (1,236 triangles,
  `14.796 × 11.538 × 8.06 m`).
- `pp_rock_tunnel_portal` — 4.0 m carved stone entrance/exit tunnel portal
  with projecting radial voussoirs, keystone crest plaque, stepped wing
  buttresses, entrance sconces, and granite brow (1,424 triangles,
  `16.46 × 11.566 × 4.52 m`).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_gallery.py" -- --export
```

Preview: `tools/models/previews/pp_gallery.png`.

## Millbrook Crossing riverside-town kit

Flatpak Blender 5.3 scripts (authored 2026-12-14, CC0 1.0), one glTF per
`tools/models/<id>.py`. Meshes bury stone or root skirts below grade where noted
(`origin_at_base: false`, `lift_m: 0.0`). Procedural 512×512 seamless textures
live under `textures/` (listed per id); all are self-contained CC0 images.

| id | triangles | height_m | textures |
| --- | ---: | ---: | --- |
| `pp_bridge_covered` | 3,082 | 15.13 | `bridge_covered_stone.png`, `bridge_covered_timber.png`, `bridge_covered_red.png`, `bridge_covered_roof.png`, `bridge_covered_plank.png` |
| `pp_bridge_truss` | 4,468 | 16.074 | `bridge_truss_stone.png`, `bridge_truss_iron.png`, `bridge_truss_deck.png`, `bridge_truss_curb.png` |
| `pp_shop_bakery` | 3,894 | 10.4 | `shop_bakery_stone.png`, `shop_bakery_plaster.png`, `shop_bakery_wood.png`, `shop_bakery_roof.png`, `shop_bakery_awning.png` |
| `pp_shop_bike` | 3,746 | 10.35 | `shop_bike_stone.png`, `shop_bike_plaster.png`, `shop_bike_wood.png`, `shop_bike_green.png`, `shop_bike_roof.png` |
| `pp_town_hall` | 6,408 | 18.7 | `town_hall_stone.png`, `town_hall_plaster.png`, `town_hall_roof.png`, `town_hall_copper.png`, `town_hall_wood.png` |
| `pp_watermill` | 4,894 | 11.88 | `watermill_stone.png`, `watermill_plaster.png`, `watermill_wood.png`, `watermill_roof.png` |
| `pp_quay_wall` (`_railing`, `_bollard` drop-in variants) | 1,394–1,414 | 4.05–4.15 | `quay_wall_stone.png`, `quay_wall_iron.png` — 8.0 m tile along glTF X (weighted variant pool, non-flippable) |
| `pp_dock_boat` | 3,968 | 3.85 | `dock_boat_stone.png`, `dock_boat_wood.png`, `dock_boat_hull.png` |
| `pp_street_lamp` | 1,452 | 5.0 | `street_lamp_stone.png`, `street_lamp_iron.png`, `street_lamp_glass.png` |
| `pp_market_stall` | 3,416 | 4.15 | `market_stall_wood.png`, `market_stall_canvas.png` |
| `pp_bench_planter` | 2,672 | 1.654 | `bench_planter_stone.png`, `bench_planter_iron.png`, `bench_planter_wood.png` |
| `pp_bunting_span` | 2,808 | 9.4 | `bunting_span_stone.png`, `bunting_span_wood.png`, `bunting_span_cloth.png` — ~12 m along glTF X |
| `pp_willow_1` | 3,504 | 12.77 | `willow_1_bark.png`, `willow_1_foliage.png` — roots to Y = −2.2 m |
| `pp_willow_2` | 3,640 | 11.164 | `willow_2_bark.png`, `willow_2_foliage.png` — roots to Y = −2.2 m |
| `pp_reeds` | 766 | 2.179 | `reeds_foliage.png`, `reeds_cattail.png` |
| `pp_sidewalk_slab` | 1,067 | 2.52 | `sidewalk_granite.png`, `sidewalk_flagstone.png`, `sidewalk_cobble.png` — 9.50 m pitch along glTF X, skirt to Y = −1.8 m |
| `pp_plaza_slab` | 728 | 1.945 | `plaza_granite.png`, `plaza_flagstone.png` — 12.00 m square tile, skirt to Y = −1.8 m |

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge_covered.py"
# …repeat per id under tools/models/
```

Previews: `tools/models/previews/pp_bridge_covered.png`, `pp_bridge_truss.png`,
`pp_shop_bakery.png`, `pp_shop_bike.png`, `pp_town_hall.png`, `pp_watermill.png`,
`pp_quay_wall.png`, `pp_dock_boat.png`, `pp_street_lamp.png`, `pp_market_stall.png`,
`pp_bench_planter.png`, `pp_bunting_span.png`, `pp_willow_1.png`, `pp_willow_2.png`,
`pp_reeds.png`, `pp_sidewalk_slab.png`, `pp_plaza_slab.png`.

## Millbrook Old Town street kit

Flatpak Blender 5.3 scripts (authored 2027-01, CC0 1.0), one glTF per
`tools/models/pp_oldtown_<id>.py`. Meshes bury stone footings below grade
(`origin_at_base: false`, `lift_m: 0.0`) and reuse shared material textures
under `textures/` (`mat_alpine_stone.png`, `mat_alpine_plaster.png`,
`mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `mat_alpine_roof_tile.png`,
`mat_forged_iron.png`, `town_hall_copper.png`). Raised footways and civic
squares tile `plaza_flagstone.png` and `plaza_granite.png` through manifest ids
`paving_flagstone` and `paving_granite` in `ground.json`.

| id | triangles | height_m | role |
| --- | ---: | ---: | --- |
| `pp_oldtown_gate` | 6,312 | 18.2 | Road-spanning fortified gatehouse (8.2 m clear opening); footings to Y = −2.4 m |
| `pp_oldtown_terrace_a` | 3,128 | 13.4 | Narrow gable-front half-timbered abutting townhouse; plinth to Y = −1.6 m |
| `pp_oldtown_terrace_b` | 3,604 | 12.2 | Narrow eaves-front dormer townhouse with clay-tile roof; plinth to Y = −1.6 m |
| `pp_oldtown_arcade` | 4,088 | 14.2 | Ground-floor stone arcade (*Laubenhaus*) merchant house; plinth to Y = −1.6 m |
| `pp_oldtown_fountain` | 3,148 | 6.6 | Octagonal Market Square fountain with turquoise water plane; footing to Y = −1.2 m |

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_gate.py"
# …repeat per id under tools/models/pp_oldtown_*.py
```

`godot/kits/old_town_*.json` (generated by `tools/old_town_kits.py`) places these
meshes along the Millbrook Crossing old-town precinct. Manifest:
`godot/assets/manifests/oldtown.json`.

## Redrock Caldera desert & oasis kit

Flatpak Blender 5.3 scripts (authored 2026-12-15, CC0 1.0), one glTF per
`tools/models/<id>.py`. Meshes bury stone plinths, pier footings, or palm roots
below grade where noted (`origin_at_base: false`, `lift_m: 0.0`). Procedural
512×512 seamless textures live under `textures/` (listed per id).

| id | triangles | height_m | textures |
| --- | ---: | ---: | --- |
| `pp_adobe_house_1` | 3,996 | 8.82 | `adobe_house_1_awning.png`, `mat_desert_adobe.png`, `mat_desert_sandstone.png`, `mat_desert_terracotta.png`, `mat_desert_wood.png` — plinth to Y = −1.6 m |
| `pp_adobe_house_2` | 4,936 | 10.2 | `mat_desert_adobe.png`, `mat_desert_sandstone.png`, `mat_desert_terracotta.png`, `mat_desert_wood.png` |
| `pp_adobe_cantina` | 5,672 | 10.0 | `adobe_cantina_awning.png`, `mat_desert_adobe.png`, `mat_desert_sandstone.png`, `mat_desert_terracotta.png`, `mat_desert_wood.png` |
| `pp_mission_belltower` | 2,282 | 18.5 | `mat_desert_adobe.png`, `mat_desert_sandstone.png`, `mat_desert_terracotta.png`, `mat_desert_wood.png` |
| `pp_palm_oasis_1` | 3,912 | 12.469 | `mat_palm_bark.png`, `mat_palm_dates.png`, `mat_palm_frond.png` — buried roots below Y = 0 |
| `pp_palm_oasis_2` | 3,324 | 10.596 | `mat_palm_bark.png`, `mat_palm_dates.png`, `mat_palm_frond.png` — buried roots below Y = 0 |
| `pp_sandstone_arch` | 4,210 | 20.044 | `sandstone_arch_strata.png`, `sandstone_arch_talus.png` — road-spanning arch, pier footings below Y = 0 |
| `pp_desert_watertower` | 3,884 | 14.3 | `desert_watertower_metal.png`, `desert_watertower_redwood.png`, `desert_watertower_shingle.png`, `mat_desert_sandstone.png`, `mat_desert_wood.png` |
| `pp_windmill_pump` | 2,708 | 13.09 | `mat_desert_sandstone.png`, `mat_desert_wood.png`, `windmill_pump_metal.png`, `windmill_pump_water.png` |
| `pp_lookout_tower` | 4,948 | 16.14 | `lookout_tower_glass.png`, `lookout_tower_siding.png`, `mat_desert_sandstone.png`, `mat_desert_terracotta.png`, `mat_desert_wood.png` |

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_adobe_house_1.py"
# …repeat per id under tools/models/
```

Previews: `tools/models/previews/pp_adobe_house_1.png`, `pp_adobe_house_2.png`,
`pp_adobe_cantina.png`, `pp_mission_belltower.png`, `pp_palm_oasis_1.png`,
`pp_palm_oasis_2.png`, `pp_sandstone_arch.png`, `pp_desert_watertower.png`,
`pp_windmill_pump.png`, `pp_lookout_tower.png`.

## Jungle horizon massif (`pp_massif_jungle_ridge`)

`tools/models/pp_massif_jungle.py` (Blender 5.3, authored 2026-12-20, CC0 1.0)
exports one smooth-sculpted distant tropical horizon ridge massif
(`pp_massif_jungle_ridge`: 4,836 triangles, `893.574 × 425.016 × 499.611 m`,
above-ground crest `+345.0 m`, flared buried bedrock skirt to `Y = −80.0 m`,
`origin_at_base: false`, `lift_m: 0.0`). Reuses existing CC0 matte texture
`textures/jungle_foliage.png` with continuous UVs and smooth linear `COLOR_0`
separating sunlit emerald ridge crests, cool teal ravines, and selective
blue-slate volcanic escarpments.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_jungle.py"
```

Preview: `tools/models/previews/pp_massif_jungle_ridge.png`.

## Jungle mossy cliff rib (`pp_cliff_moss_a`)

`tools/models/pp_cliff_moss.py` (Blender 5.3, authored 2026-12-20, CC0 1.0)
exports one smooth-shaded, selectively fracture-creased mossy volcanic cliff rib
for midground jungle slopes (`pp_cliff_moss_a`: 594 triangles,
`11.16 × 14.7 × 9.169 m`, above-ground crest `+9.20 m`, flared buried bedrock
skirt to `Y = −5.50 m`, footprint radius `6.59 m`, `origin_at_base: false`,
`lift_m: 0.0`). Generates shared material-named 512×512 matte texture
`textures/rock_mossline.png` (U encodes continuous volcanic-basalt-to-moss
coverage; V encodes seamless rock strata) with smooth linear `COLOR_0`
grounding AO.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_moss.py"
```

Preview: `tools/models/previews/pp_cliff_moss_a.png`.

## Jungle ruin wall (`pp_jungle_ruin_wall`)

`tools/models/pp_jungle_ruin_wall.py` (Blender 5.3, authored 2026-12-30, CC0 1.0)
exports a modular carved jungle ruin wall (`kind: landmark`,
`origin_at_base: false`, `lift_m: 0.0`, registered in
`godot/assets/manifests/jungle.json`) with buried foundation and buttresses to
`Y = −1.6 m`.

| id | triangles | height_m | kind | textures / notes |
| --- | ---: | ---: | --- | --- |
| `pp_jungle_ruin_wall` | 4,004 | 5.0 | landmark | `stone_ruin_carved.png`, `jungle_foliage.png`, `jungle_bark.png`, `undergrowth_matte.png` — hero breached 8.16 m × 2.7 m wall (`+3.4 m` above ground, buried to Y = −1.6 m, `weight: 1`, `allow_flip_180: true`) |
| `pp_jungle_ruin_wall_intact` | 1,544 | 4.55 | landmark | Drop-in intact workhorse variant (`variant_of: pp_jungle_ruin_wall`, `weight: 4`, `allow_flip_180: true`) — 8.08 m continuous frieze & coping |
| `pp_jungle_ruin_wall_mossy` | 2,114 | 4.64 | landmark | Drop-in mossy weathered variant (`variant_of: pp_jungle_ruin_wall`, `weight: 3`, `allow_flip_180: true`) — 8.08 m shallow coping dip, moss & creeping root |

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_wall.py"
```

Previews: `tools/models/previews/pp_jungle_ruin_wall.png`,
`tools/models/previews/pp_jungle_ruin_wall_turntable.png`, and
`tools/models/previews/pp_jungle_ruin_wall_variants.png`.

## Jungle start arch (`pp_start_arch_jungle`)

`tools/models/pp_start_arch_jungle.py` (Blender 5.3, authored 2026-12-30, CC0 1.0)

| Id | Tris | Height (m) | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_start_arch_jungle` | 5,800 | 11.27 | arch | Carved mossy limestone piers (buried to Y = −2.0 m), lashed dark-bamboo gantry, double-pitched palm-thatch canopy, dual-sided sun-and-karst crest medallion (7.44 m clear width, 6.00 m clear headroom, 9.27 m peak); reuses `stone_ruin_carved.png`, `wood_bamboo_timber.png`, `plaster_woven_cane.png`, `roof_palm_thatch.png`, `jungle_foliage.png`, `undergrowth_matte.png` |

```sh
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_start_arch_jungle.py"
```

Preview: `tools/models/previews/pp_start_arch_jungle.png`.

## Coast & Tidewater Headland kit (`coast.json`, `harbour.json`, `undergrowth.json`, `trees.json`, `rocks.json`)

Authored in Blender 5.3 (CC0 1.0) for theme `coast` and course `tidewater_headland`.
Shared material-named matte textures: `foliage_marram.png`, `bark_coast_pine.png`,
`foliage_coast_pine.png`, `bark_coast_shade.png`, `foliage_coast_shade.png`,
`rock_coast_headland.png`, `stone_coast_seawall.png`, `plaster_coast_lime.png`,
`glass_coast_lantern.png`, `wood_coast_weathered.png`, `plaster_coast_hut.png`,
`roof_coast_hut_felt.png`, `roof_coast_hut_tile.png`, `wood_coast_hull.png`,
and Harbour kit shared maps (`stone_harbour_brick.png`, `stone_harbour_quay.png`,
`wood_harbour_timber.png`, `roof_harbour_corrugated.png`).

| Id | Script | Manifest | Kind |
| --- | --- | --- | --- |
| `pp_lighthouse` | `tools/models/pp_lighthouse.py` | `coast.json` | landmark |
| `pp_beach_hut_a` | `tools/models/pp_beach_hut_a.py` | `coast.json` | landmark |
| `pp_beach_hut_b` | `tools/models/pp_beach_hut_b.py` | `coast.json` | landmark |
| `pp_seawall` | `tools/models/pp_seawall.py` | `coast.json` | prop |
| `pp_coast_quay_deck` | `tools/models/pp_coast_quay_deck.py` | `coast.json` | prop |
| `pp_boat_fishing` | `tools/models/pp_boat_fishing.py` | `coast.json` | prop |
| `pp_boat_skiff` | `tools/models/pp_boat_skiff.py` | `coast.json` | prop |
| `pp_harbour_warehouse` | `tools/models/pp_harbour_warehouse.py` | `harbour.json` | building |
| `pp_dune_grass_a` | `tools/models/pp_dune_grass_a.py` | `undergrowth.json` | grass |
| `pp_dune_grass_b` | `tools/models/pp_dune_grass_b.py` | `undergrowth.json` | grass |
| `pp_dune_grass_c` | `tools/models/pp_dune_grass_c.py` | `undergrowth.json` | grass |
| `pp_marram_clump` | `tools/models/pp_marram_clump.py` | `undergrowth.json` | grass |
| `pp_marram_clump_b` | `tools/models/pp_marram_clump_b.py` | `undergrowth.json` | grass |
| `pp_coast_pine_a` | `tools/models/pp_coast_pine_a.py` | `trees.json` | tree_conifer |
| `pp_coast_pine_b` | `tools/models/pp_coast_pine_b.py` | `trees.json` | tree_conifer |
| `pp_coast_pine_c` | `tools/models/pp_coast_pine_c.py` | `trees.json` | tree_conifer |
| `pp_coast_pine_d` | `tools/models/pp_coast_pine_d.py` | `trees.json` | tree_conifer |
| `pp_coast_shade_1` | `tools/models/pp_coast_shade_1.py` | `trees.json` | tree_broadleaf |
| `pp_coast_shade_2` | `tools/models/pp_coast_shade_2.py` | `trees.json` | tree_broadleaf |
| `pp_coast_shade_3` | `tools/models/pp_coast_shade_3.py` | `trees.json` | tree_broadleaf |
| `pp_cliff_coast_a` | `tools/models/pp_cliff_coast_a.py` | `rocks.json` | rock |
| `pp_cliff_coast_b` | `tools/models/pp_cliff_coast_b.py` | `rocks.json` | rock |
| `pp_headland_rock_a` | `tools/models/pp_headland_rock_a.py` | `rocks.json` | rock |
| `pp_headland_rock_b` | `tools/models/pp_headland_rock_b.py` | `rocks.json` | rock |
| `pp_sea_stack_a` | `tools/models/pp_sea_stack_a.py` | `rocks.json` | rock |
| `pp_massif_coast_headland` | `tools/models/pp_massif_coast_headland.py` | `rocks.json` | landmark |
| `pp_distant_isle` | `tools/models/pp_distant_isle.py` | `rocks.json` | landmark |

## Jungle ruin sanctuary (`pp_jungle_ruin_sanctuary`)

`tools/models/pp_jungle_ruin_sanctuary.py` (Blender 5.3, authored 2026-12-30, CC0 1.0)

| Id | Tris | Height (m) | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_jungle_ruin_sanctuary` | 6,392 | 11.20 | landmark | Wide Mayan Hall-of-Columns gallery sanctuary (`14.38 × 9.62 m`, `+9.20 m` stepped roof-comb, buried plinth and ceremonial stairs to Y = −2.0 m) with 6 colonnade pillars, glyph friezes, cornice dentils, twin serpent stair totems with terracotta urns, clasping strangler-fig roots, and moss cushions; reuses `stone_ruin_carved.png`, `jungle_foliage.png`, `jungle_bark.png`, `undergrowth_matte.png` |

```sh
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_sanctuary.py"
```

Previews: `tools/models/previews/pp_jungle_ruin_sanctuary_draft.png` and
`tools/models/previews/pp_jungle_ruin_sanctuary.png`.

## Jungle ruin plaza (`pp_jungle_ruin_plaza`)

`tools/models/pp_jungle_ruin_plaza.py` (Blender 5.3, authored 2026-12-30, CC0 1.0)

| Id | Tris | Height (m) | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_jungle_ruin_plaza` | 1,304 | 1.45 | landmark | Ancient weathered Mayan terraced limestone courtyard plaza slab (`9.6 × 6.8 m`, chipped perimeter steps, flagstone relief, central medallion, 8 sculpted moss cushions, buried battered skirt to Y = −1.2 m); reuses `stone_ruin_carved.png`, `jungle_foliage.png` |

```sh
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_plaza.py"
```

Preview: `tools/models/previews/pp_jungle_ruin_plaza.png`.

## Volcanic & Crater Bore models (`pp_cinder_*`, `pp_basalt_column_*`, `pp_crater_rim_rock`, `pp_fumarole_vent`, `pp_rim_cairn`)

Authored in Blender 5.3 (2026-12-30, CC0 1.0) with default smooth shading,
selective sharp rock/masonry creases (`EDGE_SPLIT`), buried hillside skirts
(`origin_at_base: false`, `lift_m: 0.0`), linear `COLOR_0 >= 0.27`, and shared
material textures (`rock_basalt.png`, `deadwood_desert.png`,
`undergrowth_matte.png`, `mat_forged_iron.png`, `mat_desert_wood.png`):

| Id | Script | Tris | Height (m) | Buried (m) | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| `pp_cinder_block_a` | `tools/models/pp_volcanic_rocks.py` | 448 | 3.38 | -1.60 | Angular multi-lobe dark volcanic scoria/ash boulder (`rocks.json`) |
| `pp_cinder_block_b` | `tools/models/pp_volcanic_rocks.py` | 646 | 3.16 | -1.60 | Layered oxidized-scoria lava-crust boulder (`rocks.json`) |
| `pp_basalt_column_a` | `tools/models/pp_volcanic_rocks.py` | 392 | 6.40 | -1.80 | Seven-prism stepped hexagonal columnar-basalt cluster (`rocks.json`) |
| `pp_basalt_column_b` | `tools/models/pp_volcanic_rocks.py` | 504 | 5.65 | -1.80 | Nine-prism sweeping hexagonal basalt colonnade (`rocks.json`) |
| `pp_crater_rim_rock` | `tools/models/pp_volcanic_rocks.py` | 940 | 16.90 | -5.50 | Monumental cleaved volcanic crater-rim basalt buttress (`rocks.json`) |
| `pp_fumarole_vent` | `tools/models/pp_fumarole_vent.py` | 608 | 4.05 | -1.40 | Hydrothermal volcanic vent chimney with sulphur crust (`rocks.json`) |
| `pp_cinder_scrub_a` | `tools/models/pp_cinder_scrub.py` | 1,302 | 1.59 | -0.455 | Gnarled pioneer volcanic ash-field scrub (`undergrowth.json`) |
| `pp_rim_cairn` | `tools/models/pp_rim_cairn.py` | 1,096 | 4.99 | -1.20 | Stacked-basalt crater-rim trail cairn & survey beacon (`rocks.json`) |
| `pp_volcano_hero` | `tools/models/pp_volcano_hero.py` | 13,992 | 376.0 | -100.0 | Sculpted stratovolcano horizon hero massif for `volcanic.json` (calm ash strata + U-encoded carbon-blackened crater soot, `rock_volcano_strata.png`, `rocks.json`) |
| `pp_volcano_desert` | `tools/models/pp_volcano_hero.py` | 13,992 | 376.0 | -100.0 | Desert-reskinned stratovolcano hero massif for `desert.json` (horizontal sandstone/terracotta mesa striping + U-encoded carbon-blackened crater soot, `rock_desert_strata.png`, `rocks.json`) |

Triplanar terrain cliff texture sets (`tools/models/pp_cliff_textures.py`, 1024×1024 seamless albedo + OpenGL normal maps, registered in `ground.json`):
`cliff_granite.png`/`cliff_granite_normal.png`, `cliff_sandstone.png`/`cliff_sandstone_normal.png`,
`cliff_karst.png`/`cliff_karst_normal.png`, and `cliff_basalt.png`/`cliff_basalt_normal.png`.

Previews (`tools/models/previews/`): `pp_cinder_block_a_final.png`,
`pp_cinder_block_b_final.png`, `pp_basalt_column_a_final.png`,
`pp_basalt_column_b_final.png`, `pp_crater_rim_rock_final.png`,
`pp_fumarole_vent_final.png`, `pp_cinder_scrub_a_final.png`,
`pp_rim_cairn_final.png`, `pp_volcano_hero_final.png`,
`pp_volcano_desert_final.png`, `pp_volcanic_rocks.png`, and
`pp_cliff_textures.png` (rendered via `tools/models/render_volcanic_previews.py`).

## Fjord Shelf biome kit (`pp_spruce_*`, `pp_forest_clump_spruce_a`, `pp_cliff_fjord_*`, `pp_fjord_stack_*`, `pp_massif_fjord_wall`, `pp_fjord_hero_wall`, `pp_boathouse`, `pp_turf_*`, `pp_ferry_*`, `pp_harbour_light`)

Authored in Blender 5.3 (2026-12-30, CC0 1.0) with default smooth shading,
selective sharp rock/architecture creases, buried hillside roots/skirts/plinths
and descending doorway sub-stairs (`origin_at_base: false`, `lift_m: 0.0`),
linear `COLOR_0 >= 0.27`, canonical `+X` leeward wind axis on all coastal
spruces, and shared material-named textures (`bark_spruce_coastal.png`,
`foliage_spruce_coastal.png`, `rock_slate_wet.png`, `stone_fjord_ashlar.png`,
`roof_turf_sod.png`, `plaster_fjord_lime.png`, `wood_tar_timber.png`,
`paint_hull_coastal.png`, `glass_harbour_lamp.png`, plus read-only reuse of
`mat_forged_iron.png` and `street_lamp_glass.png`):

| Id | Script | Manifest | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_spruce_1` | `tools/models/pp_spruce_1.py` | `trees.json` | tree_spruce | Dark coastal wind-flagged spruce (`+12.4 m`, buried `-2.2 m`, `+X` leeward) |
| `pp_spruce_2` | `tools/models/pp_spruce_2.py` | `trees.json` | tree_spruce | Broader quay-shade coastal spruce (`+10.6 m`, buried `-2.0 m`, `+X` leeward) |
| `pp_spruce_3` | `tools/models/pp_spruce_3.py` | `trees.json` | tree_spruce | Tall hamlet-spire coastal spruce (`+14.2 m`, buried `-2.4 m`, `+X` leeward) |
| `pp_forest_clump_spruce_a` | `tools/models/pp_forest_clump_spruce_a.py` | `trees.json` | forest_clump | Distant coastal spruce grove composed from `pp_spruce_1/2/3` (`+16.5 m`, buried `-5.2 m`) |
| `pp_cliff_fjord_a` | `tools/models/pp_cliff_fjord_a.py` | `rocks.json` | rock | Wet-slate glacial cliff crease (`+16.4 m`, buried `-5.5 m`; authors `rock_slate_wet.png`) |
| `pp_cliff_fjord_b` | `tools/models/pp_cliff_fjord_b.py` | `rocks.json` | rock | Longer wet-slate cliff shoulder (`+14.8 m`, buried `-5.5 m`) |
| `pp_fjord_stack_a` | `tools/models/pp_fjord_stack_a.py` | `rocks.json` | rock | Soaring cleaved fjord sea stack (`+18.6 m`, buried `-6.4 m` seabed skirt, wet waterline collar) |
| `pp_fjord_stack_b` | `tools/models/pp_fjord_stack_b.py` | `rocks.json` | rock | Broad twin-shoulder fjord sea stack (`+14.2 m`, buried `-6.4 m` seabed skirt) |
| `pp_massif_fjord_wall` | `tools/models/pp_massif_fjord_wall.py` | `rocks.json` | landmark | Glacially carved far-shore fjord wall massif (`+428 m`, `-80 m` buried apron) |
| `pp_fjord_hero_wall` | `tools/models/pp_fjord_hero_wall.py` | `rocks.json` | landmark | Start-cone Norwegian fjord citadel hero wall (`+512 m` facing `-Z`, `-100 m` buried apron) |
| `pp_boathouse` | `tools/models/pp_boathouse.py` | `fjord.json` | building | Tar-timber quay boathouse with waterside boat bay & slipway (`+8.68 m`, `-1.6 m` plinth / `-4.4 m` pilings) |
| `pp_turf_house_a` | `tools/models/pp_turf_house_a.py` | `fjord.json` | building | Nordic turf-roof coastal cottage A (`+6.4 m` ridge, `-1.4 m` plinth & sub-stairs; authors `roof_turf_sod.png`, `plaster_fjord_lime.png`) |
| `pp_turf_house_b` | `tools/models/pp_turf_house_b.py` | `fjord.json` | building | Taller gabled turf-roof fjord cottage with side woodshed (`+7.1 m` ridge, `-1.4 m` plinth & sub-stairs) |
| `pp_turf_bothy` | `tools/models/pp_turf_bothy.py` | `fjord.json` | building | High-shelf wind-hunkered dry-stone & turf bothy with gale tie-stones (`+5.2 m` ridge, `-1.4 m` plinth & sub-stairs) |
| `pp_ferry_pier` | `tools/models/pp_ferry_pier.py` | `fjord.json` | prop | `16.0 × 4.4 m` tar-timber ferry pier with iron bollards, fender dolphins & harbour lantern (`-4.4 m` pilings) |
| `pp_ferry_boat` | `tools/models/pp_ferry_boat.py` | `fjord.json` | prop | Working Nordic coastal fjord ferry with bow loading ramp, wheelhouse & funnel (`+5.44 m`, `-1.8 m` keel; authors `paint_hull_coastal.png`) |
| `pp_harbour_light` | `tools/models/pp_harbour_light.py` | `fjord.json` | landmark | Nordic fjord quay harbour beacon lighthouse (`+14.8 m`, `-1.6 m` plinth & sub-stairs; authors `glass_harbour_lamp.png`) |

## Vineyard Terraces biome kit (`pp_vine_row`, `pp_vine_clump_a`, `pp_cypress_*`, `pp_vineyard_*`)

Authored in Blender 5.3 (2026-12-30, CC0 1.0) with default smooth shading,
selective sharp architectural creases (`EDGE_SPLIT`), buried hillside roots,
terrace skirts, plinths, and descending doorway sub-stairs (`origin_at_base: false`,
`lift_m: 0.0`), linear `COLOR_0 >= 0.27`, opaque geometry (zero alpha cards),
and shared material-named textures (`plaster_warm_wine.png`,
`roof_terracotta_wine.png`, `stone_terrace_ashlar.png`, `wood_vineyard_oak.png`,
`glass_warm_wine.png`, `foliage_vine_leaf.png`, `wood_vine_post.png`,
`bark_cypress.png`, `foliage_cypress.png`, plus read-only `mat_forged_iron.png`):

| Id | Script | Manifest | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_vine_row` | `tools/models/pp_vine_row.py` | `undergrowth.json` | wheat | 6.0 m organic VSP trellised grapevine row (+2.01 m airy arching shoots, 16 multi-lobed inner clusters, 143 anchored shingled 5-lobed 3D leaves, 4 gnarled Y-forked trunks/cordons & spurs, 3 chestnut stakes buried to -0.80 m, sagging drip line & paired catch wires, 10 shouldered 12-berry dusty wine-indigo grape bunches; authors `foliage_vine_leaf.png`, `wood_vine_post.png`) |
| `pp_vine_clump_a` | `tools/models/pp_vine_clump_a.py` | `trees.json` | forest_clump | 5-row organic midground hillside vineyard clump (13.0 × 9.9 m, +2.41 m multi-lobe vine billows & crown tufts, open sunlit trunk zone with tapered chestnut stakes & gnarled trunks buried to -1.40 m, galvanized catch wires, tucked grape accents) |
| `pp_cypress_1` | `tools/models/pp_cypress_1.py` | `trees.json` | tree | Soaring Tuscan Italian cypress (+12.80 m flame column, -2.20 m buried fluted roots; authors `bark_cypress.png`, `foliage_cypress.png`) |
| `pp_cypress_2` | `tools/models/pp_cypress_2.py` | `trees.json` | tree | Broad-shouldered Tuscan Italian cypress (+10.60 m crown with gentle hillside lean & secondary plume, -2.00 m buried roots) |
| `pp_vineyard_house_a` | `tools/models/pp_vineyard_house_a.py` | `vineyard.json` | building | Two-storey wine-village house A (+7.81 m hip roof/chimney, sage shutters, -2.55 m plinth & sub-stairs; authors shared wine architecture maps) |
| `pp_vineyard_house_b` | `tools/models/pp_vineyard_house_b.py` | `vineyard.json` | building | Tall narrow wine-village townhouse B (+8.60 m gable ridge, arched stone loggia, Juliette balcony, -2.55 m plinth & sub-stairs) |
| `pp_vineyard_church` | `tools/models/pp_vineyard_church.py` | `vineyard.json` | building | Wine-village parish church & monumental Tuscan campanile (+19.50 m pyramidal cap, +20.82 m cross, open double-arched belfry, twin bells, -2.80 m plinth & sub-stairs) |
| `pp_vineyard_chapel` | `tools/models/pp_vineyard_chapel.py` | `vineyard.json` | landmark | Hillside descent-bend chapel (+9.40 m open bell-cote cap, +10.18 m cross, hanging bell, rear apse, -2.60 m plinth & sub-stairs) |
| `pp_vineyard_winery` | `tools/models/pp_vineyard_winery.py` | `vineyard.json` | building | Hillside wine estate & cantina (+8.20 m ridge, arched cellar portal, 4 coopered oak barrels with iron hoops, vine-draped timber pergola, -2.60 m plinth & sub-stairs) |
| `pp_vineyard_fountain` | `tools/models/pp_vineyard_fountain.py` | `vineyard.json` | village_prop | Warm terrace-stone village square trough & pillar fountain (+1.85 m finial, turquoise basin water, forged-iron spout & bars, -1.00 m buried footing) |
| `pp_massif_vineyard_hills` | `tools/models/pp_massif_vineyard_hills.py` | `rocks.json` | landmark | Smooth rolling Tuscan wine-country horizon hills (+136 m gentle multi-dome crests, -80 m buried apron, zero snow/cliffs) |
| `pp_ridge_hero_peak` | `tools/models/pp_ridge_hero_peak.py` | `rocks.json` | landmark | Sculpted snow-free limestone escarpment horizon hero massif (+292 m canted citadel crown & offset west crag across a wind-carved col, -100 m flared piedmont apron, `rock_coast_headland.png` read-only) replacing the legacy procedural ridge cone on `vineyard` and `gorge` themes |

## Salt Basin biome kit (`pp_salt_crust`, `pp_playa_cairn`, `pp_salt_works`)

Authored in Blender 5.3 (2026-12-30, CC0 1.0) with default smooth shading,
selective sharp creases (`EDGE_SPLIT`), buried skirts/footings/sub-stairs
(`origin_at_base: false`, `lift_m: 0.0`), linear `COLOR_0 >= 0.27`, opaque
geometry (zero alpha cards), authoring shared `stone_salt_crust.png` and
reusing `rock_sandstone.png`, `mat_desert_sandstone.png`, `mat_desert_wood.png`,
`mat_abandoned_wood.png`, `mat_abandoned_roof.png`, and `mat_forged_iron.png`
read-only:

| Id | Script | Manifest | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_salt_crust` | `tools/models/pp_salt_crust.py` | `rocks.json` | rock | Low 13-plate polygonal Voronoi salt-pan crust field (+0.074 m above ground with raised evaporative rims & recessed crack seams, -0.18 m closed skirt; authors `stone_salt_crust.png`) |
| `pp_playa_cairn` | `tools/models/pp_playa_cairn.py` | `rocks.json` | rock | Tapered 8-stone stacked sandstone playa survey cairn (+1.65 m above ground, salt-dusted flat capstone, -0.80 m buried rubble collar) |
| `pp_salt_works` | `tools/models/pp_salt_works.py` | `redrock.json` | building | Weathered timber salt-harvest shed (+5.40 m ridge, recessed sliding barn door facing -Z, raised loading lip, harvested salt heap, battered sandstone plinth & closed exterior sub-stairs to -1.40 m) |
| `road_salt` | `tools/models/pp_road_salt.py` | `ground.json` | road_texture | 1024×1024 seamless compacted Bonneville salt-crust road albedo + OpenGL tangent-space normal (`road_salt.png`, `road_salt_normal.png`, `tile_m = 4.0`) paired with `road_stylized.gdshader` `road_style == 4` braided tire tracks |

## Harbour Crit biome kit (`pp_harbour_warehouse`, `pp_harbour_crane`, `pp_fish_market`, `pp_harbour_beacon`, `pp_cargo_bollard`, `pp_harbour_lime_1`)

Authored in Blender 5.3 (2026-12-30, CC0 1.0) with default smooth shading,
selective sharp creases (`EDGE_SPLIT`), buried plinths/footings/roots and
descending sub-stairs (`origin_at_base: false`, `lift_m: 0.0`), linear
`COLOR_0 >= 0.27`, opaque geometry (zero alpha cards), authoring shared
`stone_harbour_brick.png`, `stone_harbour_quay.png`, `wood_harbour_timber.png`,
`roof_harbour_corrugated.png`, `bark_lime.png`, and `foliage_lime.png`, and
reusing `mat_forged_iron.png`, `street_lamp_glass.png`, `glass_harbour_lamp.png`,
and `plaster_coast_hut.png` read-only:

| Id | Script | Manifest | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_harbour_warehouse` | `tools/models/pp_harbour_warehouse.py` | `harbour.json` | building | Working coastal harbour warehouse (+13.40 m ridge, granite quoins, raised loading dock & street entrance sub-stairs to -1.80 m) |
| `pp_harbour_crane` | `tools/models/pp_harbour_crane.py` | `harbour.json` | prop | East Mole lattice cargo crane weenie (+28.50 m jib head, slewing cab, sheaves, hook block, counterweight, buried pad & rail stubs to -2.00 m) |
| `pp_fish_market` | `tools/models/pp_fish_market.py` | `harbour.json` | building | Open-bay brick & timber covered fish market hall (+9.81 m ridge, four quay-facing bays, hanging rails, stall curb, buried plinth & sub-stairs to -1.60 m) |
| `pp_harbour_beacon` | `tools/models/pp_harbour_beacon.py` | `harbour.json` | prop | Short utilitarian mole-head navigation beacon (+9.60 m finial, battered quay-stone & brick shaft with iron tie bands, cantilevered iron gallery & ladder, glowing octagonal lantern, buried footing & sub-stairs to -1.40 m) |
| `pp_cargo_bollard` | `tools/models/pp_cargo_bollard.py` | `harbour.json` | prop | Stout cast-iron harbour mooring bollard (+1.05 m mushroom head with mooring horns, hawser waist, cast gusset ribs, bolted collar, buried quay-stone stem to -0.80 m) |
| `pp_harbour_lime_1` | `tools/models/pp_harbour_lime_1.py` | `trees.json` | tree_broadleaf | Temperate small-leaved harbour street, dock, and hillside lime tree (+12.80 m upright domed oval crown of 16 opaque leaf cushions, fluted trunk and 6 flared buttress roots buried to -2.20 m; authors `bark_lime.png` & `foliage_lime.png`) |

## Norwegian fjord kit (`pp_fjord_*`)

Authored in Blender (2027-01-01, CC0 1.0) on the shared helpers in
`tools/models/pp_fjord_kit.py`. One mesh per asset, buried footings and keels
(`origin_at_base: false`, `lift_m: 0.0`), linear `COLOR_0 >= 0.27`, and opaque
geometry. Authors `wood_cladding_nordic.png`, `roof_slate_nordic.png`, `stone_drystone_gneiss.png`, `straw_hay_dried.png`, `wood_log_weathered.png`, `foliage_nordic_leaf.png`, `foliage_nordic_needle.png`, `rock_gneiss_lichen.png`, `paint_nordic_swatches.png`, and reuses existing bark, timber, turf, stone, and
plaster textures from this pack. See `docs/courses/fjord-kit.md`.

| Id | Script | Manifest | Kind | Notes |
| --- | --- | --- | --- | --- |
| `pp_fjord_farmhouse` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | White two-storey Norwegian farmhouse with porch. |
| `pp_fjord_house_red` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Falu-red timber house with cross gable. |
| `pp_fjord_house_ochre` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Tall ochre merchant house, gable to the front. |
| `pp_fjord_cottage_blue` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Blue timber cottage with dormer. |
| `pp_fjord_cottage_sage` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Sage timber cottage with red roof. |
| `pp_fjord_barn` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Red låve barn on a stone byre with hay ramp. |
| `pp_fjord_stabbur` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Raised log storehouse with turf roof. |
| `pp_fjord_cabin` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Turf-roofed log cabin with veranda. |
| `pp_fjord_seter` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Summer-farm log hut with turf roof. |
| `pp_fjord_hay_barn` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Weathered grey field hay barn. |
| `pp_fjord_stave_church` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Tiered stave church with dragon heads. |
| `pp_fjord_church` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | White wooden parish church with copper spire. |
| `pp_fjord_hotel` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Grand white fjord hotel with tower and verandas. |
| `pp_fjord_lodge` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Viewpoint café with glass front and cantilevered terrace. |
| `pp_fjord_mill` | `tools/models/pp_fjord_houses.py` | `fjord.json` | building | Log stream mill with overshot wheel on +X. |
| `pp_fjord_rorbu` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | building | Red fisherman's cabin on piles; waterline at 0, deck toward the water. |
| `pp_fjord_rorbu_ochre` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | building | Ochre fisherman's cabin on piles; waterline at 0. |
| `pp_fjord_naust` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | building | Stone and timber boathouse with slipway; waterline at 0. |
| `pp_fjord_brygge` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | building | Row of gabled wharf warehouses; waterline at 0. |
| `pp_fjord_pier` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Timber T-jetty running out along -Z; waterline at 0. |
| `pp_fjord_ferry_quay` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Ferry berth with linkspan; deck 3 m above the waterline. |
| `pp_fjord_light` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Small red and white harbour light on a cairn. |
| `pp_fjord_rowboat` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Clinker færing rowboat. |
| `pp_fjord_rowboat_green` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Green clinker rowboat. |
| `pp_fjord_sjark` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | White coastal fishing boat. |
| `pp_fjord_sjark_blue` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Blue coastal fishing boat. |
| `pp_fjord_ferry` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Double-ended car ferry. |
| `pp_fjord_steamer` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Coastal express ship. |
| `pp_fjord_sailboat` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Sloop under sail. |
| `pp_fjord_longship` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Clinker longship with striped sail. |
| `pp_fjord_kayak` | `tools/models/pp_fjord_harbour.py` | `fjord.json` | prop | Sea kayak. |
| `pp_fjord_spruce` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_conifer | Norway spruce with drooping whorls. |
| `pp_fjord_spruce_tall` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_conifer | Tall narrow Norway spruce. |
| `pp_fjord_spruce_young` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_conifer | Young Norway spruce. |
| `pp_fjord_pine` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_conifer | Scots pine with a flat clumped crown. |
| `pp_fjord_birch` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_broadleaf | Downy birch. |
| `pp_fjord_birch_multi` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_broadleaf | Multi-stem mountain birch. |
| `pp_fjord_alder` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_broadleaf | Grey alder. |
| `pp_fjord_rowan` | `tools/models/pp_fjord_nature.py` | `fjord.json` | tree_broadleaf | Rowan in berry. |
| `pp_fjord_juniper` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Juniper scrub. |
| `pp_fjord_willow` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Willow thicket. |
| `pp_fjord_fern` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Bracken fern. |
| `pp_fjord_grass` | `tools/models/pp_fjord_nature.py` | `fjord.json` | grass | Meadow grass tuft. |
| `pp_fjord_lupins` | `tools/models/pp_fjord_nature.py` | `fjord.json` | flower | Garden lupins gone wild. |
| `pp_fjord_fireweed` | `tools/models/pp_fjord_nature.py` | `fjord.json` | flower | Rosebay willowherb. |
| `pp_fjord_meadow_flowers` | `tools/models/pp_fjord_nature.py` | `fjord.json` | flower | Buttercups and daisies. |
| `pp_fjord_heather` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Heather cushions. |
| `pp_fjord_boulder` | `tools/models/pp_fjord_nature.py` | `fjord.json` | rock | Mossy glacial boulder. |
| `pp_fjord_boulder_slab` | `tools/models/pp_fjord_nature.py` | `fjord.json` | rock | Low glacial slab. |
| `pp_fjord_boulder_group` | `tools/models/pp_fjord_nature.py` | `fjord.json` | rock | Group of glacial stones. |
| `pp_fjord_erratic` | `tools/models/pp_fjord_nature.py` | `fjord.json` | rock | Large glacial erratic. |
| `pp_fjord_log` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Fallen weathered trunk. |
| `pp_fjord_stump` | `tools/models/pp_fjord_nature.py` | `fjord.json` | bush | Cut stump. |
| `pp_fjord_hesje` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Hay drying rack. |
| `pp_fjord_bales` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Stack of wrapped silage bales. |
| `pp_fjord_bale` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Wrapped silage bale. |
| `pp_fjord_flag` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Norwegian flag on a pole. |
| `pp_fjord_cairn` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Stone waymarking cairn. |
| `pp_fjord_fish_rack` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Stockfish drying rack. |
| `pp_fjord_bench` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Bench. |
| `pp_fjord_picnic` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Picnic table. |
| `pp_fjord_lamp` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Street lamp. |
| `pp_fjord_crates` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Fish crates, barrels, and net. |
| `pp_fjord_lifebuoy` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Lifebuoy post. |
| `pp_fjord_woodpile` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Stacked firewood. |
| `pp_fjord_skigard` | `tools/models/pp_fjord_props.py` | `fjord.json` | fence | Roundpole fence, 6 m along X. |
| `pp_fjord_mailbox` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Row of rural mailboxes. |
| `pp_fjord_bus_stop` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Timber bus shelter. |
| `pp_fjord_viewpoint` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Cantilevered lookout deck reaching toward -Z. |
| `pp_fjord_tent` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Orange tent. |
| `pp_fjord_tent_green` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Green tent. |
| `pp_fjord_tractor` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Farm tractor. |
| `pp_fjord_car` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Parked estate car. |
| `pp_fjord_car_white` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Parked white car. |
| `pp_fjord_car_red` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Parked red car. |
| `pp_fjord_camper` | `tools/models/pp_fjord_props.py` | `fjord.json` | prop | Camper van. |
| `pp_fjord_hedge` | `tools/models/pp_fjord_props.py` | `fjord.json` | bush | Garden hedge, 7 m along X. |
| `pp_fjord_planter` | `tools/models/pp_fjord_props.py` | `fjord.json` | village_prop | Flower planter. |
