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
future jungle or warm-coast themes (`kind: tree_jungle` in `manifest.json`):
`pp_jungle_1` buttressed kapok (3,570 triangles, roots −2.8 m),
`pp_jungle_2` curved coconut palm (2,796 triangles, −2.2 m root bulb),
`pp_jungle_3` strangler fig / banyan (3,374 triangles, aerial props −2.5 m),
`pp_jungle_4` banana-palmetto understory (2,332 triangles, −1.8 m);
all `origin_at_base: false`, `lift_m: 0.0`.

- `textures/jungle_bark.png` (512×512 fibrous tropical bark).
- `textures/jungle_foliage.png` (512×512 opaque jungle canopy cushions).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle.py"
```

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

## Cliff outcrops (`pp_cliff_granite_a`, `pp_cliff_granite_b`, `pp_cliff_sandstone_a`)

Exported from `tools/models/pp_rocks.py` as large buttress shapes (464–632
triangles, −5.5 m buried skirts). Alpine and desert themes place them on sparse
high-slope cliff scatter layers.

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
`manifest.json` as `kind: bridge`.

## `pp_mount_penguin`

`tools/models/pp_mount_penguin.py` — high-resolution 190 m snow-covered alpine
granite cliff shaped like a penguin head (16,306 triangles, crown +145 m above
datum, −45.0 m buried bedrock skirt and rear mountain-insertion mass for
embedding into course mountains). Self-contained 1024×1024 `mount_penguin_rock.png`.
`kind: landmark`; `origin_at_base: false`, `lift_m: 0.0`.

## Arcade fish (`pp_fish`, `pp_fish_gold`)

`tools/models/pp_fish.py` — faceted origami collectible meshes (162 and 226
triangles) with `vertex_color_use_as_albedo: true`. Loaded by `FishSchool` via
`catalog.prop`.

## Road props and segment arches

`tools/models/pp_road_props.py` — `pp_milestone`, `pp_delineator`,
`pp_segment_arch`, and `pp_finish_arch` (buried footings, `origin_at_base:
false`, `lift_m: 0.0`). Segment arches pair with `pp-godot/src/banners.rs`;
posts upload via `upload_posts` in `world/upload.rs`.

## Alpine village kit

Modular 1:1 m Blender village from `pp_houses.py`, `pp_church.py`,
`pp_farmhouse.py`, `pp_winery.py`, `pp_village_props.py`, and `pp_start_arch.py`:

- `pp_start_arch` — course start gantry (also on Penguin Pass km 0).
- `pp_house_1`, `pp_house_2` — lane houses.
- `pp_church`, `pp_farmhouse`, `pp_winery` — square anchor and farm buildings.
- `pp_stone_wall` — 6.0 m tileable wall module.
- `pp_fountain` — plaza centrepiece.

The `village` landmark in `landmarks.rs` lays a lane along Z = −24..+24 m with
alternating houses at ±12.5 m, church at Z = 32 m, fountain at Z = 4 m, and
stone-wall flanks at X = ±5.5 m.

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

- `pp_fence` (402 triangles, exact `4.00 m` modular X span `-2.00..+2.00 m`,
  `+1.12 m` above ground, `-0.80 m` buried post roots, `origin_at_base: false`,
  `lift_m: 0.0`).
- `pp_fence_post` (78 triangles, `~0.20 × 0.20 m` chamfered corner/gateway post,
  `+1.22 m` pyramid cap, `-0.80 m` buried root, `origin_at_base: false`,
  `lift_m: 0.0`).
- `textures/fence_timber.png` (256×256 seamless matte weathered larch/cedar).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fence.py"
```

Preview: `tools/models/previews/pp_fence.png`.
## Farm & alpine animals (`pp_cow_holstein`, `pp_cow_brown`, `pp_sheep`, `pp_pig`)

`tools/models/pp_animals.py` (Blender 5.3, 2026-12-04) builds four sculpted
faceted pasture animals as seven-part rigid glTFs (`Body`, `Head`, `Tail`,
`LegFL`, `LegFR`, `LegBL`, `LegBR`) with joint pivot translations preserved in
glTF Y-up space (facing glTF `-Z`, standing hooves at `Y = 0.0`,
`origin_at_base: true`, `lift_m: 0.0`):

