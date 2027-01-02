# Shipping Godot importer

> **Status:** **I7** skipped. No GPU ride in this session showed VRAM
> pressure. Headless dummy rendering reports texture memory as zero, so
> it cannot prove pressure. `rendering/textures/streaming/enabled` stays
> unset/off. Streamed `.stex` imports from **I6** remain. **I6** landed
> and look-accepted. 3D/world maps import as Texture2D Streamed
> (`importer="streamed_texture_2d"`, `type="StreamedTexture2D"`, dest
> `.stex`). UI/2D stays regular Texture2D. `Catalog` treats both
> `importer="texture"` and `importer="streamed_texture_2d"` as ready,
> and still falls back to `Image.load` when a sidecar is missing.
> Recaptured streamed-import shots still match the raw baseline across
> roads, ground, scatter, bark, foliage, sky, and HUD with no
> VRAM-compression colour shift or road aliasing.
> **I5b** accepted. Recaptured imported shots match the raw
> baseline across roads, ground, scatter, bark, foliage, sky, and HUD
> after [`tools/import-assets.sh`](../tools/import-assets.sh) pinned
> `mipmaps/generate=true`, `compress/mode=0`, and `detect_3d/compress_to=0`
> on 3D/world textures (keeping UI/2D at `mipmaps/generate=false`).
> **I4** landed. Linux export `--import` converts the stage copy; the PCK
> ships imported resources and still keeps raw files for fallback. **I3**
> imported the live catalog as real `scene` / `texture` sidecars.
> `Catalog` prefers those imports and still falls back to `GLTFDocument` /
> `Image.load`. **I0** recorded that live-shaped 4.8 `--import` is safe
> with the GDExtension. **I1** wrote real proof sidecars. **I2** switched
> the default loader. **G12** mip streaming stays skipped: streamed 3D
> imports now exist, and **I7** skipped the toggle: no GPU ride showed
> VRAM pressure. **Agent handoffs, waves, file locks, and model slugs:**
> [importer-migration-agents.md](importer-migration-agents.md). Course load
> stays non-blocking.

This document is the conversion map from the raw runtime library to a
shipping Godot importer. It is not a Blender rebuild. The meshes and
textures already exist under `godot/assets/`. What changes is how the
game, the editor, and export turn those files into Godot resources.

Related specs that stay authoritative:

