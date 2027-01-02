# Blender assets

How Penguin Pass authors a static mesh in Blender and gets it into the
game. Read [art-direction.md](art-direction.md) first for visual style, palette,
and silhouette rules; this file covers the Blender-to-Godot technical pipeline.
Read this before generating a bush, a rock, a conifer, a windmill, or any
other prop. The worked examples are the angular rock family in
[`tools/models/pp_rocks.py`](../tools/models/pp_rocks.py), the alpine conifers
in [`tools/models/pp_pines.py`](../tools/models/pp_pines.py), the sage in
[`tools/models/pp_bush.py`](../tools/models/pp_bush.py), the bridge in
[`tools/models/pp_bridge.py`](../tools/models/pp_bridge.py), and the alpine
refuge hut in [`tools/models/pp_hut.py`](../tools/models/pp_hut.py). Pack rules,
licences, and the manifest live in [assets.md](assets.md).

Contributors and authors pairing with an AI assistant start at
[contribute-models.md](contribute-models.md).

Blender authors every rigid static prop—trees, foliage, rocks, buildings,
bridges, Mount Penguin, fish (`pp_fish.py`), start/segment/finish arches, and
roadside markers (`pp_road_props.py`)—and Godot only loads the glTFs. Rust
only builds geometry that deforms to the course spline (terrain, road ribbon,
curve guard rails), the 22-part IK rider (`pp-rider`), and dynamic `Label3D`
text.

> **Model authoring rule (in-repo agents):** `grok-5-beta-high` authors or
> modifies 3D models (`tools/models/*.py`, procedural geometry, or textures),
> including rider, human, and crowd meshes (`pp_riders.py`, `pp_people_base.py`,
> `pp_fans_base.py`, `pp_rider_*`, `pp_bike_*`, `pp_fan_*`).
> Composer (`composer-2.5` / `composer-2.5-fast`) and every other model that
> is not the assigned one hand visual slices to the assigned slug.

> **Stylized exaggeration (flare, height, contrast):** Read the **Heroic
> exaggeration — video game, not real life** block in
> [art-direction.md](art-direction.md). In Blender, push past literal CAD where
> it helps readability: **+15–30%** taller vertical proportions on hero trees,
> spires, and cliff stacks; flare buttress roots, eaves, and outer silhouettes
> boldly; widen bevels, chamfers, mortar joints, and bark furrows so edges read
> at 1280×800; paint stronger sunlit-top vs shaded-underside `COLOR_0` and
> texture hue/value steps (bark vs foliage, brick vs grout) while keeping linear
> `COLOR_0 >= 0.27` (sRGB `>= 0.55`) and albedo luminance `0.18..0.88`.

> **Smoothing by default (less obvious polygons):** Apply **smooth shading
> (`face.smooth = True`) by default** to every new or revised Blender mesh so
> raw triangle grids and obvious polygon facets do not show through. Pair
> smooth shading with clean topology, gentle chamfers/bevels, and **selective
> sharp creases** (`edge.smooth = False` + `EDGE_SPLIT` on intentional hard
> corners such as masonry edges, roof eaves, structural rock arêtes, or beak
> seams at `~40°–55°`). Evaluate vertex colours (`COLOR_0`) smoothly from
> continuous position/normal fields rather than random per-face jitter so
> curved and heroic surfaces stay velvety and graphic instead of looking like
> flat-shaded triangle confetti. Reserve hard flat shading (`face.smooth = False`)
> strictly for genuinely planar hard-surface faces (sign boards, cut masonry
> slabs) where smooth interpolation would bend a flat plane.

