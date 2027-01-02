# Roadside Signs

> **Status:** Implemented and visually verified. Schema and lint (`pp-course`),
> biome theme defaults (`pp-theme` and `godot/themes/*.json`), all five blank
> Blender sign variants (`pp_sign_wood`, `pp_sign_bamboo`, `pp_sign_rock`,
> `pp_sign_coast`, `pp_sign_wayfinder`), `pp-godot` spawning with shaded
> auto-fit `Label3D`, Penguin Pass sample signs (`courses/penguin_pass/signs.rs`),
> and contributor docs (`docs/contribute-courses.md`) have landed and passed
> `./x course-check --built-in`, `./x typecheck`, `./x lint`, `./x test-unit`,
> `./x smoke`, and live Godot visual review.

Roadside signs give every course a sense of place while the rider works:
welcome boards at village edges (*"Welcome to Pinehollow"*), pass markers,
and distance wayfinders (*"2.5 KM → COL DU PINGOUIN"*). Instead of baking text
into per-course textures, Penguin Pass pairs **blank biome-matched Blender
signboards** with **course-authored copy** rendered onto the board face at
runtime.

Related specs that stay authoritative:

- [course.md](course.md) — `route.json` schema, centerline distance, reverse rides
- [course-design.md](course-design.md) — sightlines, clearance, `./x course-check`
- [world.md](world.md) — themes, `Field` grounding, bridges
- [art-direction.md](art-direction.md) — travel-poster palettes, matte surfaces, readability at 1280×800
- [blender-assets.md](blender-assets.md) — glTF contract, buried footings, shared textures

---

## 1. Goals

1. **Course-owned words, reusable 3D boards.** A course author or agent writes
   plain JSON (`title`, optional `subtitle`, optional `target_distance_m`) in
   `route.json` (or `courses/<id>/`) and picks a material style or inherits the
   biome default.
2. **Biome variety without duplicating engine logic.** Wood, bamboo, rock,
   coastal driftwood, and arrow wayfinder variants all conform to one small
   local board-face contract.
3. **Training-first legibility.** Signs read cleanly in 1–2 seconds at 30 km/h
   on a 1280×800 frame without blocking the road, competing with HUD chips, or
   adding `SubViewport` texture overhead.
4. **Honest reverse rides.** Reversing a course swaps road side (`left`/`right`),
   shows `back_title` when authored (or flips a double-sided board), and
   recomputes live distance countdowns along the active direction of travel.
5. **No new crate.** Schema and lint live in `pp-course`, theme defaults in
   `pp-theme`, placement/occupancy checks in `pp-world-mesh`, and spawning +
   `Label3D` layout in `pp-godot`.
6. **Generated v1 routes stay unchanged.** `signs` is optional and defaults to
   empty; existing `pp-routegen` v1 seed outputs stay byte-for-byte identical.

---

## 2. What already exists

Reuse these pieces rather than inventing parallel paths:

| Piece | Where | What signs reuse |
| --- | --- | --- |
| Blank mesh + `Label3D` | `crates/pp-godot/src/banners.rs` | `Banners` already mounts `Label3D` text onto `pp_segment_arch` and `pp_milestone` |
| Theme-selected road prop | `crates/pp-theme/src/theme.rs` | `start_arch_id` shows the pattern for a biome default with fallback |
| Road-relative placement | `crates/pp-course/src/course.rs` | `LandmarkSide`, `PinnedLandmark`, `landmarks_in_travel_order` reverse handling |
| Terrain grounding | `crates/pp-ground` (`Field`) | `Field::height_at(x, z)` seats posts on banked verges and embankments |
| Bridge exclusion | `crates/pp-godot/src/world/terrain.rs` | `crossing_travel_spans` omits shoulder markers within `15.0 m` of bridge decks |
| Junction signpost style | `tools/models/pp_road_junction_sign.py` | Existing alpine timber/iron/stone visual reference and shared textures |

---

## 3. Course JSON schema (`pp-course`)