- [assets.md](assets.md) — packs, manifests, licences, G4 spike notes
- [blender-assets.md](blender-assets.md) — buried roots, shared textures, glTF contract
- [game.md](game.md#non-blocking-course-loading) — two-phase course load
- [godot-adoption.md](godot-adoption.md) — G4 spike and G12 skip
- [art-direction.md](art-direction.md) — travel-poster look
- [importer-migration-agents.md](importer-migration-agents.md) — who edits which file

Look, colour, and shot judgement are visual work (`grok-5-beta-high`).
A coding slice may wire the importer and loader (`grok-4.7-xhigh`).
**I5a** captures shots; **I5b** (**Grok 5**) inspects PNGs and runs
typecheck, lint, and smoke when it edits import settings or Rust.

---

## 1. Why this exists

**G12** cannot stream mips while textures are raw `ImageTexture`s.
Godot 4.8 texture streaming needs imported 3D maps
(`Texture2D Streamed` → `.stex` / `StreamedTexture2D`) and
`rendering/textures/streaming/enabled`. Streaming is experimental, 3D
only, and useless if VRAM already fits. Land the importer first. Turn
streaming on later, and only if a GPU ride shows pressure.

The importer also unlocks faster decode, optional mesh LODs, VRAM
compression, and `ResourceLoader.load_threaded_request`. None of that
removes the main-thread instantiate step.

This is **not**:

- Rebuilding `pp_*` meshes in Blender
- Committing `godot/.godot/`
- Switching course pick to a blocking `load()` of the whole library
- Landing Forward+
- Turning on mip streaming in the first importer land

---

## 2. Current contract

The live game prefers a real Godot import when the sidecar is ready, and
falls back to raw `GLTFDocument` / `Image.load` when it is not.

| Piece | Today |
| --- | --- |
| Catalog | `godot/assets/manifests/*.json`, merged by `Catalog::load` in [`assets.rs`](../crates/pp-godot/src/assets.rs) |
| Meshes | Prefer imported `PackedScene` when `importer="scene"`; else `GLTFDocument.append_from_file`. Then `tune_prop_materials` |
| Images | Prefer imported texture when `importer="texture"` or `importer="streamed_texture_2d"`; else `Image.load` + `generate_mipmaps`. 3D/world maps import as streamed sidecars; UI/2D stays regular Texture2D |
| Decode | Ready sidecars may use `ResourceLoader.load_threaded_request`. Instantiate stays on the main thread |
| Fallback | Missing sidecar, `importer="keep"`, failed import, missing library, broken file, or unknown id → raw load, then procedural placeholder |
| `.import` files | Gitignored (`godot/assets/**/*.import`). Do not commit `godot/.godot/` |
| Export | [`tools/export-player.sh`](../tools/export-player.sh) generates real sidecars in the stage copy, then `--import` converts. The PCK ships imported resources and packs raw files for fallback |
| Play / smoke | Official Godot 4.8 binary. Flatpak is not the pin |

`scene_import_ready` already treats `importer="keep"` as **not** a real
scene import: `ResourceLoader.exists` can be true and `load` still fails.

G4 facts the conversion must re-check on **Godot 4.8** (the spike ran on
4.7.2):

- Scratch import **without** the GDExtension finished cleanly.
- A copy that loaded `pp-godot` wrote imported scenes, then aborted with
  exit 134 after `Loading docks`.
- Imported AABBs matched runtime meshes, including pine buried roots at
  Y = −2.2 m.
- Bark still arrived with `vertex_color_use_as_albedo` false, so
  `tune_prop_materials` still has to run.
- Default scene import keeps `meshes/generate_lods=true`.
- Default texture import keeps `mipmaps/generate=false`. The live
  `Image.load` path **does** generate mipmaps.
- Scratch-project UIDs do not match a later import of the same files.
  Sidecars must be generated in the project that will load them.
- `api-4-8` is now pinned. Re-check whether typed
  `load_threaded_*` is available without `experimental-threads`.

A shipping importer makes `--import` succeed **with** conversion, on a
project that loads the GDExtension. Export no longer writes
`importer="keep"` sidecars.

### I0 findings (Godot 4.8)

I0 imported scratch copies under `target/i0-import/` with the official
`4.8.stable.official.6b1d9928d` binary. The live library still loads raw
glTF and images. Live `godot/` was not imported.

| Scratch project | `--headless --import` |
| --- | --- |
| Live-shaped copy, no GDExtension | Exit 0. Passed `Loading docks`. |
| Live-shaped copy, `pp-godot` debug library loaded | Exit 0. Passed `Loading docks`. Reimport also exit 0. |
| Same live-shaped copy with export-style `importer="keep"` sidecars | Exit 0 with the extension loaded. |
| Proof ids, real `scene` / `texture` import | Exit 0 with and without the extension. `load()` returns `PackedScene` / `CompressedTexture2D`. |
| Proof ids, `importer="keep"` | `--import` exit 0 without the extension. `ResourceLoader.exists` is true and `load` fails. |

G4's exit 134 after `Loading docks` does **not** happen on Godot 4.8 for
the live-shaped GDExtension project. `--import` still starts the editor,
loads docks, and opens `main.tscn`. godot-rust prints
`Initialize godot-rust (API v4.8.stable.official, ...)`.

A stripped scratch that keep-imports every proof glTF and image, loads
the extension, and has no real-imported font or SVG still dies after
`Loading docks`: Godot reports `signal 11`, the process exits 134. The
same keep-only tree without the extension exits 0. A mixed small keep
tree that also real-imports the boot splash and icons is racy (exit 0 or
134). The live-shaped keep tree still real-imports the UI fonts and
`icon.svg`, and that tree exited 0. Current `penguin_pass.gdextension`
sets `compatibility_minimum = 4.8`, so 4.7.2 refuses to load this
library; G4's 4.7.2 abort was not re-run.

**I1 constraint:** generate real sidecars in the project that will load
them, and run `--import` on a live-shaped 4.8 project. That path is safe
with the GDExtension loaded. Do not treat a stripped keep-only scratch
as proof that `--import` is safe. Do not switch the default loader.

### I1 notes (proof sidecars)

I1 generated real import sidecars in the live `godot/` project with
[`tools/import-assets.sh`](../tools/import-assets.sh) and the official
`4.8.stable.official.6b1d9928d` binary. The helper writes
`importer="scene"` or `importer="texture"` for the proof files when a
sidecar is missing or still `keep`, then runs `--headless --import`.
It never writes `importer="keep"`.

```text
tools/import-assets.sh --path godot
```

Live `--import` with `pp-godot` loaded exited 0 and passed
`Loading docks`. godot-rust printed
`Initialize godot-rust (API v4.8.stable.official, ...)`. Reimport also
exited 0.

Proof sidecars in the live project:

| File | `importer=` | `type=` |
| --- | --- | --- |
| `pp_pine_1.gltf` | `scene` | `PackedScene` |
| `pp_hut.gltf` | `scene` | `PackedScene` |
| `forest_ground_06_diff_1k.jpg` (`ground_forest`) | `texture` | `CompressedTexture2D` |
| `boot-splash.png` (UI/2D) | `texture` | `CompressedTexture2D` |

The UI sidecar is regular Texture2D, not Texture2D Streamed. The ground
map stays regular Texture2D until I6. `--import` also wrote sidecars for
the rest of the live tree; those files stay untracked. I3 owns
full-library import as a shipping step.

I1 left the live library on raw `GLTFDocument` and `Image.load`. Export
still writes `importer="keep"` sidecars. `.import` files and
`godot/.godot/` stay untracked.

### I2 notes (loader prefers import)

I2 switches the default `Catalog` path. When `scene_import_ready` is
true, a mesh loads from the imported `PackedScene`. When the texture
sidecar is `importer="texture"`, the map loads as the imported texture.
`importer="keep"` is still not ready. A missing sidecar or a failed
import falls back to `GLTFDocument` / `Image.load`, then to the
procedural placeholder.

Decode may use `ResourceLoader.load_threaded_request`. Instantiating a
`PackedScene` stays on the main thread inside the existing cold-mesh
upload budget. `tune_prop_materials`, buried-root `lift_m` 0, and named
rider / animal / fan parts still apply after import. Course pick stays
live. `Gd<T>` stays off the worker.

The pinned `godot` crate `api-4-8` still hides typed
`ResourceLoader::load_threaded_*` unless `experimental-threads` is on.
Catalog keeps the dynamic `call("load_threaded_request")` path.
`PENGUIN_PASS_G4_SPIKE=1` prints the load source; the default path does
not need that flag. Mip streaming stays off. Export still writes
`importer="keep"` sidecars.

### I3 notes (full library import)

I3 extends [`tools/import-assets.sh`](../tools/import-assets.sh) from the
I1 proof ids to the live catalog. The helper seeds `importer="scene"`
for catalog glTF / GLB files and `importer="texture"` for ground, road,
sky, map, and glTF-shared images when a sidecar is missing or still
`keep`, then runs official 4.8 `--headless --import`. UI/2D stays
regular Texture2D, not Texture2D Streamed. 3D/world maps also stay
regular Texture2D until I6.

```text
tools/import-assets.sh --path godot
```

Live `--import` with `pp-godot` loaded exited 0 and passed
`Loading docks`. Every catalog glTF and 3D/world image has a real
scene or texture sidecar, not `keep`. `./x smoke` still prints
`PENGUIN_PASS_ASSETS` with loaded models and textures. Course pick
stays live (`PENGUIN_PASS_ASYNC_OK`). With `PENGUIN_PASS_G4_SPIKE=1`,
the smoke catalog loads reported `source=imported`. Moving one catalog
sidecar aside still loaded that id as `source=raw`, and smoke still
passed.

Alpine smoke prints `sky=0` because the alpine theme panorama is
`none`; the HDR sky sidecar is still a real texture import. Export
still writes `importer="keep"` sidecars. Fallback stays. `.import`
files and `godot/.godot/` stay untracked. Mip streaming stays off.

### I4 notes (export ships imports)

I4 stops writing `importer="keep"` as the shipping export contract.
[`tools/export-player.sh`](../tools/export-player.sh) copies a
live-shaped stage, strips any copied live `.godot/` cache and
`.import` sidecars, then runs
[`tools/import-assets.sh --path`](../tools/import-assets.sh) on that
stage. The helper seeds real `scene` / `texture` sidecars in the
stage project and runs official 4.8 `--headless --import` with the
GDExtension loaded. Export fails unless a sample glTF sidecar
is `importer="scene"`, not `keep`.

The PCK contains the imported `.scn` / `.ctex` resources. Godot
export omits original imported sources, so export then packs those
raw stage files into the PCK. `include_filter` still ships
non-imported `assets/`, `themes/`, `routes/`, `shaders/`, and
`kits/` files.
A missing import can still fall back to `GLTFDocument` /
`Image.load`. `.import` files and `godot/.godot/` stay untracked.
Mip streaming stays off. The renderer is unchanged.

### I5b notes (shot match — accepted)

Visual comparison of the raw baseline against the initial imported
captures (`verify/` and the named course tours under `course-tour/`)
matched scatter, bark, foliage, vertex colours, sky, HUD readability,
and mesh LODs (`meshes/generate_lods=true` showed no visible silhouette
collapse).

One texture-import mismatch appeared across receding road surfaces and
textured props:

- **`mipmaps/generate=false` on 3D/world textures** caused high-frequency
  aliasing, moiré, and salt-and-pepper shimmer on cobblestone, brick,
  gravel, and asphalt shoulder ribbons (`millbrook-ride`, `gravel-ride`,
  `gravel-title`, `desert-ride`, `millbrook_crossing`, `redrock_caldera`,
  `penguin_pass`, and `welcome_to_the_jungle`). The raw `Image.load` path
  calls `generate_mipmaps()` and the road, trail, and terrain shaders
  sample with `filter_linear_mipmap`.

[`tools/import-assets.sh`](../tools/import-assets.sh) was updated to pin
`mipmaps/generate=true`, `compress/mode=0`, and
`detect_3d/compress_to=0` on all 3D/world textures (ground, road albedo
and normal, sky, and glTF-shared textures), update existing real
texture sidecars whose params differ, keep UI/2D textures at
`mipmaps/generate=false`, and verify those params after `--import`.

After re-running `tools/import-assets.sh --path godot` and recapturing
`verify/` and the named course tours, re-inspection confirmed that the
cobblestone, brick, gravel, shoulder, and roof-shingle aliasing is gone
and the imported captures match the raw baseline cleanly for training
rides. **I5b is accepted.**

### I6 notes (streamed 3D maps)

I6 switches 3D/world maps to Godot 4.8 Texture2D Streamed.
[`tools/import-assets.sh`](../tools/import-assets.sh) writes
`importer="streamed_texture_2d"` for ground, road, sky, map, and
glTF-shared images. Official 4.8 `--import` fills
`type="StreamedTexture2D"` and dest files `*.s3tc.stex` /
`*.etc2.stex`. UI/2D (`boot-splash.png`, `window-icon.png`,
`logo-mark.svg`, `icon.svg`) stays `importer="texture"` /
`CompressedTexture2D` with `mipmaps/generate=false`.

The streamed importer has no `mipmaps/generate`, `compress/mode`, or
`detect_3d/compress_to`. `.stex` always stores mip levels, which is
the I5b mipmap equivalent. Streamed textures always use VRAM formats
(`vram_texture=true`); there is no lossless `compress/mode=0` on this
importer. UI/2D keeps the I5b pins.

Live `--import` with `pp-godot` loaded exited 0. `.stex` files exist
under `godot/.godot/imported/`. `rendering/textures/streaming/enabled`
stays unset. `.import` files and `godot/.godot/` stay untracked.

I6 could not edit [`assets.rs`](../crates/pp-godot/src/assets.rs). The
loader follow-up widens `texture_import_ready` so both
`importer="texture"` and `importer="streamed_texture_2d"` count as
ready. `keep` and a missing sidecar stay not ready. Catalog then loads
3D/world maps as imported `StreamedTexture2D` (`Texture2D`). A missing
streamed sidecar still falls back to `Image.load`. UI/2D regular
textures still load imported. **I7** stays skipped unless a GPU ride
shows VRAM pressure.

Visual re-inspection of the streamed-texture recapture (`verify/` and
the named course tours under `course-tour/`) against the raw baseline
confirmed that the `.stex` VRAM-compressed 3D/world maps still match
the raw look closely enough for training rides: mip levels remain clean
on receding brick, cobble, gravel, and asphalt shoulders with no
aliasing, no visible VRAM-compression colour shift or banding on roads,
terrain, architecture, bark, foliage, or sky, and UI/HUD readability
stays crisp. **I6 look is accepted.**

### I7 notes (G12 streaming toggle — skipped)

I7 leaves `rendering/textures/streaming/enabled` unset. The plan turns
that toggle on only if a GPU ride shows VRAM pressure. This session
has no such ride. Headless dummy rendering reports texture memory as
zero, so it cannot prove pressure. Streamed `.stex` 3D/world imports
from I6 stay in place. UI/2D stays regular Texture2D. **G12** stays
skipped until a later GPU ride shows VRAM pressure.

---

## 3. Target contract

After the conversion:

1. The live project can `--import` with the GDExtension loaded, exit 0.
2. Manifest ids still resolve. Paths stay the authored glTF / image
   paths. Godot remaps them through `.import` sidecars generated in
   **this** project.
3. `Catalog` prefers the imported `PackedScene` / texture. If the
   sidecar is missing, keep-import, or load fails, fall back to
   `GLTFDocument` / `Image.load`, then to the procedural placeholder.
4. Course pick stays live. Decode may be threaded. Instantiate stays on
   the main thread inside the existing `staging_world` upload budget.
5. `tune_prop_materials`, buried-root lift, named rider/animal parts,
   and foliage flags still apply after import.
6. Export ships imported resources, not keep-import raw files.
7. `.import` files stay untracked unless a later owner decision says
   otherwise. Generate them in the project that loads them. Never commit
   `godot/.godot/`.
8. Shot match against today's raw look. Importer defaults must not
   silently change scatter, bark, foliage cutout, or ground maps.
9. **G12** stays skipped. Streamed `.stex` 3D imports exist after I6.
   **I7** skipped the streaming toggle: no GPU ride showed VRAM pressure.
   The toggle stays off until a later GPU ride shows pressure.

Failed import must not prevent the game from starting.

---

## 4. Load contract

Picking a course must not freeze the title, menus, settings, trainer
polling, audio, or ride-together heartbeats.

| Allowed | Rejected |
| --- | --- |
| Worker `PreparedWorld` with no `Gd<T>` | `Gd<T>` on a worker |
| Threaded `ResourceLoader` decode | Blocking full-library `load()` on pick |
| Budgeted instantiate into `staging_world` | Full-lap upload on the pick frame |
| Fallback to `GLTFDocument` / `Image.load` | Dropping the fallback before shot match |
| Headless `flush_course_load_sync()` for smoke | Editor-only workflow the exported player cannot run |

`Game::ready` still finishes the default closed course far enough for
frame-1 smoke. A player pick keeps the live menu.

---

## 5. What must stay the same

- Manifest family files and ids
- Authored glTF bytes and shared `../textures/` maps
- Buried-root contract: `lift_m` stays 0; roots stay below Y = 0
- `tune_prop_materials` after the mesh is taken from the imported scene
- Named multi-part props (rider kit parts, animals, fans)
- Procedural rider, rails, posts, arch
- Raw fallback until the imported path is proven
- Training first: road, HUD, power, and grade stay readable
- No route JSON edits

Importer defaults that can change look, and must be pinned or
shot-matched:

- `meshes/generate_lods`
- `mipmaps/generate` (live path generates mipmaps today)
- VRAM compression / ETC2 / ASTC
- Vertex colour as albedo
- Alpha scissor / cull on foliage

Do not "improve" materials during the importer land. Match today's
runtime look first.

---

## 6. Slices

One concern per slice. Shared files run in order.

| Id | Slice | Owner | Godot takes | Stays | Done when |
| --- | --- | --- | --- | --- | --- |
| **I0** | `--import` abort diagnosis | Grok 4.7 XH | Headless import of the live GDExtension project on 4.8 | Raw loader | Exit code, log, and root cause recorded. No library switch |
| **I1** | Import sidecar generator | Grok 4.7 XH | Real `scene` / `texture` sidecars in the loading project | Keep-import until I4 | Proof ids import as `importer="scene"` / texture, not `keep` |
| **I2** | Loader prefers import | Grok 4.7 XH | `ResourceLoader` / threaded decode for ready sidecars | `GLTFDocument` / `Image.load` fallback | Proof ids load imported; missing sidecar still loads raw |
| **I3** | Full library import | Grok 4.7 XH | Import every catalog glTF and 3D/world image | Manifest ids, fallbacks | `./x smoke` loads imported set; pick stays live |
| **I4** | Export ships imports | Grok 4.7 XH | Export `--import` converts; PCK has imported resources | Keep fallback for a missing import | Linux export no longer requires `importer="keep"` |
| **I5a** | Shot capture | Grok or Composer | `./x shots` and named course tours | No look edits | PNG paths returned; no judgement |
| **I5b** | Shot match | Grok 5 | Inspect imported vs raw look | Importer defaults | Accept, or name the import setting to retune |
| **I6** | Streamed 3D maps | Grok 4.7 XH (**Done**) | `Texture2D Streamed` for 3D/world maps | UI/2D on regular Texture2D | `.stex` / `StreamedTexture2D` present; streaming still off |
| **I7** | G12 streaming toggle | Grok 4.7 XH; owner GPU ride (**Skipped**) | `rendering/textures/streaming/enabled` | Off unless VRAM pressure | Skip: no GPU ride showed VRAM pressure; toggle stays unset |

Suggested order: **I0** first. **I1** then **I2**. **I3** after both.
**I4** after I3. **I5a** then **I5b**. **I6** after shot match. **I7**
skipped: no GPU ride showed VRAM pressure. The toggle stays off until a
later GPU ride shows pressure.

I0 is exclusive on import tooling. Do not switch the default loader
until I0 explains the 134 abort or proves 4.8 no longer aborts.

---

## 7. Review gate

1. Course pick keeps the title and settings live.
2. No `Gd<T>` on a worker. No full-lap blocking upload.
3. The slice owner runs `./x typecheck`, `./x lint`, and `./x smoke`
   against the pinned 4.8 binary (coding lanes: Grok 4.7 or Composer;
   **I5b**: Grok 5).
4. After a look-affecting import change, **I5a** captures `./x shots`
   (and named course tours); **Grok 5** inspects the PNGs.
5. Matching docs update in the same change: [assets.md](assets.md),
   [game.md](game.md), [blender-assets.md](blender-assets.md),
   [godot-adoption.md](godot-adoption.md) as the slice requires.
6. Fallback still starts the game if import is missing.
7. `project.godot` stays Mobile unless a different adoption slice owns
   the renderer.

---

## 8. Out of scope

- Rebuilding or re-exporting the Blender kit to "make import work"
- Photoreal materials, new palettes, or LOD art direction
- Committing `godot/.godot/`
- Tracking `.import` files before the owner asks
- Forward+ as a way to "use the importer better"
- OpenXR, Godot physics, or Godot multiplayer
- Editing shipped `godot/routes/*/route.json`
- Turning on `rendering/textures/streaming/enabled` before I6 lands
  and a GPU ride shows VRAM pressure
