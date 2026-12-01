# Penguin Pass original meshes

- Author: Penguin Pass (generated assets)
- Licence: CC0 1.0 Universal, https://creativecommons.org/publicdomain/zero/1.0/
- The pack's own notice is `LICENSE.txt` in this directory.
- Generated: 2026-11-29

## `pp_pine_1` .. `pp_pine_5` (5 alpine conifers)

`tools/models/pp_pines.py` (Blender 5.3, generated 2026-12-01) builds five
stylized alpine conifers (`pp_pine_1` compact 7.55 m, `pp_pine_2` low-skirted
7.65 m, `pp_pine_3` high-legged 7.65 m, `pp_pine_4` tall hero 10.4 m,
`pp_pine_5` wind-swept 9.0 m; 849–1,169 triangles each, origin flush on Z = 0
with 5-lobe root buttresses):

- `textures/pine_bark.png` (512×512 seamless furrowed reddish-cinnamon bark).
- `textures/pine_bough.png` (512×512 RGBA feathered pine-bough spray cutout
  with RGB dilation into transparent pixels so mipmaps do not halo dark).

Both textures are self-contained procedural CC0 images. Trunks and dead lower
branches use opaque single-sided `Bark_Pine`; curved, V-tented bough fronds use
double-sided alpha-cutout `Leaves_Pine` (triggers Godot's `LAMBERT_WRAP`
foliage pass) with per-vertex `COLOR_0` inner-crown AO and sunlit outer tips.
Scattered on `alpine.json`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pines.py" -- --export
```

Previews: `tools/models/previews/pp_pines_lineup.png` and
`tools/models/previews/pp_pines_detail.png`.

## `pp_rock_*` (6 shapes × granite, sandstone, basalt)

`tools/models/pp_rocks.py` (Blender 5.3, generated 2026-12-01) builds six
angular fracture-plane rock archetypes (`block_a`, `block_b`, `crag`, `slab`,
`cluster`, `cobble`) and exports each in three biome textures (18 glTFs total,
164–308 triangles each, flush flat base at Z = 0):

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