Add an optional `"signs": [ ... ]` array to `route.json`, parsed into
`Vec<RoadSign>` on `Course` with `Course::signs()` and
`Course::signs_in_travel_order()`.

### 3.1 Fields

```json
"signs": [
  {
    "distance_m": 160.0,
    "side": "right",
    "style": "wood",
    "title": "Welcome to Pinehollow",
    "subtitle": "Elev. 640 m",
    "back_title": "Leaving Pinehollow",
    "back_subtitle": "Safe descent"
  },
  {
    "distance_m": 3200.0,
    "side": "right",
    "style": "wayfinder",
    "title": "Col du Pingouin",
    "target_distance_m": 5700.0
  }
]
```

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `distance_m` | `f64` | required | Position along the stored forward centerline (`0.0 <= distance_m <= length_m`). |
| `side` | `"left"` \| `"right"` | `"right"` | Roadside shoulder in the forward direction (uses `LandmarkSide`; `Vista`/`Span` rejected at parse). |
| `style` | `Option<SignStyle>` | `None` | Variant override (`"wood"`, `"bamboo"`, `"rock"`, `"coast"`, `"wayfinder"`). `None` uses the course theme's `sign_style`. |
| `title` | `String` | required | Primary rider-facing line (trimmed, non-empty, `<= 28` chars). |
| `subtitle` | `Option<String>` | `None` | Optional second line (trimmed, non-empty if present, `<= 28` chars). Ignored on single-line variants if blank. |
| `back_title` | `Option<String>` | `None` | Optional opposite-face primary line seen when riding in reverse (or looking back). |
| `back_subtitle` | `Option<String>` | `None` | Optional opposite-face secondary line. |
| `target_distance_m` | `Option<f64>` | `None` | Optional forward centerline target (`0.0 <= target_distance_m <= length_m`). When set, the runtime computes the live distance from this sign to `target_distance_m` along the active travel direction and formats it (`"2.5 KM"`, `"600 M"`). |
| `road_m` | `f32` | `4.5` paved / `4.2` trail | Lateral offset from road centerline (`3.5..=12.0 m`). |
| `yaw_deg` | `f32` | `12.0` | Inward toe-in angle toward the approaching rider (`-35.0..=35.0°`; positive angles the board face slightly toward the road centerline). |
| `one_way` | `bool` | `false` | When `true`, hide the sign when riding the course in reverse (useful for forward-only countdowns when no reverse copy makes sense). |

### 3.2 Live distance countdowns (`target_distance_m`)

Course-authoring agents should prefer `target_distance_m` over hand-computed
`"2.5 km"` strings so geometry edits never leave stale numbers:

- On a closed loop, forward remaining distance wraps modulo `length_m`:
  `delta = (target - here).rem_euclid(length_m)`.
- On an open route, if `target` lies behind the sign in the active travel
  direction, the sign is skipped rather than showing a bogus distance.
- Formatting matches `banners.rs`:
  - `< 1000 m`: rounded to `10 m` (`"650 M"`)
  - `>= 1000 m`: one decimal place (`"2.5 KM"`)
- Display assembly when `target_distance_m` is set:
  - If `subtitle` is `None`, the distance renders as the second line (e.g.
    `COL DU PINGOUIN` / `2.5 KM`, or `2.5 KM → COL DU PINGOUIN` on `wayfinder`).
  - If `subtitle` is `Some(s)`, the distance prepends or replaces a `{dist}`
    token inside `subtitle` (e.g. `"{dist} to summit"` → `"2.5 KM to summit"`).

### 3.3 Reverse-ride behavior

`Course::signs_in_travel_order()` mirrors `landmarks_in_travel_order()`:

1. Maps `distance_m` to `length_m - distance_m` (wrapped on closed loops) and
   swaps `Left` ↔ `Right`.
