# Penguin Pass original meshes

- Author: Penguin Pass (generated assets)
- Licence: CC0 1.0 Universal, https://creativecommons.org/publicdomain/zero/1.0/
- The pack's own notice is `LICENSE.txt` in this directory.
- Generated: 2026-11-29

## `pp_boulder_*` (granite, sandstone, basalt)

One mesh (`pp_boulder`) is built by `tools/models/pp_boulder.py` and exported
three times:

- `models/pp_boulder_granite.gltf`
- `models/pp_boulder_sandstone.gltf`
- `models/pp_boulder_basalt.gltf`

The shape is a weathered boulder: wider at the base, narrower at the crown,
with a smooth subdivided surface. The three files share that geometry. The type is the
albedo, not a tint:

- `textures/boulder_granite.png` resamples stone-coloured pixels from
  Quaternius `Rocks_Diffuse.png`. The green in that atlas is empty background
  and is left out.
- `textures/boulder_sandstone.png` recolours that grain into thin horizontal beds.
- `textures/boulder_basalt.png` is the dark face, with soft round pits.

Vertex colours darken undersides and warm the base. Godot multiplies them
with the albedo. Alpine scatters granite and basalt. Desert scatters
sandstone and granite.

Rerun:

```text
flatpak run org.blender.Blender --background --python tools/models/pp_boulder.py
```

Previews are written under `tools/models/previews/` (`pp_boulder_granite.png`,
`pp_boulder_sandstone.png`, `pp_boulder_basalt.png`, and
`pp_boulder_types.png`).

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