- `pp_cow_holstein` — Holstein dairy cow (1,324 triangles, `0.69 × 1.50 × 2.24 m`):
  asymmetric charcoal-slate patches on dairy cream, rosy-tan muzzle, ivory-tan
  horns, cupped ears, udder with 4 teats, alpine leather collar and brass cowbell.
- `pp_cow_brown` — Alpine Swiss Brown / Simmental cow (1,324 triangles,
  `0.69 × 1.50 × 2.24 m`): warm chestnut/caramel hide, creamy white facial blaze,
  belly, lower stockings, and tail tuft, brass alpine cowbell.
- `pp_sheep` — chunky woolly alpine sheep (1,440 triangles, `0.60 × 0.81 × 1.18 m`):
  layered overlapping `subdivisions=2` faceted ivory-cream wool cushions,
  charcoal-brown face, drooping ears, forehead wool cap, slender legs, and
  stubby woolly tail.
- `pp_pig` — stocky farm pig (846 triangles, `0.50 × 0.69 × 1.20 m`): plump
  faceted barrel torso in warm dusty terracotta-pink, upturned snout disc with
  recessed nostrils, forward-folding floppy ears, dark split-hoof trotters, and
  3D corkscrew curly tail.
- `textures/animal_coat.png` (512×512 shared subtle neutral matte coat grain).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py"
```

Previews: `tools/models/previews/pp_animals_lineup.png`,
`pp_animals_detail.png`, `pp_animals_poses.png`.

## Roadside cheering fans (`pp_fan_alpine`, `pp_fan_jersey`, `pp_fan_hiker`, `pp_fan_winter`, `pp_fan_casual`)

`tools/models/pp_fans_base.py` and `tools/models/pp_fans.py` (Blender 5.3,
2026-12-04) build five sculpted stylized roadside spectators as five-part rigid
glTFs (`Legs`, `Torso`, `Head`, `ArmL`, `ArmR`) with joint pivot translations
preserved in glTF Y-up space (facing glTF `-Z`, standing shoe soles at
`Y = 0.0`, `kind: crowd`, `origin_at_base: true`, `lift_m: 0.0`):

- `pp_fan_alpine` — classic alpine cycling fan (2,384 triangles,
  `0.668 × 1.787 × 0.301 m`): forest-pine quilted puffy jacket, warm cream knit
  scarf, sun-gold ribbed knit beanie, charcoal trousers, tan boots, and brass
  alpine cowbell with leather strap & clapper in right hand.
- `pp_fan_jersey` — cycling super-fan (1,752 triangles,
  `1.006 × 1.781 × 0.294 m`): fitted ember-orange mountain jersey with cream
  chest stripe, navy athletic shorts, cream cycling socks, slate sneakers,
  navy/ember cycling cap, and wooden-pole sun-gold/ember triangular race pennant
  flag.
- `pp_fan_hiker` — alpine hiker spectator (1,928 triangles,
  `0.563 × 1.667 × 0.426 m`): glacier-teal windbreaker with high collar,
  sculpted warm-ochre alpine daypack with shoulder straps, olive-khaki trekking
  pants, dark hiking boots, dark-chestnut hair with faceted ponytail, and empty
  clapping/waving hands.
- `pp_fan_winter` — mountain-pass winter fan (2,176 triangles,
  `0.841 × 1.918 × 0.313 m`): crimson-berry mid-hip winter parka with warm
  cream fleece collar trim, dark slate trousers, dark brown boots, navy knit
  bobble hat with cream pom-pom, and hand-held cream cardboard cheer sign with
  navy & sun-gold chevron.
- `pp_fan_casual` — sunny valley villager fan (2,004 triangles,
  `0.596 × 1.721 × 0.407 m`): ochre-mustard cardigan with cream shirt collar &
  V-neck insert, slate-denim trousers, brown shoes, wide-brim woven sun hat with
  navy hatband ribbon, and empty clapping/waving hands.
- `textures/fan_fabric.png` (512×512 shared subtle neutral matte fabric/knit
  grain).

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fans.py"
```

Previews: `tools/models/previews/pp_fans_lineup.png`,
`pp_fans_detail.png`, `pp_fans_poses.png`.