2. Drops entries with `one_way: true`.
3. For static signs:
   - If `back_title` is set, swaps `(title, subtitle)` with
     `(back_title, back_subtitle)` so the approaching reverse rider sees the
     reverse-facing copy.
   - If `back_title` is `None` and the variant is double-sided, shows the same
     `title`/`subtitle` facing the reverse rider (e.g. `"Pinehollow"` reads
     cleanly from either direction).
4. For `target_distance_m` signs: mirrors `target_distance_m` too and skips the
   sign if the forward countdown would now point backward into the place the
   rider just left (unless `back_title` is explicitly provided).

---

## 4. Sign variants and Blender contract

Every sign variant is a standalone static glTF mesh authored via a headless
Blender script under `tools/models/pp_sign_<style>.py`, exported to
`godot/assets/penguin-pass/models/pp_sign_<style>.gltf` + `.bin`, and
registered in the matching `godot/assets/manifests/*.json` file.

### 4.1 Geometry contract (every variant)

Follows [`blender-assets.md`](blender-assets.md) and
[`art-direction.md`](art-direction.md):

- **Orientation:** Front signboard face points along **glTF `+Z`** (which faces
  back toward the approaching rider when mounted with `Basis::from_cols(right, up, -forward)`
  like `banners.rs`). Double-sided boards place their back face parallel at
  glTF `-Z`.
- **Blank face:** The board face is a flat, clean, untextured-with-words
  rectangular panel (wood grain, subtle woven bamboo, or chiselled stone
  texture only — zero baked letters or placeholder stripes).
- **Grounding:** Ground contact sits at **`glTF Y = 0.0 m`** with a solid
  **buried footing skirt to `Y = -0.90 m`** (closed bottom cap) so posts and
  stone bases seat cleanly on steep road verges. Manifest entries use
  `origin_at_base: false`, `lift_m: 0.0`.
- **Clearance:** Footprint radius stays `<= 1.2 m` so signs fit on the shoulder
  at `road_m = 4.5 m` without encroaching on the `2.4 m` half-carriageway.
- **Materials & shading:** Reuse shared material-named textures read-only from
  `godot/assets/penguin-pass/textures/`; `OPAQUE`, `doubleSided: false`,
  smooth shading with sharp creases (`EDGE_SPLIT`), linear `COLOR_0 >= 0.27`,
  zero `COLOR_1`, sRGB albedo within `0.18..0.88`.

### 4.2 Initial variant catalog

| Style slug | Asset id | Silhouette & materials | Text zone (W × H) | Board center Y | Double-sided | Ink / outline feel |
| --- | --- | --- | --- | --- | --- | --- |
| `wood` | `pp_sign_wood` | Twin weathered larch posts, pitched split-shingle weather hood, chamfered warm timber signboard on small stone footings | `1.90 × 0.85 m` | `1.85 m` | Yes | Deep burnt-umber ink (`#2D1F15`) with subtle warm bevel outline (`#D9C39E`) |
| `bamboo` | `pp_sign_bamboo` | Lashed twin bamboo culm posts, flared palm-thatch rain cap, warm painted/woven timber plaque lashed with cordage | `1.80 × 0.80 m` | `1.85 m` | Yes | Dark charcoal-brown ink (`#24201A`) on warm cream/bamboo plank |
| `rock` | `pp_sign_rock` | Chunky tapered granite/sandstone roadside stele with chamfered shoulders, recessed smooth plaque face, small cairn stones at base | `1.50 × 0.90 m` | `1.45 m` | No (front plaque) | Warm chiselled cream (`#EFE6D4`) on dark slate/granite or deep charcoal (`#262D38`) on pale sandstone plaque |
| `coast` | `pp_sign_coast` | Weathered driftwood/pier timber post with rope-wrapped top cap, slight salt-bleached arched plank board | `1.80 × 0.80 m` | `1.80 m` | Yes | Deep harbour navy ink (`#1E2D40`) on pale bleached timber |
| `wayfinder` | `pp_sign_wayfinder` | Single stout timber/iron post on cairn plinth with a wide pointed directional arrow blade (extends `pp_road_junction_sign` family, blank face) | `1.65 × 0.50 m` | `2.15 m` | Yes | Crisp dark ink (`#1E2836`) on sun-yellow or warm cream painted blade |