> **Shared material textures (name the material, not the asset):** Name every
> reusable texture in `godot/assets/penguin-pass/textures/` after the **surface
> material** (`<material>_<variant>.png`, e.g. `stone_granite_ashlar.png`,
> `wood_weathered_cedar.png`, `plaster_warm_cream.png`, `roof_terracotta_tile.png`,
> `bark_palm_date.png`), **never** after the building, item, or variant that uses
> it (never `lookout_tower_stone.png`, `adobe_house_1_wood.png`,
> `palm_oasis_2_bark.png`, etc.). Always check `godot/assets/penguin-pass/textures/`
> first and reuse an existing material texture (varying warmth/age via `COLOR_0`
> where appropriate) before generating a new PNG. See [Textures](#textures).

## Where a new prop goes

| What | Path |
| --- | --- |
| Generator, the source of truth | `tools/models/<name>.py` |
| Turntable and contact-sheet PNGs | `tools/models/previews/` |
| glTF, external textures | `godot/assets/penguin-pass/models/`, `godot/assets/penguin-pass/textures/` |
| Licence and provenance | `LICENSE.txt` and `SOURCE.md` in the pack directory |
| Library index | one row in the matching family file under `godot/assets/manifests/` |
| Credits | a row in [assets.md](assets.md) |

Do not add the id to a theme until the pictures look right. Do not write
`.import` files or anything under `godot/.godot/`. Keep glTF. Do not also
commit FBX or OBJ.

Original meshes made for this game are CC0, same as rule 9 in `AGENTS.md`.
`SOURCE.md` names the script, the Blender version, and the date. If a
texture is resampled from a pack already in the library, name that pack.
Do not copy the pack's licence file.

## The file the game accepts

`crates/pp-godot/src/assets.rs` prefers an imported `PackedScene` when
the live `.import` sidecar is `importer="scene"`, and falls back to
`GLTFDocument` when the sidecar is missing, `keep`, or the import fails.
It deserializes `id`, `kind`, `path`, `lift_m`, `maps`, and `tile_m`. The
other manifest keys are records for us. The manifest array is `assets`,
not `objects`. Generate sidecars in the project that loads them with
[`tools/import-assets.sh`](../tools/import-assets.sh). Do not commit
`.import` files.

- Blender is Z-up. The glTF exporter's default Y-up conversion is what the
  game expects. Build in Blender Z. Do not also rotate the node.
- 1 unit is 1 metre. Apply transforms so the exported node has no
  translation, rotation, or scale.
- **`Z = 0.0` is the nominal ground line, NOT the bottom of the mesh.** Every
  grounded hillside prop (trees, bushes, rocks, cliffs, buildings, walls,
  fences, arches, and roadside posts) MUST extend a solid buried root, bedrock
  skirt, or masonry foundation below Blender `Z = 0.0` (`glTF Y = 0.0`) so it
  never floats on 30–35° alpine slopes. Record `origin_at_base: false` and
  `lift_m: 0.0` in the matching `godot/assets/manifests/<family>.json` row (never set `lift_m` to shift
  the buried root up!). Measure the glTF bounds from the file; do not guess
  them.
- One mesh (or one clean material per surface like `Bark_Pine` + `Leaves_Pine`,
  `Iron_Bracket`, `Glass_Pane`), with authored stylized PBR roughness and
  metallic values (plus optional normal/roughness maps) matching the material
  table in [art-direction.md](art-direction.md) rather than forcing blanket
  `roughness = 0.96, specular = 0` on every surface.
- Textures stay external and shared by material name. From `models/` textures
  are `../textures/<material>_<variant>.png` (never per-asset prefixes like
  `<asset>_stone.png`, and never an embedded copy of an atlas in every file).
  See [Textures](#textures).
- Vertex colours multiply the albedo. Use them for dirt/root-collar AO at the
  base and darker undersides, keeping sRGB `>= 0.55` (linear `COLOR_0 >= 0.27`)
  so shaded faces stay rich instead of crushing to black.
- Export `GLTF_SEPARATE` (`.gltf` plus `.bin`) or a single `.glb`. Both
  load. A `.gltf` is easier to check the image URI.

## Slope-grounding rule (buried roots, skirts, and foundations)

Terrain along alpine switchbacks and valleys routinely pitches 25–35°. A mesh
that stops flat at `Z = 0.0` immediately reveals a hovering downhill gap or
hollow underside. Build buried anchoring geometry on the **first pass**—never
leave it as a follow-up fix:

| Asset category | Required depth below `Z = 0.0` | How to anchor it | Manifest flags |
| --- | --- | --- | --- |
| Tall trees (`pp_pine_*`, `pp_broadleaf_*`, `pp_dead_tree_*`) | **`-1.80 m` to `-2.60 m`** (`-1.8 m` saplings, `-2.0`..`-2.4 m` standard, `-2.6 m` giants; dead snags `-1.8`..`-2.4 m`) | Continue the fluted trunk & root buttresses below `Z = 0`, flaring slightly wider, with continuous bark UVs, safe dark-bark AO (`>= 0.58` sRGB), and a closed downward bottom cap. | `origin_at_base: false`, `lift_m: 0.0` |
| Giant redwoods (`pp_redwood_*`) | **`-3.20 m` to `-4.20 m`** | Wide dramatic fluted buttress roots flaring cleanly into the slope with continuous furrowed bark UVs and a closed bottom cap. | `origin_at_base: false`, `lift_m: 0.0` |
| Bushes & shrubs (`pp_shrub_*`, `pp_desert_sage`, `pp_dead_bush_*`) | **`-0.45 m`** | Solid tapered woody root-stem / darkened lower foliage skirt below `Z = 0`, closed at the bottom. | `origin_at_base: false`, `lift_m: 0.0` |
| Rocks & cliffs (`pp_rock_*`, `pp_cliff_*`) | **`-0.50 m`** cobbles, **`-1.60 m`** rocks, **`-5.50 m`** cliffs | Flared solid bedrock skirt below `Z = 0` with continuous rock UVs and closed bottom cap. | `origin_at_base: false`, `lift_m: 0.0` |
| Buildings, village props, walls, fences, arches, markers | **`-0.80 m`** (fences, fountains, posts, delineators) to **`-1.20 m`..`-2.00 m`** (houses, church, winery, farmhouse, stone walls, arches) | Extend battered stone plinths, masonry footings, or timber post roots cleanly below `Z = 0` with continuous world-aligned stone/wood UVs. **Every exterior doorway must also carry sub-stairs below `Z = 0`** (see below). | `origin_at_base: false`, `lift_m: 0.0` |
| Horizon landmark (`pp_mount_penguin`) | **`-100.0 m`** concave buried apron | The granite flanks widen below the datum to seat the peak in the horizon range. The snowy crown is at +226 m. | `origin_at_base: false`, `lift_m: 0.0` |
| Datum-contract exceptions (`pp_bridge`, `pp_viaduct`, `pp_water`, small grass/flower tufts) | `0.0 m` (or `-0.12 m` stem if helpful) | Only when contact at `Z = 0` is part of a rideable deck / modular water port contract or tiny flat groundcover. | `origin_at_base: true`, `lift_m: 0.0` |

### Sub-stairs for exterior doors on slopes

A buried sub-foundation prevents a building from floating, but if its doorstep
stops at `Z = 0.0`, any door facing downhill opens straight onto a sheer
masonry drop. For all **new** buildings and doorways:

- **Continue the entrance steps down below `Z = 0.0` to the foundation depth**
  (typically `-1.20 m` to `-2.00 m`) as solid, closed **sub-stairs** (`~0.18–0.22 m`
  risers, `~0.28–0.34 m` treads) flanked by stepped or sloped stone/timber cheek
  walls (or stringers) extending solidly down to the same buried base plane.
- **On flat ground**, the terrain cleanly buries everything below `Z = 0.0`, so
  only the normal doorstep/stoop is visible.
- **On a hillside**, the terrain naturally slices across the buried staircase so
  however far downhill the ground drops, real steps walk straight down to meet
  the terrain — never a sheer wall drop under a door.
- **Side-door / tight-footprint option:** When an outward stair run would jut
  into a narrow street or road shoulder, run the sub-stairs **parallel to the
  facade** from a small landing stoop (with a cheek wall / handrail on the outer
  side) down to the buried foundation depth.
- Keep world-aligned masonry/timber UVs continuous across both the above-ground
  stoop and the buried sub-stairs, and keep the entire stair block solid and
  outward-wound (`0` inverted closed shells).

**Preview gate:** Keep the turntable studio floor at `Z = 0.0` so flat-ground
seating reads clearly, AND verify buried roots, foundations, and doorway
sub-stairs on a **35° test slope** (oriented so the main door faces downhill, or
translucent `Z = 0` datum render, like `pp_pines_roots.png`) before pasting the
row into the matching family file under `godot/assets/manifests/`.

## Wind-blown flora orientation

Wind-sculpted trees (`pp_coast_pine_*`, `pp_coast_shade_*`, `pp_spruce_*`,
timberline flag pines) and wind-laid dune grass/marram must never be scattered
with full 360° `random_yaw: true`, which makes neighbouring trees lean into
opposite directions:

- **Canonical wind axis:** Author wind-sculpted flora with the prevailing wind
  blowing from `-X` toward `+X` (windward side bare/shaved on `-X`, leeward
  crown/blades flagged toward `+X` in both Blender and glTF).
- **Variety through variants, not 360° rotation:** Author multiple distinct
  wind-blown silhouettes (e.g. tall single-leader, candelabra twin-leader,
  low gnarled krummholz, storm-bent umbrella crown) all leaning `+X`, and let
  scatter vary variant index and scale with `"random_yaw": false`, optional
  `"wind_yaw_deg"`, and tight `"yaw_jitter_deg"` (`<= 15.0`).
- **Kit placements:** Keep wind-swept trees in `godot/kits/*.json` aligned near
  the biome's prevailing wind direction rather than arbitrary spins.

## Polygon detail floors & budgets

Aim **a clear step above generic low-poly / "vibe-coded" primitive art**. We
have generous frame-time headroom on Steam Deck and desktop GPUs at 1280×800,
so invest polygons, **default smooth shading (`face.smooth = True`)**, and
authored surface detail into sculpted silhouettes, beveled profiles, secondary
sub-forms, branching, weathering, and trim—using selective sharp crease edges
only where intentional hard edges belong (never raw flat-shaded triangle grids
across curved/organic forms, never bare un-beveled boxes, cones, or coarse
`subdivisions=1` icosphere blobs). Treat these triangle ranges as **craft
floors** on first authoring (go higher for showcase landmarks or finer secondary
trim when it earns its keep on Mobile frame time):

| Asset category | Target triangles | Craftsmanship & geometry standard |
| --- | --- | --- |
| Broadleaf / foliage trees (`pp_broadleaf_*`) | **2,200 – 3,800** | 11–16 overlapping multi-scale `subdivisions=2` sculpted leaf cushions (never 4–5 coarse `subdivisions=1` blobs), 10–12-sided fluted trunk, 5–6 root buttresses, visible primary + secondary branches, deep buried roots (`-2.0`..`-2.4 m`). |
| Alpine conifers (`pp_pine_*`) | **600 – 1,200** | Solid opaque scalloped tiered skirts with concave drape, secondary bough sub-lobes, closed undersides & spire cap (zero alpha-cutout cards), fluted trunk + lower deadwood stubs + deep buried roots (`-1.8`..`-2.6 m`). Stylized variants (`pp_pine_1`–`pp_pine_8`). |
| Giant redwoods (`pp_redwood_*`) | **1,800 – 3,600** | Towering **26–44 m** above-ground height; deeply fluted sweeping buttress trunks; bare cathedral lower trunks (**10–18 m**) rising into dramatic layered high-canopy bough shelves/tufts (zero alpha-cutout cards); deep buried roots (`-3.2`..`-4.2 m`). |
| Jungle trees (`pp_jungle_*`) | **2,300 – 3,600** | Buttressed trunks, aerial prop roots, or thick opaque 3D palm/frond geometry; umbrella or wind-split canopy cushions; buried bases (`-1.8`..`-2.8 m`). |
| Bushes & shrubs (`pp_shrub_*`, `pp_desert_sage`) | **900 – 1,800** | 12–18 overlapping `subdivisions=2` sculpted faceted foliage puffs/sprigs (never coarse `subdivisions=1` green rocks), visible woody base stems/twigs, multi-petal sculpted blooms on flowering bushes, `-0.45 m` buried base. |
| Grass tufts, ferns, wildflowers | **80 – 450** | Curved multi-segment opaque 3D blades/fronds and multi-petal blooms (zero hair-thin alpha cards that shimmer at 800p). |
| Rocks & cliffs (`pp_rock_*`, `pp_cliff_*`) | **300 – 800** | Multi-lobe stepped cleavage planes (`bmesh.ops.bisect_plane`), secondary fracture ledges, 1-segment chamfer bevels on sharp ridges, buried bedrock skirts (`-0.5`..`-5.5 m`). |
| Small roadside & village props (fences, milestones, benches, fountains) | **300 – 1,200** | Chamfered timber/stone members, through-pegs/brackets/caps, stepped bases, buried footings (`-0.80`..`-1.20 m`). |
| Hero architecture, crossings & landmarks | **2,000 – 8,000** | Real roof thickness, exposed rafters/brackets, recessed doors/windows with mullions & shutters, chamfered quoins/plinths, continuous world-aligned stone/wood UVs, buried stone foundations (`-1.20`..`-2.00 m`), and descending doorway sub-stairs below `Z = 0`. |

## Stylized road surface textures

Procedural seamless **1024×1024** road decks for alternate surface types (`asphalt`,
stone cobble, brick, gravel, dirt). Author in `tools/models/pp_road_*.py` (one
script per type or a shared module with typed presets). Export:

| Output | Path |
| --- | --- |
| Albedo | `godot/assets/penguin-pass/textures/road_<type>.png` |
| Normal | `godot/assets/penguin-pass/textures/road_<type>_normal.png` (OpenGL tangent-space) |

Register each pair in `godot/assets/manifests/ground.json` with `kind: "road_texture"`.
Follow the stylized material contract in [art-direction.md](art-direction.md):
readable stone, brick, or aggregate courses with clear mortar/rut separation,
authored normal and optional roughness variation (e.g. slightly smoother worn
wheel tracks vs rougher verges), no noisy high-frequency photo-scan shimmer,
albedo luminance `0.18..0.88`, and relief broad enough to stay calm at ride
speed on 800p.

**Preview gate:** one PNG showing a **2×2 tile repeat** check (no seams or
swimming) and a **rider's-eye ~9 m road deck** strip under neutral alpine daylight
(same lighting discipline as prop turntables). Pass the art-direction checklist
before the id ships.

## Run Blender

Flatpak Blender 5.3 is `org.blender.Blender`. It can read and write the
repo. Pass an absolute path to `--python` so Flatpak does not resolve a
relative path against `/app/blender/`:

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_rocks.py"
```

Blender 5.3 notes from this machine:

- Do not set `Material.use_nodes`. It is already on, and assigning it warns
  that the property goes away in Blender 6.
- `primitive_ico_sphere_add(subdivisions=4)` is 1,280 faces. The argument
  does not match older docs that called that "level 2".
- The headless render engine that showed textures is `BLENDER_EEVEE`.
  Workbench in solid mode hides the albedo. Cycles CPU is the fallback.
- Vertex colours export with `export_vertex_color='ACTIVE'` on the glTF
  operator. Older Blender used `export_colors`.

## Open a mesh

Passing a `.gltf` or `.glb` as Blender's file argument fails with
"File format is not supported". File → Open only reads `.blend`. Import
instead:

```text
flatpak run org.blender.Blender --python tools/models/open_gltf.py -- path/to/model.gltf
```

From a window that is already open: File → Import → glTF 2.0.

## Look at the picture before calling it done

Show the user a quick draft preview first and agree on the direction
([`.cursor/rules/do-the-work.mdc`](../.cursor/rules/do-the-work.mdc)). The checks below are for the finished asset.

Render a PNG and read it. Run the asset and scene review checklist in
[art-direction.md](art-direction.md) against the Blender frame and a matching
`./x shots` frame. The script's own "success" line has been wrong
while the picture was a cone, a stack of boxes, or a crop through one rock.

- EEVEE, so the albedo is actually in the frame.
- A contact sheet uses an orthographic camera whose scale comes from the
  real bounds of every object. Call `view_layer.update()` before reading
  `matrix_world`, or the copies sit on top of each other and the camera
  frames one of them.
- A perspective camera offset by a large fraction of the group's width
  crops the neighbours. Pull back until every mesh, including its base, is
  in frame.
- Individual shots are a closer three-quarter. The sheet is all of the
  variants at once.

## Shape

These meshes were generated and rejected. Do not repeat them.

| Attempt | What it was | Why it failed |
| --- | --- | --- |
| First rock | Icosphere, 320 triangles, high-frequency noise, flat shaded | A faceted ball. Equal triangles read as cheap even when the count matches a Quaternius rock. The mesh was deleted. |
| First boulder | Subdivided cube, tapered, every vertex displaced | A green cone of spikes. |
| Boolean of boxes | Exact boolean, reported success | Separate boxes and black holes. The modifier applied and the mesh was still broken. |
| Coarse voxel, then ten smooths | Joined boxes, voxel 0.10 m, smooth × 10 | One solid, but a bar of soap. The planes were gone. |
| Joint planes, then one subdivision | Vertices pressed onto a few planes, dissolve, subdivide, smooth shade | Eggshell cracks. The hard cuts became ridges. |
| `if x > 0: scale x` | A shoulder with a hard cutoff | A vertical crease down the middle. |

What held up for the boulder:

- Start from an icosphere so the topology is even. Low-frequency lumps only.
  A little high-frequency noise brings back the disco ball.
- Wider at the base, narrower at the crown, with a smooth function. A
  `tanh` bulge is safe. A cutoff at `x = 0` is a crease.
- One subdivision (level 1) and smooth shading. That is "a touch smoother",
  not ten smooth passes.
- Sit the mesh on Z = 0 after the subdivision. Subdivision lifts the
  contact.

Hard planar cuts, `dissolve_limit`, and a subdivision on top of that
combination made the cracked shell. Leave the joints out unless the picture
shows real fracture faces and not a seam.

What replaced the smooth boulder for in-game rocks (`pp_rocks.py`):

- Smooth subdivided spheres read as painted eggs under Godot's matte prop
  pipeline (`tune_prop_materials` disables specular) and cost ~7,700 triangles
  each.
- Carve a solid hull with deterministic half-space fracture planes
  (`bmesh.ops.bisect_plane` + `bmesh.ops.contextual_create` to cap each cut),
  combine 2–3 overlapping convex lobes for stepped shoulders and clusters (no
  boolean modifiers), slice the combined bottom cleanly flat at `Z = 0`, add a
  light 1-segment chamfer bevel on sharp ridges, and keep **flat shading** (no
  Subsurf). That produces crisp, unequal cleavage planes at **164–308
  triangles per rock** with zero eggshell cracks.
- Build a shape × material matrix (6 archetypes: `block_a`, `block_b`, `crag`,
  `slab`, `cluster`, `cobble` × 3 self-contained seamless 512×512 textures:
  `rock_granite.png`, `rock_sandstone.png`, `rock_basalt.png`) and verify
  exported `COLOR_0` bytes are populated (not fake white) and `COLOR_1` is
  absent.
- In `pp_rocks.py`, always set `dup.hide_render = False` after copying a hidden
  template object, or the preview renders an empty frame.

## A plant

`pp_bush_forest` and `pp_bush_desert` are the kept sage, from
[`tools/models/pp_bush.py`](../tools/models/pp_bush.py). One mesh, two leaf
textures. About 1.55 m tall and about 3,600 triangles. The lower half is
wood. A few large blades sit on the forks. It reads as an open flower, not
a solid bush. Leave that shape alone. Do not scatter it until a theme asks
for it.

Organic here means the next fork is not a copy of the last one. A hash
picks the angle and the length. Children are not placed on a ring, and a
leaflet is not glued to every node.

| Attempt | Why it failed |
| --- | --- |
| Even canes, a leaflet on every node | A diagram. Oregon grape drawn as a pattern. |
| The same radius all the way to the tip | Sticks that never disappear into the leaves. |
| Child direction = parent plus a large up vector | A bundle of reeds. The forks exist and you cannot see them. |
| Two tufts on one tip, 15 to 20 blades | A stack. The extra leaves occupy one point and add nothing. |
| Tiny blades on long wood | The sticks are the whole picture. Growing more sticks does not fill that hole. |

What held up:

- Each child starts at the parent's end radius, and that radius drops
  every generation, until the stick is too thin to draw. The last wood
  ends inside the leaves.
- Turn the child outward, then add a smaller upward part. The crown
  spreads and still grows up. A big upward part on an already vertical
  stick hides the fork.
- Three to five leaves at a tip. One tuft per tip. A second tuft on the
  same point is just a taller stack.
- Leaf size is separate from stick length. If the wood looks too long,
  enlarge the blades. Do not grow more branches to balance the same plant.
- One scale for the whole plant, after the leaves exist. Scaling width
  more than height turns the twigs into logs. The leaves then ride along
  with the wood, so their size is set before that scale.
- The leaf image is a narrow blade with three teeth and a transparent
  outside (`alphaMode` MASK). Forest is a darker green. Desert is pale
  gray-green. The type is the PNG.
- Replacing a material slot keeps the face index. Clearing the material
  list sets every face to slot 0, and the leaves render as wood.
- The preview is Cycles, so the cutout and the leaf colour both show.
  A white card is a missing leaf material, not a pale desert leaf.

## Conifers (`pp_pines`)

`pp_pine_1`–`pp_pine_8` are stylized solid-mesh alpine conifers from
[`tools/models/pp_pines.py`](../tools/models/pp_pines.py) (`7.1–14.4 m` above
ground, `396–1,156` triangles each, buried root buttresses down to
`-1.8 m`..`-2.6 m`, `origin_at_base: false`, `lift_m: 0.0`), sharing
self-contained 512×512 matte `pine_bark.png` and `pine_foliage.png` textures.
Adds timberline flag pine (`pp_pine_6`), golden larch (`pp_pine_7`), and
twin-trunk mountain fir (`pp_pine_8`).

## Giant redwoods (`pp_redwoods`)

`pp_redwood_1`–`pp_redwood_8` are stylized solid-mesh coastal giant
redwoods from [`tools/models/pp_redwoods.py`](../tools/models/pp_redwoods.py)
(Blender 5.3, 2026-12-13): `29.0`–`43.0 m` above ground, `1,971`–`3,488`
triangles each, fluted buttress roots buried to `-3.4`..`-4.0 m`,
`origin_at_base: false`, `lift_m: 0.0`, `kind: tree_redwood`. Shared 512×512
matte `redwood_bark.png` and `redwood_foliage.png` (exported OPAQUE), plus
`redwood_dead_bark.png` on the dead snag. Variants: Cathedral Spire
(`pp_redwood_1`), Heroic Monarch (`pp_redwood_2`), Lightning-Crowned Ancient
(`pp_redwood_3`), Twin-Trunk Cathedral (`pp_redwood_4`), Coastal Windswept Banner
(`pp_redwood_5`), Old-Growth Burl & Broad-Crown Titan (`pp_redwood_6`),
Candelabra Forked Giant (`pp_redwood_7`), Standing Dead Ancient Redwood Snag
(`pp_redwood_8`, zero foliage). Previews: `tools/models/previews/pp_redwoods_lineup.png`,
`pp_redwoods_detail.png`, `pp_redwoods_roots.png`, plus
`pp_redwoods_new_lineup.png`, `pp_redwoods_new_detail.png`, `pp_redwoods_new_roots.png`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_redwoods.py" -- --export
```

## Broadleaf trees (`pp_foliage`)

`pp_broadleaf_1`–`pp_broadleaf_5` are roadside broadleaf heroes from
[`tools/models/pp_foliage.py`](../tools/models/pp_foliage.py) (`2,334–3,304`
triangles, buried buttresses `-2.0`..`-2.5 m`). Shared and variant textures:
`foliage_broadleaf.png`, `foliage_birch_bark.png` (birch bark on `pp_broadleaf_3`),
and `foliage_autumn.png` (maple cushions on `pp_broadleaf_4`).

## Jungle trees (`pp_jungle`)

`pp_jungle_1`–`pp_jungle_4` are tropical hero trees from
[`tools/models/pp_jungle.py`](../tools/models/pp_jungle.py) (`2,332–3,516`
triangles, `kind: tree_jungle`, buried bases `-1.8`..`-2.8 m`; emergent
kapok `pp_jungle_1` revised 2026-12-20 to **20.981 m** crown peak, **−2.80 m**
buried buttresses, **10.651 m** footprint radius, **3,508** triangles), sharing
`jungle_bark.png` and `jungle_foliage.png`.

## Deadwood (`pp_deadwood`)

[`tools/models/pp_deadwood.py`](../tools/models/pp_deadwood.py) (Blender 5.3,
2026-12-04) exports CC0 dead scatter props: standing snags
(`pp_dead_tree_alpine_1`, `pp_dead_tree_alpine_2`, `pp_dead_tree_desert_1`,
`pp_dead_tree_desert_2`, `kind: tree_dead`, `1,270`–`1,804` tris, solid fluted
trunks and buried root buttresses `-1.80`..`-2.40 m`) and dead woody
shrubs (`pp_dead_bush_desert_1`, `pp_dead_bush_desert_2`, `pp_dead_bush_alpine`,
`kind: bush`, `1,138`–`1,748` tris, pure three-generation branching skeletons,
buried rootstocks `-0.45 m`, zero alpha cards). All use `origin_at_base: false`,
`lift_m: 0.0`. Biome textures: 512×512 seamless matte `deadwood_alpine.png`
(silver-grey timberline bark and pale heartwood) and `deadwood_desert.png`
(sun-bleached bone-ochre / canyon-taupe cracked juniper and driftwood). Scattered
on `alpine.json`, `desert.json`, and `farmland.json`. Previews:
`tools/models/previews/pp_deadwood_lineup.png`, `pp_deadwood_detail.png`,
`pp_deadwood_roots.png`.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_deadwood.py"
```

## Skinned animals (`pp_animals`)

Each kind of pasture animal has its own `tools/models/pp_animal_<kind>.py` on
top of [`tools/models/pp_animals_base.py`](../tools/models/pp_animals_base.py),
and [`pp_animals.py`](../tools/models/pp_animals.py) rebuilds them all. Each
exports one skinned mesh on one armature with no clips, facing glTF `-Z` with
hooves at `Y = 0.0`, upserts its row in `cast.json`, and writes its joints to
`crates/pp-place/animal_rigs.json`. `Catalog::skinned_scene` loads the scene and
`PastureHerd` (`crates/pp-godot/src/world/animals.rs`) turns the bones from
`pp_world::Herd`. How to rebuild or add one: [animals.md](animals.md).

## Skinned people (`pp_fan_*`)

Each roadside spectator has its own `tools/models/pp_fan_<name>.py` on top of
[`tools/models/pp_people_base.py`](../tools/models/pp_people_base.py). It exports
one skinned mesh on one armature with `Idle`, `Wave`, and `Cheer` clips, facing
glTF `-Z` with soles at `Y = 0.0`, and upserts its row in `cast.json`.
`Catalog::skinned_scene` loads the scene and `CrowdGroup`
(`crates/pp-godot/src/world/crowds.rs`) plays the clip that `pp_world::Crowd`
picks. Look and mesh contract: [people-style.md](people-style.md).

## Horizon peak (`pp_mount_penguin`)

[`tools/models/pp_mount_penguin.py`](../tools/models/pp_mount_penguin.py) builds
Mount Penguin from a continuous summit shell and five flanking ridges
(19,740 triangles). A hollow beneath the cornice casts the eye shadow. The
overhang uses the same granite and snow as the slopes. U encodes snow depth
in `rock_snowline.png`, so the snow edge can cross a triangle without splitting
its normals. Keep the slope normals smooth and paint occlusion on the shared
vertices; colouring after an edge split made the triangulation visible.

| Attempt | Why it failed |
| --- | --- |
| Alpha-cutout needle cards (`pine_bough.png`) | Shimmered at 800p and went edge-on into thin slits near the crown. Replaced with solid opaque flat-shaded tiered skirts. |
| Allowing low drooping bough tips to dip below `Z = 0` before shifting `z_min` to 0 | Lifted the trunk root flare 30–45 cm off the ground underneath the lower skirt. |
| Ending the trunk flat at `Z = 0` | Downhill side of the root flare hovered on 25–35° alpine switchback slopes. |
| Setting inner-crown vertex colour `ao = 0.50` in sRGB | glTF stores linear `COLOR_0` (`0.31^2.2 ≈ 0.08`), crushing shaded inner foliage near black in Godot's mobile renderer. |

What held up:

- **Solid opaque scalloped tiered skirts.** Stack concave downward-draping
  conifer bells with scalloped bough lobes, closed undersides, and a crisp
  closed spire cap (single-sided `OPAQUE` materials, zero alpha-cutout cards).
- **Deep buried 5-lobe root buttresses.** Keep the ground collar at `Z = 0.0`
  and flare the trunk roots solidly down to `-1.8 m`..`-2.6 m` with continuous
  bark UVs, dark-bark AO (`>= 0.58` sRGB), and a closed downward bottom cap
  (`origin_at_base: false`, `lift_m: 0.0`).
- **Calibrate `COLOR_0` for linear export.** Keep inner-tier sRGB vertex
  colours around `0.59+` (`>= 0.30` linear `COLOR_0`) for rich alpine depth
  without black crush.

## The colour the game paints

Blender's preview and the ride do not read the same colour slot.
`pp_wheat` looked gold in the Cycles PNG and white in the game.

Godot multiplies the albedo by `COLOR_0` only. A second set, `COLOR_1`,
is ignored. Note also that Godot 4.7's runtime `GLTFDocument` leaves
`vertex_color_use_as_albedo` false on surface `0` even when `COLOR_0` is
present; `tune_prop_materials` in `crates/pp-godot/src/assets.rs` explicitly
enables `Flags::ALBEDO_FROM_VERTEX_COLOR` whenever an imported surface carries
an `ArrayType::COLOR` array so single-material vertex-coloured props render
correctly. The Blender 5.3 exporter, with every vertex colour turned on,
writes a fake `COLOR_0` filled with 255 and puts the painted `Col`
attribute in `COLOR_1`. The preview uses `Col`. The ride uses the white
slot. Check the `.gltf` primitive. If `COLOR_0` is all 255, the game will
be white no matter what the PNG shows.

`export_all_vertex_colors` false stops the fake white slot. On this
material it also dropped `Col` out of the file entirely, so a vertex
colour node was not enough. The colour that survives is
`baseColorFactor` on the stem material, written in linear. The ear gold
`(0.78, 0.55, 0.12)` is about `(0.57, 0.26, 0.01)` there. Do not also
leave a white `COLOR_0` in the primitive. White times that factor is
still white.

A stalk that is only a few millimetres wide still reads as a white wire
in the ride, under the sun, even after the colour is right. The face has
to be wide enough to show the gold. `pp_wheat` keeps six stalks, not a
bundle of hairs. The clump can look fine alone and still fail once it is
repeated in a field.

## A bridge

`pp_bridge` is the ridable alpine stone-arch bridge with a weathered timber
deck, from [`tools/models/pp_bridge.py`](../tools/models/pp_bridge.py) (1,228
triangles). The feet sit on Blender Z = 0. The flush plank riding surface is
2.15 m. The span runs along Blender Y, which the exporter turns into glTF Z,
from −5.8 m to 5.8 m (11.6 m). Width is X; clear roadway between parapets is
6.4 m. The game lowers the origin by `drop_m = 2.15 m` so the deck meets the
road, so the deck height, span, and clear width are part of the ridable
contract.

The Cycles three-quarter showed the outside. The ride looks along the
deck, at the inner face of each parapet. That face was missing on the first
version, and later cleanup also fixed coplanar pier/parapet overlaps, harsh
stair-stepped plank gaps, Lego-style merlons, and spotted green moss artifacts
on `bridge_stone.png` (which is also shared by `pp_hut`).

| Attempt | Why it failed |
| --- | --- |
| Box and arch quads wound into the stone | Godot culls the back face (`doubleSided` false). From the road the inner parapet and the plank tops are the back. The outside preview still looked finished. |
| A face counts as a top when it is thin compared with its width | The tall side of a merlon took the top UV and stretched into a dark slit. A top is a face that is actually flat, a couple of centimetres in Z. |
| The abutment stops a plank below the parapet | That missing thickness is a horizontal slot in the vertical stone. The arch already ran up to the wall, so only the foundation showed it. |
| Overlap the parapet and the abutment on the same outer plane | The two faces fight and the joint draws as a black line. They meet on the edge. |
| One 256 px tile of two repeated courses | Wallpaper. The merlons and the courses did not share a stone. |
| The whole sheet mapped onto one block | Every variation is squeezed onto one face. A sheet of sixteen stones needs each block to take one cell. An end face that uses absolute height slices through several courses. |
| A round moss stamp, and a bright granite | A sticker on a washed-out wall. Under the ride sun the face sits darker, and the moss is a stain in the mortar. |

What held up:

- Reverse the faces before export when the quads were built inward
  (`bmesh.ops.reverse_faces`). Then read the glTF normals. The inner wall
  points at the road. The outer wall points away. The plank top points up.
- The parapet starts below the planks and the abutment ends on that same
  line. The plank ends tuck into the wall, so a gap between boards stops
  at stone instead of cutting the face.
- The stone sheet is 512×512, four stones across and four courses up.
  Along the wall, U is distance over one block times four, and V is height
  over one course times four. An end face picks one cell.
- Look from the deck, not only from the three-quarter. A culled inner face
  does not show up in a shot of the outside.

## A half-span bridge

`pp_bridge_half` is the matching half-span closer from
[`tools/models/pp_bridge_half.py`](../tools/models/pp_bridge_half.py) (868
triangles). Same feet, deck, and clear-width contract as `pp_bridge`: feet on
Blender Z = 0, plank riding surface at 2.15 m, clear roadway 6.4 m. The span
runs along Blender Y / glTF Z from −2.9 m to 2.9 m (5.8 m). Short stone-arch
crossings tile full 11.6 m and half 5.8 m pieces at scale `1.0` with at least
0.6 m overlap. Both ends stay flush (no ramp-down apron) and the riding
surface carries a 0.06 m tongue past each span end so that overlap has no
daylight slit. Stone and plank reuse `bridge_stone.png` and `bridge_plank.png`
read-only.

```text
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge_half.py"
```

Previews: `tools/models/previews/pp_bridge_half.png`,
`pp_bridge_half_deck.png`, and `pp_bridge_half_end.png`.

## Modular water kit (`pp_pond`, `pp_creek`, `pp_waterfall`)

[`tools/models/pp_water.py`](../tools/models/pp_water.py) builds three snappable
alpine water pieces (`O = L = O`) sharing an exact symmetric creek cross-section
so they chain seamlessly in any order (`pond -> creek -> waterfall -> creek ->
creek -> pond`) and pass cleanly beneath `pp_bridge`'s arch opening (±4.35 m
wide, 1.62 m crown, 7.68 m deep):

- **Shared creek port:** flow runs along Blender `-Y -> +Y` centered on `X = 0`.
  Base bank skirts sit on Blender `Z = 0.00 m` (`glTF Y = 0.00 m`), water
  surface sits at `WATER_Z = 0.36 m` across `±2.12 m`, and low rocky banks crest
  at `0.46 m` (`±3.45 m` outer width), leaving > 50 cm vertical clearance under
  `pp_bridge`'s arch.
- **`pp_pond` (2,658 tris):** boulder-ringed alpine tarn with a single symmetric
  creek port at Blender `Y = +5.00 m, Z = 0.00 m`. Place at yaw `0°` to start a
  creek or `180°` to end one.
- **`pp_creek` (2,690 tris):** straight 8.00 m segment (`Y = -4.00 .. +4.00 m`,
  height `< 0.75 m`) with faceted angular granite bank stones (`bmesh.ops.bisect_plane`)
  and submerged cobbles.
- **`pp_waterfall` (3,487 tris):** 10.00 m alpine cascade dropping exact
  `DROP_Z = 4.00 m` from upper creek inlet (`Y = -5.00 m, Z = +4.00 m`) through
  stepped granite crags and a sculpted whitewater curtain into a foaming plunge
  pool and lower creek outlet (`Y = +5.00 m, Z = 0.00 m`).
- **Materials & future animation:** opaque single-sided `Rock` reuses
  `rock_granite.png`; alpha-blended `Water` (`water_creek.png`) and `Waterfall`
  (`water_fall.png`) orient `UV.y` uniformly downstream so static glTF meshes
  read vividly under matte lighting and can later accept a scrolling water shader
  without re-authoring UVs.

## A building (`pp_hut`)

`pp_hut` is an alpine stone refuge beside the road, from
[`tools/models/pp_hut.py`](../tools/models/pp_hut.py). About 1,222 triangles,
5.24 m × 4.11 m footprint, 4.73 m tall, origin at ground centre (`Z = 0`).
Stone reuses `bridge_stone.png`. Shingles are in `hut_roof.png`, warm oak
doors/frames/shutters/purlins in `hut_door.png`, and painted glass panes in
`hut_window.png`, all with `baseColorFactor` left white on export.

The first pass on `pp_hut` hit almost every architectural trap that does not
show up in a single box or a boulder. Do not repeat them on the next building.

| Attempt | Why it failed |
| --- | --- |
| Stone overhang quads coplanar with the roof slopes | Z-fighting and grey stone strips bleeding straight through the brown roof along both gable ends. |
| Closing the gable roof overhang with a full solid triangle at `ex0`/`ex1` | Entombed the stone gable wall inside a brown wooden tent wedge. A gable overhang is open underneath: close only the roof slab thickness (bargeboards / rake trim), leaving the recessed stone gable wall visible beneath. |
| Copying `pp_bridge`'s `stone_uv` (`if dx > dy: divide by WALL`) and offsetting by `min(xs)`/`min(zs)` | On the bridge, `dx > dy` was a narrow merlon end (`WALL = 0.5 m`). On a building, the front and back walls run along X (`dx > dy`), so every front/back brick was squashed horizontally to `WALL` width, and per-box `min` offsets broke courses across door and window lintels. |
| Sheared, axis-blind wood UVs (`p[0] * s + p[1] * 0.15`) plus a dark seam at `u = 0` | `+ p[1] * 0.15` smeared diagonal shadows across the roof slopes; the edge seam at `u = 0` drew black stripes across every tile repeat; `p[0]` stretched wood into flat bars on `±X` windows. |
| Building faces inside-out and calling `bmesh.ops.reverse_faces` at the end | Easy to flip custom gable triangles or soffits the wrong way without noticing. |
| Assuming Blender `+Y` exports to glTF `+Z` in `check_normals` | `export_yup=True` maps `(x, y, z)` to `(x, z, -y)`. Checking `c[2] > 1.45` tested the back wall while ignoring the door wall (`glTF -Z`). |
| Near-black timber (`0.06..0.14`), flat dark window squares, and a floating beam shelf above the door | `crates/pp-godot/src/assets.rs` (`tune_prop_materials`) disables specular (`SpecularMode::DISABLED`, `metallic = 0`, `roughness >= 0.96`) on every loaded prop. Dark wood and untextured recessed squares turn into black holes under matte alpine daylight. |
| Four dead-on overhead elevations (`0°/90°/180°/270°`) with the fill light behind the row | Hid overhang depth, recessed openings, and gable purlins, left every camera-facing wall in shadow, and mirrored left-to-right order when the camera sat on `+Y` looking `-Y`. |

What held up:

- **Wind outward directly.** Build boxes CCW from outside and pass an
  `expected_normal` into a face helper (`add_face`) that reverses vertex order
  whenever `dot(normal, expected_normal) < 0`. Skip post-hoc `reverse_faces`
  and **never call global `bmesh.ops.recalc_face_normals(bm, faces=bm.faces)`**
  on overlapping multi-box or per-face-vertex meshes — Blender flips
  overlapping shells inside-out (invisible in Cycles double-sided previews,
  completely see-through in Godot under `doubleSided: false`). Verify zero
  closed inverted shells (`signed_volume < 0`) directly on the exported glTF.
- **Keep gables inside the roof slab.** End the stone gable triangle at the
  outer wall plane (`X0`/`X1`) and tuck its peak a few centimetres inside the
  roof slab's vertical thickness (`roof_bot_z` to `roof_top_z`). Never place
  wall geometry on the outer roof plane or out at the overhang edges (`EX0`/`EX1`).
- **Build real overhangs and framing.** Give the roof a real vertical thickness
  (outer shingle slope, wood underside soffit, eave fascia, and narrow slanted
  bargeboards along `EX0`/`EX1`), then run exposed ridge beam and purlins past
  the bargeboards. Give front eaves enough vertical clearance above door and
  window lintels so the headers read cleanly from eye level.
- **Embed trim slightly to avoid coplanar back faces.** Sink door battens,
  shutter battens, and surface-mounted loft frames 4–5 mm into their backing
  surface instead of resting two opposite faces on the exact same plane.
- **World-aligned stone UVs from face normals.** Pick the horizontal UV axis
  from `abs(normal)` (`x` on `±Y` walls, `y` on `±X` walls, `(x, y)` on tops)
  and divide directly by `BLOCK_W * 4` and `BLOCK_H * 4` with no per-box origin
  reset. Every wall, lintel, plinth, gable, and all four chimney faces then
  share identical block size and continuous running courses.
- **True-scale, seam-free roof and beam UVs.** Map roof slopes by ridge
  distance (`x`) and true slope distance (`slope_s`), with seamless modulo
  shingle tiles (no dark `u = 0` border). Orient timber UVs along each beam's
  longest dimension so grain runs lengthwise on lintels, sills, and purlins and
  vertically on doors and shutters.
- **Design for readable shading (current baseline + authored PBR).** Because
  `tune_prop_materials` currently clamps loaded glTF props matte until the
  engine material slice relaxes it, carry primary readability in mid-tone albedo
  contrast (roof shingles vs warmer oak trim vs cool granite) and real geometric
  relief: stepped plinth, doorstep, recessed door with jambs/lintel/battens, 2×2
  mullioned windows with projecting sills, headers, shutters, and painted sky
  reflection + warm interior tone, plus a corbelled chimney with a recessed
  flue throat. At the same time, author honest per-surface roughness, metallic,
  and optional normal maps per [art-direction.md](art-direction.md) so stone,
  timber, iron, and glass differentiate naturally as the engine lifts the clamp.
- **Verify exported glTF axes and rider's-eye lighting.** Check outward normals
  in exported glTF space (`Blender +Y → glTF -Z`, `Blender +X → glTF +X`,
  `Blender +Z → glTF +Y`) across every major wall, roof slope, and door plane.
  Render four three-quarter views from a gentle ~15–20° elevation with the
  camera on `-Y` looking `+Y` (natural left-to-right order) and both sun and
  fill light on the camera side, and inspect the hut in-game with `./x shots`
  (or `shot.gd` at the placement distance).

## Textures

### Naming & reuse rule (name the material, not the asset)

Every tileable texture under `godot/assets/penguin-pass/textures/` is part of a
**shared material library**, not private property of one `.gltf` file. Naming
textures after the building or prop (`shop_bakery_stone.png`,
`lookout_tower_stone.png`, `adobe_house_1_wood.png`, `palm_oasis_2_bark.png`)
creates dozens of near-identical PNGs across the pack, bloats PCK size and
VRAM, and causes visual drift between neighbouring structures.

1. **Name by surface material (`<material>_<variant>.png`), never by asset.**
   Use lowercase `snake_case` starting with the material family, followed by the
   finish, species, or biome variant:

   | Material family | Naming pattern | Good examples | Avoid (asset-named duplicates) |
   | --- | --- | --- | --- |
   | Stone & masonry | `stone_<type>.png` / `rock_<type>.png` | `rock_granite.png`, `rock_sandstone.png`, `rock_basalt.png`, `stone_granite_ashlar.png`, `stone_sandstone_coursed.png`, `stone_flagstone.png` | `lookout_tower_stone.png`, `shop_bakery_stone.png`, `plaza_flagstone.png` |
   | Wood & timber | `wood_<species_or_finish>.png` | `wood_oak_timber.png`, `wood_weathered_cedar.png`, `wood_redwood_stave.png`, `wood_barn_red.png`, `wood_deck_plank.png` | `adobe_house_1_wood.png`, `watermill_wood.png`, `abandoned_barn_wood.png` |
   | Plaster, stucco & adobe | `plaster_<tone>.png` / `adobe_<tone>.png` | `plaster_warm_cream.png`, `plaster_ochre_stucco.png`, `adobe_sand_buff.png`, `adobe_terracotta.png` | `shop_bike_plaster.png`, `adobe_house_2_stucco.png`, `adobe_cantina_adobe.png` |
   | Roofing | `roof_<material>.png` | `roof_slate_shingle.png`, `roof_cedar_shake.png`, `roof_terracotta_tile.png`, `roof_corrugated_iron.png` | `farmhouse_roof.png`, `town_hall_roof.png`, `lookout_tower_roof.png` |
   | Metal | `metal_<type>.png` | `metal_forged_iron.png`, `metal_galvanized_steel.png`, `metal_patina_copper.png` | `street_lamp_iron.png`, `windmill_pump_metal.png`, `town_hall_copper.png` |
   | Bark & foliage | `bark_<species>.png`, `foliage_<species>.png` | `pine_bark.png`, `pine_foliage.png`, `redwood_bark.png`, `bark_palm_date.png`, `foliage_palm_frond.png`, `bark_willow.png`, `foliage_willow.png` | `palm_oasis_1_bark.png`, `palm_oasis_2_bark.png`, `willow_1_foliage.png`, `willow_2_foliage.png` |
   | Fabric, glass & water | `fabric_<style>.png`, `glass_<style>.png`, `water_<type>.png` | `fabric_awning_stripe.png`, `fabric_canvas_warm.png`, `glass_warm_window.png`, `water_creek.png`, `water_fall.png` | `adobe_cantina_awning.png`, `lookout_tower_glass.png`, `windmill_pump_water.png` |
   | Road & trail decks | `road_<surface>.png`, `trail_<surface>.png` | `road_cobble.png`, `road_brick.png`, `road_gravel.png`, `trail_dirt.png` (plus `_normal.png`) | Per-course road copies |

2. **Check existing textures before creating a new one.** Before writing any
   procedural PNG generator in `tools/models/<name>.py`, inspect
   `godot/assets/penguin-pass/textures/` and reuse an existing material texture
   whenever a matching surface already exists (for example `rock_granite.png`,
   `rock_sandstone.png`, `bridge_stone.png`, `bridge_plank.png`,
   `pine_bark.png`, `redwood_bark.png`, `water_creek.png`,
   `undergrowth_matte.png`). Remember that `COLOR_0` multiplies the albedo in
   Godot: two buildings or two tree variants (e.g. `pp_palm_oasis_1` and
   `pp_palm_oasis_2`) that only need slight warmth, value, or weathering
   differences should share the **same** material PNG and carry the subtle
   variation in smooth vertex colours (`COLOR_0 >= 0.27` linear).
3. **Keep shared textures parallel-safe without per-asset prefixes.** When a
   model script references an existing texture in
   `godot/assets/penguin-pass/textures/`, load it read-only
   (`bpy.data.images.load(tex_path)`) rather than regenerating and overwriting
   the file on every run. If a genuinely new material texture is needed, name it
   `<material>_<variant>.png` and guard generation with
   `if not os.path.exists(tex_path):` (or write atomically via a temp file +
   `os.replace`), so concurrent Blender runs never clobber a shared PNG—do
   **not** work around parallel runs by minting `<asset>_stone.png` copies.
4. **Rare bespoke exception.** Only use a model-specific texture name when the
   image is baked to a one-off non-tiling UV layout that cannot be reused on any
   other prop (for example, a unique sculpted landmark map like
   `mount_penguin_rock.png` or a bespoke painted sign). Always confirm first
   that a shared tileable texture plus `COLOR_0` cannot achieve the result.
5. **Legacy per-asset textures.** Older files in
   `godot/assets/penguin-pass/textures/` that carry per-building or per-variant
   prefixes (`shop_bakery_*.png`, `abandoned_barn_*.png`, `lookout_tower_*.png`,
   `adobe_house_1_*.png`, `willow_1_*.png`, etc.) are historical debt. Never
   copy that pattern on new models; when revising an existing model, point it at
   shared material-named textures and remove any orphaned duplicates once no
   glTF references them.

6. **Canonical `mat_*.png` library.** Always reuse canonical shared `mat_*.png`
   textures in `godot/assets/penguin-pass/textures/` for common materials
   (stone, timber, plaster, roof, iron, desert adobe/sandstone, palm/willow);
   create per-model textures ONLY for unique artwork (striped awnings, signage,
   road surfaces, stained glass). Examples: `mat_alpine_stone.png`,
   `mat_desert_sandstone.png`, `mat_palm_bark.png`, `mat_granite_flagstone.png`.
   glTF `images[].uri` paths use `../textures/mat_*.png`; only
   `godot/assets/penguin-pass/models/*.gltf` reference these prop textures (not
   `godot/assets/manifests/*.json`, which indexes road decks and pack entries separately).

### Procedural stone and texture crafting notes

`Rocks_Diffuse.png` in the Quaternius nature pack is an atlas. The green
field is empty background. The stone is the grey-blue facets. Wrapping the
whole sheet onto a mesh paints it green. Scattering each face into a tiny
window of that sheet does the same thing at a smaller scale.

The boulder does not use that PNG as its albedo. The generator samples
pixels that are not green-dominant and builds three tileable images from
that grain:

- Granite keeps the speckled grey.
- Sandstone recolours it into beds.
- Basalt darkens it.

The type is the image file. Three glTF files share the mesh and point at
three PNGs. A tint mixed in a Blender node and then overwritten to
`baseColorFactor` 1,1,1,1 does not survive as three rocks.

Basalt pits are soft discs: a distance falloff from a jittered centre.
Filling a whole cell (`x // 9`) draws grey squares.

Sandstone beds are horizontal when texture V depends only on height
(Blender Z, which becomes glTF Y). Thinner beds, more of them across the
same height, make the boulder read as a piece of a larger formation. Fat
bands read as a small painted stone. A small wave is enough. A large sine,
plus UVs that flip axis per face, wraps the bands into a zebra.

## UVs

Write UVs from position, the same way on every face. Picking an axis from
the face normal (triplanar by face) puts a seam on every face boundary.
Those seams looked like cracks in the shell.

Keep U inside one copy of the texture. The whole boulder should sit in
something like 0.12 to 0.88. If a vertex at the middle of the mesh has
U = 0, the sampler repeats and a vertical line appears down the middle,
because negative U jumps to the other edge of the image.

V for a bedded rock is height times a scale. Crossing a tile boundary
vertically is a new bed. Crossing one horizontally is a seam.

## Variants

One mesh, one texture per type. Granite, sandstone, and basalt are the
three that separate at a glance: mid grey, warm tan, dark. A third type
that is also pale (limestone) sits too close to sandstone. Do not scatter
a variant until its preview is accepted. A rejected mesh does not stay
in the library beside the one that replaced it.

## After the pictures look right

Confirm the [art-direction.md](art-direction.md) review checklist passes on the
in-game `./x shots` frames, not only the Blender turntable. Update the measured
fields on the manifest entries: triangles, height,
footprint, AABB, `lift_m`. Add the credits row and the Original models
note in [assets.md](assets.md). Leave the Quaternius census in "What is in
the library" alone. That table is the downloaded set.

Regenerate with the script. Do not hand-edit the glTF and leave the script
behind. The next run would overwrite the hand edit.
