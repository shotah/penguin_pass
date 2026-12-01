# Blender assets

How Penguin Pass authors a static mesh in Blender and gets it into the
game. Read this before generating a bush, a rock, a windmill, or any other
prop. The worked examples are the boulder in
[`tools/models/pp_boulder.py`](../tools/models/pp_boulder.py), the sage in
[`tools/models/pp_bush.py`](../tools/models/pp_bush.py), and the bridge in
[`tools/models/pp_bridge.py`](../tools/models/pp_bridge.py). Pack rules,
licences, and the manifest live in [assets.md](assets.md).

Blender authors the file. Godot only loads it. The rider, the road, the
guard rails, and the start arch stay generated in Rust, because they move
or follow the course.

## Where a new prop goes

| What | Path |
| --- | --- |
| Generator, the source of truth | `tools/models/<name>.py` |
| Turntable and contact-sheet PNGs | `tools/models/previews/` |
| glTF, external textures | `godot/assets/penguin-pass/models/`, `godot/assets/penguin-pass/textures/` |
| Licence and provenance | `LICENSE.txt` and `SOURCE.md` in the pack directory |
| Library index | one object per file in `godot/assets/manifest.json` |
| Credits | a row in [assets.md](assets.md) |

Do not add the id to a theme until the pictures look right. Do not write
`.import` files or anything under `godot/.godot/`. Keep glTF. Do not also
commit FBX or OBJ.

Original meshes made for this game are CC0, same as rule 9 in `AGENTS.md`.
`SOURCE.md` names the script, the Blender version, and the date. If a
texture is resampled from a pack already in the library, name that pack.
Do not copy the pack's licence file.

## The file the game accepts

`crates/pp-godot/src/assets.rs` loads the glTF with `GLTFDocument`. It
deserializes `id`, `kind`, `path`, `lift_m`, `maps`, and `tile_m`. The
other manifest keys are records for us. The manifest array is `assets`,
not `objects`.

- Blender is Z-up. The glTF exporter's default Y-up conversion is what the
  game expects. Build in Blender Z. Do not also rotate the node.
- 1 unit is 1 metre. Apply transforms so the exported node has no
  translation, rotation, or scale.
- The lowest vertex sits on Blender Z = 0, which is glTF Y = 0. Then
  `origin_at_base` is true and `lift_m` is 0. Measure the glTF bounds from
  the file. Do not guess them.
- One mesh, one material named for the surface (`Rock`). Metallic 0,
  roughness about 0.9.
- Textures stay external. From `models/` the boulder textures are
  `../textures/<name>.png`. Do not embed a copy of a multi-megabyte atlas
  in every file.
- Vertex colours multiply the albedo. Use them for dirt at the base and
  darker undersides. The rock type itself belongs in the texture, not in a
  `baseColorFactor` that a later patch sets back to white.
- Export `GLTF_SEPARATE` (`.gltf` plus `.bin`) or a single `.glb`. Both
  load. A `.gltf` is easier to check the image URI.

Scatter triangle budgets from the existing library: a bush around 500 to
1,500, a boulder a few hundred if the faces are large and uneven, more if
the surface is smooth. The old Quaternius medium rocks were about 250 to 550
triangles and still read as stone, because the faces were big. A smooth
subdivided boulder at about 7,700 triangles is fine for a few hero props.
Do not carpet the scatter with that many.

## Run Blender

Flatpak Blender 5.3 is `org.blender.Blender`. It can read and write the
repo. Headless:

```text
flatpak run org.blender.Blender --background --python tools/models/pp_boulder.py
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

Render a PNG and read it. The script's own "success" line has been wrong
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

## The colour the game paints

Blender's preview and the ride do not read the same colour slot.
`pp_wheat` looked gold in the Cycles PNG and white in the game.

Godot multiplies the albedo by `COLOR_0` only. A second set, `COLOR_1`,
is ignored. The Blender 5.3 exporter, with every vertex colour turned on,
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

`pp_bridge` is the stone arch with a plank deck, from
[`tools/models/pp_bridge.py`](../tools/models/pp_bridge.py). About 1,060
triangles. The feet sit on Blender Z = 0. The plank top is 2.15 m. The
span runs along Blender Y, which the exporter turns into glTF Z, from
−5.8 m to 5.8 m. Width is X. The roadway between the parapets is 6.4 m.
The game lowers the origin by that 2.15 m so the deck meets the road, so
the deck height is part of the file.

The Cycles three-quarter showed the outside. The ride looks along the
deck, at the inner face of each parapet. That face was missing.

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

`pp_hut` is a small alpine refuge beside the road, from
[`tools/models/pp_hut.py`](../tools/models/pp_hut.py). About 230 triangles.
Stone reuses `bridge_stone.png` with the same per-block UV atlas. Roof and door
timber colour is in `hut_roof.png` and `hut_door.png`, with
`baseColorFactor` left white on export. Faces are built inward and reversed
before export so the door wall points outward in Godot, the roof slopes point
up, and the window wall points away from the centre.

## Textures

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

Update the measured fields on the manifest entries: triangles, height,
footprint, AABB, `lift_m`. Add the credits row and the Original models
note in [assets.md](assets.md). Leave the Quaternius census in "What is in
the library" alone. That table is the downloaded set.

Regenerate with the script. Do not hand-edit the glTF and leave the script
behind. The next run would overwrite the hand edit.