`wayfinder` is symmetric front-to-back; `pp-godot` rotates only the `Board`
`MeshInstance3D` by `180°` around Y on the right shoulder so the baked `+X` arrow
tip points inward toward the road (`Label3D` copy stays unrotated).

### 4.3 Text-slot spec (shared between Blender and Rust)

Each `SignStyle` maps to one `SignSpec` constant in `pp-godot` (single source
of truth kept in sync with the Blender script constants):

```rust
pub struct SignSpec {
    pub asset_id: &'static str,
    pub board_width_m: f32,
    pub board_height_m: f32,
    pub center_y_m: f32,
    pub front_face_z_m: f32,      // +Z face offset + 0.015 m proud clearance
    pub back_face_z_m: Option<f32>, // None for single-sided rock stele
    pub max_lines: u8,
    pub ink: Color,
    pub outline: Color,
    pub outline_size: i32,
}
```

Adding a future variant (for example `adobe`, `iron`, or `snow`) only requires
one Blender script, one manifest entry, one `SignStyle` enum arm, and one
`SignSpec` entry.

---

## 5. Theme defaults (`pp-theme`)

Add an optional `"sign_style"` string field on `godot/themes/<biome>.json`
(matching the existing `start_arch_id` pattern in `crates/pp-theme/src/theme.rs`).
When omitted or empty, it defaults to `"wood"`.

| Biome theme | Suggested default `sign_style` |
| --- | --- |
| `alpine`, `fjord`, `farmland`, `gorge` | `wood` |
| `jungle` | `bamboo` |
| `desert`, `volcanic`, `salt`, `vineyard` | `rock` |
| `coast`, `harbour` | `coast` |

Individual signs in `route.json` can always override `"style"` (for instance,
a `rock` pass-summit stele on an `alpine` course whose valley villages use
`wood`, or a `wayfinder` post before a junction).

---

## 6. 3D rendering, grounding, and text auto-fit (`pp-godot`)

Signs spawn alongside `Banners` (or a sibling `Signs` helper owned by `World`
or `Banners`) when a course loads or reverses.

### 6.1 Shaded `Label3D` on the board face

- Mount one `Label3D` per active face as a child of the sign `Node3D`, offset
  `0.015 m` proud of the board's flat face (`front_face_z_m`, and `back_face_z_m`
  rotated `PI` around Y when double-sided).
- Set **`DrawFlags::SHADED = true`** and **`DrawFlags::DOUBLE_SIDED = false`**
  so sunlight, shadows, and atmospheric fog affect the lettering together with
  the wooden/stone board (avoiding glowing floating-UI text).
- Keep a crisp `0.85` safe-area margin inside `board_width_m × board_height_m`.
- **Auto-fit sizing:** Measure the longest line (using the font's string width
  at the base `font_size`, e.g. `42 px`) and clamp `pixel_size` so:
  - `line_width_px * pixel_size <= board_width_m * 0.86`
  - `total_height_px * pixel_size <= board_height_m * 0.84`
  - Floor `pixel_size` to keep characters crisp; long titles wrap cleanly onto
    at most `max_lines` lines before shrinking.
- Use bold display typography from `ui_style::font_text(Weight::Bold)` for
  `title` and regular/semibold (slightly smaller `Label3D` or second line) for
  `subtitle` / distance.

### 6.2 Grounding and orientation

- Compute shoulder world `(x, z)` from `course.position_at(d)` and
  `flat_right(forward) * side_sign * road_m`.
- Sample ground elevation `y = field.height_at(x, z)` when terrain is ready
  (falling back to `position[1]` before terrain builds) so signs sit flush on
  verges and never float on banked cuts or fills.
- Apply inward toe-in `yaw_deg` (default `12°` toward the road centerline:
  `-yaw_deg` on the right shoulder, `+yaw_deg` on the left shoulder) so the
  board faces into the rider's forward sightline cone.
