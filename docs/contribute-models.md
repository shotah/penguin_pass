# Contribute models, kits, and scenes

Thanks for shaping what riders see beside the road. Penguin Pass loads **one**
authored Godot scene ([`godot/main.tscn`](../godot/main.tscn)); everything else
is data: procedural Blender meshes, glTF in the asset pack, manifest rows,
landmark kits under [`godot/kits/`](../godot/kits/), and theme JSON under
[`godot/themes/`](../godot/themes/). A **scene** for contributors is that stack
applied on a course: theme palette, scatter rules, kit layouts, and the 3D
models kits reference.

You can model in Blender yourself, generate Python with an AI assistant, or mix
both. The human still runs Blender, checks preview PNGs, and inspects in-game
shots at **1280×800** before proposing a merge.

Published meshes also appear on the project toolkit page
([`site/toolkit.html`](../site/toolkit.html), mirrored at
[https://shotah.github.io/penguin_pass/toolkit.html](https://shotah.github.io/penguin_pass/toolkit.html))
as the public asset library index.

## Models, kits, and themes

| Piece | Path | Role |
| --- | --- | --- |
| **Mesh** | `tools/models/<name>.py` → glTF under `godot/assets/penguin-pass/` | Rigid props trees, buildings, bridges, clutter |
| **Manifest row** | `godot/assets/manifests/<family>.json` | Registers `id`, `kind`, `path`, `lift_m`, maps |
| **Landmark kit** | `godot/kits/<id>.json` | Composes manifest ids into a placeable landmark (`props`, optional `ops`) |
| **Theme** | `godot/themes/<stem>.json` | Biome palette, scatter, horizon, audio, lint caps |
| **Course pin** | `route.json` `landmarks[].id` | Chooses which kit spawns along a loop |

Courses pin **kit ids**, not raw mesh ids. Kits reference mesh ids from the
manifest. Themes tie courses to ground style, scatter, and atmosphere
([world.md](world.md), [assets.md](assets.md)).

Keep changes focused: **one model or one kit per PR**. Do not bundle a full
course rewrite with a mesh rewrite in the same change.

## Licence and credits

Original meshes made for this game are **CC0 1.0**, consistent with
[CONTRIBUTING.md](../CONTRIBUTING.md) and [assets.md](assets.md).

For each new pack directory under `godot/assets/penguin-pass/`:

- Add `LICENSE.txt` and `SOURCE.md` (script name, Blender version, date).
- Add a **credits row** in [assets.md](assets.md).
- Add a manifest row in the matching family file under
  `godot/assets/manifests/`.

Do not commit Godot `.import` files or anything under `godot/.godot/`. The game
loads assets at runtime from the manifest catalog.

## Pipeline

| Stage | Location |
| --- | --- |
| Source of truth | `tools/models/<name>.py` |
| Preview turntables | `tools/models/previews/` |
| Exported glTF and textures | `godot/assets/penguin-pass/models/`, `godot/assets/penguin-pass/textures/` |
| Licence and provenance | `LICENSE.txt`, `SOURCE.md` in the pack directory |
| Library index | Row in `godot/assets/manifests/<family>.json` (`assets` array) |
| Landmark composition | Optional new or extended `godot/kits/<id>.json` |
| Theme hook-up | Optional edits to `godot/themes/<stem>.json` after pictures look right |

Read [art-direction.md](art-direction.md) for silhouettes, palettes, and heroic
exaggeration. Read [blender-assets.md](blender-assets.md) for the technical
contract before writing geometry.

**Blender defaults from those docs:**

- **Smooth shading** on meshes by default; sharp edges only where creases must read.
- **Shared material textures** named by material (`stone_granite_ashlar.png`), never
  by asset id.
- **`Z = 0` is the ground line**, with buried roots, skirts, or foundations below
  so props sit on 25–35° slopes ([blender-assets.md](blender-assets.md)).
- Blender **Z-up**, **1 unit = 1 metre**, transforms applied before export.
- Export glTF separate or GLB; keep textures external per material rules.

### Run Blender

From the repo root ([blender-assets.md](blender-assets.md)):

```bash
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_rocks.py"
```

Replace `pp_rocks.py` with your generator. Flatpak Blender is `org.blender.Blender`.
Use an absolute path for `--python "$PWD/..."` when you run from the repo root.
Some scripts accept an export flag; read the script header and pass `-- --export`
when supported (for example [`pp_redwoods.py`](../tools/models/pp_redwoods.py)):

```bash
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_redwoods.py" -- --export
```

Open an existing export for inspection:

```bash
flatpak run org.blender.Blender --python tools/models/open_gltf.py -- path/to/model.gltf
```

Worked script examples: [`pp_hut.py`](../tools/models/pp_hut.py),
[`pp_pines.py`](../tools/models/pp_pines.py), [`pp_rocks.py`](../tools/models/pp_rocks.py).

## Pairing with an AI assistant

### What you decide first

- Biome and theme stem (`alpine`, `desert`, `farmland`, `jungle`, or extend via
  an engine slice).
- Whether the prop is **scatter** (trees, rocks), **landmark kit** (village,
  ruin, barn cluster), or **road/engineering** (bridge piece, gallery shell).
- Silhouette at riding distance: readable at 1280×800, consistent with
  [art-direction.md](art-direction.md).
- Manifest `kind` and family file (`trees.json`, `alpine.json`, `jungle.json`,
  `lonely_road.json`, `redrock.json`, `road.json`, and others — see
  [assets.md](assets.md) *Family manifest files*).

### What to paste into the assistant

1. [art-direction.md](art-direction.md) (intro and visual targets).
2. [blender-assets.md](blender-assets.md) (*Where a new prop goes*, *The file the
   game accepts*, slope-grounding, textures).
3. [assets.md](assets.md) (licence and manifest rules).
4. One existing generator close to your asset, for example
   [`tools/models/pp_hut.py`](../tools/models/pp_hut.py) or
   [`tools/models/pp_pines.py`](../tools/models/pp_pines.py).
5. If you are extending a kit, the target `godot/kits/<id>.json` and the manifest
   ids it already references.

When using generative models for 3D, ask for one model or one family of
related models at a time. Review a quick draft preview before asking for
detail and polish.

### Suggested workflow

| Step | You or the AI | You verify |
| --- | --- | --- |
| 1. Script | Generate or edit `tools/models/<id>.py` | Syntax matches neighbouring scripts |
| 2. Export | Run Blender background export | glTF loads; bounds and `Z=0` grounding |
| 3. Previews | PNGs under `tools/models/previews/` | Silhouette, colour, no obvious faceting |
| 4. Manifest | Paste JSON row into the family manifest | `id` unique; `path` relative; `lift_m` per doc |
| 5. Licence docs | `LICENSE.txt`, `SOURCE.md`, [assets.md](assets.md) row | CC0 stated |
| 6. Kit (optional) | `godot/kits/<id>.json` props/ops | Kit id matches what courses will pin |
| 7. In-game | `./x build` then `./x shots` or ride a course that pins the kit | 1280×800 chase and helicopter frames |

### In-repo agents versus outside contributors

Inside this repository, [blender-assets.md](blender-assets.md) and
[`.cursor/rules/visual-work-models.mdc`](../.cursor/rules/visual-work-models.mdc)
assign in-repo visual work to **`grok-5-beta-high`**: 3D models
(`tools/models/*.py`, including `pp_riders.py`, `pp_people_base.py`,
`pp_fans_base.py`, and related `pp_rider_*` / `pp_bike_*` / `pp_fan_*`),
textures, and visual judgement of `./x shots` / `./x course-shots`.

**Outside contributors may use any assistant** to draft Blender Python. PRs are
still reviewed against [art-direction.md](art-direction.md) and
[blender-assets.md](blender-assets.md). Maintainers look at preview PNGs and
verify shots the same way.

Mechanical manifest JSON, kit wiring without aesthetic changes, and licence file
templates can be handled by a general coding assistant; mesh proportions,
material read, and silhouette calls should pass human eyes on previews and shots.

### Sample starter prompts

**New roadside tree family member**

```text
Read the pasted blender-assets.md and art-direction.md.
Use tools/models/pp_pines.py as the only style reference.
Author tools/models/pp_cedar_hero.py exporting pp_cedar_hero.gltf with smooth shading,
buried buttress roots to Z=-2.0 m, shared pine_bark.png and pine_foliage.png if suitable.
Also print a draft manifest JSON row for trees.json I can paste after export.
I will run Blender, inspect tools/models/previews/, then add the manifest row myself.
```

**Landmark kit extension**

```text
Read godot/kits/abandoned_barn.json and godot/kits/abandoned_farmstead.json.
The mesh pp_abandoned_well is already registered in godot/assets/manifests/lonely_road.json
and appears on abandoned_farmstead; add it once to abandoned_barn as a yard prop
(offset from the existing pp_abandoned_barn), matching the prop field shape
(name, id, x, y, z, yaw, scale) used in those kits.
Output only the JSON diff for godot/kits/abandoned_barn.json.
```

**Fix floating on slope**

```text
Preview PNG tools/models/previews/pp_shed_a.png shows a gap on the downhill side.
Per blender-assets.md slope-grounding, extend the masonry skirt 1.5 m below Z=0 without changing the roof silhouette above 4 m height.
Patch only tools/models/pp_shed_a.py.
```

## Review: previews and shots

1. Inspect turntable PNGs in `tools/models/previews/`.
2. Build and capture general verification scenes:

   ```bash
   ./x build
   ./x shots
   ```

   Review PNGs under `target/shots/verify/`.

3. When the prop appears in a landmark kit, pin the kit on a test course or use
   an existing loop that already references that kit id, then ride or run
   `./x course-shots` on that course ([contribute-courses.md](contribute-courses.md)).

On Flatpak Godot, write shot output under the repo `target/` tree, not `/tmp`
([course-lessons.md](course-lessons.md) §6).

## PR checklist

1. **Scope** — One new mesh id or one kit change; no unrelated course edits.
2. **Licence** — `LICENSE.txt`, `SOURCE.md`, [assets.md](assets.md) credits row.
3. **Manifest** — Row in the correct family file; duplicate ids break catalog load.
4. **Grounding** — Buried roots/skirts; `origin_at_base` / `lift_m` match measured glTF bounds.
5. **Textures** — Material-named PNGs under `godot/assets/penguin-pass/textures/`; reuse before inventing.
6. **Git hygiene** — No `.import` or `godot/.godot/` commits.
7. **Theme** — Do not add ids to theme landmark lists until previews and shots look right ([blender-assets.md](blender-assets.md)).
8. **Checks** — `./x typecheck`, `./x lint`, `./x test` when you touched Rust; `./x smoke` when load paths change ([CONTRIBUTING.md](../CONTRIBUTING.md)).
9. **Visual** — `./x shots` (and course shots if the kit is on a route).

## Further reading

- [blender-assets.md](blender-assets.md) — full Blender-to-Godot pipeline
- [art-direction.md](art-direction.md) — style, materials, clearance
- [assets.md](assets.md) — manifest families and credits
- [world.md](world.md) — how themes and kits meet terrain
- [jungle-kit.md](courses/jungle-kit.md) — jungle biome kit status
- [contribute-courses.md](contribute-courses.md) — pinning kits on routes
- [CONTRIBUTING.md](../CONTRIBUTING.md) — setup and PR hygiene