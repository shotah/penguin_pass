# Fjord kit

The Norwegian buildings, boats, trees, and props used on
[Fjord Shelf](fjord-shelf.md). Every mesh is original CC0 work in
`godot/assets/penguin-pass/` and is registered in
`godot/assets/manifests/fjord.json`.

The cliffs themselves are terrain. See
[trough.md](../trough.md).

## Building the kit

`tools/models/pp_fjord_kit.py` holds the shared modelling helpers, materials,
textures, export, manifest registration, and preview sheets. Each family has
one script:

```sh
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_houses.py"
```

Pass asset ids after `--` to rebuild only those. Set `NOPREVIEW=1` to skip the
contact sheet in `tools/models/previews/`.

- One mesh per asset, 1 unit = 1 metre, `origin_at_base: false`, `lift_m: 0.0`.
- `COLOR_0` carries shading and stays at or above 0.27 linear.
- All geometry is opaque.
- Painted cladding shares one neutral board texture tinted per material.
  Small accents sample `paint_nordic_swatches.png`.
- Textures made by the kit: `wood_cladding_nordic.png`, `roof_slate_nordic.png`, `stone_drystone_gneiss.png`, `straw_hay_dried.png`, `wood_log_weathered.png`, `foliage_nordic_leaf.png`, `foliage_nordic_needle.png`, `rock_gneiss_lichen.png`, `paint_nordic_swatches.png`. Delete one to have the next run repaint it.

Buildings and props are placed by `courses/fjord_shelf/dress.rs`. Trees,
undergrowth, and boulders are scattered by `godot/themes/fjord.json`.

## Buildings

`tools/models/pp_fjord_houses.py`. Front doors face −Z. Foundations run below the origin so houses sit into a slope. The mill wheel is on +X and its flume feeds in from −Z.

![Buildings](../../tools/models/previews/pp_fjord_houses.png)

| Id | Kind | Model |
| --- | --- | --- |
| `pp_fjord_farmhouse` | building | White two-storey Norwegian farmhouse with porch. |
| `pp_fjord_house_red` | building | Falu-red timber house with cross gable. |
| `pp_fjord_house_ochre` | building | Tall ochre merchant house, gable to the front. |
| `pp_fjord_cottage_blue` | building | Blue timber cottage with dormer. |
| `pp_fjord_cottage_sage` | building | Sage timber cottage with red roof. |
| `pp_fjord_barn` | building | Red låve barn on a stone byre with hay ramp. |
| `pp_fjord_stabbur` | building | Raised log storehouse with turf roof. |
| `pp_fjord_cabin` | building | Turf-roofed log cabin with veranda. |
| `pp_fjord_seter` | building | Summer-farm log hut with turf roof. |
| `pp_fjord_hay_barn` | building | Weathered grey field hay barn. |
| `pp_fjord_stave_church` | building | Tiered stave church with dragon heads. |
| `pp_fjord_church` | building | White wooden parish church with copper spire. |
| `pp_fjord_hotel` | building | Grand white fjord hotel with tower and verandas. |
| `pp_fjord_lodge` | building | Viewpoint café with glass front and cantilevered terrace. |
| `pp_fjord_mill` | building | Log stream mill with overshot wheel on +X. |

## Waterfront and boats

`tools/models/pp_fjord_harbour.py`. The origin is the waterline. Buildings face the water and boats point their bows toward −Z.

![Waterfront and boats](../../tools/models/previews/pp_fjord_harbour.png)

| Id | Kind | Model |
| --- | --- | --- |
| `pp_fjord_rorbu` | building | Red fisherman's cabin on piles; waterline at 0, deck toward the water. |
| `pp_fjord_rorbu_ochre` | building | Ochre fisherman's cabin on piles; waterline at 0. |
| `pp_fjord_naust` | building | Stone and timber boathouse with slipway; waterline at 0. |
| `pp_fjord_brygge` | building | Row of gabled wharf warehouses; waterline at 0. |
| `pp_fjord_pier` | prop | Timber T-jetty running out along -Z; waterline at 0. |
| `pp_fjord_ferry_quay` | prop | Ferry berth with linkspan; deck 3 m above the waterline. |
| `pp_fjord_light` | prop | Small red and white harbour light on a cairn. |
| `pp_fjord_rowboat` | prop | Clinker færing rowboat. |
| `pp_fjord_rowboat_green` | prop | Green clinker rowboat. |
| `pp_fjord_sjark` | prop | White coastal fishing boat. |
| `pp_fjord_sjark_blue` | prop | Blue coastal fishing boat. |
| `pp_fjord_ferry` | prop | Double-ended car ferry. |
| `pp_fjord_steamer` | prop | Coastal express ship. |
| `pp_fjord_sailboat` | prop | Sloop under sail. |
| `pp_fjord_longship` | prop | Clinker longship with striped sail. |
| `pp_fjord_kayak` | prop | Sea kayak. |