- Skip spawning if within `15.0 m` of a bridge crossing (`crossing_travel_spans`),
  matching climb cue rules.
- `wayfinder` only: apply `board_mesh_yaw_rad` to the board mesh (`PI` on the
  right shoulder, `0` on the left) so the arrow aims inward; do not rotate
  `Label3D` children.

---

## 7. Validation and course lint (`pp-course` & `pp-world-mesh`)

### Parse validation (`pp-course/src/parse.rs`)

- `distance_m` finite and within `0.0..=length_m`.
- `target_distance_m`, when present, finite and within `0.0..=length_m`.
- `side` must be `"left"` or `"right"`.
- `title` trimmed and non-empty (`<= 28` chars); `subtitle`, `back_title`,
  `back_subtitle` non-empty when present (`<= 28` chars).
- `road_m` within `3.5..=12.0 m`; `yaw_deg` within `-35.0..=35.0°`.

### Course lint (`./x course-check`)

- **Error (`sign-road-clearance`):** sign footprint (`road_m - 1.2 m`) overlaps
  the `2.4 m` carriageway half-width.
- **Warn (`sign-crossing`):** sign placed within `15.0 m` of a bridge crossing
  (will be skipped at runtime).
- **Warn (`sign-crowding`):** two signs on the same side within `25.0 m` of
  each other, or within `20.0 m` of a climb cue marker.
- **Warn (`sign-copy-length`):** `title` + `subtitle` combined exceeds a
  glanceable budget (`> 48` chars total), hurting readability at ride speed.

---

## 8. Future phase-2 convenience (optional, not required for MVP)

Once explicit `signs` work well, `PinnedLandmark` can optionally gain a
`"name": "Pinehollow"` field so routes can auto-derive a village entrance sign
(and optional `"1 KM"` advance wayfinder) without repeating coordinates. Keep
this strictly opt-in so explicit `"signs"` remain the primary, predictable tool
for authors and agents.

---

## 9. Implementation slices

Split into small, single-concern slices matching the workspace visual/coding
boundary:

| Slice | Owner | Scope |
| --- | --- | --- |
| **S1 — Schema & lint** | Coding agent | Add `SignStyle`, `RoadSign`, parse validation, `signs_in_travel_order`, distance helper, and `lint.rs` checks in `pp-course` + unit tests. |
| **S2 — Theme default** | Coding agent | Add optional `sign_style` to `pp-theme` and populate biome defaults in `godot/themes/*.json` + unit tests. |
| **S3 — Spawner & text fit** | Coding agent | Add `SignSpec`, `Field`-grounded spawning, shaded auto-fit `Label3D`, crossing exclusion, and reverse sync in `pp-godot`. |
| **S4a — `pp_sign_wood`** | `grok-5-beta-high` | Author `tools/models/pp_sign_wood.py`, export glTF, register in manifest, inspect preview PNG. |
| **S4b — `pp_sign_bamboo`** | `grok-5-beta-high` | Author `tools/models/pp_sign_bamboo.py`, export glTF, register in manifest, inspect preview PNG. |
| **S4c — `pp_sign_rock`** | `grok-5-beta-high` | Author `tools/models/pp_sign_rock.py`, export glTF, register in manifest, inspect preview PNG. |
| **S4d — `pp_sign_coast` & `pp_sign_wayfinder`** | `grok-5-beta-high` | Author coastal and arrow-blade variants (one slice per model), register in manifests, inspect previews. |
| **S5 — First course wiring & shots** | Coding agent + `composer-2.5-fast` + `grok-5-beta-high` | Add sample welcome & countdown signs to a flagship route (`courses/penguin_pass/`), run `./x course-check`, capture `./x shots`, and visually judge readability. |
| **S6 — Contributor docs** | Coding agent | Add a short `"signs"` section to `docs/contribute-courses.md` so course-authoring agents discover and use the schema automatically. |