## Nature

`tools/models/pp_fjord_nature.py`. Trees stand upright so scatter can spin them. Foliage is opaque with bent normals, so each crown lights as one soft volume.

![Nature](../../tools/models/previews/pp_fjord_nature.png)

| Id | Kind | Model |
| --- | --- | --- |
| `pp_fjord_spruce` | tree_conifer | Norway spruce with drooping whorls. |
| `pp_fjord_spruce_tall` | tree_conifer | Tall narrow Norway spruce. |
| `pp_fjord_spruce_young` | tree_conifer | Young Norway spruce. |
| `pp_fjord_pine` | tree_conifer | Scots pine with a flat clumped crown. |
| `pp_fjord_birch` | tree_broadleaf | Downy birch. |
| `pp_fjord_birch_multi` | tree_broadleaf | Multi-stem mountain birch. |
| `pp_fjord_alder` | tree_broadleaf | Grey alder. |
| `pp_fjord_rowan` | tree_broadleaf | Rowan in berry. |
| `pp_fjord_juniper` | bush | Juniper scrub. |
| `pp_fjord_willow` | bush | Willow thicket. |
| `pp_fjord_fern` | bush | Bracken fern. |
| `pp_fjord_grass` | grass | Meadow grass tuft. |
| `pp_fjord_lupins` | flower | Garden lupins gone wild. |
| `pp_fjord_fireweed` | flower | Rosebay willowherb. |
| `pp_fjord_meadow_flowers` | flower | Buttercups and daisies. |
| `pp_fjord_heather` | bush | Heather cushions. |
| `pp_fjord_boulder` | rock | Mossy glacial boulder. |
| `pp_fjord_boulder_slab` | rock | Low glacial slab. |
| `pp_fjord_boulder_group` | rock | Group of glacial stones. |
| `pp_fjord_erratic` | rock | Large glacial erratic. |
| `pp_fjord_log` | bush | Fallen weathered trunk. |
| `pp_fjord_stump` | bush | Cut stump. |

## Props

`tools/models/pp_fjord_props.py`. The origin is on the ground, the front faces −Z, and long pieces run along X.

![Props](../../tools/models/previews/pp_fjord_props.png)

| Id | Kind | Model |
| --- | --- | --- |
| `pp_fjord_hesje` | prop | Hay drying rack. |
| `pp_fjord_bales` | prop | Stack of wrapped silage bales. |
| `pp_fjord_bale` | prop | Wrapped silage bale. |
| `pp_fjord_flag` | prop | Norwegian flag on a pole. |
| `pp_fjord_cairn` | prop | Stone waymarking cairn. |
| `pp_fjord_fish_rack` | prop | Stockfish drying rack. |
| `pp_fjord_bench` | village_prop | Bench. |
| `pp_fjord_picnic` | village_prop | Picnic table. |
| `pp_fjord_lamp` | village_prop | Street lamp. |
| `pp_fjord_crates` | village_prop | Fish crates, barrels, and net. |
| `pp_fjord_lifebuoy` | village_prop | Lifebuoy post. |
| `pp_fjord_woodpile` | village_prop | Stacked firewood. |
| `pp_fjord_skigard` | fence | Roundpole fence, 6 m along X. |
| `pp_fjord_mailbox` | village_prop | Row of rural mailboxes. |
| `pp_fjord_bus_stop` | village_prop | Timber bus shelter. |
| `pp_fjord_viewpoint` | prop | Cantilevered lookout deck reaching toward -Z. |
| `pp_fjord_tent` | prop | Orange tent. |
| `pp_fjord_tent_green` | prop | Green tent. |
| `pp_fjord_tractor` | prop | Farm tractor. |
| `pp_fjord_car` | prop | Parked estate car. |
| `pp_fjord_car_white` | prop | Parked white car. |
| `pp_fjord_car_red` | prop | Parked red car. |
| `pp_fjord_camper` | prop | Camper van. |
| `pp_fjord_hedge` | bush | Garden hedge, 7 m along X. |
| `pp_fjord_planter` | village_prop | Flower planter. |

## Earlier kit

The first Fjord Shelf meshes (`pp_spruce_*`, `pp_forest_clump_spruce_a`,
`pp_cliff_fjord_*`, `pp_fjord_stack_*`, `pp_massif_fjord_wall`,
`pp_fjord_hero_wall`, `pp_boathouse`, `pp_turf_*`, `pp_ferry_*`,
`pp_harbour_light`) remain in the pack with their own scripts. The rebuilt
course does not place them. `godot/themes/fjord.json` still names the horizon
walls and the old landmark kits, which only apply to a course that uses the
`fjord` theme without a `trough`.
